"""Migrazione 0056: urgenze sul territorio (W-URG-001, W-URG-002; DEC-129...132; DoR M07 §7). Ogni prova negativa ha il suo
positivo. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import importlib
import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import fattibilita_corrente, migrate, riesame
from tests.test_migrazione_0047 import _proposta
from tests.test_migrazione_0049 import _pulisci, corsa, uno, versione, visita_ok
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import INIZIO, Mondo, come

pytestmark = pytest.mark.db
MIN = timedelta(minutes=1)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def m(schema: str, app_dsn: str) -> Iterator[Mondo]:
    yield Mondo(schema, app_dsn)
    _pulisci(schema)


def urgente(
    c: psycopg.Connection[Any], m: Mondo, livello: str | None = "territorio", kind: str = "urgente"
) -> uuid.UUID:
    run, _ = _proposta(c, m, tipo="urgente")
    r = uno(
        c,
        "INSERT INTO planning_proposal (tenant_id, site_id, run_id, rank, kind, search_level, feasibility_result, metric_l, expires_at, digest) "
        "VALUES (%s, %s, %s, 2, %s, %s, 'fattibile', 19, now() + interval '15 minutes', %s) RETURNING id",
        m.az.id, m.az.s1, run, kind, livello, "c" * 64,
    )  # fmt: skip
    return uuid.UUID(str(r[0]))


def impatto(
    c: psycopg.Connection[Any], m: Mondo, proposta: uuid.UUID, visita: uuid.UUID, *,
    concordato: datetime = INIZIO, prima: datetime = INIZIO, minuti: int = 20, ritardo_s: int | None = None,
    soglia_min: int = 30,
) -> uuid.UUID:  # fmt: skip
    r = uno(
        c,
        "INSERT INTO urgent_impact (tenant_id, site_id, proposal_id, affected_visit_id, agreed_start, previous_start, predicted_start, predicted_delay_s, threshold_s) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
        m.az.id, m.az.s1, proposta, visita, concordato, prima, concordato + minuti * MIN,
        minuti * 60 if ritardo_s is None else ritardo_s, soglia_min * 60,
    )  # fmt: skip
    return uuid.UUID(str(r[0]))


def verifica(c: psycopg.Connection[Any], m: Mondo, visita: uuid.UUID, imp: uuid.UUID) -> None:
    c.execute(
        "INSERT INTO appointment_change_verification (id, tenant_id, site_id, visit_id, channel, outcome, declared_at, patient_contact_verified_by, urgent_impact_id) "
        "VALUES (gen_random_uuid(), %s, %s, %s, 'telefono', 'accettato', clock_timestamp(), %s, %s)",
        (m.az.id, m.az.s1, visita, m.ua, imp),
    )


def accetta(c: psycopg.Connection[Any], m: Mondo, proposta: uuid.UUID, v: Any) -> None:
    c.execute(
        "INSERT INTO proposal_acceptance (tenant_id, site_id, proposal_id, approver, account_id, idempotency_key, body_hash, committed_schedule_revision_id, revalidated) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, true)",
        (m.az.id, m.az.s1, proposta, m.ua, m.ua, str(uuid.uuid4()), "d" * 64, v.revisione),
    )


def rifiutato(c: psycopg.Connection[Any], errore: type[Exception], fai: Any) -> None:
    c.execute("SAVEPOINT prova")
    with pytest.raises(errore):
        fai()
    c.execute("ROLLBACK TO SAVEPOINT prova")


def test_il_livello_di_ricerca_solo_e_sempre_per_una_proposta_urgente(m: Mondo, app_dsn: str) -> None:
    m.occorrenza()
    with come(app_dsn, m.az.id) as c:
        for livello in ("territorio", "sede"):
            urgente(c, m, livello)
        for altro, kind in ((None, "urgente"), ("riorganizzazione", "urgente"), ("sede", "slot")):
            rifiutato(c, psycopg.errors.CheckViolation, lambda x=altro, k=kind: urgente(c, m, x, k))
        urgente(c, m, None, "slot")


def test_impatto_entro_la_soglia_coerente_e_di_sola_aggiunta(m: Mondo, app_dsn: str, schema: str) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        p, dalla_sede = urgente(c, m), urgente(c, m, "sede")
        no: list[tuple[uuid.UUID, dict[str, Any]]] = [
            (dalla_sede, {}),  # dalla sede nessuno ritarda
            (p, {"minuti": 31}),
            (p, {"ritardo_s": 60}),
            (p, {"minuti": 61, "soglia_min": 61}),  # il tetto di 60 minuti non e solo nel codice
            (p, {"prima": INIZIO + 20 * MIN}),  # non e piu tardi di prima
            (p, {"prima": INIZIO - MIN}),
        ]
        for prop, extra in no:
            rifiutato(
                c, psycopg.errors.CheckViolation, lambda q=prop, e=extra: impatto(c, m, q, v.visita, **e)
            )
        rifiutato(c, psycopg.errors.ForeignKeyViolation, lambda: impatto(c, m, p, uuid.uuid4()))
        impatto(c, m, p, v.visita, minuti=30)
        rifiutato(c, psycopg.errors.UniqueViolation, lambda: impatto(c, m, p, v.visita, minuti=10))
        for sql in ("UPDATE urgent_impact SET threshold_s = 9999", "DELETE FROM urgent_impact"):
            rifiutato(c, psycopg.errors.InsufficientPrivilege, lambda s=sql: c.execute(s))
        c.commit()
    with come(schema, m.az.id) as c:  # anche al proprietario
        for sql in ("UPDATE urgent_impact SET threshold_s = 9999", "DELETE FROM urgent_impact", "TRUNCATE urgent_impact CASCADE"):  # fmt: skip
            rifiutato(c, psycopg.Error, lambda s=sql: c.execute(s))
    altra = Mondo(schema, app_dsn)
    for chi in (altra.az.id, None):
        with come(app_dsn, chi) as c:
            assert uno(c, "SELECT count(*) FROM urgent_impact") == (0,)


def test_non_si_accetta_una_proposta_senza_la_verifica_di_ogni_ritardo(m: Mondo, app_dsn: str) -> None:
    v, w = visita_ok(m), visita_ok(m, "2031-06-04")
    with come(app_dsn, m.az.id) as c:
        p = urgente(c, m)
        i = impatto(c, m, p, v.visita)
        j = impatto(c, m, p, w.visita, concordato=INIZIO.replace(day=4), prima=INIZIO.replace(day=4))
        rifiutato(c, psycopg.errors.CheckViolation, lambda: accetta(c, m, p, v))
        verifica(c, m, v.visita, i)
        rifiutato(c, psycopg.errors.CheckViolation, lambda: accetta(c, m, p, v))
        # la verifica parla della visita del suo impatto, e una volta sola
        rifiutato(c, psycopg.errors.ForeignKeyViolation, lambda: verifica(c, m, v.visita, j))
        rifiutato(c, psycopg.errors.UniqueViolation, lambda: verifica(c, m, v.visita, i))
        verifica(c, m, w.visita, j)
        accetta(c, m, p, v)
        accetta(c, m, urgente(c, m, "sede"), v)  # senza ritardi non serve altro
        c.commit()


def _giro_di_nuovo(c: psycopg.Connection[Any], m: Mondo, v: Any, inizio: datetime) -> None:
    """Una fermata in piu per la stessa revisione della visita, con l'inizio previsto indicato."""
    c.execute(
        "INSERT INTO route_stop (tenant_id, site_id, route_block_id, stop_order, kind, visit_schedule_revision_id, planned_arrival, planned_start, planned_departure) "
        "VALUES (%s, %s, %s, 9, 'visita', %s, %s, %s, %s)",
        (m.az.id, m.az.s1, v.blocco, v.rev_visita, inizio, inizio, inizio + 30 * MIN),
    )
    c.execute("SET CONSTRAINTS route_stop_ritardo_verificato IMMEDIATE")


