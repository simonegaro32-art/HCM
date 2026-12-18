"""Migrazione 0037: revisione di accesso dell'azienda sui job, stato `scartato` (issue #102, DEC-77).

Ruoli reali. Provati: colonna e nuovo stato, presa che scarta il job nato prima di una disattivazione
(senza eseguirlo) ed esegue quello nato dopo, job senza revisione (precedenti alla 0037) ancora eseguiti,
downgrade che rende `fallito` il job scartato, nuovo upgrade. Dati sintetici."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from hcm_backend import jobs, migrate
from tests.account_ambiente import azienda_nuova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db


@jobs.registra("prova.revisione_azienda")
def _prova(parametri: dict[str, object]) -> dict[str, object]:
    return {"fatto": 1}


@pytest.fixture
def schema(owner_dsn: str, app_dsn: str) -> Iterator[tuple[str, str]]:
    migrate.run(owner_dsn, "upgrade", "head")
    jobs.configura_worker(app_dsn)
    yield owner_dsn, app_dsn
    with psycopg.connect(owner_dsn) as c:
        for (t,) in c.execute("SELECT id FROM tenant").fetchall():
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(t),))
            c.execute("DELETE FROM tec_job")
    migrate.run(owner_dsn, "downgrade", "base")


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def job(owner: str, tenant: uuid.UUID, con_revisione: bool = True) -> uuid.UUID:
    nuovo = uuid.uuid4()
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        c.execute(
            "INSERT INTO tec_job (id, tenant_id, tipo, priorita, chiave_dedup, tenant_access_revision) "
            "VALUES (%s, %s, 'prova.revisione_azienda', 3, %s, "
            "CASE WHEN %s THEN (SELECT access_revision FROM tenant WHERE id = %s) END)",
            (nuovo, tenant, nuovo.hex, con_revisione, tenant),
        )
    return nuovo


def stato(owner: str, tenant: uuid.UUID, j: uuid.UUID) -> tuple[str, int]:
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        riga = c.execute("SELECT stato, tentativi FROM tec_job WHERE id = %s", (j,)).fetchone()
    assert riga is not None
    return str(riga[0]), int(riga[1])


def cambia_stato(owner: str, tenant: uuid.UUID, nuovo: str) -> None:
    with psycopg.connect(owner) as c:  # il trigger della 0026 incrementa access_revision
        c.execute("UPDATE tenant SET status = %s WHERE id = %s", (nuovo, tenant))


def test_presa_scarta_il_job_nato_prima_della_disattivazione(schema: tuple[str, str]) -> None:
    owner, _ = schema
    assert versione(owner) == VERSIONE_TESTA
    az = azienda_nuova(owner)
    vecchio, legacy = job(owner, az.id), job(owner, az.id, con_revisione=False)
    cambia_stato(owner, az.id, "disattivato")
    assert jobs._esegui(str(az.id), str(vecchio)) == "azienda_non_attiva"
    assert stato(owner, az.id, vecchio) == ("in_coda", 0)
    cambia_stato(owner, az.id, "attivo")
    assert jobs._esegui(str(az.id), str(vecchio)) == "scartato"
    assert stato(owner, az.id, vecchio) == ("scartato", 0)
    assert jobs._esegui(str(az.id), str(vecchio)) == "duplicato"
    nuovo = job(owner, az.id)
    assert jobs._esegui(str(az.id), str(nuovo)) == "completato"
    assert jobs._esegui(str(az.id), str(legacy)) == "completato"  # senza revisione: precedente alla 0037


def test_downgrade_scartato_diventa_fallito_poi_nuovo_upgrade(schema: tuple[str, str]) -> None:
    owner, _ = schema
    az = azienda_nuova(owner)
    vecchio = job(owner, az.id)
    cambia_stato(owner, az.id, "disattivato")
    cambia_stato(owner, az.id, "attivo")
    assert jobs._esegui(str(az.id), str(vecchio)) == "scartato"
    migrate.run(owner, "downgrade", "0036")
    assert versione(owner) == "0036"
    assert stato(owner, az.id, vecchio) == ("fallito", 0)
    with psycopg.connect(owner) as c:
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns WHERE table_name = 'tec_job' "
            "AND column_name = 'tenant_access_revision'"
        ).fetchone() == (0,)
    migrate.run(owner, "upgrade", "head")
    assert versione(owner) == VERSIONE_TESTA
