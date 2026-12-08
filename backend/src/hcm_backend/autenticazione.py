"""Accesso con password, primo cambio password, TOTP e limitazione dei tentativi (W-SEC-003).

REQ-SEC-003, CA-SEC-003-01; HCM-04 SEC-POL-008 e §5.3; HCM-08 API-006 (rotte `/auth/*` e `/me/*`).

Funzione di dominio, non una rotta: `ServizioAutenticazione.autentica(tenant_id, username, password, origine)`
riceve l'azienda GIA RISOLTA. Come il login identifichi l'azienda (HCM-07:93 contro HCM-08:50) e una decisione
aperta del titolare: finche non c'e, non esiste alcuna rotta di login. Le rotte che completano un accesso
(`totp/verify`, `password/initial-change`) ricavano l'azienda dalla sfida, che e un titolo opaco emesso dal
server (mai un campo scelto dal client); le rotte `/me/*` la ricavano dal ticket.

Regole (prove in `test_autenticazione_*`):
- Limitazione PRIMA di Argon2, con prenotazione: ogni tentativo si conta prima di verificare (transazione
  propria, gia committata), quindi le richieste parallele non superano il limite. 5 tentativi liberi per
  username, poi attesa che raddoppia da 1 s a 15 min (mai un blocco permanente; il contatore decade dopo 1 ora
  di quiete); per origine 20 tentativi falliti ogni 10 minuti. Le chiavi sono HMAC (nessuno username o IP in
  chiaro nel database) e valgono anche per username inesistenti. Il contatore dello username si azzera solo
  al completamento dell'accesso (anche dopo il TOTP), cosi password nota e codici provati a raffica non
  riarmano il limite. Bloccato = 429 uniforme con `Retry-After`, anche con password giusta.
- Un solo calcolo Argon2 per ramo: con username ignoto o credenziale assente si verifica contro un hash
  fittizio con gli stessi parametri. Utente ignoto, password errata, account sospeso o disattivato, password
  temporanea scaduta, credenziale assente o stato incoerente: tutti lo stesso 401 `credenziali_non_valide`
  (il motivo vero va solo nell'audit, mai nella risposta).
- Sfida monouso (`totp` o `password_change`): 10 minuti, 5 tentativi, solo il digest SHA-256 nel database,
  legata alla `auth_revision` dell'account (un reset, una sospensione o un cambio la invalidano), una nuova
  sfida annulla le precedenti dello stesso tipo. Il token porta l'azienda in chiaro nei primi 16 byte: serve
  solo a scegliere il contesto, e il digest si cerca sotto RLS di quell'azienda.
- Primo accesso e reset: cambio obbligatorio; `in_attesa` -> `attivo` con evento di stato al primo cambio;
  la password temporanea scaduta non entra (stesso 401); la nuova password deve passare la politica
  (`password.valida_nuova`) ed essere diversa dalla precedente o temporanea; nessuna scadenza periodica.
- TOTP facoltativo: se attivo, dopo la password serve il codice (RFC 6238, finestra +-1, anti-replay atomico
  nel database). Segreto cifrato AES-GCM a riposo, mai nei log. Cambio password, reset, attivazione e
  disattivazione del TOTP aumentano `auth_revision`: i ticket precedenti non valgono piu.
- Audit su ogni esito (`auth.*`), senza password, codici, token, username o origine: solo codici fissi e UUID.
- Le credenziali si leggono e scrivono solo con le funzioni `auth_*` di 0009 (il runtime non ha privilegi
  sulle tabelle `credential` e `totp_credential`).
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import functools
import hashlib
import hmac
import math
import re
import secrets
import unicodedata
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import audit, contesto, errori, identita, osservabilita, password, totp
from hcm_backend.account import (
    ConflittoRisorsa,
    ErroreAccount,
    NonAutenticato,
    NonConsentito,
    Orologio,
    RichiestaNonValida,
    adesso_utc,
    normalizza_username,
    parametri_algoritmo,
    registra_negazioni,
)
from hcm_backend.realtime import Sessione
from hcm_backend.sessioni import Client, ServizioSessioni
from hcm_backend.ticket import TicketEmesso, TicketHMAC, derivata

VALIDITA_SFIDA = timedelta(minutes=10)
TENTATIVI_SFIDA = 5
TENTATIVI_LIBERI = 5  # prima di ogni attesa
ATTESA_MASSIMA = 15 * 60  # secondi
DECADIMENTO = timedelta(hours=1)  # quiete dopo la quale il contatore dello username riparte
ORIGINE_MASSIMO = 20  # tentativi falliti per finestra
ORIGINE_FINESTRA = timedelta(minutes=10)
AGGREGAZIONE_LIMITATI = timedelta(minutes=10)  # un solo evento `troppi_tentativi` per azienda/azione/soggetto
_LIMITATO_GIA_REGISTRATO = text(
    "SELECT 1 FROM security_audit_event WHERE tenant_id = :t AND action_code = :a "
    "AND reason_code = 'troppi_tentativi' AND subject_account_ref IS NOT DISTINCT FROM :s "
    "AND occurred_at > clock_timestamp() - :w LIMIT 1"
)
_ALFABETO_TOKEN = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_")
LUNGHEZZA_TOKEN = 86  # 64 byte (azienda 16 + casuali 32 + MAC 16) in base64url senza padding
LUNGHEZZA_MAC = 16

GENERI_ACCESSO = ("account", "origin")
GENERI_RECUPERO = ("recovery_key", "recovery_origin")  # avvio del recupero (DEC-38)

Stato = Literal["authenticated", "totp_required", "password_change_required"]

# Codici fissi delle azioni di audit (mai input).
A_LOGIN = "auth.login"
A_TOTP_VERIFICA = "auth.totp_verify"
A_CAMBIO_INIZIALE = "auth.password_initial_change"
A_CAMBIO = "auth.password_change"
A_TOTP_SETUP = "auth.totp_setup"
A_TOTP_ATTIVA = "auth.totp_activate"
A_TOTP_DISATTIVA = "auth.totp_disable"


# --- Errori --------------------------------------------------------------------------------------


class CredenzialiNonValide(NonAutenticato):
    """401 uniforme: il `motivo` (codice fisso) serve solo all'audit, mai alla risposta."""

    voce = errori.CREDENZIALI_NON_VALIDE


class TroppiTentativi(ErroreAccount):
    """429 uniforme con `Retry-After` (secondi, arrotondati per eccesso)."""

    status = 429

    def __init__(self, attesa: int) -> None:
        super().__init__("troppi_tentativi")
        self.attesa = max(1, attesa)


class PasswordCorrenteErrata(NonConsentito):
    voce = errori.PASSWORD_CORRENTE_NON_VALIDA


class ConfigurazioneAutenticazione(RuntimeError):
    """Chiave non disponibile per decifrare un segreto TOTP: errore di configurazione, mai di input."""


# --- Modelli -------------------------------------------------------------------------------------


