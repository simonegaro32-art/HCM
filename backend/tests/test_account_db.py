"""Schema degli account col ruolo applicativo reale (W-SEC-002; DAT-003, DAT-019; HCM-14 ST-01/03).

Per ognuna delle quattro tabelle: RLS con USING e WITH CHECK (positivo e negativo, due aziende), nessun
contesto = nessuna riga, REVOKE dei privilegi di cancellazione e di aggiornamento provati col ruolo
runtime, chiavi composte fra aziende, vincoli (credenziale temporanea, ambito attivo unico), trigger di
invarianti. Dati sintetici.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import HASH_SINTETICO, Azienda, azienda_nuova, inserisci

pytestmark = pytest.mark.db
TABELLE = ("account", "account_site_scope", "credential", "account_status_event")
DIREZIONE = "direzione"
Due = tuple[Azienda, Azienda, uuid.UUID, uuid.UUID]

INS_ACCOUNT = "INSERT INTO account (tenant_id, username_normalized, display_name, role_code) "
INS_AMBITO = (
    "INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_by) VALUES (%s, %s, %s, %s)"
)
INS_CRED = (
    "INSERT INTO credential (tenant_id, account_id, password_hash, algorithm_params, must_change) "
    "VALUES (%s, %s, 'h', 'a', false)"
)
INS_EVENTO = (
    "INSERT INTO account_status_event (tenant_id, account_id, to_status, reason_code, "
    "actor_account_id, correlation_id) VALUES (%s, %s, 'attivo', 'prova', %s, 'cid-sintetico')"
)
CONTA = {t: f"SELECT count(*) FROM {t}" for t in TABELLE}  # noqa: S608


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(dsn) as c:
        if tenant is not None:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield c


@pytest.fixture
def due(schema: str) -> Due:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua, ub = inserisci(schema, a, DIREZIONE, [a.s1]), inserisci(schema, b, DIREZIONE, [b.s1])
    for az, uid in ((a, ua), (b, ub)):
        with come(schema, az.id) as c:
            c.execute(INS_EVENTO, (az.id, uid, uid))
    return a, b, ua, ub


@pytest.mark.parametrize("tabella", TABELLE)
def test_rls_ogni_azienda_vede_solo_le_proprie_righe(
    schema: str, app_dsn: str, due: Due, tabella: str
) -> None:
    a, b, _, _ = due
    conta = CONTA[tabella]
    # `credential` non e leggibile dal runtime (0009, R-B): la RLS si prova col migrator, non superutente
    # e soggetto a FORCE ROW LEVEL SECURITY come il runtime. Funzioni `auth_*`: test_migrazione_0009.
    dsn = schema if tabella == "credential" else app_dsn
    for propria, altra in ((a, b), (b, a)):
        with come(dsn, propria.id) as c:
            assert c.execute(conta + " WHERE tenant_id = %s", (propria.id,)).fetchone() == (1,), "positivo"
            assert c.execute(conta + " WHERE tenant_id = %s", (altra.id,)).fetchone() == (0,)
            assert c.execute(conta).fetchone() == (1,), "nessuna riga dell'altra azienda senza filtro"
    with come(dsn, None) as c:
        assert c.execute(conta).fetchone() == (0,), "senza contesto, nessuna riga"
    with come(dsn, uuid.uuid4()) as c:
        assert c.execute(conta).fetchone() == (0,), "contesto di un'azienda sconosciuta"


def test_rls_scrittura_cross_tenant_negata(schema: str, app_dsn: str, due: Due) -> None:
    a, b, ua, ub = due
    with come(schema, a.id) as m, pytest.raises(psycopg.errors.InsufficientPrivilege):
        m.execute(INS_CRED, (b.id, ub))  # la credenziale altrui la ferma la RLS (migrator: FORCE RLS)
    with come(app_dsn, a.id) as c:
        scritture = (
            (INS_ACCOUNT + "VALUES (%s, 'intruso', 'x', 'operatore')", (b.id,)),
            (INS_AMBITO, (b.id, ub, b.s2, ub)),
            (INS_EVENTO, (b.id, ub, ub)),
        )
        for sql, args in scritture:
            with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
                c.execute(sql, args)
        # Spostare una riga nell'altra azienda: lo ferma la RLS o, prima, il trigger dell'anagrafica.
        with pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation)):
            with c.transaction():
                c.execute("UPDATE account SET tenant_id = %s WHERE id = %s", (b.id, ua))
        assert c.execute("UPDATE account SET display_name = 'x' WHERE id = %s", (ub,)).rowcount == 0
        assert c.execute("UPDATE account SET display_name = 'ok' WHERE id = %s", (ua,)).rowcount == 1, (
            "positivo"
        )
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT count(*) FROM account WHERE display_name IN ('x', 'ok')").fetchone() == (0,)


def test_fk_composte_vietano_riferimenti_fra_aziende(schema: str, app_dsn: str, due: Due) -> None:
    """DAT-003: la FK composta (tenant_id, x) vale anche dove la RLS non arriva (controlli di integrita)."""
    a, b, ua, ub = due
    with come(schema, a.id) as m, pytest.raises(psycopg.errors.ForeignKeyViolation):
        m.execute(INS_CRED, (a.id, ub))  # credenziale di un account di un'altra azienda (migrator: 0009)
    with come(app_dsn, a.id) as c:
        violazioni = (
            (INS_AMBITO, (a.id, ua, b.s2, ua)),  # ambito su una sede di un'altra azienda
            (INS_EVENTO, (a.id, ua, ub)),  # evento con attore di un'altra azienda
        )
        for sql, args in violazioni:
            with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
                c.execute(sql, args)
        with pytest.raises(psycopg.errors.ForeignKeyViolation), c.transaction():
            c.execute(
                "INSERT INTO account (tenant_id, username_normalized, display_name, role_code, created_by) "
                "VALUES (%s, 'figlio', 'x', 'operatore', %s)",
                (a.id, ub),
            )
    with come(app_dsn, a.id) as c:  # positivo: la stessa azienda puo
        c.execute(INS_AMBITO, (a.id, ua, a.s2, ua))


@pytest.mark.parametrize(
    ("tabella", "assenti", "presenti"),
    [
        # W-SEC-005 (0013, R-B): INSERT e UPDATE di tabella tolti, restano a colonne (tranne l'email
        # verificata: test_migrazione_0013.py); `has_table_privilege` guarda solo il livello di tabella.
        (
            "account",
            {"INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"},
            {"SELECT"},
        ),
        (
            "account_site_scope",
            {"DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"},
            {"SELECT", "INSERT", "UPDATE"},
        ),
        # W-SEC-003 (0009, R-B): nessun privilegio diretto sulle credenziali, solo funzioni `auth_*`.
        (
            "credential",
            {"SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"},
            set(),
        ),
        (
            "account_status_event",
            {"UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"},
            {"SELECT", "INSERT"},
        ),
    ],
)
def test_privilegi_del_ruolo_runtime(
    schema: str, tabella: str, assenti: set[str], presenti: set[str]
) -> None:
    sql = "SELECT has_table_privilege(%s, %s, %s)"
    with psycopg.connect(schema) as c:
        for p in assenti:
            assert c.execute(sql, ("hcm_runtime", tabella, p)).fetchone() == (False,), p
        for p in presenti:
            assert c.execute(sql, ("hcm_runtime", tabella, p)).fetchone() == (True,), p
        for p in ("SELECT", "INSERT", "UPDATE", "DELETE"):  # la manutenzione non vede gli account
            assert c.execute(sql, ("hcm_maintenance", tabella, p)).fetchone() == (False,), p


def test_delete_e_update_negati_col_ruolo_runtime_reale(schema: str, app_dsn: str, due: Due) -> None:
    a, _, ua, _ = due
    for sql in (
        "DELETE FROM account",
        "DELETE FROM account_site_scope",
        "DELETE FROM credential",
        "DELETE FROM account_status_event",
        "UPDATE account_status_event SET reason_code = 'manomesso'",
        "TRUNCATE account_status_event",
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
    with come(app_dsn, a.id) as c:  # positivo: l'anagrafica si aggiorna
        assert c.execute("UPDATE account SET display_name = 'ok' WHERE id = %s", (ua,)).rowcount == 1
        assert c.execute(CONTA["account_status_event"]).fetchone() == (1,)


def test_trigger_ruolo_tenant_e_stato_terminale(schema: str, app_dsn: str, due: Due) -> None:
    a, _, ua, _ = due
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE account SET role_code = 'amministrativo' WHERE id = %s", (ua,))
        c.execute("UPDATE account SET status = 'disattivato' WHERE id = %s", (ua,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE account SET status = 'attivo' WHERE id = %s", (ua,))
        assert c.execute("UPDATE account SET display_name = 'x' WHERE id = %s", (ua,)).rowcount == 1
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("ALTER TABLE account DISABLE TRIGGER account_invarianti")  # il runtime non e proprietario


@pytest.mark.parametrize(
    "valori",
    [
        "'MAIUSCOLO', 'x', 'operatore'",
        "'ab', 'x', 'operatore'",
        "'ha spazio', 'x', 'operatore'",
        "'valido', 'x', 'gp'",
        "'valido', '', 'operatore'",
    ],
)
def test_vincoli_di_dominio_dell_anagrafica(schema: str, app_dsn: str, due: Due, valori: str) -> None:
    a, _, _, _ = due
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(INS_ACCOUNT + f"VALUES (%s, {valori})", (a.id,))
        c.execute(INS_ACCOUNT + "VALUES (%s, 'valido', 'x', 'operatore')", (a.id,))  # positivo
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(
                "INSERT INTO account (tenant_id, username_normalized, display_name, role_code, status) "
                "VALUES (%s, 'altro', 'x', 'operatore', 'sconosciuto')",
                (a.id,),
            )


def test_vincoli_credenziale_e_ambiti(schema: str, app_dsn: str, due: Due) -> None:
    a, _, ua, _ = due
    # I vincoli della credenziale si provano col migrator: dal runtime la tabella e inaccessibile (0009, R-B).
    with come(schema, a.id) as m:
        altro = uuid.uuid4()
        m.execute(
            "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code) "
            "VALUES (%s, %s, 'valido4', 'x', 'operatore')",
            (altro, a.id),
        )
        senza_scadenza = (
            "INSERT INTO credential (tenant_id, account_id, password_hash, algorithm_params, must_change) "
            "VALUES (%s, %s, %s, 'argon2id', true)"
        )
        with pytest.raises(psycopg.errors.CheckViolation), m.transaction():
            m.execute(senza_scadenza, (a.id, altro, HASH_SINTETICO))
        with (
            pytest.raises(psycopg.errors.UniqueViolation),
            m.transaction(),
        ):  # una sola credenziale per account
            m.execute(INS_CRED, (a.id, ua))
    with come(app_dsn, a.id) as c:
        with pytest.raises(psycopg.errors.UniqueViolation), c.transaction():  # un solo ambito attivo per sede
            c.execute(INS_AMBITO, (a.id, ua, a.s1, ua))
        revoca = "UPDATE account_site_scope SET revoked_at = now(), revoked_by = %s WHERE account_id = %s"
        c.execute(revoca, (ua, ua))
        c.execute(INS_AMBITO, (a.id, ua, a.s1, ua))  # dopo la revoca si puo riassegnare
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # data di revoca senza autore
            c.execute("UPDATE account_site_scope SET revoked_at = now() WHERE revoked_at IS NULL")


def test_trigger_ambiti_solo_revoca_e_versioni_monotone(schema: str, app_dsn: str, due: Due) -> None:
    a, _, ua, _ = due
    with come(app_dsn, a.id) as c:
        for sql in (
            "UPDATE account_site_scope SET granted_by = id",
            "UPDATE account_site_scope SET site_id = '" + str(a.s2) + "'",  # noqa: S608
            "UPDATE account_site_scope SET granted_at = now() - interval '1 day'",
        ):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(sql)
        revoca = "UPDATE account_site_scope SET revoked_at = now(), revoked_by = %s"
        c.execute(revoca, (ua,))  # positivo: la revoca e ammessa
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # una revoca non si annulla
            c.execute("UPDATE account_site_scope SET revoked_at = NULL, revoked_by = NULL")
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():  # ne si modifica
            c.execute(revoca, (ua,))
        c.execute("UPDATE account SET version = version + 1, auth_revision = auth_revision + 1")
        for colonna in ("version", "auth_revision"):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(f"UPDATE account SET {colonna} = {colonna} - 1")  # noqa: S608
