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
    "site",
    "tec_allegato",
    "tec_indice_allegato",
    "tec_indisponibilita",
    "tec_job",
    "tec_outbox",
    "tec_prenotazione",
}
RUOLI_GRUPPO = ("hcm_runtime", "hcm_maintenance")
# Privilegi di tabella della manutenzione: solo quanto serve a relay (outbox) e riconcilia (job).
PRIVILEGI_MANUTENZIONE = {"tec_outbox": {"SELECT"}, "tec_job": set()}  # a livello di tabella; colonne sotto
COLONNE_UPDATE_MANUTENZIONE = {("tec_outbox", "pubblicato_il")}
COLONNE_SELECT_JOB = {"id", "priorita", "stato", "aggiornato_il", "lease_fino"}
ESPRESSIONE = "(tenant_id = (NULLIF(current_setting('hcm.tenant_id'::text, true), ''::text))::uuid)"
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
            "pg_get_expr(polwithcheck, polrelid), polroles::oid[] FROM pg_policy WHERE polrelid = %s",
            (oid,),
        ).fetchall()
        if not policy:
            problemi.append(f"{nome}: nessuna policy")
        elif len(policy) != 1:
            problemi.append(f"{nome}: attesa esattamente una policy, trovate {len(policy)}")
        for pol, cmd, permissiva, usando, con_check, ruoli in policy:
            if not permissiva:
                problemi.append(f"{nome}.{pol}: policy restrittiva non attesa")
            if cmd != "*":  # sullo schema reale ogni tabella ha una policy unica per tutti i comandi
                problemi.append(f"{nome}.{pol}: comando {cmd} non coperto da USING e WITH CHECK")
            if list(ruoli) != [0]:
                problemi.append(f"{nome}.{pol}: ruoli diversi da PUBLIC")
            for espressione in (usando, con_check):
                if " ".join((espressione or "").split()) != ESPRESSIONE:
                    problemi.append(f"{nome}.{pol}: espressione diversa da quella attesa")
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
    assert pol == [("tenant_elenco", "r"), ("tenant_proprio", "r")], (
        "solo SELECT: nessuna policy di scrittura"
    )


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
    # Privilegi di colonna (has_column_privilege include quelli di tabella): solo quelli attesi.
    for tabella in tutte:
        colonne = [
            r[0]
            for r in conn.execute(
                "SELECT attname FROM pg_attribute "
                "WHERE attrelid = %s::regclass AND attnum > 0 AND NOT attisdropped",
                (tabella,),
            )
        ]
        for col in colonne:
            for priv in ("INSERT", "UPDATE", "REFERENCES"):
                ha = conn.execute(
                    "SELECT has_column_privilege('hcm_maintenance', %s, %s, %s)", (tabella, col, priv)
                ).fetchone() == (True,)
                assert ha == (priv == "UPDATE" and (tabella, col) in COLONNE_UPDATE_MANUTENZIONE), (
                    tabella,
                    col,
                    priv,
                )
    assert conn.execute(
        "SELECT has_column_privilege('hcm_maintenance', 'tec_outbox', 'payload', 'UPDATE')"
    ).fetchone() == (False,)
    selezionabili = {
        r[0]
        for r in conn.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid = 'tec_job'::regclass AND attnum > 0"
        )
        if conn.execute(
            "SELECT has_column_privilege('hcm_maintenance', 'tec_job', %s, 'SELECT')", (r[0],)
        ).fetchone()
        == (True,)
    }
    assert selezionabili == COLONNE_SELECT_JOB
    assert conn.execute(
        "SELECT has_column_privilege('hcm_maintenance', 'tenant', 'id', 'SELECT')"
    ).fetchone() == (True,)
    for colonna in ("code", "name", "status"):
        assert conn.execute(
            "SELECT has_column_privilege('hcm_maintenance', 'tenant', %s, 'SELECT')", (colonna,)
        ).fetchone() == (False,), colonna


def test_nessun_login_membro_di_entrambi_i_ruoli_di_gruppo(conn: psycopg.Connection[Any]) -> None:
    doppi = conn.execute(
        """
        SELECT r.rolname FROM pg_roles r
        WHERE r.rolcanlogin AND NOT r.rolsuper
          AND pg_has_role(r.oid, 'hcm_runtime', 'member')
          AND pg_has_role(r.oid, 'hcm_maintenance', 'member')
        """
    ).fetchall()
    assert doppi == []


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
            "tec_prenotazione.tec_prenotazione_tenant: espressione diversa",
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
            "ALTER POLICY tec_job_tenant ON tec_job USING ((tenant_id = "
            "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid) OR true)",
            "tec_job.tec_job_tenant: espressione diversa",
        ),
        (
            "CREATE POLICY seconda ON tec_job USING (true)",
            "tec_job: attesa esattamente una policy",
        ),
        (
            "ALTER POLICY tec_job_tenant ON tec_job TO hcm_runtime",
            "tec_job.tec_job_tenant: ruoli diversi da PUBLIC",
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
