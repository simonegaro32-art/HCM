"""Rotta di prova di sede (W-HUB-016), condivisa dalle prove con e senza database.

Le rotte `S` (`/tenants/{t}/sites/{s}/...`) nascono con i pacchetti operativi; qui se ne registra UNA nell'app
di prova (assente dall'OpenAPI di produzione). Il gestore segue il contratto di `sedi.SedeAttiva`: la guardia
`sessione_sede` verifica prima, e il gestore RILEGGE ambito e contesto con `sedi.verifica_in` nella PROPRIA
transazione, sulla connessione della scrittura (TOCTOU). Dati sintetici.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from typing import Any

from fastapi import Depends, FastAPI
from pydantic import BaseModel

from hcm_backend import account, audit, contesto, sedi

OPERAZIONE = "prova_sede_scrittura"
PERCORSO = "/api/v1/tenants/{tenant_id}/sites/{site_id}/prova"


class CorpoProva(BaseModel):
    nota: str


def aggiungi_prova(
    app: FastAPI,
    scritture: list[uuid.UUID],
    registro: audit.RegistroAudit,
    orologio: account.Orologio,
    fra_guardia_e_scrittura: Callable[[], Awaitable[None]] | None = None,
) -> None:
    """Registra la rotta di prova. `fra_guardia_e_scrittura` simula il cambio di contesto o di ambito che
    avviene dopo la guardia e prima della scrittura (altra scheda, revoca dell'ambito)."""
    guardia = Depends(app.state.sessione_sede)

    async def scrittura(corpo: CorpoProva, sede: sedi.SedeAttiva = guardia) -> dict[str, str]:
        if fra_guardia_e_scrittura is not None:
            await fra_guardia_e_scrittura()
        async with (
            account.registra_negazioni(registro, sede.sessione, f"{sedi.A_PREFISSO_GUARDIA}{OPERAZIONE}"),
            contesto.transazione_async(app.state.engine, sede.sessione) as conn,
        ):
            await sedi.verifica_in(conn, sede, orologio())
            scritture.append(sede.site_id)  # la scrittura: stessa transazione della verifica
        return {"ok": "ok"}

    aggiungi: Any = app.add_api_route
    aggiungi(PERCORSO, scrittura, methods=["POST"], operation_id=OPERAZIONE, include_in_schema=False)
