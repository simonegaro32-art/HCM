"""Centro avvisi, imprevisti e fine turno anticipata (W-LIF-006, W-HUB-004, W-HUB-017, W-APP-008, W-APP-007, W-STA-012; HCM-07
`notification`, `notification_recipient`, `operator_operational_event`; DEC-161…164; DoR M08 §8).

- `notification` (T,S): un avviso. `operator_id` NULL: per l'ufficio di quella sede; altrimenti per quell'operatore. Nasce e si chiude
  SOLO dai trigger sulle tabelle in cui il fatto e scritto, cosi nessun percorso dell'applicazione puo dimenticarlo. `dedup_key`:
  finche e aperto, lo stesso problema aggiorna lo stesso avviso (`occurrences`, `last_at`). Nessun nome, indirizzo o testo libero.
- Gli avvisi di un problema (conflitto, registrazione da controllare, passaggio, richiesta trasferita) si chiudono da soli quando il
  problema finisce, e solo allora. Le segnalazioni (visita non eseguita, imprevisto, fine turno) le chiude una persona dell'ufficio.
- `notification_recipient` (T): fin dove un account ha letto (`seen_through`). Letto non vuol dire risolto; una novita dopo la lettura
  torna da leggere.
- `operator_operational_event`: dall'app anche `imprevisto` e `fine_turno`, con nota facoltativa e visita. `received_at`: ora del server
  alla ricezione, perche il fatto puo essere arrivato dopo. Gli sforamenti restano come in 0040.
- `operator_unavailability`: motivo `fine_turno_anticipata`. Se era uno sbaglio si annulla anche dopo l'inizio, che per lei e sempre
  passato: altrimenti il giro in corso resterebbe non fattibile per i minuti gia trascorsi.

I trigger sono differiti: gli avvisi si scrivono alla fine della transazione, una sede alla volta (lock consultivo), quindi due
transazioni non si aspettano a vicenda e l'ultima che chiude vede tutte le altre.

Privilegi: `hcm_runtime` legge, segna letto e risolve; non crea avvisi. Nessuno a manutenzione, conservazione, piattaforma.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono segnalazioni dall'app o assenze da fine turno. Gli
avvisi si perdono: sono la copia di fatti che restano nelle loro tabelle.

Revision ID: 0063
Revises: 0062
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0063"
down_revision = "0062"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# Copie congelate degli elenchi di `notifiche.py`, `segnalazioni.py` e `assenze.py`
CATEGORIE = (
    "conflitto",
    "registrazione",
    "esecuzione",
    "segnalazione",
    "passaggio",
    "trasferimento",
    "visita",
    "istruzioni",
    "ritardo",
)
A_MANO = ("esecuzione", "segnalazione")
CODICI = (
    "conflitto_aperto", "registrazione_da_controllare", "visita_non_eseguita", "visita_interrotta", "imprevisto_segnalato",
    "turno_finito_prima", "passaggio_da_comunicare", "richiesta_trasferita", "visita_assegnata", "visita_tolta", "visita_annullata",
    "visita_spostata", "visita_modificata", "visita_riaperta", "istruzioni_cambiate", "ritardo_segnalato", "registrazione_accettata",
    "registrazione_non_accettata",
)  # fmt: skip
MOTIVI_SFORAMENTO = ("prestazione_prolungata", "traffico", "imprevisto", "altro")
MOTIVI_IMPREVISTO = ("traffico", "mezzo", "attrezzatura", "accesso", "sicurezza", "altro")
MOTIVI_FINE = ("motivo_personale", "mezzo", "altro")
MOTIVI_ASSENZA = ("assenza_programmata", "assenza_imprevista", "recupero_mezzo", "altro")
NOTA_MASSIMA = 300
NUOVE = ("notification", "notification_recipient")
EVENTO = "operator_operational_event"
COERENTE = (
    "((conflict = 'oltre_turno' AND shift_revision_id IS NOT NULL AND planned_end IS NOT NULL AND overrun_minutes IS NOT NULL "
    "AND occurred_at > planned_end) OR (conflict = 'nessun_turno' AND planned_end IS NULL AND overrun_minutes IS NULL))"
)
CAMPI_NUOVI = "note, related_visit_id, device_id, received_at"


def _in(codici: tuple[str, ...]) -> str:
    return ", ".join(f"'{c}'" for c in codici)


def _tabelle() -> None:
    op.execute(
        f"""
        CREATE TABLE notification (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            operator_id uuid,
            category text NOT NULL CHECK (category IN ({_in(CATEGORIE)})),
            code text NOT NULL CHECK (code IN ({_in(CODICI)})),
            severity text NOT NULL CHECK (severity IN ('urgente', 'importante', 'informativa')),
            dedup_key text NOT NULL CHECK (dedup_key ~ '^[A-Za-z0-9_:-]{{1,200}}$'),
            cause_code text,
            visit_id uuid,
            subject_operator_id uuid,
            subject_vehicle_id uuid,
            request_id uuid,
            event_id uuid,
            starts_at timestamptz,
            state text NOT NULL DEFAULT 'aperto' CHECK (state IN ('aperto', 'risolto')),
            occurrences integer NOT NULL DEFAULT 1 CHECK (occurrences >= 1),
            first_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            last_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            resolved_at timestamptz,
            resolved_by uuid,
            CONSTRAINT notification_chiusura CHECK ((state = 'risolto') = (resolved_at IS NOT NULL)
                AND (resolved_by IS NULL OR (state = 'risolto' AND category IN ({_in(A_MANO)})))),
            CONSTRAINT notification_causa CHECK ((category = 'conflitto') = (cause_code IS NOT NULL)),
            CONSTRAINT notification_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT notification_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT notification_operator_fk FOREIGN KEY (tenant_id, operator_id) REFERENCES operator (tenant_id, id),
            CONSTRAINT notification_subject_operator_fk FOREIGN KEY (tenant_id, subject_operator_id) REFERENCES operator (tenant_id, id),
            CONSTRAINT notification_vehicle_fk FOREIGN KEY (tenant_id, site_id, subject_vehicle_id) REFERENCES vehicle (tenant_id, site_id, id),
            CONSTRAINT notification_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id) REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT notification_request_fk FOREIGN KEY (tenant_id, request_id) REFERENCES service_request (tenant_id, id),
            CONSTRAINT notification_event_fk FOREIGN KEY (tenant_id, event_id) REFERENCES {EVENTO} (tenant_id, id),
            CONSTRAINT notification_resolved_by_fk FOREIGN KEY (tenant_id, resolved_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX notification_aperto_key ON notification (tenant_id, site_id, dedup_key) WHERE state = 'aperto'"
    )
    op.execute(
        "CREATE INDEX notification_ufficio_idx ON notification (tenant_id, site_id, state, last_at DESC) WHERE operator_id IS NULL"
    )
    op.execute(
        "CREATE INDEX notification_operatore_idx ON notification (tenant_id, operator_id, last_at DESC) WHERE operator_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX notification_visita_idx ON notification (tenant_id, visit_id) WHERE visit_id IS NOT NULL"
    )
    op.execute(
        """
        CREATE TABLE notification_recipient (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            notification_id uuid NOT NULL,
            account_id uuid NOT NULL,
            seen_through timestamptz NOT NULL,
            read_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (tenant_id, notification_id, account_id),
            CONSTRAINT notification_recipient_notification_fk FOREIGN KEY (tenant_id, notification_id)
                REFERENCES notification (tenant_id, id),
            CONSTRAINT notification_recipient_account_fk FOREIGN KEY (tenant_id, account_id) REFERENCES account (tenant_id, id)
        )
        """
    )


