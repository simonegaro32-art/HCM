"""Registro di sicurezza su database e alert (W-SEC-009; REQ-SEC-009, CA-SEC-009-01).

HCM-04 SEC-POL-020 (audit protetto, nessuna modifica o cancellazione libera, mai un archivio condiviso fra
aziende) e SEC-POL-021 (alert deterministici, duplicati raggruppati); HCM-07 DAT-019 (RLS fail closed) e
DAT-003 (FK composte); HCM-10 INF-023.

Tabelle (entrambe tenant-scoped: `tenant_id NOT NULL`, FK verso `tenant`, RLS abilitata e FORZATA, UNA policy
`FOR ALL` con USING e WITH CHECK sull'espressione di 0006, `UNIQUE (tenant_id, id)`):

- `security_audit_event`: un evento di sicurezza. Solo codici (CHECK sulla forma), UUID opachi e l'ora presa
  dal server (`occurred_at` non si fornisce: il runtime non ha il privilegio di INSERT su quella colonna).
  Nessun testo libero, nessuno username, nessun IP o User-Agent (solo `client_kind`). Nessuna FK sui
  riferimenti opachi (`actor_ref`, `target_ref`, `subject_account_ref`, `scope_site_id`): una negazione deve
  poter registrare anche un riferimento inesistente (id scelto dal client) senza perdere l'evento.
  Gli eventi non attribuibili (login con codice azienda ignoto o disattivato) stanno sotto l'azienda
  segnaposto di 0010, che nessuna Direzione puo leggere (nessun contesto reale coincide col suo id).
- `security_alert`: un avviso deterministico. indice unico PARZIALE su `(tenant_id, rule_code,
  dedup_key) WHERE state = 'aperto'` raggruppa i duplicati (contatore `occurrences`); un avviso risolto non
  silenzia il gruppo: il prossimo evento della stessa ora ne apre uno nuovo.
  FK composta `(tenant_id, event_ref)` verso l'evento che l'ha generato.

Immutabilita (SEC-POL-020: nessuna modifica diretta ne cancellazione libera):
- il runtime ha solo SELECT e INSERT (a colonne) sull'evento; nessun UPDATE, DELETE, TRUNCATE;
- sull'avviso il runtime ha SELECT, INSERT e UPDATE a colonne, ma il trigger `security_alert_invarianti`
  ammette solo l'incremento di una occorrenza su un avviso aperto e il passaggio unico aperto -> risolto; mai
  DELETE ne TRUNCATE;
- il ruolo di manutenzione non ha alcun privilegio;
- trigger BEFORE UPDATE/DELETE per riga e BEFORE TRUNCATE per istruzione, per chiunque, il proprietario
  compreso: i privilegi predefiniti di 0005 darebbero altrimenti UPDATE e DELETE al runtime e il proprietario
  non ha limiti di privilegio. Limite noto: un DBA con DDL (ALTER TABLE ... DISABLE TRIGGER) o superutente
  puo aggirarli; una catena di hash contro la manomissione del DBA non e prevista in M03.

Rollback: `downgrade` elimina le due tabelle, le funzioni dei trigger e i dati contenuti: il registro e
l'evidenza di sicurezza, quindi va eseguito solo su ambienti di prova o dopo un'esportazione autorizzata.
Nessuna tabella precedente e toccata. Nessun passo manuale sui volumi esistenti.

Revision ID: 0012
Revises: 0011
"""

from __future__ import annotations

from alembic import op

