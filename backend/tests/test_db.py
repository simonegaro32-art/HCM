"""Accesso al database coerente (CA-ARC-002-01).

I test marcati `db` usano PostgreSQL reale tramite la fixture `app_dsn` (tests/conftest.py).
"""

from __future__ import annotations

import asyncio

import pytest

from hcm_backend import db


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("postgresql://u@h:5432/d", "postgresql+psycopg://u@h:5432/d"),
        ("postgres://u@h/d", "postgresql+psycopg://u@h/d"),
        ("postgresql+psycopg://u@h/d", "postgresql+psycopg://u@h/d"),
    ],
)
def test_async_url(url: str, expected: str) -> None:
    assert db.async_url(url) == expected


def test_non_postgres_refused() -> None:
    with pytest.raises(ValueError, match="PostgreSQL"):
        db.async_url("sqlite:///x.db")


def test_ping_false_when_unreachable() -> None:
    async def go() -> bool:
        engine = db.make_engine("postgresql://hcm_app@127.0.0.1:1/hcm")
        try:
            return await db.ping(engine)
        finally:
            await engine.dispose()

    assert asyncio.run(go()) is False


@pytest.mark.db
def test_ping_true_on_real_postgres(app_dsn: str) -> None:
    async def go() -> bool:
        engine = db.make_engine(app_dsn)
        try:
            return await db.ping(engine)
        finally:
            await engine.dispose()

    assert asyncio.run(go()) is True
