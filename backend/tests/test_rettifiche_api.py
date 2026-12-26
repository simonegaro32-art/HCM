"""Rettifica degli orari veri e riapertura, via API (W-HUB-021, W-HUB-022, W-SCH-003; CA-HUB-021-01, CA-HUB-022-01, CA-SCH-003-01;
DEC-157, DEC-158; DoR M08 §7). Sessioni reali, ruolo applicativo, RLS FORCE, orologio finto del server. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb
from tests.pian_ambiente import conta, mondo
from tests.previsioni_ambiente import IN_CODA, ricalcola
from tests.test_agenda_api import agenda, codice, mia, ok, persona, quando, registra
from tests.test_conflitti_api import impronta, leggi
from tests.test_giri_api import alle, fissa, istante, tre
from tests.test_scenari_api import fermo
from tests.test_sincronizzazione_api import fatto, guarda, invia, rientra
from tests.test_urgenze_api import adesso
from tests.variazioni_ambiente import amb, az  # noqa: F401

pytestmark = pytest.mark.db
SCRITTE = (
    "visit_execution_correction",
    "visit_reopen_event",
    "visit_execution",
    "operational_history_event",
    "tec_outbox",
)


def fai(amb: Amb, g: SimpleNamespace, visita: SimpleNamespace, arrivo: str, inizio: str, fine: str) -> None:
    for azione, ora in (("arrivo", arrivo), ("inizio", inizio), ("fine", fine)):
        quando(amb, g.m, ora, g.p)
        ok(registra(amb, g.p, visita.id, azione))


@pytest.fixture
def giro(amb: Amb, az: Azienda) -> SimpleNamespace:
    """Tre visite (9:00, 9:45, 10:30); la prima completata: 9:02, 9:05, 9:31. Sono le 9:31."""
    m, visite = tre(amb, az)
    g = SimpleNamespace(
        m=m, az=az, p=persona(amb, m, visite[0].ops[0]), a=visite[0], b=visite[1], c=visite[2]
    )
    fai(amb, g, g.a, "09:02", "09:05", "09:31")
    return g


def orari(arrivo: str, inizio: str, fine: str, rev: int = 1, **x: Any) -> dict[str, Any]:
    ore = {"arrived_at": alle(arrivo), "started_at": alle(inizio), "ended_at": alle(fine)}
    return {**ore, "observed_revision": rev, **x}


def rettifica(
    amb: Amb, g: SimpleNamespace, corpo: dict[str, Any], *coda: str, v: Any = None, h: Any = None
) -> Any:
    parti = ("visits", (v or g.a).id, "actual-time-corrections", *coda)
    if not coda:
        corpo = {"reason_code": "orario_sbagliato", **corpo}
    return amb.client.post(amb.s(g.az, g.m.sede, *parti), headers=h or g.m.h, json=corpo)


def riapri(amb: Amb, g: SimpleNamespace, rev: int = 1, *, v: Any = None, h: Any = None, **x: Any) -> Any:
    corpo = {"observed_revision": rev, "reason_code": "chiusa_per_errore", **x}
    return amb.client.post(amb.s(g.az, g.m.sede, "visits", (v or g.a).id, "reopen"), headers=h or g.m.h, json=corpo)  # fmt: skip


def veri(x: dict[str, Any]) -> list[Any]:
    return [x[k] and istante(x[k]) for k in ("arrived_at", "started_at", "ended_at")]


def ore(*o: str) -> list[Any]:
    return [istante(alle(x)) for x in o]


# --- rettifica ---------------------------------------------------------------------------------------------------------


def test_ca_hub_021_si_corregge_la_fine_e_gli_orari_di_prima_restano(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    quando(amb, g.m, "10:00", g.p)
    prima, eventi = impronta(amb, g.az), leggi(amb, g.m, g.a)["execution_events"]
    foto = conta(amb, g.az, *SCRITTE)
    a = ok(rettifica(amb, g, orari("09:02", "09:05", "09:41"), "preview"))
    assert (a["before"]["duration_s"], a["after"]["duration_s"]) == (26 * 60, 36 * 60)
    assert (a["before"]["start_delay_min"], a["after"]["start_delay_min"], a["overlaps"]) == (5, 5, [])
    assert veri(a["before"]["times"]) == ore("09:02", "09:05", "09:31")
    assert conta(amb, g.az, *SCRITTE) == foto  # l'anteprima non scrive

    corpo = orari(
        "09:02", "09:05", "09:41", reason_code="segnalata_da_operatore", note="  Detto  al telefono "
    )
    r = ok(rettifica(amb, g, corpo))
    assert r == {"visit_id": g.a.id, "execution_state": "completata", "execution_revision": 2}
    x = leggi(amb, g.m, g.a)
    assert (x["execution_state"], x["execution"]["revision"], x["execution"]["corrected"]) == (
        "completata",
        2,
        True,
    )
    assert veri(x["execution"]) == ore("09:02", "09:05", "09:41") and istante(
        x["execution"]["closed_at"]
    ) == istante(alle("09:41"))
    [m] = x["execution_changes"]
    assert (m["kind"], m["reason_code"], m["note"]) == (
        "rettifica",
        "segnalata_da_operatore",
        "Detto al telefono",
    )
    assert (veri(m["before"]), veri(m["after"])) == (
        ore("09:02", "09:05", "09:31"),
        ore("09:02", "09:05", "09:41"),
    )
    assert x["execution_events"] == eventi  # cio che la squadra ha registrato non si tocca
    assert impronta(amb, g.az) == prima  # accordo, giro e assegnazioni nemmeno
    # la squadra vede gli orari corretti, senza la nota e il motivo dell'ufficio
    y = mia(amb, g.p, g.a.id)
    assert veri(y["execution"]) == ore("09:02", "09:05", "09:41") and y["execution"]["corrected"] is True
    assert "telefono" not in json.dumps(y) and "execution_changes" not in y
    # seconda rettifica: parte da quella di prima
    assert ok(rettifica(amb, g, orari("09:01", "09:05", "09:41", rev=2)))["execution_revision"] == 3
    assert [veri(m["before"]) for m in leggi(amb, g.m, g.a)["execution_changes"]] == [ore("09:02", "09:05", "09:41"), ore("09:02", "09:05", "09:31")]  # fmt: skip


def test_storico_e_audit_senza_la_nota(amb: Amb, giro: SimpleNamespace, caplog: Any) -> None:
    g = giro
    with caplog.at_level(logging.DEBUG):
        ok(rettifica(amb, g, orari("09:02", "09:05", "09:30", reason_code="altro", note="SEGRETO-NOTA")))
        ok(riapri(amb, g, 2, reason_code="altro", note="SEGRETO-NOTA"))
    righe = amb.righe(
        g.az,
        "SELECT event_type, before_after_minimal, reason_code FROM operational_history_event "
        "WHERE event_type IN ('visita.orari_rettificati', 'visita.riaperta') ORDER BY occurred_at",
    )
    assert [(r[0], r[2]) for r in righe] == [
        ("visita.orari_rettificati", "altro"),
        ("visita.riaperta", "altro"),
    ]
    assert (
        righe[0][1]["before"]["fine"] != righe[0][1]["after"]["fine"]
        and righe[0][1]["after"]["revisione"] == "2"
    )
    for sql in ("SELECT row_to_json(x)::text FROM operational_history_event x", "SELECT row_to_json(x)::text FROM security_audit_event x", "SELECT row_to_json(x)::text FROM tec_outbox x"):  # fmt: skip
        assert "SEGRETO-NOTA" not in str(amb.righe(g.az, sql))
    assert "SEGRETO-NOTA" not in caplog.text


def test_orari_impossibili_rifiutati_e_niente_cambia(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    foto = conta(amb, g.az, *SCRITTE)
    casi = [
        (orari("09:02", "09:05", "09:04"), "orari_fuori_ordine"),
        (orari("09:06", "09:05", "09:31"), "orari_fuori_ordine"),
        (orari("09:02", "09:05", "09:32"), "orario_futuro"),
        (orari("09:02", "09:05", "09:31"), "orari_uguali"),
    ]
    for corpo, atteso in casi:
        assert codice(rettifica(amb, g, corpo), 422) == atteso
        assert codice(rettifica(amb, g, corpo, "preview"), 422) == atteso
    lontano = {
        **orari("09:02", "09:05", "09:30"),
        "arrived_at": alle("09:02").replace("T09", "T00").replace("2030", "2029"),
    }
    assert codice(rettifica(amb, g, lontano), 422) == "orario_lontano_dal_giro"
    assert (
        codice(rettifica(amb, g, orari("09:02", "09:05", "09:30", reason_code="altro")), 422)
        == "nota_obbligatoria"
    )
    assert codice(riapri(amb, g, reason_code="altro", note=" "), 422) == "nota_obbligatoria"
    for x in ({"reason_code": "boh"}, {"note": "x" * 301}, {"observed_revision": 0}, {"arrived_at": "2030-06-03T09:00:00"}, {"in_piu": 1}):  # fmt: skip
        assert rettifica(amb, g, orari("09:02", "09:05", "09:30", **x)).status_code == 422
    assert codice(rettifica(amb, g, orari("09:02", "09:05", "09:30", rev=2))) == "esecuzione_cambiata"
    assert codice(riapri(amb, g, 2)) == "esecuzione_cambiata"
    assert conta(amb, g.az, *SCRITTE) == foto


def test_solo_una_visita_completata(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    nuovi = orari("09:46", "09:47", "09:48")
    for x in (rettifica(amb, g, nuovi, v=g.b), riapri(amb, g, v=g.b)):
        assert codice(x) == "visita_non_completata"
    quando(amb, g.m, "09:50", g.p)
    ok(registra(amb, g.p, g.b.id, "arrivo"))
    assert codice(rettifica(amb, g, nuovi, v=g.b)) == "visita_non_completata"
    ok(registra(amb, g.p, g.b.id, "non_eseguita", reason="paziente_assente"))
    for x in (rettifica(amb, g, nuovi, v=g.b), riapri(amb, g, v=g.b)):
        assert codice(x) == "visita_non_completata"


def test_permessi_e_isolamento(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    corpo = orari("09:02", "09:05", "09:30")
    assert rettifica(amb, g, corpo, h=g.p.h).status_code == 403  # l'operatore no
    conto, h = amb.utente(g.az, A, [g.m.sede])
    h = amb.sede(h, g.m.sede)
    amb.nega(g.az, conto, g.m.d, "operativo.visita.rettificare", g.m.sede)
    for r in (rettifica(amb, g, corpo, h=h), rettifica(amb, g, corpo, "preview", h=h), riapri(amb, g, h=h)):
        assert r.status_code == 403
    altra = azienda_nuova(amb.owner)
    m2 = mondo(amb, altra)
    w = fissa(amb, m2, "11:00", "13:00")
    for r in (rettifica(amb, g, corpo, v=w), rettifica(amb, g, corpo, "preview", v=w), riapri(amb, g, v=w), riapri(amb, g, v=SimpleNamespace(id=uuid.uuid4()))):  # fmt: skip
        assert codice(r, 404) == "risorsa_non_disponibile"
    assert conta(amb, g.az, "visit_execution_correction", "visit_reopen_event") == [0, 0]


def test_due_uffici_insieme_una_sola_rettifica(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    corpi = [orari("09:02", "09:05", f"09:{n}") for n in (20, 21, 22)]
    with ThreadPoolExecutor(4) as pool:
        esiti = [r.status_code for r in pool.map(lambda c: rettifica(amb, g, c), corpi)]
        esiti.append(riapri(amb, g).status_code)
    assert sorted(esiti) == [200, 409, 409, 409]
    assert conta(amb, g.az, "visit_execution_correction") == [1]


def test_l_anteprima_avvisa_delle_visite_sovrapposte(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    fai(amb, g, g.b, "09:46", "09:48", "10:10")
    a = ok(rettifica(amb, g, orari("09:02", "09:05", "09:50"), "preview"))
    [s] = a["overlaps"]
    assert (s["visit_id"], istante(s["arrived_at"])) == (g.b.id, istante(alle("09:46")))
    assert s["service_name"]
    ok(rettifica(amb, g, orari("09:02", "09:05", "09:50")))  # e un avviso, non un divieto


def test_il_giro_in_corso_si_ricalcola_e_quello_finito_no(
    amb: Amb, giro: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    g = giro
    ricalcola(amb, g.m, monkeypatch)
    assert leggi(amb, g.m, g.b)["delay"] is None or leggi(amb, g.m, g.b)["delay"]["state"] == "assorbito"
    quando(amb, g.m, "10:10", g.p)
    ok(rettifica(amb, g, orari("09:02", "09:05", "10:05")))
    [(stato, esito)] = ricalcola(amb, g.m, monkeypatch)
    assert stato == "completato", (stato, esito)
    assert leggi(amb, g.m, g.b)["delay"]["state"] == "orario_mancato"
    # il giorno dopo: gli orari si correggono, ma non si ripianifica niente
    adesso(amb, g.m, istante(alle("10:10")) + timedelta(days=1))
    ok(rettifica(amb, g, orari("09:02", "09:05", "09:55", rev=2)))
    assert amb.righe(g.az, IN_CODA) == []
    assert codice(riapri(amb, g, 3)) == "riapertura_scaduta"


# --- riapertura --------------------------------------------------------------------------------------------------------


def test_ca_hub_022_riaperta_e_chiusa_di_nuovo_conta_una_volta(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    quando(amb, g.m, "09:35", g.p)
    assert ok(riapri(amb, g)) == {"visit_id": g.a.id, "execution_state": "in_corso", "execution_revision": 2}
    x = leggi(amb, g.m, g.a)
    assert x["execution_state"] == "in_corso" and veri(x["execution"]) == [*ore("09:02", "09:05"), None]
    assert istante(x["execution"]["reopened_at"]) == istante(alle("09:35"))
    assert [e["invalidated"] for e in x["execution_events"]] == [False, False, True]
    [m] = x["execution_changes"]
    assert (m["kind"], veri(m["before"]), veri(m["after"])) == (
        "riapertura",
        ore("09:02", "09:05", "09:31"),
        [*ore("09:02", "09:05"), None],
    )
    y = mia(amb, g.p, g.a.id)
    assert y["actions"] == ["fine", "interruzione"]
    [voce] = [v for v in ok(agenda(amb, g.p))["items"] if v["id"] == g.a.id]
    assert voce["execution_state"] == "in_corso" and voce["execution"]["reopened_at"]
    # finche e riaperta la squadra non ne comincia un'altra
    quando(amb, g.m, "09:46", g.p)
    assert codice(registra(amb, g.p, g.b.id, "arrivo")) == "altra_visita_aperta"
    ok(registra(amb, g.p, g.a.id, "fine"))
    x = leggi(amb, g.m, g.a)
    assert x["execution_state"] == "completata" and veri(x["execution"]) == ore("09:02", "09:05", "09:46")
    assert x["execution"]["revision"] == 2
    quadro = ok(amb.client.get(amb.s(g.az, g.m.sede, "dashboard"), headers=g.m.h))
    assert (quadro["visits"]["completed"], quadro["visits"]["in_progress"]) == (1, 0)
    [(attive, chiuse)] = amb.righe(g.az, "SELECT count(*) FILTER (WHERE active), count(*) FILTER (WHERE active AND closed_at IS NOT NULL) FROM visit_execution")  # fmt: skip
    assert (attive, chiuse) == (1, 1)
    # dopo la seconda chiusura si puo ancora correggere e riaprire
    ok(rettifica(amb, g, orari("09:02", "09:05", "09:40", rev=2)))
    ok(riapri(amb, g, 3))
    assert [e["invalidated"] for e in leggi(amb, g.m, g.a)["execution_events"]] == [False, False, True, True]


def test_non_si_riapre_se_la_squadra_e_andata_oltre(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    quando(amb, g.m, "09:46", g.p)
    ok(registra(amb, g.p, g.b.id, "arrivo"))
    assert codice(riapri(amb, g)) == "squadra_gia_oltre"
    ok(registra(amb, g.p, g.b.id, "non_eseguita", reason="paziente_assente"))
    assert codice(riapri(amb, g)) == "squadra_gia_oltre"  # chiusa, ma e successo dopo
    assert conta(amb, g.az, "visit_reopen_event") == [0]


def test_andata_oltre_senza_arrivo_conta_solo_la_visita_subito_dopo(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    quando(amb, g.m, "09:46", g.p)
    ok(registra(amb, g.p, g.c.id, "non_eseguita", reason="paziente_assente"))  # la terza: una telefonata
    prima = ok(riapri(amb, g))
    ok(registra(amb, g.p, g.a.id, "fine"))
    quando(amb, g.m, "09:50", g.p)
    ok(registra(amb, g.p, g.b.id, "non_eseguita", reason="paziente_assente"))  # la seconda: ci sono andati
    assert codice(riapri(amb, g, prima["execution_revision"])) == "squadra_gia_oltre"


def test_andata_oltre_anche_se_la_fine_corretta_cade_dopo_l_arrivo_successivo(
    amb: Amb, giro: SimpleNamespace
) -> None:
    g = giro
    fai(amb, g, g.b, "09:46", "09:48", "10:10")
    ok(rettifica(amb, g, orari("09:02", "09:05", "09:50")))
    assert codice(riapri(amb, g, 2)) == "squadra_gia_oltre"
    assert conta(amb, g.az, "visit_reopen_event") == [0]


def test_il_limite_e_dodici_ore_dal_rientro(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    [(partenza, rientro)] = amb.righe(g.az, "SELECT min(planned_departure), max(planned_return) FROM route_block b "
        "WHERE EXISTS (SELECT 1 FROM visit_role_assignment a WHERE a.route_block_id = b.id AND a.visit_id = %s)", g.a.id)  # fmt: skip
    ore12, minuto = timedelta(hours=12), timedelta(minutes=1)
    adesso(amb, g.m, rientro + ore12 + 2 * minuto)
    assert codice(riapri(amb, g)) == "riapertura_scaduta"

    def con(arrivo: Any, fine: Any, rev: int = 1) -> Any:
        x = {"arrived_at": arrivo.isoformat(), "started_at": alle("09:05"), "ended_at": fine.isoformat()}
        return rettifica(amb, g, {**x, "observed_revision": rev})

    vera = istante(alle("09:02"))
    assert codice(con(vera, rientro + ore12 + minuto), 422) == "orario_lontano_dal_giro"
    assert codice(con(partenza - ore12 - minuto, rientro), 422) == "orario_lontano_dal_giro"
    ok(con(partenza - ore12, rientro + ore12))
    adesso(amb, g.m, rientro + ore12)
    ok(riapri(amb, g, 2))


def test_l_anteprima_dice_altre_visite_serve_anche_il_calendario(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    conto, h = amb.utente(g.az, A, [g.m.sede])
    h = amb.sede(h, g.m.sede)
    corpo = orari("09:02", "09:05", "09:30")
    ok(rettifica(amb, g, corpo, "preview", h=h))
    amb.nega(g.az, conto, g.m.d, "operativo.calendario.consultare", g.m.sede)
    assert rettifica(amb, g, corpo, "preview", h=h).status_code == 403


def test_non_si_riapre_con_il_mezzo_fermo(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    r = fermo(amb, g.m, g.a.veicolo)
    assert r.status_code == 201, r.text
    assert codice(riapri(amb, g)) == "risorse_non_disponibili"
    assert conta(amb, g.az, "visit_reopen_event") == [0]


def test_andata_oltre_conta_anche_piu_di_dodici_ore_dopo(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    fai(amb, g, g.b, "09:46", "09:48", "10:10")
    quando(amb, g.m, "21:55", g.p)
    assert codice(riapri(amb, g)) == "squadra_gia_oltre"


def test_non_si_riapre_con_un_operatore_diventato_assente(amb: Amb, giro: SimpleNamespace) -> None:
    g = giro
    corpo = {"reason_code": "assenza_imprevista"}
    r = amb.client.post(
        amb.s(g.az, g.m.sede, "operators", g.p.op, "unavailability"), headers=g.m.h, json=corpo
    )
    assert r.status_code in (200, 201), r.text
    assert codice(riapri(amb, g)) == "risorse_non_disponibili"


def test_una_fine_di_prima_arrivata_tardi_non_richiude(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=2, posti=2)
    v = fissa(amb, m, "09:00")
    uno, due = (persona(amb, m, o) for o in v.ops)
    rientra(amb, m, "07:00", uno, due)
    guarda(amb, uno, v)
    guarda(amb, due, v)
    g = SimpleNamespace(m=m, az=az, a=v)
    rientra(amb, m, "09:31", uno)
    assert invia(amb, uno, *(fatto(uno, v.id, a, o) for a, o in (("arrivo", "09:02"), ("inizio", "09:05"), ("fine", "09:30")))) == [("applied", None)] * 3  # fmt: skip
    rientra(amb, m, "09:40", uno, due)
    ok(riapri(amb, g))
    # il collega aveva chiuso senza rete la stessa volta: non la richiude, ma forse e quella vera: la guarda l'ufficio.
    assert invia(amb, due, fatto(due, v.id, "fine", "09:33"), fatto(due, v.id, "interruzione", "09:34", reason="ambiente")) == [
        ("conflict", "azione_non_ammessa"), ("conflict", "azione_non_ammessa"),
    ]  # fmt: skip
    assert leggi(amb, m, v)["execution_state"] == "in_corso"
    rientra(amb, m, "10:00", due)
    assert invia(amb, due, fatto(due, v.id, "fine", "09:58")) == [("applied", None)]
    assert veri(leggi(amb, m, v)["execution"]) == ore("09:02", "09:05", "09:58")
