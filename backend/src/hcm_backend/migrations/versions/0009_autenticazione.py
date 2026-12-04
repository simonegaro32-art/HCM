"""Autenticazione: segreto TOTP, sfide monouso, limitazione dei tentativi e accesso separato alle credenziali
(W-SEC-003).

REQ-SEC-003, CA-SEC-003-01; HCM-04 SEC-POL-008 e §5.3; HCM-07 DAT-003 (FK composte) e DAT-019 (RLS fail
closed); HCM-08 API-006.

Tabelle (tutte con `tenant_id NOT NULL` e FK verso `tenant`, RLS abilitata e forzata, UNA policy FOR ALL con
USING e WITH CHECK sull'espressione di 0006, FK composte `(tenant_id, x)`):
- `totp_credential`: segreto TOTP cifrato AES-GCM dall'applicazione (`encrypted_secret` = nonce + testo
  cifrato + tag, `key_version` = identificativo della chiave, mai la chiave), `enabled_at` (NULL finche non e
  attivato), `last_accepted_counter` per l'anti-replay. Una per account. UNIQUE (tenant_id, id).
- `auth_challenge`: sfida monouso (`totp` o `password_change`) con solo il digest SHA-256 del token, scadenza,
  revisione di autenticazione dell'account all'emissione e contatore dei tentativi (CHECK 0..5). Un trigger
  ammette solo l'aumento dei tentativi e il consumo. UNIQUE (tenant_id, id) e (tenant_id, token_digest).
- `auth_throttle`: contatori di tentativi per chiave HMAC (username o origine), SENZA FK verso `account`
  (cosi uno username inesistente si limita come uno esistente). Chiave primaria composta.

Separazione delle credenziali (residuo di W-SEC-002), scelta R-B: il ruolo `hcm_runtime` perde OGNI privilegio
di tabella su `credential` e `totp_credential`; l'accesso passa da funzioni SECURITY DEFINER minime
(`auth_cred_*`, `auth_totp_*`), proprieta del migrator (non superutente, non BYPASSRLS), con
`search_path` fisso (`pg_catalog, pg_temp`) e oggetti qualificati, EXECUTE solo a `hcm_runtime` (revocato a
PUBLIC e quindi alla manutenzione). Le funzioni ricavano l'azienda dal contesto `hcm.tenant_id` (senza
contesto
rifiutano con 42501: fail closed), non accettano un parametro azienda, filtrano comunque per tenant e la RLS
FORCE vale anche per il proprietario. Nessuna funzione restituisce piu righe o un elenco: un account alla
volta. Il segreto TOTP esce solo cifrato (la chiave e nell'ambiente, mai nel database).
Limite dichiarato: un codice che esegue SQL arbitrario col ruolo runtime puo invocare le funzioni per un
account noto; la separazione forte (ruolo di login e pool distinti, R-A) richiede provisioning del ruolo in
compose, CI e produzione e resta come residuo.

`auth_challenge` e `auth_throttle`: al runtime resta il DML tranne DELETE (il consumo e un UPDATE).

Rollback: `downgrade` elimina le funzioni e le tre tabelle (i segreti TOTP si perdono: gli utenti devono
registrare di nuovo l'app; sfide e contatori sono transitori) e restituisce al runtime SELECT, INSERT e UPDATE
su `credential` come in 0007. Nessuna tabella precedente e toccata ne modificata nei dati.

Revision ID: 0009
Revises: 0008
"""

from __future__ import annotations

from alembic import op

revision = "0009"
down_revision = "0008"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
FUNZIONI = (
    "auth_cred_leggi(uuid)",
    "auth_cred_stato(uuid)",
    "auth_cred_crea(uuid, text, text, timestamptz, timestamptz)",
    "auth_cred_imposta(uuid, text, text, boolean, timestamptz, timestamptz)",
    "auth_totp_leggi(uuid)",
    "auth_totp_prepara(uuid, bytea, text, timestamptz)",
    "auth_totp_attiva(uuid, bigint, timestamptz)",
    "auth_totp_consuma(uuid, bigint)",
    "auth_totp_ricifra(uuid, bytea, text)",
    "auth_totp_elimina(uuid)",
)
DEFINER = "LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp"


def _esegui(sql: str) -> None:
    """Sostituisce i segnaposto fissi del codice (mai input): niente f-string su testo SQL."""
    op.execute(sql.replace("@DEFINER@", DEFINER).replace("@CONTESTO@", CONTESTO))


def _protezione(tabella: str) -> None:
    op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabella}_tenant ON {tabella} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )


