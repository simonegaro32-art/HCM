"""Ricorrenze via API (W-ECO-001/002/003, W-OPT-011, W-OPT-012; CA-OPT-011-01, CA-OPT-012-01, CA-ECO-001-01; TV-OPT-011/012,
SC-03-08, SC-03-09; DEC-133...135): programma di 30 giorni, ultima settimana senza turni, import e riesame; operatore abituale
dalla storia della serie. Sessioni reali, ruolo applicativo, RLS FORCE. Dati SINTETICI, tempi della matrice finta."""

# ruff: noqa: E501 (righe lunghe nei test; fixture importate)
from __future__ import annotations

from collections import Counter
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import xlsx
from tests.account_ambiente import Azienda
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import cerca, conferma, mondo, richiesta_pianificabile, turno
from tests.richieste_ambiente import riga
from tests.test_riesame_api import amb, az, entra, occorrenze, proposte, pubblicati, riesamina
from tests.xlsx_ambiente import costruisci

__all__ = ["amb", "az", "pubblicati"]
pytestmark = pytest.mark.db
LUN = date(2030, 6, 3)


def _giorni(n: int) -> list[str]:
    return [(LUN + timedelta(days=k)).isoformat() for k in range(n)]


def _ogni_giorno(amb: Amb, m: SimpleNamespace, n: int) -> tuple[str, list[dict[str, Any]]]:
    r = riga(
        m.svc,
        recurrence={"weekdays": [1, 2, 3, 4, 5, 6, 7], "start_date": LUN.isoformat(), "occurrence_count": n},
    )
    del r["requested_date"]
    return richiesta_pianificabile(amb, m, r)


def _importa(amb: Amb, m: SimpleNamespace, giorni: list[str]) -> None:
    """Il file Excel dei turni, come lo carica l'Amministrativo: tutti gli operatori, dalle 8 alle 18."""
    codici = [r[0] for r in amb.righe(m.az, "SELECT code FROM operator ORDER BY code")]
    righe = [
        ["Codice operatore", "Data", "Inizio", "Fine", "Tipo"],
        *([c, g, "08:00", "18:00", "lavoro"] for c in codici for g in giorni),
    ]
    r = amb.client.post(
        amb.s(m.az, m.sede, "shift-imports"),
        headers={**m.h, "Content-Type": xlsx.TIPO_XLSX},
        params={"coverage_start": giorni[0], "coverage_end": giorni[-1]},
        content=costruisci(righe),
    )
    assert r.status_code == 201, r.text
    c = amb.client.post(
        amb.s(m.az, m.sede, "shift-imports", r.json()["id"], "confirm"),
        headers=m.h,
        json={"base": r.json()["base"], "accept_removals": False},
    )
    assert c.status_code == 200, c.text


def _operatori(p: dict[str, Any]) -> Counter[str]:
    return Counter(a["operator_id"] for c in p["changes"] for a in c["assignments"])


