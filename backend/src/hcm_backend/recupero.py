"""Recupero dell'accesso, verifica dell'email e avvisi (W-SEC-005; REQ-SEC-005, CA-SEC-005-01; DEC-38).

HCM-04 PER-008/009/010/014, SEC-POL-008 e §5.3; HCM-08 API-006 e API-029; HCM-07 DAT-019; HCM-10 INF-017.
Email solo con l'adattatore finto (DEC-27): nessun servizio esterno.

Recupero («ho dimenticato la password», DEC-38):
- `POST /auth/recovery/start`: codice azienda + email, come al login (DEC-35). Il codice si risolve lato
  server con `login_azienda_per_codice` (azienda attiva) e il contesto della sola transazione di avvio
  viene dal codice risolto (seconda e ultima eccezione nominata a «contesto solo dall'identita»). La
  risposta e SEMPRE la stessa (202 `accepted`, stesse intestazioni) per azienda, email o account esistenti
  o no, idonei o no; l'unico altro esito e il 429 uniforme della limitazione (chiavi HMAC con codice
  normalizzato + email e con codice + origine, partizione dell'azienda segnaposto per i codici ignoti o
  disattivati). Ogni ramo fa le stesse tre transazioni (prenotazione, lettura o emissione, audit o
  allineamento) e l'invio dell'email avviene DOPO la risposta. Idoneo solo un account `attivo` con email
  verificata: sospeso, in attesa o disattivato non ricevono nulla.
- `POST /auth/recovery/complete`: il token (azienda || casuale || MAC) si verifica a tempo costante PRIMA
  di impostare qualunque contesto. Link di 30 minuti, monouso, legato ad `auth_revision` e all'email
  verificata (SHA-256) all'emissione: password, reset, sospensione, cambio TOTP o cambio email dopo
  l'emissione lo fanno cadere (401 uniforme). Una nuova richiesta annulla i link precedenti. Con TOTP
  attivo serve anche il codice (il recupero non deve aggirare il secondo fattore; opzione B provvisoria):
  senza codice 422 `totp_richiesto` e il token resta valido, un codice errato conta un tentativo (massimo
  5) e la limitazione dell'accesso. Cambia la password e `auth_revision` (tutte le sessioni decadono) e
  NON apre mai una sessione.
Verifica email (`/me/email/verification/*`): l'email si scrive solo dopo la prova del link
(`auth_email_imposta`, 0013); la richiesta e uniforme anche se l'indirizzo e di un altro account (a
quell'indirizzo va un avviso).
Mai nel registro, nei log, nell'audit o nelle risposte: email, token, username, IP. Il token compare solo
nel frammento del link dentro il corpo del messaggio, che non esce mai dall'adattatore.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import re
import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import audit, contesto, osservabilita, password
from hcm_backend.account import (
    ConflittoRisorsa,
    NonAutenticato,
    RichiestaNonValida,
    adesso_utc,
    parametri_algoritmo,
    registra_negazioni,
)
from hcm_backend.autenticazione import (
    AZIENDA_PER_CODICE,
    CRED_IMPOSTA,
    GENERI_RECUPERO,
    REVISIONE,
    SFIDA_CONSUMA,
    SFIDA_TENTATIVO,
    SFIDE_ANNULLA,
    TENTATIVI_SFIDA,
    CredenzialiNonValide,
    PasswordCorrenteErrata,
    ServizioAutenticazione,
    StatoCambiato,
    TroppiTentativi,
    leggi_token,
    normalizza_codice,
    nuovo_token,
)
from hcm_backend.posta import MessaggioEmail, Posta
from hcm_backend.realtime import Sessione
from hcm_backend.sessioni import Client

VALIDITA_LINK = timedelta(minutes=30)  # recupero e verifica (TBD-22 provvisorio)
INVII_MASSIMI = 3  # invii di link di verifica email per account all'ora (il recupero non ha tetto, DEC-52)
INVII_FINESTRA = timedelta(hours=1)

A_AVVIO = "auth.recovery_start"
A_COMPLETA = "auth.recovery_complete"
A_EMAIL_AVVIO = "auth.email_verification_start"
A_EMAIL_COMPLETA = "auth.email_verification_complete"

_EMAIL = re.compile(
    r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]{1,64}@(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
)


def normalizza_email(valore: str) -> str | None:
    """Forma di confronto dell'email (NFKC, minuscolo, senza spazi ai bordi) o None se impossibile.
    Solo ASCII dopo la normalizzazione (niente nomi di dominio internazionali in M03), al massimo 254
    caratteri, parte locale di 1-64 senza punti iniziali, finali o doppi. Un'email impossibile e trattata
    come un'email ignota: la risposta non cambia."""
    n = unicodedata.normalize("NFKC", valore).casefold().strip()
    if len(n) > 254 or not _EMAIL.fullmatch(n):
        return None
    locale = n.split("@", 1)[0]
    if locale.startswith(".") or locale.endswith(".") or ".." in locale:
        return None
    return n


