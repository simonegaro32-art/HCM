"""Migrazione 0021: regole e blocchi di conservazione e ruolo `hcm_retention` (W-SEC-008; DEC-48/49).

Ruoli reali: proprietario (migrator), applicativo (non proprietario, RLS), manutenzione e conservazione.
Dati sintetici, regole FINTE (TBD-13). Ogni prova negativa ha il suo controllo positivo. Il test di
downgrade e risalita e l'ultimo del modulo: lascia il database alla testa.
"""

# ruff: noqa: S608 (nomi di tabella costanti del test, nessun input)
from __future__ import annotations

import uuid
from collections.abc import Iterator

import psycopg
import pytest

from hcm_backend import migrate
from tests import conservazione_ambiente as amb
from tests.account_ambiente import azienda_nuova, inserisci, svuota_rettifiche_di_prova
from tests.test_migrazione_0017 import come
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
IMMUTABILI = ("operational_history_event", "security_audit_event", "security_alert")
NUOVE = ("retention_rule_revision", "legal_hold")
TUTTI = ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER")
# Privilegi di tabella (non di colonna) di hcm_retention: solo quanto serve alla conservazione.
PRIVILEGI_RETENTION = {
    "operational_history_event": {"SELECT", "DELETE"},
    "security_alert": {"SELECT", "DELETE"},
    "security_audit_event": {"SELECT", "DELETE"},
    "retention_rule_revision": {"SELECT"},
    "legal_hold": {"SELECT"},
    # 0023 (W-HIS-002, DEC-48/DEC-50, approvato dal titolare il 2026-12-07): passo asincrono
    # dell'anonimizzazione, ammesso dai trigger solo su account anonimizzati; letture solo a colonne.
    "credential": {"DELETE"},
    "totp_credential": {"DELETE"},
    "auth_challenge": {"DELETE"},
}


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    amb.svuota_conservazione_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


# --- Ruolo hcm_retention ----------------------------------------------------------------------------


def test_hcm_retention_non_ha_bypassrls_ne_ddl_ne_proprieta(schema: str, retention_dsn: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT rolsuper, rolbypassrls, rolcreatedb, rolcreaterole, rolreplication, rolcanlogin "
            "FROM pg_roles WHERE rolname = 'hcm_retention'"
        ).fetchone() == (False, False, False, False, False, True)
        assert c.execute(
            "SELECT count(*) FROM pg_class WHERE relowner = 'hcm_retention'::regrole"
        ).fetchone() == (0,)
        assert c.execute("SELECT has_schema_privilege('hcm_retention', 'public', 'CREATE')").fetchone() == (
            False,
        )
        assert c.execute(
            "SELECT has_database_privilege('hcm_retention', current_database(), 'CREATE')"
        ).fetchone() == (False,)
        # nessuna appartenenza a gruppi (nemmeno runtime o manutenzione): privilegi solo propri
        assert c.execute(
            "SELECT count(*) FROM pg_auth_members WHERE member = 'hcm_retention'::regrole"
        ).fetchone() == (0,)
        # e nessuno e membro DI hcm_retention (nessuno eredita i suoi privilegi)
        assert c.execute(
            "SELECT count(*) FROM pg_auth_members WHERE roleid = 'hcm_retention'::regrole"
        ).fetchone() == (0,)
        # nessuna funzione SECURITY DEFINER di questo pacchetto e nessuna eseguibile da hcm_retention (le
        # funzioni DEFINER di 0009 restano, ma con EXECUTE revocato a chi non e il runtime di autenticazione)
        assert c.execute(
            "SELECT count(*) FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace "
            "WHERE n.nspname = 'public' AND p.prosecdef "
            "AND (p.proname LIKE 'retention\\_%' OR p.proname LIKE 'legal\\_hold%' "
            "OR has_function_privilege('hcm_retention', p.oid, 'EXECUTE'))"
        ).fetchone() == (0,)
    with psycopg.connect(retention_dsn) as c:
        assert c.execute("SELECT current_user").fetchone() == ("hcm_retention",)


