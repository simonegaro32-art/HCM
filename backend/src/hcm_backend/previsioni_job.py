"""Job `pianificazione.previsioni`: dopo ogni registrazione sul posto si ricalcolano gli orari previsti del giro (W-OPS-001, W-STA-013;
CA-OPS-001-01, CA-STA-013-01; DEC-153; DoR M08 §6.3).

- Il job nasce nella STESSA transazione della registrazione, con l'id dell'evento: se la registrazione vale, il ricalcolo prima o
  poi si fa; se il ricalcolo fallisce la registrazione resta e il job si ripete. Senza broker lo ripubblica il tick (`jobs.riconcilia`).
- Ricalcola tutto il giro dai fatti, quindi due job insieme o fuori ordine arrivano allo stesso risultato.
- Gli scenari si cercano solo quando una visita supera la soglia per la prima volta. Se la ricerca non riesce resta la segnalazione
  e l'ufficio puo chiederla: gli orari sono gia scritti.

Azienda dalla presa del job (RLS), sede dalla chiave, visita dall'evento: mai dai parametri. Solo UUID nei log.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import asyncio
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    ambito,
    audit,
    caricamento,
    conferma,
    contesto,
    jobs,
    mezzi_in_giro,
    osservabilita,
    percorso,
    pianificazione,
    previsioni,
    rivalutazione,
    scenari_servizio,
    segnalazioni,
    simulatore_mezzi,
)

TIPO = previsioni.TIPO_JOB
VALIDITA_SCENARI = timedelta(hours=12)  # non oltre: dopo, il giro e finito
_CHIAVE = text("SELECT chiave_dedup FROM tec_job WHERE tenant_id = :t AND id = :i")
_VISITA = text("SELECT visit_id FROM visit_execution_event WHERE tenant_id = :t AND site_id = :s AND id = :e")
_CORSA = text("SELECT 1 FROM optimization_run WHERE tenant_id = :t AND source_job_id = :j LIMIT 1")


def _ora() -> datetime:
    return datetime.now(UTC)


async def accoda(conn: AsyncConnection, t: uuid.UUID, sede: uuid.UUID, evento: uuid.UUID) -> None:
    """Il job della registrazione `evento`, nella sua transazione. Lo pubblica `pubblica`, a transazione conclusa."""
    await previsioni.accoda(conn, t, sede, evento, str(evento))


async def accoda_rettifica(
    conn: AsyncConnection, t: uuid.UUID, sede: uuid.UUID, visita: uuid.UUID
) -> uuid.UUID:
    """L'ufficio ha corretto gli orari di una visita o l'ha riaperta: il giro si ricalcola come dopo una registrazione."""
    lavoro = uuid.uuid4()
    await previsioni.accoda(conn, t, sede, lavoro, f"rettifica.{visita}.{lavoro}")
    return lavoro


def pubblica(t: uuid.UUID, evento: uuid.UUID) -> None:
    """Con il broker irraggiungibile il job resta in coda nel database e lo ripubblica il tick."""
    try:
        jobs.pubblica(t, evento, jobs.Priorita.P2)
    except Exception as exc:
        osservabilita.log().warning("previsioni.non_pubblicato", errore=exc.__class__.__name__)


async def ricalcola(
    scenari: scenari_servizio.ServizioScenari, t: uuid.UUID, s: uuid.UUID, visita: uuid.UUID
) -> previsioni.Aggiornati:
    adesso = scenari.orologio()

    async def tentativo() -> previsioni.Aggiornati:
        async with contesto.transazione_async(scenari.engine, t) as conn:
            valori = {"t": t, "s": s, "v": visita}
            blocco = (await conn.execute(previsioni.BLOCCO, valori)).scalar_one_or_none()
            trovati = await caricamento.carica_giri(conn, t, s, ids=[blocco]) if blocco is not None else ()
            if not trovati:
                return previsioni.Aggiornati()
            fuso = (await caricamento.carica_sede(conn, t, s)).fuso
            # stesso ordine della conferma: ambito dei giorni del giro, poi le sue visite
            giorni = ambito.giorni_toccati(*trovati[0].intervallo, fuso)
            await ambito.blocca(conn, ambito.chiavi_ambito(t, [(s, g) for g in giorni]))
            visite = {f.visita for f in trovati[0].fermate if f.visita is not None}
            await percorso.blocca_visite(conn, t, visite)
            if (await conn.execute(previsioni.BLOCCO, valori)).scalar_one_or_none() != blocco:
                raise jobs.ErroreTransitorio("giro_cambiato")  # riscritto mentre si aspettava
            return await previsioni.aggiorna(conn, t, s, visite, adesso, None)

    x = await scenari.base.stime.con_stime(t, s, lambda: ambito.ripeti_su_stallo(tentativo))
    if x.non_calcolati:  # una registrazione non si perde perche il servizio delle stime e fermo
        raise jobs.ErroreTransitorio("stime_non_disponibili")
    return x


async def esegui_job(
    scenari: scenari_servizio.ServizioScenari,
    t: uuid.UUID,
    s: uuid.UUID,
    visita: uuid.UUID,
    job: uuid.UUID,
    cerca: bool = False,
) -> dict[str, Any]:
    """`cerca`: la soglia l'ha superata una modifica o un annullamento, che ha gia scritto gli orari."""
    x = await ricalcola(scenari, t, s, visita)
    da_sistemare = x.oltre if cerca else x.da_sistemare
    return await _alternative(scenari, t, s, da_sistemare, job, {"orari_cambiati": x.cambiati})


