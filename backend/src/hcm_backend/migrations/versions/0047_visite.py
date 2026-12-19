"""Visite, accordi, percorsi, revisioni di calendario, proposte di pianificazione (W-HUB-006 parte dati, W-HUB-028,
W-LIF-002, W-HUB-011; REQ-HUB-006/028, CA-HUB-006; HCM-07 §9 `visit`, `visit_agreement_revision`,
`visit_address_snapshot`, `route_block`, `route_block_member`, `route_stop`, `route_leg`, `visit_role_assignment`,
`appointment_change_verification`, `planning_scope_revision`, `optimization_run`, `planning_proposal`,
`proposal_change`, `proposal_acceptance`; DAT-003 (FK composte), DAT-019 (RLS fail closed); DEC-94 slot, DEC-95
verifica col paziente, DEC-96 stati, DEC-98 conferma atomica; DoR M06 §7.2).

Tutte le tabelle sono tenant-scoped: RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id` (come
0028-0046) e FK composte `(tenant_id, ...)`. Nessun nome contiene i termini vietati dal prodotto unico (TV-CFG-006):
`plan_revision` di HCM-07 diventa `schedule_revision`, `visit_plan_revision` diventa `visit_schedule_revision`.

Tabelle (18, in ordine di creazione):
- `schedule_revision` (T,S,A): revisione di calendario di una sede, `revision_no` assegnato dal database senza
  buchi (lock consultivo per sede), `cause` = `conferma`, `approved_at` fissato dal database.
- `planning_scope_revision` (T,S): contatore tecnico per (sede, giorno); si incrementa solo di 1.
- `visit` (T,S,V,A): una per occorrenza (UNICA `confermata` per occorrenza, indice parziale); i puntatori
  all'accordo e alla revisione corrente sono FK DIFFERITE (la visita nasce con gli identificativi gia scelti).
  L'inserimento porta l'occorrenza a `confermata` e la richiesta a `parzialmente_pianificata` o `pianificata`
  (funzione `SECURITY DEFINER`: il runtime NON ha UPDATE su `occurrence`). `annullata` e solo nell'elenco.
- `visit_address_snapshot` (dati personali, sola aggiunta): copia del domicilio al momento dell'accordo.
- `appointment_change_verification` (D27): canale, esito `accettato`, istante dichiarato; niente testo libero.
- `visit_agreement_revision`: accordo immutabile, durata mai arrotondata, snapshot e verifica OBBLIGATORI.
- `route_block`, `route_block_member`, `route_stop`, `route_leg`: percorso sede -> domicilio -> sede (DEC-98 p.1).
- `visit_schedule_revision` (stato corrente/superata, una sola corrente per visita), `visit_role_assignment`
  (un posto e un operatore una volta sola per revisione; operatore membro del blocco, FK composta).
- `optimization_run`, `planning_proposal`, `proposal_change`, `proposal_change_assignment`, `proposal_scope`,
  `proposal_acceptance`: la proposta e solo una proiezione (non e un impegno); mai OPTIMAL ne INFEASIBLE_PROVEN;
  ricevuta idempotente della conferma per azienda, account e chiave con impronta SHA-256.

Vincolo differito «visita completa» (CA-HUB-006): al commit un'occorrenza `confermata` ha UNA visita confermata
con accordo e revisione corrente, ogni posto assegnato una volta, blocchi della stessa revisione con un
conducente; ogni membro del blocco (conducente incluso) e il veicolo hanno un'occupazione attiva di quella
revisione e di quel blocco il cui intervallo contiene [partenza, rientro); le fermate della revisione stanno in
blocchi della stessa revisione di calendario; l'accordo cita la prestazione dell'occorrenza e uno snapshot di un
indirizzo del paziente della richiesta; e viceversa una visita confermata richiede l'occorrenza confermata.
Scatta anche se si disattiva un'occupazione di un blocco o si aggiunge un accordo o una fermata. Se il contesto
`hcm.tenant_id` al commit non e quello dell'azienda verificata il commit e rifiutato (la verifica gira sotto RLS e
non vedrebbe righe). Un posto si aggiunge solo a un'occorrenza `da_pianificare` (trigger BEFORE INSERT).

Ampliamenti per espansione (nessuna riga toccata): `occurrence.planning_state` + `non_pianificabile`, `confermata`
(UNIQUE `(tenant_id, site_id, id)` per la FK della visita; cambia di stato solo dentro la funzione della visita,
`pg_trigger_depth() >= 2`); `service_request.state` + `parzialmente_pianificata`, `pianificata` (stessa guardia);
`request_event.action` + `visite_confermate`; `site.coordinates` + `coordinates_quality` (nullable, DEC-98 p.2).
`annullata` per occorrenza e richiesta NON entra qui: l'annullamento e dell'ondata 6 e le prove di 0046 lo
rifiutano ancora.

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT a colonne su tutte; UPDATE a colonne SOLO
su `planning_scope_revision.change_counter`, `visit.current_agreement_id/current_schedule_revision_id`,
`visit_schedule_revision.state`, `planning_proposal.state`; nessun DELETE. Nessun privilegio a manutenzione,
conservazione, piattaforma. DELETE e TRUNCATE rifiutati dai trigger anche al proprietario.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una riga di una delle 18
tabelle, un'occorrenza o una richiesta negli stati nuovi, un evento nuovo o una sede con coordinate (azienda per
azienda). Con tutto vuoto toglie trigger, funzioni, tabelle e colonne e ripristina elenchi e funzioni di 0046.

Revision ID: 0047
Revises: 0046
"""

# ruff: noqa: E501 (SQL e testo della migrazione)
from __future__ import annotations

from alembic import op

revision = "0047"
down_revision = "0046"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TELEFONO = r"^\+?[0-9][0-9 ./()-]{2,28}$"
CAP = "^[A-Za-z0-9][A-Za-z0-9 -]{1,9}$"
QUALITA = "'manuale', 'alta', 'media', 'bassa'"
CLASSI = "'FEASIBLE', 'TIME_LIMIT_FEASIBLE', 'TIME_LIMIT_NO_SOLUTION', 'SEARCH_EXHAUSTED_SUBDOMAIN', 'DATA_UNAVAILABLE'"
HEX64 = "'^[0-9a-f]{64}$'"

