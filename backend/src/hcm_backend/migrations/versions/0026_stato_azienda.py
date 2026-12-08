"""Disattivazione e riattivazione di un'azienda dal gestore piattaforma (W-CFG-009; REQ-CFG-009, DEC-61).

HCM-02 REQ-CFG-009 e CA-CFG-009-01, HCM-04 SEC-POL-001 e SEC-POL-020, HCM-07 DAT-019 (RLS fail closed).

Registro `tenant` (piattaforma, non tenant-scoped):
- `access_revision` (bigint, parte da 1) e `status_changed_at`: li aggiorna SOLO il trigger
  `tenant_cambio_stato` (INVOKER, `search_path` fisso) quando `status` cambia: revisione + 1 e istante
  `now()` del database. Chi scrive lo stato (il GP, o un amministratore) non sceglie ne la revisione ne
  l'istante. La revisione e anche la versione per il controllo di concorrenza (`If-Match`).
- `session.tenant_access_revision`: la revisione dell'azienda al momento dell'emissione. Una sessione (e
  quindi ogni titolo offline, che dipende dalla sessione che lo ha emesso) vale solo se coincide con la
  revisione attuale dell'azienda: DOPO una riattivazione le sessioni e i titoli emessi prima restano
  invalidi (D7-i, DEC-61). Le sessioni esistenti partono da 1, come le aziende; le aziende gia disattivate
  (esclusa la segnaposto) partono da 2, cosi una loro riattivazione non fa rivivere nulla.

`tenant_status_event` (piattaforma, SOLA AGGIUNTA: trigger per chiunque): chi, quando, da quale a quale
stato, con un `reason_code` di un elenco chiuso (disattivazione e riattivazione hanno elenchi distinti,
provvisori fino al catalogo del titolare). Colonna `tenant_ref` (non `tenant_id`: la tabella non e
tenant-scoped, come `platform_audit_event`; nessuna policy e nessun accesso dei ruoli d'azienda). Revisione e
istante li riempie il trigger `tenant_status_event_riempi` dalla riga di `tenant` modificata NELLA STESSA
transazione (`xmin`, `status_changed_at = now()`, stato coerente): un evento senza il cambio di stato, o
con un altro stato, non si scrive. UNIQUE (tenant_ref, access_revision): un evento per ogni cambio.

Audit dell'azienda (D7-iii): il trigger `tenant_status_event_audit_azienda` (INVOKER, nessuna nuova
SECURITY DEFINER) scrive nel registro di sicurezza dell'azienda l'evento `actor_kind = 'piattaforma'`,
`platform.tenant_deactivated` o `platform.tenant_reactivated`, SENZA l'identita del GP (`actor_ref` NULL),
nella stessa transazione, impostando il contesto RLS SOLO dentro il trigger e ripristinandolo. Il codice
del GP non imposta alcun contesto per aziende esistenti (le guardie DEC-56 restano invariate). Il
`correlation_id` dell'evento d'azienda e l'id dell'evento di stato (generato dal database): nessun
legame con il testo della richiesta del GP ne con `platform_audit_event`. Per consentirlo,
`piattaforma_solo_azienda_nuova` ammette sulla sola `security_audit_event` SOLO l'INSERT annidato nel
trigger di audit (`pg_trigger_depth() >= 2`: l'INSERT diretto del GP e a profondita 1 e resta rifiutato
anche con codice coerente), nella forma esatta (tipo, oggetto, bersaglio = azienda, nessun account ne sede,
attore verificato, nessun motivo) e legato all'evento di stato del cambio nella stessa transazione, con
stato coerente col codice; ogni altra scrittura del GP su aziende esistenti resta rifiutata (42501).

Privilegi:
- `hcm_platform`: UPDATE della sola colonna `status` di `tenant` con una policy FOR UPDATE dedicata (come le
  due esistenti, senza FOR ALL, esclusa la segnaposto); SELECT e INSERT a colonne su `tenant_status_event`.
  Nessun UPDATE della revisione o dell'istante.
- `hcm_maintenance` e `hcm_retention`: SELECT (status, access_revision) su `tenant` (relay, riconciliazione e
  conservazione devono distinguere le aziende attive; la policy di elenco esiste gia). Nessuna lettura di
  `tenant_status_event` (REVOKE ALL: i privilegi predefiniti di 0005 darebbero DML al runtime).
- Il GP non cambia lo stato senza il suo evento: il trigger DEFERRED `tenant_cambio_stato_con_evento`
  rifiuta a fine transazione (23514) un cambio di `status` fatto da `hcm_platform` senza l'evento della
  stessa revisione.
- `hcm_runtime`: legge `tenant.status` e `access_revision` dal proprio record (SELECT di tabella e policy
  `tenant_proprio` gia presenti) e scrive `session.tenant_access_revision` (INSERT di tabella).

Rollback (fail closed): `downgrade` rifiuta (55000, nessuna modifica) se esiste anche un solo evento di stato
(e prova e non si cancella; ne' si cancella l'evento di sicurezza `piattaforma` dell'azienda, che la 0025 gia
protegge). Per le aziende rimaste disattivate (escluse la segnaposto) il downgrade REVOCA le sessioni ancora
aperte (`revoked_reason = 'admin'`): senza la revisione di accesso, una riattivazione a mano le farebbe
rivivere. Lo stato `disattivato` resta com'e. Poi toglie trigger, policy, privilegi, funzioni, tabella e
colonne e rimette la funzione di provisioning della 0025. Nessun passo manuale.

Revision ID: 0026
Revises: 0025
"""

