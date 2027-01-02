"""Costi, ricavi e margini stimati, via API (W-REP-005; CA-REP-005-01; TV-REP-005, GX-REP-005; HCM-11 §13 E-04 e §14 ST-T19...22;
KPI-LOG-10 di W-REP-003; DoR M10 §6). Dati e tariffe SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import random
import uuid
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

from tests.account_ambiente import Azienda
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import mondo
from tests.risorse_ambiente import Giro, Risorse, Visita, semina_risorse
from tests.statistiche_ambiente import ROMA, _superutente, istante
from tests.test_statistiche_api import chiedi
from tests.variazioni_ambiente import amb, az  # noqa: F401

pytestmark = pytest.mark.db
G = date(2026, 10, 5)
DOPO = G + timedelta(days=1)
SEMPRE = date(2020, 1, 1)
ORA, IO, KM, RICAVO = "orario_qualifica", "orario_operatore", "chilometro", "ricavo_prestazione"
Tariffa = tuple[str, str | None, float | None, date]


def prezzi(amb: Amb, m: Any, ids: dict[str, uuid.UUID], *righe: Tariffa) -> None:
    """(voce, nome, euro, dal), con i nomi dei fatti; `None` come nome di una prestazione = quella del mondo di prova."""
    colonna = {ORA: "qualification_id", IO: "operator_id", RICAVO: "service_id"}
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        for voce, nome, euro, dal in righe:
            chi = m.svc if voce == RICAVO and nome is None else ids[nome] if nome else None
            campi = {"tenant_id": m.az.id, "rate_kind": voce, "unit": {KM: "km", RICAVO: "visita"}.get(voce, "ora"), "value": euro, "effective_from": dal, "created_by": m.d}  # fmt: skip
            if chi:
                campi[colonna[voce]] = chi
            c.execute(f"INSERT INTO economic_rate_revision ({', '.join(campi)}) VALUES ({', '.join(['%s'] * len(campi))})", list(campi.values()))  # noqa: S608  # fmt: skip


def leggi(amb: Amb, m: Any, **corpo: Any) -> dict[str, Any]:
    """{"ECO-07 total": euro}; `q` qualita, `per` righe per prestazione, `mancano` tariffe da inserire."""
    r = chiedi(amb, m.az, m.h, **corpo)
    assert r.status_code == 200, r.text
    n: dict[str, Any] = {"q": {}}
    for x in r.json()["results"]:
        k = f"{x['metric_key'].removeprefix('KPI-')} {x['measure']}"
        n[k], n["q"][k] = x["value"], x["quality"]
    n["per"] = {x["name"]: x for x in r.json()["services"]}
    n["mancano"] = [(x["kind"], x["name"]) for x in r.json()["missing_rates"]]
    return n


def circa(x: float) -> Any:
    return pytest.approx(x, abs=1e-6)


@pytest.fixture
def m(amb: Amb, az: Azienda) -> SimpleNamespace:
    return mondo(amb, az, giorni=())


def e04(**k: Any) -> Giro:
    """Due visite completate di 30 e 60 minuti, mezz'ora di viaggio, un quarto d'ora di attesa, 12 km."""
    visite = [
        Visita(30, 15, esito="completata", prestazione="v1"),
        Visita(60, esito="completata", prestazione="v2"),
    ]
    return replace(Giro(G, 9, visite, [(10, 5, 4000)] * 3), **k)


BASE: tuple[Tariffa, ...] = ((ORA, "oss", 20, SEMPRE), (KM, None, 0.4, SEMPRE))


def test_e04_st_t19_costi_quote_ricavi_e_margine(amb: Amb, m: SimpleNamespace) -> None:
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04()]))
    prezzi(amb, m, ids, *BASE, (RICAVO, "v1", 25, SEMPRE), (RICAVO, "v2", 45, SEMPRE))
    n = leggi(amb, m)
    attesi = {
        "ECO-02 total": 30, "ECO-03 total": 10, "ECO-04 total": 5, "ECO-05 total": 4.8, "ECO-01 total": 45, "ECO-06 total": 19.8, "ECO-07 total": 49.8,
        "ECO-03 buffer": 5, "ECO-08 mean": 24.9, "LOG-10 mean": 9.9, "ECO-10 total": 70, "ECO-11 total": 20.2, "ECO-12 rate": 100 * 20.2 / 70,
        "ECO-13 completed": 49.8, "ECO-13 unproductive": 0, "ECO-13 open": 0, "ECO-13 unattributed": 0,
    }  # fmt: skip
    assert {k: n[k] for k in attesi} == {k: circa(v) for k, v in attesi.items()}
    assert all(n["q"][k]["status"] == "complete" for k in attesi) and n["mancano"] == []
    assert (n["per"]["v1"]["mean_cost"], n["per"]["v2"]["mean_cost"]) == (circa(16.6), circa(33.2))
    assert (n["per"]["v1"]["margin"], n["per"]["v2"]["margin_rate"]) == (circa(8.4), circa(100 * 11.8 / 45))


def test_ca_rep_005_gx_rep_005_ricavo_mancante_non_e_zero(amb: Amb, m: SimpleNamespace) -> None:
    """ST-T21: senza il ricavo di v2 il margine esclude anche il suo costo, e lo dice. I chilometri restano contati una volta."""
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04()]))
    prezzi(amb, m, ids, *BASE, (RICAVO, "v1", 25, SEMPRE))
    n = leggi(amb, m)
    assert (n["ECO-10 total"], n["ECO-11 total"], n["ECO-05 total"]) == (25, circa(8.4), circa(4.8))
    meta = {"status": "partial", "reason": "missing_rate", "valid_count": 1, "expected_count": 2}
    assert n["q"]["ECO-10 total"] == n["q"]["ECO-11 total"] == n["q"]["ECO-12 rate"] == meta
    assert n["per"]["v2"]["margin"] is n["per"]["v2"]["revenue"] is n["per"]["v2"]["margin_rate"] is None
    assert n["per"]["v2"]["mean_cost"] == circa(33.2) and n["mancano"] == [(RICAVO, "v2")]
    solo = leggi(amb, m, filters={"service_id": str(ids["v2"])})
    assert solo["ECO-11 total"] is None and solo["q"]["ECO-11 total"]["status"] == "unavailable"


def test_st_t21_ricavo_zero_e_una_tariffa_vera(amb: Amb, m: SimpleNamespace) -> None:
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04()]))
    prezzi(amb, m, ids, *BASE, (RICAVO, "v1", 0, SEMPRE), (RICAVO, "v2", 0, SEMPRE))
    n = leggi(amb, m)
    assert (n["ECO-10 total"], n["ECO-11 total"], n["ECO-12 rate"]) == (0, circa(-49.8), None)
    assert n["q"]["ECO-12 rate"]["reason"] == "zero_denominator" and n["mancano"] == []


def test_senza_tariffe_niente_costi_e_l_elenco_di_cio_che_manca(amb: Amb, m: SimpleNamespace) -> None:
    semina_risorse(amb.owner, m, Risorse(giri=[e04()]))
    n = leggi(amb, m)
    eco = [k for k in n["q"] if k.startswith("ECO") or k == "LOG-10 mean"]
    assert len(eco) == 17 and all(
        n[k] is None and n["q"][k]["reason"] == "missing_rate" and n["q"][k]["status"] == "unavailable"
        for k in eco
    )
    assert n["mancano"] == [(KM, None), (ORA, "oss"), (RICAVO, "v1"), (RICAVO, "v2")]


def test_periodo_vuoto_costa_zero(amb: Amb, m: SimpleNamespace) -> None:
    n = leggi(amb, m)
    assert n["ECO-07 total"] == n["ECO-10 total"] == 0 and n["q"]["ECO-07 total"]["status"] == "complete"
    assert n["ECO-08 mean"] is n["ECO-12 rate"] is None and n["per"] == {} and n["mancano"] == []
    assert n["q"]["ECO-08 mean"]["reason"] == n["q"]["ECO-12 rate"]["reason"] == "zero_denominator"
    assert n["q"]["ECO-12 rate"]["expected_count"] == 0, "nessuna visita, non un ricavo a zero"


def test_st_t22_tariffa_nuova_dopo_e_a_mezzanotte(amb: Amb, m: SimpleNamespace) -> None:
    """La tariffa del giorno dopo non tocca quella di prima; un giro che passa la mezzanotte ne usa due."""
    notte = Giro(
        G, 23, [Visita(60, esito="completata")], [(30, 0, 1000), (30, 0, 1000)], mezzo="m2", squadra=("b",)
    )
    notte.visite[0].chi = (("b", "oss"),)
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04(), notte]))
    prezzi(amb, m, ids, *BASE, (ORA, "oss", 24, DOPO), (KM, None, 1, DOPO), (RICAVO, None, 50, DOPO))
    n, d = (
        leggi(amb, m, period_end=DOPO.isoformat()),
        leggi(amb, m, period_start=DOPO.isoformat(), period_end="2026-10-07"),
    )
    # 23-24 a 20 euro (mezz'ora di viaggio, mezz'ora di visita), 0-1 a 24; i chilometri nel giorno in cui si parte
    assert (n["ECO-07 total"], d["ECO-07 total"]) == (circa(49.8 + 20 + 0.4), circa(24 + 1))
    assert (n["ECO-08 mean"], n["per"][next(k for k in n["per"] if k not in ("v1", "v2"))]["cost"]) == (
        circa((49.8 + 45.4) / 3),
        circa(45.4),
    ), "la visita e concordata il 5: tutto il suo costo sta li"
    assert d["ECO-08 mean"] is None and d["ECO-10 total"] == 0
    assert n["ECO-10 total"] is None, "il ricavo vale dal 6, la visita e cominciata il 5"


def test_la_tariffa_della_persona_prevale_e_puo_finire(amb: Amb, m: SimpleNamespace) -> None:
    domani = e04(giorno=DOPO)
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04(), domani]))
    prezzi(amb, m, ids, *BASE, (IO, "a", 30, SEMPRE), (IO, "a", None, DOPO))
    assert leggi(amb, m, period_end=DOPO.isoformat())["ECO-01 total"] == circa(67.5)
    assert leggi(amb, m, period_start=DOPO.isoformat())["ECO-01 total"] == circa(45)


def test_due_persone_due_qualifiche_un_mezzo(amb: Amb, m: SimpleNamespace) -> None:
    """La stessa visita paga tutti e due, i chilometri una volta; il viaggio di chi ha due qualifiche si divide per durata."""
    visite = [
        Visita(60, chi=(("a", "oss"), ("b", "inf")), esito="completata"),
        Visita(30, chi=(("a", "inf"),), esito="completata"),
    ]
    g = Giro(G, 9, visite, [(20, 0, 1000)] * 3, squadra=("a", "b"))
    ids = semina_risorse(amb.owner, m, Risorse(giri=[g]))
    prezzi(amb, m, ids, (ORA, "oss", 10, SEMPRE), (ORA, "inf", 40, SEMPRE), (KM, None, 1, SEMPRE))
    n = leggi(amb, m)
    assert n["ECO-02 total"] == circa(10 + 40 + 20) and n["ECO-05 total"] == circa(3)
    # un'ora di strada a testa: `a` due terzi oss e un terzo inf; `b` tutta inf
    assert n["ECO-03 total"] == circa(10 * 2 / 3 + 40 / 3 + 40)


def test_st_t20_visite_non_riuscite_e_residui_non_spariscono(amb: Amb, m: SimpleNamespace) -> None:
    """`b` e a bordo senza coprire un posto: senza una tariffa sua il costo non si sa, con la tariffa resta non attribuito."""
    visite = [Visita(30, esito="completata"), Visita(30, esito="non_eseguita"), Visita(60)]
    ids = semina_risorse(
        amb.owner, m, Risorse(giri=[Giro(G, 9, visite, [(15, 0, 1000)] * 4, squadra=("a", "b"))])
    )
    prezzi(amb, m, ids, *BASE, (IO, "b", 8, date(2026, 11, 1)))
    n = leggi(amb, m)
    assert n["ECO-07 total"] is None and n["mancano"] == [(IO, None), (RICAVO, n_svc(amb, m))]
    assert n["ECO-02 total"] == circa(40) and n["ECO-08 mean"] == circa(10 + 5 + 0.4)
    prezzi(amb, m, ids, (IO, "b", 8, SEMPRE))
    n = leggi(amb, m)
    parti = [n[f"ECO-13 {k}"] for k in ("completed", "unproductive", "open", "unattributed")]
    assert parti == [circa(15.4), circa(15.4), circa(30.8), circa(8)]
    assert sum(parti) == circa(n["ECO-07 total"])
    (riga,) = n["per"].values()
    assert (riga["completed"], riga["unproductive"], riga["unproductive_cost"]) == (1, 1, circa(15.4))


def n_svc(amb: Amb, m: Any) -> str:
    with psycopg.connect(_superutente(amb.owner)) as c:
        return str(c.execute("SELECT name FROM service_catalog WHERE id = %s", (m.svc,)).fetchone()[0])  # type: ignore[index]


def test_la_pausa_non_e_un_costo_di_attesa(amb: Amb, m: SimpleNamespace) -> None:
    """Arrivo alle 9:15, visita alle 9:30, pausa dalle 9:18 alle 9:27: l'attesa pagata e di sei minuti."""
    turno = [("lavoro", 8.0, 9.3), ("pausa", 9.3, 9.45), ("lavoro", 9.45, 16.0)]
    ids = semina_risorse(amb.owner, m, Risorse(turni=[("a", G, turno)], giri=[e04()]))
    prezzi(amb, m, ids, *BASE)
    n = leggi(amb, m)
    assert n["ECO-04 total"] == circa(2) and n["ECO-01 total"] == circa(42)
    assert n["ECO-08 mean"] == circa((49.8 - 3) / 2), "la pausa esce anche dal costo delle visite"


