"""Cancellazione remota dal server (W-SEC-007 parte 2; REQ-SEC-007; DEC-43, DEC-44; SV-19, ST-08).

API con ruolo applicativo reale (RLS forzata), ticket HMAC veri, orologio finto, PostgreSQL reale. Dati
sintetici. Ogni prova negativa ha il suo controllo positivo. Il telefono e un client Android vero (accesso con
User-Agent Android e handshake): la sessione limitata dal wipe si prova su TUTTE le rotte dell'applicazione.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from hcm_backend import dispositivi_altrui, migrate, openapi, titolo_offline
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from hcm_backend.posta import Posta
from tests import test_sessioni_altrui as base
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.test_dispositivi_altrui import HANDSHAKE, MOTIVO, eventi, lista, revoca, telefono
from tests.test_sessioni_altrui import UA_ANDROID, A, Amb, D, O, nega_con_deny, nuovo

amb = base.amb
az = base.az
ORIGINE_WEB = base.ORIGINE_WEB

pytestmark = pytest.mark.db
ACK = "/api/v1/me/sync/wipe-ack"
CORPO = {**MOTIVO, "unsynced_risk_acknowledged": True}
CODICE_LIMITE = "dispositivo_in_cancellazione"


def wipe(az: Azienda | uuid.UUID, account_id: Any, device_id: Any) -> str:
    return f"{lista(az, account_id)}/{device_id}/wipe"


def chiedi(amb: Amb, az: Azienda, h: dict[str, str], o_id: Any, did: Any, **corpo: Any) -> Any:
    return amb.client.post(wipe(az, o_id, did), headers=h, json=corpo or CORPO)


def hs(amb: Amb, t: dict[str, Any], h: dict[str, str] | None = None) -> Any:
    return amb.client.post(HANDSHAKE, headers=h or t["h"], json={"app_instance_id": str(t["istanza"])})


def ack(amb: Amb, t: dict[str, Any], h: dict[str, str] | None = None, **corpo: Any) -> Any:
    dati = {"app_instance_id": str(t["istanza"]), "result": "completo", "pending_count": 0} | corpo
    return amb.client.post(ACK, headers=h or t["h"], json=dati)


def stato_wipe(amb: Amb, az: Azienda, did: Any) -> tuple[Any, ...]:
    return amb.righe(
        az,
        "SELECT wipe_requested_at, wipe_requested_by, wipe_delivered_at, wipe_ack_at, wipe_result, "
        "wipe_pending_count, revoked_reason FROM device WHERE id = %s",
        did,
    )[0]


def sessione_aperta(amb: Amb, az: Azienda, sid: Any) -> bool:
    return bool(amb.righe(az, "SELECT revoked_at IS NULL FROM session WHERE id = %s", sid)[0][0])


def codice(r: Any) -> str:
    return str(r.json()["code"])


# --- contratto ----------


def test_contratto_openapi_del_wipe() -> None:
    spec = openapi.contract()
    schemi = spec["components"]["schemas"]
    op = spec["paths"]["/api/v1/tenants/{tenant_id}/accounts/{account_id}/devices/{device_id}/wipe"]["post"]
    assert op["operationId"] == "dispositivi_account_wipe"
    assert set(op["responses"]) >= {"200", "401", "403", "404", "422"}
    corpo = schemi["RichiestaWipeDispositivo"]
    assert corpo["required"] == ["reason_code", "unsynced_risk_acknowledged"]
    assert corpo["properties"]["unsynced_risk_acknowledged"].get("const") is True
    assert corpo["additionalProperties"] is False
    ack_op = spec["paths"][ACK]["post"]
    assert ack_op["operationId"] == "me_sync_wipe_conferma" and "409" in ack_op["responses"]
    assert schemi["RichiestaConfermaWipe"]["properties"]["pending_count"]["maximum"] == 10000
    assert "wipe" in schemi["EsitoHandshake"]["properties"]
    for nome in ("RichiestaWipeDispositivo", "RichiestaConfermaWipe", "EsitoConfermaWipe"):
        assert "token" not in str(schemi[nome]).lower(), nome
    assert "app_instance_id" not in str(schemi["EsitoConfermaWipe"])


# --- positivi: wipe online ----------


def test_wipe_online_richiesta_consegna_conferma_e_sessioni_chiuse(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1, az.s2])
    hd = amb.bearer(amb.login(az, d_nome))
    t1, t2 = telefono(amb, az, o_nome), telefono(amb, az, o_nome)
    assert t1["risposta"]["wipe"] is None and t1["risposta"]["grants"], "positivo: prima nessun wipe"

    with amb.client.websocket_connect("/api/v1/ws", headers=t1["h"]) as ws1:
        prima = len(amb.banco.audit.eventi)
        r = chiedi(amb, az, hd, o_id, t1["did"])
        assert r.status_code == 200, r.text
        corpo = r.json()
        assert corpo["id"] == str(t1["did"]) and corpo["last_seen_at"] is not None
        assert corpo["wipe"]["status"] == "richiesto" and corpo["wipe"]["delivered_at"] is None
        assert corpo["revoked_reason"] == "admin" and str(t1["istanza"]) not in r.text
        assert ws1.receive_json() == {"kind": "device_wipe_requested"}, "il socket del telefono si chiude"

    ric, da, cons, conf, *_, motivo = stato_wipe(amb, az, t1["did"])
    assert ric is not None and da == d_id and cons is None and conf is None and motivo == "admin"
    # DEC-43: la sessione NON e revocata, e limitata; i titoli sono revocati; l'altro telefono e intatto
    assert sessione_aperta(amb, az, t1["sessione"]) and sessione_aperta(amb, az, t2["sessione"])
    titoli = amb.righe(az, "SELECT device_id, revoked_reason FROM offline_grant ORDER BY device_id")
    assert {x[1] for x in titoli if x[0] == t1["did"]} == {"device"}
    assert {x[1] for x in titoli if x[0] == t2["did"]} == {None}
    assert hs(amb, t2).status_code == 200 and hs(amb, t2).json()["wipe"] is None

    # sessione limitata: il resto e 403 con codice fisso; handshake e conferma restano aperti
    limitata = amb.client.get("/api/v1/me", headers=t1["h"])
    assert limitata.status_code == 403 and codice(limitata) == CODICE_LIMITE
    with pytest.raises(WebSocketDisconnect):
        with amb.client.websocket_connect("/api/v1/ws", headers=t1["h"]):
            pass

    # consegna: handshake con wipe richiesto, nessun titolo nuovo, dispositivo revocato
    h1 = hs(amb, t1)
    assert h1.status_code == 200, h1.text
    assert h1.json()["wipe"] == "richiesto" and h1.json()["device_revoked"] is True
    assert h1.json()["grants"] == [] and h1.json()["offline_grant_expires_at"] is None
    consegna = stato_wipe(amb, az, t1["did"])[2]
    assert consegna is not None
    assert hs(amb, t1).json()["wipe"] == "richiesto"
    assert stato_wipe(amb, az, t1["did"])[2] == consegna, "la consegna si registra una volta sola"
    assert len(eventi(amb, titolo_offline.A_WIPE_CONSEGNA)) == 1
    elenco = amb.client.get(lista(az, o_id), headers=hd).json()["items"]
    assert {i["id"]: i["wipe"]["status"] for i in elenco} == {
        str(t1["did"]): "consegnato",
        str(t2["did"]): "nessuno",
    }

    # conferma: l'esito e dichiarato dal dispositivo; poi le sessioni legate si chiudono
    c = ack(amb, t1)
    assert c.status_code == 200, c.text
    assert (
        c.json()["status"] == "confermato"
        and c.json()["result"] == "completo"
        and c.json()["pending_count"] == 0
    )
    assert not sessione_aperta(amb, az, t1["sessione"]) and sessione_aperta(amb, az, t2["sessione"])
    assert amb.righe(az, "SELECT revoked_reason, revoked_by FROM session WHERE id = %s", t1["sessione"]) == [
        ("admin", d_id)
    ]
    assert hs(amb, t1).status_code == 401, "ticket morto dopo la conferma"
    voce = amb.client.get(lista(az, o_id), headers=hd).json()["items"]
    w = next(i["wipe"] for i in voce if i["id"] == str(t1["did"]))
    assert w["status"] == "confermato" and w["result"] == "completo" and w["pending_count"] == 0

    # un nuovo accesso sul telefono (DEC-46): installazione gia cancellata, nuova riga attiva, nessun wipe
    nuovo_h = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r2 = hs(amb, t1, nuovo_h)
    assert r2.status_code == 200 and r2.json()["wipe"] is None and r2.json()["device_revoked"] is False
    assert r2.json()["grants"], "il telefono riusato riceve titoli sulla riga nuova"
    assert amb.client.get("/api/v1/me", headers=nuovo_h).status_code == 200, "non e piu limitata"

    # audit: un evento per passo, codici fissi; mai l'installazione ne un token
    for azione in (dispositivi_altrui.A_WIPE, titolo_offline.A_WIPE_CONSEGNA, titolo_offline.A_WIPE_CONFERMA):
        assert len(eventi(amb, azione)) == 1, azione
    ev = eventi(amb, dispositivi_altrui.A_WIPE)[0]
    assert ev.outcome == "consentito" and ev.reason_code == "dispositivo_perso" and ev.actor_ref == d_id
    assert ev.target_ref == t1["did"] and ev.target_type == "device" and ev.subject_account_ref == o_id
    assert eventi(amb, titolo_offline.A_WIPE_CONFERMA)[0].reason_code == "completo"
    nuovi = repr(amb.banco.audit.eventi[prima:])
    assert str(t1["istanza"]) not in nuovi and t1["h"]["Authorization"].split()[1] not in nuovi

    # dati del server intatti
    assert amb.righe(az, "SELECT status FROM account WHERE id = %s", o_id) == [("attivo",)]
    assert amb.righe(az, "SELECT count(*) FROM device WHERE account_id = %s", o_id) == [(3,)]
    assert amb.righe(az, "SELECT count(*) FROM account_site_scope WHERE account_id = %s", o_id)[0][0] == 2


def test_a_chiede_il_wipe_e_la_conferma_parziale_mostra_le_attivita_in_attesa(amb: Amb, az: Azienda) -> None:
    a_id, a_nome = nuovo(amb, az, A, [az.s1])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    ha = amb.bearer(amb.login(az, a_nome))
    t = telefono(amb, az, o_nome)
    assert chiedi(amb, az, ha, o_id, t["did"]).status_code == 200
    assert stato_wipe(amb, az, t["did"])[1] == a_id
    assert hs(amb, t).json()["wipe"] == "richiesto"
    c = ack(amb, t, result="parziale_pendenti", pending_count=4)
    assert (
        c.status_code == 200 and c.json()["result"] == "parziale_pendenti" and c.json()["pending_count"] == 4
    )
    w = amb.client.get(lista(az, o_id), headers=ha).json()["items"][0]["wipe"]
    assert w["status"] == "confermato" and w["result"] == "parziale_pendenti" and w["pending_count"] == 4
    assert str(a_id) not in str(w)
    assert eventi(amb, titolo_offline.A_WIPE_CONFERMA)[0].reason_code == "parziale_pendenti"


def test_wipe_con_telefono_offline_arriva_alla_riconnessione(amb: Amb, az: Azienda) -> None:
    """Il telefono e spento: nessun contatto durante la richiesta. Le sessioni si chiudono per altri motivi
    (logout dal telefono dell'utente, poi nuovo accesso): il comando arriva al primo accesso valido."""
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200
    assert stato_wipe(amb, az, t["did"])[2] is None, "nessuna consegna: il telefono non si e fatto sentire"
    assert amb.client.post("/api/v1/auth/logout", headers=t["h"]).status_code in (200, 204), "logout ammesso"
    assert not sessione_aperta(amb, az, t["sessione"])
    assert hs(amb, t).status_code == 401
    assert stato_wipe(amb, az, t["did"])[3] is None, "il wipe resta richiesto e non confermato"

    h = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r = hs(amb, t, h)  # riconnessione: la nuova sessione si lega al dispositivo ed e subito limitata
    assert r.status_code == 200 and r.json()["wipe"] == "richiesto" and r.json()["grants"] == []
    assert amb.client.get("/api/v1/me", headers=h).status_code == 403
    assert stato_wipe(amb, az, t["did"])[2] is not None
    assert ack(amb, t, h).status_code == 200
    assert not amb.client.get("/api/v1/me", headers=h).status_code == 200
    assert stato_wipe(amb, az, t["did"])[3] is not None


def test_cambio_password_durante_il_wipe_non_lo_cancella(amb: Amb, az: Azienda) -> None:
    """DEC-36: un avanzamento di `auth_revision` chiude le sessioni; il wipe resta richiesto e al nuovo
    accesso la sessione legata al dispositivo e subito limitata."""
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200
    amb.righe(az, "UPDATE account SET auth_revision = auth_revision + 1 WHERE id = %s RETURNING 1", o_id)
    assert hs(amb, t).status_code == 401, "la vecchia sessione non vale piu"
    assert stato_wipe(amb, az, t["did"])[0] is not None and stato_wipe(amb, az, t["did"])[3] is None
    h = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r = hs(amb, t, h)
    assert r.status_code == 200 and r.json()["wipe"] == "richiesto"
    assert amb.client.get("/api/v1/me", headers=h).status_code == 403  # limitata subito
    assert ack(amb, t, h, result="parziale_pendenti", pending_count=2).status_code == 200
    assert stato_wipe(amb, az, t["did"])[4:6] == ("parziale_pendenti", 2)


def test_wipe_su_dispositivo_gia_revocato_dall_admin(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=hd, json=MOTIVO).status_code == 200
    r = chiedi(amb, az, hd, o_id, t["did"])  # il trigger ammette il wipe dopo la revoca
    assert r.status_code == 200 and r.json()["wipe"]["status"] == "richiesto"
    h = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    assert hs(amb, t, h).json()["wipe"] == "richiesto"
    assert ack(amb, t, h).status_code == 200


# --- idempotenza e non annullabilita ----------


def test_seconda_richiesta_stesso_stato_senza_nuovo_audit(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    r1 = chiedi(amb, az, hd, o_id, t["did"])
    prima = len(amb.banco.audit.eventi)
    r2 = chiedi(
        amb, az, hd, o_id, t["did"], reason_code="dispositivo_rubato", unsynced_risk_acknowledged=True
    )
    assert r2.status_code == 200 and r2.json() == r1.json()
    assert len(eventi(amb, dispositivi_altrui.A_WIPE)) == 1 and len(amb.banco.audit.eventi) == prima
    assert hs(amb, t).json()["wipe"] == "richiesto"
    assert ack(amb, t).status_code == 200
    r3 = chiedi(amb, az, hd, o_id, t["did"])  # dopo la conferma: ancora 200, nessun nuovo wipe
    assert r3.status_code == 200 and r3.json()["wipe"]["status"] == "confermato"
    assert len(eventi(amb, dispositivi_altrui.A_WIPE)) == 1
    # nessuna rotta annulla il wipe: lo stato non si azzera
    assert stato_wipe(amb, az, t["did"])[0] is not None


# --- negativi sulla richiesta ----------


def test_un_operatore_non_chiede_il_wipe(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o1, n1 = nuovo(amb, az, O)
    o2, n2 = nuovo(amb, az, O)
    t2, t1 = telefono(amb, az, n2), telefono(amb, az, n1)
    h = amb.bearer(amb.login(az, n1))
    amb.banco.audit.eventi.clear()
    assert chiedi(amb, az, h, o2, t2["did"]).status_code == 403
    assert chiedi(amb, az, h, o1, t1["did"]).status_code == 403  # nemmeno il proprio
    assert {e.reason_code for e in amb.banco.audit.eventi if e.outcome == "negato"} == {
        "ruolo_non_consentito"
    }
    assert stato_wipe(amb, az, t2["did"])[0] is None and stato_wipe(amb, az, t1["did"])[0] is None
    hd = amb.bearer(amb.login(az, d_nome))
    assert chiedi(amb, az, hd, o2, t2["did"]).status_code == 200  # positivo


def test_ambito_parziale_e_fuori_ambito(amb: Amb, az: Azienda) -> None:
    _, a_nome = nuovo(amb, az, A, [az.s1])
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1, az.s2])
    x_id, x_nome = nuovo(amb, az, O, [az.s2])
    t, tx = telefono(amb, az, o_nome), telefono(amb, az, x_nome)
    ha, hd = amb.bearer(amb.login(az, a_nome)), amb.bearer(amb.login(az, d_nome))
    amb.banco.audit.eventi.clear()
    assert chiedi(amb, az, ha, o_id, t["did"]).status_code == 403  # copre solo s1
    assert {e.reason_code for e in amb.banco.audit.eventi if e.outcome == "negato"} == {
        "ambito_insufficiente"
    }
    fuori = chiedi(amb, az, ha, x_id, tx["did"])  # nessuna sede in comune: 404 come un account inesistente
    assert (
        fuori.status_code == 404
        and fuori.status_code == chiedi(amb, az, ha, uuid.uuid4(), uuid.uuid4()).status_code
    )
    assert stato_wipe(amb, az, t["did"])[0] is None and stato_wipe(amb, az, tx["did"])[0] is None
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200  # positivo: D copre entrambe


def test_deny_della_chiave_wipe_blocca_il_wipe_ma_non_la_revoca(amb: Amb, az: Azienda) -> None:
    d_id, _ = nuovo(amb, az, D, [az.s1, az.s2])
    a_id, a_nome = nuovo(amb, az, A, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1, az.s2])
    t = telefono(amb, az, o_nome)
    ha = amb.bearer(amb.login(az, a_nome))
    nega_con_deny(amb, az, a_id, "dispositivo.wipe", az.s2, d_id)  # su UNA sola sede dell'operatore
    amb.banco.audit.eventi.clear()
    assert chiedi(amb, az, ha, o_id, t["did"]).status_code == 403
    assert {e.reason_code for e in amb.banco.audit.eventi if e.outcome == "negato"} == {"permesso_negato"}
    assert stato_wipe(amb, az, t["did"])[0] is None and stato_wipe(amb, az, t["did"])[6] is None
    assert amb.client.get(lista(az, o_id), headers=ha).status_code == 200, "la chiave delle sessioni resta"
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=ha, json=MOTIVO).status_code == 200


