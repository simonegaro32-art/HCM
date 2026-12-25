"""Annullamenti, modifiche e termine delle ricorrenze, trasferimento delle richieste (W-HUB-008, W-HUB-007, W-HUB-024,
W-HUB-032; REQ-HUB-007/008/024/032, REQ-REQ-009; HCM-07 §6 `request_transfer`, `recurrence_revision`; BR-REC-003/004,
BR-REQ-010, BR-ADM-007, BR-EQP-002; DEC-106…109; DoR M06 §10.1).

Il ruolo applicativo NON riceve UPDATE su `visit.lifecycle_state`, `occurrence` o `service_request.site_id`: lo stato
cambia SOLO inserendo una riga di una di queste tabelle (trigger `SECURITY DEFINER`, guardia `pg_trigger_depth() >= 2`),
quindi ogni cambio ha sempre il suo motivo, il suo autore e il suo istante.

Tabelle (tenant-scoped, RLS ENABLE + FORCE, una policy con USING e WITH CHECK, FK composte):
- `occurrence_cancellation` (sola aggiunta, una per occorrenza): `scope` = `singola`, `termine` (fine di una serie) o
  `modifica` (occorrenza in attesa sostituita da una nuova revisione della regola). Con `modifica` la visita e VIETATA:
  cambiare una regola non annulla mai una visita confermata. Porta visita e occorrenza ad `annullata` e ricalcola lo
  stato della richiesta. Vincolo differito: al commit nessuna risorsa della visita annullata resta occupata.
- `occurrence_change` (sola aggiunta): nuova data e finestra di UNA occorrenza non confermata; la chiave resta quella
  d'origine. Si applica solo se i valori di prima sono quelli correnti.
- `recurrence_termination` (sola aggiunta, UNICA per regola): dopo il termine nessuna nuova revisione (nessuna
  riattivazione, REQ-HUB-024).
- `request_transfer`: la richiesta passa subito alla destinazione (stessa identita, le occorrenze la seguono con
  ON UPDATE CASCADE); `in_attesa` finche non e presa in carico, una volta sola. Un solo trasferimento aperto per
  richiesta. Rifiutato con una visita confermata. Con un trasferimento aperto nessuna visita nasce.

Ampliamenti: `annullata` per occorrenza e richiesta; `recurrence_revision` con finestra propria (NULL = quella della
riga) e autore; `request_event.action`; origine `visita` della checklist con `occurrence_id`.

Le FK verso richiesta e occorrenza delle tabelle storiche perdono la sede (dopo un trasferimento lo storico resta nella
sede in cui e nato); che la sede coincida AL MOMENTO dell'inserimento lo controlla `sede_coerente` (23503 come la FK).

Rollback (fail closed): `downgrade` rifiuta (55000) se esiste una riga nuova, una revisione con finestra propria o
un'origine `visita`; altrimenti ripristina vincoli, elenchi e funzioni di 0050.

Revision ID: 0051
Revises: 0050
"""

