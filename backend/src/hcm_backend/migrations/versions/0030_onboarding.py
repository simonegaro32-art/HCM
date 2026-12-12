"""Onboarding guidato dell'azienda (W-CFG-010; REQ-CFG-010, CA-CFG-010-01).

HCM-07 DAT-007 (`onboarding_progress`: «progressi salvati; prontezza ricalcolata dalle entita ufficiali»),
HCM-03 BR-CFG-001, HCM-08 `GET T/onboarding` e `POST T/onboarding/complete`; DEC-69 (minimi D12).

Scelta tecnica: la PRONTEZZA non si salva (si ricalcola a ogni lettura da sedi, qualifiche e prestazioni);
si salvano solo i fatti che non stanno altrove. `onboarding_progress` ha quindi UNA riga per azienda, creata
alla prima scrittura (senza riga: passo iniziale, nulla confermato, versione visibile 0):
- `current_step`: il passo su cui riprendere (solo i passi disponibili in M04; quelli di M05 si aggiungono
  con una migrazione futura);
- `parameters_confirmed_at/_by`: la Direzione ha confermato i parametri (una volta sola, non si annulla);
- `completed_at/_by`: onboarding completato (una volta sola). Dopo il completamento la riga e CONGELATA:
  qualsiasi UPDATE e rifiutato (55000). Il completamento richiede i parametri confermati (CHECK).
- `version` (bigint, da 1) per l'`If-Match`: il trigger la incrementa a ogni UPDATE, aggiorna `updated_at`
  e mette le date di conferma e di completamento dall'orologio del database (mai dal client); vieta di
  cambiare `tenant_id`, `created_at` e una conferma gia data.
- `updated_by`, `parameters_confirmed_by`, `completed_by`: FK composte verso `account`.

RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id` (come 0028 e 0029). Privilegi minimi
(REVOKE ALL poi GRANT): `hcm_runtime` SELECT, INSERT e UPDATE a colonne (mai `version`, le date, `tenant_id`
in UPDATE; `completed_by` solo in UPDATE: una riga non nasce gia completata); nessun DELETE. Nessun
privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed, come 0027-0029): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una sola
riga: lo stato dell'onboarding e un dato dell'azienda. Con la tabella vuota toglie tabella, trigger e
funzione.

Revision ID: 0030
Revises: 0029
"""

from __future__ import annotations

from alembic import op

revision = "0030"
down_revision = "0029"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
PASSI = ("azienda", "sedi", "qualifiche", "prestazioni", "parametri", "verifica")  # disponibili in M04


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION onboarding_progress_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                NEW.version := 1;
                NEW.created_at := clock_timestamp();
                NEW.updated_at := NEW.created_at;
                NEW.parameters_confirmed_at := CASE WHEN NEW.parameters_confirmed_by IS NULL THEN NULL
                                                    ELSE NEW.created_at END;
                NEW.completed_at := CASE WHEN NEW.completed_by IS NULL THEN NULL ELSE NEW.created_at END;
                RETURN NEW;
            END IF;
            IF OLD.completed_by IS NOT NULL THEN
                RAISE EXCEPTION 'onboarding_progress: onboarding completato, nessuna modifica'
                    USING ERRCODE = '55000';
            END IF;
            IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.created_at IS DISTINCT FROM OLD.created_at
               OR (OLD.parameters_confirmed_by IS NOT NULL
                   AND (NEW.parameters_confirmed_by IS DISTINCT FROM OLD.parameters_confirmed_by
                        OR NEW.parameters_confirmed_at IS DISTINCT FROM OLD.parameters_confirmed_at)) THEN
                RAISE EXCEPTION 'onboarding_progress: azienda, creazione e conferma dei parametri immutabili'
                    USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            NEW.updated_at := clock_timestamp();
            IF OLD.parameters_confirmed_by IS NULL THEN
                NEW.parameters_confirmed_at := CASE WHEN NEW.parameters_confirmed_by IS NULL THEN NULL
                                                    ELSE NEW.updated_at END;
            END IF;
            NEW.completed_at := CASE WHEN NEW.completed_by IS NULL THEN NULL ELSE NEW.updated_at END;
            RETURN NEW;
        END
        $$
        """
    )
    passi = ", ".join(f"'{p}'" for p in PASSI)
    op.execute(
        f"""
        CREATE TABLE onboarding_progress (
            tenant_id uuid PRIMARY KEY REFERENCES tenant (id),
            current_step text NOT NULL CHECK (current_step IN ({passi})),
            parameters_confirmed_at timestamptz,
            parameters_confirmed_by uuid,
            completed_at timestamptz,
            completed_by uuid,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            updated_by uuid NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT onboarding_progress_conferma_coerente CHECK (
                (parameters_confirmed_at IS NULL) = (parameters_confirmed_by IS NULL)
            ),
            CONSTRAINT onboarding_progress_completamento_coerente CHECK (
                (completed_at IS NULL) = (completed_by IS NULL)
            ),
            CONSTRAINT onboarding_progress_completato_dopo_conferma CHECK (
                completed_by IS NULL OR parameters_confirmed_by IS NOT NULL
            ),
            CONSTRAINT onboarding_progress_updated_by_fk FOREIGN KEY (tenant_id, updated_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT onboarding_progress_confirmed_by_fk FOREIGN KEY (tenant_id, parameters_confirmed_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT onboarding_progress_completed_by_fk FOREIGN KEY (tenant_id, completed_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE TRIGGER onboarding_progress_invarianti BEFORE INSERT OR UPDATE ON onboarding_progress "
        "FOR EACH ROW EXECUTE FUNCTION onboarding_progress_invarianti()"
    )
    op.execute("ALTER TABLE onboarding_progress ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE onboarding_progress FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY onboarding_progress_tenant ON onboarding_progress "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute("REVOKE ALL ON onboarding_progress FROM hcm_runtime")
    op.execute("REVOKE ALL ON onboarding_progress FROM hcm_maintenance")
    op.execute("GRANT SELECT ON onboarding_progress TO hcm_runtime")
    op.execute(
        "GRANT INSERT (tenant_id, current_step, parameters_confirmed_by, updated_by) "
        "ON onboarding_progress TO hcm_runtime"
    )
    op.execute(
        "GRANT UPDATE (current_step, parameters_confirmed_by, completed_by, updated_by) "
        "ON onboarding_progress TO hcm_runtime"
    )


def downgrade() -> None:
    # Fail closed: lo stato dell'onboarding e un dato dell'azienda. Con FORCE RLS anche il proprietario vede
    # solo l'azienda del contesto: si esamina ogni azienda (come 0027-0029).
    op.execute("LOCK TABLE public.onboarding_progress IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.onboarding_progress);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0030 rifiutato: esistono % righe di onboarding; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP TABLE onboarding_progress")
    op.execute("DROP FUNCTION onboarding_progress_invarianti()")
