"""Applicazione FastAPI: contratto REST/OpenAPI (REQ-ARC-002).

Ogni richiesta ha un correlation ID (intestazione X-Correlation-ID, W-ARC-012) e produce una riga
di log JSON e una misura di durata. Le metriche dell'API si espongono su una porta separata
(HCM_METRICS_PORT), mai sulla porta pubblica dell'API.
"""

from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, Literal

import structlog
from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
    status,
)
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine

from hcm_backend import __version__, db, errori, metriche, osservabilita, realtime
from hcm_backend.allegati import Allegati, LinkNonValido, NonDisponibile
from hcm_backend.config import Settings

API_TITLE = "HomeCare Management API"


class Health(BaseModel):
    """Esito di un controllo di salute, senza dettagli interni."""

    status: Literal["ok", "unavailable"]
    version: str


class EventoPubblico(BaseModel):
    """Evento senza payload (HCM-08 API-022/023): il client ricarica il dato autorevole via REST."""

    kind: Literal["event"]
    event_id: str
    event_type: str
    aggregate_id: str
    aggregate_version: int | None
    occurred_at: str


class PaginaEventi(BaseModel):
    eventi: list[EventoPubblico]
    cursore: int
    completo: bool


def create_app(
    settings: Settings | None = None,
    autorizzazione: realtime.Autorizzazione | None = None,
    allegati: Allegati | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    settings.verifica()  # fail-closed: configurazione non sicura, l'API non parte (W-SEC-014)
    engine: AsyncEngine | None = db.make_engine(settings.database_url) if settings.database_url else None
    # Senza account reali (M03) nessun ticket è valido: il WebSocket e il recupero eventi rifiutano tutti.
    autorizzazione = autorizzazione or realtime.NessunaAutorizzazione()
    hub = realtime.Hub(autorizzazione)
    servizio_allegati = allegati or settings.servizio_allegati()

    osservabilita.configura("api")

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        porta = os.environ.get("HCM_METRICS_PORT")
        if porta:
            metriche.avvia_server(int(porta))
        ricevitore = None
        if settings.broker_url:
            loop = asyncio.get_running_loop()

            def ricevuto(msg: dict[str, Any]) -> None:
                asyncio.run_coroutine_threadsafe(hub.consegna(realtime.Evento.da_messaggio(msg)), loop)

            ricevitore = realtime.Ricevitore(settings.broker_url, ricevuto)
            ricevitore.start()
        app.state.hub, app.state.ricevitore, app.state.loop = hub, ricevitore, asyncio.get_running_loop()
        yield
        if ricevitore is not None:
            ricevitore.ferma()
        if engine is not None:
            await engine.dispose()

    app = FastAPI(title=API_TITLE, version=__version__, lifespan=lifespan)
    errori.installa(app)

    @app.middleware("http")
    async def correlazione(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        cid = osservabilita.id_valido(request.headers.get(osservabilita.INTESTAZIONE))
        inizio = time.perf_counter()
        with structlog.contextvars.bound_contextvars(correlation_id=cid):
            response = await call_next(request)
            durata = time.perf_counter() - inizio
            route = request.scope.get("route")
            rotta = getattr(route, "path", "non_trovata")  # modello della rotta, mai il percorso con gli ID
            classe = f"{response.status_code // 100}xx"
            metriche.API_DURATA.labels(request.method, rotta, classe).observe(durata)
            osservabilita.log().info(
                "api.richiesta",
                metodo=request.method,
                rotta=rotta,
                stato=response.status_code,
                durata_ms=round(durata * 1000, 1),
            )
        response.headers[osservabilita.INTESTAZIONE] = cid
        return response

    @app.get("/health/live", response_model=Health, tags=["health"], operation_id="health_live")
    async def live() -> Health:
        """Il processo risponde."""
        return Health(status="ok", version=__version__)

    @app.get(
        "/health/ready",
        response_model=Health,
        tags=["health"],
        operation_id="health_ready",
        responses={503: {"model": Health, "description": "Database non raggiungibile"}},
    )
    async def ready(response: Response) -> Health:
        """Il processo può servire richieste: il database risponde."""
        if engine is None or not await db.ping(engine):
            response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
            return Health(status="unavailable", version=__version__)
        return Health(status="ok", version=__version__)

    def sessione_da_header(authorization: str | None) -> realtime.Sessione:
        ticket = (authorization or "").removeprefix("Bearer ").strip()
        sessione = autorizzazione.verifica_ticket(ticket) if ticket else None
        if sessione is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, "ticket non valido")
        return sessione

    @app.get(
        "/api/v1/eventi",
        response_model=PaginaEventi,
        tags=["realtime"],
        operation_id="eventi_recupero",
        responses={401: {"description": "Ticket non valido"}, 403: {"description": "Ambito non autorizzato"}},
    )
    async def eventi(
        ambito: str = Query(max_length=64),
        dopo: int = Query(ge=0),
        authorization: str | None = Header(default=None),
    ) -> PaginaEventi:
        """Recupero dopo una riconnessione: eventi dell'ambito con id maggiore del cursore."""
        sessione = sessione_da_header(authorization)
        if not autorizzazione.consentito(sessione, ambito):
            raise HTTPException(status.HTTP_403_FORBIDDEN, "ambito non autorizzato")
        if engine is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "database non configurato")
        lista = await realtime.eventi_dopo(engine, sessione.tenant_id, ambito, dopo)
        return PaginaEventi(
            eventi=[EventoPubblico(**e.pubblico()) for e in lista],
            cursore=lista[-1].id if lista else dopo,
            completo=len(lista) < realtime.LIMITE_RECUPERO,
        )

    @app.get(
        "/api/v1/allegati/{allegato_id}/contenuto",
        tags=["allegati"],
        operation_id="allegato_contenuto",
        response_class=Response,
        responses={
            200: {"content": {"application/octet-stream": {}}, "description": "Contenuto dell'allegato"},
            403: {"description": "Link scaduto o non valido"},
            404: {"description": "Allegato non disponibile"},
        },
    )
    def allegato_contenuto(
        request: Request,
        allegato_id: uuid.UUID,
        t: uuid.UUID,
        scade: int,
        firma: str = Query(max_length=128),
    ) -> Response:
        """Download con link firmato a scadenza (W-ARC-010). Mai dal bucket direttamente."""
        if servizio_allegati is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "allegati non configurati")
        try:
            tipo, dati = servizio_allegati.scarica(t, allegato_id, scade, firma)
        except LinkNonValido:
            return errori.risposta(request, status.HTTP_403_FORBIDDEN, errori.LINK_NON_VALIDO)
        except NonDisponibile:
            # Inesistente, in quarantena, rimosso o di un altro tenant (la RLS lo nasconde): stessa risposta.
            raise HTTPException(status.HTTP_404_NOT_FOUND) from None
        return Response(
            dati,
            media_type=tipo,
            headers={
                "Content-Disposition": "attachment",
                "X-Content-Type-Options": "nosniff",
                "Cache-Control": "no-store",
            },
        )

    @app.websocket("/api/v1/ws")
    async def ws(websocket: WebSocket) -> None:
        """WebSocket (HCM-08 API-023): ticket nell'URL, Origin verificato, sottoscrizioni autorizzate."""
        origine = websocket.headers.get("origin")
        sessione = autorizzazione.verifica_ticket(websocket.query_params.get("ticket", ""))
        if (origine is not None and origine not in settings.origini_ws) or sessione is None:
            await websocket.close(code=1008)
            return
        await websocket.accept()
        c = hub.aggiungi(websocket, sessione)
        try:
            while True:
                msg = await websocket.receive_json()
                ambito = str(msg.get("ambito", ""))[:64]
                if msg.get("tipo") == "unsubscribe":
                    c.ambiti.pop(ambito, None)
                    continue
                if msg.get("tipo") != "subscribe" or not autorizzazione.consentito(sessione, ambito):
                    await websocket.send_json({"kind": "error", "codice": "sottoscrizione_rifiutata"})
                    continue
                dopo = msg.get("dopo")
                async with c.lock:  # gli eventi in diretta aspettano la fine del recupero
                    c.ambiti[ambito] = int(dopo) if isinstance(dopo, int) and dopo >= 0 else 0
                    await websocket.send_json({"kind": "subscribed", "ambito": ambito})
                    if isinstance(dopo, int) and engine is not None:
                        lista = await realtime.eventi_dopo(
                            engine, sessione.tenant_id, ambito, c.ambiti[ambito]
                        )
                        for e in lista:
                            await hub.invia(c, e)
                        if len(lista) >= realtime.LIMITE_RECUPERO:
                            await websocket.send_json({"kind": "resync_required", "ambito": ambito})
        except WebSocketDisconnect:
            pass
        finally:
            hub.rimuovi(c)

    return app
