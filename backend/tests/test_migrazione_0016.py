"""Migrazione 0016: contesto di sede della sessione (W-HUB-016; DAT-019, DAT-003).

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
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
DIGEST = hashlib.sha256(b"refresh sintetico").digest()
INS = (
    "INSERT INTO session (id, tenant_id, account_id, client_kind, auth_revision, refresh_digest, "
    "issued_at, absolute_expires_at, last_activity_at, context_site_id) "
    "VALUES (%s, %s, %s, 'web', 1, %s, %s, %s, %s, %s)"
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


def sessione(app_dsn: str, az: Azienda, account: uuid.UUID, sede: uuid.UUID | None) -> uuid.UUID:
    sid = uuid.uuid4()
    with come(app_dsn, az.id) as c:
        c.execute(INS, (sid, az.id, account, DIGEST, T0, T0 + timedelta(days=30), T0, sede))
    return sid


def test_colonna_nullable_e_fk_composta(schema: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT is_nullable, data_type FROM information_schema.columns "
            "WHERE table_name = 'session' AND column_name = 'context_site_id'"
        ).fetchone() == ("YES", "uuid")
        definizione = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'session_context_site_fk'"
        ).fetchone()
        assert definizione is not None
        assert "(tenant_id, context_site_id)" in definizione[0] and "site(tenant_id, id)" in definizione[0]


def test_indice_su_tenant_e_contesto(schema: str) -> None:
    with come(schema) as c:
        definizione = c.execute(
            "SELECT indexdef FROM pg_indexes "
            "WHERE tablename = 'session' AND indexname = 'session_context_site_idx'"
        ).fetchone()
    assert definizione is not None and "(tenant_id, context_site_id)" in definizione[0]


def test_rls_invariata_e_privilegi(schema: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'session'"
        ).fetchone() == (True, True)
        assert c.execute(
            "SELECT count(*) FROM pg_policy WHERE polrelid = 'session'::regclass "
            "AND polqual IS NOT NULL AND polwithcheck IS NOT NULL AND polcmd = '*'"
        ).fetchone() == (1,)
        assert c.execute(
            "SELECT count(*) FROM information_schema.role_table_grants "
            "WHERE table_name = 'session' AND grantee = 'hcm_maintenance'"
        ).fetchone() == (0,)


def test_contesto_positivo_e_vincoli_negativi(schema: str, app_dsn: str, maint_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1, a.s2])
    ub = inserisci(schema, b, "direzione", [b.s1])
    sid = sessione(app_dsn, a, ua, None)  # senza contesto
    sa = sessione(app_dsn, a, ua, a.s1)  # con una sede della propria azienda
    with come(app_dsn, a.id) as c:
        assert c.execute(
            "SELECT id, context_site_id FROM session ORDER BY context_site_id NULLS FIRST"
        ).fetchall() == [
            (sid, None),
            (sa, a.s1),
        ]
        assert c.execute("UPDATE session SET context_site_id = %s WHERE id = %s", (a.s2, sa)).rowcount == 1
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        sessione(app_dsn, a, ua, b.s1)  # la sede di un'altra azienda non si collega (FK composta)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute("UPDATE session SET context_site_id = %s WHERE id = %s", (b.s1, sa))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute("UPDATE session SET context_site_id = %s WHERE id = %s", (uuid.uuid4(), sa))
    # RLS: l'altra azienda non vede ne cambia il contesto delle sessioni di A
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT count(*) FROM session").fetchone() == (0,)
        assert c.execute("UPDATE session SET context_site_id = %s WHERE id = %s", (b.s1, sa)).rowcount == 0
    with come(app_dsn) as c:  # senza contesto tenant: fail closed
        assert c.execute("SELECT count(*) FROM session").fetchone() == (0,)
        assert c.execute("UPDATE session SET context_site_id = NULL").rowcount == 0
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT context_site_id FROM session WHERE id = %s", (sa,)).fetchone() == (a.s2,)
    with come(maint_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("SELECT context_site_id FROM session")
    assert ub  # l'account dell'altra azienda esiste: la prova negativa non e vuota


def test_sessione_revocata_non_cambia_contesto(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1, a.s2])
    sid = sessione(app_dsn, a, ua, a.s1)
    with come(app_dsn, a.id) as c:
        c.execute(
            "UPDATE session SET revoked_at = %s, revoked_reason = 'logout', revoked_by = %s WHERE id = %s",
            (T0, ua, sid),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE session SET context_site_id = %s WHERE id = %s", (a.s2, sid))


def test_downgrade_e_risalita(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    sid = sessione(app_dsn, a, ua, a.s1)
    migrate.run(schema, "downgrade", "0015")
    with come(schema, a.id) as c:
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'session' AND column_name = 'context_site_id'"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_constraint WHERE conname = 'session_context_site_fk'"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_indexes WHERE indexname = 'session_context_site_idx'"
        ).fetchone() == (0,)
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0015",)
        assert c.execute("SELECT id FROM session WHERE id = %s", (sid,)).fetchone() == (
            sid,
        )  # la sessione resta
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'session'"
        ).fetchone() == (True, True)
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute(
            "SELECT count(*) FROM pg_indexes WHERE indexname = 'session_context_site_idx'"
        ).fetchone() == (1,)
        assert c.execute("SELECT context_site_id FROM session WHERE id = %s", (sid,)).fetchone() == (None,)
