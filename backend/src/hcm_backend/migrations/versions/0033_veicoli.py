"""Anagrafica e calendario dei veicoli (W-VEH-002; REQ-VEH-002, CA-VEH-002-01, BR-VEH-001).

HCM-07 §8 (`vehicle`, `vehicle_unavailability`), DAT-011, DAT-003 (FK composte), DAT-019 (RLS fail closed);
HCM-08 r.122-124; scelta D7 del titolare (scheda del 2026-12-12: targa FACOLTATIVA; se presente normalizzata e
unica nell'azienda) e motivi provvisori manutenzione, guasto, preparazione, altro (DoR M05 §4.2).

Tutte le tabelle sono tenant-scoped: RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id`
(come 0028-0032) e FK composte `(tenant_id, x)`: nessun legame fra aziende, nemmeno con il contesto giusto.

- `vehicle`: codice (obbligatorio, scelto dall'azienda, unico per azienda senza distinzione di maiuscole,
  IMMUTABILE come il codice operatore: e l'identificativo del mezzo), targa FACOLTATIVA e NORMALIZZATA (solo
  lettere maiuscole e cifre, 2-10 caratteri: spazi e trattini tolti dall'applicazione; se presente unica per
  azienda; correggibile o rimovibile), sede (IMMUTABILE: «sede non
  intercambiabile», HCM-07:140), stato `attivo` o `non_attivo` (un veicolo non attivo non e mai
  disponibile). Nessun campo di polizze, scadenze assicurative o compatibilita (REQ-VEH-002). `version` per
  l'`If-Match`: la incrementa il trigger a ogni UPDATE.
- `vehicle_unavailability`: periodo di indisponibilita (fatto reale, distinto dall'impegno: HCM-07:141).
  `period` e un `tstzrange` semiaperto `[inizio, fine)`, non vuoto, con l'inizio obbligatorio e la fine
  FACOLTATIVA (`upper_inf`: guasto senza fine nota, da chiudere con la fine anticipata). Motivo: elenco CHIUSO
  e PROVVISORIO di 4 codici (D7, stile API-TBD-01), mai testo libero. `source` = `manuale` (l'unica origine in
  W-VEH-002; il rientro con preparazione arriva con W-VEH-007). Le indisponibilita POSSONO sovrapporsi fra
  loro e NON entrano in alcun vincolo di esclusione (HCM-07:184: le indisponibilita reali non sono impegni).
  Invarianti per trigger, come le assegnazioni della 0032: all'INSERT l'inizio non precede `now()` di piu di
  5 minuti (nessuna indisponibilita retroattiva: il passato non si riscrive) e la riga nasce attiva; poi,
  finche non e annullata ne conclusa, solo fine anticipata (anche ripetuta: la fine scende, mai sotto
  `now()`) o annullamento (solo prima dell'inizio, anche dopo un accorciamento); gli istanti di fine
  anticipata e annullamento li fissa il trigger con `now()`. Una riga annullata o conclusa non si tocca piu.
  Nessun DELETE: lo storico resta. L'evento che cita un blocco cita un blocco DELLO STESSO veicolo (FK
  composta con `vehicle_id`).
- `vehicle_event`: registro di SOLA AGGIUNTA (UPDATE, DELETE e TRUNCATE rifiutati per chiunque, SQLSTATE
  55000) con SOLI codici e UUID: mai codice o targa del veicolo (le targhe non entrano in storico, audit, log,
  outbox ne errori; DoR M05 §1.2 punto 9). Il contenuto dei campi e coerente con l'azione (CHECK).

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT a colonne su tutte; UPDATE a colonne
SOLO su `plate_normalized` e `status` di `vehicle` e su `period`, `ended_early_at/by`, `cancelled_at/by` di
`vehicle_unavailability`; nessun DELETE. Nessun privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed, come 0021 e 0027-0032): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche
una sola riga in una delle tre tabelle (azienda per azienda). Con le tabelle vuote toglie trigger, funzioni e
tabelle; nessun'altra tabella e toccata.

Revision ID: 0033
Revises: 0032
"""

from __future__ import annotations

from alembic import op

