"""Migrazione 0057: il riesame dice che una visita aspetta i turni (W-OPT-012; DEC-135; DoR M07 §8). Ogni prova negativa ha il
suo positivo. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import importlib
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate, riesame
from tests.test_migrazione_0049 import _pulisci, corsa, uno, versione
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import Mondo, come


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


def _esito(c: psycopg.Connection[Any], m: Mondo, occ: uuid.UUID, richiesta: uuid.UUID, motivi: str) -> None:
    c.execute(
        "INSERT INTO occurrence_review_outcome (tenant_id, site_id, occurrence_id, run_id, result_class, reason_codes, deadline_state) "
        "VALUES (%s, %s, %s, %s, 'DATA_UNAVAILABLE', %s::text[], 'nei_termini')",
        (m.az.id, m.az.s1, occ, corsa(c, m, richiesta, "DATA_UNAVAILABLE"), motivi),
    )


@pytest.mark.db
def test_motivo_nuovo_ammesso_stato_invariato_e_ritorno_rifiutato(schema: str, app_dsn: str) -> None:
    m = Mondo(schema, app_dsn)
    occ, richiesta, _ = m.occorrenza()
    with come(app_dsn, m.az.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation):
            _esito(c, m, occ, richiesta, "{turni_sconosciuti}")
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(m.az.id),))
        _esito(c, m, occ, richiesta, "{turni_mancanti}")
        c.commit()
        # aspetta i turni: resta da pianificare, non diventa «non pianificabile»
        assert uno(c, "SELECT planning_state FROM occurrence WHERE id = %s", occ) == ("da_pianificare",)
    with pytest.raises(Exception, match="downgrade 0057 rifiutato"):
        migrate.run(schema, "downgrade", "0056")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    _pulisci(schema)
    # senza quegli esiti si torna indietro, e la regola di prima vale di nuovo
    migrate.run(schema, "downgrade", "0056")
    n = Mondo(schema, app_dsn)
    occ, richiesta, _ = n.occorrenza()
    with come(app_dsn, n.az.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation):
            _esito(c, n, occ, richiesta, "{turni_mancanti}")
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(n.az.id),))
        _esito(c, n, occ, richiesta, "{ritardo_oltre_soglia}")
        c.commit()
    _pulisci(schema)
    migrate.run(schema, "upgrade", "head")


def test_i_motivi_del_riesame_sono_quelli_del_codice() -> None:
    m0057 = importlib.import_module("hcm_backend.migrations.versions.0057_turni_mancanti")
    m0056 = importlib.import_module("hcm_backend.migrations.versions.0056_urgenze")
    assert m0057.MOTIVI == m0056.MOTIVI_ATTESA and set(m0057.MOTIVI_ATTESA) <= set(
        riesame.MOTIVI_ATTESA
    )  # cresciuti in 0058
