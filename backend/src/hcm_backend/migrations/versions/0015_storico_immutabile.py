"""Immutabilita operativa dello storico e rettifica tracciata (W-HIS-001; REQ-HIS-001, CA-HIS-001-01).

HCM-03 BR-HIS-001 (nessuna modifica diretta ne ripristino da utenti ordinari), HCM-04 PER-064 (nessuno altera
direttamente storico o audit; retention e rettifica sono autorizzazioni distinte) e PER-027 (rettifica senza
riscrivere lo storico), HCM-07 `operational_history_event` (immutabile per gli utenti ordinari; cancellazione
e anonimizzazione legittime sono un'altra via), DoR M03 punto 4 (i privilegi predefiniti di 0005 danno UPDATE
e DELETE alle tabelle future).

Immutabilita (modello di 0012):
- il runtime ha solo SELECT e INSERT a colonne (REVOKE esplicito di UPDATE, DELETE, TRUNCATE, REFERENCES,
  TRIGGER; la manutenzione non ha alcun privilegio): lo si rinnova qui, cosi la garanzia non dipende dallo
  stato di 0014;
- trigger BEFORE UPDATE e BEFORE DELETE per riga e BEFORE TRUNCATE per istruzione, per chiunque, il
  proprietario compreso (errore 55000). Limite noto: un DBA con DDL (ALTER TABLE ... DISABLE TRIGGER) o
  superutente puo aggirarli; la catena di hash contro la manomissione del DBA non e prevista in M03.
- Cancellazione e anonimizzazione legittime (retention TBD-13, diritti GDPR) NON sono previste qui: verranno
  con W-SEC-008 come procedura separata, autorizzata e auditata (che dovra disabilitare i trigger solo nel
  proprio perimetro, mai dal runtime).

Forma interna di `before_after_minimal` (residuo di W-LIF-008): `before` e `after` sono assenti, null o
oggetti PIATTI con valori solo stringa (nessun annidamento, numero, booleano, array).

Rettifica (BR-HIS-001: un errore si corregge con un nuovo evento, l'originale non cambia):
- `corrects_event_id` (FK composta con l'azienda) punta all'evento corretto; la FK a cinque colonne
  `(tenant_id, corrects_event_id, site_id, aggregate_type, aggregate_id)` impone nel database stessa sede e
  stesso aggregato dell'originale;
- una rettifica ha `event_type = 'rettifica'` e un `reason_code` obbligatorio; viceversa `rettifica` e
  riservato alle rettifiche (CHECK);
- una sola rettifica per evento (indice unico parziale: anche un doppio invio non duplica) e mai una
  rettifica di una rettifica (trigger BEFORE INSERT, che verifica anche l'aggregato 'visita': gli eventi di
  sistema `account_permessi` non si rettificano). VALORI PROVVISORI, da confermare dal titolare.

Rollback: `downgrade` toglie trigger, colonna, vincoli e funzioni di questa migrazione; le righe restano e le
eventuali rettifiche diventano eventi ordinari (`rettifica.scollegata`, con il motivo) senza il riferimento
all'originale.
Lo storico di 0014 non va perso. Nessun passo manuale sui volumi esistenti: le righe di 0014 rispettano i
nuovi vincoli (before/after sono dizionari di stringhe); se una riga esterna non li rispettasse, l'upgrade
fallisce senza modificare nulla (DDL transazionale).

Revision ID: 0015
Revises: 0014
"""

from __future__ import annotations

from alembic import op

# ruff: noqa: S608 (SQL composto solo dal nome di tabella costante)

revision = "0015"
down_revision = "0014"
branch_labels = None
depends_on = None

TABELLA = "operational_history_event"
FK_RETTIFICA = "tenant_id, corrects_event_id, site_id, aggregate_type, aggregate_id"
CHIAVE_RETTIFICA = "tenant_id, id, site_id, aggregate_type, aggregate_id"


