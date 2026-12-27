"""Annunci di sede (W-CHT-010, W-CHT-011, W-CHT-012, W-CHT-014; HCM-07 §12 `announcement`, `announcement_view`; DEC-178…180; DoR M09 §6).

- `announcement` (T,S,V): lo pubblica una persona dell'ufficio attiva in quella sede. Titolo, testo, autore e scadenza non cambiano piu:
  dopo la pubblicazione si puo solo archiviare, una volta. Con `expires_at` passato e archiviato da solo: lo dice l'ora, non un lavoro
  in sottofondo che potrebbe non girare. Archiviare non cancella.
- `announcement_view` (T): la prima apertura di un operatore, una sola per annuncio e account. Puo solo anticiparsi, se un secondo
  telefono racconta dopo un'apertura precedente. Dice che l'annuncio e stato aperto, non che e stato capito.
- Nessuna colonna verso visite, pazienti o richieste.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esistono annunci.

Revision ID: 0067
Revises: 0066
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0067"
down_revision = "0066"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TITOLO_MASSIMO = 120
TESTO_MASSIMO = 4000
ANNUNCIO, APERTURA = "announcement", "announcement_view"
NUOVE = (ANNUNCIO, APERTURA)


def _tabelle() -> None:
    op.execute(
        f"""
        CREATE TABLE {ANNUNCIO} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            version integer NOT NULL DEFAULT 1 CHECK (version > 0),
            author_account_id uuid NOT NULL,
            client_announcement_id uuid NOT NULL,
            title text NOT NULL CHECK (char_length(title) BETWEEN 1 AND {TITOLO_MASSIMO} AND title = btrim(title, E' \\n\\t') AND title !~ E'[\\n\\t]'),
            body text NOT NULL CHECK (char_length(body) BETWEEN 1 AND {TESTO_MASSIMO} AND body = btrim(body, E' \\n\\t')),
            published_at timestamptz NOT NULL,
            expires_at timestamptz,
            archived_at timestamptz,
            archived_by uuid,
            CONSTRAINT {ANNUNCIO}_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT {ANNUNCIO}_client_key UNIQUE (tenant_id, author_account_id, client_announcement_id),
            CONSTRAINT {ANNUNCIO}_scadenza CHECK (expires_at > published_at),
            CONSTRAINT {ANNUNCIO}_archivio CHECK ((archived_at IS NULL) = (archived_by IS NULL) AND archived_at >= published_at
                AND (archived_at < expires_at) IS NOT FALSE),
            CONSTRAINT {ANNUNCIO}_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id),
            CONSTRAINT {ANNUNCIO}_author_fk FOREIGN KEY (tenant_id, author_account_id) REFERENCES account (tenant_id, id),
            CONSTRAINT {ANNUNCIO}_archived_by_fk FOREIGN KEY (tenant_id, archived_by) REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(f"CREATE INDEX {ANNUNCIO}_sede_idx ON {ANNUNCIO} (tenant_id, site_id, published_at DESC)")
    op.execute(
        f"""
        CREATE TABLE {APERTURA} (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            announcement_id uuid NOT NULL,
            account_id uuid NOT NULL,
            first_opened_at timestamptz NOT NULL,
            received_at timestamptz NOT NULL,
            PRIMARY KEY (tenant_id, announcement_id, account_id),
            CONSTRAINT {APERTURA}_istanti CHECK (first_opened_at <= received_at),
            CONSTRAINT {APERTURA}_announcement_fk FOREIGN KEY (tenant_id, announcement_id) REFERENCES {ANNUNCIO} (tenant_id, id),
            CONSTRAINT {APERTURA}_account_fk FOREIGN KEY (tenant_id, account_id) REFERENCES account (tenant_id, id)
        )
        """
    )


# DEFINER: legge gli account qualunque sia il ruolo che scrive. RLS FORCE vale anche qui.
FUNZIONI = (
    f"""
CREATE FUNCTION {ANNUNCIO}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
DECLARE v_chi uuid := CASE TG_OP WHEN 'INSERT' THEN NEW.author_account_id ELSE NEW.archived_by END;
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.version <> 1 OR NEW.archived_at IS NOT NULL THEN
            RAISE EXCEPTION '{ANNUNCIO}: nasce attivo' USING ERRCODE = '23514';
        END IF;
    ELSIF OLD.archived_at IS NOT NULL OR NEW.archived_at IS NULL OR NEW.version <> OLD.version + 1
        OR (to_jsonb(NEW) - ARRAY['version', 'archived_at', 'archived_by']) IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['version', 'archived_at', 'archived_by']) THEN
        RAISE EXCEPTION '{ANNUNCIO}: un annuncio pubblicato si puo solo archiviare, una volta' USING ERRCODE = '55000';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.account a JOIN public.account_site_scope s ON s.tenant_id = a.tenant_id AND s.account_id = a.id
            AND s.site_id = NEW.site_id AND s.revoked_at IS NULL WHERE a.tenant_id = NEW.tenant_id AND a.id = v_chi
            AND a.status = 'attivo' AND a.role_code IN ('direzione', 'amministrativo')) THEN
        RAISE EXCEPTION '{ANNUNCIO}: serve una persona dell''ufficio della sede' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
""",
    f"""
CREATE FUNCTION {APERTURA}_controllo() RETURNS trigger LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, pg_temp AS $$
BEGIN
    IF TG_OP = 'UPDATE' THEN
        IF (NEW.tenant_id, NEW.announcement_id, NEW.account_id) IS DISTINCT FROM (OLD.tenant_id, OLD.announcement_id, OLD.account_id)
                OR NEW.first_opened_at >= OLD.first_opened_at THEN
            RAISE EXCEPTION '{APERTURA}: la prima apertura si puo solo anticipare' USING ERRCODE = '23514';
        END IF;
    ELSIF NOT EXISTS (SELECT 1 FROM public.account a WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.account_id
            AND a.status = 'attivo' AND a.role_code = 'operatore') THEN
        RAISE EXCEPTION '{APERTURA}: serve un operatore' USING ERRCODE = '23514';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM public.{ANNUNCIO} n WHERE n.tenant_id = NEW.tenant_id AND n.id = NEW.announcement_id
            AND n.published_at <= NEW.first_opened_at) THEN
        RAISE EXCEPTION '{APERTURA}: prima della pubblicazione' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
""",
)
PRIVILEGI = (
    f"INSERT (id, tenant_id, site_id, author_account_id, client_announcement_id, title, body, published_at, expires_at), "
    f"UPDATE (version, archived_at, archived_by) ON {ANNUNCIO}",
    f"INSERT (tenant_id, announcement_id, account_id, first_opened_at, received_at), UPDATE (first_opened_at, received_at) ON {APERTURA}",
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
    op.execute(f"LOCK TABLE public.{ANNUNCIO} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{ANNUNCIO});
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0067 rifiutato: esistono % annunci di sede; sono dati dell''azienda e non si cancellano. '
                    'Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for tabella in reversed(NUOVE):
        op.execute(f"DROP TABLE {tabella}")
        op.execute(f"DROP FUNCTION {tabella}_controllo()")
