# ruff: noqa: E501, S608 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)
"""Migrazione 0047: visite, accordi, percorsi, revisioni di calendario e proposte (W-HUB-006 parte dati; DAT-003,
DAT-019; DEC-94..98; DoR M06 §7.2). Ruoli reali non proprietari e senza BYPASSRLS. Provati: nomi senza termini vietati
(TV-CFG-006), RLS FORCE con policy unica USING e WITH CHECK (cross-tenant negativo, contesto assente = nessuna riga),
privilegi per colonna senza DELETE (nulla a manutenzione, conservazione, piattaforma), registri di sola aggiunta anche
per il proprietario, vincolo differito «visita completa» (positivo e un negativo per ogni pezzo), stati derivati di
occorrenza e richiesta (il runtime non li scrive), un'unica visita confermata per occorrenza, contatore di ambito,
revisioni, proposte a stato a senso unico, `OPTIMAL` mai ammesso, coordinate di sede, downgrade fail closed con righe
e pulito senza, nuovo upgrade. Dati sintetici. Ogni prova negativa ha il suo controllo positivo."""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.pazienti_ambiente import inserisci_paziente, svuota_pazienti_di_prova
from tests.pianificazione_ambiente import origine_di_prova, svuota_pianificazione_di_prova
from tests.richieste_ambiente import inserisci_prestazione, svuota_richieste_di_prova
from tests.test_prodotto_unico import vietati
from tests.veicoli_ambiente import inserisci_veicolo, svuota_veicoli_di_prova
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import INIZIO, Mondo, come

pytestmark = pytest.mark.db
TABELLE = (
    "schedule_revision", "planning_scope_revision", "visit", "visit_address_snapshot",
    "appointment_change_verification", "visit_agreement_revision", "route_block", "route_block_member",
    "visit_schedule_revision", "route_stop", "route_leg", "visit_role_assignment", "optimization_run",
    "planning_proposal", "proposal_change", "proposal_change_assignment", "proposal_scope", "proposal_acceptance",
)  # fmt: skip
SOLA_AGGIUNTA = tuple(
    t
    for t in TABELLE
    if t not in ("planning_scope_revision", "visit", "visit_schedule_revision", "planning_proposal")
)
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
UPDATE_AMMESSI = {
    "planning_scope_revision": {"change_counter"},
    "visit": {"current_agreement_id", "current_schedule_revision_id"},
    "visit_schedule_revision": {"state"},
    "planning_proposal": {"state"},
}


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def _pulisci(dsn: str) -> None:
    svuota_pianificazione_di_prova(dsn)
    svuota_veicoli_di_prova(dsn)
    svuota_operatori_di_prova(dsn)
    svuota_richieste_di_prova(dsn)
    svuota_pazienti_di_prova(dsn)
    svuota_cataloghi_di_prova(dsn)


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    _pulisci(schema)


@pytest.fixture
def m(schema: str, app_dsn: str) -> Mondo:
    return Mondo(schema, app_dsn)


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def conferma_ok(m: Mondo, giorno: str = "2031-06-03") -> Any:
    occ, rid, slots = m.occorrenza(giorno)
    return m.conferma(occ, slots, rid)


# --- schema, RLS, privilegi ---------------------------------------------------------------------------


def test_schema_nomi_ammessi_rls_force_privilegi_minimi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        nomi = [
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = ANY(%s)",
                (list(TABELLE),),
            )
        ]
        nomi += [
            r[0]
            for r in c.execute(
                "SELECT conname FROM pg_constraint WHERE conrelid = ANY(%s::regclass[])", (list(TABELLE),)
            )
        ]
        nomi += [
            r[0]
            for r in c.execute("SELECT indexname FROM pg_indexes WHERE tablename = ANY(%s)", (list(TABELLE),))
        ]
        nomi += [
            r[0]
            for r in c.execute(
                "SELECT tgname FROM pg_trigger WHERE tgrelid = ANY(%s::regclass[]) AND NOT tgisinternal",
                (list(TABELLE),),
            )
        ]
        nomi += list(TABELLE)
        assert len(nomi) > 250  # controllo positivo: il filtro guarda tutto
        assert vietati(nomi) == []  # TV-CFG-006
        assert vietati(["plan_revision", "latitude"]) == ["latitude", "plan_revision"]
        for tabella in TABELLE:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (tabella,)
            ).fetchone() == (True, True)
            assert c.execute(
                "SELECT polcmd, pg_get_expr(polqual, polrelid) IS NOT NULL, pg_get_expr(polwithcheck, polrelid) IS NOT NULL FROM pg_policy WHERE polrelid = %s::regclass",
                (tabella,),
            ).fetchall() == [("*", True, True)]
            usando, con_check = c.execute(
                "SELECT pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) FROM pg_policy WHERE polrelid = %s::regclass",
                (tabella,),
            ).fetchone() or ("", "")
            assert (
                usando
                == con_check
                == "(tenant_id = (NULLIF(current_setting('hcm.tenant_id'::text, true), ''::text))::uuid)"
            )
            for ruolo in ALTRI_RUOLI:
                if c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ruolo,)).fetchone():
                    assert (
                        c.execute(
                            "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = %s AND table_name = %s",
                            (ruolo, tabella),
                        ).fetchall()
                        == []
                    )
            privilegi = {
                r[0]
                for r in c.execute(
                    "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = 'hcm_runtime' AND table_name = %s",
                    (tabella,),
                )
            }
            assert privilegi == {"SELECT"}  # a livello di tabella solo SELECT: il resto e per colonna
            for priv in ("DELETE", "TRUNCATE"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
                ).fetchone() == (False,)
            aggiornabili = {
                r[0]
                for r in c.execute(
                    "SELECT column_name FROM information_schema.column_privileges WHERE grantee = 'hcm_runtime' AND table_name = %s AND privilege_type = 'UPDATE'",
                    (tabella,),
                )
            }
            assert aggiornabili == UPDATE_AMMESSI.get(tabella, set()), tabella
            # FK composte: ogni FK verso una tabella tenant-scoped include tenant_id (DAT-003)
        fk = c.execute(
            "SELECT conrelid::regclass::text, pg_get_constraintdef(oid) FROM pg_constraint WHERE contype = 'f' AND conrelid = ANY(%s::regclass[]) AND confrelid <> 'tenant'::regclass",
            (list(TABELLE),),
        ).fetchall()
        assert len(fk) > 40 and all("(tenant_id" in definizione for _, definizione in fk)


