#!/usr/bin/env python3
"""Controllo della catena di fornitura delle dipendenze (DEC-16; controllo librerie 2026-12-02).

Per ogni voce di project/dependencies.toml:
1. Firma di provenienza (PyPI, attestazioni Sigstore): se la voce ha `firmata = true`, OGNI file
   pubblicato di quella versione deve avere una firma il cui repository coincide con `repository`.
   Una firma sparita o di un altro repository fa fallire (pacchetto sostituito o progetto dirottato).
   Le voci non firmate che ora hanno una firma vengono segnalate per aggiornare il registro.
   Voci con `ecosistema = "npm"` (hub web, W-ARC-003): attestazione SLSA del registro npm, il cui
   repository di build deve coincidere con `repository`; le firme del registro di TUTTI i pacchetti npm
   (anche indiretti) le verifica `npm audit signatures` nel job frontend.
2. OpenSSF Scorecard del repository: sotto `scorecard_minimo`, o assente, serve `eccezione_scorecard`.

Richiede rete verso pypi.org e api.securityscorecards.dev (in CI). Errori di rete => fallimento.
Exit 0 = conforme, 1 = difformità, 2 = registro illeggibile.
"""
from __future__ import annotations

import base64
import concurrent.futures as cf
import json
import sys
import tomllib
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
UA = {"Accept": "application/json", "User-Agent": "hcm-supply-chain-check"}


SCORECARD_TENTATIVI_404 = 4
SCORECARD_ATTESA_404 = 10.0


class NotFound(Exception):
    pass


def get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=30) as res:
                return json.load(res)
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                raise NotFound(url) from None
            if attempt == 2:
                raise
        except (urllib.error.URLError, TimeoutError):
            if attempt == 2:
                raise
    raise RuntimeError("irraggiungibile")


def publisher_repos(provenance: dict) -> set[str]:
    repos = set()
    for bundle in provenance.get("attestation_bundles") or []:
        pub = bundle.get("publisher") or {}
        if pub.get("repository"):
            repos.add(f"github.com/{pub['repository']}".lower())
    return repos


def check_provenance(e: dict) -> tuple[list[str], list[str]]:
    name, version, repo = e["nome"], e["versione"], e["repository"].lower()
    files = get_json(f"https://pypi.org/pypi/{urllib.parse.quote(name)}/{version}/json")["urls"]
    signed, wrong, unsigned = 0, [], 0
    for f in files:
        try:
            prov = get_json(f"https://pypi.org/integrity/{name}/{version}/{f['filename']}/provenance")
        except NotFound:
            unsigned += 1
            continue
        if repo in publisher_repos(prov):
            signed += 1
        else:
            wrong.append(f"{f['filename']} firmato da {sorted(publisher_repos(prov))}")
    errors, notes = [], []
    if wrong:
        errors.append(f"{name} {version}: firma da un repository diverso da {repo}: {wrong[0]}")
    if e.get("firmata") and unsigned:
        errors.append(f"{name} {version}: registrato come firmato ma {unsigned}/{len(files)} file senza firma")
    if not e.get("firmata") and signed == len(files) and files:
        notes.append(f"{name} {version}: ora tutti i file sono firmati da {repo}: aggiungere firmata = true")
    return errors, notes


def check_provenance_npm(e: dict) -> tuple[list[str], list[str]]:
    name, version, repo = e["nome"], e["versione"], e["repository"].lower()
    meta = get_json(f"https://registry.npmjs.org/{urllib.parse.quote(name, safe='@')}/{version}")
    url = (meta.get("dist") or {}).get("attestations", {}).get("url")
    repos: set[str] = set()
    if url:
        for att in get_json(url).get("attestations") or []:
            if att.get("predicateType") != "https://slsa.dev/provenance/v1":
                continue
            payload = json.loads(base64.b64decode(att["bundle"]["dsseEnvelope"]["payload"]))
            wf = payload["predicate"]["buildDefinition"]["externalParameters"]["workflow"]
            repos.add(wf["repository"].lower().removeprefix("https://"))
    errors, notes = [], []
    if repos and repo not in repos:
        errors.append(f"{name} {version}: provenienza da un repository diverso da {repo}: {sorted(repos)}")
    if e.get("firmata") and not repos:
        errors.append(f"{name} {version}: registrato come firmato ma senza attestazione di provenienza")
    if not e.get("firmata") and repo in repos:
        notes.append(f"{name} {version}: ora ha provenienza da {repo}: aggiungere firmata = true")
    return errors, notes


def check_scorecard(e: dict, minimum: float) -> tuple[list[str], list[str]]:
    repo = e["repository"]
    # L'API di Scorecard a volte risponde 404 per un repository che ha un punteggio (osservato il
    # 2026-12-03 su certifi e vite-plugin-react, presenti il giorno prima): si riprova prima di
    # dichiararlo assente. Se resta assente, serve comunque l'eccezione: la soglia non cambia.
    score = None
    for tentativo in range(SCORECARD_TENTATIVI_404):
        try:
            score = get_json(f"https://api.securityscorecards.dev/projects/{repo}").get("score")
            break
        except NotFound:
            if tentativo < SCORECARD_TENTATIVI_404 - 1:
                time.sleep(SCORECARD_ATTESA_404)
    label = "assente" if score is None else f"{score:.1f}"
    if score is not None and score >= minimum:
        return [], [f"{e['nome']}: Scorecard {label}"]
    if e.get("eccezione_scorecard"):
        return [], [f"{e['nome']}: Scorecard {label}, eccezione registrata: {e['eccezione_scorecard']}"]
    return [f"{e['nome']}: Scorecard {label} sotto {minimum} senza eccezione_scorecard ({repo})"], []


def run(entry: dict, minimum: float) -> tuple[list[str], list[str]]:
    try:
        e1, n1 = check_provenance_npm(entry) if entry.get("ecosistema") == "npm" else check_provenance(entry)
        e2, n2 = check_scorecard(entry, minimum)
    except Exception as exc:  # rete o formato: fail closed
        return [f"{entry['nome']}: controllo non eseguito ({exc.__class__.__name__}: {exc})"], []
    return e1 + e2, n1 + n2


def main() -> int:
    try:
        reg = tomllib.loads((ROOT / "project" / "dependencies.toml").read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"Registro illeggibile: {exc}", file=sys.stderr)
        return 2
    minimum = float(reg.get("scorecard_minimo", 5.0))
    entries = reg.get("pacchetto") or []
    errors: list[str] = []
    with cf.ThreadPoolExecutor(max_workers=8) as pool:
        for errs, notes in pool.map(lambda e: run(e, minimum), entries):
            errors += errs
            for n in notes:
                print(f"  {n}")
    for err in errors:
        print(f"ERRORE {err}")
    signed = sum(1 for e in entries if e.get("firmata"))
    print(f"Catena di fornitura: {len(entries)} voci, {signed} con firma verificata, {len(errors)} difformità.")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