def test_dopo_un_annullamento_a_mezzo_partito_il_costo_non_si_sa(amb: Amb, m: SimpleNamespace) -> None:
    """DEC-200: il giro riscritto per strada, anche rimasto senza visite, si conta fra i dati mancanti e non vale zero."""
    vuoto = Giro(G, 14, [], [], mezzo="m2", squadra=("b",), durata=40)
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04(), e04(ora=17), vuoto]))
    prezzi(amb, m, ids, *BASE)
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SET LOCAL session_replication_role = replica")
        q = "UPDATE route_block SET rewritten_en_route = true WHERE tenant_id = %s AND planned_departure >= %s"
        assert c.execute(q, (m.az.id, istante(G, 14))).rowcount == 2
    n = leggi(amb, m)
    meta = {"status": "partial", "reason": "missing_data", "valid_count": 1, "expected_count": 3}
    for k in ("ECO-07 total", "ECO-05 total", "ECO-03 total", "ECO-13 completed"):
        assert n["q"][k] == meta, k
    assert n["ECO-07 total"] == circa(49.8) and n["ECO-08 mean"] == circa(24.9)


def test_manca_una_tariffa_e_manca_anche_un_dato(amb: Amb, m: SimpleNamespace) -> None:
    """Il motivo e la tariffa solo se basta a spiegare tutto; quella che manca esce comunque per nome."""
    senza_km = e04(tratte=[(10, 5, 4000), (10, 5, None), (10, 5, 4000)], ora=14)
    altro = e04(giorno=DOPO)
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04(), senza_km, altro]))
    prezzi(amb, m, ids, *BASE, (KM, None, None, DOPO))
    n = leggi(amb, m)
    assert (n["q"]["ECO-07 total"]["reason"], n["q"]["ECO-07 total"]["valid_count"]) == ("missing_data", 1)
    assert (KM, None) in n["mancano"]
    assert leggi(amb, m, period_start=DOPO.isoformat())["q"]["ECO-07 total"]["reason"] == "missing_rate"


