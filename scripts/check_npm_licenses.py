#!/usr/bin/env python3
"""Licenze di TUTTI i pacchetti npm installati (dirette e indirette) dell'hub web (W-ARC-003; DEC-09/16).

Legge `<cartella>/node_modules/**/package.json` dopo `npm ci` e confronta il campo `license` (SPDX,
anche espressioni con OR/AND) con `licenze_ammesse` di project/dependencies.toml. Con OR basta una
licenza ammessa; con AND servono tutte. Licenza assente o non SPDX = errore. Nessuna rete.
Uso: python3 scripts/check_npm_licenses.py frontend      Exit 0 = conforme, 1 = difformità.
"""
from __future__ import annotations

import json
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def ammessa(expr: str, allowed: set[str]) -> bool:
    expr = expr.strip()
    if expr.startswith("(") and expr.endswith(")"):
        expr = expr[1:-1]
    if " OR " in expr:
        return any(ammessa(p, allowed) for p in expr.split(" OR "))
    if " AND " in expr:
        return all(ammessa(p, allowed) for p in expr.split(" AND "))
    return expr.strip("() ") in allowed


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__, file=sys.stderr)
        return 2
    reg = tomllib.loads((ROOT / "project" / "dependencies.toml").read_text(encoding="utf-8"))
    allowed = set(reg.get("licenze_ammesse") or [])
    moduli = ROOT / argv[0] / "node_modules"
    if not moduli.is_dir():
        print(f"ERRORE {moduli} assente: eseguire prima npm ci")
        return 1
    errors, visti = [], 0
    for manifest in sorted(moduli.rglob("package.json")):
        cartella = manifest.parent
        # Solo la radice di ogni pacchetto: node_modules/<nome> o node_modules/@scope/<nome>.
        radice = cartella.parent.name == "node_modules" or (
            cartella.parent.name.startswith("@") and cartella.parent.parent.name == "node_modules"
        )
        if not radice:
            continue
        dati = json.loads(manifest.read_text(encoding="utf-8"))
        if "name" not in dati or "version" not in dati:
            continue
        visti += 1
        lic = dati.get("license")
        if isinstance(lic, dict):
            lic = lic.get("type")
        if not isinstance(lic, str) or not ammessa(lic, allowed):
            errors.append(f"{dati['name']}@{dati['version']}: licenza {lic!r} non ammessa")
    for e in errors:
        print(f"ERRORE {e}")
    print(f"Licenze npm: {visti} pacchetti, {len(errors)} difformità.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
