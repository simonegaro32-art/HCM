"""Migrazione 0050: modifiche assistite (W-HUB-009, W-HUB-003, W-REQ-009, W-HUB-030; DEC-105; DoR M06 §9.2).

Le prove negative scrivono col RUOLO APPLICATIVO e col contesto dell'azienda: una modifica incompleta, basata su una
revisione vecchia o che lascia occupate le risorse di prima non passa nemmeno saltando il servizio. Dati SINTETICI."""

# ruff: noqa: E501 (righe lunghe di SQL)
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.pazienti_ambiente import svuota_pazienti_di_prova
from tests.test_migrazione_0049 import _pulisci, uno, versione, visita_ok
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import Mondo, come

pytestmark = pytest.mark.db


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


def proposta(c: psycopg.Connection[Any], m: Mondo, richiesta: uuid.UUID, tipo: str = "manuale") -> uuid.UUID:
    ora = datetime(2031, 6, 1, 8, 0, tzinfo=UTC)
    dg = hashlib.sha256(b"x").hexdigest()
    corsa = uno(
        c,
        "INSERT INTO optimization_run (tenant_id, site_id, request_id, run_kind, reference_at, input_digest, algorithm_version, result_class, started_at, finished_at, created_by) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'prova', 'FEASIBLE', %s, %s, %s) RETURNING id",
        m.az.id, m.az.s1, richiesta, "manuale" if tipo == "manuale" else "slot_singolo", ora, dg, ora, ora, m.ua,
    )  # fmt: skip
    p = uno(
        c,
        "INSERT INTO planning_proposal (tenant_id, site_id, run_id, rank, kind, feasibility_result, metric_l, expires_at, digest) "
        "VALUES (%s, %s, %s, 1, %s, 'fattibile', 20, now() + interval '15 minutes', %s) RETURNING id",
        m.az.id, m.az.s1, corsa[0], tipo, dg,
    )  # fmt: skip
    return uuid.UUID(str(p[0]))


def cambio(
    c: psycopg.Connection[Any],
    m: Mondo,
    p: uuid.UUID,
    occ: uuid.UUID,
    visita: uuid.UUID | None = None,
    base: uuid.UUID | None = None,
    indirizzo: uuid.UUID | None = None,
) -> None:
    c.execute(
        "INSERT INTO proposal_change (tenant_id, site_id, proposal_id, occurrence_id, proposed_start, duration_s, vehicle_id, planned_departure, planned_return, visit_id, base_schedule_revision_id, source_address_id) "
        "VALUES (%s, %s, %s, %s, '2031-06-03 08:00+00', 1800, %s, '2031-06-03 07:50+00', '2031-06-03 08:40+00', %s, %s, %s)",
        (m.az.id, m.az.s1, p, occ, m.veicolo, visita, base, indirizzo),
    )


def revisione(
    c: psycopg.Connection[Any], m: Mondo, causa: str = "modifica", motivo: str | None = "altro"
) -> uuid.UUID:
    r = uno(
        c,
        "INSERT INTO schedule_revision (tenant_id, site_id, cause, reason_code, approved_by) VALUES (%s, %s, %s, %s, %s) RETURNING id",
        m.az.id, m.az.s1, causa, motivo, m.ua,
    )  # fmt: skip
    return uuid.UUID(str(r[0]))


def test_versione_di_testa_e_colonne(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        colonne = {
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'proposal_change'"
            )
        }
        assert {"visit_id", "base_schedule_revision_id", "source_address_id"} <= colonne
        # nessun nuovo UPDATE o DELETE concesso: le righe restano di sola aggiunta
        for tabella in ("proposal_change", "schedule_revision"):
            for p in ("UPDATE", "DELETE", "TRUNCATE"):
                assert uno(c, "SELECT has_table_privilege('hcm_runtime', %s, %s)", tabella, p) == (False,)
        assert uno(c, "SELECT has_any_column_privilege('hcm_runtime', 'proposal_change', 'UPDATE')") == (
            False,
        )


