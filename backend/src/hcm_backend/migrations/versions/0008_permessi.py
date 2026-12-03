"""Eccezioni individuali di permesso e deleghe (W-SEC-001).

REQ-SEC-001, CA-SEC-001-01; HCM-04 SEC-POL-001 (nessun ruolo custom ne delega temporanea automatica) e
SEC-POL-003 (limiti non delegabili); HCM-07 DAT-003 (FK composte), DAT-019 (RLS fail closed).

- `permission_exception`: una eccezione individuale per account, chiave di permesso e sede. `effect` e `allow`
  o `deny`; `scope_site_id` NULL significa "tutte le sedi" ed e ammesso solo per `deny` (CHECK). Nessuna
  scadenza e nessun inizio futuro: `effective_from` e l'ora del server (il trigger rifiuta il futuro). La
  appartenenza della chiave al catalogo e verificata dal codice (`permessi.CATALOGO`), non dal database: il
  CHECK ne fissa solo la forma. Unica per (azienda, account, chiave, sede) finche attiva (`NULLS NOT
  DISTINCT`: due "tutte le sedi" non coesistono).
- `delegation`: delega `gdpr` o `configurazione` a un amministrativo, sempre per sede (`site_id NOT NULL`).
  Unica per (azienda, account, tipo, sede) finche attiva.
- Entrambe: `tenant_id NOT NULL` con FK verso `tenant`, RLS abilitata e forzata, UNA policy FOR ALL con
  USING e WITH CHECK sull'espressione di 0006/0007, UNIQUE (tenant_id, id), FK composte (tenant_id, x),
  CHECK di coerenza di `revoked_at`/`revoked_by`, CHECK `granted_by <> account_id` (nessuno concede a se
  stesso).
- Trigger (difesa in profondita: il backend non e l'unica barriera): all'INSERT il bersaglio deve essere un
  amministrativo (per le eccezioni anche un operatore, mai un D), non disattivato, con la sede fra i suoi
  ambiti attivi (se indicata), e chi concede un D attivo; all'UPDATE e ammessa solo la revoca (`revoked_at`
  e `revoked_by` da NULL a un valore, nient'altro cambia), con `revoked_by` un D attivo oppure un A attivo
  e `revoked_at` non nel futuro. L'A compare solo perche togliere una sede a un account revoca nella stessa
  transazione allow e deleghe di quella sede (riduzione dei soli permessi): all'A il trigger ammette solo la
  revoca di una riduzione (delega o `allow`, mai un `deny`) e solo se il bersaglio non ha piu un ambito
  attivo su quella sede; mai a un O. Un CHECK impone `revoked_at` >= inizio della voce. Il rifiuto per
  "concedente o revocante non piu attivo" porta HINT `concedente_non_attivo` (il backend lo mappa a 401).
  Nessuna funzione SECURITY DEFINER: i trigger leggono `account` col ruolo e il contesto del chiamante,
  quindi senza contesto tenant non trovano il bersaglio e rifiutano (fail closed).
- Il runtime non cancella (REVOKE DELETE sopra i privilegi predefiniti di 0005): la revoca e un UPDATE.

Rollback: `downgrade` elimina le due tabelle e le due funzioni dei trigger e quindi eccezioni e deleghe
concesse (storico incluso): chi aveva un permesso ridotto da un `deny` lo riacquista. Solo su ambienti di
prova o dopo un backup e dopo aver registrato le eccezioni attive. Nessuna tabella precedente e toccata.

Revision ID: 0008
Revises: 0007
"""

from __future__ import annotations

from alembic import op

revision = "0008"
down_revision = "0007"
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


