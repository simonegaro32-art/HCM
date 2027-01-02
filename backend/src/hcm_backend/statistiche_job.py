"""Lavoro `statistiche.calcolo` (P4): una domanda lunga sulle statistiche o un report (W-REP-009; REQ-REP-009; STAT-021...023; DEC-206).

- Il lavoro non porta niente: la domanda, le sedi e chi l'ha fatta stanno in `report_run`, con l'id del lavoro. Azienda dalla presa (RLS).
- Prima di leggere si ricontrolla chi l'ha chiesto: se non e piu della Direzione o ha perso una sede, non si calcola (ST-T29).
- Sola lettura su una fotografia dei fatti (REPEATABLE READ), con un limite per lettura e uno in tutto: nessun blocco su visite e conferme.
- Un calcolo troppo lungo non si ripete: si dice di restringere la domanda. Un guasto del database si, come per gli altri lavori.
"""

# ruff: noqa: E501, S608 (testo lungo; frammenti fissi di SQL)
from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, contesto, identita, jobs, statistiche, statistiche_report
from hcm_backend.realtime import Sessione

# VALORI PROVVISORI (TBD-STAT-08): in tutto meno della presa del lavoro (`jobs.LEASE_SECONDI`)
LETTURA_MS, TOTALE_MS = 60_000, 240_000
_DOMANDA = text(
    "SELECT account_id, question FROM report_run WHERE tenant_id = :t AND id = :i AND result IS NULL "
    "AND error_code IS NULL AND expires_at > clock_timestamp()"
)
_ANCORA = (
    "WHERE tenant_id = :t AND id = :i AND result IS NULL AND error_code IS NULL "
    "AND expires_at > clock_timestamp()"
)
_PRONTO = text(
    "UPDATE report_run SET result = CAST(:r AS jsonb), metric_version = :v, data_as_of = :letti, "
    f"expires_at = clock_timestamp() + CAST(:durata AS interval) {_ANCORA}"
)
_FALLITO = text(
    f"UPDATE report_run SET error_code = :e, expires_at = clock_timestamp() + CAST(:durata AS interval) {_ANCORA}"
)


class DomandaVecchia(Exception):
    """Salvata da un'altra versione del programma: adesso non si legge piu."""


async def _calcola(conn: AsyncConnection, t: uuid.UUID, i: uuid.UUID) -> str:
    r = (await conn.execute(_DOMANDA, {"t": t, "i": i})).one_or_none()
    if r is None:  # scaduto, cancellato con l'account, o gia fatto da una consegna precedente
        return "niente_da_fare"
    adesso = datetime.now(UTC)
    chi = Sessione(id="lavoro", tenant_id=t, account_id=r.account_id, da_ticket=False)
    attore = await identita.carica_attore_corrente(conn, chi, r.account_id, adesso)
    if attore is None:
        raise account.NonConsentito("account_non_attivo")
    try:
        domanda = statistiche.RepDomanda.model_validate(r.question)
    except ValueError as exc:
        raise DomandaVecchia from exc
    p = await statistiche.prepara(conn, t, statistiche.mandato(attore), domanda)
    e = await statistiche.calcola(conn, t, p, adesso, LETTURA_MS, TOTALE_MS)
    scritto = await conn.execute(
        _PRONTO,
        {
            "t": t,
            "i": i,
            "r": e.model_dump_json(),
            "v": e.metric_version,
            "letti": e.data_as_of,
            "durata": statistiche_report.DURATA,
        },
    )
    return "pronto" if scritto.rowcount else "niente_da_fare"  # scaduto o cancellato mentre si calcolava


async def esegui(engine: AsyncEngine, t: uuid.UUID, i: uuid.UUID) -> dict[str, Any]:
    try:
        async with contesto.transazione_async(statistiche.fotografia(engine), t) as conn:
            return {"esito": await _calcola(conn, t, i)}
    except statistiche.LetturaTroppoLenta:
        errore = "troppo_lento"
    except DBAPIError as exc:
        if not statistiche.finito_il_tempo(exc):
            raise
        errore = "troppo_lento"
    except (account.NonConsentito, account.NonTrovato):  # ruolo o sede tolti dopo la richiesta
        errore = "non_consentito"
    except (account.RichiestaNonValida, DomandaVecchia):  # il programma e cambiato mentre aspettava
        errore = "non_valido"
    async with contesto.transazione_async(engine, t) as conn:
        await conn.execute(_FALLITO, {"t": t, "i": i, "e": errore, "durata": statistiche_report.DURATA})
    return {"esito": errore}


async def _esegui(dsn: str, lavoro: jobs.Lavoro) -> dict[str, Any]:
    from hcm_backend.riesame_job import motore

    engine = motore(dsn)
    try:
        return await esegui(engine, lavoro.tenant_id, lavoro.job_id)
    finally:
        await engine.dispose()


@jobs.registra(statistiche_report.TIPO)
def handler(par: dict[str, Any]) -> dict[str, Any]:
    try:
        return asyncio.run(_esegui(jobs.dsn_worker(), jobs.lavoro_corrente()))
    except Exception as exc:  # il testo dell'errore non arriva in `tec_job` (L12)
        raise jobs.ErroreTransitorio(exc.__class__.__name__) from None
