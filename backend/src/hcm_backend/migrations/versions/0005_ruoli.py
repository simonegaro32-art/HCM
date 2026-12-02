"""Ruolo runtime separato dal proprietario dello schema (W-SEC-014; HCM-10 INF-010).

Le migrazioni girano col ruolo proprietario (migrator); le richieste usano un ruolo di login membro di
`hcm_runtime`, che ha solo SELECT/INSERT/UPDATE/DELETE sulle tabelle: niente DDL, niente proprietà
delle tabelle protette, niente BYPASSRLS. I privilegi predefiniti coprono le tabelle delle migrazioni
successive. Il ruolo `hcm_runtime` lo crea il provisioning (compose, test): se manca la migrazione
fallisce, invece di lasciare l'applicazione senza separazione.

Revision ID: 0005
Revises: 0004
"""

from __future__ import annotations

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None
DML = "SELECT, INSERT, UPDATE, DELETE"


def upgrade() -> None:
    op.execute(f"GRANT {DML} ON ALL TABLES IN SCHEMA public TO hcm_runtime")
    op.execute("GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO hcm_runtime")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT {DML} ON TABLES TO hcm_runtime")
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO hcm_runtime")
    op.execute("GRANT USAGE ON SCHEMA public TO hcm_runtime")
    # Il registro delle migrazioni resta del migrator: il runtime lo legge soltanto.
    op.execute("REVOKE INSERT, UPDATE, DELETE ON alembic_version FROM hcm_runtime")


def downgrade() -> None:
    op.execute("ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM hcm_runtime")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE {DML} ON TABLES FROM hcm_runtime")
    op.execute("REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM hcm_runtime")
    op.execute("REVOKE ALL ON ALL TABLES IN SCHEMA public FROM hcm_runtime")
    op.execute("REVOKE USAGE ON SCHEMA public FROM hcm_runtime")
