"""Handler di prova sintetici, caricati solo dai worker di test (celery worker --include tests.jobs_prova).

Ogni esecuzione aggiunge una riga al file indicato in `traccia`: i test contano le esecuzioni reali.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any

from hcm_backend import jobs, osservabilita


def _traccia(par: dict[str, Any]) -> int:
    path = Path(par["traccia"])
    with path.open("a", encoding="utf-8") as f:
        f.write(f"{time.time()}\n")
    return len(path.read_text(encoding="utf-8").splitlines())


@jobs.registra("prova.attesa")
def attesa(par: dict[str, Any]) -> dict[str, Any]:
    time.sleep(float(par.get("secondi", 0)))
    _traccia(par)
    return {"alle": time.time()}


@jobs.registra("prova.transitorio")
def transitorio(par: dict[str, Any]) -> dict[str, Any]:
    n = _traccia(par)
    if n <= int(par["fallimenti"]):
        raise jobs.ErroreTransitorio(f"tentativo {n}")
    return {"tentativi": n}


@jobs.registra("prova.permanente")
def permanente(par: dict[str, Any]) -> dict[str, Any]:
    _traccia(par)
    raise ValueError("dato non valido sintetico")


@jobs.registra("prova.calcolo")
def calcolo(par: dict[str, Any]) -> dict[str, Any]:
    """Calcolo CPU puro per `secondi` (simula un solver): registra inizio e fine."""
    inizio = time.time()
    n = 0
    while time.time() - inizio < float(par["secondi"]):
        n += sum(i * i for i in range(1000))
    _traccia(par)
    return {"inizio": inizio, "fine": time.time(), "iterazioni": n}


@jobs.registra("prova.proposta")
def proposta(par: dict[str, Any]) -> dict[str, Any]:
    """Restituisce una proposta di prenotazione senza scriverla: la conferma è un passo separato."""
    time.sleep(float(par.get("secondi", 0)))
    _traccia(par)
    return {"risorsa_id": par["risorsa_id"], "inizio": par["inizio"], "fine": par["fine"]}


@jobs.registra("prova.correlazione")
def correlazione(par: dict[str, Any]) -> dict[str, Any]:
    """Restituisce il correlation ID visto dal worker (W-ARC-012)."""
    _traccia(par)
    return {"correlation_id": osservabilita.correlazione_corrente()}
