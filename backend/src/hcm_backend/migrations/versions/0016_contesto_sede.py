"""Contesto di sede della sessione (W-HUB-016; REQ-HUB-016, CA-HUB-016-01; HCM-08 API-002 `/me/context`).

Aggiunge a `session` la colonna `context_site_id` (nullable): la sede operativa scelta da un utente D/A
nell'hub, valida per quella sessione e per nessun'altra. Una sola sede alla volta; NULL = nessuna sede
scelta (fail closed: le rotte di sede rispondono 409).

- FK composta `(tenant_id, context_site_id)` verso `site (tenant_id, id)` (DAT-003): il contesto non puo
  puntare a una sede di un'altra azienda. Con `context_site_id` NULL la FK non si applica (MATCH SIMPLE).
- Indice `session_context_site_idx` su `(tenant_id, context_site_id)`: serve ai controlli della FK composta
  (cancellazione o modifica di una sede) e alle ricerche per sede, senza scansione dell'intera `session`.
- Residuo: la FK e NO ACTION e le sessioni revocate sono immutabili (trigger): una sede usata come
  contesto da una sessione revocata o scaduta non si potra cancellare (la riga non si puo azzerare).
  Le sedi si disattivano, non si cancellano; se servisse cancellarle, serve una decisione (README).
- RLS invariata: la policy `session_tenant` (FORCE, USING e WITH CHECK su `tenant_id`) vale per ogni colonna.
  Nessun nuovo privilegio: il runtime aveva gia UPDATE su `session`, il manutentore nessuno.
- Il trigger `session_invarianti` non cambia: `context_site_id` puo cambiare finche la sessione e viva; su
  una sessione revocata nessuna colonna cambia piu (il contesto cade con la revoca, DEC-36).
- Il contesto non amplia i permessi: l'ambito resta quello dell'account, riletto dal database sempre.

Rollback: `downgrade` elimina la colonna (e con essa FK e indice). I contesti scelti si perdono: gli utenti
riselezionano la sede al prossimo accesso. Nessun'altra tabella e toccata.

Revision ID: 0016
Revises: 0015
"""

from __future__ import annotations

from alembic import op

revision = "0016"
down_revision = "0015"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE session ADD COLUMN context_site_id uuid, "
        "ADD CONSTRAINT session_context_site_fk FOREIGN KEY (tenant_id, context_site_id) "
        "REFERENCES site (tenant_id, id)"
    )
    op.execute("CREATE INDEX session_context_site_idx ON session (tenant_id, context_site_id)")


def downgrade() -> None:
    op.execute("ALTER TABLE session DROP COLUMN context_site_id")  # elimina anche la FK e l'indice