def test_giro_senza_tempi_o_senza_chilometri(amb: Amb, m: SimpleNamespace) -> None:
    """Un dato del piano che manca non e una tariffa che manca, e non vale zero."""
    senza = e04(tratte=[], durata=200, mezzo="m2", squadra=("b",))
    for v in senza.visite:
        v.chi = (("b", "oss"),)
    mezzo_km = e04(tratte=[(10, 5, 4000), (10, 5, None), (10, 5, 4000)], ora=14)
    ids = semina_risorse(amb.owner, m, Risorse(giri=[senza, mezzo_km]))
    prezzi(amb, m, ids, *BASE)
    n = leggi(amb, m)
    assert n["ECO-02 total"] == circa(60) and n["q"]["ECO-02 total"]["status"] == "complete"
    assert n["ECO-01 total"] == circa(45) and n["q"]["ECO-01 total"]["valid_count"] == 1
    assert n["ECO-07 total"] is None and n["q"]["ECO-07 total"]["reason"] == "missing_data"
    assert n["ECO-08 mean"] is None and n["q"]["ECO-08 mean"] == {
        "status": "unavailable",
        "reason": "missing_data",
        "valid_count": 0,
        "expected_count": 4,
    }


def test_un_filtro_vale_per_le_visite_non_per_il_periodo(amb: Amb, m: SimpleNamespace) -> None:
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04()]))
    prezzi(amb, m, ids, *BASE, (RICAVO, "v1", 25, SEMPRE))
    n = leggi(amb, m, filters={"service_id": str(ids["v1"])})
    assert n["ECO-07 total"] is None and n["q"]["ECO-07 total"]["reason"] == "filter_not_supported"
    assert n["ECO-08 mean"] == circa(16.6) and list(n["per"]) == ["v1"] and n["mancano"] == []


