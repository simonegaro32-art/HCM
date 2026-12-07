"""Sessioni di altri account gestite da A e D (W-SEC-006; REQ-SEC-006, CA-SEC-006-01; TV-SEC-006).

API con ruolo applicativo reale (RLS forzata), ticket HMAC veri, orologio finto, PostgreSQL reale. Dati
sintetici. Ogni prova negativa ha il suo controllo positivo. Le prove di concorrenza usano lock veri del
database (non solo sleep): il lock tenuto dal migrator mette in coda le richieste in un ordine noto.
"""

from __future__ import annotations

import asyncio
import threading
import time
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest
import structlog
from fastapi.testclient import TestClient

from hcm_backend import account, identita, jobs, migrate, realtime, sessioni, sessioni_altrui
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import (
    Azienda,
    azienda_nuova,
    senza_correlazione,
    svuota_dispositivi_riusati_di_prova,
)
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, Banco, esegui, utente
from tests.conftest import BROKER_URL

pytestmark = pytest.mark.db
ORIGINE_WEB = "https://hub.prova"
WEB = {"X-HCM-Client": "web", "Origin": ORIGINE_WEB}
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
UA_ANDROID = "HCM-Android/1.0 (Linux; Android 14; Pixel 8) okhttp/4.12"
UA_WEB = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML) Chrome/126.0 Safari/537.36"


class Amb:
    def __init__(self, banco: Banco, client: TestClient, web: TestClient) -> None:
        self.banco, self.client, self.web = banco, client, web

    def login(
        self, az: Azienda, nome: str, ua: str | None = None, client: TestClient | None = None
    ) -> dict[str, Any]:
        intestazioni = {} if ua is None else {"User-Agent": ua}
        r = (client or self.client).post(
            "/api/v1/auth/login",
            headers=intestazioni,
            json={"company_code": az.id.hex, "username": nome, "password": PWD},
        )
        assert r.status_code == 200, r.text
        corpo: dict[str, Any] = r.json()
        assert corpo["status"] == "authenticated"
        return corpo

    def login_web(self, az: Azienda, nome: str, ua: str = UA_WEB) -> dict[str, str]:
        """Accesso del browser: i token stanno nei cookie di `self.web`; restituisce i cookie."""
        r = self.web.post(
            "/api/v1/auth/login",
            headers={**WEB, "User-Agent": ua},
            json={"company_code": az.id.hex, "username": nome, "password": PWD},
        )
        assert r.status_code == 200, r.text
        return {c.name: c.value for c in self.web.cookies.jar if c.value}

    @staticmethod
    def bearer(corpo: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": f"Bearer {corpo['ticket']}"}

    def righe(self, az: Azienda, sql: str, *args: Any) -> list[tuple[Any, ...]]:
        with psycopg.connect(self.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            return c.execute(sql, args).fetchall()

    def stato_sessione(self, az: Azienda, sid: str) -> tuple[Any, ...]:
        return self.righe(az, "SELECT revoked_reason, revoked_by FROM session WHERE id = %s", sid)[0]

    def viva(self, corpo: dict[str, Any]) -> bool:
        return bool(self.client.get("/api/v1/me", headers=self.bearer(corpo)).status_code == 200)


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
    svuota_dispositivi_riusati_di_prova(owner_dsn)  # il downgrade 0019 rifiuta le installazioni riusate
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.banco.owner)


def nuovo(amb: Amb, az: Azienda, ruolo: str, sedi: list[uuid.UUID] | None = None) -> tuple[uuid.UUID, str]:
    return utente(amb.banco.owner, az, ruolo=ruolo, sedi=sedi)


def url(az: Azienda | uuid.UUID, account_id: Any, *parti: Any) -> str:
    tenant = az.id if isinstance(az, Azienda) else az
    return "/".join([f"/api/v1/tenants/{tenant}/accounts/{account_id}/sessions", *map(str, parti)]).rstrip(
        "/"
    )


def nega_con_deny(
    amb: Amb, az: Azienda, bersaglio: uuid.UUID, chiave: str, sede: uuid.UUID | None, da: uuid.UUID
) -> None:
    """Un `deny` individuale scritto dal migrator (come lo scriverebbe la Direzione dall'API)."""
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO permission_exception (tenant_id, account_id, permission_key, scope_site_id, effect, "
            "granted_by) VALUES (%s, %s, %s, %s, 'deny', %s)",
            (az.id, bersaglio, chiave, sede, da),
        )


# --- CA-SEC-006-01: piu dispositivi, revoca di uno senza interrompere gli altri ----------


def test_due_android_e_un_web_revoca_via_me_e_via_admin_le_altre_continuano(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    o_id, o_nome = nuovo(amb, az, O)
    d = amb.login(az, d_nome)
    a1, a2 = amb.login(az, o_nome, UA_ANDROID), amb.login(az, o_nome, UA_ANDROID)
    cookie = amb.login_web(az, o_nome)
    web_sid = amb.righe(az, "SELECT id FROM session WHERE client_kind = 'web'")[0][0]
    csrf = {sessioni.INTESTAZIONE_CSRF: cookie[sessioni.COOKIE_CSRF], "Origin": ORIGINE_WEB}

    elenco = amb.client.get(url(az, o_id), headers=amb.bearer(d))
    assert elenco.status_code == 200
    voci = elenco.json()["items"]
    assert sorted((v["client_kind"], v["device_label"]) for v in voci) == [
        ("android", "Android"),
        ("android", "Android"),
        ("web", "Windows"),
    ], "tipo e famiglia di sistema di ogni dispositivo"
    assert {v["id"] for v in voci} == {a1["session_id"], a2["session_id"], str(web_sid)}
    assert set(voci[0]) == {
        "id", "client_kind", "device_label", "issued_at", "last_activity_at", "expires_at",
    }  # fmt: skip
    for segreto in ("digest", "refresh", "ticket", "Mozilla", "HCM-Android", "okhttp", "testclient", "203.0"):
        assert segreto not in elenco.text, "mai segreti, IP o User-Agent grezzo"
    # lo User-Agent grezzo non e mai salvato: nemmeno nel database
    tutto = repr(amb.righe(az, "SELECT s::text FROM session s"))
    assert "Mozilla" not in tutto and "okhttp" not in tutto and "HCM-Android" not in tutto

    with (
        amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(a1)) as ws1,
        amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(a2)) as ws2,
    ):
        # revoca amministrativa di UN dispositivo (a2): gli altri non si interrompono
        r = amb.client.delete(url(az, o_id, a2["session_id"]), headers=amb.bearer(d))
        assert r.status_code == 204 and r.content == b""
        assert ws2.receive_json() == {"kind": "session_revoked"}
        ws1.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
        assert ws1.receive_json()["kind"] == "error", "positivo: il WebSocket dell'altro dispositivo e aperto"
        assert amb.stato_sessione(az, a2["session_id"]) == ("admin", d_id), "motivo e autore della revoca"
        assert not amb.viva(a2)
        assert (
            amb.client.post("/api/v1/auth/refresh", json={"refresh_token": a2["refresh_token"]}).status_code
            == 401
        )
        assert amb.viva(a1) and amb.viva({"ticket": cookie[sessioni.COOKIE_ACCESSO]})
        assert (
            amb.client.post("/api/v1/auth/refresh", json={"refresh_token": a1["refresh_token"]}).status_code
            == 200
        ), "il rinnovo dell'altro dispositivo continua"
        assert amb.web.post("/api/v1/auth/refresh", headers={**WEB, **csrf}).status_code == 200
        # revoca via /me (il proprietario chiude un suo dispositivo dal browser)
        csrf = {sessioni.INTESTAZIONE_CSRF: cookie[sessioni.COOKIE_CSRF], "Origin": ORIGINE_WEB}
        r = amb.web.delete(f"/api/v1/me/sessions/{a1['session_id']}", headers=csrf)
        assert r.status_code == 204
        assert ws1.receive_json() == {"kind": "session_revoked"}
    assert amb.web.get("/api/v1/me").status_code == 200, "il browser prosegue"
    assert amb.stato_sessione(az, a1["session_id"]) == ("user_revoke", o_id)
    rimaste = amb.client.get(url(az, o_id), headers=amb.bearer(d)).json()["items"]
    assert [v["id"] for v in rimaste] == [str(web_sid)], "l'elenco si aggiorna"
    # revoca di tutte le sessioni dell'account, ripetuta: la seconda volta non c'e piu nulla
    tutte = amb.client.post(url(az, o_id, "revoke-all"), headers=amb.bearer(d))
    assert tutte.status_code == 200 and tutte.json() == {"revoked": 1}
    assert amb.web.get("/api/v1/me").status_code == 401
    assert amb.client.post(url(az, o_id, "revoke-all"), headers=amb.bearer(d)).json() == {"revoked": 0}
    assert amb.client.delete(url(az, o_id, a2["session_id"]), headers=amb.bearer(d)).status_code == 404
    assert amb.viva(d), "la sessione dell'attore non e toccata"


