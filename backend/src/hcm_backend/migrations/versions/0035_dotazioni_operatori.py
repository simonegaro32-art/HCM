"""Dotazioni standard degli operatori (W-VEH-006; REQ-VEH-006, CA-VEH-006-01; DEC-76).

HCM-07 `operator_equipment` (DAT-011), DAT-003 (FK composte), DAT-019 (RLS fail closed); HCM-03 BR-ORG-007,
BR-EQP-001/003. Modellata su `operator_qualification` della 0031.

- `operator_equipment`: N:M operatore - tipo di dotazione con `[valid_from, valid_to)` in date (estremo finale
  ESCLUSO; `valid_to` NULL = associazione aperta). Una sola associazione per (operatore, tipo) in ogni istante
  (vincolo di esclusione, `btree_gist` da 0001) e UNA SOLA APERTA per (azienda, operatore, tipo) (indice
  unico parziale). `origin` e CHECK `'standard'`: la dotazione per singola visita (extra) e di M06/M08 e non
  entra qui. Nessuna quantita, numero di serie, magazzino o legame col veicolo (BR-ORG-007, DAT-011). Il
  runtime inserisce solo associazioni APERTE di tipi ATTIVI (trigger, SQLSTATE 23514) e puo solo CHIUDERLE
  (UPDATE di `valid_to` e `closed_by` da NULL): lo storico non si cancella ne si riscrive.
- `operator_event`: nuova azione `dotazioni_aggiornate` con `added_equipment_type_ids` e
  `removed_equipment_type_ids` (solo UUID, come per le qualifiche); l'azione c'e se e solo se almeno uno dei
  due elenchi non e vuoto. Il registro resta di sola aggiunta.

RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id` (come 0031); FK composte
`(tenant_id, x)`.

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT a colonne; UPDATE a colonne SOLO su
`valid_to` e `closed_by`; nessun DELETE; nessun privilegio a manutenzione, conservazione, piattaforma. Su
`operator_event` il runtime riceve INSERT delle due nuove colonne.

Rollback (fail closed, come 0031): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una sola
riga in `operator_equipment` o un evento `dotazioni_aggiornate` (azienda per azienda, con FORCE RLS). Con i
dati assenti toglie colonne, vincoli, trigger, funzione e tabella e ripristina i vincoli della 0031; nessun'
altra tabella e toccata. Dopo l'uso reale il rollback si fa solo dopo un export deliberato.

Revision ID: 0035
Revises: 0034
"""

from __future__ import annotations

from alembic import op

