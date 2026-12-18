"""Migrazione 0018: stato del wipe sul dispositivo (W-SEC-007; REQ-SEC-007; DAT-019).

Ruolo applicativo reale (non proprietario, RLS). Ogni prova negativa ha il suo controllo positivo.
Il test di downgrade e risalita e l'ultimo del modulo.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.test_migrazione_0017 import T0, come, dispositivo
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
COLONNE = (
    "wipe_requested_at", "wipe_requested_by", "wipe_delivered_at", "wipe_ack_at", "wipe_result",
    "wipe_pending_count",
)  # fmt: skip
RICHIESTA = "UPDATE device SET wipe_requested_at = %s, wipe_requested_by = %s WHERE id = %s"
CONSEGNA = "UPDATE device SET wipe_delivered_at = %s WHERE id = %s"
CONFERMA = "UPDATE device SET wipe_ack_at = %s, wipe_result = %s, wipe_pending_count = %s WHERE id = %s"


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def mondo(schema: str, app_dsn: str) -> dict[str, Any]:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua = inserisci(schema, a, "operatore", [a.s1])
    adm = inserisci(schema, a, "amministrativo", [a.s1])
    ub = inserisci(schema, b, "operatore", [b.s1])
    return {"a": a, "b": b, "ua": ua, "adm": adm, "ub": ub, "d": dispositivo(app_dsn, a, ua)}


def _esegui(dsn: str, az: Azienda, sql: str, *par: Any) -> int:
    with come(dsn, az.id) as c:
        return c.execute(sql, par).rowcount


def _stato(dsn: str, az: Azienda, did: uuid.UUID) -> tuple[Any, ...]:
    with come(dsn, az.id) as c:
        r = c.execute(f"SELECT {', '.join(COLONNE)} FROM device WHERE id = %s", (did,)).fetchone()  # noqa: S608
    assert r is not None
    return tuple(r)


def _revoca(app_dsn: str, az: Azienda, did: uuid.UUID, motivo: str = "admin") -> None:
    assert (
        _esegui(
            app_dsn,
            az,
            "UPDATE device SET revoked_at = %s, revoked_reason = %s WHERE id = %s",
            T0,
            motivo,
            did,
        )
        == 1
    )


def test_colonne_vincoli_e_privilegi_coerenti_con_0017(schema: str) -> None:
    with come(schema) as c:
        cols = {
            r[0]: (r[1], r[2])
            for r in c.execute(
                "SELECT column_name, data_type, is_nullable FROM information_schema.columns "
                "WHERE table_name = 'device' AND column_name LIKE 'wipe_%'"
            )
        }
        assert set(cols) == set(COLONNE) and all(v[1] == "YES" for v in cols.values())
        fk = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'device_wipe_richiesta_fk'"
        ).fetchone()
        assert fk is not None and "(tenant_id, wipe_requested_by) REFERENCES account(tenant_id, id)" in fk[0]
        assert c.execute("SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname='device'")\
            .fetchone() == (True, True)  # fmt: skip
        assert c.execute("SELECT has_table_privilege('hcm_runtime', 'device', 'DELETE')").fetchone() == (
            False,
        )
        assert c.execute("SELECT has_table_privilege('hcm_runtime', 'device', 'UPDATE')").fetchone() == (
            True,
        )
        assert c.execute(
            "SELECT count(*) FROM information_schema.role_table_grants "
            "WHERE table_name = 'device' AND grantee = 'hcm_maintenance'"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT rolbypassrls, rolsuper FROM pg_roles WHERE rolname = 'hcm_runtime'"
        ).fetchone() == (False, False)


def test_ciclo_completo_richiesta_consegna_conferma(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, d, adm = mondo["a"], mondo["d"], mondo["adm"]
    assert _stato(app_dsn, a, d) == (None,) * 6
    assert _esegui(app_dsn, a, RICHIESTA, T0, adm, d) == 1
    assert _esegui(app_dsn, a, CONSEGNA, T0 + timedelta(minutes=1), d) == 1
    assert _esegui(app_dsn, a, CONFERMA, T0 + timedelta(minutes=2), "parziale_pendenti", 3, d) == 1
    assert _stato(app_dsn, a, d) == (
        T0, adm, T0 + timedelta(minutes=1), T0 + timedelta(minutes=2), "parziale_pendenti", 3
    )  # fmt: skip


def test_ciclo_sul_dispositivo_revocato_e_il_solo_cambio_ammesso(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, d, adm = mondo["a"], mondo["d"], mondo["adm"]
    _revoca(app_dsn, a, d)
    assert _esegui(app_dsn, a, RICHIESTA, T0, adm, d) == 1  # positivo: il wipe segue la revoca
    assert _esegui(app_dsn, a, CONSEGNA, T0, d) == 1
    assert _esegui(app_dsn, a, CONFERMA, T0, "completo", 0, d) == 1
    for sql in (
        "UPDATE device SET last_seen_at = last_seen_at + interval '1 hour' WHERE id = %s",
        "UPDATE device SET revoked_at = NULL, revoked_reason = NULL WHERE id = %s",
        "UPDATE device SET revoked_reason = 'user' WHERE id = %s",
        "UPDATE device SET app_instance_id = gen_random_uuid() WHERE id = %s",
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, (d,))


def test_dispositivo_revocato_congela_anche_una_colonna_futura(
    schema: str, app_dsn: str, mondo: dict[str, Any]
) -> None:
    a, d, adm = mondo["a"], mondo["d"], mondo["adm"]
    _revoca(app_dsn, a, d)
    with pytest.raises(psycopg.errors.CheckViolation), come(schema, a.id) as c:  # tutto annullato in uscita
        c.execute("ALTER TABLE device ADD COLUMN futura integer")
        c.execute(RICHIESTA, (T0, adm, d))  # positivo: le colonne wipe restano ammesse
        c.execute("UPDATE device SET futura = 1 WHERE id = %s", (d,))
    with come(schema, a.id) as c:  # controllo: lo schema non e cambiato
        assert not c.execute(
            "SELECT 1 FROM information_schema.columns WHERE table_name = 'device' AND column_name = 'futura'"
        ).fetchall()


def test_il_wipe_puo_precedere_la_revoca(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, d, adm = mondo["a"], mondo["d"], mondo["adm"]
    assert _esegui(app_dsn, a, RICHIESTA, T0, adm, d) == 1
    _revoca(app_dsn, a, d)  # revoca NULL -> valore con wipe gia richiesto
    assert _stato(app_dsn, a, d)[0] == T0


def test_negativo_azzerare_o_riscrivere_la_richiesta(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, d, adm = mondo["a"], mondo["d"], mondo["adm"]
    assert _esegui(app_dsn, a, RICHIESTA, T0, adm, d) == 1
    for sql, par in (
        ("UPDATE device SET wipe_requested_at = NULL, wipe_requested_by = NULL WHERE id = %s", (d,)),
        ("UPDATE device SET wipe_requested_at = %s WHERE id = %s", (T0 + timedelta(hours=1), d)),
        (RICHIESTA, (T0 + timedelta(hours=1), adm, d)),  # richiesta ripetuta
        ("UPDATE device SET wipe_requested_by = %s WHERE id = %s", (mondo["ua"], d)),
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, par)
    assert _stato(app_dsn, a, d)[:2] == (T0, adm)


def test_negativo_ordine_conferma_senza_richiesta_e_consegna_prima(
    app_dsn: str, mondo: dict[str, Any]
) -> None:
    a, d, adm = mondo["a"], mondo["d"], mondo["adm"]
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # consegna senza richiesta
        c.execute(CONSEGNA, (T0, d))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # conferma senza richiesta
        c.execute(CONFERMA, (T0, "completo", 0, d))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # richiesta incompleta
        c.execute("UPDATE device SET wipe_requested_at = %s WHERE id = %s", (T0, d))
    assert _esegui(app_dsn, a, RICHIESTA, T0, adm, d) == 1
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # conferma senza consegna
        c.execute(CONFERMA, (T0, "completo", 0, d))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # due passi in un UPDATE
        c.execute(
            "UPDATE device SET wipe_delivered_at = %s, wipe_ack_at = %s, wipe_result = 'completo', "
            "wipe_pending_count = 0 WHERE id = %s", (T0, T0, d),
        )  # fmt: skip
    assert _esegui(app_dsn, a, CONSEGNA, T0, d) == 1  # positivo: in ordine
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # consegna riscritta
        c.execute(CONSEGNA, (T0 + timedelta(hours=1), d))
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # consegna azzerata
        c.execute("UPDATE device SET wipe_delivered_at = NULL WHERE id = %s", (d,))


def test_negativo_conferma_incompleta_seconda_conferma_ed_esito(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, d, adm = mondo["a"], mondo["d"], mondo["adm"]
    _esegui(app_dsn, a, RICHIESTA, T0, adm, d)
    _esegui(app_dsn, a, CONSEGNA, T0, d)
    for sql, par in (
        ("UPDATE device SET wipe_ack_at = %s WHERE id = %s", (T0, d)),  # esito e conteggio insieme
        ("UPDATE device SET wipe_result = 'completo' WHERE id = %s", (d,)),
        (CONFERMA, (T0, "altro", 0, d)),  # esito fuori elenco
        (CONFERMA, (T0, "completo", -1, d)),
        (CONFERMA, (T0, "parziale_pendenti", 10001, d)),
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, par)
    assert _stato(app_dsn, a, d)[3:] == (None, None, None)
    assert _esegui(app_dsn, a, CONFERMA, T0, "parziale_pendenti", 10000, d) == 1  # positivo: estremo ammesso
    for par in ((T0 + timedelta(hours=1), "parziale_pendenti", 10000, d), (T0, "completo", 0, d)):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):  # seconda conferma
            c.execute(CONFERMA, par)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE device SET wipe_pending_count = 0 WHERE id = %s", (d,))


def test_negativo_altre_colonne_e_identita_restano_immutabili(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, d, adm = mondo["a"], mondo["d"], mondo["adm"]
    assert _esegui(
        app_dsn, a, "UPDATE device SET last_seen_at = %s WHERE id = %s", T0 + timedelta(hours=1), d
    )
    for sql, par in (
        ("UPDATE device SET app_instance_id = %s WHERE id = %s", (uuid.uuid4(), d)),
        ("UPDATE device SET account_id = %s WHERE id = %s", (adm, d)),
        ("UPDATE device SET created_at = %s WHERE id = %s", (T0 + timedelta(days=1), d)),
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, par)


def test_rls_isolamento_e_fk_dell_attore(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, b, d = mondo["a"], mondo["b"], mondo["d"]
    assert _esegui(app_dsn, b, RICHIESTA, T0, mondo["ub"], d) == 0  # B non vede il dispositivo di A
    with come(app_dsn) as c:  # senza contesto: nessuna riga
        assert c.execute(RICHIESTA, (T0, mondo["adm"], d)).rowcount == 0
    assert _stato(app_dsn, a, d) == (None,) * 6


def test_fk_attore_non_attraversa_le_aziende(app_dsn: str, mondo: dict[str, Any]) -> None:
    a, d = mondo["a"], mondo["d"]
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(RICHIESTA, (T0, mondo["ub"], d))  # account di un'altra azienda
    assert _esegui(app_dsn, a, RICHIESTA, T0, mondo["adm"], d) == 1  # positivo


def test_downgrade_e_risalita(schema: str, app_dsn: str, mondo: dict[str, Any]) -> None:
    a, d, adm = mondo["a"], mondo["d"], mondo["adm"]
    _esegui(app_dsn, a, RICHIESTA, T0, adm, d)
    migrate.run(schema, "downgrade", "0017")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0017",)
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns "
            "WHERE table_name = 'device' AND column_name LIKE 'wipe_%'"
        ).fetchone() == (0,)
        assert c.execute("SELECT id FROM device WHERE id = %s", (d,)).fetchone() == (
            d,
        )  # il dispositivo resta
    # trigger di 0017 ripristinato: un dispositivo revocato non cambia piu in nulla
    _revoca(app_dsn, a, d)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute("UPDATE device SET revoked_reason = 'user' WHERE id = %s", (d,))
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute("SELECT revoked_reason FROM device WHERE id = %s", (d,)).fetchone() == ("admin",)
        assert c.execute(f"SELECT {', '.join(COLONNE)} FROM device WHERE id = %s", (d,)).fetchone() == (  # noqa: S608
            (None,) * 6
        )
    assert _esegui(app_dsn, a, RICHIESTA, T0, adm, d) == 1  # il wipe e di nuovo registrabile
