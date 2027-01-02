"""Errori uniformi `application/problem+json` (HCM-08 API-004; W-ARC-005, ST-01).

Il 422 di validazione (W-SEC-002) e problem+json con `field_errors`: solo nome del campo e codice
dell'errore, mai il valore ricevuto (il 422 predefinito di FastAPI lo rifletterebbe); i campi non previsti
sono sempre "sconosciuto". Sotto `/api/v1/tenants/` l'identita viene prima della validazione: l'identita
(ticket e tenant del percorso) e una dipendenza risolta prima del corpo, e per gli errori che FastAPI
produce prima di ogni dipendenza (JSON malformato, `tenant_id` non UUID) il gestore `prima` di `main`
risponde 401 senza ticket valido e 404 uniforme (con audit) se il `tenant_id` del percorso e malformato
(W-SEC-001, minore m1). Altrove la validazione puo precedere l'identita (nessun dato esce, il corpo non
contiene valori). Gli errori imprevisti (500) hanno corpo
fisso e si registra la sola classe dell'eccezione (mai testo o parametri SQL). Le rotte degli account
documentano i corpi problem+json nel contratto OpenAPI; le rotte precedenti restano come prima.

Ogni errore HTTP ha `type`, `title`, `status`, `code` stabile e `correlation_id`. Una risorsa che non
esiste e una risorsa di un altro tenant producono la stessa risposta, byte per byte a parte il
correlation ID: nessun metadato, nessun dettaglio dell'eccezione, nessun identificativo di input.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from typing import Any

import structlog
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout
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
    409: ("conflitto_risorsa", "Conflitto con lo stato della risorsa"),
    412: ("versione_diversa", "La versione della risorsa è cambiata"),
    428: ("precondizione_richiesta", "Precondizione richiesta (If-Match)"),
    422: ("richiesta_non_valida", "Richiesta non valida"),
    429: ("troppe_richieste", "Troppe richieste"),
    500: ("errore_interno", "Errore interno"),
    503: ("servizio_non_disponibile", "Servizio non disponibile"),
}
GENERICO = ("errore_http", "Errore")
LINK_NON_VALIDO = ("link_non_valido", "Link non valido o scaduto")
TRANSIZIONE_NON_VALIDA = ("transizione_non_valida", "Transizione di stato non valida")
# Sede operativa (W-HUB-016): la sede del percorso non e quella scelta per la sessione.
CONTESTO_SEDE_DIVERSO = ("contesto_sede_diverso", "La sede non e la sede attiva della sessione")
# Cancellazione remota (W-SEC-007, DEC-43): la sessione del telefono e limitata al solo wipe.
DISPOSITIVO_IN_CANCELLAZIONE = ("dispositivo_in_cancellazione", "Dispositivo in cancellazione remota")
# Accesso (W-SEC-003): un solo 401 per ogni motivo di rifiuto (utente ignoto, password errata, account non
# attivo, password temporanea scaduta, credenziale assente, sfida non valida): nessun indizio per chi prova.
CREDENZIALI_NON_VALIDE = ("credenziali_non_valide", "Credenziali non valide")
PASSWORD_CORRENTE_NON_VALIDA = ("password_corrente_non_valida", "Password corrente non valida")
_CAMPO_AMMESSO = re.compile(r"[a-z_][a-z0-9_]{0,39}")
_CAMPI_ESCLUSI = frozenset({"body", "query", "path", "header", "cookie"})


class Problema(BaseModel):
    """Corpo degli errori HTTP (RFC 9457, API-004)."""

    type: str
    title: str
    status: int
    code: str
    correlation_id: str


class ErroreCampo(BaseModel):
    """Un campo non valido: nome e codice dell'errore, mai il valore ricevuto."""

    field: str
    code: str


class ProblemaValidazione(Problema):
    field_errors: list[ErroreCampo]
    dates: list[str] | None = None  # solo per le richieste: date ISO delle occorrenze con finestra non valida


def correlation_id(request: Request) -> str:
    legato = structlog.contextvars.get_contextvars().get("correlation_id")
    if isinstance(legato, str) and legato:
        return legato
    return osservabilita.id_valido(request.headers.get(osservabilita.INTESTAZIONE))


def _nome_campo(loc: tuple[Any, ...]) -> str:
    """Percorso del campo senza il contenitore (body, query...); un nome fuori forma non si riflette."""
    parti = [str(p) for p in loc if str(p) not in _CAMPI_ESCLUSI]
    nome = ".".join(parti)
    return nome if nome and all(_CAMPO_AMMESSO.fullmatch(p) or p.isdigit() for p in parti) else "sconosciuto"


def risposta(
    request: Request,
    status: int,
    voce: tuple[str, str] | None = None,
    headers: dict[str, str] | None = None,
    extra: dict[str, Any] | None = None,
) -> JSONResponse:
    code, title = voce or CODICI.get(status, GENERICO)
    corpo = Problema(
        type=f"{TIPO_BASE}{code}",
        title=title,
        status=status,
        code=code,
        correlation_id=correlation_id(request),
    )
    return JSONResponse(
        {**corpo.model_dump(), **(extra or {})}, status_code=status, media_type=MEDIA_TYPE, headers=headers
    )


PrimaDellaValidazione = Callable[[Request, RequestValidationError], Awaitable[JSONResponse | None]]


def database_assente(exc: BaseException) -> bool:
    """Il database non risponde (spento, in riavvio, connessione caduta) o non da connessioni in tempo."""
    if isinstance(exc, PoolTimeout):
        return True
    if not isinstance(exc, OperationalError):
        return False
    # Senza SQLSTATE la connessione non c'e; 08 connessione, 57P spegnimento e riavvio, 53300 posti finiti.
    sqlstate = str(getattr(exc.orig, "sqlstate", "") or "")
    return not sqlstate or sqlstate.startswith(("08", "57P", "53300"))


def installa(app: FastAPI, prima: PrimaDellaValidazione | None = None) -> None:
    """Installa i gestori. `prima` (facoltativo) vede l'errore di validazione prima della risposta 422 e puo
    sostituirla (identita prima della validazione); se restituisce None si risponde con il 422 consueto."""

    @app.exception_handler(StarletteHTTPException)
    async def http(request: Request, exc: StarletteHTTPException) -> JSONResponse:
        # Il testo dell'eccezione non esce mai: solo status e codice stabile.
        return risposta(request, exc.status_code, headers=dict(exc.headers) if exc.headers else None)

    @app.exception_handler(RequestValidationError)
    async def validazione(request: Request, exc: RequestValidationError) -> JSONResponse:
        if prima is not None and (sostitutiva := await prima(request, exc)) is not None:
            return sostitutiva
        # Solo nome del campo e codice: il valore ricevuto e il testo dell'errore non escono mai.
        campi = [
            ErroreCampo(
                # Il nome di un campo non previsto e scelto dal client: non si riflette.
                field="sconosciuto" if e["type"] == "extra_forbidden" else _nome_campo(tuple(e["loc"])),
                code=str(e["type"]),
            ).model_dump()
            for e in exc.errors()
        ]
        return risposta(request, 422, extra={"field_errors": campi[:20]})
