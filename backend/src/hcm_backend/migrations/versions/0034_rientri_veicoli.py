"""Rientro del mezzo in sede (W-VEH-007; REQ-VEH-007, CA-VEH-007-01, BR-VEH-004; DEC-75).

HCM-07 §8 (`vehicle_operational_event`: «rientro, guasto, cambio autorizzato; non inferire rientro fisico da
ETA»), DAT-011 («il veicolo puo essere riutilizzato al rientro fisico se non ci sono indisponibilita o
preparazioni»), DAT-003 (FK composte), DAT-019 (RLS fail closed); DEC-63 (parametro
`vehicle_preparation_minutes`, valore iniziale 0).

- `vehicle_operational_event`: registro di SOLA AGGIUNTA dei fatti reali del mezzo (UPDATE, DELETE e TRUNCATE
  rifiutati per chiunque, SQLSTATE 55000). In W-VEH-007 l'unico tipo e `rientro`, registrato dall'hub
  (`source = 'hub'`, DEC-75: l'Amministrativo fino all'app di M08 e poi come riserva; spunta dell'agenda e
  pulsante dell'app arriveranno con un nuovo valore di `source`). Il rientro nasce SOLO da un'azione di una
  persona, mai da un orario stimato: nessuna colonna di stima. `occurred_at` e l'istante del rientro reale,
  `recorded_at` quello della registrazione e lo fissa il trigger (`clock_timestamp()`): il rientro non puo
  essere nel futuro (un rientro futuro sarebbe una stima, DEC-75; tolleranza 5 minuti per lo scarto degli
  orologi) ne piu vecchio di 24 ore (una registrazione tardiva della stessa giornata, non una riscrittura
  del passato). Il trigger verifica anche che la preparazione collegata sia davvero una preparazione nata
  dal rientro (motivo `preparazione`, origine `rientro`). Nessun motivo libero, nessun
  dato personale: soli codici, istanti e UUID.
- `preparation_minutes`: la preparazione applicata al rientro (indicata o dal parametro della sede, 0-60),
  conservata anche se il blocco viene poi accorciato o se era gia trascorsa.
- `preparation_unavailability_id`: il periodo di preparazione nato col rientro, se c'e (FK composta con
  `vehicle_id`: e un blocco DELLO STESSO veicolo). La preparazione e una normale `vehicle_unavailability`
  con motivo `preparazione` e la nuova origine `rientro` (il CHECK di `source` passa da `('manuale')` a
  `('manuale', 'rientro')`): stesse regole di calendario, disponibilita, fine anticipata e annullamento.
- `vehicle_event` (storico del veicolo, 0033) ammette la nuova azione `rientro_registrato`, con il blocco di
  preparazione facoltativo: i vincoli `vehicle_event_action_check` e `vehicle_event_contenuto_coerente` si
  ricreano con la nuova azione (il downgrade li ripristina com'erano).

Privilegi minimi (REVOKE ALL poi GRANT): `hcm_runtime` SELECT e INSERT a colonne; nessun UPDATE o DELETE.
Nessun privilegio a manutenzione, conservazione, piattaforma.

Rollback (fail closed, come 0033): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche un solo
rientro o una sola indisponibilita con origine `rientro` (azienda per azienda). Con i dati assenti toglie la
tabella e ripristina il CHECK di `source`.

Revision ID: 0034
Revises: 0033
"""

from __future__ import annotations

from alembic import op

revision = "0034"
down_revision = "0033"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TABELLA = "vehicle_operational_event"
INSERT = (
    "tenant_id, vehicle_id, type, occurred_at, source, recorded_by, preparation_minutes, "
    "preparation_unavailability_id"
)


AZIONI_0033 = (
    "'creato', 'targa_modificata', 'stato_cambiato', 'indisponibilita_registrata', "
    "'indisponibilita_terminata', 'indisponibilita_annullata'"
)


def _vincoli_evento(rientro: bool) -> None:
    """Vincoli di `vehicle_event` della 0033, con (`rientro`) o senza l'azione `rientro_registrato`."""
    op.execute("ALTER TABLE vehicle_event DROP CONSTRAINT vehicle_event_action_check")
    op.execute("ALTER TABLE vehicle_event DROP CONSTRAINT vehicle_event_contenuto_coerente")
    azioni = AZIONI_0033 + (", 'rientro_registrato'" if rientro else "")
    op.execute(
        f"ALTER TABLE vehicle_event ADD CONSTRAINT vehicle_event_action_check CHECK (action IN ({azioni}))"
    )
    ramo = "WHEN action = 'rientro_registrato' THEN status_after IS NULL " if rientro else ""
    op.execute(
        f"""
        ALTER TABLE vehicle_event ADD CONSTRAINT vehicle_event_contenuto_coerente CHECK (
            COALESCE(CASE
                WHEN action IN ('creato', 'stato_cambiato') THEN status_after IS NOT NULL
                     AND unavailability_id IS NULL
                WHEN action LIKE 'indisponibilita_%' THEN unavailability_id IS NOT NULL
                     AND status_after IS NULL
                {ramo}
                ELSE status_after IS NULL AND unavailability_id IS NULL
            END, false)
        )
        """
    )


