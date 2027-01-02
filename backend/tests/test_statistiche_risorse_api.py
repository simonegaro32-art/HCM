"""Statistiche su operatori, mezzi e viaggi, via API (W-REP-003, W-REP-004; CA-REP-003-01, CA-REP-004-01; TV-REP-003, TV-REP-004;
HCM-11 §13 E-03, E-05 e §14 ST-T09...18; DoR M10 §5). Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import random
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

from hcm_backend import indicatori, stime, viaggi
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import Amb, D
from tests.pian_ambiente import mondo
from tests.previsioni_ambiente import ricalcola  # noqa: F401 (fixture usata da `giro`)
from tests.risorse_ambiente import Giro, Risorse, Visita, semina_risorse
from tests.statistiche_ambiente import _superutente, istante
from tests.test_giri_api import tre
from tests.test_statistiche_api import chiedi
from tests.variazioni_ambiente import amb, annulla_visita, az  # noqa: F401

pytestmark = pytest.mark.db
G = date(2026, 10, 5)
DOPO = G + timedelta(days=1)
SEMPRE = date(2020, 1, 1)
OTTO = [("lavoro", 8.0, 16.0)]


def leggi(amb: Amb, m: Any, h: Any = None, **corpo: Any) -> dict[str, Any]:
    """{"RIS-05 planned_rate": valore}; `q` = qualita, `per` = righe per qualifica."""
    r = chiedi(amb, m.az, h or m.h, **corpo)
    assert r.status_code == 200, r.text
    n: dict[str, Any] = {"q": {}, "_": r.json()}
    for x in r.json()["results"]:
        k = f"{x['metric_key'].removeprefix('KPI-')} {x['measure']}"
        n[k], n["q"][k] = x["value"], x["quality"]
    n["per"] = {x["name"]: x for x in r.json()["qualifications"] or []}
    return n


@pytest.fixture
def m(amb: Amb, az: Azienda) -> SimpleNamespace:
    return mondo(amb, az, giorni=())


def test_e03_due_persone_un_mezzo(amb: Amb, m: SimpleNamespace) -> None:
    """ST-T09, ST-T18: 12 km e mezz'ora di strada una volta sola; un'ora-persona di viaggio, un'ora e mezza di visita."""
    chi = (("a", "oss"), ("b", "inf"))
    g = Giro(G, 9, [Visita(45, chi=chi)], [(20, 5, 8000), (10, 5, 4000)], squadra=("a", "b"), preparazione=15)
    semina_risorse(amb.owner, m, Risorse(giri=[g]))
    n = leggi(amb, m)
    assert n["LOG-01 planned"] == 12 and n["LOG-02 planned"] == pytest.approx(0.5)
    assert n["LOG-02 buffer"] == pytest.approx(1 / 6), "il margine non e viaggio"
    assert n["LOG-03 planned"] == pytest.approx(1) and n["RIS-07 planned"] == pytest.approx(1.5)
    assert n["LOG-06 planned_rate"] == pytest.approx(200 / 3)
    assert (n["LOG-04 planned"], n["LOG-05 planned"]) == (0, 1), "la preparazione del mezzo non e un'attesa"
    assert n["RIS-11 planned"] == pytest.approx(100 / 60) and n["RIS-11 count"] == 1
    assert n["RIS-03 planned"] == pytest.approx(200 / 60)
    assert n["RIS-05 planned_rate"] is None and n["q"]["RIS-05 planned_rate"]["reason"] == "zero_denominator"


def test_st_t10_st_t12_st_t13_l_effettivo_non_si_deduce_dal_piano(amb: Amb, m: SimpleNamespace) -> None:
    semina_risorse(
        amb.owner, m, Risorse(giri=[Giro(G, 9, [Visita(esito="completata")], [(10, 0, 5000)] * 2)])
    )
    n = leggi(amb, m)
    mancano = [
        k
        for k in n["q"]
        if k.startswith("LOG-0") and not k.endswith(("planned", "planned_rate", "buffer"))  # LOG-10: economia
    ]
    assert len(mancano) == 9
    for k in (*mancano, "RIS-06 actual", "RIS-06 actual_rate", "RIS-12 actual_rate"):
        assert (
            n[k] is None and n["q"][k]["status"] == "unavailable" and n["q"][k]["reason"] == "not_measured"
        ), k


