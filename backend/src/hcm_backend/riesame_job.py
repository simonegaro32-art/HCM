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

NON scrive mai visite, accordi, assegnazioni od occupazioni: nessuna conferma automatica. Il guasto su un gruppo di
visite o su un'occorrenza non ferma gli altri; alla fine il job fallisce come transitorio e si ritenta, senza segnare
la revisione come riesaminata. Esito, errori e log contengono solo conteggi e classi d'errore (L12).

Tick (`programma_tutti`, ogni 60 s con `worker.py --loop riesame`): il ruolo di manutenzione legge SOLO l'elenco delle
aziende attive; sedi, parametri e invio usano il ruolo applicativo nel contesto di un'azienda alla volta (RLS)."""

# ruff: noqa: E501, S608 (SQL; i frammenti sono costanti)
from __future__ import annotations

import asyncio
import os
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from kombu.exceptions import OperationalError as BrokerNonRaggiungibile
from sqlalchemy import text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine, create_async_engine
from sqlalchemy.pool import NullPool

from hcm_backend import (
    ambito,
    caricamento,
    conflitti,
    contesto,
    fattibilita_corrente,
    jobs,
    osservabilita,
    parametri,
    pianificazione,
    riesame,
    rivalutazione,
    scadenze,
    slot,
)
from hcm_backend.db import async_url

TIPO = "pianificazione.riesame"
PARAMETRO_FINESTRA = "pending_review_minutes"
GRUPPO_VISITE = 50
# Sotto la durata della presa del job (`jobs.LEASE_SECONDI` = 300): il resto delle pendenti va al ciclo successivo.
TEMPO_PENDENTI_S = 180.0
RIPUBBLICA_OGNI_MINUTI = 10
_IDS = ARRAY(PGUUID(as_uuid=True))

_REVISIONE = text("SELECT revision FROM planning_review_request WHERE tenant_id = :t AND site_id = :s")
_RIESAMINATA = text(
    "UPDATE planning_review_request SET reviewed_revision = GREATEST(reviewed_revision, :rev), "
    "last_run_at = GREATEST(last_run_at, clock_timestamp()) WHERE tenant_id = :t AND site_id = :s"
)
_APERTE = (
    "FROM occurrence o JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "WHERE o.tenant_id = :t AND o.site_id = :s AND o.planning_state <> 'confermata' "
    "AND q.state IN ('da_pianificare', 'parzialmente_pianificata')"
)
_PENDENTI = text(
    "SELECT o.id, q.priority, q.deadline, o.window_start, o.window_end, o.intended_date, "
    "(SELECT max(e.created_at) FROM occurrence_review_outcome e WHERE e.tenant_id = o.tenant_id "
    f"AND e.occurrence_id = o.id) {_APERTE} ORDER BY o.id"
)
_CONFLITTI_SCADENZA = text(
    "SELECT id, dedup_key, occurrence_id, cause_code FROM operational_conflict WHERE tenant_id = :t AND site_id = :s "
    "AND state = 'aperto' AND cause_code IN ('scadenza_a_rischio', 'scadenza_superata') ORDER BY id"
)
_VISITE_FUTURE = text(
    "SELECT v.id FROM visit v WHERE v.tenant_id = :t AND v.site_id = :s AND v.lifecycle_state = 'confermata' "
    "AND (CAST(:dopo AS uuid) IS NULL OR v.id > CAST(:dopo AS uuid)) AND EXISTS ("
    "SELECT 1 FROM visit_role_assignment a JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "AND b.planned_return > :da AND b.planned_departure < :a) ORDER BY v.id LIMIT :lim"
)
_ESITO = text(
    "INSERT INTO occurrence_review_outcome (tenant_id, site_id, occurrence_id, run_id, result_class, reason_codes, "
    "deadline_state) VALUES (:t, :s, :o, :run, :cls, CAST(:motivi AS text[]), :scad)"
)
# sedi con qualcosa da riesaminare: pendenti, visite non ancora concluse o scadenze da chiudere
_SEDI = text(
    "SELECT s.id FROM site s WHERE s.tenant_id = :t AND ("
    "EXISTS (SELECT 1 FROM occurrence o JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "WHERE o.tenant_id = s.tenant_id AND o.site_id = s.id AND o.planning_state <> 'confermata' "
    "AND q.state IN ('da_pianificare', 'parzialmente_pianificata')) "
    "OR EXISTS (SELECT 1 FROM route_block b WHERE b.tenant_id = s.tenant_id AND b.site_id = s.id AND b.planned_return > :da) "
    "OR EXISTS (SELECT 1 FROM operational_conflict c WHERE c.tenant_id = s.tenant_id AND c.site_id = s.id "
    "AND c.state = 'aperto' AND c.cause_code IN ('scadenza_a_rischio', 'scadenza_superata'))) ORDER BY s.id"
)
_STATO_JOB = text("SELECT stato FROM tec_job WHERE tenant_id = :t AND id = :i")


