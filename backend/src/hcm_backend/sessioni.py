"""Sessioni persistenti: emissione, rinnovo del refresh con rotazione, revoca e elenco (W-SEC-004).

REQ-SEC-004, CA-SEC-004-01; HCM-04 SEC-POL-010 (nessun timeout di inattivita) e SEC-POL-011; HCM-07 `session`;
HCM-08 API-006.

- Una sessione nasce solo a un accesso COMPLETATO (password, ed eventualmente cambio e TOTP), nella stessa
  transazione dell'esito. Il ticket (15 minuti) e il titolo breve della sessione; il refresh token e il titolo
  lungo e non e mai nel database: solo il digest SHA-256 corrente e il precedente.
- Scadenza assoluta di 30 giorni dall'emissione, mai estesa dal rinnovo. Nessuna scadenza per inattivita.
- Refresh token: `azienda(16) || sessione(16) || generazione(4) || casuale(32) || MAC(16)`, base64url. Il MAC
  (HMAC-SHA256 con una chiave derivata dal segreto d'ambiente, chiavi precedenti accettate in verifica) si
  controlla a tempo costante PRIMA di leggere l'azienda e di impostare qualunque contesto: un prefisso
  alterato non arriva al database.
- Rotazione sotto `FOR UPDATE`: il token della generazione corrente ruota (generazione + 1). Il token della
  generazione precedente e accettato una volta entro 60 s (risposta persa, richieste concorrenti dello
  stesso client) e ruota senza revoca; oltre i 60 s, o un token piu vecchio, e RIUSO: la sessione si revoca
  (`refresh_reuse`), si registra l'audit e la risposta e il 401 uniforme. La revoca si committa prima di
  rispondere (la transazione non si annulla con l'errore).
- Ogni esito negativo del rinnovo e lo stesso 401 (nessun indizio su sessione, account o motivo).
- Audit con soli codici fissi e UUID: mai token, digest, username o origine.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import hashlib
import hmac
import random
import secrets
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import audit, contesto, identita, osservabilita, sedi
from hcm_backend.account import NonAutenticato, NonTrovato, Orologio, adesso_utc
from hcm_backend.realtime import Sessione
from hcm_backend.ticket import TicketEmesso, TicketHMAC, derivata

VALIDITA_ASSOLUTA = timedelta(days=30)
GRAZIA = timedelta(seconds=60)
# Un token di una generazione appena superata (al massimo 3 rotazioni fa) presentato entro la grazia
# dall'ultima rotazione e un rinnovo concorrente in ritardo (piu schede): 401 senza revoca. Oltre, e riuso.
TOLLERANZA_GENERAZIONI = 3
LUNGHEZZA_REFRESH = 112  # 84 byte (azienda 16 + sessione 16 + generazione 4 + casuale 32 + MAC 16)
LUNGHEZZA_MAC = 16
_ALFABETO = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
Client = Literal["web", "android"]
CLIENT_AMMESSI: tuple[Client, ...] = ("web", "android")

COOKIE_ACCESSO = "__Host-hcm_at"
COOKIE_REFRESH = "__Host-hcm_rt"
COOKIE_CSRF = "__Host-hcm_csrf"
INTESTAZIONE_CSRF = "X-CSRF-Token"
INTESTAZIONE_CLIENT = "X-HCM-Client"

# Etichetta del dispositivo (W-SEC-006): solo la famiglia del sistema operativo, da un vocabolario fisso. Lo
# User-Agent grezzo non si salva ne si espone (impronta e dato personale). L'ordine conta: "iPad" dichiara
# anche "Mac OS X" e Android dichiara anche "Linux".
ETICHETTE_DISPOSITIVO = ("Android", "Windows", "macOS", "iOS", "Linux", "altro")
_FAMIGLIE_OS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Android", ("android",)),
    ("iOS", ("iphone", "ipad", "ipod")),
    ("Windows", ("windows",)),
    ("macOS", ("macintosh", "mac os x")),
    ("Linux", ("linux", "x11")),
)
_LUNGHEZZA_UA_ESAMINATA = 512


def etichetta_dispositivo(user_agent: str | None) -> str:
    """Famiglia di sistema dichiarata dallo User-Agent: sempre un valore di ETICHETTE_DISPOSITIVO."""
    if not user_agent:
        return "altro"
    ua = user_agent[:_LUNGHEZZA_UA_ESAMINATA].lower()
    for etichetta, indizi in _FAMIGLIE_OS:
        if any(i in ua for i in indizi):
            return etichetta
    return "altro"


A_RINNOVO = "auth.refresh"
A_RIUSO = "auth.refresh_reuse"
A_LOGOUT = "auth.logout"
A_REVOCA = "auth.session_revoke"
A_REVOCA_ALTRE = "auth.session_revoke_others"


STALLO = "40P01"
TENTATIVI_STALLO = 5  # come integrity.TENTATIVI_STALLO


async def ripeti_su_stallo[T](operazione: Callable[[], Awaitable[T]]) -> T:
    """Ripete da capo l'operazione (transazione compresa) se PostgreSQL ne annulla una per stallo (40P01).

    Le revoche scrivono su molte righe di `session`, anche su quella dell'attore, che `carica_attore` tocca
    per l'ultima attivita: due revoche incrociate, o una revoca amministrativa contro `revoke-others` dello
    stesso account, possono incrociare i lock. L'esito e quello di una esecuzione in fila, mai un 500.

    `operazione` contiene SOLO la transazione, con l'INSERT dell'audit di successo DENTRO (W-SEC-009: o il
    fatto e la sua prova, o nessuno dei due): un tentativo annullato per stallo annulla anche la riga,
    quindi la ripetizione non la duplica. La notifica (WebSocket e broker) sta FUORI, una sola volta dopo il
    ritorno: dentro la funzione ripetuta si duplicherebbe a ogni ripetizione. Dopo 5 stalli l'errore sale
    (500) senza alcun audit di successo ne di negazione (non c'e un fatto negato: c'e un guasto)."""
    for tentativo in range(1, TENTATIVI_STALLO + 1):
        try:
            return await operazione()
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) != STALLO or tentativo == TENTATIVI_STALLO:
                raise
            await asyncio.sleep(random.uniform(0.005, 0.03) * tentativo)  # noqa: S311 (attesa casuale)
    raise AssertionError("non raggiungibile")


class SessioneNonValida(NonAutenticato):
    """401 uniforme del rinnovo: il motivo vero va solo nell'audit."""


