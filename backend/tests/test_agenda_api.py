"""Agenda dell'operatore ed esecuzione dall'app, via API (W-HUB-031, W-APP-001/002/003, W-OPS-005/006, W-HUB-023, W-SCH-003,
W-APP-012; CA-HUB-031-01, CA-APP-002-01, CA-OPS-005-01, CA-OPS-006-01, CA-HUB-023-01, CA-SCH-003-01; DEC-145...147; DoR M08
§4). Sessioni reali, ruolo applicativo, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import json
import logging
import os
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest

from hcm_backend import esecuzione
from tests.account_ambiente import Azienda, azienda_nuova
from tests.operatori_ambiente import inserisci_operatore
from tests.parametri_ambiente import Amb, O
from tests.pian_ambiente import GIORNO, collega_operatore, conta, mondo
from tests.test_conflitti_api import cambia_turno, impronta, leggi
from tests.test_giri_api import alle, fissa, istante, paziente, tre
from tests.test_modifiche_api import chiedi
from tests.test_urgenze_api import adesso
from tests.variazioni_ambiente import amb, annulla_visita, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
REGISTRI = ("visit_execution_event", "visit_execution", "operational_history_event")


def persona(
    amb: Amb, m: SimpleNamespace, operatore: str, *, sedi: list[uuid.UUID] | None = None
) -> SimpleNamespace:
    conto, h = amb.utente(m.az, O, sedi or [m.sede])
    collega_operatore(amb, m.az, conto, uuid.UUID(operatore))
    return SimpleNamespace(id=conto, h=h, op=operatore)


def quando(amb: Amb, m: SimpleNamespace, ora: str, *persone: SimpleNamespace) -> None:
    """Sposta l'orologio dell'applicazione e rientra: le sessioni di prima sono scadute."""
    adesso(amb, m, istante(alle(ora)))
    for p in persone:
        nome = amb.righe(m.az, "SELECT username_normalized FROM account WHERE id = %s", p.id)[0][0]
        p.h = amb.accesso(m.az, nome)


def agenda(amb: Amb, p: SimpleNamespace, da: str = GIORNO, a: str = GIORNO) -> Any:
    return amb.client.get("/api/v1/me/agenda", headers=p.h, params={"from": da, "to": a})


def mia(amb: Amb, p: SimpleNamespace, visita: str) -> dict[str, Any]:
    r = amb.client.get(f"/api/v1/me/visits/{visita}", headers=p.h)
    assert r.status_code == 200, r.text
    return dict(r.json())


def registra(amb: Amb, p: SimpleNamespace, visita: str, azione: str, **x: Any) -> Any:
    corpo = {"action": azione, "client_event_id": str(uuid.uuid4()), **x}
    if "observed_version" not in corpo:
        corpo["observed_version"] = mia(amb, p, visita)["version"]
    return amb.client.post(f"/api/v1/me/visits/{visita}/events", headers=p.h, json=corpo)


def ok(r: Any) -> dict[str, Any]:
    assert r.status_code == 200, r.text
    return dict(r.json())


def codice(r: Any, stato: int = 409) -> str:
    assert r.status_code == stato, r.text
    x = r.json()
    return str(x["field_errors"][0]["code"] if stato == 422 else x["code"])


# --- agenda ------------------------------------------------------------------------------------------------------------


def test_ca_hub_031_la_visita_confermata_compare_subito_e_quella_annullata_sparisce(
    amb: Amb, az: Azienda
) -> None:
    m, _ = tre(amb, az)
    altro = paziente(amb, m)
    p = persona(amb, m, str(m.ops[0]))
    quando(amb, m, "07:00", p)
    altro.h = m.h
    prima = ok(agenda(amb, p))
    assert [istante(v["agreed_start"]) for v in prima["items"]] == [istante(alle(o)) for o in ("09:00", "09:45", "10:30")]  # fmt: skip
    nuova = fissa(amb, altro, "11:15", "13:00")
    assert nuova.ops == [p.op]
    dopo = ok(agenda(amb, p))
    [v] = [x for x in dopo["items"] if x["id"] == nuova.id]
    assert v["service_date"] == GIORNO and v["timezone"] == "Europe/Rome"
    assert v["patient_name"] == "Sintetica Bruna" and v["address"] and v["city"] and v["site_name"]
    assert (v["execution_state"], v["execution"], dopo["truncated"]) == ("da_eseguire", None, False)
    assert annulla_visita(amb, m, nuova.id).status_code == 200
    assert nuova.id not in {x["id"] for x in ok(agenda(amb, p))["items"]}


def test_agenda_solo_le_proprie_nel_periodo_e_solo_per_un_operatore(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    collega = persona(amb, m, next(str(o) for o in m.ops if str(o) != a.ops[0]))
    quando(amb, m, "07:00", p, collega)
    assert len(ok(agenda(amb, p))["items"]) == 3
    assert ok(agenda(amb, collega))["items"] == []
    giorno_dopo = str(istante(alle("12:00")).date() + timedelta(days=1))
    assert ok(agenda(amb, p, giorno_dopo, giorno_dopo))["items"] == []
    # Direzione: non ha un'agenda; operatore senza scheda collegata: agenda vuota
    assert agenda(amb, SimpleNamespace(h=m.h)).status_code == 403
    _, h = amb.utente(az, O, [m.sede])
    assert ok(agenda(amb, SimpleNamespace(h=h)))["items"] == []
    # finestre impossibili
    oggi = amb.banco.orologio.ora.date()
    for da, a_ in ((oggi, oggi - timedelta(days=1)), (oggi, oggi + timedelta(days=42)), (oggi - timedelta(days=33), oggi), (oggi + timedelta(days=80), oggi + timedelta(days=92))):  # fmt: skip
        assert codice(agenda(amb, p, str(da), str(a_)), 422) == "finestra_non_valida"
    # permesso tolto sulla sede: nessuna lettura
    amb.nega(az, p.id, m.d, "operativo.agenda_visita.consultare", m.sede)
    assert agenda(amb, p).status_code == 403


def test_il_nome_del_paziente_segue_il_permesso_e_l_altra_azienda_non_vede_nulla(
    amb: Amb, az: Azienda
) -> None:
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "07:00", p)
    assert mia(amb, p, a.id)["patient_name"] is not None
    amb.nega(az, p.id, m.d, "operativo.paziente.anagrafica", m.sede)
    assert mia(amb, p, a.id)["patient_name"] is None
    assert {v["patient_name"] for v in ok(agenda(amb, p))["items"]} == {None}
    altra = azienda_nuova(amb.owner)
    _, h = amb.utente(altra, O, [altra.s1])
    estraneo = SimpleNamespace(h=h)
    assert ok(agenda(amb, estraneo))["items"] == []
    r = registra(amb, estraneo, a.id, "arrivo", observed_version=1)
    assert r.status_code == 404
    assert conta(amb, az, "visit_execution_event") == [0]


# --- esecuzione --------------------------------------------------------------------------------------------------------


def test_ca_app_002_arrivo_inizio_fine_con_i_tempi_veri(amb: Amb, az: Azienda) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    v = mia(amb, p, a.id)
    assert v["actions"] == [] and v["equipment"] == [] and v["service_name"] and v["vehicle"]["code"]
    assert codice(registra(amb, p, a.id, "arrivo")) == "giro_non_partito"
    prima = impronta(amb, az)
    quando(amb, m, "09:04", p)
    assert mia(amb, p, a.id)["actions"] == ["arrivo", "non_eseguita"]
    assert codice(registra(amb, p, a.id, "inizio")) == "azione_non_ammessa"
    x = ok(registra(amb, p, a.id, "arrivo"))
    assert x["visit"]["execution_state"] == "arrivata" and x["visit"]["actions"] == ["inizio", "non_eseguita"]
    # la squadra segue una visita alla volta
    assert codice(registra(amb, p, b.id, "arrivo")) == "altra_visita_aperta"
    quando(amb, m, "09:10", p)
    assert ok(registra(amb, p, a.id, "inizio"))["visit"]["actions"] == ["fine", "interruzione"]
    assert codice(registra(amb, p, a.id, "arrivo")) == "azione_non_ammessa"
    quando(amb, m, "09:52", p)
    x = ok(registra(amb, p, a.id, "fine"))["visit"]
    assert (x["execution_state"], x["actions"]) == ("completata", [])
    tempi = {k: istante(x["execution"][k]) for k in ("arrived_at", "started_at", "ended_at", "closed_at")}
    assert tempi == {"arrived_at": istante(alle("09:04")), "started_at": istante(alle("09:10")), "ended_at": istante(alle("09:52")), "closed_at": istante(alle("09:52"))}  # fmt: skip
    # accordo, piano, giro e assegnazioni non sono cambiati (CA-SCH-003-01, prima parte)
    assert impronta(amb, az) == prima
    assert istante(x["agreed_start"]) == istante(alle("09:00"))
    # l'hub vede lo stato, chi ha registrato e la storia
    d = leggi(amb, m, a)
    assert d["confirmation_state"] == "confermata" and d["execution_state"] == "completata"
    assert [e["event_type"] for e in d["execution_events"]] == ["arrivo", "inizio", "fine"]
    assert {e["operator_id"] for e in d["execution_events"]} == {p.op}
    storia = amb.righe(az, "SELECT event_type, before_after_minimal FROM operational_history_event WHERE aggregate_id = %s AND event_type LIKE 'visita.%%' ORDER BY occurred_at", a.id)  # fmt: skip
    assert [r[0] for r in storia if r[0] in esecuzione.EVENTI_STORICO.values()] == ["visita.arrivo_registrato", "visita.iniziata", "visita.completata"]  # fmt: skip
    # adesso si puo passare alla visita dopo
    assert ok(registra(amb, p, b.id, "arrivo"))["visit"]["execution_state"] == "arrivata"
    tipi = amb.righe(az, "SELECT ambito, payload FROM tec_outbox WHERE tipo = 'visit.execution_changed' ORDER BY id")  # fmt: skip
    assert len(tipi) == 4 and {r[0] for r in tipi} == {f"site:{m.sede}"}


def test_ca_ops_005_e_006_non_eseguita_con_motivo_senza_attese_e_senza_riprogrammare(
    amb: Amb, az: Azienda
) -> None:
    m, (a, b, c) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    visite_prima = conta(amb, az, "visit", "occurrence", "optimization_run")
    assert codice(registra(amb, p, a.id, "non_eseguita"), 422) == "motivo_non_valido"
    assert codice(registra(amb, p, a.id, "non_eseguita", reason="ambiente"), 422) == "motivo_non_valido"
    assert codice(registra(amb, p, a.id, "arrivo", note="ciao"), 422) == "motivo_non_valido"
    # senza arrivo, subito e senza nota: nessun timer e nessun numero di telefonate
    x = ok(registra(amb, p, a.id, "non_eseguita", reason="contatto_non_riuscito"))["visit"]
    assert (x["execution_state"], x["execution"]["arrived_at"]) == ("non_eseguita", None)
    assert x["execution"]["closed_at"] is not None and x["execution"]["started_at"] is None
    # dopo l'arrivo: l'orario di arrivo resta
    ok(registra(amb, p, b.id, "arrivo"))
    x = ok(registra(amb, p, b.id, "non_eseguita", reason="paziente_assente", note="Citofono rotto"))["visit"]
    assert x["execution"]["arrived_at"] is not None and x["execution"]["reason_code"] == "paziente_assente"
    assert conta(amb, az, "visit", "occurrence", "optimization_run") == visite_prima
    # l'hub e avvisato nel quadro della sede
    q = amb.client.get(amb.s(az, m.sede, "dashboard"), headers=m.h).json()["visits"]
    assert {(n["visit_id"], n["execution_state"], n["reason_code"]) for n in q["not_done"]} == {
        (a.id, "non_eseguita", "contatto_non_riuscito"),
        (b.id, "non_eseguita", "paziente_assente"),
    }
    assert (q["total"], q["completed"], q["in_progress"]) == (3, 0, 0)
    d = leggi(amb, m, b)
    assert d["execution_events"][-1]["note"] == "Citofono rotto"
    assert leggi(amb, m, c)["execution_state"] == "da_eseguire"


def test_ca_hub_023_interrotta_con_causa_e_nessuna_ripresa(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    ok(registra(amb, p, a.id, "arrivo"))
    assert codice(registra(amb, p, a.id, "interruzione", reason="ambiente")) == "azione_non_ammessa"
    ok(registra(amb, p, a.id, "inizio"))
    assert codice(registra(amb, p, a.id, "non_eseguita", reason="paziente_assente")) == "azione_non_ammessa"
    assert codice(registra(amb, p, a.id, "interruzione"), 422) == "motivo_non_valido"
    assert codice(registra(amb, p, a.id, "interruzione", reason="altro"), 422) == "nota_obbligatoria"
    x = ok(registra(amb, p, a.id, "interruzione", reason="altro", note="Manca la corrente"))["visit"]
    assert x["execution_state"] == "interrotta" and x["execution"]["ended_at"] is not None
    for azione in ("inizio", "fine", "arrivo"):
        assert codice(registra(amb, p, a.id, azione)) == "azione_non_ammessa"


def test_invio_ripetuto_e_dati_diversi(amb: Amb, az: Azienda) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    cid = str(uuid.uuid4())
    uno = ok(registra(amb, p, a.id, "arrivo", client_event_id=cid))
    foto = conta(amb, az, *REGISTRI)
    due = ok(registra(amb, p, a.id, "arrivo", client_event_id=cid))
    assert (uno["repeated"], due["repeated"], due["event_id"]) == (False, True, uno["event_id"])
    assert conta(amb, az, *REGISTRI) == foto
    assert codice(registra(amb, p, a.id, "inizio", client_event_id=cid)) == "evento_duplicato"
    assert codice(registra(amb, p, b.id, "arrivo", client_event_id=cid)) == "evento_duplicato"
    # versione vecchia davanti agli occhi: si rilegge
    v = mia(amb, p, b.id)["version"]
    assert codice(registra(amb, p, b.id, "arrivo", observed_version=v + 1)) == "visita_cambiata"
    assert conta(amb, az, *REGISTRI) == foto


def test_due_telefoni_insieme_una_sola_registrazione(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    versione = mia(amb, p, a.id)["version"]
    with ThreadPoolExecutor(4) as pool:
        esiti = list(pool.map(lambda _: registra(amb, p, a.id, "arrivo", observed_version=versione), range(4)))  # fmt: skip
    assert sorted(r.status_code for r in esiti) == [200, 409, 409, 409]
    assert {r.json()["code"] for r in esiti if r.status_code == 409} == {"azione_non_ammessa"}
    assert conta(amb, az, "visit_execution_event", "visit_execution") == [1, 1]


def test_un_azione_vale_per_tutta_la_squadra(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=2, posti=2)
    v = fissa(amb, m, "09:00")
    uno, due = (persona(amb, m, o) for o in v.ops)
    quando(amb, m, "09:00", uno, due)
    ok(registra(amb, uno, v.id, "arrivo"))
    x = mia(amb, due, v.id)
    assert (x["execution_state"], x["actions"]) == ("arrivata", ["inizio", "non_eseguita"])
    assert codice(registra(amb, due, v.id, "arrivo")) == "azione_non_ammessa"
    x = ok(registra(amb, due, v.id, "inizio"))["visit"]
    assert [e["operator_id"] for e in x["execution_events"]] == [uno.op, due.op]
    assert len(x["operators"]) == 2


def test_solo_chi_e_assegnato_e_ha_il_permesso(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, a.ops[0])
    collega = persona(amb, m, next(str(o) for o in m.ops if str(o) != a.ops[0]))
    quando(amb, m, "09:00", p, collega)
    r = registra(amb, collega, a.id, "arrivo", observed_version=1)
    assert r.status_code == 404
    assert registra(amb, SimpleNamespace(h=m.h), a.id, "arrivo", observed_version=1).status_code == 403
    amb.nega(az, p.id, m.d, "operativo.esecuzione.confermare", m.sede)
    assert mia(amb, p, a.id)["actions"] == []
    assert registra(amb, p, a.id, "arrivo").status_code == 403
    assert conta(amb, az, "visit_execution_event") == [0]


def test_troppo_tardi_per_aprire_ma_non_per_chiudere(amb: Amb, az: Azienda) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    ok(registra(amb, p, a.id, "arrivo"))
    ok(registra(amb, p, a.id, "inizio"))
    amb.banco.orologio.ora = istante(alle("23:59")).astimezone(UTC) + timedelta(hours=1)
    nome = amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", p.id)[0][0]
    p.h = amb.accesso(az, nome)
    assert mia(amb, p, b.id)["actions"] == []
    assert codice(registra(amb, p, b.id, "arrivo")) == "registrazione_scaduta"
    assert ok(registra(amb, p, a.id, "fine"))["visit"]["execution_state"] == "completata"


def test_una_visita_chiusa_non_si_rivaluta_e_una_cominciata_non_si_tocca(amb: Amb, az: Azienda) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:01", p)
    ok(registra(amb, p, a.id, "non_eseguita", reason="paziente_assente"))
    # il turno finisce troppo presto: riguarda le visite ancora da fare, non quella gia chiusa
    assert cambia_turno(amb, m, p.op, ("08:00", "09:30")).status_code == 200
    assert leggi(amb, m, a)["feasibility_state"] == "fattibile"
    assert leggi(amb, m, b)["feasibility_state"] == "non_fattibile"
    assert chiedi(amb, m, visit_id=a.id, start=alle("11:30")).status_code == 409
    assert annulla_visita(amb, m, a.id, leggi(amb, m, a)["version"]).status_code == 409


def test_la_nota_e_i_nomi_restano_fuori_da_storico_audit_outbox_e_log(
    amb: Amb, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    ok(registra(amb, p, a.id, "non_eseguita", reason="altro", note="NOTARISERVATA"))
    ok(agenda(amb, p))
    uscite = capfd.readouterr()
    tutto = uscite.out + uscite.err + caplog.text
    with come(amb.owner, az.id) as c:
        for t in ("operational_history_event", "security_audit_event", "tec_outbox"):
            righe = c.execute(f"SELECT to_jsonb(x) FROM {t} x").fetchall()  # noqa: S608
            tutto += json.dumps(righe, default=str)
    assert "NOTARISERVATA" not in tutto and "Sintetica Bruna" not in tutto


def test_app_012_nessun_conteggio_su_chi_lavora(amb: Amb, az: Azienda) -> None:
    m, (a, *_) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "07:00", p)
    assert set(ok(agenda(amb, p))) == {"items", "routes", "truncated", "as_of"}


def test_la_visita_sintetica_dell_emulatore_si_vede_e_si_registra(amb: Amb, az: Azienda) -> None:
    """Il file SQL della prova su emulatore Android (CI) resta allineato allo schema e all'API."""
    amb.banco.orologio.ora = datetime.now(UTC)  # il file SQL usa l'ora vera del database
    op = inserisci_operatore(amb.owner, az.id, az.s1, "OPEMU")
    p = persona(amb, SimpleNamespace(az=az, sede=az.s1), str(op))
    amministratore = psycopg.conninfo.make_conninfo(
        os.environ["HCM_PG_ADMIN_DSN"], dbname=psycopg.conninfo.conninfo_to_dict(amb.owner)["dbname"]
    )
    sql = (Path(__file__).resolve().parents[2] / "scripts" / "ci" / "visita_sintetica.sql").read_text("utf-8")
    with psycopg.connect(amministratore) as conn:
        for nome, valore in (("azienda", az.id), ("sede", az.s1), ("operatore", op), ("account", p.id)):
            conn.execute("SELECT set_config(%s, %s, true)", (f"hcm.prova_{nome}", str(valore)))
        conn.execute(sql.encode())
    oggi = str(amb.banco.orologio.ora.astimezone(ZoneInfo("Europe/Rome")).date())
    [v] = ok(agenda(amb, p, oggi, oggi))["items"]
    assert (v["patient_name"], v["execution_state"]) == ("Sintetico Paziente", "da_eseguire")
    assert mia(amb, p, v["id"])["instructions"] == "Suonare due volte al cancello"
    avvisi = ok(amb.client.get("/api/v1/me/notifications", headers=p.h))
    assert avvisi["on_shift"]  # solo in turno l'app segnala messaggi e annunci
    [n] = avvisi["items"]
    assert (n["code"], n["visit_id"]) == ("istruzioni_cambiate", v["id"])
    for azione in ("arrivo", "inizio", "fine"):
        ok(registra(amb, p, v["id"], azione))
    assert mia(amb, p, v["id"])["execution_state"] == "completata"
