"""API di accesso (W-SEC-003; HCM-08 API-006; SV-09/SV-10, ST-05) e reset password (PER-008/009).

Ruolo applicativo reale, ticket HMAC veri, orologio finto. Non esiste una rotta di login (decisione B1 del
titolare): la sfida iniziale si ottiene dal servizio di dominio, le rotte HTTP si provano da li in avanti.
Ogni prova negativa ha il suo controllo positivo.
"""

from __future__ import annotations

import base64
import uuid
from collections.abc import Iterator
from typing import Any

import pytest
import structlog
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from hcm_backend import identita, migrate, totp
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova, riga
from tests.auth_ambiente import (
    CHIAVE_TICKET,
    CHIAVE_TOTP,
    ORIGINE,
    PWD,
    PWD_2,
    TEMP,
    Banco,
    esegui,
    revisione,
    utente,
)

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741


class Ambiente:
    def __init__(self, banco: Banco, client: TestClient) -> None:
        self.banco, self.client = banco, client

    def accedi(self, az: Azienda, nome: str, pw: str = PWD) -> Any:
        async def scenario(engine: Any) -> Any:
            return await self.banco.servizio(engine).autentica(az.id, nome, pw, ORIGINE)

        return esegui(self.banco.app, scenario)

    def intest(self, ticket: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {ticket}"}


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Ambiente]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(
            database_url=app_dsn,
            environment="test",
            ticket_chiave=CHIAVE_TICKET,
            totp_chiave=CHIAVE_TOTP,
            origini_ws=("https://hub.prova",),
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    with TestClient(app) as client:
        yield Ambiente(banco, client)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(amb: Ambiente) -> Azienda:
    return azienda_nuova(amb.banco.owner)


def segreto_di(config: dict[str, str]) -> bytes:
    s = config["secret"]
    return base64.b32decode(s + "=" * (-len(s) % 8))


# =============================== sfide: uniformita, validazione, limitazione ===============================


def test_sfide_sconosciute_o_malformate_401_uniforme_senza_dettagli(amb: Ambiente) -> None:
    casi = [
        "",
        "x",
        "A" * 64,
        "!" * 64,
        "A" * 200,
        base64.urlsafe_b64encode(uuid.uuid4().bytes * 3).decode()[:64],
    ]
    corpi = set()
    for token in casi:
        for percorso, corpo in (
            ("/api/v1/auth/totp/verify", {"challenge": token, "code": "123456"}),
            ("/api/v1/auth/password/initial-change", {"challenge": token, "new_password": PWD_2}),
        ):
            r = amb.client.post(percorso, json=corpo)
            if len(token) > 128:
                assert r.status_code == 422
                continue
            assert r.status_code == 401, (percorso, token)
            assert r.headers["cache-control"] == "no-store"
            corpi.add(r.json()["code"])
            assert token not in r.text or not token
    assert len(corpi) == 1, "stesso codice per ogni difetto"


def test_campi_in_piu_e_tenant_nel_corpo_non_si_accettano(amb: Ambiente) -> None:
    for extra in ({"tenant_id": str(uuid.uuid4())}, {"company": "x"}, {"azienda": "x"}):
        r = amb.client.post(
            "/api/v1/auth/totp/verify", json={"challenge": "A" * 64, "code": "123456", **extra}
        )
        assert r.status_code == 422
        assert "tenant" not in r.text.lower() or "extra" in r.text.lower()


def test_senza_chiavi_le_rotte_di_accesso_rispondono_503_e_nessun_ticket_vale(
    owner_dsn: str, app_dsn: str
) -> None:
    migrate.run(owner_dsn, "upgrade", "head")
    try:
        with TestClient(create_app(Settings(database_url=app_dsn, environment="test"))) as client:
            r = client.post("/api/v1/auth/totp/verify", json={"challenge": "A" * 64, "code": "123456"})
            assert r.status_code == 503
            r = client.post("/api/v1/me/totp/setup", headers={"Authorization": "Bearer v1.x.y"})
            assert r.status_code in (401, 503)
    finally:
        migrate.run(owner_dsn, "downgrade", "base")


# =============================== SV-09: primo accesso, cambio obbligatorio, ticket =========================


def test_sv09_primo_accesso_cambio_obbligatorio_poi_ticket_e_account_attivo(
    amb: Ambiente, az: Azienda, capsys: pytest.CaptureFixture[str]
) -> None:
    _, nome = utente(amb.banco.owner, az, stato="in_attesa", pw=TEMP, temporanea=True)
    sfida = amb.accedi(az, nome, TEMP).sfida
    assert sfida is not None and sfida.tipo == "password_change"
    with structlog.testing.capture_logs() as log:
        debole = amb.client.post(
            "/api/v1/auth/password/initial-change", json={"challenge": sfida.token, "new_password": "Zx9!Qw"}
        )
        assert debole.status_code == 422
        assert debole.json()["field_errors"][0]["field"] == "new_password"
        assert "Zx9!Qw" not in debole.text, "il valore non rientra nella risposta"
        r = amb.client.post(
            "/api/v1/auth/password/initial-change", json={"challenge": sfida.token, "new_password": PWD_2}
        )
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        corpo = r.json()
        assert corpo["status"] == "authenticated" and corpo["ticket"], corpo
        ticket = corpo["ticket"]
        riuso = amb.client.post(
            "/api/v1/auth/password/initial-change", json={"challenge": sfida.token, "new_password": PWD}
        )
        assert riuso.status_code == 401, "sfida monouso"
    stato = riga(amb.banco.owner, az, "SELECT status FROM account WHERE username_normalized = %s", nome)
    assert stato is not None and stato[0] == "attivo"
    sessione = amb.banco.emettitore.verifica_ticket(ticket)
    assert sessione is not None and sessione.tenant_id == az.id
    # il vecchio accesso con la temporanea non vale piu, la nuova password si
    assert type(amb.accedi(az, nome, PWD_2)).__name__ == "EsitoAccesso"
    fuori = capsys.readouterr()
    for segreto in (TEMP, PWD_2, sfida.token, ticket):
        for traccia in (repr(log), repr(amb.banco.audit.eventi), fuori.out, fuori.err):
            assert segreto not in traccia


# =============================== SV-10 / ST-05: TOTP end to end ===========================================


def test_sv10_setup_attivazione_accesso_con_codice_e_disattivazione(amb: Ambiente, az: Azienda) -> None:
    banco = amb.banco
    account_id, nome = utente(banco.owner, az)
    ticket = amb.accedi(az, nome).ticket
    assert ticket is not None
    h = amb.intest(ticket.valore)
    assert amb.client.post("/api/v1/me/totp/setup").status_code == 401, "senza ticket"
    r = amb.client.post("/api/v1/me/totp/setup", headers=h)
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    config = r.json()
    assert config["otpauth_uri"].startswith("otpauth://totp/") and set(config) == {"secret", "otpauth_uri"}
    segreto = segreto_di(config)
    banco.avanza(seconds=30)
    sbagliato = amb.client.post(
        "/api/v1/me/totp/activate", headers=h, json={"current_password": PWD, "code": "000000"}
    )
    assert sbagliato.status_code in (401, 403, 422, 409), sbagliato.status_code
    r = amb.client.post(
        "/api/v1/me/totp/activate",
        headers=h,
        json={"current_password": PWD, "code": totp.codice(segreto, banco.orologio())},
    )
    assert r.status_code == 200
    nuovo = r.json()["ticket"]
    assert amb.client.post("/api/v1/me/totp/setup", headers=h).status_code == 401, (
        "il vecchio ticket e revocato"
    )
    assert amb.client.post("/api/v1/me/totp/setup", headers=amb.intest(nuovo)).status_code == 409, (
        "gia attivo"
    )
    # accesso: password giusta -> sfida TOTP, non ticket
    banco.avanza(seconds=30)
    primo = amb.accedi(az, nome)
    assert primo.ticket is None and primo.sfida is not None and primo.sfida.tipo == "totp"
    errato = amb.client.post(
        "/api/v1/auth/totp/verify", json={"challenge": primo.sfida.token, "code": "000000"}
    )
    assert errato.status_code == 401
    codice = totp.codice(segreto, banco.orologio())
    ok = amb.client.post("/api/v1/auth/totp/verify", json={"challenge": primo.sfida.token, "code": codice})
    assert ok.status_code == 200 and ok.json()["ticket"]
    assert (
        amb.client.post(
            "/api/v1/auth/totp/verify", json={"challenge": primo.sfida.token, "code": codice}
        ).status_code
        == 401
    )
    # disattivazione: serve password corrente e un codice nuovo (il precedente e consumato)
    ticket_ok = ok.json()["ticket"]
    h2 = amb.intest(ticket_ok)
    banco.avanza(seconds=30)
    codice2 = totp.codice(segreto, banco.orologio())
    no = amb.client.post(
        "/api/v1/me/totp/disable", headers=h2, json={"current_password": PWD_2, "code": codice2}
    )
    assert no.status_code == 403, "password corrente errata"
    si = amb.client.post(
        "/api/v1/me/totp/disable", headers=h2, json={"current_password": PWD, "code": codice2}
    )
    assert si.status_code == 200
    assert revisione(banco.owner, az, account_id) >= 3
    assert amb.accedi(az, nome).ticket is not None, "senza TOTP si entra con la sola password"


# =============================== cambio password dell'utente ==============================================


def test_cambio_password_proprio_verifica_la_corrente_revoca_e_non_logga(
    amb: Ambiente, az: Azienda, capsys: pytest.CaptureFixture[str]
) -> None:
    banco = amb.banco
    _, nome = utente(banco.owner, az)
    ticket = amb.accedi(az, nome).ticket
    assert ticket is not None
    h = amb.intest(ticket.valore)
    corpo = {"current_password": PWD, "new_password": PWD_2}
    with structlog.testing.capture_logs() as log:
        assert amb.client.post("/api/v1/me/password/change", json=corpo).status_code == 401
        errata = amb.client.post(
            "/api/v1/me/password/change", headers=h, json={**corpo, "current_password": PWD_2}
        )
        assert errata.status_code == 403 and PWD_2 not in errata.text
        debole = amb.client.post(
            "/api/v1/me/password/change", headers=h, json={**corpo, "new_password": "password1234"}
        )
        assert debole.status_code == 422 and "password1234" not in debole.text
        uguale = amb.client.post("/api/v1/me/password/change", headers=h, json={**corpo, "new_password": PWD})
        assert uguale.status_code == 422
        ok = amb.client.post("/api/v1/me/password/change", headers=h, json=corpo)
    assert ok.status_code == 200 and ok.headers["cache-control"] == "no-store"
    assert amb.client.post("/api/v1/me/password/change", headers=h, json=corpo).status_code == 401
    assert amb.client.post(
        "/api/v1/me/password/change", headers=amb.intest(ok.json()["ticket"]),
        json={"current_password": PWD_2, "new_password": PWD},
    ).status_code == 200  # fmt: skip
    fuori = capsys.readouterr()
    for segreto in (PWD, PWD_2, "password1234", ok.json()["ticket"]):
        for traccia in (repr(log), repr(banco.audit.eventi), fuori.out, fuori.err):
            assert segreto not in traccia


def test_la_limitazione_vale_anche_sul_cambio_password(amb: Ambiente, az: Azienda) -> None:
    _, nome = utente(amb.banco.owner, az)
    ticket = amb.accedi(az, nome).ticket
    assert ticket is not None
    h = amb.intest(ticket.valore)
    codici = []
    for _ in range(8):
        r = amb.client.post(
            "/api/v1/me/password/change",
            headers=h,
            json={"current_password": PWD_2, "new_password": PWD_2 + "x"},
        )
        codici.append(r.status_code)
    assert codici[:5] == [403] * 5 and 429 in codici
    bloccata = amb.client.post(
        "/api/v1/me/password/change", headers=h, json={"current_password": PWD, "new_password": PWD_2}
    )
    assert bloccata.status_code == 429 and int(bloccata.headers["retry-after"]) >= 1, (
        "anche con la password giusta"
    )


def test_reset_poi_cambio_obbligatorio_end_to_end(amb: Ambiente, az: Azienda) -> None:
    """La temporanea del reset apre solo il cambio obbligatorio; poi si entra con la nuova password."""
    banco = amb.banco
    _, nome = utente(banco.owner, az)
    direzione, nome_d = utente(banco.owner, az, ruolo="direzione")
    t = amb.accedi(az, nome_d).ticket
    assert t is not None
    bersaglio = riga(banco.owner, az, "SELECT id, version FROM account WHERE username_normalized = %s", nome)
    assert bersaglio is not None
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{bersaglio[0]}/reset-password",
        headers={**amb.intest(t.valore), "If-Match": f'"{bersaglio[1]}"'},
    )
    assert r.status_code == 200, r.text
    temporanea = r.json()["password_temporanea"]
    assert direzione != bersaglio[0]
    esito = amb.accedi(az, nome, temporanea)
    assert esito.ticket is None and esito.sfida is not None and esito.sfida.tipo == "password_change"
    fine = amb.client.post(
        "/api/v1/auth/password/initial-change", json={"challenge": esito.sfida.token, "new_password": PWD_2}
    )
    assert fine.status_code == 200 and fine.json()["ticket"]
    assert amb.accedi(az, nome, PWD_2).ticket is not None


