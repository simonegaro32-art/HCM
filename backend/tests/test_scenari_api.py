"""Assenze, guasti e scenari via API (W-STA-004, W-STA-010, W-VEH-005, W-HUB-005; CA-STA-004-01, CA-STA-010-01, CA-VEH-005-01,
CA-HUB-005-01; TV-STA-004/010, TV-VEH-005, MAT-023, MAT-024, UI-RES-03, UI-RES-07; DEC-136, DEC-137; DoR M07 §9). Sessioni reali,
ruolo applicativo, RLS FORCE. Coordinate inventate, tempi della matrice finta. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import Amb, O
from tests.pian_ambiente import chiave, conferma, conta, mondo, ora_db, se, turno, verifica
from tests.test_conflitti_api import aperti, cambia_turno, impronta, leggi
from tests.test_giri_api import alle, istante, occorrenza_alle, paziente, proposta, tappe, tre
from tests.test_urgenze_api import adesso, occorrenza, urgente
from tests.variazioni_ambiente import amb, az  # noqa: F401

pytestmark = pytest.mark.db
SCRITTURE = ("visit", "schedule_revision", "visit_schedule_revision", "proposal_acceptance", "route_block")


def assente(amb: Amb, m: SimpleNamespace, operatore: str, da: str | None = "00:00", a: str | None = "23:00", **x: Any) -> Any:  # fmt: skip
    corpo: dict[str, Any] = {"reason_code": "assenza_imprevista"}
    if da is not None:
        corpo["starts_at"] = alle(da)
    if a is not None:
        corpo["ends_at"] = alle(a)
    return amb.client.post(
        amb.s(m.az, m.sede, "operators", operatore, "unavailability"), headers=m.h, json={**corpo, **x}
    )


def fermo(amb: Amb, m: SimpleNamespace, veicolo: str, da: str | None = None, **x: Any) -> Any:
    corpo: dict[str, Any] = {"reason_code": "guasto", **x}
    if da is not None:
        corpo["starts_at"] = alle(da)
    return amb.client.post(
        amb.s(m.az, m.sede, "vehicles", veicolo, "unavailability"), headers=m.h, json=corpo
    )


def scenari(amb: Amb, m: SimpleNamespace, *visite: str, h: dict[str, str] | None = None, **x: Any) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "planning", "scenario-searches"),
        headers=h or m.h,
        json={"visit_ids": list(visite), **x},
    )


def applica(
    amb: Amb, m: SimpleNamespace, s: dict[str, Any], key: dict[str, str] | None = None, digest: str | None = None, **x: Any
) -> Any:  # fmt: skip
    corpo = {
        "reason_code": "indisponibilita_risorsa",
        "patient_verifications": [
            verifica(c["change"]["occurrence_id"]) for c in s["changes"] if c["patient_verification_required"]
        ],
        "approved_vehicle_changes": [
            {"operator_id": c["operator_id"], "other_vehicle_id": c["other_vehicle_id"]}
            for c in s["vehicle_changes"]
        ],
        **x,
    }
    return amb.client.post(
        amb.s(m.az, m.sede, "planning", "scenarios", s["id"], "confirm"),
        headers={**m.h, **(key or chiave()), **se(digest or s["digest"])},
        json=corpo,
    )


def larga(amb: Amb, m: SimpleNamespace, da: str, a: str) -> SimpleNamespace:
    """Una visita confermata al primo orario proposto di una finestra larga."""
    occ = occorrenza_alle(amb, m, da, a)
    p = proposta(amb, m, occ)
    r = conferma(amb, m, p)
    assert r.status_code == 200, r.text
    c = p["changes"][0]
    return SimpleNamespace(
        id=r.json()["visits"][0]["visit_id"], occ=occ, cambio=c, veicolo=c["vehicle_id"],
        ops=[a["operator_id"] for a in c["assignments"]], inizio=istante(c["proposed_start"]),
    )  # fmt: skip


def rileggi(amb: Amb, m: SimpleNamespace, ricerca: dict[str, Any]) -> dict[str, Any]:
    r = amb.client.get(amb.s(m.az, m.sede, "planning", "scenario-searches", ricerca["id"]), headers=m.h)
    assert r.status_code == 200, r.text
    return dict(r.json())


# --- CA-STA-004-01: assenza, scenari a confronto, approvazione ------------------------------------------------------


def test_ca_sta_004_assenza_segnala_propone_e_non_cambia_nulla_finche_non_si_conferma(
    amb: Amb, az: Azienda
) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    prima = impronta(amb, az)
    [malato] = visite[0].ops
    r = assente(amb, m, malato)
    assert r.status_code == 201, r.text
    assert sorted(r.json()["affected_visit_ids"]) == sorted(v.id for v in visite)
    assert impronta(amb, az) == prima  # nessuna modifica silenziosa
    for v in visite:
        x = leggi(amb, m, v)
        assert (x["feasibility_state"], x["confirmation_state"]) == ("non_fattibile", "confermata")
        assert "assenza_dopo_conferma" in x["feasibility_reasons"]
    assert {c["cause_code"] for c in aperti(amb, m)} == {"assenza_dopo_conferma"}
    assert len(aperti(amb, m)) == 3

    foto = conta(amb, az, *SCRITTURE)
    s = scenari(amb, m, visite[1].id)  # basta una visita: si guarda tutto il suo giro
    assert s.status_code == 200, s.text
    ric = s.json()
    assert (ric["source"], ric["result_class"]) == ("richiesta", "FEASIBLE")
    assert sorted(x["visit_id"] for x in ric["affected"]) == sorted(v.id for v in visite)
    assert 1 <= len(ric["scenarios"]) <= 3
    firme = set()
    for x in ric["scenarios"]:
        assert x["state"] == "disponibile" and x["unresolved"] == []
        assert {c["visit_id"] for c in x["changes"]} == {v.id for v in visite}
        for c in x["changes"]:
            assert malato not in {a["operator_id"] for a in c["change"]["assignments"]}
            assert c["operators_changed"] and c["previous_operator_ids"] == [malato]
            assert not c["start_changed"] and not c["patient_verification_required"]
        firme.add(str(sorted((c["visit_id"], c["change"]["vehicle_id"], c["change"]["proposed_start"], str(c["change"]["assignments"])) for c in x["changes"])))  # fmt: skip
    assert len(firme) == len(ric["scenarios"])  # davvero diversi
    assert rileggi(amb, m, ric) == ric
    assert conta(amb, az, *SCRITTURE) == foto and impronta(amb, az) == prima

    scelto = ric["scenarios"][0]
    k = chiave()
    c = applica(amb, m, scelto, k)
    assert c.status_code == 200, c.text
    assert {v["visit_id"] for v in c.json()["visits"]} == {v.id for v in visite}
    for v in visite:
        x = leggi(amb, m, v)
        assert (x["feasibility_state"], x["feasibility_reasons"]) == ("fattibile", [])
        assert malato not in x["operator_ids"]
        assert istante(x["agreed_start"]) == istante(v.cambio["proposed_start"])
        assert x["revisions"][-1]["cause"] == "modifica"
        assert x["revisions"][-1]["reason_code"] == "indisponibilita_risorsa"
    assert aperti(amb, m) == []
    # una sola revisione del calendario per tutte e tre
    assert conta(amb, az, "schedule_revision")[0] == foto[1] + 1
    # il ritentativo riceve la stessa risposta, un corpo diverso no
    foto = conta(amb, az, *SCRITTURE)
    d = applica(amb, m, scelto, k)
    assert d.status_code == 200 and d.headers["Idempotent-Replayed"] == "true" and d.json() == c.json()
    assert applica(amb, m, scelto, k, reason_code="altro").json()["code"] == "chiave_riutilizzata"
    assert applica(amb, m, scelto).json()["code"] == "proposta_gia_confermata"
    assert conta(amb, az, *SCRITTURE) == foto
    stati = [x["state"] for x in rileggi(amb, m, ric)["scenarios"]]
    assert stati[0] == "confermata" and set(stati[1:]) <= {"superata"}
    altro = scenari(amb, m, visite[0].id)
    assert altro.status_code == 409 and altro.json()["code"] == "nessuna_visita_da_sistemare"


def test_senza_nessun_sostituto_le_visite_restano_irrisolte_e_confermate(amb: Amb, az: Azienda) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=1)
    assert assente(amb, m, visite[0].ops[0]).status_code == 201
    prima = impronta(amb, az)
    ric = scenari(amb, m, visite[0].id).json()
    assert ric["scenarios"] == [] and ric["result_class"] == "SEARCH_EXHAUSTED_SUBDOMAIN"
    assert ric["diagnostic_codes"] and all(x["reason_codes"] for x in ric["affected"])
    assert impronta(amb, az) == prima


def test_scenario_parziale_dice_quali_visite_non_risolve(amb: Amb, az: Azienda) -> None:
    """Il collega lavora solo fino alle 10: riesce a fare la prima visita, le altre restano con il loro conflitto."""
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    malato = visite[0].ops[0]
    sano = next(str(o) for o in m.ops if str(o) != malato)
    assert cambia_turno(amb, m, sano, ("08:00", "10:00")).status_code == 200
    assert assente(amb, m, malato).status_code == 201
    ric = scenari(amb, m, visite[0].id).json()
    [s, *_] = ric["scenarios"]
    assert {c["visit_id"] for c in s["changes"]} == {visite[0].id}
    assert {x["visit_id"] for x in s["unresolved"]} == {visite[1].id, visite[2].id}
    assert all(x["reason_codes"] for x in s["unresolved"])
    r = applica(amb, m, s)
    assert r.status_code == 200, r.text
    assert set(r.json()["unresolved_visit_ids"]) == {visite[1].id, visite[2].id}
    assert leggi(amb, m, visite[0])["feasibility_state"] == "fattibile"
    for v in visite[1:]:
        x = leggi(amb, m, v)
        assert (x["feasibility_state"], x["confirmation_state"]) == ("non_fattibile", "confermata")
        assert x["operator_ids"] == [malato]
    assert {c["visit_id"] for c in aperti(amb, m)} == {visite[1].id, visite[2].id}


def test_se_serve_un_altro_orario_ci_vuole_la_verifica_col_paziente(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=2)
    v = larga(amb, m, "09:00", "16:00")
    malato = v.ops[0]
    sano = next(str(o) for o in m.ops if str(o) != malato)
    assert cambia_turno(amb, m, sano, ("12:00", "18:00")).status_code == 200
    assert assente(amb, m, malato).status_code == 201
    [s, *_] = scenari(amb, m, v.id).json()["scenarios"]
    [c] = s["changes"]
    assert c["start_changed"] and c["patient_verification_required"]
    assert istante(c["previous_start"]) == v.inizio
    occ = c["change"]["occurrence_id"]
    vecchia = (ora_db() - timedelta(hours=1)).isoformat()
    for ver, codice in (
        ([], "verifica_paziente_mancante"),
        ([verifica(occ, outcome="rifiutato")], "verifica_paziente_negativa"),
        ([verifica(occ), verifica(occ)], "selezione_non_valida"),
        ([verifica(uuid.uuid4()), verifica(occ)], "selezione_non_valida"),
        ([verifica(occ, declared_at=vecchia)], "verifica_paziente_fuori_finestra"),
    ):
        r = applica(amb, m, s, patient_verifications=ver)
        assert r.status_code == 422 and r.json()["code"] == codice, (codice, r.text)
    assert applica(amb, m, s, digest="0" * 64).status_code == 412
    r = applica(amb, m, s)
    assert r.status_code == 200, r.text
    x = leggi(amb, m, v)
    assert istante(x["agreed_start"]) == istante(c["change"]["proposed_start"]) >= istante(alle("12:00"))
    assert x["agreement_revision_no"] == 2 and x["feasibility_state"] == "fattibile"


def test_scenario_superato_se_una_visita_cambia_prima_della_conferma(amb: Amb, az: Azienda) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=3)
    assert assente(amb, m, visite[0].ops[0]).status_code == 201
    ric = scenari(amb, m, visite[0].id).json()
    s1, s2 = ric["scenarios"][:2]
    with ThreadPoolExecutor(2) as pool:
        esiti = list(pool.map(lambda s: applica(amb, m, s), (s1, s2)))
    assert sorted(r.status_code for r in esiti) == [200, 409], [r.text for r in esiti]
    perso = next(r for r in esiti if r.status_code == 409).json()
    assert perso["code"] in ("proposta_superata", "conflitto_concorrente"), perso
    assert {x["state"] for x in rileggi(amb, m, ric)["scenarios"]} <= {"confermata", "superata"}
    assert aperti(amb, m) == []


def test_giro_gia_partito_le_visite_cominciate_non_si_toccano(amb: Amb, az: Azienda) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    a, b, c = visite
    adesso(amb, m, istante(alle("09:10")))  # la prima e in corso
    malato = a.ops[0]
    assert assente(amb, m, malato, None, "23:00").status_code == 201
    ric = scenari(amb, m, b.id).json()
    assert ric["scenarios"], ric
    s = ric["scenarios"][0]
    assert {x["visit_id"] for x in s["changes"]} == {b.id, c.id}
    r = applica(amb, m, s)
    assert r.status_code == 200, r.text
    assert tappe(amb, m, a) == [a.id] and leggi(amb, m, a)["operator_ids"] == [malato]
    for v in (b, c):
        x = leggi(amb, m, v)
        assert x["feasibility_state"] == "fattibile" and x["operator_ids"] != [malato]


def test_fine_anticipata_e_annullamento_dell_assenza(amb: Amb, az: Azienda) -> None:
    m, visite = tre(amb, az, veicoli=1, operatori=1)
    op = visite[0].ops[0]
    x = assente(amb, m, op, "00:00", None).json()
    percorso = amb.s(az, m.sede, "operators", op, "unavailability")
    [riga] = amb.client.get(percorso, headers=m.h).json()["items"]
    assert (riga["id"], riga["state"], riga["ends_at"]) == (x["id"], "programmata", None)
    r = amb.client.post(f"{percorso}/{x['id']}/end", headers=m.h, json={})
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "annullata"
    assert aperti(amb, m) == []
    assert {leggi(amb, m, v)["feasibility_state"] for v in visite} == {"fattibile"}
    assert amb.client.post(f"{percorso}/{x['id']}/end", headers=m.h, json={}).status_code == 409


def test_la_stessa_assenza_inviata_due_volte_resta_una(amb: Amb, az: Azienda) -> None:
    m, visite = tre(amb, az, veicoli=1, operatori=1)
    op = visite[0].ops[0]
    x, y = assente(amb, m, op).json(), assente(amb, m, op).json()
    assert (x["id"], set(x["affected_visit_ids"])) == (y["id"], set(y["affected_visit_ids"]))
    assert conta(amb, az, "operator_unavailability") == [1]
    assert (
        assente(amb, m, op, reason_code="altro").json()["id"] != x["id"]
    )  # un altro motivo e un'altra assenza


# --- CA-STA-010-01: sostituzione di una persona ---------------------------------------------------------------------


def test_ca_sta_010_sostituto_incompatibile_bloccato_compatibile_con_impatto(amb: Amb, az: Azienda) -> None:
    from tests.operatori_ambiente import inserisci_operatore

    m, visite = tre(amb, az, veicoli=2, operatori=2)
    esce = visite[0].ops[0]
    entra = next(str(o) for o in m.ops if str(o) != esce)
    inadatto = str(inserisci_operatore(amb.owner, az.id, m.sede, "SENZAQUAL"))
    turno(amb.owner, az, m.sede, uuid.UUID(inadatto), m.d)
    prima = impronta(amb, az)
    r = scenari(amb, m, visite[0].id, replaced_operator_id=esce, substitute_operator_id=inadatto)
    assert r.status_code == 200, r.text
    assert r.json()["scenarios"] == []
    assert "qualifica_mancante" in {x for a in r.json()["affected"] for x in a["reason_codes"]} | set(r.json()["diagnostic_codes"])  # fmt: skip
    # senza coppia, o con la stessa persona: richiesta non valida
    assert scenari(amb, m, visite[0].id, replaced_operator_id=esce).status_code == 422
    assert scenari(amb, m, visite[0].id, replaced_operator_id=esce, substitute_operator_id=esce).status_code == 422  # fmt: skip
    r = scenari(amb, m, visite[0].id, replaced_operator_id=esce, substitute_operator_id=entra)
    assert r.status_code == 200, r.text
    [s] = r.json()["scenarios"]
    assert {c["visit_id"] for c in s["changes"]} == {v.id for v in visite}
    for c in s["changes"]:
        assert [a["operator_id"] for a in c["change"]["assignments"]] == [entra]
        assert not c["start_changed"] and not c["vehicle_changed"]
    assert impronta(amb, az) == prima
    # chi non puo confermare non applica
    _, ho = amb.utente(az, O, [m.sede])
    r = applica(amb, SimpleNamespace(az=az, sede=m.sede, h=ho), s, reason_code="esigenza_operativa")
    assert r.status_code == 403 and impronta(amb, az) == prima
    r = applica(amb, m, s, reason_code="esigenza_operativa")
    assert r.status_code == 200, r.text
    assert {tuple(leggi(amb, m, v)["operator_ids"]) for v in visite} == {(entra,)}


# --- CA-VEH-005-01: mezzo immobilizzato ------------------------------------------------------------------------------


def test_ca_veh_005_il_piano_non_riusa_il_mezzo_e_aspetta_il_rientro_della_squadra(
    amb: Amb, az: Azienda
) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    a, b, c = visite
    adesso(amb, m, istante(alle("09:10")))
    r = fermo(amb, m, a.veicolo, immobilized=True, crew_return_at=alle("12:00"))
    assert r.status_code == 201, r.text
    assert {leggi(amb, m, v)["feasibility_state"] for v in (b, c)} == {"non_fattibile"}  # nulla si sposta
    ric = scenari(amb, m, b.id).json()
    assert ric["scenarios"], ric
    for s in ric["scenarios"]:
        for x in s["changes"]:
            assert x["change"]["vehicle_id"] != a.veicolo
            if istante(x["change"]["planned_departure"]) < istante(alle("12:00")):
                assert a.ops[0] not in {y["operator_id"] for y in x["change"]["assignments"]}
    r = applica(amb, m, ric["scenarios"][0], reason_code="indisponibilita_risorsa")
    assert r.status_code == 200, r.text
    assert {leggi(amb, m, v)["feasibility_state"] for v in (b, c)} == {"fattibile"}


# --- Urgenze: far posto liberando un giro (DEC-140) ---------------------------------------------------------------------


def test_ca_hub_005_l_urgenza_senza_posto_trova_uno_scenario_su_piu_visite(amb: Amb, az: Azienda) -> None:
    """L'unica persona e l'unico mezzo sono fuori alle 9:15; quella visita puo farsi anche nel pomeriggio."""
    m = mondo(amb, az, veicoli=1, operatori=1)
    v = larga(amb, m, "09:00", "16:00")
    assert v.inizio == istante(alle("09:15"))
    # prima della visita non c'e tempo, e per farla prima la si ritarderebbe oltre la soglia
    occ = occorrenza(amb, paziente(amb, m), "09:15", "09:30")
    foto = conta(amb, az, *SCRITTURE)
    r = urgente(amb, m, occ)
    assert r.status_code == 200, r.text
    ric = r.json()
    assert ric["proposals"] == [] and ric["reorganization_search_id"], ric
    assert ric["levels"][-1]["level"] == "riorganizzazione" and ric["levels"][-1]["outcome"] == "trovati"
    letta = rileggi(amb, m, {"id": ric["reorganization_search_id"]})
    s = letta["scenarios"][0]
    per_visita = {c["visit_id"]: c for c in s["changes"]}
    assert set(per_visita) == {None, v.id}
    assert per_visita[None]["change"]["occurrence_id"] == occ
    assert all(c["patient_verification_required"] for c in s["changes"])
    assert conta(amb, az, *SCRITTURE) == foto
    # non e una proposta ordinaria: la conferma ordinaria e le sue letture non la vedono
    for p in (
        amb.client.get(amb.s(az, m.sede, "planning", "proposals", s["id"]), headers=m.h),
        amb.client.get(amb.s(az, m.sede, "planning", "slot-searches", letta["id"]), headers=m.h),
        amb.client.post(
            amb.s(az, m.sede, "planning", "proposals", s["id"], "confirm"),
            headers={**m.h, **chiave(), **se(s["digest"])},
            json={"selected_occurrence_ids": [occ], "patient_verifications": [verifica(occ)]},
        ),
    ):
        assert p.status_code == 404, p.text
    assert applica(amb, m, s, patient_verifications=[verifica(occ)]).json()["code"] == "verifica_paziente_mancante"  # fmt: skip
    r = applica(amb, m, s, reason_code="esigenza_operativa")
    assert r.status_code == 200, r.text
    assert len(r.json()["visits"]) == 2
    nuova = next(x["visit_id"] for x in r.json()["visits"] if x["visit_id"] != v.id)
    assert istante(leggi(amb, m, SimpleNamespace(id=nuova))["agreed_start"]) < istante(alle("09:30"))
    assert istante(leggi(amb, m, v)["agreed_start"]) > v.inizio
    assert aperti(amb, m) == []


# --- Permessi e isolamento ----------------------------------------------------------------------------------------------


def test_permessi_e_altra_sede(amb: Amb, az: Azienda) -> None:
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    op = visite[0].ops[0]
    assert assente(amb, m, op).status_code == 201
    s = scenari(amb, m, visite[0].id).json()
    _, ho = amb.utente(az, O, [m.sede])
    assert scenari(amb, m, visite[0].id, h=ho).status_code == 403
    _, h2 = amb.utente(az, "direzione", [az.s2])
    amb.sede(h2, az.s2)
    altra = SimpleNamespace(az=az, sede=az.s2, h=h2)
    assert scenari(amb, altra, visite[0].id).status_code == 404
    assert applica(amb, altra, s["scenarios"][0]).status_code == 404
    assert assente(amb, altra, op).status_code == 404
    assert assente(amb, SimpleNamespace(az=az, sede=m.sede, h=ho), op).status_code == 403
    estranea = azienda_nuova(amb.owner)  # un'altra azienda, con i suoi permessi pieni
    _, h3 = amb.utente(estranea, "direzione", [estranea.s1])
    amb.sede(h3, estranea.s1)
    fuori = SimpleNamespace(az=estranea, sede=estranea.s1, h=h3)
    assert scenari(amb, fuori, visite[0].id).status_code == 404
    assert applica(amb, fuori, s["scenarios"][0]).status_code == 404
    assert assente(amb, fuori, op).status_code == 404
    r = amb.client.get(amb.s(az, az.s2, "planning", "scenario-searches", s["id"]), headers=h2)
    assert r.status_code == 404
    assert amb.client.get(amb.s(az, az.s2, "planning", "scenario-searches"), headers=h2).json() == {"items": []}  # fmt: skip
    elenco = amb.client.get(amb.s(az, m.sede, "planning", "scenario-searches"), headers=m.h, params={"visit_id": visite[1].id}).json()  # fmt: skip
    assert [x["id"] for x in elenco["items"]] == [s["id"]]
    assert elenco["items"][0]["available_scenarios"] == len(s["scenarios"])
