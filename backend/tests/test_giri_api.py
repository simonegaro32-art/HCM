"""Visite in fila nello stesso giro, via API (W-OPT-007, W-OPT-009, W-OPT-010, W-OPT-005 parte ordinaria; CA-OPT-005-01,
CA-OPT-007-01, CA-OPT-009-01, CA-OPT-010-01; TV-OPT-005/007/009/010, INT-03, INT-16; DEC-119, DEC-120, DEC-121; DoR M07 §4).
Sessioni reali, ruolo applicativo, RLS FORCE. Coordinate inventate, tempi della matrice finta (DEC-88). Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import asyncio
import copy
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import percorso
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import Amb
from tests.pazienti_ambiente import inserisci_paziente
from tests.pian_ambiente import (
    GIORNO,
    cerca,
    chiave,
    conferma,
    conta,
    domicilio_coord,
    fermo_veicolo,
    mondo,
    richiesta_pianificabile,
    turno,
    verifica,
)
from tests.richieste_ambiente import riga
from tests.test_conflitti_api import aperti, blocca_mezzo, cambia_turno, leggi, preparazione, rimedi
from tests.test_modifiche_api import altro_operatore, anteprima, applica, attivi, posti
from tests.variazioni_ambiente import (
    amb,  # noqa: F401
    annulla_visita,
    az,  # noqa: F401
    dettaglio,
    serie,
    termina,
)
from tests.variazioni_ambiente import anteprima as anteprima_serie

pytestmark = pytest.mark.db
VICINO_XY = (12.06, 42.0)  # meno di un km da CASA_XY


def alle(ora: str) -> str:
    return f"{GIORNO}T{ora}:00+02:00"


def istante(iso: str) -> datetime:
    return datetime.fromisoformat(iso)


def paziente(amb: Amb, m: SimpleNamespace, xy: tuple[float, float] | None = VICINO_XY) -> SimpleNamespace:
    """Lo stesso mondo, con un altro paziente in un'altra casa."""
    altro = copy.copy(m)
    altro.paz = inserisci_paziente(amb.owner, m.az.id, m.sede, m.d, "Bruna", "Sintetica")
    altro.ind = domicilio_coord(amb.owner, m.az, altro.paz, m.d, xy)
    return altro


def occorrenza_alle(amb: Amb, m: SimpleNamespace, ora: str, fino: str | None = None) -> str:
    """Un'occorrenza che puo cominciare solo a quell'ora (finestra di un quarto d'ora), o da quell'ora `fino` a un'altra."""
    h, minuti = (int(x) for x in ora.split(":"))
    dopo = h * 60 + minuti + 15
    fine = fino or f"{dopo // 60:02d}:{dopo % 60:02d}"
    r = riga(m.svc, requested_date=GIORNO, window={"start": ora, "end": fine, "mode": "inizio"})
    return str(richiesta_pianificabile(amb, m, r)[1][0]["id"])


def proposta(amb: Amb, m: SimpleNamespace, occ: str) -> dict[str, Any]:
    r = cerca(amb, m, occurrence_id=occ)
    assert r.status_code == 200 and r.json()["proposals"], r.text
    return dict(r.json()["proposals"][0])


def fissa(amb: Amb, m: SimpleNamespace, ora: str, fino: str | None = None) -> SimpleNamespace:
    occ = occorrenza_alle(amb, m, ora, fino)
    p = proposta(amb, m, occ)
    assert istante(p["changes"][0]["proposed_start"]) == istante(alle(ora))
    c = conferma(amb, m, p)
    assert c.status_code == 200, c.text
    ch = p["changes"][0]
    return SimpleNamespace(
        id=c.json()["visits"][0]["visit_id"], occ=occ, cambio=ch, proposta=p, risposta=c.json(),
        veicolo=ch["vehicle_id"], ops=[a["operator_id"] for a in ch["assignments"]],
    )  # fmt: skip


def tre(
    amb: Amb, az: Azienda, veicoli: int = 1, operatori: int = 1
) -> tuple[SimpleNamespace, list[SimpleNamespace]]:
    """Tre visite nello stesso giro: 9:00, 9:45 e 10:30. L'ultima confermata e quella di mezzo."""
    m = mondo(amb, az, veicoli=veicoli, operatori=operatori)
    altro = paziente(amb, m)
    a = fissa(amb, m, "09:00")
    c = fissa(amb, m, "10:30", "12:00")
    b = fissa(amb, altro, "09:45", "12:00")
    return m, [a, b, c]


