"""Fixture PostgreSQL reale per i test marcati `db` (W-ARC-017).

HCM_PG_ADMIN_DSN: DSN amministrativo di un PostgreSQL usa e getta (CI o container locale).
Per ogni sessione si crea un ruolo NON superutente e senza BYPASSRLS, proprietario di un database
nuovo: le migrazioni e i test girano con quel ruolo, così la RLS forzata vale davvero.
Senza DSN i test `db` risultano SKIPPED = NOT_RUN; con HCM_DB_REQUIRED=1 (CI) l'assenza fa fallire.
"""

from __future__ import annotations

import os
import secrets
from collections.abc import Iterator
from urllib.parse import urlsplit, urlunsplit

import psycopg
import pytest
from psycopg import sql

ADMIN_DSN = os.environ.get("HCM_PG_ADMIN_DSN")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if ADMIN_DSN:
        return
    required = os.environ.get("HCM_DB_REQUIRED") == "1"
    for item in items:
        if "db" in item.keywords:
            if required:
                raise pytest.UsageError(
                    "HCM_DB_REQUIRED=1 ma HCM_PG_ADMIN_DSN assente: test DB non eseguibili"
                )
            item.add_marker(pytest.mark.skip(reason="HCM_PG_ADMIN_DSN assente: NOT_RUN"))


@pytest.fixture(scope="session")
def app_dsn() -> Iterator[str]:
    """DSN di un ruolo applicativo non privilegiato, proprietario di un database di prova nuovo."""
    assert ADMIN_DSN is not None
    suffix = secrets.token_hex(4)
    role, dbname = f"hcm_app_{suffix}", f"hcm_test_{suffix}"
    password = secrets.token_hex(16)
    with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
        admin.execute(
            sql.SQL(
                "CREATE ROLE {} LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD {}"
            ).format(sql.Identifier(role), sql.Literal(password))
        )
        admin.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(dbname), sql.Identifier(role))
        )
    parts = urlsplit(ADMIN_DSN)
    host = parts.hostname or "localhost"
    netloc = f"{role}:{password}@{host}" + (f":{parts.port}" if parts.port else "")
    try:
        yield urlunsplit((parts.scheme, netloc, f"/{dbname}", "", ""))
    finally:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(dbname)))
            admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
