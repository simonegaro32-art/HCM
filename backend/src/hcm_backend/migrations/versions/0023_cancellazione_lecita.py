"""Cancellazione lecita dell'account: anonimizzazione, limitazione e marcatori di riconciliazione (W-HIS-002).

REQ-HIS-002, CA-HIS-002-01; HCM-04 SEC-POL-016/017/019, PER-062/063, SV-22/23/29; HCM-07 DAT-017/018/019;
HCM-10 INF-027; DEC-48 (ruolo dedicato `hcm_retention`, nessuna funzione SECURITY DEFINER per cancellare);
DEC-50 (anonimizzazione vera: username, email e nome irreversibili, nessun hash, nessuno pseudonimo stabile;
resta il riferimento opaco usato da audit e storico).

NESSUNA funzione SECURITY DEFINER e nessuna funzione di cancellazione: le operazioni le fanno il runtime
(parte sincrona, con privilegi di colonna minimi) e `hcm_retention` (parte asincrona), vincolati da trigger.

Colonne di `account`:
- `privacy_state` (`normale`, `limitato`, `anonimizzato`) e `privacy_changed_at`. CHECK: un account
  `limitato` e sospeso o disattivato (non torna attivo per la rotta di riattivazione); un account
  `anonimizzato` e disattivato, con il nome costante `Account anonimizzato` e uno username
  `anon-<32 esadecimali casuali>` (l'email la azzera `hcm_retention`, vedi sotto).
  Trigger `account_privacy_invarianti`: l'anonimizzazione e terminale,
  la limitazione non torna a `normale` (la revoca della limitazione NON e implementata: residuo
  dichiarato). Per il runtime il trigger verifica anche, nel database: attore Direzione attiva della stessa
  azienda (`updated_by`), non l'account stesso, e per l'anonimizzazione nessun legal hold attivo
  sull'account (rifiuto 23514 con HINT `attore_non_direzione`, `auto_gestione`, `blocco_legale_attivo`).
- Privilegi nuovi al runtime: UPDATE di colonna su `privacy_state` e `privacy_changed_at` (nessun altro) e
  INSERT sul marcatore. Nessun privilegio su credenziali, secondo fattore, sfide ed email (il runtime non
  scrive le colonne dell'email: resta la funzione `auth_email_imposta` di 0013).

Parte asincrona (`hcm_retention`, DEC-48; `conservazione.completa_anonimizzazioni`): cancella credenziali,
secondo fattore e sfide, azzera `reason_note` degli eventi di stato e l'email dell'account, SOLO di un
account `anonimizzato`. Privilegi: SELECT di colonna (solo `tenant_id`, `account_id`; mai hash o segreti) e
DELETE sulle tre tabelle; su `account` SELECT di `tenant_id`, `id`, `privacy_state`, `email_verified_at`
(mai il valore dell'email: CHECK di 0013) e UPDATE di `verified_email` ed `email_verified_at`; sugli eventi di
stato SELECT di `tenant_id`, `account_id` (mai la nota) e UPDATE di `reason_note` (il trigger salta le note
gia NULL). Trigger nuovi
(`current_user = 'hcm_retention'` e `privacy_state = 'anonimizzato'` dell'account della riga; altrimenti
55000): DELETE su `credential`, `totp_credential`, `auth_challenge`; UPDATE su `account_status_event` (solo
`reason_note` verso NULL) e su `account` (solo le due colonne dell'email verso NULL). Finche il passo non
gira le credenziali restano ma sono inutilizzabili: account disattivato, `auth_revision` aumentata, username
e nome gia sostituiti (l'email non puo accedere: l'account non e attivo).

Tabella `deletion_reconciliation_marker` (tenant-scoped: `tenant_id` con FK, RLS abilitata e FORZATA, UNA
policy con USING e WITH CHECK, `UNIQUE (tenant_id, id)`, FK composta verso `account`): SOLO l'id opaco
dell'account, l'azione (`limita`, `anonimizza`) e l'istante. Nessun dato vecchio, nessun hash. Serve a
riapplicare l'operazione dopo un ripristino da backup (SV-29, INF-027 passo 4: un dato cancellato non deve
ricomparire). Append-only per chiunque (trigger 55000, funzione di 0021); il runtime ha SELECT e INSERT, e
un trigger rifiuta un marcatore che non corrisponda allo stato privacy dell'account.

`session_invarianti_privacy()`: sostituisce nel trigger `session_invarianti` la funzione di 0011 (che
resta); ammette in piu il solo azzeramento di `device_label` (testo libero dell'utente), anche su una sessione
revocata, e SOLO se l'account della sessione e `anonimizzato` (l'ordine nella transazione: prima lo stato
dell'account, poi le sessioni). Ogni altro campo resta immutabile.

Limiti noti: un blocco imposto mentre l'anonimizzazione e in corso (READ COMMITTED) non e visto da essa,
come per la cancellazione del job (W-HIS-003). Il proprietario o un DBA con DDL aggira i trigger.

Rollback (fail closed): `downgrade` si rifiuta (55000, nessuna modifica) se esiste un marcatore o un
account non `normale`: ripristinerebbe come riattivabile un account limitato e perderebbe la memoria che
impedisce a un dato cancellato di riapparire. Senza righe riporta il trigger delle sessioni alla funzione di
0011 e toglie trigger, funzioni, privilegi, tabella, vincoli e colonne.

Revision ID: 0023
Revises: 0022
"""