def test_e05_st_t14_assenza_dopo_la_conferma(amb: Amb, m: SimpleNamespace) -> None:
    """Turno di 8 ore, mezz'ora di pausa, un'ora di assenza: 6,5 ore. Cinque impegnate, una nell'assenza."""
    turno = [("lavoro", 8.0, 12.0), ("pausa", 12.0, 12.5), ("lavoro", 12.5, 16.0)]
    giri = [Giro(G, 8, [Visita(120)], [(0, 0, 0)] * 2), Giro(G, 12.5, [Visita(180)], [(0, 0, 0)] * 2)]
    r = Risorse(turni=[("a", G, turno)], assenze=[("a", istante(G, 15), istante(G, 16))], giri=giri)
    r.giri[1].ora = 13.0  # 13-16: l'ultima ora cade nell'assenza
    semina_risorse(amb.owner, m, r)
    n = leggi(amb, m)
    assert (n["RIS-01 count"], n["RIS-02 total"], n["RIS-03 planned"]) == (1, 6.5, 5)
    assert (n["RIS-04 planned"], n["RIS-13 people"]) == (2.5, 1)
    assert n["RIS-05 planned_rate"] == pytest.approx(100 * 4 / 6.5)


def test_ca_rep_004_st_t15_due_qualifiche_una_persona(amb: Amb, m: SimpleNamespace) -> None:
    oss, inf = ("oss", SEMPRE, None), ("inf", SEMPRE, None)
    r = Risorse(
        turni=[("a", G, [("lavoro", 8.0, 15.0)]), ("b", G, [("lavoro", 8.0, 15.0)])],
        qualifiche={"a": [oss, inf], "b": [oss, ("inf", SEMPRE, DOPO)]},
        giri=[
            Giro(
                G,
                8,
                [Visita(60, chi=((p, "oss"),)), Visita(30, chi=((p, "inf"),))],
                [(10, 0, None)] * 3,
                (p,),
                f"m{p}",
            )
            for p in "ab"
        ],
    )
    semina_risorse(amb.owner, m, r)
    n = leggi(amb, m)
    assert (n["RIS-01 count"], n["RIS-02 total"], n["RIS-03 planned"]) == (2, 14, 4)
    per = n["per"]
    assert per["oss"]["available_hours"] == per["inf"]["available_hours"] == 14, (
        "insiemi sovrapposti, non si sommano"
    )
    # due ore di giro a testa divise 60 a 30 fra i due posti: viaggi compresi
    assert per["oss"]["saturation"] == pytest.approx(100 * 2 * (4 / 3) / 14)
    assert per["inf"]["saturation"] == pytest.approx(100 * 2 * (2 / 3) / 14)
    assert (per["oss"]["planned_service_hours"], per["inf"]["planned_service_hours"]) == (2, 1)
    # la qualifica tolta dal 6 ottobre non vale piu; il turno del 5 si
    assert leggi(amb, m, period_start=DOPO.isoformat())["per"] == {}


def test_una_persona_sola_con_la_qualifica(amb: Amb, m: SimpleNamespace) -> None:
    """Il suo numero non si mostra, e nemmeno il piu piccolo degli altri: con il totale lo direbbe."""
    oss: list[tuple[str, date, date | None]] = [("oss", SEMPRE, None)]
    q = {
        "a": [*oss, ("inf", SEMPRE, None)],
        "b": [*oss, ("inf", SEMPRE, None)],
        "c": [*oss, ("solo", SEMPRE, None)],
    }
    semina_risorse(amb.owner, m, Risorse(turni=[(p, G, OTTO) for p in "abc"], qualifiche=q))
    per = leggi(amb, m)["per"]
    assert {k: (v["people"], v["available_hours"]) for k, v in per.items()} == {
        "oss": (3, 24),
        "inf": (2, None),
        "solo": (1, None),
    }
    assert (
        per["solo"]["hidden"] == ["available_hours", "saturation"]
        and per["solo"]["planned_service_hours"] == 0
    )
    assert per["inf"]["hidden"] == ["available_hours"]


def test_due_persone_in_turno_ma_una_sola_ha_lavorato(amb: Amb, m: SimpleNamespace) -> None:
    """REQ-REP-008: ogni numero guarda chi ci sta dietro, non quante persone ha la riga."""
    giro = Giro(G, 9, [Visita(60, esito="completata")], [(0, 0, 0)] * 2)
    oss: dict[str, list[tuple[str, date, date | None]]] = {p: [("oss", SEMPRE, None)] for p in "ab"}
    semina_risorse(amb.owner, m, Risorse(turni=[(p, G, OTTO) for p in "ab"], qualifiche=oss, giri=[giro]))
    r = leggi(amb, m)["per"]["oss"]
    assert (r["people"], r["available_hours"]) == (2, 16)
    assert r["hidden"] == ["saturation", "planned_service_hours", "actual_service_hours"]
    assert r["saturation"] is r["planned_service_hours"] is r["actual_service_hours"] is None


