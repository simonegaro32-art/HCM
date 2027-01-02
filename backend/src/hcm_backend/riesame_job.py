"""Riesame periodico delle pendenti e delle visite confermate (W-LIF-003, W-LIF-004, W-LIF-005; CA-LIF-003-01,
CA-LIF-004-01, CA-LIF-005-01; DEC-63, DEC-96, DEC-101, DEC-102, DEC-104; DoR M06 §8.4).

Job `pianificazione.riesame` (P2), uno per sede, revisione di disponibilita e finestra di `pending_review_minutes`:
la chiave si compone SOLO con `riesame.chiave_da_istante`, quindi un evento, il tick e la rotta `retry-planning` nella
stessa finestra danno un solo job. Azienda e job arrivano dalla presa (`jobs.lavoro_corrente`), mai dai parametri.

Tre passi, dal piu economico:
1. scadenze: apre `scadenza_a_rischio` o `scadenza_superata`, chiude quelle non piu vere;
2. fattibilita delle visite confermate da adesso a +62 giorni, a gruppi, con le regole della rivalutazione;
3. pendenti, urgenti prima, al piu 200 e per `TEMPO_PENDENTI_S`: ricerca degli slot, fino a tre proposte `disponibile`
   che scadono alla finestra successiva, esito in `occurrence_review_outcome` (il database ne deriva lo stato).

Un solo riesame alla volta per sede (lock consultivo); un job di una finestra passata, o la cui revisione e gia
riesaminata nella stessa finestra, si chiude come `superato` senza lavoro: dopo un fermo del worker gli arretrati non si
eseguono tutti. La durata sta sotto la presa del job (`TEMPO_VISITE_S`, `TEMPO_TOTALE_S`): il resto va al ciclo dopo.

NON scrive mai visite, accordi, assegnazioni od occupazioni: nessuna conferma automatica. Il guasto su un gruppo di
visite o su un'occorrenza non ferma gli altri; alla fine il job fallisce come transitorio e si ritenta, senza segnare
la revisione come riesaminata. Esito, errori e log contengono solo conteggi e classi d'errore (L12).

Tick (`programma_tutti`, ogni 60 s con `worker.py --loop riesame`): il ruolo di manutenzione legge SOLO l'elenco delle
aziende attive; sedi, parametri e invio usano il ruolo applicativo nel contesto di un'azienda alla volta (RLS)."""

# ruff: noqa: E501, S608 (SQL; i frammenti sono costanti)
from __future__ import annotations

import asyncio
import dataclasses
import os
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from kombu.exceptions import OperationalError as BrokerNonRaggiungibile
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from hcm_backend import (
    ambito,
    caricamento,
    conflitti,
    contesto,
    controlli,
    esecuzione,
    jobs,
    osservabilita,
    parametri,
    pianificazione,
    previsioni_job,
    riesame,
    rivalutazione,
    scadenze,
    simulatore_mezzi,
    slot,
    statistiche_report,
    stime,
    urgenze_chat,
    viaggi,
)
from hcm_backend import motore as motore_piani
from hcm_backend.db import async_url
from hcm_backend.orari_reali import FINE_VISITA, RIENTRO_GIRO

TIPO = "pianificazione.riesame"
PARAMETRO_FINESTRA = "pending_review_minutes"
GRUPPO_VISITE = 50
# Sotto la durata della presa del job (`jobs.LEASE_SECONDI` = 300): cio che resta va al ciclo successivo.
TEMPO_VISITE_S = 90.0
TEMPO_TOTALE_S = 240.0
ATTESA_S = 60.0  # fra due tentativi: sede occupata da un altro riesame, database irraggiungibile
TENTATIVI = 5
RIPUBBLICA_OGNI = timedelta(minutes=10)
MARGINE_BLOCCO = timedelta(days=1)  # viaggio, rientro, turni e impegni fuori dalla finestra del paziente
_IDS = ARRAY(PGUUID(as_uuid=True))