def _digest_email(email: str) -> bytes:
    return hashlib.sha256(email.encode()).digest()


def _chiave_email(valore: str) -> str:
    """Forma di confronto per la limitazione, anche per un'email impossibile."""
    return normalizza_email(valore) or unicodedata.normalize("NFKC", valore).casefold().strip()[:254]


# --- Modelli ----------------------------------------------------------------------------------------


class RichiestaRecuperoAvvio(BaseModel):
    """Corpo di `POST /auth/recovery/start` (DEC-38). `company_code` e il solo campo d'azienda ammesso fuori
    dal login (eccezione nominata nel test di guardia): il server lo risolve, non e un'identita."""

    model_config = ConfigDict(extra="forbid")
    company_code: str = Field(max_length=128)
    email: str = Field(max_length=320)


class RichiestaRecuperoCompleta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(max_length=128)
    new_password: str = Field(max_length=password.LUNGHEZZA_MASSIMA)
    totp_code: str | None = Field(default=None, max_length=16)


class RichiestaEmailAvvio(BaseModel):
    model_config = ConfigDict(extra="forbid")
    email: str = Field(max_length=320)
    current_password: str = Field(min_length=1, max_length=password.LUNGHEZZA_MASSIMA)


class RichiestaEmailCompleta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: str = Field(max_length=128)


class StatoAccettato(BaseModel):
    status: Literal["accepted"]


class PasswordCambiata(BaseModel):
    status: Literal["password_changed"]


class EmailVerificata(BaseModel):
    status: Literal["verified"]


@dataclass(frozen=True)
class InvioPendente:
    """Un'email da consegnare dopo la risposta. Il `repr` non mostra nulla del messaggio."""

    tenant_id: uuid.UUID
    messaggio: MessaggioEmail = field(repr=False)
    sfida_id: uuid.UUID | None = None


@dataclass(frozen=True)
class RecuperoCompletato:
    """Dopo il commit del recupero: le connessioni dell'account si chiudono (la revisione e avanzata)."""

    tenant_id: uuid.UUID
    account_id: uuid.UUID


@dataclass(frozen=True)
class _Link:
    id: uuid.UUID
    account_id: uuid.UUID
    revisione: int
    username: str = field(repr=False)
    email: str | None = field(repr=False)  # email verificata corrente dell'account
    pending_email: str | None = field(repr=False)


# --- SQL --------------------------------------------------------------------------------------------