def test_rls_cross_tenant_e_contesto_assente_fail_closed(schema: str, app_dsn: str, m: Mondo) -> None:
    v = conferma_ok(m)
    altra = Mondo(schema, app_dsn)
    for tabella in (
        "visit",
        "schedule_revision",
        "route_block",
        "visit_agreement_revision",
        "operator_commitment",
    ):
        with come(app_dsn, m.az.id) as c:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone()[0] >= 1  # type: ignore[index]
        with come(app_dsn, altra.az.id) as c:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,)
        with come(app_dsn, None) as c:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,)
    with (
        come(app_dsn, altra.az.id) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):  # WITH CHECK: riga di un'altra azienda
        c.execute(
            "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by) VALUES (%s, %s, 'conferma', %s)",
            (m.az.id, m.az.s1, m.ua),
        )
    # una visita non cita l'occorrenza di un'altra azienda nemmeno con il contesto giusto (FK composta)
    occ2, rid2, slots2 = altra.occorrenza()
    with pytest.raises((psycopg.errors.ForeignKeyViolation, psycopg.errors.IntegrityError)):
        m.conferma(occ2, slots2, rid2)
    assert v.visita is not None


def test_nessuna_cancellazione_nemmeno_per_il_proprietario_e_registri_di_sola_aggiunta(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    v = conferma_ok(m)
    with come(schema, m.az.id) as c:
        con_righe = 0
        for tabella in TABELLE:
            piena = c.execute(f"SELECT count(*) FROM {tabella}").fetchone() != (0,)
            con_righe += piena
            for sql in (f"DELETE FROM {tabella}", f"TRUNCATE {tabella}"):
                if sql.startswith("DELETE") and not piena:
                    continue  # su una tabella vuota nessun trigger di riga scatta: nulla da cancellare
                # TRUNCATE di una tabella citata da una FK e rifiutato gia da PostgreSQL: un rifiuto in ogni caso
                with pytest.raises(
                    (psycopg.errors.ObjectNotInPrerequisiteState, psycopg.errors.FeatureNotSupported)
                ):
                    c.execute(sql)
                c.rollback()
                c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        assert con_righe >= 10  # controllo positivo: la prova DELETE vale su molte tabelle con righe
        for tabella in SOLA_AGGIUNTA:
            if c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,):
                continue
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
                c.execute(f"UPDATE {tabella} SET tenant_id = tenant_id")
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
    with come(app_dsn, m.az.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("DELETE FROM visit")
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # l'accordo non si modifica
            c.execute("UPDATE visit_agreement_revision SET duration_s = 60 WHERE id = %s", (v.accordo,))


# --- vincolo differito «visita completa» -----------------------------------------------------------------


def test_visita_completa_positivo_stati_derivati_e_posti(schema: str, app_dsn: str, m: Mondo) -> None:
    occ, rid, slots = m.occorrenza()
    v = m.conferma(occ, slots, rid)
    with come(app_dsn, m.az.id) as c:
        assert c.execute("SELECT planning_state FROM occurrence WHERE id = %s", (occ,)).fetchone() == (
            "confermata",
        )
        assert c.execute("SELECT state FROM service_request WHERE id = %s", (rid,)).fetchone() == (
            "pianificata",
        )
        assert c.execute(
            "SELECT lifecycle_state, version, current_agreement_id, current_schedule_revision_id FROM visit WHERE id = %s",
            (v.visita,),
        ).fetchone() == ("confermata", 1, v.accordo, v.rev_visita)
        assert c.execute(
            "SELECT revision_no FROM schedule_revision WHERE id = %s", (v.revisione,)
        ).fetchone() == (1,)


def test_richiesta_parzialmente_pianificata_poi_pianificata(schema: str, app_dsn: str, m: Mondo) -> None:
    occ1, rid, slots1 = m.occorrenza("2031-06-03")
    occ2, slots2 = m.seconda_occorrenza_stessa_richiesta(rid, "2031-06-04")
    m.conferma(occ1, slots1, rid)
    with come(app_dsn, m.az.id) as c:
        assert c.execute("SELECT state FROM service_request WHERE id = %s", (rid,)).fetchone() == (
            "parzialmente_pianificata",
        )
        assert c.execute("SELECT planning_state FROM occurrence WHERE id = %s", (occ2,)).fetchone() == (
            "da_pianificare",
        )
    m.conferma(occ2, slots2, rid, inizio=INIZIO.replace(day=4))
    with come(app_dsn, m.az.id) as c:
        assert c.execute("SELECT state FROM service_request WHERE id = %s", (rid,)).fetchone() == (
            "pianificata",
        )


@pytest.mark.parametrize(
    "omit", ["assegnazione", "conducente", "occupazione_operatore", "occupazione_veicolo", "accordo"]
)
def test_visita_incompleta_rifiutata_al_commit_senza_scritture(
    schema: str, app_dsn: str, m: Mondo, omit: str
) -> None:
    occ, rid, slots = m.occorrenza()
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation)) as e:
        m.conferma(occ, slots, rid, omit={omit})
    if omit != "accordo":  # senza accordo scatta prima la FK differita, che e comunque un rifiuto
        assert e.value.diag.constraint_name == "visita_completa"
    with come(app_dsn, m.az.id) as c:  # nulla e rimasto
        assert c.execute("SELECT count(*) FROM visit").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM schedule_revision").fetchone() == (0,)
        assert c.execute("SELECT planning_state FROM occurrence WHERE id = %s", (occ,)).fetchone() == (
            "da_pianificare",
        )
        assert c.execute("SELECT state FROM service_request WHERE id = %s", (rid,)).fetchone() == (
            "da_pianificare",
        )
    m.conferma(occ, slots, rid)  # controllo positivo: completa, passa


