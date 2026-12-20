"""Fattibilita corrente delle visite, conflitti operativi, esiti del riesame e richieste di riesame (W-VIS-001,
W-VIS-002, W-VIS-003, W-LIF-003, W-LIF-004, W-LIF-005; REQ-VIS-*, REQ-LIF-*; HCM-07 §9 `operational_conflict`;
BR-ORG-006, BR-IMP-003; DAT-003 (FK composte), DAT-019 (RLS fail closed); DEC-80/84 (codici), DEC-96 (stati),
DEC-100 (conflitti), DEC-101 (scadenze), DEC-102 (rivalutazione e riesame); DoR M06 §8.2).

Tutte le tabelle sono tenant-scoped: RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id` (come
0028-0047) e FK composte `(tenant_id, ...)`. Nessun nome contiene i termini vietati dal prodotto unico (TV-CFG-006).

Tabelle (4 nuove, 1 ampliata):
- `visit_feasibility_current` (T,S,V): UNA riga per visita (UNIQUE `(tenant_id, visit_id)`) con la fattibilita
  CORRENTE (`fattibile`, `non_fattibile`, `da_verificare`, DEC-96) e i motivi da un elenco chiuso (DEC-80/84/100/102).
  Non tocca nessuna colonna di `visit`: la conferma resta distinta dalla fattibilita (BR-ORG-006). Una riga `fattibile`
  non ha motivi, le altre ne hanno almeno uno. `evaluated_at` e `version` li fissa il database. Le visite gia
  esistenti nascono `da_verificare` con motivo `non_valutata` e origine `migrazione` (il primo riesame le valuta).
- `operational_conflict` (T,S,V): conflitto operativo aperto da un evento (fermo, turno, trasferimento, sforamento,
  sospensione, scadenza). `visit_id`, `occurrence_id`, `operator_id`, `vehicle_id` facoltativi ma almeno uno
  (FK composte); `cause_code` e `reason_codes` da elenchi chiusi; `dedup_key` con indice UNICO parziale
  `(tenant_id, dedup_key) WHERE state = 'aperto'` (un solo conflitto aperto per visita, causa e risorsa: gli eventi
  successivi aumentano `occurrences`, mai +1 di piu). Chiusura solo con `risolto` (rivalutazione, conferma,
  annullamento) o `verificato` (verifica amministrativa, con chi la fa): una riga chiusa e IMMUTABILE (55000).
  Un conflitto non cambia mai la conferma della visita.
- `occurrence_review_outcome` (T,S,A, sola aggiunta): esito di un riesame (`optimization_run` di tipo `riesame`) per
  un'occorrenza pendente. Il trigger `SECURITY DEFINER` porta `da_pianificare` a `non_pianificabile` SOLO con
  `SEARCH_EXHAUSTED_SUBDOMAIN` (esame completo senza slot) e riporta a `da_pianificare` con `FEASIBLE` o
  `TIME_LIMIT_FEASIBLE`; `TIME_LIMIT_NO_SOLUTION` e `DATA_UNAVAILABLE` non cambiano lo stato (un timeout non e mai
  «non pianificabile»); un'occorrenza `confermata` non si tocca mai. Il runtime non ha UPDATE su `occurrence`: lo
  stato cambia solo da qui, con `pg_trigger_depth() >= 2` come in 0047.
- `planning_review_request` (T,S): UNA riga per sede con il contatore `revision` (cresce solo di 1) delle variazioni
  di disponibilita da riesaminare, `reviewed_revision` (mai oltre `revision`, mai indietro), gli ultimi motivi e
  l'istante dell'ultimo riesame. Alimenta la chiave del job di riesame.
- `optimization_run`: `run_kind` ammette anche `riesame`; `created_by` diventa nullable con
  `CHECK (created_by IS NOT NULL OR run_kind = 'riesame')` (il riesame periodico non ha un account). Senza account
  l'autore e il JOB: un'esecuzione `riesame` ha `source_job_id` NOT NULL (FK composta `(tenant_id, source_job_id)`
  verso `tec_job (tenant_id, id)`, per cui questa migrazione aggiunge a `tec_job` UNIQUE `(tenant_id, id)`) e un
  trigger verifica che il job sia di tipo `pianificazione.riesame`, accodato o in esecuzione e della stessa sede
  (la chiave di deduplica `riesame:{sede}:...`); le altre esecuzioni hanno `source_job_id` NULL e `created_by` NOT NULL.
  Il runtime non puo quindi portare occorrenze a `non_pianificabile` senza un job tracciato.

Autore della verifica (nessun contesto di sessione): il repository non ha un GUC dell'account (solo `hcm.tenant_id`,
`contesto.py`) e gli autori sono legati solo da FK. Un GUC scritto dal runtime non sarebbe piu affidabile della
colonna. Il trigger di `operational_conflict` rende `resolved_by` verificabile in modo FORTE: con `verificato` deve
essere un account ATTIVO dell'azienda con ruolo `direzione` o `amministrativo` (`role_code` e immutabile, 0007); con
`risolto` (rivalutazione, conferma, annullamento: chiusura di sistema) `resolved_by` e NULL. Limite noto: resta il
backend a scegliere QUALE amministratore attivo firma (API-002, sessione); il database esclude account inesistenti,
altrui, sospesi, disattivati o senza ruolo amministrativo, e firme su chiusure di sistema.

`source_kind = 'migrazione'` e riservato al proprietario delle tabelle (il migratore): il trigger lo rifiuta al
runtime in INSERT e UPDATE (42501), e il downgrade non conta come riempimento le righe con `version > 1`.
`occurrence_review_outcome.deadline_state` e INFORMATIVO (fotografia della scadenza al momento dell'esame, DEC-101):
non pilota nessuna transizione; lo stato dell'occorrenza dipende solo da `result_class`.

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT a colonne su tutte; UPDATE a colonne SOLO su
`visit_feasibility_current` (revisione valutata, stato, motivi, origine), `operational_conflict` (motivi, origine,
contatore, stato, chiusura) e `planning_review_request` (contatore, motivi, riesaminato, ultimo istante); nessun
DELETE. Nessun privilegio a manutenzione, conservazione, piattaforma. DELETE e TRUNCATE rifiutati anche al proprietario.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esiste una riga di conflitto, di esito, di
richiesta di riesame, una fattibilita che non sia il riempimento della migrazione o un'esecuzione `riesame`
(azienda per azienda). Il riempimento della migrazione e derivabile e si toglie con la tabella. Con tutto cio
assente toglie trigger, funzioni, tabelle e ripristina `optimization_run` come in 0047.

Revision ID: 0049
Revises: 0048
"""

