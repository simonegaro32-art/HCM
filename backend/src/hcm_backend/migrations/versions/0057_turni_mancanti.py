"""Ricorrenze: il riesame puo dire che una visita aspetta i turni (W-OPT-012; REQ-OPT-012; HCM-06 MAT-021; BR-REC-001;
DEC-135; DoR M07 §8).

`occurrence_review_outcome.reason_codes` ammette anche `turni_mancanti`: per quel giorno la sede non ha ancora nessun turno. La
visita resta da pianificare e si riesamina quando i turni arrivano. Nessun'altra tabella, colonna o privilegio cambia.

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se un esito usa gia il motivo nuovo.

Revision ID: 0057
Revises: 0056
"""

# ruff: noqa: E501 (SQL della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0057"
down_revision = "0056"
branch_labels = None
depends_on = None

# Copia congelata dei motivi del riesame (0056, `riesame.MOTIVI_ATTESA`)
MOTIVI = (
    "fuori_turno", "in_pausa", "rientro_oltre_turno", "qualifica_mancante", "veicolo_indisponibile", "sovrapposizione",
    "ricomposizione_fuori_sede", "professionista_assente", "non_sincronizzati", "rientro_non_in_sede",
    "cambio_non_approvato", "non_consentito_fuori_sede", "da_approvare", "guida_mancante", "dati_non_disponibili",
    "fuori_finestra", "blocco_incoerente", "fermo_dopo_conferma", "trasferimento_dopo_conferma", "turno_cambiato",
    "account_sospeso", "oltre_turno", "non_valutata", "ritardo_oltre_soglia",
)  # fmt: skip
MOTIVI_ATTESA = (*MOTIVI, "turni_mancanti")


def _motivi_riesame(codici: tuple[str, ...]) -> None:
    elenco = "ARRAY[" + ", ".join(f"'{c}'" for c in codici) + "]::text[]"
    op.execute(
        "ALTER TABLE occurrence_review_outcome DROP CONSTRAINT occurrence_review_outcome_motivi_chiusi, "
        "ADD CONSTRAINT occurrence_review_outcome_motivi_chiusi CHECK (reason_codes IS NOT NULL "
        "AND cardinality(reason_codes) <= 20 AND array_ndims(reason_codes) IS NOT DISTINCT FROM "
        f"CASE WHEN cardinality(reason_codes) = 0 THEN NULL ELSE 1 END AND reason_codes <@ {elenco})"
    )


def upgrade() -> None:
    _motivi_riesame(MOTIVI_ATTESA)


def downgrade() -> None:
    op.execute("LOCK TABLE public.occurrence_review_outcome IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot + (SELECT count(*) FROM public.occurrence_review_outcome
                                  WHERE 'turni_mancanti' = ANY (reason_codes));
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0057 rifiutato: esistono % esiti in attesa dei turni; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    _motivi_riesame(MOTIVI)