def _eventi() -> None:
    op.execute(
        f"""
        ALTER TABLE {EVENTO}
            ADD COLUMN note text,
            ADD COLUMN related_visit_id uuid,
            ADD COLUMN device_id uuid,
            ADD COLUMN received_at timestamptz,
            ALTER COLUMN conflict DROP NOT NULL,
            DROP CONSTRAINT {EVENTO}_type_check,
            DROP CONSTRAINT {EVENTO}_source_check,
            DROP CONSTRAINT {EVENTO}_structured_reason_check,
            DROP CONSTRAINT {EVENTO}_istanti,
            DROP CONSTRAINT {EVENTO}_conflitto_coerente,
            ADD CONSTRAINT {EVENTO}_conflitto_coerente CHECK (conflict IS NULL OR {COERENTE}),
            ADD CONSTRAINT {EVENTO}_type_check CHECK (type IN ('sforamento', 'imprevisto', 'fine_turno')),
            ADD CONSTRAINT {EVENTO}_source_check CHECK (source = CASE type WHEN 'sforamento' THEN 'hub' ELSE 'app' END),
            ADD CONSTRAINT {EVENTO}_structured_reason_check CHECK (CASE type
                WHEN 'sforamento' THEN structured_reason IN ({_in(MOTIVI_SFORAMENTO)})
                WHEN 'imprevisto' THEN structured_reason IN ({_in(MOTIVI_IMPREVISTO)})
                ELSE structured_reason IN ({_in(MOTIVI_FINE)}) END),
            ADD CONSTRAINT {EVENTO}_istanti CHECK (CASE WHEN type = 'sforamento'
                THEN received_at IS NULL AND occurred_at <= reported_at + interval '5 minutes' AND occurred_at >= reported_at - interval '72 hours'
                ELSE received_at IS NOT NULL AND occurred_at <= received_at END),
            ADD CONSTRAINT {EVENTO}_forma CHECK (CASE type
                WHEN 'sforamento' THEN conflict IS NOT NULL AND num_nonnulls(note, related_visit_id, device_id) = 0
                ELSE num_nonnulls(conflict, overrun_minutes) = 0 AND device_id IS NOT NULL
                     AND (type = 'fine_turno' OR (shift_revision_id IS NULL AND planned_end IS NULL))
                     AND (shift_revision_id IS NULL) = (planned_end IS NULL)
                     AND (type = 'imprevisto' OR related_visit_id IS NULL) END),
            ADD CONSTRAINT {EVENTO}_nota CHECK (note IS NULL OR (note = btrim(note) AND char_length(note) BETWEEN 1 AND {NOTA_MASSIMA})),
            ADD CONSTRAINT {EVENTO}_visit_fk FOREIGN KEY (tenant_id, site_id, related_visit_id) REFERENCES visit (tenant_id, site_id, id),
            ADD CONSTRAINT {EVENTO}_device_fk FOREIGN KEY (tenant_id, device_id) REFERENCES device (tenant_id, id)
        """
    )
    op.execute(f"GRANT INSERT ({CAMPI_NUOVI}) ON {EVENTO} TO hcm_runtime")


