"""Migrazione 0058: assenze degli operatori, mezzo immobilizzato, scenari su piu visite, ritardi e controlli (W-STA-004, W-STA-010,
W-VEH-005, W-OPT-014, W-HUB-034; DEC-136..140; DoR M07 §9). Ogni prova negativa ha il suo positivo. Ruolo applicativo, dati
SINTETICI."""

# ruff: noqa: E501, S608 (SQL lungo nei test)
from __future__ import annotations

import importlib
import uuid
from collections.abc import Callable, Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import (
    assenze,
    conflitti,
    controlli,
    fattibilita_corrente,
    migrate,
    riesame,
    ritardi_giro,
    scenari,
)
from tests.operatori_ambiente import inserisci_operatore
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import Mondo, come

NUOVE = ("operator_unavailability", "scenario_visit", "visit_delay_report", "visit_eta", "planning_check")


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def test_gli_elenchi_della_migrazione_sono_quelli_del_codice() -> None:
    m = importlib.import_module("hcm_backend.migrations.versions.0058_assenze_scenari")
    assert m.MOTIVI == fattibilita_corrente.MOTIVI
    assert set(m.MOTIVI) - {"non_valutata"} | set(m.SCADENZE) == set(conflitti.CAUSE)
    senza_causa = {"conferma", "riesame", "scadenza", "migrazione", "ritardo", "controllo"}
    assert set(m.ORIGINI) == set(conflitti.CAUSA_DA_ORIGINE) | senza_causa
    assert (*m.MOTIVI_ASSENZA, "fine_turno_anticipata") == assenze.MOTIVI  # 0063
    assert (m.MOTIVI_RITARDO, m.ESITI_RITARDO) == (ritardi_giro.MOTIVI, ritardi_giro.ESITI)
    assert m.TIPI_CONTROLLO == controlli.TIPI
    assert m.CODICI_SCENARIO == scenari.CODICI
    # i motivi del riesame, cresciuti con quelli delle visite
    assert riesame.MOTIVI_ATTESA == (*m.MOTIVI, *m.SOLO_ATTESA)


def _assenza(c: psycopg.Connection[Any], m: Mondo, op: uuid.UUID, motivo: str = "altro", da: str = "now()", **x: Any) -> uuid.UUID:  # fmt: skip
    i = uuid.uuid4()
    c.execute(
        f"INSERT INTO operator_unavailability (id, tenant_id, site_id, operator_id, period, reason_code, created_by) "
        f"VALUES (%s, %s, %s, %s, tstzrange({da}, {x.get('a', 'NULL')}, '[)'), %s, %s)",
        (i, m.az.id, x.get("sede", m.az.s1), op, motivo, m.ua),
    )
    return i


@pytest.mark.db
def test_assenze_invarianti_e_isolamento(schema: str, app_dsn: str) -> None:
    m, altra = Mondo(schema, app_dsn), Mondo(schema, app_dsn)
    op = inserisci_operatore(schema, m.az.id, m.az.s1, "A58")
    estraneo = inserisci_operatore(schema, altra.az.id, altra.az.s1, "B58")
    with come(app_dsn, m.az.id) as c:
        i = _assenza(c, m, op)
        c.commit()

    def rifiuta(sql_: str | Callable[[psycopg.Connection[Any]], object], *classi: type[Exception]) -> None:
        with come(app_dsn, m.az.id) as c, pytest.raises(classi or psycopg.errors.CheckViolation):
            if callable(sql_):
                sql_(c)
            else:
                c.execute(sql_)

    rifiuta(lambda c: _assenza(c, m, op, "malattia"))  # nessun motivo di salute
    rifiuta(lambda c: _assenza(c, m, op, "recupero_mezzo"))  # solo con il fermo che lo causa
    rifiuta(lambda c: _assenza(c, m, op, da="now() - interval '1 day'"))
    rifiuta(lambda c: _assenza(c, m, estraneo), psycopg.errors.ForeignKeyViolation)
    rifiuta(f"UPDATE operator_unavailability SET period = tstzrange(lower(period), lower(period) + interval '1 microsecond') WHERE id = '{i}'")  # fmt: skip
    for sql_ in (
        "DELETE FROM operator_unavailability",
        "TRUNCATE operator_unavailability",
        "UPDATE operator_unavailability SET reason_code = 'altro'",
        "UPDATE scenario_visit SET reason_codes = '{}'",
        "DELETE FROM visit_eta",
        "UPDATE visit_delay_report SET outcome = 'assorbito'",
        "UPDATE planning_check SET visits_checked = 0",
    ):
        rifiuta(sql_, psycopg.errors.InsufficientPrivilege)
    with come(app_dsn, altra.az.id) as c:  # l'altra azienda non vede nulla
        for t in NUOVE:
            assert uno(c, f"SELECT count(*) FROM {t}") == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # RLS: non si scrive per un'altra azienda
            c.execute(
                "INSERT INTO operator_unavailability (id, tenant_id, site_id, operator_id, period, reason_code, created_by) "
                "VALUES (gen_random_uuid(), %s, %s, %s, tstzrange(now(), NULL), 'altro', %s)",
                (m.az.id, m.az.s1, op, m.ua),
            )
    with psycopg.connect(app_dsn) as c:  # senza contesto: niente
        for t in NUOVE:
            assert uno(c, f"SELECT count(*) FROM {t}") == (0,)
    with come(app_dsn, m.az.id) as c:
        c.execute("UPDATE operator_unavailability SET period = tstzrange(lower(period), clock_timestamp() + interval '1 second'), ended_early_at = now(), ended_early_by = %s WHERE id = %s", (m.ua, i))  # fmt: skip
        c.commit()


@pytest.mark.db
def test_controllo_programmato_uno_solo_e_solo_con_un_job(schema: str, app_dsn: str) -> None:
    m = Mondo(schema, app_dsn)

    def scrivi(c: psycopg.Connection[Any], tipo: str, by: uuid.UUID | None) -> None:
        c.execute(
            "INSERT INTO planning_check (id, tenant_id, site_id, service_date, kind, observed_revision, visits_checked, visits_to_fix, "
            "pending_occurrences, requested_by, started_at) VALUES (gen_random_uuid(), %s, %s, '2030-06-03', %s, 0, 0, 0, 0, %s, now())",
            (m.az.id, m.az.s1, tipo, by),
        )

    for tipo, by in (("giorno_prima", None), ("giorno_prima", m.ua), ("manuale", None), ("settimanale", m.ua)):  # fmt: skip
        with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            scrivi(c, tipo, by)
    with come(app_dsn, m.az.id) as c:
        scrivi(c, "manuale", m.ua)
        scrivi(c, "manuale", m.ua)
        c.commit()


@pytest.mark.db
def test_ritorno_rifiutato_con_dati_nuovi_e_riuscito_senza(schema: str, app_dsn: str) -> None:
    m = Mondo(schema, app_dsn)
    op = inserisci_operatore(schema, m.az.id, m.az.s1, "C58")
    with come(app_dsn, m.az.id) as c:
        _assenza(c, m, op)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0058 rifiutato"):
        migrate.run(schema, "downgrade", "0057")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
    migrate.run(schema, "downgrade", "0057")
    with psycopg.connect(schema) as c:
        for t in NUOVE:
            assert uno(c, f"SELECT to_regclass('{t}')") == (None,)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