class _Richiesta(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RichiestaLogin(_Richiesta):
    """Corpo di `POST /auth/login` (DEC-35). `company_code` e l'UNICO campo d'azienda ammesso in tutta l'API
    (eccezione nominata nel test di guardia): il server lo risolve, non lo si usa come identita."""

    company_code: str = Field(max_length=128)
    username: str = Field(max_length=128)
    password: str = Field(max_length=password.LUNGHEZZA_MASSIMA)


class RichiestaTotp(_Richiesta):
    challenge: str = Field(max_length=128)
    code: str = Field(max_length=16)


class RichiestaCambioIniziale(_Richiesta):
    challenge: str = Field(max_length=128)
    new_password: str = Field(max_length=password.LUNGHEZZA_MASSIMA)


class RichiestaCambioPassword(_Richiesta):
    current_password: str = Field(min_length=1, max_length=password.LUNGHEZZA_MASSIMA)
    new_password: str = Field(max_length=password.LUNGHEZZA_MASSIMA)


class RichiestaTotpAttiva(_Richiesta):
    current_password: str = Field(min_length=1, max_length=password.LUNGHEZZA_MASSIMA)
    code: str = Field(max_length=16)


class RichiestaTotpDisattiva(_Richiesta):
    current_password: str = Field(min_length=1, max_length=password.LUNGHEZZA_MASSIMA)
    code: str = Field(max_length=16)


class EsitoAccessoPubblico(BaseModel):
    """Esito di un passo di accesso: un ticket (accesso completo) o una sfida da completare. Mai segreti."""

    status: Stato
    ticket: str | None = None
    ticket_expires_at: datetime | None = None
    # Sessione persistente (W-SEC-004). Client Android: refresh token nel corpo (mostrato una volta).
    # Client web: ticket e refresh viaggiano SOLO nei cookie HttpOnly e qui sono assenti.
    refresh_token: str | None = None
    session_id: uuid.UUID | None = None
    session_expires_at: datetime | None = None
    challenge: str | None = None
    challenge_expires_at: datetime | None = None


class TicketPubblico(BaseModel):
    """Nuovo ticket dopo un'operazione che avanza `auth_revision` (quelli precedenti non valgono piu)."""

    ticket: str | None = None  # assente per il client web (cookie)
    ticket_expires_at: datetime


class ConfigurazioneTotp(BaseModel):
    """Mostrata una sola volta: il segreto non si puo rileggere."""

    secret: str
    otpauth_uri: str


@dataclass(frozen=True)
class Sfida:
    tipo: Literal["totp", "password_change"]
    token: str
    scade_il: datetime


@dataclass(frozen=True)
class EsitoAccesso:
    ticket: TicketEmesso | None = None
    sfida: Sfida | None = None

    def pubblico(self, web: bool = False) -> EsitoAccessoPubblico:
        if self.ticket is not None:
            return EsitoAccessoPubblico(
                status="authenticated",
                ticket=None if web else self.ticket.valore,
                ticket_expires_at=self.ticket.scade_il,
                refresh_token=None if web else self.ticket.refresh,
                session_id=self.ticket.sessione_id,
                session_expires_at=self.ticket.sessione_scade_il,
            )
        if self.sfida is None:
            raise ValueError("esito senza ticket ne sfida")
        stato: Stato = "totp_required" if self.sfida.tipo == "totp" else "password_change_required"
        return EsitoAccessoPubblico(
            status=stato, challenge=self.sfida.token, challenge_expires_at=self.sfida.scade_il
        )


# --- Utilita pure --------------------------------------------------------------------------------


@functools.cache
def hash_fittizio() -> str:
    """Hash con gli stessi parametri dei veri: rende uguale il costo dei rami senza credenziale."""
    return password.calcola_hash(secrets.token_urlsafe(24))


_CODICE_AZIENDA = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")


def normalizza_codice(codice: str) -> str | None:
    """Forma di confronto del codice azienda (NFKC, minuscolo, senza spazi ai bordi) o None se impossibile.
    Un codice impossibile e trattato come un codice ignoto."""
    normale = unicodedata.normalize("NFKC", codice).casefold().strip()
    return normale if _CODICE_AZIENDA.fullmatch(normale) else None


def chiave_username(username: str) -> str:
    """Forma di confronto dello username per la limitazione: uguale a `username_normalized` se valido."""
    try:
        return normalizza_username(username)
    except ValueError:
        return unicodedata.normalize("NFKC", username).casefold().strip()[:128]


def _mac_token(chiave: bytes, corpo: bytes) -> bytes:
    return hmac.new(chiave, corpo, hashlib.sha256).digest()[:LUNGHEZZA_MAC]


def nuovo_token(tenant_id: uuid.UUID, chiave: bytes) -> tuple[str, bytes]:
    """(token da consegnare, digest da salvare). Il token e il segreto: il database vede solo il digest.
    Formato: azienda || casuale || MAC (chiave derivata dal segreto d'ambiente): l'azienda non si usa
    prima di aver verificato il MAC."""
    corpo = tenant_id.bytes + secrets.token_bytes(32)
    token = base64.urlsafe_b64encode(corpo + _mac_token(chiave, corpo)).rstrip(b"=").decode()
    return token, hashlib.sha256(corpo).digest()


def leggi_token(token: str, chiave: bytes) -> tuple[uuid.UUID, bytes] | None:
    """(azienda, digest) di un token autentico, altrimenti None. Il MAC si verifica a tempo costante PRIMA di
    leggere l'azienda e prima di impostare qualunque contesto: un prefisso alterato non arriva al database."""
    if len(token) != LUNGHEZZA_TOKEN or not _ALFABETO_TOKEN.issuperset(token):
        return None
    try:
        grezzo = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
    except (binascii.Error, ValueError):
        return None
    if base64.urlsafe_b64encode(grezzo).rstrip(b"=").decode() != token:
        return None  # forma non canonica (bit di riempimento diversi): una sola forma per ogni token
    corpo, mac = grezzo[:-LUNGHEZZA_MAC], grezzo[-LUNGHEZZA_MAC:]
    if len(corpo) != 48 or not hmac.compare_digest(mac, _mac_token(chiave, corpo)):
        return None
    try:
        tenant = uuid.UUID(bytes=corpo[:16])
        contesto.tenant_di(tenant)
    except (ValueError, contesto.ErroreContestoTenant):
        return None
    return tenant, hashlib.sha256(corpo).digest()


def _secondi(durata: timedelta) -> int:
    return math.ceil(durata.total_seconds())


def ritardo(fallimenti: int) -> int:
    """Attesa (secondi) dopo `fallimenti` tentativi: nessuna fino a 4, poi 1, 2, 4, ... fino a 15 minuti."""
    if fallimenti < TENTATIVI_LIBERI:
        return 0
    return int(min(ATTESA_MASSIMA, 2 ** (fallimenti - TENTATIVI_LIBERI)))


# --- SQL -----------------------------------------------------------------------------------------

_THR_ASSICURA = text(
    "INSERT INTO auth_throttle (tenant_id, kind, key_digest, failures, window_start, updated_at) "
    "VALUES (:t, :k, :d, 0, :now, :now) ON CONFLICT DO NOTHING"
)
_THR_BLOCCA = text(
    "SELECT failures, window_start, blocked_until, updated_at FROM auth_throttle "
    "WHERE tenant_id = :t AND kind = :k AND key_digest = :d FOR UPDATE"
)
_THR_SCRIVI = text(
    "UPDATE auth_throttle SET failures = :f, window_start = :w, blocked_until = :b, updated_at = :now "
    "WHERE tenant_id = :t AND kind = :k AND key_digest = :d"
)
_THR_AZZERA = text(
    "UPDATE auth_throttle SET failures = 0, blocked_until = NULL, updated_at = :now "
    "WHERE tenant_id = :t AND kind = 'account' AND key_digest = :d"
)
_THR_RIMBORSA = text(
    "UPDATE auth_throttle SET failures = GREATEST(failures - 1, 0), updated_at = :now "
    "WHERE tenant_id = :t AND kind = 'origin' AND key_digest = :d"
)
_PER_USERNAME = text(
    "SELECT id, status, auth_revision FROM account WHERE tenant_id = :t AND username_normalized = :u"
)
_PER_ID = text(
    "SELECT username_normalized, status, auth_revision, role_code FROM account "
    "WHERE tenant_id = :t AND id = :a"
)
_PER_ID_BLOCCA = text(
    "SELECT username_normalized, status, auth_revision, role_code FROM account "
    "WHERE tenant_id = :t AND id = :a FOR NO KEY UPDATE"
)
AZIENDA_PER_CODICE = text("SELECT azienda_id, attiva FROM login_azienda_per_codice(:c)")
_CRED_LEGGI = text("SELECT password_hash, must_change, temp_expires_at FROM auth_cred_leggi(:a)")
CRED_IMPOSTA = text("SELECT auth_cred_imposta(:a, :h, :alg, :mc, :scade, :now)")
_TOTP_LEGGI = text(
    "SELECT encrypted_secret, key_version, enabled_at, last_accepted_counter FROM auth_totp_leggi(:a)"
)
_TOTP_PREPARA = text("SELECT auth_totp_prepara(:a, :s, :v, :now)")
_TOTP_ATTIVA = text("SELECT auth_totp_attiva(:a, :c, :now)")
_TOTP_CONSUMA = text("SELECT auth_totp_consuma(:a, :c)")
_TOTP_RICIFRA = text("SELECT auth_totp_ricifra(:a, :s, :v)")
_TOTP_ELIMINA = text("SELECT auth_totp_elimina(:a)")
_SFIDA_LEGGI = text(
    "SELECT c.id, c.account_id, c.kind, c.auth_revision, c.expires_at, c.consumed_at, c.attempts, "
    "a.status, a.auth_revision, a.username_normalized, t.status FROM auth_challenge c "
    "JOIN account a ON a.tenant_id = c.tenant_id AND a.id = c.account_id "
    "JOIN tenant t ON t.id = c.tenant_id "  # azienda disattivata dopo l'apertura della sfida (W-CFG-009)
    "WHERE c.tenant_id = :t AND c.token_digest = :d FOR NO KEY UPDATE OF c, a"
)
SFIDA_TENTATIVO = text("UPDATE auth_challenge SET attempts = attempts + 1 WHERE tenant_id = :t AND id = :id")
SFIDA_CONSUMA = text(
    "UPDATE auth_challenge SET consumed_at = :now WHERE tenant_id = :t AND id = :id AND consumed_at IS NULL"
)
SFIDE_ANNULLA = text(
    "UPDATE auth_challenge SET consumed_at = :now WHERE tenant_id = :t AND account_id = :a AND kind = :k "
    "AND consumed_at IS NULL"
)
_SFIDA_NUOVA = text(
    "INSERT INTO auth_challenge (tenant_id, account_id, kind, token_digest, auth_revision, created_at, "
    "expires_at) VALUES (:t, :a, :k, :d, :r, :now, :scade)"
)
_BLOCCA_ACCOUNT = text("SELECT 1 FROM account WHERE tenant_id = :t AND id = :a FOR NO KEY UPDATE")
REVISIONE = text(  # condizionata a stato e revisione attesi: mai sovrascrive un cambio concorrente
    "UPDATE account SET auth_revision = auth_revision + 1 WHERE tenant_id = :t AND id = :a "
    "AND status = 'attivo' AND auth_revision = :rev RETURNING auth_revision"
)
_PRIMO_ACCESSO = text(
    "UPDATE account SET status = 'attivo', version = version + 1, auth_revision = auth_revision + 1, "
    "updated_at = :now, updated_by = :a WHERE tenant_id = :t AND id = :a "
    "AND status = 'in_attesa' AND auth_revision = :rev RETURNING auth_revision"
)
_EVENTO_STATO = text(
    "INSERT INTO account_status_event (tenant_id, account_id, from_status, to_status, reason_code, "
    "actor_account_id, recorded_at, correlation_id) "
    "VALUES (:t, :a, 'in_attesa', 'attivo', 'primo_accesso', :a, :now, :cid)"
)


class StatoCambiato(Exception):
    """Stato o revisione dell'account diversi da quelli letti sotto blocco: la transazione si annulla."""


@dataclass(frozen=True)
class _Riga:
    """Sfida letta e verificata (tutte le condizioni di validita rispettate)."""

    id: uuid.UUID
    account_id: uuid.UUID
    revisione: int
    username: str
    stato: str


class ServizioAutenticazione:
    def __init__(
        self,
        engine: AsyncEngine,
        registro: audit.RegistroAudit,
        emettitore: TicketHMAC,
        cifratore: totp.Cifratore,
        segreto_limiti: str,
        orologio: Orologio = adesso_utc,
        precedenti: Sequence[str] = (),
    ) -> None:
        self.engine = engine
        self.registro = registro
        self.emettitore = emettitore
        # Sessioni persistenti (W-SEC-004): ogni accesso completato ne crea una nella stessa transazione.
        self.sessioni = ServizioSessioni(engine, registro, emettitore, segreto_limiti, precedenti, orologio)
        self.cifratore = cifratore
        self._chiave_limiti = derivata(segreto_limiti, "limitazione")
        self.chiave_sfide = derivata(segreto_limiti, "sfida")
        hash_fittizio()  # precalcolato all'avvio: il primo accesso non paga il costo di un hash in piu
        self.orologio = orologio

    # -- audit e limitazione ----------------------------------------------------------------------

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
        client: Client | None = None,
    ) -> None:
        """Evento di accesso (W-SEC-009). Un esito consentito passa la connessione della transazione del fatto
        (stessa transazione: o l'accesso e la sua prova, o nessuno dei due); una negazione no, e si scrive in
        una transazione breve nuova: se fallisce la risposta resta quella (401, 429), mai un 500. Niente
        username, IP o User-Agent: solo codici, UUID e la famiglia del client."""
        await self.registro.registra(
            audit.EventoAudit(
                action_code=azione,
                actor_ref=account_id,
                tenant_ref=tenant_id,
                target_ref=account_id,
                scope_site_id=None,
                outcome=esito,
                correlation_id=osservabilita.correlazione_corrente() or "",
                reason_code=motivo,
                attore_verificato=verificato,
                object_code=oggetto,
                client_kind=client,
            ),
            conn,
        )

    async def audit_limitato(
        self, azione: str, tenant_id: uuid.UUID, account_id: uuid.UUID | None, client: Client | None
    ) -> None:
        """Rifiuto per limitazione dei tentativi (`troppi_tentativi`): al massimo UN evento per
        azienda, azione e soggetto in ogni finestra di `AGGREGAZIONE_LIMITATI`.
        Il registro e immutabile: senza questo ogni richiesta respinta di un attaccante non autenticato
        aggiungerebbe una riga per sempre (anche sul segnaposto). Le credenziali errate prima della soglia
        restano eventi singoli (al massimo la soglia per
        finestra). Il legame con la conservazione e residuo di W-SEC-008 (TBD-13). Due richieste concorrenti
        possono scrivere due righe: il limite e per finestra, non esatto."""
        try:
            async with contesto.transazione_async(self.engine, tenant_id) as conn:
                gia = (
                    await conn.execute(
                        _LIMITATO_GIA_REGISTRATO,
                        {"t": tenant_id, "a": azione, "s": account_id, "w": AGGREGAZIONE_LIMITATI},
                    )
                ).first()
        except Exception as exc:  # il controllo non deve mai cambiare la risposta (429)
            audit.segnala_scrittura_fallita(exc)
            gia = None  # nel dubbio l'evento si scrive comunque (meglio un duplicato di una prova mancante)
        if gia is None:
            await self._audit(azione, "negato", tenant_id, account_id, "troppi_tentativi", verificato=False,
                              client=client)  # fmt: skip

    def chiave(self, genere: str, valore: str) -> bytes:
        return hmac.new(self._chiave_limiti, f"{genere}:{valore}".encode(), hashlib.sha256).digest()

    def chiavi(self, username: str, origine: str) -> tuple[bytes, bytes]:
        return self.chiave("account", chiave_username(username)), self.chiave("origin", origine[:64] or "-")

    async def prenota(
        self,
        conn: AsyncConnection,
        tenant_id: uuid.UUID,
        ka: bytes,
        ko: bytes,
        adesso: datetime,
        generi: tuple[str, str] = GENERI_ACCESSO,
    ) -> int | None:
        """Prenota un tentativo per username e per origine. None = via libera (contatori aumentati);
        altrimenti i secondi di attesa (nessun contatore cambia: una richiesta bloccata non rinnova
        il blocco). `generi` sceglie la coppia di contatori: accesso, oppure avvio del recupero (DEC-38:
        stessi limiti del login, contatori distinti).
        Righe bloccate sempre nello stesso ordine (chiave, origine): niente deadlock."""
        base = {"t": tenant_id, "now": adesso}
        g_a, g_o = generi
        stato: dict[str, tuple[int, datetime, datetime | None, datetime]] = {}
        for genere, chiave in ((g_a, ka), (g_o, ko)):
            p = {**base, "k": genere, "d": chiave}
            await conn.execute(_THR_ASSICURA, p)
            r = (await conn.execute(_THR_BLOCCA, p)).one()
            stato[genere] = (int(r[0]), r[1], r[2], r[3])
        f_a, w_a, blocco_a, agg_a = stato[g_a]
        f_o, w_o, _, _ = stato[g_o]
        if adesso - agg_a > DECADIMENTO and (blocco_a is None or blocco_a <= adesso):
            f_a, blocco_a = 0, None
        if adesso >= w_o + ORIGINE_FINESTRA:
            f_o, w_o = 0, adesso
        attese: list[int] = []
        if blocco_a is not None and blocco_a > adesso:
            attese.append(_secondi(blocco_a - adesso))
        if f_o >= ORIGINE_MASSIMO:
            attese.append(_secondi(w_o + ORIGINE_FINESTRA - adesso))
        if attese:
            return max(attese)
        f_a += 1
        attesa = ritardo(f_a)
        nuovo_blocco = adesso + timedelta(seconds=attesa) if attesa else None
        await conn.execute(_THR_SCRIVI, {**base, "k": g_a, "d": ka, "f": f_a, "w": w_a, "b": nuovo_blocco})
        await conn.execute(_THR_SCRIVI, {**base, "k": g_o, "d": ko, "f": f_o + 1, "w": w_o, "b": None})
        return None

    async def rimborsa_origine(
        self, conn: AsyncConnection, tenant_id: uuid.UUID, ko: bytes, adesso: datetime
    ) -> None:
        """L'origine conta i tentativi FALLITI: un passo superato restituisce il tentativo prenotato."""
        await conn.execute(_THR_RIMBORSA, {"t": tenant_id, "d": ko, "now": adesso})

    async def completa_limiti(
        self, conn: AsyncConnection, tenant_id: uuid.UUID, ka: bytes, ko: bytes, adesso: datetime
    ) -> None:
        """Accesso completato: si azzera il contatore dello username e si rimborsa l'origine."""
        await conn.execute(_THR_AZZERA, {"t": tenant_id, "d": ka, "now": adesso})
        await self.rimborsa_origine(conn, tenant_id, ko, adesso)

    # -- letture ---------------------------------------------------------------------------------

    @staticmethod
    async def avanza(conn: AsyncConnection, query: Any, parametri: dict[str, Any]) -> int:
        """Avanza `auth_revision` solo se stato e revisione sono ancora quelli attesi (UPDATE condizionato),
        altrimenti `StatoCambiato`: un cambio concorrente non si sovrascrive mai."""
        r = (await conn.execute(query, parametri)).scalar_one_or_none()
        if r is None:
            raise StatoCambiato
        return int(r)

    @staticmethod
    async def blocca_attore(conn: AsyncConnection, sessione: Sessione) -> identita.Attore | None:
        """Blocca la riga dell'account PRIMA di rileggere l'attore: stato e revisione letti dopo il blocco
        non cambiano fino al commit (disattivazioni e reset concorrenti attendono)."""
        await conn.execute(_BLOCCA_ACCOUNT, {"t": sessione.tenant_id, "a": sessione.account_id})
        return await identita.carica_attore(conn, sessione)

    @staticmethod
    async def credenziale(
        conn: AsyncConnection, account_id: uuid.UUID
    ) -> tuple[str, bool, datetime | None] | None:
        r = (await conn.execute(_CRED_LEGGI, {"a": account_id})).one_or_none()
        return None if r is None else (str(r[0]), bool(r[1]), r[2])

    @staticmethod
    async def totp_attivo(conn: AsyncConnection, account_id: uuid.UUID) -> bool:
        r = (await conn.execute(_TOTP_LEGGI, {"a": account_id})).one_or_none()
        return r is not None and r[2] is not None

    async def _emetti_sfida(
        self,
        conn: AsyncConnection,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        revisione: int,
        tipo: Literal["totp", "password_change"],
        adesso: datetime,
    ) -> Sfida:
        await conn.execute(SFIDE_ANNULLA, {"t": tenant_id, "a": account_id, "k": tipo, "now": adesso})
        token, digest = nuovo_token(tenant_id, self.chiave_sfide)
        scade = adesso + VALIDITA_SFIDA
        await conn.execute(
            _SFIDA_NUOVA,
            {
                "t": tenant_id,
                "a": account_id,
                "k": tipo,
                "d": digest,
                "r": revisione,
                "now": adesso,
                "scade": scade,
            },
        )
        return Sfida(tipo, token, scade)

    async def _ticket(
        self,
        conn: AsyncConnection,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        revisione: int,
        client: Client,
        adesso: datetime,
        dispositivo: str | None = None,
    ) -> TicketEmesso:
        """Accesso completato: crea la sessione persistente nella transazione dell'esito (W-SEC-004)."""
        return await self.sessioni.emetti(conn, tenant_id, account_id, revisione, client, adesso, dispositivo)

    # -- login con codice azienda (DEC-35) ---------------------------------------------------------

    async def accedi(
        self,
        codice_azienda: str,
        username: str,
        password_in: str,
        origine: str,
        client: Client = "android",
        dispositivo: str | None = None,
    ) -> EsitoAccesso:
        """`POST /auth/login`: codice azienda + username + password. Il codice si risolve lato server con la
        funzione minima `login_azienda_per_codice` (solo se l'azienda e attiva); il contesto della transazione
        di login viene dall'id risolto, mai dal client (unica eccezione a "contesto solo dall'identita").
        Azienda ignota o disattivata: stessa limitazione (chiave con il codice normalizzato, partizione
        dell'azienda segnaposto), stesso Argon2 fittizio e stesso 401 di una password errata."""
        codice = normalizza_codice(codice_azienda)
        async with self.engine.connect() as conn:  # nessun contesto: la funzione restituisce solo l'id
            r = (await conn.execute(AZIENDA_PER_CODICE, {"c": codice or ""})).one()
        tenant_id, attiva = r[0], bool(r[1])
        if codice is not None and attiva:
            return await self.autentica(tenant_id, username, password_in, origine, client, dispositivo)
        await self._rifiuta_azienda(tenant_id, codice or "-", username, password_in, origine, client)
        raise AssertionError("irraggiungibile")  # pragma: no cover

    async def _rifiuta_azienda(
        self,
        tenant_id: uuid.UUID,
        codice: str,
        username: str,
        password_in: str,
        origine: str,
        client: Client | None = None,
    ) -> None:
        """Ramo dei codici ignoti o disattivati: costo e limitazione come per un utente ignoto.

        La partizione e quella dell'azienda segnaposto, condivisa da tutti i codici ignoti: per comportarsi
        come la partizione di un'azienda vera, sia la chiave dello username sia quella dell'ORIGINE includono
        il codice normalizzato. Altrimenti 20 tentativi con codici inventati esaurirebbero un contatore
        d'origine unico e da quel momento gli ignoti darebbero 429 mentre gli attivi 401 (enumerazione)."""
        adesso = self.orologio()
        ka = self.chiave("account", f"{codice}/{chiave_username(username)}")
        ko = self.chiave("origin", f"{codice}/{origine[:64] or '-'}")
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            attesa = await self.prenota(conn, tenant_id, ka, ko, adesso)
        if attesa is not None:
            await self.audit_limitato(A_LOGIN, tenant_id, None, client)
            raise TroppiTentativi(attesa)
        await asyncio.to_thread(password.verifica, hash_fittizio(), password_in)
        # Azienda segnaposto: l'evento sta sotto il suo tenant, che nessuna Direzione puo leggere.
        await self._audit(
            A_LOGIN, "negato", tenant_id, None, "azienda_non_disponibile", verificato=False, client=client
        )
        raise CredenzialiNonValide("azienda_non_disponibile")

    # -- login (azienda gia risolta) -------------------------------------------------------------

    async def autentica(
        self,
        tenant_id: uuid.UUID,
        username: str,
        password_in: str,
        origine: str,
        client: Client = "android",
        dispositivo: str | None = None,
    ) -> EsitoAccesso:
        """Primo passo dell'accesso. Restituisce un ticket, oppure la sfida da completare (cambio password
        obbligatorio, poi TOTP se attivo). Ogni rifiuto e `CredenzialiNonValide` (401) o
        `TroppiTentativi` (429)."""
        adesso = self.orologio()
        ka, ko = self.chiavi(username, origine)
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            attesa = await self.prenota(conn, tenant_id, ka, ko, adesso)
        if attesa is not None:
            await self.audit_limitato(A_LOGIN, tenant_id, None, client)
            raise TroppiTentativi(attesa)

        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            account_id, stato, revisione = None, "", 0
            try:
                normale: str | None = normalizza_username(username)
            except ValueError:
                normale = None  # formato impossibile: stesso percorso di uno username ignoto
            riga = (
                None
                if normale is None
                else (await conn.execute(_PER_USERNAME, {"t": tenant_id, "u": normale})).one_or_none()
            )
            if riga is not None:
                account_id, stato, revisione = riga[0], str(riga[1]), int(riga[2])
            cred = await self.credenziale(conn, account_id) if account_id is not None else None

        # Un solo Argon2 per ramo: contro l'hash vero o, se manca, contro quello fittizio.
        corretta = await asyncio.to_thread(
            password.verifica, cred[0] if cred is not None else hash_fittizio(), password_in
        )
        motivo = ""
        if account_id is None:
            motivo = "utente_sconosciuto"
        elif cred is None:
            motivo = "credenziale_assente"
        elif not corretta:
            motivo = "password_errata"
        elif stato not in ("in_attesa", "attivo"):
            motivo = "account_sospeso" if stato == "sospeso" else "account_disattivato"
        elif cred[1] and cred[2] is not None and adesso > cred[2]:
            motivo = "password_temporanea_scaduta"
        elif (cred[1] and cred[2] is None) or (stato == "in_attesa" and not cred[1]):
            motivo = "stato_incoerente"  # temporanea senza scadenza, o in attesa senza cambio da fare
        if motivo or account_id is None or cred is None:
            await self._audit(
                A_LOGIN, "negato", tenant_id, account_id, motivo, verificato=False, client=client
            )
            raise CredenzialiNonValide(motivo)

        aggiornato = None
        if not cred[1] and password.da_aggiornare(cred[0]):
            aggiornato = await asyncio.to_thread(password.calcola_hash, password_in)
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            ora = (await conn.execute(_PER_ID_BLOCCA, {"t": tenant_id, "a": account_id})).one_or_none()
            if ora is None or str(ora[1]) != stato or int(ora[2]) != revisione:
                esito = None  # cambiato nel frattempo (sospensione, reset, cambio): non si concede
            else:
                await self.rimborsa_origine(conn, tenant_id, ko, adesso)
                if aggiornato is not None:
                    await conn.execute(
                        CRED_IMPOSTA,
                        {"a": account_id, "h": aggiornato, "alg": parametri_algoritmo(aggiornato),
                         "mc": False, "scade": None, "now": adesso},
                    )  # fmt: skip
                if cred[1]:
                    esito = EsitoAccesso(
                        sfida=await self._emetti_sfida(
                            conn, tenant_id, account_id, revisione, "password_change", adesso
                        )
                    )
                elif await self.totp_attivo(conn, account_id):
                    esito = EsitoAccesso(
                        sfida=await self._emetti_sfida(conn, tenant_id, account_id, revisione, "totp", adesso)
                    )
                else:
                    await conn.execute(_THR_AZZERA, {"t": tenant_id, "d": ka, "now": adesso})
                    esito = EsitoAccesso(
                        ticket=await self._ticket(
                            conn, tenant_id, account_id, revisione, client, adesso, dispositivo
                        )
                    )
            if esito is not None:  # sessione, sfida e prova dell'accesso nella stessa transazione
                passo = "ticket" if esito.ticket else (esito.sfida.tipo if esito.sfida else "")
                await self._audit(
                    A_LOGIN, "consentito", tenant_id, account_id, oggetto=passo, conn=conn, client=client
                )
        if esito is None:
            await self._audit(
                A_LOGIN, "negato", tenant_id, account_id, "stato_cambiato", verificato=False, client=client
            )
            raise CredenzialiNonValide("stato_cambiato")
        return esito

    # -- sfide ------------------------------------------------------------------------------------

    @staticmethod
    async def _leggi_sfida(
        conn: AsyncConnection,
        tenant_id: uuid.UUID,
        digest: bytes,
        tipo: str,
        stati: tuple[str, ...],
        adesso: datetime,
        *,
        tentativi_residui: bool = True,
    ) -> _Riga | None:
        """Sfida valida (non consumata, non scaduta, tentativi residui, revisione e stato dell'account
        coerenti), bloccata per la transazione. Altrimenti None: stesso esito per ogni difetto."""
        r = (await conn.execute(_SFIDA_LEGGI, {"t": tenant_id, "d": digest})).one_or_none()
        if r is None:
            return None
        (
            sid,
            aid,
            kind,
            rev_sfida,
            scade,
            consumata,
            tentativi,
            stato,
            rev_account,
            username,
            stato_azienda,
        ) = r
        if (
            kind != tipo
            or consumata is not None
            or scade <= adesso
            or (tentativi_residui and int(tentativi) >= TENTATIVI_SFIDA)
            or int(rev_sfida) != int(rev_account)
            or str(stato) not in stati
            or str(stato_azienda) != "attivo"  # stesso esito di una sfida scaduta (401 uniforme con audit)
        ):
            return None
        return _Riga(sid, aid, int(rev_account), str(username), str(stato))

    async def verifica_totp(
        self,
        token: str,
        codice: str,
        origine: str,
        client: Client = "android",
        dispositivo: str | None = None,
    ) -> EsitoAccesso:
        """Secondo passo: codice TOTP per la sfida `totp`. Una transazione (prenota, controlla, consuma)."""
        adesso = self.orologio()
        letto = leggi_token(token, self.chiave_sfide)
        if letto is None:
            raise CredenzialiNonValide("sfida_non_valida")
        tenant_id, digest = letto
        esito: EsitoAccesso | None = None
        motivo, account_id, attesa = "sfida_non_valida", None, None
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            sfida = await self._leggi_sfida(conn, tenant_id, digest, "totp", ("attivo",), adesso)
            if sfida is not None:
                account_id = sfida.account_id
                ka, ko = self.chiave("account", sfida.username), self.chiave("origin", origine[:64] or "-")
                attesa = await self.prenota(conn, tenant_id, ka, ko, adesso)
                if attesa is None:
                    await conn.execute(SFIDA_TENTATIVO, {"t": tenant_id, "id": sfida.id})
                    motivo = await self.controlla_codice(conn, tenant_id, sfida.account_id, codice, adesso)
                    if not motivo:
                        consumata = await conn.execute(
                            SFIDA_CONSUMA, {"t": tenant_id, "id": sfida.id, "now": adesso}
                        )
                        if consumata.rowcount != 1:
                            motivo = "sfida_non_valida"
                    if not motivo:
                        await self.completa_limiti(conn, tenant_id, ka, ko, adesso)
                        esito = EsitoAccesso(
                            ticket=await self._ticket(
                                conn,
                                tenant_id,
                                sfida.account_id,
                                sfida.revisione,
                                client,
                                adesso,
                                dispositivo,
                            )
                        )
                        await self._audit(
                            A_TOTP_VERIFICA, "consentito", tenant_id, account_id, oggetto="ticket", conn=conn,
                            client=client,
                        )  # fmt: skip
        if attesa is not None:
            await self.audit_limitato(A_TOTP_VERIFICA, tenant_id, account_id, client)
            raise TroppiTentativi(attesa)
        if esito is None:
            await self._audit(
                A_TOTP_VERIFICA, "negato", tenant_id, account_id, motivo, verificato=False, client=client
            )
            raise CredenzialiNonValide(motivo)
        return esito

    async def controlla_codice(
        self,
        conn: AsyncConnection,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        codice: str,
        adesso: datetime,
        *,
        consuma: bool = True,
    ) -> str:
        """Stringa vuota se il codice vale (e, con `consuma`, il contatore e registrato in modo atomico),
        altrimenti il codice fisso del motivo. Ricifra col segreto corrente se il testo cifrato usa una chiave
        precedente."""
        r = (await conn.execute(_TOTP_LEGGI, {"a": account_id})).one_or_none()
        if r is None or r[2] is None:
            return "totp_non_attivo"
        try:
            segreto = self.cifratore.decifra(bytes(r[0]), str(r[1]), tenant_id, account_id)
        except totp.ChiaveNonDisponibile:
            osservabilita.log().error("auth.totp_chiave_non_disponibile")
            return "chiave_non_disponibile"
        contatore = totp.verifica(segreto, codice, adesso, r[3])
        if contatore is None:
            return "codice_errato"
        if consuma:
            if not (await conn.execute(_TOTP_CONSUMA, {"a": account_id, "c": contatore})).scalar_one():
                return "codice_riusato"
            if self.cifratore.da_ricifrare(str(r[1])):
                nuovo = self.cifratore.cifra(segreto, tenant_id, account_id)
                await conn.execute(_TOTP_RICIFRA, {"a": account_id, "s": nuovo, "v": self.cifratore.versione})
        return ""

    async def cambio_iniziale(
        self, token: str, nuova: str, client: Client = "android", dispositivo: str | None = None
    ) -> EsitoAccesso:
        """Cambio password obbligatorio (primo accesso o dopo un reset), con la sola sfida `password_change`.
        Completa l'accesso (ticket) oppure, con TOTP attivo, emette la sfida `totp`."""
        adesso = self.orologio()
        letto = leggi_token(token, self.chiave_sfide)
        if letto is None:
            raise CredenzialiNonValide("sfida_non_valida")
        tenant_id, digest = letto
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            sfida = await self._leggi_sfida(
                conn, tenant_id, digest, "password_change", ("in_attesa", "attivo"), adesso
            )
            cred = None
            if sfida is not None:
                await conn.execute(SFIDA_TENTATIVO, {"t": tenant_id, "id": sfida.id})
                cred = await self.credenziale(conn, sfida.account_id)
        if (
            sfida is None
            or cred is None
            or not cred[1]
            or cred[2] is None
            or adesso > cred[2]  # la temporanea scaduta non vale nemmeno per il cambio obbligatorio
        ):
            await self._audit(
                A_CAMBIO_INIZIALE, "negato", tenant_id, sfida.account_id if sfida else None,
                "sfida_non_valida", verificato=False, client=client,
            )  # fmt: skip
            raise CredenzialiNonValide("sfida_non_valida")
        try:
            password.valida_nuova(nuova, sfida.username)
        except password.PasswordDebole as exc:
            await self._audit(
                A_CAMBIO_INIZIALE, "negato", tenant_id, sfida.account_id, exc.codice, client=client
            )
            raise RichiestaNonValida(exc.codice, sfida.account_id, campo="new_password") from None
        if await asyncio.to_thread(password.verifica, cred[0], nuova):
            await self._audit(
                A_CAMBIO_INIZIALE, "negato", tenant_id, sfida.account_id, password.UGUALE_ALLA_PRECEDENTE,
                client=client,
            )  # fmt: skip
            raise RichiestaNonValida(password.UGUALE_ALLA_PRECEDENTE, sfida.account_id, campo="new_password")
        nuovo_hash = await asyncio.to_thread(password.calcola_hash, nuova)
        ka = self.chiave("account", sfida.username)
        esito: EsitoAccesso | None = None
        try:
            async with contesto.transazione_async(self.engine, tenant_id) as conn:
                ancora = await self._leggi_sfida(  # il limite dei tentativi e gia stato applicato sopra
                    conn, tenant_id, digest, "password_change", ("in_attesa", "attivo"), adesso,
                    tentativi_residui=False,
                )  # fmt: skip
                if (
                    ancora is not None
                    and (
                        await conn.execute(SFIDA_CONSUMA, {"t": tenant_id, "id": ancora.id, "now": adesso})
                    ).rowcount
                    == 1
                ):
                    await conn.execute(
                        CRED_IMPOSTA,
                        {"a": ancora.account_id, "h": nuovo_hash, "alg": parametri_algoritmo(nuovo_hash),
                         "mc": False, "scade": None, "now": adesso},
                    )  # fmt: skip
                    if ancora.stato == "in_attesa":  # primo accesso: in_attesa -> attivo, con evento di stato
                        revisione = await self.avanza(
                            conn,
                            _PRIMO_ACCESSO,
                            {"t": tenant_id, "a": ancora.account_id, "now": adesso, "rev": ancora.revisione},
                        )
                        await conn.execute(
                            _EVENTO_STATO,
                            {"t": tenant_id, "a": ancora.account_id, "now": adesso,
                             "cid": osservabilita.correlazione_corrente() or ""},
                        )  # fmt: skip
                    else:  # dopo un reset l'account e gia attivo: cambia solo la revisione di autenticazione
                        revisione = await self.avanza(
                            conn,
                            REVISIONE,
                            {"t": tenant_id, "a": ancora.account_id, "rev": ancora.revisione},
                        )
                    if await self.totp_attivo(conn, ancora.account_id):
                        esito = EsitoAccesso(
                            sfida=await self._emetti_sfida(
                                conn, tenant_id, ancora.account_id, revisione, "totp", adesso
                            )
                        )
                    else:
                        await conn.execute(_THR_AZZERA, {"t": tenant_id, "d": ka, "now": adesso})
                        esito = EsitoAccesso(
                            ticket=await self._ticket(
                                conn, tenant_id, ancora.account_id, revisione, client, adesso, dispositivo
                            )
                        )
                    await self._audit(
                        A_CAMBIO_INIZIALE, "consentito", tenant_id, sfida.account_id,
                        oggetto="ticket" if esito.ticket else "totp", conn=conn, client=client,
                    )  # fmt: skip
        except StatoCambiato:  # sospeso, disattivato o resettato in concorrenza: nulla cambia
            esito = None
        if esito is None:
            await self._audit(
                A_CAMBIO_INIZIALE, "negato", tenant_id, sfida.account_id, "sfida_non_valida",
                verificato=False, client=client,
            )  # fmt: skip
            raise CredenzialiNonValide("sfida_non_valida")
        return esito

    # -- operazioni dell'utente autenticato (/me) -------------------------------------------------

    async def attore_o_401(self, conn: AsyncConnection, sessione: Sessione) -> identita.Attore:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise NonAutenticato("sessione_non_valida")
        return attore

    async def nome_utente(self, conn: AsyncConnection, tenant_id: uuid.UUID, account_id: uuid.UUID) -> str:
        r = (await conn.execute(_PER_ID, {"t": tenant_id, "a": account_id})).one()
        return str(r[0])

    async def cambia_password(
        self, sessione: Sessione, corrente: str, nuova: str, origine: str
    ) -> TicketPubblico:
        """`POST /me/password/change`: verifica la password corrente (limitata come il login), applica la
        politica, aumenta `auth_revision` (le altre sessioni cessano) e restituisce un ticket nuovo."""
        adesso = self.orologio()
        sid: uuid.UUID | None = None
        async with registra_negazioni(self.registro, sessione, A_CAMBIO):
            tenant_id = sessione.tenant_id
            async with contesto.transazione_async(self.engine, sessione) as conn:
                attore = await self.attore_o_401(conn, sessione)
                username = await self.nome_utente(conn, tenant_id, attore.account_id)
                errore_politica = ""
                try:
                    password.valida_nuova(nuova, username)
                except password.PasswordDebole as exc:
                    errore_politica = exc.codice
                attesa, cred = None, None
                if not errore_politica:
                    ka, ko = self.chiavi(username, origine)
                    attesa = await self.prenota(conn, tenant_id, ka, ko, adesso)
                    if attesa is None:
                        cred = await self.credenziale(conn, attore.account_id)
            if errore_politica:
                raise RichiestaNonValida(errore_politica, attore.account_id, campo="new_password")
            if attesa is not None:
                raise TroppiTentativi(attesa)
            if cred is None or not await asyncio.to_thread(password.verifica, cred[0], corrente):
                raise PasswordCorrenteErrata("password_errata", attore.account_id)
            if password.normalizza(nuova) == password.normalizza(corrente):
                raise RichiestaNonValida(
                    password.UGUALE_ALLA_PRECEDENTE, attore.account_id, campo="new_password"
                )
            nuovo_hash = await asyncio.to_thread(password.calcola_hash, nuova)
            async with contesto.transazione_async(self.engine, sessione) as conn:
                if await self.blocca_attore(conn, sessione) is None:  # cambiato nel frattempo
                    raise NonAutenticato("sessione_non_valida")
                try:
                    revisione = await self.avanza(
                        conn, REVISIONE, {"t": tenant_id, "a": attore.account_id, "rev": attore.revisione}
                    )
                except StatoCambiato:  # reset o sospensione concorrenti: la password non si sovrascrive
                    raise NonAutenticato("sessione_non_valida", attore.account_id) from None
                await conn.execute(
                    CRED_IMPOSTA,
                    {"a": attore.account_id, "h": nuovo_hash, "alg": parametri_algoritmo(nuovo_hash),
                     "mc": False, "scade": None, "now": adesso},
                )  # fmt: skip
                sid = await self.sessioni.avanza_revisione(conn, sessione, revisione)
                await self.completa_limiti(conn, tenant_id, ka, ko, adesso)
                await self._audit(A_CAMBIO, "consentito", tenant_id, attore.account_id, conn=conn)
        t = self.sessioni.riemetti_ticket(sessione, sid, revisione)
        return TicketPubblico(ticket=t.valore, ticket_expires_at=t.scade_il)

    async def totp_setup(self, sessione: Sessione) -> ConfigurazioneTotp:
        """`POST /me/totp/setup`: genera e conserva (cifrato) un segreto non attivo; si mostra una volta."""
        adesso = self.orologio()
        async with registra_negazioni(self.registro, sessione, A_TOTP_SETUP):
            async with contesto.transazione_async(self.engine, sessione) as conn:
                attore = await self.attore_o_401(conn, sessione)
                if await self.totp_attivo(conn, attore.account_id):
                    raise ConflittoRisorsa("totp_gia_attivo", attore.account_id)
                segreto = totp.nuovo_segreto()
                cifrato = self.cifratore.cifra(segreto, sessione.tenant_id, attore.account_id)
                await conn.execute(
                    _TOTP_PREPARA,
                    {"a": attore.account_id, "s": cifrato, "v": self.cifratore.versione, "now": adesso},
                )
                username = await self.nome_utente(conn, sessione.tenant_id, attore.account_id)
                await self._audit(
                    A_TOTP_SETUP, "consentito", sessione.tenant_id, attore.account_id, conn=conn
                )
        return ConfigurazioneTotp(
            secret=totp.base32(segreto), otpauth_uri=totp.uri_provisioning(segreto, username)
        )

    async def totp_attiva(
        self, sessione: Sessione, corrente: str, codice: str, origine: str
    ) -> TicketPubblico:
        """`POST /me/totp/activate`: password corrente (limitata come il login) e prova del primo codice;
        attiva il TOTP e avanza `auth_revision`."""
        adesso = self.orologio()
        sid: uuid.UUID | None = None
        tenant_id = sessione.tenant_id
        async with registra_negazioni(self.registro, sessione, A_TOTP_ATTIVA):
            attesa: int | None = None
            cred = None
            async with contesto.transazione_async(self.engine, sessione) as conn:
                attore = await self.attore_o_401(conn, sessione)
                ka, ko = self.chiavi(await self.nome_utente(conn, tenant_id, attore.account_id), origine)
                attesa = await self.prenota(conn, tenant_id, ka, ko, adesso)
                if attesa is None:
                    cred = await self.credenziale(conn, attore.account_id)
            if attesa is not None:
                raise TroppiTentativi(attesa)
            if cred is None or not await asyncio.to_thread(password.verifica, cred[0], corrente):
                raise PasswordCorrenteErrata("password_errata", attore.account_id)
            motivo = ""
            async with contesto.transazione_async(self.engine, sessione) as conn:
                if await self.blocca_attore(conn, sessione) is None:
                    raise NonAutenticato("sessione_non_valida", attore.account_id)
                riga = (await conn.execute(_TOTP_LEGGI, {"a": attore.account_id})).one_or_none()
                if riga is None:
                    motivo = "totp_non_configurato"
                elif riga[2] is not None:
                    motivo = "totp_gia_attivo"
                else:
                    try:
                        segreto = self.cifratore.decifra(
                            bytes(riga[0]), str(riga[1]), tenant_id, attore.account_id
                        )
                    except totp.ChiaveNonDisponibile:
                        osservabilita.log().error("auth.totp_chiave_non_disponibile")
                        motivo = "chiave_non_disponibile"
                    else:
                        contatore = totp.verifica(segreto, codice, adesso, None)
                        if contatore is None:
                            motivo = "codice_errato"
                        elif not (
                            await conn.execute(
                                _TOTP_ATTIVA, {"a": attore.account_id, "c": contatore, "now": adesso}
                            )
                        ).scalar_one():
                            motivo = "totp_gia_attivo"
                        else:
                            try:
                                revisione = await self.avanza(
                                    conn,
                                    REVISIONE,
                                    {"t": tenant_id, "a": attore.account_id, "rev": attore.revisione},
                                )
                            except StatoCambiato:
                                raise NonAutenticato("sessione_non_valida", attore.account_id) from None
                            sid = await self.sessioni.avanza_revisione(conn, sessione, revisione)
                            await self.completa_limiti(conn, tenant_id, ka, ko, adesso)
                            await self._audit(
                                A_TOTP_ATTIVA, "consentito", tenant_id, attore.account_id, conn=conn
                            )
            if motivo == "codice_errato":
                raise RichiestaNonValida("codice_non_valido", attore.account_id, campo="code")
            if motivo in ("totp_non_configurato", "totp_gia_attivo"):
                raise ConflittoRisorsa(motivo, attore.account_id)
            if motivo:
                raise NonConsentito(motivo, attore.account_id)
        t = self.sessioni.riemetti_ticket(sessione, sid, revisione)
        return TicketPubblico(ticket=t.valore, ticket_expires_at=t.scade_il)

    async def totp_disattiva(
        self, sessione: Sessione, corrente: str, codice: str, origine: str
    ) -> TicketPubblico:
        """`POST /me/totp/disable`: richiede password corrente E codice valido; avanza `auth_revision`. Il
        TOTP perso di un altro utente non passa di qui (reset separato, dopo verifica dell'identita,
        HCM-04 §5.3)."""
        adesso = self.orologio()
        sid: uuid.UUID | None = None
        tenant_id = sessione.tenant_id
        async with registra_negazioni(self.registro, sessione, A_TOTP_DISATTIVA):
            attesa: int | None = None
            motivo = ""
            cred = None
            async with contesto.transazione_async(self.engine, sessione) as conn:
                attore = await self.attore_o_401(conn, sessione)
                ka, ko = self.chiavi(await self.nome_utente(conn, tenant_id, attore.account_id), origine)
                if not await self.totp_attivo(conn, attore.account_id):
                    motivo = "totp_non_attivo"
                else:
                    attesa = await self.prenota(conn, tenant_id, ka, ko, adesso)
                    if attesa is None:
                        cred = await self.credenziale(conn, attore.account_id)
            if motivo:
                raise ConflittoRisorsa(motivo, attore.account_id)
            if attesa is not None:
                raise TroppiTentativi(attesa)
            if cred is None or not await asyncio.to_thread(password.verifica, cred[0], corrente):
                raise PasswordCorrenteErrata("password_errata", attore.account_id)
            async with contesto.transazione_async(self.engine, sessione) as conn:
                if await self.blocca_attore(conn, sessione) is None:
                    raise NonAutenticato("sessione_non_valida")
                motivo = await self.controlla_codice(conn, tenant_id, attore.account_id, codice, adesso)
                if not motivo:
                    try:
                        revisione = await self.avanza(
                            conn,
                            REVISIONE,
                            {"t": tenant_id, "a": attore.account_id, "rev": attore.revisione},
                        )
                    except StatoCambiato:
                        raise NonAutenticato("sessione_non_valida", attore.account_id) from None
                    await conn.execute(_TOTP_ELIMINA, {"a": attore.account_id})
                    sid = await self.sessioni.avanza_revisione(conn, sessione, revisione)
                    await self.completa_limiti(conn, tenant_id, ka, ko, adesso)
                    await self._audit(A_TOTP_DISATTIVA, "consentito", tenant_id, attore.account_id, conn=conn)
            if motivo:
                raise RichiestaNonValida("codice_non_valido", attore.account_id, campo="code")
        t = self.sessioni.riemetti_ticket(sessione, sid, revisione)
        return TicketPubblico(ticket=t.valore, ticket_expires_at=t.scade_il)
