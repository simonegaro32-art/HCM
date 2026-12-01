"""Fixture pytest per i test RLS su PostgreSQL reale.

Variabili d'ambiente:
  HCM_PG_ADMIN_DSN  DSN amministrativo del DB effimero (solo setup fixture)
  HCM_PG_APP_DSN    DSN del ruolo applicativo hcm_app (usato dai test)
  HCM_RLS_REQUIRED  "1" in CI: DB non raggiungibile => FAIL, mai SKIP.
"""
from __future__ import annotations

import os
from pathlib import Path

import pytest

psycopg = pytest.importorskip("psycopg")

HERE = Path(__file__).resolve().parent
ADMIN_DSN = os.environ.get("HCM_PG_ADMIN_DSN", "postgresql://postgres@localhost:5432/postgres")
APP_DSN = os.environ.get("HCM_PG_APP_DSN", "postgresql://hcm_app@localhost:5432/postgres")
REQUIRED = os.environ.get("HCM_RLS_REQUIRED") == "1"

TENANT_A = "aaaaaaaa-0000-4000-8000-000000000001"
TENANT_B = "bbbbbbbb-0000-4000-8000-000000000002"


@pytest.fixture(scope="session")
def admin_conn():
    try:
        conn = psycopg.connect(ADMIN_DSN, autocommit=True, connect_timeout=5)
    except psycopg.OperationalError as exc:  # pragma: no cover - dipende dall'ambiente
        if REQUIRED:
            pytest.fail(f"PostgreSQL non raggiungibile e HCM_RLS_REQUIRED=1: {exc}")
        pytest.skip(f"NOT_RUN: PostgreSQL non raggiungibile ({exc.__class__.__name__})")
    with conn.cursor() as cur:
        cur.execute((HERE / "fixture_schema.sql").read_text())
        cur.execute((HERE / "fixture_seed.sql").read_text())
    yield conn
    conn.close()


@pytest.fixture()
def app_conn(admin_conn):
    """Connessione come ruolo applicativo. Non autocommit: ogni test gestisce le transazioni."""
    conn = psycopg.connect(APP_DSN, connect_timeout=5)
    yield conn
    conn.rollback()
    conn.close()


def set_tenant(cur, tenant_id: str) -> None:
    """Imposta il contesto tenant solo per la transazione corrente (SET LOCAL)."""
    cur.execute("SELECT set_config('app.tenant_id', %s, true)", (tenant_id,))
