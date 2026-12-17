"""Sforamenti reali dei turni (W-STA-006; REQ-STA-006, CA-STA-006-01, BR-RES-004, BR-URG-004; DEC-81).

HCM-07 DAT-010 (`operator_operational_event`: «fine anticipata, imprevisto, ecc.; nessun dato clinico;
idempotenza evento»; «registrare assenze, fine anticipata e sforamenti come fatti o anomalie»), DAT-003 (FK
composte), DAT-019 (RLS fail closed).

- `operator_operational_event`: registro di SOLA AGGIUNTA dei fatti reali di un operatore (UPDATE, DELETE e
  TRUNCATE rifiutati per chiunque, SQLSTATE 55000): il tempo effettivo non si altera mai (CA-STA-006-01). In
  W-STA-006 l'unico tipo e `sforamento`, registrato dall'hub (`source = 'hub'`, D15/DEC-81: l'Amministrativo
  in M05, l'Operatore dall'app in M08 con un nuovo valore di `source`). `occurred_at` e l'istante REALE in
  cui il lavoro e finito; `reported_at` lo fissa il trigger (`clock_timestamp()`): lo sforamento non puo
  essere nel futuro (tolleranza 5 minuti per lo scarto degli orologi) ne piu vecchio di 72 ore (registrazione
  tardiva, non riscrittura del passato; valore provvisorio). Motivo SOLO da elenco chiuso provvisorio
  (`structured_reason`), nessuna nota libera: nessun dato clinico possibile.
- Il conflitto si fotografa alla registrazione e non cambia piu, anche se un import successivo cambia il
  turno: `shift_revision_id` (il turno in vigore), `planned_end` (fine prevista del segmento di lavoro
  superato), `overrun_minutes` (> 0) e `conflict` = `oltre_turno`; senza turno del giorno nella sede
  `conflict` = `nessun_turno` e niente fine prevista ne minuti. Un CHECK tiene coerenti le colonne; il
  trigger verifica che la revisione citata sia dello stesso operatore, giorno di servizio e sede, che per
  `oltre_turno` la fine prevista sia la fine di un suo segmento di lavoro e i minuti valgano
  ceil(occurred_at - planned_end), e che `nessun_turno` non citi un turno con segmenti di lavoro.
- Nessuna rettifica in M05: un errore di registrazione resta (sola aggiunta, BR-RES-004). Una rettifica per
  AGGIUNTA (nuovo tipo che rimanda all'originale) e residuo di M08 con l'app (DEC-81).
- Idempotenza (HCM-07): `client_event_id` unico per azienda: lo stesso invio ripetuto non crea un secondo
  fatto.

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT a colonne; nessun UPDATE o DELETE.
Nessun privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed, come 0034): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche un solo
evento (azienda per azienda). Con la tabella vuota la toglie.

Revision ID: 0040
Revises: 0039
"""

from __future__ import annotations

from alembic import op

