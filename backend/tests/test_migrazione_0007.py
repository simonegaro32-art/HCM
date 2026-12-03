"""Migrazione 0007: upgrade, downgrade e nuova risalita con dati presenti (W-SEC-002, analisi di rollback).

Il downgrade elimina le quattro tabelle degli account e la funzione del trigger, lasciando intatte le tabelle
di 0006 (sedi e aziende comprese); la risalita riparte da zero. Dati sintetici.
"""

from __future__ import annotations

from collections.abc import Iterator

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, inserisci

pytestmark = pytest.mark.db
NUOVE = ("account", "account_site_scope", "credential", "account_status_event")


@pytest.fixture
def base(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "downgrade", "base")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


def esiste(dsn: str, relazione: str) -> bool:
    with psycopg.connect(dsn) as c:
        return c.execute("SELECT to_regclass(%s) IS NOT NULL", (relazione,)).fetchone() == (True,)


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def test_upgrade_downgrade_e_risalita(base: str) -> None:
    migrate.run(base, "upgrade", "0007")  # non "head": dopo 0007 ci sono migrazioni successive
    assert versione(base) == "0007" and all(esiste(base, t) for t in NUOVE)
    az = azienda_nuova(base)
    inserisci(base, az, "direzione", [az.s1])
    migrate.run(base, "downgrade", "0006")
    assert versione(base) == "0006"
    assert not any(esiste(base, t) for t in NUOVE)
    with psycopg.connect(base) as c:
        assert c.execute("SELECT count(*) FROM pg_proc WHERE proname = 'account_invarianti'").fetchone() == (
            0,
        )
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        assert c.execute("SELECT count(*) FROM site").fetchone() == (2,), "le sedi di 0006 restano"
        assert c.execute("SELECT count(*) FROM tenant").fetchone() == (1,), "le aziende di 0006 restano"
    migrate.run(base, "upgrade", "0007")  # non "head": dopo 0007 ci sono migrazioni successive
    assert versione(base) == "0007"
    with psycopg.connect(base) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        assert c.execute("SELECT count(*) FROM account").fetchone() == (0,), "il rollback elimina gli account"
        assert c.execute("SELECT count(*) FROM site").fetchone() == (2,)
    migrate.run(base, "downgrade", "base")
    assert not esiste(base, "tenant") and not any(esiste(base, t) for t in NUOVE)
