"""Cancellazione remota: stato del wipe sul dispositivo (W-SEC-007 parte 1; REQ-SEC-007, CA-SEC-007-01).

HCM-04 PER-018 e SV-19; HCM-07 `device`; HCM-08 (wipe); DEC-31 (tenant solo dal percorso), DEC-36, DEC-42.

Colonne nuove su `device` (tutte nullable, nessun default, nessun dato da migrare):

- `wipe_requested_at`, `wipe_requested_by`: richiesta del wipe e account che la fa (FK composta
  `(tenant_id, wipe_requested_by)` verso `account`: l'attore e della stessa azienda). Insieme (CHECK).
- `wipe_delivered_at`: il telefono ha ricevuto l'ordine. Solo dopo la richiesta (CHECK).
- `wipe_ack_at`, `wipe_result` (`completo` o `parziale_pendenti`), `wipe_pending_count` (0..10000): conferma
  del telefono. Le tre colonne sono tutte nulle o tutte valorizzate (CHECK) e solo dopo la consegna (CHECK).

Il trigger `device_invarianti` di 0017 rifiutava QUALUNQUE UPDATE su un dispositivo revocato: il wipe, che
puo seguire la revoca, non sarebbe registrabile. La nuova funzione (stesso nome e stesso trigger) ammette:

- identita (`id`, `tenant_id`, `account_id`, `app_instance_id`, `platform`, `created_at`) immutabile;
- `revoked_at` e `revoked_reason`: sola transizione NULL -> valore; su un dispositivo revocato anche
  `last_seen_at` resta quello della revoca (come in 0017);
- colonne del wipe: sola transizione NULL -> valore, e UN solo passo per UPDATE nell'ordine richiesta,
  consegna, conferma (la conferma porta insieme esito e conteggio). Nessuna colonna del wipe si azzera, si
  corregge o si riscrive: una seconda conferma o una richiesta ripetuta sono rifiutate (23514).

RLS invariata (0017: ENABLE + FORCE e policy `device_tenant` con USING e WITH CHECK sul tenant). Privilegi
invariati e coerenti con 0017: al runtime SELECT, INSERT, UPDATE sulla tabella (le colonne nuove li
ereditano), nessun DELETE; il ruolo di manutenzione non ha privilegi.

Rollback: `downgrade` ripristina la funzione di 0017 (PRIMA di togliere le colonne, che la nuova funzione
referenzia) e poi elimina le colonne con i loro vincoli (FK e CHECK). Si perde lo stato del wipe registrato:
un wipe richiesto ma non ancora confermato non sara piu consegnato; la revoca del dispositivo, indipendente,
resta. Le colonne nuove non entrano in nessun indice e nessuna tabella precedente cambia. Il downgrade non
fallisce con dati presenti; i telefoni non ancora cancellati restano da cancellare per altra via.

Revision ID: 0018
Revises: 0017
"""

from __future__ import annotations

from alembic import op

revision = "0018"
down_revision = "0017"
branch_labels = None
depends_on = None

_FUNZIONE_0017 = """
CREATE OR REPLACE FUNCTION device_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.revoked_at IS NOT NULL AND NEW IS DISTINCT FROM OLD THEN
        RAISE EXCEPTION 'device: un dispositivo revocato non cambia' USING ERRCODE = '23514';
    END IF;
    IF (NEW.id, NEW.tenant_id, NEW.account_id, NEW.app_instance_id, NEW.platform, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.tenant_id, OLD.account_id, OLD.app_instance_id, OLD.platform, OLD.created_at)
    THEN
        RAISE EXCEPTION 'device: identita e creazione non cambiano' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""

_FUNZIONE_0018 = """
CREATE OR REPLACE FUNCTION device_invarianti() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    passi_prima integer;
    passi_dopo integer;
    resto device;
