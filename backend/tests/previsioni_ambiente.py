"""Il lavoro `pianificazione.previsioni` nei test, senza broker: si eseguono i job in coda."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import jobs, previsioni_job
from tests.parametri_ambiente import Amb

IN_CODA = (
    "SELECT id FROM tec_job WHERE tipo = 'pianificazione.previsioni' AND stato = 'in_coda' ORDER BY creato_il"
)


def ricalcola(
    amb: Amb, m: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, *, al_contrario: bool = False
) -> list[tuple[str, dict[str, Any]]]:
    """Stato ed esito di ogni job eseguito adesso, all'ora dell'applicazione."""
    ora = amb.banco.orologio.ora
    monkeypatch.setattr(previsioni_job, "_ora", lambda: ora)
    jobs.configura_worker(amb.banco.app)
    ids = [r[0] for r in amb.righe(m.az, IN_CODA)]
    esiti = []
    for j in reversed(ids) if al_contrario else ids:
        stato = jobs._esegui(str(m.az.id), str(j))
        [(esito,)] = amb.righe(m.az, "SELECT esito FROM tec_job WHERE id = %s", j)
        esiti.append((stato, esito or {}))
    return esiti
