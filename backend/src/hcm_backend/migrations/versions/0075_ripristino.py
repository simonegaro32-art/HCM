"""Memoria dei ripristini del database (W-ARC-019, W-SEC-013; REQ-SEC-013; HCM-10 INF-027; SY-10; DEC-222; DoR M11 §7).

Dopo un ripristino a un istante il server ha dimenticato cio che aveva ricevuto dopo. I telefoni devono saperlo, per rimandare le
registrazioni che il server aveva gia confermato: senza, sparirebbero in silenzio.

- `restore_event`: a quale istante e tornato il database e quando si e riaperto. Una riga per azienda e per ripristino, sola aggiunta,
  scritta dalla procedura di ripristino (proprietario). L'API la legge soltanto.
- `session.revoked_reason` ammette `restore`: le sessioni chiuse da un ripristino. Diverso da `admin`, che toglie valore al lavoro fatto
  senza rete dopo la chiusura: qui nessuno ha tolto l'accesso alla persona.

Rollback: rifiutato (55000, nessuna modifica) se c'e stato un ripristino negli ultimi trenta giorni, perche i telefoni possono ancora
doverlo sapere. Le sessioni chiuse con `restore` diventano `logout` e restano chiuse.

Revision ID: 0075
Revises: 0074
"""

# ruff: noqa: E501 (SQL e testo della migrazione)
from __future__ import annotations

from alembic import op

revision = "0075"
down_revision = "0074"
branch_labels = None
depends_on = None

MOTIVI = ("logout", "user_revoke", "revoke_others", "refresh_reuse", "admin")


def _motivi(valori: tuple[str, ...]) -> None:
    elenco = ", ".join(f"'{v}'" for v in valori)
    op.execute("ALTER TABLE session DROP CONSTRAINT session_revoked_reason_check")
    op.execute(
        f"ALTER TABLE session ADD CONSTRAINT session_revoked_reason_check CHECK (revoked_reason IN ({elenco}))"
    )


def upgrade() -> None:
    _motivi((*MOTIVI, "restore"))
    op.execute(
        """
        CREATE TABLE restore_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            recovered_to timestamptz NOT NULL,
            reopened_at timestamptz NOT NULL,
            CONSTRAINT restore_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT restore_event_ordine CHECK (reopened_at >= recovered_to)
        )
        """
    )
    op.execute("ALTER TABLE restore_event ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE restore_event FORCE ROW LEVEL SECURITY")
    regola = "tenant_id = NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
    op.execute(f"CREATE POLICY restore_event_tenant ON restore_event USING ({regola}) WITH CHECK ({regola})")
    op.execute(
        "CREATE TRIGGER restore_event_no_change BEFORE UPDATE OR DELETE ON restore_event "
        "FOR EACH ROW EXECUTE FUNCTION retention_registro_immutabile()"
    )
    op.execute(
        "CREATE TRIGGER restore_event_no_truncate BEFORE TRUNCATE ON restore_event "
        "FOR EACH STATEMENT EXECUTE FUNCTION retention_registro_immutabile()"
    )
    op.execute("REVOKE ALL ON restore_event FROM PUBLIC, hcm_runtime, hcm_maintenance")
    op.execute(
        """
        DO $$
        DECLARE v_ruolo text;
        BEGIN
            FOREACH v_ruolo IN ARRAY ARRAY['hcm_retention', 'hcm_platform'] LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_ruolo) THEN
                    EXECUTE format('REVOKE ALL ON restore_event FROM %I', v_ruolo);
                END IF;
            END LOOP;
        END
        $$
        """
    )
    op.execute("GRANT SELECT ON restore_event TO hcm_runtime")


def downgrade() -> None:
    op.execute("ALTER TABLE session DISABLE TRIGGER session_invarianti")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                IF EXISTS (SELECT 1 FROM public.restore_event WHERE reopened_at > now() - interval '30 days') THEN
                    RAISE EXCEPTION 'downgrade 0075 rifiutato: c''e stato un ripristino negli ultimi trenta giorni e i telefoni '
                        'possono ancora doverlo sapere. Nessuna modifica eseguita.' USING ERRCODE = '55000';
                END IF;
                UPDATE public.session SET revoked_reason = 'logout' WHERE revoked_reason = 'restore';
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
        END
        $$
        """
    )
    op.execute("SET CONSTRAINTS ALL IMMEDIATE")
    op.execute("ALTER TABLE session ENABLE TRIGGER session_invarianti")
    op.execute("DROP TABLE restore_event")
    _motivi(MOTIVI)
