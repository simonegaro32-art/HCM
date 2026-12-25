"""Il motore via API (W-OPT-001/003/004/015, W-ARC-018; CA-OPT-004-01, CA-OPT-015-01; TV-OPT-004/015, INT-03; DEC-125,
DEC-127, DEC-128): piu visite nuove della stessa proposta nello stesso giro, conferma intera e parziale, esito nel registro
delle ricerche. Sessioni reali, ruolo applicativo, RLS FORCE. Coordinate inventate, tempi della matrice finta. SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest

from tests.account_ambiente import Azienda
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import (
    GIORNO,
    cerca,
    chiave,
    conferma,
    conta,
    mondo,
    richiesta_pianificabile,
    sede_con_turni,
    verifica,
)
from tests.richieste_ambiente import riga
from tests.test_conflitti_api import aperti, leggi
from tests.test_giri_api import alle, fissa, istante, paziente, tappe
from tests.test_modifiche_api import attivi
from tests.variazioni_ambiente import amb, az  # noqa: F401

pytestmark = pytest.mark.db
SCRITTURE = ("schedule_revision", "route_block", "visit_schedule_revision", "operational_history_event")


def richiesta(amb: Amb, m: SimpleNamespace, *ore: str) -> tuple[str, list[str]]:
    """Una richiesta con una prestazione per ogni ora; ognuna puo cominciare solo in quel quarto d'ora."""
    righe = []
    for o in ore:
        dopo = int(o[:2]) * 60 + int(o[3:]) + 15
        fine = f"{dopo // 60:02d}:{dopo % 60:02d}"
        righe.append(riga(m.svc, requested_date=GIORNO, window={"start": o, "end": fine, "mode": "inizio"}))
    rid, occ = richiesta_pianificabile(amb, m, *righe)
    assert len(occ) == len(ore)
    return rid, [str(o["id"]) for o in occ]


def insieme(amb: Amb, m: SimpleNamespace, rid: str) -> dict[str, Any]:
    r = cerca(amb, m, request_id=rid)
    assert r.status_code == 200 and len(r.json()["proposals"]) == 1, r.text
    return dict(r.json())


def per_ora(p: dict[str, Any]) -> list[dict[str, Any]]:
    return sorted(p["changes"], key=lambda c: istante(c["proposed_start"]))


def test_tre_visite_nuove_in_un_giro_solo_dalla_proposta_alla_conferma(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=2)
    rid, _ = richiesta(amb, m, "09:00", "09:45", "10:30")
    j = insieme(amb, m, rid)
    assert j["result_class"] == "OPTIMAL" and j["uncovered"] == [] and j["kind"] == "serie"
    p = j["proposals"][0]
    cambi = per_ora(p)
    ids = [c["occurrence_id"] for c in cambi]
    assert [istante(c["proposed_start"]) for c in cambi] == [
        istante(alle(o)) for o in ("09:00", "09:45", "10:30")
    ]
    assert len({(c["vehicle_id"], c["planned_departure"], c["planned_return"]) for c in cambi}) == 1
    for c in cambi:
        assert c["same_route_occurrence_ids"] == [i for i in ids if i != c["occurrence_id"]]
        assert c["joined_block_ids"] == [] and c["other_stops"] == []
    riletta = amb.client.get(amb.s(m.az, m.sede, "planning", "proposals", p["id"]), headers=m.h)
    assert (
        riletta.status_code == 200
        and per_ora(riletta.json()) == cambi
        and riletta.json()["digest"] == p["digest"]
    )
    # il registro dice metodo e versione; l'API no (REQ-OPT-004)
    assert amb.righe(az, "SELECT result_class, algorithm_version FROM optimization_run") == [
        ("OPTIMAL", "motore-1/cp_sat")
    ]
    assert "motore-1" not in str(j)

    k, v = chiave(), [verifica(i) for i in ids]
    r = conferma(amb, m, p, key=k, verifiche=v)
    assert r.status_code == 200, r.text
    visite = [SimpleNamespace(id=v["visit_id"]) for v in r.json()["visits"]]
    assert len(visite) == 3
    attese = tappe(amb, m, visite[0])
    assert len(attese) == 3 and all(tappe(amb, m, x) == attese for x in visite)
    assert amb.righe(az, "SELECT count(*) FROM route_block") == [(1,)]
    ops, mezzi = attivi(amb, m)
    assert len(ops) == len(mezzi) == 1 and aperti(amb, m) == []
    giro = leggi(amb, m, visite[0])["route_block"]
    assert istante(giro["planned_departure"]) == istante(cambi[0]["planned_departure"])
    assert istante(giro["planned_return"]) == istante(cambi[0]["planned_return"])
    # replica: stessa risposta, nessuna scrittura in piu
    foto = conta(amb, az, *SCRITTURE)
    ancora = conferma(amb, m, p, key=k, verifiche=v)
    assert ancora.status_code == 200 and ancora.json()["visits"] == r.json()["visits"]
    assert conta(amb, az, *SCRITTURE) == foto


