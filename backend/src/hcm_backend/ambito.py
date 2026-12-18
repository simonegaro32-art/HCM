"""Serializzazione delle conferme per ambito di pianificazione (issue #141; HCM-06 MAT-028; HCM-07 §9;
DoR M06 §1.2 punto 6; DEC-98 p.4).

Un ambito e la terna (azienda, sede, giorno di servizio nell'ora locale della sede). Chi conferma
occupazioni o visite prende, prima di scrivere, un lock consultivo di transazione per OGNI ambito toccato,
sempre nello stesso ordine (chiavi ordinate): due conferme che toccano gli stessi giorni si mettono in fila
invece di attendersi a vicenda sul vincolo di esclusione delle occupazioni (40P01, issue #141). I lock sono
rientranti nella stessa transazione: un chiamante che li ha gia presi (la conferma delle visite) non attende
di nuovo quando `occupazioni.conferma` li richiede.

`ripeti_su_stallo` ripete l'intera transazione se PostgreSQL ne annulla una per stallo (rete di sicurezza:
con i lock in ordine non dovrebbe accadere); dopo l'ultimo tentativo l'esito e `ConflittoConcorrente`, che
le rotte traducono in 409, mai in 500.

Le chiavi contengono solo UUID e date: nessun dato personale.
"""

from __future__ import annotations

import asyncio
import random
import uuid
from collections.abc import Awaitable, Callable, Iterable
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection

STALLO = "40P01"
TENTATIVI_STALLO = 5


class ConflittoConcorrente(Exception):
    """La transazione e stata annullata per stallo a ogni tentativo: conflitto concorrente (409)."""


def giorni_toccati(inizio: datetime, fine: datetime, fuso: str) -> list[date]:
    """Giorni locali coperti dall'intervallo semiaperto [inizio, fine): a cavallo di mezzanotte sono due."""
    if inizio.tzinfo is None or fine.tzinfo is None:
        raise ValueError("istanti senza fuso")
    if not inizio < fine:
        raise ValueError("intervallo vuoto")
    z = ZoneInfo(fuso)
    primo = inizio.astimezone(z).date()
    ultimo = (fine - timedelta(microseconds=1)).astimezone(z).date()
    return [primo + timedelta(days=i) for i in range((ultimo - primo).days + 1)]


def chiave(tenant: uuid.UUID, sede: uuid.UUID, giorno: date) -> str:
    return f"hcm_ambito:{tenant}:{sede}:{giorno.isoformat()}"


def chiavi_ambito(tenant: uuid.UUID, ambiti: Iterable[tuple[uuid.UUID, date]]) -> list[str]:
    """Chiavi distinte e ORDINATE: l'ordine stabile e cio che impedisce lo stallo fra due conferme."""
    return sorted({chiave(tenant, s, g) for s, g in ambiti})


async def blocca(conn: AsyncConnection, chiavi: Iterable[str]) -> None:
    """Lock consultivi di transazione, nell'ordine dato (gia ordinato da `chiavi_ambito`)."""
    for k in chiavi:
        await conn.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": k})


async def blocca_intervalli(
    conn: AsyncConnection, tenant: uuid.UUID, intervalli: Iterable[tuple[uuid.UUID, datetime, datetime]]
) -> None:
    """Blocca gli ambiti di (sede, inizio, fine), leggendo il fuso di ciascuna sede dal database."""
    elenco = list(intervalli)
    if not elenco:
        return
    sedi = sorted({s for s, _, _ in elenco})
    fusi: dict[uuid.UUID, str] = dict(
        (
            await conn.execute(
                text("SELECT id, timezone FROM site WHERE tenant_id = :t AND id = ANY(:s)"),
                {"t": tenant, "s": sedi},
            )
        ).all()
    )
    ambiti: list[tuple[uuid.UUID, date]] = []
    for s, da, a in elenco:
        fuso = fusi.get(s)
        if fuso is None:  # sede inesistente o d'altra azienda: decide la FK all'inserimento
            continue
        ambiti.extend((s, g) for g in giorni_toccati(da, a, fuso))
    await blocca(conn, chiavi_ambito(tenant, ambiti))


def _stallo(exc: DBAPIError) -> bool:
    return getattr(exc.orig, "sqlstate", None) == STALLO


async def ripeti_su_stallo[T](
    transazione: Callable[[], Awaitable[T]], tentativi: int = TENTATIVI_STALLO
) -> T:
    """Esegue `transazione` (che apre e chiude da sé la propria transazione) e la ripete su 40P01."""
    for n in range(1, tentativi + 1):
        try:
            return await transazione()
        except DBAPIError as exc:
            if not _stallo(exc):
                raise
            if n == tentativi:
                raise ConflittoConcorrente from exc
            await asyncio.sleep(random.uniform(0.005, 0.02) * n)  # noqa: S311 (attesa casuale, non crittografia)
    raise AssertionError("non raggiungibile")