def test_con_due_posti_serve_un_operatore_per_posto(schema: str, app_dsn: str) -> None:
    m2 = Mondo(schema, app_dsn, posti=2)
    occ, rid, slots = m2.occorrenza()
    v = m2.conferma(occ, slots, rid)
    assert len(v.assegnazioni) == 2
    occ2, rid2, slots2 = m2.occorrenza("2031-06-05")
    with pytest.raises(psycopg.errors.CheckViolation):  # un solo posto assegnato su due
        c = come(app_dsn, m2.az.id)
        try:
            m2.conferma(
                occ2, slots2[:1], rid2, conn=c, inizio=INIZIO.replace(hour=14)
            )  # una sola assegnazione per due posti
        finally:
            c.close()


def test_disattivare_un_occupazione_del_blocco_rompe_la_visita(schema: str, app_dsn: str, m: Mondo) -> None:
    v = conferma_ok(m)
    with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.errors.CheckViolation) as e:
        c.execute(
            "UPDATE vehicle_commitment SET active = false, deactivated_by = %s WHERE id = %s",
            (m.ua, v.occ_veicolo),
        )
        c.commit()
    assert e.value.diag.constraint_name == "visita_completa"
    with come(
        app_dsn, m.az.id
    ) as c:  # controllo positivo: sostituire nella stessa transazione e consentito se ne nasce una nuova
        c.execute(
            "UPDATE vehicle_commitment SET active = false, deactivated_by = %s WHERE id = %s",
            (m.ua, v.occ_veicolo),
        )
        c.execute(
            "INSERT INTO vehicle_commitment (tenant_id, site_id, vehicle_id, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
            "SELECT tenant_id, site_id, vehicle_id, occupied_range, created_by, source_schedule_revision_id, route_block_id FROM vehicle_commitment WHERE id = %s",
            (v.occ_veicolo,),
        )
        c.commit()


def test_una_sola_visita_confermata_per_occorrenza(schema: str, app_dsn: str, m: Mondo) -> None:
    occ, rid, slots = m.occorrenza()
    m.conferma(occ, slots, rid)
    with pytest.raises(
        psycopg.errors.UniqueViolation
    ) as e:  # indice parziale della visita: PR2 lo traduce in 409
        m.conferma(occ, slots, rid, inizio=INIZIO.replace(hour=14))
    assert e.value.diag.constraint_name == "visit_una_confermata_key"