_CHIAVE = text("SELECT chiave_dedup FROM tec_job WHERE tenant_id = :t AND id = :i")
_LOCK = text("SELECT pg_try_advisory_lock(hashtextextended(:k, 0))")
_COPERTA = text(
    "SELECT EXISTS (SELECT 1 FROM tec_job WHERE tenant_id = :t AND tipo = :tipo AND stato = 'completato' AND id <> :i "
    "AND split_part(chiave_dedup, ':', 2) = :s AND split_part(chiave_dedup, ':', 4) = :f "
    "AND (esito ->> 'superato')::int = 0 AND (esito ->> 'revisione')::bigint >= :rev)"
)
_GIA_ESAMINATE = text(
    "SELECT e.occurrence_id FROM occurrence_review_outcome e JOIN optimization_run r ON r.tenant_id = e.tenant_id "
    "AND r.id = e.run_id WHERE r.tenant_id = :t AND r.site_id = :s AND r.source_job_id = :j"
)
# le proposte del riesame precedente lasciano il posto alle nuove (al piu tre per occorrenza); quella che qualcuno
# sta confermando ora e bloccata e si salta
_SUPERA = text(
    "UPDATE planning_proposal SET state = 'superata' WHERE tenant_id = :t AND id IN ("
    "SELECT p.id FROM planning_proposal p JOIN optimization_run r ON r.tenant_id = p.tenant_id AND r.id = p.run_id "
    "WHERE p.tenant_id = :t AND p.site_id = :s AND p.state = 'disponibile' AND r.run_kind = 'riesame' "
    "AND EXISTS (SELECT 1 FROM proposal_change c WHERE c.tenant_id = p.tenant_id AND c.proposal_id = p.id "
    "AND c.occurrence_id = :o) ORDER BY p.id FOR UPDATE OF p SKIP LOCKED)"
)
_REVISIONE = text("SELECT revision FROM planning_review_request WHERE tenant_id = :t AND site_id = :s")
_RIESAMINATA = text(
    "UPDATE planning_review_request SET reviewed_revision = GREATEST(reviewed_revision, :rev), "
    "last_run_at = GREATEST(last_run_at, clock_timestamp()) WHERE tenant_id = :t AND site_id = :s"
)
_APERTE = (
    "FROM occurrence o JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "WHERE o.tenant_id = :t AND o.site_id = :s AND o.planning_state IN ('da_pianificare', 'non_pianificabile') "
    "AND q.state IN ('da_pianificare', 'parzialmente_pianificata')"
)
_PENDENTI = text(
    "SELECT o.id, q.priority, q.deadline, o.window_start, o.window_end, o.intended_date, "
    "(SELECT max(e.created_at) FROM occurrence_review_outcome e WHERE e.tenant_id = o.tenant_id "
    "AND e.occurrence_id = o.id), EXISTS (SELECT 1 FROM request_transfer x WHERE x.tenant_id = o.tenant_id "
    f"AND x.request_id = o.request_id AND x.state = 'in_attesa') {_APERTE} ORDER BY o.id"
)
_CONFLITTI_SCADENZA = text(
    "SELECT id, dedup_key, occurrence_id, cause_code FROM operational_conflict WHERE tenant_id = :t AND site_id = :s "
    "AND state = 'aperto' AND cause_code IN ('scadenza_a_rischio', 'scadenza_superata') ORDER BY id"
)
# chi annulla, conferma o trasferisce tiene la richiesta: prima il blocco, poi (altra istruzione) lo stato di adesso
_BLOCCA_RICHIESTE = text(
    "SELECT q.id FROM service_request q WHERE q.tenant_id = :t AND q.id IN (SELECT o.request_id FROM occurrence o "
    "WHERE o.tenant_id = :t AND o.id = ANY(:ids)) ORDER BY q.id FOR SHARE"
).bindparams(bindparam("ids", type_=_IDS))
_ANCORA_APERTE = text(f"SELECT o.id {_APERTE} AND o.id = ANY(:ids)").bindparams(bindparam("ids", type_=_IDS))
_VISITE_FUTURE = text(
    "SELECT v.id FROM visit v "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.lifecycle_state = 'confermata' "
    # quelle gia finite di un giro in corso non si rivalutano (DEC-136)
    "AND NOT EXISTS (SELECT 1 FROM route_stop f WHERE f.tenant_id = b.tenant_id AND f.route_block_id = b.id "
    "AND f.visit_schedule_revision_id = v.current_schedule_revision_id "
    f"AND {FINE_VISITA} <= :da) AND {esecuzione.NON_CHIUSA_SQL} "
    f"GROUP BY v.id HAVING max({RIENTRO_GIRO}) > :da AND min(b.planned_departure) < :a "
    "ORDER BY min(b.planned_departure), v.id"
)
_ESITO = text(
    "INSERT INTO occurrence_review_outcome (tenant_id, site_id, occurrence_id, run_id, result_class, reason_codes, "
    "deadline_state) VALUES (:t, :s, :o, :run, :cls, CAST(:motivi AS text[]), :scad)"
)
# sedi con qualcosa da riesaminare: pendenti, visite non ancora concluse o scadenze da chiudere
_SEDI = text(
    "SELECT s.id FROM site s WHERE s.tenant_id = :t AND ("
    "EXISTS (SELECT 1 FROM occurrence o JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "WHERE o.tenant_id = s.tenant_id AND o.site_id = s.id AND o.planning_state IN ('da_pianificare', 'non_pianificabile') "
    "AND q.state IN ('da_pianificare', 'parzialmente_pianificata')) "
    "OR EXISTS (SELECT 1 FROM route_block b WHERE b.tenant_id = s.tenant_id AND b.site_id = s.id AND b.planned_return > :da) "
    "OR EXISTS (SELECT 1 FROM operational_conflict c WHERE c.tenant_id = s.tenant_id AND c.site_id = s.id "
    "AND c.state = 'aperto' AND c.cause_code IN ('scadenza_a_rischio', 'scadenza_superata'))) ORDER BY s.id"
)
_ANCORA_CONFERMATE = text(
    "SELECT id FROM visit WHERE tenant_id = :t AND site_id = :s AND lifecycle_state = 'confermata' "
    "AND id = ANY(:ids) ORDER BY id"
).bindparams(bindparam("ids", type_=_IDS))
_STATO_JOB = text("SELECT stato FROM tec_job WHERE tenant_id = :t AND id = :i")


