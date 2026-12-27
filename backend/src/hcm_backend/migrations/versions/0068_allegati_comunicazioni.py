"""Allegati dei messaggi e degli annunci (W-CHT-003, W-CHT-010; HCM-07 §12 `file_object`, `chat_message_attachment`,
`announcement_attachment`; DEC-181…184; DoR M09 §7).

- `communication_file` (T,S): chi ha caricato quale file, per quale sede. Contenuto e stato (quarantena, pulito, infetto) stanno in
  `tec_allegato`, con lo stesso id. Non cambia mai; si toglie solo se non e mai stato mandato.
- `communication_attachment` (T): il file dentro UN messaggio o UN annuncio, uno solo. Solo file puliti, della stessa sede e dello
  stesso autore.
- `attachment_count` su messaggi e annunci: dichiarato alla nascita. Il database accetta solo quel numero di allegati e lo controlla
  alla fine della transazione: a un messaggio inviato non se ne aggiunge uno dopo.
- Il testo di un messaggio puo mancare solo se c'e almeno un allegato e non e urgente.
- Nessuna colonna verso visite, pazienti o richieste.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono file caricati.

Revision ID: 0068
Revises: 0067
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0068"
down_revision = "0067"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
FILE, ALLEGATO = "communication_file", "communication_attachment"
NUOVE = (FILE, ALLEGATO)
PORTATORI = ("chat_message", "announcement")
MASSIMI = 5
NOME_MASSIMO = 120
BYTE_MASSIMI = 10 * 1024 * 1024
TIPI = (
    "image/jpeg",
    "image/png",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
)
TESTO = "char_length(body) BETWEEN 1 AND 2000 AND body = btrim(body, E' \\n\\t')"


def _tabelle() -> None:
    for tabella in PORTATORI:
        op.execute(
            f"ALTER TABLE {tabella} ADD COLUMN attachment_count smallint NOT NULL DEFAULT 0 "
            f"CONSTRAINT {tabella}_allegati CHECK (attachment_count BETWEEN 0 AND {MASSIMI})"
        )
    op.execute(
        "ALTER TABLE chat_message DROP CONSTRAINT chat_message_body_check, "
        f"ADD CONSTRAINT chat_message_body_check CHECK (({TESTO}) OR (body = '' AND attachment_count > 0 AND NOT urgent))"
    )
    op.execute(
        f"""
        CREATE TABLE {FILE} (
            id uuid PRIMARY KEY,
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            author_account_id uuid NOT NULL,
            client_file_id uuid NOT NULL,
            original_name text NOT NULL CHECK (char_length(original_name) BETWEEN 1 AND {NOME_MASSIMO} AND original_name !~ '[[:cntrl:]/\\\\]'),
            media_type text NOT NULL CHECK (media_type IN ({", ".join(f"'{t}'" for t in TIPI)})),
            size_bytes integer NOT NULL CHECK (size_bytes BETWEEN 1 AND {BYTE_MASSIMI}),
            created_at timestamptz NOT NULL,
            CONSTRAINT {FILE}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {FILE}_client_key UNIQUE (tenant_id, author_account_id, client_file_id),
            CONSTRAINT {FILE}_contenuto_fk FOREIGN KEY (tenant_id, id) REFERENCES tec_allegato (tenant_id, id),
            CONSTRAINT {FILE}_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT {FILE}_author_fk FOREIGN KEY (tenant_id, author_account_id) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(f"CREATE INDEX {FILE}_creazione_idx ON {FILE} (tenant_id, created_at)")
    op.execute(
        f"""
        CREATE TABLE {ALLEGATO} (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            file_id uuid NOT NULL,
            message_id uuid,
            announcement_id uuid,
            position smallint NOT NULL CHECK (position BETWEEN 1 AND {MASSIMI}),
            PRIMARY KEY (tenant_id, file_id),
            CONSTRAINT {ALLEGATO}_uno CHECK (num_nonnulls(message_id, announcement_id) = 1),
            CONSTRAINT {ALLEGATO}_message_key UNIQUE (tenant_id, message_id, position),
            CONSTRAINT {ALLEGATO}_announcement_key UNIQUE (tenant_id, announcement_id, position),
            CONSTRAINT {ALLEGATO}_file_fk FOREIGN KEY (tenant_id, file_id) REFERENCES {FILE} (tenant_id, id),
            CONSTRAINT {ALLEGATO}_message_fk FOREIGN KEY (tenant_id, message_id) REFERENCES chat_message (tenant_id, id),
            CONSTRAINT {ALLEGATO}_announcement_fk FOREIGN KEY (tenant_id, announcement_id) REFERENCES announcement (tenant_id, id)
        )
        """
    )


# DEFINER: legge account, messaggi e contenuti qualunque sia il ruolo che scrive. RLS FORCE vale anche qui.
FUNZIONI = (
    f"""
CREATE FUNCTION {FILE}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION '{FILE}: un file caricato non si modifica' USING ERRCODE = '55000';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.account a WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.author_account_id AND a.status = 'attivo'
            AND (a.role_code = 'operatore' OR (a.role_code IN ('direzione', 'amministrativo') AND EXISTS (SELECT 1 FROM public.account_site_scope s
                WHERE s.tenant_id = a.tenant_id AND s.account_id = a.id AND s.site_id = NEW.site_id AND s.revoked_at IS NULL)))) THEN
        RAISE EXCEPTION '{FILE}: chi carica non lavora in quella sede' USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.tec_allegato c WHERE c.tenant_id = NEW.tenant_id AND c.id = NEW.id
            AND c.tipo_mime = NEW.media_type AND c.dimensione = NEW.size_bytes) THEN
        RAISE EXCEPTION '{FILE}: contenuto diverso' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
""",
    f"""
CREATE FUNCTION {ALLEGATO}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        RAISE EXCEPTION '{ALLEGATO}: un allegato inviato non si modifica' USING ERRCODE = '55000';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.{FILE} f JOIN public.tec_allegato c ON c.tenant_id = f.tenant_id AND c.id = f.id AND c.stato = 'pulito'
            WHERE f.tenant_id = NEW.tenant_id AND f.id = NEW.file_id AND (
                EXISTS (SELECT 1 FROM public.chat_message m WHERE m.tenant_id = f.tenant_id AND m.id = NEW.message_id AND m.site_id = f.site_id
                    AND m.author_account_id = f.author_account_id AND NEW.position <= m.attachment_count)
                OR EXISTS (SELECT 1 FROM public.announcement n WHERE n.tenant_id = f.tenant_id AND n.id = NEW.announcement_id AND n.site_id = f.site_id
                    AND n.author_account_id = f.author_account_id AND NEW.position <= n.attachment_count))) THEN
        RAISE EXCEPTION '{ALLEGATO}: serve un file pulito dello stesso autore e della stessa sede, fra quelli dichiarati' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
""",
    f"""
CREATE FUNCTION {ALLEGATO}_conto() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF NEW.attachment_count <> (SELECT count(*) FROM public.{ALLEGATO} k WHERE k.tenant_id = NEW.tenant_id
            AND CASE TG_TABLE_NAME WHEN 'chat_message' THEN k.message_id ELSE k.announcement_id END = NEW.id) THEN
        RAISE EXCEPTION '{ALLEGATO}: mancano allegati dichiarati' USING ERRCODE = '23514';
    END IF;
    RETURN NULL;
END
$$
""",
)
PRIVILEGI = (
    f"INSERT (id, tenant_id, site_id, author_account_id, client_file_id, original_name, media_type, size_bytes, created_at), DELETE ON {FILE}",
    f"INSERT (tenant_id, file_id, message_id, announcement_id, position) ON {ALLEGATO}",
    *(f"INSERT (attachment_count) ON {t}" for t in PORTATORI),
)


def upgrade() -> None:
    _tabelle()
    for sql in FUNZIONI:
        op.execute(sql)
    op.execute(f"REVOKE ALL ON FUNCTION {ALLEGATO}_conto() FROM PUBLIC")
    for tabella in PORTATORI:
        op.execute(
            f"CREATE CONSTRAINT TRIGGER {tabella}_allegati_conto AFTER INSERT ON {tabella} DEFERRABLE INITIALLY DEFERRED "
            f"FOR EACH ROW WHEN (NEW.attachment_count > 0) EXECUTE FUNCTION {ALLEGATO}_conto()"
        )
    for tabella in NUOVE:
        op.execute(f"REVOKE ALL ON FUNCTION {tabella}_controllo() FROM PUBLIC")
        op.execute(
            f"CREATE TRIGGER {tabella}_controllo BEFORE INSERT OR UPDATE ON {tabella} FOR EACH ROW EXECUTE FUNCTION {tabella}_controllo()"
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
    # un allegato mandato non si toglie; un file mai mandato si: finche e in un messaggio lo impedisce la chiave esterna
    op.execute(
        f"CREATE TRIGGER {ALLEGATO}_no_delete BEFORE DELETE ON {ALLEGATO} "
        "FOR EACH ROW EXECUTE FUNCTION pianificazione_senza_cancellazione()"
    )
    for privilegio in PRIVILEGI:
        op.execute(f"GRANT {privilegio} TO hcm_runtime")


def downgrade() -> None:
    op.execute(
        f"LOCK TABLE public.chat_message, public.announcement, public.{FILE} IN SHARE ROW EXCLUSIVE MODE"
    )
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{FILE});
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0068 rifiutato: esistono % file allegati a messaggi e annunci; sono dati dell''azienda e non si '
                    'cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for tabella in PORTATORI:
        op.execute(f"DROP TRIGGER {tabella}_allegati_conto ON {tabella}")
    for tabella in reversed(NUOVE):
        op.execute(f"DROP TABLE {tabella}")
        op.execute(f"DROP FUNCTION {tabella}_controllo()")
    op.execute(f"DROP FUNCTION {ALLEGATO}_conto()")
    op.execute(
        "ALTER TABLE chat_message DROP CONSTRAINT chat_message_body_check, DROP COLUMN attachment_count, "
        f"ADD CONSTRAINT chat_message_body_check CHECK ({TESTO})"
    )
    op.execute("ALTER TABLE announcement DROP COLUMN attachment_count")
