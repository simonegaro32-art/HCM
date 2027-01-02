"""Statistiche: confronto fra periodi e fra sedi, andamento nel tempo (W-REP-006, W-REP-002...005; CA-REP-006-01; TV-REP-006;
HCM-11 §9 STAT-012...014; DEC-202, DEC-203; DoR M10 §7). Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import random
import uuid
from datetime import date, datetime, timedelta
from itertools import pairwise
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import indicatori, statistiche, statistiche_report
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import Amb, D
from tests.pian_ambiente import mondo
from tests.risorse_ambiente import Giro, Risorse, Visita, semina_risorse
from tests.statistiche_ambiente import ROMA, Fatto, Tentativo, istante, semina
from tests.test_statistiche_api import chiedi
from tests.test_statistiche_economia_api import KM, ORA, RICAVO, e04, prezzi
from tests.variazioni_ambiente import amb, az  # noqa: F401

T = Tentativo
G = date(2026, 10, 5)  # lunedi
OTTO = [("lavoro", 8.0, 16.0)]


@pytest.fixture
def m(amb: Amb, az: Azienda) -> SimpleNamespace:
    return mondo(amb, az, giorni=())


@pytest.fixture(autouse=True)
def subito(monkeypatch: pytest.MonkeyPatch) -> None:
    """Qui si provano i numeri: anche le domande lunghe rispondono subito. La coda e in `test_statistiche_report_api.py`."""
    monkeypatch.setattr(statistiche_report.ServizioReport, "giorni_subito", 10_000)
    monkeypatch.setattr(statistiche_report.ServizioReport, "parti_subito", 31)


def esito(amb: Amb, m: Any, h: Any = None, **corpo: Any) -> dict[str, Any]:
    r = chiedi(amb, m.az, h or m.h, **corpo)
    assert r.status_code == 200, r.text
    x: dict[str, Any] = r.json()
    return x


def adesso(amb: Amb, m: Any) -> date:
    """Oggi per il server di prova, che ha un orologio suo."""
    return datetime.fromisoformat(esito(amb, m)["data_as_of"]).astimezone(ROMA).date()


def valori(parte: dict[str, Any]) -> dict[str, Any]:
    return {f"{x['metric_key'].removeprefix('KPI-')} {x['measure']}": x["value"] for x in parte["results"]}


def confrontabili(risposta: dict[str, Any]) -> list[dict[str, Any]]:
    return [x for x in risposta["results"] if x["metric_key"] in indicatori.CONFRONTABILI]


def ottobre_a_caso(m: Any) -> tuple[list[Fatto], Risorse]:
    caso = random.Random(41)  # noqa: S311
    fatti = [
        Fatto(
            G + timedelta(days=caso.randrange(-10, 26)),
            [T(caso.choice(["completata", "completata", "annullata", "interrotta", "non_eseguita"]), ritardo=caso.randrange(-5, 30))],
            sede=caso.choice([m.sede, m.az.s2]),
        )
        for _ in range(60)
    ]  # fmt: skip
    giorni = [G + timedelta(days=i) for i in range(0, 20, 3)]
    risorse = Risorse(
        turni=[("a", g, OTTO) for g in giorni],
        giri=[Giro(g, 9, [Visita(45, esito="completata")], [(20, 5, 8000), (10, 5, 4000)]) for g in giorni],
    )
    return fatti, risorse


# --- ogni parte e la stessa domanda fatta da sola ---


@pytest.mark.db
def test_ogni_parte_e_uguale_alla_domanda_fatta_da_sola(amb: Amb, m: SimpleNamespace) -> None:
    fatti, risorse = ottobre_a_caso(m)
    semina(amb.owner, m, fatti)
    ids = semina_risorse(amb.owner, m, risorse)
    prezzi(amb, m, ids, (ORA, "oss", 20, date(2026, 1, 1)), (KM, None, 0.5, date(2026, 10, 12)), (RICAVO, None, 30, date(2026, 1, 1)))  # fmt: skip
    sola = esito(amb, m)
    assert sola["parts"] is None
    settembre = {"period_start": "2026-09-01", "period_end": "2026-10-01"}
    for confronto, quante in (
        ({"kind": "periodo", **settembre}, 1),
        ({"kind": "sedi"}, 2),
        ({"kind": "andamento", "step": "settimana"}, 5),
    ):
        r = esito(amb, m, comparison=confronto)
        assert r["results"] == sola["results"] and len(r["parts"]) == quante, confronto
        for p in r["parts"]:
            da_sola = esito(
                amb, m, period_start=p["period_start"], period_end=p["period_end"],
                **({"site_ids": [p["site"]["id"]]} if p["site"] else {}),
            )  # fmt: skip
            assert p["results"] == confrontabili(da_sola), (confronto, p["period_start"])
            assert p["period_state"] == da_sola["period_state"]
            assert p["missing_rates"] == da_sola["missing_rates"]
            assert (p["differences"] is None) == (confronto["kind"] != "periodo")
    v = valori(r["parts"][2])
    assert min(v["VIS-03 count"], v["RIS-02 total"], v["ECO-07 total"]) > 0, (
        "la prova guarda davvero dei fatti"
    )


@pytest.mark.db
def test_ca_rep_006_operatore_trasferito_e_rapporto_ponderato(amb: Amb, m: SimpleNamespace) -> None:
    """La stessa persona lavora 4 ore in una sede e 3 nell'altra: una persona e 7 ore in tutto, una persona in ogni sede. 9 su 10 e 1 su 2
    fanno 10 su 12, non la media delle due percentuali."""
    dopo = G + timedelta(days=1)
    semina_risorse(
        amb.owner, m,
        Risorse(
            turni=[("a", G, [("lavoro", 8.0, 12.0)])], turni_altrove=[("a", dopo, [("lavoro", 8.0, 11.0)])],
            trasferimenti=[("a", istante(dopo, 0), istante(dopo, 24))],
        ),
    )  # fmt: skip
    semina(
        amb.owner, m,
        [Fatto(G, [T("completata" if i else "annullata")]) for i in range(10)]
        + [Fatto(G, [T(e)], sede=m.az.s2) for e in ("completata", "non_eseguita")],
    )  # fmt: skip
    r = esito(amb, m, comparison={"kind": "sedi"})
    per = {p["site"]["id"]: valori(p) for p in r["parts"]}
    uno, due, tutto = per[str(m.sede)], per[str(m.az.s2)], valori(r)
    assert [x["RIS-02 total"] for x in (uno, due, tutto)] == [4, 3, 7]
    assert [x["RIS-01 count"] for x in (uno, due, tutto)] == [1, 1, 1], "il totale non e la somma delle sedi"
    assert [x["VIS-09 rate"] for x in (uno, due)] == [90, 50]
    assert tutto["VIS-09 rate"] == pytest.approx(1000 / 12)
    assert [p["site"]["name"] for p in r["parts"]] == sorted(p["site"]["name"] for p in r["parts"]), "per nome, mai per risultato"  # fmt: skip


@pytest.mark.db
def test_solo_sedi_del_mandato_anche_nei_confronti(amb: Amb, m: SimpleNamespace) -> None:
    altra = azienda_nuova(amb.owner)
    semina(amb.owner, m, [Fatto(G, [T("completata")]), Fatto(G, [T("completata")], sede=m.az.s2)])
    _, parziale = amb.utente(m.az, D, [m.sede])
    for confronto in ({"kind": "sedi"}, {"kind": "andamento", "step": "mese"}):
        for estranea in (altra.s1, uuid.uuid4()):
            r = chiedi(amb, m.az, m.h, site_ids=[str(m.sede), str(estranea)], comparison=confronto)
            assert r.status_code == 404
        r = chiedi(amb, m.az, parziale, site_ids=[str(m.sede), str(m.az.s2)], comparison=confronto)
        assert r.status_code == 404
    sola = esito(amb, m, parziale, comparison={"kind": "andamento", "step": "mese"})
    assert [valori(p)["VIS-04 count"] for p in sola["parts"]] == [1]
    una = chiedi(amb, m.az, parziale, comparison={"kind": "sedi"})
    assert una.status_code == 422 and "confronto_con_una_sede" in str(una.json()["field_errors"])


# --- andamento ---


def test_i_pezzi_coprono_il_periodo_senza_buchi() -> None:
    d = date.fromisoformat
    settimane = statistiche.pezzi(d("2026-10-01"), d("2026-11-01"), "settimana")
    assert [x[0].isoformat() for x in settimane] == ["2026-10-01", "2026-10-05", "2026-10-12", "2026-10-19", "2026-10-26"]  # fmt: skip
    mesi = statistiche.pezzi(d("2027-12-15"), d("2028-03-10"), "mese")
    assert [(a.isoformat(), b.isoformat()) for a, b in mesi] == [
        ("2027-12-15", "2028-01-01"), ("2028-01-01", "2028-02-01"), ("2028-02-01", "2028-03-01"), ("2028-03-01", "2028-03-10"),
    ]  # fmt: skip
    for passo in ("giorno", "settimana", "mese"):
        p = statistiche.pezzi(d("2026-01-31"), d("2026-12-30"), passo)
        assert p[0][0] == d("2026-01-31") and p[-1][1] == d("2026-12-30")
        assert all(x[1] == y[0] for x, y in pairwise(p)) and all(a < b for a, b in p)
    assert len(statistiche.pezzi(d("2026-02-10"), d("2027-02-11"), "mese")) == 13 <= statistiche.PARTI_MASSIME


@pytest.mark.db
def test_andamento_per_giorno_col_cambio_dell_ora_e_stato_di_ogni_pezzo(amb: Amb, m: SimpleNamespace) -> None:
    """Il 25 ottobre dura 25 ore: le visite di mezzanotte e mezza e delle 23 e mezza restano nel loro giorno."""
    cambio = date(2026, 10, 25)
    fatti = [Fatto(g, [T("completata", ora=o)]) for g in (cambio, cambio + timedelta(days=1)) for o in (0.5,)]
    fatti += [Fatto(cambio, [T("completata", ora=23.5)])]
    semina(amb.owner, m, fatti)
    r = esito(
        amb, m, period_start="2026-10-24", period_end="2026-10-28", metrics=["KPI-VIS-04"],
        comparison={"kind": "andamento", "step": "giorno"},
    )  # fmt: skip
    assert [valori(p) for p in r["parts"]] == [{"VIS-04 count": x} for x in (0, 2, 1, 0)]
    assert {x["metric_key"] for x in r["results"]} == {"KPI-VIS-04"}


@pytest.mark.db
def test_un_andamento_a_cavallo_di_oggi_dice_che_cosa_non_e_finito(amb: Amb, m: SimpleNamespace) -> None:
    oggi = adesso(amb, m)
    r = esito(
        amb, m, period_start=(oggi - timedelta(days=2)).isoformat(), period_end=(oggi + timedelta(days=3)).isoformat(),
        metrics=["KPI-VIS-03"], comparison={"kind": "andamento", "step": "giorno"},
    )  # fmt: skip
    stati = [p["period_state"] for p in r["parts"]]
    assert stati[0] == "concluso" and stati[-1] == "futuro" and stati.count("in_corso") == 1


# --- differenze ---


def misura(valore: float | None, unita: Any = "visite", denominatore: float | None = None, stato: Any = "complete") -> Any:  # fmt: skip
    return indicatori.RepMisura(
        metric_key="KPI-VIS-04", measure="count", unit=unita, value=valore, numerator=valore, denominator=denominatore,
        quality=indicatori.RepQualita(status=stato),
    )  # fmt: skip


@pytest.mark.parametrize(
    ("questo", "altro", "finiti", "atteso"),
    [
        (misura(12), misura(10), True, (2, 20, None)),
        (misura(5), misura(0), True, (5, None, None)),  # su zero la percentuale non esiste
        (misura(5, "euro"), misura(-10, "euro"), True, (15, None, None)),  # un margine in perdita
        (misura(80, "percento", 10), misura(60, "percento", 5), True, (20, None, None)),  # punti percentuali
        (misura(None, "percento", 0), misura(60, "percento", 5), True, (None, None, "missing_value")),
        (misura(12), misura(10), False, (None, None, "period_not_finished")),
        (misura(12, "km", None, "partial"), misura(10, "km"), True, (None, None, "partial_total")),
        (misura(12, "km"), misura(10, "km", None, "partial"), True, (None, None, "partial_total")),
        (
            misura(30, "minuti", 4, "partial"),
            misura(20, "minuti", 9),
            True,
            (10, 50, None),
        ),  # una media si confronta
        # il denominatore comprende i giorni futuri: «30 su 100» non e un calo
        (
            misura(30, "percento", 100),
            misura(95, "percento", 100),
            False,
            (None, None, "period_not_finished"),
        ),
    ],
)
def test_le_differenze_solo_dove_hanno_senso(questo: Any, altro: Any, finiti: bool, atteso: Any) -> None:
    (d,) = indicatori.differenze([questo], [altro], finiti)
    assert (d.absolute, d.relative, d.reason) == atteso


@pytest.mark.db
def test_differenze_fra_due_mesi_e_con_un_periodo_non_finito(amb: Amb, m: SimpleNamespace) -> None:
    prima = date(2026, 9, 7)
    semina(
        amb.owner, m,
        [Fatto(G, [T("completata", ritardo=10)]) for _ in range(6)] + [Fatto(prima, [T("completata")]) for _ in range(4)]
        + [Fatto(prima, [T("non_eseguita")])],
    )  # fmt: skip
    settembre = {"kind": "periodo", "period_start": "2026-09-01", "period_end": "2026-10-01"}
    (p,) = esito(amb, m, comparison=settembre)["parts"]
    d = {
        (x["metric_key"], x["measure"]): (x["absolute"], x["relative"], x["reason"]) for x in p["differences"]
    }
    assert d["KPI-VIS-04", "count"] == (2, 50, None)
    assert d["KPI-VIS-09", "rate"] == (pytest.approx(20), None, None)
    assert d["KPI-VIS-13", "mean"] == (10, None, None)
    assert d["KPI-RIS-05", "planned_rate"] == (None, None, "missing_value")
    assert [(x["metric_key"], x["measure"]) for x in p["differences"]] == [(x["metric_key"], x["measure"]) for x in p["results"]]  # fmt: skip
    oggi = adesso(amb, m)
    questi = {
        "period_start": (oggi - timedelta(days=5)).isoformat(),
        "period_end": (oggi + timedelta(days=5)).isoformat(),
    }
    semina(amb.owner, m, [Fatto(oggi - timedelta(days=2), [T("completata", ritardo=4)])])
    (p,) = esito(amb, m, **questi, comparison=settembre)["parts"]
    perche = {(x["metric_key"], x["measure"]): x["reason"] for x in p["differences"]}
    assert p["period_state"] == "concluso" and perche["KPI-VIS-04", "count"] == "period_not_finished"
    assert perche["KPI-VIS-10", "rate"] == perche["KPI-VIS-13", "mean"] == "period_not_finished"
    assert set(perche.values()) == {"period_not_finished", "missing_value"}


@pytest.mark.db
def test_niente_differenze_se_e_l_altro_periodo_a_non_essere_finito(amb: Amb, m: SimpleNamespace) -> None:
    oggi = adesso(amb, m)
    semina(
        amb.owner,
        m,
        [Fatto(g, [T("completata", ritardo=5)]) for g in (date(2026, 9, 7), oggi - timedelta(days=1))],
    )
    for da, a, stato in ((-3, 3, "in_corso"), (1, 5, "futuro")):
        altro = {"kind": "periodo", "period_start": (oggi + timedelta(days=da)).isoformat(), "period_end": (oggi + timedelta(days=a)).isoformat()}  # fmt: skip
        r = esito(amb, m, period_start="2026-09-01", period_end="2026-10-01", comparison=altro)
        (p,) = r["parts"]
        assert (r["period_state"], p["period_state"]) == ("concluso", stato)
        assert all(x["absolute"] is x["relative"] is None for x in p["differences"])
        assert ("KPI-VIS-04", "period_not_finished") in {
            (x["metric_key"], x["reason"]) for x in p["differences"]
        }


@pytest.mark.db
def test_l_altro_periodo_ha_le_stesse_sedi_e_gli_stessi_filtri(amb: Amb, m: SimpleNamespace) -> None:
    prima = date(2026, 9, 7)
    semina(
        amb.owner, m,
        [Fatto(G, [T("completata")]) for _ in range(5)] + [Fatto(prima, [T("completata")]) for _ in range(2)]
        + [Fatto(prima, [T("completata")], priorita="urgente")] + [Fatto(G, [T("completata")], priorita="urgente") for _ in range(3)]
        + [Fatto(prima, [T("completata")], sede=m.az.s2) for _ in range(7)] + [Fatto(G, [T("completata")], sede=m.az.s2)],
    )  # fmt: skip
    settembre = {"kind": "periodo", "period_start": "2026-09-01", "period_end": "2026-10-01"}
    _, parziale = amb.utente(m.az, D, [m.sede])
    una = {"site_ids": [str(m.sede)]}
    for h, corpo, attesi in (
        (m.h, {}, (9, 10, -1)),
        (m.h, una, (8, 3, 5)),
        (parziale, {}, (8, 3, 5)),
        (m.h, {**una, "filters": {"priority": "urgente"}}, (3, 1, 2)),
    ):
        r = esito(amb, m, h, comparison=settembre, **corpo)
        (p,) = r["parts"]
        d = next(x["absolute"] for x in p["differences"] if x["metric_key"] == "KPI-VIS-04")
        assert (valori(r)["VIS-04 count"], valori(p)["VIS-04 count"], d) == attesi, corpo
    estranea = chiedi(amb, m.az, parziale, site_ids=[str(m.az.s2)], comparison=settembre)
    assert estranea.status_code == 404


@pytest.mark.db
def test_differenza_in_euro_e_tariffa_che_manca_in_un_periodo_solo(amb: Amb, m: SimpleNamespace) -> None:
    """Un giro uguale a settembre e a ottobre, con il costo orario che passa da 20 a 24 euro: 2 ore e un quarto costano 9 euro in piu. Il costo
    al chilometro c'e solo da ottobre: i totali che lo comprendono a settembre non si conoscono."""
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04(), e04(giorno=date(2026, 9, 7))]))
    ottobre = date(2026, 10, 1)
    prezzi(
        amb, m, ids, (ORA, "oss", 20, date(2026, 1, 1)), (ORA, "oss", 24, ottobre), (KM, None, 0.4, ottobre)
    )
    r = esito(
        amb, m, comparison={"kind": "periodo", "period_start": "2026-09-01", "period_end": "2026-10-01"}
    )
    (p,) = r["parts"]
    d = {
        (x["metric_key"], x["measure"]): (x["absolute"], x["relative"], x["reason"]) for x in p["differences"]
    }
    assert d["KPI-ECO-01", "total"] == (pytest.approx(9), pytest.approx(20), None)
    assert d["KPI-ECO-05", "total"] == (None, None, "missing_value")
    assert {"kind": "chilometro", "name": None} in p["missing_rates"]
    assert {"kind": "chilometro", "name": None} not in r["missing_rates"]


