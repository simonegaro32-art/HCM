"""Migrazione 0038: lotti e righe dell'import dei turni da Excel (W-STA-003; REQ-STA-003, REQ-STA-015,
HCM-07:127-128, DEC-78).

Ruoli reali. Provati: RLS FORCE con policy unica USING e WITH CHECK, FK composte (nessun legame fra aziende),
privilegi minimi a colonne, lotto che nasce in anteprima e cambia stato una volta sola (conferma con istante
del database, mai con errori), righe solo con il loro lotto e cancellabili solo fuori dall'anteprima,
revisione `import` ammessa solo con la conferma del suo lotto nella stessa transazione (stessa sede, giorno
nel periodo), nessun DELETE dei lotti, downgrade fail closed con righe e pulito senza. Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = ("shift_import_batch", "shift_import_row")
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
IMPRONTA = "a" * 64
LOTTO = (
    "INSERT INTO shift_import_batch (tenant_id, site_id, coverage_start, coverage_end, content_digest, "
    "base_digest, row_count, error_count, created_by) VALUES (%s, %s, '2030-01-07', '2030-01-13', %s, %s, "
    "%s, %s, %s) RETURNING id"
)
RIGA = (
    "INSERT INTO shift_import_row (tenant_id, batch_id, row_no, operator_id, service_date, kind, start_local, "
    "end_local, error_codes) VALUES (%s, %s, %s, %s, '2030-01-08', 'lavoro', '08:00', '12:00', %s)"
)
REVISIONE = (
    "INSERT INTO shift_revision (tenant_id, site_id, operator_id, service_date, revision_no, source_kind, "
    "import_batch_id, created_by) VALUES (%s, %s, %s, %s, 1, 'import', %s, %s) RETURNING id"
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


def come(dsn: str, tenant: uuid.UUID | None) -> psycopg.Connection[Any]:
    c = psycopg.connect(dsn)
    if tenant is not None:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(tenant),))
        c.commit()
    return c


def base(schema: str, app_dsn: str) -> tuple[Azienda, uuid.UUID, uuid.UUID]:
    az = azienda_nuova(schema)
    attore = inserisci(schema, az, "direzione", [az.s1])
    operatore = inserisci_operatore(app_dsn, az.id, az.s1, f"M{uuid.uuid4().hex[:6]}")
    return az, attore, operatore


def lotto(
    c: psycopg.Connection[Any], az: Azienda, attore: uuid.UUID, righe: int = 1, errori: int = 0
) -> uuid.UUID:
    riga = c.execute(LOTTO, (az.id, az.s1, IMPRONTA, IMPRONTA, righe, errori, attore)).fetchone()
    assert riga is not None
    return uuid.UUID(str(riga[0]))


def test_schema_rls_force_policy_unica_e_privilegi_minimi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s::regclass",
                (f"public.{tabella}",),
            ).fetchone() == (True, True)
            assert c.execute(
                "SELECT count(*), bool_and(qual IS NOT NULL AND with_check IS NOT NULL) FROM pg_policies "
                "WHERE tablename = %s",
                (tabella,),
            ).fetchone() == (1, True)
            for priv in ("TRUNCATE", "REFERENCES", "TRIGGER"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
                ).fetchone() == (False,)
            for ruolo in ALTRI_RUOLI:
                for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, priv)
                    ).fetchone() == (False,)
        assert c.execute(
            "SELECT has_table_privilege('hcm_runtime', 'shift_import_batch', 'DELETE')"
        ).fetchone() == (False,)
        assert c.execute(
            "SELECT has_table_privilege('hcm_runtime', 'shift_import_row', 'DELETE')"
        ).fetchone() == (True,)
        modificabili = {
            "shift_import_batch": {"status", "confirmed_by", "confirmed_at"},
            "shift_import_row": set(),
        }
        inseribili = {
            "shift_import_batch": {
                "tenant_id", "site_id", "coverage_start", "coverage_end", "content_digest", "base_digest",
                "row_count", "error_count", "created_by",
                "mapping_id", "mapping_version",  # aggiunte da 0039 (W-CFG-008)
            },
            "shift_import_row": {
                "tenant_id", "batch_id", "row_no", "operator_id", "service_date", "kind", "start_local",
                "end_local", "error_codes",
                "sheet_row", "sheet_col",  # aggiunte da 0039 (W-CFG-008)
            },
        }  # fmt: skip
        for tabella in TABELLE:
            for (colonna,) in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabella,)
            ).fetchall():
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, 'INSERT')", (tabella, colonna)
                ).fetchone() == (colonna in inseribili[tabella],), colonna
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, 'UPDATE')", (tabella, colonna)
                ).fetchone() == (colonna in modificabili[tabella],), colonna


def test_rls_cross_tenant_e_fk_composte(schema: str, app_dsn: str) -> None:
    az, attore, operatore = base(schema, app_dsn)
    altra, attore2, _ = base(schema, app_dsn)
    with come(app_dsn, az.id) as c:
        b = lotto(c, az, attore)
        c.execute(RIGA, (az.id, b, 2, operatore, []))
        c.commit()
    with come(app_dsn, altra.id) as c:
        assert c.execute("SELECT count(*) FROM shift_import_batch").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM shift_import_row").fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            lotto(c, az, attore)
        c.rollback()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # sede di un'altra azienda
            c.execute(LOTTO, (altra.id, az.s1, IMPRONTA, IMPRONTA, 1, 0, attore2))
        c.rollback()
        b2 = lotto(c, altra, attore2)
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # operatore di un'altra azienda
            c.execute(RIGA, (altra.id, b2, 2, operatore, []))
        c.rollback()
    with come(app_dsn, None) as c:
        assert c.execute("SELECT count(*) FROM shift_import_batch").fetchone() == (0,)


def test_lotto_transizioni_righe_e_revisioni_import(schema: str, app_dsn: str) -> None:
    az, attore, operatore = base(schema, app_dsn)
    with come(app_dsn, az.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation):  # mai piu errori che righe; periodo > 62 giorni
            lotto(c, az, attore, righe=1, errori=2)
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # riga valida incompleta
            b = lotto(c, az, attore)
            c.execute(
                "INSERT INTO shift_import_row (tenant_id, batch_id, row_no, error_codes) VALUES (%s, %s, 2, '{}')",
                (az.id, b),
            )
        c.rollback()
        b = lotto(c, az, attore)
        c.execute(RIGA, (az.id, b, 2, operatore, []))
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):  # righe solo nella transazione del lotto
            c.execute(RIGA, (az.id, b, 3, operatore, []))
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # anteprima aperta: righe non cancellabili
            c.execute("DELETE FROM shift_import_row WHERE batch_id = %s", (b,))
        c.rollback()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # nessun UPDATE delle righe
            c.execute("UPDATE shift_import_row SET row_no = 9")
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # revisione import con lotto non confermato
            c.execute(REVISIONE, (az.id, az.s1, operatore, "2030-01-08", b, attore))
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # conferma senza chi conferma
            c.execute("UPDATE shift_import_batch SET status = 'confermato' WHERE id = %s", (b,))
        c.rollback()
        c.execute(
            "UPDATE shift_import_batch SET status = 'confermato', confirmed_by = %s, confirmed_at = '2000-01-01' WHERE id = %s",
            (attore, b),
        )
        with pytest.raises(psycopg.errors.CheckViolation):  # giorno fuori dal periodo del lotto
            c.execute(REVISIONE, (az.id, az.s1, operatore, "2030-01-20", b, attore))
        c.rollback()
        c.execute(
            "UPDATE shift_import_batch SET status = 'confermato', confirmed_by = %s WHERE id = %s",
            (attore, b),
        )
        c.execute(REVISIONE, (az.id, az.s1, operatore, "2030-01-08", b, attore))
        c.execute("DELETE FROM shift_import_row WHERE batch_id = %s", (b,))
        c.commit()
        assert c.execute(
            "SELECT status, confirmed_at > '2001-01-01' FROM shift_import_batch WHERE id = %s", (b,)
        ).fetchone() == ("confermato", True)  # l'istante lo fissa il database
        with pytest.raises(psycopg.errors.CheckViolation):  # gia confermato: di sola lettura
            c.execute(
                "UPDATE shift_import_batch SET status = 'superato', confirmed_by = NULL WHERE id = %s", (b,)
            )
        c.rollback()
        altro = inserisci_operatore(app_dsn, az.id, az.s1, "M9Z")
        with pytest.raises(psycopg.errors.CheckViolation):  # conferma di un'altra transazione: non vale
            c.execute(REVISIONE, (az.id, az.s1, altro, "2030-01-09", b, attore))
        c.rollback()
        e = lotto(c, az, attore, righe=1, errori=1)
        c.execute(RIGA, (az.id, e, 2, None, ["operatore_sconosciuto"]))
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):  # con errori non si conferma
            c.execute(
                "UPDATE shift_import_batch SET status = 'confermato', confirmed_by = %s WHERE id = %s",
                (attore, e),
            )
        c.rollback()
        c.execute("UPDATE shift_import_batch SET status = 'superato' WHERE id = %s", (e,))
        c.execute("DELETE FROM shift_import_row WHERE batch_id = %s", (e,))
        c.commit()
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("DELETE FROM shift_import_batch")
        c.rollback()
    with psycopg.connect(schema) as p:  # anche il proprietario: i lotti non si cancellano
        p.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            p.execute("DELETE FROM shift_import_batch WHERE id = %s", (e,))


def test_downgrade_rifiutato_con_righe_poi_pulito_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    az, attore, _ = base(schema, app_dsn)
    with come(app_dsn, az.id) as c:
        lotto(c, az, attore, righe=0)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0038 rifiutato"):
        migrate.run(schema, "downgrade", "0037")
    assert versione(schema) == VERSIONE_TESTA
    svuota_operatori_di_prova(schema)
    migrate.run(schema, "downgrade", "0037")
    assert versione(schema) == "0037"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname IN "
            "('shift_import_batch_invarianti', 'shift_import_row_invarianti', 'shift_revision_import')"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_constraint WHERE conname = 'shift_revision_import_batch_fk'"
        ).fetchone() == (0,)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