def test_conferma_di_una_parte_ricalcola_il_giro(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    rid, _ = richiesta(amb, m, "09:00", "09:45", "10:30")
    p = insieme(amb, m, rid)["proposals"][0]
    a, b, c = per_ora(p)
    r = conferma(amb, m, p, [a["occurrence_id"], b["occurrence_id"]])
    assert r.status_code == 200, r.text
    va, vb = (SimpleNamespace(id=v["visit_id"]) for v in r.json()["visits"])
    assert len(tappe(amb, m, va)) == 2 and tappe(amb, m, va) == tappe(amb, m, vb)
    giro = leggi(amb, m, va)["route_block"]
    assert istante(giro["planned_departure"]) == istante(a["planned_departure"])
    assert istante(giro["planned_return"]) < istante(c["planned_return"])  # rientra prima: la terza non c'e
    assert len(attivi(amb, m)[1]) == 1
    # la terza si cerca di nuovo e rientra nel giro confermato
    j = insieme(amb, m, rid)
    [ch] = j["proposals"][0]["changes"]
    assert (
        ch["occurrence_id"] == c["occurrence_id"]
        and len(ch["other_stops"]) == 2
        and ch["same_route_occurrence_ids"] == []
    )
    assert conferma(amb, m, j["proposals"][0]).status_code == 200
    assert len(tappe(amb, m, va)) == 3 and len(attivi(amb, m)[1]) == 1


def test_due_visite_nuove_entrano_insieme_in_un_giro_confermato(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    altro = paziente(amb, m)
    gia = fissa(amb, altro, "09:45")
    prima = leggi(amb, m, gia)
    rid, _ = richiesta(amb, m, "09:00", "10:30")
    j = insieme(amb, m, rid)
    p = j["proposals"][0]
    assert j["result_class"] == "OPTIMAL"
    for c in p["changes"]:
        assert len(c["same_route_occurrence_ids"]) == 1 and len(c["joined_block_ids"]) == 1
        assert [t["visit_id"] for t in c["other_stops"]] == [gia.id]
    r = conferma(amb, m, p)
    assert r.status_code == 200, r.text
    assert len(tappe(amb, m, gia)) == 3 and tappe(amb, m, gia)[1] == gia.id
    dopo = leggi(amb, m, gia)
    for campo in ("agreed_start", "duration_s", "agreement_revision_no", "confirmation_state"):
        assert dopo[campo] == prima[campo]  # la visita gia confermata non cambia orario ne accordo
    # il giro si riscrive UNA volta sola, non una per visita nuova
    assert [x["cause"] for x in dopo["revisions"]] == ["conferma", "ricomposizione"]
    assert len(attivi(amb, m)[1]) == 1 and aperti(amb, m) == []


def test_conferma_parziale_in_un_giro_confermato(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    gia = fissa(amb, paziente(amb, m), "09:45")
    rid, _ = richiesta(amb, m, "09:00", "10:30")
    p = insieme(amb, m, rid)["proposals"][0]
    primo = per_ora(p)[0]
    r = conferma(amb, m, p, [primo["occurrence_id"]])
    assert r.status_code == 200, r.text
    assert tappe(amb, m, gia) == [r.json()["visits"][0]["visit_id"], gia.id]


def test_conferma_parziale_che_lascia_un_vuoto_lungo_nel_giro_confermato_si_rifiuta(
    amb: Amb, az: Azienda
) -> None:
    """Senza le visite di mezzo il giro confermato avrebbe un'attesa lunga (MAT-013): la ricerca non lo proporrebbe, quindi
    nemmeno la conferma lo accetta. Nessuna scrittura."""
    m = mondo(amb, az, operatori=1)
    gia = fissa(amb, paziente(amb, m), "09:00")
    rid, _ = richiesta(amb, m, "09:45", "10:30", "11:15")
    p = insieme(amb, m, rid)["proposals"][0]
    prima, seconda, ultima = per_ora(p)
    assert (
        ultima["same_route_occurrence_ids"] == [prima["occurrence_id"], seconda["occurrence_id"]]
        and ultima["joined_block_ids"]
    ), p
    foto = conta(amb, az, *SCRITTURE)
    r = conferma(amb, m, p, [ultima["occurrence_id"]])
    assert r.status_code == 409 and r.json()["code"] == "proposta_non_valida", r.text
    assert conta(amb, az, *SCRITTURE) == foto and tappe(amb, m, gia) == [gia.id]
    # la prima da sola invece va bene
    assert conferma(amb, m, p, [prima["occurrence_id"]]).status_code == 200
    assert len(tappe(amb, m, gia)) == 2


def test_risorse_prese_dopo_la_proposta_nessuna_visita_del_giro_si_conferma(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    rid, _ = richiesta(amb, m, "09:00", "09:45")
    p = insieme(amb, m, rid)["proposals"][0]
    foto = conta(amb, az, *SCRITTURE)
    # un'altra visita prende lo stesso operatore proprio in quel momento
    fissa(amb, paziente(amb, m), "09:15")
    dopo_l_altra = conta(amb, az, *SCRITTURE)
    assert dopo_l_altra != foto
    r = conferma(amb, m, p)
    assert r.status_code in (409, 412), r.text
    assert conta(amb, az, *SCRITTURE) == dopo_l_altra  # tutto o niente


def test_int_03_due_conferme_insieme_sullo_stesso_giro_una_sola_vince(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    altro = paziente(amb, m)
    gia = fissa(amb, m, "09:45")
    proposte = []
    for w in (m, altro):
        rid, _ = richiesta(amb, w, "09:00", "10:30")
        proposte.append(insieme(amb, w, rid)["proposals"][0])
    assert all(len(c["joined_block_ids"]) == 1 for p in proposte for c in p["changes"])
    with ThreadPoolExecutor(2) as pool:
        esiti = list(pool.map(lambda p: conferma(amb, m, p), proposte))
    codici = sorted(r.status_code for r in esiti)
    assert codici[0] == 200 and codici[1] in (409, 412), [r.text for r in esiti]
    assert len(tappe(amb, m, gia)) == 3 and len(attivi(amb, m)[1]) == 1


def test_impossibile_dimostrato_e_una_sola_visita_restano_distinti(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=0)
    sede_con_turni(amb, m)
    rid, occ = richiesta(amb, m, "09:00", "10:30")
    r = cerca(amb, m, request_id=rid)
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["result_class"] == "INFEASIBLE_PROVEN" and j["proposals"] == []
    assert {u["result_class"] for u in j["uncovered"]} == {"INFEASIBLE_PROVEN"} and len(j["uncovered"]) == 2
    s = cerca(amb, m, occurrence_id=occ[0]).json()
    assert s["result_class"] == "SEARCH_EXHAUSTED_SUBDOMAIN" and s["proposals"] == []
