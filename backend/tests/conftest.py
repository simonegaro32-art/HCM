"""Fixture PostgreSQL reale per i test marcati `db` (W-ARC-017).

HCM_PG_ADMIN_DSN: DSN amministrativo di un PostgreSQL usa e getta (CI o container locale).
Per ogni sessione si creano tre ruoli NON superutente e senza BYPASSRLS su un database nuovo: il
migrator (proprietario, esegue le migrazioni), l'applicazione (solo DML via `hcm_runtime`) e il ruolo di
manutenzione (via `hcm_maintenance`, W-ARC-005), come in produzione (W-SEC-014, HCM-10 INF-010). Così la
RLS vale davvero e né il runtime né la manutenzione possono fare DDL.
Senza DSN i test `db` risultano SKIPPED = NOT_RUN; con HCM_DB_REQUIRED=1 (CI) l'assenza fa fallire.
"""

from __future__ import annotations

import importlib.util
import os
import secrets
import sys
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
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
MANUTENZIONE = "hcm_maintenance"
# W-SEC-008, DEC-48: ruolo di login della conservazione (nome fisso: i trigger lo cercano per nome).
# Password casuale per sessione. Il nome e fisso (ruolo di cluster): lo si crea con un commento marcatore;
# se esiste gia senza il marcatore non e di questi test, NON lo si tocca e i test si fermano.
RETENTION = "hcm_retention"
MARCATORE_RETENTION = "hcm-test-effimero"
# W-CFG-001, DEC-55: ruolo di login del gestore piattaforma (nome fisso: il trigger dell'audit lo cerca per
# nome). Stessa regola di `hcm_retention`: marcatore, password casuale per sessione, mai toccato se altrui.
PIATTAFORMA = "hcm_platform"


def _dsn(role: str, password: str, dbname: str) -> str:
    assert ADMIN_DSN is not None
    parts = urlsplit(ADMIN_DSN)
    host = parts.hostname or "localhost"
    netloc = f"{role}:{password}@{host}" + (f":{parts.port}" if parts.port else "")
    return urlunsplit((parts.scheme, netloc, f"/{dbname}", parts.query, ""))


def _prepara_retention(admin: psycopg.Connection[Any], password: str) -> bool:
    """Crea `hcm_retention` (login, NOBYPASSRLS) con una password casuale e un commento marcatore.

    Se il ruolo esiste ed e marcato (residuo di una sessione interrotta) se ne rinnova la password; se esiste
    senza marcatore appartiene a qualcun altro: nessun ALTER, il test si ferma. Ritorna True se va eliminato.
    """
    attrs = "LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"
    riga = admin.execute(
        "SELECT shobj_description(oid, 'pg_authid') FROM pg_roles WHERE rolname = %s", (RETENTION,)
    ).fetchone()
    if riga is not None and riga[0] != MARCATORE_RETENTION:
        raise pytest.UsageError(
            f"il ruolo {RETENTION} esiste gia e non e di questi test: usare un PostgreSQL effimero"
        )
    verbo = "CREATE" if riga is None else "ALTER"
    admin.execute(
        sql.SQL(f"{verbo} ROLE {{}} {attrs} PASSWORD {{}}").format(
            sql.Identifier(RETENTION), sql.Literal(password)
        )
    )
    admin.execute(
        sql.SQL("COMMENT ON ROLE {} IS {}").format(
            sql.Identifier(RETENTION), sql.Literal(MARCATORE_RETENTION)
        )
    )
    return True


def _prepara_piattaforma(admin: psycopg.Connection[Any], password: str) -> bool:
    """Come `_prepara_retention`, per `hcm_platform` (LOGIN, NOBYPASSRLS, nessun ruolo di gruppo)."""
    attrs = "LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"
    riga = admin.execute(
        "SELECT shobj_description(oid, 'pg_authid') FROM pg_roles WHERE rolname = %s", (PIATTAFORMA,)
    ).fetchone()
    if riga is not None and riga[0] != MARCATORE_RETENTION:
        raise pytest.UsageError(
            f"il ruolo {PIATTAFORMA} esiste gia e non e di questi test: usare un PostgreSQL effimero"
        )
    verbo = "CREATE" if riga is None else "ALTER"
    admin.execute(
        sql.SQL(f"{verbo} ROLE {{}} {attrs} PASSWORD {{}}").format(
            sql.Identifier(PIATTAFORMA), sql.Literal(password)
        )
    )
    admin.execute(
        sql.SQL("COMMENT ON ROLE {} IS {}").format(
            sql.Identifier(PIATTAFORMA), sql.Literal(MARCATORE_RETENTION)
        )
    )
    return True