# in ordine di creazione (le dipendenze vengono prima)
TABELLE = (
    "schedule_revision",
    "planning_scope_revision",
    "visit",
    "visit_address_snapshot",
    "appointment_change_verification",
    "visit_agreement_revision",
    "route_block",
    "route_block_member",
    "visit_schedule_revision",
    "route_stop",
    "route_leg",
    "visit_role_assignment",
    "optimization_run",
    "planning_proposal",
    "proposal_change",
    "proposal_change_assignment",
    "proposal_scope",
    "proposal_acceptance",
)
SOLA_AGGIUNTA = (
    "schedule_revision",
    "visit_address_snapshot",
    "appointment_change_verification",
    "visit_agreement_revision",
    "route_block",
    "route_block_member",
    "route_stop",
    "route_leg",
    "visit_role_assignment",
    "optimization_run",
    "proposal_change",
    "proposal_change_assignment",
    "proposal_scope",
    "proposal_acceptance",
)
SENZA_CANCELLAZIONE = ("planning_scope_revision", "visit", "visit_schedule_revision", "planning_proposal")
INSERT = {
    "schedule_revision": "tenant_id, site_id, cause, source_proposal_id, approved_by",
    "planning_scope_revision": "tenant_id, site_id, service_date",
    "visit": "id, tenant_id, site_id, occurrence_id, current_agreement_id, current_schedule_revision_id",
    "visit_address_snapshot": (
        "id, tenant_id, site_id, source_address_id, street, civic, city, postal_code, coordinates, geocode_quality, "
        "contact_name, contact_phone, floor, lift, parking, intercom, access_notes"
    ),
    "appointment_change_verification": (
        "id, tenant_id, site_id, visit_id, channel, outcome, declared_at, patient_contact_verified_by"
    ),
    "visit_agreement_revision": (
        "id, tenant_id, site_id, visit_id, revision_no, agreed_start, duration_s, service_revision_id, "
        "address_snapshot_id, patient_verification_id, confirmed_by"
    ),
    "route_block": (
        "id, tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, planned_return, "
        "start_anchor_kind, end_anchor_kind"
    ),
    "route_block_member": "tenant_id, site_id, route_block_id, operator_id, member_role",
    "visit_schedule_revision": (
        "id, tenant_id, site_id, visit_id, schedule_revision_id, agreement_revision_id, state, "
        "feasibility_at_commit, supersedes_id"
    ),
    "route_stop": (
        "id, tenant_id, site_id, route_block_id, stop_order, kind, visit_schedule_revision_id, "
        "planned_arrival, planned_start, planned_departure"
    ),
    "route_leg": (
        "tenant_id, site_id, route_block_id, from_stop_id, to_stop_id, planned_departure, planned_arrival, "
        "planned_distance_m, nominal_travel_s, buffer_s, travel_source"
    ),
    "visit_role_assignment": (
        "tenant_id, site_id, visit_id, visit_schedule_revision_id, occurrence_id, occurrence_role_slot_id, "
        "operator_id, route_block_id"
    ),
    "optimization_run": (
        "id, tenant_id, site_id, request_id, run_kind, reference_at, input_digest, algorithm_version, "
        "result_class, diagnostic_codes, started_at, finished_at, created_by"
    ),
    "planning_proposal": (
        "id, tenant_id, site_id, run_id, rank, kind, feasibility_result, metric_l, expires_at, digest"
    ),
    "proposal_change": (
        "id, tenant_id, site_id, proposal_id, occurrence_id, proposed_start, duration_s, vehicle_id, "
        "planned_departure, planned_return, schema_version"
    ),
    "proposal_change_assignment": "tenant_id, change_id, occurrence_id, occurrence_role_slot_id, operator_id, member_role",
    "proposal_scope": "tenant_id, site_id, proposal_id, service_date, observed_change_counter",
    "proposal_acceptance": (
        "tenant_id, site_id, proposal_id, approver, account_id, idempotency_key, body_hash, "
        "committed_schedule_revision_id, revalidated"
    ),
}
UPDATE = {
    "planning_scope_revision": "change_counter",
    "visit": "current_agreement_id, current_schedule_revision_id",
    "visit_schedule_revision": "state",
    "planning_proposal": "state",
}

# Sostituzioni nelle funzioni di 0046 (si parte dalla definizione installata, come 0045).
SOSTITUZIONI = {
    "service_request_invarianti": [
        (
            "AND NOT (OLD.state = 'bozza' AND NEW.state = 'da_pianificare')",
            "AND NOT ((OLD.state = 'bozza' AND NEW.state = 'da_pianificare') OR (pg_trigger_depth() >= 2 "
            "AND OLD.state IN ('da_pianificare', 'parzialmente_pianificata') "
            "AND NEW.state IN ('parzialmente_pianificata', 'pianificata')))",
        )
    ],
    "occurrence_invarianti": [
        (
            "NEW.version := 1;",
            "IF NEW.planning_state <> 'da_pianificare' THEN RAISE EXCEPTION "
            "'occurrence: un''occorrenza nasce da_pianificare' USING ERRCODE = '23514'; END IF; NEW.version := 1;",
        ),
        (
            "NEW.version := OLD.version + 1;",
            "IF NEW.planning_state IS DISTINCT FROM OLD.planning_state AND NOT (pg_trigger_depth() >= 2 AND "
            "((OLD.planning_state = 'da_pianificare' AND NEW.planning_state IN ('confermata', 'non_pianificabile')) "
            "OR (OLD.planning_state = 'non_pianificabile' AND NEW.planning_state IN ('da_pianificare', 'confermata')))) "
            "THEN RAISE EXCEPTION 'occurrence: transizione di stato non ammessa' USING ERRCODE = '23514'; END IF; "
            "NEW.version := OLD.version + 1;",
        ),
    ],
}


def _lit(testo: str) -> str:
    return "'" + testo.replace("'", "''") + "'"


def _sostituisci(funzione: str, coppie: list[tuple[str, str]], inverso: bool = False) -> None:
    for da, a in coppie:
        if inverso:
            da, a = a, da
        op.execute(
            f"""
            DO $$
            DECLARE v_def text; v_nuova text;
            BEGIN
                SELECT pg_get_functiondef('public.{funzione}()'::regprocedure) INTO v_def;
                v_nuova := replace(v_def, {_lit(da)}, {_lit(a)});
                IF v_nuova = v_def THEN
                    RAISE EXCEPTION 'migrazione 0047: testo atteso non trovato in {funzione}';
                END IF;
                EXECUTE v_nuova;
            END
            $$
            """
        )


def _rls(tabella: str) -> None:
    op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabella}_tenant ON {tabella} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )


def _fn(corpo: str) -> None:
    op.execute(corpo)


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION pianificazione_sola_aggiunta() RETURNS trigger LANGUAGE plpgsql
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
        CREATE FUNCTION pianificazione_senza_cancellazione() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION '%: nessuna cancellazione (%)', TG_TABLE_NAME, TG_OP USING ERRCODE = '55000';
        END
        $$
        """
    )

    # --- ampliamenti di 0046 ------------------------------------------------------------------------
    op.execute(
        "ALTER TABLE occurrence ADD CONSTRAINT occurrence_tenant_site_id_key UNIQUE (tenant_id, site_id, id)"
    )
    op.execute("ALTER TABLE occurrence DROP CONSTRAINT occurrence_planning_state_check")
    op.execute(
        "ALTER TABLE occurrence ADD CONSTRAINT occurrence_planning_state_check "
        "CHECK (planning_state IN ('da_pianificare', 'non_pianificabile', 'confermata'))"
    )
    op.execute("ALTER TABLE service_request DROP CONSTRAINT service_request_state_check")
    op.execute(
        "ALTER TABLE service_request ADD CONSTRAINT service_request_state_check "
        "CHECK (state IN ('bozza', 'da_pianificare', 'parzialmente_pianificata', 'pianificata'))"
    )
    op.execute("ALTER TABLE request_event DROP CONSTRAINT request_event_action_check")
    op.execute(
        "ALTER TABLE request_event ADD CONSTRAINT request_event_action_check CHECK (action IN "
        "('creata', 'priorita_modificata', 'scadenza_modificata', 'da_pianificare', 'visite_confermate'))"
    )
    for funzione, coppie in SOSTITUZIONI.items():
        _sostituisci(funzione, coppie)
    # un posto si aggiunge solo a un'occorrenza ancora da pianificare: una gia confermata (o non pianificabile) ha
    # i suoi posti fissati (CA-HUB-006: «ogni posto assegnato una volta»). La generazione delle occorrenze
    # (richieste.py) inserisce i posti nella stessa transazione dell'occorrenza, ancora da_pianificare.
    op.execute(
        """
        CREATE FUNCTION occurrence_role_slot_stato() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_stato text;
        BEGIN
            SELECT o.planning_state INTO v_stato FROM public.occurrence o
            WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.occurrence_id;
            IF v_stato IS DISTINCT FROM 'da_pianificare' THEN
                RAISE EXCEPTION 'occurrence_role_slot: i posti si aggiungono solo a un''occorrenza da_pianificare'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER occurrence_role_slot_stato BEFORE INSERT ON occurrence_role_slot "
        "FOR EACH ROW EXECUTE FUNCTION occurrence_role_slot_stato()"
    )
    op.execute("ALTER TABLE site ADD COLUMN coordinates point, ADD COLUMN coordinates_quality text")
    op.execute(
        f"""
        ALTER TABLE site
            ADD CONSTRAINT site_coordinate_coerenti CHECK ((coordinates IS NULL) = (coordinates_quality IS NULL)),
            ADD CONSTRAINT site_coordinate_valide CHECK (coordinates IS NULL OR (coordinates[0] BETWEEN -180 AND 180
                AND coordinates[1] BETWEEN -90 AND 90)),
            ADD CONSTRAINT site_qualita_coordinate CHECK (coordinates_quality IN ({QUALITA}))
        """
    )

    # --- schedule_revision -------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE schedule_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            revision_no integer NOT NULL CHECK (revision_no >= 1),
            cause text NOT NULL CHECK (cause IN ('conferma')),
            source_proposal_id uuid,
            approved_by uuid NOT NULL,
            approved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT schedule_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT schedule_revision_tenant_site_id_key UNIQUE (tenant_id, site_id, id),
            CONSTRAINT schedule_revision_numero_key UNIQUE (tenant_id, site_id, revision_no),
            CONSTRAINT schedule_revision_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT schedule_revision_approved_by_fk FOREIGN KEY (tenant_id, approved_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION schedule_revision_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_prec integer;
        BEGIN
            -- numero progressivo senza buchi per sede: il lock serializza chi inserisce nella stessa sede
            PERFORM pg_advisory_xact_lock(hashtextextended('hcm_revisione:' || NEW.tenant_id || ':' || NEW.site_id, 0));
            SELECT max(r.revision_no) INTO v_prec FROM public.schedule_revision r
            WHERE r.tenant_id = NEW.tenant_id AND r.site_id = NEW.site_id;
            NEW.revision_no := COALESCE(v_prec, 0) + 1;
            NEW.approved_at := clock_timestamp();  -- l'istante lo fissa il database
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER schedule_revision_invarianti BEFORE INSERT ON schedule_revision "
        "FOR EACH ROW EXECUTE FUNCTION schedule_revision_invarianti()"
    )

    # --- planning_scope_revision -------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE planning_scope_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            service_date date NOT NULL,
            change_counter bigint NOT NULL DEFAULT 1 CHECK (change_counter >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT planning_scope_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT planning_scope_revision_ambito_key UNIQUE (tenant_id, site_id, service_date),
            CONSTRAINT planning_scope_revision_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION planning_scope_revision_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                NEW.change_counter := 1;
                RETURN NEW;
            END IF;
            IF to_jsonb(NEW) - 'change_counter' - 'updated_at' IS DISTINCT FROM to_jsonb(OLD) - 'change_counter' - 'updated_at'
               OR NEW.change_counter IS DISTINCT FROM OLD.change_counter + 1 THEN
                RAISE EXCEPTION 'planning_scope_revision: il contatore cresce solo di 1 e nient''altro cambia'
                    USING ERRCODE = '23514';
            END IF;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER planning_scope_revision_invarianti BEFORE INSERT OR UPDATE ON planning_scope_revision "
        "FOR EACH ROW EXECUTE FUNCTION planning_scope_revision_invarianti()"
    )

    # --- visit (FK differite verso accordo e revisione corrente) -------------------------------------
    op.execute(
        """
        CREATE TABLE visit (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            occurrence_id uuid NOT NULL,
            lifecycle_state text NOT NULL DEFAULT 'confermata' CHECK (lifecycle_state IN ('confermata', 'annullata')),
            confirmed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            current_agreement_id uuid,
            current_schedule_revision_id uuid,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_tenant_site_id_key UNIQUE (tenant_id, site_id, id),
            CONSTRAINT visit_tenant_occurrence_key UNIQUE (tenant_id, id, occurrence_id),
            CONSTRAINT visit_occurrence_fk FOREIGN KEY (tenant_id, site_id, occurrence_id)
                REFERENCES occurrence (tenant_id, site_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX visit_una_confermata_key ON visit (tenant_id, occurrence_id) "
        "WHERE lifecycle_state = 'confermata'"
    )
    op.execute("CREATE INDEX visit_sede_idx ON visit (tenant_id, site_id, confirmed_at DESC, id)")
    op.execute(
        """
        CREATE FUNCTION visit_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.lifecycle_state <> 'confermata' THEN
                    RAISE EXCEPTION 'visit: una visita nasce confermata' USING ERRCODE = '23514';
                END IF;
                NEW.version := 1;
                NEW.confirmed_at := clock_timestamp();
                RETURN NEW;
            END IF;
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.site_id IS DISTINCT FROM OLD.site_id OR NEW.occurrence_id IS DISTINCT FROM OLD.occurrence_id
               OR NEW.lifecycle_state IS DISTINCT FROM OLD.lifecycle_state
               OR NEW.confirmed_at IS DISTINCT FROM OLD.confirmed_at THEN
                RAISE EXCEPTION 'visit: identificativo, sede, occorrenza, stato e conferma sono immutabili qui'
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
        "CREATE TRIGGER visit_invarianti BEFORE INSERT OR UPDATE ON visit "
        "FOR EACH ROW EXECUTE FUNCTION visit_invarianti()"
    )
    # La visita porta l'occorrenza a `confermata` e la richiesta allo stato derivato. SECURITY DEFINER: il
    # runtime non ha UPDATE su `occurrence`; la guardia `pg_trigger_depth() >= 2` dei trigger di 0046 fa si che
    # lo stato cambi SOLO da qui. Il contesto dell'azienda e della sede restano quelli del chiamante (RLS FORCE).
    op.execute(
        """
        CREATE FUNCTION visit_porta_occorrenza() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_req uuid; v_tot integer; v_conf integer; v_nuovo text;
        BEGIN
            UPDATE public.occurrence SET planning_state = 'confermata'
            WHERE tenant_id = NEW.tenant_id AND site_id = NEW.site_id AND id = NEW.occurrence_id
              AND planning_state IN ('da_pianificare', 'non_pianificabile')
            RETURNING request_id INTO v_req;
            IF v_req IS NULL THEN
                RAISE EXCEPTION 'visit: l''occorrenza non e da pianificare' USING ERRCODE = '23514';
            END IF;
            SELECT count(*), count(*) FILTER (WHERE planning_state = 'confermata') INTO v_tot, v_conf
            FROM public.occurrence WHERE tenant_id = NEW.tenant_id AND request_id = v_req;
            v_nuovo := CASE WHEN v_conf = v_tot THEN 'pianificata' ELSE 'parzialmente_pianificata' END;
            UPDATE public.service_request SET state = v_nuovo
            WHERE tenant_id = NEW.tenant_id AND id = v_req AND state IS DISTINCT FROM v_nuovo;
            RETURN NULL;
        END
        $$
        """
    )
    # funzione DEFINER: nessun EXECUTE a PUBLIC (come 0009); serve solo come trigger, che non lo richiede
    op.execute("REVOKE ALL ON FUNCTION visit_porta_occorrenza() FROM PUBLIC")
    op.execute(
        "CREATE TRIGGER visit_porta_occorrenza AFTER INSERT ON visit "
        "FOR EACH ROW EXECUTE FUNCTION visit_porta_occorrenza()"
    )

    # --- snapshot del domicilio, verifica, accordo -------------------------------------------------
    op.execute(
        f"""
        CREATE TABLE visit_address_snapshot (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            source_address_id uuid,
            street text NOT NULL CHECK (char_length(btrim(street)) BETWEEN 1 AND 120),
            civic text NOT NULL CHECK (char_length(btrim(civic)) BETWEEN 1 AND 20),
            city text NOT NULL CHECK (char_length(btrim(city)) BETWEEN 1 AND 80),
            postal_code text CHECK (postal_code ~ '{CAP}'),
            coordinates point,
            geocode_quality text CHECK (geocode_quality IN ({QUALITA})),
            contact_name text CHECK (char_length(btrim(contact_name)) BETWEEN 1 AND 100),
            contact_phone text CHECK (contact_phone ~ '{TELEFONO}'),
            floor text CHECK (char_length(btrim(floor)) BETWEEN 1 AND 20),
            lift boolean,
            parking text CHECK (char_length(btrim(parking)) BETWEEN 1 AND 100),
            intercom text CHECK (char_length(btrim(intercom)) BETWEEN 1 AND 50),
            access_notes text CHECK (char_length(access_notes) BETWEEN 1 AND 500),
            captured_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_address_snapshot_coordinate_coerenti
                CHECK ((coordinates IS NULL) = (geocode_quality IS NULL)),
            CONSTRAINT visit_address_snapshot_coordinate_valide
                CHECK (coordinates IS NULL OR (coordinates[0] BETWEEN -180 AND 180
                                               AND coordinates[1] BETWEEN -90 AND 90)),
            CONSTRAINT visit_address_snapshot_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_address_snapshot_tenant_site_id_key UNIQUE (tenant_id, site_id, id),
            CONSTRAINT visit_address_snapshot_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT visit_address_snapshot_source_fk FOREIGN KEY (tenant_id, source_address_id)
                REFERENCES patient_address (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION visit_address_snapshot_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            NEW.captured_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER visit_address_snapshot_invarianti BEFORE INSERT ON visit_address_snapshot "
        "FOR EACH ROW EXECUTE FUNCTION visit_address_snapshot_invarianti()"
    )
    op.execute(
        """
        CREATE TABLE appointment_change_verification (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            channel text NOT NULL CHECK (channel IN ('telefono', 'di_persona', 'altro')),
            outcome text NOT NULL CHECK (outcome IN ('accettato')),
            declared_at timestamptz NOT NULL,
            patient_contact_verified_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT appointment_change_verification_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT appointment_change_verification_visit_key UNIQUE (tenant_id, visit_id, id),
            CONSTRAINT appointment_change_verification_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id)
                REFERENCES visit (tenant_id, site_id, id) DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT appointment_change_verification_by_fk FOREIGN KEY (tenant_id, patient_contact_verified_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION appointment_change_verification_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            -- valori PROVVISORI (DEC-98 p.10): al piu 5 minuti nel futuro e 72 ore nel passato
            IF NEW.declared_at > clock_timestamp() + interval '5 minutes'
               OR NEW.declared_at < clock_timestamp() - interval '72 hours' THEN
                RAISE EXCEPTION 'appointment_change_verification: istante dichiarato fuori dalla finestra'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER appointment_change_verification_invarianti BEFORE INSERT ON appointment_change_verification "
        "FOR EACH ROW EXECUTE FUNCTION appointment_change_verification_invarianti()"
    )
    op.execute(
        """
        CREATE TABLE visit_agreement_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            revision_no integer NOT NULL CHECK (revision_no >= 1),
            agreed_start timestamptz NOT NULL,
            duration_s integer NOT NULL CHECK (duration_s BETWEEN 1 AND 86400),
            service_revision_id uuid NOT NULL,
            address_snapshot_id uuid NOT NULL,
            patient_verification_id uuid NOT NULL,
            confirmed_by uuid NOT NULL,
            confirmed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_agreement_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_agreement_revision_visit_key UNIQUE (tenant_id, visit_id, id),
            CONSTRAINT visit_agreement_revision_numero_key UNIQUE (tenant_id, visit_id, revision_no),
            CONSTRAINT visit_agreement_revision_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id)
                REFERENCES visit (tenant_id, site_id, id) DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT visit_agreement_revision_service_fk FOREIGN KEY (tenant_id, service_revision_id)
                REFERENCES service_revision (tenant_id, id),
            CONSTRAINT visit_agreement_revision_snapshot_key UNIQUE (tenant_id, address_snapshot_id),
            CONSTRAINT visit_agreement_revision_snapshot_fk FOREIGN KEY (tenant_id, site_id, address_snapshot_id)
                REFERENCES visit_address_snapshot (tenant_id, site_id, id),
            CONSTRAINT visit_agreement_revision_verification_fk FOREIGN KEY (tenant_id, visit_id, patient_verification_id)
                REFERENCES appointment_change_verification (tenant_id, visit_id, id),
            CONSTRAINT visit_agreement_revision_confirmed_by_fk FOREIGN KEY (tenant_id, confirmed_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION visit_agreement_revision_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_prec integer;
        BEGIN
            SELECT max(r.revision_no) INTO v_prec FROM public.visit_agreement_revision r
            WHERE r.tenant_id = NEW.tenant_id AND r.visit_id = NEW.visit_id;
            IF NEW.revision_no IS DISTINCT FROM COALESCE(v_prec, 0) + 1 THEN
                RAISE EXCEPTION 'visit_agreement_revision: la revisione deve seguire la precedente senza buchi'
                    USING ERRCODE = '23514';
            END IF;
            NEW.confirmed_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER visit_agreement_revision_invarianti BEFORE INSERT ON visit_agreement_revision "
        "FOR EACH ROW EXECUTE FUNCTION visit_agreement_revision_invarianti()"
    )
    op.execute(
        "ALTER TABLE visit ADD CONSTRAINT visit_agreement_fk FOREIGN KEY (tenant_id, id, current_agreement_id) "
        "REFERENCES visit_agreement_revision (tenant_id, visit_id, id) DEFERRABLE INITIALLY DEFERRED"
    )

    # --- percorsi ----------------------------------------------------------------------------------
    op.execute(
        """
        CREATE TABLE route_block (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            schedule_revision_id uuid NOT NULL,
            vehicle_id uuid NOT NULL,
            planned_departure timestamptz NOT NULL,
            planned_return timestamptz NOT NULL,
            start_anchor_kind text NOT NULL CHECK (start_anchor_kind IN ('sede')),
            end_anchor_kind text NOT NULL CHECK (end_anchor_kind IN ('sede')),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT route_block_periodo CHECK (planned_departure < planned_return),
            CONSTRAINT route_block_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT route_block_tenant_site_id_key UNIQUE (tenant_id, site_id, id),
            CONSTRAINT route_block_tenant_vehicle_key UNIQUE (tenant_id, id, vehicle_id),
            CONSTRAINT route_block_tenant_revision_key UNIQUE (tenant_id, id, schedule_revision_id),
            CONSTRAINT route_block_revision_fk FOREIGN KEY (tenant_id, site_id, schedule_revision_id)
                REFERENCES schedule_revision (tenant_id, site_id, id),
            CONSTRAINT route_block_vehicle_fk FOREIGN KEY (tenant_id, site_id, vehicle_id)
                REFERENCES vehicle (tenant_id, site_id, id)
        )
        """
    )
    op.execute("CREATE INDEX route_block_revisione_idx ON route_block (tenant_id, schedule_revision_id)")
    op.execute(
        """
        CREATE TABLE route_block_member (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            route_block_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            member_role text NOT NULL CHECK (member_role IN ('conducente', 'passeggero')),
            CONSTRAINT route_block_member_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT route_block_member_operatore_key UNIQUE (tenant_id, route_block_id, operator_id),
            CONSTRAINT route_block_member_block_fk FOREIGN KEY (tenant_id, site_id, route_block_id)
                REFERENCES route_block (tenant_id, site_id, id),
            CONSTRAINT route_block_member_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX route_block_member_un_conducente_key ON route_block_member (tenant_id, route_block_id) "
        "WHERE member_role = 'conducente'"
    )
    op.execute(
        """
        CREATE TABLE visit_schedule_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            schedule_revision_id uuid NOT NULL,
            agreement_revision_id uuid NOT NULL,
            state text NOT NULL DEFAULT 'corrente' CHECK (state IN ('corrente', 'superata')),
            feasibility_at_commit text NOT NULL CHECK (feasibility_at_commit IN ('fattibile', 'non_fattibile', 'da_verificare')),
            supersedes_id uuid,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_schedule_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_schedule_revision_visit_key UNIQUE (tenant_id, visit_id, id),
            CONSTRAINT visit_schedule_revision_tenant_site_id_key UNIQUE (tenant_id, site_id, id),
            CONSTRAINT visit_schedule_revision_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id)
                REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT visit_schedule_revision_revision_fk FOREIGN KEY (tenant_id, site_id, schedule_revision_id)
                REFERENCES schedule_revision (tenant_id, site_id, id),
            CONSTRAINT visit_schedule_revision_agreement_fk FOREIGN KEY (tenant_id, visit_id, agreement_revision_id)
                REFERENCES visit_agreement_revision (tenant_id, visit_id, id) DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT visit_schedule_revision_supersedes_fk FOREIGN KEY (tenant_id, visit_id, supersedes_id)
                REFERENCES visit_schedule_revision (tenant_id, visit_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX visit_schedule_revision_una_corrente_key ON visit_schedule_revision (tenant_id, visit_id) "
        "WHERE state = 'corrente'"
    )
    op.execute(
        """
        CREATE FUNCTION visit_schedule_revision_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'corrente' THEN
                    RAISE EXCEPTION 'visit_schedule_revision: una revisione nasce corrente' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.state = 'corrente' AND NEW.state = 'superata'
               AND to_jsonb(NEW) - 'state' IS NOT DISTINCT FROM to_jsonb(OLD) - 'state' THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'visit_schedule_revision: ammesso solo il passaggio da corrente a superata'
                USING ERRCODE = '23514';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER visit_schedule_revision_invarianti BEFORE INSERT OR UPDATE ON visit_schedule_revision "
        "FOR EACH ROW EXECUTE FUNCTION visit_schedule_revision_invarianti()"
    )
    op.execute(
        "ALTER TABLE visit ADD CONSTRAINT visit_schedule_revision_fk FOREIGN KEY (tenant_id, id, current_schedule_revision_id) "
        "REFERENCES visit_schedule_revision (tenant_id, visit_id, id) DEFERRABLE INITIALLY DEFERRED"
    )
    op.execute(
        """
        CREATE TABLE route_stop (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            route_block_id uuid NOT NULL,
            stop_order smallint NOT NULL CHECK (stop_order >= 1),
            kind text NOT NULL CHECK (kind IN ('sede', 'visita')),
            visit_schedule_revision_id uuid,
            planned_arrival timestamptz NOT NULL,
            planned_start timestamptz,
            planned_departure timestamptz,
            CONSTRAINT route_stop_visita_coerente CHECK ((kind = 'visita') = (visit_schedule_revision_id IS NOT NULL)),
            CONSTRAINT route_stop_cronologia CHECK (
                (planned_start IS NULL OR planned_start >= planned_arrival)
                AND (planned_departure IS NULL OR planned_departure >= COALESCE(planned_start, planned_arrival))
            ),
            CONSTRAINT route_stop_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT route_stop_tenant_block_id_key UNIQUE (tenant_id, route_block_id, id),
            CONSTRAINT route_stop_ordine_key UNIQUE (tenant_id, route_block_id, stop_order),
            CONSTRAINT route_stop_block_fk FOREIGN KEY (tenant_id, site_id, route_block_id)
                REFERENCES route_block (tenant_id, site_id, id),
            CONSTRAINT route_stop_visit_revision_fk FOREIGN KEY (tenant_id, site_id, visit_schedule_revision_id)
                REFERENCES visit_schedule_revision (tenant_id, site_id, id) DEFERRABLE INITIALLY DEFERRED
        )
        """
    )
    op.execute(
        """
        CREATE TABLE route_leg (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            route_block_id uuid NOT NULL,
            from_stop_id uuid NOT NULL,
            to_stop_id uuid NOT NULL,
            planned_departure timestamptz NOT NULL,
            planned_arrival timestamptz NOT NULL,
            planned_distance_m integer CHECK (planned_distance_m >= 0),
            nominal_travel_s integer NOT NULL CHECK (nominal_travel_s >= 0),
            buffer_s integer NOT NULL CHECK (buffer_s >= 0),
            travel_source text NOT NULL CHECK (travel_source IN ('matrice_finta')),
            CONSTRAINT route_leg_stop_distinti CHECK (from_stop_id <> to_stop_id),
            CONSTRAINT route_leg_periodo CHECK (planned_arrival >= planned_departure),
            CONSTRAINT route_leg_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT route_leg_coppia_key UNIQUE (tenant_id, route_block_id, from_stop_id, to_stop_id),
            CONSTRAINT route_leg_block_fk FOREIGN KEY (tenant_id, site_id, route_block_id)
                REFERENCES route_block (tenant_id, site_id, id),
            CONSTRAINT route_leg_from_fk FOREIGN KEY (tenant_id, route_block_id, from_stop_id)
                REFERENCES route_stop (tenant_id, route_block_id, id),
            CONSTRAINT route_leg_to_fk FOREIGN KEY (tenant_id, route_block_id, to_stop_id)
                REFERENCES route_stop (tenant_id, route_block_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE visit_role_assignment (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            visit_schedule_revision_id uuid NOT NULL,
            occurrence_id uuid NOT NULL,
            occurrence_role_slot_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            route_block_id uuid NOT NULL,
            CONSTRAINT visit_role_assignment_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_role_assignment_posto_key UNIQUE (tenant_id, visit_schedule_revision_id, occurrence_role_slot_id),
            CONSTRAINT visit_role_assignment_operatore_key UNIQUE (tenant_id, visit_schedule_revision_id, operator_id),
            CONSTRAINT visit_role_assignment_revision_fk FOREIGN KEY (tenant_id, visit_id, visit_schedule_revision_id)
                REFERENCES visit_schedule_revision (tenant_id, visit_id, id),
            CONSTRAINT visit_role_assignment_visit_fk FOREIGN KEY (tenant_id, visit_id, occurrence_id)
                REFERENCES visit (tenant_id, id, occurrence_id) DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT visit_role_assignment_slot_fk FOREIGN KEY (tenant_id, occurrence_id, occurrence_role_slot_id)
                REFERENCES occurrence_role_slot (tenant_id, occurrence_id, id),
            CONSTRAINT visit_role_assignment_member_fk FOREIGN KEY (tenant_id, route_block_id, operator_id)
                REFERENCES route_block_member (tenant_id, route_block_id, operator_id),
            CONSTRAINT visit_role_assignment_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT visit_role_assignment_visit_site_fk FOREIGN KEY (tenant_id, site_id, visit_id)
                REFERENCES visit (tenant_id, site_id, id) DEFERRABLE INITIALLY DEFERRED,
            CONSTRAINT visit_role_assignment_block_site_fk FOREIGN KEY (tenant_id, site_id, route_block_id)
                REFERENCES route_block (tenant_id, site_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX visit_role_assignment_blocco_idx ON visit_role_assignment (tenant_id, route_block_id)"
    )
    op.execute(
        "CREATE INDEX visit_role_assignment_operatore_idx ON visit_role_assignment (tenant_id, operator_id)"
    )

    # --- proposte ----------------------------------------------------------------------------------
    op.execute(
        f"""
        CREATE TABLE optimization_run (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            request_id uuid NOT NULL,
            run_kind text NOT NULL CHECK (run_kind IN ('slot_singolo', 'slot_serie')),
            reference_at timestamptz NOT NULL,
            input_digest text NOT NULL CHECK (input_digest ~ {HEX64}),
            algorithm_version text NOT NULL CHECK (char_length(algorithm_version) BETWEEN 1 AND 40),
            result_class text NOT NULL CHECK (result_class IN ({CLASSI})),
            diagnostic_codes text[] NOT NULL DEFAULT '{{}}',
            started_at timestamptz NOT NULL,
            finished_at timestamptz NOT NULL,
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT optimization_run_periodo CHECK (finished_at >= started_at),
            CONSTRAINT optimization_run_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT optimization_run_tenant_site_id_key UNIQUE (tenant_id, site_id, id),
            CONSTRAINT optimization_run_request_fk FOREIGN KEY (tenant_id, site_id, request_id)
                REFERENCES service_request (tenant_id, site_id, id),
            CONSTRAINT optimization_run_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE planning_proposal (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            run_id uuid NOT NULL,
            rank integer NOT NULL CHECK (rank >= 1),
            kind text NOT NULL CHECK (kind IN ('slot', 'serie')),
            feasibility_result text NOT NULL CHECK (feasibility_result IN ('fattibile')),
            metric_l integer NOT NULL CHECK (metric_l >= 0),
            expires_at timestamptz NOT NULL,
            state text NOT NULL DEFAULT 'disponibile' CHECK (state IN ('disponibile', 'confermata', 'superata')),
            digest text NOT NULL CHECK (digest ~ {HEX64}),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT planning_proposal_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT planning_proposal_tenant_site_id_key UNIQUE (tenant_id, site_id, id),
            CONSTRAINT planning_proposal_ordine_key UNIQUE (tenant_id, run_id, rank),
            CONSTRAINT planning_proposal_run_fk FOREIGN KEY (tenant_id, site_id, run_id)
                REFERENCES optimization_run (tenant_id, site_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION planning_proposal_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'disponibile' THEN
                    RAISE EXCEPTION 'planning_proposal: una proposta nasce disponibile' USING ERRCODE = '23514';
                END IF;
                NEW.version := 1;
                RETURN NEW;
            END IF;
            IF OLD.state = 'disponibile' AND NEW.state IN ('confermata', 'superata')
               AND to_jsonb(NEW) - 'state' - 'version' - 'updated_at' IS NOT DISTINCT FROM to_jsonb(OLD) - 'state' - 'version' - 'updated_at' THEN
                NEW.version := OLD.version + 1;
                NEW.updated_at := clock_timestamp();
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'planning_proposal: lo stato passa solo da disponibile a confermata o superata'
                USING ERRCODE = '23514';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER planning_proposal_invarianti BEFORE INSERT OR UPDATE ON planning_proposal "
        "FOR EACH ROW EXECUTE FUNCTION planning_proposal_invarianti()"
    )
    op.execute(
        "ALTER TABLE schedule_revision ADD CONSTRAINT schedule_revision_proposal_fk "
        "FOREIGN KEY (tenant_id, site_id, source_proposal_id) REFERENCES planning_proposal (tenant_id, site_id, id)"
    )
    op.execute(
        """
        CREATE TABLE proposal_change (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            proposal_id uuid NOT NULL,
            occurrence_id uuid NOT NULL,
            proposed_start timestamptz NOT NULL,
            duration_s integer NOT NULL CHECK (duration_s BETWEEN 1 AND 86400),
            vehicle_id uuid NOT NULL,
            planned_departure timestamptz NOT NULL,
            planned_return timestamptz NOT NULL,
            schema_version smallint NOT NULL DEFAULT 1 CHECK (schema_version >= 1),
            CONSTRAINT proposal_change_periodo CHECK (planned_departure < proposed_start AND proposed_start < planned_return),
            CONSTRAINT proposal_change_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT proposal_change_occorrenza_key UNIQUE (tenant_id, proposal_id, occurrence_id),
            CONSTRAINT proposal_change_tenant_occurrence_key UNIQUE (tenant_id, id, occurrence_id),
            CONSTRAINT proposal_change_proposal_fk FOREIGN KEY (tenant_id, site_id, proposal_id)
                REFERENCES planning_proposal (tenant_id, site_id, id),
            CONSTRAINT proposal_change_occurrence_fk FOREIGN KEY (tenant_id, site_id, occurrence_id)
                REFERENCES occurrence (tenant_id, site_id, id),
            CONSTRAINT proposal_change_vehicle_fk FOREIGN KEY (tenant_id, site_id, vehicle_id)
                REFERENCES vehicle (tenant_id, site_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE proposal_change_assignment (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            change_id uuid NOT NULL,
            occurrence_id uuid NOT NULL,
            occurrence_role_slot_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            member_role text NOT NULL CHECK (member_role IN ('conducente', 'passeggero')),
            CONSTRAINT proposal_change_assignment_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT proposal_change_assignment_posto_key UNIQUE (tenant_id, change_id, occurrence_role_slot_id),
            CONSTRAINT proposal_change_assignment_operatore_key UNIQUE (tenant_id, change_id, operator_id),
            CONSTRAINT proposal_change_assignment_change_fk FOREIGN KEY (tenant_id, change_id, occurrence_id)
                REFERENCES proposal_change (tenant_id, id, occurrence_id),
            CONSTRAINT proposal_change_assignment_slot_fk FOREIGN KEY (tenant_id, occurrence_id, occurrence_role_slot_id)
                REFERENCES occurrence_role_slot (tenant_id, occurrence_id, id),
            CONSTRAINT proposal_change_assignment_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE proposal_scope (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            proposal_id uuid NOT NULL,
            service_date date NOT NULL,
            observed_change_counter bigint NOT NULL CHECK (observed_change_counter >= 1),
            CONSTRAINT proposal_scope_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT proposal_scope_giorno_key UNIQUE (tenant_id, proposal_id, service_date),
            CONSTRAINT proposal_scope_proposal_fk FOREIGN KEY (tenant_id, site_id, proposal_id)
                REFERENCES planning_proposal (tenant_id, site_id, id),
            CONSTRAINT proposal_scope_ambito_fk FOREIGN KEY (tenant_id, site_id, service_date)
                REFERENCES planning_scope_revision (tenant_id, site_id, service_date)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE proposal_acceptance (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            proposal_id uuid NOT NULL,
            approver uuid NOT NULL,
            account_id uuid NOT NULL,
            idempotency_key uuid NOT NULL,
            body_hash text NOT NULL CHECK (body_hash ~ {HEX64}),
            verified_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            committed_schedule_revision_id uuid NOT NULL,
            result text NOT NULL DEFAULT 'confermata' CHECK (result IN ('confermata')),
            revalidated boolean NOT NULL DEFAULT false,
            CONSTRAINT proposal_acceptance_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT proposal_acceptance_chiave_key UNIQUE (tenant_id, account_id, idempotency_key),
            CONSTRAINT proposal_acceptance_proposta_key UNIQUE (tenant_id, proposal_id),
            CONSTRAINT proposal_acceptance_proposal_fk FOREIGN KEY (tenant_id, site_id, proposal_id)
                REFERENCES planning_proposal (tenant_id, site_id, id),
            CONSTRAINT proposal_acceptance_revision_fk FOREIGN KEY (tenant_id, site_id, committed_schedule_revision_id)
                REFERENCES schedule_revision (tenant_id, site_id, id),
            CONSTRAINT proposal_acceptance_approver_fk FOREIGN KEY (tenant_id, approver)
                REFERENCES account (tenant_id, id),
            CONSTRAINT proposal_acceptance_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION proposal_acceptance_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            NEW.verified_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER proposal_acceptance_invarianti BEFORE INSERT ON proposal_acceptance "
        "FOR EACH ROW EXECUTE FUNCTION proposal_acceptance_invarianti()"
    )
    op.execute("CREATE INDEX planning_proposal_corse_idx ON planning_proposal (tenant_id, run_id, rank)")

    # --- sola aggiunta, senza cancellazione, RLS, privilegi ---------------------------------------
    for tabella in SOLA_AGGIUNTA:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_change BEFORE UPDATE OR DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION pianificazione_sola_aggiunta()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION pianificazione_sola_aggiunta()"
        )
    for tabella in SENZA_CANCELLAZIONE:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_delete BEFORE DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION pianificazione_senza_cancellazione()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION pianificazione_senza_cancellazione()"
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
    for tabella, colonne in UPDATE.items():
        op.execute(f"GRANT UPDATE ({colonne}) ON {tabella} TO hcm_runtime")

    # --- vincolo differito «visita completa» (CA-HUB-006) ---------------------------------------------
    op.execute(
        """
        CREATE FUNCTION visita_completa_verifica(p_tenant uuid, p_occ uuid) RETURNS void LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE
            v_stato text; v_n integer; v_visit uuid; v_agr uuid; v_rev uuid; v_sr uuid; v_slots integer; v_ass integer;
        BEGIN
            -- La verifica gira come invoker sotto RLS: con un contesto diverso o vuoto non vedrebbe nessuna riga e
            -- passerebbe in silenzio. Il contesto al commit deve essere quello dell'azienda verificata.
            IF p_occ IS NULL OR NULLIF(current_setting('hcm.tenant_id', true), '')::uuid IS DISTINCT FROM p_tenant THEN
                RAISE EXCEPTION 'visita incompleta: contesto dell''azienda assente o cambiato prima del commit'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            SELECT o.planning_state INTO v_stato FROM public.occurrence o WHERE o.tenant_id = p_tenant AND o.id = p_occ;
            SELECT count(*) INTO v_n FROM public.visit v
            WHERE v.tenant_id = p_tenant AND v.occurrence_id = p_occ AND v.lifecycle_state = 'confermata';
            IF v_stato IS DISTINCT FROM 'confermata' THEN
                IF v_n > 0 THEN
                    RAISE EXCEPTION 'visita incompleta: una visita confermata richiede un''occorrenza confermata'
                        USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
                END IF;
                RETURN;
            END IF;
            IF v_n <> 1 THEN
                RAISE EXCEPTION 'visita incompleta: un''occorrenza confermata ha una e una sola visita confermata'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            SELECT v.id, v.current_agreement_id, v.current_schedule_revision_id INTO v_visit, v_agr, v_rev
            FROM public.visit v WHERE v.tenant_id = p_tenant AND v.occurrence_id = p_occ AND v.lifecycle_state = 'confermata';
            IF v_agr IS NULL OR v_rev IS NULL THEN
                RAISE EXCEPTION 'visita incompleta: accordo e revisione corrente obbligatori'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            SELECT r.schedule_revision_id INTO v_sr FROM public.visit_schedule_revision r
            WHERE r.tenant_id = p_tenant AND r.id = v_rev AND r.visit_id = v_visit AND r.state = 'corrente'
              AND r.agreement_revision_id = v_agr;
            IF v_sr IS NULL THEN
                RAISE EXCEPTION 'visita incompleta: la revisione corrente non e coerente con l''accordo'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            SELECT count(*) INTO v_slots FROM public.occurrence_role_slot s WHERE s.tenant_id = p_tenant AND s.occurrence_id = p_occ;
            SELECT count(*) INTO v_ass FROM public.visit_role_assignment a
            WHERE a.tenant_id = p_tenant AND a.visit_schedule_revision_id = v_rev;
            IF v_slots < 1 OR v_ass <> v_slots THEN
                RAISE EXCEPTION 'visita incompleta: ogni posto va assegnato una volta (posti %, assegnazioni %)', v_slots, v_ass
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            -- accordo: prestazione dell'occorrenza e domicilio del paziente della richiesta
            IF EXISTS (
                SELECT 1 FROM public.visit_agreement_revision g
                JOIN public.occurrence o ON o.tenant_id = g.tenant_id AND o.id = p_occ
                JOIN public.request_line l ON l.tenant_id = o.tenant_id AND l.request_id = o.request_id AND l.id = o.request_line_id
                WHERE g.tenant_id = p_tenant AND g.visit_id = v_visit AND g.service_revision_id IS DISTINCT FROM l.service_revision_id
            ) THEN
                RAISE EXCEPTION 'visita incompleta: l''accordo cita una prestazione diversa da quella dell''occorrenza'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            IF EXISTS (
                SELECT 1 FROM public.visit_agreement_revision g
                JOIN public.visit_address_snapshot sn ON sn.tenant_id = g.tenant_id AND sn.id = g.address_snapshot_id
                JOIN public.occurrence o ON o.tenant_id = g.tenant_id AND o.id = p_occ
                JOIN public.service_request r ON r.tenant_id = o.tenant_id AND r.id = o.request_id
                LEFT JOIN public.patient_address pa ON pa.tenant_id = sn.tenant_id AND pa.id = sn.source_address_id
                WHERE g.tenant_id = p_tenant AND g.visit_id = v_visit AND pa.patient_id IS DISTINCT FROM r.patient_id
            ) THEN
                RAISE EXCEPTION 'visita incompleta: lo snapshot del domicilio non deriva da un indirizzo del paziente della richiesta'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            -- fermate: ogni fermata della revisione corrente sta in un blocco della stessa revisione di calendario
            -- e ogni blocco degli assegnati ha la fermata della visita
            IF EXISTS (
                SELECT 1 FROM public.route_stop st
                JOIN public.route_block b ON b.tenant_id = st.tenant_id AND b.id = st.route_block_id
                WHERE st.tenant_id = p_tenant AND st.visit_schedule_revision_id = v_rev AND b.schedule_revision_id <> v_sr
            ) OR EXISTS (
                SELECT 1 FROM public.visit_role_assignment a
                WHERE a.tenant_id = p_tenant AND a.visit_schedule_revision_id = v_rev
                  AND NOT EXISTS (SELECT 1 FROM public.route_stop st WHERE st.tenant_id = a.tenant_id
                                  AND st.route_block_id = a.route_block_id AND st.visit_schedule_revision_id = v_rev)
            ) THEN
                RAISE EXCEPTION 'visita incompleta: fermata mancante o in un blocco di un''altra revisione di calendario'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            -- blocchi: della stessa revisione, un conducente; ogni membro e il veicolo hanno un'occupazione attiva
            -- di quella revisione e di quel blocco, il cui intervallo contiene [partenza, rientro)
            IF EXISTS (
                SELECT 1 FROM public.visit_role_assignment a
                JOIN public.route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id
                WHERE a.tenant_id = p_tenant AND a.visit_schedule_revision_id = v_rev
                  AND (b.schedule_revision_id <> v_sr
                       OR NOT EXISTS (SELECT 1 FROM public.route_block_member m WHERE m.tenant_id = b.tenant_id
                                      AND m.route_block_id = b.id AND m.member_role = 'conducente')
                       OR NOT EXISTS (SELECT 1 FROM public.vehicle_commitment c WHERE c.tenant_id = b.tenant_id
                                      AND c.route_block_id = b.id AND c.vehicle_id = b.vehicle_id AND c.active
                                      AND c.source_schedule_revision_id = b.schedule_revision_id
                                      AND c.occupied_range @> tstzrange(b.planned_departure, b.planned_return, '[)')))
            ) THEN
                RAISE EXCEPTION 'visita incompleta: blocco senza conducente, senza veicolo occupato per tutto il percorso o di un''altra revisione'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            IF EXISTS (
                SELECT 1 FROM public.visit_role_assignment a
                JOIN public.route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id
                JOIN public.route_block_member m ON m.tenant_id = b.tenant_id AND m.route_block_id = b.id
                WHERE a.tenant_id = p_tenant AND a.visit_schedule_revision_id = v_rev
                  AND NOT EXISTS (SELECT 1 FROM public.operator_commitment c WHERE c.tenant_id = m.tenant_id
                                  AND c.route_block_id = m.route_block_id AND c.operator_id = m.operator_id
                                  AND c.active AND c.source_schedule_revision_id = b.schedule_revision_id
                                  AND c.occupied_range @> tstzrange(b.planned_departure, b.planned_return, '[)'))
            ) THEN
                RAISE EXCEPTION 'visita incompleta: un membro del blocco (conducente incluso) senza occupazione attiva per tutto il percorso'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION visita_completa_trigger() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_occ uuid;
        BEGIN
            -- contesto dell'azienda cambiato o svuotato prima del commit: sotto RLS nessuna riga sarebbe visibile
            IF NULLIF(current_setting('hcm.tenant_id', true), '')::uuid IS DISTINCT FROM NEW.tenant_id THEN
                RAISE EXCEPTION 'visita incompleta: contesto dell''azienda assente o cambiato prima del commit'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            IF TG_TABLE_NAME = 'occurrence' THEN
                v_occ := NEW.id;
            ELSIF TG_TABLE_NAME = 'visit' THEN
                v_occ := NEW.occurrence_id;
            ELSIF TG_TABLE_NAME IN ('visit_schedule_revision', 'visit_agreement_revision') THEN
                SELECT v.occurrence_id INTO v_occ FROM public.visit v WHERE v.tenant_id = NEW.tenant_id AND v.id = NEW.visit_id;
            ELSIF TG_TABLE_NAME = 'route_stop' THEN
                SELECT v.occurrence_id INTO v_occ FROM public.visit_schedule_revision r
                JOIN public.visit v ON v.tenant_id = r.tenant_id AND v.id = r.visit_id
                WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.visit_schedule_revision_id;
            ELSIF TG_TABLE_NAME = 'visit_role_assignment' THEN
                v_occ := NEW.occurrence_id;
            ELSE  -- occupazioni di un blocco disattivate
                FOR v_occ IN SELECT DISTINCT a.occurrence_id FROM public.visit_role_assignment a
                             WHERE a.tenant_id = NEW.tenant_id AND a.route_block_id = NEW.route_block_id LOOP
                    PERFORM public.visita_completa_verifica(NEW.tenant_id, v_occ);
                END LOOP;
                RETURN NULL;
            END IF;
            IF v_occ IS NULL THEN  -- riga non risolvibile: mai un via libera silenzioso
                RAISE EXCEPTION 'visita incompleta: occorrenza della visita non trovata'
                    USING ERRCODE = '23514', CONSTRAINT = 'visita_completa';
            END IF;
            PERFORM public.visita_completa_verifica(NEW.tenant_id, v_occ);
            RETURN NULL;
        END
        $$
        """
    )
    for tabella, eventi, quando in (
        ("occurrence", "UPDATE OF planning_state", ""),
        ("visit", "INSERT OR UPDATE", ""),
        ("visit_schedule_revision", "INSERT OR UPDATE", ""),
        ("visit_agreement_revision", "INSERT", ""),
        ("route_stop", "INSERT", "WHEN (NEW.visit_schedule_revision_id IS NOT NULL) "),
        ("visit_role_assignment", "INSERT", ""),
        (
            "operator_commitment",
            "UPDATE OF active",
            "WHEN (NEW.route_block_id IS NOT NULL AND NOT NEW.active) ",
        ),
        (
            "vehicle_commitment",
            "UPDATE OF active",
            "WHEN (NEW.route_block_id IS NOT NULL AND NOT NEW.active) ",
        ),
    ):
        op.execute(
            f"CREATE CONSTRAINT TRIGGER {tabella}_visita_completa AFTER {eventi} ON {tabella} "
            f"DEFERRABLE INITIALLY DEFERRED FOR EACH ROW {quando}EXECUTE FUNCTION visita_completa_trigger()"
        )


def downgrade() -> None:
    # Fail closed: visite, accordi, percorsi, proposte e ricevute sono dati dell'azienda. Con FORCE RLS anche il
    # proprietario vede solo l'azienda del contesto: si esamina ogni azienda.
    for tabella in (*TABELLE, "occurrence", "service_request", "request_event", "site"):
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
                    + (SELECT count(*) FROM public.occurrence WHERE planning_state <> 'da_pianificare')
                    + (SELECT count(*) FROM public.service_request WHERE state NOT IN ('bozza', 'da_pianificare'))
                    + (SELECT count(*) FROM public.request_event WHERE action = 'visite_confermate')
                    + (SELECT count(*) FROM public.site WHERE coordinates IS NOT NULL);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0047 rifiutato: esistono % righe di visite, accordi, percorsi, proposte, '
                    'stati di pianificazione o coordinate di sede; sono dati dell''azienda e non si cancellano. '
                    'Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    for tabella in (
        "occurrence",
        "visit",
        "visit_schedule_revision",
        "visit_agreement_revision",
        "route_stop",
        "visit_role_assignment",
        "operator_commitment",
        "vehicle_commitment",
    ):
        op.execute(f"DROP TRIGGER {tabella}_visita_completa ON {tabella}")
    op.execute("DROP TRIGGER occurrence_role_slot_stato ON occurrence_role_slot")
    op.execute("DROP FUNCTION occurrence_role_slot_stato()")
    op.execute("DROP FUNCTION visita_completa_trigger()")
    op.execute("DROP FUNCTION visita_completa_verifica(uuid, uuid)")
    # legami circolari e verso le tabelle che si tolgono
    op.execute("ALTER TABLE schedule_revision DROP CONSTRAINT schedule_revision_proposal_fk")
    op.execute("ALTER TABLE visit DROP CONSTRAINT visit_agreement_fk")
    op.execute("ALTER TABLE visit DROP CONSTRAINT visit_schedule_revision_fk")
    op.execute("DROP TRIGGER visit_porta_occorrenza ON visit")
    for tabella in reversed(TABELLE):
        op.execute(f"DROP TABLE {tabella}")
    for funzione in (
        "proposal_acceptance_invarianti",
        "planning_proposal_invarianti",
        "visit_schedule_revision_invarianti",
        "visit_agreement_revision_invarianti",
        "appointment_change_verification_invarianti",
        "visit_address_snapshot_invarianti",
        "visit_porta_occorrenza",
        "visit_invarianti",
        "planning_scope_revision_invarianti",
        "schedule_revision_invarianti",
        "pianificazione_senza_cancellazione",
        "pianificazione_sola_aggiunta",
    ):
        op.execute(f"DROP FUNCTION {funzione}()")
    # ripristino di 0046
    for funzione, coppie in SOSTITUZIONI.items():
        _sostituisci(funzione, coppie, inverso=True)
    op.execute("ALTER TABLE request_event DROP CONSTRAINT request_event_action_check")
    op.execute(
        "ALTER TABLE request_event ADD CONSTRAINT request_event_action_check CHECK (action IN "
        "('creata', 'priorita_modificata', 'scadenza_modificata', 'da_pianificare'))"
    )
    op.execute("ALTER TABLE service_request DROP CONSTRAINT service_request_state_check")
    op.execute(
        "ALTER TABLE service_request ADD CONSTRAINT service_request_state_check "
        "CHECK (state IN ('bozza', 'da_pianificare'))"
    )
    op.execute("ALTER TABLE occurrence DROP CONSTRAINT occurrence_planning_state_check")
    op.execute(
        "ALTER TABLE occurrence ADD CONSTRAINT occurrence_planning_state_check "
        "CHECK (planning_state IN ('da_pianificare'))"
    )
    op.execute("ALTER TABLE occurrence DROP CONSTRAINT occurrence_tenant_site_id_key")
    op.execute(
        "ALTER TABLE site DROP CONSTRAINT site_qualita_coordinate, DROP CONSTRAINT site_coordinate_valide, "
        "DROP CONSTRAINT site_coordinate_coerenti, DROP COLUMN coordinates_quality, DROP COLUMN coordinates"
    )