def test_il_runtime_non_scrive_gli_stati_di_occorrenza_e_richiesta(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    occ, rid, _ = m.occorrenza()
    with come(app_dsn, m.az.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE occurrence SET planning_state = 'confermata' WHERE id = %s", (occ,))
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        for stato in ("pianificata", "parzialmente_pianificata"):
            with pytest.raises(
                psycopg.errors.CheckViolation
            ):  # stato derivato: solo dalla visita (guardia di profondita)
                c.execute("UPDATE service_request SET state = %s WHERE id = %s", (stato, rid))
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
    with come(
        schema, m.az.id
    ) as c:  # nemmeno il proprietario muove lo stato di un'occorrenza fuori dalla visita
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("UPDATE occurrence SET planning_state = 'confermata' WHERE id = %s", (occ,))
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):  # un'occorrenza nasce da_pianificare
            c.execute(
                "UPDATE service_request SET state = 'annullata' WHERE id = %s", (rid,)
            )  # `annullata` e dell'ondata 6: ancora rifiutata
    # visita su un'occorrenza non da pianificare: rifiutata (nessun cambio silenzioso)
    v = conferma_ok(Mondo(schema, app_dsn))
    assert v.visita is not None


def test_verifica_istante_dichiarato_e_canale_chiusi(schema: str, app_dsn: str, m: Mondo) -> None:
    occ, rid, slots = m.occorrenza()
    c = come(app_dsn, m.az.id)
    m.conferma(occ, slots, rid, commit=False, conn=c)
    c.commit()
    vis = c.execute("SELECT id FROM visit").fetchone()
    assert vis is not None
    for sql, args in (
        (
            "INSERT INTO appointment_change_verification (tenant_id, site_id, visit_id, channel, outcome, declared_at, patient_contact_verified_by) VALUES (%s, %s, %s, 'telefono', 'accettato', now() + interval '10 minutes', %s)",
            (m.az.id, m.az.s1, vis[0], m.ua),
        ),
        (
            "INSERT INTO appointment_change_verification (tenant_id, site_id, visit_id, channel, outcome, declared_at, patient_contact_verified_by) VALUES (%s, %s, %s, 'telefono', 'accettato', now() - interval '73 hours', %s)",
            (m.az.id, m.az.s1, vis[0], m.ua),
        ),
        (
            "INSERT INTO appointment_change_verification (tenant_id, site_id, visit_id, channel, outcome, declared_at, patient_contact_verified_by) VALUES (%s, %s, %s, 'sms', 'accettato', now(), %s)",
            (m.az.id, m.az.s1, vis[0], m.ua),
        ),
        (
            "INSERT INTO appointment_change_verification (tenant_id, site_id, visit_id, channel, outcome, declared_at, patient_contact_verified_by) VALUES (%s, %s, %s, 'telefono', 'rifiutato', now(), %s)",
            (m.az.id, m.az.s1, vis[0], m.ua),
        ),
    ):
        with pytest.raises((psycopg.errors.CheckViolation,)):
            c.execute(sql, args)
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
    c.execute(  # controllo positivo
        "INSERT INTO appointment_change_verification (tenant_id, site_id, visit_id, channel, outcome, declared_at, patient_contact_verified_by) VALUES (%s, %s, %s, 'di_persona', 'accettato', now() - interval '1 hour', %s)",
        (m.az.id, m.az.s1, vis[0], m.ua),
    )
    c.rollback()
    c.close()


# --- percorsi, revisioni, proposte ------------------------------------------------------------------------


def test_blocco_un_conducente_membri_assegnazioni_e_numero_di_revisione(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    v = conferma_ok(m)
    with come(app_dsn, m.az.id) as c:
        for sql, args, errore in (
            (
                "INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role) VALUES (%s, %s, %s, %s, 'conducente')",
                (m.az.id, m.az.s1, v.blocco, m.ops[1]),
                psycopg.errors.UniqueViolation,
            ),  # secondo conducente
            (
                "INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role) VALUES (%s, %s, %s, %s, 'passeggero')",
                (m.az.id, m.az.s1, v.blocco, m.ops[0]),
                psycopg.errors.UniqueViolation,
            ),  # operatore due volte
            (
                "INSERT INTO route_block (tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, planned_return, start_anchor_kind, end_anchor_kind) VALUES (%s, %s, %s, %s, now(), now(), 'sede', 'sede')",
                (m.az.id, m.az.s1, v.revisione, m.veicolo),
                psycopg.errors.CheckViolation,
            ),  # partenza non prima del rientro
            (
                "INSERT INTO route_block (tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, planned_return, start_anchor_kind, end_anchor_kind) VALUES (%s, %s, %s, %s, now(), now() + interval '1 hour', 'domicilio', 'sede')",
                (m.az.id, m.az.s1, v.revisione, m.veicolo),
                psycopg.errors.CheckViolation,
            ),  # ancora solo `sede`
            (
                "INSERT INTO route_block (tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, planned_return, start_anchor_kind, end_anchor_kind) VALUES (%s, %s, %s, %s, now(), now() + interval '1 hour', 'sede', 'sede')",
                (m.az.id, m.az.s2, v.revisione, m.veicolo),
                psycopg.errors.ForeignKeyViolation,
            ),  # mezzo e revisione di un'altra sede
            (
                "INSERT INTO route_leg (tenant_id, site_id, route_block_id, from_stop_id, to_stop_id, planned_departure, planned_arrival, nominal_travel_s, buffer_s, travel_source) SELECT tenant_id, site_id, route_block_id, from_stop_id, to_stop_id, planned_departure, planned_arrival, -1, 0, 'matrice_finta' FROM route_leg LIMIT 1",
                (),
                psycopg.errors.CheckViolation,
            ),  # tratta con tempo negativo
            (
                "INSERT INTO route_leg (tenant_id, site_id, route_block_id, from_stop_id, to_stop_id, planned_departure, planned_arrival, nominal_travel_s, buffer_s, travel_source) SELECT tenant_id, site_id, route_block_id, from_stop_id, to_stop_id, planned_departure, planned_arrival, 10, 0, 'google' FROM route_leg LIMIT 1",
                (),
                psycopg.errors.CheckViolation,
            ),  # fonte non finta
        ):
            with pytest.raises(errore):
                c.execute(sql, args)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        n: Any = c.execute(  # numero di revisione assegnato dal database, senza buchi
            "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by) VALUES (%s, %s, 'conferma', %s) RETURNING revision_no",
            (m.az.id, m.az.s1, m.ua),
        ).fetchone()
        assert n == (2,)
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):  # cause chiusa
            c.execute(
                "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by) VALUES (%s, %s, 'altro', %s)",
                (m.az.id, m.az.s1, m.ua),
            )


def test_assegnazione_solo_per_membri_posti_e_operatori_una_volta_sola(schema: str, app_dsn: str) -> None:
    m2 = Mondo(schema, app_dsn, posti=2)
    occ, rid, slots = m2.occorrenza()
    c = come(app_dsn, m2.az.id)
    v = m2.conferma(occ, slots, rid, omit={"assegnazione"}, commit=False, conn=c)
    sql = (
        "INSERT INTO visit_role_assignment (tenant_id, site_id, visit_id, visit_schedule_revision_id, occurrence_id, "
        "occurrence_role_slot_id, operator_id, route_block_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
    )

    def assegna(slot_id: uuid.UUID, operatore: uuid.UUID) -> None:
        c.execute(sql, (m2.az.id, m2.az.s1, v.visita, v.rev_visita, occ, slot_id, operatore, v.blocco))

    assegna(slots[0], m2.ops[0])  # controllo positivo
    for slot_id, operatore, errore in (
        (slots[1], m2.ops[2], psycopg.errors.ForeignKeyViolation),  # non e membro del blocco
        (slots[0], m2.ops[1], psycopg.errors.UniqueViolation),  # posto gia assegnato
        (slots[1], m2.ops[0], psycopg.errors.UniqueViolation),  # operatore gia assegnato
    ):
        c.execute("SAVEPOINT s")
        with pytest.raises(errore):
            assegna(slot_id, operatore)
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")
        c.execute("ROLLBACK TO SAVEPOINT s")
    assegna(slots[1], m2.ops[1])
    c.commit()  # ora la visita e completa
    assert c.execute("SELECT count(*) FROM visit_role_assignment").fetchone() == (2,)
    c.close()


def test_contatore_di_ambito_solo_piu_uno_unico_per_sede_e_giorno(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    with come(app_dsn, m.az.id) as c:
        c.execute(
            "INSERT INTO planning_scope_revision (tenant_id, site_id, service_date) VALUES (%s, %s, '2031-06-03')",
            (m.az.id, m.az.s1),
        )
        c.commit()
        assert c.execute("SELECT change_counter FROM planning_scope_revision").fetchone() == (1,)
        c.execute("UPDATE planning_scope_revision SET change_counter = change_counter + 1")
        c.commit()
        assert c.execute("SELECT change_counter FROM planning_scope_revision").fetchone() == (2,)
        for sql, errore in (
            ("UPDATE planning_scope_revision SET change_counter = 10", psycopg.errors.CheckViolation),
            (
                "UPDATE planning_scope_revision SET change_counter = change_counter - 1",
                psycopg.errors.CheckViolation,
            ),
            (
                "UPDATE planning_scope_revision SET change_counter = change_counter",
                psycopg.errors.CheckViolation,
            ),
            (
                f"INSERT INTO planning_scope_revision (tenant_id, site_id, service_date) VALUES ('{m.az.id}', '{m.az.s1}', '2031-06-03')",
                psycopg.errors.UniqueViolation,
            ),
        ):
            with pytest.raises(errore):
                c.execute(sql)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("UPDATE planning_scope_revision SET site_id = site_id")


def _proposta(
    c: psycopg.Connection[Any], m: Mondo, classe: str = "FEASIBLE", tipo: str = "slot_singolo"
) -> tuple[uuid.UUID, uuid.UUID]:
    run: Any = c.execute(
        "INSERT INTO optimization_run (tenant_id, site_id, request_id, run_kind, reference_at, input_digest, algorithm_version, result_class, diagnostic_codes, started_at, finished_at, created_by) "
        "SELECT %s, %s, id, %s, now(), %s, 'slot-1', %s, '{}', now(), now(), %s FROM service_request LIMIT 1 RETURNING id",
        (m.az.id, m.az.s1, tipo, "a" * 64, classe, m.ua),
    ).fetchone()
    prop: Any = c.execute(
        "INSERT INTO planning_proposal (tenant_id, site_id, run_id, rank, kind, feasibility_result, metric_l, expires_at, digest) VALUES (%s, %s, %s, 1, 'slot', 'fattibile', 19, now() + interval '15 minutes', %s) RETURNING id",
        (m.az.id, m.az.s1, run[0], "b" * 64),
    ).fetchone()
    return run[0], prop[0]


def test_esecuzione_e_proposta_classi_chiuse_stato_a_senso_unico_ricevuta_idempotente(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    m.occorrenza()
    with come(app_dsn, m.az.id) as c:
        for classe in ("INFEASIBLE", "OTTIMO", "ERRORE"):  # i nomi veri di 0055 in test_migrazione_0055
            with pytest.raises(psycopg.errors.CheckViolation):
                _proposta(c, m, classe)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        for classe in (
            "FEASIBLE",
            "TIME_LIMIT_FEASIBLE",
            "TIME_LIMIT_NO_SOLUTION",
            "SEARCH_EXHAUSTED_SUBDOMAIN",
            "DATA_UNAVAILABLE",
        ):
            _proposta(c, m, classe)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        run, prop = _proposta(c, m)
        c.commit()
        assert c.execute(
            "SELECT state, version FROM planning_proposal WHERE id = %s", (prop,)
        ).fetchone() == ("disponibile", 1)
        for sql in (
            "UPDATE planning_proposal SET state = 'disponibile'",
            "UPDATE planning_proposal SET state = 'rifiutata'",
            "UPDATE planning_proposal SET digest = repeat('c', 64)",
        ):
            with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.InsufficientPrivilege)):
                c.execute(sql)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        c.execute("UPDATE planning_proposal SET state = 'superata' WHERE id = %s", (prop,))
        assert c.execute(
            "SELECT state, version FROM planning_proposal WHERE id = %s", (prop,)
        ).fetchone() == ("superata", 2)
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):  # a senso unico: mai tornare indietro
            c.execute("UPDATE planning_proposal SET state = 'confermata' WHERE id = %s", (prop,))
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        for h in ("zz", "A" * 64, "a" * 63):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(
                    "INSERT INTO planning_proposal (tenant_id, site_id, run_id, rank, kind, feasibility_result, metric_l, expires_at, digest) VALUES (%s, %s, %s, 2, 'slot', 'fattibile', 1, now(), %s)",
                    (m.az.id, m.az.s1, run, h),
                )
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        # ricevuta della conferma: chiave unica per account, una sola per proposta
        rev: Any = c.execute(
            "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by) VALUES (%s, %s, 'conferma', %s) RETURNING id",
            (m.az.id, m.az.s1, m.ua),
        ).fetchone()
        chiave = uuid.uuid4()
        sql = "INSERT INTO proposal_acceptance (tenant_id, site_id, proposal_id, approver, account_id, idempotency_key, body_hash, committed_schedule_revision_id) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
        c.execute(sql, (m.az.id, m.az.s1, prop, m.ua, m.ua, chiave, "d" * 64, rev[0]))
        c.commit()
        with pytest.raises(psycopg.errors.UniqueViolation):
            c.execute(sql, (m.az.id, m.az.s1, prop, m.ua, m.ua, chiave, "d" * 64, rev[0]))
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        with pytest.raises(psycopg.errors.UniqueViolation):  # la proposta si conferma una volta sola
            c.execute(sql, (m.az.id, m.az.s1, prop, m.ua, m.ua, uuid.uuid4(), "d" * 64, rev[0]))


