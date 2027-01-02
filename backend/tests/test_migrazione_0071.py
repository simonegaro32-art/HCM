"""Migrazione 0071: la disposizione delle statistiche sta accanto a quella della pagina iniziale (W-REP-001; DEC-204; DoR M10 §7).
Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import Caso, schema  # noqa: F401
from tests.test_migrazione_0063 import scrivi
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
T = "dashboard_preference"
CHECK, UNICO = psycopg.errors.CheckViolation, psycopg.errors.UniqueViolation


def metti(dsn: str, k: Caso, **x: Any) -> None:
    v = {
        "tenant_id": k.m.az.id,
        "account_id": k.m.ua,
        "site_id": None,
        "dashboard_kind": "statistiche",
        "layout_spec": "{}",
        **x,
    }
    scrivi(dsn, k, f"INSERT INTO {T} ({', '.join(v)}) VALUES ({', '.join(['%s'] * len(v))})", *v.values())


def test_due_pagine_una_riga_ciascuna(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    casa = {"site_id": k.m.az.s1, "dashboard_kind": "operativa", "layout_spec": "[]"}
    metti(app_dsn, k)
    metti(app_dsn, k, **casa)
    for doppia in ({}, casa):
        with pytest.raises(UNICO):
            metti(app_dsn, k, **doppia)
    for storta in (
        {"site_id": k.m.az.s1}, {**casa, "site_id": None}, {"dashboard_kind": "altro"}, {"layout_spec": "[]"}, {**casa, "layout_spec": "{}"},
        {"layout_spec": '{"x": "' + "a" * 131072 + '"}'}, {**casa, "layout_spec": '["' + "a" * 2048 + '"]'},
    ):  # fmt: skip
        with pytest.raises(CHECK):
            metti(app_dsn, k, **storta)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):  # il tipo non si cambia
        scrivi(app_dsn, k, f"UPDATE {T} SET dashboard_kind = 'operativa'")
    assert (
        scrivi(
            app_dsn, k, f"UPDATE {T} SET layout_spec = '{{\"a\": 1}}' WHERE dashboard_kind = 'statistiche'"
        )
        == 1
    )
    with come(app_dsn, k.m.az.id) as c:
        assert uno(c, f"SELECT version FROM {T} WHERE dashboard_kind = 'statistiche'") == (2,)
    with come(app_dsn, azienda_nuova(schema).id) as c:
        assert uno(c, f"SELECT count(*) FROM {T}") == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(f"INSERT INTO {T} (tenant_id, account_id, dashboard_kind, layout_spec) VALUES (%s, %s, 'statistiche', '{{}}')", (k.m.az.id, k.m.ua))  # fmt: skip


def test_avanti_e_indietro_senza_perdere_la_pagina_iniziale(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    k = Caso(schema, app_dsn)
    metti(app_dsn, k, site_id=k.m.az.s1, dashboard_kind="operativa", layout_spec="[]")
    metti(app_dsn, k)
    with pytest.raises(Exception, match="downgrade 0071 rifiutato: esistono 1 disposizioni"):
        migrate.run(schema, "downgrade", "0070")
    assert versione(schema) == VERSIONE_TESTA
    scrivi(app_dsn, k, f"DELETE FROM {T} WHERE dashboard_kind = 'statistiche'")
    migrate.run(schema, "downgrade", "0070")
    with come(app_dsn, k.m.az.id) as c:
        assert uno(c, f"SELECT count(*), max(version) FROM {T}") == (1, 1)
    with come(app_dsn, k.m.az.id) as c, pytest.raises(psycopg.errors.UndefinedColumn):
        c.execute(f"SELECT dashboard_kind FROM {T}")
    migrate.run(schema, "upgrade", "head")
    with come(app_dsn, k.m.az.id) as c:
        assert uno(c, f"SELECT dashboard_kind, version FROM {T}") == ("operativa", 1)
    _pulisci(schema)
