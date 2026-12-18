"""Log strutturati e correlation ID (W-ARC-012, REQ-ARC-012; HCM-05 ARC-DES-029; HCM-10 INF-023).

- Log JSON su stdout con structlog; il correlation ID viaggia in un contextvar (API e job).
- Minimizzazione: chiavi vietate (credenziali, payload, contenuti personali) sostituite con
  "[rimosso]"; credenziali dentro URL mascherate. I log non sono audit di sicurezza.
- Il correlation ID è opaco: un ID ricevuto dal client si accetta solo se ha la forma attesa,
  altrimenti se ne genera uno nuovo (niente testo arbitrario nei log).
"""

from __future__ import annotations

import logging
import re
import sys
import uuid
from collections.abc import MutableMapping
from typing import Any

import structlog

INTESTAZIONE = "X-Correlation-ID"
_FORMA_ID = re.compile(r"^[A-Za-z0-9-]{8,64}$")
_CREDENZIALI_URL = re.compile(r"(?P<schema>[a-z][a-z0-9+.-]*://)[^/@\s:]+:[^/@\s]+@", re.IGNORECASE)
RIMOSSO = "[rimosso]"
# Chiavi che non devono mai arrivare ai backend tecnici (ARC-DES-029).
CHIAVI_VIETATE = frozenset(
    {
        "password",
        "secret",
        "segreto",
        "token",
        "authorization",
        "cookie",
        "dsn",
        "database_url",
        "broker_url",
        "parametri",
        "payload",
        "esito",
        "body",
        "nome",
        "cognome",
        "indirizzo",
        "messaggio",
        "telefono",
        "email",
        "lat",
        "lon",
        "coordinate",
        "posizione",
        # Dati personali del paziente (DoR M06 §1.2 punto 4, DEC-90): chiavi inglesi del modello
        "first_name",
        "last_name",
        "phone",
        "street",
        "civic",
        "city",
        "postal_code",
        "contact_name",
        "contact_phone",
        "access_notes",
        "intercom",
        "floor",
        "parking",
        "coordinates",
        "geocode_quality",
        "address",
        "q",
        "query",
        "search",
        "east",
        "north",
    }
)


def nuovo_id() -> str:
    return uuid.uuid4().hex


def id_valido(valore: str | None) -> str:
    """Restituisce l'ID ricevuto se ha la forma attesa, altrimenti uno nuovo."""
    if valore and _FORMA_ID.fullmatch(valore):
        return valore
    return nuovo_id()


def maschera(valore: Any) -> Any:
    if isinstance(valore, str):
        return _CREDENZIALI_URL.sub(r"\g<schema>[rimosso]@", valore)
    return valore


def minimizza(_: Any, __: str, evento: MutableMapping[str, Any]) -> MutableMapping[str, Any]:
    """Processor structlog: toglie le chiavi vietate e maschera le credenziali negli URL."""
    for chiave in list(evento):
        if chiave.lower() in CHIAVI_VIETATE:
            evento[chiave] = RIMOSSO
        else:
            evento[chiave] = maschera(evento[chiave])
    return evento


def _logger_su_stdout(*_: Any) -> structlog.PrintLogger:
    return structlog.PrintLogger(sys.stdout)


def configura(servizio: str, livello: int = logging.INFO) -> None:
    """Configura structlog per il processo (api, worker, metriche). Idempotente."""
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            minimizza,
            structlog.processors.dict_tracebacks,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(livello),
        # sys.stdout letto a ogni logger, non fissato alla configurazione: se lo stream di
        # allora viene chiuso (capsys nei test, redirezioni), i log successivi non falliscono.
        logger_factory=_logger_su_stdout,
        cache_logger_on_first_use=False,
    )
    structlog.contextvars.bind_contextvars(servizio=servizio)


def log() -> Any:
    return structlog.get_logger()


def correlazione_corrente() -> str | None:
    valore = structlog.contextvars.get_contextvars().get("correlation_id")
    return str(valore) if valore else None


def lega_correlazione(correlation_id: str) -> None:
    structlog.contextvars.bind_contextvars(correlation_id=correlation_id)


def lega_job(job_id: str, tipo: str) -> None:
    structlog.contextvars.bind_contextvars(job_id=job_id, job_tipo=tipo)


def sciogli_correlazione() -> None:
    structlog.contextvars.unbind_contextvars("correlation_id", "job_id", "job_tipo")
