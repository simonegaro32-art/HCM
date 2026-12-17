"""Importazione dei turni da Excel: lotti e righe di anteprima (W-STA-003; REQ-STA-003, CA-STA-003-01,
REQ-STA-015; DEC-78).

HCM-07:127-128 (`shift_import_batch`, `shift_import_row`), DAT-003 (FK composte), DAT-019 (RLS fail closed),
DAT-020 (lock di sede: nell'applicazione); HCM-08:135-138 (`S/shift-imports`).

Tabelle tenant-scoped come 0028-0036: RLS ENABLE + FORCE, UNA policy USING e WITH CHECK su `tenant_id`, FK
composte `(tenant_id, x)`.

- `shift_import_batch`: un caricamento per UNA sede e UN periodo dichiarato (`coverage_start` ..
  `coverage_end`, estremi compresi, al piu 62 giorni). Nasce `anteprima`; poi una sola transizione:
  `confermato` (chi e quando: `confirmed_at` lo fissa il database) oppure `superato` (un'anteprima piu nuova
  della stessa sede, o scartata). `content_digest` = SHA-256 del file (il file NON si conserva, DEC-78);
  `base_digest` = impronta delle revisioni correnti della sede nel periodo quando si e fatta l'anteprima:
  alla conferma si ricalcola e, se diversa, l'anteprima e superata (HCM-08:129). Nessun DELETE.
- `shift_import_row`: righe di anteprima MINIME (HCM-07:128): numero di riga del foglio, operatore risolto
  (mai il codice o il nome letti dal file), giorno, tipo, ore locali e codici di errore. Nascono solo nella
  transazione che crea il lotto (stesso `now()`), mai modificate; si CANCELLANO quando il lotto esce
  dall'anteprima (conferma o superamento): mai mentre il lotto e in anteprima.
- `shift_revision.import_batch_id`: ora FK composta verso il lotto; un trigger ammette una revisione
  `import` solo se il lotto e della stessa sede, il giorno e nel periodo e il lotto e stato confermato NELLA
  STESSA transazione (l'import confermato diventa attivo insieme alle sue revisioni: `activated_at` di
  DAT-010 = `confirmed_at` = `created_at` delle revisioni).

Privilegi minimi: `hcm_runtime` SELECT e INSERT a colonne su entrambe, UPDATE solo di
`status, confirmed_by, confirmed_at` del lotto, DELETE solo delle righe. Nessun privilegio a manutenzione,
conservazione, piattaforma.

Rollback fail closed (come 0036): rifiuta se esiste anche un solo lotto o riga, azienda per azienda.

Revision ID: 0038
Revises: 0037
"""

from __future__ import annotations

from alembic import op

revision = "0038"
down_revision = "0037"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLE = ("shift_import_batch", "shift_import_row")
INSERT = {
    "shift_import_batch": (
        "tenant_id, site_id, coverage_start, coverage_end, content_digest, base_digest, row_count, "
        "error_count, created_by"
    ),
    "shift_import_row": (
        "tenant_id, batch_id, row_no, operator_id, service_date, kind, start_local, end_local, error_codes"
    ),
}
ORA = r"^([01][0-9]|2[0-3]):[0-5][0-9]$|^24:00$"


