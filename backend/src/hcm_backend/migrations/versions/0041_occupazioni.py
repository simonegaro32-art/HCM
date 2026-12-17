"""Occupazioni esclusive di operatori e veicoli (W-VEH-001; REQ-VEH-001, CA-VEH-001-01, TV-VEH-001; HCM-03
BR-VEH-001, BR-TIM-007, SC-03-02, SC-03-11; HCM-06 MAT-009; HCM-07 §9 `operator_commitment`,
`vehicle_commitment`, §9.2 vincoli transazionali, DAT-003, DAT-019; DoR M05 §1.2 punto 4).

Le occupazioni sono la proiezione CANONICA di quando una persona o un mezzo sono impegnati (viaggio, attesa,
servizio e rientro compresi, HCM-07:167-168): il database rende IMPOSSIBILE la doppia occupazione
(HCM-15:157), anche con due conferme concorrenti (SC-03-11: la prima vince, la seconda fallisce).

- `operator_commitment` e `vehicle_commitment`: `occupied_range` e un `tstzrange` semiaperto `[inizio, fine)`
  non vuoto con entrambi gli estremi. `EXCLUDE USING gist (tenant_id =, operator_id|vehicle_id =,
  occupied_range &&) WHERE (active)`: SENZA `site_id` nella chiave (un trasferimento non permette due impegni
  simultanei in sedi diverse, HCM-07:184). Storico, proposte e indisponibilita reali NON entrano nel vincolo:
  le proposte non scrivono qui (DAT-013), le indisponibilita stanno in `vehicle_unavailability`.
- `kind` = `blocco` (un blocco di percorso; valori nuovi in M06 se servono). `route_block_id` e
  `source_plan_revision_id` sono facoltativi e SENZA FK: le tabelle del piano nascono in M06, che aggiungera
  le FK composte per espansione (DoR M05 §1.2 punto 4). Nessuna rotta API scrive qui in M05: scrive solo il
  servizio interno `occupazioni.conferma`, usato dalle prove e, in M06, dalla conferma delle visite.
- Sede (DAT-003, HCM-07:186 «la sede nel blocco e una proprieta temporalmente verificata»): per il veicolo
  la FK composta `(tenant_id, site_id, vehicle_id)` verso il nuovo vincolo unico `vehicle (tenant_id, site_id,
  id)` impedisce un mezzo di un'altra sede (CA-VEH-001-01: «un veicolo di altra sede non e usato»; la sede
  del veicolo e immutabile, 0033). Per l'operatore il trigger verifica che `site_id` sia la sua sede
  OPERATIVA per tutto l'intervallo: la destinazione di un trasferimento non annullato che CONTIENE
  l'intervallo, oppure la sede principale se nessun trasferimento lo tocca; un intervallo a cavallo di un
  confine di sede e rifiutato. Operatore e veicolo devono essere `attivo` all'inserimento e il veicolo senza
  indisponibilita non annullate sull'intervallo. Le righe di operatore e veicolo sono lette `FOR SHARE`: un
  trasferimento, un fermo, un rientro o un cambio di stato concorrenti (che le prendono `FOR UPDATE`) si
  serializzano con la conferma. Il controllo inverso (un fermo o un trasferimento nati DOPO un'occupazione
  gia confermata) non rifiuta: e un conflitto da segnalare con alert e nuova valutazione in M06 (HCM-07 §8
  «accettare conflitto e alert»; DEC-83).
- `created_by`/`deactivated_by` sono account della stessa azienda (FK composte) scelti dal servizio interno
  dall'attore autenticato; il database non li lega alla sessione (come gli altri `*_by` dello schema).
- Invarianti (trigger, SQLSTATE 23514 o 55000): si inserisce solo attiva; l'unica modifica ammessa e la
  DISATTIVAZIONE (`active` da vero a falso con `deactivated_at/by`, istante fissato dal database), una volta
  sola; tutto il resto e immutabile. Nessun DELETE o TRUNCATE per nessuno: lo storico resta (una conferma che
  sostituisce disattiva le vecchie e inserisce le nuove nella stessa transazione, HCM-07:186).

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT, INSERT a colonne e UPDATE solo di `active`,
`deactivated_at`, `deactivated_by`. Nessun privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed, come 0032-0040): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una sola
occupazione (azienda per azienda). Con le tabelle vuote le toglie con il vincolo unico aggiunto al veicolo.

Revision ID: 0041
Revises: 0040
"""

