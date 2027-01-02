"""Titolo offline: scadenza e revoca distinte (W-OFF-003 parte 1; REQ-OFF-003, CA-OFF-003-01).

HCM-04 SEC-POL-013 e SV-18; HCM-07 `device`, `offline_grant`; HCM-08 `POST /me/sync/handshake` (API-018);
DEC-28 (24 ore dall'ultimo contatto), DEC-29/DEC-30 (visita in corso e attivita pendenti: parti successive),
DEC-31 (il tenant mai dal client), DEC-36 (modello di sessione). Valori provvisori e restrittivi Q1-Q7.

Regole del servizio:

- Scadenza e revoca sono condizioni INDIPENDENTI e la revoca PREVALE. Un titolo e `revocato` se ha
  `revoked_at`, se la sua sessione e revocata (la scadenza naturale della sessione NON e una revoca: il
  titolo e limitato dalla scadenza assoluta della sessione e scade con essa), se l'account non e attivo o ha
  un'`auth_revision` diversa da `revocation_version`, se l'azienda non e attiva, se il dispositivo e
  revocato o se la sede non e piu nell'ambito; altrimenti e `scaduto` se `expires_at <= ora del server`;
  altrimenti `valido`. L'ora e SEMPRE quella del server, mai quella del telefono.
- Un titolo scaduto o revocato NON si riattiva e non si estende mai (il database lo vieta con i trigger): il
  reconnect da' al piu un titolo NUOVO, con un altro `id`, solo se sessione, account, azienda e
  dispositivo sono tutti validi.
- L'handshake e riservato al ruolo O con client Android (altrimenti 403 uniforme). L'azienda viene SOLO
  dall'identita della sessione (DEC-31): il corpo porta solo l'identificativo dell'installazione e, se c'e,
  quello del titolo presentato. Un titolo di un altro account, dispositivo o azienda e un 404 uniforme.
- Nuovi titoli (Q3): uno per ogni sede nell'ambito EFFETTIVO dell'O all'ora del server (la sede di
  destinazione durante un trasferimento, altrimenti la principale: W-STA-002, SV-05, INT-09); `expires_at` =
  minimo fra ora + 24 ore, la scadenza assoluta della sessione (Q1) e il prossimo CONFINE di sede (inizio o
  fine di un trasferimento: un titolo non vale mai oltre il cambio di sede). Un titolo gia emesso per una sede
  che non e piu nell'ambito e `revocato` con motivo `scope` al primo contatto (resta valido OFFLINE fino alla
  sua scadenza, al piu 24 ore: residuo dichiarato); i titoli attivi dello stesso dispositivo e sede diventano
  `superseded` (Q5). Dispositivo revocato: nessun titolo nuovo (Q6). Nessuna pulizia dei titoli (Q7).
- Alla rilevazione di una revoca si registra `revoked_at` e il motivo (con l'audit), SOLO se il titolo non e
  ancora scaduto: la riga di un titolo scaduto non si modifica mai, anche se lo stato riportato e `revocato`.
- Sessione e dispositivo (HCM-07 `session.device_id`, scelta provvisoria restrittiva): al primo handshake la
  sessione si lega al dispositivo e il legame non cambia piu; l'handshake della stessa sessione con
  un'altra installazione e un 403 uniforme (audit `dispositivo_diverso`). Revocare il dispositivo revoca
  le sessioni legate. `scope_revision` e l'`auth_revision`
  dell'account (nessuna colonna `scope_revision` nel modello di sessione di DEC-36).
- Audit con soli codici fissi e UUID: mai token ne `app_instance_id`.
- Cancellazione remota (W-SEC-007 parte 2; DEC-43, DEC-44): l'handshake riporta `wipe = "richiesto"`
  finche il telefono non conferma, e alla PRIMA consegna registra `wipe_delivered_at` (audit
  `offline.wipe_delivered`).
  Con il wipe richiesto nessun titolo nuovo (il dispositivo e revocato). `conferma_wipe` e la conferma del
  telefono (`POST /me/sync/wipe-ack`): solo la sessione legata a quel dispositivo, con wipe consegnato; poi
  chiude le sessioni legate. L'esito e dichiarato dal dispositivo. Handshake e conferma sono i soli punti che
  ammettono una sessione limitata dal wipe (`identita.carica_attore(ammetti_limitata=True)`).
- `revoca_dispositivo` e la revoca del PROPRIETARIO (solo servizio); la revoca amministrativa di D e A e in
  `dispositivi_altrui` (W-SEC-007), che riusa `chiudi_dispositivo` con motivo `admin`.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, osservabilita, passaggi
from hcm_backend.realtime import Sessione
from hcm_backend.sessioni import ripeti_su_stallo

VALIDITA = timedelta(hours=24)  # DEC-28, provvisorio
A_HANDSHAKE = "offline.handshake"
A_EMISSIONE = "offline.grant_issue"
A_REVOCA_TITOLO = "offline.grant_revoke"
A_REVOCA_DISPOSITIVO = "offline.device_revoke"
A_WIPE_CONSEGNA = "offline.wipe_delivered"
A_WIPE_CONFERMA = "offline.wipe_ack"

Stato = Literal["valido", "scaduto", "revocato", "assente"]
MOTIVI_REVOCA = ("session", "device", "account", "scope", "superseded", "tenant")
MOTIVI_DISPOSITIVO = ("user", "admin", "account")  # codici fissi della revoca di un dispositivo

_SESSIONE = text(
    "SELECT client_kind, absolute_expires_at, device_id FROM session "
    "WHERE tenant_id = :t AND id = :s AND account_id = :a AND revoked_at IS NULL FOR UPDATE"
)
_LEGA_SESSIONE = text(
    "UPDATE session SET device_id = :d WHERE tenant_id = :t AND id = :s AND device_id IS NULL"
)
_DISPOSITIVO = text(
    "SELECT id, revoked_at, wipe_requested_at, wipe_delivered_at, wipe_ack_at FROM device "
    "WHERE tenant_id = :t AND account_id = :a AND app_instance_id = :i "
    # DEC-46: piu righe per la stessa installazione (una sola attiva). Si sceglie: l'attiva; poi quella con
    # wipe non confermato (puo essere solo l'ultima); poi la piu recente. Ordine totale e deterministico.
    "ORDER BY (revoked_at IS NULL) DESC, (wipe_ack_at IS NULL) DESC, created_at DESC, "
    "revoked_at DESC NULLS LAST, id DESC LIMIT 1 FOR UPDATE"
)
_CONSEGNA_WIPE = text(
    "UPDATE device SET wipe_delivered_at = :now WHERE tenant_id = :t AND id = :d "
    "AND wipe_requested_at IS NOT NULL AND wipe_delivered_at IS NULL"
)
_CONFERMA_WIPE = text(
    "UPDATE device SET wipe_ack_at = :now, wipe_result = :esito, wipe_pending_count = :n "
    "WHERE tenant_id = :t AND id = :d AND wipe_delivered_at IS NOT NULL AND wipe_ack_at IS NULL"
)
_DISPOSITIVO_CONFERMA = text(
    "SELECT id, wipe_requested_at, wipe_requested_by, wipe_delivered_at, wipe_ack_at "
    "FROM device WHERE tenant_id = :t AND account_id = :a AND app_instance_id = :i "
    # DEC-46: la sessione deve essere legata a una riga di QUESTA installazione (:d). Fra le righe: quella con
    # wipe da confermare, altrimenti la confermata piu recente (ripetizione idempotente), altrimenti la piu
    # recente. Ordine totale e deterministico.
    "AND EXISTS (SELECT 1 FROM device b WHERE b.tenant_id = :t AND b.id = :d AND b.account_id = :a "
    "AND b.app_instance_id = :i) "
    "ORDER BY (wipe_requested_at IS NOT NULL AND wipe_ack_at IS NULL) DESC, wipe_ack_at DESC NULLS LAST, "
    "created_at DESC, id DESC LIMIT 1 FOR UPDATE"
)
_LEGAME_SESSIONE = text(
    "SELECT device_id FROM session WHERE tenant_id = :t AND id = :s AND account_id = :a "
    "AND device_id IS NOT NULL AND revoked_at IS NULL FOR UPDATE"
)
_STATO_CONFERMA = text(
    "SELECT wipe_ack_at, wipe_result, wipe_pending_count FROM device WHERE tenant_id = :t AND id = :d"
)
SESSIONI_LEGATE = text(
    "SELECT id FROM session WHERE tenant_id = :t AND device_id = :d AND revoked_at IS NULL "
    "AND absolute_expires_at > :now"
)
_NUOVO_DISPOSITIVO = text(
    "INSERT INTO device (tenant_id, account_id, app_instance_id, platform, created_at, last_seen_at) "
    "VALUES (:t, :a, :i, 'android', :now, :now) ON CONFLICT (tenant_id, account_id, app_instance_id) "
    "WHERE revoked_at IS NULL DO NOTHING RETURNING id"
)
_VISTO = text("UPDATE device SET last_seen_at = :now WHERE tenant_id = :t AND id = :d AND revoked_at IS NULL")
_TITOLO = text(
    "SELECT g.id, g.scope_site_id, g.expires_at, g.revocation_version, g.revoked_at, g.revoked_reason, "
    "s.revoked_at, a.status, a.auth_revision, t.status, d.revoked_at, "
    "true, "  # appartenenza all'ambito EFFETTIVO a `adesso`: la calcola `_leggi_titolo` (W-STA-002, SV-05)
    "s.tenant_access_revision <> t.access_revision "
    "FROM offline_grant g "
    "JOIN session s ON s.tenant_id = g.tenant_id AND s.id = g.session_id "
    "JOIN account a ON a.tenant_id = g.tenant_id AND a.id = g.account_id "
    "JOIN tenant t ON t.id = g.tenant_id "
    "JOIN device d ON d.tenant_id = g.tenant_id AND d.id = g.device_id "
    "WHERE g.tenant_id = :t AND g.id = :g AND g.account_id = :a AND g.device_id = :d FOR UPDATE OF g"
)
_REVOCA_TITOLO = text(
    "UPDATE offline_grant SET revoked_at = :now, revoked_reason = :motivo "
    "WHERE tenant_id = :t AND id = :g AND revoked_at IS NULL AND expires_at > :now"
)
# Solo i titoli ancora ATTIVI (non scaduti): un titolo scaduto resta com'e (non lo si tocca mai).
_SOSTITUISCI = text(
    "UPDATE offline_grant SET revoked_at = :now, revoked_reason = 'superseded' "
    "WHERE tenant_id = :t AND account_id = :a AND device_id = :d AND scope_site_id = :site "
    "AND revoked_at IS NULL AND expires_at > :now"
)
_EMETTI = text(
    "INSERT INTO offline_grant (id, tenant_id, account_id, device_id, session_id, scope_site_id, issued_at, "
    "expires_at, revocation_version) VALUES (:g, :t, :a, :d, :s, :site, :now, :scade, :rev)"
)
_REVOCA_DISPOSITIVO = text(
    "UPDATE device SET revoked_at = :now, revoked_reason = :motivo "
    "WHERE tenant_id = :t AND id = :d AND account_id = :a AND revoked_at IS NULL"
)
_DISPOSITIVO_PROPRIO = text("SELECT 1 FROM device WHERE tenant_id = :t AND id = :d AND account_id = :a")
_REVOCA_TITOLI_DISPOSITIVO = text(
    "UPDATE offline_grant SET revoked_at = :now, revoked_reason = 'device' "
    "WHERE tenant_id = :t AND device_id = :d AND revoked_at IS NULL AND expires_at > :now"
)
# Stesse colonne delle revoche di `sessioni.py` (`_REVOCA_PROPRIA`): motivo `user_revoke` o `admin`.
_REVOCA_SESSIONI_DISPOSITIVO = text(
    "UPDATE session SET revoked_at = :now, revoked_reason = :motivo, revoked_by = :by "
    "WHERE tenant_id = :t AND device_id = :d AND revoked_at IS NULL AND absolute_expires_at > :now "
    "RETURNING id"
)
# Con piu ripristini basta l'intervallo che li contiene: rimandare in piu non fa danni (DEC-222)
MEMORIA_RIPRISTINO = timedelta(days=30)
_RIPRISTINO = text(
    "SELECT min(recovered_to), max(reopened_at) FROM restore_event WHERE tenant_id = :t AND reopened_at > :da"
)


class RichiestaHandshake(BaseModel):
    """Corpo di `POST /me/sync/handshake`: nessun campo d'azienda (DEC-31)."""

    model_config = ConfigDict(extra="forbid")

    app_instance_id: uuid.UUID = Field(description="Identificativo dell'installazione, generato dall'app")
    grant_id: uuid.UUID | None = Field(default=None, description="Titolo offline presentato, se ce n'e uno")


