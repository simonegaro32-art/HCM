"""Gestione account (W-SEC-002; REQ-SEC-002, CA-SEC-002-01; HCM-04 SEC-POL-006/007, HCM-08 API-006).

Regole (funzione pura `autorizza`, tabella di verita, default nega):
- D gestisce D, A, O; A gestisce A e O (mai D, nemmeno crearli); O non gestisce nessuno.
- Gli ambiti (sedi) assegnati e gli account gestiti stanno dentro gli ambiti attivi dell'attore. Una modifica
  o un cambio di stato ha effetti globali sull'account: se l'account ha sedi fuori dall'ambito dell'attore la
  richiesta e negata (403) anche su account multisede. D e limitato ai propri ambiti (provvisorio restrittivo,
  API-TBD-03).
- Un account fuori dall'ambito dell'attore non esiste per lui: assente dall'elenco e 404 su id.
- Nessuna auto-escalation: nessuno cambia il proprio ambito o riattiva se stesso; il ruolo non cambia mai.
- Non si sospende ne disattiva se stessi, ne l'ultimo D attivo (409), con lock sulle righe D per la gara.
  Regola provvisoria: HCM-08:84 lascia "proprieta account e ultimo D" da formalizzare prima del rilascio.
- L'elenco mostra gli account gestibili (A non vede i D); un account multisede coperto solo in parte
  resta visibile ma non gestibile.
- Transizioni: in_attesa o attivo -> sospeso o disattivato; sospeso -> attivo (in_attesa se la password
  temporanea non e mai stata cambiata) o disattivato; disattivato e terminale. in_attesa -> attivo solo al
  primo cambio password (W-SEC-003).

Identita e tenant: il tenant del percorso si confronta con l'identita, il contesto RLS arriva solo da
`contesto.transazione_async` con la sessione. Ruolo, stato e ambiti dell'attore si rileggono dal database a
ogni richiesta (`identita.carica_attore`): una sospensione ha effetto subito.

Password temporanea (DEC-53): generata con `secrets`, 8 caratteri senza ambigui, hash Argon2id,
valida 72 ore; mostrata una sola volta nella risposta di creazione, mai in log, eccezioni, audit o storico.
Nessun invito automatico (REQ-SEC-002).
"""

from __future__ import annotations

import asyncio
import re
import secrets
import string
import unicodedata
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Annotated, Any, Literal, Protocol

from argon2 import extract_parameters
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.json_schema import SkipJsonSchema
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import audit, contesto, errori, identita, osservabilita, password, permessi
from hcm_backend.identita import AMMINISTRATIVO, DIREZIONE, OPERATORE, Attore
from hcm_backend.realtime import Sessione

# TBD-22 provvisorio: validita della password temporanea (HCM-04 TBD-22, API-TBD-02), da confermare.
VALIDITA_PASSWORD_TEMPORANEA = timedelta(hours=72)
LUNGHEZZA_PASSWORD_TEMPORANEA = password.LUNGHEZZA_TEMPORANEA  # DEC-53
# Senza caratteri ambigui (I, l, O, 0, 1): la password si detta o si copia a mano.
ALFABETO_PASSWORD_TEMPORANEA = "".join(
    c for c in string.ascii_uppercase + string.ascii_lowercase + string.digits if c not in "IlO01"
)
LIMITE_PAGINA = 100
_USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,63}")
_IF_MATCH = re.compile(r'(?:W/)?"?(\d{1,18})"?')
_CODICE_MOTIVO = r"^[a-z][a-z_]{2,39}$"

Orologio = Callable[[], datetime]


def adesso_utc() -> datetime:
    return datetime.now(UTC)


# --- Errori di dominio (mappati su problem+json in main) ----------------------------------------


class ErroreAccount(Exception):
    """Errore di dominio con stato HTTP e voce stabile: nessun testo libero, nessun dato in ingresso.

    `motivo` (codice fisso), `target` e `sedi` servono solo all'audit della negazione, che si registra dopo
    l'annullamento della transazione (W-SEC-001, minore m3): mai nel corpo della risposta.
    """

    status = 500
    voce: tuple[str, str] | None = None

    def __init__(
        self,
        motivo: str = "",
        target: uuid.UUID | None = None,
        sedi: frozenset[uuid.UUID] | set[uuid.UUID] | None = None,
        oggetto: str = "",
    ) -> None:
        super().__init__(motivo)
        self.motivo = motivo
        self.target = target
        self.sedi: frozenset[uuid.UUID] = frozenset(sedi or ())
        self.oggetto = oggetto  # chiave di permesso o tipo di delega dal catalogo, mai testo libero


class NonAutenticato(ErroreAccount):
    """Attore non attivo, assente o con revisione diversa: l'audit usa l'attore del ticket, non verificato."""

    status = 401


class NonConsentito(ErroreAccount):
    status = 403


class NonTrovato(ErroreAccount):
    status = 404


class RichiestaNonValida(ErroreAccount):
    """422 semantico (non di forma): il campo indicato e un nome fisso, mai il valore ricevuto."""

    status = 422

    def __init__(
        self,
        motivo: str = "",
        target: uuid.UUID | None = None,
        sedi: frozenset[uuid.UUID] | set[uuid.UUID] | None = None,
        oggetto: str = "",
        campo: str = "sconosciuto",
    ) -> None:
        super().__init__(motivo, target, sedi, oggetto)
        self.campo = campo


class ConflittoRisorsa(ErroreAccount):
    status = 409


class TransizioneNonValida(ErroreAccount):
    status = 409
    voce = errori.TRANSIZIONE_NON_VALIDA


class VersioneDiversa(ErroreAccount):
    status = 412


class PrecondizioneRichiesta(ErroreAccount):
    status = 428


class AnalisiImpattiFallita(ErroreAccount):
    status = 503


# --- Normalizzazione dello username -------------------------------------------------------------


def normalizza_username(valore: str) -> str:
    """NFKC, minuscolo con casefold, poi solo `[a-z0-9._-]` di 3-64 caratteri, iniziale alfanumerica.

    Prima si normalizza, poi si valida: `ALICE`, `alice` e la forma a larghezza piena coincidono (stesso
    account), mentre spazi, maiuscole residue e caratteri non ASCII dopo la normalizzazione sono rifiutati.
    """
    n = unicodedata.normalize("NFKC", unicodedata.normalize("NFKC", valore).casefold())
    if not _USERNAME.fullmatch(n):
        raise ValueError("username non ammesso")
    return n


# --- Regole chi-gestisce-chi --------------------------------------------------------------------


class Azione(StrEnum):
    CREA = "create"
    MODIFICA = "update"
    SOSPENDI = "suspend"
    RIATTIVA = "reactivate"
    DISATTIVA = "deactivate"
    RESET_PASSWORD = "reset-password"  # noqa: S105 (nome di un'azione, non una password)
    RESET_TOTP = "reset-totp"  # W-SEC-005, PER-014