def test_su_se_stessi_cross_tenant_e_dispositivo_altrui_sono_negati(amb: Amb) -> None:
    a, b = azienda_nuova(amb.banco.owner), azienda_nuova(amb.banco.owner)
    d_id, d_nome = nuovo(amb, a, D)
    oa_id, oa_nome = nuovo(amb, a, O)
    oa2_id, oa2_nome = nuovo(amb, a, O)
    ob_id, ob_nome = nuovo(amb, b, O)
    ta, ta2, tb = telefono(amb, a, oa_nome), telefono(amb, a, oa2_nome), telefono(amb, b, ob_nome)
    h = amb.bearer(amb.login(a, d_nome))
    amb.banco.audit.eventi.clear()
    assert chiedi(amb, a, h, d_id, uuid.uuid4()).status_code == 403  # se stessi
    assert {e.reason_code for e in amb.banco.audit.eventi if e.outcome == "negato"} == {"auto_gestione"}
    inesistente = chiedi(amb, a, h, uuid.uuid4(), uuid.uuid4())
    altrui = [
        chiedi(amb, a, h, ob_id, tb["did"]),  # account di B nel percorso di A
        chiedi(amb, b, h, ob_id, tb["did"]),  # percorso di B con l'identita di A
        chiedi(amb, a, h, oa_id, tb["did"]),  # dispositivo di B su un account di A
        chiedi(amb, a, h, oa_id, ta2["did"]),  # dispositivo di un altro account
        chiedi(amb, a, h, oa_id, uuid.uuid4()),  # inesistente
        inesistente,
    ]
    assert [r.status_code for r in altrui] == [404] * 6
    assert len({r.text.replace(r.json()["correlation_id"], "") for r in altrui}) == 1, "404 uniformi"
    for did, az_ in ((tb["did"], b), (ta2["did"], a)):
        assert stato_wipe(amb, az_, did)[0] is None
    assert chiedi(amb, a, h, oa_id, ta["did"]).status_code == 200  # positivo
    assert oa2_id and ob_nome


