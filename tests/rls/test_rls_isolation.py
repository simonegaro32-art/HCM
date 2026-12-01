"""Prove positive e negative di isolamento tenant (HCM-16 §16.14 CI-01/CI-02, fixture).

Un test negativo fallisce la build se un accesso non autorizzato riesce.
Ogni negativo ha un positivo equivalente per evitare falsi verdi.
"""
from __future__ import annotations

import pytest
import psycopg
from psycopg import errors

from conftest import TENANT_A, TENANT_B, set_tenant



# --- CI-01: inventario ruoli, tabelle tenant, RLS -------------------------------------------

def test_app_role_has_no_bypass(admin_conn):
    row = admin_conn.execute(
        "SELECT rolsuper, rolbypassrls, rolcreaterole, rolcreatedb FROM pg_roles WHERE rolname = 'hcm_app'"
    ).fetchone()
    assert row is not None, "ruolo hcm_app assente"
    assert row == (False, False, False, False), f"attributi privilegiati su hcm_app: {row}"


def test_app_role_owns_nothing(admin_conn):
    owned = admin_conn.execute(
        """
        SELECT n.nspname || '.' || c.relname
        FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
        WHERE pg_get_userbyid(c.relowner) = 'hcm_app'
        """
    ).fetchall()
    assert owned == [], f"hcm_app è proprietario di: {owned}"


def _tenant_tables(admin_conn):
    return admin_conn.execute(
        """
        SELECT c.oid, n.nspname, c.relname, c.relrowsecurity, c.relforcerowsecurity
        FROM pg_class c
        JOIN pg_namespace n ON n.oid = c.relnamespace
        JOIN pg_attribute a ON a.attrelid = c.oid AND a.attname = 'tenant_id' AND NOT a.attisdropped
        WHERE c.relkind IN ('r', 'p')
          AND n.nspname NOT IN ('pg_catalog', 'information_schema')
          AND n.nspname NOT LIKE 'pg_toast%%'
        ORDER BY 2, 3
        """
    ).fetchall()


def test_inventory_finds_tenant_tables(admin_conn):
    # Positivo: l'inventario deve vedere almeno la tabella di fixture, altrimenti è cieco.
    names = {f"{s}.{t}" for _, s, t, _, _ in _tenant_tables(admin_conn)}
    assert "fixture.visit" in names


def test_every_tenant_table_has_forced_rls_and_strict_policy(admin_conn):
    problems = []
    for oid, schema, table, rls, force in _tenant_tables(admin_conn):
        name = f"{schema}.{table}"
        if not rls:
            problems.append(f"{name}: RLS non abilitata")
        if not force:
            problems.append(f"{name}: FORCE ROW LEVEL SECURITY assente")
        policies = admin_conn.execute(
            "SELECT polname, polcmd, polpermissive, pg_get_expr(polqual, polrelid), "
            "pg_get_expr(polwithcheck, polrelid) FROM pg_policy WHERE polrelid = %s",
            (oid,),
        ).fetchall()
        if not policies:
            problems.append(f"{name}: nessuna policy (con RLS attiva = nessun accesso, ma copertura non dichiarata)")
        # polcmd: r=SELECT, a=INSERT, w=UPDATE, d=DELETE, *=ALL
        required = {"*": ("USING", "WITH CHECK"), "w": ("USING", "WITH CHECK"),
                    "r": ("USING",), "d": ("USING",), "a": ("WITH CHECK",)}
        for polname, cmd, _permissive, qual, check in policies:
            exprs = {"USING": qual, "WITH CHECK": check}
            for label in required[cmd]:
                expr = exprs[label]
                if expr is None:
                    problems.append(f"{name}.{polname}: {label} mancante")
                elif "tenant_id" not in expr:
                    problems.append(f"{name}.{polname}: {label} non vincola tenant_id ({expr})")
    assert problems == [], "Difetti RLS:\n" + "\n".join(problems)


# --- CI-02: lettura -------------------------------------------------------------------------

def test_tenant_reads_own_rows(app_conn):
    with app_conn.cursor() as cur:
        set_tenant(cur, TENANT_A)
        cur.execute("SELECT note FROM fixture.visit ORDER BY note")
        assert [r[0] for r in cur.fetchall()] == ["A-1", "A-2"]


