"""Modifica e termine di una ricorrenza via API (W-HUB-007, W-HUB-024; CA-HUB-007-01, CA-HUB-024-01; GX-HUB-007,
GX-HUB-024, INT-16; DEC-107; DoR M06 §10). Ruolo applicativo reale, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta

import pytest

from hcm_backend import annullamenti, ricorrenze
from hcm_backend import serie as modulo
from tests.account_ambiente import Azienda
from tests.parametri_ambiente import A, Amb, O
from tests.pian_ambiente import cerca, conferma, conta, mondo
from tests.test_conflitti_api import leggi
from tests.test_modifiche_api import attivi
from tests.variazioni_ambiente import (
    LUN,
    LUN2,
    MATTINA,
    MER,
    MER2,
    POMERIGGIO,
    amb,  # noqa: F401
    annulla_occ,
    anteprima,
    applica,
    az,  # noqa: F401
    conferma_occ,
    date_vive,
    dettaglio,
    occorrenze,
    outbox,
    serie,
    termina,
)

pytestmark = pytest.mark.db
MAR2, VEN = "2030-06-11", "2030-06-07"


# --- Regola pura -------------------------------------------------------------------------------------------------------


def _occ(giorno: date, stato: str = "da_pianificare", chiave: date | None = None, ampiezza: str | None = None) -> modulo.Occ:  # fmt: skip
    a = datetime(giorno.year, giorno.month, giorno.day, 6, tzinfo=UTC)
    return modulo.Occ(uuid.uuid4(), chiave or giorno, giorno, a, a + timedelta(hours=4), stato, 1, ampiezza=ampiezza)  # fmt: skip


def _prev(*giorni: date) -> list[ricorrenze.OccorrenzaPrevista]:
    return ricorrenze.occorrenze(giorni, revisione=2, fuso="Europe/Rome", inizio_min=480, fine_min=720, durata_s=1800, modo="inizio")  # fmt: skip


def test_differenza_uguali_restano_confermate_e_annullate_non_si_ricreano() -> None:
    g = [date(2030, 6, d) for d in range(1, 15)]
    prima, uguale, conf, ann, sost = _occ(g[0]), _occ(g[2]), _occ(g[3], "confermata"), _occ(g[4], "annullata", ampiezza="singola"), _occ(g[5])  # fmt: skip
    vecchia = _occ(g[6], "annullata", ampiezza="modifica")
    spostata = _occ(
        g[0], chiave=g[7]
    )  # nata per il giorno 8, anticipata prima della data: il giorno 8 non torna
    e = modulo.differenza([prima, uguale, conf, ann, sost, vecchia, spostata], g[1], _prev(g[2], g[3], g[4], g[6], g[7], g[8]))  # fmt: skip
    assert [o.id for o in e.uguali] == [uguale.id] and [o.id for o in e.tolte] == [sost.id]
    assert [p.data for p in e.nuove] == [g[6], g[8]]
    assert e.saltate == {g[3]: "visita_confermata", g[4]: "gia_annullata", g[7]: "gia_spostata"}


def test_differenza_occorrenza_spostata_su_una_data_annullata_resta() -> None:
    g = date(2030, 6, 10)
    altra = _occ(g, chiave=g + timedelta(days=1))
    e = modulo.differenza([_occ(g, "annullata", ampiezza="singola"), altra], g, _prev(g))
    assert [o.id for o in e.uguali] == [altra.id] and not e.nuove and not e.tolte and not e.saltate


# --- W-HUB-007 ----------------------------------------------------------------------------------------------------------


def test_ca_hub_007_una_occorrenza_poi_la_regola_futura(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, giorni=(LUN, MER, LUN2, MER2, MAR2))
    rid, ric, occ = serie(amb, m)
    v = conferma_occ(amb, m, occ[2]["id"])  # lunedi 10 confermata
    visita_prima = leggi(amb, m, v)
    # 1. una sola occorrenza: mercoledi 5 diventa venerdi 7 pomeriggio
    cambio = {"occurrence": {"occurrence_id": occ[1]["id"], "new_date": VEN, "window": POMERIGGIO}}
    a = anteprima(amb, m, ric, **cambio)
    assert a.status_code == 200, a.text
    p = a.json()
    assert a.headers["ETag"] == f'"{p["digest"]}"' and p["kind"] == "occorrenza"
    assert [x["service_date"] for x in p["removed"]] == [MER] and [x["service_date"] for x in p["added"]] == [
        VEN
    ]
    assert occorrenze(amb, m, rid) == occorrenze(amb, m, rid) and conta(amb, az, "occurrence_change") == [0]
    r = applica(amb, m, ric, p["digest"], **cambio)
    assert r.status_code == 200, r.text
    dopo = {o["id"]: o for o in occorrenze(amb, m, rid)}
    assert (
        dopo[occ[1]["id"]]["intended_date"] == VEN
        and dopo[occ[1]["id"]]["occurrence_key"] == occ[1]["occurrence_key"]
    )
    assert dopo[occ[1]["id"]]["window_start"] == "2030-06-07T11:00:00Z"
    for i in (0, 2, 3):
        campi = ("intended_date", "window_start", "occurrence_key")
        assert [dopo[occ[i]["id"]][c] for c in campi] == [occ[i][c] for c in campi]
    # 2. la regola da lunedi 10: lunedi e martedi pomeriggio, 3 volte
    futuro = {"future": {"from_date": LUN2, "weekdays": [1, 2], "window": POMERIGGIO, "occurrence_count": 3}}
    p = anteprima(amb, m, ric, **futuro).json()
    assert [x["service_date"] for x in p["removed"]] == [MER2]
    assert [x["service_date"] for x in p["added"]] == [MAR2, "2030-06-17"]
    assert p["skipped_dates"] == [{"service_date": LUN2, "reason": "visita_confermata"}]
    assert [(x["service_date"], x["outcome"]) for x in p["confirmed_visits"]] == [(LUN2, "resta")]
    assert p["confirmed_visits"][0]["agreed_start"] is not None
    r = applica(amb, m, ric, p["digest"], **futuro)
    assert r.status_code == 200, r.text
    assert r.json() | {"request_state": "x"} == {
        "recurrence_id": ric, "request_id": rid, "request_state": "x", "added": 2, "cancelled": 1, "cancelled_visits": 0,
    }  # fmt: skip
    assert date_vive(amb, m, rid) == [LUN, VEN, LUN2, MAR2, "2030-06-17"]
    assert leggi(amb, m, v) == visita_prima  # la visita confermata e il passato restano intatti
    linea = dettaglio(amb, m, rid)["lines"][0]
    assert linea["recurrence"]["weekdays"] == [1, 2] and linea["recurrence"]["start_date"] == LUN2
    assert (linea["window"]["start"], linea["occurrences"]) == ("13:00", 5)
    nuove = [o for o in occorrenze(amb, m, rid) if o["occurrence_key"].startswith("r2:")]
    assert [o["window_start"][11:16] for o in nuove] == ["11:00", "11:00"]
    assert all(len(o["role_slots"]) == 1 for o in nuove)
    # la finestra cercata e quella nuova, non quella della riga
    s = cerca(amb, m, occurrence_id=nuove[0]["id"], include_alternative_dates=True).json()
    assert s["result_class"] == "FEASIBLE"
    assert all(x["changes"][0]["proposed_start"] >= "2030-06-11T11:00:00Z" for x in s["proposals"])
    assert all(x["first_start"][11:16] >= "11:00" for x in s["alternative_dates"])
    eventi = [r[0] for r in amb.righe(az, "SELECT action FROM request_event ORDER BY created_at, id")]
    assert eventi[-2:] == ["occorrenza_modificata", "ricorrenza_modificata"]
    assert "visita_annullata" not in outbox(amb, m)


def test_stesso_calendario_piu_lungo_tiene_le_occorrenze(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, ric, occ = serie(amb, m)
    futuro = {"future": {"from_date": MER, "weekdays": [3, 1], "window": MATTINA, "end_date": "2030-06-19"}}
    p = anteprima(amb, m, ric, **futuro).json()
    assert (p["kept"], p["removed"], [x["service_date"] for x in p["added"]]) == (
        3,
        [],
        ["2030-06-17", "2030-06-19"],
    )
    assert applica(amb, m, ric, p["digest"], **futuro).status_code == 200
    assert [o["id"] for o in occorrenze(amb, m, rid)][:4] == [o["id"] for o in occ]
    # identica: nulla da cambiare
    r = anteprima(amb, m, ric, **futuro)
    assert (
        r.status_code == 422 and r.json()["code"] == "richiesta_non_valida"
    ) or "nessuna_variazione" in r.text


def test_data_annullata_singolarmente_non_si_ricrea_e_mai_una_richiesta_vuota(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, ric, occ = serie(amb, m, fine=MER)
    assert annulla_occ(amb, m, rid, occ[0]["id"]).status_code == 200
    futuro = {"future": {"from_date": LUN, "weekdays": [1, 3], "window": POMERIGGIO, "end_date": LUN2}}
    p = anteprima(amb, m, ric, **futuro).json()
    assert p["skipped_dates"] == [{"service_date": LUN, "reason": "gia_annullata"}]
    assert [x["service_date"] for x in p["added"]] == [MER, LUN2]
    solo = {"future": {"from_date": LUN, "weekdays": [1], "window": MATTINA, "occurrence_count": 1}}
    assert (
        anteprima(amb, m, ric, **solo).status_code == 422
    )  # resterebbe senza occorrenze: per quello c'e il termine
    assert date_vive(amb, m, rid) == [MER]


def test_digest_superato_se_qualcosa_cambia_fra_anteprima_e_conferma(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, giorni=(LUN, LUN2))
    _rid, ric, occ = serie(amb, m)
    futuro = {"future": {"from_date": LUN2, "weekdays": [2], "window": MATTINA, "occurrence_count": 2}}
    p = anteprima(amb, m, ric, **futuro).json()
    conferma_occ(amb, m, occ[2]["id"])  # il lunedi 10 si conferma dopo l'anteprima
    foto = conta(amb, az, "recurrence_revision", "occurrence", "occurrence_cancellation")
    r = applica(amb, m, ric, p["digest"], **futuro)
    assert r.status_code == 412, r.text
    # un corpo diverso da quello visto nell'anteprima non passa
    p = anteprima(amb, m, ric, **futuro).json()
    altro = {"future": {**futuro["future"], "occurrence_count": 3}}
    assert applica(amb, m, ric, p["digest"], **altro).status_code == 412
    r = amb.client.post(amb.s(az, m.sede, "recurrences", ric, "apply-change"), headers=m.h, json=futuro)
    assert r.status_code == 428
    assert conta(amb, az, "recurrence_revision", "occurrence", "occurrence_cancellation") == foto
    assert applica(amb, m, ric, p["digest"], **futuro).status_code == 200


def test_rifiuti_di_forma_e_di_regola(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, ric, occ = serie(amb, m)
    f = {"from_date": LUN, "weekdays": [1], "window": MATTINA, "end_date": LUN2}
    o = {"occurrence_id": occ[0]["id"], "new_date": VEN, "window": MATTINA}
    for corpo in (
        {},
        {"future": f, "occurrence": o},
        {"future": {**f, "occurrence_count": 2}},
        {"future": {**f, "end_date": None}},
        {"future": {**f, "weekdays": []}},
        {"future": {**f, "weekdays": [1, 1]}},
        {"future": {**f, "window": {"start": "09:07", "end": "10:00"}}},
        {"future": {**f, "duration_s": 60}},  # la durata non cambia da qui
        {"future": {**f, "from_date": "2030-01-07", "end_date": "2030-02-01"}},  # oggi: almeno domani
        {"future": {**f, "end_date": "2029-01-01"}},
        {"future": {**f, "end_date": "2031-12-31"}},  # oltre 366 giorni
        {
            "future": {**f, "weekdays": [1, 2, 3, 4, 5, 6, 7], "end_date": "2031-02-28"}
        },  # oltre 200 occorrenze
        {"future": {**f, "from_date": "9999-12-01", "end_date": "9999-12-31"}},
        {"occurrence": {**o, "new_date": "2030-01-06"}},  # ieri
        {"occurrence": {**o, "new_date": MER}},  # gia un'altra occorrenza della serie
        {"occurrence": {**o, "new_date": LUN}},  # nessuna variazione
        {"termination": {"from_date": "2030-01-07"}},
    ):
        r = anteprima(amb, m, ric, **corpo)
        assert r.status_code == 422, (corpo, r.text)
    assert anteprima(amb, m, ric, occurrence={**o, "occurrence_id": str(uuid.uuid4())}).status_code == 404
    # il termine passa solo dalla sua rotta
    p = anteprima(amb, m, ric, termination={"from_date": LUN2}).json()
    assert applica(amb, m, ric, p["digest"], termination={"from_date": LUN2}).status_code == 422
    assert date_vive(amb, m, rid) == [LUN, MER, LUN2, MER2]


def test_occorrenza_confermata_si_cambia_solo_con_la_modifica_assistita(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, ric, occ = serie(amb, m)
    conferma_occ(amb, m, occ[0]["id"])
    r = anteprima(amb, m, ric, occurrence={"occurrence_id": occ[0]["id"], "new_date": VEN, "window": MATTINA})
    assert r.status_code == 409 and r.json()["code"] == "occorrenza_gia_confermata"


def test_occorrenza_spostata_la_vecchia_proposta_non_si_conferma(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, ric, occ = serie(amb, m)
    p = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]
    cambio = {"occurrence": {"occurrence_id": occ[0]["id"], "new_date": VEN, "window": MATTINA}}
    a = anteprima(amb, m, ric, **cambio).json()
    assert applica(amb, m, ric, a["digest"], **cambio).status_code == 200
    r = conferma(amb, m, p)
    assert r.status_code == 409 and r.json()["code"] == "proposta_non_valida", r.text
    assert conta(amb, az, "visit") == [0]


# --- W-HUB-024 ----------------------------------------------------------------------------------------------------------


def test_ca_hub_024_termine_da_una_data_futura_precedenti_preservate_nessuna_riattivazione(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az, giorni=(LUN, LUN2))
    rid, ric, occ = serie(amb, m)
    tenuta, via = conferma_occ(amb, m, occ[0]["id"]), conferma_occ(amb, m, occ[2]["id"])
    p = anteprima(amb, m, ric, termination={"from_date": LUN2}).json()
    assert p["kind"] == "termine" and [x["service_date"] for x in p["removed"]] == [MER2] and p["added"] == []
    assert [(x["occurrence_id"], x["outcome"]) for x in p["confirmed_visits"]] == [(via.occ, "si_annulla")]
    assert termina(amb, m, ric, "0" * 64, LUN2).status_code == 412
    assert termina(amb, m, ric, p["digest"], MER2).status_code == 412  # un'altra data: un'altra anteprima
    r = termina(amb, m, ric, p["digest"], LUN2)
    assert r.status_code == 200, r.text
    assert (r.json()["cancelled"], r.json()["cancelled_visits"]) == (2, 1)
    assert date_vive(amb, m, rid) == [LUN, MER]
    assert leggi(amb, m, tenuta)["confirmation_state"] == "confermata"
    d = leggi(amb, m, via)
    assert d["confirmation_state"] == "annullata" and d["cancellation"]["scope"] == "termine"
    assert attivi(amb, m) == (tenuta.ops, [tenuta.veicolo])
    assert dettaglio(amb, m, rid)["lines"][0]["recurrence"]["ended_from"] == LUN2
    # nessuna riattivazione e nessuna modifica dopo il termine
    futuro = {"future": {"from_date": LUN2, "weekdays": [1], "window": MATTINA, "occurrence_count": 1}}
    for n in (
        anteprima(amb, m, ric, **futuro),
        applica(amb, m, ric, p["digest"], **futuro),
        termina(amb, m, ric, p["digest"], LUN2),
        anteprima(amb, m, ric, termination={"from_date": MER}),
    ):
        assert n.status_code == 409 and n.json()["code"] == "ricorrenza_terminata", n.text
    assert outbox(amb, m).count("visita_annullata") == 1


def test_termine_di_tutta_la_serie_annulla_la_richiesta(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, ric, _ = serie(amb, m)
    p = anteprima(amb, m, ric, termination={"from_date": "2030-01-08"}).json()
    r = termina(amb, m, ric, p["digest"], "2030-01-08", "decisione_aziendale")
    assert r.status_code == 200 and r.json()["request_state"] == "annullata"
    assert dettaglio(amb, m, rid)["state"] == "annullata" and date_vive(amb, m, rid) == []


def test_permessi_e_sedi(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, ric, _ = serie(amb, m)
    termine = {"termination": {"from_date": LUN2}}
    p = anteprima(amb, m, ric, **termine).json()
    _, ho = amb.utente(az, O, [m.sede])
    assert anteprima(amb, m, ric, h=ho, **termine).status_code == 403
    a, ha = amb.utente(az, A, [m.sede])
    amb.sede(ha, m.sede)
    amb.nega(az, a, m.d, annullamenti.CH_ANNULLA, m.sede)  # senza PER-025 modifica ma non termina
    assert anteprima(amb, m, ric, h=ha, **termine).status_code == 200
    assert termina(amb, m, ric, p["digest"], LUN2, h=ha).status_code == 403
    altra = mondo(amb, az, sede=az.s2)
    assert anteprima(amb, altra, ric, **termine).status_code == 404
    assert termina(amb, altra, ric, p["digest"], LUN2).status_code == 404
    assert conta(amb, az, "recurrence_termination") == [0]


def test_bozza_non_si_modifica_da_qui(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, ric, _ = serie(amb, m)
    with_bozza = amb.client.get(amb.s(az, m.sede, "recurrences", ric, "preview-change"), headers=m.h)
    assert with_bozza.status_code == 405
    from tests.pian_ambiente import chiave
    from tests.richieste_ambiente import corpo, riga

    x = riga(m.svc, recurrence={"weekdays": [1], "start_date": LUN, "end_date": LUN2})
    x.pop("requested_date")
    r = amb.client.post(amb.s(az, m.sede, "requests"), headers={**m.h, **chiave()}, json=corpo(m.paz, x))
    bozza = r.json()["lines"][0]["recurrence"]["id"]
    n = anteprima(amb, m, bozza, termination={"from_date": LUN2})
    assert n.status_code == 409 and n.json()["code"] == "ricorrenza_non_modificabile"


def test_termine_e_conferma_insieme_mai_una_visita_viva_dopo_la_fine(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, ric, occ = serie(amb, m)
    prop = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]
    p = anteprima(amb, m, ric, termination={"from_date": LUN}).json()
    with ThreadPoolExecutor(2) as ex:
        t, c = ex.submit(termina, amb, m, ric, p["digest"], LUN), ex.submit(conferma, amb, m, prop)
        rt, rc = t.result(), c.result()
    assert (rt.status_code, rc.status_code) in ((200, 409), (412, 200)), (rt.text, rc.text)
    assert (attivi(amb, m)[1] == []) is (rt.status_code == 200)
    assert len(date_vive(amb, m, rid)) == (0 if rt.status_code == 200 else 4)
