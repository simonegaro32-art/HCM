"""Rotte del blocco legale (legal hold): privilegi minimi del runtime (W-HIS-003; REQ-HIS-003, DEC-49).

La tabella `legal_hold`, le sue invarianti (solo la Direzione impone e toglie, nessuna cancellazione, unico
cambiamento ammesso la revoca) e RLS FORCE con policy USING e WITH CHECK sono di 0021 e NON cambiano. Qui
solo:
- `GRANT INSERT (tenant_id, category, aggregate_ref, basis_ref, authorized_by)` al runtime: `id` e
  `imposed_at` hanno il default del database, `lifted_at` e `lifted_by` restano NULL. Nessun altro
  privilegio di inserimento.
- `GRANT UPDATE (lifted_at, lifted_by)` al runtime: l'unica modifica ammessa e la revoca (il trigger di 0021
  la verifica e verifica che chi revoca sia un account `direzione` della stessa azienda).
- Nessun DELETE, TRUNCATE, REFERENCES o TRIGGER al runtime; `hcm_retention` e `hcm_maintenance` restano
  senza scritture sui blocchi.
- Indice unico parziale `legal_hold_unico_attivo` su (tenant_id, category, aggregate_ref) dove
  `lifted_at IS NULL`: un solo blocco attivo per categoria e riferimento (il secondo e un conflitto).
  La creazione fallisce, senza modifiche, se esistono gia blocchi attivi duplicati.
- Trigger `legal_hold_lifted_non_futuro` (funzione nuova; la 0021 non cambia):
  rifiuta (23514) una revoca con `lifted_at` oltre `clock_timestamp()` piu 5 secondi di tolleranza. Una
  revoca datata nel futuro darebbe l'impressione di un blocco gia tolto che il job leggerebbe come ancora
  attivo, o viceversa; l'ora della revoca e quella del database.

Rollback (fail closed): `downgrade` toglie trigger e funzione, i privilegi del runtime e l'indice unico.
Nessun dato si tocca e nessun blocco si perde: i blocchi attivi restano
attivi e continuano a impedire la cancellazione (il job di conservazione li legge come prima); dopo il
rollback solo il proprietario puo imporli o toglierli. Per questo non serve alcun rifiuto del rollback.
Nessun passo manuale.

Revision ID: 0022
Revises: 0021
"""

from __future__ import annotations

from alembic import op

revision = "0022"
down_revision = "0021"
branch_labels = None
depends_on = None

COLONNE_INSERT = "tenant_id, category, aggregate_ref, basis_ref, authorized_by"
COLONNE_UPDATE = "lifted_at, lifted_by"


def upgrade() -> None:
    op.execute(f"GRANT INSERT ({COLONNE_INSERT}) ON legal_hold TO hcm_runtime")
    op.execute(f"GRANT UPDATE ({COLONNE_UPDATE}) ON legal_hold TO hcm_runtime")
    op.execute(
        "CREATE UNIQUE INDEX legal_hold_unico_attivo ON legal_hold (tenant_id, category, aggregate_ref) "
        "WHERE lifted_at IS NULL"
    )
    op.execute(
        """
        CREATE FUNCTION legal_hold_lifted_non_futuro() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NEW.lifted_at IS NOT NULL AND NEW.lifted_at > clock_timestamp() + interval '5 seconds' THEN
                RAISE EXCEPTION 'legal_hold: lifted_at nel futuro'
                    USING ERRCODE = '23514', CONSTRAINT = 'legal_hold_lifted_non_futuro';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER legal_hold_lifted_non_futuro BEFORE INSERT OR UPDATE ON legal_hold "
        "FOR EACH ROW EXECUTE FUNCTION legal_hold_lifted_non_futuro()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER legal_hold_lifted_non_futuro ON legal_hold")
    op.execute("DROP FUNCTION legal_hold_lifted_non_futuro()")
    op.execute("DROP INDEX legal_hold_unico_attivo")
    op.execute(f"REVOKE INSERT ({COLONNE_INSERT}) ON legal_hold FROM hcm_runtime")
    op.execute(f"REVOKE UPDATE ({COLONNE_UPDATE}) ON legal_hold FROM hcm_runtime")