def test_rientro_a_mezzanotte_e_deviazione_per_una_visita_tolta(amb: Amb, m: SimpleNamespace) -> None:
    sera = Giro(G, 23, [Visita(40)], [(10, 0, 1000)] * 2)
    deviato = Giro(G, 9, [Visita(40)], [(10, 0, 1000)] * 2, mezzo="m2")
    semina_risorse(amb.owner, m, Risorse(giri=[sera, deviato]))
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SET LOCAL session_replication_role = replica")
        q = "UPDATE route_block SET rewritten_en_route = true WHERE tenant_id = %s AND planned_departure = %s"
        assert c.execute(q, (m.az.id, istante(G, 9))).rowcount == 1
    oggi, domani = leggi(amb, m, period_end=DOPO.isoformat()), leggi(amb, m, period_start=DOPO.isoformat())
    assert (oggi["LOG-05 planned"], domani["LOG-05 planned"]) == (2, 0)
    q1 = oggi["q"]["LOG-01 planned"]
    assert (oggi["LOG-01 planned"], q1["valid_count"], q1["expected_count"]) == (2, 2, 4)
    assert oggi["q"]["LOG-02 planned"]["status"] == "partial"


def test_un_rientro_accorciato_non_e_un_viaggio_completo(amb: Amb, m: SimpleNamespace) -> None:
    semina_risorse(amb.owner, m, Risorse(giri=[Giro(G, 9, [Visita(40)], [(10, 0, 1000)] * 2)]))
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SET LOCAL session_replication_role = replica")
        q = "UPDATE route_leg SET nominal_travel_s = 1800 WHERE tenant_id = %s AND planned_departure > %s"
        assert c.execute(q, (m.az.id, istante(G, 9.5))).rowcount == 1
    n = leggi(amb, m)
    assert n["LOG-02 planned"] is None and n["LOG-01 planned"] is None, (
        "durata e minuti non tornano: non si sa"
    )
    assert n["q"]["LOG-02 planned"] == {
        "status": "unavailable",
        "reason": "missing_data",
        "valid_count": 0,
        "expected_count": 1,
    }


def test_il_valore_di_una_persona_sola_non_si_ricava_dal_totale(amb: Amb, m: SimpleNamespace) -> None:
    """HCM-11 §9: con una cella nascosta sola, la differenza dal totale la direbbe."""
    z: list[Any] = [(0, 0, 0)] * 2
    giri = [Giro(G, 9, [Visita(60)], z), Giro(G, 9, [Visita(30, chi=(("b", "oss"),))], z, ("b",), "m2"),
            Giro(G, 11, [Visita(30, chi=(("c", "inf"),))], z, ("c",), "m3")]  # fmt: skip
    semina_risorse(amb.owner, m, Risorse(giri=giri))
    n = leggi(amb, m)
    assert n["RIS-07 planned"] == 2
    for k in ("oss", "inf"):
        assert (
            n["per"][k]["planned_service_hours"] is None and "planned_service_hours" in n["per"][k]["hidden"]
        )


def test_la_pausa_dell_altra_sede_non_toglie_attesa(amb: Amb, m: SimpleNamespace) -> None:
    vecchio = [("lavoro", 8.0, 9.0), ("pausa", 9.0, 9.5), ("lavoro", 9.5, 16.0)]
    giro = Giro(G, 9, [Visita(30, attesa=30)], [(0, 0, 0)] * 2, sede=m.az.s2)
    semina_risorse(
        amb.owner, m, Risorse(turni=[("a", G, vecchio)], turni_altrove=[("a", G, OTTO)], giri=[giro])
    )
    assert leggi(amb, m)["LOG-04 planned"] == 0.5


def test_qualifica_scaduta_a_meta_periodo(amb: Amb, m: SimpleNamespace) -> None:
    turni = [(p, g, OTTO) for p in "ab" for g in (G, DOPO)]
    semina_risorse(
        amb.owner,
        m,
        Risorse(turni=turni, qualifiche={"a": [("oss", SEMPRE, DOPO)], "b": [("oss", SEMPRE, None)]}),
    )
    n = leggi(amb, m)
    assert n["RIS-02 total"] == 32 and n["per"]["oss"]["available_hours"] == 24


