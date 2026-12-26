"""Migrazione 0060: lavoro senza rete (W-OPS-007, W-ARC-009, W-APP-009; DEC-148…152; DoR M08 §5). Il database da solo tiene ferma una
registrazione da controllare, l'istante delle spunte e l'isolamento. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.cataloghi_ambiente import inserisci_voce
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import PARTENZA, Caso, schema  # noqa: F401
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
RIFIUTO = (psycopg.errors.CheckViolation, psycopg.errors.RaiseException)
IMPRONTA = "a" * 64


def telefono(owner: str, k: Caso, conto: uuid.UUID | None = None) -> uuid.UUID:
    with come(owner, k.m.az.id) as c:
        riga = uno(
            c,
            "INSERT INTO device (tenant_id, account_id, app_instance_id, platform, created_at, last_seen_at) "
            "VALUES (%s, %s, %s, 'android', now(), now()) RETURNING id",
            k.m.az.id, conto or k.conti[0], uuid.uuid4(),
        )  # fmt: skip
        c.commit()
    return uuid.UUID(str(riga[0]))


def conflitto(app: str, k: Caso, d: uuid.UUID, **x: Any) -> uuid.UUID:
    i = uuid.uuid4()
    with come(app, k.m.az.id) as c:
        c.execute(
            "INSERT INTO sync_conflict (id, tenant_id, site_id, visit_id, operator_id, actor_account_id, device_id, client_event_id, "
            "event_type, reason_code, note, occurred_at, received_at, conflict_code) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            (i, k.m.az.id, x.get("sede", k.m.az.s1), k.v.visita, k.m.ops[0], k.conti[0], d, x.get("cid", uuid.uuid4()), x.get("tipo", "arrivo"),
             x.get("motivo"), x.get("nota"), PARTENZA, PARTENZA, x.get("codice", "visita_cambiata")),
        )  # fmt: skip
        c.commit()
    return i


CHIUDE = "UPDATE sync_conflict SET state = 'controllato', resolution = 'valida', resolved_at = now(), resolved_by = %s WHERE id = %s"


def test_un_conflitto_si_controlla_una_volta_e_il_resto_non_cambia(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    d = telefono(schema, k)
    cid = uuid.uuid4()
    i = conflitto(app_dsn, k, d, cid=cid)
    with pytest.raises(psycopg.errors.UniqueViolation):
        conflitto(app_dsn, k, d, cid=cid)
    for x in ({"codice": "altro"}, {"tipo": "non_eseguita"}, {"nota": "ciao"}, {"tipo": "interruzione", "motivo": "altro"}):  # fmt: skip
        with pytest.raises(RIFIUTO):
            conflitto(app_dsn, k, d, **x)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        conflitto(app_dsn, k, d, sede=k.m.az.s2)
    with come(app_dsn, k.m.az.id) as c, pytest.raises(RIFIUTO):  # chiuso senza dire chi e come
        c.execute("UPDATE sync_conflict SET state = 'controllato' WHERE id = %s", (i,))
    for sql in ("UPDATE sync_conflict SET note = 'x'", "DELETE FROM sync_conflict", "TRUNCATE sync_conflict"):
        with come(app_dsn, k.m.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
    # nemmeno il proprietario riscrive il fatto o lo cancella
    for sql in ("UPDATE sync_conflict SET occurred_at = now()", "DELETE FROM sync_conflict"):
        with come(schema, k.m.az.id) as c, pytest.raises(psycopg.Error):
            c.execute(sql)
    with come(app_dsn, k.m.az.id) as c:
        c.execute(CHIUDE, (k.m.ua, i))
        c.commit()
    with come(app_dsn, k.m.az.id) as c, pytest.raises(RIFIUTO):
        c.execute(CHIUDE, (k.m.ua, i))


def test_isolamento_e_impronta_conosciuta(schema: str, app_dsn: str) -> None:
    k, altra = Caso(schema, app_dsn), Caso(schema, app_dsn)
    d = telefono(schema, k)
    conflitto(app_dsn, k, d)
    nota = (
        "INSERT INTO visit_known_content (tenant_id, site_id, visit_id, operator_id, content_hash, delivered_at) "
        "VALUES (%s, %s, %s, %s, %s, now())"
    )
    valori = (k.m.az.id, k.m.az.s1, k.v.visita, k.m.ops[0])
    with come(app_dsn, k.m.az.id) as c:
        c.execute(nota, (*valori, IMPRONTA))
        c.commit()
    with come(app_dsn, k.m.az.id) as c, pytest.raises(RIFIUTO):
        c.execute("UPDATE visit_known_content SET content_hash = 'abc'")
    for sql in ("UPDATE visit_known_content SET delivered_at = now()", "DELETE FROM visit_known_content"):
        with come(app_dsn, k.m.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
    with come(app_dsn, altra.m.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(nota, (*valori, IMPRONTA))  # riga di un'altra azienda: la policy la rifiuta
    for tenant in (altra.m.az.id, None):
        with come(app_dsn, tenant) as c:
            assert uno(c, "SELECT (SELECT count(*) FROM sync_conflict), (SELECT count(*) FROM visit_known_content)") == (0, 0)  # fmt: skip
    # un conflitto non puo citare il telefono di un'altra azienda
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        conflitto(app_dsn, altra, d)


def test_l_istante_della_spunta_con_e_senza_rete(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    tipo = inserisci_voce(schema, k.m.az.id, "equipment_type", "KIT")
    with come(app_dsn, k.m.az.id) as c:
        cid = uno(c, "INSERT INTO daily_checklist (tenant_id, site_id, operator_id, service_date) VALUES (%s, %s, %s, current_date) RETURNING id", k.m.az.id, k.m.az.s1, k.m.ops[0])[0]  # fmt: skip
        voce = uno(c, "INSERT INTO daily_checklist_item (tenant_id, checklist_id, equipment_type_id) VALUES (%s, %s, %s) RETURNING id", k.m.az.id, cid, tipo)[0]  # fmt: skip
        c.commit()
    adesso = datetime.now(UTC)
    prima = adesso - timedelta(hours=3)

    def spunta(accaduta: datetime | None, ricevuta: datetime | None) -> tuple[datetime, datetime]:
        with come(app_dsn, k.m.az.id) as c:
            e = uno(
                c,
                "INSERT INTO checklist_event (tenant_id, checklist_item_id, actor_account_id, previous_status, new_status, client_event_id, "
                "occurred_at, received_at) VALUES (%s, %s, %s, 'non_controllato', 'disponibile', %s, %s, %s) RETURNING occurred_at",
                k.m.az.id, voce, k.conti[0], uuid.uuid4(), accaduta or adesso, ricevuta,
            )  # fmt: skip
            v = uno(c, "UPDATE daily_checklist_item SET current_status = 'disponibile', revision = revision + 1 WHERE id = %s RETURNING last_checked_at", voce)  # fmt: skip
            c.commit()
        return e[0], v[0]

    assert spunta(prima, adesso) == (prima, prima)
    with pytest.raises(RIFIUTO):  # avvenuta dopo essere arrivata
        spunta(adesso + timedelta(hours=1), adesso)
    # con la rete l'istante resta quello del database, qualunque cosa dica il chiamante
    evento, voce_ora = spunta(prima - timedelta(days=9), None)
    assert evento == voce_ora and evento >= adesso


def _solo_registrazione_dal_telefono(owner: str, app: str) -> None:
    k = Caso(owner, app)
    d = telefono(owner, k)
    with come(app, k.m.az.id) as c:
        c.execute(
            "INSERT INTO visit_execution_event (tenant_id, site_id, visit_id, visit_schedule_revision_id, actor_account_id, operator_id, "
            "event_type, occurred_at, received_at, client_event_id, device_id) VALUES (%s, %s, %s, %s, %s, %s, 'arrivo', %s, %s, %s, %s)",
            (k.m.az.id, k.m.az.s1, k.v.visita, k.v.rev_visita, k.conti[0], k.m.ops[0], PARTENZA, PARTENZA, uuid.uuid4(), d),
        )  # fmt: skip
        c.commit()


def _solo_spunta_senza_rete(owner: str, app: str) -> None:
    k = Caso(owner, app)
    tipo = inserisci_voce(owner, k.m.az.id, "equipment_type", "KIT")
    adesso = datetime.now(UTC)
    with come(app, k.m.az.id) as c:
        cid = uno(c, "INSERT INTO daily_checklist (tenant_id, site_id, operator_id, service_date) VALUES (%s, %s, %s, current_date) RETURNING id", k.m.az.id, k.m.az.s1, k.m.ops[0])[0]  # fmt: skip
        voce = uno(c, "INSERT INTO daily_checklist_item (tenant_id, checklist_id, equipment_type_id) VALUES (%s, %s, %s) RETURNING id", k.m.az.id, cid, tipo)[0]  # fmt: skip
        c.execute(
            "INSERT INTO checklist_event (tenant_id, checklist_item_id, actor_account_id, previous_status, new_status, client_event_id, "
            "occurred_at, received_at) VALUES (%s, %s, %s, 'non_controllato', 'disponibile', %s, %s, %s)",
            (k.m.az.id, voce, k.conti[0], uuid.uuid4(), adesso - timedelta(hours=1), adesso),
        )  # fmt: skip
        c.commit()


@pytest.mark.parametrize("dato", [_solo_registrazione_dal_telefono, _solo_spunta_senza_rete])
def test_downgrade_rifiutato_anche_con_un_solo_tipo_di_dato(
    owner_dsn: str, app_dsn: str, schema: str, dato: Callable[[str, str], None]
) -> None:
    dato(schema, app_dsn)
    with pytest.raises(Exception, match="downgrade 0060 rifiutato"):
        migrate.run(owner_dsn, "downgrade", "0059")
    assert versione(owner_dsn) == VERSIONE_TESTA


def test_downgrade_rifiuta_con_dati_e_riesce_senza(owner_dsn: str, app_dsn: str, schema: str) -> None:
    k = Caso(schema, app_dsn)
    conflitto(app_dsn, k, telefono(schema, k))
    with pytest.raises(Exception, match="downgrade 0060 rifiutato"):
        migrate.run(owner_dsn, "downgrade", "0059")
    assert versione(owner_dsn) == VERSIONE_TESTA
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "0059")
    with psycopg.connect(owner_dsn) as c:
        assert uno(c, "SELECT to_regclass('sync_conflict'), to_regclass('visit_known_content')") == (None, None)  # fmt: skip
        assert uno(c, "SELECT count(*) FROM pg_proc WHERE proname IN ('sync_conflict_controllo', 'checklist_event_istante', 'checklist_item_istante')") == (0,)  # fmt: skip
        assert uno(c, "SELECT count(*) FROM information_schema.columns WHERE (table_name, column_name) IN (('visit_execution_event', 'device_id'), ('checklist_event', 'received_at'))") == (0,)  # fmt: skip
    migrate.run(owner_dsn, "upgrade", "head")