class TitoloPubblico(BaseModel):
    """Un titolo offline emesso: mai segreti (l'identificativo non e un token di accesso)."""

    id: uuid.UUID
    site_id: uuid.UUID
    issued_at: datetime
    expires_at: datetime


class RichiestaConfermaWipe(BaseModel):
    """Corpo di `POST /me/sync/wipe-ack`: l'esito e DICHIARATO dal dispositivo (DEC-44). `completo` ha zero
    attivita in attesa, `parziale_pendenti` almeno una (le attivita non inviate restano cifrate sul telefono,
    da verificare)."""

    model_config = ConfigDict(extra="forbid")

    app_instance_id: uuid.UUID = Field(description="Identificativo dell'installazione, generato dall'app")
    result: Literal["completo", "parziale_pendenti"]
    pending_count: int = Field(ge=0, le=10000, description="Attivita non inviate rimaste sul telefono")

    @model_validator(mode="after")
    def _coerente(self) -> RichiestaConfermaWipe:
        if (self.result == "completo") != (self.pending_count == 0):
            raise ValueError("esito e conteggio incoerenti")
        return self


class EsitoConfermaWipe(BaseModel):
    """Stato registrato della conferma (la stessa risposta se ripetuta: la prima dichiarazione prevale)."""

    status: Literal["confermato"]
    acknowledged_at: datetime
    result: Literal["completo", "parziale_pendenti"]
    pending_count: int