def tappe(amb: Amb, m: SimpleNamespace, v: SimpleNamespace) -> list[str]:
    return [t["visit_id"] for t in leggi(amb, m, v)["route_block"]["stops"]]


def cause(amb: Amb, m: SimpleNamespace, v: SimpleNamespace) -> list[str]:
    return [r["cause"] for r in leggi(amb, m, v)["revisions"]]


# --- conferma ---------------------------------------------------------------------------------------------------------


def test_opt_007_e_opt_009_la_visita_vicina_entra_nel_giro(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=2)
    altro = paziente(amb, m)
    a = fissa(amb, m, "09:00")
    assert a.cambio["joined_block_ids"] == [] and a.cambio["other_stops"] == []
    prima = leggi(amb, m, a)
    # con un altro mezzo e un altro operatore liberi si sceglie lo stesso il giro: costa solo la strada in piu
    b = fissa(amb, altro, "09:45")
    [vicina] = b.cambio["other_stops"]
    assert vicina["visit_id"] == a.id and istante(vicina["start"]) == istante(alle("09:00"))
    assert len(b.cambio["joined_block_ids"]) == 1
    assert (b.veicolo, b.ops) == (a.veicolo, a.ops)
    # la risposta parla solo della visita confermata, non della vicina
    assert [v["visit_id"] for v in b.risposta["visits"]] == [b.id]

    dopo, nuova = leggi(amb, m, a), leggi(amb, m, b)
    giro = nuova["route_block"]
    assert dopo["route_block"] == giro
    t1, t2 = giro["stops"]
    assert (t1["visit_id"], t2["visit_id"]) == (a.id, b.id)
    # il tragitto vero: dalla sede alla prima casa, da casa a casa, dalla seconda casa alla sede
    # (alle 8:48 si parte in punta: 12 minuti invece di 10, DEC-122)
    assert t1["travel_min"] == 12 and 0 < t2["travel_min"] < 5 and giro["return_travel_min"] > 5
    assert istante(t1["end"]) <= istante(t2["arrival"]) <= istante(t2["start"]) == istante(alle("09:45"))
    # la visita di prima: stesso orario, stesse persone, stesso accordo; cambia solo il giro, e resta scritto
    for campo in ("agreed_start", "duration_s", "agreement_revision_no", "assignments", "confirmation_state"):
        if campo == "assignments":
            assert [x["operator_id"] for x in dopo[campo]] == [x["operator_id"] for x in prima[campo]]
        else:
            assert dopo[campo] == prima[campo]
    assert [(r["cause"], r["reason_code"]) for r in dopo["revisions"]] == [
        ("conferma", None),
        ("ricomposizione", None),
    ]
    assert cause(amb, m, b) == ["conferma"]
    assert amb.righe(az, "SELECT aggregate_id::text FROM operational_history_event WHERE event_type = 'visita.giro_aggiornato'") == [(a.id,)]  # fmt: skip
    # una sola occupazione attiva a testa, lunga quanto il giro
    assert attivi(amb, m) == (a.ops, [a.veicolo])
    [(da, fine)] = amb.righe(
        az, "SELECT lower(occupied_range), upper(occupied_range) FROM vehicle_commitment WHERE active"
    )
    assert (da, fine) == (istante(giro["planned_departure"]), istante(giro["planned_return"]))
    assert aperti(amb, m) == [] and dopo["feasibility_state"] == nuova["feasibility_state"] == "fattibile"


