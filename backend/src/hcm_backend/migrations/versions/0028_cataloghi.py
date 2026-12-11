"""Cataloghi di qualifiche, tipi di dotazione e prestazioni (W-CFG-007; REQ-CFG-007, CA-CFG-007-01).

HCM-07 DAT-007 (`qualification`, `equipment_type`, `service_catalog`, `service_revision`,
`service_role_requirement`, `service_equipment_requirement`), DAT-019 (RLS fail closed); HCM-03 BR-CFG-004.

Tutte le tabelle sono tenant-scoped: RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id`
(come `parameter_revision`), FK composte `(tenant_id, id)`: nessun legame fra aziende, nemmeno con il
contesto giusto. Il catalogo di una nuova azienda parte VUOTO (D10): nessun dato iniziale in questa
migrazione.

Entita principali (`qualification`, `equipment_type`, `service_catalog`):
- `code` immutabile, formato come le sedi, UNIQUE (tenant_id, lower(code)) (`NORD` dopo `nord` e un
  duplicato);
- `version` (bigint, da 1) per l'`If-Match`: il trigger `catalog_entity_invarianti` la incrementa a
  ogni UPDATE
  (il chiamante non la sceglie) e vieta di cambiare `id`, `tenant_id`, `code`, `created_at`;
- nessuna cancellazione: il runtime non ha DELETE; si disattiva (`active`), l'ID resta stabile.
- `service_catalog.current_revision_id`: FK composta `(tenant_id, id, current_revision_id)` verso
  `service_revision (tenant_id, service_id, id)`: la revisione corrente e SEMPRE una revisione della stessa
  prestazione. NULL = nessuna revisione (MATCH SIMPLE: non controllato).

Revisioni e requisiti (`service_revision`, `service_role_requirement`, `service_equipment_requirement`) e
registro `catalog_event`: SOLA AGGIUNTA per chiunque, anche il proprietario (trigger contro UPDATE, DELETE e
TRUNCATE, SQLSTATE 55000). Limite noto: chi ha DDL puo disattivare i trigger.
- `service_revision`: `revision_no` da 1 e senza buchi (trigger di continuita), UNIQUE per prestazione;
  `duration_s` > 0; `effective_at` e `created_at`-equivalente dal database (`clock_timestamp()`, non concesso
  al runtime).
- Requisiti: `count` > 0; un requisito si inserisce solo nella STESSA transazione che ha creato la revisione
  (la revisione e immutabile anche nelle righe figlie: niente requisiti aggiunti dopo); la qualifica e il tipo
  di dotazione devono essere ATTIVI (seconda barriera della regola «nessuna nuova assegnazione incompatibile»,
  SQLSTATE 23514). Il requisito di dotazione per ruolo punta a un ruolo della STESSA revisione (FK composta
  `(tenant_id, service_revision_id, role_requirement_id)`; NULL = requisito comune).
- `catalog_event`: tipo di oggetto, id, azione (creato/rinominato/disattivato/riattivato/nuova_revisione),
  attore (FK composta verso `account`), `created_at` dal database; `label_before`/`label_after` (storico dei
  nomi, CHECK coerente con l'azione: creato solo `label_after`, rinominato entrambi e diversi, le altre
  azioni nessuno dei due).
- `service_revision.created_xact` (xid8, default `pg_current_xact_id()`, non concessa al runtime): la
  transazione di creazione, confrontata a 64 bit. Il trigger `service_catalog_revisione` impone che un
  cambio di `current_revision_id` punti a una revisione non NULL creata nella transazione corrente.

Privilegi minimi (REVOKE ALL poi GRANT: i privilegi predefiniti di 0005 darebbero DML completo al runtime):
`hcm_runtime` SELECT e INSERT a colonne su tutte; UPDATE a colonne SOLO su `label`/`name`, `active` e
`current_revision_id` delle entita principali (`version` la imposta il trigger, non e
concessa). Nessun privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed, come 0021 e 0027): `downgrade` rifiuta (55000, nessuna modifica) se esiste
anche una sola
riga in una qualunque delle tabelle: cataloghi, revisioni ed eventi sono storico e prova e non si cancellano.
Con le tabelle vuote toglie tutto (trigger, funzioni, tabelle); nessun'altra tabella e toccata.
Dopo l'uso reale
il rollback si fa solo dopo un export deliberato e la rimozione concordata (non automatica).

Revision ID: 0028
Revises: 0027
"""

