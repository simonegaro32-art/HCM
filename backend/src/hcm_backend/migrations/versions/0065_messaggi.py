"""Messaggi fra operatori e ufficio (W-CHT-001, W-CHT-002, W-CHT-008, W-CHT-009, W-CHT-019; HCM-07 §12, DAT-015; DEC-172, DEC-173;
DoR M09 §4).

- `conversation` (T,S): di UN operatore in UNA sede. `sede`: con tutto l'ufficio di quella sede, una sola; `individuale`: con una
  persona dell'ufficio, una per coppia. Nessuna colonna verso visite, pazienti o richieste (REQ-CHT-009).
- `chat_message` (T,S): sola aggiunta, per chiunque. Il numero nella conversazione lo da il database, in fila, sotto il blocco della
  conversazione: chi legge fino a N non salta niente. `client_message_id` rende l'invio idempotente per autore.
- Chi scrive si controlla anche qui: l'operatore di quella conversazione, oppure una persona dell'ufficio attiva in quella sede (la
  sola persona scelta, se e individuale).
- `conversation_read_cursor` (T): fin dove ha letto ognuno. Non torna indietro e non supera l'ultimo messaggio.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono messaggi.

Revision ID: 0065
Revises: 0064
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0065"
down_revision = "0064"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TESTO_MASSIMO = 2000
CONVERSAZIONE, MESSAGGIO, LETTURA = "conversation", "chat_message", "conversation_read_cursor"
NUOVE = (CONVERSAZIONE, MESSAGGIO, LETTURA)


def _tabelle() -> None:
    op.execute(
        f"""
        CREATE TABLE {CONVERSAZIONE} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            kind text NOT NULL CHECK (kind IN ('sede', 'individuale')),
            operator_id uuid NOT NULL,
            office_account_id uuid,
            last_sequence bigint NOT NULL DEFAULT 0 CHECK (last_sequence >= 0),
            last_message_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT {CONVERSAZIONE}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {CONVERSAZIONE}_tenant_site_id_key UNIQUE (tenant_id, site_id, id),
            CONSTRAINT {CONVERSAZIONE}_ufficio CHECK ((kind = 'individuale') = (office_account_id IS NOT NULL)),
            CONSTRAINT {CONVERSAZIONE}_ultimo CHECK ((last_sequence = 0) = (last_message_at IS NULL)),
            CONSTRAINT {CONVERSAZIONE}_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT {CONVERSAZIONE}_operator_fk FOREIGN KEY (tenant_id, operator_id) REFERENCES operator (tenant_id, id),
            CONSTRAINT {CONVERSAZIONE}_office_fk FOREIGN KEY (tenant_id, office_account_id) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        f"CREATE UNIQUE INDEX {CONVERSAZIONE}_sede_key ON {CONVERSAZIONE} (tenant_id, site_id, operator_id) WHERE kind = 'sede'"
    )
    op.execute(
        f"CREATE UNIQUE INDEX {CONVERSAZIONE}_individuale_key ON {CONVERSAZIONE} (tenant_id, site_id, operator_id, office_account_id) "
        "WHERE kind = 'individuale'"
    )
    op.execute(
        f"CREATE INDEX {CONVERSAZIONE}_recenti_idx ON {CONVERSAZIONE} (tenant_id, site_id, last_message_at DESC)"
    )
    op.execute(f"CREATE INDEX {CONVERSAZIONE}_operatore_idx ON {CONVERSAZIONE} (tenant_id, operator_id)")
    op.execute(
        f"""
        CREATE TABLE {MESSAGGIO} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            conversation_id uuid NOT NULL,
            sequence bigint NOT NULL,
            author_account_id uuid NOT NULL,
            author_side text NOT NULL CHECK (author_side IN ('operatore', 'ufficio')),
            body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND {TESTO_MASSIMO} AND body = btrim(body, E' \\n\\t')),
            client_message_id uuid NOT NULL,
            device_id uuid,
            written_at timestamptz NOT NULL,
            sent_at timestamptz NOT NULL,
            CONSTRAINT {MESSAGGIO}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {MESSAGGIO}_sequence_key UNIQUE (tenant_id, conversation_id, sequence),
            CONSTRAINT {MESSAGGIO}_client_key UNIQUE (tenant_id, author_account_id, client_message_id),
            CONSTRAINT {MESSAGGIO}_istanti CHECK (written_at <= sent_at),
            CONSTRAINT {MESSAGGIO}_telefono CHECK ((author_side = 'operatore') = (device_id IS NOT NULL)),
            CONSTRAINT {MESSAGGIO}_conversation_fk FOREIGN KEY (tenant_id, site_id, conversation_id)
                REFERENCES {CONVERSAZIONE} (tenant_id, site_id, id),
            CONSTRAINT {MESSAGGIO}_author_fk FOREIGN KEY (tenant_id, author_account_id) REFERENCES account (tenant_id, id),
            CONSTRAINT {MESSAGGIO}_device_fk FOREIGN KEY (tenant_id, device_id) REFERENCES device (tenant_id, id)
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE {LETTURA} (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            conversation_id uuid NOT NULL,
            account_id uuid NOT NULL,
            last_seen_sequence bigint NOT NULL CHECK (last_seen_sequence > 0),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            PRIMARY KEY (tenant_id, conversation_id, account_id),
            CONSTRAINT {LETTURA}_conversation_fk FOREIGN KEY (tenant_id, conversation_id) REFERENCES {CONVERSAZIONE} (tenant_id, id),
            CONSTRAINT {LETTURA}_account_fk FOREIGN KEY (tenant_id, account_id) REFERENCES account (tenant_id, id)
        )
        """
    )


