#!/usr/bin/env python3
"""Controlla la mappa fra requisiti, scenari e prove (CA-ARC-019-01, CA-ARC-020-01; HCM-14 §16).

`docs/m11/mappa_prove.toml` dice, per ogni requisito di HCM-02 e per ogni scenario (UA, SY, FT, ST, LD e MT di HCM-14, ARCH-VAL
di HCM-05), quali prove lo coprono e che cosa manca. Qui si verifica che nessuna voce manchi o avanzi, che ogni prova citata esista davvero e
non sia disattivata, e che ogni lacuna abbia un motivo e chi la chiude. Non dice se le prove passano: quello lo dice la CI.

  python3 scripts/check_mappa_prove.py            # controlla; exit 1 se qualcosa non torna
  python3 scripts/check_mappa_prove.py --scrivi   # rifà anche docs/m11/Mappa_prove.md
  python3 scripts/check_mappa_prove.py --chiusura # exit 1 se resta una lacuna che tocca a M11
"""
from __future__ import annotations

import ast
import re
import sys
import tomllib
from collections import Counter
from collections.abc import Mapping
from functools import cache
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
BASELINE = ROOT / "docs" / "baseline-1.1"
MAPPA = ROOT / "docs" / "m11" / "mappa_prove.toml"
TABELLA = ROOT / "docs" / "m11" / "Mappa_prove.md"
REQUISITO = re.compile(r"^### (REQ-[A-Z]+-\d+) — (.+)$", re.M)
SCENARIO = re.compile(r"^\| ((?:UA|SY|FT|ST|LD|MT)-\d+)(?: [^|]*)? \| ([^|]+) \|", re.M)
PROVA_TS = re.compile(r"""^\s*(?:it|test)\(\s*(["'`])((?:\\.|(?!\1).)*)\1""", re.M)
# in TypeScript un gruppo spento o isolato non dice quali prove restano: nel dubbio non vale nessuna prova del file
SPENTE_TS = re.compile(
    r"^\s*(?:describe|it|test|test\.describe)\.(?:skip|only|todo|fixme|skipIf|runIf)\b(?:\.\w+)*\(\s*(?:[\"'`]|true|\)|!?\w+\)\()", re.M
)
COMMENTI_TS = re.compile(r"/\*.*?\*/|^\s*//[^\n]*", re.S | re.M)
COMMENTI_SCRIPT = re.compile(r"^\s*#.*$", re.M)
QUANDO = re.compile(r"M11 ondata [2-9]|M12|titolare")
ARCHITETTURA = re.compile(r"^\| (ARCH-VAL-\d+) \| ([^|]+) \|", re.M)


def _unico(nome: str, regola: re.Pattern[str]) -> dict[str, str]:
    (file,) = BASELINE.glob(f"{nome}_*.md")
    return {k: v.strip() for k, v in regola.findall(file.read_text(encoding="utf-8"))}


def attesi() -> dict[str, dict[str, str]]:
    return {"requisiti": _unico("HCM-02", REQUISITO), "scenari": _unico("HCM-14", SCENARIO) | _unico("HCM-05", ARCHITETTURA)}


def _spenta(nodo: ast.AST) -> bool:
    return any(isinstance(n, ast.Attribute) and n.attr in ("skip", "xfail") for n in ast.walk(nodo))


def _nomi_py(testo: str) -> frozenset[str]:
    corpo = ast.parse(testo).body
    for n in corpo:
        if isinstance(n, ast.Assign | ast.AnnAssign) and "pytestmark" in ast.unparse(n).split("=")[0] and n.value and _spenta(n.value):
            return frozenset()
    return frozenset(
        f.name
        for f in corpo
        if isinstance(f, ast.FunctionDef | ast.AsyncFunctionDef)
        and f.name.startswith("test_")
        and not any(_spenta(d) for d in f.decorator_list)
        and not any(isinstance(r, ast.Expr) and isinstance(r.value, ast.Call) and _spenta(r.value.func) for r in f.body)
    )


@cache
def nomi(file: Path) -> frozenset[str]:
    """I nomi delle prove attive di un file di test."""
    testo = file.read_text(encoding="utf-8")
    if file.suffix == ".py":
        return _nomi_py(testo)
    testo = COMMENTI_TS.sub("", testo)
    if SPENTE_TS.search(testo):
        return frozenset()
    return frozenset(re.sub(r"\\(.)", r"\1", n) for _, n in PROVA_TS.findall(testo))


def _di_test(percorso: str) -> bool:
    return bool(re.search(r"(?:^|/)test_\w+\.py$|\.(?:test|spec)\.tsx?$", percorso))


