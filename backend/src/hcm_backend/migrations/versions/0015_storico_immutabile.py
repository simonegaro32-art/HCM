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

- solo alcuni eventi di visita si rettificano (elenco chiuso coerente con PER-027: orari effettivi e
  riapertura di una visita completata; costante `EVENTI_RETTIFICABILI`, controllata dal trigger).
  VALORI PROVVISORI, da confermare dal titolare.

Rollback (fail closed, PER-064: lo storico non si riscrive nemmeno in migrazione): `downgrade` NON modifica
alcuna riga e non tocca FORCE RLS. Se esiste anche una sola rettifica fallisce con un errore chiaro e nessuna
modifica (DDL transazionale); senza rettifiche toglie trigger, colonna, vincoli e funzioni di questa
migrazione. Per tornare indietro con rettifiche serve una decisione del titolare (procedura W-SEC-008).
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
# Eventi di visita rettificabili (PER-027: orari effettivi e riapertura di una visita completata).
# VALORI PROVVISORI; la costante gemella e `storico.EVENTI_RETTIFICABILI` (un test le confronta).
EVENTI_RETTIFICABILI = ("visita.orari_effettivi", "visita.completata")


def upgrade() -> None:
    elenco = ", ".join(f"'{e}'" for e in EVENTI_RETTIFICABILI)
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
    # Modalita strict e senza `silent`: nessun errore soppresso, quindi nessun NULL che farebbe passare il
    # CHECK (before o after null); i valori interni si esaminano solo se before/after sono oggetti.
    op.execute(
        f"""
        ALTER TABLE {TABELLA} ADD CONSTRAINT operational_history_event_forma_piatta CHECK (
            jsonb_typeof(before_after_minimal) = 'object'
            AND NOT jsonb_path_exists(before_after_minimal,
                'strict $.* ? (@.type() != "object" && @.type() != "null")')
            AND NOT jsonb_path_exists(before_after_minimal,
                'strict $.* ? (@.type() == "object").* ? (@.type() != "string")')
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
        CREATE FUNCTION storico_operativo_rettifica_valida() RETURNS trigger LANGUAGE plpgsql
        SET search_path = public, pg_temp AS $$
        BEGIN
            -- l'originale non e a sua volta una rettifica (stessa azienda: FK composta)
            IF EXISTS (
                SELECT 1 FROM public.{TABELLA} o
                WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.corrects_event_id
                  AND o.corrects_event_id IS NOT NULL
            ) THEN
                RAISE EXCEPTION 'storico operativo: una rettifica non si rettifica'
                    USING ERRCODE = '23514', CONSTRAINT = 'storico_rettifica_di_rettifica';
            END IF;
            -- l'originale e di una visita e di un tipo rettificabile (elenco chiuso)
            IF NOT EXISTS (
                SELECT 1 FROM public.{TABELLA} o
                WHERE o.tenant_id = NEW.tenant_id AND o.id = NEW.corrects_event_id
                  AND o.aggregate_type = 'visita' AND o.event_type IN ({elenco})
            ) THEN
                RAISE EXCEPTION 'storico operativo: l''evento non e rettificabile'
                    USING ERRCODE = '23514', CONSTRAINT = 'storico_evento_non_rettificabile';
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
    # Fail closed (PER-064): nessuna riga dello storico viene riscritta. Con FORCE RLS anche il proprietario
    # vede solo l'azienda del contesto: si esamina ogni azienda (come 0013) senza togliere FORCE.
    # blocco della tabella prima del conteggio: nessuna rettifica puo arrivare fra il controllo e il DROP
    op.execute("LOCK TABLE public.operational_history_event IN SHARE ROW EXCLUSIVE MODE")
    op.execute(
        """
        DO $$
        DECLARE v_t uuid; v_n bigint; v_tot bigint := 0;
        BEGIN
            FOR v_t IN SELECT id FROM public.tenant LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                SELECT count(*) INTO v_n FROM public.operational_history_event
                    WHERE corrects_event_id IS NOT NULL;
                v_tot := v_tot + v_n;
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
            IF v_tot > 0 THEN
                RAISE EXCEPTION 'downgrade 0015 rifiutato: esistono % rettifiche nello storico operativo; '
                    'lo storico non si riscrive (PER-064). Nessuna modifica eseguita.', v_tot
                    USING ERRCODE = '55000';
            END IF;
        END
        $$
        """
    )
    for suffisso in ("no_update", "no_delete", "no_truncate"):
        op.execute(f"DROP TRIGGER {TABELLA}_{suffisso} ON {TABELLA}")
    op.execute(f"ALTER TABLE {TABELLA} DROP CONSTRAINT operational_history_event_rettifica_coerente")
    op.execute(f"DROP TRIGGER {TABELLA}_rettifica_valida ON {TABELLA}")
    op.execute("DROP FUNCTION storico_operativo_rettifica_valida()")
    op.execute(f"DROP INDEX {TABELLA}_una_rettifica")
    op.execute(f"ALTER TABLE {TABELLA} DROP CONSTRAINT operational_history_event_rettifica_fk")
    op.execute(f"ALTER TABLE {TABELLA} DROP COLUMN corrects_event_id")
    op.execute(f"ALTER TABLE {TABELLA} DROP CONSTRAINT operational_history_event_rettificabile_key")
    op.execute(f"ALTER TABLE {TABELLA} DROP CONSTRAINT operational_history_event_forma_piatta")
    op.execute("DROP FUNCTION storico_operativo_immutabile()")