_PER_EMAIL = text(
    "SELECT id, status, auth_revision, username_normalized FROM account "
    "WHERE tenant_id = :t AND verified_email = :e ORDER BY (status = 'disattivato'), id LIMIT 1"
)
_OCCUPANTE = text(
    "SELECT id FROM account WHERE tenant_id = :t AND verified_email = :e AND status <> 'disattivato' "
    "AND id <> :a LIMIT 1"
)
_ALLINEA = text("SELECT 1")
_INVII_ASSICURA = text(
    "INSERT INTO auth_throttle (tenant_id, kind, key_digest, failures, window_start, updated_at) "
    "VALUES (:t, 'email_send', :d, 0, :now, :now) ON CONFLICT DO NOTHING"
)
_INVII_BLOCCA = text(
    "SELECT failures, window_start FROM auth_throttle "
    "WHERE tenant_id = :t AND kind = 'email_send' AND key_digest = :d FOR UPDATE"
)
_INVII_SCRIVI = text(
    "UPDATE auth_throttle SET failures = :f, window_start = :w, updated_at = :now "
    "WHERE tenant_id = :t AND kind = 'email_send' AND key_digest = :d"
)
_LINK_LEGGI = text(
    "SELECT c.id, c.account_id, c.kind, c.auth_revision, c.expires_at, c.consumed_at, c.attempts, "
    "c.email_digest, c.pending_email, a.status, a.auth_revision, a.username_normalized, a.verified_email, "
    "t.status FROM auth_challenge c JOIN account a ON a.tenant_id = c.tenant_id AND a.id = c.account_id "
    "JOIN tenant t ON t.id = c.tenant_id "
    "WHERE c.tenant_id = :t AND c.token_digest = :d FOR NO KEY UPDATE OF c, a"
)
_SFIDA_RECUPERO = text(
    "INSERT INTO auth_challenge (tenant_id, account_id, kind, token_digest, auth_revision, created_at, "
    "expires_at, email_digest, delivery_state, delivery_updated_at) "
    "VALUES (:t, :a, 'recovery', :d, :r, :now, :scade, :ed, 'in_coda', :now) RETURNING id"
)
_SFIDA_VERIFICA = text(
    "INSERT INTO auth_challenge (tenant_id, account_id, kind, token_digest, auth_revision, created_at, "
    "expires_at, pending_email, delivery_state, delivery_updated_at) "
    "VALUES (:t, :a, 'email_verification', :d, :r, :now, :scade, :pe, 'in_coda', :now) RETURNING id"
)
_CONSEGNA = text(
    "UPDATE auth_challenge SET delivery_state = :s, delivery_updated_at = :now "
    "WHERE tenant_id = :t AND id = :id AND delivery_state = 'in_coda'"
)
_EMAIL_IMPOSTA = text("SELECT auth_email_imposta(:a, :e, :now)")


class _EmailOccupata(Exception):
    """L'indirizzo e diventato di un altro account fra richiesta e conferma: la transazione si annulla."""


