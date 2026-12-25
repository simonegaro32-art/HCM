"""Migrazione 0053: giri con piu visite (W-OPT-007, W-OPT-009; DEC-119, DEC-121; DoR M07 §4). Giri uniti dello stesso
ambito, costo anche negativo, causa `ricomposizione` e occupazioni RIPORTATE: solo dentro il tempo che la stessa risorsa
libera nella stessa transazione. Ogni prova negativa ha il suo positivo. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, S608 (SQL lungo nei test; nomi fissi)
from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova
from tests.operatori_ambiente import inserisci_operatore
from tests.test_migrazione_0049 import _pulisci, uno, versione, visita_ok
from tests.test_migrazione_0050 import proposta
from tests.test_prodotto_unico import vietati
from tests.veicoli_ambiente import inserisci_veicolo
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import INIZIO, Mondo, Visita, come

pytestmark = pytest.mark.db
CHECK = psycopg.errors.CheckViolation
PARTENZA, RIENTRO = INIZIO - timedelta(minutes=10), INIZIO + timedelta(minutes=40)
RISORSE = {"operator_commitment": "operator_id", "vehicle_commitment": "vehicle_id"}


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    _pulisci(schema)


@pytest.fixture
def m(schema: str, app_dsn: str) -> Mondo:
    return Mondo(schema, app_dsn)


def cambio(c: psycopg.Connection[Any], m: Mondo, p: Any, occ: Any, *giri: Any) -> None:
    uno_, due = (*giri, None, None)[:2]
    c.execute(
        "INSERT INTO proposal_change (tenant_id, site_id, proposal_id, occurrence_id, proposed_start, duration_s, vehicle_id, "
        "planned_departure, planned_return, joined_block_id, second_joined_block_id) VALUES (%s, %s, %s, %s, %s, 1800, %s, %s, %s, %s, %s)",
        (m.az.id, m.az.s1, p, occ, INIZIO, m.veicolo, PARTENZA, RIENTRO, uno_, due),
    )


def revisione(c: psycopg.Connection[Any], m: Mondo, causa: str, proposta_: Any = None) -> Any:
    return uno(
        c,
        "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by, source_proposal_id, reason_code) "
        "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
        m.az.id, m.az.s1, causa, m.ua, proposta_, "altro" if causa == "modifica" else None,
    )[0]  # fmt: skip


def libera(c: psycopg.Connection[Any], m: Mondo, v: Visita) -> None:
    for tabella, riga in (("operator_commitment", v.occ_operatore), ("vehicle_commitment", v.occ_veicolo)):
        c.execute(f"UPDATE {tabella} SET active = false, deactivated_by = %s WHERE id = %s", (m.ua, riga))


def occupa(
    c: psycopg.Connection[Any], m: Mondo, tabella: str, risorsa: Any, rev: Any, da: datetime, a: datetime,
    viene_da: Visita | None = None,
) -> None:  # fmt: skip
    """Un impegno con il suo blocco, in cui passa la visita `viene_da` (revisione nuova che supera la sua); qui si prova il trigger, la completezza del giro (differita) e di 0047."""
    mezzo = risorsa if tabella == "vehicle_commitment" else m.veicolo
    blocco = uno(
        c,
        "INSERT INTO route_block (tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, planned_return, "
        "start_anchor_kind, end_anchor_kind) VALUES (%s, %s, %s, %s, %s, %s, 'sede', 'sede') RETURNING id",
        m.az.id, m.az.s1, rev, mezzo, da, a,
    )[0]  # fmt: skip
    if viene_da is not None:
        c.execute(
            "UPDATE visit_schedule_revision SET state = 'superata' WHERE id = %s", (viene_da.rev_visita,)
        )
        nuova = uno(
            c,
            "INSERT INTO visit_schedule_revision (tenant_id, site_id, visit_id, schedule_revision_id, agreement_revision_id, "
            "state, feasibility_at_commit, supersedes_id) VALUES (%s, %s, %s, %s, %s, 'corrente', 'fattibile', %s) RETURNING id",
            m.az.id, m.az.s1, viene_da.visita, rev, viene_da.accordo, viene_da.rev_visita,
        )[0]  # fmt: skip
        c.execute(
            "INSERT INTO route_stop (tenant_id, site_id, route_block_id, stop_order, kind, visit_schedule_revision_id, planned_arrival) "
            "VALUES (%s, %s, %s, 2, 'visita', %s, %s)",
            (m.az.id, m.az.s1, blocco, nuova, INIZIO),
        )
    if tabella == "operator_commitment":
        c.execute(
            "INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role) VALUES (%s, %s, %s, %s, 'conducente')",
            (m.az.id, m.az.s1, blocco, risorsa),
        )
    c.execute(
        f"INSERT INTO {tabella} (tenant_id, site_id, {RISORSE[tabella]}, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
        "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), %s, %s, %s)",
        (m.az.id, m.az.s1, risorsa, da, a, m.ua, rev, blocco),
    )


def ferma_risorse(m: Mondo) -> None:
    """Dopo la conferma il mezzo si ferma e l'operatore non e piu attivo."""
    with come(m.owner, m.az.id) as c:
        c.execute(
            "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, created_by) "
            "VALUES (%s, %s, tstzrange(%s, %s, '[)'), 'manutenzione', %s)",
            (m.az.id, m.veicolo, PARTENZA - timedelta(hours=5), RIENTRO + timedelta(hours=5), m.ua),
        )
        c.execute(
            "UPDATE operator SET status = 'non_attivo', status_reason_code = 'cessazione_rapporto' WHERE id = %s",
            (m.ops[0],),
        )
        c.commit()


