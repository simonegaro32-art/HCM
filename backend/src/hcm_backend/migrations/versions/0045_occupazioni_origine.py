"""Origine delle occupazioni: colonna `source_schedule_revision_id` (DoR M06 §1.2 punto 2; W-REQ-006 in
arrivo; HCM-07:167 `operator_commitment`/`vehicle_commitment`, DAT-003).

Le occupazioni nate dalla conferma di una visita citeranno la revisione di calendario di origine. Il nome di
HCM-07 (`source_plan_revision_id`) contiene un termine vietato dal controllo di prodotto unico TV-CFG-006:
si usa `source_schedule_revision_id`. Espansione compatibile con le righe di M05:

- colonna `uuid` NULLABLE su `operator_commitment` e `vehicle_commitment` (le righe esistenti restano valide
  con NULL), SENZA FK: `schedule_revision` nasce nell'ondata 3 di M06, che aggiungera la FK composta
  `(tenant_id, source_schedule_revision_id)` e, per le righe nuove, l'obbligo (CHECK NOT VALID);
- `GRANT INSERT` della sola colonna al runtime (nessun UPDATE: la colonna e immutabile);
- la funzione di trigger `<tabella>_invarianti` e SOSTITUITA: la disattivazione (unica modifica ammessa)
  richiede che anche l'origine sia invariata. Il corpo e quello della 0041 con quella sola condizione in piu
  (si parte dalla definizione installata, nessun testo duplicato).

Privilegi: invariati (REVOKE e GRANT della 0041), piu `INSERT (source_schedule_revision_id)`.

Rollback: `downgrade` ripristina la funzione e toglie la colonna; rifiuta (55000, nessuna modifica) se esiste
anche un'occupazione con un'origine valorizzata (sarebbe perdita di dati), azienda per azienda.

Revision ID: 0045
Revises: 0044
"""

from __future__ import annotations

from alembic import op

revision = "0045"
down_revision = "0044"
branch_labels = None
depends_on = None

TABELLE = ("operator_commitment", "vehicle_commitment")
# Riga della funzione della 0041 dopo la quale si aggiunge la condizione sull'origine.
ANCORA = "AND NEW.route_block_id IS NOT DISTINCT FROM OLD.route_block_id"
ORIGINE = "AND NEW.source_schedule_revision_id IS NOT DISTINCT FROM OLD.source_schedule_revision_id"


def _sostituisci(tabella: str, da: str, a: str) -> None:
    """Ricrea `<tabella>_invarianti` dalla definizione installata, cambiando UNA riga (e verificandolo)."""
    op.execute(
        f"""
        DO $$
        DECLARE v_def text; v_nuova text;
        BEGIN
            SELECT pg_get_functiondef('public.{tabella}_invarianti()'::regprocedure) INTO v_def;
            v_nuova := replace(v_def, {_lit(da)}, {_lit(a)});
            IF v_nuova = v_def THEN
                RAISE EXCEPTION 'migrazione 0045: riga attesa non trovata in {tabella}_invarianti';
            END IF;
            EXECUTE v_nuova;
        END
        $$
        """
    )


def _lit(testo: str) -> str:
    return "'" + testo.replace("'", "''") + "'"


def upgrade() -> None:
    for tabella in TABELLE:
        op.execute(f"ALTER TABLE {tabella} ADD COLUMN source_schedule_revision_id uuid")
        op.execute(f"GRANT INSERT (source_schedule_revision_id) ON {tabella} TO hcm_runtime")
        _sostituisci(tabella, ANCORA, f"{ANCORA}\n                       {ORIGINE}")


def downgrade() -> None:
    for tabella in TABELLE:
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot
                    + (SELECT count(*) FROM public.operator_commitment
                       WHERE source_schedule_revision_id IS NOT NULL)
                    + (SELECT count(*) FROM public.vehicle_commitment
                       WHERE source_schedule_revision_id IS NOT NULL);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0045 rifiutato: esistono % occupazioni con un''origine; '
                    'l''origine non si cancella. Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for tabella in TABELLE:
        _sostituisci(tabella, f"{ANCORA}\n                       {ORIGINE}", ANCORA)
        op.execute(f"ALTER TABLE {tabella} DROP COLUMN source_schedule_revision_id")
