"""Gestore piattaforma e attivazione delle aziende (W-CFG-001; REQ-CFG-001, CA-CFG-001-01; DEC-55..DEC-60).

HCM-04 §3.2 (PER-001/002/003: il GP non ha alcun diritto automatico sui dati delle aziende), SEC-POL-001 e
SEC-POL-020 (eventi del GP separati), HCM-07 DAT-019 (RLS fail closed) e r.91 (identita separata).

Ruolo `hcm_platform` (DEC-55): lo crea il provisioning (compose, conftest) con LOGIN ma NOBYPASSRLS e senza
nulla di piu; la migrazione si rifiuta di procedere se manca, se ha attributi speciali o se e membro dei ruoli
di gruppo (un privilegio ereditato aggirerebbe l'inventario). Non e proprietario di alcun oggetto.

Tabelle di piattaforma (nessun `tenant_id`: l'identita del GP non appartiene ad alcuna azienda):
- `platform_identity`, `platform_credential` (Argon2id), `platform_totp` (segreto cifrato, TOTP obbligatorio),
  `platform_session` (refresh ruotato, sessione assoluta), `platform_throttle` (limiti di tentativi) e
  `platform_audit_event` (sola aggiunta: trigger per chiunque, solo codici e UUID opachi, nessuno username).
- `REVOKE ALL` per `hcm_runtime`, `hcm_maintenance` e `hcm_retention`: i privilegi predefiniti di 0005
  darebbero DML completo al runtime sulle tabelle future. Un test d'inventario lo verifica.

Privilegi di `hcm_platform` (minimi, a colonne dove serve):
- tabelle di piattaforma: quanto serve a login, TOTP, sessioni e audit; nessuna lettura dell'audit;
- `tenant`: SELECT (registro: solo metadati), INSERT (id, code, name); policy dedicata che esclude
  l'azienda segnaposto. Nessun UPDATE: lo stato lo aggiunge W-CFG-009 (migrazione 0026);
- eccezione nominata di provisioning (DEC-56): INSERT a colonne, SENZA SELECT, su `site`, `account`,
  `account_site_scope`, `account_status_event` e `security_audit_event`, piu EXECUTE su `auth_cred_crea`. Le
  policy FORCE esistenti valgono invariate: l'inserimento riesce solo col contesto `hcm.tenant_id` impostato
  dal server sull'id appena generato; senza SELECT il GP non legge nulla delle aziende, nemmeno la propria.
  Difesa nel database della regola "solo nella transazione di creazione": il trigger
  `piattaforma_solo_azienda_nuova` rifiuta (42501) ogni INSERT diretto di `hcm_platform` su quelle cinque
  tabelle se la riga di `tenant` non e stata creata nella stessa transazione (`xmin` = transazione corrente).
  Anche con un contesto impostato a mano, il GP non puo aggiungere righe a un'azienda esistente.
- `piattaforma_rigenera_credenziale` (DEC-59): UNICA funzione SECURITY DEFINER nuova (la scheda DoR non ne
  prevedeva; scelta dichiarata). Il GP non ha privilegi di tabella per rigenerare: la funzione, proprieta
  del migrator, con `search_path` fisso, EXECUTE solo a `hcm_platform` e controllo di `session_user`, imposta
  il contesto sull'azienda indicata, aggiorna la credenziale SOLO se l'account e la prima Direzione creata
  dalla piattaforma (`created_by IS NULL`, evento `attivazione_piattaforma`), ancora `in_attesa` e senza
  alcuna sessione, scrive evento di stato e audit e rimette il contesto vuoto. Restituisce un booleano.

`security_audit_event.actor_kind` accetta `piattaforma` (senza identita del GP: `actor_ref` resta NULL). Il
trigger `security_audit_event_piattaforma` fa si che solo `hcm_platform` scriva eventi `piattaforma` e che
`hcm_platform` scriva solo quelli (con codice `platform.*`): ne il runtime puo falsificare un evento del GP
ne il GP un evento attribuito a un account.

`tenant.code`: CHECK sul formato del codice a meno delle maiuscole (il confronto del login e su `lower(code)`,
DEC-35 e 0010), tranne il codice riservato del segnaposto (la sua collisione resta un
conflitto di unicita, 0010). Il GP scrive sempre il codice in minuscolo.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una identita di
piattaforma, un evento di piattaforma o un evento di sicurezza `piattaforma` (gli eventi di sicurezza sono
immutabili e il vecchio CHECK non li ammette). Altrimenti toglie policy, privilegi, funzione, trigger, CHECK e
tabelle. Il ruolo resta (e del provisioning). Nessun passo manuale sui volumi esistenti oltre al ruolo
(infrastructure/compose/postgres/01_ruoli.sh).

Revision ID: 0025
Revises: 0024
"""