@pytest.mark.parametrize(
    "corpo",
    [
        {"reason_code": "dispositivo_perso"},  # manca il riconoscimento del rischio
        {"reason_code": "dispositivo_perso", "unsynced_risk_acknowledged": False},
        {"reason_code": "dispositivo_perso", "unsynced_risk_acknowledged": "true"},
        {"reason_code": "telefono_smarrito", "unsynced_risk_acknowledged": True},  # fuori elenco (W-SEC-012)
        {"unsynced_risk_acknowledged": True},
        {"reason_code": "Testo libero con spazi", "unsynced_risk_acknowledged": True},
        {**CORPO, "extra": 1},
        {},
    ],
)
def test_corpo_del_wipe_chiuso_e_validato(amb: Amb, az: Azienda, corpo: dict[str, Any]) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    r = amb.client.post(wipe(az, o_id, t["did"]), headers=hd, json=corpo)
    assert r.status_code == 422, r.text
    assert stato_wipe(amb, az, t["did"])[0] is None
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200  # positivo


def test_senza_autenticazione_401(amb: Amb, az: Azienda) -> None:
    o_id, _ = nuovo(amb, az, O)
    assert amb.client.post(wipe(az, o_id, uuid.uuid4()), json=CORPO).status_code == 401


# --- conferma ----------


