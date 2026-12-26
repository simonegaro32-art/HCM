"""Effetti sul giro in corso (W-OPS-001/002/003/005, W-STA-013, W-SCH-001/002, W-HUB-019/020; HCM-07 `visit_eta`, `visit_note_revision`;
DEC-153…156; DoR M08 §6).

- `visit_eta`: `report_id` nullo = orario calcolato dalle registrazioni, non segnalato dall'ufficio. Una visita non eseguita puo
  cominciare e finire nello stesso istante. `intermediate_return`: prima di questa visita c'e il tempo di rientrare in sede.
- `route_block.rewritten_en_route`: giro riscritto quando la squadra era gia partita. Partenza e rientro sono quelli veri e possono
  essere piu larghi di quelli che si calcolerebbero oggi.
- `visit_note_revision` (T,S, sola aggiunta): nota interna e istruzioni per l'operatore, una revisione per salvataggio. Testo libero:
  sta solo qui, mai in storico, audit, outbox o log. Le istruzioni si fermano quando la visita si chiude.
- `occurrence.recovers_visit_id`: recupero in giornata di una visita non eseguita; chiave `v<n>:AAAA-MM-GG`, uno solo vivo per visita.
- Una corsa di scenari puo nascere anche dal job `pianificazione.previsioni`.

Privilegi: `hcm_runtime` SELECT e INSERT o UPDATE a colonne. Nessuno a manutenzione, conservazione, piattaforma.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono orari calcolati dalle registrazioni, giri riscritti in
corsa, note, recuperi o scenari nati da quel job.

Revision ID: 0061
Revises: 0060
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0061"
down_revision = "0060"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# Copie congelate degli elenchi di `note_visita.py`
TIPI_NOTA = ("interna", "istruzioni")
NOTA_MASSIMA = 500
AZIONI_0051 = (
    "creata",
    "priorita_modificata",
    "scadenza_modificata",
    "da_pianificare",
    "visite_confermate",
    "visita_annullata",
    "occorrenza_annullata",
    "occorrenza_modificata",
    "ricorrenza_modificata",
    "ricorrenza_terminata",
    "trasferita",
    "presa_in_carico",
)
AZIONE_NUOVA = "recupero_chiesto"
CHIAVE = "'^(s|r[0-9]{1,6}|v[0-9]{1,6}):[0-9]{4}-[0-9]{2}-[0-9]{2}$'"
CHIAVE_0046 = "'^(s|r[0-9]{1,6}):[0-9]{4}-[0-9]{2}-[0-9]{2}$'"

NOTA = """
CREATE FUNCTION visit_note_revision_controllo() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_vita text; v_prima integer;
BEGIN
    -- la visita bloccata mette in fila due salvataggi, e una chiusura registrata insieme
    SELECT v.lifecycle_state INTO v_vita FROM public.visit v
    WHERE v.tenant_id = NEW.tenant_id AND v.site_id = NEW.site_id AND v.id = NEW.visit_id FOR NO KEY UPDATE;
    IF v_vita IS DISTINCT FROM 'confermata' THEN
        RAISE EXCEPTION 'visit_note_revision: la visita non e confermata in questa sede' USING ERRCODE = '23514';
    END IF;
    IF NEW.note_kind = 'istruzioni' AND EXISTS (SELECT 1 FROM public.visit_execution y WHERE y.tenant_id = NEW.tenant_id
            AND y.visit_id = NEW.visit_id AND y.active AND y.closed_at IS NOT NULL) THEN
        RAISE EXCEPTION 'visit_note_revision: la visita e conclusa, le istruzioni non cambiano' USING ERRCODE = '23514';
    END IF;
    SELECT COALESCE(max(n.revision_no), 0) INTO v_prima FROM public.visit_note_revision n
    WHERE n.tenant_id = NEW.tenant_id AND n.visit_id = NEW.visit_id AND n.note_kind = NEW.note_kind;
    IF NEW.revision_no <> v_prima + 1 THEN
        RAISE EXCEPTION 'visit_note_revision: la revisione non segue l''ultima' USING ERRCODE = '23514';
    END IF;
    NEW.created_at := clock_timestamp();
    RETURN NEW;
