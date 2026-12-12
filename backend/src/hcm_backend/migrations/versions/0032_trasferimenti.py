"""Sede principale e trasferimenti a richiesta e risposta (W-STA-002; REQ-STA-002, CA-STA-002-01).

HCM-07 DAT-010 (`operator_site_assignment`: intervalli esclusivi, sede principale come fallback, risoluzione
temporale unica), HCM-03 BR-ORG-003, HCM-04 SV-05, HCM-02 INT-09; DEC-72 (trasferimento a richiesta e
risposta fra sedi della stessa azienda), DAT-003 (FK composte), DAT-019 (RLS fail closed). Scelte
provvisorie A, B, C della scheda al titolare del 2026-12-12 (`docs/m05/pacchetti/W-STA-002.md`).

Entrambe le tabelle sono tenant-scoped: RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id`
(come 0028-0031) e FK composte `(tenant_id, x)`: un trasferimento fra aziende e impossibile per costruzione
(sede, operatore, qualifica e account devono essere della stessa azienda), nemmeno con il contesto giusto.

- `operator_site_assignment`: assegnazione TEMPORANEA di un operatore a un'altra sede. `period` e un
  `tstzrange` semiaperto `[inizio, fine)`, non vuoto, con entrambi gli estremi (la fine e obbligatoria: scelta
  B, nessuna durata massima in M05). `origin_site_id` e SEMPRE la sede principale dell'operatore (trigger:
  niente catene di trasferimenti); `destination_site_id` e diversa. La sede principale resta
  `operator.main_site_id`, il fallback fuori da ogni assegnazione. `EXCLUDE USING gist (tenant_id,
  operator_id, period &&) WHERE (cancelled_at IS NULL)`: un operatore ha UNA sede operativa in ogni
  istante (BR-ORG-003).
  Invarianti per trigger: l'inizio non cambia mai; la fine puo solo SCENDERE e mai sotto `now()` (fine
  anticipata, con `ended_early_at/by`); l'annullamento (`cancelled_at/by`) e ammesso solo PRIMA dell'inizio;
  una riga annullata o terminata in anticipo non si tocca piu. Nessun DELETE: lo storico resta.
  All'INSERT l'inizio non puo precedere `now()` di piu di 5 minuti (tolleranza per lo scarto di orologio fra
  applicazione e DB); indice unico parziale `(tenant_id, request_id) WHERE request_id IS NOT NULL`: una
  richiesta genera al piu un'assegnazione.
- `operator_transfer_request`: richiesta della sede di DESTINAZIONE alla sede di ORIGINE. Per PERSONA
  (`operator_id`, sede principale = origine) oppure per FIGURA (`qualification_id`; l'origine sceglie
  l'operatore all'accettazione): esattamente uno dei due. Stato `in_attesa`, `accettata`, `rifiutata`,
  `ritirata` (la scadenza e CALCOLATA in lettura dal periodo). Nessun testo libero (scelta C: nessun motivo di
  rifiuto). Dopo l'accettazione `assignment_id` punta all'assegnazione creata nella STESSA transazione; il
  trigger verifica che sia coerente (stesse sedi, stesso operatore, periodo contenuto). Le due FK circolari
  (`request_id`, `assignment_id`) sono `DEFERRABLE INITIALLY IMMEDIATE`: solo la pulizia dei dati di prova le
  rinvia.
- `version` per l'`If-Match`: la incrementa il trigger a ogni UPDATE (il chiamante non la sceglie).

Privilegi minimi (REVOKE ALL poi GRANT: i privilegi predefiniti di 0005 darebbero DML completo al runtime):
`hcm_runtime` SELECT e INSERT a colonne; UPDATE a colonne SOLO su `period`, `ended_early_at/by`,
`cancelled_at/by` dell'assegnazione e su `state`, `decided_by/at`, `assignment_id` della richiesta; nessun
DELETE. Nessun privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed, come 0021 e 0027-0031): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche
una sola riga in una delle due tabelle (azienda per azienda: con FORCE RLS anche il proprietario vede solo
l'azienda del contesto). Con le tabelle vuote toglie vincoli, trigger, funzioni e tabelle; nessun'altra
tabella e toccata. Dopo l'uso reale il rollback si fa solo dopo un export deliberato (non automatico).

Revision ID: 0032
Revises: 0031
"""

from __future__ import annotations

from alembic import op

