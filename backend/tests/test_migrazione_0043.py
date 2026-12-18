"""Migrazione 0043: passi delle risorse nell'onboarding (DEC-86; REQ-CFG-010).

Provati: i passi `operatori`, `veicoli` e `turni` diventano ammessi, un passo inesistente resta rifiutato,
downgrade fail closed se un onboarding e fermo su un passo nuovo, pulito altrimenti, e nuovo upgrade. Dati
sintetici, ruoli reali."""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, inserisci
from tests.onboarding_ambiente import svuota_onboarding_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_onboarding_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_onboarding_di_prova(schema)


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def crea(dsn: str, tenant: uuid.UUID, attore: uuid.UUID, passo: str) -> None:
    with psycopg.connect(dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        c.execute(
            "INSERT INTO onboarding_progress (tenant_id, current_step, updated_by) VALUES (%s, %s, %s)",
            (tenant, passo, attore),
        )


def test_passi_risorse_ammessi_e_downgrade_fail_closed(schema: str, app_dsn: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    for passo in ("operatori", "veicoli", "turni"):
        az = azienda_nuova(schema)
        crea(app_dsn, az.id, inserisci(schema, az, "direzione", []), passo)
    az = azienda_nuova(schema)
    attore = inserisci(schema, az, "direzione", [])
    with pytest.raises(psycopg.errors.CheckViolation):
        crea(app_dsn, az.id, attore, "inesistente")
    with pytest.raises(Exception, match="downgrade 0043 rifiutato"):
        migrate.run(schema, "downgrade", "0042")
    assert versione(schema) == VERSIONE_TESTA
    svuota_onboarding_di_prova(schema)
    crea(app_dsn, az.id, attore, "sedi")  # un passo di M04 non blocca il ritorno
    migrate.run(schema, "downgrade", "0042")
    assert versione(schema) == "0042"
    with pytest.raises(psycopg.errors.CheckViolation):
        nuova = azienda_nuova(schema)
        crea(app_dsn, nuova.id, inserisci(schema, nuova, "direzione", []), "veicoli")
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
