"""Dispositivi di altri account (W-SEC-007 parte 1; REQ-SEC-007, CA-SEC-007-01): elenco e revoca di D e A.

API con ruolo applicativo reale (RLS forzata), ticket HMAC veri, orologio finto, PostgreSQL reale. Dati
sintetici. Ogni prova negativa ha il suo controllo positivo. Il wipe (richiesta, consegna, conferma) non e
di questa parte: qui si legge solo lo stato delle colonne della migrazione 0018.
"""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import contesto, dispositivi_altrui, openapi, permessi
from tests import test_sessioni_altrui as base
from tests.account_ambiente import T0, Azienda, azienda_nuova
from tests.test_sessioni_altrui import UA_ANDROID, A, Amb, D, O, nega_con_deny, nuovo

amb = base.amb  # le fixture della famiglia W-SEC-006 (database, applicazione, aziende sintetiche)
az = base.az

pytestmark = pytest.mark.db
HANDSHAKE = "/api/v1/me/sync/handshake"
MOTIVO = {"reason_code": "dispositivo_perso"}


def lista(az: Azienda | uuid.UUID, account_id: Any) -> str:
    t = az.id if isinstance(az, Azienda) else az
    return f"/api/v1/tenants/{t}/accounts/{account_id}/devices"


def revoca(az: Azienda | uuid.UUID, account_id: Any, device_id: Any) -> str:
    return f"{lista(az, account_id)}/{device_id}/revoke"


def telefono(amb: Amb, az: Azienda, nome: str, istanza: uuid.UUID | None = None) -> dict[str, Any]:
    """Un telefono Android: accesso e handshake. Restituisce intestazioni, istanza, sessione e dispositivo."""
    istanza = istanza or uuid.uuid4()
    corpo = amb.login(az, nome, UA_ANDROID)
    h = amb.bearer(corpo)
    r = amb.client.post(HANDSHAKE, headers=h, json={"app_instance_id": str(istanza)})
    assert r.status_code == 200, r.text
    did = amb.righe(az, "SELECT id FROM device WHERE app_instance_id = %s", istanza)[0][0]
    return {"h": h, "istanza": istanza, "sessione": corpo["session_id"], "did": did, "risposta": r.json()}


def stato(amb: Amb, az: Azienda, did: Any) -> tuple[Any, ...]:
    return amb.righe(
        az, "SELECT revoked_reason, wipe_requested_at, wipe_ack_at FROM device WHERE id = %s", did
    )[0]


def eventi(amb: Amb, azione: str) -> list[Any]:
    return [e for e in amb.banco.audit.eventi if e.action_code == azione]


def test_catalogo_e_chiave_di_permesso() -> None:
    assert permessi.ha_base(D, "sessioni.ordinari.gestire") and permessi.ha_base(
        A, "sessioni.ordinari.gestire"
    )
    assert not permessi.ha_base(O, "sessioni.ordinari.gestire")


def test_contratto_openapi_dispositivi() -> None:
    spec = openapi.contract()
    base = "/api/v1/tenants/{tenant_id}/accounts/{account_id}/devices"
    elenco = spec["paths"][base]["get"]
    rev = spec["paths"][f"{base}/{{device_id}}/revoke"]["post"]
    assert elenco["operationId"] == "dispositivi_account_elenco"
    assert rev["operationId"] == "dispositivi_account_revoca"
    for op in (elenco, rev):
        assert set(op["responses"]) >= {"200", "401", "403", "404", "422", "503"}
        assert "if-match" not in {p["name"].lower() for p in op.get("parameters", [])}
    schemi = spec["components"]["schemas"]
    assert set(schemi["DispositivoAccount"]["properties"]) == {
        "id", "platform", "created_at", "last_seen_at", "revoked_at", "revoked_reason", "wipe",
    }  # fmt: skip
    for nome in ("DispositivoAccount", "ElencoDispositiviAccount", "StatoWipe", "RichiestaRevocaDispositivo"):
        assert "app_instance_id" not in str(schemi[nome]), nome
    assert schemi["RichiestaRevocaDispositivo"]["required"] == ["reason_code"]