def prova_esiste(prova: str, radice: Path = ROOT) -> bool:
    """`file::nome della prova`; per gli script della CI `file::testo` di una riga che si esegue."""
    percorso, _, nome = prova.partition("::")
    file = radice / percorso
    if not nome or not file.is_file():
        return False
    return nome in (nomi(file) if _di_test(percorso) else COMMENTI_SCRIPT.sub("", file.read_text(encoding="utf-8")))


def errori(mappa: Mapping[str, Any], voci: Mapping[str, Mapping[str, str]], radice: Path = ROOT) -> list[str]:
    trovati = [f"sezione sconosciuta: {s}" for s in mappa if s not in voci]
    for sezione, previste in voci.items():
        scritte = mappa.get(sezione, {})
        trovati += [f"{k}: manca nella mappa" for k in previste if k not in scritte]
        trovati += [f"{k}: non esiste nella baseline" for k in scritte if k not in previste]
        for k, v in scritte.items():
            prove, copertura = v.get("prove", []), v.get("copertura")
            if set(v) - {"copertura", "prove", "manca", "quando"}:
                trovati.append(f"{k}: campo sconosciuto")
            if copertura not in ("completa", "parziale", "assente"):
                trovati.append(f"{k}: copertura non valida")
            if bool(prove) == (copertura == "assente"):
                trovati.append(f"{k}: «{copertura}» e {len(prove)} prove non stanno insieme")
            if len(set(prove)) != len(prove):
                trovati.append(f"{k}: una prova è ripetuta")
            if copertura == "completa" and ("manca" in v or "quando" in v):
                trovati.append(f"{k}: è completa ma dice che manca qualcosa")
            if copertura != "completa" and not (v.get("manca") and v.get("quando") and all(map(QUANDO.fullmatch, v["quando"]))):
                trovati.append(f"{k}: una lacuna vuole «manca» e «quando»")
            trovati += [f"{k}: prova inesistente o disattivata: {p}" for p in prove if not prova_esiste(p, radice)]
    return trovati


def _corta(prova: str) -> str:
    percorso, _, nome = prova.partition("::")
    return f"`{percorso.rsplit('/', 1)[-1]}`: {nome.removeprefix('test_').replace('_', ' ').replace('|', '/')}"


def tabella(mappa: Mapping[str, Any], voci: Mapping[str, Mapping[str, str]]) -> str:
    righe = [
        "# M11: che cosa è provato e che cosa manca",
        "",
        "Generata da [mappa_prove.toml](mappa_prove.toml) con `python3 scripts/check_mappa_prove.py --scrivi`: non si modifica a mano.",
        "«Completa» vuol dire che il criterio di accettazione ha prove automatiche; se passano lo dice la CI. Le prove col titolare (L13) non ci sono.",
        "",
        "| | Completa | Parziale | Assente | Totale |",
        "|---|---|---|---|---|",
    ]
    for sezione in voci:
        n = Counter(v["copertura"] for v in mappa[sezione].values())
        righe.append(f"| {sezione.capitalize()} | {n['completa']} | {n['parziale']} | {n['assente']} | {n.total()} |")
    righe += ["", "## Che cosa manca", "", "| Voce | Copertura | Che cosa manca | Chi la chiude |", "|---|---|---|---|"]
    righe += [
        f"| {k} {voci[s][k]} | {v['copertura']} | {v['manca']} | {', '.join(v['quando'])} |"
        for s in voci
        for k, v in sorted(mappa[s].items(), key=lambda x: x[1].get("quando", []))
        if v["copertura"] != "completa"
    ]
    for sezione, previste in voci.items():
        righe += ["", f"## {sezione.capitalize()}", "", "| Voce | Copertura | Prove |", "|---|---|---|"]
        for k, titolo in previste.items():
            v = mappa[sezione][k]
            righe.append(f"| {k} {titolo} | {v['copertura']} | {'<br>'.join(map(_corta, v.get('prove', []))) or '—'} |")
    return "\n".join(righe) + "\n"


def main(argv: list[str]) -> int:
    if set(argv) - {"--scrivi", "--chiusura"}:
        print(__doc__, file=sys.stderr)
        return 2
    mappa, voci = tomllib.loads(MAPPA.read_text(encoding="utf-8")), attesi()
    trovati = errori(mappa, voci)
    if not trovati:
        testo = tabella(mappa, voci)
        if "--scrivi" in argv:
            TABELLA.write_text(testo, encoding="utf-8")
        elif not TABELLA.is_file() or TABELLA.read_text(encoding="utf-8") != testo:
            trovati.append("Mappa_prove.md non è aggiornata: rifarla con --scrivi")
    if "--chiusura" in argv:
        aperte = [k for s in voci for k, v in mappa.get(s, {}).items() if any(q.startswith("M11") for q in v.get("quando", []))]
        trovati += [f"{k}: lacuna di M11 ancora aperta" for k in aperte]
    print("\n".join(trovati) or f"Mappa delle prove OK: {sum(map(len, voci.values()))} voci")
    return 1 if trovati else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
