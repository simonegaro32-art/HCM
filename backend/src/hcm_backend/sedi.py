"""Sede operativa attiva della sessione (W-HUB-016; REQ-HUB-016, CA-HUB-016-01; HCM-08 API-002).

Una sola sede alla volta (hub D/A). Il contesto vive lato server, nella colonna `session.context_site_id`
(migrazione 0016): non e un header, non e nel ticket, non si fida del client. Regole:

- `POST /me/context`: solo D/A (O: 403). La sede deve stare nell'ambito dell'attore riletto dal database;
  una sede di un'altra azienda, inesistente o fuori ambito da' lo stesso 404 uniforme. Il contesto non amplia
  i permessi: l'ambito resta quello dell'account, ricalcolato a ogni richiesta.
- Guardia di sede (`verifica`) per ogni rotta `S` (`/tenants/{t}/sites/{s}/...`): la sede del percorso deve
  stare fra le sedi dell'attore (altrimenti 404 uniforme con audit) E coincidere con il contesto della
  sessione (altrimenti 409 `contesto_sede_diverso`). Nessun contesto = 409 (fail closed). Il valore del
  percorso non arriva a SQL ne a servizi, se non dopo questo confronto.
- Il contesto vale solo se la sede e ancora nell'ambito dell'account: una sede tolta (revoca dell'ambito)
  rende il contesto non valido senza altre scritture. Cade con la revoca o la scadenza della sessione (DEC-36:
  la riga di sessione non vale piu e nessuna colonna cambia piu).
- LIMITE TOCTOU: `sessione_sede` (dipendenza FastAPI) verifica in una transazione propria, CHIUSA prima che il
  gestore parta: fra la verifica e la scrittura il contesto o l'ambito possono cambiare (altra scheda, revoca
  dell'ambito). Le rotte che SCRIVONO DEVONO quindi richiamare `verifica_in(conn, sede, adesso)` nella
  PROPRIA transazione, sulla stessa connessione della scrittura, prima di scrivere: rilegge ambito e contesto
  della sessione e fallisce (404/409/401) senza effetti. Il test architetturale lo impone alle rotte di prova.
  Anche cosi resta una finestra fra la lettura e il commit sotto READ COMMITTED (nessun blocco di riga sulla
  sessione): e un residuo dichiarato nel README.
- Audit con codici fissi e senza dati personali: `sede.contesto_imposta` (consentito, con `scope_site_id`),
  negazioni con motivo fisso.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, errori, identita
from hcm_backend.realtime import Sessione

A_CONTESTO = "sede.contesto_imposta"
A_ELENCO = "sede.elenco"
A_PREFISSO_GUARDIA = "sede."
RUOLI_HUB = (identita.DIREZIONE, identita.AMMINISTRATIVO)

_SEDI = text(
    "SELECT s.id, s.code, s.name, s.timezone FROM site s "
    "JOIN account_site_scope x ON x.tenant_id = s.tenant_id AND x.site_id = s.id "
    "WHERE s.tenant_id = :t AND x.account_id = :a AND x.revoked_at IS NULL ORDER BY s.code, s.id"
)
_AZIENDA = text("SELECT name FROM tenant WHERE id = :t")
_LEGGI = text("SELECT context_site_id FROM session WHERE tenant_id = :t AND id = :s AND account_id = :a")
_IMPOSTA = text(
    "UPDATE session SET context_site_id = :site WHERE tenant_id = :t AND id = :s AND account_id = :a "
    "AND revoked_at IS NULL AND absolute_expires_at > :now"
)


class SedePubblica(BaseModel):
    """Una sede dell'ambito dell'attore (mai di altre aziende)."""

    id: uuid.UUID
    code: str
    name: str
    timezone: str


class ElencoSedi(BaseModel):
    items: list[SedePubblica]


class RichiestaContesto(BaseModel):
    """Corpo di `POST /me/context`: la sola sede. L'azienda e quella della sessione."""

    model_config = ConfigDict(extra="forbid")

    site_id: Annotated[uuid.UUID, Field(description="Sede operativa da rendere attiva per la sessione")]


class ContestoPubblico(BaseModel):
    site_id: uuid.UUID


@dataclass(frozen=True)
class SedeAttiva:
    """Esito della guardia: l'identita e la sola sede verificata (nell'ambito e uguale al contesto).

    ATTENZIONE: la verifica e avvenuta in una transazione gia chiusa (TOCTOU). Un gestore che scrive DEVE
    richiamare `verifica_in(conn, sede, adesso)` nella propria transazione, sulla connessione della scrittura,
    prima di ogni scrittura. Il solo possesso di una `SedeAttiva` non autorizza la scrittura."""

    sessione: Sessione
    site_id: uuid.UUID


class ContestoSedeDiverso(account.ConflittoRisorsa):
    """409: la sede del percorso non e la sede attiva della sessione (o non ce n'e una)."""

    voce = errori.CONTESTO_SEDE_DIVERSO


