"""Marchio dell'azienda: nome mostrato e logo PNG (W-CFG-005; REQ-CFG-005, CA-CFG-005-01).

HCM-07 DAT-007 (`tenant.logo_object_id?`), DAT-019 (RLS fail closed); HCM-03 BR-CFG-005; DEC-67 (logo solo
PNG, nome mostrato modificabile).

Scelta tecnica: `tenant` e della piattaforma e il runtime non lo scrive (0006), e un logo e piccolo (al
massimo 256 KB) e non passa dall'archivio degli allegati (quarantena e antivirus pensati per gli allegati
delle chat). Il marchio sta quindi in `tenant_branding`, UNA riga per azienda, creata alla prima scrittura:
nessun dato iniziale in questa migrazione, e senza riga l'azienda mostra il nome di registro.

`tenant_branding`:
- PK `tenant_id` (FK a `tenant`); `display_name` NULL = nome di registro, altrimenti 1-120 caratteri;
- `logo_png` bytea NULL = nessun logo; CHECK: firma PNG e al massimo 262144 byte; `logo_sha256` bytea NULL,
  CHECK: presente se e solo se c'e il logo e UGUALE a `sha256(logo_png)` (il database ricontrolla l'hash);
- `version` (bigint, da 1) per l'`If-Match`: il trigger `tenant_branding_invarianti` la incrementa a ogni
  UPDATE, aggiorna `updated_at` (clock_timestamp del database) e vieta di cambiare `tenant_id`;
  `updated_by` (FK composta verso `account`). Prima della riga la versione visibile e 0.

`tenant_branding_event`: SOLA AGGIUNTA per chiunque, anche il proprietario (trigger contro UPDATE, DELETE e
TRUNCATE, SQLSTATE 55000; limite noto: chi ha DDL puo disattivare i trigger). Azioni: `nome_cambiato` (nome
prima e dopo, NULL = nome di registro, diversi), `logo_caricato` (hash del logo), `logo_tolto`; attore (FK
composta verso `account`), `created_at` dal database. CHECK coerenti con l'azione.

RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id` (come 0028), per entrambe le tabelle.
Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT/UPDATE a colonne su `tenant_branding`
(mai `version`, `updated_at`, `created_at`, `tenant_id` in UPDATE), solo INSERT a colonne sugli eventi (il
runtime non li legge: nessun SELECT). Nessun privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed, come 0021, 0027 e 0028): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche
una sola riga in una delle due tabelle: il marchio e lo storico sono dati dell'azienda e non si cancellano.
Con le tabelle vuote toglie tutto (trigger, funzioni, tabelle); nessun'altra tabella e toccata. Dopo l'uso
reale il rollback si fa solo dopo un export deliberato e la rimozione concordata (non automatica).

Revision ID: 0029
Revises: 0028
"""

from __future__ import annotations

from alembic import op

revision = "0029"
down_revision = "0028"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLE = ("tenant_branding", "tenant_branding_event")
MAX_LOGO = 262_144  # 256 KB (TBD-23, valore provvisorio)


def _rls(tabella: str) -> None:
    op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabella}_tenant ON {tabella} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION tenant_branding_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'tenant_branding: azienda e data di creazione sono immutabili'
                    USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION tenant_branding_sola_aggiunta() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION '%: sola aggiunta, nessuna modifica o cancellazione (%)', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        f"""
        CREATE TABLE tenant_branding (
            tenant_id uuid PRIMARY KEY REFERENCES tenant (id),
            display_name text CHECK (char_length(display_name) BETWEEN 1 AND 120),
            logo_png bytea,
            logo_sha256 bytea,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            updated_by uuid NOT NULL,
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT tenant_branding_logo_coerente CHECK (
                (logo_png IS NULL AND logo_sha256 IS NULL)
                OR (
                    logo_png IS NOT NULL AND logo_sha256 IS NOT NULL
                    AND octet_length(logo_png) BETWEEN 8 AND {MAX_LOGO}
                    AND substring(logo_png FROM 1 FOR 8) = '\\x89504e470d0a1a0a'::bytea
                    AND logo_sha256 = sha256(logo_png)
                )
            ),
            CONSTRAINT tenant_branding_updated_by_fk FOREIGN KEY (tenant_id, updated_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE TRIGGER tenant_branding_invarianti BEFORE UPDATE ON tenant_branding "
        "FOR EACH ROW EXECUTE FUNCTION tenant_branding_invarianti()"
    )
    op.execute(
        """
        CREATE TABLE tenant_branding_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            action text NOT NULL CHECK (action IN ('nome_cambiato', 'logo_caricato', 'logo_tolto')),
            actor_account_id uuid NOT NULL,
            name_before text CHECK (char_length(name_before) BETWEEN 1 AND 120),
            name_after text CHECK (char_length(name_after) BETWEEN 1 AND 120),
            logo_sha256 bytea CHECK (octet_length(logo_sha256) = 32),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT tenant_branding_event_coerente CHECK (
                CASE action
                    WHEN 'nome_cambiato' THEN name_before IS DISTINCT FROM name_after AND logo_sha256 IS NULL
                    WHEN 'logo_caricato' THEN name_before IS NULL AND name_after IS NULL
                         AND logo_sha256 IS NOT NULL
                    ELSE name_before IS NULL AND name_after IS NULL AND logo_sha256 IS NULL
                END
            ),
            CONSTRAINT tenant_branding_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT tenant_branding_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute("CREATE INDEX tenant_branding_event_data_idx ON tenant_branding_event (tenant_id, created_at)")
    op.execute(
        "CREATE TRIGGER tenant_branding_event_no_change BEFORE UPDATE OR DELETE ON tenant_branding_event "
        "FOR EACH ROW EXECUTE FUNCTION tenant_branding_sola_aggiunta()"
    )
    op.execute(
        "CREATE TRIGGER tenant_branding_event_no_truncate BEFORE TRUNCATE ON tenant_branding_event "
        "FOR EACH STATEMENT EXECUTE FUNCTION tenant_branding_sola_aggiunta()"
    )

    for tabella in TABELLE:
        _rls(tabella)
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_runtime")
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_maintenance")
    op.execute("GRANT SELECT ON tenant_branding TO hcm_runtime")
    op.execute(
        "GRANT INSERT (tenant_id, display_name, logo_png, logo_sha256, updated_by) "
        "ON tenant_branding TO hcm_runtime"
    )
    op.execute(
        "GRANT UPDATE (display_name, logo_png, logo_sha256, updated_by) ON tenant_branding TO hcm_runtime"
    )
    op.execute(
        "GRANT INSERT (tenant_id, action, actor_account_id, name_before, name_after, logo_sha256) "
        "ON tenant_branding_event TO hcm_runtime"
    )


def downgrade() -> None:
    # Fail closed: marchio e storico sono dati dell'azienda. Con FORCE RLS anche il proprietario vede solo
    # l'azienda del contesto: si esamina ogni azienda (come 0021, 0027 e 0028).
    for tabella in TABELLE:
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    conteggi = " + ".join(f"(SELECT count(*) FROM public.{t})" for t in TABELLE)  # noqa: S608
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + {conteggi};
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0029 rifiutato: esistono % righe di marchio o di storico del '
                    'marchio; sono dati dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    for tabella in reversed(TABELLE):  # elimina anche trigger, indici e policy della tabella
        op.execute(f"DROP TABLE {tabella}")
    op.execute("DROP FUNCTION tenant_branding_sola_aggiunta()")
    op.execute("DROP FUNCTION tenant_branding_invarianti()")