def upgrade() -> None:
    # 1. privilegi: si riparte da zero (0005 darebbe DML completo alle tabelle future)
    op.execute(f"REVOKE ALL ON {TABELLA} FROM hcm_runtime")
    op.execute(f"REVOKE ALL ON {TABELLA} FROM hcm_maintenance")
    op.execute(f"GRANT SELECT ON {TABELLA} TO hcm_runtime")
    op.execute(
        f"GRANT INSERT (tenant_id, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, "
        f"reason_code, actor_account_id, correlation_id) ON {TABELLA} TO hcm_runtime"
    )

    # 2. trigger di immutabilita, per chiunque
    op.execute(
        """
        CREATE FUNCTION storico_operativo_immutabile() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'storico operativo: nessuna modifica, cancellazione o svuotamento (%)', TG_OP
                USING ERRCODE = '55000';
        END
        $$
        """
    )
    for operazione in ("update", "delete"):
        op.execute(
            f"CREATE TRIGGER {TABELLA}_no_{operazione} BEFORE {operazione.upper()} ON {TABELLA} "
            "FOR EACH ROW EXECUTE FUNCTION storico_operativo_immutabile()"
        )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_no_truncate BEFORE TRUNCATE ON {TABELLA} "
        "FOR EACH STATEMENT EXECUTE FUNCTION storico_operativo_immutabile()"
    )

    # 3. forma interna di before_after_minimal: before e after assenti, null o oggetti piatti di stringhe
    op.execute(
        f"""
        ALTER TABLE {TABELLA} ADD CONSTRAINT operational_history_event_forma_piatta CHECK (
            NOT jsonb_path_exists(before_after_minimal,
                '$.* ? (@.type() != "object" && @.type() != "null")')
            AND NOT jsonb_path_exists(before_after_minimal, 'strict $.*.* ? (@.type() != "string")',
                '{{}}'::jsonb, true)
        )
        """
    )

    # 4. rettifica tracciata
    op.execute(f"ALTER TABLE {TABELLA} ADD COLUMN corrects_event_id uuid")
    op.execute(
        f"ALTER TABLE {TABELLA} ADD CONSTRAINT operational_history_event_rettificabile_key "
        f"UNIQUE ({CHIAVE_RETTIFICA})"
    )
    op.execute(
        f"ALTER TABLE {TABELLA} ADD CONSTRAINT operational_history_event_rettifica_fk "
        f"FOREIGN KEY ({FK_RETTIFICA}) REFERENCES {TABELLA} ({CHIAVE_RETTIFICA})"
    )
    op.execute(
        f"ALTER TABLE {TABELLA} ADD CONSTRAINT operational_history_event_rettifica_coerente CHECK ("
        "(corrects_event_id IS NULL AND event_type <> 'rettifica') "
        "OR (corrects_event_id IS NOT NULL AND event_type = 'rettifica' AND reason_code IS NOT NULL "
        "AND corrects_event_id <> id))"
    )
    op.execute(
        f"CREATE UNIQUE INDEX {TABELLA}_una_rettifica ON {TABELLA} (tenant_id, corrects_event_id) "
        "WHERE corrects_event_id IS NOT NULL"
    )
    op.execute(f"GRANT INSERT (corrects_event_id) ON {TABELLA} TO hcm_runtime")
    op.execute(
        f"""
        CREATE FUNCTION storico_operativo_rettifica_valida() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            -- l'originale e di una visita e non e a sua volta una rettifica (stessa azienda: FK composta)
            IF NOT EXISTS (
                SELECT 1 FROM {TABELLA} o
                WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.corrects_event_id
                  AND o.aggregate_type = 'visita' AND o.corrects_event_id IS NULL
            ) THEN
                RAISE EXCEPTION 'storico operativo: l''evento non e rettificabile' USING ERRCODE = '23514';
            END IF;
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        f"CREATE TRIGGER {TABELLA}_rettifica_valida BEFORE INSERT ON {TABELLA} "
        "FOR EACH ROW WHEN (NEW.corrects_event_id IS NOT NULL) "
        "EXECUTE FUNCTION storico_operativo_rettifica_valida()"
    )


def downgrade() -> None:
    # I trigger di immutabilita cadono per primi: il rollback e un'operazione del proprietario. Le rettifiche
    # diventano eventi ordinari `rettifica.scollegata` (il codice `rettifica` e riservato alle rettifiche e il
    # riferimento all'originale sta per sparire): cosi una risalita non trova righe incoerenti.
    for suffisso in ("no_update", "no_delete", "no_truncate"):
        op.execute(f"DROP TRIGGER {TABELLA}_{suffisso} ON {TABELLA}")
    op.execute(f"ALTER TABLE {TABELLA} DROP CONSTRAINT operational_history_event_rettifica_coerente")
    op.execute(f"ALTER TABLE {TABELLA} NO FORCE ROW LEVEL SECURITY")  # il proprietario vede ogni azienda
    op.execute(
        f"UPDATE {TABELLA} SET event_type = 'rettifica.scollegata' WHERE corrects_event_id IS NOT NULL"
    )
    op.execute(f"ALTER TABLE {TABELLA} FORCE ROW LEVEL SECURITY")
    op.execute(f"DROP TRIGGER {TABELLA}_rettifica_valida ON {TABELLA}")
    op.execute("DROP FUNCTION storico_operativo_rettifica_valida()")
    op.execute(f"DROP INDEX {TABELLA}_una_rettifica")
    op.execute(f"ALTER TABLE {TABELLA} DROP CONSTRAINT operational_history_event_rettifica_fk")
    op.execute(f"ALTER TABLE {TABELLA} DROP COLUMN corrects_event_id")
    op.execute(f"ALTER TABLE {TABELLA} DROP CONSTRAINT operational_history_event_rettificabile_key")
    op.execute(f"ALTER TABLE {TABELLA} DROP CONSTRAINT operational_history_event_forma_piatta")
    op.execute("DROP FUNCTION storico_operativo_immutabile()")
