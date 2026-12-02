"""Processo worker separato dalle API (HCM-05 ARC-DES-001).

Scheletro di W-ARC-002: registro di job Python eseguibili e testabili senza il processo API.
Code, priorità e RabbitMQ arrivano con W-ARC-007; scalatura e isolamento con W-ARC-001.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable

from hcm_backend import __version__

Job = Callable[[], str]


def heartbeat() -> str:
    """Job tecnico minimo: prova che il worker parte e conosce la propria versione."""
    return f"worker {__version__} ok"


JOBS: dict[str, Job] = {"heartbeat": heartbeat}


def run(name: str) -> str:
    try:
        job = JOBS[name]
    except KeyError:
        raise ValueError(f"job sconosciuto: {name}") from None
    return job()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Worker HCM (scheletro)")
    parser.add_argument("--once", required=True, choices=sorted(JOBS), help="esegue un job e termina")
    args = parser.parse_args(argv)
    print(run(args.once))
    return 0


if __name__ == "__main__":
    sys.exit(main())