def test_una_tariffa_superata_non_conta_e_le_sedi_si_sommano(amb: Amb, m: SimpleNamespace) -> None:
    altrove = e04(sede=m.az.s2, mezzo="m2", squadra=("b",))
    for v in altrove.visite:
        v.chi = (("b", "oss"),)
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04(), altrove]))
    prezzi(amb, m, ids, (ORA, "oss", 99, SEMPRE), (KM, None, 0.4, SEMPRE))
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        c.execute("UPDATE economic_rate_revision SET superseded_at = now(), superseded_by = %s WHERE tenant_id = %s AND rate_kind = %s", (m.d, m.az.id, ORA))  # fmt: skip
    prezzi(amb, m, ids, (ORA, "oss", 20, SEMPRE))
    una, tutte = leggi(amb, m, site_ids=[str(m.sede)]), leggi(amb, m)
    assert (una["ECO-07 total"], tutte["ECO-07 total"]) == (circa(49.8), circa(99.6))


def _oracolo(giri: list[Giro], prezzo: Any, da: date, a: date) -> dict[str, float]:
    """Minuto per minuto, senza intervalli ne quote precalcolate: un modo diverso di fare lo stesso conto."""
    n: dict[str, float] = defaultdict(float)
    for g in giri:
        durate = {p: [(v.durata, q, v) for v in g.visite for c, q in v.chi if c == p] for p in g.squadra}
        tutte = sum(v.durata for v in g.visite)
        t = istante(g.giorno, g.ora)
        costo: dict[int, float] = defaultdict(float)

        def spendi(
            tipo: str, minuti: float, fine: datetime, di: Visita | None, costo: dict[int, float] = costo
        ) -> None:
            for k in range(int(minuti)):
                quando = (fine - timedelta(minutes=minuti - k)).astimezone(ROMA).date()
                for p in g.squadra:  # noqa: B023
                    quote = [(1.0, q, v) for _, q, v in durate[p] if v is di] if di else [(d / sum(x[0] for x in durate[p]), q, v) for d, q, v in durate[p]]  # noqa: B023  # fmt: skip
                    for quota, q, v in quote:
                        euro = quota * prezzo(p, q, quando) / 60
                        costo[id(v)] += euro
                        if da <= quando < a:
                            n[tipo] += euro

        def km(metri: int, parte: datetime, costo: dict[int, float] = costo) -> None:
            giorno = parte.astimezone(ROMA).date()
            for v in g.visite:  # noqa: B023
                euro = metri / 1000 * prezzo(None, None, giorno) * v.durata / tutte  # noqa: B023
                costo[id(v)] += euro
                n["km"] += euro if da <= giorno < a else 0

        for i, (viaggio, margine, metri) in enumerate(g.tratte):
            km(metri or 0, t)
            t += timedelta(minutes=viaggio)
            spendi("viaggio", viaggio, t, None)
            t += timedelta(minutes=margine)
            if i < len(g.visite):
                v = g.visite[i]
                t += timedelta(minutes=v.attesa)
                spendi("attesa", v.attesa, t, None)
                if v.esito == "completata" and da <= t.astimezone(ROMA).date() < a:
                    n["fatte"] += 1
                    fatta = v
                    t += timedelta(minutes=v.durata)
                    spendi("servizio", v.durata, t, v)
                    g.__dict__.setdefault("contate", []).append(fatta)
                else:
                    t += timedelta(minutes=v.durata)
                    spendi("servizio", v.durata, t, v)
        n["costo fatte"] += sum(costo[id(v)] for v in g.__dict__.get("contate", []))
    return n


