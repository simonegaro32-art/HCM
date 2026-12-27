"""Messaggi urgenti e presenza dell'ufficio (W-CHT-004, W-CHT-005, W-CHT-006, W-CHT-007; HCM-07 §12 `chat_urgent_case`,
`chat_urgent_assignment_event`, `admin_presence`; DEC-175…177; DoR M09 §5).

- `chat_message.urgent`: lo segna l'operatore quando scrive, solo nel canale della sede. Il messaggio resta immutabile.
- `chat_urgent_case` (T,S): il caso di un messaggio urgente. Nasce SOLO dal trigger sul messaggio, cosi nessun percorso puo
  dimenticarlo. In attesa, in carico a UNA persona dell'ufficio, risolto da lei con un esito. Senza `changed_by` il cambio e automatico:
  puo passare un caso in carico a un collega o rimetterlo in attesa, mai prendere un caso in attesa ne chiuderlo.
- `chat_urgent_event` (T): la storia, sola aggiunta, scritta dal database.
- `office_presence` (T): ultimo segnale e ultima attivita nell'hub di una persona dell'ufficio in una sede; una riga sola, nessuna
  storia. `office_availability` (T): «non disponibile» detto dalla persona, per tutte le sue sedi.
- Un avviso per caso nel centro avvisi (0063), chiuso quando il caso e risolto. Nessuna colonna verso visite, pazienti o richieste.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono messaggi urgenti. Le presenze si perdono.

Revision ID: 0066
Revises: 0065
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0066"
down_revision = "0065"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# Copie congelate degli elenchi di `notifiche.py`
CATEGORIE_0064 = (
    "conflitto", "registrazione", "esecuzione", "segnalazione", "passaggio", "trasferimento", "visita", "istruzioni", "ritardo",
    "mezzo", "domicilio",
)  # fmt: skip
CODICI_0064 = (
    "conflitto_aperto", "registrazione_da_controllare", "visita_non_eseguita", "visita_interrotta", "imprevisto_segnalato",
    "turno_finito_prima", "passaggio_da_comunicare", "richiesta_trasferita", "visita_assegnata", "visita_tolta", "visita_annullata",
    "visita_spostata", "visita_modificata", "visita_riaperta", "istruzioni_cambiate", "ritardo_segnalato", "registrazione_accettata",
    "registrazione_non_accettata", "mezzo_senza_segnale", "rientro_in_ritardo", "domicilio_da_controllare", "domicilio_corretto",
    "domicilio_non_corretto",
)  # fmt: skip
CATEGORIE = (*CATEGORIE_0064, "messaggio")
CODICI = (*CODICI_0064, "messaggio_urgente", "urgenza_passata", "urgenza_senza_responsabile")
ESITO_MASSIMO = 500
CASO, EVENTO, PRESENZA, DISPONIBILITA = (
    "chat_urgent_case",
    "chat_urgent_event",
    "office_presence",
    "office_availability",
)
NUOVE = (CASO, EVENTO, PRESENZA, DISPONIBILITA)
AVVISO = "notification_da_messaggio_urgente"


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
        "ALTER TABLE chat_message ADD COLUMN urgent boolean NOT NULL DEFAULT false, "
        "ADD CONSTRAINT chat_message_urgente CHECK (NOT urgent OR author_side = 'operatore')"
    )
    op.execute(
        f"""
        CREATE TABLE {CASO} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            conversation_id uuid NOT NULL,
            message_id uuid NOT NULL,
            state text NOT NULL DEFAULT 'in_attesa' CHECK (state IN ('in_attesa', 'in_carico', 'risolta')),
            assigned_account_id uuid,
            opened_at timestamptz NOT NULL,
            claimed_at timestamptz,
            resolved_at timestamptz,
            outcome text CHECK (outcome = btrim(outcome, E' \\n\\t') AND char_length(outcome) BETWEEN 1 AND {ESITO_MASSIMO}),
            version integer NOT NULL DEFAULT 1 CHECK (version >= 1),
            changed_by uuid,
            changed_at timestamptz NOT NULL,
            CONSTRAINT {CASO}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {CASO}_message_key UNIQUE (tenant_id, message_id),
            CONSTRAINT {CASO}_responsabile CHECK ((state = 'in_attesa') = (assigned_account_id IS NULL)
                AND (state = 'in_attesa') = (claimed_at IS NULL)),
            CONSTRAINT {CASO}_soluzione CHECK ((state = 'risolta') = (resolved_at IS NOT NULL) AND (state = 'risolta') = (outcome IS NOT NULL)),
            CONSTRAINT {CASO}_conversation_fk FOREIGN KEY (tenant_id, site_id, conversation_id)
                REFERENCES conversation (tenant_id, site_id, id),
            CONSTRAINT {CASO}_message_fk FOREIGN KEY (tenant_id, message_id) REFERENCES chat_message (tenant_id, id),
            CONSTRAINT {CASO}_assigned_fk FOREIGN KEY (tenant_id, assigned_account_id) REFERENCES account (tenant_id, id),
            CONSTRAINT {CASO}_changed_by_fk FOREIGN KEY (tenant_id, changed_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        f"CREATE INDEX {CASO}_aperti_idx ON {CASO} (tenant_id, site_id, opened_at) WHERE state <> 'risolta'"
    )
    op.execute(
        f"CREATE INDEX {CASO}_risolti_idx ON {CASO} (tenant_id, site_id, resolved_at DESC) WHERE state = 'risolta'"
    )
    op.execute(
        f"CREATE INDEX {CASO}_conversazione_idx ON {CASO} (tenant_id, conversation_id, opened_at DESC)"
    )
    op.execute(
        f"CREATE INDEX {CASO}_responsabile_idx ON {CASO} (tenant_id, assigned_account_id) WHERE state = 'in_carico'"
    )
    op.execute(
        f"""
        CREATE TABLE {EVENTO} (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            urgent_case_id uuid NOT NULL,
            version integer NOT NULL,
            kind text NOT NULL CHECK (kind IN ('aperta', 'presa', 'assegnata', 'passata', 'passata_da_sola', 'rimasta_senza', 'risolta')),
            from_account_id uuid,
            to_account_id uuid,
            by_account_id uuid,
            occurred_at timestamptz NOT NULL,
            PRIMARY KEY (tenant_id, urgent_case_id, version),
            CONSTRAINT {EVENTO}_case_fk FOREIGN KEY (tenant_id, urgent_case_id) REFERENCES {CASO} (tenant_id, id),
            CONSTRAINT {EVENTO}_from_fk FOREIGN KEY (tenant_id, from_account_id) REFERENCES account (tenant_id, id),
            CONSTRAINT {EVENTO}_to_fk FOREIGN KEY (tenant_id, to_account_id) REFERENCES account (tenant_id, id),
            CONSTRAINT {EVENTO}_by_fk FOREIGN KEY (tenant_id, by_account_id) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE {PRESENZA} (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            site_id uuid NOT NULL,
            heartbeat_at timestamptz NOT NULL,
            active_at timestamptz NOT NULL,
            PRIMARY KEY (tenant_id, account_id, site_id),
            CONSTRAINT {PRESENZA}_istanti CHECK (active_at <= heartbeat_at),
            CONSTRAINT {PRESENZA}_account_fk FOREIGN KEY (tenant_id, account_id) REFERENCES account (tenant_id, id),
            CONSTRAINT {PRESENZA}_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE {DISPONIBILITA} (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            unavailable boolean NOT NULL,
            PRIMARY KEY (tenant_id, account_id),
            CONSTRAINT {DISPONIBILITA}_account_fk FOREIGN KEY (tenant_id, account_id) REFERENCES account (tenant_id, id)
        )
        """
    )


