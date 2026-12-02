#!/usr/bin/env python3
"""HK-01 — SessionStart: contesto minimo di ripresa per l'agente.

Stampa (stdout => contesto della sessione): commit e branch, integrità baseline,
strumenti ammessi, prossima azione da HANDOFF.md. Attiva gli hook Git del repo
(core.hooksPath=scripts/git-hooks). Nessuna rete. Errori => avviso esplicito, mai PASS.
"""
from __future__ import annotations

import hashlib
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or Path(__file__).resolve().parents[2]).resolve()


def git(*args: str) -> str:
    try:
        out = subprocess.run(["git", "-C", str(ROOT), *args], capture_output=True, text=True, timeout=10)
        return out.stdout.strip() if out.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        return ""


def baseline_status() -> str:
    base = ROOT / "docs" / "baseline-1.1"
    sums = base / "SHA256SUMS.txt"
    if not sums.is_file():
        return "ASSENTE (SHA256SUMS.txt mancante) — tratta la baseline come non verificata"
    bad = []
    count = 0
    for line in sums.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^([0-9a-f]{64})\s+\*?(.+)$", line.strip())
        if not m:
            continue
        count += 1
        f = base / m.group(2)
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != m.group(1):
            bad.append(m.group(2))
    if bad:
        return f"ALTERATA ({len(bad)}/{count}: {', '.join(bad[:3])}) — NON modificare nulla, segnala al titolare"
    return f"OK ({count} file verificati)"


def next_action() -> str:
    h = ROOT / "HANDOFF.md"
    if not h.is_file():
        return "HANDOFF.md assente"
    for line in h.read_text(encoding="utf-8").splitlines():
        if line.startswith("next_action:"):
            return line.split(":", 1)[1].strip() or "(vuota)"
    return "(campo next_action non trovato)"


def main() -> int:
    hooks_ok = False
    if (ROOT / "scripts" / "git-hooks" / "pre-commit").is_file():
        hooks_ok = git("config", "core.hooksPath", "scripts/git-hooks") == "" and \
            git("config", "--get", "core.hooksPath") == "scripts/git-hooks"
    print("## Contesto HCM (HK-01)")
    print(f"- Commit: {git('rev-parse', '--short', 'HEAD') or 'sconosciuto'} su branch {git('branch', '--show-current') or '(detached)'}")
    print(f"- Baseline 1.1: {baseline_status()}")
    print(f"- Hook Git pre-commit: {'attivi' if hooks_ok else 'NON attivi — non committare finché non risolto'}")
    print("- Strumenti ammessi: vedi project/tools-register.yaml (solo stato ADMITTED). Nessun MCP.")
    print(f"- Prossima azione (HANDOFF.md): {next_action()}")
    print("- Regola: nessun codice applicativo prima del gate H0; merge solo con scripts/hcm_merge_pr.py e CI verde; niente rilasci (DEC-14).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