def test_d_elenca_e_revoca_un_dispositivo_il_resto_continua(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1, az.s2])
    h = amb.bearer(amb.login(az, d_nome))
    t1, t2 = telefono(amb, az, o_nome), telefono(amb, az, o_nome)
    assert t1["risposta"]["grants"], "positivo: prima della revoca il telefono ha titoli"

    r = amb.client.get(lista(az, o_id), headers=h)
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["truncated"] is False and {i["id"] for i in corpo["items"]} == {
        str(t1["did"]),
        str(t2["did"]),
    }
    for item in corpo["items"]:
        assert item["platform"] == "android" and item["revoked_at"] is None and item["revoked_reason"] is None
        assert item["wipe"] == {
            "status": "nessuno", "requested_at": None, "delivered_at": None, "acknowledged_at": None,
            "result": None, "pending_count": None,
        }  # fmt: skip
    for istanza in (t1["istanza"], t2["istanza"]):
        assert str(istanza) not in r.text and "app_instance_id" not in r.text, "mai l'installazione"
    assert [e.outcome for e in eventi(amb, dispositivi_altrui.A_ELENCO)] == ["consentito"]

    eventi_prima = len(amb.banco.audit.eventi)
    r = amb.client.post(revoca(az, o_id, t1["did"]), headers=h, json=MOTIVO)
    assert r.status_code == 200, r.text
    assert r.json()["revoked_reason"] == "admin" and r.json()["revoked_at"] is not None
    assert r.json()["id"] == str(t1["did"]) and str(t1["istanza"]) not in r.text
    assert stato(amb, az, t1["did"])[0] == "admin" and stato(amb, az, t2["did"])[0] is None
    assert amb.righe(az, "SELECT revoked_reason, revoked_by FROM session WHERE id = %s", t1["sessione"]) == [
        ("admin", d_id)
    ]
    assert amb.righe(az, "SELECT revoked_reason FROM session WHERE id = %s", t2["sessione"]) == [(None,)]
    titoli = amb.righe(az, "SELECT device_id, revoked_reason FROM offline_grant ORDER BY device_id")
    assert {(x[0], x[1]) for x in titoli if x[0] == t1["did"]} == {(t1["did"], "device")}
    assert {x[1] for x in titoli if x[0] == t2["did"]} == {None}

    # il telefono revocato: ticket morto (401); l'altro continua; un nuovo accesso vede device_revoked
    assert (
        amb.client.post(HANDSHAKE, headers=t1["h"], json={"app_instance_id": str(t1["istanza"])}).status_code
        == 401
    )
    assert (
        amb.client.post(HANDSHAKE, headers=t2["h"], json={"app_instance_id": str(t2["istanza"])}).status_code
        == 200
    )
    # idempotenza (prima che il telefono si riconnetta): 200, stesso stato, nessun nuovo evento
    prima = len(amb.banco.audit.eventi)
    again = amb.client.post(revoca(az, o_id, t1["did"]), headers=h, json=MOTIVO)
    assert again.status_code == 200 and again.json() == r.json()
    assert len(eventi(amb, dispositivi_altrui.A_REVOCA)) == 1 and len(amb.banco.audit.eventi) == prima

    nuovo_accesso = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r2 = amb.client.post(HANDSHAKE, headers=nuovo_accesso, json={"app_instance_id": str(t1["istanza"])})
    assert r2.status_code == 200 and r2.json()["device_revoked"] is True and r2.json()["grants"] == []

    # audit: un solo evento, codici fissi, bersaglio il dispositivo, soggetto l'account; mai segreti
    ev = eventi(amb, dispositivi_altrui.A_REVOCA)
    assert len(ev) == 1 and ev[0].outcome == "consentito" and ev[0].reason_code == "dispositivo_perso"
    assert ev[0].target_ref == t1["did"] and ev[0].subject_account_ref == o_id and ev[0].actor_ref == d_id
    assert ev[0].target_type == "device" and ev[0].object_code == "device"
    nuovi = amb.banco.audit.eventi[eventi_prima:]
    assert str(t1["istanza"]) not in repr(nuovi) and t1["h"]["Authorization"].split()[1] not in repr(nuovi)

    # dati intatti: account, sedi, dispositivi e l'altra sessione
    assert amb.righe(az, "SELECT status FROM account WHERE id = %s", o_id) == [("attivo",)]
    assert amb.righe(az, "SELECT count(*) FROM device WHERE account_id = %s", o_id) == [(2,)]
    assert amb.viva({"ticket": nuovo_accesso["Authorization"].split()[1]})
    lista_dopo = amb.client.get(lista(az, o_id), headers=h).json()["items"]
    assert {i["id"]: i["revoked_reason"] for i in lista_dopo} == {
        str(t1["did"]): "admin",
        str(t2["did"]): None,
    }