def test_una_fermata_dopo_l_orario_concordato_vuole_l_impatto_verificato(m: Mondo, app_dsn: str) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        c.execute("SAVEPOINT s")
        _giro_di_nuovo(c, m, v, INIZIO)  # all'orario concordato: niente da verificare
        c.execute("ROLLBACK TO SAVEPOINT s")
        tardi = INIZIO + 20 * MIN
        rifiutato(c, psycopg.errors.CheckViolation, lambda: _giro_di_nuovo(c, m, v, tardi))
        i = impatto(c, m, urgente(c, m), v.visita)
        rifiutato(c, psycopg.errors.CheckViolation, lambda: _giro_di_nuovo(c, m, v, tardi))
        verifica(c, m, v.visita, i)
        # il paziente ha sentito QUELL'orario, non un altro
        rifiutato(c, psycopg.errors.CheckViolation, lambda: _giro_di_nuovo(c, m, v, tardi + MIN))
        _giro_di_nuovo(c, m, v, tardi)
        c.rollback()


@pytest.mark.parametrize("che_cosa", ["proposta", "ricerca", "motivo"])
def test_downgrade_fail_closed_e_ritorno(schema: str, app_dsn: str, m: Mondo, che_cosa: str) -> None:
    occ, richiesta, _ = m.occorrenza()
    with come(app_dsn, m.az.id) as c:
        if che_cosa == "proposta":
            urgente(c, m)
        elif che_cosa == "motivo":  # il riesame di un'urgenza rimasta senza orari
            c.execute(
                "INSERT INTO occurrence_review_outcome (tenant_id, site_id, occurrence_id, run_id, result_class, reason_codes, deadline_state) "
                "VALUES (%s, %s, %s, %s, 'SEARCH_EXHAUSTED_SUBDOMAIN', '{ritardo_oltre_soglia}', 'nei_termini')",
                (m.az.id, m.az.s1, occ, corsa(c, m, richiesta, "SEARCH_EXHAUSTED_SUBDOMAIN")),
            )
        else:
            _proposta(c, m, tipo="urgente")
        c.commit()
    with pytest.raises(Exception, match="downgrade 0056 rifiutato"):
        migrate.run(schema, "downgrade", "0055")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    _pulisci(schema)
    migrate.run(schema, "downgrade", "0055")
    with come(schema, None) as c:
        assert uno(c, "SELECT to_regclass('urgent_impact')") == (None,)
    migrate.run(schema, "upgrade", "head")


def test_i_motivi_del_riesame_sono_quelli_del_codice() -> None:
    m0056 = importlib.import_module("hcm_backend.migrations.versions.0056_urgenze")
    # copie congelate: i motivi arrivati dopo stanno nelle migrazioni successive (0057, 0058)
    assert set(m0056.MOTIVI) < set(fattibilita_corrente.MOTIVI)
    assert set(m0056.MOTIVI_ATTESA) < set(riesame.MOTIVI_ATTESA)
