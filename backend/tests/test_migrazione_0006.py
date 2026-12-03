"""Migrazione 0006: upgrade, downgrade e riesecuzione con dati presenti (W-ARC-005, analisi di rollback).

Prova che il downgrade ripristina la struttura di 0005 senza perdere le righe delle tabelle `tec_*`,
che la migrazione fallisce chiusa (e senza lasciare nulla a metà) se esistono tenant_id orfani, e che
dopo la pulizia riparte. Dati sintetici.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from hcm_backend import migrate
from tests.conftest import nuovo_tenant

pytestmark = pytest.mark.db
SENZA_FORCE = "SELECT X FROM pg_class WHERE relname ~ '^tec_' AND relkind = 'r' AND NOT relforcerowsecurity"


@pytest.fixture
def base(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "downgrade", "base")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def esiste(dsn: str, relazione: str) -> bool:
    with psycopg.connect(dsn) as c:
        return c.execute("SELECT to_regclass(%s) IS NOT NULL", (relazione,)).fetchone() == (True,)


def test_downgrade_conserva_i_dati_e_ripristina_la_struttura(base: str) -> None:
    migrate.run(base, "upgrade", "head")
    tenant, allegato = nuovo_tenant(), uuid.uuid4()
    with psycopg.connect(base) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        c.execute(
            "INSERT INTO tec_allegato (id, tenant_id, tipo_mime, dimensione, sha256) "
            "VALUES (%s, %s, 'text/plain', 1, 'x')",
            (allegato, tenant),
        )
        c.execute(
            "INSERT INTO tec_indice_allegato (allegato_id, tenant_id, testo) VALUES (%s, %s, 'sintetico')",
            (allegato, tenant),
        )
    migrate.run(base, "downgrade", "0005")
    assert versione(base) == "0005"
    assert not esiste(base, "tenant") and not esiste(base, "site")
    with psycopg.connect(base) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        assert c.execute("SELECT count(*) FROM tec_indice_allegato").fetchone() == (1,), "dati conservati"
        fk = c.execute(
            "SELECT conname FROM pg_constraint "
            "WHERE conrelid = 'tec_indice_allegato'::regclass AND contype = 'f'"
        ).fetchall()
        assert fk == [("tec_indice_allegato_allegato_id_fkey",)], "FK semplice di 0004 ripristinata"
        assert c.execute(
            "SELECT count(*) FROM pg_constraint "
            "WHERE conname LIKE '%tenant_fk' OR conname = 'tec_allegato_tenant_id_id_key'"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT has_table_privilege('hcm_maintenance', 'tec_outbox', 'SELECT')"
        ).fetchone() == (False,)
    # Con dati orfani (il registro non esiste più) la risalita fallisce chiusa e non lascia nulla a metà.
    with pytest.raises(Exception, match=r"(?i)violates foreign key|foreign key"):
        migrate.run(base, "upgrade", "head")
    assert versione(base) == "0005"
    assert not esiste(base, "tenant") and not esiste(base, "site")
    with psycopg.connect(base) as c:  # la migrazione fallita non lascia FORCE tolto (transazione annullata)
        senza_force = c.execute(SENZA_FORCE.replace("X", "relname")).fetchall()
        assert senza_force == []
    with psycopg.connect(base) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        c.execute("DELETE FROM tec_allegato WHERE tenant_id = %s", (tenant,))  # cascata sull'indice
        c.commit()
    migrate.run(base, "upgrade", "head")
    assert versione(base) == "0006"
    with psycopg.connect(base) as c:
        assert c.execute(SENZA_FORCE.replace("X", "count(*)")).fetchone() == (0,)