def test_tenant_cannot_read_other_tenant(app_conn):
    with app_conn.cursor() as cur:
        set_tenant(cur, TENANT_A)
        cur.execute("SELECT count(*) FROM fixture.visit WHERE tenant_id = %s", (TENANT_B,))
        assert cur.fetchone()[0] == 0
        cur.execute("SELECT count(*) FROM fixture.visit WHERE tenant_id <> %s", (TENANT_A,))
        assert cur.fetchone()[0] == 0


def test_missing_context_returns_nothing(app_conn):
    with app_conn.cursor() as cur:
        cur.execute("SELECT count(*) FROM fixture.visit")
        assert cur.fetchone()[0] == 0


def test_unknown_tenant_returns_nothing(app_conn):
    with app_conn.cursor() as cur:
        set_tenant(cur, "cccccccc-0000-4000-8000-000000000003")
        cur.execute("SELECT count(*) FROM fixture.visit")
        assert cur.fetchone()[0] == 0


def test_malformed_context_fails_closed(app_conn):
    with app_conn.cursor() as cur:
        set_tenant(cur, "non-un-uuid")
        with pytest.raises(psycopg.DataError):
            cur.execute("SELECT count(*) FROM fixture.visit")


# --- CI-02: scrittura -----------------------------------------------------------------------

def test_insert_own_tenant_allowed(app_conn):
    with app_conn.cursor() as cur:
        set_tenant(cur, TENANT_A)
        cur.execute(
            "INSERT INTO fixture.visit (tenant_id, id, note) VALUES (%s, gen_random_uuid(), 'A-tmp')",
            (TENANT_A,),
        )
        assert cur.rowcount == 1
    app_conn.rollback()


def test_insert_for_other_tenant_rejected(app_conn):
    with app_conn.cursor() as cur:
        set_tenant(cur, TENANT_A)
        with pytest.raises(errors.InsufficientPrivilege):
            cur.execute(
                "INSERT INTO fixture.visit (tenant_id, id, note) VALUES (%s, gen_random_uuid(), 'intruso')",
                (TENANT_B,),
            )
    app_conn.rollback()


def test_update_own_tenant_allowed(app_conn):
    with app_conn.cursor() as cur:
        set_tenant(cur, TENANT_A)
        cur.execute("UPDATE fixture.visit SET note = note WHERE tenant_id = %s", (TENANT_A,))
        assert cur.rowcount == 2
    app_conn.rollback()


def test_update_and_delete_other_tenant_have_no_effect(app_conn, admin_conn):
    with app_conn.cursor() as cur:
        set_tenant(cur, TENANT_A)
        cur.execute("UPDATE fixture.visit SET note = 'manomesso' WHERE tenant_id = %s", (TENANT_B,))
        assert cur.rowcount == 0
        cur.execute("DELETE FROM fixture.visit WHERE tenant_id = %s", (TENANT_B,))
        assert cur.rowcount == 0
    app_conn.commit()
    notes = admin_conn.execute(
        "SELECT note FROM fixture.visit WHERE tenant_id = %s", (TENANT_B,)
    ).fetchall()
    assert notes == [("B-1",)]


def test_cannot_move_row_to_other_tenant(app_conn):
    with app_conn.cursor() as cur:
        set_tenant(cur, TENANT_A)
        with pytest.raises(errors.InsufficientPrivilege):
            cur.execute("UPDATE fixture.visit SET tenant_id = %s WHERE note = 'A-1'", (TENANT_B,))
    app_conn.rollback()


# --- CI-04 (meccanismo): il contesto non sopravvive alla transazione ------------------------

@pytest.mark.parametrize("ending", ["commit", "rollback", "exception"])
def test_context_does_not_leak_on_reused_connection(app_conn, ending):
    with app_conn.cursor() as cur:
        set_tenant(cur, TENANT_A)
        cur.execute("SELECT count(*) FROM fixture.visit")
        assert cur.fetchone()[0] == 2  # positivo: il contesto funziona dentro la transazione
        if ending == "exception":
            with pytest.raises(psycopg.errors.DivisionByZero):
                cur.execute("SELECT 1/0")
    if ending == "commit":
        app_conn.commit()
    else:
        app_conn.rollback()
    with app_conn.cursor() as cur:
        cur.execute("SELECT coalesce(current_setting('app.tenant_id', true), '')")
        assert cur.fetchone()[0] == ""
        cur.execute("SELECT count(*) FROM fixture.visit")
        assert cur.fetchone()[0] == 0
