"""Orari VERI in SQL: quando una visita o un giro finiscono contando il ritardo segnalato (DEC-138). Sono gli stessi di
`giri.Fermata.fine_reale` e `giri.GiroAttivo.impegno_reale`. Solo frammenti costanti, mai dati di chi chiama."""

# ruff: noqa: E501 (SQL)
from __future__ import annotations

# `f` = la fermata (route_stop) della revisione corrente di una visita
FINE_VISITA = (
    "GREATEST(f.planned_departure, (SELECT e.expected_end FROM visit_eta e WHERE e.tenant_id = f.tenant_id "
    "AND e.schedule_revision_id = f.visit_schedule_revision_id))"
)
# `b` = il giro (route_block): il ritardo dell'ultima visita sposta il rientro
RIENTRO_GIRO = (
    "(b.planned_return + COALESCE((SELECT GREATEST(e.expected_end - z.planned_departure, interval '0') FROM route_stop z "
    "JOIN visit_eta e ON e.tenant_id = z.tenant_id AND e.schedule_revision_id = z.visit_schedule_revision_id "
    "WHERE z.tenant_id = b.tenant_id AND z.route_block_id = b.id AND z.stop_order = (SELECT max(u.stop_order) - 1 "
    "FROM route_stop u WHERE u.tenant_id = b.tenant_id AND u.route_block_id = b.id)), interval '0'))"
)

__all__ = ["FINE_VISITA", "RIENTRO_GIRO"]
