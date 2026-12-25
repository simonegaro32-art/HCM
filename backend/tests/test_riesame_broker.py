"""Il job `pianificazione.riesame` attraversa davvero broker e worker di produzione (W-LIF-004): l'handler
si carica da solo nel processo del worker. Senza broker: NOT_RUN. Dati SINTETICI."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

import pytest

from hcm_backend import jobs, riesame_job
from tests.account_ambiente import azienda_nuova
from tests.test_jobs import ambiente, attendi

__all__ = ["ambiente"]
pytestmark = [pytest.mark.db, pytest.mark.broker]


def test_riesame_eseguito_una_volta_dal_worker(ambiente: str, owner_dsn: str) -> None:
    az = azienda_nuova(owner_dsn)
    adesso = datetime.now(UTC)
    d = riesame_job.DaAccodare(az.s1, 0, 30)
    primo, secondo = (riesame_job.accoda(ambiente, az.id, d, adesso) for _ in range(2))
    assert primo.nuovo and not secondo.nuovo and primo.job_id == secondo.job_id
    stato, tentativi, esito, errore = attendi(ambiente, az.id, primo.job_id, {"completato", "fallito"})
    assert (stato, tentativi, errore) == ("completato", 1, None)
    assert esito["errori"] == 0 and esito["esaminate"] == 0


def test_riesame_con_sede_inesistente_fallisce_senza_dati(ambiente: str, owner_dsn: str) -> None:
    az = azienda_nuova(owner_dsn)
    j = jobs.invia(
        ambiente,
        az.id,
        riesame_job.TIPO,
        jobs.Priorita.P2,
        f"riesame:{uuid.uuid4()}:0:1",
        {"sede": "non-un-uuid"},
    )
    stato, _, _, errore = attendi(ambiente, az.id, j.job_id, {"fallito"})
    assert stato == "fallito" and errore == "permanente: JobNonValido: sede mancante o malformata"