_GESTIBILI: dict[str, frozenset[str]] = {
    DIREZIONE: frozenset({DIREZIONE, AMMINISTRATIVO, OPERATORE}),
    AMMINISTRATIVO: frozenset({AMMINISTRATIVO, OPERATORE}),
    OPERATORE: frozenset(),
}


def autorizza(
    ruolo_attore: str,
    azione: Azione,
    ruolo_bersaglio: str,
    *,
    scope_attore: frozenset[uuid.UUID],
    scope_bersaglio: frozenset[uuid.UUID],
    stesso_account: bool = False,
    tocca_scope: bool = False,
) -> bool:
    """True solo se l'azione e consentita. `scope_bersaglio` e l'insieme delle sedi coinvolte (quelle
    dell'account, piu quelle da assegnare). Tutto cio che non e elencato e negato."""
    if not isinstance(azione, Azione) or ruolo_bersaglio not in _GESTIBILI.get(ruolo_attore, frozenset()):
        return False
    if not scope_bersaglio or not scope_bersaglio <= scope_attore:
        return False
    if stesso_account and (
        azione in (Azione.CREA, Azione.RIATTIVA, Azione.RESET_PASSWORD, Azione.RESET_TOTP)
        or (azione is Azione.MODIFICA and tocca_scope)
    ):
        return False
    return True


def motivo_negazione(
    ruolo_attore: str,
    ruolo_bersaglio: str,
    scope_attore: frozenset[uuid.UUID],
    scope_bersaglio: frozenset[uuid.UUID] | set[uuid.UUID],
    stesso_account: bool,
    tocca_scope: bool = False,
) -> str:
    """Codice fisso del motivo di una negazione (audit): mai testo libero."""
    if ruolo_bersaglio not in _GESTIBILI.get(ruolo_attore, frozenset()):
        return "ruolo_non_consentito"
    if not scope_bersaglio or not scope_bersaglio <= scope_attore:
        return "ambito_insufficiente"
    if stesso_account:
        return "auto_escalation"
    return "ambito_insufficiente" if tocca_scope else "non_consentito"


def prossimo_stato(azione: Azione, stato: str, password_da_cambiare: bool) -> str | None:
    """Stato di arrivo, o None se la transizione non e ammessa."""
    if azione is Azione.SOSPENDI and stato in ("in_attesa", "attivo"):
        return "sospeso"
    if azione is Azione.DISATTIVA and stato in ("in_attesa", "attivo", "sospeso"):
        return "disattivato"
    if azione is Azione.RIATTIVA and stato == "sospeso":
        return "in_attesa" if password_da_cambiare else "attivo"
    return None


# --- Password temporanea ------------------------------------------------------------------------


def genera_password_temporanea() -> str:
    return "".join(secrets.choice(ALFABETO_PASSWORD_TEMPORANEA) for _ in range(LUNGHEZZA_PASSWORD_TEMPORANEA))


@dataclass(frozen=True)
class StatoCredenziale:
    must_change: bool
    temp_expires_at: datetime | None


def credenziale_utilizzabile(cred: StatoCredenziale, adesso: datetime) -> bool:
    """Una password temporanea vale fino alla scadenza inclusa; senza scadenza e da cambiare si nega.

    L'applicazione al login arriva con W-SEC-003: qui c'e la regola, provata a 72 h esatte e a 72 h + 1 s.
    """
    if not cred.must_change:
        return True
    return cred.temp_expires_at is not None and adesso <= cred.temp_expires_at


def parametri_algoritmo(hash_salvato: str) -> str:
    p = extract_parameters(hash_salvato)
    return f"argon2id;v={p.version};t={p.time_cost};m={p.memory_cost};p={p.parallelism}"


# --- Modelli di ingresso e uscita ---------------------------------------------------------------

Ruolo = Literal["direzione", "amministrativo", "operatore"]
Stato = Literal["in_attesa", "attivo", "sospeso", "disattivato"]


def _nome_visualizzato(v: str) -> str:
    v = v.strip()
    if not v or any(unicodedata.category(c).startswith("C") for c in v):
        raise ValueError("nome non ammesso")
    return v


class CreaAccount(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(max_length=128)
    display_name: str = Field(min_length=1, max_length=120)
    role_code: Ruolo
    site_ids: list[uuid.UUID] = Field(min_length=1, max_length=50)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        return normalizza_username(v)

    @field_validator("display_name")
    @classmethod
    def _nome(cls, v: str) -> str:
        return _nome_visualizzato(v)


class ModificaAccount(BaseModel):
    """`role_code` e dichiarato solo per rifiutarlo (403): il ruolo non cambia mai. Campi ignoti: 422."""

    model_config = ConfigDict(extra="forbid")
    display_name: str | None = Field(default=None, min_length=1, max_length=120)
    site_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=50)
    # Fuori dal contratto OpenAPI (SkipJsonSchema) ma validato: se presente la richiesta e rifiutata con 403
    # esplicito (il ruolo non cambia mai); un campo del tutto sconosciuto resta 422.
    role_code: SkipJsonSchema[str | None] = None

    @field_validator("display_name")
    @classmethod
    def _nome(cls, v: str | None) -> str | None:
        return None if v is None else _nome_visualizzato(v)

    @model_validator(mode="after")
    def _almeno_un_campo(self) -> ModificaAccount:
        if self.display_name is None and self.site_ids is None and self.role_code is None:
            raise ValueError("nessun campo da modificare")
        return self


class MotivoStato(BaseModel):
    """Motivo obbligatorio di sospensione e disattivazione: codice (catalogo: API-TBD-01) e nota."""

    model_config = ConfigDict(extra="forbid")
    reason_code: Annotated[str, Field(pattern=_CODICE_MOTIVO)]
    reason_note: str | None = Field(default=None, max_length=500)

    @field_validator("reason_note")
    @classmethod
    def _nota(cls, v: str | None) -> str | None:
        if v is not None and any(unicodedata.category(c).startswith("C") for c in v):
            raise ValueError("nota non ammessa")  # niente caratteri di controllo (log e storico)
        return v


class Impatto(BaseModel):
    """Elemento impattato dal cambio di stato (visite non fattibili, W-VIS-001). Solo riferimenti opachi."""

    tipo: str = Field(max_length=40)
    riferimento_id: uuid.UUID


class AccountPubblico(BaseModel):
    """Proiezione dell'account: mai credenziali, mai revisione di autenticazione."""

    id: uuid.UUID
    username: str
    display_name: str
    role_code: Ruolo
    status: Stato
    site_ids: list[uuid.UUID]
    version: int
    created_at: datetime
    updated_at: datetime


class PaginaAccount(BaseModel):
    items: list[AccountPubblico]
    next_cursor: uuid.UUID | None
    as_of: datetime


class CreazioneAccount(BaseModel):
    account: AccountPubblico
    password_temporanea: str
    temp_expires_at: datetime


class ReimpostazionePassword(CreazioneAccount):
    """Reset manuale (HCM-04 §5.3): nuova password temporanea mostrata una sola volta, come alla creazione."""