revision = "0012"
down_revision = "0011"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
REGOLE = (
    "('tenant_diverso', 'negazione_critica', 'permessi_modificati', "
    "'accessi_negati_ripetuti', 'login_falliti_ripetuti')"
)
RISOLUZIONI = "('verificato_nessuna_azione', 'misura_adottata', 'falso_positivo')"
# Colonne che il runtime puo fornire in INSERT: id e ora li assegna il database.
INSERT_EVENTO = (
    "tenant_id, actor_kind, actor_ref, attore_verificato, action_code, outcome, reason_code, object_code, "
    "target_type, target_ref, subject_account_ref, scope_site_id, correlation_id, client_kind"
)
INSERT_AVVISO = "tenant_id, rule_code, severity, dedup_key, subject_ref, scope_site_id, event_ref"
UPDATE_AVVISO = "occurrences, last_seen_at, state, resolved_at, resolved_by, resolution_code"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE security_audit_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            actor_kind text NOT NULL CHECK (actor_kind IN ('account', 'anonimo', 'sistema')),
            actor_ref uuid,
            attore_verificato boolean NOT NULL,
            action_code text NOT NULL CHECK (action_code ~ '^[a-z][a-z0-9_.]{2,63}$'),
            outcome text NOT NULL CHECK (outcome IN ('consentito', 'negato')),
            reason_code text CHECK (reason_code ~ '^[a-z][a-z0-9_]{2,63}$'),
            object_code text CHECK (object_code ~ '^[a-z][a-z0-9_.:]{2,99}$'),
            target_type text CHECK (target_type ~ '^[a-z][a-z_]{2,39}$'),
            target_ref uuid,
            subject_account_ref uuid,
            scope_site_id uuid,
            correlation_id text NOT NULL CHECK (correlation_id ~ '^[A-Za-z0-9-]{8,64}$'),
            client_kind text CHECK (client_kind IN ('web', 'android')),
            CONSTRAINT security_audit_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT security_audit_event_attore_coerente
                CHECK ((actor_kind = 'account') = (actor_ref IS NOT NULL)),
            CONSTRAINT security_audit_event_motivo_negazione
                CHECK (outcome = 'consentito' OR reason_code IS NOT NULL),
            CONSTRAINT security_audit_event_tipo_bersaglio
                CHECK (target_ref IS NULL OR target_type IS NOT NULL)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE security_alert (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            rule_code text NOT NULL CHECK (rule_code IN {REGOLE}),
            severity text NOT NULL CHECK (severity IN ('informativa', 'media', 'alta')),
            state text NOT NULL DEFAULT 'aperto' CHECK (state IN ('aperto', 'risolto')),
            detected_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            last_seen_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            occurrences integer NOT NULL DEFAULT 1 CHECK (occurrences >= 1),
            dedup_key text NOT NULL CHECK (dedup_key ~ '^[a-z0-9:_-]{{3,100}}$'),
            subject_ref uuid,
            scope_site_id uuid,
            event_ref uuid NOT NULL,
            resolved_at timestamptz,
            resolved_by uuid,
            resolution_code text CHECK (resolution_code IN {RISOLUZIONI}),
            CONSTRAINT security_alert_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT security_alert_event_fk FOREIGN KEY (tenant_id, event_ref)
                REFERENCES security_audit_event (tenant_id, id),
            CONSTRAINT security_alert_resolved_by_fk FOREIGN KEY (tenant_id, resolved_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT security_alert_stato_coerente CHECK (
                (state = 'aperto' AND resolved_at IS NULL AND resolved_by IS NULL AND resolution_code IS NULL)
                OR (state = 'risolto' AND resolved_at IS NOT NULL AND resolved_by IS NOT NULL
                    AND resolution_code IS NOT NULL)
            )
        )
        """
    )
    for tabella in ("security_audit_event", "security_alert"):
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
    op.execute(f"GRANT INSERT ({INSERT_EVENTO}) ON security_audit_event TO hcm_runtime")
    op.execute(f"GRANT INSERT ({INSERT_AVVISO}) ON security_alert TO hcm_runtime")
    op.execute(f"GRANT UPDATE ({UPDATE_AVVISO}) ON security_alert TO hcm_runtime")

    op.execute(
        "CREATE INDEX security_audit_event_periodo_idx ON security_audit_event "
        "(tenant_id, occurred_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX security_audit_event_attore_idx ON security_audit_event "
        "(tenant_id, actor_ref, action_code, occurred_at) WHERE actor_ref IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX security_audit_event_soggetto_idx ON security_audit_event "
        "(tenant_id, subject_account_ref, action_code, occurred_at) WHERE subject_account_ref IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX security_audit_event_limitati_idx ON security_audit_event "
        "(tenant_id, action_code, occurred_at) WHERE reason_code = 'troppi_tentativi'"
    )
    op.execute(
        "CREATE UNIQUE INDEX security_alert_dedup_aperto ON security_alert "
        "(tenant_id, rule_code, dedup_key) WHERE state = 'aperto'"
    )
    op.execute(
        "CREATE INDEX security_alert_stato_idx ON security_alert "
        "(tenant_id, state, detected_at DESC, id DESC)"
    )

    op.execute(
        """
        CREATE FUNCTION security_registro_immutabile() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'registro di sicurezza: nessuna modifica, cancellazione o svuotamento (%)', TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION security_alert_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (NEW.id, NEW.tenant_id, NEW.rule_code, NEW.severity, NEW.detected_at, NEW.dedup_key,
                NEW.subject_ref, NEW.scope_site_id, NEW.event_ref)
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.rule_code, OLD.severity, OLD.detected_at, OLD.dedup_key,
                OLD.subject_ref, OLD.scope_site_id, OLD.event_ref)
            THEN
                RAISE EXCEPTION 'security_alert: identita e regola non cambiano' USING ERRCODE = '55000';
            END IF;
            IF OLD.state = 'risolto' THEN
                RAISE EXCEPTION 'security_alert: un avviso risolto non cambia' USING ERRCODE = '55000';
            END IF;
            IF NEW.state = 'aperto' THEN
                -- solo una occorrenza in piu, mai all'indietro nel tempo, nessun dato di risoluzione
                IF NEW.occurrences <> OLD.occurrences + 1 OR NEW.last_seen_at < OLD.last_seen_at
                   OR NEW.resolved_at IS NOT NULL OR NEW.resolved_by IS NOT NULL
                   OR NEW.resolution_code IS NOT NULL
                THEN
                    RAISE EXCEPTION 'security_alert: un avviso aperto ammette solo un''occorrenza in piu'
                        USING ERRCODE = '55000';
                END IF;
            ELSE
                -- passaggio unico aperto -> risolto: contatori e ultima occorrenza restano quelli letti
                IF NEW.occurrences <> OLD.occurrences OR NEW.last_seen_at <> OLD.last_seen_at THEN
                    RAISE EXCEPTION 'security_alert: la risoluzione non cambia le occorrenze'
                        USING ERRCODE = '55000';
                END IF;
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    for tabella in ("security_audit_event", "security_alert"):
        op.execute(
            f"CREATE TRIGGER {tabella}_no_delete BEFORE DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION security_registro_immutabile()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION security_registro_immutabile()"
        )
    op.execute(
        "CREATE TRIGGER security_audit_event_no_update BEFORE UPDATE ON security_audit_event "
        "FOR EACH ROW EXECUTE FUNCTION security_registro_immutabile()"
    )
    op.execute(
        "CREATE TRIGGER security_alert_invarianti BEFORE UPDATE ON security_alert "
        "FOR EACH ROW EXECUTE FUNCTION security_alert_invarianti()"
    )


def downgrade() -> None:
    op.execute("DROP TABLE security_alert")  # elimina anche trigger e indici
    op.execute("DROP TABLE security_audit_event")
    op.execute("DROP FUNCTION security_alert_invarianti()")
    op.execute("DROP FUNCTION security_registro_immutabile()")