def test_revoca_chiude_il_websocket_del_telefono(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    h = amb.bearer(amb.login(az, d_nome))
    t1, t2 = telefono(amb, az, o_nome), telefono(amb, az, o_nome)
    with (
        amb.client.websocket_connect("/api/v1/ws", headers=t1["h"]) as ws1,
        amb.client.websocket_connect("/api/v1/ws", headers=t2["h"]) as ws2,
    ):
        assert amb.client.post(revoca(az, o_id, t1["did"]), headers=h, json=MOTIVO).status_code == 200
        assert ws1.receive_json() == {"kind": "session_revoked"}
        ws2.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
        assert ws2.receive_json()["kind"] == "error", "positivo: l'altro WebSocket e aperto"


def test_a_elenca_e_revoca_un_operatore_del_proprio_ambito(amb: Amb, az: Azienda) -> None:
    a_id, a_nome = nuovo(amb, az, A, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    h = amb.bearer(amb.login(az, a_nome))
    t = telefono(amb, az, o_nome)
    assert [i["id"] for i in amb.client.get(lista(az, o_id), headers=h).json()["items"]] == [str(t["did"])]
    r = amb.client.post(revoca(az, o_id, t["did"]), headers=h, json=MOTIVO)
    assert r.status_code == 200 and r.json()["revoked_reason"] == "admin"
    assert amb.righe(az, "SELECT revoked_by FROM session WHERE id = %s", t["sessione"]) == [(a_id,)]
    assert (
        amb.client.post(HANDSHAKE, headers=t["h"], json={"app_instance_id": str(t["istanza"])}).status_code
        == 401
    )


def test_stato_del_wipe_nell_elenco(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    h = amb.bearer(amb.login(az, d_nome))
    t = telefono(amb, az, o_nome)

    def passo(sql: str, *args: Any) -> dict[str, Any]:
        amb.righe(az, sql, *args)
        item = amb.client.get(lista(az, o_id), headers=h).json()["items"][0]
        wipe: dict[str, Any] = item["wipe"]
        return wipe

    w = passo(
        "UPDATE device SET wipe_requested_at = %s, wipe_requested_by = %s WHERE id = %s RETURNING 1",
        T0,
        d_id,
        t["did"],
    )
    assert w["status"] == "richiesto" and w["requested_at"].startswith("2030-01-07T08:00")
    w = passo(
        "UPDATE device SET wipe_delivered_at = %s WHERE id = %s RETURNING 1",
        T0 + timedelta(minutes=1),
        t["did"],
    )
    assert w["status"] == "consegnato" and w["delivered_at"] is not None and w["result"] is None
    w = passo(
        "UPDATE device SET wipe_ack_at = %s, wipe_result = 'parziale_pendenti', wipe_pending_count = 4 "
        "WHERE id = %s RETURNING 1", T0 + timedelta(minutes=2), t["did"],
    )  # fmt: skip
    assert w["status"] == "confermato" and w["result"] == "parziale_pendenti" and w["pending_count"] == 4
    assert str(d_id) not in str(w), "l'attore del wipe non esce dall'elenco"
    # un dispositivo con wipe confermato si puo ancora revocare (il trigger ammette la revoca NULL -> valore)
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=h, json=MOTIVO).status_code == 200


# --- negativi ----------


def test_un_operatore_riceve_403_e_non_legge_nulla(amb: Amb, az: Azienda) -> None:
    o1, n1 = nuovo(amb, az, O)
    o2, n2 = nuovo(amb, az, O)
    t2 = telefono(amb, az, n2)
    h = amb.bearer(amb.login(az, n1))
    amb.banco.audit.eventi.clear()
    assert amb.client.get(lista(az, o2), headers=h).status_code == 403
    assert amb.client.post(revoca(az, o2, t2["did"]), headers=h, json=MOTIVO).status_code == 403
    assert amb.client.get(lista(az, o1), headers=h).status_code == 403  # nemmeno i propri
    assert amb.client.post(revoca(az, o1, uuid.uuid4()), headers=h, json=MOTIVO).status_code == 403
    assert {e.reason_code for e in amb.banco.audit.eventi if e.outcome == "negato"} == {
        "ruolo_non_consentito"
    }
    assert stato(amb, az, t2["did"])[0] is None and amb.viva({"ticket": h["Authorization"].split()[1]})
    d_nome = nuovo(amb, az, D)[1]
    assert (
        amb.client.get(lista(az, o2), headers=amb.bearer(amb.login(az, d_nome))).status_code == 200
    )  # positivo


def test_a_con_ambito_parziale_riceve_403_e_d_no(amb: Amb, az: Azienda) -> None:
    _, a_nome = nuovo(amb, az, A, [az.s1])
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1, az.s2])  # l'operatore sta anche in s2: A non lo copre
    t = telefono(amb, az, o_nome)
    ha, hd = amb.bearer(amb.login(az, a_nome)), amb.bearer(amb.login(az, d_nome))
    amb.banco.audit.eventi.clear()
    assert amb.client.get(lista(az, o_id), headers=ha).status_code == 403
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=ha, json=MOTIVO).status_code == 403
    assert {e.reason_code for e in amb.banco.audit.eventi if e.outcome == "negato"} == {
        "ambito_insufficiente"
    }
    assert stato(amb, az, t["did"])[0] is None and amb.viva({"ticket": t["h"]["Authorization"].split()[1]})
    assert amb.client.get(lista(az, o_id), headers=hd).status_code == 200  # positivo: D copre entrambe


