"""Migrazione 0062: rettifiche, riaperture e passaggi (W-HUB-021, W-HUB-022, W-OPS-008; DEC-157…160; DoR M08 §7). Il database da solo
conserva gli orari di prima, tiene ferma la visita di chi non risulta avvisato e l'isolamento. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate, passaggi, rettifiche, sincronizzazione
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import PARTENZA, Caso, schema  # noqa: F401
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
RIFIUTO = (psycopg.errors.CheckViolation, psycopg.errors.RaiseException)
STATO = "SELECT execution_revision, state, arrived_at, started_at, ended_at, reopened_at, corrected FROM visit_execution WHERE visit_id = %s AND active"


def alle(minuti: int) -> Any:
    return PARTENZA + timedelta(minutes=minuti)


def completata(owner: str, app: str) -> tuple[Caso, uuid.UUID]:
    """Arrivo al minuto 10, inizio al 12, fine al 40."""
    k = Caso(owner, app)
    k.evento("arrivo", 10)
    k.evento("inizio", 12)
    return k, k.evento("fine", 40)


def scrivi(app: str, k: Caso, tabella: str, **valori: Any) -> None:
    base = {"tenant_id": k.m.az.id, "site_id": k.m.az.s1, "visit_id": k.v.visita, **valori}
    with come(app, k.m.az.id) as c:
        c.execute(
            f"INSERT INTO {tabella} ({', '.join(base)}) VALUES ({', '.join(['%s'] * len(base))})",
            list(base.values()),
        )
        c.commit()


def rettifica(app: str, k: Caso, arrivo: int = 10, inizio: int = 12, fine: int = 45, **x: Any) -> None:
    scrivi(app, k, "visit_execution_correction", **{
        "observed_revision": 1, "arrived_at": alle(arrivo), "started_at": alle(inizio), "ended_at": alle(fine),
        "reason_code": "orario_sbagliato", "actor_account_id": k.m.ua, "corrected_at": alle(60), **x,
    })  # fmt: skip


def riapri(app: str, k: Caso, fine: uuid.UUID, **x: Any) -> None:
    scrivi(app, k, "visit_reopen_event", **{
        "observed_revision": 1, "invalidated_end_event_id": fine, "reason_code": "chiusa_per_errore",
        "actor_account_id": k.m.ua, "reopened_at": alle(60), **x,
    })  # fmt: skip


def passaggio(app: str, k: Caso, **x: Any) -> None:
    scrivi(app, k, "assignment_handover", **{
        "affected_operator_id": k.m.ops[1], "cause": "riassegnata", "old_visit_revision_id": k.v.rev_visita,
        "new_visit_revision_id": k.v.rev_visita, "blocking": True, "blocking_since": alle(0), "created_at": alle(0), **x,
    })  # fmt: skip


def aggiorna(app: str, k: Caso, valori: str, *p: Any) -> None:
    with come(app, k.m.az.id) as c:
        c.execute(f"UPDATE assignment_handover SET {valori} WHERE visit_id = %s", (*p, k.v.visita))
        c.commit()


def stato(app: str, k: Caso) -> Any:
    with come(app, k.m.az.id) as c:
        return uno(c, STATO, k.v.visita)


def test_elenchi_congelati() -> None:
    import importlib

    m = importlib.import_module("hcm_backend.migrations.versions.0062_rettifiche_consegne")
    assert (m.MOTIVI_RETTIFICA, m.MOTIVI_RIAPERTURA) == (
        rettifiche.MOTIVI_RETTIFICA,
        rettifiche.MOTIVI_RIAPERTURA,
    )
    assert passaggi.CANALI == m.CANALI
    assert {*m.CODICI_0060, m.CODICE_NUOVO} == sincronizzazione.CODICI_CONFLITTO
    assert m.DI_RITARDO == f"ARRAY{list(passaggi.DI_RITARDO)}"
    assert m.IN_RETE == f"interval '{int(passaggi.IN_RETE.total_seconds() // 60)} minutes'"


def test_la_rettifica_aggiunge_una_revisione(schema: str, app_dsn: str) -> None:
    k, _ = completata(schema, app_dsn)
    for x in (
        {"observed_revision": 2}, {"arrivo": 13}, {"fine": 11}, {"fine": 61}, {"fine": 40}, {"reason_code": "boh"},
        {"reason_code": "altro"}, {"note": " x"}, {"note": "x" * 301}, {"site_id": k.m.az.s2},
    ):  # fmt: skip
        with pytest.raises((*RIFIUTO, psycopg.errors.ForeignKeyViolation)):
            rettifica(app_dsn, k, **x)
    assert stato(app_dsn, k)[0] == 1
    rettifica(app_dsn, k)
    assert stato(app_dsn, k) == (2, "completata", alle(10), alle(12), alle(45), None, True)
    with come(app_dsn, k.m.az.id) as c:
        assert uno(
            c,
            "SELECT ended_at, active FROM visit_execution WHERE visit_id = %s AND execution_revision = 1",
            k.v.visita,
        ) == (alle(40), False)
        assert uno(c, "SELECT count(*) FROM visit_execution_event WHERE visit_id = %s", k.v.visita) == (3,)
    rettifica(app_dsn, k, observed_revision=2, fine=44)
    with pytest.raises(
        (*RIFIUTO, psycopg.errors.UniqueViolation)
    ):  # la stessa revisione non si corregge due volte
        rettifica(app_dsn, k, observed_revision=2, fine=43)


def test_riaperta_solo_dalla_sua_fine_e_una_fine_di_prima_non_vale(schema: str, app_dsn: str) -> None:
    k, fine = completata(schema, app_dsn)
    with come(app_dsn, k.m.az.id) as c:
        [arrivo] = uno(
            c,
            "SELECT id FROM visit_execution_event WHERE event_type = 'arrivo' AND visit_id = %s",
            k.v.visita,
        )
    for x in (
        {"fine": arrivo},
        {"reopened_at": alle(39)},
        {"observed_revision": 2},
        {"reason_code": "altro"},
    ):
        with pytest.raises((*RIFIUTO, psycopg.errors.ForeignKeyViolation)):
            riapri(app_dsn, k, **{"fine": fine, **x})
    riapri(app_dsn, k, fine)
    assert stato(app_dsn, k) == (2, "in_corso", alle(10), alle(12), None, alle(60), False)
    with pytest.raises(RIFIUTO):
        rettifica(app_dsn, k, observed_revision=2)  # non e completata
    with pytest.raises(RIFIUTO):
        k.evento("fine", 59)
    seconda = k.evento("fine", 70)
    assert stato(app_dsn, k)[:5] == (2, "completata", alle(10), alle(12), alle(70))
    riapri(app_dsn, k, seconda, observed_revision=2, reopened_at=alle(71))
    assert stato(app_dsn, k)[0] == 3


def test_non_si_riscrive_e_il_runtime_non_tocca_gli_orari(schema: str, app_dsn: str) -> None:
    k, fine = completata(schema, app_dsn)
    rettifica(app_dsn, k)
    riapri(app_dsn, k, fine, observed_revision=2)
    for t in ("visit_execution_correction", "visit_reopen_event"):
        for sql in (f"UPDATE {t} SET note = 'x'", f"DELETE FROM {t}", f"TRUNCATE {t}"):
            with come(app_dsn, k.m.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
            with come(schema, k.m.az.id) as c, pytest.raises(psycopg.Error):
                c.execute(sql)
    with come(app_dsn, k.m.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("UPDATE visit_execution SET corrected = false")


def test_passaggio_blocca_l_inizio_e_si_chiude_una_volta(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    for x in ({"cause": "annullata"}, {"blocking_since": None}, {"blocking": False}, {"blocking_since": alle(-1)}, {"new_visit_revision_id": None}, {"cause": "annullata", "new_visit_revision_id": None}):  # fmt: skip
        with pytest.raises(RIFIUTO):
            passaggio(app_dsn, k, **x)
    passaggio(app_dsn, k)
    with pytest.raises(psycopg.errors.UniqueViolation):
        passaggio(app_dsn, k)
    for tipo, motivo in (("arrivo", None), ("non_eseguita", "paziente_assente")):
        with pytest.raises(RIFIUTO):
            k.evento(tipo, 10, motivo=motivo)
    # chiuso dal telefono solo se era in rete; una verifica dice chi, quando e come
    for sql, p in (
        ("state = 'consegnato', sent_at = %s, informed_at = %s", (alle(1), alle(6))),
        ("state = 'consegnato'", ()),
        ("informed_at = %s", (alle(1),)),
        ("state = 'comunicato'", ()),
        ("state = 'comunicato', channel = 'telefono', verified_at = %s", (alle(1),)),
        ("state = 'comunicato', channel = 'telefono', verified_at = %s, verified_by = %s", (alle(1), k.m.ua)),
        ("blocking = false, blocking_since = NULL", ()),
        ("blocking_since = %s", (alle(2),)),
    ):
        with pytest.raises(RIFIUTO):
            aggiorna(app_dsn, k, sql, *p)
    with come(app_dsn, k.m.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("UPDATE assignment_handover SET created_at = now()")
    aggiorna(
        app_dsn, k, "sent_at = %s, informed_at = %s", alle(5), alle(6)
    )  # tardi: si vede, ma resta aperto
    with pytest.raises(RIFIUTO):
        k.evento("arrivo", 10)
    aggiorna(
        app_dsn,
        k,
        "state = 'comunicato', channel = 'telefono', verified_at = %s, verified_by = %s, verified_feasible = true",
        alle(8),
        k.m.ua,
    )
    with pytest.raises(RIFIUTO):
        aggiorna(
            app_dsn,
            k,
            "state = 'aperto', channel = NULL, verified_at = NULL, verified_by = NULL, verified_feasible = NULL",
        )
    k.evento("arrivo", 10)
    # cominciata: un passaggio che resta aperto non la ferma a meta
    k.evento("inizio", 11)


@pytest.mark.parametrize("si_poteva", [True, False])
def test_dopo_la_verifica_conta_la_fattibilita_di_allora(schema: str, app_dsn: str, si_poteva: bool) -> None:
    k = Caso(schema, app_dsn)
    passaggio(app_dsn, k)
    aggiorna(
        app_dsn,
        k,
        "state = 'comunicato', channel = 'altro', verified_at = %s, verified_by = %s, verified_feasible = %s",
        alle(1),
        k.m.ua,
        si_poteva,
    )
    with come(schema, k.m.az.id) as c:
        c.execute("ALTER TABLE visit_feasibility_current DISABLE TRIGGER USER")
        c.execute("DELETE FROM visit_feasibility_current")
        c.execute(
            "INSERT INTO visit_feasibility_current (tenant_id, site_id, visit_id, evaluated_schedule_revision_id, evaluation_state, "
            "reason_codes, source_kind) VALUES (%s, %s, %s, %s, 'non_fattibile', ARRAY['oltre_turno'], 'conferma')",
            (k.m.az.id, k.m.az.s1, k.v.visita, k.v.rev_visita),
        )
        c.execute("ALTER TABLE visit_feasibility_current ENABLE TRIGGER USER")
        c.commit()
    if si_poteva:  # il problema e nato dopo: come per ogni altra visita, non la ferma
        k.evento("arrivo", 10)
        return
    with pytest.raises(RIFIUTO):
        k.evento("arrivo", 10)
    # la visita torna a chi l'aveva: anche un passaggio gia chiuso non conta piu, e di quello non cambia altro
    with pytest.raises(RIFIUTO):
        aggiorna(app_dsn, k, "state = 'superato', channel = 'telefono'")
    aggiorna(app_dsn, k, "state = 'superato'")
    with pytest.raises(RIFIUTO):
        aggiorna(app_dsn, k, "state = 'aperto'")
    k.evento("arrivo", 10)


def test_un_passaggio_puo_cominciare_a_bloccare_dopo(schema: str, app_dsn: str) -> None:
    """Il titolo rinnovato dopo il passaggio (DEC-159); i cinque minuti si contano da allora."""
    k = Caso(schema, app_dsn)
    passaggio(app_dsn, k, blocking=False, blocking_since=None)
    aggiorna(app_dsn, k, "blocking = true, blocking_since = %s", alle(9))
    with pytest.raises(RIFIUTO):
        k.evento("arrivo", 10)
    aggiorna(app_dsn, k, "state = 'consegnato', sent_at = %s, informed_at = %s", alle(9), alle(13))
    k.evento("arrivo", 14)


def test_isolamento(schema: str, app_dsn: str) -> None:
    (k, fine), altra = completata(schema, app_dsn), Caso(schema, app_dsn)
    rettifica(app_dsn, k)
    riapri(app_dsn, k, fine, observed_revision=2)
    passaggio(app_dsn, k)
    for t in ("visit_execution_correction", "visit_reopen_event", "assignment_handover"):
        for tenant in (altra.m.az.id, None):
            with come(app_dsn, tenant) as c:
                assert uno(c, f"SELECT count(*) FROM {t} WHERE visit_id = %s", k.v.visita) == (0,)
    with pytest.raises((*RIFIUTO, psycopg.errors.ForeignKeyViolation, psycopg.errors.InsufficientPrivilege)):
        passaggio(app_dsn, altra, visit_id=k.v.visita)


def _rettifica(owner: str, app: str) -> None:
    rettifica(app, completata(owner, app)[0])


def _riapertura(owner: str, app: str) -> None:
    k, fine = completata(owner, app)
    riapri(app, k, fine)


def _passaggio(owner: str, app: str) -> None:
    passaggio(app, Caso(owner, app))


@pytest.mark.parametrize("dato", [_rettifica, _riapertura, _passaggio])
def test_downgrade_rifiutato_anche_con_un_solo_tipo_di_dato(
    owner_dsn: str, app_dsn: str, schema: str, dato: Callable[[str, str], None]
) -> None:
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "upgrade", "head")
    dato(owner_dsn, app_dsn)
    with pytest.raises(Exception, match="downgrade 0062 rifiutato"):
        migrate.run(owner_dsn, "downgrade", "0061")
    assert versione(owner_dsn) == VERSIONE_TESTA


def test_downgrade_e_risalita_senza_dati_nuovi(owner_dsn: str, app_dsn: str, schema: str) -> None:
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "upgrade", "head")
    completata(owner_dsn, app_dsn)  # una visita chiusa come prima non lo impedisce

    def funzione() -> str:
        with psycopg.connect(owner_dsn) as c:
            return str(
                uno(c, "SELECT pg_get_functiondef('visit_execution_event_applica()'::regprocedure)")[0]
            )

    nuova = funzione()
    migrate.run(owner_dsn, "downgrade", "0061")
    with psycopg.connect(owner_dsn) as c:
        assert uno(c, "SELECT to_regclass('assignment_handover'), to_regclass('visit_reopen_event')") == (
            None,
            None,
        )
        assert uno(
            c,
            "SELECT count(*) FROM pg_proc WHERE proname IN ('assignment_handover_controllo', 'visit_execution_nuova_revisione')",
        ) == (0,)
        assert uno(
            c,
            "SELECT count(*) FROM information_schema.columns WHERE column_name IN ('reopened_at', 'received_hash', 'corrected')",
        ) == (0,)
        assert uno(
            c,
            "SELECT pg_get_constraintdef(oid) LIKE '%%non_eseguibile%%' FROM pg_constraint WHERE conname = 'sync_conflict_conflict_code_check'",
        ) == (False,)
    assert "assignment_handover" not in funzione() and "reopened_at" not in funzione()
    migrate.run(owner_dsn, "upgrade", "head")
    assert funzione() == nuova
    _pulisci(owner_dsn)
