"""Modifiche assistite di UNA visita e assegnazione manuale (W-HUB-009, W-HUB-003, W-REQ-009, W-HUB-030; REQ-HUB-003,
REQ-HUB-009, REQ-REQ-009, REQ-HUB-030; HCM-07 §9 `plan_revision`, `visit_agreement_revision`; HCM-08 `manual-previews`;
BR-ORG-004/005, BR-ADM-001; DEC-105; DoR M06 §9.2).

Nessuna tabella nuova: un'anteprima manuale e una proposta (`planning_proposal`) di tipo `manuale` con UN solo cambio.
Restano quindi validi RLS, FK composte, privilegi, digest, ambiti osservati e ricevuta idempotente di 0047.

- `optimization_run.run_kind` e `planning_proposal.kind` ammettono `manuale` (nessun calcolo di ottimizzazione).
- `proposal_change`: `visit_id` e `base_schedule_revision_id` (insieme) quando il cambio riguarda una visita gia
  confermata; `source_address_id` solo se l'accordo passa al domicilio corrente del paziente (altrimenti si copia lo
  snapshot dell'accordo). Un trigger li ammette solo in una proposta `manuale`, e in una proposta `manuale` entra un
  solo cambio: nessuna modifica massiva nemmeno a livello di dati (CA-HUB-005-01).
- `schedule_revision`: `cause` ammette `modifica`, che richiede `reason_code` da un elenco chiuso PROVVISORIO.
- Catena delle revisioni: la revisione corrente di una visita cambia solo verso una revisione che dichiara di sostituire
  proprio quella corrente (`supersedes_id`): una modifica basata su una versione vecchia non sovrascrive quella nuova.
- Ogni accordo ha la SUA verifica col paziente (UNIQUE): una modifica dell'accordo non riusa la stessa riga
  (che sia anche SUCCESSIVA a quella di prima lo controlla `modifiche.py`).
- Vincolo differito: dopo una modifica nessuna occupazione dei blocchi superati della visita resta attiva (le risorse
  lasciate si liberano davvero).

Rollback (fail closed): `downgrade` rifiuta (55000) se esiste una proposta o una corsa `manuale` o una revisione
`modifica` (azienda per azienda); altrimenti toglie colonne, vincoli e trigger e ripristina gli elenchi di 0049.

Revision ID: 0050
Revises: 0049
"""

# ruff: noqa: E501 (SQL e testo della migrazione)
from __future__ import annotations

from alembic import op

revision = "0050"
down_revision = "0049"
branch_labels = None
depends_on = None

# Copia congelata di `modifiche.MOTIVI` (un test le confronta). PROVVISORIO (DEC-105).
MOTIVI = (
    "richiesta_paziente",
    "indisponibilita_risorsa",
    "esigenza_operativa",
    "correzione_dati",
    "altro",
)


def _in(codici: tuple[str, ...]) -> str:
    return ", ".join(f"'{c}'" for c in codici)


def _elenco(tabella: str, colonna: str, valori: tuple[str, ...]) -> None:
    op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {tabella}_{colonna}_check")
    op.execute(
        f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_{colonna}_check CHECK ({colonna} IN ({_in(valori)}))"
    )


