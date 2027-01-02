"""Migrazione 0073: modelli delle esportazioni operative (W-HUB-013; DEC-210; DoR M10 §9). Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe; fixture importate)
from __future__ import annotations

import psycopg
import pytest

from hcm_backend import migrate
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import Caso, schema  # noqa: F401
from tests.test_migrazione_0063 import scrivi
from tests.test_migrazione_0072 import modello
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db


def test_i_due_tipi_hanno_nomi_separati(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    modello(app_dsn, k)
    modello(app_dsn, k, template_kind="operativa")
    with pytest.raises(psycopg.errors.UniqueViolation):
        modello(app_dsn, k, template_kind="operativa", label="MENSILE")
    with pytest.raises(psycopg.errors.CheckViolation):
        modello(app_dsn, k, template_kind="altro", label="x")


def test_avanti_e_indietro(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    k = Caso(schema, app_dsn)
    modello(app_dsn, k)
    modello(app_dsn, k, template_kind="operativa")
    with pytest.raises(Exception, match="downgrade 0073 rifiutato: esistono 1 modelli di esportazione"):
        migrate.run(schema, "downgrade", "0072")
    assert versione(schema) == VERSIONE_TESTA
    scrivi(app_dsn, k, "DELETE FROM export_template WHERE template_kind = 'operativa'")
    migrate.run(schema, "downgrade", "0072")  # quelli delle statistiche restano
    with come(app_dsn, k.m.az.id) as c:
        assert uno(c, "SELECT count(*) FROM export_template") == (1,)
    with pytest.raises(psycopg.errors.CheckViolation):
        modello(app_dsn, k, template_kind="operativa")
    scrivi(app_dsn, k, "DELETE FROM export_template")
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
