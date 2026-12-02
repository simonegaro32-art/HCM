"""La versione del backend coincide con VERSION, la fonte usata dalla release (W-ARC-014)."""

from __future__ import annotations

import tomllib
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]


def test_pyproject_version_matches_root_version_file() -> None:
    project = tomllib.loads((BACKEND / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert project["version"] == (BACKEND.parent / "VERSION").read_text(encoding="utf-8").strip()
