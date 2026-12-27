"""Registrazioni fatte senza rete e badge «Modificata», via API (W-OPS-007, W-ARC-009, W-APP-005, W-APP-009, W-APP-010;
CA-OPS-007-01, CA-ARC-009-01, CA-APP-005-01, CA-APP-009-01; DEC-148…152; DoR M08 §5). Sessioni reali, ruolo applicativo, RLS
FORCE, orologio finto del server. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import json
import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, timedelta
from types import SimpleNamespace
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError

from hcm_backend import agenda as modulo_agenda
from hcm_backend import esecuzione, sincronizzazione, visite
from tests.account_ambiente import Azienda, azienda_nuova
from tests.cataloghi_ambiente import inserisci_voce
from tests.parametri_ambiente import A, Amb, O
from tests.pian_ambiente import GIORNO, conta, mondo
from tests.test_agenda_api import agenda, codice, mia, ok, persona, quando, registra
from tests.test_conflitti_api import impronta, leggi
from tests.test_giri_api import alle, fissa, istante, tre
from tests.test_modifiche_api import altro_operatore, anteprima, applica, posti
from tests.test_urgenze_api import adesso
from tests.variazioni_ambiente import amb, annulla_visita, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
TIPI: dict[str, str] = {v: k for k, v in sincronizzazione.AZIONI.items()}


def telefono(amb: Amb, p: SimpleNamespace, istanza: uuid.UUID | None = None) -> None:
    """Handshake dal telefono di `p`: lega la sessione al dispositivo ed emette il titolo di 24 ore."""
    p.istanza = istanza or getattr(p, "istanza", None) or uuid.uuid4()
    ok(amb.client.post("/api/v1/me/sync/handshake", headers=p.h, json={"app_instance_id": str(p.istanza)}))


def rientra(amb: Amb, m: SimpleNamespace, ora: str, *persone: SimpleNamespace) -> None:
    """A quell'ora i telefoni si ricollegano: nuovo accesso e handshake, come fa l'app prima di ogni invio."""
    quando(amb, m, ora, *persone)
    for p in persone:
        telefono(amb, p)


def fatto(p: SimpleNamespace, visita: str, azione: str, ora: str, **x: Any) -> dict[str, Any]:
    """Il comando che l'app ha messo in coda alle `ora`, con il dettaglio che aveva davanti."""
    base = p.visto[visita]
    carico = {k: x.pop(k) for k in ("reason", "note") if k in x}
    return {
        "client_event_id": str(uuid.uuid4()), "schema_version": 1, "type": TIPI[azione], "target_id": visita,
        "observed_version": base["version"], "agreement_revision": base["agreement_revision"],
        "occurred_at": alle(ora) if len(ora) == 5 else ora, "payload": carico, **x,
    }  # fmt: skip


def invia(amb: Amb, p: SimpleNamespace, *comandi: dict[str, Any]) -> list[tuple[str, str | None]]:
    r = ok(amb.client.post("/api/v1/me/sync/commands", headers=p.h, json={"commands": list(comandi)}))
    assert [x["client_event_id"] for x in r["results"]] == [c["client_event_id"] for c in comandi]
    for x in r["results"]:
        assert (x["conflict_id"] is not None) == (x["outcome"] == "conflict")
    return [(x["outcome"], x["code"]) for x in r["results"]]


def guarda(amb: Amb, p: SimpleNamespace, *visite: SimpleNamespace) -> None:
    p.visto = {v.id: mia(amb, p, v.id) for v in visite}


@pytest.fixture
def giro(amb: Amb, az: Azienda) -> SimpleNamespace:
    """Tre visite (9:00, 9:45, 10:30); alle 7:00 il telefono ha il titolo e ha letto i dettagli, poi resta senza rete."""
    m, visite = tre(amb, az, veicoli=2, operatori=2)
    p = persona(amb, m, visite[0].ops[0])
    rientra(amb, m, "07:00", p)
    guarda(amb, p, *visite)
    return SimpleNamespace(m=m, az=az, p=p, a=visite[0], b=visite[1], c=visite[2])


def conflitti(amb: Amb, g: SimpleNamespace, stato: str = "aperto", h: dict[str, str] | None = None) -> Any:
    return amb.client.get(
        amb.s(g.az, g.m.sede, "sync-conflicts"), headers=h or g.m.h, params={"state": stato}
    )


def controlla(
    amb: Amb, g: SimpleNamespace, i: str, esito: str = "valida", h: dict[str, str] | None = None
) -> Any:
    return amb.client.post(
        amb.s(g.az, g.m.sede, "sync-conflicts", i, "review"), headers=h or g.m.h, json={"resolution": esito}
    )


# --- registrazioni senza rete ------------------------------------------------------------------------------------------


