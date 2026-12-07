"""Dispositivi di altri account: elenco, revoca e wipe da parte di D e A (W-SEC-007; REQ-SEC-007).

HCM-04 PER-012/PER-013 (sessioni degli ordinari), PER-018 (cancellazione remota, parte 2), 3.6
(nessun potere cross-scope), SEC-POL-011; HCM-07 `device`; HCM-08 (wipe). Riusa il perimetro di W-SEC-006
(`ServizioSessioniAltrui`) e la chiusura del dispositivo di W-OFF-003
(`ServizioTitoloOffline.chiudi_dispositivo`). Migrazione 0018 per le colonne del wipe lette dall'elenco.

Solo l'account di ruolo Operatore ha dispositivi (l'handshake e riservato al ruolo O con client Android). Chi
gestisce chi, come W-SEC-006: D gestisce D, A, O; A gestisce A e O; ma qui il bersaglio e SEMPRE un O: un
bersaglio D o A esiste ma non ha dispositivi, quindi 404 (come un account inesistente). Mai su se stessi
(403 `auto_gestione`). Il bersaglio deve stare per intero nell'ambito dell'attore (A solo su O dentro il
proprio ambito: copertura parziale = 403 `ambito_insufficiente`). Un O non arriva mai a leggere il bersaglio
(403 `ruolo_non_consentito`). Altra azienda, account assente, fuori ambito, non gestibile o dispositivo di
un altro account: 404 uniforme. L'azienda e SOLO quella della sessione (DEC-31).

Chiave di permesso: `sessioni.ordinari.gestire` (PER-012: D e A, `S`), valutata su OGNI sede del bersaglio
(un deny la toglie). Motivo: revocare il dispositivo di un operatore chiude le sue sessioni e i suoi titoli
offline, cioe e una gestione di sessioni di un ordinario (stessa chiave, stesso rischio di `sessioni_altrui`).
NON si usa `dispositivo.wipe` (PER-018, `C`: motivazione e conferma sensibile): e la chiave della
cancellazione dei dati sul telefono, un atto diverso e piu grave. Revocare non cancella nulla sul telefono.

Cancellazione remota (parte 2; HCM-08 rotta wipe, SV-19, ST-08; DEC-43, DEC-44): `POST .../devices/{id}/wipe`
con `{reason_code, unsynced_risk_acknowledged: true}` (il rischio sulle attivita non inviate e riconosciuto
dall'attore: senza e un 422). Stesse regole di perimetro della revoca (O 403, se stessi 403, 404 uniforme,
ambito parziale 403, deny 403) ma con la chiave `dispositivo.wipe` valutata su OGNI sede dell'operatore.
Registra `wipe_requested_at/by`, revoca il dispositivo (motivo `admin`) e i suoi titoli, ma NON le
sessioni legate: restano attive e LIMITATE al solo wipe (`identita.SessioneLimitata`) fino alla conferma
del telefono. Non si annulla. Idempotente: la seconda richiesta e un 200 con lo stesso stato, senza audit
ne notifica. Dopo il commit i WebSocket delle sessioni limitate si chiudono (una sessione limitata non puo
tenerne uno aperto): l'ultimo frame e `{"kind": "device_wipe_requested"}` (non `session_revoked`), cosi l'app
rinnova e rifa l'handshake senza uscire. Ogni 403 `dispositivo_in_cancellazione` lascia l'audit negato
`sessione.limitata_negata` (al piu uno per sessione al minuto, in memoria per replica).

Revoca: la riga dell'account bersaglio e bloccata (`FOR NO KEY UPDATE`, come W-SEC-006), si ripete
l'autorizzazione, poi `chiudi_dispositivo` con motivo `admin` (sessioni legate con `revoked_by` = attore, il
dispositivo, i titoli) e l'audit, nella stessa transazione; la notifica ai WebSocket e dopo il commit, una
volta sola. Idempotente: se il dispositivo era gia revocato e non ci sono sessioni da chiudere, 200 con lo
stesso stato, nessun audit e nessuna notifica nuovi. L'audit riporta il motivo dell'attore (codice) e mai
l'`app_instance_id` ne token; `app_instance_id` non esce mai dall'API.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import contesto, permessi
from hcm_backend.account import (
    Bersaglio,
    NonConsentito,
    NonTrovato,
    evento_audit,
    registra_negazioni,
)
from hcm_backend.identita import OPERATORE, Attore
from hcm_backend.realtime import Sessione
from hcm_backend.sessioni import ripeti_su_stallo
from hcm_backend.sessioni_altrui import CH_ORDINARI, ServizioSessioniAltrui
from hcm_backend.titolo_offline import SESSIONI_LEGATE, ServizioTitoloOffline

# Motivi ammessi per revoca e wipe del dispositivo (W-SEC-012 W3). ELENCO PROVVISORIO, da confermare dal
# titolare prima di G-M03 (TBD-22). Il tipo e chiuso: un codice fuori elenco e un 422.
MotivoDispositivo = Literal[
    "dispositivo_perso", "dispositivo_rubato", "compromissione_sospetta", "cessazione_uso"
]

A_ELENCO = "dispositivi.account.elenco"
A_REVOCA = "dispositivi.account.revoca"
A_WIPE = "dispositivi.account.wipe"
CH_WIPE = "dispositivo.wipe"  # PER-018: valore C per D e A
LIMITE_ELENCO = 100

_COLONNE = (
    "d.id, d.platform, d.created_at, d.last_seen_at, d.revoked_at, d.revoked_reason, d.wipe_requested_at, "
    "d.wipe_delivered_at, d.wipe_ack_at, d.wipe_result, d.wipe_pending_count"
)
_ELENCO = text(
    f"SELECT {_COLONNE} FROM device d WHERE d.tenant_id = :t AND d.account_id = :a "  # noqa: S608
    "ORDER BY d.created_at DESC, d.id LIMIT :limite"
)
_UNO = text(f"SELECT {_COLONNE} FROM device d WHERE d.tenant_id = :t AND d.account_id = :a AND d.id = :d")  # noqa: S608


_BLOCCA_WIPE = text(
    "SELECT wipe_requested_at FROM device WHERE tenant_id = :t AND account_id = :a AND id = :d FOR UPDATE"
)
_RICHIEDI_WIPE = text(
    "UPDATE device SET wipe_requested_at = :now, wipe_requested_by = :by "
    "WHERE tenant_id = :t AND account_id = :a AND id = :d AND wipe_requested_at IS NULL"
)


class StatoWipe(BaseModel):
    """Stato della cancellazione remota: mai l'attore ne dati del telefono."""

    status: Literal["nessuno", "richiesto", "consegnato", "confermato"]
    requested_at: datetime | None
    delivered_at: datetime | None
    acknowledged_at: datetime | None
    result: Literal["completo", "parziale_pendenti"] | None
    pending_count: int | None