END
$$
"""
RECUPERO = """
CREATE FUNCTION occurrence_recupero() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF NEW.recovers_visit_id IS DISTINCT FROM OLD.recovers_visit_id THEN
            RAISE EXCEPTION 'occurrence: la visita da recuperare non cambia' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF NEW.recovers_visit_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM public.visit v JOIN public.occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id
        JOIN public.visit_execution y ON y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active AND y.state = 'non_eseguita'
        WHERE v.tenant_id = NEW.tenant_id AND v.site_id = NEW.site_id AND v.id = NEW.recovers_visit_id
          AND o.request_line_id = NEW.request_line_id AND o.intended_date = NEW.intended_date
    ) THEN
        RAISE EXCEPTION 'occurrence: si recupera solo una visita non eseguita, della stessa riga e nello stesso giorno'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""


RIPORTATO = "RETURN NEW;  -- impegno riportato, non nuovo\n                    END IF;"
RISORSE = {"operator_commitment": "operator_id", "vehicle_commitment": "vehicle_id"}


def _riporto_in_corsa(tabella: str, risorsa: str) -> str:
    """La squadra e gia fuori con quel mezzo: il giro riscritto (stessa partenza, stessa risorsa, liberata in questa transazione)
    resta impegnato fino al rientro vero anche se il mezzo si e fermato o non restano visite (DEC-154)."""
    return (
        f"{RIPORTATO}\n"
        "                    IF EXISTS (\n"
        "                        SELECT 1 FROM public.schedule_revision r\n"
        "                        JOIN public.route_block b ON b.tenant_id = r.tenant_id AND b.id = NEW.route_block_id\n"
        f"                        JOIN public.{tabella} c ON c.tenant_id = r.tenant_id AND c.site_id = NEW.site_id\n"
        "                        WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.source_schedule_revision_id\n"
        f"                          AND r.cause = 'ricomposizione' AND b.rewritten_en_route AND c.{risorsa} = NEW.{risorsa}\n"
        "                          AND NOT c.active AND c.deactivated_at >= transaction_timestamp()\n"
        "                          AND lower(c.occupied_range) = lower(NEW.occupied_range)\n"
        "                    ) THEN\n"
        "                        RETURN NEW;  -- la squadra e gia fuori\n"
        "                    END IF;"
    )


def _sostituisci(funzione: str, da: str, a: str) -> None:
    da, a = (x.replace("'", "''") for x in (da, a))
    op.execute(
        f"""
        DO $$
        DECLARE v_def text; v_nuova text;
        BEGIN
            SELECT pg_get_functiondef('public.{funzione}()'::regprocedure) INTO v_def;
            v_nuova := replace(v_def, '{da}', '{a}');
            IF v_nuova = v_def THEN
                RAISE EXCEPTION 'migrazione 0061: testo atteso non trovato in {funzione}';
            END IF;
            EXECUTE v_nuova;
        END
        $$
        """
    )


