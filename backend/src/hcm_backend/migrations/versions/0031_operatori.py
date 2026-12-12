"""Operatori e qualifiche multiple (W-STA-001; REQ-STA-001, CA-STA-001-01).

HCM-07 DAT-010 (`operator`, `operator_qualification`), HCM-07:81 (`account.operator_id`), DAT-003 (FK
composte), DAT-019 (RLS fail closed); HCM-03 BR-RES-001. Scelte provvisorie D1, D2, D5, D6 della DoR di M05
(`docs/m05/01_DoR_M05.md` §4.1).

Tutte le tabelle sono tenant-scoped: RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id`
(come 0028-0030) e FK composte `(tenant_id, x)`: nessun legame fra aziende, nemmeno con il contesto giusto.

- `operator`: anagrafica operativa minima (D5): codice, nome, cognome, sede principale, stato, abilitazione
  alla guida (D6, vero per default). Nessun telefono, codice fiscale o email. Il CODICE (D2) e obbligatorio,
  unico per azienda senza distinzione di maiuscole (`UNIQUE (tenant_id, lower(code))`) e immutabile, come la
  sede principale (i trasferimenti sono intervalli di W-STA-002, non una modifica dell'anagrafica). Stato
  `attivo` o `non_attivo`: il motivo (elenco CHIUSO e PROVVISORIO di 4 codici, mai testo libero: da
  confermare dal titolare) c'e se e solo se `non_attivo`. `version` per l'`If-Match`: la incrementa il
  trigger a ogni UPDATE (il chiamante non la sceglie).
- `operator_qualification`: N:M con `[valid_from, valid_to)` in date (l'estremo finale e ESCLUSO; `valid_to`
  NULL = associazione aperta). Una sola associazione per (operatore, qualifica) in ogni istante: vincolo di
  esclusione (`btree_gist`, 0001) sugli intervalli. Il runtime inserisce solo associazioni APERTE di
  qualifiche ATTIVE (trigger, seconda barriera di CA-CFG-007: nessuna nuova assegnazione di una qualifica
  disattivata, SQLSTATE 23514) e puo solo CHIUDERLE (UPDATE di `valid_to` e `closed_by` da NULL): lo storico
  non si cancella ne si riscrive.
- `operator_event`: registro di SOLA AGGIUNTA (UPDATE, DELETE e TRUNCATE rifiutati per chiunque, anche il
  proprietario, SQLSTATE 55000) con SOLI codici e UUID: mai nome, cognome o codice dell'operatore (i nomi non
  entrano in storico, audit, log, outbox ne errori). Il contenuto dei campi e coerente con l'azione (CHECK).
- `account.operator_id` (HCM-07:81): FK composta `(tenant_id, operator_id)`, solo per il ruolo `operatore`
  (CHECK), al piu un account NON disattivato per operatore (indice unico parziale) e collegamento immutabile
  (trigger: da NULL a un valore una volta, mai cambiato ne tolto). Un account disattivato conserva il suo
  operatore e ne libera il posto per un nuovo account.

Privilegi minimi (REVOKE ALL poi GRANT: i privilegi predefiniti di 0005 darebbero DML completo al runtime):
`hcm_runtime` SELECT e INSERT a colonne su tutte; UPDATE a colonne SOLO su `first_name`, `last_name`,
`status`, `status_reason_code` e `driving_eligible` di `operator` e su `valid_to`/`closed_by` di
`operator_qualification`; nessun DELETE. Nessun privilegio a manutenzione, conservazione, piattaforma. Su
`account` (privilegi a colonne di 0013 e 0023) il runtime riceve INSERT e UPDATE della sola colonna
`operator_id`, protetta da CHECK, FK, indice e trigger.

Rollback (fail closed, come 0021 e 0027-0030): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche
una sola riga in `operator`, `operator_qualification` o `operator_event` (azienda per azienda: con FORCE RLS
anche il proprietario vede solo l'azienda del contesto) o un account con `operator_id`. Con le tabelle vuote
toglie colonna, vincoli, indice, trigger, funzioni e tabelle; nessun'altra tabella e toccata. Dopo l'uso
reale il rollback si fa solo dopo un export deliberato e la rimozione concordata (non automatica).

Revision ID: 0031
Revises: 0030
"""

