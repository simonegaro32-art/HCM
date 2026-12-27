"""Processo worker separato dalle API (HCM-05 ARC-DES-001).

Scheletro di W-ARC-002: registro di job Python eseguibili e testabili senza il processo API.
Code, priorità e RabbitMQ arrivano con W-ARC-007; scalatura e isolamento con W-ARC-001.
"""

from __future__ import annotations

import argparse
import signal
import sys
import threading
from collections.abc import Callable
from types import FrameType

from hcm_backend import __version__

Job = Callable[[], str]


def heartbeat() -> str:
    """Job tecnico minimo: prova che il worker parte e conosce la propria versione."""
    return f"worker {__version__} ok"


def riesame() -> str:
    """Tick del riesame periodico (W-LIF-004): accoda i job mancanti di ogni sede, non pianifica nulla."""
    from hcm_backend import riesame_job  # caricato solo qui: l'heartbeat resta senza dipendenze

    return riesame_job.tick()


def testi() -> str:
    """Un giro del lettore (W-CHT-020): il testo dei file mandati, per poterli cercare."""
    from hcm_backend import lettura_file

    return lettura_file.tick()


JOBS: dict[str, Job] = {"heartbeat": heartbeat, "riesame": riesame, "testi": testi}


def run(name: str) -> str:
    try:
        job = JOBS[name]
    except KeyError:
        raise ValueError(f"job sconosciuto: {name}") from None
    return job()


def loop(name: str, every: float, stop: threading.Event) -> int:
    """Esegue il job ogni `every` secondi finché `stop` non è impostato; restituisce le esecuzioni."""
    runs = 0
    while not stop.is_set():
        print(run(name), flush=True)
        runs += 1
        stop.wait(every)
    return runs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Worker HCM (scheletro)")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--once", choices=sorted(JOBS), help="esegue un job e termina")
    mode.add_argument("--loop", choices=sorted(JOBS), help="ripete un job fino a SIGTERM/SIGINT")
    parser.add_argument("--every", type=float, default=30.0, help="secondi tra due esecuzioni (--loop)")
    args = parser.parse_args(argv)
    if args.once:
        print(run(args.once))
        return 0
    if args.every <= 0:
        parser.error("--every deve essere positivo")
    stop = threading.Event()

    def _stop(_signum: int, _frame: FrameType | None) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, _stop)
    signal.signal(signal.SIGINT, _stop)
    loop(args.loop, args.every, stop)
    print("worker arrestato", flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