def test_st_t16_trasferimento_ore_disgiunte_persona_unica(amb: Amb, m: SimpleNamespace) -> None:
    """Il turno nella prima sede resta scritto anche dopo il trasferimento: vale solo finche ci lavora davvero."""
    r = Risorse(
        turni=[("a", G, OTTO), ("a", DOPO, OTTO)], turni_altrove=[("a", DOPO, OTTO)],
        trasferimenti=[("a", istante(DOPO, 0), istante(DOPO, 24))],
        giri=[Giro(DOPO, 9, [Visita(60)], [(0, 0, 0)] * 2)],  # confermato nella prima sede, poi trasferito
    )  # fmt: skip
    semina_risorse(amb.owner, m, r)
    n = leggi(amb, m)
    assert (n["RIS-01 count"], n["RIS-02 total"], n["RIS-13 people"]) == (1, 16, 1)
    una, due = (leggi(amb, m, site_ids=[str(s)]) for s in (m.sede, m.az.s2))
    assert (una["RIS-02 total"], due["RIS-02 total"], una["RIS-01 count"], due["RIS-01 count"]) == (
        8,
        8,
        1,
        1,
    )


def test_non_attivo_dal_momento_in_cui_lo_diventa(amb: Amb, m: SimpleNamespace) -> None:
    turni = [(p, G, OTTO) for p in "ab"]
    semina_risorse(
        amb.owner,
        m,
        Risorse(turni=turni, non_attivi=[("a", istante(G, 10))], assenze=[("b", istante(G, 12), None)]),
    )
    assert leggi(amb, m)["RIS-02 total"] == 2 + 4


def test_st_t17_mezzo_fermo_e_orari_sconosciuti(amb: Amb, m: SimpleNamespace) -> None:
    giri = [
        Giro(G, 9, [Visita(60)], [(30, 0, 1000)] * 2),
        Giro(G, 9, [Visita(60, chi=(("b", "oss"),))], [(30, 0, 1000)] * 2, ("b",), "m2"),
    ]
    semina_risorse(amb.owner, m, Risorse(giri=giri, fermi=[("m1", istante(G, 10), None)]))
    n = leggi(amb, m)
    assert (n["RIS-11 count"], n["RIS-11 planned"], n["RIS-13 vehicles"]) == (2, 4, 1)
    for k in ("RIS-09 count", "RIS-10 total", "RIS-11 difference", "RIS-12 planned_rate"):
        assert n[k] is None and n["q"][k]["reason"] == "missing_data", k


def test_st_t11_attesa_nel_giro_senza_pausa_e_senza_margine(amb: Amb, m: SimpleNamespace) -> None:
    turno = [("lavoro", 8.0, 10.5), ("pausa", 10.5, 10.75), ("lavoro", 10.75, 16.0)]
    visite = [Visita(60), Visita(30, attesa=50)]  # 9:10-10:10, arrivo 10:20, inizio 11:10
    tratte: list[Any] = [(10, 0, 1), (5, 5, 1), (10, 0, 1)]
    semina_risorse(amb.owner, m, Risorse(turni=[("a", G, turno)], giri=[Giro(G, 9, visite, tratte)]))
    assert leggi(amb, m)["LOG-04 planned"] == pytest.approx(35 / 60)


def test_giro_senza_tempi_e_tratte_senza_chilometri_si_dicono(amb: Amb, m: SimpleNamespace) -> None:
    intero = Giro(G, 8, [Visita(30)], [(10, 0, 3000), (10, 0, None)])
    monco = Giro(G, 11, [Visita(30), Visita(30)], [], durata=90)
    semina_risorse(
        amb.owner, m, Risorse(giri=[intero, monco, Giro(G, 15, [Visita()], [(9, 0, 9)] * 2, attivo=False)])
    )
    n = leggi(amb, m)
    assert n["LOG-01 planned"] == 3 and n["q"]["LOG-01 planned"] == {
        "status": "partial", "reason": "missing_data", "valid_count": 1, "expected_count": 5,
    }  # fmt: skip
    assert n["LOG-02 planned"] == pytest.approx(1 / 3) and n["q"]["LOG-02 planned"]["status"] == "partial"
    assert n["LOG-06 planned_rate"] == pytest.approx(100 * 20 / 30), (
        "stessa base: il giro senza tempi resta fuori"
    )
    assert n["RIS-07 planned"] == 1.5 and n["LOG-05 planned"] == 2
    solo = leggi(amb, m, period_start=DOPO.isoformat())
    assert (solo["LOG-01 planned"], solo["q"]["LOG-01 planned"]["status"]) == (0, "complete")


