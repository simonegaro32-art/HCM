"""Gestore piattaforma: attivazione e disattivazione delle aziende (W-CFG-001, W-CFG-009; DEC-55..DEC-61).

Il gestore piattaforma (GP) e un'identita SEPARATA da ogni azienda e dalla Direzione (HCM-07 r.91, HCM-04
SEC-POL-001, DEC-55): tabelle `platform_*` senza `tenant_id`, login proprio sotto `/api/v1/platform/auth/`
con TOTP obbligatorio, sessioni proprie, un ruolo di database proprio (`hcm_platform`, NOBYPASSRLS, minimi
privilegi, migrazione 0025) e un registro di audit proprio. Il GP e la Direzione sono persone diverse.

Separazione dei titoli: il ticket del GP ha un prefisso (`gp1`) e una chiave derivata DIVERSI da quelli del
ticket d'azienda (`v1`, `ticket.TicketHMAC`): un ticket del GP non vale su `/api/v1/tenants/...`, `/me`, le
sedi, gli eventi o `/ws` (il verificatore d'azienda lo rifiuta alla prima verifica di forma) e un ticket
d'azienda non vale su `/api/v1/platform/...` (qui vale solo `gp1`, poi la sessione si rilegge dal database).
Il ticket porta solo (sessione, identita, revisione): stato e validita si rileggono a ogni richiesta.
Rotte e token viaggiano con `Authorization: Bearer` (nessun cookie: nessuna superficie CSRF).

Eccezione nominata di provisioning (DEC-56): `crea_azienda` e l'UNICO punto in cui il GP imposta il contesto
RLS, e solo sull'id appena generato dal server, nella transazione di `POST /api/v1/platform/tenants`, per i
soli inserimenti iniziali (sede, prima Direzione, ambito, credenziale temporanea, eventi). Il ruolo di
database non ha SELECT su nessuna di quelle tabelle: il GP non legge mai dati delle aziende (PER-003).

La password temporanea della prima Direzione (DEC-53, DEC-57) esce UNA sola volta nella risposta: il server
non la conserva in chiaro, non la scrive in log, audit o errori e non genera PDF. Il GP puo rigenerarla solo
finche l'account e in attesa e mai entrato (DEC-59, funzione `piattaforma_rigenera_credenziale`).

Disattivazione e riattivazione (W-CFG-009, DEC-61): `POST /api/v1/platform/tenants/{id}/activation` agisce
SOLO sul registro `tenant` (UPDATE della colonna `status`, l'unica concessa) e sul registro degli eventi di
stato; il trigger del database avanza `access_revision` e l'istante, scrive l'evento nell'audit di sicurezza
dell'azienda (`actor_kind = 'piattaforma'`, senza l'identita del GP: nessun contesto RLS impostato da qui) e
tutto avviene in una transazione. Concorrenza: riga bloccata (FOR UPDATE) e `If-Match` = `access_revision`;
versione vecchia o nessun cambio: 409 uniforme. Conferma esplicita: il codice dell'azienda riscritto. Gli
effetti (sessioni, titoli offline, job, link, WebSocket) li applicano i moduli interessati leggendo lo stato e
la revisione dell'azienda; dopo il commit, `dopo_cambio_stato` chiude i WebSocket e svuota le cache.

Primo GP: da riga di comando (`python -m hcm_backend.piattaforma crea-gestore`), password letta da
terminale (getpass) o da stdin, mai come argomento, mai in log; il TOTP si configura nello stesso passo.
La riga di comando gira col ruolo proprietario/migrator (`HCM_DATABASE_URL_MIGRATOR`, come le altre
operazioni amministrative), NON col ruolo `hcm_platform` del servizio API: questo non ha alcun INSERT su
identita, credenziale e TOTP. Senza terminale il comando rifiuta, salvo `--senza-conferma-totp` esplicito
(nessun codice di conferma dell'app: l'URI si stampa senza prova che sia stato registrato).
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import getpass
import hashlib
import hmac
import json
import math
import os
import secrets
import sys
import unicodedata
import uuid
import zoneinfo
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, get_args

from fastapi import APIRouter, Depends, Header, HTTPException, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.routing import APIRoute
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, autenticazione, contesto, db, errori, osservabilita, password, totp
from hcm_backend.ticket import derivata

# --- Costanti ------------------------------------------------------------------------------------

VALIDITA_TICKET = timedelta(minutes=15)
VALIDITA_SFIDA = timedelta(minutes=5)
VALIDITA_SESSIONE = timedelta(hours=8)  # scadenza assoluta della sessione del GP
_PREFISSO_TICKET = "gp1"  # diverso da `v1` del ticket d'azienda
_PREFISSO_SFIDA = "gs1"
_SKEW = timedelta(seconds=30)
# Il segreto TOTP del GP e legato a questi riferimenti (dati associati AES-GCM): nessuna azienda reale.
RIFERIMENTO_TOTP = uuid.UUID("00000000-0000-0000-0000-0000000000a9")
_CODICE_AZIENDA = autenticazione.normalizza_codice
_CODICE_SEDE = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"

A_LOGIN = "platform.login"
A_TOTP = "platform.totp_verify"
A_RINNOVO = "platform.refresh"
A_LOGOUT = "platform.logout"
A_ATTIVA = "platform.tenant_provision"
A_ELENCO = "platform.tenant_list"
A_CREDENZIALI = "platform.credential_regenerate"
A_DISATTIVA = "platform.tenant_deactivate"
A_RIATTIVA = "platform.tenant_reactivate"
OP_STATO = "platform_tenants_activation"
A_STATO_NON_VALIDO = "platform.tenant_status_change"  # richiesta di cambio stato respinta prima del corpo
A_SICUREZZA_ATTIVAZIONE = "platform.tenant_provisioned"  # evento nel registro dell'azienda (DEC-56)
MOTIVO_ATTIVAZIONE = "attivazione_piattaforma"

# Limiti dei tentativi (come il login d'azienda, DEC-35).
TENTATIVI_LIBERI = autenticazione.TENTATIVI_LIBERI
ORIGINE_MASSIMO = autenticazione.ORIGINE_MASSIMO
ORIGINE_FINESTRA = autenticazione.ORIGINE_FINESTRA
DECADIMENTO = autenticazione.DECADIMENTO

Orologio = Callable[[], datetime]


class ConfigurazionePiattaforma(RuntimeError):
    """Chiave non disponibile per decifrare il TOTP del GP: errore di configurazione, mai di input."""


class CredenzialiGp(account.NonAutenticato):
    """401 uniforme (stessa voce del login d'azienda): il `motivo` serve solo all'audit."""

    voce = errori.CREDENZIALI_NON_VALIDE


class ConflittoAttivazione(account.ConflittoRisorsa):
    """409 uniforme: codice azienda gia in uso o credenziale non rigenerabile; mai il valore ricevuto."""


# --- Titoli: ticket, sfida e refresh del GP --------------------------------------------------------


def _b64(dati: bytes) -> str:
    return base64.urlsafe_b64encode(dati).rstrip(b"=").decode()


def _unb64(testo: str) -> bytes:
    return base64.urlsafe_b64decode(testo + "=" * (-len(testo) % 4))


@dataclass(frozen=True)
class TitoloGp:
    """Contenuto verificato (solo firma e scadenza) di un ticket del GP."""

    sessione_id: uuid.UUID
    identita_id: uuid.UUID
    revisione: int


@dataclass(frozen=True)
class SessioneGp:
    """Identita del GP riletta dal database per la richiesta corrente."""

    sessione_id: uuid.UUID
    identita_id: uuid.UUID


class TitoliPiattaforma:
    """Emette e verifica ticket e sfide del GP con chiavi derivate DIVERSE da quelle del ticket d'azienda."""

    def __init__(self, segreto: str, precedenti: tuple[str, ...], orologio: Orologio) -> None:
        for v in (segreto, *precedenti):
            if len(v.encode()) < 32:
                raise ValueError("chiave del ticket sotto i 32 byte")
        self._ticket = [derivata(v, "ticket-piattaforma") for v in (segreto, *precedenti)]
        self._sfida = [derivata(v, "sfida-piattaforma") for v in (segreto, *precedenti)]
        self.chiave_refresh = derivata(segreto, "refresh-piattaforma")
        self.chiave_limiti = derivata(segreto, "limiti-piattaforma")
        self._orologio = orologio

    @staticmethod
    def _mac(chiave: bytes, prefisso: str, payload: str) -> bytes:
        return hmac.new(chiave, f"{prefisso}.{payload}".encode(), hashlib.sha256).digest()

    def _firma(self, chiavi: list[bytes], prefisso: str, corpo: dict[str, Any]) -> str:
        payload = _b64(json.dumps(corpo, separators=(",", ":")).encode())
        return f"{prefisso}.{payload}.{_b64(self._mac(chiavi[0], prefisso, payload))}"

    def _leggi(self, chiavi: list[bytes], prefisso: str, valore: str) -> dict[str, Any] | None:
        try:
            pre, payload, firma = valore.split(".")
            if pre != prefisso or len(valore) > 512:
                return None
            atteso = _unb64(firma)
            if not any(hmac.compare_digest(self._mac(k, prefisso, payload), atteso) for k in chiavi):
                return None
            corpo = json.loads(_unb64(payload))
            adesso = self._orologio()
            if not isinstance(corpo, dict) or int(corpo["e"]) <= int(adesso.timestamp()):
                return None
            if datetime.fromtimestamp(int(corpo["i"]), UTC) > adesso + _SKEW:
                return None
            return corpo
        except (ValueError, KeyError, TypeError, OverflowError):
            return None

    def emetti_ticket(
        self, sessione_id: uuid.UUID, identita_id: uuid.UUID, revisione: int
    ) -> tuple[str, datetime]:
        adesso = self._orologio()
        scade = adesso + VALIDITA_TICKET
        corpo = {
            "s": sessione_id.hex,
            "g": str(identita_id),
            "r": revisione,
            "i": int(adesso.timestamp()),
            "e": int(scade.timestamp()),
        }
        return self._firma(self._ticket, _PREFISSO_TICKET, corpo), scade

    def verifica_ticket(self, valore: str) -> TitoloGp | None:
        corpo = self._leggi(self._ticket, _PREFISSO_TICKET, valore)
        if corpo is None:
            return None
        try:
            if int(corpo["e"]) - int(corpo["i"]) > VALIDITA_TICKET.total_seconds():
                return None
            return TitoloGp(uuid.UUID(hex=str(corpo["s"])), uuid.UUID(str(corpo["g"])), int(corpo["r"]))
        except (ValueError, KeyError, TypeError):
            return None

    def emetti_sfida(self, identita_id: uuid.UUID, revisione: int) -> tuple[str, datetime]:
        adesso = self._orologio()
        scade = adesso + VALIDITA_SFIDA
        corpo = {
            "g": str(identita_id),
            "r": revisione,
            "i": int(adesso.timestamp()),
            "e": int(scade.timestamp()),
        }
        return self._firma(self._sfida, _PREFISSO_SFIDA, corpo), scade

    def leggi_sfida(self, valore: str) -> tuple[uuid.UUID, int] | None:
        corpo = self._leggi(self._sfida, _PREFISSO_SFIDA, valore)
        if corpo is None:
            return None
        try:
            return uuid.UUID(str(corpo["g"])), int(corpo["r"])
        except (ValueError, KeyError, TypeError):
            return None

    def nuovo_refresh(self, sessione_id: uuid.UUID) -> tuple[str, bytes]:
        """(token da mostrare una volta, digest da salvare). Il token e `<sessione>.<casuale>`."""
        token = f"{sessione_id.hex}.{secrets.token_urlsafe(32)}"
        return token, self.digest_refresh(token)

    def digest_refresh(self, token: str) -> bytes:
        return hmac.new(self.chiave_refresh, token.encode(), hashlib.sha256).digest()

    @staticmethod
    def sessione_del_refresh(token: str) -> uuid.UUID | None:
        try:
            testa, coda = token.split(".")
            if len(token) > 128 or not coda:
                return None
            return uuid.UUID(hex=testa)
        except ValueError:
            return None


# --- Modelli ---------------------------------------------------------------------------------------


class _Richiesta(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RichiestaLoginGp(_Richiesta):
    username: str = Field(max_length=128)
    password: str = Field(max_length=password.LUNGHEZZA_MASSIMA)


class RichiestaTotpGp(_Richiesta):
    challenge: str = Field(max_length=512)
    code: str = Field(max_length=16)


class RichiestaRefreshGp(_Richiesta):
    refresh_token: str = Field(max_length=128)


class SfidaPubblica(BaseModel):
    """Esito del primo passo: la sfida `totp_required` (il secondo fattore e sempre obbligatorio)."""

    status: Literal["totp_required"]
    challenge: str
    challenge_expires_at: datetime


class SessioneGpPubblica(BaseModel):
    """Sessione del GP: ticket breve e refresh (mostrato una sola volta; ruota a ogni rinnovo)."""

    ticket: str
    ticket_expires_at: datetime
    refresh_token: str
    session_expires_at: datetime
    display_name: str


class RichiestaSedeIniziale(_Richiesta):
    code: str = Field(min_length=1, max_length=32, pattern=_CODICE_SEDE)
    name: str = Field(min_length=1, max_length=120)
    timezone: str = Field(min_length=1, max_length=64)

    @field_validator("name")
    @classmethod
    def _nome(cls, v: str) -> str:
        return _nome_pulito(v)

    @field_validator("timezone")
    @classmethod
    def _fuso(cls, v: str) -> str:
        try:
            zoneinfo.ZoneInfo(v)
        except Exception:  # nome inesistente o fuori forma: stesso rifiuto, mai il valore
            raise ValueError("fuso orario non valido") from None
        return v


class RichiestaDirezioneIniziale(_Richiesta):
    username: str = Field(max_length=128)
    display_name: str = Field(min_length=1, max_length=120)

    @field_validator("username")
    @classmethod
    def _username(cls, v: str) -> str:
        return account.normalizza_username(v)

    @field_validator("display_name")
    @classmethod
    def _nome(cls, v: str) -> str:
        return _nome_pulito(v)


MotivoDisattivazione = Literal[
    "richiesta_cliente",
    "fine_rapporto",
    "sospetta_compromissione",
    "inadempimento_contrattuale",
    "altro_motivo_documentato",
]
MotivoRiattivazione = Literal[
    "richiesta_cliente", "rapporto_ripreso", "compromissione_risolta", "disattivazione_errata"
]
# Elenchi chiusi e provvisori (come i CHECK della migrazione 0026), da confermare col titolare.
_MOTIVI_DISATTIVAZIONE = frozenset(get_args(MotivoDisattivazione))
_MOTIVI_RIATTIVAZIONE = frozenset(get_args(MotivoRiattivazione))


class RichiestaStatoAzienda(_Richiesta):
    """Corpo di `POST /api/v1/platform/tenants/{id}/activation`: lo stato voluto, il motivo (elenco chiuso,
    diverso per disattivare e per riattivare) e la conferma esplicita (il codice dell'azienda riscritto)."""

    active: bool
    reason_code: MotivoDisattivazione | MotivoRiattivazione
    confirm_code: str = Field(min_length=1, max_length=128)

    @model_validator(mode="after")
    def _motivo_coerente(self) -> RichiestaStatoAzienda:
        ammessi = _MOTIVI_RIATTIVAZIONE if self.active else _MOTIVI_DISATTIVAZIONE
        if self.reason_code not in ammessi:
            raise ValueError("motivo non ammesso per questo stato")
        return self


class RichiestaAttivazione(_Richiesta):
    """Corpo di `POST /api/v1/platform/tenants`: nessun identificativo scelto dal client."""

    code: str = Field(max_length=128)
    name: str = Field(min_length=1, max_length=200)
    first_site: RichiestaSedeIniziale
    first_director: RichiestaDirezioneIniziale

    @field_validator("code")
    @classmethod
    def _codice(cls, v: str) -> str:
        normale = _CODICE_AZIENDA(v)
        if normale is None:
            raise ValueError("codice non ammesso")
        return normale

    @field_validator("name")
    @classmethod
    def _nome(cls, v: str) -> str:
        return _nome_pulito(v)


def _nome_pulito(v: str) -> str:
    normale = unicodedata.normalize("NFKC", v).strip()
    if not normale or any(unicodedata.category(c).startswith("C") for c in normale):
        raise ValueError("nome non ammesso")
    return normale


class AziendaMetadati(BaseModel):
    """Metadati minimi di un'azienda per il GP: nessun dato operativo, nessun conteggio, nessun account."""

    id: uuid.UUID
    code: str
    name: str
    status: Literal["attivo", "disattivato"]
    created_at: datetime
    # Versione per il controllo di concorrenza (`If-Match` della rotta di attivazione): `access_revision`.
    version: int


class ElencoAziende(BaseModel):
    items: list[AziendaMetadati]


class SedeAttivata(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    timezone: str


class CredenzialiIniziali(BaseModel):
    """Password temporanea (DEC-53): una sola volta, mai riletta; cambio obbligatorio al primo accesso."""

    temporary_password: str
    temp_expires_at: datetime


class DirezioneAttivata(CredenzialiIniziali):
    id: uuid.UUID
    username: str
    display_name: str


class AziendaAttivata(AziendaMetadati):
    first_site: SedeAttivata
    first_director: DirezioneAttivata


# --- SQL -------------------------------------------------------------------------------------------

_IDENTITA = text(
    "SELECT i.id, i.status, i.auth_revision, c.password_hash, t.identity_id IS NOT NULL "
    "FROM platform_identity i LEFT JOIN platform_credential c ON c.identity_id = i.id "
    "LEFT JOIN platform_totp t ON t.identity_id = i.id WHERE i.username_normalized = :u"
)
_IDENTITA_TOTP = text(
    "SELECT i.username_normalized, i.display_name, i.status, i.auth_revision, t.secret_cipher, "
    "t.key_version, t.last_accepted_counter FROM platform_identity i "
    "JOIN platform_totp t ON t.identity_id = i.id WHERE i.id = :g FOR UPDATE OF t"
)
_TOTP_CONSUMA = text(
    "UPDATE platform_totp SET last_accepted_counter = :c WHERE identity_id = :g "
    "AND (last_accepted_counter IS NULL OR last_accepted_counter < :c)"
)
_TOTP_RICIFRA = text("UPDATE platform_totp SET secret_cipher = :s, key_version = :v WHERE identity_id = :g")
_SESSIONE_NUOVA = text(
    "INSERT INTO platform_session (id, identity_id, auth_revision, refresh_digest, issued_at, rotated_at, "
    "absolute_expires_at) VALUES (:id, :g, :r, :d, :now, :now, :fine)"
)
_SESSIONE_LEGGI = text(
    "SELECT s.identity_id, s.auth_revision, s.refresh_digest, s.previous_digest, s.absolute_expires_at, "
    "s.revoked_at, i.status, i.auth_revision, i.display_name FROM platform_session s "
    "JOIN platform_identity i ON i.id = s.identity_id WHERE s.id = :id"
)
_SESSIONE_BLOCCA = text(
    "SELECT s.identity_id, s.auth_revision, s.refresh_digest, s.previous_digest, s.absolute_expires_at, "
    "s.revoked_at, i.status, i.auth_revision, i.display_name FROM platform_session s "
    "JOIN platform_identity i ON i.id = s.identity_id WHERE s.id = :id FOR UPDATE OF s"
)
_SESSIONE_RUOTA = text(
    "UPDATE platform_session SET previous_digest = refresh_digest, refresh_digest = :d, rotated_at = :now "
    "WHERE id = :id"
)
_SESSIONE_REVOCA = text("UPDATE platform_session SET revoked_at = :now WHERE id = :id AND revoked_at IS NULL")
_AUDIT = text(
    "INSERT INTO platform_audit_event (actor_ref, action_code, outcome, reason_code, target_type, "
    "target_ref, correlation_id) VALUES (:actor, :azione, :esito, :motivo, :tipo, :target, :cid)"
)
_THR_ASSICURA = text(
    "INSERT INTO platform_throttle (kind, key_digest, failures, window_start, updated_at) "
    "VALUES (:k, :d, 0, :now, :now) ON CONFLICT DO NOTHING"
)
_THR_BLOCCA = text(
    "SELECT failures, window_start, blocked_until, updated_at FROM platform_throttle "
    "WHERE kind = :k AND key_digest = :d FOR UPDATE"
)
_THR_SCRIVI = text(
    "UPDATE platform_throttle SET failures = :f, window_start = :w, blocked_until = :b, updated_at = :now "
    "WHERE kind = :k AND key_digest = :d"
)
_THR_AZZERA = text(
    "UPDATE platform_throttle SET failures = 0, blocked_until = NULL, updated_at = :now "
    "WHERE kind = 'identity' AND key_digest = :d"
)
_THR_RIMBORSA = text(
    "UPDATE platform_throttle SET failures = GREATEST(failures - 1, 0), updated_at = :now "
    "WHERE kind = 'origin' AND key_digest = :d"
)
_AZIENDA_INSERISCI = text("INSERT INTO tenant (id, code, name) VALUES (:t, :code, :name)")
_AZIENDA_CREATA = text("SELECT creato_il, access_revision FROM tenant WHERE id = :t")
_AZIENDE_ELENCO = text(
    "SELECT id, code, name, status, creato_il, access_revision FROM tenant ORDER BY creato_il, id"
)
# Disattivazione e riattivazione (W-CFG-009): riga bloccata, UPDATE della sola colonna `status` con revisione
# attesa (istante e revisione nuova li assegna il trigger del database), evento di stato (il trigger di
# audit scrive quello dell'azienda). Nessun contesto RLS impostato da questo modulo.
_STATO_LEGGI = text(
    "SELECT code, name, status, creato_il, access_revision FROM tenant WHERE id = :t FOR UPDATE"
)
_STATO_IMPOSTA = text(
    "UPDATE tenant SET status = :nuovo WHERE id = :t AND status = :da AND access_revision = :v "
    "RETURNING access_revision"
)
_STATO_EVENTO = text(
    "INSERT INTO tenant_status_event (tenant_ref, from_status, to_status, reason_code, actor_ref, "
    "correlation_id) VALUES (:t, :da, :nuovo, :motivo, :actor, :cid)"
)
_SEDE_INSERISCI = text(
    "INSERT INTO site (id, tenant_id, code, name, timezone) VALUES (:s, :t, :code, :name, :tz)"
)
_ACCOUNT_INSERISCI = text(
    "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code) "
    "VALUES (:a, :t, :u, :n, 'direzione')"  # stato `in_attesa`, autori e date: default della tabella
)
_AMBITO_INSERISCI = text(
    "INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_at, granted_by) "
    "VALUES (:t, :a, :s, :now, :a)"
)
_CRED_CREA = text(
    "INSERT INTO credential (tenant_id, account_id, password_hash, algorithm_params, must_change, "
    "temp_expires_at, changed_at) VALUES (:t, :a, :h, :alg, true, :scade, :now)"
)
_STATO_INSERISCI = text(
    "INSERT INTO account_status_event (tenant_id, account_id, from_status, to_status, reason_code, "
    "actor_account_id, recorded_at, correlation_id) "
    "VALUES (:t, :a, NULL, 'in_attesa', :motivo, :a, :now, :cid)"
)
_SICUREZZA_INSERISCI = text(
    "INSERT INTO security_audit_event (tenant_id, actor_kind, attore_verificato, action_code, outcome, "
    "object_code, target_type, target_ref, subject_account_ref, scope_site_id, correlation_id) "
    "VALUES (:t, 'piattaforma', true, :azione, 'consentito', 'piattaforma.attivazione', 'tenant', :t, :a, "
    ":s, :cid)"
)
_RIGENERA = text("SELECT piattaforma_rigenera_credenziale(:t, :h, :alg, :cid)")


def _secondi(durata: timedelta) -> int:
    return math.ceil(durata.total_seconds())


# --- Servizio --------------------------------------------------------------------------------------


class ServizioPiattaforma:
    """Login del GP, sessioni e attivazione delle aziende, tutto col ruolo `hcm_platform`."""

    def __init__(
        self,
        engine: AsyncEngine,
        cifratore: totp.Cifratore,
        titoli: TitoliPiattaforma,
        orologio: Orologio = account.adesso_utc,
    ) -> None:
        self.engine = engine
        self.cifratore = cifratore
        self.titoli = titoli
        self.orologio = orologio
        # Dopo il commit di un cambio di stato: `(azienda, attiva)`. Chiude i WebSocket e svuota le cache
        # dell'azienda (lo imposta `main`). Mai un errore verso il chiamante: lo stato e gia committato.
        self.dopo_cambio_stato: Callable[[uuid.UUID, bool], Awaitable[None]] | None = None

    # -- audit di piattaforma ----------------------------------------------------------------------

    @staticmethod
    async def _audit(
        conn: AsyncConnection,
        azione: str,
        esito: str,
        cid: str,
        *,
        actor: uuid.UUID | None = None,
        motivo: str | None = None,
        tipo: str | None = None,
        target: uuid.UUID | None = None,
    ) -> None:
        """Solo codici fissi e UUID opachi: mai username, password, codici o IP."""
        await conn.execute(
            _AUDIT,
            {
                "actor": actor,
                "azione": azione,
                "esito": esito,
                "motivo": motivo,
                "tipo": tipo,
                "target": target,
                "cid": cid if osservabilita.id_valido(cid) == cid else osservabilita.nuovo_id(),
            },
        )

    async def _audit_isolato(self, azione: str, esito: str, cid: str, **kw: Any) -> None:
        """Audit in una transazione propria, dopo un rifiuto: un errore del registro non cambia l'esito."""
        try:
            async with self.engine.begin() as conn:
                await self._audit(conn, azione, esito, cid, **kw)
        except Exception as exc:
            osservabilita.log().error("platform.audit_fallito", errore=exc.__class__.__name__)

    # -- limiti di tentativi (come il login d'azienda, senza azienda) -------------------------------

    def _chiave(self, genere: str, valore: str) -> bytes:
        return hmac.new(self.titoli.chiave_limiti, f"{genere}:{valore}".encode(), hashlib.sha256).digest()

    async def _prenota(self, conn: AsyncConnection, ki: bytes, ko: bytes, adesso: datetime) -> int | None:
        """None = via libera (contatori aumentati); altrimenti i secondi di attesa (nulla cambia)."""
        stato: dict[str, tuple[int, datetime, datetime | None, datetime]] = {}
        for genere, chiave in (("identity", ki), ("origin", ko)):
            p = {"k": genere, "d": chiave, "now": adesso}
            await conn.execute(_THR_ASSICURA, p)
            r = (await conn.execute(_THR_BLOCCA, p)).one()
            stato[genere] = (int(r[0]), r[1], r[2], r[3])
        f_i, w_i, blocco_i, agg_i = stato["identity"]
        f_o, w_o, _, _ = stato["origin"]
        if adesso - agg_i > DECADIMENTO and (blocco_i is None or blocco_i <= adesso):
            f_i, blocco_i = 0, None
        if adesso >= w_o + ORIGINE_FINESTRA:
            f_o, w_o = 0, adesso
        attese: list[int] = []
        if blocco_i is not None and blocco_i > adesso:
            attese.append(_secondi(blocco_i - adesso))
        if f_o >= ORIGINE_MASSIMO:
            attese.append(_secondi(w_o + ORIGINE_FINESTRA - adesso))
        if attese:
            return max(attese)
        f_i += 1
        attesa = autenticazione.ritardo(f_i)
        blocco = adesso + timedelta(seconds=attesa) if attesa else None
        await conn.execute(
            _THR_SCRIVI, {"k": "identity", "d": ki, "f": f_i, "w": w_i, "b": blocco, "now": adesso}
        )
        await conn.execute(
            _THR_SCRIVI, {"k": "origin", "d": ko, "f": f_o + 1, "w": w_o, "b": None, "now": adesso}
        )
        return None

    @staticmethod
    async def _completa_limiti(conn: AsyncConnection, ki: bytes, ko: bytes, adesso: datetime) -> None:
        await conn.execute(_THR_AZZERA, {"d": ki, "now": adesso})
        await conn.execute(_THR_RIMBORSA, {"d": ko, "now": adesso})

    # -- accesso -----------------------------------------------------------------------------------

    async def accedi(self, username: str, password_chiara: str, origine: str, cid: str) -> SfidaPubblica:
        """Primo passo: username e password. Esito: la sfida TOTP. Ogni rifiuto e lo stesso 401."""
        adesso = self.orologio()
        ki = self._chiave("identity", autenticazione.chiave_username(username))
        ko = self._chiave("origin", origine[:64] or "-")
        riga: Any = None
        async with self.engine.begin() as conn:
            attesa = await self._prenota(conn, ki, ko, adesso)
            if attesa is None:
                try:
                    cercato = account.normalizza_username(username)
                except ValueError:
                    cercato = ""
                if cercato:
                    riga = (await conn.execute(_IDENTITA, {"u": cercato})).one_or_none()
        if attesa is not None:
            await self._audit_isolato(A_LOGIN, "negato", cid, motivo="troppi_tentativi")
            raise autenticazione.TroppiTentativi(attesa)
        attiva = riga is not None and riga[1] == "attivo" and riga[3] is not None
        hash_da_verificare = riga[3] if attiva else autenticazione.hash_fittizio()
        esatta = await asyncio.to_thread(password.verifica, hash_da_verificare, password_chiara)
        motivo = ""
        if not (attiva and esatta):
            motivo = "credenziali_non_valide"
        elif not riga[4]:
            motivo = "totp_non_configurato"  # il secondo fattore e obbligatorio
        if motivo:
            await self._audit_isolato(
                A_LOGIN, "negato", cid, motivo=motivo, actor=riga[0] if riga is not None and attiva else None
            )
            raise CredenzialiGp(motivo)
        sfida, scade = self.titoli.emetti_sfida(riga[0], int(riga[2]))
        return SfidaPubblica(status="totp_required", challenge=sfida, challenge_expires_at=scade)

    async def verifica_totp(self, sfida: str, codice: str, origine: str, cid: str) -> SessioneGpPubblica:
        """Secondo passo: codice TOTP. Una transazione (prenota, controlla, consuma, apre la sessione)."""
        adesso = self.orologio()
        letta = self.titoli.leggi_sfida(sfida)
        if letta is None:
            await self._audit_isolato(A_TOTP, "negato", cid, motivo="sfida_non_valida")
            raise CredenzialiGp("sfida_non_valida")
        identita_id, revisione = letta
        esito: SessioneGpPubblica | None = None
        motivo, attesa = "sfida_non_valida", None
        r: Any = None
        async with self.engine.begin() as conn:
            r = (await conn.execute(_IDENTITA_TOTP, {"g": identita_id})).one_or_none()
            if r is not None:
                ki = self._chiave("identity", str(r[0]))
                ko = self._chiave("origin", origine[:64] or "-")
                attesa = await self._prenota(conn, ki, ko, adesso)
                if attesa is None:
                    motivo = await self._controlla_codice(conn, identita_id, revisione, r, codice, adesso)
                    if not motivo:
                        await self._completa_limiti(conn, ki, ko, adesso)
                        esito = await self._apri_sessione(conn, identita_id, int(r[3]), str(r[1]), adesso)
                        await self._audit(conn, A_TOTP, "consentito", cid, actor=identita_id, tipo="sessione")
        if attesa is not None:
            await self._audit_isolato(A_TOTP, "negato", cid, motivo="troppi_tentativi", actor=identita_id)
            raise autenticazione.TroppiTentativi(attesa)
        if esito is None:
            await self._audit_isolato(
                A_TOTP, "negato", cid, motivo=motivo, actor=identita_id if r is not None else None
            )
            raise CredenzialiGp(motivo)
        return esito

    async def _controlla_codice(
        self,
        conn: AsyncConnection,
        identita_id: uuid.UUID,
        revisione: int,
        riga: Any,
        codice: str,
        adesso: datetime,
    ) -> str:
        """Stringa vuota se il codice vale (contatore consumato in modo atomico), altrimenti il motivo."""
        if riga[2] != "attivo" or int(riga[3]) != revisione:
            return "sfida_non_valida"
        try:
            segreto = self.cifratore.decifra(bytes(riga[4]), str(riga[5]), RIFERIMENTO_TOTP, identita_id)
        except totp.ChiaveNonDisponibile:
            osservabilita.log().error("platform.totp_chiave_non_disponibile")
            return "chiave_non_disponibile"
        contatore = totp.verifica(segreto, codice, adesso, riga[6])
        if contatore is None:
            return "codice_errato"
        if (await conn.execute(_TOTP_CONSUMA, {"c": contatore, "g": identita_id})).rowcount != 1:
            return "codice_riusato"
        if self.cifratore.da_ricifrare(str(riga[5])):
            nuovo = self.cifratore.cifra(segreto, RIFERIMENTO_TOTP, identita_id)
            await conn.execute(_TOTP_RICIFRA, {"s": nuovo, "v": self.cifratore.versione, "g": identita_id})
        return ""

    async def _apri_sessione(
        self, conn: AsyncConnection, identita_id: uuid.UUID, revisione: int, nome: str, adesso: datetime
    ) -> SessioneGpPubblica:
        sid = uuid.uuid4()
        refresh, digest = self.titoli.nuovo_refresh(sid)
        fine = adesso + VALIDITA_SESSIONE
        await conn.execute(
            _SESSIONE_NUOVA,
            {"id": sid, "g": identita_id, "r": revisione, "d": digest, "now": adesso, "fine": fine},
        )
        ticket, scade = self.titoli.emetti_ticket(sid, identita_id, revisione)
        return SessioneGpPubblica(
            ticket=ticket,
            ticket_expires_at=scade,
            refresh_token=refresh,
            session_expires_at=fine,
            display_name=nome,
        )

    async def rinnova(self, refresh_token: str, cid: str) -> SessioneGpPubblica:
        """Rinnovo con rotazione. Il riuso di un refresh gia ruotato revoca la sessione (furto presunto)."""
        sid = self.titoli.sessione_del_refresh(refresh_token)
        if sid is None:
            raise CredenzialiGp("refresh_non_valido")
        adesso = self.orologio()
        digest = self.titoli.digest_refresh(refresh_token)
        esito: SessioneGpPubblica | None = None
        motivo = "refresh_non_valido"
        async with self.engine.begin() as conn:
            r = (await conn.execute(_SESSIONE_BLOCCA, {"id": sid})).one_or_none()
            if (
                r is not None
                and r[5] is None
                and r[4] > adesso
                and r[6] == "attivo"
                and int(r[1]) == int(r[7])
            ):
                if hmac.compare_digest(bytes(r[2]), digest):
                    nuovo, nuovo_digest = self.titoli.nuovo_refresh(sid)
                    await conn.execute(_SESSIONE_RUOTA, {"d": nuovo_digest, "now": adesso, "id": sid})
                    ticket, scade = self.titoli.emetti_ticket(sid, r[0], int(r[1]))
                    esito = SessioneGpPubblica(
                        ticket=ticket,
                        ticket_expires_at=scade,
                        refresh_token=nuovo,
                        session_expires_at=r[4],
                        display_name=str(r[8]),
                    )
                    await self._audit(
                        conn, A_RINNOVO, "consentito", cid, actor=r[0], tipo="sessione", target=sid
                    )
                # Solo il refresh IMMEDIATAMENTE precedente revoca la sessione (furto presunto). Uno piu
                # vecchio si rifiuta senza revoca: il token non e autenticato prima del confronto (la testa
                # e l'id di sessione) e revocare darebbe a chi conosce l'id il modo di chiudere la sessione
                # altrui. Limite accettato (record W-CFG-001).
                elif r[3] is not None and hmac.compare_digest(bytes(r[3]), digest):
                    await conn.execute(_SESSIONE_REVOCA, {"now": adesso, "id": sid})
                    motivo = "refresh_riusato"
        if esito is None:
            await self._audit_isolato(A_RINNOVO, "negato", cid, motivo=motivo)
            raise CredenzialiGp(motivo)
        return esito

    async def esci(self, sessione_id: uuid.UUID, identita_id: uuid.UUID, cid: str) -> None:
        async with self.engine.begin() as conn:
            await conn.execute(_SESSIONE_REVOCA, {"now": self.orologio(), "id": sessione_id})
            await self._audit(
                conn, A_LOGOUT, "consentito", cid, actor=identita_id, tipo="sessione", target=sessione_id
            )

    async def identifica(self, ticket: str) -> SessioneGp | None:
        """Il ticket (firma e scadenza) E la sessione nel database: non revocata, non scaduta, identita attiva
        e con la stessa revisione. Qualunque difetto: None (401 uniforme)."""
        titolo = self.titoli.verifica_ticket(ticket)
        if titolo is None:
            return None
        async with self.engine.connect() as conn:
            r = (await conn.execute(_SESSIONE_LEGGI, {"id": titolo.sessione_id})).one_or_none()
        if (
            r is None
            or r[0] != titolo.identita_id
            or r[5] is not None
            or r[4] <= self.orologio()
            or r[6] != "attivo"
            or int(r[1]) != titolo.revisione
            or int(r[7]) != titolo.revisione
        ):
            return None
        return SessioneGp(titolo.sessione_id, titolo.identita_id)

    # -- attivazione delle aziende -------------------------------------------------------------------

    async def elenca(self, gp: SessioneGp, cid: str) -> ElencoAziende:
        async with self.engine.begin() as conn:
            righe = (await conn.execute(_AZIENDE_ELENCO)).all()
            await self._audit(conn, A_ELENCO, "consentito", cid, actor=gp.identita_id)
        return ElencoAziende(
            items=[
                AziendaMetadati(
                    id=r[0], code=r[1], name=r[2], status=r[3], created_at=r[4], version=int(r[5])
                )
                for r in righe
            ]
        )

    async def crea_azienda(self, gp: SessioneGp, dati: RichiestaAttivazione, cid: str) -> AziendaAttivata:
        """Provisioning atomico (DEC-56): azienda, prima sede, prima Direzione in attesa con ambito,
        credenziale temporanea, evento di stato e audit (di piattaforma e dell'azienda) in UNA transazione.
        Qualunque errore la annulla per intero. Il codice duplicato e un 409 uniforme."""
        in_chiaro = account.genera_password_temporanea()
        hash_password = await asyncio.to_thread(password.calcola_hash_temporanea, in_chiaro)
        adesso = self.orologio()
        scade = adesso + account.VALIDITA_PASSWORD_TEMPORANEA
        tenant_id, sede_id, direzione_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        p = {"t": tenant_id, "a": direzione_id, "s": sede_id, "now": adesso, "cid": cid}
        try:
            async with self.engine.begin() as conn:
                await conn.execute(_AZIENDA_INSERISCI, {"t": tenant_id, "code": dati.code, "name": dati.name})
                # DEC-56: contesto RLS = l'id appena generato dal server, solo per questi inserimenti.
                await contesto.imposta(conn, tenant_id)
                await conn.execute(
                    _SEDE_INSERISCI,
                    {
                        "s": sede_id,
                        "t": tenant_id,
                        "code": dati.first_site.code,
                        "name": dati.first_site.name,
                        "tz": dati.first_site.timezone,
                    },
                )
                await conn.execute(
                    _ACCOUNT_INSERISCI,
                    {
                        **p,
                        "u": dati.first_director.username,
                        "n": dati.first_director.display_name,
                    },
                )
                await conn.execute(_AMBITO_INSERISCI, p)
                await conn.execute(
                    _CRED_CREA,
                    {
                        "t": tenant_id,
                        "a": direzione_id,
                        "h": hash_password,
                        "alg": account.parametri_algoritmo(hash_password),
                        "scade": scade,
                        "now": adesso,
                    },
                )
                await conn.execute(_STATO_INSERISCI, {**p, "motivo": MOTIVO_ATTIVAZIONE})
                await conn.execute(_SICUREZZA_INSERISCI, {**p, "azione": A_SICUREZZA_ATTIVAZIONE})
                await self._audit(
                    conn, A_ATTIVA, "consentito", cid, actor=gp.identita_id, tipo="tenant", target=tenant_id
                )
                creata, versione = (await conn.execute(_AZIENDA_CREATA, {"t": tenant_id})).one()
        except IntegrityError as exc:
            vincolo = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if vincolo in ("tenant_code_key", "tenant_code_lower_key"):
                await self._audit_isolato(
                    A_ATTIVA, "negato", cid, actor=gp.identita_id, motivo="codice_duplicato"
                )
                raise ConflittoAttivazione("codice_duplicato") from None  # mai il codice nel messaggio
            await self._audit_isolato(A_ATTIVA, "negato", cid, actor=gp.identita_id, motivo="errore")
            raise
        except Exception:
            await self._audit_isolato(A_ATTIVA, "negato", cid, actor=gp.identita_id, motivo="errore")
            raise
        return AziendaAttivata(
            id=tenant_id,
            code=dati.code,
            name=dati.name,
            status="attivo",
            created_at=creata,
            version=int(versione),
            first_site=SedeAttivata(
                id=sede_id,
                code=dati.first_site.code,
                name=dati.first_site.name,
                timezone=dati.first_site.timezone,
            ),
            first_director=DirezioneAttivata(
                id=direzione_id,
                username=dati.first_director.username,
                display_name=dati.first_director.display_name,
                temporary_password=in_chiaro,
                temp_expires_at=scade,
            ),
        )

    async def imposta_stato(
        self, gp: SessioneGp, id_azienda: uuid.UUID, dati: RichiestaStatoAzienda, versione: int, cid: str
    ) -> AziendaMetadati:
        """Disattiva o riattiva un'azienda (REQ-CFG-009, DEC-61) in UNA transazione: riga bloccata, conferma
        (codice riscritto), controllo della versione, nuovo stato, evento di stato (il database scrive anche
        l'evento di sicurezza dell'azienda, senza l'identita del GP) e audit di piattaforma.

        404 se l'azienda non esiste; 422 se la conferma non coincide; 409 uniforme se lo stato non cambierebbe
        o la versione e vecchia. Ogni rifiuto ha il suo audit di piattaforma (in una transazione a parte, solo
        codici). Finestra TOCTOU: nessuna fra lettura e scrittura (riga bloccata); gli effetti sugli altri
        moduli valgono dalla richiesta successiva al commit.
        """
        nuovo = "attivo" if dati.active else "disattivato"
        azione = A_RIATTIVA if dati.active else A_DISATTIVA
        rifiuto: account.ErroreAccount | None = None
        motivo_rifiuto = ""
        esito: AziendaMetadati | None = None
        async with self.engine.begin() as conn:
            riga = (await conn.execute(_STATO_LEGGI, {"t": id_azienda})).one_or_none()
            if riga is None:
                rifiuto, motivo_rifiuto = account.NonTrovato("azienda_non_trovata"), "azienda_non_trovata"
            elif _CODICE_AZIENDA(dati.confirm_code) != str(riga[0]).lower():
                rifiuto = account.RichiestaNonValida("conferma_non_valida", campo="confirm_code")
                motivo_rifiuto = "conferma_non_valida"
            elif riga[2] == nuovo:
                rifiuto, motivo_rifiuto = ConflittoAttivazione("nessun_cambio"), "nessun_cambio"
            elif int(riga[4]) != versione:
                rifiuto, motivo_rifiuto = ConflittoAttivazione("versione_diversa"), "versione_diversa"
            else:
                nuova = (
                    await conn.execute(
                        _STATO_IMPOSTA, {"t": id_azienda, "nuovo": nuovo, "da": riga[2], "v": versione}
                    )
                ).scalar_one()
                await conn.execute(
                    _STATO_EVENTO,
                    {
                        "t": id_azienda,
                        "da": riga[2],
                        "nuovo": nuovo,
                        "motivo": dati.reason_code,
                        "actor": gp.identita_id,
                        "cid": cid if osservabilita.id_valido(cid) == cid else osservabilita.nuovo_id(),
                    },
                )
                await self._audit(
                    conn,
                    azione,
                    "consentito",
                    cid,
                    actor=gp.identita_id,
                    motivo=dati.reason_code,
                    tipo="tenant",
                    target=id_azienda,
                )
                esito = AziendaMetadati(
                    id=id_azienda,
                    code=riga[0],
                    name=riga[1],
                    status="attivo" if dati.active else "disattivato",
                    created_at=riga[3],
                    version=int(nuova),
                )
        if rifiuto is not None or esito is None:
            await self._audit_isolato(azione, "negato", cid, actor=gp.identita_id, motivo=motivo_rifiuto)
            raise rifiuto or ConflittoAttivazione("nessun_cambio")
        if self.dopo_cambio_stato is not None:
            try:
                await self.dopo_cambio_stato(id_azienda, dati.active)
            except Exception as exc:
                osservabilita.log().warning(
                    "platform.dopo_cambio_stato_fallito", errore=exc.__class__.__name__
                )
        return esito

    async def audit_rifiuto_stato(self, gp: SessioneGp, azione: str, motivo: str, cid: str) -> None:
        """Audit di piattaforma di un rifiuto della rotta di attivazione prima del servizio (If-Match mancante
        o illeggibile, richiesta non valida): solo codici, nessun bersaglio (il percorso non e verificato)."""
        await self._audit_isolato(azione, "negato", cid, actor=gp.identita_id, motivo=motivo)

    async def rigenera_credenziali(
        self, gp: SessioneGp, id_azienda: uuid.UUID, cid: str
    ) -> CredenzialiIniziali:
        """DEC-59: nuova password temporanea della prima Direzione, solo finche e in attesa e mai entrata.
        La regola, l'istante e la scadenza (72 ore) stanno nella funzione del database, che restituisce la
        scadenza o NULL; il 409 e uniforme per ogni motivo di rifiuto."""
        in_chiaro = account.genera_password_temporanea()
        hash_password = await asyncio.to_thread(password.calcola_hash_temporanea, in_chiaro)
        async with self.engine.begin() as conn:
            scade: datetime | None = (
                await conn.execute(
                    _RIGENERA,
                    {
                        "t": id_azienda,
                        "h": hash_password,
                        "alg": account.parametri_algoritmo(hash_password),
                        "cid": cid,
                    },
                )
            ).scalar_one()
            riuscita = scade is not None
            await self._audit(
                conn,
                A_CREDENZIALI,
                "consentito" if riuscita else "negato",
                cid,
                actor=gp.identita_id,
                motivo=None if riuscita else "non_rigenerabile",
                tipo="tenant",
                target=id_azienda if riuscita else None,
            )
        if scade is None:
            raise ConflittoAttivazione("non_rigenerabile")
        return CredenzialiIniziali(temporary_password=in_chiaro, temp_expires_at=scade)


# --- Rotte -----------------------------------------------------------------------------------------

_ERRORI_ACCESSO: dict[int | str, dict[str, Any]] = {
    401: {
        "model": errori.Problema,
        "description": "Credenziali, sfida o ticket non validi (risposta uniforme)",
    },
    422: {"model": errori.ProblemaValidazione, "description": "Richiesta non valida"},
    429: {
        "model": errori.Problema,
        "description": "Troppi tentativi",
        "headers": {"Retry-After": {"description": "Secondi di attesa", "schema": {"type": "integer"}}},
    },
    503: {"model": errori.Problema, "description": "Gestore piattaforma non configurato"},
}
_ERRORI_RISORSE: dict[int | str, dict[str, Any]] = {
    401: _ERRORI_ACCESSO[401],
    409: {
        "model": errori.Problema,
        "description": "Conflitto (codice gia in uso o credenziale non rigenerabile)",
    },
    422: _ERRORI_ACCESSO[422],
    503: _ERRORI_ACCESSO[503],
}
_ERRORI_STATO: dict[int | str, dict[str, Any]] = {
    **_ERRORI_RISORSE,
    404: {"model": errori.Problema, "description": "Azienda inesistente"},
    409: {
        "model": errori.Problema,
        "description": "Conflitto uniforme: nessun cambio di stato o versione (If-Match) non piu attuale",
    },
    428: {"model": errori.Problema, "description": "If-Match obbligatorio"},
}


def _origine(request: Request) -> str:
    return request.client.host if request.client else ""


def crea_router(servizio: ServizioPiattaforma | None) -> APIRouter:
    """Rotte `/api/v1/platform/*`. Senza servizio (database o chiavi non configurati) rispondono 503."""

    class RottaConAudit(APIRoute):
        """Sulla sola rotta di attivazione: una richiesta non valida (422, dopo l'identificazione del GP) ha
        il suo audit di piattaforma `negato`, come ogni altro rifiuto della rotta. Senza GP identificato
        (401) non c'e nulla da registrare. Un errore del registro non cambia l'esito."""

        def get_route_handler(self) -> Callable[[Request], Coroutine[Any, Any, Response]]:
            originale = super().get_route_handler()

            async def gestore(request: Request) -> Response:
                try:
                    return await originale(request)
                except RequestValidationError:
                    gp = getattr(request.state, "gp_verificato", None)
                    if servizio is not None and gp is not None and self.operation_id == OP_STATO:
                        await servizio.audit_rifiuto_stato(
                            gp, A_STATO_NON_VALIDO, "richiesta_non_valida", errori.correlation_id(request)
                        )
                    raise

            return gestore

    router = APIRouter(prefix="/api/v1/platform", tags=["platform"], route_class=RottaConAudit)

    def servizio_o_503() -> ServizioPiattaforma:
        if servizio is None:
            raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE)
        return servizio

    def cid_di(request: Request) -> str:
        return errori.correlation_id(request)

    async def identita_gp(request: Request) -> SessioneGp:
        """Solo `Authorization: Bearer <ticket del GP>`: nessun cookie, nessuna alternativa."""
        s = servizio_o_503()
        intestazione = request.headers.get("authorization", "")
        ticket = intestazione.removeprefix("Bearer ").strip() if intestazione.startswith("Bearer ") else ""
        gp = await s.identifica(ticket) if ticket else None
        if gp is None:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED)
        request.state.gp_verificato = gp  # per l'audit di una validazione fallita (rotta di attivazione)
        return gp

    gp_corrente = Depends(identita_gp)

    @router.post(
        "/auth/login",
        response_model=SfidaPubblica,
        operation_id="platform_auth_login",
        responses=_ERRORI_ACCESSO,
    )
    async def login(request: Request, dati: RichiestaLoginGp) -> SfidaPubblica:
        """Primo passo del GP: username e password; esito la sfida TOTP (obbligatorio). Ogni rifiuto e lo
        stesso 401; i tentativi sono limitati (429)."""
        return await servizio_o_503().accedi(dati.username, dati.password, _origine(request), cid_di(request))

    @router.post(
        "/auth/totp/verify",
        response_model=SessioneGpPubblica,
        operation_id="platform_auth_totp_verify",
        responses=_ERRORI_ACCESSO,
    )
    async def totp_verify(request: Request, dati: RichiestaTotpGp) -> SessioneGpPubblica:
        """Secondo passo: codice TOTP della sfida. Apre la sessione del GP (ticket di 15 minuti e refresh)."""
        return await servizio_o_503().verifica_totp(
            dati.challenge, dati.code, _origine(request), cid_di(request)
        )

    @router.post(
        "/auth/refresh",
        response_model=SessioneGpPubblica,
        operation_id="platform_auth_refresh",
        responses=_ERRORI_ACCESSO,
    )
    async def rinnovo(request: Request, dati: RichiestaRefreshGp) -> SessioneGpPubblica:
        """Rinnovo con rotazione del refresh; il riuso di un refresh gia ruotato revoca la sessione."""
        return await servizio_o_503().rinnova(dati.refresh_token, cid_di(request))

    @router.post(
        "/auth/logout",
        status_code=status.HTTP_204_NO_CONTENT,
        operation_id="platform_auth_logout",
        responses={401: _ERRORI_ACCESSO[401], 503: _ERRORI_ACCESSO[503]},
    )
    async def logout(request: Request, gp: SessioneGp = gp_corrente) -> Response:
        """Revoca la sessione corrente del GP."""
        await servizio_o_503().esci(gp.sessione_id, gp.identita_id, cid_di(request))
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    @router.post(
        "/tenants",
        status_code=status.HTTP_201_CREATED,
        response_model=AziendaAttivata,
        operation_id="platform_tenants_create",
        responses=_ERRORI_RISORSE,
    )
    async def attiva(
        request: Request, dati: RichiestaAttivazione, gp: SessioneGp = gp_corrente
    ) -> AziendaAttivata:
        """Attiva un'azienda (PER-001): azienda, prima sede e prima Direzione in attesa, in una transazione.
        La password temporanea della Direzione e nella risposta UNA sola volta (DEC-57)."""
        return await servizio_o_503().crea_azienda(gp, dati, cid_di(request))

    @router.get(
        "/tenants",
        response_model=ElencoAziende,
        operation_id="platform_tenants_list",
        responses={401: _ERRORI_ACCESSO[401], 503: _ERRORI_ACCESSO[503]},
    )
    async def elenco(request: Request, gp: SessioneGp = gp_corrente) -> ElencoAziende:
        """Metadati minimi delle aziende (id, codice, nome, stato, creazione): nessun dato operativo."""
        return await servizio_o_503().elenca(gp, cid_di(request))

    @router.post(
        "/tenants/{id}/initial-credentials",
        response_model=CredenzialiIniziali,
        operation_id="platform_tenants_initial_credentials",
        responses=_ERRORI_RISORSE,
    )
    async def rigenera(request: Request, id: uuid.UUID, gp: SessioneGp = gp_corrente) -> CredenzialiIniziali:
        """Rigenera la password temporanea della prima Direzione (DEC-59), solo finche e in attesa e mai
        entrata. Altrimenti 409 uniforme."""
        return await servizio_o_503().rigenera_credenziali(gp, id, cid_di(request))

    @router.post(
        "/tenants/{id}/activation",
        response_model=AziendaMetadati,
        operation_id=OP_STATO,
        responses=_ERRORI_STATO,
    )
    async def stato_azienda(
        request: Request,
        response: Response,
        id: uuid.UUID,
        dati: RichiestaStatoAzienda,
        if_match: str | None = Header(default=None),
        gp: SessioneGp = gp_corrente,
    ) -> AziendaMetadati:
        """Disattiva (`active: false`) o riattiva (`active: true`) un'azienda (REQ-CFG-009). Serve
        `If-Match` (la `version` dell'elenco), un motivo dell'elenco chiuso e la conferma (il codice
        dell'azienda riscritto). Le sessioni e i titoli offline emessi prima della disattivazione restano
        invalidi anche dopo la riattivazione (DEC-61). Nessun cambio o versione vecchia: 409 uniforme."""
        s = servizio_o_503()
        try:
            versione = account.versione_da_if_match(if_match)
        except account.ErroreAccount:  # 428: If-Match mancante o illeggibile, con il suo audit
            await s.audit_rifiuto_stato(
                gp, A_RIATTIVA if dati.active else A_DISATTIVA, "if_match_mancante", cid_di(request)
            )
            raise
        esito = await s.imposta_stato(gp, id, dati, versione, cid_di(request))
        response.headers["ETag"] = f'"{esito.version}"'
        return esito

    return router


# --- Riga di comando: primo gestore ------------------------------------------------------------------

_INSERISCI_IDENTITA = text(
    "INSERT INTO platform_identity (id, username_normalized, display_name) VALUES (:g, :u, :n)"
)
_INSERISCI_CREDENZIALE = text(
    "INSERT INTO platform_credential (identity_id, password_hash, algorithm_params) VALUES (:g, :h, :alg)"
)
_INSERISCI_TOTP = text(
    "INSERT INTO platform_totp (identity_id, secret_cipher, key_version) VALUES (:g, :s, :v)"
)
_CONTA_IDENTITA = text("SELECT count(*) FROM platform_identity")


class GestoreEsistente(RuntimeError):
    """Esiste gia un'identita di piattaforma: la riga di comando crea solo il primo."""


async def crea_primo_gestore(
    engine: AsyncEngine,
    username: str,
    display_name: str,
    password_chiara: str,
    segreto_totp: bytes,
    cifratore: totp.Cifratore,
) -> uuid.UUID:
    """Crea il primo GP (identita, credenziale Argon2id, TOTP cifrato) in una transazione. Rifiuta se esiste
    gia un'identita. Password e segreto vanno solo nel database (hash e cifrato), mai altrove."""
    nome = account.normalizza_username(username)
    password.valida_nuova(password_chiara, nome)
    hash_password = await asyncio.to_thread(password.calcola_hash, password_chiara)
    gp = uuid.uuid4()
    async with engine.begin() as conn:
        # serializza due avvii concorrenti: il secondo vede l'identita del primo e rifiuta
        await conn.execute(text("SELECT pg_advisory_xact_lock(hashtext('hcm.platform.primo_gestore'))"))
        if (await conn.execute(_CONTA_IDENTITA)).scalar_one():
            raise GestoreEsistente
        await conn.execute(_INSERISCI_IDENTITA, {"g": gp, "u": nome, "n": _nome_pulito(display_name)})
        await conn.execute(
            _INSERISCI_CREDENZIALE,
            {"g": gp, "h": hash_password, "alg": account.parametri_algoritmo(hash_password)},
        )
        await conn.execute(
            _INSERISCI_TOTP,
            {"g": gp, "s": cifratore.cifra(segreto_totp, RIFERIMENTO_TOTP, gp), "v": cifratore.versione},
        )
    return gp


def _leggi_password() -> str:
    """Dal terminale con getpass (due volte) o, senza terminale, dalla prima riga di stdin. Mai da argv."""
    if sys.stdin.isatty():
        prima = getpass.getpass("Password del gestore piattaforma: ")
        if getpass.getpass("Ripeti la password: ") != prima:
            raise SystemExit("le due password non coincidono")
        return prima
    return sys.stdin.readline().rstrip("\r\n")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m hcm_backend.piattaforma", description=__doc__)
    sub = parser.add_subparsers(dest="comando", required=True)
    crea = sub.add_parser("crea-gestore", help="crea il primo gestore piattaforma e ne configura il TOTP")
    crea.add_argument("--username", required=True)
    crea.add_argument("--nome", required=True, help="nome visualizzato")
    crea.add_argument(
        "--senza-conferma-totp",
        action="store_true",
        help="ammette l'esecuzione senza terminale: l'URI TOTP si stampa senza codice di conferma",
    )
    args = parser.parse_args(argv)
    dsn = os.environ.get("HCM_DATABASE_URL_MIGRATOR")
    chiave = os.environ.get("HCM_TOTP_CHIAVE")
    if not dsn or not chiave:
        print("servono HCM_DATABASE_URL_MIGRATOR e HCM_TOTP_CHIAVE nell'ambiente", file=sys.stderr)
        return 2
    interattivo = sys.stdin.isatty()
    if not interattivo and not args.senza_conferma_totp:
        print(
            "nessun terminale: il codice di conferma del TOTP non si puo chiedere. "
            "Usa un terminale oppure --senza-conferma-totp (esplicito).",
            file=sys.stderr,
        )
        return 2
    try:
        pw = _leggi_password()
        nome = account.normalizza_username(args.username)
        password.valida_nuova(pw, nome)
    except ValueError as exc:  # username o password rifiutati: solo il codice, mai il valore
        print(f"rifiutato: {getattr(exc, 'codice', 'username_non_ammesso')}", file=sys.stderr)
        return 2
    segreto = totp.nuovo_segreto()
    print("Registra questo URI nell'app di autenticazione (mostrato una sola volta):")
    print(totp.uri_provisioning(segreto, nome))
    if interattivo:
        codice = input("Codice di conferma dall'app: ").strip()
        if totp.verifica(segreto, codice, datetime.now(UTC)) is None:
            print("codice di conferma errato: nessun gestore creato", file=sys.stderr)
            return 2
    else:
        print("ATTENZIONE: nessun codice di conferma (stdin non interattivo).", file=sys.stderr)

    async def esegui() -> None:
        engine = db.make_engine(dsn)
        try:
            await crea_primo_gestore(engine, nome, args.nome, pw, segreto, totp.Cifratore(chiave))
        finally:
            await engine.dispose()

    try:
        asyncio.run(esegui())
    except GestoreEsistente:
        print("esiste gia un gestore piattaforma: nessuna modifica", file=sys.stderr)
        return 1
    print("Gestore piattaforma creato.")
    return 0


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