def test_ca_ops_007_una_mattina_senza_rete_arriva_una_volta_sola_con_gli_orari_veri(
    amb: Amb, giro: SimpleNamespace
) -> None:
    g, p = giro, giro.p
    prima = impronta(amb, g.az)
    lotto = [
        fatto(p, g.a.id, "arrivo", "09:02"), fatto(p, g.a.id, "inizio", "09:05"), fatto(p, g.a.id, "fine", "09:31"),
        fatto(p, g.b.id, "arrivo", "09:46"),
        fatto(p, g.b.id, "non_eseguita", "09:55", reason="paziente_assente", note="Citofono muto"),
    ]  # fmt: skip
    rientra(amb, g.m, "12:00", p)
    assert invia(amb, p, *lotto) == [("applied", None)] * 5
    x = mia(amb, p, g.a.id)
    assert x["execution_state"] == "completata"
    assert [istante(x["execution"][k]) for k in ("arrived_at", "started_at", "ended_at")] == [istante(alle(o)) for o in ("09:02", "09:05", "09:31")]  # fmt: skip
    # si vede che sono arrivate dopo
    assert {istante(e["received_at"]) for e in x["execution_events"]} == {istante(alle("12:00"))}
    y = leggi(amb, g.m, g.b)
    assert y["execution_state"] == "non_eseguita" and y["execution_events"][-1]["note"] == "Citofono muto"
    # l'invio ripetuto (risposta persa) non aggiunge niente
    foto = conta(
        amb, g.az, "visit_execution_event", "operational_history_event", "tec_outbox", "sync_conflict"
    )
    assert invia(amb, p, *lotto) == [("duplicate", None)] * 5
    assert conta(amb, g.az, "visit_execution_event", "operational_history_event", "tec_outbox", "sync_conflict") == foto  # fmt: skip
    assert foto[0] == 5 and foto[3] == 0
    assert impronta(amb, g.az) == prima  # accordi, giri e assegnazioni come prima
    [(quanti,)] = amb.righe(
        g.az, "SELECT count(DISTINCT device_id) FROM visit_execution_event WHERE device_id IS NOT NULL"
    )
    assert quanti == 1


def test_stesso_id_con_dati_diversi_e_lotti_insieme(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:10", p)
    c = fatto(p, g.a.id, "arrivo", "09:02")
    with ThreadPoolExecutor(4) as pool:
        esiti = [e for [e] in pool.map(lambda _: invia(amb, p, c), range(4))]
    assert sorted(esiti, key=str) == [("applied", None)] + [("duplicate", None)] * 3
    assert conta(amb, g.az, "visit_execution_event") == [1]
    assert invia(amb, p, {**c, "type": TIPI["inizio"]}) == [("rejected", "evento_duplicato")]
    assert invia(amb, p, {**c, "target_id": g.b.id}) == [("rejected", "evento_duplicato")]
    # vale anche per un conflitto gia conservato, e per la rotta diretta
    k = fatto(p, g.a.id, "fine", "09:08")
    assert invia(amb, p, k, k) == [("conflict", "azione_non_ammessa")] * 2
    assert invia(amb, p, {**k, "target_id": g.b.id}) == [("rejected", "evento_duplicato")]
    assert conta(amb, g.az, "sync_conflict") == [1]


def test_piano_riscritto_intorno_si_applica_e_accordo_cambiato_no(amb: Amb, giro: SimpleNamespace) -> None:
    g, p, m = giro, giro.p, giro.m
    # l'ufficio annulla l'ultima visita: cambia il giro (e la versione della prima), non l'accordo
    assert annulla_visita(amb, m, g.c.id, leggi(amb, m, g.c)["version"]).status_code == 200
    assert leggi(amb, m, g.a)["version"] != p.visto[g.a.id]["version"]
    # la seconda si sposta alle 11:00: accordo nuovo, che il telefono non ha ancora visto
    x = anteprima(amb, m, visit_id=g.b.id, start=alle("11:00"))
    assert applica(amb, m, x, verificata=True).status_code == 200
    rientra(amb, m, "11:30", p)
    assert invia(
        amb, p,
        fatto(p, g.a.id, "arrivo", "09:02"), fatto(p, g.a.id, "non_eseguita", "09:20", reason="paziente_assente"),
        fatto(p, g.b.id, "arrivo", "09:46"), fatto(p, g.c.id, "arrivo", "10:31"),
    ) == [("applied", None), ("applied", None), ("conflict", "visita_cambiata"), ("conflict", "azione_non_ammessa")]  # fmt: skip
    stati = {v.id: leggi(amb, m, v)["execution_state"] for v in (g.a, g.b, g.c)}
    assert stati == {g.a.id: "non_eseguita", g.b.id: "da_eseguire", g.c.id: "non_applicabile"}
    elenco = ok(conflitti(amb, g))
    assert {(k["visit_id"], k["action"]) for k in elenco["items"]} == {(g.b.id, "arrivo"), (g.c.id, "arrivo")}


def test_visita_passata_a_un_altro_si_conserva_e_quella_mai_avuta_no(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=2)
    v, w = fissa(amb, m, "09:00"), fissa(amb, m, "11:00", "13:00")
    p = persona(amb, m, v.ops[0])
    rientra(amb, m, "07:00", p)
    guarda(amb, p, v)
    g = SimpleNamespace(m=m, az=az)
    x = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altro_operatore(m, v)))
    assert applica(amb, m, x).status_code == 200
    rientra(amb, m, "09:30", p)
    mai = {**fatto(p, v.id, "arrivo", "09:01"), "target_id": str(uuid.uuid4())}
    assert invia(amb, p, fatto(p, v.id, "arrivo", "09:01"), mai) == [
        ("conflict", "non_assegnata"),
        ("rejected", "visita_non_disponibile"),
    ]
    altra = azienda_nuova(amb.owner)
    _, h = amb.utente(altra, O, [altra.s1])
    estraneo = SimpleNamespace(h=h, visto=p.visto)
    telefono(amb, estraneo)
    assert invia(amb, estraneo, fatto(p, v.id, "arrivo", "09:01")) == [("rejected", "visita_non_disponibile")]
    assert invia(amb, estraneo, fatto(p, w.id, "arrivo", "09:01") if w.id in p.visto else mai) == [("rejected", "visita_non_disponibile")]  # fmt: skip
    assert len(ok(conflitti(amb, g))["items"]) == 1


