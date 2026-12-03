"""Isolamento multi-tenant: registro aziende, sedi, chiavi esterne e ruolo di manutenzione (W-ARC-005).

REQ-ARC-005, HCM-07 DAT-003 (FK composte), DAT-007 (tenant e site), DAT-019 (RLS fail closed).

- `tenant`: registro delle aziende (piattaforma, non tenant-scoped). RLS abilitata: il runtime
  vede solo la propria azienda e non scrive mai (la creazione è del provisioning, col migrator);
  il ruolo di manutenzione legge solo la colonna `id`. Nessuna FORCE: la tabella non ha `tenant_id` e
  il proprietario (migrator) non serve richieste.
- `site`: sedi, tenant-scoped; RLS abilitata e forzata con USING e WITH CHECK; UNIQUE (tenant_id, id)
  per le FK composte future e codice univoco per azienda.
- FK `tenant_id` -> `tenant(id)` su tutte le tabelle `tec_*`. `tec_indice_allegato` referenzia
  `tec_allegato` con FK composta (tenant_id, id): un indice non può puntare a un allegato di un'altra azienda.
- Ruolo di manutenzione `hcm_maintenance` (alternativa A): NOBYPASSRLS, nessun DDL; privilegi minimi
  su `tec_outbox` (relay) e `tec_job` (riconcilia). Come `hcm_runtime`, lo crea il provisioning
  (compose, test): se manca la migrazione fallisce.

Precondizioni: ogni `tenant_id` già presente nelle tabelle `tec_*` deve esistere in `tenant`, altrimenti la
migrazione fallisce (fail closed, nessun backfill implicito). La validazione delle FK avviene con FORCE tolto
e ripristinato nella stessa transazione: con FORCE la RLS nasconderebbe gli orfani anche al proprietario.
Rollback: vedi `downgrade`; elimina `site` e
`tenant` con i loro dati, perciò va eseguito solo su ambienti di prova o dopo un backup.

Revision ID: 0006
Revises: 0005
"""

from __future__ import annotations

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

