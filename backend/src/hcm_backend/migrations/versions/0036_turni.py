"""Turni versionati: revisioni e segmenti di lavoro e pausa (W-STA-005; REQ-STA-005, CA-STA-005-01,
BR-RES-002).

HCM-07 DAT-010 (`shift_revision`, `shift_segment`), DAT-004 (intervalli `[inizio, fine)` in `timestamptz`),
DAT-003 (FK composte), DAT-019 (RLS fail closed); HCM-08 r.122 (`S/shifts`).

Tutte le tabelle sono tenant-scoped: RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id`
(come 0028-0035) e FK composte `(tenant_id, x)`: nessun legame fra aziende, nemmeno con il contesto giusto.

- `shift_revision`: il turno di UN operatore in UN giorno di servizio (data locale della sede) e in UNA sede
  (lo «scope effettivo»: un operatore trasferito a meta giornata ha un turno per sede). Ogni modifica crea una
  NUOVA revisione (`revision_no` + 1, `supersedes_id` = la precedente) e chiude la precedente
  (`superseded_at`): al piu UNA revisione corrente (`superseded_at IS NULL`) per operatore, giorno e sede
  (indice unico parziale). `source_kind` = `manuale` in W-STA-005; `import` e `import_batch_id` arrivano con
  W-STA-003 (la FK verso il lotto si aggiunge con la sua migrazione). Una revisione SENZA segmenti e un giorno
  esplicitamente senza turno. Nessun DELETE: lo storico resta (nessuna cancellazione di una revisione usata da
  un impegno, HCM-07:131). Invarianti per trigger: all'INSERT la riga nasce corrente e, se sostituisce una
  revisione, la precedente e dello stesso operatore, giorno e sede, ha numero `revision_no - 1` ed e stata
  chiusa NELLA STESSA transazione; l'unico UPDATE ammesso imposta `superseded_at` (una volta sola, lo fissa il
  database con `now()`), e un trigger di vincolo DIFFERITO rifiuta al commit una chiusura senza revisione
  successiva (un giorno non resta mai senza revisione corrente dopo averne avuta una). `activated_at` di
  DAT-010 coincide con `created_at` per le revisioni manuali; per l'import confermato (W-STA-003) si
  rivaluta.
- `shift_segment`: segmenti `lavoro` o `pausa` di una revisione, NORMALIZZATI (le pause sono gia tolte dal
  lavoro dall'applicazione) e NON SOVRAPPOSTI nella stessa revisione (EXCLUDE). Si inseriscono SOLO nella
  transazione che ha creato la revisione (stesso `now()`) e mai su una revisione superata; poi sono di sola
  lettura (UPDATE, DELETE e TRUNCATE rifiutati, 55000).

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT a colonne su entrambe; UPDATE SOLO su
`superseded_at` di `shift_revision`; nessun DELETE. Nessun privilegio a manutenzione,
conservazione, piattaforma.

Rollback (fail closed, come 0021 e 0027-0035): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche
una sola riga, azienda per azienda. Con le tabelle vuote toglie trigger, funzioni e tabelle.

Revision ID: 0036
Revises: 0035
"""

from __future__ import annotations

from alembic import op

