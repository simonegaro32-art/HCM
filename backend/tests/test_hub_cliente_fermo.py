"""Un client che non legge non ferma gli avvisi degli altri e non perde un ambito in silenzio (DEC-217)."""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest

from hcm_backend import realtime


class Buono:
    def __init__(self) -> None:
        self.inviati: list[Any] = []

    async def send_json(self, dati: Any) -> None:
        self.inviati.append(dati)

    async def close(self, code: int) -> None:
        del code


class Fermo(Buono):
    async def send_json(self, dati: Any) -> None:
        await asyncio.Event().wait()


class Tutti:
    def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
        return None

    def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
        return True


@pytest.mark.parametrize("azione", ["consegna", "riduzione", "revoca"])
def test_chi_non_legge_si_stacca_e_non_ferma_gli_altri(azione: str, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(realtime, "ATTESA_CLIENTE", 0.05)

    async def prova() -> None:
        hub, t, a = realtime.Hub(Tutti()), uuid.uuid4(), uuid.uuid4()
        servito = asyncio.create_task(asyncio.Event().wait())
        buono = Buono()
        cf = hub.aggiungi(Fermo(), realtime.Sessione("f", t, a, da_ticket=False), servito)  # type: ignore[arg-type]
        cb = hub.aggiungi(buono, realtime.Sessione("b", t, a, da_ticket=False))  # type: ignore[arg-type]
        cf.ambiti["tenant"] = cb.ambiti["tenant"] = 0
        if azione == "consegna":
            await hub.consegna(
                realtime.Evento(1, t, "tenant", "prova", uuid.uuid4(), None, datetime.now(UTC))
            )
        elif azione == "riduzione":
            assert await hub.rivaluta_account(t, a, lambda _: False) == 2
        else:
            assert await hub.revoca_account(t, a) == 2
        assert len(buono.inviati) == 1 and not cb.staccata
        assert cf not in hub.connessioni and cf.staccata
        with pytest.raises(asyncio.CancelledError):  # la connessione di chi non legge si chiude davvero
            await servito

    asyncio.run(prova())