def test_una_proposta_manuale_ha_un_solo_cambio_e_solo_lei_cambia_una_visita(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    altra, _, _ = m.occorrenza("2031-06-04")
    with come(app_dsn, m.az.id) as c:
        p = proposta(c, m, v.richiesta)
        cambio(c, m, p, v.occorrenza, v.visita, v.rev_visita, m.indirizzo)
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation, match="una sola visita"):
            cambio(c, m, p, altra)
        c.rollback()
    with come(app_dsn, m.az.id) as c:
        p = proposta(c, m, v.richiesta, "slot")
        with pytest.raises(psycopg.errors.CheckViolation, match="solo una proposta manuale"):
            cambio(c, m, p, v.occorrenza, v.visita, v.rev_visita)


def test_visita_e_base_insieme_e_della_stessa_visita(app_dsn: str, m: Mondo) -> None:
    v, w = visita_ok(m), visita_ok(m, "2031-06-04")
    casi: list[tuple[dict[str, Any], type[psycopg.Error]]] = [
        ({"visita": v.visita}, psycopg.errors.CheckViolation),
        ({"base": v.rev_visita}, psycopg.errors.CheckViolation),
        ({"indirizzo": m.indirizzo}, psycopg.errors.CheckViolation),
        ({"visita": v.visita, "base": w.rev_visita}, psycopg.errors.ForeignKeyViolation),
        ({"visita": w.visita, "base": w.rev_visita}, psycopg.errors.ForeignKeyViolation),  # altra occorrenza
        (
            {"visita": v.visita, "base": v.rev_visita, "indirizzo": uuid.uuid4()},
            psycopg.errors.ForeignKeyViolation,
        ),
    ]
    for argomenti, errore in casi:
        with come(app_dsn, m.az.id) as c:
            p = proposta(c, m, v.richiesta)
            with pytest.raises(errore):
                cambio(c, m, p, v.occorrenza, **argomenti)
                c.commit()


def test_una_modifica_ha_un_motivo_dell_elenco_e_una_conferma_no(app_dsn: str, m: Mondo) -> None:
    for causa, motivo, ok in (
        ("modifica", "richiesta_paziente", True),
        ("modifica", None, False),
        ("modifica", "testo libero", False),
        ("conferma", "altro", False),
        ("altro", None, False),
    ):
        with come(app_dsn, m.az.id) as c:
            if ok:
                revisione(c, m, causa, motivo)
            else:
                with pytest.raises(psycopg.errors.CheckViolation):
                    revisione(c, m, causa, motivo)


