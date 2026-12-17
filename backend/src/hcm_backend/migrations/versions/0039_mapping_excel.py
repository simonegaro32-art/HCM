"""Formati Excel propri: mapping versionati dell'azienda (W-CFG-008; REQ-CFG-008, CA-CFG-008-01, PER-055;
DEC-79).

HCM-08:133-136 (`T/shift-import-mappings`, `mapping_id/version` nel caricamento), HCM-07:127
(`shift_import_batch.mapping_id`), HCM-09 UI-CFG-05.

- `shift_import_mapping`: un formato dell'azienda (nome unico senza distinzione di maiuscole, attivo o no,
  versione corrente). Nessun DELETE: un formato non piu usato si disattiva.
- `shift_import_mapping_version`: ogni versione della definizione (righe o calendario), di SOLA LETTURA: un
  lotto importato con un formato ricorda quale versione ha usato (FK composta), anche dopo una modifica.
  Le versioni si aggiungono solo in sequenza (1, 2, 3...), un formato nasce con la sua versione 1 nella stessa
  transazione (controllo differito al commit) e la versione corrente cresce solo di 1 e deve esistere.
  `revision` conta ogni modifica del formato (nome, attivo o versione), la imposta solo il trigger ed e
  l'ETag delle modifiche (If-Match), cosi una rinomina concorrente non si perde.
- `shift_import_batch`: `mapping_id` e `mapping_version` (entrambi o nessuno: modello standard).
- `shift_import_row`: `sheet_row` e `sheet_col` (posizione nel foglio, per i messaggi): nel formato a
  calendario una riga del foglio da piu segmenti, quindi `row_no` resta un progressivo.

Tabelle tenant-scoped come 0038 (RLS ENABLE + FORCE, una policy USING e WITH CHECK, FK composte).
Privilegi minimi: `hcm_runtime` SELECT e INSERT a colonne; UPDATE solo di `name, active, current_version`
del formato (`revision` e `updated_at` li scrive il trigger); nessun DELETE.

Rollback fail closed: rifiuta se esiste un formato (azienda per azienda); con le tabelle vuote toglie colonne,
trigger e tabelle.

Revision ID: 0039
Revises: 0038
"""

from __future__ import annotations

from alembic import op