def test_un_a_fuori_ambito_non_vede_l_operatore(amb: Amb, az: Azienda) -> None:
    _, a_nome = nuovo(amb, az, A, [az.s1])
    o_id, o_nome = nuovo(amb, az, O, [az.s2])
    t = telefono(amb, az, o_nome)
    h = amb.bearer(amb.login(az, a_nome))
    inesistente = amb.client.get(lista(az, uuid.uuid4()), headers=h)
    fuori = amb.client.get(lista(az, o_id), headers=h)
    assert fuori.status_code == 404 and fuori.status_code == inesistente.status_code
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=h, json=MOTIVO).status_code == 404
    assert stato(amb, az, t["did"])[0] is None


def test_deny_individuale_toglie_la_chiave(amb: Amb, az: Azienda) -> None:
    d_id, _ = nuovo(amb, az, D, [az.s1, az.s2])
    a_id, a_nome = nuovo(amb, az, A, [az.s1])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    t = telefono(amb, az, o_nome)
    ha = amb.bearer(amb.login(az, a_nome))
    assert amb.client.get(lista(az, o_id), headers=ha).status_code == 200  # positivo prima del deny
    nega_con_deny(amb, az, a_id, "sessioni.ordinari.gestire", az.s1, d_id)
    amb.banco.audit.eventi.clear()
    assert amb.client.get(lista(az, o_id), headers=ha).status_code == 403
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=ha, json=MOTIVO).status_code == 403
    assert {e.reason_code for e in amb.banco.audit.eventi if e.outcome == "negato"} == {"permesso_negato"}
    assert stato(amb, az, t["did"])[0] is None


