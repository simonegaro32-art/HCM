#!/usr/bin/env python3
"""Cerca un identificativo HCM (REQ-..., W-..., CA, ADR, DAT-..., HT-..., ecc.) nella baseline.

Uso:
  scripts/hcm_find_id.py REQ-SEC-001            # occorrenze, con sezione di appartenenza
  scripts/hcm_find_id.py REQ-SEC-001 --def      # solo il blocco di definizione
  scripts/hcm_find_id.py W-APP-001 --doc HCM-15 # limita a un documento
  scripts/hcm_find_id.py DAT-019 --json         # output machine-readable

Solo lettura, nessuna rete. Exit code: 0 trovato, 1 non trovato, 2 input non valido.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs" / "baseline-1.1"
ID_RE = re.compile(r"^[A-Z][A-Z0-9]{0,9}(?:-[A-Z0-9]{1,10}){1,4}$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


def parse_args(argv: list[str]) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("id", help="identificativo, es. REQ-SEC-001")
    p.add_argument("--doc", action="append", default=[], help="prefisso del file, es. HCM-02 (ripetibile)")
    p.add_argument("--def", dest="definition", action="store_true", help="mostra solo la definizione")
    p.add_argument("--max", type=int, default=50, help="numero massimo di occorrenze (default 50)")
    p.add_argument("--json", action="store_true", help="output JSON")
    p.add_argument("--docs-dir", type=Path, default=DOCS, help=argparse.SUPPRESS)
    return p.parse_args(argv)


def is_definition(line: str, ident: str) -> bool:
    s = line.strip()
    return (
        s.startswith(f"**{ident}")
        or s.startswith(f"| {ident} ")
        or s.startswith(f"|{ident}|")
        or bool(HEADING_RE.match(s)) and ident in s.split("—")[0]
    )


def definition_block(lines: list[str], idx: int) -> str:
    line = lines[idx]
    if line.lstrip().startswith("|"):
        return line.rstrip()
    h = HEADING_RE.match(line)
    if h:
        level = len(h.group(1))
        out = [line.rstrip()]
        for nxt in lines[idx + 1 : idx + 80]:
            hn = HEADING_RE.match(nxt)
            if hn and len(hn.group(1)) <= level:
                break
            out.append(nxt.rstrip())
        return "\n".join(out).rstrip()
    out = [line.rstrip()]
    for nxt in lines[idx + 1 : idx + 40]:
        if not nxt.strip() or HEADING_RE.match(nxt) or nxt.lstrip().startswith("**"):
            break
        out.append(nxt.rstrip())
    return "\n".join(out)


def search(ident: str, docs_dir: Path, prefixes: list[str], only_def: bool, limit: int) -> list[dict]:
    pattern = re.compile(rf"(?<![A-Za-z0-9-]){re.escape(ident)}(?![A-Za-z0-9])")
    results: list[dict] = []
    for path in sorted(docs_dir.glob("*.md")):
        if prefixes and not any(path.name.startswith(pfx) for pfx in prefixes):
            continue
        lines = path.read_text(encoding="utf-8").splitlines()
        section = ""
        for i, line in enumerate(lines):
            h = HEADING_RE.match(line)
            if h:
                section = h.group(2).strip()
            if not pattern.search(line):
                continue
            definition = is_definition(line, ident)
            if only_def and not definition:
                continue
            item = {"file": path.name, "line": i + 1, "section": section, "definition": definition}
            item["text"] = definition_block(lines, i) if only_def else line.strip()[:300]
            results.append(item)
            if len(results) >= limit:
                return results
    return results


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    ident = args.id.strip().upper()
    if not ID_RE.match(ident):
        print(f"ID non valido: {args.id!r}", file=sys.stderr)
        return 2
    if args.max < 1 or args.max > 500:
        print("--max deve essere tra 1 e 500", file=sys.stderr)
        return 2
    if not args.docs_dir.is_dir():
        print(f"Cartella baseline assente: {args.docs_dir}", file=sys.stderr)
        return 2
    res = search(ident, args.docs_dir, args.doc, args.definition, args.max)
    if args.json:
        print(json.dumps({"id": ident, "count": len(res), "results": res}, ensure_ascii=False, indent=1))
    else:
        if not res:
            print(f"{ident}: nessuna occorrenza" + (" di definizione" if args.definition else ""))
        for r in res:
            tag = " [DEF]" if r["definition"] else ""
            print(f"{r['file']}:{r['line']}{tag}  § {r['section']}")
            print("    " + r["text"].replace("\n", "\n    "))
    return 0 if res else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