# ruff: noqa: E501 (SQL e testo della migrazione)
from __future__ import annotations

from alembic import op

revision = "0049"
down_revision = "0048"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"

# Elenchi chiusi e PROVVISORI (TBD-05, da confermare in blocco col titolare): copia congelata di quelli del codice
# (`fattibilita_corrente.MOTIVI`, `conflitti.CAUSE`); un test li confronta.
MOTIVI = (
    # DEC-80
    "fuori_turno", "in_pausa", "rientro_oltre_turno", "qualifica_mancante", "veicolo_indisponibile", "sovrapposizione",
    # DEC-84
    "ricomposizione_fuori_sede", "professionista_assente", "non_sincronizzati", "rientro_non_in_sede",
    "cambio_non_approvato", "non_consentito_fuori_sede", "da_approvare",
    # DEC-98 p.9 e validatore
    "guida_mancante", "dati_non_disponibili", "fuori_finestra", "blocco_incoerente",
    # DEC-100 e DEC-102
    "fermo_dopo_conferma", "trasferimento_dopo_conferma", "turno_cambiato", "account_sospeso", "oltre_turno",
    "non_valutata",
)  # fmt: skip
SCADENZE = ("scadenza_a_rischio", "scadenza_superata")  # DEC-101
CAUSE = (*(m for m in MOTIVI if m != "non_valutata"), *SCADENZE)
ORIGINI = (
    "conferma", "import_turni", "turno_manuale", "fermo_veicolo", "stato_veicolo", "trasferimento", "sforamento",
    "sospensione_account", "riesame", "scadenza", "migrazione",
)  # fmt: skip
CLASSI = "'FEASIBLE', 'TIME_LIMIT_FEASIBLE', 'TIME_LIMIT_NO_SOLUTION', 'SEARCH_EXHAUSTED_SUBDOMAIN', 'DATA_UNAVAILABLE'"