def test_ore_svolte_solo_dove_si_sa_chi_ha_lavorato(amb: Amb, m: SimpleNamespace) -> None:
    due = (("a", "oss"), ("b", "oss"))
    z: list[Any] = [(0, 0, 0)] * 2
    giri = [
        Giro(G, 8, [Visita(30, esito="completata", svolta=45)], z), Giro(G, 9, [Visita(30, esito="interrotta", svolta=15, chi=(("b", "oss"),))], z, ("b",), "m2"),
        Giro(G, 10, [Visita(30, esito="non_eseguita")], z), Giro(G, 11, [Visita(30, esito="completata", chi=due)], z, ("a", "b")),
        Giro(G, 12, [Visita(30)], z),
    ]  # fmt: skip
    ids = semina_risorse(amb.owner, m, Risorse(giri=giri))
    n = leggi(amb, m)
    assert n["RIS-07 planned"] == 3 and n["RIS-07 actual"] == 1
    assert n["q"]["RIS-07 actual"] == {
        "status": "partial", "reason": "insufficient_coverage", "valid_count": 3, "expected_count": 5,
    }  # fmt: skip
    oss = n["per"]["oss"]
    assert (oss["actual_service_hours"], oss["actual_quality"]["status"], oss["saturation"]) == (
        1,
        "partial",
        None,
    )
    assert oss["hidden"] == [] and oss["actual_quality"] == n["q"]["RIS-07 actual"]
    assert all(str(i) not in str(n["_"]) for i in ids.values())
    domani = Giro(DOPO, 9, [Visita(30)], z)
    semina_risorse(amb.owner, m, Risorse(giri=[domani]))
    n = leggi(amb, m, period_start=DOPO.isoformat())
    assert n["RIS-07 actual"] is None and n["q"]["RIS-07 actual"]["reason"] == "pending_outcome"
    assert n["per"]["oss"]["actual_quality"]["reason"] == "pending_outcome"


def test_confini_del_periodo_tagliano_i_tempi_non_i_chilometri(amb: Amb, m: SimpleNamespace) -> None:
    """Un giro dalle 23 all'una: prima tratta 23:00-23:30, visita 23:30-0:20, ritorno 0:20-1:00."""
    g = Giro(G, 23, [Visita(50, esito="completata")], [(30, 0, 10_000), (30, 10, 7000)])
    semina_risorse(amb.owner, m, Risorse(giri=[g]))
    prima = leggi(amb, m, period_end=DOPO.isoformat())
    dopo = leggi(amb, m, period_start=DOPO.isoformat())
    chiavi = (
        "RIS-03 planned",
        "RIS-11 planned",
        "LOG-02 planned",
        "LOG-02 buffer",
        "RIS-07 planned",
        "RIS-07 actual",
    )
    atteso = [60, 60, 30, 0, 30, 30], [60, 60, 30, 10, 20, 20]
    for n, minuti in zip((prima, dopo), atteso, strict=True):
        assert [n[k] * 60 for k in chiavi] == pytest.approx(minuti)
    assert (prima["LOG-01 planned"], dopo["LOG-01 planned"]) == (10, 7)
    assert (prima["LOG-05 planned"], dopo["LOG-05 planned"]) == (0, 1)


