"""Migrazione 0074: indici per le letture che scorrevano lo storico (W-ARC-019; DEC-215; DoR M11 §5). Che le letture li usino lo prova
`test_misure_sintetiche`, con dati dentro."""

# ruff: noqa: E501, F811 (righe lunghe; fixture importate)
from __future__ import annotations

import importlib

import psycopg
import pytest

from hcm_backend import migrate
from tests.test_migrazione_0049 import versione
from tests.test_migrazione_0059 import schema  # noqa: F401
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
INDICI = set(importlib.import_module("hcm_backend.migrations.versions.0074_indici_storico").INDICI)


def _presenti(dsn: str) -> set[str]:
    with psycopg.connect(dsn) as c:
        validi = "SELECT c.relname FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid WHERE i.indisvalid AND c.relname = ANY(%s)"
        return {r[0] for r in c.execute(validi, (list(INDICI),))}


def test_avanti_e_indietro(schema: str) -> None:
    assert len(INDICI) == 4 and _presenti(schema) == INDICI
    migrate.run(schema, "downgrade", "0073")
    assert _presenti(schema) == set()
    migrate.run(schema, "upgrade", "head")
    assert _presenti(schema) == INDICI
    assert versione(schema) == VERSIONE_TESTA
