"""Giri con piu visite (W-OPT-007, W-OPT-009; REQ-OPT-005/007/009; MAT-012, MAT-013, MAT-014; DEC-119, DEC-121; DoR M07 §4).

Le tabelle dei percorsi (0047) ammettono gia piu fermate per blocco. Qui si aggiunge solo cio che serve a proporre e a
scrivere l'inserimento di una visita in un giro confermato.

- `proposal_change.joined_block_id` e `second_joined_block_id`: i giri confermati che il giro proposto sostituisce, della
  stessa sede (FK composte). Al piu due: la visita nuova sta in un giro oppure ne unisce due.
- `planning_proposal.metric_l` puo essere negativo: e la DIFFERENZA di costo fra i giri dopo e prima, e unire due giri puo
  far risparmiare strada.
- `schedule_revision.cause` ammette `ricomposizione` (senza motivo ne proposta): le visite rimaste in un giro da cui una e
  uscita. Orari, persone e mezzo delle visite rimaste non cambiano.
- Occupazioni RIPORTATE: togliere una visita da un giro deve restare possibile anche quando il mezzo del giro si e fermato
  o un operatore non e piu operativo (e spesso il motivo per cui la si toglie). In una `ricomposizione`, e solo li, la
  risorsa puo restare impegnata dentro un intervallo che occupava gia, liberato dal giro da cui viene una delle visite
  del giro nuovo (la revisione precedente della visita sta in quel giro) e non prima di questa transazione: nessun
  impegno nuovo su una risorsa indisponibile. La visita resta segnalata dalla rivalutazione.

Rollback (fail closed): `downgrade` rifiuta (55000) se esiste un cambio con giri uniti, una revisione `ricomposizione`, un
costo negativo o un giro con piu visite (azienda per azienda); altrimenti ripristina vincoli e funzioni di 0052.

Revision ID: 0053
Revises: 0052
"""

# ruff: noqa: E501, S608 (SQL e testo della migrazione; frammenti costanti)
from __future__ import annotations

from alembic import op

revision = "0053"
down_revision = "0052"
branch_labels = None
depends_on = None

ANCORA = "NEW.created_at := clock_timestamp();"
RISORSE = {"operator_commitment": "operator_id", "vehicle_commitment": "vehicle_id"}


def _riporto(tabella: str, risorsa: str) -> str:
    return (
        f"{ANCORA}\n"
        "                    IF EXISTS (\n"
        "                        SELECT 1 FROM public.schedule_revision r\n"
        f"                        JOIN public.{tabella} c ON c.tenant_id = r.tenant_id AND c.site_id = NEW.site_id\n"
        "                        WHERE r.tenant_id = NEW.tenant_id AND r.id = NEW.source_schedule_revision_id\n"
        f"                          AND r.cause = 'ricomposizione' AND c.{risorsa} = NEW.{risorsa} AND NOT c.active\n"
        "                          AND c.deactivated_at >= transaction_timestamp() AND c.occupied_range @> NEW.occupied_range\n"
        "                          AND EXISTS (\n"
        "                              SELECT 1 FROM public.route_stop n\n"
        "                              JOIN public.visit_schedule_revision v ON v.tenant_id = n.tenant_id\n"
        "                                  AND v.id = n.visit_schedule_revision_id\n"
        "                              JOIN public.route_stop p ON p.tenant_id = v.tenant_id\n"
        "                                  AND p.visit_schedule_revision_id = v.supersedes_id\n"
        "                              WHERE n.tenant_id = NEW.tenant_id AND n.route_block_id = NEW.route_block_id\n"
        "                                AND p.route_block_id = c.route_block_id)\n"
        "                    ) THEN\n"
        "                        RETURN NEW;  -- impegno riportato, non nuovo\n"
        "                    END IF;"
    )


def _lit(testo: str) -> str:
    return "'" + testo.replace("'", "''") + "'"


