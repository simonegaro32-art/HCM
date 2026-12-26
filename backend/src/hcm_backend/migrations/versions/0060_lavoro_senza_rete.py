"""Lavoro dell'app senza rete (W-OPS-007, W-ARC-009, W-APP-005, W-APP-009; HCM-07 `sync_conflict`, `assignment_delivery`; HCM-08
API-018, `M/sync/commands`, `M/visits/{id}/detail-opened`; DEC-148…152; DoR M08 §5).

- `visit_execution_event.device_id`: il telefono da cui e arrivata la registrazione (nullo: registrata prima di 0060 o con la rotta
  diretta). Una registrazione senza rete si riconosce da `occurred_at` prima di `received_at`.
- `sync_conflict` (T,S): una registrazione fatta sul posto che il server non ha potuto applicare. Non si perde e non cambia da sola
  la visita: l'ufficio la vede e la segna controllata, una volta sola, valida o non valida. `client_event_id` unico nell'azienda:
  l'invio ripetuto ritrova la stessa riga. La nota e testo libero: sta solo qui, mai in storico, audit, outbox o log.
- `visit_known_content` (T,S): che cosa l'operatore sa gia di una visita (impronta del contenuto): se la visita cambia, l'app mostra
  «Modificata» finche non si apre il dettaglio (DAT-028). Nessuno storico del prima e del dopo.
- `checklist_event.received_at`: nullo per una spunta fatta con la rete, dove l'istante lo fissa il database come prima; valorizzato
  per una spunta fatta senza rete, che porta l'istante in cui e avvenuta, mai dopo la ricezione. `last_checked_at` della voce
  segue l'istante del suo ultimo controllo.

Privilegi: `hcm_runtime` SELECT, INSERT e UPDATE a colonne. Nessuno a manutenzione, conservazione, piattaforma.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono registrazioni da controllare, registrazioni con il
loro telefono o spunte senza rete. Il solo `visit_known_content` si perde: al massimo un segno «Modificata» in meno.

Revision ID: 0060
Revises: 0059
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0060"
down_revision = "0059"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# Copie congelate degli elenchi di `esecuzione.py` e `sincronizzazione.py`
EVENTI = ("arrivo", "inizio", "fine", "interruzione", "non_eseguita")
MOTIVI_NON_ESEGUITA = (
    "paziente_assente", "contatto_non_riuscito", "paziente_rifiuta", "accesso_impossibile", "attrezzatura_mancante", "altro",
)  # fmt: skip
MOTIVI_INTERROTTA = ("paziente", "attrezzatura", "operatore", "ambiente", "altro")
CODICI = (
    "visita_cambiata", "azione_non_ammessa", "giro_non_partito", "registrazione_scaduta", "altra_visita_aperta", "non_assegnata",
    "ora_non_valida", "titolo_non_valido", "telefono_revocato",
)  # fmt: skip
NOTA_MASSIMA = 300
NUOVE = ("sync_conflict", "visit_known_content")


def _in(codici: tuple[str, ...]) -> str:
    return ", ".join(f"'{c}'" for c in codici)


def _tabelle() -> None:
    op.execute("ALTER TABLE visit_execution_event ADD COLUMN device_id uuid")
    op.execute(
        "ALTER TABLE visit_execution_event ADD CONSTRAINT visit_execution_event_device_fk "
        "FOREIGN KEY (tenant_id, device_id) REFERENCES device (tenant_id, id)"
    )
    op.execute("GRANT INSERT (device_id) ON visit_execution_event TO hcm_runtime")
    op.execute(
        f"""
        CREATE TABLE sync_conflict (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            actor_account_id uuid NOT NULL,
            device_id uuid NOT NULL,
            client_event_id uuid NOT NULL,
            event_type text NOT NULL CHECK (event_type IN ({_in(EVENTI)})),
            reason_code text,
            note text,
            occurred_at timestamptz NOT NULL,
            received_at timestamptz NOT NULL,
            conflict_code text NOT NULL CHECK (conflict_code IN ({_in(CODICI)})),
            state text NOT NULL DEFAULT 'aperto' CHECK (state IN ('aperto', 'controllato')),
            resolution text CHECK (resolution IN ('valida', 'non_valida')),
            resolved_at timestamptz,
            resolved_by uuid,
            CONSTRAINT sync_conflict_motivo CHECK (CASE event_type
                WHEN 'non_eseguita' THEN reason_code IS NOT NULL AND reason_code IN ({_in(MOTIVI_NON_ESEGUITA)})
                WHEN 'interruzione' THEN reason_code IS NOT NULL AND reason_code IN ({_in(MOTIVI_INTERROTTA)})
                    AND (reason_code <> 'altro' OR note IS NOT NULL)
                ELSE reason_code IS NULL AND note IS NULL END),
            CONSTRAINT sync_conflict_nota CHECK (note IS NULL OR (note = btrim(note) AND char_length(note) BETWEEN 1 AND {NOTA_MASSIMA})),
            CONSTRAINT sync_conflict_forma CHECK (num_nonnulls(resolution, resolved_at, resolved_by) = CASE state WHEN 'aperto' THEN 0 ELSE 3 END),
            CONSTRAINT sync_conflict_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT sync_conflict_client_event_key UNIQUE (tenant_id, client_event_id),
            CONSTRAINT sync_conflict_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id) REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT sync_conflict_operator_fk FOREIGN KEY (tenant_id, operator_id) REFERENCES operator (tenant_id, id),
            CONSTRAINT sync_conflict_actor_fk FOREIGN KEY (tenant_id, actor_account_id) REFERENCES account (tenant_id, id),
            CONSTRAINT sync_conflict_device_fk FOREIGN KEY (tenant_id, device_id) REFERENCES device (tenant_id, id),
            CONSTRAINT sync_conflict_resolver_fk FOREIGN KEY (tenant_id, resolved_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX sync_conflict_sede_idx ON sync_conflict (tenant_id, site_id, state, received_at DESC)"
    )
    op.execute("CREATE INDEX sync_conflict_visita_idx ON sync_conflict (tenant_id, visit_id)")
    op.execute(
        """
        CREATE TABLE visit_known_content (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            content_hash text NOT NULL CHECK (content_hash ~ '^[0-9a-f]{64}$'),
            delivered_at timestamptz NOT NULL,
            opened_at timestamptz,
            CONSTRAINT visit_known_content_pkey PRIMARY KEY (tenant_id, visit_id, operator_id),
            CONSTRAINT visit_known_content_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id) REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT visit_known_content_operator_fk FOREIGN KEY (tenant_id, operator_id) REFERENCES operator (tenant_id, id)
        )
        """
    )
    op.execute("ALTER TABLE checklist_event ADD COLUMN received_at timestamptz")
    op.execute(
        "ALTER TABLE checklist_event ADD CONSTRAINT checklist_event_istanti CHECK (received_at IS NULL OR occurred_at <= received_at)"
    )
    op.execute("GRANT INSERT (occurred_at, received_at) ON checklist_event TO hcm_runtime")