def test_coordinate_della_sede_facoltative_coerenti_e_valide(schema: str, app_dsn: str, m: Mondo) -> None:
    with come(app_dsn, m.az.id) as c:
        assert c.execute(
            "SELECT coordinates, coordinates_quality FROM site WHERE id = %s", (m.az.s1,)
        ).fetchone() == (None, None)
        for sql, errore in (
            (
                "UPDATE site SET coordinates = point(12, 42) WHERE id = %s",
                psycopg.errors.CheckViolation,
            ),  # senza qualita
            (
                "UPDATE site SET coordinates_quality = 'alta' WHERE id = %s",
                psycopg.errors.CheckViolation,
            ),  # senza coordinate
            (
                "UPDATE site SET coordinates = point(200, 42), coordinates_quality = 'alta' WHERE id = %s",
                psycopg.errors.CheckViolation,
            ),
            (
                "UPDATE site SET coordinates = point(12, 42), coordinates_quality = 'ottima' WHERE id = %s",
                psycopg.errors.CheckViolation,
            ),
        ):
            with pytest.raises(errore):
                c.execute(sql, (m.az.s1,))
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        c.execute(
            "UPDATE site SET coordinates = point(12, 42), coordinates_quality = 'manuale' WHERE id = %s",
            (m.az.s1,),
        )
        assert c.execute(
            "SELECT coordinates[0], coordinates[1], coordinates_quality FROM site WHERE id = %s", (m.az.s1,)
        ).fetchone() == (12.0, 42.0, "manuale")
        c.rollback()


# --- correzioni di revisione (DEC-26): sede nelle FK, snapshot, contesto, posti, occupazioni ---------------------


def _rifiuta_al_commit(c: psycopg.Connection[Any], vincolo: str = "visita_completa") -> None:
    """Il commit e rifiutato dal vincolo differito indicato (non da altro): nulla resta scritto."""
    with pytest.raises(psycopg.errors.IntegrityError) as e:
        c.commit()
    assert e.value.diag.constraint_name == vincolo, e.value
    c.rollback()


