"""Esportazione e controllo del contratto OpenAPI (HCM-05 ARCH-VAL-025).

    python -m hcm_backend.openapi --write openapi.json   # aggiorna il contratto registrato
    python -m hcm_backend.openapi --check openapi.json   # CI: fallisce se il contratto è cambiato

La versione dell'applicazione è esclusa dal confronto: cambia con le release, non con il contratto.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from hcm_backend.config import Settings
from hcm_backend.main import create_app

PLACEHOLDER_VERSION = "contract"


def contract() -> dict[str, Any]:
    spec: dict[str, Any] = create_app(Settings(database_url=None, environment="contract")).openapi()
    spec["info"]["version"] = PLACEHOLDER_VERSION
    return spec


def render(spec: dict[str, Any]) -> str:
    return json.dumps(spec, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--check", type=Path, metavar="FILE")
    mode.add_argument("--write", type=Path, metavar="FILE")
    args = parser.parse_args(argv)
    current = render(contract())
    if args.write:
        args.write.write_text(current, encoding="utf-8")
        print(f"Contratto OpenAPI scritto in {args.write}")
        return 0
    path: Path = args.check
    if not path.is_file() or path.read_text(encoding="utf-8") != current:
        print(
            f"Contratto OpenAPI diverso da {path}: se il cambio è voluto, rigeneralo con --write "
            "e dichiaralo nella PR.",
            file=sys.stderr,
        )
        return 1
    print(f"Contratto OpenAPI invariato ({path})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
