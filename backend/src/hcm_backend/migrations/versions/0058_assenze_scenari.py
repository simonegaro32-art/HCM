"""Assenze degli operatori, mezzo immobilizzato, scenari su piu visite, ritardi e controlli programmati (W-STA-004, W-STA-010,
W-VEH-005, W-OPT-014, W-HUB-034, W-HUB-005; HCM-06 MAT-022...024; HCM-07 `operator_unavailability`; HCM-08 `unavailability`,
`planning/checks`; BR-ORG-005/006, BR-VEH-005; DEC-136...140; DoR M07 §9).

- `operator_unavailability` (T,S): periodo in cui un operatore non puo lavorare. Motivi chiusi che non dicono MAI perche in termini
  di salute. Nasce attiva, si puo solo anticipare la fine o annullare prima dell'inizio. `vehicle_unavailability_id`: assenza
  nata con un mezzo immobilizzato (recupero della squadra).
- `vehicle_unavailability.immobilized`, `crew_return_at`: il mezzo e fermo sulla strada e la squadra rientra a quell'ora.
- `optimization_run` e `planning_proposal`: tipo `scenario`, che riguarda piu visite di richieste diverse (`request_id` NULL solo
  li). La corsa e di un account oppure di un job `pianificazione.controllo` della stessa sede.
- `proposal_change`: uno scenario cambia piu visite confermate, ognuna una volta; al piu un cambio e una visita nuova (l'urgenza).
- `scenario_visit` (T,S, sola aggiunta): le visite colpite di una ricerca (`proposal_id` NULL) e, per scenario, quelle irrisolte.
- `visit_delay_report` (T,S, sola aggiunta) e `visit_eta` (T,S): ritardo segnalato e orario previsto di una revisione della visita.
- `planning_check` (T,S, sola aggiunta): un controllo per sede, giorno e tipo; quelli programmati si fanno una volta sola.
- Elenchi chiusi: motivi `assenza_dopo_conferma`, `orario_mancato`, `rischio_turno`; origini `assenza_operatore`, `ritardo`,
  `controllo`.

Privilegi: `hcm_runtime` SELECT, INSERT a colonne e UPDATE solo dove serve. Nessuno a manutenzione, conservazione, piattaforma.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esiste un dato dei tipi nuovi.

Revision ID: 0058
Revises: 0057
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0058"
down_revision = "0057"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
RUN = ("slot_singolo", "slot_serie", "riesame", "manuale", "urgente")
KIND = ("slot", "serie", "manuale", "urgente")
# Copie congelate degli elenchi di 0049 e 0057
MOTIVI_0049 = (
    "fuori_turno", "in_pausa", "rientro_oltre_turno", "qualifica_mancante", "veicolo_indisponibile", "sovrapposizione",
    "ricomposizione_fuori_sede", "professionista_assente", "non_sincronizzati", "rientro_non_in_sede",
    "cambio_non_approvato", "non_consentito_fuori_sede", "da_approvare", "guida_mancante", "dati_non_disponibili",
    "fuori_finestra", "blocco_incoerente", "fermo_dopo_conferma", "trasferimento_dopo_conferma", "turno_cambiato",
    "account_sospeso", "oltre_turno", "non_valutata",
)  # fmt: skip
MOTIVI_NUOVI = ("assenza_dopo_conferma", "orario_mancato", "rischio_turno")
MOTIVI = (*MOTIVI_0049, *MOTIVI_NUOVI)
SOLO_ATTESA = ("ritardo_oltre_soglia", "turni_mancanti")
SCADENZE = ("scadenza_a_rischio", "scadenza_superata")
ORIGINI_0049 = (
    "conferma", "import_turni", "turno_manuale", "fermo_veicolo", "stato_veicolo", "trasferimento", "sforamento",
    "sospensione_account", "riesame", "scadenza", "migrazione",
)  # fmt: skip
ORIGINI = (*ORIGINI_0049, "assenza_operatore", "ritardo", "controllo")
# Copie congelate di `assenze.MOTIVI`, `ritardi_giro.MOTIVI`, `ritardi_giro.ESITI`, `controlli.TIPI`, `scenari.CODICI`
MOTIVI_ASSENZA = ("assenza_programmata", "assenza_imprevista", "recupero_mezzo", "altro")
MOTIVI_RITARDO = ("traffico", "prestazione_prolungata", "paziente_non_pronto", "imprevisto", "altro")
ESITI_RITARDO = ("assorbito", "orario_mancato", "rischio_turno")
TIPI_CONTROLLO = ("giorno_prima", "pre_avvio", "manuale")
CODICI_SCENARIO = (*MOTIVI, *SOLO_ATTESA, "gia_iniziata", "ritardo_approvato", "tempo_scaduto")

NUOVE = ("operator_unavailability", "scenario_visit", "visit_delay_report", "visit_eta", "planning_check")
SOLA_AGGIUNTA = ("scenario_visit", "visit_delay_report", "planning_check")


def _in(codici: tuple[str, ...]) -> str:
    return ", ".join(f"'{c}'" for c in codici)


def _elenco(tabella: str, colonna: str, valori: tuple[str, ...]) -> None:
    op.execute(
        f"ALTER TABLE {tabella} DROP CONSTRAINT {tabella}_{colonna}_check, "
        f"ADD CONSTRAINT {tabella}_{colonna}_check CHECK ({colonna} IN ({_in(valori)}))"
    )


def _forma_motivi(codici: tuple[str, ...], colonna: str = "reason_codes") -> str:
    return (
        f"({colonna} IS NOT NULL AND cardinality({colonna}) <= 20 AND array_ndims({colonna}) "
        f"IS NOT DISTINCT FROM CASE WHEN cardinality({colonna}) = 0 THEN NULL ELSE 1 END "
        f"AND {colonna} <@ ARRAY[{_in(codici)}]::text[])"
    )


def _elenchi(motivi: tuple[str, ...], origini: tuple[str, ...]) -> None:
    for tabella, colonna, codici in (
        ("visit_feasibility_current", "reason_codes", motivi),
        ("operational_conflict", "reason_codes", motivi),
        ("planning_review_request", "last_reasons", motivi),
        ("occurrence_review_outcome", "reason_codes", (*motivi, *SOLO_ATTESA)),
    ):
        op.execute(
            f"ALTER TABLE {tabella} DROP CONSTRAINT {tabella}_motivi_chiusi, "
            f"ADD CONSTRAINT {tabella}_motivi_chiusi CHECK {_forma_motivi(codici, colonna)}"
        )
    _elenco("operational_conflict", "cause_code", (*(m for m in motivi if m != "non_valutata"), *SCADENZE))
    for tabella in ("visit_feasibility_current", "operational_conflict"):
        _elenco(tabella, "source_kind", origini)


FERMO_INVARIANTI = """
CREATE OR REPLACE FUNCTION vehicle_unavailability_invarianti() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.ended_early_at IS NOT NULL OR NEW.cancelled_at IS NOT NULL THEN
            RAISE EXCEPTION 'vehicle_unavailability: una nuova indisponibilita nasce attiva'
                USING ERRCODE = '23514';
        END IF;
        -- Nessuna indisponibilita retroattiva (il passato non si riscrive): tolleranza di 5 minuti
        -- per lo scarto fra l'orologio dell'applicazione e quello del DB.
        IF lower(NEW.period) < now() - interval '5 minutes' THEN
            RAISE EXCEPTION 'vehicle_unavailability: l''inizio non puo essere nel passato '
                '(tolleranza 5 minuti)' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    -- UPDATE: solo su una riga non annullata e non ancora conclusa
    IF OLD.cancelled_at IS NOT NULL
       OR (NOT upper_inf(OLD.period) AND upper(OLD.period) <= now()) THEN
        RAISE EXCEPTION 'vehicle_unavailability: indisponibilita annullata o gia conclusa'
            USING ERRCODE = '23514';
    END IF;
    IF (NEW.id, NEW.tenant_id, NEW.vehicle_id, NEW.reason_code, NEW.source, NEW.created_by,
        NEW.created_at, lower(NEW.period){nuove})
       IS DISTINCT FROM
       (OLD.id, OLD.tenant_id, OLD.vehicle_id, OLD.reason_code, OLD.source, OLD.created_by,
        OLD.created_at, lower(OLD.period){vecchie}) THEN
        RAISE EXCEPTION 'vehicle_unavailability: identita, veicolo, motivo e inizio sono immutabili'
            USING ERRCODE = '23514';
    END IF;
    IF NEW.cancelled_at IS NOT NULL THEN
        -- annullamento: solo prima dell'inizio, periodo e fine anticipata invariati
        IF NEW.period IS DISTINCT FROM OLD.period
           OR (NEW.ended_early_at, NEW.ended_early_by) IS DISTINCT FROM
              (OLD.ended_early_at, OLD.ended_early_by)
           OR now() >= lower(OLD.period) THEN
            RAISE EXCEPTION 'vehicle_unavailability: l''annullamento e ammesso solo prima '
                'dell''inizio' USING ERRCODE = '23514';
        END IF;
        NEW.cancelled_at := now();  -- l'istante lo fissa il database, non il chiamante
    ELSIF NEW.ended_early_at IS NOT NULL THEN
        -- fine anticipata (anche ripetuta): la fine scende o diventa finita, mai sotto l'istante
        -- corrente
        IF upper_inf(NEW.period)
           OR NOT (upper_inf(OLD.period) OR upper(NEW.period) < upper(OLD.period))
           OR upper(NEW.period) < now() THEN
            RAISE EXCEPTION 'vehicle_unavailability: la fine puo solo anticipare e non scendere '
                'sotto l''istante corrente' USING ERRCODE = '23514';
        END IF;
        NEW.ended_early_at := now();
    ELSE
        RAISE EXCEPTION 'vehicle_unavailability: solo fine anticipata o annullamento'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""

