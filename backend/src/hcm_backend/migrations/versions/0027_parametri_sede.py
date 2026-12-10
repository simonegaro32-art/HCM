"""Parametri di azienda e sede e versione delle sedi (W-CFG-002; REQ-CFG-002, CA-CFG-002-01).

HCM-07 DAT-007 (`parameter_revision`), DAT-019 (RLS fail closed); HCM-08 API-007; HCM-03 14.1.

`parameter_revision` (tenant-scoped): ogni modifica di un parametro e una riga NUOVA, mai un UPDATE. La
definizione tecnica (chiave, tipo, unita, limiti, valore iniziale) e una allowlist codificata nel backend
(`parametri.py`): nessuna tabella `parameter_definition`, nessun valore iniziale in DB.
- `site_id` NULL = valore AZIENDALE (default ereditato dalle sedi); non e un jolly: il valore aziendale vale
  solo per le sedi che non hanno un proprio override, e la RLS limita sempre alla propria azienda.
- `reset_to_inherited`: la sede torna al valore ereditato (solo con `site_id` non NULL, senza valore).
- `revision_no` parte da 1 per ogni (azienda, chiave, sede) ed e senza buchi (trigger `..._continuita`);
  UNIQUE NULLS NOT DISTINCT (tenant, chiave, sede, revisione): due scritture concorrenti con la stessa
  revisione non passano entrambe. Il reset richiede un override attivo (la precedente non e un reset).
- `created_at` lo mette il database (`clock_timestamp()`): al runtime non e concessa la colonna.
- Sola aggiunta per CHIUNQUE (anche il proprietario): trigger contro UPDATE, DELETE e TRUNCATE (55000).
  Limite noto: un amministratore con DDL puo disattivare i trigger.
- Privilegi: `hcm_runtime` SELECT e INSERT (colonne elencate); nessun privilegio per manutenzione e retention
  (REVOKE ALL: i privilegi predefiniti di 0005 darebbero DML completo al runtime).

`site.version` (bigint, parte da 1): versione per l'`If-Match` di `PATCH S`. Il trigger `site_invarianti` la
incrementa a ogni UPDATE (il chiamante non la sceglie) e vieta di cambiare `id` e `code` (il codice sede e
immutabile). `tenant_id` resta alla RLS (WITH CHECK) e alle FK.

Rollback (fail closed, come 0021 e 0026): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una
sola revisione di parametro: lo storico e prova e non si cancella. Senza revisioni toglie
trigger, funzioni, tabella, colonna `site.version`. Dopo l'uso reale il rollback si fa solo dopo un export
deliberato e la rimozione concordata dello storico (non automatica). Nessuna perdita di dati di sedi: la
sola colonna `version` sparisce.

Revision ID: 0027
Revises: 0026
"""

from __future__ import annotations

from alembic import op