class ServizioRecupero:
    def __init__(
        self,
        engine: AsyncEngine,
        registro: audit.RegistroAudit,
        auth: ServizioAutenticazione,
        posta: Posta,
        url_pubblico: str,
        orologio: Callable[[], datetime] = adesso_utc,
    ) -> None:
        self.engine = engine
        self.registro = registro
        self.auth = auth
        self.posta = posta
        self.url = url_pubblico.rstrip("/")
        self.orologio = orologio

    # -- utilita --------------------------------------------------------------------------------------

    async def _audit(
        self,
        azione: str,
        esito: audit.Esito,
        tenant_id: uuid.UUID,
        bersaglio: uuid.UUID | None,
        motivo: str = "",
        *,
        soggetto: uuid.UUID | None = None,
        conn: AsyncConnection | None = None,
        client: Client | None = None,
        attore: uuid.UUID | None = None,
    ) -> None:
        """Evento di recupero. Le rotte pubbliche hanno un attore ANONIMO (non verificato); la sola rotta con
        sessione (`attore`) lo ha verificato. Solo codici fissi e UUID: mai email, token, username o IP.
        L'esito consentito va nella transazione del fatto (`conn`), una negazione in una transazione nuova
        (D7): se fallisce la risposta resta quella."""
        await self.registro.registra(
            audit.EventoAudit(
                action_code=azione,
                actor_ref=attore,
                tenant_ref=tenant_id,
                target_ref=bersaglio,
                scope_site_id=None,
                outcome=esito,
                correlation_id=osservabilita.correlazione_corrente() or "",
                reason_code=motivo,
                attore_verificato=attore is not None,
                subject_account_ref=soggetto,
                actor_kind="anonimo" if attore is None else "account",
                client_kind=client,
            ),
            conn,
        )

    def _link_recupero(self, token: str) -> str:
        return f"{self.url}/recupero#t={token}"

    def _link_verifica(self, token: str) -> str:
        return f"{self.url}/verifica-email#t={token}"

    async def _consuma_invio(
        self, conn: AsyncConnection, tenant_id: uuid.UUID, account_id: uuid.UUID, adesso: datetime
    ) -> bool:
        """Conta un invio di link per l'account (al massimo `INVII_MASSIMI` per `INVII_FINESTRA`).
        False = esaurito (nessun contatore cambia)."""
        p = {"t": tenant_id, "d": self.auth.chiave("email_send", str(account_id)), "now": adesso}
        await conn.execute(_INVII_ASSICURA, p)
        r = (await conn.execute(_INVII_BLOCCA, p)).one()
        fallimenti, inizio = int(r[0]), r[1]
        if adesso >= inizio + INVII_FINESTRA:
            fallimenti, inizio = 0, adesso
        if fallimenti >= INVII_MASSIMI:
            return False
        await conn.execute(_INVII_SCRIVI, {**p, "f": fallimenti + 1, "w": inizio})
        return True

    async def _leggi_link(
        self,
        conn: AsyncConnection,
        tenant_id: uuid.UUID,
        digest: bytes,
        tipo: str,
        adesso: datetime,
        *,
        tentativi_residui: bool = True,
    ) -> _Link | None:
        """Link valido (tipo giusto, non consumato, non scaduto, tentativi residui, revisione e stato attivo
        dell'account coerenti; per il recupero anche l'email verificata uguale a quella dell'emissione),
        bloccato per la transazione. Altrimenti None: stesso esito per ogni difetto."""
        r = (await conn.execute(_LINK_LEGGI, {"t": tenant_id, "d": digest})).one_or_none()
        if r is None:
            return None
        (
            sid,
            aid,
            kind,
            rev_link,
            scade,
            consumato,
            tentativi,
            dig_email,
            pending,
            stato,
            rev_acc,
            user,
            email,
            stato_azienda,
        ) = r
        if (
            kind != tipo
            or consumato is not None
            or scade <= adesso
            or (tentativi_residui and int(tentativi) >= TENTATIVI_SFIDA)
            or int(rev_link) != int(rev_acc)
            or str(stato) != "attivo"
            or str(stato_azienda)
            != "attivo"  # azienda disattivata (W-CFG-009): stesso esito di un link scaduto
        ):
            return None
        if tipo == "recovery" and (
            email is None
            or dig_email is None
            or not hmac.compare_digest(bytes(dig_email), _digest_email(str(email)))
        ):
            return None  # l'email e cambiata (o tolta) dopo l'emissione
        return _Link(
            sid, aid, int(rev_acc), str(user), None if email is None else str(email),
            None if pending is None else str(pending),
        )  # fmt: skip

    # -- consegna (dopo la risposta) ---------------------------------------------------------------------

    async def consegna(self, invio: InvioPendente) -> None:
        """Invia l'email e registra lo stato di consegna della sfida (API-029). Gira dopo la risposta, mai
        dentro una transazione; non solleva mai (log della sola classe dell'errore)."""
        tenant_id = invio.tenant_id  # quello della transazione che ha emesso la sfida, mai di input
        try:
            esito = await self.posta.invia(invio.messaggio)
        except Exception as exc:  # anche un guasto inatteso dell'adattatore e una consegna fallita
            osservabilita.log().error("recupero.invio_fallito", errore=exc.__class__.__name__)
            esito = "fallito"
        try:
            if invio.sfida_id is not None:
                async with contesto.transazione_async(self.engine, tenant_id) as conn:
                    await conn.execute(
                        _CONSEGNA,
                        {"t": tenant_id, "id": invio.sfida_id, "s": esito, "now": self.orologio()},
                    )
        except Exception as exc:
            osservabilita.log().error("recupero.consegna_fallita", errore=exc.__class__.__name__)

    # -- avvio del recupero (DEC-38) -----------------------------------------------------------------------

    async def avvia(
        self, company_code: str, email: str, origine: str, client: Client
    ) -> InvioPendente | None:
        """`POST /auth/recovery/start`. Restituisce l'invio da fare DOPO la risposta (o None). Solleva solo
        `TroppiTentativi`: ogni altro esito e la stessa risposta uniforme."""
        adesso = self.orologio()
        codice = normalizza_codice(company_code)
        email_n = normalizza_email(email)
        async with self.engine.connect() as conn:  # nessun contesto: la funzione restituisce solo l'id
            r = (await conn.execute(AZIENDA_PER_CODICE, {"c": codice or ""})).one()
        tenant_id, attiva = r[0], bool(r[1])
        reale = codice is not None and attiva
        ka = self.auth.chiave("recovery_key", f"{codice or '-'}/{_chiave_email(email)}")
        ko = self.auth.chiave("recovery_origin", f"{codice or '-'}/{origine[:64] or '-'}")
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            attesa = await self.auth.prenota(conn, tenant_id, ka, ko, adesso, GENERI_RECUPERO)
        if attesa is not None:
            await self.auth.audit_limitato(A_AVVIO, tenant_id, None, client)
            raise TroppiTentativi(attesa)

        motivo, bersaglio = "azienda_non_disponibile", None
        pendente: InvioPendente | None = None
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            if not reale:  # azienda segnaposto: stessa forma di lettura, nessun dato
                await conn.execute(_PER_EMAIL, {"t": tenant_id, "e": ""})
            else:
                riga = (await conn.execute(_PER_EMAIL, {"t": tenant_id, "e": email_n or ""})).first()
                if riga is None:
                    motivo = "email_sconosciuta"
                elif str(riga[1]) != "attivo":
                    motivo, bersaglio = "account_non_idoneo", riga[0]
                else:  # c'e una riga: l'email e quella normalizzata
                    # DEC-52: nessun tetto di invii per account; resta il limite dell'avvio (`prenota`).
                    pendente = await self._emetti_recupero(
                        conn, tenant_id, riga[0], int(riga[2]), str(riga[3]), email_n or "", adesso
                    )
                    await self._audit(
                        A_AVVIO, "consentito", tenant_id, riga[0], soggetto=riga[0], conn=conn, client=client
                    )
        if pendente is None:
            await self._audit(A_AVVIO, "negato", tenant_id, bersaglio, motivo, client=client)
        else:  # stessa forma degli altri rami: una terza transazione
            async with contesto.transazione_async(self.engine, tenant_id) as conn:
                await conn.execute(_ALLINEA)
        return pendente

    async def _emetti_recupero(
        self,
        conn: AsyncConnection,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        revisione: int,
        username: str,
        email: str,
        adesso: datetime,
    ) -> InvioPendente:
        await conn.execute(
            SFIDE_ANNULLA, {"t": tenant_id, "a": account_id, "k": "recovery", "now": adesso}
        )  # un nuovo link annulla i precedenti
        token, digest = nuovo_token(tenant_id, self.auth.chiave_sfide)
        sfida_id = (
            await conn.execute(
                _SFIDA_RECUPERO,
                {
                    "t": tenant_id,
                    "a": account_id,
                    "d": digest,
                    "r": revisione,
                    "now": adesso,
                    "scade": adesso + VALIDITA_LINK,
                    "ed": _digest_email(email),
                },
            )
        ).scalar_one()
        corpo = (
            f"È stato richiesto il recupero della password dell'utente «{username}» su HomeCare.\n\n"
            f"Per scegliere una nuova password apri questo link entro 30 minuti (vale una sola volta):\n"
            f"{self._link_recupero(token)}\n\n"
            "Se non sei stato tu, ignora questo messaggio: la password non cambia."
        )
        return InvioPendente(
            tenant_id,
            MessaggioEmail(email, "HomeCare Management: recupero della password", corpo, "recupero"),
            sfida_id,
        )

    # -- completamento del recupero ------------------------------------------------------------------------

    async def completa(
        self, token: str, nuova: str, codice_totp: str | None, origine: str, client: Client
    ) -> RecuperoCompletato:
        """`POST /auth/recovery/complete`: nuova password con il link (e il TOTP se attivo). Non apre una
        sessione. 401 uniforme, 422 (password o TOTP mancante, token intatto), 429."""
        adesso = self.orologio()
        letto = leggi_token(token, self.auth.chiave_sfide)
        if letto is None:  # prefisso alterato o token non nostro: nessun contesto, nessun database
            raise CredenzialiNonValide("token_non_valido")
        tenant_id, digest = letto
        link: _Link | None = None
        errore_password, motivo, attesa = "", "", None
        richiede_totp = prenotato = False
        ko = self.auth.chiave("origin", origine[:64] or "-")
        async with contesto.transazione_async(self.engine, tenant_id) as conn:
            link = await self._leggi_link(conn, tenant_id, digest, "recovery", adesso)
            if link is not None:
                try:
                    password.valida_nuova(nuova, link.username)
                except password.PasswordDebole as exc:
                    errore_password = exc.codice
                totp_attivo = await self.auth.totp_attivo(conn, link.account_id)
                if errore_password:
                    pass
                elif totp_attivo and not codice_totp:
                    richiede_totp = True
                elif totp_attivo and codice_totp:
                    ka = self.auth.chiave("account", link.username)
                    attesa = await self.auth.prenota(conn, tenant_id, ka, ko, adesso)
                    prenotato = attesa is None
                    if attesa is None:
                        await conn.execute(SFIDA_TENTATIVO, {"t": tenant_id, "id": link.id})
                        motivo = await self.auth.controlla_codice(
                            conn, tenant_id, link.account_id, codice_totp, adesso
                        )
        if link is None:
            await self._audit(A_COMPLETA, "negato", tenant_id, None, "token_non_valido", client=client)
            raise CredenzialiNonValide("token_non_valido")
        if attesa is not None:
            await self.auth.audit_limitato(A_COMPLETA, tenant_id, link.account_id, client)
            raise TroppiTentativi(attesa)
        if errore_password:
            await self._audit(A_COMPLETA, "negato", tenant_id, None, "password_non_valida", client=client)
            raise RichiestaNonValida(errore_password, campo="new_password")
        if richiede_totp:
            await self._audit(A_COMPLETA, "negato", tenant_id, None, "totp_richiesto", client=client)
            raise RichiestaNonValida("totp_richiesto", campo="totp_code")
        if (
            motivo
        ):  # codice sbagliato: conta come un accesso fallito dell'account (alert login_falliti_ripetuti)
            await self._audit(
                A_COMPLETA,
                "negato",
                tenant_id,
                link.account_id,
                motivo,
                soggetto=link.account_id,
                client=client,
            )
            raise CredenzialiNonValide(motivo)

        nuovo_hash = await asyncio.to_thread(password.calcola_hash, nuova)  # fuori da ogni transazione
        riuscito = False
        try:
            async with contesto.transazione_async(self.engine, tenant_id) as conn:
                ancora = await self._leggi_link(
                    conn, tenant_id, digest, "recovery", adesso, tentativi_residui=False
                )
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
                    await self.auth.avanza(
                        conn, REVISIONE, {"t": tenant_id, "a": ancora.account_id, "rev": ancora.revisione}
                    )  # tutte le sessioni e le sfide precedenti decadono
                    await conn.execute(
                        SFIDE_ANNULLA,
                        {"t": tenant_id, "a": ancora.account_id, "k": "recovery", "now": adesso},
                    )
                    if (
                        prenotato
                    ):  # TOTP corretto: come un accesso riuscito (account azzerato, origine rimborsata)
                        await self.auth.completa_limiti(
                            conn, tenant_id, self.auth.chiave("account", ancora.username), ko, adesso
                        )
                    await self._audit(
                        A_COMPLETA, "consentito", tenant_id, ancora.account_id, soggetto=ancora.account_id,
                        conn=conn, client=client,
                    )  # fmt: skip
                    riuscito = True
        except StatoCambiato:  # sospeso, disattivato o resettato in concorrenza: nulla cambia
            riuscito = False
        if not riuscito:
            await self._audit(A_COMPLETA, "negato", tenant_id, None, "token_non_valido", client=client)
            raise CredenzialiNonValide("token_non_valido")
        return RecuperoCompletato(tenant_id, link.account_id)

    # -- verifica dell'email (utente autenticato) ------------------------------------------------------------

    async def avvia_verifica(
        self, sessione: Sessione, email: str, corrente: str, origine: str, client: Client
    ) -> InvioPendente | None:
        """`POST /me/email/verification/start`: password corrente (limitata come il login), poi un link
        all'indirizzo da verificare. Risposta uniforme anche se l'indirizzo e di un altro account (a quel
        indirizzo va un avviso). L'email non si scrive qui: solo dopo la prova del link."""
        adesso = self.orologio()
        tenant_id = sessione.tenant_id
        pendente: InvioPendente | None = None
        async with registra_negazioni(self.registro, sessione, A_EMAIL_AVVIO):
            attesa: int | None = None
            cred = None
            email_n = normalizza_email(email)
            if email_n is None:  # prima della prenotazione: un indirizzo malformato non consuma tentativi
                raise RichiestaNonValida("email_non_valida", campo="email")
            async with contesto.transazione_async(self.engine, sessione) as conn:
                attore = await self.auth.attore_o_401(conn, sessione)
                if attore.revisione is None:  # non succede (carica_attore la imposta): fail closed
                    raise NonAutenticato("sessione_non_valida")
                username = await self.auth.nome_utente(conn, tenant_id, attore.account_id)
                ka, ko = self.auth.chiavi(username, origine)
                attesa = await self.auth.prenota(conn, tenant_id, ka, ko, adesso)
                if attesa is None:
                    cred = await self.auth.credenziale(conn, attore.account_id)
            if attesa is not None:
                raise TroppiTentativi(attesa)
            if cred is None or not await asyncio.to_thread(password.verifica, cred[0], corrente):
                raise PasswordCorrenteErrata("password_errata", attore.account_id)
            async with contesto.transazione_async(self.engine, sessione) as conn:
                if await self.auth.blocca_attore(conn, sessione) is None:
                    raise NonAutenticato("sessione_non_valida")
                await self.auth.completa_limiti(conn, tenant_id, ka, ko, adesso)
                propria = (
                    await conn.execute(
                        text("SELECT verified_email FROM account WHERE tenant_id = :t AND id = :a"),
                        {"t": tenant_id, "a": attore.account_id},
                    )
                ).scalar_one()
                occupante = (
                    await conn.execute(_OCCUPANTE, {"t": tenant_id, "e": email_n, "a": attore.account_id})
                ).first()
                if propria == email_n:
                    pass  # gia verificata: nulla da fare, stessa risposta
                elif await self._consuma_invio(conn, tenant_id, attore.account_id, adesso):
                    if occupante is not None:
                        pendente = InvioPendente(
                            tenant_id,
                            MessaggioEmail(
                                email_n,
                                "HomeCare Management: indirizzo già in uso",
                                "Qualcuno ha chiesto di usare questo indirizzo per un altro utente di "
                                "HomeCare Management, ma l'indirizzo risulta già in uso.\n\n"
                                "Se non sei stato tu, ignora questo messaggio: non è cambiato nulla.",
                                "avviso",
                            ),
                        )
                    else:
                        pendente = await self._emetti_verifica(
                            conn, tenant_id, attore.account_id, attore.revisione, username, email_n, adesso
                        )
                await self._audit(
                    A_EMAIL_AVVIO, "consentito", tenant_id, attore.account_id, conn=conn, client=client,
                    attore=attore.account_id,
                )  # fmt: skip
        return pendente

    async def _emetti_verifica(
        self,
        conn: AsyncConnection,
        tenant_id: uuid.UUID,
        account_id: uuid.UUID,
        revisione: int,
        username: str,
        email: str,
        adesso: datetime,
    ) -> InvioPendente:
        await conn.execute(
            SFIDE_ANNULLA, {"t": tenant_id, "a": account_id, "k": "email_verification", "now": adesso}
        )
        token, digest = nuovo_token(tenant_id, self.auth.chiave_sfide)
        sfida_id = (
            await conn.execute(
                _SFIDA_VERIFICA,
                {
                    "t": tenant_id,
                    "a": account_id,
                    "d": digest,
                    "r": revisione,
                    "now": adesso,
                    "scade": adesso + VALIDITA_LINK,
                    "pe": email,
                },
            )
        ).scalar_one()
        corpo = (
            f"È stato chiesto di usare questo indirizzo per l'utente «{username}» su HomeCare Management.\n\n"
            f"Per confermarlo apri questo link entro 30 minuti (vale una sola volta):\n"
            f"{self._link_verifica(token)}\n\n"
            "Se non sei stato tu, ignora questo messaggio: l'indirizzo non viene collegato a nessun utente."
        )
        return InvioPendente(
            tenant_id,
            MessaggioEmail(email, "HomeCare Management: conferma dell'indirizzo email", corpo, "verifica"),
            sfida_id,
        )

    async def completa_verifica(self, token: str, client: Client) -> InvioPendente | None:
        """`POST /me/email/verification/complete`: basta il token (si apre anche da un altro dispositivo).
        Scrive l'email verificata con la funzione minima, fa cadere i link di recupero pendenti e non tocca
        `auth_revision`. 401 uniforme; 409 `email_non_disponibile` se nel frattempo l'indirizzo e diventato
        di un altro account. Restituisce l'avviso al vecchio indirizzo, da inviare dopo la risposta."""
        adesso = self.orologio()
        letto = leggi_token(token, self.auth.chiave_sfide)
        if letto is None:
            raise CredenzialiNonValide("token_non_valido")
        tenant_id, digest = letto
        avviso: InvioPendente | None = None
        account_id: uuid.UUID | None = None
        riuscito = False
        try:
            async with contesto.transazione_async(self.engine, tenant_id) as conn:
                link = await self._leggi_link(
                    conn, tenant_id, digest, "email_verification", adesso, tentativi_residui=False
                )
                consumato = (
                    link is not None
                    and (
                        await conn.execute(SFIDA_CONSUMA, {"t": tenant_id, "id": link.id, "now": adesso})
                    ).rowcount
                    == 1
                )
                if link is not None and consumato and link.pending_email is not None:
                    account_id = link.account_id
                    try:
                        scritta = (
                            await conn.execute(
                                _EMAIL_IMPOSTA, {"a": link.account_id, "e": link.pending_email, "now": adesso}
                            )
                        ).scalar_one()
                    except IntegrityError as exc:
                        if getattr(exc.orig, "sqlstate", None) != "23505":
                            raise
                        raise _EmailOccupata from None
                    if scritta:
                        await conn.execute(
                            SFIDE_ANNULLA,
                            {"t": tenant_id, "a": link.account_id, "k": "recovery", "now": adesso},
                        )  # i link di recupero legati alla vecchia email cadono
                        await self._audit(
                            A_EMAIL_COMPLETA, "consentito", tenant_id, link.account_id,
                            soggetto=link.account_id, conn=conn, client=client,
                        )  # fmt: skip
                        riuscito = True
                        if link.email is not None and link.email != link.pending_email:
                            avviso = InvioPendente(
                                tenant_id,
                                MessaggioEmail(
                                    link.email,
                                    "HomeCare Management: indirizzo di recupero cambiato",
                                    f"L'indirizzo di recupero dell'utente «{link.username}» è stato "
                                    "sostituito con un altro indirizzo verificato.\n\n"
                                    "Se non sei stato tu, contatta la Direzione della tua azienda.",
                                    "avviso",
                                ),
                            )
        except _EmailOccupata:
            await self._audit(
                A_EMAIL_COMPLETA, "negato", tenant_id, account_id, "email_non_disponibile",
                client=client,
            )  # fmt: skip
            raise ConflittoRisorsa("email_non_disponibile") from None
        if not riuscito:
            await self._audit(A_EMAIL_COMPLETA, "negato", tenant_id, None, "token_non_valido", client=client)
            raise CredenzialiNonValide("token_non_valido")
        return avviso

    # -- avvisi dopo il commit -----------------------------------------------------------------------

    @staticmethod
    def avviso_reset_totp(tenant_id: uuid.UUID, email: str, username: str) -> InvioPendente:
        """Avviso all'email verificata dopo il reset del TOTP da parte di un responsabile (PER-014)."""
        return InvioPendente(
            tenant_id,
            MessaggioEmail(
                email,
                "HomeCare Management: secondo fattore reimpostato",
                f"Il secondo fattore (TOTP) dell'utente «{username}» è stato reimpostato da un responsabile "
                "della tua azienda. Al prossimo accesso potrai configurarne uno nuovo.\n\n"
                "Se non te lo aspettavi, contatta subito la Direzione.",
                "avviso",
            ),
        )