def test_due_telefoni_della_squadra_la_stessa_azione_vale_una_volta(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=2, posti=2)
    v = fissa(amb, m, "09:00")
    uno, due = (persona(amb, m, o) for o in v.ops)
    rientra(amb, m, "07:00", uno, due)
    guarda(amb, uno, v)
    guarda(amb, due, v)
    rientra(amb, m, "10:00", uno, due)
    assert invia(amb, uno, fatto(uno, v.id, "arrivo", "09:02"), fatto(uno, v.id, "inizio", "09:05")) == [("applied", None)] * 2  # fmt: skip
    # il collega aveva registrato le stesse cose un po' prima o un po' dopo, e in piu la fine
    assert invia(
        amb, due, fatto(due, v.id, "arrivo", "09:00"), fatto(due, v.id, "inizio", "09:07"), fatto(due, v.id, "fine", "09:30")
    ) == [("duplicate", "gia_registrata"), ("duplicate", "gia_registrata"), ("applied", None)]  # fmt: skip
    # stessa azione ma a un'ora troppo diversa, o un'azione incompatibile: si vede
    assert invia(
        amb, uno, fatto(uno, v.id, "fine", "09:55"), fatto(uno, v.id, "interruzione", "09:29", reason="ambiente")
    ) == [("conflict", "azione_non_ammessa")] * 2  # fmt: skip
    x = mia(amb, uno, v.id)
    assert [(e["event_type"], e["operator_id"]) for e in x["execution_events"]] == [("arrivo", uno.op), ("inizio", uno.op), ("fine", due.op)]  # fmt: skip


def test_ca_ops_004_la_stessa_fine_da_due_strade_e_una_sola_transizione(
    amb: Amb, giro: SimpleNamespace
) -> None:
    """GX-OPS-004: gli eventi della visita sono un flusso solo, qualunque strada prendano per arrivare."""
    g, p = giro, giro.p
    rientra(amb, g.m, "09:00", p)
    for azione in ("arrivo", "inizio"):
        ok(registra(amb, p, g.a.id, azione))  # una alla volta, con la rete
    rientra(amb, g.m, "09:32", p)
    fine = fatto(p, g.a.id, "fine", "09:30")
    assert invia(amb, p, fine) == [("applied", None)]  # dalla coda del telefono
    registri = ("visit_execution_event", "operational_history_event", "tec_job")
    foto = conta(amb, g.az, *registri)
    # un ricalcolo per ogni registrazione, da qualunque strada arrivi
    [(ricalcoli,)] = amb.righe(g.az, "SELECT count(*) FROM tec_job WHERE tipo = 'pianificazione.previsioni'")
    assert ricalcoli == 3
    doppio = ok(registra(amb, p, g.a.id, "fine", client_event_id=fine["client_event_id"]))
    assert doppio["repeated"]
    assert codice(registra(amb, p, g.a.id, "fine")) == "azione_non_ammessa"
    assert invia(amb, p, fine) == [("duplicate", None)]
    # una seconda fine della stessa persona non si applica: la guarda l'ufficio
    assert invia(amb, p, fatto(p, g.a.id, "fine", "09:31")) == [("conflict", "azione_non_ammessa")]
    assert conta(amb, g.az, *registri) == foto  # niente storico e niente ricalcoli in piu
    [(quante,)] = amb.righe(
        g.az, "SELECT count(*) FROM operational_history_event WHERE event_type = 'visita.completata'"
    )
    assert quante == 1
    # telefono e ufficio leggono lo stesso stato, con la stessa ora
    x, y = mia(amb, p, g.a.id), leggi(amb, g.m, g.a)
    assert x["execution_state"] == y["execution_state"] == "completata"
    assert (
        istante(x["execution"]["ended_at"]) == istante(y["execution"]["ended_at"]) == istante(alle("09:30"))
    )


def test_visita_interrotta_senza_rete_arriva_con_motivo_e_un_solo_avviso(
    amb: Amb, giro: SimpleNamespace
) -> None:
    """UA-07 dalla coda del telefono: stato, motivo e avviso sono quelli della registrazione con la rete."""
    g, p = giro, giro.p
    rientra(amb, g.m, "10:00", p)
    fatti = [
        fatto(p, g.a.id, "arrivo", "09:02"),
        fatto(p, g.a.id, "inizio", "09:05"),
        fatto(p, g.a.id, "interruzione", "09:15", reason="ambiente"),
    ]
    assert invia(amb, p, *fatti) == [("applied", None)] * 3
    assert invia(amb, p, *fatti) == [("duplicate", None)] * 3
    x = leggi(amb, g.m, g.a)
    assert x["execution_state"] == "interrotta"
    assert "ambiente" in str(x["execution"])
    avvisi = amb.righe(g.az, "SELECT severity FROM notification WHERE code = 'visita_interrotta'")
    assert [a[0] for a in avvisi] == ["urgente"]


def test_orologi_poco_diversi_si_allineano_e_istanti_impossibili_no(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=2, posti=2)
    v = fissa(amb, m, "09:00")
    uno, due = (persona(amb, m, o) for o in v.ops)
    rientra(amb, m, "07:00", uno, due)
    guarda(amb, uno, v)
    guarda(amb, due, v)
    rientra(amb, m, "09:30", uno, due)
    # prima della partenza del giro; oltre cinque minuti nel futuro
    assert invia(amb, uno, fatto(uno, v.id, "arrivo", "07:30"), fatto(uno, v.id, "arrivo", "09:36")) == [
        ("conflict", "giro_non_partito"),
        ("conflict", "ora_non_valida"),
    ]
    assert invia(amb, uno, fatto(uno, v.id, "arrivo", "09:10")) == [("applied", None)]
    # prima del proprio arrivo di cinque minuti, o di quello del collega di oltre un quarto d'ora: si controlla
    assert invia(amb, uno, fatto(uno, v.id, "inizio", "09:05")) == [("conflict", "ora_non_valida")]
    assert invia(amb, due, fatto(due, v.id, "inizio", "08:54")) == [("conflict", "ora_non_valida")]
    # il collega era arrivato un po' prima: la sua giornata senza rete entra senza avvisi, con l'ordine giusto (DEC-150)
    assert invia(amb, due, fatto(due, v.id, "arrivo", "09:00"), fatto(due, v.id, "inizio", "09:05")) == [
        ("duplicate", "gia_registrata"),
        ("applied", None),
    ]
    # avanti di quattro minuti: vale l'ora di ricezione
    assert invia(amb, due, fatto(due, v.id, "fine", "09:34")) == [("applied", None)]
    x = mia(amb, due, v.id)["execution"]
    assert istante(x["started_at"]) == istante(alle("09:10")) and istante(x["ended_at"]) == istante(
        alle("09:30")
    )