def test_calcolo_indipendente_minuto_per_minuto(amb: Amb, m: SimpleNamespace) -> None:
    """G-M10: turni, assenze e giri a caso (seme fisso) su dieci giorni; gli stessi numeri contando i minuti uno per uno."""
    z = random.Random(11)  # noqa: S311
    r = Risorse()
    turni: list[Any] = []
    liberi: dict[str, set[int]] = {}
    impegni: dict[str, set[int]] = {}
    persone = [f"p{i}" for i in range(6)]
    qual = {p: z.sample(["oss", "inf", "fkt"], z.randint(1, 3)) for p in persone}
    r.qualifiche = {p: [(q, SEMPRE, None) for q in qs] for p, qs in qual.items()}
    km = viaggio = viaggio_persone = attesa = 0
    fermo: dict[str, set[int]] = {}
    per_q: dict[str, float] = {"oss": 0, "inf": 0, "fkt": 0}
    fuori_mezzo = mezzo_min = 0
    for g in range(10):
        giorno, base = G + timedelta(days=g), g * 1440
        for p in persone:
            da, pausa = z.randint(7, 9), z.randint(12, 13)
            a = da + 8
            turni.append(
                (
                    p,
                    giorno,
                    [("lavoro", da, pausa), ("pausa", pausa, pausa + 0.5), ("lavoro", pausa + 0.5, a)],
                )
            )
            ore = {base + x for x in range(da * 60, a * 60)} - {
                base + x for x in range(pausa * 60, pausa * 60 + 30)
            }
            if z.random() < 0.3:
                s = z.randint(6, 15)
                r.assenze.append((p, istante(giorno, s), istante(giorno, s + 3)))
                ore -= {base + x for x in range(s * 60, (s + 3) * 60)}
            liberi[p] = liberi.get(p, set()) | ore
            if z.random() < 0.8:
                visite: list[Visita] = []
                tratte: list[Any] = []
                t = z.randint(7, 15) * 60 + z.randint(0, 59)
                inizio, pesi = t, {"oss": 0, "inf": 0, "fkt": 0}
                pausa_min = {pausa * 60 + x for x in range(30)}
                for _ in range(z.randint(1, 3)):
                    v, mg, metri = z.randint(1, 20), z.randint(0, 9), z.randint(100, 9000)
                    tratte.append((v, mg, metri))
                    w, d, q = z.randint(0, 20), z.randint(10, 60), z.choice(qual[p])
                    visite.append(Visita(d, w, ((p, q),)))
                    t += v + mg
                    attesa += len(set(range(t, t + w)) - pausa_min)
                    t += w + d
                    pesi[q] += d
                    km, viaggio = km + metri, viaggio + v
                v, mg, metri = z.randint(1, 20), z.randint(0, 9), z.randint(100, 9000)
                tratte.append((v, mg, metri))
                km, viaggio, t = km + metri, viaggio + v, t + v + mg
                r.giri.append(Giro(giorno, inizio / 60, visite, tratte, (p,), f"m{p}"))
                occupato = {base + x for x in range(inizio, t)}
                impegni[p] = impegni.get(p, set()) | occupato
                mezzo_min += len(occupato)
                for q, peso in pesi.items():
                    per_q[q] += len(occupato & ore) * peso / sum(pesi.values())
                if z.random() < 0.3:
                    r.fermi.append((f"m{p}", istante(giorno, 10), istante(giorno, 12)))
                    fermo[p] = {base + x for x in range(600, 720)}
                    fuori_mezzo += len(occupato & fermo[p])
    viaggio_persone, r.turni = viaggio, turni
    semina_risorse(amb.owner, m, r)
    n = leggi(amb, m)
    dentro = sum(len(impegni.get(p, set()) & liberi[p]) for p in persone)
    tutte, impegnate = sum(map(len, liberi.values())), sum(map(len, impegni.values()))
    atteso = {
        "RIS-02 total": tutte, "RIS-03 planned": impegnate, "RIS-04 planned": tutte - dentro, "RIS-13 people": impegnate - dentro,
        "RIS-11 planned": mezzo_min, "RIS-13 vehicles": fuori_mezzo, "LOG-02 planned": viaggio, "LOG-03 planned": viaggio_persone, "LOG-04 planned": attesa,
    }  # fmt: skip
    assert {k: n[k] * 60 for k in atteso} == {k: pytest.approx(v) for k, v in atteso.items()}
    assert 0 < fuori_mezzo and 0 < impegnate - dentro < impegnate
    assert n["LOG-01 planned"] == pytest.approx(km / 1000) and n["RIS-05 planned_rate"] == pytest.approx(
        100 * dentro / tutte
    )
    for q, minuti in per_q.items():
        di_q = [p for p in persone if q in qual[p]]
        assert n["per"][q]["people"] == len(di_q) > 1
        assert n["per"][q]["saturation"] == pytest.approx(100 * minuti / sum(len(liberi[p]) for p in di_q))


def _tratte_attive(amb: Amb, az: Azienda, con_stime: bool = True) -> dict[tuple[str | None, str | None], int]:
    """I metri di ogni tratta in vigore, per visita di partenza e di arrivo (nulla = sede). Con `con_stime` controlla che siano quelli
    di stime ricevute davvero, una in fila all'altra: dalla sede, di casa in casa, alla sede."""
    with psycopg.connect(_superutente(amb.owner)) as c:
        righe = c.execute(
            "SELECT vd.visit_id::text, va.visit_id::text, l.planned_distance_m, l.site_id FROM route_leg l "
            "JOIN vehicle_commitment k ON k.route_block_id = l.route_block_id AND k.active "
            "JOIN route_stop d ON d.id = l.from_stop_id JOIN route_stop a ON a.id = l.to_stop_id "
            "LEFT JOIN visit_schedule_revision vd ON vd.id = d.visit_schedule_revision_id "
            "LEFT JOIN visit_schedule_revision va ON va.id = a.visit_schedule_revision_id WHERE l.tenant_id = %s ORDER BY d.stop_order",
            (az.id,),
        ).fetchall()
        if con_stime:
            x, y = c.execute(
                "SELECT coordinates[0], coordinates[1] FROM site WHERE id = %s", (righe[0][3],)
            ).fetchone() or (0, 0)
            sede = stime.impronta(az.id, viaggi.Punto(x, y))
            punti = {sede}
            for _, _, metri, _ in righe:
                punti = {
                    q[0]
                    for q in c.execute(
                        "SELECT destination_ref FROM travel_estimate WHERE tenant_id = %s AND origin_ref = ANY(%s) AND distance_m = %s",
                        (az.id, list(punti), metri),
                    )
                }
            assert sede in punti
    return {(da, a): metri for da, a, metri, _ in righe}