from __future__ import annotations

from alembic import op

# ruff: noqa: S608 (SQL composto solo da nomi costanti del codice, mai input)

revision = "0023"
down_revision = "0022"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLA = "deletion_reconciliation_marker"
NOME_ANONIMO = "Account anonimizzato"
# tabelle da cui hcm_retention cancella le righe di un account anonimizzato
TABELLE_RETENTION = ("credential", "totp_credential", "auth_challenge")


def upgrade() -> None:
    op.execute(
        "ALTER TABLE account ADD COLUMN privacy_state text NOT NULL DEFAULT 'normale' "
        "CONSTRAINT account_privacy_state_check "
        "CHECK (privacy_state IN ('normale', 'limitato', 'anonimizzato')), "
        "ADD COLUMN privacy_changed_at timestamptz"
    )
    op.execute(
        "ALTER TABLE account "
        "ADD CONSTRAINT account_privacy_data_coerente "
        "CHECK ((privacy_state = 'normale') = (privacy_changed_at IS NULL)), "
        "ADD CONSTRAINT account_limitato_non_attivo "
        "CHECK (privacy_state <> 'limitato' OR status IN ('sospeso', 'disattivato')), "
        "ADD CONSTRAINT account_anonimizzato_forma CHECK (privacy_state <> 'anonimizzato' OR ("
        "status = 'disattivato' "
        f"AND display_name = '{NOME_ANONIMO}' AND username_normalized ~ '^anon-[0-9a-f]{{32}}$'))"
    )
    op.execute(
        """
        CREATE FUNCTION account_privacy_invarianti() RETURNS trigger LANGUAGE plpgsql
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
    )
    op.execute(
        "CREATE TRIGGER account_privacy_invarianti BEFORE UPDATE ON account "
        "FOR EACH ROW EXECUTE FUNCTION account_privacy_invarianti()"
    )

    op.execute(
        f"""
        CREATE TABLE {TABELLA} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            subject_type text NOT NULL CHECK (subject_type IN ('account')),
            subject_ref uuid NOT NULL,
            action text NOT NULL CHECK (action IN ('limita', 'anonimizza')),
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT {TABELLA}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {TABELLA}_unico_key UNIQUE (tenant_id, subject_type, subject_ref, action),
            CONSTRAINT {TABELLA}_subject_fk FOREIGN KEY (tenant_id, subject_ref)
                REFERENCES account (tenant_id, id)
        )
        """
    )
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
        f"CREATE TRIGGER {TABELLA}_no_update BEFORE UPDATE ON {TABELLA} "
        "FOR EACH ROW EXECUTE FUNCTION retention_registro_immutabile()"
    )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_no_delete BEFORE DELETE ON {TABELLA} "
        "FOR EACH ROW EXECUTE FUNCTION retention_registro_immutabile()"
    )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_no_truncate BEFORE TRUNCATE ON {TABELLA} "
        "FOR EACH STATEMENT EXECUTE FUNCTION retention_registro_immutabile()"
    )

    # Sessioni: come 0011, piu il solo azzeramento dell'etichetta (solo se l'account e anonimizzato).
    op.execute(
        """
        CREATE FUNCTION session_invarianti_privacy() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF (NEW.id, NEW.tenant_id, NEW.account_id, NEW.client_kind, NEW.issued_at,
                NEW.absolute_expires_at)
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.account_id, OLD.client_kind, OLD.issued_at,
                OLD.absolute_expires_at)
               OR (NEW.device_label IS DISTINCT FROM OLD.device_label AND (
                   NEW.device_label IS NOT NULL
                   OR NOT EXISTS (SELECT 1 FROM public.account a WHERE a.tenant_id = NEW.tenant_id
                                  AND a.id = NEW.account_id AND a.privacy_state = 'anonimizzato')))
            THEN
                RAISE EXCEPTION 'session: identita, emissione e scadenza assoluta non cambiano'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.auth_revision < OLD.auth_revision
               OR NEW.refresh_generation < OLD.refresh_generation
               OR NEW.refresh_generation > OLD.refresh_generation + 1
            THEN
                RAISE EXCEPTION 'session: revisione e generazione non diminuiscono'
                    USING ERRCODE = '23514';
            END IF;
            IF OLD.revoked_at IS NOT NULL
               AND (to_jsonb(NEW) - 'device_label') IS DISTINCT FROM (to_jsonb(OLD) - 'device_label')
            THEN
                RAISE EXCEPTION 'session: una sessione revocata non cambia' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute("DROP TRIGGER session_invarianti ON session")
    op.execute(
        "CREATE TRIGGER session_invarianti BEFORE UPDATE ON session "
        "FOR EACH ROW EXECUTE FUNCTION session_invarianti_privacy()"
    )

    _runtime_e_marcatore()
    _retention()