# ruff: noqa: E501, S608 (SQL e testo della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0051"
down_revision = "0050"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# Copie congelate di `annullamenti.MOTIVI` e `trasferimento_richieste.MOTIVI` (un test le confronta). PROVVISORI.
MOTIVI = ("richiesta_paziente", "errore_inserimento", "decisione_aziendale", "altro")
MOTIVO_MODIFICA = "ricorrenza_modificata"
MOTIVI_TRASFERIMENTO = ("competenza_territoriale", "carico_di_lavoro", "errore_di_sede", "altro")
AZIONI = ("creata", "priorita_modificata", "scadenza_modificata", "da_pianificare", "visite_confermate")
AZIONI_NUOVE = (
    "visita_annullata", "occorrenza_annullata", "occorrenza_modificata", "ricorrenza_modificata",
    "ricorrenza_terminata", "trasferita", "presa_in_carico",
)  # fmt: skip
TABELLE = ("occurrence_cancellation", "occurrence_change", "recurrence_termination", "request_transfer")
SOLA_AGGIUNTA = ("occurrence_cancellation", "occurrence_change", "recurrence_termination")
INSERT = {
    "occurrence_cancellation": "tenant_id, site_id, occurrence_id, visit_id, scope, reason_code, cancelled_by",
    "occurrence_change": (
        "tenant_id, site_id, occurrence_id, previous_date, previous_window_start, previous_window_end, new_date, "
        "new_window_start, new_window_end, changed_by"
    ),
    "recurrence_termination": "tenant_id, rule_id, from_date, reason_code, terminated_by",
    "request_transfer": "id, tenant_id, request_id, from_site_id, to_site_id, reason_code, transferred_by",
}
# (tabella, vincolo, colonna, tabella citata, differita)
FK_SENZA_SEDE = (
    ("request_command_receipt", "request_command_receipt_request_fk", "request_id", "service_request", True),
    ("request_event", "request_event_request_fk", "request_id", "service_request", False),
    ("optimization_run", "optimization_run_request_fk", "request_id", "service_request", False),
    ("visit", "visit_occurrence_fk", "occurrence_id", "occurrence", False),
    ("proposal_change", "proposal_change_occurrence_fk", "occurrence_id", "occurrence", False),
    ("operational_conflict", "operational_conflict_occurrence_fk", "occurrence_id", "occurrence", False),
    ("occurrence_review_outcome", "occurrence_review_outcome_occurrence_fk", "occurrence_id", "occurrence", False),
)  # fmt: skip
APERTA = "('da_pianificare', 'parzialmente_pianificata', 'pianificata')"
SOSTITUZIONI = {
    "service_request_invarianti": [
        (
            "OR NEW.site_id IS DISTINCT FROM OLD.site_id OR NEW.patient_id",
            "OR (NEW.site_id IS DISTINCT FROM OLD.site_id AND pg_trigger_depth() < 2) OR NEW.patient_id",
        ),
        (
            "AND OLD.state IN ('da_pianificare', 'parzialmente_pianificata') "
            "AND NEW.state IN ('parzialmente_pianificata', 'pianificata'))",
            f"AND OLD.state IN {APERTA} "
            "AND NEW.state IN ('da_pianificare', 'parzialmente_pianificata', 'pianificata', 'annullata') "
            "AND (NEW.state <> 'annullata' OR NOT EXISTS (SELECT 1 FROM public.occurrence o WHERE o.tenant_id = NEW.tenant_id "
            "AND o.request_id = NEW.id AND o.planning_state <> 'annullata')))",
        ),
    ],
    "occurrence_invarianti": [
        ("AND r.state = 'da_pianificare';", f"AND r.state IN {APERTA};"),
        (
            "OR NEW.site_id IS DISTINCT FROM OLD.site_id OR NEW.request_id",
            "OR (NEW.site_id IS DISTINCT FROM OLD.site_id AND pg_trigger_depth() < 2) OR NEW.request_id",
        ),
        (
            "OR NEW.intended_date IS DISTINCT FROM OLD.intended_date\n"
            "               OR NEW.window_start IS DISTINCT FROM OLD.window_start\n"
            "               OR NEW.window_end IS DISTINCT FROM OLD.window_end",
            "OR ((NEW.intended_date, NEW.window_start, NEW.window_end) IS DISTINCT FROM (OLD.intended_date, "
            "OLD.window_start, OLD.window_end) AND (pg_trigger_depth() < 2 OR OLD.planning_state NOT IN "
            "('da_pianificare', 'non_pianificabile')))",
        ),
        (
            "((OLD.planning_state = 'da_pianificare' AND NEW.planning_state IN ('confermata', 'non_pianificabile')) "
            "OR (OLD.planning_state = 'non_pianificabile' AND NEW.planning_state IN ('da_pianificare', 'confermata')))",
            "((OLD.planning_state = 'da_pianificare' AND NEW.planning_state IN ('confermata', 'non_pianificabile', 'annullata')) "
            "OR (OLD.planning_state = 'non_pianificabile' AND NEW.planning_state IN ('da_pianificare', 'confermata', 'annullata')) "
            "OR (OLD.planning_state = 'confermata' AND NEW.planning_state = 'annullata'))",
        ),
    ],
    "recurrence_rule_invarianti": [
        (
            "IF NEW.current_revision_id IS DISTINCT FROM OLD.current_revision_id THEN\n"
            "                IF NOT public.request_line_in_bozza(NEW.tenant_id, NEW.request_line_id) THEN",
            "IF NEW.current_revision_id IS DISTINCT FROM OLD.current_revision_id THEN\n"
            "                IF NOT public.ricorrenza_modificabile(NEW.tenant_id, NEW.request_line_id) THEN",
        )
    ],
    "recurrence_revision_valida": [
        (
            "NOT public.request_line_in_bozza(NEW.tenant_id, v_riga)",
            "NOT public.ricorrenza_modificabile(NEW.tenant_id, v_riga)",
        )
    ],
    "visit_invarianti": [
        (
            "OR NEW.lifecycle_state IS DISTINCT FROM OLD.lifecycle_state",
            "OR (NEW.lifecycle_state IS DISTINCT FROM OLD.lifecycle_state AND NOT (pg_trigger_depth() >= 2 "
            "AND OLD.lifecycle_state = 'confermata' AND NEW.lifecycle_state = 'annullata')) "
            "OR OLD.lifecycle_state = 'annullata'",
        )
    ],
    "visit_porta_occorrenza": [
        (
            "SELECT count(*), count(*) FILTER (WHERE planning_state = 'confermata') INTO v_tot, v_conf\n"
            "            FROM public.occurrence WHERE tenant_id = NEW.tenant_id AND request_id = v_req;",
            "IF EXISTS (SELECT 1 FROM public.request_transfer x WHERE x.tenant_id = NEW.tenant_id AND x.request_id = v_req "
            "AND x.state = 'in_attesa') THEN RAISE EXCEPTION 'visit: la richiesta trasferita non e ancora presa in carico' "
            "USING ERRCODE = '23514'; END IF;\n"
            "            SELECT count(*), count(*) FILTER (WHERE planning_state = 'confermata') INTO v_tot, v_conf\n"
            "            FROM public.occurrence WHERE tenant_id = NEW.tenant_id AND request_id = v_req AND planning_state <> 'annullata';",
        )
    ],
    "checklist_invarianti": [
        (
            "                RETURN NEW;\n            END IF;\n            IF OLD.removed_at IS NOT NULL\n"
            "               OR (NEW.id, NEW.tenant_id, NEW.checklist_item_id",
            "                IF NEW.origin_kind = 'visita' AND NOT public.checklist_visita_coerente(\n"
            "                        NEW.tenant_id, NEW.checklist_item_id, NEW.occurrence_id) THEN\n"
            "                    RAISE EXCEPTION 'checklist_item_origin: visita non coerente con la voce'\n"
            "                        USING ERRCODE = '23514';\n                END IF;\n"
            "                RETURN NEW;\n            END IF;\n            IF OLD.removed_at IS NOT NULL\n"
            "               OR NEW.occurrence_id IS DISTINCT FROM OLD.occurrence_id\n"
            "               OR (NEW.id, NEW.tenant_id, NEW.checklist_item_id",
        )
    ],
}


