"""Integrità del database su PostgreSQL reale (CA-ARC-017-01 nel perimetro M02; ARCH-VAL-003/004/006/008).

Ruolo non superutente, RLS forzata. Dati sintetici: UUID casuali, nessuna persona o luogo.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import UTC, datetime, timedelta

import psycopg
import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine

from hcm_backend import db, integrity, migrate
from tests.conftest import nuovo_tenant
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
H = timedelta(hours=1)


@pytest.fixture(scope="module")
def migrated(owner_dsn: str, app_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield app_dsn
    migrate.run(owner_dsn, "downgrade", "base")


def with_engine[R](dsn: str, fn: Callable[[AsyncEngine], Awaitable[R]]) -> R:
    async def go() -> R:
        engine = db.make_engine(dsn)
        try:
            return await fn(engine)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def outbox_count(dsn: str, tenant: uuid.UUID, aggregato: uuid.UUID | None = None) -> int:
    with psycopg.connect(dsn.replace("postgresql+psycopg://", "postgresql://")) as conn:
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        q = "SELECT count(*) FROM tec_outbox"
        args: tuple[object, ...] = ()
        if aggregato is not None:
            q += " WHERE aggregato_id = %s"
            args = (aggregato,)
        row = conn.execute(q, args).fetchone()
        assert row is not None
        return int(row[0])


def test_migrations_upgrade_downgrade_upgrade(owner_dsn: str, app_dsn: str) -> None:
    migrate.run(owner_dsn, "upgrade", "head")
    migrate.run(owner_dsn, "downgrade", "base")
    migrate.run(owner_dsn, "upgrade", "head")
    with psycopg.connect(app_dsn) as conn:
        row = conn.execute("SELECT version_num FROM alembic_version").fetchone()
    assert row == (VERSIONE_TESTA,)  # ultima migrazione


def test_concurrent_confirmations_at_most_one_valid(migrated: str) -> None:
    """ARCH-VAL-003: conferme concorrenti sulla stessa risorsa e periodo, al più una valida."""
    tenant, risorsa = nuovo_tenant(), uuid.uuid4()

    async def race(engine: AsyncEngine) -> list[object]:
        jobs = [
            integrity.conferma(engine, tenant, risorsa, T0 + i * timedelta(minutes=10), T0 + H)
            for i in range(5)
        ]
        return await asyncio.gather(*jobs, return_exceptions=True)

    results = with_engine(migrated, race)
    ok = [r for r in results if isinstance(r, integrity.Prenotazione)]
    conflicts = [r for r in results if isinstance(r, integrity.Conflitto)]
    assert len(ok) == 1 and len(conflicts) == 4, results
    # Outbox atomico (ARCH-VAL-008): un solo evento, quello della conferma riuscita.
    assert outbox_count(migrated, tenant) == 1
    assert outbox_count(migrated, tenant, ok[0].id) == 1


def test_adjacent_and_other_resources_allowed(migrated: str) -> None:
    tenant, risorsa = nuovo_tenant(), uuid.uuid4()

    async def go(engine: AsyncEngine) -> None:
        await integrity.conferma(engine, tenant, risorsa, T0, T0 + H)
        await integrity.conferma(
            engine, tenant, risorsa, T0 + H, T0 + 2 * H
        )  # adiacente: [) non si sovrappone
        await integrity.conferma(engine, tenant, uuid.uuid4(), T0, T0 + H)  # altra risorsa

    with_engine(migrated, go)


def test_cancelled_booking_frees_the_slot_and_version_is_optimistic(migrated: str) -> None:
    tenant, risorsa = nuovo_tenant(), uuid.uuid4()

    async def go(engine: AsyncEngine) -> None:
        first = await integrity.conferma(engine, tenant, risorsa, T0, T0 + H)
        cancelled = await integrity.annulla(engine, tenant, first)
        assert cancelled.versione == first.versione + 1
        with pytest.raises(integrity.VersioneSuperata):
            await integrity.annulla(engine, tenant, first)  # versione vecchia: rifiutata
        await integrity.conferma(engine, tenant, risorsa, T0, T0 + H)

    with_engine(migrated, go)


def test_unavailability_recorded_despite_conflict(migrated: str) -> None:
    """CON-03 / ARCH-VAL-004: indisponibilità registrata, conferma conservata, conflitto segnalato."""
    tenant, risorsa = nuovo_tenant(), uuid.uuid4()

    async def go(engine: AsyncEngine) -> tuple[integrity.Prenotazione, list[uuid.UUID]]:
        booked = await integrity.conferma(engine, tenant, risorsa, T0, T0 + H)
        found = await integrity.registra_indisponibilita(
            engine, tenant, risorsa, T0 + timedelta(minutes=30), T0 + 2 * H, "guasto sintetico"
        )
        return booked, found

    booked, conflicts = with_engine(migrated, go)
    assert conflicts == [booked.id]
    with psycopg.connect(migrated) as conn:
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        stato = conn.execute("SELECT stato FROM tec_prenotazione WHERE id = %s", (booked.id,)).fetchone()
        n_ind = conn.execute(
            "SELECT count(*) FROM tec_indisponibilita WHERE risorsa_id = %s", (risorsa,)
        ).fetchone()
    assert stato == ("confermata",) and n_ind == (1,)
    assert outbox_count(migrated, tenant, booked.id) == 2  # confermata + non_fattibile


def test_rls_isolates_tenants_and_refuses_missing_tenant(migrated: str) -> None:
    tenant_a, tenant_b, risorsa = nuovo_tenant(), nuovo_tenant(), uuid.uuid4()

    async def go(engine: AsyncEngine) -> None:
        await integrity.conferma(engine, tenant_a, risorsa, T0, T0 + H)
        # Stessa risorsa e periodo per un altro tenant: il vincolo è per tenant, non trapela nulla.
        await integrity.conferma(engine, tenant_b, risorsa, T0, T0 + H)

    with_engine(migrated, go)
    with psycopg.connect(migrated) as conn:
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant_b),))
        seen = conn.execute("SELECT tenant_id FROM tec_prenotazione").fetchall()
        assert {r[0] for r in seen} == {tenant_b}
        conn.rollback()
        assert conn.execute("SELECT count(*) FROM tec_prenotazione").fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            conn.execute(
                "INSERT INTO tec_prenotazione (tenant_id, risorsa_id, periodo, stato) "
                "VALUES (%s, %s, tstzrange(now(), now() + interval '1 hour'), 'confermata')",
                (tenant_a, risorsa),
            )


def test_tenant_does_not_leak_across_pooled_transactions(migrated: str) -> None:
    """ARCH-VAL-006: dopo rollback la stessa connessione del pool non conserva il tenant precedente."""
    tenant = nuovo_tenant()

    async def go(engine: AsyncEngine) -> tuple[object, object, object]:
        await integrity.conferma(engine, tenant, uuid.uuid4(), T0, T0 + H)
        async with engine.connect() as conn:
            trans = await conn.begin()
            await integrity.imposta_tenant(conn, tenant)
            inside = (await conn.execute(text("SELECT count(*) FROM tec_prenotazione"))).scalar_one()
            await trans.rollback()
            after = (await conn.execute(text("SELECT current_setting('hcm.tenant_id', true)"))).scalar_one()
            leaked = (await conn.execute(text("SELECT count(*) FROM tec_prenotazione"))).scalar_one()
            await conn.rollback()
        return (inside, after, leaked)

    inside, after, leaked = with_engine(migrated, go)
    assert inside == 1
    assert after in ("", None)
    assert leaked == 0


def test_stallo_fra_conferme_si_ripete_da_capo(monkeypatch: pytest.MonkeyPatch) -> None:
    """40P01 fra inserimenti concorrenti: la conferma si ripete; altri errori o troppi stalli passano."""
    from sqlalchemy.exc import DBAPIError

    class Orig(Exception):
        def __init__(self, sqlstate: str) -> None:
            self.sqlstate = sqlstate

    def errore(sqlstate: str) -> DBAPIError:
        return DBAPIError("INSERT", {}, Orig(sqlstate))

    attesa = integrity.Prenotazione(uuid.uuid4(), 1)
    chiamate: list[int] = []

    def sequenza(*esiti: object):  # type: ignore[no-untyped-def]
        async def finta(*_: object) -> integrity.Prenotazione:
            chiamate.append(1)
            esito = esiti[len(chiamate) - 1]
            if isinstance(esito, BaseException):
                raise esito
            assert isinstance(esito, integrity.Prenotazione)
            return esito

        return finta

    args = (None, uuid.uuid4(), uuid.uuid4(), T0, T0 + H)
    monkeypatch.setattr(integrity, "_conferma_una_volta", sequenza(errore("40P01"), errore("40P01"), attesa))
    assert asyncio.run(integrity.conferma(*args)) == attesa  # type: ignore[arg-type]
    assert len(chiamate) == 3

    chiamate.clear()
    monkeypatch.setattr(integrity, "_conferma_una_volta", sequenza(errore("08006")))
    with pytest.raises(DBAPIError):
        asyncio.run(integrity.conferma(*args))  # type: ignore[arg-type]
    assert len(chiamate) == 1

    chiamate.clear()
    stalli = [errore("40P01")] * integrity.TENTATIVI_STALLO
    monkeypatch.setattr(integrity, "_conferma_una_volta", sequenza(*stalli))
    with pytest.raises(DBAPIError):
        asyncio.run(integrity.conferma(*args))  # type: ignore[arg-type]
    assert len(chiamate) == integrity.TENTATIVI_STALLO
