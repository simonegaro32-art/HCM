"""Sessioni persistenti (W-SEC-004; REQ-SEC-004, CA-SEC-004-01; HCM-04 SEC-POL-010/011; HCM-07 `session`).

Tabella `session` (tenant-scoped): una riga per accesso completato, con `tenant_id NOT NULL` e FK verso
`tenant`, RLS abilitata e forzata, UNA policy FOR ALL con USING e WITH CHECK sull'espressione di 0006, FK
composta `(tenant_id, account_id)` verso `account`, UNIQUE `(tenant_id, id)`.

- Il refresh token non e mai nel database: solo il digest SHA-256 corrente (`refresh_digest`) e il
  precedente (`previous_refresh_digest`, con `rotated_at`) per la tolleranza di 60 s della rotazione e il
  rilevamento del riuso. `refresh_generation` cresce di uno a ogni rotazione.
- `auth_revision` e quella dell'account all'emissione: una revisione diversa invalida la sessione (verifica a
  ogni richiesta nella rilettura dell'attore).
- Scadenza assoluta `absolute_expires_at` (30 giorni, SEC-POL-010: nessun timeout di inattivita); non si
  estende mai. `last_activity_at` e solo informativo (aggiornato al massimo ogni 5 minuti).
- Revoca: `revoked_at`, `revoked_reason` (codice fisso) e `revoked_by`; una revoca non si annulla.
- Nessun `device_id` (residuo: serve un identificativo di dispositivo deciso da W-APP-011).

Privilegi: al runtime SELECT, INSERT, UPDATE (nessun DELETE: la storia delle sessioni resta per l'audit).
Il ruolo di manutenzione non ha privilegi sulla tabella.

Trigger `session_invarianti` (BEFORE UPDATE): identita, tipo di client, emissione e scadenza assoluta non
cambiano mai; `auth_revision` e la generazione non diminuiscono (la generazione avanza al massimo di uno);
una sessione revocata non cambia piu. Un UPDATE ignora cosi ogni tentativo di estendere la scadenza.

Rollback: `downgrade` elimina trigger, funzione e tabella; le sessioni si perdono (tutti gli utenti devono
accedere di nuovo). Nessuna tabella precedente e toccata.

Revision ID: 0011
Revises: 0010
"""

from __future__ import annotations

from alembic import op

revision = "0011"
down_revision = "0010"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE session (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            client_kind text NOT NULL CHECK (client_kind IN ('web', 'android')),
            device_label text CHECK (device_label IS NULL OR length(device_label) BETWEEN 1 AND 80),
            auth_revision bigint NOT NULL CHECK (auth_revision >= 1),
            refresh_digest bytea NOT NULL CHECK (octet_length(refresh_digest) = 32),
            refresh_generation integer NOT NULL DEFAULT 1 CHECK (refresh_generation >= 1),
            previous_refresh_digest bytea CHECK (octet_length(previous_refresh_digest) = 32),
            rotated_at timestamptz,
            issued_at timestamptz NOT NULL,
            absolute_expires_at timestamptz NOT NULL,
            last_activity_at timestamptz NOT NULL,
            revoked_at timestamptz,
            revoked_reason text CHECK (
                revoked_reason IN ('logout', 'user_revoke', 'revoke_others', 'refresh_reuse', 'admin')
            ),
            revoked_by uuid,
            CONSTRAINT session_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT session_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT session_revoked_by_fk FOREIGN KEY (tenant_id, revoked_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT session_scadenza CHECK (absolute_expires_at > issued_at),
            CONSTRAINT session_revoca_coerente CHECK (
                (revoked_at IS NULL AND revoked_reason IS NULL AND revoked_by IS NULL)
                OR (revoked_at IS NOT NULL AND revoked_reason IS NOT NULL)
            ),
            CONSTRAINT session_precedente_coerente CHECK (
                (previous_refresh_digest IS NULL) = (rotated_at IS NULL)
            )
        )
        """
    )
    op.execute("ALTER TABLE session ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE session FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY session_tenant ON session "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute(
        "CREATE INDEX session_attive_idx ON session (tenant_id, account_id, issued_at DESC) "
        "WHERE revoked_at IS NULL"
    )
    op.execute("REVOKE DELETE ON session FROM hcm_runtime")
    op.execute("REVOKE ALL ON session FROM hcm_maintenance")
    op.execute(
        """
        CREATE FUNCTION session_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF (NEW.id, NEW.tenant_id, NEW.account_id, NEW.client_kind, NEW.device_label, NEW.issued_at,
                NEW.absolute_expires_at)
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.account_id, OLD.client_kind, OLD.device_label, OLD.issued_at,
                OLD.absolute_expires_at)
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
               AND (NEW.revoked_at, NEW.revoked_reason, NEW.revoked_by, NEW.refresh_digest,
                    NEW.refresh_generation, NEW.auth_revision)
                   IS DISTINCT FROM
                   (OLD.revoked_at, OLD.revoked_reason, OLD.revoked_by, OLD.refresh_digest,
                    OLD.refresh_generation, OLD.auth_revision)
            THEN
                RAISE EXCEPTION 'session: una sessione revocata non cambia' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER session_invarianti BEFORE UPDATE ON session "
        "FOR EACH ROW EXECUTE FUNCTION session_invarianti()"
    )


def downgrade() -> None:
    op.execute("DROP TABLE session")  # elimina anche trigger e indice
    op.execute("DROP FUNCTION session_invarianti()")