def _ora() -> datetime:
    return datetime.now(UTC)


class JobNonValido(Exception):
    """Job alterato o incoerente: non si ritenta."""


def motore(dsn: str) -> AsyncEngine:
    """Motore senza pool: vive solo dentro un `asyncio.run` (un ciclo di eventi per job o per tick)."""
    return create_async_engine(async_url(dsn), poolclass=NullPool, hide_parameters=True)


# --- Accodamento -------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class DaAccodare:
    sede: uuid.UUID
    revisione: int
    minuti: int


async def situazione(conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID) -> DaAccodare:
    """Revisione di disponibilita e finestra della sede: gli ingredienti della chiave del job."""
    revisione = (await conn.execute(_REVISIONE, {"t": tenant, "s": sede})).scalar_one_or_none()
    minuti = await parametri.valore_di_sede(conn, tenant, sede, PARAMETRO_FINESTRA)
    return DaAccodare(sede, int(revisione or 0), int(minuti))


def accoda(dsn: str, tenant: uuid.UUID, d: DaAccodare, adesso: datetime) -> jobs.Invio:
    """Un job per (sede, revisione, finestra), da chiunque arrivi la richiesta."""
    chiave = riesame.chiave_da_istante(d.sede, d.revisione, adesso, d.minuti)
    return _invia(dsn, tenant, TIPO, chiave, d.sede)


def _invia(
    dsn: str, tenant: uuid.UUID, tipo: str, chiave: str, sede: uuid.UUID, rilancia_falliti: bool = False
) -> jobs.Invio:
    """Con il broker irraggiungibile il job resta salvato in coda e il tick lo ripubblica (`jobs.riconcilia`)."""
    argomenti = (
        dsn,
        tenant,
        tipo,
        jobs.Priorita.P2,
        chiave,
        {"sede": str(sede)},
        TENTATIVI,
        rilancia_falliti,
    )
    try:
        return jobs.invia(*argomenti)
    except BrokerNonRaggiungibile:
        osservabilita.log().warning("riesame.broker_non_raggiungibile")
        return jobs.Invio(jobs.invia(*argomenti).job_id, True)  # gia salvato: il secondo invio lo rilegge


