"""Migrazione 0017: dispositivo e titolo offline (W-OFF-003; REQ-OFF-003; DAT-019, DAT-003; DEC-28).

Ruoli reali: proprietario (migrator), applicativo (non proprietario, RLS) e manutenzione. Dati sintetici.
Ogni prova negativa ha il suo controllo positivo. Il test di downgrade e risalita e l'ultimo del modulo.
"""

from __future__ import annotations

import hashlib
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
DIGEST = hashlib.sha256(b"refresh sintetico").digest()
TABELLE = ("device", "offline_grant")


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


def sessione(app_dsn: str, az: Azienda, account: uuid.UUID) -> uuid.UUID:
    sid = uuid.uuid4()
    with come(app_dsn, az.id) as c:
        c.execute(
            "INSERT INTO session (id, tenant_id, account_id, client_kind, auth_revision, refresh_digest, "
            "issued_at, absolute_expires_at, last_activity_at) "
            "VALUES (%s, %s, %s, 'android', 1, %s, %s, %s, %s)",
            (sid, az.id, account, DIGEST, T0, T0 + timedelta(days=30), T0),
        )
    return sid


def dispositivo(app_dsn: str, az: Azienda, account: uuid.UUID, tenant: uuid.UUID | None = None) -> uuid.UUID:
    did = uuid.uuid4()
    with come(app_dsn, az.id) as c:
        c.execute(
            "INSERT INTO device (id, tenant_id, account_id, app_instance_id, platform, created_at, "
            "last_seen_at) VALUES (%s, %s, %s, %s, 'android', %s, %s)",
            (did, tenant or az.id, account, uuid.uuid4(), T0, T0),
        )
    return did


INSERISCI_TITOLO = (
    "INSERT INTO offline_grant (id, tenant_id, account_id, device_id, session_id, scope_site_id, issued_at, "
    "expires_at, revocation_version) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 1)"
)


def titolo(
    app_dsn: str,
    az: Azienda,
    account: uuid.UUID,
    did: uuid.UUID,
    sid: uuid.UUID,
    sede: uuid.UUID | None = None,
    durata: timedelta = timedelta(hours=24),
    emesso: datetime = T0,
) -> uuid.UUID:
    gid = uuid.uuid4()
    with come(app_dsn, az.id) as c:
        c.execute(INSERISCI_TITOLO, (gid, az.id, account, did, sid, sede or az.s1, emesso, emesso + durata))
    return gid


@pytest.fixture
def mondo(schema: str, app_dsn: str) -> dict[str, Any]:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua = inserisci(schema, a, "operatore", [a.s1, a.s2])
    ua2 = inserisci(schema, a, "operatore", [a.s1])
    ub = inserisci(schema, b, "operatore", [b.s1])
    return {
        "a": a, "b": b, "ua": ua, "ua2": ua2, "ub": ub,
        "sa": sessione(app_dsn, a, ua), "sa2": sessione(app_dsn, a, ua2), "sb": sessione(app_dsn, b, ub),
        "da": dispositivo(app_dsn, a, ua), "db": dispositivo(app_dsn, b, ub),
    }  # fmt: skip


def test_struttura_rls_e_privilegi(schema: str) -> None:
    with come(schema) as c:
        for t in TABELLE:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (t,)
            ).fetchone() == (True, True)
            assert c.execute(
                "SELECT count(*) FROM pg_policy WHERE polrelid = %s::regclass "
                "AND polqual IS NOT NULL AND polwithcheck IS NOT NULL AND polcmd = '*'",
                (t,),
            ).fetchone() == (1,)
            assert c.execute(
                "SELECT count(*) FROM information_schema.role_table_grants "
                "WHERE table_name = %s AND grantee = 'hcm_maintenance'",
                (t,),
            ).fetchone() == (0,)
            assert c.execute("SELECT has_table_privilege('hcm_runtime', %s, 'DELETE')", (t,)).fetchone() == (
                False,
            )
            for p in ("SELECT", "INSERT", "UPDATE"):
                assert c.execute("SELECT has_table_privilege('hcm_runtime', %s, %s)", (t, p)).fetchone() == (
                    True,
                )
        fk = {
            r[0]: r[1]
            for r in c.execute(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = 'offline_grant'::regclass AND contype = 'f'"
            )
        }
    assert "(tenant_id, account_id) REFERENCES account(tenant_id, id)" in fk["offline_grant_account_fk"]
    assert "(tenant_id, account_id, device_id)" in fk["offline_grant_device_fk"]
    assert "(tenant_id, session_id) REFERENCES session(tenant_id, id)" in fk["offline_grant_session_fk"]
    assert "(tenant_id, scope_site_id) REFERENCES site(tenant_id, id)" in fk["offline_grant_site_fk"]


