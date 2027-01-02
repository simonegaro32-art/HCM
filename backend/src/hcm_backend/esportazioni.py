"""Esportazioni operative dell'hub e loro modelli (W-HUB-013; REQ-HUB-013, CA-HUB-013-01; HCM-04 PER-039, SEC-POL-004, SEC-POL-021;
HCM-08 `S/exports`, `S/export-templates`; HCM-09 UI-VIS-13; DEC-209…211; DoR M10 §9).

- Solo la sede attiva, solo a richiesta, solo cio che l'account vede gia nell'hub: PER-039 piu il permesso di ogni elenco e, dove serve,
  di ogni colonna. Un nome, un indirizzo o un messaggio che non si puo leggere non si puo nemmeno esportare.
- Il file si scrive subito e si consegna a chi l'ha chiesto: sul server non ne resta una copia, quindi niente da proteggere, da far scadere
  o da riaprire dopo che un permesso e stato tolto (API-T41). Oltre il limite di righe non si tronca: si chiede di restringere.
- Registro di sicurezza: chi, quando, sede, elenco e formato; mai colonne, filtri o righe. Gli elenchi con dati di persone contano per
  l'avviso `export_anomalo`, che non blocca niente.
- Un modello e personale e ricorda solo le scelte. Vale in ogni sede di chi l'ha salvato: le righe sono sempre della sede attiva
  (GX-HUB-013). Operatore e veicolo, che sono di una sede, non si ricordano. Salvarlo non avvia e non manda niente.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import asyncio
import re
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Annotated, Any, Literal, get_args
from zoneinfo import ZoneInfo

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.exc import TimeoutError as AttesaConnessione
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import (
    account,
    audit,
    avvisi,
    contesto,
    documento,
    identita,
    messaggi,
    osservabilita,
    permessi,
    sedi,
    visite,
)
from hcm_backend import esportazioni_dati as dati_
from hcm_backend import esportazioni_testi as parole
from hcm_backend.esportazioni_dati import REGISTRO, Filtro, Insieme

CH_ESPORTA = "operativo.ricerca.esportare"  # PER-039
A_ELENCHI = "esportazioni.elenchi"
A_ESPORTA = "esportazioni.file"
A_MODELLI = "esportazioni.modelli"
M_MODELLO = "modello_non_disponibile"
M_TROPPI = "troppi_modelli"
M_OCCUPATE = "esportazioni_occupate"
M_LENTA = "esportazione_troppo_lenta"
# VALORI PROVVISORI (TBD-22)
RIGHE_MASSIME = 5000
RIGHE_ANAGRAFICA = 20_000  # elenchi senza periodo: non si possono accorciare
GIORNI_MASSIMI = 366
COLONNE_PDF = 8  # di piu non si leggono su un foglio
MODELLI_MASSIMI = 20
INSIEME = 2  # per processo
ATTESA_S = 5.0
LETTURA_MS = 15_000

Periodo = Literal["oggi", "ultimi_7", "prossimi_7", "questo_mese", "mese_scorso"]
Codice = Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_]{0,39}$")]
Nome = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class _Chiuso(BaseModel):
    model_config = ConfigDict(extra="forbid")


class EspFiltriModello(_Chiuso):
    """Ogni elenco ammette solo i suoi (`filters` nell'elenco degli elenchi)."""

    visit_state: Literal["da_eseguire", "arrivata", "in_corso", "completata", "interrotta", "non_eseguita", "annullata"] | None = None  # fmt: skip
    priority: Literal["ordinaria", "urgente"] | None = None
    service_id: uuid.UUID | None = None
    status: Literal["attivo", "non_attivo"] | None = None
    qualification_id: uuid.UUID | None = None
    event_type: Annotated[str, StringConstraints(pattern=r"^[a-z][a-z0-9_.]{2,63}$")] | None = None
    channel: Literal["sede", "annuncio"] | None = None


class EspFiltri(EspFiltriModello):
    operator_id: uuid.UUID | None = None
    vehicle_id: uuid.UUID | None = None


class _Scelte(_Chiuso):
    dataset: Insieme
    # nell'ordine in cui si vogliono
    columns: list[Codice] = Field(min_length=1, max_length=20)
    format: documento.Formato

    @field_validator("columns")
    @classmethod
    def _uniche(cls, v: list[str]) -> list[str]:
        if len(set(v)) != len(v):
            raise ValueError("colonna ripetuta")
        return v

    def _controlla(self, filtri: EspFiltriModello) -> None:
        d = REGISTRO[self.dataset]
        if not set(self.columns) <= set(d.colonne):
            raise ValueError("colonna non prevista per questo elenco")
        if not {k for k, v in filtri if v is not None} <= set(d.filtri):
            raise ValueError("filtro non previsto per questo elenco")
        if self.format == "pdf" and len(self.columns) > COLONNE_PDF:
            raise ValueError("troppe colonne per un PDF")


class EspRichiesta(_Scelte):
    """`period_start` e `period_end`: giorni della sede, compresi; solo per gli elenchi con un periodo (`needs_period`)."""

    filters: EspFiltri = EspFiltri()
    period_start: date | None = None
    period_end: date | None = None

    @model_validator(mode="after")
    def _intera(self) -> EspRichiesta:
        self._controlla(self.filters)
        if REGISTRO[self.dataset].periodo != (self.period_start is not None and self.period_end is not None) or (
            (self.period_start is None) != (self.period_end is None)
        ):  # fmt: skip
            raise ValueError("periodo mancante o non previsto")
        return self


class EspModelloScelte(_Scelte):
    """Un modello: solo le scelte. `period`: quello proposto, ricalcolato su oggi; null = si scelgono le date ogni volta."""

    label: Nome
    filters: EspFiltriModello = EspFiltriModello()
    period: Periodo | None = None

    @field_validator("label")
    @classmethod
    def _leggibile(cls, v: str) -> str:
        if any(not c.isprintable() for c in v):
            raise ValueError("caratteri non ammessi")
        return v

    @model_validator(mode="after")
    def _intero(self) -> EspModelloScelte:
        self._controlla(self.filters)
        if self.period is not None and not REGISTRO[self.dataset].periodo:
            raise ValueError("periodo non previsto")
        return self


class EspModello(EspModelloScelte):
    id: uuid.UUID
    version: int


class EspModelloInutile(BaseModel):
    """Ricorda qualcosa che il programma non ha piu: si puo solo eliminare."""

    id: uuid.UUID
    version: int
    label: str


class EspModelli(BaseModel):
    items: list[EspModello]
    unusable: list[EspModelloInutile]


class EspColonna(BaseModel):
    key: str
    label: str
    default: bool


class EspElenco(BaseModel):
    """Un elenco che chi chiama puo esportare in questa sede, con le sole colonne che puo leggere."""

    dataset: Insieme
    label: str
    columns: list[EspColonna]
    filters: list[Filtro]
    needs_period: bool
    max_rows: int
    note: str


class EspElenchi(BaseModel):
    items: list[EspElenco]
    max_days: int
    max_pdf_columns: int


class EsportazioniOccupate(account.ErroreAccount):
    status = 503
    voce = (M_OCCUPATE, "Altre esportazioni sono in corso: riprovare tra poco")


class EsportazioneTroppoLenta(account.ErroreAccount):
    status = 503
    voce = (M_LENTA, "L'esportazione richiede troppo tempo: scegliere un periodo piu breve")


class TroppiModelli(account.ConflittoRisorsa):
    voce = (M_TROPPI, "Ci sono gia tutti i modelli ammessi: eliminarne uno per crearne un altro")


_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))")
_SEDE = text("SELECT name, timezone, code FROM site WHERE tenant_id = :t AND id = :s")
_TEMPO = text(f"SET LOCAL statement_timeout = {LETTURA_MS}")
_NOMI = text(
    "SELECT 'service_id', c.name FROM service_catalog c WHERE c.tenant_id = :t AND c.id = CAST(:service_id AS uuid) "  # noqa: S608
    "UNION ALL SELECT 'qualification_id', k.label FROM qualification k WHERE k.tenant_id = :t AND k.id = CAST(:qualification_id AS uuid) "
    "UNION ALL SELECT 'operator_id', o.last_name || ' ' || o.first_name FROM operator o WHERE o.tenant_id = :t "
    f"AND o.id = CAST(:operator_id AS uuid) AND (o.main_site_id = ANY(:sedi) OR {messaggi.SEDE_ADESSO} = :s) "
    "UNION ALL SELECT 'vehicle_id', v.code FROM vehicle v WHERE v.tenant_id = :t AND v.id = CAST(:vehicle_id AS uuid) AND v.site_id = ANY(:sedi)"
)
_MIO = "tenant_id = :t AND account_id = :a AND template_kind = 'operativa'"
_MODELLI = text(
    f"SELECT id, label, spec, format, version FROM export_template WHERE {_MIO} ORDER BY lower(label), id"  # noqa: S608
)
_CREA = text(
    "INSERT INTO export_template (id, tenant_id, account_id, template_kind, label, spec, format) "
    "VALUES (:i, :t, :a, 'operativa', :label, CAST(:spec AS jsonb), :f) RETURNING version"
)
_CAMBIA = text(
    "UPDATE export_template SET label = :label, spec = CAST(:spec AS jsonb), format = :f "  # noqa: S608
    f"WHERE {_MIO} AND id = :i RETURNING version"
)
_TOGLI = text(f"DELETE FROM export_template WHERE {_MIO} AND id = :i")  # noqa: S608