CONTROLLO = """
CREATE FUNCTION sync_conflict_controllo() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.state <> 'aperto' THEN
            RAISE EXCEPTION 'sync_conflict: nasce aperto' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.state <> 'aperto' OR NEW.state <> 'controllato'
       OR (to_jsonb(NEW) - ARRAY['state', 'resolution', 'resolved_at', 'resolved_by'])
          IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['state', 'resolution', 'resolved_at', 'resolved_by']) THEN
        RAISE EXCEPTION 'sync_conflict: si controlla una volta sola e il resto non cambia' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""
# Con la rete l'istante lo fissa il database, come da 0042; senza rete vale quello del telefono, mai dopo la ricezione (CHECK)
ISTANTE_EVENTO = """
CREATE FUNCTION checklist_event_istante() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.received_at IS NULL THEN
        NEW.occurred_at := clock_timestamp();
    END IF;
    RETURN NEW;
END
$$
"""
# Dopo `daily_checklist_item_invarianti` (ordine alfabetico dei trigger): l'istante del controllo e quello dell'evento appena scritto
ISTANTE_VOCE = """
CREATE FUNCTION checklist_item_istante() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_ora timestamptz;
BEGIN
    SELECT max(e.occurred_at) INTO v_ora FROM public.checklist_event e
    WHERE e.tenant_id = NEW.tenant_id AND e.checklist_item_id = NEW.id;
    NEW.last_checked_at := COALESCE(v_ora, NEW.last_checked_at);
    RETURN NEW;
END
$$
"""


def upgrade() -> None:
    _tabelle()
    op.execute(CONTROLLO)
    op.execute(
        "CREATE TRIGGER sync_conflict_controllo BEFORE INSERT OR UPDATE ON sync_conflict "
        "FOR EACH ROW EXECUTE FUNCTION sync_conflict_controllo()"
    )
    op.execute(ISTANTE_EVENTO)
    op.execute(
        "CREATE TRIGGER checklist_event_istante BEFORE INSERT ON checklist_event "
        "FOR EACH ROW EXECUTE FUNCTION checklist_event_istante()"
    )
    op.execute(ISTANTE_VOCE)
    op.execute(
        "CREATE TRIGGER daily_checklist_item_istante BEFORE UPDATE ON daily_checklist_item "
        "FOR EACH ROW EXECUTE FUNCTION checklist_item_istante()"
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
    op.execute(
        "GRANT INSERT (id, tenant_id, site_id, visit_id, operator_id, actor_account_id, device_id, client_event_id, event_type, "
        "reason_code, note, occurred_at, received_at, conflict_code) ON sync_conflict TO hcm_runtime"
    )
    op.execute("GRANT UPDATE (state, resolution, resolved_at, resolved_by) ON sync_conflict TO hcm_runtime")
    op.execute(
        "GRANT INSERT (tenant_id, site_id, visit_id, operator_id, content_hash, delivered_at, opened_at) "
        "ON visit_known_content TO hcm_runtime"
    )
    op.execute("GRANT UPDATE (content_hash, opened_at) ON visit_known_content TO hcm_runtime")


def downgrade() -> None:
    for tabella in ("sync_conflict", "visit_execution_event", "checklist_event"):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.sync_conflict)
                    + (SELECT count(*) FROM public.visit_execution_event WHERE device_id IS NOT NULL)
                    + (SELECT count(*) FROM public.checklist_event WHERE received_at IS NOT NULL);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0060 rifiutato: esistono % registrazioni arrivate dai telefoni; sono dati dell''azienda e non '
                    'si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP TRIGGER daily_checklist_item_istante ON daily_checklist_item")
    op.execute("DROP FUNCTION checklist_item_istante()")
    op.execute("DROP TRIGGER checklist_event_istante ON checklist_event")
    op.execute("DROP FUNCTION checklist_event_istante()")
    op.execute("REVOKE INSERT (occurred_at) ON checklist_event FROM hcm_runtime")
    op.execute("ALTER TABLE checklist_event DROP COLUMN received_at")
    op.execute("DROP TABLE visit_known_content")
    op.execute("DROP TABLE sync_conflict")
    op.execute("DROP FUNCTION sync_conflict_controllo()")
    op.execute("ALTER TABLE visit_execution_event DROP COLUMN device_id")
