"""Checklist giornaliera delle attrezzature (W-REQ-005; REQ-REQ-005, CA-REQ-005-01, TV-REQ-005; HCM-03
BR-EQP-002/003, SC-03-27; HCM-07 §8 `daily_checklist`, `daily_checklist_item`, `checklist_item_origin`,
`checklist_event`, DAT-011, DBT-23; HCM-08 `S/checklists`, `M/checklists/*`; DEC-85).

Le FONTI della checklist (chi deve controllare che cosa) sono tre, piu una quarta che arriva con le visite:
- `standard_operatore`: le dotazioni standard aperte dell'operatore (`operator_equipment`, 0035);
- `standard_sede`: la checklist della sede, cioe i tipi che TUTTO il personale che lavora per la sede quel
  giorno deve controllare (`site_checklist_standard`, nuova: «indirizzata al personale della sede»);
- `manuale`: un extra aggiunto dall'Amministrativo a un singolo operatore per un giorno (`checklist_extra`,
  nuova: «a singoli operatori»);
- `visita` (M06, SC-03-27): gli extra derivati dalle visite confermate. Non entra nei CHECK di oggi: M06 li
  estende per espansione.

La checklist MATERIALIZZATA (HCM-07 §8) ha una riga per operatore, sede e giorno (`daily_checklist`), UNA voce
per tipo di dotazione (`daily_checklist_item`, mai due voci per lo stesso tipo: standard ed extra dello stesso
tipo si fondono, DBT-23) e le origini di ogni voce (`checklist_item_origin`). Allineare la checklist alle
fonti
aggiunge origini e voci e CHIUDE (`removed_at`) le origini che non valgono piu: nulla si cancella e una voce
che torna pertinente ritrova la sua spunta (BR-EQP-002: gli aggiornamenti preservano le spunte pertinenti).
La spunta e un evento (`checklist_event`, sola aggiunta, idempotente per `client_event_id`) e la voce ne tiene
lo stato corrente con un contatore `revision`.

- `site_checklist_standard`: come `operator_equipment` (0035): `[valid_from, valid_to)` in giorni della sede,
  una sola riga aperta per (azienda, sede, tipo), vincolo di esclusione sugli intervalli, il runtime inserisce
  solo righe APERTE di tipi ATTIVI e puo solo CHIUDERLE.
- `checklist_extra`: (sede, operatore, giorno, tipo); un solo extra attivo per quella quaterna (indice unico
  parziale); si inserisce attivo, di un tipo attivo, e l'unica modifica e la RIMOZIONE (`removed_at` fissato
  dal database, `removed_by`), una volta sola.
- `daily_checklist`: unica per (azienda, operatore, sede, giorno), immutabile.
- `daily_checklist_item`: unica per (azienda, checklist, tipo); `current_status` in `non_controllato`,
  `disponibile`, `non_disponibile`; si aggiornano solo `current_status`, `last_checked_at` e `revision`, e
  `revision` cresce di uno a ogni cambio (trigger).
- `checklist_item_origin`: `origin_kind` con `manual_reference` (FK all'extra) se e solo se `manuale`; una
  sola origine attiva per (voce, tipo di origine, extra) (indice unico parziale NULLS NOT DISTINCT); l'unica
  modifica
  e la chiusura (`removed_at`), una volta sola.
- `checklist_event`: `previous_status`, `new_status` (solo `disponibile`/`non_disponibile`: la spunta),
  attore,
  `client_event_id` unico per azienda; nessun UPDATE ne DELETE.

RLS ENABLE + FORCE e UNA policy con USING e WITH CHECK su `tenant_id` per ogni tabella; FK composte
`(tenant_id, x)`. Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT, INSERT a colonne e UPDATE
solo delle colonne elencate sopra; nessun DELETE; nessun privilegio a manutenzione, conservazione,
piattaforma.

Rollback (fail closed, come 0035): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche una sola riga
in una delle sei tabelle (azienda per azienda, con FORCE RLS). Con le tabelle vuote le toglie con le funzioni.

Revision ID: 0042
Revises: 0041
"""

from __future__ import annotations

