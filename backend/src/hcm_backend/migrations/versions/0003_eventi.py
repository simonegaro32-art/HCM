"""Eventi in tempo reale dall'outbox (W-ARC-008, HCM-08 API-022/023).

Ogni evento dell'outbox ha un ambito di consegna (in M02 solo "tenant"; sede e operatore da M03).
L'id crescente dell'outbox è il cursore di recupero dopo una riconnessione.

Revision ID: 0003
Revises: 0002
"""

from __future__ import annotations

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE tec_outbox ADD COLUMN ambito text NOT NULL DEFAULT 'tenant'")
    op.execute("CREATE INDEX tec_outbox_cursore ON tec_outbox (tenant_id, ambito, id)")


def downgrade() -> None:
    op.execute("DROP INDEX tec_outbox_cursore")
    op.execute("ALTER TABLE tec_outbox DROP COLUMN ambito")
