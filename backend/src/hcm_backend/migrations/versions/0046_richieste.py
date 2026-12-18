"""Richieste, righe di prestazione, ricorrenze, occorrenze e ricevute idempotenti (W-REQ-006, W-REQ-003,
W-REQ-008, W-REQ-004, W-REQ-002, W-HUB-025, W-HUB-026; REQ-REQ-002/003/004/006/008, REQ-HUB-025/026;
CA-REQ-002-01, CA-REQ-003-01, CA-REQ-004-01, CA-REQ-006-01, CA-REQ-008-01, CA-HUB-025-01; HCM-07 §6 DAT-009,
DAT-003 (FK composte), DAT-019 (RLS fail closed); DEC-91 ricorrenze, DEC-92 priorita, DEC-93 flusso e
idempotenza).

Tutte le tabelle sono tenant-scoped: RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id`
(come 0028-0044) e FK composte `(tenant_id, ...)`. Nessuna visita esiste ancora (ondata 3): le occorrenze
restano `da_pianificare`.

- `service_request` (T, S, V, A): richiesta di una SEDE (`site_id` solo dal percorso, FK composta) per un
  paziente (FK composta). `priority` ordinaria o urgente (DEC-92: la priorita non tocca mai le occupazioni
  confermate: nessuna FK verso `operator_commitment` o `vehicle_commitment`). `intake_at` lo fissa il database.
  `state` nasce `bozza` e passa SOLO a `da_pianificare` (mai indietro; trigger). `version` la incrementa il
  trigger (`If-Match`). Nessun DELETE.
- `request_line` (sola aggiunta): una riga per prestazione (multiprestazione, REQ-REQ-008). `kind` singola
  (con `requested_date`) o ricorrente (la regola sta in `recurrence_rule`). Prestazione e revisione di
  catalogo con FK composta `(tenant_id, service_id, service_revision_id)`: il catalogo non si modifica mai.
  `authorized_duration_s` > 0 e <= 86400 (PROVVISORIO), mai arrotondata. Finestra locale in MINUTI dalla
  mezzanotte (`window_start_min`, `window_end_min`, multipli di 15, fine fino a 1440 = mezzanotte: il tipo
  `time` non rappresenta 24:00) con `window_mode` obbligatorio: `inizio` (l'arrivo cade nella finestra) o
  `servizio` (tutta la prestazione sta nella finestra, HCM-06:69). `request_line.recurrence_revision_id` di
  HCM-07:107 NON si crea (riferimento circolare, HCM-07:516): la regola punta alla riga.
- `request_line_extra` (sola aggiunta): posti e dotazioni AGGIUNTIVI di una riga (CA-REQ-002-01: operatore o
  attrezzatura in piu per la singola visita senza toccare il catalogo). Tabella dell'agente, non in HCM-07.
  Come regola e revisione di ricorrenza, si aggiunge solo a una riga di una richiesta in `bozza`
  (`request_line_in_bozza`, con `FOR SHARE` sulla richiesta: il passaggio di stato attende l'inserimento).
  `occurrence_role_slot.slot_no` va da 1 a 100 (tetto provvisorio, DEC-93).
- `recurrence_rule` (0:1 per riga, `current_revision_id` con FK composta come in 0028) e `recurrence_revision`
  (sola aggiunta; `weekdays` 1-7 ISO senza ripetizioni, `start_date`, UNA e una sola tra `end_date` e
  `occurrence_count`, arco <= 366 giorni, <= 200 occorrenze; DEC-91). Il nome `frequency_spec` di HCM-07
  diventa `weekdays`.
- `occurrence` (T, S, V, A): `occurrence_key` stabile (`s:AAAA-MM-GG` o `r<n>:AAAA-MM-GG`) con UNIQUE per
  riga: due generazioni concorrenti non duplicano. Finestra ASSOLUTA (`window_start`, `window_end`) calcolata
  nell'ora della sede. Solo `da_pianificare`; nessun UPDATE concesso (le transizioni arrivano con la
  conferma). L'occorrenza nasce solo per una richiesta `da_pianificare`.
- `occurrence_role_slot` e `occurrence_equipment_requirement` (sola aggiunta): posti e dotazioni di una
  occorrenza con `origin` catalogo o aggiuntivo.
- `request_command_receipt` (sola aggiunta): ricevuta dell'`Idempotency-Key` per azienda, account e
  operazione, con l'impronta SHA-256 (esadecimale) del corpo canonico piu la sede. UNIQUE sulla chiave: due
  invii concorrenti si serializzano sull'indice. La FK verso la richiesta e DIFFERITA (la ricevuta e scritta
  prima della richiesta nella stessa transazione). Nessun dato del paziente nella ricevuta.
- `request_event` (sola aggiunta): azioni su una richiesta con SOLI codici e UUID.
- `operational_history_event.aggregate_type` ammette `richiesta` (per espansione, nessuna riga toccata).

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT a colonne su tutte; UPDATE a colonne
SOLO su `priority`, `deadline`, `state` di `service_request` e `current_revision_id` di `recurrence_rule`;
nessun DELETE. Nessun privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed, come 0021 e 0027-0044): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche
una sola riga delle dieci tabelle o un evento di storico `richiesta` (azienda per azienda). Con tutto vuoto
toglie trigger, funzioni e tabelle e ripristina l'elenco chiuso dello storico.

Revision ID: 0046
Revises: 0045
"""

