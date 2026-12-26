"""Visita passata ad altri mentre chi l'aveva e senza rete, e consegna ai telefoni, via API (W-OPS-008, W-COM-001, W-COM-002;
CA-OPS-008-01, CA-COM-001-01, CA-COM-002-01; CON-02; DEC-159, DEC-160; DoR M08 §7). Sessioni reali, ruolo applicativo, RLS FORCE,
orologio finto del server. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import rivalutazione
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, O
from tests.pian_ambiente import GIORNO, conta, mondo
from tests.test_agenda_api import agenda, codice, mia, ok, persona, quando, registra
from tests.test_conflitti_api import leggi
from tests.test_giri_api import alle, fissa, istante
from tests.test_modifiche_api import altro_operatore, anteprima, applica, posti
from tests.test_scenari_api import applica as applica_scenario
from tests.test_scenari_api import assente, scenari
from tests.test_sincronizzazione_api import controlla, fatto, guarda, invia, rientra, telefono
from tests.test_urgenze_api import adesso
from tests.variazioni_ambiente import amb, annulla_visita, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db


def salva(amb: Amb, p: SimpleNamespace, noto: str | None = None, giorno: str = GIORNO) -> dict[str, Any]:
    """L'agenda che il telefono conserva; `noto`: l'ultima che ha conservato."""
    params = {"from": giorno, "to": giorno, "keep": "true", **({"known_as_of": noto} if noto else {})}
    return ok(amb.client.get("/api/v1/me/agenda", headers=p.h, params=params))


def passa(amb: Amb, g: SimpleNamespace, a: str | None = None, v: Any = None) -> None:
    """L'ufficio passa la visita a un altro operatore."""
    v = v or g.v
    x = anteprima(amb, g.m, visit_id=v.id, assignments=posti(v.cambio, a or g.due.op))
    r = applica(amb, g.m, x)
    assert r.status_code == 200, r.text


def verifica(amb: Amb, g: SimpleNamespace, i: str, h: Any = None, **corpo: Any) -> Any:
    return amb.client.post(
        amb.s(g.az, g.m.sede, "planning", "assignment-notices", i, "verify-communication"),
        headers=h or g.m.h, json=corpo or {"channel": "telefono"},
    )  # fmt: skip


def quadro(amb: Amb, g: SimpleNamespace) -> list[dict[str, Any]]:
    return list(ok(amb.client.get(amb.s(g.az, g.m.sede, "dashboard"), headers=g.m.h))["to_inform"])


@pytest.fixture
def g(amb: Amb, az: Azienda) -> SimpleNamespace:
    """Una visita alle 9:00 di `uno`; alle 7:00 il suo telefono ha il titolo e ha salvato l'agenda, poi resta senza rete."""
    m = mondo(amb, az, veicoli=2, operatori=2)
    v = fissa(amb, m, "09:00")
    uno, due = persona(amb, m, v.ops[0]), persona(amb, m, altro_operatore(m, v))
    rientra(amb, m, "07:00", uno, due)
    salvata = salva(amb, uno)
    assert [x["id"] for x in salvata["items"]] == [v.id]
    guarda(amb, uno, v)
    return SimpleNamespace(m=m, az=az, v=v, uno=uno, due=due, noto=salvata["as_of"])


# --- blocco e verifica -------------------------------------------------------------------------------------------------