class RipristinoNoto(BaseModel):
    """Il server e tornato indietro (INF-027): cio che aveva confermato fra i due istanti puo mancare."""

    recovered_to: datetime
    reopened_at: datetime


class EsitoHandshake(BaseModel):
    server_time: datetime
    scope_revision: int
    presented_grant_status: Stato = Field(
        description=(
            "Stato del titolo presentato AL MOMENTO DELLA PRESENTAZIONE (ora del server). Un titolo `valido` "
            "viene comunque sostituito, nella stessa risposta, dai nuovi titoli di `grants` (uno per sede "
            "e dispositivo): dopo la risposta il titolo presentato non e piu attivo."
        )
    )
    device_revoked: bool
    offline_grant_expires_at: datetime | None
    grants: list[TitoloPubblico]
    wipe: Literal["richiesto"] | None = Field(
        default=None,
        description=(
            "`richiesto`: il dispositivo cancella i dati locali e conferma con `POST /me/sync/wipe-ack`"
            " (DEC-43, DEC-44). Con il wipe richiesto non ci sono titoli nuovi."
        ),
    )
    restore: RipristinoNoto | None = Field(
        default=None,
        description=(
            "Il server e stato ripristinato negli ultimi trenta giorni: il telefono rimanda, con gli stessi "
            "id, le registrazioni confermate fra `recovered_to` e `reopened_at` (DEC-222). Quelle rimaste "
            "rispondono `duplicate`."
        ),
    )


