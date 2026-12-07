"""Conservazione dei dati: regole, blocchi e ruolo `hcm_retention` (W-SEC-008; REQ-SEC-008, CA-SEC-008-01).

HCM-04 SEC-POL-016/017 (politica centralizzata, blocchi, anonimizzazione reale), HCM-07 DAT-018 (politica di
conservazione; l'immutabilita vale per gli utenti ordinari), DAT-017 (i job rivalidano il tenant) e DAT-019
(RLS fail closed); decisioni del titolare DEC-48 (ruolo dedicato), DEC-49 (blocco solo dalla Direzione).

Tabelle (entrambe tenant-scoped: `tenant_id NOT NULL`, FK verso `tenant`, RLS abilitata e FORZATA, UNA policy
`FOR ALL` con USING e WITH CHECK sull'espressione di 0006, `UNIQUE (tenant_id, id)`):

- `retention_rule_revision`: una revisione di regola per azienda e categoria (elenco chiuso con CHECK,
  allineato a `conservazione.Categoria`), con base in codice, evento di decorrenza, azione (`cancella`,
  `anonimizza`), durata in giorni, data di efficacia e versione. APPEND-ONLY per chiunque (trigger 55000):
  una regola si sostituisce con una versione nuova, non si modifica. Il runtime ha solo SELECT: nessuna
  configurazione da hub o da API. NESSUNA regola reale: il CHECK `solo_sintetiche` ammette solo regole
  dichiarate finte (HCM-04:268, TBD-13: nessuna durata inventata); le regole validate arriveranno con una
  migrazione dopo la verifica legale.
- `legal_hold`: blocco di conservazione circoscritto a una categoria e a un riferimento di aggregato
  (`aggregate_ref`), non a tutto. Lo impone e lo toglie solo la Direzione (DEC-49: trigger sul ruolo
  dell'account). Non si cancella; l'unico cambiamento ammesso e il passaggio unico da attivo a revocato
  (`lifted_at`, `lifted_by`). Il runtime ha solo SELECT: le rotte arrivano con W-HIS-003.

Ruolo `hcm_retention` (DEC-48, "un utente speciale solo per pulire"): lo crea il provisioning, come `hcm_app`
e `hcm_maintenance` (compose, conftest), con LOGIN ma NOBYPASSRLS e senza nulla di piu; la migrazione si
rifiuta di procedere se manca o se e superutente o BYPASSRLS. Privilegi minimi:
- SELECT sulle regole e sui blocchi; SELECT (id) sull'elenco delle aziende (policy dedicata);
- `operational_history_event` e `security_alert`: SELECT e DELETE;
- `security_audit_event`: SELECT, DELETE, INSERT (le stesse colonne del runtime, per l'evento
  `retention.applicata` nella stessa transazione) e UPDATE solo delle colonne che l'anonimizzazione azzera;
- nessun TRUNCATE, nessun DDL, nessuna proprieta. Il runtime non ottiene mai questi privilegi.

Trigger di immutabilita (0012, 0015): non si modificano i file vecchi. Qui si sostituiscono i trigger BEFORE
DELETE (storico, evento, avviso) e BEFORE UPDATE (evento) con trigger che puntano a NUOVE funzioni: ammettono
l'eccezione solo se `current_user = 'hcm_retention'` e solo per la forma consentita (cancellazione di un
avviso soltanto se risolto; aggiornamento dell'evento soltanto se azzera i riferimenti, senza altro
cambiamento). Trigger AFTER DELETE per istruzione (tabella di transizione) aggiungono la forma consentita:
una rettifica si cancella solo con il suo evento originale nella stessa istruzione, e nessuna riga di storico
o di audit coperta da un legal hold attivo della stessa azienda (rifiuto 55000, rollback dell'istruzione).
TRUNCATE, UPDATE dello storico e UPDATE dell'avviso restano vietati a tutti. Limite noto: un DBA con DDL o un
superutente puo ancora aggirare i trigger.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una riga in una delle
due tabelle (verificato azienda per azienda); altrimenti riporta i trigger alle funzioni di 0012 e 0015,
toglie i privilegi di `hcm_retention`, la policy, le tabelle e le funzioni. Il ruolo resta (e del
provisioning). I dati cancellati o anonimizzati dal job non si ripristinano: solo da backup. Nessun
passo manuale sui volumi esistenti oltre al ruolo (infrastructure/compose/postgres/01_ruoli.sh).

Revision ID: 0021
Revises: 0020
"""

