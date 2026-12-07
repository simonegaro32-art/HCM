"""Strumenti GDPR delegabili: anteprima monouso e delega dell'Amministrativo nel database (W-SEC-011).

REQ-SEC-011, CA-SEC-011-01; HCM-04 SEC-POL-019 (interventi separati e autorizzati), PER-061/062/063,
BR-AUT-003; HCM-08 API-024; DEC-48 (nessuna funzione SECURITY DEFINER), DEC-51 (l'Amministrativo con delega
privacy non agisce mai sul proprio account ne su account della Direzione).

Tabella `privacy_action_preview` (tenant-scoped: `tenant_id` con FK, RLS abilitata e FORZATA, UNA policy con
USING e WITH CHECK, `UNIQUE (tenant_id, id)`, FK composte verso `account` per attore e bersaglio): l'anteprima
di un'azione privacy (`anonimizza`, `limita`), legata ad attore, azienda e bersaglio, con il motivo (elenco
chiuso), la versione del bersaglio vista e la scadenza. NESSUN dato personale: solo UUID e codici. Monouso:
`consumed_at` passa da NULL all'istante della transazione, una volta sola e solo prima della scadenza
(`expires_at > transaction_timestamp()`, trigger: vale anche aggirando l'applicazione). Il runtime ha SELECT,
INSERT (non `created_at`: vale il default `clock_timestamp()`) e UPDATE della sola colonna `consumed_at`;
nessun DELETE (le anteprime scadute restano: pulizia M12,
residuo dichiarato).

Funzione `privacy_delega_valida(...)` (INVOKER, nessun SECURITY DEFINER): vera solo se l'attore e un
Amministrativo attivo, il bersaglio non e della Direzione, ogni sede attiva del bersaglio ha una delega `gdpr`
attiva dell'attore e fa parte del suo ambito, nessun deny sulla chiave (`gdpr.cancellazione` per
l'anonimizzazione, `gdpr.rettifica_limitazione` per la limitazione), e nella STESSA transazione e stata
consumata l'anteprima dell'attore per quel bersaglio e quell'azione.

`account_privacy_invarianti()`: sostituisce la funzione di 0023 (che resta nel suo file) ammettendo, oltre
alla Direzione attiva, il delegato che soddisfa `privacy_delega_valida`. Restano invariati (stesso HINT) il
rifiuto per l'Amministrativo senza delega, l'Operatore, la Direzione sospesa, l'attore assente, e i controlli
`auto_gestione` e `blocco_legale_attivo`, che valgono per tutti.

Rollback (fail closed): `downgrade` si rifiuta (55000, nessuna modifica) se esiste una qualunque anteprima:
e la prova dell'autorizzazione di un'azione gia eseguita e non si perde. Senza righe riporta la funzione
`account_privacy_invarianti` a quella di 0023 e toglie funzione, trigger, privilegi, tabella e vincoli.

Revision ID: 0024
Revises: 0023
"""

from __future__ import annotations

from alembic import op

# ruff: noqa: S608 (SQL composto solo da nomi costanti del codice, mai input)

revision = "0024"
down_revision = "0023"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLA = "privacy_action_preview"
MOTIVI = ("richiesta_interessato", "obbligo_legale", "fine_rapporto", "decisione_titolare")

FUNZIONE_0023 = """
        CREATE OR REPLACE FUNCTION account_privacy_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        DECLARE v_runtime boolean := pg_has_role(current_user, 'hcm_runtime', 'member');
        BEGIN
            IF OLD.privacy_state = 'anonimizzato' AND (
                NEW.privacy_state <> 'anonimizzato'
                OR (NEW.username_normalized, NEW.display_name, NEW.status)
                   IS DISTINCT FROM (OLD.username_normalized, OLD.display_name, OLD.status)
                OR (NEW.verified_email IS NOT NULL AND NEW.verified_email IS DISTINCT FROM OLD.verified_email)
                OR (NEW.email_verified_at IS NOT NULL
                    AND NEW.email_verified_at IS DISTINCT FROM OLD.email_verified_at)
            ) THEN
                RAISE EXCEPTION 'account: l''anonimizzazione e terminale' USING ERRCODE = '23514';
            END IF;
            IF OLD.privacy_state = 'limitato' AND NEW.privacy_state = 'normale' THEN
                RAISE EXCEPTION 'account: la limitazione non torna a normale' USING ERRCODE = '23514';
            END IF;
            IF current_user = 'hcm_retention' AND (
                OLD.privacy_state <> 'anonimizzato'
                OR NEW.verified_email IS NOT NULL OR NEW.email_verified_at IS NOT NULL
                OR (to_jsonb(NEW) - 'verified_email' - 'email_verified_at')
                   IS DISTINCT FROM (to_jsonb(OLD) - 'verified_email' - 'email_verified_at')
            ) THEN
                RAISE EXCEPTION 'conservazione: solo l''azzeramento dell''email di un account anonimizzato'
                    USING ERRCODE = '55000';
            END IF;
            IF v_runtime AND NEW.privacy_state IS DISTINCT FROM OLD.privacy_state THEN
                IF NOT EXISTS (
                    SELECT 1 FROM public.account d WHERE d.tenant_id = NEW.tenant_id AND d.id = NEW.updated_by
                      AND d.role_code = 'direzione' AND d.status = 'attivo'
                ) THEN
                    RAISE EXCEPTION 'privacy: solo la Direzione attiva' USING ERRCODE = '23514',
                        HINT = 'attore_non_direzione';
                END IF;
                IF NEW.updated_by = NEW.id THEN
                    RAISE EXCEPTION 'privacy: mai sul proprio account' USING ERRCODE = '23514',
                        HINT = 'auto_gestione';
                END IF;
                IF NEW.privacy_state = 'anonimizzato' AND EXISTS (
                    SELECT 1 FROM public.legal_hold h WHERE h.tenant_id = NEW.tenant_id
                      AND h.aggregate_ref = NEW.id AND h.lifted_at IS NULL
                ) THEN
                    RAISE EXCEPTION 'privacy: blocco legale attivo sull''account' USING ERRCODE = '23514',
                        HINT = 'blocco_legale_attivo';
                END IF;
            END IF;
            RETURN NEW;
        END
        $$
"""