class RichiestaRefresh(BaseModel):
    """Corpo di `/auth/refresh` e `/auth/logout` per il client Android; il client web usa il cookie."""

    model_config = ConfigDict(extra="forbid")

    refresh_token: str | None = Field(default=None, max_length=256)


class SessionePubblica(BaseModel):
    """Una sessione dell'account, senza segreti (HCM-08: `/me/sessions`)."""

    id: uuid.UUID
    client_kind: str
    device_label: str | None
    issued_at: datetime
    last_activity_at: datetime
    expires_at: datetime
    current: bool


class ElencoSessioni(BaseModel):
    items: list[SessionePubblica]


class Revocate(BaseModel):
    revoked: int


class ProfiloPubblico(BaseModel):
    """`GET /me`: chi e l'utente autenticato, dal database (mai dal ticket)."""

    account_id: uuid.UUID
    role: str
    display_name: str
    site_ids: list[uuid.UUID]
    session_id: uuid.UUID | None
    # Hub (W-HUB-016): la sola azienda dell'attore, le sue sedi nell'ambito e la sede attiva della sessione
    # (None se non scelta o non piu nell'ambito). Mai dati di altre aziende.
    tenant_id: uuid.UUID  # DEC-40: eccezione nominata (solo uscita, la propria azienda)
    tenant_name: str
    sites: list[sedi.SedePubblica]
    context_site_id: uuid.UUID | None
    # Hub (W-CFG-003): sola lettura, per mostrare le azioni giuste in «Il mio account». Solo due booleani:
    # mai l'indirizzo email ne alcun dato del segreto TOTP.
    totp_active: bool
    recovery_email_verified: bool


