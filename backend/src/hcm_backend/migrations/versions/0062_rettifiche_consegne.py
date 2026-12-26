"""Rettifica, riapertura e passaggio ad altri (W-HUB-021, W-HUB-022, W-SCH-003, W-OPS-008, W-COM-001/002; HCM-07
`visit_execution_correction`, `visit_reopen_event`, `assignment_handover`; CON-02; DEC-157…160; DoR M08 §7).

- `visit_execution_correction` e `visit_reopen_event` (T,S, sola aggiunta): chi, quando, perche. Il trigger chiude la revisione attiva
  di `visit_execution` e ne crea una nuova: gli eventi e la revisione di prima restano com'erano. `observed_revision`: la revisione
  che l'ufficio aveva davanti. La nota e testo libero: sta solo qui, mai in storico, audit, outbox o log.
- `visit_execution.reopened_at`: da quando la visita e di nuovo in corso; una fine registrata prima non la richiude.
- `assignment_handover` (T,S): un operatore che aveva ricevuto una visita non l'ha piu. `blocking`: il suo telefono poteva ancora
  lavorare senza rete col giro di prima; finche non si sa che e stato avvisato nessuno comincia quella visita, e lo garantisce il
  trigger degli eventi. `state`: `aperto`; `consegnato` (il telefono ha confermato; se bloccava, entro 5 minuti: era in rete);
  `comunicato` (l'ufficio dichiara di averlo avvisato; `verified_feasible`: allora si poteva fare); `superato` (la visita e tornata a lui).
- `visit_known_content`: che cosa il server ha mandato al telefono e che cosa il telefono ha confermato di avere salvato.

Privilegi: `hcm_runtime` SELECT, INSERT e UPDATE a colonne. Nessuno a manutenzione, conservazione, piattaforma.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono rettifiche, riaperture, passaggi o registrazioni
fermate da un passaggio. Le sole conferme di consegna si perdono: il telefono le rimanda.

Revision ID: 0062
Revises: 0061
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0062"
down_revision = "0061"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# Copie congelate degli elenchi di `rettifiche.py`, `passaggi.py` e `sincronizzazione.py`
MOTIVI_RETTIFICA = ("orario_sbagliato", "registrata_tardi", "segnalata_da_operatore", "altro")
MOTIVI_RIAPERTURA = ("chiusa_per_errore", "visita_non_finita", "altro")
CANALI = ("telefono", "di_persona", "altro")
CODICI_0060 = (
    "visita_cambiata", "azione_non_ammessa", "giro_non_partito", "registrazione_scaduta", "altra_visita_aperta", "non_assegnata",
    "ora_non_valida", "titolo_non_valido", "telefono_revocato",
)  # fmt: skip
CODICE_NUOVO = "assegnazione_non_eseguibile"
NOTA_MASSIMA = 300
IN_RETE = "interval '5 minutes'"
DI_RITARDO = "ARRAY['orario_mancato', 'rischio_turno']"  # copia congelata di `passaggi.DI_RITARDO`
SOLA_AGGIUNTA = ("visit_execution_correction", "visit_reopen_event")
NUOVE = (*SOLA_AGGIUNTA, "assignment_handover")


def _in(codici: tuple[str, ...]) -> str:
    return ", ".join(f"'{c}'" for c in codici)


def _motivo(tabella: str, motivi: tuple[str, ...]) -> str:
    return (
        f"CONSTRAINT {tabella}_motivo CHECK (reason_code IN ({_in(motivi)}) AND (reason_code <> 'altro' OR note IS NOT NULL)), "
        f"CONSTRAINT {tabella}_nota CHECK (note IS NULL OR (note = btrim(note) AND char_length(note) BETWEEN 1 AND {NOTA_MASSIMA})), "
        f"CONSTRAINT {tabella}_tenant_id_id_key UNIQUE (tenant_id, id), "
        f"CONSTRAINT {tabella}_revisione_key UNIQUE (tenant_id, visit_id, observed_revision), "
        f"CONSTRAINT {tabella}_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id) REFERENCES visit (tenant_id, site_id, id), "
        f"CONSTRAINT {tabella}_execution_fk FOREIGN KEY (tenant_id, visit_id, observed_revision) "
        "REFERENCES visit_execution (tenant_id, visit_id, execution_revision), "
        f"CONSTRAINT {tabella}_actor_fk FOREIGN KEY (tenant_id, actor_account_id) REFERENCES account (tenant_id, id)"
    )


def _tabelle() -> None:
    op.execute(
        "ALTER TABLE visit_execution ADD COLUMN reopened_at timestamptz, ADD COLUMN corrected boolean NOT NULL DEFAULT false"
    )
    op.execute(
        f"""
        CREATE TABLE visit_execution_correction (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            observed_revision integer NOT NULL,
            arrived_at timestamptz NOT NULL,
            started_at timestamptz NOT NULL,
            ended_at timestamptz NOT NULL,
            reason_code text NOT NULL,
            note text,
            actor_account_id uuid NOT NULL,
            corrected_at timestamptz NOT NULL,
            CONSTRAINT visit_execution_correction_ordine
                CHECK (arrived_at <= started_at AND started_at <= ended_at AND ended_at <= corrected_at),
            {_motivo("visit_execution_correction", MOTIVI_RETTIFICA)}
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE visit_reopen_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            observed_revision integer NOT NULL,
            invalidated_end_event_id uuid NOT NULL,
            reason_code text NOT NULL,
            note text,
            actor_account_id uuid NOT NULL,
            reopened_at timestamptz NOT NULL,
            CONSTRAINT visit_reopen_event_fine_fk FOREIGN KEY (tenant_id, invalidated_end_event_id)
                REFERENCES visit_execution_event (tenant_id, id),
            {_motivo("visit_reopen_event", MOTIVI_RIAPERTURA)}
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE assignment_handover (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            affected_operator_id uuid NOT NULL,
            cause text NOT NULL CHECK (cause IN ('riassegnata', 'annullata')),
            old_visit_revision_id uuid NOT NULL,
            new_visit_revision_id uuid,
            blocking boolean NOT NULL,
            blocking_since timestamptz,
            state text NOT NULL DEFAULT 'aperto' CHECK (state IN ('aperto', 'consegnato', 'comunicato', 'superato')),
            created_at timestamptz NOT NULL,
            sent_at timestamptz,
            informed_at timestamptz,
            channel text CHECK (channel IN ({_in(CANALI)})),
            verified_at timestamptz,
            verified_by uuid,
            verified_feasible boolean,
            CONSTRAINT assignment_handover_causa CHECK ((new_visit_revision_id IS NOT NULL) = (cause = 'riassegnata')
                AND (NOT blocking OR cause = 'riassegnata')
                AND blocking = (blocking_since IS NOT NULL) AND (blocking_since IS NULL OR blocking_since >= created_at)),
            CONSTRAINT assignment_handover_verifica CHECK (num_nonnulls(channel, verified_at, verified_by, verified_feasible)
                = CASE state WHEN 'comunicato' THEN 4 WHEN 'superato' THEN CASE WHEN verified_at IS NULL THEN 0 ELSE 4 END ELSE 0 END),
            CONSTRAINT assignment_handover_consegna CHECK (state <> 'consegnato' OR (informed_at IS NOT NULL
                AND (NOT blocking OR informed_at <= blocking_since + {IN_RETE}))),
            CONSTRAINT assignment_handover_istanti CHECK (informed_at IS NULL OR (sent_at IS NOT NULL AND sent_at <= informed_at)),
            CONSTRAINT assignment_handover_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT assignment_handover_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id) REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT assignment_handover_operator_fk FOREIGN KEY (tenant_id, affected_operator_id) REFERENCES operator (tenant_id, id),
            CONSTRAINT assignment_handover_prima_fk FOREIGN KEY (tenant_id, visit_id, old_visit_revision_id)
                REFERENCES visit_schedule_revision (tenant_id, visit_id, id),
            CONSTRAINT assignment_handover_dopo_fk FOREIGN KEY (tenant_id, visit_id, new_visit_revision_id)
                REFERENCES visit_schedule_revision (tenant_id, visit_id, id),
            CONSTRAINT assignment_handover_verificatore_fk FOREIGN KEY (tenant_id, verified_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX assignment_handover_aperto_key ON assignment_handover (tenant_id, visit_id, affected_operator_id) "
        "WHERE state = 'aperto'"
    )
    op.execute("CREATE INDEX assignment_handover_visita_idx ON assignment_handover (tenant_id, visit_id)")
    op.execute(
        "CREATE INDEX visit_known_content_operatore_idx ON visit_known_content (tenant_id, operator_id)"
    )
    op.execute(
        "ALTER TABLE visit_known_content ADD COLUMN sent_hash text, ADD COLUMN sent_at timestamptz, "
        "ADD COLUMN received_hash text, ADD COLUMN received_at timestamptz, "
        "ADD CONSTRAINT visit_known_content_mandata CHECK ((sent_hash IS NULL) = (sent_at IS NULL) AND (received_hash IS NULL) = (received_at IS NULL) "
        "AND (received_hash IS NULL OR sent_hash IS NOT NULL))"
    )


# SECURITY DEFINER: il runtime non scrive `visit_execution`. La revisione di prima si chiude, non si riscrive.
NUOVA_REVISIONE = """
CREATE FUNCTION visit_execution_nuova_revisione() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_prima public.visit_execution%ROWTYPE; v_vita text;
BEGIN
    SELECT v.lifecycle_state INTO v_vita FROM public.visit v
    WHERE v.tenant_id = NEW.tenant_id AND v.site_id = NEW.site_id AND v.id = NEW.visit_id FOR NO KEY UPDATE;
    SELECT x.* INTO v_prima FROM public.visit_execution x
    WHERE x.tenant_id = NEW.tenant_id AND x.visit_id = NEW.visit_id AND x.active;
    IF v_vita IS DISTINCT FROM 'confermata' OR v_prima.state IS DISTINCT FROM 'completata'
       OR v_prima.execution_revision IS DISTINCT FROM NEW.observed_revision THEN
        RAISE EXCEPTION '%: serve la revisione corrente di una visita completata', TG_TABLE_NAME USING ERRCODE = '23514';
    END IF;
    IF TG_TABLE_NAME = 'visit_execution_correction' THEN
        IF (NEW.arrived_at, NEW.started_at, NEW.ended_at) IS NOT DISTINCT FROM (v_prima.arrived_at, v_prima.started_at, v_prima.ended_at) THEN
            RAISE EXCEPTION 'visit_execution_correction: gli orari sono gli stessi' USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.invalidated_end_event_id <> v_prima.last_event_id OR NEW.reopened_at < v_prima.ended_at THEN
        RAISE EXCEPTION 'visit_reopen_event: si riapre dalla fine registrata, dopo che e avvenuta' USING ERRCODE = '23514';
    END IF;
    UPDATE public.visit_execution x SET active = false WHERE x.tenant_id = v_prima.tenant_id AND x.id = v_prima.id;
    IF TG_TABLE_NAME = 'visit_execution_correction' THEN
        INSERT INTO public.visit_execution (tenant_id, site_id, visit_id, execution_revision, state, arrived_at, started_at, ended_at,
            closed_at, last_event_id, reopened_at, corrected)
        VALUES (NEW.tenant_id, NEW.site_id, NEW.visit_id, v_prima.execution_revision + 1, 'completata', NEW.arrived_at, NEW.started_at,
            NEW.ended_at, NEW.ended_at, v_prima.last_event_id, v_prima.reopened_at, true);
    ELSE
        INSERT INTO public.visit_execution (tenant_id, site_id, visit_id, execution_revision, state, arrived_at, started_at,
            last_event_id, reopened_at, corrected)
        VALUES (NEW.tenant_id, NEW.site_id, NEW.visit_id, v_prima.execution_revision + 1, 'in_corso', v_prima.arrived_at,
            v_prima.started_at, v_prima.last_event_id, NEW.reopened_at, v_prima.corrected);
    END IF;
    RETURN NULL;
END
$$
"""
# Alla verifica non era fattibile: quando lo torna, un problema nato dopo e come per ogni altra visita (DEC-159).
TORNA_FATTIBILE = f"""
CREATE FUNCTION assignment_handover_torna_fattibile() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.evaluation_state = 'fattibile' OR (NEW.evaluation_state = 'non_fattibile' AND NEW.reason_codes <@ {DI_RITARDO}) THEN
        UPDATE public.assignment_handover SET verified_feasible = true
        WHERE tenant_id = NEW.tenant_id AND visit_id = NEW.visit_id AND verified_feasible IS FALSE;
    END IF;
    RETURN NULL;
END
$$
"""
PASSAGGIO = """
CREATE FUNCTION assignment_handover_controllo() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_mobili text[] := ARRAY['state', 'sent_at', 'informed_at', 'channel', 'verified_at', 'verified_by', 'verified_feasible',
    'blocking', 'blocking_since'];
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.state <> 'aperto' OR num_nonnulls(NEW.sent_at, NEW.informed_at) > 0 THEN
            RAISE EXCEPTION 'assignment_handover: nasce aperto' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.state = 'superato' AND OLD.state <> 'superato' AND to_jsonb(NEW) - 'state' = to_jsonb(OLD) - 'state' THEN
        RETURN NEW;  -- la visita e tornata a lui
    END IF;
    IF OLD.verified_feasible IS FALSE AND NEW.verified_feasible
       AND to_jsonb(NEW) - 'verified_feasible' = to_jsonb(OLD) - 'verified_feasible' THEN
        RETURN NEW;  -- la visita e tornata fattibile
    END IF;
    IF OLD.state <> 'aperto' OR (OLD.blocking AND (NEW.blocking, NEW.blocking_since) IS DISTINCT FROM (OLD.blocking, OLD.blocking_since))
       OR (to_jsonb(NEW) - v_mobili) IS DISTINCT FROM (to_jsonb(OLD) - v_mobili) THEN
        RAISE EXCEPTION 'assignment_handover: si chiude una volta sola e il resto non cambia' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""
ORDINE = "GREATEST(v_prima.arrived_at, v_prima.started_at)"
ORDINE_NUOVO = "GREATEST(v_prima.arrived_at, v_prima.started_at, v_prima.reopened_at)"
STATO = "    v_stato := CASE\n"
# Copia di `passaggi.STATO_SQL`: chi l'aveva prima puo ancora seguirla
FERMA = f"""    IF v_prima.id IS NULL AND EXISTS (SELECT 1 FROM public.assignment_handover h WHERE h.tenant_id = NEW.tenant_id
            AND h.visit_id = NEW.visit_id AND h.cause = 'riassegnata' AND h.state <> 'superato' AND ((h.blocking AND h.state = 'aperto')
            OR EXISTS (SELECT 1 FROM public.sync_conflict k JOIN public.visit_role_assignment p ON p.tenant_id = k.tenant_id
                AND p.operator_id = k.operator_id AND p.visit_schedule_revision_id = h.old_visit_revision_id
                WHERE k.tenant_id = h.tenant_id AND k.visit_id = h.visit_id AND (k.state = 'aperto'
                OR (k.resolution = 'valida' AND k.event_type IN ('inizio', 'fine', 'interruzione'))))
            OR (h.verified_feasible IS FALSE AND EXISTS (
                SELECT 1 FROM public.visit_feasibility_current f WHERE f.tenant_id = h.tenant_id AND f.visit_id = h.visit_id
                AND f.evaluation_state = 'non_fattibile')))) THEN
        RAISE EXCEPTION 'visit_execution_event: chi aveva la visita prima non risulta ancora avvisato' USING ERRCODE = '23514';
    END IF;
{STATO}"""


def _sostituisci(funzione: str, da: str, a: str) -> None:
    da, a = (x.replace("'", "''") for x in (da, a))
    op.execute(
        f"""
        DO $$
        DECLARE v_def text; v_nuova text;
        BEGIN
            SELECT pg_get_functiondef('public.{funzione}()'::regprocedure) INTO v_def;
            v_nuova := replace(v_def, '{da}', '{a}');
            IF v_nuova = v_def THEN
                RAISE EXCEPTION 'migrazione 0062: testo atteso non trovato in {funzione}';
            END IF;
            EXECUTE v_nuova;
        END
        $$
        """
    )


def _codici(ammessi: tuple[str, ...]) -> None:
    op.execute("ALTER TABLE sync_conflict DROP CONSTRAINT sync_conflict_conflict_code_check")
    op.execute(
        f"ALTER TABLE sync_conflict ADD CONSTRAINT sync_conflict_conflict_code_check CHECK (conflict_code IN ({_in(ammessi)}))"
    )


def upgrade() -> None:
    _tabelle()
    op.execute(NUOVA_REVISIONE)
    op.execute("REVOKE ALL ON FUNCTION visit_execution_nuova_revisione() FROM PUBLIC")
    for tabella in SOLA_AGGIUNTA:
        op.execute(
            f"CREATE TRIGGER {tabella}_applica AFTER INSERT ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION visit_execution_nuova_revisione()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_change BEFORE UPDATE OR DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION pianificazione_sola_aggiunta()"
        )
    op.execute(PASSAGGIO)
    op.execute(
        "CREATE TRIGGER assignment_handover_controllo BEFORE INSERT OR UPDATE ON assignment_handover "
        "FOR EACH ROW EXECUTE FUNCTION assignment_handover_controllo()"
    )
    op.execute(TORNA_FATTIBILE)
    op.execute(
        "CREATE TRIGGER assignment_handover_torna_fattibile AFTER INSERT OR UPDATE ON visit_feasibility_current "
        "FOR EACH ROW EXECUTE FUNCTION assignment_handover_torna_fattibile()"
    )
    op.execute(
        "CREATE TRIGGER assignment_handover_no_delete BEFORE DELETE ON assignment_handover "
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
        "GRANT INSERT (tenant_id, site_id, visit_id, observed_revision, arrived_at, started_at, ended_at, reason_code, note, "
        "actor_account_id, corrected_at) ON visit_execution_correction TO hcm_runtime"
    )
    op.execute(
        "GRANT INSERT (tenant_id, site_id, visit_id, observed_revision, invalidated_end_event_id, reason_code, note, "
        "actor_account_id, reopened_at) ON visit_reopen_event TO hcm_runtime"
    )
    op.execute(
        "GRANT INSERT (tenant_id, site_id, visit_id, affected_operator_id, cause, old_visit_revision_id, new_visit_revision_id, "
        "blocking, blocking_since, created_at) ON assignment_handover TO hcm_runtime"
    )
    op.execute(
        "GRANT UPDATE (state, sent_at, informed_at, channel, verified_at, verified_by, verified_feasible, blocking, blocking_since) ON assignment_handover TO hcm_runtime"
    )
    op.execute(
        "GRANT UPDATE (sent_hash, sent_at, received_hash, received_at) ON visit_known_content TO hcm_runtime"
    )
    _codici((*CODICI_0060, CODICE_NUOVO))
    _sostituisci("visit_execution_event_applica", ORDINE, ORDINE_NUOVO)
    _sostituisci("visit_execution_event_applica", STATO, FERMA)


def downgrade() -> None:
    for tabella in (*NUOVE, "sync_conflict"):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.visit_execution_correction)
                    + (SELECT count(*) FROM public.visit_reopen_event)
                    + (SELECT count(*) FROM public.assignment_handover)
                    + (SELECT count(*) FROM public.sync_conflict WHERE conflict_code = '{CODICE_NUOVO}');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0062 rifiutato: esistono % rettifiche, riaperture o passaggi di visite; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    _sostituisci("visit_execution_event_applica", FERMA, STATO)
    _sostituisci("visit_execution_event_applica", ORDINE_NUOVO, ORDINE)
    _codici(CODICI_0060)
    op.execute(
        "ALTER TABLE visit_known_content DROP CONSTRAINT visit_known_content_mandata, DROP COLUMN received_at, DROP COLUMN received_hash, "
        "DROP COLUMN sent_at, DROP COLUMN sent_hash"
    )
    op.execute("DROP INDEX visit_known_content_operatore_idx")
    op.execute("DROP TRIGGER assignment_handover_torna_fattibile ON visit_feasibility_current")
    op.execute("DROP FUNCTION assignment_handover_torna_fattibile()")
    op.execute("DROP TABLE assignment_handover")
    op.execute("DROP FUNCTION assignment_handover_controllo()")
    op.execute("DROP TABLE visit_reopen_event")
    op.execute("DROP TABLE visit_execution_correction")
    op.execute("DROP FUNCTION visit_execution_nuova_revisione()")
    op.execute("ALTER TABLE visit_execution DROP COLUMN corrected, DROP COLUMN reopened_at")
