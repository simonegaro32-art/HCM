"""Quando l'app puo richiamare l'attenzione di un operatore (W-CHT-013, W-CHT-015; CA-CHT-013-01, CA-CHT-015-01; HCM-03 §11.2; DEC-189).

- Solo nel turno effettivo: visita in corso e pausa interna comprese. Mai nell'intervallo fra due parti di un turno spezzato, fuori turno
  o durante un'assenza, nemmeno per cio che e urgente. Il messaggio non si perde: resta da leggere e si riepiloga al rientro.
- E una regola sola per tutto: avvisi, messaggi, annunci e, se il titolare scegliera un servizio esterno, la notifica ad app chiusa.
"""

# ruff: noqa: E501
from __future__ import annotations

import uuid
from datetime import datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

INDIETRO = timedelta(hours=48)  # nessun turno continuo e piu lungo

# un turno sta nel suo giorno di servizio; i due giorni in piu coprono i fusi e le mezzanotti. Senza, si rileggono tutti i turni della persona
# l'operatore `o` e in turno all'istante `:ora`
IN_TURNO = (
    "(EXISTS (SELECT 1 FROM shift_revision tr JOIN shift_segment tg ON tg.tenant_id = tr.tenant_id AND tg.shift_revision_id = tr.id "
    "WHERE tr.tenant_id = o.tenant_id AND tr.operator_id = o.id AND tr.superseded_at IS NULL "
    "AND tr.service_date BETWEEN CAST(CAST(:ora AS timestamptz) AS date) - 2 AND CAST(CAST(:ora AS timestamptz) AS date) + 2 "
    "AND tg.period @> CAST(:ora AS timestamptz)) "
    "AND NOT EXISTS (SELECT 1 FROM operator_unavailability tu WHERE tu.tenant_id = o.tenant_id AND tu.operator_id = o.id "
    "AND tu.cancelled_at IS NULL AND tu.period @> CAST(:ora AS timestamptz)))"
)
_TRATTI = text(
    "SELECT lower(g.period), upper(g.period) FROM shift_revision r JOIN shift_segment g ON g.tenant_id = r.tenant_id "
    "AND g.shift_revision_id = r.id WHERE r.tenant_id = :t AND r.operator_id = :op AND r.superseded_at IS NULL "
    "AND r.service_date BETWEEN CAST(CAST(:da AS timestamptz) AS date) - 2 AND CAST(CAST(:ora AS timestamptz) AS date) + 2 "
    "AND g.period && tstzrange(CAST(:da AS timestamptz), CAST(:ora AS timestamptz), '[]')"
)
_ASSENZE = text(
    "SELECT lower(period), upper(period) FROM operator_unavailability WHERE tenant_id = :t AND operator_id = :op "
    "AND cancelled_at IS NULL AND period && tstzrange(CAST(:da AS timestamptz), CAST(:ora AS timestamptz), '[]')"
)

Tratto = tuple[datetime | None, datetime | None]


def inizio(tratti: list[tuple[datetime, datetime]], assenze: list[Tratto], ora: datetime) -> datetime | None:
    """Da quando e in turno senza interruzioni; `None` se adesso non lo e. Lavoro e pausa attaccati sono un tratto solo."""
    if any((da is None or da <= ora) and (a is None or ora < a) for da, a in assenze):
        return None
    da = min((x for x, y in tratti if x <= ora < y), default=None)
    if da is None:
        return None
    for x, y in sorted(tratti, reverse=True):
        if x < da <= y:
            da = x
    return max([da, *(a for _, a in assenze if a is not None and da < a <= ora)])


async def da_quando(conn: AsyncConnection, t: uuid.UUID, op: uuid.UUID, ora: datetime) -> datetime | None:
    valori = {"t": t, "op": op, "ora": ora, "da": ora - INDIETRO}
    tratti = [(r[0], r[1]) for r in await conn.execute(_TRATTI, valori)]
    return inizio(tratti, [(r[0], r[1]) for r in await conn.execute(_ASSENZE, valori)], ora)
