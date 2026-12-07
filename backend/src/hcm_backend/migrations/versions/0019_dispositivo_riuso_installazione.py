"""Installazione riusata dopo la cancellazione remota: una sola riga ATTIVA per installazione (DEC-46;
W-SEC-007 W1).

HCM-07 `device`; HCM-04 PER-018 e SV-19; DEC-43; DEC-46 (scelta del titolare, 2026-12-07: un telefono gia
cancellato a distanza, se riusato con la stessa installazione e poi riperso, deve poter essere cancellato
di nuovo).

Il vincolo `device_istanza_key` di 0017, UNIQUE (tenant_id, account_id, app_instance_id) senza filtro,
impediva una seconda riga per la stessa installazione: una riga revocata con wipe confermato e congelata
dal trigger `device_invarianti` (0018), quindi il telefono riusato non era piu cancellabile. Si
sostituisce con un indice unico PARZIALE sulle stesse colonne, `WHERE revoked_at IS NULL`: al piu una
riga attiva per installazione, quante si vuole di revocate. L'applicazione crea una nuova riga solo
quando la riga dell'installazione e revocata con wipe CONFERMATO; negli altri casi (revocata senza wipe,
wipe richiesto o consegnato non confermato) la riga resta quella e il comportamento non cambia. La
concorrenza e decisa dall'indice (`ON CONFLICT ... WHERE revoked_at IS NULL DO NOTHING` e rilettura).

Nessuna colonna, trigger, funzione, FK (composte, invariate), RLS (ENABLE + FORCE, policy `device_tenant`
con USING e WITH CHECK) o privilegio cambia: un indice non ha privilegi propri. Nessun dato da migrare:
ogni riga esistente e l'unica della sua installazione, quindi l'indice nuovo si costruisce sempre.

Rollback: `downgrade` ripristina il vincolo UNIQUE senza filtro. Se esistono piu righe per la stessa
installazione (cioe il riuso e gia avvenuto) fallisce in modo ESPLICITO (e la transazione annulla ogni
modifica allo schema; il conteggio non e leggibile dal proprietario sotto RLS FORCE): le righe di un
telefono cancellato sono prova e non si cancellano (nessun DELETE, nessuna fusione automatica); serve una
decisione del titolare. Con i dati di 0018 senza riuso il downgrade riesce e non perde nulla.

Revision ID: 0019
Revises: 0018
"""

from __future__ import annotations

from alembic import op

revision = "0019"
down_revision = "0018"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("ALTER TABLE device DROP CONSTRAINT device_istanza_key")
    op.execute(
        "CREATE UNIQUE INDEX device_istanza_attiva_key ON device (tenant_id, account_id, app_instance_id) "
        "WHERE revoked_at IS NULL"
    )


def downgrade() -> None:
    # Il controllo non si fa con un SELECT: con RLS FORCE il proprietario non vede le righe. L'indice unico
    # le vede tutte; se fallisce, l'eccezione e riscritta in modo esplicito (e la transazione annulla tutto).
    op.execute("DROP INDEX device_istanza_attiva_key")
    op.execute(
        """
        DO $$
        BEGIN
            ALTER TABLE device
                ADD CONSTRAINT device_istanza_key UNIQUE (tenant_id, account_id, app_instance_id);
        EXCEPTION WHEN unique_violation THEN
            RAISE EXCEPTION
                'downgrade 0019 impossibile: installazioni con piu righe device (riuso dopo wipe, DEC-46)'
                USING ERRCODE = '23505';
        END
        $$
        """
    )
