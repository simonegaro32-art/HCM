"""Migrazione 0012: registro di sicurezza e alert (W-SEC-009; DAT-019, DAT-003; SEC-POL-020/021).

Ruoli reali: proprietario (migrator), applicativo (non proprietario, RLS) e manutenzione. Dati sintetici.
Il test di downgrade e risalita e l'ultimo del modulo: lascia il database alla testa.
"""

# ruff: noqa: S608 (nomi di tabella costanti del test, nessun input)
from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, inserisci
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
SEGNAPOSTO = uuid.UUID("00000000-0000-0000-0000-00000000fa11")
CID = "corr-0001-prova"

INS_EVENTO = (
    "INSERT INTO security_audit_event (tenant_id, actor_kind, actor_ref, attore_verificato, action_code, "
    "outcome, reason_code, object_code, target_type, target_ref, correlation_id) "
    "VALUES (%s, %s, %s, true, %s, %s, %s, %s, %s, %s, %s) RETURNING id"
)
INS_AVVISO = (
    "INSERT INTO security_alert (tenant_id, rule_code, severity, dedup_key, subject_ref, event_ref) "
    "VALUES (%s, %s, 'alta', %s, %s, %s) RETURNING id"
)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None = None) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(dsn) as c:
        if tenant is not None:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield c


def evento(
    dsn: str,
    tenant: uuid.UUID,
    attore: uuid.UUID | None,
    azione: str = "account.read",
    esito: str = "consentito",
    motivo: str | None = None,
    oggetto: str | None = None,
    tipo: str | None = "account",
    bersaglio: uuid.UUID | None = None,
) -> uuid.UUID:
    with come(dsn, tenant) as c:
        riga = c.execute(
            INS_EVENTO,
            (tenant, "account" if attore else "anonimo", attore, azione, esito, motivo, oggetto, tipo,
             bersaglio, CID),
        ).fetchone()  # fmt: skip
    assert riga is not None
    return riga[0]  # type: ignore[no-any-return]


def avviso(dsn: str, tenant: uuid.UUID, evento_ref: uuid.UUID, chiave: str = "k:1") -> uuid.UUID:
    with come(dsn, tenant) as c:
        riga = c.execute(INS_AVVISO, (tenant, "tenant_diverso", chiave, uuid.uuid4(), evento_ref)).fetchone()
    assert riga is not None
    return riga[0]  # type: ignore[no-any-return]


@pytest.mark.parametrize("tabella", ["security_audit_event", "security_alert"])
def test_rls_abilitata_forzata_con_una_policy_using_e_with_check(schema: str, tabella: str) -> None:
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
        assert c.execute(
            "SELECT count(*) FROM pg_constraint k JOIN pg_attribute a ON a.attrelid = k.conrelid "
            "AND a.attnum = ANY (k.conkey) WHERE k.conrelid = %s::regclass AND k.contype = 'f' "
            "AND k.confrelid = 'tenant'::regclass AND a.attname = 'tenant_id'",
            (tabella,),
        ).fetchone() == (1,)
        assert c.execute(
            "SELECT attnotnull FROM pg_attribute WHERE attrelid = %s::regclass AND attname = 'tenant_id'",
            (tabella,),
        ).fetchone() == (True,)


