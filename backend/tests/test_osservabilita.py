"""Log strutturati, minimizzazione e correlation ID (W-ARC-012, CA-ARC-012-01; ARCH-VAL-020)."""

from __future__ import annotations

import json
import re

import pytest
from fastapi.testclient import TestClient

from hcm_backend import osservabilita
from hcm_backend.config import Settings
from hcm_backend.main import create_app


def righe_json(testo: str) -> list[dict[str, object]]:
    return [json.loads(r) for r in testo.splitlines() if r.startswith("{")]


def test_forbidden_keys_removed_and_url_credentials_masked() -> None:
    evento = {
        "event": "x",
        "password": "segreto-sintetico",
        "parametri": {"nome": "Persona Finta"},
        "Indirizzo": "Via Finta 1",
        "dsn": "postgresql://u:p@h/d",
        "nota": "connessione a amqp://utente:pw-sintetica@broker:5672// fallita",
        "durata_ms": 3,
    }
    out = osservabilita.minimizza(None, "info", evento)
    assert out["password"] == out["parametri"] == out["Indirizzo"] == out["dsn"] == osservabilita.RIMOSSO
    assert "pw-sintetica" not in out["nota"] and "amqp://[rimosso]@broker" in out["nota"]
    assert out["durata_ms"] == 3


@pytest.mark.parametrize("ricevuto", [None, "", "<script>", "a" * 65, "id con spazi", "corto"])
def test_invalid_correlation_ids_are_replaced(ricevuto: str | None) -> None:
    assert re.fullmatch(r"[0-9a-f]{32}", osservabilita.id_valido(ricevuto))


def test_api_echoes_correlation_id_and_logs_route_template(capsys: pytest.CaptureFixture[str]) -> None:
    client = TestClient(create_app(Settings(database_url=None, environment="test")))
    r = client.get("/health/live", headers={"X-Correlation-ID": "prova-api-00000001"})
    assert r.headers["X-Correlation-ID"] == "prova-api-00000001"
    r2 = client.get("/health/live", headers={"X-Correlation-ID": "<script>alert(1)</script>"})
    assert re.fullmatch(r"[0-9a-f]{32}", r2.headers["X-Correlation-ID"])
    client.get("/percorso/inesistente/123e4567-e89b-12d3-a456-426614174000")
    righe = [r for r in righe_json(capsys.readouterr().out) if r.get("event") == "api.richiesta"]
    assert righe[0]["correlation_id"] == "prova-api-00000001" and righe[0]["rotta"] == "/health/live"
    assert righe[0]["servizio"] == "api" and righe[0]["stato"] == 200
    assert "<script>" not in json.dumps(righe)
    assert righe[-1]["rotta"] == "non_trovata" and "123e4567" not in json.dumps(righe[-1])