# ruff: noqa: E501 (SQL e testo della migrazione)
from __future__ import annotations

from alembic import op

revision = "0046"
down_revision = "0045"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# in ordine di creazione (le dipendenze vengono prima)
TABELLE = (
    "service_request",
    "request_line",
    "request_line_extra",
    "recurrence_rule",
    "recurrence_revision",
    "occurrence",
    "occurrence_role_slot",
    "occurrence_equipment_requirement",
    "request_command_receipt",
    "request_event",
)
SOLA_AGGIUNTA = (
    "request_line",
    "request_line_extra",
    "recurrence_revision",
    "occurrence_role_slot",
    "occurrence_equipment_requirement",
    "request_command_receipt",
    "request_event",
)
SENZA_CANCELLAZIONE = ("service_request", "recurrence_rule", "occurrence")
INSERT = {
    "service_request": "id, tenant_id, site_id, patient_id, priority, deadline, state, created_by",
    "request_line": (
        "tenant_id, request_id, line_no, kind, requested_date, service_id, service_revision_id, "
        "authorized_duration_s, window_start_min, window_end_min, window_mode"
    ),
    "request_line_extra": "tenant_id, request_line_id, extra_kind, qualification_id, equipment_type_id, count",
    "recurrence_rule": "tenant_id, request_line_id",
    "recurrence_revision": (
        "tenant_id, rule_id, revision_no, weekdays, start_date, end_date, occurrence_count"
    ),
    "occurrence": (
        "tenant_id, site_id, request_id, request_line_id, recurrence_revision_id, occurrence_key, "
        "intended_date, window_start, window_end"
    ),
    "occurrence_role_slot": "tenant_id, occurrence_id, slot_no, qualification_id, origin",
    "occurrence_equipment_requirement": "tenant_id, occurrence_id, equipment_type_id, role_slot_id, origin",
    "request_command_receipt": (
        "tenant_id, account_id, operation, idempotency_key, body_hash, site_id, request_id"
    ),
    "request_event": "tenant_id, request_id, site_id, action, actor_account_id",
}
AZIONI = ("creata", "priorita_modificata", "scadenza_modificata", "da_pianificare")
ELENCO_AZIONI = ", ".join(f"'{a}'" for a in AZIONI)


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
        CREATE FUNCTION request_sola_aggiunta() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION '%: sola aggiunta, nessuna modifica o cancellazione (%)', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION request_senza_cancellazione() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION '%: nessuna cancellazione (%)', TG_TABLE_NAME, TG_OP USING ERRCODE = '55000';
        END
        $$
        """
    )

    # --- service_request -------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE service_request (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            priority text NOT NULL CHECK (priority IN ('ordinaria', 'urgente')),
            intake_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            deadline timestamptz,
            state text NOT NULL DEFAULT 'bozza' CHECK (state IN ('bozza', 'da_pianificare')),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT service_request_scadenza_dopo_ricezione
                CHECK (deadline IS NULL OR deadline > intake_at),
            CONSTRAINT service_request_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT service_request_tenant_site_id_key UNIQUE (tenant_id, site_id, id),
            CONSTRAINT service_request_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT service_request_patient_fk FOREIGN KEY (tenant_id, patient_id)
                REFERENCES patient (tenant_id, id),
            CONSTRAINT service_request_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX service_request_sede_idx ON service_request (tenant_id, site_id, intake_at DESC, id DESC)"
    )
    op.execute("CREATE INDEX service_request_paziente_idx ON service_request (tenant_id, patient_id)")
    op.execute(
        """
        CREATE FUNCTION service_request_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'bozza' THEN
                    RAISE EXCEPTION 'service_request: una richiesta nasce in bozza' USING ERRCODE = '23514';
                END IF;
                NEW.intake_at := clock_timestamp();  -- l'istante lo fissa il database
                NEW.version := 1;
                RETURN NEW;
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.site_id IS DISTINCT FROM OLD.site_id OR NEW.patient_id IS DISTINCT FROM OLD.patient_id
               OR NEW.intake_at IS DISTINCT FROM OLD.intake_at OR NEW.created_by IS DISTINCT FROM OLD.created_by
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'service_request: identificativo, azienda, sede, paziente, ricezione, autore '
                    'e data di creazione sono immutabili' USING ERRCODE = '23514';
            END IF;
            IF NEW.state IS DISTINCT FROM OLD.state AND NOT (OLD.state = 'bozza' AND NEW.state = 'da_pianificare')
            THEN
                RAISE EXCEPTION 'service_request: lo stato passa solo da bozza a da_pianificare'
                    USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER service_request_invarianti BEFORE INSERT OR UPDATE ON service_request "
        "FOR EACH ROW EXECUTE FUNCTION service_request_invarianti()"
    )

    # --- request_line ----------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE request_line (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            request_id uuid NOT NULL,
            line_no smallint NOT NULL CHECK (line_no BETWEEN 1 AND 20),
            kind text NOT NULL CHECK (kind IN ('singola', 'ricorrente')),
            requested_date date,
            service_id uuid NOT NULL,
            service_revision_id uuid NOT NULL,
            authorized_duration_s integer NOT NULL CHECK (authorized_duration_s BETWEEN 1 AND 86400),
            window_start_min smallint NOT NULL,
            window_end_min smallint NOT NULL,
            window_mode text NOT NULL CHECK (window_mode IN ('inizio', 'servizio')),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT request_line_data_coerente CHECK ((kind = 'singola') = (requested_date IS NOT NULL)),
            CONSTRAINT request_line_finestra_valida CHECK (
                window_start_min >= 0 AND window_end_min <= 1440 AND window_start_min < window_end_min
                AND window_start_min % 15 = 0 AND window_end_min % 15 = 0
            ),
            CONSTRAINT request_line_servizio_nella_finestra CHECK (
                window_mode = 'inizio'
                OR (window_end_min - window_start_min) * 60 >= authorized_duration_s
            ),
            CONSTRAINT request_line_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT request_line_tenant_request_id_key UNIQUE (tenant_id, request_id, id),
            CONSTRAINT request_line_numero_key UNIQUE (tenant_id, request_id, line_no),
            CONSTRAINT request_line_request_fk FOREIGN KEY (tenant_id, request_id)
                REFERENCES service_request (tenant_id, id),
            CONSTRAINT request_line_revision_fk FOREIGN KEY (tenant_id, service_id, service_revision_id)
                REFERENCES service_revision (tenant_id, service_id, id)
        )
        """
    )
    op.execute("CREATE INDEX request_line_prestazione_idx ON request_line (tenant_id, service_id)")
    op.execute(
        """
        CREATE FUNCTION request_line_in_bozza(p_tenant uuid, p_line uuid) RETURNS boolean LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            -- FOR SHARE: la richiesta non lascia `bozza` finche la transazione dell'inserimento non finisce
            SELECT true INTO v_ok FROM public.request_line l
            JOIN public.service_request r ON r.tenant_id = l.tenant_id AND r.id = l.request_id
            WHERE l.tenant_id = p_tenant AND l.id = p_line AND r.state = 'bozza'
            FOR SHARE OF r;
            RETURN v_ok IS TRUE;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION request_line_ammessa() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            SELECT true INTO v_ok FROM public.service_request r
            WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.request_id AND r.state = 'bozza'
            FOR SHARE OF r;
            IF v_ok IS NOT TRUE THEN
                RAISE EXCEPTION 'request_line: le righe si aggiungono solo a una richiesta in bozza'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER request_line_ammessa BEFORE INSERT ON request_line "
        "FOR EACH ROW EXECUTE FUNCTION request_line_ammessa()"
    )

    # --- request_line_extra ----------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE request_line_extra (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            request_line_id uuid NOT NULL,
            extra_kind text NOT NULL CHECK (extra_kind IN ('posto', 'dotazione')),
            qualification_id uuid,
            equipment_type_id uuid,
            count smallint CHECK (count BETWEEN 1 AND 10),
            CONSTRAINT request_line_extra_coerente CHECK (
                (extra_kind = 'posto' AND qualification_id IS NOT NULL AND equipment_type_id IS NULL
                    AND count IS NOT NULL)
                OR (extra_kind = 'dotazione' AND equipment_type_id IS NOT NULL AND qualification_id IS NULL
                    AND count IS NULL)
            ),
            CONSTRAINT request_line_extra_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT request_line_extra_unico_key
                UNIQUE NULLS NOT DISTINCT (tenant_id, request_line_id, extra_kind, qualification_id,
                                           equipment_type_id),
            CONSTRAINT request_line_extra_line_fk FOREIGN KEY (tenant_id, request_line_id)
                REFERENCES request_line (tenant_id, id),
            CONSTRAINT request_line_extra_qualification_fk FOREIGN KEY (tenant_id, qualification_id)
                REFERENCES qualification (tenant_id, id),
            CONSTRAINT request_line_extra_equipment_fk FOREIGN KEY (tenant_id, equipment_type_id)
                REFERENCES equipment_type (tenant_id, id)
        )
        """
    )

    op.execute(
        """
        CREATE FUNCTION request_line_extra_ammessa() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NOT public.request_line_in_bozza(NEW.tenant_id, NEW.request_line_id) THEN
                RAISE EXCEPTION 'request_line_extra: gli extra si aggiungono solo a una riga di una richiesta '
                    'in bozza' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER request_line_extra_ammessa BEFORE INSERT ON request_line_extra "
        "FOR EACH ROW EXECUTE FUNCTION request_line_extra_ammessa()"
    )

    # --- recurrence_rule / recurrence_revision -----------------------------------------------------
    op.execute(
        """
        CREATE TABLE recurrence_rule (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            request_line_id uuid NOT NULL,
            current_revision_id uuid,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT recurrence_rule_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT recurrence_rule_riga_key UNIQUE (tenant_id, request_line_id),
            CONSTRAINT recurrence_rule_line_fk FOREIGN KEY (tenant_id, request_line_id)
                REFERENCES request_line (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE recurrence_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            rule_id uuid NOT NULL,
            revision_no integer NOT NULL CHECK (revision_no >= 1),
            weekdays smallint[] NOT NULL,
            start_date date NOT NULL,
            end_date date,
            occurrence_count integer,
            effective_from timestamptz NOT NULL DEFAULT clock_timestamp(),
            created_xact xid8 NOT NULL DEFAULT pg_current_xact_id(),
            CONSTRAINT recurrence_revision_giorni_validi CHECK (
                cardinality(weekdays) BETWEEN 1 AND 7
                AND weekdays <@ ARRAY[1, 2, 3, 4, 5, 6, 7]::smallint[]
            ),
            CONSTRAINT recurrence_revision_fine_unica CHECK ((end_date IS NULL) <> (occurrence_count IS NULL)),
            CONSTRAINT recurrence_revision_conteggio_valido
                CHECK (occurrence_count IS NULL OR occurrence_count BETWEEN 1 AND 200),
            CONSTRAINT recurrence_revision_arco_valido
                CHECK (end_date IS NULL OR (end_date >= start_date AND end_date - start_date <= 365)),
            CONSTRAINT recurrence_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT recurrence_revision_tenant_rule_id_key UNIQUE (tenant_id, rule_id, id),
            CONSTRAINT recurrence_revision_numero_key UNIQUE (tenant_id, rule_id, revision_no),
            CONSTRAINT recurrence_revision_rule_fk FOREIGN KEY (tenant_id, rule_id)
                REFERENCES recurrence_rule (tenant_id, id)
        )
        """
    )
    op.execute(
        "ALTER TABLE recurrence_rule ADD CONSTRAINT recurrence_rule_current_revision_fk "
        "FOREIGN KEY (tenant_id, id, current_revision_id) "
        "REFERENCES recurrence_revision (tenant_id, rule_id, id)"
    )
    op.execute(
        """
        CREATE FUNCTION recurrence_rule_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT true INTO v_ok FROM public.request_line l
                WHERE l.tenant_id = NEW.tenant_id AND l.id = NEW.request_line_id AND l.kind = 'ricorrente';
                IF v_ok IS NOT TRUE THEN
                    RAISE EXCEPTION 'recurrence_rule: la regola vale solo per una riga ricorrente'
                        USING ERRCODE = '23514';
                END IF;
                IF NOT public.request_line_in_bozza(NEW.tenant_id, NEW.request_line_id) THEN
                    RAISE EXCEPTION 'recurrence_rule: la regola si crea solo per una richiesta in bozza'
                        USING ERRCODE = '23514';
                END IF;
                IF NEW.current_revision_id IS NOT NULL THEN
                    RAISE EXCEPTION 'recurrence_rule: la revisione corrente si imposta dopo averla creata'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.request_line_id IS DISTINCT FROM OLD.request_line_id
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'recurrence_rule: identificativo, azienda, riga e data di creazione sono '
                    'immutabili' USING ERRCODE = '23514';
            END IF;
            IF NEW.current_revision_id IS DISTINCT FROM OLD.current_revision_id THEN
                IF NOT public.request_line_in_bozza(NEW.tenant_id, NEW.request_line_id) THEN
                    RAISE EXCEPTION 'recurrence_rule: la revisione corrente cambia solo per una richiesta in '
                        'bozza' USING ERRCODE = '23514';
                END IF;
                SELECT true INTO v_ok FROM public.recurrence_revision r
                WHERE r.tenant_id = NEW.tenant_id AND r.rule_id = NEW.id AND r.id = NEW.current_revision_id
                  AND r.created_xact = pg_current_xact_id();
                IF v_ok IS NOT TRUE THEN
                    RAISE EXCEPTION 'recurrence_rule: la revisione corrente deve essere una revisione creata '
                        'nella transazione corrente' USING ERRCODE = '23514';
                END IF;
            END IF;
            NEW.version := OLD.version + 1;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER recurrence_rule_invarianti BEFORE INSERT OR UPDATE ON recurrence_rule "
        "FOR EACH ROW EXECUTE FUNCTION recurrence_rule_invarianti()"
    )
    op.execute(
        """
        CREATE FUNCTION recurrence_revision_valida() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_prec integer; v_riga uuid;
        BEGIN
            SELECT u.request_line_id INTO v_riga FROM public.recurrence_rule u
            WHERE u.tenant_id = NEW.tenant_id AND u.id = NEW.rule_id;
            IF v_riga IS NULL OR NOT public.request_line_in_bozza(NEW.tenant_id, v_riga) THEN
                RAISE EXCEPTION 'recurrence_revision: le revisioni si aggiungono solo per una richiesta in '
                    'bozza' USING ERRCODE = '23514';
            END IF;
            IF (SELECT count(DISTINCT g) FROM unnest(NEW.weekdays) AS g) <> cardinality(NEW.weekdays) THEN
                RAISE EXCEPTION 'recurrence_revision: giorni della settimana ripetuti' USING ERRCODE = '23514';
            END IF;
            SELECT max(r.revision_no) INTO v_prec FROM public.recurrence_revision r
            WHERE r.tenant_id = NEW.tenant_id AND r.rule_id = NEW.rule_id;
            IF NEW.revision_no IS DISTINCT FROM COALESCE(v_prec, 0) + 1 THEN
                RAISE EXCEPTION 'recurrence_revision: la revisione deve seguire la precedente senza buchi'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER recurrence_revision_valida BEFORE INSERT ON recurrence_revision "
        "FOR EACH ROW EXECUTE FUNCTION recurrence_revision_valida()"
    )

    # --- occurrence ------------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE occurrence (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            request_id uuid NOT NULL,
            request_line_id uuid NOT NULL,
            recurrence_revision_id uuid,
            occurrence_key text NOT NULL CHECK (occurrence_key ~ '^(s|r[0-9]{1,6}):[0-9]{4}-[0-9]{2}-[0-9]{2}$'),
            intended_date date NOT NULL,
            window_start timestamptz NOT NULL,
            window_end timestamptz NOT NULL,
            planning_state text NOT NULL DEFAULT 'da_pianificare' CHECK (planning_state IN ('da_pianificare')),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT occurrence_finestra_valida CHECK (window_end > window_start),
            CONSTRAINT occurrence_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT occurrence_chiave_key UNIQUE (tenant_id, request_line_id, occurrence_key),
            CONSTRAINT occurrence_request_fk FOREIGN KEY (tenant_id, site_id, request_id)
                REFERENCES service_request (tenant_id, site_id, id),
            CONSTRAINT occurrence_line_fk FOREIGN KEY (tenant_id, request_id, request_line_id)
                REFERENCES request_line (tenant_id, request_id, id),
            CONSTRAINT occurrence_revision_fk FOREIGN KEY (tenant_id, recurrence_revision_id)
                REFERENCES recurrence_revision (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX occurrence_richiesta_idx ON occurrence (tenant_id, request_id, intended_date, id)"
    )
    op.execute(
        """
        CREATE FUNCTION occurrence_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT true INTO v_ok FROM public.service_request r
                WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.request_id AND r.state = 'da_pianificare';
                IF v_ok IS NOT TRUE THEN
                    RAISE EXCEPTION 'occurrence: le occorrenze nascono solo per una richiesta da_pianificare'
                        USING ERRCODE = '23514';
                END IF;
                IF NEW.recurrence_revision_id IS NOT NULL THEN
                    SELECT true INTO v_ok FROM public.recurrence_revision v
                    JOIN public.recurrence_rule r ON r.tenant_id = v.tenant_id AND r.id = v.rule_id
                    WHERE v.tenant_id = NEW.tenant_id AND v.id = NEW.recurrence_revision_id
                      AND r.request_line_id = NEW.request_line_id;
                    IF v_ok IS NOT TRUE THEN
                        RAISE EXCEPTION 'occurrence: la revisione di ricorrenza non e della stessa riga'
                            USING ERRCODE = '23514';
                    END IF;
                END IF;
                NEW.version := 1;
                RETURN NEW;
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.site_id IS DISTINCT FROM OLD.site_id OR NEW.request_id IS DISTINCT FROM OLD.request_id
               OR NEW.request_line_id IS DISTINCT FROM OLD.request_line_id
               OR NEW.recurrence_revision_id IS DISTINCT FROM OLD.recurrence_revision_id
               OR NEW.occurrence_key IS DISTINCT FROM OLD.occurrence_key
               OR NEW.intended_date IS DISTINCT FROM OLD.intended_date
               OR NEW.window_start IS DISTINCT FROM OLD.window_start
               OR NEW.window_end IS DISTINCT FROM OLD.window_end
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'occurrence: chiave, data, finestra e legami sono immutabili'
                    USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER occurrence_invarianti BEFORE INSERT OR UPDATE ON occurrence "
        "FOR EACH ROW EXECUTE FUNCTION occurrence_invarianti()"
    )

    op.execute(
        """
        CREATE TABLE occurrence_role_slot (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            occurrence_id uuid NOT NULL,
            slot_no smallint NOT NULL CHECK (slot_no BETWEEN 1 AND 100),
            qualification_id uuid NOT NULL,
            origin text NOT NULL CHECK (origin IN ('catalogo', 'aggiuntivo')),
            CONSTRAINT occurrence_role_slot_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT occurrence_role_slot_occurrence_id_key UNIQUE (tenant_id, occurrence_id, id),
            CONSTRAINT occurrence_role_slot_numero_key UNIQUE (tenant_id, occurrence_id, slot_no),
            CONSTRAINT occurrence_role_slot_occurrence_fk FOREIGN KEY (tenant_id, occurrence_id)
                REFERENCES occurrence (tenant_id, id),
            CONSTRAINT occurrence_role_slot_qualification_fk FOREIGN KEY (tenant_id, qualification_id)
                REFERENCES qualification (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX occurrence_role_slot_qualifica_idx ON occurrence_role_slot (tenant_id, qualification_id)"
    )
    op.execute(
        """
        CREATE TABLE occurrence_equipment_requirement (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            occurrence_id uuid NOT NULL,
            equipment_type_id uuid NOT NULL,
            role_slot_id uuid,
            origin text NOT NULL CHECK (origin IN ('catalogo', 'aggiuntivo')),
            CONSTRAINT occurrence_equipment_requirement_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT occurrence_equipment_requirement_unico_key
                UNIQUE NULLS NOT DISTINCT (tenant_id, occurrence_id, equipment_type_id, role_slot_id, origin),
            CONSTRAINT occurrence_equipment_requirement_occurrence_fk FOREIGN KEY (tenant_id, occurrence_id)
                REFERENCES occurrence (tenant_id, id),
            CONSTRAINT occurrence_equipment_requirement_equipment_fk FOREIGN KEY (tenant_id, equipment_type_id)
                REFERENCES equipment_type (tenant_id, id),
            CONSTRAINT occurrence_equipment_requirement_slot_fk
                FOREIGN KEY (tenant_id, occurrence_id, role_slot_id)
                REFERENCES occurrence_role_slot (tenant_id, occurrence_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX occurrence_equipment_requirement_tipo_idx "
        "ON occurrence_equipment_requirement (tenant_id, equipment_type_id)"
    )

    # --- ricevute idempotenti ----------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE request_command_receipt (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            operation text NOT NULL CHECK (operation IN ('richiesta_crea')),
            idempotency_key uuid NOT NULL,
            body_hash text NOT NULL CHECK (body_hash ~ '^[0-9a-f]{64}$'),
            site_id uuid NOT NULL,
            request_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT request_command_receipt_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT request_command_receipt_chiave_key
                UNIQUE (tenant_id, account_id, operation, idempotency_key),
            CONSTRAINT request_command_receipt_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT request_command_receipt_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT request_command_receipt_request_fk FOREIGN KEY (tenant_id, site_id, request_id)
                REFERENCES service_request (tenant_id, site_id, id) DEFERRABLE INITIALLY DEFERRED
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE request_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            request_id uuid NOT NULL,
            site_id uuid NOT NULL,
            action text NOT NULL CHECK (action IN ({ELENCO_AZIONI})),
            actor_account_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT request_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT request_event_request_fk FOREIGN KEY (tenant_id, site_id, request_id)
                REFERENCES service_request (tenant_id, site_id, id),
            CONSTRAINT request_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX request_event_richiesta_idx ON request_event (tenant_id, request_id, created_at)"
    )

    for tabella in SOLA_AGGIUNTA:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_change BEFORE UPDATE OR DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION request_sola_aggiunta()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION request_sola_aggiunta()"
        )
    for tabella in SENZA_CANCELLAZIONE:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_delete BEFORE DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION request_senza_cancellazione()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION request_senza_cancellazione()"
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
    op.execute("GRANT UPDATE (priority, deadline, state) ON service_request TO hcm_runtime")
    op.execute("GRANT UPDATE (current_revision_id) ON recurrence_rule TO hcm_runtime")

    # Elenco chiuso dello storico esteso con `richiesta` (nessuna riga toccata).
    op.execute(
        "ALTER TABLE operational_history_event DROP CONSTRAINT operational_history_event_aggregate_type_check"
    )
    op.execute(
        "ALTER TABLE operational_history_event ADD CONSTRAINT operational_history_event_aggregate_type_check "
        "CHECK (aggregate_type IN ('account_permessi', 'visita', 'paziente', 'richiesta'))"
    )


def downgrade() -> None:
    # Fail closed: richieste, righe, ricorrenze, occorrenze, ricevute ed eventi sono dati dell'azienda. Con
    # FORCE RLS anche il proprietario vede solo l'azienda del contesto: si esamina ogni azienda.
    for tabella in (*TABELLE, "operational_history_event"):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    conteggi = " + ".join(f"(SELECT count(*) FROM public.{t})" for t in TABELLE)  # noqa: S608
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + {conteggi}
                    + (SELECT count(*) FROM public.operational_history_event
                       WHERE aggregate_type = 'richiesta');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0046 rifiutato: esistono % righe di richieste, righe, ricorrenze, '
                    'occorrenze, ricevute, eventi o storico della richiesta; sono dati dell''azienda e non '
                    'si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute(
        "ALTER TABLE operational_history_event DROP CONSTRAINT operational_history_event_aggregate_type_check"
    )
    op.execute(
        "ALTER TABLE operational_history_event ADD CONSTRAINT operational_history_event_aggregate_type_check "
        "CHECK (aggregate_type IN ('account_permessi', 'visita', 'paziente'))"
    )
    # il legame circolare regola -> revisione si toglie prima delle tabelle
    op.execute("ALTER TABLE recurrence_rule DROP CONSTRAINT recurrence_rule_current_revision_fk")
    for tabella in reversed(TABELLE):
        op.execute(f"DROP TABLE {tabella}")  # elimina anche trigger, indici, vincoli e policy della tabella
    for funzione in (
        "occurrence_invarianti",
        "recurrence_revision_valida",
        "recurrence_rule_invarianti",
        "request_line_extra_ammessa",
        "request_line_ammessa",
        "service_request_invarianti",
        "request_senza_cancellazione",
        "request_sola_aggiunta",
    ):
        op.execute(f"DROP FUNCTION {funzione}()")
    op.execute("DROP FUNCTION request_line_in_bozza(uuid, uuid)")