def test_ca_com_002_la_squadra_nuova_aspetta_la_verifica_dell_ufficio(
    amb: Amb, app_dsn: str, g: SimpleNamespace
) -> None:
    quando(amb, g.m, "08:00", g.due)
    passa(amb, g)
    x = leggi(amb, g.m, g.v)
    assert (x["assignment_execution_state"], x["delivery_state"]) == (
        "in_attesa_comunicazione",
        "aggiornamento_non_consegnato",
    )
    [h] = x["handovers"]
    assert (h["operator_id"], h["cause"], h["blocking"], h["state"], h["informed_at"]) == (
        g.uno.op,
        "riassegnata",
        True,
        "aperto",
        None,
    )
    [q] = quadro(amb, g)
    assert (q["notice_id"], q["visit_id"], q["blocking"]) == (h["id"], g.v.id, True)
    # il nuovo la vede subito, ma non la puo cominciare: nemmeno dire che non si fa
    quando(amb, g.m, "08:50", g.due)
    [voce] = ok(agenda(amb, g.due))["items"]
    assert voce["assignment_execution_state"] == "in_attesa_comunicazione"
    assert mia(amb, g.due, g.v.id)["actions"] == []
    assert codice(registra(amb, g.due, g.v.id, "arrivo")) == "assegnazione_non_eseguibile"
    assert (
        codice(registra(amb, g.due, g.v.id, "non_eseguita", reason="paziente_assente"))
        == "assegnazione_non_eseguibile"
    )
    # e nemmeno il database lo permette, da solo
    d = leggi(amb, g.m, g.v)
    [(rev, conto)] = amb.righe(g.az, "SELECT v.current_schedule_revision_id, a.id FROM visit v, account a WHERE v.id = %s AND a.operator_id = %s", g.v.id, g.due.op)  # fmt: skip
    with come(app_dsn, g.az.id) as c, pytest.raises(Exception, match="non risulta ancora avvisato"):
        c.execute(
            "INSERT INTO visit_execution_event (tenant_id, site_id, visit_id, visit_schedule_revision_id, actor_account_id, operator_id, "
            "event_type, occurred_at, received_at, client_event_id) VALUES (%s, %s, %s, %s, %s, %s, 'arrivo', %s, %s, %s)",
            (g.az.id, g.m.sede, g.v.id, rev, conto, g.due.op, alle("08:55"), alle("08:55"), uuid.uuid4()),
        )
    assert d["version"] == leggi(amb, g.m, g.v)["version"]

    letto = ok(
        amb.client.get(amb.s(g.az, g.m.sede, "planning", "assignment-notices", h["id"]), headers=g.m.h)
    )
    assert ([o["id"] for o in letto["previous"]], [o["id"] for o in letto["current"]]) == (
        [g.uno.op],
        [g.due.op],
    )
    assert letto["assignment_execution_state"] == "in_attesa_comunicazione"
    r = ok(verifica(amb, g, h["id"]))
    assert (r["assignment_execution_state"], r["feasibility_state"]) == ("eseguibile", "fattibile")
    assert (r["handover"]["state"], r["handover"]["channel"]) == ("comunicato", "telefono") and r["handover"][
        "verified_by_name"
    ]
    assert quadro(amb, g) == []
    assert "arrivo" in mia(amb, g.due, g.v.id)["actions"]
    ok(registra(amb, g.due, g.v.id, "arrivo"))
    # ripetuta: nessuna seconda verifica
    prima = conta(amb, g.az, "operational_history_event")
    ok(verifica(amb, g, h["id"], channel="di_persona"))
    assert conta(amb, g.az, "operational_history_event") == prima
    tipi = [r[0] for r in amb.righe(g.az, "SELECT event_type FROM operational_history_event WHERE aggregate_id = %s ORDER BY occurred_at", g.v.id)]  # fmt: skip
    assert "visita.in_attesa_comunicazione" in tipi and tipi.count("visita.comunicazione_verificata") == 1


