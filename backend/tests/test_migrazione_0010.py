"""Migrazione 0010: risoluzione del codice azienda e azienda segnaposto (W-SEC-003, DEC-35; DAT-019).

Ruoli reali: proprietario (migrator), applicativo (non proprietario, RLS) e manutenzione. Dati sintetici.
Il test di downgrade e risalita e l'ultimo del modulo: lascia il database alla testa.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova

pytestmark = pytest.mark.db
SEGNAPOSTO = uuid.UUID("00000000-0000-0000-0000-00000000fa11")
FIRMA = "login_azienda_per_codice(text)"
T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None = None) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(dsn) as c:
        if tenant is not None:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield c


def risolvi(dsn: str, codice: str) -> tuple[Any, ...]:
    with come(dsn) as c:
        righe = c.execute("SELECT azienda_id, attiva FROM login_azienda_per_codice(%s)", (codice,)).fetchall()
    assert len(righe) == 1, "sempre una sola riga"
    return tuple(righe[0])


# --- La funzione: privilegi, definizione, risultati ------------------------------------------------------


def test_execute_solo_al_runtime(schema: str, app_dsn: str, maint_dsn: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT count(*) FROM pg_proc p, aclexplode(p.proacl) a "
            "WHERE p.oid = %s::regprocedure AND a.grantee = 0",
            (FIRMA,),
        ).fetchone() == (0,), "non a PUBLIC"
    with come(app_dsn) as c:
        assert c.execute(
            "SELECT has_function_privilege(current_user, %s, 'EXECUTE')", (FIRMA,)
        ).fetchone() == (True,)
    with come(maint_dsn) as c:
        assert c.execute(
            "SELECT has_function_privilege(current_user, %s, 'EXECUTE')", (FIRMA,)
        ).fetchone() == (False,), "non alla manutenzione"
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT * FROM login_azienda_per_codice('x')")


def test_definizione_security_definer_con_search_path_fisso_e_proprietario_senza_poteri(schema: str) -> None:
    with come(schema) as c:
        r = c.execute(
            "SELECT p.prosecdef, p.proconfig, r.rolsuper, r.rolbypassrls "
            "FROM pg_proc p JOIN pg_roles r ON r.oid = p.proowner WHERE p.oid = %s::regprocedure",
            (FIRMA,),
        ).fetchone()
    assert r is not None
    definer, config, superutente, bypass = r
    assert definer is True
    assert config is not None and any(v.replace(" ", "") == "search_path=pg_catalog,pg_temp" for v in config)
    assert superutente is False and bypass is False, "proprietario non superutente e senza BYPASSRLS"


def test_risultati_per_attiva_disattivata_ignota_vuota_e_segnaposto(schema: str, app_dsn: str) -> None:
    viva, spenta = azienda_nuova(schema), azienda_nuova(schema)
    with come(schema) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (spenta.id,))
    assert risolvi(app_dsn, viva.id.hex) == (viva.id, True)
    for codice in (spenta.id.hex, "codice-che-non-esiste", "", "_segnaposto", "ALTRO"):
        assert risolvi(app_dsn, codice) == (SEGNAPOSTO, False), codice
    # il confronto e sul minuscolo: la funzione riceve il codice gia normalizzato dall'applicazione
    assert risolvi(app_dsn, viva.id.hex.upper()) == (SEGNAPOSTO, False)


# --- Il segnaposto: invisibile alla manutenzione, senza dati ---------------------------------------------


def test_manutenzione_non_vede_il_segnaposto_ma_vede_le_aziende_vere(schema: str, maint_dsn: str) -> None:
    az = azienda_nuova(schema)
    with come(maint_dsn) as c:
        ids = {r[0] for r in c.execute("SELECT id FROM tenant").fetchall()}
    assert az.id in ids and SEGNAPOSTO not in ids


def test_nel_contesto_del_segnaposto_nessun_account_e_nessuna_sede(schema: str, app_dsn: str) -> None:
    azienda_nuova(schema)
    with come(app_dsn, SEGNAPOSTO) as c:
        assert c.execute("SELECT count(*) FROM account").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM site").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM account_site_scope").fetchone() == (0,)
    with come(schema, SEGNAPOSTO) as c:
        assert c.execute("SELECT count(*) FROM account").fetchone() == (0,)


def test_nessun_account_ne_sede_puo_avere_il_tenant_del_segnaposto(schema: str) -> None:
    with come(schema, SEGNAPOSTO) as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code, status) "
                "VALUES (%s, %s, 'fantasma', 'x', 'operatore', 'attivo')",
                (uuid.uuid4(), SEGNAPOSTO),
            )
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'S1', 'x')",
                (uuid.uuid4(), SEGNAPOSTO),
            )
    # positivo: la stessa riga in un'azienda vera e ammessa
    az = azienda_nuova(schema)
    with come(schema, az.id) as c:
        c.execute(
            "INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'S9', 'x')", (uuid.uuid4(), az.id)
        )


# --- Unicita del codice coerente col confronto -----------------------------------------------------------


def test_codice_unico_a_meno_delle_maiuscole(schema: str) -> None:
    with come(schema) as c:
        c.execute("INSERT INTO tenant (code, name) VALUES ('Azienda-Unica', 'x')")
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            c.execute("INSERT INTO tenant (code, name) VALUES ('azienda-unica', 'y')")
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            c.execute("INSERT INTO tenant (code, name) VALUES ('AZIENDA-UNICA', 'y')")
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():
            c.execute("INSERT INTO tenant (code, name) VALUES ('_SEGNAPOSTO', 'y')")
        c.execute("INSERT INTO tenant (code, name) VALUES ('azienda-diversa', 'z')")  # positivo


# --- Downgrade e risalita con righe del segnaposto (ultimo: lascia la testa) -----------------------------


def test_downgrade_e_risalita_con_contatori_del_segnaposto(schema: str, app_dsn: str, maint_dsn: str) -> None:
    az = azienda_nuova(schema)
    with come(schema, SEGNAPOSTO) as c:
        c.execute(
            "INSERT INTO auth_throttle (tenant_id, kind, key_digest, failures, window_start, updated_at) "
            "VALUES (%s, 'account', %s, 3, %s, %s)",
            (SEGNAPOSTO, b"\x01" * 32, T0, T0),
        )
    migrate.run(schema, "downgrade", "0009")
    with come(schema) as c:
        assert c.execute("SELECT count(*) FROM tenant WHERE id = %s", (SEGNAPOSTO,)).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = 'login_azienda_per_codice'"
        ).fetchone() == (0,)
        assert c.execute("SELECT to_regclass('tenant_code_lower_key') IS NULL").fetchone() == (True,)
        assert c.execute("SELECT count(*) FROM tenant WHERE id = %s", (az.id,)).fetchone() == (1,), (
            "le aziende vere restano"
        )
    with come(maint_dsn) as c:  # la policy di 0006 e tornata: la manutenzione vede ogni azienda
        assert az.id in {r[0] for r in c.execute("SELECT id FROM tenant").fetchall()}
    migrate.run(schema, "upgrade", "head")
    with come(schema, SEGNAPOSTO) as c:
        assert c.execute("SELECT count(*) FROM auth_throttle").fetchone() == (0,), (
            "i contatori sono transitori"
        )
    assert risolvi(app_dsn, az.id.hex) == (az.id, True)
    assert risolvi(app_dsn, "ignoto") == (SEGNAPOSTO, False)