@pytest.mark.db
def test_i_filtri_valgono_anche_per_le_parti(amb: Amb, m: SimpleNamespace) -> None:
    semina(
        amb.owner, m, [Fatto(G, [T("completata")], priorita=p) for p in ("urgente", "ordinaria", "ordinaria")]
    )
    r = esito(amb, m, filters={"priority": "ordinaria"}, comparison={"kind": "andamento", "step": "mese"})
    (p,) = r["parts"]
    assert valori(p)["VIS-04 count"] == 2
    per = {x["metric_key"]: x["quality"]["reason"] for x in p["results"]}
    assert per["KPI-VIS-20"] == per["KPI-RIS-02"] == "filter_not_supported"


# --- registro e limiti ---


@pytest.mark.db
def test_di_un_periodo_futuro_si_sa_solo_cio_che_e_previsto(amb: Amb, m: SimpleNamespace) -> None:
    oggi = adesso(amb, m)
    poi = oggi + timedelta(days=3)
    semina(amb.owner, m, [Fatto(poi, [T("confermata")])])
    giro = e04(giorno=poi, visite=[Visita(30, 15, prestazione="v1"), Visita(60, prestazione="v2")])
    ids = semina_risorse(amb.owner, m, Risorse(turni=[("a", poi, OTTO)], giri=[giro]))
    sempre = date(2026, 1, 1)
    prezzi(amb, m, ids, (ORA, "oss", 20, sempre), (KM, None, 0.4, sempre), (RICAVO, "v1", 25, sempre), (RICAVO, "v2", 45, sempre))  # fmt: skip
    periodo = {
        "period_start": (oggi + timedelta(days=1)).isoformat(),
        "period_end": (oggi + timedelta(days=8)).isoformat(),
    }
    r = esito(amb, m, **periodo)
    assert r["period_state"] == "futuro"
    misure = {(x["metric_key"], x["measure"]) for x in r["results"]}
    previste = {(d.metric_key, x) for d in indicatori.definizioni() for x in d.forward_measures}
    assert previste <= misure  # nessun nome sbagliato nell'elenco
    # cio che ha un valore diverso da zero prima di avvenire e dichiarato previsto (la semina registra la richiesta in quel giorno: qui si toglie)
    piene = {(x["metric_key"], x["measure"]) for x in r["results"] if x["value"]} - {("KPI-VIS-01", "count")}
    assert piene <= previste
    # e un giro intero le riempie tutte, tranne cio che qui non succede: urgenze, impegni fuori turno, mezzi fermi, costi di nessuna visita
    vuote = {("KPI-VIS-20", "count"), ("KPI-RIS-13", "people"), ("KPI-RIS-13", "vehicles"), ("KPI-ECO-13", "unattributed")}  # fmt: skip
    assert previste - piene == vuote
    assert ("KPI-VIS-02", "count") in previste and ("KPI-ECO-10", "total") not in previste