@dataclass(frozen=True)
class TitoloLetto:
    """Il titolo e tutto cio da cui dipende la sua validita, letto dal database nella stessa transazione."""

    id: uuid.UUID
    site_id: uuid.UUID
    expires_at: datetime
    revocation_version: int
    revoked_at: datetime | None
    revoked_reason: str | None
    session_revoked_at: datetime | None
    account_status: str
    account_revision: int
    tenant_status: str
    device_revoked_at: datetime | None
    site_in_scope: bool
    # La sessione che ha emesso il titolo ha una revisione di accesso dell'azienda diversa dall'attuale:
    # l'azienda e stata disattivata dopo l'emissione (anche se ora e di nuovo attiva, DEC-62).
    azienda_riattivata: bool = False


def valuta(titolo: TitoloLetto, adesso: datetime) -> tuple[Stato, str | None]:
    """Stato del titolo all'ora del SERVER e motivo di revoca. La revoca prevale sulla scadenza."""
    if titolo.revoked_at is not None:
        return "revocato", titolo.revoked_reason
    motivo: str | None = None
    if titolo.tenant_status != "attivo" or titolo.azienda_riattivata:
        motivo = "tenant"
    elif titolo.session_revoked_at is not None:
        motivo = "session"
    elif titolo.account_status != identita.ATTIVO:
        motivo = "account"
    elif titolo.device_revoked_at is not None:
        motivo = "device"
    elif not titolo.site_in_scope:
        motivo = "scope"
    elif titolo.account_revision != titolo.revocation_version:
        motivo = "account"
    if motivo is not None:
        return "revocato", motivo
    if titolo.expires_at <= adesso:
        return "scaduto", None
    return "valido", None


