"""Fixture PostgreSQL reale per i test marcati `db` (W-ARC-017).

HCM_PG_ADMIN_DSN: DSN amministrativo di un PostgreSQL usa e getta (CI o container locale).
Per ogni sessione si creano due ruoli NON superutente e senza BYPASSRLS su un database nuovo: il
migrator (proprietario, esegue le migrazioni) e l'applicazione (solo DML via `hcm_runtime`), come in
produzione (W-SEC-014, HCM-10 INF-010). Così la RLS vale davvero e il runtime non può fare DDL.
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
BROKER_URL = os.environ.get("HCM_BROKER_URL")
NEEDS = {
    "db": (ADMIN_DSN, "HCM_DB_REQUIRED", "HCM_PG_ADMIN_DSN"),
    "broker": (BROKER_URL, "HCM_BROKER_REQUIRED", "HCM_BROKER_URL"),
}


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for marker, (value, required_var, name) in NEEDS.items():
        if value:
            continue
        required = os.environ.get(required_var) == "1"
        for item in items:
            if marker in item.keywords:
                if required:
                    raise pytest.UsageError(f"{required_var}=1 ma {name} assente: test non eseguibili")
                item.add_marker(pytest.mark.skip(reason=f"{name} assente: NOT_RUN"))


RUNTIME = "hcm_runtime"


def _dsn(role: str, password: str, dbname: str) -> str:
    assert ADMIN_DSN is not None
    parts = urlsplit(ADMIN_DSN)
    host = parts.hostname or "localhost"
    netloc = f"{role}:{password}@{host}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, f"/{dbname}", parts.query, ""))


@pytest.fixture(scope="session")
def ruoli_db() -> Iterator[tuple[str, str]]:
    """(DSN del migrator, DSN dell'applicazione) su un database di prova nuovo (W-SEC-014, INF-010).

    Il migrator è proprietario del database e delle tabelle, non superutente e senza BYPASSRLS.
    L'applicazione è un ruolo di login membro di `hcm_runtime`: solo DML concesso dalla migrazione 0005.
    """
    assert ADMIN_DSN is not None
    suffix = secrets.token_hex(4)
    owner, app, dbname = f"hcm_mig_{suffix}", f"hcm_app_{suffix}", f"hcm_test_{suffix}"
    pw_owner, pw_app = secrets.token_hex(16), secrets.token_hex(16)
    attrs = "LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"
    with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
        if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (RUNTIME,)).fetchone():
            admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN NOBYPASSRLS").format(sql.Identifier(RUNTIME)))
        for role, pw, extra in ((owner, pw_owner, ""), (app, pw_app, f" IN ROLE {RUNTIME}")):
            admin.execute(
                sql.SQL(f"CREATE ROLE {{}} {attrs} PASSWORD {{}}{extra}").format(
                    sql.Identifier(role), sql.Literal(pw)
                )
            )
        admin.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(dbname), sql.Identifier(owner))
        )
    try:
        yield _dsn(owner, pw_owner, dbname), _dsn(app, pw_app, dbname)
    finally:
        with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(dbname)))
            for role in (app, owner):
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))


@pytest.fixture(scope="session")
def owner_dsn(ruoli_db: tuple[str, str]) -> str:
    """DSN del migrator: solo per eseguire le migrazioni, mai per le richieste."""
    return ruoli_db[0]


@pytest.fixture(scope="session")
def app_dsn(ruoli_db: tuple[str, str]) -> str:
    """DSN del ruolo applicativo: niente DDL, non proprietario, soggetto alla RLS."""
    return ruoli_db[1]
