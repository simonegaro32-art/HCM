"""Migrazione 0072: risultati temporanei delle statistiche e modelli di report (W-REP-007, W-REP-009; DEC-205, DEC-208; DoR M10 §8).
Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import Caso, schema  # noqa: F401
from tests.test_migrazione_0063 import scrivi
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
CHECK, PRIVILEGIO = psycopg.errors.CheckViolation, psycopg.errors.InsufficientPrivilege
ORA = datetime(2026, 10, 5, 9, tzinfo=UTC)
PRONTO: dict[str, Any] = {"result": "{}", "metric_version": "m10.1", "data_as_of": ORA}


def calcolo(dsn: str, k: Caso, **x: Any) -> uuid.UUID:
    i = uuid.uuid4()
    v = {
        "id": i, "tenant_id": k.m.az.id, "account_id": k.m.ua, "site_ids": [k.m.az.s1], "question": "{}",
        "created_at": ORA, "expires_at": ORA + timedelta(hours=1), **x,
    }  # fmt: skip
    scrivi(dsn, k, f"INSERT INTO report_run ({', '.join(v)}) VALUES ({', '.join(['%s'] * len(v))})", *v.values())  # fmt: skip
    return i


def modello(dsn: str, k: Caso, **x: Any) -> None:
    v = {"tenant_id": k.m.az.id, "account_id": k.m.ua, "template_kind": "direzionale", "label": "Mensile", "spec": "{}", "format": "pdf", **x}  # fmt: skip
    scrivi(dsn, k, f"INSERT INTO export_template ({', '.join(v)}) VALUES ({', '.join(['%s'] * len(v))})", *v.values())  # fmt: skip


def test_un_esito_solo_e_per_poco_tempo(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    storti: tuple[dict[str, Any], ...] = (
        {"result": "{}"}, {"metric_version": "x"}, {"site_ids": []}, {"label": " a"}, {"label": "a" * 61}, {"question": "[]"}, {**PRONTO, "result": "[]"},
        {"expires_at": ORA}, {"expires_at": ORA + timedelta(hours=25)},
    )  # fmt: skip
    for storto in storti:
        with pytest.raises(CHECK):
            calcolo(app_dsn, k, **storto)
    with pytest.raises(PRIVILEGIO):  # un errore lo scrive solo il lavoro
        calcolo(app_dsn, k, error_code="troppo_lento")
    pronto, attesa = calcolo(app_dsn, k, **PRONTO), calcolo(app_dsn, k)
    with pytest.raises(CHECK):
        scrivi(app_dsn, k, "UPDATE report_run SET error_code = 'altro' WHERE id = %s", attesa)
    scrivi(app_dsn, k, "UPDATE report_run SET error_code = 'troppo_lento' WHERE id = %s", attesa)
    for i in (pronto, attesa):  # un risultato, o un errore, non si riscrive
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            scrivi(app_dsn, k, "UPDATE report_run SET expires_at = expires_at WHERE id = %s", i)
    for colonna in ("question", "site_ids", "account_id"):
        with pytest.raises(PRIVILEGIO):
            scrivi(app_dsn, k, f"UPDATE report_run SET {colonna} = {colonna} WHERE id = %s", calcolo(app_dsn, k))  # fmt: skip


def test_modelli_con_nome_unico_e_azienda_separata(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    modello(app_dsn, k)
    with pytest.raises(psycopg.errors.UniqueViolation):
        modello(app_dsn, k, label="MENSILE")
    storti: tuple[dict[str, Any], ...] = ({"format": "docx"}, {"template_kind": "operativo"}, {"spec": "[]"}, {"label": ""})  # fmt: skip
    for storto in storti:
        with pytest.raises(CHECK):
            modello(app_dsn, k, **storto)
    with pytest.raises(PRIVILEGIO):
        scrivi(app_dsn, k, "UPDATE export_template SET account_id = account_id")
    assert scrivi(app_dsn, k, "UPDATE export_template SET format = 'csv'") == 1
    with come(app_dsn, k.m.az.id) as c:
        assert uno(c, "SELECT version FROM export_template") == (2,)
    calcolo(app_dsn, k)
    with come(app_dsn, azienda_nuova(schema).id) as c:
        for t in ("export_template", "report_run"):
            assert uno(c, f"SELECT count(*) FROM {t}") == (0,)
            assert c.execute(f"DELETE FROM {t}").rowcount == 0
    for sql in (
        "INSERT INTO export_template (tenant_id, account_id, template_kind, label, spec, format) VALUES (%s, %s, 'direzionale', 'x', '{}', 'pdf')",
        "INSERT INTO report_run (id, tenant_id, account_id, site_ids, question, created_at, expires_at) "
        "VALUES (gen_random_uuid(), %s, %s, ARRAY[gen_random_uuid()], '{}', now(), now() + interval '1 hour')",
    ):
        with come(app_dsn, azienda_nuova(schema).id) as c, pytest.raises(PRIVILEGIO):
            c.execute(sql, (k.m.az.id, k.m.ua))


def test_avanti_e_indietro(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    k = Caso(schema, app_dsn)
    calcolo(app_dsn, k)
    modello(app_dsn, k)
    with pytest.raises(Exception, match="downgrade 0072 rifiutato: esistono 1 modelli di report"):
        migrate.run(schema, "downgrade", "0071")
    assert versione(schema) == VERSIONE_TESTA
    scrivi(app_dsn, k, "DELETE FROM export_template")
    migrate.run(schema, "downgrade", "0071")  # i risultati temporanei non lo fermano
    with come(app_dsn, k.m.az.id) as c:
        assert uno(c, "SELECT to_regclass('report_run'), to_regclass('export_template')") == (None, None)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