def test_conferma_senza_richiesta_o_senza_consegna_e_409(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    r = ack(amb, t)
    assert r.status_code == 409, "nessuna richiesta"
    assert stato_wipe(amb, az, t["did"])[3] is None and sessione_aperta(amb, az, t["sessione"])
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200
    r = ack(amb, t)  # richiesto ma non ancora consegnato
    assert r.status_code == 409 and stato_wipe(amb, az, t["did"])[3] is None
    assert sessione_aperta(amb, az, t["sessione"])
    assert hs(amb, t).json()["wipe"] == "richiesto"
    assert ack(amb, t).status_code == 200  # positivo: dopo la consegna


def test_seconda_conferma_e_idempotente(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    chiedi(amb, az, hd, o_id, t["did"])
    hs(amb, t)
    prima = ack(amb, t, result="parziale_pendenti", pending_count=3)
    assert prima.status_code == 200
    # il telefono non ha visto la risposta: nuovo accesso (la vecchia sessione e chiusa), stesso dispositivo
    h = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    assert hs(amb, t, h).json()["wipe"] is None
    eventi_prima = len(amb.banco.audit.eventi)
    seconda = ack(amb, t, h, result="completo", pending_count=0)  # dichiarazione diversa: prevale la prima
    assert seconda.status_code == 200 and seconda.json() == prima.json()
    assert len(eventi(amb, titolo_offline.A_WIPE_CONFERMA)) == 1
    assert [
        e for e in amb.banco.audit.eventi[eventi_prima:] if e.action_code == titolo_offline.A_WIPE_CONFERMA
    ] == []
    assert stato_wipe(amb, az, t["did"])[4:6] == ("parziale_pendenti", 3)


def test_conferma_di_un_altro_dispositivo_o_installazione_e_404_uniforme(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    _, p_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t1, t2, tp = telefono(amb, az, o_nome), telefono(amb, az, o_nome), telefono(amb, az, p_nome)
    chiedi(amb, az, hd, o_id, t1["did"])
    hs(amb, t1)
    sconosciuta = uuid.uuid4()

    def invia(h: dict[str, str], istanza: Any) -> Any:
        corpo = {"app_instance_id": str(istanza), "result": "completo", "pending_count": 0}
        return amb.client.post(ACK, headers=h, json=corpo)

    non_legata = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    risposte = [
        invia(t2["h"], t1["istanza"]),  # sessione di un altro dispositivo
        invia(t1["h"], t2["istanza"]),  # altra installazione
        invia(t1["h"], sconosciuta),
        invia(tp["h"], t1["istanza"]),  # altro account
        invia(non_legata, t1["istanza"]),  # sessione non legata a nessun dispositivo
    ]
    assert [r.status_code for r in risposte] == [404] * 5
    assert len({r.text.replace(r.json()["correlation_id"], "") for r in risposte}) == 1
    assert stato_wipe(amb, az, t1["did"])[3] is None and sessione_aperta(amb, az, t1["sessione"])
    assert stato_wipe(amb, az, t2["did"])[3] is None and stato_wipe(amb, az, tp["did"])[3] is None
    assert ack(amb, t1).status_code == 200  # positivo
    d_h = amb.bearer(amb.login(az, d_nome))
    assert (
        amb.client.post(
            ACK,
            headers=d_h,
            json={"app_instance_id": str(t1["istanza"]), "result": "completo", "pending_count": 0},
        ).status_code
        == 403
    )
    assert amb.client.post(ACK, json={}).status_code == 401


@pytest.mark.parametrize(
    "corpo",
    [
        {"result": "completo", "pending_count": 3},
        {"result": "parziale_pendenti", "pending_count": 0},
        {"result": "parziale_pendenti", "pending_count": 10001},
        {"result": "parziale_pendenti", "pending_count": -1},
        {"result": "altro", "pending_count": 0},
        {"result": "completo"},
        {"result": "completo", "pending_count": 0, "extra": 1},
    ],
)
def test_conferma_validata(amb: Amb, az: Azienda, corpo: dict[str, Any]) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    t = telefono(amb, az, o_nome)
    chiedi(amb, az, amb.bearer(amb.login(az, d_nome)), o_id, t["did"])
    hs(amb, t)
    dati = {"app_instance_id": str(t["istanza"])} | corpo
    assert amb.client.post(ACK, headers=t["h"], json=dati).status_code == 422
    assert stato_wipe(amb, az, t["did"])[3] is None and sessione_aperta(amb, az, t["sessione"])
    assert ack(amb, t, result="parziale_pendenti", pending_count=10000).status_code == 200  # estremo valido


# --- sessione limitata su tutte le rotte ----------

# Rotte che non usano il ticket di accesso: login, rinnovo, logout, recupero (token propri), salute, link.
PUBBLICHE_O_AMMESSE = {
    "health_live", "health_ready", "auth_login", "auth_refresh", "auth_logout", "auth_totp_verify",
    "auth_password_initial_change", "auth_recovery_start", "auth_recovery_complete", "allegato_contenuto",
    "me_email_verification_complete",  # link con token proprio, nessun ticket
    # modulo piattaforma (DEC-55): ticket proprio, estraneo alla sessione limitata del tenant
    "platform_auth_login", "platform_auth_totp_verify", "platform_auth_refresh", "platform_auth_logout",
    "platform_tenants_create", "platform_tenants_list", "platform_tenants_initial_credentials",
    "platform_tenants_activation",  # W-CFG-009: stesso modulo, stesso ticket proprio
}  # fmt: skip
AMMESSE_DA_LIMITATA = {"me_sync_handshake", "me_sync_wipe_conferma"}
_PERIODO = "?from=2030-01-01&to=2030-01-02"
QUERY = {
    "eventi_recupero": "?ambito=tenant&dopo=0",
    "storico_operativo_elenco": _PERIODO,
    "sicurezza_audit_elenco": _PERIODO,
    "me_agenda": "?from=2030-06-03&to=2030-06-03",
    "me_turni": "?from=2030-06-03&to=2030-06-03",
    "me_file_carica": f"?client_file_id={uuid.uuid4()}",  # W-CHT-003
    "statistiche_report_file": "?format=pdf",  # W-REP-007
}

_MODELLO_ELENCO = {"label": "x", "dataset": "veicoli", "columns": ["codice"], "format": "csv"}

CORPI_FISSI: dict[str, dict[str, Any]] = {  # corpi con vincoli che lo schema OpenAPI non esprime
    "esportazioni_file": {"dataset": "veicoli", "columns": ["codice"], "format": "csv"},  # W-HUB-013
    "esportazioni_modello_crea": _MODELLO_ELENCO,
    "esportazioni_modello_cambia": _MODELLO_ELENCO,
    "account_crea": {
        "username": "mario.rossi", "display_name": "Mario Rossi", "role_code": "operatore",
        "site_ids": [str(uuid.uuid4())],
    },
    "account_modifica": {"display_name": "Mario Rossi"},
    "sedi_crea": {"code": "N1", "name": "Nuova sede", "timezone": "Europe/Rome"},  # W-CFG-002
    "qualifiche_crea": {"code": "N1", "label": "Nuova"},  # W-CFG-007
    "qualifiche_modifica": {"active": False},
    "dotazioni_crea": {"code": "N1", "label": "Nuova"},
    "dotazioni_modifica": {"active": False},
    "prestazioni_crea": {"code": "N1", "name": "Nuova", "revision": {"duration_s": 60}},
    "prestazioni_modifica": {"active": False},
    "marchio_modifica": {"display_name": "Nuovo nome"},  # W-CFG-005
    "me_email_verification_start": {"email": "mario@esempio.test", "current_password": "x"},
    "formati_excel_crea": {  # W-CFG-008: colonne diverse tra loro (vincolo che lo schema non esprime)
        "name": "Formato",
        "definition": {
            "layout": "righe", "first_data_row": 2, "operator_code": "A", "date": "B", "start": "C",
            "end": "D",
        },
    },
    "formati_excel_modifica": {"active": False},
    "me_visita_aperta": {"revision": "0" * 64},  # impronta: 64 cifre esadecimali
}  # fmt: skip


@pytest.fixture
def amb_completo(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    """Come `amb`, con recupero ed email verificata configurati: nessuna rotta risponde 503 per mancanza di
    configurazione (altrimenti il 503 maschererebbe la prova)."""
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(
            database_url=app_dsn, environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP,
            origini_ws=(ORIGINE_WEB,), url_pubblico=ORIGINE_WEB, email_adattatore="finto",
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
        posta=Posta.con_provider_finto(),
    )  # fmt: skip
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client, TestClient(app, base_url=ORIGINE_WEB))
    migrate.run(owner_dsn, "downgrade", "base")


def _valore(spec: dict[str, Any], schema: dict[str, Any]) -> Any:
    """Valore minimo valido dallo schema OpenAPI (tipi, formati, enum e vincoli di base)."""
    if "$ref" in schema:
        return _valore(spec, spec["components"]["schemas"][schema["$ref"].rsplit("/", 1)[1]])
    for chiave in ("anyOf", "oneOf"):
        if chiave in schema:
            scelte = [s for s in schema[chiave] if s.get("type") != "null"]
            return _valore(spec, scelte[0])
    if "const" in schema:
        return schema["const"]
    if "enum" in schema:
        return schema["enum"][0]
    tipo = schema.get("type")
    if tipo == "object":
        richiesti = schema.get("required", [])
        return {k: _valore(spec, v) for k, v in schema.get("properties", {}).items() if k in richiesti}
    if tipo == "array":
        return [_valore(spec, schema["items"]) for _ in range(schema.get("minItems", 0))]
    if tipo == "integer":
        return schema.get("minimum", 0)
    if tipo == "boolean":
        return True
    if schema.get("format") == "uuid":
        return str(uuid.uuid4())
    if schema.get("format") == "date-time":
        return "2030-01-01T00:00:00Z"
    if "pattern" in schema:
        return "motivo_x"  # il solo vincolo di questo tipo e il codice del motivo
    return "x" * max(1, schema.get("minLength", 1))


def test_sessione_limitata_ammette_solo_rinnovo_handshake_conferma_e_logout(amb_completo: Amb) -> None:
    amb = amb_completo
    az = azienda_nuova(amb.banco.owner)
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1, az.s2])
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    spec = amb.client.app.openapi()  # type: ignore[attr-defined]
    ids = {o["operationId"] for v in spec["paths"].values() for o in v.values()}
    assert AMMESSE_DA_LIMITATA <= ids and PUBBLICHE_O_AMMESSE <= ids, "classificazione obsoleta"

    # positivo: PRIMA del wipe le stesse rotte non rispondono con il codice di cancellazione
    def prova(h: dict[str, str]) -> dict[str, tuple[int, str]]:
        esiti: dict[str, tuple[int, str]] = {}
        for percorso, v in spec["paths"].items():
            for metodo, op in v.items():
                if op["operationId"] in PUBBLICHE_O_AMMESSE | AMMESSE_DA_LIMITATA:
                    continue
                url = percorso.replace("{tenant_id}", str(az.id))
                for p in op.get("parameters", []):
                    if p["in"] == "path" and f"{{{p['name']}}}" in url:
                        url = url.replace(f"{{{p['name']}}}", str(uuid.uuid4()))
                url += QUERY.get(op["operationId"], "")
                intest = dict(h) | (
                    {"If-Match": '"1"'}
                    if any(p.get("name") == "if-match" for p in op.get("parameters", []))
                    else {}
                )
                if any(p["name"].lower() == "x-hcm-file-name" for p in op.get("parameters", [])):
                    intest["X-HCM-File-Name"] = "a.pdf"
                kw: dict[str, Any] = {}
                if op["operationId"] in CORPI_FISSI:
                    kw["json"] = CORPI_FISSI[op["operationId"]]
                elif "requestBody" in op and "application/json" not in op["requestBody"]["content"]:
                    kw["content"] = b"x"  # W-CFG-005: corpo grezzo (logo PNG), non JSON
                    intest["Content-Type"] = next(iter(op["requestBody"]["content"]))
                elif "requestBody" in op:
                    kw["json"] = _valore(spec, op["requestBody"]["content"]["application/json"]["schema"])
                r = amb.client.request(metodo.upper(), url, headers=intest, **kw)
                corpo = r.json() if r.headers.get("content-type", "").startswith("application/") else {}
                esiti[op["operationId"]] = (r.status_code, str(corpo.get("code", "")))
        return esiti

    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200
    limitati = prova(t["h"])
    non_bloccati = {k: v for k, v in limitati.items() if v != (403, CODICE_LIMITE)}
    assert non_bloccati == {}, "ogni rotta autenticata e bloccata dalla sessione limitata"
    assert len(limitati) == len(ids) - len(PUBBLICHE_O_AMMESSE | AMMESSE_DA_LIMITATA) >= 25
    # i dati non sono cambiati e le rotte ammesse rispondono
    assert hs(amb, t).status_code == 200
    assert ack(amb, t).status_code == 200

    # controllo positivo: un telefono qualunque senza wipe NON riceve mai il codice di cancellazione
    altro = telefono(amb, az, o_nome)
    liberi = prova(altro["h"])
    assert CODICE_LIMITE not in {c for _, c in liberi.values()}


def test_il_rinnovo_e_il_logout_restano_ammessi_con_sessione_limitata(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    corpo = amb.login(az, o_nome, UA_ANDROID)
    h = amb.bearer(corpo)
    istanza = uuid.uuid4()
    assert amb.client.post(HANDSHAKE, headers=h, json={"app_instance_id": str(istanza)}).status_code == 200
    did = amb.righe(az, "SELECT id FROM device WHERE app_instance_id = %s", istanza)[0][0]
    assert chiedi(amb, az, hd, o_id, did).status_code == 200
    assert amb.client.get("/api/v1/me", headers=h).status_code == 403
    r = amb.client.post(
        "/api/v1/auth/refresh",
        headers={"User-Agent": UA_ANDROID},
        json={"refresh_token": corpo["refresh_token"]},
    )
    assert r.status_code == 200, r.text
    nuovo_h = amb.bearer(r.json())
    assert amb.client.get("/api/v1/me", headers=nuovo_h).status_code == 403, (
        "il nuovo ticket e ancora limitato"
    )
    assert (
        amb.client.post(HANDSHAKE, headers=nuovo_h, json={"app_instance_id": str(istanza)}).json()["wipe"]
        == "richiesto"
    )
    assert amb.client.post("/api/v1/auth/logout", headers=nuovo_h).status_code in (200, 204)
    assert (
        amb.client.post(HANDSHAKE, headers=nuovo_h, json={"app_instance_id": str(istanza)}).status_code == 401
    )


# --- revisione indipendente: corpo malformato, audit, frame, revoca, concorrenza ----------


def test_sessione_limitata_con_corpo_malformato_su_rotta_di_sede_e_403_mai_500(amb: Amb, az: Azienda) -> None:
    from tests.sede_ambiente import aggiungi_prova

    aggiungi_prova(amb.client.app, [], amb.banco.audit, amb.banco.orologio)  # type: ignore[arg-type]
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1, az.s2])
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    url = f"/api/v1/tenants/{az.id}/sites/{az.s1}/prova"
    # positivo: prima del wipe lo stesso corpo malformato e un 422 (non un 403 di cancellazione)
    prima = amb.client.post(url, headers=t["h"] | JSON, content=b"{non json")
    assert prima.status_code == 422
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200
    for corpo in (b"{non json", b'{"nota": 5}', b"{}"):
        r = amb.client.post(url, headers=t["h"] | JSON, content=corpo)
        assert r.status_code == 403 and codice(r) == CODICE_LIMITE, (corpo, r.status_code)
    # corpo valido: stesso esito
    r = amb.client.post(url, headers=t["h"], json={"nota": "x"})
    assert r.status_code == 403 and codice(r) == CODICE_LIMITE


