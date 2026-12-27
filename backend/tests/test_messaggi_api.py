"""Messaggi fra operatori e ufficio via API (W-CHT-001, W-CHT-002, W-CHT-008, W-CHT-009, W-CHT-014, W-CHT-017…019; CA-CHT-001-01,
CA-CHT-002-01, CA-CHT-008-01, CA-CHT-009-01, CA-CHT-014-01, CA-CHT-017-01…CA-CHT-019-01; DEC-172, DEC-173; DoR M09 §4). Sessioni
reali, ruolo applicativo, RLS FORCE, orologio finto del server. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import partial
from types import SimpleNamespace
from typing import Any

import pytest

from hcm_backend import messaggi
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, D, O
from tests.pian_ambiente import conta, mondo
from tests.test_agenda_api import codice, ok, persona, quando
from tests.test_conflitti_api import impronta
from tests.test_giri_api import alle, istante
from tests.test_sincronizzazione_api import giro, invia, rientra  # noqa: F401
from tests.variazioni_ambiente import amb, az  # noqa: F401
from tests.visite_ambiente import come

pytestmark = pytest.mark.db


def ufficio(
    amb: Amb, m: SimpleNamespace, ruolo: str = A, sedi: list[uuid.UUID] | None = None
) -> SimpleNamespace:
    conto, h = amb.utente(m.az, ruolo, sedi or [m.sede])
    return SimpleNamespace(id=conto, h=amb.sede(h, (sedi or [m.sede])[0]))


def disattiva(amb: Amb, b: SimpleNamespace, conto: Any) -> None:
    """Dalla rotta vera, come la Direzione."""
    u = f"/api/v1/tenants/{b.az.id}/accounts/{conto}"
    versione = amb.client.get(u, headers=b.m.h).headers["ETag"]
    r = amb.client.post(
        f"{u}/deactivate", headers={**b.m.h, "If-Match": versione}, json={"reason_code": "fine_rapporto"}
    )
    assert r.status_code == 200, r.text


@pytest.fixture
def base(amb: Amb, az: Azienda) -> SimpleNamespace:
    """Due operatori con il telefono collegato e due persone dell'ufficio, alle 8:00."""
    m = mondo(amb, az, operatori=2)
    p, q = persona(amb, m, str(m.ops[0])), persona(amb, m, str(m.ops[1]))
    rientra(amb, m, "08:00", p, q)
    x = SimpleNamespace(m=m, az=az, p=p, q=q, anna=ufficio(amb, m), bruno=ufficio(amb, m))
    return x


def rientro(amb: Amb, b: SimpleNamespace, ora: str) -> None:
    """Cambia l'ora: rientrano tutti, ufficio compreso."""
    rientra(amb, b.m, ora, b.p, b.q)
    quando(amb, b.m, ora, b.anna, b.bruno)
    for u in (b.anna, b.bruno):
        amb.sede(u.h, b.m.sede)


def chat(sede: Any, testo: str, a: Any = None, ora: str = "07:55", **x: Any) -> dict[str, Any]:
    return {
        "client_event_id": str(uuid.uuid4()), "schema_version": 1, "type": "chat.message_sent", "target_id": str(a or sede),
        "occurred_at": alle(ora), "payload": {"kind": "individuale" if a else "sede", "site_id": str(sede), "body": testo}, **x,
    }  # fmt: skip


def scrive(amb: Amb, m: SimpleNamespace, u: SimpleNamespace, op: str, testo: str, **x: Any) -> Any:
    corpo = {"kind": "sede", "operator_id": op, "body": testo, "client_message_id": str(uuid.uuid4()), **x}
    return amb.client.post(amb.s(m.az, m.sede, "conversations", "messages"), headers=u.h, json=corpo)


def elenco(amb: Amb, m: SimpleNamespace, u: SimpleNamespace) -> dict[str, Any]:
    return ok(amb.client.get(amb.s(m.az, m.sede, "conversations"), headers=u.h))


def leggi(amb: Amb, m: SimpleNamespace, u: SimpleNamespace, i: str, **q: Any) -> Any:
    return amb.client.get(amb.s(m.az, m.sede, "conversations", i, "messages"), headers=u.h, params=q)


