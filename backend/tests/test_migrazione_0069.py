"""Migrazione 0069: parole da cercare in messaggi, annunci e file (W-CHT-020; DEC-185…188; DoR M09 §8). Dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import uuid

import psycopg
import pytest

from hcm_backend import migrate
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import Caso, schema  # noqa: F401
from tests.test_migrazione_0063 import scrivi
from tests.test_migrazione_0065 import FERMO, RIFIUTO, conversazione, messaggio
from tests.test_migrazione_0067 import annuncio
from tests.test_migrazione_0068 import file, manda
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db


def indice(dsn: str, k: Caso, f: uuid.UUID, testo: str = "", esito: str = "completo") -> None:
    scrivi(
        dsn, k, "INSERT INTO tec_indice_allegato (allegato_id, tenant_id, testo, esito) VALUES (%s, %s, %s, %s)",
        f, k.m.az.id, testo, esito,
    )  # fmt: skip


def test_parole_senza_accenti_maiuscole_e_segni(schema: str, app_dsn: str) -> None:
    casi = {
        "L'ascensore è ROTTO, più volte!": ["l", "ascensore", "e", "rotto", "piu", "volte"],
        "tel. 02-1234 (Lambrate)": ["tel", "02", "1234", "lambrate"],
        "perche\u0301 \ufb01ne \u00a0 perché": ["perche", "fine"],
        "&|!:*()<-> \\ '": [],
        "Straße 東京 😀": ["straße", "東京"],
        "x" * 50: ["x" * 40],
        "": [],
    }
    with psycopg.connect(app_dsn) as c:
        for testo, attese in casi.items():
            assert set(uno(c, "SELECT ricerca_parole(%s)", testo)[0]) == set(attese), testo
        # qualunque parola uscita da qui e una tsquery valida
        assert uno(c, "SELECT bool_and(ricerca_vettore(p) @@ CAST(p || ':*' AS tsquery)) FROM unnest(ricerca_parole(%s)) p", "L'ascensore è ROTTO 東京 02-12") == (True,)  # fmt: skip


def test_vettori_calcolati_dal_database_e_forma_dell_indice(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    c = conversazione(app_dsn, k)
    messaggio(app_dsn, k, c, body="Il citofòno non va")
    f = file(app_dsn, k, original_name="Turni_Maggio.pdf")
    with come(app_dsn, k.m.az.id) as t:
        assert uno(t, "SELECT count(*) FROM chat_message WHERE ricerca @@ 'citofono'::tsquery") == (1,)
        assert uno(t, "SELECT count(*) FROM communication_file WHERE ricerca @@ 'maggio & turni & pdf'::tsquery") == (1,)  # fmt: skip
    with pytest.raises(psycopg.errors.GeneratedAlways):
        scrivi(app_dsn, k, "UPDATE tec_indice_allegato SET ricerca = ''")
    for testo, esito in (
        ("parole", "in_corso"),
        ("parole", "vuoto"),
        ("parole", "non_leggibile"),
        ("", "altro"),
    ):
        with pytest.raises(RIFIUTO):
            indice(app_dsn, k, f, testo, esito)
    indice(app_dsn, k, f, "parole lette", "parziale")


def test_un_annuncio_si_archivia_e_il_resto_non_si_tocca(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    n = annuncio(app_dsn, k)
    archivia = "version = version + 1, archived_at = published_at + interval '1 minute', archived_by = author_account_id"
    for altro in (", title = 'altro'", ", body = 'altro'"):
        with pytest.raises(FERMO):
            scrivi(app_dsn, k, f"UPDATE announcement SET {archivia}{altro} WHERE id = %s", n)
    assert scrivi(app_dsn, k, f"UPDATE announcement SET {archivia} WHERE id = %s", n) == 1


def test_ruoli_senza_accesso_alle_funzioni(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for ruolo in ("hcm_maintenance", "hcm_retention", "hcm_platform"):
            for nome in ("ricerca_parole", "ricerca_vettore"):
                assert uno(c, f"SELECT has_function_privilege('{ruolo}', '{nome}(text)', 'EXECUTE')") == (
                    False,
                )


def test_andata_e_ritorno_senza_testi_dei_file(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    k = Caso(schema, app_dsn)
    f = file(app_dsn, k)
    manda(app_dsn, k, conversazione(app_dsn, k), 1, f, testo="Suona il campanello")
    indice(app_dsn, k, f, "testo letto dal file")
    migrate.run(schema, "downgrade", "0068")
    assert versione(schema) == "0068"
    with come(schema, k.m.az.id) as t:
        assert uno(t, "SELECT count(*) FROM tec_indice_allegato") == (0,)
        assert uno(t, "SELECT count(*) FROM chat_message") == (1,)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, k.m.az.id) as t:
        assert uno(t, "SELECT count(*) FROM chat_message WHERE ricerca @@ 'campanello'::tsquery") == (1,)
    _pulisci(schema)
