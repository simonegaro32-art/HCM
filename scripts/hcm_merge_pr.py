#!/usr/bin/env python3
"""Merge controllato di una PR da parte dell'agente principale (DEC-14, esteso da DEC-20).

Unico modo ammesso per un agente di unire una PR. Unisce solo se:
- la PR è aperta, non è una bozza, punta a `main` e GitHub la dichiara unibile senza conflitti;
- il check `ci-ok` è completato con esito `success` sullo SHA di testa;
- la PR non modifica la baseline (`docs/baseline-1.1/`, sola lettura).
Le PR che toccano file di governance (quelli protetti da HK-02) si uniscono anch'esse (DEC-20): lo script
le elenca nell'esito, così restano tracciate.
Il merge usa lo SHA verificato, così un push arrivato dopo il controllo fa fallire il merge.
Rilasci, tag e pubblicazione finale restano vietati agli agenti (HK-02).

Uso: python3 scripts/hcm_merge_pr.py <numero PR> [--dry-run]
"""
from __future__ import annotations

import json
import subprocess
import sys

REPO = "simonegaro32-art/hcm"
# Stessi percorsi protetti di HK-02 (.claude/hooks/pre_tool_use.py).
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


BASELINE = "docs/baseline-1.1/"


def is_protected(path: str) -> bool:
    return any(path == p.rstrip("/") or (p.endswith("/") and path.startswith(p)) for p in PROTECTED)


def problems(pr: dict, check_runs: list[dict], files: list[str]) -> list[str]:
    """Restituisce i motivi per cui la PR NON si può unire (lista vuota = unibile)."""
    out = []
    if pr.get("state") != "open":
        out.append("la PR non è aperta")
    if pr.get("draft"):
        out.append("la PR è una bozza")
    if (pr.get("base") or {}).get("ref") != "main":
        out.append("la PR non punta a main")
    if pr.get("mergeable") is not True or pr.get("mergeable_state") != "clean":
        out.append(f"GitHub non la dichiara unibile (mergeable_state={pr.get('mergeable_state')})")
    ci = [c for c in check_runs if c.get("name") == "ci-ok"]
    if not ci:
        out.append("check ci-ok assente sullo SHA di testa")
    elif any(c.get("status") != "completed" or c.get("conclusion") != "success" for c in ci):
        out.append("check ci-ok non verde sullo SHA di testa")
    base = [f for f in files if f.startswith(BASELINE)]
    if base:
        out.append("modifica la baseline (sola lettura): " + ", ".join(base[:5]))
    if not files:
        out.append("elenco dei file della PR vuoto o non leggibile")
    return out


def gh(*args: str) -> object:
    res = subprocess.run(["gh", "api", *args], capture_output=True, text=True, timeout=60)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or "gh api fallito")
    return json.loads(res.stdout or "null")


def main(argv: list[str]) -> int:
    if not argv or not argv[0].isdigit():
        print(__doc__, file=sys.stderr)
        return 2
    n, dry = argv[0], "--dry-run" in argv[1:]
    try:
        pr = gh(f"repos/{REPO}/pulls/{n}")
        sha = pr["head"]["sha"]
        runs = gh(f"repos/{REPO}/commits/{sha}/check-runs?per_page=100")["check_runs"]
        files: list[str] = []
        for page in range(1, 31):
            batch = gh(f"repos/{REPO}/pulls/{n}/files?per_page=100&page={page}")
            files += [f["filename"] for f in batch] + [f["previous_filename"] for f in batch if f.get("previous_filename")]
            if len(batch) < 100:
                break
    except (RuntimeError, KeyError, TypeError, ValueError) as exc:
        print(f"hcm_merge_pr: impossibile verificare la PR #{n} ({exc}); merge NON eseguito", file=sys.stderr)
        return 1
    reasons = problems(pr, runs, files)
    if reasons:
        print(f"hcm_merge_pr: PR #{n} NON unita:\n- " + "\n- ".join(reasons), file=sys.stderr)
        return 1
    if dry:
        print(f"hcm_merge_pr: PR #{n} unibile (sha {sha[:7]}); --dry-run, nessun merge")
        return 0
    try:
        res = gh("-X", "PUT", f"repos/{REPO}/pulls/{n}/merge", "-f", "merge_method=merge", "-f", f"sha={sha}")
    except RuntimeError as exc:
        print(f"hcm_merge_pr: merge della PR #{n} rifiutato da GitHub ({exc})", file=sys.stderr)
        return 1
    gov = [f for f in files if is_protected(f)]
    nota = f"; file di governance (DEC-20): {', '.join(gov)}" if gov else ""
    print(f"hcm_merge_pr: PR #{n} unita ({(res or {}).get('sha', '?')[:7]}){nota}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
