"""Urgenze sul territorio via API (W-URG-001, W-URG-002, W-TER-001, W-TER-002, W-OPT-005 parte urgenze, W-OPT-006;
REQ-URG-001/002, REQ-TER-001/002; CA-URG-001-01, CA-URG-002-01; DEC-129...132; DoR M07 §7). Sessioni reali, ruolo applicativo,
RLS FORCE. Coordinate inventate, tempi della matrice finta. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import (
    GIORNO,
    cerca,
    chiave,
    conta,
    mondo,
    ora_db,
    richiesta_pianificabile,
    se,
    verifica,
)
from tests.richieste_ambiente import riga
from tests.test_conflitti_api import aperti, leggi
from tests.test_giri_api import alle, cause, fissa, istante, paziente, tappe
from tests.test_modifiche_api import anteprima, applica
from tests.test_riesame_api import VIGILIA, entra, proposte, pubblicati, riesamina  # noqa: F401
from tests.variazioni_ambiente import amb, annulla_visita, az  # noqa: F401

pytestmark = pytest.mark.db
SCRITTURE = (
    "visit",
    "schedule_revision",
    "visit_schedule_revision",
    "appointment_change_verification",
    "proposal_acceptance",
    "operational_history_event",
)


def occorrenza(amb: Amb, m: SimpleNamespace, da: str, a: str, priority: str = "urgente") -> str:
    r = riga(m.svc, requested_date=GIORNO, window={"start": da, "end": a, "mode": "inizio"})
    return str(richiesta_pianificabile(amb, m, r, priority=priority)[1][0]["id"])


def urgente(amb: Amb, m: SimpleNamespace, occ: str, **extra: Any) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "planning", "urgent-searches"), headers=m.h, json={"occurrence_id": occ, **extra}
    )


def proposta_ritardante(amb: Amb, m: SimpleNamespace, occ: str) -> dict[str, Any]:
    r = urgente(amb, m, occ)
    assert r.status_code == 200, r.text
    return dict(next(p for p in r.json()["proposals"] if p["urgent_impacts"]))


def sentito(visita: str, **extra: Any) -> dict[str, Any]:
    return {"visit_id": visita, "channel": "telefono", "outcome": "accettato", "declared_at": ora_db().isoformat(), **extra}  # fmt: skip


def conferma(
    amb: Amb, m: SimpleNamespace, p: dict[str, Any], ritardate: list[dict[str, Any]] | None, key: dict[str, str] | None = None,
    prime: list[dict[str, Any]] | None = None,
) -> Any:  # fmt: skip
    occ = p["changes"][0]["occurrence_id"]
    corpo: dict[str, Any] = {
        "selected_occurrence_ids": [occ],
        "patient_verifications": prime or [verifica(occ)],
    }
    if ritardate is not None:
        corpo["affected_visit_verifications"] = ritardate
    return amb.client.post(
        amb.s(m.az, m.sede, "planning", "proposals", p["id"], "confirm"),
        headers={**m.h, **(key or chiave()), **se(p["digest"])},
        json=corpo,
    )


def stretto(amb: Amb, az: Azienda, **mondo_: Any) -> SimpleNamespace:
    """Un solo mezzo e un solo operatore: visite alle 9:00 e alle 10:15, l'urgenza puo cominciare solo fra le 9:45 e le
    10:00. Per farla, quella delle 10:15 comincia piu tardi."""
    m = mondo(amb, az, **{"operatori": 1, **mondo_})
    altro = paziente(amb, m)
    a, b = fissa(amb, m, "09:00"), fissa(amb, m, "10:15", "12:00")
    return SimpleNamespace(m=m, altro=altro, a=a, b=b, occ=occorrenza(amb, altro, "09:45", "10:00"))


def adesso(amb: Amb, m: SimpleNamespace, quando: datetime) -> None:
    amb.banco.orologio.ora = quando.astimezone(UTC)
    nome = amb.righe(m.az, "SELECT username_normalized FROM account WHERE id = %s", m.d)[0][0]
    m.h = amb.sede(amb.accesso(m.az, nome), m.sede)


def test_ca_urg_001_la_ricerca_ordinaria_non_ritarda_nessuno_quella_urgente_si_e_lo_dice(
    amb: Amb, az: Azienda
) -> None:
    w = stretto(amb, az)
    m = w.m
    foto = conta(amb, az, *SCRITTURE)
    ordinaria = cerca(amb, m, occurrence_id=w.occ).json()
    assert ordinaria["proposals"] == [] and ordinaria["levels"] == []
    r = urgente(amb, m, w.occ)
    assert r.status_code == 200, r.text
    ric = r.json()
    assert ric["kind"] == "urgente" and 1 <= len(ric["proposals"]) <= 3
    assert [x["level"] for x in ric["levels"]] == ["territorio", "sede", "riorganizzazione"]
    assert ric["levels"][0]["outcome"] == "trovati" and ric["levels"][2]["outcome"] == "non_disponibile"
    p = ric["proposals"][0]
    assert (p["kind"], p["search_level"], p["route_in_progress"]) == ("urgente", "territorio", False)
    [i] = p["urgent_impacts"]
    assert i["visit_id"] == w.b.id
    assert istante(i["agreed_start"]) == istante(i["previous_start"]) == istante(alle("10:15"))
    assert 0 < i["delay_minutes"] <= i["max_delay_minutes"] == 30
    # la proposta mostra la visita vicina con l'orario CONCORDATO
    assert [istante(t["start"]) for t in p["changes"][0]["other_stops"]] == [istante(alle("09:00")), istante(alle("10:15"))]  # fmt: skip
    # la rilettura dice le stesse cose, tranne i livelli
    letta = amb.client.get(amb.s(az, m.sede, "planning", "slot-searches", ric["id"]), headers=m.h).json()
    assert letta["kind"] == "urgente" and letta["levels"] == []
    assert letta["proposals"][0] == p
    assert conta(amb, az, *SCRITTURE) == foto  # cercare non cambia nulla


def test_ca_urg_002_confermata_solo_con_la_verifica_di_ogni_visita_ritardata(amb: Amb, az: Azienda) -> None:
    w = stretto(amb, az)
    m, b = w.m, w.b
    p = proposta_ritardante(amb, m, w.occ)
    foto = conta(amb, az, *SCRITTURE)
    prima_della_visita = (ora_db() - timedelta(hours=1)).isoformat()
    for ritardate, codice in (
        (None, "verifica_paziente_mancante"),
        ([sentito(b.id, outcome="rifiutato")], "verifica_paziente_negativa"),
        ([sentito(b.id, outcome="non_raggiunto")], "verifica_paziente_negativa"),
        ([sentito(b.id), sentito(w.a.id)], "selezione_non_valida"),
        ([sentito(b.id), sentito(b.id)], "selezione_non_valida"),
        ([sentito(b.id, declared_at="2030-01-01T10:00:00")], "selezione_non_valida"),
        ([sentito(b.id, declared_at="2020-01-01T10:00:00Z")], "verifica_paziente_fuori_finestra"),
        # sentito prima della conferma della visita: allora l'orario era un altro
        ([sentito(b.id, declared_at=prima_della_visita)], "verifica_paziente_fuori_finestra"),
    ):
        r = conferma(amb, m, p, ritardate)
        assert r.status_code == 422 and r.json()["code"] == codice, (codice, r.text)
    assert conta(amb, az, *SCRITTURE) == foto  # niente a meta

    prima = leggi(amb, m, b)
    k, v, d = chiave(), [sentito(b.id)], [verifica(w.occ)]
    r = conferma(amb, m, p, v, k, d)
    assert r.status_code == 200, r.text
    x = SimpleNamespace(id=r.json()["visits"][0]["visit_id"])
    assert [y["visit_id"] for y in r.json()["visits"]] == [x.id]
    assert tappe(amb, m, x) == [w.a.id, x.id, b.id]
    dopo = leggi(amb, m, b)
    [i] = p["urgent_impacts"]
    # l'orario concordato e l'accordo non cambiano: cambia solo quello previsto
    for campo in ("agreed_start", "duration_s", "agreement_revision_no", "confirmation_state"):
        assert dopo[campo] == prima[campo]
    assert istante(prima["expected_start"]) == istante(prima["agreed_start"])
    assert istante(dopo["expected_start"]) == istante(i["expected_start"])
    assert cause(amb, m, b)[-1] == "ricomposizione"
    assert dopo["feasibility_state"] == "fattibile" and aperti(amb, m) == []
    assert istante(leggi(amb, m, w.a)["expected_start"]) == istante(alle("09:00"))
    [(evento,)] = amb.righe(az, "SELECT before_after_minimal -> 'after' FROM operational_history_event WHERE event_type = 'visita.ritardo_approvato' AND aggregate_id = %s", b.id)  # fmt: skip
    assert evento["ritardo_minuti"] == str(i["delay_minutes"])
    # il ritentativo riceve la stessa risposta e non scrive due volte
    foto = conta(amb, az, *SCRITTURE)
    assert conferma(amb, m, p, v, k, d).json()["visits"] == r.json()["visits"]
    assert conferma(amb, m, p, None, k, d).status_code == 409  # stessa chiave, altro corpo
    assert conta(amb, az, *SCRITTURE) == foto


def test_i_ritardi_si_sommano_e_non_superano_mai_la_soglia(amb: Amb, az: Azienda) -> None:
    w = stretto(amb, az)
    m = w.m
    p = proposta_ritardante(amb, m, w.occ)
    r = conferma(amb, m, p, [sentito(w.b.id)])
    assert r.status_code == 200, r.text
    primo = p["urgent_impacts"][0]["delay_minutes"]
    # una seconda urgenza dopo la prima: il ritardo di `b` si conta sempre dall'orario concordato
    for q in urgente(amb, m, occorrenza(amb, w.altro, "09:45", "11:00")).json()["proposals"]:
        for i in q["urgent_impacts"]:
            assert i["delay_minutes"] <= 30
            if i["visit_id"] == w.b.id:
                assert istante(i["agreed_start"]) == istante(alle("10:15"))
                assert istante(i["previous_start"]) == istante(p["urgent_impacts"][0]["expected_start"])
                assert i["delay_minutes"] > primo


def test_con_una_soglia_piu_bassa_il_ritardo_non_si_propone(amb: Amb, az: Azienda) -> None:
    w = stretto(amb, az)
    m = w.m
    vecchia = proposta_ritardante(amb, m, w.occ)
    assert vecchia["urgent_impacts"][0]["delay_minutes"] > 5
    r = amb.client.put(
        amb.s(az, m.sede, "parameters", "urgent_max_delay_minutes"),
        headers={**m.h, "If-Match": '"0"'},
        json={"value": 5, "confirm_outside_recommended": True},
    )
    assert r.status_code == 200, r.text
    ric = urgente(amb, m, w.occ).json()
    assert ric["proposals"] == [] or not any(p["urgent_impacts"] for p in ric["proposals"])
    assert ric["levels"][0]["outcome"] == "esaurito" and "ritardo_oltre_soglia" in ric["levels"][0]["codes"]
    # la proposta calcolata con la soglia di prima si ricontrolla con quella di adesso
    n = conferma(amb, m, vecchia, [sentito(w.b.id)])
    assert n.status_code == 409 and n.json()["code"] == "proposta_non_valida", n.text
    assert "ritardo_oltre_soglia" in {v["code"] for v in n.json()["violations"]}
    assert leggi(amb, m, w.b)["expected_start"] == leggi(amb, m, w.b)["agreed_start"]


def test_ter_001_e_ter_002_nel_giro_gia_partito_solo_dopo_la_visita_in_corso(amb: Amb, az: Azienda) -> None:
    w = stretto(amb, az)
    m = w.m
    adesso(amb, m, istante(alle("09:10")))
    w.altro.h = m.h
    # finestra dalle 9:00: adesso sono le 9:10 e la squadra e dal primo paziente
    occ = occorrenza(amb, w.altro, "09:00", "10:00")
    assert (
        cerca(amb, m, occurrence_id=occ).json()["proposals"] == []
    )  # la ricerca ordinaria non tocca un giro partito
    ric = urgente(amb, m, occ).json()
    p = next(x for x in ric["proposals"] if x["route_in_progress"])
    assert p["search_level"] == "territorio"
    c = p["changes"][0]
    assert istante(c["proposed_start"]) >= istante(alle("09:30"))
    letta = amb.client.get(amb.s(az, m.sede, "planning", "slot-searches", ric["id"]), headers=m.h).json()
    assert next(x for x in letta["proposals"] if x["id"] == p["id"]) == p
    partenza = leggi(amb, m, w.a)["route_block"]["planned_departure"]
    r = conferma(amb, m, p, [sentito(i["visit_id"]) for i in p["urgent_impacts"]])
    assert r.status_code == 200, r.text
    x = SimpleNamespace(id=r.json()["visits"][0]["visit_id"])
    assert tappe(amb, m, w.a) == [w.a.id, x.id, w.b.id]
    assert (
        leggi(amb, m, w.a)["route_block"]["planned_departure"] == partenza
    )  # quello che e gia successo resta


def test_il_giro_che_parte_fra_la_ricerca_e_la_conferma_si_dice(amb: Amb, az: Azienda) -> None:
    w = stretto(amb, az)
    m = w.m
    partenza = istante(leggi(amb, m, w.a)["route_block"]["planned_departure"])
    adesso(amb, m, partenza - timedelta(minutes=2))
    p = proposta_ritardante(amb, m, w.occ)
    assert p["route_in_progress"] is False
    adesso(amb, m, partenza + timedelta(minutes=3))
    indirizzo = amb.s(az, m.sede, "planning", "proposals", p["id"])
    assert amb.client.get(indirizzo, headers=m.h).json()["route_in_progress"] is True
    k, corpo = chiave(), [sentito(w.b.id)]
    prime = [verifica(w.occ)]
    r = conferma(amb, m, p, corpo, k, prime)
    assert r.status_code == 200 and r.json()["route_in_progress"] is True, r.text
    assert conferma(amb, m, p, corpo, k, prime).json() == r.json()  # anche nella risposta ripetuta


def test_dalla_sede_quando_sul_territorio_non_c_e_nessuno(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    ric = urgente(amb, m, occorrenza(amb, m, "09:00", "10:00")).json()
    p = ric["proposals"][0]
    assert p["search_level"] == "sede" and p["urgent_impacts"] == [] and p["route_in_progress"] is False
    assert [(x["level"], x["outcome"]) for x in ric["levels"]][:2] == [("territorio", "esaurito"), ("sede", "trovati")]  # fmt: skip
    assert conferma(amb, m, p, None).status_code == 200


def test_verifiche_in_piu_su_una_proposta_senza_ritardi_rifiutate(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    a = fissa(amb, m, "09:00")
    p = cerca(amb, m, occurrence_id=occorrenza(amb, m, "11:00", "11:15", "ordinaria")).json()["proposals"][0]
    r = conferma(amb, m, p, [sentito(a.id)])
    assert r.status_code == 422 and r.json()["code"] == "selezione_non_valida"
    assert conferma(amb, m, p, []).status_code == 200


def test_richiesta_ordinaria_e_isolamento(amb: Amb, az: Azienda) -> None:
    m, s2 = mondo(amb, az), mondo(amb, az, sede=az.s2)
    n = mondo(amb, azienda_nuova(amb.owner))
    r = urgente(amb, m, occorrenza(amb, m, "09:00", "10:00", "ordinaria"))
    assert r.status_code == 409 and r.json()["code"] == "richiesta_non_urgente"
    occ = occorrenza(amb, m, "09:00", "10:00")
    for altro in (s2, n):
        assert urgente(amb, altro, occ).status_code == 404
    assert urgente(amb, m, str(uuid.uuid4())).status_code == 404
    assert urgente(amb, m, occ, campo_in_piu=1).status_code == 422
    assert conta(amb, az, "planning_proposal") == [0]


def test_dopo_un_ritardo_le_altre_modifiche_del_giro_funzionano(amb: Amb, az: Azienda) -> None:
    """Il ritardo approvato non diventa un conflitto e non blocca chi modifica o annulla le altre visite del giro."""
    w = stretto(amb, az)
    m = w.m
    r = conferma(amb, m, proposta_ritardante(amb, m, w.occ), [sentito(w.b.id)])
    x = SimpleNamespace(id=r.json()["visits"][0]["visit_id"])
    previsto = leggi(amb, m, w.b)["expected_start"]
    # la prima visita dura cinque minuti di meno
    p = anteprima(amb, m, visit_id=w.a.id, duration_s=1500)
    assert p["feasible"] is True, p
    assert applica(amb, m, p, verificata=True).status_code == 200
    assert leggi(amb, m, w.b)["expected_start"] == previsto
    # annullata l'urgenza, `b` resta all'orario che il paziente ha sentito
    assert annulla_visita(amb, m, x.id, leggi(amb, m, x)["version"]).status_code == 200
    d = leggi(amb, m, w.b)
    assert d["expected_start"] == previsto and istante(d["agreed_start"]) == istante(alle("10:15"))
    assert aperti(amb, m) == [] and d["feasibility_state"] == "fattibile"


def test_il_ritardo_approvato_resta_cambiando_mezzo_o_annullando_l_urgenza(amb: Amb, az: Azienda) -> None:
    """Prima il ritardo spariva in silenzio: la squadra arrivava all'orario vecchio, il paziente aspettava quello nuovo."""
    w = stretto(amb, az, veicoli=2)
    m, b = w.m, w.b
    r = conferma(amb, m, proposta_ritardante(amb, m, w.occ), [sentito(b.id)])
    assert r.status_code == 200, r.text
    x = SimpleNamespace(id=r.json()["visits"][0]["visit_id"])
    previsto = leggi(amb, m, b)["expected_start"]
    for y in (x, w.a):
        assert annulla_visita(amb, m, y.id, leggi(amb, m, y)["version"]).status_code == 200
    assert tappe(amb, m, b) == [b.id]
    # da sola nel giro: nessuna modifica = nessuna differenza
    fermo = anteprima(amb, m, visit_id=b.id)
    assert fermo["changed_fields"] == [], fermo
    mezzi = [str(r[0]) for r in amb.righe(az, "SELECT id FROM vehicle WHERE tenant_id = %s", az.id)]
    p = anteprima(amb, m, visit_id=b.id, vehicle_id=next(v for v in mezzi if v != b.veicolo))
    assert p["feasible"] is True and p["changed_fields"] == ["vehicle"], p
    assert applica(amb, m, p).status_code == 200
    assert istante(p["expected_start"]) == istante(
        previsto
    )  # l'anteprima dice l'ora vera, non solo la concordata
    d = leggi(amb, m, b)
    assert d["expected_start"] == previsto and d["agreed_start"] != previsto
    # un altro orario concordato chiude il ritardo, ma con una telefonata nuova
    p = anteprima(amb, m, visit_id=b.id, start=alle("10:30"))
    assert p["patient_verification_required"] is True and p["expected_start"] is None
    assert applica(amb, m, p, verificata=True).status_code == 200
    d = leggi(amb, m, b)
    assert d["expected_start"] == d["agreed_start"] and istante(d["agreed_start"]) == istante(alle("10:30"))


