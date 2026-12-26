"""Ritardo di una visita e orari previsti del giro (W-OPT-014; CA-OPT-014-01; TV-OPT-014, MAT-017; DEC-138; DoR M07 §9). Prima la
regola pura, poi le API con sessioni reali e RLS FORCE. Tempi della matrice finta. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import ritardi_giro
from tests.account_ambiente import Azienda
from tests.parametri_ambiente import Amb, O
from tests.pian_ambiente import conta
from tests.test_conflitti_api import aperti, cambia_turno, impronta, leggi
from tests.test_giri_api import alle, fissa, istante, tre
from tests.test_scenari_api import applica, assente, fermo, scenari
from tests.test_urgenze_api import adesso
from tests.variazioni_ambiente import amb, az  # noqa: F401

REGISTRI = ("visit_delay_report", "visit_eta", "optimization_run", "operational_conflict")


def ritardo(
    amb: Amb, m: SimpleNamespace, visita: str, da: str, a: str, h: dict[str, str] | None = None, **x: Any
) -> Any:
    corpo = {
        "expected_start": alle(da),
        "expected_end": alle(a),
        "reason": "prestazione_prolungata",
        "client_event_id": str(uuid.uuid4()),
        **x,
    }
    return amb.client.post(amb.s(m.az, m.sede, "visits", visita, "delays"), headers=h or m.h, json=corpo)


def test_elenchi_del_modello_uguali_alla_migrazione() -> None:
    import importlib
    from typing import get_args

    m = importlib.import_module("hcm_backend.migrations.versions.0058_assenze_scenari")
    assert get_args(ritardi_giro.MotivoRitardo) == ritardi_giro.MOTIVI == m.MOTIVI_RITARDO
    assert get_args(ritardi_giro.EsitoRitardo) == ritardi_giro.ESITI == m.ESITI_RITARDO


def test_serve_uno_scenario_solo_oltre_la_tolleranza_o_con_un_turno_a_rischio() -> None:
    from datetime import UTC, datetime

    ora = datetime(2030, 6, 3, 8, tzinfo=UTC)

    def p(stato: ritardi_giro.EsitoRitardo, minuti: int) -> ritardi_giro.Previsto:
        return ritardi_giro.Previsto(
            uuid.uuid4(), uuid.uuid4(), ora, ora + timedelta(minutes=30), stato, timedelta(minutes=minuti)
        )

    assert not ritardi_giro.serve_uno_scenario([p("assorbito", 0), p("orario_mancato", 15)], 15)
    assert ritardi_giro.serve_uno_scenario([p("orario_mancato", 16)], 15)
    assert ritardi_giro.serve_uno_scenario([p("rischio_turno", 0)], 15)
    assert ritardi_giro.peggiore([p("assorbito", 0), p("rischio_turno", 0), p("orario_mancato", 9)]) == "rischio_turno"  # fmt: skip


@pytest.mark.db
def test_ca_opt_014_assorbito_mancato_e_rischio_turno(amb: Amb, az: Azienda) -> None:
    """Giro 9:00, 9:45, 10:30 (mezz'ora l'una)."""
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    prima = impronta(amb, az)
    adesso(amb, m, istante(alle("09:20")))
    # 1) finisce due minuti dopo: chi viene dopo comincia comunque in orario, nessun solver
    r = ritardo(amb, m, a.id, "09:00", "09:32")
    assert r.status_code == 200, r.text
    x = r.json()
    assert (x["outcome"], x["changed"], x["reorganization_needed"], x["scenario_search"]) == ("assorbito", True, False, None)  # fmt: skip
    assert [v["visit_id"] for v in x["visits"]] == [a.id, b.id, c.id]
    assert [istante(v["expected_start"]) for v in x["visits"]] == [istante(alle(o)) for o in ("09:00", "09:45", "10:30")]  # fmt: skip
    assert aperti(amb, m) == [] and leggi(amb, m, b)["feasibility_state"] == "fattibile"
    # 2) dieci minuti oltre: la seconda comincia tardi, la terza no; solo una segnalazione
    corse = conta(amb, az, "optimization_run")
    x = ritardo(amb, m, a.id, "09:00", "09:40").json()
    stati = {v["visit_id"]: (v["state"], v["delay_minutes"]) for v in x["visits"]}
    assert x["outcome"] == "orario_mancato" and not x["reorganization_needed"], x
    assert stati[b.id][0] == "orario_mancato" and 0 < stati[b.id][1] <= 15
    assert stati[c.id][0] == "assorbito"
    d = leggi(amb, m, b)
    assert (d["feasibility_state"], d["feasibility_reasons"]) == ("da_verificare", ["orario_mancato"])
    assert d["delay"]["state"] == "orario_mancato"
    assert istante(d["delay"]["expected_start"]) > istante(d["agreed_start"]) == istante(alle("09:45"))
    assert [k["cause_code"] for k in aperti(amb, m)] == ["orario_mancato"]
    assert conta(amb, az, "optimization_run") == corse
    # 3) la stessa cosa detta di nuovo: nessun effetto
    foto = conta(amb, az, *REGISTRI)
    y = ritardo(amb, m, a.id, "09:00", "09:40", reason="traffico").json()
    assert y["changed"] is False and y["visits"] == x["visits"] and conta(amb, az, *REGISTRI) == foto
    # 4) il ritardo rientra: la segnalazione si chiude
    assert ritardo(amb, m, a.id, "09:00", "09:30").json()["outcome"] == "assorbito"
    assert aperti(amb, m) == [] and leggi(amb, m, b)["feasibility_state"] == "fattibile"
    assert impronta(amb, az) == prima  # visite, accordi e giri: mai toccati


@pytest.mark.db
def test_oltre_la_tolleranza_si_propone_un_altra_squadra_agli_stessi_orari(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    adesso(amb, m, istante(alle("09:20")))
    prima = impronta(amb, az)
    cid = str(uuid.uuid4())
    r = ritardo(amb, m, a.id, "09:00", "10:40", client_event_id=cid)
    assert r.status_code == 200, r.text
    x = r.json()
    assert x["outcome"] == "orario_mancato" and x["reorganization_needed"] is True
    ric = x["scenario_search"]
    assert ric["scenarios"], ric
    [s, *_] = ric["scenarios"]
    assert {y["visit_id"] for y in s["changes"]} == {b.id, c.id}
    for y in s["changes"]:
        assert not y["start_changed"] and a.ops[0] not in {
            z["operator_id"] for z in y["change"]["assignments"]
        }
    assert impronta(amb, az) == prima
    # stesso invio: niente di nuovo, nessuna seconda ricerca; dati diversi con lo stesso id: errore
    foto = conta(amb, az, *REGISTRI)
    y = ritardo(amb, m, a.id, "09:00", "10:40", client_event_id=cid).json()
    assert y["changed"] is False and y["scenario_search"] is None and conta(amb, az, *REGISTRI) == foto
    z = ritardo(amb, m, a.id, "09:00", "10:45", client_event_id=cid)
    assert z.status_code == 409 and z.json()["code"] == "evento_duplicato"
    r = applica(amb, m, s)
    assert r.status_code == 200, r.text
    for v in (b, c):
        d = leggi(amb, m, v)
        assert (d["feasibility_state"], d["delay"]) == (
            "fattibile",
            None,
        )  # l'orario previsto era del giro di prima
    assert aperti(amb, m) == []


@pytest.mark.db
def test_un_turno_che_finisce_prima_del_rientro_e_a_rischio(amb: Amb, az: Azienda) -> None:
    m, (a, _, c) = tre(amb, az, veicoli=2, operatori=2)
    assert cambia_turno(amb, m, a.ops[0], ("08:00", "11:30")).status_code == 200
    adesso(amb, m, istante(alle("10:35")))  # la terza e in corso
    x = ritardo(amb, m, c.id, "10:30", "11:40").json()
    assert x["outcome"] == "rischio_turno" and x["reorganization_needed"] is True
    # gia cominciata: nessuno scenario la sposta, resta la segnalazione
    assert x["scenario_search"] is None or x["scenario_search"]["scenarios"] == []
    d = leggi(amb, m, c)
    assert d["feasibility_state"] == "non_fattibile" and "rischio_turno" in d["feasibility_reasons"]
    assert "rischio_turno" in {k["cause_code"] for k in aperti(amb, m)}


@pytest.mark.db
def test_orari_impossibili_permessi_e_altra_sede(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az, veicoli=1, operatori=1)
    for da, fino in (("09:30", "09:10"), ("08:00", "09:00"), ("09:00", "23:30")):
        r = ritardo(amb, m, a.id, da, fino)
        assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "istante_non_valido", r.text
    assert ritardo(amb, m, a.id, "09:00", "09:40", reason="malattia").status_code == 422
    assert ritardo(amb, m, str(uuid.uuid4()), "09:00", "09:40").status_code == 404
    _, ho = amb.utente(az, O, [m.sede])
    assert ritardo(amb, m, a.id, "09:00", "09:40", h=ho).status_code == 403
    _, h2 = amb.utente(az, "direzione", [az.s2])
    amb.sede(h2, az.s2)
    altra = SimpleNamespace(az=az, sede=az.s2, h=h2)
    assert ritardo(amb, altra, a.id, "09:00", "09:40").status_code == 404
    assert conta(amb, az, "visit_delay_report", "visit_eta") == [0, 0]
    assert scenari(amb, m, a.id).status_code == 409


# --- Un ritardo gia segnalato conta in ogni ricerca e in ogni conferma (revisione DEC-26) ----------------------------------


@pytest.mark.db
def test_un_ritardo_annunciato_prima_di_partire_non_da_uno_scenario_finto(amb: Amb, az: Azienda) -> None:
    """Una sola squadra: la prima visita comincera un'ora dopo. Gli stessi orari con la stessa squadra non sono un rimedio."""
    m, (a, b, c) = tre(amb, az, veicoli=1, operatori=1)
    adesso(amb, m, istante(alle("08:20")))
    x = ritardo(amb, m, a.id, "10:00", "10:30", reason="traffico").json()
    assert x["reorganization_needed"] is True
    for s in (x["scenario_search"] or {"scenarios": []})["scenarios"]:
        orari = {y["visit_id"]: istante(y["change"]["proposed_start"]) for y in s["changes"]}
        assert all(y["start_changed"] for y in s["changes"]), s
        assert min(istante(y["change"]["planned_departure"]) for y in s["changes"]) > istante(alle("09:00"))
        assert orari.get(a.id, istante(alle("10:00"))) >= istante(alle("10:00"))
        r = applica(amb, m, s)
        assert r.status_code == 200, r.text
        # chi lo scenario non sistema resta in ritardo, con il suo avviso
        for v in (a, b, c):
            if v.id in {i["visit_id"] for i in s["unresolved"]}:
                assert leggi(amb, m, v)["delay"] is not None and leggi(amb, m, v)["feasibility_state"] != "fattibile"  # fmt: skip
        break
    else:
        assert {leggi(amb, m, v)["feasibility_state"] for v in (a, b)} == {"da_verificare"}
        assert aperti(amb, m) != []


