"""Imprevisti, fine turno anticipata, profilo e turni via API (W-APP-007, W-STA-012, W-APP-006; CA-APP-007-01, CA-STA-012-01,
CA-APP-006-01; DEC-163, DEC-164; DoR M08 §8). Sessioni reali, ruolo applicativo, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import logging
import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import agenda, notifiche, rivalutazione, segnalazioni
from tests.parametri_ambiente import A, Amb
from tests.pian_ambiente import GIORNO, conta
from tests.previsioni_ambiente import ricalcola
from tests.test_agenda_api import ok, quando, registra
from tests.test_conflitti_api import impronta, leggi
from tests.test_giri_api import alle, istante
from tests.test_notifiche_api import centro, miei, risolvi
from tests.test_sincronizzazione_api import fatto, giro, invia, rientra  # noqa: F401
from tests.variazioni_ambiente import amb, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db


def segnala(tipo: str, ora: str, **carico: Any) -> dict[str, Any]:
    i = str(uuid.uuid4())
    return {
        "client_event_id": i, "schema_version": 1, "type": tipo, "target_id": i, "occurred_at": alle(ora), "payload": carico,
    }  # fmt: skip


def imprevisto(ora: str, categoria: str = "traffico", **x: Any) -> dict[str, Any]:
    return segnala("incident.reported", ora, category=categoria, **x)


def fine_turno(ora: str, motivo: str = "motivo_personale", **x: Any) -> dict[str, Any]:
    return segnala("shift.ended_early", ora, reason=motivo, **x)


def test_ca_app_007_senza_rete_poi_un_avviso_solo(amb: Amb, giro: SimpleNamespace, caplog: Any) -> None:
    g, p = giro, giro.p
    prima = impronta(amb, g.az)
    c = imprevisto("09:10", "traffico", note="  Strada   chiusa NOTARISERVATA ", visit_id=g.b.id)
    rientra(amb, g.m, "11:00", p)
    with caplog.at_level(logging.DEBUG), ThreadPoolExecutor(3) as pool:
        esiti = [e for [(e, _)] in pool.map(lambda _: invia(amb, p, c), range(3))]
    assert sorted(esiti) == ["applied", "duplicate", "duplicate"]
    [n] = centro(amb, g.m, category="segnalazione")["items"]
    assert (n["code"], n["severity"], n["occurrences"], n["operator_id"]) == (
        "imprevisto_segnalato",
        "urgente",
        1,
        p.op,
    )
    assert n["report"]["reason_code"] == "traffico" and n["report"]["note"] == "Strada chiusa NOTARISERVATA"
    assert istante(n["report"]["occurred_at"]) == istante(alle("09:10"))
    assert istante(n["report"]["received_at"]) == istante(alle("11:00"))
    assert [v["visit_id"] for v in n["visits"]] == [g.b.id]
    # nessun ricalcolo, nessuna visita toccata, nessuna assenza; la nota resta nell'evento
    assert impronta(amb, g.az) == prima and conta(amb, g.az, "operator_unavailability", "tec_job") == [0, 0]
    assert "NOTARISERVATA" not in caplog.text
    [(audit,)] = amb.righe(
        g.az, "SELECT count(*) FROM security_audit_event WHERE action_code = 'segnalazioni.ricevuta'"
    )
    assert audit == 1
    # stesso id, altro contenuto
    assert invia(amb, p, {**c, "payload": {"category": "mezzo"}}) == [("rejected", "evento_duplicato")]
    assert risolvi(amb, g.m, n["id"]).status_code == 200
    assert centro(amb, g.m, category="segnalazione")["items"] == []


def test_segnalazioni_non_valide_e_visita_di_altri(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:00", p)
    assert invia(
        amb, p, segnala("incident.reported", "09:00", category="salute"), segnala("incident.reported", "09:00"),
        imprevisto("09:00", note="x" * 301), segnala("shift.ended_early", "09:00", reason="malattia"),
        imprevisto("09:00", "altro", visit_id=str(uuid.uuid4())),
    ) == [("rejected", "comando_non_valido")] * 4 + [("applied", None)]  # fmt: skip
    # la visita che non e sua non si collega, ma l'imprevisto arriva
    [n] = centro(amb, g.m, category="segnalazione")["items"]
    assert n["visits"] == [] and n["report"]["reason_code"] == "altro"


def test_ca_sta_012_due_visite_residue_avviso_e_proposte_niente_riassegnato(
    amb: Amb, giro: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    g, p = giro, giro.p
    for ora, azione in (("09:00", "arrivo"), ("09:01", "inizio"), ("09:30", "fine")):
        quando(amb, g.m, ora, p)
        ok(registra(amb, p, g.a.id, azione))
    rientra(amb, g.m, "09:32", p)
    prima = impronta(amb, g.az)
    ricalcola(amb, g.m, monkeypatch)
    c = fine_turno("09:32", note="Devo rientrare")
    assert invia(amb, p, c) == [("applied", None)]
    [n] = centro(amb, g.m, category="segnalazione")["items"]
    assert n["code"] == "turno_finito_prima" and n["report"]["reason_code"] == "motivo_personale"
    # un avviso solo per le due visite rimaste, e nessuna e cambiata
    [k] = [
        x
        for x in centro(amb, g.m, category="conflitto")["items"]
        if x["cause_code"] == "assenza_dopo_conferma"
    ]
    assert [v["visit_id"] for v in k["visits"]] == [g.b.id, g.c.id] and k["severity"] == "urgente"
    [(stato, esito)] = ricalcola(amb, g.m, monkeypatch)
    assert (stato, esito["da_sistemare"]) == ("completato", 2) and esito["scenari"] >= 1
    assert impronta(amb, g.az) == prima
    assert leggi(amb, g.m, g.b)["feasibility_state"] == "non_fattibile"
    # la seconda volta non serve
    assert invia(amb, p, c, fine_turno("09:33")) == [("duplicate", None)] * 2
    assert conta(amb, g.az, "operator_unavailability", "operator_operational_event") == [1, 1]
    # l'ufficio vede l'assenza e puo toglierla: era uno sbaglio
    base = ("operators", p.op, "unavailability")
    [u] = ok(amb.client.get(amb.s(g.az, g.m.sede, *base), headers=g.m.h))["items"]
    assert u["reason_code"] == "fine_turno_anticipata" and istante(u["ends_at"]) == istante(alle("18:00"))
    quando(amb, g.m, "09:40", p)
    assert not miei(amb, p)["on_shift"]
    r = amb.client.post(amb.s(g.az, g.m.sede, *base, u["id"], "end"), headers=g.m.h, json={})
    assert r.status_code == 200 and r.json()["state"] == "annullata", r.text
    assert leggi(amb, g.m, g.b)["feasibility_state"] == "fattibile"
    assert not [x for x in centro(amb, g.m)["items"] if x["cause_code"] == "assenza_dopo_conferma"]
    quando(amb, g.m, "09:45", p)
    assert miei(amb, p)["on_shift"]


@pytest.mark.parametrize("caso", ["finito", "revocato", "senza_turno"])
def test_fine_turno_arrivata_tardi_e_solo_una_segnalazione(
    amb: Amb, giro: SimpleNamespace, caso: str
) -> None:
    g, p = giro, giro.p
    prima = impronta(amb, g.az)
    c = fine_turno("07:30" if caso == "senza_turno" else "11:00")
    rientra(amb, g.m, "18:30" if caso == "finito" else "11:30", p)
    if caso == "revocato":
        c["to_review"] = True
    assert invia(amb, p, c) == [("applied", None)]
    [n] = centro(amb, g.m, category="segnalazione")["items"]
    assert n["code"] == "turno_finito_prima" and not n["report"]["operator_absent"]
    assert conta(amb, g.az, "operator_unavailability", "tec_job") == [0, 0]
    assert impronta(amb, g.az) == prima
    [(fine,)] = amb.righe(g.az, "SELECT planned_end FROM operator_operational_event")
    assert (fine is None) == (caso == "senza_turno")


def test_seconda_fine_turno_dopo_che_l_ufficio_aveva_accorciato_l_assenza(
    amb: Amb, giro: SimpleNamespace
) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:32", p)
    with come(amb.owner, g.az.id) as k:  # torna alle 14
        k.execute(
            "INSERT INTO operator_unavailability (tenant_id, site_id, operator_id, period, reason_code, created_by) "
            "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), 'fine_turno_anticipata', %s)",
            (g.az.id, g.m.sede, p.op, alle("09:32"), alle("14:00"), g.m.d),
        )
        k.commit()
    assert invia(amb, p, fine_turno("09:32")) == [("applied", None)]
    [n] = centro(amb, g.m, category="segnalazione")["items"]
    assert n["code"] == "turno_finito_prima"
    [(fine,)] = amb.righe(g.az, "SELECT max(upper(period)) FROM operator_unavailability")
    assert fine == istante(alle("18:00"))
    assert invia(amb, p, fine_turno("09:33")) == [("duplicate", None)]
    # un altro motivo non e un doppione: l'ufficio lo riceve, l'assenza resta una
    assert invia(amb, p, fine_turno("09:34", "mezzo", note="Non parte")) == [("applied", None)]
    assert conta(amb, g.az, "operator_unavailability") == [2]
    due = centro(amb, g.m, category="segnalazione")["items"]
    assert {x["report"]["reason_code"] for x in due} == {"motivo_personale", "mezzo"}
    assert all(x["report"]["operator_absent"] for x in due)


def test_un_guasto_passeggero_non_perde_la_fine_turno(
    amb: Amb, giro: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:32", p)
    c = fine_turno("09:32")

    async def rotta(*_: Any, **__: Any) -> None:
        raise rivalutazione.RivalutazioneFallita("servizio_non_disponibile", None, {g.m.sede})

    with monkeypatch.context() as finto:
        finto.setattr(rivalutazione, "assenza_cambiata", rotta)
        assert invia(amb, p, c) == [("retryable", None)]
    assert conta(amb, g.az, "operator_operational_event", "operator_unavailability") == [0, 0]
    assert invia(amb, p, c) == [("applied", None)]
    assert conta(amb, g.az, "operator_operational_event", "operator_unavailability") == [1, 1]


def test_arrivata_dopo_un_cambio_di_sede_va_alla_sede_di_allora(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    with come(amb.owner, g.az.id) as k:
        k.execute(
            "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, period, approved_by) "
            "VALUES (%s, %s, %s, %s, tstzrange(%s, %s, '[)'), %s)",
            (g.az.id, p.op, g.az.s1, g.az.s2, alle("10:00"), alle("20:00"), g.m.d),
        )
        k.commit()
    rientra(amb, g.m, "10:30", p)
    # senza rete: alle 9 era ancora nella sede 1, la visita e della sede 1; alle 10:20 era gia nella 2
    assert (
        invia(amb, p, imprevisto("09:00"), imprevisto("10:20", "mezzo", visit_id=g.b.id), imprevisto("10:20", "accesso"))
        == [("applied", None)] * 3
    )  # fmt: skip
    dove = dict(amb.righe(g.az, "SELECT structured_reason, site_id::text FROM operator_operational_event"))
    assert dove == {"traffico": str(g.az.s1), "mezzo": str(g.az.s1), "accesso": str(g.az.s2)}
    assert conta(amb, g.az, "notification_recipient") == [0]


def test_una_segnalazione_non_aspetta_le_visite(
    amb: Amb, giro: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "10:10", p)

    async def rotta(*_: Any, **__: Any) -> None:
        raise RuntimeError("guasto")

    monkeypatch.setattr(agenda.ServizioAgenda, "applica", rotta)
    lotto = [fatto(p, g.a.id, "arrivo", "09:02"), fatto(p, g.b.id, "arrivo", "09:46"), imprevisto("09:50", "sicurezza")]  # fmt: skip
    assert [e for e, _ in invia(amb, p, *lotto)] == ["retryable", "dependency_pending", "applied"]
    [n] = centro(amb, g.m, category="segnalazione")["items"]
    assert n["report"]["reason_code"] == "sicurezza"


def test_la_nota_solo_a_chi_vede_il_calendario(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:00", p)
    assert invia(amb, p, imprevisto("09:00", note="NOTARISERVATA")) == [("applied", None)]
    chi, h = amb.utente(g.az, A, [g.m.sede])
    assert "NOTARISERVATA" in str(centro(amb, g.m, h))
    amb.nega(g.az, chi, g.m.d, "operativo.calendario.consultare", g.m.sede)
    x = centro(amb, g.m, h)
    assert x["items"][0]["report"]["note"] is None and "NOTARISERVATA" not in str(x)


def test_chiudere_una_segnalazione_solo_dalla_sua_sede_e_col_permesso(
    amb: Amb, giro: SimpleNamespace
) -> None:
    g, p = giro, giro.p
    rientra(amb, g.m, "09:00", p)
    assert invia(amb, p, imprevisto("09:00")) == [("applied", None)]
    [n] = centro(amb, g.m, category="segnalazione")["items"]
    chi, h = amb.utente(g.az, A, [g.az.s1, g.az.s2])

    def chiudi(sede: Any, da: Any) -> Any:
        return amb.client.post(amb.s(g.az, sede, "notifications", n["id"], "resolve"), headers=da)

    assert chiudi(g.az.s2, amb.sede(h, g.az.s2)).status_code == 404
    amb.nega(g.az, chi, g.m.d, notifiche.CH_NOTIFICHE, g.az.s1)
    assert chiudi(g.az.s1, amb.sede(h, g.az.s1)).status_code == 403
    # l'operatore non tocca gli avvisi dell'ufficio, un'altra azienda nemmeno
    corpo = {"last_at": n["last_at"]}
    assert amb.client.post(f"/api/v1/me/notifications/{n['id']}/read", headers=p.h, json=corpo).status_code == 404  # fmt: skip
    assert [v["state"] for v in centro(amb, g.m, category="segnalazione")["items"]] == ["aperto"]
    assert conta(amb, g.az, "notification_recipient") == [0]


def test_fine_turno_con_una_visita_aperta_si_cercano_solo_le_altre(
    amb: Amb, giro: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il telefono chiede di chiuderla prima; la sede la accetta comunque e non sostituisce chi sta lavorando."""
    g, p = giro, giro.p
    for ora, azione in (("09:00", "arrivo"), ("09:01", "inizio")):
        quando(amb, g.m, ora, p)
        ok(registra(amb, p, g.a.id, azione))
    rientra(amb, g.m, "09:10", p)
    prima = impronta(amb, g.az)
    ricalcola(amb, g.m, monkeypatch)
    assert invia(amb, p, fine_turno("09:10")) == [("applied", None)]
    [(stato, esito)] = ricalcola(amb, g.m, monkeypatch)
    assert (stato, esito["da_sistemare"]) == ("completato", 2) and impronta(amb, g.az) == prima