def _rls(tabella: str) -> None:
    op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabella}_tenant ON {tabella} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE shift_import_batch (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            coverage_start date NOT NULL,
            coverage_end date NOT NULL,
            status text NOT NULL DEFAULT 'anteprima'
                CHECK (status IN ('anteprima', 'confermato', 'superato')),
            content_digest text NOT NULL CHECK (content_digest ~ '^[0-9a-f]{64}$'),
            base_digest text NOT NULL CHECK (base_digest ~ '^[0-9a-f]{64}$'),
            row_count integer NOT NULL CHECK (row_count BETWEEN 0 AND 5000),
            error_count integer NOT NULL CHECK (error_count >= 0 AND error_count <= row_count),
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            confirmed_by uuid,
            confirmed_at timestamptz,
            CONSTRAINT shift_import_batch_periodo CHECK (
                coverage_end >= coverage_start AND coverage_end - coverage_start < 62
            ),
            CONSTRAINT shift_import_batch_conferma_coerente CHECK (
                (status = 'confermato') = (confirmed_by IS NOT NULL)
                AND (confirmed_by IS NULL) = (confirmed_at IS NULL)
            ),
            CONSTRAINT shift_import_batch_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT shift_import_batch_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT shift_import_batch_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT shift_import_batch_confirmed_by_fk FOREIGN KEY (tenant_id, confirmed_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX shift_import_batch_sede_idx ON shift_import_batch (tenant_id, site_id, created_at) "
        "WHERE status = 'anteprima'"
    )
    op.execute(
        """
        CREATE FUNCTION shift_import_batch_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.status <> 'anteprima' OR NEW.confirmed_by IS NOT NULL OR NEW.confirmed_at IS NOT NULL
                THEN
                    RAISE EXCEPTION 'shift_import_batch: un lotto nasce in anteprima'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.status <> 'anteprima' THEN
                RAISE EXCEPTION 'shift_import_batch: lotto gia confermato o superato, di sola lettura'
                    USING ERRCODE = '23514';
            END IF;
            IF (NEW.id, NEW.tenant_id, NEW.site_id, NEW.coverage_start, NEW.coverage_end,
                NEW.content_digest, NEW.base_digest, NEW.row_count, NEW.error_count, NEW.created_by,
                NEW.created_at)
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.site_id, OLD.coverage_start, OLD.coverage_end,
                OLD.content_digest, OLD.base_digest, OLD.row_count, OLD.error_count, OLD.created_by,
                OLD.created_at)
               OR NEW.status = 'anteprima' THEN
                RAISE EXCEPTION 'shift_import_batch: si puo solo confermare o superare un''anteprima'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.status = 'confermato' AND NEW.error_count > 0 THEN
                RAISE EXCEPTION 'shift_import_batch: un lotto con errori non si conferma'
                    USING ERRCODE = '23514';
            END IF;
            NEW.confirmed_at := CASE WHEN NEW.status = 'confermato' THEN now() END;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER shift_import_batch_invarianti BEFORE INSERT OR UPDATE ON shift_import_batch "
        "FOR EACH ROW EXECUTE FUNCTION shift_import_batch_invarianti()"
    )
    op.execute(
        "CREATE TRIGGER shift_import_batch_no_delete BEFORE DELETE ON shift_import_batch "
        "FOR EACH ROW EXECUTE FUNCTION shift_sola_lettura()"
    )
    op.execute(
        "CREATE TRIGGER shift_import_batch_no_truncate BEFORE TRUNCATE ON shift_import_batch "
        "FOR EACH STATEMENT EXECUTE FUNCTION shift_sola_lettura()"
    )

    op.execute(
        f"""
        CREATE TABLE shift_import_row (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            batch_id uuid NOT NULL,
            row_no integer NOT NULL CHECK (row_no >= 1),
            operator_id uuid,
            service_date date,
            kind text CHECK (kind IN ('lavoro', 'pausa')),
            start_local text CHECK (start_local ~ '{ORA}'),
            end_local text CHECK (end_local ~ '{ORA}'),
            error_codes text[] NOT NULL DEFAULT '{{}}' CHECK (cardinality(error_codes) <= 16),
            CONSTRAINT shift_import_row_pkey PRIMARY KEY (tenant_id, batch_id, row_no),
            CONSTRAINT shift_import_row_valida_completa CHECK (
                cardinality(error_codes) > 0 OR (
                    operator_id IS NOT NULL AND service_date IS NOT NULL AND kind IS NOT NULL
                    AND start_local IS NOT NULL AND end_local IS NOT NULL
                )
            ),
            CONSTRAINT shift_import_row_batch_fk FOREIGN KEY (tenant_id, batch_id)
                REFERENCES shift_import_batch (tenant_id, id),
            CONSTRAINT shift_import_row_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION shift_import_row_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_stato text; v_creato timestamptz;
        BEGIN
            IF TG_OP = 'UPDATE' THEN
                RAISE EXCEPTION 'shift_import_row: righe di anteprima di sola lettura'
                    USING ERRCODE = '55000';
            END IF;
            SELECT status, created_at INTO v_stato, v_creato FROM public.shift_import_batch
                WHERE tenant_id = (CASE WHEN TG_OP = 'INSERT' THEN NEW.tenant_id ELSE OLD.tenant_id END)
                  AND id = (CASE WHEN TG_OP = 'INSERT' THEN NEW.batch_id ELSE OLD.batch_id END);
            IF TG_OP = 'INSERT' THEN
                IF v_stato IS DISTINCT FROM 'anteprima' OR v_creato IS DISTINCT FROM now() THEN
                    RAISE EXCEPTION 'shift_import_row: le righe nascono con il loro lotto'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF v_stato = 'anteprima' THEN
                RAISE EXCEPTION 'shift_import_row: le righe di un''anteprima aperta non si cancellano'
                    USING ERRCODE = '23514';
            END IF;
            RETURN OLD;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER shift_import_row_invarianti BEFORE INSERT OR UPDATE OR DELETE ON shift_import_row "
        "FOR EACH ROW EXECUTE FUNCTION shift_import_row_invarianti()"
    )

    op.execute(
        "ALTER TABLE shift_revision ADD CONSTRAINT shift_revision_import_batch_fk "
        "FOREIGN KEY (tenant_id, import_batch_id) REFERENCES shift_import_batch (tenant_id, id)"
    )
    op.execute(
        "CREATE INDEX shift_revision_lotto_idx ON shift_revision (tenant_id, import_batch_id) "
        "WHERE import_batch_id IS NOT NULL"
    )
    op.execute(
        """
        CREATE FUNCTION shift_revision_import() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.source_kind = 'import' AND NOT EXISTS (
                SELECT 1 FROM public.shift_import_batch b
                WHERE b.tenant_id = NEW.tenant_id AND b.id = NEW.import_batch_id
                  AND b.site_id = NEW.site_id AND b.status = 'confermato' AND b.confirmed_at = now()
                  AND NEW.service_date BETWEEN b.coverage_start AND b.coverage_end
            ) THEN
                RAISE EXCEPTION 'shift_revision: una revisione da import nasce con la conferma del suo '
                    'lotto, nella stessa sede e nel suo periodo'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER shift_revision_import BEFORE INSERT ON shift_revision "
        "FOR EACH ROW EXECUTE FUNCTION shift_revision_import()"
    )

    for tabella in TABELLE:
        _rls(tabella)
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_runtime")
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_maintenance")
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_retention') THEN
                    REVOKE ALL ON {tabella} FROM hcm_retention;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_platform') THEN
                    REVOKE ALL ON {tabella} FROM hcm_platform;
                END IF;
            END
            $$
            """  # noqa: S608
        )
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({INSERT[tabella]}) ON {tabella} TO hcm_runtime")
    op.execute("GRANT UPDATE (status, confirmed_by, confirmed_at) ON shift_import_batch TO hcm_runtime")
    op.execute("GRANT DELETE ON shift_import_row TO hcm_runtime")


def downgrade() -> None:
    for tabella in TABELLE:
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    conteggi = " + ".join(f"(SELECT count(*) FROM public.{t})" for t in TABELLE)  # noqa: S608
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + {conteggi};
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0038 rifiutato: esistono % righe di importazioni dei turni; '
                    'sono dati dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute("DROP TRIGGER shift_revision_import ON shift_revision")
    op.execute("DROP FUNCTION shift_revision_import()")
    op.execute("DROP INDEX shift_revision_lotto_idx")
    op.execute("ALTER TABLE shift_revision DROP CONSTRAINT shift_revision_import_batch_fk")
    op.execute("DROP TABLE shift_import_row")
    op.execute("DROP TABLE shift_import_batch")
    op.execute("DROP FUNCTION shift_import_row_invarianti()")
    op.execute("DROP FUNCTION shift_import_batch_invarianti()")
