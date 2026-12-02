"""Esecuzione esplicita delle migrazioni (HCM-10 INF-021: migrazione singleton, mai automatica all'avvio).

HCM_DATABASE_URL=... python -m hcm_backend.migrate upgrade head
HCM_DATABASE_URL=... python -m hcm_backend.migrate downgrade base
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine

from hcm_backend.config import Settings
from hcm_backend.db import sync_url

MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def run(url: str, action: str, target: str) -> None:
    engine = create_engine(sync_url(url))
    try:
        with engine.begin() as conn:
            cfg = Config()
            cfg.set_main_option("script_location", str(MIGRATIONS))
            cfg.attributes["connection"] = conn
            if action == "upgrade":
                command.upgrade(cfg, target)
            else:
                command.downgrade(cfg, target)
    finally:
        engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Migrazioni HCM")
    parser.add_argument("action", choices=["upgrade", "downgrade"])
    parser.add_argument("target", help="revisione (es. head, base, 0001)")
    args = parser.parse_args(argv)
    url = Settings.from_env().database_url
    if not url:
        parser.error("HCM_DATABASE_URL non impostata")
    run(url, args.action, args.target)
    print(f"Migrazione {args.action} {args.target}: completata")
    return 0


if __name__ == "__main__":
    sys.exit(main())
