"""Migrazione 0009 e separazione delle credenziali, col ruolo applicativo reale (W-SEC-003; DAT-003/019).

Tabelle `totp_credential`, `auth_challenge`, `auth_throttle`: RLS positiva e negativa, FK composte, vincoli e
trigger. Credenziali e TOTP: nessun privilegio diretto al runtime (scelta R-B), solo funzioni SECURITY DEFINER
minime con `search_path` fisso, che lavorano nel contesto dell'azienda e senza contesto rifiutano (fail
closed). Analisi di rollback: il downgrade restituisce al runtime i privilegi di 0007 e perde solo TOTP, sfide
e contatori. Dati sintetici.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
SEGRETO = b"s" * 48  # nonce + cifrato + tag: 48 byte, come quelli veri
DIGEST = hashlib.sha256(b"token sintetico").digest()
FUNZIONI = (
    "auth_cred_leggi(uuid)",
    "auth_cred_stato(uuid)",
    "auth_cred_crea(uuid, text, text, timestamptz, timestamptz)",
    "auth_cred_imposta(uuid, text, text, boolean, timestamptz, timestamptz)",
    "auth_totp_leggi(uuid)",
    "auth_totp_prepara(uuid, bytea, text, timestamptz)",
    "auth_totp_attiva(uuid, bigint, timestamptz)",
    "auth_totp_consuma(uuid, bigint)",
    "auth_totp_ricifra(uuid, bytea, text)",
    "auth_totp_elimina(uuid)",
)
TUTTI = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(dsn) as c:
        if tenant is not None:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield c


Due = tuple[Azienda, Azienda, uuid.UUID, uuid.UUID]


@pytest.fixture
def due(schema: str) -> Due:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    return a, b, inserisci(schema, a, "operatore", [a.s1]), inserisci(schema, b, "operatore", [b.s1])


INS_SFIDA = (
    "INSERT INTO auth_challenge (tenant_id, account_id, kind, token_digest, auth_revision, "
    "created_at, expires_at) "
    "VALUES (%s, %s, %s, %s, 1, %s, %s)"
)
INS_THR = (
    "INSERT INTO auth_throttle (tenant_id, kind, key_digest, failures, window_start, updated_at) "
    "VALUES (%s, %s, %s, 1, %s, %s)"
)


def nuova_sfida(
    c: psycopg.Connection[Any], az: Azienda, account: uuid.UUID, digest: bytes | None = None
) -> None:
    c.execute(
        INS_SFIDA, (az.id, account, "totp", digest or secrets.token_bytes(32), T0, T0 + timedelta(minutes=10))
    )


# --- Upgrade, downgrade e rollback -------------------------------------------------------------------


def test_upgrade_downgrade_e_risalita_con_dati(owner_dsn: str, app_dsn: str) -> None:
    migrate.run(owner_dsn, "downgrade", "base")
    migrate.run(owner_dsn, "upgrade", "0008")
    with psycopg.connect(owner_dsn) as c:
        assert c.execute(
            "SELECT to_regclass('totp_credential') IS NULL, to_regclass('auth_challenge') IS NULL, "
            "to_regclass('auth_throttle') IS NULL"
        ).fetchone() == (True, True, True)
        assert c.execute("SELECT has_table_privilege('hcm_runtime', 'credential', 'SELECT')").fetchone() == (
            True,
        )
    migrate.run(owner_dsn, "upgrade", "head")
    az = azienda_nuova(owner_dsn)
    utente = inserisci(owner_dsn, az, "operatore", [az.s1])
    with come(app_dsn, az.id) as c:
        c.execute("SELECT auth_totp_prepara(%s, %s, 'abcdef01', %s)", (utente, SEGRETO, T0))
        nuova_sfida(c, az, utente)
        c.execute(INS_THR, (az.id, "account", DIGEST, T0, T0))
    migrate.run(owner_dsn, "downgrade", "0008")
    with psycopg.connect(owner_dsn) as c:
        assert c.execute(
            "SELECT to_regclass('totp_credential') IS NULL, to_regclass('auth_challenge') IS NULL, "
            "to_regclass('auth_throttle') IS NULL"
        ).fetchone() == (True, True, True)
        assert c.execute("SELECT count(*) FROM pg_proc WHERE proname LIKE 'auth\\_%'").fetchone() == (0,), (
            "funzioni e trigger eliminati"
        )
        for p in ("SELECT", "INSERT", "UPDATE"):  # i privilegi di 0007 tornano al runtime
            assert c.execute(
                "SELECT has_table_privilege('hcm_runtime', 'credential', %s)", (p,)
            ).fetchone() == (True,)
        assert c.execute("SELECT has_table_privilege('hcm_runtime', 'credential', 'DELETE')").fetchone() == (
            False,
        )
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        assert c.execute("SELECT count(*) FROM account").fetchone() == (1,), "gli account di 0007 restano"
        assert c.execute("SELECT count(*) FROM credential").fetchone() == (1,), "la credenziale resta"
    migrate.run(owner_dsn, "upgrade", "head")
    with psycopg.connect(owner_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        assert c.execute("SELECT count(*) FROM totp_credential").fetchone() == (0,), (
            "il rollback perde il TOTP"
        )
        assert c.execute("SELECT count(*) FROM credential").fetchone() == (1,)
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)


# --- Privilegi ------------------------------------------------------------------------------------------


def test_runtime_e_manutenzione_non_hanno_privilegi_diretti_sulle_credenziali(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for tabella in ("credential", "totp_credential"):
            for ruolo in ("hcm_runtime", "hcm_maintenance"):
                for p in TUTTI:
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, p)
                    ).fetchone() == (False,), (tabella, ruolo, p)
        for tabella in ("auth_challenge", "auth_throttle"):
            for p in ("SELECT", "INSERT", "UPDATE"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, p)
                ).fetchone() == (True,)
            for p in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, p)
                ).fetchone() == (False,), (tabella, p)
            for p in TUTTI:
                assert c.execute(
                    "SELECT has_table_privilege('hcm_maintenance', %s, %s)", (tabella, p)
                ).fetchone() == (False,)


def test_sql_diretto_sulle_credenziali_negato_col_ruolo_runtime_reale(
    schema: str, app_dsn: str, due: Due
) -> None:
    a, _, ua, _ = due
    for sql in (
        "SELECT password_hash FROM credential",
        "SELECT count(*) FROM credential",
        "UPDATE credential SET must_change = false, temp_expires_at = NULL",
        "DELETE FROM credential",
        "SELECT encrypted_secret FROM totp_credential",
        "INSERT INTO totp_credential (tenant_id, account_id, encrypted_secret, key_version) "  # noqa: S608
        f"VALUES ('{a.id}', '{ua}', '\\x00', 'abcdef01')",
        "DELETE FROM totp_credential",
        "DELETE FROM auth_challenge",
        "DELETE FROM auth_throttle",
        "TRUNCATE auth_throttle",
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
    with come(schema, a.id) as c:  # positivo: il proprietario (non superutente, FORCE RLS) le vede
        assert c.execute("SELECT count(*) FROM credential").fetchone() == (1,)


def test_funzioni_eseguibili_solo_dal_runtime(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for firma in (*FUNZIONI, "auth_contesto()"):
            esegue = c.execute(
                "SELECT has_function_privilege('hcm_runtime', %s, 'EXECUTE')", (firma,)
            ).fetchone()
            assert esegue == (firma != "auth_contesto()",), firma
            assert c.execute(
                "SELECT has_function_privilege('hcm_maintenance', %s, 'EXECUTE')", (firma,)
            ).fetchone() == (False,), firma
            pubblica = c.execute(
                "SELECT count(*) FROM pg_proc p, aclexplode(p.proacl) a "
                "WHERE p.oid = %s::regprocedure AND a.grantee = 0",
                (firma,),
            ).fetchone()
            assert pubblica == (0,), f"{firma}: EXECUTE a PUBLIC"


def test_funzioni_definer_con_search_path_fisso_e_proprietario_senza_poteri(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for firma in FUNZIONI:
            riga = c.execute(
                "SELECT p.prosecdef, p.proconfig, r.rolsuper, r.rolbypassrls FROM pg_proc p "
                "JOIN pg_roles r ON r.oid = p.proowner WHERE p.oid = %s::regprocedure",
                (firma,),
            ).fetchone()
            assert riga is not None
            definer, config, super_, bypass = riga
            assert definer is True, firma
            assert config == ["search_path=pg_catalog, pg_temp"], firma
            assert (super_, bypass) == (False, False), "il proprietario non aggira la RLS"
        # nessuna funzione accetta o restituisce un parametro d'azienda o piu account
        for nome, argomenti in c.execute(
            "SELECT proname, pg_get_function_arguments(oid) FROM pg_proc WHERE proname LIKE 'auth\\_%%'"
        ).fetchall():
            assert "tenant" not in argomenti.lower(), nome


# --- Senza contesto si chiude -----------------------------------------------------------------------------


def test_funzioni_senza_contesto_rifiutano(schema: str, app_dsn: str, due: Due) -> None:
    _, _, ua, _ = due
    chiamate = (
        "SELECT * FROM auth_cred_leggi(%s)",
        "SELECT * FROM auth_cred_stato(%s)",
        "SELECT auth_cred_crea(%s, '$argon2id$h', 'a', now(), now())",
        "SELECT auth_cred_imposta(%s, '$argon2id$h', 'a', false, NULL, now())",
        "SELECT * FROM auth_totp_leggi(%s)",
        "SELECT auth_totp_prepara(%s, '\\x00', 'abcdef01', now())",
        "SELECT auth_totp_attiva(%s, 1, now())",
        "SELECT auth_totp_consuma(%s, 1)",
        "SELECT auth_totp_ricifra(%s, '\\x00', 'abcdef01')",
        "SELECT auth_totp_elimina(%s)",
    )
    for sql in chiamate:
        for contesto in (None, ""):
            with psycopg.connect(app_dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
                if contesto is not None:
                    c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (contesto,))
                c.execute(sql, (ua,))


# --- Funzioni: effetti, azienda del contesto, isolamento ------------------------------------------------


def test_credenziale_solo_dell_azienda_del_contesto(schema: str, app_dsn: str, due: Due) -> None:
    a, b, ua, ub = due
    with come(app_dsn, a.id) as c:
        propria = c.execute("SELECT * FROM auth_cred_leggi(%s)", (ua,)).fetchall()
        assert len(propria) == 1 and propria[0][0].startswith("$argon2id$"), "positivo"
        assert c.execute("SELECT * FROM auth_cred_leggi(%s)", (ub,)).fetchall() == [], (
            "account di un'altra azienda"
        )
        assert c.execute("SELECT * FROM auth_cred_stato(%s)", (ub,)).fetchall() == []
        assert c.execute("SELECT * FROM auth_cred_stato(%s)", (ua,)).fetchall() == [(False, None)]
        with pytest.raises(psycopg.errors.NoDataFound), c.transaction():  # credenziale altrui: non si cambia
            c.execute("SELECT auth_cred_imposta(%s, '$argon2id$h', 'a', false, NULL, now())", (ub,))
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():  # ne se ne crea una
            c.execute("SELECT auth_cred_crea(%s, '$argon2id$h', 'a', now(), now())", (ub,))
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute("SELECT auth_totp_prepara(%s, %s, 'abcdef01', now())", (ub, SEGRETO))
        for sql in (
            "SELECT auth_totp_attiva(%s, 1, now())",
            "SELECT auth_totp_consuma(%s, 1)",
            "SELECT auth_totp_elimina(%s)",
        ):
            assert c.execute(sql, (ub,)).fetchone() == (False,), sql
    with come(schema, b.id) as m:
        riga = m.execute("SELECT must_change FROM credential WHERE account_id = %s", (ub,)).fetchone()
        assert riga == (False,), "la credenziale dell'altra azienda e intatta"


def test_funzioni_credenziale_crea_e_imposta(schema: str, app_dsn: str, due: Due) -> None:
    a, _, _, _ = due
    with come(schema, a.id) as m:
        nuovo = uuid.uuid4()
        m.execute(
            "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code) "
            "VALUES (%s, %s, 'senza.credenziale', 'x', 'operatore')",
            (nuovo, a.id),
        )
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT * FROM auth_cred_leggi(%s)", (nuovo,)).fetchall() == []
        c.execute(
            "SELECT auth_cred_crea(%s, '$argon2id$hash-1', 'argon2id;v=19', %s, %s)",
            (nuovo, T0 + timedelta(hours=72), T0),
        )
        assert c.execute("SELECT * FROM auth_cred_stato(%s)", (nuovo,)).fetchone() == (
            True,
            T0 + timedelta(hours=72),
        )
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():  # una sola per account
            c.execute("SELECT auth_cred_crea(%s, '$argon2id$hash-2', 'a', %s, %s)", (nuovo, T0, T0))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # temporanea senza scadenza
            c.execute("SELECT auth_cred_imposta(%s, '$argon2id$hash-3', 'a', true, NULL, %s)", (nuovo, T0))
        c.execute(
            "SELECT auth_cred_imposta(%s, '$argon2id$hash-4', 'argon2id;v=19', false, NULL, %s)", (nuovo, T0)
        )
        assert c.execute("SELECT * FROM auth_cred_leggi(%s)", (nuovo,)).fetchone() == (
            "$argon2id$hash-4",
            False,
            None,
        )


def test_ricifra_solo_se_attivo_e_con_versione_diversa(schema: str, app_dsn: str, due: Due) -> None:
    a, _, ua, _ = due
    with come(app_dsn, a.id) as c:
        c.execute("SELECT auth_totp_prepara(%s, %s, 'abcdef01', %s)", (ua, SEGRETO, T0))
        assert c.execute("SELECT auth_totp_ricifra(%s, %s, 'abcdef02')", (ua, SEGRETO)).fetchone() == (
            False,
        ), "non ancora attivo: nessuna ricifratura"
        c.execute("SELECT auth_totp_elimina(%s)", (ua,))


@pytest.mark.parametrize("hash_cattivo", ["", "h", "argon2id$x", "$argon2i$x", "$2b$12$abc", " $argon2id$x"])
def test_le_funzioni_accettano_solo_hash_argon2id(
    schema: str, app_dsn: str, due: Due, hash_cattivo: str
) -> None:
    a, _, ua, _ = due
    with come(app_dsn, a.id) as c:
        for sql in (
            "SELECT auth_cred_imposta(%s, %s, 'a', false, NULL, now())",
            "SELECT auth_cred_crea(%s, %s, 'a', now(), now())",
        ):
            with pytest.raises(psycopg.errors.InvalidParameterValue), c.transaction():
                c.execute(sql, (ua, hash_cattivo))


def test_funzioni_totp_ciclo_di_vita_e_anti_replay(schema: str, app_dsn: str, due: Due) -> None:
    a, b, ua, ub = due
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT * FROM auth_totp_leggi(%s)", (ua,)).fetchall() == []
        assert c.execute(
            "SELECT auth_totp_prepara(%s, %s, 'abcdef01', %s)", (ua, SEGRETO, T0)
        ).fetchone() == (True,)
        assert c.execute(
            "SELECT auth_totp_prepara(%s, %s, 'abcdef02', %s)", (ua, SEGRETO, T0)
        ).fetchone() == (True,), "finche non e attivo si puo rifare"
        riga = c.execute("SELECT * FROM auth_totp_leggi(%s)", (ua,)).fetchone()
        assert riga is not None and bytes(riga[0]) == SEGRETO and riga[1:] == ("abcdef02", None, None)
        assert c.execute("SELECT auth_totp_consuma(%s, 5)", (ua,)).fetchone() == (False,), "non ancora attivo"
        assert c.execute("SELECT auth_totp_attiva(%s, 10, %s)", (ua, T0)).fetchone() == (True,)
        assert c.execute("SELECT auth_totp_attiva(%s, 11, %s)", (ua, T0)).fetchone() == (False,), (
            "una volta sola"
        )
        assert c.execute(
            "SELECT auth_totp_prepara(%s, %s, 'abcdef03', %s)", (ua, SEGRETO, T0)
        ).fetchone() == (False,), "attivo: il segreto non si sostituisce"
        for contatore, atteso in ((10, False), (9, False), (11, True), (11, False), (12, True)):
            assert c.execute("SELECT auth_totp_consuma(%s, %s)", (ua, contatore)).fetchone() == (atteso,), (
                contatore
            )
        assert c.execute("SELECT auth_totp_ricifra(%s, %s, 'abcdef09')", (ua, SEGRETO)).fetchone() == (True,)
        assert c.execute("SELECT auth_totp_ricifra(%s, %s, 'abcdef09')", (ua, SEGRETO)).fetchone() == (
            False,
        ), "stessa versione: nessuna scrittura inutile"
        assert c.execute("SELECT * FROM auth_totp_leggi(%s)", (ua,)).fetchone() == (
            SEGRETO,
            "abcdef09",
            T0,
            12,
        )
        assert c.execute("SELECT auth_totp_elimina(%s)", (ua,)).fetchone() == (True,)
        assert c.execute("SELECT auth_totp_elimina(%s)", (ua,)).fetchone() == (False,)
        assert c.execute("SELECT * FROM auth_totp_leggi(%s)", (ua,)).fetchall() == []
    with come(app_dsn, b.id) as c:  # nulla del TOTP di A e visibile a B
        assert c.execute("SELECT * FROM auth_totp_leggi(%s)", (ua,)).fetchall() == []
        c.execute("SELECT auth_totp_prepara(%s, %s, 'abcdef01', %s)", (ub, SEGRETO, T0))
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT * FROM auth_totp_leggi(%s)", (ub,)).fetchall() == []


def test_anti_replay_atomico_fra_due_connessioni(schema: str, app_dsn: str, due: Due) -> None:
    """Due richieste con lo stesso codice nello stesso istante: una sola ottiene il contatore."""
    a, _, ua, _ = due
    with come(app_dsn, a.id) as c:
        c.execute("SELECT auth_totp_prepara(%s, %s, 'abcdef01', %s)", (ua, SEGRETO, T0))
        c.execute("SELECT auth_totp_attiva(%s, 1, %s)", (ua, T0))
    with come(app_dsn, a.id) as uno, come(app_dsn, a.id) as due_:
        primo = uno.execute("SELECT auth_totp_consuma(%s, 7)", (ua,)).fetchone()
        assert primo == (True,)
        uno.commit()
        secondo = due_.execute("SELECT auth_totp_consuma(%s, 7)", (ua,)).fetchone()
        assert secondo == (False,)


# --- Tabelle: RLS, FK composte, vincoli, trigger ------------------------------------------------------


def test_rls_sfide_e_contatori_isolati_per_azienda(schema: str, app_dsn: str, due: Due) -> None:
    a, b, ua, ub = due
    for az, utente in ((a, ua), (b, ub)):
        with come(app_dsn, az.id) as c:
            nuova_sfida(c, az, utente)
            c.execute(INS_THR, (az.id, "account", hashlib.sha256(b"k").digest(), T0, T0))
    for propria in (a, b):
        with come(app_dsn, propria.id) as c:
            for tabella in ("auth_challenge", "auth_throttle"):
                assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (1,), "positivo"  # noqa: S608
    with come(app_dsn, None) as c:
        for tabella in ("auth_challenge", "auth_throttle"):
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,), "senza contesto"  # noqa: S608
    with come(app_dsn, uuid.uuid4()) as c:
        assert c.execute("SELECT count(*) FROM auth_challenge").fetchone() == (0,)
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            nuova_sfida(c, b, ub)  # scrittura nell'altra azienda
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute(INS_THR, (b.id, "origin", DIGEST, T0, T0))
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            nuova_sfida(c, a, ub)  # account di un'altra azienda: FK composta
        assert (
            c.execute("UPDATE auth_challenge SET attempts = 1 WHERE tenant_id = %s", (b.id,)).rowcount == 0
        ), "nessun effetto sulle righe altrui"
        assert c.execute("UPDATE auth_throttle SET failures = 9").rowcount == 1, "solo le proprie"
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT attempts FROM auth_challenge").fetchone() == (0,)
        assert c.execute("SELECT failures FROM auth_throttle").fetchone() == (1,)


def test_vincoli_di_sfide_contatori_e_totp(schema: str, app_dsn: str, due: Due) -> None:
    a, _, ua, _ = due
    scadenza = T0 + timedelta(minutes=10)
    with come(app_dsn, a.id) as c:
        nuova_sfida(c, a, ua, DIGEST)  # positivo
        casi = [
            (INS_SFIDA, (a.id, ua, "altro", secrets.token_bytes(32), T0, scadenza)),
            (INS_SFIDA, (a.id, ua, "totp", b"corto", T0, scadenza)),
            (INS_SFIDA, (a.id, ua, "totp", secrets.token_bytes(32), T0, T0)),  # scade quando nasce
            (INS_SFIDA, (a.id, ua, "totp", secrets.token_bytes(32), scadenza, T0)),
            (INS_THR, (a.id, "altro", DIGEST, T0, T0)),
            (INS_THR, (a.id, "account", b"corto", T0, T0)),
        ]
        for sql, args in casi:
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(sql, args)
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():  # digest unico per azienda
            nuova_sfida(c, a, ua, DIGEST)
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE auth_challenge SET attempts = 6")
        c.execute(INS_THR, (a.id, "origin", DIGEST, T0, T0))
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():  # chiave primaria composta
            c.execute(INS_THR, (a.id, "origin", DIGEST, T0, T0))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE auth_throttle SET failures = -1")
        # totp: contatore senza attivazione, chiave di versione malformata, segreto di dimensione assurda
        for valori in (
            "'\\x" + "00" * 40 + "', 'abcdef01', NULL, 3",
            "'\\x" + "00" * 40 + "', 'ZZ', NULL, NULL",
            "'\\x00', 'abcdef01', NULL, NULL",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(  # il runtime non scrive la tabella: nemmeno con un valore valido
                    "INSERT INTO totp_credential (tenant_id, account_id, encrypted_secret, key_version, "  # noqa: S608
                    f"enabled_at, last_accepted_counter) VALUES ('{a.id}', '{ua}', {valori})"
                )
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "SELECT auth_totp_prepara(%s, '\\x00', 'abcdef01', now())", (ua,)
            )  # segreto troppo corto
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("SELECT auth_totp_prepara(%s, %s, 'NON-HEX', now())", (ua, SEGRETO))
    with come(schema, a.id) as m, pytest.raises(psycopg.errors.CheckViolation):
        m.execute(  # contatore accettato senza attivazione
            "INSERT INTO totp_credential (tenant_id, account_id, encrypted_secret, key_version, "
            "last_accepted_counter) VALUES (%s, %s, %s, 'abcdef01', 3)",
            (a.id, ua, SEGRETO),
        )


def test_trigger_sfida_ammette_solo_tentativi_e_consumo(schema: str, app_dsn: str, due: Due) -> None:
    a, _, ua, _ = due
    with come(app_dsn, a.id) as c:
        nuova_sfida(c, a, ua, DIGEST)
        for sql in (
            "UPDATE auth_challenge SET token_digest = decode(repeat('ab', 32), 'hex')",
            "UPDATE auth_challenge SET expires_at = expires_at + interval '1 day'",
            "UPDATE auth_challenge SET auth_revision = 9",
            "UPDATE auth_challenge SET kind = 'password_change'",
            "UPDATE auth_challenge SET created_at = created_at - interval '1 day'",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(sql)
        assert c.execute("UPDATE auth_challenge SET attempts = 2").rowcount == 1, "positivo: i tentativi"
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE auth_challenge SET attempts = 1")  # non diminuiscono
        assert c.execute("UPDATE auth_challenge SET consumed_at = %s", (T0,)).rowcount == 1, (
            "positivo: consumo"
        )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE auth_challenge SET consumed_at = NULL")  # un consumo non si annulla
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE auth_challenge SET consumed_at = consumed_at + interval '1 minute'")
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "ALTER TABLE auth_challenge DISABLE TRIGGER auth_challenge_invarianti"
        )  # il runtime non e proprietario


def test_le_tabelle_nuove_hanno_rls_forzata_e_una_sola_policy(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for tabella in ("totp_credential", "auth_challenge", "auth_throttle"):
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s::regclass",
                (tabella,),
            ).fetchone() == (True, True)
            policy = c.execute(
                "SELECT polcmd, pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) "
                "FROM pg_policy WHERE polrelid = %s::regclass",
                (tabella,),
            ).fetchall()
            assert len(policy) == 1 and policy[0][0] == "*"
            assert policy[0][1] == policy[0][2] and "hcm.tenant_id" in policy[0][1]