def _motivi_assenza(motivi: tuple[str, ...]) -> None:
    op.execute(
        "ALTER TABLE operator_unavailability DROP CONSTRAINT operator_unavailability_reason_code_check, "
        f"ADD CONSTRAINT operator_unavailability_reason_code_check CHECK (reason_code IN ({_in(motivi)}))"
    )


PRIMA_DELL_INIZIO = "OR now() >= lower(OLD.period) THEN"
O_FINE_TURNO = "OR (now() >= lower(OLD.period) AND OLD.reason_code <> 'fine_turno_anticipata') THEN"


def _annullabile(da: str, a: str) -> None:
    da, a = (x.replace("'", "''") for x in (da, a))
    op.execute(
        f"""
        DO $$
        DECLARE v_def text; v_nuova text;
        BEGIN
            SELECT pg_get_functiondef('public.operator_unavailability_invarianti()'::regprocedure) INTO v_def;
            v_nuova := replace(v_def, '{da}', '{a}');
            IF v_nuova = v_def THEN
                RAISE EXCEPTION 'migrazione 0063: testo atteso non trovato in operator_unavailability_invarianti';
            END IF;
            EXECUTE v_nuova;
        END
        $$
        """
    )


CONTROLLO = f"""
CREATE FUNCTION notification_controllo() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_padrone boolean := current_user::text = (SELECT pg_get_userbyid(c.relowner)::text FROM pg_class c WHERE c.oid = TG_RELID);
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.state <> 'aperto' THEN
            RAISE EXCEPTION 'notification: un avviso nasce aperto' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.state <> 'aperto' THEN
        RAISE EXCEPTION 'notification: un avviso risolto e immutabile' USING ERRCODE = '55000';
    END IF;
    IF NOT v_padrone THEN
        IF NEW.state <> 'risolto' OR NEW.resolved_by IS NULL OR OLD.operator_id IS NOT NULL OR OLD.category NOT IN ({_in(A_MANO)}) THEN
            RAISE EXCEPTION 'notification: l''avviso si chiude quando finisce il suo problema' USING ERRCODE = '23514';
        END IF;
        NEW.resolved_at := clock_timestamp();
    END IF;
    RETURN NEW;
END
$$
"""
LETTURA = """
CREATE FUNCTION notification_recipient_controllo() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND NEW.seen_through < OLD.seen_through THEN
        RAISE EXCEPTION 'notification_recipient: una lettura non torna indietro' USING ERRCODE = '23514';
    END IF;
    NEW.read_at := clock_timestamp();
    RETURN NEW;
END
$$
"""
# Una visita nuova o spostata che l'operatore non ha ancora letto resta tale se poi cambia solo altro (mezzo, squadra).
# Un lock solo per azienda: chi avvisa piu sedi non puo incrociarsi con un altro che le prende in ordine diverso.
# Il lock dura fino alla fine della transazione, che e gia alla fine: i trigger che la chiamano sono differiti.
APRI = """
CREATE FUNCTION notification_apri(p_tenant uuid, p_site uuid, p_operator uuid, p_category text, p_code text, p_severity text,
    p_key text, p_cause text, p_visit uuid, p_subject uuid, p_vehicle uuid, p_request uuid, p_event uuid, p_starts timestamptz)
RETURNS void LANGUAGE plpgsql SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(hashtextextended('avvisi:' || p_tenant, 0));
    INSERT INTO public.notification AS n (tenant_id, site_id, operator_id, category, code, severity, dedup_key, cause_code, visit_id,
        subject_operator_id, subject_vehicle_id, request_id, event_id, starts_at)
    VALUES (p_tenant, p_site, p_operator, p_category, p_code, p_severity, p_key, p_cause, p_visit, p_subject, p_vehicle, p_request,
        p_event, p_starts)
    ON CONFLICT (tenant_id, site_id, dedup_key) WHERE state = 'aperto' DO UPDATE SET
        code = CASE WHEN EXCLUDED.code = 'visita_modificata' AND n.code IN ('visita_spostata', 'visita_assegnata')
            AND NOT EXISTS (SELECT 1 FROM public.notification_recipient r WHERE r.tenant_id = n.tenant_id AND r.notification_id = n.id
                AND r.seen_through >= n.last_at) THEN n.code ELSE EXCLUDED.code END,
        severity = EXCLUDED.severity, starts_at = EXCLUDED.starts_at, visit_id = EXCLUDED.visit_id, request_id = EXCLUDED.request_id,
        event_id = EXCLUDED.event_id, subject_operator_id = EXCLUDED.subject_operator_id, occurrences = n.occurrences + 1, last_at = clock_timestamp();
END
$$
"""
CHIUDI = """
CREATE FUNCTION notification_chiudi(p_tenant uuid, p_site uuid, p_key text) RETURNS void LANGUAGE sql
SET search_path = pg_catalog, pg_temp AS $$
    UPDATE public.notification SET state = 'risolto', resolved_at = clock_timestamp()
    WHERE tenant_id = p_tenant AND site_id = p_site AND dedup_key = p_key AND state = 'aperto';
$$
"""
# Un avviso per causa e risorsa (mezzo o operatore); senza risorsa uno per visita; le scadenze di una sede stanno insieme.
CHIAVE_CONFLITTO = """
CREATE FUNCTION notification_chiave_conflitto(p_cause text, p_vehicle uuid, p_operator uuid, p_visit uuid) RETURNS text
LANGUAGE sql IMMUTABLE SET search_path = pg_catalog, pg_temp AS $$
    SELECT 'conflitto:' || p_cause || ':' || CASE WHEN p_vehicle IS NOT NULL THEN 'm:' || p_vehicle
        WHEN p_operator IS NOT NULL THEN 'p:' || p_operator WHEN p_visit IS NOT NULL THEN 'v:' || p_visit ELSE 'sede' END;
$$
"""


