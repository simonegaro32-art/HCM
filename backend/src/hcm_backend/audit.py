"""Registro di sicurezza su database (W-SEC-009; HCM-04 SEC-POL-020; HCM-07 DAT-017, DAT-019; HCM-10 INF-023).

Il registro e la tabella `security_audit_event` (migrazione 0012): RLS forzata per azienda, nessun UPDATE,
DELETE o TRUNCATE per nessuno (privilegi e trigger), ora presa dal server. Non c'e piu un registro sul log:
il log e condiviso fra le aziende (SEC-POL-020) e qui resta solo un contatore senza riferimenti.

Come si scrive (`RegistroAudit.registra(evento, conn)`):
- esito `consentito`, con la connessione della transazione del fatto: l'INSERT sta nella STESSA transazione
  (DAT-017: o il fatto e la sua prova, o nessuno dei due). Se l'INSERT fallisce la transazione si annulla e il
  chiamante vede l'errore: fail closed.
- esito `negato`, senza connessione: una transazione breve NUOVA, dopo il rollback di quella annullata, col
  contesto del tenant dell'IDENTITA (mai quello del percorso o dell'input). Se anche questa scrittura
  fallisce la risposta resta la negazione (mai un 500): nel log restano solo il nome della classe
  dell'errore e il contatore `hcm_audit_scrittura_fallita_total`, nessun riferimento.

L'evento non contiene dati personali ne credenziali: solo codici fissi e riferimenti opachi (UUID). Mai uno
username, un nome, un IP o un User-Agent; del client resta solo la famiglia (`web`, `android`).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Literal, Protocol

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import avvisi, contesto, metriche, osservabilita

Esito = Literal["consentito", "negato"]

_INSERISCI = text(
    "INSERT INTO security_audit_event (tenant_id, actor_kind, actor_ref, attore_verificato, action_code, "
    "outcome, reason_code, object_code, target_type, target_ref, subject_account_ref, scope_site_id, "
    "correlation_id, client_kind) "
    "VALUES (:t, :kind, :actor, :verificato, :azione, :esito, :motivo, :oggetto, :tipo, :target, :soggetto, "
    ":sede, :cid, :client) RETURNING id"
)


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
    # Tipo del bersaglio (codice fisso: account, session, alert, ...). Vuoto: `account` se c'e un bersaglio.
    target_type: str = ""
    # Account a cui l'evento si riferisce (soggetto dei login falliti, dei cambi di permessi). Vuoto: il
    # bersaglio, se e un account.
    subject_account_ref: uuid.UUID | None = None
    # `account` (con `actor_ref`), `anonimo` o `sistema`. Vuoto: `account` se c'e `actor_ref`, altrimenti
    # `anonimo`.
    actor_kind: str = ""
    client_kind: Literal["web", "android"] | None = None  # famiglia del client, mai l'User-Agent o l'IP


class RegistroAudit(Protocol):
    async def registra(self, evento: EventoAudit, conn: AsyncConnection | None = None) -> None: ...


def _parametri(evento: EventoAudit) -> dict[str, object]:
    tipo = evento.target_type or ("account" if evento.target_ref is not None else None)
    soggetto = evento.subject_account_ref
    if soggetto is None and tipo == "account":
        soggetto = evento.target_ref
    attore = evento.actor_kind or ("account" if evento.actor_ref is not None else "anonimo")
    cid = evento.correlation_id
    return {
        "t": evento.tenant_ref,
        "kind": attore,
        "actor": evento.actor_ref,
        "verificato": evento.attore_verificato,
        "azione": evento.action_code,
        "esito": evento.outcome,
        "motivo": evento.reason_code or None,
        "oggetto": evento.object_code or None,
        "tipo": tipo,
        "target": evento.target_ref,
        "soggetto": soggetto,
        "sede": evento.scope_site_id,
        # un identificativo fuori forma o assente (fuori da una richiesta) non si scrive: se ne genera uno
        "cid": cid if osservabilita.id_valido(cid) == cid else osservabilita.nuovo_id(),
        "client": evento.client_kind,
    }


class RegistroAuditDb:
    """Registro di produzione: scrive su `security_audit_event` e valuta gli alert nella transazione."""

    def __init__(self, engine: AsyncEngine) -> None:
        self.engine = engine

    async def _scrivi(self, conn: AsyncConnection, evento: EventoAudit) -> None:
        parametri = _parametri(evento)
        evento_id: uuid.UUID = (await conn.execute(_INSERISCI, parametri)).scalar_one()
        await avvisi.valuta(conn, evento, evento_id, parametri["soggetto"])  # type: ignore[arg-type]

    async def registra(self, evento: EventoAudit, conn: AsyncConnection | None = None) -> None:
        """Con `conn`: INSERT nella transazione del chiamante (errori propagati). Senza `conn`: transazione
        nuova e breve; per una negazione l'errore si inghiotte (contatore e nome della classe), per un esito
        consentito si propaga."""
        if conn is not None:
            await self._scrivi(conn, evento)
            return
        if evento.outcome == "consentito":
            async with contesto.transazione_async(self.engine, evento.tenant_ref) as nuova:
                await self._scrivi(nuova, evento)
            return
        try:
            async with contesto.transazione_async(self.engine, evento.tenant_ref) as nuova:
                await self._scrivi(nuova, evento)
        except Exception as exc:  # la risposta resta la negazione: mai un 500 per l'audit
            segnala_scrittura_fallita(exc)


def segnala_scrittura_fallita(exc: BaseException) -> None:
    """Solo il nome della classe e un contatore: nessun riferimento, nessun testo dell'errore."""
    metriche.AUDIT_SCRITTURA_FALLITA.inc()
    osservabilita.log().error("audit.scrittura_fallita", errore=exc.__class__.__name__)


class RegistroSenzaDatabase:
    """Senza database configurato non c'e dove scrivere: nessuna rotta di dominio e servita (503). Si conta
    soltanto, senza riferimenti: il log e condiviso fra le aziende e non e un registro."""

    async def registra(self, evento: EventoAudit, conn: AsyncConnection | None = None) -> None:
        metriche.AUDIT_NON_REGISTRATO.inc()