BEGIN
    IF (NEW.id, NEW.tenant_id, NEW.account_id, NEW.app_instance_id, NEW.platform, NEW.created_at)
       IS DISTINCT FROM
       (OLD.id, OLD.tenant_id, OLD.account_id, OLD.app_instance_id, OLD.platform, OLD.created_at)
    THEN
        RAISE EXCEPTION 'device: identita e creazione non cambiano' USING ERRCODE = '23514';
    END IF;
    resto := NEW;
    resto.wipe_requested_at := OLD.wipe_requested_at;
    resto.wipe_requested_by := OLD.wipe_requested_by;
    resto.wipe_delivered_at := OLD.wipe_delivered_at;
    resto.wipe_ack_at := OLD.wipe_ack_at;
    resto.wipe_result := OLD.wipe_result;
    resto.wipe_pending_count := OLD.wipe_pending_count;
    IF OLD.revoked_at IS NOT NULL AND resto IS DISTINCT FROM OLD THEN
        RAISE EXCEPTION 'device: un dispositivo revocato non cambia' USING ERRCODE = '23514';
    END IF;
    IF (OLD.wipe_requested_at IS NOT NULL AND
        (NEW.wipe_requested_at, NEW.wipe_requested_by)
        IS DISTINCT FROM (OLD.wipe_requested_at, OLD.wipe_requested_by))
       OR (OLD.wipe_delivered_at IS NOT NULL AND NEW.wipe_delivered_at IS DISTINCT FROM OLD.wipe_delivered_at)
       OR (OLD.wipe_ack_at IS NOT NULL AND
           (NEW.wipe_ack_at, NEW.wipe_result, NEW.wipe_pending_count)
           IS DISTINCT FROM (OLD.wipe_ack_at, OLD.wipe_result, OLD.wipe_pending_count))
    THEN
        RAISE EXCEPTION 'device: lo stato del wipe non si azzera ne si riscrive' USING ERRCODE = '23514';
    END IF;
    passi_prima := (OLD.wipe_requested_at IS NOT NULL)::int + (OLD.wipe_delivered_at IS NOT NULL)::int
                   + (OLD.wipe_ack_at IS NOT NULL)::int;
    passi_dopo := (NEW.wipe_requested_at IS NOT NULL)::int + (NEW.wipe_delivered_at IS NOT NULL)::int
                  + (NEW.wipe_ack_at IS NOT NULL)::int;
    IF passi_dopo - passi_prima > 1 THEN
        RAISE EXCEPTION 'device: il wipe avanza di un passo alla volta' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END
$$
"""


def upgrade() -> None:
    op.execute(
        """
        ALTER TABLE device
            ADD COLUMN wipe_requested_at timestamptz,
            ADD COLUMN wipe_requested_by uuid,
            ADD COLUMN wipe_delivered_at timestamptz,
            ADD COLUMN wipe_ack_at timestamptz,
            ADD COLUMN wipe_result text,
            ADD COLUMN wipe_pending_count integer,
            ADD CONSTRAINT device_wipe_richiesta_fk FOREIGN KEY (tenant_id, wipe_requested_by)
                REFERENCES account (tenant_id, id),
            ADD CONSTRAINT device_wipe_richiesta_coerente CHECK (
                (wipe_requested_at IS NULL) = (wipe_requested_by IS NULL)
            ),
            ADD CONSTRAINT device_wipe_consegna_dopo_richiesta CHECK (
                wipe_delivered_at IS NULL OR wipe_requested_at IS NOT NULL
            ),
            ADD CONSTRAINT device_wipe_conferma_coerente CHECK (
                (wipe_ack_at IS NULL) = (wipe_result IS NULL)
                AND (wipe_ack_at IS NULL) = (wipe_pending_count IS NULL)
            ),
            ADD CONSTRAINT device_wipe_conferma_dopo_consegna CHECK (
                wipe_ack_at IS NULL OR wipe_delivered_at IS NOT NULL
            ),
            ADD CONSTRAINT device_wipe_esito CHECK (wipe_result IN ('completo', 'parziale_pendenti')),
            ADD CONSTRAINT device_wipe_conteggio CHECK (wipe_pending_count BETWEEN 0 AND 10000)
        """
    )
    op.execute(_FUNZIONE_0018)  # il trigger `device_invarianti` di 0017 chiama la funzione per nome


def downgrade() -> None:
    op.execute(_FUNZIONE_0017)  # prima: la funzione nuova referenzia le colonne
    op.execute(
        """
        ALTER TABLE device
            DROP COLUMN wipe_requested_at,
            DROP COLUMN wipe_requested_by,
            DROP COLUMN wipe_delivered_at,
            DROP COLUMN wipe_ack_at,
            DROP COLUMN wipe_result,
            DROP COLUMN wipe_pending_count
        """
    )