def test_serve_il_permesso(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    amb.nega(g.az, p.id, g.m.d, segnalazioni.CH_SEGNALA, g.m.sede)
    rientra(amb, g.m, "09:00", p)
    assert invia(amb, p, imprevisto("09:00")) == [("rejected", "permesso_negato")]
    assert conta(amb, g.az, "operator_operational_event", "notification_recipient") == [0, 0]


# --- profilo e turni ---------------------------------------------------------------------------------------------------


def test_ca_app_006_profilo_e_turni_durante_un_trasferimento(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    x = ok(amb.client.get("/api/v1/me/profile", headers=p.h))
    o = x["operator"]
    assert o["code"].startswith("OP") and len(o["qualifications"]) == 1 and o["transfers"] == []
    assert o["main_site"] == o["current_site"] and o["main_site"]["id"] == str(g.m.sede)
    assert not {"vehicle", "stats", "phone", "email"} & (set(x) | set(o))
    with come(amb.owner, g.az.id) as k:
        k.execute(
            "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, period, approved_by) "
            "VALUES (%s, %s, %s, %s, tstzrange(%s, %s, '[)'), %s)",
            (g.az.id, p.op, g.az.s1, g.az.s2, alle("08:00"), alle("20:00"), g.m.d),
        )
        k.commit()
    quando(amb, g.m, "08:30", p)
    o = ok(amb.client.get("/api/v1/me/profile", headers=p.h))["operator"]
    assert o["main_site"]["id"] == str(g.az.s1) and o["current_site"]["id"] == str(g.az.s2)
    [t] = o["transfers"]
    assert t["current"] and istante(t["ends_at"]) == istante(alle("20:00"))
    turni = ok(amb.client.get("/api/v1/me/shifts", headers=p.h, params={"from": GIORNO, "to": GIORNO}))
    [d] = turni["items"]
    assert d["service_date"] == GIORNO and [(s["kind"], istante(s["starts_at"])) for s in d["segments"]] == [("lavoro", istante(alle("08:00")))]  # fmt: skip
    assert turni["absences"] == []
    # tolta oggi: da oggi non c'e piu, come per la pianificazione
    with come(amb.owner, g.az.id) as k:
        k.execute(
            "UPDATE operator_qualification SET valid_to = %s, closed_by = %s WHERE operator_id = %s",
            (GIORNO, g.m.d, p.op),
        )
        k.commit()
    assert ok(amb.client.get("/api/v1/me/profile", headers=p.h))["operator"]["qualifications"] == []


def test_turni_periodo_assenze_e_ruoli(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p

    def turni(da: str, a: str, h: Any = None) -> Any:
        return amb.client.get("/api/v1/me/shifts", headers=h or p.h, params={"from": da, "to": a})

    assert turni("2030-06-01", "2030-07-12").status_code == 200
    assert (
        turni("2030-06-01", "2030-07-13").status_code == 422
        and turni("2030-06-02", "2030-06-01").status_code == 422
    )
    assert turni(GIORNO, GIORNO, g.m.h).status_code == 403
    assert amb.client.get("/api/v1/me/profile", headers=g.m.h).status_code == 403
    r = amb.client.post(
        amb.s(g.az, g.m.sede, "operators", p.op, "unavailability"), headers=g.m.h,
        json={"reason_code": "assenza_imprevista", "starts_at": alle("14:00"), "ends_at": alle("16:00")},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    [a] = ok(turni(GIORNO, GIORNO))["absences"]
    assert set(a) == {"starts_at", "ends_at"} and istante(a["starts_at"]) == istante(alle("14:00"))
    _, h = amb.utente(g.az, "operatore", [g.m.sede])
    assert ok(amb.client.get("/api/v1/me/profile", headers=h))["operator"] is None
    assert ok(turni(GIORNO, GIORNO, h))["items"] == []
