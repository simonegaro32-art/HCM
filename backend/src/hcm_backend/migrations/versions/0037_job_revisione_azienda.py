"""Job nati prima di una disattivazione dell'azienda: scartati alla presa (issue #102, W-STA-003; DEC-77).

Residuo della revisione DEC-26 di W-CFG-009: alla riattivazione i job rimasti `in_coda` ripartivano con i
parametri originali, senza rivalidarli. Ora ogni job porta la revisione di accesso dell'azienda al momento
dell'invio (`tenant_access_revision`, la stessa di `tenant.access_revision`, che cresce a ogni
disattivazione e riattivazione: 0026). La presa esegue il job solo se la revisione e ancora quella;
altrimenti lo segna `scartato` (nuovo stato finale, mai eseguito) e chi lo aveva chiesto lo rilancia. I job
esistenti hanno la colonna NULL: valgono come nati nella revisione corrente
(nessun job operativo esiste ancora).

Nessun privilegio nuovo: `hcm_runtime` ha gia i DML di tabella su `tec_job` (0005); `hcm_maintenance` resta in
sola lettura.

Rollback: i job `scartato` diventano `fallito` (stato finale precedente, con l'errore che spiega il motivo),
poi la colonna si toglie e il vincolo sugli stati torna com'era.

Revision ID: 0037
Revises: 0036
"""

from __future__ import annotations

from alembic import op

revision = "0037"
down_revision = "0036"
branch_labels = None
depends_on = None

STATI = "'in_coda', 'in_esecuzione', 'completato', 'fallito'"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE tec_job ADD COLUMN tenant_access_revision bigint CHECK (tenant_access_revision >= 1)"
    )
    op.execute("ALTER TABLE tec_job DROP CONSTRAINT tec_job_stato_check")
    op.execute(
        f"ALTER TABLE tec_job ADD CONSTRAINT tec_job_stato_check CHECK (stato IN ({STATI}, 'scartato'))"
    )


def downgrade() -> None:
    # I job scartati diventano `fallito` (stato finale gia noto prima della 0037, mai rieseguito): l'errore
    # `azienda_disattivata_dopo_l_invio` resta e dice perche. Con FORCE RLS si passa azienda per azienda.
    op.execute("LOCK TABLE public.tec_job IN SHARE ROW EXCLUSIVE MODE")
    op.execute("ALTER TABLE tec_job DROP CONSTRAINT tec_job_stato_check")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                UPDATE public.tec_job SET stato = 'fallito' WHERE stato = 'scartato';
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
        END
        $$
        """
    )
    op.execute(f"ALTER TABLE tec_job ADD CONSTRAINT tec_job_stato_check CHECK (stato IN ({STATI}))")
    op.execute("ALTER TABLE tec_job DROP COLUMN tenant_access_revision")