def letto(amb: Amb, m: SimpleNamespace, u: SimpleNamespace, i: str, fino: int) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "conversations", i, "read-cursor"), headers=u.h, json={"last_seen_sequence": fino}
    )


def mie(amb: Amb, p: SimpleNamespace) -> dict[str, Any]:
    return ok(amb.client.get("/api/v1/me/conversations", headers=p.h))


def mia(amb: Amb, p: SimpleNamespace, i: str, **q: Any) -> Any:
    return amb.client.get(f"/api/v1/me/conversations/{i}/messages", headers=p.h, params=q)


def corpi(r: Any) -> list[tuple[int, str]]:
    return [(x["sequence"], x["body"]) for x in ok(r)["items"]]


def trasferito(amb: Amb, b: SimpleNamespace, da: str, a: str) -> None:
    with come(amb.owner, b.az.id) as k:
        k.execute(
            "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, period, approved_by) "
            "VALUES (%s, %s, %s, %s, tstzrange(%s, %s, '[)'), %s)",
            (b.az.id, b.p.op, b.az.s1, b.az.s2, alle(da), alle(a), b.m.d),
        )
        k.commit()


# --- canale della sede -------------------------------------------------------------------------------------------------


def test_ca_cht_001_e_002_il_canale_lo_vede_tutto_l_ufficio_e_chi_risponde_ha_un_nome(
    amb: Amb, base: SimpleNamespace, caplog: Any, capsys: Any
) -> None:
    b, s = base, base.m.sede
    capsys.readouterr()
    x = mie(amb, b.p)
    assert x["items"] == [] and x["site"]["site_id"] == str(s) and x["site_channel"]
    assert {y["account_id"] for y in x["people"]} == {str(b.anna.id), str(b.bruno.id)}  # niente Direzione
    assert all(set(y) == {"account_id", "name"} for y in x["people"])
    c = chat(s, "  Il citofono non va\r\nTESTORISERVATO ")
    with caplog.at_level(logging.DEBUG), ThreadPoolExecutor(3) as pool:
        esiti = [e for [(e, _)] in pool.map(lambda _: invia(amb, b.p, c), range(3))]
    assert sorted(esiti) == ["applied", "duplicate", "duplicate"]
    for u in (b.anna, b.bruno, SimpleNamespace(h=b.m.h)):
        e = elenco(amb, b.m, u)
        [k] = e["items"]
        assert (k["kind"], k["operator_id"], k["unread_count"], e["unread_count"]) == ("sede", b.p.op, 1, 1)
        assert k["last_message"]["author_side"] == "operatore" and k["can_write"] and k["operator_here"]
        assert {o["operator_id"] for o in e["operators"]} == set(map(str, b.m.ops))
    i = k["id"]
    [msg] = ok(leggi(amb, b.m, b.anna, i))["items"]
    assert msg["body"] == "Il citofono non va\nTESTORISERVATO" and not msg["mine"]
    assert msg["client_message_id"] is None  # serve solo a chi l'ha scritto
    assert istante(msg["written_at"]) == istante(alle("07:55"))
    assert istante(msg["sent_at"]) == istante(alle("08:00"))
    # nessuna rotta per modificare o cancellare: ci si corregge con un altro messaggio (CA-CHT-008-01)
    for metodo in ("PUT", "PATCH", "DELETE"):
        for u in (amb.s(b.az, s, "conversations", i, "messages"), f"/api/v1/me/conversations/{i}/messages"):
            assert amb.client.request(metodo, u, headers=b.anna.h).status_code == 405
    r = ok(scrive(amb, b.m, b.bruno, b.p.op, "Suona al vicino"))
    assert r["conversation_id"] == i and r["message"]["sequence"] == 2 and r["message"]["mine"]
    x = mie(amb, b.p)
    [k] = x["items"]
    assert (x["unread_count"], k["unread_count"], k["read_sequence"], k["last_sequence"]) == (1, 1, 0, 2)
    due = ok(mia(amb, b.p, i))["items"]
    assert [y["mine"] for y in due] == [True, False] and due[0]["client_message_id"] == c["client_event_id"]
    nome = amb.righe(b.az, "SELECT display_name FROM account WHERE id = %s", b.bruno.id)[0][0]
    assert due[1]["author_name"] == k["last_message"]["author_name"] == nome
    # l'altro operatore non vede niente, nemmeno conoscendo l'indirizzo
    assert mie(amb, b.q)["items"] == []
    assert codice(mia(amb, b.q, i), 404) == codice(mia(amb, b.q, str(uuid.uuid4())), 404)
    r = amb.client.post(
        f"/api/v1/me/conversations/{i}/read-cursor", headers=b.q.h, json={"last_seen_sequence": 1}
    )
    assert codice(r, 404) == "risorsa_non_disponibile"
    # il testo resta nel messaggio: ne audit, ne eventi, ne log (structlog esce su stdout), nemmeno se non parte
    with caplog.at_level(logging.DEBUG):
        ok(scrive(amb, b.m, b.bruno, b.p.op, "TESTORISERVATO dall'hub"))
        assert scrive(amb, b.m, b.bruno, b.p.op, "TESTORISERVATO\x00").status_code == 422
        assert codice(scrive(amb, b.m, b.bruno, str(uuid.uuid4()), "TESTORISERVATO"), 404)
        assert [e for e, _ in invia(amb, b.p, chat(s, "TESTORISERVATO", uuid.uuid4()))] == ["rejected"]
        assert [e for e, _ in invia(amb, b.p, chat(s, "TESTORISERVATO\x00"))] == ["rejected"]
    assert "TESTORISERVATO" not in caplog.text
    usciti = capsys.readouterr()
    assert "TESTORISERVATO" not in usciti.out + usciti.err
    for tabella in ("security_audit_event", "tec_outbox"):
        [(n,)] = amb.righe(b.az, f"SELECT count(*) FROM {tabella} t WHERE t::text LIKE '%%TESTORISERVATO%%'")  # noqa: S608
        assert n == 0