revision = "0036"
down_revision = "0035"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLE = ("shift_revision", "shift_segment")
INSERT = {
    "shift_revision": (
        "tenant_id, site_id, operator_id, service_date, revision_no, source_kind, import_batch_id, "
        "supersedes_id, created_by"
    ),
    "shift_segment": "tenant_id, shift_revision_id, period, kind",
}
PERIODO_VALIDO = (
    "NOT isempty(period) AND NOT lower_inf(period) AND NOT upper_inf(period) AND lower_inc(period) "
    "AND NOT upper_inc(period)"
)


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
        CREATE TABLE shift_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            service_date date NOT NULL,
            revision_no integer NOT NULL CHECK (revision_no >= 1),
            source_kind text NOT NULL CHECK (source_kind IN ('manuale', 'import')),
            import_batch_id uuid,
            supersedes_id uuid,
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT now(),
            superseded_at timestamptz,
            CONSTRAINT shift_revision_origine_coerente CHECK (
                (source_kind = 'import') = (import_batch_id IS NOT NULL)
            ),
            CONSTRAINT shift_revision_catena_coerente CHECK ((revision_no = 1) = (supersedes_id IS NULL)),
            CONSTRAINT shift_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT shift_revision_numero_key
                UNIQUE (tenant_id, operator_id, service_date, site_id, revision_no),
            CONSTRAINT shift_revision_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT shift_revision_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT shift_revision_supersedes_fk FOREIGN KEY (tenant_id, supersedes_id)
                REFERENCES shift_revision (tenant_id, id),
            CONSTRAINT shift_revision_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX shift_revision_corrente_key ON shift_revision "
        "(tenant_id, operator_id, service_date, site_id) WHERE superseded_at IS NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX shift_revision_supersedes_key ON shift_revision (tenant_id, supersedes_id)"
    )
    op.execute(
        "CREATE INDEX shift_revision_sede_giorno_idx ON shift_revision (tenant_id, site_id, service_date) "
        "WHERE superseded_at IS NULL"
    )
    op.execute(
        """
        CREATE FUNCTION shift_revision_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.superseded_at IS NOT NULL THEN
                    RAISE EXCEPTION 'shift_revision: una nuova revisione nasce corrente'
                        USING ERRCODE = '23514';
                END IF;
                IF NEW.supersedes_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM public.shift_revision p
                    WHERE p.tenant_id = NEW.tenant_id AND p.id = NEW.supersedes_id
                      AND p.operator_id = NEW.operator_id AND p.service_date = NEW.service_date
                      AND p.site_id = NEW.site_id AND p.revision_no = NEW.revision_no - 1
                      AND p.superseded_at = now()
                ) THEN
                    RAISE EXCEPTION 'shift_revision: la revisione sostituita deve essere la precedente dello '
                        'stesso operatore, giorno e sede, chiusa nella stessa transazione'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.superseded_at IS NOT NULL THEN
                RAISE EXCEPTION 'shift_revision: revisione gia superata, di sola lettura'
                    USING ERRCODE = '23514';
            END IF;
            IF (NEW.id, NEW.tenant_id, NEW.site_id, NEW.operator_id, NEW.service_date, NEW.revision_no,
                NEW.source_kind, NEW.import_batch_id, NEW.supersedes_id, NEW.created_by, NEW.created_at)
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.site_id, OLD.operator_id, OLD.service_date, OLD.revision_no,
                OLD.source_kind, OLD.import_batch_id, OLD.supersedes_id, OLD.created_by, OLD.created_at)
               OR NEW.superseded_at IS NULL THEN
                RAISE EXCEPTION 'shift_revision: si puo solo chiudere la revisione corrente'
                    USING ERRCODE = '23514';
            END IF;
            NEW.superseded_at := now();  -- l'istante lo fissa il database, non il chiamante
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER shift_revision_invarianti BEFORE INSERT OR UPDATE ON shift_revision "
        "FOR EACH ROW EXECUTE FUNCTION shift_revision_invarianti()"
    )
    op.execute(
        """
        CREATE FUNCTION shift_revision_successore() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.superseded_at IS NOT NULL AND NOT EXISTS (
                SELECT 1 FROM public.shift_revision s
                WHERE s.tenant_id = NEW.tenant_id AND s.supersedes_id = NEW.id
            ) THEN
                RAISE EXCEPTION 'shift_revision: una revisione si chiude solo con la revisione che la '
                    'sostituisce'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER shift_revision_successore AFTER UPDATE ON shift_revision "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION shift_revision_successore()"
    )
    op.execute(
        """
        CREATE FUNCTION shift_sola_lettura() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION '%: nessuna modifica o cancellazione (%)', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER shift_revision_no_delete BEFORE DELETE ON shift_revision "
        "FOR EACH ROW EXECUTE FUNCTION shift_sola_lettura()"
    )
    op.execute(
        "CREATE TRIGGER shift_revision_no_truncate BEFORE TRUNCATE ON shift_revision "
        "FOR EACH STATEMENT EXECUTE FUNCTION shift_sola_lettura()"
    )

    op.execute(
        f"""
        CREATE TABLE shift_segment (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            shift_revision_id uuid NOT NULL,
            period tstzrange NOT NULL,
            kind text NOT NULL CHECK (kind IN ('lavoro', 'pausa')),
            CONSTRAINT shift_segment_periodo CHECK ({PERIODO_VALIDO}),
            CONSTRAINT shift_segment_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT shift_segment_revision_fk FOREIGN KEY (tenant_id, shift_revision_id)
                REFERENCES shift_revision (tenant_id, id),
            CONSTRAINT shift_segment_non_sovrapposti EXCLUDE USING gist (
                tenant_id WITH =, shift_revision_id WITH =, period WITH &&
            )
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION shift_segment_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_creata timestamptz; v_superata timestamptz;
        BEGIN
            SELECT created_at, superseded_at INTO v_creata, v_superata FROM public.shift_revision
                WHERE tenant_id = NEW.tenant_id AND id = NEW.shift_revision_id;
            -- La FK garantisce l'esistenza; qui: solo nella transazione che ha creato la revisione (stesso
            -- now()) e mai su una revisione superata.
            IF v_superata IS NOT NULL OR v_creata IS DISTINCT FROM now() THEN
                RAISE EXCEPTION 'shift_segment: i segmenti nascono con la loro revisione, poi sono di '
                    'sola lettura'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER shift_segment_invarianti BEFORE INSERT ON shift_segment "
        "FOR EACH ROW EXECUTE FUNCTION shift_segment_invarianti()"
    )
    op.execute(
        "CREATE TRIGGER shift_segment_no_change BEFORE UPDATE OR DELETE ON shift_segment "
        "FOR EACH ROW EXECUTE FUNCTION shift_sola_lettura()"
    )
    op.execute(
        "CREATE TRIGGER shift_segment_no_truncate BEFORE TRUNCATE ON shift_segment "
        "FOR EACH STATEMENT EXECUTE FUNCTION shift_sola_lettura()"
    )
    op.execute("CREATE INDEX shift_segment_revisione_idx ON shift_segment (tenant_id, shift_revision_id)")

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
    op.execute("GRANT UPDATE (superseded_at) ON shift_revision TO hcm_runtime")


def downgrade() -> None:
    # Fail closed: i turni sono dati dell'azienda e storico. Con FORCE RLS anche il proprietario vede solo
    # l'azienda del contesto: si esamina ogni azienda (come 0021 e 0027-0035).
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
                RAISE EXCEPTION 'downgrade 0036 rifiutato: esistono % righe di turni; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    for tabella in ("shift_segment", "shift_revision"):
        op.execute(f"DROP TABLE {tabella}")
    op.execute("DROP FUNCTION shift_segment_invarianti()")
    op.execute("DROP FUNCTION shift_sola_lettura()")
    op.execute("DROP FUNCTION shift_revision_successore()")
    op.execute("DROP FUNCTION shift_revision_invarianti()")