from alembic import op

revision = "0042"
down_revision = "0041"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLE = (
    "site_checklist_standard",
    "checklist_extra",
    "daily_checklist",
    "daily_checklist_item",
    "checklist_item_origin",
    "checklist_event",
)
INSERT = {
    "site_checklist_standard": "tenant_id, site_id, equipment_type_id, valid_from, created_by",
    "checklist_extra": "tenant_id, site_id, operator_id, service_date, equipment_type_id, created_by",
    "daily_checklist": "tenant_id, site_id, operator_id, service_date",
    "daily_checklist_item": "tenant_id, checklist_id, equipment_type_id",
    "checklist_item_origin": "tenant_id, checklist_item_id, origin_kind, manual_reference",
    "checklist_event": (
        "tenant_id, checklist_item_id, actor_account_id, previous_status, new_status, client_event_id"
    ),
}
UPDATE = {
    "site_checklist_standard": "valid_to, closed_by",
    "checklist_extra": "removed_at, removed_by",
    "daily_checklist_item": "current_status, last_checked_at, revision",
    "checklist_item_origin": "removed_at",
}


def _tabelle() -> None:
    op.execute(
        """
        CREATE TABLE site_checklist_standard (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            equipment_type_id uuid NOT NULL,
            valid_from date NOT NULL,
            valid_to date,
            created_by uuid NOT NULL,
            closed_by uuid,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT site_checklist_standard_intervallo CHECK (valid_to IS NULL OR valid_to >= valid_from),
            CONSTRAINT site_checklist_standard_chiusura_coerente CHECK (
                (valid_to IS NULL) = (closed_by IS NULL)),
            CONSTRAINT site_checklist_standard_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT site_checklist_standard_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT site_checklist_standard_type_fk FOREIGN KEY (tenant_id, equipment_type_id)
                REFERENCES equipment_type (tenant_id, id),
            CONSTRAINT site_checklist_standard_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT site_checklist_standard_closed_by_fk FOREIGN KEY (tenant_id, closed_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT site_checklist_standard_no_doppia
                EXCLUDE USING gist (
                    tenant_id WITH =, site_id WITH =, equipment_type_id WITH =,
                    daterange(valid_from, valid_to, '[)') WITH &&
                )
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX site_checklist_standard_una_aperta_key ON site_checklist_standard "
        "(tenant_id, site_id, equipment_type_id) WHERE valid_to IS NULL"
    )
    op.execute(
        """
        CREATE TABLE checklist_extra (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            service_date date NOT NULL,
            equipment_type_id uuid NOT NULL,
            created_by uuid NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            removed_at timestamptz,
            removed_by uuid,
            CONSTRAINT checklist_extra_rimozione_coerente CHECK ((removed_at IS NULL) = (removed_by IS NULL)),
            CONSTRAINT checklist_extra_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT checklist_extra_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT checklist_extra_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id),
            CONSTRAINT checklist_extra_type_fk FOREIGN KEY (tenant_id, equipment_type_id)
                REFERENCES equipment_type (tenant_id, id),
            CONSTRAINT checklist_extra_created_by_fk FOREIGN KEY (tenant_id, created_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT checklist_extra_removed_by_fk FOREIGN KEY (tenant_id, removed_by)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX checklist_extra_uno_attivo_key ON checklist_extra "
        "(tenant_id, site_id, operator_id, service_date, equipment_type_id) WHERE removed_at IS NULL"
    )
    op.execute(
        "CREATE INDEX checklist_extra_giorno_idx ON checklist_extra (tenant_id, site_id, service_date)"
    )
    op.execute(
        """
        CREATE TABLE daily_checklist (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            operator_id uuid NOT NULL,
            service_date date NOT NULL,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT daily_checklist_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT daily_checklist_unica_key UNIQUE (tenant_id, operator_id, site_id, service_date),
            CONSTRAINT daily_checklist_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT daily_checklist_operator_fk FOREIGN KEY (tenant_id, operator_id)
                REFERENCES operator (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX daily_checklist_giorno_idx ON daily_checklist (tenant_id, site_id, service_date)"
    )
    op.execute(
        """
        CREATE TABLE daily_checklist_item (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            checklist_id uuid NOT NULL,
            equipment_type_id uuid NOT NULL,
            current_status text NOT NULL DEFAULT 'non_controllato'
                CHECK (current_status IN ('non_controllato', 'disponibile', 'non_disponibile')),
            last_checked_at timestamptz,
            revision bigint NOT NULL DEFAULT 1 CHECK (revision >= 1),
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT daily_checklist_item_controllo_coerente
                CHECK ((current_status = 'non_controllato') = (last_checked_at IS NULL)),
            CONSTRAINT daily_checklist_item_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT daily_checklist_item_unica_key UNIQUE (tenant_id, checklist_id, equipment_type_id),
            CONSTRAINT daily_checklist_item_checklist_fk FOREIGN KEY (tenant_id, checklist_id)
                REFERENCES daily_checklist (tenant_id, id),
            CONSTRAINT daily_checklist_item_type_fk FOREIGN KEY (tenant_id, equipment_type_id)
                REFERENCES equipment_type (tenant_id, id)
        )
        """
    )
    op.execute(
        """
        CREATE TABLE checklist_item_origin (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            checklist_item_id uuid NOT NULL,
            origin_kind text NOT NULL CHECK (
                origin_kind IN ('standard_operatore', 'standard_sede', 'manuale')),
            manual_reference uuid,
            created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            removed_at timestamptz,
            CONSTRAINT checklist_item_origin_riferimento_coerente
                CHECK ((origin_kind = 'manuale') = (manual_reference IS NOT NULL)),
            CONSTRAINT checklist_item_origin_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT checklist_item_origin_item_fk FOREIGN KEY (tenant_id, checklist_item_id)
                REFERENCES daily_checklist_item (tenant_id, id),
            CONSTRAINT checklist_item_origin_extra_fk FOREIGN KEY (tenant_id, manual_reference)
                REFERENCES checklist_extra (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE UNIQUE INDEX checklist_item_origin_una_attiva_key ON checklist_item_origin "
        "(tenant_id, checklist_item_id, origin_kind, manual_reference) NULLS NOT DISTINCT "
        "WHERE removed_at IS NULL"
    )
    op.execute(
        """
        CREATE TABLE checklist_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            checklist_item_id uuid NOT NULL,
            actor_account_id uuid NOT NULL,
            previous_status text NOT NULL
                CHECK (previous_status IN ('non_controllato', 'disponibile', 'non_disponibile')),
            new_status text NOT NULL CHECK (new_status IN ('disponibile', 'non_disponibile')),
            client_event_id uuid NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            CONSTRAINT checklist_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT checklist_event_cliente_key UNIQUE (tenant_id, client_event_id),
            CONSTRAINT checklist_event_item_fk FOREIGN KEY (tenant_id, checklist_item_id)
                REFERENCES daily_checklist_item (tenant_id, id),
            CONSTRAINT checklist_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX checklist_event_item_idx ON checklist_event (tenant_id, checklist_item_id, occurred_at)"
    )


def _invarianti() -> None:
    op.execute(
        """
        CREATE FUNCTION checklist_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_ok boolean;
        BEGIN
            IF TG_OP IN ('DELETE', 'TRUNCATE') THEN
                RAISE EXCEPTION '%: lo storico della checklist non si cancella', TG_TABLE_NAME
                    USING ERRCODE = '55000';
            END IF;
            IF TG_TABLE_NAME = 'site_checklist_standard' THEN
                IF TG_OP = 'INSERT' THEN
                    IF NEW.valid_to IS NOT NULL OR NEW.closed_by IS NOT NULL THEN
                        RAISE EXCEPTION 'site_checklist_standard: una nuova riga nasce aperta'
                            USING ERRCODE = '23514';
                    END IF;
                    SELECT t.active INTO v_ok FROM public.equipment_type t
                    WHERE t.tenant_id = NEW.tenant_id AND t.id = NEW.equipment_type_id FOR SHARE;
                    IF v_ok IS NOT TRUE THEN
                        RAISE EXCEPTION 'site_checklist_standard: tipo di dotazione non attivo'
                            USING ERRCODE = '23514';
                    END IF;
                    RETURN NEW;
                END IF;
                IF OLD.valid_to IS NOT NULL OR NEW.valid_to IS NULL
                   OR (NEW.id, NEW.tenant_id, NEW.site_id, NEW.equipment_type_id, NEW.valid_from,
                       NEW.created_by,
                       NEW.created_at)
                      IS DISTINCT FROM
                      (OLD.id, OLD.tenant_id, OLD.site_id, OLD.equipment_type_id, OLD.valid_from,
                       OLD.created_by,
                       OLD.created_at)
                THEN
                    RAISE EXCEPTION 'site_checklist_standard: solo la chiusura di una riga aperta e ammessa'
                        USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            IF TG_TABLE_NAME = 'checklist_extra' THEN
                IF TG_OP = 'INSERT' THEN
                    IF NEW.removed_at IS NOT NULL OR NEW.removed_by IS NOT NULL THEN
                        RAISE EXCEPTION 'checklist_extra: un extra nasce attivo' USING ERRCODE = '23514';
                    END IF;
                    SELECT t.active INTO v_ok FROM public.equipment_type t
                    WHERE t.tenant_id = NEW.tenant_id AND t.id = NEW.equipment_type_id FOR SHARE;
                    IF v_ok IS NOT TRUE THEN
                        RAISE EXCEPTION 'checklist_extra: tipo di dotazione non attivo'
                            USING ERRCODE = '23514';
                    END IF;
                    RETURN NEW;
                END IF;
                IF OLD.removed_at IS NOT NULL OR NEW.removed_by IS NULL
                   OR (NEW.id, NEW.tenant_id, NEW.site_id, NEW.operator_id, NEW.service_date,
                       NEW.equipment_type_id, NEW.created_by, NEW.created_at)
                      IS DISTINCT FROM
                      (OLD.id, OLD.tenant_id, OLD.site_id, OLD.operator_id, OLD.service_date,
                       OLD.equipment_type_id, OLD.created_by, OLD.created_at)
                THEN
                    RAISE EXCEPTION 'checklist_extra: solo la rimozione di un extra attivo e ammessa'
                        USING ERRCODE = '23514';
                END IF;
                NEW.removed_at := clock_timestamp();
                RETURN NEW;
            END IF;
            IF TG_TABLE_NAME = 'daily_checklist' OR TG_TABLE_NAME = 'checklist_event' THEN
                IF TG_OP = 'UPDATE' THEN
                    RAISE EXCEPTION '%: riga immutabile', TG_TABLE_NAME USING ERRCODE = '55000';
                END IF;
                RETURN NEW;
            END IF;
            IF TG_TABLE_NAME = 'daily_checklist_item' THEN
                IF TG_OP = 'INSERT' THEN
                    IF NEW.current_status <> 'non_controllato' OR NEW.revision <> 1 THEN
                        RAISE EXCEPTION 'daily_checklist_item: una voce nasce non controllata'
                            USING ERRCODE = '23514';
                    END IF;
                    RETURN NEW;
                END IF;
                IF (NEW.id, NEW.tenant_id, NEW.checklist_id, NEW.equipment_type_id, NEW.created_at)
                      IS DISTINCT FROM (OLD.id, OLD.tenant_id, OLD.checklist_id, OLD.equipment_type_id,
                                        OLD.created_at)
                   OR NEW.current_status = 'non_controllato'
                   OR NEW.revision <> OLD.revision + 1
                THEN
                    RAISE EXCEPTION 'daily_checklist_item: solo una spunta con revisione successiva e ammessa'
                        USING ERRCODE = '23514';
                END IF;
                -- L'istante del controllo lo fissa il database, mai il chiamante.
                NEW.last_checked_at := clock_timestamp();
                RETURN NEW;
            END IF;
            -- checklist_item_origin
            IF TG_OP = 'INSERT' THEN
                IF NEW.removed_at IS NOT NULL THEN
                    RAISE EXCEPTION 'checklist_item_origin: un''origine nasce attiva' USING ERRCODE = '23514';
                END IF;
                -- Un'origine manuale punta solo all'extra attivo della stessa sede, operatore, giorno e tipo.
                IF NEW.origin_kind = 'manuale' THEN
                    SELECT true INTO v_ok
                    FROM public.daily_checklist_item i
                    JOIN public.daily_checklist c ON c.tenant_id = i.tenant_id AND c.id = i.checklist_id
                    JOIN public.checklist_extra e ON e.tenant_id = i.tenant_id AND e.id = NEW.manual_reference
                    WHERE i.tenant_id = NEW.tenant_id AND i.id = NEW.checklist_item_id
                      AND e.removed_at IS NULL AND e.site_id = c.site_id AND e.operator_id = c.operator_id
                      AND e.service_date = c.service_date AND e.equipment_type_id = i.equipment_type_id;
                    IF v_ok IS NOT TRUE THEN
                        RAISE EXCEPTION 'checklist_item_origin: extra non coerente con la voce'
                            USING ERRCODE = '23514';
                    END IF;
                END IF;
                RETURN NEW;
            END IF;
            IF OLD.removed_at IS NOT NULL
               OR (NEW.id, NEW.tenant_id, NEW.checklist_item_id, NEW.origin_kind, NEW.manual_reference,
                   NEW.created_at)
                  IS DISTINCT FROM
                  (OLD.id, OLD.tenant_id, OLD.checklist_item_id, OLD.origin_kind, OLD.manual_reference,
                   OLD.created_at)
            THEN
                RAISE EXCEPTION 'checklist_item_origin: solo la chiusura di un''origine attiva e ammessa'
                    USING ERRCODE = '23514';
            END IF;
            NEW.removed_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    for t in TABELLE:
        op.execute(
            f"CREATE TRIGGER {t}_invarianti BEFORE INSERT OR UPDATE OR DELETE ON {t} "
            "FOR EACH ROW EXECUTE FUNCTION checklist_invarianti()"
        )
        op.execute(
            f"CREATE TRIGGER {t}_no_truncate BEFORE TRUNCATE ON {t} "
            "FOR EACH STATEMENT EXECUTE FUNCTION checklist_invarianti()"
        )


def _sicurezza() -> None:
    for t in TABELLE:
        op.execute(f"ALTER TABLE {t} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {t} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY {t}_tenant ON {t} "
            f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
        )
        op.execute(f"REVOKE ALL ON {t} FROM hcm_runtime")
        op.execute(f"REVOKE ALL ON {t} FROM hcm_maintenance")
        op.execute(
            f"""
            DO $$
            BEGIN
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_retention') THEN
                    REVOKE ALL ON {t} FROM hcm_retention;
                END IF;
                IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'hcm_platform') THEN
                    REVOKE ALL ON {t} FROM hcm_platform;
                END IF;
            END
            $$
            """  # noqa: S608
        )
        op.execute(f"GRANT SELECT ON {t} TO hcm_runtime")
        op.execute(f"GRANT INSERT ({INSERT[t]}) ON {t} TO hcm_runtime")
        if t in UPDATE:
            op.execute(f"GRANT UPDATE ({UPDATE[t]}) ON {t} TO hcm_runtime")


def upgrade() -> None:
    _tabelle()
    _invarianti()
    _sicurezza()


def downgrade() -> None:
    # Fail closed: checklist, spunte ed extra sono dati dell'azienda. Con FORCE RLS anche il proprietario vede
    # solo l'azienda del contesto: si esamina ogni azienda (come 0035).
    for t in TABELLE:
        op.execute(f"LOCK TABLE public.{t} IN SHARE ROW EXCLUSIVE MODE")
    conteggio = " + ".join(f"(SELECT count(*) FROM public.{t})" for t in TABELLE)  # noqa: S608
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + {conteggio};
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0042 rifiutato: esistono % righe di checklist; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    for t in reversed(TABELLE):
        op.execute(f"DROP TABLE {t}")  # elimina anche trigger, indici e policy
    op.execute("DROP FUNCTION checklist_invarianti()")
