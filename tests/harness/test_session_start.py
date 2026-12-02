"""Collaudo HK-01: output atteso, baseline alterata rilevata, assenza HANDOFF gestita."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "session_start.py"


def run(project_dir: Path):
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project_dir))
    return subprocess.run([sys.executable, str(HOOK)], capture_output=True, text=True, env=env, timeout=30)


def make_copy(tmp_path: Path) -> Path:
    dst = tmp_path / "repo"
    shutil.copytree(ROOT / "docs" / "baseline-1.1", dst / "docs" / "baseline-1.1")
    subprocess.run(["git", "init", "-q", str(dst)], check=True)
    return dst


def test_reports_baseline_ok_and_next_action(tmp_path):
    dst = make_copy(tmp_path)
    (dst / "HANDOFF.md").write_text("next_action: fare X\n", encoding="utf-8")
    r = run(dst)
    assert r.returncode == 0
    assert "Baseline 1.1: OK" in r.stdout
    assert "fare X" in r.stdout


def test_detects_altered_baseline(tmp_path):
    dst = make_copy(tmp_path)
    target = next((dst / "docs" / "baseline-1.1").glob("HCM-01_*.md"))
    target.write_text(target.read_text(encoding="utf-8") + "\nmodifica\n", encoding="utf-8")
    r = run(dst)
    assert r.returncode == 0
    assert "ALTERATA" in r.stdout


def test_missing_sums_and_handoff(tmp_path):
    dst = tmp_path / "vuoto"
    dst.mkdir()
    r = run(dst)
    assert r.returncode == 0
    assert "ASSENTE" in r.stdout and "HANDOFF.md assente" in r.stdout
    assert "NON attivi" in r.stdout


def test_activates_git_hooks_path(tmp_path):
    dst = make_copy(tmp_path)
    (dst / "scripts" / "git-hooks").mkdir(parents=True)
    (dst / "scripts" / "git-hooks" / "pre-commit").write_text("#!/bin/sh\n", encoding="utf-8")
    r = run(dst)
    assert "Hook Git pre-commit: attivi" in r.stdout
    out = subprocess.run(["git", "-C", str(dst), "config", "--get", "core.hooksPath"], capture_output=True, text=True)
    assert out.stdout.strip() == "scripts/git-hooks"