# ruff: noqa: S608  (SQL composto solo da costanti del modulo, mai da input)
from __future__ import annotations

from alembic import op

revision = "0026"
down_revision = "0025"
branch_labels = None
depends_on = None

GP = "hcm_platform"
SEGNAPOSTO = "00000000-0000-0000-0000-00000000fa11"
# Elenchi chiusi e provvisori dei motivi (da confermare col titolare). Distinti per direzione.
MOTIVI_DISATTIVAZIONE = (
    "richiesta_cliente",
    "fine_rapporto",
    "sospetta_compromissione",
    "inadempimento_contrattuale",
    "altro_motivo_documentato",
)
MOTIVI_RIATTIVAZIONE = (
    "richiesta_cliente",
    "rapporto_ripreso",
    "compromissione_risolta",
    "disattivazione_errata",
)
INSERT_EVENTO_STATO = "tenant_ref, from_status, to_status, reason_code, actor_ref, correlation_id"


def _elenco(valori: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in valori)


def _corpo_provisioning(con_stato: bool) -> str:
    """Corpo di `piattaforma_solo_azienda_nuova`: quello della 0025 (`con_stato` falso) o esteso con l'unica
    eccezione di W-CFG-009 sulla sola `security_audit_event`."""
    rifiuto = """
                    RAISE EXCEPTION
                        'piattaforma: scrittura ammessa solo nella transazione che crea l''azienda'
                        USING ERRCODE = '42501';"""
    eccezione = (
        f"""
                IF TG_TABLE_NAME <> 'security_audit_event' THEN{rifiuto}
                -- ELSIF: i campi dell'evento di sicurezza ci sono solo su `security_audit_event` (valutati
                -- solo se ci si arriva). Solo l'INSERT del trigger di audit (annidato: profondita >= 2, mai
                -- l'INSERT diretto del GP, che e a profondita 1), nella forma esatta e legato all'evento di
                -- stato del cambio (suo id come correlation_id): un evento per cambio, mai altro.
                ELSIF pg_trigger_depth() < 2
                  OR NEW.actor_kind <> 'piattaforma' OR NEW.actor_ref IS NOT NULL
                  OR NEW.attore_verificato IS NOT TRUE OR NEW.outcome <> 'consentito'
                  OR NEW.reason_code IS NOT NULL OR NEW.client_kind IS NOT NULL
                  OR NEW.object_code IS DISTINCT FROM 'piattaforma.stato'
                  OR NEW.target_type IS DISTINCT FROM 'tenant'
                  OR NEW.target_ref IS DISTINCT FROM NEW.tenant_id
                  OR NEW.subject_account_ref IS NOT NULL OR NEW.scope_site_id IS NOT NULL
                  OR NOT EXISTS (
                    SELECT 1 FROM public.tenant t
                    JOIN public.tenant_status_event e
                      ON e.tenant_ref = t.id AND e.access_revision = t.access_revision
                     AND e.to_status = t.status AND e.id::text = NEW.correlation_id
                    WHERE t.id = NEW.tenant_id AND t.xmin = pg_current_xact_id()::xid
                      AND t.status_changed_at = now()
                      AND ((NEW.action_code = 'platform.tenant_deactivated' AND t.status = 'disattivato')
                        OR (NEW.action_code = 'platform.tenant_reactivated' AND t.status = 'attivo'))
                ) THEN{rifiuto}
                END IF;"""
        if con_stato
        else rifiuto
    )
    return f"""
        BEGIN
            -- Due IF annidati: la sotto-interrogazione di `tenant` si pianifica (e controlla i privilegi)
            -- solo per `hcm_platform`; gli altri ruoli, con colonne di `tenant`, non la toccano.
            IF current_user = '{GP}' THEN
                IF NOT EXISTS (
                    SELECT 1 FROM public.tenant t
                    WHERE t.id = NEW.tenant_id AND t.xmin = pg_current_xact_id()::xid
                      AND t.creato_il = now()
                ) THEN{eccezione}
                END IF;
                IF TG_TABLE_NAME = 'credential' THEN  -- annidato: NEW ha il campo solo su quella tabella
                    IF left(NEW.password_hash, 10) <> '$argon2id$' OR NEW.must_change IS NOT TRUE THEN
                        RAISE EXCEPTION 'piattaforma: credenziale iniziale fuori forma'
                            USING ERRCODE = '22023';
                    END IF;
                END IF;
            END IF;
            RETURN NEW;
        END
        """