def _corsa_del_job(attesi: str) -> str:
    return f"""
CREATE OR REPLACE FUNCTION optimization_run_riesame_job() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_tipo text; v_stato text; v_chiave text; v_atteso text := 'riesame';
BEGIN
    IF NEW.run_kind <> 'riesame' AND (NEW.run_kind <> 'scenario' OR NEW.source_job_id IS NULL) THEN
        RETURN NEW;
    END IF;
    SELECT j.tipo, j.stato, j.chiave_dedup INTO v_tipo, v_stato, v_chiave
    FROM public.tec_job j WHERE j.tenant_id = NEW.tenant_id AND j.id = NEW.source_job_id;
    IF NEW.run_kind = 'scenario' THEN {attesi} END IF;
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


def _azioni(ammesse: tuple[str, ...]) -> None:
    op.execute("ALTER TABLE request_event DROP CONSTRAINT request_event_action_check")
    op.execute(
        "ALTER TABLE request_event ADD CONSTRAINT request_event_action_check CHECK (action IN ("
        + ", ".join(f"'{a}'" for a in ammesse)
        + "))"
    )


def _note() -> None:
    op.execute(
        f"""
        CREATE TABLE visit_note_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            note_kind text NOT NULL CHECK (note_kind IN ('{TIPI_NOTA[0]}', '{TIPI_NOTA[1]}')),
            revision_no integer NOT NULL CHECK (revision_no >= 1),
            body text,
            author_account_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_note_revision_testo CHECK (body IS NULL OR (body = btrim(body) AND char_length(body) BETWEEN 1 AND {NOTA_MASSIMA})),
            CONSTRAINT visit_note_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_note_revision_numero_key UNIQUE (tenant_id, visit_id, note_kind, revision_no),
            CONSTRAINT visit_note_revision_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id) REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT visit_note_revision_author_fk FOREIGN KEY (tenant_id, author_account_id) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(NOTA)
    op.execute(
        "CREATE TRIGGER visit_note_revision_controllo BEFORE INSERT ON visit_note_revision "
        "FOR EACH ROW EXECUTE FUNCTION visit_note_revision_controllo()"
    )
    op.execute(
        "CREATE TRIGGER visit_note_revision_no_change BEFORE UPDATE OR DELETE ON visit_note_revision "
        "FOR EACH ROW EXECUTE FUNCTION pianificazione_sola_aggiunta()"
    )
    op.execute(
        "CREATE TRIGGER visit_note_revision_no_truncate BEFORE TRUNCATE ON visit_note_revision "
        "FOR EACH STATEMENT EXECUTE FUNCTION pianificazione_senza_cancellazione()"
    )
    op.execute("ALTER TABLE visit_note_revision ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE visit_note_revision FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY visit_note_revision_tenant ON visit_note_revision USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute("REVOKE ALL ON visit_note_revision FROM hcm_runtime, hcm_maintenance")
    op.execute(
        """
        DO $$
        DECLARE v_ruolo text;
        BEGIN
            FOREACH v_ruolo IN ARRAY ARRAY['hcm_retention', 'hcm_platform'] LOOP
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_ruolo) THEN
                    EXECUTE format('REVOKE ALL ON visit_note_revision FROM %I', v_ruolo);
                END IF;
            END LOOP;
        END
        $$
        """
    )
    op.execute("GRANT SELECT ON visit_note_revision TO hcm_runtime")
    op.execute(
        "GRANT INSERT (tenant_id, site_id, visit_id, note_kind, revision_no, body, author_account_id) ON visit_note_revision TO hcm_runtime"
    )


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE visit_eta
            ALTER COLUMN report_id DROP NOT NULL,
            ADD COLUMN intermediate_return boolean NOT NULL DEFAULT false,
            DROP CONSTRAINT visit_eta_periodo,
            ADD CONSTRAINT visit_eta_periodo CHECK (expected_start <= expected_end)
        """
    )
    op.execute("GRANT INSERT (intermediate_return), UPDATE (intermediate_return) ON visit_eta TO hcm_runtime")
    op.execute(
        """
        ALTER TABLE route_block
            ADD COLUMN rewritten_en_route boolean NOT NULL DEFAULT false,
            ADD COLUMN out_until timestamptz,
            ADD COLUMN next_from timestamptz,
            ADD CONSTRAINT route_block_in_corsa CHECK (rewritten_en_route OR (out_until IS NULL AND next_from IS NULL))
        """
    )
    op.execute("GRANT INSERT (rewritten_en_route, out_until, next_from) ON route_block TO hcm_runtime")
    for tabella, risorsa in RISORSE.items():
        _sostituisci(f"{tabella}_invarianti", RIPORTATO, _riporto_in_corsa(tabella, risorsa))
    _note()
    op.execute(
        f"""
        ALTER TABLE occurrence
            ADD COLUMN recovers_visit_id uuid,
            DROP CONSTRAINT occurrence_occurrence_key_check,
            ADD CONSTRAINT occurrence_occurrence_key_check CHECK (occurrence_key ~ {CHIAVE}),
            ADD CONSTRAINT occurrence_recupero_chiave CHECK ((recovers_visit_id IS NOT NULL) = (occurrence_key LIKE 'v%')),
            ADD CONSTRAINT occurrence_recupero_fk FOREIGN KEY (tenant_id, recovers_visit_id) REFERENCES visit (tenant_id, id)
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX occurrence_recupero_vivo_key ON occurrence (tenant_id, recovers_visit_id) "
        "WHERE recovers_visit_id IS NOT NULL AND planning_state <> 'annullata'"
    )
    op.execute(RECUPERO)
    op.execute(
        "CREATE TRIGGER occurrence_recupero BEFORE INSERT OR UPDATE ON occurrence "
        "FOR EACH ROW EXECUTE FUNCTION occurrence_recupero()"
    )
    op.execute("GRANT INSERT (recovers_visit_id) ON occurrence TO hcm_runtime")
    _azioni((*AZIONI_0051, AZIONE_NUOVA))
    op.execute(
        _corsa_del_job(
            "v_atteso := CASE WHEN v_tipo = 'pianificazione.previsioni' THEN 'previsioni' ELSE 'controllo' END;"
        )
    )


