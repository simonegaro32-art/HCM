"""Bozze, viste salvate, disposizione della pagina iniziale e presenza in modifica (W-HUB-010, W-HUB-015, W-HUB-001,
W-HUB-011; REQ-HUB-010/015/001/011; HCM-07 §13 DAT-016; HCM-08 API-014; DEC-112…114; DoR M06 §11).

Dati PERSONALI dell'autore e della sede: nessuna riserva di risorse, nessuna condivisione. Tutte le tabelle sono
tenant-scoped: RLS ENABLE + FORCE, una policy con USING e WITH CHECK, FK composte. Il contesto del database conosce solo
l'azienda (`contesto.py`): che autore e sede siano quelli della sessione lo impone il servizio, con la stessa clausola in
ogni istruzione (`hub_personale.py`).

- `personal_draft`: bozza di una nuova richiesta o della modifica di UNA visita (una sola per visita e autore). Contiene solo
  id, orari e codici (li valida il servizio), mai nomi. `base_version` = versione della visita quando la bozza e nata.
- `saved_view`: vista del calendario e della tabella delle visite; una sola predefinita per autore, sede e sezione.
- `dashboard_preference`: una riga per autore e sede.
- `edit_presence`: chi sta modificando che cosa, fino a `expires_at`. Informativa, mai un blocco.

A differenza dei dati operativi queste righe si cancellano davvero (scarto della bozza, vista eliminata, presenza finita,
anonimizzazione dell'account): il runtime ha DELETE. Versione e istanti li fissa il database.

Correzione di 0051: i privilegi predefiniti della 0005 danno al runtime ogni scrittura sulle tabelle nuove, e la 0051 non li
toglieva prima dei suoi GRANT a colonne. Qui le sue quattro tabelle tornano ai soli privilegi che la 0051 dichiara; il
rollback non li riallarga.

Rollback (fail closed): `downgrade` rifiuta (55000) se esistono bozze, viste o disposizioni; la presenza e effimera.

Revision ID: 0052
Revises: 0051
"""

# ruff: noqa: E501, S608 (SQL e testo della migrazione; nomi fissi)
from __future__ import annotations

from alembic import op

revision = "0052"
down_revision = "0051"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLE = ("personal_draft", "saved_view", "dashboard_preference", "edit_presence")
VERSIONATE = TABELLE[:3]
INSERT = {
    "personal_draft": "tenant_id, site_id, account_id, draft_kind, target_id, base_version, body",
    "saved_view": "tenant_id, site_id, account_id, section, label, is_default, filter_spec, column_spec, sort_spec",
    "dashboard_preference": "tenant_id, site_id, account_id, layout_spec",
    "edit_presence": "tenant_id, site_id, account_id, aggregate_type, aggregate_id, opened_at, expires_at",
}
UPDATE = {
    "personal_draft": "base_version, body",
    "saved_view": "label, is_default, filter_spec, column_spec, sort_spec",
    "dashboard_preference": "layout_spec",
    "edit_presence": "expires_at",
}
AUTORE = """
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            account_id uuid NOT NULL,"""


# privilegi dichiarati da 0051 (colonne inseribili)
TABELLE_0051 = {
    "occurrence_cancellation": "tenant_id, site_id, occurrence_id, visit_id, scope, reason_code, cancelled_by",
    "occurrence_change": (
        "tenant_id, site_id, occurrence_id, previous_date, previous_window_start, previous_window_end, new_date, "
        "new_window_start, new_window_end, changed_by"
    ),
    "recurrence_termination": "tenant_id, rule_id, from_date, reason_code, terminated_by",
    "request_transfer": "id, tenant_id, request_id, from_site_id, to_site_id, reason_code, transferred_by",
}


def _fk(tabella: str) -> str:
    return (
        f"CONSTRAINT {tabella}_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id), "
        f"CONSTRAINT {tabella}_account_fk FOREIGN KEY (tenant_id, account_id) REFERENCES account (tenant_id, id)"
    )


def _json(colonna: str, tipo: str, byte: int) -> str:
    return f"{colonna} jsonb NOT NULL CHECK (jsonb_typeof({colonna}) = '{tipo}' AND octet_length({colonna}::text) <= {byte})"


