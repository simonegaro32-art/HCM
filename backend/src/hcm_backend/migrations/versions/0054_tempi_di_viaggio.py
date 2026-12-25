"""Tempi di viaggio con scadenza (W-OPT-013, W-OPT-016; REQ-OPT-013/016; HCM-07 §10 `travel_estimate`; MAT-005, MAT-006;
DEC-122...124; DoR M07 §5).

- `travel_estimate` (T,S): una stima per tratta, direzione e ora di partenza, chiesta al servizio e riusabile solo fino a
  `valid_until`. Origine e destinazione sono impronte SHA-256 delle coordinate, diverse per azienda: nessuna coordinata,
  nessun paziente, nessun indirizzo. E un dato temporaneo: il runtime ha DELETE e cancella le stime scadute. Gli istanti li
  fissa il database, cosi scadenza e lettura usano lo stesso orologio.
- `route_block.anchor_coordinates`: le coordinate della sede quando il giro e stato confermato, copiate dal database. I
  minuti scritti nelle tratte di un giro confermato restano validi per quel giro finche la sede non si sposta: una stima
  nuova o un servizio fermo non rendono dubbia una visita gia confermata. I giri esistenti prendono le coordinate attuali
  solo se tutte le loro visite risultano fattibili; per gli altri, che possono essere dubbi proprio perche la sede si e
  spostata, resta NULL e le tratte da e verso la sede si ricalcolano.

Rollback: `downgrade` toglie la tabella e la colonna. Nessun rifiuto: le stime sono ricalcolabili e le coordinate sono una
copia; minuti, orari e giri confermati restano nelle tabelle di 0047.

Revision ID: 0054
Revises: 0053
"""

# ruff: noqa: E501 (SQL e testo della migrazione; nomi fissi)
from __future__ import annotations

from alembic import op

revision = "0054"
down_revision = "0053"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
CHIAVE = "tenant_id, site_id, origin_ref, destination_ref, departure_at"
INSERT = f"{CHIAVE}, nominal_duration_s, distance_m, source, reuse_policy_version, valid_until"
UPDATE = "nominal_duration_s, distance_m, source, reuse_policy_version, valid_until"


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE travel_estimate (
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            origin_ref text NOT NULL CHECK (origin_ref ~ '^[0-9a-f]{{64}}$'),
            destination_ref text NOT NULL CHECK (destination_ref ~ '^[0-9a-f]{{64}}$'),
            departure_at timestamptz NOT NULL,
            nominal_duration_s integer NOT NULL CHECK (nominal_duration_s BETWEEN 1 AND 86400),
            distance_m integer CHECK (distance_m >= 0),
            source text NOT NULL CHECK (source IN ('matrice_finta')),
            reuse_policy_version text NOT NULL CHECK (reuse_policy_version ~ '^[a-z0-9_-]{{1,40}}$'),
            requested_at timestamptz NOT NULL,
            valid_until timestamptz NOT NULL,
            CONSTRAINT travel_estimate_pkey PRIMARY KEY ({CHIAVE}),
            CONSTRAINT travel_estimate_tratta CHECK (origin_ref <> destination_ref),
            CONSTRAINT travel_estimate_scadenza CHECK (valid_until > requested_at
                AND valid_until <= requested_at + interval '24 hours'),
            CONSTRAINT travel_estimate_site_fk FOREIGN KEY (tenant_id, site_id) REFERENCES site (tenant_id, id)
        )
        """
    )
    op.execute(
        "CREATE INDEX travel_estimate_periodo_idx ON travel_estimate (tenant_id, site_id, departure_at)"
    )
    op.execute("CREATE INDEX travel_estimate_scadenza_idx ON travel_estimate (tenant_id, valid_until)")
    op.execute(
        """
        CREATE FUNCTION travel_estimate_istante() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            NEW.requested_at := clock_timestamp();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER travel_estimate_istante BEFORE INSERT OR UPDATE ON travel_estimate "
        "FOR EACH ROW EXECUTE FUNCTION travel_estimate_istante()"
    )
    op.execute("ALTER TABLE travel_estimate ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE travel_estimate FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY travel_estimate_tenant ON travel_estimate USING (tenant_id = {CONTESTO}) "
        f"WITH CHECK (tenant_id = {CONTESTO})"
    )
    op.execute("REVOKE ALL ON travel_estimate FROM PUBLIC, hcm_runtime")
    op.execute("GRANT SELECT, DELETE ON travel_estimate TO hcm_runtime")
    op.execute(f"GRANT INSERT ({INSERT}) ON travel_estimate TO hcm_runtime")
    op.execute(f"GRANT UPDATE ({UPDATE}) ON travel_estimate TO hcm_runtime")

    op.execute("ALTER TABLE route_block ADD COLUMN anchor_coordinates point")
    op.execute(
        "ALTER TABLE route_block DISABLE TRIGGER USER"
    )  # sola aggiunta: qui si riempie la colonna nuova
    op.execute(
        """
        DO $$
        DECLARE v_t uuid;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                UPDATE public.route_block b SET anchor_coordinates = s.coordinates
                FROM public.site s WHERE s.tenant_id = b.tenant_id AND s.id = b.site_id
                AND NOT EXISTS (
                    SELECT 1 FROM public.visit_schedule_revision v JOIN public.visit_feasibility_current f
                        ON f.tenant_id = v.tenant_id AND f.visit_id = v.visit_id
                    WHERE v.tenant_id = b.tenant_id AND v.schedule_revision_id = b.schedule_revision_id
                    AND f.evaluation_state <> 'fattibile'
                );
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
        END
        $$
        """
    )
    op.execute("ALTER TABLE route_block ENABLE TRIGGER USER")
    op.execute(
        """
        CREATE FUNCTION route_block_coordinate_sede() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            SELECT s.coordinates INTO NEW.anchor_coordinates FROM public.site s
            WHERE s.tenant_id = NEW.tenant_id AND s.id = NEW.site_id;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER route_block_coordinate_sede BEFORE INSERT ON route_block "
        "FOR EACH ROW EXECUTE FUNCTION route_block_coordinate_sede()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER route_block_coordinate_sede ON route_block")
    op.execute("DROP FUNCTION route_block_coordinate_sede()")
    op.execute("ALTER TABLE route_block DROP COLUMN anchor_coordinates")
    op.execute("DROP TABLE travel_estimate")
    op.execute("DROP FUNCTION travel_estimate_istante()")