revision = "0027"
down_revision = "0026"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
COLONNE_INSERT = (
    "tenant_id, site_id, parameter_key, definition_version, value, reset_to_inherited, revision_no, "
    "actor_account_id"
)


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE parameter_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid,
            parameter_key text NOT NULL CHECK (parameter_key ~ '^[a-z][a-z0-9_]{2,63}$'),
            definition_version integer NOT NULL CHECK (definition_version >= 1),
            value jsonb,
            reset_to_inherited boolean NOT NULL DEFAULT false,
            revision_no integer NOT NULL CHECK (revision_no >= 1),
            actor_account_id uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT parameter_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT parameter_revision_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT parameter_revision_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT parameter_revision_revisione_key
                UNIQUE NULLS NOT DISTINCT (tenant_id, parameter_key, site_id, revision_no),
            CONSTRAINT parameter_revision_valore_o_reset CHECK (
                (reset_to_inherited AND site_id IS NOT NULL AND value IS NULL)
                OR (NOT reset_to_inherited AND value IS NOT NULL
                    AND jsonb_typeof(value) IN ('boolean', 'number', 'string'))
            )
        )
        """
    )
    op.execute(
        "CREATE INDEX parameter_revision_chiave_idx ON parameter_revision "
        "(tenant_id, parameter_key, site_id, revision_no DESC)"
    )
    op.execute("ALTER TABLE parameter_revision ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE parameter_revision FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY parameter_revision_tenant ON parameter_revision "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute(
        """
        CREATE FUNCTION parameter_revision_continuita() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_prec integer; v_reset boolean;
        BEGIN
            SELECT p.revision_no, p.reset_to_inherited INTO v_prec, v_reset
            FROM public.parameter_revision p
            WHERE p.tenant_id = NEW.tenant_id AND p.parameter_key = NEW.parameter_key
              AND p.site_id IS NOT DISTINCT FROM NEW.site_id
            ORDER BY p.revision_no DESC LIMIT 1;
            IF NEW.revision_no IS DISTINCT FROM COALESCE(v_prec, 0) + 1 THEN
                RAISE EXCEPTION 'parameter_revision: la revisione deve seguire la precedente senza buchi'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.reset_to_inherited AND COALESCE(v_reset, true) THEN
                RAISE EXCEPTION 'parameter_revision: il reset richiede un override attivo'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER parameter_revision_continuita BEFORE INSERT ON parameter_revision "
        "FOR EACH ROW EXECUTE FUNCTION parameter_revision_continuita()"
    )
    op.execute(
        """
        CREATE FUNCTION parameter_revision_immutabile() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION 'parameter_revision: sola aggiunta, nessuna modifica o cancellazione (%)',
                TG_OP USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER parameter_revision_no_change BEFORE UPDATE OR DELETE ON parameter_revision "
        "FOR EACH ROW EXECUTE FUNCTION parameter_revision_immutabile()"
    )
    op.execute(
        "CREATE TRIGGER parameter_revision_no_truncate BEFORE TRUNCATE ON parameter_revision "
        "FOR EACH STATEMENT EXECUTE FUNCTION parameter_revision_immutabile()"
    )
    op.execute("REVOKE ALL ON parameter_revision FROM hcm_runtime")
    op.execute("REVOKE ALL ON parameter_revision FROM hcm_maintenance")
    op.execute("GRANT SELECT ON parameter_revision TO hcm_runtime")
    op.execute(f"GRANT INSERT ({COLONNE_INSERT}) ON parameter_revision TO hcm_runtime")

    # Versione ottimistica delle sedi e codice immutabile.
    op.execute("ALTER TABLE site ADD COLUMN version bigint NOT NULL DEFAULT 1 CHECK (version >= 1)")
    op.execute(
        """
        CREATE FUNCTION site_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.code IS DISTINCT FROM OLD.code THEN
                RAISE EXCEPTION 'site: identificativo e codice sono immutabili' USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER site_invarianti BEFORE UPDATE ON site FOR EACH ROW EXECUTE FUNCTION site_invarianti()"
    )

    # Codice sede senza distinzione fra maiuscole e minuscole (revisione DEC-26): `NORD-1` dopo `nord-1` e
    # un duplicato. Se esistono gia codici che differiscono solo per le maiuscole la migrazione si ferma
    # (fail closed): vanno risolti a mano, mai rinominati in silenzio.
    op.execute("CREATE UNIQUE INDEX site_tenant_code_lower_key ON site (tenant_id, lower(code))")


def downgrade() -> None:
    # Fail closed: lo storico dei parametri e prova. Con FORCE RLS anche il proprietario vede solo l'azienda
    # del contesto: si esamina ogni azienda (come 0021).
    op.execute("LOCK TABLE public.parameter_revision IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.parameter_revision);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0027 rifiutato: esistono % revisioni di parametri; sono storico e '
                    'non si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute("DROP INDEX site_tenant_code_lower_key")
    op.execute("DROP TRIGGER site_invarianti ON site")
    op.execute("DROP FUNCTION site_invarianti()")
    op.execute("ALTER TABLE site DROP COLUMN version")
    op.execute("DROP TABLE parameter_revision")  # elimina anche i trigger della tabella
    op.execute("DROP FUNCTION parameter_revision_continuita()")
    op.execute("DROP FUNCTION parameter_revision_immutabile()")