def test_privilegi_di_hcm_retention_sono_i_minimi(schema: str) -> None:
    with come(schema) as c:
        tutte = [r[0] for r in c.execute("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")]
        for tabella in tutte:
            concessi = {
                p
                for p in TUTTI
                if c.execute("SELECT has_table_privilege('hcm_retention', %s, %s)", (tabella, p)).fetchone()
                == (True,)
            }
            assert concessi == PRIVILEGI_RETENTION.get(tabella, set()), tabella
        # a colonne: solo l'anonimizzazione aggiorna e solo l'evento di audit si inserisce
        aggiornabili = {
            (r[0], r[1])
            for r in c.execute(
                "SELECT cl.relname, a.attname FROM pg_attribute a JOIN pg_class cl ON cl.oid = a.attrelid "
                "JOIN pg_namespace n ON n.oid = cl.relnamespace AND n.nspname = 'public' "
                "WHERE a.attnum > 0 AND NOT a.attisdropped AND cl.relkind = 'r' "
                "AND has_column_privilege('hcm_retention', cl.oid, a.attnum, 'UPDATE')"
            )
        }
        assert aggiornabili == {
            ("security_audit_event", col)
            for col in (
                "actor_kind",
                "actor_ref",
                "target_ref",
                "subject_account_ref",
                "scope_site_id",
                "correlation_id",
            )
        } | {
            # 0023 (W-HIS-002): azzeramento di email e nota nel passo asincrono, solo su account anonimizzati
            ("account", "verified_email"),
            ("account", "email_verified_at"),
            ("account_status_event", "reason_note"),
        }
        assert c.execute(
            "SELECT has_column_privilege('hcm_retention', 'tenant', 'id', 'SELECT')"
        ).fetchone() == (True,)
        # W-CFG-009 (0026): `status` e `access_revision` sono leggibili (la conservazione prosegue anche per
        # le aziende disattivate e deve distinguerle); nessun'altra colonna del registro.
        for colonna in ("status", "access_revision"):
            assert c.execute(
                "SELECT has_column_privilege('hcm_retention', 'tenant', %s, 'SELECT')", (colonna,)
            ).fetchone() == (True,)
        for colonna in ("code", "name", "creato_il", "status_changed_at"):
            assert c.execute(
                "SELECT has_column_privilege('hcm_retention', 'tenant', %s, 'SELECT')", (colonna,)
            ).fetchone() == (False,)
        assert c.execute(
            "SELECT has_column_privilege('hcm_retention', 'operational_history_event', 'id', 'INSERT')"
        ).fetchone() == (False,)


