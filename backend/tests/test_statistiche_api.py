"""Statistiche della Direzione sulle visite, via API (W-REP-001/002/006/008/009; CA-REP-001-01, CA-REP-002-01, CA-REP-006-01,
CA-REP-008-01; TV-REP-*; HCM-11 §13 E-01, E-02, E-06 e §14 ST-T01...08, 23...27, 33, 34; DoR M10 §4). Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import asyncio
import random
import threading
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from sqlalchemy import text

from hcm_backend import indicatori, statistiche
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, D, O
from tests.pian_ambiente import mondo, richiesta_pianificabile
from tests.statistiche_ambiente import ROMA, Fatto, Tentativo, istante, semina
from tests.test_rettifiche_api import fai, giro, orari, rettifica, riapri  # noqa: F401
from tests.variazioni_ambiente import amb, annulla_visita, az  # noqa: F401

pytestmark = pytest.mark.db
T = Tentativo
G = date(2026, 10, 5)
MESE = {"period_start": "2026-10-01", "period_end": "2026-11-01"}


def chiedi(amb: Amb, az: Azienda, h: dict[str, str], **corpo: Any) -> Any:
    return amb.client.post(amb.t(az, "reporting", "queries"), headers=h, json={**MESE, **corpo})


def numeri(amb: Amb, m: SimpleNamespace, h: Any = None, **corpo: Any) -> dict[str, Any]:
    """{"VIS-09": valore, "VIS-14 rate": ...}: la prima misura di ogni indicatore senza suffisso."""
    r = chiedi(amb, m.az, h or m.h, **corpo)
    assert r.status_code == 200, r.text
    n: dict[str, Any] = {"_": r.json(), "q": {}}
    for x in r.json()["results"]:
        k = x["metric_key"].removeprefix("KPI-")
        k = k if k not in n else f"{k} {x['measure']}"
        n[k], n["q"][k] = x["value"], x["quality"]
    return n


@pytest.fixture
def m(amb: Amb, az: Azienda) -> SimpleNamespace:
    return mondo(amb, az, giorni=())


# --- esempi del dizionario ---


def test_e01_coorti_ed_esiti_con_un_recupero(amb: Amb, m: SimpleNamespace) -> None:
    """Dieci prestazioni: sei completate, una non eseguita due volte (recupero), una aperta, una annullata, una mai pianificata.
    Nel dizionario O7 e «interrotta poi non eseguita»: qui si recupera solo una non eseguita, i conti sono gli stessi."""
    fatti = [Fatto(G, [T("completata")]) for _ in range(6)]
    fatti += [Fatto(G, [T("non_eseguita"), T("non_eseguita", ora=15)]), Fatto(G, [T("confermata")])]
    fatti += [Fatto(G, [T("annullata")]), Fatto(G)]
    semina(amb.owner, m, fatti)
    n = numeri(amb, m)
    assert [n[f"VIS-0{i}"] for i in range(1, 9)] == [10, 10, 10, 6, 1, 0, 2, 1]
    assert n["VIS-11"] == pytest.approx(80) and n["VIS-10"] == pytest.approx(60)
    assert n["VIS-09"] == pytest.approx(200 / 3)
    r = {x["metric_key"]: x for x in n["_"]["results"]}
    assert (r["KPI-VIS-09"]["numerator"], r["KPI-VIS-09"]["denominator"]) == (6, 9)
    assert n["_"]["reasons"] == [
        {"outcome": "annullata", "reason_code": "richiesta_paziente", "count": 1, "share": 100.0},
        {"outcome": "non_eseguita", "reason_code": "paziente_assente", "count": 2, "share": 100.0},
    ]


def test_e01_recupero_riuscito_soddisfa_la_prestazione_una_volta(amb: Amb, m: SimpleNamespace) -> None:
    semina(amb.owner, m, [Fatto(G, [T("non_eseguita"), T("non_eseguita", ora=11), T("completata", ora=15)])])
    n = numeri(amb, m)
    assert (n["VIS-02"], n["VIS-10"], n["VIS-11"]) == (1, 100, 100)
    assert (n["VIS-03"], n["VIS-04"], n["VIS-07"]) == (3, 1, 2)
    assert n["VIS-18"] == pytest.approx(54)  # dalla richiesta, due giorni prima alle 9, alle 15


def test_e02_ritardi_anticipi_e_visite_mai_cominciate(amb: Amb, m: SimpleNamespace) -> None:
    fatti = [Fatto(G, [T("completata", ritardo=r, durata=d)]) for r, d in ((0, 30), (-4, 40), (10, 20))]
    fatti += [Fatto(G, [T("interrotta", ritardo=20, durata=5)])]
    fatti += [Fatto(G, [T(e)]) for e in ("non_eseguita", "confermata", "arrivata")]
    semina(amb.owner, m, fatti)
    n = numeri(amb, m)
    assert n["VIS-12"] == 50 and n["VIS-13"] == pytest.approx(7.5)
    assert (n["VIS-14"], n["VIS-14 rate"]) == (2, 50)
    assert n["VIS-15"] == 1 and n["VIS-15 mean"] == pytest.approx(1)
    # ST-T06: l'interrotta non entra nella durata; 30, 40 e 20 minuti contro 30 concordati
    assert n["VIS-16"] == pytest.approx(30) and n["VIS-17"] == pytest.approx(0)
    assert n["VIS-08"] == 2
    # confermata e arrivata possono ancora cominciare: il dato e parziale e lo dice; la non eseguita no
    assert all(
        (n["q"][k]["valid_count"], n["q"][k]["expected_count"]) == (4, 6)
        for k in ("VIS-12", "VIS-13", "VIS-14 rate")
    )
    assert n["q"]["VIS-16"] == {
        "status": "partial",
        "reason": "pending_outcome",
        "valid_count": 3,
        "expected_count": 5,
    }


def test_e06_continuita_solo_dove_si_sa_chi_ha_eseguito(amb: Amb, m: SimpleNamespace) -> None:
    giorni = [G + timedelta(days=7 * i) for i in range(3)]
    semina(
        amb.owner,
        m,
        [Fatto(g, [T("completata", squadra=(o,))], linea=1) for g, o in zip(giorni, "aab", strict=True)],
    )
    n = numeri(amb, m)
    assert n["VIS-22"] == 50 and n["q"]["VIS-22"] == {
        "status": "complete", "reason": None, "valid_count": 2, "expected_count": 2,
    }  # fmt: skip
    # il confronto guarda anche prima del periodo; la prima in assoluto non ha un precedente
    dopo = numeri(amb, m, period_start=giorni[2].isoformat())
    assert dopo["VIS-22"] == 0 and dopo["q"]["VIS-22"]["expected_count"] == 1
    solo = numeri(amb, m, period_end=(G + timedelta(days=1)).isoformat())
    assert solo["VIS-22"] is None and solo["q"]["VIS-22"]["reason"] == "zero_denominator"
    # con due operatori non si sa chi ha registrato: la coppia resta fuori e lo si dice
    semina(amb.owner, m, [Fatto(g, [T("completata", squadra=("a", "c"))], linea=2) for g in giorni[:2]])
    due = numeri(amb, m)
    assert due["VIS-22"] == 50 and due["q"]["VIS-22"] == {
        "status": "partial", "reason": "insufficient_coverage", "valid_count": 2, "expected_count": 3,
    }  # fmt: skip


def test_st_t24_periodo_vuoto_conta_zero_e_non_inventa_percentuali(amb: Amb, m: SimpleNamespace) -> None:
    n = numeri(amb, m)
    senza = set()
    for x in n["_"]["results"]:
        if x["quality"]["reason"] in ("not_measured", "missing_data"):
            assert x["value"] is None, x
            senza.add(x["metric_key"])
        elif x["denominator"] is None:
            assert x["value"] == 0 and x["quality"]["status"] == "complete", x
        else:
            assert x["value"] is None and x["quality"]["reason"] == "zero_denominator", x
    assert senza == {
        *(f"KPI-RIS-{k}" for k in ("06", "09", "10", "11", "12")),
        *(f"KPI-LOG-0{k}" for k in range(1, 10)),
    }
    assert n["_"]["reasons"] == []


def test_st_t07_urgenza_senza_visita_resta_aperta_senza_tempo(amb: Amb, m: SimpleNamespace) -> None:
    ricevuta = istante(G, 7)
    semina(amb.owner, m, [
        Fatto(G, [T("completata", ora=9.5)], priorita="urgente", ricevuta=ricevuta),
        Fatto(G, priorita="urgente", ricevuta=ricevuta),
        Fatto(G, [T("completata")]),
    ])  # fmt: skip
    n = numeri(amb, m)
    assert (n["VIS-20"], n["VIS-20 satisfied"], n["VIS-20 rate"]) == (2, 1, 50)
    assert n["VIS-21"] == pytest.approx(150)
    solo = numeri(amb, m, filters={"priority": "ordinaria"})
    assert solo["VIS-02"] == 1 and solo["VIS-20"] is None
    assert solo["q"]["VIS-20"]["reason"] == "filter_not_supported"


def test_modifica_della_ricorrenza_non_e_domanda_il_termine_si(amb: Amb, m: SimpleNamespace) -> None:
    semina(amb.owner, m, [Fatto(G, annullata="modifica"), Fatto(G, annullata="termine"), Fatto(G, [T("completata")])])  # fmt: skip
    n = numeri(amb, m)
    assert n["VIS-02"] == 2 and n["VIS-10"] == 50


def test_st_t25_confini_nel_calendario_della_sede_col_cambio_dell_ora(amb: Amb, m: SimpleNamespace) -> None:
    """Il 25 ottobre 2026 dura 25 ore: 00:05 e 23:55 locali stanno dentro, il giorno prima e quello dopo no."""
    g = date(2026, 10, 25)
    ore = [
        datetime(2026, 10, 24, 23, 55, tzinfo=ROMA), datetime(2026, 10, 25, 0, 5, tzinfo=ROMA),
        datetime(2026, 10, 25, 23, 55, tzinfo=ROMA), datetime(2026, 10, 26, 0, 0, tzinfo=ROMA),
    ]  # fmt: skip
    semina(amb.owner, m, [Fatto(g, [T("confermata")], ricevuta=x) for x in ore])
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        c.execute("ALTER TABLE visit_agreement_revision DISABLE TRIGGER USER")
        ids = [r[0] for r in c.execute("SELECT id FROM visit_agreement_revision ORDER BY id").fetchall()]
        for i, x in zip(ids, ore, strict=True):
            c.execute(
                "UPDATE visit_agreement_revision SET agreed_start = %s WHERE id = %s", (x.astimezone(UTC), i)
            )
        c.execute("ALTER TABLE visit_agreement_revision ENABLE TRIGGER USER")
    n = numeri(amb, m, period_start="2026-10-25", period_end="2026-10-26")
    assert (n["VIS-01"], n["VIS-03"]) == (2, 2)


# --- calcolo indipendente ---


def _atteso(fatti: list[Fatto]) -> dict[str, float | None]:
    """Gli stessi indicatori ricavati dai fatti in Python, senza usare niente del codice provato."""

    def q(a: float, b: float) -> float | None:
        return None if b == 0 else a / b

    def p(a: float, b: float) -> float | None:
        return None if b == 0 else 100 * a / b

    veri = [f for f in fatti if f.annullata != "modifica"]
    visite = [(f, x) for f in veri for x in f.visite]
    e = Counter(x.esito for _, x in visite)
    compl = [x for _, x in visite if x.esito == "completata"]
    iniz = [x for _, x in visite if x.esito in ("completata", "interrotta", "in_corso")]
    chiuse = e["completata"] + e["annullata"] + e["interrotta"] + e["non_eseguita"]
    fatte = [
        (f, next(x for x in f.visite if x.esito == "completata"))
        for f in veri
        if any(x.esito == "completata" for x in f.visite)
    ]
    attesa = {
        u: [(istante(f.giorno, x.ora + x.ritardo / 60) - (f.ricevuta or istante(f.giorno - timedelta(days=2), 9))).total_seconds() / 60
            for f, x in fatte if not u or f.priorita == "urgente"]
        for u in (False, True)
    }  # fmt: skip
    urg = [f for f in veri if f.priorita == "urgente"]
    coppie = conf = stesso = 0
    per_linea: dict[int, list[Tentativo]] = {}
    for f, x in sorted(visite, key=lambda y: (y[0].giorno, y[1].ora + y[1].ritardo / 60)):
        if f.linea is not None and x.esito == "completata":
            prima = per_linea.setdefault(f.linea, [])
            if prima:
                coppie += 1
                if len(prima[-1].squadra) == len(x.squadra) == 1:
                    conf += 1
                    stesso += prima[-1].squadra == x.squadra
            prima.append(x)
    return {
        "VIS-02": len(veri), "VIS-03": len(visite), "VIS-04": e["completata"], "VIS-05": e["annullata"], "VIS-06": e["interrotta"],
        "VIS-07": e["non_eseguita"], "VIS-08": len(visite) - chiuse, "VIS-09": p(e["completata"], chiuse),
        "VIS-10": p(len(fatte), len(veri)),
        "VIS-11": p(sum(any(x.esito != "annullata" for x in f.visite) for f in veri), len(veri)),
        "VIS-12": p(sum(x.ritardo <= 0 for x in iniz), len(iniz)), "VIS-13": q(sum(max(0, x.ritardo) for x in iniz), len(iniz)),
        "VIS-14": sum(x.ritardo > 0 for x in iniz), "VIS-15": sum(x.ritardo < 0 for x in iniz),
        "VIS-15 mean": q(sum(max(0, -x.ritardo) for x in iniz), len(iniz)),
        "VIS-16": q(sum(x.durata for x in compl), len(compl)), "VIS-17": q(sum(x.durata - x.concordata for x in compl), len(compl)),
        "VIS-18": q(sum(attesa[False]) / 60, len(fatte)), "VIS-20": len(urg), "VIS-20 satisfied": len(attesa[True]),
        "VIS-21": q(sum(attesa[True]), len(attesa[True])), "VIS-22": p(stesso, conf), "_coppie": coppie,
    }  # fmt: skip


def test_calcolo_indipendente_su_due_sedi(amb: Amb, m: SimpleNamespace) -> None:
    """G-M10: trecento prestazioni a caso (seme fisso) su due sedi; ogni numero torna con un secondo calcolo."""
    z = random.Random(10)  # noqa: S311
    fatti = []
    for i in range(300):
        linea = z.choice([None, *range(8)])
        sede = (
            m.sede if (linea if linea is not None else i) % 2 else m.az.s2
        )  # una ricorrenza sta in una sede
        g = date(2026, 10, z.randint(1, 31))
        if z.random() < 0.15:
            fatti.append(Fatto(g, [], sede, linea=linea, annullata=z.choice([None, "modifica", "termine"])))
            continue
        # minuti diversi per ognuna: nessuna parita nell'ordine delle visite di una ricorrenza
        prove = [
            T(z.choice(["confermata", "in_corso", "completata", "completata", "completata", "interrotta", "annullata", "non_eseguita"]),
              ora=8 + i / 60, ritardo=z.randint(-15, 40) + i / 1000, durata=z.randint(5, 90), concordata=z.choice([30, 45, 60]),
              squadra=z.choice([("a",), ("b",), ("a", "b")]))
        ]  # fmt: skip
        if prove[0].esito == "non_eseguita" and z.random() < 0.7:
            prove.append(T(z.choice(["completata", "non_eseguita", "confermata"]), ora=14 + i / 60, squadra=("b",)))  # fmt: skip
        fatti.append(
            Fatto(g, prove, sede, z.choice(["ordinaria", "urgente"]) if linea is None else "ordinaria", linea)
        )
    for f in fatti:  # una ricorrenza nasce da una richiesta sola, ricevuta una volta
        f.ricevuta = istante(date(2026, 9, 1 + f.linea), 9) if f.linea is not None else None
    semina(amb.owner, m, fatti)
    for scelta, sotto in (
        (None, fatti),
        ([str(m.sede)], [f for f in fatti if f.sede == m.sede]),
        ([str(m.az.s2)], [f for f in fatti if f.sede == m.az.s2]),
    ):
        n, atteso = numeri(amb, m, site_ids=scelta), _atteso(sotto)
        assert n["q"]["VIS-22"]["expected_count"] == (atteso.pop("_coppie") or 0) > 5
        assert {k: n[k] for k in atteso} == {
            k: v if v is None else pytest.approx(v) for k, v in atteso.items()
        }


def test_ca_rep_006_st_t23_rapporto_sull_unione_non_media(amb: Amb, m: SimpleNamespace) -> None:
    fatti = [Fatto(G, [T("completata" if i < 90 else "interrotta")]) for i in range(100)]
    fatti += [Fatto(G, [T("completata" if i < 5 else "interrotta")], sede=m.az.s2) for i in range(10)]
    semina(amb.owner, m, fatti)
    n = numeri(amb, m)
    assert n["VIS-09"] == pytest.approx(100 * 95 / 110)
    assert {s["id"] for s in n["_"]["sites"]} == {str(m.az.s1), str(m.az.s2)}
    assert numeri(amb, m, site_ids=[str(m.az.s2)])["VIS-09"] == 50


# --- sui fatti scritti dalle rotte ---


def test_rettifica_e_riapertura_cambiano_il_numero_e_la_visita_resta_una(
    amb: Amb, giro: SimpleNamespace
) -> None:
    """ST-T04, ST-T05, ST-T34. Tre visite alle 9:00, 9:45 e 10:30; la prima e cominciata alle 9:05 e finita alle 9:31."""
    g = SimpleNamespace(az=giro.az, h=giro.m.h)
    p = {"period_start": "2030-06-03", "period_end": "2030-06-04"}
    n = numeri(amb, g, **p)
    assert (n["VIS-03"], n["VIS-04"], n["VIS-08"], n["VIS-12"]) == (3, 1, 2, 0)
    assert n["VIS-13"] == pytest.approx(5) and n["VIS-16"] == pytest.approx(26)
    assert n["_"]["period_state"] == "in_corso"
    assert rettifica(amb, giro, orari("08:58", "09:00", "09:31")).status_code == 200
    n = numeri(amb, g, **p)
    assert (n["VIS-04"], n["VIS-12"], n["VIS-13"]) == (1, 100, 0) and n["VIS-16"] == pytest.approx(31)
    assert riapri(amb, giro, 2).status_code == 200
    n = numeri(amb, g, **p)
    assert (n["VIS-03"], n["VIS-04"], n["VIS-08"], n["VIS-09"]) == (3, 0, 3, None)
    v = giro.c
    versione = amb.client.get(amb.s(giro.az, giro.m.sede, "visits", v.id), headers=giro.m.h).json()["version"]
    assert annulla_visita(amb, giro.m, v.id, versione).status_code == 200
    n = numeri(amb, g, **p)
    assert n["VIS-05"] == 1 and n["_"]["reasons"][0]["reason_code"] == "richiesta_paziente"


def test_st_t01_st_t03_richiesta_con_tre_prestazioni_bozza_esclusa(amb: Amb, az: Azienda) -> None:
    from tests.richieste_ambiente import corpo, riga

    m = mondo(amb, az, posti=2)
    righe = [riga(m.svc, requested_date=g) for g in ("2030-06-03", "2030-06-04", "2030-06-05")]
    richiesta_pianificabile(amb, m, *righe)
    bozza = amb.client.post(
        amb.s(az, m.sede, "requests"), headers={**m.h, "Idempotency-Key": str(uuid.uuid4())}, json=corpo(m.paz, riga(m.svc, requested_date="2030-06-03"))
    )  # fmt: skip
    assert bozza.status_code == 201, bozza.text
    assert numeri(amb, m, period_start="2030-06-01", period_end="2030-07-01")["VIS-02"] == 3
    oggi = datetime.now(ROMA).date()  # la ricezione la scrive il database con l'ora vera
    n = numeri(
        amb,
        m,
        period_start=(oggi - timedelta(days=1)).isoformat(),
        period_end=(oggi + timedelta(days=2)).isoformat(),
    )
    assert n["VIS-01"] == 1 and n["VIS-03"] == 0


def test_richiesta_trasferita_conta_dove_e_arrivata_la_prestazione_dove_si_fa(
    amb: Amb, m: SimpleNamespace
) -> None:
    semina(amb.owner, m, [Fatto(G, sede=m.az.s2)])
    with psycopg.connect(amb.owner) as c:  # da s1 a s2, poi la riga sta in s2
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        c.execute("ALTER TABLE request_transfer DISABLE TRIGGER USER")
        c.execute(
            "INSERT INTO request_transfer (tenant_id, request_id, from_site_id, to_site_id, reason_code, transferred_by) "
            "SELECT tenant_id, id, %s, site_id, 'altro', %s FROM service_request",
            (m.sede, m.d),
        )
        c.execute("ALTER TABLE request_transfer ENABLE TRIGGER USER")
    una, due = (numeri(amb, m, site_ids=[str(s)]) for s in (m.sede, m.az.s2))
    assert (una["VIS-01"], una["VIS-02"], due["VIS-01"], due["VIS-02"]) == (1, 0, 0, 1)
    assert numeri(amb, m)["VIS-01"] == 1


def test_filtri_per_prestazione_e_tipo(amb: Amb, m: SimpleNamespace) -> None:
    altra = mondo(amb, m.az, giorni=()).svc
    semina(amb.owner, m, [
        Fatto(G, [T("completata")], linea=1), Fatto(G, [T("annullata")]), Fatto(G, [T("completata")], servizio=altra),
    ])  # fmt: skip
    assert numeri(amb, m, filters={"kind": "ricorrente"})["VIS-03"] == 1
    assert numeri(amb, m, filters={"service_id": str(altra)})["VIS-01"] == 1
    assert numeri(amb, m, filters={"service_id": str(m.svc), "kind": "singola"})["VIS-09"] == 0
    r = chiedi(amb, m.az, m.h, metrics=["KPI-VIS-04"]).json()
    assert [x["metric_key"] for x in r["results"]] == ["KPI-VIS-04"] and r["reasons"] is None


def test_prestazione_inesistente_o_altrui_non_diventa_uno_zero(amb: Amb, m: SimpleNamespace) -> None:
    altrui = mondo(amb, azienda_nuova(amb.owner), giorni=()).svc
    risposte = [chiedi(amb, m.az, m.h, filters={"service_id": str(x)}) for x in (altrui, uuid.uuid4())]
    assert [(r.status_code, r.json()["code"]) for r in risposte] == [(404, "risorsa_non_disponibile")] * 2


def test_kpi_vis_20_la_priorita_cambiata_dopo_non_riscrive_il_passato(amb: Amb, m: SimpleNamespace) -> None:
    prima, sera, dopo = istante(G, -5), istante(G, 23.9), istante(G, 24)
    semina(amb.owner, m, [
        Fatto(G, [T("completata")], priorita="ordinaria", cambi=[dopo]),  # era urgente, tolta a cose fatte
        Fatto(G, [T("completata")], priorita="ordinaria", cambi=[dopo, dopo + timedelta(days=9)]),  # mai urgente quel giorno
        Fatto(G, priorita="urgente", cambi=[prima]), Fatto(G, priorita="urgente", cambi=[sera]),  # urgente gia quel giorno
        Fatto(G, priorita="urgente", cambi=[dopo]),  # resa urgente il giorno dopo
    ])  # fmt: skip
    n = numeri(amb, m)
    assert (n["VIS-20"], n["VIS-20 satisfied"], n["VIS-02"]) == (3, 1, 5)
    urgenti = numeri(amb, m, filters={"priority": "urgente"})
    assert (urgenti["VIS-20"], urgenti["VIS-02"], urgenti["VIS-04"]) == (3, 3, 1)
    assert urgenti["VIS-21"] == n["VIS-21"] is not None
    altre = numeri(amb, m, filters={"priority": "ordinaria"})
    assert (altre["VIS-20"], altre["VIS-21"], altre["VIS-02"]) == (None, None, 2)
    assert altre["q"]["VIS-20"]["reason"] == "filter_not_supported"


def test_kpi_vis_09_dice_quante_visite_non_hanno_un_esito(amb: Amb, m: SimpleNamespace) -> None:
    semina(amb.owner, m, [Fatto(G, [T("completata")])] + [Fatto(G, [T("confermata")]) for _ in range(3)])
    n = numeri(amb, m)
    assert n["VIS-09"] == 100 and n["q"]["VIS-09"] == {
        "status": "partial", "reason": "pending_outcome", "valid_count": 1, "expected_count": 4,
    }  # fmt: skip


def test_coorti_a_cavallo_del_mese(amb: Amb, m: SimpleNamespace) -> None:
    """La prestazione sta nel mese in cui era richiesta, la visita in quello in cui era concordata."""
    ottobre, novembre = date(2026, 10, 31), date(2026, 11, 1)
    semina(amb.owner, m, [
        Fatto(ottobre, [T("non_eseguita"), T("completata", giorno=date(2026, 11, 3))]),
        Fatto(novembre, [T("completata", giorno=date(2026, 10, 30))]),
    ])  # fmt: skip
    chiavi = ("VIS-02", "VIS-10", "VIS-03", "VIS-04", "VIS-07")
    n = numeri(amb, m)
    assert [n[k] for k in chiavi] == [1, 100, 2, 1, 1]
    n = numeri(amb, m, period_start="2026-11-01", period_end="2026-12-01")
    assert [n[k] for k in chiavi] == [1, 100, 1, 1, 0]


def test_visita_spostata_e_squadra_cambiata_vale_solo_l_ultima(amb: Amb, m: SimpleNamespace) -> None:
    dopo = G + timedelta(days=7)
    semina(amb.owner, m, [
        Fatto(G, [T("completata", ora=10, ora_prima=9, squadra=("a",))], linea=1),
        Fatto(dopo, [T("completata", squadra=("a",), squadra_prima=("b",))], linea=1),
    ])  # fmt: skip
    n = numeri(amb, m)
    assert (n["VIS-03"], n["VIS-12"], n["VIS-13"], n["VIS-17"]) == (2, 100, 0, 0)
    assert n["VIS-22"] == 100 and n["q"]["VIS-22"]["expected_count"] == 1


def test_ogni_sede_ha_il_suo_orologio(amb: Amb, m: SimpleNamespace) -> None:
    """Le 23:30 di Londra a Roma sono gia domani: contano nel giorno di Londra, insieme o da sole."""
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        c.execute("UPDATE site SET timezone = 'Europe/London' WHERE id = %s", (m.az.s2,))
    domani, fatti = G + timedelta(days=1), []
    for sede, scarto in ((m.sede, 0), (m.az.s2, 1)):
        sera, notte = istante(G, 23.5 + scarto), istante(G, 24.5 + scarto)
        # resa urgente la sera stessa: quel giorno era gia urgente
        fatti.append(Fatto(G, [T("completata", ora=23.5 + scarto)], sede, "urgente", ricevuta=sera, cambi=[sera]))  # fmt: skip
        fatti.append(Fatto(domani, [T("completata", ora=0.5 + scarto)], sede, ricevuta=notte))
    semina(amb.owner, m, fatti)
    giorno = {"period_start": G.isoformat(), "period_end": domani.isoformat()}
    for sedi, atteso in ((None, 2), ([str(m.sede)], 1), ([str(m.az.s2)], 1)):
        n = numeri(amb, m, site_ids=sedi, **giorno)
        assert [n[k] for k in ("VIS-01", "VIS-02", "VIS-03", "VIS-20")] == [atteso] * 4


def test_dati_insufficienti_non_sono_un_periodo_vuoto(amb: Amb, m: SimpleNamespace) -> None:
    due = [Fatto(G + timedelta(days=7 * i), [T("completata", squadra=("a", "b"))], linea=1) for i in range(2)]
    semina(amb.owner, m, due)
    assert numeri(amb, m)["q"]["VIS-22"] == {
        "status": "unavailable", "reason": "insufficient_coverage", "valid_count": 0, "expected_count": 1,
    }  # fmt: skip
    semina(amb.owner, m, [Fatto(date(2026, 11, 2), [T("confermata")]) for _ in range(3)])
    n = numeri(amb, m, period_start="2026-11-01", period_end="2026-12-01")
    for k in ("VIS-09", "VIS-12", "VIS-16"):
        assert n[k] is None and n["q"][k] == {
            "status": "unavailable", "reason": "pending_outcome", "valid_count": 0, "expected_count": 3,
        }  # fmt: skip


def test_stato_del_periodo(amb: Amb, m: SimpleNamespace) -> None:
    oggi = datetime.fromisoformat(chiedi(amb, m.az, m.h).json()["data_as_of"]).astimezone(ROMA).date()
    g = [(oggi + timedelta(days=i)).isoformat() for i in (-1, 0, 1, 2)]
    for da, a, atteso in ((g[0], g[1], "concluso"), (g[1], g[2], "in_corso"), (g[2], g[3], "futuro")):
        assert numeri(amb, m, period_start=da, period_end=a)["_"]["period_state"] == atteso


# --- accesso ---


def test_ca_rep_001_solo_la_direzione_anche_con_deleghe_e_corpo_rotto(amb: Amb, m: SimpleNamespace) -> None:
    for ruolo in (A, O):
        chi, h = amb.utente(m.az, ruolo, [m.sede])
        if ruolo == A:
            for tipo in ("gdpr", "configurazione"):
                amb.delega(m.az, chi, m.d, m.sede, tipo)
        assert amb.client.get(amb.t(m.az, "reporting", "metrics"), headers=h).status_code == 403
        assert chiedi(amb, m.az, h).status_code == 403
        assert chiedi(amb, m.az, h, period_start="ieri", sql="x").status_code == 403
        if ruolo == A:
            quadro = amb.client.get(amb.s(m.az, m.sede, "dashboard"), headers=amb.sede(h, m.sede))
            assert quadro.status_code == 200, "il quadro operativo resta"
    eventi = amb.eventi(m.az, "statistiche")
    assert len(eventi) == 6 and {e[:3] for e in eventi} == {
        ("statistiche.consulta", "negato", "ruolo_non_consentito")
    }


def test_sedi_solo_del_mandato_e_mai_un_altra_azienda(amb: Amb, m: SimpleNamespace) -> None:
    altra = azienda_nuova(amb.owner)
    semina(amb.owner, m, [Fatto(G, [T("completata")]), Fatto(G, [T("completata")], sede=m.az.s2)])
    _, parziale = amb.utente(m.az, D, [m.sede])
    assert numeri(amb, m, parziale)["VIS-04"] == 1, "senza scegliere: solo le sedi del mandato"
    sedi = amb.client.get(amb.t(m.az, "reporting", "metrics"), headers=parziale).json()["sites"]
    assert [s["id"] for s in sedi] == [str(m.sede)]
    risposte = [
        chiedi(amb, m.az, parziale, site_ids=[str(m.sede), str(s)]) for s in (m.az.s2, altra.s1, uuid.uuid4())
    ]
    assert {r.status_code for r in risposte} == {404}
    assert len({r.json()["code"] for r in risposte}) == 1, "non si distingue il motivo"
    negate = [e[:3] for e in amb.eventi(m.az, "statistiche")]
    assert negate == [("statistiche.consulta", "negato", statistiche.M_SEDE)] * 3
    _, estranea = amb.utente(altra, D, [altra.s1])
    assert chiedi(amb, m.az, estranea).status_code == 404
    assert numeri(amb, SimpleNamespace(az=altra, h=estranea))["VIS-04"] == 0


def test_st_t33_niente_formule_obiettivi_persone_o_periodi_impossibili(amb: Amb, m: SimpleNamespace) -> None:
    extra = "extra_forbidden"
    for corpo, atteso in (
        ({"period_end": "2026-10-01"}, "periodo_non_valido"),
        ({"period_end": "2028-01-01"}, "periodo_troppo_ampio"),
        ({"period_start": "0001-01-01"}, "period_start"),
        ({"period_end": "9999-12-31"}, "period_end"),
        ({"site_ids": []}, "site_ids"),
        ({"metrics": ["KPI-VIS-99"]}, "indicatore_sconosciuto"),
        ({"formula": "1+1"}, extra),
        ({"filters": {"operator_id": str(uuid.uuid4())}}, extra),
        ({"target": 90}, extra),
    ):
        r = chiedi(amb, m.az, m.h, **corpo)
        assert r.status_code == 422 and atteso in str(r.json()["field_errors"]), r.text


def test_ca_rep_008_il_contratto_non_ha_persone_obiettivi_o_classifiche(amb: Amb, m: SimpleNamespace) -> None:
    schemi = amb.client.app.openapi()["components"]["schemas"]  # type: ignore[attr-defined]
    campi = {k for n, s in schemi.items() if n.startswith("Rep") for k in s.get("properties", {})}
    for vietato in ("operator", "account", "patient", "visit_id", "target", "threshold", "rank", "score"):
        assert not [c for c in campi if vietato in c], vietato
    semina(amb.owner, m, [Fatto(G, [T("completata")])])
    testo = chiedi(amb, m.az, m.h).text
    for id_ in (m.paz, m.d, *m.ops):
        assert str(id_) not in testo


def test_registro_e_risposta_parlano_degli_stessi_indicatori(amb: Amb, m: SimpleNamespace) -> None:
    r = amb.client.get(amb.t(m.az, "reporting", "metrics"), headers=m.h).json()
    chiavi = [x["metric_key"] for x in r["items"]]
    # KPI-LOG-10 (costo logistico) chiede le tariffe: ondata 3
    attese = {"VIS": 22, "RIS": 13, "LOG": 9}
    assert sorted(chiavi) == sorted(f"KPI-{g}-{i:02d}" for g, n in attese.items() for i in range(1, n + 1))
    assert {x["metric_key"] for x in chiedi(amb, m.az, m.h).json()["results"]} == set(chiavi) - set(
        indicatori.ELENCHI
    )


def test_una_lettura_troppo_lenta_si_ferma_e_lo_dice(
    amb: Amb, m: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(statistiche.ServizioStatistiche, "tempo_massimo_ms", 1)
    r = chiedi(amb, m.az, m.h)
    assert r.status_code == 503 and r.json()["code"] == statistiche.M_LENTA
    monkeypatch.undo()
    assert chiedi(amb, m.az, m.h).status_code == 200, (
        "la connessione torna buona, senza il limite di tempo addosso"
    )


def test_ca_rep_009_mentre_si_calcola_le_urgenze_passano_e_la_coda_ha_un_limite(
    amb: Amb, m: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    from tests.richieste_ambiente import corpo, riga

    dentro, via = threading.Event(), threading.Event()
    vera = statistiche.ServizioStatistiche._interroga

    async def lenta(self: Any, conn: Any, sessione: Any, domanda: Any) -> Any:
        dentro.set()
        await conn.execute(text("SELECT 1"))  # transazione aperta
        assert await asyncio.to_thread(via.wait, 60)
        return await vera(self, conn, sessione, domanda)

    monkeypatch.setattr(statistiche.ServizioStatistiche, "_interroga", lenta)
    monkeypatch.setattr(statistiche.ServizioStatistiche, "attesa_massima_s", 0.2)
    with ThreadPoolExecutor(1) as fuori:
        prima = fuori.submit(chiedi, amb, m.az, m.h)
        try:
            assert dentro.wait(30)
            seconda = chiedi(amb, m.az, m.h)
            assert (seconda.status_code, seconda.json()["code"]) == (503, statistiche.M_OCCUPATE)
            nuova = corpo(m.paz, riga(m.svc, requested_date="2030-06-03"), priority="urgente")
            h = {**m.h, "Idempotency-Key": str(uuid.uuid4())}
            assert amb.client.post(amb.s(m.az, m.sede, "requests"), headers=h, json=nuova).status_code == 201
            assert not prima.done(), "l'urgenza non ha aspettato la statistica"
        finally:
            via.set()
        assert prima.result(20).status_code == 200


def test_un_posto_per_azienda_e_due_in_tutto() -> None:
    async def prova() -> None:
        servizio = statistiche.ServizioStatistiche(None, None, None)  # type: ignore[arg-type]
        servizio.attesa_massima_s = 0.02
        a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        async with servizio._posto(a):
            with pytest.raises(statistiche.LettureInCoda):
                async with servizio._posto(a):
                    pass
            async with servizio._posto(b):  # un'altra azienda passa
                with pytest.raises(statistiche.LettureInCoda):
                    async with servizio._posto(c):
                        pass
            async with servizio._posto(c):  # chi ha rinunciato non ha lasciato posti presi
                pass
        async with servizio._posto(a):
            pass

    asyncio.run(prova())
