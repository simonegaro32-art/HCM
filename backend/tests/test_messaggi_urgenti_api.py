"""Messaggi urgenti, riassegnazione, presenza dell'ufficio e riepilogo via API (W-CHT-004…007; CA-CHT-004-01…CA-CHT-007-01, SC-03-21,
GX-CHT-004, GX-CHT-007; DEC-175…177; DoR M09 §5). Sessioni reali, ruolo applicativo, RLS FORCE, orologio finto. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import logging
import time
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from sqlalchemy import text

from hcm_backend import messaggi, riesame_job, urgenze_chat
from tests.account_ambiente import azienda_nuova
from tests.parametri_ambiente import Amb, D
from tests.test_agenda_api import codice, ok
from tests.test_conflitti_api import impronta
from tests.test_giri_api import alle, istante
from tests.test_messaggi_api import base, chat, elenco, mia, mie, rientro, ufficio  # noqa: F401
from tests.test_riesame_api import dsn
from tests.test_sincronizzazione_api import invia
from tests.variazioni_ambiente import amb, az  # noqa: F401

pytestmark = pytest.mark.db


def urgente(sede: Any, testo: str = "La porta e chiusa e non risponde nessuno", **x: Any) -> dict[str, Any]:
    c = chat(sede, testo, **x)
    c["payload"]["urgent"] = "true"
    return c


def segnale(amb: Amb, b: SimpleNamespace, u: SimpleNamespace, fermo: int = 0, **x: Any) -> Any:
    return amb.client.put(
        amb.s(b.az, b.m.sede, "admin-presence", "self"), headers=u.h, json={"idle_seconds": fermo, **x}
    )


def urgenze(amb: Amb, b: SimpleNamespace, u: SimpleNamespace, stato: str = "aperte") -> dict[str, Any]:
    return ok(
        amb.client.get(amb.s(b.az, b.m.sede, "chat", "urgent-cases"), headers=u.h, params={"state": stato})
    )


def agisci(amb: Amb, b: SimpleNamespace, u: SimpleNamespace, k: dict[str, Any], cosa: str, **x: Any) -> Any:
    return amb.client.post(
        amb.s(b.az, b.m.sede, "chat", "urgent-cases", k["id"], cosa),
        headers=u.h,
        json={"version": k["version"], **x},
    )


def nome(amb: Amb, b: SimpleNamespace, u: SimpleNamespace) -> str:
    return str(amb.righe(b.az, "SELECT display_name FROM account WHERE id = %s", u.id)[0][0])


def del_telefono(amb: Amb, p: SimpleNamespace) -> dict[str, Any]:
    return dict(mie(amb, p)["items"][0]["urgent_cases"][0])


def aperto(amb: Amb, b: SimpleNamespace, *presenti: SimpleNamespace) -> dict[str, Any]:
    """Un'urgenza in attesa, con queste persone dell'ufficio davanti all'hub."""
    for u in presenti:
        ok(segnale(amb, b, u))
    assert invia(amb, b.p, urgente(b.m.sede)) == [("applied", None)]
    [k] = urgenze(amb, b, b.anna)["items"]
    return dict(k)


def avviso(amb: Amb, b: SimpleNamespace, u: SimpleNamespace, stato: str = "aperto") -> list[dict[str, Any]]:
    r = ok(
        amb.client.get(
            f"/api/v1/tenants/{b.az.id}/notifications",
            headers=u.h,
            params={"category": "messaggio", "state": stato},
        )
    )
    return list(r["items"])


def insieme(amb: Amb, b: SimpleNamespace, *azioni: Callable[[], Any]) -> list[Any]:
    """Le azioni partono in ordine e restano tutte ferme nel database su un blocco, poi si liberano insieme."""
    with ThreadPoolExecutor(len(azioni)) as pool:
        with psycopg.connect(amb.owner, autocommit=True) as guarda, psycopg.connect(amb.owner) as fila:
            fila.execute(
                "SELECT pg_advisory_xact_lock(hashtextextended('urgenze:' || %s, 0))", (str(b.az.id),)
            )
            corse = []
            for n, azione in enumerate(azioni, 1):
                corse.append(pool.submit(azione))
                fine = time.monotonic() + 20
                while True:
                    r = guarda.execute(
                        "SELECT count(DISTINCT pid) FROM pg_locks WHERE NOT granted AND pid IN "
                        "(SELECT pid FROM pg_stat_activity WHERE datname = current_database())"
                    ).fetchone()
                    if r is not None and r[0] >= n:
                        break
                    assert time.monotonic() < fine and not corse[-1].done(), "non e arrivata al blocco"
                    time.sleep(0.05)
        return [c.result(20) for c in corse]


