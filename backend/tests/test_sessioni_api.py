"""Sessioni persistenti (W-SEC-004; REQ-SEC-004, CA-SEC-004-01; TV-SEC-004): API con ruolo applicativo reale.

Ticket HMAC veri, orologio finto, PostgreSQL reale. Dati sintetici. Ogni prova negativa ha il suo controllo
positivo. Il client web si prova con `X-HCM-Client: web`, cookie `__Host-*` su https e Origin in lista.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest
import structlog
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from hcm_backend import contesto, identita, migrate, realtime, sessioni
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from hcm_backend.ticket import TicketHMAC
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, PWD_2, Banco, esegui, utente
from tests.conftest import BROKER_URL

pytestmark = pytest.mark.db
ORIGINE_WEB = "https://hub.prova"
WEB = {"X-HCM-Client": "web", "Origin": ORIGINE_WEB}


class Amb:
    def __init__(self, banco: Banco, client: TestClient, web: TestClient) -> None:
        self.banco, self.client, self.web = banco, client, web

    def login(self, az: Azienda, nome: str, pw: str = PWD) -> dict[str, Any]:
        r = self.client.post(
            "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": pw}
        )
        assert r.status_code == 200, r.text
        corpo: dict[str, Any] = r.json()
        assert corpo["status"] == "authenticated"
        return corpo

    @staticmethod
    def bearer(corpo: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": f"Bearer {corpo['ticket']}"}

    def sessioni_db(self, az: Azienda) -> list[tuple[Any, ...]]:
        with psycopg.connect(self.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            return c.execute("SELECT id, revoked_reason, refresh_generation FROM session").fetchall()


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(
            database_url=app_dsn,
            environment="test",
            ticket_chiave=CHIAVE_TICKET,
            totp_chiave=CHIAVE_TOTP,
            origini_ws=(ORIGINE_WEB,),
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client, TestClient(app, base_url=ORIGINE_WEB))
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.banco.owner)


def utente_in(amb: Amb, az: Azienda, **kw: Any) -> str:
    return utente(amb.banco.owner, az, **kw)[1]


# --- emissione e verifica a ogni richiesta ----------


def test_login_crea_la_sessione_e_il_ticket_la_apre(amb: Amb, az: Azienda) -> None:
    nome = utente_in(amb, az)
    corpo = amb.login(az, nome)
    assert corpo["refresh_token"] and corpo["session_id"] and corpo["session_expires_at"]
    righe = amb.sessioni_db(az)
    assert [str(r[0]) for r in righe] == [corpo["session_id"]]
    with psycopg.connect(amb.banco.owner) as c:  # il token non e nel database: solo il digest
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        digest = c.execute("SELECT refresh_digest FROM session").fetchone()
    assert digest is not None and corpo["refresh_token"].encode() not in bytes(digest[0])
    r = amb.client.get("/api/v1/me", headers=amb.bearer(corpo))
    assert r.status_code == 200 and r.json()["session_id"] == corpo["session_id"]
    assert amb.client.get("/api/v1/me").status_code == 401


def test_login_fallito_non_crea_sessioni(amb: Amb, az: Azienda) -> None:
    nome = utente_in(amb, az)
    r = amb.client.post(
        "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": PWD_2}
    )
    assert r.status_code == 401
    assert amb.sessioni_db(az) == []
    amb.login(az, nome)
    assert len(amb.sessioni_db(az)) == 1


def test_ticket_con_sessione_revocata_o_inesistente_non_vale(amb: Amb, az: Azienda) -> None:
    nome = utente_in(amb, az)
    corpo = amb.login(az, nome)
    firmato = TicketHMAC(CHIAVE_TICKET, orologio=amb.banco.orologio)
    account = amb.banco.emettitore.verifica_ticket(corpo["ticket"])
    assert account is not None and account.account_id is not None
    senza_riga = firmato.emetti(
        account.tenant_id, account.account_id, account.auth_revision or 1, uuid.uuid4()
    )
    assert (
        amb.client.get("/api/v1/me", headers={"Authorization": f"Bearer {senza_riga.valore}"}).status_code
        == 401
    )
    assert amb.client.get("/api/v1/me", headers=amb.bearer(corpo)).status_code == 200


def test_scadenza_assoluta_di_30_giorni_senza_timeout_di_inattivita(amb: Amb, az: Azienda) -> None:
    nome = utente_in(amb, az)
    corpo = amb.login(az, nome)
    amb.banco.avanza(days=29, hours=23, minutes=50)  # 29 giorni: nessuna scadenza per inattivita
    r = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]})
    assert r.status_code == 200, "dopo quasi 30 giorni senza richieste la sessione vale ancora"
    nuovo = r.json()
    assert amb.client.get("/api/v1/me", headers=amb.bearer(nuovo)).status_code == 200
    assert nuovo["session_expires_at"] == corpo["session_expires_at"], "il rinnovo non estende la scadenza"
    amb.banco.avanza(minutes=11)  # oltre i 30 giorni dall'emissione, ticket ancora nei suoi 15 minuti
    assert amb.client.get("/api/v1/me", headers=amb.bearer(nuovo)).status_code == 401
    assert (
        amb.client.post("/api/v1/auth/refresh", json={"refresh_token": nuovo["refresh_token"]}).status_code
        == 401
    )


# --- refresh: rotazione, grazia, riuso ----------


def test_refresh_ruota_e_il_precedente_vale_una_volta_entro_60_secondi(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    uno = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]})
    assert uno.status_code == 200
    r1 = uno.json()
    assert r1["refresh_token"] != corpo["refresh_token"]
    amb.banco.avanza(seconds=30)  # ripetizione del vecchio token entro la grazia (risposta persa)
    due = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]})
    assert due.status_code == 200, "grazia di 60 s: ruota senza revoca"
    assert amb.sessioni_db(az)[0][1] is None
    assert amb.client.get("/api/v1/me", headers=amb.bearer(due.json())).status_code == 200


def test_riuso_oltre_la_grazia_revoca_la_sessione_e_si_registra(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    r1 = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]}).json()
    amb.banco.avanza(seconds=61)
    r = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]})
    assert r.status_code == 401
    assert amb.sessioni_db(az)[0][1] == "refresh_reuse", "la revoca e committata anche se la risposta e 401"
    assert any(e.action_code == sessioni.A_RIUSO for e in amb.banco.audit.eventi)
    # anche il token piu recente (quello legittimo) e il suo ticket ora non valgono
    assert (
        amb.client.post("/api/v1/auth/refresh", json={"refresh_token": r1["refresh_token"]}).status_code
        == 401
    )
    assert amb.client.get("/api/v1/me", headers=amb.bearer(r1)).status_code == 401
    assert r.json()["code"] == "non_autenticato", "401 uniforme"


def test_refresh_alterato_sconosciuto_o_di_altro_client_401_uniforme(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    token = corpo["refresh_token"]
    alterato = token[:-2] + ("AA" if token[-2:] != "AA" else "BB")
    prefisso = ("B" if token[0] != "B" else "C") + token[
        1:
    ]  # azienda alterata: il MAC la scarta prima del DB
    risposte = []
    for t in (alterato, prefisso, "", "x" * 112, token + "A"):
        r = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": t})
        assert r.status_code == 401
        risposte.append(r.json()["code"])
    assert set(risposte) == {"non_autenticato"}
    assert amb.sessioni_db(az)[0][1] is None, "un token alterato non revoca nulla"
    # un refresh Android non vale per il client web (e viceversa)
    r = amb.web.post("/api/v1/auth/refresh", headers=WEB, cookies={sessioni.COOKIE_REFRESH: token})
    assert r.status_code in (401, 403)
    assert amb.client.post("/api/v1/auth/refresh", json={"refresh_token": token}).status_code == 200


def test_chiavi_precedenti_e_mac_prima_del_contesto() -> None:
    vecchio = sessioni.ServizioSessioni(None, None, None, "a" * 40)  # type: ignore[arg-type]
    nuovo = sessioni.ServizioSessioni(None, None, None, "b" * 40, ("a" * 40,))  # type: ignore[arg-type]
    senza = sessioni.ServizioSessioni(None, None, None, "b" * 40)  # type: ignore[arg-type]
    tenant, sid = uuid.uuid4(), uuid.uuid4()
    token, digest = vecchio._nuovo_refresh(tenant, sid, 3)
    letto = nuovo.leggi_refresh(token)
    assert letto is not None and (letto.tenant_id, letto.sessione_id, letto.generazione) == (tenant, sid, 3)
    assert letto.digest == digest
    assert senza.leggi_refresh(token) is None, "senza la chiave precedente il token non vale"
    for guasto in ("", "A" * 111, "!" * 112, token[:-1] + ("A" if token[-1] != "A" else "B")):
        assert nuovo.leggi_refresh(guasto) is None


def test_account_sospeso_o_revisione_cambiata_il_refresh_non_vale(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE account SET auth_revision = auth_revision + 1")
    assert amb.client.get("/api/v1/me", headers=amb.bearer(corpo)).status_code == 401
    assert (
        amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]}).status_code
        == 401
    )


# --- logout, elenco, revoca ----------


def test_logout_revoca_ed_e_idempotente(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    assert amb.client.post("/api/v1/auth/logout", headers=amb.bearer(corpo)).status_code == 204
    assert amb.sessioni_db(az)[0][1] == "logout"
    assert amb.client.get("/api/v1/me", headers=amb.bearer(corpo)).status_code == 401
    assert (
        amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]}).status_code
        == 401
    )
    assert amb.client.post("/api/v1/auth/logout", headers=amb.bearer(corpo)).status_code == 204
    assert amb.client.post("/api/v1/auth/logout").status_code == 204
    otro = amb.login(az, utente_in(amb, az))  # logout con il solo refresh (ticket scaduto)
    amb.banco.avanza(minutes=20)
    r = amb.client.post("/api/v1/auth/logout", json={"refresh_token": otro["refresh_token"]})
    assert r.status_code == 204
    assert all(riga[1] == "logout" for riga in amb.sessioni_db(az))


def test_elenco_e_revoca_solo_delle_proprie_sessioni(amb: Amb, az: Azienda) -> None:
    n1, n2 = utente_in(amb, az), utente_in(amb, az)
    a1, a2, b1 = amb.login(az, n1), amb.login(az, n1), amb.login(az, n2)
    r = amb.client.get("/api/v1/me/sessions", headers=amb.bearer(a1))
    assert r.status_code == 200
    ids = {s["id"]: s["current"] for s in r.json()["items"]}
    assert ids == {a1["session_id"]: True, a2["session_id"]: False}, "mai le sessioni di un altro account"
    assert "refresh" not in r.text and "digest" not in r.text
    # sessione altrui o sconosciuta: lo stesso 404; id malformato: 422 di validazione; propria: 204
    alt = amb.client.delete(f"/api/v1/me/sessions/{b1['session_id']}", headers=amb.bearer(a1))
    ign = amb.client.delete(f"/api/v1/me/sessions/{uuid.uuid4()}", headers=amb.bearer(a1))
    assert alt.status_code == ign.status_code == 404
    assert amb.client.delete("/api/v1/me/sessions/non-un-uuid", headers=amb.bearer(a1)).status_code == 422
    assert {k: v for k, v in alt.json().items() if k != "correlation_id"} == {
        k: v for k, v in ign.json().items() if k != "correlation_id"
    }
    assert amb.client.get("/api/v1/me", headers=amb.bearer(b1)).status_code == 200, "l'altrui sessione resta"
    assert (
        amb.client.delete(f"/api/v1/me/sessions/{a2['session_id']}", headers=amb.bearer(a1)).status_code
        == 204
    )
    assert amb.client.get("/api/v1/me", headers=amb.bearer(a2)).status_code == 401
    assert (
        amb.client.delete(f"/api/v1/me/sessions/{a2['session_id']}", headers=amb.bearer(a1)).status_code
        == 404
    )


def test_revoca_delle_altre_lascia_la_corrente(amb: Amb, az: Azienda) -> None:
    nome = utente_in(amb, az)
    a1, a2, a3 = (amb.login(az, nome) for _ in range(3))
    r = amb.client.post("/api/v1/me/sessions/revoke-others", headers=amb.bearer(a2))
    assert r.status_code == 200 and r.json() == {"revoked": 2}
    assert amb.client.get("/api/v1/me", headers=amb.bearer(a2)).status_code == 200
    assert amb.client.get("/api/v1/me", headers=amb.bearer(a1)).status_code == 401
    assert amb.client.get("/api/v1/me", headers=amb.bearer(a3)).status_code == 401


def test_isolamento_fra_aziende_sessioni_e_ticket(amb: Amb) -> None:
    a, b = azienda_nuova(amb.banco.owner), azienda_nuova(amb.banco.owner)
    sa, sb = amb.login(a, utente_in(amb, a)), amb.login(b, utente_in(amb, b))
    ids = {s["id"] for s in amb.client.get("/api/v1/me/sessions", headers=amb.bearer(sa)).json()["items"]}
    assert ids == {sa["session_id"]}
    r = amb.client.delete(f"/api/v1/me/sessions/{sb['session_id']}", headers=amb.bearer(sa))
    assert r.status_code == 404
    assert amb.client.get("/api/v1/me", headers=amb.bearer(sb)).status_code == 200
    # Refresh con MAC VALIDO: azienda A, sessione di B. Sotto la RLS di A la riga di B non c'e: 401, B resta.
    srv = sessioni.ServizioSessioni(None, None, None, CHIAVE_TICKET)  # type: ignore[arg-type]
    falso, _ = srv._nuovo_refresh(a.id, uuid.UUID(sb["session_id"]), 1)
    assert srv.leggi_refresh(falso) is not None, "il token e autentico: il rifiuto viene dall'isolamento"
    assert amb.client.post("/api/v1/auth/refresh", json={"refresh_token": falso}).status_code == 401
    assert amb.sessioni_db(b)[0][1] is None, "la sessione di B non e stata revocata"
    assert amb.client.get("/api/v1/me", headers=amb.bearer(sb)).status_code == 200
    assert (  # positivo: il refresh vero di A rinnova
        amb.client.post("/api/v1/auth/refresh", json={"refresh_token": sa["refresh_token"]}).status_code
        == 200
    )


def test_cambio_password_riemette_la_corrente_e_toglie_le_altre(amb: Amb, az: Azienda) -> None:
    nome = utente_in(amb, az)
    a1, a2 = amb.login(az, nome), amb.login(az, nome)
    r = amb.client.post(
        "/api/v1/me/password/change",
        headers=amb.bearer(a1),
        json={"current_password": PWD, "new_password": PWD_2},
    )
    assert r.status_code == 200, r.text
    nuovo = r.json()
    assert amb.client.get("/api/v1/me", headers=amb.bearer(nuovo)).status_code == 200, "la corrente prosegue"
    assert amb.client.get("/api/v1/me", headers=amb.bearer(a2)).status_code == 401, "le altre decadono"
    assert (
        amb.client.post("/api/v1/auth/refresh", json={"refresh_token": a2["refresh_token"]}).status_code
        == 401
    )
    # il refresh della sessione corrente resta valido e rispetta la nuova revisione
    assert (
        amb.client.post("/api/v1/auth/refresh", json={"refresh_token": a1["refresh_token"]}).status_code
        == 200
    )


# --- client web: cookie, Origin, CSRF ----------


def accedi_web(amb: Amb, az: Azienda, nome: str) -> tuple[dict[str, Any], dict[str, str]]:
    r = amb.web.post(
        "/api/v1/auth/login",
        headers=WEB,
        json={"company_code": az.id.hex, "username": nome, "password": PWD},
    )
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["ticket"] is None and corpo["refresh_token"] is None, "i token non stanno nel corpo"
    cookie = {c.name: c.value for c in amb.web.cookies.jar if c.value}
    assert set(cookie) == {sessioni.COOKIE_ACCESSO, sessioni.COOKIE_REFRESH, sessioni.COOKIE_CSRF}
    return corpo, cookie


def test_cookie_del_client_web_attributi_e_nessun_token_nel_corpo(amb: Amb, az: Azienda) -> None:
    nome = utente_in(amb, az)
    r = amb.web.post(
        "/api/v1/auth/login",
        headers=WEB,
        json={"company_code": az.id.hex, "username": nome, "password": PWD},
    )
    assert r.status_code == 200
    cookie = {h.split("=", 1)[0]: h for h in r.headers.get_list("set-cookie")}
    assert set(cookie) == {sessioni.COOKIE_ACCESSO, sessioni.COOKIE_REFRESH, sessioni.COOKIE_CSRF}
    for nome_c, testo in cookie.items():
        minuscolo = testo.lower()
        assert nome_c.startswith("__Host-")
        assert "secure" in minuscolo and "samesite=strict" in minuscolo and "path=/" in minuscolo
        assert "domain" not in minuscolo
        assert ("httponly" in minuscolo) == (nome_c != sessioni.COOKIE_CSRF)
    # senza Origin in lista, il login del browser e rifiutato (nessuna sessione creata)
    nuovo = amb.web.post(
        "/api/v1/auth/login",
        headers={"X-HCM-Client": "web", "Origin": "https://altro.prova"},
        json={"company_code": az.id.hex, "username": nome, "password": PWD},
    )
    assert nuovo.status_code == 403 and len(amb.sessioni_db(az)) == 1


def test_web_get_con_cookie_e_post_solo_con_origin_e_csrf(amb: Amb, az: Azienda) -> None:
    _, cookie = accedi_web(amb, az, utente_in(amb, az))
    assert amb.web.get("/api/v1/me").status_code == 200
    url = "/api/v1/me/sessions/revoke-others"
    assert amb.web.post(url).status_code == 403, "cookie senza Origin ne CSRF"
    assert amb.web.post(url, headers={"Origin": ORIGINE_WEB}).status_code == 403, "Origin senza CSRF"
    csrf = {sessioni.INTESTAZIONE_CSRF: cookie[sessioni.COOKIE_CSRF]}
    assert amb.web.post(url, headers={**csrf, "Origin": "https://altro.prova"}).status_code == 403
    assert (
        amb.web.post(url, headers={sessioni.INTESTAZIONE_CSRF: "x" * 43, "Origin": ORIGINE_WEB}).status_code
        == 403
    )
    assert amb.web.post(url, headers={**csrf, "Origin": ORIGINE_WEB}).status_code == 200


def test_web_csrf_di_un_altra_sessione_non_vale(amb: Amb, az: Azienda) -> None:
    _, c1 = accedi_web(amb, az, utente_in(amb, az))
    altro = amb.login(az, utente_in(amb, az))
    sid = uuid.UUID(altro["session_id"])
    csrf_altro = amb.web  # noqa: F841
    srv = sessioni.ServizioSessioni(None, None, None, CHIAVE_TICKET)  # type: ignore[arg-type]
    assert srv.csrf_valido(sid, srv.csrf(sid)) and not srv.csrf_valido(sid, c1[sessioni.COOKIE_CSRF])
    r = amb.web.post(
        "/api/v1/me/sessions/revoke-others",
        headers={sessioni.INTESTAZIONE_CSRF: srv.csrf(sid), "Origin": ORIGINE_WEB},
    )
    assert r.status_code == 403


def test_web_refresh_logout_e_cookie_cancellati(amb: Amb, az: Azienda) -> None:
    _, cookie = accedi_web(amb, az, utente_in(amb, az))
    csrf = {sessioni.INTESTAZIONE_CSRF: cookie[sessioni.COOKIE_CSRF], **WEB}
    assert (
        amb.web.post(
            "/api/v1/auth/refresh", headers={"X-HCM-Client": "web", "Origin": ORIGINE_WEB}
        ).status_code
        == 403
    )
    r = amb.web.post("/api/v1/auth/refresh", headers=csrf)
    assert r.status_code == 200 and r.json()["ticket"] is None and r.json()["refresh_token"] is None
    assert any(sessioni.COOKIE_REFRESH in h for h in r.headers.get_list("set-cookie"))
    assert amb.web.cookies.get(sessioni.COOKIE_REFRESH) != cookie[sessioni.COOKIE_REFRESH], "refresh ruotato"
    csrf = {sessioni.INTESTAZIONE_CSRF: cookie[sessioni.COOKIE_CSRF], **WEB}
    assert (
        amb.web.post(
            "/api/v1/auth/logout", headers={"X-HCM-Client": "web", "Origin": ORIGINE_WEB}
        ).status_code
        == 403
    )
    out = amb.web.post("/api/v1/auth/logout", headers=csrf)
    assert out.status_code == 204
    cancellati = " ".join(out.headers.get_list("set-cookie")).lower()
    assert cancellati.count("max-age=0") == 3 or cancellati.count("expires=") >= 3
    assert amb.sessioni_db(az)[0][1] == "logout"
    assert amb.web.get("/api/v1/me").status_code == 401


# --- WebSocket legato alla sessione (nessun ticket nell'URL) ----------


def test_ws_ticket_nell_url_rifiutato_cookie_solo_con_origin_header_android(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    bearer = amb.bearer(corpo)
    with pytest.raises(WebSocketDisconnect):  # mai il ticket nell'URL, anche se valido
        with amb.client.websocket_connect(f"/api/v1/ws?ticket={corpo['ticket']}"):
            pass
    with amb.client.websocket_connect("/api/v1/ws", headers=bearer) as ws:  # positivo: Android, intestazione
        ws.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
        assert ws.receive_json()["kind"] == "error"  # connesso e autenticato (ambito altrui rifiutato)
    _, cookie = accedi_web(amb, az, utente_in(amb, az))
    # il TestClient non invia i cookie Secure su ws://: li passiamo come farebbe il browser su wss://
    biscotto = f"{sessioni.COOKIE_ACCESSO}={cookie[sessioni.COOKIE_ACCESSO]}"
    with amb.web.websocket_connect(
        "/api/v1/ws", headers={"Origin": ORIGINE_WEB, "Cookie": biscotto}
    ) as ws:  # positivo: web
        ws.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
        assert ws.receive_json()["kind"] == "error"
    for origine in ({}, {"Origin": "https://altro.prova"}):  # cookie senza Origin valido: rifiutato
        with pytest.raises(WebSocketDisconnect):
            with amb.web.websocket_connect("/api/v1/ws", headers={**origine, "Cookie": biscotto}):
                pass


def test_ws_si_chiude_con_logout_e_revoca_singola(amb: Amb, az: Azienda) -> None:
    nome = utente_in(amb, az)
    a1, a2 = amb.login(az, nome), amb.login(az, nome)
    with amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(a1)) as ws1:
        with amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(a2)) as ws2:
            r = amb.client.delete(f"/api/v1/me/sessions/{a2['session_id']}", headers=amb.bearer(a1))
            assert r.status_code == 204
            assert ws2.receive_json() == {"kind": "session_revoked"}
            ws1.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
            assert ws1.receive_json()["kind"] == "error", "positivo: l'altra sessione resta aperta"
        assert amb.client.post("/api/v1/auth/logout", headers=amb.bearer(a1)).status_code == 204
        assert ws1.receive_json() == {"kind": "session_revoked"}


def test_ws_ricontrollo_periodico_chiude_senza_altra_notifica(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(realtime, "INTERVALLO_RICONTROLLO", 0.2)
    corpo = amb.login(az, utente_in(amb, az))
    with amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(corpo)) as ws:
        ws.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
        assert ws.receive_json()["kind"] == "error"
        with psycopg.connect(amb.banco.owner) as c:  # revoca fuori dall'API (altra replica senza broker)
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute("UPDATE session SET revoked_at = now(), revoked_reason = 'admin'")
        assert ws.receive_json() == {"kind": "session_revoked"}


def test_ws_ricontrollo_periodico_toglie_gli_ambiti_persi_senza_altra_notifica(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """DEC-217: a code ferme una sede tolta si vede al ricontrollo; la connessione resta aperta."""
    monkeypatch.setattr(realtime, "INTERVALLO_RICONTROLLO", 0.2)
    aid, nome = utente(amb.banco.owner, az, ruolo=identita.DIREZIONE, sedi=[az.s1, az.s2])
    _, altra = utente(amb.banco.owner, az, ruolo=identita.DIREZIONE, sedi=[az.s1, az.s2])
    with (
        amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(amb.login(az, nome))) as ws,
        amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(amb.login(az, altra))) as intera,
    ):
        for x in (ws, intera):
            x.send_json({"tipo": "subscribe", "ambito": "tenant"})
            assert x.receive_json()["kind"] == "subscribed"
        with psycopg.connect(amb.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute(
                "UPDATE account_site_scope SET revoked_at = now(), revoked_by = account_id "
                "WHERE account_id = %s AND site_id = %s",
                (aid, az.s2),
            )
        assert ws.receive_json() == {"kind": "scope_changed", "ambito": "tenant"}
        # aperte tutte e due; chi ha ancora le sedi non ha perso nulla
        for x, atteso in ((ws, "error"), (intera, "subscribed")):
            x.send_json({"tipo": "subscribe", "ambito": "tenant"})
            assert x.receive_json()["kind"] == atteso


@pytest.mark.broker
def test_revoca_fra_repliche_con_lo_scambio_hcm_revoche(owner_dsn: str, app_dsn: str) -> None:
    migrate.run(owner_dsn, "upgrade", "head")
    try:
        banco = Banco(owner_dsn, app_dsn)

        def replica() -> TestClient:
            client = TestClient(
                create_app(
                    Settings(
                        database_url=app_dsn,
                        environment="test",
                        ticket_chiave=CHIAVE_TICKET,
                        totp_chiave=CHIAVE_TOTP,
                        origini_ws=(ORIGINE_WEB,),
                        broker_url=BROKER_URL,
                    ),
                    registro_audit=banco.audit,
                    orologio=banco.orologio,
                )
            )
            banco.audit.collega(client.app)
            return client

        az = azienda_nuova(owner_dsn)
        nome = utente(owner_dsn, az)[1]
        with replica() as a, replica() as b:
            time.sleep(1.5)  # le code esclusive delle due repliche sono pronte
            corpo = a.post(
                "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": PWD}
            ).json()
            intest = {"Authorization": f"Bearer {corpo['ticket']}"}
            with a.websocket_connect("/api/v1/ws", headers=intest) as ws:
                ws.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
                assert ws.receive_json()["kind"] == "error", "positivo: aperto sulla replica A"
                assert b.post("/api/v1/auth/logout", headers=intest).status_code == 204
                assert ws.receive_json() == {"kind": "session_revoked"}, "chiuso dalla revoca fatta su B"
    finally:
        migrate.run(owner_dsn, "downgrade", "base")


# --- rinnovi concorrenti, revisione, azienda, log, broker (revisione indipendente) ----------


def gen_di(servizio: sessioni.ServizioSessioni, refresh: str | None) -> int:
    letto = servizio.leggi_refresh(refresh or "")
    assert letto is not None
    return letto.generazione


def test_tre_rinnovi_concorrenti_con_lo_stesso_token_non_revocano_la_sessione(amb: Amb, az: Azienda) -> None:
    """Piu schede rinnovano con lo stesso token: i primi due vincono (il secondo per la grazia), il terzo in
    ritardo riceve 401 senza revoca. Anche applicando le risposte in ordine inverso la sessione prosegue."""
    corpo = amb.login(az, utente_in(amb, az))

    async def scenario(engine: Any) -> list[Any]:
        servizio = amb.banco.servizio(engine).sessioni
        return list(
            await asyncio.gather(
                *(servizio.rinnova(corpo["refresh_token"], "android") for _ in range(3)),
                return_exceptions=True,
            )
        )

    esiti = esegui(amb.banco.app, scenario)
    ok = [e for e in esiti if not isinstance(e, Exception)]
    assert len(ok) >= 2 and all(isinstance(e, sessioni.SessioneNonValida) for e in esiti if e not in ok)
    assert amb.sessioni_db(az)[0][1] is None, "nessuna revoca"
    srv = sessioni.ServizioSessioni(None, None, None, CHIAVE_TICKET)  # type: ignore[arg-type]
    vecchio = min(
        ok, key=lambda t: gen_di(srv, t.refresh)
    )  # il client applica per ultima la risposta piu vecchia: vale entro i 60 s dall'ultima rotazione
    # (oltre, a evitare il rinnovo concorrente in ritardo e il lucchetto fra schede del client, non il server)
    r = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": vecchio.refresh})
    assert r.status_code == 200, "ordine inverso delle risposte: la sessione prosegue"
    assert amb.sessioni_db(az)[0][1] is None


def test_terzo_rinnovo_tardivo_401_senza_revoca_poi_riuso_dopo_la_grazia(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    t = corpo["refresh_token"]
    stato = [amb.client.post("/api/v1/auth/refresh", json={"refresh_token": t}).status_code for _ in range(3)]
    assert stato == [200, 200, 401], "il terzo, tardivo, e rifiutato"
    assert amb.sessioni_db(az)[0][1] is None, "senza revoca"
    assert not any(e.action_code == sessioni.A_RIUSO for e in amb.banco.audit.eventi)
    amb.banco.avanza(seconds=61)  # oltre la grazia lo stesso token e riuso
    assert amb.client.post("/api/v1/auth/refresh", json={"refresh_token": t}).status_code == 401
    assert amb.sessioni_db(az)[0][1] == "refresh_reuse"


def test_ticket_firmato_senza_sessione_persistente_non_vale(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    vero = amb.banco.emettitore.verifica_ticket(corpo["ticket"])
    assert vero is not None and vero.account_id is not None
    senza = amb.banco.emettitore.emetti(vero.tenant_id, vero.account_id, vero.auth_revision or 1)
    assert (
        amb.client.get("/api/v1/me", headers={"Authorization": f"Bearer {senza.valore}"}).status_code == 401
    )
    assert amb.client.get("/api/v1/me", headers=amb.bearer(corpo)).status_code == 200


def test_azienda_disattivata_blocca_richieste_e_rinnovo(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    assert amb.client.get("/api/v1/me", headers=amb.bearer(corpo)).status_code == 200
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (az.id,))
    assert amb.client.get("/api/v1/me", headers=amb.bearer(corpo)).status_code == 401
    assert (
        amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]}).status_code
        == 401
    )


def test_elenco_e_revoca_altre_ignorano_le_sessioni_con_revisione_vecchia(amb: Amb, az: Azienda) -> None:
    nome = utente_in(amb, az)
    a1, a2 = amb.login(az, nome), amb.login(az, nome)
    r = amb.client.post(
        "/api/v1/me/password/change",
        headers=amb.bearer(a1),
        json={"current_password": PWD, "new_password": PWD_2},
    )
    nuovo = r.json()
    elenco = amb.client.get("/api/v1/me/sessions", headers=amb.bearer(nuovo)).json()["items"]
    assert [s["id"] for s in elenco] == [a1["session_id"]], "la sessione decaduta non e piu elencata"
    assert amb.client.post("/api/v1/me/sessions/revoke-others", headers=amb.bearer(nuovo)).json() == {
        "revoked": 0
    }
    assert a2["session_id"]


def test_logout_col_solo_refresh_vale_per_digest_corrente_o_precedente(amb: Amb, az: Azienda) -> None:
    corpo = amb.login(az, utente_in(amb, az))
    t0 = corpo["refresh_token"]
    t1 = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": t0}).json()["refresh_token"]
    amb.banco.avanza(seconds=120)
    t2 = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": t1}).json()["refresh_token"]
    # t0 e di due generazioni fa: non chiude la sessione (e non conferma nulla). t1 e il precedente: chiude.
    assert amb.client.post("/api/v1/auth/logout", json={"refresh_token": t0}).status_code == 204
    assert amb.sessioni_db(az)[0][1] is None
    assert amb.client.post("/api/v1/auth/logout", json={"refresh_token": t1}).status_code == 204
    assert amb.sessioni_db(az)[0][1] == "logout"
    assert t2
    # W-SEC-009: il logout col solo refresh ha attore e soggetto (account ricavato dalla riga di sessione)
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        ev = c.execute(
            "SELECT actor_kind, actor_ref, subject_account_ref, target_type, target_ref "
            "FROM security_audit_event WHERE action_code = 'auth.logout' AND outcome = 'consentito'"
        ).fetchall()
        sessione, account = c.execute("SELECT id, account_id FROM session").fetchone()  # type: ignore[misc]
    assert ev == [("account", account, account, "session", sessione)]


def test_nessun_segreto_in_log_e_audit(amb: Amb, az: Azienda) -> None:
    """Login, refresh, riuso, logout, login web e WebSocket con ?ticket=: né log né audit contengono ticket,
    refresh, cookie o token CSRF."""
    nome = utente_in(amb, az)
    segreti: set[str] = set()
    with structlog.testing.capture_logs() as log:
        corpo = amb.login(az, nome)
        segreti |= {corpo["ticket"], corpo["refresh_token"]}
        r1 = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]}).json()
        segreti |= {r1["ticket"], r1["refresh_token"]}
        amb.banco.avanza(seconds=61)
        amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]})  # riuso
        with (
            pytest.raises(WebSocketDisconnect),
            amb.client.websocket_connect(f"/api/v1/ws?ticket={r1['ticket']}"),
        ):
            pass
        amb.client.post("/api/v1/auth/logout", headers=amb.bearer(r1))
        _, cookie = accedi_web(amb, az, nome)
        segreti |= set(cookie.values())
        amb.web.post(
            "/api/v1/auth/logout", headers={**WEB, sessioni.INTESTAZIONE_CSRF: cookie[sessioni.COOKIE_CSRF]}
        )
    testo = repr(log) + repr(amb.banco.audit.eventi)
    assert len(segreti) >= 5 and all(len(x) > 20 for x in segreti)
    assert not [x for x in segreti if x in testo], "un segreto e finito nei log o nell'audit"
    assert any(e.action_code == sessioni.A_RIUSO for e in amb.banco.audit.eventi), (
        "positivo: gli eventi ci sono"
    )


def test_revoca_con_broker_irraggiungibile_risponde_in_tempo_e_l_audit_c_e(
    owner_dsn: str, app_dsn: str
) -> None:
    migrate.run(owner_dsn, "upgrade", "head")
    try:
        banco = Banco(owner_dsn, app_dsn)
        app = create_app(
            Settings(
                database_url=app_dsn,
                environment="test",
                ticket_chiave=CHIAVE_TICKET,
                totp_chiave=CHIAVE_TOTP,
                origini_ws=(ORIGINE_WEB,),
                broker_url="amqp://guest:guest@127.0.0.1:1//",  # nessun broker in ascolto
            ),
            registro_audit=banco.audit,
            orologio=banco.orologio,
        )
        banco.audit.collega(app)
        az = azienda_nuova(owner_dsn)
        nome = utente(owner_dsn, az)[1]
        with TestClient(app) as client:
            corpo = client.post(
                "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": PWD}
            ).json()
            inizio = time.monotonic()
            r = client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {corpo['ticket']}"})
            assert r.status_code == 204 and time.monotonic() - inizio < 8
        assert any(e.action_code == sessioni.A_LOGOUT for e in banco.audit.eventi), (
            "audit prima della notifica"
        )
    finally:
        migrate.run(owner_dsn, "downgrade", "base")


def test_pubblicazione_su_broker_irraggiungibile_termina_con_errore_in_tempo() -> None:
    """Il thread di pubblicazione non resta appeso: connessione con timeout e un solo nuovo tentativo."""
    inizio = time.monotonic()
    with pytest.raises(Exception):  # noqa: B017  (errore di connessione di kombu/amqp)
        realtime.pubblica_revoca("amqp://guest:guest@127.0.0.1:1//", {"t": str(uuid.uuid4())})
    assert time.monotonic() - inizio < 6


def test_attivita_non_scrive_su_una_sessione_revocata_nel_frattempo(amb: Amb, az: Azienda) -> None:
    """Revoca concorrente fra la verifica e l'aggiornamento dell'attivita: nessun errore (niente 500)."""
    corpo = amb.login(az, utente_in(amb, az))
    sid = uuid.UUID(corpo["session_id"])
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE session SET revoked_at = now(), revoked_reason = 'admin'")

    async def scenario(engine: Any) -> int:
        async with contesto.transazione_async(engine, az.id) as conn:
            r = await conn.execute(
                identita._ATTIVITA,
                {
                    "t": az.id,
                    "s": sid,
                    "now": amb.banco.orologio() + timedelta(days=1),
                    "soglia": amb.banco.orologio() + timedelta(days=1),
                },
            )
            return r.rowcount

    assert esegui(amb.banco.app, scenario) == 0