def _definer(nome: str, dichiarazioni: str, corpo: str) -> str:
    return f"""
CREATE FUNCTION {nome}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
{dichiarazioni}
BEGIN
{corpo}
    RETURN NULL;
END
$$
"""


# funzione, tabella, evento, corpo
FONTI: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "notification_da_conflitto", "operational_conflict", "INSERT OR UPDATE OF state, occurrences",
        "DECLARE v_chiave text := public.notification_chiave_conflitto(NEW.cause_code, NEW.vehicle_id, NEW.operator_id, NEW.visit_id);",
        """
    -- `occurrences` cresce solo se un evento nuovo causa lo stesso conflitto: l'avviso torna da leggere
    IF TG_OP = 'INSERT' OR NEW.occurrences > OLD.occurrences THEN
        IF EXISTS (SELECT 1 FROM public.operational_conflict c WHERE c.tenant_id = NEW.tenant_id AND c.id = NEW.id AND c.state = 'aperto') THEN
            PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NULL, 'conflitto', 'conflitto_aperto', 'importante', v_chiave,
                NEW.cause_code, CASE WHEN num_nonnulls(NEW.vehicle_id, NEW.operator_id) = 0 THEN NEW.visit_id END, NEW.operator_id,
                NEW.vehicle_id, NULL, NULL, NULL);
        END IF;
    ELSIF NEW.state <> 'aperto' AND OLD.state = 'aperto' THEN
        PERFORM pg_advisory_xact_lock(hashtextextended('avvisi:' || NEW.tenant_id, 0));
        IF NOT EXISTS (SELECT 1 FROM public.operational_conflict c WHERE c.tenant_id = NEW.tenant_id AND c.site_id = NEW.site_id
                AND c.state = 'aperto' AND c.cause_code = NEW.cause_code
                AND public.notification_chiave_conflitto(c.cause_code, c.vehicle_id, c.operator_id, c.visit_id) = v_chiave) THEN
            PERFORM public.notification_chiudi(NEW.tenant_id, NEW.site_id, v_chiave);
        END IF;
    END IF;""",
    ),
    (
        "notification_da_registrazione", "sync_conflict", "INSERT OR UPDATE OF state",
        "",
        """
    IF TG_OP = 'INSERT' THEN
        IF NEW.state = 'aperto' THEN
            PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NULL, 'registrazione', 'registrazione_da_controllare',
                'importante', 'registrazione:' || NEW.operator_id, NULL, NULL, NEW.operator_id, NULL, NULL, NULL, NULL);
        END IF;
    ELSIF NEW.state <> 'aperto' AND OLD.state = 'aperto' THEN
        PERFORM pg_advisory_xact_lock(hashtextextended('avvisi:' || NEW.tenant_id, 0));
        IF NOT EXISTS (SELECT 1 FROM public.sync_conflict c WHERE c.tenant_id = NEW.tenant_id AND c.site_id = NEW.site_id
                AND c.operator_id = NEW.operator_id AND c.state = 'aperto') THEN
            PERFORM public.notification_chiudi(NEW.tenant_id, NEW.site_id, 'registrazione:' || NEW.operator_id);
        END IF;
        PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NEW.operator_id, 'registrazione',
            CASE NEW.resolution WHEN 'valida' THEN 'registrazione_accettata' ELSE 'registrazione_non_accettata' END,
            CASE NEW.resolution WHEN 'valida' THEN 'informativa' ELSE 'importante' END,
            'o:' || NEW.operator_id || ':registrazione:' || NEW.id, NULL, NEW.visit_id, NULL, NULL, NULL, NULL, NULL);
    END IF;""",
    ),
    (
        "notification_da_esecuzione", "visit_execution_event", "INSERT",
        "",
        """
    IF NEW.event_type IN ('non_eseguita', 'interruzione') THEN
        PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NULL, 'esecuzione',
            CASE NEW.event_type WHEN 'interruzione' THEN 'visita_interrotta' ELSE 'visita_non_eseguita' END, 'urgente',
            'esecuzione:' || NEW.visit_id, NULL, NEW.visit_id, NEW.operator_id, NULL, NULL, NULL, NULL);
    END IF;""",
    ),
    (
        "notification_da_segnalazione", EVENTO, "INSERT",
        "",
        """
    IF NEW.type IN ('imprevisto', 'fine_turno') THEN
        PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NULL, 'segnalazione',
            CASE NEW.type WHEN 'imprevisto' THEN 'imprevisto_segnalato' ELSE 'turno_finito_prima' END, 'urgente',
            'segnalazione:' || NEW.id, NULL, NEW.related_visit_id, NEW.operator_id, NULL, NULL, NEW.id, NULL);
    END IF;""",
    ),
    (
        "notification_da_passaggio", "assignment_handover", "INSERT OR UPDATE OF state, blocking",
        "",
        """
    PERFORM pg_advisory_xact_lock(hashtextextended('avvisi:' || NEW.tenant_id, 0));
    IF NOT EXISTS (SELECT 1 FROM public.assignment_handover h WHERE h.tenant_id = NEW.tenant_id AND h.visit_id = NEW.visit_id
            AND h.affected_operator_id = NEW.affected_operator_id AND h.blocking AND h.state = 'aperto') THEN
        PERFORM public.notification_chiudi(NEW.tenant_id, NEW.site_id, 'passaggio:' || NEW.visit_id || ':' || NEW.affected_operator_id);
    ELSIF NEW.blocking AND NEW.state = 'aperto' AND (TG_OP = 'INSERT' OR NOT OLD.blocking) THEN
        PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NULL, 'passaggio', 'passaggio_da_comunicare', 'importante',
            'passaggio:' || NEW.visit_id || ':' || NEW.affected_operator_id, NULL, NEW.visit_id, NEW.affected_operator_id, NULL, NULL, NULL, NULL);
    END IF;""",
    ),
    (
        "notification_da_trasferimento", "request_transfer", "INSERT OR UPDATE OF state",
        "",
        """
    IF TG_OP = 'INSERT' AND NEW.state = 'in_attesa' THEN
        PERFORM public.notification_apri(NEW.tenant_id, NEW.to_site_id, NULL, 'trasferimento', 'richiesta_trasferita', 'importante',
            'trasferimento:' || NEW.request_id, NULL, NULL, NULL, NULL, NEW.request_id, NULL, NULL);
    ELSIF NEW.state <> 'in_attesa' THEN
        PERFORM public.notification_chiudi(NEW.tenant_id, NEW.to_site_id, 'trasferimento:' || NEW.request_id);
    END IF;""",
    ),
    # --- per l'operatore: chi e in squadra adesso, o c'era
    (
        "notification_da_istruzioni", "visit_note_revision", "INSERT",
        "DECLARE v_op uuid; v_inizio timestamptz;",
        """
    IF NEW.note_kind = 'istruzioni' THEN
        FOR v_op, v_inizio IN SELECT a.operator_id, g.agreed_start FROM public.visit v
                JOIN public.visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id
                JOIN public.visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id
                WHERE v.tenant_id = NEW.tenant_id AND v.id = NEW.visit_id AND v.lifecycle_state = 'confermata' ORDER BY a.operator_id LOOP
            PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, v_op, 'istruzioni', 'istruzioni_cambiate', 'importante',
                'o:' || v_op || ':istruzioni:' || NEW.visit_id, NULL, NEW.visit_id, NULL, NULL, NULL, NULL, v_inizio);
        END LOOP;
    END IF;""",
    ),
    (
        "notification_da_riapertura", "visit_reopen_event", "INSERT",
        "DECLARE v_op uuid;",
        """
    FOR v_op IN SELECT a.operator_id FROM public.visit v JOIN public.visit_role_assignment a ON a.tenant_id = v.tenant_id
            AND a.visit_schedule_revision_id = v.current_schedule_revision_id
            WHERE v.tenant_id = NEW.tenant_id AND v.id = NEW.visit_id ORDER BY a.operator_id LOOP
        PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, v_op, 'visita', 'visita_riaperta', 'urgente',
            'o:' || v_op || ':riapertura:' || NEW.visit_id, NULL, NEW.visit_id, NULL, NULL, NULL, NULL, NULL);
    END LOOP;""",
    ),
    (
        "notification_da_ritardo", "visit_delay_report", "INSERT",
        "DECLARE v_op uuid;",
        """
    FOR v_op IN SELECT a.operator_id FROM public.visit_role_assignment a WHERE a.tenant_id = NEW.tenant_id
            AND a.visit_schedule_revision_id = NEW.schedule_revision_id
            AND NOT EXISTS (SELECT 1 FROM public.account u WHERE u.tenant_id = NEW.tenant_id AND u.id = NEW.recorded_by
                AND u.operator_id = a.operator_id) ORDER BY a.operator_id LOOP
        PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, v_op, 'ritardo', 'ritardo_segnalato', 'urgente',
            'o:' || v_op || ':ritardo:' || NEW.visit_id, NULL, NEW.visit_id, NULL, NULL, NULL, NULL, NEW.expected_start);
    END LOOP;""",
    ),
    (
        "notification_da_visita", "visit", "INSERT OR UPDATE OF current_schedule_revision_id, lifecycle_state",
        """DECLARE v_prima uuid; v_dopo uuid; v_op uuid; v_c_era boolean; v_c_e boolean; v_inizio_prima timestamptz; v_inizio timestamptz;
    v_accordo_prima uuid; v_accordo uuid; v_mezzi_prima uuid[]; v_mezzi uuid[]; v_squadra_prima uuid[]; v_squadra uuid[]; v_codice text;""",
        """
    IF TG_OP = 'UPDATE' AND OLD.lifecycle_state = 'confermata' THEN
        v_prima := OLD.current_schedule_revision_id;
    END IF;
    IF NEW.lifecycle_state = 'confermata' THEN
        v_dopo := NEW.current_schedule_revision_id;
    END IF;
    IF v_prima IS NOT DISTINCT FROM v_dopo THEN
        RETURN NULL;
    END IF;
    SELECT g.id, g.agreed_start INTO v_accordo_prima, v_inizio_prima FROM public.visit_schedule_revision r
        JOIN public.visit_agreement_revision g ON g.tenant_id = r.tenant_id AND g.id = r.agreement_revision_id
        WHERE r.tenant_id = NEW.tenant_id AND r.id = v_prima;
    SELECT g.id, g.agreed_start INTO v_accordo, v_inizio FROM public.visit_schedule_revision r
        JOIN public.visit_agreement_revision g ON g.tenant_id = r.tenant_id AND g.id = r.agreement_revision_id
        WHERE r.tenant_id = NEW.tenant_id AND r.id = v_dopo;
    SELECT array_agg(a.operator_id ORDER BY a.operator_id), array_agg(DISTINCT b.vehicle_id ORDER BY b.vehicle_id)
        INTO v_squadra_prima, v_mezzi_prima FROM public.visit_role_assignment a
        JOIN public.route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id
        WHERE a.tenant_id = NEW.tenant_id AND a.visit_schedule_revision_id = v_prima;
    SELECT array_agg(a.operator_id ORDER BY a.operator_id), array_agg(DISTINCT b.vehicle_id ORDER BY b.vehicle_id)
        INTO v_squadra, v_mezzi FROM public.visit_role_assignment a
        JOIN public.route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id
        WHERE a.tenant_id = NEW.tenant_id AND a.visit_schedule_revision_id = v_dopo;
    FOR v_op IN SELECT DISTINCT u FROM unnest(COALESCE(v_squadra_prima, '{}') || COALESCE(v_squadra, '{}')) AS u ORDER BY u LOOP
        v_c_era := v_op = ANY (COALESCE(v_squadra_prima, '{}'));
        v_c_e := v_op = ANY (COALESCE(v_squadra, '{}'));
        v_codice := CASE
            WHEN NOT v_c_e THEN CASE WHEN v_dopo IS NULL THEN 'visita_annullata' ELSE 'visita_tolta' END
            WHEN NOT v_c_era THEN 'visita_assegnata'
            WHEN v_inizio IS DISTINCT FROM v_inizio_prima THEN 'visita_spostata'
            WHEN v_accordo IS DISTINCT FROM v_accordo_prima OR v_mezzi IS DISTINCT FROM v_mezzi_prima
                OR v_squadra IS DISTINCT FROM v_squadra_prima THEN 'visita_modificata' END;
        IF v_codice IS NOT NULL THEN  -- riscritto solo il giro intorno: niente da dire
            PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, v_op, 'visita', v_codice, 'importante',
                'o:' || v_op || ':visita:' || NEW.id, NULL, NEW.id, NULL, NULL, NULL, NULL,
                CASE WHEN v_c_e THEN v_inizio ELSE v_inizio_prima END);
        END IF;
    END LOOP;""",
    ),
)  # fmt: skip
INTERNE = (
    "notification_apri(uuid, uuid, uuid, text, text, text, text, text, uuid, uuid, uuid, uuid, uuid, timestamptz)",
    "notification_chiudi(uuid, uuid, text)",
)
CHIAVE = "notification_chiave_conflitto(text, uuid, uuid, uuid)"

