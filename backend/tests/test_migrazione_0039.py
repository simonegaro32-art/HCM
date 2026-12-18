"""Migrazione 0039: formati Excel propri versionati (W-CFG-008; REQ-CFG-008, DEC-79).

Ruoli reali. Provati: RLS FORCE con policy unica, privilegi minimi a colonne, nome unico senza distinzione di
maiuscole, versioni di sola lettura, versione corrente che cresce di 1 e deve esistere, lotto legato a una
versione esistente (entrambi i campi o nessuno) e immutabile, isolamento fra aziende, downgrade fail closed.
Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = ("shift_import_mapping", "shift_import_mapping_version")
DEF = json.dumps(
    {"layout": "righe", "first_data_row": 2, "operator_code": "A", "date": "B", "start": "C", "end": "D"}
)
FORMATO = "INSERT INTO shift_import_mapping (tenant_id, name, created_by) VALUES (%s, %s, %s) RETURNING id"
VERSIONE = (
    "INSERT INTO shift_import_mapping_version (tenant_id, mapping_id, version, layout, definition, created_by) "
    "VALUES (%s, %s, %s, 'righe', %s::jsonb, %s)"
)
LOTTO = (
    "INSERT INTO shift_import_batch (tenant_id, site_id, coverage_start, coverage_end, content_digest, base_digest, "
    "row_count, error_count, created_by, mapping_id, mapping_version) VALUES (%s, %s, '2030-01-07', '2030-01-13', "
    "%s, %s, 0, 0, %s, %s, %s) RETURNING id"
)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_operatori_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_operatori_di_prova(schema)


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def come(dsn: str, tenant: uuid.UUID) -> psycopg.Connection[Any]:
    c = psycopg.connect(dsn)
    c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(tenant),))
    c.commit()
    return c


def formato(c: psycopg.Connection[Any], az: Azienda, attore: uuid.UUID, nome: str = "Formato A") -> uuid.UUID:
    riga = c.execute(FORMATO, (az.id, nome, attore)).fetchone()
    assert riga is not None
    c.execute(VERSIONE, (az.id, riga[0], 1, DEF, attore))
    return uuid.UUID(str(riga[0]))


def test_schema_rls_e_privilegi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s::regclass",
                (f"public.{tabella}",),
            ).fetchone() == (True, True)
            assert c.execute(
                "SELECT count(*) FROM pg_policies WHERE tablename = %s", (tabella,)
            ).fetchone() == (1,)
            for priv in ("DELETE", "TRUNCATE"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
                ).fetchone() == (False,)
            for ruolo in ("hcm_maintenance", "hcm_retention", "hcm_platform"):
                assert c.execute(
                    "SELECT has_table_privilege(%s, %s, 'SELECT')", (ruolo, tabella)
                ).fetchone() == (False,)
        modificabili = {"name", "active", "current_version"}
        for (colonna,) in c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = 'shift_import_mapping'"
        ).fetchall():
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'shift_import_mapping', %s, 'UPDATE')", (colonna,)
            ).fetchone() == (colonna in modificabili,), colonna
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'shift_import_mapping', %s, 'INSERT')", (colonna,)
            ).fetchone() == (colonna in {"tenant_id", "name", "created_by"},), colonna
        assert c.execute(
            "SELECT has_table_privilege('hcm_runtime', 'shift_import_mapping_version', 'UPDATE')"
        ).fetchone() == (False,)


def test_versioni_nome_unico_lotto_e_isolamento(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    attore = inserisci(schema, az, "direzione", [az.s1])
    altra = azienda_nuova(schema)
    with come(app_dsn, az.id) as c:
        f = formato(c, az, attore)
        c.commit()
        with pytest.raises(psycopg.errors.UniqueViolation):
            formato(c, az, attore, "formato a")
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # versione corrente inesistente
            c.execute("UPDATE shift_import_mapping SET current_version = 2 WHERE id = %s", (f,))
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # salto di versione
            c.execute(VERSIONE, (az.id, f, 3, DEF, attore))
        c.rollback()
        c.execute(FORMATO, (az.id, "Senza versione", attore))
        with pytest.raises(psycopg.errors.CheckViolation):  # formato senza la sua versione 1 (al commit)
            c.commit()
        c.rollback()
        assert c.execute("SELECT revision FROM shift_import_mapping WHERE id = %s", (f,)).fetchone() == (1,)
        with pytest.raises(psycopg.errors.CheckViolation):  # layout diverso da quello della definizione
            c.execute(VERSIONE.replace("'righe'", "'calendario'"), (az.id, f, 2, DEF, attore))
        c.rollback()
        c.execute(VERSIONE, (az.id, f, 2, DEF, attore))
        c.execute(
            "UPDATE shift_import_mapping SET current_version = 2, name = 'Formato B' WHERE id = %s", (f,)
        )
        c.execute("UPDATE shift_import_mapping SET name = 'Formato C' WHERE id = %s", (f,))
        assert c.execute("SELECT revision FROM shift_import_mapping WHERE id = %s", (f,)).fetchone() == (3,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # versioni di sola lettura
            c.execute("UPDATE shift_import_mapping_version SET definition = '{}' WHERE mapping_id = %s", (f,))
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # formato senza versione
            c.execute(LOTTO, (az.id, az.s1, "a" * 64, "a" * 64, attore, f, None))
        c.rollback()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # versione inesistente
            c.execute(LOTTO, (az.id, az.s1, "a" * 64, "a" * 64, attore, f, 9))
        c.rollback()
        lotto = c.execute(LOTTO, (az.id, az.s1, "a" * 64, "a" * 64, attore, f, 1)).fetchone()
        assert lotto is not None
        c.commit()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # il formato del lotto non cambia
            c.execute("UPDATE shift_import_batch SET mapping_version = 1 WHERE id = %s", (lotto[0],))
        c.rollback()
    altro = inserisci(schema, altra, "direzione", [altra.s1])
    with come(app_dsn, altra.id) as c:
        assert c.execute("SELECT count(*) FROM shift_import_mapping").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM shift_import_mapping_version").fetchone() == (0,)
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # versione per il formato di un'altra azienda
            c.execute(VERSIONE, (altra.id, f, 1, DEF, altro))
        c.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # riga con l'azienda altrui (WITH CHECK)
            c.execute(VERSIONE, (az.id, f, 1, DEF, altro))
        c.rollback()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # lotto legato al formato di un'altra azienda
            c.execute(LOTTO, (altra.id, altra.s1, "a" * 64, "a" * 64, altro, f, 1))
        c.rollback()
    with psycopg.connect(schema) as p:  # anche il proprietario: versioni e formati non si cancellano
        p.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            p.execute("DELETE FROM shift_import_mapping_version")
        p.rollback()
        p.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):
            p.execute("UPDATE shift_import_batch SET mapping_version = 2 WHERE id = %s", (lotto[0],))


def test_downgrade_rifiutato_con_formati_poi_pulito(schema: str) -> None:
    az = azienda_nuova(schema)
    attore = inserisci(schema, az, "direzione", [az.s1])
    with come(schema, az.id) as c:
        formato(c, az, attore)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0039 rifiutato"):
        migrate.run(schema, "downgrade", "0038")
    assert versione(schema) == VERSIONE_TESTA
    svuota_operatori_di_prova(schema)
    migrate.run(schema, "downgrade", "0038")
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns WHERE table_name = 'shift_import_batch' AND column_name = 'mapping_id'"
        ).fetchone() == (0,)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