def test_calcolo_indipendente_con_tariffe_che_cambiano(amb: Amb, m: SimpleNamespace) -> None:
    caso = random.Random(20270102)  # noqa: S311
    giri = []
    for i in range(24):
        squadra = (f"p{i}", f"s{i}") if caso.random() < 0.5 else (f"p{i}",)
        visite = []
        for _ in range(caso.randint(1, 3)):
            chi = tuple((p, caso.choice(("oss", "inf"))) for p in squadra)
            visite.append(
                Visita(
                    caso.randrange(10, 90, 5),
                    caso.choice((0, 0, 20)),
                    chi,
                    caso.choice(("completata", "completata", "interrotta")),
                )
            )
        tratte = [(caso.randint(1, 40), caso.randint(0, 9), caso.randint(0, 9000)) for _ in range(len(visite) + 1)]  # fmt: skip
        # tutti fra il 5 e il 8 ottobre, anche a cavallo della mezzanotte e dei bordi del periodo
        giri.append(
            Giro(
                G + timedelta(days=i % 4), caso.choice((6.5, 12, 22, 23.25)), visite, tratte, squadra, f"m{i}"
            )
        )
    ids = semina_risorse(amb.owner, m, Risorse(giri=giri))
    listino: list[Tariffa] = [
        (ORA, "oss", 19.5, SEMPRE), (ORA, "oss", 21, DOPO), (ORA, "inf", 33, SEMPRE), (ORA, "inf", 31.25, date(2026, 10, 7)),
        *((IO, f"p{i}", 40 + i, DOPO) for i in range(0, 24, 3)), *((IO, f"p{i}", None, date(2026, 10, 7)) for i in range(0, 24, 6)), (KM, None, 0.45, SEMPRE), (KM, None, 0.5, date(2026, 10, 7)),
    ]  # fmt: skip
    prezzi(amb, m, ids, *listino)

    def prezzo(p: str | None, q: str | None, g: date) -> float:
        def vale(voce: str, nome: str | None) -> float | None:
            righe = [x for x in listino if x[:2] == (voce, nome) and x[3] <= g]
            return max(righe, key=lambda x: x[3])[2] if righe else None

        if p is None:
            return vale(KM, None) or 0
        mia = vale(IO, p)
        return mia if mia is not None else vale(ORA, q) or 0

    da, a = DOPO, date(2026, 10, 8)
    n = leggi(amb, m, period_start=da.isoformat(), period_end=a.isoformat())
    o = _oracolo(giri, prezzo, da, a)
    assert min(o.values()) > 0
    assert n["ECO-02 total"] == circa(o["servizio"]) and n["ECO-03 total"] == circa(o["viaggio"])
    assert n["ECO-04 total"] == circa(o["attesa"]) and n["ECO-05 total"] == circa(o["km"])
    assert n["ECO-08 mean"] == circa(o["costo fatte"] / o["fatte"])
    assert sum(
        n[f"ECO-13 {k}"] for k in ("completed", "unproductive", "open", "unattributed")
    ) == circa(n["ECO-07 total"])  # fmt: skip