# --- titolo offline e revoche --------------------------------------------------------------------------------------------


def test_fuori_dal_titolo_non_si_applica_salvo_chiudere_la_visita_aperta(
    amb: Amb, giro: SimpleNamespace
) -> None:
    g, p = giro, giro.p
    amb.banco.orologio.ora = istante(alle("09:00")).astimezone(UTC) - timedelta(hours=23)
    # il solo titolo scade alle 10:00 di oggi (preso ieri alle 10:00)
    with come(amb.owner, g.az.id) as c:
        c.execute("ALTER TABLE offline_grant DISABLE TRIGGER USER")
        c.execute("DELETE FROM offline_grant")
        c.execute("ALTER TABLE offline_grant ENABLE TRIGGER USER")
        c.commit()
    quando(amb, g.m, "07:00", p)
    amb.banco.orologio.ora = istante(alle("10:00")).astimezone(UTC) - timedelta(days=1)
    nome = amb.righe(g.az, "SELECT username_normalized FROM account WHERE id = %s", p.id)[0][0]
    p.h = amb.accesso(g.az, nome)
    telefono(amb, p)
    rientra(amb, g.m, "14:00", p)
    assert invia(
        amb, p,
        fatto(p, g.a.id, "arrivo", "09:50"), fatto(p, g.a.id, "inizio", "10:20"), fatto(p, g.a.id, "fine", "11:59"),
        fatto(p, g.b.id, "arrivo", "10:05"),
    ) == [("applied", None), ("applied", None), ("applied", None), ("conflict", "titolo_non_valido")]  # fmt: skip