# Cio che era gia aperto prima di questa versione entra nel centro avvisi una volta.
GIA_APERTI = """
DO $$
DECLARE v_t uuid;
BEGIN
    FOR v_t IN SELECT id FROM public.tenant LOOP
        PERFORM set_config('hcm.tenant_id', v_t::text, true);
        PERFORM public.notification_apri(c.tenant_id, c.site_id, NULL, 'conflitto', 'conflitto_aperto', 'importante',
            public.notification_chiave_conflitto(c.cause_code, c.vehicle_id, c.operator_id, c.visit_id), c.cause_code,
            CASE WHEN num_nonnulls(c.vehicle_id, c.operator_id) = 0 THEN c.visit_id END, c.operator_id, c.vehicle_id, NULL, NULL, NULL)
            FROM public.operational_conflict c WHERE c.state = 'aperto';
        PERFORM public.notification_apri(k.tenant_id, k.site_id, NULL, 'registrazione', 'registrazione_da_controllare', 'importante',
            'registrazione:' || k.operator_id, NULL, NULL, k.operator_id, NULL, NULL, NULL, NULL)
            FROM public.sync_conflict k WHERE k.state = 'aperto';
        PERFORM public.notification_apri(h.tenant_id, h.site_id, NULL, 'passaggio', 'passaggio_da_comunicare', 'importante',
            'passaggio:' || h.visit_id || ':' || h.affected_operator_id, NULL, h.visit_id, h.affected_operator_id, NULL, NULL, NULL, NULL)
            FROM public.assignment_handover h WHERE h.state = 'aperto' AND h.blocking;
        PERFORM public.notification_apri(r.tenant_id, r.to_site_id, NULL, 'trasferimento', 'richiesta_trasferita', 'importante',
            'trasferimento:' || r.request_id, NULL, NULL, NULL, NULL, r.request_id, NULL, NULL)
            FROM public.request_transfer r WHERE r.state = 'in_attesa';
    END LOOP;
    PERFORM set_config('hcm.tenant_id', '', true);
END
$$
"""