async def sedi_attore(conn: AsyncConnection, attore: identita.Attore) -> list[SedePubblica]:
    """Le sedi nell'ambito attuale dell'attore, nello stesso contesto RLS (altre aziende: invisibili)."""
    righe = await conn.execute(_SEDI, {"t": attore.tenant_id, "a": attore.account_id})
    return [SedePubblica(id=r[0], code=str(r[1]), name=str(r[2]), timezone=str(r[3])) for r in righe]


async def nome_azienda(conn: AsyncConnection, attore: identita.Attore) -> str:
    riga = (await conn.execute(_AZIENDA, {"t": attore.tenant_id})).one_or_none()
    return "" if riga is None else str(riga[0])


async def contesto_attivo(
    conn: AsyncConnection, sessione: Sessione, attore: identita.Attore
) -> uuid.UUID | None:
    """Sede attiva della sessione, solo se e ancora nell'ambito dell'attore (altrimenti None: fail closed)."""
    sid = identita.id_sessione(sessione)
    if sid is None:
        return None
    riga = (
        await conn.execute(_LEGGI, {"t": attore.tenant_id, "s": sid, "a": attore.account_id})
    ).one_or_none()
    scelta = None if riga is None else riga[0]
    return scelta if scelta is not None and scelta in attore.site_ids else None


async def verifica_in(conn: AsyncConnection, sede: SedeAttiva, adesso: datetime) -> identita.Attore:
    """Rilegge nella transazione del chiamante (stessa connessione della scrittura) ambito e contesto.

    Il contesto RLS della connessione e quello di `sede.sessione`. Solleva `NonAutenticato` (sessione non piu
    valida), `NonConsentito` (ruolo fuori da D/A, U7: 403), `NonTrovato` (sede fuori ambito: 404 uniforme) o
    `ContestoSedeDiverso` (409). Restituisce l'attore riletto. Aprire la transazione DOPO
    `registra_negazioni` come fanno i servizi, cosi la negazione ha il suo audit."""
    attore = await identita.carica_attore(conn, sede.sessione, adesso)
    if attore is None:
        raise account.NonAutenticato("sessione_non_valida")
    if attore.ruolo not in RUOLI_HUB:  # U7: fuori dall'hub D/A la sede non si sceglie: 403, non 409
        raise account.NonConsentito("ruolo_non_consentito")
    if sede.site_id not in attore.site_ids:
        raise account.NonTrovato("sede_non_disponibile")
    if await contesto_attivo(conn, sede.sessione, attore) != sede.site_id:
        raise ContestoSedeDiverso("contesto_sede_diverso", None, {sede.site_id})
    return attore


class ServizioSedi:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    async def _attore(self, conn: AsyncConnection, sessione: Sessione) -> identita.Attore:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        return attore

    async def elenco(self, sessione: Sessione) -> ElencoSedi:
        """`GET T/sites` (D/A): solo le sedi dell'ambito dell'attore."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if attore.ruolo not in RUOLI_HUB:
                raise account.NonConsentito("ruolo_non_consentito")
            return ElencoSedi(items=await sedi_attore(conn, attore))

    async def imposta_contesto(self, sessione: Sessione, site_id: uuid.UUID) -> ContestoPubblico:
        """`POST /me/context` (D/A): sede attiva della sola sessione corrente."""
        sid = identita.id_sessione(sessione)
        async with (
            account.registra_negazioni(self.registro, sessione, A_CONTESTO, "session"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if sid is None:
                raise account.NonAutenticato("sessione_non_valida")
            if attore.ruolo not in RUOLI_HUB:
                raise account.NonConsentito("ruolo_non_consentito", sid)
            if site_id not in attore.site_ids:  # altra azienda, inesistente, fuori ambito: stesso 404
                raise account.NonTrovato("sede_non_disponibile", sid)
            esito = await conn.execute(
                _IMPOSTA,
                {
                    "site": site_id,
                    "t": attore.tenant_id,
                    "s": sid,
                    "a": attore.account_id,
                    "now": self.orologio(),
                },
            )
            if not esito.rowcount:  # revocata o scaduta fra la verifica e la scrittura
                raise account.NonAutenticato("sessione_non_valida")
            evento = account.evento_audit(
                attore, A_CONTESTO, "consentito", sid, [site_id], tipo="session", soggetto=attore.account_id
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
        return ContestoPubblico(site_id=site_id)

    async def verifica(self, sessione: Sessione, site_id: uuid.UUID, operazione: str) -> None:
        """Guardia delle rotte `S`: sede nell'ambito (404) e uguale al contesto della sessione (409)."""
        async with (
            account.registra_negazioni(self.registro, sessione, f"{A_PREFISSO_GUARDIA}{operazione}"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await verifica_in(conn, SedeAttiva(sessione, site_id), self.orologio())