def test_fermata_di_una_sede_non_cita_la_revisione_di_una_visita_di_un_altra_sede(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    v = conferma_ok(m)
    altro_mezzo = inserisci_veicolo(schema, m.az.id, m.az.s2, "MZS2", "ZS222AA")
    with come(app_dsn, m.az.id) as c:
        _rev, blocco_s2 = origine_di_prova(
            c, m.az.id, m.az.s2, m.ua, INIZIO, INIZIO + timedelta(hours=1), veicolo=altro_mezzo
        )
        c.execute(
            "INSERT INTO route_stop (tenant_id, site_id, route_block_id, stop_order, kind, visit_schedule_revision_id, planned_arrival) "
            "VALUES (%s, %s, %s, 1, 'visita', %s, %s)",
            (m.az.id, m.az.s2, blocco_s2, v.rev_visita, INIZIO),
        )
        _rifiuta_al_commit(
            c, "route_stop_visit_revision_fk"
        )  # revisione di visita della sede 1, fermata della 2
    with come(
        app_dsn, m.az.id
    ) as c:  # controllo positivo: stessa sede, ma blocco di un'ALTRA revisione di calendario
        rev_altra, blocco_altro = origine_di_prova(
            c, m.az.id, m.az.s1, m.ua, INIZIO, INIZIO + timedelta(hours=1), veicolo=m.veicolo
        )
        c.execute(
            "INSERT INTO route_stop (tenant_id, site_id, route_block_id, stop_order, kind, visit_schedule_revision_id, planned_arrival) "
            "VALUES (%s, %s, %s, 1, 'visita', %s, %s)",
            (m.az.id, m.az.s1, blocco_altro, v.rev_visita, INIZIO),
        )
        assert rev_altra != v.revisione
        _rifiuta_al_commit(c)  # la revisione di calendario del blocco non e quella della visita
    with come(app_dsn, m.az.id) as c:  # e nulla e rimasto: la visita completa e intatta
        assert c.execute("SELECT count(*) FROM route_stop").fetchone() == (3,)


def test_assegnazione_con_sede_diversa_da_quella_della_visita_rifiutata(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    occ, rid, slots = m.occorrenza()
    mezzo_s2 = inserisci_veicolo(schema, m.az.id, m.az.s2, "MZS2B", "ZS333AA")
    c = come(app_dsn, m.az.id)
    v = m.conferma(occ, slots, rid, omit={"assegnazione"}, commit=False, conn=c)
    _rev, blocco_s2 = origine_di_prova(
        c, m.az.id, m.az.s2, m.ua, INIZIO, INIZIO + timedelta(hours=1), veicolo=mezzo_s2, operatori=[m.ops[0]]
    )
    c.execute(
        "INSERT INTO visit_role_assignment (tenant_id, site_id, visit_id, visit_schedule_revision_id, occurrence_id, occurrence_role_slot_id, operator_id, route_block_id) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (m.az.id, m.az.s2, v.visita, v.rev_visita, occ, slots[0], m.ops[0], blocco_s2),
    )
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as e:  # visita della sede 1, assegnazione della 2
        c.execute("SET CONSTRAINTS visit_role_assignment_visit_site_fk IMMEDIATE")
    assert e.value.diag.constraint_name == "visit_role_assignment_visit_site_fk"
    c.rollback()
    c.close()
    conferma_ok(m, "2031-06-04")  # controllo positivo: stessa sede, tutto coerente


def test_snapshot_del_domicilio_con_sede_paziente_e_prestazione_coerenti(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    altro_paziente = inserisci_paziente(app_dsn, m.az.id, m.az.s1, m.ua, nome="Bruno")
    with come(app_dsn, m.az.id) as c:
        estraneo: Any = c.execute(
            "INSERT INTO patient_address (tenant_id, patient_id, street, civic, city, created_by) VALUES (%s, %s, 'Via Altra', '2', 'Cittaprova', %s) RETURNING id",
            (m.az.id, altro_paziente, m.ua),
        ).fetchone()
        c.commit()
    _svc2, rev2 = inserisci_prestazione(schema, m.az.id, m.ua, "P2", ruoli=((m.qual, 1),), durata=1800)
    occ, rid, slots = m.occorrenza()
    # (a) snapshot di un indirizzo di un ALTRO paziente: commit rifiutato dal vincolo differito
    c = come(app_dsn, m.az.id)
    m.conferma(occ, slots, rid, commit=False, conn=c, indirizzo=uuid.UUID(str(estraneo[0])))
    _rifiuta_al_commit(c)
    c.close()
    # (b) snapshot senza origine (nessun legame col paziente): rifiutato
    c = come(app_dsn, m.az.id)
    m.conferma(occ, slots, rid, commit=False, conn=c, snapshot_senza_origine=True)
    _rifiuta_al_commit(c)
    c.close()
    # (c) accordo e snapshot di sedi diverse: FK composta con la sede
    with pytest.raises(psycopg.errors.ForeignKeyViolation) as e:
        m.conferma(occ, slots, rid, sede_snapshot=m.az.s2)
    assert e.value.diag.constraint_name == "visit_agreement_revision_snapshot_fk"
    # (d) l'accordo cita una prestazione diversa da quella dell'occorrenza: commit rifiutato
    c = come(app_dsn, m.az.id)
    m.conferma(occ, slots, rid, commit=False, conn=c, revisione_prestazione=rev2)
    _rifiuta_al_commit(c)
    c.close()
    with come(app_dsn, m.az.id) as c:  # nulla e rimasto
        assert c.execute("SELECT count(*) FROM visit_address_snapshot").fetchone() == (0,)
    assert m.conferma(occ, slots, rid).visita  # controllo positivo: tutto coerente


def test_uno_snapshot_serve_un_solo_accordo(schema: str, app_dsn: str, m: Mondo) -> None:
    v = conferma_ok(m)
    with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.errors.UniqueViolation) as e:
        c.execute(
            "INSERT INTO visit_agreement_revision (tenant_id, site_id, visit_id, revision_no, agreed_start, duration_s, service_revision_id, address_snapshot_id, patient_verification_id, confirmed_by) "
            "VALUES (%s, %s, %s, 2, %s, 1800, %s, %s, %s, %s)",
            (m.az.id, m.az.s1, v.visita, INIZIO, m.rev_svc, v.snapshot, v.verifica, m.ua),
        )
    assert e.value.diag.constraint_name == "visit_agreement_revision_snapshot_key"


def test_contesto_cambiato_o_vuoto_prima_del_commit_rifiuta_la_visita_incompleta(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    altra = Mondo(schema, app_dsn)
    occ, rid, slots = m.occorrenza()
    for contesto in (str(altra.az.id), ""):
        c = come(app_dsn, m.az.id)
        m.conferma(occ, slots, rid, omit={"assegnazione"}, commit=False, conn=c)  # visita INCOMPLETA
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (contesto,))  # altra azienda, o nessuna
        _rifiuta_al_commit(c)  # senza la guardia la verifica non vedrebbe righe e passerebbe
        c.close()
        with come(app_dsn, m.az.id) as c:
            assert c.execute("SELECT count(*) FROM visit").fetchone() == (0,)
    # anche una visita COMPLETA non si conferma con un contesto diverso (fail closed); col suo contesto si
    c = come(app_dsn, m.az.id)
    m.conferma(occ, slots, rid, commit=False, conn=c)
    c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(altra.az.id),))
    _rifiuta_al_commit(c)
    c.close()
    assert m.conferma(occ, slots, rid).visita


