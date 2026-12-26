"""Esecuzione delle visite registrata dall'app (W-OPS-005, W-OPS-006; HCM-07 `visit_execution`, `visit_execution_event`; HCM-08
API-013; HCM-09 FLOW-08/09; DEC-145, DEC-146; DoR M08 §4).

- `visit_execution_event` (T,S, sola aggiunta): arrivo, inizio, fine, interruzione, non eseguita, con chi li ha registrati e la
  revisione della visita usata. `client_event_id` unico nell'azienda: l'invio ripetuto non crea un secondo fatto.
- `visit_execution` (T,S): lo stato di adesso. La scrive SOLO il trigger dell'evento: il runtime la legge e basta. Una riga
  attiva per visita; le rettifiche (ondata 4) aggiungeranno revisioni. Un orario mancante resta vuoto, non si ricava.
- Ordine ammesso: arrivo, inizio, fine o interruzione; «non eseguita» solo prima dell'inizio. Lo garantisce il database, con la
  visita bloccata: due telefoni insieme non registrano due volte la stessa azione.
- Una visita con l'esecuzione cominciata o chiusa non cambia piu accordo o conferma. Il giro si puo ancora riscrivere intorno a
  lei (un'urgenza dopo, una collega malata: DEC-130, DEC-137), ma lei resta con le stesse persone, lo stesso mezzo e lo stesso
  orario: lo controlla un trigger a fine transazione, quando assegnazioni e fermate nuove ci sono.

La nota e testo libero: sta solo qui, mai in storico, audit, outbox o log.

Privilegi: `hcm_runtime` SELECT e INSERT a colonne sugli eventi, solo SELECT sullo stato. Nessuno a manutenzione, conservazione,
piattaforma.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esiste un evento.

Revision ID: 0059
Revises: 0058
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0059"
down_revision = "0058"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# Copie congelate degli elenchi di `esecuzione.py`
EVENTI = ("arrivo", "inizio", "fine", "interruzione", "non_eseguita")
STATI = ("arrivata", "in_corso", "completata", "interrotta", "non_eseguita")
MOTIVI_NON_ESEGUITA = (
    "paziente_assente", "contatto_non_riuscito", "paziente_rifiuta", "accesso_impossibile", "attrezzatura_mancante", "altro",
)  # fmt: skip
MOTIVI_INTERROTTA = ("paziente", "attrezzatura", "operatore", "ambiente", "altro")
NOTA_MASSIMA = 300
NUOVE = ("visit_execution_event", "visit_execution")


def _in(codici: tuple[str, ...]) -> str:
    return ", ".join(f"'{c}'" for c in codici)


MOTIVO_COERENTE = f"""CASE {{colonna}}
    WHEN 'non_eseguita' THEN reason_code IS NOT NULL AND reason_code IN ({_in(MOTIVI_NON_ESEGUITA)})
    WHEN '{{interrotta}}' THEN reason_code IS NOT NULL AND reason_code IN ({_in(MOTIVI_INTERROTTA)})
        AND (reason_code <> 'altro' OR note IS NOT NULL)
    ELSE reason_code IS NULL AND note IS NULL END"""
NOTA = f"(note IS NULL OR (note = btrim(note) AND char_length(note) BETWEEN 1 AND {NOTA_MASSIMA}))"


def _tabelle() -> None:
    op.execute(
        f"""
        CREATE TABLE visit_execution_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            visit_schedule_revision_id uuid NOT NULL,
            actor_account_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            event_type text NOT NULL CHECK (event_type IN ({_in(EVENTI)})),
            occurred_at timestamptz NOT NULL,
            received_at timestamptz NOT NULL,
            client_event_id uuid NOT NULL,
            reason_code text,
            note text,
            source text NOT NULL DEFAULT 'app' CHECK (source = 'app'),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_execution_event_istanti CHECK (occurred_at <= received_at),
            CONSTRAINT visit_execution_event_motivo CHECK ({MOTIVO_COERENTE.format(colonna="event_type", interrotta="interruzione")}),
            CONSTRAINT visit_execution_event_nota CHECK {NOTA},
            CONSTRAINT visit_execution_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_execution_event_client_event_key UNIQUE (tenant_id, client_event_id),
            CONSTRAINT visit_execution_event_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id)
                REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT visit_execution_event_revision_fk FOREIGN KEY (tenant_id, visit_id, visit_schedule_revision_id)
                REFERENCES visit_schedule_revision (tenant_id, visit_id, id),
            CONSTRAINT visit_execution_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id) REFERENCES account (tenant_id, id),
            CONSTRAINT visit_execution_event_operator_fk FOREIGN KEY (tenant_id, operator_id) REFERENCES operator (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX visit_execution_event_visita_idx ON visit_execution_event (tenant_id, visit_id, occurred_at)"
    )
    op.execute(
        f"""
        CREATE TABLE visit_execution (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            execution_revision integer NOT NULL DEFAULT 1 CHECK (execution_revision >= 1),
            active boolean NOT NULL DEFAULT true,
            state text NOT NULL CHECK (state IN ({_in(STATI)})),
            arrived_at timestamptz,
            started_at timestamptz,
            ended_at timestamptz,
            closed_at timestamptz,
            reason_code text,
            note text,
            last_event_id uuid NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_execution_ordine CHECK (arrived_at <= started_at AND started_at <= ended_at AND arrived_at <= closed_at),
            CONSTRAINT visit_execution_forma CHECK (CASE state
                WHEN 'arrivata' THEN arrived_at IS NOT NULL AND num_nonnulls(started_at, ended_at, closed_at) = 0
                WHEN 'in_corso' THEN num_nonnulls(arrived_at, started_at) = 2 AND num_nonnulls(ended_at, closed_at) = 0
                WHEN 'non_eseguita' THEN closed_at IS NOT NULL AND num_nonnulls(started_at, ended_at) = 0
                ELSE num_nonnulls(arrived_at, started_at, ended_at, closed_at) = 4 END),
            CONSTRAINT visit_execution_motivo CHECK ({MOTIVO_COERENTE.format(colonna="state", interrotta="interrotta")}),
            CONSTRAINT visit_execution_nota CHECK {NOTA},
            CONSTRAINT visit_execution_revisione_key UNIQUE (tenant_id, visit_id, execution_revision),
            CONSTRAINT visit_execution_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id) REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT visit_execution_event_fk FOREIGN KEY (tenant_id, last_event_id) REFERENCES visit_execution_event (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX visit_execution_attiva_key ON visit_execution (tenant_id, visit_id) WHERE active"
    )


# SECURITY DEFINER: il runtime non ha INSERT ne UPDATE su `visit_execution`. Il contesto dell'azienda resta quello del
# chiamante (RLS FORCE vale anche per il proprietario).
APPLICA = """
CREATE FUNCTION visit_execution_event_applica() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_prima public.visit_execution%ROWTYPE; v_stato text; v_vita text; v_rev uuid; v_partenza timestamptz;
BEGIN
    SELECT v.lifecycle_state, v.current_schedule_revision_id INTO v_vita, v_rev FROM public.visit v
    WHERE v.tenant_id = NEW.tenant_id AND v.site_id = NEW.site_id AND v.id = NEW.visit_id FOR NO KEY UPDATE;
    IF v_vita IS DISTINCT FROM 'confermata' OR v_rev IS DISTINCT FROM NEW.visit_schedule_revision_id THEN
        RAISE EXCEPTION 'visit_execution_event: serve la revisione corrente di una visita confermata' USING ERRCODE = '23514';
    END IF;
    SELECT b.planned_departure INTO v_partenza FROM public.visit_role_assignment a
    JOIN public.route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id
    JOIN public.account c ON c.tenant_id = a.tenant_id AND c.operator_id = a.operator_id AND c.id = NEW.actor_account_id
    WHERE a.tenant_id = NEW.tenant_id AND a.visit_schedule_revision_id = v_rev AND a.operator_id = NEW.operator_id;
    IF v_partenza IS NULL THEN
        RAISE EXCEPTION 'visit_execution_event: registra solo un operatore assegnato alla visita, con il suo account' USING ERRCODE = '23514';
    END IF;
    IF NEW.occurred_at < v_partenza THEN
        RAISE EXCEPTION 'visit_execution_event: il giro non e ancora partito' USING ERRCODE = '23514';
    END IF;
    SELECT x.* INTO v_prima FROM public.visit_execution x
    WHERE x.tenant_id = NEW.tenant_id AND x.visit_id = NEW.visit_id AND x.active;
    v_stato := CASE
        WHEN NEW.event_type = 'arrivo' AND v_prima.state IS NULL THEN 'arrivata'
        WHEN NEW.event_type = 'inizio' AND v_prima.state = 'arrivata' THEN 'in_corso'
        WHEN NEW.event_type = 'fine' AND v_prima.state = 'in_corso' THEN 'completata'
        WHEN NEW.event_type = 'interruzione' AND v_prima.state = 'in_corso' THEN 'interrotta'
        WHEN NEW.event_type = 'non_eseguita' AND (v_prima.state IS NULL OR v_prima.state = 'arrivata') THEN 'non_eseguita'
    END;
    IF v_stato IS NULL THEN
        RAISE EXCEPTION 'visit_execution_event: azione non ammessa nello stato attuale' USING ERRCODE = '23514';
    END IF;
    IF NEW.occurred_at < GREATEST(v_prima.arrived_at, v_prima.started_at) THEN
        RAISE EXCEPTION 'visit_execution_event: istante precedente all''azione di prima' USING ERRCODE = '23514';
    END IF;
    IF v_prima.id IS NULL THEN
        INSERT INTO public.visit_execution (tenant_id, site_id, visit_id, state, arrived_at, closed_at, reason_code, note, last_event_id)
        VALUES (NEW.tenant_id, NEW.site_id, NEW.visit_id, v_stato, CASE WHEN v_stato = 'arrivata' THEN NEW.occurred_at END,
            CASE WHEN v_stato = 'non_eseguita' THEN NEW.occurred_at END, NEW.reason_code, NEW.note, NEW.id);
    ELSE
        UPDATE public.visit_execution x SET state = v_stato,
            started_at = CASE WHEN v_stato = 'in_corso' THEN NEW.occurred_at ELSE x.started_at END,
            ended_at = CASE WHEN v_stato IN ('completata', 'interrotta') THEN NEW.occurred_at END,
            closed_at = CASE WHEN v_stato <> 'in_corso' THEN NEW.occurred_at END,
            reason_code = NEW.reason_code, note = NEW.note, last_event_id = NEW.id, updated_at = clock_timestamp()
        WHERE x.tenant_id = v_prima.tenant_id AND x.id = v_prima.id;
    END IF;
    RETURN NULL;
END
$$
"""
PROTEGGI_VISITA = """
CREATE FUNCTION visit_con_esecuzione_ferma() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF (NEW.current_agreement_id, NEW.lifecycle_state) IS DISTINCT FROM (OLD.current_agreement_id, OLD.lifecycle_state)
       AND EXISTS (SELECT 1 FROM public.visit_execution x WHERE x.tenant_id = OLD.tenant_id AND x.visit_id = OLD.id) THEN
        RAISE EXCEPTION 'visit: l''esecuzione e gia cominciata, accordo e conferma non cambiano' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""
# Persone per posto, mezzo e orario di una revisione della visita: devono restare uguali
PIANO = """
        SELECT a.occurrence_role_slot_id, a.operator_id, b.vehicle_id, f.planned_start
        FROM public.visit_role_assignment a
        JOIN public.route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id
        LEFT JOIN public.route_stop f ON f.tenant_id = a.tenant_id AND f.route_block_id = a.route_block_id
            AND f.visit_schedule_revision_id = a.visit_schedule_revision_id
        WHERE a.tenant_id = OLD.tenant_id AND a.visit_schedule_revision_id = {rev}"""
PROTEGGI_PIANO = f"""
CREATE FUNCTION visit_con_esecuzione_stesso_piano() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF EXISTS (SELECT 1 FROM public.visit_execution x WHERE x.tenant_id = OLD.tenant_id AND x.visit_id = OLD.id)
       AND (EXISTS ({PIANO.format(rev="OLD.current_schedule_revision_id")} EXCEPT {PIANO.format(rev="NEW.current_schedule_revision_id")})
         OR EXISTS ({PIANO.format(rev="NEW.current_schedule_revision_id")} EXCEPT {PIANO.format(rev="OLD.current_schedule_revision_id")})) THEN
        RAISE EXCEPTION 'visit: l''esecuzione e gia cominciata, persone, mezzo e orario non cambiano' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END
$$
"""


def upgrade() -> None:
    _tabelle()
    op.execute(APPLICA)
    op.execute("REVOKE ALL ON FUNCTION visit_execution_event_applica() FROM PUBLIC")
    op.execute(
        "CREATE TRIGGER visit_execution_event_applica AFTER INSERT ON visit_execution_event "
        "FOR EACH ROW EXECUTE FUNCTION visit_execution_event_applica()"
    )
    op.execute(PROTEGGI_VISITA)
    op.execute(
        "CREATE TRIGGER visit_con_esecuzione_ferma BEFORE UPDATE ON visit "
        "FOR EACH ROW EXECUTE FUNCTION visit_con_esecuzione_ferma()"
    )
    op.execute(PROTEGGI_PIANO)
    op.execute(
        "CREATE CONSTRAINT TRIGGER visit_con_esecuzione_stesso_piano AFTER UPDATE ON visit DEFERRABLE INITIALLY DEFERRED "
        "FOR EACH ROW WHEN (OLD.current_schedule_revision_id IS DISTINCT FROM NEW.current_schedule_revision_id) "
        "EXECUTE FUNCTION visit_con_esecuzione_stesso_piano()"
    )
    op.execute(
        "CREATE TRIGGER visit_execution_event_no_change BEFORE UPDATE OR DELETE ON visit_execution_event "
        "FOR EACH ROW EXECUTE FUNCTION pianificazione_sola_aggiunta()"
    )
    op.execute(
        "CREATE TRIGGER visit_execution_no_delete BEFORE DELETE ON visit_execution "
        "FOR EACH ROW EXECUTE FUNCTION pianificazione_senza_cancellazione()"
    )
    for tabella in NUOVE:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION pianificazione_senza_cancellazione()"
        )
        op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {tabella}_tenant ON {tabella} USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
        )
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_runtime, hcm_maintenance")
        op.execute(
            f"""
            DO $$
            DECLARE v_ruolo text;
            BEGIN
                FOREACH v_ruolo IN ARRAY ARRAY['hcm_retention', 'hcm_platform'] LOOP
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_ruolo) THEN
                        EXECUTE format('REVOKE ALL ON {tabella} FROM %I', v_ruolo);
                    END IF;
                END LOOP;
            END
            $$
            """
        )
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
    op.execute(
        "GRANT INSERT (id, tenant_id, site_id, visit_id, visit_schedule_revision_id, actor_account_id, operator_id, event_type, "
        "occurred_at, received_at, client_event_id, reason_code, note) ON visit_execution_event TO hcm_runtime"
    )


def downgrade() -> None:
    for tabella in NUOVE:
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.visit_execution_event);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0059 rifiutato: esistono % eventi di esecuzione delle visite; sono dati dell''azienda e non '
                    'si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP TRIGGER visit_con_esecuzione_stesso_piano ON visit")
    op.execute("DROP FUNCTION visit_con_esecuzione_stesso_piano()")
    op.execute("DROP TRIGGER visit_con_esecuzione_ferma ON visit")
    op.execute("DROP FUNCTION visit_con_esecuzione_ferma()")
    op.execute("DROP TABLE visit_execution")
    op.execute("DROP TABLE visit_execution_event")
    op.execute("DROP FUNCTION visit_execution_event_applica()")
