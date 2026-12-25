"""Migrazione 0052: bozze, viste salvate, disposizione e presenza (DEC-112…114; DoR M06 §11). Regole fatte rispettare dal
database, con il ruolo applicativo. Dati SINTETICI."""

# ruff: noqa: E501, S608 (SQL lungo nei test; nomi fissi)
from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova
from tests.test_migrazione_0049 import _pulisci, uno, versione, visita_ok
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import Mondo, come

pytestmark = pytest.mark.db
CHECK = psycopg.errors.CheckViolation
UNICO = psycopg.errors.UniqueViolation
PRIVILEGIO = psycopg.errors.InsufficientPrivilege
TABELLE = ("personal_draft", "saved_view", "dashboard_preference", "edit_presence")


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    _pulisci(schema)


@pytest.fixture
def m(schema: str, app_dsn: str) -> Mondo:
    return Mondo(schema, app_dsn)


def bozza(c: psycopg.Connection[Any], m: Mondo, visita: Any = None, base: Any = None, tipo: str = "nuova_richiesta", corpo: str = "{}", tenant: Any = None) -> uuid.UUID:  # fmt: skip
    r = uno(
        c,
        "INSERT INTO personal_draft (tenant_id, site_id, account_id, draft_kind, target_id, base_version, body) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb) RETURNING id",
        tenant or m.az.id, m.az.s1, m.ua, tipo, visita, base, corpo,
    )  # fmt: skip
    return uuid.UUID(str(r[0]))


def vista(c: psycopg.Connection[Any], m: Mondo, nome: str = "Oggi", predefinita: bool = False, sezione: str = "visite") -> uuid.UUID:  # fmt: skip
    r = uno(
        c,
        "INSERT INTO saved_view (tenant_id, site_id, account_id, section, label, is_default, filter_spec, column_spec, sort_spec) "
        "VALUES (%s, %s, %s, %s, %s, %s, '{}', '[]', '{}') RETURNING id",
        m.az.id, m.az.s1, m.ua, sezione, nome, predefinita,
    )  # fmt: skip
    return uuid.UUID(str(r[0]))


