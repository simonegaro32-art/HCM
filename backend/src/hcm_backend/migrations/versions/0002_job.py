"""Stato autorevole dei job in PostgreSQL (W-ARC-007, HCM-05 ARC-DES-012/013).

Il broker trasporta solo (id job, tenant); stato, tentativi, esito ed errori stanno qui.
Chiave di deduplica per tenant e tipo; lease per recuperare i job di un worker caduto.

Revision ID: 0002
Revises: 0001
"""

from __future__ import annotations

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tec_job (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL,
            tipo text NOT NULL,
            priorita smallint NOT NULL CHECK (priorita BETWEEN 1 AND 4),
            chiave_dedup text NOT NULL,
            parametri jsonb NOT NULL DEFAULT '{}'::jsonb,
            stato text NOT NULL DEFAULT 'in_coda'
                CHECK (stato IN ('in_coda', 'in_esecuzione', 'completato', 'fallito')),
            tentativi integer NOT NULL DEFAULT 0 CHECK (tentativi >= 0),
            max_tentativi integer NOT NULL DEFAULT 3 CHECK (max_tentativi > 0),
            esito jsonb,
            errore text,
            lease_fino timestamptz,
            creato_il timestamptz NOT NULL DEFAULT now(),
            aggiornato_il timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT tec_job_dedup UNIQUE (tenant_id, tipo, chiave_dedup)
        )
        """
    )
    op.execute(
        "CREATE INDEX tec_job_da_riconciliare ON tec_job (stato, aggiornato_il) "
        "WHERE stato IN ('in_coda', 'in_esecuzione')"
    )
    op.execute("ALTER TABLE tec_job ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE tec_job FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY tec_job_tenant ON tec_job
            USING (tenant_id = NULLIF(current_setting('hcm.tenant_id', true), '')::uuid)
            WITH CHECK (tenant_id = NULLIF(current_setting('hcm.tenant_id', true), '')::uuid)
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE tec_job")
