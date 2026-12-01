"""Collaudo dello script di ricerca ID (successo, assenza, input non valido, JSON)."""
from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "hcm_find_id.py"


def run(*args):
    return subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, timeout=30)


def test_finds_requirement_definition():
    r = run("REQ-SEC-001", "--def", "--doc", "HCM-02")
    assert r.returncode == 0
    assert "[DEF]" in r.stdout and "CA-SEC-001-01" in r.stdout


def test_no_prefix_collision():
    # REQ-SEC-001 non deve corrispondere a REQ-SEC-0010 o simili.
    r = run("REQ-SEC-001", "--json", "--max", "500")
    data = json.loads(r.stdout)
    docs = ROOT / "docs" / "baseline-1.1"
    pattern = re.compile(r"(?<![A-Za-z0-9-])REQ-SEC-001(?![A-Za-z0-9])")
    assert data["count"] > 0
    for x in data["results"]:
        line = (docs / x["file"]).read_text(encoding="utf-8").splitlines()[x["line"] - 1]
        assert pattern.search(line), line


def test_unknown_id_exit_1():
    r = run("REQ-ZZZ-999")
    assert r.returncode == 1


@pytest.mark.parametrize("bad", ["x;rm -rf /", "../etc", "", "req", "A" * 40])
def test_invalid_id_exit_2(bad):
    assert run(bad).returncode == 2


def test_json_output_shape():
    r = run("DAT-019", "--json")
    data = json.loads(r.stdout)
    assert data["id"] == "DAT-019" and data["count"] >= 1
    assert {"file", "line", "section", "definition", "text"} <= set(data["results"][0])
