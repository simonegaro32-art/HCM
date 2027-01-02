"""Calcoli lunghi, risultati temporanei, file da scaricare e modelli di report (W-REP-007, W-REP-009; REQ-REP-006, REQ-REP-007, REQ-REP-009;
HCM-04 PER-057, PER-059; HCM-08 API-015; HCM-11 STAT-020...023; DEC-205...208; DoR M10 §8).

- Una domanda leggera si calcola subito (200). Una pesante diventa un lavoro P4 (202), che legge una fotografia sola dei fatti e non
  occupa posti di urgenze e pianificazione (DEC-206). La domanda si controlla prima di accettarla.
- Ogni risultato resta per poco tempo, solo per chi l'ha chiesto: i tre formati escono dallo stesso risultato, e un report con un nome
  si ritrova nell'elenco. E la sola cache (DEC-205): una domanda nuova si ricalcola sempre dai fatti di adesso, mai da un risultato di prima.
- A ogni lettura e a ogni file si ricontrollano ruolo e mandato: con una sede tolta, o senza piu la Direzione, il risultato non si apre
  (ST-T29). Lo stesso fa il lavoro, prima di leggere.
- Un modello ricorda le scelte, mai i numeri. Salvarlo non avvia niente: nessun calcolo da solo, nessun invio (REQ-REP-007, ST-T32).
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, ValidationError, field_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, contesto, documento, identita, indicatori, jobs, osservabilita, statistiche
from hcm_backend import statistiche_file as file
from hcm_backend.realtime import Sessione
from hcm_backend.statistiche import RepDomanda, RepEsito
from hcm_backend.statistiche_cruscotto import RepPannelloNome, RepVista

CH_ESPORTA = "statistiche.esportare"  # PER-059
A_ESPORTA = "statistiche.esporta"
A_MODELLI = "statistiche.modelli"
TIPO = "statistiche.calcolo"
M_CALCOLO = "calcolo_non_disponibile"
M_MODELLO = "modello_non_disponibile"
M_TROPPI = "troppi_modelli"
# VALORI PROVVISORI (TBD-STAT-06, TBD-STAT-08)
DURATA = timedelta(hours=1)  # da quando l'esito e pronto
ATTESA = timedelta(hours=12)  # una domanda in coda: con DURATA fa meno del giorno che la tabella ammette
GIORNI_SUBITO = 366
PARTI_SUBITO = 12
IN_CODA_MASSIMI = 5  # per azienda
TENUTI = 20  # risposte della pagina per persona; i report con un nome restano tutta la loro ora
MODELLI_MASSIMI = 20
FILE_INSIEME = 2  # per processo: scrivere un file usa il processore anche delle altre rotte

Stato = Literal["in_attesa", "in_corso", "pronto", "fallito"]
Errore = Literal["troppo_lento", "non_consentito", "non_valido", "non_riuscito"]
Nome = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class _Chiuso(BaseModel):
    model_config = ConfigDict(extra="forbid")


def _leggibile(v: str) -> str:
    if any(not c.isprintable() for c in v):
        raise ValueError("caratteri non ammessi")
    return v


class RepCalcolato(RepEsito):
    """Il risultato di una domanda leggera. Con `query_id` si scarica il file con gli stessi numeri, fino ad `available_until`."""

    query_id: uuid.UUID
    available_until: datetime


class RepLavoro(BaseModel):
    """Un calcolo, pronto o no. `result` solo se e `pronto`; `error` solo se e `fallito`."""

    query_id: uuid.UUID
    state: Stato
    error: Errore | None
    # il nome del report, se non e una domanda fatta dalla pagina
    label: str | None
    period_start: statistiche.Giorno
    period_end: statistiche.Giorno
    created_at: datetime
    available_until: datetime
    result: RepEsito | None = None


class RepReport(_Chiuso):
    """Un report con un nome: si prepara sempre in coda."""

    label: Nome
    query: RepDomanda

    _nome = field_validator("label")(_leggibile)


class RepElenco(BaseModel):
    """I report chiesti da poco da chi chiama, dal piu nuovo; senza i numeri."""

    items: list[RepLavoro]


class RepModelloScelte(_Chiuso):
    """`view`: periodo proposto, sedi, filtri e confronto, come una vista salvata; il suo `label` e il nome del modello. `panels`: i gruppi di
    indicatori nel report."""

    view: RepVista
    panels: Annotated[list[RepPannelloNome], Field(min_length=1, max_length=20)]
    format: documento.Formato

    @field_validator("panels")
    @classmethod
    def _distinti(cls, v: list[RepPannelloNome]) -> list[RepPannelloNome]:
        if len(set(v)) != len(v):
            raise ValueError("un gruppo una volta sola")
        return v


class RepModello(RepModelloScelte):
    id: uuid.UUID
    version: int


class RepModelloInutile(BaseModel):
    """Ricorda qualcosa che il programma non ha piu: si puo solo eliminare."""

    id: uuid.UUID
    version: int
    label: str


class RepModelli(BaseModel):
    items: list[RepModello]
    unusable: list[RepModelloInutile] = []


class TroppiModelli(account.ConflittoRisorsa):
    voce = (M_TROPPI, "Ci sono gia tutti i modelli ammessi: eliminarne uno per crearne un altro")


_COLONNE = (
    "r.id, r.label, r.question, r.metric_version, r.result, r.result IS NOT NULL AS pronto, r.error_code, r.created_at, r.expires_at, r.site_ids, j.stato "
    "FROM report_run r LEFT JOIN tec_job j ON j.tenant_id = r.tenant_id AND j.id = r.id"
)
_VIVO = "r.tenant_id = :t AND r.account_id = :a AND r.expires_at > clock_timestamp()"
_UNO = text(f"SELECT {_COLONNE} WHERE {_VIVO} AND r.id = :i")
# nell'elenco i numeri non si leggono: basta sapere che ci sono
_ELENCO = text(
    f"SELECT {_COLONNE.replace('r.result,', '')} WHERE {_VIVO} AND r.label IS NOT NULL ORDER BY r.created_at DESC, r.id"
)
_STESSO = text(
    f"SELECT r.id FROM report_run r JOIN tec_job j ON j.tenant_id = r.tenant_id AND j.id = r.id WHERE {_VIVO} "  # noqa: S608
    "AND j.stato = 'in_coda' AND r.question = CAST(:q AS jsonb) AND r.label IS NOT DISTINCT FROM CAST(:label AS text) LIMIT 1"
)
_IN_CODA = text(
    "SELECT count(*) FROM report_run r JOIN tec_job j ON j.tenant_id = r.tenant_id AND j.id = r.id "
    "WHERE r.tenant_id = :t AND r.expires_at > clock_timestamp() AND j.stato IN ('in_coda', 'in_esecuzione')"
)
_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))")
_METTI = text(
    "INSERT INTO report_run (id, tenant_id, account_id, label, site_ids, question, metric_version, data_as_of, result, created_at, expires_at) "
    "VALUES (:i, :t, :a, :label, :sedi, CAST(:q AS jsonb), :v, :letti, CAST(:r AS jsonb), clock_timestamp(), clock_timestamp() + CAST(:durata AS interval)) "
    "RETURNING expires_at"
)
_SCADUTI = text("DELETE FROM report_run WHERE tenant_id = :t AND expires_at <= clock_timestamp()")
_VECCHI = text(
    "DELETE FROM report_run WHERE tenant_id = :t AND account_id = :a AND id IN (SELECT id FROM report_run "
    "WHERE tenant_id = :t AND account_id = :a AND label IS NULL AND result IS NOT NULL ORDER BY created_at DESC, id OFFSET :n)"
)
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = ANY(:sedi) ORDER BY name, id LIMIT 1")
_MODELLI = text(
    "SELECT id, label, spec, format, version FROM export_template WHERE tenant_id = :t AND account_id = :a "
    "AND template_kind = 'direzionale' ORDER BY lower(label), id"
)
_CREA = text(
    "INSERT INTO export_template (id, tenant_id, account_id, template_kind, label, spec, format) "
    "VALUES (:i, :t, :a, 'direzionale', :label, CAST(:spec AS jsonb), :f)"
)
_CAMBIA = text(
    "UPDATE export_template SET label = :label, spec = CAST(:spec AS jsonb), format = :f "
    "WHERE tenant_id = :t AND account_id = :a AND id = :i RETURNING version"
)
_TOGLI = text("DELETE FROM export_template WHERE tenant_id = :t AND account_id = :a AND id = :i")


async def pulisci(conn: AsyncConnection, tenant: uuid.UUID) -> None:
    await conn.execute(_SCADUTI, {"t": tenant})


def _errore(codice: str | None, stato: str | None) -> Errore | None:
    """Un lavoro che non ha scritto niente: interrotto troppe volte, o nato prima che l'azienda fosse disattivata."""
    if codice is not None:
        return codice  # type: ignore[return-value]
    return None if stato in ("in_coda", "in_esecuzione") else "non_riuscito"