async def fine_turno(
    scenari: scenari_servizio.ServizioScenari, t: uuid.UUID, s: uuid.UUID, evento: uuid.UUID, job: uuid.UUID
) -> dict[str, Any]:
    """L'operatore ha finito prima (W-STA-012): le alternative per le visite che gli restavano. Nessuna si applica da sola."""
    async with contesto.transazione_async(scenari.engine, t) as conn:
        scoperte = await segnalazioni.visite_scoperte(conn, t, s, evento)
    return await _alternative(scenari, t, s, scoperte, job, {})


async def dopo_rientro(
    scenari: scenari_servizio.ServizioScenari, t: uuid.UUID, s: uuid.UUID, blocco: uuid.UUID, job: uuid.UUID
) -> dict[str, Any]:
    """Il mezzo di `blocco` rientra dopo l'ora della sua uscita successiva (W-VEH-009): quelle visite si rivalutano, cosi l'ufficio
    vede il conflitto, e si cercano le alternative. Nessuna si applica da sola."""

    async def tentativo() -> list[uuid.UUID]:
        async with contesto.transazione_async(scenari.engine, t) as conn:
            valori = {"t": t, "s": s, "b": blocco}
            ids = list((await conn.execute(mezzi_in_giro.GIRI_DOPO, valori)).scalars())
            giri = await caricamento.carica_giri(conn, t, s, ids=ids) if ids else ()
            if not giri:  # intanto e rientrato, o il giro dopo non c'e piu
                return []
            fuso = (await caricamento.carica_sede(conn, t, s)).fuso
            giorni = {(s, g) for x in giri for g in ambito.giorni_toccati(*x.intervallo, fuso)}
            await ambito.blocca(conn, ambito.chiavi_ambito(t, sorted(giorni)))
            visite = sorted({f.visita for x in giri for f in x.fermate if f.visita is not None}, key=str)
            await percorso.blocca_visite(conn, t, visite)
            esito, _ = await rivalutazione.applica(conn, t, s, visite, "ritardo", None, None)
            return esito.impattate

    colpite = await scenari.base.stime.con_stime(t, s, lambda: ambito.ripeti_su_stallo(tentativo))
    return await _alternative(scenari, t, s, colpite, job, {})


async def _alternative(
    scenari: scenari_servizio.ServizioScenari,
    t: uuid.UUID,
    s: uuid.UUID,
    da_sistemare: Sequence[uuid.UUID],
    job: uuid.UUID,
    esito: dict[str, Any],
) -> dict[str, Any]:
    esito = {**esito, "da_sistemare": len(da_sistemare), "scenari": 0}
    if not da_sistemare:
        return esito
    try:
        async with contesto.transazione_async(scenari.engine, t) as conn:
            if (await conn.execute(_CORSA, {"t": t, "j": job})).first() is not None:
                return esito
        colpite = da_sistemare[: scenari_servizio.VISITE_MASSIME]
        ricerca = await scenari.cerca_per_job(t, s, colpite, job, scenari.orologio() + VALIDITA_SCENARI)
    except Exception as exc:
        # gli orari sono scritti e la visita e gia segnalata: ripetere il job non rifarebbe la ricerca
        osservabilita.log().warning("previsioni.scenari_non_cercati", errore=exc.__class__.__name__)
        return {**esito, "scenari_non_cercati": 1}
    return {**esito, "scenari": len(ricerca.scenarios) if ricerca is not None else 0}


async def _esegui(dsn: str, lavoro: jobs.Lavoro) -> dict[str, Any]:
    from hcm_backend.riesame_job import JobNonValido, motore

    engine = motore(dsn)
    t = lavoro.tenant_id
    try:
        async with contesto.transazione_async(engine, t) as conn:
            valore = str((await conn.execute(_CHIAVE, {"t": t, "i": lavoro.job_id})).scalar_one())
            try:
                _, sede, soggetto = valore.split(":")
                s, dopo_modifica = uuid.UUID(sede), soggetto.startswith("visita.")
                di_turno = soggetto.startswith(segnalazioni.SOGGETTO_JOB)
                di_mezzo = soggetto.startswith(simulatore_mezzi.SOGGETTO_JOB)
                di_visita = dopo_modifica or soggetto.startswith("rettifica.")
                e = uuid.UUID(soggetto.split(".")[1] if di_visita or di_turno or di_mezzo else soggetto)
            except ValueError:
                raise JobNonValido("chiave malformata") from None
            visita: uuid.UUID | None = e
            if not (di_visita or di_turno or di_mezzo):
                visita = (await conn.execute(_VISITA, {"t": t, "s": s, "e": e})).scalar_one_or_none()
        if visita is None:
            raise JobNonValido("registrazione inesistente")
        base = pianificazione.ServizioPianificazione(engine, audit.RegistroAuditDb(engine), _ora)
        scenari = scenari_servizio.ServizioScenari(conferma.ServizioConferma(base))
        if di_turno:
            return await fine_turno(scenari, t, s, e, lavoro.job_id)
        if di_mezzo:
            return await dopo_rientro(scenari, t, s, e, lavoro.job_id)
        return await esegui_job(scenari, t, s, visita, lavoro.job_id, dopo_modifica)
    finally:
        await engine.dispose()


@jobs.registra(TIPO)
def handler(par: dict[str, Any]) -> dict[str, Any]:
    from hcm_backend.riesame_job import JobNonValido

    try:
        return asyncio.run(_esegui(jobs.dsn_worker(), jobs.lavoro_corrente()))
    except (jobs.ErroreTransitorio, JobNonValido):
        raise
    except Exception as exc:  # il testo dell'errore non arriva in `tec_job` (L12)
        raise jobs.ErroreTransitorio(exc.__class__.__name__) from None