from __future__ import annotations

from alembic import op

revision = "0025"
down_revision = "0024"
branch_labels = None
depends_on = None

SOLO_NUOVA = ("site", "account", "account_site_scope", "account_status_event", "security_audit_event")
SEGNAPOSTO = "00000000-0000-0000-0000-00000000fa11"
GP = "hcm_platform"
TABELLE = (
    "platform_identity",
    "platform_credential",
    "platform_totp",
    "platform_session",
    "platform_throttle",
    "platform_audit_event",
)
FIRMA_RIGENERA = "piattaforma_rigenera_credenziale(uuid, text, text, timestamptz, timestamptz, text)"
CODICE_AZIENDA = "'^[a-z0-9][a-z0-9._-]{0,62}$'"
# Colonne di INSERT che il GP ha nell'azienda nuova (eccezione di provisioning, DEC-56): niente di piu.
INSERT_SEDE = "id, tenant_id, code, name, timezone"
INSERT_ACCOUNT = (
    "id, tenant_id, username_normalized, display_name, role_code, status, created_at, created_by, "
    "updated_at, updated_by"
)
INSERT_AMBITO = "tenant_id, account_id, site_id, granted_at, granted_by"
INSERT_STATO = (
    "tenant_id, account_id, from_status, to_status, reason_code, reason_note, actor_account_id, "
    "recorded_at, correlation_id"
)
INSERT_EVENTO = (
    "tenant_id, actor_kind, actor_ref, attore_verificato, action_code, outcome, reason_code, object_code, "
    "target_type, target_ref, subject_account_ref, scope_site_id, correlation_id, client_kind"
)


