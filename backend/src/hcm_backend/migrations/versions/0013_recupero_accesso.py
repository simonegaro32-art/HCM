"""Recupero dell'accesso, email verificata e reset del TOTP (W-SEC-005; DEC-38).

REQ-SEC-005, CA-SEC-005-01; HCM-04 PER-008/009/010/014, SEC-POL-008 e §5.3; HCM-07 DAT-003 (FK composte) e
DAT-019 (RLS fail closed); HCM-08 API-006 e API-029. Nessuna tabella nuova: l'inventario resta invariato.

`account` (RLS forzata come in 0007):
- `verified_email` (testo, forma minima, solo minuscolo, al massimo 254 caratteri) ed `email_verified_at`:
  o sono entrambe nulle o entrambe valorizzate. Indice UNIQUE PARZIALE `(tenant_id, verified_email)` sugli
  account non disattivati: l'email e univoca per azienda (scelta tecnica provvisoria, DAT-TBD-01 resta al
  titolare) e il nuovo account puo riusare l'email di uno disattivato (DEC-33).
- Protezione R-B come per le credenziali (0009): al runtime si toglie INSERT e UPDATE di tabella e si
  concedono INSERT e UPDATE A COLONNE su tutte le colonne preesistenti, ESCLUSE le due nuove. L'email
  verificata si scrive solo con la funzione `auth_email_imposta(p_account, p_email, p_now)`: SECURITY DEFINER,
  proprieta del migrator (non superutente, non BYPASSRLS, soggetto a RLS FORCE), `search_path` fisso, azienda
  ricavata dal contesto `hcm.tenant_id` (senza contesto rifiuta con 42501), nessun parametro azienda, EXECUTE
  solo a `hcm_runtime`. La lettura resta quella di tabella (SELECT). Un codice che esegue SQL arbitrario col
  ruolo runtime puo invocare la funzione per un account noto: stesso limite dichiarato in 0009.

`auth_challenge`:
- `kind` ammette anche `recovery` (link di recupero) ed `email_verification` (link di verifica).
- `email_digest` (SHA-256 dell'email verificata all'emissione, solo per `recovery`): il link cade se l'email
  cambia. `pending_email` (indirizzo da verificare, solo per `email_verification`, e sempre in quel caso).
- `delivery_state` (`in_coda`, `inviato`, `fallito`) e `delivery_updated_at` (API-029), solo per i due tipi
  con email, sempre valorizzati per essi.
- `auth_challenge_invarianti` (CREATE OR REPLACE): oltre a tentativi e consumo cambia solo `delivery_state`,
  e solo in avanti (`in_coda` -> `inviato` o `fallito`, mai all'indietro); `email_digest` e `pending_email`
  non cambiano mai.

`auth_throttle.kind` ammette `recovery_key`, `recovery_origin` (limitazione dell'avvio del recupero, come il
login) ed `email_send` (invii di email per account all'ora). `security_alert.rule_code` ammette
`secondo_fattore_reimpostato` (D9).

Rollback: `downgrade` elimina sfide e contatori dei tipi nuovi (transitori), ripristina i CHECK, la funzione
dei trigger e i privilegi di tabella di 0005/0007 su `account`, elimina la funzione, l'indice e le colonne.
ATTENZIONE: le email verificate vanno perse (gli utenti devono verificarle di nuovo). Il registro di
sicurezza e immutabile (0012): gli avvisi `secondo_fattore_reimpostato` non si cancellano; il CHECK della
regola torna alla forma di 0012 come NOT VALID (le righe gia presenti restano, le nuove sono vincolate) e la
risalita lo ricrea. Nessuna tabella precedente e toccata nei dati, salvo le colonne tolte.

Revision ID: 0013
Revises: 0012
"""

from __future__ import annotations

from alembic import op

revision = "0013"
down_revision = "0012"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
DEFINER = "LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, pg_temp"
FIRMA = "auth_email_imposta(uuid, text, timestamptz)"
# Colonne di `account` esistenti prima di 0013: le sole su cui il runtime scrive in SQL diretto.
COLONNE_ACCOUNT = (
    "id, tenant_id, username_normalized, display_name, role_code, status, version, auth_revision, "
    "created_at, created_by, updated_at, updated_by"
)
FORMA_EMAIL = r"^[^@[:space:]]+@[^@[:space:]]+\.[^@[:space:]]+$"
TIPI_SFIDA = "('totp', 'password_change', 'recovery', 'email_verification')"
TIPI_SFIDA_PRIMA = "('totp', 'password_change')"
TIPI_CONTATORE = "('account', 'origin', 'recovery_key', 'recovery_origin', 'email_send')"
TIPI_CONTATORE_PRIMA = "('account', 'origin')"
REGOLE = (
    "('tenant_diverso', 'negazione_critica', 'permessi_modificati', "
    "'accessi_negati_ripetuti', 'login_falliti_ripetuti', 'secondo_fattore_reimpostato')"
)
REGOLE_PRIMA = (
    "('tenant_diverso', 'negazione_critica', 'permessi_modificati', "
    "'accessi_negati_ripetuti', 'login_falliti_ripetuti')"
)