def test_un_posto_non_si_aggiunge_a_un_occorrenza_confermata(schema: str, app_dsn: str, m: Mondo) -> None:
    occ_libera, _, _ = m.occorrenza("2031-06-04")
    sql = "INSERT INTO occurrence_role_slot (tenant_id, occurrence_id, slot_no, qualification_id, origin) VALUES (%s, %s, 2, %s, 'aggiuntivo')"
    with come(app_dsn, m.az.id) as c:  # controllo positivo: un'occorrenza da pianificare accetta il posto
        c.execute(sql, (m.az.id, occ_libera, m.qual))
        c.rollback()
    v = conferma_ok(m)
    with come(app_dsn, m.az.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation, match="solo a un'occorrenza da_pianificare"):
            c.execute(sql, (m.az.id, v.occorrenza, m.qual))
        c.rollback()
    with come(schema, m.az.id) as c, pytest.raises(psycopg.errors.CheckViolation, match="da_pianificare"):
        c.execute(sql, (m.az.id, v.occorrenza, m.qual))  # nemmeno il proprietario
    with come(app_dsn, m.az.id) as c:
        assert c.execute(
            "SELECT count(*) FROM occurrence_role_slot WHERE occurrence_id = %s", (v.occorrenza,)
        ).fetchone() == (1,)


@pytest.mark.parametrize("ruolo", ["conducente", "passeggero"])
def test_ogni_membro_del_blocco_ha_un_occupazione_attiva(
    schema: str, app_dsn: str, m: Mondo, ruolo: str
) -> None:
    occ, rid, slots = m.occorrenza()
    c = come(app_dsn, m.az.id)  # un membro in piu (anche il conducente) senza assegnazione ne occupazione
    m.conferma(occ, slots, rid, commit=False, conn=c, extra_membro=ruolo, omit={"occupazione_extra"})
    _rifiuta_al_commit(c)
    c.close()
    with come(app_dsn, m.az.id) as c:
        assert c.execute("SELECT count(*) FROM visit").fetchone() == (0,)
    assert m.conferma(
        occ, slots, rid, extra_membro=ruolo
    ).visita  # controllo positivo: con l'occupazione passa


@pytest.mark.parametrize("risorsa", ["veicolo", "operatore"])
def test_l_occupazione_copre_tutto_il_percorso(schema: str, app_dsn: str, m: Mondo, risorsa: str) -> None:
    occ, rid, slots = m.occorrenza()
    c = come(app_dsn, m.az.id)  # finisce un minuto prima del rientro del blocco
    m.conferma(occ, slots, rid, commit=False, conn=c, stretta=risorsa)
    _rifiuta_al_commit(c)
    c.close()
    assert m.conferma(occ, slots, rid).visita  # controllo positivo: copertura piena