def test_ca_cht_004_due_insieme_un_solo_responsabile_e_l_operatore_vede_chi_e_come_finisce(
    amb: Amb, base: SimpleNamespace, caplog: Any, capsys: Any
) -> None:
    b = base
    prima = impronta(amb, b.az)
    capsys.readouterr()
    for u in (b.anna, b.bruno):
        assert ok(segnale(amb, b, u)) == {"available": True, "unavailable": False}
    c = urgente(b.m.sede, "TESTORISERVATO porta chiusa")
    assert [e for e, _ in invia(amb, b.p, c)] == ["applied"]
    assert [e for e, _ in invia(amb, b.p, c)] == ["duplicate"]
    # lo stesso invio senza «urgente» non e lo stesso messaggio
    assert invia(amb, b.p, {**c, "payload": {**c["payload"], "urgent": "false"}}) == [
        ("rejected", "evento_duplicato")
    ]
    x = urgenze(amb, b, b.anna)
    [k] = x["items"]
    assert (k["state"], k["assigned_name"], x["waiting_count"], x["mine_count"]) == ("in_attesa", None, 1, 0)
    assert k["operator_id"] == b.p.op and k["preview"].startswith("TESTORISERVATO")
    assert {p["account_id"] for p in x["people"]} == {str(b.anna.id), str(b.bruno.id)}
    [msg] = ok(mia(amb, b.p, k["conversation_id"]))["items"]
    assert msg["urgent"]["state"] == "in_attesa" and del_telefono(amb, b.p)["message_id"] == msg["id"]
    [n] = avviso(amb, b, b.anna)
    assert (n["code"], n["severity"], n["read"]) == ("messaggio_urgente", "urgente", False)
    esiti = insieme(amb, b, *(partial(agisci, amb, b, u, k, "claim") for u in (b.anna, b.bruno)))
    assert sorted(r.status_code for r in esiti) == [200, 409]
    vince, perde = (b.anna, b.bruno) if esiti[0].status_code == 200 else (b.bruno, b.anna)
    assert codice(esiti[1 if vince is b.anna else 0], 409) == "urgenza_gia_presa"
    preso = next(r for r in esiti if r.status_code == 200).json()
    assert preso["assigned_to_me"] and preso["assigned_name"] == nome(amb, b, vince)
    assert not preso["passed_to_me"]
    assert ok(agisci(amb, b, vince, k, "claim"))["version"] == preso["version"]  # ripetuto: come prima
    t = del_telefono(amb, b.p)
    assert (t["state"], t["assigned_name"], t["assigned_to_me"]) == ("in_carico", nome(amb, b, vince), False)
    [n] = avviso(amb, b, b.anna)
    assert (n["severity"], n["occurrences"]) == ("importante", 1)
    # la risolve solo chi l'ha in carico, dicendo com'e finita
    assert codice(agisci(amb, b, perde, preso, "resolve", outcome="x"), 409) == "urgenza_non_in_carico"
    for vuoto in ("", "   ", "x" * 501, "x\x00"):
        assert agisci(amb, b, vince, preso, "resolve", outcome=vuoto).status_code == 422
    assert codice(agisci(amb, b, vince, k, "resolve", outcome="x"), 409) == "urgenza_cambiata"
    fine = ok(agisci(amb, b, vince, preso, "resolve", outcome=" ESITORISERVATO sentito il figlio "))
    assert fine["state"] == "risolta" and fine["outcome"] == "ESITORISERVATO sentito il figlio"
    assert [h["kind"] for h in fine["history"]] == ["aperta", "presa", "risolta"]
    ripetuto = agisci(amb, b, vince, preso, "resolve", outcome="ESITORISERVATO sentito il figlio")
    assert ok(ripetuto)["version"] == fine["version"]
    assert codice(agisci(amb, b, vince, preso, "resolve", outcome="altro"), 409) == "urgenza_gia_risolta"
    assert codice(agisci(amb, b, perde, fine, "claim"), 409) == "urgenza_gia_risolta"
    chi = {"to_account_id": str(perde.id)}
    assert codice(agisci(amb, b, vince, fine, "reassign", **chi), 409) == "urgenza_gia_risolta"
    t = del_telefono(amb, b.p)
    assert (t["state"], t["outcome"]) == ("risolta", "ESITORISERVATO sentito il figlio")
    assert t["assigned_name"] == nome(amb, b, vince)
    [msg] = ok(mia(amb, b.p, k["conversation_id"]))["items"]
    assert msg["urgent"]["state"] == "risolta"
    assert avviso(amb, b, b.anna) == [] and len(avviso(amb, b, b.anna, "risolto")) == 1
    assert urgenze(amb, b, b.anna)["items"] == []
    assert [y["id"] for y in urgenze(amb, b, b.anna, "risolte")["items"]] == [k["id"]]
    assert impronta(amb, b.az) == prima  # nessuna visita, nessun giro toccato
    # presa e risolta restano nel registro, i testi no
    [(azioni,)] = amb.righe(
        b.az,
        "SELECT array_agg(action_code ORDER BY action_code) FROM security_audit_event WHERE target_ref = %s AND outcome = 'consentito'",
        k["id"],
    )
    assert azioni == [urgenze_chat.A_PRENDI, urgenze_chat.A_RISOLVI]
    usciti = capsys.readouterr()
    for riservato in ("TESTORISERVATO", "ESITORISERVATO"):
        assert riservato not in usciti.out + usciti.err + caplog.text
        for tabella in ("security_audit_event", "tec_outbox", "notification"):
            sql = f"SELECT count(*) FROM {tabella} t WHERE t::text LIKE '%%{riservato}%%'"  # noqa: S608
            assert amb.righe(b.az, sql) == [(0,)]


