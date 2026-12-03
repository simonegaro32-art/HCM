"""Meccanismi di integrità sul database (W-ARC-017, REQ-ARC-017; HCM-05 ARCH-VAL-003/006/008).

Il database è l'arbitro finale: il vincolo di esclusione decide tra conferme concorrenti, la
versione ottimistica rifiuta aggiornamenti basati su dati vecchi, l'outbox si scrive nella stessa
transazione dell'effetto. Il tenant è impostato con set_config locale alla transazione: alla fine
della transazione (commit o rollback) sparisce, quindi una connessione riusata dal pool non lo eredita.
"""

from __future__ import annotations

import asyncio
import json
import random
import uuid
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

EXCLUSION_VIOLATION = "23P01"
# Inserimenti concorrenti sullo stesso vincolo di esclusione possono andare in stallo fra loro:
# PostgreSQL ne annulla uno con 40P01. La transazione si ripete da capo (al più TENTATIVI_STALLO volte);
# al nuovo tentativo l'esito è la prenotazione o il Conflitto, mai una sovrascrittura.
DEADLOCK = "40P01"
TENTATIVI_STALLO = 5


class Conflitto(Exception):
    """La risorsa è già impegnata nel periodo richiesto (vincolo di esclusione)."""


class VersioneSuperata(Exception):
    """L'aggiornamento si basava su una versione non più corrente (versione ottimistica)."""


@dataclass(frozen=True)
class Prenotazione:
    id: uuid.UUID
    versione: int


async def imposta_tenant(conn: AsyncConnection, tenant_id: uuid.UUID) -> None:
    """Tenant valido solo fino alla fine della transazione corrente (is_local = true)."""
    await conn.execute(text("SELECT set_config('hcm.tenant_id', :t, true)"), {"t": str(tenant_id)})


def _sqlstate(exc: IntegrityError) -> str | None:
    return getattr(exc.orig, "sqlstate", None)


async def conferma(
    engine: AsyncEngine, tenant_id: uuid.UUID, risorsa_id: uuid.UUID, inizio: datetime, fine: datetime
) -> Prenotazione:
    """Conferma una prenotazione e scrive l'evento in outbox, atomicamente. Conflitto se sovrapposta."""
    for tentativo in range(1, TENTATIVI_STALLO + 1):
        try:
            return await _conferma_una_volta(engine, tenant_id, risorsa_id, inizio, fine)
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) != DEADLOCK or tentativo == TENTATIVI_STALLO:
                raise
            await asyncio.sleep(random.uniform(0.005, 0.02) * tentativo)  # noqa: S311 (attesa casuale, non crittografia)
    raise AssertionError("non raggiungibile")


async def _conferma_una_volta(
    engine: AsyncEngine, tenant_id: uuid.UUID, risorsa_id: uuid.UUID, inizio: datetime, fine: datetime
) -> Prenotazione:
    try:
        async with engine.begin() as conn:
            await imposta_tenant(conn, tenant_id)
            # Conferme sulla stessa risorsa in fila, una alla volta, fino alla fine della transazione:
            # senza, gli inserimenti concorrenti sul vincolo di esclusione si bloccano a vicenda (40P01)
            # e possono ripetersi in stallo. Il vincolo resta l'arbitro; risorse diverse non si attendono.
            await conn.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))"),
                {"chiave": f"tec_prenotazione:{tenant_id}:{risorsa_id}"},
            )
            row = (
                await conn.execute(
                    text(
                        "INSERT INTO tec_prenotazione (tenant_id, risorsa_id, periodo, stato) "
                        "VALUES (:t, :r, tstzrange(:i, :f, '[)'), 'confermata') RETURNING id, versione"
                    ),
                    {"t": tenant_id, "r": risorsa_id, "i": inizio, "f": fine},
                )
            ).one()
            await conn.execute(
                text(
                    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload) "
                    "VALUES (:t, 'prenotazione.confermata', :a, CAST(:p AS jsonb))"
                ),
                {"t": tenant_id, "a": row.id, "p": json.dumps({"versione": row.versione})},
            )
            return Prenotazione(row.id, row.versione)
    except IntegrityError as exc:
        if _sqlstate(exc) == EXCLUSION_VIOLATION:
            raise Conflitto(str(risorsa_id)) from None
        raise


async def annulla(engine: AsyncEngine, tenant_id: uuid.UUID, prenotazione: Prenotazione) -> Prenotazione:
    """Annulla solo se la versione letta è ancora corrente; evento in outbox nella stessa transazione."""
    async with engine.begin() as conn:
        await imposta_tenant(conn, tenant_id)
        row = (
            await conn.execute(
                text(
                    "UPDATE tec_prenotazione SET stato = 'annullata', versione = versione + 1 "
                    "WHERE id = :id AND versione = :v RETURNING id, versione"
                ),
                {"id": prenotazione.id, "v": prenotazione.versione},
            )
        ).one_or_none()
        if row is None:
            raise VersioneSuperata(str(prenotazione.id))
        await conn.execute(
            text(
                "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload) "
                "VALUES (:t, 'prenotazione.annullata', :a, CAST(:p AS jsonb))"
            ),
            {"t": tenant_id, "a": row.id, "p": json.dumps({"versione": row.versione})},
        )
        return Prenotazione(row.id, row.versione)


async def registra_indisponibilita(
    engine: AsyncEngine,
    tenant_id: uuid.UUID,
    risorsa_id: uuid.UUID,
    inizio: datetime,
    fine: datetime,
    motivo: str,
) -> list[uuid.UUID]:
    """Registra sempre l'indisponibilità reale (CON-03) e restituisce le prenotazioni confermate in conflitto.

    Le prenotazioni non vengono toccate: il conflitto va segnalato e gestito, mai risolto in silenzio.
    """
    async with engine.begin() as conn:
        await imposta_tenant(conn, tenant_id)
        await conn.execute(
            text(
                "INSERT INTO tec_indisponibilita (tenant_id, risorsa_id, periodo, motivo) "
                "VALUES (:t, :r, tstzrange(:i, :f, '[)'), :m)"
            ),
            {"t": tenant_id, "r": risorsa_id, "i": inizio, "f": fine, "m": motivo},
        )
        rows = await conn.execute(
            text(
                "SELECT id FROM tec_prenotazione WHERE risorsa_id = :r AND stato = 'confermata' "
                "AND periodo && tstzrange(:i, :f, '[)') ORDER BY id"
            ),
            {"r": risorsa_id, "i": inizio, "f": fine},
        )
        conflitti = [r.id for r in rows]
        for pid in conflitti:
            await conn.execute(
                text(
                    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload) "
                    "VALUES (:t, 'prenotazione.non_fattibile', :a, CAST(:p AS jsonb))"
                ),
                {"t": tenant_id, "a": pid, "p": json.dumps({"motivo": "indisponibilita"})},
            )
        return conflitti


async def risorsa_libera(
    engine: AsyncEngine, tenant_id: uuid.UUID, risorsa_id: uuid.UUID, inizio: datetime, fine: datetime
) -> bool:
    """Lettura di disponibilità (può finire in cache). Non autorizza nulla: decide solo conferma()."""
    async with engine.begin() as conn:
        await imposta_tenant(conn, tenant_id)
        occupata = (
            await conn.execute(
                text(
                    "SELECT EXISTS (SELECT 1 FROM tec_prenotazione WHERE risorsa_id = :r "
                    "AND stato = 'confermata' AND periodo && tstzrange(:i, :f, '[)'))"
                ),
                {"r": risorsa_id, "i": inizio, "f": fine},
            )
        ).scalar_one()
        return not bool(occupata)