def test_bozze_coerenza_unicita_e_versione(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        b = bozza(c, m, v.visita, 1, "modifica_visita")
        c.commit()
        assert uno(c, "SELECT version FROM personal_draft WHERE id = %s", b)[0] == 1
        c.execute("UPDATE personal_draft SET body = '{\"a\": 1}' WHERE id = %s", (b,))
        ver, dopo = uno(c, "SELECT version, updated_at > created_at FROM personal_draft WHERE id = %s", b)
        assert (ver, dopo) == (2, True), "versione e istante li fissa il database"
        bozza(c, m), bozza(c, m)  # nuove richieste: quante ne servono
        c.commit()
    for errore, args in (
        (UNICO, (v.visita, 1, "modifica_visita")),  # una sola per visita e autore
        (CHECK, (None, None, "modifica_visita")),  # manca la visita
        (CHECK, (v.visita, 1, "nuova_richiesta")),  # una visita dove non serve
        (CHECK, (v.visita, None, "modifica_visita")),  # manca la versione di partenza
        (CHECK, (None, None, "altro")),
        (CHECK, (None, None, "nuova_richiesta", "[]")),  # il corpo e un oggetto
        (CHECK, (None, None, "nuova_richiesta", '{"a": "' + "x" * 33_000 + '"}')),  # entro 32 KB
    ):
        with come(app_dsn, m.az.id) as c, pytest.raises(errore):
            bozza(c, m, *args)


def test_viste_una_predefinita_e_nomi_unici_senza_maiuscole(app_dsn: str, m: Mondo) -> None:
    with come(app_dsn, m.az.id) as c:
        vista(c, m, "Oggi", True)
        vista(c, m, "Settimana")
        c.commit()
    for errore, args in (
        (UNICO, ("OGGI", False)),
        (UNICO, ("Altra", True)),
        (CHECK, ("", False)),
        (CHECK, (" spazi ", False)),
        (CHECK, ("x" * 61, False)),
        (CHECK, ("Altra", False, "pazienti")),
    ):
        with come(app_dsn, m.az.id) as c, pytest.raises(errore):
            vista(c, m, *args)


def test_disposizione_e_presenza_una_per_autore(app_dsn: str, m: Mondo) -> None:
    disp = "INSERT INTO dashboard_preference (tenant_id, site_id, account_id, layout_spec) VALUES (%s, %s, %s, '[]')"
    pres = (
        "INSERT INTO edit_presence (tenant_id, site_id, account_id, aggregate_type, aggregate_id, opened_at, expires_at) "
        "VALUES (%s, %s, %s, %s, %s, now(), now() + make_interval(secs => %s))"
    )
    chi, cosa = (m.az.id, m.az.s1, m.ua), uuid.uuid4()
    with come(app_dsn, m.az.id) as c:
        c.execute(disp, chi)
        c.execute(pres, (*chi, "visita", cosa, 90))
        c.commit()
    for errore, sql, p in (
        (UNICO, disp, chi),
        (UNICO, pres, (*chi, "visita", cosa, 90)),
        (CHECK, pres, (*chi, "visita", uuid.uuid4(), 0)),  # scade dopo l'inizio
        (CHECK, pres, (*chi, "paziente", cosa, 90)),
    ):
        with come(app_dsn, m.az.id) as c, pytest.raises(errore):
            c.execute(sql, p)


def test_isolamento_e_privilegi_minimi(app_dsn: str, schema: str, m: Mondo) -> None:
    altra = azienda_nuova(schema)
    with come(app_dsn, m.az.id) as c:
        b, _ = bozza(c, m), vista(c, m)
        c.commit()
    with come(app_dsn, altra.id) as c:
        for t in TABELLE:
            assert uno(c, f"SELECT count(*) FROM {t}")[0] == 0
        assert c.execute("DELETE FROM personal_draft WHERE id = %s", (b,)).rowcount == 0
        with pytest.raises(PRIVILEGIO):  # WITH CHECK
            bozza(c, m, tenant=m.az.id)
    with come(app_dsn, None) as c:
        assert uno(c, "SELECT count(*) FROM personal_draft")[0] == 0, "senza contesto non si vede nulla"
    for sql in (
        "UPDATE personal_draft SET account_id = gen_random_uuid()",  # l'autore non cambia mai
        "UPDATE personal_draft SET version = 9",
        "UPDATE saved_view SET site_id = gen_random_uuid()",
        "UPDATE edit_presence SET account_id = gen_random_uuid()",
        "TRUNCATE saved_view",
        # tabelle di 0051: solo i privilegi che la 0051 dichiara
        "DELETE FROM occurrence_cancellation",
        "UPDATE occurrence_change SET changed_by = gen_random_uuid()",
        "INSERT INTO recurrence_termination (id) VALUES (gen_random_uuid())",
        "UPDATE request_transfer SET reason_code = 'altro'",
    ):
        with come(app_dsn, m.az.id) as c, pytest.raises(PRIVILEGIO):
            c.execute(sql)
    with psycopg.connect(schema) as c:
        for t in TABELLE:
            r = uno(c, "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s::regclass", t)
            assert r == (True, True)
            n = uno(
                c,
                "SELECT count(*) FROM information_schema.role_table_grants WHERE table_name = %s AND grantee = 'PUBLIC'",
                t,
            )
            assert n[0] == 0  # fmt: skip


def test_rollback_rifiuta_con_dati_e_riesce_senza(app_dsn: str, schema: str, m: Mondo) -> None:
    with come(app_dsn, m.az.id) as c:
        vista(c, m)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0052 rifiutato"):
        migrate.run(schema, "downgrade", "0051")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
    try:
        migrate.run(schema, "downgrade", "0051")
        assert versione(schema) == "0051"
        with psycopg.connect(schema) as c:
            assert all(uno(c, "SELECT to_regclass(%s)", t)[0] is None for t in TABELLE)
            assert uno(c, "SELECT to_regproc('hub_personale_versione')")[0] is None
    finally:
        migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