def upgrade() -> None:
    _eventi()
    _motivi_assenza((*MOTIVI_ASSENZA, "fine_turno_anticipata"))
    _annullabile(PRIMA_DELL_INIZIO, O_FINE_TURNO)
    _tabelle()
    for sql in (CONTROLLO, LETTURA, APRI, CHIUDI, CHIAVE_CONFLITTO):
        op.execute(sql)
    for firma in INTERNE:
        op.execute(f"REVOKE ALL ON FUNCTION {firma} FROM PUBLIC")
    op.execute(
        "CREATE TRIGGER notification_controllo BEFORE INSERT OR UPDATE ON notification "
        "FOR EACH ROW EXECUTE FUNCTION notification_controllo()"
    )
    op.execute(
        "CREATE TRIGGER notification_recipient_controllo BEFORE INSERT OR UPDATE ON notification_recipient "
        "FOR EACH ROW EXECUTE FUNCTION notification_recipient_controllo()"
    )
    for tabella in NUOVE:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_delete BEFORE DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION pianificazione_senza_cancellazione()"
        )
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
    op.execute("GRANT UPDATE (state, resolved_at, resolved_by) ON notification TO hcm_runtime")
    op.execute(
        "GRANT INSERT (tenant_id, notification_id, account_id, seen_through) ON notification_recipient TO hcm_runtime"
    )
    op.execute("GRANT UPDATE (seen_through) ON notification_recipient TO hcm_runtime")
    for funzione, tabella, quando, dichiarazioni, corpo in FONTI:
        op.execute(_definer(funzione, dichiarazioni, corpo))
        op.execute(f"REVOKE ALL ON FUNCTION {funzione}() FROM PUBLIC")
        op.execute(
            f"CREATE CONSTRAINT TRIGGER {funzione} AFTER {quando} ON {tabella} DEFERRABLE INITIALLY DEFERRED "
            f"FOR EACH ROW EXECUTE FUNCTION {funzione}()"
        )
    op.execute(GIA_APERTI)