def test_privilegi_effettivi_del_runtime_e_della_manutenzione(schema: str) -> None:
    with come(schema) as c:

        def tab(ruolo: str, tabella: str, priv: str) -> bool:
            riga = c.execute("SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, priv)).fetchone()
            return bool(riga and riga[0])

        def col(ruolo: str, tabella: str, colonna: str, priv: str) -> bool:
            riga = c.execute(
                "SELECT has_column_privilege(%s, %s, %s, %s)", (ruolo, tabella, colonna, priv)
            ).fetchone()
            return bool(riga and riga[0])

        for t in ("security_audit_event", "security_alert"):
            assert tab("hcm_runtime", t, "SELECT")
            for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert not tab("hcm_runtime", t, priv), (t, priv)
            assert not tab("hcm_runtime", t, "INSERT"), "INSERT solo a colonne"
            assert not tab("hcm_runtime", t, "UPDATE")
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert not tab("hcm_maintenance", t, priv), (t, priv)
        # Evento: INSERT sulle colonne di dominio, mai id ne ora; nessun UPDATE su alcuna colonna.
        assert col("hcm_runtime", "security_audit_event", "action_code", "INSERT")
        for colonna in ("id", "occurred_at"):
            assert not col("hcm_runtime", "security_audit_event", colonna, "INSERT"), colonna
        for colonna in ("action_code", "outcome", "occurred_at", "tenant_id"):
            assert not col("hcm_runtime", "security_audit_event", colonna, "UPDATE"), colonna
        # Avviso: UPDATE solo di contatore, ultima occorrenza e risoluzione.
        for colonna in (
            "occurrences",
            "last_seen_at",
            "state",
            "resolved_at",
            "resolved_by",
            "resolution_code",
        ):
            assert col("hcm_runtime", "security_alert", colonna, "UPDATE"), colonna
        for colonna in ("rule_code", "severity", "detected_at", "dedup_key", "event_ref", "tenant_id", "id"):
            assert not col("hcm_runtime", "security_alert", colonna, "UPDATE"), colonna
        for colonna in ("id", "detected_at"):
            assert not col("hcm_runtime", "security_alert", colonna, "INSERT"), colonna


def test_isolamento_positivo_e_negativo(schema: str, app_dsn: str, maint_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua, ub = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    ea, eb = evento(app_dsn, a.id, ua), evento(app_dsn, b.id, ub)
    aa, ab = avviso(app_dsn, a.id, ea), avviso(app_dsn, b.id, eb)
    for dsn_tenant, ev, av in ((a.id, ea, aa), (b.id, eb, ab)):  # contesto A non legge B e viceversa
        with come(app_dsn, dsn_tenant) as c:
            assert c.execute("SELECT id FROM security_audit_event").fetchall() == [(ev,)]
            assert c.execute("SELECT id FROM security_alert").fetchall() == [(av,)]
    with come(app_dsn) as c:  # senza contesto nessuna riga (fail closed)
        assert c.execute("SELECT count(*) FROM security_audit_event").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM security_alert").fetchone() == (0,)
    with come(app_dsn, a.id) as c:  # INSERT con tenant diverso dal contesto: rifiutato
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(INS_EVENTO, (b.id, "account", ub, "account.read", "consentito", None, None, "account",
                                   None, CID))  # fmt: skip
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(INS_AVVISO, (b.id, "tenant_diverso", "k:9", None, eb))
    with come(app_dsn) as c:  # senza contesto nessuna scrittura
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(INS_EVENTO, (a.id, "account", ua, "account.read", "consentito", None, None, "account",
                                   None, CID))  # fmt: skip
    with come(app_dsn, a.id) as c:  # un avviso non punta a un evento di un'altra azienda (FK composta)
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(INS_AVVISO, (a.id, "tenant_diverso", "k:8", None, eb))
    with come(app_dsn, a.id) as c:  # ne si risolve con un account di un'altra azienda
        with pytest.raises(psycopg.errors.ForeignKeyViolation):
            c.execute(
                "UPDATE security_alert SET state = 'risolto', resolved_at = now(), resolved_by = %s, "
                "resolution_code = 'falso_positivo' WHERE id = %s",
                (ub, aa),
            )
    with come(maint_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT count(*) FROM security_audit_event")
    with come(maint_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT count(*) FROM security_alert")


def test_il_runtime_non_forza_id_ne_ora_e_l_ora_e_del_server(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(
                "INSERT INTO security_audit_event (tenant_id, occurred_at, actor_kind, actor_ref, "
                "attore_verificato, action_code, outcome, correlation_id) "
                "VALUES (%s, '2001-01-01', 'account', %s, true, 'account.read', 'consentito', %s)",
                (a.id, ua, CID),
            )
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(
                "INSERT INTO security_audit_event (tenant_id, id, actor_kind, actor_ref, attore_verificato, "
                "action_code, outcome, correlation_id) "
                "VALUES (%s, %s, 'account', %s, true, 'account.read', 'consentito', %s)",
                (a.id, uuid.uuid4(), ua, CID),
            )
    evento(app_dsn, a.id, ua)
    with come(schema, a.id) as c:
        assert c.execute(
            "SELECT abs(extract(epoch FROM now() - occurred_at)) < 60 FROM security_audit_event"
        ).fetchone() == (True,)


def test_immutabilita_per_il_runtime_e_per_il_proprietario(schema: str, app_dsn: str, maint_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    ev = evento(app_dsn, a.id, ua)
    av = avviso(app_dsn, a.id, ev)
    tabelle = (("security_audit_event", ev), ("security_alert", av))
    for tabella, riga in tabelle:
        # runtime: nessun privilegio
        for sql in (
            f"UPDATE {tabella} SET tenant_id = tenant_id",
            f"DELETE FROM {tabella}",
            f"TRUNCATE {tabella}",
        ):
            with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
        # manutenzione: nessun privilegio
        for sql in (f"SELECT 1 FROM {tabella}", f"DELETE FROM {tabella}", f"TRUNCATE {tabella}"):
            with come(maint_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
        # proprietario (che ha tutti i privilegi): bloccato dai trigger
        eccezione = psycopg.errors.ObjectNotInPrerequisiteState
        with come(schema, a.id) as c, pytest.raises(eccezione):
            c.execute(f"DELETE FROM {tabella} WHERE id = %s", (riga,))
        with come(schema, a.id) as c, pytest.raises(eccezione):
            c.execute(f"TRUNCATE {tabella} CASCADE")
        with come(schema, a.id) as c:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (1,)
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute(
            "UPDATE security_audit_event SET outcome = 'negato', reason_code = 'x_y_z' WHERE id = %s", (ev,)
        )
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute("UPDATE security_audit_event SET occurred_at = now()")


@pytest.mark.parametrize(
    ("colonna", "valore"),
    [
        ("action_code", "Mario Rossi ha letto"),  # testo libero
        ("action_code", "ab"),
        ("action_code", "x" * 65),
        ("reason_code", "password errata per mario"),
        ("object_code", "ha un nome e cognome"),
        ("target_type", "Account"),
        ("correlation_id", "corto"),
        ("correlation_id", "con spazi e testo libero qui"),
        ("client_kind", "desktop"),
        ("actor_kind", "utente"),
    ],
)
def test_nessun_testo_libero_check_sulla_forma_dei_codici(
    schema: str, app_dsn: str, colonna: str, valore: str
) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    valori: dict[str, Any] = {
        "tenant_id": a.id, "actor_kind": "account", "actor_ref": ua, "attore_verificato": True,
        "action_code": "account.read", "outcome": "consentito", "correlation_id": CID,
    }  # fmt: skip
    valori[colonna] = valore
    colonne = ", ".join(valori)
    segnaposti = ", ".join(["%s"] * len(valori))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            f"INSERT INTO security_audit_event ({colonne}) VALUES ({segnaposti})", tuple(valori.values())
        )


def test_vincoli_di_coerenza_dell_evento(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # negazione senza motivo
        c.execute(
            INS_EVENTO, (a.id, "account", ua, "account.read", "negato", None, None, "account", None, CID)
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # bersaglio senza tipo
        c.execute(INS_EVENTO, (a.id, "account", ua, "account.read", "consentito", None, None, None,
                               uuid.uuid4(), CID))  # fmt: skip
    with (
        come(app_dsn, a.id) as c,
        pytest.raises(psycopg.errors.CheckViolation),
    ):  # attore dichiarato, senza id
        c.execute(INS_EVENTO, (a.id, "account", None, "account.read", "consentito", None, None, "account",
                               None, CID))  # fmt: skip
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # id senza attore dichiarato
        c.execute(INS_EVENTO, (a.id, "anonimo", ua, "account.read", "consentito", None, None, "account",
                               None, CID))  # fmt: skip
    evento(app_dsn, a.id, None, "auth.login", "negato", "azienda_non_disponibile", None, None)  # ammesso
    evento(app_dsn, a.id, ua, "permessi.eccezione.concessa", oggetto="operativo.paziente.anagrafica:deny")


def test_avviso_risolto_e_avviso_aperto_con_la_stessa_chiave_coesistono(schema: str, app_dsn: str) -> None:
    """Indice unico PARZIALE sugli aperti: un risolto non silenzia il gruppo, due aperti non coesistono."""
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    ev = evento(app_dsn, a.id, ua)
    primo = avviso(app_dsn, a.id, ev, "k:stessa")
    with come(app_dsn, a.id) as c:
        c.execute(
            "UPDATE security_alert SET state = 'risolto', resolved_at = now(), resolved_by = %s, "
            "resolution_code = 'falso_positivo' WHERE id = %s",
            (ua, primo),
        )
    secondo = avviso(app_dsn, a.id, ev, "k:stessa")  # stessa chiave, il primo e risolto: ammesso
    assert secondo != primo
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.UniqueViolation):  # due aperti: no
        c.execute(INS_AVVISO, (a.id, "tenant_diverso", "k:stessa", None, ev))
    with come(app_dsn, a.id) as c:
        stati = c.execute(
            "SELECT state FROM security_alert WHERE dedup_key = 'k:stessa' ORDER BY state"
        ).fetchall()
    assert stati == [("aperto",), ("risolto",)]


def test_avviso_trigger_solo_incremento_e_risoluzione_unica(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    ev = evento(app_dsn, a.id, ua)
    av = avviso(app_dsn, a.id, ev)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.UniqueViolation):  # duplicato raggruppato
        c.execute(INS_AVVISO, (a.id, "tenant_diverso", "k:1", None, ev))
    errore = psycopg.errors.ObjectNotInPrerequisiteState
    for sql in (
        "UPDATE security_alert SET occurrences = occurrences + 2",  # solo una alla volta
        "UPDATE security_alert SET occurrences = occurrences - 1",
        "UPDATE security_alert SET last_seen_at = last_seen_at - interval '1 day'",
        "UPDATE security_alert SET occurrences = occurrences + 1, resolution_code = 'falso_positivo'",
    ):
        with come(app_dsn, a.id) as c, pytest.raises((errore, psycopg.errors.CheckViolation)):
            c.execute(sql + " WHERE id = %s", (av,))
    with come(app_dsn, a.id) as c:  # incremento ammesso su avviso aperto
        c.execute(
            "UPDATE security_alert SET occurrences = occurrences + 1, last_seen_at = clock_timestamp() "
            "WHERE id = %s",
            (av,),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # risoluzione incompleta
        c.execute("UPDATE security_alert SET state = 'risolto' WHERE id = %s", (av,))
    with come(app_dsn, a.id) as c, pytest.raises(errore):  # la risoluzione non cambia le occorrenze
        c.execute(
            "UPDATE security_alert SET state = 'risolto', resolved_at = now(), resolved_by = %s, "
            "resolution_code = 'misura_adottata', occurrences = occurrences + 1 WHERE id = %s",
            (ua, av),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # codice non ammesso
        c.execute(
            "UPDATE security_alert SET state = 'risolto', resolved_at = now(), resolved_by = %s, "
            "resolution_code = 'testo libero' WHERE id = %s",
            (ua, av),
        )
    with come(app_dsn, a.id) as c:
        c.execute(
            "UPDATE security_alert SET state = 'risolto', resolved_at = now(), resolved_by = %s, "
            "resolution_code = 'misura_adottata' WHERE id = %s",
            (ua, av),
        )
    for sql in (
        "UPDATE security_alert SET occurrences = occurrences + 1",  # un avviso risolto non cambia piu
        "UPDATE security_alert SET resolution_code = 'falso_positivo'",
        "UPDATE security_alert SET state = 'aperto', resolved_at = NULL, resolved_by = NULL, "
        "resolution_code = NULL",
    ):
        with come(app_dsn, a.id) as c, pytest.raises((errore, psycopg.errors.CheckViolation)):
            c.execute(sql + " WHERE id = %s", (av,))
    with come(schema, a.id) as c, pytest.raises(errore):  # nemmeno il proprietario cambia la regola
        c.execute("UPDATE security_alert SET rule_code = 'negazione_critica' WHERE id = %s", (av,))


def test_gli_eventi_del_segnaposto_non_si_leggono_da_nessuna_azienda(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    ev = evento(app_dsn, SEGNAPOSTO, None, "auth.login", "negato", "azienda_non_disponibile", None, None)
    with come(app_dsn, SEGNAPOSTO) as c:  # solo il contesto del segnaposto li vede: nessuna Direzione lo ha
        assert c.execute("SELECT id FROM security_audit_event").fetchall() == [(ev,)]
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT count(*) FROM security_audit_event WHERE id = %s", (ev,)).fetchone() == (0,)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(INS_EVENTO, (SEGNAPOSTO, "account", ua, "account.read", "consentito", None, None,
                               "account", None, CID))  # fmt: skip


def test_downgrade_e_risalita_con_righe(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    ev = evento(app_dsn, a.id, ua)
    avviso(app_dsn, a.id, ev)
    migrate.run(schema, "downgrade", "0011")
    with come(schema) as c:
        assert c.execute(
            "SELECT to_regclass('security_audit_event'), to_regclass('security_alert')"
        ).fetchone() == (None, None)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname IN ('security_registro_immutabile', "
            "'security_alert_invarianti')"
        ).fetchone() == (0,)
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0011",)
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(a.id),))
        assert c.execute("SELECT count(*) FROM account").fetchone() == (1,), "le tabelle precedenti restano"
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT count(*) FROM security_audit_event").fetchone() == (0,), (
            "il rollback perde il registro: solo su ambienti di prova o dopo un'esportazione"
        )
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
    evento(app_dsn, a.id, ua)  # dopo la risalita il registro funziona di nuovo