class DispositivoAccount(BaseModel):
    """Un dispositivo di un altro account: mai l'installazione, token o dati del telefono."""

    id: uuid.UUID
    platform: Literal["android"]
    created_at: datetime
    last_seen_at: datetime
    revoked_at: datetime | None
    revoked_reason: Literal["user", "admin", "account"] | None
    wipe: StatoWipe


class ElencoDispositiviAccount(BaseModel):
    items: list[DispositivoAccount]
    truncated: bool  # vero se i dispositivi superano `LIMITE_ELENCO`: l'elenco non e completo


class RichiestaRevocaDispositivo(BaseModel):
    """Corpo della revoca: il motivo e un codice (come gli altri motivi), mai testo libero."""

    model_config = ConfigDict(extra="forbid")
    reason_code: MotivoDispositivo


class RichiestaWipeDispositivo(BaseModel):
    """Corpo del wipe (valore C: motivazione e conferma sensibile). Il motivo e un codice; il riconoscimento
    del rischio (le attivita non inviate restano cifrate sul telefono, DEC-44) e un letterale obbligatorio."""

    model_config = ConfigDict(extra="forbid")
    reason_code: MotivoDispositivo
    unsynced_risk_acknowledged: Literal[True]


def _vista(r: tuple[object, ...]) -> DispositivoAccount:
    richiesto, consegnato, confermato = r[6], r[7], r[8]
    stato: Literal["nessuno", "richiesto", "consegnato", "confermato"] = (
        "confermato" if confermato is not None
        else "consegnato" if consegnato is not None
        else "richiesto" if richiesto is not None
        else "nessuno"
    )  # fmt: skip
    return DispositivoAccount.model_validate(
        {
            "id": r[0], "platform": r[1], "created_at": r[2], "last_seen_at": r[3], "revoked_at": r[4],
            "revoked_reason": r[5],
            "wipe": {
                "status": stato, "requested_at": richiesto, "delivered_at": consegnato,
                "acknowledged_at": confermato, "result": r[9], "pending_count": r[10],
            },
        }
    )  # fmt: skip