CAMBI_PER_TIPO = """
CREATE OR REPLACE FUNCTION proposal_change_manuale() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_tipo text;
BEGIN
    -- la riga della proposta si blocca: due inserimenti concorrenti non aggirano «un solo cambio»
    SELECT p.kind INTO v_tipo FROM public.planning_proposal p
    WHERE p.tenant_id = NEW.tenant_id AND p.id = NEW.proposal_id FOR UPDATE;
    IF v_tipo = 'scenario' THEN
        IF NEW.source_address_id IS NOT NULL THEN
            RAISE EXCEPTION 'proposal_change: uno scenario non cambia il domicilio di una visita' USING ERRCODE = '23514';
        END IF;
        IF NEW.visit_id IS NULL AND EXISTS (
            SELECT 1 FROM public.proposal_change c WHERE c.tenant_id = NEW.tenant_id
              AND c.proposal_id = NEW.proposal_id AND c.visit_id IS NULL) THEN
            RAISE EXCEPTION 'proposal_change: uno scenario aggiunge al piu una visita nuova' USING ERRCODE = '23514';
        END IF;
    ELSIF v_tipo IS DISTINCT FROM 'manuale' THEN
        IF NEW.visit_id IS NOT NULL THEN
            RAISE EXCEPTION 'proposal_change: solo una proposta manuale o uno scenario cambia una visita confermata'
                USING ERRCODE = '23514';
        END IF;
    ELSIF EXISTS (SELECT 1 FROM public.proposal_change c
                  WHERE c.tenant_id = NEW.tenant_id AND c.proposal_id = NEW.proposal_id) THEN
        RAISE EXCEPTION 'proposal_change: una proposta manuale riguarda una sola visita' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""
CAMBI_PER_TIPO_0050 = """
CREATE OR REPLACE FUNCTION proposal_change_manuale() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_tipo text;
BEGIN
    -- la riga della proposta si blocca: due inserimenti concorrenti non aggirano «un solo cambio»
    SELECT p.kind INTO v_tipo FROM public.planning_proposal p
    WHERE p.tenant_id = NEW.tenant_id AND p.id = NEW.proposal_id FOR UPDATE;
    IF v_tipo IS DISTINCT FROM 'manuale' THEN
        IF NEW.visit_id IS NOT NULL THEN
            RAISE EXCEPTION 'proposal_change: solo una proposta manuale cambia una visita confermata'
                USING ERRCODE = '23514';
        END IF;
    ELSIF EXISTS (SELECT 1 FROM public.proposal_change c
                  WHERE c.tenant_id = NEW.tenant_id AND c.proposal_id = NEW.proposal_id) THEN
        RAISE EXCEPTION 'proposal_change: una proposta manuale riguarda una sola visita' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""