@dataclass(frozen=True)
class RefreshLetto:
    tenant_id: uuid.UUID
    sessione_id: uuid.UUID
    generazione: int
    digest: bytes


def _mac(chiave: bytes, corpo: bytes) -> bytes:
    return hmac.new(chiave, b"refresh:" + corpo, hashlib.sha256).digest()[:LUNGHEZZA_MAC]


_SESSIONE_CORRENTE = text(
    "SELECT s.id, s.account_id, s.client_kind, s.auth_revision, s.refresh_digest, s.refresh_generation, "
    "s.previous_refresh_digest, s.rotated_at, s.absolute_expires_at, s.revoked_at, "
    "a.status, a.auth_revision, t.status, s.tenant_access_revision, t.access_revision FROM session s "
    "JOIN account a ON a.tenant_id = s.tenant_id AND a.id = s.account_id "
    "JOIN tenant t ON t.id = s.tenant_id "
    "WHERE s.tenant_id = :t AND s.id = :s FOR UPDATE OF s"
)
_PROFILO = text(
    "SELECT display_name, email_verified_at IS NOT NULL FROM account WHERE tenant_id = :t AND id = :a"
)
# Il segreto TOTP non si legge con SQL diretto (0009): dalla funzione minima si prende solo `enabled_at`.
_TOTP_ATTIVO = text("SELECT enabled_at IS NOT NULL FROM auth_totp_leggi(:a)")
_RUOTA = text(
    "UPDATE session SET refresh_digest = :nuovo, refresh_generation = refresh_generation + 1, "
    "previous_refresh_digest = :vecchio, rotated_at = :now, last_activity_at = :now "
    "WHERE tenant_id = :t AND id = :s"
)
_REVOCA = text(
    "UPDATE session SET revoked_at = :now, revoked_reason = :motivo, revoked_by = :by "
    "WHERE tenant_id = :t AND id = :s AND revoked_at IS NULL RETURNING account_id"
)
# La sessione porta la revisione di accesso dell'azienda al momento dell'emissione (W-CFG-009, DEC-62): una
# disattivazione la fa avanzare e le sessioni emesse prima non tornano valide alla riattivazione. Con
# l'azienda non attiva non si inserisce nulla (0 righe: la sessione non nasce). Finestra TOCTOU dichiarata
# come in `sedi.py`: una disattivazione confermata fra il login e questo INSERT lascia comunque una sessione
# con la revisione vecchia, quindi invalida alla prima richiesta.
_INSERISCI = text(
    "INSERT INTO session (id, tenant_id, account_id, client_kind, device_label, auth_revision, "
    "refresh_digest, issued_at, absolute_expires_at, last_activity_at, tenant_access_revision) "
    "SELECT :s, :t, :a, :k, :l, :r, :d, :now, :scade, :now, t.access_revision FROM tenant t "
    "WHERE t.id = :t AND t.status = 'attivo'"
)
_REVOCA_CON_DIGEST = text(
    "UPDATE session SET revoked_at = :now, revoked_reason = :motivo, revoked_by = :by "
    "WHERE tenant_id = :t AND id = :s AND revoked_at IS NULL "
    "AND (refresh_digest = :d OR previous_refresh_digest = :d) RETURNING account_id"
)
_ELENCO = text(
    "SELECT s.id, s.client_kind, s.device_label, s.issued_at, s.last_activity_at, s.absolute_expires_at "
    "FROM session s JOIN account a ON a.tenant_id = s.tenant_id AND a.id = s.account_id "
    "WHERE s.tenant_id = :t AND s.account_id = :a AND s.revoked_at IS NULL AND s.absolute_expires_at > :now "
    "AND s.auth_revision = a.auth_revision ORDER BY s.issued_at DESC, s.id LIMIT 100"
)
_REVOCA_PROPRIA = text(
    "UPDATE session SET revoked_at = :now, revoked_reason = :motivo, revoked_by = :a "
    "WHERE tenant_id = :t AND id = :s AND account_id = :a AND revoked_at IS NULL "
    "AND absolute_expires_at > :now"
)
_REVOCA_ALTRE = text(
    "UPDATE session s SET revoked_at = :now, revoked_reason = 'revoke_others', revoked_by = :a "
    "FROM account a WHERE s.tenant_id = :t AND s.account_id = :a AND s.id <> :s AND s.revoked_at IS NULL "
    "AND a.tenant_id = s.tenant_id AND a.id = s.account_id AND s.auth_revision = a.auth_revision"
)
_REVISIONE_SESSIONE = text(
    "UPDATE session SET auth_revision = :r WHERE tenant_id = :t AND id = :s AND revoked_at IS NULL "
    "AND auth_revision <= :r"
)