class ServizioDispositiviAltrui:
    """Elenco e revoca dei dispositivi di un altro account (operatore), con le regole di W-SEC-006."""

    def __init__(self, altrui: ServizioSessioniAltrui, titolo: ServizioTitoloOffline) -> None:
        self.altrui = altrui
        self.titolo = titolo
        self.engine = altrui.engine
        self.registro = altrui.registro
        self.orologio = altrui.orologio

    async def _valuta(
        self, conn: AsyncConnection, sessione: Sessione, account_id: uuid.UUID, chiave: str = CH_ORDINARI
    ) -> tuple[Attore, Bersaglio]:
        """Autorizzazione completa SENZA lock, in ordine: sessione e ruolo dell'attore (401, 403), se stessi
        (403), esistenza, ambito e ruolo gestibile (404), bersaglio non operatore (404), copertura dell'intero
        account (403), `chiave` su ogni sede (403)."""
        attore = await self.altrui._attore(conn, sessione)
        if account_id == attore.account_id:
            raise NonConsentito("auto_gestione", account_id)
        b = await self.altrui.servizio._bersaglio(conn, attore, account_id, blocca=False)
        if b.ruolo != OPERATORE:  # solo l'operatore ha dispositivi: per questa risorsa non esiste
            raise NonTrovato("bersaglio_non_operatore", b.id)
        visibili = b.site_ids & attore.site_ids
        if not b.site_ids <= attore.site_ids:
            raise NonConsentito("ambito_insufficiente", b.id, visibili)
        if not all(permessi.consentito(attore, chiave, s) for s in b.site_ids):
            raise NonConsentito("permesso_negato", b.id, visibili, chiave)
        return attore, b

    async def _bersaglio(
        self,
        conn: AsyncConnection,
        sessione: Sessione,
        account_id: uuid.UUID,
        *,
        blocca: bool,
        chiave: str = CH_ORDINARI,
    ) -> tuple[Attore, Bersaglio]:
        """Come `ServizioSessioniAltrui._bersaglio`: il lock sul bersaglio solo dopo l'autorizzazione senza
        lock, poi si rilegge e si ripete (le sedi commesse durante l'attesa contano)."""
        attore, b = await self._valuta(conn, sessione, account_id, chiave)
        if not blocca:
            return attore, b
        riga = await conn.execute(
            text("SELECT id FROM account WHERE tenant_id = :t AND id = :id FOR NO KEY UPDATE"),
            {"t": attore.tenant_id, "id": account_id},
        )
        if riga.one_or_none() is None:
            raise NonTrovato
        return await self._valuta(conn, sessione, account_id, chiave)

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: Attore,
        azione: str,
        b: Bersaglio,
        dispositivo: uuid.UUID | None = None,
        motivo: str = "",
    ) -> None:
        """Audit nella transazione del fatto (W-SEC-009). Per la revoca il bersaglio e il dispositivo
        (`target_type = device`) e l'account e il soggetto; per l'elenco il bersaglio e l'account."""
        evento = evento_audit(
            attore,
            azione,
            "consentito",
            b.id if dispositivo is None else dispositivo,
            b.site_ids & attore.site_ids,
            motivo,
            oggetto="device",
            tipo="account" if dispositivo is None else "device",
            soggetto=b.id,
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    async def elenca(self, sessione: Sessione, account_id: uuid.UUID) -> ElencoDispositiviAccount:
        async with (
            registra_negazioni(self.registro, sessione, A_ELENCO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, b = await self._bersaglio(conn, sessione, account_id, blocca=False)
            righe = (
                await conn.execute(_ELENCO, {"t": attore.tenant_id, "a": b.id, "limite": LIMITE_ELENCO + 1})
            ).all()
            await self._audit(conn, attore, A_ELENCO, b)
        return ElencoDispositiviAccount(
            truncated=len(righe) > LIMITE_ELENCO, items=[_vista(tuple(r)) for r in righe[:LIMITE_ELENCO]]
        )

    async def revoca(
        self,
        sessione: Sessione,
        account_id: uuid.UUID,
        dispositivo: uuid.UUID,
        dati: RichiestaRevocaDispositivo,
    ) -> DispositivoAccount:
        """Revoca il dispositivo (motivo `admin`) con sessioni e titoli. Idempotente. Dispositivo di un altro
        account o inesistente: 404 uniforme. Su stallo si ripete la sola transazione."""
        tenant, chiuse, esito = await ripeti_su_stallo(
            lambda: self._revoca(sessione, account_id, dispositivo, dati)
        )
        await self.titolo.notifica_chiuse(tenant, chiuse)  # fuori dalla ripetizione: una sola volta
        return esito

    async def _revoca(
        self,
        sessione: Sessione,
        account_id: uuid.UUID,
        dispositivo: uuid.UUID,
        dati: RichiestaRevocaDispositivo,
    ) -> tuple[uuid.UUID, list[uuid.UUID], DispositivoAccount]:
        async with (
            registra_negazioni(self.registro, sessione, A_REVOCA, "device"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, b = await self._bersaglio(conn, sessione, account_id, blocca=True)
            ora, chiuse = await self.titolo.chiudi_dispositivo(
                conn, attore.tenant_id, b.id, dispositivo, attore.account_id, "admin", self.orologio()
            )  # dispositivo di un altro account: 404 (l'audit della negazione e del `registra_negazioni`)
            if ora or chiuse:  # niente di nuovo, niente audit
                await self._audit(conn, attore, A_REVOCA, b, dispositivo, dati.reason_code)
            riga = (await conn.execute(_UNO, {"t": attore.tenant_id, "a": b.id, "d": dispositivo})).one()
        return attore.tenant_id, chiuse, _vista(tuple(riga))

    async def wipe(
        self,
        sessione: Sessione,
        account_id: uuid.UUID,
        dispositivo: uuid.UUID,
        dati: RichiestaWipeDispositivo,
    ) -> DispositivoAccount:
        """Chiede la cancellazione remota del dispositivo. Idempotente e non annullabile. Dispositivo di un
        altro account o inesistente: 404 uniforme. Su stallo si ripete la sola transazione."""
        tenant, limitate, esito = await ripeti_su_stallo(
            lambda: self._wipe(sessione, account_id, dispositivo, dati)
        )
        await self.titolo.notifica_chiuse(tenant, limitate, wipe=True)  # dopo il commit, una volta sola
        return esito

    async def _wipe(
        self,
        sessione: Sessione,
        account_id: uuid.UUID,
        dispositivo: uuid.UUID,
        dati: RichiestaWipeDispositivo,
    ) -> tuple[uuid.UUID, list[uuid.UUID], DispositivoAccount]:
        limitate: list[uuid.UUID] = []
        async with (
            registra_negazioni(self.registro, sessione, A_WIPE, "device"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, b = await self._bersaglio(conn, sessione, account_id, blocca=True, chiave=CH_WIPE)
            parametri = {"t": attore.tenant_id, "a": b.id, "d": dispositivo}
            esistente = (await conn.execute(_BLOCCA_WIPE, parametri)).one_or_none()
            if esistente is None:  # altrui o inesistente: 404 uniforme
                raise NonTrovato("dispositivo_non_disponibile", dispositivo)
            if esistente[0] is None:  # prima richiesta: le successive non scrivono ne notificano
                ora = self.orologio()
                await self.titolo.chiudi_dispositivo(
                    conn, attore.tenant_id, b.id, dispositivo, attore.account_id, "admin", ora,
                    chiudi_sessioni=False,
                )  # fmt: skip
                await conn.execute(_RICHIEDI_WIPE, parametri | {"now": ora, "by": attore.account_id})
                await self._audit(conn, attore, A_WIPE, b, dispositivo, dati.reason_code)
                par = {"t": attore.tenant_id, "d": dispositivo, "now": ora}
                limitate = [r[0] for r in await conn.execute(SESSIONI_LEGATE, par)]
            riga = (await conn.execute(_UNO, parametri)).one()
        return attore.tenant_id, limitate, _vista(tuple(riga))