def test_solo_le_visite_completate_danno_ricavo(amb: Amb, m: SimpleNamespace) -> None:
    """DEC-200: interrotte e non eseguite costano e non rendono, anche se la visita interrotta era cominciata."""
    visite = [Visita(30, esito="completata"), Visita(30, esito="interrotta"), Visita(30, esito="non_eseguita")]  # fmt: skip
    ids = semina_risorse(amb.owner, m, Risorse(giri=[Giro(G, 9, visite, [(15, 0, 1000)] * 4)]))
    prezzi(amb, m, ids, *BASE, (RICAVO, None, 50, SEMPRE))
    n = leggi(amb, m)
    una = 10 + 20 / 3 + 1.6 / 3  # mezz'ora di visita, un terzo di un'ora di strada, un terzo di 4 km
    assert (n["ECO-10 total"], n["ECO-11 total"]) == (50, circa(50 - una))
    assert (n["ECO-13 completed"], n["ECO-13 unproductive"]) == (circa(una), circa(2 * una))
    (r,) = n["per"].values()
    assert (r["revenue_count"], r["margin_count"], r["unproductive"]) == (1, 1, 2)


def test_il_margine_esclude_il_ricavo_di_una_visita_dal_costo_sconosciuto(amb: Amb, m: SimpleNamespace) -> None:  # fmt: skip
    senza_km = e04(tratte=[(10, 5, 4000), (10, 5, None), (10, 5, 4000)], ora=14)
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04(), senza_km]))
    prezzi(amb, m, ids, *BASE, (RICAVO, "v1", 25, SEMPRE), (RICAVO, "v2", 45, SEMPRE))
    n = leggi(amb, m)
    assert (n["ECO-10 total"], n["ECO-11 total"]) == (140, circa(20.2))
    assert n["ECO-12 rate"] == circa(100 * 20.2 / 70)
    meta = {"status": "partial", "reason": "missing_data", "valid_count": 2, "expected_count": 4}
    assert n["q"]["ECO-11 total"] == n["q"]["ECO-12 rate"] == meta
    assert (n["per"]["v1"]["margin"], n["per"]["v1"]["margin_count"]) == (circa(8.4), 1)