def _lavoro(r: Any, esito: RepEsito | None = None) -> RepLavoro:
    pronto = esito is not None or r.pronto
    errore = None if pronto else _errore(r.error_code, r.stato)
    stato: Stato = "pronto" if pronto else "fallito" if errore else "in_corso" if r.stato == "in_esecuzione" else "in_attesa"  # fmt: skip
    return RepLavoro(
        query_id=r.id, state=stato, error=errore, label=r.label, period_start=r.question["period_start"], period_end=r.question["period_end"],
        created_at=r.created_at, available_until=r.expires_at, result=esito,
    )  # fmt: skip


def _vecchio(r: Any) -> bool:
    """Un risultato di una versione di prima del programma avrebbe indicatori diversi da quelli di adesso."""
    return r.metric_version not in (None, indicatori.VERSIONE)


class ServizioReport:
    """`pubblica`: mette il lavoro nella coda vera; senza, resta nel database finche il programmatore lo ripubblica."""

    giorni_subito, parti_subito = GIORNI_SUBITO, PARTI_SUBITO

    def __init__(
        self,
        statistiche_: statistiche.ServizioStatistiche,
        pubblica: Callable[[uuid.UUID, uuid.UUID, jobs.Priorita], None] | None = None,
    ) -> None:
        self.s, self.pubblica = statistiche_, pubblica
        self._scrittori = asyncio.Semaphore(FILE_INSIEME)

    @asynccontextmanager
    async def _transazione(
        self, sessione: Sessione, azione: str
    ) -> AsyncIterator[tuple[AsyncConnection, identita.Attore, frozenset[uuid.UUID]]]:
        """Una transazione normale con la Direzione gia riconosciuta; una negazione si registra con `azione`."""
        async with (
            account.registra_negazioni(self.s.registro, sessione, azione, "azienda"),
            contesto.transazione_async(self.s.engine, sessione) as conn,
        ):
            yield conn, *await self.s.direzione(conn, sessione)

    # --- calcoli ---

    async def chiedi(
        self, sessione: Sessione, domanda: RepDomanda, label: str | None = None
    ) -> RepCalcolato | RepLavoro:
        azione = statistiche.A_CONSULTA if label is None else A_ESPORTA
        async with statistiche.attesa(), self._transazione(sessione, azione) as (conn, attore, mandato):
            if label is not None:
                mandato = statistiche.mandato(attore, CH_ESPORTA)
            p = await statistiche.prepara(conn, attore.tenant_id, mandato, domanda)
            in_coda = label is not None or p.giorni > self.giorni_subito or len(p.parti) > self.parti_subito
            if in_coda:
                lavoro, nuovo = await self._accoda(conn, attore, p, label)
        if in_coda:
            if nuovo:
                await self._manda(sessione.tenant_id, lavoro.query_id)
            return lavoro
        async with self.s.lettura(sessione) as conn:
            attore, mandato = await self.s.direzione(conn, sessione)
            p = await statistiche.prepara(conn, attore.tenant_id, mandato, domanda)
            s = self.s
            e = await statistiche.calcola(conn, attore.tenant_id, p, s.orologio(), s.tempo_massimo_ms, s.tempo_totale_ms)  # fmt: skip
            i, fine = await self._metti(conn, attore, p, None, e)
        try:  # a parte: toglie cio che un altro calcolo insieme ha gia tolto
            async with contesto.transazione_async(s.engine, sessione) as conn:
                await pulisci(conn, attore.tenant_id)
                await conn.execute(_VECCHI, {"t": attore.tenant_id, "a": attore.account_id, "n": TENUTI})
        except (
            SQLAlchemyError
        ) as exc:  # i numeri ci sono: la pulizia la rifanno il prossimo calcolo o il programmatore
            osservabilita.log().warning("statistiche.non_pulite", errore=exc.__class__.__name__)
        return RepCalcolato(**dict(e), query_id=i, available_until=fine)

    @staticmethod
    async def _metti(
        conn: AsyncConnection, attore: identita.Attore, p: statistiche.Preparata, label: str | None, e: RepEsito | None
    ) -> tuple[uuid.UUID, datetime]:  # fmt: skip
        # le sedi sono quelle di adesso: «tutte» non si allarga dopo
        sedi = [s[0] for s in p.sedi]
        q = p.domanda.model_copy(update={"site_ids": sorted(sedi)})
        i = uuid.uuid4()
        fine = (
            await conn.execute(
                _METTI,
                {
                    "i": i, "t": attore.tenant_id, "a": attore.account_id, "label": label, "sedi": sedi, "q": q.model_dump_json(),
                    "v": e and e.metric_version, "letti": e and e.data_as_of, "r": e and e.model_dump_json(), "durata": DURATA if e else ATTESA,
                },
            )
        ).scalar_one()  # fmt: skip
        return i, fine

    async def _accoda(
        self, conn: AsyncConnection, attore: identita.Attore, p: statistiche.Preparata, label: str | None
    ) -> tuple[RepLavoro, bool]:
        t, a = attore.tenant_id, attore.account_id
        await conn.execute(_LOCK, {"k": f"statistiche:coda:{t}"})
        await pulisci(conn, t)
        q = p.domanda.model_copy(update={"site_ids": sorted(s[0] for s in p.sedi)}).model_dump_json()
        # due clic, o la stessa domanda mentre la prima aspetta: un lavoro solo, che leggera i fatti di quando parte
        i = (await conn.execute(_STESSO, {"t": t, "a": a, "q": q, "label": label})).scalar_one_or_none()
        nuovo = i is None
        if nuovo:
            if (await conn.execute(_IN_CODA, {"t": t})).scalar_one() >= IN_CODA_MASSIMI:
                raise statistiche.LettureInCoda(statistiche.M_OCCUPATE)
            i, _ = await self._metti(conn, attore, p, label, None)
            await jobs.accoda(conn, t, i, TIPO, jobs.Priorita.P4, f"statistiche:{i}")
            if label is not None:  # il file lo registra chi lo scarica
                await self._registra(conn, attore, i, frozenset(s[0] for s in p.sedi), "creato")
        return _lavoro((await conn.execute(_UNO, {"t": t, "a": a, "i": i})).one()), nuovo

    async def _registra(self, conn: AsyncConnection, attore: identita.Attore, i: uuid.UUID, sedi: frozenset[uuid.UUID], che: str) -> None:  # fmt: skip
        """Registro di sicurezza: report chiesto o file concesso, con id e sedi; mai il nome del report o i numeri."""
        evento = account.evento_audit(attore, A_ESPORTA, "consentito", i, sedi, che, oggetto=CH_ESPORTA, tipo="report")  # fmt: skip
        if evento is not None:
            await self.s.registro.registra(evento, conn)

    async def _manda(self, t: uuid.UUID, i: uuid.UUID) -> None:
        if self.pubblica is None:
            return
        try:
            await asyncio.to_thread(self.pubblica, t, i, jobs.Priorita.P4)
        except Exception as exc:  # resta in coda nel database: lo ripubblica il programmatore
            osservabilita.log().warning("statistiche.non_pubblicato", errore=exc.__class__.__name__)

    @staticmethod
    async def _trova(conn: AsyncConnection, attore: identita.Attore, mandato: frozenset[uuid.UUID], i: uuid.UUID) -> tuple[Any, RepEsito | None]:  # fmt: skip
        """Il calcolo di chi chiama, se puo ancora vedere tutte le sue sedi; altrimenti 404, senza dire perche."""
        r = (await conn.execute(_UNO, {"t": attore.tenant_id, "a": attore.account_id, "i": i})).one_or_none()
        if r is None or _vecchio(r) or not frozenset(r.site_ids) <= mandato:
            raise account.NonTrovato(M_CALCOLO, None, None, statistiche.CH_STATISTICHE)
        return r, None if r.result is None else RepEsito.model_validate(r.result)

    async def leggi(self, sessione: Sessione, i: uuid.UUID) -> RepLavoro:
        async with self._transazione(sessione, statistiche.A_CONSULTA) as (conn, attore, mandato):
            return _lavoro(*await self._trova(conn, attore, mandato, i))

    async def elenco(self, sessione: Sessione) -> RepElenco:
        async with self._transazione(sessione, A_ESPORTA) as (conn, attore, _):
            mandato = statistiche.mandato(attore, CH_ESPORTA)
            righe = (await conn.execute(_ELENCO, {"t": attore.tenant_id, "a": attore.account_id})).all()
            return RepElenco(
                items=[_lavoro(r) for r in righe if frozenset(r.site_ids) <= mandato and not _vecchio(r)]
            )

    async def file(
        self, sessione: Sessione, i: uuid.UUID, formato: documento.Formato
    ) -> tuple[bytes, str, str]:
        """Byte, tipo e nome del file. Chi lo scarica resta nel registro di sicurezza, con il formato ma senza numeri."""
        try:  # prima il posto: il registro non deve dire di un file negato perche altri erano in corso
            async with asyncio.timeout(self.s.attesa_massima_s):
                await self._scrittori.acquire()
        except TimeoutError as exc:
            raise statistiche.LettureInCoda(statistiche.M_OCCUPATE) from exc
        try:
            async with self._transazione(sessione, A_ESPORTA) as (conn, attore, _):
                r, e = await self._trova(conn, attore, statistiche.mandato(attore, CH_ESPORTA), i)
                if e is None:
                    raise account.ConflittoRisorsa("calcolo_non_pronto", i)
                servizio = e.filters.service_id
                nome = (
                    await statistiche.nome_prestazione(conn, attore.tenant_id, servizio) if servizio else None
                )
                fuso = (await conn.execute(_FUSO, {"t": attore.tenant_id, "sedi": r.site_ids})).scalar_one()
                await self._registra(conn, attore, i, frozenset(r.site_ids), formato)
            dati = await asyncio.to_thread(
                lambda: documento.scrivi(file.documento(e, r.label, nome, fuso), formato)
            )
        finally:
            self._scrittori.release()
        ultimo = e.period_end - timedelta(days=1)
        return dati, documento.TIPI[formato], f"statistiche_{e.period_start}_{ultimo}.{formato}"

    # --- modelli ---

    async def modelli(self, sessione: Sessione) -> RepModelli:
        async with self._transazione(sessione, A_MODELLI) as (conn, attore, _):
            statistiche.mandato(attore, CH_ESPORTA)
            righe = (await conn.execute(_MODELLI, {"t": attore.tenant_id, "a": attore.account_id})).all()
        buoni, inutili = [], []
        for r in righe:
            try:
                buoni.append(RepModello(**r.spec, format=r.format, id=r.id, version=r.version))
            except ValidationError as exc:  # un indicatore tolto: il modello non si puo aprire, gli altri si
                inutili.append(RepModelloInutile(id=r.id, version=r.version, label=r.label))
                osservabilita.log().warning("statistiche.modello_non_valido", modello=str(r.id), errori=[x["type"] for x in exc.errors()])  # fmt: skip
        return RepModelli(items=buoni, unusable=inutili)

    async def crea_modello(self, sessione: Sessione, dati: RepModelloScelte) -> RepModello:
        async with self._transazione(sessione, A_MODELLI) as (conn, attore, _):
            statistiche.mandato(attore, CH_ESPORTA)
            i = uuid.uuid4()
            await conn.execute(_LOCK, {"k": f"statistiche:modelli:{attore.tenant_id}:{attore.account_id}"})
            quanti = (await conn.execute(_MODELLI, {"t": attore.tenant_id, "a": attore.account_id})).all()
            if len(quanti) >= MODELLI_MASSIMI:
                raise TroppiModelli(M_TROPPI, i)
            await self._scrivi(conn, _CREA, attore, i, dati)
        return RepModello(**dict(dati), id=i, version=1)

    async def cambia_modello(
        self, sessione: Sessione, i: uuid.UUID, versione: int, dati: RepModelloScelte
    ) -> RepModello:
        async with self._transazione(sessione, A_MODELLI) as (conn, attore, _):
            await self._modello(conn, attore, i, versione)
            nuova = (await self._scrivi(conn, _CAMBIA, attore, i, dati)).scalar_one()
        return RepModello(**dict(dati), id=i, version=nuova)

    async def togli_modello(self, sessione: Sessione, i: uuid.UUID, versione: int) -> None:
        async with self._transazione(sessione, A_MODELLI) as (conn, attore, _):
            await self._modello(conn, attore, i, versione)
            await conn.execute(_TOGLI, {"t": attore.tenant_id, "a": attore.account_id, "i": i})

    @staticmethod
    async def _modello(conn: AsyncConnection, attore: identita.Attore, i: uuid.UUID, versione: int) -> None:
        """Il modello e di chi chiama ed e quello che ha visto; gli altri aspettano la fine della transazione."""
        statistiche.mandato(attore, CH_ESPORTA)
        await conn.execute(_LOCK, {"k": f"statistiche:modelli:{attore.tenant_id}:{attore.account_id}"})
        righe = (await conn.execute(_MODELLI, {"t": attore.tenant_id, "a": attore.account_id})).all()
        attuale = next((r.version for r in righe if r.id == i), None)
        if attuale is None:
            raise account.NonTrovato(M_MODELLO, None, None, CH_ESPORTA)
        if attuale != versione:
            raise account.VersioneDiversa("versione_diversa", i, None, CH_ESPORTA)

    @staticmethod
    async def _scrivi(conn: AsyncConnection, istruzione: Any, attore: identita.Attore, i: uuid.UUID, dati: RepModelloScelte) -> Any:  # fmt: skip
        nome = dati.view.label
        spec = json.dumps(dati.model_dump(mode="json", exclude={"format"}))
        valori = {"i": i, "t": attore.tenant_id, "a": attore.account_id, "label": nome, "spec": spec, "f": dati.format}  # fmt: skip
        try:
            return await conn.execute(istruzione, valori)
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) != "23505":
                raise
            raise account.ConflittoRisorsa("nome_gia_usato", i) from None