def test_su_se_stessi_e_su_bersagli_non_operatori(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    a_id, a_nome = nuovo(amb, az, A, [az.s1])
    hd = amb.bearer(amb.login(az, d_nome))
    ha = amb.bearer(amb.login(az, a_nome))
    amb.banco.audit.eventi.clear()
    assert amb.client.get(lista(az, d_id), headers=hd).status_code == 403
    assert amb.client.post(revoca(az, a_id, uuid.uuid4()), headers=ha, json=MOTIVO).status_code == 403
    assert {e.reason_code for e in amb.banco.audit.eventi if e.outcome == "negato"} == {"auto_gestione"}
    # un D o un A bersaglio non ha dispositivi: 404 uniforme (A verso D: non gestibile, comunque 404)
    assert amb.client.get(lista(az, a_id), headers=hd).status_code == 404
    assert amb.client.get(lista(az, d_id), headers=ha).status_code == 404
    assert amb.client.post(revoca(az, a_id, uuid.uuid4()), headers=hd, json=MOTIVO).status_code == 404


def test_cross_tenant_e_dispositivo_di_un_altro_account_sono_404_uniformi(amb: Amb) -> None:
    a, b = azienda_nuova(amb.banco.owner), azienda_nuova(amb.banco.owner)
    _, da_nome = nuovo(amb, a, D)
    oa_id, oa_nome = nuovo(amb, a, O)
    oa2_id, oa2_nome = nuovo(amb, a, O)
    ob_id, ob_nome = nuovo(amb, b, O)
    ta, ta2, tb = telefono(amb, a, oa_nome), telefono(amb, a, oa2_nome), telefono(amb, b, ob_nome)
    h = amb.bearer(amb.login(a, da_nome))
    inesistente = amb.client.get(lista(a, uuid.uuid4()), headers=h)
    altrui = [
        amb.client.get(lista(a, ob_id), headers=h),  # account di B nel percorso di A
        amb.client.post(revoca(a, ob_id, tb["did"]), headers=h, json=MOTIVO),
        amb.client.get(lista(b, ob_id), headers=h),  # percorso di B con l'identita di A
        amb.client.post(revoca(b, ob_id, tb["did"]), headers=h, json=MOTIVO),
        amb.client.post(
            revoca(a, oa_id, tb["did"]), headers=h, json=MOTIVO
        ),  # dispositivo di B su account di A
        amb.client.post(
            revoca(a, oa_id, ta2["did"]), headers=h, json=MOTIVO
        ),  # dispositivo di un altro account
        amb.client.post(revoca(a, oa_id, uuid.uuid4()), headers=h, json=MOTIVO),  # inesistente
    ]
    assert [r.status_code for r in altrui] == [404] * 7
    assert {r.content.replace(r.json()["correlation_id"].encode(), b"") for r in altrui[:2] + altrui[4:]} == {
        inesistente.content.replace(inesistente.json()["correlation_id"].encode(), b"")
    }, "stessa risposta di un id inesistente"
    assert stato(amb, b, tb["did"])[0] is None and stato(amb, a, ta2["did"])[0] is None
    assert stato(amb, a, ta["did"])[0] is None and amb.viva({"ticket": tb["h"]["Authorization"].split()[1]})
    assert amb.client.post(revoca(a, oa_id, ta["did"]), headers=h, json=MOTIVO).status_code == 200  # positivo
    assert oa2_id and stato(amb, a, ta2["did"])[0] is None


@pytest.mark.parametrize(
    "corpo",
    [
        {},
        {"reason_code": "X"},
        {"reason_code": "con spazi"},
        {"reason_code": "ab"},
        {"reason_code": "dispositivo_perso", "x": 1},
        {"reason_code": "telefono_smarrito"},  # forma valida ma fuori dall'elenco chiuso (W-SEC-012)
    ],
)
def test_il_motivo_e_un_codice_e_il_corpo_e_chiuso(amb: Amb, az: Azienda, corpo: dict[str, Any]) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    t = telefono(amb, az, o_nome)
    h = amb.bearer(amb.login(az, d_nome))
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=h, json=corpo).status_code == 422
    assert stato(amb, az, t["did"])[0] is None
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=h, json=MOTIVO).status_code == 200  # positivo