def _runtime_e_marcatore() -> None:
    """Privilegi minimi del runtime e guardia del marcatore."""
    op.execute("GRANT UPDATE (privacy_state, privacy_changed_at) ON account TO hcm_runtime")
    op.execute(f"GRANT INSERT ON {TABELLA} TO hcm_runtime")
    op.execute(
        f"""
        CREATE FUNCTION {TABELLA}_coerente() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF pg_has_role(current_user, 'hcm_runtime', 'member') AND NOT EXISTS (
                SELECT 1 FROM public.account a WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.subject_ref
                  AND (a.privacy_state = 'anonimizzato'
                       OR (NEW.action = 'limita' AND a.privacy_state = 'limitato'))
            ) THEN
                RAISE EXCEPTION 'marcatore: non corrisponde allo stato privacy dell''account'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_coerente BEFORE INSERT ON {TABELLA} "
        f"FOR EACH ROW EXECUTE FUNCTION {TABELLA}_coerente()"
    )


def _retention() -> None:
    """Parte asincrona di hcm_retention (DEC-48): privilegi minimi e trigger che la limitano."""
    op.execute("GRANT SELECT (tenant_id, id, privacy_state, email_verified_at) ON account TO hcm_retention")
    op.execute("GRANT UPDATE (verified_email, email_verified_at) ON account TO hcm_retention")
    for tabella in TABELLE_RETENTION:
        op.execute(f"GRANT SELECT (tenant_id, account_id), DELETE ON {tabella} TO hcm_retention")
    op.execute("GRANT SELECT (tenant_id, account_id) ON account_status_event TO hcm_retention")
    op.execute("GRANT UPDATE (reason_note) ON account_status_event TO hcm_retention")
    op.execute(
        """
        CREATE FUNCTION retention_account_anonimizzato() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF current_user = 'hcm_retention' AND NOT EXISTS (
                SELECT 1 FROM public.account a WHERE a.tenant_id = OLD.tenant_id AND a.id = OLD.account_id
                  AND a.privacy_state = 'anonimizzato'
            ) THEN
                RAISE EXCEPTION 'conservazione: solo le righe di un account anonimizzato'
                    USING ERRCODE = '55000';
            END IF;
            RETURN OLD;
        END
        $$
        """
    )
    for tabella in TABELLE_RETENTION:
        op.execute(
            f"CREATE TRIGGER {tabella}_retention_anonimizzato BEFORE DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION retention_account_anonimizzato()"
        )
    op.execute(
        """
        CREATE FUNCTION retention_evento_stato_anonimizzabile() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            IF current_user = 'hcm_retention' AND (
                NEW.reason_note IS NOT NULL
                OR (to_jsonb(NEW) - 'reason_note') IS DISTINCT FROM (to_jsonb(OLD) - 'reason_note')
                OR NOT EXISTS (
                    SELECT 1 FROM public.account a WHERE a.tenant_id = OLD.tenant_id AND a.id = OLD.account_id
                      AND a.privacy_state = 'anonimizzato')
            ) THEN
                RAISE EXCEPTION 'conservazione: solo l''azzeramento della nota di un account anonimizzato'
                    USING ERRCODE = '55000';
            END IF;
            -- nota gia NULL: nessuna riga riscritta (hcm_retention non legge la nota, azzera alla cieca)
            IF current_user = 'hcm_retention' AND OLD.reason_note IS NULL THEN
                RETURN NULL;
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER account_status_event_retention_anonimizzabile BEFORE UPDATE ON account_status_event "
        "FOR EACH ROW EXECUTE FUNCTION retention_evento_stato_anonimizzabile()"
    )