def _sostituisci(funzione: str, da: str, a: str) -> None:
    op.execute(
        f"""
        DO $$
        DECLARE v_def text; v_nuova text;
        BEGIN
            SELECT pg_get_functiondef('public.{funzione}()'::regprocedure) INTO v_def;
            v_nuova := replace(v_def, {_lit(da)}, {_lit(a)});
            IF v_nuova = v_def THEN
                RAISE EXCEPTION 'migrazione 0053: testo atteso non trovato in {funzione}';
            END IF;
            EXECUTE v_nuova;
        END
        $$
        """
    )


def _cause(valori: str) -> None:
    op.execute("ALTER TABLE schedule_revision DROP CONSTRAINT schedule_revision_cause_check")
    op.execute(
        f"ALTER TABLE schedule_revision ADD CONSTRAINT schedule_revision_cause_check CHECK (cause IN ({valori}))"
    )


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE proposal_change
            ADD COLUMN joined_block_id uuid,
            ADD COLUMN second_joined_block_id uuid,
            ADD CONSTRAINT proposal_change_giri_uniti CHECK (second_joined_block_id IS NULL
                OR (joined_block_id IS NOT NULL AND second_joined_block_id <> joined_block_id)),
            ADD CONSTRAINT proposal_change_joined_block_fk FOREIGN KEY (tenant_id, site_id, joined_block_id)
                REFERENCES route_block (tenant_id, site_id, id),
            ADD CONSTRAINT proposal_change_second_joined_block_fk FOREIGN KEY (tenant_id, site_id, second_joined_block_id)
                REFERENCES route_block (tenant_id, site_id, id)
        """
    )
    op.execute("GRANT INSERT (joined_block_id, second_joined_block_id) ON proposal_change TO hcm_runtime")
    op.execute("ALTER TABLE planning_proposal DROP CONSTRAINT planning_proposal_metric_l_check")
    _cause("'conferma', 'modifica', 'ricomposizione'")
    op.execute(
        "ALTER TABLE schedule_revision ADD CONSTRAINT schedule_revision_ricomposizione "
        "CHECK (cause <> 'ricomposizione' OR source_proposal_id IS NULL)"
    )
    for tabella, risorsa in RISORSE.items():
        _sostituisci(f"{tabella}_invarianti", ANCORA, _riporto(tabella, risorsa))


def downgrade() -> None:
    for tabella in ("schedule_revision", "planning_proposal", "proposal_change", "route_stop"):
        op.execute(f"LOCK TABLE public.{tabella} IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                v_tot := v_tot
                    + (SELECT count(*) FROM public.proposal_change WHERE joined_block_id IS NOT NULL)
                    + (SELECT count(*) FROM public.planning_proposal WHERE metric_l < 0)
                    + (SELECT count(*) FROM public.schedule_revision WHERE cause = 'ricomposizione')
                    + (SELECT count(*) FROM public.route_stop WHERE kind = 'visita' AND stop_order > 2);
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0053 rifiutato: esistono % righe di giri con piu visite; sono dati '
                    'dell''azienda e non si cancellano. Nessuna modifica eseguita.', v_tot USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for tabella, risorsa in RISORSE.items():
        _sostituisci(f"{tabella}_invarianti", _riporto(tabella, risorsa), ANCORA)
    op.execute("ALTER TABLE schedule_revision DROP CONSTRAINT schedule_revision_ricomposizione")
    _cause("'conferma', 'modifica'")
    op.execute(
        "ALTER TABLE planning_proposal ADD CONSTRAINT planning_proposal_metric_l_check CHECK (metric_l >= 0)"
    )
    op.execute(
        "ALTER TABLE proposal_change DROP CONSTRAINT proposal_change_giri_uniti, "
        "DROP CONSTRAINT proposal_change_joined_block_fk, DROP CONSTRAINT proposal_change_second_joined_block_fk, "
        "DROP COLUMN second_joined_block_id, DROP COLUMN joined_block_id"
    )
