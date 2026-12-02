"""Allegati: metadati in PostgreSQL, contenuto nello storage S3 (W-ARC-010, HCM-10 INF-012).

Stato: in_quarantena → pulito | infetto; rimosso dopo la rimozione coordinata (indice e storage).
L'indice di ricerca è separato e si svuota nella stessa transazione della rimozione.

Revision ID: 0004
Revises: 0003
"""

from __future__ import annotations

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None
TABLES = ("tec_allegato", "tec_indice_allegato")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tec_allegato (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL,
            stato text NOT NULL DEFAULT 'in_quarantena'
                CHECK (stato IN ('in_quarantena', 'pulito', 'infetto', 'rimosso')),
            tipo_mime text NOT NULL,
            dimensione bigint NOT NULL CHECK (dimensione > 0),
            sha256 text NOT NULL,
            firma_virus text,
            oggetto_eliminato boolean NOT NULL DEFAULT false,
            creato_il timestamptz NOT NULL DEFAULT now(),
            aggiornato_il timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE tec_indice_allegato (
            allegato_id uuid PRIMARY KEY REFERENCES tec_allegato (id) ON DELETE CASCADE,
            tenant_id uuid NOT NULL,
            testo text NOT NULL
        )
        """
    )
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY {table}_tenant ON {table}
                USING (tenant_id = NULLIF(current_setting('hcm.tenant_id', true), '')::uuid)
                WITH CHECK (tenant_id = NULLIF(current_setting('hcm.tenant_id', true), '')::uuid)
            """
        )


def downgrade() -> None:
    op.execute("DROP TABLE tec_indice_allegato")
    op.execute("DROP TABLE tec_allegato")