class RichiestaResetTotp(BaseModel):
    """Corpo del reset del TOTP (HCM-04 §5.3, PER-014). `identity_verified` e un valore letterale
    obbligatorio: il responsabile dichiara di aver verificato l'identita della persona fuori banda (la
    procedura la definisce il titolare prima del rilascio). Il motivo finisce nell'audit; la dichiarazione
    e implicita in ogni evento `account.reset_totp` consentito (senza di essa la richiesta e un 422). Mai la
    prova."""

    model_config = ConfigDict(extra="forbid")
    reason_code: Annotated[str, Field(pattern=_CODICE_MOTIVO)]
    identity_verified: Literal[True]


@dataclass(frozen=True)
class EsitoResetTotp:
    """Esito interno del reset del TOTP: l'account e, solo per l'avviso dopo il commit, l'email verificata e
    lo username. Non e un modello di risposta (l'email non esce mai dall'API)."""

    account: AccountPubblico
    email: str | None = field(repr=False)
    username: str = field(repr=False)


class EsitoStato(BaseModel):
    account: AccountPubblico
    impatti: list[Impatto]


class AnalisiImpattiSospensione(Protocol):
    """Aggancio per le visite impattate (`rivalutazione.ImpattiSospensione`). Eseguita nella stessa
    transazione dello stato, dopo la sua scrittura, per sospensione, disattivazione e riattivazione."""

    async def analizza(
        self, conn: AsyncConnection, tenant_id: uuid.UUID, account_id: uuid.UUID
    ) -> list[Impatto]: ...


class NessunaVisita:
    """Predefinita senza pianificazione (prove isolate): nessun impatto."""

    async def analizza(
        self, conn: AsyncConnection, tenant_id: uuid.UUID, account_id: uuid.UUID
    ) -> list[Impatto]:
        return []


def versione_da_if_match(valore: str | None) -> int:
    """`If-Match: "3"` (o W/"3", o 3). Assente o illeggibile: 428. `*` non e ammesso."""
    m = _IF_MATCH.fullmatch((valore or "").strip())
    if not m:
        raise PrecondizioneRichiesta
    return int(m.group(1))


# --- Servizio -----------------------------------------------------------------------------------

_COLONNE = (
    "a.id, a.username_normalized, a.display_name, a.role_code, a.status, a.version, a.created_at, "
    "a.updated_at, COALESCE((SELECT array_agg(s.site_id ORDER BY s.site_id) FROM account_site_scope s "
    "WHERE s.tenant_id = a.tenant_id AND s.account_id = a.id AND s.revoked_at IS NULL), '{}') AS site_ids, "
    "a.privacy_state"
)
_PER_ID = text(f"SELECT {_COLONNE} FROM account a WHERE a.tenant_id = :t AND a.id = :id")  # noqa: S608
_PER_ID_BLOCCO = text(
    f"SELECT {_COLONNE} FROM account a WHERE a.tenant_id = :t AND a.id = :id FOR NO KEY UPDATE OF a"  # noqa: S608
)
_ELENCO = text(
    f"SELECT {_COLONNE} FROM account a WHERE a.tenant_id = :t "  # noqa: S608
    "AND EXISTS (SELECT 1 FROM account_site_scope m WHERE m.tenant_id = a.tenant_id AND m.account_id = a.id "
    "AND m.revoked_at IS NULL AND m.site_id = ANY(:mie)) AND a.role_code = ANY(:ruoli) "
    "AND (CAST(:stato AS text) IS NULL OR a.status = CAST(:stato AS text)) "
    "AND (CAST(:sede AS uuid) IS NULL OR EXISTS (SELECT 1 FROM account_site_scope f "
    "WHERE f.tenant_id = a.tenant_id AND f.account_id = a.id AND f.revoked_at IS NULL "
    "AND f.site_id = CAST(:sede AS uuid))) "
    "AND (CAST(:cursore AS uuid) IS NULL OR a.id > CAST(:cursore AS uuid)) ORDER BY a.id LIMIT :limite"
)
_BLOCCA_DIREZIONI = text(
    "SELECT id FROM account WHERE tenant_id = :t AND role_code = 'direzione' AND status = 'attivo' "
    "ORDER BY id FOR NO KEY UPDATE"
)
# Le credenziali non si leggono ne si scrivono con SQL diretto: il runtime non ha privilegi sulla tabella
# (migrazione 0009, scelta R-B); passano solo le funzioni minime, che ricavano l'azienda dal contesto.
_CREDENZIALE = text("SELECT must_change FROM auth_cred_stato(:id)")
_CRED_CREA = text("SELECT auth_cred_crea(:id, :h, :alg, :scade, :now)")
_CRED_IMPOSTA = text("SELECT auth_cred_imposta(:id, :h, :alg, true, :scade, :now)")
# Reset del TOTP (W-SEC-005): stato e rimozione del segreto passano dalle funzioni `auth_totp_*` (0009).
_TOTP_ATTIVAZIONE = text("SELECT enabled_at FROM auth_totp_leggi(:id)")
_TOTP_ELIMINA = text("SELECT auth_totp_elimina(:id)")
_EMAIL_VERIFICATA = text("SELECT verified_email FROM account WHERE tenant_id = :t AND id = :id")


@dataclass(frozen=True)
class Bersaglio:
    id: uuid.UUID
    username: str
    display_name: str
    ruolo: str
    stato: str
    versione: int
    creato: datetime
    aggiornato: datetime
    site_ids: frozenset[uuid.UUID]
    privacy: str = "normale"  # `privacy_state` (W-HIS-002): normale, limitato, anonimizzato

    @classmethod
    def da_riga(cls, r: tuple[object, ...]) -> Bersaglio:
        return cls(
            id=uuid.UUID(str(r[0])),
            username=str(r[1]),
            display_name=str(r[2]),
            ruolo=str(r[3]),
            stato=str(r[4]),
            versione=int(str(r[5])),
            creato=r[6],  # type: ignore[arg-type]
            aggiornato=r[7],  # type: ignore[arg-type]
            site_ids=frozenset(r[8]),  # type: ignore[call-overload]
            privacy=str(r[9]),
        )

    def pubblico(self, visibili: frozenset[uuid.UUID]) -> AccountPubblico:
        """Solo le sedi dell'ambito dell'attore: le altre non si rivelano."""
        return AccountPubblico(
            id=self.id,
            username=self.username,
            display_name=self.display_name,
            role_code=self.ruolo,  # type: ignore[arg-type]
            status=self.stato,  # type: ignore[arg-type]
            site_ids=sorted(self.site_ids & visibili),
            version=self.versione,
            created_at=self.creato,
            updated_at=self.aggiornato,
        )


def _sede(sedi: frozenset[uuid.UUID] | set[uuid.UUID] | list[uuid.UUID]) -> uuid.UUID | None:
    return next(iter(sedi)) if len(set(sedi)) == 1 else None


