"""Registro di audit di sicurezza (W-SEC-002; HCM-04 audit append-only, completato in W-SEC-009).

Provvisorio: `RegistroAuditLog` scrive un evento strutturato `audit.sicurezza` sul log (stdout). Non e
l'audit protetto e append-only di W-SEC-009, che sostituira questa implementazione dietro lo stesso
protocollo.
L'evento non contiene dati personali ne credenziali: solo codici e riferimenti opachi (UUID). Si registrano
sia i successi sia le negazioni.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal, Protocol

from hcm_backend import osservabilita

Esito = Literal["consentito", "negato"]


@dataclass(frozen=True)
class EventoAudit:
    action_code: str
    # None solo per i tentativi di accesso senza account identificato (utente ignoto): mai uno username.
    actor_ref: uuid.UUID | None
    # Azienda dell'attore: obbligatoria e mai ricavata dal percorso della richiesta ne dall'input del client,
    # ma sempre dall'identita autenticata (`Attore` o `Sessione`), anche quando il percorso indica un'altra
    # azienda (W-SEC-001, minore m5).
    tenant_ref: uuid.UUID
    target_ref: uuid.UUID | None
    scope_site_id: uuid.UUID | None
    outcome: Esito
    correlation_id: str
    reason_code: str = ""  # codice fisso del motivo (mai testo libero); per le negazioni e sempre valorizzato
    # False solo per il 401 "sessione non valida": l'attore e quello indicato dal ticket e non e stato
    # verificato nel database (account non attivo, assente o con revisione diversa).
    attore_verificato: bool = True
    # Chiave di permesso o tipo di delega del catalogo (codice fisso, mai testo libero); vuoto se n/a.
    object_code: str = ""


class RegistroAudit(Protocol):
    def registra(self, evento: EventoAudit) -> None: ...


class RegistroAuditLog:
    """Sink sul log strutturato: nessun campo libero, nessun valore di input."""

    def registra(self, evento: EventoAudit) -> None:
        osservabilita.log().info(
            "audit.sicurezza",
            action_code=evento.action_code,
            actor_ref=str(evento.actor_ref) if evento.actor_ref else None,
            tenant_ref=str(evento.tenant_ref),
            target_ref=str(evento.target_ref) if evento.target_ref else None,
            scope_site_id=str(evento.scope_site_id) if evento.scope_site_id else None,
            outcome=evento.outcome,
            correlation_id=evento.correlation_id,
            reason_code=evento.reason_code or None,
            attore_verificato=evento.attore_verificato,
            object_code=evento.object_code or None,
        )