def test_revoke_all_chiude_i_websocket_dell_account_e_non_quelli_altrui(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    _, p_nome = nuovo(amb, az, O)
    d, p = amb.login(az, d_nome), amb.login(az, p_nome)
    a1, a2 = amb.login(az, o_nome, UA_ANDROID), amb.login(az, o_nome, UA_ANDROID)
    with (
        amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(a1)) as ws1,
        amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(a2)) as ws2,
        amb.client.websocket_connect("/api/v1/ws", headers=amb.bearer(p)) as wsp,
    ):
        r = amb.client.post(url(az, o_id, "revoke-all"), headers=amb.bearer(d))
        assert r.json() == {"revoked": 2}
        assert ws1.receive_json() == {"kind": "session_revoked"}
        assert ws2.receive_json() == {"kind": "session_revoked"}
        wsp.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
        assert wsp.receive_json()["kind"] == "error", "positivo: un altro account resta connesso"
    assert amb.viva(p) and amb.viva(d)


def test_le_sessioni_scadute_o_decadute_non_si_elencano_e_non_si_contano(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    vecchia, altra = amb.login(az, o_nome), amb.login(az, o_nome)
    amb.banco.avanza(days=29)
    nuova = amb.login(az, o_nome)  # emessa dopo: la scadenza assoluta delle prime due arriva prima
    amb.banco.avanza(days=1, hours=1)  # le prime due hanno superato i 30 giorni
    d2 = amb.login(az, d_nome)
    elenco = amb.client.get(url(az, o_id), headers=amb.bearer(d2)).json()["items"]
    assert [v["id"] for v in elenco] == [nuova["session_id"]]
    assert amb.client.delete(url(az, o_id, vecchia["session_id"]), headers=amb.bearer(d2)).status_code == 404
    assert amb.client.post(url(az, o_id, "revoke-all"), headers=amb.bearer(d2)).json() == {"revoked": 1}
    assert altra["session_id"] != vecchia["session_id"]


# --- chi gestisce chi ----------

MATRICE: dict[str, dict[str, int]] = {
    # D (S1, S2): tutti gli ordinari e la Direzione dentro il proprio ambito; mai se stesso
    "D": {"D1": 200, "A1": 200, "A2": 200, "AM": 200, "O1": 200, "O2": 200, "OM": 200, "D": 403},
    # D1 (S1): un account su S1 e S2 non e coperto per intero (403); senza sedi in comune non esiste (404)
    "D1": {"D": 403, "A1": 200, "AM": 403, "O1": 200, "O2": 404, "OM": 403, "D1": 403},
    # A1 (S1): mai un D (404, come in W-SEC-002); copertura parziale 403; fuori ambito 404
    "A1": {"D": 404, "D1": 404, "A2": 200, "AM": 403, "O1": 200, "O2": 404, "OM": 403, "A1": 403},
    "AM": {"D": 404, "D1": 404, "A1": 200, "A2": 200, "O1": 200, "O2": 200, "OM": 200, "AM": 403},
    # O1: nessun potere, qualunque sia il bersaglio (anche inesistente: nessun indizio)
    "O1": {"D": 403, "D1": 403, "A1": 403, "AM": 403, "O1": 403, "O2": 403},
}
ACCOUNT = {
    "D": (D, "s1s2"), "D1": (D, "s1"), "A1": (A, "s1"), "A2": (A, "s1"), "AM": (A, "s1s2"),
    "O1": (O, "s1"), "O2": (O, "s2"), "OM": (O, "s1s2"),
}  # fmt: skip


def test_matrice_chi_gestisce_chi_elenco_revoca_singola_e_revoke_all(amb: Amb, az: Azienda) -> None:
    sedi = {"s1": [az.s1], "s2": [az.s2], "s1s2": [az.s1, az.s2]}
    ids: dict[str, uuid.UUID] = {}
    nomi: dict[str, str] = {}
    for k, (ruolo, s) in ACCOUNT.items():
        ids[k], nomi[k] = nuovo(amb, az, ruolo, sedi[s])
    corpi_404: list[dict[str, Any]] = []
    for attore, righe in MATRICE.items():
        h = amb.bearer(amb.login(az, nomi[attore]))
        for bers, atteso in righe.items():
            if bers == attore:  # su se stessi: 403, la propria sessione non si tocca
                propria = amb.client.get("/api/v1/me/sessions", headers=h).json()["items"][0]["id"]
                assert amb.client.get(url(az, ids[bers]), headers=h).status_code == 403
                assert amb.client.delete(url(az, ids[bers], propria), headers=h).status_code == 403
                assert amb.client.post(url(az, ids[bers], "revoke-all"), headers=h).status_code == 403
                assert amb.client.get("/api/v1/me", headers=h).status_code == 200
                continue
            t1, t2 = amb.login(az, nomi[bers]), amb.login(az, nomi[bers])
            etichetta = f"{attore}->{bers}"
            r = amb.client.get(url(az, ids[bers]), headers=h)
            assert r.status_code == atteso, etichetta
            visibili = {v["id"] for v in r.json()["items"]} if atteso == 200 else set()
            if atteso == 200:  # il bersaglio puo avere anche la sessione con cui ha fatto da attore prima
                assert {t1["session_id"], t2["session_id"]} <= visibili, etichetta
            d = amb.client.delete(url(az, ids[bers], t1["session_id"]), headers=h)
            assert d.status_code == (204 if atteso == 200 else atteso), etichetta
            ra = amb.client.post(url(az, ids[bers], "revoke-all"), headers=h)
            assert ra.status_code == atteso, etichetta
            if atteso == 200:
                assert ra.json() == {"revoked": len(visibili) - 1}, etichetta
                assert not amb.viva(t1) and not amb.viva(t2), etichetta
            else:
                assert amb.viva(t1) and amb.viva(t2), f"negato ma sessioni intatte: {etichetta}"
                if atteso == 404:
                    corpi_404.append(senza_correlazione(r.json()))
                    corpi_404.append(senza_correlazione(d.json()))
                    corpi_404.append(senza_correlazione(ra.json()))
    assert len(corpi_404) >= 15 and all(c == corpi_404[0] for c in corpi_404), "404 uniforme"
    assert corpi_404[0]["code"] == "risorsa_non_disponibile"
    motivi = {e.reason_code for e in amb.banco.audit.eventi if e.outcome == "negato"}
    assert {"ruolo_non_consentito", "ambito_insufficiente", "auto_gestione"} <= motivi


def test_un_operatore_riceve_403_anche_per_un_bersaglio_inesistente(amb: Amb, az: Azienda) -> None:
    _, nome = nuovo(amb, az, O)
    h = amb.bearer(amb.login(az, nome))
    amb.banco.audit.eventi.clear()
    for r in (
        amb.client.get(url(az, uuid.uuid4()), headers=h),
        amb.client.delete(url(az, uuid.uuid4(), uuid.uuid4()), headers=h),
        amb.client.post(url(az, uuid.uuid4(), "revoke-all"), headers=h),
    ):
        assert r.status_code == 403, "come un bersaglio esistente: nessun indizio sull'esistenza"
    assert {e.reason_code for e in amb.banco.audit.eventi} == {"ruolo_non_consentito"}


def test_deny_sulla_chiave_sessioni_nega_e_deny_su_account_non_impedisce(amb: Amb, az: Azienda) -> None:
    d_id, _ = nuovo(amb, az, D, [az.s1, az.s2])
    b_id, b_nome = nuovo(amb, az, A)
    c_id, c_nome = nuovo(amb, az, A)
    m_id, m_nome = nuovo(amb, az, A, [az.s1, az.s2])
    o1, o1_nome = nuovo(amb, az, O)
    o2, _ = nuovo(amb, az, O, [az.s2])
    om, _ = nuovo(amb, az, O, [az.s1, az.s2])
    hb, hc, hm = (amb.bearer(amb.login(az, n)) for n in (b_nome, c_nome, m_nome))
    t = amb.login(az, o1_nome)
    assert amb.client.get(url(az, o1), headers=hb).status_code == 200, "positivo: prima del deny"

    # 1) deny su sessioni.ordinari.gestire per B (S1): elenco, revoca singola e revoke-all negati
    nega_con_deny(amb, az, b_id, "sessioni.ordinari.gestire", az.s1, d_id)
    for r in (
        amb.client.get(url(az, o1), headers=hb),
        amb.client.delete(url(az, o1, t["session_id"]), headers=hb),
        amb.client.post(url(az, o1, "revoke-all"), headers=hb),
    ):
        assert r.status_code == 403
    assert amb.viva(t), "il deny ha fermato la revoca"
    negati = [e for e in amb.banco.audit.eventi if e.reason_code == "permesso_negato"]
    assert len(negati) == 3 and {e.object_code for e in negati} == {"sessioni.ordinari.gestire"}
    assert amb.client.get(url(az, o1), headers=hc).status_code == 200, "positivo: un altro A non e toccato"

    # 2) deny su account.ordinari.gestire per C (ovunque): niente gestione account, sessioni si
    nega_con_deny(amb, az, c_id, "account.ordinari.gestire", None, d_id)
    assert amb.client.get(f"/api/v1/tenants/{az.id}/accounts/{o1}", headers=hc).status_code == 403
    assert amb.client.get(url(az, o1), headers=hc).status_code == 200
    assert amb.client.delete(url(az, o1, t["session_id"]), headers=hc).status_code == 204
    assert not amb.viva(t), "la sessione rubata si chiude anche con la gestione account negata"

    # 3) deny per sede: M (S1+S2) con deny su S2 non gestisce account che toccano S2, ma quelli solo su S1
    nega_con_deny(amb, az, m_id, "sessioni.ordinari.gestire", az.s2, d_id)
    assert amb.client.get(url(az, o1), headers=hm).status_code == 200
    assert amb.client.get(url(az, o2), headers=hm).status_code == 403
    assert amb.client.get(url(az, om), headers=hm).status_code == 403, "ogni sede del bersaglio deve valere"


def test_account_sospeso_sessioni_gia_chiuse_e_attore_non_valido(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    d, t = amb.login(az, d_nome), amb.login(az, o_nome)
    versione = amb.righe(az, "SELECT version FROM account WHERE id = %s", o_id)[0][0]
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{o_id}/suspend",
        headers={**amb.bearer(d), "If-Match": f'"{versione}"'},
        json={"reason_code": "prova"},
    )
    assert r.status_code == 200, r.text
    assert amb.client.get(url(az, o_id), headers=amb.bearer(d)).json() == {"items": [], "truncated": False}
    assert amb.client.post(url(az, o_id, "revoke-all"), headers=amb.bearer(d)).json() == {"revoked": 0}
    assert amb.client.delete(url(az, o_id, t["session_id"]), headers=amb.bearer(d)).status_code == 404
    # attore non piu valido: sessione revocata, o revisione cambiata
    assert amb.client.post("/api/v1/auth/logout", headers=amb.bearer(d)).status_code == 204
    for r in (
        amb.client.get(url(az, o_id), headers=amb.bearer(d)),
        amb.client.delete(url(az, o_id, uuid.uuid4()), headers=amb.bearer(d)),
        amb.client.post(url(az, o_id, "revoke-all"), headers=amb.bearer(d)),
    ):
        assert r.status_code == 401
    d_ok = amb.login(az, d_nome)
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE account SET auth_revision = auth_revision + 1 WHERE id = %s", (d_id,))
    assert amb.client.get(url(az, o_id), headers=amb.bearer(d_ok)).status_code == 401


def test_senza_ticket_401_e_id_malformati_422(amb: Amb, az: Azienda) -> None:
    d_id, d_nome = nuovo(amb, az, D)
    h = amb.bearer(amb.login(az, d_nome))
    for metodo, percorso in (
        ("GET", url(az, uuid.uuid4())),
        ("DELETE", url(az, uuid.uuid4(), uuid.uuid4())),
        ("POST", url(az, uuid.uuid4(), "revoke-all")),
    ):
        assert amb.client.request(metodo, percorso).status_code == 401
        assert amb.client.request(metodo, percorso, headers={"Authorization": "Bearer x"}).status_code == 401
    assert amb.client.get(url(az, "non-un-uuid"), headers=h).status_code == 422
    assert amb.client.delete(url(az, d_id, "non-un-uuid"), headers=h).status_code == 422
    assert amb.client.post(url(az, "non-un-uuid", "revoke-all"), headers=h).status_code == 422
    # tenant malformato: 404 uniforme con audit, come ogni rotta sotto /tenants/
    r = amb.client.get(f"/api/v1/tenants/non-un-uuid/accounts/{d_id}/sessions", headers=h)
    assert r.status_code == 404


def test_client_web_i_cookie_richiedono_origin_e_csrf_per_modificare(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    cookie = amb.login_web(az, d_nome)
    t = amb.login(az, o_nome)
    csrf = {sessioni.INTESTAZIONE_CSRF: cookie[sessioni.COOKIE_CSRF], "Origin": ORIGINE_WEB}
    assert amb.web.get(url(az, o_id)).status_code == 200, "lettura con il solo cookie"
    percorso = url(az, o_id, t["session_id"])
    assert amb.web.delete(percorso).status_code == 403
    assert amb.web.delete(percorso, headers={"Origin": ORIGINE_WEB}).status_code == 403
    assert amb.web.post(url(az, o_id, "revoke-all"), headers={"Origin": ORIGINE_WEB}).status_code == 403
    assert amb.viva(t), "senza CSRF nulla cambia"
    assert amb.web.delete(percorso, headers=csrf).status_code == 204
    assert not amb.viva(t)


# --- isolamento fra aziende ----------


def test_isolamento_fra_aziende_percorso_identificatori_e_audit(amb: Amb) -> None:
    a, b = azienda_nuova(amb.banco.owner), azienda_nuova(amb.banco.owner)
    _, da_nome = nuovo(amb, a, D)
    ob_id, ob_nome = nuovo(amb, b, O)
    _, db_nome = nuovo(amb, b, D)
    oa_id, oa_nome = nuovo(amb, a, O)
    da, db = amb.bearer(amb.login(a, da_nome)), amb.bearer(amb.login(b, db_nome))
    tb = amb.login(b, ob_nome)
    ta = amb.login(a, oa_nome)
    amb.banco.audit.eventi.clear()
    # tenant di B nel percorso con l'identita di A: 404 uniforme prima del database, audit con il tenant di A
    risposte = [
        amb.client.get(url(b, ob_id), headers=da),
        amb.client.delete(url(b, ob_id, tb["session_id"]), headers=da),
        amb.client.post(url(b, ob_id, "revoke-all"), headers=da),
    ]
    assert [r.status_code for r in risposte] == [404, 404, 404]
    negati = [e for e in amb.banco.audit.eventi if e.reason_code == "tenant_diverso"]
    assert len(negati) == 3 and all(e.tenant_ref == a.id and e.target_ref is None for e in negati)
    assert {e.action_code for e in negati} == {
        sessioni_altrui.A_ELENCO,
        sessioni_altrui.A_REVOCA,
        sessioni_altrui.A_REVOCA_TUTTE,
    }
    # tenant giusto, ma identificativi di B: nessun effetto, stesso corpo di un account inesistente
    inesistente = amb.client.get(url(a, uuid.uuid4()), headers=da)
    altrui = [
        amb.client.get(url(a, ob_id), headers=da),
        amb.client.delete(url(a, ob_id, tb["session_id"]), headers=da),
        amb.client.post(url(a, ob_id, "revoke-all"), headers=da),
        amb.client.delete(url(a, oa_id, tb["session_id"]), headers=da),  # sessione di B su un account di A
    ]
    assert [r.status_code for r in altrui] == [404, 404, 404, 404]
    assert {r.content.replace(r.json()["correlation_id"].encode(), b"") for r in [*altrui, inesistente]} == {
        inesistente.content.replace(inesistente.json()["correlation_id"].encode(), b"")
    }, "stessa risposta di un id inesistente"
    assert amb.viva(tb) and amb.viva(ta)
    assert amb.stato_sessione(b, tb["session_id"]) == (None, None)
    # positivi: ciascuno gestisce la propria azienda
    assert amb.client.get(url(b, ob_id), headers=db).json()["items"][0]["id"] == tb["session_id"]
    assert amb.client.post(url(a, oa_id, "revoke-all"), headers=da).json() == {"revoked": 1}
    assert amb.viva(tb) and not amb.viva(ta)
    # contesto RLS: lo stesso id sessione in un'altra azienda non si vede nemmeno con una query diretta
    assert amb.righe(a, "SELECT count(*) FROM session WHERE id = %s", tb["session_id"])[0][0] == 0


def test_la_sessione_di_un_altro_account_della_stessa_azienda_e_404(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o1, n1 = nuovo(amb, az, O)
    _, n2 = nuovo(amb, az, O)
    h = amb.bearer(amb.login(az, d_nome))
    t1, t2 = amb.login(az, n1), amb.login(az, n2)
    assert amb.client.delete(url(az, o1, t2["session_id"]), headers=h).status_code == 404
    assert amb.viva(t2), "la sessione di o2 non e stata toccata passando da o1"
    assert amb.client.delete(url(az, o1, t1["session_id"]), headers=h).status_code == 204


# --- concorrenza ----------


def servizi(
    amb: Amb, engine: Any
) -> tuple[account.ServizioAccount, Any, sessioni_altrui.ServizioSessioniAltrui]:
    acc = account.ServizioAccount(engine, amb.banco.audit, orologio=amb.banco.orologio)
    auth = amb.banco.servizio(engine)
    return acc, auth, sessioni_altrui.ServizioSessioniAltrui(acc, auth.sessioni)


def sessione_di(amb: Amb, corpo: dict[str, Any]) -> realtime.Sessione:
    s = amb.banco.emettitore.verifica_ticket(corpo["ticket"])
    assert s is not None
    return s


def test_revoca_admin_contro_rinnovo_in_ordine_noto_con_lock_veri(amb: Amb, az: Azienda) -> None:
    """Il migrator tiene il lock sulla riga della sessione: la prima richiesta in coda vince. Se vince il
    rinnovo, la revoca chiude poi la sessione ruotata; se vince la revoca, il rinnovo riceve il 401."""
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    d = amb.login(az, d_nome)
    sd = sessione_di(amb, d)
    esiti: dict[str, Any] = {}
    for ordine in ("rinnovo_prima", "revoca_prima"):
        t = amb.login(az, o_nome)
        sid = uuid.UUID(t["session_id"])

        async def scenario(
            engine: Any, t: dict[str, Any] = t, sid: uuid.UUID = sid, ordine: str = ordine
        ) -> Any:
            _, auth, altrui = servizi(amb, engine)
            prima = auth.sessioni.rinnova(t["refresh_token"], "android")
            seconda = altrui.revoca(sd, o_id, sid)
            if ordine == "revoca_prima":
                prima, seconda = seconda, prima
            with psycopg.connect(amb.banco.owner) as c:
                c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
                c.execute("SELECT 1 FROM session WHERE id = %s FOR UPDATE", (sid,))
                p1 = asyncio.ensure_future(prima)
                await asyncio.sleep(0.6)
                p2 = asyncio.ensure_future(seconda)
                await asyncio.sleep(0.6)
                assert not p1.done() and not p2.done(), "entrambe attendono il lock della sessione"
                c.rollback()
            return await asyncio.gather(p1, p2, return_exceptions=True)

        esiti[ordine] = (t, esegui(amb.banco.app, scenario))
    t, (rinnovo, revoca) = esiti["rinnovo_prima"]
    assert not isinstance(rinnovo, Exception) and revoca is None
    assert not amb.viva({"ticket": rinnovo.valore}), "il ticket del rinnovo vinto muore con la revoca"
    assert amb.stato_sessione(az, t["session_id"]) == ("admin", sessione_di(amb, d).account_id)
    t, (revoca, rinnovo) = esiti["revoca_prima"]
    assert revoca is None and isinstance(rinnovo, sessioni.SessioneNonValida)
    assert amb.stato_sessione(az, t["session_id"])[0] == "admin"


def test_revoca_admin_contro_rinnovo_in_parallelo_nessun_errore_e_sessione_sempre_chiusa(
    amb: Amb, az: Azienda
) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    sd = sessione_di(amb, amb.login(az, d_nome))
    casi = [amb.login(az, o_nome) for _ in range(8)]

    async def scenario(engine: Any) -> list[Any]:
        _, auth, altrui = servizi(amb, engine)
        tutti = []
        for i, t in enumerate(casi):
            lavori = [
                altrui.revoca(sd, o_id, uuid.UUID(t["session_id"])),
                auth.sessioni.rinnova(t["refresh_token"], "android"),
            ]
            if i % 2:
                lavori.reverse()
            tutti.append((i % 2, await asyncio.gather(*lavori, return_exceptions=True)))
        return tutti

    for rovescio, (a, b) in esegui(amb.banco.app, scenario):
        revoca, rinnovo = (b, a) if rovescio else (a, b)
        assert revoca is None, "la revoca non fallisce mai (nessun deadlock)"
        assert not isinstance(rinnovo, Exception) or isinstance(rinnovo, sessioni.SessioneNonValida)
        if not isinstance(rinnovo, Exception):
            assert not amb.viva({"ticket": rinnovo.valore})
    assert {
        r[0] for r in amb.righe(az, "SELECT revoked_reason FROM session WHERE account_id = %s", o_id)
    } == {"admin"}
    for t in casi:
        assert (
            amb.client.post("/api/v1/auth/refresh", json={"refresh_token": t["refresh_token"]}).status_code
            == 401
        )


def test_revoke_all_contro_cambio_di_sede_valuta_le_sedi_dopo_il_lock(amb: Amb, az: Azienda) -> None:
    """A (solo S1) chiude le sessioni di un O su S1. Mentre attende il lock sulla riga dell'O, la Direzione
    gli aggiunge S2 (commit): l'O non e piu coperto per intero, quindi 403 e nessuna sessione chiusa. Senza
    la rilettura dopo il lock la richiesta userebbe le sedi di prima."""
    d_id, _ = nuovo(amb, az, D, [az.s1, az.s2])
    _, a_nome = nuovo(amb, az, A)
    o_id, o_nome = nuovo(amb, az, O)
    t1, t2 = amb.login(az, o_nome), amb.login(az, o_nome)
    sa = sessione_di(amb, amb.login(az, a_nome))

    async def scenario(engine: Any) -> Any:
        _, _, altrui = servizi(amb, engine)
        with psycopg.connect(amb.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute("SELECT 1 FROM account WHERE id = %s FOR NO KEY UPDATE", (o_id,))
            lavoro = asyncio.ensure_future(altrui.revoca_tutte(sa, o_id))
            await asyncio.sleep(0.8)
            assert not lavoro.done(), "la revoca attende il lock sulla riga dell'account"
            c.execute(
                "INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_by) "
                "VALUES (%s, %s, %s, %s)",
                (az.id, o_id, az.s2, d_id),
            )
            c.commit()
        return (await asyncio.gather(lavoro, return_exceptions=True))[0]

    esito = esegui(amb.banco.app, scenario)
    assert isinstance(esito, account.NonConsentito) and esito.motivo == "ambito_insufficiente"
    assert amb.viva(t1) and amb.viva(t2), "nessuna sessione chiusa fuori dal mandato"
    assert amb.stato_sessione(az, t1["session_id"]) == (None, None)


def test_revoke_all_contro_cambio_di_sede_in_parallelo_e_sempre_coerente(amb: Amb, az: Azienda) -> None:
    """Revoca e cambio di sede in parallelo: o la revoca vince (sessioni chiuse e poi la sede cambia), o vince
    il cambio (403, sessioni intatte). Mai una revoca eseguita su un account non piu coperto."""
    _, d_nome = nuovo(amb, az, D, [az.s1, az.s2])
    _, a_nome = nuovo(amb, az, A)
    sd = sessione_di(amb, amb.login(az, d_nome))
    sa = sessione_di(amb, amb.login(az, a_nome))
    casi = []
    for _ in range(6):
        o_id, o_nome = nuovo(amb, az, O)
        casi.append((o_id, amb.login(az, o_nome), amb.login(az, o_nome)))

    async def scenario(engine: Any) -> list[Any]:
        acc, _, altrui = servizi(amb, engine)
        tutti = []
        for i, (o_id, _, _) in enumerate(casi):
            versione = amb.righe(az, "SELECT version FROM account WHERE id = %s", o_id)[0][0]
            lavori = [
                altrui.revoca_tutte(sa, o_id),
                acc.modifica(sd, o_id, account.ModificaAccount(site_ids=[az.s1, az.s2]), int(versione)),
            ]
            if i % 2:
                lavori.reverse()
            tutti.append(await asyncio.gather(*lavori, return_exceptions=True))
        return tutti

    esiti = esegui(amb.banco.app, scenario)
    for i, ((o_id, t1, t2), r) in enumerate(zip(casi, esiti, strict=True)):
        revoca, modifica = (r[1], r[0]) if i % 2 else (r[0], r[1])
        assert not isinstance(modifica, Exception), "il cambio di sede riesce sempre"
        sedi = {
            x[0] for x in amb.righe(az, "SELECT site_id FROM account_site_scope WHERE account_id = %s", o_id)
        }
        assert sedi == {az.s1, az.s2}
        if isinstance(revoca, Exception):
            assert isinstance(revoca, account.NonConsentito) and revoca.motivo == "ambito_insufficiente"
            # nessuna revoca amministrativa (il cambio di sede avanza da se la revisione dell'account)
            assert amb.stato_sessione(az, t1["session_id"]) == (None, None)
            assert amb.stato_sessione(az, t2["session_id"]) == (None, None)
        else:
            assert revoca.revoked == 2 and not amb.viva(t1) and not amb.viva(t2)
            assert amb.stato_sessione(az, t1["session_id"])[0] == "admin"


# --- audit, notifica, log ----------


def test_audit_prima_della_notifica_e_notifica_guasta_non_fa_fallire_la_risposta(
    amb: Amb, az: Azienda
) -> None:
    d_id, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    sd = sessione_di(amb, amb.login(az, d_nome))
    t1, t2 = amb.login(az, o_nome), amb.login(az, o_nome)
    visti: list[tuple[Any, list[str]]] = []

    async def scenario(engine: Any) -> Any:
        _, auth, altrui = servizi(amb, engine)

        async def notifica(t: uuid.UUID, s: str | None, a: uuid.UUID | None, x: str | None) -> None:
            visti.append(((t, s, a, x), [e.action_code for e in amb.banco.audit.eventi]))
            raise RuntimeError("testo-segreto-del-guasto")

        auth.sessioni.notifica = notifica
        await altrui.revoca(sd, o_id, uuid.UUID(t1["session_id"]))
        primo = await altrui.revoca_tutte(sd, o_id)
        secondo = await altrui.revoca_tutte(sd, o_id)  # niente da chiudere: nessuna notifica
        assert secondo.revoked == 0
        return primo

    with structlog.testing.capture_logs() as log:
        esito = esegui(amb.banco.app, scenario)
    assert esito.revoked == 1, "il guasto della notifica non annulla la revoca ne fa fallire la risposta"
    assert len(visti) == 2, "revoke-all senza sessioni da chiudere non notifica"
    (c1, a1), (c2, a2) = visti
    assert c1 == (az.id, f"p{uuid.UUID(t1['session_id']).hex}", None, None)
    assert sessioni_altrui.A_REVOCA in a1, "audit registrato prima della notifica"
    assert c2 == (az.id, None, o_id, None) and sessioni_altrui.A_REVOCA_TUTTE in a2
    assert "testo-segreto-del-guasto" not in repr(log), "nel log solo la classe dell'errore"
    assert not amb.viva(t2)
    ok = [
        e
        for e in amb.banco.audit.eventi
        if e.outcome == "consentito" and e.action_code.startswith("sessioni.")
    ]
    # Atteso CAMBIATO da W-SEC-009 (prima: `target_ref` = account bersaglio per tutti e tre): la revoca di UNA
    # sessione ha per bersaglio la SESSIONE (chiude il residuo "audit senza id sessione"), con l'account come
    # soggetto; revoke-all (anche quella senza nulla da chiudere) resta sull'account.
    sessione_revocata = uuid.UUID(t1["session_id"])
    assert [
        (e.action_code, e.actor_ref, e.target_type, e.target_ref, e.subject_account_ref, e.tenant_ref)
        for e in ok
    ] == [
        (sessioni_altrui.A_REVOCA, d_id, "session", sessione_revocata, o_id, az.id),
        (sessioni_altrui.A_REVOCA_TUTTE, d_id, "account", o_id, o_id, az.id),
        (sessioni_altrui.A_REVOCA_TUTTE, d_id, "account", o_id, o_id, az.id),
    ]


def test_nessun_segreto_nei_log_e_nell_audit(amb: Amb, az: Azienda) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    segreti: set[str] = set()
    with structlog.testing.capture_logs() as log:
        d = amb.login(az, d_nome, UA_ANDROID)
        a1, a2 = amb.login(az, o_nome, UA_ANDROID), amb.login(az, o_nome, UA_WEB)
        cookie = amb.login_web(az, o_nome)
        segreti |= {d["ticket"], d["refresh_token"], a1["ticket"], a1["refresh_token"], a2["refresh_token"]}
        segreti |= set(cookie.values())
        h = amb.bearer(d)
        amb.client.get(url(az, o_id), headers=h)
        amb.client.delete(url(az, o_id, a1["session_id"]), headers=h)
        amb.client.post(url(az, o_id, "revoke-all"), headers=h)
        amb.client.post(url(az, o_id, "revoke-all"), headers=h)
    testo = repr(log) + repr(amb.banco.audit.eventi)
    assert len(segreti) >= 8 and all(len(x) > 20 for x in segreti)
    assert not [x for x in segreti if x in testo], "un segreto e finito nei log o nell'audit"
    for dato in (UA_ANDROID, UA_WEB, "okhttp", "Mozilla", o_nome, d_nome, PWD):
        assert dato not in testo, "ne User-Agent ne username ne password nei log o nell'audit"
    azioni = {e.action_code for e in amb.banco.audit.eventi}
    assert {sessioni_altrui.A_ELENCO, sessioni_altrui.A_REVOCA, sessioni_altrui.A_REVOCA_TUTTE} <= azioni


# --- due repliche (RabbitMQ, scambio hcm.revoche) ----------


@pytest.mark.broker
def test_revoca_admin_fra_due_repliche(owner_dsn: str, app_dsn: str) -> None:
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
        _, d_nome = utente(owner_dsn, az, ruolo=D)
        o_id, o_nome = utente(owner_dsn, az, ruolo=O)
        _, p_nome = utente(owner_dsn, az, ruolo=O)

        def accedi(c: TestClient, nome: str) -> dict[str, Any]:
            r = c.post(
                "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": PWD}
            )
            assert r.status_code == 200
            return dict(r.json())

        with replica() as a, replica() as b:
            time.sleep(1.5)  # le code esclusive delle due repliche sono pronte
            d = {"Authorization": f"Bearer {accedi(b, d_nome)['ticket']}"}
            t1, t2, p = accedi(a, o_nome), accedi(a, o_nome), accedi(a, p_nome)

            def h(c: dict[str, Any]) -> dict[str, str]:
                return {"Authorization": f"Bearer {c['ticket']}"}

            with (
                a.websocket_connect("/api/v1/ws", headers=h(t1)) as w1,
                a.websocket_connect("/api/v1/ws", headers=h(t2)) as w2,
                a.websocket_connect("/api/v1/ws", headers=h(p)) as wp,
            ):
                for w in (w1, w2, wp):
                    w.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
                    assert w.receive_json()["kind"] == "error", "positivo: aperti sulla replica A"
                # revoca singola ordinata alla replica B: si chiude solo il socket di t1 sulla replica A
                r = b.delete(url(az, o_id, t1["session_id"]), headers=d)
                assert r.status_code == 204
                assert w1.receive_json() == {"kind": "session_revoked"}
                w2.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
                assert w2.receive_json()["kind"] == "error", "l'altra sessione resta aperta"
                # revoke-all ordinata a B: si chiude il socket dell'account su A, non quello di un altro
                assert b.post(url(az, o_id, "revoke-all"), headers=d).json() == {"revoked": 1}
                assert w2.receive_json() == {"kind": "session_revoked"}
                wp.send_json({"tipo": "subscribe", "ambito": f"account:{uuid.uuid4()}"})
                assert wp.receive_json()["kind"] == "error"
            assert a.get("/api/v1/me", headers=h(t2)).status_code == 401, "visibile da ogni replica (DB)"
            assert a.get("/api/v1/me", headers=h(p)).status_code == 200
    finally:
        migrate.run(owner_dsn, "downgrade", "base")


# --- deduplica dell'evento tecnico da due dispositivi (CA-SEC-006-01, parte M03) ----------


def test_stesso_evento_tecnico_da_due_dispositivi_si_esegue_una_sola_volta(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Residuo dichiarato: l'endpoint di sync (M04+) e le visite (M06) non esistono ancora. In M03 si prova la
    deduplica per (azienda, tipo, chiave) del job tecnico: due dispositivi dello stesso account ripetono lo
    stesso evento offline, in parallelo, e l'esecuzione e una sola."""
    _, nome = nuovo(amb, az, O)
    altra = azienda_nuova(amb.banco.owner)
    d1, d2 = amb.login(az, nome, UA_ANDROID), amb.login(az, nome, UA_ANDROID)
    assert d1["session_id"] != d2["session_id"]
    pubblicati: list[uuid.UUID] = []

    def pubblica(t: uuid.UUID, j: uuid.UUID, p: jobs.Priorita, ritardo: float = 0) -> None:
        pubblicati.append(j)

    monkeypatch.setattr(jobs, "pubblica", pubblica)
    monkeypatch.setattr(jobs, "_DSN_WORKER", amb.banco.app)
    esecuzioni: list[dict[str, Any]] = []

    def evento_offline(par: dict[str, Any]) -> dict[str, Any]:
        esecuzioni.append(par)
        return {"ok": 1}

    monkeypatch.setitem(jobs.HANDLERS, "prova.evento_offline", evento_offline)
    chiave = f"evento-offline-{uuid.uuid4()}"
    barriera = threading.Barrier(2)

    def dal_dispositivo(_: int) -> jobs.Invio:
        barriera.wait()
        return jobs.invia(
            amb.banco.app, az.id, "prova.evento_offline", jobs.Priorita.P3, chiave, {"evento": "x"}
        )

    with ThreadPoolExecutor(2) as pool:
        invii = list(pool.map(dal_dispositivo, range(2)))
    assert sorted(i.nuovo for i in invii) == [False, True], "uno solo crea il job"
    assert invii[0].job_id == invii[1].job_id and pubblicati == [invii[0].job_id]
    # lo stesso evento in un'altra azienda e un altro job (la deduplica e per azienda)
    assert jobs.invia(amb.banco.app, altra.id, "prova.evento_offline", jobs.Priorita.P3, chiave).nuovo
    # il messaggio arriva due volte (consegna ripetuta): una sola esecuzione
    stati = [jobs._esegui(str(az.id), str(invii[0].job_id)) for _ in range(2)]
    assert stati == ["completato", "duplicato"] and len(esecuzioni) == 1
    righe = amb.righe(az, "SELECT stato, tentativi FROM tec_job WHERE chiave_dedup = %s", chiave)
    assert righe == [("completato", 1)]


# --- stalli, lock prima dell'autorizzazione, troncamento ----------


def test_revoche_incrociate_fra_due_direzioni_con_attivita_da_aggiornare_nessuno_stallo(
    amb: Amb, az: Azienda
) -> None:
    """D1 chiude le sessioni di D2 mentre D2 chiude quelle di D1, con l'orologio oltre i 5 minuti (ognuno
    aggiorna l'ultima attivita della propria sessione e ne tiene il lock): senza ripetizione su stallo
    PostgreSQL annulla una transazione (40P01) e la risposta sarebbe un 500. Esiti ammessi: la revoca riesce,
    oppure l'attore ha gia perso la sessione (401). Mai un errore del database."""
    coppie = []
    for _ in range(8):
        (i1, n1), (i2, n2) = nuovo(amb, az, D), nuovo(amb, az, D)
        coppie.append((i1, i2, amb.login(az, n1), amb.login(az, n1), amb.login(az, n2), amb.login(az, n2)))
    amb.banco.avanza(minutes=6)  # i ticket (15 minuti) valgono ancora; l'attivita e piu vecchia di 5 minuti

    async def scenario(engine: Any) -> list[Any]:
        _, _, altrui = servizi(amb, engine)
        tutti = []
        for i1, i2, a1, _, a2, _ in coppie:
            s1, s2 = sessione_di(amb, a1), sessione_di(amb, a2)
            tutti.append(
                await asyncio.gather(
                    altrui.revoca_tutte(s1, i2), altrui.revoca_tutte(s2, i1), return_exceptions=True
                )
            )
        return tutti

    for esito in esegui(amb.banco.app, scenario):
        for r in esito:
            assert not isinstance(r, Exception) or isinstance(r, account.NonAutenticato), repr(r)


def test_revoke_all_admin_contro_revoke_others_dello_stesso_account_nessuno_stallo(
    amb: Amb, az: Azienda
) -> None:
    _, d_nome = nuovo(amb, az, D)
    casi = []
    for _ in range(8):
        o_id, o_nome = nuovo(amb, az, O)
        casi.append((o_id, [amb.login(az, o_nome) for _ in range(4)]))
    sd = sessione_di(amb, amb.login(az, d_nome))
    amb.banco.avanza(minutes=6)

    async def scenario(engine: Any) -> list[Any]:
        _, auth, altrui = servizi(amb, engine)
        tutti = []
        for o_id, ts in casi:
            tutti.append(
                await asyncio.gather(
                    altrui.revoca_tutte(sd, o_id),
                    auth.sessioni.revoca_altre(sessione_di(amb, ts[0])),
                    return_exceptions=True,
                )
            )
        return tutti

    esiti = esegui(amb.banco.app, scenario)
    for (o_id, ts), (admin, altre) in zip(casi, esiti, strict=True):
        assert not isinstance(admin, Exception), repr(admin)
        assert not isinstance(altre, Exception) or isinstance(altre, sessioni.SessioneNonValida), repr(altre)
        assert not any(amb.viva(t) for t in ts[1:]), "le altre sessioni sono sempre chiuse"
        vive = amb.righe(
            az, "SELECT count(*) FROM session WHERE account_id = %s AND revoked_at IS NULL", o_id
        )
        assert vive[0][0] <= 1


def test_il_lock_sul_bersaglio_non_precede_l_autorizzazione(amb: Amb, az: Azienda) -> None:
    """Il migrator tiene la riga di un D. Un A non autorizzato (un D per lui non esiste) riceve 404 subito,
    senza attendere il lock; una Direzione autorizzata invece attende (positivo)."""
    _, a_nome = nuovo(amb, az, A)
    d1_id, _ = nuovo(amb, az, D)
    _, d2_nome = nuovo(amb, az, D)
    sa = sessione_di(amb, amb.login(az, a_nome))
    sd2 = sessione_di(amb, amb.login(az, d2_nome))

    async def scenario(engine: Any) -> tuple[Any, bool]:
        _, _, altrui = servizi(amb, engine)
        with psycopg.connect(amb.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute("SELECT 1 FROM account WHERE id = %s FOR NO KEY UPDATE", (d1_id,))
            non_autorizzato = (
                await asyncio.gather(
                    asyncio.wait_for(altrui.revoca_tutte(sa, d1_id), timeout=3), return_exceptions=True
                )
            )[0]
            autorizzato = asyncio.ensure_future(altrui.revoca_tutte(sd2, d1_id))
            await asyncio.sleep(0.8)
            attende = not autorizzato.done()
            c.rollback()
        await autorizzato
        return non_autorizzato, attende

    non_autorizzato, attende = esegui(amb.banco.app, scenario)
    assert isinstance(non_autorizzato, account.NonTrovato), repr(non_autorizzato)
    assert attende, "positivo: chi e autorizzato attende il lock"


def test_elenco_troncato_indicatore_truncated(amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch) -> None:
    _, d_nome = nuovo(amb, az, D)
    o_id, o_nome = nuovo(amb, az, O)
    h = amb.bearer(amb.login(az, d_nome))
    monkeypatch.setattr(sessioni_altrui, "LIMITE_ELENCO", 2)
    amb.login(az, o_nome)
    amb.login(az, o_nome)
    esatto = amb.client.get(url(az, o_id), headers=h).json()
    assert len(esatto["items"]) == 2 and esatto["truncated"] is False
    amb.login(az, o_nome)
    troncato = amb.client.get(url(az, o_id), headers=h).json()
    assert len(troncato["items"]) == 2 and troncato["truncated"] is True
    assert amb.client.post(url(az, o_id, "revoke-all"), headers=h).json() == {"revoked": 3}, (
        "la revoca non ha limite"
    )