# DEFINER: l'applicazione non puo cambiare ne il numero ne l'ultimo messaggio di una conversazione. RLS FORCE vale anche qui.
FUNZIONI = (
    f"""
CREATE FUNCTION {CONVERSAZIONE}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.last_sequence <> 0 THEN
            RAISE EXCEPTION '{CONVERSAZIONE}: nasce senza messaggi' USING ERRCODE = '23514';
        END IF;
        IF NEW.office_account_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM public.account a WHERE a.tenant_id = NEW.tenant_id
                AND a.id = NEW.office_account_id AND a.role_code IN ('direzione', 'amministrativo')) THEN
            RAISE EXCEPTION '{CONVERSAZIONE}: serve una persona dell''ufficio' USING ERRCODE = '23514';
        END IF;
        RETURN NEW;
    END IF;
    IF (to_jsonb(NEW) - ARRAY['last_sequence', 'last_message_at']) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['last_sequence', 'last_message_at'])
        OR NEW.last_sequence <> OLD.last_sequence + 1 THEN
        RAISE EXCEPTION '{CONVERSAZIONE}: cambia solo con un messaggio nuovo' USING ERRCODE = '55000';
    END IF;
    RETURN NEW;
END
$$
""",
    f"""
CREATE FUNCTION {MESSAGGIO}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_c public.{CONVERSAZIONE}%ROWTYPE;
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION '{MESSAGGIO}: un messaggio inviato non si modifica' USING ERRCODE = '55000';
    END IF;
    UPDATE public.{CONVERSAZIONE} c SET last_sequence = c.last_sequence + 1, last_message_at = GREATEST(c.last_message_at, NEW.sent_at)
        WHERE c.tenant_id = NEW.tenant_id AND c.site_id = NEW.site_id AND c.id = NEW.conversation_id RETURNING c.* INTO v_c;
    IF NOT FOUND THEN
        RAISE EXCEPTION '{MESSAGGIO}: conversazione inesistente' USING ERRCODE = '23503';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.account a WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.author_account_id AND a.status = 'attivo'
            AND CASE NEW.author_side WHEN 'operatore' THEN a.role_code = 'operatore' AND a.operator_id = v_c.operator_id
                ELSE a.role_code IN ('direzione', 'amministrativo') AND (v_c.kind = 'sede' OR a.id = v_c.office_account_id)
                    AND EXISTS (SELECT 1 FROM public.account_site_scope s WHERE s.tenant_id = a.tenant_id AND s.account_id = a.id
                        AND s.site_id = v_c.site_id AND s.revoked_at IS NULL) END) THEN
        RAISE EXCEPTION '{MESSAGGIO}: chi scrive non fa parte della conversazione' USING ERRCODE = '23514';
    END IF;
    NEW.sequence := v_c.last_sequence;
    RETURN NEW;
END
$$
""",
    f"""
CREATE FUNCTION {LETTURA}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' AND ((NEW.tenant_id, NEW.conversation_id, NEW.account_id) IS DISTINCT FROM (OLD.tenant_id, OLD.conversation_id, OLD.account_id)
            OR NEW.last_seen_sequence < OLD.last_seen_sequence) THEN
        RAISE EXCEPTION '{LETTURA}: la lettura non torna indietro' USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.{CONVERSAZIONE} c WHERE c.tenant_id = NEW.tenant_id AND c.id = NEW.conversation_id
            AND c.last_sequence >= NEW.last_seen_sequence) THEN
        RAISE EXCEPTION '{LETTURA}: oltre l''ultimo messaggio' USING ERRCODE = '23514';
    END IF;
    NEW.updated_at := clock_timestamp();
    RETURN NEW;
END
$$
""",
)
PRIVILEGI = (
    f"INSERT (id, tenant_id, site_id, kind, operator_id, office_account_id) ON {CONVERSAZIONE}",
    f"INSERT (id, tenant_id, site_id, conversation_id, author_account_id, author_side, body, client_message_id, device_id, written_at, sent_at) ON {MESSAGGIO}",
    f"INSERT (tenant_id, conversation_id, account_id, last_seen_sequence), UPDATE (last_seen_sequence) ON {LETTURA}",
)


def upgrade() -> None:
    _tabelle()
    for sql in FUNZIONI:
        op.execute(sql)
    for tabella in NUOVE:
        op.execute(f"REVOKE ALL ON FUNCTION {tabella}_controllo() FROM PUBLIC")
        op.execute(
            f"CREATE TRIGGER {tabella}_controllo BEFORE INSERT OR UPDATE ON {tabella} FOR EACH ROW EXECUTE FUNCTION {tabella}_controllo()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_delete BEFORE DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION pianificazione_senza_cancellazione()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION pianificazione_senza_cancellazione()"
        )
        op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {tabella}_tenant ON {tabella} USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
        )
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_runtime, hcm_maintenance")
        op.execute(
            f"""
            DO $$
            DECLARE v_ruolo text;
            BEGIN
                FOREACH v_ruolo IN ARRAY ARRAY['hcm_retention', 'hcm_platform'] LOOP
                    IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = v_ruolo) THEN
                        EXECUTE format('REVOKE ALL ON {tabella} FROM %I', v_ruolo);
                    END IF;
                END LOOP;
            END
            $$
            """
        )
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
    for privilegio in PRIVILEGI:
        op.execute(f"GRANT {privilegio} TO hcm_runtime")


def downgrade() -> None:
    op.execute(f"LOCK TABLE public.{MESSAGGIO} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{MESSAGGIO});
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0065 rifiutato: esistono % messaggi fra operatori e ufficio; sono dati dell''azienda e non si '
                    'cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for tabella in reversed(NUOVE):
        op.execute(f"DROP TABLE {tabella}")
        op.execute(f"DROP FUNCTION {tabella}_controllo()")
