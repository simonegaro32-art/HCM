"""Orari VERI in SQL: quando una visita o un giro finiscono contando il ritardo segnalato (DEC-138). Sono gli stessi di
`giri.Fermata.fine_reale` e `giri.GiroAttivo.impegno_reale`. Solo frammenti costanti, mai dati di chi chiama."""

# ruff: noqa: E501 (SQL)
from __future__ import annotations

# `f` = la fermata (route_stop) della revisione corrente di una visita
FINE_VISITA = (
    "GREATEST(f.planned_departure, (SELECT e.expected_end FROM visit_eta e WHERE e.tenant_id = f.tenant_id "
    "AND e.schedule_revision_id = f.visit_schedule_revision_id))"
)
# `b` = il giro (route_block): il rientro si sposta se una visita, anche non l'ultima, finisce dopo l'ora in cui si doveva ripartire
# In un giro riscritto con la squadra fuori (DEC-154) il ritardo si conta dal ritorno dall'ultima visita (`RITORNO_GIRO`): il
# rientro scritto puo gia comprendere quello di una visita tolta.
RITORNO_GIRO = (
    "(CASE WHEN b.rewritten_en_route THEN (SELECT max(l.planned_arrival) FROM route_leg l "
    "WHERE l.tenant_id = b.tenant_id AND l.route_block_id = b.id) END)"
)
RIENTRO_GIRO = (
    f"GREATEST(b.planned_return, COALESCE({RITORNO_GIRO}, b.planned_return) + COALESCE((SELECT GREATEST(max(e.expected_end) - max(z.planned_departure), interval '0') FROM route_stop z "  # noqa: S608 (frammento costante)
    "LEFT JOIN visit_eta e ON e.tenant_id = z.tenant_id AND e.schedule_revision_id = z.visit_schedule_revision_id "
    "WHERE z.tenant_id = b.tenant_id AND z.route_block_id = b.id AND z.visit_schedule_revision_id IS NOT NULL), interval '0'))"
)

__all__ = ["FINE_VISITA", "RIENTRO_GIRO", "RITORNO_GIRO"]
