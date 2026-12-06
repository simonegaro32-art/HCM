"""Migrazione 0011: tabella `session` (W-SEC-004; DAT-019, DAT-003; SEC-POL-010).

Ruoli reali: proprietario (migrator), applicativo (non proprietario, RLS) e manutenzione. Dati sintetici.
Il test di downgrade e risalita e l'ultimo del modulo: lascia il database alla testa.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci

pytestmark = pytest.mark.db
T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
DIGEST = hashlib.sha256(b"refresh sintetico").digest()
DIGEST2 = hashlib.sha256(b"refresh sintetico 2").digest()

INS = (
    "INSERT INTO session (id, tenant_id, account_id, client_kind, auth_revision, refresh_digest, "
    "issued_at, absolute_expires_at, last_activity_at) "
    "VALUES (%s, %s, %s, 'web', 1, %s, %s, %s, %s)"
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


def sessione(app_dsn: str, az: Azienda, account: uuid.UUID) -> uuid.UUID:
    sid = uuid.uuid4()
    with come(app_dsn, az.id) as c:
        c.execute(INS, (sid, az.id, account, DIGEST, T0, T0 + timedelta(days=30), T0))
    return sid


def test_rls_abilitata_forzata_e_privilegi(schema: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'session'"
        ).fetchone() == (True, True)
        assert c.execute(
            "SELECT count(*) FROM pg_policy WHERE polrelid = 'session'::regclass "
            "AND polqual IS NOT NULL AND polwithcheck IS NOT NULL AND polcmd = '*'"
        ).fetchone() == (1,)
        privilegi = {
            r[0]
            for r in c.execute(
                "SELECT privilege_type FROM information_schema.role_table_grants "
                "WHERE table_name = 'session' AND grantee = 'hcm_runtime'"
            )
        }
        assert privilegi >= {"SELECT", "INSERT", "UPDATE"}
        assert "DELETE" not in privilegi and "TRUNCATE" not in privilegi
        assert c.execute(
            "SELECT count(*) FROM information_schema.role_table_grants "
            "WHERE table_name = 'session' AND grantee = 'hcm_maintenance'"
        ).fetchone() == (0,)


def test_isolamento_positivo_e_negativo(schema: str, app_dsn: str, maint_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua = inserisci(schema, a, "operatore", [a.s1])
    ub = inserisci(schema, b, "operatore", [b.s1])
    sa, sb = sessione(app_dsn, a, ua), sessione(app_dsn, b, ub)
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT id FROM session").fetchall() == [(sa,)]
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT id FROM session").fetchall() == [(sb,)]
    with come(app_dsn) as c:  # senza contesto: fail closed
        assert c.execute("SELECT count(*) FROM session").fetchone() == (0,)
    with come(app_dsn, a.id) as c:  # nessuna scrittura per un'altra azienda, ne UPDATE di righe altrui
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(INS, (uuid.uuid4(), b.id, ub, DIGEST, T0, T0 + timedelta(days=30), T0))
    with come(app_dsn, a.id) as c:
        assert c.execute("UPDATE session SET last_activity_at = %s WHERE id = %s", (T0, sb)).rowcount == 0
    with come(app_dsn) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(INS, (uuid.uuid4(), a.id, ua, DIGEST, T0, T0 + timedelta(days=30), T0))
    with come(app_dsn, a.id) as c:  # FK composta: un account di un'altra azienda non si collega
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(INS, (uuid.uuid4(), a.id, ub, DIGEST, T0, T0 + timedelta(days=30), T0))
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("DELETE FROM session")
    with come(maint_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT count(*) FROM session")


def test_vincoli_di_forma(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "operatore", [a.s1])
    for sql, args in (
        (INS, (uuid.uuid4(), a.id, ua, b"corto", T0, T0 + timedelta(days=30), T0)),  # digest non da 32 byte
        (INS, (uuid.uuid4(), a.id, ua, DIGEST, T0, T0, T0)),  # scadenza non successiva all'emissione
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, args)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "INSERT INTO session (tenant_id, account_id, client_kind, auth_revision, refresh_digest, "
            "issued_at, absolute_expires_at, last_activity_at) VALUES (%s, %s, 'desktop', 1, %s, %s, %s, %s)",
            (a.id, ua, DIGEST, T0, T0 + timedelta(days=30), T0),
        )


def test_trigger_invarianti(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "operatore", [a.s1])
    sid = sessione(app_dsn, a, ua)
    cattive = (
        ("UPDATE session SET absolute_expires_at = absolute_expires_at + interval '1 day'", ()),
        ("UPDATE session SET issued_at = issued_at + interval '1 second'", ()),
        ("UPDATE session SET client_kind = 'android'", ()),
        ("UPDATE session SET refresh_generation = 3", ()),
        ("UPDATE session SET auth_revision = 0", ()),
    )
    for sql, args in cattive:
        with come(app_dsn, a.id) as c, pytest.raises((psycopg.errors.CheckViolation,)):
            c.execute(sql + " WHERE id = %s", (*args, sid))
    with come(app_dsn, a.id) as c:  # rotazione ammessa: generazione +1, digest precedente con istante
        c.execute(
            "UPDATE session SET refresh_generation = 2, previous_refresh_digest = refresh_digest, "
            "refresh_digest = %s, rotated_at = %s WHERE id = %s",
            (DIGEST2, T0, sid),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # precedente senza istante
        c.execute("UPDATE session SET rotated_at = NULL WHERE id = %s", (sid,))
    with come(app_dsn, a.id) as c:  # revoca coerente
        c.execute(
            "UPDATE session SET revoked_at = %s, revoked_reason = 'logout', revoked_by = %s WHERE id = %s",
            (T0, ua, sid),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # una revoca non si annulla
        c.execute(
            "UPDATE session SET revoked_at = NULL, revoked_reason = NULL, revoked_by = NULL WHERE id = %s",
            (sid,),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # ne si cambia il digest
        c.execute("UPDATE session SET refresh_digest = %s WHERE id = %s", (DIGEST, sid))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # nessuna colonna cambia
        c.execute(
            "UPDATE session SET last_activity_at = last_activity_at + interval '1 minute' WHERE id = %s",
            (sid,),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # motivo senza revoca
        c.execute("UPDATE session SET revoked_reason = 'admin' WHERE id = %s", (sid,))


def test_downgrade_e_risalita(schema: str) -> None:
    migrate.run(schema, "downgrade", "0010")
    with come(schema) as c:
        assert c.execute("SELECT to_regclass('session')").fetchone() == (None,)
        assert c.execute("SELECT count(*) FROM pg_proc WHERE proname = 'session_invarianti'").fetchone() == (
            0,
        )
    migrate.run(schema, "upgrade", "head")
    with come(schema) as c:
        assert c.execute("SELECT to_regclass('session')").fetchone() is not None