JSON = {"Content-Type": "application/json"}


def test_403_di_cancellazione_lascia_un_audit_negato_al_minuto_per_sessione(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    altro = telefono(amb, az, o_nome)
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200
    assert eventi(amb, "sessione.limitata_negata") == [], "positivo: nessun audit prima della richiesta"
    for _ in range(3):
        assert amb.client.get("/api/v1/me", headers=t["h"]).status_code == 403
    negati = eventi(amb, "sessione.limitata_negata")
    assert len(negati) == 1, "al piu uno per sessione al minuto (in memoria, per replica)"
    e = negati[0]
    assert e.outcome == "negato" and e.reason_code == CODICE_LIMITE and e.actor_ref == o_id
    assert e.object_code != "" and e.target_ref is None
    assert str(t["istanza"]) not in repr(e) and t["h"]["Authorization"].split()[-1] not in repr(e)
    # un'altra sessione limitata ha il suo evento; il telefono non limitato non ne produce
    assert amb.client.get("/api/v1/me", headers=altro["h"]).status_code == 200
    assert len(eventi(amb, "sessione.limitata_negata")) == 1


def test_revoca_dopo_il_wipe_richiesto_chiude_anche_le_sessioni_limitate(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200
    assert sessione_aperta(amb, az, t["sessione"]), "positivo: limitata ma aperta"
    r = amb.client.post(revoca(az, o_id, t["did"]), headers=hd, json=MOTIVO)
    assert r.status_code == 200, r.text
    assert not sessione_aperta(amb, az, t["sessione"]), "la revoca chiude anche la sessione limitata"
    assert amb.stato_sessione(az, t["sessione"]) == ("admin", d_id)
    assert hs(amb, t).status_code == 401, "il telefono non puo piu consegnarsi il wipe"
    ric, _, cons, conf, *_ = stato_wipe(amb, az, t["did"])
    assert ric is not None and cons is None and conf is None, "il wipe resta richiesto, non consegnato"


def test_wipe_e_primo_handshake_concorrenti_convergono(amb: Amb, az: Azienda) -> None:
    import threading

    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    corpo = amb.login(az, o_nome, UA_ANDROID)  # seconda sessione, non ancora legata al dispositivo
    h2 = amb.bearer(corpo)
    barriera = threading.Barrier(2)
    esiti: dict[str, Any] = {}

    def lancia(nome: str, fn: Any) -> None:
        barriera.wait()
        esiti[nome] = fn()

    fili = [
        threading.Thread(target=lancia, args=("wipe", lambda: chiedi(amb, az, hd, o_id, t["did"]))),
        threading.Thread(
            target=lancia,
            args=(
                "hs",
                lambda: amb.client.post(HANDSHAKE, headers=h2, json={"app_instance_id": str(t["istanza"])}),
            ),
        ),
    ]
    for f in fili:
        f.start()
    for f in fili:
        f.join(30)
    assert esiti["wipe"].status_code == 200, esiti["wipe"].text
    assert esiti["hs"].status_code == 200, esiti["hs"].text
    # in ogni ordine: la nuova sessione e legata al dispositivo, e limitata, e il wipe e consegnabile
    assert amb.righe(az, "SELECT device_id FROM session WHERE id = %s", corpo["session_id"])[0][0] == t["did"]
    assert amb.client.get("/api/v1/me", headers=h2).status_code == 403
    r = amb.client.post(HANDSHAKE, headers=h2, json={"app_instance_id": str(t["istanza"])})
    assert r.status_code == 200 and r.json()["wipe"] == "richiesto"
    assert ack(amb, t, h2).status_code == 200
    assert not sessione_aperta(amb, az, corpo["session_id"]) and not sessione_aperta(amb, az, t["sessione"])


# --- DEC-46 (W1): installazione riusata dopo il wipe confermato ----------


def righe_istanza(amb: Amb, az: Azienda, istanza: Any) -> list[tuple[Any, ...]]:
    return amb.righe(
        az,
        "SELECT id, revoked_at IS NULL, wipe_ack_at IS NOT NULL FROM device WHERE app_instance_id = %s "
        "ORDER BY revoked_at IS NULL, id",
        istanza,
    )


def cancella(amb: Amb, az: Azienda, hd: dict[str, str], o_id: Any, t: dict[str, Any]) -> None:
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200
    assert hs(amb, t).json()["wipe"] == "richiesto"
    assert ack(amb, t).status_code == 200


def test_installazione_riusata_dopo_il_wipe_confermato_si_cancella_di_nuovo(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    vecchio = t["did"]
    cancella(amb, az, hd, o_id, t)
    prima = stato_wipe(amb, az, vecchio)
    # positivo: la sessione appena aperta e legata a una riga NUOVA e attiva
    h2 = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r = hs(amb, t, h2)
    assert r.status_code == 200 and r.json()["wipe"] is None and r.json()["device_revoked"] is False
    righe = righe_istanza(amb, az, t["istanza"])
    assert len(righe) == 2 and righe[0] == (vecchio, False, True) and righe[1][1:] == (True, False)
    nuovo_id = righe[1][0]
    assert nuovo_id != vecchio
    assert hs(amb, t, h2).json()["device_revoked"] is False and len(righe_istanza(amb, az, t["istanza"])) == 2
    # l'elenco mostra entrambe le righe
    elenco = {i["id"]: i for i in amb.client.get(lista(az, o_id), headers=hd).json()["items"]}
    assert elenco[str(vecchio)]["wipe"]["status"] == "confermato"
    assert (
        elenco[str(nuovo_id)]["wipe"]["status"] == "nessuno"
        and elenco[str(nuovo_id)]["revoked_reason"] is None
    )
    # nuovo wipe sulla riga nuova: richiesta, consegna, conferma; i dati della riga vecchia non cambiano
    assert chiedi(amb, az, hd, o_id, nuovo_id).status_code == 200
    assert amb.client.get("/api/v1/me", headers=h2).status_code == 403
    assert hs(amb, t, h2).json()["wipe"] == "richiesto"
    c = ack(amb, t, h2, result="parziale_pendenti", pending_count=2)
    assert c.status_code == 200 and c.json()["result"] == "parziale_pendenti", c.text
    assert not sessione_aperta(
        amb, az, h2 and amb.righe(az, "SELECT id FROM session WHERE device_id = %s", nuovo_id)[0][0]
    )
    assert stato_wipe(amb, az, vecchio) == prima
    assert stato_wipe(amb, az, nuovo_id)[3] is not None and len(righe_istanza(amb, az, t["istanza"])) == 2
    # ripetuta la conferma sulla riga nuova: 200 idempotente (la sessione e chiusa: 401 e atteso)
    assert ack(amb, t, h2).status_code == 401
    # una seconda richiesta di wipe sulla riga vecchia confermata resta 200 idempotente
    assert chiedi(amb, az, hd, o_id, vecchio).status_code == 200
    assert stato_wipe(amb, az, vecchio) == prima and len(righe_istanza(amb, az, t["istanza"])) == 2


def test_wipe_ack_ripetuto_dopo_conferma_e_idempotente_senza_creare_righe(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    assert chiedi(amb, az, hd, o_id, t["did"]).status_code == 200
    assert hs(amb, t).json()["wipe"] == "richiesto"
    primo = ack(amb, t)
    assert primo.status_code == 200
    # nuovo accesso: l'handshake dopo la conferma crea la riga nuova (DEC-46)
    assert len(righe_istanza(amb, az, t["istanza"])) == 1
    h2 = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    assert hs(amb, t, h2).json()["device_revoked"] is False
    assert len(righe_istanza(amb, az, t["istanza"])) == 2
    # ripetizione dell'ack da una sessione legata alla riga nuova: 200 idempotente sulla riga confermata,
    # stessa risposta, nessuna riga creata, nessun audit di conferma in piu
    n_eventi = len(eventi(amb, titolo_offline.A_WIPE_CONFERMA))
    seconda = ack(amb, t, h2, result="parziale_pendenti", pending_count=9)
    assert seconda.status_code == 200 and seconda.json() == primo.json()
    assert len(righe_istanza(amb, az, t["istanza"])) == 2
    assert len(eventi(amb, titolo_offline.A_WIPE_CONFERMA)) == n_eventi == 1
    assert stato_wipe(amb, az, t["did"])[4:6] == ("completo", 0)
    # negativo: una sessione legata a un'ALTRA installazione non conferma questa (404 uniforme)
    altro = telefono(amb, az, o_nome)
    assert ack(amb, t, altro["h"]).status_code == 404


def test_senza_wipe_o_con_wipe_non_confermato_la_riga_non_cambia(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    # revocato senza wipe: resta revocato, nessuna riga nuova
    t1 = telefono(amb, az, o_nome)
    assert amb.client.post(revoca(az, o_id, t1["did"]), headers=hd, json=MOTIVO).status_code == 200
    h = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r = hs(amb, t1, h)
    assert r.status_code == 200 and r.json()["device_revoked"] is True and r.json()["wipe"] is None
    assert len(righe_istanza(amb, az, t1["istanza"])) == 1
    # wipe richiesto e non confermato: si consegna, nessuna riga nuova
    t2 = telefono(amb, az, o_nome)
    assert chiedi(amb, az, hd, o_id, t2["did"]).status_code == 200
    h = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    assert hs(amb, t2, h).json()["wipe"] == "richiesto"
    assert hs(amb, t2, h).json()["wipe"] == "richiesto"
    assert len(righe_istanza(amb, az, t2["istanza"])) == 1


def test_secondo_ciclo_e_terzo_riuso_e_revoca_della_riga_nuova_senza_wipe(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    cancella(amb, az, hd, o_id, t)
    h2 = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    assert hs(amb, t, h2).json()["device_revoked"] is False
    n2 = righe_istanza(amb, az, t["istanza"])[1][0]  # l'attiva e l'ultima
    t2 = {**t, "h": h2, "did": n2}
    cancella(amb, az, hd, o_id, t2)
    h3 = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    assert hs(amb, t, h3).json()["device_revoked"] is False
    righe = righe_istanza(amb, az, t["istanza"])
    assert sorted(x[1:] for x in righe) == [(False, True), (False, True), (True, False)]
    assert righe[2][1:] == (True, False)  # l'ordinamento mette l'attiva per ultima
    n3 = righe[2][0]
    # revoca (senza wipe) della terza riga: resta revocata, nessuna quarta riga
    assert amb.client.post(revoca(az, o_id, n3), headers=hd, json=MOTIVO).status_code == 200
    h4 = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r = hs(amb, t, h4)
    assert r.json()["device_revoked"] is True and len(righe_istanza(amb, az, t["istanza"])) == 3


def test_due_handshake_concorrenti_dopo_la_conferma_creano_una_sola_riga_attiva(
    amb: Amb, az: Azienda
) -> None:
    import threading

    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    hd = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)
    cancella(amb, az, hd, o_id, t)
    h1, h2 = (amb.bearer(amb.login(az, o_nome, UA_ANDROID)) for _ in range(2))
    barriera = threading.Barrier(2)
    esiti: list[Any] = []

    def lancia(h: dict[str, str]) -> None:
        barriera.wait()
        esiti.append(hs(amb, t, h))

    fili = [threading.Thread(target=lancia, args=(h,)) for h in (h1, h2)]
    for f in fili:
        f.start()
    for f in fili:
        f.join(30)
    assert [e.status_code for e in esiti] == [200, 200], [e.text for e in esiti]
    assert all(e.json()["device_revoked"] is False for e in esiti)
    righe = righe_istanza(amb, az, t["istanza"])
    assert len(righe) == 2 and sum(1 for x in righe if x[1]) == 1
    attiva = next(x[0] for x in righe if x[1])
    assert amb.righe(az, "SELECT count(*) FROM session WHERE device_id = %s", attiva) == [(2,)]