@pytest.fixture(scope="session")
def ruoli_db() -> Iterator[tuple[str, str, str]]:
    """(DSN del migrator, dell'applicazione, della manutenzione) su un database nuovo (W-SEC-014, INF-010).

    Il migrator è proprietario del database e delle tabelle, non superutente e senza BYPASSRLS.
    L'applicazione è un ruolo di login membro di `hcm_runtime`: solo DML concesso dalla migrazione 0005.
    La manutenzione è un ruolo di login membro di `hcm_maintenance`: privilegi minimi della migrazione 0006.
    """
    assert ADMIN_DSN is not None
    suffix = secrets.token_hex(4)
    owner, app, maint = f"hcm_mig_{suffix}", f"hcm_app_{suffix}", f"hcm_mnt_{suffix}"
    dbname = f"hcm_test_{suffix}"
    pw_owner, pw_app, pw_maint = secrets.token_hex(16), secrets.token_hex(16), secrets.token_hex(16)
    pw_retention = secrets.token_hex(16)
    pw_piattaforma = secrets.token_hex(16)
    attrs = "LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE"
    with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
        if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (RUNTIME,)).fetchone():
            admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN NOBYPASSRLS").format(sql.Identifier(RUNTIME)))
        if not admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (MANUTENZIONE,)).fetchone():
            admin.execute(sql.SQL("CREATE ROLE {} NOLOGIN NOBYPASSRLS").format(sql.Identifier(MANUTENZIONE)))
        retention_creato = _prepara_retention(admin, pw_retention)
        piattaforma_creato = _prepara_piattaforma(admin, pw_piattaforma)
        for role, pw, extra in (
            (owner, pw_owner, ""),
            (app, pw_app, f" IN ROLE {RUNTIME}"),
            (maint, pw_maint, f" IN ROLE {MANUTENZIONE}"),
        ):
            admin.execute(
                sql.SQL(f"CREATE ROLE {{}} {attrs} PASSWORD {{}}{extra}").format(
                    sql.Identifier(role), sql.Literal(pw)
                )
            )
        admin.execute(
            sql.SQL("CREATE DATABASE {} OWNER {}").format(sql.Identifier(dbname), sql.Identifier(owner))
        )
    try:
        dsn_owner = _dsn(owner, pw_owner, dbname)
        STATO["owner_dsn"] = dsn_owner
        STATO["retention_dsn"] = _dsn(RETENTION, pw_retention, dbname)
        STATO["platform_dsn"] = _dsn(PIATTAFORMA, pw_piattaforma, dbname)
        yield dsn_owner, _dsn(app, pw_app, dbname), _dsn(maint, pw_maint, dbname)
    finally:
        STATO.clear()
        with psycopg.connect(ADMIN_DSN, autocommit=True) as admin:
            admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(dbname)))
            for role in (maint, app, owner):
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(role)))
            if retention_creato:
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(RETENTION)))
            if piattaforma_creato:
                admin.execute(sql.SQL("DROP ROLE IF EXISTS {}").format(sql.Identifier(PIATTAFORMA)))


@pytest.fixture(scope="session")
def owner_dsn(ruoli_db: tuple[str, str, str]) -> str:
    """DSN del migrator: solo per eseguire le migrazioni, mai per le richieste."""
    return ruoli_db[0]


@pytest.fixture(scope="session")
def app_dsn(ruoli_db: tuple[str, str, str]) -> str:
    """DSN del ruolo applicativo: niente DDL, non proprietario, soggetto alla RLS."""
    return ruoli_db[1]


@pytest.fixture(scope="session")
def maint_dsn(ruoli_db: tuple[str, str, str]) -> str:
    """DSN del ruolo di manutenzione: NOBYPASSRLS, nessun DDL, legge solo l'elenco dei tenant (W-ARC-005)."""
    return ruoli_db[2]