def test_colonne_vincoli_privilegi_e_nomi(schema: str, app_dsn: str, m: Mondo) -> None:
    assert versione(schema) == VERSIONE_TESTA
    colonne = ["joined_block_id", "second_joined_block_id"]
    with come(schema, m.az.id) as c:
        for col in colonne:
            assert uno(c, "SELECT has_column_privilege('hcm_runtime', 'proposal_change', %s, 'INSERT'), "
                       "has_column_privilege('hcm_runtime', 'proposal_change', %s, 'UPDATE')", col, col) == (True, False)  # fmt: skip
        nomi = [
            r[0]
            for r in c.execute(
                "SELECT conname FROM pg_constraint WHERE conrelid = 'proposal_change'::regclass"
            )
        ]
        assert vietati(nomi + colonne) == [] and any("giri_uniti" in n for n in nomi)
    a, b = visita_ok(m), visita_ok(m, "2031-06-04")
    occ, rid, _ = m.occorrenza("2031-06-05")
    for giri in ((), (a.blocco,), (a.blocco, b.blocco)):  # positivi
        with come(app_dsn, m.az.id) as c:
            cambio(c, m, proposta(c, m, rid), occ, *giri)
    for giri in ((None, b.blocco), (a.blocco, a.blocco)):
        with come(app_dsn, m.az.id) as c, pytest.raises(CHECK):
            cambio(c, m, proposta(c, m, rid), occ, *giri)
    altro = Mondo(schema, app_dsn)
    fuori = visita_ok(altro)
    for giro in (fuori.blocco, uuid.uuid4()):  # il giro di un'altra azienda non si puo citare
        with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
            cambio(c, m, proposta(c, m, rid), occ, giro)
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")


def test_costo_negativo_e_ricomposizione_senza_proposta(app_dsn: str, m: Mondo) -> None:
    _, rid, _ = m.occorrenza("2031-06-05")
    with come(app_dsn, m.az.id) as c:
        p = proposta(c, m, rid)
        run = uno(c, "SELECT run_id FROM planning_proposal WHERE id = %s", p)[0]
        c.execute(
            "INSERT INTO planning_proposal (tenant_id, site_id, run_id, rank, kind, feasibility_result, metric_l, expires_at, digest) "
            "VALUES (%s, %s, %s, 2, 'slot', 'fattibile', -7, now() + interval '15 minutes', %s)",
            (m.az.id, m.az.s1, run, "c" * 64),
        )
        c.commit()
        revisione(c, m, "ricomposizione")
        with pytest.raises(CHECK):
            revisione(c, m, "ricomposizione", p)