def test_senza_autenticazione_401(amb: Amb, az: Azienda) -> None:
    o_id, _ = nuovo(amb, az, O)
    assert amb.client.get(lista(az, o_id)).status_code == 401
    assert amb.client.post(revoca(az, o_id, uuid.uuid4()), json=MOTIVO).status_code == 401


def test_la_revoca_del_proprietario_resta_com_era(amb: Amb, az: Azienda) -> None:
    """La generalizzazione di `chiudi_dispositivo` non cambia la revoca del proprietario (motivo `user`)."""
    from hcm_backend import titolo_offline

    _, o_nome = nuovo(amb, az, O)
    t = telefono(amb, az, o_nome)
    altra = amb.bearer(amb.login(az, o_nome, UA_ANDROID))  # un'altra sessione dello stesso proprietario
    s, s2 = (amb.banco.emettitore.verifica_ticket(x["Authorization"].split()[1]) for x in (t["h"], altra))
    assert s is not None and s2 is not None
    from tests.auth_ambiente import esegui

    async def scenario(engine: Any) -> Any:
        sv = titolo_offline.ServizioTitoloOffline(engine, amb.banco.audit, amb.banco.orologio)
        return await sv.revoca_dispositivo(s, t["did"]), await sv.revoca_dispositivo(s2, t["did"])

    assert esegui(amb.banco.app, scenario) == (True, False)
    assert stato(amb, az, t["did"])[0] == "user"
    assert amb.righe(az, "SELECT revoked_reason FROM session WHERE id = %s", t["sessione"]) == [
        ("user_revoke",)
    ]


def test_deny_su_una_sola_sede_dell_operatore_da_403(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    a_id, a_nome = nuovo(amb, az, A, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1, az.s2])
    t = telefono(amb, az, o_nome)
    ha = amb.bearer(amb.login(az, a_nome))
    assert amb.client.get(lista(az, o_id), headers=ha).status_code == 200  # positivo prima del deny
    nega_con_deny(amb, az, a_id, "sessioni.ordinari.gestire", az.s2, d_id)
    assert amb.client.get(lista(az, o_id), headers=ha).status_code == 403
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=ha, json=MOTIVO).status_code == 403
    assert stato(amb, az, t["did"])[0] is None
    hd = amb.bearer(amb.login(az, d_nome))
    assert amb.client.get(lista(az, o_id), headers=hd).status_code == 200  # positivo: D non e toccato


def test_deny_della_chiave_ordinari_non_si_scrive_per_d_e_d_resta_abilitato(amb: Amb, az: Azienda) -> None:
    """Un `deny` ha per bersaglio solo operatori e amministrativi (trigger DB): per D non puo esistere, quindi
    non puo togliergli la chiave; D continua a elencare e revocare."""
    d_id, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    t = telefono(amb, az, o_nome)
    with pytest.raises(psycopg.errors.CheckViolation):
        nega_con_deny(amb, az, d_id, "sessioni.ordinari.gestire", None, d_id)
    hd = amb.bearer(amb.login(az, d_nome))
    assert amb.client.get(lista(az, o_id), headers=hd).status_code == 200
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=hd, json=MOTIVO).status_code == 200