def evento_audit(
    origine: Attore | Sessione,
    action_code: str,
    esito: audit.Esito,
    target: uuid.UUID | None,
    sedi: frozenset[uuid.UUID] | set[uuid.UUID] | list[uuid.UUID],
    motivo: str = "",
    *,
    verificato: bool = True,
    oggetto: str = "",
    tipo: str = "",
    soggetto: uuid.UUID | None = None,
) -> audit.EventoAudit | None:
    """Evento di audit dall'identita (`Attore` o `Sessione`): azienda e attore mai dal percorso o dall'input.
    None se non c'e un account da registrare (sessione tecnica)."""
    if origine.account_id is None:
        return None
    return audit.EventoAudit(
        action_code=action_code,
        actor_ref=origine.account_id,
        tenant_ref=origine.tenant_id,
        target_ref=target,
        scope_site_id=_sede(sedi),
        outcome=esito,
        correlation_id=osservabilita.correlazione_corrente() or "",
        reason_code=motivo,
        attore_verificato=verificato,
        object_code=oggetto,
        target_type=tipo,
        subject_account_ref=soggetto,
    )


async def esegui_protetto(
    conn: AsyncConnection, istruzione: Any, parametri: dict[str, Any], target: uuid.UUID
) -> Any:
    """Esegue una scrittura mappando il rifiuto dei trigger di 0008 (23514), la seconda barriera: HINT
    `concedente_non_attivo` (chi concede o revoca non e piu un D attivo) -> 401 come ogni sessione non piu
    valida; ogni altra invariante (bersaglio disattivato, sede tolta nel frattempo) -> 409 `stato_cambiato`.
    Mai 500. Il rollback e quello dell'`async with` che racchiude la transazione."""
    try:
        return await conn.execute(istruzione, parametri)
    except IntegrityError as exc:
        if getattr(exc.orig, "sqlstate", None) != "23514":
            raise
        if getattr(getattr(exc.orig, "diag", None), "message_hint", None) == "concedente_non_attivo":
            raise NonAutenticato("sessione_non_valida") from exc
        raise TransizioneNonValida("stato_cambiato", target) from exc


@asynccontextmanager
async def registra_negazioni(
    registro: audit.RegistroAudit, sessione: Sessione, action_code: str, tipo_target: str = ""
) -> AsyncIterator[None]:
    """Registra l'audit di ogni negazione (401, 403, 404, 409, 412, 422) dopo il rollback.

    Va aperto PRIMA della transazione (`async with registra_negazioni(..), contesto.transazione_async(..)`):
    l'evento esce dal perimetro annullato e si scrive in una transazione NUOVA e breve, col tenant
    dell'identita (W-SEC-009): il rollback del fatto non lo cancella. Se la scrittura fallisce, la risposta
    resta la negazione (`RegistroAuditDb.registra` inghiotte l'errore e conta). Gli errori senza motivo (428,
    503) non sono negazioni.
    """
    try:
        yield
    except ErroreAccount as exc:
        if exc.motivo:
            evento = evento_audit(
                sessione,
                action_code,
                "negato",
                exc.target,
                exc.sedi,
                exc.motivo,
                verificato=not isinstance(exc, NonAutenticato),
                oggetto=exc.oggetto,
                tipo=tipo_target,
            )
            if evento is not None:
                await registro.registra(evento)
        raise


