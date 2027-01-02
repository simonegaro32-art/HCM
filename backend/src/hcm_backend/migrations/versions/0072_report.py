"""Risultati temporanei delle statistiche e modelli di report (W-REP-007, W-REP-009; REQ-REP-006, REQ-REP-007, REQ-REP-009; HCM-07 §13
`report_run`, `export_template`; DEC-205…208; DoR M10 §8).

- `report_run`: una domanda e il suo risultato, di chi l'ha fatta. Vive poco (`expires_at`): non e un archivio. Se il calcolo e un lavoro
  in coda l'id e quello del lavoro (`tec_job`), che ne tiene lo stato. Il risultato si scrive una volta e non cambia.
- `export_template`: modello personale; solo le scelte, mai i numeri. Salvarlo non avvia niente.

Dati personali di chi lavora in Direzione: RLS ENABLE + FORCE, FK composte; che l'autore sia quello della sessione lo impone il servizio
(`statistiche_report.py`). Si cancellano davvero, anche con l'account.

Rollback (fail closed): `downgrade` rifiuta (55000) se esistono modelli; i risultati sono temporanei.

Revision ID: 0072
Revises: 0071
"""

# ruff: noqa: E501, S608 (SQL e testo della migrazione; nomi fissi)
from __future__ import annotations

from alembic import op

revision = "0072"
down_revision = "0071"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
INSERT = {
    "report_run": "id, tenant_id, account_id, label, site_ids, question, metric_version, data_as_of, result, created_at, expires_at",
    "export_template": "id, tenant_id, account_id, template_kind, label, spec, format",
}
UPDATE = {
    "report_run": "metric_version, data_as_of, result, error_code, expires_at",
    "export_template": "label, spec, format",
}


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE report_run (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            label text CHECK (label = btrim(label) AND char_length(label) BETWEEN 1 AND 60),
            site_ids uuid[] NOT NULL CHECK (cardinality(site_ids) >= 1),
            question jsonb NOT NULL CHECK (jsonb_typeof(question) = 'object' AND octet_length(question::text) <= 65536),
            metric_version text,
            data_as_of timestamptz,
            result jsonb CHECK (jsonb_typeof(result) = 'object' AND octet_length(result::text) <= 8388608),
            error_code text CHECK (error_code IN ('troppo_lento', 'non_consentito', 'non_valido')),
            created_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,
            CONSTRAINT report_run_intero CHECK ((result IS NULL) = (data_as_of IS NULL) AND (result IS NULL) = (metric_version IS NULL)),
            CONSTRAINT report_run_un_esito CHECK (result IS NULL OR error_code IS NULL),
            CONSTRAINT report_run_breve CHECK (expires_at > created_at AND expires_at <= created_at + interval '1 day'),
            CONSTRAINT report_run_account_fk FOREIGN KEY (tenant_id, account_id) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute("CREATE INDEX report_run_autore_idx ON report_run (tenant_id, account_id, created_at DESC)")
    op.execute("CREATE INDEX report_run_scadenza_idx ON report_run (tenant_id, expires_at)")
    op.execute(
        """
        CREATE FUNCTION report_run_una_volta() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF OLD.result IS NOT NULL OR OLD.error_code IS NOT NULL THEN
                RAISE EXCEPTION 'report_run: un esito non si cambia' USING ERRCODE = '55000';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION report_run_una_volta() FROM PUBLIC")
    op.execute(
        "CREATE TRIGGER report_run_una_volta BEFORE UPDATE ON report_run FOR EACH ROW EXECUTE FUNCTION report_run_una_volta()"
    )
    op.execute(
        """
        CREATE TABLE export_template (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            template_kind text NOT NULL CHECK (template_kind IN ('direzionale')),
            label text NOT NULL CHECK (label = btrim(label) AND char_length(label) BETWEEN 1 AND 60),
            spec jsonb NOT NULL CHECK (jsonb_typeof(spec) = 'object' AND octet_length(spec::text) <= 32768),
            format text NOT NULL CHECK (format IN ('pdf', 'xlsx', 'csv')),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT export_template_account_fk FOREIGN KEY (tenant_id, account_id) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX export_template_nome_key ON export_template (tenant_id, account_id, template_kind, lower(label))"
    )
    op.execute(
        "CREATE TRIGGER export_template_versione BEFORE UPDATE ON export_template FOR EACH ROW EXECUTE FUNCTION hub_personale_versione()"
    )
    for t in INSERT:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {t}_tenant ON {t} USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
        )
        op.execute(f"REVOKE ALL ON {t} FROM PUBLIC, hcm_runtime, hcm_maintenance")
        op.execute(f"GRANT SELECT, DELETE ON {t} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({INSERT[t]}) ON {t} TO hcm_runtime")
        op.execute(f"GRANT UPDATE ({UPDATE[t]}) ON {t} TO hcm_runtime")
        op.execute(
            f"""
            DO $$
            DECLARE v_ruolo text;
            BEGIN
                FOREACH v_ruolo IN ARRAY ARRAY['hcm_retention', 'hcm_platform'] LOOP
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_ruolo) THEN
                        EXECUTE format('REVOKE ALL ON {t} FROM %I', v_ruolo);
                    END IF;
                END LOOP;
            END
            $$
            """
        )


def downgrade() -> None:
    op.execute("LOCK TABLE public.export_template IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.export_template);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0072 rifiutato: esistono % modelli di report. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP TABLE export_template")
    op.execute("DROP TABLE report_run")
    op.execute("DROP FUNCTION report_run_una_volta()")
