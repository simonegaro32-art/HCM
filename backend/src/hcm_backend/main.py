"""Applicazione FastAPI: contratto REST/OpenAPI (REQ-ARC-002)."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, Response, status
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncEngine

from hcm_backend import __version__, db
from hcm_backend.config import Settings

API_TITLE = "HomeCare Management API"


class Health(BaseModel):
    """Esito di un controllo di salute, senza dettagli interni."""

    status: Literal["ok", "unavailable"]
    version: str


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    engine: AsyncEngine | None = db.make_engine(settings.database_url) if settings.database_url else None

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        yield
        if engine is not None:
            await engine.dispose()

    app = FastAPI(title=API_TITLE, version=__version__, lifespan=lifespan)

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
