"""Gestione account: account, ambiti per sede, credenziale e storico degli stati (W-SEC-002).

REQ-SEC-002, HCM-07 DAT-003 (FK composte), DAT-019 (RLS fail closed); HCM-04 SEC-POL-006..007.

- Ogni tabella ha `tenant_id NOT NULL` con FK verso `tenant`, RLS abilitata e forzata, UNA policy FOR ALL con
  USING e WITH CHECK sull'espressione di 0006, UNIQUE (tenant_id, id) e FK composte (tenant_id, x).
- `account`: ruolo (D/A/O) immutabile e stato `disattivato` terminale, garantiti anche da un trigger
  (difesa in profondita': il backend non e l'unica barriera). `username_normalized` e gia normalizzato dal
  backend (NFKC, casefold, charset `[a-z0-9._-]`, 3-64 caratteri); il CHECK impedisce valori non normalizzati.
- `account_site_scope`: la revoca e un `revoked_at` (storico conservato); il runtime non cancella.
- `credential`: hash Argon2id, mai in risposte o proiezioni; il runtime non cancella.
- `account_status_event`: append-only, il runtime non aggiorna ne cancella (REVOKE sopra i privilegi
  predefiniti di 0005).
- Esclusi (altri pacchetti): operator_id (M05), email verificata (W-SEC-005), eccezioni di permesso e deleghe
  (W-SEC-001), TOTP, sessioni, dispositivi (W-SEC-003/004).

Rollback: `downgrade` elimina le quattro tabelle e le due funzioni dei trigger e quindi gli account e il loro
storico: solo su ambienti di prova o dopo un backup. Nessuna tabella precedente e toccata.

Revision ID: 0007
Revises: 0006
"""

from __future__ import annotations

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLE = ("account", "account_site_scope", "credential", "account_status_event")


