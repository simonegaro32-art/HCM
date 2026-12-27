"""Migrazione 0066: casi urgenti, storia, presenza e disponibilita (W-CHT-004…006; DEC-175…177; DoR M09 §5). Un caso nasce dal messaggio,
ha un responsabile solo, lo risolve lui e poi non cambia piu. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import importlib
import uuid
from datetime import timedelta
from typing import Any, get_args

import psycopg
import pytest

from hcm_backend import migrate, notifiche, urgenze_chat
from tests.account_ambiente import azienda_nuova, inserisci
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import PARTENZA, Caso, schema  # noqa: F401
from tests.test_migrazione_0063 import dispositivo, scrivi
from tests.test_migrazione_0065 import FERMO, RIFIUTO, conversazione, messaggio
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
M = importlib.import_module("hcm_backend.migrations.versions.0066_messaggi_urgenti")
CAMBIA = "UPDATE chat_urgent_case SET state = %s, assigned_account_id = %s, outcome = %s, changed_by = %s, changed_at = %s"


def urgente(schema: str, app_dsn: str) -> tuple[Caso, dict[str, Any]]:
    k = Caso(schema, app_dsn)
    mio = {"author_account_id": k.conti[0], "author_side": "operatore", "device_id": dispositivo(schema, k), "urgent": True}  # fmt: skip
    messaggio(app_dsn, k, conversazione(app_dsn, k), **mio)
    return k, mio


def test_elenchi_congelati() -> None:
    assert set(M.CATEGORIE) == set(get_args(notifiche.Categoria))
    assert set(M.CODICI) == set(get_args(notifiche.CodiceAvviso))
    assert M.ESITO_MASSIMO == urgenze_chat.ESITO_MASSIMO


def test_il_caso_nasce_dal_messaggio_e_segue_solo_i_passi_ammessi(schema: str, app_dsn: str) -> None:
    k, mio = urgente(schema, app_dsn)
    ua, collega = k.m.ua, inserisci(schema, k.m.az, "amministrativo", [k.m.az.s1])
    altrove = inserisci(schema, k.m.az, "amministrativo", [k.m.az.s2])
    individuale = conversazione(app_dsn, k, kind="individuale", office_account_id=ua)
    with pytest.raises(RIFIUTO):
        messaggio(app_dsn, k, individuale, **mio)
    with pytest.raises(RIFIUTO):  # l'ufficio non segna urgente
        messaggio(app_dsn, k, individuale, urgent=True)
    dopo = PARTENZA + timedelta(minutes=1)
    in_attesa: tuple[tuple[Any, ...], ...] = (
        ("in_carico", ua, None, None, dopo),  # da solo non si prende
        ("in_carico", altrove, None, ua, dopo), ("in_carico", k.conti[0], None, ua, dopo), ("in_carico", None, None, ua, dopo),
        ("in_attesa", None, None, ua, dopo), ("risolta", ua, "x", ua, dopo),
    )  # fmt: skip
    for no in in_attesa:
        with pytest.raises(RIFIUTO):
            scrivi(app_dsn, k, CAMBIA, *no)
    assert scrivi(app_dsn, k, CAMBIA, "in_carico", ua, None, ua, dopo) == 1
    in_carico: tuple[tuple[Any, ...], ...] = (
        ("in_carico", ua, None, collega, dopo), ("in_attesa", None, None, ua, dopo), ("risolta", ua, "x", collega, dopo),
        ("risolta", collega, "x", collega, dopo), ("risolta", ua, None, ua, dopo), ("risolta", ua, " x", ua, dopo),
        ("risolta", ua, "x" * 501, ua, dopo), ("in_carico", collega, "x", ua, dopo),
    )  # fmt: skip
    for no in in_carico:
        with pytest.raises(RIFIUTO):
            scrivi(app_dsn, k, CAMBIA, *no)
    assert scrivi(app_dsn, k, CAMBIA, "in_carico", collega, None, None, dopo) == 1
    assert scrivi(app_dsn, k, CAMBIA, "in_attesa", None, None, None, dopo) == 1
    assert scrivi(app_dsn, k, CAMBIA, "in_carico", collega, None, ua, dopo) == 1
    assert (
        scrivi(app_dsn, k, CAMBIA, "risolta", collega, "fatto", collega, PARTENZA) == 1
    )  # l'ora non torna indietro
    with pytest.raises(FERMO):
        scrivi(app_dsn, k, CAMBIA, "in_carico", ua, None, ua, dopo)
    with come(app_dsn, k.m.az.id) as c:
        assert uno(c, "SELECT version, resolved_at = changed_at, resolved_at FROM chat_urgent_case") == (6, True, dopo)  # fmt: skip
        passi = c.execute("SELECT kind FROM chat_urgent_event ORDER BY version").fetchall()
        assert [p for (p,) in passi] == ["aperta", "presa", "passata_da_sola", "rimasta_senza", "assegnata", "risolta"]  # fmt: skip
        assert uno(c, "SELECT state, count(*) FROM notification WHERE category = 'messaggio' GROUP BY 1") == ("risolto", 1)  # fmt: skip


def test_l_applicazione_non_crea_casi_ne_storia_e_niente_si_cancella(schema: str, app_dsn: str) -> None:
    k, _ = urgente(schema, app_dsn)
    for sql in (
        "INSERT INTO chat_urgent_case SELECT * FROM chat_urgent_case", "INSERT INTO chat_urgent_event SELECT * FROM chat_urgent_event",
        "UPDATE chat_urgent_case SET version = 9", "UPDATE chat_urgent_case SET opened_at = opened_at",
        "UPDATE chat_message SET urgent = false",
    ):  # fmt: skip
        with pytest.raises(FERMO):
            scrivi(app_dsn, k, sql)
    presenza = "INSERT INTO office_presence (tenant_id, account_id, site_id, heartbeat_at, active_at) VALUES (%s, %s, %s, %s, %s)"
    scrivi(app_dsn, k, presenza, k.m.az.id, k.m.ua, k.m.az.s1, PARTENZA, PARTENZA)
    scrivi(app_dsn, k, "INSERT INTO office_availability VALUES (%s, %s, true)", k.m.az.id, k.m.ua)
    for chi, dove, attiva in (
        (k.conti[0], k.m.az.s1, PARTENZA), (uuid.uuid4(), k.m.az.s1, PARTENZA),
        (inserisci(schema, k.m.az, "amministrativo", [k.m.az.s2]), k.m.az.s1, PARTENZA),
        (inserisci(schema, k.m.az, "amministrativo", [k.m.az.s1]), k.m.az.s1, PARTENZA + timedelta(seconds=1)),
    ):  # fmt: skip
        with pytest.raises(RIFIUTO):
            scrivi(app_dsn, k, presenza, k.m.az.id, chi, dove, PARTENZA, attiva)
    for dsn in (app_dsn, schema):  # nemmeno il proprietario
        for sql in ("UPDATE chat_urgent_event SET kind = 'presa'", *(f"DELETE FROM {t}" for t in M.NUOVE), *(f"TRUNCATE {t} CASCADE" for t in M.NUOVE)):  # fmt: skip
            with pytest.raises(FERMO):
                scrivi(dsn, k, sql)


def test_isolamento_ruoli_e_nessun_legame_con_le_visite(schema: str, app_dsn: str) -> None:
    k, _ = urgente(schema, app_dsn)
    altra = azienda_nuova(schema)
    for dsn in (app_dsn, schema):
        for chi in (altra.id, None):
            with come(dsn, chi) as x:
                assert [uno(x, f"SELECT count(*) FROM {t}") for t in M.NUOVE] == [(0,)] * 4
    with come(app_dsn, altra.id) as x:
        fatte = x.execute("UPDATE chat_urgent_case SET changed_at = now() WHERE tenant_id = %s", (k.m.az.id,))
        assert fatte.rowcount == 0
    with psycopg.connect(schema) as x:
        altri = x.execute(
            "SELECT grantee, table_name FROM information_schema.role_table_grants WHERE table_name = ANY(%s) "
            "AND grantee IN ('hcm_maintenance', 'hcm_retention', 'hcm_platform', 'PUBLIC')",
            (list(M.NUOVE),),
        ).fetchall()
        colonne = x.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = ANY(%s)", (list(M.NUOVE),)
        ).fetchall()
    assert altri == []
    assert not [n for (n,) in colonne if any(p in n for p in ("visit", "patient", "request", "occurrence"))]


def test_downgrade_rifiutato_con_urgenze_e_andata_e_ritorno(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    migrate.run(schema, "downgrade", "0065")
    assert versione(schema) == "0065"
    migrate.run(schema, "upgrade", "head")
    urgente(schema, app_dsn)
    with pytest.raises(Exception, match="downgrade 0066 rifiutato"):
        migrate.run(schema, "downgrade", "0065")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