def downgrade() -> None:
    # Fail closed (come 0021): con FORCE RLS anche il proprietario vede solo l'azienda del contesto.
    op.execute(f"LOCK TABLE public.{TABELLA} IN SHARE ROW EXCLUSIVE MODE")
    op.execute("LOCK TABLE public.account IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_n bigint; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                SELECT (SELECT count(*) FROM public.{TABELLA})
                     + (SELECT count(*) FROM public.account WHERE privacy_state <> 'normale') INTO v_n;
                v_tot := v_tot + v_n;
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0023 rifiutato: esistono % marcatori o account limitati o '
                    'anonimizzati; sono prova e non si perdono. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP TRIGGER session_invarianti ON session")
    op.execute(
        "CREATE TRIGGER session_invarianti BEFORE UPDATE ON session "
        "FOR EACH ROW EXECUTE FUNCTION session_invarianti()"
    )
    op.execute("DROP FUNCTION session_invarianti_privacy()")
    op.execute("DROP TRIGGER account_status_event_retention_anonimizzabile ON account_status_event")
    op.execute("DROP FUNCTION retention_evento_stato_anonimizzabile()")
    for tabella in TABELLE_RETENTION:
        op.execute(f"DROP TRIGGER {tabella}_retention_anonimizzato ON {tabella}")
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_retention")
    op.execute("DROP FUNCTION retention_account_anonimizzato()")
    op.execute("REVOKE ALL ON account_status_event FROM hcm_retention")
    op.execute("REVOKE ALL ON account FROM hcm_retention")
    # i privilegi del runtime su privacy_* cadono con le colonne
    op.execute(f"DROP TABLE {TABELLA}")  # elimina anche trigger, vincoli, policy e funzione di guardia
    op.execute(f"DROP FUNCTION {TABELLA}_coerente()")
    op.execute("DROP TRIGGER account_privacy_invarianti ON account")
    op.execute("DROP FUNCTION account_privacy_invarianti()")
    op.execute(
        "ALTER TABLE account DROP CONSTRAINT account_anonimizzato_forma, "
        "DROP CONSTRAINT account_limitato_non_attivo, DROP CONSTRAINT account_privacy_data_coerente, "
        "DROP COLUMN privacy_changed_at, DROP COLUMN privacy_state"
    )
