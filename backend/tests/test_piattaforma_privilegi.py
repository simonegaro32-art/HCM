"""Privilegi e RLS del ruolo `hcm_platform` (W-CFG-001; DEC-55, DEC-56; DAT-019, PER-003).

Ruoli reali: proprietario, runtime, manutenzione, conservazione e piattaforma. Inventario dei privilegi
(esatto: un privilegio in piu o in meno rompe la prova), nessuna lettura dei dati d'azienda da parte del GP,
runtime e ruoli di servizio senza accesso alle tabelle `platform_*`, eccezione di provisioning ammessa solo
nella transazione che crea l'azienda, policy del registro, eventi `piattaforma` scrivibili solo dal GP,
registro di piattaforma di sola aggiunta e funzione di rigenerazione riservata. Dati sintetici.
"""

from __future__ import annotations

import os
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from psycopg.conninfo import conninfo_to_dict, make_conninfo

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova
from tests.piattaforma_ambiente import svuota_piattaforma_di_prova
from tests.test_isolamento_inventario import tabelle_tenant

pytestmark = pytest.mark.db
GP = "hcm_platform"
PLATFORM = (
    "platform_identity",
    "platform_credential",
    "platform_totp",
    "platform_session",
    "platform_throttle",
    "platform_audit_event",
)
SERVIZIO = ("hcm_runtime", "hcm_maintenance", "hcm_retention")
TUTTI = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
SEGNAPOSTO = "00000000-0000-0000-0000-00000000fa11"

