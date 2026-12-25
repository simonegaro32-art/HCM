"""Urgenze sul territorio: proposte urgenti, visite che ritardano e verifica con ogni paziente (W-URG-001, W-URG-002,
W-TER-001, W-TER-002; REQ-URG-001/002; HCM-06 MAT-018...020; HCM-07 `urgent_impact`, `appointment_change_verification`;
BR-URG-001/002/005; DEC-129...132; DoR M07 §7).

- `optimization_run.run_kind` e `planning_proposal.kind` ammettono `urgente`; `planning_proposal.search_level` dice in quale
  livello la proposta e stata trovata, solo per una proposta urgente e sempre per quella.
- `urgent_impact` (T,S, sola aggiunta): una riga per ogni visita gia confermata che la proposta fa cominciare piu tardi, con
  l'orario concordato, quello previsto finora, quello nuovo, il ritardo totale e la soglia con cui e stato ammesso. Un
  ritardo oltre la soglia non si puo nemmeno registrare (BR-URG-002).
- `appointment_change_verification.urgent_impact_id`: la verifica col paziente di una visita ritardata. Una sola per impatto.
- `occurrence_review_outcome.reason_codes` ammette anche `ritardo_oltre_soglia`: il riesame di un'urgenza dice perche aspetta.
- Trigger su `proposal_acceptance`: una proposta urgente non si accetta se manca la verifica di un impatto.
- Trigger differito su `route_stop`: una visita puo cominciare dopo l'orario concordato solo con un impatto verificato per
  quella visita, quell'orario concordato e quell'orario previsto. L'orario concordato non cambia mai.

Privilegi: `hcm_runtime` SELECT e INSERT a colonne. Nessun privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esiste una ricerca o una proposta urgente, o un esito di riesame
con il motivo nuovo.

Revision ID: 0056
Revises: 0055
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0056"
down_revision = "0055"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
RUN = "'slot_singolo', 'slot_serie', 'riesame', 'manuale'"
KIND = "'slot', 'serie', 'manuale'"
# Copia congelata dei motivi del riesame (0049, `riesame.MOTIVI_ATTESA`)
MOTIVI = (
    "fuori_turno", "in_pausa", "rientro_oltre_turno", "qualifica_mancante", "veicolo_indisponibile", "sovrapposizione",
    "ricomposizione_fuori_sede", "professionista_assente", "non_sincronizzati", "rientro_non_in_sede",
    "cambio_non_approvato", "non_consentito_fuori_sede", "da_approvare", "guida_mancante", "dati_non_disponibili",
    "fuori_finestra", "blocco_incoerente", "fermo_dopo_conferma", "trasferimento_dopo_conferma", "turno_cambiato",
    "account_sospeso", "oltre_turno", "non_valutata",
)  # fmt: skip
MOTIVI_ATTESA = (*MOTIVI, "ritardo_oltre_soglia")
FERMATA_IN_RITARDO = "route_stop_ritardo_verificato"


def _elenco(tabella: str, colonna: str, valori: str) -> None:
    op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {tabella}_{colonna}_check")
    op.execute(
        f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_{colonna}_check CHECK ({colonna} IN ({valori}))"
    )


def _motivi_riesame(codici: tuple[str, ...]) -> None:
    elenco = "ARRAY[" + ", ".join(f"'{c}'" for c in codici) + "]::text[]"
    op.execute(
        "ALTER TABLE occurrence_review_outcome DROP CONSTRAINT occurrence_review_outcome_motivi_chiusi, "
        "ADD CONSTRAINT occurrence_review_outcome_motivi_chiusi CHECK (reason_codes IS NOT NULL "
        "AND cardinality(reason_codes) <= 20 AND array_ndims(reason_codes) IS NOT DISTINCT FROM "
        f"CASE WHEN cardinality(reason_codes) = 0 THEN NULL ELSE 1 END AND reason_codes <@ {elenco})"
    )


def upgrade() -> None:
    _motivi_riesame(MOTIVI_ATTESA)
    _elenco("optimization_run", "run_kind", f"{RUN}, 'urgente'")
    _elenco("planning_proposal", "kind", f"{KIND}, 'urgente'")
    op.execute(
        "ALTER TABLE planning_proposal ADD COLUMN search_level text, "
        "ADD CONSTRAINT planning_proposal_livello CHECK ((kind = 'urgente') = (search_level IS NOT NULL)), "
        "ADD CONSTRAINT planning_proposal_search_level_check CHECK (search_level IN ('territorio', 'sede'))"
    )
    op.execute("GRANT INSERT (search_level) ON planning_proposal TO hcm_runtime")
    op.execute(
        """
        CREATE TABLE urgent_impact (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            proposal_id uuid NOT NULL,
            affected_visit_id uuid NOT NULL,
            agreed_start timestamptz NOT NULL,
            previous_start timestamptz NOT NULL,
            predicted_start timestamptz NOT NULL,
            predicted_delay_s integer NOT NULL,
            threshold_s integer NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT urgent_impact_piu_tardi CHECK (agreed_start <= previous_start AND previous_start < predicted_start),
            CONSTRAINT urgent_impact_ritardo CHECK (extract(epoch FROM predicted_start - agreed_start) = predicted_delay_s),
            CONSTRAINT urgent_impact_entro_soglia CHECK (predicted_delay_s <= threshold_s),
            -- il massimo del parametro `urgent_max_delay_minutes`: nessuna soglia lo supera, nemmeno per errore
            CONSTRAINT urgent_impact_soglia CHECK (threshold_s BETWEEN 300 AND 3600),
            CONSTRAINT urgent_impact_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT urgent_impact_visita_key UNIQUE (tenant_id, affected_visit_id, id),
            CONSTRAINT urgent_impact_una_per_visita_key UNIQUE (tenant_id, proposal_id, affected_visit_id),
            CONSTRAINT urgent_impact_proposal_fk FOREIGN KEY (tenant_id, site_id, proposal_id)
                REFERENCES planning_proposal (tenant_id, site_id, id),
            CONSTRAINT urgent_impact_visit_fk FOREIGN KEY (tenant_id, site_id, affected_visit_id)
                REFERENCES visit (tenant_id, site_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION urgent_impact_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM public.planning_proposal p WHERE p.tenant_id = NEW.tenant_id
                           AND p.id = NEW.proposal_id AND p.kind = 'urgente' AND p.search_level = 'territorio') THEN
                RAISE EXCEPTION 'urgent_impact: solo una proposta urgente sul territorio ritarda altre visite'
                    USING ERRCODE = '23514';
            END IF;
            NEW.created_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER urgent_impact_invarianti BEFORE INSERT ON urgent_impact "
        "FOR EACH ROW EXECUTE FUNCTION urgent_impact_invarianti()"
    )
    op.execute(
        "CREATE TRIGGER urgent_impact_no_change BEFORE UPDATE OR DELETE ON urgent_impact "
        "FOR EACH ROW EXECUTE FUNCTION pianificazione_sola_aggiunta()"
    )
    op.execute(
        "CREATE TRIGGER urgent_impact_no_truncate BEFORE TRUNCATE ON urgent_impact "
        "FOR EACH STATEMENT EXECUTE FUNCTION pianificazione_sola_aggiunta()"
    )
    op.execute("ALTER TABLE urgent_impact ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE urgent_impact FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY urgent_impact_tenant ON urgent_impact "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute("REVOKE ALL ON urgent_impact FROM hcm_runtime, hcm_maintenance")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_retention') THEN
                REVOKE ALL ON urgent_impact FROM hcm_retention;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_platform') THEN
                REVOKE ALL ON urgent_impact FROM hcm_platform;
            END IF;
        END
        $$
        """
    )
    op.execute("GRANT SELECT ON urgent_impact TO hcm_runtime")
    op.execute(
        "GRANT INSERT (id, tenant_id, site_id, proposal_id, affected_visit_id, agreed_start, previous_start, "
        "predicted_start, predicted_delay_s, threshold_s) ON urgent_impact TO hcm_runtime"
    )

    op.execute(
        "ALTER TABLE appointment_change_verification ADD COLUMN urgent_impact_id uuid, "
        "ADD CONSTRAINT appointment_change_verification_impatto_fk FOREIGN KEY (tenant_id, visit_id, urgent_impact_id) "
        "REFERENCES urgent_impact (tenant_id, affected_visit_id, id), "
        "ADD CONSTRAINT appointment_change_verification_impatto_key UNIQUE (tenant_id, urgent_impact_id)"
    )
    op.execute("GRANT INSERT (urgent_impact_id) ON appointment_change_verification TO hcm_runtime")
    op.execute(
        """
        CREATE FUNCTION proposal_acceptance_impatti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF EXISTS (SELECT 1 FROM public.urgent_impact i WHERE i.tenant_id = NEW.tenant_id
                       AND i.proposal_id = NEW.proposal_id
                       AND NOT EXISTS (SELECT 1 FROM public.appointment_change_verification v
                                       WHERE v.tenant_id = i.tenant_id AND v.urgent_impact_id = i.id)) THEN
                RAISE EXCEPTION 'proposal_acceptance: manca la verifica col paziente di una visita ritardata'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER proposal_acceptance_impatti BEFORE INSERT ON proposal_acceptance "
        "FOR EACH ROW EXECUTE FUNCTION proposal_acceptance_impatti()"
    )
    op.execute(
        f"""
        CREATE FUNCTION {FERMATA_IN_RITARDO}() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            -- sotto RLS un contesto diverso non vedrebbe righe: mai un via libera silenzioso (come 0047)
            IF NULLIF(current_setting('hcm.tenant_id', true), '')::uuid IS DISTINCT FROM NEW.tenant_id THEN
                RAISE EXCEPTION 'route_stop: contesto dell''azienda assente o cambiato prima del commit' USING ERRCODE = '23514';
            END IF;
            IF EXISTS (
                SELECT 1 FROM public.visit_schedule_revision r
                JOIN public.visit_agreement_revision g ON g.tenant_id = r.tenant_id AND g.id = r.agreement_revision_id
                WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.visit_schedule_revision_id
                  AND NEW.planned_start > g.agreed_start
                  AND NOT EXISTS (
                      SELECT 1 FROM public.urgent_impact i
                      JOIN public.appointment_change_verification v
                        ON v.tenant_id = i.tenant_id AND v.urgent_impact_id = i.id
                      WHERE i.tenant_id = r.tenant_id AND i.affected_visit_id = r.visit_id
                        AND i.agreed_start = g.agreed_start AND i.predicted_start = NEW.planned_start)
            ) THEN
                RAISE EXCEPTION 'route_stop: un ritardo sull''orario concordato vuole la verifica col paziente'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    # l'orario previsto accanto a quello concordato, per ogni visita in elenco
    op.execute(
        "CREATE INDEX route_stop_revisione_idx ON route_stop (tenant_id, visit_schedule_revision_id) "
        "WHERE visit_schedule_revision_id IS NOT NULL"
    )
    op.execute(
        f"CREATE CONSTRAINT TRIGGER {FERMATA_IN_RITARDO} AFTER INSERT ON route_stop "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (NEW.visit_schedule_revision_id IS NOT NULL) "
        f"EXECUTE FUNCTION {FERMATA_IN_RITARDO}()"
    )


def downgrade() -> None:
    for tabella in (
        "optimization_run",
        "planning_proposal",
        "appointment_change_verification",
        "route_stop",
        "occurrence_review_outcome",
    ):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot
                    + (SELECT count(*) FROM public.optimization_run WHERE run_kind = 'urgente')
                    + (SELECT count(*) FROM public.planning_proposal WHERE kind = 'urgente')
                    + (SELECT count(*) FROM public.occurrence_review_outcome
                       WHERE 'ritardo_oltre_soglia' = ANY (reason_codes));
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0056 rifiutato: esistono % ricerche, proposte o esiti di urgenze; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP INDEX route_stop_revisione_idx")
    op.execute(f"DROP TRIGGER {FERMATA_IN_RITARDO} ON route_stop")
    op.execute("DROP TRIGGER proposal_acceptance_impatti ON proposal_acceptance")
    op.execute("ALTER TABLE appointment_change_verification DROP COLUMN urgent_impact_id")
    op.execute("DROP TABLE urgent_impact")
    for funzione in (FERMATA_IN_RITARDO, "proposal_acceptance_impatti", "urgent_impact_invarianti"):
        op.execute(f"DROP FUNCTION {funzione}()")
    op.execute("ALTER TABLE planning_proposal DROP COLUMN search_level")
    _elenco("planning_proposal", "kind", KIND)
    _elenco("optimization_run", "run_kind", RUN)
    _motivi_riesame(MOTIVI)