def test_il_runtime_non_ottiene_i_privilegi_della_conservazione(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    s = amb.storico(schema, a.id, a.s1, d, amb.SCADUTO)
    e = amb.audit(schema, a.id, amb.SCADUTO, attore=d)
    for tabella in IMMUTABILI:
        for priv in ("DELETE", "TRUNCATE", "UPDATE"):
            assert not _ha(schema, "hcm_runtime", tabella, priv) or (tabella, priv) == (
                "security_alert",
                "UPDATE",
            )
    # negativo con il ruolo applicativo reale
    for sql, args in (
        ("DELETE FROM operational_history_event WHERE id = %s", (s,)),
        ("DELETE FROM security_audit_event WHERE id = %s", (e,)),
        ("DELETE FROM security_alert", ()),
        ("UPDATE security_audit_event SET actor_ref = NULL WHERE id = %s", (e,)),
        ("TRUNCATE operational_history_event", ()),
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql, args)
    assert amb.esistono(app_dsn, a.id, "operational_history_event", [s]) == {s}, "controllo positivo: esiste"


def _ha(dsn: str, ruolo: str, tabella: str, privilegio: str) -> bool:
    with come(dsn) as c:
        r = c.execute("SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, privilegio)).fetchone()
    return bool(r and r[0])


# --- Trigger di immutabilita: l'eccezione e solo per hcm_retention e solo nella forma ammessa ------------


def test_per_tutti_gli_altri_resta_immutabile_proprietario_compreso(
    schema: str, app_dsn: str, maint_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    s = amb.storico(schema, a.id, a.s1, d, amb.SCADUTO)
    e = amb.audit(schema, a.id, amb.SCADUTO, attore=d)
    al = amb.avviso(schema, a.id, e, d, risolto=True)
    for sql, args in (
        ("DELETE FROM operational_history_event WHERE id = %s", (s,)),
        ("DELETE FROM security_audit_event WHERE id = %s", (e,)),
        ("DELETE FROM security_alert WHERE id = %s", (al,)),
        ("UPDATE security_audit_event SET actor_ref = NULL, actor_kind = 'anonimo' WHERE id = %s", (e,)),
        ("TRUNCATE operational_history_event", ()),
        ("TRUNCATE security_alert", ()),
    ):
        with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql, args)
    for dsn in (app_dsn, maint_dsn):
        with come(dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("DELETE FROM operational_history_event WHERE id = %s", (s,))
    assert amb.esistono(schema, a.id, "operational_history_event", [s]) == {s}


def test_hcm_retention_cancella_solo_nella_forma_ammessa(
    schema: str, retention_dsn: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    s = amb.storico(schema, a.id, a.s1, d, amb.SCADUTO)
    e_risolto = amb.audit(schema, a.id, amb.SCADUTO)
    risolto = amb.avviso(schema, a.id, e_risolto, d, risolto=True)
    e_aperto = amb.audit(schema, a.id, amb.SCADUTO)
    aperto = amb.avviso(schema, a.id, e_aperto, d)
    with come(retention_dsn, a.id) as c:
        # negativi: un avviso aperto non si cancella mai; TRUNCATE e UPDATE dello storico non esistono
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute("DELETE FROM security_alert WHERE id = %s", (aperto,))
    for sql in ("TRUNCATE operational_history_event", "TRUNCATE security_audit_event"):
        with come(retention_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
    with come(retention_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("UPDATE operational_history_event SET event_type = 'visita.altro' WHERE id = %s", (s,))
    with come(retention_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("UPDATE security_alert SET occurrences = occurrences + 1 WHERE id = %s", (aperto,))
    # positivi: avviso risolto, evento, evento dello storico
    with come(retention_dsn, a.id) as c:
        assert c.execute("DELETE FROM security_alert WHERE id = %s", (risolto,)).rowcount == 1
        assert c.execute("DELETE FROM security_audit_event WHERE id = %s", (e_risolto,)).rowcount == 1
        assert c.execute("DELETE FROM operational_history_event WHERE id = %s", (s,)).rowcount == 1
    assert amb.esistono(app_dsn, a.id, "security_alert", [risolto, aperto]) == {aperto}


def test_una_rettifica_da_sola_non_si_cancella_con_il_suo_originale_si(
    schema: str, retention_dsn: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    o = amb.storico(schema, a.id, a.s1, d, amb.SCADUTO)
    r = amb.storico(schema, a.id, a.s1, d, amb.SCADUTO, corregge=o)
    with come(retention_dsn, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute("DELETE FROM operational_history_event WHERE id = %s", (r,))  # la rettifica da sola
    assert amb.esistono(app_dsn, a.id, "operational_history_event", [o, r]) == {o, r}
    with come(retention_dsn, a.id) as c:  # positivo: insieme al suo originale, in una sola istruzione
        assert c.execute("DELETE FROM operational_history_event WHERE id IN (%s, %s)", (o, r)).rowcount == 2
    assert amb.esistono(app_dsn, a.id, "operational_history_event", [o, r]) == set()


def test_righe_coperte_da_un_blocco_attivo_non_si_cancellano_nel_database(
    schema: str, retention_dsn: str, app_dsn: str
) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    db = inserisci(schema, b, "direzione", [b.s1])
    agg = uuid.uuid4()
    s = amb.storico(schema, a.id, a.s1, d, amb.SCADUTO, aggregato=agg)
    libero = amb.storico(schema, a.id, a.s1, d, amb.SCADUTO)
    e = amb.audit(schema, a.id, amb.SCADUTO, attore=d, bersaglio=d)
    hold_s = amb.blocco(schema, a.id, "storico_operativo", agg, d)
    hold_e = amb.blocco(schema, a.id, "audit_sicurezza", d, d)
    amb.blocco(schema, b.id, "storico_operativo", agg, db)  # blocco di un'altra azienda: non conta per A
    for sql, args in (
        ("DELETE FROM operational_history_event WHERE id = %s", (s,)),
        ("DELETE FROM security_audit_event WHERE id = %s", (e,)),
    ):
        with come(retention_dsn, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql, args)
    assert amb.esistono(app_dsn, a.id, "operational_history_event", [s]) == {s}
    assert amb.esistono(app_dsn, a.id, "security_audit_event", [e]) == {e}
    with come(retention_dsn, a.id) as c:  # positivo: senza blocco sull'aggregato si cancella
        assert c.execute("DELETE FROM operational_history_event WHERE id = %s", (libero,)).rowcount == 1
    amb.revoca_blocco(schema, a.id, hold_s, d)
    amb.revoca_blocco(schema, a.id, hold_e, d)
    with come(retention_dsn, a.id) as c:  # positivo: blocchi revocati
        assert c.execute("DELETE FROM operational_history_event WHERE id = %s", (s,)).rowcount == 1
        assert c.execute("DELETE FROM security_audit_event WHERE id = %s", (e,)).rowcount == 1


def test_l_aggiornamento_dell_evento_ammette_solo_l_anonimizzazione(
    schema: str, retention_dsn: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    e = amb.audit(schema, a.id, amb.SCADUTO, attore=d, bersaglio=d)
    sbagliati = (
        # incompleto
        "UPDATE security_audit_event SET actor_ref = NULL, actor_kind = 'anonimo' WHERE id = %s",
        "UPDATE security_audit_event SET actor_ref = NULL, actor_kind = 'anonimo', target_ref = NULL, "
        "subject_account_ref = NULL, scope_site_id = NULL, correlation_id = 'altro-valore-1' WHERE id = %s",
        "UPDATE security_audit_event SET actor_ref = gen_random_uuid() WHERE id = %s",  # nuovo riferimento
        "UPDATE security_audit_event SET actor_kind = 'sistema', actor_ref = NULL, target_ref = NULL, "
        "subject_account_ref = NULL, scope_site_id = NULL, correlation_id = 'anonimizzato' WHERE id = %s",
    )
    for sql in sbagliati:
        with come(retention_dsn, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql, (e,))
    for colonna in ("action_code", "outcome", "occurred_at", "object_code", "tenant_id"):
        with come(retention_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(f"UPDATE security_audit_event SET {colonna} = {colonna} WHERE id = %s", (e,))
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT actor_ref FROM security_audit_event WHERE id = %s", (e,)).fetchone() == (d,)
    with come(retention_dsn, a.id) as c:  # positivo: la forma ammessa
        assert (
            c.execute(
                "UPDATE security_audit_event SET actor_kind = 'anonimo', actor_ref = NULL, "
                "target_ref = NULL, subject_account_ref = NULL, scope_site_id = NULL, "
                "correlation_id = 'anonimizzato' WHERE id = %s",
                (e,),
            ).rowcount
            == 1
        )
    with come(app_dsn, a.id) as c:
        assert c.execute(
            "SELECT actor_ref, target_ref, subject_account_ref FROM security_audit_event WHERE id = %s", (e,)
        ).fetchone() == (None, None, None)


# --- Regole: append-only, elenco chiuso, solo finte, nessuna scrittura dal runtime ------------------------


def test_regole_il_runtime_non_scrive_e_il_proprietario_si(
    schema: str, app_dsn: str, retention_dsn: str
) -> None:
    a = azienda_nuova(schema)
    ins = (
        "INSERT INTO retention_rule_revision (tenant_id, category, basis_ref, trigger_kind, action, "
        "duration_days, effective_from, version, sintetica) "
        "VALUES (%s, 'storico_operativo', 'finta:prova', 'creazione_record', 'cancella', 30, now(), 1, true)"
    )
    for dsn in (app_dsn, retention_dsn):
        with come(dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(ins, (a.id,))
    with come(schema, a.id) as c:  # positivo: il provisioning (proprietario)
        c.execute(ins, (a.id,))
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT count(*) FROM retention_rule_revision").fetchone() == (1,)
    for sql in (
        "UPDATE retention_rule_revision SET duration_days = 1",
        "DELETE FROM retention_rule_revision",
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
    for sql in (
        "UPDATE retention_rule_revision SET duration_days = 1",
        "DELETE FROM retention_rule_revision",
        "TRUNCATE retention_rule_revision",
    ):  # append-only anche per il proprietario
        with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql)


@pytest.mark.parametrize(
    ("campo", "valore"),
    [
        ("category", "'chat'"),  # fuori dall'elenco chiuso
        ("basis_ref", "'Testo libero con spazi'"),
        ("basis_ref", "'norma:reale-1'"),  # non dichiarata finta
        ("trigger_kind", "'a_piacere'"),
        ("action", "'archivia'"),
        ("duration_days", "0"),
        ("duration_days", "100000"),
        ("version", "0"),
        ("sintetica", "false"),  # nessuna regola reale in M03
    ],
)
def test_regole_vincoli_di_forma(schema: str, campo: str, valore: str) -> None:
    a = azienda_nuova(schema)
    base = {
        "category": "'storico_operativo'",
        "basis_ref": "'finta:prova'",
        "trigger_kind": "'creazione_record'",
        "action": "'cancella'",
        "duration_days": "30",
        "version": "1",
        "sintetica": "true",
    }

    def inserisci_regola(c: psycopg.Connection, **mod: str) -> None:
        v = base | mod
        c.execute(
            "INSERT INTO retention_rule_revision (tenant_id, category, basis_ref, trigger_kind, action, "
            "duration_days, effective_from, version, sintetica) "
            f"VALUES (%s, {v['category']}, {v['basis_ref']}, {v['trigger_kind']}, {v['action']}, "
            f"{v['duration_days']}, now(), {v['version']}, {v['sintetica']})",
            (a.id,),
        )

    with come(schema, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        inserisci_regola(c, **{campo: valore})
    with come(schema, a.id) as c:  # controllo positivo: la base e valida
        inserisci_regola(c)


def test_regole_lo_storico_non_si_anonimizza_e_la_versione_e_unica(schema: str) -> None:
    a = azienda_nuova(schema)
    with pytest.raises(psycopg.errors.CheckViolation):
        amb.regola(schema, a.id, "storico_operativo", "anonimizza")
    amb.regola(schema, a.id, "audit_sicurezza", "anonimizza")
    with pytest.raises(psycopg.errors.UniqueViolation):
        amb.regola(schema, a.id, "audit_sicurezza", "cancella")
    amb.regola(schema, a.id, "audit_sicurezza", "cancella", versione=2)  # una revisione nuova si aggiunge


@pytest.mark.parametrize("tabella", NUOVE)
def test_rls_forzata_e_isolamento_fra_aziende(
    schema: str, app_dsn: str, retention_dsn: str, tabella: str
) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (tabella,)
        ).fetchone() == (True, True)
        policy = c.execute(
            "SELECT polcmd, pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) "
            "FROM pg_policy WHERE polrelid = %s::regclass",
            (tabella,),
        ).fetchall()
        assert len(policy) == 1 and policy[0][0] == "*"
        assert all("tenant_id" in e and "hcm.tenant_id" in e for e in policy[0][1:])
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da = inserisci(schema, a, "direzione", [a.s1])
    db = inserisci(schema, b, "direzione", [b.s1])
    amb.regola(schema, a.id, "storico_operativo")
    amb.blocco(schema, a.id, "storico_operativo", uuid.uuid4(), da)
    for dsn in (app_dsn, retention_dsn):
        with come(dsn, a.id) as c:
            assert c.execute(f"SELECT count(*) FROM {tabella} WHERE tenant_id = %s", (a.id,)).fetchone() == (
                1,
            )
        with come(dsn, b.id) as c:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,), "B non vede le righe di A"
        with come(dsn) as c:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,), (
                "senza contesto: fail closed"
            )
    # WITH CHECK: nel contesto di B non si scrive per A (RLS), nemmeno il proprietario; per il blocco
    # il trigger (che non vede la Direzione di A nel contesto di B) rifiuta anche prima
    with (
        come(schema, b.id) as c,
        pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation)),
    ):
        if tabella == "legal_hold":
            c.execute(
                "INSERT INTO legal_hold (tenant_id, category, aggregate_ref, basis_ref, authorized_by) "
                "VALUES (%s, 'storico_operativo', gen_random_uuid(), 'finta:x', %s)",
                (a.id, da),
            )
        else:
            c.execute(
                "INSERT INTO retention_rule_revision (tenant_id, category, basis_ref, trigger_kind, action, "
                "duration_days, effective_from, version, sintetica) "
                "VALUES (%s, 'audit_sicurezza', 'finta:x', 'creazione_record', 'cancella', 5, now(), "
                "9, true)",
                (a.id,),
            )
    assert db


# --- Legal hold: solo Direzione (DEC-49), nessuna scrittura dal runtime, immutabile salvo la revoca -------


def test_blocco_lo_impone_e_lo_toglie_solo_la_direzione(
    schema: str, app_dsn: str, retention_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    amm = inserisci(schema, a, "amministrativo", [a.s1])
    op = inserisci(schema, a, "operatore", [a.s1])
    for non_dir in (amm, op):
        with pytest.raises(psycopg.errors.CheckViolation, match="Direzione"):
            amb.blocco(schema, a.id, "storico_operativo", uuid.uuid4(), non_dir)
    hold = amb.blocco(schema, a.id, "storico_operativo", uuid.uuid4(), d)  # positivo
    for non_dir in (amm, op):
        with pytest.raises(psycopg.errors.CheckViolation, match="Direzione"):
            amb.revoca_blocco(schema, a.id, hold, non_dir)
    amb.revoca_blocco(schema, a.id, hold, d)
    with come(schema, a.id) as c:
        assert c.execute("SELECT lifted_by FROM legal_hold WHERE id = %s", (hold,)).fetchone() == (d,)
    # la conservazione non scrive blocchi; il runtime solo con i privilegi di colonna di 0022 (W-HIS-003,
    # provati in test_migrazione_0022): qui resta negato quanto non e delle rotte (DELETE)
    with come(retention_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO legal_hold (tenant_id, category, aggregate_ref, basis_ref, authorized_by) "
            "VALUES (%s, 'storico_operativo', gen_random_uuid(), 'finta:x', %s)",
            (a.id, d),
        )
    with come(retention_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("UPDATE legal_hold SET lifted_at = now(), lifted_by = %s", (d,))
    for dsn in (app_dsn, retention_dsn):
        with come(dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("DELETE FROM legal_hold")


def test_blocco_immutabile_salvo_la_revoca_unica(schema: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    hold = amb.blocco(schema, a.id, "storico_operativo", uuid.uuid4(), d)
    for sql in (
        "UPDATE legal_hold SET aggregate_ref = gen_random_uuid() WHERE id = %s",
        "UPDATE legal_hold SET category = 'audit_sicurezza' WHERE id = %s",
        "UPDATE legal_hold SET imposed_at = now() WHERE id = %s",
        "DELETE FROM legal_hold WHERE id = %s",
    ):
        with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql, (hold,))
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute("TRUNCATE legal_hold")
    amb.revoca_blocco(schema, a.id, hold, d)
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute("UPDATE legal_hold SET lifted_at = now() WHERE id = %s", (hold,))  # una sola revoca


def test_blocco_fk_composta_con_l_azienda(schema: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    db = inserisci(schema, b, "direzione", [b.s1])
    with pytest.raises((psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation)):
        amb.blocco(schema, a.id, "storico_operativo", uuid.uuid4(), db)  # la Direzione di un'altra azienda


# --- Rollback fail closed, poi up/down/up -----------------------------------------------------------------


def _funzione_del_trigger(schema: str, tabella: str, trigger: str) -> str:
    with come(schema) as c:
        r = c.execute(
            "SELECT tgfoid::regproc::text FROM pg_trigger WHERE tgrelid = %s::regclass AND tgname = %s",
            (tabella, trigger),
        ).fetchone()
    assert r is not None
    return r[0]  # type: ignore[no-any-return]


def test_downgrade_con_regole_o_blocchi_e_rifiutato_senza_modifiche(schema: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    amb.regola(schema, a.id, "storico_operativo")
    with pytest.raises(Exception, match="0021 rifiutato"):
        migrate.run(schema, "downgrade", "0020")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute("SELECT count(*) FROM retention_rule_revision").fetchone() == (1,)
    assert _funzione_del_trigger(
        schema, "operational_history_event", "operational_history_event_no_delete"
    ) == ("retention_storico_cancellabile")
    amb.svuota_conservazione_di_prova(schema)
    amb.blocco(schema, a.id, "audit_sicurezza", uuid.uuid4(), d)  # ora solo un blocco
    with pytest.raises(Exception, match="0021 rifiutato"):
        migrate.run(schema, "downgrade", "0020")
    amb.svuota_conservazione_di_prova(schema)


def test_downgrade_senza_righe_risalita_e_privilegi(schema: str, retention_dsn: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    s = amb.storico(schema, a.id, a.s1, d, amb.SCADUTO)
    e = amb.audit(schema, a.id, amb.SCADUTO, attore=d)
    migrate.run(schema, "downgrade", "0020")
    with come(schema) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0020",)
        assert c.execute(
            "SELECT to_regclass('legal_hold'), to_regclass('retention_rule_revision')"
        ).fetchone() == (
            None,
            None,
        )
        assert c.execute(
            "SELECT count(*) FROM pg_proc "
            "WHERE proname LIKE 'retention\\_%' OR proname = 'legal_hold_invarianti'"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM pg_policy WHERE polname = 'tenant_elenco_retention'"
        ).fetchone() == (0,)
        for tabella in (*IMMUTABILI, "tenant"):
            for priv in ("SELECT", "DELETE"):
                assert not _ha(schema, "hcm_retention", tabella, priv), (tabella, priv)
    assert _funzione_del_trigger(
        schema, "operational_history_event", "operational_history_event_no_delete"
    ) == ("storico_operativo_immutabile")
    assert _funzione_del_trigger(schema, "security_audit_event", "security_audit_event_no_update") == (
        "security_registro_immutabile"
    )
    # senza la 0021 nemmeno hcm_retention cancella
    with psycopg.connect(retention_dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("DELETE FROM operational_history_event")
    migrate.run(schema, "upgrade", "head")
    with come(schema) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
    # le righe di prima restano e dopo la risalita la conservazione funziona di nuovo
    assert amb.esistono(app_dsn, a.id, "operational_history_event", [s]) == {s}
    assert amb.esistono(app_dsn, a.id, "security_audit_event", [e]) == {e}
    with come(retention_dsn, a.id) as c:
        assert c.execute("DELETE FROM operational_history_event WHERE id = %s", (s,)).rowcount == 1
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute("DELETE FROM security_audit_event WHERE id = %s", (e,))  # il proprietario resta escluso