def _in(codici: tuple[str, ...]) -> str:
    return ", ".join(f"'{c}'" for c in codici)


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
                    RAISE EXCEPTION 'migrazione 0051: testo atteso non trovato in {funzione}';
                END IF;
                EXECUTE v_nuova;
            END
            $$
            """
        )


def _elenco(tabella: str, colonna: str, valori: tuple[str, ...]) -> None:
    op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {tabella}_{colonna}_check")
    op.execute(
        f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_{colonna}_check CHECK ({colonna} IN ({_in(valori)}))"
    )


def _definer(nome: str, corpo: str) -> None:
    op.execute(
        f"CREATE FUNCTION {nome}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER "
        f"SET search_path = pg_catalog, pg_temp AS $$ {corpo} $$"
    )
    op.execute(f"REVOKE ALL ON FUNCTION {nome}() FROM PUBLIC")


def upgrade() -> None:
    _elenco(
        "occurrence", "planning_state", ("da_pianificare", "non_pianificabile", "confermata", "annullata")
    )
    _elenco(
        "service_request",
        "state",
        ("bozza", "da_pianificare", "parzialmente_pianificata", "pianificata", "annullata"),
    )
    _elenco("request_event", "action", (*AZIONI, *AZIONI_NUOVE))

    # --- storico senza sede nelle FK, sede controllata all'inserimento --------------------------------
    op.execute(
        """
        CREATE FUNCTION sede_coerente() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_id uuid := (to_jsonb(NEW) ->> TG_ARGV[0])::uuid; v_sede uuid;
        BEGIN
            IF v_id IS NULL THEN
                RETURN NEW;
            END IF;
            IF TG_ARGV[0] = 'request_id' THEN
                SELECT r.site_id INTO v_sede FROM public.service_request r WHERE r.tenant_id = NEW.tenant_id AND r.id = v_id;
            ELSE
                SELECT o.site_id INTO v_sede FROM public.occurrence o WHERE o.tenant_id = NEW.tenant_id AND o.id = v_id;
            END IF;
            IF v_sede IS DISTINCT FROM NEW.site_id THEN
                RAISE EXCEPTION '%: la sede non e quella della richiesta', TG_TABLE_NAME
                    USING ERRCODE = '23503', CONSTRAINT = TG_ARGV[1], TABLE = TG_TABLE_NAME;
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    for tabella, vincolo, colonna, citata, differita in FK_SENZA_SEDE:
        op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {vincolo}")
        coda = " DEFERRABLE INITIALLY DEFERRED" if differita else ""
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {vincolo} FOREIGN KEY (tenant_id, {colonna}) "
            f"REFERENCES {citata} (tenant_id, id){coda}"
        )
        tipo = "CONSTRAINT TRIGGER" if differita else "TRIGGER"
        quando = "AFTER INSERT" if differita else "BEFORE INSERT"
        op.execute(
            f"CREATE {tipo} {tabella}_sede_coerente {quando} ON {tabella}{coda} "
            f"FOR EACH ROW EXECUTE FUNCTION sede_coerente('{colonna}', '{vincolo}')"
        )
    op.execute("ALTER TABLE occurrence DROP CONSTRAINT occurrence_request_fk")
    op.execute(
        "ALTER TABLE occurrence ADD CONSTRAINT occurrence_request_fk FOREIGN KEY (tenant_id, site_id, request_id) "
        "REFERENCES service_request (tenant_id, site_id, id) ON UPDATE CASCADE"
    )

    # --- tabelle ----------------------------------------------------------------------------------------
    op.execute(
        f"""
        CREATE TABLE occurrence_cancellation (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            occurrence_id uuid NOT NULL,
            visit_id uuid,
            scope text NOT NULL CHECK (scope IN ('singola', 'termine', 'modifica')),
            reason_code text NOT NULL CHECK (reason_code IN ({_in((*MOTIVI, MOTIVO_MODIFICA))})),
            cancelled_by uuid NOT NULL,
            cancelled_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT occurrence_cancellation_motivo CHECK ((scope = 'modifica') = (reason_code = '{MOTIVO_MODIFICA}')),
            CONSTRAINT occurrence_cancellation_mai_una_visita CHECK (scope <> 'modifica' OR visit_id IS NULL),
            CONSTRAINT occurrence_cancellation_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT occurrence_cancellation_una_key UNIQUE (tenant_id, occurrence_id),
            CONSTRAINT occurrence_cancellation_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT occurrence_cancellation_occurrence_fk FOREIGN KEY (tenant_id, occurrence_id)
                REFERENCES occurrence (tenant_id, id),
            CONSTRAINT occurrence_cancellation_visit_fk FOREIGN KEY (tenant_id, visit_id, occurrence_id)
                REFERENCES visit (tenant_id, id, occurrence_id),
            CONSTRAINT occurrence_cancellation_autore_fk FOREIGN KEY (tenant_id, cancelled_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE occurrence_change (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            occurrence_id uuid NOT NULL,
            previous_date date NOT NULL,
            previous_window_start timestamptz NOT NULL,
            previous_window_end timestamptz NOT NULL,
            new_date date NOT NULL,
            new_window_start timestamptz NOT NULL,
            new_window_end timestamptz NOT NULL,
            changed_by uuid NOT NULL,
            changed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT occurrence_change_finestra CHECK (new_window_end > new_window_start),
            CONSTRAINT occurrence_change_effettiva CHECK ((previous_date, previous_window_start, previous_window_end)
                IS DISTINCT FROM (new_date, new_window_start, new_window_end)),
            CONSTRAINT occurrence_change_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT occurrence_change_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT occurrence_change_occurrence_fk FOREIGN KEY (tenant_id, occurrence_id) REFERENCES occurrence (tenant_id, id),
            CONSTRAINT occurrence_change_autore_fk FOREIGN KEY (tenant_id, changed_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX occurrence_change_occorrenza_idx ON occurrence_change (tenant_id, occurrence_id, changed_at)"
    )
    op.execute(
        f"""
        CREATE TABLE recurrence_termination (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            rule_id uuid NOT NULL,
            from_date date NOT NULL,
            reason_code text NOT NULL CHECK (reason_code IN ({_in(MOTIVI)})),
            terminated_by uuid NOT NULL,
            terminated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT recurrence_termination_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT recurrence_termination_una_key UNIQUE (tenant_id, rule_id),
            CONSTRAINT recurrence_termination_rule_fk FOREIGN KEY (tenant_id, rule_id) REFERENCES recurrence_rule (tenant_id, id),
            CONSTRAINT recurrence_termination_autore_fk FOREIGN KEY (tenant_id, terminated_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE request_transfer (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            request_id uuid NOT NULL,
            from_site_id uuid NOT NULL,
            to_site_id uuid NOT NULL,
            reason_code text NOT NULL CHECK (reason_code IN ({_in(MOTIVI_TRASFERIMENTO)})),
            state text NOT NULL DEFAULT 'in_attesa' CHECK (state IN ('in_attesa', 'presa_in_carico')),
            transferred_by uuid NOT NULL,
            transferred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            claimed_by uuid,
            claimed_at timestamptz,
            CONSTRAINT request_transfer_sedi_distinte CHECK (from_site_id <> to_site_id),
            CONSTRAINT request_transfer_presa_coerente CHECK (
                (state = 'in_attesa' AND claimed_by IS NULL AND claimed_at IS NULL)
                OR (state = 'presa_in_carico' AND claimed_by IS NOT NULL AND claimed_at IS NOT NULL)),
            CONSTRAINT request_transfer_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT request_transfer_request_fk FOREIGN KEY (tenant_id, request_id) REFERENCES service_request (tenant_id, id),
            CONSTRAINT request_transfer_from_fk FOREIGN KEY (tenant_id, from_site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT request_transfer_to_fk FOREIGN KEY (tenant_id, to_site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT request_transfer_autore_fk FOREIGN KEY (tenant_id, transferred_by) REFERENCES account (tenant_id, id),
            CONSTRAINT request_transfer_presa_fk FOREIGN KEY (tenant_id, claimed_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX request_transfer_uno_aperto_key ON request_transfer (tenant_id, request_id) WHERE state = 'in_attesa'"
    )
    for lato in ("from", "to"):
        op.execute(
            f"CREATE INDEX request_transfer_{lato}_idx ON request_transfer (tenant_id, {lato}_site_id, transferred_at DESC, id DESC)"
        )

    op.execute(
        "ALTER TABLE recurrence_revision ADD COLUMN window_start_min smallint, ADD COLUMN window_end_min smallint, "
        "ADD COLUMN created_by uuid, "
        "ADD CONSTRAINT recurrence_revision_finestra CHECK ((window_start_min IS NULL) = (window_end_min IS NULL) AND "
        "(window_start_min IS NULL OR (window_start_min >= 0 AND window_end_min <= 1440 AND window_start_min < window_end_min "
        "AND window_start_min % 15 = 0 AND window_end_min % 15 = 0))), "
        "ADD CONSTRAINT recurrence_revision_autore_fk FOREIGN KEY (tenant_id, created_by) REFERENCES account (tenant_id, id)"
    )
    op.execute(
        "GRANT INSERT (window_start_min, window_end_min, created_by) ON recurrence_revision TO hcm_runtime"
    )

    # --- stato della richiesta ricavato dalle occorrenze non annullate -----------------------------------
    op.execute(
        """
        CREATE FUNCTION richiesta_ricalcola_stato(p_tenant uuid, p_req uuid) RETURNS void LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_tot integer; v_conf integer; v_nuovo text;
        BEGIN
            SELECT count(*), count(*) FILTER (WHERE planning_state = 'confermata') INTO v_tot, v_conf
            FROM public.occurrence WHERE tenant_id = p_tenant AND request_id = p_req AND planning_state <> 'annullata';
            v_nuovo := CASE WHEN v_tot = 0 THEN 'annullata' WHEN v_conf = v_tot THEN 'pianificata'
                            WHEN v_conf = 0 THEN 'da_pianificare' ELSE 'parzialmente_pianificata' END;
            UPDATE public.service_request SET state = v_nuovo
            WHERE tenant_id = p_tenant AND id = p_req AND state IS DISTINCT FROM v_nuovo;
        END
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION richiesta_ricalcola_stato(uuid, uuid) FROM PUBLIC")
    op.execute(
        f"""
        CREATE FUNCTION ricorrenza_modificabile(p_tenant uuid, p_line uuid) RETURNS boolean LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            SELECT true INTO v_ok FROM public.request_line l
            JOIN public.service_request r ON r.tenant_id = l.tenant_id AND r.id = l.request_id
            WHERE l.tenant_id = p_tenant AND l.id = p_line AND (r.state = 'bozza' OR (r.state IN {APERTA}
                   -- fuori dalla bozza solo per MODIFICARE una regola che ha gia una revisione corrente
                   AND EXISTS (SELECT 1 FROM public.recurrence_rule g WHERE g.tenant_id = p_tenant
                               AND g.request_line_id = p_line AND g.current_revision_id IS NOT NULL)))
              AND NOT EXISTS (SELECT 1 FROM public.recurrence_termination t JOIN public.recurrence_rule u
                              ON u.tenant_id = t.tenant_id AND u.id = t.rule_id
                              WHERE u.tenant_id = p_tenant AND u.request_line_id = p_line)
              AND NOT EXISTS (SELECT 1 FROM public.request_transfer x WHERE x.tenant_id = p_tenant
                              AND x.request_id = r.id AND x.state = 'in_attesa')
            FOR SHARE OF r;
            RETURN v_ok IS TRUE;
        END
        $$
        """
    )
    _definer(
        "occurrence_nuove_ricalcola",
        """
        DECLARE v record;
        BEGIN
            FOR v IN SELECT DISTINCT n.tenant_id, n.request_id FROM nuove n LOOP
                PERFORM public.richiesta_ricalcola_stato(v.tenant_id, v.request_id);
            END LOOP;
            RETURN NULL;
        END
        """,
    )
    op.execute(
        "CREATE TRIGGER occurrence_nuove_ricalcola AFTER INSERT ON occurrence REFERENCING NEW TABLE AS nuove "
        "FOR EACH STATEMENT EXECUTE FUNCTION occurrence_nuove_ricalcola()"
    )

    # --- annullamento --------------------------------------------------------------------------------------
    _definer(
        "occurrence_cancellation_applica",
        """
        DECLARE v_req uuid; v_n integer;
        BEGIN
            IF NEW.visit_id IS NOT NULL THEN
                UPDATE public.visit SET lifecycle_state = 'annullata'
                WHERE tenant_id = NEW.tenant_id AND site_id = NEW.site_id AND id = NEW.visit_id AND lifecycle_state = 'confermata';
                GET DIAGNOSTICS v_n = ROW_COUNT;
                IF v_n <> 1 THEN
                    RAISE EXCEPTION 'occurrence_cancellation: la visita non e confermata in questa sede' USING ERRCODE = '23514';
                END IF;
            END IF;
            UPDATE public.occurrence SET planning_state = 'annullata'
            WHERE tenant_id = NEW.tenant_id AND site_id = NEW.site_id AND id = NEW.occurrence_id
              AND ((NEW.visit_id IS NULL AND planning_state IN ('da_pianificare', 'non_pianificabile'))
                   OR (NEW.visit_id IS NOT NULL AND planning_state = 'confermata'))
            RETURNING request_id INTO v_req;
            IF v_req IS NULL THEN
                RAISE EXCEPTION 'occurrence_cancellation: l''occorrenza non si puo annullare cosi' USING ERRCODE = '23514';
            END IF;
            PERFORM public.richiesta_ricalcola_stato(NEW.tenant_id, v_req);
            RETURN NULL;
        END
        """,
    )
    op.execute(
        "CREATE TRIGGER occurrence_cancellation_applica AFTER INSERT ON occurrence_cancellation "
        "FOR EACH ROW EXECUTE FUNCTION occurrence_cancellation_applica()"
    )
    op.execute(
        """
        CREATE FUNCTION occurrence_cancellation_libera() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            -- sotto RLS un contesto diverso non vedrebbe righe: mai un via libera silenzioso (come 0047)
            IF NULLIF(current_setting('hcm.tenant_id', true), '')::uuid IS DISTINCT FROM NEW.tenant_id THEN
                RAISE EXCEPTION 'occurrence_cancellation: contesto dell''azienda assente o cambiato prima del commit' USING ERRCODE = '23514';
            END IF;
            IF EXISTS (
                SELECT 1 FROM public.visit_role_assignment a WHERE a.tenant_id = NEW.tenant_id AND a.visit_id = NEW.visit_id
                  AND (EXISTS (SELECT 1 FROM public.operator_commitment c WHERE c.tenant_id = a.tenant_id
                               AND c.route_block_id = a.route_block_id AND c.active)
                       OR EXISTS (SELECT 1 FROM public.vehicle_commitment c WHERE c.tenant_id = a.tenant_id
                                  AND c.route_block_id = a.route_block_id AND c.active))
            ) THEN
                RAISE EXCEPTION 'occurrence_cancellation: le risorse della visita annullata restano occupate' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER occurrence_cancellation_libera AFTER INSERT ON occurrence_cancellation "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.visit_id IS NOT NULL) EXECUTE FUNCTION occurrence_cancellation_libera()"
    )

    # --- nuova data e finestra ------------------------------------------------------------------------------
    _definer(
        "occurrence_change_applica",
        """
        DECLARE v_n integer;
        BEGIN
            UPDATE public.occurrence SET intended_date = NEW.new_date, window_start = NEW.new_window_start,
                window_end = NEW.new_window_end, planning_state = 'da_pianificare'
            WHERE tenant_id = NEW.tenant_id AND site_id = NEW.site_id AND id = NEW.occurrence_id
              AND planning_state IN ('da_pianificare', 'non_pianificabile') AND intended_date = NEW.previous_date
              AND window_start = NEW.previous_window_start AND window_end = NEW.previous_window_end;
            GET DIAGNOSTICS v_n = ROW_COUNT;
            IF v_n <> 1 THEN
                RAISE EXCEPTION 'occurrence_change: l''occorrenza non e in attesa con i valori di prima' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        """,
    )
    op.execute(
        "CREATE TRIGGER occurrence_change_applica AFTER INSERT ON occurrence_change "
        "FOR EACH ROW EXECUTE FUNCTION occurrence_change_applica()"
    )

    # --- trasferimento ------------------------------------------------------------------------------------------
    op.execute(
        """
        CREATE FUNCTION request_transfer_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'in_attesa' THEN
                    RAISE EXCEPTION 'request_transfer: un trasferimento nasce in attesa' USING ERRCODE = '23514';
                END IF;
                NEW.transferred_at := clock_timestamp();
                RETURN NEW;
            END IF;
            IF OLD.state <> 'in_attesa' OR NEW.state <> 'presa_in_carico'
               OR to_jsonb(NEW) - 'state' - 'claimed_by' - 'claimed_at'
                  IS DISTINCT FROM to_jsonb(OLD) - 'state' - 'claimed_by' - 'claimed_at' THEN
                RAISE EXCEPTION 'request_transfer: ammessa solo la presa in carico, una volta' USING ERRCODE = '23514';
            END IF;
            NEW.claimed_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER request_transfer_invarianti BEFORE INSERT OR UPDATE ON request_transfer "
        "FOR EACH ROW EXECUTE FUNCTION request_transfer_invarianti()"
    )
    _definer(
        "request_transfer_applica",
        """
        DECLARE v_n integer;
        BEGIN
            UPDATE public.service_request SET site_id = NEW.to_site_id
            WHERE tenant_id = NEW.tenant_id AND id = NEW.request_id AND site_id = NEW.from_site_id
              AND state IN ('bozza', 'da_pianificare')
              AND NOT EXISTS (SELECT 1 FROM public.occurrence o WHERE o.tenant_id = NEW.tenant_id
                              AND o.request_id = NEW.request_id AND o.planning_state = 'confermata');
            GET DIAGNOSTICS v_n = ROW_COUNT;
            IF v_n <> 1 THEN
                RAISE EXCEPTION 'request_transfer: si trasferisce solo una richiesta della sede senza visite confermate'
                    USING ERRCODE = '23514';
            END IF;
            -- «non pianificabile» valeva per le risorse della sede di partenza
            UPDATE public.occurrence SET planning_state = 'da_pianificare'
            WHERE tenant_id = NEW.tenant_id AND request_id = NEW.request_id AND planning_state = 'non_pianificabile';
            RETURN NULL;
        END
        """,
    )
    op.execute(
        "CREATE TRIGGER request_transfer_applica AFTER INSERT ON request_transfer "
        "FOR EACH ROW EXECUTE FUNCTION request_transfer_applica()"
    )

    # --- checklist: quarta origine ----------------------------------------------------------------------------------
    _elenco(
        "checklist_item_origin", "origin_kind", ("standard_operatore", "standard_sede", "manuale", "visita")
    )
    op.execute(
        "ALTER TABLE checklist_item_origin ADD COLUMN occurrence_id uuid, "
        "ADD CONSTRAINT checklist_item_origin_visita_coerente CHECK ((origin_kind = 'visita') = (occurrence_id IS NOT NULL)), "
        "ADD CONSTRAINT checklist_item_origin_occurrence_fk FOREIGN KEY (tenant_id, occurrence_id) REFERENCES occurrence (tenant_id, id)"
    )
    op.execute("GRANT INSERT (occurrence_id) ON checklist_item_origin TO hcm_runtime")
    op.execute("DROP INDEX checklist_item_origin_una_attiva_key")
    op.execute(
        "CREATE UNIQUE INDEX checklist_item_origin_una_attiva_key ON checklist_item_origin "
        "(tenant_id, checklist_item_id, origin_kind, manual_reference, occurrence_id) NULLS NOT DISTINCT WHERE removed_at IS NULL"
    )
    op.execute(
        """
        CREATE FUNCTION checklist_visita_coerente(p_tenant uuid, p_voce uuid, p_occ uuid) RETURNS boolean LANGUAGE sql STABLE
        SET search_path = pg_catalog, pg_temp AS $$
            SELECT EXISTS (
                SELECT 1 FROM public.daily_checklist_item i
                JOIN public.daily_checklist c ON c.tenant_id = i.tenant_id AND c.id = i.checklist_id
                JOIN public.site s ON s.tenant_id = c.tenant_id AND s.id = c.site_id
                JOIN public.visit v ON v.tenant_id = i.tenant_id AND v.occurrence_id = p_occ AND v.site_id = c.site_id
                    AND v.lifecycle_state = 'confermata'
                JOIN public.visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id
                JOIN public.visit_role_assignment a ON a.tenant_id = v.tenant_id
                    AND a.visit_schedule_revision_id = v.current_schedule_revision_id AND a.operator_id = c.operator_id
                JOIN public.occurrence_equipment_requirement e ON e.tenant_id = v.tenant_id AND e.occurrence_id = p_occ
                    AND e.equipment_type_id = i.equipment_type_id
                WHERE i.tenant_id = p_tenant AND i.id = p_voce
                  AND (g.agreed_start AT TIME ZONE s.timezone)::date = c.service_date)
        $$
        """
    )

    for funzione, coppie in SOSTITUZIONI.items():
        _sostituisci(funzione, coppie)

    # --- immutabilita, RLS, privilegi -----------------------------------------------------------------------------------
    for tabella in TABELLE:
        guardia = (
            "pianificazione_sola_aggiunta"
            if tabella in SOLA_AGGIUNTA
            else "pianificazione_senza_cancellazione"
        )
        eventi = "UPDATE OR DELETE" if tabella in SOLA_AGGIUNTA else "DELETE"
        op.execute(
            f"CREATE TRIGGER {tabella}_no_change BEFORE {eventi} ON {tabella} FOR EACH ROW EXECUTE FUNCTION {guardia}()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} FOR EACH STATEMENT EXECUTE FUNCTION {guardia}()"
        )
        op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {tabella}_tenant ON {tabella} USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
        )
        op.execute(f"REVOKE ALL ON {tabella} FROM PUBLIC")
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({INSERT[tabella]}) ON {tabella} TO hcm_runtime")
    op.execute("GRANT UPDATE (state, claimed_by) ON request_transfer TO hcm_runtime")


def downgrade() -> None:
    for tabella in (
        *TABELLE,
        "occurrence",
        "service_request",
        "request_event",
        "recurrence_revision",
        "checklist_item_origin",
    ):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    conteggi = " + ".join(f"(SELECT count(*) FROM public.{t})" for t in TABELLE)
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + {conteggi}
                    + (SELECT count(*) FROM public.request_event WHERE action IN ({_in(AZIONI_NUOVE)}))
                    + (SELECT count(*) FROM public.recurrence_revision WHERE revision_no > 1 OR window_start_min IS NOT NULL)
                    + (SELECT count(*) FROM public.checklist_item_origin WHERE origin_kind = 'visita');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0051 rifiutato: esistono % righe di annullamenti, modifiche di ricorrenze, '
                    'trasferimenti o origini della checklist; sono dati dell''azienda e non si cancellano. Nessuna modifica '
                    'eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for funzione, coppie in SOSTITUZIONI.items():
        _sostituisci(funzione, list(reversed(coppie)), inverso=True)
    op.execute("DROP FUNCTION checklist_visita_coerente(uuid, uuid, uuid)")
    op.execute("DROP INDEX checklist_item_origin_una_attiva_key")
    op.execute(
        "ALTER TABLE checklist_item_origin DROP CONSTRAINT checklist_item_origin_visita_coerente, "
        "DROP CONSTRAINT checklist_item_origin_occurrence_fk, DROP COLUMN occurrence_id"
    )
    op.execute(
        "CREATE UNIQUE INDEX checklist_item_origin_una_attiva_key ON checklist_item_origin "
        "(tenant_id, checklist_item_id, origin_kind, manual_reference) NULLS NOT DISTINCT WHERE removed_at IS NULL"
    )
    _elenco("checklist_item_origin", "origin_kind", ("standard_operatore", "standard_sede", "manuale"))
    op.execute("DROP TRIGGER occurrence_nuove_ricalcola ON occurrence")
    for tabella in TABELLE:
        op.execute(f"DROP TABLE {tabella}")
    for funzione in (
        "occurrence_nuove_ricalcola()",
        "occurrence_cancellation_applica()",
        "occurrence_cancellation_libera()",
        "occurrence_change_applica()",
        "request_transfer_invarianti()",
        "request_transfer_applica()",
        "ricorrenza_modificabile(uuid, uuid)",
        "richiesta_ricalcola_stato(uuid, uuid)",
    ):
        op.execute(f"DROP FUNCTION {funzione}")
    op.execute(
        "ALTER TABLE recurrence_revision DROP CONSTRAINT recurrence_revision_finestra, "
        "DROP CONSTRAINT recurrence_revision_autore_fk, DROP COLUMN created_by, DROP COLUMN window_end_min, DROP COLUMN window_start_min"
    )
    op.execute("ALTER TABLE occurrence DROP CONSTRAINT occurrence_request_fk")
    op.execute(
        "ALTER TABLE occurrence ADD CONSTRAINT occurrence_request_fk FOREIGN KEY (tenant_id, site_id, request_id) "
        "REFERENCES service_request (tenant_id, site_id, id)"
    )
    for tabella, vincolo, colonna, citata, differita in FK_SENZA_SEDE:
        op.execute(f"DROP TRIGGER {tabella}_sede_coerente ON {tabella}")
        op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {vincolo}")
        coda = " DEFERRABLE INITIALLY DEFERRED" if differita else ""
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {vincolo} FOREIGN KEY (tenant_id, site_id, {colonna}) "
            f"REFERENCES {citata} (tenant_id, site_id, id){coda}"
        )
    op.execute("DROP FUNCTION sede_coerente()")
    _elenco("request_event", "action", AZIONI)
    _elenco(
        "service_request", "state", ("bozza", "da_pianificare", "parzialmente_pianificata", "pianificata")
    )
    _elenco("occurrence", "planning_state", ("da_pianificare", "non_pianificabile", "confermata"))
