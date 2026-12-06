"""Sessioni di altri account gestite da A e D (W-SEC-006; REQ-SEC-006, CA-SEC-006-01; TV-SEC-006).

HCM-04 PER-011/012/013 (sessioni proprie, degli ordinari, della Direzione), 3.6 (nessun potere cross-scope),
SEC-POL-011; HCM-08 API-006. Riusa il ciclo di vita di W-SEC-004 (`ServizioSessioni`: notifica ai WebSocket,
`hcm.revoche`) e il perimetro di W-SEC-002 (`ServizioAccount._bersaglio`: bersaglio fuori ambito o non
gestibile = 404). Nessuna migrazione: la tabella `session` ammette gia `revoked_reason = 'admin'`.

Chi gestisce chi (come W-SEC-002): D gestisce D, A, O; A gestisce A e O (un D per lui non esiste: 404); O
nessuno (403 prima di leggere il bersaglio). Mai su se stessi (403 `auto_gestione`: per le proprie sessioni
ci sono le rotte `/me`). L'account deve stare per intero nell'ambito dell'attore: copertura parziale = 403
`ambito_insufficiente` (nessun potere cross-scope).

Chiave di permesso: `sessioni.ordinari.gestire` (bersaglio A o O) oppure `sessioni.direzione.gestire`
(bersaglio D), valutata dall'attore su OGNI sede del bersaglio (`permessi.consentito`: un deny la toglie).
NON si usa `account.ordinari.gestire` (SEC-POL-011): un deny sulla gestione degli account non deve impedire
di chiudere la sessione rubata di un collega. Il catalogo non e cambiato.

Revoca: la riga dell'account bersaglio e bloccata (`FOR NO KEY UPDATE`, come il cambio di sede e di
stato), poi attore e bersaglio si rileggono (le sedi commesse durante l'attesa contano) e l'UPDATE delle
sessioni parte nella stessa transazione, con `revoked_reason = 'admin'` e `revoked_by` = attore.
Il rinnovo del refresh blocca la riga della sessione (`FOR UPDATE`): o vince la revoca (il rinnovo riceve
il 401 uniforme) o vince il rinnovo (la revoca poi chiude la sessione ruotata). `auth_revision` non
cambia: gli altri ticket dell'account, cioe le altre sessioni, restano validi. Dopo il commit: audit, poi
notifica (chiusura dei WebSocket qui e, via `hcm.revoche`, sulle altre repliche).

Risposte: 404 uniforme per account assente, fuori ambito, non gestibile o di un altro tenant e per sessione
di un altro account, scaduta, gia chiusa o decaduta (si elencano solo le attive); 403 per ruolo, auto,
copertura parziale, deny. L'audit riporta i motivi con codici fissi, mai input ne segreti.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import contesto, identita, permessi
from hcm_backend.account import (
    Bersaglio,
    NonAutenticato,
    NonConsentito,
    NonTrovato,
    Orologio,
    ServizioAccount,
    evento_audit,
    registra_negazioni,
)
from hcm_backend.identita import AMMINISTRATIVO, DIREZIONE, Attore
from hcm_backend.realtime import Sessione
from hcm_backend.sessioni import Revocate, ServizioSessioni

CH_ORDINARI = "sessioni.ordinari.gestire"  # PER-012
CH_DIREZIONE = "sessioni.direzione.gestire"  # PER-013

A_ELENCO = "sessioni.account.elenco"
A_REVOCA = "sessioni.account.revoca"
A_REVOCA_TUTTE = "sessioni.account.revoca_tutte"
LIMITE_ELENCO = 100

_BLOCCA = text("SELECT id FROM account WHERE tenant_id = :t AND id = :id FOR NO KEY UPDATE")
_ELENCO = text(
    "SELECT s.id, s.client_kind, s.device_label, s.issued_at, s.last_activity_at, s.absolute_expires_at "
    "FROM session s JOIN account a ON a.tenant_id = s.tenant_id AND a.id = s.account_id "
    "WHERE s.tenant_id = :t AND s.account_id = :a AND s.revoked_at IS NULL AND s.absolute_expires_at > :now "
    "AND s.auth_revision = a.auth_revision ORDER BY s.issued_at DESC, s.id LIMIT :limite"
)
_REVOCA_UNA = text(
    "UPDATE session s SET revoked_at = :now, revoked_reason = 'admin', revoked_by = :by "
    "FROM account a WHERE s.tenant_id = :t AND s.id = :s AND s.account_id = :a "
    "AND a.tenant_id = s.tenant_id AND a.id = s.account_id AND s.revoked_at IS NULL "
    "AND s.absolute_expires_at > :now AND s.auth_revision = a.auth_revision"
)
_REVOCA_TUTTE = text(
    "UPDATE session s SET revoked_at = :now, revoked_reason = 'admin', revoked_by = :by "
    "FROM account a WHERE s.tenant_id = :t AND s.account_id = :a "
    "AND a.tenant_id = s.tenant_id AND a.id = s.account_id AND s.revoked_at IS NULL "
    "AND s.absolute_expires_at > :now AND s.auth_revision = a.auth_revision"
)


class SessioneAccount(BaseModel):
    """Una sessione attiva di un altro account: mai digest, refresh, IP o User-Agent grezzo."""

    id: uuid.UUID
    client_kind: str
    device_label: str | None
    issued_at: datetime
    last_activity_at: datetime
    absolute_expires_at: datetime


class ElencoSessioniAccount(BaseModel):
    items: list[SessioneAccount]


class ServizioSessioniAltrui:
    """Elenco e revoca delle sessioni di un altro account, con le regole di W-SEC-002 e W-SEC-001."""

    def __init__(
        self, servizio: ServizioAccount, sessioni: ServizioSessioni, orologio: Orologio | None = None
    ) -> None:
        self.servizio = servizio
        self.sessioni = sessioni
        self.engine = servizio.engine
        self.registro = servizio.registro
        self.orologio = orologio or servizio.orologio

    async def _attore(self, conn: AsyncConnection, sessione: Sessione) -> Attore:
        """Attore attivo, D o A, riletto dal database. Un O non arriva mai a leggere il bersaglio."""
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise NonAutenticato("sessione_non_valida")
        if attore.ruolo not in (DIREZIONE, AMMINISTRATIVO):
            raise NonConsentito("ruolo_non_consentito")
        return attore

    async def _bersaglio(
        self, conn: AsyncConnection, sessione: Sessione, account_id: uuid.UUID, *, blocca: bool
    ) -> tuple[Attore, Bersaglio]:
        """Attore e bersaglio, in ordine: sessione e ruolo dell'attore (401, 403), se stessi (403), esistenza
        e ruolo gestibile (404), copertura dell'intero account (403), chiave su ogni sede (403).

        Con `blocca` la riga del bersaglio si blocca con un'istruzione a parte e SOLO DOPO si rileggono
        attore e bersaglio (nuova istantanea, READ COMMITTED): un cambio di sede o di stato commesso mentre
        si attendeva il lock e gia visibile, quindi la copertura vale sulle sedi di adesso."""
        attore = await self._attore(conn, sessione)
        if account_id == attore.account_id:
            raise NonConsentito("auto_gestione", account_id)
        if blocca:
            presente = (await conn.execute(_BLOCCA, {"t": attore.tenant_id, "id": account_id})).one_or_none()
            if presente is None:
                raise NonTrovato
            attore = await self._attore(conn, sessione)  # rilettura dopo il lock
        b = await self.servizio._bersaglio(conn, attore, account_id, blocca=False)
        visibili = b.site_ids & attore.site_ids
        if not b.site_ids <= attore.site_ids:
            raise NonConsentito("ambito_insufficiente", b.id, visibili)
        chiave = CH_DIREZIONE if b.ruolo == DIREZIONE else CH_ORDINARI
        if not all(permessi.consentito(attore, chiave, s) for s in b.site_ids):
            raise NonConsentito("permesso_negato", b.id, visibili, chiave)
        return attore, b

    def _audit(self, attore: Attore, azione: str, b: Bersaglio) -> None:
        evento = evento_audit(
            attore, azione, "consentito", b.id, b.site_ids & attore.site_ids, oggetto="session"
        )
        if evento is not None:
            self.registro.registra(evento)

    async def elenca(self, sessione: Sessione, account_id: uuid.UUID) -> ElencoSessioniAccount:
        async with (
            registra_negazioni(self.registro, sessione, A_ELENCO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, b = await self._bersaglio(conn, sessione, account_id, blocca=False)
            righe = (
                await conn.execute(
                    _ELENCO,
                    {"t": attore.tenant_id, "a": b.id, "now": self.orologio(), "limite": LIMITE_ELENCO},
                )
            ).all()
        self._audit(attore, A_ELENCO, b)
        return ElencoSessioniAccount(
            items=[
                SessioneAccount(
                    id=r[0],
                    client_kind=str(r[1]),
                    device_label=r[2],
                    issued_at=r[3],
                    last_activity_at=r[4],
                    absolute_expires_at=r[5],
                )
                for r in righe
            ]
        )

    async def revoca(self, sessione: Sessione, account_id: uuid.UUID, session_id: uuid.UUID) -> None:
        """Revoca UNA sessione dell'account. Sessione di un altro account, scaduta, chiusa o decaduta: 404."""
        async with (
            registra_negazioni(self.registro, sessione, A_REVOCA),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, b = await self._bersaglio(conn, sessione, account_id, blocca=True)
            r = await conn.execute(
                _REVOCA_UNA,
                {"t": attore.tenant_id, "a": b.id, "s": session_id, "now": self.orologio(),
                 "by": attore.account_id},
            )  # fmt: skip
            if not r.rowcount:
                raise NonTrovato("sessione_non_disponibile", b.id, b.site_ids & attore.site_ids)
        self._audit(attore, A_REVOCA, b)  # prima della notifica
        await self.sessioni._notifica(attore.tenant_id, session_id)

    async def revoca_tutte(self, sessione: Sessione, account_id: uuid.UUID) -> Revocate:
        """Revoca tutte le sessioni attive dell'account; ripetuta, `revoked` e 0."""
        async with (
            registra_negazioni(self.registro, sessione, A_REVOCA_TUTTE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, b = await self._bersaglio(conn, sessione, account_id, blocca=True)
            r = await conn.execute(
                _REVOCA_TUTTE,
                {"t": attore.tenant_id, "a": b.id, "now": self.orologio(), "by": attore.account_id},
            )
        self._audit(attore, A_REVOCA_TUTTE, b)
        await self.sessioni._notifica(attore.tenant_id, None, b.id, None)
        return Revocate(revoked=r.rowcount)
