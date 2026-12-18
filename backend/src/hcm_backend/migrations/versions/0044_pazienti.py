"""Anagrafica minima del paziente, accesso per sede e domicilio versionato (W-REQ-001, W-REQ-007, W-HUB-029;
REQ-REQ-001, REQ-REQ-007, REQ-HUB-029; CA-REQ-001-01, CA-REQ-007-01, CA-HUB-029-01; HCM-07 §6 DAT-009,
DAT-003 (FK composte), DAT-019 (RLS fail closed); DEC-89 visibilita per sede, DEC-90 dati del paziente).

Tutte le tabelle sono tenant-scoped: RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id`
(come 0028-0042) e FK composte `(tenant_id, x)`: nessun legame fra aziende, nemmeno con il contesto giusto.
La visibilita per SEDE e un filtro applicativo tramite `patient_site_access` (DEC-89), non una policy: la
RLS isola le aziende, la sede la fa il servizio.

- `patient`: nome, cognome e UN telefono (obbligatori, REQ-REQ-001). Niente codice fiscale, data di nascita,
  email (DEC-90), niente dati clinici e NESSUNO stato attivo/inattivo (REQ-HUB-029): la conservazione e la
  cancellazione autorizzata si applicano alla categoria `paziente` (sotto), non a un archivio. `version` la
  incrementa il trigger a ogni UPDATE (`If-Match`). Nessuna fusione di omonimi: nessun UNIQUE su nome o
  telefono (HCM-07:116, DAT-009).
- `patient_site_access`: il paziente e visibile in una sede solo con un accesso ATTIVO (DEC-89):
  `access_basis` = `creazione` (la sede che lo crea), `richiesta` (una richiesta in quella sede, M06
  ondata 2), `trasferimento` (la destinazione di un trasferimento, ondata 6). Al piu UN accesso attivo per
  paziente e sede (indice unico parziale). L'unica modifica ammessa e la revoca (`revoked_at/by`, istante
  fissato dal database, una volta sola): lo storico degli accessi resta.
- `patient_address`: domicilio VERSIONATO (HCM-07:105, «nessuna modifica retroattiva del domicilio
  storico»). Una riga non si riscrive mai: l'unica modifica ammessa e la chiusura (`superseded_at`, istante
  del database, una volta sola); un domicilio nuovo e una NUOVA riga. Un solo domicilio corrente per paziente
  (indice unico parziale). `coordinates` e un `point` (x = est, y = nord, gradi decimali; i nomi
  latitude/longitude sono vietati dal controllo di prodotto unico TV-CFG-006) valido solo con la qualita
  `geocode_quality` dichiarata, e viceversa («coordinate e indirizzo coerenti»); qualita in un elenco chiuso
  (`manuale`, `alta`, `media`, `bassa`). `access_notes` al piu 500 caratteri (DEC-90, PROVVISORIO), testo
  libero breve senza dati clinici (l'avviso e nell'interfaccia e nel contratto).
- `patient_event`: registro di SOLA AGGIUNTA (UPDATE, DELETE e TRUNCATE rifiutati per chiunque, SQLSTATE
  55000) con SOLI codici e UUID: mai nome, telefono, indirizzo o note (DoR M06 §1.2 punto 4). Il contenuto
  e coerente con l'azione (CHECK).

Estensioni di elenchi chiusi (per espansione, nessuna riga toccata):
- `operational_history_event.aggregate_type` ammette `paziente` (solo codici e UUID, come gli altri);
- `retention_rule_revision.category` e `legal_hold.category` ammettono `paziente` (DAT-018): senza una regola
  efficace si conserva sempre; nessuna regola di produzione esiste (TBD-13, solo regole `finta:`).

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT a colonne su tutte; UPDATE a colonne
SOLO su `first_name`, `last_name`, `phone` di `patient`, su `superseded_at` di `patient_address` e su
`revoked_at/by` di `patient_site_access`; nessun DELETE. Nessun privilegio a manutenzione, conservazione,
piattaforma.

Rollback (fail closed, come 0021 e 0027-0043): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche
una sola riga delle quattro tabelle, un evento di storico `paziente` o una regola o un blocco `paziente`
(azienda per azienda). Con tutto vuoto toglie trigger, funzioni e tabelle e ripristina gli elenchi chiusi.

Revision ID: 0044
Revises: 0043
"""