def _ora() -> datetime:
    return datetime.now(UTC)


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
    """Un job per (sede, revisione, finestra), da chiunque arrivi la richiesta. Con il broker irraggiungibile il job
    resta salvato in coda e il tick lo ripubblica (`jobs.riconcilia`)."""
    chiave = riesame.chiave_da_istante(d.sede, d.revisione, adesso, d.minuti)
    argomenti = (dsn, tenant, TIPO, jobs.Priorita.P2, chiave, {"sede": str(d.sede)})
    try:
        return jobs.invia(*argomenti)
    except BrokerNonRaggiungibile:
        osservabilita.log().warning("riesame.broker_non_raggiungibile")
        return jobs.Invio(jobs.invia(*argomenti).job_id, True)  # gia salvato: il secondo invio lo rilegge


async def _sedi_da_accodare(dsn: str, tenant: uuid.UUID, adesso: datetime) -> list[DaAccodare]:
    engine = motore(dsn)
    try:
        async with contesto.transazione_async(engine, tenant) as conn:
            ids = (await conn.execute(_SEDI, {"t": tenant, "da": adesso})).scalars().all()
            return [await situazione(conn, tenant, s) for s in ids]
    finally:
        await engine.dispose()


def programma_azienda(dsn: str, tenant: uuid.UUID, adesso: datetime) -> int:
    """Accoda i job mancanti di un'azienda, col ruolo applicativo. Restituisce quanti sono nuovi."""
    nuovi = 0
    for d in asyncio.run(_sedi_da_accodare(dsn, tenant, adesso)):
        nuovi += accoda(dsn, tenant, d, adesso).nuovo
    if int(adesso.timestamp() // 60) % RIPUBBLICA_OGNI_MINUTI == 0:  # pubblicazioni perse, worker caduti
        jobs.riconcilia(dsn, tenant, RIPUBBLICA_OGNI_MINUTI * 60)
    return nuovi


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


@dataclass
class Conteggi:
    scadenze_aperte: int = 0
    visite: int = 0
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
    ) -> None:
        self.engine, self.tenant, self.sede, self.job, self.orologio = engine, tenant, sede, job, orologio
        self.engine_rr = engine.execution_options(isolation_level="REPEATABLE READ")
        self.conteggi = Conteggi()
        self._risorse: dict[tuple[datetime, datetime], tuple[slot.Risorse, dict[Any, int]]] = {}

    async def esegui(self) -> Conteggi:
        adesso = self.orologio()
        async with contesto.transazione_async(self.engine, self.tenant) as conn:
            sit = await situazione(conn, self.tenant, self.sede)
        pendenti = await self._scadenze(adesso, sit.minuti)
        await self._visite(adesso)
        await self._pendenti(pendenti, adesso, sit.minuti)
        if self.conteggi.errori:
            raise jobs.ErroreTransitorio(f"riesame incompleto: {self.conteggi.errori} errori")
        async with contesto.transazione_async(self.engine, self.tenant) as conn:
            await conn.execute(_RIESAMINATA, {"t": self.tenant, "s": self.sede, "rev": sit.revisione})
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
        async with contesto.transazione_async(self.engine, self.tenant) as conn:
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
                )
                for r in righe
            ]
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
        da, a = riesame.orizzonte(adesso)
        dopo: uuid.UUID | None = None
        while True:
            async with contesto.transazione_async(self.engine, self.tenant) as conn:
                ids = (await self._gruppo(conn, dopo, da, a)) or []
            if not ids:
                return
            try:
                await ambito.ripeti_su_stallo(lambda dopo=dopo: self._rivaluta(dopo, da, a))  # type: ignore[misc]
            except Exception as exc:
                self._guasto("visite", exc)
            dopo = ids[-1]

    async def _gruppo(
        self, conn: AsyncConnection, dopo: uuid.UUID | None, da: datetime, a: datetime
    ) -> Sequence[uuid.UUID]:
        parametri_ = {"t": self.tenant, "s": self.sede, "dopo": dopo, "da": da, "a": a, "lim": GRUPPO_VISITE}
        return (await conn.execute(_VISITE_FUTURE, parametri_)).scalars().all()

    async def _rivaluta(self, dopo: uuid.UUID | None, da: datetime, a: datetime) -> None:
        async with contesto.transazione_async(self.engine, self.tenant) as conn:
            ids = await self._gruppo(conn, dopo, da, a)
            esito, _ = await rivalutazione.applica(
                conn, self.tenant, self.sede, ids, "riesame", self.job, None
            )
        self.conteggi.visite += len(ids)
        self.conteggi.non_fattibili += len(esito.impattate)

    # -- 3. pendenti ---------------------------------------------------------------------------------

    async def _pendenti(self, pendenti: list[_Pendente], adesso: datetime, minuti: int) -> None:
        _, limite = riesame.orizzonte(adesso)
        per_id = {
            p.ordine.occorrenza: p
            for p in pendenti
            if p.fine_finestra > adesso and p.inizio_finestra < limite  # le altre: solo la scadenza
        }
        scadenza_proposte = riesame.fine_finestra(riesame.finestra(adesso, minuti), minuti)
        elenco = riesame.da_esaminare(p.ordine for p in per_id.values())
        fine = time.monotonic() + TEMPO_PENDENTI_S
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
        async with contesto.transazione_async(self.engine_rr, t) as conn:
            dati = (await caricamento.carica_occorrenze(conn, t, s, [o])).get(o)
            if dati is None or not self._aperta(dati):
                return  # confermata nel frattempo
            chiave = (dati.occorrenza.inizio_finestra, dati.occorrenza.fine_finestra)
            if chiave not in self._risorse:
                risorse = await caricamento.carica_risorse(conn, t, s, *chiave)
                self._risorse[chiave] = (
                    await rivalutazione.risorse_proponibili(conn, t, risorse, *chiave),
                    await pianificazione.leggi_contatori(conn, t, s, *chiave),
                )
        risorse, contatori = self._risorse[chiave]
        e = await asyncio.to_thread(slot.cerca, dati.occorrenza, risorse, adesso, time.monotonic)
        scelti = e.slot[: riesame.PROPOSTE_PER_OCCORRENZA]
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
            e.classe, [(dati, x) for x in scelti], [x.costo for x in scelti], dict(e.scarti), [], [], "slot"
        )
        async with contesto.transazione_async(self.engine, t) as conn:
            ora = (await caricamento.carica_occorrenze(conn, t, s, [o])).get(o)
            if ora is None or not self._aperta(ora):
                return
            run, proposte = await pianificazione.registra_corsa(conn, corsa, risultato)
            await conn.execute(
                _ESITO,
                {
                    "t": t,
                    "s": s,
                    "o": o,
                    "run": run,
                    "cls": e.classe,
                    # con almeno uno slot gli scarti degli altri orari non sono motivi di attesa
                    "motivi": [] if scelti else sorted(set(e.scarti) & set(fattibilita_corrente.MOTIVI)),
                    "scad": scadenze.stato(p.scadenza, adesso),
                },
            )
        self.conteggi.esaminate += 1
        self.conteggi.proposte += len(proposte)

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
    """Esegue il riesame. La sede dei parametri non basta a scrivere altrove: RLS sull'azienda del job e, nel database,
    il trigger che lega la corsa alla sede della chiave del job."""
    lavoro = jobs.lavoro_corrente()
    try:
        conteggi = asyncio.run(_esegui(jobs.dsn_worker(), uuid.UUID(str(par["sede"])), lavoro))
    except jobs.ErroreTransitorio:
        raise
    except Exception as exc:  # il testo dell'errore non arriva in `tec_job` (L12)
        raise jobs.ErroreTransitorio(exc.__class__.__name__) from None
    return dict(vars(conteggi))
