"""Titolo offline: dispositivo e autorizzazione offline (W-OFF-003; REQ-OFF-003, CA-OFF-003-01).

HCM-07 `device` e `offline_grant`; HCM-04 SEC-POL-013; DEC-28, DEC-31.

Scadenza e revoca sono condizioni DISTINTE: `expires_at` e immutabile e non si estende mai; la revoca e un
fatto registrato (`revoked_at`, `revoked_reason`) che non si annulla. Un titolo scaduto resta scaduto per
sempre; uno nuovo e una riga nuova con un altro `id`.

Tabella `device` (tenant-scoped): l'installazione dell'app (`app_instance_id`, uuid generato dall'app, non
un'impronta del telefono), una riga per `(azienda, account, installazione)`. Solo `android`. `revoked_at` e
`revoked_reason` passano da NULL a un valore una volta sola; su un dispositivo revocato nessuna colonna cambia
piu (trigger `device_invarianti`).

Tabella `offline_grant` (tenant-scoped): un titolo per dispositivo e sede, `expires_at` entro 24 ore da
`issued_at` (CHECK, DEC-28), `revocation_version` = `auth_revision` dell'account all'emissione. Motivi di
revoca: session, device, account, scope, superseded, tenant. FK composte `(tenant_id, X)` verso account, sede
e sessione e `(tenant_id, account_id, device_id)` verso il dispositivo: titolo, dispositivo e account non
possono divergere ne uscire dall'azienda. Il trigger `offline_grant_invarianti` (INSERT) verifica che la
sessione appartenga all'account del titolo; (UPDATE) identita, emissione, scadenza e versione non cambiano,
la revoca e solo NULL -> valore e dopo la revoca nulla cambia.

RLS: ENABLE + FORCE e una policy FOR ALL con USING e WITH CHECK sul tenant, come 0006/0011. Privilegi: al
runtime SELECT, INSERT, UPDATE (nessun DELETE: i titoli e i dispositivi restano per l'audit, Q7: nessuna
pulizia); il ruolo di manutenzione non ha privilegi.

Sessione e dispositivo: `session.device_id` (nullable, FK composta `(tenant_id, account_id, device_id)` verso
`device`, trigger `session_device_legame`: solo NULL -> valore). Il trigger INSERT di `offline_grant` rifiuta
dispositivo revocato, sessione revocata, `expires_at` oltre la scadenza assoluta della sessione e sessione
legata a un altro dispositivo. `device.revoked_reason` e un elenco chiuso (user, admin, account).

Rollback: `downgrade` elimina il legame `session.device_id` (colonna, FK, indice,
trigger), `offline_grant`, `device`, i trigger e le funzioni; dispositivi e titoli si perdono
(i telefoni rifanno l'handshake e ricevono titoli nuovi; i titoli gia emessi non sono piu
verificabili: il server non li riconosce piu, fail closed). Nessuna tabella precedente e toccata.

Revision ID: 0017
Revises: 0016
"""

from __future__ import annotations

from alembic import op

revision = "0017"
down_revision = "0016"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"