INVARIANTI_PRIMA = """
CREATE OR REPLACE FUNCTION auth_challenge_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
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

INVARIANTI_DOPO = """
CREATE OR REPLACE FUNCTION auth_challenge_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF (NEW.id, NEW.tenant_id, NEW.account_id, NEW.kind, NEW.token_digest, NEW.auth_revision,
        NEW.created_at, NEW.expires_at, NEW.email_digest, NEW.pending_email)
       IS DISTINCT FROM
       (OLD.id, OLD.tenant_id, OLD.account_id, OLD.kind, OLD.token_digest, OLD.auth_revision,
        OLD.created_at, OLD.expires_at, OLD.email_digest, OLD.pending_email)
       OR NEW.attempts < OLD.attempts
       OR (OLD.consumed_at IS NOT NULL AND NEW.consumed_at IS DISTINCT FROM OLD.consumed_at)
    THEN
        RAISE EXCEPTION 'auth_challenge: solo tentativi, consumo e stato di consegna' USING ERRCODE = '23514';
    END IF;
    IF NEW.delivery_state IS DISTINCT FROM OLD.delivery_state THEN
        -- solo in avanti: in_coda -> inviato o fallito; inviato e fallito sono finali
        IF OLD.delivery_state IS DISTINCT FROM 'in_coda'
           OR NEW.delivery_state NOT IN ('inviato', 'fallito')
           OR NEW.delivery_updated_at IS NULL
           OR NEW.delivery_updated_at < OLD.delivery_updated_at
        THEN
            RAISE EXCEPTION 'auth_challenge: la consegna avanza solo da in_coda a inviato o fallito'
                USING ERRCODE = '23514';
        END IF;
    ELSIF NEW.delivery_updated_at IS DISTINCT FROM OLD.delivery_updated_at THEN
        RAISE EXCEPTION 'auth_challenge: l''ora della consegna cambia solo con lo stato'
            USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""


def _sostituisci_check(tabella: str, nome: str, espressione: str, *, valido: bool = True) -> None:
    op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {nome}")
    op.execute(
        f"ALTER TABLE {tabella} ADD CONSTRAINT {nome} CHECK ({espressione})"
        + ("" if valido else " NOT VALID")
    )


