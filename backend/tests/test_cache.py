"""Cache selettiva (CA-ARC-011-01; HCM-05 ARCH-VAL-016). Dati sintetici: UUID casuali.

Con una disponibilità vecchia in cache dopo una prenotazione concorrente, la conferma usa il database
e il conflitto è impedito; un guasto della cache porta alla fonte, mai a dati non validi.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from hcm_backend import db, integrity, migrate
from hcm_backend.cache import CacheLocale, Evento
from tests.conftest import nuovo_tenant

T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
H = timedelta(hours=1)


class Orologio:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def leggi(cache: CacheLocale, tenant: uuid.UUID, chiave: str, valore: Any) -> Any:
    async def fonte() -> Any:
        return valore

    return asyncio.run(cache.leggi(tenant, "disponibilita", chiave, fonte))


def test_tenants_are_isolated() -> None:
    cache, a, b = CacheLocale(), uuid.uuid4(), uuid.uuid4()
    assert leggi(cache, a, "k", "valore di A") == "valore di A"
    assert leggi(cache, b, "k", "valore di B") == "valore di B"
    assert leggi(cache, a, "k", "ignorato") == "valore di A"


def test_ttl_and_size_are_bounded() -> None:
    orologio = Orologio()
    cache, t = CacheLocale(max_voci=2, ttl_secondi=10, orologio=orologio), uuid.uuid4()
    leggi(cache, t, "a", 1)
    orologio.t = 11
    assert leggi(cache, t, "a", 2) == 2, "voce scaduta servita"
    leggi(cache, t, "b", 1)
    leggi(cache, t, "c", 1)
    assert len(cache) == 2


def test_outbox_events_invalidate_only_that_tenant() -> None:
    cache, a, b = CacheLocale(), uuid.uuid4(), uuid.uuid4()
    leggi(cache, a, "k", "vecchio")
    leggi(cache, b, "k", "di B")
    cache.applica_eventi([Evento(a, "prenotazione.confermata"), Evento(a, "evento.ignoto")])
    assert leggi(cache, a, "k", "nuovo") == "nuovo"
    assert leggi(cache, b, "k", "ignorato") == "di B"


class CacheGuasta(CacheLocale):
    def _get(self, chiave: Any) -> tuple[bool, Any]:
        raise ConnectionError("cache non disponibile")

    def _set(self, chiave: Any, valore: Any) -> None:
        raise ConnectionError("cache non disponibile")


def test_cache_failure_falls_back_to_source() -> None:
    assert leggi(CacheGuasta(), uuid.uuid4(), "k", "dalla fonte") == "dalla fonte"


@pytest.fixture(scope="module")
def migrated(owner_dsn: str, app_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield app_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.mark.db
def test_stale_cache_does_not_allow_conflicting_confirmation(migrated: str) -> None:
    """ARCH-VAL-016: cache dice 'libera', il DB sa che non lo è più; la conferma viene respinta."""
    tenant, risorsa = nuovo_tenant(), uuid.uuid4()

    async def scenario(cache: CacheLocale) -> None:
        engine = db.make_engine(migrated)
        try:

            async def disponibile() -> bool:
                return await integrity.risorsa_libera(engine, tenant, risorsa, T0, T0 + H)

            assert await cache.leggi(tenant, "disponibilita", (risorsa, T0), disponibile) is True
            await integrity.conferma(engine, tenant, risorsa, T0 + H / 2, T0 + 2 * H)  # concorrente
            # La cache non ha ancora ricevuto l'evento: è obsoleta.
            assert await cache.leggi(tenant, "disponibilita", (risorsa, T0), disponibile) is True
            with pytest.raises(integrity.Conflitto):
                await integrity.conferma(engine, tenant, risorsa, T0, T0 + H)
            # L'evento dell'outbox arriva: la lettura successiva torna al database.
            cache.applica_eventi([Evento(tenant, "prenotazione.confermata")])
            assert await cache.leggi(tenant, "disponibilita", (risorsa, T0), disponibile) is False
            # Con la cache guasta la lettura viene dal database, mai da un valore vecchio.
            assert await CacheGuasta().leggi(tenant, "disponibilita", (risorsa, T0), disponibile) is False
        finally:
            await engine.dispose()

    asyncio.run(scenario(CacheLocale()))
