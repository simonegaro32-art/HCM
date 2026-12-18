"""Migrazione 0030: onboarding guidato dell'azienda (W-CFG-010; REQ-CFG-010).

Ruoli reali (proprietario, runtime, manutenzione, conservazione, piattaforma). Provati: RLS FORCE con policy
unica USING e WITH CHECK (positivo e negativo cross-tenant col ruolo applicativo, contesto assente = nessuna
riga), passi ammessi, CHECK di coerenza (completamento solo dopo la conferma dei parametri), date e versione
dal database, conferma dei parametri non annullabile, riga congelata dopo il completamento, FK composte,
inventario dei privilegi minimi (nessun DELETE), downgrade fail closed con righe e pulito senza, nuovo
upgrade. Dati sintetici.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.onboarding_ambiente import svuota_onboarding_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLA = "onboarding_progress"
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")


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


def come(dsn: str, tenant: uuid.UUID | None) -> psycopg.Connection[Any]:
    c = psycopg.connect(dsn)
    if tenant is not None:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(tenant),))
    return c


def crea(dsn: str, az: Azienda, attore: uuid.UUID, passo: str = "azienda", conferma: bool = False) -> None:
    with come(dsn, az.id) as c:
        c.execute(
            "INSERT INTO onboarding_progress (tenant_id, current_step, parameters_confirmed_by, updated_by) "
            "VALUES (%s, %s, %s, %s)",
            (az.id, passo, attore if conferma else None, attore),
        )
        c.commit()


def stato(dsn: str, az: Azienda) -> tuple[Any, ...]:
    with come(dsn, az.id) as c:
        riga = c.execute(
            "SELECT current_step, parameters_confirmed_at IS NOT NULL, completed_at IS NOT NULL, version "
            "FROM onboarding_progress"
        ).fetchone()
    assert riga is not None
    return tuple(riga)


def test_schema_dopo_la_0030_rls_force_e_una_policy_con_using_e_with_check(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'public.onboarding_progress'::regclass"
        ).fetchone() == (True, True)
        policy = c.execute(
            "SELECT polname, polcmd, pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) "
            "FROM pg_policy WHERE polrelid = 'public.onboarding_progress'::regclass"
        ).fetchall()
        assert [(p[0], p[1]) for p in policy] == [("onboarding_progress_tenant", "*")]
        assert all("hcm.tenant_id" in p[2] and "hcm.tenant_id" in p[3] for p in policy)


def test_inventario_privilegi_runtime_a_colonne_nessuno_per_gli_altri_ruoli(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER", "UPDATE", "INSERT"):
            assert c.execute(
                "SELECT has_table_privilege('hcm_runtime', %s, %s)", (TABELLA, priv)
            ).fetchone() == (False,), priv  # INSERT e UPDATE solo a colonne
        lettura = c.execute("SELECT has_table_privilege('hcm_runtime', %s, 'SELECT')", (TABELLA,))
        assert lettura.fetchone() == (True,)
        for colonna in ("version", "parameters_confirmed_at", "completed_at", "updated_at", "created_at"):
            for priv in ("INSERT", "UPDATE"):
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, %s)", (TABELLA, colonna, priv)
                ).fetchone() == (False,), (colonna, priv)
        assert c.execute(
            "SELECT has_column_privilege('hcm_runtime', %s, 'tenant_id', 'UPDATE')", (TABELLA,)
        ).fetchone() == (False,)
        assert c.execute(  # una riga non nasce gia completata
            "SELECT has_column_privilege('hcm_runtime', %s, 'completed_by', 'INSERT')", (TABELLA,)
        ).fetchone() == (False,)
        for ruolo in ALTRI_RUOLI:
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert c.execute(
                    "SELECT has_table_privilege(%s, %s, %s)", (ruolo, TABELLA, priv)
                ).fetchone() == (False,), (ruolo, priv)


def test_rls_isolamento_col_ruolo_applicativo(schema: str, app_dsn: str) -> None:
    az, altra = azienda_nuova(schema), azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    crea(app_dsn, az, d)
    with come(app_dsn, altra.id) as c:
        assert c.execute("SELECT count(*) FROM onboarding_progress").fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # WITH CHECK: riga di un'altra azienda
            c.execute(
                "INSERT INTO onboarding_progress (tenant_id, current_step, updated_by) "
                "VALUES (%s, 'sedi', %s)",
                (az.id, d),
            )
    with come(app_dsn, None) as c:
        assert c.execute("SELECT count(*) FROM onboarding_progress").fetchone() == (0,)
    with come(app_dsn, az.id) as c:
        assert c.execute("SELECT count(*) FROM onboarding_progress").fetchone() == (1,)


def test_fk_composta_nessun_attore_di_unaltra_azienda(schema: str, app_dsn: str) -> None:
    az, altra = azienda_nuova(schema), azienda_nuova(schema)
    estraneo = inserisci(schema, altra, "direzione", [altra.s1])
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        crea(app_dsn, az, estraneo)


def test_passi_e_coerenza(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    for passo in ("fine", "", "inesistente"):  # operatori, veicoli e turni ammessi dalla 0043 (DEC-86)
        with pytest.raises(psycopg.errors.CheckViolation):
            crea(app_dsn, az, d, passo)
    with come(schema, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(  # completato senza parametri confermati (anche il proprietario)
            "INSERT INTO onboarding_progress (tenant_id, current_step, completed_by, updated_by) "
            "VALUES (%s, 'verifica', %s, %s)",
            (az.id, d, d),
        )
    crea(app_dsn, az, d)
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE onboarding_progress SET completed_by = %s", (d,))  # senza conferma


def test_date_e_versione_dal_database_conferma_non_annullabile_e_riga_congelata(
    schema: str, app_dsn: str
) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    crea(app_dsn, az, d, "sedi")
    assert stato(app_dsn, az) == ("sedi", False, False, 1)
    with come(app_dsn, az.id) as c:
        c.execute("UPDATE onboarding_progress SET current_step = 'parametri', updated_by = %s", (d,))
        c.execute("UPDATE onboarding_progress SET parameters_confirmed_by = %s", (d,))
        c.commit()
    assert stato(app_dsn, az) == ("parametri", True, False, 3)
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE onboarding_progress SET parameters_confirmed_by = NULL")
    with come(app_dsn, az.id) as c:
        c.execute("UPDATE onboarding_progress SET completed_by = %s", (d,))
        c.commit()
    assert stato(app_dsn, az) == ("parametri", True, True, 4)
    for istruzione in (
        "UPDATE onboarding_progress SET current_step = 'sedi'",
        "UPDATE onboarding_progress SET completed_by = NULL",
    ):
        with come(schema, az.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(istruzione)  # anche il proprietario: la riga completata e congelata
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("DELETE FROM onboarding_progress")
    assert stato(app_dsn, az) == ("parametri", True, True, 4)


def test_downgrade_rifiutato_con_righe_poi_pulito_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    crea(app_dsn, az, d)
    with pytest.raises(Exception, match="downgrade 0030 rifiutato"):
        migrate.run(schema, "downgrade", "0029")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    svuota_onboarding_di_prova(schema)
    migrate.run(schema, "downgrade", "0029")
    assert versione(schema) == "0029"
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass('onboarding_progress')").fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = 'onboarding_progress_invarianti'"
        ).fetchone() == (0,)
        assert c.execute("SELECT to_regclass('tenant_branding')").fetchone() != (None,)  # la 0029 resta
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
