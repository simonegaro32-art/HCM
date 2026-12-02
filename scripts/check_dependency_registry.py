#!/usr/bin/env python3
"""Controllo del registro dipendenze (W-ARC-014, ARC-DES-004, DEC-16).

Senza opzioni: ogni pacchetto fissato (`nome==versione`) nei lockfile elencati in
project/dependencies.toml deve essere registrato con la stessa versione e una licenza ammessa.
Con --installed: confronta anche la licenza dichiarata nei metadati dei pacchetti installati
nell'ambiente corrente (solo quelli registrati), se i metadati la esprimono in SPDX.
La licenza può essere un'espressione SPDX: ogni identificatore deve essere ammesso.
Voci npm (`ecosistema = "npm"`, hub web W-ARC-003): ogni dipendenza diretta dei package.json elencati in
`package_json` deve essere registrata con la stessa versione esatta; le indirette le controlla la CI del
frontend (npm audit, npm audit signatures, scripts/check_npm_licenses.py).
Nessuna rete. Exit 0 = conforme, 1 = difformità, 2 = registro illeggibile.
"""
from __future__ import annotations

import json
import re
import sys
import tomllib
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REGISTRY = ROOT / "project" / "dependencies.toml"
PIN = re.compile(r"^\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*==\s*([^\s;\\#]+)")
FIELDS = ("nome", "versione", "repository", "licenza", "ambito", "funzione", "alternative", "approvazione")


def license_ids(expr: str) -> list[str]:
    """Identificatori SPDX di un'espressione (es. "MIT AND PSF-2.0", "(Apache-2.0 OR BSD-2-Clause)")."""
    return [t for t in re.split(r"[\s()]+", expr) if t and t not in ("AND", "OR", "WITH")]


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(path: Path) -> list[tuple[str, str, int]]:
    out = []
    for i, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        m = PIN.match(line)
        if m:
            out.append((norm(m.group(1)), m.group(2), i))
    return out


def load(root: Path) -> dict:
    return tomllib.loads((root / "project" / "dependencies.toml").read_text(encoding="utf-8"))


def check(root: Path, reg: dict) -> list[str]:
    errors: list[str] = []
    allowed = set(reg.get("licenze_ammesse") or [])
    entries: dict[str, dict] = {}
    for e in reg.get("pacchetto") or []:
        missing = [f for f in FIELDS if not str(e.get(f, "")).strip()]
        label = e.get("nome", "?")
        if missing:
            errors.append(f"registro: voce {label} senza {', '.join(missing)}")
            continue
        if e["ambito"] not in ("dev", "runtime"):
            errors.append(f"registro: {label} ambito '{e['ambito']}' non valido (dev | runtime)")
        bad = [lic for lic in license_ids(e["licenza"]) if lic not in allowed] or (
            [] if license_ids(e["licenza"]) else [e["licenza"]]
        )
        if bad:
            errors.append(f"registro: {label} licenza '{', '.join(bad)}' non ammessa")
        if e.get("ecosistema", "pypi") not in ("pypi", "npm"):
            errors.append(f"registro: {label} ecosistema '{e['ecosistema']}' non valido (pypi | npm)")
        # npm: più progetti (hub web, app Android) possono fissare versioni diverse dello stesso
        # pacchetto (es. react, vincolato da react-native): una voce per nome e versione.
        key = norm(e["nome"]) if e.get("ecosistema", "pypi") == "pypi" else f"npm:{e['nome']}@{e['versione']}"
        if key in entries:
            errors.append(f"registro: {label} registrato due volte")
        entries[key] = e
    files: list[Path] = []
    for pattern in reg.get("lockfile") or []:
        files.extend(sorted(root.glob(pattern)))
    for f in files:
        rel = f.relative_to(root).as_posix()
        for name, version, line in pins(f):
            e = entries.get(name)
            if e is None:
                errors.append(f"{rel}:{line}: {name}=={version} non registrato in project/dependencies.toml")
            elif e["versione"] != version:
                errors.append(f"{rel}:{line}: {name}=={version} ma il registro dice {e['versione']}")
    for pattern in reg.get("package_json") or []:
        for f in sorted(root.glob(pattern)):
            rel = f.relative_to(root).as_posix()
            pkg = json.loads(f.read_text(encoding="utf-8"))
            for sezione in ("dependencies", "devDependencies"):
                for name, version in (pkg.get(sezione) or {}).items():
                    registrate = sorted(v["versione"] for k, v in entries.items() if k.startswith(f"npm:{name}@"))
                    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
                        errors.append(f"{rel}: {name} '{version}' non è una versione esatta")
                    elif not registrate:
                        errors.append(f"{rel}: {name}@{version} non registrato in project/dependencies.toml")
                    elif version not in registrate:
                        errors.append(f"{rel}: {name}@{version} ma il registro dice {', '.join(registrate)}")
    return errors


def spdx_of(dist: metadata.Distribution) -> str | None:
    expr = dist.metadata.get("License-Expression")
    return expr.strip() if expr else None


def check_installed(reg: dict) -> list[str]:
    errors = []
    for e in reg.get("pacchetto") or []:
        if e.get("ecosistema", "pypi") != "pypi":
            continue
        try:
            dist = metadata.distribution(e["nome"])
        except metadata.PackageNotFoundError:
            continue
        if dist.version != e["versione"]:
            errors.append(f"installato {e['nome']} {dist.version}, registro {e['versione']}")
        spdx = spdx_of(dist)
        if spdx and spdx != e["licenza"]:
            errors.append(f"{e['nome']}: metadati License-Expression '{spdx}', registro '{e['licenza']}'")
        print(f"  {e['nome']} {dist.version}: registro {e['licenza']}, metadati {spdx or 'non SPDX'}")
    return errors


def main(argv: list[str]) -> int:
    try:
        reg = load(ROOT)
    except (OSError, tomllib.TOMLDecodeError) as exc:
        print(f"Registro dipendenze illeggibile: {exc}", file=sys.stderr)
        return 2
    errors = check(ROOT, reg)
    if "--installed" in argv:
        errors += check_installed(reg)
    for e in errors:
        print(f"ERRORE {e}")
    if errors:
        print(f"Registro dipendenze: {len(errors)} difformità. Aggiorna project/dependencies.toml in una PR del titolare.")
        return 1
    print(f"Registro dipendenze: conforme ({len(reg.get('pacchetto') or [])} voci).")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