def upgrade() -> None:
    _elenco("optimization_run", "run_kind", ("slot_singolo", "slot_serie", "riesame", "manuale"))
    _elenco("planning_proposal", "kind", ("slot", "serie", "manuale"))
    _elenco("schedule_revision", "cause", ("conferma", "modifica"))
    op.execute(
        f"""
        ALTER TABLE schedule_revision
            ADD COLUMN reason_code text CONSTRAINT schedule_revision_reason_code_check CHECK (reason_code IN ({_in(MOTIVI)})),
            ADD CONSTRAINT schedule_revision_motivo CHECK ((cause = 'modifica') = (reason_code IS NOT NULL))
        """
    )
    op.execute("GRANT INSERT (reason_code) ON schedule_revision TO hcm_runtime")

    op.execute(
        """
        ALTER TABLE proposal_change
            ADD COLUMN visit_id uuid,
            ADD COLUMN base_schedule_revision_id uuid,
            ADD COLUMN source_address_id uuid,
            ADD CONSTRAINT proposal_change_visita_e_base CHECK ((visit_id IS NULL) = (base_schedule_revision_id IS NULL)),
            ADD CONSTRAINT proposal_change_domicilio_di_visita CHECK (source_address_id IS NULL OR visit_id IS NOT NULL),
            ADD CONSTRAINT proposal_change_visit_fk FOREIGN KEY (tenant_id, visit_id, occurrence_id)
                REFERENCES visit (tenant_id, id, occurrence_id),
            ADD CONSTRAINT proposal_change_base_fk FOREIGN KEY (tenant_id, visit_id, base_schedule_revision_id)
                REFERENCES visit_schedule_revision (tenant_id, visit_id, id),
            ADD CONSTRAINT proposal_change_address_fk FOREIGN KEY (tenant_id, source_address_id)
                REFERENCES patient_address (tenant_id, id)
        """
    )
    op.execute(
        "GRANT INSERT (visit_id, base_schedule_revision_id, source_address_id) ON proposal_change TO hcm_runtime"
    )
    op.execute(
        """
        CREATE FUNCTION proposal_change_manuale() RETURNS trigger LANGUAGE plpgsql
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
    )
    op.execute(
        "CREATE TRIGGER proposal_change_manuale BEFORE INSERT ON proposal_change "
        "FOR EACH ROW EXECUTE FUNCTION proposal_change_manuale()"
    )

    op.execute(
        "ALTER TABLE visit_agreement_revision ADD CONSTRAINT visit_agreement_revision_verification_key "
        "UNIQUE (tenant_id, patient_verification_id)"
    )
    op.execute(
        """
        CREATE FUNCTION visit_revisione_in_catena() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM public.visit_schedule_revision r
                           WHERE r.tenant_id = NEW.tenant_id AND r.visit_id = NEW.id
                             AND r.id = NEW.current_schedule_revision_id
                             AND r.supersedes_id = OLD.current_schedule_revision_id) THEN
                RAISE EXCEPTION 'visit: la nuova revisione deve sostituire quella corrente' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER visit_revisione_in_catena AFTER UPDATE OF current_schedule_revision_id ON visit "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "WHEN (OLD.current_schedule_revision_id IS DISTINCT FROM NEW.current_schedule_revision_id) "
        "EXECUTE FUNCTION visit_revisione_in_catena()"
    )
    op.execute(
        """
        CREATE FUNCTION visit_risorse_liberate() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            -- sotto RLS un contesto diverso non vedrebbe righe: mai un via libera silenzioso (come 0047)
            IF NULLIF(current_setting('hcm.tenant_id', true), '')::uuid IS DISTINCT FROM NEW.tenant_id THEN
                RAISE EXCEPTION 'visit: contesto dell''azienda assente o cambiato prima del commit' USING ERRCODE = '23514';
            END IF;
            IF EXISTS (
                SELECT 1 FROM public.visit_role_assignment a
                JOIN public.visit_schedule_revision r ON r.tenant_id = a.tenant_id AND r.id = a.visit_schedule_revision_id
                WHERE a.tenant_id = NEW.tenant_id AND a.visit_id = NEW.id AND r.state = 'superata'
                  AND (EXISTS (SELECT 1 FROM public.operator_commitment c WHERE c.tenant_id = a.tenant_id
                               AND c.route_block_id = a.route_block_id AND c.active)
                       OR EXISTS (SELECT 1 FROM public.vehicle_commitment c WHERE c.tenant_id = a.tenant_id
                                  AND c.route_block_id = a.route_block_id AND c.active))
            ) THEN
                RAISE EXCEPTION 'visit: le risorse di una revisione superata restano occupate' USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        "CREATE CONSTRAINT TRIGGER visit_risorse_liberate AFTER UPDATE OF current_schedule_revision_id ON visit "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW "
        "WHEN (OLD.current_schedule_revision_id IS DISTINCT FROM NEW.current_schedule_revision_id) "
        "EXECUTE FUNCTION visit_risorse_liberate()"
    )


def downgrade() -> None:
    for tabella in ("schedule_revision", "optimization_run", "planning_proposal", "proposal_change"):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot
                    + (SELECT count(*) FROM public.optimization_run WHERE run_kind = 'manuale')
                    + (SELECT count(*) FROM public.planning_proposal WHERE kind = 'manuale')
                    + (SELECT count(*) FROM public.schedule_revision WHERE cause = 'modifica');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0050 rifiutato: esistono % righe di anteprime o modifiche manuali; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP TRIGGER visit_risorse_liberate ON visit")
    op.execute("DROP TRIGGER visit_revisione_in_catena ON visit")
    op.execute("DROP TRIGGER proposal_change_manuale ON proposal_change")
    for funzione in ("visit_risorse_liberate", "visit_revisione_in_catena", "proposal_change_manuale"):
        op.execute(f"DROP FUNCTION {funzione}()")
    op.execute(
        "ALTER TABLE visit_agreement_revision DROP CONSTRAINT visit_agreement_revision_verification_key"
    )
    op.execute(
        "ALTER TABLE proposal_change DROP CONSTRAINT proposal_change_visita_e_base, "
        "DROP CONSTRAINT proposal_change_domicilio_di_visita, DROP CONSTRAINT proposal_change_visit_fk, "
        "DROP CONSTRAINT proposal_change_base_fk, DROP CONSTRAINT proposal_change_address_fk, "
        "DROP COLUMN source_address_id, DROP COLUMN base_schedule_revision_id, DROP COLUMN visit_id"
    )
    op.execute(
        "ALTER TABLE schedule_revision DROP CONSTRAINT schedule_revision_motivo, DROP COLUMN reason_code"
    )
    _elenco("schedule_revision", "cause", ("conferma",))
    _elenco("planning_proposal", "kind", ("slot", "serie"))
    _elenco("optimization_run", "run_kind", ("slot_singolo", "slot_serie", "riesame"))
