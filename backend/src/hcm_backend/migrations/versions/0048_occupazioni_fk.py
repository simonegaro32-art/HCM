"""FK e obbligo di origine delle occupazioni (DoR M06 §7.2; DEC-98 p.8; HCM-07:167-168, DAT-003).

Chiude per espansione cio che 0041 e 0045 avevano lasciato aperto: `source_schedule_revision_id` e `route_block_id`
delle occupazioni diventano riferimenti veri verso `schedule_revision` e `route_block` (0047).

- FK composte `(tenant_id, site_id, source_schedule_revision_id)` verso `schedule_revision (tenant_id, site_id, id)`
  e `(tenant_id, site_id, route_block_id)` verso `route_block (tenant_id, site_id, id)`: un'occupazione cita una
  revisione e un blocco della SUA sede;
- `(tenant_id, route_block_id, source_schedule_revision_id)` verso `route_block (tenant_id, id, schedule_revision_id)`:
  la revisione d'origine dell'occupazione e quella del blocco;
- per il veicolo `(tenant_id, route_block_id, vehicle_id)` verso `route_block (tenant_id, id, vehicle_id)`: il
  mezzo occupato e quello del blocco; per l'operatore `(tenant_id, route_block_id, operator_id)` verso
  `route_block_member (tenant_id, route_block_id, operator_id)`: l'operatore e membro del blocco.
  Con `route_block_id` NULL (righe di M05) nessuna delle FK si applica (MATCH SIMPLE);
- `CHECK (NOT active OR (source_schedule_revision_id IS NOT NULL AND route_block_id IS NOT NULL)) NOT VALID`:
  vale per OGNI nuova riga (si inserisce solo attiva: origine e blocco obbligatori) e per ogni aggiornamento, ma
  non e verificato sulle righe esistenti: le occupazioni di M05 senza origine si DISATTIVANO ancora (la
  disattivazione porta `active` a falso, quindi il CHECK e soddisfatto). Il CHECK non e mai `VALIDATE`.

Privilegi: invariati. FORCE RLS e sospeso solo per la durata della transazione di upgrade e ripristinato prima del
commit: la validazione iniziale delle FK sulle righe esistenti lo subirebbe e non vedrebbe nulla (vedi `upgrade`).
Se esistono righe con un'origine o un blocco che non esistono, l'upgrade fallisce (fail closed).

Rollback: `downgrade` toglie SOLO i vincoli aggiunti qui (`IF EXISTS`: ripetibile); nessun dato, nessuna colonna.

Revision ID: 0048
Revises: 0047
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

from alembic import op

revision = "0048"
down_revision = "0047"
branch_labels = None
depends_on = None

# tabella -> (colonna della risorsa, FK di coerenza del blocco con la risorsa)
TABELLE = {
    "operator_commitment": (
        "operator_id",
        "FOREIGN KEY (tenant_id, route_block_id, operator_id) "
        "REFERENCES route_block_member (tenant_id, route_block_id, operator_id)",
    ),
    "vehicle_commitment": (
        "vehicle_id",
        "FOREIGN KEY (tenant_id, route_block_id, vehicle_id) REFERENCES route_block (tenant_id, id, vehicle_id)",
    ),
}


def upgrade() -> None:
    # Il controllo a runtime delle FK (trigger RI) ignora la RLS, ma la VALIDAZIONE iniziale di una FK appena
    # aggiunta sulle righe esistenti (RI_Initial_Check) e una query del proprietario e subisce FORCE RLS: senza
    # contesto non vede nessuna riga e passa in silenzio, anche con righe orfane (provato: senza questa sospensione
    # il test di upgrade con un'origine inesistente non fallisce). Per la sola durata di questa transazione (DDL
    # transazionale, lock esclusivo) si toglie FORCE e lo si ripristina prima del commit (come 0006).
    for tabella in TABELLE:
        op.execute(f"ALTER TABLE {tabella} NO FORCE ROW LEVEL SECURITY")
    for tabella, (_risorsa, fk_risorsa) in TABELLE.items():
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_origine_fk "
            "FOREIGN KEY (tenant_id, site_id, source_schedule_revision_id) "
            "REFERENCES schedule_revision (tenant_id, site_id, id)"
        )
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_blocco_fk "
            "FOREIGN KEY (tenant_id, site_id, route_block_id) REFERENCES route_block (tenant_id, site_id, id)"
        )
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_origine_blocco_fk "
            "FOREIGN KEY (tenant_id, route_block_id, source_schedule_revision_id) "
            "REFERENCES route_block (tenant_id, id, schedule_revision_id)"
        )
        op.execute(f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_blocco_risorsa_fk {fk_risorsa}")
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_origine_obbligatoria "
            "CHECK (NOT active OR (source_schedule_revision_id IS NOT NULL AND route_block_id IS NOT NULL)) NOT VALID"
        )
    for tabella in TABELLE:
        op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")


def downgrade() -> None:
    for tabella in TABELLE:
        for vincolo in (
            "origine_obbligatoria",
            "blocco_risorsa_fk",
            "origine_blocco_fk",
            "blocco_fk",
            "origine_fk",
        ):
            op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT IF EXISTS {tabella}_{vincolo}")