def test_piani_sostituiti_e_preparazione_non_costano(amb: Amb, m: SimpleNamespace) -> None:
    vecchio = e04(attivo=False, mezzo="m2")
    turno = [("lavoro", 8.0, 9.6), ("pausa", 9.6, 9.8), ("lavoro", 9.8, 16.0)]
    r = Risorse(giri=[e04(preparazione=20), vecchio], turni=[("a", G, turno)])
    ids = semina_risorse(amb.owner, m, r)  # arrivo 9:35, visita 9:50: la pausa 9:36-9:48 e nell'attesa
    prezzi(amb, m, ids, *BASE)
    assert leggi(amb, m)["ECO-04 total"] == circa(1)
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SET LOCAL session_replication_role = replica")
        q = "UPDATE shift_revision SET superseded_at = clock_timestamp() WHERE tenant_id = %s"
        assert c.execute(q, (m.az.id,)).rowcount == 1
    n = leggi(amb, m)
    attesi = {"ECO-03 total": 10, "ECO-04 total": 5, "ECO-05 total": 4.8, "ECO-07 total": 49.8}
    assert {k: n[k] for k in attesi} == {k: circa(v) for k, v in attesi.items()}


def test_il_ricavo_e_quello_del_giorno_in_cui_la_visita_comincia(amb: Amb, m: SimpleNamespace) -> None:
    notte = Giro(G, 23, [Visita(30, esito="completata", concordata=23.5)], [(70, 0, 1000), (30, 0, 1000)])
    ids = semina_risorse(amb.owner, m, Risorse(giri=[notte]))
    prezzi(amb, m, ids, *BASE, (RICAVO, None, 40, SEMPRE), (RICAVO, None, 50, DOPO))
    assert leggi(amb, m, period_end=DOPO.isoformat())["ECO-10 total"] == 50


def test_il_costo_non_scrive_niente(amb: Amb, m: SimpleNamespace) -> None:
    """CA-REP-005-01: nessuna scrittura contabile. Il calcolo non aggiunge righe da nessuna parte, e nel database non c'e una tabella
    che assomigli a una fattura o a una paga."""
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04()]))
    prezzi(amb, m, ids, *BASE, (RICAVO, "v1", 25, SEMPRE), (RICAVO, "v2", 45, SEMPRE))

    def righe() -> dict[str, int]:
        with psycopg.connect(_superutente(amb.owner)) as c:
            nomi = [r[0] for r in c.execute("SELECT relname FROM pg_class WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace")]  # fmt: skip
            return {n: c.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in nomi}  # type: ignore[index]  # noqa: S608

    prima = righe()
    assert leggi(amb, m)["ECO-11 total"] == circa(20.2)
    cambiate = {n for n, k in righe().items() if k != prima[n]}
    # `report_run`: il risultato appena letto, che resta un'ora (DEC-205); non e una scrittura contabile
    assert cambiate <= {"security_audit_event", "report_run"}, cambiate
    assert "economic_rate_revision" in prima
    assert not [n for n in prima if any(p in n for p in ("invoice", "payroll", "ledger", "fattur", "budget"))]