UFFICIO = """EXISTS (SELECT 1 FROM public.account a JOIN public.account_site_scope z ON z.tenant_id = a.tenant_id AND z.account_id = a.id
            AND z.site_id = {s} AND z.revoked_at IS NULL WHERE a.tenant_id = NEW.tenant_id AND a.id = {a} AND a.status = 'attivo'
            AND a.role_code IN ('direzione', 'amministrativo'))"""
VARIABILI = "ARRAY['state', 'assigned_account_id', 'claimed_at', 'resolved_at', 'outcome', 'version', 'changed_by', 'changed_at']"

# DEFINER: l'applicazione non crea casi ne storia. RLS FORCE vale anche qui.
FUNZIONI = (
    f"""
CREATE FUNCTION {CASO}_apri() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.conversation c WHERE c.tenant_id = NEW.tenant_id AND c.id = NEW.conversation_id AND c.kind = 'sede') THEN
        RAISE EXCEPTION '{CASO}: un messaggio urgente va a tutto l''ufficio della sede' USING ERRCODE = '23514';
    END IF;
    INSERT INTO public.{CASO} (tenant_id, site_id, conversation_id, message_id, opened_at, changed_by, changed_at)
        VALUES (NEW.tenant_id, NEW.site_id, NEW.conversation_id, NEW.id, NEW.sent_at, NEW.author_account_id, NEW.sent_at);
    RETURN NULL;
END
$$
""",
    f"""
CREATE FUNCTION {CASO}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.state <> 'in_attesa' OR NEW.version <> 1 THEN
            RAISE EXCEPTION '{CASO}: nasce in attesa' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.state = 'risolta' THEN
        RAISE EXCEPTION '{CASO}: un''urgenza risolta non cambia' USING ERRCODE = '55000';
    END IF;
    IF (to_jsonb(NEW) - {VARIABILI}) IS DISTINCT FROM (to_jsonb(OLD) - {VARIABILI}) THEN
        RAISE EXCEPTION '{CASO}: cambiano solo stato, responsabile ed esito' USING ERRCODE = '55000';
    END IF;
    NEW.version := OLD.version + 1;
    NEW.changed_at := GREATEST(NEW.changed_at, OLD.changed_at);
    NEW.resolved_at := NULL;
    IF NEW.state = 'in_carico' THEN
        IF NEW.assigned_account_id IS NOT DISTINCT FROM OLD.assigned_account_id OR (OLD.state = 'in_attesa' AND NEW.changed_by IS NULL)
                OR NOT {UFFICIO.format(s="NEW.site_id", a="NEW.assigned_account_id")} THEN
            RAISE EXCEPTION '{CASO}: il responsabile non e valido' USING ERRCODE = '23514';
        END IF;
        NEW.claimed_at := NEW.changed_at;
    ELSIF NEW.state = 'in_attesa' THEN
        IF OLD.state <> 'in_carico' OR NEW.changed_by IS NOT NULL THEN
            RAISE EXCEPTION '{CASO}: torna in attesa solo se nessuno e disponibile' USING ERRCODE = '23514';
        END IF;
        NEW.claimed_at := NULL;
    ELSE
        IF OLD.state <> 'in_carico' OR NEW.assigned_account_id IS DISTINCT FROM OLD.assigned_account_id
                OR NEW.changed_by IS DISTINCT FROM OLD.assigned_account_id THEN
            RAISE EXCEPTION '{CASO}: la risolve solo chi l''ha in carico' USING ERRCODE = '23514';
        END IF;
        NEW.claimed_at := OLD.claimed_at;
        NEW.resolved_at := NEW.changed_at;
    END IF;
    RETURN NEW;
END
$$
""",
    f"""
CREATE FUNCTION {CASO}_storia() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_da uuid := CASE WHEN TG_OP = 'UPDATE' THEN OLD.assigned_account_id END;
BEGIN
    INSERT INTO public.{EVENTO} (tenant_id, urgent_case_id, version, kind, from_account_id, to_account_id, by_account_id, occurred_at)
    VALUES (NEW.tenant_id, NEW.id, NEW.version,
        CASE WHEN TG_OP = 'INSERT' THEN 'aperta' WHEN NEW.state = 'risolta' THEN 'risolta' WHEN NEW.state = 'in_attesa' THEN 'rimasta_senza'
            WHEN NEW.changed_by IS NULL THEN 'passata_da_sola' WHEN NEW.changed_by = NEW.assigned_account_id AND v_da IS NULL THEN 'presa'
            WHEN v_da IS NULL THEN 'assegnata' ELSE 'passata' END,
        v_da, NEW.assigned_account_id, NEW.changed_by, NEW.changed_at);
    RETURN NULL;
END
$$
""",
    f"""
CREATE FUNCTION {EVENTO}_controllo() RETURNS trigger LANGUAGE plpgsql
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    RAISE EXCEPTION '{EVENTO}: la storia non si modifica' USING ERRCODE = '55000';
END
$$
""",
    f"""
CREATE FUNCTION {PRESENZA}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NOT {UFFICIO.format(s="NEW.site_id", a="NEW.account_id")} THEN
        RAISE EXCEPTION '{PRESENZA}: solo una persona dell''ufficio di quella sede' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
""",
    # differito e in fila per azienda come gli altri avvisi (0063)
    f"""
CREATE FUNCTION {AVVISO}() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_chiave text := 'urgenza:' || NEW.id; v_op uuid;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM public.{CASO} c WHERE c.tenant_id = NEW.tenant_id AND c.id = NEW.id AND c.version = NEW.version) THEN
        RETURN NULL;  -- nella stessa transazione e cambiato ancora: conta l'ultimo
    END IF;
    IF NEW.state = 'risolta' THEN
        PERFORM public.notification_chiudi(NEW.tenant_id, NEW.site_id, v_chiave);
        RETURN NULL;
    END IF;
    SELECT c.operator_id INTO v_op FROM public.conversation c WHERE c.tenant_id = NEW.tenant_id AND c.id = NEW.conversation_id;
    IF TG_OP = 'UPDATE' AND NEW.state = 'in_carico' AND NEW.changed_by = NEW.assigned_account_id AND OLD.assigned_account_id IS NULL THEN
        -- qualcuno se ne occupa: resta aperto, ma non e piu da guardare subito e non torna da leggere
        UPDATE public.notification SET severity = 'importante', code = 'messaggio_urgente' WHERE tenant_id = NEW.tenant_id
            AND site_id = NEW.site_id AND dedup_key = v_chiave AND state = 'aperto';
        RETURN NULL;
    END IF;
    PERFORM public.notification_apri(NEW.tenant_id, NEW.site_id, NULL, 'messaggio',
        CASE WHEN TG_OP = 'INSERT' THEN 'messaggio_urgente' WHEN NEW.state = 'in_attesa' THEN 'urgenza_senza_responsabile' ELSE 'urgenza_passata' END,
        CASE WHEN NEW.state = 'in_attesa' THEN 'urgente' ELSE 'importante' END, v_chiave, NULL, NULL, v_op, NULL, NULL, NULL, NULL);
    RETURN NULL;
END
$$
""",
)
NOMI_FUNZIONI = (f"{CASO}_apri", f"{CASO}_controllo", f"{CASO}_storia", f"{EVENTO}_controllo", f"{PRESENZA}_controllo", AVVISO)  # fmt: skip
TRIGGER = (
    f"CREATE TRIGGER {CASO}_apri AFTER INSERT ON chat_message FOR EACH ROW WHEN (NEW.urgent) EXECUTE FUNCTION {CASO}_apri()",
    f"CREATE TRIGGER {CASO}_controllo BEFORE INSERT OR UPDATE ON {CASO} FOR EACH ROW EXECUTE FUNCTION {CASO}_controllo()",
    f"CREATE TRIGGER {CASO}_storia AFTER INSERT OR UPDATE ON {CASO} FOR EACH ROW EXECUTE FUNCTION {CASO}_storia()",
    f"CREATE TRIGGER {EVENTO}_controllo BEFORE UPDATE ON {EVENTO} FOR EACH ROW EXECUTE FUNCTION {EVENTO}_controllo()",
    f"CREATE TRIGGER {PRESENZA}_controllo BEFORE INSERT ON {PRESENZA} FOR EACH ROW EXECUTE FUNCTION {PRESENZA}_controllo()",
    f"CREATE CONSTRAINT TRIGGER {AVVISO} AFTER INSERT OR UPDATE ON {CASO} DEFERRABLE INITIALLY DEFERRED "
    f"FOR EACH ROW EXECUTE FUNCTION {AVVISO}()",
)
PRIVILEGI = (
    "INSERT (urgent) ON chat_message",
    f"UPDATE (state, assigned_account_id, outcome, changed_by, changed_at) ON {CASO}",
    f"INSERT, UPDATE (heartbeat_at, active_at) ON {PRESENZA}",
    f"INSERT, UPDATE (unavailable) ON {DISPONIBILITA}",
)