class ServizioTitoloOffline:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio
        # Come `ServizioSessioni.notifica`: `(azienda, sessione, account, tranne)`, dopo il commit.
        self.notifica: Callable[..., Awaitable[None]] | None = (
            None  # (azienda, sessione, account, tranne[, frame])
        )

    async def _attore(
        self, conn: AsyncConnection, sessione: Sessione, adesso: datetime, *, ammetti_limitata: bool = False
    ) -> identita.Attore:
        attore = await identita.carica_attore(conn, sessione, adesso, ammetti_limitata=ammetti_limitata)
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        return attore

    async def _registra(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        azione: str,
        bersaglio: uuid.UUID,
        tipo: str,
        motivo: str = "",
        sede: uuid.UUID | None = None,
    ) -> None:
        evento = account.evento_audit(
            attore, azione, "consentito", bersaglio, [] if sede is None else [sede], motivo,
            tipo=tipo, soggetto=attore.account_id,
        )  # fmt: skip
        if evento is not None:
            await self.registro.registra(evento, conn)

    async def _leggi_titolo(
        self, conn: AsyncConnection, attore: identita.Attore, dispositivo: uuid.UUID, grant_id: uuid.UUID
    ) -> TitoloLetto:
        riga = (
            await conn.execute(
                _TITOLO,
                {"t": attore.tenant_id, "g": grant_id, "a": attore.account_id, "d": dispositivo},
            )
        ).one_or_none()
        if riga is None:  # inesistente, di un altro account, dispositivo o azienda: stesso 404
            raise account.NonTrovato("titolo_non_disponibile")
        return TitoloLetto(
            riga[0], riga[1], riga[2], int(riga[3]), riga[4], riga[5], riga[6], str(riga[7]),
            int(riga[8]), str(riga[9]), riga[10], riga[1] in attore.site_ids, bool(riga[12]),
        )  # fmt: skip

    async def handshake(self, sessione: Sessione, dati: RichiestaHandshake) -> EsitoHandshake:
        return await ripeti_su_stallo(lambda: self._handshake(sessione, dati))

    async def _handshake(self, sessione: Sessione, dati: RichiestaHandshake) -> EsitoHandshake:
        """`POST /me/sync/handshake` (O, client Android). Ogni rifiuto ha il suo audit con codice fisso."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_HANDSHAKE, "device"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            adesso = self.orologio()
            attore = await self._attore(conn, sessione, adesso, ammetti_limitata=True)
            sid = identita.id_sessione(sessione)
            if sid is None:
                raise account.NonAutenticato("sessione_non_valida")
            if attore.ruolo != identita.OPERATORE:
                raise account.NonConsentito("ruolo_non_consentito")
            riga = (
                await conn.execute(_SESSIONE, {"t": attore.tenant_id, "s": sid, "a": attore.account_id})
            ).one_or_none()
            if riga is None:
                raise account.NonAutenticato("sessione_non_valida")
            if riga[0] != "android":
                raise account.NonConsentito("client_non_consentito")
            scade_sessione: datetime = riga[1]
            dispositivo, revocato, wipe = await self._dispositivo(conn, attore, dati.app_instance_id, adesso)
            if riga[2] is None:  # primo handshake della sessione: il legame al dispositivo non cambia piu
                await conn.execute(_LEGA_SESSIONE, {"t": attore.tenant_id, "s": sid, "d": dispositivo})
            elif riga[2] != dispositivo:  # un'altra installazione sulla stessa sessione: 403 uniforme
                raise account.NonConsentito("dispositivo_diverso")

            if wipe == "richiesto" and await self._consegna_wipe(conn, attore, dispositivo, adesso):
                await self._registra(conn, attore, A_WIPE_CONSEGNA, dispositivo, "device")

            stato: Stato = "assente"
            if dati.grant_id is not None:
                titolo = await self._leggi_titolo(conn, attore, dispositivo, dati.grant_id)
                stato, motivo = valuta(titolo, adesso)
                # la revoca si registra solo su un titolo ancora attivo: uno scaduto non si tocca mai
                if (
                    stato == "revocato"
                    and titolo.revoked_at is None
                    and motivo is not None
                    and titolo.expires_at > adesso
                ):
                    await conn.execute(
                        _REVOCA_TITOLO,
                        {"t": attore.tenant_id, "g": titolo.id, "now": adesso, "motivo": motivo},
                    )
                    await self._registra(
                        conn, attore, A_REVOCA_TITOLO, titolo.id, "offline_grant", motivo, titolo.site_id
                    )

            nuovi: list[TitoloPubblico] = []
            if not revocato and wipe is None:  # Q6: dispositivo revocato, nessun titolo nuovo
                await passaggi.in_fila(conn, attore.tenant_id, attore.account_id)
                scadenza = min(adesso + VALIDITA, scade_sessione)
                if attore.confine is not None:  # SV-05: mai oltre il cambio di sede
                    scadenza = min(scadenza, attore.confine)
                for sede in sorted(attore.site_ids, key=lambda u: u.int):  # ambito effettivo a `adesso`
                    await conn.execute(
                        _SOSTITUISCI,
                        {"t": attore.tenant_id, "a": attore.account_id, "d": dispositivo, "site": sede,
                         "now": adesso},
                    )  # fmt: skip
                    nuovo = uuid.uuid4()
                    await conn.execute(
                        _EMETTI,
                        {"g": nuovo, "t": attore.tenant_id, "a": attore.account_id, "d": dispositivo,
                         "s": sid, "site": sede, "now": adesso, "scade": scadenza,
                         "rev": attore.revisione},
                    )  # fmt: skip
                    await passaggi.titolo_nuovo(
                        conn, attore.tenant_id, sede, attore.account_id, scadenza, adesso
                    )
                    nuovi.append(
                        TitoloPubblico(id=nuovo, site_id=sede, issued_at=adesso, expires_at=scadenza)
                    )
                    await self._registra(conn, attore, A_EMISSIONE, nuovo, "offline_grant", "", sede)
            await self._registra(conn, attore, A_HANDSHAKE, dispositivo, "device", f"titolo_{stato}")
            indietro = (
                await conn.execute(_RIPRISTINO, {"t": attore.tenant_id, "da": adesso - MEMORIA_RIPRISTINO})
            ).one()
        return EsitoHandshake(
            server_time=adesso,
            scope_revision=int(attore.revisione or 0),
            presented_grant_status=stato,
            device_revoked=revocato,
            offline_grant_expires_at=min((n.expires_at for n in nuovi), default=None),
            grants=nuovi,
            wipe=wipe,
            restore=None
            if indietro[0] is None
            else RipristinoNoto(recovered_to=indietro[0], reopened_at=indietro[1]),
        )

    @staticmethod
    async def _consegna_wipe(
        conn: AsyncConnection, attore: identita.Attore, dispositivo: uuid.UUID, adesso: datetime
    ) -> bool:
        """Registra la PRIMA consegna del wipe (le successive non scrivono ne registrano nulla)."""
        r = await conn.execute(_CONSEGNA_WIPE, {"t": attore.tenant_id, "d": dispositivo, "now": adesso})
        return bool(r.rowcount)

    async def conferma_wipe(self, sessione: Sessione, dati: RichiestaConfermaWipe) -> EsitoConfermaWipe:
        """`POST /me/sync/wipe-ack`: conferma del telefono (DEC-43). Solo la sessione legata a quel
        dispositivo, con il wipe consegnato (richiesta o consegna mancanti: 409). Altro dispositivo, altra
        installazione o sessione non legata: 404 uniforme. Idempotente: la seconda conferma e un 200 con la
        prima. Alla prima conferma si chiudono tutte le sessioni legate (revocate dall'account che chiese il
        wipe)."""
        tenant, chiuse, esito = await ripeti_su_stallo(lambda: self._conferma_wipe(sessione, dati))
        await self.notifica_chiuse(tenant, chiuse)  # dopo il commit, una volta sola
        return esito

    async def _conferma_wipe(
        self, sessione: Sessione, dati: RichiestaConfermaWipe
    ) -> tuple[uuid.UUID, list[uuid.UUID], EsitoConfermaWipe]:
        async with (
            account.registra_negazioni(self.registro, sessione, A_WIPE_CONFERMA, "device"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            adesso = self.orologio()
            attore = await self._attore(conn, sessione, adesso, ammetti_limitata=True)
            sid = identita.id_sessione(sessione)
            if sid is None:
                raise account.NonAutenticato("sessione_non_valida")
            if attore.ruolo != identita.OPERATORE:
                raise account.NonConsentito("ruolo_non_consentito")
            parametri = {"t": attore.tenant_id, "a": attore.account_id, "i": dati.app_instance_id}
            # stesso ordine di blocco dell'handshake: prima la sessione, poi il dispositivo
            par_sessione = {"t": attore.tenant_id, "s": sid, "a": attore.account_id}
            legata = (await conn.execute(_LEGAME_SESSIONE, par_sessione)).one_or_none()
            # DEC-46: l'installazione puo avere piu righe; la sessione deve essere legata a una di esse
            riga = (
                None
                if legata is None
                else (await conn.execute(_DISPOSITIVO_CONFERMA, parametri | {"d": legata[0]})).one_or_none()
            )
            # installazione sconosciuta, di un altro account o azienda, o sessione non legata a QUESTO
            # dispositivo: lo stesso 404 uniforme
            if riga is None or legata is None:
                raise account.NonTrovato("dispositivo_non_disponibile")
            dispositivo = riga[0]
            if riga[4] is None:  # prima conferma: richiesta e consegna devono esserci
                if riga[1] is None or riga[2] is None:
                    raise account.ConflittoRisorsa("wipe_non_richiesto", dispositivo)
                if riga[3] is None:
                    raise account.ConflittoRisorsa("wipe_non_consegnato", dispositivo)
                await conn.execute(
                    _CONFERMA_WIPE,
                    {"t": attore.tenant_id, "d": dispositivo, "now": adesso, "esito": dati.result,
                     "n": dati.pending_count},
                )  # fmt: skip
                await self._registra(conn, attore, A_WIPE_CONFERMA, dispositivo, "device", dati.result)
                par_chiusura = {
                    "t": attore.tenant_id, "d": dispositivo, "by": riga[2], "now": adesso, "motivo": "admin"
                }  # fmt: skip
                chiuse = [r[0] for r in await conn.execute(_REVOCA_SESSIONI_DISPOSITIVO, par_chiusura)]
            else:  # gia confermato: ripetizione idempotente, nessuna scrittura, nessun audit
                chiuse = []
            stato = (await conn.execute(_STATO_CONFERMA, {"t": attore.tenant_id, "d": dispositivo})).one()
        return (
            attore.tenant_id,
            chiuse,
            EsitoConfermaWipe(
                status="confermato", acknowledged_at=stato[0], result=stato[1], pending_count=stato[2]
            ),
        )

    async def _dispositivo(
        self, conn: AsyncConnection, attore: identita.Attore, istanza: uuid.UUID, adesso: datetime
    ) -> tuple[uuid.UUID, bool, Literal["richiesto"] | None]:
        """Il dispositivo dell'installazione (creato al primo contatto), bloccato per la durata della
        transazione: due handshake dello stesso dispositivo si serializzano."""
        parametri = {"t": attore.tenant_id, "a": attore.account_id, "i": istanza}
        riga = (await conn.execute(_DISPOSITIVO, parametri)).one_or_none()
        # DEC-46: un'installazione gia cancellata (wipe confermato) e riusata: nuova riga, la vecchia resta
        # intatta. Senza wipe, o con wipe non confermato, la riga trovata resta quella dell'installazione.
        if riga is None or (riga[1] is not None and riga[4] is not None):
            nuovo = (await conn.execute(_NUOVO_DISPOSITIVO, parametri | {"now": adesso})).one_or_none()
            if nuovo is not None:
                return nuovo[0], False, None
            # creato da un handshake concorrente (indice parziale): rilettura, ora vince la riga attiva
            riga = (await conn.execute(_DISPOSITIVO, parametri)).one()
        wipe: Literal["richiesto"] | None = "richiesto" if riga[2] is not None and riga[4] is None else None
        if riga[1] is not None:
            return riga[0], True, wipe  # revocato: non si tocca nemmeno `last_seen_at`
        await conn.execute(_VISTO, {"t": attore.tenant_id, "d": riga[0], "now": adesso})
        return riga[0], False, wipe

    async def chiudi_dispositivo(
        self,
        conn: AsyncConnection,
        tenant: uuid.UUID,
        account_id: uuid.UUID,
        dispositivo: uuid.UUID,
        da: uuid.UUID,
        motivo: str,
        adesso: datetime,
        *,
        chiudi_sessioni: bool = True,
    ) -> tuple[bool, list[uuid.UUID]]:
        """Revoca il dispositivo di `account_id` nella transazione del chiamante: sessioni legate (revoked_by
        = `da`), poi il dispositivo, poi i titoli. Restituisce (revocato ora, sessioni chiuse). Dispositivo
        di un altro account o inesistente: 404 uniforme. L'autorizzazione e del chiamante. Con
        `chiudi_sessioni=False` (richiesta di wipe, DEC-43) le sessioni legate restano attive: diventano
        limitate al solo wipe, e le chiude la conferma."""
        if motivo not in MOTIVI_DISPOSITIVO:
            raise ValueError("motivo non ammesso")
        parametri = {"t": tenant, "d": dispositivo, "a": account_id}
        if (await conn.execute(_DISPOSITIVO_PROPRIO, parametri)).one_or_none() is None:
            raise account.NonTrovato("dispositivo_non_disponibile", dispositivo)
        par_sessioni = {
            "t": tenant, "d": dispositivo, "by": da, "now": adesso,
            "motivo": "admin" if motivo == "admin" else "user_revoke",
        }  # fmt: skip
        # stesso ordine di blocco dell'handshake: prima le sessioni, poi il dispositivo, poi di nuovo le
        # sessioni (un primo handshake concorrente puo legarne una tra i due passi)
        chiuse = (
            [r[0] for r in await conn.execute(_REVOCA_SESSIONI_DISPOSITIVO, par_sessioni)]
            if chiudi_sessioni
            else []
        )
        ora = (
            await conn.execute(_REVOCA_DISPOSITIVO, parametri | {"now": adesso, "motivo": motivo})
        ).rowcount
        if chiudi_sessioni:
            chiuse += [r[0] for r in await conn.execute(_REVOCA_SESSIONI_DISPOSITIVO, par_sessioni)]
        if ora:
            await conn.execute(_REVOCA_TITOLI_DISPOSITIVO, {"t": tenant, "d": dispositivo, "now": adesso})
        return bool(ora), chiuse

    async def notifica_chiuse(
        self, tenant: uuid.UUID, chiuse: list[uuid.UUID], *, wipe: bool = False
    ) -> None:
        """Dopo il commit: chiude i WebSocket delle sessioni revocate. Mai un errore verso il chiamante.
        Con `wipe` (sessioni limitate dalla richiesta di wipe) l'ultimo frame e `device_wipe_requested`."""
        if self.notifica is None:
            return
        for sid in chiuse:
            try:
                if wipe:
                    await self.notifica(tenant, f"p{sid.hex}", None, None, "device_wipe_requested")
                else:
                    await self.notifica(tenant, f"p{sid.hex}", None, None)
            except Exception as exc:
                osservabilita.log().warning("sessione.notifica_fallita", errore=exc.__class__.__name__)

    async def revoca_dispositivo(
        self, sessione: Sessione, dispositivo: uuid.UUID, motivo: str = "user"
    ) -> bool:
        """Revoca un dispositivo PROPRIO e tutti i suoi titoli (motivo `device`). Idempotente: True se ha
        revocato ora, False se era gia revocato. Altrui o inesistente: 404 uniforme. La revoca da parte di
        D e A passa da `dispositivi_altrui` (W-SEC-007), che usa `chiudi_dispositivo`."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_REVOCA_DISPOSITIVO, "device"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            adesso = self.orologio()
            attore = await self._attore(conn, sessione, adesso)
            ora, chiuse = await self.chiudi_dispositivo(
                conn, attore.tenant_id, attore.account_id, dispositivo, attore.account_id, motivo, adesso
            )
            if ora:
                await self._registra(conn, attore, A_REVOCA_DISPOSITIVO, dispositivo, "device", motivo)
        await self.notifica_chiuse(sessione.tenant_id, chiuse)  # dopo il commit
        return ora