def _funzioni() -> None:
    # Azienda del contesto: senza contesto si rifiuta (fail closed). Non e SECURITY DEFINER e nessuno la
    # esegue direttamente (EXECUTE revocato a PUBLIC): la usano le funzioni sotto, come proprietario.
    _esegui(
        """
        CREATE FUNCTION auth_contesto() RETURNS uuid LANGUAGE plpgsql STABLE
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_t uuid := @CONTESTO@;
        BEGIN
            IF v_t IS NULL THEN
                RAISE EXCEPTION 'auth: contesto azienda assente' USING ERRCODE = '42501';
            END IF;
            RETURN v_t;
        END
        $$
        """
    )
    _esegui(
        """
        CREATE FUNCTION auth_cred_leggi(p_account uuid)
        RETURNS TABLE (password_hash text, must_change boolean, temp_expires_at timestamptz)
        @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
            RETURN QUERY SELECT c.password_hash, c.must_change, c.temp_expires_at
                FROM public.credential c WHERE c.tenant_id = v_t AND c.account_id = p_account;
        END
        $$
        """
    )
    _esegui(
        """
        CREATE FUNCTION auth_cred_stato(p_account uuid)
        RETURNS TABLE (must_change boolean, temp_expires_at timestamptz)
        @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
            RETURN QUERY SELECT c.must_change, c.temp_expires_at
                FROM public.credential c WHERE c.tenant_id = v_t AND c.account_id = p_account;
        END
        $$
        """
    )
    _esegui(
        """
        CREATE FUNCTION auth_cred_crea(
            p_account uuid, p_hash text, p_params text, p_scade timestamptz, p_now timestamptz
        ) RETURNS void @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
        IF left(p_hash, 10) <> '$argon2id$' THEN
            RAISE EXCEPTION 'auth: forma dell''hash non valida' USING ERRCODE = '22023';
        END IF;
            INSERT INTO public.credential
                (tenant_id, account_id, password_hash, algorithm_params, must_change, temp_expires_at,
                 changed_at)
            VALUES (v_t, p_account, p_hash, p_params, true, p_scade, p_now);
        END
        $$
        """
    )
    _esegui(
        """
        CREATE FUNCTION auth_cred_imposta(
            p_account uuid, p_hash text, p_params text, p_must_change boolean,
            p_scade timestamptz, p_now timestamptz
        ) RETURNS void @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
        IF left(p_hash, 10) <> '$argon2id$' THEN
            RAISE EXCEPTION 'auth: forma dell''hash non valida' USING ERRCODE = '22023';
        END IF;
            UPDATE public.credential SET password_hash = p_hash, algorithm_params = p_params,
                must_change = p_must_change, temp_expires_at = p_scade, changed_at = p_now
            WHERE tenant_id = v_t AND account_id = p_account;
            IF NOT FOUND THEN
                RAISE EXCEPTION 'auth: credenziale assente' USING ERRCODE = 'P0002';
            END IF;
        END
        $$
        """
    )
    _esegui(
        """
        CREATE FUNCTION auth_totp_leggi(p_account uuid)
        RETURNS TABLE (
            encrypted_secret bytea, key_version text, enabled_at timestamptz, last_accepted_counter bigint
        ) @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
            RETURN QUERY SELECT x.encrypted_secret, x.key_version, x.enabled_at, x.last_accepted_counter
                FROM public.totp_credential x WHERE x.tenant_id = v_t AND x.account_id = p_account;
        END
        $$
        """
    )
    # Registrazione del segreto: ammessa solo finche il TOTP non e attivo (poi: disattivazione o reset).
    _esegui(
        """
        CREATE FUNCTION auth_totp_prepara(
            p_account uuid, p_secret bytea, p_key_version text, p_now timestamptz
        ) RETURNS boolean @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
            INSERT INTO public.totp_credential
                (tenant_id, account_id, encrypted_secret, key_version, created_at)
            VALUES (v_t, p_account, p_secret, p_key_version, p_now)
            ON CONFLICT (tenant_id, account_id) DO UPDATE
                SET encrypted_secret = EXCLUDED.encrypted_secret, key_version = EXCLUDED.key_version,
                    created_at = EXCLUDED.created_at, last_accepted_counter = NULL
                WHERE public.totp_credential.enabled_at IS NULL;
            RETURN FOUND;
        END
        $$
        """
    )
    _esegui(
        """
        CREATE FUNCTION auth_totp_attiva(p_account uuid, p_counter bigint, p_now timestamptz)
        RETURNS boolean @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
            UPDATE public.totp_credential SET enabled_at = p_now, last_accepted_counter = p_counter
            WHERE tenant_id = v_t AND account_id = p_account AND enabled_at IS NULL;
            RETURN FOUND;
        END
        $$
        """
    )
    # Anti-replay atomico: un contatore si accetta una sola volta e solo se maggiore dell'ultimo.
    _esegui(
        """
        CREATE FUNCTION auth_totp_consuma(p_account uuid, p_counter bigint)
        RETURNS boolean @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
            UPDATE public.totp_credential SET last_accepted_counter = p_counter
            WHERE tenant_id = v_t AND account_id = p_account AND enabled_at IS NOT NULL
              AND (last_accepted_counter IS NULL OR last_accepted_counter < p_counter);
            RETURN FOUND;
        END
        $$
        """
    )
    _esegui(
        """
        CREATE FUNCTION auth_totp_ricifra(p_account uuid, p_secret bytea, p_key_version text)
        RETURNS boolean @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
            UPDATE public.totp_credential SET encrypted_secret = p_secret, key_version = p_key_version
            WHERE tenant_id = v_t AND account_id = p_account
              AND enabled_at IS NOT NULL AND key_version <> p_key_version;
            RETURN FOUND;
        END
        $$
        """
    )
    _esegui(
        """
        CREATE FUNCTION auth_totp_elimina(p_account uuid)
        RETURNS boolean @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
            DELETE FROM public.totp_credential WHERE tenant_id = v_t AND account_id = p_account;
            RETURN FOUND;
        END
        $$
        """
    )
    op.execute("REVOKE ALL ON FUNCTION auth_contesto() FROM PUBLIC")
    for firma in FUNZIONI:
        op.execute(f"REVOKE ALL ON FUNCTION {firma} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {firma} TO hcm_runtime")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE totp_credential (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            encrypted_secret bytea NOT NULL CHECK (octet_length(encrypted_secret) BETWEEN 28 AND 256),
            key_version text NOT NULL CHECK (key_version ~ '^[0-9a-f]{8}$'),
            created_at timestamptz NOT NULL DEFAULT now(),
            enabled_at timestamptz,
            last_accepted_counter bigint CHECK (last_accepted_counter >= 0),
            CONSTRAINT totp_credential_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT totp_credential_tenant_account_key UNIQUE (tenant_id, account_id),
            CONSTRAINT totp_credential_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT totp_credential_contatore_solo_se_attivo
                CHECK (last_accepted_counter IS NULL OR enabled_at IS NOT NULL)
        )
        """
    )
    _protezione("totp_credential")

    op.execute(
        """
        CREATE TABLE auth_challenge (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            kind text NOT NULL CHECK (kind IN ('totp', 'password_change')),
            token_digest bytea NOT NULL CHECK (octet_length(token_digest) = 32),
            auth_revision bigint NOT NULL CHECK (auth_revision >= 1),
            created_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,
            consumed_at timestamptz,
            attempts smallint NOT NULL DEFAULT 0 CHECK (attempts BETWEEN 0 AND 5),
            CONSTRAINT auth_challenge_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT auth_challenge_tenant_digest_key UNIQUE (tenant_id, token_digest),
            CONSTRAINT auth_challenge_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT auth_challenge_scadenza CHECK (expires_at > created_at)
        )
        """
    )
    _protezione("auth_challenge")
    op.execute("CREATE INDEX auth_challenge_account_idx ON auth_challenge (tenant_id, account_id, kind)")
    # Una sfida si consuma e conta i tentativi e basta: nient'altro cambia, un consumo non si annulla.
    op.execute(
        """
        CREATE FUNCTION auth_challenge_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (NEW.id, NEW.tenant_id, NEW.account_id, NEW.kind, NEW.token_digest, NEW.auth_revision,
                NEW.created_at, NEW.expires_at)
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.account_id, OLD.kind, OLD.token_digest, OLD.auth_revision,
                OLD.created_at, OLD.expires_at)
               OR NEW.attempts < OLD.attempts
               OR (OLD.consumed_at IS NOT NULL AND NEW.consumed_at IS DISTINCT FROM OLD.consumed_at)
            THEN
                RAISE EXCEPTION 'auth_challenge: solo tentativi e consumo' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER auth_challenge_invarianti BEFORE UPDATE ON auth_challenge "
        "FOR EACH ROW EXECUTE FUNCTION auth_challenge_invarianti()"
    )

    op.execute(
        """
        CREATE TABLE auth_throttle (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            kind text NOT NULL CHECK (kind IN ('account', 'origin')),
            key_digest bytea NOT NULL CHECK (octet_length(key_digest) = 32),
            failures integer NOT NULL DEFAULT 0 CHECK (failures >= 0),
            window_start timestamptz NOT NULL,
            blocked_until timestamptz,
            updated_at timestamptz NOT NULL,
            PRIMARY KEY (tenant_id, kind, key_digest)
        )
        """
    )
    _protezione("auth_throttle")

    # Separazione delle credenziali (R-B): nessun accesso diretto, solo le funzioni.
    op.execute("REVOKE ALL ON credential, totp_credential FROM hcm_runtime")
    op.execute("REVOKE DELETE ON auth_challenge, auth_throttle FROM hcm_runtime")
    _funzioni()


def downgrade() -> None:
    for firma in reversed(FUNZIONI):
        op.execute(f"DROP FUNCTION {firma}")
    op.execute("DROP FUNCTION auth_contesto()")
    op.execute("DROP TABLE auth_throttle")
    op.execute("DROP TABLE auth_challenge")  # elimina anche il trigger
    op.execute("DROP FUNCTION auth_challenge_invarianti()")
    op.execute("DROP TABLE totp_credential")
    # Come in 0007: il runtime aggiorna le credenziali ma non le cancella.
    op.execute("GRANT SELECT, INSERT, UPDATE ON credential TO hcm_runtime")
