"""API testabile senza servizi esterni (CA-ARC-002-01)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from hcm_backend import __version__
from hcm_backend.config import Settings
from hcm_backend.main import create_app


def client(database_url: str | None = None) -> TestClient:
    return TestClient(create_app(Settings(database_url=database_url, environment="test")))


def test_live_ok() -> None:
    res = client().get("/health/live")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "version": __version__}


def test_ready_without_database_is_unavailable() -> None:
    res = client().get("/health/ready")
    assert res.status_code == 503
    assert res.json()["status"] == "unavailable"


def test_ready_with_unreachable_database_hides_details() -> None:
    # Porta 1 su localhost: connessione rifiutata subito, nessun servizio reale coinvolto.
    with client("postgresql://hcm_app@127.0.0.1:1/hcm") as c:
        res = c.get("/health/ready")
    assert res.status_code == 503
    assert set(res.json()) == {"status", "version"}


def test_unknown_route_404() -> None:
    assert client().get("/non-esiste").status_code == 404