# Inventario ATTESO dei privilegi di tabella e di colonna di hcm_platform (nient'altro).
TABELLA_ATTESA = {
    ("platform_identity", "SELECT"),
    ("platform_credential", "SELECT"),
    ("platform_totp", "SELECT"),
    ("platform_session", "SELECT"),
    ("platform_throttle", "SELECT"),
    ("platform_throttle", "INSERT"),
    ("platform_throttle", "UPDATE"),
    ("tenant", "SELECT"),
    ("tenant_status_event", "SELECT"),  # W-CFG-009: registro degli eventi di stato (sola aggiunta)
}
COLONNA_ATTESA = {
    ("platform_totp", "UPDATE", "secret_cipher"),
    ("platform_totp", "UPDATE", "key_version"),
    ("platform_totp", "UPDATE", "last_accepted_counter"),
    ("platform_session", "INSERT", "id"),
    ("platform_session", "INSERT", "identity_id"),
    ("platform_session", "INSERT", "auth_revision"),
    ("platform_session", "INSERT", "refresh_digest"),
    ("platform_session", "INSERT", "issued_at"),
    ("platform_session", "INSERT", "rotated_at"),
    ("platform_session", "INSERT", "absolute_expires_at"),
    ("platform_session", "UPDATE", "refresh_digest"),
    ("platform_session", "UPDATE", "previous_digest"),
    ("platform_session", "UPDATE", "rotated_at"),
    ("platform_session", "UPDATE", "revoked_at"),
    ("platform_audit_event", "INSERT", "actor_ref"),
    ("platform_audit_event", "INSERT", "action_code"),
    ("platform_audit_event", "INSERT", "outcome"),
    ("platform_audit_event", "INSERT", "reason_code"),
    ("platform_audit_event", "INSERT", "target_type"),
    ("platform_audit_event", "INSERT", "target_ref"),
    ("platform_audit_event", "INSERT", "correlation_id"),
    ("tenant", "INSERT", "id"),
    ("tenant", "INSERT", "code"),
    ("tenant", "INSERT", "name"),
    # W-CFG-009: SOLO lo stato; revisione di accesso e istante li assegna il trigger del database
    ("tenant", "UPDATE", "status"),
    *(
        ("tenant_status_event", "INSERT", c)
        for c in "tenant_ref from_status to_status reason_code actor_ref correlation_id".split()
    ),
    # eccezione nominata di provisioning (DEC-56): solo INSERT, mai SELECT, UPDATE o DELETE
    ("site", "INSERT", "id"),
    ("site", "INSERT", "tenant_id"),
    ("site", "INSERT", "code"),
    ("site", "INSERT", "name"),
    ("site", "INSERT", "timezone"),
    ("account", "INSERT", "id"),
    ("account", "INSERT", "tenant_id"),
    ("account", "INSERT", "username_normalized"),
    ("account", "INSERT", "display_name"),
    ("account", "INSERT", "role_code"),
    # nessuno stato, autore o data di account: default della tabella (il GP non li valorizza)
    ("credential", "INSERT", "tenant_id"),
    ("credential", "INSERT", "account_id"),
    ("credential", "INSERT", "password_hash"),
    ("credential", "INSERT", "algorithm_params"),
    ("credential", "INSERT", "must_change"),
    ("credential", "INSERT", "temp_expires_at"),
    ("credential", "INSERT", "changed_at"),
    ("account_site_scope", "INSERT", "tenant_id"),
    ("account_site_scope", "INSERT", "account_id"),
    ("account_site_scope", "INSERT", "site_id"),
    ("account_site_scope", "INSERT", "granted_at"),
    ("account_site_scope", "INSERT", "granted_by"),
    ("account_status_event", "INSERT", "tenant_id"),
    ("account_status_event", "INSERT", "account_id"),
    ("account_status_event", "INSERT", "from_status"),
    ("account_status_event", "INSERT", "to_status"),
    ("account_status_event", "INSERT", "reason_code"),
    ("account_status_event", "INSERT", "actor_account_id"),
    ("account_status_event", "INSERT", "recorded_at"),
    ("account_status_event", "INSERT", "correlation_id"),
    *(
        ("security_audit_event", "INSERT", c)
        for c in (
            "tenant_id actor_kind attore_verificato action_code outcome object_code "
            "target_type target_ref subject_account_ref scope_site_id correlation_id"
        ).split()
    ),
}
DEFINER_ATTESE = {"piattaforma_rigenera_credenziale"}  # NON auth_cred_crea (rilievo 2 della revisione)
# Colonne di `tenant` visibili al GP (SELECT di tabella: serve la colonna di sistema xmin al trigger).
COLONNE_TENANT_ATTESE = {"id", "code", "name", "status", "creato_il", "access_revision", "status_changed_at"}


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    from tests.account_ambiente import svuota_rettifiche_di_prova

    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_piattaforma_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def ha_privilegio(c: psycopg.Connection[Any], ruolo: str, tabella: str, privilegio: str) -> bool:
    """Privilegio di tabella o, dove il linguaggio lo prevede, di una qualunque colonna."""
    riga = c.execute("SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, privilegio)).fetchone()
    if riga == (True,):
        return True
    if privilegio in ("SELECT", "INSERT", "UPDATE", "REFERENCES"):
        riga = c.execute(
            "SELECT has_any_column_privilege(%s, %s, %s)", (ruolo, tabella, privilegio)
        ).fetchone()
    return riga == (True,)


def privilegi_tabella(c: psycopg.Connection[Any], ruolo: str) -> set[tuple[str, str]]:
    righe = c.execute(
        "SELECT table_name, privilege_type FROM information_schema.role_table_grants "
        "WHERE grantee = %s AND table_schema = 'public'",
        (ruolo,),
    ).fetchall()
    return {(r[0], r[1]) for r in righe}


def privilegi_colonna(c: psycopg.Connection[Any], ruolo: str) -> set[tuple[str, str, str]]:
    righe = c.execute(
        "SELECT table_name, privilege_type, column_name FROM information_schema.column_privileges "
        "WHERE grantee = %s AND table_schema = 'public'",
        (ruolo,),
    ).fetchall()
    return {(r[0], r[1], r[2]) for r in righe}


# --- Il ruolo --------------------------------------------------------------------------------------


def test_il_ruolo_non_ha_attributi_speciali_proprieta_ddl_ne_ruoli_di_gruppo(schema: str) -> None:
    with psycopg.connect(schema) as c:
        assert c.execute(
            "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, rolreplication, rolcanlogin "
            "FROM pg_roles WHERE rolname = %s",
            (GP,),
        ).fetchone() == (False, False, False, False, False, True)
        assert c.execute(
            "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member WHERE r.rolname = %s",
            (GP,),
        ).fetchone() == (0,)
        # nessun ruolo e membro di hcm_platform (erediterebbe i suoi privilegi)
        assert c.execute(
            "SELECT count(*) FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid WHERE r.rolname = %s",
            (GP,),
        ).fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM pg_class WHERE relowner = %s::regrole", (GP,)).fetchone() == (
            0,
        )
        assert c.execute("SELECT has_schema_privilege(%s, 'public', 'CREATE')", (GP,)).fetchone() == (False,)
        assert c.execute(
            "SELECT has_database_privilege(%s, current_database(), 'CREATE')", (GP,)
        ).fetchone() == (False,)