from __future__ import annotations

from alembic import op

revision = "0021"
down_revision = "0020"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
# Elenco chiuso delle categorie (DAT-018): lo replica `conservazione.Categoria` (un test li confronta).
CATEGORIE = "('storico_operativo', 'audit_sicurezza')"
TABELLE = ("retention_rule_revision", "legal_hold")
RIFERIMENTO = "'^[a-z][a-z0-9_.:-]{2,99}$'"
# Colonne di INSERT del runtime sull'evento di audit (0012): l'evento `retention.applicata` le usa tutte.
INSERT_EVENTO = (
    "tenant_id, actor_kind, actor_ref, attore_verificato, action_code, outcome, reason_code, object_code, "
    "target_type, target_ref, subject_account_ref, scope_site_id, correlation_id, client_kind"
)
# Colonne che l'anonimizzazione azzera (nessun hash, nessuno pseudonimo stabile: SEC-POL-017).
UPDATE_ANONIMIZZAZIONE = (
    "actor_kind, actor_ref, target_ref, subject_account_ref, scope_site_id, correlation_id"
)


def upgrade() -> None:
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_retention') THEN
                RAISE EXCEPTION 'migrazione 0021: il ruolo hcm_retention manca (provisioning, DEC-48)';
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_retention'
                       AND (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication)) THEN
                RAISE EXCEPTION 'migrazione 0021: hcm_retention con attributi speciali o BYPASSRLS';
            END IF;
        END
        $$
        """
    )
    op.execute(
        f"""
        CREATE TABLE retention_rule_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            category text NOT NULL CHECK (category IN {CATEGORIE}),
            basis_ref text NOT NULL CHECK (basis_ref ~ {RIFERIMENTO}),
            trigger_kind text NOT NULL CHECK (trigger_kind IN ('creazione_record')),
            action text NOT NULL CHECK (action IN ('cancella', 'anonimizza')),
            duration_days integer NOT NULL CHECK (duration_days BETWEEN 1 AND 36500),
            effective_from timestamptz NOT NULL,
            version integer NOT NULL CHECK (version >= 1),
            sintetica boolean NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT retention_rule_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT retention_rule_revision_versione_key UNIQUE (tenant_id, category, version),
            CONSTRAINT retention_rule_revision_solo_sintetiche
                CHECK (sintetica AND basis_ref LIKE 'finta:%'),
            CONSTRAINT retention_rule_revision_azione_ammessa
                CHECK (category <> 'storico_operativo' OR action = 'cancella')
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE legal_hold (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            category text NOT NULL CHECK (category IN {CATEGORIE}),
            aggregate_ref uuid NOT NULL,
            basis_ref text NOT NULL CHECK (basis_ref ~ {RIFERIMENTO}),
            imposed_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            authorized_by uuid NOT NULL,
            lifted_at timestamptz,
            lifted_by uuid,
            CONSTRAINT legal_hold_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT legal_hold_authorized_by_fk FOREIGN KEY (tenant_id, authorized_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT legal_hold_lifted_by_fk FOREIGN KEY (tenant_id, lifted_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT legal_hold_revoca_coerente
                CHECK ((lifted_at IS NULL) = (lifted_by IS NULL)
                       AND (lifted_at IS NULL OR lifted_at >= imposed_at))
        )
        """
    )
    op.execute(
        "CREATE INDEX legal_hold_attivi_idx ON legal_hold (tenant_id, category) WHERE lifted_at IS NULL"
    )
    for tabella in TABELLE:
        op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {tabella}_tenant ON {tabella} "
            f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
        )
        # I privilegi predefiniti di 0005 darebbero DML completo al runtime: si parte da zero.
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_runtime")
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_maintenance")
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_retention")

    # Funzioni dei trigger delle due tabelle nuove
    op.execute(
        """
        CREATE FUNCTION retention_registro_immutabile() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'conservazione: nessuna modifica, cancellazione o svuotamento (%)', TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION legal_hold_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                -- DEC-49: il blocco lo impone solo la Direzione (non delegabile)
                IF NOT EXISTS (
                    SELECT 1 FROM public.account a
                    WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.authorized_by
                      AND a.role_code = 'direzione'
                ) THEN
                    RAISE EXCEPTION 'legal hold: lo impone solo la Direzione'
                        USING ERRCODE = '23514', CONSTRAINT = 'legal_hold_solo_direzione';
                END IF;
                RETURN NEW;
            END IF;
            IF (NEW.id, NEW.tenant_id, NEW.category, NEW.aggregate_ref, NEW.basis_ref, NEW.imposed_at,
                NEW.authorized_by)
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.category, OLD.aggregate_ref, OLD.basis_ref, OLD.imposed_at,
                OLD.authorized_by)
               OR OLD.lifted_at IS NOT NULL OR NEW.lifted_at IS NULL
            THEN
                RAISE EXCEPTION 'legal hold: l''unico cambiamento ammesso e la revoca'
                    USING ERRCODE = '55000';
            END IF;
            IF NOT EXISTS (
                SELECT 1 FROM public.account a
                WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.lifted_by AND a.role_code = 'direzione'
            ) THEN
                RAISE EXCEPTION 'legal hold: lo toglie solo la Direzione'
                    USING ERRCODE = '23514', CONSTRAINT = 'legal_hold_solo_direzione';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    for tabella in TABELLE:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_delete BEFORE DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION retention_registro_immutabile()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION retention_registro_immutabile()"
        )
    op.execute(
        "CREATE TRIGGER retention_rule_revision_no_update BEFORE UPDATE ON retention_rule_revision "
        "FOR EACH ROW EXECUTE FUNCTION retention_registro_immutabile()"
    )
    op.execute(
        "CREATE TRIGGER legal_hold_invarianti BEFORE INSERT OR UPDATE ON legal_hold "
        "FOR EACH ROW EXECUTE FUNCTION legal_hold_invarianti()"
    )

    # Nuove funzioni di immutabilita con l'eccezione per hcm_retention (DEC-48); 0012 e 0015 non cambiano.
    op.execute(
        """
        CREATE FUNCTION retention_storico_cancellabile() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND current_user = 'hcm_retention' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'storico operativo: nessuna modifica, cancellazione o svuotamento (%)', TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION retention_audit_cancellabile() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND current_user = 'hcm_retention' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'registro di sicurezza: nessuna modifica, cancellazione o svuotamento (%)', TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION retention_audit_anonimizzabile() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE v_kind text := CASE OLD.actor_kind WHEN 'sistema' THEN 'sistema' ELSE 'anonimo' END;
        BEGIN
            -- Solo l anonimizzazione: i riferimenti diventano NULL (nessun hash), il resto non cambia.
            IF TG_OP = 'UPDATE' AND current_user = 'hcm_retention'
               AND NEW.actor_kind = v_kind
               AND NEW.actor_ref IS NULL AND NEW.target_ref IS NULL AND NEW.subject_account_ref IS NULL
               AND NEW.scope_site_id IS NULL AND NEW.correlation_id = 'anonimizzato'
               AND (NEW.id, NEW.tenant_id, NEW.occurred_at, NEW.attore_verificato, NEW.action_code,
                    NEW.outcome, NEW.reason_code, NEW.object_code, NEW.target_type, NEW.client_kind)
                   IS NOT DISTINCT FROM
                   (OLD.id, OLD.tenant_id, OLD.occurred_at, OLD.attore_verificato, OLD.action_code,
                    OLD.outcome, OLD.reason_code, OLD.object_code, OLD.target_type, OLD.client_kind)
            THEN
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'registro di sicurezza: nessuna modifica, cancellazione o svuotamento (%)', TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION retention_alert_cancellabile() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            -- un avviso aperto non si cancella mai: e prova di un incidente in corso
            IF TG_OP = 'DELETE' AND current_user = 'hcm_retention' AND OLD.state = 'risolto' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'registro di sicurezza: nessuna modifica, cancellazione o svuotamento (%)', TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    # La forma consentita nel database (DEC-48), per hcm_retention, a fine istruzione (transizione):
    # (a) una rettifica si cancella solo insieme al suo evento originale, nella stessa istruzione;
    # (b) nessuna riga coperta da un legal hold attivo della stessa azienda (chiude anche la corsa fra la
    # lettura dei blocchi e la DELETE). Per gli altri ruoli la cancellazione e gia rifiutata per riga.
    op.execute(
        """
        CREATE FUNCTION retention_storico_forma() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF current_user <> 'hcm_retention' THEN
                RETURN NULL;
            END IF;
            IF EXISTS (
                SELECT 1 FROM old_rows r WHERE r.corrects_event_id IS NOT NULL
                  AND NOT EXISTS (SELECT 1 FROM old_rows o
                                  WHERE o.tenant_id = r.tenant_id AND o.id = r.corrects_event_id)
            ) THEN
                RAISE EXCEPTION 'storico operativo: una rettifica si cancella solo con il suo originale'
                    USING ERRCODE = '55000';
            END IF;
            IF EXISTS (
                SELECT 1 FROM old_rows r JOIN public.legal_hold h
                  ON h.tenant_id = r.tenant_id AND h.category = 'storico_operativo'
                 AND h.aggregate_ref IN (r.aggregate_id, r.actor_account_id)
                 AND h.imposed_at <= clock_timestamp()
                 AND (h.lifted_at IS NULL OR h.lifted_at > clock_timestamp())
            ) THEN
                RAISE EXCEPTION 'storico operativo: riga coperta da un legal hold attivo'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION retention_audit_forma() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF current_user <> 'hcm_retention' THEN
                RETURN NULL;
            END IF;
            IF EXISTS (
                SELECT 1 FROM old_rows r JOIN public.legal_hold h
                  ON h.tenant_id = r.tenant_id AND h.category = 'audit_sicurezza'
                 AND h.aggregate_ref IN (r.actor_ref, r.target_ref, r.subject_account_ref)
                 AND h.imposed_at <= clock_timestamp()
                 AND (h.lifted_at IS NULL OR h.lifted_at > clock_timestamp())
            ) THEN
                RAISE EXCEPTION 'registro di sicurezza: riga coperta da un legal hold attivo'
                    USING ERRCODE = '55000';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute("DROP TRIGGER operational_history_event_no_delete ON operational_history_event")
    op.execute(
        "CREATE TRIGGER operational_history_event_no_delete BEFORE DELETE ON operational_history_event "
        "FOR EACH ROW EXECUTE FUNCTION retention_storico_cancellabile()"
    )
    op.execute("DROP TRIGGER security_audit_event_no_delete ON security_audit_event")
    op.execute(
        "CREATE TRIGGER security_audit_event_no_delete BEFORE DELETE ON security_audit_event "
        "FOR EACH ROW EXECUTE FUNCTION retention_audit_cancellabile()"
    )
    op.execute("DROP TRIGGER security_audit_event_no_update ON security_audit_event")
    op.execute(
        "CREATE TRIGGER security_audit_event_no_update BEFORE UPDATE ON security_audit_event "
        "FOR EACH ROW EXECUTE FUNCTION retention_audit_anonimizzabile()"
    )
    op.execute("DROP TRIGGER security_alert_no_delete ON security_alert")
    op.execute(
        "CREATE TRIGGER security_alert_no_delete BEFORE DELETE ON security_alert "
        "FOR EACH ROW EXECUTE FUNCTION retention_alert_cancellabile()"
    )

    op.execute(
        "CREATE TRIGGER operational_history_event_forma AFTER DELETE ON operational_history_event "
        "REFERENCING OLD TABLE AS old_rows FOR EACH STATEMENT EXECUTE FUNCTION retention_storico_forma()"
    )
    op.execute(
        "CREATE TRIGGER security_audit_event_forma AFTER DELETE ON security_audit_event "
        "REFERENCING OLD TABLE AS old_rows FOR EACH STATEMENT EXECUTE FUNCTION retention_audit_forma()"
    )

    # Privilegi minimi di hcm_retention (DEC-48)
    op.execute("GRANT USAGE ON SCHEMA public TO hcm_retention")
    op.execute("GRANT SELECT (id) ON tenant TO hcm_retention")
    op.execute("CREATE POLICY tenant_elenco_retention ON tenant FOR SELECT TO hcm_retention USING (true)")
    op.execute("GRANT SELECT, DELETE ON operational_history_event, security_alert TO hcm_retention")
    op.execute("GRANT SELECT, DELETE ON security_audit_event TO hcm_retention")
    op.execute(f"GRANT INSERT ({INSERT_EVENTO}) ON security_audit_event TO hcm_retention")
    op.execute(f"GRANT UPDATE ({UPDATE_ANONIMIZZAZIONE}) ON security_audit_event TO hcm_retention")


def downgrade() -> None:
    # Fail closed: regole e blocchi sono prova e non si perdono in migrazione. Con FORCE RLS anche il
    # proprietario vede solo l'azienda del contesto: si esamina ogni azienda (come 0013 e 0015).
    for tabella in TABELLE:
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_n bigint; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                SELECT (SELECT count(*) FROM public.retention_rule_revision)
                     + (SELECT count(*) FROM public.legal_hold) INTO v_n;
                v_tot := v_tot + v_n;
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0021 rifiutato: esistono % righe di regole o blocchi di '
                    'conservazione; sono prova e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute(
        "REVOKE ALL ON security_audit_event, security_alert, operational_history_event FROM hcm_retention"
    )
    op.execute("REVOKE ALL ON retention_rule_revision, legal_hold FROM hcm_retention")
    op.execute("REVOKE ALL ON tenant FROM hcm_retention")
    op.execute("DROP POLICY tenant_elenco_retention ON tenant")
    op.execute("REVOKE USAGE ON SCHEMA public FROM hcm_retention")

    op.execute("DROP TRIGGER operational_history_event_no_delete ON operational_history_event")
    op.execute(
        "CREATE TRIGGER operational_history_event_no_delete BEFORE DELETE ON operational_history_event "
        "FOR EACH ROW EXECUTE FUNCTION storico_operativo_immutabile()"
    )
    op.execute("DROP TRIGGER security_audit_event_no_delete ON security_audit_event")
    op.execute(
        "CREATE TRIGGER security_audit_event_no_delete BEFORE DELETE ON security_audit_event "
        "FOR EACH ROW EXECUTE FUNCTION security_registro_immutabile()"
    )
    op.execute("DROP TRIGGER security_audit_event_no_update ON security_audit_event")
    op.execute(
        "CREATE TRIGGER security_audit_event_no_update BEFORE UPDATE ON security_audit_event "
        "FOR EACH ROW EXECUTE FUNCTION security_registro_immutabile()"
    )
    op.execute("DROP TRIGGER security_alert_no_delete ON security_alert")
    op.execute(
        "CREATE TRIGGER security_alert_no_delete BEFORE DELETE ON security_alert "
        "FOR EACH ROW EXECUTE FUNCTION security_registro_immutabile()"
    )
    op.execute("DROP TRIGGER operational_history_event_forma ON operational_history_event")
    op.execute("DROP TRIGGER security_audit_event_forma ON security_audit_event")
    for funzione in (
        "retention_storico_forma",
        "retention_audit_forma",
        "retention_storico_cancellabile",
        "retention_audit_cancellabile",
        "retention_audit_anonimizzabile",
        "retention_alert_cancellabile",
    ):
        op.execute(f"DROP FUNCTION {funzione}()")

    op.execute("DROP TABLE legal_hold")  # elimina anche trigger, indici e policy
    op.execute("DROP TABLE retention_rule_revision")
    op.execute("DROP FUNCTION legal_hold_invarianti()")
    op.execute("DROP FUNCTION retention_registro_immutabile()")