@pytest.mark.db
def test_una_squadra_per_strada_non_riparte_dalla_sede(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    adesso(amb, m, istante(alle("08:58")))  # partita, non ancora arrivata
    x = ritardo(amb, m, a.id, "10:00", "10:30", reason="traffico").json()
    ric = x["scenario_search"]
    assert ric["scenarios"], ric
    for s in ric["scenarios"]:
        for y in s["changes"]:
            if a.ops[0] in {z["operator_id"] for z in y["change"]["assignments"]} or y["change"]["vehicle_id"] == a.veicolo:  # fmt: skip
                assert istante(y["change"]["planned_departure"]) > istante(alle("10:00")), y
    s = next((s for s in ric["scenarios"] if s["unresolved"]), None)
    if s is not None:
        assert applica(amb, m, s).status_code == 200
        [i, *_] = s["unresolved"]
        v = next(v for v in (a, b, c) if v.id == i["visit_id"])
        assert leggi(amb, m, v)["feasibility_state"] != "fattibile" and aperti(amb, m)


@pytest.mark.db
def test_il_ritardo_di_un_altro_giro_tiene_occupati_persona_e_mezzo(amb: Amb, az: Azienda) -> None:
    from tests.pian_ambiente import mondo

    m = mondo(amb, az, veicoli=2, operatori=2)
    a = fissa(amb, m, "09:00")
    assert cambia_turno(amb, m, a.ops[0], ("08:00", "11:00")).status_code == 200
    b = fissa(amb, m, "12:00")
    assert b.ops != a.ops
    assert cambia_turno(amb, m, a.ops[0], ("08:00", "18:00")).status_code == 200
    adesso(amb, m, istante(alle("09:20")))
    assert assente(amb, m, b.ops[0], None, "23:00").status_code == 201
    prima = scenari(amb, m, b.id).json()  # senza ritardo l'altro ci arriva
    [s, *_] = prima["scenarios"]
    assert ritardo(amb, m, a.id, "09:00", "13:00").status_code == 200
    r = applica(amb, m, s)  # il ritardo arrivato dopo la ricerca ferma la conferma
    assert r.status_code == 409 and r.json()["code"] == "proposta_non_valida", r.text
    assert scenari(amb, m, b.id).json()["scenarios"] == []
    assert leggi(amb, m, b)["feasibility_state"] == "non_fattibile"


@pytest.mark.db
def test_una_visita_non_cominciata_per_il_ritardo_si_puo_spostare(amb: Amb, az: Azienda) -> None:
    m, (a, b, _c) = tre(amb, az, veicoli=2, operatori=2)
    adesso(amb, m, istante(alle("10:00")))
    x = ritardo(amb, m, a.id, "09:00", "10:40").json()  # la seconda era alle 9:45 e non e cominciata
    ric = x["scenario_search"]
    spostate = {y["visit_id"] for s in ric["scenarios"] for y in s["changes"]}
    assert b.id in spostate and a.id not in spostate, ric
    s = next(s for s in ric["scenarios"] if b.id in {y["visit_id"] for y in s["changes"]})
    [y] = [y for y in s["changes"] if y["visit_id"] == b.id]
    assert y["start_changed"] and y["patient_verification_required"]
    r = applica(amb, m, s)
    assert r.status_code == 200, r.text
    assert leggi(amb, m, b)["feasibility_state"] == "fattibile"


@pytest.mark.db
def test_una_visita_che_si_prolunga_non_e_finita(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    adesso(amb, m, istante(alle("10:00")))
    assert ritardo(amb, m, a.id, "09:00", "10:40").status_code == 200
    r = assente(amb, m, a.ops[0], None, "23:00")
    assert set(r.json()["affected_visit_ids"]) == {a.id, b.id, c.id}


@pytest.mark.db
def test_ca_veh_005_guasto_dopo_il_rientro_previsto_di_un_giro_in_ritardo(amb: Amb, az: Azienda) -> None:
    m, (a, _, c) = tre(amb, az, veicoli=2, operatori=2)
    adesso(amb, m, istante(alle("10:40")))
    assert ritardo(amb, m, c.id, "10:30", "12:30").status_code == 200
    adesso(amb, m, istante(alle("12:00")))  # dovevano essere rientrati alle 11:14
    r = fermo(amb, m, a.veicolo, immobilized=True)
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "rientro_squadra_non_valido"
    assert fermo(amb, m, a.veicolo, immobilized=True, crew_return_at=alle("15:00")).status_code == 201
    [(motivo, op)] = amb.righe(az, "SELECT reason_code, operator_id::text FROM operator_unavailability")
    assert (motivo, op) == ("recupero_mezzo", a.ops[0])
    # con un mezzo in sede un'ora di rientro non avrebbe effetto: si rifiuta
    libero = next(str(v) for (v,) in amb.righe(az, "SELECT id FROM vehicle") if str(v) != a.veicolo)
    r = fermo(amb, m, libero, immobilized=True, crew_return_at=alle("15:00"))
    assert r.status_code == 422, r.text
