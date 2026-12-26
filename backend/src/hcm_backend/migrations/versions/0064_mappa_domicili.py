"""Posizione SIMULATA dei mezzi, rientro in ritardo e correzioni del domicilio (W-OPS-009, W-OPS-010, W-SEC-010, W-VEH-009, W-OPS-012;
HCM-07 `vehicle_position_current`, `address_correction_proposal`; DEC-165…167; DoR M08 §9).

- `vehicle_position_current` (T,S): UNA riga per mezzo, sovrascritta. Nessuno storico dei punti: nessuna tabella, audit o avviso li
  conserva. Un dato piu vecchio non sostituisce uno piu nuovo. `source` ammette solo `simulata`: il GPS vero non si puo accendere
  senza una migrazione nuova, dopo le verifiche di TBD-13 (per questo `vehicle_tracker_binding` non nasce adesso). Si cancella quando
  non serve piu: e l'unica tabella operativa in cui l'applicazione puo cancellare, per minimizzare.
- `vehicle_late_return` (T,S): una riga per mezzo, il ritardo previsto del suo giro in corso. Nessuna coordinata.
- `address_correction_proposal` (T,S): cio che l'operatore propone. L'anagrafica cambia solo quando una persona dell'ufficio approva.
- Avvisi nuovi, creati e chiusi dai trigger come in 0063 (DEC-161): categorie `mezzo` e `domicilio`.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono proposte di correzione. Posizioni simulate e ritardi si
ricalcolano; gli avvisi delle due categorie nuove si cancellano con loro.

Revision ID: 0064
Revises: 0063
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0064"
down_revision = "0063"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# elenchi com'erano in 0063: servono anche al rollback
CATEGORIE_0063 = (
    "conflitto",
    "registrazione",
    "esecuzione",
    "segnalazione",
    "passaggio",
    "trasferimento",
    "visita",
    "istruzioni",
    "ritardo",
)
CODICI_0063 = (
    "conflitto_aperto", "registrazione_da_controllare", "visita_non_eseguita", "visita_interrotta", "imprevisto_segnalato",
    "turno_finito_prima", "passaggio_da_comunicare", "richiesta_trasferita", "visita_assegnata", "visita_tolta", "visita_annullata",
    "visita_spostata", "visita_modificata", "visita_riaperta", "istruzioni_cambiate", "ritardo_segnalato", "registrazione_accettata",
    "registrazione_non_accettata",
)  # fmt: skip
CATEGORIE = (*CATEGORIE_0063, "mezzo", "domicilio")
CODICI = (
    *CODICI_0063, "mezzo_senza_segnale", "rientro_in_ritardo", "domicilio_da_controllare", "domicilio_corretto", "domicilio_non_corretto",
)  # fmt: skip
NOTA_MASSIMA = 300
POSIZIONE, RIENTRO, PROPOSTA = (
    "vehicle_position_current",
    "vehicle_late_return",
    "address_correction_proposal",
)
NUOVE = (POSIZIONE, RIENTRO, PROPOSTA)
GRADI = "(coordinates[0] BETWEEN -180 AND 180 AND coordinates[1] BETWEEN -90 AND 90)"


def _in(codici: tuple[str, ...]) -> str:
    return ", ".join(f"'{c}'" for c in codici)


def _elenchi(categorie: tuple[str, ...], codici: tuple[str, ...]) -> None:
    op.execute(
        "ALTER TABLE notification DROP CONSTRAINT notification_category_check, DROP CONSTRAINT notification_code_check, "
        f"ADD CONSTRAINT notification_category_check CHECK (category IN ({_in(categorie)})), "
        f"ADD CONSTRAINT notification_code_check CHECK (code IN ({_in(codici)}))"
    )


def _tabelle() -> None:
    op.execute(
        f"""
        CREATE TABLE {POSIZIONE} (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            vehicle_id uuid NOT NULL,
            observed_at timestamptz NOT NULL,
            received_at timestamptz NOT NULL,
            coordinates point CHECK {GRADI},
            source text NOT NULL CHECK (source IN ('simulata')),
            stale_since timestamptz,
            PRIMARY KEY (tenant_id, vehicle_id),
            CONSTRAINT {POSIZIONE}_istanti CHECK (observed_at <= received_at),
            CONSTRAINT {POSIZIONE}_vehicle_fk FOREIGN KEY (tenant_id, site_id, vehicle_id) REFERENCES vehicle (tenant_id, site_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE {RIENTRO} (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            vehicle_id uuid NOT NULL,
            route_block_id uuid NOT NULL,
            planned_return timestamptz NOT NULL,
            expected_return timestamptz NOT NULL,
            reported_return timestamptz NOT NULL,
            next_departure timestamptz,
            state text NOT NULL CHECK (state IN ('aperto', 'chiuso')),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (tenant_id, vehicle_id),
            CONSTRAINT {RIENTRO}_istanti CHECK (state = 'chiuso' OR expected_return > planned_return),
            CONSTRAINT {RIENTRO}_vehicle_fk FOREIGN KEY (tenant_id, site_id, vehicle_id) REFERENCES vehicle (tenant_id, site_id, id),
            CONSTRAINT {RIENTRO}_block_fk FOREIGN KEY (tenant_id, site_id, route_block_id) REFERENCES route_block (tenant_id, site_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE {PROPOSTA} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            patient_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            device_id uuid NOT NULL,
            client_event_id uuid NOT NULL,
            street text CHECK (char_length(street) BETWEEN 1 AND 120),
            civic text CHECK (char_length(civic) BETWEEN 1 AND 20),
            city text CHECK (char_length(city) BETWEEN 1 AND 80),
            postal_code text CHECK (char_length(postal_code) BETWEEN 2 AND 10),
            coordinates point CHECK {GRADI},
            coordinates_origin text CHECK (coordinates_origin IN ('segno', 'telefono')),
            note text CHECK (note = btrim(note) AND char_length(note) BETWEEN 1 AND {NOTA_MASSIMA}),
            proposed_at timestamptz NOT NULL,
            received_at timestamptz NOT NULL,
            state text NOT NULL DEFAULT 'in_attesa' CHECK (state IN ('in_attesa', 'approvata', 'rifiutata', 'sostituita')),
            resolved_at timestamptz,
            resolved_by uuid,
            created_address_id uuid,
            CONSTRAINT {PROPOSTA}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {PROPOSTA}_client_key UNIQUE (tenant_id, client_event_id),
            CONSTRAINT {PROPOSTA}_istanti CHECK (proposed_at <= received_at),
            CONSTRAINT {PROPOSTA}_contenuto CHECK (num_nonnulls(street, civic, city) IN (0, 3) AND num_nonnulls(street, coordinates) > 0
                AND (postal_code IS NULL OR street IS NOT NULL) AND (coordinates IS NULL) = (coordinates_origin IS NULL)),
            CONSTRAINT {PROPOSTA}_esito CHECK ((state = 'in_attesa') = (resolved_at IS NULL)
                AND (resolved_by IS NOT NULL) = (state IN ('approvata', 'rifiutata'))
                AND (created_address_id IS NULL OR state = 'approvata')),
            CONSTRAINT {PROPOSTA}_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id) REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT {PROPOSTA}_patient_fk FOREIGN KEY (tenant_id, patient_id) REFERENCES patient (tenant_id, id),
            CONSTRAINT {PROPOSTA}_operator_fk FOREIGN KEY (tenant_id, operator_id) REFERENCES operator (tenant_id, id),
            CONSTRAINT {PROPOSTA}_device_fk FOREIGN KEY (tenant_id, device_id) REFERENCES device (tenant_id, id),
            CONSTRAINT {PROPOSTA}_resolved_by_fk FOREIGN KEY (tenant_id, resolved_by) REFERENCES account (tenant_id, id),
            CONSTRAINT {PROPOSTA}_address_fk FOREIGN KEY (tenant_id, patient_id, created_address_id)
                REFERENCES patient_address (tenant_id, patient_id, id)
        )
        """
    )
    op.execute(
        f"CREATE INDEX {PROPOSTA}_sede_idx ON {PROPOSTA} (tenant_id, site_id, state, received_at DESC)"
    )
    op.execute(f"CREATE INDEX {PROPOSTA}_visita_idx ON {PROPOSTA} (tenant_id, visit_id)")
    # un operatore ha una sola proposta viva per visita: la successiva sostituisce quella di prima
    op.execute(
        f"CREATE UNIQUE INDEX {PROPOSTA}_viva_key ON {PROPOSTA} (tenant_id, visit_id, operator_id) WHERE state = 'in_attesa'"
    )


CONTROLLI = (
    f"""
CREATE FUNCTION {POSIZIONE}_controllo() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF (NEW.tenant_id, NEW.site_id, NEW.vehicle_id) IS DISTINCT FROM (OLD.tenant_id, OLD.site_id, OLD.vehicle_id) THEN
        RAISE EXCEPTION '{POSIZIONE}: azienda, sede e mezzo sono immutabili' USING ERRCODE = '23514';
    END IF;
    IF NEW.observed_at < OLD.observed_at OR (NEW.observed_at = OLD.observed_at AND NOT NEW.coordinates ~= OLD.coordinates) THEN
        RAISE EXCEPTION '{POSIZIONE}: un dato vecchio non sostituisce quello nuovo' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
""",
    f"""
CREATE FUNCTION {RIENTRO}_controllo() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND (NEW.tenant_id, NEW.site_id, NEW.vehicle_id) IS DISTINCT FROM (OLD.tenant_id, OLD.site_id, OLD.vehicle_id) THEN
        RAISE EXCEPTION '{RIENTRO}: azienda, sede e mezzo sono immutabili' USING ERRCODE = '23514';
    END IF;
    NEW.updated_at := clock_timestamp();
    RETURN NEW;
END
$$
""",
    f"""
CREATE FUNCTION {PROPOSTA}_controllo() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.state NOT IN ('in_attesa', 'sostituita') THEN
            RAISE EXCEPTION '{PROPOSTA}: una proposta non nasce gia decisa' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.state <> 'in_attesa' THEN
        RAISE EXCEPTION '{PROPOSTA}: una proposta decisa e immutabile' USING ERRCODE = '55000';
    END IF;
    IF (to_jsonb(NEW) - ARRAY['state', 'resolved_at', 'resolved_by', 'created_address_id'])
        IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['state', 'resolved_at', 'resolved_by', 'created_address_id']) THEN
        RAISE EXCEPTION '{PROPOSTA}: il contenuto non si modifica' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
""",
)


def _definer(nome: str, dichiarazioni: str, corpo: str) -> str:
    return f"""
CREATE FUNCTION {nome}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
{dichiarazioni}
BEGIN
{corpo}
    RETURN NULL;
END
$$
"""


# funzione, tabella, evento, dichiarazioni, corpo (come in 0063)
FONTI: tuple[tuple[str, str, str, str, str], ...] = (
    (
        "notification_da_segnale", POSIZIONE, "INSERT OR UPDATE OF stale_since OR DELETE",
        "DECLARE v_prima timestamptz; v_dopo timestamptz; v_t uuid; v_s uuid; v_m uuid;",
        """
    IF TG_OP <> 'INSERT' THEN
        v_prima := OLD.stale_since; v_t := OLD.tenant_id; v_s := OLD.site_id; v_m := OLD.vehicle_id;
    END IF;
    IF TG_OP <> 'DELETE' THEN
        v_dopo := NEW.stale_since; v_t := NEW.tenant_id; v_s := NEW.site_id; v_m := NEW.vehicle_id;
    END IF;
    IF v_prima IS NULL AND v_dopo IS NOT NULL THEN
        PERFORM public.notification_apri(v_t, v_s, NULL, 'mezzo', 'mezzo_senza_segnale', 'importante', 'segnale:' || v_m, NULL, NULL,
            NULL, v_m, NULL, NULL, NULL);
    ELSIF v_prima IS NOT NULL AND v_dopo IS NULL THEN
        PERFORM public.notification_chiudi(v_t, v_s, 'segnale:' || v_m);
    END IF;""",
    ),
    (
        "notification_da_rientro", RIENTRO, "INSERT OR UPDATE",
        "DECLARE v_scontro boolean := COALESCE(NEW.expected_return > NEW.next_departure, false); v_gia boolean := false; v_era boolean := false;",
        f"""
    -- differito: in una transazione che scrive due volte conta solo com'e la riga alla fine
    IF NOT EXISTS (SELECT 1 FROM public.{RIENTRO} r WHERE r.tenant_id = NEW.tenant_id AND r.vehicle_id = NEW.vehicle_id
            AND r.updated_at = NEW.updated_at) THEN
        RETURN NULL;
    END IF;
    IF NEW.state = 'chiuso' THEN
        PERFORM public.notification_chiudi(NEW.tenant_id, NEW.site_id, 'rientro:' || NEW.vehicle_id);
        RETURN NULL;
    END IF;
    SELECT true, n.severity = 'urgente' INTO v_gia, v_era FROM public.notification n WHERE n.tenant_id = NEW.tenant_id
        AND n.site_id = NEW.site_id AND n.dedup_key = 'rientro:' || NEW.vehicle_id AND n.state = 'aperto';
    -- torna da leggere solo se il ritardo comincia a toccare l'uscita dopo
    IF NOT COALESCE(v_gia, false) OR (v_scontro AND NOT v_era) THEN
        PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NULL, 'mezzo', 'rientro_in_ritardo',
            CASE WHEN v_scontro THEN 'urgente' ELSE 'importante' END, 'rientro:' || NEW.vehicle_id, NULL, NULL, NULL, NEW.vehicle_id,
            NULL, NULL, NULL);
    ELSIF v_era AND NOT v_scontro THEN
        UPDATE public.notification SET severity = 'importante' WHERE tenant_id = NEW.tenant_id AND site_id = NEW.site_id
            AND dedup_key = 'rientro:' || NEW.vehicle_id AND state = 'aperto';
    END IF;""",
    ),
    (
        "notification_da_domicilio", PROPOSTA, "INSERT OR UPDATE OF state",
        "",
        """
    IF TG_OP = 'INSERT' THEN
        IF NEW.state <> 'in_attesa' THEN  -- arrivata tardi, dopo una piu recente
            RETURN NULL;
        END IF;
        PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NULL, 'domicilio', 'domicilio_da_controllare', 'importante',
            'domicilio:' || NEW.id, NULL, NEW.visit_id, NEW.operator_id, NULL, NULL, NULL, NULL);
    ELSIF NEW.state <> OLD.state THEN
        PERFORM public.notification_chiudi(NEW.tenant_id, NEW.site_id, 'domicilio:' || NEW.id);
        IF NEW.state IN ('approvata', 'rifiutata') THEN
            PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NEW.operator_id, 'domicilio',
                CASE NEW.state WHEN 'approvata' THEN 'domicilio_corretto' ELSE 'domicilio_non_corretto' END, 'informativa',
                'o:' || NEW.operator_id || ':domicilio:' || NEW.id, NULL, NEW.visit_id, NULL, NULL, NULL, NULL, NULL);
        END IF;
    END IF;""",
    ),
)  # fmt: skip


def upgrade() -> None:
    _elenchi(CATEGORIE, CODICI)
    _tabelle()
    for sql in CONTROLLI:
        op.execute(sql)
    for tabella, quando in ((POSIZIONE, "UPDATE"), (RIENTRO, "INSERT OR UPDATE"), (PROPOSTA, "INSERT OR UPDATE")):  # fmt: skip
        op.execute(
            f"CREATE TRIGGER {tabella}_controllo BEFORE {quando} ON {tabella} FOR EACH ROW EXECUTE FUNCTION {tabella}_controllo()"
        )
    for tabella in NUOVE:
        if tabella != POSIZIONE:  # la posizione si cancella apposta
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
        f"GRANT INSERT, DELETE, UPDATE (observed_at, received_at, coordinates, stale_since) ON {POSIZIONE} TO hcm_runtime"
    )
    op.execute(
        f"GRANT INSERT (tenant_id, site_id, vehicle_id, route_block_id, planned_return, expected_return, reported_return, next_departure, state), "
        f"UPDATE (route_block_id, planned_return, expected_return, reported_return, next_departure, state) ON {RIENTRO} TO hcm_runtime"
    )
    op.execute(
        f"GRANT INSERT (id, tenant_id, site_id, visit_id, patient_id, operator_id, device_id, client_event_id, street, civic, city, "
        f"postal_code, coordinates, coordinates_origin, note, proposed_at, received_at, state, resolved_at), "
        f"UPDATE (state, resolved_at, resolved_by, created_address_id) ON {PROPOSTA} TO hcm_runtime"
    )
    for funzione, tabella, quando, dichiarazioni, corpo in FONTI:
        op.execute(_definer(funzione, dichiarazioni, corpo))
        op.execute(f"REVOKE ALL ON FUNCTION {funzione}() FROM PUBLIC")
        op.execute(
            f"CREATE CONSTRAINT TRIGGER {funzione} AFTER {quando} ON {tabella} DEFERRABLE INITIALLY DEFERRED "
            f"FOR EACH ROW EXECUTE FUNCTION {funzione}()"
        )


def downgrade() -> None:
    op.execute(f"LOCK TABLE public.{PROPOSTA}, public.notification IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{PROPOSTA});
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0064 rifiutato: esistono % correzioni proposte dagli operatori; sono dati dell''azienda e '
                    'non si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for funzione, tabella, *_ in FONTI:
        op.execute(f"DROP TRIGGER {funzione} ON {tabella}")
        op.execute(f"DROP FUNCTION {funzione}()")
    # solo gli avvisi dei mezzi possono esistere qui: riguardano posizioni e ritardi che spariscono con le loro tabelle
    for tabella in ("notification_recipient", "notification"):
        op.execute(f"ALTER TABLE {tabella} DISABLE TRIGGER {tabella}_no_delete")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                DELETE FROM public.notification_recipient r USING public.notification n WHERE n.tenant_id = r.tenant_id
                    AND n.id = r.notification_id AND n.category = 'mezzo';
                DELETE FROM public.notification WHERE category = 'mezzo';
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
        END
        $$
        """
    )
    for tabella in ("notification_recipient", "notification"):
        op.execute(f"ALTER TABLE {tabella} ENABLE TRIGGER {tabella}_no_delete")
    for tabella in reversed(NUOVE):
        op.execute(f"DROP TABLE {tabella}")
        op.execute(f"DROP FUNCTION {tabella}_controllo()")
    _elenchi(CATEGORIE_0063, CODICI_0063)