def test_oltre_due_ore_dalla_scadenza_nemmeno_la_chiusura(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:10", p)
    assert invia(amb, p, fatto(p, g.a.id, "arrivo", "09:02"), fatto(p, g.a.id, "inizio", "09:05")) == [("applied", None)] * 2  # fmt: skip
    # titoli fino alle 9:10 di domani: chiudere alle 11:20 di domani e fuori
    amb.banco.orologio.ora = istante(alle("11:30")).astimezone(UTC) + timedelta(days=1)
    nome = amb.righe(g.az, "SELECT username_normalized FROM account WHERE id = %s", p.id)[0][0]
    p.h = amb.accesso(g.az, nome)
    telefono(amb, p)

    def domani(ora: str) -> str:
        return (istante(alle(ora)) + timedelta(days=1)).isoformat()

    assert invia(amb, p, fatto(p, g.a.id, "fine", domani("11:20"))) == [("conflict", "titolo_non_valido")]
    assert invia(amb, p, fatto(p, g.a.id, "fine", domani("11:05"))) == [("applied", None)]


def test_account_sospeso_nel_frattempo_e_sessione_senza_telefono(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    c = fatto(p, g.a.id, "arrivo", "09:02")
    # senza handshake di questo telefono non si invia niente
    quando(amb, g.m, "09:10", p)
    r = amb.client.post("/api/v1/me/sync/commands", headers=p.h, json={"commands": [c]})
    assert codice(r) == "handshake_richiesto"
    telefono(amb, p)
    # sospeso alle 9:01 e riattivato dopo: cio che dice di aver fatto alle 9:02 lo guarda l'ufficio
    with come(amb.owner, g.az.id) as conn:
        for da, a, ora in (("attivo", "sospeso", "09:01"), ("sospeso", "attivo", "09:05")):
            conn.execute(
                "INSERT INTO account_status_event (tenant_id, account_id, from_status, to_status, reason_code, actor_account_id, "
                "recorded_at, correlation_id) VALUES (%s, %s, %s, %s, 'prova', %s, %s, 'prova')",
                (g.az.id, p.id, da, a, g.m.d, istante(alle(ora))),
            )
        conn.commit()
    assert invia(amb, p, c, fatto(p, g.a.id, "arrivo", "09:06")) == [("conflict", "titolo_non_valido"), ("applied", None)]  # fmt: skip
    # sessione chiusa: 401 per tutto l'invio, la coda resta sul telefono
    with come(amb.owner, g.az.id) as conn:
        conn.execute("UPDATE account SET auth_revision = auth_revision + 1 WHERE id = %s", (p.id,))
        conn.commit()
    r = amb.client.post("/api/v1/me/sync/commands", headers=p.h, json={"commands": [c]})
    assert r.status_code == 401
    # chi non e un Operatore non invia
    r = amb.client.post("/api/v1/me/sync/commands", headers=g.m.h, json={"commands": [c]})
    assert r.status_code == 403


def test_dopo_la_chiusura_dell_accesso_decide_l_ufficio(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    adesso(amb, g.m, istante(alle("09:03")))
    with come(amb.owner, g.az.id) as conn:
        n = conn.execute(
            "UPDATE session SET revoked_at = %s, revoked_reason = 'admin', revoked_by = %s "
            "WHERE account_id = %s AND device_id IS NOT NULL AND revoked_at IS NULL",
            (istante(alle("09:03")), g.m.d, p.id),
        ).rowcount
        conn.commit()
    assert n >= 1
    rientra(amb, g.m, "09:40", p)
    assert invia(amb, p, fatto(p, g.a.id, "arrivo", "09:02"), fatto(p, g.a.id, "inizio", "09:05")) == [
        ("applied", None),
        ("conflict", "titolo_non_valido"),
    ]
    # dopo il nuovo accesso si lavora come prima
    assert invia(amb, p, fatto(p, g.a.id, "inizio", "09:40")) == [("applied", None)]


def test_rimaste_sul_telefono_cancellato_arrivano_all_ufficio_e_non_si_applicano(
    amb: Amb, giro: SimpleNamespace
) -> None:
    g, p = giro, giro.p
    kit, lett = (str(inserisci_voce(amb.owner, g.az.id, "equipment_type", x)) for x in ("KIT", "LET"))
    extra(amb, g, kit)
    extra(amb, g, lett)
    mie = voci(amb, p)
    arrivata = spunta(mie[kit], "disponibile", "07:00")
    assert invia(amb, p, arrivata) == [("applied", None)]
    with come(amb.owner, g.az.id) as conn:
        conn.execute(
            "UPDATE device SET revoked_at = %s, revoked_reason = 'admin' WHERE account_id = %s",
            (istante(alle("09:10")), p.id),
        )
        conn.commit()
    p.istanza = uuid.uuid4()  # dopo la cancellazione il telefono e un dispositivo nuovo (DEC-46)
    rientra(amb, g.m, "10:00", p)
    voce = spunta(mie[lett], "disponibile", "08:00")
    c = fatto(p, g.a.id, "arrivo", "09:02", to_review=True)
    assert invia(amb, p, c, {**voce, "to_review": True}) == [
        ("conflict", "telefono_revocato"),
        ("rejected", "telefono_revocato"),
    ]
    assert invia(amb, p, c, {**arrivata, "to_review": True}) == [
        ("conflict", "telefono_revocato"),
        ("duplicate", None),
    ]
    assert voci(amb, p)[lett]["status"] == "non_controllato"
    [k] = ok(conflitti(amb, g))["items"]
    assert (k["code"], k["execution_state"]) == ("telefono_revocato", "da_eseguire")
    # gia arrivata prima della revoca: si riconosce e non diventa un caso da controllare
    x = fatto(p, g.a.id, "arrivo", "09:59")
    assert invia(amb, p, x) == [("applied", None)]
    assert invia(amb, p, {**x, "to_review": True}) == [("duplicate", None)]


def test_operatore_disattivato_cio_che_ha_fatto_resta_all_ufficio(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:40", p)
    with come(amb.owner, g.az.id) as conn:
        conn.execute("ALTER TABLE operator DISABLE TRIGGER USER")
        conn.execute(
            "UPDATE operator SET status = 'non_attivo', status_reason_code = 'altro' WHERE id = %s", (p.op,)
        )
        conn.execute("ALTER TABLE operator ENABLE TRIGGER USER")
        conn.commit()
    assert invia(amb, p, fatto(p, g.a.id, "arrivo", "09:02")) == [("conflict", "non_assegnata")]
    assert ok(conflitti(amb, g))["items"][0]["operator_id"] == p.op


# --- comandi non validi ed errori passeggeri -----------------------------------------------------------------------------


def test_un_comando_non_valido_non_ferma_gli_altri(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:40", p)
    buono = fatto(p, g.a.id, "arrivo", "09:02")
    assert invia(
        amb, p,
        {**buono, "client_event_id": str(uuid.uuid4()), "type": "visit.teleported"},
        {**buono, "client_event_id": str(uuid.uuid4()), "schema_version": 2},
        fatto(p, g.a.id, "arrivo", "09:01", payload={"latitudine": "1"}),
        fatto(p, g.a.id, "non_eseguita", "09:01"),
        fatto(p, g.a.id, "non_eseguita", "09:01", reason="ambiente"),
        fatto(p, g.a.id, "arrivo", "09:01", payload={"note": "x" * 301}),
        buono,
    ) == [
        ("rejected", "tipo_non_supportato"), ("rejected", "tipo_non_supportato"), ("rejected", "comando_non_valido"),
        ("rejected", "motivo_non_valido"), ("rejected", "motivo_non_valido"), ("rejected", "comando_non_valido"), ("applied", None),
    ]  # fmt: skip
    cattivi: tuple[list[dict[str, Any]], ...] = (
        [],
        [buono] * 51,
        [{**buono, "tenant_id": str(g.az.id)}],
        [{**buono, "occurred_at": "2030-06-03T09:00:00"}],
    )
    for comandi in cattivi:
        corpo = {"commands": comandi}
        assert amb.client.post("/api/v1/me/sync/commands", headers=p.h, json=corpo).status_code == 422


def test_errore_passeggero_ferma_le_visite_dopo_e_si_riprova(
    amb: Amb, giro: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "10:10", p)
    lotto = [
        fatto(p, g.a.id, "arrivo", "09:02"), fatto(p, g.a.id, "non_eseguita", "09:10", reason="altro", note="NOTARISERVATA"),
        fatto(p, g.b.id, "arrivo", "09:46"),
    ]  # fmt: skip
    vera = modulo_agenda.ServizioAgenda.applica

    async def rotta(
        self: Any, conn: Any, attore: Any, op: Any, visita: Any, dati: Any, accaduto: Any = None
    ) -> Any:
        if dati.action == "non_eseguita":
            raise OperationalError("INSERT", {"nota": dati.note}, Exception("connessione persa"))
        return await vera(self, conn, attore, op, visita, dati, accaduto)

    with monkeypatch.context() as mp:
        mp.setattr(modulo_agenda.ServizioAgenda, "applica", rotta)
        assert invia(amb, p, *lotto) == [("applied", None), ("retryable", None), ("dependency_pending", None)]

        # un difetto del codice su un comando: stesso esito, mai un 500 per tutto l'invio
        async def difetto(*_: Any, **__: Any) -> Any:
            raise RuntimeError("NOTARISERVATA")

        mp.setattr(modulo_agenda.ServizioAgenda, "applica", difetto)
        assert invia(amb, p, lotto[1]) == [("retryable", None)]
    antico = {**fatto(p, g.a.id, "arrivo", "09:02"), "occurred_at": "0001-01-01T00:00:00+14:00"}
    assert invia(amb, p, antico) == [("rejected", "ora_non_valida")]
    assert "sync_comando_difetto" in caplog.text
    assert "sync_comando_non_riuscito" in caplog.text and "NOTARISERVATA" not in caplog.text
    assert invia(amb, p, *lotto) == [("duplicate", None), ("applied", None), ("applied", None)]


# --- ufficio ---------------------------------------------------------------------------------------------------------------


def test_l_ufficio_vede_le_registrazioni_da_controllare_e_le_segna_una_volta(
    amb: Amb, giro: SimpleNamespace, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    g, p = giro, giro.p

    def quadro() -> int:
        r = ok(amb.client.get(amb.s(g.az, g.m.sede, "dashboard"), headers=g.m.h))
        return int(r["phone_records_to_check"])

    assert quadro() == 0
    rientra(amb, g.m, "09:40", p)
    assert invia(amb, p, fatto(p, g.a.id, "interruzione", "09:20", reason="altro", note="NOTARISERVATA")) == [("conflict", "azione_non_ammessa")]  # fmt: skip
    assert quadro() == 1
    x = ok(conflitti(amb, g))
    [k] = x["items"]
    assert x["open_count"] == 1 and (k["visit_id"], k["action"], k["code"], k["state"]) == (g.a.id, "interruzione", "azione_non_ammessa", "aperto")  # fmt: skip
    assert (k["note"], k["execution_state"], istante(k["occurred_at"])) == ("NOTARISERVATA", "da_eseguire", istante(alle("09:20")))  # fmt: skip
    assert k["operator_id"] == p.op and k["operator_name"] and k["service_name"]
    # chi non puo rettificare non decide; l'Operatore non vede l'elenco; un'altra sede non trova niente
    ammin, h = amb.utente(g.az, A, [g.m.sede])
    amb.sede(h, g.m.sede)
    amb.nega(g.az, ammin, g.m.d, "operativo.visita.rettificare", g.m.sede)
    altro, h2 = amb.utente(g.az, A, [g.m.sede])
    amb.sede(h2, g.m.sede)
    amb.nega(g.az, altro, g.m.d, visite.CH_CALENDARIO, g.m.sede)
    assert conflitti(amb, g, h=h2).status_code == 403
    assert ok(conflitti(amb, g, h=h))["open_count"] == 1
    assert controlla(amb, g, k["id"], h=h).status_code == 403
    assert controlla(amb, g, k["id"], h=h2).status_code == 403  # chi non puo vederla non la legge decidendo
    assert conflitti(amb, g, h=p.h).status_code in (403, 404, 409)
    assert controlla(amb, g, str(uuid.uuid4())).status_code == 404
    altra = g.az.s2 if g.m.sede == g.az.s1 else g.az.s1
    _, hb = amb.utente(g.az, A, [altra])
    amb.sede(hb, altra)
    via = SimpleNamespace(az=g.az, m=SimpleNamespace(sede=altra, h=hb))
    x = ok(conflitti(amb, via))
    assert (x["items"], x["open_count"]) == ([], 0)
    assert controlla(amb, via, k["id"]).status_code == 404
    assert quadro() == 1
    assert controlla(amb, g, k["id"], "forse").status_code == 422
    prima = impronta(amb, g.az)
    y = ok(controlla(amb, g, k["id"], "non_valida"))
    assert (y["state"], y["resolution"]) == ("controllato", "non_valida") and y["resolved_at"]
    assert codice(controlla(amb, g, k["id"])) == "registrazione_gia_controllata"
    assert ok(conflitti(amb, g))["items"] == [] and quadro() == 0
    assert [z["id"] for z in ok(conflitti(amb, g, "controllato"))["items"]] == [k["id"]]
    assert impronta(amb, g.az) == prima and leggi(amb, g.m, g.a)["execution_state"] == "da_eseguire"
    # la nota resta solo nella riga da controllare
    uscite = capfd.readouterr()
    tutto = uscite.out + uscite.err + caplog.text
    with come(amb.owner, g.az.id) as c:
        for t in ("operational_history_event", "security_audit_event", "tec_outbox"):
            tutto += json.dumps(c.execute(f"SELECT to_jsonb(x) FROM {t} x").fetchall(), default=str)  # noqa: S608
    assert "NOTARISERVATA" not in tutto
    assert "sync.da_controllare" in tutto and "sync.conflitto_controllato" in tutto


def test_una_chiusura_da_controllare_non_blocca_la_visita_dopo(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "12:00", p)
    assert invia(
        amb, p,
        fatto(p, g.a.id, "arrivo", "09:02"), fatto(p, g.a.id, "inizio", "09:30"), fatto(p, g.a.id, "fine", "09:20"),
        fatto(p, g.b.id, "arrivo", "09:46"),
    ) == [("applied", None), ("applied", None), ("conflict", "ora_non_valida"), ("applied", None)]  # fmt: skip


@pytest.mark.parametrize(("giudizio", "esito"), [("valida", ("applied", None)), ("non_valida", ("conflict", "altra_visita_aperta"))])  # fmt: skip
def test_una_visita_alla_volta_dopo_il_giudizio_dell_ufficio(
    amb: Amb, giro: SimpleNamespace, giudizio: str, esito: tuple[str, str | None]
) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "12:00", p)
    # la seconda e aperta: non si arriva alla terza, ma a una cominciata PRIMA si (registrazione rimasta indietro)
    assert invia(amb, p, fatto(p, g.b.id, "arrivo", "09:46"), fatto(p, g.c.id, "arrivo", "10:31")) == [
        ("applied", None),
        ("conflict", "altra_visita_aperta"),
    ]
    assert invia(amb, p, fatto(p, g.a.id, "arrivo", "09:02"), fatto(p, g.a.id, "inizio", "09:05"), fatto(p, g.a.id, "fine", "09:40")) == [("applied", None)] * 3  # fmt: skip
    # chiusa dal telefono con un'ora che non torna: conta il giudizio dell'ufficio
    assert invia(amb, p, fatto(p, g.b.id, "interruzione", "09:30", reason="ambiente")) == [("conflict", "azione_non_ammessa")]  # fmt: skip
    [k] = [x for x in ok(conflitti(amb, g))["items"] if x["visit_id"] == g.b.id]
    ok(controlla(amb, g, k["id"], giudizio))
    assert invia(amb, p, fatto(p, g.c.id, "arrivo", "10:32")) == [esito]


# --- checklist ---------------------------------------------------------------------------------------------------------------


def spunta(voce: dict[str, Any], stato: str, ora: str) -> dict[str, Any]:
    return {
        "client_event_id": str(uuid.uuid4()), "schema_version": 1, "type": "checklist.item_checked",
        "target_id": voce["checklist_id"], "occurred_at": alle(ora), "payload": {"item_id": voce["item_id"], "status": stato},
    }  # fmt: skip


def voci(amb: Amb, p: SimpleNamespace) -> dict[str, Any]:
    r = ok(amb.client.get("/api/v1/me/checklists/daily", headers=p.h, params={"service_date": GIORNO}))
    return {v["equipment_type_id"]: {**v, "checklist_id": c["checklist_id"]} for c in r["checklists"] for v in c["items"]}  # fmt: skip


def extra(amb: Amb, g: SimpleNamespace, tipo: str) -> str:
    r = amb.client.post(
        amb.s(g.az, g.m.sede, "checklists", "extras"), headers=g.m.h,
        json={"operator_id": g.p.op, "service_date": GIORNO, "equipment_type_id": tipo},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def test_ca_app_005_spunte_senza_rete_ed_extra_nuovi_senza_perdere_niente(
    amb: Amb, giro: SimpleNamespace
) -> None:
    g, p = giro, giro.p
    kit, lett = (str(inserisci_voce(amb.owner, g.az.id, "equipment_type", c)) for c in ("KIT", "LET"))
    extra(amb, g, kit)
    v = voci(amb, p)[kit]
    uno, due = spunta(v, "disponibile", "08:00"), spunta(v, "non_disponibile", "08:30")
    extra(amb, g, lett)  # aggiunto dall'ufficio mentre il telefono e senza rete
    rientra(amb, g.m, "12:00", p)
    assert invia(amb, p, uno, due) == [("applied", None)] * 2
    assert invia(amb, p, uno, due) == [("duplicate", None)] * 2
    dopo = voci(amb, p)
    assert set(dopo) == {kit, lett}
    assert (dopo[kit]["status"], istante(dopo[kit]["last_checked_at"])) == (
        "non_disponibile",
        istante(alle("08:30")),
    )
    assert dopo[lett]["status"] == "non_controllato"
    # la mancanza e gia visibile all'ufficio
    e = ok(
        amb.client.get(amb.s(g.az, g.m.sede, "checklists"), headers=g.m.h, params={"service_date": GIORNO})
    )
    assert e["shortages"] == 1
    # lo stesso invio ripetuto mentre il primo e ancora in corso: mai «non valido»
    ultima = spunta(v, "non_disponibile", "08:40")
    with ThreadPoolExecutor(4) as pool:
        esiti = [e for [e] in pool.map(lambda _: invia(amb, p, ultima), range(4))]
    assert sorted(esiti, key=str) == [("applied", None)] + [("duplicate", None)] * 3
    # una spunta piu vecchia di quella presente resta solo nella cronologia
    assert invia(amb, p, spunta(v, "disponibile", "08:10")) == [("duplicate", "spunta_superata")]
    assert voci(amb, p)[kit]["status"] == "non_disponibile"
    assert conta(amb, g.az, "checklist_event") == [4]
    assert invia(amb, p, {**uno, "payload": {"item_id": v["item_id"], "status": "non_disponibile"}}) == [("rejected", "evento_duplicato")]  # fmt: skip


def test_spunte_che_non_si_possono_applicare(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    kit = str(inserisci_voce(amb.owner, g.az.id, "equipment_type", "KIT"))
    i = extra(amb, g, kit)
    v = voci(amb, p)[kit]
    altro = persona(amb, g.m, next(str(o) for o in g.m.ops if str(o) != p.op))
    rientra(amb, g.m, "12:00", p, altro)
    assert invia(amb, altro, spunta(v, "disponibile", "08:00")) == [("rejected", "checklist_non_trovata")]
    # prima che il telefono avesse un titolo; nel futuro; voce inesistente; contenuto sbagliato
    assert invia(
        amb, p, spunta(v, "disponibile", "06:30"), spunta(v, "disponibile", "12:10"),
        spunta({**v, "item_id": str(uuid.uuid4())}, "disponibile", "08:00"), spunta(v, "rotto", "08:00"),
    ) == [("rejected", c) for c in ("titolo_non_valido", "ora_non_valida", "checklist_non_trovata", "comando_non_valido")]  # fmt: skip
    assert (
        amb.client.delete(amb.s(g.az, g.m.sede, "checklists", "extras", i), headers=g.m.h).status_code == 204
    )
    assert invia(amb, p, spunta(v, "disponibile", "08:00")) == [("rejected", "voce_non_pertinente")]
    assert conta(amb, g.az, "checklist_event") == [0]


def test_la_spunta_di_ieri_l_altro_fatta_in_tempo_vale_ancora(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    kit = str(inserisci_voce(amb.owner, g.az.id, "equipment_type", "KIT"))
    extra(amb, g, kit)
    v = voci(amb, p)[kit]
    amb.banco.orologio.ora = istante(alle("12:00")).astimezone(UTC) + timedelta(days=3)
    nome = amb.righe(g.az, "SELECT username_normalized FROM account WHERE id = %s", p.id)[0][0]
    p.h = amb.accesso(g.az, nome)
    telefono(amb, p)
    assert invia(amb, p, spunta(v, "non_disponibile", "08:00")) == [("applied", None)]
    e = ok(
        amb.client.get(
            amb.s(g.az, g.m.sede, "checklists"), headers=_direzione(amb, g), params={"service_date": GIORNO}
        )
    )
    assert e["shortages"] == 1


def _direzione(amb: Amb, g: SimpleNamespace) -> dict[str, str]:
    adesso(amb, g.m, amb.banco.orologio.ora)
    return dict(g.m.h)


# --- badge «Modificata» ------------------------------------------------------------------------------------------------------


def test_ca_app_009_modificata_finche_non_si_apre_il_dettaglio(amb: Amb, giro: SimpleNamespace) -> None:
    g, p, m = giro, giro.p, giro.m

    def segni() -> dict[str, bool]:
        return {v["id"]: v["modified"] for v in ok(agenda(amb, p))["items"]}

    def apri(visita: str, impronta_: str | None = None) -> Any:
        rev = impronta_ or mia(amb, p, visita)["revision"]
        return amb.client.post(
            f"/api/v1/me/visits/{visita}/detail-opened", headers=p.h, json={"revision": rev}
        )

    # la prima volta sono nuove, non modificate
    assert segni() == {g.a.id: False, g.b.id: False, g.c.id: False}
    vecchia = mia(amb, p, g.c.id)["revision"]
    x = anteprima(amb, m, visit_id=g.c.id, start=alle("11:00"))
    assert applica(amb, m, x, verificata=True).status_code == 200
    # solo quella spostata, anche se la versione delle altre e cambiata; leggere non basta a togliere il segno
    assert segni() == {g.a.id: False, g.b.id: False, g.c.id: True}
    assert mia(amb, p, g.c.id)["modified"] is True and segni()[g.c.id] is True
    # il telefono aveva aperto la versione di prima: il segno resta
    assert codice(apri(g.c.id, vecchia)) == "visita_cambiata"
    assert segni()[g.c.id] is True
    assert apri(g.c.id).status_code == 204
    assert segni()[g.c.id] is False and mia(amb, p, g.c.id)["modified"] is False
    # una nuova modifica lo riaccende
    x = anteprima(amb, m, visit_id=g.c.id, start=alle("11:15"))
    assert applica(amb, m, x, verificata=True).status_code == 200
    assert segni()[g.c.id] is True
    # registrare sul posto non e una modifica
    quando(amb, m, "09:01", p)
    ok(registra(amb, p, g.a.id, "arrivo"))
    assert segni()[g.a.id] is False
    # solo le proprie visite, solo un Operatore
    collega = persona(amb, m, next(str(o) for o in m.ops if str(o) != p.op))
    r = amb.client.post(
        f"/api/v1/me/visits/{g.c.id}/detail-opened", headers=collega.h, json={"revision": vecchia}
    )
    assert r.status_code == 404
    r = amb.client.post(f"/api/v1/me/visits/{g.c.id}/detail-opened", headers=m.h, json={"revision": vecchia})
    assert r.status_code == 403
    assert apri(g.c.id, "non-valida").status_code == 422


def test_dettaglio_dice_fino_a_quando_si_registra(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    v = p.visto[g.a.id]
    rientro = istante(leggi(amb, g.m, g.a)["route_block"]["planned_return"])
    assert istante(v["actions_until"]) == rientro + esecuzione.SCADENZA_APERTURA
    assert v["agreement_revision"] == 1 and date.fromisoformat(v["service_date"])
    amb.nega(g.az, p.id, g.m.d, "operativo.esecuzione.confermare", g.m.sede)
    assert mia(amb, p, g.a.id)["actions_until"] is None


def test_dec_153_il_ricalcolo_parte_a_transazione_conclusa_una_volta_per_registrazione(
    amb: Amb, az: Azienda, giro: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    g, p = giro, giro.p
    visti: list[uuid.UUID] = []

    def segna(_: Any, tenant: uuid.UUID, eventi: Any) -> None:
        for e in eventi:  # da un'altra connessione: se si vede, la transazione e conclusa
            assert amb.righe(az, "SELECT 1 FROM visit_execution_event WHERE id = %s", e) == [(1,)]
            visti.append(e)

    monkeypatch.setattr(modulo_agenda.ServizioAgenda, "ricalcola", segna)
    rientra(amb, g.m, "10:00", p)
    comandi = [
        fatto(p, g.a.id, x, o) for x, o in (("arrivo", "09:00"), ("inizio", "09:05"), ("fine", "09:40"))
    ]
    invia(amb, p, *comandi)
    invia(amb, p, *comandi)  # la risposta si era persa
    lavori = amb.righe(az, "SELECT id FROM tec_job WHERE tipo = 'pianificazione.previsioni'")
    assert len(visti) == 3 and {r[0] for r in lavori} == set(visti)
