"""Accesso al database coerente (CA-ARC-002-01).

I test marcati `db` richiedono PostgreSQL reale (HCM_PG_APP_DSN): senza DB risultano
SKIPPED = NOT_RUN, mai PASS. Il job CI con PostgreSQL arriva con W-ARC-017.
"""

from __future__ import annotations

import asyncio
import os

import pytest

from hcm_backend import db

DSN = os.environ.get("HCM_PG_APP_DSN")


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
@pytest.mark.skipif(not DSN, reason="HCM_PG_APP_DSN assente: NOT_RUN")
def test_ping_true_on_real_postgres() -> None:
    assert DSN is not None

    async def go() -> bool:
        engine = db.make_engine(DSN)
        try:
            return await db.ping(engine)
        finally:
            await engine.dispose()

    assert asyncio.run(go()) is True