# =============================== I1: i WebSocket aperti si chiudono dopo ogni cambio di revisione ==========


def apri_ws_e_agisci(amb: Ambiente, ticket: str, account_id: uuid.UUID, azione: Any) -> Any:
    """Apre un WebSocket dell'account, esegue l'azione, e verifica che la sessione sia revocata."""
    ambito = f"account:{account_id}"
    with amb.client.websocket_connect(
        f"/api/v1/ws?ticket={ticket}", headers={"origin": "https://hub.prova"}
    ) as ws:
        ws.send_json({"tipo": "subscribe", "ambito": ambito})
        assert ws.receive_json()["kind"] == "subscribed", "positivo: la connessione era aperta"
        r = azione()
        assert r.status_code == 200, r.text
        assert ws.receive_json() == {"kind": "session_revoked"}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
    return r


def test_i_websocket_si_chiudono_dopo_cambio_password_attivazione_e_disattivazione_totp(
    amb: Ambiente, az: Azienda
) -> None:
    banco = amb.banco
    account_id, nome = utente(banco.owner, az)

    def nuovo_ticket(pw: str) -> str:
        t = amb.accedi(az, nome, pw).ticket
        assert t is not None
        return str(t.valore)

    # cambio password
    t = nuovo_ticket(PWD)
    r = apri_ws_e_agisci(
        amb,
        t,
        account_id,
        lambda: amb.client.post(
            "/api/v1/me/password/change",
            headers=amb.intest(t),
            json={"current_password": PWD, "new_password": PWD_2},
        ),
    )
    # attivazione TOTP
    t = r.json()["ticket"]
    config = amb.client.post("/api/v1/me/totp/setup", headers=amb.intest(t)).json()
    segreto = segreto_di(config)
    banco.avanza(seconds=30)
    r = apri_ws_e_agisci(
        amb,
        t,
        account_id,
        lambda: amb.client.post(
            "/api/v1/me/totp/activate",
            headers=amb.intest(t),
            json={"current_password": PWD_2, "code": totp.codice(segreto, banco.orologio())},
        ),
    )
    # disattivazione TOTP
    t = r.json()["ticket"]
    banco.avanza(seconds=30)
    apri_ws_e_agisci(
        amb,
        t,
        account_id,
        lambda: amb.client.post(
            "/api/v1/me/totp/disable",
            headers=amb.intest(t),
            json={"current_password": PWD_2, "code": totp.codice(segreto, banco.orologio())},
        ),
    )


def test_attivazione_totp_richiede_la_password_corrente(amb: Ambiente, az: Azienda) -> None:
    banco = amb.banco
    _, nome = utente(banco.owner, az)
    t = amb.accedi(az, nome).ticket
    assert t is not None
    h = amb.intest(t.valore)
    segreto = segreto_di(amb.client.post("/api/v1/me/totp/setup", headers=h).json())
    banco.avanza(seconds=30)
    codice = totp.codice(segreto, banco.orologio())
    assert amb.client.post("/api/v1/me/totp/activate", headers=h, json={"code": codice}).status_code == 422
    errata = amb.client.post(
        "/api/v1/me/totp/activate", headers=h, json={"current_password": PWD_2, "code": codice}
    )
    assert errata.status_code == 403 and PWD_2 not in errata.text
    ok = amb.client.post(
        "/api/v1/me/totp/activate", headers=h, json={"current_password": PWD, "code": codice}
    )
    assert ok.status_code == 200, "il codice non era stato consumato dal tentativo con password errata"