class ServizioAccount:
    def __init__(
        self,
        engine: AsyncEngine,
        registro: audit.RegistroAudit,
        impatti: AnalisiImpattiSospensione | None = None,
        orologio: Orologio = adesso_utc,
    ) -> None:
        self.engine = engine
        self.registro = registro
        self.impatti: AnalisiImpattiSospensione = impatti or NessunaVisita()
        self.orologio = orologio

    # -- utilita ---------------------------------------------------------------------------------

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: Attore | Sessione,
        azione: str,
        esito: audit.Esito,
        target: uuid.UUID | None,
        sedi: frozenset[uuid.UUID] | set[uuid.UUID] | list[uuid.UUID],
        motivo: str = "",
        *,
        verificato: bool = True,
    ) -> None:
        """Registra un evento `account.<azione>` NELLA transazione del fatto (W-SEC-009). `attore` e un
        `Attore` (verificato) o la `Sessione` del ticket (non verificato: 401). Azienda e attore vengono
        sempre dall'identita, mai dal percorso."""
        evento = evento_audit(attore, f"account.{azione}", esito, target, sedi, motivo, verificato=verificato)
        if evento is not None:
            await self.registro.registra(evento, conn)

    def _negazioni(self, sessione: Sessione, azione: str) -> AbstractAsyncContextManager[None]:
        """Audit di ogni negazione, dopo il rollback (vedi `registra_negazioni`)."""
        return registra_negazioni(self.registro, sessione, f"account.{azione}")

    @staticmethod
    def _nega(
        target: uuid.UUID | None,
        sedi: frozenset[uuid.UUID] | set[uuid.UUID] | list[uuid.UUID],
        motivo: str,
    ) -> NonConsentito:
        """Costruisce il 403: l'audit lo scrive `_negazioni` all'uscita dalla transazione."""
        return NonConsentito(motivo, target, frozenset(sedi))

    @staticmethod
    def _chiave_consentita(attore: Attore, ruolo_bersaglio: str, sedi: frozenset[uuid.UUID]) -> bool:
        """La chiave di gestione del ruolo del bersaglio e consentita all'attore su tutte le sedi coinvolte
        (deny, delega e catalogo: `permessi.consentito`). Per D e A sulle sedi dell'ambito e sempre vera
        salvo un deny: un A con deny su `account.ordinari.gestire` non gestisce nessuno (W-SEC-001)."""
        chiave = permessi.chiave_gestione_account(ruolo_bersaglio)
        return bool(sedi) and all(permessi.consentito(attore, chiave, s) for s in sedi)

    async def _attore(self, conn: AsyncConnection, sessione: Sessione) -> Attore:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            # Account assente, non attivo, di altra azienda o con revisione diversa: stessa risposta. L'audit
            # (`sessione_non_valida`) usa l'attore del ticket, marcato non verificato.
            raise NonAutenticato("sessione_non_valida")
        return self.limita_gestione(attore)

    @staticmethod
    def limita_gestione(attore: Attore) -> Attore:
        """Un deny sulla chiave di gestione toglie le sedi corrispondenti dall'ambito di gestione; senza
        alcuna sede abilitata (A con deny su tutte le sedi) ogni rotta account e negata (403)."""
        if attore.ruolo in (DIREZIONE, AMMINISTRATIVO) and attore.site_ids:
            abilitate = permessi.sedi_abilitate(attore, permessi.CH_ORDINARI)
            if not abilitate:
                raise NonConsentito("permesso_negato")
            attore = replace(attore, site_ids=abilitate)
        return attore

    async def _bersaglio(
        self, conn: AsyncConnection, attore: Attore, account_id: uuid.UUID, *, blocca: bool
    ) -> Bersaglio:
        riga = (
            await conn.execute(
                _PER_ID_BLOCCO if blocca else _PER_ID, {"t": attore.tenant_id, "id": account_id}
            )
        ).one_or_none()
        if riga is None:
            raise NonTrovato
        b = Bersaglio.da_riga(tuple(riga))
        if not b.site_ids & attore.site_ids:  # fuori ambito: non esiste, come un id inesistente
            raise NonTrovato("bersaglio_fuori_ambito", b.id)
        if b.ruolo not in _GESTIBILI.get(attore.ruolo, frozenset()):
            # Ruolo non gestibile dall'attore (A verso D): per lui non esiste, come nell'elenco (minore m4).
            # Piu restrittivo di W-SEC-002 (lettura e mutazioni davano 403); creare un D resta 403.
            raise NonTrovato("bersaglio_non_gestibile", b.id)
        return b

    # -- letture ---------------------------------------------------------------------------------

    async def elenca(
        self,
        sessione: Sessione,
        stato: str | None,
        sede: uuid.UUID | None,
        cursore: uuid.UUID | None,
        limite: int,
    ) -> PaginaAccount:
        limite = max(1, min(limite, LIMITE_PAGINA))
        async with (
            self._negazioni(sessione, "list"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if attore.ruolo not in (DIREZIONE, AMMINISTRATIVO):
                raise self._nega(None, set(), "ruolo_non_consentito")
            if sede is not None and sede not in attore.site_ids:
                # Filtro su una sede fuori ambito: pagina vuota, indistinguibile da una sede senza account.
                await self._audit(conn, attore, "list", "consentito", None, set())
                return PaginaAccount(items=[], next_cursor=None, as_of=self.orologio())
            righe = (
                await conn.execute(
                    _ELENCO,
                    {
                        "t": attore.tenant_id,
                        "mie": sorted(attore.site_ids),
                        "ruoli": sorted(_GESTIBILI[attore.ruolo]),  # solo gli account gestibili (API-006)
                        "stato": stato,
                        "sede": sede,
                        "cursore": cursore,
                        "limite": limite + 1,
                    },
                )
            ).all()
            await self._audit(conn, attore, "list", "consentito", None, set())
        elementi = [Bersaglio.da_riga(tuple(r)) for r in righe]
        pagina = elementi[:limite]
        return PaginaAccount(
            items=[b.pubblico(attore.site_ids) for b in pagina],
            next_cursor=pagina[-1].id if len(elementi) > limite else None,
            as_of=self.orologio(),
        )

    async def leggi(self, sessione: Sessione, account_id: uuid.UUID) -> AccountPubblico:
        async with (
            self._negazioni(sessione, "read"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if attore.ruolo not in (DIREZIONE, AMMINISTRATIVO):
                raise self._nega(None, set(), "ruolo_non_consentito")
            b = await self._bersaglio(conn, attore, account_id, blocca=False)
            await self._audit(conn, attore, "read", "consentito", b.id, b.site_ids & attore.site_ids)
        return b.pubblico(attore.site_ids)

    # -- creazione -------------------------------------------------------------------------------

    async def crea(self, sessione: Sessione, dati: CreaAccount) -> CreazioneAccount:
        async with (
            self._negazioni(sessione, "create"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            return await self.crea_in(conn, attore, dati)

    async def crea_in(
        self,
        conn: AsyncConnection,
        attore: Attore,
        dati: CreaAccount,
        operator_id: uuid.UUID | None = None,
    ) -> CreazioneAccount:
        """Crea l'account nella transazione del chiamante (`conn`), con le STESSE regole e lo stesso audit di
        `POST T/accounts`. `attore` e quello gia limitato da `limita_gestione`. `operator_id` collega
        l'account a un operatore della stessa azienda (W-STA-001: solo ruolo `operatore`, FK composta e
        indice unico lo garantiscono anche nel database). Le negazioni sono `NonConsentito`: l'audit lo scrive
        il contesto `registra_negazioni` del chiamante."""
        sedi = frozenset(dati.site_ids)
        in_chiaro = genera_password_temporanea()
        adesso = self.orologio()
        scade = adesso + VALIDITA_PASSWORD_TEMPORANEA
        nuovo = uuid.uuid4()
        if not autorizza(
            attore.ruolo, Azione.CREA, dati.role_code, scope_attore=attore.site_ids, scope_bersaglio=sedi
        ):
            raise self._nega(
                None,
                sedi,
                motivo_negazione(attore.ruolo, dati.role_code, attore.site_ids, sedi, False),
            )
        if not self._chiave_consentita(attore, dati.role_code, sedi):
            raise self._nega(None, sedi, "permesso_negato")
        hash_password = await asyncio.to_thread(password.calcola_hash_temporanea, in_chiaro)
        p = {"t": attore.tenant_id, "id": nuovo, "now": adesso, "actor": attore.account_id}
        try:
            await conn.execute(
                text(
                    "INSERT INTO account (id, tenant_id, username_normalized, display_name, "
                    "role_code, status, created_at, created_by, updated_at, updated_by, operator_id) "
                    "VALUES (:id, :t, :u, :n, :r, 'in_attesa', :now, :actor, :now, :actor, :op)"
                ),
                {**p, "u": dati.username, "n": dati.display_name, "r": dati.role_code, "op": operator_id},
            )
        except IntegrityError as exc:
            if (
                getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                == "account_tenant_username_key"
            ):
                raise ConflittoRisorsa("username_duplicato") from None  # non si riflette lo username
            raise
        for sede in sorted(sedi):
            await conn.execute(
                text(
                    "INSERT INTO account_site_scope "
                    "(tenant_id, account_id, site_id, granted_at, granted_by) "
                    "VALUES (:t, :id, :s, :now, :actor)"
                ),
                {**p, "s": sede},
            )
        await conn.execute(
            _CRED_CREA,
            {**p, "h": hash_password, "alg": parametri_algoritmo(hash_password), "scade": scade},
        )
        await self._evento(conn, attore, nuovo, None, "in_attesa", "creazione", None, adesso)
        await self._audit(conn, attore, "create", "consentito", nuovo, sedi)
        b = Bersaglio(
            nuovo, dati.username, dati.display_name, dati.role_code, "in_attesa", 1, adesso, adesso, sedi
        )
        return CreazioneAccount(
            account=b.pubblico(attore.site_ids), password_temporanea=in_chiaro, temp_expires_at=scade
        )

    async def _evento(
        self,
        conn: AsyncConnection,
        attore: Attore,
        account_id: uuid.UUID,
        da: str | None,
        a: str,
        codice: str,
        nota: str | None,
        adesso: datetime,
    ) -> None:
        await conn.execute(
            text(
                "INSERT INTO account_status_event (tenant_id, account_id, from_status, to_status, "
                "reason_code, reason_note, actor_account_id, recorded_at, correlation_id) "
                "VALUES (:t, :id, :da, :a, :c, :nota, :actor, :now, :cid)"
            ),
            {
                "t": attore.tenant_id,
                "id": account_id,
                "da": da,
                "a": a,
                "c": codice,
                "nota": nota,
                "actor": attore.account_id,
                "now": adesso,
                "cid": osservabilita.correlazione_corrente() or "",
            },
        )

    async def _revoca_per_sede(
        self,
        conn: AsyncConnection,
        attore: Attore,
        account_id: uuid.UUID,
        sedi: list[uuid.UUID],
    ) -> list[audit.EventoAudit]:
        """Togliere una sede revoca nella stessa transazione le deleghe e le eccezioni `allow` su quella sede
        (W-SEC-001): riassegnarla non le fa rivivere. I `deny` NON si revocano: sono restrizioni e restano
        attivi, cosi riassegnare la sede non cancella un limite imposto dalla Direzione (scelta piu
        restrittiva del piano: il D puo toglierli con la sostituzione dell'insieme). Gli eventi si registrano
        nella stessa transazione, dal chiamante (W-SEC-009)."""
        parametri = {
            "actor": attore.account_id,
            "t": attore.tenant_id,
            "id": account_id,
            "sedi": sedi,
        }
        from hcm_backend import storico  # import locale: `storico` importa da questo modulo

        eventi: list[audit.EventoAudit] = []
        voci = (
            (
                "permessi.eccezione.revocata",
                "UPDATE permission_exception SET revoked_at = now(), revoked_by = :actor "
                "WHERE tenant_id = :t AND account_id = :id AND revoked_at IS NULL AND effect = 'allow' "
                "AND scope_site_id = ANY(:sedi) RETURNING permission_key, scope_site_id",
            ),
            (
                "permessi.delega.revocata",
                "UPDATE delegation SET revoked_at = now(), revoked_by = :actor "
                "WHERE tenant_id = :t AND account_id = :id AND revoked_at IS NULL "
                "AND site_id = ANY(:sedi) RETURNING kind, site_id",
            ),
        )
        for codice, istruzione in voci:
            for oggetto, sede in (await esegui_protetto(conn, text(istruzione), parametri, account_id)).all():
                evento = evento_audit(
                    attore,
                    codice,
                    "consentito",
                    account_id,
                    {sede},
                    "sede_rimossa",
                    # come il PUT: `<chiave>:<allow|deny>` per le eccezioni (qui sempre allow)
                    oggetto=f"{oggetto}:allow" if codice.startswith("permessi.eccezione") else str(oggetto),
                )
                if evento is not None:
                    eventi.append(evento)
                # storico operativo (W-LIF-008, L7): stessa transazione, solo l'esito (qui sempre ridotti)
                await storico.registra(
                    conn,
                    tenant_id=attore.tenant_id,
                    site_id=sede,
                    aggregate_type="account_permessi",
                    aggregate_id=account_id,
                    event_type="account.permessi_modificati",
                    actor_account_id=attore.account_id,
                    after={"esito": "ridotti"},
                    reason_code="sede_rimossa",
                )
        return eventi

    # -- modifica --------------------------------------------------------------------------------

    async def modifica(
        self, sessione: Sessione, account_id: uuid.UUID, dati: ModificaAccount, versione: int
    ) -> AccountPubblico:
        adesso = self.orologio()
        async with (
            self._negazioni(sessione, "update"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if attore.ruolo not in (DIREZIONE, AMMINISTRATIVO):
                raise self._nega(None, set(), "ruolo_non_consentito")
            b = await self._bersaglio(conn, attore, account_id, blocca=True)
            nuove = frozenset(dati.site_ids) if dati.site_ids is not None else None
            coinvolte = b.site_ids | (nuove or frozenset())
            consentito = autorizza(
                attore.ruolo,
                Azione.MODIFICA,
                b.ruolo,
                scope_attore=attore.site_ids,
                scope_bersaglio=coinvolte,
                stesso_account=b.id == attore.account_id,
                tocca_scope=nuove is not None,
            )
            if not consentito:
                motivo = motivo_negazione(
                    attore.ruolo,
                    b.ruolo,
                    attore.site_ids,
                    coinvolte,
                    b.id == attore.account_id,
                    nuove is not None,
                )
                raise self._nega(b.id, b.site_ids & attore.site_ids, motivo)
            if not self._chiave_consentita(attore, b.ruolo, coinvolte):
                raise self._nega(b.id, b.site_ids & attore.site_ids, "permesso_negato")
            if dati.role_code is not None:  # il ruolo non cambia via PATCH (DEC-33, `permessi`)
                motivo_ruolo = (
                    "ruolo_immutabile" if not permessi.CAMBIO_RUOLO_AMMESSO else "cambio_ruolo_assente"
                )
                raise self._nega(b.id, b.site_ids & attore.site_ids, motivo_ruolo)
            if b.versione != versione:
                raise VersioneDiversa("versione_diversa", b.id, b.site_ids & attore.site_ids)
            if b.stato == "disattivato":
                # Terminale: nemmeno l'anagrafica cambia.
                raise TransizioneNonValida("transizione_non_valida", b.id, b.site_ids & attore.site_ids)
            if nuove is not None and nuove != b.site_ids:
                # W-STA-002 (D4): l'ambito di un account collegato a un operatore deriva dalla sua sede
                # principale e dai trasferimenti (`identita.ambito_operatore`): non si cambia a mano.
                collegato = (
                    await conn.execute(
                        text("SELECT operator_id FROM account WHERE tenant_id = :t AND id = :id"),
                        {"t": attore.tenant_id, "id": b.id},
                    )
                ).scalar_one_or_none()
                if collegato is not None:
                    raise RichiestaNonValida(
                        "ambito_gestito_da_operatore", b.id, b.site_ids & attore.site_ids, "", "site_ids"
                    )
            nome = dati.display_name if dati.display_name is not None else b.display_name
            aumento = (
                1 if nuove is not None and nuove != b.site_ids else 0
            )  # gli ambiti cambiano l'autorizzazione
            nuova_versione = (
                await conn.execute(
                    text(
                        "UPDATE account SET display_name = :n, version = version + 1, "
                        "auth_revision = auth_revision + :inc, updated_at = :now, updated_by = :actor "
                        "WHERE tenant_id = :t AND id = :id RETURNING version"
                    ),
                    {
                        "n": nome,
                        "inc": aumento,
                        "now": adesso,
                        "actor": attore.account_id,
                        "t": attore.tenant_id,
                        "id": b.id,
                    },
                )
            ).scalar_one()
            sedi_finali = b.site_ids
            revocate: list[audit.EventoAudit] = []
            if nuove is not None:
                sedi_finali = nuove
                if b.site_ids - nuove:
                    await conn.execute(
                        text(
                            "UPDATE account_site_scope SET revoked_at = :now, revoked_by = :actor "
                            "WHERE tenant_id = :t AND account_id = :id AND revoked_at IS NULL "
                            "AND site_id = ANY(:rimosse)"
                        ),
                        {
                            "now": adesso,
                            "actor": attore.account_id,
                            "t": attore.tenant_id,
                            "id": b.id,
                            "rimosse": sorted(b.site_ids - nuove),
                        },
                    )
                if b.site_ids - nuove:
                    revocate = await self._revoca_per_sede(conn, attore, b.id, sorted(b.site_ids - nuove))
                for sede in sorted(nuove - b.site_ids):
                    await conn.execute(
                        text(
                            "INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_at, "
                            "granted_by) VALUES (:t, :id, :s, :now, :actor)"
                        ),
                        {
                            "t": attore.tenant_id,
                            "id": b.id,
                            "s": sede,
                            "now": adesso,
                            "actor": attore.account_id,
                        },
                    )
            await self._audit(conn, attore, "update", "consentito", b.id, sedi_finali & attore.site_ids)
            for evento in revocate:  # permessi legati alla sede tolta, revocati nella stessa transazione
                await self.registro.registra(evento, conn)
        aggiornato = Bersaglio(
            b.id, b.username, nome, b.ruolo, b.stato, int(nuova_versione), b.creato, adesso, sedi_finali
        )
        return aggiornato.pubblico(attore.site_ids)

    # -- stati -----------------------------------------------------------------------------------

    async def cambia_stato(
        self,
        sessione: Sessione,
        account_id: uuid.UUID,
        azione: Azione,
        versione: int,
        motivo: MotivoStato | None,
    ) -> EsitoStato:
        """Sospende, riattiva o disattiva in una sola transazione: stato, auth_revision, versione e storico.

        Per sospendere o disattivare si bloccano prima le righe dei D attivi (ordinate: niente deadlock) e
        solo dopo si rilegge l'attore: due richieste concorrenti non possono lasciare zero D attivi, e un
        attore appena sospeso da un'altra richiesta e respinto (401).
        """
        if azione not in (Azione.SOSPENDI, Azione.RIATTIVA, Azione.DISATTIVA):
            raise ValueError("azione di stato non valida")
        riduce = azione is not Azione.RIATTIVA
        adesso = self.orologio()
        async with (
            self._negazioni(sessione, azione.value),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            # Prima si legge l'attore senza lock e si respinge chi non e D o A: un O non prende alcun lock.
            attore = await self._attore(conn, sessione)
            if attore.ruolo not in (DIREZIONE, AMMINISTRATIVO):
                raise self._nega(None, set(), "ruolo_non_consentito")
            direzioni: list[uuid.UUID] = []
            if riduce:
                direzioni = [r[0] for r in await conn.execute(_BLOCCA_DIREZIONI, {"t": sessione.tenant_id})]
                attore = await self._attore(conn, sessione)  # rilettura dopo il lock: stato aggiornato
                if attore.ruolo not in (DIREZIONE, AMMINISTRATIVO):
                    raise self._nega(None, set(), "ruolo_non_consentito")
            b = await self._bersaglio(conn, attore, account_id, blocca=True)
            consentito = autorizza(
                attore.ruolo,
                azione,
                b.ruolo,
                scope_attore=attore.site_ids,
                scope_bersaglio=b.site_ids,
                stesso_account=b.id == attore.account_id,
            )
            if not consentito:
                motivo_neg = motivo_negazione(
                    attore.ruolo, b.ruolo, attore.site_ids, b.site_ids, b.id == attore.account_id
                )
                raise self._nega(b.id, b.site_ids & attore.site_ids, motivo_neg)
            if not self._chiave_consentita(attore, b.ruolo, b.site_ids):
                raise self._nega(b.id, b.site_ids & attore.site_ids, "permesso_negato")
            if b.versione != versione:
                raise VersioneDiversa("versione_diversa", b.id, b.site_ids & attore.site_ids)
            da_cambiare = True
            if azione is Azione.RIATTIVA:
                riga = (await conn.execute(_CREDENZIALE, {"id": b.id})).one_or_none()
                da_cambiare = True if riga is None else bool(riga[0])  # senza credenziale: fail closed
            nuovo = prossimo_stato(azione, b.stato, da_cambiare)
            sedi_audit = b.site_ids & attore.site_ids
            if riduce and b.id == attore.account_id:
                raise TransizioneNonValida("auto_riduzione", b.id, sedi_audit)
            if nuovo is None:
                raise TransizioneNonValida("transizione_non_valida", b.id, sedi_audit)
            if azione is Azione.RIATTIVA and b.privacy != "normale":
                # trattamento limitato (W-HIS-002): il database lo rifiuterebbe (CHECK); qui un 409 chiaro
                raise TransizioneNonValida("trattamento_limitato", b.id, sedi_audit)
            if (
                riduce
                and b.ruolo == DIREZIONE
                and b.stato == "attivo"
                and not [d for d in direzioni if d != b.id]
            ):
                raise TransizioneNonValida("ultimo_direzione", b.id, sedi_audit)
            nuova_versione = (
                await conn.execute(
                    text(
                        "UPDATE account SET status = :s, version = version + 1, "
                        "auth_revision = auth_revision + 1, updated_at = :now, updated_by = :actor "
                        "WHERE tenant_id = :t AND id = :id "
                        "RETURNING version"
                    ),
                    {
                        "s": nuovo,
                        "now": adesso,
                        "actor": attore.account_id,
                        "t": attore.tenant_id,
                        "id": b.id,
                    },
                )
            ).scalar_one()
            codice = motivo.reason_code if motivo else "riattivazione"
            nota = motivo.reason_note if motivo else None
            await self._evento(conn, attore, b.id, b.stato, nuovo, codice, nota, adesso)
            impatti: list[Impatto] = []
            if riduce or azione is Azione.RIATTIVA:  # riattivare puo rendere di nuovo fattibili le visite
                try:
                    impatti = list(await self.impatti.analizza(conn, attore.tenant_id, b.id))
                except Exception as exc:  # annulla tutta la transazione: nulla cambia, nulla si cancella
                    osservabilita.log().warning("account.impatti_falliti", errore=exc.__class__.__name__)
                    raise AnalisiImpattiFallita from None
            await self._audit(conn, attore, azione.value, "consentito", b.id, b.site_ids & attore.site_ids)
        aggiornato = Bersaglio(
            b.id,
            b.username,
            b.display_name,
            b.ruolo,
            nuovo,
            int(nuova_versione),
            b.creato,
            adesso,
            b.site_ids,
        )
        return EsitoStato(account=aggiornato.pubblico(attore.site_ids), impatti=impatti)

    # -- reset della password --------------------------------------------------------------------

    async def reset_password(
        self, sessione: Sessione, account_id: uuid.UUID, versione: int
    ) -> ReimpostazionePassword:
        """Reset manuale (HCM-04 §5.3, PER-008/009): nuova password temporanea, cambio obbligatorio, revoca
        di tutte le sessioni (`auth_revision` + 1, stessa transazione). Non riattiva un account sospeso e non
        tocca TOTP, ruolo, ambiti o deleghe; la password precedente non e mai esposta. Stesse regole di
        autorita degli altri comandi (D su tutti, A solo account ordinari interamente gestibili, nessun
        reset di se stessi: per quello c'e il cambio password) piu la chiave PER-008 o PER-009 su ogni
        sede."""
        in_chiaro = genera_password_temporanea()
        adesso = self.orologio()
        scade = adesso + VALIDITA_PASSWORD_TEMPORANEA
        # fuori dalla transazione
        hash_password = await asyncio.to_thread(password.calcola_hash_temporanea, in_chiaro)
        async with (
            self._negazioni(sessione, "reset_password"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if attore.ruolo not in (DIREZIONE, AMMINISTRATIVO):
                raise self._nega(None, set(), "ruolo_non_consentito")
            b = await self._bersaglio(conn, attore, account_id, blocca=True)
            sedi_audit = b.site_ids & attore.site_ids
            if not autorizza(
                attore.ruolo,
                Azione.RESET_PASSWORD,
                b.ruolo,
                scope_attore=attore.site_ids,
                scope_bersaglio=b.site_ids,
                stesso_account=b.id == attore.account_id,
            ):
                motivo = motivo_negazione(
                    attore.ruolo, b.ruolo, attore.site_ids, b.site_ids, b.id == attore.account_id
                )
                raise self._nega(b.id, sedi_audit, motivo)
            chiave_reset = permessi.CH_RESET_DIREZIONE if b.ruolo == DIREZIONE else permessi.CH_RESET_ORDINARI
            if not (
                self._chiave_consentita(attore, b.ruolo, b.site_ids)
                and all(permessi.consentito(attore, chiave_reset, s) for s in b.site_ids)
            ):
                raise self._nega(b.id, sedi_audit, "permesso_negato")
            if b.versione != versione:
                raise VersioneDiversa("versione_diversa", b.id, sedi_audit)
            if b.stato == "disattivato":
                raise TransizioneNonValida("transizione_non_valida", b.id, sedi_audit)
            await esegui_protetto(
                conn,
                _CRED_IMPOSTA,
                {
                    "id": b.id,
                    "h": hash_password,
                    "alg": parametri_algoritmo(hash_password),
                    "scade": scade,
                    "now": adesso,
                },
                b.id,
            )
            nuova_versione = (
                await conn.execute(
                    text(
                        "UPDATE account SET version = version + 1, auth_revision = auth_revision + 1, "
                        "updated_at = :now, updated_by = :actor WHERE tenant_id = :t AND id = :id "
                        "RETURNING version"
                    ),
                    {"now": adesso, "actor": attore.account_id, "t": attore.tenant_id, "id": b.id},
                )
            ).scalar_one()
            await self._audit(conn, attore, "reset_password", "consentito", b.id, sedi_audit)
        aggiornato = Bersaglio(
            b.id,
            b.username,
            b.display_name,
            b.ruolo,
            b.stato,
            int(nuova_versione),
            b.creato,
            adesso,
            b.site_ids,
        )
        return ReimpostazionePassword(
            account=aggiornato.pubblico(attore.site_ids), password_temporanea=in_chiaro, temp_expires_at=scade
        )

    # -- reset del TOTP --------------------------------------------------------------------------

    async def reset_totp(
        self, sessione: Sessione, account_id: uuid.UUID, versione: int, dati: RichiestaResetTotp
    ) -> EsitoResetTotp:
        """Reset del secondo fattore perso (HCM-04 §5.3, PER-014): elimina il TOTP dell'account, aumenta
        `auth_revision` (tutte le sessioni decadono) e `version`, in una sola transazione con l'audit
        `account.reset_totp` (motivo e dichiarazione d'identita del responsabile). Non tocca password, stato,
        ruolo, ambiti o deleghe: un account sospeso resta sospeso. Stesse regole di autorita del reset della
        password (D su tutti, A solo account ordinari interamente gestibili, nessun reset di se stessi) piu
        la chiave `secondo_fattore.reset` su OGNI sede del bersaglio. L'avviso email e gli alert (D9) stanno
        a valle, dopo il commit o nella stessa transazione dell'audit."""
        adesso = self.orologio()
        async with (
            self._negazioni(sessione, "reset_totp"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if attore.ruolo not in (DIREZIONE, AMMINISTRATIVO):
                raise self._nega(None, set(), "ruolo_non_consentito")
            b = await self._bersaglio(conn, attore, account_id, blocca=True)
            sedi_audit = b.site_ids & attore.site_ids
            if not autorizza(
                attore.ruolo,
                Azione.RESET_TOTP,
                b.ruolo,
                scope_attore=attore.site_ids,
                scope_bersaglio=b.site_ids,
                stesso_account=b.id == attore.account_id,
            ):
                motivo = motivo_negazione(
                    attore.ruolo, b.ruolo, attore.site_ids, b.site_ids, b.id == attore.account_id
                )
                raise self._nega(b.id, sedi_audit, motivo)
            if not (
                self._chiave_consentita(attore, b.ruolo, b.site_ids)
                and all(permessi.consentito(attore, permessi.CH_RESET_TOTP, s) for s in b.site_ids)
            ):  # come il reset della password: chiave di gestione del ruolo del bersaglio + chiave propria
                raise self._nega(b.id, sedi_audit, "permesso_negato")
            if b.versione != versione:
                raise VersioneDiversa("versione_diversa", b.id, sedi_audit)
            if b.stato == "disattivato":
                raise TransizioneNonValida("transizione_non_valida", b.id, sedi_audit)
            stato_totp = (await conn.execute(_TOTP_ATTIVAZIONE, {"id": b.id})).one_or_none()
            if stato_totp is None or stato_totp[0] is None:  # assente o solo preparato, mai attivato
                raise ConflittoRisorsa("totp_non_attivo", b.id, sedi_audit)
            email = (await conn.execute(_EMAIL_VERIFICATA, {"t": attore.tenant_id, "id": b.id})).scalar_one()
            await esegui_protetto(conn, _TOTP_ELIMINA, {"id": b.id}, b.id)
            nuova_versione = (
                await esegui_protetto(
                    conn,
                    text(
                        "UPDATE account SET version = version + 1, auth_revision = auth_revision + 1, "
                        "updated_at = :now, updated_by = :actor WHERE tenant_id = :t AND id = :id "
                        "RETURNING version"
                    ),
                    {"now": adesso, "actor": attore.account_id, "t": attore.tenant_id, "id": b.id},
                    b.id,
                )
            ).scalar_one()
            evento = evento_audit(
                attore, "account.reset_totp", "consentito", b.id, sedi_audit, dati.reason_code, soggetto=b.id
            )  # `identity_verified` e obbligatorio e letterale (True): l'evento stesso ne e la registrazione
            if evento is not None:
                await self.registro.registra(evento, conn)
        aggiornato = Bersaglio(
            b.id,
            b.username,
            b.display_name,
            b.ruolo,
            b.stato,
            int(nuova_versione),
            b.creato,
            adesso,
            b.site_ids,
        )
        return EsitoResetTotp(
            aggiornato.pubblico(attore.site_ids), None if email is None else str(email), b.username
        )