revision = "0035"
down_revision = "0034"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLA = "operator_equipment"
INSERT = "tenant_id, operator_id, equipment_type_id, valid_from, created_by"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE operator_equipment (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            operator_id uuid NOT NULL,
            equipment_type_id uuid NOT NULL,
            origin text NOT NULL DEFAULT 'standard' CHECK (origin IN ('standard')),
            valid_from date NOT NULL,
            valid_to date,
            created_by uuid NOT NULL,
            closed_by uuid,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT operator_equipment_intervallo CHECK (valid_to IS NULL OR valid_to >= valid_from),
            CONSTRAINT operator_equipment_chiusura_coerente
                CHECK ((valid_to IS NULL) = (closed_by IS NULL)),
            CONSTRAINT operator_equipment_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT operator_equipment_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT operator_equipment_type_fk FOREIGN KEY (tenant_id, equipment_type_id)
                REFERENCES equipment_type (tenant_id, id),
            CONSTRAINT operator_equipment_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_equipment_closed_by_fk FOREIGN KEY (tenant_id, closed_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_equipment_no_doppia_associazione
                EXCLUDE USING gist (
                    tenant_id WITH =, operator_id WITH =, equipment_type_id WITH =,
                    daterange(valid_from, valid_to, '[)') WITH &&
                )
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX operator_equipment_una_aperta_key ON operator_equipment "
        "(tenant_id, operator_id, equipment_type_id) WHERE valid_to IS NULL"
    )
    op.execute(
        "CREATE INDEX operator_equipment_tipo_aperte_idx ON operator_equipment "
        "(tenant_id, equipment_type_id) WHERE valid_to IS NULL"
    )
    op.execute(
        "CREATE INDEX operator_equipment_operatore_idx ON operator_equipment "
        "(tenant_id, operator_id, valid_from)"
    )
    op.execute(
        """
        CREATE FUNCTION operator_equipment_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.valid_to IS NOT NULL OR NEW.closed_by IS NOT NULL THEN
                    RAISE EXCEPTION 'operator_equipment: una nuova associazione nasce aperta'
                        USING ERRCODE = '23514';
                END IF;
                SELECT t.active INTO v_ok FROM public.equipment_type t
                WHERE t.tenant_id = NEW.tenant_id AND t.id = NEW.equipment_type_id FOR SHARE;
                IF v_ok IS NOT TRUE THEN
                    RAISE EXCEPTION 'operator_equipment: tipo di dotazione non attivo'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.valid_to IS NOT NULL
               OR NEW.valid_to IS NULL
               OR (NEW.id, NEW.tenant_id, NEW.operator_id, NEW.equipment_type_id, NEW.origin, NEW.valid_from,
                   NEW.created_by, NEW.created_at)
                  IS DISTINCT FROM
                  (OLD.id, OLD.tenant_id, OLD.operator_id, OLD.equipment_type_id, OLD.origin, OLD.valid_from,
                   OLD.created_by, OLD.created_at)
            THEN
                RAISE EXCEPTION 'operator_equipment: solo la chiusura di un''associazione aperta '
                    'e ammessa' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER operator_equipment_invarianti BEFORE INSERT OR UPDATE ON operator_equipment "
        "FOR EACH ROW EXECUTE FUNCTION operator_equipment_invarianti()"
    )

    # operator_event: nuova azione e i due elenchi di tipi (come added/removed_qualification_ids)
    op.execute("ALTER TABLE operator_event DROP CONSTRAINT operator_event_action_check")
    op.execute(
        "ALTER TABLE operator_event ADD CONSTRAINT operator_event_action_check CHECK ("
        "action IN ('creato', 'anagrafica_modificata', 'stato_cambiato', 'guida_modificata', "
        "'qualifiche_aggiornate', 'account_collegato', 'dotazioni_aggiornate'))"
    )
    op.execute("ALTER TABLE operator_event ADD COLUMN added_equipment_type_ids uuid[] NOT NULL DEFAULT '{}'")
    op.execute(
        "ALTER TABLE operator_event ADD COLUMN removed_equipment_type_ids uuid[] NOT NULL DEFAULT '{}'"
    )
    op.execute(
        "ALTER TABLE operator_event ADD CONSTRAINT operator_event_dotazioni_coerenti CHECK ("
        "(action = 'dotazioni_aggiornate') "
        "= (cardinality(added_equipment_type_ids) + cardinality(removed_equipment_type_ids) > 0))"
    )

    op.execute(f"ALTER TABLE {TABELLA} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {TABELLA} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {TABELLA}_tenant ON {TABELLA} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute(f"REVOKE ALL ON {TABELLA} FROM hcm_runtime")
    op.execute(f"REVOKE ALL ON {TABELLA} FROM hcm_maintenance")
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_retention') THEN
                REVOKE ALL ON {TABELLA} FROM hcm_retention;
            END IF;
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_platform') THEN
                REVOKE ALL ON {TABELLA} FROM hcm_platform;
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute(f"GRANT SELECT ON {TABELLA} TO hcm_runtime")
    op.execute(f"GRANT INSERT ({INSERT}) ON {TABELLA} TO hcm_runtime")
    op.execute(f"GRANT UPDATE (valid_to, closed_by) ON {TABELLA} TO hcm_runtime")
    op.execute(
        "GRANT INSERT (added_equipment_type_ids, removed_equipment_type_ids) ON operator_event TO hcm_runtime"
    )


def downgrade() -> None:
    # Fail closed: dotazioni ed eventi sono storico e dati dell'azienda. Con FORCE RLS anche il proprietario
    # vede solo l'azienda del contesto: si esamina ogni azienda (come 0031).
    op.execute(f"LOCK TABLE public.{TABELLA} IN SHARE ROW EXCLUSIVE MODE")
    op.execute("LOCK TABLE public.operator_event IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{TABELLA})
                    + (SELECT count(*) FROM public.operator_event WHERE action = 'dotazioni_aggiornate');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0035 rifiutato: esistono % righe di dotazioni degli operatori o '
                    'dei loro eventi; sono dati dell''azienda e non si cancellano. '
                    'Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute("ALTER TABLE operator_event DROP CONSTRAINT operator_event_dotazioni_coerenti")
    op.execute("ALTER TABLE operator_event DROP COLUMN removed_equipment_type_ids")
    op.execute("ALTER TABLE operator_event DROP COLUMN added_equipment_type_ids")
    op.execute("ALTER TABLE operator_event DROP CONSTRAINT operator_event_action_check")
    op.execute(
        "ALTER TABLE operator_event ADD CONSTRAINT operator_event_action_check CHECK ("
        "action IN ('creato', 'anagrafica_modificata', 'stato_cambiato', 'guida_modificata', "
        "'qualifiche_aggiornate', 'account_collegato'))"
    )
    op.execute(f"DROP TABLE {TABELLA}")  # elimina anche trigger, indici e policy
    op.execute("DROP FUNCTION operator_equipment_invarianti()")