def _funzione(tabella: str, ruoli_bersaglio: str, colonne: str, sede: str, riduzione_a: str) -> None:
    """Trigger BEFORE INSERT OR UPDATE: bersaglio ammesso e concedente D attivo; poi solo la revoca."""
    op.execute(
        f"""
        CREATE FUNCTION {tabella}_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE
            ruolo_bersaglio text;
            stato_bersaglio text;
            ruolo_concedente text;
            stato_concedente text;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT role_code, status INTO ruolo_bersaglio, stato_bersaglio FROM account
                    WHERE tenant_id = NEW.tenant_id AND id = NEW.account_id;
                IF ruolo_bersaglio IS NULL OR ruolo_bersaglio NOT IN ({ruoli_bersaglio}) THEN
                    RAISE EXCEPTION '{tabella}: bersaglio non ammesso' USING ERRCODE = '23514';
                END IF;
                IF stato_bersaglio = 'disattivato' THEN
                    RAISE EXCEPTION '{tabella}: bersaglio disattivato' USING ERRCODE = '23514';
                END IF;
                IF NEW.{sede} IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM account_site_scope
                    WHERE tenant_id = NEW.tenant_id AND account_id = NEW.account_id
                      AND site_id = NEW.{sede} AND revoked_at IS NULL
                ) THEN
                    RAISE EXCEPTION '{tabella}: sede fuori dagli ambiti' USING ERRCODE = '23514';
                END IF;
                SELECT role_code, status INTO ruolo_concedente, stato_concedente FROM account
                    WHERE tenant_id = NEW.tenant_id AND id = NEW.granted_by;
                IF ruolo_concedente IS DISTINCT FROM 'direzione' OR stato_concedente IS DISTINCT FROM 'attivo'
                THEN
                    RAISE EXCEPTION '{tabella}: solo un D attivo concede'
                        USING ERRCODE = '23514', HINT = 'concedente_non_attivo';
                END IF;
                IF NEW.revoked_at IS NOT NULL OR NEW.revoked_by IS NOT NULL THEN
                    RAISE EXCEPTION '{tabella}: si inserisce solo una voce attiva' USING ERRCODE = '23514';
                END IF;
                IF NEW.{colonne} > now() THEN
                    RAISE EXCEPTION '{tabella}: nessun inizio futuro' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.revoked_at IS NOT NULL
               OR NEW.revoked_at IS NULL OR NEW.revoked_by IS NULL
               OR to_jsonb(NEW) - 'revoked_at' - 'revoked_by' IS DISTINCT FROM
                  to_jsonb(OLD) - 'revoked_at' - 'revoked_by'
            THEN
                RAISE EXCEPTION '{tabella}: solo la revoca e ammessa' USING ERRCODE = '23514';
            END IF;
            SELECT role_code, status INTO ruolo_concedente, stato_concedente FROM account
                WHERE tenant_id = NEW.tenant_id AND id = NEW.revoked_by;
            IF stato_concedente IS DISTINCT FROM 'attivo' OR ruolo_concedente IS NULL THEN
                RAISE EXCEPTION '{tabella}: il revocante non e attivo'
                    USING ERRCODE = '23514', HINT = 'concedente_non_attivo';
            END IF;
            IF NOT (ruolo_concedente = 'direzione'
                    OR (ruolo_concedente = 'amministrativo' AND {riduzione_a}
                        AND NOT EXISTS (
                            SELECT 1 FROM account_site_scope
                            WHERE tenant_id = NEW.tenant_id AND account_id = NEW.account_id
                              AND site_id = OLD.{sede} AND revoked_at IS NULL)))
            THEN
                RAISE EXCEPTION '{tabella}: revoca non ammessa a questo account' USING ERRCODE = '23514';
            END IF;
            IF NEW.revoked_at > now() THEN
                RAISE EXCEPTION '{tabella}: nessuna revoca futura' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """  # noqa: S608 (nomi di tabella e colonna fissi nel codice, mai input)
    )
    op.execute(
        f"CREATE TRIGGER {tabella}_invarianti BEFORE INSERT OR UPDATE ON {tabella} "
        f"FOR EACH ROW EXECUTE FUNCTION {tabella}_invarianti()"
    )


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE permission_exception (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            permission_key text NOT NULL
                CHECK (permission_key ~ '^[a-z][a-z0-9_]*(\\.[a-z][a-z0-9_]*)+$'
                       AND length(permission_key) <= 80),
            scope_site_id uuid,
            effect text NOT NULL CHECK (effect IN ('allow', 'deny')),
            effective_from timestamptz NOT NULL DEFAULT now(),
            granted_by uuid NOT NULL,
            revoked_at timestamptz,
            revoked_by uuid,
            CONSTRAINT permission_exception_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT permission_exception_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT permission_exception_site_fk FOREIGN KEY (tenant_id, scope_site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT permission_exception_granted_by_fk FOREIGN KEY (tenant_id, granted_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT permission_exception_revoked_by_fk FOREIGN KEY (tenant_id, revoked_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT permission_exception_revoca_coerente
                CHECK ((revoked_at IS NULL) = (revoked_by IS NULL)),
            CONSTRAINT permission_exception_no_auto_concessione CHECK (granted_by <> account_id),
            CONSTRAINT permission_exception_revoca_dopo_inizio
                CHECK (revoked_at IS NULL OR revoked_at >= effective_from),
            CONSTRAINT permission_exception_allow_per_sede
                CHECK (effect = 'deny' OR scope_site_id IS NOT NULL)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX permission_exception_attiva_key "
        "ON permission_exception (tenant_id, account_id, permission_key, scope_site_id) "
        "NULLS NOT DISTINCT WHERE revoked_at IS NULL"
    )
    op.execute(
        "CREATE INDEX permission_exception_account_idx ON permission_exception (tenant_id, account_id) "
        "WHERE revoked_at IS NULL"
    )
    _protezione("permission_exception")
    _funzione(
        "permission_exception",
        "'amministrativo', 'operatore'",
        "effective_from",
        "scope_site_id",
        "OLD.effect = 'allow'",
    )

    op.execute(
        """
        CREATE TABLE delegation (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            account_id uuid NOT NULL,
            kind text NOT NULL CHECK (kind IN ('gdpr', 'configurazione')),
            site_id uuid NOT NULL,
            granted_by uuid NOT NULL,
            granted_at timestamptz NOT NULL DEFAULT now(),
            revoked_at timestamptz,
            revoked_by uuid,
            CONSTRAINT delegation_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT delegation_account_fk FOREIGN KEY (tenant_id, account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT delegation_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT delegation_granted_by_fk FOREIGN KEY (tenant_id, granted_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT delegation_revoked_by_fk FOREIGN KEY (tenant_id, revoked_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT delegation_revoca_coerente CHECK ((revoked_at IS NULL) = (revoked_by IS NULL)),
            CONSTRAINT delegation_no_auto_concessione CHECK (granted_by <> account_id),
            CONSTRAINT delegation_revoca_dopo_inizio CHECK (revoked_at IS NULL OR revoked_at >= granted_at)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX delegation_attiva_key "
        "ON delegation (tenant_id, account_id, kind, site_id) WHERE revoked_at IS NULL"
    )
    op.execute(
        "CREATE INDEX delegation_account_idx ON delegation (tenant_id, account_id) WHERE revoked_at IS NULL"
    )
    _protezione("delegation")
    _funzione("delegation", "'amministrativo'", "granted_at", "site_id", "true")

    # I privilegi predefiniti di 0005 darebbero DML completo al runtime: le voci non si cancellano mai, si
    # revocano (UPDATE, ristretto dal trigger).
    op.execute("REVOKE DELETE ON permission_exception, delegation FROM hcm_runtime")


def downgrade() -> None:
    op.execute("DROP TABLE delegation")  # elimina anche il trigger
    op.execute("DROP FUNCTION delegation_invarianti()")
    op.execute("DROP TABLE permission_exception")
    op.execute("DROP FUNCTION permission_exception_invarianti()")
