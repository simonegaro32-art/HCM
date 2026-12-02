"""Contratto OpenAPI registrato e rilevamento del drift (ARCH-VAL-025)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from hcm_backend import openapi

CONTRACT = Path(__file__).resolve().parents[1] / "openapi.json"


def test_registered_contract_matches_code() -> None:
    assert openapi.main(["--check", str(CONTRACT)]) == 0


def test_contract_drift_is_detected(tmp_path: Path) -> None:
    spec = json.loads(CONTRACT.read_text(encoding="utf-8"))
    del spec["paths"]["/health/ready"]
    altered = tmp_path / "openapi.json"
    altered.write_text(openapi.render(spec), encoding="utf-8")
    assert openapi.main(["--check", str(altered)]) == 1


def test_missing_contract_fails(tmp_path: Path) -> None:
    assert openapi.main(["--check", str(tmp_path / "assente.json")]) == 1


def test_contract_has_no_version_noise() -> None:
    assert openapi.contract()["info"]["version"] == openapi.PLACEHOLDER_VERSION


def test_write_roundtrip(tmp_path: Path) -> None:
    out = tmp_path / "o.json"
    assert openapi.main(["--write", str(out)]) == 0
    assert openapi.main(["--check", str(out)]) == 0


def test_requires_a_mode() -> None:
    with pytest.raises(SystemExit):
        openapi.main([])
