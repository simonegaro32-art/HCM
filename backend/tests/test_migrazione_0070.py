"""Migrazione 0070: tariffe (W-REP-005; DEC-198; DoR M10 §6). Una tariffa non cambia e non si cancella: si puo solo segnare come
superata, una volta; in vigore ce n'e una per voce e data. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import uuid
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, inserisci
from tests.parametri_ambiente import svuota_tariffe_di_prova
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import Caso, schema  # noqa: F401
from tests.test_migrazione_0063 import scrivi
from tests.test_migrazione_0065 import FERMO, RIFIUTO, _riga
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
T = "economic_rate_revision"


def direzione(owner: str, k: Caso) -> uuid.UUID:
    return inserisci(owner, k.m.az, "direzione", [k.m.az.s1])


def tariffa(dsn: str, k: Caso, chi: uuid.UUID, **x: Any) -> uuid.UUID:
    i = uuid.uuid4()
    _riga(dsn, k, T, {"id": i, "tenant_id": k.m.az.id, "rate_kind": "chilometro", "unit": "km", "value": "0.5", "effective_from": "2026-01-01", "created_by": chi, **x})  # fmt: skip
    return i


def test_forma_e_chi_scrive(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    d = direzione(schema, k)
    tariffa(app_dsn, k, d)
    with pytest.raises(psycopg.errors.UniqueViolation):
        tariffa(app_dsn, k, d, value="0.6")
    tariffa(app_dsn, k, d, value=None, effective_from="2026-02-01")
    storti: tuple[dict[str, Any], ...] = (
        {"created_by": k.m.ua}, {"created_by": k.conti[0]}, {"value": "-1"}, {"value": "100001"}, {"unit": "ora"}, {"rate_kind": "altro"},
        {"rate_kind": "orario_qualifica", "unit": "ora"}, {"rate_kind": "ricavo_prestazione", "unit": "visita"}, {"operator_id": uuid.uuid4()},
        {"correction_reason": "perche si"}, {"rate_kind": "orario_operatore", "unit": "ora", "operator_id": uuid.uuid4()},
    )  # fmt: skip
    for storto in storti:
        with pytest.raises(RIFIUTO):
            tariffa(app_dsn, k, d, **{"effective_from": "2026-03-01", **storto})
    for colonna, valore in (("currency", "USD"), ("superseded_by", d), ("created_at", "2020-01-01")):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            tariffa(app_dsn, k, d, effective_from="2026-03-01", **{colonna: valore})
    svuota_tariffe_di_prova(schema)


def test_si_supera_una_volta_e_non_si_cancella(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    d = direzione(schema, k)
    i = tariffa(app_dsn, k, d)
    for sql in (f"UPDATE {T} SET value = 1", f"UPDATE {T} SET effective_from = '2025-01-01'", f"DELETE FROM {T}", f"TRUNCATE {T}"):  # fmt: skip
        for dsn in (app_dsn, schema):  # nemmeno il proprietario
            with pytest.raises(FERMO):
                scrivi(dsn, k, sql)
    supera = f"UPDATE {T} SET superseded_at = clock_timestamp(), superseded_by = %s WHERE id = %s"
    with pytest.raises(RIFIUTO):
        scrivi(app_dsn, k, supera, k.m.ua, i)
    with pytest.raises(FERMO):
        scrivi(schema, k, supera.replace("SET ", "SET value = 9, "), d, i)
    assert scrivi(app_dsn, k, supera, d, i) == 1
    for di_nuovo in (supera, f"UPDATE {T} SET superseded_at = NULL, superseded_by = NULL WHERE %s::uuid IS NOT NULL AND id = %s"):  # fmt: skip
        with pytest.raises(FERMO):
            scrivi(app_dsn, k, di_nuovo, d, i)
    tariffa(app_dsn, k, d, value="0.7")  # la data si e liberata
    svuota_tariffe_di_prova(schema)


def test_isolamento_e_ruoli_senza_accesso(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    d = direzione(schema, k)
    tariffa(app_dsn, k, d)
    altra = azienda_nuova(schema)
    with come(app_dsn, altra.id) as c:
        assert uno(c, f"SELECT count(*) FROM {T}") == (0,)
        with pytest.raises(RIFIUTO):
            c.execute(f"INSERT INTO {T} (tenant_id, rate_kind, unit, effective_from, created_by) VALUES (%s, 'chilometro', 'km', '2026-05-01', %s)", (k.m.az.id, d))  # fmt: skip
    with psycopg.connect(schema) as c:
        for ruolo in ("hcm_maintenance", "hcm_retention", "hcm_platform"):
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                assert uno(c, f"SELECT has_table_privilege('{ruolo}', '{T}', '{priv}')") == (False,)
    svuota_tariffe_di_prova(schema)


def test_il_ritorno_si_ferma_se_ci_sono_tariffe(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    k = Caso(schema, app_dsn)
    tariffa(app_dsn, k, direzione(schema, k))
    with pytest.raises(Exception, match="downgrade 0070 rifiutato: esistono 1 tariffe"):
        migrate.run(schema, "downgrade", "0069")
    assert versione(schema) == VERSIONE_TESTA
    svuota_tariffe_di_prova(schema)
    migrate.run(schema, "downgrade", "0069")
    assert versione(schema) == "0069"
    with psycopg.connect(schema) as c:
        assert uno(c, f"SELECT to_regclass('{T}'), to_regprocedure('{T}_controllo()')") == (None, None)
    migrate.run(schema, "upgrade", "head")
    _pulisci(schema)