revision = "0032"
down_revision = "0031"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLE = ("operator_transfer_request", "operator_site_assignment")
INSERT = {
    "operator_site_assignment": (
        "tenant_id, operator_id, origin_site_id, destination_site_id, period, request_id, approved_by"
    ),
    "operator_transfer_request": (
        "tenant_id, destination_site_id, origin_site_id, operator_id, qualification_id, period, requested_by"
    ),
}
PERIODO_VALIDO = (
    "NOT isempty(period) AND NOT lower_inf(period) AND NOT upper_inf(period) "
    "AND lower_inc(period) AND NOT upper_inc(period)"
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
        CREATE TABLE operator_transfer_request (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            destination_site_id uuid NOT NULL,
            origin_site_id uuid NOT NULL,
            operator_id uuid,
            qualification_id uuid,
            period tstzrange NOT NULL,
            state text NOT NULL DEFAULT 'in_attesa'
                CHECK (state IN ('in_attesa', 'accettata', 'rifiutata', 'ritirata')),
            requested_by uuid NOT NULL,
            requested_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            decided_by uuid,
            decided_at timestamptz,
            assignment_id uuid,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT operator_transfer_request_sedi_diverse CHECK (origin_site_id <> destination_site_id),
            CONSTRAINT operator_transfer_request_persona_o_figura
                CHECK ((operator_id IS NULL) <> (qualification_id IS NULL)),
            CONSTRAINT operator_transfer_request_periodo CHECK ({PERIODO_VALIDO}),
            CONSTRAINT operator_transfer_request_decisione_coerente
                CHECK ((state = 'in_attesa') = (decided_by IS NULL)
                       AND (decided_by IS NULL) = (decided_at IS NULL)),
            CONSTRAINT operator_transfer_request_assegnazione_coerente
                CHECK ((state = 'accettata') = (assignment_id IS NOT NULL)),
            CONSTRAINT operator_transfer_request_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT operator_transfer_request_destination_fk FOREIGN KEY (tenant_id, destination_site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT operator_transfer_request_origin_fk FOREIGN KEY (tenant_id, origin_site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT operator_transfer_request_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT operator_transfer_request_qualification_fk FOREIGN KEY (tenant_id, qualification_id)
                REFERENCES qualification (tenant_id, id),
            CONSTRAINT operator_transfer_request_requested_by_fk FOREIGN KEY (tenant_id, requested_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_transfer_request_decided_by_fk FOREIGN KEY (tenant_id, decided_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX operator_transfer_request_origine_idx ON operator_transfer_request "
        "(tenant_id, origin_site_id, state, id)"
    )
    op.execute(
        "CREATE INDEX operator_transfer_request_destinazione_idx ON operator_transfer_request "
        "(tenant_id, destination_site_id, state, id)"
    )

    op.execute(
        f"""
        CREATE TABLE operator_site_assignment (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            operator_id uuid NOT NULL,
            origin_site_id uuid NOT NULL,
            destination_site_id uuid NOT NULL,
            period tstzrange NOT NULL,
            kind text NOT NULL DEFAULT 'temporaneo' CHECK (kind = 'temporaneo'),
            request_id uuid,
            approved_by uuid NOT NULL,
            approved_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            ended_early_at timestamptz,
            ended_early_by uuid,
            cancelled_at timestamptz,
            cancelled_by uuid,
            version bigint NOT NULL DEFAULT 1 CHECK (version >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT operator_site_assignment_sedi_diverse CHECK (origin_site_id <> destination_site_id),
            CONSTRAINT operator_site_assignment_periodo CHECK ({PERIODO_VALIDO}),
            CONSTRAINT operator_site_assignment_fine_anticipata_coerente
                CHECK ((ended_early_at IS NULL) = (ended_early_by IS NULL)),
            CONSTRAINT operator_site_assignment_annullo_coerente
                CHECK ((cancelled_at IS NULL) = (cancelled_by IS NULL)),
            CONSTRAINT operator_site_assignment_fine_o_annullo
                CHECK (ended_early_at IS NULL OR cancelled_at IS NULL),
            CONSTRAINT operator_site_assignment_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT operator_site_assignment_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT operator_site_assignment_origin_fk FOREIGN KEY (tenant_id, origin_site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT operator_site_assignment_destination_fk FOREIGN KEY (tenant_id, destination_site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT operator_site_assignment_request_fk FOREIGN KEY (tenant_id, request_id)
                REFERENCES operator_transfer_request (tenant_id, id) DEFERRABLE INITIALLY IMMEDIATE,
            CONSTRAINT operator_site_assignment_approved_by_fk FOREIGN KEY (tenant_id, approved_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_site_assignment_ended_early_by_fk FOREIGN KEY (tenant_id, ended_early_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_site_assignment_cancelled_by_fk FOREIGN KEY (tenant_id, cancelled_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operator_site_assignment_esclusiva
                EXCLUDE USING gist (tenant_id WITH =, operator_id WITH =, period WITH &&)
                WHERE (cancelled_at IS NULL)
        )
        """
    )
    op.execute(
        "ALTER TABLE operator_transfer_request ADD CONSTRAINT operator_transfer_request_assignment_fk "
        "FOREIGN KEY (tenant_id, assignment_id) REFERENCES operator_site_assignment (tenant_id, id) "
        "DEFERRABLE INITIALLY IMMEDIATE"
    )
    # Una richiesta genera al piu UNA assegnazione (anche se la riga della richiesta e gia decisa).
    op.execute(
        "CREATE UNIQUE INDEX operator_site_assignment_richiesta_key ON operator_site_assignment "
        "(tenant_id, request_id) WHERE request_id IS NOT NULL"
    )
    op.execute(
        "CREATE INDEX operator_site_assignment_operatore_idx ON operator_site_assignment "
        "(tenant_id, operator_id, (lower(period)))"
    )
    op.execute(
        "CREATE INDEX operator_site_assignment_destinazione_idx ON operator_site_assignment "
        "(tenant_id, destination_site_id, (lower(period)))"
    )
    op.execute(
        "CREATE INDEX operator_site_assignment_origine_idx ON operator_site_assignment "
        "(tenant_id, origin_site_id, (lower(period)))"
    )

    # Assegnazione: origine = sede principale (niente catene), richiesta coerente; poi solo fine anticipata o
    # annullamento. Il trigger legge `operator` e la richiesta con i nomi qualificati: `search_path` fisso.
    op.execute(
        """
        CREATE FUNCTION operator_site_assignment_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_principale uuid; v_ok boolean;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                SELECT o.main_site_id INTO v_principale FROM public.operator o
                WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.operator_id;
                IF v_principale IS DISTINCT FROM NEW.origin_site_id THEN
                    RAISE EXCEPTION 'operator_site_assignment: l''origine e la sede principale '
                        'dell''operatore' USING ERRCODE = '23514';
                END IF;
                IF NEW.ended_early_at IS NOT NULL OR NEW.cancelled_at IS NOT NULL THEN
                    RAISE EXCEPTION 'operator_site_assignment: una nuova assegnazione nasce attiva'
                        USING ERRCODE = '23514';
                END IF;
                -- Un inizio nel passato non e mai ammesso (il lavoro gia svolto non si riassegna): tolleranza
                -- di 5 minuti per lo scarto fra l'orologio dell'applicazione e quello del DB.
                IF lower(NEW.period) < now() - interval '5 minutes' THEN
                    RAISE EXCEPTION 'operator_site_assignment: l''inizio non puo essere nel passato '
                        '(tolleranza 5 minuti)' USING ERRCODE = '23514';
                END IF;
                IF NEW.request_id IS NOT NULL THEN
                    SELECT true INTO v_ok FROM public.operator_transfer_request r
                    WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.request_id AND r.state = 'in_attesa'
                      AND r.origin_site_id = NEW.origin_site_id
                      AND r.destination_site_id = NEW.destination_site_id
                      AND (r.operator_id IS NULL OR r.operator_id = NEW.operator_id)
                      AND NEW.period <@ r.period;
                    IF v_ok IS NOT TRUE THEN
                        RAISE EXCEPTION 'operator_site_assignment: richiesta non coerente o non in attesa'
                            USING ERRCODE = '23514';
                    END IF;
                END IF;
                RETURN NEW;
            END IF;
            -- UPDATE: solo fine anticipata o annullamento di una riga ancora attiva
            IF OLD.ended_early_at IS NOT NULL OR OLD.cancelled_at IS NOT NULL THEN
                RAISE EXCEPTION 'operator_site_assignment: assegnazione gia terminata o annullata'
                    USING ERRCODE = '23514';
            END IF;
            IF (NEW.id, NEW.tenant_id, NEW.operator_id, NEW.origin_site_id, NEW.destination_site_id, NEW.kind,
                NEW.request_id, NEW.approved_by, NEW.approved_at, NEW.created_at, lower(NEW.period))
               IS DISTINCT FROM
               (OLD.id, OLD.tenant_id, OLD.operator_id, OLD.origin_site_id, OLD.destination_site_id, OLD.kind,
                OLD.request_id, OLD.approved_by, OLD.approved_at, OLD.created_at, lower(OLD.period)) THEN
                RAISE EXCEPTION 'operator_site_assignment: identita, sedi, richiesta e inizio sono immutabili'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.cancelled_at IS NOT NULL THEN
                -- annullamento: solo prima dell'inizio, periodo invariato
                IF NEW.ended_early_at IS NOT NULL OR NEW.period IS DISTINCT FROM OLD.period
                   OR now() >= lower(OLD.period) THEN
                    RAISE EXCEPTION 'operator_site_assignment: l''annullamento e ammesso solo prima '
                        'dell''inizio' USING ERRCODE = '23514';
                END IF;
            ELSIF NEW.ended_early_at IS NOT NULL THEN
                -- fine anticipata: la fine puo solo scendere e mai sotto l'istante corrente
                IF NOT (upper(NEW.period) < upper(OLD.period)) OR upper(NEW.period) < now() THEN
                    RAISE EXCEPTION 'operator_site_assignment: la fine puo solo anticipare e non scendere '
                        'sotto l''istante corrente' USING ERRCODE = '23514';
                END IF;
            ELSE
                RAISE EXCEPTION 'operator_site_assignment: solo fine anticipata o annullamento'
                    USING ERRCODE = '23514';
            END IF;
            NEW.version := OLD.version + 1;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER operator_site_assignment_invarianti BEFORE INSERT OR UPDATE "
        "ON operator_site_assignment FOR EACH ROW EXECUTE FUNCTION operator_site_assignment_invarianti()"
    )

    op.execute(
        """
        CREATE FUNCTION operator_transfer_request_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_principale uuid; v_ok boolean;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                IF NEW.state <> 'in_attesa' OR NEW.assignment_id IS NOT NULL THEN
                    RAISE EXCEPTION 'operator_transfer_request: una nuova richiesta nasce in attesa'
                        USING ERRCODE = '23514';
                END IF;
                IF NEW.operator_id IS NOT NULL THEN
                    SELECT o.main_site_id INTO v_principale FROM public.operator o
                    WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.operator_id;
                    IF v_principale IS DISTINCT FROM NEW.origin_site_id THEN
                        RAISE EXCEPTION 'operator_transfer_request: l''origine e la sede principale '
                            'dell''operatore' USING ERRCODE = '23514';
                    END IF;
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.state <> 'in_attesa' OR NEW.state = 'in_attesa'
               OR (NEW.id, NEW.tenant_id, NEW.destination_site_id, NEW.origin_site_id, NEW.operator_id,
                   NEW.qualification_id, NEW.period, NEW.requested_by, NEW.requested_at, NEW.created_at)
                  IS DISTINCT FROM
                  (OLD.id, OLD.tenant_id, OLD.destination_site_id, OLD.origin_site_id, OLD.operator_id,
                   OLD.qualification_id, OLD.period, OLD.requested_by, OLD.requested_at, OLD.created_at)
            THEN
                RAISE EXCEPTION 'operator_transfer_request: solo una decisione su una richiesta in attesa'
                    USING ERRCODE = '23514';
            END IF;
            IF NEW.state = 'accettata' THEN
                SELECT true INTO v_ok FROM public.operator_site_assignment a
                WHERE a.tenant_id = NEW.tenant_id AND a.id = NEW.assignment_id AND a.request_id = NEW.id
                  AND a.origin_site_id = NEW.origin_site_id
                  AND a.destination_site_id = NEW.destination_site_id
                  AND (NEW.operator_id IS NULL OR a.operator_id = NEW.operator_id)
                  AND a.period <@ NEW.period;
                IF v_ok IS NOT TRUE THEN
                    RAISE EXCEPTION 'operator_transfer_request: assegnazione non coerente con la richiesta'
                        USING ERRCODE = '23514';
                END IF;
            END IF;
            NEW.version := OLD.version + 1;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER operator_transfer_request_invarianti BEFORE INSERT OR UPDATE "
        "ON operator_transfer_request FOR EACH ROW EXECUTE FUNCTION operator_transfer_request_invarianti()"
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
        "GRANT UPDATE (period, ended_early_at, ended_early_by, cancelled_at, cancelled_by) "
        "ON operator_site_assignment TO hcm_runtime"
    )
    op.execute(
        "GRANT UPDATE (state, decided_by, decided_at, assignment_id) ON operator_transfer_request "
        "TO hcm_runtime"
    )


def downgrade() -> None:
    # Fail closed: assegnazioni e richieste sono storico e dati dell'azienda. Con FORCE RLS anche il
    # proprietario vede solo l'azienda del contesto: si esamina ogni azienda (come 0021 e 0027-0031).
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
                RAISE EXCEPTION 'downgrade 0032 rifiutato: esistono % righe di assegnazioni o richieste di '
                    'trasferimento; sono dati dell''azienda e non si cancellano. '
                    'Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute(
        "ALTER TABLE operator_transfer_request DROP CONSTRAINT operator_transfer_request_assignment_fk"
    )
    for tabella in reversed(TABELLE):  # elimina anche trigger, indici, vincoli e policy della tabella
        op.execute(f"DROP TABLE {tabella}")
    op.execute("DROP FUNCTION operator_transfer_request_invarianti()")
    op.execute("DROP FUNCTION operator_site_assignment_invarianti()")
