"""Ruoli DB separati (W-SEC-014, CA-SEC-014-01; HCM-10 INF-010) su PostgreSQL reale.

Il runtime non è superutente, non ha BYPASSRLS, non possiede tabelle e non può fare DDL; la RLS vale
per lui senza eccezioni. Le migrazioni girano solo col migrator.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from hcm_backend import migrate
from tests.conftest import nuovo_tenant

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def migrated(owner_dsn: str, app_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield app_dsn
    migrate.run(owner_dsn, "downgrade", "base")


def test_runtime_role_has_no_privileged_attributes(migrated: str) -> None:
    with psycopg.connect(migrated) as conn:
        row = conn.execute(
            "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole FROM pg_roles "
            "WHERE rolname = current_user"
        ).fetchone()
        assert row == (False, False, False, False)
        possedute = conn.execute(
            "SELECT count(*) FROM pg_tables WHERE schemaname = 'public' AND tableowner = current_user"
        ).fetchone()
        assert possedute == (0,), "il runtime non possiede tabelle"


@pytest.mark.parametrize(
    "ddl",
    [
        "CREATE TABLE intrusa (id int)",
        "ALTER TABLE tec_outbox DISABLE ROW LEVEL SECURITY",
        "DROP POLICY tec_allegato_tenant ON tec_allegato",
        "TRUNCATE tec_outbox",
        "DROP TABLE tec_job",
        "UPDATE alembic_version SET version_num = '0001'",
    ],
)
def test_runtime_cannot_change_schema(migrated: str, ddl: str) -> None:
    with psycopg.connect(migrated) as conn, pytest.raises(psycopg.errors.InsufficientPrivilege):
        conn.execute(ddl)


def test_runtime_cannot_run_migrations(migrated: str) -> None:
    with pytest.raises(Exception, match=r"(?i)permission denied|must be owner"):
        migrate.run(migrated, "downgrade", "0004")


def test_rls_applies_to_runtime(migrated: str) -> None:
    a, b = nuovo_tenant(), nuovo_tenant()
    with psycopg.connect(migrated) as conn:
        for tenant in (a, b):
            with conn.transaction():
                conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
                conn.execute(
                    "INSERT INTO tec_allegato (id, tenant_id, tipo_mime, dimensione, sha256) "
                    "VALUES (%s, %s, 'text/plain', 1, 'x')",
                    (uuid.uuid4(), tenant),
                )
        with conn.transaction():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(a),))
            visibili = conn.execute("SELECT DISTINCT tenant_id FROM tec_allegato").fetchall()
            assert visibili == [(a,)]
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute(
                    "INSERT INTO tec_allegato (id, tenant_id, tipo_mime, dimensione, sha256) "
                    "VALUES (%s, %s, 'text/plain', 1, 'x')",
                    (uuid.uuid4(), b),
                )
        with conn.transaction():
            assert conn.execute("SELECT count(*) FROM tec_allegato").fetchone() == (0,), "senza tenant: nulla"
        with conn.transaction():
            conn.execute("SET LOCAL row_security = off")
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                conn.execute("SELECT count(*) FROM tec_allegato")
