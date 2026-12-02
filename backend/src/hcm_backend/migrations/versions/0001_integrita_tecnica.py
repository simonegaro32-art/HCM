"""Tabelle tecniche per i meccanismi di integrità (W-ARC-017, REQ-ARC-017).

Nessuna tabella di dominio (M02): prenotazioni di una risorsa generica, indisponibilità e outbox.
- vincolo di esclusione: due prenotazioni confermate della stessa risorsa non si sovrappongono;
- indisponibilità registrabili anche se in conflitto (CON-03): il conflitto si segnala, non si blocca;
- versione ottimistica sulle prenotazioni; outbox scritto nella stessa transazione;
- RLS forzata per tenant su ogni tabella (preparazione a M03), anche per il proprietario.

Revision ID: 0001
Revises:
"""

from __future__ import annotations

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = ("tec_prenotazione", "tec_indisponibilita", "tec_outbox")


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS btree_gist")
    op.execute(
        """
        CREATE TABLE tec_prenotazione (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL,
            risorsa_id uuid NOT NULL,
            periodo tstzrange NOT NULL CHECK (NOT isempty(periodo)),
            stato text NOT NULL CHECK (stato IN ('confermata', 'annullata')),
            versione integer NOT NULL DEFAULT 1 CHECK (versione > 0),
            CONSTRAINT tec_prenotazione_no_sovrapposizioni
                EXCLUDE USING gist (tenant_id WITH =, risorsa_id WITH =, periodo WITH &&)
                WHERE (stato = 'confermata')
        )
        """
    )
    op.execute(
        """
        CREATE TABLE tec_indisponibilita (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL,
            risorsa_id uuid NOT NULL,
            periodo tstzrange NOT NULL CHECK (NOT isempty(periodo)),
            motivo text NOT NULL
        )
        """
    )
    op.execute(
        """
        CREATE TABLE tec_outbox (
            id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            tenant_id uuid NOT NULL,
            tipo text NOT NULL,
            aggregato_id uuid NOT NULL,
            payload jsonb NOT NULL,
            creato_il timestamptz NOT NULL DEFAULT now(),
            pubblicato_il timestamptz
        )
        """
    )
    op.execute("CREATE INDEX tec_outbox_da_pubblicare ON tec_outbox (id) WHERE pubblicato_il IS NULL")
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
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE {table}")