from __future__ import annotations

from alembic import op

revision = "0028"
down_revision = "0027"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
CODICE = "^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"
ENTITA = (  # (tabella, colonna dell'etichetta)
    ("qualification", "label"),
    ("equipment_type", "label"),
    ("service_catalog", "name"),
)
TABELLE = (
    "qualification",
    "equipment_type",
    "service_catalog",
    "service_revision",
    "service_role_requirement",
    "service_equipment_requirement",
    "catalog_event",
)
# colonne inseribili dal runtime (id, created_at, effective_at, created_xact e version restano al database)
INSERT = {
    "qualification": "tenant_id, code, label, active",
    "equipment_type": "tenant_id, code, label, active",
    "service_catalog": "tenant_id, code, name, active",
    "service_revision": "tenant_id, service_id, revision_no, duration_s, actor_account_id",
    "service_role_requirement": "tenant_id, service_revision_id, qualification_id, count",
    "service_equipment_requirement": "tenant_id, service_revision_id, equipment_type_id, role_requirement_id",
    "catalog_event": "tenant_id, object_type, object_id, action, actor_account_id, label_before, label_after",
}
SOLA_AGGIUNTA = (
    "service_revision",
    "service_role_requirement",
    "service_equipment_requirement",
    "catalog_event",
)


def _rls(tabella: str) -> None:
    op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabella}_tenant ON {tabella} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )


def _entita(tabella: str, etichetta: str, extra: str = "") -> None:
    op.execute(
        f"""
        CREATE TABLE {tabella} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            code text NOT NULL CHECK (code ~ '{CODICE}'),
            {etichetta} text NOT NULL CHECK (char_length({etichetta}) BETWEEN 1 AND 120),
            active boolean NOT NULL DEFAULT true,
            {extra}
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT {tabella}_tenant_id_id_key UNIQUE (tenant_id, id)
        )
        """
    )
    op.execute(f"CREATE UNIQUE INDEX {tabella}_tenant_code_lower_key ON {tabella} (tenant_id, lower(code))")
    op.execute(
        f"CREATE TRIGGER {tabella}_invarianti BEFORE UPDATE ON {tabella} "
        "FOR EACH ROW EXECUTE FUNCTION catalog_entity_invarianti()"
    )