revision = "0040"
down_revision = "0039"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLA = "operator_operational_event"
INSERT = (
    "tenant_id, site_id, operator_id, type, service_date, occurred_at, source, recorded_by, "
    "structured_reason, client_event_id, shift_revision_id, planned_end, overrun_minutes, conflict"
)
MOTIVI = "'prestazione_prolungata', 'traffico', 'imprevisto', 'altro'"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE {TABELLA} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            type text NOT NULL CHECK (type IN ('sforamento')),
            service_date date NOT NULL,
            occurred_at timestamptz NOT NULL,
            reported_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            source text NOT NULL CHECK (source IN ('hub')),
            recorded_by uuid NOT NULL,
            structured_reason text NOT NULL CHECK (structured_reason IN ({MOTIVI})),
            client_event_id uuid NOT NULL,
            shift_revision_id uuid,
            planned_end timestamptz,
            overrun_minutes integer CHECK (overrun_minutes > 0),
            conflict text NOT NULL CHECK (conflict IN ('oltre_turno', 'nessun_turno')),
            CONSTRAINT {TABELLA}_istanti CHECK (
                occurred_at <= reported_at + interval '5 minutes'
                AND occurred_at >= reported_at - interval '72 hours'
            ),
            CONSTRAINT {TABELLA}_conflitto_coerente CHECK (
                (conflict = 'oltre_turno' AND shift_revision_id IS NOT NULL AND planned_end IS NOT NULL
                 AND overrun_minutes IS NOT NULL AND occurred_at > planned_end)
                OR (conflict = 'nessun_turno' AND planned_end IS NULL AND overrun_minutes IS NULL)
            ),
            CONSTRAINT {TABELLA}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {TABELLA}_client_event_key UNIQUE (tenant_id, client_event_id),
            CONSTRAINT {TABELLA}_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT {TABELLA}_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT {TABELLA}_recorded_by_fk FOREIGN KEY (tenant_id, recorded_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT {TABELLA}_shift_fk FOREIGN KEY (tenant_id, shift_revision_id)
                REFERENCES shift_revision (tenant_id, id)
        )
        """
    )
    op.execute(f"CREATE INDEX {TABELLA}_operatore_idx ON {TABELLA} (tenant_id, operator_id, occurred_at)")
    op.execute(
        f"""
        CREATE FUNCTION {TABELLA}_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                NEW.reported_at := clock_timestamp();  -- l'istante di registrazione lo fissa il database
                IF NEW.shift_revision_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM public.shift_revision r
                    WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.shift_revision_id
                      AND r.operator_id = NEW.operator_id AND r.site_id = NEW.site_id
                      AND r.service_date = NEW.service_date
                ) THEN
                    RAISE EXCEPTION '{TABELLA}: il turno citato deve essere dello stesso operatore, giorno '
                        'e sede' USING ERRCODE = '23514';
                END IF;
                IF NEW.conflict = 'oltre_turno' AND (NOT EXISTS (
                    SELECT 1 FROM public.shift_segment g
                    WHERE g.tenant_id = NEW.tenant_id AND g.shift_revision_id = NEW.shift_revision_id
                      AND g.kind = 'lavoro' AND upper(g.period) = NEW.planned_end
                ) OR NEW.overrun_minutes IS DISTINCT FROM
                    ceil(extract(epoch FROM NEW.occurred_at - NEW.planned_end) / 60)::integer) THEN
                    RAISE EXCEPTION '{TABELLA}: fine prevista e minuti da un segmento di lavoro '
                        'del turno citato' USING ERRCODE = '23514';
                END IF;
                IF NEW.conflict = 'nessun_turno' AND NEW.shift_revision_id IS NOT NULL AND EXISTS (
                    SELECT 1 FROM public.shift_segment g
                    WHERE g.tenant_id = NEW.tenant_id AND g.shift_revision_id = NEW.shift_revision_id
                      AND g.kind = 'lavoro'
                ) THEN
                    RAISE EXCEPTION '{TABELLA}: nessun_turno con un turno che ha segmenti di lavoro'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            RAISE EXCEPTION '%: sola aggiunta, nessuna modifica o cancellazione (%)', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """  # noqa: S608
    )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_invarianti BEFORE INSERT OR UPDATE OR DELETE ON {TABELLA} "
        f"FOR EACH ROW EXECUTE FUNCTION {TABELLA}_invarianti()"
    )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_no_truncate BEFORE TRUNCATE ON {TABELLA} "
        f"FOR EACH STATEMENT EXECUTE FUNCTION {TABELLA}_invarianti()"
    )
    op.execute(f"ALTER TABLE {TABELLA} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABELLA} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {TABELLA}_tenant ON {TABELLA} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute(f"REVOKE ALL ON {TABELLA} FROM hcm_runtime")
    op.execute(f"REVOKE ALL ON {TABELLA} FROM hcm_maintenance")
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_retention') THEN
                REVOKE ALL ON {TABELLA} FROM hcm_retention;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_platform') THEN
                REVOKE ALL ON {TABELLA} FROM hcm_platform;
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute(f"GRANT SELECT ON {TABELLA} TO hcm_runtime")
    op.execute(f"GRANT INSERT ({INSERT}) ON {TABELLA} TO hcm_runtime")


def downgrade() -> None:
    # Fail closed: gli sforamenti sono fatti reali dell'azienda.
    op.execute(f"LOCK TABLE public.{TABELLA} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{TABELLA});
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0040 rifiutato: esistono % sforamenti registrati; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute(f"DROP TABLE {TABELLA}")
    op.execute(f"DROP FUNCTION {TABELLA}_invarianti()")