from __future__ import annotations

from alembic import op

revision = "0041"
down_revision = "0040"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
PERIODO_VALIDO = (
    "NOT isempty(occupied_range) AND NOT lower_inf(occupied_range) AND NOT upper_inf(occupied_range) "
    "AND lower_inc(occupied_range) AND NOT upper_inc(occupied_range)"
)
# tabella -> (colonna della risorsa, FK della risorsa)
TABELLE = {
    "operator_commitment": (
        "operator_id",
        "FOREIGN KEY (tenant_id, operator_id) REFERENCES operator (tenant_id, id)",
    ),
    "vehicle_commitment": (
        "vehicle_id",
        "FOREIGN KEY (tenant_id, site_id, vehicle_id) REFERENCES vehicle (tenant_id, site_id, id)",
    ),
}
INSERT_COMUNI = (
    "tenant_id, site_id, occupied_range, kind, route_block_id, source_plan_revision_id, created_by"
)
UPDATE = "active, deactivated_at, deactivated_by"

# Verifiche all'inserimento, specifiche della risorsa (dentro la funzione del trigger).
VERIFICA = {
    "operator_commitment": """
                SELECT o.main_site_id, o.status INTO v_principale, v_stato
                FROM public.operator o WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.operator_id
                FOR SHARE;  -- attende un trasferimento o un cambio di stato in corso (FOR UPDATE)
                IF v_stato IS DISTINCT FROM 'attivo' THEN
                    RAISE EXCEPTION 'operator_commitment: operatore non attivo' USING ERRCODE = '23514';
                END IF;
                IF EXISTS (
                    SELECT 1 FROM public.operator_site_assignment a
                    WHERE a.tenant_id = NEW.tenant_id AND a.operator_id = NEW.operator_id
                      AND a.cancelled_at IS NULL AND a.period && NEW.occupied_range
                ) THEN
                    IF NOT EXISTS (
                        SELECT 1 FROM public.operator_site_assignment a
                        WHERE a.tenant_id = NEW.tenant_id AND a.operator_id = NEW.operator_id
                          AND a.cancelled_at IS NULL AND a.period @> NEW.occupied_range
                          AND a.destination_site_id = NEW.site_id
                    ) THEN
                        RAISE EXCEPTION 'operator_commitment: sede non operativa dell''operatore '
                            'per tutto l''intervallo' USING ERRCODE = '23514';
                    END IF;
                ELSIF v_principale IS DISTINCT FROM NEW.site_id THEN
                    RAISE EXCEPTION 'operator_commitment: la sede non e la sede operativa dell''operatore'
                        USING ERRCODE = '23514';
                END IF;""",
    "vehicle_commitment": """
                SELECT v.status INTO v_stato FROM public.vehicle v
                WHERE v.tenant_id = NEW.tenant_id AND v.id = NEW.vehicle_id
                FOR SHARE;  -- attende un fermo, un rientro o un cambio di stato in corso (FOR UPDATE)
                IF v_stato IS DISTINCT FROM 'attivo' OR EXISTS (
                    SELECT 1 FROM public.vehicle_unavailability u
                    WHERE u.tenant_id = NEW.tenant_id AND u.vehicle_id = NEW.vehicle_id
                      AND u.cancelled_at IS NULL AND u.period && NEW.occupied_range
                ) THEN
                    RAISE EXCEPTION 'vehicle_commitment: veicolo non attivo o fermo nell''intervallo'
                        USING ERRCODE = '23514', CONSTRAINT = 'vehicle_commitment_disponibile';
                END IF;""",
}


def _revoca(tabella: str) -> None:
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