def _protezione(tabella: str) -> None:
    op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabella}_tenant ON {tabella} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE account (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            username_normalized text NOT NULL CHECK (username_normalized ~ '^[a-z0-9][a-z0-9._-]{2,63}$'),
            display_name text NOT NULL CHECK (display_name <> '' AND length(display_name) <= 120),
            role_code text NOT NULL CHECK (role_code IN ('direzione', 'amministrativo', 'operatore')),
            status text NOT NULL DEFAULT 'in_attesa'
                CHECK (status IN ('in_attesa', 'attivo', 'sospeso', 'disattivato')),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            auth_revision bigint NOT NULL DEFAULT 1 CHECK (auth_revision >= 1),
            created_at timestamptz NOT NULL DEFAULT now(),
            created_by uuid,
            updated_at timestamptz NOT NULL DEFAULT now(),
            updated_by uuid,
            CONSTRAINT account_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT account_tenant_username_key UNIQUE (tenant_id, username_normalized),
            CONSTRAINT account_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT account_updated_by_fk FOREIGN KEY (tenant_id, updated_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    _protezione("account")
    # Invarianti dell'anagrafica anche contro scritture dirette: tenant e ruolo non cambiano, e
    # `disattivato` e terminale.
    op.execute(
        """
        CREATE FUNCTION account_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.tenant_id <> OLD.tenant_id THEN
                RAISE EXCEPTION 'account: tenant_id immutabile' USING ERRCODE = '23514';
            END IF;
            IF NEW.role_code <> OLD.role_code THEN
                RAISE EXCEPTION 'account: role_code immutabile' USING ERRCODE = '23514';
            END IF;
            IF OLD.status = 'disattivato' AND NEW.status <> 'disattivato' THEN
                RAISE EXCEPTION 'account: disattivato e terminale' USING ERRCODE = '23514';
            END IF;
            IF NEW.version < OLD.version OR NEW.auth_revision < OLD.auth_revision THEN
                RAISE EXCEPTION 'account: version e auth_revision non diminuiscono' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER account_invarianti BEFORE UPDATE ON account "
        "FOR EACH ROW EXECUTE FUNCTION account_invarianti()"
    )

    op.execute(
        """
        CREATE TABLE account_site_scope (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            site_id uuid NOT NULL,
            granted_at timestamptz NOT NULL DEFAULT now(),
            granted_by uuid NOT NULL,
            revoked_at timestamptz,
            revoked_by uuid,
            CONSTRAINT account_site_scope_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT account_site_scope_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT account_site_scope_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT account_site_scope_granted_by_fk FOREIGN KEY (tenant_id, granted_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT account_site_scope_revoked_by_fk FOREIGN KEY (tenant_id, revoked_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT account_site_scope_revoca_coerente CHECK ((revoked_at IS NULL) = (revoked_by IS NULL))
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX account_site_scope_attivo_key "
        "ON account_site_scope (tenant_id, account_id, site_id) WHERE revoked_at IS NULL"
    )
    _protezione("account_site_scope")
    # Un ambito si revoca (revoked_at e revoked_by da NULL a un valore) e basta: nessun'altra colonna cambia
    # e una revoca non si modifica ne si annulla.
    op.execute(
        """
        CREATE FUNCTION account_site_scope_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.revoked_at IS NOT NULL
               OR NEW.revoked_at IS NULL OR NEW.revoked_by IS NULL
               OR (NEW.id, NEW.tenant_id, NEW.account_id, NEW.site_id, NEW.granted_at, NEW.granted_by)
                  IS DISTINCT FROM
                  (OLD.id, OLD.tenant_id, OLD.account_id, OLD.site_id, OLD.granted_at, OLD.granted_by)
            THEN
                RAISE EXCEPTION 'account_site_scope: solo la revoca e ammessa' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER account_site_scope_invarianti BEFORE UPDATE ON account_site_scope "
        "FOR EACH ROW EXECUTE FUNCTION account_site_scope_invarianti()"
    )

    op.execute(
        """
        CREATE TABLE credential (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            password_hash text NOT NULL CHECK (password_hash <> ''),
            algorithm_params text NOT NULL CHECK (algorithm_params <> ''),
            must_change boolean NOT NULL,
            temp_expires_at timestamptz,
            changed_at timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT credential_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT credential_tenant_account_key UNIQUE (tenant_id, account_id),
            CONSTRAINT credential_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT credential_scadenza_temporanea CHECK (NOT must_change OR temp_expires_at IS NOT NULL)
        )
        """
    )
    _protezione("credential")

    op.execute(
        """
        CREATE TABLE account_status_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            from_status text CHECK (from_status IN ('in_attesa', 'attivo', 'sospeso', 'disattivato')),
            to_status text NOT NULL CHECK (to_status IN ('in_attesa', 'attivo', 'sospeso', 'disattivato')),
            reason_code text NOT NULL CHECK (reason_code ~ '^[a-z][a-z_]{2,39}$'),
            reason_note text CHECK (length(reason_note) <= 500),
            actor_account_id uuid NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT now(),
            correlation_id text NOT NULL,
            CONSTRAINT account_status_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT account_status_event_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT account_status_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    _protezione("account_status_event")
    op.execute(
        "CREATE INDEX account_status_event_account_idx ON account_status_event (tenant_id, account_id)"
    )

    # I privilegi predefiniti di 0005 darebbero DML completo al runtime: storico e credenziali non si
    # cancellano, lo storico degli stati non si modifica.
    op.execute("REVOKE DELETE ON account, account_site_scope, credential FROM hcm_runtime")
    op.execute("REVOKE UPDATE, DELETE ON account_status_event FROM hcm_runtime")


def downgrade() -> None:
    op.execute("DROP TABLE account_status_event")
    op.execute("DROP TABLE credential")
    op.execute("DROP TABLE account_site_scope")  # elimina anche il trigger
    op.execute("DROP FUNCTION account_site_scope_invarianti()")
    op.execute("DROP TABLE account")  # elimina anche il trigger
    op.execute("DROP FUNCTION account_invarianti()")
