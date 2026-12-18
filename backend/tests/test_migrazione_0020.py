"""Migrazione 0020: regole di avviso `export_anomalo` e `dispositivo_intervento` (W-SEC-012; DAT-019).

Ruolo applicativo reale (non proprietario, RLS). Ogni prova negativa ha il suo controllo positivo. Il test di
downgrade e risalita e l'ultimo del modulo.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, inserisci
from tests.test_migrazione_0013 import CID
from tests.test_migrazione_0017 import come
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
INS_EVENTO = (
    "INSERT INTO security_audit_event (tenant_id, actor_kind, actor_ref, attore_verificato, action_code, "
    "outcome, correlation_id) VALUES (%s, 'account', %s, true, 'privacy.export.prova', 'consentito', %s) "
    "RETURNING id"
)
INS_AVVISO = (
    "INSERT INTO security_alert (tenant_id, rule_code, severity, dedup_key, event_ref) "
    "VALUES (%s, %s, 'media', %s, %s)"
)
PRIVILEGI = (
    "SELECT string_agg(grantee || ':' || privilege_type || ':' || coalesce(column_name, '*'), ',' "
    "ORDER BY grantee, privilege_type, column_name) FROM information_schema.column_privileges "
    "WHERE table_name = 'security_alert' AND grantee = 'hcm_runtime'"
)
CHECK = "SELECT convalidated FROM pg_constraint WHERE conname = 'security_alert_rule_code_check'"


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


def _evento(app_dsn: str, tenant: uuid.UUID, account: uuid.UUID) -> uuid.UUID:
    with come(app_dsn, tenant) as c:
        riga = c.execute(INS_EVENTO, (tenant, account, CID + uuid.uuid4().hex[:6])).fetchone()
    assert riga is not None
    return riga[0]  # type: ignore[no-any-return]


def _avviso(app_dsn: str, tenant: uuid.UUID, regola: str, evento: uuid.UUID) -> None:
    with come(app_dsn, tenant) as c:
        c.execute(INS_AVVISO, (tenant, regola, f"{uuid.uuid4().hex[:8]}:2026", evento))


def test_regole_nuove_ammesse_regole_ignote_rifiutate(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "direzione", [a.s1])
    ev = _evento(app_dsn, a.id, u)
    for regola in ("export_anomalo", "dispositivo_intervento", "tenant_diverso"):  # positivi
        _avviso(app_dsn, a.id, regola, ev)
    for regola in ("regola_inventata", "export", ""):  # negativi
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(INS_AVVISO, (a.id, regola, f"{uuid.uuid4().hex[:8]}:2026", ev))
    with come(schema, a.id) as c:
        assert c.execute(CHECK).fetchone() == (True,)


def test_rls_e_privilegi_dell_avviso_sono_quelli_di_prima(schema: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = 'security_alert'"
        ).fetchone() == (True, True)
        assert c.execute(
            "SELECT count(*) FROM pg_policies WHERE tablename = 'security_alert'"
        ).fetchone() == (1,)
        for priv in ("DELETE", "TRUNCATE"):
            assert c.execute("SELECT has_table_privilege('hcm_runtime', 'security_alert', %s)", (priv,)
                             ).fetchone() == (False,)  # fmt: skip
        assert c.execute(
            "SELECT count(*) FROM pg_class WHERE relname = 'security_alert' AND relowner = "
            "(SELECT oid FROM pg_roles WHERE rolname = 'hcm_runtime')"
        ).fetchone() == (0,)


def test_downgrade_e_risalita(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    u = inserisci(schema, a, "direzione", [a.s1])
    ev = _evento(app_dsn, a.id, u)
    _avviso(app_dsn, a.id, "export_anomalo", ev)
    _avviso(app_dsn, a.id, "dispositivo_intervento", ev)
    with come(schema) as c:
        privilegi = c.execute(PRIVILEGI).fetchone()
    assert privilegi is not None and privilegi[0]
    migrate.run(schema, "downgrade", "0019")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0019",)
        # registro immutabile: le righe nuove restano, il CHECK e quello di 0013 e non validato
        assert c.execute(
            "SELECT count(*) FROM security_alert "
            "WHERE rule_code IN ('export_anomalo', 'dispositivo_intervento')"
        ).fetchone() == (2,)
        assert c.execute(CHECK).fetchone() == (False,)
        assert c.execute(PRIVILEGI).fetchone() == privilegi, "privilegi invariati"
    for regola in ("export_anomalo", "dispositivo_intervento"):  # negativo: le righe nuove sono vincolate
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(INS_AVVISO, (a.id, regola, f"{uuid.uuid4().hex[:8]}:2026", ev))
    _avviso(app_dsn, a.id, "secondo_fattore_reimpostato", ev)  # positivo: le regole di 0013 restano
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute(CHECK).fetchone() == (True,)
        assert c.execute(PRIVILEGI).fetchone() == privilegi
        assert c.execute(
            "SELECT count(*) FROM security_alert "
            "WHERE rule_code IN ('export_anomalo', 'dispositivo_intervento')"
        ).fetchone() == (2,)
    _avviso(app_dsn, a.id, "export_anomalo", ev)  # dopo la risalita le regole nuove tornano ammesse
