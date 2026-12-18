"""Migrazione 0019: una sola riga attiva per installazione (DEC-46; W-SEC-007 W1; DAT-019).

Ruolo applicativo reale (non proprietario, RLS). Ogni prova negativa ha il suo controllo positivo.
Il test di downgrade e risalita e l'ultimo del modulo.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, inserisci, svuota_dispositivi_riusati_di_prova
from tests.test_migrazione_0017 import T0, come
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
INS = (
    "INSERT INTO device (id, tenant_id, account_id, app_instance_id, platform, created_at, last_seen_at) "
    "VALUES (%s, %s, %s, %s, 'android', %s, %s)"
)
REVOCA = "UPDATE device SET revoked_at = %s, revoked_reason = 'admin' WHERE id = %s"


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_dispositivi_riusati_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def mondo(schema: str) -> dict[str, Any]:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua = inserisci(schema, a, "operatore", [a.s1])
    ua2 = inserisci(schema, a, "operatore", [a.s1])
    ub = inserisci(schema, b, "operatore", [b.s1])
    return {"a": a, "b": b, "ua": ua, "ua2": ua2, "ub": ub}


def _ins(dsn: str, az: Any, account: uuid.UUID, istanza: uuid.UUID) -> uuid.UUID:
    did = uuid.uuid4()
    with come(dsn, az.id) as c:
        c.execute(INS, (did, az.id, account, istanza, T0, T0))
    return did


def test_indice_parziale_al_posto_del_vincolo(schema: str) -> None:
    with come(schema) as c:
        assert (
            c.execute("SELECT 1 FROM pg_constraint WHERE conname = 'device_istanza_key'").fetchone() is None
        )
        r = c.execute(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'device_istanza_attiva_key'"
        ).fetchone()
        assert r is not None and "UNIQUE" in r[0] and "WHERE (revoked_at IS NULL)" in r[0]
        assert c.execute("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname='device'")\
            .fetchone() == (True, True)  # fmt: skip
        assert c.execute("SELECT has_table_privilege('hcm_runtime', 'device', 'DELETE')").fetchone() == (
            False,
        )
        assert c.execute("SELECT count(*) FROM pg_policies WHERE tablename = 'device'").fetchone() == (1,)


def test_una_sola_riga_attiva_ma_altre_revocate_si(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, ua, istanza = mondo["a"], mondo["ua"], uuid.uuid4()
    primo = _ins(app_dsn, a, ua, istanza)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.UniqueViolation):  # negativo: seconda attiva
        c.execute(INS, (uuid.uuid4(), a.id, ua, istanza, T0, T0))
    with come(app_dsn, a.id) as c:
        assert c.execute(REVOCA, (T0, primo)).rowcount == 1
    secondo = _ins(app_dsn, a, ua, istanza)  # positivo: la prima e revocata
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.UniqueViolation):
        c.execute(INS, (uuid.uuid4(), a.id, ua, istanza, T0, T0))
    with come(app_dsn, a.id) as c:
        assert c.execute(REVOCA, (T0, secondo)).rowcount == 1
    _ins(app_dsn, a, ua, istanza)  # terza, con due revocate
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT count(*) FROM device WHERE app_instance_id = %s", (istanza,)).fetchone() == (
            3,
        )


def test_l_installazione_di_un_altro_account_o_azienda_e_un_altra_riga(
    app_dsn: str, mondo: dict[str, Any]
) -> None:
    a, b, istanza = mondo["a"], mondo["b"], uuid.uuid4()
    _ins(app_dsn, a, mondo["ua"], istanza)
    _ins(app_dsn, a, mondo["ua2"], istanza)  # positivo
    _ins(app_dsn, b, mondo["ub"], istanza)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):  # negativo: FK composta
        c.execute(INS, (uuid.uuid4(), a.id, mondo["ub"], uuid.uuid4(), T0, T0))


def test_rls_e_with_check_restano(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, b = mondo["a"], mondo["b"]
    with come(app_dsn, b.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(INS, (uuid.uuid4(), a.id, mondo["ua"], uuid.uuid4(), T0, T0))  # tenant diverso dal contesto
    did = _ins(app_dsn, a, mondo["ua"], uuid.uuid4())  # positivo
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT count(*) FROM device WHERE id = %s", (did,)).fetchone() == (0,)
    with come(app_dsn) as c:
        assert c.execute("SELECT count(*) FROM device").fetchone() == (0,)


def test_downgrade_fallisce_esplicito_con_righe_duplicate_poi_riesce(
    schema: str, app_dsn: str, mondo: dict[str, Any]
) -> None:
    a, ua, istanza = mondo["a"], mondo["ua"], uuid.uuid4()
    primo = _ins(app_dsn, a, ua, istanza)
    with come(app_dsn, a.id) as c:
        c.execute(REVOCA, (T0, primo))
    _ins(app_dsn, a, ua, istanza)
    with pytest.raises(Exception, match="downgrade 0019 impossibile"):
        migrate.run(schema, "downgrade", "0018")
    with come(schema) as c:  # nulla e cambiato
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute("SELECT 1 FROM pg_indexes WHERE indexname = 'device_istanza_attiva_key'").fetchone()


def test_downgrade_e_risalita(schema: str, app_dsn: str, mondo: dict[str, Any]) -> None:
    a, ua = mondo["a"], mondo["ua"]
    istanza = uuid.uuid4()
    did = _ins(app_dsn, a, ua, istanza)
    svuota_dispositivi_riusati_di_prova(schema)  # righe duplicate dei test precedenti del modulo
    migrate.run(schema, "downgrade", "0018")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0018",)
        assert (
            c.execute("SELECT 1 FROM pg_indexes WHERE indexname = 'device_istanza_attiva_key'").fetchone()
            is None
        )
        assert c.execute("SELECT 1 FROM pg_constraint WHERE conname = 'device_istanza_key'").fetchone()
        assert c.execute("SELECT id FROM device WHERE id = %s", (did,)).fetchone() == (did,)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.UniqueViolation):  # vincolo di 0017 di nuovo
        c.execute(INS, (uuid.uuid4(), a.id, ua, istanza, T0, T0))
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute("SELECT 1 FROM pg_indexes WHERE indexname = 'device_istanza_attiva_key'").fetchone()
        assert c.execute("SELECT id FROM device WHERE id = %s", (did,)).fetchone() == (did,)
    with come(app_dsn, a.id) as c:
        assert c.execute(REVOCA, (T0, did)).rowcount == 1
    _ins(app_dsn, a, ua, istanza)  # di nuovo ammessa
