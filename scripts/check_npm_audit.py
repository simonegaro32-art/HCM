#!/usr/bin/env python3
"""npm audit con eccezioni a scadenza (W-ARC-004; scelta del titolare del 2026-12-02).

Uso: check_npm_audit.py <progetto> [--audit-json FILE] [--oggi AAAA-MM-GG]
Senza --audit-json esegue `npm audit --json` nella cartella <progetto>.
Le eccezioni sono in project/npm_audit_eccezioni.toml. Exit 0 = conforme, 1 = difformità, 2 = errore.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRO = ROOT / "project" / "npm_audit_eccezioni.toml"
DURATA_MASSIMA = dt.timedelta(days=31)
CAMPI = ("progetto", "avviso", "pacchetto", "percorso", "motivo", "registrata", "scadenza", "approvazione")


def avvisi(audit: dict) -> set[tuple[str, str]]:
    """Coppie (pacchetto, GHSA) degli avvisi diretti (le voci "via" che sono oggetti)."""
    trovati: set[tuple[str, str]] = set()
    for nome, vuln in (audit.get("vulnerabilities") or {}).items():
        for via in vuln.get("via") or []:
            if isinstance(via, dict):
                ghsa = str(via.get("url", "")).rstrip("/").rsplit("/", 1)[-1]
                trovati.add((via.get("name") or nome, ghsa))
    return trovati


def controlla(progetto: str, audit: dict, registro: dict, oggi: dt.date) -> list[str]:
    errori: list[str] = []
    eccezioni: dict[tuple[str, str], dict] = {}
    for e in registro.get("eccezione") or []:
        if e.get("progetto") != progetto:
            continue
        mancanti = [c for c in CAMPI if not str(e.get(c, "")).strip()]
        chiave = (e.get("pacchetto", "?"), e.get("avviso", "?"))
        if mancanti:
            errori.append(f"eccezione {chiave}: mancano {', '.join(mancanti)}")
            continue
        try:
            registrata = dt.date.fromisoformat(e["registrata"])
            scadenza = dt.date.fromisoformat(e["scadenza"])
        except ValueError:
            errori.append(f"eccezione {chiave}: date non valide")
            continue
        if scadenza - registrata > DURATA_MASSIMA:
            errori.append(f"eccezione {chiave}: scadenza oltre {DURATA_MASSIMA.days} giorni dalla registrazione")
        if oggi > scadenza:
            errori.append(f"eccezione {chiave}: SCADUTA il {scadenza}: aggiornare la libreria, non la data")
        if chiave in eccezioni:
            errori.append(f"eccezione {chiave}: registrata due volte")
        eccezioni[chiave] = e
    trovati = avvisi(audit)
    vulnerabili = audit.get("vulnerabilities") or {}
    for pacchetto, ghsa in sorted(trovati & eccezioni.keys()):
        if (vulnerabili.get(pacchetto) or {}).get("isDirect"):
            errori.append(f"eccezione ({pacchetto!r}, {ghsa!r}): dipendenza diretta, eccezione non ammessa")
    for chiave in sorted(trovati - eccezioni.keys()):
        errori.append(f"{progetto}: avviso {chiave[1]} su {chiave[0]} senza eccezione")
    for chiave in sorted(eccezioni.keys() - trovati):
        errori.append(f"eccezione {chiave}: avviso non più presente, togliere la voce")
    return errori


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("progetto")
    p.add_argument("--audit-json", type=Path)
    p.add_argument("--oggi", type=dt.date.fromisoformat, default=dt.date.today())
    a = p.parse_args(argv)
    try:
        if a.audit_json:
            testo = a.audit_json.read_text(encoding="utf-8")
        else:
            # npm audit esce con 1 quando trova avvisi: conta solo il JSON.
            testo = subprocess.run(["npm", "audit", "--json"], cwd=ROOT / a.progetto,
                                   capture_output=True, text=True, timeout=300).stdout
        audit = json.loads(testo)
        if "error" in audit:
            raise ValueError(audit["error"])
        registro = tomllib.loads(REGISTRO.read_text(encoding="utf-8"))
    except Exception as exc:  # fail closed
        print(f"ERRORE: audit o registro illeggibile: {exc}")
        return 2
    errori = controlla(a.progetto, audit, registro, a.oggi)
    totale = (audit.get("metadata") or {}).get("vulnerabilities", {}).get("total", "?")
    for e in errori:
        print(f"ERRORE {e}")
    coperti = len(avvisi(audit))
    print(f"npm audit {a.progetto}: {totale} pacchetti segnalati, {coperti} avvisi, {len(errori)} difformità")
    return 1 if errori else 0


if __name__ == "__main__":
    sys.exit(main())
