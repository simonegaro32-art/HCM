"""Inventario automatico dello schema REALE migrato (W-ARC-005; DAT-019, DAT-003; HCM-14 TST-004/TST-019).

Diversamente da `tests/rls` (che prova il meccanismo su uno schema di prova), qui si ispeziona il catalogo
del database creato dalle migrazioni di produzione e si prova con i ruoli non privilegiati reali:
ogni tabella con `tenant_id` ha RLS abilitata e forzata, policy con USING e WITH CHECK su `tenant_id`
dal contesto `hcm.tenant_id`, chiave esterna verso `tenant`, FK composte fra tabelle tenant-scoped; i
ruoli runtime e manutenzione non hanno BYPASSRLS, proprietà o DDL. L'inventario è esso stesso provato:
su schemi deliberatamente difettosi (policy tolta, FORCE mancante, WITH CHECK assente, FK semplice)
segnala il difetto, in una transazione poi annullata.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate

pytestmark = pytest.mark.db

ATTESE = {
    "account",
    "account_site_scope",
    "account_status_event",
    "auth_challenge",
    "auth_throttle",
    "credential",
    "deletion_reconciliation_marker",
    "privacy_action_preview",
    "delegation",
    "device",
    "offline_grant",
    "operational_history_event",
    "economic_rate_revision",  # W-REP-005 (0070)
    "parameter_revision",  # W-CFG-002 (0027)
    "qualification",  # W-CFG-007 (0028)
    "equipment_type",
    "service_catalog",
    "service_revision",
    "service_role_requirement",
    "service_equipment_requirement",
    "catalog_event",
    "tenant_branding",  # W-CFG-005 (0029)
    "tenant_branding_event",
    "onboarding_progress",  # W-CFG-010 (0030)
    "operator",  # W-STA-001 (0031)
    "operator_qualification",
    "operator_event",
    "operator_site_assignment",  # W-STA-002 (0032)
    "operator_transfer_request",
    "vehicle",  # W-VEH-002 (0033)
    "vehicle_unavailability",
    "vehicle_event",
    "vehicle_operational_event",  # W-VEH-007 (0034)
    "operator_equipment",  # W-VEH-006 (0035)
    "operator_operational_event",  # W-STA-006 (0040)
    "operator_commitment",  # W-VEH-001 (0041)
    "vehicle_commitment",
    "site_checklist_standard",  # W-REQ-005 (0042)
    "checklist_extra",
    "daily_checklist",
    "daily_checklist_item",
    "checklist_item_origin",
    "checklist_event",
    "patient",  # W-REQ-001, W-REQ-007 (0044)
    "patient_site_access",
    "patient_address",
    "patient_event",
    "service_request",  # W-REQ-003 (0046)
    "request_line",
    "request_line_extra",
    "recurrence_rule",
    "recurrence_revision",
    "occurrence",
    "occurrence_role_slot",
    "occurrence_equipment_requirement",
    "request_command_receipt",
    "request_event",
    "schedule_revision",  # W-HUB-006 (0047)
    "planning_scope_revision",
    "visit",
    "visit_address_snapshot",
    "appointment_change_verification",
    "visit_agreement_revision",
    "route_block",
    "route_block_member",
    "route_stop",
    "route_leg",
    "visit_schedule_revision",
    "visit_role_assignment",
    "optimization_run",
    "planning_proposal",
    "proposal_change",
    "proposal_change_assignment",
    "proposal_scope",
    "proposal_acceptance",
    "urgent_impact",  # W-URG-002 (0056)
    "operator_unavailability",  # W-STA-004 (0058)
    "scenario_visit",
    "visit_delay_report",  # W-OPT-014 (0058)
    "visit_eta",
    "planning_check",  # W-HUB-034 (0058)
    "visit_execution",  # W-OPS-005 (0059)
    "visit_execution_event",
    "sync_conflict",  # W-ARC-009, W-APP-009 (0060)
    "visit_known_content",
    "visit_execution_correction",  # W-HUB-021 (0062)
    "visit_reopen_event",  # W-HUB-022
    "assignment_handover",  # W-OPS-008
    "vehicle_position_current",  # W-OPS-009, W-VEH-009, W-OPS-012 (0064)
    "vehicle_late_return",
    "address_correction_proposal",
    "conversation",  # W-CHT-002 (0065)
    "chat_message",
    "conversation_read_cursor",
    "communication_file",  # W-CHT-003 (0068)
    "communication_attachment",
    "announcement",  # W-CHT-010 (0067)
    "announcement_view",
    "chat_urgent_case",  # W-CHT-004 (0066)
    "chat_urgent_event",
    "office_presence",
    "office_availability",
    "notification",  # W-LIF-006 (0063)
    "notification_recipient",
    "visit_feasibility_current",  # W-VIS-001 (0049)
    "operational_conflict",
    "occurrence_review_outcome",
    "planning_review_request",
    "personal_draft",  # W-HUB-010, W-HUB-015, W-HUB-001, W-HUB-011 (0052)
    "saved_view",
    "dashboard_preference",
    "report_run",  # W-REP-007, W-REP-009 (0072)
    "export_template",
    "edit_presence",
    "travel_estimate",  # W-OPT-013 (0054)
    "occurrence_cancellation",  # W-HUB-008, W-HUB-007, W-HUB-024, W-HUB-032 (0051)
    "occurrence_change",
    "recurrence_termination",
    "request_transfer",
    "legal_hold",
    "permission_exception",
    "retention_rule_revision",
    "security_alert",
    "security_audit_event",
    "session",
    "site",
    "tec_allegato",
    "tec_indice_allegato",
    "tec_indisponibilita",
    "tec_job",
    "tec_outbox",
    "tec_prenotazione",
    "totp_credential",
}
RUOLI_GRUPPO = ("hcm_runtime", "hcm_maintenance")
# Privilegi di tabella della manutenzione: solo quanto serve a relay (outbox) e riconcilia (job).
PRIVILEGI_MANUTENZIONE = {"tec_outbox": {"SELECT", "UPDATE"}, "tec_job": {"SELECT"}}
TUTTI = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


@pytest.fixture(scope="module")
def conn(owner_dsn: str) -> Iterator[psycopg.Connection[Any]]:
    migrate.run(owner_dsn, "upgrade", "head")
    with psycopg.connect(owner_dsn) as c:
        yield c
    migrate.run(owner_dsn, "downgrade", "base")


def tabelle_tenant(c: psycopg.Connection[Any]) -> dict[str, int]:
    righe = c.execute(
        """
        SELECT cl.relname, cl.oid FROM pg_class cl
        JOIN pg_namespace n ON n.oid = cl.relnamespace AND n.nspname = 'public'
        JOIN pg_attribute a ON a.attrelid = cl.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped
        WHERE cl.relkind IN ('r', 'p') ORDER BY 1
        """
    ).fetchall()
    return {r[0]: r[1] for r in righe}


def difetti_rls(c: psycopg.Connection[Any]) -> list[str]:
    """Elenco dei difetti di isolamento nello schema corrente; vuoto = conforme."""
    problemi: list[str] = []
    tabelle = tabelle_tenant(c)
    for nome, oid in tabelle.items():
        rls, forzata = c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s", (oid,)
        ).fetchone() or (False, False)
        if not rls:
            problemi.append(f"{nome}: RLS non abilitata")
        if not forzata:
            problemi.append(f"{nome}: FORCE ROW LEVEL SECURITY assente")
        policy = c.execute(
            "SELECT polname, polcmd, polpermissive, pg_get_expr(polqual, polrelid), "
            "pg_get_expr(polwithcheck, polrelid) FROM pg_policy WHERE polrelid = %s",
            (oid,),
        ).fetchall()
        if not policy:
            problemi.append(f"{nome}: nessuna policy")
        for pol, cmd, permissiva, usando, con_check in policy:
            if not permissiva:
                problemi.append(f"{nome}.{pol}: policy restrittiva non attesa")
            if cmd != "*":  # sullo schema reale ogni tabella ha una policy unica per tutti i comandi
                problemi.append(f"{nome}.{pol}: comando {cmd} non coperto da USING e WITH CHECK")
                continue
            for espressione in (usando, con_check):
                if not espressione or "tenant_id" not in espressione or "hcm.tenant_id" not in espressione:
                    problemi.append(f"{nome}.{pol}: espressione non vincolata a tenant_id")
        fk_tenant = c.execute(
            """
            SELECT count(*) FROM pg_constraint k
            JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = ANY (k.conkey)
            WHERE k.conrelid = %s AND k.contype = 'f' AND k.confrelid = 'public.tenant'::regclass
              AND a.attname = 'tenant_id'
            """,
            (oid,),
        ).fetchone()
        if not fk_tenant or fk_tenant[0] < 1:
            problemi.append(f"{nome}: nessuna FK tenant_id -> tenant(id)")
    # DAT-003: ogni FK verso una tabella tenant-scoped include tenant_id da entrambi i lati.
    for nome_da, nome_a, colonne_da, colonne_a in c.execute(
        """
        SELECT k.conrelid::regclass::text, k.confrelid::regclass::text,
               (SELECT array_agg(a.attname ORDER BY x.ord) FROM unnest(k.conkey) WITH ORDINALITY x(n, ord)
                JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = x.n),
               (SELECT array_agg(a.attname ORDER BY x.ord) FROM unnest(k.confkey) WITH ORDINALITY x(n, ord)
                JOIN pg_attribute a ON a.attrelid = k.confrelid AND a.attnum = x.n)
        FROM pg_constraint k WHERE k.contype = 'f' AND k.connamespace = 'public'::regnamespace
        """
    ).fetchall():
        if nome_a in tabelle and not ("tenant_id" in colonne_da and "tenant_id" in colonne_a):
            problemi.append(f"{nome_da} -> {nome_a}: FK senza tenant_id (DAT-003)")
    return problemi


def test_l_inventario_vede_tutte_le_tabelle_attese(conn: psycopg.Connection[Any]) -> None:
    """Controllo positivo: un inventario cieco (zero tabelle) risulterebbe verde per errore."""
    assert set(tabelle_tenant(conn)) >= ATTESE


def test_schema_reale_conforme(conn: psycopg.Connection[Any]) -> None:
    assert difetti_rls(conn) == []


def test_il_registro_aziende_ha_rls_e_nessuna_colonna_tenant(conn: psycopg.Connection[Any]) -> None:
    riga = conn.execute(
        "SELECT relrowsecurity FROM pg_class WHERE oid = 'public.tenant'::regclass"
    ).fetchone()
    assert riga == (True,)
    assert "tenant" not in tabelle_tenant(conn)
    pol = conn.execute(
        "SELECT polname, polcmd FROM pg_policy WHERE polrelid = 'public.tenant'::regclass ORDER BY 1"
    ).fetchall()
    # W-CFG-001 (DEC-55/56): le policy di piattaforma (lettura e inserimento, separate) sono riservate a
    # `hcm_platform` (verificato in test_piattaforma_privilegi.py); per ogni altro ruolo restano solo policy
    # di SELECT.
    policy_gp = (
        "tenant_piattaforma_lettura",
        "tenant_piattaforma_inserimento",
        "tenant_piattaforma_aggiornamento",  # W-CFG-009: UPDATE della sola colonna `status`
    )
    assert [p for p in pol if p[0] not in policy_gp] == [
        ("tenant_elenco", "r"),
        ("tenant_elenco_retention", "r"),
        ("tenant_proprio", "r"),
    ], "solo SELECT: nessuna policy di scrittura"
    assert ("tenant_piattaforma_lettura", "r") in pol
    assert ("tenant_piattaforma_inserimento", "a") in pol
    assert ("tenant_piattaforma_aggiornamento", "w") in pol
    assert not [p for p in pol if p[1] == "*"]  # nessuna policy FOR ALL


def test_site_ha_chiavi_per_le_fk_composte_e_codice_unico_per_azienda(conn: psycopg.Connection[Any]) -> None:
    vincoli = {
        r[0]
        for r in conn.execute(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid IN ('public.site'::regclass, 'public.tec_allegato'::regclass)"
        )
    }
    assert {"site_tenant_id_id_key", "site_tenant_code_key", "tec_allegato_tenant_id_id_key"} <= vincoli


@pytest.mark.parametrize("ruolo", RUOLI_GRUPPO)
def test_ruoli_senza_privilegi_speciali_proprieta_o_ddl(conn: psycopg.Connection[Any], ruolo: str) -> None:
    attributi = conn.execute(
        "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, rolreplication, rolcanlogin "
        "FROM pg_roles WHERE rolname = %s",
        (ruolo,),
    ).fetchone()
    assert attributi == (False, False, False, False, False, False)
    assert conn.execute(
        "SELECT count(*) FROM pg_class WHERE relowner = %s::regrole", (ruolo,)
    ).fetchone() == (0,), "nessun oggetto di proprietà"
    assert conn.execute("SELECT has_schema_privilege(%s, 'public', 'CREATE')", (ruolo,)).fetchone() == (
        False,
    )
    assert conn.execute(
        "SELECT has_database_privilege(%s, current_database(), 'CREATE')", (ruolo,)
    ).fetchone() == (False,)


def test_login_di_prova_membri_dei_ruoli_di_gruppo_senza_bypass(app_dsn: str, maint_dsn: str) -> None:
    for dsn, gruppo in ((app_dsn, "hcm_runtime"), (maint_dsn, "hcm_maintenance")):
        with psycopg.connect(dsn) as c:
            riga = c.execute(
                "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, "
                "pg_has_role(current_user, %s, 'member') FROM pg_roles WHERE rolname = current_user",
                (gruppo,),
            ).fetchone()
            assert riga == (False, False, False, False, True)
            assert c.execute(
                "SELECT count(*) FROM pg_class WHERE relowner = current_user::regrole"
            ).fetchone() == (0,)


def test_runtime_non_scrive_il_registro_e_non_fa_ddl(conn: psycopg.Connection[Any]) -> None:
    for priv in ("INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
        assert conn.execute(
            "SELECT has_table_privilege('hcm_runtime', 'tenant', %s)", (priv,)
        ).fetchone() == (False,)
    assert conn.execute("SELECT has_table_privilege('hcm_runtime', 'tenant', 'SELECT')").fetchone() == (True,)
    for tabella in ATTESE:
        for priv in ("TRUNCATE", "REFERENCES", "TRIGGER"):
            assert conn.execute(
                "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
            ).fetchone() == (False,), f"{tabella}: {priv}"


def test_manutenzione_ha_solo_i_privilegi_minimi(conn: psycopg.Connection[Any]) -> None:
    tutte = [r[0] for r in conn.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
    assert "tenant" in tutte
    for tabella in tutte:
        concessi = {
            p
            for p in TUTTI
            if conn.execute("SELECT has_table_privilege('hcm_maintenance', %s, %s)", (tabella, p)).fetchone()
            == (True,)
        }
        assert concessi == PRIVILEGI_MANUTENZIONE.get(tabella, set()), tabella
    assert conn.execute(
        "SELECT has_column_privilege('hcm_maintenance', 'tenant', 'id', 'SELECT')"
    ).fetchone() == (True,)
    # W-CFG-009 (0026): `status` e `access_revision` leggibili (relay e riconciliazione solo per le aziende
    # attive); nessun'altra colonna del registro.
    for colonna in ("status", "access_revision"):
        assert conn.execute(
            "SELECT has_column_privilege('hcm_maintenance', 'tenant', %s, 'SELECT')", (colonna,)
        ).fetchone() == (True,), colonna
    for colonna in ("code", "name", "creato_il", "status_changed_at"):
        assert conn.execute(
            "SELECT has_column_privilege('hcm_maintenance', 'tenant', %s, 'SELECT')", (colonna,)
        ).fetchone() == (False,), colonna
    assert conn.execute(
        "SELECT has_column_privilege('hcm_maintenance', 'tenant', 'id', 'UPDATE')"
    ).fetchone() == (False,)


# --- L'inventario rileva i difetti (equivalente locale della PR sintetica che toglie una policy) -----


@pytest.mark.parametrize(
    ("ddl", "atteso"),
    [
        ("DROP POLICY tec_job_tenant ON tec_job", "tec_job: nessuna policy"),
        (
            "ALTER TABLE tec_outbox NO FORCE ROW LEVEL SECURITY",
            "tec_outbox: FORCE ROW LEVEL SECURITY assente",
        ),
        ("ALTER TABLE tec_allegato DISABLE ROW LEVEL SECURITY", "tec_allegato: RLS non abilitata"),
        (
            "ALTER POLICY tec_prenotazione_tenant ON tec_prenotazione USING (true)",
            "tec_prenotazione.tec_prenotazione_tenant: espressione non vincolata",
        ),
        (
            "DROP POLICY site_tenant ON site; CREATE POLICY site_tenant ON site FOR SELECT "
            "USING (tenant_id = NULLIF(current_setting('hcm.tenant_id', true), '')::uuid)",
            "site.site_tenant: comando r non coperto",
        ),
        (
            "ALTER TABLE tec_job DROP CONSTRAINT tec_job_tenant_fk",
            "tec_job: nessuna FK tenant_id -> tenant(id)",
        ),
        (
            "ALTER TABLE tec_indice_allegato DROP CONSTRAINT tec_indice_allegato_allegato_fk; "
            "ALTER TABLE tec_indice_allegato ADD FOREIGN KEY (allegato_id) REFERENCES tec_allegato (id)",
            "tec_indice_allegato -> tec_allegato: FK senza tenant_id",
        ),
        (
            "CREATE TABLE intrusa (id int, tenant_id uuid NOT NULL)",
            "intrusa: RLS non abilitata",
        ),
    ],
)
def test_l_inventario_rileva_i_difetti(conn: psycopg.Connection[Any], ddl: str, atteso: str) -> None:
    try:
        conn.execute(ddl)
        problemi = difetti_rls(conn)
    finally:
        conn.rollback()  # lo schema reale resta intatto
    assert any(p.startswith(atteso) for p in problemi), problemi
    assert difetti_rls(conn) == [], "dopo il rollback lo schema torna conforme"
