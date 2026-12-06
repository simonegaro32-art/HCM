"""Storico operativo separato dall'audit di sicurezza (W-LIF-008; REQ-LIF-008, CA-LIF-008-01).

HCM-07 `operational_history_event` (T, S, A: aggregate_type, aggregate_id, event_type, before_after_minimal,
reason, correlation_id), DAT-017 (storico e modifica nella stessa transazione), DAT-003 (FK composte) e
DAT-019 (RLS fail closed); HCM-04 PER-028 (A* S P; l'operatore non consulta lo storico centralizzato) e
BR-HIS-001; HCM-08 `GET S/operational-history` (non e l'audit di sicurezza).

Una tabella, tenant-scoped e per sede (`operational_history_event`): `tenant_id NOT NULL` verso `tenant`, RLS
abilitata e FORZATA, UNA policy `FOR ALL` con USING e WITH CHECK sull'espressione di 0006, `UNIQUE (tenant_id,
id)`. FK composte `(tenant_id, site_id)` verso `site` e `(tenant_id, actor_account_id)` verso `account`
(un evento di una sede o di un attore di un'altra azienda non si puo scrivere). Nessun testo libero:
`aggregate_type` e un elenco chiuso (estendibile solo con una migrazione), `event_type` e `reason_code` sono
codici, `before_after_minimal` e un oggetto JSON piccolo con le sole chiavi `before` e `after` (codici e id,
mai dati personali: lo garantisce il servizio, la forma e la dimensione il CHECK). L'ora (`occurred_at`) e
l'id li assegna il database: il runtime non ha il privilegio di INSERT su quelle colonne.

Separazione dall'audit di sicurezza: tabelle, chiavi di permesso (PER-028 contro PER-060) e rotte diverse;
un fatto che interessa entrambi (revoca di un permesso) scrive una riga in ciascuna, con contenuti diversi.

Append-only (provvisorio): il runtime ha solo SELECT e INSERT (a colonne); il ruolo di manutenzione nessun
privilegio. Mancano ancora i trigger che bloccano UPDATE e DELETE anche al proprietario, la rettifica
tracciata e la cancellazione/anonimizzazione legittima: arrivano con W-HIS-001 (immutabilita completa).
La retention dello storico e TBD-13.

Rollback: `downgrade` elimina la tabella e i dati contenuti (storico operativo): va eseguito solo su ambienti
di prova o dopo un'esportazione autorizzata. Nessuna tabella precedente e toccata. Nessun passo manuale.

Revision ID: 0014
Revises: 0013
"""

from __future__ import annotations

from alembic import op

revision = "0014"
down_revision = "0013"
branch_labels = None
depends_on = None

CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"
TIPI_AGGREGATO = "('account_permessi', 'visita')"
# Colonne che il runtime puo fornire in INSERT: id e ora li assegna il database.
INSERT_STORICO = (
    "tenant_id, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, reason_code, "
    "actor_account_id, correlation_id"
)


def upgrade() -> None:
    op.execute(
        f"""
        CREATE TABLE operational_history_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            site_id uuid NOT NULL,
            occurred_at timestamptz NOT NULL DEFAULT clock_timestamp(),
            aggregate_type text NOT NULL CHECK (aggregate_type IN {TIPI_AGGREGATO}),
            aggregate_id uuid NOT NULL,
            event_type text NOT NULL CHECK (event_type ~ '^[a-z][a-z0-9_.]{{2,63}}$'),
            before_after_minimal jsonb NOT NULL DEFAULT '{{}}'::jsonb,
            reason_code text CHECK (reason_code ~ '^[a-z][a-z0-9_]{{2,63}}$'),
            actor_account_id uuid NOT NULL,
            correlation_id text NOT NULL CHECK (correlation_id ~ '^[A-Za-z0-9-]{{8,64}}$'),
            CONSTRAINT operational_history_event_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT operational_history_event_site_fk FOREIGN KEY (tenant_id, site_id)
                REFERENCES site (tenant_id, id),
            CONSTRAINT operational_history_event_actor_fk FOREIGN KEY (tenant_id, actor_account_id)
                REFERENCES account (tenant_id, id),
            CONSTRAINT operational_history_event_forma_minima CHECK (
                jsonb_typeof(before_after_minimal) = 'object'
                AND (before_after_minimal - ARRAY['before', 'after']) = '{{}}'::jsonb
                AND octet_length(before_after_minimal::text) <= 512
            )
        )
        """
    )
    op.execute("ALTER TABLE operational_history_event ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE operational_history_event FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY operational_history_event_tenant ON operational_history_event "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )
    # I privilegi predefiniti di 0005 darebbero DML completo al runtime: si parte da zero.
    op.execute("REVOKE ALL ON operational_history_event FROM hcm_runtime")
    op.execute("REVOKE ALL ON operational_history_event FROM hcm_maintenance")
    op.execute("GRANT SELECT ON operational_history_event TO hcm_runtime")
    op.execute(f"GRANT INSERT ({INSERT_STORICO}) ON operational_history_event TO hcm_runtime")
    op.execute(
        "CREATE INDEX operational_history_event_sede_idx ON operational_history_event "
        "(tenant_id, site_id, occurred_at DESC, id DESC)"
    )
    op.execute(
        "CREATE INDEX operational_history_event_aggregato_idx ON operational_history_event "
        "(tenant_id, aggregate_type, aggregate_id, occurred_at DESC)"
    )


def downgrade() -> None:
    op.execute("DROP TABLE operational_history_event")  # elimina anche indici e policy