def upgrade() -> None:
    # --- account: email verificata ----------------------------------------------------------------
    op.execute("ALTER TABLE account ADD COLUMN verified_email text, ADD COLUMN email_verified_at timestamptz")
    op.execute(
        "ALTER TABLE account ADD CONSTRAINT account_verified_email_forma CHECK (verified_email IS NULL OR "
        f"(verified_email = lower(verified_email) AND length(verified_email) <= 254 "
        f"AND verified_email ~ '{FORMA_EMAIL}'))"
    )
    op.execute(
        "ALTER TABLE account ADD CONSTRAINT account_email_coerente "
        "CHECK ((verified_email IS NULL) = (email_verified_at IS NULL))"
    )
    op.execute(
        "CREATE UNIQUE INDEX account_verified_email_key ON account (tenant_id, verified_email) "
        "WHERE verified_email IS NOT NULL AND status <> 'disattivato'"
    )
    # Scrittura diretta delle due colonne vietata al runtime: solo la funzione minima.
    op.execute("REVOKE INSERT, UPDATE ON account FROM hcm_runtime")
    op.execute(f"GRANT INSERT ({COLONNE_ACCOUNT}) ON account TO hcm_runtime")
    op.execute(f"GRANT UPDATE ({COLONNE_ACCOUNT}) ON account TO hcm_runtime")
    op.execute(
        """
        CREATE FUNCTION auth_email_imposta(p_account uuid, p_email text, p_now timestamptz)
        RETURNS boolean @DEFINER@ AS $$
        DECLARE v_t uuid := public.auth_contesto();
        BEGIN
            IF p_email IS NULL THEN
                RAISE EXCEPTION 'auth: email assente' USING ERRCODE = '22023';
            END IF;
            UPDATE public.account SET verified_email = p_email, email_verified_at = p_now
            WHERE tenant_id = v_t AND id = p_account AND status <> 'disattivato';
            RETURN FOUND;
        END
        $$
        """.replace("@DEFINER@", DEFINER)
    )
    op.execute(f"REVOKE ALL ON FUNCTION {FIRMA} FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION {FIRMA} TO hcm_runtime")

    # --- auth_challenge: link di recupero e di verifica -------------------------------------------
    op.execute(
        "ALTER TABLE auth_challenge ADD COLUMN email_digest bytea, ADD COLUMN pending_email text, "
        "ADD COLUMN delivery_state text, ADD COLUMN delivery_updated_at timestamptz"
    )
    _sostituisci_check("auth_challenge", "auth_challenge_kind_check", f"kind IN {TIPI_SFIDA}")
    op.execute(
        "ALTER TABLE auth_challenge "
        "ADD CONSTRAINT auth_challenge_email_digest_forma CHECK (octet_length(email_digest) = 32), "
        "ADD CONSTRAINT auth_challenge_digest_solo_recupero "
        "CHECK ((kind = 'recovery') = (email_digest IS NOT NULL)), "
        "ADD CONSTRAINT auth_challenge_pending_email_forma CHECK (pending_email IS NULL OR "
        f"(pending_email = lower(pending_email) AND length(pending_email) <= 254 "
        f"AND pending_email ~ '{FORMA_EMAIL}')), "
        "ADD CONSTRAINT auth_challenge_pending_solo_verifica "
        "CHECK ((kind = 'email_verification') = (pending_email IS NOT NULL)), "
        "ADD CONSTRAINT auth_challenge_consegna_stato "
        "CHECK (delivery_state IS NULL OR delivery_state IN ('in_coda', 'inviato', 'fallito')), "
        "ADD CONSTRAINT auth_challenge_consegna_solo_email "
        "CHECK ((kind IN ('recovery', 'email_verification')) = (delivery_state IS NOT NULL)), "
        "ADD CONSTRAINT auth_challenge_consegna_ora "
        "CHECK ((delivery_state IS NULL) = (delivery_updated_at IS NULL))"
    )
    op.execute(INVARIANTI_DOPO)

    # --- contatori e avvisi ------------------------------------------------------------------------
    _sostituisci_check("auth_throttle", "auth_throttle_kind_check", f"kind IN {TIPI_CONTATORE}")
    _sostituisci_check("security_alert", "security_alert_rule_code_check", f"rule_code IN {REGOLE}")


def downgrade() -> None:
    # Dati transitori dei tipi nuovi (il runtime non cancella: qui agisce il proprietario, soggetto a RLS
    # FORCE; per questo si imposta il contesto di ogni azienda).
    op.execute(
        """
        DO $$
        DECLARE v_t uuid;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                DELETE FROM public.auth_challenge WHERE kind IN ('recovery', 'email_verification');
                DELETE FROM public.auth_throttle
                    WHERE kind IN ('recovery_key', 'recovery_origin', 'email_send');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
        END
        $$
        """
    )
    # Il registro e immutabile: l'avviso D9 resta, il CHECK torna a quello di 0012 solo per le righe nuove.
    _sostituisci_check(
        "security_alert", "security_alert_rule_code_check", f"rule_code IN {REGOLE_PRIMA}", valido=False
    )
    _sostituisci_check("auth_throttle", "auth_throttle_kind_check", f"kind IN {TIPI_CONTATORE_PRIMA}")
    op.execute(INVARIANTI_PRIMA)
    for vincolo in (
        "auth_challenge_consegna_ora",
        "auth_challenge_consegna_solo_email",
        "auth_challenge_consegna_stato",
        "auth_challenge_pending_solo_verifica",
        "auth_challenge_pending_email_forma",
        "auth_challenge_digest_solo_recupero",
        "auth_challenge_email_digest_forma",
    ):
        op.execute(f"ALTER TABLE auth_challenge DROP CONSTRAINT {vincolo}")
    _sostituisci_check("auth_challenge", "auth_challenge_kind_check", f"kind IN {TIPI_SFIDA_PRIMA}")
    op.execute(
        "ALTER TABLE auth_challenge DROP COLUMN delivery_updated_at, DROP COLUMN delivery_state, "
        "DROP COLUMN pending_email, DROP COLUMN email_digest"
    )

    op.execute(f"DROP FUNCTION {FIRMA}")
    op.execute("DROP INDEX account_verified_email_key")
    op.execute("REVOKE INSERT, UPDATE ON account FROM hcm_runtime")  # toglie anche i privilegi a colonne
    op.execute("GRANT INSERT, UPDATE ON account TO hcm_runtime")  # come 0005; il DELETE e gia revocato
    op.execute("ALTER TABLE account DROP CONSTRAINT account_email_coerente")
    op.execute("ALTER TABLE account DROP CONSTRAINT account_verified_email_forma")
    op.execute("ALTER TABLE account DROP COLUMN email_verified_at, DROP COLUMN verified_email")