def test_da_leggere_per_persona_e_senza_tornare_indietro(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    invia(amb, b.p, chat(b.m.sede, "uno"), chat(b.m.sede, "due"))
    [k] = elenco(amb, b.m, b.anna)["items"]
    assert k["unread_count"] == 2
    assert letto(amb, b.m, b.anna, k["id"], 1).status_code == 204
    assert elenco(amb, b.m, b.anna)["unread_count"] == 1
    assert letto(amb, b.m, b.anna, k["id"], 99).status_code == 204  # non oltre l'ultimo
    assert letto(amb, b.m, b.anna, k["id"], 1).status_code == 204
    assert elenco(amb, b.m, b.anna)["unread_count"] == 0
    assert elenco(amb, b.m, b.bruno)["unread_count"] == 2  # la lettura vale solo per chi legge
    assert invia(amb, b.p, chat(b.m.sede, "tre")) == [("applied", None)]
    assert elenco(amb, b.m, b.anna)["unread_count"] == 1
    # quello che scrive un collega non e da leggere per l'ufficio, lo e per l'operatore
    ok(scrive(amb, b.m, b.bruno, b.p.op, "risposta"))
    assert elenco(amb, b.m, b.anna)["unread_count"] == 1 and mie(amb, b.p)["unread_count"] == 1
    r = amb.client.post(
        f"/api/v1/me/conversations/{k['id']}/read-cursor", headers=b.p.h, json={"last_seen_sequence": 4}
    )
    assert r.status_code == 204
    x = mie(amb, b.p)
    assert x["unread_count"] == 0 and x["items"][0]["read_sequence"] == 4
    assert letto(amb, b.m, b.anna, k["id"], 0).status_code == 422


def test_chi_arriva_oggi_non_trova_da_leggere_i_messaggi_vecchi(
    amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    b = base
    invia(amb, b.p, chat(b.m.sede, "vecchio"))
    monkeypatch.setattr(messaggi, "DA_LEGGERE_ENTRO", timedelta(hours=1))
    rientro(amb, b, "10:00")
    e = elenco(amb, b.m, b.anna)
    assert e["unread_count"] == 0 and e["items"][0]["last_message"]["preview"] == "vecchio"


# --- individuale -------------------------------------------------------------------------------------------------------


def test_oltre_il_limite_restano_quelle_da_leggere_e_le_altre_si_cercano(
    amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch
) -> None:
    b, s = base, base.m.sede
    invia(amb, b.p, chat(s, "da leggere"))
    rientro(amb, b, "08:30")
    ok(scrive(amb, b.m, b.bruno, b.q.op, "la piu recente"))
    assert [x["operator_id"] for x in elenco(amb, b.m, b.anna)["items"]] == [str(b.q.op), str(b.p.op)]
    monkeypatch.setattr(messaggi, "LIMITE_CONVERSAZIONI", 1)
    e = elenco(amb, b.m, b.anna)
    assert e["truncated"] and [x["operator_id"] for x in e["items"]] == [str(b.p.op)]
    u = amb.s(b.az, s, "conversations")
    [x] = ok(amb.client.get(u, headers=b.anna.h, params={"operator": str(b.q.op)}))["items"]
    assert x["operator_id"] == str(b.q.op)
    assert ok(amb.client.get(u, headers=b.anna.h, params={"operator": str(uuid.uuid4())}))["items"] == []


def test_ca_cht_002_l_individuale_esiste_solo_per_i_due(amb: Amb, base: SimpleNamespace) -> None:
    b, s = base, base.m.sede
    assert invia(amb, b.p, chat(s, "Per te sola", b.anna.id)) == [("applied", None)]
    [k] = elenco(amb, b.m, b.anna)["items"]
    assert k["kind"] == "individuale"
    for u in (b.bruno, SimpleNamespace(h=b.m.h)):  # nemmeno la Direzione, nemmeno nei conti
        e = elenco(amb, b.m, u)
        assert e["items"] == [] and e["unread_count"] == 0
        assert codice(leggi(amb, b.m, u, k["id"]), 404) == codice(leggi(amb, b.m, u, str(uuid.uuid4())), 404)
        assert codice(letto(amb, b.m, u, k["id"], 1), 404) == "risorsa_non_disponibile"
    ok(scrive(amb, b.m, b.anna, b.p.op, "Eccomi", kind="individuale"))
    ok(scrive(amb, b.m, b.bruno, b.p.op, "Da Bruno", kind="individuale"))
    x = mie(amb, b.p)["items"]
    assert {(y["kind"], y["office_account_id"]) for y in x} == {("individuale", str(b.anna.id)), ("individuale", str(b.bruno.id))}  # fmt: skip
    assert corpi(leggi(amb, b.m, b.anna, k["id"])) == [(1, "Per te sola"), (2, "Eccomi")]


def test_alla_direzione_si_risponde_ma_non_si_comincia(amb: Amb, base: SimpleNamespace) -> None:
    b, s = base, base.m.sede
    dire = SimpleNamespace(id=b.m.d, h=b.m.h)
    assert invia(amb, b.p, chat(s, "x", dire.id)) == [("rejected", "destinatario_non_disponibile")]
    assert invia(amb, b.p, chat(s, "x", uuid.uuid4())) == [("rejected", "destinatario_non_disponibile")]
    assert invia(amb, b.p, chat(s, "x", b.q.id)) == [("rejected", "destinatario_non_disponibile")]
    ok(scrive(amb, b.m, dire, b.p.op, "Passa da me", kind="individuale"))
    assert invia(amb, b.p, chat(s, "Arrivo", dire.id)) == [("applied", None)]
    assert conta(amb, b.az, "conversation", "chat_message") == [1, 2]


def test_persona_dell_ufficio_che_non_c_e_piu(amb: Amb, base: SimpleNamespace) -> None:
    b, s = base, base.m.sede
    invia(amb, b.p, chat(s, "ciao", b.anna.id))
    amb.nega(b.az, b.anna.id, b.m.d, messaggi.CH_INDIVIDUALE, None)
    x = mie(amb, b.p)
    assert not x["items"][0]["can_write"] and [y["account_id"] for y in x["people"]] == [str(b.bruno.id)]
    assert invia(amb, b.p, chat(s, "ci sei?", b.anna.id)) == [("rejected", "destinatario_non_attivo")]
    assert elenco(amb, b.m, b.anna)["items"] == []  # senza il permesso non la rilegge nemmeno lei
    assert codice(scrive(amb, b.m, b.anna, b.p.op, "x", kind="individuale"), 403)
    with come(amb.owner, b.az.id) as k:
        k.execute(
            "UPDATE account_site_scope SET revoked_at = now(), revoked_by = %s WHERE account_id = %s",
            (b.m.d, b.bruno.id),
        )
        k.commit()
    assert mie(amb, b.p)["people"] == []
    assert invia(amb, b.p, chat(s, "x", b.bruno.id)) == [("rejected", "destinatario_non_disponibile")]


def test_ca_cht_017_persona_dell_ufficio_con_l_accesso_chiuso(amb: Amb, base: SimpleNamespace) -> None:
    b, s = base, base.m.sede
    invia(amb, b.p, chat(s, "ciao", b.anna.id))
    disattiva(amb, b, b.anna.id)
    x = mie(amb, b.p)
    [k] = x["items"]
    assert not k["can_write"] and [y["account_id"] for y in x["people"]] == [str(b.bruno.id)]
    assert invia(amb, b.p, chat(s, "ci sei?", b.anna.id)) == [("rejected", "destinatario_non_attivo")]
    assert corpi(mia(amb, b.p, k["id"])) == [(1, "ciao")]
    for u in (b.bruno, SimpleNamespace(h=b.m.h)):  # TBD-22: nessun altro la rilegge
        assert codice(leggi(amb, b.m, u, k["id"]), 404) == "risorsa_non_disponibile"


def test_operatore_senza_il_permesso_dell_individuale(amb: Amb, base: SimpleNamespace) -> None:
    b, s = base, base.m.sede
    invia(amb, b.p, chat(s, "canale"), chat(s, "solo anna", b.anna.id))
    [k] = [x for x in mie(amb, b.p)["items"] if x["kind"] == "individuale"]
    amb.nega(b.az, b.p.id, b.m.d, messaggi.CH_INDIVIDUALE, s)
    x = mie(amb, b.p)
    assert x["site_channel"] and x["people"] == [] and [y["kind"] for y in x["items"]] == ["sede"]
    assert codice(mia(amb, b.p, k["id"]), 404) == "risorsa_non_disponibile"
    assert [e for e, _ in invia(amb, b.p, chat(s, "x", b.anna.id))] == ["rejected"]
    e = elenco(amb, b.m, b.anna)
    assert {y["kind"]: y["can_write"] for y in e["items"]} == {"sede": True, "individuale": False}
    [o] = [y for y in e["operators"] if y["operator_id"] == b.p.op]
    assert (o["reads_site"], o["reads_direct"]) == (True, False)
    r = scrive(amb, b.m, b.anna, b.p.op, "x", kind="individuale")
    assert codice(r) == "destinatario_non_attivo"


# --- invio -------------------------------------------------------------------------------------------------------------


def test_ca_cht_019_senza_rete_l_ora_vera_e_nessun_doppione(amb: Amb, base: SimpleNamespace) -> None:
    b, s = base, base.m.sede
    uno, due = chat(s, "alle otto e mezza", ora="08:30"), chat(s, "alle nove", ora="09:00")
    rientro(amb, b, "11:00")
    assert invia(amb, b.p, uno, due) == [("applied", None)] * 2
    assert invia(amb, b.p, uno, due) == [("duplicate", None)] * 2
    diverso = {**uno, "payload": {**uno["payload"], "body": "altro"}}
    assert invia(amb, b.p, diverso) == [("rejected", "evento_duplicato")]
    verso_altri = chat(s, "alle otto e mezza", b.anna.id, client_event_id=uno["client_event_id"])
    assert invia(amb, b.p, verso_altri) == [("rejected", "evento_duplicato")]
    [k] = mie(amb, b.p)["items"]
    righe = ok(mia(amb, b.p, k["id"]))["items"]
    assert [(istante(x["written_at"]), istante(x["sent_at"])) for x in righe] == [
        (istante(alle(o)), istante(alle("11:00"))) for o in ("08:30", "09:00")
    ]
    # orologio del telefono un po avanti: mai scritto dopo l'invio; molto avanti: rifiutato
    assert invia(amb, b.p, chat(s, "avanti", ora="11:01")) == [("applied", None)]
    assert istante(ok(mia(amb, b.p, k["id"]))["items"][-1]["written_at"]) == istante(alle("11:00"))
    [(esito, _)] = invia(amb, b.p, chat(s, "domani", ora="19:00"))
    assert esito == "rejected"
    # rimasto su un telefono revocato: non parte da solo
    assert invia(amb, b.p, chat(s, "x", to_review=True)) == [("rejected", "telefono_revocato")]
    # ma se era gia arrivato e si era persa solo la risposta, si riconosce: riscriverlo farebbe un doppione
    assert invia(amb, b.p, {**uno, "to_review": True}) == [("duplicate", None)]


def test_ca_cht_019_invio_dall_hub_ripetuto_e_non_valido(amb: Amb, base: SimpleNamespace) -> None:
    b, c = base, str(uuid.uuid4())
    with ThreadPoolExecutor(3) as pool:
        r = [
            ok(x)["message"]["id"]
            for x in pool.map(
                lambda _: scrive(amb, b.m, b.anna, b.p.op, "Buongiorno", client_message_id=c), range(3)
            )
        ]
    assert len(set(r)) == 1 and conta(amb, b.az, "chat_message") == [1]
    assert codice(scrive(amb, b.m, b.anna, b.p.op, "Altro", client_message_id=c)) == "evento_duplicato"
    assert codice(scrive(amb, b.m, b.anna, b.q.op, "Buongiorno", client_message_id=c)) == "evento_duplicato"
    for no in ("", "  \n ", "a\x00b", "x\x1b[0m", "z" * 2001):
        assert scrive(amb, b.m, b.anna, b.p.op, no).status_code == 422
        assert [e for e, _ in invia(amb, b.p, chat(b.m.sede, no))] == ["rejected"]
    assert scrive(amb, b.m, b.anna, b.p.op, "é" * 2000).status_code == 200
    assert scrive(amb, b.m, b.anna, b.p.op, "ok", visit_id=str(uuid.uuid4())).status_code == 422
    assert codice(scrive(amb, b.m, b.anna, str(uuid.uuid4()), "x"), 404) == "risorsa_non_disponibile"
    # il comando deve dire la stessa sede nel bersaglio e nel contenuto
    storto = {**chat(b.m.sede, "x"), "target_id": str(b.az.s2)}
    assert [e for e, _ in invia(amb, b.p, storto)] == ["rejected"]


def test_scrivono_insieme_i_numeri_sono_in_fila(amb: Amb, base: SimpleNamespace) -> None:
    b = base

    def uno(n: int) -> None:
        if n % 2:
            assert invia(amb, b.p, chat(b.m.sede, f"m{n}")) == [("applied", None)]
        else:
            ok(scrive(amb, b.m, b.anna if n % 4 else b.bruno, b.p.op, f"m{n}"))

    with ThreadPoolExecutor(6) as pool:
        list(pool.map(uno, range(12)))
    [k] = elenco(amb, b.m, b.anna)["items"]
    righe = corpi(leggi(amb, b.m, b.anna, k["id"]))
    assert [n for n, _ in righe] == list(range(1, 13)) and {t for _, t in righe} == {
        f"m{n}" for n in range(12)
    }


def test_pagine_dal_piu_nuovo(amb: Amb, base: SimpleNamespace, monkeypatch: pytest.MonkeyPatch) -> None:
    b = base
    monkeypatch.setattr(messaggi, "PAGINA", 2)
    invia(amb, b.p, *[chat(b.m.sede, f"m{n}") for n in range(1, 6)])
    [k] = elenco(amb, b.m, b.anna)["items"]
    leggono: list[Callable[..., Any]] = [
        partial(leggi, amb, b.m, b.anna, k["id"]),
        partial(mia, amb, b.p, k["id"]),
    ]
    for prendi in leggono:
        assert corpi(prendi()) == [(4, "m4"), (5, "m5")] and ok(prendi())["has_more"]
        assert corpi(prendi(before=2)) == [(1, "m1")] and not ok(prendi(before=2))["has_more"]
        assert prendi(before=0).status_code == 422


# --- sede, trasferimento, assenza ---------------------------------------------------------------------------------------


def test_ca_cht_014_durante_un_trasferimento(amb: Amb, base: SimpleNamespace) -> None:
    b, s1, s2 = base, base.az.s1, base.az.s2
    invia(amb, b.p, chat(s1, "dalla prima sede"))
    [k1] = mie(amb, b.p)["items"]
    invia(amb, b.p, chat(s1, "da sola", b.anna.id))
    [solo] = [x for x in mie(amb, b.p)["items"] if x["kind"] == "individuale"]
    trasferito(amb, b, "09:00", "14:00")
    rientro(amb, b, "10:00")
    x = mie(amb, b.p)
    assert x["site"]["site_id"] == str(s2) and x["items"] == [] and x["people"] == []
    for k in (k1, solo):
        assert codice(mia(amb, b.p, k["id"]), 404) == "risorsa_non_disponibile"
        u = f"/api/v1/me/conversations/{k['id']}/read-cursor"
        assert codice(amb.client.post(u, headers=b.p.h, json={"last_seen_sequence": 1}), 404)
    # scritto prima di partire e arrivato dopo: non finisce ne qui ne la, e il telefono lo dice
    assert invia(amb, b.p, chat(s1, "in ritardo")) == [("rejected", "conversazione_non_disponibile")]
    assert invia(amb, b.p, chat(s2, "alla seconda")) == [("applied", None)]
    # l'ufficio di prima ritrova la conversazione, sa che adesso e altrove e puo scrivere per quando torna
    e = elenco(amb, b.m, b.anna)
    [k] = [x for x in e["items"] if x["kind"] == "sede"]
    assert k["id"] == k1["id"] and k["can_write"] and not k["operator_here"]
    assert {o["operator_id"]: o["operator_here"] for o in e["operators"]} == {b.p.op: False, b.q.op: True}
    ok(scrive(amb, b.m, b.anna, b.p.op, "per quando torni"))
    # l'altra sede vede solo la sua
    m2 = SimpleNamespace(az=b.az, sede=s2)
    carla = ufficio(amb, m2)
    [k2] = elenco(amb, m2, carla)["items"]
    assert k2["last_message"]["preview"] == "alla seconda" and k2["operator_here"]
    assert codice(leggi(amb, m2, carla, k1["id"]), 404) == codice(leggi(amb, b.m, b.anna, k2["id"]), 404)
    # al ritorno la conversazione di prima e intera; la sede di passaggio non gli scrive piu
    rientro(amb, b, "15:00")
    x = {y["id"]: y["unread_count"] for y in mie(amb, b.p)["items"]}
    assert x == {k1["id"]: 1, solo["id"]: 0}
    assert corpi(mia(amb, b.p, k1["id"])) == [(1, "dalla prima sede"), (2, "per quando torni")]
    assert codice(mia(amb, b.p, k2["id"]), 404) == "risorsa_non_disponibile"
    quando(amb, b.m, "15:00", carla)
    amb.sede(carla.h, s2)
    [k] = elenco(amb, m2, carla)["items"]
    assert not k["can_write"]
    assert codice(scrive(amb, m2, carla, b.p.op, "torna!")) == "destinatario_non_attivo"


def test_ca_cht_018_un_assenza_non_cambia_nulla(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    r = amb.client.post(
        amb.s(b.az, b.m.sede, "operators", b.p.op, "unavailability"), headers=b.m.h,
        json={"reason_code": "assenza_imprevista", "starts_at": alle("07:00"), "ends_at": alle("18:00")},
    )  # fmt: skip
    assert r.status_code == 201, r.text
    ok(scrive(amb, b.m, b.anna, b.p.op, "Riposati"))
    x = mie(amb, b.p)
    assert x["unread_count"] == 1 and corpi(mia(amb, b.p, x["items"][0]["id"])) == [(1, "Riposati")]
    assert invia(amb, b.p, chat(b.m.sede, "Grazie")) == [("applied", None)]
    [k] = elenco(amb, b.m, b.anna)["items"]
    assert k["can_write"] and k["operator_here"] and conta(amb, b.az, "conversation") == [1]


def test_ca_cht_017_operatore_senza_accesso_la_storia_resta_ma_non_si_scrive(
    amb: Amb, base: SimpleNamespace
) -> None:
    b = base
    invia(amb, b.p, chat(b.m.sede, "ultimo"))
    disattiva(amb, b, b.p.id)
    # lui non legge e non scrive piu
    assert amb.client.get("/api/v1/me/conversations", headers=b.p.h).status_code == 401
    r = amb.client.post(
        "/api/v1/me/sync/commands", headers=b.p.h, json={"commands": [chat(b.m.sede, "ancora io")]}
    )
    assert r.status_code == 401 and conta(amb, b.az, "chat_message") == [1]
    e = elenco(amb, b.m, b.anna)
    [c] = e["items"]
    assert not c["can_write"] and [o["operator_id"] for o in e["operators"]] == [b.q.op]
    assert corpi(leggi(amb, b.m, b.anna, c["id"])) == [(1, "ultimo")]
    assert codice(scrive(amb, b.m, b.anna, b.p.op, "x")) == "destinatario_non_attivo"


# --- permessi e isolamento ----------------------------------------------------------------------------------------------


def test_permessi_separati_ruoli_e_altra_azienda(amb: Amb, base: SimpleNamespace) -> None:
    b, s = base, base.m.sede
    invia(amb, b.p, chat(s, "canale"), chat(s, "solo anna", b.anna.id))
    amb.nega(b.az, b.anna.id, b.m.d, messaggi.CH_CANALE, s)
    e = elenco(amb, b.m, b.anna)
    assert [x["kind"] for x in e["items"]] == ["individuale"]
    assert (e["can_write_site"], e["can_write_direct"]) == (False, True)
    assert codice(scrive(amb, b.m, b.anna, b.p.op, "x"), 403)
    amb.nega(b.az, b.anna.id, b.m.d, messaggi.CH_INDIVIDUALE, s)
    assert amb.client.get(amb.s(b.az, s, "conversations"), headers=b.anna.h).status_code == 403
    # all'operatore si toglie il canale: non lo vede e non ci scrive
    amb.nega(b.az, b.p.id, b.m.d, messaggi.CH_CANALE, None)
    x = mie(amb, b.p)
    assert not x["site_channel"] and [y["kind"] for y in x["items"]] == ["individuale"]
    assert [e for e, _ in invia(amb, b.p, chat(s, "x"))] == ["rejected"]
    # e l'ufficio lo sa prima di scrivergli: un messaggio che non puo leggere non parte
    e = elenco(amb, b.m, b.bruno)
    assert [x["can_write"] for x in e["items"]] == [False]
    assert {x["operator_id"]: (x["reads_site"], x["reads_direct"]) for x in e["operators"]} == {
        str(b.p.op): (False, True), str(b.q.op): (True, True),
    }  # fmt: skip
    assert codice(scrive(amb, b.m, b.bruno, b.p.op, "x")) == "destinatario_non_attivo"
    ok(scrive(amb, b.m, b.bruno, b.p.op, "da solo", kind="individuale"))
    # ruoli: l'ufficio non usa le rotte dell'app, l'operatore non usa quelle dell'hub
    assert amb.client.get("/api/v1/me/conversations", headers=b.m.h).status_code == 403
    assert amb.client.get(amb.s(b.az, s, "conversations"), headers=b.q.h).status_code in (403, 404)
    # accesso non collegato a un operatore
    _, h = amb.utente(b.az, O, [s])
    x = ok(amb.client.get("/api/v1/me/conversations", headers=h))
    assert x["site"] is None and x["items"] == [] and x["people"] == []
    altra = azienda_nuova(amb.owner)
    _, h = amb.utente(altra, D, [altra.s1])
    amb.sede(h, altra.s1)
    assert amb.client.get(amb.s(b.az, s, "conversations"), headers=h).status_code in (403, 404)
    assert ok(amb.client.get(amb.s(altra, altra.s1, "conversations"), headers=h))["items"] == []


def test_ca_cht_009_un_messaggio_non_tocca_visite_e_pianificazione(amb: Amb, giro: SimpleNamespace) -> None:
    g, p = giro, giro.p
    prima = impronta(amb, g.az)
    prima_conta = conta(amb, g.az, "notification", "tec_job", "tec_outbox")
    assert invia(amb, p, chat(g.m.sede, "Sono in ritardo di mezz'ora", ora="06:55")) == [("applied", None)]
    assert impronta(amb, g.az) == prima
    assert conta(amb, g.az, "notification", "tec_job", "tec_outbox") == prima_conta


def test_senza_archivio_dei_file_i_messaggi_vanno_lo_stesso(amb: Amb, base: SimpleNamespace) -> None:
    b = base
    r = amb.client.post(
        "/api/v1/me/files", params={"client_file_id": str(uuid.uuid4())}, content=b"%PDF-1.7",
        headers={**b.p.h, "Content-Type": "application/pdf", "X-HCM-File-Name": "a.pdf"},
    )  # fmt: skip
    assert r.status_code == 503
    assert invia(amb, b.p, chat(b.m.sede, "ciao")) == [("applied", None)]
