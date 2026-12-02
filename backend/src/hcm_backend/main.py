"""Applicazione FastAPI: contratto REST/OpenAPI (REQ-ARC-002).

Ogni richiesta ha un correlation ID (intestazione X-Correlation-ID, W-ARC-012) e produce una riga
di log JSON e una misura di durata. Le metriche dell'API si espongono su una porta separata
(HCM_METRICS_PORT), mai sulla porta pubblica dell'API.
"""

from __future__ import annotations

import os
import time
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Literal

import structlog
from fastapi import FastAPI, Request, Response, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine

from hcm_backend import __version__, db, metriche, osservabilita
from hcm_backend.config import Settings

API_TITLE = "HomeCare Management API"


class Health(BaseModel):
    """Esito di un controllo di salute, senza dettagli interni."""

    status: Literal["ok", "unavailable"]
    version: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine: AsyncEngine | None = db.make_engine(settings.database_url) if settings.database_url else None

    osservabilita.configura("api")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        porta = os.environ.get("HCM_METRICS_PORT")
        if porta:
            metriche.avvia_server(int(porta))
        yield
        if engine is not None:
            await engine.dispose()

    app = FastAPI(title=API_TITLE, version=__version__, lifespan=lifespan)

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

    return app