def test_ca_opt_012_trenta_giorni_ultima_settimana_in_attesa_poi_proposta(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    g = _giorni(30)
    m = mondo(amb, az, operatori=2, giorni=tuple(g[:23]))
    rid, occ = _ogni_giorno(amb, m, 30)
    assert [o["intended_date"] for o in occ] == g
    r = cerca(amb, m, request_id=rid)
    assert r.status_code == 200, r.text
    j = r.json()
    [p] = j["proposals"]
    assert {c["occurrence_id"] for c in p["changes"]} == {o["id"] for o in occ[:23]}  # ben oltre sette giorni
    assert list(_operatori(p).values()) == [23]  # sempre la stessa persona
    assert {(x["occurrence_id"], x["result_class"], *x["codes"]) for x in j["uncovered"]} == {
        (o["id"], "DATA_UNAVAILABLE", "turni_mancanti") for o in occ[23:]
    }
    # si conferma quello che c'e; il resto aspetta
    c = conferma(amb, m, p)
    assert c.status_code == 200 and len(c.json()["visits"]) == 23, c.text
    prima = datetime(2030, 6, 1, 8, tzinfo=UTC)
    entra(amb, m, prima)
    stato, esito = riesamina(amb, m, prima, monkeypatch)
    assert (stato, esito["esaminate"], esito["proposte"]) == ("completato", 7, 0)
    ultime = occorrenze(amb, m, rid)[23:]
    assert {(o["planning_state"], *o["pending_reasons"]) for o in ultime} == {
        ("da_pianificare", "turni_mancanti")
    }
    assert amb.righe(az, "SELECT count(*) FROM visit") == [
        (23,)
    ]  # nessuna conferma su turni che non si conoscono

    # arrivano i turni: il riesame propone le ultime, con la stessa persona, e non conferma nulla
    _importa(amb, m, g[23:])
    dopo = prima + timedelta(minutes=30)
    entra(amb, m, dopo)
    stato, esito = riesamina(amb, m, dopo, monkeypatch)
    assert stato == "completato" and esito["esaminate"] == 7
    abituale = set(_operatori(p))
    for o in occorrenze(amb, m, rid)[23:]:
        assert (o["planning_state"], o["pending_reasons"]) == ("da_pianificare", [])
        primo = min(proposte(amb, m, o["id"]), key=lambda x: x["rank"])
        d = amb.client.get(amb.s(az, m.sede, "planning", "proposals", primo["id"]), headers=m.h).json()
        assert set(_operatori(d)) == abituale
    assert amb.righe(az, "SELECT count(*) FROM visit") == [(23,)]


def test_ca_opt_011_l_abituale_viene_dalla_storia_della_stessa_serie(amb: Amb, az: Azienda) -> None:
    g = _giorni(8)
    m = mondo(amb, az, operatori=2, giorni=())
    a, b = sorted(m.ops, key=lambda x: x.int)
    for giorno in g[:3]:
        turno(amb.owner, az, m.sede, b, m.d, giorno)
    rid, occ = _ogni_giorno(amb, m, 8)
    p = cerca(amb, m, request_id=rid).json()["proposals"][0]
    assert _operatori(p) == {str(b): 3} and conferma(amb, m, p).status_code == 200
    for giorno in g[3:]:
        turno(amb.owner, az, m.sede, a, m.d, giorno)
    for giorno in g[3:7]:
        turno(amb.owner, az, m.sede, b, m.d, giorno)
    # b: 3 fatte e 4 possibili; a: 5 possibili. L'ultimo giorno b non c'e
    p = cerca(amb, m, request_id=rid).json()["proposals"][0]
    assert _operatori(p) == {str(b): 4, str(a): 1}
    # una visita per volta: la stessa preferenza
    uno = cerca(amb, m, occurrence_id=occ[3]["id"]).json()["proposals"]
    assert uno and all(_operatori(x) == {str(b): 1} for x in uno)
    # una richiesta singola per lo stesso paziente non eredita la preferenza della serie
    _, [singola] = richiesta_pianificabile(
        amb, m, riga(m.svc, requested_date=g[3], window={"start": "13:00", "end": "14:00", "mode": "inizio"})
    )
    altra = cerca(amb, m, occurrence_id=singola["id"]).json()["proposals"][0]
    assert _operatori(altra) == {str(a): 1}  # a pari costo il primo in elenco, come sempre


def test_giorno_senza_nessuno_dentro_un_file_confermato_e_conosciuto(amb: Amb, az: Azienda) -> None:
    """La sede carica i turni da lunedi a mercoledi e il martedi non lavora nessuno: il martedi non e «senza turni»."""
    m = mondo(amb, az, operatori=1, giorni=())
    g = _giorni(4)
    rid, occ = _ogni_giorno(amb, m, 4)
    codici = [r[0] for r in amb.righe(m.az, "SELECT code FROM operator ORDER BY code")]
    righe = [
        ["Codice operatore", "Data", "Inizio", "Fine", "Tipo"],
        *([codici[0], x, "08:00", "18:00", "lavoro"] for x in (g[0], g[2])),
    ]

    def esiti() -> dict[str, tuple[str, bool]]:
        j = cerca(amb, m, request_id=rid).json()
        return {
            x["occurrence_id"]: (x["result_class"], "turni_mancanti" in x["codes"]) for x in j["uncovered"]
        }

    r = amb.client.post(
        amb.s(m.az, m.sede, "shift-imports"),
        headers={**m.h, "Content-Type": xlsx.TIPO_XLSX},
        params={"coverage_start": g[0], "coverage_end": g[2]},
        content=costruisci(righe),
    )
    assert r.status_code == 201, r.text
    # la sola anteprima non dice niente
    assert esiti() == {o["id"]: ("DATA_UNAVAILABLE", True) for o in occ}
    c = amb.client.post(
        amb.s(m.az, m.sede, "shift-imports", r.json()["id"], "confirm"),
        headers=m.h,
        json={"base": r.json()["base"], "accept_removals": False},
    )
    assert c.status_code == 200, c.text
    trovati = esiti()
    assert set(trovati) == {occ[1]["id"], occ[3]["id"]}
    assert trovati[occ[1]["id"]][0] != "DATA_UNAVAILABLE" and not trovati[occ[1]["id"]][1]
    assert trovati[occ[3]["id"]] == ("DATA_UNAVAILABLE", True)  # giovedi: fuori dal periodo del file