@pytest.mark.db
def test_confrontabile_e_cio_che_puo_avere_un_valore(amb: Amb, m: SimpleNamespace) -> None:
    """Il registro non offre un andamento che sarebbe sempre vuoto, ne nasconde un indicatore che un valore lo avrebbe."""
    registro = amb.client.get(amb.t(m.az, "reporting", "metrics"), headers=m.h).json()
    voci = {v["metric_key"]: v["comparable"] for v in registro["items"]}
    assert registro["max_parts"] == statistiche.PARTI_MASSIME
    _, risorse = ottobre_a_caso(m)
    semina_risorse(amb.owner, m, risorse)
    mai = {"not_measured", "missing_data"}
    sempre_vuoti = {
        k for k in voci if (q := [x for x in esito(amb, m, metrics=[k])["results"]])
        and all(x["value"] is None and x["quality"]["reason"] in mai and x["quality"]["expected_count"] is None for x in q)
    }  # fmt: skip
    assert {k for k, v in voci.items() if not v} == sempre_vuoti | set(indicatori.ELENCHI)


@pytest.mark.db
def test_domande_impossibili(amb: Amb, m: SimpleNamespace) -> None:
    andamento = {"kind": "andamento", "step": "giorno"}
    for corpo in (
        {"comparison": {"kind": "periodo", "period_start": "2026-09-01", "period_end": "2026-09-01"}},
        {"comparison": {"kind": "periodo", "period_start": "2025-01-01", "period_end": "2026-09-01"}},
        {"comparison": {"kind": "periodo"}},
        {"comparison": {"kind": "operatori"}},
        {"comparison": {"kind": "andamento", "step": "ora"}},
        {"comparison": {**andamento, "formula": "a/b"}},
        {"comparison": andamento, "period_end": "2026-11-02"},  # 32 giorni
        {"comparison": andamento, "metrics": ["KPI-VIS-19"]},
        {"comparison": andamento, "metrics": ["KPI-RIS-10"]},
    ):
        assert chiedi(amb, m.az, m.h, **corpo).status_code == 422, corpo
    assert len(esito(amb, m, comparison=andamento, metrics=["KPI-VIS-04"])["parts"]) == 31


@pytest.mark.db
def test_tante_letture_hanno_un_tempo_in_tutto(amb: Amb, m: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:  # fmt: skip
    monkeypatch.setattr(statistiche.ServizioStatistiche, "tempo_totale_ms", 0)
    r = chiedi(amb, m.az, m.h, comparison={"kind": "andamento", "step": "giorno"})
    assert r.status_code == 503 and r.json()["code"] == statistiche.M_LENTA