def test_la_telefonata_deve_venire_dopo_la_proposta_con_quell_orario(amb: Amb, az: Azienda) -> None:
    w = stretto(amb, az)
    m = w.m
    # la visita e stata concordata da tempo: solo la proposta e recente
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("ALTER TABLE appointment_change_verification DISABLE TRIGGER USER")
        c.execute("UPDATE appointment_change_verification SET declared_at = declared_at - interval '1 day'")
        c.execute("ALTER TABLE appointment_change_verification ENABLE TRIGGER USER")
    p = proposta_ritardante(amb, m, w.occ)
    presto = (ora_db() - timedelta(minutes=5)).isoformat()
    r = conferma(amb, m, p, [sentito(w.b.id, declared_at=presto)])
    assert r.status_code == 422 and r.json()["code"] == "verifica_paziente_fuori_finestra", r.text
    assert conferma(amb, m, p, [sentito(w.b.id)]).status_code == 200


def test_parametri_cambiati_dopo_la_partenza_dicono_il_motivo_vero(amb: Amb, az: Azienda) -> None:
    w = stretto(amb, az)
    m = w.m
    adesso(amb, m, istante(alle("09:10")))
    r = amb.client.put(
        amb.s(az, m.sede, "parameters", "vehicle_preparation_minutes"),
        headers={**m.h, "If-Match": '"0"'},
        json={"value": 5},
    )
    assert r.status_code == 200, r.text
    territorio = urgente(amb, m, w.occ).json()["levels"][0]
    assert territorio["outcome"] == "esaurito" and "blocco_incoerente" in territorio["codes"]


