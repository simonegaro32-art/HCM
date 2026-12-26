"""Effetti sul giro in corso, via API e worker (W-OPS-001, W-OPS-003, W-STA-013, W-SCH-001, W-SCH-002, W-HUB-020; CA-OPS-001-01,
CA-OPS-003-01, CA-STA-013-01, CA-SCH-001-01, CA-SCH-002-01, CA-HUB-020-01; DEC-153, DEC-154, DEC-155; DoR M08 §6). Sessioni reali,
ruolo applicativo, RLS FORCE. Tempi della matrice finta. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import jobs, previsioni, previsioni_job, scenari_servizio
from tests.account_ambiente import Azienda
from tests.parametri_ambiente import Amb
from tests.pian_ambiente import conta
from tests.previsioni_ambiente import IN_CODA, ricalcola
from tests.test_agenda_api import agenda, codice, mia, ok, persona, quando, registra
from tests.test_conflitti_api import aperti, impronta, leggi
from tests.test_giri_api import alle, istante, tappe, tre
from tests.test_modifiche_api import applica as applica_modifica
from tests.test_modifiche_api import attivi, chiedi
from tests.test_ritardi_giro_api import ritardo
from tests.test_scenari_api import fermo
from tests.variazioni_ambiente import amb, annulla_visita, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db


def visita_fatta(amb: Amb, m: SimpleNamespace, p: SimpleNamespace, v: str, *tappe_: tuple[str, str]) -> None:
    """Registra ogni azione alla sua ora."""
    for ora, azione in tappe_:
        quando(amb, m, ora, p)
        ok(registra(amb, p, v, azione))


def previsto(amb: Amb, m: SimpleNamespace, v: SimpleNamespace) -> tuple[str, Any] | None:
    d = leggi(amb, m, v)["delay"]
    return None if d is None else (d["state"], istante(d["expected_start"]))


def test_ca_ops_001_finita_dopo_sposta_le_previsioni_e_finita_prima_non_anticipa(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    prima = impronta(amb, az)
    visita_fatta(amb, m, p, a.id, ("08:58", "arrivo"), ("09:00", "inizio"), ("09:10", "fine"))
    assert {s for s, _ in ricalcola(amb, m, monkeypatch)} == {"completato"}
    # finita prima: chi viene dopo comincia al suo orario, e non c'e niente da dire
    assert previsto(amb, m, b) is None and previsto(amb, m, c) is None
    # la seconda comincia in orario e dura di piu: la terza slitta, dentro la tolleranza
    visita_fatta(amb, m, p, b.id, ("09:45", "arrivo"), ("09:46", "inizio"), ("10:27", "fine"))
    esiti = ricalcola(amb, m, monkeypatch)
    assert [e["da_sistemare"] for _, e in esiti] == [0, 0, 0]
    stato, inizio = previsto(amb, m, c) or ("", istante(alle("00:00")))
    assert stato == "orario_mancato" and istante(alle("10:30")) < inizio <= istante(alle("10:45"))
    d = leggi(amb, m, c)
    assert istante(d["agreed_start"]) == istante(
        alle("10:30")
    )  # concordato e previsto restano separati (CA-SCH-002-01)
    assert [k["visit_id"] for k in aperti(amb, m)] == [c.id]
    assert impronta(amb, az) == prima  # nessuno ha toccato accordi e giri


def test_ca_sch_001_due_stime_diverse_e_l_orario_concordato_non_cambia(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:20", "arrivo"), ("09:21", "inizio"))
    ricalcola(amb, m, monkeypatch)
    prima = previsto(amb, m, b)
    visita_fatta(amb, m, p, a.id, ("10:00", "fine"))
    ricalcola(amb, m, monkeypatch)
    dopo = previsto(amb, m, b)
    assert prima and dopo and prima[1] < dopo[1]
    d = leggi(amb, m, b)
    assert istante(d["agreed_start"]) == istante(alle("09:45")) and d["agreement_revision_no"] == 1


def test_ca_sta_013_oltre_la_tolleranza_una_sola_ricerca_e_niente_di_automatico(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    prima = impronta(amb, az)
    visita_fatta(amb, m, p, a.id, ("09:38", "arrivo"), ("09:40", "inizio"))
    esiti = ricalcola(amb, m, monkeypatch)
    assert [s for s, _ in esiti] == ["completato", "completato"]
    assert esiti[0][1]["da_sistemare"] >= 1 and esiti[0][1]["scenari"] >= 1, esiti
    assert esiti[1][1]["da_sistemare"] == 0  # gia segnalato: non si cerca di nuovo
    r = ok(amb.client.get(amb.s(m.az, m.sede, "planning", "scenario-searches"), headers=m.h))
    [ric] = r["items"]
    assert ric["source"] == "ritardo" and ric["available_scenarios"] >= 1
    assert impronta(amb, az) == prima
    corse = conta(amb, az, "optimization_run")
    visita_fatta(amb, m, p, a.id, ("10:25", "fine"))
    ricalcola(amb, m, monkeypatch)
    assert conta(amb, az, "optimization_run") == corse
    assert len(ok(amb.client.get(amb.s(m.az, m.sede, "planning", "scenario-searches"), headers=m.h))["items"]) == 1  # fmt: skip
    assert {k["visit_id"] for k in aperti(amb, m)} == {b.id, c.id}


def test_i_job_fuori_ordine_o_ripetuti_danno_lo_stesso_risultato(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:00", "arrivo"), ("09:01", "inizio"), ("09:50", "fine"))
    esiti = ricalcola(amb, m, monkeypatch, al_contrario=True)
    assert [e["orari_cambiati"] > 0 for _, e in esiti] == [True, False, False]
    assert (previsto(amb, m, b) or ("",))[0] == "orario_mancato"
    foto = conta(amb, az, "visit_eta", "operational_conflict")
    # un job ripubblicato due volte (consegna almeno una volta) non cambia niente
    amb.righe(m.az, "SELECT 1")
    with come(amb.owner, az.id) as k:
        k.execute("UPDATE tec_job SET stato = 'in_coda', tentativi = 0, esito = NULL WHERE tipo = 'pianificazione.previsioni'")  # fmt: skip
        k.commit()
    assert all(e["orari_cambiati"] == 0 for _, e in ricalcola(amb, m, monkeypatch))
    assert conta(amb, az, "visit_eta", "operational_conflict") == foto


def test_se_il_ricalcolo_non_riesce_la_registrazione_resta(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:00", "arrivo"), ("09:05", "inizio"), ("10:00", "fine"))
    assert len(amb.righe(m.az, IN_CODA)) == 3  # uno per registrazione, nella sua transazione

    async def rotto(*_: Any) -> None:
        raise RuntimeError("dato sintetico")

    with monkeypatch.context() as x:
        x.setattr(previsioni, "aggiorna", rotto)
        x.setattr(jobs, "pubblica", lambda *_, **__: None)
        assert {s for s, _ in ricalcola(amb, m, monkeypatch)} == {"in_coda"}  # si ripetera
    assert leggi(amb, m, a)["execution_state"] == "completata" and previsto(amb, m, b) is None
    with come(amb.owner, az.id) as k:
        k.execute("UPDATE tec_job SET tentativi = 0 WHERE tipo = 'pianificazione.previsioni'")
        k.commit()
    ricalcola(amb, m, monkeypatch)
    assert previsto(amb, m, b) is not None


def test_se_gli_scenari_non_si_trovano_restano_orari_e_segnalazioni(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, _) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:50", "arrivo"))

    async def rotto(*_: Any) -> None:
        raise RuntimeError("dato sintetico")

    monkeypatch.setattr(scenari_servizio.ServizioScenari, "cerca_per_job", rotto)
    [(stato, esito)] = ricalcola(amb, m, monkeypatch)
    assert (stato, esito["scenari_non_cercati"]) == ("completato", 1)
    assert (previsto(amb, m, b) or ("",))[0] == "orario_mancato" and b.id in {k["visit_id"] for k in aperti(amb, m)}  # fmt: skip


def test_il_job_di_un_altra_sede_o_malformato_non_scrive_niente(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, _b, _c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:50", "arrivo"))
    [(evento,)] = amb.righe(m.az, "SELECT id FROM visit_execution_event")
    for chiave in (f"previsioni:{az.s2}:{evento}", f"previsioni:{az.s2}:visita.{a.id}.x", "previsioni:boh"):
        j = uuid.uuid4()
        with come(amb.owner, az.id) as k:
            k.execute("DELETE FROM tec_job WHERE tipo = 'pianificazione.previsioni'")
            k.execute(
                "INSERT INTO tec_job (id, tenant_id, tipo, priorita, chiave_dedup, parametri, max_tentativi, tenant_access_revision) "
                "VALUES (%s, %s, 'pianificazione.previsioni', 2, %s, '{}', 1, (SELECT access_revision FROM tenant WHERE id = %s))",
                (j, az.id, chiave, az.id),
            )
            k.commit()
        [(stato, _)] = ricalcola(amb, m, monkeypatch)
        assert (stato != "completato" or "visita." in chiave) and conta(amb, az, "visit_eta") == [0]


def test_il_job_nasce_con_la_registrazione_e_senza_broker_non_fallisce(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, _b, _c) = tre(amb, az)
    quando(amb, m, "09:00", p := persona(amb, m, a.ops[0]))
    ok(registra(amb, p, a.id, "arrivo"))
    [(evento,)] = amb.righe(m.az, "SELECT id FROM visit_execution_event")
    assert amb.righe(m.az, IN_CODA) == [(evento,)]

    def senza_broker(*_: Any) -> None:
        raise ConnectionError("broker spento")

    monkeypatch.setattr(jobs, "pubblica", senza_broker)
    previsioni_job.pubblica(az.id, evento)  # solo un avviso nel log


def test_due_ricalcoli_insieme_danno_lo_stesso_risultato_e_una_sola_ricerca(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, _c) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:40", "arrivo"), ("09:41", "inizio"))
    ora = amb.banco.orologio.ora
    monkeypatch.setattr(previsioni_job, "_ora", lambda: ora)
    monkeypatch.setattr(jobs, "pubblica", lambda *_, **__: None)
    jobs.configura_worker(amb.banco.app)
    ids = [str(r[0]) for r in amb.righe(m.az, IN_CODA)]
    with ThreadPoolExecutor(2) as pool:
        stati = set(pool.map(lambda j: jobs._esegui(str(m.az.id), j), ids))
    assert stati <= {"completato", "in_coda"}
    ricalcola(amb, m, monkeypatch)
    assert (previsto(amb, m, b) or ("",))[0] == "orario_mancato" and amb.righe(m.az, IN_CODA) == []
    assert len(ok(amb.client.get(amb.s(m.az, m.sede, "planning", "scenario-searches"), headers=m.h))["items"]) == 1  # fmt: skip


def test_dec_154_annullata_in_ritardo_non_prende_il_tempo_del_giro_dopo(amb: Amb, az: Azienda) -> None:
    from tests.pian_ambiente import mondo
    from tests.test_giri_api import fissa, paziente

    m = mondo(amb, az)
    v = fissa(amb, m, "09:00")
    dopo = fissa(amb, paziente(amb, m), "14:00", "16:00")
    secondo = leggi(amb, m, dopo)["route_block"]
    assert tappe(amb, m, dopo) == [dopo.id]  # due uscite distinte
    quando(amb, m, "08:58", persona(amb, m, v.ops[0]))
    ok(ritardo(amb, m, v.id, "13:55", "14:25"))
    quando(amb, m, "13:30")
    r = annulla_visita(amb, m, v.id, versione=leggi(amb, m, v)["version"])
    assert r.status_code == 200, r.text
    for tabella in ("operator_commitment", "vehicle_commitment"):
        righe = amb.righe(m.az, f"SELECT lower(occupied_range), upper(occupied_range) FROM {tabella} WHERE active ORDER BY 1")  # noqa: S608  # fmt: skip
        assert len(righe) == 2 and righe[0][1] == righe[1][0] == istante(secondo["planned_departure"])
    assert leggi(amb, m, dopo)["route_block"] == secondo


def test_il_rientro_vero_conta_anche_se_le_ultime_sono_disdette_al_telefono(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:00", "arrivo"), ("09:05", "inizio"))
    for v in (b, c):
        ok(registra(amb, p, v.id, "non_eseguita", reason="paziente_rifiuta"))
    ricalcola(amb, m, monkeypatch)
    ok(ritardo(amb, m, a.id, "09:05", "12:00", expected_start=None))
    quando(amb, m, "11:30")  # il giro doveva essere gia rientrato, ma la squadra e ancora dalla prima
    r = fermo(amb, m, a.veicolo, immobilized=True)
    assert r.status_code == 422, r.text
    assert r.json()["field_errors"][0]["code"] == "rientro_squadra_non_valido"


def test_dec_154_si_annulla_la_prossima_visita_e_la_squadra_resta_occupata(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:00", "arrivo"))
    partenza = leggi(amb, m, a)["route_block"]["planned_departure"]
    assert not leggi(amb, m, a)["changeable"] and leggi(amb, m, b)["changeable"]
    r = annulla_visita(amb, m, b.id, versione=leggi(amb, m, b)["version"])
    assert r.status_code == 200, r.text
    giro = leggi(amb, m, a)["route_block"]
    assert giro["planned_departure"] == partenza and tappe(amb, m, a) == [a.id, c.id]
    assert attivi(amb, m) == ([p.op], [a.veicolo])
    # la cominciata no, e nemmeno quella con l'ora passata
    assert (
        codice(annulla_visita(amb, m, a.id, versione=leggi(amb, m, a)["version"]))
        == "visita_non_modificabile"
    )
    # chi e sul posto continua, e l'agenda mostra il giro rimasto
    ok(registra(amb, p, a.id, "inizio"))
    assert {v["id"] for v in ok(agenda(amb, p))["items"]} == {a.id, c.id}


def test_dec_154_annullata_l_unica_visita_mentre_la_squadra_e_in_strada(amb: Amb, az: Azienda) -> None:
    from tests.pian_ambiente import mondo
    from tests.test_giri_api import fissa

    m = mondo(amb, az)
    v = fissa(amb, m, "09:00")
    quando(amb, m, "08:58", persona(amb, m, v.ops[0]))
    r = annulla_visita(amb, m, v.id)
    assert r.status_code == 200, r.text
    # in sede non ci sono ancora: la squadra e il mezzo restano occupati fino al rientro vero
    assert attivi(amb, m) == ([v.ops[0]], [v.veicolo])
    [(fine,)] = amb.righe(m.az, "SELECT upper(occupied_range) FROM vehicle_commitment WHERE active")
    assert istante(alle("08:58")) < fine < istante(alle("09:30"))


def test_dec_154_si_sposta_l_ultima_visita_di_un_giro_partito(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:00", "arrivo"))
    partenza = leggi(amb, m, a)["route_block"]["planned_departure"]
    x = ok(chiedi(amb, m, visit_id=c.id, start=alle("11:00")))
    assert x["feasible"], x
    r = applica_modifica(amb, m, x, verificata=True)
    assert r.status_code == 200, r.text
    d = leggi(amb, m, c)
    assert istante(d["agreed_start"]) == istante(alle("11:00"))
    assert d["route_block"]["planned_departure"] == partenza and tappe(amb, m, a) == [a.id, b.id, c.id]
    # un orario che la squadra non puo raggiungere da dove si trova no
    x = ok(chiedi(amb, m, visit_id=b.id, start=alle("09:05")))
    assert not x["feasible"], x
    assert codice(chiedi(amb, m, visit_id=a.id, start=alle("12:00"))) == "visita_non_modificabile"


def test_ca_hub_020_a_visita_cominciata_solo_la_fine_prevista(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, _b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    # non cominciata: senza l'inizio non si capisce da quando
    quando(amb, m, "08:55", p)
    r = ritardo(amb, m, a.id, "09:00", "10:00", expected_start=None)
    assert codice(r, 422) == "istante_non_valido"
    visita_fatta(amb, m, p, a.id, ("09:00", "arrivo"), ("09:04", "inizio"))
    ricalcola(amb, m, monkeypatch)
    x = ok(ritardo(amb, m, a.id, "09:00", "10:00", expected_start=None))
    [prima, seconda, _] = x["visits"]
    assert (istante(prima["expected_start"]), istante(prima["expected_end"])) == (istante(alle("09:04")), istante(alle("10:00")))  # fmt: skip
    assert seconda["state"] == "orario_mancato"
    # finira prima del previsto: si puo dire, e chi viene dopo torna al suo orario
    x = ok(ritardo(amb, m, a.id, "09:00", "09:20", expected_start=None))
    assert [v["state"] for v in x["visits"]][1:] == ["assorbito", "assorbito"]
    # persone, mezzo e ora d'inizio no
    assert codice(chiedi(amb, m, visit_id=a.id, start=alle("09:30"))) == "visita_non_modificabile"
    # la stima vale finche la visita non si chiude: poi contano gli orari veri
    visita_fatta(amb, m, p, a.id, ("09:12", "fine"))
    ricalcola(amb, m, monkeypatch)
    assert leggi(amb, m, a)["delay"] is None


def test_gli_orari_ricalcolati_da_soli_non_dicono_modificata_quelli_dell_ufficio_si(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "08:30", p)
    ok(agenda(amb, p))  # l'operatore ha ricevuto tutto
    visita_fatta(amb, m, p, a.id, ("09:30", "arrivo"), ("09:31", "inizio"))
    ricalcola(amb, m, monkeypatch)
    x = mia(amb, p, b.id)
    assert x["delay"]["state"] == "orario_mancato" and x["modified"] is False
    ok(ritardo(amb, m, b.id, "10:20", "10:50"))
    assert mia(amb, p, b.id)["modified"] is True
    r = amb.client.post(f"/api/v1/me/visits/{b.id}/detail-opened", headers=p.h, json={"revision": mia(amb, p, b.id)["revision"]})  # fmt: skip
    assert r.status_code in (200, 204), r.text
    # il giro si riscrive perche ne esce un'altra: per chi va da questa non e cambiato niente
    assert annulla_visita(amb, m, c.id, versione=leggi(amb, m, c)["version"]).status_code == 200
    assert mia(amb, p, b.id)["modified"] is False


def test_il_consiglio_di_rientrare_arriva_a_hub_e_app(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:00", "arrivo"), ("09:01", "inizio"), ("09:30", "fine"))
    x = ok(chiedi(amb, m, visit_id=c.id, start=alle("11:45")))
    assert x["feasible"], x["violations"]
    assert applica_modifica(amb, m, x, verificata=True).status_code == 200
    ok(registra(amb, p, b.id, "non_eseguita", reason="paziente_rifiuta"))
    ricalcola(amb, m, monkeypatch)
    for d in (leggi(amb, m, c)["delay"], mia(amb, p, c.id)["delay"]):
        assert d["return_to_site_possible"] is True and d["state"] == "assorbito"
        assert istante(d["expected_start"]) == istante(alle("11:45"))


def test_una_visita_conclusa_chiude_i_suoi_conflitti(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, _b, _c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    ok(ritardo(amb, m, a.id, "09:20", "09:50"))
    assert a.id in {k["visit_id"] for k in aperti(amb, m)}
    visita_fatta(amb, m, p, a.id, ("09:20", "arrivo"), ("09:21", "inizio"), ("09:40", "fine"))
    ricalcola(amb, m, monkeypatch)
    assert a.id not in {k["visit_id"] for k in aperti(amb, m)}


def test_dec_153_p5_parlare_di_una_visita_non_cancella_cio_che_si_e_detto_di_un_altra(
    amb: Amb, az: Azienda
) -> None:
    m, (a, _b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "08:55", p)
    ok(ritardo(amb, m, c.id, "11:00", "11:30"))
    ok(ritardo(amb, m, a.id, "09:05", "09:35"))
    assert (previsto(amb, m, c) or ("", None))[1] == istante(alle("11:00"))
    # e la sua segnalazione resta la sua
    [(di,)] = amb.righe(m.az, "SELECT p.visit_id FROM visit_eta e JOIN visit_delay_report p ON p.id = e.report_id WHERE e.visit_id = %s", c.id)  # fmt: skip
    assert str(di) == c.id
    ok(ritardo(amb, m, c.id, "10:30", "11:00"))
    assert (previsto(amb, m, c) or ("", None))[1] == istante(alle("10:30"))


def test_ripetere_l_invio_dopo_che_la_squadra_ha_cominciato_non_e_un_errore(amb: Amb, az: Azienda) -> None:
    m, (a, _b, _c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "08:55", p)
    chiave = str(uuid.uuid4())
    ok(ritardo(amb, m, a.id, "09:10", "09:40", client_event_id=chiave))
    visita_fatta(amb, m, p, a.id, ("09:08", "arrivo"), ("09:09", "inizio"))
    assert ok(ritardo(amb, m, a.id, "09:10", "09:40", client_event_id=chiave))["changed"] is False
    assert codice(ritardo(amb, m, a.id, "09:10", "09:50", client_event_id=chiave)) == "evento_duplicato"


def test_dec_154_annullata_una_visita_in_ritardo_la_squadra_non_e_libera_al_rientro_di_prima(
    amb: Amb, az: Azienda
) -> None:
    from tests.pian_ambiente import mondo
    from tests.test_giri_api import fissa

    m = mondo(amb, az)
    v = fissa(amb, m, "09:00")
    prima = istante(leggi(amb, m, v)["route_block"]["planned_return"])
    quando(amb, m, "08:58", persona(amb, m, v.ops[0]))
    ok(ritardo(amb, m, v.id, "11:00", "11:30"))
    quando(amb, m, "10:55")
    r = annulla_visita(amb, m, v.id, versione=leggi(amb, m, v)["version"])
    assert r.status_code == 200, r.text
    [(fine,)] = amb.righe(m.az, "SELECT upper(occupied_range) FROM vehicle_commitment WHERE active")
    assert fine > max(prima, istante(alle("10:55")))


def test_arrivo_e_annullamento_insieme_vince_uno_solo(amb: Amb, az: Azienda) -> None:
    m, (_a, b, _c) = tre(amb, az)
    p = persona(amb, m, b.ops[0])
    quando(amb, m, "08:55", p)
    versione = leggi(amb, m, b)["version"]
    with ThreadPoolExecutor(2) as pool:
        x = pool.submit(registra, amb, p, b.id, "arrivo")
        y = pool.submit(annulla_visita, amb, m, b.id, versione=versione)
        stati = (x.result().status_code, y.result().status_code)
    d = leggi(amb, m, b)
    assert sum(s == 200 for s in stati) == 1, (stati, d)
    assert (d["execution_state"], d["confirmation_state"]) == (
        ("arrivata", "confermata") if stati[0] == 200 else ("non_applicabile", "annullata")
    )


def test_se_la_soglia_la_scrive_un_annullamento_gli_scenari_si_cercano_lo_stesso(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, c) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:40", "arrivo"), ("09:41", "inizio"))
    # prima che il ricalcolo parta l'ufficio annulla l'ultima: gli orari nuovi li scrive l'annullamento
    r = annulla_visita(amb, m, c.id, versione=leggi(amb, m, c)["version"])
    assert r.status_code == 200, r.text
    assert (previsto(amb, m, b) or ("",))[0] == "orario_mancato"
    esiti = ricalcola(amb, m, monkeypatch)
    assert len(esiti) == 3 and [s for s, _ in esiti] == ["completato"] * 3
    assert sum(e["scenari"] > 0 for _, e in esiti) == 1, esiti
    [ric] = ok(amb.client.get(amb.s(m.az, m.sede, "planning", "scenario-searches"), headers=m.h))["items"]
    assert ric["source"] == "ritardo"


def test_una_visita_disdetta_al_telefono_non_tiene_occupata_la_squadra(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:00", "arrivo"), ("09:01", "inizio"), ("10:20", "fine"))
    ricalcola(amb, m, monkeypatch)
    eta = "SELECT expected_start, state FROM visit_eta WHERE visit_id = %s"
    [(prima, _)] = amb.righe(m.az, eta, c.id)
    assert prima > istante(alle("10:30"))
    visita_fatta(amb, m, p, b.id, ("10:25", "arrivo"))
    ok(registra(amb, p, c.id, "non_eseguita", reason="paziente_rifiuta"))
    ricalcola(amb, m, monkeypatch)
    assert amb.righe(m.az, eta, c.id) == [(istante(alle("10:30")), "assorbito")]


def _fino(amb: Amb, m: SimpleNamespace) -> Any:
    [(fine,)] = amb.righe(m.az, "SELECT upper(occupied_range) FROM vehicle_commitment WHERE active")
    return fine


@pytest.mark.parametrize("restano", [True, False], ids=["resta una visita", "non resta niente"])
def test_dec_154_si_annulla_anche_col_mezzo_fermo_e_la_squadra_in_strada(
    amb: Amb, az: Azienda, restano: bool
) -> None:
    from tests.pian_ambiente import mondo
    from tests.test_giri_api import fissa, paziente

    m = mondo(amb, az)
    v = fissa(amb, m, "09:00")
    altra = fissa(amb, paziente(amb, m), "09:45", "12:00") if restano else None
    quando(amb, m, "08:55", persona(amb, m, v.ops[0]))
    ok(ritardo(amb, m, v.id, "11:00", "11:30"))
    quando(amb, m, "10:30")
    r = fermo(amb, m, v.veicolo)
    assert r.status_code in (200, 201), r.text
    # l'impegno si allunga fino al rientro vero, su un mezzo che nel frattempo si e fermato
    prima = _fino(amb, m)
    r = annulla_visita(amb, m, v.id, versione=leggi(amb, m, v)["version"])
    assert r.status_code == 200, r.text
    assert _fino(amb, m) > prima
    if altra is not None:
        assert leggi(amb, m, altra)["feasibility_state"] != "fattibile"


def test_dec_154_due_annullamenti_di_fila_la_squadra_resta_occupata(amb: Amb, az: Azienda) -> None:
    m, (a, b, c) = tre(amb, az)
    quando(amb, m, "08:58", persona(amb, m, a.ops[0]))
    partenza = leggi(amb, m, a)["route_block"]["planned_departure"]
    fuori = "SELECT max(out_until), max(next_from) FROM route_block"
    r = annulla_visita(amb, m, a.id, versione=leggi(amb, m, a)["version"])
    assert r.status_code == 200, r.text
    [(prima, dal)] = amb.righe(m.az, fuori)
    assert istante(alle("09:00")) < prima and istante(alle("09:00")) < dal
    for v in (b, c):
        assert leggi(amb, m, v)["route_block"]["planned_departure"] == partenza
        r = annulla_visita(amb, m, v.id, versione=leggi(amb, m, v)["version"])
        assert r.status_code == 200, r.text
        assert _fino(amb, m) >= prima
    assert attivi(amb, m) == ([a.ops[0]], [a.veicolo])


def test_dec_153_l_ufficio_conferma_l_orario_gia_calcolato(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    visita_fatta(amb, m, p, a.id, ("09:20", "arrivo"), ("09:21", "inizio"))
    ricalcola(amb, m, monkeypatch)
    d = leggi(amb, m, b)["delay"]
    detto = {"expected_start": d["expected_start"], "expected_end": d["expected_end"]}
    x = ok(ritardo(amb, m, b.id, "09:45", "10:15", **detto))
    assert x["changed"] is True
    legame = "SELECT p.visit_id::text FROM visit_eta e JOIN visit_delay_report p ON p.id = e.report_id WHERE e.visit_id = %s"
    assert amb.righe(m.az, legame, b.id) == [(b.id,)]
    # ripeterlo no
    assert ok(ritardo(amb, m, b.id, "09:45", "10:15", **detto))["changed"] is False
    # la squadra finisce prima: vale ancora cio che ha detto l'ufficio
    visita_fatta(amb, m, p, a.id, ("09:30", "fine"))
    ricalcola(amb, m, monkeypatch)
    assert leggi(amb, m, b)["delay"]["expected_start"] == d["expected_start"]


def test_un_lavoro_per_ogni_giro_da_rifare(monkeypatch: pytest.MonkeyPatch) -> None:
    import asyncio

    x, y = uuid.uuid4(), uuid.uuid4()
    accodati: list[str] = []

    async def aggiorna(*_: Any) -> previsioni.Aggiornati:
        return previsioni.Aggiornati(non_calcolati=1, da_sistemare=[y], per_job=[x, y])

    async def accoda(_c: Any, _t: Any, _s: Any, _l: Any, soggetto: str) -> None:
        accodati.append(soggetto.split(".")[1])

    monkeypatch.setattr(previsioni, "aggiorna", aggiorna)
    monkeypatch.setattr(previsioni, "accoda", accoda)
    niente: Any = None
    asyncio.run(previsioni.aggiorna_e_accoda(niente, x, x, [x, y], istante(alle("09:00")), x))
    assert accodati == [str(x), str(y)]