def upgrade() -> None:
    op.execute(
        """
        CREATE FUNCTION catalog_entity_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.code IS DISTINCT FROM OLD.code OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION '%: identificativo, azienda, codice e data di creazione sono immutabili',
                    TG_TABLE_NAME USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            RETURN NEW;
        END
        $$
        """
    )
    # Prestazione: la revisione corrente cambia solo verso una revisione NON NULL di questa transazione.
    op.execute(
        """
        CREATE FUNCTION service_catalog_revisione() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            IF NEW.current_revision_id IS DISTINCT FROM OLD.current_revision_id THEN
                SELECT true INTO v_ok FROM public.service_revision r
                WHERE r.tenant_id = NEW.tenant_id AND r.service_id = NEW.id
                  AND r.id = NEW.current_revision_id AND r.created_xact = pg_current_xact_id();
                IF v_ok IS NOT TRUE THEN
                    RAISE EXCEPTION 'service_catalog: la revisione corrente deve essere una revisione '
                        'creata nella transazione corrente' USING ERRCODE = '23514';
                END IF;
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        """
        CREATE FUNCTION catalog_sola_aggiunta() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION '%: sola aggiunta, nessuna modifica o cancellazione (%)', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )

    _entita("qualification", "label")
    _entita("equipment_type", "label")
    _entita("service_catalog", "name", "current_revision_id uuid,")

    op.execute(
        """
        CREATE TABLE service_revision (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            service_id uuid NOT NULL,
            revision_no integer NOT NULL CHECK (revision_no >= 1),
            duration_s integer NOT NULL CHECK (duration_s > 0),
            actor_account_id uuid NOT NULL,
            effective_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            created_xact xid8 NOT NULL DEFAULT pg_current_xact_id(),
            CONSTRAINT service_revision_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT service_revision_tenant_service_id_key UNIQUE (tenant_id, service_id, id),
            CONSTRAINT service_revision_numero_key UNIQUE (tenant_id, service_id, revision_no),
            CONSTRAINT service_revision_service_fk FOREIGN KEY (tenant_id, service_id)
                REFERENCES service_catalog (tenant_id, id),
            CONSTRAINT service_revision_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    # la revisione corrente e una revisione della STESSA prestazione (la FK chiude il cerchio con la tabella
    # sopra, creata prima)
    op.execute(
        "ALTER TABLE service_catalog ADD CONSTRAINT service_catalog_current_revision_fk "
        "FOREIGN KEY (tenant_id, id, current_revision_id) "
        "REFERENCES service_revision (tenant_id, service_id, id)"
    )
    op.execute(
        """
        CREATE TABLE service_role_requirement (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            service_revision_id uuid NOT NULL,
            qualification_id uuid NOT NULL,
            count integer NOT NULL CHECK (count > 0),
            CONSTRAINT service_role_requirement_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT service_role_requirement_revisione_id_key
                UNIQUE (tenant_id, service_revision_id, id),
            CONSTRAINT service_role_requirement_qualifica_key
                UNIQUE (tenant_id, service_revision_id, qualification_id),
            CONSTRAINT service_role_requirement_revision_fk FOREIGN KEY (tenant_id, service_revision_id)
                REFERENCES service_revision (tenant_id, id),
            CONSTRAINT service_role_requirement_qualification_fk FOREIGN KEY (tenant_id, qualification_id)
                REFERENCES qualification (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE service_equipment_requirement (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            service_revision_id uuid NOT NULL,
            equipment_type_id uuid NOT NULL,
            role_requirement_id uuid,
            CONSTRAINT service_equipment_requirement_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT service_equipment_requirement_unico_key
                UNIQUE NULLS NOT DISTINCT
                    (tenant_id, service_revision_id, equipment_type_id, role_requirement_id),
            CONSTRAINT service_equipment_requirement_revision_fk FOREIGN KEY (tenant_id, service_revision_id)
                REFERENCES service_revision (tenant_id, id),
            CONSTRAINT service_equipment_requirement_equipment_fk FOREIGN KEY (tenant_id, equipment_type_id)
                REFERENCES equipment_type (tenant_id, id),
            CONSTRAINT service_equipment_requirement_ruolo_fk
                FOREIGN KEY (tenant_id, service_revision_id, role_requirement_id)
                REFERENCES service_role_requirement (tenant_id, service_revision_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE catalog_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            object_type text NOT NULL CHECK (object_type IN ('qualification', 'equipment_type', 'service')),
            object_id uuid NOT NULL,
            action text NOT NULL CHECK (
                action IN ('creato', 'rinominato', 'disattivato', 'riattivato', 'nuova_revisione')
            ),
            actor_account_id uuid NOT NULL,
            label_before text CHECK (char_length(label_before) BETWEEN 1 AND 120),
            label_after text CHECK (char_length(label_after) BETWEEN 1 AND 120),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT catalog_event_nomi_coerenti CHECK (
                CASE action
                    WHEN 'creato' THEN label_before IS NULL AND label_after IS NOT NULL
                    WHEN 'rinominato' THEN label_before IS NOT NULL AND label_after IS NOT NULL
                         AND label_before <> label_after
                    ELSE label_before IS NULL AND label_after IS NULL
                END
            ),
            CONSTRAINT catalog_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT catalog_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX catalog_event_oggetto_idx ON catalog_event "
        "(tenant_id, object_type, object_id, created_at)"
    )
    op.execute(
        "CREATE INDEX service_role_requirement_qualifica_idx ON service_role_requirement "
        "(tenant_id, qualification_id)"
    )
    op.execute(
        "CREATE INDEX service_equipment_requirement_tipo_idx ON service_equipment_requirement "
        "(tenant_id, equipment_type_id)"
    )

    op.execute(
        """
        CREATE FUNCTION service_revision_continuita() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_prec integer;
        BEGIN
            SELECT max(r.revision_no) INTO v_prec FROM public.service_revision r
            WHERE r.tenant_id = NEW.tenant_id AND r.service_id = NEW.service_id;
            IF NEW.revision_no IS DISTINCT FROM COALESCE(v_prec, 0) + 1 THEN
                RAISE EXCEPTION 'service_revision: la revisione deve seguire la precedente senza buchi'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER service_revision_continuita BEFORE INSERT ON service_revision "
        "FOR EACH ROW EXECUTE FUNCTION service_revision_continuita()"
    )
    # Requisiti: solo nella transazione che ha creato la revisione e solo con elementi di catalogo attivi.
    # `created_xact` (xid8, 64 bit, default del database, non scrivibile dal runtime) = transazione corrente:
    # una revisione di una transazione precedente e chiusa.
    op.execute(
        """
        CREATE FUNCTION service_requirement_ammesso() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            SELECT true INTO v_ok FROM public.service_revision r
            WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.service_revision_id
              AND r.created_xact = pg_current_xact_id();
            IF v_ok IS NOT TRUE THEN
                RAISE EXCEPTION '%: la revisione e immutabile, i requisiti si scrivono con la revisione',
                    TG_TABLE_NAME USING ERRCODE = '23514';
            END IF;
            v_ok := NULL;
            IF TG_TABLE_NAME = 'service_role_requirement' THEN
                SELECT q.active INTO v_ok FROM public.qualification q
                WHERE q.tenant_id = NEW.tenant_id AND q.id = NEW.qualification_id FOR SHARE;
            ELSE
                SELECT e.active INTO v_ok FROM public.equipment_type e
                WHERE e.tenant_id = NEW.tenant_id AND e.id = NEW.equipment_type_id FOR SHARE;
            END IF;
            IF v_ok IS NOT TRUE THEN
                RAISE EXCEPTION '%: elemento di catalogo non attivo', TG_TABLE_NAME USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    for tabella in ("service_role_requirement", "service_equipment_requirement"):
        op.execute(
            f"CREATE TRIGGER {tabella}_ammesso BEFORE INSERT ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION service_requirement_ammesso()"
        )
    op.execute(
        "CREATE TRIGGER service_catalog_revisione BEFORE UPDATE ON service_catalog "
        "FOR EACH ROW EXECUTE FUNCTION service_catalog_revisione()"
    )
    for tabella in SOLA_AGGIUNTA:
        op.execute(
            f"CREATE TRIGGER {tabella}_no_change BEFORE UPDATE OR DELETE ON {tabella} "
            "FOR EACH ROW EXECUTE FUNCTION catalog_sola_aggiunta()"
        )
        op.execute(
            f"CREATE TRIGGER {tabella}_no_truncate BEFORE TRUNCATE ON {tabella} "
            "FOR EACH STATEMENT EXECUTE FUNCTION catalog_sola_aggiunta()"
        )

    for tabella in TABELLE:
        _rls(tabella)
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_runtime")
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_maintenance")
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({INSERT[tabella]}) ON {tabella} TO hcm_runtime")
    op.execute("GRANT UPDATE (label, active) ON qualification TO hcm_runtime")
    op.execute("GRANT UPDATE (label, active) ON equipment_type TO hcm_runtime")
    op.execute("GRANT UPDATE (name, active, current_revision_id) ON service_catalog TO hcm_runtime")


def downgrade() -> None:
    # Fail closed: cataloghi, revisioni ed eventi sono storico. Con FORCE RLS anche il proprietario vede solo
    # l'azienda del contesto: si esamina ogni azienda (come 0021 e 0027).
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
                RAISE EXCEPTION 'downgrade 0028 rifiutato: esistono % righe di cataloghi, revisioni o '
                    'eventi; sono storico e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute("ALTER TABLE service_catalog DROP CONSTRAINT service_catalog_current_revision_fk")
    for tabella in reversed(TABELLE):  # elimina anche trigger, indici e policy della tabella
        op.execute(f"DROP TABLE {tabella}")
    op.execute("DROP FUNCTION service_catalog_revisione()")
    op.execute("DROP FUNCTION service_requirement_ammesso()")
    op.execute("DROP FUNCTION service_revision_continuita()")
    op.execute("DROP FUNCTION catalog_sola_aggiunta()")
    op.execute("DROP FUNCTION catalog_entity_invarianti()")
