"""Scrittura del percorso di UNA visita (W-HUB-006, W-HUB-003; HCM-07 §9 `route_block`, `route_block_member`, `route_stop`,
`route_leg`, `visit_role_assignment`; DEC-98 p.1; DEC-105).

Un blocco sede -> domicilio -> sede con equipaggio, fermate, tratte, assegnazioni e le occupazioni corrispondenti. Lo usano la
conferma di una proposta e la modifica assistita, cosi le due scritture non possono divergere. Lavora nella transazione
del chiamante, DOPO la rivalidazione sotto lock: qui non si decide nulla.
"""

# ruff: noqa: E501 (SQL; i frammenti sono costanti)
from __future__ import annotations

import uuid

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import viaggi
from hcm_backend.occupazioni import NuovaOccupazione
from hcm_backend.pianificazione import PianCambio
from hcm_backend.slot import SedeDati

_BLOCCO = text(
    "INSERT INTO route_block (id, tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, "
    "planned_return, start_anchor_kind, end_anchor_kind) VALUES (:id, :t, :s, :rev, :v, :pd, :pr, 'sede', 'sede')"
)
_MEMBRO = text(
    "INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role) "
    "VALUES (:t, :s, :b, :o, :r)"
)
_FERMATA = text(
    "INSERT INTO route_stop (id, tenant_id, site_id, route_block_id, stop_order, kind, visit_schedule_revision_id, "
    "planned_arrival, planned_start, planned_departure) VALUES (:id, :t, :s, :b, :n, :k, :vr, :ar, :st, :dp)"
)
_TRATTA = text(
    "INSERT INTO route_leg (tenant_id, site_id, route_block_id, from_stop_id, to_stop_id, planned_departure, "
    "planned_arrival, nominal_travel_s, buffer_s, travel_source) "
    "VALUES (:t, :s, :b, :da, :a, :pd, :pa, :nom, :buf, 'matrice_finta')"
)
_ASSEGNA = text(
    "INSERT INTO visit_role_assignment (tenant_id, site_id, visit_id, visit_schedule_revision_id, occurrence_id, "
    "occurrence_role_slot_id, operator_id, route_block_id) VALUES (:t, :s, :v, :vr, :o, :slot, :op, :b)"
)


async def scrivi_blocco(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, revisione: uuid.UUID, blocco: uuid.UUID, c: PianCambio
) -> None:
    """Blocco e membri (in ordine di operatore)."""
    await conn.execute(
        _BLOCCO,
        {"id": blocco, "t": t, "s": s, "rev": revisione, "v": c.vehicle_id, "pd": c.planned_departure, "pr": c.planned_return},
    )  # fmt: skip
    for a in sorted(c.assignments, key=lambda a: str(a.operator_id)):
        await conn.execute(_MEMBRO, {"t": t, "s": s, "b": blocco, "o": a.operator_id, "r": a.member_role})


async def scrivi_fermate(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    blocco: uuid.UUID,
    revisione_visita: uuid.UUID,
    visita: uuid.UUID,
    c: PianCambio,
    sede: SedeDati,
    domicilio: viaggi.Punto | None,
) -> None:
    """Fermate, tratte (viaggi ricalcolati adesso) e assegnazioni della revisione della visita."""
    f1, f2, f3 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    for fid, n, k, vr, arr, st, dp in (
        (f1, 1, "sede", None, c.planned_departure, None, None),
        (f2, 2, "visita", revisione_visita, c.proposed_start, c.proposed_start, c.proposed_end),
        (f3, 3, "sede", None, c.planned_return, None, None),
    ):
        await conn.execute(
            _FERMATA,
            {"id": fid, "t": t, "s": s, "b": blocco, "n": n, "k": k, "vr": vr, "ar": arr, "st": st, "dp": dp},
        )
    andata = viaggi.minuti(sede.coordinate, domicilio, c.proposed_start, sede.fuso)
    ritorno = viaggi.minuti(domicilio, sede.coordinate, c.proposed_end, sede.fuso)
    for f_da, f_a, pd, pa, nom in (
        (f1, f2, c.planned_departure, c.proposed_start, andata),
        (f2, f3, c.proposed_end, c.planned_return, ritorno),
    ):
        await conn.execute(
            _TRATTA,
            {"t": t, "s": s, "b": blocco, "da": f_da, "a": f_a, "pd": pd, "pa": pa, "nom": nom * 60,
             "buf": sede.margine.minuti(nom) * 60},
        )  # fmt: skip
    for a in c.assignments:
        await conn.execute(
            _ASSEGNA,
            {"t": t, "s": s, "v": visita, "vr": revisione_visita, "o": c.occurrence_id,
             "slot": a.occurrence_role_slot_id, "op": a.operator_id, "b": blocco},
        )  # fmt: skip


def occupazioni_nuove(
    s: uuid.UUID, revisione: uuid.UUID, blocco: uuid.UUID, c: PianCambio
) -> list[NuovaOccupazione]:
    """Un'occupazione per ogni membro e una per il mezzo, per tutto il blocco."""
    da, a = c.planned_departure, c.planned_return
    return [
        *(NuovaOccupazione("operatore", x.operator_id, s, da, a, blocco, revisione) for x in c.assignments),
        NuovaOccupazione("veicolo", c.vehicle_id, s, da, a, blocco, revisione),
    ]