from __future__ import annotations

from alembic import op

revision = "0031"
down_revision = "0030"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
CODICE = "^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"
# Elenco CHIUSO e PROVVISORIO dei motivi di "non attivo" (stile API-TBD-01; DoR M05 D5): da confermare dal
# titolare. Nessun testo libero; cambiarlo e una nuova migrazione.
MOTIVI = ("cessazione_rapporto", "sospensione_temporanea", "errore_inserimento", "altro")
MOTIVO = ", ".join(f"'{m}'" for m in MOTIVI)
TABELLE = ("operator", "operator_qualification", "operator_event")
INSERT = {
    "operator": "tenant_id, code, first_name, last_name, main_site_id, driving_eligible",
    "operator_qualification": "tenant_id, operator_id, qualification_id, valid_from, created_by",
    "operator_event": (
        "tenant_id, operator_id, action, actor_account_id, status_after, reason_code, "
        "driving_eligible_after, linked_account_id, added_qualification_ids, removed_qualification_ids"
    ),
}


def _rls(tabella: str) -> None:
    op.execute(f"ALTER TABLE {tabella} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {tabella}_tenant ON {tabella} "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE operator (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            code text NOT NULL CHECK (code ~ '{CODICE}'),
            first_name text NOT NULL CHECK (char_length(first_name) BETWEEN 1 AND 120),
            last_name text NOT NULL CHECK (char_length(last_name) BETWEEN 1 AND 120),
            main_site_id uuid NOT NULL,
            status text NOT NULL DEFAULT 'attivo' CHECK (status IN ('attivo', 'non_attivo')),
            status_reason_code text CHECK (status_reason_code IN ({MOTIVO})),
            driving_eligible boolean NOT NULL DEFAULT true,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT operator_motivo_coerente
                CHECK ((status = 'non_attivo') = (status_reason_code IS NOT NULL)),
            CONSTRAINT operator_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT operator_main_site_fk FOREIGN KEY (tenant_id, main_site_id)
                REFERENCES site (tenant_id, id)
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX operator_tenant_code_lower_key ON operator (tenant_id, lower(code))")
    op.execute("CREATE INDEX operator_sede_idx ON operator (tenant_id, main_site_id, id)")
    op.execute(
        """
        CREATE FUNCTION operator_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.code IS DISTINCT FROM OLD.code OR NEW.main_site_id IS DISTINCT FROM OLD.main_site_id
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'operator: identificativo, azienda, codice, sede principale e data di '
                    'creazione sono immutabili' USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER operator_invarianti BEFORE UPDATE ON operator "
        "FOR EACH ROW EXECUTE FUNCTION operator_invarianti()"
    )

    op.execute(
        """
        CREATE TABLE operator_qualification (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            operator_id uuid NOT NULL,
            qualification_id uuid NOT NULL,
            valid_from date NOT NULL,
            valid_to date,
            created_by uuid NOT NULL,
            closed_by uuid,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT operator_qualification_intervallo CHECK (valid_to IS NULL OR valid_to >= valid_from),
            CONSTRAINT operator_qualification_chiusura_coerente
                CHECK ((valid_to IS NULL) = (closed_by IS NULL)),
            CONSTRAINT operator_qualification_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT operator_qualification_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT operator_qualification_qualification_fk FOREIGN KEY (tenant_id, qualification_id)
                REFERENCES qualification (tenant_id, id),
            CONSTRAINT operator_qualification_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_qualification_closed_by_fk FOREIGN KEY (tenant_id, closed_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_qualification_no_doppia_associazione
                EXCLUDE USING gist (
                    tenant_id WITH =, operator_id WITH =, qualification_id WITH =,
                    daterange(valid_from, valid_to, '[)') WITH &&
                )
        )
        """
    )
    op.execute(
        "CREATE INDEX operator_qualification_aperte_idx ON operator_qualification "
        "(tenant_id, qualification_id) WHERE valid_to IS NULL"
    )
    op.execute(
        "CREATE INDEX operator_qualification_operatore_idx ON operator_qualification "
        "(tenant_id, operator_id, valid_from)"
    )
    op.execute(
        """
        CREATE FUNCTION operator_qualification_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.valid_to IS NOT NULL OR NEW.closed_by IS NOT NULL THEN
                    RAISE EXCEPTION 'operator_qualification: una nuova associazione nasce aperta'
                        USING ERRCODE = '23514';
                END IF;
                SELECT q.active INTO v_ok FROM public.qualification q
                WHERE q.tenant_id = NEW.tenant_id AND q.id = NEW.qualification_id FOR SHARE;
                IF v_ok IS NOT TRUE THEN
                    RAISE EXCEPTION 'operator_qualification: qualifica non attiva' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.valid_to IS NOT NULL
               OR NEW.valid_to IS NULL
               OR (NEW.id, NEW.tenant_id, NEW.operator_id, NEW.qualification_id, NEW.valid_from,
                   NEW.created_by, NEW.created_at)
                  IS DISTINCT FROM
                  (OLD.id, OLD.tenant_id, OLD.operator_id, OLD.qualification_id, OLD.valid_from,
                   OLD.created_by, OLD.created_at)
            THEN
                RAISE EXCEPTION 'operator_qualification: solo la chiusura di un''associazione aperta '
                    'e ammessa' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER operator_qualification_invarianti BEFORE INSERT OR UPDATE ON operator_qualification "
        "FOR EACH ROW EXECUTE FUNCTION operator_qualification_invarianti()"
    )

    op.execute(
        f"""
        CREATE TABLE operator_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            operator_id uuid NOT NULL,
            action text NOT NULL CHECK (
                action IN ('creato', 'anagrafica_modificata', 'stato_cambiato', 'guida_modificata',
                           'qualifiche_aggiornate', 'account_collegato')
            ),
            actor_account_id uuid NOT NULL,
            status_after text CHECK (status_after IN ('attivo', 'non_attivo')),
            reason_code text CHECK (reason_code IN ({MOTIVO})),
            driving_eligible_after boolean,
            linked_account_id uuid,
            added_qualification_ids uuid[] NOT NULL DEFAULT '{{}}',
            removed_qualification_ids uuid[] NOT NULL DEFAULT '{{}}',
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT operator_event_contenuto_coerente CHECK (
                COALESCE(CASE action
                    WHEN 'creato' THEN status_after = 'attivo' AND driving_eligible_after IS NOT NULL
                         AND reason_code IS NULL AND linked_account_id IS NULL
                    WHEN 'stato_cambiato' THEN status_after IS NOT NULL
                         AND (status_after = 'non_attivo') = (reason_code IS NOT NULL)
                         AND driving_eligible_after IS NULL AND linked_account_id IS NULL
                    WHEN 'guida_modificata' THEN driving_eligible_after IS NOT NULL AND status_after IS NULL
                         AND reason_code IS NULL AND linked_account_id IS NULL
                    WHEN 'account_collegato' THEN linked_account_id IS NOT NULL AND status_after IS NULL
                         AND reason_code IS NULL AND driving_eligible_after IS NULL
                    ELSE status_after IS NULL AND reason_code IS NULL AND driving_eligible_after IS NULL
                         AND linked_account_id IS NULL
                END, false)
            ),
            CONSTRAINT operator_event_qualifiche_coerenti CHECK (
                (action = 'qualifiche_aggiornate')
                = (cardinality(added_qualification_ids) + cardinality(removed_qualification_ids) > 0)
            ),
            CONSTRAINT operator_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT operator_event_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT operator_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_event_account_fk FOREIGN KEY (tenant_id, linked_account_id)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX operator_event_operatore_idx ON operator_event (tenant_id, operator_id, created_at)"
    )
    op.execute(
        """
        CREATE FUNCTION operator_event_sola_aggiunta() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION '%: sola aggiunta, nessuna modifica o cancellazione (%)', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER operator_event_no_change BEFORE UPDATE OR DELETE ON operator_event "
        "FOR EACH ROW EXECUTE FUNCTION operator_event_sola_aggiunta()"
    )
    op.execute(
        "CREATE TRIGGER operator_event_no_truncate BEFORE TRUNCATE ON operator_event "
        "FOR EACH STATEMENT EXECUTE FUNCTION operator_event_sola_aggiunta()"
    )

    # account.operator_id (HCM-07:81)
    op.execute("ALTER TABLE account ADD COLUMN operator_id uuid")
    op.execute(
        "ALTER TABLE account ADD CONSTRAINT account_operator_fk "
        "FOREIGN KEY (tenant_id, operator_id) REFERENCES operator (tenant_id, id)"
    )
    op.execute(
        "ALTER TABLE account ADD CONSTRAINT account_operator_solo_operatore "
        "CHECK (operator_id IS NULL OR role_code = 'operatore')"
    )
    op.execute(
        "CREATE UNIQUE INDEX account_operator_attivo_key ON account (tenant_id, operator_id) "
        "WHERE operator_id IS NOT NULL AND status <> 'disattivato'"
    )
    op.execute(
        """
        CREATE FUNCTION account_operator_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF OLD.operator_id IS NOT NULL AND NEW.operator_id IS DISTINCT FROM OLD.operator_id THEN
                RAISE EXCEPTION 'account: il collegamento all''operatore e immutabile'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER account_operator_invarianti BEFORE UPDATE OF operator_id ON account "
        "FOR EACH ROW EXECUTE FUNCTION account_operator_invarianti()"
    )

    for tabella in TABELLE:
        _rls(tabella)
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_runtime")
        op.execute(f"REVOKE ALL ON {tabella} FROM hcm_maintenance")
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_retention') THEN
                    REVOKE ALL ON {tabella} FROM hcm_retention;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_platform') THEN
                    REVOKE ALL ON {tabella} FROM hcm_platform;
                END IF;
            END
            $$
            """  # noqa: S608
        )
        op.execute(f"GRANT SELECT ON {tabella} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({INSERT[tabella]}) ON {tabella} TO hcm_runtime")
    op.execute(
        "GRANT UPDATE (first_name, last_name, status, status_reason_code, driving_eligible) "
        "ON operator TO hcm_runtime"
    )
    op.execute("GRANT UPDATE (valid_to, closed_by) ON operator_qualification TO hcm_runtime")
    # `account` ha privilegi a colonne (0013, 0023): il runtime scrive `operator_id` solo alla creazione
    # dell'account e al collegamento (il trigger lo rende immutabile una volta impostato)
    op.execute("GRANT INSERT (operator_id), UPDATE (operator_id) ON account TO hcm_runtime")


def downgrade() -> None:
    # Fail closed: operatori, qualifiche ed eventi sono storico e dati dell'azienda. Con FORCE RLS anche il
    # proprietario vede solo l'azienda del contesto: si esamina ogni azienda (come 0021 e 0027-0030).
    for tabella in TABELLE:
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute("LOCK TABLE public.account IN SHARE ROW EXCLUSIVE MODE")
    conteggi = " + ".join(f"(SELECT count(*) FROM public.{t})" for t in TABELLE)  # noqa: S608
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + {conteggi}
                    + (SELECT count(*) FROM public.account WHERE operator_id IS NOT NULL);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0031 rifiutato: esistono % righe di operatori, qualifiche, '
                    'eventi o collegamenti agli account; sono dati dell''azienda e non si cancellano. '
                    'Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute("DROP TRIGGER account_operator_invarianti ON account")
    op.execute("DROP FUNCTION account_operator_invarianti()")
    op.execute("DROP INDEX account_operator_attivo_key")
    op.execute("ALTER TABLE account DROP CONSTRAINT account_operator_solo_operatore")
    op.execute("ALTER TABLE account DROP CONSTRAINT account_operator_fk")
    op.execute("ALTER TABLE account DROP COLUMN operator_id")
    for tabella in reversed(TABELLE):  # elimina anche trigger, indici e policy della tabella
        op.execute(f"DROP TABLE {tabella}")
    op.execute("DROP FUNCTION operator_event_sola_aggiunta()")
    op.execute("DROP FUNCTION operator_qualification_invarianti()")
    op.execute("DROP FUNCTION operator_invarianti()")
