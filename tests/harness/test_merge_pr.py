"""Collaudo di scripts/hcm_merge_pr.py (DEC-14): l'agente unisce solo PR verdi e senza file di governance."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("hcm_merge_pr", ROOT / "scripts" / "hcm_merge_pr.py")
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)

PR = {"state": "open", "draft": False, "base": {"ref": "main"}, "mergeable": True, "mergeable_state": "clean"}
GREEN = [{"name": "ci-ok", "status": "completed", "conclusion": "success"}]
DOCS = ["HANDOFF.md", "docs/boot/x.md", "backend/app.py"]


def test_green_docs_pr_mergeable():
    assert mp.problems(PR, GREEN, DOCS) == []


def test_red_ci_refused():
    red = [{"name": "ci-ok", "status": "completed", "conclusion": "failure"}]
    assert any("ci-ok" in r for r in mp.problems(PR, red, DOCS))


def test_running_or_missing_ci_refused():
    running = [{"name": "ci-ok", "status": "in_progress", "conclusion": None}]
    assert mp.problems(PR, running, DOCS)
    assert mp.problems(PR, [{"name": "gitleaks", "status": "completed", "conclusion": "success"}], DOCS)


def test_governance_files_refused():
    for f in ["AGENTS.md", "CLAUDE.md", ".claude/settings.json", ".github/workflows/ci.yml",
              "tests/rls/x.sql", "scripts/hcm_merge_pr.py", "project/tools-register.yaml",
              "project/dependencies.toml", "scripts/check_dependency_registry.py", "scripts/check_supply_chain.py", "VERSION"]:
        assert any("governance" in r for r in mp.problems(PR, GREEN, DOCS + [f])), f


def test_pr_state_refused():
    assert mp.problems({**PR, "draft": True}, GREEN, DOCS)
    assert mp.problems({**PR, "state": "closed"}, GREEN, DOCS)
    assert mp.problems({**PR, "base": {"ref": "release"}}, GREEN, DOCS)
    assert mp.problems({**PR, "mergeable_state": "dirty"}, GREEN, DOCS)
    assert mp.problems({**PR, "mergeable": None}, GREEN, DOCS)


def test_empty_file_list_refused():
    assert mp.problems(PR, GREEN, [])


def test_protected_list_matches_hook():
    hook = (ROOT / ".claude" / "hooks" / "pre_tool_use.py").read_text(encoding="utf-8")
    for p in mp.PROTECTED:
        assert f'"{p}"' in hook, p
