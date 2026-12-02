#!/usr/bin/env python3
"""HK-02 — PreToolUse: perimetro di scrittura e operazioni Git/GitHub sensibili.

Contratto (HCM-16 §16.7.1):
- input JSON su stdin (formato hook Claude Code); input non valido => blocco (fail closed);
- exit 0 = consentito, exit 2 = bloccato (motivo breve su stderr, restituito all'agente);
- nessuna rete, nessun eval, nessun segreto nell'output.

Non è una sandbox: è feedback rapido. Il gate vero resta la CI e la review umana.
Merge: solo tramite scripts/hcm_merge_pr.py (DEC-14). Rilasci e tag: solo il titolare.
Le modifiche ai file di governance richiedono HCM_ALLOW_GOVERNANCE_EDIT=1 impostata
dal titolare all'avvio della sessione (non dall'agente).
"""
from __future__ import annotations

import json
import os
import re
import shlex
import sys
from pathlib import Path

WRITE_TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}

# Percorsi protetti, relativi alla radice del repo (prefissi di directory o file esatti).
PROTECTED = (
    "docs/baseline-1.1/",
    ".github/",
    ".claude/",
    "AGENTS.md",
    "CLAUDE.md",
    "tests/rls/",
    "scripts/git-hooks/",
    "scripts/check_baseline.sh",
    "scripts/hcm_merge_pr.py",
    "requirements-dev.txt",
    "project/tools-register.yaml",
    "project/dependencies.toml",
    "scripts/check_dependency_registry.py",
    "scripts/check_supply_chain.py",
    "VERSION",
)
ALWAYS_DENIED = (".git/",)

# Comandi Bash bloccati (feedback, non isolamento: HCM-16 §16.7.1).
BASH_RULES = (
    (re.compile(r"--no-verify\b"), "bypass degli hook Git (--no-verify) non ammesso"),
    (re.compile(r"\bgit\s+push\b[^\n;&|]*(\s-f\b|--force\b|--force-with-lease\b|\s\+\S)"), "push forzato non ammesso"),
    (re.compile(r"\bgit\s+push\b[^\n;&|]*\b(origin\s+)?(HEAD:)?(refs/heads/)?main\b"), "push diretto su main non ammesso: usa una PR"),
    # Merge solo tramite scripts/hcm_merge_pr.py, che verifica ci-ok e governance (DEC-14).
    (re.compile(r"\bgh\s+pr\s+merge\b"), "merge diretto non ammesso: usa scripts/hcm_merge_pr.py (DEC-14)"),
    (re.compile(r"\bgh\s+api\b.*\b(pulls/\d+/merge|/merges)\b"), "merge via API diretto non ammesso: usa scripts/hcm_merge_pr.py (DEC-14)"),
    # Pubblicazione finale riservata al titolare (DEC-14): niente release, tag remoti o deployment.
    (re.compile(r"\bgh\s+release\b"), "rilascio riservato al titolare (DEC-14)"),
    (re.compile(r"\bgh\s+api\b.*/(releases|deployments)\b"), "rilascio o deployment riservato al titolare (DEC-14)"),
    (re.compile(r"\bgit\s+push\b[^\n;&|]*(--tags\b|--follow-tags\b|\brefs/tags/)"), "push di tag riservato al titolare (DEC-14)"),
    (re.compile(r"\bgit\s+config\b[^\n;&|]*core\.hooksPath"), "modifica di core.hooksPath non ammessa (la imposta SessionStart)"),
    (re.compile(r"\bgit\s+(commit|merge|rebase)\b[^\n;&|]*\s-n\b"), "bypass degli hook Git (-n) non ammesso"),
)


def deny(reason: str) -> int:
    print(f"HCM HK-02 bloccato: {reason}", file=sys.stderr)
    return 2


def repo_root(payload: dict) -> Path:
    base = os.environ.get("CLAUDE_PROJECT_DIR") or payload.get("cwd") or os.getcwd()
    return Path(base).resolve()


def check_path(raw: str, root: Path) -> str | None:
    if not isinstance(raw, str) or not raw or "\x00" in raw:
        return "percorso mancante o non valido"
    p = Path(raw)
    if not p.is_absolute():
        p = root / p
    # resolve() segue i symlink esistenti: un link interno che punta fuori viene rilevato.
    resolved = p.resolve()
    try:
        rel = resolved.relative_to(root).as_posix()
    except ValueError:
        return f"scrittura fuori dal repository ({resolved})"
    # Worktree degli agenti (.claude/worktrees/<nome>/, isolation: worktree): il perimetro si applica
    # relativo al worktree, così i file di governance del worktree restano protetti (DEC-11).
    m = re.match(r"^\.claude/worktrees/[^/]+/(.+)$", rel)
    if m:
        rel = m.group(1)
    for prefix in ALWAYS_DENIED:
        if rel == prefix.rstrip("/") or rel.startswith(prefix):
            return f"scrittura in {prefix} non ammessa"
    if os.environ.get("HCM_ALLOW_GOVERNANCE_EDIT") == "1":
        return None
    for prefix in PROTECTED:
        if rel == prefix.rstrip("/") or (prefix.endswith("/") and rel.startswith(prefix)):
            return (
                f"{rel} è un file di governance/gate protetto; serve una sessione autorizzata dal "
                "titolare (HCM_ALLOW_GOVERNANCE_EDIT=1)"
            )
    return None


def check_bash(cmd: str) -> str | None:
    if not isinstance(cmd, str):
        return "comando non valido"
    try:
        normalized = " ".join(shlex.split(cmd, posix=True))
    except ValueError:
        normalized = cmd
    for text in {cmd, normalized}:
        for rx, reason in BASH_RULES:
            if rx.search(text):
                return reason
    return None


def main() -> int:
    try:
        payload = json.loads(sys.stdin.read() or "")
        if not isinstance(payload, dict):
            raise ValueError("payload non oggetto")
        tool = payload["tool_name"]
        tool_input = payload.get("tool_input") or {}
        if not isinstance(tool_input, dict):
            raise ValueError("tool_input non oggetto")
    except (ValueError, KeyError, TypeError) as exc:
        return deny(f"input hook non valido ({exc.__class__.__name__}); fail closed")

    root = repo_root(payload)
    if tool in WRITE_TOOLS:
        raw = tool_input.get("file_path") or tool_input.get("notebook_path")
        reason = check_path(raw, root)
        return deny(reason) if reason else 0
    if tool == "Bash":
        reason = check_bash(tool_input.get("command"))
        return deny(reason) if reason else 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