from __future__ import annotations

from alembic import op

revision = "0044"
down_revision = "0043"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TELEFONO = r"^\+?[0-9][0-9 ./()-]{2,28}$"
CAP = "^[A-Za-z0-9][A-Za-z0-9 -]{1,9}$"
TABELLE = ("patient", "patient_site_access", "patient_address", "patient_event")
BASI = ("creazione", "richiesta", "trasferimento")
QUALITA = ("manuale", "alta", "media", "bassa")
AZIONI = ("creato", "anagrafica_modificata", "domicilio_registrato")
INSERT = {
    "patient": "tenant_id, first_name, last_name, phone, created_by",
    "patient_site_access": "tenant_id, patient_id, site_id, access_basis, granted_by",
    "patient_address": (
        "tenant_id, patient_id, street, civic, city, postal_code, coordinates, geocode_quality, "
        "contact_name, contact_phone, floor, lift, parking, intercom, access_notes, created_by"
    ),
    "patient_event": "tenant_id, patient_id, site_id, action, actor_account_id, address_id",
}
ELENCO_BASI = ", ".join(f"'{b}'" for b in BASI)
ELENCO_QUALITA = ", ".join(f"'{q}'" for q in QUALITA)
ELENCO_AZIONI = ", ".join(f"'{a}'" for a in AZIONI)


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
        CREATE TABLE patient (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            first_name text NOT NULL CHECK (first_name = btrim(first_name)
                AND char_length(first_name) BETWEEN 1 AND 100),
            last_name text NOT NULL CHECK (last_name = btrim(last_name)
                AND char_length(last_name) BETWEEN 1 AND 100),
            phone text NOT NULL CHECK (phone ~ '{TELEFONO}'),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT patient_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT patient_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX patient_nome_idx ON patient (tenant_id, lower(last_name), lower(first_name), id)"
    )
    op.execute(
        """
        CREATE FUNCTION patient_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.created_by IS DISTINCT FROM OLD.created_by
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'patient: identificativo, azienda, autore e data di creazione sono immutabili'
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
        "CREATE TRIGGER patient_invarianti BEFORE UPDATE ON patient "
        "FOR EACH ROW EXECUTE FUNCTION patient_invarianti()"
    )

    op.execute(
        f"""
        CREATE TABLE patient_site_access (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            patient_id uuid NOT NULL,
            site_id uuid NOT NULL,
            access_basis text NOT NULL CHECK (access_basis IN ({ELENCO_BASI})),
            granted_by uuid NOT NULL,
            granted_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            revoked_at timestamptz,
            revoked_by uuid,
            CONSTRAINT patient_site_access_revoca_coerente
                CHECK ((revoked_at IS NULL) = (revoked_by IS NULL)),
            CONSTRAINT patient_site_access_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT patient_site_access_patient_fk FOREIGN KEY (tenant_id, patient_id)
                REFERENCES patient (tenant_id, id),
            CONSTRAINT patient_site_access_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT patient_site_access_granted_by_fk FOREIGN KEY (tenant_id, granted_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT patient_site_access_revoked_by_fk FOREIGN KEY (tenant_id, revoked_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX patient_site_access_attivo_key ON patient_site_access "
        "(tenant_id, patient_id, site_id) WHERE revoked_at IS NULL"
    )
    op.execute(
        "CREATE INDEX patient_site_access_sede_idx ON patient_site_access (tenant_id, site_id, patient_id) "
        "WHERE revoked_at IS NULL"
    )
    op.execute(
        """
        CREATE FUNCTION patient_site_access_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.revoked_at IS NOT NULL OR NEW.revoked_by IS NOT NULL THEN
                    RAISE EXCEPTION 'patient_site_access: un nuovo accesso nasce attivo'
                        USING ERRCODE = '23514';
                END IF;
                NEW.granted_at := clock_timestamp();
                RETURN NEW;
            END IF;
            IF OLD.revoked_at IS NULL AND NEW.revoked_by IS NOT NULL
               AND (NEW.id, NEW.tenant_id, NEW.patient_id, NEW.site_id, NEW.access_basis, NEW.granted_by,
                    NEW.granted_at)
                   IS NOT DISTINCT FROM
                   (OLD.id, OLD.tenant_id, OLD.patient_id, OLD.site_id, OLD.access_basis, OLD.granted_by,
                    OLD.granted_at) THEN
                NEW.revoked_at := clock_timestamp();  -- l'istante lo fissa il database
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'patient_site_access: ammessa solo la revoca di un accesso attivo'
                USING ERRCODE = '23514';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER patient_site_access_invarianti BEFORE INSERT OR UPDATE ON patient_site_access "
        "FOR EACH ROW EXECUTE FUNCTION patient_site_access_invarianti()"
    )

    op.execute(
        f"""
        CREATE TABLE patient_address (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            patient_id uuid NOT NULL,
            street text NOT NULL CHECK (char_length(btrim(street)) BETWEEN 1 AND 120),
            civic text NOT NULL CHECK (char_length(btrim(civic)) BETWEEN 1 AND 20),
            city text NOT NULL CHECK (char_length(btrim(city)) BETWEEN 1 AND 80),
            postal_code text CHECK (postal_code ~ '{CAP}'),
            coordinates point,
            geocode_quality text CHECK (geocode_quality IN ({ELENCO_QUALITA})),
            contact_name text CHECK (char_length(btrim(contact_name)) BETWEEN 1 AND 100),
            contact_phone text CHECK (contact_phone ~ '{TELEFONO}'),
            floor text CHECK (char_length(btrim(floor)) BETWEEN 1 AND 20),
            lift boolean,
            parking text CHECK (char_length(btrim(parking)) BETWEEN 1 AND 100),
            intercom text CHECK (char_length(btrim(intercom)) BETWEEN 1 AND 50),
            access_notes text CHECK (char_length(access_notes) BETWEEN 1 AND 500),
            effective_from timestamptz NOT NULL DEFAULT clock_timestamp(),
            superseded_at timestamptz,
            created_by uuid NOT NULL,
            CONSTRAINT patient_address_coordinate_coerenti
                CHECK ((coordinates IS NULL) = (geocode_quality IS NULL)),
            CONSTRAINT patient_address_coordinate_valide
                CHECK (coordinates IS NULL OR (coordinates[0] BETWEEN -180 AND 180
                                               AND coordinates[1] BETWEEN -90 AND 90)),
            CONSTRAINT patient_address_validita
                CHECK (superseded_at IS NULL OR superseded_at >= effective_from),
            CONSTRAINT patient_address_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT patient_address_tenant_patient_id_key UNIQUE (tenant_id, patient_id, id),
            CONSTRAINT patient_address_patient_fk FOREIGN KEY (tenant_id, patient_id)
                REFERENCES patient (tenant_id, id),
            CONSTRAINT patient_address_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX patient_address_corrente_key ON patient_address (tenant_id, patient_id) "
        "WHERE superseded_at IS NULL"
    )
    op.execute(
        "CREATE INDEX patient_address_storico_idx ON patient_address (tenant_id, patient_id, effective_from)"
    )
    op.execute(
        """
        CREATE FUNCTION patient_address_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.superseded_at IS NOT NULL THEN
                    RAISE EXCEPTION 'patient_address: un nuovo domicilio nasce corrente'
                        USING ERRCODE = '23514';
                END IF;
                NEW.effective_from := clock_timestamp();  -- l'istante lo fissa il database
                RETURN NEW;
            END IF;
            -- UPDATE: l'unica modifica e la chiusura del domicilio corrente; il resto non si riscrive mai
            IF OLD.superseded_at IS NULL AND NEW.superseded_at IS NOT NULL
               AND to_jsonb(NEW) - 'superseded_at' IS NOT DISTINCT FROM to_jsonb(OLD) - 'superseded_at' THEN
                NEW.superseded_at := clock_timestamp();
                RETURN NEW;
            END IF;
            RAISE EXCEPTION 'patient_address: il domicilio storico non si riscrive, si chiude e se ne '
                'crea uno nuovo'
                USING ERRCODE = '23514';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER patient_address_invarianti BEFORE INSERT OR UPDATE ON patient_address "
        "FOR EACH ROW EXECUTE FUNCTION patient_address_invarianti()"
    )

    op.execute(
        f"""
        CREATE TABLE patient_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            patient_id uuid NOT NULL,
            site_id uuid NOT NULL,
            action text NOT NULL CHECK (action IN ({ELENCO_AZIONI})),
            actor_account_id uuid NOT NULL,
            address_id uuid,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT patient_event_contenuto_coerente CHECK (
                (action = 'domicilio_registrato') = (address_id IS NOT NULL)
            ),
            CONSTRAINT patient_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT patient_event_patient_fk FOREIGN KEY (tenant_id, patient_id)
                REFERENCES patient (tenant_id, id),
            CONSTRAINT patient_event_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT patient_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT patient_event_address_fk FOREIGN KEY (tenant_id, patient_id, address_id)
                REFERENCES patient_address (tenant_id, patient_id, id)
        )
        """
    )
    op.execute("CREATE INDEX patient_event_paziente_idx ON patient_event (tenant_id, patient_id, created_at)")
    op.execute(
        """
        CREATE FUNCTION patient_event_sola_aggiunta() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION '%: sola aggiunta, nessuna modifica o cancellazione (%)', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER patient_event_no_change BEFORE UPDATE OR DELETE ON patient_event "
        "FOR EACH ROW EXECUTE FUNCTION patient_event_sola_aggiunta()"
    )
    op.execute(
        "CREATE TRIGGER patient_event_no_truncate BEFORE TRUNCATE ON patient_event "
        "FOR EACH STATEMENT EXECUTE FUNCTION patient_event_sola_aggiunta()"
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
    op.execute("GRANT UPDATE (first_name, last_name, phone) ON patient TO hcm_runtime")
    op.execute("GRANT UPDATE (superseded_at) ON patient_address TO hcm_runtime")
    op.execute("GRANT UPDATE (revoked_at, revoked_by) ON patient_site_access TO hcm_runtime")

    # Elenchi chiusi estesi con `paziente` (nessuna riga toccata).
    op.execute(
        "ALTER TABLE operational_history_event DROP CONSTRAINT operational_history_event_aggregate_type_check"
    )
    op.execute(
        "ALTER TABLE operational_history_event ADD CONSTRAINT operational_history_event_aggregate_type_check "
        "CHECK (aggregate_type IN ('account_permessi', 'visita', 'paziente'))"
    )
    for tabella in ("retention_rule_revision", "legal_hold"):
        op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {tabella}_category_check")
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_category_check "
            "CHECK (category IN ('storico_operativo', 'audit_sicurezza', 'paziente'))"
        )


def downgrade() -> None:
    # Fail closed: pazienti, accessi, domicili ed eventi sono dati dell'azienda. Con FORCE RLS anche il
    # proprietario vede solo l'azienda del contesto: si esamina ogni azienda (come 0021 e 0027-0043).
    for tabella in (*TABELLE, "operational_history_event", "retention_rule_revision", "legal_hold"):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    conteggi = " + ".join(f"(SELECT count(*) FROM public.{t})" for t in TABELLE)  # noqa: S608
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + {conteggi}
                    + (SELECT count(*) FROM public.operational_history_event
                       WHERE aggregate_type = 'paziente')
                    + (SELECT count(*) FROM public.retention_rule_revision WHERE category = 'paziente')
                    + (SELECT count(*) FROM public.legal_hold WHERE category = 'paziente');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0044 rifiutato: esistono % righe di pazienti, accessi, domicili, '
                    'eventi, storico, regole o blocchi di conservazione della categoria paziente; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute(
        "ALTER TABLE operational_history_event DROP CONSTRAINT operational_history_event_aggregate_type_check"
    )
    op.execute(
        "ALTER TABLE operational_history_event ADD CONSTRAINT operational_history_event_aggregate_type_check "
        "CHECK (aggregate_type IN ('account_permessi', 'visita'))"
    )
    for tabella in ("retention_rule_revision", "legal_hold"):
        op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {tabella}_category_check")
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_category_check "
            "CHECK (category IN ('storico_operativo', 'audit_sicurezza'))"
        )
    for tabella in ("patient_event", "patient_address", "patient_site_access", "patient"):
        op.execute(f"DROP TABLE {tabella}")  # elimina anche trigger, indici, vincoli e policy della tabella
    op.execute("DROP FUNCTION patient_event_sola_aggiunta()")
    op.execute("DROP FUNCTION patient_address_invarianti()")
    op.execute("DROP FUNCTION patient_site_access_invarianti()")
    op.execute("DROP FUNCTION patient_invarianti()")