def test_ca_cht_005_chi_non_e_piu_disponibile_la_lascia_a_un_collega_o_resta_aperta(
    amb: Amb, base: SimpleNamespace
) -> None:
    b = base
    k = ok(agisci(amb, b, b.anna, aperto(amb, b, b.anna, b.bruno), "claim"))
    # Anna dice «non disponibile»: passa subito a Bruno, e Anna resta collegata (CA-CHT-006-01)
    assert ok(segnale(amb, b, b.anna, unavailable=True)) == {"available": False, "unavailable": True}
    [x] = urgenze(amb, b, b.bruno)["items"]
    assert x["assigned_to_me"] and x["passed_to_me"] and x["state"] == "in_carico"
    assert (x["history"][-1]["kind"], x["history"][-1]["by_name"]) == ("passata_da_sola", None)
    assert del_telefono(amb, b.p)["assigned_name"] == nome(amb, b, b.bruno)
    [n] = avviso(amb, b, b.bruno)
    assert (n["code"], n["severity"], n["read"]) == ("urgenza_passata", "importante", False)
    e = urgenze(amb, b, b.anna)
    assert [p["account_id"] for p in e["people"]] == [str(b.bruno.id)] and e["me"]["unavailable"]
    # si corregge a mano solo verso chi c'e
    chi = {"to_account_id": str(b.anna.id)}
    assert codice(agisci(amb, b, b.bruno, x, "reassign", **chi), 409) == "collega_non_disponibile"
    assert codice(agisci(amb, b, b.anna, x, "reassign", **chi), 409) == "non_disponibile"
    ignoto = {"to_account_id": str(uuid.uuid4())}
    assert codice(agisci(amb, b, b.bruno, x, "reassign", **ignoto), 409) == "collega_non_disponibile"
    # anche Bruno se ne va: nessun altro. Resta aperta, senza responsabile, e si segnala (SC-03-21)
    ok(segnale(amb, b, b.bruno, unavailable=True))
    [x] = urgenze(amb, b, b.anna)["items"]
    assert (x["state"], x["assigned_name"], x["left_without"]) == ("in_attesa", None, True)
    assert del_telefono(amb, b.p)["state"] == "in_attesa"
    [n] = avviso(amb, b, b.anna)
    assert (n["code"], n["severity"], n["read"]) == ("urgenza_senza_responsabile", "urgente", False)
    assert codice(agisci(amb, b, b.anna, x, "claim"), 409) == "non_disponibile"
    # chi torna disponibile non se la trova addosso: la prende lui
    assert ok(segnale(amb, b, b.anna, unavailable=False))["available"]
    [x] = urgenze(amb, b, b.anna)["items"]
    assert x["state"] == "in_attesa"
    assert codice(agisci(amb, b, b.anna, k, "claim"), 409) == "urgenza_cambiata"
    x = ok(agisci(amb, b, b.anna, x, "claim"))
    # a mano: il collega torna e Anna gliela passa
    ok(segnale(amb, b, b.bruno, unavailable=False))
    x = ok(agisci(amb, b, b.anna, x, "reassign", to_account_id=str(b.bruno.id)))
    assert x["assigned_name"] == nome(amb, b, b.bruno) and not x["assigned_to_me"]
    [x] = urgenze(amb, b, b.bruno)["items"]
    assert x["passed_to_me"]
    x = ok(agisci(amb, b, b.anna, x, "reassign", to_account_id=str(b.anna.id)))  # se la riprende
    assert x["assigned_to_me"] and not x["passed_to_me"]
    assert [h["kind"] for h in x["history"]] == [
        "aperta", "presa", "passata_da_sola", "rimasta_senza", "presa", "passata", "passata",
    ]  # fmt: skip