@pytest.fixture(scope="session")
def retention_dsn(ruoli_db: tuple[str, str, str]) -> str:
    """DSN del ruolo di conservazione `hcm_retention` (DEC-48): NOBYPASSRLS, solo i privilegi della 0021."""
    del ruoli_db
    return STATO["retention_dsn"]


@pytest.fixture(scope="session")
def platform_dsn(ruoli_db: tuple[str, str, str]) -> str:
    """DSN del ruolo di piattaforma `hcm_platform` (DEC-55): NOBYPASSRLS, solo i privilegi della 0025."""
    del ruoli_db
    return STATO["platform_dsn"]


STATO: dict[str, str] = {}


def nuovo_tenant(
    id_: uuid.UUID | None = None, code: str | None = None, nome: str = "Azienda sintetica"
) -> uuid.UUID:
    """Registra un tenant sintetico nel database di prova (come farebbe il provisioning, col migrator).

    Dalla migrazione 0006 ogni `tenant_id` ha una FK verso `tenant`: i test non usano più UUID liberi.
    Va chiamata a schema migrato, dentro i test o le fixture di un modulo che ha eseguito `upgrade`.
    """
    tenant = id_ or uuid.uuid4()
    with psycopg.connect(STATO["owner_dsn"], autocommit=True) as conn:
        conn.execute(
            "INSERT INTO tenant (id, code, name) VALUES (%s, %s, %s)",
            (tenant, code or f"t-{tenant.hex[:12]}", nome),
        )
    return tenant


def _carica_generatore() -> Any:
    """Generatore sintetico di `tests/fixtures/` (fuori dal pacchetto backend): caricato per percorso."""
    percorso = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "sintetici.py"
    spec = importlib.util.spec_from_file_location("hcm_sintetici", percorso)
    assert spec is not None and spec.loader is not None
    modulo = importlib.util.module_from_spec(spec)
    sys.modules["hcm_sintetici"] = modulo  # serve ai dataclass con annotazioni rimandate
    spec.loader.exec_module(modulo)
    return modulo


sintetici: Any = _carica_generatore()


def carica_aziende(owner_dsn: str) -> Any:
    """Carica nel database di prova le 2 aziende e 4 sedi del generatore sintetico; restituisce il dataset."""
    dataset = sintetici.genera()
    with psycopg.connect(owner_dsn) as conn:
        sintetici.carica(conn, dataset)
    return dataset


@pytest.fixture(scope="module")
def env(owner_dsn: str, app_dsn: str) -> Iterator[Any]:
    from fastapi.testclient import TestClient

    from hcm_backend import account, migrate, realtime
    from hcm_backend.config import Settings
    from hcm_backend.main import create_app
    from tests.account_ambiente import Env

    migrate.run(owner_dsn, "upgrade", "head")
    holder: dict[str, Env] = {}

    class Ponte:
        """Inoltra a Env, creato dopo l'app (servono auth, audit e impatti gia legati all'app)."""

        def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
            return holder["e"].auth.verifica_ticket(ticket)

        def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
            return holder["e"].auth.consentito(sessione, ambito)

        async def registra(self, evento: Any, conn: Any = None) -> None:
            await holder["e"].audit.registra(evento, conn)

        async def analizza(
            self, conn: Any, tenant_id: uuid.UUID, account_id: uuid.UUID
        ) -> list[account.Impatto]:
            return await holder["e"].impatti.analizza(conn, tenant_id, account_id)

        def __call__(self) -> Any:
            return holder["e"].orologio()

    ponte = Ponte()
    app = create_app(
        Settings(database_url=app_dsn, environment="test", origini_ws=("https://hub.prova",)),
        autorizzazione=ponte,
        registro_audit=ponte,
        impatti=ponte,
        orologio=ponte,
    )
    with TestClient(app) as client:
        holder["e"] = Env(owner_dsn, app_dsn, client)
        holder["e"].audit.collega(app)  # le prove scrivono anche sul registro reale (W-SEC-009)
        yield holder["e"]
    from tests.account_ambiente import svuota_dispositivi_riusati_di_prova, svuota_rettifiche_di_prova

    svuota_dispositivi_riusati_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)  # il downgrade 0015 rifiuta le rettifiche (PER-064)
    migrate.run(owner_dsn, "downgrade", "base")