def downgrade() -> None:
    for tabella in (
        "visit_eta",
        "route_block",
        "visit_note_revision",
        "occurrence",
        "request_event",
        "optimization_run",
    ):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.visit_eta WHERE report_id IS NULL OR intermediate_return OR expected_start = expected_end)
                    + (SELECT count(*) FROM public.route_block WHERE rewritten_en_route)
                    + (SELECT count(*) FROM public.visit_note_revision)
                    + (SELECT count(*) FROM public.occurrence WHERE recovers_visit_id IS NOT NULL)
                    + (SELECT count(*) FROM public.optimization_run r JOIN public.tec_job j ON j.tenant_id = r.tenant_id
                       AND j.id = r.source_job_id AND j.tipo = 'pianificazione.previsioni');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0061 rifiutato: esistono % righe di orari previsti, giri in corso, note o recuperi; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute(_corsa_del_job("v_atteso := 'controllo';"))
    _azioni(AZIONI_0051)  # senza recuperi non ci sono righe con l'azione nuova
    op.execute("DROP TRIGGER occurrence_recupero ON occurrence")
    op.execute("DROP FUNCTION occurrence_recupero()")
    op.execute("DROP INDEX occurrence_recupero_vivo_key")
    op.execute(
        f"""
        ALTER TABLE occurrence
            DROP CONSTRAINT occurrence_recupero_fk,
            DROP CONSTRAINT occurrence_recupero_chiave,
            DROP CONSTRAINT occurrence_occurrence_key_check,
            ADD CONSTRAINT occurrence_occurrence_key_check CHECK (occurrence_key ~ {CHIAVE_0046}),
            DROP COLUMN recovers_visit_id
        """
    )
    op.execute("DROP TABLE visit_note_revision")
    op.execute("DROP FUNCTION visit_note_revision_controllo()")
    for tabella, risorsa in RISORSE.items():
        _sostituisci(f"{tabella}_invarianti", _riporto_in_corsa(tabella, risorsa), RIPORTATO)
    op.execute(
        "ALTER TABLE route_block DROP CONSTRAINT route_block_in_corsa, DROP COLUMN next_from, DROP COLUMN out_until, "
        "DROP COLUMN rewritten_en_route"
    )
    op.execute(
        """
        ALTER TABLE visit_eta
            DROP COLUMN intermediate_return,
            DROP CONSTRAINT visit_eta_periodo,
            ADD CONSTRAINT visit_eta_periodo CHECK (expected_start < expected_end),
            ALTER COLUMN report_id SET NOT NULL
        """
    )