TABELLE = (
    "visit_feasibility_current",
    "operational_conflict",
    "occurrence_review_outcome",
    "planning_review_request",
)
SOLA_AGGIUNTA = ("occurrence_review_outcome",)
SENZA_CANCELLAZIONE = ("visit_feasibility_current", "operational_conflict", "planning_review_request")
INSERT = {
    "visit_feasibility_current": (
        "id, tenant_id, site_id, visit_id, evaluated_schedule_revision_id, evaluation_state, reason_codes, "
        "source_kind, source_ref"
    ),
    "operational_conflict": (
        "id, tenant_id, site_id, visit_id, occurrence_id, operator_id, vehicle_id, cause_code, reason_codes, "
        "source_kind, source_ref, dedup_key"
    ),
    "occurrence_review_outcome": "id, tenant_id, site_id, occurrence_id, run_id, result_class, reason_codes, deadline_state",
    "planning_review_request": "id, tenant_id, site_id, last_reasons",
}
UPDATE = {
    "visit_feasibility_current": "evaluated_schedule_revision_id, evaluation_state, reason_codes, source_kind, source_ref",
    "operational_conflict": (
        "reason_codes, source_kind, source_ref, occurrences, state, resolved_by, resolution_code"
    ),
    "planning_review_request": "revision, last_reasons, reviewed_revision, last_run_at",
}


def _elenco(codici: tuple[str, ...]) -> str:
    return "ARRAY[" + ", ".join(f"'{c}'" for c in codici) + "]::text[]"


def _in(codici: tuple[str, ...]) -> str:
    return ", ".join(f"'{c}'" for c in codici)


def _chiuso(colonna: str, codici: tuple[str, ...]) -> str:
    """CHECK di un array di codici: monodimensionale, senza NULL, solo valori dell'elenco chiuso, al piu 20."""
    return (
        f"{colonna} IS NOT NULL AND cardinality({colonna}) <= 20 AND array_ndims({colonna}) IS NOT DISTINCT FROM "
        f"CASE WHEN cardinality({colonna}) = 0 THEN NULL ELSE 1 END AND {colonna} <@ {_elenco(codici)}"
    )


def _rls(tabella: str) -> None:
    op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabella}_tenant ON {tabella} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )


def upgrade() -> None:
    # --- optimization_run: riesame senza account -------------------------------------------------
    op.execute("ALTER TABLE optimization_run DROP CONSTRAINT optimization_run_run_kind_check")
    op.execute(
        "ALTER TABLE optimization_run ADD CONSTRAINT optimization_run_run_kind_check "
        "CHECK (run_kind IN ('slot_singolo', 'slot_serie', 'riesame'))"
    )
    op.execute("ALTER TABLE optimization_run ALTER COLUMN created_by DROP NOT NULL")
    op.execute(
        "ALTER TABLE optimization_run ADD CONSTRAINT optimization_run_creatore "
        "CHECK (created_by IS NOT NULL OR run_kind = 'riesame')"
    )
    # Il riesame non ha un account: l'autore e il job (tracciato, stesso tipo, stessa azienda e sede).
    op.execute("ALTER TABLE tec_job ADD CONSTRAINT tec_job_tenant_id_id_key UNIQUE (tenant_id, id)")
    op.execute("ALTER TABLE optimization_run ADD COLUMN source_job_id uuid")
    op.execute(
        "ALTER TABLE optimization_run ADD CONSTRAINT optimization_run_job "
        "CHECK ((run_kind = 'riesame') = (source_job_id IS NOT NULL))"
    )
    op.execute(
        "ALTER TABLE optimization_run ADD CONSTRAINT optimization_run_job_fk "
        "FOREIGN KEY (tenant_id, source_job_id) REFERENCES tec_job (tenant_id, id)"
    )
    op.execute(
        """
        CREATE FUNCTION optimization_run_riesame_job() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_tipo text; v_stato text; v_chiave text;
        BEGIN
            IF NEW.run_kind <> 'riesame' THEN
                RETURN NEW;
            END IF;
            SELECT j.tipo, j.stato, j.chiave_dedup INTO v_tipo, v_stato, v_chiave
            FROM public.tec_job j WHERE j.tenant_id = NEW.tenant_id AND j.id = NEW.source_job_id;
            IF v_tipo IS DISTINCT FROM 'pianificazione.riesame' OR v_stato NOT IN ('in_coda', 'in_esecuzione')
               OR v_chiave IS NULL OR left(v_chiave, 8 + 36 + 1) IS DISTINCT FROM 'riesame:' || NEW.site_id::text || ':' THEN
                RAISE EXCEPTION 'optimization_run: un riesame cita un job pianificazione.riesame della stessa sede, accodato o in esecuzione'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER optimization_run_riesame_job BEFORE INSERT ON optimization_run "
        "FOR EACH ROW EXECUTE FUNCTION optimization_run_riesame_job()"
    )

    # --- visit_feasibility_current -----------------------------------------------------------------
    op.execute(
        f"""
        CREATE TABLE visit_feasibility_current (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid NOT NULL,
            evaluated_schedule_revision_id uuid NOT NULL,
            evaluation_state text NOT NULL CHECK (evaluation_state IN ('fattibile', 'non_fattibile', 'da_verificare')),
            reason_codes text[] NOT NULL DEFAULT '{{}}',
            source_kind text NOT NULL CHECK (source_kind IN ({_in(ORIGINI)})),
            source_ref uuid,
            evaluated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT visit_feasibility_current_motivi_chiusi CHECK ({_chiuso("reason_codes", MOTIVI)}),
            CONSTRAINT visit_feasibility_current_stato_motivi CHECK (
                (evaluation_state = 'fattibile' AND cardinality(reason_codes) = 0)
                OR (evaluation_state <> 'fattibile' AND cardinality(reason_codes) >= 1)),
            CONSTRAINT visit_feasibility_current_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT visit_feasibility_current_visita_key UNIQUE (tenant_id, visit_id),
            CONSTRAINT visit_feasibility_current_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id)
                REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT visit_feasibility_current_revision_fk FOREIGN KEY (tenant_id, visit_id, evaluated_schedule_revision_id)
                REFERENCES visit_schedule_revision (tenant_id, visit_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX visit_feasibility_current_stato_idx ON visit_feasibility_current (tenant_id, site_id, evaluation_state)"
    )
    op.execute(
        """
        CREATE FUNCTION visit_feasibility_current_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            -- `migrazione` e il riempimento del migratore (proprietario della tabella), mai una scrittura del runtime
            IF NEW.source_kind = 'migrazione'
               AND (pg_trigger_depth() > 1  -- mai da un altro trigger, anche SECURITY DEFINER del migratore
                    OR current_user::text IS DISTINCT FROM (SELECT pg_get_userbyid(c.relowner)::text FROM pg_class c WHERE c.oid = TG_RELID)) THEN
                RAISE EXCEPTION 'visit_feasibility_current: l''origine migrazione e riservata al migratore' USING ERRCODE = '42501';
            END IF;
            IF TG_OP = 'INSERT' THEN
                NEW.version := 1;
                NEW.evaluated_at := clock_timestamp();
                RETURN NEW;
            END IF;
            IF to_jsonb(NEW) - 'evaluated_schedule_revision_id' - 'evaluation_state' - 'reason_codes' - 'source_kind'
                   - 'source_ref' - 'evaluated_at' - 'version'
               IS DISTINCT FROM to_jsonb(OLD) - 'evaluated_schedule_revision_id' - 'evaluation_state' - 'reason_codes'
                   - 'source_kind' - 'source_ref' - 'evaluated_at' - 'version' THEN
                RAISE EXCEPTION 'visit_feasibility_current: visita, sede e identificativo sono immutabili'
                    USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            NEW.evaluated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER visit_feasibility_current_invarianti BEFORE INSERT OR UPDATE ON visit_feasibility_current "
        "FOR EACH ROW EXECUTE FUNCTION visit_feasibility_current_invarianti()"
    )
    # La revisione valutata e SEMPRE quella corrente della visita (non una vecchia). Trigger AFTER: i controlli delle
    # FK (nome `RI_ConstraintTrigger_*`) scattano prima per ordine alfabetico, quindi una revisione di un'altra visita
    # resta 23503 e questa guardia vede solo revisioni della stessa visita.
    op.execute(
        """
        CREATE FUNCTION visit_feasibility_current_revisione() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_corrente uuid;
        BEGIN
            SELECT v.current_schedule_revision_id INTO v_corrente FROM public.visit v
            WHERE v.tenant_id = NEW.tenant_id AND v.id = NEW.visit_id;
            IF v_corrente IS DISTINCT FROM NEW.evaluated_schedule_revision_id THEN
                RAISE EXCEPTION 'visit_feasibility_current: la revisione valutata deve essere quella corrente della visita'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER visit_feasibility_current_revisione AFTER INSERT OR UPDATE ON visit_feasibility_current "
        "FOR EACH ROW EXECUTE FUNCTION visit_feasibility_current_revisione()"
    )

    # --- operational_conflict ----------------------------------------------------------------------
    op.execute(
        f"""
        CREATE TABLE operational_conflict (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            visit_id uuid,
            occurrence_id uuid,
            operator_id uuid,
            vehicle_id uuid,
            cause_code text NOT NULL CHECK (cause_code IN ({_in(CAUSE)})),
            reason_codes text[] NOT NULL DEFAULT '{{}}',
            source_kind text NOT NULL CHECK (source_kind IN ({_in(ORIGINI)})),
            source_ref uuid,
            dedup_key text NOT NULL CHECK (char_length(dedup_key) BETWEEN 1 AND 300 AND dedup_key ~ '^[A-Za-z0-9_:|.-]+$'),
            state text NOT NULL DEFAULT 'aperto' CHECK (state IN ('aperto', 'risolto', 'verificato')),
            occurrences integer NOT NULL DEFAULT 1 CHECK (occurrences >= 1),
            detected_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            last_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            resolved_at timestamptz,
            resolved_by uuid,
            resolution_code text CHECK (resolution_code IN ('rivalutazione', 'conferma', 'annullamento', 'verifica_amministrativa')),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            CONSTRAINT operational_conflict_motivi_chiusi CHECK ({_chiuso("reason_codes", MOTIVI)}),
            CONSTRAINT operational_conflict_almeno_un_riferimento CHECK (
                num_nonnulls(visit_id, occurrence_id, operator_id, vehicle_id) >= 1),
            CONSTRAINT operational_conflict_visita_con_occorrenza CHECK (visit_id IS NULL OR occurrence_id IS NOT NULL),
            CONSTRAINT operational_conflict_chiusura CHECK (
                (state = 'aperto' AND resolved_at IS NULL AND resolved_by IS NULL AND resolution_code IS NULL)
                OR (state = 'risolto' AND resolved_at IS NOT NULL AND resolved_by IS NULL AND resolution_code IS NOT NULL AND resolution_code IN ('rivalutazione', 'conferma', 'annullamento'))
                OR (state = 'verificato' AND resolved_at IS NOT NULL AND resolved_by IS NOT NULL
                    AND resolution_code IS NOT NULL AND resolution_code = 'verifica_amministrativa')),
            CONSTRAINT operational_conflict_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT operational_conflict_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT operational_conflict_visit_fk FOREIGN KEY (tenant_id, site_id, visit_id)
                REFERENCES visit (tenant_id, site_id, id),
            CONSTRAINT operational_conflict_visit_occurrence_fk FOREIGN KEY (tenant_id, visit_id, occurrence_id)
                REFERENCES visit (tenant_id, id, occurrence_id),
            CONSTRAINT operational_conflict_occurrence_fk FOREIGN KEY (tenant_id, site_id, occurrence_id)
                REFERENCES occurrence (tenant_id, site_id, id),
            CONSTRAINT operational_conflict_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT operational_conflict_vehicle_fk FOREIGN KEY (tenant_id, site_id, vehicle_id)
                REFERENCES vehicle (tenant_id, site_id, id),
            CONSTRAINT operational_conflict_resolved_by_fk FOREIGN KEY (tenant_id, resolved_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX operational_conflict_aperto_key ON operational_conflict (tenant_id, dedup_key) "
        "WHERE state = 'aperto'"
    )
    op.execute(
        "CREATE INDEX operational_conflict_elenco_idx ON operational_conflict (tenant_id, site_id, state, detected_at DESC, id)"
    )
    op.execute(
        "CREATE INDEX operational_conflict_visita_idx ON operational_conflict (tenant_id, visit_id) WHERE visit_id IS NOT NULL"
    )
    op.execute(
        """
        CREATE FUNCTION operational_conflict_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ruolo text; v_stato text;
        BEGIN
            IF NEW.source_kind = 'migrazione'
               AND (pg_trigger_depth() > 1  -- mai da un altro trigger, anche SECURITY DEFINER del migratore
                    OR current_user::text IS DISTINCT FROM (SELECT pg_get_userbyid(c.relowner)::text FROM pg_class c WHERE c.oid = TG_RELID)) THEN
                RAISE EXCEPTION 'operational_conflict: l''origine migrazione e riservata al migratore' USING ERRCODE = '42501';
            END IF;
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'aperto' THEN
                    RAISE EXCEPTION 'operational_conflict: un conflitto nasce aperto' USING ERRCODE = '23514';
                END IF;
                NEW.occurrences := 1;
                NEW.version := 1;
                NEW.detected_at := clock_timestamp();
                NEW.last_seen_at := NEW.detected_at;
                RETURN NEW;
            END IF;
            IF OLD.state <> 'aperto' THEN
                RAISE EXCEPTION 'operational_conflict: un conflitto chiuso e immutabile' USING ERRCODE = '55000';
            END IF;
            IF to_jsonb(NEW) - 'reason_codes' - 'source_kind' - 'source_ref' - 'occurrences' - 'state' - 'resolved_at'
                   - 'resolved_by' - 'resolution_code' - 'last_seen_at' - 'version'
               IS DISTINCT FROM to_jsonb(OLD) - 'reason_codes' - 'source_kind' - 'source_ref' - 'occurrences' - 'state'
                   - 'resolved_at' - 'resolved_by' - 'resolution_code' - 'last_seen_at' - 'version' THEN
                RAISE EXCEPTION 'operational_conflict: visita, risorse, causa e chiave di deduplica sono immutabili'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.state = 'aperto' THEN  -- altro evento sullo stesso conflitto: il contatore cresce di 1
                IF NEW.occurrences IS DISTINCT FROM OLD.occurrences + 1 THEN
                    RAISE EXCEPTION 'operational_conflict: il contatore cresce solo di 1' USING ERRCODE = '23514';
                END IF;
                NEW.last_seen_at := clock_timestamp();
            ELSE  -- chiusura: nessun altro cambio del contatore
                IF NEW.occurrences IS DISTINCT FROM OLD.occurrences THEN
                    RAISE EXCEPTION 'operational_conflict: la chiusura non cambia il contatore' USING ERRCODE = '23514';
                END IF;
                NEW.last_seen_at := OLD.last_seen_at;
                NEW.resolved_at := clock_timestamp();
                IF NEW.state = 'verificato' THEN  -- chi verifica e un amministratore attivo dell'azienda (nessun GUC di sessione)
                    SELECT a.role_code, a.status INTO v_ruolo, v_stato FROM public.account a
                    WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.resolved_by;
                    IF v_ruolo IS NULL OR v_ruolo NOT IN ('direzione', 'amministrativo') OR v_stato <> 'attivo' THEN
                        RAISE EXCEPTION 'operational_conflict: la verifica e di un account attivo con ruolo direzione o amministrativo'
                            USING ERRCODE = '23514';
                    END IF;
                END IF;
            END IF;
            NEW.version := OLD.version + 1;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER operational_conflict_invarianti BEFORE INSERT OR UPDATE ON operational_conflict "
        "FOR EACH ROW EXECUTE FUNCTION operational_conflict_invarianti()"
    )

    # --- occurrence_review_outcome -------------------------------------------------------------------
    op.execute(
        f"""
        CREATE TABLE occurrence_review_outcome (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            occurrence_id uuid NOT NULL,
            run_id uuid NOT NULL,
            result_class text NOT NULL CHECK (result_class IN ({CLASSI})),
            reason_codes text[] NOT NULL DEFAULT '{{}}',
            -- INFORMATIVO: scadenza al momento dell'esame (DEC-101); nessuna transizione dipende da questo valore
            deadline_state text NOT NULL CHECK (deadline_state IN ('nei_termini', 'a_rischio', 'scaduta')),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT occurrence_review_outcome_motivi_chiusi CHECK ({_chiuso("reason_codes", MOTIVI)}),
            CONSTRAINT occurrence_review_outcome_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT occurrence_review_outcome_esame_key UNIQUE (tenant_id, run_id, occurrence_id),
            CONSTRAINT occurrence_review_outcome_occurrence_fk FOREIGN KEY (tenant_id, site_id, occurrence_id)
                REFERENCES occurrence (tenant_id, site_id, id),
            CONSTRAINT occurrence_review_outcome_run_fk FOREIGN KEY (tenant_id, site_id, run_id)
                REFERENCES optimization_run (tenant_id, site_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX occurrence_review_outcome_occorrenza_idx ON occurrence_review_outcome (tenant_id, occurrence_id, created_at DESC)"
    )
    # L'esito porta lo stato dell'occorrenza. SECURITY DEFINER: il runtime NON ha UPDATE su `occurrence`; la guardia
    # `pg_trigger_depth() >= 2` dei trigger di 0046/0047 fa si che lo stato cambi SOLO da qui o dalla visita. Il
    # contesto dell'azienda resta quello del chiamante (RLS FORCE).
    op.execute(
        """
        CREATE FUNCTION occurrence_review_outcome_porta_stato() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_classe text; v_tipo text; v_req_run uuid; v_req_occ uuid;
        BEGIN
            SELECT r.result_class, r.run_kind, r.request_id INTO v_classe, v_tipo, v_req_run
            FROM public.optimization_run r
            WHERE r.tenant_id = NEW.tenant_id AND r.site_id = NEW.site_id AND r.id = NEW.run_id;
            SELECT o.request_id INTO v_req_occ FROM public.occurrence o
            WHERE o.tenant_id = NEW.tenant_id AND o.site_id = NEW.site_id AND o.id = NEW.occurrence_id;
            IF v_tipo IS DISTINCT FROM 'riesame' OR v_classe IS DISTINCT FROM NEW.result_class
               OR v_req_run IS DISTINCT FROM v_req_occ THEN
                RAISE EXCEPTION 'occurrence_review_outcome: l''esito deve citare un riesame della stessa richiesta e della stessa classe'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.result_class = 'SEARCH_EXHAUSTED_SUBDOMAIN' THEN
                UPDATE public.occurrence SET planning_state = 'non_pianificabile'
                WHERE tenant_id = NEW.tenant_id AND site_id = NEW.site_id AND id = NEW.occurrence_id
                  AND planning_state = 'da_pianificare';
            ELSIF NEW.result_class IN ('FEASIBLE', 'TIME_LIMIT_FEASIBLE') THEN
                UPDATE public.occurrence SET planning_state = 'da_pianificare'
                WHERE tenant_id = NEW.tenant_id AND site_id = NEW.site_id AND id = NEW.occurrence_id
                  AND planning_state = 'non_pianificabile';
            END IF;  -- TIME_LIMIT_NO_SOLUTION e DATA_UNAVAILABLE: nessun cambio; una `confermata` non si tocca mai
            RETURN NULL;
        END
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION occurrence_review_outcome_porta_stato() FROM PUBLIC")
    op.execute(
        "CREATE TRIGGER occurrence_review_outcome_porta_stato AFTER INSERT ON occurrence_review_outcome "
        "FOR EACH ROW EXECUTE FUNCTION occurrence_review_outcome_porta_stato()"
    )

    # --- planning_review_request -----------------------------------------------------------------------
    op.execute(
        f"""
        CREATE TABLE planning_review_request (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            revision bigint NOT NULL DEFAULT 1 CHECK (revision >= 1),
            last_reasons text[] NOT NULL DEFAULT '{{}}',
            reviewed_revision bigint NOT NULL DEFAULT 0 CHECK (reviewed_revision >= 0),
            last_run_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT planning_review_request_motivi_chiusi CHECK ({_chiuso("last_reasons", MOTIVI)}),
            CONSTRAINT planning_review_request_riesaminata CHECK (reviewed_revision <= revision),
            CONSTRAINT planning_review_request_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT planning_review_request_sede_key UNIQUE (tenant_id, site_id),
            CONSTRAINT planning_review_request_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION planning_review_request_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                NEW.revision := 1;
                NEW.reviewed_revision := 0;
                NEW.last_run_at := NULL;
                NEW.updated_at := clock_timestamp();
                RETURN NEW;
            END IF;
            IF to_jsonb(NEW) - 'revision' - 'last_reasons' - 'reviewed_revision' - 'last_run_at' - 'updated_at'
               IS DISTINCT FROM to_jsonb(OLD) - 'revision' - 'last_reasons' - 'reviewed_revision' - 'last_run_at' - 'updated_at' THEN
                RAISE EXCEPTION 'planning_review_request: sede e identificativo sono immutabili' USING ERRCODE = '23514';
            END IF;
            IF NEW.revision NOT IN (OLD.revision, OLD.revision + 1) THEN
                RAISE EXCEPTION 'planning_review_request: la revisione cresce solo di 1' USING ERRCODE = '23514';
            END IF;
            IF NEW.reviewed_revision < OLD.reviewed_revision OR NEW.reviewed_revision > NEW.revision THEN
                RAISE EXCEPTION 'planning_review_request: la revisione riesaminata non torna indietro e non supera quella richiesta'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.revision <> OLD.revision AND NEW.reviewed_revision <> OLD.reviewed_revision THEN
                RAISE EXCEPTION 'planning_review_request: un evento e un riesame sono due scritture distinte'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.last_run_at IS NOT NULL AND NEW.last_run_at > clock_timestamp() THEN
                RAISE EXCEPTION 'planning_review_request: l''ultimo riesame non e nel futuro' USING ERRCODE = '23514';
            END IF;
            IF NEW.last_run_at IS NOT NULL AND OLD.last_run_at IS NOT NULL AND NEW.last_run_at < OLD.last_run_at THEN
                RAISE EXCEPTION 'planning_review_request: l''ultimo riesame non torna indietro' USING ERRCODE = '23514';
            END IF;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER planning_review_request_invarianti BEFORE INSERT OR UPDATE ON planning_review_request "
        "FOR EACH ROW EXECUTE FUNCTION planning_review_request_invarianti()"
    )

    # --- sola aggiunta, senza cancellazione, RLS, privilegi (funzioni di 0047) -------------------------
    for tabella in SOLA_AGGIUNTA:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_change BEFORE UPDATE OR DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION pianificazione_sola_aggiunta()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION pianificazione_sola_aggiunta()"
        )
    for tabella in SENZA_CANCELLAZIONE:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_delete BEFORE DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION pianificazione_senza_cancellazione()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION pianificazione_senza_cancellazione()"
        )
    for tabella in TABELLE:
        _rls(tabella)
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
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({INSERT[tabella]}) ON {tabella} TO hcm_runtime")
    op.execute("GRANT INSERT (source_job_id) ON optimization_run TO hcm_runtime")
    for tabella, colonne in UPDATE.items():
        op.execute(f"GRANT UPDATE ({colonne}) ON {tabella} TO hcm_runtime")

    # --- visite esistenti: fattibilita da verificare, motivo `non_valutata` ----------------------------
    # FORCE RLS vale anche per il proprietario: azienda per azienda, con il contesto impostato (come il downgrade
    # di 0047). La riga e derivabile: il primo riesame la sostituisce con la valutazione vera.
    op.execute(
        """
        DO $$
        DECLARE v_t uuid;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                INSERT INTO public.visit_feasibility_current
                    (tenant_id, site_id, visit_id, evaluated_schedule_revision_id, evaluation_state, reason_codes, source_kind)
                SELECT v.tenant_id, v.site_id, v.id, v.current_schedule_revision_id, 'da_verificare',
                       ARRAY['non_valutata']::text[], 'migrazione'
                FROM public.visit v WHERE v.current_schedule_revision_id IS NOT NULL;
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
        END
        $$
        """
    )


def downgrade() -> None:
    # Fail closed: conflitti, esiti e richieste di riesame sono dati dell'azienda. Con FORCE RLS anche il proprietario
    # vede solo l'azienda del contesto: si esamina ogni azienda. Il riempimento della migrazione non e un dato.
    for tabella in (*TABELLE, "optimization_run"):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot
                    + (SELECT count(*) FROM public.visit_feasibility_current WHERE source_kind <> 'migrazione' OR version <> 1)
                    + (SELECT count(*) FROM public.operational_conflict)
                    + (SELECT count(*) FROM public.occurrence_review_outcome)
                    + (SELECT count(*) FROM public.planning_review_request)
                    + (SELECT count(*) FROM public.optimization_run WHERE run_kind = 'riesame' OR created_by IS NULL);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0049 rifiutato: esistono % righe di fattibilita, conflitti, esiti o '
                    'richieste di riesame; sono dati dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP TRIGGER occurrence_review_outcome_porta_stato ON occurrence_review_outcome")
    op.execute("DROP TRIGGER optimization_run_riesame_job ON optimization_run")
    for tabella in reversed(TABELLE):
        op.execute(f"DROP TABLE {tabella}")
    for funzione in (
        "optimization_run_riesame_job",
        "planning_review_request_invarianti",
        "occurrence_review_outcome_porta_stato",
        "operational_conflict_invarianti",
        "visit_feasibility_current_invarianti",
        "visit_feasibility_current_revisione",
    ):
        op.execute(f"DROP FUNCTION {funzione}()")
    op.execute("ALTER TABLE optimization_run DROP CONSTRAINT optimization_run_job_fk")
    op.execute("ALTER TABLE optimization_run DROP CONSTRAINT optimization_run_job")
    op.execute("ALTER TABLE optimization_run DROP COLUMN source_job_id")
    op.execute("ALTER TABLE tec_job DROP CONSTRAINT tec_job_tenant_id_id_key")
    op.execute("ALTER TABLE optimization_run DROP CONSTRAINT optimization_run_creatore")
    op.execute("ALTER TABLE optimization_run ALTER COLUMN created_by SET NOT NULL")
    op.execute("ALTER TABLE optimization_run DROP CONSTRAINT optimization_run_run_kind_check")
    op.execute(
        "ALTER TABLE optimization_run ADD CONSTRAINT optimization_run_run_kind_check "
        "CHECK (run_kind IN ('slot_singolo', 'slot_serie'))"
    )