def upgrade() -> None:
    _elenchi(CATEGORIE, CODICI)
    _tabelle()
    for sql in FUNZIONI:
        op.execute(sql)
    for nome in NOMI_FUNZIONI:
        op.execute(f"REVOKE ALL ON FUNCTION {nome}() FROM PUBLIC")
    for sql in TRIGGER:
        op.execute(sql)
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
    for privilegio in PRIVILEGI:
        op.execute(f"GRANT {privilegio} TO hcm_runtime")


def downgrade() -> None:
    op.execute(f"LOCK TABLE public.chat_message, public.{CASO} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{CASO});
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0066 rifiutato: esistono % messaggi urgenti; sono dati dell''azienda e non si cancellano. '
                    'Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute(f"DROP TRIGGER {CASO}_apri ON chat_message")
    for tabella in (EVENTO, CASO, PRESENZA, DISPONIBILITA):
        op.execute(f"DROP TABLE {tabella}")
    for nome in NOMI_FUNZIONI:
        op.execute(f"DROP FUNCTION {nome}()")
    op.execute("ALTER TABLE chat_message DROP CONSTRAINT chat_message_urgente, DROP COLUMN urgent")
    _elenchi(CATEGORIE_0064, CODICI_0064)  # senza messaggi urgenti non esistono avvisi della categoria nuova