FUNZIONE_0024 = """
        CREATE OR REPLACE FUNCTION account_privacy_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        DECLARE v_runtime boolean := pg_has_role(current_user, 'hcm_runtime', 'member');
        BEGIN
            IF OLD.privacy_state = 'anonimizzato' AND (
                NEW.privacy_state <> 'anonimizzato'
                OR (NEW.username_normalized, NEW.display_name, NEW.status)
                   IS DISTINCT FROM (OLD.username_normalized, OLD.display_name, OLD.status)
                OR (NEW.verified_email IS NOT NULL AND NEW.verified_email IS DISTINCT FROM OLD.verified_email)
                OR (NEW.email_verified_at IS NOT NULL
                    AND NEW.email_verified_at IS DISTINCT FROM OLD.email_verified_at)
            ) THEN
                RAISE EXCEPTION 'account: l''anonimizzazione e terminale' USING ERRCODE = '23514';
            END IF;
            IF OLD.privacy_state = 'limitato' AND NEW.privacy_state = 'normale' THEN
                RAISE EXCEPTION 'account: la limitazione non torna a normale' USING ERRCODE = '23514';
            END IF;
            IF current_user = 'hcm_retention' AND (
                OLD.privacy_state <> 'anonimizzato'
                OR NEW.verified_email IS NOT NULL OR NEW.email_verified_at IS NOT NULL
                OR (to_jsonb(NEW) - 'verified_email' - 'email_verified_at')
                   IS DISTINCT FROM (to_jsonb(OLD) - 'verified_email' - 'email_verified_at')
            ) THEN
                RAISE EXCEPTION 'conservazione: solo l''azzeramento dell''email di un account anonimizzato'
                    USING ERRCODE = '55000';
            END IF;
            IF v_runtime AND NEW.privacy_state IS DISTINCT FROM OLD.privacy_state THEN
                IF NOT EXISTS (
                    SELECT 1 FROM public.account d WHERE d.tenant_id = NEW.tenant_id AND d.id = NEW.updated_by
                      AND d.role_code = 'direzione' AND d.status = 'attivo'
                ) AND NOT public.privacy_delega_valida(
                    NEW.tenant_id, NEW.updated_by, NEW.id, NEW.role_code, NEW.privacy_state
                ) THEN
                    RAISE EXCEPTION 'privacy: solo la Direzione attiva o un delegato con anteprima confermata'
                        USING ERRCODE = '23514', HINT = 'attore_non_direzione';
                END IF;
                IF NEW.updated_by = NEW.id THEN
                    RAISE EXCEPTION 'privacy: mai sul proprio account' USING ERRCODE = '23514',
                        HINT = 'auto_gestione';
                END IF;
                IF NEW.privacy_state = 'anonimizzato' AND EXISTS (
                    SELECT 1 FROM public.legal_hold h WHERE h.tenant_id = NEW.tenant_id
                      AND h.aggregate_ref = NEW.id AND h.lifted_at IS NULL
                ) THEN
                    RAISE EXCEPTION 'privacy: blocco legale attivo sull''account' USING ERRCODE = '23514',
                        HINT = 'blocco_legale_attivo';
                END IF;
            END IF;
            RETURN NEW;
        END
        $$
"""