def test_tre_visite_in_mezzo_replica_e_proposta_superata(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    altro = paziente(amb, m)
    a, c = fissa(amb, m, "09:00"), fissa(amb, m, "10:30")
    occ_b, occ_x = occorrenza_alle(amb, altro, "09:45"), occorrenza_alle(amb, altro, "11:15")
    p, vecchia = proposta(amb, m, occ_b), proposta(amb, m, occ_x)
    k, v = chiave(), [verifica(occ_b)]
    r = conferma(amb, m, p, key=k, verifiche=v)
    assert r.status_code == 200, r.text
    foto = conta(
        amb, az, "schedule_revision", "route_block", "visit_schedule_revision", "operational_history_event"
    )
    ripetuta = conferma(amb, m, p, key=k, verifiche=v)
    assert ripetuta.status_code == 200 and ripetuta.json()["visits"] == r.json()["visits"]
    assert (
        conta(
            amb,
            az,
            "schedule_revision",
            "route_block",
            "visit_schedule_revision",
            "operational_history_event",
        )
        == foto
    )
    b = SimpleNamespace(id=r.json()["visits"][0]["visit_id"])
    assert tappe(amb, m, a) == tappe(amb, m, b) == tappe(amb, m, c) == [a.id, b.id, c.id]
    # la proposta calcolata sul giro di prima non vale piu: nessuna scrittura
    n = conferma(amb, m, vecchia)
    assert n.status_code in (409, 412), n.text
    assert (
        conta(
            amb,
            az,
            "schedule_revision",
            "route_block",
            "visit_schedule_revision",
            "operational_history_event",
        )
        == foto
    )
    assert conferma(amb, m, proposta(amb, m, occ_x)).status_code == 200
    assert len(tappe(amb, m, a)) == 4


def test_conferma_concorrente_sullo_stesso_giro_una_sola(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    altro = paziente(amb, m)
    a = fissa(amb, m, "09:00")
    proposte = [proposta(amb, m, occorrenza_alle(amb, altro, o)) for o in ("09:45", "09:45")]
    assert [len(p["changes"][0]["joined_block_ids"]) for p in proposte] == [
        1,
        1,
    ]  # tutte e due allungano lo stesso giro
    with ThreadPoolExecutor(2) as pool:
        esiti = list(pool.map(lambda p: conferma(amb, m, p), proposte))
    codici = sorted(r.status_code for r in esiti)
    assert codici[0] == 200 and codici[1] in (409, 412), [r.text for r in esiti]
    assert len(tappe(amb, m, a)) == 2 and len(attivi(amb, m)[1]) == 1


def test_senza_coordinate_del_vicino_nessun_tragitto_inventato(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    a = fissa(amb, m, "09:00")
    senza = paziente(amb, m, None)
    r = cerca(amb, m, occurrence_id=occorrenza_alle(amb, senza, "09:45"))
    assert r.status_code == 200 and r.json()["proposals"] == []
    assert tappe(amb, m, a) == [a.id]


def test_int_16_i_giri_di_un_altra_sede_e_di_un_altra_azienda_non_si_toccano(amb: Amb, az: Azienda) -> None:
    m, s2 = mondo(amb, az, operatori=1), mondo(amb, az, operatori=1, sede=az.s2)
    altra = azienda_nuova(amb.owner)
    n = mondo(amb, altra, operatori=1)
    a, b, c = fissa(amb, m, "09:00"), fissa(amb, s2, "09:00"), fissa(amb, n, "09:00")
    for mondo_, v in ((m, a), (s2, b), (n, c)):
        x = fissa(amb, mondo_, "09:45")
        assert [t["visit_id"] for t in x.cambio["other_stops"]] == [v.id]
        assert tappe(amb, mondo_, v) == [v.id, x.id]
        # il giro non si vede dalle altre sedi e aziende
        for w in (m, s2, n):
            if w is not mondo_:
                assert amb.client.get(amb.s(w.az, w.sede, "visits", x.id), headers=w.h).status_code == 404


# --- modifica ----------------------------------------------------------------------------------------------------------


def test_modifica_piccola_resta_nel_giro(amb: Amb, az: Azienda) -> None:
    m, [a, b, c] = tre(amb, az)
    p = anteprima(amb, m, visit_id=c.id, start=alle("10:45"))
    assert p["feasible"] is True, (p["violations"], p["proposed"])
    assert sorted(p["affected_visit_ids"]) == sorted([a.id, b.id])
    assert [t["visit_id"] for t in p["proposed"]["other_stops"]] == [a.id, b.id]
    r = applica(amb, m, p, verificata=True)
    assert r.status_code == 200, r.text
    assert tappe(amb, m, c) == tappe(amb, m, a) == [a.id, b.id, c.id]
    assert istante(leggi(amb, m, c)["agreed_start"]) == istante(alle("10:45"))
    assert cause(amb, m, c)[-1] == "modifica" and cause(amb, m, a)[-1] == "ricomposizione"
    # anche quella di mezzo, piu lunga di dieci minuti: arriva ancora in tempo alla terza
    p = anteprima(amb, m, visit_id=b.id, duration_s=2400)
    assert p["feasible"] is True and len(p["proposed"]["other_stops"]) == 2, p
    r = applica(amb, m, p, verificata=True)
    assert r.status_code == 200, r.text
    assert tappe(amb, m, b) == [a.id, b.id, c.id] and leggi(amb, m, b)["duration_s"] == 2400
    assert len(attivi(amb, m)[1]) == 1 and aperti(amb, m) == []


def test_modifica_che_esce_dal_giro_ricompone_le_altre(amb: Amb, az: Azienda) -> None:
    m, [a, b, c] = tre(amb, az)
    prima = {v.id: leggi(amb, m, v) for v in (a, c)}
    p = anteprima(amb, m, visit_id=b.id, start=alle("11:45"))
    assert p["feasible"] is True, (p["violations"], p["proposed"])
    assert set(p["affected_visit_ids"]) == {a.id, c.id}
    assert applica(amb, m, p, verificata=True).status_code == 200
    giri_ = {tuple(tappe(amb, m, v)) for v in (a, b, c)}
    assert sorted(x for g in giri_ for x in g) == sorted([a.id, b.id, c.id])  # ognuna in un solo giro
    for v in (a, c):
        d = leggi(amb, m, v)
        assert (d["agreed_start"], d["agreement_revision_no"]) == (
            prima[v.id]["agreed_start"],
            prima[v.id]["agreement_revision_no"],
        )
        assert [x["operator_id"] for x in d["assignments"]] == [
            x["operator_id"] for x in prima[v.id]["assignments"]
        ]
        assert cause(amb, m, v)[-1] == "ricomposizione"
    # un'occupazione per giro e nessuna sovrapposta (lo garantisce anche il vincolo del database)
    assert len(attivi(amb, m)[1]) == len(giri_)


def test_modifica_verso_un_altra_squadra_e_ritorno_nel_giro(amb: Amb, az: Azienda) -> None:
    m, [a, b, c] = tre(amb, az, veicoli=2, operatori=2)
    mezzi = [str(r[0]) for r in amb.righe(az, "SELECT id FROM vehicle WHERE tenant_id = %s", az.id)]
    altro_mezzo = next(x for x in mezzi if x != b.veicolo)
    p = anteprima(
        amb, m, visit_id=b.id, vehicle_id=altro_mezzo, assignments=posti(b.cambio, altro_operatore(m, b))
    )
    assert p["feasible"] is True and p["proposed"]["other_stops"] == [], p
    assert applica(amb, m, p).status_code == 200
    assert tappe(amb, m, b) == [b.id] and b.id not in tappe(amb, m, a)
    # torna con la squadra di prima: rientra nel giro (o fra i due giri) delle altre
    p = anteprima(amb, m, visit_id=b.id, vehicle_id=b.veicolo, assignments=posti(b.cambio, *b.ops))
    assert p["feasible"] is True and p["proposed"]["other_stops"], p
    r = applica(amb, m, p)
    assert r.status_code == 200, r.text
    assert tappe(amb, m, b) == [a.id, b.id, c.id]
    assert len(attivi(amb, m)[1]) == 1


def test_modifica_sopra_un_altra_visita_del_giro_negata(amb: Amb, az: Azienda) -> None:
    m, [a, b, _] = tre(amb, az)
    p = anteprima(amb, m, visit_id=b.id, start=alle("10:15"))
    assert p["feasible"] is False and p["id"] is None and p["violations"]
    assert len(tappe(amb, m, a)) == 3


def test_anteprima_superata_se_il_giro_cambia_nel_frattempo(amb: Amb, az: Azienda) -> None:
    m, [a, b, _] = tre(amb, az)
    p = anteprima(amb, m, visit_id=b.id, duration_s=2100)
    assert p["id"], p
    assert annulla_visita(amb, m, a.id, leggi(amb, m, a)["version"]).status_code == 200
    r = applica(amb, m, p, verificata=True)
    assert r.status_code in (409, 412), r.text
    assert leggi(amb, m, b)["duration_s"] == 1800


# --- annullamento e termine -----------------------------------------------------------------------------------------------


@pytest.mark.parametrize("mezzo_fermo", [False, True])
def test_annullare_quella_di_mezzo_lascia_le_altre_al_loro_posto(
    amb: Amb, az: Azienda, mezzo_fermo: bool
) -> None:
    m, [a, b, c] = tre(amb, az)
    if mezzo_fermo:
        assert blocca_mezzo(amb, m, b.veicolo).status_code == 201
        assert len(aperti(amb, m)) == 3  # il fermo riguarda tutto il giro
    r = annulla_visita(amb, m, b.id, leggi(amb, m, b)["version"])
    assert r.status_code == 200, r.text
    for v, ora in ((a, "09:00"), (c, "10:30")):
        d = leggi(amb, m, v)
        assert b.id not in tappe(amb, m, v)
        assert istante(d["agreed_start"]) == istante(alle(ora)) and d["confirmation_state"] == "confermata"
        stato = "non_fattibile" if mezzo_fermo else "fattibile"
        assert d["feasibility_state"] == stato
        # lo storico non dice «fattibile» di una visita che non lo era
        sql = "SELECT visit_id, feasibility_at_commit FROM visit_schedule_revision WHERE state = 'corrente'"
        assert {str(x[0]): x[1] for x in amb.righe(az, sql)}[v.id] == stato
    assert len(aperti(amb, m)) == (2 if mezzo_fermo else 0)
    assert leggi(amb, m, b)["confirmation_state"] == "annullata"
    # il giro annullato nel mezzo resta scritto com'era, e la visita annullata non occupa piu nessuno
    assert conta(amb, az, "occurrence_cancellation") == [1]


@pytest.mark.parametrize("ritardo", [0.0, 0.1, 0.2])
def test_fermo_e_annullamento_insieme_nessuno_stallo(
    amb: Amb, az: Azienda, ritardo: float, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, [a, b, c] = tre(amb, az)
    vero = percorso.scrivi_resto

    async def lento(*args: Any) -> Any:  # allarga la finestra fra i lock e la scrittura del giro rimasto
        await asyncio.sleep(0.4)
        return await vero(*args)

    monkeypatch.setattr(percorso, "scrivi_resto", lento)
    versione = leggi(amb, m, b)["version"]

    def fermo() -> Any:
        time.sleep(ritardo)
        return blocca_mezzo(amb, m, b.veicolo)

    with ThreadPoolExecutor(2) as p:
        f, n = p.submit(fermo), p.submit(annulla_visita, amb, m, b.id, versione)
        assert (f.result().status_code, n.result().status_code) == (201, 200), (
            f.result().text,
            n.result().text,
        )
    # il fermo e registrato e le due visite rimaste lo sanno, in qualunque ordine siano arrivati
    assert [leggi(amb, m, v)["feasibility_state"] for v in (a, c)] == ["non_fattibile"] * 2
    assert len(aperti(amb, m)) == 2


def test_conferma_e_annullamento_insieme_sullo_stesso_giro(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    altro = paziente(amb, m)
    a = fissa(amb, m, "09:00")
    p = proposta(amb, altro, occorrenza_alle(amb, altro, "09:45"))
    assert p["changes"][0]["joined_block_ids"]
    versione = leggi(amb, m, a)["version"]
    with ThreadPoolExecutor(2) as pool:
        x, y = pool.submit(conferma, amb, altro, p), pool.submit(annulla_visita, amb, m, a.id, versione)
        esiti = (x.result().status_code, y.result().status_code)
    assert esiti in {(200, 412), (409, 200)}, esiti  # vince uno solo, l'altro ricarica
    assert len(attivi(amb, m)[1]) == (1 if esiti[0] == 200 else 0)


def test_opt_007_il_margine_cambiato_dopo_la_proposta_si_ricontrolla(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    altro = paziente(amb, m)
    fissa(amb, m, "09:00")
    p = proposta(amb, altro, occorrenza_alle(amb, altro, "09:45"))
    margine = amb.client.put(
        amb.s(m.az, m.sede, "parameters", "travel_buffer_enabled"),
        headers={**m.h, "If-Match": '"0"'},
        json={"value": False, "confirm_outside_recommended": True},
    )
    assert margine.status_code == 200, margine.text
    r = conferma(amb, altro, p)
    assert r.status_code == 409, r.text  # partenza e rientro calcolati con il margine di prima
    b = fissa(amb, altro, "09:45")
    assert [t["buffer_min"] for t in leggi(amb, altro, b)["route_block"]["stops"]] == [0, 0]


def test_annullare_l_unica_rimasta_libera_tutto(amb: Amb, az: Azienda) -> None:
    m, visite_ = tre(amb, az)
    for v in visite_:
        assert annulla_visita(amb, m, v.id, leggi(amb, m, v)["version"]).status_code == 200
    assert attivi(amb, m) == ([], [])


def test_termine_di_una_ricorrenza_ricompone_i_giri(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1, giorni=(GIORNO, "2030-06-05"))
    rid, ric, occ = serie(
        amb, m, fine="2030-06-05", window={"start": "09:00", "end": "09:15", "mode": "inizio"}
    )
    p = proposta(amb, m, occ[0]["id"])
    r = conferma(amb, m, p)
    assert r.status_code == 200, r.text
    della_serie = SimpleNamespace(id=r.json()["visits"][0]["visit_id"])
    altra = fissa(amb, paziente(amb, m), "09:45")
    assert tappe(amb, m, altra) == [della_serie.id, altra.id]
    x = anteprima_serie(amb, m, ric, termination={"from_date": GIORNO})
    assert x.status_code == 200, x.text
    r = termina(amb, m, ric, x.json()["digest"], GIORNO)
    assert r.status_code == 200, r.text
    assert dettaglio(amb, m, rid)["lines"][0]["recurrence"]["ended_from"] == GIORNO
    assert tappe(amb, m, altra) == [altra.id] and leggi(amb, m, altra)["feasibility_state"] == "fattibile"


# --- rivalutazione e rimedi ----------------------------------------------------------------------------------------------


def test_un_evento_riguarda_ogni_visita_del_giro_e_i_rimedi_una_per_volta(amb: Amb, az: Azienda) -> None:
    m, [a, b, c] = tre(amb, az, veicoli=2, operatori=2)
    assert blocca_mezzo(amb, m, b.veicolo).status_code == 201
    conflitti = {x["visit_id"]: x for x in aperti(amb, m)}
    assert conflitti.keys() == {a.id, b.id, c.id}
    r = rimedi(amb, m, conflitti[b.id])
    assert r["remedies"], r
    for x in r["remedies"]:
        assert x["change"]["other_stops"] == [] and x["change"]["vehicle_id"] != b.veicolo
        # mai l'operatore che intanto e in giro con le altre due visite
        assert x["change"]["assignments"][0]["operator_id"] != b.ops[0] or istante(
            x["change"]["planned_departure"]
        ) >= istante(alle("11:00"))


def test_turno_accorciato_e_parametro_cambiato_valgono_per_il_giro_intero(amb: Amb, az: Azienda) -> None:
    m, visite_ = tre(amb, az)
    assert cambia_turno(amb, m, visite_[0].ops[0], ("08:00", "11:00")).status_code == 200
    assert {leggi(amb, m, v)["feasibility_state"] for v in visite_} == {
        "non_fattibile"
    }  # si rientra dopo le 11
    assert cambia_turno(amb, m, visite_[0].ops[0], ("08:00", "18:00")).status_code == 200
    assert {leggi(amb, m, v)["feasibility_state"] for v in visite_} == {"fattibile"}
    preparazione(amb, m, 20, 0)
    turno_ = cambia_turno(amb, m, visite_[0].ops[0], ("08:00", "17:00"))
    assert turno_.status_code == 200
    # il parametro nuovo non sposta nulla: il giro resta scritto com'era e va verificato
    assert {leggi(amb, m, v)["feasibility_state"] for v in visite_} == {"da_verificare"}


# --- date alternative (W-OPT-005, MT-15) ----------------------------------------------------------------------------------


def test_opt_005_si_propone_anche_il_giorno_prima(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1, giorni=("2030-06-05",))
    turno(amb.owner, az, m.sede, m.ops[0], m.d, "2030-06-04")
    fermo_veicolo(amb.owner, az, m.veicolo, m.d, "2030-06-05 00:00+02", "2030-06-05 23:00+02")
    _, occ = richiesta_pianificabile(amb, m, riga(m.svc, requested_date="2030-06-05"))
    r = cerca(amb, m, occurrence_id=occ[0]["id"])
    assert r.status_code == 200 and r.json()["proposals"] == []
    assert [x["service_date"] for x in r.json()["alternative_dates"]] == ["2030-06-04"]
