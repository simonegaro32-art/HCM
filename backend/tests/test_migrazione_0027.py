"""Migrazione 0027: parametri di azienda e sede, versione delle sedi (W-CFG-002; REQ-CFG-002).

Ruoli reali (proprietario, runtime, manutenzione, conservazione). Provati: forma dello schema, RLS FORCE con
policy unica USING e WITH CHECK (positivo e negativo cross-tenant col ruolo applicativo), sola aggiunta per
chiunque (UPDATE, DELETE, TRUNCATE anche del proprietario), privilegi minimi (`created_at` non scrivibile dal
runtime), continuita delle revisioni e reset solo con un override attivo, FK composte verso `site` e
`account`, `site.version` e codice sede immutabile, downgrade fail closed con revisioni e pulito senza, nuovo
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
from tests.parametri_ambiente import svuota_parametri_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
INSERISCI = (
    "INSERT INTO parameter_revision (tenant_id, site_id, parameter_key, definition_version, value, "
    "reset_to_inherited, revision_no, actor_account_id) VALUES (%s, %s, %s, 1, %s::jsonb, %s, %s, %s)"
)
CHIAVE = "travel_buffer_percent"


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_parametri_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_parametri_di_prova(schema)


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


def scrivi(
    dsn: str,
    az: Azienda,
    attore: uuid.UUID,
    n: int = 1,
    valore: str | None = "10",
    sede: uuid.UUID | None = None,
    reset: bool = False,
    chiave: str = CHIAVE,
) -> None:
    with come(dsn, az.id) as c:
        c.execute(INSERISCI, (az.id, sede, chiave, valore, reset, n, attore))
        c.commit()


def test_schema_dopo_la_0027(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        colonne = {
            r[0]: (r[1], r[2])
            for r in c.execute(
                "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
                "WHERE table_name = 'parameter_revision'"
            )
        }
        assert colonne["tenant_id"] == ("uuid", "NO") and colonne["site_id"] == ("uuid", "YES")
        assert colonne["value"] == ("jsonb", "YES") and colonne["revision_no"] == ("integer", "NO")
        assert colonne["created_at"] == ("timestamp with time zone", "NO")
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class "
            "WHERE oid = 'public.parameter_revision'::regclass"
        ).fetchone() == (True, True)
        policy = c.execute(
            "SELECT polname, polcmd, pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) "
            "FROM pg_policy WHERE polrelid = 'public.parameter_revision'::regclass"
        ).fetchall()
        assert [(p[0], p[1]) for p in policy] == [("parameter_revision_tenant", "*")]
        assert all("hcm.tenant_id" in p[2] and "hcm.tenant_id" in p[3] for p in policy)
        assert c.execute(
            "SELECT data_type, column_default FROM information_schema.columns "
            "WHERE table_name = 'site' AND column_name = 'version'"
        ).fetchone() == ("bigint", "1")
        # nessuna tabella `parameter_definition`: la definizione e nel codice (HCM-07 r.68)
        assert c.execute("SELECT to_regclass('parameter_definition')").fetchone() == (None,)


def test_privilegi_minimi_runtime_select_e_insert_a_colonne_nessuno_per_gli_altri(
    schema: str, app_dsn: str
) -> None:
    with psycopg.connect(schema) as c:
        for priv in ("UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
            assert c.execute(
                "SELECT has_table_privilege('hcm_runtime', 'parameter_revision', %s)", (priv,)
            ).fetchone() == (False,), priv
        assert c.execute(
            "SELECT has_table_privilege('hcm_runtime', 'parameter_revision', 'SELECT')"
        ).fetchone() == (True,)
        for colonna, atteso in (
            ("created_at", False),
            ("id", False),
            ("value", True),
            ("revision_no", True),
            ("tenant_id", True),
        ):
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'parameter_revision', %s, 'INSERT')", (colonna,)
            ).fetchone() == (atteso,), colonna
        for ruolo in ("hcm_maintenance", "hcm_retention", "hcm_platform"):
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert c.execute(
                    "SELECT has_table_privilege(%s, 'parameter_revision', %s)", (ruolo, priv)
                ).fetchone() == (False,), (ruolo, priv)
    # il ruolo reale non puo scegliere l'istante
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO parameter_revision (tenant_id, parameter_key, definition_version, value, "
            "revision_no, actor_account_id, created_at) VALUES (%s, %s, 1, '1', 1, %s, now())",
            (az.id, CHIAVE, d),
        )


def test_rls_cross_tenant_con_il_ruolo_applicativo_positivo_e_negativo(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    scrivi(app_dsn, a, da)  # positivo: il runtime scrive nella propria azienda
    scrivi(app_dsn, b, db_, valore="12")
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT value FROM parameter_revision").fetchall() == [
            (10,)
        ]  # solo la propria azienda
    # contesto assente: fail closed (nessuna riga, nessuna scrittura)
    with come(app_dsn, None) as c:
        assert c.execute("SELECT count(*) FROM parameter_revision").fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(INSERISCI, (a.id, None, CHIAVE, "1", False, 1, da))
    # scrittura con tenant_id di un'altra azienda: WITH CHECK
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(INSERISCI, (b.id, None, CHIAVE, "1", False, 1, db_))
    # FK composte: sede o attore di un'altra azienda non si possono legare nemmeno col contesto giusto
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(INSERISCI, (a.id, b.s1, CHIAVE, "1", False, 1, da))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(INSERISCI, (a.id, None, "gps_stale_minutes", "1", False, 1, db_))
    with come(app_dsn, a.id) as c:  # controllo positivo: la stessa scrittura con sede e attore propri
        c.execute(INSERISCI, (a.id, a.s1, CHIAVE, "1", False, 1, da))
    # le altre aziende non cambiano
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT value FROM parameter_revision").fetchall() == [(12,)]


def test_sola_aggiunta_per_chiunque_update_delete_truncate(schema: str, app_dsn: str, maint_dsn: str) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    scrivi(app_dsn, az, d)
    with come(app_dsn, az.id) as c:  # il runtime non ha UPDATE ne DELETE: lo ferma il privilegio
        for sql in ("UPDATE parameter_revision SET value = '99'", "DELETE FROM parameter_revision"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(sql)
    with come(schema, az.id) as c:  # il proprietario ha il privilegio: lo ferma il trigger (55000)
        for sql in ("UPDATE parameter_revision SET value = '99'", "DELETE FROM parameter_revision"):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), c.transaction():
                c.execute(sql)
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), c.transaction():
            c.execute("TRUNCATE parameter_revision")
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("TRUNCATE parameter_revision")
    with come(maint_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("SELECT * FROM parameter_revision")
    with come(app_dsn, az.id) as c:
        assert c.execute("SELECT value, revision_no FROM parameter_revision").fetchall() == [(10, 1)]


def test_continuita_reset_e_vincoli_di_forma(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    # buco nella numerazione, doppione, e partenza da 2: rifiutati (23514 o 23505)
    for n in (2, 3):
        with pytest.raises(psycopg.errors.CheckViolation):
            scrivi(app_dsn, az, d, n=n)
    scrivi(app_dsn, az, d, n=1)  # positivo
    with pytest.raises(psycopg.errors.CheckViolation):  # doppione: il trigger lo ferma prima dell'UNIQUE
        scrivi(app_dsn, az, d, n=1)
    with pytest.raises(psycopg.errors.CheckViolation):
        scrivi(app_dsn, az, d, n=3)
    scrivi(app_dsn, az, d, n=2, valore="11")
    # lo stesso numero e ammesso per un altro scope (sede) e per un'altra chiave
    scrivi(app_dsn, az, d, n=1, sede=az.s1)
    scrivi(app_dsn, az, d, n=1, chiave="gps_stale_minutes", valore="9")
    # il reset: solo con sede, senza valore, e solo con un override attivo
    with pytest.raises(psycopg.errors.CheckViolation):
        scrivi(app_dsn, az, d, n=3, valore=None, reset=True)  # azienda: nessun reset
    with pytest.raises(psycopg.errors.CheckViolation):
        scrivi(app_dsn, az, d, n=2, valore="5", sede=az.s1, reset=True)  # reset con valore
    with pytest.raises(psycopg.errors.CheckViolation):
        scrivi(app_dsn, az, d, n=1, valore=None, sede=az.s2, reset=True)  # nessun override da togliere
    scrivi(app_dsn, az, d, n=2, valore=None, sede=az.s1, reset=True)  # positivo
    with pytest.raises(psycopg.errors.CheckViolation):
        scrivi(app_dsn, az, d, n=3, valore=None, sede=az.s1, reset=True)  # secondo reset di fila
    scrivi(app_dsn, az, d, n=3, valore="7", sede=az.s1)  # dopo il reset un nuovo override
    # valore senza reset: serve un tipo JSON scalare
    for valore in (None, "[1]", '{"a": 1}', "null"):
        with pytest.raises(psycopg.errors.CheckViolation):
            scrivi(app_dsn, az, d, n=4, valore=valore, chiave="delay_tolerance_minutes")
    # chiave fuori forma
    with pytest.raises(psycopg.errors.CheckViolation):
        scrivi(app_dsn, az, d, n=1, chiave="Chiave Storta")


def test_site_version_e_codice_immutabile(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    with come(app_dsn, az.id) as c:
        assert c.execute("SELECT version FROM site WHERE id = %s", (az.s1,)).fetchone() == (1,)
        c.execute("UPDATE site SET name = 'Nuovo' WHERE id = %s", (az.s1,))
        c.execute("UPDATE site SET address = 'Via' WHERE id = %s", (az.s1,))
        assert c.execute("SELECT version FROM site WHERE id = %s", (az.s1,)).fetchone() == (3,)
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE site SET code = 'ALTRO' WHERE id = %s", (az.s1,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE site SET id = gen_random_uuid() WHERE id = %s", (az.s1,))
    with come(schema, az.id) as c:  # anche il proprietario
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("UPDATE site SET code = 'ALTRO' WHERE id = %s", (az.s1,))


def test_downgrade_rifiutato_con_revisioni_poi_pulito_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    az = azienda_nuova(schema)
    d = inserisci(schema, az, "direzione", [az.s1])
    scrivi(app_dsn, az, d)
    with pytest.raises(Exception, match="downgrade 0027 rifiutato"):
        migrate.run(schema, "downgrade", "0026")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    with come(app_dsn, az.id) as c:
        assert c.execute("SELECT count(*) FROM parameter_revision").fetchone() == (1,)
    svuota_parametri_di_prova(schema)
    migrate.run(schema, "downgrade", "0026")
    assert versione(schema) == "0026"
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass('parameter_revision')").fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'site' AND column_name = 'version'"
        ).fetchone() == (0,)
        for funzione in ("parameter_revision_continuita", "parameter_revision_immutabile", "site_invarianti"):
            assert c.execute("SELECT count(*) FROM pg_proc WHERE proname = %s", (funzione,)).fetchone() == (
                0,
            )
        assert c.execute("SELECT count(*) FROM pg_trigger WHERE tgname = 'site_invarianti'").fetchone() == (
            0,
        )
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass('parameter_revision')").fetchone() != (None,)
    with come(app_dsn, az.id) as c:  # le sedi esistenti ripartono dalla versione 1
        assert c.execute("SELECT version FROM site WHERE id = %s", (az.s1,)).fetchone() == (1,)
