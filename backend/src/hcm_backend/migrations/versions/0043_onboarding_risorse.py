"""Passi delle risorse nell'onboarding (residuo n.2 di G-M04; REQ-CFG-010, HCM-15 r.142; DEC-86).

Il CHECK di `onboarding_progress.current_step` (0030) ammetteva solo i passi di M04. Con M05 il wizard puo
riprendere anche da `operatori`, `veicoli` e `turni`. Nessun'altra modifica: lo stato resta una riga per
azienda, congelata dopo il completamento.

Rollback (fail closed): rifiuta (55000, nessuna modifica) se una riga e ferma su uno dei passi nuovi.

Revision ID: 0043
Revises: 0042
"""

from __future__ import annotations

from alembic import op

revision = "0043"
down_revision = "0042"
branch_labels = None
depends_on = None

M04 = "'azienda', 'sedi', 'qualifiche', 'prestazioni', 'parametri', 'verifica'"
M05 = M04 + ", 'operatori', 'veicoli', 'turni'"


def upgrade() -> None:
    op.execute("ALTER TABLE onboarding_progress DROP CONSTRAINT onboarding_progress_current_step_check")
    op.execute(
        "ALTER TABLE onboarding_progress ADD CONSTRAINT onboarding_progress_current_step_check "
        f"CHECK (current_step IN ({M05}))"
    )


def downgrade() -> None:
    op.execute("LOCK TABLE public.onboarding_progress IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.onboarding_progress
                                  WHERE current_step IN ('operatori', 'veicoli', 'turni'));
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0043 rifiutato: % onboarding fermi su un passo delle risorse. '
                    'Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("ALTER TABLE onboarding_progress DROP CONSTRAINT onboarding_progress_current_step_check")
    op.execute(
        "ALTER TABLE onboarding_progress ADD CONSTRAINT onboarding_progress_current_step_check "
        f"CHECK (current_step IN ({M04}))"
    )