def upgrade() -> None:
    op.execute(
        f"""
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{GP}') THEN
                RAISE EXCEPTION 'migrazione 0025: il ruolo {GP} manca (provisioning, DEC-55)';
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{GP}'
                       AND (rolsuper OR rolbypassrls OR rolcreatedb OR rolcreaterole OR rolreplication)) THEN
                RAISE EXCEPTION 'migrazione 0025: {GP} con attributi speciali o BYPASSRLS';
            END IF;
            IF EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
                       WHERE r.rolname = '{GP}') THEN
                RAISE EXCEPTION 'migrazione 0025: {GP} e membro di altri ruoli';
            END IF;
        END
        $$
        """  # noqa: S608
    )

    op.execute(
        """
        CREATE TABLE platform_identity (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            username_normalized text NOT NULL CHECK (username_normalized ~ '^[a-z0-9][a-z0-9._-]{2,63}$'),
            display_name text NOT NULL CHECK (display_name <> '' AND length(display_name) <= 120),
            status text NOT NULL DEFAULT 'attivo' CHECK (status IN ('attivo', 'disattivato')),
            auth_revision bigint NOT NULL DEFAULT 1 CHECK (auth_revision >= 1),
            created_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT platform_identity_username_key UNIQUE (username_normalized)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE platform_credential (
            identity_id uuid PRIMARY KEY REFERENCES platform_identity (id),
            password_hash text NOT NULL CHECK (left(password_hash, 10) = '$argon2id$'),
            algorithm_params text NOT NULL CHECK (algorithm_params <> ''),
            changed_at timestamptz NOT NULL DEFAULT now()
        )
        """
    )
    op.execute(
        """
        CREATE TABLE platform_totp (
            identity_id uuid PRIMARY KEY REFERENCES platform_identity (id),
            secret_cipher bytea NOT NULL,
            key_version text NOT NULL CHECK (key_version <> ''),
            enabled_at timestamptz NOT NULL DEFAULT now(),
            last_accepted_counter bigint
        )
        """
    )
    op.execute(
        """
        CREATE TABLE platform_session (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            identity_id uuid NOT NULL REFERENCES platform_identity (id),
            auth_revision bigint NOT NULL CHECK (auth_revision >= 1),
            refresh_digest bytea NOT NULL,
            previous_digest bytea,
            issued_at timestamptz NOT NULL,
            rotated_at timestamptz NOT NULL,
            absolute_expires_at timestamptz NOT NULL,
            revoked_at timestamptz,
            CONSTRAINT platform_session_scadenza CHECK (absolute_expires_at > issued_at)
        )
        """
    )
    op.execute("CREATE INDEX platform_session_identity_idx ON platform_session (identity_id)")
    op.execute(
        """
        CREATE TABLE platform_throttle (
            kind text NOT NULL CHECK (kind IN ('identity', 'origin')),
            key_digest bytea NOT NULL,
            failures integer NOT NULL DEFAULT 0 CHECK (failures >= 0),
            window_start timestamptz NOT NULL,
            blocked_until timestamptz,
            updated_at timestamptz NOT NULL,
            PRIMARY KEY (kind, key_digest)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE platform_audit_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            actor_ref uuid,
            action_code text NOT NULL CHECK (action_code ~ '^[a-z][a-z0-9_.]{2,63}$'),
            outcome text NOT NULL CHECK (outcome IN ('consentito', 'negato')),
            reason_code text CHECK (reason_code ~ '^[a-z][a-z0-9_]{2,63}$'),
            target_type text CHECK (target_type ~ '^[a-z][a-z_]{2,39}$'),
            target_ref uuid,
            correlation_id text NOT NULL CHECK (correlation_id ~ '^[A-Za-z0-9-]{8,64}$'),
            CONSTRAINT platform_audit_event_motivo_negazione
                CHECK (outcome = 'consentito' OR reason_code IS NOT NULL),
            CONSTRAINT platform_audit_event_tipo_bersaglio
                CHECK (target_ref IS NULL OR target_type IS NOT NULL)
        )
        """
    )
    op.execute(
        """
        CREATE FUNCTION platform_audit_immutabile() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'registro di piattaforma: nessuna modifica, cancellazione o svuotamento (%)',
                TG_OP USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER platform_audit_event_no_change BEFORE UPDATE OR DELETE ON platform_audit_event "
        "FOR EACH ROW EXECUTE FUNCTION platform_audit_immutabile()"
    )
    op.execute(
        "CREATE TRIGGER platform_audit_event_no_truncate BEFORE TRUNCATE ON platform_audit_event "
        "FOR EACH STATEMENT EXECUTE FUNCTION platform_audit_immutabile()"
    )
    # Il GP non cambia la propria identita ne la credenziale da una richiesta: gli UPDATE ammessi sono solo
    # quelli concessi sotto (colonne di sessione, TOTP e limiti); `platform_credential` non si aggiorna.
    for tabella in TABELLE:
        for ruolo in ("hcm_runtime", "hcm_maintenance", "hcm_retention"):
            op.execute(f"REVOKE ALL ON {tabella} FROM {ruolo}")

    op.execute(f"GRANT USAGE ON SCHEMA public TO {GP}")
    op.execute(f"GRANT SELECT, INSERT (id, username_normalized, display_name) ON platform_identity TO {GP}")
    op.execute(
        f"GRANT SELECT, INSERT (identity_id, password_hash, algorithm_params) ON platform_credential TO {GP}"
    )
    op.execute(f"GRANT SELECT, INSERT (identity_id, secret_cipher, key_version) ON platform_totp TO {GP}")
    op.execute(f"GRANT UPDATE (secret_cipher, key_version, last_accepted_counter) ON platform_totp TO {GP}")
    op.execute(
        f"GRANT SELECT, INSERT (id, identity_id, auth_revision, refresh_digest, issued_at, rotated_at, "
        f"absolute_expires_at) ON platform_session TO {GP}"
    )
    op.execute(
        f"GRANT UPDATE (refresh_digest, previous_digest, rotated_at, revoked_at) ON platform_session TO {GP}"
    )
    op.execute(f"GRANT SELECT, INSERT, UPDATE ON platform_throttle TO {GP}")
    op.execute(
        f"GRANT INSERT (actor_ref, action_code, outcome, reason_code, target_type, target_ref, "
        f"correlation_id) ON platform_audit_event TO {GP}"
    )

    # Registro delle aziende: il GP elenca e inserisce, non aggiorna (lo stato arriva con W-CFG-009).
    op.execute(
        "ALTER TABLE tenant ADD CONSTRAINT tenant_code_forma "
        f"CHECK (lower(code) ~ {CODICE_AZIENDA} OR lower(code) = '_segnaposto')"
    )
    # SELECT di tabella (non a colonne): il trigger di provisioning legge `xmin`, colonna di sistema.
    # Il registro contiene solo metadati dell'azienda (id, codice, nome, stato, creazione).
    op.execute(f"GRANT SELECT ON tenant TO {GP}")
    op.execute(f"GRANT INSERT (id, code, name) ON tenant TO {GP}")
    op.execute(
        f"CREATE POLICY tenant_piattaforma ON tenant FOR ALL TO {GP} "
        f"USING (id <> '{SEGNAPOSTO}'::uuid) WITH CHECK (id <> '{SEGNAPOSTO}'::uuid)"
    )

    # Eccezione nominata di provisioning (DEC-56): solo INSERT a colonne, nessun SELECT.
    op.execute(f"GRANT INSERT ({INSERT_SEDE}) ON site TO {GP}")
    op.execute(f"GRANT INSERT ({INSERT_ACCOUNT}) ON account TO {GP}")
    op.execute(f"GRANT INSERT ({INSERT_AMBITO}) ON account_site_scope TO {GP}")
    op.execute(f"GRANT INSERT ({INSERT_STATO}) ON account_status_event TO {GP}")
    op.execute(f"GRANT INSERT ({INSERT_EVENTO}) ON security_audit_event TO {GP}")
    op.execute(
        f"GRANT EXECUTE ON FUNCTION auth_cred_crea(uuid, text, text, timestamptz, timestamptz) TO {GP}"
    )

    op.execute(
        f"""
        CREATE FUNCTION piattaforma_solo_azienda_nuova() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            -- Due IF annidati: la sotto-interrogazione di `tenant` si pianifica (e controlla i privilegi)
            -- solo per `hcm_platform`; gli altri ruoli, con colonne di `tenant`, non la toccano.
            IF current_user = '{GP}' THEN
                IF NOT EXISTS (
                    SELECT 1 FROM public.tenant t
                    WHERE t.id = NEW.tenant_id AND t.xmin = pg_current_xact_id()::xid
                ) THEN
                    RAISE EXCEPTION
                        'piattaforma: scrittura ammessa solo nella transazione che crea l''azienda'
                        USING ERRCODE = '42501';
                END IF;
            END IF;
            RETURN NEW;
        END
        $$
        """  # noqa: S608
    )
    for tabella in SOLO_NUOVA:
        op.execute(
            f"CREATE TRIGGER {tabella}_piattaforma_nuova BEFORE INSERT ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION piattaforma_solo_azienda_nuova()"
        )

    # Evento di sicurezza `piattaforma`: forma e autore.
    op.execute("ALTER TABLE security_audit_event DROP CONSTRAINT security_audit_event_actor_kind_check")
    op.execute(
        "ALTER TABLE security_audit_event ADD CONSTRAINT security_audit_event_actor_kind_check "
        "CHECK (actor_kind IN ('account', 'anonimo', 'sistema', 'piattaforma'))"
    )
    op.execute(
        f"""
        CREATE FUNCTION security_audit_event_piattaforma() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (NEW.actor_kind = 'piattaforma') <> (session_user = '{GP}') THEN
                RAISE EXCEPTION 'security_audit_event: gli eventi della piattaforma li scrive solo {GP}'
                    USING ERRCODE = '42501';
            END IF;
            IF NEW.actor_kind = 'piattaforma'
               AND (NEW.actor_ref IS NOT NULL OR NEW.action_code !~ '^platform[.]') THEN
                RAISE EXCEPTION 'security_audit_event: evento della piattaforma fuori forma'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER security_audit_event_piattaforma BEFORE INSERT ON security_audit_event "
        "FOR EACH ROW EXECUTE FUNCTION security_audit_event_piattaforma()"
    )

    op.execute(
        f"""
        CREATE FUNCTION {FIRMA_RIGENERA.split("(")[0]}(
            p_tenant uuid, p_hash text, p_params text, p_scade timestamptz, p_now timestamptz, p_cid text
        ) RETURNS boolean LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_account uuid;
        BEGIN
            IF session_user <> '{GP}' THEN
                RAISE EXCEPTION 'piattaforma: funzione riservata a {GP}' USING ERRCODE = '42501';
            END IF;
            IF left(p_hash, 10) <> '$argon2id$' THEN
                RAISE EXCEPTION 'piattaforma: forma dell''hash non valida' USING ERRCODE = '22023';
            END IF;
            PERFORM set_config('hcm.tenant_id', p_tenant::text, true);
            -- La prima Direzione creata dalla piattaforma, ancora in attesa e mai entrata. Il blocco della
            -- riga serializza con il cambio password iniziale (stesso lock dell'account).
            SELECT a.id INTO v_account FROM public.account a
            JOIN public.tenant t ON t.id = a.tenant_id AND t.status = 'attivo'
            WHERE a.tenant_id = p_tenant AND a.role_code = 'direzione' AND a.status = 'in_attesa'
              AND a.created_by IS NULL
              AND EXISTS (SELECT 1 FROM public.account_status_event e
                          WHERE e.tenant_id = p_tenant AND e.account_id = a.id
                            AND e.reason_code = 'attivazione_piattaforma')
              AND NOT EXISTS (SELECT 1 FROM public.session s
                              WHERE s.tenant_id = p_tenant AND s.account_id = a.id)
            ORDER BY a.created_at, a.id LIMIT 1
            FOR NO KEY UPDATE OF a;
            IF v_account IS NOT NULL THEN
                UPDATE public.credential SET password_hash = p_hash, algorithm_params = p_params,
                       must_change = true, temp_expires_at = p_scade, changed_at = p_now
                WHERE tenant_id = p_tenant AND account_id = v_account AND must_change;
                IF NOT FOUND THEN
                    v_account := NULL;
                END IF;
            END IF;
            IF v_account IS NOT NULL THEN
                INSERT INTO public.account_status_event
                    (tenant_id, account_id, from_status, to_status, reason_code, actor_account_id,
                     recorded_at, correlation_id)
                VALUES (p_tenant, v_account, 'in_attesa', 'in_attesa', 'credenziale_rigenerata', v_account,
                        p_now, p_cid);
                INSERT INTO public.security_audit_event
                    (tenant_id, actor_kind, actor_ref, attore_verificato, action_code, outcome, object_code,
                     target_type, target_ref, subject_account_ref, correlation_id)
                VALUES (p_tenant, 'piattaforma', NULL, true, 'platform.credential_regenerated',
                        'consentito', 'piattaforma.attivazione', 'account', v_account, v_account, p_cid);
            END IF;
            PERFORM set_config('hcm.tenant_id', '', true);
            RETURN v_account IS NOT NULL;
        END
        $$
        """  # noqa: S608
    )
    op.execute(f"REVOKE ALL ON FUNCTION {FIRMA_RIGENERA} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {FIRMA_RIGENERA} TO {GP}")