revision = "0033"
down_revision = "0032"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
CODICE = "^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"
TARGA = "^[A-Z0-9]{2,10}$"
# Elenco CHIUSO e PROVVISORIO dei motivi di indisponibilita (D7, stile API-TBD-01): da confermare in blocco
# dal titolare. Nessun testo libero; cambiarlo e una nuova migrazione.
MOTIVI = ("manutenzione", "guasto", "preparazione", "altro")
MOTIVO = ", ".join(f"'{m}'" for m in MOTIVI)
TABELLE = ("vehicle", "vehicle_unavailability", "vehicle_event")
INSERT = {
    "vehicle": "tenant_id, site_id, code, plate_normalized",
    "vehicle_unavailability": "tenant_id, vehicle_id, period, reason_code, source, created_by",
    "vehicle_event": "tenant_id, vehicle_id, action, actor_account_id, status_after, unavailability_id",
}
PERIODO_VALIDO = (
    "NOT isempty(period) AND NOT lower_inf(period) AND lower_inc(period) AND NOT upper_inc(period)"
)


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
        CREATE TABLE vehicle (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            code text NOT NULL CHECK (code ~ '{CODICE}'),
            plate_normalized text CHECK (plate_normalized ~ '{TARGA}'),
            status text NOT NULL DEFAULT 'attivo' CHECK (status IN ('attivo', 'non_attivo')),
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            updated_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT vehicle_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT vehicle_tenant_plate_key UNIQUE (tenant_id, plate_normalized),
            CONSTRAINT vehicle_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id)
        )
        """
    )
    op.execute("CREATE UNIQUE INDEX vehicle_tenant_code_lower_key ON vehicle (tenant_id, lower(code))")
    op.execute("CREATE INDEX vehicle_sede_idx ON vehicle (tenant_id, site_id, id)")
    op.execute(
        """
        CREATE FUNCTION vehicle_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF NEW.id IS DISTINCT FROM OLD.id OR NEW.tenant_id IS DISTINCT FROM OLD.tenant_id
               OR NEW.code IS DISTINCT FROM OLD.code OR NEW.site_id IS DISTINCT FROM OLD.site_id
               OR NEW.created_at IS DISTINCT FROM OLD.created_at THEN
                RAISE EXCEPTION 'vehicle: identificativo, azienda, codice, sede e data di creazione sono '
                    'immutabili' USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            NEW.updated_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER vehicle_invarianti BEFORE UPDATE ON vehicle "
        "FOR EACH ROW EXECUTE FUNCTION vehicle_invarianti()"
    )

    op.execute(
        f"""
        CREATE TABLE vehicle_unavailability (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            vehicle_id uuid NOT NULL,
            period tstzrange NOT NULL,
            reason_code text NOT NULL CHECK (reason_code IN ({MOTIVO})),
            source text NOT NULL DEFAULT 'manuale' CHECK (source IN ('manuale')),
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            ended_early_at timestamptz,
            ended_early_by uuid,
            cancelled_at timestamptz,
            cancelled_by uuid,
            CONSTRAINT vehicle_unavailability_periodo CHECK ({PERIODO_VALIDO}),
            CONSTRAINT vehicle_unavailability_fine_coerente
                CHECK ((ended_early_at IS NULL) = (ended_early_by IS NULL)),
            CONSTRAINT vehicle_unavailability_annullamento_coerente
                CHECK ((cancelled_at IS NULL) = (cancelled_by IS NULL)),
            CONSTRAINT vehicle_unavailability_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT vehicle_unavailability_tenant_vehicle_id_key UNIQUE (tenant_id, vehicle_id, id),
            CONSTRAINT vehicle_unavailability_vehicle_fk FOREIGN KEY (tenant_id, vehicle_id)
                REFERENCES vehicle (tenant_id, id),
            CONSTRAINT vehicle_unavailability_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT vehicle_unavailability_ended_early_by_fk FOREIGN KEY (tenant_id, ended_early_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT vehicle_unavailability_cancelled_by_fk FOREIGN KEY (tenant_id, cancelled_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX vehicle_unavailability_periodo_idx ON vehicle_unavailability "
        "USING gist (tenant_id, vehicle_id, period) WHERE cancelled_at IS NULL"
    )
    op.execute(
        """
        CREATE FUNCTION vehicle_unavailability_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.ended_early_at IS NOT NULL OR NEW.cancelled_at IS NOT NULL THEN
                    RAISE EXCEPTION 'vehicle_unavailability: una nuova indisponibilita nasce attiva'
                        USING ERRCODE = '23514';
                END IF;
                -- Nessuna indisponibilita retroattiva (il passato non si riscrive): tolleranza di 5 minuti
                -- per lo scarto fra l'orologio dell'applicazione e quello del DB.
                IF lower(NEW.period) < now() - interval '5 minutes' THEN
                    RAISE EXCEPTION 'vehicle_unavailability: l''inizio non puo essere nel passato '
                        '(tolleranza 5 minuti)' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            -- UPDATE: solo su una riga non annullata e non ancora conclusa
            IF OLD.cancelled_at IS NOT NULL
               OR (NOT upper_inf(OLD.period) AND upper(OLD.period) <= now()) THEN
                RAISE EXCEPTION 'vehicle_unavailability: indisponibilita annullata o gia conclusa'
                    USING ERRCODE = '23514';
            END IF;
            IF (NEW.id, NEW.tenant_id, NEW.vehicle_id, NEW.reason_code, NEW.source, NEW.created_by,
                NEW.created_at, lower(NEW.period))
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.vehicle_id, OLD.reason_code, OLD.source, OLD.created_by,
                OLD.created_at, lower(OLD.period)) THEN
                RAISE EXCEPTION 'vehicle_unavailability: identita, veicolo, motivo e inizio sono immutabili'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.cancelled_at IS NOT NULL THEN
                -- annullamento: solo prima dell'inizio, periodo e fine anticipata invariati
                IF NEW.period IS DISTINCT FROM OLD.period
                   OR (NEW.ended_early_at, NEW.ended_early_by) IS DISTINCT FROM
                      (OLD.ended_early_at, OLD.ended_early_by)
                   OR now() >= lower(OLD.period) THEN
                    RAISE EXCEPTION 'vehicle_unavailability: l''annullamento e ammesso solo prima '
                        'dell''inizio' USING ERRCODE = '23514';
                END IF;
                NEW.cancelled_at := now();  -- l'istante lo fissa il database, non il chiamante
            ELSIF NEW.ended_early_at IS NOT NULL THEN
                -- fine anticipata (anche ripetuta): la fine scende o diventa finita, mai sotto l'istante
                -- corrente
                IF upper_inf(NEW.period)
                   OR NOT (upper_inf(OLD.period) OR upper(NEW.period) < upper(OLD.period))
                   OR upper(NEW.period) < now() THEN
                    RAISE EXCEPTION 'vehicle_unavailability: la fine puo solo anticipare e non scendere '
                        'sotto l''istante corrente' USING ERRCODE = '23514';
                END IF;
                NEW.ended_early_at := now();
            ELSE
                RAISE EXCEPTION 'vehicle_unavailability: solo fine anticipata o annullamento'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER vehicle_unavailability_invarianti BEFORE INSERT OR UPDATE ON vehicle_unavailability "
        "FOR EACH ROW EXECUTE FUNCTION vehicle_unavailability_invarianti()"
    )

    op.execute(
        """
        CREATE TABLE vehicle_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            vehicle_id uuid NOT NULL,
            action text NOT NULL CHECK (
                action IN ('creato', 'targa_modificata', 'stato_cambiato', 'indisponibilita_registrata',
                           'indisponibilita_terminata', 'indisponibilita_annullata')
            ),
            actor_account_id uuid NOT NULL,
            status_after text CHECK (status_after IN ('attivo', 'non_attivo')),
            unavailability_id uuid,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT vehicle_event_contenuto_coerente CHECK (
                COALESCE(CASE
                    WHEN action IN ('creato', 'stato_cambiato') THEN status_after IS NOT NULL
                         AND unavailability_id IS NULL
                    WHEN action LIKE 'indisponibilita_%' THEN unavailability_id IS NOT NULL
                         AND status_after IS NULL
                    ELSE status_after IS NULL AND unavailability_id IS NULL
                END, false)
            ),
            CONSTRAINT vehicle_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT vehicle_event_vehicle_fk FOREIGN KEY (tenant_id, vehicle_id)
                REFERENCES vehicle (tenant_id, id),
            CONSTRAINT vehicle_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT vehicle_event_unavailability_fk FOREIGN KEY (tenant_id, vehicle_id, unavailability_id)
                REFERENCES vehicle_unavailability (tenant_id, vehicle_id, id)
        )
        """
    )
    op.execute("CREATE INDEX vehicle_event_veicolo_idx ON vehicle_event (tenant_id, vehicle_id, created_at)")
    op.execute(
        """
        CREATE FUNCTION vehicle_event_sola_aggiunta() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            RAISE EXCEPTION '%: sola aggiunta, nessuna modifica o cancellazione (%)', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER vehicle_event_no_change BEFORE UPDATE OR DELETE ON vehicle_event "
        "FOR EACH ROW EXECUTE FUNCTION vehicle_event_sola_aggiunta()"
    )
    op.execute(
        "CREATE TRIGGER vehicle_event_no_truncate BEFORE TRUNCATE ON vehicle_event "
        "FOR EACH STATEMENT EXECUTE FUNCTION vehicle_event_sola_aggiunta()"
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
    op.execute("GRANT UPDATE (plate_normalized, status) ON vehicle TO hcm_runtime")
    op.execute(
        "GRANT UPDATE (period, ended_early_at, ended_early_by, cancelled_at, cancelled_by) "
        "ON vehicle_unavailability TO hcm_runtime"
    )


def downgrade() -> None:
    # Fail closed: veicoli, indisponibilita ed eventi sono storico e dati dell'azienda. Con FORCE RLS anche il
    # proprietario vede solo l'azienda del contesto: si esamina ogni azienda (come 0021 e 0027-0032).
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
                RAISE EXCEPTION 'downgrade 0033 rifiutato: esistono % righe di veicoli, indisponibilita o '
                    'eventi; sono dati dell''azienda e non si cancellano. '
                    'Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    for tabella in ("vehicle_event", "vehicle_unavailability", "vehicle"):
        op.execute(f"DROP TABLE {tabella}")  # elimina anche trigger, indici, vincoli e policy della tabella
    op.execute("DROP FUNCTION vehicle_event_sola_aggiunta()")
    op.execute("DROP FUNCTION vehicle_unavailability_invarianti()")
    op.execute("DROP FUNCTION vehicle_invarianti()")