def test_int_005_il_riesame_periodico_cerca_un_urgenza_con_gli_stessi_livelli(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = stretto(amb, az)
    m = w.m
    entra(amb, m, VIGILIA)
    stato, esito = riesamina(amb, m, VIGILIA, monkeypatch)
    assert stato == "completato" and esito["proposte"] >= 1
    p = next(x for x in proposte(amb, m, w.occ) if x["kind"] == "urgente")
    p = amb.client.get(amb.s(az, m.sede, "planning", "proposals", p["id"]), headers=m.h).json()
    assert p["search_level"] == "territorio" and [i["visit_id"] for i in p["urgent_impacts"]] == [w.b.id]
    # il riesame propone e basta: nessuna visita si muove finche qualcuno non conferma, con il paziente avvisato
    assert conta(amb, az, "visit") == [2]
    assert conferma(amb, m, p, None).status_code == 422
    assert conferma(amb, m, p, [sentito(w.b.id)]).status_code == 200


def test_il_riesame_di_un_urgenza_dice_che_il_ritardo_sarebbe_troppo(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    w = stretto(amb, az)
    m = w.m
    r = amb.client.put(
        amb.s(az, m.sede, "parameters", "urgent_max_delay_minutes"),
        headers={**m.h, "If-Match": '"0"'},
        json={"value": 5, "confirm_outside_recommended": True},
    )
    assert r.status_code == 200, r.text
    entra(amb, m, VIGILIA)
    assert riesamina(amb, m, VIGILIA, monkeypatch)[0] == "completato"
    motivi = amb.righe(
        az, "SELECT reason_codes FROM occurrence_review_outcome WHERE occurrence_id = %s", w.occ
    )
    assert motivi and "ritardo_oltre_soglia" in motivi[0][0]


def test_il_riesame_di_un_urgenza_ormai_tardi_non_lascia_un_esito_senza_motivo(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    occ = occorrenza(amb, m, "09:00", "09:15")
    tardi = istante(alle("09:14"))
    entra(amb, m, tardi)
    assert riesamina(amb, m, tardi, monkeypatch)[0] == "completato"
    assert amb.righe(az, "SELECT 1 FROM occurrence_review_outcome WHERE occurrence_id = %s", occ) == []
