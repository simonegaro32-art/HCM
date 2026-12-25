"""Migrazione 0054: stime di viaggio con scadenza e coordinate della sede sui giri (W-OPT-013, W-OPT-016; DEC-122...124; DoR
M07 §5). Ogni prova negativa ha il suo positivo. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501 (SQL lungo nei test)
from __future__ import annotations

from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova
from tests.test_migrazione_0049 import _pulisci, uno, versione, visita_ok
from tests.test_prodotto_unico import vietati
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import Mondo, come

pytestmark = pytest.mark.db
A, B = "a" * 64, "b" * 64


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(schema: str) -> Azienda:
    return azienda_nuova(schema)


def stima(c: psycopg.Connection[Any], az: Azienda, **altro: Any) -> None:
    v = {
        "t": az.id, "s": az.s1, "da": A, "a": B, "sec": 600, "m": 5000, "fonte": "matrice_finta",
        "regola": "finta-1", "fra": "1 hour",
    } | altro  # fmt: skip
    c.execute(
        "INSERT INTO travel_estimate (tenant_id, site_id, origin_ref, destination_ref, departure_at, "
        "nominal_duration_s, distance_m, source, reuse_policy_version, valid_until) VALUES (%(t)s, %(s)s, %(da)s, "
        "%(a)s, '2030-06-03 08:00+00', %(sec)s, %(m)s, %(fonte)s, %(regola)s, clock_timestamp() + %(fra)s::interval)",
        v,
    )


def test_versione_e_nomi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    assert vietati(["travel_estimate", "anchor_coordinates", "reuse_policy_version"]) == []


def test_stima_valida_e_varianti_rifiutate(schema: str, app_dsn: str, az: Azienda) -> None:
    with come(app_dsn, az.id) as c:
        stima(c, az)
        c.commit()
        for sbagliata in (
            {"sec": 0},  # una stima assente non e zero
            {"m": -1},
            {"a": "c" * 64},  # nessuno spostamento
            {"da": "12.0,42.0"},  # mai coordinate
            {"fonte": "altro_fornitore"},
            {"fra": "25 hours"},
            {"fra": "-1 hour"},
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                stima(c, az, **{"da": "c" * 64} | sbagliata)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))


def test_isolamento_istante_e_cancellazione(schema: str, app_dsn: str, az: Azienda) -> None:
    altra = azienda_nuova(schema)
    with come(app_dsn, az.id) as c:
        stima(c, az)
        c.commit()
    with come(app_dsn, altra.id) as c:
        assert uno(c, "SELECT count(*) FROM travel_estimate") == (0,)
        assert c.execute("DELETE FROM travel_estimate").rowcount == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            stima(c, az)
    with come(app_dsn, az.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # l'istante lo fissa il database
            c.execute("UPDATE travel_estimate SET requested_at = now()")
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        assert c.execute("DELETE FROM travel_estimate").rowcount == 1


def test_il_giro_ricorda_dov_era_la_sede(schema: str, app_dsn: str) -> None:
    m = Mondo(schema, app_dsn)
    az = m.az

    def sede(x: float) -> None:
        with psycopg.connect(schema) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute(
                "UPDATE site SET coordinates = point(%s, 42), coordinates_quality = 'manuale' WHERE id = %s",
                (x, az.s1),
            )

    def ancora() -> list[Any]:
        with psycopg.connect(schema) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            return [r[0] for r in c.execute("SELECT anchor_coordinates[0] FROM route_block")]

    sede(12.0)
    visita_ok(m)
    assert ancora() == [12.0]
    sede(12.5)
    assert ancora() == [12.0]  # la sede si sposta, il giro ricorda
    # i giri di prima della migrazione prendono le coordinate attuali della loro sede
    migrate.run(schema, "downgrade", "0053")
    migrate.run(schema, "upgrade", "head")
    assert ancora() == [12.5]
    # un giro con una visita dubbia puo esserlo proprio perche la sede si e spostata: niente coordinate inventate
    with psycopg.connect(schema) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO visit_feasibility_current (tenant_id, site_id, visit_id, evaluated_schedule_revision_id, "
            "evaluation_state, reason_codes, source_kind) SELECT tenant_id, site_id, visit_id, id, "
            "'da_verificare', '{blocco_incoerente}', 'riesame' FROM visit_schedule_revision"
        )
    migrate.run(schema, "downgrade", "0053")
    migrate.run(schema, "upgrade", "head")
    assert ancora() == [None]
