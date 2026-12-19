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

import unicodedata
import uuid
import zoneinfo
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from functools import lru_cache
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, errori, identita, parametri, permessi
from hcm_backend.realtime import Sessione

A_CONTESTO = "sede.contesto_imposta"
A_ELENCO = "sede.elenco"
A_CREA = "sede.crea"  # W-CFG-002
A_AGGIORNA = "sede.aggiorna"  # W-CFG-002
A_DETTAGLIO = "sede.dettaglio"  # W-CFG-004
A_AMBITO_ESTESO = "sede.ambito_esteso"  # DEC-66: Direzione con mandato su tutta l'azienda
CH_SEDI = "configurazione.azienda_sedi"  # PER-052 (D `S`, A `Dg`, O `-`)
_CODICE_SEDE = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"
A_PREFISSO_GUARDIA = "sede."
RUOLI_HUB = (identita.DIREZIONE, identita.AMMINISTRATIVO)

_SEDI = text(
    "SELECT s.id, s.code, s.name, s.timezone FROM site s "
    "JOIN account_site_scope x ON x.tenant_id = s.tenant_id AND x.site_id = s.id "
    "WHERE s.tenant_id = :t AND x.account_id = :a AND x.revoked_at IS NULL ORDER BY s.code, s.id"
)
_AZIENDA = text("SELECT name FROM tenant WHERE id = :t")
_CREA = text(
    "INSERT INTO site (tenant_id, code, name, timezone, address) VALUES (:t, :code, :name, :tz, :addr) "
    "RETURNING id, code, name, timezone, address, version"
)
_AMBITO = text(
    "INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_at, granted_by) "
    "VALUES (:t, :a, :s, :now, :by)"
)
# Direzioni attive con ambito non revocato su TUTTE le sedi esistenti (mandato su tutta l'azienda), da
# leggere PRIMA di inserire la nuova sede. Mandato parziale, Amministrativi e Operatori: mai.
_DIREZIONI_PIENE = text(
    "SELECT a.id FROM account a WHERE a.tenant_id = :t AND a.role_code = :ruolo AND a.status = :attivo "
    "AND NOT EXISTS (SELECT 1 FROM site x WHERE x.tenant_id = a.tenant_id AND NOT EXISTS ("
    "SELECT 1 FROM account_site_scope c WHERE c.tenant_id = a.tenant_id AND c.account_id = a.id "
    "AND c.site_id = x.id AND c.revoked_at IS NULL)) ORDER BY a.id"
)
_COLONNE_SEDE = (
    "id, code, name, timezone, address, version, coordinates[0], coordinates[1], coordinates_quality"
)
_LEGGI_SEDE = text(f"SELECT {_COLONNE_SEDE} FROM site WHERE tenant_id = :t AND id = :s FOR UPDATE")  # noqa: S608
_LEGGI_SEDE_LETTURA = text(f"SELECT {_COLONNE_SEDE} FROM site WHERE tenant_id = :t AND id = :s")  # noqa: S608
_AGGIORNA = text(
    "UPDATE site SET name = :name, timezone = :tz, address = :addr, "  # noqa: S608
    "coordinates = CASE WHEN CAST(:cx AS double precision) IS NULL THEN NULL "
    "ELSE point(CAST(:cx AS double precision), CAST(:cy AS double precision)) END, "
    "coordinates_quality = :cq WHERE tenant_id = :t AND id = :s "
    f"RETURNING {_COLONNE_SEDE}"
)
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


def _testo_pulito(v: str) -> str:
    normale = unicodedata.normalize("NFKC", v).strip()
    if not normale or any(unicodedata.category(c).startswith("C") for c in normale):
        raise ValueError("testo non ammesso")
    return normale


# Voci presenti in alcune installazioni di zoneinfo che non sono fusi veri (localtime = fuso del server).
_NON_FUSI = frozenset({"localtime", "posixrules", "Factory"})


@lru_cache(maxsize=1)
def _fusi_noti() -> frozenset[str]:
    """Nomi IANA (calcolati una volta): niente `posix/...`, `right/...`, `localtime`, `Factory` e simili."""
    return frozenset(zoneinfo.available_timezones() - _NON_FUSI)


def _fuso_valido(v: str) -> str:
    if (
        v not in _fusi_noti()
    ):  # nome inesistente, fuori forma o alias di percorso: stesso rifiuto, mai il valore
        raise ValueError("fuso orario non valido")
    return v


