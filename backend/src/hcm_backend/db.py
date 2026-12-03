"""Accesso a PostgreSQL con SQLAlchemy asincrono e psycopg 3 (HCM-05 §4).

Il backend è l'unico punto di accesso al database; le regole di tenant arrivano con M03 (RLS).
"""

from __future__ import annotations

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine


def async_url(url: str) -> str:
    """Normalizza un DSN PostgreSQL sul driver psycopg asincrono di SQLAlchemy."""
    for prefix in ("postgresql+psycopg://", "postgresql://", "postgres://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix) :]
    raise ValueError("DSN non PostgreSQL")


def sync_url(url: str) -> str:
    """Stesso DSN per il driver psycopg sincrono (migrazioni): psycopg 3 serve entrambi i modi."""
    return async_url(url)


def make_engine(url: str) -> AsyncEngine:
    return create_async_engine(
        async_url(url), pool_pre_ping=True, pool_size=5, max_overflow=5, hide_parameters=True
    )


async def ping(engine: AsyncEngine) -> bool:
    """True se il database risponde a una query banale; nessun dettaglio dell'errore verso l'esterno."""
    try:
        async with engine.connect() as conn:
            value: object = await conn.scalar(text("select 1"))
            return value == 1
    except Exception:
        return False