def test_positivo_isolamento_e_fail_closed(
    schema: str, app_dsn: str, maint_dsn: str, mondo: dict[str, Any]
) -> None:
    a, b = mondo["a"], mondo["b"]
    gid = titolo(app_dsn, a, mondo["ua"], mondo["da"], mondo["sa"])
    with come(app_dsn, a.id) as c:  # controllo positivo
        assert c.execute("SELECT id FROM offline_grant").fetchall() == [(gid,)]
        assert c.execute("SELECT count(*) FROM device").fetchone() == (1,)
    with come(app_dsn, b.id) as c:  # l'altra azienda non vede ne cambia
        assert c.execute("SELECT count(*) FROM offline_grant").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM device").fetchone() == (1,)  # solo il proprio
        assert (
            c.execute("UPDATE offline_grant SET revoked_at = %s, revoked_reason = 'device'", (T0,)).rowcount
            == 0
        )
        assert c.execute("UPDATE device SET last_seen_at = %s", (T0,)).rowcount == 1
    with come(app_dsn) as c:  # senza contesto: nessuna riga, nessuna scrittura
        assert c.execute("SELECT count(*) FROM offline_grant").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM device").fetchone() == (0,)
    with come(app_dsn, b.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(  # WITH CHECK: l'azienda B non scrive righe di A
            "INSERT INTO device (tenant_id, account_id, app_instance_id, platform, created_at, last_seen_at) "
            "VALUES (%s, %s, %s, 'android', %s, %s)",
            (a.id, mondo["ua"], uuid.uuid4(), T0, T0),
        )
    # il titolo di A scritto dal contesto di B e comunque rifiutato (la sessione di A non e visibile a B)
    with (
        come(app_dsn, b.id) as c,
        pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation)),
    ):
        c.execute(
            INSERISCI_TITOLO,
            (uuid.uuid4(), a.id, mondo["ua"], mondo["da"], mondo["sa"], a.s1, T0, T0 + timedelta(hours=1)),
        )
    with come(app_dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO device (tenant_id, account_id, app_instance_id, platform, created_at, last_seen_at) "
            "VALUES (%s, %s, %s, 'android', %s, %s)",
            (a.id, mondo["ua"], uuid.uuid4(), T0, T0),
        )
    for t in TABELLE:
        with come(maint_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(f"SELECT count(*) FROM {t}")  # noqa: S608
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(f"DELETE FROM {t}")  # noqa: S608


def test_fk_composte_non_attraversano_aziende_o_account(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, b = mondo["a"], mondo["b"]
    titolo(app_dsn, a, mondo["ua"], mondo["da"], mondo["sa"], a.s2)  # positivo: sede della propria azienda
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # dispositivo di un'altra azienda
        titolo(app_dsn, a, mondo["ua"], mondo["db"], mondo["sa"])
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # sede di un'altra azienda
        titolo(app_dsn, a, mondo["ua"], mondo["da"], mondo["sa"], b.s1)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # dispositivo di un altro account
        titolo(app_dsn, a, mondo["ua2"], mondo["da"], mondo["sa2"])
    with pytest.raises(psycopg.errors.CheckViolation):  # sessione di un'altra azienda (invisibile: RLS)
        titolo(app_dsn, a, mondo["ua"], mondo["da"], mondo["sb"])
    with pytest.raises(psycopg.errors.CheckViolation):  # sessione di un altro account
        titolo(app_dsn, a, mondo["ua"], mondo["da"], mondo["sa2"])
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # account di un'altra azienda
        dispositivo(app_dsn, a, mondo["ub"])


def test_dispositivo_unico_per_installazione(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, istanza = mondo["a"], uuid.uuid4()
    ins = (
        "INSERT INTO device (tenant_id, account_id, app_instance_id, platform, created_at, last_seen_at) "
        "VALUES (%s, %s, %s, %s, %s, %s)"
    )
    with come(app_dsn, a.id) as c:
        c.execute(ins, (a.id, mondo["ua"], istanza, "android", T0, T0))
    with come(app_dsn, a.id) as c:  # la stessa installazione di un altro account e un'altra riga
        c.execute(ins, (a.id, mondo["ua2"], istanza, "android", T0, T0))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.UniqueViolation):
        c.execute(ins, (a.id, mondo["ua"], istanza, "android", T0, T0))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(ins, (a.id, mondo["ua"], uuid.uuid4(), "ios", T0, T0))


@pytest.mark.parametrize(
    ("durata", "valido"),
    [
        (timedelta(hours=24), True),
        (timedelta(hours=1), True),
        (timedelta(hours=24, seconds=1), False),
        (timedelta(days=30), False),
        (timedelta(0), False),
        (timedelta(seconds=-1), False),
    ],
)
def test_durata_massima_24_ore(app_dsn: str, mondo: dict[str, Any], durata: timedelta, valido: bool) -> None:
    def emetti() -> uuid.UUID:
        return titolo(app_dsn, mondo["a"], mondo["ua"], mondo["da"], mondo["sa"], durata=durata)

    if valido:
        emetti()
    else:
        with pytest.raises(psycopg.errors.CheckViolation):
            emetti()


def test_trigger_titolo_scadenza_e_identita_immutabili_revoca_una_volta(
    app_dsn: str, mondo: dict[str, Any]
) -> None:
    a = mondo["a"]
    gid = titolo(app_dsn, a, mondo["ua"], mondo["da"], mondo["sa"])
    with come(app_dsn, a.id) as c:  # positivo: un UPDATE senza variazioni e ammesso
        assert (
            c.execute("UPDATE offline_grant SET session_id = %s WHERE id = %s", (mondo["sa"], gid)).rowcount
            == 1
        )
    for sql, valore in (
        ("UPDATE offline_grant SET expires_at = %s WHERE id = %s", T0 + timedelta(hours=30)),
        ("UPDATE offline_grant SET issued_at = %s WHERE id = %s", T0 - timedelta(hours=1)),
        ("UPDATE offline_grant SET revocation_version = %s WHERE id = %s", 7),
        ("UPDATE offline_grant SET scope_site_id = %s WHERE id = %s", a.s2),
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, (valore, gid))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        # la revoca richiede il motivo (CHECK di coerenza) e il motivo deve essere un codice fisso
        c.execute("UPDATE offline_grant SET revoked_at = %s WHERE id = %s", (T0, gid))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "UPDATE offline_grant SET revoked_at = %s, revoked_reason = 'altro' WHERE id = %s", (T0, gid)
        )
    with come(app_dsn, a.id) as c:
        assert (
            c.execute(
                "UPDATE offline_grant SET revoked_at = %s, revoked_reason = 'device' WHERE id = %s", (T0, gid)
            ).rowcount
            == 1
        )
    for sql in (
        "UPDATE offline_grant SET revoked_at = NULL, revoked_reason = NULL WHERE id = %s",  # non si annulla
        "UPDATE offline_grant SET revoked_reason = 'session' WHERE id = %s",
        "UPDATE offline_grant SET revoked_at = revoked_at + interval '1 hour' WHERE id = %s",
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, (gid,))
    with come(app_dsn, a.id) as c:
        assert c.execute(
            "SELECT revoked_at, revoked_reason FROM offline_grant WHERE id = %s", (gid,)
        ).fetchone() == (
            T0,
            "device",
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # nasce non revocato
        c.execute(
            "INSERT INTO offline_grant (tenant_id, account_id, device_id, session_id, scope_site_id, "
            "issued_at, expires_at, revocation_version, revoked_at, revoked_reason) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 1, %s, 'session')",
            (a.id, mondo["ua"], mondo["da"], mondo["sa"], a.s1, T0, T0 + timedelta(hours=1), T0),
        )


def test_trigger_dispositivo_identita_immutabile_e_revocato_non_cambia(
    app_dsn: str, mondo: dict[str, Any]
) -> None:
    a, did = mondo["a"], mondo["da"]
    with come(app_dsn, a.id) as c:  # positivo: l'ultimo contatto si aggiorna
        assert (
            c.execute(
                "UPDATE device SET last_seen_at = %s WHERE id = %s", (T0 + timedelta(hours=1), did)
            ).rowcount
            == 1
        )
    for sql, par in (
        ("UPDATE device SET app_instance_id = %s WHERE id = %s", uuid.uuid4()),
        ("UPDATE device SET account_id = %s WHERE id = %s", mondo["ua2"]),
        ("UPDATE device SET created_at = %s WHERE id = %s", T0 + timedelta(days=1)),
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, (par, did))
    with come(app_dsn, a.id) as c:
        assert (
            c.execute(
                "UPDATE device SET revoked_at = %s, revoked_reason = 'user' WHERE id = %s", (T0, did)
            ).rowcount
            == 1
        )
    for sql in (
        "UPDATE device SET last_seen_at = last_seen_at + interval '1 hour' WHERE id = %s",
        "UPDATE device SET revoked_at = NULL, revoked_reason = NULL WHERE id = %s",
        "UPDATE device SET revoked_reason = 'admin' WHERE id = %s",
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, (did,))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # coerenza motivo/data
        c.execute(
            "UPDATE device SET revoked_at = %s WHERE id = %s", (T0, dispositivo(app_dsn, a, mondo["ua"]))
        )


def test_trigger_inserimento_titolo_rifiuta_dispositivo_o_sessione_non_validi(
    app_dsn: str, schema: str, mondo: dict[str, Any]
) -> None:
    a, ua = mondo["a"], mondo["ua"]
    titolo(app_dsn, a, ua, mondo["da"], mondo["sa"])  # positivo
    # dispositivo revocato
    rev = dispositivo(app_dsn, a, ua)
    with come(app_dsn, a.id) as c:
        c.execute("UPDATE device SET revoked_at = %s, revoked_reason = 'user' WHERE id = %s", (T0, rev))
    with pytest.raises(psycopg.errors.CheckViolation, match="dispositivo e revocato"):
        titolo(app_dsn, a, ua, rev, mondo["sa"])
    # sessione revocata
    sr = sessione(app_dsn, a, ua)
    with come(app_dsn, a.id) as c:
        c.execute("UPDATE session SET revoked_at = %s, revoked_reason = 'logout' WHERE id = %s", (T0, sr))
    with pytest.raises(psycopg.errors.CheckViolation, match="sessione e revocata"):
        titolo(app_dsn, a, ua, mondo["da"], sr)
    # oltre la scadenza assoluta della sessione (sessione di 30 giorni, titolo emesso a fine vita)
    with pytest.raises(psycopg.errors.CheckViolation, match="scadenza assoluta"):
        titolo(app_dsn, a, ua, mondo["da"], mondo["sa"], emesso=T0 + timedelta(days=29, hours=12))
    titolo(app_dsn, a, ua, mondo["da"], mondo["sa"], emesso=T0 + timedelta(days=29), durata=timedelta(days=1))
    # sessione legata a un altro dispositivo
    sl = sessione(app_dsn, a, ua)
    with come(app_dsn, a.id) as c:
        c.execute("UPDATE session SET device_id = %s WHERE id = %s", (mondo["da"], sl))
    altro = dispositivo(app_dsn, a, ua)
    with pytest.raises(psycopg.errors.CheckViolation, match="altro dispositivo"):
        titolo(app_dsn, a, ua, altro, sl)
    titolo(app_dsn, a, ua, mondo["da"], sl)  # positivo: il proprio dispositivo


def test_legame_sessione_dispositivo_una_volta_e_fk_composta(app_dsn: str, mondo: dict[str, Any]) -> None:
    a = mondo["a"]
    with come(app_dsn, a.id) as c:  # NULL -> valore
        c.execute("UPDATE session SET device_id = %s WHERE id = %s", (mondo["da"], mondo["sa"]))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # cambia
        c.execute(
            "UPDATE session SET device_id = %s WHERE id = %s",
            (dispositivo(app_dsn, a, mondo["ua"]), mondo["sa"]),
        )
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # torna a NULL
        c.execute("UPDATE session SET device_id = NULL WHERE id = %s", (mondo["sa"],))
    with (
        come(app_dsn, a.id) as c,
        pytest.raises(psycopg.errors.ForeignKeyViolation),
    ):  # dispositivo di un altro account
        c.execute("UPDATE session SET device_id = %s WHERE id = %s", (mondo["da"], mondo["sa2"]))


def test_motivo_revoca_dispositivo_elenco_chiuso(app_dsn: str, mondo: dict[str, Any]) -> None:
    a = mondo["a"]
    for motivo in ("user", "admin", "account"):
        did = dispositivo(app_dsn, a, mondo["ua"])
        with come(app_dsn, a.id) as c:
            c.execute(
                "UPDATE device SET revoked_at = %s, revoked_reason = %s WHERE id = %s", (T0, motivo, did)
            )
    did = dispositivo(app_dsn, a, mondo["ua"])
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(
            "UPDATE device SET revoked_at = %s, revoked_reason = 'altro_motivo' WHERE id = %s", (T0, did)
        )


def test_downgrade_e_risalita(schema: str, app_dsn: str, mondo: dict[str, Any]) -> None:
    a = mondo["a"]
    titolo(app_dsn, a, mondo["ua"], mondo["da"], mondo["sa"])
    migrate.run(schema, "downgrade", "0016")
    with come(schema, a.id) as c:
        for t in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (t,)).fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname IN "
            "('device_invarianti', 'offline_grant_invarianti', 'session_device_legame')"
        ).fetchone() == (0,)
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0016",)
        assert c.execute("SELECT id FROM session WHERE id = %s", (mondo["sa"],)).fetchone() == (mondo["sa"],)
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'session' AND column_name = 'device_id'"
        ).fetchone() == (0,)
        assert (
            c.execute("SELECT count(*) FROM account").fetchone() is not None
        )  # le tabelle precedenti restano
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        for t in TABELLE:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (t,)
            ).fetchone() == (True, True)
            assert c.execute(f"SELECT count(*) FROM {t}").fetchone() == (0,)  # noqa: S608