def upgrade() -> None:
    # Il ruolo e le sue garanzie (nessun attributo speciale, nessun ruolo di gruppo) le ha verificate la 0025;
    # qui si rifiuta solo se la 0025 non lo ha lasciato com'era.
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.roleid
                       WHERE r.rolname = '{GP}') OR EXISTS (
                       SELECT 1 FROM pg_auth_members m JOIN pg_roles r ON r.oid = m.member
                       WHERE r.rolname = '{GP}') THEN
                RAISE EXCEPTION 'migrazione 0026: {GP} con ruoli di gruppo o membri';
            END IF;
        END
        $$
        """
    )

    op.execute("ALTER TABLE tenant ADD COLUMN access_revision bigint NOT NULL DEFAULT 1")
    op.execute(
        "ALTER TABLE tenant ADD CONSTRAINT tenant_access_revision_positiva CHECK (access_revision >= 1)"
    )
    op.execute("ALTER TABLE tenant ADD COLUMN status_changed_at timestamptz NOT NULL DEFAULT now()")
    op.execute("UPDATE tenant SET status_changed_at = creato_il")
    # Le aziende gia disattivate (non la segnaposto) non fanno rivivere le sessioni alla riattivazione.
    op.execute(
        f"UPDATE tenant SET access_revision = 2 WHERE status = 'disattivato' AND id <> '{SEGNAPOSTO}'::uuid"
    )
    op.execute(
        """
        CREATE FUNCTION tenant_cambio_stato() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            NEW.access_revision := OLD.access_revision + 1;
            NEW.status_changed_at := now();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER tenant_cambio_stato BEFORE UPDATE ON tenant FOR EACH ROW "
        "WHEN (OLD.status IS DISTINCT FROM NEW.status) EXECUTE FUNCTION tenant_cambio_stato()"
    )
    # Il GP non cambia lo stato senza il suo evento: a fine transazione (DEFERRED) un cambio di `status` fatto
    # da `hcm_platform` deve avere l'evento con la stessa revisione. Un amministratore del database (migrator)
    # non e vincolato (limite noto: il DBA con DDL puo disattivare anche i trigger).
    op.execute(
        f"""
        CREATE FUNCTION tenant_stato_richiede_evento() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        BEGIN
            IF session_user = '{GP}' AND NOT EXISTS (
                SELECT 1 FROM public.tenant_status_event e
                WHERE e.tenant_ref = NEW.id AND e.access_revision = NEW.access_revision
            ) THEN
                RAISE EXCEPTION 'tenant: il cambio di stato richiede il suo evento di stato'
                    USING ERRCODE = '23514';
            END IF;
            RETURN NULL;
        END
        $$
        """
    )
    op.execute("ALTER TABLE session ADD COLUMN tenant_access_revision bigint NOT NULL DEFAULT 1")
    op.execute(
        "ALTER TABLE session ADD CONSTRAINT session_tenant_access_revision_positiva "
        "CHECK (tenant_access_revision >= 1)"
    )

    op.execute(
        f"""
        CREATE TABLE tenant_status_event (
            id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
            tenant_ref uuid NOT NULL REFERENCES tenant (id),
            access_revision bigint NOT NULL CHECK (access_revision >= 2),
            from_status text NOT NULL CHECK (from_status IN ('attivo', 'disattivato')),
            to_status text NOT NULL CHECK (to_status IN ('attivo', 'disattivato')),
            reason_code text NOT NULL,
            actor_ref uuid NOT NULL REFERENCES platform_identity (id),
            occurred_at timestamptz NOT NULL DEFAULT now(),
            correlation_id text NOT NULL CHECK (correlation_id ~ '^[A-Za-z0-9-]{{8,64}}$'),
            CONSTRAINT tenant_status_event_cambio CHECK (from_status <> to_status),
            CONSTRAINT tenant_status_event_motivo CHECK (
                (to_status = 'disattivato' AND reason_code IN ({_elenco(MOTIVI_DISATTIVAZIONE)}))
                OR (to_status = 'attivo' AND reason_code IN ({_elenco(MOTIVI_RIATTIVAZIONE)}))
            ),
            CONSTRAINT tenant_status_event_revisione_key UNIQUE (tenant_ref, access_revision)
        )
        """
    )
    op.execute("CREATE INDEX tenant_status_event_tenant_idx ON tenant_status_event (tenant_ref, occurred_at)")
    op.execute(
        """
        CREATE FUNCTION tenant_status_event_riempi() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_rev bigint;
        BEGIN
            SELECT t.access_revision INTO v_rev FROM public.tenant t
            WHERE t.id = NEW.tenant_ref AND t.xmin = pg_current_xact_id()::xid
              AND t.status_changed_at = now() AND t.status = NEW.to_status;
            IF v_rev IS NULL THEN
                RAISE EXCEPTION 'tenant_status_event: solo con il cambio di stato della stessa transazione'
                    USING ERRCODE = '23514';
            END IF;
            NEW.access_revision := v_rev;
            NEW.occurred_at := now();
            RETURN NEW;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER tenant_status_event_riempi BEFORE INSERT ON tenant_status_event "
        "FOR EACH ROW EXECUTE FUNCTION tenant_status_event_riempi()"
    )
    op.execute(
        """
        CREATE FUNCTION tenant_status_event_audit_azienda() RETURNS trigger LANGUAGE plpgsql
        SET search_path = pg_catalog, pg_temp AS $$
        DECLARE v_prec text := current_setting('hcm.tenant_id', true);
        BEGIN
            PERFORM set_config('hcm.tenant_id', NEW.tenant_ref::text, true);
            INSERT INTO public.security_audit_event
                (tenant_id, actor_kind, attore_verificato, action_code, outcome, object_code, target_type,
                 target_ref, correlation_id)
            VALUES (NEW.tenant_ref, 'piattaforma', true,
                    CASE NEW.to_status WHEN 'disattivato' THEN 'platform.tenant_deactivated'
                                       ELSE 'platform.tenant_reactivated' END,
                    'consentito', 'piattaforma.stato', 'tenant', NEW.tenant_ref, NEW.id::text);
            PERFORM set_config('hcm.tenant_id', COALESCE(v_prec, ''), true);
            RETURN NULL;
        END
        $$
        """
    )
    op.execute(
        "CREATE TRIGGER tenant_status_event_audit_azienda AFTER INSERT ON tenant_status_event "
        "FOR EACH ROW EXECUTE FUNCTION tenant_status_event_audit_azienda()"
    )
    op.execute(
        "CREATE TRIGGER tenant_status_event_no_change BEFORE UPDATE OR DELETE ON tenant_status_event "
        "FOR EACH ROW EXECUTE FUNCTION platform_audit_immutabile()"
    )
    op.execute(
        "CREATE TRIGGER tenant_status_event_no_truncate BEFORE TRUNCATE ON tenant_status_event "
        "FOR EACH STATEMENT EXECUTE FUNCTION platform_audit_immutabile()"
    )
    for ruolo in ("hcm_runtime", "hcm_maintenance", "hcm_retention"):
        op.execute(f"REVOKE ALL ON tenant_status_event FROM {ruolo}")

    op.execute(
        "CREATE CONSTRAINT TRIGGER tenant_cambio_stato_con_evento AFTER UPDATE OF status ON tenant "
        "DEFERRABLE INITIALLY DEFERRED FOR EACH ROW WHEN (OLD.status IS DISTINCT FROM NEW.status) "
        "EXECUTE FUNCTION tenant_stato_richiede_evento()"
    )

    # Funzione di provisioning della 0025, con l'unica eccezione sulla `security_audit_event`.
    op.execute(
        "CREATE OR REPLACE FUNCTION piattaforma_solo_azienda_nuova() RETURNS trigger LANGUAGE plpgsql "
        f"SET search_path = pg_catalog, pg_temp AS $$ {_corpo_provisioning(True)} $$"
    )

    # Privilegi del GP: lo stato (solo quello) e il registro degli eventi.
    op.execute(f"GRANT UPDATE (status) ON tenant TO {GP}")
    op.execute(
        f"CREATE POLICY tenant_piattaforma_aggiornamento ON tenant FOR UPDATE TO {GP} "
        f"USING (id <> '{SEGNAPOSTO}'::uuid) WITH CHECK (id <> '{SEGNAPOSTO}'::uuid)"
    )
    op.execute(f"GRANT SELECT, INSERT ({INSERT_EVENTO_STATO}) ON tenant_status_event TO {GP}")
    # Relay, riconciliazione e conservazione distinguono le aziende attive.
    op.execute("GRANT SELECT (status, access_revision) ON tenant TO hcm_maintenance, hcm_retention")


def downgrade() -> None:
    op.execute(
        f"""
        DO $$
        DECLARE v_n bigint; v_t uuid;
        BEGIN
            SELECT count(*) INTO v_n FROM public.tenant_status_event;
            IF v_n > 0 THEN
                RAISE EXCEPTION 'downgrade 0026 rifiutato: esistono % eventi di stato; sono prova e non si '
                    'cancellano. Nessuna modifica eseguita.', v_n USING ERRCODE = '55000';
            END IF;
            -- Aziende rimaste disattivate: senza la revisione di accesso le vecchie sessioni rivivrebbero
            -- a una riattivazione manuale. Si revocano ora (contesto RLS impostato per ciascuna).
            FOR v_t IN SELECT id FROM public.tenant
                       WHERE status = 'disattivato' AND id <> '{SEGNAPOSTO}'::uuid LOOP
                PERFORM set_config('hcm.tenant_id', v_t::text, true);
                UPDATE public.session SET revoked_at = now(), revoked_reason = 'admin'
                WHERE revoked_at IS NULL;
            END LOOP;
            PERFORM set_config('hcm.tenant_id', '', true);
        END
        $$
        """
    )
    op.execute("REVOKE SELECT (status, access_revision) ON tenant FROM hcm_maintenance, hcm_retention")
    op.execute("DROP POLICY tenant_piattaforma_aggiornamento ON tenant")
    op.execute(f"REVOKE UPDATE (status) ON tenant FROM {GP}")
    op.execute(f"REVOKE ALL ON tenant_status_event FROM {GP}")
    op.execute(
        "CREATE OR REPLACE FUNCTION piattaforma_solo_azienda_nuova() RETURNS trigger LANGUAGE plpgsql "
        f"SET search_path = pg_catalog, pg_temp AS $$ {_corpo_provisioning(False)} $$"
    )
    op.execute("DROP TABLE tenant_status_event")  # elimina anche i trigger della tabella
    op.execute("DROP FUNCTION tenant_status_event_audit_azienda()")
    op.execute("DROP FUNCTION tenant_status_event_riempi()")
    op.execute("ALTER TABLE session DROP COLUMN tenant_access_revision")
    op.execute("DROP TRIGGER tenant_cambio_stato_con_evento ON tenant")
    op.execute("DROP FUNCTION tenant_stato_richiede_evento()")
    op.execute("DROP TRIGGER tenant_cambio_stato ON tenant")
    op.execute("DROP FUNCTION tenant_cambio_stato()")
    op.execute("ALTER TABLE tenant DROP COLUMN status_changed_at")
    op.execute("ALTER TABLE tenant DROP COLUMN access_revision")
