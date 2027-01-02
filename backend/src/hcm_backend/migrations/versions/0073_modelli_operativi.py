"""Modelli delle esportazioni operative (W-HUB-013; REQ-HUB-013; HCM-07 §13 `export_template`; DEC-210; DoR M10 §9).

`export_template` (0072) teneva solo i modelli delle statistiche. Ora `template_kind` ammette anche `operativa`, come prevede HCM-07: le
scelte di un'esportazione dell'ufficio (che cosa, colonne, filtri, periodo proposto), mai le righe. Tutto il resto (RLS, privilegi, trigger
della versione, nome unico per tipo, cancellazione con l'account) resta quello della 0072. Nessuna tabella per i file: non si conservano.

Rollback (fail closed): `downgrade` rifiuta (55000) se esistono modelli operativi.

Revision ID: 0073
Revises: 0072
"""

# ruff: noqa: E501 (SQL e testo della migrazione)
from __future__ import annotations

from alembic import op

revision = "0073"
down_revision = "0072"
branch_labels = None
depends_on = None

VINCOLO = "export_template_template_kind_check"


def _ammessi(tipi: str) -> None:
    op.execute(f"ALTER TABLE export_template DROP CONSTRAINT {VINCOLO}")
    op.execute(f"ALTER TABLE export_template ADD CONSTRAINT {VINCOLO} CHECK (template_kind IN ({tipi}))")


def upgrade() -> None:
    _ammessi("'direzionale', 'operativa'")


def downgrade() -> None:
    op.execute("LOCK TABLE public.export_template IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.export_template WHERE template_kind = 'operativa');
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0073 rifiutato: esistono % modelli di esportazione. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    _ammessi("'direzionale'")
