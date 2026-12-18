"""Conferma delle occupazioni esclusive di operatori e veicoli (W-VEH-001; REQ-VEH-001, CA-VEH-001-01,
TV-VEH-001; HCM-03 BR-TIM-007, SC-03-11; HCM-07 §9.2; migrazione 0041).

Servizio INTERNO, senza rotte API in M05 (DoR M05 §1.2 punto 4): lo usano le prove e, in M06, la conferma
delle visite. Lavora nella transazione del chiamante, che ha gia impostato il contesto dell'azienda
(`contesto.transazione_async`), e la riusa per tutto: in un unico SAVEPOINT disattiva le occupazioni
sostituite e inserisce le nuove; se una sola fallisce, nulla cambia e nessuno stato intermedio e visibile
(HCM-07:186).

Prima di scrivere prende i lock consultivi degli ambiti (azienda, sede, giorno locale) toccati da nuove e
sostituite, in ordine stabile (`ambito.blocca_intervalli`, issue #141): due conferme sugli stessi giorni si
mettono in fila invece di attendersi a vicenda sul vincolo di esclusione (40P01). I lock durano fino alla
fine della transazione del chiamante.

Verifiche, nell'ordine:
- occupazioni da sostituire: devono essere attive e dell'azienda, altrimenti `OccupazioneNonAttiva` (una
  conferma vecchia non sovrascrive quella di un altro, SC-03-11);
- veicoli: il trigger della 0041 legge la riga del veicolo `FOR SHARE` (si serializza con chi registra un
  fermo o un rientro o cambia stato, che la legge `FOR UPDATE`) e rifiuta un veicolo non attivo o con
  un'indisponibilita non annullata sull'intervallo; un veicolo di un'altra sede e rifiutato dalla FK
  composta: `NonConfermabile("veicolo_indisponibile")` (codice D14, DEC-80);
- inserimento: il vincolo di esclusione della 0041 (senza `site_id`) rifiuta ogni sovrapposizione con
  un'occupazione attiva della stessa risorsa, anche concorrente (la seconda transazione attende la prima e
  poi fallisce): `NonConfermabile("sovrapposizione")`. Operatore non attivo o sede non operativa per tutto
  l'intervallo (trigger della 0041, riga dell'operatore letta `FOR SHARE`): `RisorsaNonValida`. Ogni altro
  errore del database si propaga com'e.

Ogni nuova occupazione porta `source_schedule_revision_id` e `route_block_id` (0048: CHECK `NOT active OR ...`
e FK composte verso revisione, blocco e suoi membri); un'origine mancante o incoerente e un errore di database
che si propaga com'e (non e un esito di dominio).

Nessun nome di persona, codice o targa nelle eccezioni: solo il codice dell'esito.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import ambito

Risorsa = Literal["operatore", "veicolo"]
CodiceNonConfermabile = Literal["veicolo_indisponibile", "sovrapposizione"]
_RISORSE: tuple[Risorsa, ...] = ("operatore", "veicolo")
_TABELLA: dict[Risorsa, str] = {"operatore": "operator_commitment", "veicolo": "vehicle_commitment"}
_COLONNA: dict[Risorsa, str] = {"operatore": "operator_id", "veicolo": "vehicle_id"}


class NonConfermabile(Exception):
    """La conferma non e possibile: codice D14 (DEC-80)."""

    def __init__(self, codice: CodiceNonConfermabile) -> None:
        super().__init__(codice)
        self.codice: CodiceNonConfermabile = codice


class OccupazioneNonAttiva(Exception):
    """Un'occupazione da sostituire non esiste piu come attiva (gia sostituita da un'altra conferma)."""


class RisorsaNonValida(Exception):
    """Operatore non attivo o sede non operativa per l'intervallo (invarianti del database)."""


@dataclass(frozen=True)
class NuovaOccupazione:
    risorsa: Risorsa
    id_risorsa: uuid.UUID
    sede: uuid.UUID
    inizio: datetime
    fine: datetime
    route_block_id: uuid.UUID | None = None
    # revisione di calendario di origine (0047/0048): obbligatoria per ogni nuova occupazione attiva
    source_schedule_revision_id: uuid.UUID | None = None

    def __post_init__(self) -> None:
        if not self.inizio < self.fine:
            raise ValueError("occupazione vuota")


@dataclass(frozen=True)
class Sostituita:
    risorsa: Risorsa
    id: uuid.UUID


def _disattiva(risorsa: Risorsa) -> str:
    return (
        f"UPDATE {_TABELLA[risorsa]} SET active = false, deactivated_by = :a "  # noqa: S608
        "WHERE tenant_id = :t AND id = :i AND active RETURNING id"
    )


def _intervalli(risorsa: Risorsa) -> str:
    return (
        f"SELECT site_id, lower(occupied_range), upper(occupied_range) FROM {_TABELLA[risorsa]} "  # noqa: S608
        "WHERE tenant_id = :t AND id = ANY(:ids)"
    )


def _inserisci(risorsa: Risorsa) -> str:
    return (
        f"INSERT INTO {_TABELLA[risorsa]} (tenant_id, site_id, {_COLONNA[risorsa]}, occupied_range, "  # noqa: S608
        "route_block_id, source_schedule_revision_id, created_by) VALUES (:t, :s, :r, "
        "tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)'), :b, :o, :by) RETURNING id"
    )


async def conferma(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    account_id: uuid.UUID,
    nuove: Sequence[NuovaOccupazione],
    sostituisce: Sequence[Sostituita] = (),
) -> list[uuid.UUID]:
    """Disattiva `sostituisce` e inserisce `nuove` atomicamente; restituisce gli id nuovi nell'ordine dato."""
    ids: list[uuid.UUID] = []
    intervalli = [(n.sede, n.inizio, n.fine) for n in nuove]
    for risorsa in _RISORSE:
        da_sostituire = [x.id for x in sostituisce if x.risorsa == risorsa]
        if da_sostituire:
            righe = await conn.execute(text(_intervalli(risorsa)), {"t": tenant, "ids": da_sostituire})
            intervalli.extend((r[0], r[1], r[2]) for r in righe.all())
    await ambito.blocca_intervalli(conn, tenant, intervalli)
    try:
        async with conn.begin_nested():
            for s in sostituisce:
                fatto = (
                    await conn.execute(text(_disattiva(s.risorsa)), {"t": tenant, "i": s.id, "a": account_id})
                ).first()
                if fatto is None:
                    raise OccupazioneNonAttiva
            for n in nuove:
                nuovo = (
                    await conn.execute(
                        text(_inserisci(n.risorsa)),
                        {
                            "t": tenant,
                            "s": n.sede,
                            "r": n.id_risorsa,
                            "da": n.inizio,
                            "a": n.fine,
                            "b": n.route_block_id,
                            "o": n.source_schedule_revision_id,
                            "by": account_id,
                        },
                    )
                ).scalar_one()
                ids.append(nuovo)
    except IntegrityError as exc:
        sqlstate = getattr(exc.orig, "sqlstate", None)
        vincolo = str(getattr(getattr(exc.orig, "diag", None), "constraint_name", None) or "")
        if sqlstate == "23P01" and vincolo.endswith("_esclusiva"):
            raise NonConfermabile("sovrapposizione") from exc
        if vincolo in ("vehicle_commitment_risorsa_fk", "vehicle_commitment_disponibile"):
            raise NonConfermabile("veicolo_indisponibile") from exc
        if sqlstate == "23514" and vincolo == "":  # invarianti dell'operatore nel trigger della 0041
            raise RisorsaNonValida from exc
        raise
    return ids
