"""Migrazione 0013: recupero accesso, email verificata, sfide con email (W-SEC-005; DAT-019, DAT-003; DEC-38).

Ruoli reali: proprietario (migrator), applicativo (non proprietario, RLS) e manutenzione. Dati sintetici.
Il test di downgrade e risalita e l'ultimo del modulo: lascia il database alla testa.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import T0, azienda_nuova, inserisci
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
SEGNAPOSTO = uuid.UUID("00000000-0000-0000-0000-00000000fa11")
CID = "corr-0013-prova"
DIGEST = hashlib.sha256(b"a@esempio.test").digest()

INS_SFIDA = (
    "INSERT INTO auth_challenge (tenant_id, account_id, kind, token_digest, auth_revision, created_at, "
    "expires_at, email_digest, pending_email, delivery_state, delivery_updated_at) "
    "VALUES (%s, %s, %s, %s, 1, %s, %s, %s, %s, %s, %s) RETURNING id"
)
INS_EVENTO = (
    "INSERT INTO security_audit_event (tenant_id, actor_kind, actor_ref, attore_verificato, action_code, "
    "outcome, correlation_id) VALUES (%s, 'account', %s, true, 'account.reset_totp', 'consentito', %s) "
    "RETURNING id"
)
INS_THR = (
    "INSERT INTO auth_throttle (tenant_id, kind, key_digest, failures, window_start, updated_at) "
    "VALUES (%s, %s, %s, 0, %s, %s)"
)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None = None) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(dsn) as c:
        if tenant is not None:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield c


def digest_nuovo() -> bytes:
    return hashlib.sha256(uuid.uuid4().bytes).digest()


def sfida(
    dsn: str,
    tenant: uuid.UUID,
    account: uuid.UUID,
    kind: str,
    *,
    email_digest: bytes | None = None,
    pending: str | None = None,
    consegna: str | None = None,
) -> uuid.UUID:
    ora = T0 if consegna else None
    with come(dsn, tenant) as c:
        riga = c.execute(
            INS_SFIDA,
            (tenant, account, kind, digest_nuovo(), T0, T0 + timedelta(minutes=30), email_digest, pending,
             consegna, ora),
        ).fetchone()  # fmt: skip
    assert riga is not None
    return riga[0]  # type: ignore[no-any-return]


def imposta_email(dsn: str, tenant: uuid.UUID, account: uuid.UUID, email: str) -> bool | None:
    with come(dsn, tenant) as c:
        riga = c.execute("SELECT auth_email_imposta(%s, %s, %s)", (account, email, T0)).fetchone()
    return None if riga is None else bool(riga[0])


def email_di(dsn: str, tenant: uuid.UUID, account: uuid.UUID) -> tuple[Any, ...] | None:
    with come(dsn, tenant) as c:
        return c.execute(
            "SELECT verified_email, email_verified_at FROM account WHERE id = %s", (account,)
        ).fetchone()


# --- account: colonne, CHECK, indice -------------------------------------------------------------------


@pytest.mark.parametrize(
    "email",
    ["Maiuscola@esempio.test", "senza-chiocciola.test", "a@b", "a b@esempio.test", "a@@esempio.test",
     "a@esempio.test ", "@esempio.test", ("x" * 250) + "@e.it"],
)  # fmt: skip
def test_check_della_forma_dell_email_con_il_migrator(schema: str, email: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "operatore", [a.s1])
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "UPDATE account SET verified_email = %s, email_verified_at = %s WHERE id = %s", (email, T0, u)
        )


def test_le_due_colonne_dell_email_sono_entrambe_nulle_o_entrambe_valorizzate(schema: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "operatore", [a.s1])
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE account SET verified_email = 'a@esempio.test' WHERE id = %s", (u,))
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE account SET email_verified_at = %s WHERE id = %s", (T0, u))
    with come(schema, a.id) as c:  # positivo: entrambe
        c.execute(
            "UPDATE account SET verified_email = 'a@esempio.test', email_verified_at = %s WHERE id = %s",
            (T0, u),
        )


def test_email_unica_per_azienda_fra_gli_account_non_disattivati(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    u1, u2, u3 = (inserisci(schema, a, "operatore", [a.s1]) for _ in range(3))
    ub = inserisci(schema, b, "operatore", [b.s1])
    assert imposta_email(app_dsn, a.id, u1, "uno@esempio.test") is True
    with pytest.raises(psycopg.errors.UniqueViolation):
        imposta_email(app_dsn, a.id, u2, "uno@esempio.test")
    assert imposta_email(app_dsn, b.id, ub, "uno@esempio.test") is True, "altra azienda: stessa email ammessa"
    # sospeso: l'email resta occupata
    with come(schema, a.id) as c:
        c.execute("UPDATE account SET status = 'sospeso' WHERE id = %s", (u1,))
    with pytest.raises(psycopg.errors.UniqueViolation):
        imposta_email(app_dsn, a.id, u3, "uno@esempio.test")
    # disattivato (DEC-33): il nuovo account riusa l'email
    with come(schema, a.id) as c:
        c.execute("UPDATE account SET status = 'disattivato' WHERE id = %s", (u1,))
    assert imposta_email(app_dsn, a.id, u3, "uno@esempio.test") is True
    assert email_di(schema, a.id, u1) == ("uno@esempio.test", T0), "lo storico del disattivato resta"


# --- account: scrittura solo via funzione ---------------------------------------------------------------


def test_il_runtime_non_scrive_le_colonne_dell_email_in_sql_diretto(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "operatore", [a.s1])
    for sql in (
        "UPDATE account SET verified_email = 'x@esempio.test', email_verified_at = now() WHERE id = %s",
        "UPDATE account SET email_verified_at = now() WHERE id = %s",
        "UPDATE account SET verified_email = NULL WHERE id = %s",
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql, (u,))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO account (tenant_id, username_normalized, display_name, role_code, verified_email, "
            "email_verified_at) VALUES (%s, 'nuovo.utente', 'Nome', 'operatore', 'y@esempio.test', now())",
            (a.id,),
        )
    with come(app_dsn, a.id) as c:  # positivo: le colonne preesistenti si scrivono ancora, in INSERT e UPDATE
        c.execute("UPDATE account SET display_name = 'Altro', version = version + 1 WHERE id = %s", (u,))
        c.execute(
            "INSERT INTO account (tenant_id, username_normalized, display_name, role_code) "
            "VALUES (%s, 'nuovo.utente', 'Nome', 'operatore')",
            (a.id,),
        )
        assert c.execute("SELECT verified_email FROM account WHERE id = %s", (u,)).fetchone() == (None,)


def test_privilegi_a_colonne_di_account(schema: str) -> None:
    with come(schema) as c:

        def col(colonna: str, priv: str) -> bool:
            riga = c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'account', %s, %s)", (colonna, priv)
            ).fetchone()
            return bool(riga and riga[0])

        for priv in ("INSERT", "UPDATE"):
            assert not c.execute(
                "SELECT has_table_privilege('hcm_runtime', 'account', %s)", (priv,)
            ).fetchone()[0], priv  # type: ignore[index]
            for colonna in ("verified_email", "email_verified_at"):
                assert not col(colonna, priv), (colonna, priv)
            for colonna in ("id", "status", "version", "auth_revision", "display_name", "updated_by"):
                assert col(colonna, priv), (colonna, priv)
        assert col("verified_email", "SELECT") and col("email_verified_at", "SELECT")
        assert not c.execute("SELECT has_table_privilege('hcm_runtime', 'account', 'DELETE')").fetchone()[0]  # type: ignore[index]


def test_la_funzione_dell_email_e_minima_e_isolata(schema: str, app_dsn: str, maint_dsn: str) -> None:
    with come(schema) as c:
        riga = c.execute(
            "SELECT p.prosecdef, pg_get_userbyid(p.proowner) = current_user, p.proconfig, "
            "pg_get_userbyid(p.proowner), (SELECT rolsuper OR rolbypassrls FROM pg_roles r "
            "WHERE r.oid = p.proowner) FROM pg_proc p WHERE p.proname = 'auth_email_imposta'"
        ).fetchone()
        assert riga is not None
        assert riga[0] is True and riga[1] is True and riga[4] is False
        assert riga[2] == ["search_path=pg_catalog, pg_temp"]
        assert c.execute(
            "SELECT array_agg(pg_get_function_arguments(p.oid)) FROM pg_proc p "
            "WHERE p.proname = 'auth_email_imposta'"
        ).fetchone() == (["p_account uuid, p_email text, p_now timestamp with time zone"],), (
            "nessun parametro azienda"
        )
        assert c.execute(
            "SELECT has_function_privilege('hcm_runtime', %(f)s, 'EXECUTE'), "
            "has_function_privilege('hcm_maintenance', %(f)s, 'EXECUTE'), "
            "has_function_privilege('public', %(f)s, 'EXECUTE')",
            {"f": "auth_email_imposta(uuid, text, timestamptz)"},
        ).fetchone() == (True, False, False)
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "operatore", [a.s1])
    with come(maint_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("SELECT auth_email_imposta(%s, 'm@esempio.test', %s)", (u, T0))
    with (
        come(app_dsn) as c,
        pytest.raises(psycopg.errors.InsufficientPrivilege),
    ):  # senza contesto: fail closed
        c.execute("SELECT auth_email_imposta(%s, 'm@esempio.test', %s)", (u, T0))
    assert email_di(schema, a.id, u) == (None, None)


def test_la_funzione_dell_email_rispetta_azienda_stato_e_forma(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua = inserisci(schema, a, "operatore", [a.s1])
    ud = inserisci(schema, a, "operatore", [a.s1], stato="disattivato")
    assert imposta_email(app_dsn, b.id, ua, "altra@esempio.test") is False, "account di un'altra azienda"
    assert email_di(schema, a.id, ua) == (None, None)
    assert imposta_email(app_dsn, a.id, ud, "dis@esempio.test") is False, "disattivato: nessuna scrittura"
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InvalidParameterValue):
        c.execute("SELECT auth_email_imposta(%s, NULL, %s)", (ua, T0))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("SELECT auth_email_imposta(%s, 'Maiuscola@esempio.test', %s)", (ua, T0))
    assert imposta_email(app_dsn, a.id, ua, "ok@esempio.test") is True  # positivo
    assert email_di(schema, a.id, ua) == ("ok@esempio.test", T0)


# --- auth_challenge ------------------------------------------------------------------------------------


def test_sfide_nuove_con_i_vincoli_di_forma(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "operatore", [a.s1])
    sfida(app_dsn, a.id, u, "recovery", email_digest=DIGEST, consegna="in_coda")
    sfida(app_dsn, a.id, u, "email_verification", pending="nuova@esempio.test", consegna="in_coda")
    sfida(app_dsn, a.id, u, "totp")
    sfida(app_dsn, a.id, u, "password_change")
    difettosi: list[dict[str, Any]] = [
        {"kind": "recovery", "consegna": "in_coda"},  # senza digest
        {"kind": "recovery", "email_digest": b"corto", "consegna": "in_coda"},
        {"kind": "recovery", "email_digest": DIGEST},  # senza stato di consegna
        {"kind": "email_verification", "consegna": "in_coda"},  # senza indirizzo
        {"kind": "email_verification", "pending": "Maiuscola@esempio.test", "consegna": "in_coda"},
        {"kind": "email_verification", "pending": "x", "consegna": "in_coda"},
        {
            "kind": "email_verification",
            "pending": "a@esempio.test",
            "email_digest": DIGEST,
            "consegna": "in_coda",
        },
        {"kind": "recovery", "email_digest": DIGEST, "pending": "a@esempio.test", "consegna": "in_coda"},
        {"kind": "recovery", "email_digest": DIGEST, "consegna": "consegnato"},
        {"kind": "totp", "consegna": "in_coda"},
        {"kind": "password_change", "email_digest": DIGEST},
        {"kind": "magic_link"},
    ]
    for d in difettosi:
        with (
            pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.DataError)),
            come(app_dsn, a.id) as c,
        ):
            c.execute(
                INS_SFIDA,
                (a.id, u, d["kind"], digest_nuovo(), T0, T0 + timedelta(minutes=30), d.get("email_digest"),
                 d.get("pending"), d.get("consegna"), T0 if d.get("consegna") else None),
            )  # fmt: skip


def test_la_consegna_della_sfida_avanza_solo_in_avanti(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "operatore", [a.s1])
    s = sfida(app_dsn, a.id, u, "recovery", email_digest=DIGEST, consegna="in_coda")
    dopo = T0 + timedelta(seconds=5)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE auth_challenge SET delivery_updated_at = %s WHERE id = %s", (dopo, s))  # solo l'ora
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "UPDATE auth_challenge SET delivery_state = 'inviato', delivery_updated_at = %s WHERE id = %s",
            (T0 - timedelta(seconds=1), s),  # ora all'indietro
        )
    with come(app_dsn, a.id) as c:  # positivo: avanti
        c.execute(
            "UPDATE auth_challenge SET delivery_state = 'inviato', delivery_updated_at = %s WHERE id = %s",
            (dopo, s),
        )
    for stato in ("in_coda", "fallito"):  # mai all'indietro ne di lato: inviato e finale
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(
                "UPDATE auth_challenge SET delivery_state = %s, delivery_updated_at = %s WHERE id = %s",
                (stato, dopo + timedelta(seconds=1), s),
            )
    f = sfida(app_dsn, a.id, u, "email_verification", pending="n@esempio.test", consegna="in_coda")
    with come(app_dsn, a.id) as c:
        c.execute(
            "UPDATE auth_challenge SET delivery_state = 'fallito', delivery_updated_at = %s WHERE id = %s",
            (dopo, f),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "UPDATE auth_challenge SET delivery_state = 'inviato', delivery_updated_at = %s WHERE id = %s",
            (dopo + timedelta(seconds=1), f),
        )


def test_le_invarianti_della_sfida_restano_e_si_estendono(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "operatore", [a.s1])
    s = sfida(app_dsn, a.id, u, "recovery", email_digest=DIGEST, consegna="in_coda")
    v = sfida(app_dsn, a.id, u, "email_verification", pending="n@esempio.test", consegna="in_coda")
    t = sfida(app_dsn, a.id, u, "totp")
    for sql, args in (
        ("UPDATE auth_challenge SET email_digest = %s WHERE id = %s", (digest_nuovo(), s)),
        ("UPDATE auth_challenge SET pending_email = 'x@esempio.test' WHERE id = %s", (v,)),
        ("UPDATE auth_challenge SET kind = 'totp' WHERE id = %s", (s,)),
        ("UPDATE auth_challenge SET expires_at = expires_at + interval '1 day' WHERE id = %s", (s,)),
        ("UPDATE auth_challenge SET token_digest = %s WHERE id = %s", (digest_nuovo(), t)),
    ):
        with (
            come(app_dsn, a.id) as c,
            pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.DataError)),
        ):
            c.execute(sql, args)
    with come(app_dsn, a.id) as c:  # positivo: tentativi e consumo come prima
        c.execute("UPDATE auth_challenge SET attempts = attempts + 1 WHERE id = %s", (s,))
        c.execute("UPDATE auth_challenge SET consumed_at = %s WHERE id = %s", (T0, s))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE auth_challenge SET attempts = attempts - 1 WHERE id = %s", (s,))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE auth_challenge SET consumed_at = NULL WHERE id = %s", (s,))


# --- contatori e avvisi ----------------------------------------------------------------------------------


def test_nuovi_tipi_di_contatore_e_di_avviso(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "direzione", [a.s1])
    for kind in ("account", "origin", "recovery_key", "recovery_origin", "email_send"):
        with come(app_dsn, a.id) as c:
            c.execute(INS_THR, (a.id, kind, digest_nuovo(), T0, T0))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(INS_THR, (a.id, "recovery_altro", digest_nuovo(), T0, T0))
    with come(app_dsn, a.id) as c:
        ev = c.execute(
            INS_EVENTO,
            (a.id, u, CID + "-1"),
        ).fetchone()
        assert ev is not None
        c.execute(
            "INSERT INTO security_alert (tenant_id, rule_code, severity, dedup_key, event_ref) "
            "VALUES (%s, 'secondo_fattore_reimpostato', 'informativa', 'k:1', %s)",
            (a.id, ev[0]),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "INSERT INTO security_alert (tenant_id, rule_code, severity, dedup_key, event_ref) "
            "VALUES (%s, 'regola_inventata', 'informativa', 'k:2', %s)",
            (a.id, ev[0]),
        )


def test_rls_delle_tabelle_toccate_resta_forzata_con_una_policy(schema: str) -> None:
    with come(schema) as c:
        for tabella in ("account", "auth_challenge", "auth_throttle", "security_alert"):
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (tabella,)
            ).fetchone() == (True, True)
            assert c.execute(
                "SELECT count(*) FROM pg_policy WHERE polrelid = %s::regclass", (tabella,)
            ).fetchone() == (1,)


# --- rollback ---------------------------------------------------------------------------------------------


def test_downgrade_e_risalita_con_righe(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "direzione", [a.s1])
    u2 = inserisci(schema, a, "operatore", [a.s1])
    assert imposta_email(app_dsn, a.id, u, "d@esempio.test") is True
    sfida(app_dsn, a.id, u, "recovery", email_digest=DIGEST, consegna="in_coda")
    sfida(app_dsn, a.id, u, "email_verification", pending="n@esempio.test", consegna="in_coda")
    antica = sfida(app_dsn, a.id, u2, "totp")
    with come(app_dsn, a.id) as c:
        for kind in ("recovery_key", "recovery_origin", "email_send", "account"):
            c.execute(INS_THR, (a.id, kind, digest_nuovo(), T0, T0))
        ev = c.execute(
            INS_EVENTO,
            (a.id, u, CID + "-2"),
        ).fetchone()
        assert ev is not None
        c.execute(
            "INSERT INTO security_alert (tenant_id, rule_code, severity, dedup_key, event_ref) "
            "VALUES (%s, 'secondo_fattore_reimpostato', 'informativa', 'k:9', %s)",
            (a.id, ev[0]),
        )
    migrate.run(schema, "downgrade", "0012")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0012",)
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name IN ('account', 'auth_challenge') "
            "AND column_name IN ('verified_email', 'email_verified_at', 'email_digest', 'pending_email', "
            "'delivery_state', 'delivery_updated_at')"
        ).fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM pg_proc WHERE proname = 'auth_email_imposta'").fetchone() == (
            0,
        )
        assert c.execute("SELECT kind FROM auth_challenge").fetchall() == [("totp",)], "sfide nuove eliminate"
        assert c.execute("SELECT kind FROM auth_throttle").fetchall() == [("account",)], (
            "contatori nuovi eliminati"
        )
        assert c.execute("SELECT id FROM auth_challenge").fetchall() == [(antica,)]
        assert c.execute("SELECT count(*) FROM account").fetchone() == (2,), "gli account restano"
        for priv in ("INSERT", "UPDATE"):  # privilegi di tabella di 0005 di nuovo al runtime
            assert c.execute(
                "SELECT has_table_privilege('hcm_runtime', 'account', %s)", (priv,)
            ).fetchone() == (True,)
        assert c.execute("SELECT has_table_privilege('hcm_runtime', 'account', 'DELETE')").fetchone() == (
            False,
        )
        # registro immutabile: l'avviso D9 resta, ma il CHECK di 0012 vincola le righe nuove
        assert c.execute("SELECT count(*) FROM security_alert WHERE rule_code = 'secondo_fattore_reimpostato'"
                         ).fetchone() == (1,)  # fmt: skip
        assert c.execute(
            "SELECT convalidated FROM pg_constraint WHERE conname = 'security_alert_rule_code_check'"
        ).fetchone() == (False,)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "INSERT INTO security_alert (tenant_id, rule_code, severity, dedup_key, event_ref) "
            "VALUES (%s, 'secondo_fattore_reimpostato', 'informativa', 'k:10', %s)",
            (a.id, ev[0]),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(INS_THR, (a.id, "recovery_key", digest_nuovo(), T0, T0))
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute("SELECT verified_email FROM account WHERE id = %s", (u,)).fetchone() == (None,), (
            "il rollback perde le email verificate: gli utenti le verificano di nuovo"
        )
        assert c.execute(
            "SELECT convalidated FROM pg_constraint WHERE conname = 'security_alert_rule_code_check'"
        ).fetchone() == (True,)
    assert imposta_email(app_dsn, a.id, u, "d@esempio.test") is True  # dopo la risalita tutto funziona
    sfida(app_dsn, a.id, u, "recovery", email_digest=DIGEST, consegna="in_coda")