TEC = (
    "tec_prenotazione",
    "tec_indisponibilita",
    "tec_outbox",
    "tec_job",
    "tec_allegato",
    "tec_indice_allegato",
)
CONTESTO = "NULLIF(current_setting('hcm.tenant_id', true), '')::uuid"


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE tenant (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            code text NOT NULL CHECK (code <> ''),
            name text NOT NULL CHECK (name <> ''),
            status text NOT NULL DEFAULT 'attivo' CHECK (status IN ('attivo', 'disattivato')),
            creato_il timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT tenant_code_key UNIQUE (code)
        )
        """
    )
    op.execute("ALTER TABLE tenant ENABLE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY tenant_proprio ON tenant FOR SELECT TO hcm_runtime USING (id = {CONTESTO})")
    op.execute("CREATE POLICY tenant_elenco ON tenant FOR SELECT TO hcm_maintenance USING (true)")
    # I privilegi predefiniti di 0005 darebbero DML al runtime: il registro è di sola lettura.
    op.execute("REVOKE INSERT, UPDATE, DELETE ON tenant FROM hcm_runtime")
    op.execute("GRANT USAGE ON SCHEMA public TO hcm_maintenance")
    op.execute("GRANT SELECT (id) ON tenant TO hcm_maintenance")

    op.execute(
        """
        CREATE TABLE site (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_id uuid NOT NULL REFERENCES tenant (id),
            code text NOT NULL CHECK (code <> ''),
            name text NOT NULL CHECK (name <> ''),
            address text,
            timezone text NOT NULL DEFAULT 'Europe/Rome',
            CONSTRAINT site_tenant_id_id_key UNIQUE (tenant_id, id),
            CONSTRAINT site_tenant_code_key UNIQUE (tenant_id, code)
        )
        """
    )
    op.execute("ALTER TABLE site ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE site FORCE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY site_tenant ON site "
        f"USING (tenant_id = {CONTESTO}) WITH CHECK (tenant_id = {CONTESTO})"
    )

    # Con FORCE RLS anche il proprietario vede solo le righe del proprio contesto: la validazione delle FK
    # non vedrebbe i tenant_id orfani e passerebbe in silenzio. Per la sola durata di questa transazione di
    # migrazione (DDL transazionale, lock esclusivo, nessuna richiesta concorrente) si toglie FORCE e lo si
    # ripristina prima del commit; se una FK non regge la migrazione fallisce e torna tutto com'era.
    for tabella in TEC:
        op.execute(f"ALTER TABLE {tabella} NO FORCE ROW LEVEL SECURITY")
    for tabella in TEC:
        op.execute(
            f"ALTER TABLE {tabella} ADD CONSTRAINT {tabella}_tenant_fk "
            "FOREIGN KEY (tenant_id) REFERENCES tenant (id)"
        )
    # DAT-003: il riferimento tra tabelle tenant-scoped include tenant_id.
    op.execute("ALTER TABLE tec_allegato ADD CONSTRAINT tec_allegato_tenant_id_id_key UNIQUE (tenant_id, id)")
    op.execute("ALTER TABLE tec_indice_allegato DROP CONSTRAINT tec_indice_allegato_allegato_id_fkey")
    op.execute(
        "ALTER TABLE tec_indice_allegato ADD CONSTRAINT tec_indice_allegato_allegato_fk "
        "FOREIGN KEY (tenant_id, allegato_id) REFERENCES tec_allegato (tenant_id, id) ON DELETE CASCADE"
    )

    for tabella in TEC:
        op.execute(f"ALTER TABLE {tabella} FORCE ROW LEVEL SECURITY")
    # Privilegi minimi: il relay legge l'outbox e marca solo `pubblicato_il`; riconcilia legge solo le colonne
    # che usa (il filtro della policy su tenant_id non richiede privilegi di colonna).
    op.execute("GRANT SELECT ON tec_outbox TO hcm_maintenance")
    op.execute("GRANT UPDATE (pubblicato_il) ON tec_outbox TO hcm_maintenance")
    op.execute("GRANT SELECT (id, priorita, stato, aggiornato_il, lease_fino) ON tec_job TO hcm_maintenance")

    # Controllo finale (fail closed): ogni tabella tec_* deve avere FORCE RLS dopo la migrazione.
    elenco = ", ".join(f"'{t}'" for t in TEC)
    op.execute(
        """
        DO $$
        DECLARE t text;
        BEGIN
            FOR t IN SELECT relname FROM pg_class
                     WHERE relname IN (__ELENCO__) AND relkind = 'r' AND NOT relforcerowsecurity
            LOOP
                RAISE EXCEPTION 'FORCE ROW LEVEL SECURITY assente su %', t;
            END LOOP;
        END
        $$
        """.replace("__ELENCO__", elenco)
    )


def downgrade() -> None:
    op.execute("REVOKE ALL ON tec_job, tec_outbox FROM hcm_maintenance")
    op.execute("ALTER TABLE tec_indice_allegato DROP CONSTRAINT tec_indice_allegato_allegato_fk")
    op.execute(
        "ALTER TABLE tec_indice_allegato ADD CONSTRAINT tec_indice_allegato_allegato_id_fkey "
        "FOREIGN KEY (allegato_id) REFERENCES tec_allegato (id) ON DELETE CASCADE"
    )
    op.execute("ALTER TABLE tec_allegato DROP CONSTRAINT tec_allegato_tenant_id_id_key")
    for tabella in reversed(TEC):
        op.execute(f"ALTER TABLE {tabella} DROP CONSTRAINT {tabella}_tenant_fk")
    op.execute("DROP TABLE site")
    op.execute("DROP TABLE tenant")
    op.execute("REVOKE USAGE ON SCHEMA public FROM hcm_maintenance")