DELEGA_VALIDA = """
CREATE FUNCTION privacy_delega_valida(
    p_tenant uuid, p_attore uuid, p_bersaglio uuid, p_ruolo_bersaglio text, p_stato text
) RETURNS boolean LANGUAGE sql STABLE
SET search_path = public, pg_temp AS $$
    SELECT p_ruolo_bersaglio <> 'direzione'
      AND EXISTS (
        SELECT 1 FROM public.account d WHERE d.tenant_id = p_tenant AND d.id = p_attore
          AND d.role_code = 'amministrativo' AND d.status = 'attivo')
      AND EXISTS (
        SELECT 1 FROM public.account_site_scope t WHERE t.tenant_id = p_tenant AND t.account_id = p_bersaglio
          AND t.revoked_at IS NULL)
      AND NOT EXISTS (
        SELECT 1 FROM public.account_site_scope t WHERE t.tenant_id = p_tenant AND t.account_id = p_bersaglio
          AND t.revoked_at IS NULL
          AND (
            NOT EXISTS (SELECT 1 FROM public.delegation g WHERE g.tenant_id = p_tenant
                AND g.account_id = p_attore AND g.kind = 'gdpr' AND g.site_id = t.site_id
                AND g.revoked_at IS NULL)
            OR NOT EXISTS (SELECT 1 FROM public.account_site_scope m WHERE m.tenant_id = p_tenant
                AND m.account_id = p_attore AND m.site_id = t.site_id AND m.revoked_at IS NULL)
            OR EXISTS (SELECT 1 FROM public.permission_exception x WHERE x.tenant_id = p_tenant
                AND x.account_id = p_attore AND x.revoked_at IS NULL AND x.effect = 'deny'
                AND x.permission_key = CASE WHEN p_stato = 'anonimizzato' THEN 'gdpr.cancellazione'
                                            ELSE 'gdpr.rettifica_limitazione' END
                AND (x.scope_site_id IS NULL OR x.scope_site_id = t.site_id))))
      AND EXISTS (
        SELECT 1 FROM public.privacy_action_preview p WHERE p.tenant_id = p_tenant AND p.actor_id = p_attore
          AND p.target_id = p_bersaglio AND p.consumed_at = transaction_timestamp()
          AND p.action = CASE WHEN p_stato = 'anonimizzato' THEN 'anonimizza' ELSE 'limita' END)
$$
"""


def upgrade() -> None:
    motivi = ", ".join(f"'{m}'" for m in MOTIVI)
    op.execute(
        f"""
        CREATE TABLE {TABELLA} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            actor_id uuid NOT NULL,
            target_id uuid NOT NULL,
            action text NOT NULL CHECK (action IN ('anonimizza', 'limita')),
            reason_code text NOT NULL CHECK (reason_code IN ({motivi})),
            target_version integer NOT NULL CHECK (target_version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            expires_at timestamptz NOT NULL,
            consumed_at timestamptz,
            CONSTRAINT {TABELLA}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {TABELLA}_scadenza CHECK (expires_at > created_at),
            CONSTRAINT {TABELLA}_actor_fk FOREIGN KEY (tenant_id, actor_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT {TABELLA}_target_fk FOREIGN KEY (tenant_id, target_id)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(f"CREATE INDEX {TABELLA}_attore_idx ON {TABELLA} (tenant_id, actor_id, created_at)")
    op.execute(f"ALTER TABLE {TABELLA} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABELLA} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {TABELLA}_tenant ON {TABELLA} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    # I privilegi predefiniti di 0005 darebbero DML completo al runtime: si parte da zero.
    op.execute(f"REVOKE ALL ON {TABELLA} FROM hcm_runtime")
    op.execute(f"REVOKE ALL ON {TABELLA} FROM hcm_maintenance")
    op.execute(f"GRANT SELECT ON {TABELLA} TO hcm_runtime")
    op.execute(
        f"GRANT INSERT (tenant_id, actor_id, target_id, action, reason_code, target_version, "
        f"expires_at) ON {TABELLA} TO hcm_runtime"
    )
    op.execute(f"GRANT UPDATE (consumed_at) ON {TABELLA} TO hcm_runtime")
    op.execute(
        f"""
        CREATE FUNCTION {TABELLA}_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF OLD.consumed_at IS NOT NULL
               OR NEW.consumed_at IS DISTINCT FROM transaction_timestamp()
               OR NEW.expires_at <= transaction_timestamp()
               OR (to_jsonb(NEW) - 'consumed_at') IS DISTINCT FROM (to_jsonb(OLD) - 'consumed_at')
            THEN
                RAISE EXCEPTION 'anteprima: monouso, nessun altro cambiamento' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_invarianti BEFORE UPDATE ON {TABELLA} "
        f"FOR EACH ROW EXECUTE FUNCTION {TABELLA}_invarianti()"
    )
    op.execute(DELEGA_VALIDA)
    op.execute(FUNZIONE_0024.replace("CREATE FUNCTION", "CREATE OR REPLACE FUNCTION", 1))


def downgrade() -> None:
    # Fail closed (come 0021 e 0023): con FORCE RLS anche il proprietario vede solo l'azienda del contesto.
    op.execute(f"LOCK TABLE public.{TABELLA} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0; v_n bigint;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                SELECT count(*) INTO v_n FROM public.{TABELLA};
                v_tot := v_tot + v_n;
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0024 rifiutato: esistono % anteprime di azioni privacy; sono '
                    'prova dell''autorizzazione e non si perdono. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute(FUNZIONE_0023)
    op.execute("DROP FUNCTION privacy_delega_valida(uuid, uuid, uuid, text, text)")
    op.execute(f"DROP TABLE {TABELLA}")  # elimina anche trigger, vincoli e policy
    op.execute(f"DROP FUNCTION {TABELLA}_invarianti()")
