"""Migrazione 0059: esecuzione delle visite (W-OPS-005, W-OPS-006; DEC-145, DEC-146; DoR M08 §4). Il database da solo tiene l'ordine
delle azioni, chi puo registrarle e la visita ferma. Ogni prova negativa ha il suo positivo. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, S608 (SQL lungo nei test)
from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import inserisci
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import INIZIO, Mondo, Visita, come

pytestmark = pytest.mark.db
PARTENZA = INIZIO - timedelta(minutes=10)
RIFIUTO = (psycopg.errors.CheckViolation, psycopg.errors.RaiseException)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


class Caso:
    def __init__(self, owner: str, app: str) -> None:
        self.app = app
        self.m = Mondo(owner, app)
        occ, ric, posti = self.m.occorrenza()
        self.v: Visita = self.m.conferma(occ, posti, ric)
        self.conti = [inserisci(owner, self.m.az, "operatore", [self.m.az.s1]) for _ in range(2)]
        for conto, op in zip(self.conti, self.m.ops, strict=True):
            with come(owner, self.m.az.id) as c:
                c.execute("UPDATE account SET operator_id = %s WHERE id = %s", (op, conto))
                c.commit()

    def evento(self, tipo: str, minuti: int = 0, **x: Any) -> uuid.UUID:
        i = uuid.uuid4()
        ora = PARTENZA + timedelta(minutes=minuti)
        with come(self.app, self.m.az.id) as c:
            c.execute(
                "INSERT INTO visit_execution_event (id, tenant_id, site_id, visit_id, visit_schedule_revision_id, actor_account_id, "
                "operator_id, event_type, occurred_at, received_at, client_event_id, reason_code, note) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (i, self.m.az.id, x.get("sede", self.m.az.s1), self.v.visita, x.get("rev", self.v.rev_visita), x.get("conto", self.conti[0]),
                 x.get("op", self.m.ops[0]), tipo, ora, x.get("ricevuto", ora), x.get("cid", uuid.uuid4()), x.get("motivo"), x.get("nota")),
            )  # fmt: skip
            c.commit()
        return i

    def stato(self) -> Any:
        with come(self.app, self.m.az.id) as c:
            return c.execute(
                "SELECT state, arrived_at, started_at, ended_at, closed_at, reason_code, note FROM visit_execution WHERE visit_id = %s",
                (self.v.visita,),
            ).fetchone()


def test_ordine_delle_azioni_e_stato(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    for tipo, extra in (("inizio", {}), ("fine", {}), ("interruzione", {"motivo": "ambiente"})):
        with pytest.raises(RIFIUTO):
            k.evento(tipo, 5, **extra)
    assert k.stato() is None
    with pytest.raises(RIFIUTO):  # prima della partenza prevista
        k.evento("arrivo", -1)
    k.evento("arrivo", 10)
    with pytest.raises(RIFIUTO):
        k.evento("arrivo", 11)
    with pytest.raises(RIFIUTO):  # prima dell'arrivo
        k.evento("inizio", 9)
    k.evento("inizio", 12)
    with pytest.raises(RIFIUTO):
        k.evento("non_eseguita", 13, motivo="paziente_assente")
    k.evento("fine", 40)
    t = [PARTENZA + timedelta(minutes=n) for n in (10, 12, 40, 40)]
    assert k.stato() == ("completata", *t, None, None)
    for tipo in ("arrivo", "inizio", "fine"):
        with pytest.raises(RIFIUTO):
            k.evento(tipo, 50)


def test_non_eseguita_interrotta_motivi_e_nota(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    for x in ({}, {"motivo": "ambiente"}, {"motivo": "paziente_assente", "nota": " x"}, {"motivo": "altro", "nota": "x" * 301}):  # fmt: skip
        with pytest.raises(RIFIUTO):
            k.evento("non_eseguita", 5, **x)
    with pytest.raises(RIFIUTO):
        k.evento("arrivo", 5, nota="ciao")
    k.evento("non_eseguita", 5, motivo="contatto_non_riuscito")
    assert k.stato() == ("non_eseguita", None, None, None, PARTENZA + timedelta(minutes=5), "contatto_non_riuscito", None)  # fmt: skip
    j = Caso(schema, app_dsn)
    j.evento("arrivo", 5)
    j.evento("inizio", 6)
    with pytest.raises(RIFIUTO):
        j.evento("interruzione", 7, motivo="altro")
    j.evento("interruzione", 7, motivo="altro", nota="Manca la corrente")
    stato = j.stato()
    assert (stato[0], stato[5], stato[6]) == ("interrotta", "altro", "Manca la corrente")


def test_registra_solo_chi_e_assegnato_col_suo_account(schema: str, app_dsn: str) -> None:
    k, altro = Caso(schema, app_dsn), Caso(schema, app_dsn)
    for x in (
        {"conto": k.conti[1]},  # l'account di un collega a nome di chi e assegnato
        {"conto": k.conti[1], "op": k.m.ops[1]},  # un collega non assegnato
        {"conto": k.m.ua},  # l'ufficio non registra al posto dell'operatore (PER-034)
        {"rev": altro.v.rev_visita},
    ):
        with pytest.raises((*RIFIUTO, psycopg.errors.ForeignKeyViolation)):
            k.evento("arrivo", 5, **x)
    with pytest.raises((*RIFIUTO, psycopg.errors.ForeignKeyViolation)):
        k.evento("arrivo", 5, sede=k.m.az.s2)
    with pytest.raises(psycopg.errors.CheckViolation):  # successo dopo essere arrivato al server
        k.evento("arrivo", 5, ricevuto=PARTENZA)
    cid = uuid.uuid4()
    k.evento("arrivo", 5, cid=cid)
    with pytest.raises(psycopg.errors.UniqueViolation):
        k.evento("inizio", 6, cid=cid)
    altro.evento("arrivo", 5, cid=cid)  # l'id e unico nell'azienda, non fra aziende


def test_privilegi_isolamento_e_visita_ferma(schema: str, app_dsn: str) -> None:
    k, altra = Caso(schema, app_dsn), Caso(schema, app_dsn)
    k.evento("arrivo", 5)
    for sql_ in (
        "UPDATE visit_execution SET state = 'completata'",
        "INSERT INTO visit_execution (tenant_id, site_id, visit_id, state, last_event_id) SELECT tenant_id, site_id, visit_id, state, last_event_id FROM visit_execution",
        "DELETE FROM visit_execution",
        "UPDATE visit_execution_event SET note = NULL",
        "DELETE FROM visit_execution_event",
        "TRUNCATE visit_execution_event",
    ):
        with come(app_dsn, k.m.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql_)
    for tenant in (altra.m.az.id, None):
        with come(app_dsn, tenant) as c:
            for t in ("visit_execution", "visit_execution_event"):
                assert uno(c, f"SELECT count(*) FROM {t}") == (0,)
    # visita cominciata: la conferma non cambia. Quella dell'altra azienda, mai cominciata, la ferma un'altra regola
    for caso, ferma in ((k, True), (altra, False)):
        with come(schema, caso.m.az.id) as c, pytest.raises(psycopg.Error) as rifiuto:
            c.execute("UPDATE visit SET lifecycle_state = 'annullata' WHERE id = %s", (caso.v.visita,))
            c.commit()
        assert ("esecuzione e gia cominciata" in str(rifiuto.value)) is ferma


def test_downgrade_rifiuta_con_dati_e_riesce_senza(owner_dsn: str, app_dsn: str, schema: str) -> None:
    k = Caso(schema, app_dsn)
    k.evento("arrivo", 5)
    with pytest.raises(Exception, match="downgrade 0059 rifiutato"):
        migrate.run(owner_dsn, "downgrade", "0058")
    assert versione(owner_dsn) == VERSIONE_TESTA
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "0058")
    with psycopg.connect(owner_dsn) as c:
        assert uno(c, "SELECT to_regclass('visit_execution'), to_regclass('visit_execution_event')") == (None, None)  # fmt: skip
        assert uno(c, "SELECT count(*) FROM pg_proc WHERE proname IN ('visit_execution_event_applica', 'visit_con_esecuzione_ferma', 'visit_con_esecuzione_stesso_piano')") == (0,)  # fmt: skip
    migrate.run(owner_dsn, "upgrade", "head")