_ETICHETTE: dict[str, tuple[str, dict[str, str] | None]] = {
    "visit_state": ("stato", parole.STATI_VISITA),
    "priority": ("priorità", parole.PRIORITA),
    "service_id": ("prestazione", None),
    "operator_id": ("operatore", None),
    "vehicle_id": ("veicolo", None),
    "status": ("stato", parole.STATI),
    "qualification_id": ("qualifica", None),
    "event_type": ("evento", parole.EVENTI),
    "channel": ("dove", parole.CANALI),
}
assert set(_ETICHETTE) == set(get_args(Filtro)) == set(EspFiltri.model_fields)  # noqa: S101


# `sedi.verifica_in` passata dalla rotta, come per viste e bozze: chi scrive nell'area di sede lo mostra nel gestore
Rileggi = Callable[[AsyncConnection], Awaitable[identita.Attore]]


class ServizioEsportazioni:
    righe_massime, righe_anagrafica, attesa_s = RIGHE_MASSIME, RIGHE_ANAGRAFICA, ATTESA_S

    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio
        self._posti = asyncio.Semaphore(INSIEME)

    @asynccontextmanager
    async def _transazione(
        self, sede: sedi.SedeAttiva, azione: str, rileggi: Rileggi
    ) -> AsyncIterator[tuple[AsyncConnection, identita.Attore, Callable[[str], bool]]]:
        """Una transazione con ruolo, sede attiva e PER-039 riletti dal database; una negazione si registra con `azione`."""
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, azione, "esportazione"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await rileggi(conn)

            def puo(chiave: str) -> bool:
                return permessi.consentito(attore, chiave, sede.site_id)

            self._serve(puo(CH_ESPORTA), sede, CH_ESPORTA)
            yield conn, attore, puo

    @staticmethod
    def _serve(si: bool, sede: sedi.SedeAttiva, chiave: str) -> None:
        if not si:
            raise account.NonConsentito("permesso_negato", None, {sede.site_id}, chiave)

    def _massimo(self, d: dati_.Definizione) -> int:
        return self.righe_massime if d.periodo else self.righe_anagrafica

    async def elenchi(self, sede: sedi.SedeAttiva, rileggi: Rileggi) -> EspElenchi:
        async with self._transazione(sede, A_ELENCHI, rileggi) as (_, _, puo):
            voci = [
                EspElenco(
                    dataset=k,
                    label=d.titolo,
                    columns=[
                        EspColonna(key=x, label=c.titolo, default=c.base)
                        for x, c in d.colonne.items()
                        if c.permesso is None or puo(c.permesso)
                    ],
                    filters=list(d.filtri),
                    needs_period=d.periodo,
                    max_rows=self._massimo(d),
                    note=" ".join(dati_.avvisi(k, puo)),
                )
                for k, d in REGISTRO.items()
                if dati_.puo_leggere(k, puo)
            ]
        return EspElenchi(items=voci, max_days=GIORNI_MASSIMI, max_pdf_columns=COLONNE_PDF)

    # --- file ---

    async def file(self, sede: sedi.SedeAttiva, r: EspRichiesta, rileggi: Rileggi) -> tuple[bytes, str, str]:
        """Byte, tipo e nome del file. Se non si riesce a scriverlo il registro dice comunque che e stato concesso."""
        try:
            async with asyncio.timeout(self.attesa_s):
                await self._posti.acquire()
        except TimeoutError as exc:
            raise EsportazioniOccupate(M_OCCUPATE) from exc
        try:
            elenco, codice = await self._leggi(sede, r, rileggi)
            contenuto = await asyncio.to_thread(documento.scrivi_elenco, elenco, r.format)
        except AttesaConnessione as exc:  # nessuna connessione libera: prima viene il lavoro di tutti
            raise EsportazioniOccupate(M_OCCUPATE) from exc
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) == "57014":  # tolta dal limite di tempo
                raise EsportazioneTroppoLenta(M_LENTA) from exc
            raise
        finally:
            self._posti.release()
        quando = f"{r.period_start}_{r.period_end}" if r.period_start else f"{elenco.creato:%Y-%m-%d}"
        # un CSV non ha posto per dirlo: sede e filtri si vedono almeno dal nome
        filtrato = "_filtrato" if any(v is not None for _, v in r.filters) else ""
        nome = f"{r.dataset}_{re.sub('[^A-Za-z0-9-]', '-', codice)}_{quando}{filtrato}.{r.format}"
        return contenuto, documento.TIPI[r.format], nome

    async def _leggi(
        self, sede: sedi.SedeAttiva, r: EspRichiesta, rileggi: Rileggi
    ) -> tuple[documento.Elenco, str]:
        """Le righe e il codice della sede, per il nome del file."""
        t, s, d = sede.sessione.tenant_id, sede.site_id, REGISTRO[r.dataset]
        async with self._transazione(sede, A_ESPORTA, rileggi) as (conn, attore, puo):
            self._serve(dati_.puo_leggere(r.dataset, puo), sede, d.permessi[0])
            ramo = dati_.CH_RAMO.get(r.filters.channel or "")
            self._serve(ramo is None or puo(ramo), sede, ramo or "")
            for k in r.columns:
                serve = d.colonne[k].permesso
                self._serve(serve is None or puo(serve), sede, serve or "")

            def sbagliata(codice: str, campo: str) -> account.RichiestaNonValida:
                return account.RichiestaNonValida(codice, None, {s}, CH_ESPORTA, campo)

            await conn.execute(_TEMPO)
            nome, fuso_, codice_ = (await conn.execute(_SEDE, {"t": t, "s": s})).one()
            fuso, adesso = ZoneInfo(fuso_), self.orologio()
            qui = adesso.astimezone(fuso)
            valori: dict[str, Any] = {
                **r.filters.model_dump(),
                "ora": adesso,
                "oggi": qui.date(),
                "sedi": sorted(attore.site_ids),
            }
            if r.period_start and r.period_end:
                if (
                    not (2000 <= r.period_start.year and r.period_end.year <= 2200)
                    or r.period_end < r.period_start
                ):
                    raise sbagliata("periodo_non_valido", "period_end")
                if (r.period_end - r.period_start).days >= GIORNI_MASSIMI:
                    raise sbagliata("periodo_troppo_ampio", "period_end")
                valori["da"], valori["a"] = visite.confini(r.period_start, r.period_end, fuso)
            righe = await dati_.leggi(conn, t, s, r.dataset, r.columns, valori, puo, fuso, self._massimo(d))
            if len(righe) > self._massimo(d):
                raise sbagliata("troppe_righe", "period_end" if d.periodo else "dataset")
            filtri = await self._filtri(conn, attore, s, r.filters, adesso)
            await self._registra(conn, attore, s, r)
        elenco = documento.Elenco(
            titolo=f"{d.titolo}: {nome}",
            dati=[
                ("Sede", nome),
                *([("Periodo", f"dal {r.period_start:%d/%m/%Y} al {r.period_end:%d/%m/%Y}")] if r.period_start else []),
                ("Filtri", filtri or "nessuno"),
                ("Righe", str(len(righe))),
                ("Preparato il", f"{qui:%d/%m/%Y} alle {qui:%H:%M}"),
            ],
            avvisi=[
                *dati_.avvisi(r.dataset, puo, r.filters.operator_id is not None),
                *(["Contiene dati di persone: conserva il file solo finché serve e non darlo a chi non deve vederlo."] if d.personale else []),
            ],
            colonne=[d.colonne[k].titolo for k in r.columns],
            pesi=[d.colonne[k].peso for k in r.columns],
            righe=righe,
            creato=qui,
        )  # fmt: skip
        return elenco, codice_

    async def _registra(
        self, conn: AsyncConnection, attore: identita.Attore, s: uuid.UUID, r: EspRichiesta
    ) -> None:
        # come l'esportazione privacy: in fila per attore, o due insieme non si contano per l'avviso
        await conn.execute(_LOCK, {"k": f"privacy_export:{attore.tenant_id}:{attore.account_id}"})
        azione = (
            f"{avvisi.PREFISSO_ESPORTA_PERSONE}.{r.dataset}" if REGISTRO[r.dataset].personale else A_ESPORTA
        )
        # le righe di una persona sola sono una ricerca su di lei: si ritrova cercando quell'operatore, come per lo storico
        operatore = r.filters.operator_id
        evento = account.evento_audit(attore, azione, "consentito", operatore, {s}, r.format, oggetto=CH_ESPORTA, tipo="operator" if operatore else r.dataset)  # fmt: skip
        if evento is not None:
            await self.registro.registra(evento, conn)

    @staticmethod
    async def _filtri(
        conn: AsyncConnection, attore: identita.Attore, s: uuid.UUID, f: EspFiltri, ora: datetime
    ) -> str:
        """I filtri in parole. Un id che non si trova fra le proprie sedi non dice di chi e."""
        scelti = {k: v for k, v in f if v is not None}
        if not scelti:
            return ""
        righe = await conn.execute(
            _NOMI,
            {"t": attore.tenant_id, "s": s, "ora": ora, "sedi": sorted(attore.site_ids), **f.model_dump()},
        )
        nomi = {r[0]: r[1] for r in righe.all()}
        return "; ".join(
            f"{_ETICHETTE[k][0]}: {(_ETICHETTE[k][1] or {}).get(str(v)) or nomi.get(k, 'non più disponibile')}"
            for k, v in scelti.items()
        )

    # --- modelli ---

    async def modelli(self, sede: sedi.SedeAttiva, rileggi: Rileggi) -> EspModelli:
        async with self._transazione(sede, A_MODELLI, rileggi) as (conn, attore, _):
            righe = (await conn.execute(_MODELLI, {"t": attore.tenant_id, "a": attore.account_id})).all()
        buoni, inutili = [], []
        for r in righe:
            try:
                buoni.append(EspModello(**r.spec, label=r.label, format=r.format, id=r.id, version=r.version))
            except ValidationError as exc:  # una colonna tolta dal programma: gli altri modelli si aprono
                inutili.append(EspModelloInutile(id=r.id, version=r.version, label=r.label))
                osservabilita.log().warning("esportazioni.modello_non_valido", modello=str(r.id), errori=[x["type"] for x in exc.errors()])  # fmt: skip
        return EspModelli(items=buoni, unusable=inutili)

    async def crea_modello(
        self, sede: sedi.SedeAttiva, dati: EspModelloScelte, rileggi: Rileggi
    ) -> EspModello:
        i = uuid.uuid4()
        async with self._transazione(sede, A_MODELLI, rileggi) as (conn, attore, _):
            if len(await self._miei(conn, attore)) >= MODELLI_MASSIMI:
                raise TroppiModelli(M_TROPPI, i)
            versione = await self._scrivi(conn, _CREA, attore, i, dati)
        return EspModello(**dict(dati), id=i, version=versione)

    async def cambia_modello(self, sede: sedi.SedeAttiva, i: uuid.UUID, versione: int, dati: EspModelloScelte, rileggi: Rileggi) -> EspModello:  # fmt: skip
        async with self._transazione(sede, A_MODELLI, rileggi) as (conn, attore, _):
            self._attuale(await self._miei(conn, attore), i, versione)
            nuova = await self._scrivi(conn, _CAMBIA, attore, i, dati)
        return EspModello(**dict(dati), id=i, version=nuova)

    async def togli_modello(
        self, sede: sedi.SedeAttiva, i: uuid.UUID, versione: int, rileggi: Rileggi
    ) -> None:
        async with self._transazione(sede, A_MODELLI, rileggi) as (conn, attore, _):
            self._attuale(await self._miei(conn, attore), i, versione)
            await conn.execute(_TOGLI, {"t": attore.tenant_id, "a": attore.account_id, "i": i})

    @staticmethod
    async def _miei(conn: AsyncConnection, attore: identita.Attore) -> dict[uuid.UUID, int]:
        """Id e versione dei propri modelli; le altre scritture della stessa persona aspettano."""
        chi = {"t": attore.tenant_id, "a": attore.account_id}
        await conn.execute(_LOCK, {"k": f"esportazioni:modelli:{attore.tenant_id}:{attore.account_id}"})
        return {r.id: r.version for r in (await conn.execute(_MODELLI, chi)).all()}

    @staticmethod
    def _attuale(miei: dict[uuid.UUID, int], i: uuid.UUID, versione: int) -> None:
        if i not in miei:
            raise account.NonTrovato(M_MODELLO, None, None, CH_ESPORTA)
        if miei[i] != versione:
            raise account.VersioneDiversa("versione_diversa", i, None, CH_ESPORTA)

    @staticmethod
    async def _scrivi(conn: AsyncConnection, istruzione: Any, attore: identita.Attore, i: uuid.UUID, dati: EspModelloScelte) -> int:  # fmt: skip
        spec = dati.model_dump_json(exclude={"format", "label"})
        valori = {"i": i, "t": attore.tenant_id, "a": attore.account_id, "label": dati.label, "spec": spec, "f": dati.format}  # fmt: skip
        try:
            return int((await conn.execute(istruzione, valori)).scalar_one())
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != "23505":
                raise
            raise account.ConflittoRisorsa("nome_gia_usato", i) from None