def test_proposta_ed_assegnazioni_di_proposta_coerenti_con_sede_occorrenza_e_posto(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    occ1, _, slots1 = m.occorrenza("2031-06-03")
    occ2, _, slots2 = m.occorrenza("2031-06-04")
    with come(app_dsn, m.az.id) as c:
        _run, prop = _proposta(c, m)
        # la revisione di una SEDE non cita una proposta di un'altra sede (FK con la sede)
        with pytest.raises(psycopg.errors.ForeignKeyViolation) as e:
            c.execute(
                "INSERT INTO schedule_revision (tenant_id, site_id, cause, source_proposal_id, approved_by) VALUES (%s, %s, 'conferma', %s, %s)",
                (m.az.id, m.az.s2, prop, m.ua),
            )
        assert e.value.diag.constraint_name == "schedule_revision_proposal_fk"
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        _run, prop = _proposta(c, m)
        c.execute(  # controllo positivo: stessa sede
            "INSERT INTO schedule_revision (tenant_id, site_id, cause, source_proposal_id, approved_by) VALUES (%s, %s, 'conferma', %s, %s)",
            (m.az.id, m.az.s1, prop, m.ua),
        )
        cambio: Any = c.execute(
            "INSERT INTO proposal_change (tenant_id, site_id, proposal_id, occurrence_id, proposed_start, duration_s, vehicle_id, planned_departure, planned_return) "
            "VALUES (%s, %s, %s, %s, %s, 1800, %s, %s, %s) RETURNING id",
            (
                m.az.id, m.az.s1, prop, occ1, INIZIO, m.veicolo,
                INIZIO - timedelta(minutes=10), INIZIO + timedelta(minutes=40),
            ),
        ).fetchone()  # fmt: skip
        sql = "INSERT INTO proposal_change_assignment (tenant_id, change_id, occurrence_id, occurrence_role_slot_id, operator_id, member_role) VALUES (%s, %s, %s, %s, %s, 'conducente')"
        for occorrenza, posto, vincolo in (
            (occ1, slots2[0], "proposal_change_assignment_slot_fk"),  # posto di un'altra occorrenza
            (
                occ2,
                slots2[0],
                "proposal_change_assignment_change_fk",
            ),  # occorrenza diversa da quella del cambio
        ):
            with pytest.raises(psycopg.errors.ForeignKeyViolation) as e:
                c.execute("SAVEPOINT a")
                c.execute(sql, (m.az.id, cambio[0], occorrenza, posto, m.ops[0]))
            assert e.value.diag.constraint_name == vincolo
            c.execute("ROLLBACK TO SAVEPOINT a")
        c.execute(sql, (m.az.id, cambio[0], occ1, slots1[0], m.ops[0]))  # controllo positivo
        c.commit()


def test_visita_completa_e_trigger_su_tutti_i_pezzi(schema: str) -> None:
    with psycopg.connect(schema) as c:
        nomi = {
            r[0]
            for r in c.execute(
                "SELECT tgname FROM pg_trigger WHERE tgname LIKE '%%\\_visita\\_completa' AND NOT tgisinternal"
            )
        }
    assert nomi == {
        f"{t}_visita_completa"
        for t in (
            "occurrence", "visit", "visit_schedule_revision", "visit_agreement_revision", "route_stop",
            "visit_role_assignment", "operator_commitment", "vehicle_commitment",
        )
    }  # fmt: skip


def test_la_funzione_definer_della_visita_non_e_eseguibile_dal_runtime(schema: str) -> None:
    with psycopg.connect(schema) as c:
        riga: Any = c.execute(
            "SELECT p.prosecdef, p.proconfig, p.oid FROM pg_proc p WHERE p.proname = 'visit_porta_occorrenza'"
        ).fetchone()
        assert riga[0] is True  # SECURITY DEFINER
        assert any(x.startswith("search_path=") and "pg_temp" in x for x in riga[1])
        for ruolo in ("hcm_runtime", "hcm_maintenance"):
            assert c.execute(
                "SELECT has_function_privilege(%s, %s, 'EXECUTE')", (ruolo, riga[2])
            ).fetchone() == (False,), ruolo
        assert c.execute(  # PUBLIC: nessuna voce di ACL per il ruolo 0
            "SELECT count(*) FROM pg_proc p, aclexplode(p.proacl) a WHERE p.oid = %s AND a.grantee = 0",
            (riga[2],),
        ).fetchone() == (0,)
        # controllo positivo del metodo: una funzione di sola invoker resta eseguibile da PUBLIC
        assert c.execute(
            "SELECT has_function_privilege('hcm_runtime', 'public.visita_completa_verifica(uuid, uuid)'::regprocedure, 'EXECUTE')"
        ).fetchone() == (True,)


# --- downgrade ----------------------------------------------------------------------------------------------


def test_downgrade_fail_closed_con_righe_pulito_senza_e_nuovo_upgrade(
    schema: str, app_dsn: str, m: Mondo
) -> None:
    conferma_ok(m)
    with pytest.raises(Exception, match="downgrade 0047 rifiutato"):
        migrate.run(schema, "downgrade", "0046")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, m.az.id) as c:  # nulla e cambiato
        assert c.execute("SELECT count(*) FROM visit").fetchone() == (1,)
    # solo coordinate di sede (nessuna visita): anche questo blocca il rollback
    _pulisci(schema)
    m2 = Mondo(schema, app_dsn)
    with come(app_dsn, m2.az.id) as c:
        c.execute(
            "UPDATE site SET coordinates = point(12, 42), coordinates_quality = 'manuale' WHERE id = %s",
            (m2.az.s1,),
        )
        c.commit()
    with pytest.raises(Exception, match="downgrade 0047 rifiutato"):
        migrate.run(schema, "downgrade", "0046")
    with come(app_dsn, m2.az.id) as c:
        c.execute("UPDATE site SET coordinates = NULL, coordinates_quality = NULL WHERE id = %s", (m2.az.s1,))
        c.commit()
    _pulisci(schema)
    migrate.run(schema, "downgrade", "0046")
    assert versione(schema) == "0046"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        for funzione in (
            "visita_completa_verifica", "visita_completa_trigger", "visit_invarianti", "visit_porta_occorrenza",
            "schedule_revision_invarianti", "planning_proposal_invarianti", "pianificazione_sola_aggiunta",
        ):  # fmt: skip
            assert c.execute("SELECT 1 FROM pg_proc WHERE proname = %s", (funzione,)).fetchone() is None
        assert (
            c.execute(
                "SELECT 1 FROM information_schema.columns WHERE table_name = 'site' AND column_name = 'coordinates'"
            ).fetchone()
            is None
        )
        for nome, atteso in (
            ("occurrence_planning_state_check", "'da_pianificare'"),
            ("service_request_state_check", "'bozza'"),
        ):
            definizione: Any = c.execute(
                "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = %s", (nome,)
            ).fetchone()
            assert (
                atteso in definizione[0]
                and "confermata" not in definizione[0]
                and "pianificata" not in definizione[0].replace("da_pianificare", "")
            )
        assert c.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgname LIKE '%%visita_completa'"
        ).fetchone() == (0,)
        corpo: Any = c.execute(
            "SELECT pg_get_functiondef('public.occurrence_invarianti()'::regprocedure)"
        ).fetchone()
        assert "pg_trigger_depth" not in corpo[0]  # funzione ripristinata com'era in 0046
        corpo_richiesta: Any = c.execute(
            "SELECT pg_get_functiondef('public.service_request_invarianti()'::regprocedure)"
        ).fetchone()
        assert "pg_trigger_depth" not in corpo_richiesta[0]  # anche quella della richiesta
        assert "parzialmente_pianificata" not in corpo_richiesta[0]
        assert c.execute(  # il trigger dei posti e la sua funzione sono tolti
            "SELECT count(*) FROM pg_proc WHERE proname = 'occurrence_role_slot_stato'"
        ).fetchone() == (0,)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    m3 = Mondo(schema, app_dsn)  # dopo il nuovo upgrade tutto funziona ancora
    conferma_ok(m3)