def test_ca_cht_006_inattivita_hub_chiuso_e_cambio_di_sede(
    amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    b = base
    k = aperto(amb, b, b.anna)
    ok(agisci(amb, b, b.anna, k, "claim"))
    # inattiva oltre la soglia, con l'hub aperto e l'accesso valido
    assert not ok(segnale(amb, b, b.bruno, 11 * 60))["available"]
    assert urgenze(amb, b, b.bruno)["me"] == {"available": False, "unavailable": False}
    assert ok(segnale(amb, b, b.bruno, 9 * 60))["available"]
    # il segnale piu vecchio di un'altra finestra non toglie l'attivita di questa
    assert ok(segnale(amb, b, b.bruno, 3600))["available"]
    # Anna chiude l'hub senza dire niente: dopo tre minuti la passa il controllo di ogni minuto
    amb.righe(
        b.az,
        "UPDATE office_presence SET heartbeat_at = heartbeat_at - interval '4 minutes', active_at = active_at - interval '4 minutes' "
        "WHERE account_id = %s RETURNING 1",
        b.anna.id,
    )
    vere, contate = riesame_job._urgenze, []

    async def conta(*args: Any) -> int:
        contate.append(await vere(*args))
        return contate[-1]

    monkeypatch.setattr(riesame_job, "_urgenze", conta)
    for _ in range(2):
        riesame_job.programma_azienda(dsn(amb), b.az.id, istante(alle("08:00")))
    assert contate == [1, 0]
    [x] = urgenze(amb, b, b.bruno)["items"]
    assert x["assigned_to_me"] and x["history"][-1]["kind"] == "passata_da_sola"
    assert urgenze(amb, b, b.anna)["me"]["available"] is False  # e collegata, ma non davanti
    # un'altra sessione con la sede cambiata non conta come presenza qui
    ok(segnale(amb, b, b.anna))
    amb.righe(b.az, "UPDATE session SET context_site_id = NULL WHERE account_id = %s RETURNING 1", b.bruno.id)
    ok(segnale(amb, b, b.anna))
    [x] = urgenze(amb, b, b.anna)["items"]
    assert x["assigned_to_me"] and x["passed_to_me"]


def test_segnale_e_presa_in_carico_insieme_non_si_aspettano_a_vicenda(
    amb: Amb, base: SimpleNamespace
) -> None:
    """Il clic su «Prendi in carico» manda anche il segnale dell'hub, che puo dover riassegnare un'altra urgenza."""
    b = base
    ok(agisci(amb, b, b.bruno, aperto(amb, b, b.anna, b.bruno), "claim"))
    assert invia(amb, b.p, urgente(b.m.sede)) == [("applied", None)]
    k = next(x for x in urgenze(amb, b, b.anna)["items"] if x["state"] == "in_attesa")
    # Bruno non c'e piu, e nessuno se n'e ancora accorto
    assert amb.righe(
        b.az,
        "INSERT INTO office_availability (tenant_id, account_id, unavailable) VALUES (%s, %s, true) RETURNING 1",
        b.az.id,
        b.bruno.id,
    )
    presa, battito = insieme(
        amb, b, lambda: agisci(amb, b, b.anna, k, "claim"), lambda: segnale(amb, b, b.anna)
    )
    assert (presa.status_code, battito.status_code) == (200, 200)
    stati = {x["id"]: (x["state"], x["assigned_to_me"]) for x in urgenze(amb, b, b.anna)["items"]}
    assert list(stati.values()) == [("in_carico", True)] * 2


def test_passa_da_sola_solo_a_un_amministrativo_che_puo_e_a_chi_ne_ha_meno(
    amb: Amb, base: SimpleNamespace
) -> None:
    b = base
    direzione, negato, altrove = (
        ufficio(amb, b.m, D),
        ufficio(amb, b.m),
        ufficio(amb, b.m, sedi=[b.az.s2]),
    )
    carla = ufficio(amb, b.m)
    # senza il permesso di gestirle non risulta disponibile e non puo prenderle
    amb.righe(
        b.az,
        "INSERT INTO permission_exception (tenant_id, account_id, permission_key, effect, granted_by) VALUES (%s, %s, %s, 'deny', %s) RETURNING 1",
        b.az.id, negato.id, urgenze_chat.CH_GESTIRE, b.m.d,
    )  # fmt: skip
    k = aperto(amb, b, b.anna, b.bruno, carla, direzione)
    codice(segnale(amb, b, negato), 403)
    codice(agisci(amb, b, negato, k, "claim"), 403)
    assert not urgenze(amb, b, negato)["can_manage"]
    r = amb.client.put(
        amb.s(b.az, b.az.s2, "admin-presence", "self"), headers=altrove.h, json={"idle_seconds": 0}
    )
    assert ok(r)["available"]
    # davanti all'hub quando ha perso il permesso: non conta piu
    tolto = ufficio(amb, b.m)
    ok(segnale(amb, b, tolto))
    amb.nega(b.az, tolto.id, b.m.d, messaggi.CH_CANALE, b.m.sede)
    assert str(tolto.id) not in {p["account_id"] for p in urgenze(amb, b, b.anna)["people"]}
    # uno ne ha gia una: quella di Anna va all'altro, mai alla Direzione ne a chi non puo. A parita verrebbe prima l'id piu basso
    pieno, libero = sorted((b.bruno, carla), key=lambda u: str(u.id))
    ok(agisci(amb, b, pieno, k, "claim"))
    assert [e for e, _ in invia(amb, b.q, urgente(b.m.sede))] == ["applied"]
    due = next(x for x in urgenze(amb, b, b.anna)["items"] if x["state"] == "in_attesa")
    ok(agisci(amb, b, b.anna, due, "claim"))
    ok(segnale(amb, b, b.anna, unavailable=True))
    x = next(x for x in urgenze(amb, b, libero)["items"] if x["id"] == due["id"])
    assert x["assigned_to_me"]
    ok(segnale(amb, b, b.bruno, unavailable=True))
    ok(segnale(amb, b, carla, unavailable=True))
    aperte = urgenze(amb, b, direzione)
    assert {y["state"] for y in aperte["items"]} == {"in_attesa"} and aperte["waiting_count"] == 2
    # la Direzione puo occuparsene, se lo sceglie
    ok(agisci(amb, b, direzione, aperte["items"][0], "claim"))


def test_chi_puo_segnare_urgente_e_dove(amb: Amb, base: SimpleNamespace) -> None:
    b, s = base, base.m.sede
    assert mie(amb, b.p)["can_mark_urgent"]
    c = chat(s, "solo per te", b.anna.id)
    c["payload"]["urgent"] = "true"
    assert [e for e, _ in invia(amb, b.p, c)] == ["rejected"]  # l'urgenza va a tutto l'ufficio
    corpo = {"kind": "sede", "operator_id": b.p.op, "body": "x", "client_message_id": str(uuid.uuid4()), "urgent": True}  # fmt: skip
    r = amb.client.post(amb.s(b.az, s, "conversations", "messages"), headers=b.anna.h, json=corpo)
    assert r.status_code == 422  # l'ufficio non segna urgente
    amb.righe(
        b.az,
        "INSERT INTO permission_exception (tenant_id, account_id, permission_key, effect, granted_by) VALUES (%s, %s, %s, 'deny', %s) RETURNING 1",
        b.az.id, b.p.id, "operativo.comunicazioni.urgente_marcare", b.m.d,
    )  # fmt: skip
    assert not mie(amb, b.p)["can_mark_urgent"]
    assert invia(amb, b.p, urgente(s)) == [("rejected", "permesso_negato")]
    assert invia(amb, b.p, chat(s, "normale")) == [("applied", None)]
    assert urgenze(amb, b, b.anna)["items"] == []
    [k] = mie(amb, b.p)["items"]
    assert k["urgent_cases"] == [] and ok(mia(amb, b.p, k["id"]))["items"][0]["urgent"] is None


def test_una_sessione_che_non_vale_piu_non_conta_come_presente(amb: Amb, base: SimpleNamespace) -> None:
    """Azzerato il secondo fattore o ridotto un permesso, la sessione non vale anche se non e revocata."""
    b = base
    k = ok(agisci(amb, b, b.bruno, aperto(amb, b, b.anna, b.bruno), "claim"))
    sql = "UPDATE account SET auth_revision = auth_revision + 1 WHERE id = %s RETURNING 1"
    assert amb.righe(b.az, sql, b.bruno.id)
    r = agisci(amb, b, b.anna, k, "reassign", to_account_id=str(b.bruno.id))
    assert r.status_code == 200 and r.json()["version"] == k["version"]  # ce l'ha gia: nessun cambio
    ok(segnale(amb, b, b.anna))
    x = urgenze(amb, b, b.anna)
    assert [p["me"] for p in x["people"]] == [True] and x["items"][0]["passed_to_me"]


def test_chi_non_legge_il_canale_non_sa_che_c_e_un_urgenza(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    aperto(amb, b, b.anna)
    amb.nega(b.az, b.bruno.id, amb.utente(b.az, D, [b.m.sede])[0], messaggi.CH_CANALE, b.m.sede)
    assert len(avviso(amb, b, b.anna)) == 1 and avviso(amb, b, b.bruno) == []
    centro = ok(amb.client.get(f"/api/v1/tenants/{b.az.id}/notifications", headers=b.bruno.h))
    assert centro["open_count"] == centro["unread_count"] == centro["urgent_count"] == 0
    r = amb.client.get(amb.s(b.az, b.m.sede, "chat", "urgent-cases"), headers=b.bruno.h)
    assert codice(r, 403) == "non_consentito"
    q = ok(amb.client.get(amb.s(b.az, b.m.sede, "chat", "dashboard"), headers=b.bruno.h))
    assert q["waiting_count"] is None and q["resolved_count"] is None  # non uno zero


def test_se_un_collega_se_la_prende_chi_l_aveva_riceve_l_avviso(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    k = ok(agisci(amb, b, b.anna, aperto(amb, b, b.anna, b.bruno), "claim"))
    [n] = avviso(amb, b, b.anna)
    url = f"/api/v1/tenants/{b.az.id}/notifications/{n['id']}/read"
    assert amb.client.post(url, headers=b.anna.h, json={"last_at": n["last_at"]}).status_code == 204
    ok(agisci(amb, b, b.bruno, k, "reassign", to_account_id=str(b.bruno.id)))
    [n] = avviso(amb, b, b.anna)
    assert (n["code"], n["read"]) == ("urgenza_passata", False)


def test_urgenze_guaste_il_resto_del_giro_si_fa_e_l_azienda_conta_fra_gli_errori(
    amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    async def rotte(*_: Any) -> int:
        raise RuntimeError("guasto di prova")

    fatti = []

    async def mezzi(*_: Any) -> list[Any]:
        fatti.append("mezzi")
        return []

    monkeypatch.setattr(riesame_job, "_urgenze", rotte)
    monkeypatch.setattr(riesame_job, "_mezzi", mezzi)
    with pytest.raises(RuntimeError, match="guasto di prova"):
        riesame_job.programma_azienda(dsn(amb), base.az.id, istante(alle("08:00")))
    assert fatti == ["mezzi"] and "messaggi.urgenze_fallite" in capsys.readouterr().out


def test_affidata_quando_e_in_attesa_e_con_un_elenco_vecchio(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    carla = ufficio(amb, b.m)
    k = aperto(amb, b, b.anna, b.bruno, carla)
    x = ok(agisci(amb, b, b.anna, k, "reassign", to_account_id=str(b.bruno.id)))
    assert (x["state"], [h["kind"] for h in x["history"]]) == ("in_carico", ["aperta", "assegnata"])
    assert urgenze(amb, b, b.bruno)["items"][0]["passed_to_me"]
    assert avviso(amb, b, b.bruno)[0]["code"] == "urgenza_passata"
    r = agisci(amb, b, b.anna, k, "reassign", to_account_id=str(carla.id))  # l'elenco di Anna e di prima
    assert codice(r, 409) == "urgenza_cambiata"
    sql = "SELECT action_code FROM security_audit_event WHERE target_ref = %s AND outcome = 'consentito'"
    assert amb.righe(b.az, sql, k["id"]) == [(urgenze_chat.A_PASSA,)]


def test_un_urgenza_aperta_resta_sul_telefono_anche_dopo_molte_altre_e_l_elenco_tagliato_lo_dice(
    amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    b = base
    monkeypatch.setattr(messaggi, "URGENZE_RECENTI", 1)
    prima = aperto(amb, b, b.anna)
    risolte = []
    for _ in range(2):
        assert invia(amb, b.p, urgente(b.m.sede)) == [("applied", None)]
        k = next(
            x
            for x in urgenze(amb, b, b.anna)["items"]
            if x["id"] != prima["id"] and x["state"] == "in_attesa"
        )
        risolte.append(
            ok(agisci(amb, b, b.anna, ok(agisci(amb, b, b.anna, k, "claim")), "resolve", outcome="x"))
        )
    sue = {x["id"]: x["state"] for x in mie(amb, b.p)["items"][0]["urgent_cases"]}
    assert sue[prima["id"]] == "in_attesa" and len(sue) == 2  # tutte le aperte, una sola risolta
    monkeypatch.setattr(urgenze_chat, "LIMITE", 1)
    x = urgenze(amb, b, b.anna, "risolte")
    assert x["truncated"] and len(x["items"]) == 1 and not urgenze(amb, b, b.anna)["truncated"]


def test_non_disponibile_vale_subito_anche_per_le_altre_sedi(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    due = ufficio(amb, b.m, sedi=[b.m.sede, b.az.s2])
    ok(agisci(amb, b, due, aperto(amb, b, due, b.bruno), "claim"))
    qui = SimpleNamespace(id=due.id, h=amb.sede(due.h, b.az.s2))
    r = amb.client.put(
        amb.s(b.az, b.az.s2, "admin-presence", "self"),
        headers=qui.h,
        json={"idle_seconds": 0, "unavailable": True},
    )
    assert ok(r) == {"available": False, "unavailable": True}
    ok(amb.client.get(amb.s(b.az, b.m.sede, "chat", "urgent-cases"), headers=b.bruno.h))
    assert urgenze(amb, b, b.bruno)["items"][0]["assigned_to_me"]


def test_un_caso_guasto_non_ferma_gli_altri(
    amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch, capsys: Any
) -> None:
    b = base
    ok(agisci(amb, b, b.anna, aperto(amb, b, b.anna, b.bruno), "claim"))
    assert invia(amb, b.p, urgente(b.m.sede)) == [("applied", None)]
    altro = next(x for x in urgenze(amb, b, b.anna)["items"] if x["state"] == "in_attesa")
    ok(agisci(amb, b, b.anna, altro, "claim"))
    vero, chiamate = urgenze_chat._cambia, 0

    async def guasto(conn: Any, *args: Any) -> None:
        nonlocal chiamate
        chiamate += 1
        if chiamate == 1:
            await conn.execute(text("SELECT 1/0"))
        await vero(conn, *args)

    monkeypatch.setattr(urgenze_chat, "_cambia", guasto)
    ok(segnale(amb, b, b.anna, unavailable=True))
    assert sorted(x["assigned_to_me"] for x in urgenze(amb, b, b.bruno)["items"]) == [False, True]
    assert "messaggi.urgenza_non_passata" in (fuori := capsys.readouterr().out) and "22012" in fuori


def test_altra_sede_altra_azienda_e_operatore_non_arrivano_alle_urgenze(
    amb: Amb, base: SimpleNamespace
) -> None:
    b = base
    k = aperto(amb, b, b.anna)
    altra = azienda_nuova(amb.owner)
    conto, h = amb.utente(altra, D, [altra.s1])
    fuori = SimpleNamespace(id=conto, h=amb.sede(h, altra.s1))
    altrove = ufficio(amb, b.m, sedi=[b.az.s2])
    for u in (fuori, altrove):
        codice(agisci(amb, b, u, k, "claim"), 404)
        codice(segnale(amb, b, u), 404)
    # il caso di un'altra sede, dalla propria
    r = amb.client.post(
        amb.s(b.az, b.az.s2, "chat", "urgent-cases", k["id"], "claim"), headers=altrove.h, json={"version": 1}
    )
    codice(r, 404)
    r = amb.client.post(
        amb.s(altra, altra.s1, "chat", "urgent-cases", k["id"], "claim"), headers=fuori.h, json={"version": 1}
    )
    codice(r, 404)
    for percorso in ("dashboard", "urgent-cases"):
        r = amb.client.get(amb.s(b.az, b.m.sede, "chat", percorso), headers=b.p.h)
        assert r.status_code in (403, 404)
    assert codice(segnale(amb, b, b.p), 403)
    assert mie(amb, b.q)["items"] == []
    [x] = urgenze(amb, b, b.anna)["items"]
    assert x["version"] == 1


def test_ca_cht_007_riepilogo_con_urgenze_aperte_e_conversazioni_da_leggere(
    amb: Amb, base: SimpleNamespace
) -> None:
    b, s = base, base.m.sede

    def quadro(u: SimpleNamespace) -> dict[str, Any]:
        return ok(amb.client.get(amb.s(b.az, s, "chat", "dashboard"), headers=u.h))

    vuoto = quadro(b.anna)
    assert vuoto["conversations"] == [] and vuoto["unread_count"] == vuoto["waiting_count"] == 0
    k = aperto(amb, b, b.anna, b.bruno)
    assert (
        invia(amb, b.q, chat(s, "uno"), chat(s, "due"), chat(s, "tre", b.bruno.id)) == [("applied", None)] * 3
    )
    q = quadro(b.anna)
    assert (q["waiting_count"], q["in_charge_count"], q["mine_count"], q["resolved_count"]) == (1, 0, 0, 0)
    assert (q["unread_count"], q["unread_conversations"], len(q["conversations"])) == (3, 2, 2)
    assert quadro(b.bruno)["unread_conversations"] == 3  # la sua individuale la conta solo lui
    x = ok(agisci(amb, b, b.anna, k, "claim"))
    for u, mie_ in ((b.anna, 1), (b.bruno, 0)):
        q = quadro(u)
        assert (q["waiting_count"], q["in_charge_count"], q["mine_count"]) == (0, 1, mie_)
    ok(agisci(amb, b, b.anna, x, "resolve", outcome="fatto"))
    q = quadro(b.bruno)
    assert (q["in_charge_count"], q["resolved_count"]) == (0, 1)
    # letta la conversazione, sparisce da quelle con novita ma resta fra le recenti
    c = next(y for y in elenco(amb, b.m, b.anna)["items"] if y["operator_id"] == b.q.op)
    u = amb.s(b.az, s, "conversations", c["id"], "read-cursor")
    assert amb.client.post(u, headers=b.anna.h, json={"last_seen_sequence": 2}).status_code == 204
    q = quadro(b.anna)
    assert (q["unread_count"], q["unread_conversations"], len(q["conversations"])) == (1, 1, 2)
    # senza il permesso del riepilogo le urgenze si vedono lo stesso
    amb.righe(
        b.az,
        "INSERT INTO permission_exception (tenant_id, account_id, permission_key, effect, granted_by) VALUES (%s, %s, %s, 'deny', %s) RETURNING 1",
        b.az.id, b.anna.id, urgenze_chat.CH_QUADRO, b.m.d,
    )  # fmt: skip
    codice(amb.client.get(amb.s(b.az, s, "chat", "dashboard"), headers=b.anna.h), 403)
    assert urgenze(amb, b, b.anna)["can_manage"]


def test_un_urgenza_scritta_senza_rete_arriva_con_la_sua_ora_e_non_scade(
    amb: Amb, base: SimpleNamespace, caplog: Any
) -> None:
    b = base
    with caplog.at_level(logging.WARNING):
        assert invia(amb, b.p, urgente(b.m.sede, ora="07:20")) == [("applied", None)]
    [k] = urgenze(amb, b, b.anna)["items"]
    assert istante(k["written_at"]) == istante(alle("07:20"))
    assert istante(k["opened_at"]) == istante(alle("08:00"))
    rientro(amb, b, "20:00")
    ok(segnale(amb, b, b.anna))
    [x] = urgenze(amb, b, b.anna)["items"]
    assert (x["state"], x["version"]) == ("in_attesa", 1)
