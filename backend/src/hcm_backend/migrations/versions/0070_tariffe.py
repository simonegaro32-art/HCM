"""Tariffe per i costi e i ricavi stimati (W-REP-005; HCM-07 §13 `economic_rate_revision`; HCM-11 §8.1; DEC-198; DoR M10 §6).

- `economic_rate_revision` (T,A): costo orario per qualifica o per una persona, costo al chilometro, ricavo di una prestazione. Vale da
  `effective_from` (giorno locale di ogni sede) fino alla data successiva della stessa voce; `value` nullo = da quel giorno nessuna tariffa.
- Sola aggiunta: una riga non cambia e non si cancella. Una correzione scrive una riga nuova con la stessa data e segna la vecchia come
  superata, una volta. In vigore ce n'e una sola per voce e data: lo impone l'indice, quindi due tariffe non si sovrappongono mai.
- Scrive solo una persona della Direzione attiva. Niente paghe, fatture o scritture contabili.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono tariffe.

Revision ID: 0070
Revises: 0069
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0070"
down_revision = "0069"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
T = "economic_rate_revision"
MASSIMO = 100_000  # euro: ferma un errore di battitura, non e un limite aziendale
MOTIVI = ("valore_sbagliato", "data_sbagliata", "tariffa_mancante", "altro")


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE {T} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            rate_kind text NOT NULL,
            qualification_id uuid,
            operator_id uuid,
            service_id uuid,
            currency text NOT NULL DEFAULT 'EUR' CHECK (currency = 'EUR'),
            unit text NOT NULL,
            value numeric(10, 4) CHECK (value BETWEEN 0 AND {MASSIMO}),
            effective_from date NOT NULL CHECK (effective_from BETWEEN '2000-01-01' AND '2200-01-01'),
            correction_reason text CHECK (correction_reason IN ({", ".join(f"'{m}'" for m in MOTIVI)})),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            created_by uuid NOT NULL,
            superseded_at timestamptz,
            superseded_by uuid,
            CONSTRAINT {T}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {T}_voce CHECK (CASE rate_kind
                WHEN 'orario_qualifica' THEN unit = 'ora' AND qualification_id IS NOT NULL AND operator_id IS NULL AND service_id IS NULL
                WHEN 'orario_operatore' THEN unit = 'ora' AND operator_id IS NOT NULL AND qualification_id IS NULL AND service_id IS NULL
                WHEN 'chilometro' THEN unit = 'km' AND qualification_id IS NULL AND operator_id IS NULL AND service_id IS NULL
                WHEN 'ricavo_prestazione' THEN unit = 'visita' AND service_id IS NOT NULL AND qualification_id IS NULL AND operator_id IS NULL
                ELSE false END),
            CONSTRAINT {T}_superata CHECK ((superseded_at IS NULL) = (superseded_by IS NULL) AND superseded_at >= created_at),
            CONSTRAINT {T}_qualification_fk FOREIGN KEY (tenant_id, qualification_id) REFERENCES qualification (tenant_id, id),
            CONSTRAINT {T}_operator_fk FOREIGN KEY (tenant_id, operator_id) REFERENCES operator (tenant_id, id),
            CONSTRAINT {T}_service_fk FOREIGN KEY (tenant_id, service_id) REFERENCES service_catalog (tenant_id, id),
            CONSTRAINT {T}_created_by_fk FOREIGN KEY (tenant_id, created_by) REFERENCES account (tenant_id, id),
            CONSTRAINT {T}_superseded_by_fk FOREIGN KEY (tenant_id, superseded_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        f"CREATE UNIQUE INDEX {T}_in_vigore_key ON {T} (tenant_id, rate_kind, "
        "COALESCE(qualification_id, operator_id, service_id, '00000000-0000-0000-0000-000000000000'::uuid), effective_from) "
        "WHERE superseded_at IS NULL"
    )
    # DEFINER: legge gli account qualunque sia il ruolo che scrive. RLS FORCE vale anche qui.
    op.execute(
        f"""
        CREATE FUNCTION {T}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_chi uuid := CASE TG_OP WHEN 'INSERT' THEN NEW.created_by ELSE NEW.superseded_by END;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.superseded_at IS NOT NULL THEN
                    RAISE EXCEPTION '{T}: nasce in vigore' USING ERRCODE = '23514';
                END IF;
            ELSIF OLD.superseded_at IS NOT NULL OR NEW.superseded_at IS NULL
                OR (to_jsonb(NEW) - ARRAY['superseded_at', 'superseded_by']) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['superseded_at', 'superseded_by']) THEN
                RAISE EXCEPTION '{T}: una tariffa si puo solo segnare come superata, una volta' USING ERRCODE = '55000';
            END IF;
            IF NOT EXISTS (SELECT 1 FROM public.account a WHERE a.tenant_id = NEW.tenant_id AND a.id = v_chi
                    AND a.status = 'attivo' AND a.role_code = 'direzione') THEN
                RAISE EXCEPTION '{T}: serve una persona della Direzione' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(f"REVOKE ALL ON FUNCTION {T}_controllo() FROM PUBLIC")
    op.execute(
        f"CREATE TRIGGER {T}_controllo BEFORE INSERT OR UPDATE ON {T} FOR EACH ROW EXECUTE FUNCTION {T}_controllo()"
    )
    op.execute(
        f"CREATE TRIGGER {T}_no_delete BEFORE DELETE ON {T} FOR EACH ROW EXECUTE FUNCTION pianificazione_senza_cancellazione()"
    )
    op.execute(
        f"CREATE TRIGGER {T}_no_truncate BEFORE TRUNCATE ON {T} FOR EACH STATEMENT EXECUTE FUNCTION pianificazione_senza_cancellazione()"
    )
    op.execute(f"ALTER TABLE {T} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {T} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {T}_tenant ON {T} USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute(f"REVOKE ALL ON {T} FROM hcm_runtime, hcm_maintenance")
    op.execute(
        f"""
        DO $$
        DECLARE v_ruolo text;
        BEGIN
            FOREACH v_ruolo IN ARRAY ARRAY['hcm_retention', 'hcm_platform'] LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_ruolo) THEN
                    EXECUTE format('REVOKE ALL ON {T} FROM %I', v_ruolo);
                END IF;
            END LOOP;
        END
        $$
        """
    )
    op.execute(
        f"GRANT SELECT, INSERT (id, tenant_id, rate_kind, qualification_id, operator_id, service_id, unit, value, effective_from, "
        f"correction_reason, created_by), UPDATE (superseded_at, superseded_by) ON {T} TO hcm_runtime"
    )


def downgrade() -> None:
    op.execute(f"LOCK TABLE public.{T} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{T});
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0070 rifiutato: esistono % tariffe; sono dati dell''azienda e non si cancellano. '
                    'Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute(f"DROP TABLE {T}")
    op.execute(f"DROP FUNCTION {T}_controllo()")