@pytest.mark.parametrize("tabella", list(RISORSE))
def test_occupazione_riportata_solo_dentro_il_tempo_liberato_ora(
    app_dsn: str, m: Mondo, tabella: str
) -> None:
    v = visita_ok(m)
    ferma_risorse(m)
    risorsa = m.veicolo if tabella == "vehicle_commitment" else m.ops[0]
    stretto = (PARTENZA + timedelta(minutes=5), RIENTRO)
    with come(app_dsn, m.az.id) as c:  # positivo: stesso tempo o meno, risorsa ferma
        libera(c, m, v)
        occupa(c, m, tabella, risorsa, revisione(c, m, "ricomposizione"), *stretto, v)
        c.rollback()
    with come(app_dsn, m.az.id) as c:  # un giro che non viene da quello liberato non eredita il suo tempo
        libera(c, m, v)
        with pytest.raises(psycopg.Error, match="non"):
            occupa(c, m, tabella, risorsa, revisione(c, m, "ricomposizione"), *stretto)
        c.rollback()
    for causa, periodo in (
        ("modifica", stretto),  # un impegno nuovo resta vietato
        ("conferma", stretto),
        ("ricomposizione", (PARTENZA - timedelta(minutes=1), RIENTRO)),  # un minuto di tempo nuovo
        ("ricomposizione", (PARTENZA, RIENTRO + timedelta(minutes=1))),
    ):
        with come(app_dsn, m.az.id) as c:
            libera(c, m, v)
            rev = revisione(c, m, causa)
            with pytest.raises(psycopg.Error) as e:
                occupa(c, m, tabella, risorsa, rev, *periodo, v)
            assert e.value.sqlstate not in ("23P01", "23503", "42501"), (
                causa,
                e.value,
            )  # lo ferma la regola, non una sovrapposizione
            c.rollback()
    with come(app_dsn, m.az.id) as c:  # senza liberare nulla
        with pytest.raises(psycopg.Error):
            occupa(
                c,
                m,
                tabella,
                risorsa,
                revisione(c, m, "ricomposizione"),
                RIENTRO,
                RIENTRO + timedelta(minutes=10),
                v,
            )
        c.rollback()


def test_occupazione_liberata_in_un_altra_transazione_o_di_un_altra_risorsa_non_vale(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    v = visita_ok(m)
    altro_mezzo = inserisci_veicolo(m.owner, m.az.id, m.az.s1, "MZALTRO", "ZALTRO1")
    altro_op = inserisci_operatore(m.owner, m.az.id, m.az.s1, "OPALTRO")
    ferma_risorse(m)
    with come(m.owner, m.az.id) as c:
        c.execute("UPDATE vehicle SET status = 'non_attivo' WHERE id = %s", (altro_mezzo,))
        c.execute(
            "UPDATE operator SET status = 'non_attivo', status_reason_code = 'cessazione_rapporto' WHERE id = %s",
            (altro_op,),
        )
        c.commit()
    for tabella, risorsa in (("vehicle_commitment", altro_mezzo), ("operator_commitment", altro_op)):
        with come(app_dsn, m.az.id) as c:
            libera(c, m, v)
            rev = revisione(c, m, "ricomposizione")
            with pytest.raises(psycopg.Error, match="non"):
                occupa(c, m, tabella, risorsa, rev, PARTENZA, RIENTRO, v)
            c.rollback()
    with come(
        schema, m.az.id
    ) as c:  # liberata prima, in un'altra transazione (come proprietario: 0047 non lo permette al resto)
        c.execute("ALTER TABLE vehicle_commitment DISABLE TRIGGER USER")
        c.execute(
            "UPDATE vehicle_commitment SET active = false, deactivated_by = %s, deactivated_at = now() WHERE id = %s",
            (m.ua, v.occ_veicolo),
        )
        c.execute("ALTER TABLE vehicle_commitment ENABLE TRIGGER USER")
        c.commit()
    with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.Error):
        occupa(c, m, "vehicle_commitment", m.veicolo, revisione(c, m, "ricomposizione"), PARTENZA, RIENTRO, v)


def test_downgrade_rifiutato_con_giri_uniti_e_su_giu_su(schema: str, app_dsn: str, m: Mondo) -> None:
    a = visita_ok(m)
    occ, rid, _ = m.occorrenza("2031-06-05")
    with come(app_dsn, m.az.id) as c:
        cambio(c, m, proposta(c, m, rid), occ, a.blocco)
        c.commit()
    azienda_nuova(schema)
    with pytest.raises(Exception, match="downgrade 0053 rifiutato"):
        migrate.run(schema, "downgrade", "0052")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
    corpi = "SELECT string_agg(pg_get_functiondef(p.oid), '' ORDER BY proname) FROM pg_proc p WHERE proname LIKE '%%commitment_invarianti'"
    with psycopg.connect(schema) as c:
        prima = uno(c, corpi)[0]
    assert "impegno riportato" in prima
    migrate.run(schema, "downgrade", "0052")
    with psycopg.connect(schema) as c:
        assert "impegno riportato" not in uno(c, corpi)[0]
    migrate.run(schema, "upgrade", "head")
    with psycopg.connect(schema) as c:
        assert uno(c, corpi)[0] == prima
