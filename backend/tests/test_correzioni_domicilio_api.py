"""Correzione dell'indirizzo proposta dal telefono e decisa dall'ufficio (W-OPS-012; CA-OPS-012-01; TV-OPS-012; PER-036, PER-037; DEC-167;
DoR M08 §9) e dati della mappa dell'app (W-APP-004). Sessioni reali, ruolo applicativo, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import visite
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb
from tests.pian_ambiente import CASA_XY, SEDE_XY, conta, mondo
from tests.test_agenda_api import agenda, codice, ok, persona, quando
from tests.test_conflitti_api import impronta, leggi
from tests.test_giri_api import alle, istante
from tests.test_notifiche_api import centro, miei
from tests.test_sincronizzazione_api import giro, invia, rientra  # noqa: F401
from tests.test_trasferimento_richieste_api import destinazione, trasferisci
from tests.variazioni_ambiente import amb, annulla_visita, az, conferma_occ, dettaglio, serie  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
VIA = {"street": "Via Corretta", "civic": "12 B", "city": "Citta Inventata"}
SEGNO = {"east": "12.0712349", "north": "42.01", "source": "segno"}


def correggi(visita: str, ora: str, **carico: Any) -> dict[str, Any]:
    return {
        "client_event_id": str(uuid.uuid4()), "schema_version": 1, "type": "address.correction_proposed", "target_id": visita,
        "occurred_at": alle(ora), "payload": carico,
    }  # fmt: skip


def proposte(amb: Amb, g: SimpleNamespace, stato: str = "in_attesa", h: Any = None) -> Any:
    return amb.client.get(
        amb.s(g.az, g.m.sede, "address-proposals"), headers=h or g.m.h, params={"state": stato}
    )


def approva(amb: Amb, g: SimpleNamespace, x: dict[str, Any], h: Any = None, **corpo: Any) -> Any:
    return amb.client.post(
        amb.s(g.az, g.m.sede, "address-proposals", x["id"], "approve"),
        headers={**(h or g.m.h), "If-Match": f'"{x["patient_version"]}"'},
        json=corpo,
    )


def rifiuta(amb: Amb, g: SimpleNamespace, x: dict[str, Any], h: Any = None) -> Any:
    return amb.client.post(amb.s(g.az, g.m.sede, "address-proposals", x["id"], "reject"), headers=h or g.m.h)


def anagrafica(amb: Amb, g: SimpleNamespace, paziente: str) -> dict[str, Any]:
    return ok(amb.client.get(amb.s(g.az, g.m.sede, "patients", paziente), headers=g.m.h))


def voce(amb: Amb, p: SimpleNamespace, visita: str) -> dict[str, Any]:
    return next(v for v in ok(agenda(amb, p))["items"] if v["id"] == visita)


def test_ca_ops_012_segno_senza_rete_l_anagrafica_cambia_solo_se_l_ufficio_approva(
    amb: Amb, giro: SimpleNamespace, caplog: Any
) -> None:
    g, p = giro, giro.p
    prima = impronta(amb, g.az)
    c = correggi(g.a.id, "09:05", **SEGNO, note="  Il cancello   giusto SEGRETISSIMO ")
    rientra(amb, g.m, "11:00", p)
    with caplog.at_level(logging.DEBUG), ThreadPoolExecutor(3) as pool:
        esiti = [e for [(e, _)] in pool.map(lambda _: invia(amb, p, c), range(3))]
    assert sorted(esiti) == ["applied", "duplicate", "duplicate"]
    [x] = ok(proposte(amb, g))["items"]
    vecchio = anagrafica(amb, g, x["patient_id"])
    assert vecchio["address"]["coordinates"] == {"east": CASA_XY[0], "north": CASA_XY[1]}
    assert x["current"]["coordinates"] == vecchio["address"]["coordinates"]
    assert x["proposed"] == {**x["current"], "coordinates": {"east": 12.071235, "north": 42.01}}
    assert not x["address_changed"] and x["coordinates_origin"] == "segno" and x["distance_m"] > 1000
    assert x["note"] == "Il cancello giusto SEGRETISSIMO" and x["patient_name"] and x["operator_name"]
    assert istante(x["proposed_at"]) == istante(alle("09:05")) and istante(x["received_at"]) == istante(
        alle("11:00")
    )
    [n] = centro(amb, g.m, category="domicilio")["items"]
    assert (n["code"], n["visits"][0]["visit_id"], n["operator_id"], n["can_resolve"]) == (
        "domicilio_da_controllare", g.a.id, p.op, False,
    )  # fmt: skip
    # l'app ci porta subito, l'indirizzo concordato resta
    v = voce(amb, p, g.a.id)
    assert v["address_proposal"]["state"] == "in_attesa" and v["address_proposal"]["street"] is None
    assert v["address_proposal"]["coordinates"]["y"] == 42.01 and v["coordinates"]["x"] == CASA_XY[0]
    assert voce(amb, p, g.b.id)["address_proposal"] is None
    # rifiutata: tutto com'era
    y = ok(rifiuta(amb, g, x))
    assert y["state"] == "rifiutata" and anagrafica(amb, g, x["patient_id"]) == vecchio
    assert codice(rifiuta(amb, g, x)) == codice(approva(amb, g, x)) == "proposta_gia_decisa"
    assert (
        voce(amb, p, g.a.id)["address_proposal"] is None
        and centro(amb, g.m, category="domicilio")["items"] == []
    )
    assert [z["code"] for z in miei(amb, p)["items"] if z["category"] == "domicilio"] == [
        "domicilio_non_corretto"
    ]
    assert impronta(amb, g.az) == prima
    # la nota e i punti stanno solo nella proposta
    assert "SEGRETISSIMO" not in caplog.text
    for tabella in ("security_audit_event", "operational_history_event", "tec_outbox", "notification"):
        [(quante,)] = amb.righe(
            g.az,
            f"SELECT count(*) FROM {tabella} x WHERE to_jsonb(x)::text LIKE '%%SEGRETISSIMO%%' OR to_jsonb(x)::text LIKE '%%12.0712%%'",  # noqa: S608
        )
        assert quante == 0
    azioni = amb.righe(
        g.az, "SELECT action_code FROM security_audit_event WHERE action_code LIKE 'domicilio.%%' ORDER BY 1"
    )
    assert azioni.count(("domicilio.proposta_ricevuta",)) == 1


def test_approvata_corregge_l_anagrafica_e_non_le_visite_gia_concordate(
    amb: Amb, giro: SimpleNamespace
) -> None:
    g, p = giro, giro.p
    prima = impronta(amb, g.az)
    rientra(amb, g.m, "08:00", p)
    assert invia(amb, p, correggi(g.a.id, "08:00", **VIA), correggi(g.a.id, "08:01", **VIA, note="Seconda")) == [("applied", None)] * 2  # fmt: skip
    r = ok(proposte(amb, g))
    [x] = r["items"]  # la seconda ha preso il posto della prima
    assert r["open_count"] == 1 and x["note"] == "Seconda" and x["address_changed"]
    [s] = ok(proposte(amb, g, "sostituita"))["items"]
    assert s["note"] is None and codice(approva(amb, g, s)) == "proposta_gia_decisa"
    assert [n["code"] for n in centro(amb, g.m, category="domicilio")["items"]] == [
        "domicilio_da_controllare"
    ]
    # il testo e nuovo e il punto non c'e: lo mette l'ufficio
    assert codice(approva(amb, g, x), 422) == "coordinate_mancanti"
    assert approva(amb, g, {**x, "patient_version": 99}).status_code == 412
    assert amb.client.post(amb.s(g.az, g.m.sede, "address-proposals", x["id"], "approve"), headers=g.m.h, json={}).status_code == 428  # fmt: skip
    punto = {"east": 12.08, "north": 42.02}
    y = ok(approva(amb, g, x, coordinates=punto, geocode_quality="alta"))
    # la terza visita e dello stesso paziente, la seconda di un altro
    assert y["state"] == "approvata" and [f["visit_id"] for f in y["future_visits"]] == [g.a.id, g.c.id]
    a = anagrafica(amb, g, x["patient_id"])
    assert {k: a["address"][k] for k in VIA} == VIA and a["address"]["coordinates"] == punto
    assert a["address"]["geocode_quality"] == "alta" and a["version"] == x["patient_version"] + 1
    assert impronta(amb, g.az) == prima
    v = voce(amb, p, g.a.id)
    assert v["address_proposal"]["state"] == "approvata" and v["address_proposal"]["street"] == VIA["street"]
    assert v["address"] != "Via Corretta 12 B"
    assert [z["code"] for z in miei(amb, p)["items"] if z["category"] == "domicilio"] == [
        "domicilio_corretto"
    ]


def test_approvare_non_cancella_il_resto_dell_indirizzo(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "08:00", p)
    paziente = str(g.m.paz)
    a = anagrafica(amb, g, paziente)
    resto = {
        "floor": "3", "lift": False, "parking": "In cortile", "intercom": "Int. 7", "access_notes": "Suonare due volte",
        "contact_name": "Referente Sintetico", "contact_phone": "+39000111222",
    }  # fmt: skip
    campi = {**{k: a["address"][k] for k in ("street", "civic", "city", "coordinates", "geocode_quality")}, "postal_code": "00100", **resto}  # fmt: skip
    url = amb.s(g.az, g.m.sede, "patients", paziente)
    ok(amb.client.patch(url, headers={**g.m.h, "If-Match": f'"{a["version"]}"'}, json={"address": campi}))
    for ora, citta, cap in (("08:01", a["address"]["city"], "00100"), ("08:02", "Altra Citta", None)):
        rientra(amb, g.m, ora, p)
        c = correggi(g.a.id, ora, **{**VIA, "city": citta, "civic": ora[-1]}, **SEGNO)
        assert invia(amb, p, c) == [("applied", None)]
        [x] = ok(proposte(amb, g))["items"]
        ok(approva(amb, g, x))
        dopo = anagrafica(amb, g, paziente)["address"]
        assert {k: dopo[k] for k in resto} == resto and dopo["postal_code"] == cap and dopo["city"] == citta
        assert voce(amb, p, g.a.id)["address_proposal"]["postal_code"] == cap


def test_un_punto_non_scelto_da_una_persona_non_guida_la_squadra(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "08:00", p)
    invia(amb, p, correggi(g.a.id, "08:00", **VIA))
    [x] = ok(proposte(amb, g))["items"]
    ok(approva(amb, g, x, coordinates={"east": 12.09, "north": 42.03}, geocode_quality="alta"))
    c = voce(amb, p, g.a.id)["address_proposal"]
    assert (c["street"], c["coordinates"], c["state"]) == (VIA["street"], None, "approvata")


def test_un_punto_per_l_indirizzo_di_prima_si_dice(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "08:00", p)
    invia(amb, p, correggi(g.a.id, "08:00", **SEGNO))
    [x] = ok(proposte(amb, g))["items"]
    assert x["visit_address"] is None
    a = anagrafica(amb, g, x["patient_id"])
    campi = {
        **{k: a["address"][k] for k in ("civic", "city", "coordinates", "geocode_quality")},
        "street": "Via Trasloco",
    }
    url = amb.s(g.az, g.m.sede, "patients", x["patient_id"])
    ok(amb.client.patch(url, headers={**g.m.h, "If-Match": f'"{a["version"]}"'}, json={"address": campi}))
    [x] = ok(proposte(amb, g))["items"]
    assert a["address"]["street"] in x["visit_address"] and x["proposed"]["street"] == "Via Trasloco"


def test_ceduta_la_richiesta_la_proposta_si_chiude_e_non_se_ne_aprono_altre(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    b = destinazione(amb, m)
    with come(amb.owner, az.id) as c:
        c.execute("ALTER TABLE patient_site_access DISABLE TRIGGER USER")
        c.execute("UPDATE patient_site_access SET access_basis = 'richiesta' WHERE patient_id = %s", (m.paz,))
        c.execute("ALTER TABLE patient_site_access ENABLE TRIGGER USER")
        c.commit()
    rid, _, occ = serie(amb, m)
    v = conferma_occ(amb, m, occ[0]["id"])
    p = persona(amb, m, v.ops[0])
    rientra(amb, m, "07:00", p)
    assert invia(amb, p, correggi(v.id, "07:00", **SEGNO)) == [("applied", None)]
    assert len(centro(amb, m, category="domicilio")["items"]) == 1
    assert annulla_visita(amb, m, v.id, leggi(amb, m, v)["version"]).status_code == 200
    r = trasferisci(amb, m, rid, b.sede, dettaglio(amb, m, rid)["version"])
    assert r.status_code == 200, r.text
    assert amb.righe(az, "SELECT state FROM address_correction_proposal") == [("sostituita",)]
    assert centro(amb, m, category="domicilio")["items"] == []
    assert invia(amb, p, correggi(v.id, "07:00", **SEGNO)) == [("rejected", visite.M_NON_TROVATA)]


def test_l_app_segue_l_indirizzo_deciso_dall_ufficio_non_la_proposta(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "08:00", p)
    assert invia(amb, p, correggi(g.a.id, "08:00", **VIA, **SEGNO)) == [("applied", None)]
    [x] = ok(proposte(amb, g))["items"]
    ok(approva(amb, g, x, coordinates={"east": 12.09, "north": 42.03}))  # il segno era sbagliato
    c = voce(amb, p, g.a.id)["address_proposal"]
    assert (c["street"], c["coordinates"]) == (VIA["street"], {"x": 12.09, "y": 42.03})
    assert c["postal_code"] == anagrafica(amb, g, x["patient_id"])["address"]["postal_code"]
    # il paziente cambia ancora casa: vale l'anagrafica di adesso
    a = anagrafica(amb, g, x["patient_id"])
    campi = {**{k: a["address"][k] for k in ("city", "postal_code", "geocode_quality")}, "street": "Via Nuova", "civic": "9", "coordinates": {"east": 12.1, "north": 42.04}}  # fmt: skip
    url = amb.s(g.az, g.m.sede, "patients", x["patient_id"])
    ok(amb.client.patch(url, headers={**g.m.h, "If-Match": f'"{a["version"]}"'}, json={"address": campi}))
    c = voce(amb, p, g.a.id)["address_proposal"]
    assert (c["street"], c["civic"], c["coordinates"]) == ("Via Nuova", "9", {"x": 12.1, "y": 42.04})


def test_una_proposta_vecchia_arrivata_tardi_non_prende_il_posto(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "11:00", p)
    vecchia = correggi(g.a.id, "09:00", **SEGNO, note="Vecchia")
    assert invia(amb, p, correggi(g.a.id, "10:00", **VIA)) == [("applied", None)]
    assert invia(amb, p, vecchia) == [("applied", None)]
    r = ok(proposte(amb, g))
    assert r["open_count"] == 1 and [x["address_changed"] for x in r["items"]] == [True]
    assert [x["note"] for x in ok(proposte(amb, g, "sostituita"))["items"]] == ["Vecchia"]
    [n] = centro(amb, g.m, category="domicilio")["items"]
    assert n["occurrences"] == 1
    # lo stesso se l'ufficio ha gia deciso quella piu recente
    ok(approva(amb, g, r["items"][0], coordinates={"east": 12.09, "north": 42.03}))
    assert invia(amb, p, correggi(g.a.id, "09:30", **SEGNO)) == [("applied", None)]
    assert (
        ok(proposte(amb, g))["items"] == []
        and voce(amb, p, g.a.id)["address_proposal"]["state"] == "approvata"
    )


def test_proposte_non_valide_e_visite_di_altri(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:00", p)
    sbagliate = [
        {}, {"note": "solo una nota"}, {"street": "Via"}, {"east": "12", "source": "segno"}, {"east": "12", "north": "42"},
        {**SEGNO, "north": "91"}, {**SEGNO, "east": "nan"}, {**SEGNO, "source": "gps"}, {**VIA, "postal_code": "!"}, {**VIA, "altro": "x"},
        {**VIA, "note": "x" * 301}, {"postal_code": "00100"},
    ]  # fmt: skip
    assert invia(amb, p, *[correggi(g.a.id, "09:00", **s) for s in sbagliate]) == [("rejected", "comando_non_valido")] * len(sbagliate)  # fmt: skip
    ignota = correggi(str(uuid.uuid4()), "09:00", **SEGNO)
    assert invia(amb, p, ignota) == [("rejected", visite.M_NON_TROVATA)]
    altro = next(str(o) for o in g.m.ops if str(o) != p.op)
    q = persona(amb, g.m, altro)
    rientra(amb, g.m, "09:00", q)
    c = correggi(g.a.id, "09:00", **SEGNO)
    assert invia(amb, q, c) == [("rejected", visite.M_NON_TROVATA)]
    assert conta(amb, g.az, "address_correction_proposal") == [0]
    # lo stesso id con un altro contenuto; una rimasta sul telefono revocato arriva lo stesso
    assert invia(amb, p, {**c, "to_review": True}) == [("applied", None)]
    assert invia(amb, p, {**c, "payload": {**SEGNO, "north": "42.5"}}) == [("rejected", "evento_duplicato")]


def test_chi_decide(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:00", p)
    assert invia(amb, p, correggi(g.a.id, "09:00", **SEGNO)) == [("applied", None)]
    [x] = ok(proposte(amb, g))["items"]
    # l'operatore no, l'altra azienda e l'altra sede nemmeno sanno che esiste
    assert proposte(amb, g, h=p.h).status_code in (403, 404)
    assert rifiuta(amb, g, x, p.h).status_code in (403, 404)
    altra = azienda_nuova(amb.owner)
    _, h = amb.utente(altra, A, [altra.s1])
    assert rifiuta(amb, g, x, h).status_code == 404
    _, h2 = amb.utente(g.az, A, [g.az.s2])
    amb.sede(h2, g.az.s2)
    r = amb.client.post(amb.s(g.az, g.az.s2, "address-proposals", x["id"], "reject"), headers=h2)
    assert r.status_code == 404
    # senza il permesso di approvare, o senza quello sull'anagrafica, non si legge e non si decide
    for chiave in ("operativo.domicilio.approvare", "operativo.paziente.anagrafica"):
        chi, hn = amb.utente(g.az, A, [g.m.sede])
        amb.sede(hn, g.m.sede)
        amb.nega(g.az, chi, g.m.d, chiave, g.m.sede)
        esiti = [proposte(amb, g, h=hn), approva(amb, g, x, hn), rifiuta(amb, g, x, hn)]
        assert [r.status_code for r in esiti] == [403, 403, 403], chiave
    # l'amministrativo della sede si; due insieme, una sola decisione
    _, h3 = amb.utente(g.az, A, [g.m.sede])
    amb.sede(h3, g.m.sede)
    with ThreadPoolExecutor(2) as pool:
        esiti = sorted(
            f.result().status_code
            for f in [pool.submit(approva, amb, g, x, h3), pool.submit(rifiuta, amb, g, x, g.m.h)]
        )
    assert esiti[0] == 200 and esiti[1] == 409


def test_senza_piu_accesso_al_paziente_la_proposta_non_si_vede(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:00", p)
    invia(amb, p, correggi(g.a.id, "09:00", **SEGNO))
    [x] = ok(proposte(amb, g))["items"]
    with come(amb.owner, g.az.id) as c:
        c.execute("ALTER TABLE patient_site_access DISABLE TRIGGER USER")
        c.execute(
            "UPDATE patient_site_access SET revoked_at = now(), revoked_by = granted_by WHERE patient_id = %s",
            (x["patient_id"],),
        )
        c.execute("ALTER TABLE patient_site_access ENABLE TRIGGER USER")
        c.commit()
    r = ok(proposte(amb, g))
    assert (r["items"], r["open_count"]) == ([], 0)
    assert approva(amb, g, x).status_code == 404


def test_ca_app_004_giro_del_giorno_per_la_mappa(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    quando(amb, g.m, "07:30", p)
    r = ok(agenda(amb, p))
    [b] = r["routes"]
    assert [t["visit_id"] for t in b["stops"]] == [g.a.id, g.b.id, g.c.id]
    assert b["site_coordinates"] == {"x": SEDE_XY[0], "y": SEDE_XY[1]}
    assert (
        all(t["travel_s"] >= 0 and t["distance_m"] >= 0 for t in b["stops"])
        and b["stops"][0]["distance_m"] > 0
    )
    assert b["return_travel_s"] > 0 and b["return_distance_m"] > 0
    assert istante(b["departure"]) < istante(r["items"][0]["agreed_start"])
    assert (
        istante(b["planned_return"])
        == istante(b["expected_return"])
        > istante(r["items"][-1]["agreed_start"])
    )
    assert {(v["coordinates"]["x"], v["coordinates"]["y"]) for v in r["items"] if v["id"] != g.b.id} == {
        CASA_XY
    }
    # nessuna posizione di mezzi o colleghi
    assert "observed_at" not in str(r) and "signal" not in str(r)
    altro = next(str(o) for o in g.m.ops if str(o) != p.op)
    q = persona(amb, g.m, altro)
    assert ok(agenda(amb, q))["routes"] == []
