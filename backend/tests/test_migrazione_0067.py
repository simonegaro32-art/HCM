"""Migrazione 0067: annunci e aperture (W-CHT-010, W-CHT-011, W-CHT-012; DEC-178…180; DoR M09 §6). Un annuncio pubblicato si puo solo
archiviare, una volta; l'apertura e una per operatore e puo solo anticiparsi. Ruolo applicativo, dati SINTETICI."""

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
from tests.test_migrazione_0063 import scrivi
from tests.test_migrazione_0065 import FERMO, RIFIUTO, _riga
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
TABELLE = ("announcement", "announcement_view")
ORA = timedelta(hours=1)


def annuncio(dsn: str, k: Caso, **x: Any) -> uuid.UUID:
    i = uuid.uuid4()
    _riga(dsn, k, "announcement", {
        "id": i, "tenant_id": k.m.az.id, "site_id": k.m.az.s1, "author_account_id": k.m.ua, "client_announcement_id": uuid.uuid4(),
        "title": "Riunione", "body": "Alle 15", "published_at": PARTENZA, **x,
    })  # fmt: skip
    return i


def apertura(dsn: str, k: Caso, i: uuid.UUID, **x: Any) -> None:
    _riga(dsn, k, "announcement_view", {
        "tenant_id": k.m.az.id, "announcement_id": i, "account_id": k.conti[0], "first_opened_at": PARTENZA + ORA,
        "received_at": PARTENZA + 2 * ORA, **x,
    })  # fmt: skip


def test_forma_e_chi_puo_pubblicare(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    altrove = inserisci(schema, k.m.az, "amministrativo", [k.m.az.s2])
    annuncio(app_dsn, k, expires_at=PARTENZA + ORA, body="riga\nriga")
    storti: tuple[dict[str, Any], ...] = (
        {"title": ""}, {"title": " x"}, {"title": "a\nb"}, {"title": "x" * 121}, {"body": ""}, {"body": "x "}, {"body": "x" * 4001},
        {"expires_at": PARTENZA}, {"author_account_id": k.conti[0]}, {"author_account_id": altrove},
        {"site_id": uuid.uuid4()},
    )  # fmt: skip
    for storto in storti:
        with pytest.raises(RIFIUTO):
            annuncio(app_dsn, k, **storto)
    stesso = uuid.uuid4()
    annuncio(app_dsn, k, client_announcement_id=stesso)
    with pytest.raises(psycopg.errors.UniqueViolation):
        annuncio(app_dsn, k, client_announcement_id=stesso)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        annuncio(app_dsn, k, version=2)


def test_ca_cht_012_si_puo_solo_archiviare_una_volta(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    i = annuncio(app_dsn, k, expires_at=PARTENZA + 5 * ORA)
    apertura(app_dsn, k, i)
    for sql in (
        "UPDATE announcement SET title = 'altro'", "UPDATE announcement SET body = body", "UPDATE announcement SET expires_at = NULL",
        "UPDATE announcement SET version = version + 1",
        *(f"DELETE FROM {t}" for t in TABELLE), *(f"TRUNCATE {t} CASCADE" for t in TABELLE),
    ):  # fmt: skip
        for dsn in (app_dsn, schema):  # nemmeno il proprietario
            with pytest.raises(FERMO):
                scrivi(dsn, k, sql)
    chiudi = "UPDATE announcement SET archived_at = %s, archived_by = %s, version = version + %s"
    with pytest.raises(FERMO):
        scrivi(app_dsn, k, chiudi, PARTENZA + ORA, k.m.ua, 2)
    for quando, chi in (
        (PARTENZA + ORA, None), (PARTENZA + ORA, k.conti[0]), (PARTENZA - ORA, k.m.ua), (PARTENZA + 5 * ORA, k.m.ua),
    ):  # fmt: skip
        with pytest.raises(RIFIUTO):
            scrivi(app_dsn, k, chiudi, quando, chi, 1)
    with pytest.raises(FERMO):  # archiviando non si ritocca il testo
        scrivi(schema, k, chiudi + ", title = 'altro'", PARTENZA + ORA, k.m.ua, 1)
    assert scrivi(app_dsn, k, chiudi, PARTENZA + ORA, k.m.ua, 1) == 1
    with pytest.raises(FERMO):
        scrivi(app_dsn, k, chiudi, PARTENZA + 2 * ORA, k.m.ua, 1)
    with pytest.raises(FERMO):
        scrivi(
            app_dsn,
            k,
            "UPDATE announcement SET archived_at = NULL, archived_by = NULL, version = version + 1",
        )


def test_ca_cht_011_una_apertura_per_operatore(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    i = annuncio(app_dsn, k)
    for storto in (
        {"account_id": k.m.ua}, {"first_opened_at": PARTENZA - ORA}, {"first_opened_at": PARTENZA + 3 * ORA}, {"announcement_id": uuid.uuid4()},
    ):  # fmt: skip
        with pytest.raises(RIFIUTO):
            apertura(app_dsn, k, i, **storto)
    apertura(app_dsn, k, i)
    with pytest.raises(psycopg.errors.UniqueViolation):
        apertura(app_dsn, k, i)
    apertura(app_dsn, k, i, account_id=k.conti[1])
    cambia = "UPDATE announcement_view SET first_opened_at = %s"
    for no in (PARTENZA + 2 * ORA, PARTENZA + ORA, PARTENZA - ORA):
        with pytest.raises(RIFIUTO):
            scrivi(app_dsn, k, cambia, no)
    assert scrivi(app_dsn, k, cambia, PARTENZA) == 2
    with pytest.raises(FERMO):
        scrivi(app_dsn, k, "UPDATE announcement_view SET account_id = account_id")


def test_isolamento_e_ruoli_senza_accesso(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    apertura(app_dsn, k, annuncio(app_dsn, k))
    altra = azienda_nuova(schema)
    for dsn in (app_dsn, schema):
        for chi in (altra.id, None):
            with come(dsn, chi) as x:
                assert [uno(x, f"SELECT count(*) FROM {t}") for t in TABELLE] == [(0,)] * 2
    with come(app_dsn, altra.id) as x, pytest.raises((psycopg.errors.InsufficientPrivilege, *RIFIUTO)):
        x.execute(
            "INSERT INTO announcement (tenant_id, site_id, author_account_id, client_announcement_id, title, body, published_at) "
            "VALUES (%s, %s, %s, gen_random_uuid(), 'x', 'x', now())",
            (k.m.az.id, k.m.az.s1, k.m.ua),
        )
    with psycopg.connect(schema) as x:
        altri = x.execute(
            "SELECT grantee, table_name, privilege_type FROM information_schema.role_table_grants WHERE table_name = ANY(%s) "
            "AND grantee IN ('hcm_maintenance', 'hcm_retention', 'hcm_platform', 'PUBLIC')",
            (list(TABELLE),),
        ).fetchall()
    assert altri == []


def test_downgrade_rifiutato_con_annunci_e_andata_e_ritorno(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    migrate.run(schema, "downgrade", "0066")
    assert versione(schema) == "0066"
    migrate.run(schema, "upgrade", "head")
    k = Caso(schema, app_dsn)
    annuncio(app_dsn, k)
    with pytest.raises(Exception, match="downgrade 0067 rifiutato"):
        migrate.run(schema, "downgrade", "0066")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