def test_sui_giri_confermati_dalle_rotte_i_chilometri_sono_quelli_delle_stime(amb: Amb, az: Azienda) -> None:
    """Tre visite in fila: ogni tratta porta i metri della stima usata; una visita annullata ricompone il giro con i suoi."""
    m, visite = tre(amb, az)
    p = {"period_start": "2030-06-03", "period_end": "2030-06-04"}
    n = leggi(amb, m, **p)
    prima = _tratte_attive(amb, az)
    assert len(prima) == 4 and n["LOG-01 planned"] == pytest.approx(sum(prima.values()) / 1000)
    with psycopg.connect(
        _superutente(amb.owner)
    ) as c:  # stime scadute: il giro ricomposto tiene minuti e metri di prima
        assert c.execute("DELETE FROM travel_estimate WHERE tenant_id = %s", (az.id,)).rowcount > 0
    assert n["q"]["LOG-01 planned"]["status"] == "complete"
    assert n["RIS-07 planned"] == pytest.approx(1.5) and n["RIS-13 people"] == 0
    assert n["RIS-11 planned"] == n["RIS-03 planned"] > n["LOG-02 planned"] + n["RIS-07 planned"]
    v = visite[2]
    versione = amb.client.get(amb.s(az, m.sede, "visits", v.id), headers=m.h).json()["version"]
    assert annulla_visita(amb, m, v.id, versione).status_code == 200
    dopo = leggi(amb, m, **p)
    assert dopo["RIS-07 planned"] == pytest.approx(1) and 0 < dopo["LOG-01 planned"] <= n["LOG-01 planned"]
    assert dopo["q"]["LOG-01 planned"]["status"] == "complete"
    a, b = visite[0].id, visite[1].id
    nuove = _tratte_attive(amb, az, con_stime=False)
    assert set(nuove) == {(None, a), (a, b), (b, None)} and dopo["LOG-01 planned"] == pytest.approx(
        sum(nuove.values()) / 1000
    )
    assert {k: nuove[k] for k in ((None, a), (a, b))} == {k: prima[k] for k in ((None, a), (a, b))}


def test_un_filtro_sulle_visite_non_vale_per_persone_e_mezzi(amb: Amb, m: SimpleNamespace) -> None:
    semina_risorse(
        amb.owner, m, Risorse(turni=[("a", G, OTTO)], giri=[Giro(G, 9, [Visita()], [(5, 0, 5)] * 2)])
    )
    for filtro in ({"priority": "urgente"}, {"kind": "singola"}, {"service_id": str(m.svc)}):
        r = chiedi(amb, m.az, m.h, filters=filtro).json()
        mie = [x for x in r["results"] if x["metric_key"].startswith(("KPI-RIS", "KPI-LOG-0"))]
        assert len(mie) == 34 and r["qualifications"] is None
        assert {(x["value"], x["quality"]["reason"]) for x in mie} == {(None, "filter_not_supported")}


def test_si_legge_solo_quello_che_si_chiede(amb: Amb, m: SimpleNamespace) -> None:
    semina_risorse(amb.owner, m, Risorse(turni=[("a", G, OTTO)]))
    r = chiedi(amb, m.az, m.h, metrics=["KPI-RIS-02"]).json()
    assert [(x["metric_key"], x["value"]) for x in r["results"]] == [("KPI-RIS-02", 8)]
    assert r["reasons"] is r["qualifications"] is None
    assert chiedi(amb, m.az, m.h, metrics=["KPI-RIS-08"]).json()["qualifications"] == []