def downgrade() -> None:
    for tabella in (EVENTO, "operator_unavailability"):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{EVENTO} WHERE type <> 'sforamento')
                    + (SELECT count(*) FROM public.operator_unavailability WHERE reason_code = 'fine_turno_anticipata');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0063 rifiutato: esistono % segnalazioni degli operatori; sono dati dell''azienda e non si '
                    'cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for funzione, tabella, *_ in FONTI:
        op.execute(f"DROP TRIGGER {funzione} ON {tabella}")
        op.execute(f"DROP FUNCTION {funzione}()")
    op.execute("DROP TABLE notification_recipient")
    op.execute("DROP TABLE notification")
    for firma in (*INTERNE, CHIAVE, "notification_controllo()", "notification_recipient_controllo()"):
        op.execute(f"DROP FUNCTION {firma}")
    _annullabile(O_FINE_TURNO, PRIMA_DELL_INIZIO)
    _motivi_assenza(MOTIVI_ASSENZA)
    op.execute(f"REVOKE INSERT ({CAMPI_NUOVI}) ON {EVENTO} FROM hcm_runtime")
    op.execute(
        f"""
        ALTER TABLE {EVENTO}
            DROP CONSTRAINT {EVENTO}_forma, DROP CONSTRAINT {EVENTO}_nota, DROP CONSTRAINT {EVENTO}_visit_fk,
            DROP CONSTRAINT {EVENTO}_device_fk, DROP CONSTRAINT {EVENTO}_istanti, DROP CONSTRAINT {EVENTO}_type_check,
            DROP CONSTRAINT {EVENTO}_source_check, DROP CONSTRAINT {EVENTO}_structured_reason_check,
            DROP CONSTRAINT {EVENTO}_conflitto_coerente, ADD CONSTRAINT {EVENTO}_conflitto_coerente CHECK {COERENTE},
            DROP COLUMN note, DROP COLUMN related_visit_id, DROP COLUMN device_id, DROP COLUMN received_at,
            ALTER COLUMN conflict SET NOT NULL,
            ADD CONSTRAINT {EVENTO}_type_check CHECK (type IN ('sforamento')),
            ADD CONSTRAINT {EVENTO}_source_check CHECK (source IN ('hub')),
            ADD CONSTRAINT {EVENTO}_structured_reason_check CHECK (structured_reason IN ({_in(MOTIVI_SFORAMENTO)})),
            ADD CONSTRAINT {EVENTO}_istanti CHECK (occurred_at <= reported_at + interval '5 minutes'
                AND occurred_at >= reported_at - interval '72 hours')
        """
    )
