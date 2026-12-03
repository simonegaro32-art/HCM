"""Errori uniformi `application/problem+json` (HCM-08 API-004; W-ARC-005, ST-01).

Copertura: gli errori HTTP (HTTPException di Starlette) escono in problem+json. Residui noti: il 422 di
validazione resta quello predefinito di FastAPI (riflette l'input) e i 500 non gestiti restano nel formato
predefinito; il contratto OpenAPI non descrive ancora i corpi problem+json. Correggerli cambia
backend/openapi.json e packages/api-types/schema.d.ts (fuori dal perimetro di W-ARC-005): residuo in docs/m03.

Ogni errore HTTP ha `type`, `title`, `status`, `code` stabile e `correlation_id`. Una risorsa che non
esiste e una risorsa di un altro tenant producono la stessa risposta, byte per byte a parte il
correlation ID: nessun metadato, nessun dettaglio dell'eccezione, nessun identificativo di input.
"""

from __future__ import annotations

import structlog
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException as StarletteHTTPException

from hcm_backend import osservabilita

MEDIA_TYPE = "application/problem+json"
TIPO_BASE = "urn:hcm:errore:"

# status -> (code stabile, titolo). Il titolo non cambia con il contesto: niente indizi.
CODICI: dict[int, tuple[str, str]] = {
    401: ("non_autenticato", "Autenticazione richiesta o non valida"),
    403: ("non_consentito", "Operazione non consentita"),
    404: ("risorsa_non_disponibile", "Risorsa non disponibile"),
    405: ("metodo_non_consentito", "Metodo non consentito"),
    422: ("richiesta_non_valida", "Richiesta non valida"),
    429: ("troppe_richieste", "Troppe richieste"),
    503: ("servizio_non_disponibile", "Servizio non disponibile"),
}
GENERICO = ("errore_http", "Errore")
LINK_NON_VALIDO = ("link_non_valido", "Link non valido o scaduto")


class Problema(BaseModel):
    """Corpo degli errori HTTP (RFC 9457, API-004)."""

    type: str
    title: str
    status: int
    code: str
    correlation_id: str


def correlation_id(request: Request) -> str:
    legato = structlog.contextvars.get_contextvars().get("correlation_id")
    if isinstance(legato, str) and legato:
        return legato
    return osservabilita.id_valido(request.headers.get(osservabilita.INTESTAZIONE))


def risposta(
    request: Request, status: int, voce: tuple[str, str] | None = None, headers: dict[str, str] | None = None
) -> JSONResponse:
    code, title = voce or CODICI.get(status, GENERICO)
    corpo = Problema(
        type=f"{TIPO_BASE}{code}",
        title=title,
        status=status,
        code=code,
        correlation_id=correlation_id(request),
    )
    return JSONResponse(corpo.model_dump(), status_code=status, media_type=MEDIA_TYPE, headers=headers)


def installa(app: FastAPI) -> None:
    @app.exception_handler(StarletteHTTPException)
    async def http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # Il testo dell'eccezione non esce mai: solo status e codice stabile.
        return risposta(request, exc.status_code, headers=dict(exc.headers) if exc.headers else None)