class ServizioSessioni:
    """Ciclo di vita delle sessioni; usa il motore e il registro di audit del servizio di accesso."""

    def __init__(
        self,
        engine: AsyncEngine,
        registro: audit.RegistroAudit,
        emettitore: TicketHMAC,
        segreto: str,
        precedenti: Sequence[str] = (),
        orologio: Orologio = adesso_utc,
    ) -> None:
        self.engine = engine
        self.registro = registro
        self.emettitore = emettitore
        self._chiave = derivata(segreto, "refresh")
        self._verifica = [self._chiave, *(derivata(v, "refresh") for v in precedenti)]
        self._csrf = [derivata(v, "csrf") for v in (segreto, *precedenti)]
        self.orologio = orologio
        # Dopo il commit di una revoca: `(azienda, sessione | None, account | None, tranne | None)`. Chiude i
        # WebSocket (replica locale e, col broker, le altre repliche). Mai un errore verso il chiamante.
        self.notifica: (
            Callable[[uuid.UUID, str | None, uuid.UUID | None, str | None], Awaitable[None]] | None
        ) = None

    async def _notifica(
        self,
        tenant_id: uuid.UUID,
        sessione_id: uuid.UUID | None = None,
        account_id: uuid.UUID | None = None,
        tranne: uuid.UUID | None = None,
    ) -> None:
        if self.notifica is None:
            return
        try:
            await self.notifica(
                tenant_id,
                None if sessione_id is None else f"p{sessione_id.hex}",
                account_id,
                None if tranne is None else f"p{tranne.hex}",
            )
        except Exception as exc:
            osservabilita.log().warning("sessione.notifica_fallita", errore=exc.__class__.__name__)

    # -- refresh token -----------------------------------------------------------------------------

    def _nuovo_refresh(
        self, tenant_id: uuid.UUID, sessione_id: uuid.UUID, generazione: int
    ) -> tuple[str, bytes]:
        corpo = tenant_id.bytes + sessione_id.bytes + generazione.to_bytes(4, "big") + secrets.token_bytes(32)
        token = base64.urlsafe_b64encode(corpo + _mac(self._chiave, corpo)).rstrip(b"=").decode()
        return token, hashlib.sha256(corpo).digest()

    def leggi_refresh(self, token: str) -> RefreshLetto | None:
        """Il contenuto di un refresh token autentico, altrimenti None. Il MAC si verifica prima di usare
        qualunque campo (azienda, sessione, generazione); chiavi precedenti accettate."""
        if len(token) != LUNGHEZZA_REFRESH or not _ALFABETO.issuperset(token):
            return None
        try:
            grezzo = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        except (binascii.Error, ValueError):
            return None
        if base64.urlsafe_b64encode(grezzo).rstrip(b"=").decode() != token:
            return None  # una sola forma per ogni token
        corpo, mac = grezzo[:-LUNGHEZZA_MAC], grezzo[-LUNGHEZZA_MAC:]
        if len(corpo) != 68 or not any(hmac.compare_digest(mac, _mac(k, corpo)) for k in self._verifica):
            return None
        try:
            tenant = uuid.UUID(bytes=corpo[:16])
            contesto.tenant_di(tenant)
            sessione = uuid.UUID(bytes=corpo[16:32])
        except (ValueError, contesto.ErroreContestoTenant):
            return None
        generazione = int.from_bytes(corpo[32:36], "big")
        if generazione < 1:
            return None
        return RefreshLetto(tenant, sessione, generazione, hashlib.sha256(corpo).digest())

    # -- CSRF (cookie web) ---------------------------------------------------------------------------

    @staticmethod
    def _valore_csrf(chiave: bytes, sid: uuid.UUID) -> str:
        mac = hmac.new(chiave, b"csrf:" + sid.bytes, hashlib.sha256).digest()
        return base64.urlsafe_b64encode(mac).rstrip(b"=").decode()

    def csrf(self, sid: uuid.UUID) -> str:
        """Token CSRF legato alla sessione (HMAC): lo legge il JavaScript del sito e lo rimanda
        nell'intestazione `X-CSRF-Token`; un sito terzo non lo conosce."""
        return self._valore_csrf(self._csrf[0], sid)

    def csrf_valido(self, sid: uuid.UUID, valore: str | None) -> bool:
        if not valore or len(valore) > 64:
            return False
        return any(hmac.compare_digest(valore, self._valore_csrf(k, sid)) for k in self._csrf)

    # -- audit -------------------------------------------------------------------------------------

    async def _audit(
        self,
        azione: str,
        esito: audit.Esito,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID | None,
        motivo: str = "",
        oggetto: str = "",
        *,
        verificato: bool = True,
        conn: AsyncConnection | None = None,
        sessione_id: uuid.UUID | None = None,
        client: Client | None = None,
    ) -> None:
        """Evento di sessione. Con `conn` (esito consentito) l'INSERT sta nella transazione del fatto; senza
        (negazione) si scrive in una transazione breve nuova. Con `sessione_id` il bersaglio e la SESSIONE
        (`target_type = session`) e l'account e il soggetto; altrimenti il bersaglio e l'account."""
        await self.registro.registra(
            audit.EventoAudit(
                action_code=azione,
                actor_ref=account_id,
                tenant_ref=tenant_id,
                target_ref=account_id if sessione_id is None else sessione_id,
                scope_site_id=None,
                outcome=esito,
                correlation_id=osservabilita.correlazione_corrente() or "",
                reason_code=motivo,
                attore_verificato=verificato,
                object_code=oggetto,
                target_type="account" if sessione_id is None else "session",
                subject_account_ref=account_id,
                client_kind=client,
            ),
            conn,
        )

    # -- emissione ---------------------------------------------------------------------------------

    async def emetti(
        self,
        conn: AsyncConnection,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        revisione: int,
        client: Client,
        adesso: datetime,
        etichetta: str | None = None,
    ) -> TicketEmesso:
        """Crea la sessione nella transazione dell'esito dell'accesso e restituisce ticket e refresh."""
        if client not in CLIENT_AMMESSI:
            raise ValueError("client non ammesso")
        sid = uuid.uuid4()
        refresh, digest = self._nuovo_refresh(tenant_id, sid, 1)
        scade = adesso + VALIDITA_ASSOLUTA
        creata = await conn.execute(
            _INSERISCI,
            {"s": sid, "t": tenant_id, "a": account_id, "k": client, "l": etichetta, "r": revisione,
             "d": digest, "now": adesso, "scade": scade},
        )  # fmt: skip
        if creata.rowcount != 1:  # azienda disattivata nel frattempo: nessuna sessione
            raise SessioneNonValida("azienda_non_attiva")
        return self._ticket(tenant_id, account_id, revisione, sid, refresh, scade)

    def _ticket(
        self,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        revisione: int,
        sid: uuid.UUID,
        refresh: str | None,
        scade: datetime,
    ) -> TicketEmesso:
        t = self.emettitore.emetti(tenant_id, account_id, revisione, sid)
        return TicketEmesso(t.valore, t.scade_il, refresh, sid, scade)

    async def avanza_revisione(
        self, conn: AsyncConnection, sessione: Sessione, revisione: int
    ) -> uuid.UUID | None:
        """Dopo un'operazione che aumenta `auth_revision` (cambio password, TOTP): la sessione corrente
        segue la nuova revisione, tutte le altre sessioni dell'account decadono (revisione diversa)."""
        sid = identita.id_sessione(sessione)
        if sid is None:
            return None
        await conn.execute(_REVISIONE_SESSIONE, {"r": revisione, "t": sessione.tenant_id, "s": sid})
        return sid

    def riemetti_ticket(self, sessione: Sessione, sid: uuid.UUID | None, revisione: int) -> TicketEmesso:
        """Ticket nuovo per la stessa sessione (nessun refresh nuovo: quello in uso resta valido)."""
        if sessione.account_id is None or sid is None:  # senza sessione persistente non si emette nulla
            raise SessioneNonValida("sessione_non_valida")
        t = self.emettitore.emetti(sessione.tenant_id, sessione.account_id, revisione, sid)
        return TicketEmesso(t.valore, t.scade_il, None, sid)

    # -- rinnovo -----------------------------------------------------------------------------------

    async def rinnova(self, token: str, client: Client) -> TicketEmesso:
        """`POST /auth/refresh`. Ogni rifiuto e `SessioneNonValida` (401 uniforme)."""
        letto = self.leggi_refresh(token)
        if letto is None:
            raise SessioneNonValida("refresh_non_valido")
        adesso = self.orologio()
        esito: TicketEmesso | None = None
        motivo = "refresh_non_valido"
        account_id: uuid.UUID | None = None
        riuso = False
        tenant_id = letto.tenant_id  # gia autenticato dal MAC del refresh
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            riga = (
                await conn.execute(_SESSIONE_CORRENTE, {"t": letto.tenant_id, "s": letto.sessione_id})
            ).one_or_none()
            if riga is not None:
                account_id = riga[1]
                if riga[9] is not None:
                    motivo = "sessione_revocata"
                elif riga[8] <= adesso:
                    motivo = "sessione_scaduta"
                elif str(riga[2]) != client:
                    motivo = "client_diverso"
                elif riga[12] != "attivo" or int(riga[13]) != int(riga[14]):
                    motivo = "azienda_non_attiva"  # anche dopo la riattivazione: nuova revisione di accesso
                elif riga[10] != identita.ATTIVO or int(riga[3]) != int(riga[11]):
                    motivo = "account_o_revisione"
                else:
                    corrente, precedente = bytes(riga[4]), (None if riga[6] is None else bytes(riga[6]))
                    generazione = int(riga[5])
                    uguale = hmac.compare_digest
                    if letto.generazione == generazione and uguale(letto.digest, corrente):
                        ammesso = True
                    elif (
                        precedente is not None
                        and letto.generazione == generazione - 1
                        and uguale(letto.digest, precedente)
                        and riga[7] is not None
                        and adesso - riga[7] <= GRAZIA
                    ):
                        ammesso = True  # ripetizione entro la grazia: ruota senza revoca
                    else:
                        ammesso = False
                        superata = letto.generazione < generazione
                        recente = riga[7] is not None and adesso - riga[7] <= GRAZIA
                        if superata and recente and generazione - letto.generazione <= TOLLERANZA_GENERAZIONI:
                            # Rinnovo concorrente in ritardo (piu schede): non si ruota ancora e NON si
                            # revoca. Il client ha gia il refresh nuovo dal rinnovo che ha vinto.
                            motivo = "refresh_tardivo"
                        else:
                            # Generazione superata oltre la grazia, o molto piu vecchia: RIUSO.
                            riuso = superata
                            motivo = "refresh_riutilizzato" if riuso else "refresh_non_valido"
                    if ammesso:
                        nuovo, digest = self._nuovo_refresh(
                            letto.tenant_id, letto.sessione_id, generazione + 1
                        )
                        await conn.execute(
                            _RUOTA,
                            {"nuovo": digest, "vecchio": corrente, "now": adesso, "t": letto.tenant_id,
                             "s": letto.sessione_id},
                        )  # fmt: skip
                        esito = self._ticket(
                            letto.tenant_id, riga[1], int(riga[3]), letto.sessione_id, nuovo, riga[8]
                        )
                    elif riuso:
                        await conn.execute(
                            _REVOCA,
                            {"t": letto.tenant_id, "s": letto.sessione_id, "now": adesso,
                             "motivo": "refresh_reuse", "by": None},
                        )  # fmt: skip
            if esito is not None:  # la rotazione e la sua prova sono una cosa sola (W-SEC-009)
                await self._audit(
                    A_RINNOVO, "consentito", letto.tenant_id, account_id, oggetto="ticket", conn=conn,
                    sessione_id=letto.sessione_id, client=client,
                )  # fmt: skip
        # La transazione e committata (anche la revoca per riuso) prima di rispondere.
        if esito is None:
            if riuso:
                await self._audit(
                    A_RIUSO, "negato", letto.tenant_id, account_id, "refresh_riutilizzato", verificato=False,
                    sessione_id=letto.sessione_id, client=client,
                )  # fmt: skip
            await self._audit(
                A_RINNOVO, "negato", letto.tenant_id, account_id, motivo, verificato=False,
                sessione_id=letto.sessione_id if account_id is not None else None, client=client,
            )  # fmt: skip
            if riuso:
                await self._notifica(tenant_id, letto.sessione_id)
            raise SessioneNonValida(motivo)
        return esito

    # -- revoca ed elenco --------------------------------------------------------------------------

    async def logout(self, sessione: Sessione) -> None:
        """Revoca la sessione del ticket (idempotente)."""
        sid = identita.id_sessione(sessione)
        if sid is None:
            return
        await self._revoca_sid(sessione.tenant_id, sid, sessione.account_id, "logout")

    async def logout_da_refresh(self, token: str) -> None:
        """Logout con il solo refresh token (il ticket puo essere scaduto). Token non valido: nulla."""
        letto = self.leggi_refresh(token)
        if letto is not None:
            await self._revoca_sid(letto.tenant_id, letto.sessione_id, None, "logout", letto.digest)

    async def _revoca_sid(
        self,
        tenant_id: uuid.UUID,
        sid: uuid.UUID,
        account_id: uuid.UUID | None,
        motivo: str,
        digest: bytes | None = None,
    ) -> None:
        """Revoca idempotente. Con `digest` (logout col solo refresh) si revoca solo se coincide con il digest
        corrente o precedente: un token di una generazione vecchia o altrui non chiude la sessione."""
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            r = await conn.execute(
                _REVOCA if digest is None else _REVOCA_CON_DIGEST,
                {"t": tenant_id, "s": sid, "now": self.orologio(), "motivo": motivo, "by": account_id}
                | ({} if digest is None else {"d": digest}),
            )
            chiusa = r.first()
            if chiusa is not None:
                # l'account si ricava dalla riga della sessione, nella stessa transazione: anche il logout col
                # solo refresh ha attore e soggetto (il possessore del refresh e l'account della sessione)
                await self._audit(
                    A_LOGOUT,
                    "consentito",
                    tenant_id,
                    account_id or chiusa[0],
                    oggetto="session",
                    conn=conn,
                    sessione_id=sid,
                )
        if chiusa is not None:
            await self._notifica(tenant_id, sid)

    async def _valida(self, conn: AsyncConnection, sessione: Sessione) -> identita.Attore:
        """Sessione, account e revisione verificati nella transazione della richiesta (come ogni rotta)."""
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise SessioneNonValida("sessione_non_valida")
        return attore

    async def profilo(self, sessione: Sessione) -> ProfiloPubblico:
        async with contesto.transazione_async(self.engine, sessione) as conn:
            attore = await self._valida(conn, sessione)
            riga = (await conn.execute(_PROFILO, {"t": sessione.tenant_id, "a": attore.account_id})).one()
            totp_attivo = (await conn.execute(_TOTP_ATTIVO, {"a": attore.account_id})).scalar() is True
            nome_org = await sedi.nome_azienda(conn, attore)
            # U7 (provvisoria): fuori dall'hub D/A niente sedi ne contesto, come `GET T/sites` (403)
            nell_hub = attore.ruolo in sedi.RUOLI_HUB
            elenco_sedi = await sedi.sedi_attore(conn, attore) if nell_hub else []
            sede_attiva = await sedi.contesto_attivo(conn, sessione, attore) if nell_hub else None
        return ProfiloPubblico(
            account_id=attore.account_id,
            role=attore.ruolo,
            display_name=str(riga[0]),
            site_ids=sorted(attore.site_ids, key=str),
            session_id=identita.id_sessione(sessione),
            tenant_id=attore.tenant_id,
            tenant_name=nome_org,
            sites=elenco_sedi,
            context_site_id=sede_attiva,
            totp_active=totp_attivo,
            recovery_email_verified=bool(riga[1]),
        )

    async def elenco(self, sessione: Sessione) -> ElencoSessioni:
        if sessione.account_id is None:
            raise SessioneNonValida("sessione_non_valida")
        corrente = identita.id_sessione(sessione)
        async with contesto.transazione_async(self.engine, sessione) as conn:
            await self._valida(conn, sessione)
            righe = (
                await conn.execute(
                    _ELENCO, {"t": sessione.tenant_id, "a": sessione.account_id, "now": self.orologio()}
                )
            ).all()
        return ElencoSessioni(
            items=[
                SessionePubblica(
                    id=r[0],
                    client_kind=str(r[1]),
                    device_label=r[2],
                    issued_at=r[3],
                    last_activity_at=r[4],
                    expires_at=r[5],
                    current=r[0] == corrente,
                )
                for r in righe
            ]
        )

    async def revoca_una(self, sessione: Sessione, sid: uuid.UUID) -> None:
        """Revoca una sessione PROPRIA. Sessione altrui, inesistente o gia chiusa: stesso 404."""
        await ripeti_su_stallo(lambda: self._revoca_una(sessione, sid))  # solo la transazione
        await self._notifica(sessione.tenant_id, sid)  # fuori dalla ripetizione: una sola volta

    async def _revoca_una(self, sessione: Sessione, sid: uuid.UUID) -> None:
        if sessione.account_id is None:
            raise SessioneNonValida("sessione_non_valida")
        async with contesto.transazione_async(self.engine, sessione) as conn:
            await self._valida(conn, sessione)
            r = await conn.execute(
                _REVOCA_PROPRIA,
                {"t": sessione.tenant_id, "s": sid, "a": sessione.account_id, "now": self.orologio(),
                 "motivo": "user_revoke"},
            )  # fmt: skip
            if r.rowcount:
                await self._audit(
                    A_REVOCA, "consentito", sessione.tenant_id, sessione.account_id, oggetto="session",
                    conn=conn, sessione_id=sid,
                )  # fmt: skip
        if not r.rowcount:
            raise NonTrovato("sessione_non_disponibile", sessione.account_id)

    async def revoca_altre(self, sessione: Sessione) -> Revocate:
        """Revoca tutte le sessioni dell'account tranne quella corrente."""
        esito = await ripeti_su_stallo(lambda: self._revoca_altre(sessione))  # solo la transazione
        corrente = identita.id_sessione(sessione)
        await self._notifica(sessione.tenant_id, None, sessione.account_id, corrente)  # una sola volta
        return esito

    async def _revoca_altre(self, sessione: Sessione) -> Revocate:
        corrente = identita.id_sessione(sessione)
        if sessione.account_id is None or corrente is None:
            raise SessioneNonValida("sessione_non_valida")
        async with contesto.transazione_async(self.engine, sessione) as conn:
            await self._valida(conn, sessione)
            r = await conn.execute(
                _REVOCA_ALTRE,
                {"t": sessione.tenant_id, "a": sessione.account_id, "s": corrente, "now": self.orologio()},
            )
            await self._audit(
                A_REVOCA_ALTRE, "consentito", sessione.tenant_id, sessione.account_id, oggetto="session",
                conn=conn,
            )  # fmt: skip
        return Revocate(revoked=r.rowcount)