def test_il_login_del_gp_e_senza_bypass_e_non_ha_i_ruoli_applicativi(platform_dsn: str) -> None:
    with psycopg.connect(platform_dsn) as c:
        riga = c.execute(
            "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, pg_has_role(current_user, 'hcm_runtime', 'member'), "  # noqa: E501
            "pg_has_role(current_user, 'hcm_maintenance', 'member') FROM pg_roles WHERE rolname = current_user"  # noqa: E501
        ).fetchone()
        assert riga == (False, False, False, False, False, False)


# --- Inventario dei privilegi ------------------------------------------------------------------------


def test_inventario_esatto_dei_privilegi_di_hcm_platform(schema: str) -> None:
    with psycopg.connect(schema) as c:
        assert privilegi_tabella(c, GP) == TABELLA_ATTESA
        assert privilegi_colonna(c, GP) >= COLONNA_ATTESA  # le colonne dei privilegi di tabella si aggiungono
        extra = privilegi_colonna(c, GP) - COLONNA_ATTESA
        # le sole colonne in piu sono quelle coperte dai privilegi di tabella attesi (SELECT/INSERT/UPDATE)
        assert all((t, p) in TABELLA_ATTESA for t, p, _ in extra), extra
        # nessun privilegio di sequenza o di funzione di dominio oltre alle due funzioni nominate
        definer = {
            r[0]
            for r in c.execute(
                "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
                "WHERE n.nspname = 'public' AND p.prosecdef AND has_function_privilege(%s, p.oid, 'EXECUTE')",
                (GP,),
            ).fetchall()
        }
        assert definer == DEFINER_ATTESE
        assert c.execute(
            "SELECT has_function_privilege(%s, 'auth_cred_crea(uuid, text, text, timestamptz, timestamptz)', 'EXECUTE')",  # noqa: E501
            (GP,),
        ).fetchone() == (False,)


def test_colonne_di_tenant_visibili_al_gp_sono_un_insieme_fisso(schema: str) -> None:
    """SELECT di tabella su `tenant` (serve `xmin`): una colonna nuova diventerebbe visibile in silenzio."""
    with psycopg.connect(schema) as c:
        colonne = {
            r[0]
            for r in c.execute(
                "SELECT attname FROM pg_attribute WHERE attrelid = 'tenant'::regclass AND attnum > 0 "
                "AND NOT attisdropped AND has_column_privilege(%s, attrelid, attnum, 'SELECT')",
                (GP,),
            )
        }
        assert colonne == COLONNE_TENANT_ATTESE
        # le colonne di tabella sono esattamente quelle: nessuna oltre al registro di metadati
        tutte = {
            r[0]
            for r in c.execute(
                "SELECT attname FROM pg_attribute WHERE attrelid = 'tenant'::regclass AND attnum > 0 "
                "AND NOT attisdropped"
            )
        }
        assert tutte == COLONNE_TENANT_ATTESE