def _corsa_del_job(tipi: str, scelta: str) -> str:
    return f"""
CREATE OR REPLACE FUNCTION optimization_run_riesame_job() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_tipo text; v_stato text; v_chiave text; v_atteso text := 'riesame';
BEGIN
    IF {tipi} THEN
        RETURN NEW;
    END IF;
    {scelta}
    SELECT j.tipo, j.stato, j.chiave_dedup INTO v_tipo, v_stato, v_chiave
    FROM public.tec_job j WHERE j.tenant_id = NEW.tenant_id AND j.id = NEW.source_job_id;
    IF v_tipo IS DISTINCT FROM 'pianificazione.' || v_atteso OR v_stato NOT IN ('in_coda', 'in_esecuzione')
       OR v_chiave IS NULL
       OR left(v_chiave, length(v_atteso) + 1 + 36 + 1) IS DISTINCT FROM v_atteso || ':' || NEW.site_id::text || ':' THEN
        RAISE EXCEPTION 'optimization_run: un % cita un job pianificazione.% della stessa sede, accodato o in esecuzione', v_atteso, v_atteso
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""


def _tabelle() -> None:
    op.execute(
        f"""
        CREATE TABLE operator_unavailability (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            period tstzrange NOT NULL,
            reason_code text NOT NULL CHECK (reason_code IN ({_in(MOTIVI_ASSENZA)})),
            vehicle_id uuid,
            vehicle_unavailability_id uuid,
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            ended_early_at timestamptz,
            ended_early_by uuid,
            cancelled_at timestamptz,
            cancelled_by uuid,
            CONSTRAINT operator_unavailability_periodo CHECK (NOT isempty(period) AND NOT lower_inf(period)
                AND lower_inc(period) AND NOT upper_inc(period)),
            CONSTRAINT operator_unavailability_fine_coerente CHECK ((ended_early_at IS NULL) = (ended_early_by IS NULL)),
            CONSTRAINT operator_unavailability_annullamento_coerente CHECK ((cancelled_at IS NULL) = (cancelled_by IS NULL)),
            CONSTRAINT operator_unavailability_recupero CHECK (
                (reason_code = 'recupero_mezzo') = (vehicle_unavailability_id IS NOT NULL)
                AND (vehicle_id IS NULL) = (vehicle_unavailability_id IS NULL)),
            CONSTRAINT operator_unavailability_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT operator_unavailability_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT operator_unavailability_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT operator_unavailability_fermo_fk FOREIGN KEY (tenant_id, vehicle_id, vehicle_unavailability_id)
                REFERENCES vehicle_unavailability (tenant_id, vehicle_id, id),
            CONSTRAINT operator_unavailability_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_unavailability_ended_early_by_fk FOREIGN KEY (tenant_id, ended_early_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_unavailability_cancelled_by_fk FOREIGN KEY (tenant_id, cancelled_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX operator_unavailability_periodo_idx ON operator_unavailability USING gist (tenant_id, operator_id, period) "
        "WHERE cancelled_at IS NULL"
    )
    op.execute(
        """
        CREATE FUNCTION operator_unavailability_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.ended_early_at IS NOT NULL OR NEW.cancelled_at IS NOT NULL THEN
                    RAISE EXCEPTION 'operator_unavailability: una nuova assenza nasce attiva' USING ERRCODE = '23514';
                END IF;
                IF lower(NEW.period) < now() - interval '5 minutes' THEN
                    RAISE EXCEPTION 'operator_unavailability: l''inizio non puo essere nel passato (tolleranza 5 minuti)'
                        USING ERRCODE = '23514';
                END IF;
                NEW.created_at := clock_timestamp();
                RETURN NEW;
            END IF;
            IF OLD.cancelled_at IS NOT NULL OR (NOT upper_inf(OLD.period) AND upper(OLD.period) <= now()) THEN
                RAISE EXCEPTION 'operator_unavailability: assenza annullata o gia conclusa' USING ERRCODE = '23514';
            END IF;
            IF to_jsonb(NEW) - '{period,ended_early_at,ended_early_by,cancelled_at,cancelled_by}'::text[]
               IS DISTINCT FROM to_jsonb(OLD) - '{period,ended_early_at,ended_early_by,cancelled_at,cancelled_by}'::text[]
               OR lower(NEW.period) IS DISTINCT FROM lower(OLD.period) THEN
                RAISE EXCEPTION 'operator_unavailability: identita, operatore, motivo e inizio sono immutabili'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.cancelled_at IS NOT NULL THEN
                IF NEW.period IS DISTINCT FROM OLD.period
                   OR (NEW.ended_early_at, NEW.ended_early_by) IS DISTINCT FROM (OLD.ended_early_at, OLD.ended_early_by)
                   OR now() >= lower(OLD.period) THEN
                    RAISE EXCEPTION 'operator_unavailability: l''annullamento e ammesso solo prima dell''inizio'
                        USING ERRCODE = '23514';
                END IF;
                NEW.cancelled_at := now();
            ELSIF NEW.ended_early_at IS NOT NULL THEN
                IF upper_inf(NEW.period) OR NOT (upper_inf(OLD.period) OR upper(NEW.period) < upper(OLD.period))
                   OR upper(NEW.period) < now() THEN
                    RAISE EXCEPTION 'operator_unavailability: la fine puo solo anticipare e non scendere sotto l''istante corrente'
                        USING ERRCODE = '23514';
                END IF;
                NEW.ended_early_at := now();
            ELSE
                RAISE EXCEPTION 'operator_unavailability: solo fine anticipata o annullamento' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER operator_unavailability_invarianti BEFORE INSERT OR UPDATE ON operator_unavailability "
        "FOR EACH ROW EXECUTE FUNCTION operator_unavailability_invarianti()"
    )
    op.execute(
        f"""
        CREATE TABLE scenario_visit (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            run_id uuid NOT NULL,
            proposal_id uuid,
            visit_id uuid NOT NULL,
            reason_codes text[] NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT scenario_visit_motivi_chiusi CHECK {_forma_motivi(CODICI_SCENARIO)},
            CONSTRAINT scenario_visit_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT scenario_visit_run_fk FOREIGN KEY (tenant_id, site_id, run_id)
                REFERENCES optimization_run (tenant_id, site_id, id),
            CONSTRAINT scenario_visit_proposal_fk FOREIGN KEY (tenant_id, site_id, proposal_id)
                REFERENCES planning_proposal (tenant_id, site_id, id),
            CONSTRAINT scenario_visit_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id)
                REFERENCES visit (tenant_id, site_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX scenario_visit_colpita_key ON scenario_visit (tenant_id, run_id, visit_id) WHERE proposal_id IS NULL"
    )
    op.execute(
        "CREATE UNIQUE INDEX scenario_visit_irrisolta_key ON scenario_visit (tenant_id, proposal_id, visit_id) "
        "WHERE proposal_id IS NOT NULL"
    )
    op.execute(
        f"""
        CREATE TABLE visit_delay_report (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            schedule_revision_id uuid NOT NULL,
            expected_start timestamptz NOT NULL,
            expected_end timestamptz NOT NULL,
            reason_code text NOT NULL CHECK (reason_code IN ({_in(MOTIVI_RITARDO)})),
            outcome text NOT NULL CHECK (outcome IN ({_in(ESITI_RITARDO)})),
            client_event_id uuid NOT NULL,
            recorded_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_delay_report_periodo CHECK (expected_start < expected_end
                AND expected_end <= expected_start + interval '24 hours'),
            CONSTRAINT visit_delay_report_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_delay_report_client_event_key UNIQUE (tenant_id, client_event_id),
            CONSTRAINT visit_delay_report_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id)
                REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT visit_delay_report_revision_fk FOREIGN KEY (tenant_id, visit_id, schedule_revision_id)
                REFERENCES visit_schedule_revision (tenant_id, visit_id, id),
            CONSTRAINT visit_delay_report_recorded_by_fk FOREIGN KEY (tenant_id, recorded_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX visit_delay_report_visita_idx ON visit_delay_report (tenant_id, visit_id, created_at DESC)"
    )
    op.execute(
        f"""
        CREATE TABLE visit_eta (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            schedule_revision_id uuid NOT NULL,
            expected_start timestamptz NOT NULL,
            expected_end timestamptz NOT NULL,
            state text NOT NULL CHECK (state IN ({_in(ESITI_RITARDO)})),
            report_id uuid NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_eta_pkey PRIMARY KEY (tenant_id, visit_id),
            CONSTRAINT visit_eta_periodo CHECK (expected_start < expected_end),
            CONSTRAINT visit_eta_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id) REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT visit_eta_revision_fk FOREIGN KEY (tenant_id, visit_id, schedule_revision_id)
                REFERENCES visit_schedule_revision (tenant_id, visit_id, id),
            CONSTRAINT visit_eta_report_fk FOREIGN KEY (tenant_id, report_id) REFERENCES visit_delay_report (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION visit_eta_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'UPDATE' AND (NEW.tenant_id, NEW.site_id, NEW.visit_id) IS DISTINCT FROM (OLD.tenant_id, OLD.site_id, OLD.visit_id) THEN
                RAISE EXCEPTION 'visit_eta: azienda, sede e visita sono immutabili' USING ERRCODE = '23514';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM public.visit v WHERE v.tenant_id = NEW.tenant_id AND v.id = NEW.visit_id
                           AND v.current_schedule_revision_id = NEW.schedule_revision_id) THEN
                RAISE EXCEPTION 'visit_eta: l''orario previsto riguarda la revisione corrente della visita' USING ERRCODE = '23514';
            END IF;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute("CREATE INDEX visit_eta_revisione_idx ON visit_eta (tenant_id, schedule_revision_id)")
    op.execute(
        "CREATE TRIGGER visit_eta_invarianti BEFORE INSERT OR UPDATE ON visit_eta "
        "FOR EACH ROW EXECUTE FUNCTION visit_eta_invarianti()"
    )
    op.execute(
        f"""
        CREATE TABLE planning_check (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            service_date date NOT NULL,
            kind text NOT NULL CHECK (kind IN ({_in(TIPI_CONTROLLO)})),
            observed_revision bigint NOT NULL CHECK (observed_revision >= 0),
            visits_checked integer NOT NULL CHECK (visits_checked >= 0),
            visits_to_fix integer NOT NULL CHECK (visits_to_fix BETWEEN 0 AND visits_checked),
            pending_occurrences integer NOT NULL CHECK (pending_occurrences >= 0),
            run_id uuid,
            source_job_id uuid,
            requested_by uuid,
            started_at timestamptz NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT planning_check_autore CHECK ((kind = 'manuale') = (requested_by IS NOT NULL)
                AND (kind = 'manuale') = (source_job_id IS NULL)),
            CONSTRAINT planning_check_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT planning_check_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT planning_check_run_fk FOREIGN KEY (tenant_id, site_id, run_id)
                REFERENCES optimization_run (tenant_id, site_id, id),
            CONSTRAINT planning_check_job_fk FOREIGN KEY (tenant_id, source_job_id) REFERENCES tec_job (tenant_id, id),
            CONSTRAINT planning_check_requested_by_fk FOREIGN KEY (tenant_id, requested_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    # quello programmato si fa una volta sola per giorno, anche con due worker
    op.execute(
        "CREATE UNIQUE INDEX planning_check_programmato_key ON planning_check (tenant_id, site_id, service_date, kind) "
        "WHERE kind <> 'manuale'"
    )
    op.execute(
        "CREATE INDEX planning_check_elenco_idx ON planning_check (tenant_id, site_id, created_at DESC, id)"
    )
    for tabella in SOLA_AGGIUNTA:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_change BEFORE UPDATE OR DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION pianificazione_sola_aggiunta()"
        )
    for tabella in ("operator_unavailability", "visit_eta"):
        op.execute(
            f"CREATE TRIGGER {tabella}_no_delete BEFORE DELETE ON {tabella} "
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
        "GRANT INSERT (id, tenant_id, site_id, operator_id, period, reason_code, vehicle_id, vehicle_unavailability_id, created_by), "
        "UPDATE (period, ended_early_at, ended_early_by, cancelled_at, cancelled_by) ON operator_unavailability TO hcm_runtime"
    )
    op.execute(
        "GRANT INSERT (tenant_id, site_id, run_id, proposal_id, visit_id, reason_codes) ON scenario_visit TO hcm_runtime"
    )
    op.execute(
        "GRANT INSERT (id, tenant_id, site_id, visit_id, schedule_revision_id, expected_start, expected_end, reason_code, outcome, "
        "client_event_id, recorded_by) ON visit_delay_report TO hcm_runtime"
    )
    op.execute(
        "GRANT INSERT (tenant_id, site_id, visit_id, schedule_revision_id, expected_start, expected_end, state, report_id), "
        "UPDATE (schedule_revision_id, expected_start, expected_end, state, report_id) ON visit_eta TO hcm_runtime"
    )
    op.execute(
        "GRANT INSERT (id, tenant_id, site_id, service_date, kind, observed_revision, visits_checked, visits_to_fix, "
        "pending_occurrences, run_id, source_job_id, requested_by, started_at) ON planning_check TO hcm_runtime"
    )


def upgrade() -> None:
    _elenchi(MOTIVI, ORIGINI)
    op.execute(
        """
        ALTER TABLE vehicle_unavailability
            ADD COLUMN immobilized boolean NOT NULL DEFAULT false,
            ADD COLUMN crew_return_at timestamptz,
            ADD CONSTRAINT vehicle_unavailability_immobilizzato CHECK (NOT immobilized OR reason_code = 'guasto'),
            ADD CONSTRAINT vehicle_unavailability_rientro_squadra CHECK (crew_return_at IS NULL
                OR (immobilized AND crew_return_at > lower(period)))
        """
    )
    op.execute("GRANT INSERT (immobilized, crew_return_at) ON vehicle_unavailability TO hcm_runtime")
    op.execute(
        FERMO_INVARIANTI.replace("{nuove}", ", NEW.immobilized, NEW.crew_return_at").replace(
            "{vecchie}", ", OLD.immobilized, OLD.crew_return_at"
        )
    )
    _elenco("optimization_run", "run_kind", (*RUN, "scenario"))
    _elenco("planning_proposal", "kind", (*KIND, "scenario"))
    op.execute(
        """
        ALTER TABLE optimization_run
            ALTER COLUMN request_id DROP NOT NULL,
            ADD CONSTRAINT optimization_run_richiesta CHECK (request_id IS NOT NULL OR run_kind = 'scenario'),
            DROP CONSTRAINT optimization_run_creatore,
            ADD CONSTRAINT optimization_run_creatore CHECK (CASE run_kind WHEN 'riesame' THEN true
                WHEN 'scenario' THEN (created_by IS NULL) = (source_job_id IS NOT NULL) ELSE created_by IS NOT NULL END),
            DROP CONSTRAINT optimization_run_job,
            ADD CONSTRAINT optimization_run_job CHECK (run_kind = 'scenario' OR (run_kind = 'riesame') = (source_job_id IS NOT NULL))
        """
    )
    op.execute(
        _corsa_del_job(
            "NEW.run_kind <> 'riesame' AND (NEW.run_kind <> 'scenario' OR NEW.source_job_id IS NULL)",
            "IF NEW.run_kind = 'scenario' THEN v_atteso := 'controllo'; END IF;",
        )
    )
    op.execute(CAMBI_PER_TIPO)
    _tabelle()


def downgrade() -> None:
    for tabella in (
        "optimization_run",
        "planning_proposal",
        "vehicle_unavailability",
        "visit_feasibility_current",
        "operational_conflict",
        "occurrence_review_outcome",
        "planning_review_request",
        *NUOVE,
    ):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    nuovi = f"ARRAY[{_in(MOTIVI_NUOVI)}]::text[]"
    conteggi = " + ".join(
        [
            *(f"(SELECT count(*) FROM public.{x})" for x in NUOVE),
            "(SELECT count(*) FROM public.optimization_run WHERE run_kind = 'scenario')",
            "(SELECT count(*) FROM public.planning_proposal WHERE kind = 'scenario')",
            "(SELECT count(*) FROM public.vehicle_unavailability WHERE immobilized)",
            *(
                f"(SELECT count(*) FROM public.{x} WHERE reason_codes && {nuovi} "
                f"OR source_kind NOT IN ({_in(ORIGINI_0049)}))"
                for x in ("visit_feasibility_current", "operational_conflict")
            ),
            f"(SELECT count(*) FROM public.occurrence_review_outcome WHERE reason_codes && {nuovi})",
            f"(SELECT count(*) FROM public.planning_review_request WHERE last_reasons && {nuovi})",
        ]
    )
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
                RAISE EXCEPTION 'downgrade 0058 rifiutato: esistono % righe di assenze, scenari, ritardi o controlli; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for tabella in (
        "planning_check",
        "visit_eta",
        "visit_delay_report",
        "scenario_visit",
        "operator_unavailability",
    ):
        op.execute(f"DROP TABLE {tabella}")
    op.execute("DROP FUNCTION visit_eta_invarianti()")
    op.execute("DROP FUNCTION operator_unavailability_invarianti()")
    op.execute(CAMBI_PER_TIPO_0050)
    op.execute(_corsa_del_job("NEW.run_kind <> 'riesame'", ""))
    op.execute(
        """
        ALTER TABLE optimization_run
            DROP CONSTRAINT optimization_run_richiesta,
            ALTER COLUMN request_id SET NOT NULL,
            DROP CONSTRAINT optimization_run_creatore,
            ADD CONSTRAINT optimization_run_creatore CHECK (created_by IS NOT NULL OR run_kind = 'riesame'),
            DROP CONSTRAINT optimization_run_job,
            ADD CONSTRAINT optimization_run_job CHECK ((run_kind = 'riesame') = (source_job_id IS NOT NULL))
        """
    )
    _elenco("planning_proposal", "kind", KIND)
    _elenco("optimization_run", "run_kind", RUN)
    op.execute(FERMO_INVARIANTI.replace("{nuove}", "").replace("{vecchie}", ""))
    op.execute(
        "ALTER TABLE vehicle_unavailability DROP CONSTRAINT vehicle_unavailability_immobilizzato, "
        "DROP CONSTRAINT vehicle_unavailability_rientro_squadra, DROP COLUMN crew_return_at, DROP COLUMN immobilized"
    )
    _elenchi(MOTIVI_0049, ORIGINI_0049)