def upgrade() -> None:
    op.execute(
        "ALTER TABLE vehicle ADD CONSTRAINT vehicle_tenant_site_id_key UNIQUE (tenant_id, site_id, id)"
    )
    for tabella, (risorsa, fk) in TABELLE.items():
        op.execute(
            f"""
            CREATE TABLE {tabella} (
                id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
                tenant_id uuid NOT NULL REFERENCES tenant (id),
                site_id uuid NOT NULL,
                {risorsa} uuid NOT NULL,
                occupied_range tstzrange NOT NULL,
                kind text NOT NULL DEFAULT 'blocco' CHECK (kind IN ('blocco')),
                active boolean NOT NULL DEFAULT true,
                route_block_id uuid,
                source_plan_revision_id uuid,
                created_by uuid NOT NULL,
                created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
                deactivated_at timestamptz,
                deactivated_by uuid,
                CONSTRAINT {tabella}_periodo CHECK ({PERIODO_VALIDO}),
                CONSTRAINT {tabella}_disattivazione_coerente CHECK (
                    (active AND deactivated_at IS NULL AND deactivated_by IS NULL)
                    OR (NOT active AND deactivated_at IS NOT NULL AND deactivated_by IS NOT NULL)
                ),
                CONSTRAINT {tabella}_tenant_id_id_key UNIQUE (tenant_id, id),
                CONSTRAINT {tabella}_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
                CONSTRAINT {tabella}_risorsa_fk {fk},
                CONSTRAINT {tabella}_created_by_fk FOREIGN KEY (tenant_id, created_by)
                    REFERENCES account (tenant_id, id),
                CONSTRAINT {tabella}_deactivated_by_fk FOREIGN KEY (tenant_id, deactivated_by)
                    REFERENCES account (tenant_id, id),
                CONSTRAINT {tabella}_esclusiva EXCLUDE USING gist (
                    tenant_id WITH =, {risorsa} WITH =, occupied_range WITH &&
                ) WHERE (active)
            )
            """
        )
        op.execute(
            f"CREATE INDEX {tabella}_sede_idx ON {tabella} USING gist (tenant_id, site_id, occupied_range)"
        )
        op.execute(
            f"""
            CREATE FUNCTION {tabella}_invarianti() RETURNS trigger LANGUAGE plpgsql
            SET search_path = pg_catalog, pg_temp AS $$
            DECLARE v_principale uuid; v_stato text;
            BEGIN
                IF TG_OP = 'INSERT' THEN
                    IF NOT NEW.active OR NEW.deactivated_at IS NOT NULL OR NEW.deactivated_by IS NOT NULL THEN
                        RAISE EXCEPTION '{tabella}: si inserisce solo un''occupazione attiva'
                            USING ERRCODE = '23514';
                    END IF;
                    NEW.created_at := clock_timestamp();
                    {VERIFICA[tabella]}
                    RETURN NEW;
                END IF;
                IF TG_OP = 'UPDATE' THEN
                    IF OLD.active AND NOT NEW.active
                       AND NEW.id = OLD.id AND NEW.tenant_id = OLD.tenant_id AND NEW.site_id = OLD.site_id
                       AND NEW.{risorsa} = OLD.{risorsa} AND NEW.occupied_range = OLD.occupied_range
                       AND NEW.kind = OLD.kind
                       AND NEW.route_block_id IS NOT DISTINCT FROM OLD.route_block_id
                       AND NEW.source_plan_revision_id IS NOT DISTINCT FROM OLD.source_plan_revision_id
                       AND NEW.created_by = OLD.created_by AND NEW.created_at = OLD.created_at
                       AND NEW.deactivated_by IS NOT NULL THEN
                        NEW.deactivated_at := clock_timestamp();
                        RETURN NEW;
                    END IF;
                    RAISE EXCEPTION '{tabella}: ammessa solo la disattivazione di un''occupazione attiva'
                        USING ERRCODE = '23514';
                END IF;
                RAISE EXCEPTION '%: nessuna cancellazione, lo storico resta (%)', TG_TABLE_NAME, TG_OP
                    USING ERRCODE = '55000';
            END
            $$
            """
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_invarianti BEFORE INSERT OR UPDATE OR DELETE ON {tabella} "
            f"FOR EACH ROW EXECUTE FUNCTION {tabella}_invarianti()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            f"FOR EACH STATEMENT EXECUTE FUNCTION {tabella}_invarianti()"
        )
        op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {tabella}_tenant ON {tabella} "
            f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
        )
        _revoca(tabella)
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({INSERT_COMUNI}, {risorsa}) ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT UPDATE ({UPDATE}) ON {tabella} TO hcm_runtime")


def downgrade() -> None:
    # Fail closed: le occupazioni confermate sono dati dell'azienda.
    for tabella in TABELLE:
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.operator_commitment)
                    + (SELECT count(*) FROM public.vehicle_commitment);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0041 rifiutato: esistono % occupazioni; sono dati dell''azienda '
                    'e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for tabella in TABELLE:
        op.execute(f"DROP TABLE {tabella}")
        op.execute(f"DROP FUNCTION {tabella}_invarianti()")
    op.execute("ALTER TABLE vehicle DROP CONSTRAINT vehicle_tenant_site_id_key")