def test_il_gp_non_scrive_identita_credenziale_e_totp_ne_la_nuova_credenziale_a_mano(
    schema: str, platform_dsn: str
) -> None:
    """Il primo GP lo crea solo la riga di comando col ruolo proprietario (rilievo 4)."""
    with psycopg.connect(platform_dsn) as c:
        for sql in (
            "INSERT INTO platform_identity (username_normalized, display_name) VALUES ('gp.intruso', 'x')",
            "INSERT INTO platform_credential (identity_id, password_hash, algorithm_params) "
            "VALUES (gen_random_uuid(), '$argon2id$x', 'x')",
            "INSERT INTO platform_totp (identity_id, secret_cipher, key_version) "
            "VALUES (gen_random_uuid(), '\\x00', 'v1')",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
            c.rollback()


def test_il_gp_non_legge_ne_modifica_nessuna_tabella_d_azienda_oltre_al_registro(schema: str) -> None:
    with psycopg.connect(schema) as c:
        tabelle = set(tabelle_tenant(c))
        assert {
            "account",
            "credential",
            "session",
            "security_audit_event",
            "operational_history_event",
        } <= tabelle
        for t in sorted(tabelle):
            for privilegio in ("SELECT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES"):
                assert not ha_privilegio(c, GP, t, privilegio), (t, privilegio)
        # nessun INSERT fuori dalle cinque tabelle del provisioning
        inseribili = {
            t
            for t in tabelle
            if c.execute("SELECT has_any_column_privilege(%s, %s, 'INSERT')", (GP, t)).fetchone() == (True,)
        }
        assert inseribili == {
            "site",
            "account",
            "account_site_scope",
            "credential",
            "account_status_event",
            "security_audit_event",
        }


@pytest.mark.parametrize("ruolo", SERVIZIO)
def test_runtime_manutenzione_e_conservazione_non_hanno_nessun_privilegio_su_platform(
    schema: str, ruolo: str
) -> None:
    with psycopg.connect(schema) as c:
        for t in PLATFORM:
            for privilegio in TUTTI:
                assert not ha_privilegio(c, ruolo, t, privilegio), (ruolo, t, privilegio)
        assert c.execute(
            "SELECT has_function_privilege(%s, 'piattaforma_rigenera_credenziale(uuid, text, text, text)', "
            "'EXECUTE')",
            (ruolo,),
        ).fetchone() == (False,)


def test_con_i_login_reali_runtime_manutenzione_e_conservazione_non_leggono_platform(
    schema: str, app_dsn: str, maint_dsn: str, retention_dsn: str
) -> None:
    for dsn in (app_dsn, maint_dsn, retention_dsn):
        for t in PLATFORM:
            with psycopg.connect(dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(f"SELECT count(*) FROM {t}")  # noqa: S608
        with psycopg.connect(dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT piattaforma_rigenera_credenziale(gen_random_uuid(), 'x', 'x', 'c')")
    with psycopg.connect(app_dsn) as c:  # controllo positivo: il runtime legge ancora il proprio registro
        c.execute("SELECT count(*) FROM tenant").fetchone()


def test_i_default_privileges_del_runtime_non_toccano_le_tabelle_platform(schema: str) -> None:
    """0005 concede DML sulle tabelle future: la 0025 lo toglie a ogni tabella di piattaforma."""
    with psycopg.connect(schema) as c:
        concesse = c.execute(
            "SELECT count(*) FROM information_schema.role_table_grants "
            "WHERE grantee = 'hcm_runtime' AND table_name LIKE 'platform\\_%%'"
        ).fetchone()
        assert concesse == (0,)
        assert c.execute(
            "SELECT count(*) FROM information_schema.role_table_grants "
            "WHERE grantee = 'hcm_runtime' AND table_name = 'tenant' AND privilege_type <> 'SELECT'"
        ).fetchone() == (0,)


# --- RLS e provisioning ---------------------------------------------------------------------------


def nuovo_tenant_gp(c: psycopg.Connection[Any], codice: str | None = None) -> uuid.UUID:
    t = uuid.uuid4()
    c.execute(
        "INSERT INTO tenant (id, code, name) VALUES (%s, %s, 'Azienda sintetica')", (t, codice or t.hex)
    )
    return t


def con_contesto(c: psycopg.Connection[Any], tenant: uuid.UUID) -> None:
    c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))


def test_provisioning_riesce_solo_con_contesto_sull_azienda_appena_creata(
    schema: str, platform_dsn: str
) -> None:
    sede = uuid.uuid4()
    with psycopg.connect(platform_dsn) as c:
        t = nuovo_tenant_gp(c)
        # senza contesto la RLS FORCE rifiuta (fail closed)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'S', 'S')", (sede, t))
        c.rollback()
    with psycopg.connect(platform_dsn) as c:
        t = nuovo_tenant_gp(c)
        con_contesto(c, t)
        c.execute(
            "INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'S', 'S')", (sede, t)
        )  # positivo
        # il contesto non si sposta su un'altra azienda dentro la stessa transazione
        altra = nuovo_tenant_gp(c)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(
                "INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'S', 'S')",
                (uuid.uuid4(), altra),
            )
        c.rollback()
    # nulla e rimasto: tutto annullato
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT count(*) FROM tenant WHERE id = %s", (t,)).fetchone() == (0,)


def test_il_gp_non_aggiunge_righe_a_un_azienda_esistente_nemmeno_col_contesto(
    schema: str, platform_dsn: str
) -> None:
    az = azienda_nuova(schema)  # creata da un'altra transazione (come ogni azienda gia attiva)
    for sql, args in (
        ("INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'X', 'X')", (uuid.uuid4(), az.id)),
        (
            "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code) "
            "VALUES (%s, %s, 'intruso', 'Intruso', 'direzione')",
            (uuid.uuid4(), az.id),
        ),
        (
            "INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_at, granted_by) "
            "VALUES (%s, %s, %s, now(), %s)",
            (az.id, uuid.uuid4(), az.s1, uuid.uuid4()),
        ),
        (
            "INSERT INTO credential (tenant_id, account_id, password_hash, algorithm_params, must_change, "
            "temp_expires_at, changed_at) VALUES (%s, %s, %s, 'argon2id', true, "
            "now() + interval '1 day', now())",
            (az.id, uuid.uuid4(), HASH_FINTO),
        ),
        (
            "INSERT INTO account_status_event (tenant_id, account_id, from_status, to_status, reason_code, "
            "actor_account_id, recorded_at, correlation_id) "
            "VALUES (%s, %s, NULL, 'in_attesa', 'attivazione_piattaforma', %s, now(), 'cid-12345678')",
            (az.id, uuid.uuid4(), uuid.uuid4()),
        ),
    ):
        with psycopg.connect(platform_dsn) as c:
            con_contesto(c, az.id)
            with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo nella transazione"):
                c.execute(sql, args)
    with psycopg.connect(platform_dsn) as c:  # nemmeno l'evento di sicurezza
        con_contesto(c, az.id)
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo nella transazione"):
            c.execute(
                "INSERT INTO security_audit_event (tenant_id, actor_kind, attore_verificato, action_code, outcome, "  # noqa: E501
                "correlation_id) VALUES (%s, 'piattaforma', true, 'platform.x_y', 'consentito', 'cid-12345678')",  # noqa: E501
                (az.id,),
            )


def test_nessun_execute_su_auth_cred_crea_e_nessuna_lettura_delle_credenziali(
    schema: str, platform_dsn: str
) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        con_contesto(c, az.id)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # il contesto non basta: niente EXECUTE
            c.execute(
                "SELECT auth_cred_crea(gen_random_uuid(), %s, 'argon2id', now() + interval '1 day', now())",
                (HASH_FINTO,),
            )
        c.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT password_hash FROM credential")


def test_credenziale_iniziale_solo_in_un_azienda_nuova_argon2id_e_da_cambiare(
    schema: str, platform_dsn: str
) -> None:
    sql = (
        "INSERT INTO credential (tenant_id, account_id, password_hash, algorithm_params, must_change, "
        "temp_expires_at, changed_at) VALUES (%s, %s, %s, 'argon2id', %s, now() + interval '1 day', now())"
    )
    account = uuid.uuid4()
    with psycopg.connect(platform_dsn) as c:
        t = nuovo_tenant_gp(c)
        con_contesto(c, t)
        c.execute(
            "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code) "
            "VALUES (%s, %s, 'dir.prova', 'Direzione', 'direzione')",
            (account, t),
        )
        with pytest.raises(psycopg.errors.InvalidParameterValue):  # solo Argon2id
            c.execute(sql, (t, account, "md5abc", True))
        c.rollback()
        t = nuovo_tenant_gp(c)
        con_contesto(c, t)
        c.execute(
            "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code) "
            "VALUES (%s, %s, 'dir.prova', 'Direzione', 'direzione')",
            (account, t),
        )
        with pytest.raises(psycopg.errors.InvalidParameterValue):  # e da cambiare al primo accesso
            c.execute(sql, (t, account, HASH_FINTO, False))
        c.rollback()
        t = nuovo_tenant_gp(c)
        con_contesto(c, t)
        c.execute(
            "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code) "
            "VALUES (%s, %s, 'dir.prova', 'Direzione', 'direzione')",
            (account, t),
        )
        c.execute(sql, (t, account, HASH_FINTO, True))  # positivo
        c.rollback()


def test_il_controllo_azienda_nuova_richiede_anche_creato_il_e_si_chiude_per_difetto(
    schema: str, platform_dsn: str
) -> None:
    # la condizione esiste nella funzione (wraparound di xid: xmin da solo non basta)
    with psycopg.connect(schema) as c:
        sorgente, config = c.execute(
            "SELECT prosrc, proconfig FROM pg_proc WHERE proname = 'piattaforma_solo_azienda_nuova'"
        ).fetchone()  # type: ignore[misc]
        assert "t.creato_il = now()" in sorgente and "pg_current_xact_id" in sorgente
        assert config == ["search_path=pg_catalog, pg_temp"]
        assert c.execute(
            "SELECT proconfig FROM pg_proc WHERE proname = 'security_audit_event_piattaforma'"
        ).fetchone() == (["search_path=pg_catalog, pg_temp"],)
        # il GP non scrive creato_il: non puo costruire una riga che soddisfi la condizione
        assert c.execute(
            "SELECT has_column_privilege(%s, 'tenant', 'creato_il', 'INSERT')", (GP,)
        ).fetchone() == (False,)
    # funziona: una riga con xmin della transazione corrente ma creato_il diverso dall'istante non vale
    sede = uuid.uuid4()
    dsn_admin = make_conninfo(
        os.environ["HCM_PG_ADMIN_DSN"], dbname=conninfo_to_dict(schema)["dbname"]
    )  # superutente sul database di prova: per SET ROLE senza essere membro di hcm_platform
    with psycopg.connect(dsn_admin) as c:
        t = uuid.uuid4()
        c.execute(
            "INSERT INTO tenant (id, code, name, creato_il) VALUES (%s, %s, 'x', now() - interval '1 day')",
            (t, t.hex),
        )
        c.execute("SET LOCAL ROLE hcm_platform")
        con_contesto(c, t)
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo nella transazione"):
            c.execute("INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'S', 'S')", (sede, t))
        c.rollback()
        t = uuid.uuid4()
        c.execute("INSERT INTO tenant (id, code, name) VALUES (%s, %s, 'x')", (t, t.hex))
        c.execute("SET LOCAL ROLE hcm_platform")
        con_contesto(c, t)
        c.execute("INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'S', 'S')", (sede, t))
        c.rollback()  # stessa forma con creato_il = now(): passa


def test_in_un_savepoint_il_controllo_azienda_nuova_si_chiude_per_difetto(platform_dsn: str) -> None:
    """Una riga di `tenant` scritta in una sotto-transazione ha un xmin diverso: rifiuto, mai apertura."""
    with psycopg.connect(platform_dsn) as c:
        c.execute("SAVEPOINT s1")
        t = nuovo_tenant_gp(c)
        con_contesto(c, t)
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo nella transazione"):
            c.execute(
                "INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'S', 'S')", (uuid.uuid4(), t)
            )
        c.rollback()


def test_policy_del_registro_aziende_per_il_gp(schema: str, platform_dsn: str) -> None:
    az = azienda_nuova(schema)
    with psycopg.connect(platform_dsn) as c:
        ids = {r[0] for r in c.execute("SELECT id FROM tenant").fetchall()}
        assert az.id in ids and uuid.UUID(SEGNAPOSTO) not in ids  # il segnaposto non si vede
        # W-CFG-009 (0026) concede al GP l'UPDATE della sola colonna `status` (solo con il suo evento:
        # provato in test_migrazione_0026.py); ogni altra colonna, DELETE e TRUNCATE restano vietati.
        for sql in (
            "UPDATE tenant SET name = 'x'",
            "UPDATE tenant SET code = 'x'",
            "UPDATE tenant SET access_revision = 99",
            "UPDATE tenant SET status_changed_at = now()",
            "DELETE FROM tenant",
            "TRUNCATE tenant",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
            c.rollback()
        # non si puo inserire il segnaposto, ne un codice fuori formato (CHECK sul formato del codice)
        with pytest.raises(psycopg.errors.Error):
            c.execute("INSERT INTO tenant (id, code, name) VALUES (%s, 'x-segnaposto', 'x')", (SEGNAPOSTO,))
        c.rollback()
        for codice in ("_iniziale", "con spazio", "", "a" * 64, "Ma/iuscolo"):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute("INSERT INTO tenant (id, code, name) VALUES (%s, %s, 'x')", (uuid.uuid4(), codice))
            c.rollback()
        nuovo_tenant_gp(c, "valido.1")  # positivo
        c.rollback()


def test_la_policy_del_gp_e_riservata_al_gp(schema: str, app_dsn: str) -> None:
    with psycopg.connect(schema) as c:
        righe = c.execute(
            "SELECT polname, polcmd, polroles::regrole[]::text FROM pg_policy "
            "WHERE polrelid = 'tenant'::regclass AND polname LIKE 'tenant\\_piattaforma%' ORDER BY polname"
        ).fetchall()
        assert righe == [
            ("tenant_piattaforma_aggiornamento", "w", "{hcm_platform}"),
            ("tenant_piattaforma_inserimento", "a", "{hcm_platform}"),
            ("tenant_piattaforma_lettura", "r", "{hcm_platform}"),
        ]  # separate per comando: nessuna policy FOR ALL
    with psycopg.connect(app_dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("INSERT INTO tenant (id, code, name) VALUES (gen_random_uuid(), 'rt-1', 'x')")


# --- Eventi di sicurezza della piattaforma ------------------------------------------------------------


EVENTO = (
    "INSERT INTO security_audit_event (tenant_id, actor_kind, actor_ref, attore_verificato, action_code, "
    "outcome, correlation_id) VALUES (%s, %s, %s, true, %s, 'consentito', 'cid-12345678')"
)


EVENTO_GP = (
    "INSERT INTO security_audit_event (tenant_id, actor_kind, attore_verificato, action_code, "
    "outcome, correlation_id) VALUES (%s, %s, true, %s, 'consentito', 'cid-12345678')"
)


def test_solo_il_gp_scrive_eventi_piattaforma_e_solo_quelli(
    schema: str, platform_dsn: str, app_dsn: str
) -> None:
    az = azienda_nuova(schema)
    # il runtime e il proprietario non falsificano un evento della piattaforma
    for dsn in (app_dsn, schema):
        with psycopg.connect(dsn) as c:
            con_contesto(c, az.id)
            with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo hcm_platform"):
                c.execute(EVENTO, (az.id, "piattaforma", None, "platform.finto"))
    # positivo per il runtime: un evento ordinario passa
    with psycopg.connect(app_dsn) as c:
        con_contesto(c, az.id)
        c.execute(EVENTO, (az.id, "sistema", None, "sistema.prova"))
    # il GP, nella transazione che crea l'azienda: solo `piattaforma`, senza attore, con codice `platform.*`
    with psycopg.connect(platform_dsn) as c:
        t = nuovo_tenant_gp(c)
        con_contesto(c, t)
        with pytest.raises(psycopg.errors.InsufficientPrivilege, match="solo hcm_platform"):
            c.execute(EVENTO_GP, (t, "sistema", "platform.x_y"))
        c.rollback()
        t = nuovo_tenant_gp(c)
        con_contesto(c, t)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # niente privilegio sulla colonna actor_ref
            c.execute(EVENTO, (t, "piattaforma", uuid.uuid4(), "platform.x_y"))
        c.rollback()
        t = nuovo_tenant_gp(c)
        con_contesto(c, t)
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(EVENTO_GP, (t, "piattaforma", "account.create"))  # codice fuori da `platform.*`
        c.rollback()
        t = nuovo_tenant_gp(c)
        con_contesto(c, t)
        c.execute(EVENTO_GP, (t, "piattaforma", "platform.tenant_provisioned"))  # positivo
        c.rollback()


def test_gli_eventi_piattaforma_non_si_modificano_ne_si_cancellano(schema: str, platform_dsn: str) -> None:
    with psycopg.connect(platform_dsn) as c:
        c.execute(
            "INSERT INTO platform_audit_event (action_code, outcome, correlation_id) "
            "VALUES ('platform.prova', 'consentito', 'cid-12345678')"
        )
        c.commit()
        for sql in ("UPDATE platform_audit_event SET outcome = 'negato'", "DELETE FROM platform_audit_event"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
            c.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # nemmeno leggerli
            c.execute("SELECT count(*) FROM platform_audit_event")
        c.rollback()
    with psycopg.connect(schema) as c:  # il proprietario non e piu libero del GP: trigger per chiunque
        for sql in (
            "UPDATE platform_audit_event SET outcome = 'negato'",
            "DELETE FROM platform_audit_event",
            "TRUNCATE platform_audit_event",
        ):
            with pytest.raises(psycopg.errors.Error, match="registro di piattaforma"):
                c.execute(sql)
            c.rollback()
        assert c.execute("SELECT count(*) FROM platform_audit_event").fetchone() is not None


def test_nessun_valore_inatteso_nelle_tabelle_di_piattaforma(schema: str, platform_dsn: str) -> None:
    """Il GP non cambia credenziale e identita (nemmeno la propria) da una richiesta."""
    with psycopg.connect(platform_dsn) as c:
        for sql in (
            "UPDATE platform_credential SET password_hash = 'x'",
            "UPDATE platform_identity SET status = 'attivo'",
            "DELETE FROM platform_identity",
            "DELETE FROM platform_session",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
            c.rollback()


# --- Funzione di rigenerazione ---------------------------------------------------------------------------


RIGENERA = "SELECT piattaforma_rigenera_credenziale(%s, %s, 'argon2id', 'cid-12345678')"
HASH_FINTO = "$argon2id$v=19$m=65536,t=3,p=4$c2FsdHNhbHRzYWx0$aGFzaGhhc2hoYXNoaGFzaGhhc2hoYXNoaGFzaGhhc2g"


def test_la_funzione_di_rigenerazione_e_riservata_e_non_agisce_su_aziende_senza_prima_direzione(
    schema: str, platform_dsn: str
) -> None:
    az = azienda_nuova(
        schema
    )  # senza evento `attivazione_piattaforma` e con created_by assente: non rigenerabile
    with psycopg.connect(platform_dsn) as c:
        assert c.execute(RIGENERA, (az.id, HASH_FINTO)).fetchone() == (None,)
        assert c.execute(RIGENERA, (uuid.uuid4(), HASH_FINTO)).fetchone() == (None,)
        with pytest.raises(psycopg.errors.Error, match="forma dell'hash"):
            c.execute(RIGENERA, (az.id, "non-un-hash"))
        c.rollback()
    with (
        psycopg.connect(schema) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):  # non e hcm_platform
        c.execute(RIGENERA, (az.id, HASH_FINTO))
    with psycopg.connect(platform_dsn) as c:  # la funzione lascia il contesto vuoto
        c.execute(RIGENERA, (az.id, HASH_FINTO))
        assert c.execute("SELECT current_setting('hcm.tenant_id', true)").fetchone() in (("",), (None,))
    with psycopg.connect(schema) as c:
        riga = c.execute(
            "SELECT prosecdef, proconfig, proowner::regrole::text, has_function_privilege('public', oid, 'EXECUTE') "  # noqa: E501
            "FROM pg_proc WHERE proname = 'piattaforma_rigenera_credenziale'"
        ).fetchone()
        assert riga is not None and riga[0] is True and riga[1] == ["search_path=pg_catalog, pg_temp"]
        assert riga[3] is False and riga[2].startswith("hcm_mig_")
