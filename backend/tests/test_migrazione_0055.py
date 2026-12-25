"""Migrazione 0055: esiti del motore di ottimizzazione (W-OPT-015, W-ARC-018; DEC-127; DoR M07 §6). Ogni prova negativa ha
il suo positivo. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501 (SQL lungo nei test; fixture importate)
from __future__ import annotations

from collections.abc import Iterator

import psycopg
import pytest

from hcm_backend import migrate
from tests.test_migrazione_0047 import _proposta
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import Mondo, come

pytestmark = pytest.mark.db
NUOVE = ("OPTIMAL", "INFEASIBLE_PROVEN", "ERROR")


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def test_esiti_nuovi_ammessi_e_gli_altri_no(schema: str, app_dsn: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    m = Mondo(schema, app_dsn)
    m.occorrenza()
    with come(app_dsn, m.az.id) as c:
        for classe in (*NUOVE, "FEASIBLE", "TIME_LIMIT_NO_SOLUTION"):
            _proposta(c, m, classe, "slot_serie")
        _proposta(c, m, "ERROR")
        c.commit()
        # una visita sola non dimostra nulla: gli esiti dimostrati valgono solo per una ricerca su piu visite
        for classe, tipo in (
            ("INFEASIBLE", "slot_serie"),
            ("OPTIMAL", "slot_singolo"),
            ("INFEASIBLE_PROVEN", "slot_singolo"),
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                _proposta(c, m, classe, tipo)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
    _pulisci(schema)


@pytest.mark.parametrize("classe", NUOVE)
def test_downgrade_fail_closed_e_ritorno(schema: str, app_dsn: str, classe: str) -> None:
    m = Mondo(schema, app_dsn)
    m.occorrenza()
    with come(app_dsn, m.az.id) as c:
        _proposta(c, m, classe, "slot_serie")
        c.commit()
    with pytest.raises(Exception, match="downgrade 0055 rifiutato"):
        migrate.run(schema, "downgrade", "0054")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    with come(app_dsn, m.az.id) as c:
        assert uno(c, "SELECT result_class FROM optimization_run") == (classe,)
    _pulisci(schema)
    # senza quegli esiti si torna indietro, e la vecchia regola vale di nuovo
    migrate.run(schema, "downgrade", "0054")
    n = Mondo(schema, app_dsn)
    n.occorrenza()
    with come(app_dsn, n.az.id) as c:
        _proposta(c, n, "FEASIBLE")
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):
            _proposta(c, n, classe, "slot_serie")
    migrate.run(schema, "upgrade", "head")
    _pulisci(schema)