revision = "0039"
down_revision = "0038"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLE = ("shift_import_mapping", "shift_import_mapping_version")
INSERT = {
    "shift_import_mapping": "tenant_id, name, created_by",
    "shift_import_mapping_version": "tenant_id, mapping_id, version, layout, definition, created_by",
}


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
        CREATE TABLE shift_import_mapping (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            name text NOT NULL CHECK (char_length(btrim(name)) BETWEEN 1 AND 80),
            active boolean NOT NULL DEFAULT true,
            current_version integer NOT NULL DEFAULT 1 CHECK (current_version >= 1),
            revision integer NOT NULL DEFAULT 1 CHECK (revision >= 1),
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT shift_import_mapping_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT shift_import_mapping_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX shift_import_mapping_nome_key ON shift_import_mapping (tenant_id, lower(name))"
    )
    op.execute(
        """
        CREATE TABLE shift_import_mapping_version (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            mapping_id uuid NOT NULL,
            version integer NOT NULL CHECK (version >= 1),
            layout text NOT NULL CHECK (layout IN ('righe', 'calendario')),
            definition jsonb NOT NULL CHECK (
                jsonb_typeof(definition) = 'object' AND octet_length(definition::text) <= 8192
                AND definition ->> 'layout' = layout
            ),
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT shift_import_mapping_version_pkey PRIMARY KEY (tenant_id, mapping_id, version),
            CONSTRAINT shift_import_mapping_version_mapping_fk FOREIGN KEY (tenant_id, mapping_id)
                REFERENCES shift_import_mapping (tenant_id, id),
            CONSTRAINT shift_import_mapping_version_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE TRIGGER shift_import_mapping_version_no_change BEFORE UPDATE OR DELETE "
        "ON shift_import_mapping_version FOR EACH ROW EXECUTE FUNCTION shift_sola_lettura()"
    )
    op.execute(
        "CREATE TRIGGER shift_import_mapping_version_no_truncate BEFORE TRUNCATE "
        "ON shift_import_mapping_version FOR EACH STATEMENT EXECUTE FUNCTION shift_sola_lettura()"
    )
    op.execute(
        """
        CREATE FUNCTION shift_import_mapping_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.current_version <> 1 OR NEW.revision <> 1 THEN
                    RAISE EXCEPTION 'shift_import_mapping: un formato nasce alla versione 1'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.id, NEW.tenant_id, NEW.created_by, NEW.created_at)
               IS DISTINCT FROM (OLD.id, OLD.tenant_id, OLD.created_by, OLD.created_at)
               OR NEW.current_version NOT IN (OLD.current_version, OLD.current_version + 1) THEN
                RAISE EXCEPTION 'shift_import_mapping: identita immutabile, versione che cresce di 1'
                    USING ERRCODE = '23514';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM public.shift_import_mapping_version v
                WHERE v.tenant_id = NEW.tenant_id AND v.mapping_id = NEW.id
                  AND v.version = NEW.current_version
            ) THEN
                RAISE EXCEPTION 'shift_import_mapping: la versione corrente deve esistere'
                    USING ERRCODE = '23514';
            END IF;
            NEW.revision := OLD.revision + 1;
            NEW.updated_at := now();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER shift_import_mapping_invarianti BEFORE INSERT OR UPDATE ON shift_import_mapping "
        "FOR EACH ROW EXECUTE FUNCTION shift_import_mapping_invarianti()"
    )
    # Al commit ogni formato nuovo ha la sua versione 1 (la JOIN dell'elenco non perde formati).
    op.execute(
        """
        CREATE FUNCTION shift_import_mapping_con_versione() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NOT EXISTS (
                SELECT 1 FROM public.shift_import_mapping_version v
                WHERE v.tenant_id = NEW.tenant_id AND v.mapping_id = NEW.id AND v.version = 1
            ) THEN
                RAISE EXCEPTION 'shift_import_mapping: un formato nasce con la sua versione 1'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER shift_import_mapping_con_versione AFTER INSERT ON shift_import_mapping "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION shift_import_mapping_con_versione()"
    )
    # Versioni in sequenza: blocca il formato e accetta solo la successiva all'ultima esistente.
    op.execute(
        """
        CREATE FUNCTION shift_import_mapping_version_sequenza() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ultima integer;
        BEGIN
            PERFORM 1 FROM public.shift_import_mapping m
            WHERE m.tenant_id = NEW.tenant_id AND m.id = NEW.mapping_id FOR UPDATE;
            SELECT coalesce(max(v.version), 0) INTO v_ultima FROM public.shift_import_mapping_version v
            WHERE v.tenant_id = NEW.tenant_id AND v.mapping_id = NEW.mapping_id;
            IF NEW.version <> v_ultima + 1 THEN
                RAISE EXCEPTION 'shift_import_mapping_version: le versioni crescono di 1'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER shift_import_mapping_version_sequenza BEFORE INSERT ON shift_import_mapping_version "
        "FOR EACH ROW EXECUTE FUNCTION shift_import_mapping_version_sequenza()"
    )
    op.execute(
        "CREATE TRIGGER shift_import_mapping_no_delete BEFORE DELETE ON shift_import_mapping "
        "FOR EACH ROW EXECUTE FUNCTION shift_sola_lettura()"
    )
    op.execute(
        "CREATE TRIGGER shift_import_mapping_no_truncate BEFORE TRUNCATE ON shift_import_mapping "
        "FOR EACH STATEMENT EXECUTE FUNCTION shift_sola_lettura()"
    )

    op.execute(
        "ALTER TABLE shift_import_batch ADD COLUMN mapping_id uuid, ADD COLUMN mapping_version integer"
    )
    op.execute(
        "ALTER TABLE shift_import_batch ADD CONSTRAINT shift_import_batch_mapping_coerente "
        "CHECK ((mapping_id IS NULL) = (mapping_version IS NULL))"
    )
    op.execute(
        "ALTER TABLE shift_import_batch ADD CONSTRAINT shift_import_batch_mapping_fk "
        "FOREIGN KEY (tenant_id, mapping_id, mapping_version) "
        "REFERENCES shift_import_mapping_version (tenant_id, mapping_id, version)"
    )
    op.execute(
        "ALTER TABLE shift_import_row ADD COLUMN sheet_row integer CHECK (sheet_row >= 1), "
        "ADD COLUMN sheet_col text CHECK (sheet_col ~ '^[A-Z]{1,3}$')"
    )
    # Trigger separato da quello di 0038: il formato di un lotto non cambia mai.
    op.execute(
        """
        CREATE OR REPLACE FUNCTION shift_import_batch_mapping_immutabile() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF (NEW.mapping_id, NEW.mapping_version)
               IS DISTINCT FROM (OLD.mapping_id, OLD.mapping_version) THEN
                RAISE EXCEPTION 'shift_import_batch: il formato del lotto non cambia'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER shift_import_batch_mapping_immutabile BEFORE UPDATE ON shift_import_batch "
        "FOR EACH ROW EXECUTE FUNCTION shift_import_batch_mapping_immutabile()"
    )
    op.execute("GRANT INSERT (mapping_id, mapping_version) ON shift_import_batch TO hcm_runtime")
    op.execute("GRANT INSERT (sheet_row, sheet_col) ON shift_import_row TO hcm_runtime")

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
    op.execute("GRANT UPDATE (name, active, current_version) ON shift_import_mapping TO hcm_runtime")


def downgrade() -> None:
    for tabella in TABELLE:
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.shift_import_mapping)
                    + (SELECT count(*) FROM public.shift_import_row WHERE sheet_col IS NOT NULL);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0039 rifiutato: esistono % formati Excel o righe a calendario; '
                    'sono dati dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP TRIGGER shift_import_batch_mapping_immutabile ON shift_import_batch")
    op.execute("DROP FUNCTION shift_import_batch_mapping_immutabile()")
    op.execute("ALTER TABLE shift_import_row DROP COLUMN sheet_col, DROP COLUMN sheet_row")
    op.execute(
        "ALTER TABLE shift_import_batch DROP CONSTRAINT shift_import_batch_mapping_fk, "
        "DROP CONSTRAINT shift_import_batch_mapping_coerente, DROP COLUMN mapping_version, "
        "DROP COLUMN mapping_id"
    )
    op.execute("DROP TABLE shift_import_mapping_version")
    op.execute("DROP TABLE shift_import_mapping")
    op.execute("DROP FUNCTION shift_import_mapping_invarianti()")
    op.execute("DROP FUNCTION shift_import_mapping_con_versione()")
    op.execute("DROP FUNCTION shift_import_mapping_version_sequenza()")