def test_seconda_revoca_con_sole_sessioni_scadute_non_scrive_ne_notifica(amb: Amb, az: Azienda) -> None:
    from hcm_backend import titolo_offline
    from tests.auth_ambiente import esegui

    _, o_nome = nuovo(amb, az, O)
    t = telefono(amb, az, o_nome)
    s = amb.banco.emettitore.verifica_ticket(t["h"]["Authorization"].split()[1])
    assert s is not None

    async def scenario(engine: Any) -> Any:
        sv = titolo_offline.ServizioTitoloOffline(engine, amb.banco.audit, amb.banco.orologio)
        return await sv.revoca_dispositivo(s, t["did"])

    assert esegui(amb.banco.app, scenario) is True
    # un nuovo accesso lega una sessione al dispositivo revocato; poi scade (scadenza assoluta)
    nuovo_h = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r = amb.client.post(HANDSHAKE, headers=nuovo_h, json={"app_instance_id": str(t["istanza"])})
    assert r.status_code == 200 and r.json()["device_revoked"] is True
    assert (
        len(amb.righe(az, "SELECT 1 FROM session WHERE device_id = %s AND revoked_at IS NULL", t["did"])) == 1
    )
    amb.banco.avanza(days=400)
    prima = len(amb.banco.audit.eventi)

    proprietario = amb.righe(az, "SELECT account_id FROM device WHERE id = %s", t["did"])[0][0]

    async def chiusura(engine: Any) -> Any:
        sv = titolo_offline.ServizioTitoloOffline(engine, amb.banco.audit, amb.banco.orologio)
        async with contesto.transazione_async(engine, az.id) as conn:
            return await sv.chiudi_dispositivo(
                conn, az.id, proprietario, t["did"], uuid.uuid4(), "user", amb.banco.orologio()
            )

    ora, chiuse = esegui(amb.banco.app, chiusura)
    assert (ora, chiuse) == (False, []) and len(amb.banco.audit.eventi) == prima


def test_revoca_dopo_un_nuovo_accesso_sul_dispositivo_gia_revocato(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O, [az.s1])
    t = telefono(amb, az, o_nome)
    h = amb.bearer(amb.login(az, d_nome))
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=h, json=MOTIVO).status_code == 200
    # nuovo accesso: l'handshake lega una nuova sessione al dispositivo gia revocato (device_revoked)
    nuovo_h = amb.bearer(amb.login(az, o_nome, UA_ANDROID))
    r = amb.client.post(HANDSHAKE, headers=nuovo_h, json={"app_instance_id": str(t["istanza"])})
    assert r.status_code == 200 and r.json()["device_revoked"] is True
    legate = amb.righe(az, "SELECT id FROM session WHERE device_id = %s AND revoked_at IS NULL", t["did"])
    assert len(legate) == 1, "la nuova sessione e legata al dispositivo revocato"
    eventi_prima = len(eventi(amb, dispositivi_altrui.A_REVOCA))
    # il dispositivo e gia revocato: la ripetizione chiude comunque la sessione rimasta legata
    with amb.client.websocket_connect("/api/v1/ws", headers=nuovo_h) as ws:
        r2 = amb.client.post(revoca(az, o_id, t["did"]), headers=h, json=MOTIVO)
        assert r2.status_code == 200, r2.text
        assert ws.receive_json() == {"kind": "session_revoked"}
    assert amb.righe(az, "SELECT id FROM session WHERE device_id = %s AND revoked_at IS NULL", t["did"]) == []
    assert amb.righe(az, "SELECT revoked_reason, revoked_by FROM session WHERE id = %s", legate[0][0]) == [
        ("admin", d_id)
    ]
    assert len(eventi(amb, dispositivi_altrui.A_REVOCA)) == eventi_prima + 1
    # una terza chiamata non ha piu nulla da fare: nessun nuovo audit
    assert amb.client.post(revoca(az, o_id, t["did"]), headers=h, json=MOTIVO).status_code == 200
    assert len(eventi(amb, dispositivi_altrui.A_REVOCA)) == eventi_prima + 1