def _protezione(tabella: str) -> None:
    op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabella}_tenant ON {tabella} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute(f"REVOKE DELETE ON {tabella} FROM hcm_runtime")
    op.execute(f"REVOKE ALL ON {tabella} FROM hcm_maintenance")


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE device (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            app_instance_id uuid NOT NULL,
            platform text NOT NULL CHECK (platform IN ('android')),
            created_at timestamptz NOT NULL,
            last_seen_at timestamptz NOT NULL,
            revoked_at timestamptz,
            revoked_reason text CHECK (revoked_reason IN ('user', 'admin', 'account')),
            CONSTRAINT device_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT device_tenant_account_id_key UNIQUE (tenant_id, account_id, id),
            CONSTRAINT device_istanza_key UNIQUE (tenant_id, account_id, app_instance_id),
            CONSTRAINT device_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT device_revoca_coerente CHECK ((revoked_at IS NULL) = (revoked_reason IS NULL))
        )
        """
    )
    _protezione("device")
    op.execute(
        """
        CREATE FUNCTION device_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.revoked_at IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
                RAISE EXCEPTION 'device: un dispositivo revocato non cambia' USING ERRCODE = '23514';
            END IF;
            IF (NEW.id, NEW.tenant_id, NEW.account_id, NEW.app_instance_id, NEW.platform, NEW.created_at)
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.account_id, OLD.app_instance_id, OLD.platform, OLD.created_at)
            THEN
                RAISE EXCEPTION 'device: identita e creazione non cambiano' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER device_invarianti BEFORE UPDATE ON device "
        "FOR EACH ROW EXECUTE FUNCTION device_invarianti()"
    )

    op.execute(
        """
        CREATE TABLE offline_grant (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            device_id uuid NOT NULL,
            session_id uuid NOT NULL,
            scope_site_id uuid NOT NULL,
            issued_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,
            revocation_version bigint NOT NULL CHECK (revocation_version >= 1),
            revoked_at timestamptz,
            revoked_reason text CHECK (
                revoked_reason IN ('session', 'device', 'account', 'scope', 'superseded', 'tenant')
            ),
            CONSTRAINT offline_grant_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT offline_grant_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT offline_grant_device_fk FOREIGN KEY (tenant_id, account_id, device_id)
                REFERENCES device (tenant_id, account_id, id),
            CONSTRAINT offline_grant_session_fk FOREIGN KEY (tenant_id, session_id)
                REFERENCES session (tenant_id, id),
            CONSTRAINT offline_grant_site_fk FOREIGN KEY (tenant_id, scope_site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT offline_grant_durata CHECK (
                expires_at > issued_at AND expires_at - issued_at <= interval '24 hours'
            ),
            CONSTRAINT offline_grant_revoca_coerente CHECK ((revoked_at IS NULL) = (revoked_reason IS NULL))
        )
        """
    )
    _protezione("offline_grant")
    op.execute(
        "CREATE INDEX offline_grant_attivi_idx "
        "ON offline_grant (tenant_id, account_id, device_id, scope_site_id) "
        "WHERE revoked_at IS NULL"
    )
    op.execute("CREATE INDEX offline_grant_session_idx ON offline_grant (tenant_id, session_id)")
    op.execute("CREATE INDEX offline_grant_site_idx ON offline_grant (tenant_id, scope_site_id)")
    op.execute(
        """
        CREATE FUNCTION offline_grant_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            sessione record;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.revoked_at IS NOT NULL THEN
                    RAISE EXCEPTION 'offline_grant: un titolo nasce non revocato' USING ERRCODE = '23514';
                END IF;
                SELECT s.account_id, s.revoked_at, s.absolute_expires_at, s.device_id
                INTO sessione FROM session s WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.session_id;
                IF NOT FOUND OR sessione.account_id <> NEW.account_id THEN
                    RAISE EXCEPTION 'offline_grant: la sessione non e dell''account del titolo'
                        USING ERRCODE = '23514';
                END IF;
                IF sessione.revoked_at IS NOT NULL THEN
                    RAISE EXCEPTION 'offline_grant: la sessione e revocata' USING ERRCODE = '23514';
                END IF;
                IF NEW.expires_at > sessione.absolute_expires_at THEN
                    RAISE EXCEPTION 'offline_grant: il titolo non supera la scadenza assoluta della sessione'
                        USING ERRCODE = '23514';
                END IF;
                IF sessione.device_id IS NOT NULL AND sessione.device_id <> NEW.device_id THEN
                    RAISE EXCEPTION 'offline_grant: la sessione e legata a un altro dispositivo'
                        USING ERRCODE = '23514';
                END IF;
                IF EXISTS (
                    SELECT 1 FROM device d WHERE d.tenant_id = NEW.tenant_id AND d.id = NEW.device_id
                    AND d.revoked_at IS NOT NULL
                ) THEN
                    RAISE EXCEPTION 'offline_grant: il dispositivo e revocato' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.revoked_at IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
                RAISE EXCEPTION 'offline_grant: un titolo revocato non cambia' USING ERRCODE = '23514';
            END IF;
            IF (NEW.id, NEW.tenant_id, NEW.account_id, NEW.device_id, NEW.session_id, NEW.scope_site_id,
                NEW.issued_at, NEW.expires_at, NEW.revocation_version)
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.account_id, OLD.device_id, OLD.session_id, OLD.scope_site_id,
                OLD.issued_at, OLD.expires_at, OLD.revocation_version)
            THEN
                RAISE EXCEPTION 'offline_grant: identita, emissione e scadenza non cambiano'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER offline_grant_invarianti BEFORE INSERT OR UPDATE ON offline_grant "
        "FOR EACH ROW EXECUTE FUNCTION offline_grant_invarianti()"
    )
    # Legame sessione-dispositivo (HCM-07 `session.device_id`): nullable, FK composta, NULL -> valore.
    # I privilegi di `session` sono sulla tabella (0011): nessun GRANT di colonna da aggiungere.
    op.execute(
        "ALTER TABLE session ADD COLUMN device_id uuid, "
        "ADD CONSTRAINT session_device_fk FOREIGN KEY (tenant_id, account_id, device_id) "
        "REFERENCES device (tenant_id, account_id, id)"
    )
    op.execute(
        "CREATE INDEX session_device_idx ON session (tenant_id, device_id) WHERE device_id IS NOT NULL"
    )
    op.execute(
        """
        CREATE FUNCTION session_device_legame() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF OLD.device_id IS NOT NULL THEN
                RAISE EXCEPTION 'session: il legame con il dispositivo non cambia' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER session_device_legame BEFORE UPDATE OF device_id ON session "
        "FOR EACH ROW WHEN (OLD.device_id IS DISTINCT FROM NEW.device_id) "
        "EXECUTE FUNCTION session_device_legame()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER session_device_legame ON session")
    op.execute("DROP FUNCTION session_device_legame()")
    op.execute("ALTER TABLE session DROP COLUMN device_id")  # elimina anche FK e indice
    op.execute("DROP TABLE offline_grant")  # elimina anche trigger e indici
    op.execute("DROP FUNCTION offline_grant_invarianti()")
    op.execute("DROP TABLE device")
    op.execute("DROP FUNCTION device_invarianti()")