def test_verifica_col_paziente_usata_da_un_solo_accordo(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        nuovo = uuid.uuid4()
        c.execute(
            "INSERT INTO visit_address_snapshot (id, tenant_id, site_id, source_address_id, street, civic, city) VALUES (%s, %s, %s, %s, 'Via Prova', '1', 'Cittaprova')",
            (nuovo, m.az.id, m.az.s1, m.indirizzo),
        )
        with pytest.raises(psycopg.errors.UniqueViolation, match="verification_key"):
            c.execute(
                "INSERT INTO visit_agreement_revision (tenant_id, site_id, visit_id, revision_no, agreed_start, duration_s, service_revision_id, address_snapshot_id, patient_verification_id, confirmed_by) "
                "SELECT tenant_id, site_id, visit_id, 2, agreed_start, 3600, service_revision_id, %s, patient_verification_id, confirmed_by FROM visit_agreement_revision WHERE id = %s",
                (nuovo, v.accordo),
            )


def _nuova_revisione_visita(
    c: psycopg.Connection[Any], m: Mondo, v: Any, sostituisce: uuid.UUID | None
) -> uuid.UUID:
    """Supera la revisione corrente e ne scrive una nuova che dichiara di sostituire `sostituisce`."""
    nuova = uuid.uuid4()
    c.execute("UPDATE visit_schedule_revision SET state = 'superata' WHERE id = %s", (v.rev_visita,))
    c.execute(
        "INSERT INTO visit_schedule_revision (id, tenant_id, site_id, visit_id, schedule_revision_id, agreement_revision_id, state, feasibility_at_commit, supersedes_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'corrente', 'fattibile', %s)",
        (nuova, m.az.id, m.az.s1, v.visita, revisione(c, m), v.accordo, sostituisce),
    )
    c.execute("UPDATE visit SET current_schedule_revision_id = %s WHERE id = %s", (nuova, v.visita))
    return nuova


def test_la_nuova_revisione_deve_sostituire_quella_corrente(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        _nuova_revisione_visita(c, m, v, None)
        with pytest.raises(psycopg.errors.CheckViolation, match="deve sostituire quella corrente"):
            c.execute("SET CONSTRAINTS visit_revisione_in_catena IMMEDIATE")


def test_le_risorse_della_revisione_superata_si_liberano(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        _nuova_revisione_visita(c, m, v, v.rev_visita)
        c.execute("SET CONSTRAINTS visit_revisione_in_catena IMMEDIATE")  # la catena e giusta
        with pytest.raises(psycopg.errors.CheckViolation, match="restano occupate"):
            c.execute("SET CONSTRAINTS visit_risorse_liberate IMMEDIATE")
    with come(app_dsn, m.az.id) as c:  # basta una delle due occupazioni ancora attiva
        _nuova_revisione_visita(c, m, v, v.rev_visita)
        c.execute(
            "UPDATE operator_commitment SET active = false, deactivated_by = %s WHERE route_block_id = %s",
            (m.ua, v.blocco),
        )
        with pytest.raises(psycopg.errors.CheckViolation, match="restano occupate"):
            c.execute("SET CONSTRAINTS visit_risorse_liberate IMMEDIATE")
    with come(app_dsn, m.az.id) as c:  # contesto cambiato prima del controllo: mai un via libera silenzioso
        _nuova_revisione_visita(c, m, v, v.rev_visita)
        c.execute("SELECT set_config('hcm.tenant_id', '', false)")
        with pytest.raises(psycopg.errors.CheckViolation, match="contesto"):
            c.execute("SET CONSTRAINTS visit_risorse_liberate IMMEDIATE")


def test_rls_un_altra_azienda_non_vede_e_non_scrive(schema: str, app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    altro = Mondo(schema, app_dsn)
    with come(app_dsn, m.az.id) as c:
        p = proposta(c, m, v.richiesta)
        cambio(c, m, p, v.occorrenza, v.visita, v.rev_visita)
        c.commit()
    with come(app_dsn, altro.az.id) as c:
        assert uno(c, "SELECT count(*) FROM proposal_change WHERE visit_id IS NOT NULL") == (0,)
        with pytest.raises(psycopg.Error):
            cambio(c, m, p, v.occorrenza, v.visita, v.rev_visita)


def test_downgrade_rifiuta_con_dati_e_su_giu_su(schema: str, app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        p = proposta(c, m, v.richiesta)
        cambio(c, m, p, v.occorrenza, v.visita, v.rev_visita)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0050 rifiutato"):
        migrate.run(schema, "downgrade", "0049")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
    svuota_pazienti_di_prova(schema)
    migrate.run(schema, "downgrade", "0049")
    with psycopg.connect(schema) as c:
        assert uno(
            c, "SELECT count(*) FROM information_schema.columns WHERE table_name = 'proposal_change' AND column_name = 'visit_id'"
        ) == (0,)  # fmt: skip
        assert uno(
            c, "SELECT count(*) FROM pg_proc WHERE proname IN ('visit_risorse_liberate', 'visit_revisione_in_catena', 'proposal_change_manuale')"
        ) == (0,)  # fmt: skip
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
