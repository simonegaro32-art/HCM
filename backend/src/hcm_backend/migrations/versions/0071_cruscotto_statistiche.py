"""Disposizione della pagina delle statistiche (W-REP-001, W-REP-006; REQ-REP-001, REQ-REP-006; HCM-07 `dashboard_preference`; DEC-204;
DoR M10 §7).

`dashboard_preference` (0052) teneva una riga per autore e sede, per la pagina iniziale. Ora `dashboard_kind` distingue le due pagine, come
prevede HCM-07: `operativa` ha sempre una sede, `statistiche` mai, e ce n'e una per autore. Le righe che ci sono restano `operativa`, senza
cambiare versione. RLS, policy, trigger della versione e cancellazione con l'account restano quelli della 0052; al runtime si aggiunge solo
la colonna nuova in inserimento. Che autore e ruolo siano quelli della sessione lo impone il servizio (`statistiche_cruscotto.py`).

Rollback (fail closed): `downgrade` rifiuta (55000) se esistono disposizioni delle statistiche.

Revision ID: 0071
Revises: 0070
"""

# ruff: noqa: E501, S608 (SQL e testo della migrazione; nomi fissi)
from __future__ import annotations

from alembic import op

revision = "0071"
down_revision = "0070"
branch_labels = None
depends_on = None

T = "dashboard_preference"


def upgrade() -> None:
    op.execute(
        f"""
        ALTER TABLE {T}
            ADD COLUMN dashboard_kind text NOT NULL DEFAULT 'operativa',
            ALTER COLUMN site_id DROP NOT NULL,
            DROP CONSTRAINT {T}_layout_spec_check,
            ADD CONSTRAINT {T}_kind_check CHECK (dashboard_kind IN ('operativa', 'statistiche')),
            ADD CONSTRAINT {T}_sede_check CHECK ((dashboard_kind = 'operativa') = (site_id IS NOT NULL)),
            ADD CONSTRAINT {T}_layout_spec_check CHECK (
                CASE dashboard_kind
                    WHEN 'operativa' THEN jsonb_typeof(layout_spec) = 'array' AND octet_length(layout_spec::text) <= 2048
                    ELSE jsonb_typeof(layout_spec) = 'object' AND octet_length(layout_spec::text) <= 131072
                END)
        """
    )
    op.execute(
        f"CREATE UNIQUE INDEX {T}_statistiche_key ON {T} (tenant_id, account_id) WHERE dashboard_kind = 'statistiche'"
    )
    op.execute(f"GRANT INSERT (dashboard_kind) ON {T} TO hcm_runtime")


def downgrade() -> None:
    op.execute(f"LOCK TABLE public.{T} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{T} WHERE dashboard_kind = 'statistiche');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0071 rifiutato: esistono % disposizioni delle statistiche. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute(f"DROP INDEX {T}_statistiche_key")
    op.execute(
        f"""
        ALTER TABLE {T}
            DROP CONSTRAINT {T}_layout_spec_check,
            DROP CONSTRAINT {T}_sede_check,
            DROP CONSTRAINT {T}_kind_check,
            ALTER COLUMN site_id SET NOT NULL,
            DROP COLUMN dashboard_kind,
            ADD CONSTRAINT {T}_layout_spec_check CHECK (jsonb_typeof(layout_spec) = 'array' AND octet_length(layout_spec::text) <= 2048)
        """
    )