def upgrade() -> None:
    _vincoli_evento(rientro=True)
    op.execute("ALTER TABLE vehicle_unavailability DROP CONSTRAINT vehicle_unavailability_source_check")
    op.execute(
        "ALTER TABLE vehicle_unavailability ADD CONSTRAINT vehicle_unavailability_source_check "
        "CHECK (source IN ('manuale', 'rientro'))"
    )
    op.execute(
        f"""
        CREATE TABLE {TABELLA} (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            vehicle_id uuid NOT NULL,
            type text NOT NULL CHECK (type IN ('rientro')),
            occurred_at timestamptz NOT NULL,
            recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            source text NOT NULL CHECK (source IN ('hub')),
            recorded_by uuid NOT NULL,
            preparation_minutes smallint NOT NULL CHECK (preparation_minutes BETWEEN 0 AND 60),
            preparation_unavailability_id uuid,
            CONSTRAINT vehicle_operational_event_istanti CHECK (
                occurred_at <= recorded_at + interval '5 minutes'
                AND occurred_at >= recorded_at - interval '24 hours'
            ),
            CONSTRAINT vehicle_operational_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT vehicle_operational_event_preparazione_key
                UNIQUE (tenant_id, preparation_unavailability_id),
            CONSTRAINT vehicle_operational_event_vehicle_fk FOREIGN KEY (tenant_id, vehicle_id)
                REFERENCES vehicle (tenant_id, id),
            CONSTRAINT vehicle_operational_event_recorded_by_fk FOREIGN KEY (tenant_id, recorded_by)
                REFERENCES account (tenant_id, id),
            CONSTRAINT vehicle_operational_event_preparazione_fk
                FOREIGN KEY (tenant_id, vehicle_id, preparation_unavailability_id)
                REFERENCES vehicle_unavailability (tenant_id, vehicle_id, id)
        )
        """
    )
    op.execute(f"CREATE INDEX {TABELLA}_veicolo_idx ON {TABELLA} (tenant_id, vehicle_id, occurred_at)")
    op.execute(
        f"""
        CREATE FUNCTION {TABELLA}_invarianti() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF TG_OP = 'INSERT' THEN
                NEW.recorded_at := clock_timestamp();  -- l'istante di registrazione lo fissa il database
                IF NEW.preparation_unavailability_id IS NOT NULL AND NOT EXISTS (
                    SELECT 1 FROM public.vehicle_unavailability u
                    WHERE u.tenant_id = NEW.tenant_id AND u.vehicle_id = NEW.vehicle_id
                      AND u.id = NEW.preparation_unavailability_id
                      AND u.reason_code = 'preparazione' AND u.source = 'rientro'
                ) THEN
                    RAISE EXCEPTION 'vehicle_operational_event: la preparazione collegata deve avere motivo '
                        'preparazione e origine rientro' USING ERRCODE = '23514';
                END IF;
                RETURN NEW;
            END IF;
            RAISE EXCEPTION '%: sola aggiunta, nessuna modifica o cancellazione (%)', TG_TABLE_NAME, TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """  # noqa: S608
    )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_invarianti BEFORE INSERT OR UPDATE OR DELETE ON {TABELLA} "
        f"FOR EACH ROW EXECUTE FUNCTION {TABELLA}_invarianti()"
    )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_no_truncate BEFORE TRUNCATE ON {TABELLA} "
        f"FOR EACH STATEMENT EXECUTE FUNCTION {TABELLA}_invarianti()"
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


def downgrade() -> None:
    # Fail closed: i rientri e le preparazioni nate dal rientro sono storico dell'azienda.
    op.execute(f"LOCK TABLE public.{TABELLA} IN SHARE ROW EXCLUSIVE MODE")
    op.execute("LOCK TABLE public.vehicle_unavailability IN SHARE ROW EXCLUSIVE MODE")
    op.execute("LOCK TABLE public.vehicle_event IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.{TABELLA})
                    + (SELECT count(*) FROM public.vehicle_unavailability WHERE source = 'rientro')
                    + (SELECT count(*) FROM public.vehicle_event WHERE action = 'rientro_registrato');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0034 rifiutato: esistono % righe di rientri o preparazioni; sono '
                    'dati dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """  # noqa: S608
    )
    op.execute(f"DROP TABLE {TABELLA}")
    op.execute(f"DROP FUNCTION {TABELLA}_invarianti()")
    _vincoli_evento(rientro=False)
    op.execute("ALTER TABLE vehicle_unavailability DROP CONSTRAINT vehicle_unavailability_source_check")
    op.execute(
        "ALTER TABLE vehicle_unavailability ADD CONSTRAINT vehicle_unavailability_source_check "
        "CHECK (source IN ('manuale'))"
    )