def test_solo_le_sedi_del_mandato_e_mai_un_altra_azienda(amb: Amb, m: SimpleNamespace) -> None:
    r = Risorse(
        turni=[("a", G, OTTO)],
        turni_altrove=[("a", DOPO, OTTO)],
        trasferimenti=[("a", istante(DOPO, 0), istante(DOPO, 24))],
    )
    r.giri = [
        Giro(G, 9, [Visita()], [(5, 0, 5000)] * 2),
        Giro(DOPO, 9, [Visita()], [(5, 0, 5000)] * 2, mezzo="m2", sede=m.az.s2),
    ]
    semina_risorse(amb.owner, m, r)
    _, parziale = amb.utente(m.az, D, [m.sede])
    n = leggi(amb, m, parziale)
    assert (n["RIS-02 total"], n["RIS-11 count"], n["LOG-01 planned"]) == (8, 1, 10)
    assert (leggi(amb, m)["RIS-02 total"], leggi(amb, m)["LOG-01 planned"]) == (16, 20)
    altra = azienda_nuova(amb.owner)
    _, estranea = amb.utente(altra, D, [altra.s1])
    e = leggi(amb, SimpleNamespace(az=altra, h=estranea))
    assert (e["RIS-02 total"], e["RIS-11 count"], e["LOG-01 planned"]) == (0, 0, 0)


def test_contano_solo_i_fatti_in_vigore(amb: Amb, m: SimpleNamespace) -> None:
    """Turni sostituiti, assenze, trasferimenti e fermi annullati non contano; chi torna attivo torna disponibile."""
    ieri = G - timedelta(days=1)
    notte = [("lavoro", 22.0, 30.0)]
    semina_risorse(
        amb.owner,
        m,
        Risorse(
            turni=[
                ("a", G, [*OTTO, ("pausa", 16.0, 17.0)]),
                ("b", G, OTTO),
                ("c", G, OTTO),
                ("d", ieri, notte),
            ],
            assenze=[("b", istante(G, 8), istante(G, 12))],
            trasferimenti=[("b", istante(G, 12), istante(G, 16))],
            non_attivi=[("c", istante(G, 8))],
            fermi=[("m1", istante(G, 9), istante(G, 10))],
            giri=[Giro(G, 16, [Visita(30, attesa=30)], [(0, 0, 0)] * 2)],
        ),
    )
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SET LOCAL session_replication_role = replica")
        t = m.az.id
        sostituito = "UPDATE shift_revision SET superseded_at = clock_timestamp() WHERE tenant_id = %s AND id IN (SELECT shift_revision_id FROM shift_segment WHERE kind = 'pausa')"
        assert c.execute(sostituito, (t,)).rowcount == 1
        for tabella in ("operator_unavailability", "operator_site_assignment", "vehicle_unavailability"):
            q = f"UPDATE {tabella} SET cancelled_at = clock_timestamp(), cancelled_by = %s WHERE tenant_id = %s"  # noqa: S608
            assert c.execute(q, (m.d, t)).rowcount == 1
        torna = "INSERT INTO operator_event (tenant_id, operator_id, action, actor_account_id, status_after, created_at) SELECT tenant_id, operator_id, action, actor_account_id, 'attivo', %s FROM operator_event WHERE tenant_id = %s AND status_after = 'non_attivo'"
        assert c.execute(torna, (istante(G, 10), t)).rowcount == 1
        for stato, ora in (("non_attivo", 16.0), ("attivo", 16.25)):
            mezzo = "INSERT INTO vehicle_event (tenant_id, vehicle_id, action, actor_account_id, status_after, created_at) SELECT tenant_id, id, 'stato_cambiato', %s, %s, %s FROM vehicle WHERE tenant_id = %s AND id IN (SELECT vehicle_id FROM vehicle_commitment)"
            assert c.execute(mezzo, (m.d, stato, istante(G, ora), t)).rowcount == 1
    n = leggi(amb, m, period_start=G.isoformat())
    assert (n["RIS-01 count"], n["RIS-02 total"]) == (3, 8 + 6 + 6), (
        "b intero, c dalle dieci, d dopo mezzanotte"
    )
    assert n["RIS-13 vehicles"] == 0.25
    assert n["LOG-04 planned"] == 0.5, "la pausa del turno sostituito non toglie attesa"


def test_anche_uso_e_ore_svolte_coprono_la_seconda_cella() -> None:
    righe = [
        ["OSS", 2, 7200, 3600, 3600, 3600, [2, 2, 0], [2, 2, 2, 2]],
        ["INF", 2, 7200, 1800, 1800, 1800, [2, 2, 0], [2, 1, 2, 1]],
    ]
    oss, inf = indicatori.qualifiche(righe)
    assert oss.hidden == inf.hidden == ["saturation", "actual_service_hours"]
    assert oss.saturation is oss.actual_service_hours is None and oss.available_hours == 2
