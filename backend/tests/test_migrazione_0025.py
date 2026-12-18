"""Migrazione 0025: gestore piattaforma e attivazione delle aziende (W-CFG-001; DEC-55, DEC-56, DEC-59).

Ruoli reali. Provata: forma dello schema, rifiuto dell'upgrade se il ruolo `hcm_platform` manca o ha attributi
speciali o ruoli di gruppo o se esistono codici azienda fuori formato, downgrade fail closed con dati di
piattaforma (identita, evento di piattaforma, evento di sicurezza `piattaforma`), downgrade e nuovo upgrade
puliti. Il ruolo e di cluster (marcatore di prova): ogni modifica fatta qui e ripristinata. Dati sintetici.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, svuota_rettifiche_di_prova
from tests.piattaforma_ambiente import nuovo_gp, svuota_piattaforma_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
GP = "hcm_platform"
TABELLE = (
    "platform_identity",
    "platform_credential",
    "platform_totp",
    "platform_session",
    "platform_throttle",
    "platform_audit_event",
)
FUNZIONI = (
    "piattaforma_rigenera_credenziale",
    "piattaforma_solo_azienda_nuova",
    "security_audit_event_piattaforma",
)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_piattaforma_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def admin() -> psycopg.Connection[Any]:
    return psycopg.connect(os.environ["HCM_PG_ADMIN_DSN"], autocommit=True)


def a_0024(schema: str) -> None:
    migrate.run(schema, "downgrade", "0024")
    assert versione(schema) == "0024"


# --- Forma dello schema --------------------------------------------------------------------------------


def test_schema_dopo_la_0025(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for t in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (t,)).fetchone() != (None,)
            colonne = {
                r[0]
                for r in c.execute(
                    "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (t,)
                )
            }
            assert "tenant_id" not in colonne, t  # l'identita del GP non appartiene a nessuna azienda
        # registro di piattaforma: trigger di sola aggiunta
        assert {
            r[0]
            for r in c.execute(
                "SELECT tgname FROM pg_trigger WHERE tgrelid = 'platform_audit_event'::regclass AND NOT tgisinternal"  # noqa: E501
            )
        } == {"platform_audit_event_no_change", "platform_audit_event_no_truncate"}
        # actor_kind accetta `piattaforma`
        definizione = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'security_audit_event_actor_kind_check'"  # noqa: E501
        ).fetchone()
        assert definizione is not None and "'piattaforma'" in definizione[0]
        # trigger di provisioning sulle cinque tabelle
        assert {
            r[0]
            for r in c.execute("SELECT tgname FROM pg_trigger WHERE tgname LIKE '%\\_piattaforma\\_nuova'")
        } == {
            f"{t}_piattaforma_nuova"
            for t in (
                "site",
                "account",
                "account_site_scope",
                "credential",
                "account_status_event",
                "security_audit_event",
            )
        }
        # nessuna nuova funzione SECURITY DEFINER oltre a quella di rigenerazione (DEC-59)
        assert {
            r[0]
            for r in c.execute("SELECT proname FROM pg_proc WHERE prosecdef AND proname LIKE 'piattaforma%'")
        } == {"piattaforma_rigenera_credenziale"}
        # le tabelle di piattaforma non sono tenant-scoped ne hanno una policy
        assert c.execute(
            "SELECT count(*) FROM pg_policy WHERE polrelid = ANY (%s::regclass[])", (list(TABELLE),)
        ).fetchone() == (0,)


def test_vincoli_della_identita_e_dei_titoli(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for username in ("AB", "ha spazi", "Maiuscolo", "x" * 70):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(
                    "INSERT INTO platform_identity (username_normalized, display_name) VALUES (%s, 'x')",
                    (username,),
                )
            c.rollback()
        g = c.execute(
            "INSERT INTO platform_identity (username_normalized, display_name) VALUES ('gestore.uno', 'Uno') RETURNING id"  # noqa: E501
        ).fetchone()
        assert g is not None
        with pytest.raises(psycopg.errors.UniqueViolation):
            c.execute(
                "INSERT INTO platform_identity (username_normalized, display_name) VALUES ('gestore.uno', 'Due')"  # noqa: E501
            )
        c.rollback()
        g = c.execute(
            "INSERT INTO platform_identity (username_normalized, display_name) VALUES ('gestore.uno', 'Uno') RETURNING id"  # noqa: E501
        ).fetchone()
        assert g is not None
        with pytest.raises(psycopg.errors.CheckViolation):  # solo Argon2id
            c.execute(
                "INSERT INTO platform_credential (identity_id, password_hash, algorithm_params) VALUES (%s, 'md5abc', 'x')",  # noqa: E501
                (g[0],),
            )
        c.rollback()


# --- Rifiuti dell'upgrade -----------------------------------------------------------------------------


def test_upgrade_rifiutato_se_il_ruolo_ha_attributi_speciali_ruoli_di_gruppo_o_manca(schema: str) -> None:
    a_0024(schema)
    try:
        for alter, atteso in (
            ("BYPASSRLS", "attributi speciali"),
            ("CREATEDB", "attributi speciali"),
            ("CREATEROLE", "attributi speciali"),
        ):
            with admin() as a:
                a.execute(f"ALTER ROLE {GP} {alter}")
            try:
                with pytest.raises(Exception, match=atteso):
                    migrate.run(schema, "upgrade", "head")
            finally:
                with admin() as a:
                    a.execute(f"ALTER ROLE {GP} NOBYPASSRLS NOCREATEDB NOCREATEROLE")
            assert versione(schema) == "0024"
        with admin() as a:
            a.execute(f"GRANT hcm_maintenance TO {GP}")
        try:
            with pytest.raises(Exception, match="membro di altri ruoli"):
                migrate.run(schema, "upgrade", "head")
        finally:
            with admin() as a:
                a.execute(f"REVOKE hcm_maintenance FROM {GP}")
        # un ruolo membro di hcm_platform erediterebbe i suoi privilegi: rifiuto (rilievo 6)
        with admin() as a:
            a.execute("CREATE ROLE hcm_test_figlio_gp NOLOGIN")
            a.execute(f"GRANT {GP} TO hcm_test_figlio_gp")
        try:
            with pytest.raises(Exception, match="membri di"):
                migrate.run(schema, "upgrade", "head")
        finally:
            with admin() as a:
                a.execute("DROP ROLE hcm_test_figlio_gp")
        with admin() as a:
            a.execute(f"ALTER ROLE {GP} RENAME TO hcm_platform_assente")
        try:
            with pytest.raises(Exception, match="manca"):
                migrate.run(schema, "upgrade", "head")
        finally:
            with admin() as a:
                a.execute(f"ALTER ROLE hcm_platform_assente RENAME TO {GP}")
        assert versione(schema) == "0024"
        migrate.run(schema, "upgrade", "head")  # positivo: col ruolo a posto la migrazione passa
        assert versione(schema) == VERSIONE_TESTA
    finally:
        if versione(schema) != VERSIONE_TESTA:
            migrate.run(schema, "upgrade", "head")


def test_upgrade_rifiutato_con_un_codice_azienda_fuori_formato(schema: str) -> None:
    a_0024(schema)
    try:
        with psycopg.connect(schema) as c:
            c.execute(
                "INSERT INTO tenant (id, code, name) VALUES (%s, 'Codice Storto', 'Prova')", (uuid.uuid4(),)
            )
        with pytest.raises(Exception, match="tenant_code_forma"):
            migrate.run(schema, "upgrade", "head")
        assert versione(schema) == "0024"
    finally:
        with psycopg.connect(schema) as c:
            c.execute("DELETE FROM tenant WHERE code = 'Codice Storto'")
        migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA


# --- Downgrade ----------------------------------------------------------------------------------------


def test_downgrade_rifiuta_con_un_identita_di_piattaforma(schema: str) -> None:
    nuovo_gp(schema)
    with pytest.raises(Exception, match="downgrade 0025 rifiutato"):
        migrate.run(schema, "downgrade", "0024")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    svuota_piattaforma_di_prova(schema)
    migrate.run(schema, "downgrade", "0024")
    migrate.run(schema, "upgrade", "head")


def test_downgrade_rifiuta_con_un_evento_di_piattaforma(schema: str, platform_dsn: str) -> None:
    with psycopg.connect(platform_dsn) as c:
        c.execute(
            "INSERT INTO platform_audit_event (action_code, outcome, correlation_id) "
            "VALUES ('platform.prova', 'consentito', 'cid-12345678')"
        )
        c.commit()
    with pytest.raises(Exception, match="downgrade 0025 rifiutato"):
        migrate.run(schema, "downgrade", "0024")
    assert versione(schema) == VERSIONE_TESTA
    svuota_piattaforma_di_prova(schema)


def test_downgrade_rifiuta_con_un_evento_di_sicurezza_piattaforma(schema: str, platform_dsn: str) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        t = uuid.uuid4()
        c.execute("INSERT INTO tenant (id, code, name) VALUES (%s, %s, 'x')", (t, t.hex))
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(t),))
        c.execute(
            "INSERT INTO security_audit_event (tenant_id, actor_kind, attore_verificato, action_code, outcome, "  # noqa: E501
            "correlation_id) VALUES (%s, 'piattaforma', true, 'platform.tenant_provisioned', 'consentito', 'cid-12345678')",  # noqa: E501
            (t,),
        )
        c.commit()
    del az
    with pytest.raises(Exception, match="downgrade 0025 rifiutato"):
        migrate.run(schema, "downgrade", "0024")
    assert versione(schema) == VERSIONE_TESTA
    svuota_piattaforma_di_prova(schema)


def test_downgrade_pulito_toglie_tutto_e_il_nuovo_upgrade_lo_rimette(schema: str) -> None:
    migrate.run(schema, "downgrade", "0024")
    with psycopg.connect(schema) as c:
        for t in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (t,)).fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = ANY (%s)", (list(FUNZIONI),)
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgname LIKE '%\\_piattaforma%' AND NOT tgisinternal"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_policy WHERE polname LIKE 'tenant\\_piattaforma%'"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_constraint WHERE conname = 'tenant_code_forma'"
        ).fetchone() == (0,)
        # hcm_platform non conserva privilegi di tabella ne funzioni nominate
        assert c.execute(
            "SELECT count(*) FROM information_schema.role_table_grants WHERE grantee = %s", (GP,)
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM information_schema.column_privileges WHERE grantee = %s AND table_schema = 'public'",  # noqa: E501
            (GP,),
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT coalesce(nspacl::text, '') NOT LIKE %s FROM pg_namespace WHERE nspname = 'public'",
            (f"%{GP}=%",),
        ).fetchone() == (True,)  # nessuna concessione esplicita sullo schema
        assert c.execute(
            "SELECT has_function_privilege(%s, 'auth_cred_crea(uuid, text, text, timestamptz, timestamptz)', 'EXECUTE')",  # noqa: E501
            (GP,),
        ).fetchone() == (False,)
        # il vecchio CHECK di actor_kind e tornato
        definizione = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'security_audit_event_actor_kind_check'"  # noqa: E501
        ).fetchone()
        assert definizione is not None and "piattaforma" not in definizione[0]
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for t in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (t,)).fetchone() != (None,)
        assert c.execute("SELECT has_table_privilege(%s, 'tenant', 'SELECT')", (GP,)).fetchone() == (True,)
