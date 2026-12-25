"""Esiti del motore di ottimizzazione (W-OPT-015, W-ARC-018; REQ-OPT-015; HCM-06 MAT-027; DEC-127; DoR M07 §6).

`optimization_run.result_class` ammette anche `OPTIMAL` (ottimo dimostrato), `INFEASIBLE_PROVEN` (impossibilita
dimostrata) ed `ERROR` (difetto tecnico, mai un'impossibilita). `occurrence_review_outcome` resta com'e: il riesame guarda
una visita per volta e non dimostra ne l'uno ne l'altra. Per lo stesso motivo un secondo vincolo ammette i due esiti
dimostrati solo per una ricerca su piu visite (`slot_serie`).

Rollback (fail closed): `downgrade` rifiuta (55000) se una corsa ha uno dei tre esiti (azienda per azienda): non si
riscrive cio che il motore ha dichiarato. Altrimenti ripristina il vincolo di 0047.

Revision ID: 0055
Revises: 0054
"""

# ruff: noqa: E501, S608 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0055"
down_revision = "0054"
branch_labels = None
depends_on = None

PRIMA = "'FEASIBLE', 'TIME_LIMIT_FEASIBLE', 'TIME_LIMIT_NO_SOLUTION', 'SEARCH_EXHAUSTED_SUBDOMAIN', 'DATA_UNAVAILABLE'"
NUOVE = "'OPTIMAL', 'INFEASIBLE_PROVEN', 'ERROR'"
VINCOLO = "optimization_run_result_class_check"
DIMOSTRATI = "optimization_run_dimostrati_solo_insieme"


def _classi(valori: str) -> None:
    op.execute(f"ALTER TABLE optimization_run DROP CONSTRAINT {VINCOLO}")
    op.execute(f"ALTER TABLE optimization_run ADD CONSTRAINT {VINCOLO} CHECK (result_class IN ({valori}))")


def upgrade() -> None:
    _classi(f"{PRIMA}, {NUOVE}")
    op.execute(
        f"ALTER TABLE optimization_run ADD CONSTRAINT {DIMOSTRATI} "
        "CHECK (result_class NOT IN ('OPTIMAL', 'INFEASIBLE_PROVEN') OR run_kind = 'slot_serie')"
    )


def downgrade() -> None:
    op.execute("LOCK TABLE public.optimization_run IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        f"""
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.optimization_run WHERE result_class IN ({NUOVE}));
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0055 rifiutato: esistono % ricerche con un esito del motore. Nessuna '
                    'modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    op.execute(f"ALTER TABLE optimization_run DROP CONSTRAINT {DIMOSTRATI}")
    _classi(PRIMA)