class CreaSede(BaseModel):
    """Corpo di `POST T/sites` (W-CFG-002): codice (immutabile), nome, fuso, indirizzo. Campi ignoti: 422."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=32, pattern=_CODICE_SEDE)
    name: str = Field(min_length=1, max_length=120)
    timezone: str = Field(min_length=1, max_length=64)
    address: str | None = Field(default=None, min_length=1, max_length=200)

    @field_validator("name", "address")
    @classmethod
    def _testo(cls, v: str | None) -> str | None:
        return None if v is None else _testo_pulito(v)

    @field_validator("timezone")
    @classmethod
    def _fuso(cls, v: str) -> str:
        return _fuso_valido(v)


class SedeCoordinate(BaseModel):
    """Coordinate facoltative della sede e loro qualita (DEC-98 p.2): `x` gradi est, `y` gradi nord. Senza
    coordinate di sede o domicilio la ricerca di slot chiude con DATA_UNAVAILABLE, mai con viaggi a zero."""

    model_config = ConfigDict(extra="forbid")

    x: float = Field(ge=-180, le=180, allow_inf_nan=False)
    y: float = Field(ge=-90, le=90, allow_inf_nan=False)
    quality: Literal["manuale", "alta", "media", "bassa"]


class ModificaSede(BaseModel):
    """Corpo di `PATCH S`: nome, fuso, indirizzo (null toglie l'indirizzo). Il codice non si cambia: un campo
    `code` e un campo ignoto (422). Almeno un campo."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    timezone: str | None = Field(default=None, min_length=1, max_length=64)
    address: str | None = Field(default=None, min_length=1, max_length=200)
    coordinates: SedeCoordinate | None = None

    @field_validator("name", "address")
    @classmethod
    def _testo(cls, v: str | None) -> str | None:
        return None if v is None else _testo_pulito(v)

    @field_validator("timezone")
    @classmethod
    def _fuso(cls, v: str | None) -> str | None:
        return None if v is None else _fuso_valido(v)

    @model_validator(mode="after")
    def _almeno_un_campo(self) -> ModificaSede:
        if not self.model_fields_set:
            raise ValueError("nessun campo da modificare")
        if ("name" in self.model_fields_set and self.name is None) or (
            "timezone" in self.model_fields_set and self.timezone is None
        ):
            raise ValueError("nome e fuso non si tolgono")
        return self


class SedeDettaglio(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    timezone: str
    address: str | None
    version: int
    coordinates: SedeCoordinate | None = None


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

    async def dettaglio(self, sessione: Sessione, sede: uuid.UUID) -> SedeDettaglio:
        """`GET S` (W-CFG-004): dettaglio con `version`. Dopo la guardia di sede; D, o A con la delega di
        configurazione su quella sede (stessa regola di `PATCH S`). Nessuna scrittura."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_DETTAGLIO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if attore.ruolo not in RUOLI_HUB:
                raise account.NonConsentito("ruolo_non_consentito", None, {sede}, CH_SEDI)
            if sede not in attore.site_ids:
                raise account.NonTrovato("sede_non_disponibile")
            if not permessi.consentito(attore, CH_SEDI, sede):
                raise account.NonConsentito("permesso_negato", None, {sede}, CH_SEDI)
            riga = (await conn.execute(_LEGGI_SEDE_LETTURA, {"t": attore.tenant_id, "s": sede})).one_or_none()
            if riga is None:
                raise account.NonTrovato("sede_non_disponibile")
            return _dettaglio(riga)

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

    @asynccontextmanager
    async def scrittura(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        """Transazione di una scrittura di sede (`PATCH S`): audit di ogni negazione dopo il rollback. Il
        gestore RILEGGE la sede con `verifica_in` su questa connessione prima di scrivere (TOCTOU)."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    async def crea_sede(self, sessione: Sessione, dati: CreaSede) -> SedeDettaglio:
        """`POST T/sites` (D9 c, DEC-66): solo la Direzione, con `configurazione.azienda_sedi` su TUTTE le
        sedi dell'azienda. Nella stessa transazione la nuova sede va a chi crea e alle altre Direzioni attive
        con ambito su tutte le sedi esistenti (mandato su tutta l'azienda); mandato parziale, Amministrativi e
        Operatori restano com'erano. Lock consultivo per azienda (lo stesso dei parametri): nessun valore
        aziendale scritto in parallelo da chi non copre piu tutte le sedi. Codice gia usato (anche con
        maiuscole diverse): 409."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_CREA),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await parametri.blocca_azienda(conn, sessione.tenant_id)  # prima di rileggere le sedi
            attore = await self._attore(conn, sessione)
            if attore.ruolo != identita.DIREZIONE:
                raise account.NonConsentito("ruolo_non_consentito", None, None, CH_SEDI)
            tutte = attore.sedi_azienda
            if not tutte or not all(permessi.consentito(attore, CH_SEDI, s) for s in tutte):
                raise account.NonConsentito("permesso_negato", None, None, CH_SEDI)
            adesso = self.orologio()
            piene = [
                r[0]
                for r in await conn.execute(
                    _DIREZIONI_PIENE,
                    {"t": attore.tenant_id, "ruolo": identita.DIREZIONE, "attivo": identita.ATTIVO},
                )
            ]
            destinatari = sorted({*piene, attore.account_id}, key=str)
            try:
                riga = (
                    await conn.execute(
                        _CREA,
                        {
                            "t": attore.tenant_id,
                            "code": dati.code,
                            "name": dati.name,
                            "tz": dati.timezone,
                            "addr": dati.address,
                        },
                    )
                ).one()
                for destinatario in destinatari:
                    await conn.execute(
                        _AMBITO,
                        {
                            "t": attore.tenant_id,
                            "a": destinatario,
                            "s": riga[0],
                            "now": adesso,
                            "by": attore.account_id,
                        },
                    )
            except IntegrityError as exc:
                if getattr(exc.orig, "sqlstate", None) == "23505":
                    raise account.ConflittoRisorsa("codice_sede_esistente", None, None, CH_SEDI) from exc
                raise
            evento = account.evento_audit(
                attore, A_CREA, "consentito", riga[0], [riga[0]], oggetto=CH_SEDI, tipo="site"
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            for destinatario in destinatari:
                if destinatario == attore.account_id:
                    continue
                esteso = account.evento_audit(
                    attore,
                    A_AMBITO_ESTESO,
                    "consentito",
                    destinatario,
                    [riga[0]],
                    oggetto=CH_SEDI,
                    tipo="account",
                    soggetto=destinatario,
                )
                if esteso is not None:
                    await self.registro.registra(esteso, conn)
        return _dettaglio(riga)

    async def modifica_sede(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        dati: ModificaSede,
        versione: int,
    ) -> SedeDettaglio:
        """`PATCH S`. `attore` e quello riletto da `verifica_in` su QUESTA connessione (stessa transazione
        della scrittura). Direzione, o Amministrativo con la delega di configurazione su quella sede."""
        if not permessi.consentito(attore, CH_SEDI, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_SEDI)
        attuale = (
            await conn.execute(_LEGGI_SEDE, {"t": attore.tenant_id, "s": sede})
        ).one_or_none()  # FOR UPDATE: la versione letta e quella che si scrive
        if attuale is None:
            raise account.NonTrovato("sede_non_disponibile")
        if int(attuale[5]) != versione:
            raise account.VersioneDiversa("versione_diversa", None, {sede}, CH_SEDI)
        campi = dati.model_fields_set
        riga = (
            await conn.execute(
                _AGGIORNA,
                {
                    "t": attore.tenant_id,
                    "s": sede,
                    "name": dati.name if "name" in campi else attuale[2],
                    "tz": dati.timezone if "timezone" in campi else attuale[3],
                    "addr": dati.address if "address" in campi else attuale[4],
                    "cx": (dati.coordinates.x if dati.coordinates else None)
                    if "coordinates" in campi
                    else attuale[6],
                    "cy": (dati.coordinates.y if dati.coordinates else None)
                    if "coordinates" in campi
                    else attuale[7],
                    "cq": (dati.coordinates.quality if dati.coordinates else None)
                    if "coordinates" in campi
                    else attuale[8],
                },
            )
        ).one()
        evento = account.evento_audit(
            attore, A_AGGIORNA, "consentito", sede, [sede], oggetto=CH_SEDI, tipo="site"
        )
        if evento is not None:
            await self.registro.registra(evento, conn)
        return _dettaglio(riga)


def _dettaglio(riga: Any) -> SedeDettaglio:
    dettaglio = SedeDettaglio(
        id=riga[0],
        code=str(riga[1]),
        name=str(riga[2]),
        timezone=str(riga[3]),
        address=riga[4],
        version=riga[5],
    )
    if len(riga) >= 9 and riga[6] is not None:
        # impostato solo se presente: con `response_model_exclude_unset` la risposta di una sede senza
        # coordinate ha la stessa forma di prima
        dettaglio.coordinates = SedeCoordinate(x=riga[6], y=riga[7], quality=riga[8])
    return dettaglio