def downgrade() -> None:
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_n bigint; v_tot bigint;
        BEGIN
            SELECT (SELECT count(*) FROM public.platform_identity)
                 + (SELECT count(*) FROM public.platform_audit_event) INTO v_tot;
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                SELECT count(*) INTO v_n FROM public.security_audit_event WHERE actor_kind = 'piattaforma';
                v_tot := v_tot + v_n;
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0025 rifiutato: esistono % righe di identita o eventi di '
                    'piattaforma; sono prova e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute(f"DROP FUNCTION {FIRMA_RIGENERA}")
    for tabella in SOLO_NUOVA:
        op.execute(f"DROP TRIGGER {tabella}_piattaforma_nuova ON {tabella}")
    op.execute("DROP FUNCTION piattaforma_solo_azienda_nuova()")
    op.execute("DROP TRIGGER security_audit_event_piattaforma ON security_audit_event")
    op.execute("DROP FUNCTION security_audit_event_piattaforma()")
    op.execute("ALTER TABLE security_audit_event DROP CONSTRAINT security_audit_event_actor_kind_check")
    op.execute(
        "ALTER TABLE security_audit_event ADD CONSTRAINT security_audit_event_actor_kind_check "
        "CHECK (actor_kind IN ('account', 'anonimo', 'sistema'))"
    )
    op.execute(
        f"REVOKE EXECUTE ON FUNCTION auth_cred_crea(uuid, text, text, timestamptz, timestamptz) FROM {GP}"
    )
    op.execute(f"REVOKE ALL ON security_audit_event, account_status_event, account_site_scope FROM {GP}")
    op.execute(f"REVOKE ALL ON account, site FROM {GP}")
    op.execute("DROP POLICY tenant_piattaforma ON tenant")
    op.execute(f"REVOKE ALL ON tenant FROM {GP}")
    op.execute("ALTER TABLE tenant DROP CONSTRAINT tenant_code_forma")
    op.execute("DROP TABLE platform_audit_event")  # elimina anche i trigger
    op.execute("DROP FUNCTION platform_audit_immutabile()")
    for tabella in ("platform_throttle", "platform_session", "platform_totp", "platform_credential"):
        op.execute(f"DROP TABLE {tabella}")
    op.execute("DROP TABLE platform_identity")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {GP}")