def test_il_telefono_in_rete_conferma_da_solo_entro_cinque_minuti(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:00", g.due)
    passa(amb, g)
    rientra(amb, g.m, "08:02", g.uno)
    s = salva(amb, g.uno, g.noto)  # la riceve, ma non ha ancora detto di averla salvata
    assert s["items"] == []
    assert leggi(amb, g.m, g.v)["assignment_execution_state"] == "in_attesa_comunicazione"
    adesso_piu(amb, g, "08:03")
    salva(amb, g.uno, s["as_of"])
    x = leggi(amb, g.m, g.v)
    assert (x["assignment_execution_state"], x["handovers"][0]["state"]) == ("eseguibile", "consegnato")
    assert codice(verifica(amb, g, x["handovers"][0]["id"])) == "passaggio_gia_chiuso"
    assert quadro(amb, g) == []


def adesso_piu(amb: Amb, g: SimpleNamespace, ora: str) -> None:
    adesso(amb, g.m, istante(alle(ora)))


def test_conferma_arrivata_tardi_si_vede_ma_non_sblocca(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:00", g.due)
    passa(amb, g)
    rientra(amb, g.m, "08:20", g.uno)
    s = salva(amb, g.uno, g.noto)
    adesso_piu(amb, g, "08:21")
    salva(amb, g.uno, s["as_of"])
    x = leggi(amb, g.m, g.v)
    [h] = x["handovers"]
    assert (h["state"], x["assignment_execution_state"]) == ("aperto", "in_attesa_comunicazione")
    assert h["informed_at"] is not None and [q["notice_id"] for q in quadro(amb, g)] == [h["id"]]
    ok(verifica(amb, g, h["id"]))
    assert leggi(amb, g.m, g.v)["assignment_execution_state"] == "eseguibile"


def test_con_due_telefoni_uno_solo_non_basta(amb: Amb, g: SimpleNamespace) -> None:
    primo = g.uno.istanza
    nome = amb.righe(g.az, "SELECT username_normalized FROM account WHERE id = %s", g.uno.id)[0][0]
    g.uno.h = amb.accesso(g.az, nome)
    telefono(amb, g.uno, uuid.uuid4())  # un secondo telefono, alla stessa ora
    assert g.uno.istanza != primo
    s = salva(amb, g.uno)
    quando(amb, g.m, "08:00", g.due)
    passa(amb, g)
    rientra(amb, g.m, "08:01", g.uno)
    s = salva(amb, g.uno, s["as_of"])
    adesso_piu(amb, g, "08:02")
    salva(amb, g.uno, s["as_of"])
    x = leggi(amb, g.m, g.v)
    assert x["assignment_execution_state"] == "in_attesa_comunicazione" and x["handovers"][0]["informed_at"]


def test_chi_non_poteva_lavorare_senza_rete_non_blocca(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=2)
    v = fissa(amb, m, "09:00")
    uno, due = persona(amb, m, v.ops[0]), persona(amb, m, altro_operatore(m, v))
    g = SimpleNamespace(m=m, az=az, v=v, uno=uno, due=due)
    quando(amb, m, "07:00", uno, due)
    salva(amb, uno)  # nessun titolo: senza rete l'app non registra
    passa(amb, g)
    x = leggi(amb, m, v)
    assert (x["assignment_execution_state"], x["handovers"][0]["blocking"]) == ("eseguibile", False)
    assert x["delivery_state"] == "aggiornamento_non_consegnato" and not quadro(amb, g)[0]["blocking"]
    # torna a lui, che non ne sapeva niente: nessuno da avvisare. Il collega non l'aveva mai ricevuta.
    passa(amb, g, uno.op)
    x = leggi(amb, m, v)
    assert x["handovers"] == [] and x["delivery_state"] == "non_consegnata"


def test_chi_non_l_aveva_mai_ricevuta_non_conta(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=2)
    v = fissa(amb, m, "09:00")
    uno, due = persona(amb, m, v.ops[0]), persona(amb, m, altro_operatore(m, v))
    rientra(amb, m, "07:00", uno, due)
    g = SimpleNamespace(m=m, az=az, v=v, uno=uno, due=due)
    passa(amb, g)
    x = leggi(amb, m, v)
    assert (x["handovers"], x["assignment_execution_state"], x["delivery_state"]) == (
        [],
        "eseguibile",
        "non_consegnata",
    )


def test_piu_passaggi_di_fila_il_primo_blocca_ancora(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=3)
    v = fissa(amb, m, "09:00")
    altri = [str(o) for o in m.ops if str(o) not in v.ops]
    uno, due, tre = (persona(amb, m, o) for o in (v.ops[0], *altri))
    rientra(amb, m, "07:00", uno, due, tre)
    salva(amb, uno)
    g = SimpleNamespace(m=m, az=az, v=v, uno=uno, due=due)
    quando(amb, m, "08:00", due, tre)
    passa(amb, g)
    passa(amb, g, tre.op)
    x = leggi(amb, m, v)
    assert [(h["operator_id"], h["blocking"]) for h in x["handovers"]] == [(uno.op, True)]
    assert x["assignment_execution_state"] == "in_attesa_comunicazione"
    passa(amb, g, uno.op)  # torna al primo: non c'e piu niente da dirgli
    assert leggi(amb, m, v)["assignment_execution_state"] == "eseguibile"


def test_dopo_la_verifica_si_rivaluta_e_se_non_e_fattibile_resta_ferma(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:00", g.due)
    passa(amb, g)
    [h] = leggi(amb, g.m, g.v)["handovers"]
    corpo = {"reason_code": "assenza_imprevista"}
    r = amb.client.post(
        amb.s(g.az, g.m.sede, "operators", g.due.op, "unavailability"), headers=g.m.h, json=corpo
    )
    assert r.status_code in (200, 201), r.text
    x = ok(verifica(amb, g, h["id"]))
    assert (x["handover"]["state"], x["assignment_execution_state"]) == ("comunicato", "non_fattibile")
    quando(amb, g.m, "08:20", g.due)
    assert codice(registra(amb, g.due, g.v.id, "arrivo")) == "assegnazione_non_eseguibile"
    fine = amb.client.post(
        amb.s(g.az, g.m.sede, "operators", g.due.op, "unavailability", r.json()["id"], "end"),
        headers=g.m.h,
        json={},
    )
    assert fine.status_code == 200, fine.text
    assert leggi(amb, g.m, g.v)["assignment_execution_state"] == "eseguibile"
    quando(amb, g.m, "08:56", g.due)
    ok(registra(amb, g.due, g.v.id, "arrivo"))


def test_ca_ops_008_se_l_aveva_gia_cominciata_la_verifica_si_ferma(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:30", g.due)
    passa(amb, g)
    [h] = leggi(amb, g.m, g.v)["handovers"]
    rientra(amb, g.m, "09:20", g.uno)
    assert (
        invia(amb, g.uno, fatto(g.uno, g.v.id, "arrivo", "09:01"), fatto(g.uno, g.v.id, "inizio", "09:03"))
        == [("conflict", "non_assegnata")] * 2
    )
    assert codice(verifica(amb, g, h["id"])) == "registrazione_da_controllare"
    elenco = ok(amb.client.get(amb.s(g.az, g.m.sede, "sync-conflicts"), headers=g.m.h))["items"]
    for k in elenco:
        ok(controlla(amb, g, k["id"], "valida"))
    assert codice(verifica(amb, g, h["id"])) == "registrazione_da_controllare"  # l'ha fatta lui
    assert leggi(amb, g.m, g.v)["previous_registration"] == "valida"
    assert leggi(amb, g.m, g.v)["assignment_execution_state"] == "in_attesa_comunicazione"


def test_registrazioni_non_valide_non_fermano_la_verifica(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:30", g.due)
    passa(amb, g)
    [h] = leggi(amb, g.m, g.v)["handovers"]
    rientra(amb, g.m, "09:20", g.uno)
    invia(amb, g.uno, fatto(g.uno, g.v.id, "arrivo", "09:01"))
    [k] = ok(amb.client.get(amb.s(g.az, g.m.sede, "sync-conflicts"), headers=g.m.h))["items"]
    ok(controlla(amb, g, k["id"], "non_valida"))
    assert ok(verifica(amb, g, h["id"]))["assignment_execution_state"] == "eseguibile"


def test_registrata_senza_rete_da_chi_e_rimasto_in_squadra_si_conserva(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=3, posti=2)
    v = fissa(amb, m, "09:00")
    uno, resta = (persona(amb, m, o) for o in v.ops)
    nuovo = next(str(o) for o in m.ops if str(o) not in v.ops)
    rientra(amb, m, "07:00", uno, resta)
    for p in (uno, resta):
        salva(amb, p)
        guarda(amb, p, v)
    g = SimpleNamespace(m=m, az=az, v=v)
    x = anteprima(amb, m, visit_id=v.id, assignments=[{**a, "operator_id": nuovo if a["operator_id"] == uno.op else a["operator_id"]} for a in v.cambio["assignments"]])  # fmt: skip
    r = applica(amb, m, x)
    if r.status_code == 409:  # il conducente nuovo si approva
        pytest.fail(r.text)
    rientra(amb, m, "09:10", resta)
    assert invia(amb, resta, fatto(resta, v.id, "arrivo", "09:01")) == [
        ("conflict", "assegnazione_non_eseguibile")
    ]
    [h] = leggi(amb, g.m, g.v)["handovers"]
    assert h["operator_id"] == uno.op
    # la registrazione e di chi e rimasto, non di chi e stato tolto: si guarda lo stesso prima di sbloccare
    assert codice(verifica(amb, g, h["id"])) == "registrazione_da_controllare"
    [k] = ok(amb.client.get(amb.s(az, m.sede, "sync-conflicts"), headers=m.h))["items"]
    ok(controlla(amb, g, k["id"], "non_valida"))
    ok(verifica(amb, g, h["id"]))


def test_registrata_prima_di_ricevere_la_modifica_la_conferma_del_telefono_non_basta(
    amb: Amb, g: SimpleNamespace
) -> None:
    """Le due squadre non possono cominciare la stessa visita: il telefono e in rete entro i 5 minuti, ma ha gia cominciato."""
    quando(amb, g.m, "08:30", g.due)
    passa(amb, g)
    rientra(amb, g.m, "08:31", g.uno)
    assert invia(amb, g.uno, fatto(g.uno, g.v.id, "arrivo", "08:20"), fatto(g.uno, g.v.id, "inizio", "08:25")) == [("conflict", "non_assegnata")] * 2  # fmt: skip
    s = salva(amb, g.uno, g.noto)
    adesso_piu(amb, g, "08:32")
    salva(amb, g.uno, s["as_of"])
    x = leggi(amb, g.m, g.v)
    assert (x["handovers"][0]["state"], x["assignment_execution_state"]) == (
        "aperto",
        "in_attesa_comunicazione",
    )
    quando(amb, g.m, "08:40", g.due)
    assert codice(registra(amb, g.due, g.v.id, "arrivo")) == "assegnazione_non_eseguibile"


def test_registrazione_arrivata_dopo_l_avviso_ferma_di_nuovo_la_squadra(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:30", g.due)
    passa(amb, g)
    [h] = leggi(amb, g.m, g.v)["handovers"]
    ok(verifica(amb, g, h["id"]))
    rientra(amb, g.m, "08:52", g.uno)
    invia(amb, g.uno, fatto(g.uno, g.v.id, "arrivo", "08:50"))
    x = leggi(amb, g.m, g.v)
    assert (x["handovers"][0]["state"], x["assignment_execution_state"]) == (
        "comunicato",
        "in_attesa_comunicazione",
    )
    quando(amb, g.m, "08:55", g.due)
    assert codice(registra(amb, g.due, g.v.id, "arrivo")) == "assegnazione_non_eseguibile"
    [k] = ok(amb.client.get(amb.s(g.az, g.m.sede, "sync-conflicts"), headers=g.m.h))["items"]
    assert leggi(amb, g.m, g.v)["previous_registration"] == "da_controllare"
    ok(controlla(amb, g, k["id"], "non_valida"))
    assert leggi(amb, g.m, g.v)["previous_registration"] is None
    ok(registra(amb, g.due, g.v.id, "arrivo"))


def test_un_problema_nato_dopo_la_verifica_non_ferma(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:00", g.due)
    passa(amb, g)
    [h] = leggi(amb, g.m, g.v)["handovers"]
    ok(verifica(amb, g, h["id"]))
    r = amb.client.post(amb.s(g.az, g.m.sede, "operators", g.due.op, "unavailability"), headers=g.m.h, json={"reason_code": "assenza_imprevista"})  # fmt: skip
    assert r.status_code in (200, 201), r.text
    x = leggi(amb, g.m, g.v)
    assert (x["feasibility_state"], x["assignment_execution_state"]) == ("non_fattibile", "eseguibile")


def test_passata_l_ora_la_visita_ferma_si_puo_annullare(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:30", g.due)
    passa(amb, g)
    quando(amb, g.m, "09:20", g.due)
    x = leggi(amb, g.m, g.v)
    assert (x["changeable"], x["cancellable"]) == (False, True)
    r = annulla_visita(amb, g.m, g.v.id, x["version"])
    assert r.status_code == 200, r.text
    assert leggi(amb, g.m, g.v)["cancellable"] is False


def test_passata_l_ora_se_la_squadra_puo_cominciare_non_si_annulla(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:30", g.due)
    passa(amb, g)
    ok(verifica(amb, g, leggi(amb, g.m, g.v)["handovers"][0]["id"]))
    quando(amb, g.m, "09:20", g.due)
    x = leggi(amb, g.m, g.v)
    assert (x["assignment_execution_state"], x["cancellable"]) == ("eseguibile", False)
    assert annulla_visita(amb, g.m, g.v.id, x["version"]).status_code == 409


def test_il_titolo_rinnovato_dopo_il_passaggio_ferma_da_allora(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=2)
    v = fissa(amb, m, "09:00")
    uno, due = persona(amb, m, v.ops[0]), persona(amb, m, altro_operatore(m, v))
    g = SimpleNamespace(m=m, az=az, v=v, uno=uno, due=due)
    quando(amb, m, "07:00", uno, due)
    noto = salva(amb, uno)["as_of"]
    passa(amb, g)
    assert leggi(amb, m, v)["assignment_execution_state"] == "eseguibile"
    rientra(amb, m, "08:00", uno)  # il titolo nuovo; l'agenda che conserva e ancora quella di prima
    x = leggi(amb, m, v)
    assert (x["assignment_execution_state"], x["handovers"][0]["blocking"]) == (
        "in_attesa_comunicazione",
        True,
    )
    s = salva(amb, uno, noto)
    adesso_piu(amb, g, "08:01")
    salva(amb, uno, s["as_of"])
    x = leggi(amb, m, v)
    assert (x["assignment_execution_state"], x["handovers"][0]["state"]) == ("eseguibile", "consegnato")
    # chi l'ha gia persa non la ferma piu, anche con un altro titolo
    rientra(amb, m, "08:30", uno)
    assert leggi(amb, m, v)["assignment_execution_state"] == "eseguibile"


def test_permessi_e_isolamento(amb: Amb, g: SimpleNamespace) -> None:
    passa(amb, g)
    [h] = leggi(amb, g.m, g.v)["handovers"]
    url = amb.s(g.az, g.m.sede, "planning", "assignment-notices", h["id"])
    assert verifica(amb, g, h["id"], g.due.h).status_code == 403
    assert amb.client.get(url, headers=g.due.h).status_code == 403
    conto, ha = amb.utente(g.az, A, [g.m.sede])
    ha = amb.sede(ha, g.m.sede)
    amb.nega(g.az, conto, g.m.d, "operativo.piano.confermare", g.m.sede)
    r = verifica(amb, g, h["id"], ha)
    assert r.status_code == 403, r.text
    assert verifica(amb, g, h["id"], channel="piccione").status_code == 422
    assert codice(verifica(amb, g, str(uuid.uuid4())), 404) == "risorsa_non_disponibile"
    altra = azienda_nuova(amb.owner)
    m2 = mondo(amb, altra)
    altro = SimpleNamespace(az=altra, m=m2)
    assert codice(verifica(amb, altro, h["id"]), 404) == "risorsa_non_disponibile"
    assert leggi(amb, g.m, g.v)["handovers"][0]["state"] == "aperto"


def test_titolo_e_passaggio_insieme_uno_vede_l_altro(amb: Amb, app_dsn: str, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=2)
    v = fissa(amb, m, "09:00")
    uno, due = persona(amb, m, v.ops[0]), persona(amb, m, altro_operatore(m, v))
    g = SimpleNamespace(m=m, az=az, v=v, uno=uno, due=due)
    quando(amb, m, "07:00", uno, due)
    salva(amb, uno)
    with come(app_dsn, az.id) as c, ThreadPoolExecutor(2) as pool:
        c.execute(
            "SELECT pg_advisory_xact_lock(hashtextextended('titolo:' || %s || ':' || %s, 0))",
            (str(az.id), uno.op),
        )
        lavori = [pool.submit(passa, amb, g), pool.submit(telefono, amb, uno)]
        time.sleep(1)
        assert not any(y.done() for y in lavori)  # tutti e due in fila
        c.rollback()
        for y in lavori:
            y.result()
    x = leggi(amb, m, v)
    assert (x["assignment_execution_state"], x["handovers"][0]["blocking"]) == (
        "in_attesa_comunicazione",
        True,
    )


def test_l_agenda_si_rilegge_se_si_incrocia_con_una_modifica(amb: Amb, app_dsn: str, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    v = fissa(amb, m, "09:00")
    a, b = sorted((v.id, fissa(amb, m, "10:30").id))
    p = persona(amb, m, v.ops[0])
    quando(amb, m, "07:00", p)
    with come(app_dsn, az.id) as c, ThreadPoolExecutor(1) as pool:
        c.execute("SELECT id FROM visit WHERE id = %s FOR NO KEY UPDATE", (b,))
        lettura = pool.submit(salva, amb, p)  # ha la prima, aspetta la seconda
        time.sleep(0.4)
        c.execute("SELECT id FROM visit WHERE id = %s FOR NO KEY UPDATE", (a,))
        c.rollback()
        assert {x["id"] for x in lettura.result()["items"]} == {a, b}


def test_passata_da_uno_scenario_la_squadra_nuova_aspetta(amb: Amb, g: SimpleNamespace) -> None:
    """Chi l'aveva risulta assente ma ha il telefono senza rete: potrebbe andarci lo stesso."""
    quando(amb, g.m, "07:30", g.due)
    r = assente(amb, g.m, g.uno.op)
    assert r.status_code == 201, r.text
    s = scenari(amb, g.m, g.v.id)
    assert s.status_code == 200, s.text
    r = applica_scenario(amb, g.m, s.json()["scenarios"][0])
    assert r.status_code == 200, r.text
    x = leggi(amb, g.m, g.v)
    assert (x["operator_ids"], x["assignment_execution_state"]) == ([g.due.op], "in_attesa_comunicazione")
    assert [(h["operator_id"], h["blocking"]) for h in x["handovers"]] == [(g.uno.op, True)]
    quando(amb, g.m, "08:50", g.due)
    assert codice(registra(amb, g.due, g.v.id, "arrivo")) == "assegnazione_non_eseguibile"


def test_un_titolo_revocato_blocca_lo_stesso(amb: Amb, g: SimpleNamespace) -> None:
    """Un telefono senza rete non sa che il permesso gli e stato tolto."""
    with come(amb.owner, g.az.id) as c:
        c.execute(
            "UPDATE offline_grant SET revoked_at = issued_at + interval '1 minute', revoked_reason = 'device'"
        )
        c.commit()
    passa(amb, g)
    x = leggi(amb, g.m, g.v)
    assert (x["assignment_execution_state"], x["handovers"][0]["blocking"]) == (
        "in_attesa_comunicazione",
        True,
    )


def test_un_titolo_che_scade_prima_della_partenza_non_blocca(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=2)
    v = fissa(amb, m, "09:00")
    uno, due = persona(amb, m, v.ops[0]), persona(amb, m, altro_operatore(m, v))
    g = SimpleNamespace(m=m, az=az, v=v, uno=uno, due=due)
    nome = amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", uno.id)[0][0]
    for ore in (26, 25):  # due volte il giorno prima: prima e dopo il passaggio
        adesso(amb, m, istante(alle("08:00")) - timedelta(hours=ore))
        uno.h = amb.accesso(az, nome)
        telefono(amb, uno)
        if ore == 26:
            assert [x["id"] for x in salva(amb, uno)["items"]] == [v.id]
            passa(amb, g)
        x = leggi(amb, m, v)
        assert (x["assignment_execution_state"], x["handovers"][0]["blocking"]) == ("eseguibile", False)


@pytest.mark.parametrize(
    ("motivi", "atteso"),
    [(["rischio_turno"], "eseguibile"), (["assenza_dopo_conferma", "rischio_turno"], "non_fattibile")],
)
def test_alla_verifica_un_ritardo_da_solo_non_tiene_ferma(
    amb: Amb, g: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, motivi: list[str], atteso: str
) -> None:
    passa(amb, g)
    [h] = leggi(amb, g.m, g.v)["handovers"]

    async def valutata(*_: Any) -> None:
        """La valutazione resta quella scritta qui sotto."""

    monkeypatch.setattr(rivalutazione, "applica", valutata)
    with come(amb.owner, g.az.id) as c:
        c.execute("ALTER TABLE visit_feasibility_current DISABLE TRIGGER USER")
        c.execute(
            "UPDATE visit_feasibility_current SET evaluation_state = 'non_fattibile', reason_codes = %s WHERE visit_id = %s",
            (motivi, g.v.id),
        )
        c.execute("ALTER TABLE visit_feasibility_current ENABLE TRIGGER USER")
        c.commit()
    assert ok(verifica(amb, g, h["id"]))["assignment_execution_state"] == atteso


def test_tornata_fattibile_un_problema_nato_dopo_non_ferma_piu(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:00", g.due)
    passa(amb, g)
    [h] = leggi(amb, g.m, g.v)["handovers"]
    url = amb.s(g.az, g.m.sede, "operators", g.due.op, "unavailability")
    corpo = {"reason_code": "assenza_imprevista"}
    r = amb.client.post(url, headers=g.m.h, json=corpo)
    assert r.status_code == 201, r.text
    assert ok(verifica(amb, g, h["id"]))["assignment_execution_state"] == "non_fattibile"
    ok(amb.client.post(f"{url}/{r.json()['id']}/end", headers=g.m.h, json={}))
    assert leggi(amb, g.m, g.v)["assignment_execution_state"] == "eseguibile"
    quando(amb, g.m, "08:10")
    assert amb.client.post(url, headers=g.m.h, json=corpo).status_code == 201
    x = leggi(amb, g.m, g.v)
    assert (x["feasibility_state"], x["assignment_execution_state"]) == ("non_fattibile", "eseguibile")


def test_con_due_telefoni_la_conferma_di_uno_non_nasconde_l_altro(amb: Amb, g: SimpleNamespace) -> None:
    nome = amb.righe(g.az, "SELECT username_normalized FROM account WHERE id = %s", g.uno.id)[0][0]
    g.uno.h = amb.accesso(g.az, nome)
    telefono(amb, g.uno, uuid.uuid4())  # il primo telefono e senza rete, con la visita
    s = salva(amb, g.uno)
    passa(amb, g)
    for ora in ("07:01", "07:02"):
        adesso_piu(amb, g, ora)
        s = salva(amb, g.uno, s["as_of"])
    passa(amb, g, g.uno.op)
    passa(amb, g)
    x = leggi(amb, g.m, g.v)
    assert (len(x["handovers"]), x["assignment_execution_state"]) == (1, "in_attesa_comunicazione")


def test_tornata_ma_mai_riavuta_non_va_avvisato_di_nuovo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=3)
    v = fissa(amb, m, "09:00")
    altri = [str(o) for o in m.ops if str(o) not in v.ops]
    uno, due, tre = (persona(amb, m, o) for o in (v.ops[0], *altri))
    rientra(amb, m, "07:00", uno)
    g = SimpleNamespace(m=m, az=az, v=v, uno=uno, due=due)
    s = salva(amb, uno)
    passa(amb, g)
    adesso_piu(amb, g, "07:01")
    s = salva(amb, uno, s["as_of"])
    adesso_piu(amb, g, "07:02")
    salva(amb, uno, s["as_of"])
    passa(amb, g, uno.op)
    passa(amb, g, tre.op)
    x = leggi(amb, m, v)
    assert (x["handovers"], x["assignment_execution_state"]) == ([], "eseguibile")


def test_due_verifiche_insieme_una_sola(amb: Amb, g: SimpleNamespace) -> None:
    passa(amb, g)
    [h] = leggi(amb, g.m, g.v)["handovers"]
    with ThreadPoolExecutor(3) as pool:
        esiti = [
            r.status_code
            for r in pool.map(
                lambda c: verifica(amb, g, h["id"], channel=c), ("telefono", "di_persona", "altro")
            )
        ]
    assert esiti == [200, 200, 200]
    [(n,)] = amb.righe(
        g.az,
        "SELECT count(*) FROM operational_history_event WHERE event_type = 'visita.comunicazione_verificata'",
    )
    assert n == 1


# --- consegna ----------------------------------------------------------------------------------------------------------


def test_ca_com_001_l_ufficio_vede_che_cosa_e_arrivato(amb: Amb, g: SimpleNamespace) -> None:
    def stato() -> tuple[str, str, bool]:
        x = leggi(amb, g.m, g.v)
        [d] = x["deliveries"]
        return x["delivery_state"], d["state"], d["opened"]

    assert stato() == ("non_consegnata",) * 2 + (False,)  # mandata, ma il telefono non ha ancora confermato
    rientra(amb, g.m, "07:01", g.uno)
    s = salva(amb, g.uno, g.noto)
    assert stato() == ("consegnata", "consegnata", False)
    ok_aperta(amb, g)
    assert stato()[2] is True
    # cambiano le istruzioni: chi la fa e lo stesso, ma non lo sa ancora
    corpo = {"kind": "istruzioni", "body": "Suonare due volte", "observed_revision": 0}
    ok(amb.client.patch(amb.s(g.az, g.m.sede, "visits", g.v.id, "notes"), headers=g.m.h, json=corpo))
    assert stato() == ("aggiornamento_non_consegnato",) * 2 + (False,)
    d = leggi(amb, g.m, g.v)
    assert (d["assignment_execution_state"], d["handovers"]) == ("eseguibile", [])
    # una lettura che il telefono non conserva non e una consegna
    ok(agenda(amb, g.uno))
    s2 = salva(amb, g.uno, s["as_of"])
    assert stato()[0] == "aggiornamento_non_consegnato"
    adesso_piu(amb, g, "07:03")
    rientra(amb, g.m, "07:03", g.uno)
    salva(amb, g.uno, s2["as_of"])
    assert stato()[0] == "consegnata"
    [voce] = [v for v in ok(amb.client.get(amb.s(g.az, g.m.sede, "visits"), headers=g.m.h, params={"from": GIORNO, "to": GIORNO}))["items"]]  # fmt: skip
    assert voce["delivery_state"] == "consegnata"


def test_tornata_a_chi_l_aveva_persa_non_risulta_consegnata(amb: Amb, g: SimpleNamespace) -> None:
    def consegna() -> str:
        return str(leggi(amb, g.m, g.v)["deliveries"][0]["state"])

    quando(amb, g.m, "08:00", g.due)
    passa(amb, g)
    rientra(amb, g.m, "08:01", g.uno)
    s = salva(amb, g.uno, g.noto)
    adesso_piu(amb, g, "08:02")
    s = salva(amb, g.uno, s["as_of"])
    assert leggi(amb, g.m, g.v)["handovers"][0]["state"] == "consegnato"
    passa(amb, g, g.uno.op)
    x = leggi(amb, g.m, g.v)
    assert (x["handovers"], x["assignment_execution_state"], consegna()) == (
        [],
        "eseguibile",
        "non_consegnata",
    )
    adesso_piu(amb, g, "08:04")
    rientra(amb, g.m, "08:04", g.uno)
    s = salva(amb, g.uno, s["as_of"])
    assert consegna() == "non_consegnata"  # mandata, non ancora confermata
    adesso_piu(amb, g, "08:05")
    salva(amb, g.uno, s["as_of"])
    assert consegna() == "consegnata"


def test_spostata_oltre_i_sette_giorni_chi_ha_quella_di_prima_si_vede(amb: Amb, g: SimpleNamespace) -> None:
    """Oltre i sette giorni di solito non si guarda: qui il telefono ha gia la visita, con le istruzioni di prima."""
    rientra(amb, g.m, "07:01", g.uno)
    salva(amb, g.uno, g.noto)
    corpo = {"kind": "istruzioni", "body": "Suonare due volte", "observed_revision": 0}
    ok(amb.client.patch(amb.s(g.az, g.m.sede, "visits", g.v.id, "notes"), headers=g.m.h, json=corpo))
    adesso(amb, g.m, istante("2030-05-20T09:00:00+02:00"))
    assert leggi(amb, g.m, g.v)["delivery_state"] == "aggiornamento_non_consegnato"


def ok_aperta(amb: Amb, g: SimpleNamespace) -> None:
    rev = mia(amb, g.uno, g.v.id)["revision"]
    r = amb.client.post(f"/api/v1/me/visits/{g.v.id}/detail-opened", headers=g.uno.h, json={"revision": rev})
    assert r.status_code in (200, 204), r.text


def test_annullata_chi_l_aveva_lo_deve_sapere(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:00", g.due)
    assert annulla_visita(amb, g.m, g.v.id).status_code == 200
    x = leggi(amb, g.m, g.v)
    [h] = x["handovers"]
    assert (h["cause"], h["blocking"], x["delivery_state"]) == (
        "annullata",
        False,
        "aggiornamento_non_consegnato",
    )
    assert x["assignment_execution_state"] == "non_applicabile"
    assert [q["cause"] for q in quadro(amb, g)] == ["annullata"]
    rientra(amb, g.m, "08:30", g.uno)
    s = salva(amb, g.uno, g.noto)
    adesso_piu(amb, g, "08:31")
    salva(amb, g.uno, s["as_of"])
    x = leggi(amb, g.m, g.v)
    assert (x["handovers"][0]["state"], x["delivery_state"], quadro(amb, g)) == (
        "consegnato",
        "non_applicabile",
        [],
    )


def test_un_telefono_non_conferma_per_un_altro(amb: Amb, g: SimpleNamespace) -> None:
    quando(amb, g.m, "08:00", g.due)
    passa(amb, g)
    rientra(amb, g.m, "08:01", g.due)
    s = salva(amb, g.due)
    adesso_piu(amb, g, "08:02")
    salva(amb, g.due, s["as_of"])
    x = leggi(amb, g.m, g.v)
    assert (x["handovers"][0]["state"], x["deliveries"][0]["state"]) == ("aperto", "consegnata")
    _, h = amb.utente(g.az, O, [g.m.sede])  # un operatore senza scheda: niente da confermare
    ok(
        amb.client.get(
            "/api/v1/me/agenda",
            headers=h,
            params={"from": GIORNO, "to": GIORNO, "keep": "true", "known_as_of": s["as_of"]},
        )
    )
