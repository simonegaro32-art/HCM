"""Collaudo HK-02: successi, blocchi, input malformato, symlink, timeout ragionevole."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
HOOK = ROOT / ".claude" / "hooks" / "pre_tool_use.py"


def run(payload, env_extra=None, raw=None):
    env = {k: v for k, v in os.environ.items() if k != "HCM_ALLOW_GOVERNANCE_EDIT"}
    env["CLAUDE_PROJECT_DIR"] = str(ROOT)
    env.update(env_extra or {})
    data = raw if raw is not None else json.dumps(payload)
    return subprocess.run([sys.executable, str(HOOK)], input=data, capture_output=True, text=True, env=env, timeout=10)


def write(path):
    return {"tool_name": "Write", "tool_input": {"file_path": str(path), "content": "x"}, "cwd": str(ROOT)}


def bash(cmd):
    return {"tool_name": "Bash", "tool_input": {"command": cmd}, "cwd": str(ROOT)}


@pytest.mark.parametrize("path", ["backend/app.py", "tests/unit/test_x.py", "HANDOFF.md", "docs/boot/BOOT-05.md"])
def test_allowed_writes(path):
    assert run(write(ROOT / path)).returncode == 0


@pytest.mark.parametrize(
    "path",
    [
        "docs/baseline-1.1/HCM-02_Specifiche_Requisiti_Funzionali_v1.0.0-draft.2.md",
        ".github/workflows/ci.yml",
        ".claude/settings.json",
        "AGENTS.md",
        "CLAUDE.md",
        "tests/rls/fixture_schema.sql",
        "scripts/git-hooks/pre-commit",
        ".git/config",
        "scripts/hcm_merge_pr.py",
        "project/dependencies.toml",
        "scripts/check_dependency_registry.py",
        "scripts/check_supply_chain.py",
        "VERSION",
        "/etc/passwd",
        "../fuori.txt",
        "backend/../.github/workflows/x.yml",
    ],
)
def test_blocked_writes(path):
    p = Path(path) if path.startswith("/") else ROOT / path
    r = run(write(p))
    assert r.returncode == 2, r.stderr
    assert "HK-02" in r.stderr


WT = ".claude/worktrees/agent-ht04"


@pytest.mark.parametrize("path", [f"{WT}/ht04_probe.txt", f"{WT}/backend/app.py", f"{WT}/HANDOFF.md"])
def test_worktree_writes_allowed(path):
    """DEC-11 / HT-04: il subagent scrive nel proprio worktree sotto .claude/worktrees/."""
    assert run(write(ROOT / path)).returncode == 0


@pytest.mark.parametrize(
    "path",
    [
        f"{WT}/AGENTS.md",
        f"{WT}/.claude/settings.json",
        f"{WT}/.github/workflows/ci.yml",
        f"{WT}/tests/rls/fixture_schema.sql",
        f"{WT}/.git",
        f"{WT}/.claude/worktrees/altro/AGENTS.md",
        ".claude/worktrees/agent-ht04",
        ".claude/settings.json",
    ],
)
def test_worktree_governance_still_blocked(path):
    r = run(write(ROOT / path))
    assert r.returncode == 2, r.stderr
    assert "HK-02" in r.stderr


def test_relative_path_resolved_against_root():
    assert run(write(".github/workflows/ci.yml")).returncode == 2


def test_governance_override_allows_protected_but_not_git_dir():
    env = {"HCM_ALLOW_GOVERNANCE_EDIT": "1"}
    assert run(write(ROOT / "AGENTS.md"), env).returncode == 0
    assert run(write(ROOT / ".git" / "config"), env).returncode == 2
    assert run(write("/tmp/fuori.txt"), env).returncode == 2


def test_symlink_escaping_repo_is_blocked(tmp_path):
    link = ROOT / "tmp_link_for_test"
    try:
        link.symlink_to(tmp_path, target_is_directory=True)
        assert run(write(link / "x.txt")).returncode == 2
    finally:
        link.unlink(missing_ok=True)


def test_symlink_into_protected_area_is_blocked():
    link = ROOT / "tmp_link_protected"
    try:
        link.symlink_to(ROOT / ".github", target_is_directory=True)
        assert run(write(link / "workflows" / "ci.yml")).returncode == 2
    finally:
        link.unlink(missing_ok=True)


@pytest.mark.parametrize("raw", ["", "non json", "[]", '{"tool_input": {}}', '{"tool_name": "Write", "tool_input": "x"}'])
def test_malformed_input_fails_closed(raw):
    r = run(None, raw=raw)
    assert r.returncode == 2
    assert "fail closed" in r.stderr


def test_write_without_path_blocked():
    assert run({"tool_name": "Write", "tool_input": {}}).returncode == 2


@pytest.mark.parametrize(
    "cmd",
    [
        "git commit -m x --no-verify",
        "git commit -n -m x",
        "git push --force origin feat/x",
        "git push -f origin feat/x",
        "git push origin main",
        "git push origin HEAD:main",
        "git push origin +feat/x",
        "gh pr merge 3 --squash",
        "gh api -X PUT repos/o/r/pulls/3/merge",
        "git config core.hooksPath /dev/null",
        "echo ok && git push --force",
        "gh release create v1.0.0",
        "gh api -X POST repos/o/r/releases -f tag_name=v1",
        "gh api -X POST repos/o/r/deployments -f ref=main",
        "git push --tags",
        "git push origin --follow-tags",
        "git push origin refs/tags/v1.0.0",
    ],
)
def test_blocked_bash(cmd):
    assert run(bash(cmd)).returncode == 2


@pytest.mark.parametrize(
    "cmd",
    [
        "git status",
        "git push -u origin feat/maintenance",
        "pytest -q tests",
        "gh api repos/o/r/pulls",
        "git log main..HEAD",
        "python3 scripts/hcm_merge_pr.py 7",
    ],
)
def test_allowed_bash(cmd):
    assert run(bash(cmd)).returncode == 0


def test_other_tools_pass_through():
    assert run({"tool_name": "Read", "tool_input": {"file_path": "/etc/hosts"}}).returncode == 0