async def _da_accodare(
    dsn: str, tenant: uuid.UUID, adesso: datetime
) -> tuple[list[DaAccodare], list[tuple[uuid.UUID, str]]]:
    """I riesami di questa finestra e i controlli programmati dovuti (sede e chiave)."""
    engine = motore(dsn)
    try:
        async with contesto.transazione_async(engine, tenant) as conn:
            ids = (await conn.execute(_SEDI, {"t": tenant, "da": adesso})).scalars().all()
            giro = (
                int(adesso.timestamp() // 60) % len(ids) if ids else 0
            )  # con la coda piena non aspettano sempre le stesse
            sedi = [*ids[giro:], *ids[:giro]]
            controlli_dovuti = [
                (s, c) for s in sedi for c in await controlli.da_accodare(conn, tenant, s, adesso)
            ]
            return [await situazione(conn, tenant, s) for s in sedi], controlli_dovuti
    finally:
        await engine.dispose()


_ULTIMA_RIPUBBLICAZIONE: dict[uuid.UUID, datetime] = {}  # del solo processo programmatore


def programma_azienda(dsn: str, tenant: uuid.UUID, adesso: datetime) -> int:
    """Accoda i job mancanti di un'azienda, col ruolo applicativo. Restituisce quanti sono nuovi."""
    nuovi = 0
    guasto: Exception | None = None
    try:
        asyncio.run(_urgenze(dsn, tenant, adesso))
    except Exception as exc:  # il resto del giro non aspetta; si riprova fra un minuto
        guasto = exc
        osservabilita.log().error(
            "messaggi.urgenze_fallite",
            errore=exc.__class__.__name__,
            sqlstate=str(getattr(getattr(exc, "orig", None), "sqlstate", "") or ""),
        )
    try:
        riesami, controlli_dovuti = asyncio.run(_da_accodare(dsn, tenant, adesso))
        for sede, chiave in controlli_dovuti:
            nuovi += _invia(dsn, tenant, controlli.TIPO, chiave, sede, True).nuovo
        for d in riesami:
            nuovi += accoda(dsn, tenant, d, adesso).nuovo
        ultima = _ULTIMA_RIPUBBLICAZIONE.get(tenant)
        if ultima is None or adesso - ultima >= RIPUBBLICA_OGNI:  # pubblicazioni perse, worker caduti
            jobs.riconcilia(dsn, tenant, RIPUBBLICA_OGNI.total_seconds())
            _ULTIMA_RIPUBBLICAZIONE[tenant] = adesso
        for lavoro in asyncio.run(_mezzi(dsn, tenant, adesso)):
            nuovi += 1
            previsioni_job.pubblica(tenant, lavoro)
    finally:  # anche se un passo prima non riesce: i risultati scaduti non restano
        _togli_scaduti(dsn, tenant)
    if guasto is not None:
        raise guasto  # fatto il resto, l'azienda conta fra gli errori del giro
    return nuovi


def _togli_scaduti(dsn: str, tenant: uuid.UUID) -> None:
    try:
        asyncio.run(_report(dsn, tenant))
    except Exception as exc:  # si riprova fra un minuto, e a ogni calcolo
        osservabilita.log().error("statistiche.non_pulite", errore=exc.__class__.__name__)


async def _urgenze(dsn: str, tenant: uuid.UUID, adesso: datetime) -> int:
    """Messaggi urgenti in carico a chi non e piu disponibile (W-CHT-005)."""
    engine = motore(dsn)
    try:
        return await urgenze_chat.programma(engine, tenant, adesso)
    finally:
        await engine.dispose()


async def _report(dsn: str, tenant: uuid.UUID) -> None:
    """I risultati delle statistiche durano poco: quelli scaduti si cancellano anche se nessuno apre piu la pagina (DEC-205)."""
    engine = motore(dsn)
    try:
        async with contesto.transazione_async(engine, tenant) as conn:
            await statistiche_report.pulisci(conn, tenant)
    finally:
        await engine.dispose()


async def _mezzi(dsn: str, tenant: uuid.UUID, adesso: datetime) -> list[uuid.UUID]:
    """Segnali e rientri dei mezzi in giro (W-OPS-010, W-VEH-009): i job per le uscite che un ritardo impedisce."""
    engine = motore(dsn)
    try:
        return await simulatore_mezzi.programma(engine, tenant, adesso)
    finally:
        await engine.dispose()


def programma_tutti(
    dsn: str, dsn_manutenzione: str, adesso: datetime | None = None
) -> contesto.RisultatoManutenzione[int]:
    """Tick: la manutenzione elenca le aziende attive, tutto il resto usa il ruolo applicativo."""
    ora = adesso or _ora()
    return contesto.per_ogni_tenant(jobs._engine(dsn_manutenzione), lambda t: programma_azienda(dsn, t, ora))


def tick() -> str:
    """Job di `worker.py --loop riesame`. Un errore non ferma il ciclo: si riprova al giro successivo."""
    try:
        esito = programma_tutti(os.environ["HCM_DATABASE_URL"], os.environ["HCM_MAINT_DATABASE_URL"])
    except KeyError as exc:
        raise RuntimeError(f"variabile mancante: {exc.args[0]}") from None
    except Exception as exc:
        osservabilita.log().warning("riesame.tick_fallito", errore=exc.__class__.__name__)
        return f"riesame: errore {exc.__class__.__name__}"
    return (
        f"riesame: aziende {len(esito.per_tenant)}, nuovi {sum(esito.per_tenant.values())}, "
        f"errori {len(esito.errori)}"
    )


async def stato_job(conn: AsyncConnection, tenant: uuid.UUID, job: uuid.UUID) -> str:
    return str((await conn.execute(_STATO_JOB, {"t": tenant, "i": job})).scalar_one())


# --- Esecuzione ----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Pendente:
    ordine: riesame.Pendente
    inizio_finestra: datetime
    fine_finestra: datetime
    scadenza: datetime
    in_trasferimento: (
        bool  # solo la scadenza: non si cercano slot finche nessuno la prende in carico (DEC-108)
    )


@dataclass
class Conteggi:
    revisione: int = 0  # disponibilita davvero esaminata
    superato: int = 0
    scadenze_aperte: int = 0
    visite: int = 0
    visite_rinviate: int = 0
    non_fattibili: int = 0
    esaminate: int = 0
    rinviate: int = 0
    proposte: int = 0
    errori: int = 0


class Riesame:
    """Un riesame di una sede. `orologio` e l'ora del server (iniettata nei test)."""

    def __init__(
        self,
        engine: AsyncEngine,
        tenant: uuid.UUID,
        sede: uuid.UUID,
        job: uuid.UUID,
        orologio: Callable[[], datetime],
        stime_: stime.Stime | None = None,
    ) -> None:
        self.engine, self.tenant, self.sede, self.job, self.orologio = engine, tenant, sede, job, orologio
        self.engine_rr = engine.execution_options(isolation_level="REPEATABLE READ")
        self.stime = stime_ or stime.Stime(engine)
        self.conteggi = Conteggi()
        self.avvio = time.monotonic()
        self.fatte: set[uuid.UUID] = set()  # da un tentativo precedente di questo job
        self._risorse: dict[tuple[datetime, datetime], tuple[slot.Risorse, dict[Any, int]]] = {}

    async def esegui(self) -> Conteggi:
        # connessione dedicata: il lock di sessione cade da solo se il worker muore
        async with self.engine.connect() as guardia:
            chiave = f"riesame:{self.tenant}:{self.sede}"
            preso = (await guardia.execute(_LOCK, {"k": chiave})).scalar_one()
            await guardia.commit()
            if not preso:
                raise jobs.ErroreTransitorio("sede occupata da un altro riesame", ATTESA_S)
            return await self._esegui()

    async def _superato(self, conn: AsyncConnection, sit: DaAccodare, adesso: datetime) -> bool:
        """Finestra passata, oppure stessa finestra e stessa disponibilita gia riesaminate da un altro job. Conta la
        finestra della chiave, non l'ora di fine: un riesame a cavallo di due finestre non copre la seconda."""
        chiave = str((await conn.execute(_CHIAVE, {"t": self.tenant, "i": self.job})).scalar_one())
        sede, della_chiave, numero = riesame.leggi_chiave(chiave)
        if sede != self.sede:
            raise JobNonValido("la sede non e quella del job")
        corrente = riesame.finestra(adesso, sit.minuti)
        if numero != corrente:  # arretrato: il tick accoda quello della finestra corrente
            return True
        righe = await conn.execute(_GIA_ESAMINATE, {"t": self.tenant, "s": self.sede, "j": self.job})
        self.fatte = set(righe.scalars())
        # nuovo tentativo: le occorrenze gia esaminate hanno visto la disponibilita di allora, non quella di adesso
        self.conteggi.revisione = min(della_chiave, sit.revisione) if self.fatte else sit.revisione
        valori = {"t": self.tenant, "tipo": TIPO, "i": self.job, "s": str(sede), "f": str(numero)}
        return bool((await conn.execute(_COPERTA, {**valori, "rev": sit.revisione})).scalar_one())

    async def _esegui(self) -> Conteggi:
        t = self.tenant  # azienda del job preso in carico, mai dai parametri
        adesso, self.avvio = self.orologio(), time.monotonic()
        async with contesto.transazione_async(self.engine, t) as conn:
            sit = await situazione(conn, self.tenant, self.sede)
            if await self._superato(conn, sit, adesso):
                self.conteggi.superato = 1
                return self.conteggi
        pendenti = await ambito.ripeti_su_stallo(lambda: self._scadenze(adesso, sit.minuti))
        await self._visite(adesso)
        await self._pendenti(pendenti, adesso, sit.minuti)
        if self.conteggi.errori:
            raise jobs.ErroreTransitorio(f"riesame incompleto: {self.conteggi.errori} errori", ATTESA_S)
        async with contesto.transazione_async(self.engine, t) as conn:
            await conn.execute(
                _RIESAMINATA, {"t": self.tenant, "s": self.sede, "rev": self.conteggi.revisione}
            )
        return self.conteggi

    def _guasto(self, passo: str, exc: Exception) -> None:
        self.conteggi.errori += 1
        osservabilita.log().warning(
            "riesame.guasto",
            passo=passo,
            errore=exc.__class__.__name__,
            sqlstate=str(getattr(getattr(exc, "orig", None), "sqlstate", "") or ""),
        )

    # -- 1. scadenze -------------------------------------------------------------------------------

    async def _scadenze(self, adesso: datetime, minuti: int) -> list[_Pendente]:
        t = self.tenant
        async with contesto.transazione_async(self.engine, t) as conn:
            righe = (await conn.execute(_PENDENTI, {"t": self.tenant, "s": self.sede})).all()
            aperti = (await conn.execute(_CONFLITTI_SCADENZA, {"t": self.tenant, "s": self.sede})).all()
            pendenti = [
                _Pendente(
                    riesame.Pendente(
                        r[0],
                        r[1] == "urgente",
                        scadenze.scadenza(r[4], r[2]),
                        r[5],
                        riesame.finestra(r[6], minuti) if r[6] is not None else -1,
                    ),
                    r[3],
                    r[4],
                    scadenze.scadenza(r[4], r[2]),
                    bool(r[7]),
                )
                for r in righe
            ]
            await conn.execute(_BLOCCA_RICHIESTE, {"t": t, "ids": [p.ordine.occorrenza for p in pendenti]})
            ancora = set(
                (
                    await conn.execute(
                        _ANCORA_APERTE,
                        {"t": t, "s": self.sede, "ids": [p.ordine.occorrenza for p in pendenti]},
                    )
                ).scalars()
            )
            pendenti = [p for p in pendenti if p.ordine.occorrenza in ancora]
            attuali = {
                p.ordine.occorrenza: scadenze.causa(scadenze.stato(p.scadenza, adesso)) for p in pendenti
            }
            gia = {str(a[1]) for a in aperti}
            nuovi = [
                r
                for o, causa in attuali.items()
                if causa is not None and (r := conflitti.da_scadenza(causa, o)).chiave not in gia
            ]
            # confermata, annullata, scadenza spostata o passata da «a rischio» a «superata»
            superati = [a[0] for a in aperti if attuali.get(a[2]) != a[3]]
            await rivalutazione.apri_conflitti(conn, self.tenant, self.sede, nuovi, [], self.job)
            await rivalutazione.risolvi_conflitti(conn, self.tenant, self.sede, superati, "rivalutazione")
        self.conteggi.scadenze_aperte = len(nuovi)
        return pendenti

    # -- 2. visite confermate ------------------------------------------------------------------------

    async def _visite(self, adesso: datetime) -> None:
        """Le piu vicine prima, a gruppi. Se un gruppo non riesce si passa visita per visita: un dato guasto non
        nasconde le altre."""
        t = self.tenant
        da, a = riesame.orizzonte(adesso)
        async with contesto.transazione_async(self.engine, t) as conn:
            righe = await conn.execute(_VISITE_FUTURE, {"t": self.tenant, "s": self.sede, "da": da, "a": a})
            ids = list(righe.scalars())
        for i in range(0, len(ids), GRUPPO_VISITE):
            if time.monotonic() - self.avvio > TEMPO_VISITE_S:
                self.conteggi.visite_rinviate = len(ids) - i
                return
            gruppo = ids[i : i + GRUPPO_VISITE]
            try:
                await self._rivaluta(gruppo)
            except Exception as exc:
                if len(gruppo) == 1:
                    self._guasto("visite", exc)
                    continue
                for n, v in enumerate(gruppo):
                    if time.monotonic() - self.avvio > TEMPO_VISITE_S:
                        self.conteggi.visite_rinviate = len(ids) - i - n
                        return
                    try:
                        await self._rivaluta([v])
                    except Exception as singolo:
                        self._guasto("visite", singolo)

    async def _rivaluta(self, gruppo: list[uuid.UUID]) -> None:
        t = self.tenant

        async def tentativo() -> tuple[int, int]:
            async with contesto.transazione_async(self.engine, t) as conn:
                righe = await conn.execute(
                    _ANCORA_CONFERMATE, {"t": self.tenant, "s": self.sede, "ids": gruppo}
                )
                ids = list(righe.scalars())
                esito, _ = await rivalutazione.applica(
                    conn, self.tenant, self.sede, ids, "riesame", self.job, None
                )
            return len(ids), len(esito.impattate)

        visite, impattate = await self.stime.con_stime(
            self.tenant, self.sede, lambda: ambito.ripeti_su_stallo(tentativo)
        )
        self.conteggi.visite += visite
        self.conteggi.non_fattibili += impattate

    # -- 3. pendenti ---------------------------------------------------------------------------------

    async def _pendenti(self, pendenti: list[_Pendente], adesso: datetime, minuti: int) -> None:
        _, limite = riesame.orizzonte(adesso)
        per_id = {
            p.ordine.occorrenza: p
            for p in pendenti
            if p.fine_finestra > adesso
            and not p.in_trasferimento
            and p.inizio_finestra < limite  # le altre: solo la scadenza
            and p.ordine.occorrenza not in self.fatte
        }
        scadenza_proposte = riesame.fine_finestra(riesame.finestra(adesso, minuti), minuti)
        elenco = riesame.da_esaminare(p.ordine for p in per_id.values())
        fine = self.avvio + TEMPO_TOTALE_S
        for n, p in enumerate(elenco):
            if time.monotonic() + slot.TETTO_SECONDI > fine:
                self.conteggi.rinviate = len(elenco) - n
                return
            try:
                await self._esamina(per_id[p.occorrenza], scadenza_proposte)
            except Exception as exc:
                self._guasto("pendenti", exc)

    async def _esamina(self, p: _Pendente, scadenza_proposte: datetime) -> None:
        t, s, o = self.tenant, self.sede, p.ordine.occorrenza
        adesso = self.orologio()

        async def lettura_e_calcolo() -> (
            tuple[caricamento.DatiOccorrenza, slot.Risorse, dict[Any, int], motore_piani.Soluzione] | None
        ):
            async with contesto.transazione_async(self.engine_rr, t) as conn:
                dati = (await caricamento.carica_occorrenze(conn, t, s, [o])).get(o)
                if dati is None or not self._aperta(dati):
                    return None  # confermata nel frattempo
                chiave = (
                    dati.occorrenza.inizio_finestra - MARGINE_BLOCCO,
                    dati.occorrenza.fine_finestra + MARGINE_BLOCCO,
                )
                if chiave not in self._risorse:
                    risorse = await caricamento.carica_risorse(conn, t, s, *chiave)
                    self._risorse[chiave] = (
                        await rivalutazione.risorse_proponibili(conn, t, risorse, *chiave),
                        await pianificazione.leggi_contatori(conn, t, s, *chiave),
                    )
                risorse, contatori = self._risorse[chiave]
                # le risorse si leggono una volta per finestra, i tempi di viaggio ogni volta: se ne aggiungono di nuovi
                sede = await caricamento.con_tempi(conn, t, risorse.sede, *chiave, risorse.giri)
                risorse = dataclasses.replace(risorse, sede=sede)
            urgente = dati.occorrenza.urgente  # la stessa ricerca di `urgent-searches` (DEC-131)
            problema = motore_piani.Problema((dati.occorrenza,), risorse, adesso, urgenza=urgente)
            e = await asyncio.to_thread(motore_piani.risolvi, problema, time.monotonic)
            viaggi.esigi_completi()
            return dati, risorse, contatori, e

        trovata = await self.stime.con_stime(t, s, lettura_e_calcolo)
        if trovata is None:
            return
        dati, risorse, contatori, e = trovata
        if e.classe == "ERROR":  # difetto tecnico: conta fra i guasti, non fra i motivi di attesa
            raise RuntimeError("motore: nessun piano valido")
        if not e.piani and e.esaminati == 0 and e.classe == "SEARCH_EXHAUSTED_SUBDOMAIN":
            return  # nessun orario ancora possibile nella finestra: resta la scadenza, non un esito senza motivo
        scelti = e.piani[: riesame.PROPOSTE_PER_OCCORRENZA]
        corsa = pianificazione.Corsa(
            tenant=t,
            sede=s,
            richiesta=dati.richiesta,
            tipo="riesame",
            elenco=[dati],
            risorse=risorse,
            contatori=contatori,
            adesso=adesso,
            avvio=adesso,
            fine=max(self.orologio(), adesso),
            scadenza=scadenza_proposte,
            job=self.job,
        )
        risultato = pianificazione.Risultato(
            e.classe,
            [[(dati, s) for s in x.cambi] for x in scelti],
            [x.metriche.costo for x in scelti],
            dict(e.codici),
            [],
            [],
            "urgente" if dati.occorrenza.urgente else "slot",
            e.algoritmo,
            e.livelli,
        )
        proposte = await ambito.ripeti_su_stallo(lambda: self._registra(corsa, risultato, p, adesso))
        if proposte is not None:
            self.conteggi.esaminate += 1
            self.conteggi.proposte += proposte

    async def _registra(
        self, corsa: pianificazione.Corsa, risultato: pianificazione.Risultato, p: _Pendente, adesso: datetime
    ) -> int | None:
        t, s, o = self.tenant, self.sede, p.ordine.occorrenza
        async with contesto.transazione_async(self.engine, t) as conn:
            ora = (await caricamento.carica_occorrenze(conn, t, s, [o])).get(o)
            if ora is None or not self._aperta(ora):
                return None
            await conn.execute(_SUPERA, {"t": t, "s": s, "o": o})
            run, proposte = await pianificazione.registra_corsa(conn, corsa, risultato)
            await conn.execute(
                _ESITO,
                {
                    "t": t,
                    "s": s,
                    "o": o,
                    "run": run,
                    "cls": risultato.classe,
                    # con almeno uno slot gli scarti degli altri orari non sono motivi di attesa
                    "motivi": [] if proposte else riesame.motivi_attesa(risultato.codici),
                    "scad": scadenze.stato(p.scadenza, adesso),
                },
            )
        return len(proposte)

    @staticmethod
    def _aperta(d: caricamento.DatiOccorrenza) -> bool:
        return d.stato in pianificazione.PENDENTI and d.stato_richiesta in pianificazione.RICHIESTA_APERTA


async def _esegui(dsn: str, sede: uuid.UUID, lavoro: jobs.Lavoro) -> Conteggi:
    engine = motore(dsn)
    try:
        return await Riesame(engine, lavoro.tenant_id, sede, lavoro.job_id, _ora).esegui()
    finally:
        await engine.dispose()


@jobs.registra(TIPO)
def handler(par: dict[str, Any]) -> dict[str, Any]:
    """Esegue il riesame. La sede dei parametri deve essere quella della chiave del job; l'azienda e quella della presa
    (RLS) e il database lega ogni corsa alla sede della chiave."""
    lavoro = jobs.lavoro_corrente()
    try:
        sede = uuid.UUID(str(par["sede"]))
    except (KeyError, ValueError):
        raise JobNonValido("sede mancante o malformata") from None
    try:
        conteggi = asyncio.run(_esegui(jobs.dsn_worker(), sede, lavoro))
    except (jobs.ErroreTransitorio, JobNonValido):
        raise
    except Exception as exc:  # il testo dell'errore non arriva in `tec_job` (L12)
        raise jobs.ErroreTransitorio(exc.__class__.__name__, ATTESA_S) from None
    return dict(vars(conteggi))