VERSIONE = """
            schema_version smallint NOT NULL DEFAULT 1 CHECK (schema_version >= 1),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),"""


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE personal_draft (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),{AUTORE}
            draft_kind text NOT NULL CHECK (draft_kind IN ('nuova_richiesta', 'modifica_visita')),
            target_id uuid,
            base_version bigint CHECK (base_version >= 1),
            {_json("body", "object", 32768)},{VERSIONE}
            CONSTRAINT personal_draft_visita_coerente
                CHECK ((draft_kind = 'modifica_visita') = (target_id IS NOT NULL) AND (target_id IS NULL) = (base_version IS NULL)),
            CONSTRAINT personal_draft_visit_fk FOREIGN KEY (tenant_id, target_id) REFERENCES visit (tenant_id, id),
            {_fk("personal_draft")}
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX personal_draft_una_per_visita_key ON personal_draft (tenant_id, account_id, site_id, target_id) "
        "WHERE target_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX personal_draft_autore_idx ON personal_draft (tenant_id, account_id, site_id, updated_at DESC)"
    )
    op.execute(
        f"""
        CREATE TABLE saved_view (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),{AUTORE}
            section text NOT NULL CHECK (section IN ('visite')),
            label text NOT NULL CHECK (label = btrim(label) AND char_length(label) BETWEEN 1 AND 60),
            is_default boolean NOT NULL DEFAULT false,
            {_json("filter_spec", "object", 4096)},
            {_json("column_spec", "array", 1024)},
            {_json("sort_spec", "object", 256)},{VERSIONE}
            {_fk("saved_view")}
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX saved_view_nome_key ON saved_view (tenant_id, account_id, site_id, section, lower(label))"
    )
    op.execute(
        "CREATE UNIQUE INDEX saved_view_predefinita_key ON saved_view (tenant_id, account_id, site_id, section) WHERE is_default"
    )
    op.execute(
        f"""
        CREATE TABLE dashboard_preference (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),{AUTORE}
            {_json("layout_spec", "array", 2048)},{VERSIONE}
            CONSTRAINT dashboard_preference_autore_key UNIQUE (tenant_id, account_id, site_id),
            {_fk("dashboard_preference")}
        )
        """
    )
    op.execute(
        f"""
        CREATE TABLE edit_presence ({AUTORE}
            aggregate_type text NOT NULL CHECK (aggregate_type IN ('visita', 'richiesta')),
            aggregate_id uuid NOT NULL,
            opened_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL,
            CONSTRAINT edit_presence_pkey PRIMARY KEY (tenant_id, site_id, aggregate_type, aggregate_id, account_id),
            CONSTRAINT edit_presence_breve CHECK (expires_at > opened_at),
            {_fk("edit_presence")}
        )
        """
    )
    op.execute("CREATE INDEX edit_presence_account_idx ON edit_presence (tenant_id, account_id)")
    op.execute(
        """
        CREATE FUNCTION hub_personale_versione() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            NEW.version := OLD.version + 1;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    for tabella in VERSIONATE:
        op.execute(
            f"CREATE TRIGGER {tabella}_versione BEFORE UPDATE ON {tabella} FOR EACH ROW EXECUTE FUNCTION hub_personale_versione()"
        )
    for tabella in TABELLE:
        op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {tabella}_tenant ON {tabella} USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
        )
        op.execute(f"REVOKE ALL ON {tabella} FROM PUBLIC, hcm_runtime")
        op.execute(f"GRANT SELECT, DELETE ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({INSERT[tabella]}) ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT UPDATE ({UPDATE[tabella]}) ON {tabella} TO hcm_runtime")
    for tabella, colonne in TABELLE_0051.items():
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_runtime")
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({colonne}) ON {tabella} TO hcm_runtime")
    op.execute("GRANT UPDATE (state, claimed_by) ON request_transfer TO hcm_runtime")


def downgrade() -> None:
    for tabella in TABELLE:
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    conteggi = " + ".join(f"(SELECT count(*) FROM public.{t})" for t in VERSIONATE)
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
                RAISE EXCEPTION 'downgrade 0052 rifiutato: esistono % bozze, viste o disposizioni personali. Nessuna '
                    'modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for tabella in reversed(TABELLE):
        op.execute(f"DROP TABLE {tabella}")
    op.execute("DROP FUNCTION hub_personale_versione()")
