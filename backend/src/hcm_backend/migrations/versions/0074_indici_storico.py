"""Indici che mancavano con un anno di dati (W-ARC-019; REQ-ARC-019; DEC-215; DoR M11 §5).

Misurato su un'azienda con 118.000 visite: a ogni conferma il trigger `visit_risorse_liberate` e altre letture scorrevano tutte le
assegnazioni, tutti gli impegni e tutti i giri dell'azienda, e il tempo cresceva con lo storico. Ora ogni lettura trova le sue righe:

- le assegnazioni di una visita e gli impegni attivi di un giro;
- i giri di una sede per ora di rientro.

Nessun dato, vincolo, privilegio o criterio di accesso cambia. Rollback: si tolgono gli indici, senza perdere niente.

Revision ID: 0074
Revises: 0073
"""

# ruff: noqa: E501 (SQL e testo della migrazione)
from __future__ import annotations

from alembic import op

revision = "0074"
down_revision = "0073"
branch_labels = None
depends_on = None

INDICI = {
    "visit_role_assignment_visita_idx": "visit_role_assignment (tenant_id, visit_id)",
    "operator_commitment_blocco_idx": "operator_commitment (tenant_id, route_block_id) WHERE active",
    "vehicle_commitment_blocco_idx": "vehicle_commitment (tenant_id, route_block_id) WHERE active",
    "route_block_rientro_idx": "route_block (tenant_id, site_id, planned_return)",
}


def upgrade() -> None:
    for nome, dove in INDICI.items():
        op.execute(f"CREATE INDEX {nome} ON {dove}")


def downgrade() -> None:
    for nome in INDICI:
        op.execute(f"DROP INDEX {nome}")
