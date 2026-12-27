"""Migrazione 0065: conversazioni, messaggi e letture (W-CHT-002, W-CHT-008, W-CHT-009, W-CHT-019; CA-CHT-008-01, CA-CHT-009-01; DEC-172, DEC-173;
DoR M09 §4). Un messaggio non si modifica e non si cancella nemmeno nel database, il numero lo da lui, scrive solo chi partecipa.
Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, inserisci
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import PARTENZA, Caso, schema  # noqa: F401
from tests.test_migrazione_0063 import dispositivo, scrivi
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
RIFIUTO = (psycopg.errors.CheckViolation, psycopg.errors.ForeignKeyViolation, psycopg.errors.UniqueViolation)
FERMO = (psycopg.errors.InsufficientPrivilege, psycopg.errors.RaiseException, psycopg.errors.ObjectNotInPrerequisiteState)  # fmt: skip
TABELLE = ("conversation", "chat_message", "conversation_read_cursor")


def _riga(dsn: str, k: Caso, tabella: str, base: dict[str, Any]) -> None:
    scrivi(
        dsn,
        k,
        f"INSERT INTO {tabella} ({', '.join(base)}) VALUES ({', '.join(['%s'] * len(base))})",
        *base.values(),
    )


def conversazione(dsn: str, k: Caso, **x: Any) -> uuid.UUID:
    i = uuid.uuid4()
    base = {
        "id": i,
        "tenant_id": k.m.az.id,
        "site_id": k.m.az.s1,
        "kind": "sede",
        "operator_id": k.m.ops[0],
        **x,
    }
    _riga(dsn, k, "conversation", base)
    return i


def messaggio(dsn: str, k: Caso, c: uuid.UUID, **x: Any) -> None:
    base = {
        "tenant_id": k.m.az.id, "site_id": k.m.az.s1, "conversation_id": c, "author_account_id": k.m.ua, "author_side": "ufficio",
        "body": "ciao", "client_message_id": uuid.uuid4(), "written_at": PARTENZA, "sent_at": PARTENZA, **x,
    }  # fmt: skip
    _riga(dsn, k, "chat_message", base)


def test_forma_unicita_e_chi_puo_scrivere(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    d = dispositivo(schema, k)
    c = conversazione(app_dsn, k)
    i = conversazione(app_dsn, k, kind="individuale", office_account_id=k.m.ua)
    storte: tuple[dict[str, Any], ...] = (
        {}, {"kind": "individuale", "office_account_id": k.m.ua}, {"kind": "individuale"}, {"kind": "gruppo"},
        {"kind": "sede", "operator_id": k.m.ops[1], "office_account_id": k.m.ua},
        {"kind": "individuale", "office_account_id": k.conti[1]},  # un operatore non e l'ufficio
    )  # fmt: skip
    for no in storte:
        with pytest.raises(RIFIUTO):
            conversazione(app_dsn, k, **no)
    collega = inserisci(schema, k.m.az, "amministrativo", [k.m.az.s1])
    altrove = inserisci(schema, k.m.az, "amministrativo", [k.m.az.s2])
    mio = {"author_account_id": k.conti[0], "author_side": "operatore", "device_id": d}
    messaggio(app_dsn, k, c, **mio)
    messaggio(app_dsn, k, c, author_account_id=collega)
    messaggio(app_dsn, k, i)
    altre: tuple[tuple[uuid.UUID, dict[str, Any]], ...] = (
        (c, {**mio, "author_account_id": k.conti[1]}),  # l'altro operatore
        (c, {**mio, "author_side": "ufficio", "device_id": None}),
        (c, {**mio, "device_id": None}),
        (c, {"device_id": d}),
        (c, {"author_side": "operatore", "device_id": d}),
        (c, {"author_account_id": altrove}),
        (i, {"author_account_id": collega}),  # individuale: solo i due
        (c, {"body": ""}), (c, {"body": " x"}), (c, {"body": "x" * 2001}),
        (c, {"written_at": PARTENZA + timedelta(seconds=1)}),
        (c, {"site_id": k.m.az.s2}), (uuid.uuid4(), {}),
    )  # fmt: skip
    for dove, storto in altre:
        with pytest.raises(RIFIUTO):
            messaggio(app_dsn, k, dove, **storto)
    stesso = uuid.uuid4()
    messaggio(app_dsn, k, c, client_message_id=stesso)
    with pytest.raises(psycopg.errors.UniqueViolation):
        messaggio(app_dsn, k, i, client_message_id=stesso)
    with come(app_dsn, k.m.az.id) as x:
        righe = x.execute(
            "SELECT sequence FROM chat_message WHERE conversation_id = %s ORDER BY 1", (c,)
        ).fetchall()
        assert [r[0] for r in righe] == [1, 2, 3]  # i rifiutati non lasciano buchi
        assert uno(x, f"SELECT last_sequence FROM conversation WHERE id = '{c}'") == (3,)


def test_ca_cht_008_nessuna_modifica_nessuna_cancellazione(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    c = conversazione(app_dsn, k)
    messaggio(app_dsn, k, c)
    _riga(
        app_dsn,
        k,
        "conversation_read_cursor",
        {"tenant_id": k.m.az.id, "conversation_id": c, "account_id": k.m.ua, "last_seen_sequence": 1},
    )
    for sql in (
        "UPDATE chat_message SET body = 'altro'", "UPDATE chat_message SET sent_at = sent_at",
        "UPDATE conversation SET last_sequence = 9", "UPDATE conversation SET operator_id = operator_id",
        *(f"DELETE FROM {t}" for t in TABELLE), *(f"TRUNCATE {t} CASCADE" for t in TABELLE),
    ):  # fmt: skip
        for dsn in (app_dsn, schema):  # nemmeno il proprietario
            with pytest.raises(FERMO):
                scrivi(dsn, k, sql)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        messaggio(app_dsn, k, c, sequence=7)


def test_la_lettura_non_torna_indietro_e_non_va_oltre(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    c = conversazione(app_dsn, k)
    for _ in range(3):
        messaggio(app_dsn, k, c)
    base = {"tenant_id": k.m.az.id, "conversation_id": c, "account_id": k.m.ua}
    with pytest.raises(psycopg.errors.CheckViolation):
        _riga(app_dsn, k, "conversation_read_cursor", {**base, "last_seen_sequence": 4})
    _riga(app_dsn, k, "conversation_read_cursor", {**base, "last_seen_sequence": 2})
    for no in (1, 4):
        with pytest.raises(psycopg.errors.CheckViolation):
            scrivi(app_dsn, k, "UPDATE conversation_read_cursor SET last_seen_sequence = %s", no)
    assert scrivi(app_dsn, k, "UPDATE conversation_read_cursor SET last_seen_sequence = 3") == 1


def test_ca_cht_009_isolamento_e_ruoli_senza_accesso(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    c = conversazione(app_dsn, k)
    messaggio(app_dsn, k, c)
    altra = azienda_nuova(schema)
    for dsn in (app_dsn, schema):
        for chi in (altra.id, None):
            with come(dsn, chi) as x:
                assert [uno(x, f"SELECT count(*) FROM {t}") for t in TABELLE] == [(0,)] * 3
    with come(app_dsn, altra.id) as x, pytest.raises((psycopg.errors.InsufficientPrivilege, *RIFIUTO)):
        x.execute(
            "INSERT INTO chat_message (tenant_id, site_id, conversation_id, author_account_id, author_side, body, client_message_id, "
            "written_at, sent_at) VALUES (%s, %s, %s, %s, 'ufficio', 'x', gen_random_uuid(), now(), now())",
            (k.m.az.id, k.m.az.s1, c, k.m.ua),
        )
    with psycopg.connect(schema) as x:
        altri = x.execute(
            "SELECT grantee, table_name, privilege_type FROM information_schema.role_table_grants WHERE table_name = ANY(%s) "
            "AND grantee IN ('hcm_maintenance', 'hcm_retention', 'hcm_platform', 'PUBLIC')",
            (list(TABELLE),),
        ).fetchall()
        colonne = x.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ANY(%s)", (list(TABELLE),)
        ).fetchall()
    assert altri == []
    # REQ-CHT-009: nessun legame con visite, pazienti o richieste
    assert not [n for (n,) in colonne if any(p in n for p in ("visit", "patient", "request", "occurrence"))]


def test_downgrade_rifiutato_con_messaggi_e_andata_e_ritorno(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    migrate.run(schema, "downgrade", "0064")
    assert versione(schema) == "0064"
    migrate.run(schema, "upgrade", "head")
    k = Caso(schema, app_dsn)
    messaggio(app_dsn, k, conversazione(app_dsn, k))
    with pytest.raises(Exception, match="downgrade 0065 rifiutato"):
        migrate.run(schema, "downgrade", "0064")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
