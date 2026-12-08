"""Attivazione delle aziende dal gestore piattaforma (W-CFG-001; REQ-CFG-001, CA-CFG-001-01, TV-CFG-001).

Ruoli reali (applicativo e piattaforma), ticket HMAC veri, orologio finto. Copre: accesso del GP (TOTP
obbligatorio, 401 uniforme, limiti, rinnovo, uscita), provisioning atomico (due aziende via API, login della
prima Direzione e cambio password obbligatorio), 409 uniforme, rollback completo su guasto, assenza di
password e username in log e audit, rigenerazione della credenziale (DEC-59) e separazione dei titoli
(il ticket del GP non vale sulle rotte d'azienda ne sul WebSocket, e viceversa). Dati sintetici.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
import structlog
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from hcm_backend import migrate, piattaforma
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Orologio, senza_correlazione
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, PWD_2
from tests.piattaforma_ambiente import (
    PWD_GP,
    PWD_GP_ERRATA,
    Ambiente,
    Gp,
    allinea_scadenza_temporanea,
    come,
    nuovo_gp,
    svuota_piattaforma_di_prova,
)

pytestmark = pytest.mark.db
SEGNAPOSTO = uuid.UUID("00000000-0000-0000-0000-00000000fa11")


@pytest.fixture(scope="module")
def amb(owner_dsn: str, app_dsn: str, platform_dsn: str) -> Iterator[Ambiente]:
    from tests.account_ambiente import svuota_rettifiche_di_prova

    migrate.run(owner_dsn, "upgrade", "head")
    orologio = Orologio()
    app = create_app(
        Settings(
            database_url=app_dsn,
            database_url_piattaforma=platform_dsn,
            environment="test",
            ticket_chiave=CHIAVE_TICKET,
            totp_chiave=CHIAVE_TOTP,
            origini_ws=("https://hub.prova",),
        ),
        orologio=orologio,
    )
    with TestClient(app) as client:
        yield Ambiente(owner_dsn, client, orologio)
    svuota_piattaforma_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _finestra_nuova(amb: Ambiente) -> None:
    """Ogni prova parte oltre le finestre dei limiti di tentativi (tutte arrivano dalla stessa origine)."""
    amb.avanza(hours=3)


@pytest.fixture
def gp(amb: Ambiente) -> Gp:
    return nuovo_gp(amb.owner)


def codice_azienda() -> str:
    return f"az-{uuid.uuid4().hex[:10]}"


def conta(owner: str, sql: str, *args: Any) -> int:
    with come(owner) as c:
        riga = c.execute(sql, args).fetchone()
    assert riga is not None
    return int(riga[0])


def conta_azienda(owner: str, tenant: uuid.UUID, tabella: str) -> int:
    with come(owner, tenant) as c:
        riga = c.execute(f"SELECT count(*) FROM {tabella}").fetchone()  # noqa: S608
    assert riga is not None
    return int(riga[0])


# =============================== accesso del gestore ===============================


def test_accesso_in_due_passi_con_totp_obbligatorio(amb: Ambiente, gp: Gp) -> None:
    sfida = amb.login(gp)
    assert sfida.status_code == 200
    assert sfida.json()["status"] == "totp_required"
    assert set(sfida.json()) == {
        "status",
        "challenge",
        "challenge_expires_at",
    }  # nessun ticket al primo passo
    r = amb.client.post(
        "/api/v1/platform/auth/totp/verify",
        json={"challenge": sfida.json()["challenge"], "code": amb.codice(gp)},
    )
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["ticket"].startswith("gp1.") and corpo["refresh_token"]
    assert r.headers["cache-control"] == "no-store"
    # il ticket vale sulle rotte di piattaforma
    assert amb.client.get("/api/v1/platform/tenants", headers=amb.intest(corpo["ticket"])).status_code == 200


def test_rifiuti_di_accesso_sono_tutti_lo_stesso_401(amb: Ambiente, gp: Gp) -> None:
    sfida = amb.login(gp).json()["challenge"]
    casi = [
        amb.login(gp, PWD_GP_ERRATA),
        amb.client.post("/api/v1/platform/auth/login", json={"username": "non.esiste", "password": PWD_GP}),
        amb.client.post("/api/v1/platform/auth/login", json={"username": "!!", "password": PWD_GP}),
        amb.client.post("/api/v1/platform/auth/totp/verify", json={"challenge": sfida, "code": "000000"}),
        amb.client.post("/api/v1/platform/auth/totp/verify", json={"challenge": "gs1.x.y", "code": "123456"}),
        amb.client.post("/api/v1/platform/auth/refresh", json={"refresh_token": "x.y"}),
    ]
    corpi = set()
    for r in casi:
        assert r.status_code == 401, r.text
        corpi.add(json.dumps(senza_correlazione(r.json()), sort_keys=True))
    assert len(corpi) == 1, "stessa risposta per ogni motivo di rifiuto"
    assert PWD_GP not in "".join(corpi) and gp.username not in "".join(corpi)


def test_un_gp_senza_totp_non_entra(amb: Ambiente, owner_dsn: str) -> None:
    g = nuovo_gp(owner_dsn)
    with come(owner_dsn) as c:
        c.execute("DELETE FROM platform_totp WHERE identity_id = %s", (g.id,))
    assert amb.login(g).status_code == 401  # il secondo fattore e obbligatorio


def test_un_codice_totp_non_si_riusa(amb: Ambiente, gp: Gp) -> None:
    from hcm_backend import totp

    sfida = amb.login(gp).json()["challenge"]
    amb.avanza(seconds=61)
    codice = totp.codice(gp.segreto, amb.orologio())
    body = {"challenge": sfida, "code": codice}
    assert amb.client.post("/api/v1/platform/auth/totp/verify", json=body).status_code == 200
    # stessa sfida, stesso codice (stesso passo di 30 s): riuso rifiutato
    assert amb.client.post("/api/v1/platform/auth/totp/verify", json=body).status_code == 401


def test_i_tentativi_falliti_sono_limitati_con_retry_after(amb: Ambiente, gp: Gp) -> None:
    visti = [amb.login(gp, PWD_GP_ERRATA).status_code for _ in range(8)]
    assert visti[:5] == [401] * 5
    assert 429 in visti
    r = amb.login(gp, PWD_GP_ERRATA)
    assert r.status_code == 429 and int(r.headers["retry-after"]) >= 1
    # anche la password giusta e bloccata finche dura l'attesa (nessun contatore cambia)
    assert amb.login(gp).status_code == 429
    amb.avanza(hours=2)
    assert amb.login(gp).status_code == 200  # positivo: l'attesa scade


def test_rinnovo_ruota_il_refresh_e_il_riuso_revoca_la_sessione(amb: Ambiente, gp: Gp) -> None:
    s1 = amb.sessione(gp)
    r = amb.client.post("/api/v1/platform/auth/refresh", json={"refresh_token": s1["refresh_token"]})
    assert r.status_code == 200
    s2 = r.json()
    assert s2["refresh_token"] != s1["refresh_token"]
    assert amb.client.get("/api/v1/platform/tenants", headers=amb.intest(s2["ticket"])).status_code == 200
    # il vecchio refresh e stato ruotato: riusarlo e un furto presunto, la sessione si revoca
    assert (
        amb.client.post(
            "/api/v1/platform/auth/refresh", json={"refresh_token": s1["refresh_token"]}
        ).status_code
        == 401
    )
    assert amb.client.get("/api/v1/platform/tenants", headers=amb.intest(s2["ticket"])).status_code == 401
    assert (
        amb.client.post(
            "/api/v1/platform/auth/refresh", json={"refresh_token": s2["refresh_token"]}
        ).status_code
        == 401
    )


def test_uscita_revoca_la_sessione_e_il_ticket_scaduto_non_vale(amb: Ambiente, gp: Gp) -> None:
    s = amb.sessione(gp)
    h = amb.intest(s["ticket"])
    assert amb.client.post("/api/v1/platform/auth/logout", headers=h).status_code == 204
    assert amb.client.get("/api/v1/platform/tenants", headers=h).status_code == 401
    s2 = amb.sessione(gp)
    amb.avanza(minutes=16)  # oltre i 15 minuti del ticket
    assert amb.client.get("/api/v1/platform/tenants", headers=amb.intest(s2["ticket"])).status_code == 401


def test_senza_ticket_o_con_ticket_alterato_401(amb: Ambiente, gp: Gp) -> None:
    s = amb.sessione(gp)
    for h in ({}, {"Authorization": "Bearer"}, {"Authorization": "Bearer x"}, amb.intest(s["ticket"] + "x")):
        assert amb.client.get("/api/v1/platform/tenants", headers=h).status_code == 401
    assert amb.client.get("/api/v1/platform/tenants", headers=amb.intest(s["ticket"])).status_code == 200


def test_identita_disattivata_o_revisione_cambiata_invalida_i_titoli(
    amb: Ambiente, gp: Gp, owner_dsn: str
) -> None:
    s = amb.sessione(gp)
    with come(owner_dsn) as c:
        c.execute("UPDATE platform_identity SET status = 'disattivato' WHERE id = %s", (gp.id,))
    assert amb.client.get("/api/v1/platform/tenants", headers=amb.intest(s["ticket"])).status_code == 401
    assert amb.login(gp).status_code == 401
    with come(owner_dsn) as c:
        c.execute("UPDATE platform_identity SET status = 'attivo' WHERE id = %s", (gp.id,))
    s = amb.sessione(gp)
    with come(owner_dsn) as c:
        c.execute("UPDATE platform_identity SET auth_revision = auth_revision + 1 WHERE id = %s", (gp.id,))
    assert amb.client.get("/api/v1/platform/tenants", headers=amb.intest(s["ticket"])).status_code == 401


# =============================== TV-CFG-001: due aziende via API ===============================


def test_tv_cfg_001_due_aziende_prima_direzione_e_cambio_password(
    amb: Ambiente, gp: Gp, owner_dsn: str
) -> None:
    s = amb.sessione(gp)
    codici = (codice_azienda(), codice_azienda())
    create = []
    for codice in codici:
        r = amb.attiva(s["ticket"], codice)
        assert r.status_code == 201, r.text
        assert r.headers["cache-control"] == "no-store"
        create.append(r.json())
    a, b = create
    assert a["id"] != b["id"]
    for az, codice in zip(create, codici, strict=True):
        assert az["code"] == codice and az["status"] == "attivo"
        d = az["first_director"]
        assert len(d["temporary_password"]) == 8  # DEC-53
        assert az["first_site"]["code"] == "S1" and az["first_site"]["timezone"] == "Europe/Rome"
    # login della prima Direzione con il codice azienda e la password temporanea
    for az, codice in zip(create, codici, strict=True):
        d = az["first_director"]
        r = amb.client.post(
            "/api/v1/auth/login",
            json={"company_code": codice, "username": d["username"], "password": d["temporary_password"]},
        )
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "password_change_required"  # cambio obbligatorio
        assert r.json().get("ticket") is None  # nessun accesso prima del cambio
        # la password temporanea e monouso: dopo il cambio non vale piu
        c = amb.client.post(
            "/api/v1/auth/password/initial-change",
            json={"challenge": r.json()["challenge"], "new_password": PWD if az is a else PWD_2},
        )
        assert c.status_code == 200, c.text
        assert c.json()["status"] == "authenticated"
        h = amb.intest(c.json()["ticket"])
        me = amb.client.get("/api/v1/me", headers=h)
        assert me.status_code == 200
        profilo = me.json()
        assert profilo["role"] == "direzione" and profilo["tenant_id"] == az["id"]
        assert [x["id"] for x in profilo["sites"]] == [az["first_site"]["id"]]  # D4: ambito della prima sede
        sedi = amb.client.get(f"/api/v1/tenants/{az['id']}/sites", headers=h)
        assert sedi.status_code == 200 and len(sedi.json()["items"]) == 1
        altro = b if az is a else a
        # isolamento: la Direzione di un'azienda non vede nulla dell'altra
        assert amb.client.get(f"/api/v1/tenants/{altro['id']}/sites", headers=h).status_code == 404
        riprova = amb.client.post(
            "/api/v1/auth/login",
            json={"company_code": codice, "username": d["username"], "password": d["temporary_password"]},
        )
        assert riprova.status_code == 401
    # stato nel database: attesa -> attivo, ambito, evento di attivazione, nessun attore esterno
    for az in create:
        t = uuid.UUID(az["id"])
        with come(owner_dsn, t) as c:
            acc = c.execute("SELECT role_code, status, created_by FROM account").fetchall()
            assert acc == [("direzione", "attivo", None)]
            ev = c.execute(
                "SELECT from_status, to_status, reason_code, actor_account_id = account_id "
                "FROM account_status_event WHERE reason_code = 'attivazione_piattaforma'"
            ).fetchall()
            assert ev == [(None, "in_attesa", "attivazione_piattaforma", True)]
            ps = c.execute(
                "SELECT actor_kind, actor_ref, action_code, outcome, target_type FROM security_audit_event "
                "WHERE actor_kind = 'piattaforma'"
            ).fetchall()
            assert ps == [("piattaforma", None, "platform.tenant_provisioned", "consentito", "tenant")]
    assert conta(owner_dsn, "SELECT count(*) FROM tenant WHERE code = ANY(%s)", list(codici)) == 2


def test_elenco_aziende_solo_metadati_minimi_senza_segnaposto(amb: Ambiente, gp: Gp) -> None:
    s = amb.sessione(gp)
    codice = codice_azienda()
    creata = amb.attiva(s["ticket"], codice).json()
    r = amb.client.get("/api/v1/platform/tenants", headers=amb.intest(s["ticket"]))
    assert r.status_code == 200
    voci = r.json()["items"]
    assert all(set(v) == {"id", "code", "name", "status", "created_at", "version"} for v in voci)
    assert str(SEGNAPOSTO) not in {v["id"] for v in voci}
    assert "_segnaposto" not in {v["code"] for v in voci}
    mia = next(v for v in voci if v["id"] == creata["id"])
    assert mia["created_at"] == creata["created_at"]


# =============================== conflitti, validazione, rollback ===============================


def test_codice_duplicato_409_uniforme_e_nulla_di_scritto(amb: Ambiente, gp: Gp, owner_dsn: str) -> None:
    s = amb.sessione(gp)
    codice = codice_azienda()
    assert amb.attiva(s["ticket"], codice).status_code == 201
    prima = conta(owner_dsn, "SELECT count(*) FROM tenant")
    # stesso codice, e lo stesso a meno delle maiuscole: stesso 409 byte per byte (a parte la correlazione)
    d1 = amb.attiva(s["ticket"], codice, first_director={"username": "altro.utente", "display_name": "Altro"})
    d2 = amb.attiva(s["ticket"], codice.upper())
    assert d1.status_code == d2.status_code == 409
    assert senza_correlazione(d1.json()) == senza_correlazione(d2.json())
    assert codice not in d1.text and "altro.utente" not in d1.text
    assert conta(owner_dsn, "SELECT count(*) FROM tenant") == prima
    assert (
        conta(owner_dsn, "SELECT count(*) FROM platform_audit_event WHERE reason_code = 'codice_duplicato'")
        >= 2
    )


@pytest.mark.parametrize(
    "extra",
    [
        {"code": "_segnaposto"},
        {"code": "Con Spazi"},
        {"code": ""},
        {"first_site": {"code": "S1", "name": "Sede", "timezone": "Marte/Olympus"}},
        {"first_site": {"code": "", "name": "Sede", "timezone": "Europe/Rome"}},
        {"first_director": {"username": "Ab", "display_name": "x"}},
        {"first_director": {"username": "ok.utente", "display_name": ""}},
        {"tenant_id": str(uuid.uuid4())},
        {"id": str(uuid.uuid4())},
    ],
)
def test_richieste_non_valide_422_senza_effetti(
    amb: Ambiente, gp: Gp, owner_dsn: str, extra: dict[str, Any]
) -> None:
    s = amb.sessione(gp)
    prima = conta(owner_dsn, "SELECT count(*) FROM tenant")
    r = amb.attiva(s["ticket"], codice_azienda(), **extra)
    assert r.status_code == 422, r.text
    assert "field_errors" in r.json()
    assert conta(owner_dsn, "SELECT count(*) FROM tenant") == prima


@pytest.mark.parametrize(
    "istruzione",
    [
        "_SEDE_INSERISCI",
        "_ACCOUNT_INSERISCI",
        "_AMBITO_INSERISCI",
        "_STATO_INSERISCI",
        "_SICUREZZA_INSERISCI",
    ],
)
def test_guasto_a_meta_provisioning_non_scrive_nulla(
    amb: Ambiente, gp: Gp, owner_dsn: str, monkeypatch: pytest.MonkeyPatch, istruzione: str
) -> None:
    from sqlalchemy import text

    s = amb.sessione(gp)
    codice = codice_azienda()
    # positivo: senza guasto l'attivazione riesce
    assert amb.attiva(s["ticket"], codice_azienda()).status_code == 201
    prima = {
        "tenant": conta(owner_dsn, "SELECT count(*) FROM tenant"),
        "audit_gp": conta(
            owner_dsn, "SELECT count(*) FROM platform_audit_event WHERE outcome = 'consentito'"
        ),
    }
    monkeypatch.setattr(
        piattaforma, istruzione, text("SELECT colonna_che_non_esiste FROM tabella_che_non_esiste")
    )
    r = amb.attiva(s["ticket"], codice)
    assert r.status_code == 500
    assert r.json()["code"] == "errore_interno" and "tabella" not in r.text  # nessun dettaglio del guasto
    monkeypatch.undo()
    assert conta(owner_dsn, "SELECT count(*) FROM tenant") == prima["tenant"]
    assert conta(owner_dsn, "SELECT count(*) FROM tenant WHERE code = %s", codice) == 0
    # nessun evento di successo; il rifiuto e registrato (best effort) senza dati
    assert (
        conta(owner_dsn, "SELECT count(*) FROM platform_audit_event WHERE outcome = 'consentito'")
        == prima["audit_gp"]
    )
    # il codice e di nuovo libero
    assert amb.attiva(s["ticket"], codice).status_code == 201


def test_nessuna_password_ne_username_in_log_audit_ed_errori(
    amb: Ambiente, gp: Gp, owner_dsn: str, caplog: pytest.LogCaptureFixture
) -> None:
    s = amb.sessione(gp)
    codice = codice_azienda()
    with structlog.testing.capture_logs() as log, caplog.at_level("DEBUG"):
        r = amb.attiva(s["ticket"], codice)
        assert r.status_code == 201
        d = r.json()["first_director"]
        rigenerata = amb.client.post(
            f"/api/v1/platform/tenants/{r.json()['id']}/initial-credentials", headers=amb.intest(s["ticket"])
        )
        assert rigenerata.status_code == 200
        errore = amb.attiva(s["ticket"], codice)  # 409
        assert errore.status_code == 409
    segreti = [
        d["temporary_password"],
        rigenerata.json()["temporary_password"],
        d["username"],
        PWD_GP,
        s["ticket"],
        s["refresh_token"],
    ]
    testo_log = json.dumps(log, default=str) + caplog.text
    testo_errore = errore.text
    with come(owner_dsn) as c:
        audit_gp = json.dumps(
            c.execute("SELECT row_to_json(e) FROM platform_audit_event e").fetchall(), default=str
        )
    with come(owner_dsn, uuid.UUID(r.json()["id"])) as c:
        audit_az = json.dumps(
            [
                c.execute("SELECT row_to_json(e) FROM security_audit_event e").fetchall(),
                c.execute("SELECT row_to_json(e) FROM account_status_event e").fetchall(),
            ],
            default=str,
        )
    for segreto in segreti:
        for dove in (testo_log, testo_errore, audit_gp, audit_az):
            assert segreto not in dove
    assert d["temporary_password"] != rigenerata.json()["temporary_password"]


def test_ogni_azione_del_gp_e_nel_registro_di_piattaforma(amb: Ambiente, gp: Gp, owner_dsn: str) -> None:
    s = amb.sessione(gp)
    r = amb.attiva(s["ticket"], codice_azienda())
    amb.client.get("/api/v1/platform/tenants", headers=amb.intest(s["ticket"]))
    amb.client.post(
        f"/api/v1/platform/tenants/{r.json()['id']}/initial-credentials", headers=amb.intest(s["ticket"])
    )
    amb.client.post("/api/v1/platform/auth/logout", headers=amb.intest(s["ticket"]))
    with come(owner_dsn) as c:
        azioni = {
            x[0]
            for x in c.execute(
                "SELECT action_code FROM platform_audit_event WHERE actor_ref = %s AND outcome = 'consentito'",  # noqa: E501
                (gp.id,),
            ).fetchall()
        }
    assert {
        "platform.totp_verify",
        "platform.tenant_provision",
        "platform.tenant_list",
        "platform.credential_regenerate",
        "platform.logout",
    } <= azioni


# =============================== D5: rigenerazione della credenziale ===============================


def test_rigenera_solo_finche_la_direzione_e_in_attesa_e_mai_entrata(
    amb: Ambiente, gp: Gp, owner_dsn: str
) -> None:
    s = amb.sessione(gp)
    h = amb.intest(s["ticket"])
    codice = codice_azienda()
    az = amb.attiva(s["ticket"], codice).json()
    d = az["first_director"]
    r = amb.client.post(f"/api/v1/platform/tenants/{az['id']}/initial-credentials", headers=h)
    assert r.status_code == 200 and set(r.json()) == {"temporary_password", "temp_expires_at"}
    nuova = r.json()["temporary_password"]
    assert len(nuova) == 8 and nuova != d["temporary_password"]
    allinea_scadenza_temporanea(owner_dsn, uuid.UUID(az["id"]), amb.orologio)  # orologio finto, vedi helper
    corpo = {"company_code": codice, "username": d["username"]}
    # la vecchia password non vale piu, la nuova si
    assert (
        amb.client.post("/api/v1/auth/login", json={**corpo, "password": d["temporary_password"]}).status_code
        == 401
    )
    login = amb.client.post("/api/v1/auth/login", json={**corpo, "password": nuova})
    assert login.status_code == 200 and login.json()["status"] == "password_change_required"
    with come(owner_dsn, uuid.UUID(az["id"])) as c:
        assert c.execute(
            "SELECT reason_code, actor_account_id = account_id FROM account_status_event "
            "WHERE reason_code = 'credenziale_rigenerata'"
        ).fetchall() == [("credenziale_rigenerata", True)]
        assert c.execute(
            "SELECT actor_kind, actor_ref, action_code FROM security_audit_event "
            "WHERE action_code = 'platform.credential_regenerated'"
        ).fetchall() == [("piattaforma", None, "platform.credential_regenerated")]
    # ancora in attesa (la sfida non e un accesso): si puo rigenerare di nuovo
    assert (
        amb.client.post(f"/api/v1/platform/tenants/{az['id']}/initial-credentials", headers=h).status_code
        == 200
    )
    # dopo il primo accesso (cambio password) la Direzione e attiva: mai piu
    nuova = amb.client.post(f"/api/v1/platform/tenants/{az['id']}/initial-credentials", headers=h).json()
    allinea_scadenza_temporanea(owner_dsn, uuid.UUID(az["id"]), amb.orologio)
    login = amb.client.post(
        "/api/v1/auth/login", json={**corpo, "password": nuova["temporary_password"]}
    ).json()
    amb.client.post(
        "/api/v1/auth/password/initial-change", json={"challenge": login["challenge"], "new_password": PWD}
    )
    r = amb.client.post(f"/api/v1/platform/tenants/{az['id']}/initial-credentials", headers=h)
    assert r.status_code == 409
    inesistente = amb.client.post(f"/api/v1/platform/tenants/{uuid.uuid4()}/initial-credentials", headers=h)
    assert inesistente.status_code == 409
    assert senza_correlazione(r.json()) == senza_correlazione(inesistente.json())  # uniforme
    assert (
        amb.client.post("/api/v1/platform/tenants/non-un-uuid/initial-credentials", headers=h).status_code
        == 422
    )
    assert (
        conta(owner_dsn, "SELECT count(*) FROM platform_audit_event WHERE reason_code = 'non_rigenerabile'")
        >= 2
    )


def test_la_rigenerazione_invalida_la_sfida_aperta_con_la_vecchia_temporanea(
    amb: Ambiente, gp: Gp, owner_dsn: str
) -> None:
    """Rilievo 1: la vecchia temporanea non deve completare il primo accesso dopo la rigenerazione."""
    s = amb.sessione(gp)
    h = amb.intest(s["ticket"])
    codice = codice_azienda()
    az = amb.attiva(s["ticket"], codice).json()
    d = az["first_director"]
    corpo = {"company_code": codice, "username": d["username"]}
    vecchia = amb.client.post("/api/v1/auth/login", json={**corpo, "password": d["temporary_password"]})
    assert vecchia.status_code == 200 and vecchia.json()["status"] == "password_change_required"
    with come(owner_dsn, uuid.UUID(az["id"])) as c:
        prima = c.execute("SELECT auth_revision, version FROM account").fetchone()
    nuova = amb.client.post(f"/api/v1/platform/tenants/{az['id']}/initial-credentials", headers=h)
    assert nuova.status_code == 200
    # scadenza calcolata dal database (72 ore dall'istante del database), non dal chiamante
    scade = datetime.fromisoformat(nuova.json()["temp_expires_at"])
    assert abs((scade - datetime.now(UTC) - timedelta(hours=72)).total_seconds()) < 120
    allinea_scadenza_temporanea(owner_dsn, uuid.UUID(az["id"]), amb.orologio)  # orologio finto, vedi helper
    # la sfida emessa con la vecchia temporanea non vale piu
    respinta = amb.client.post(
        "/api/v1/auth/password/initial-change",
        json={"challenge": vecchia.json()["challenge"], "new_password": PWD},
    )
    assert respinta.status_code == 401
    with come(owner_dsn, uuid.UUID(az["id"])) as c:
        dopo = c.execute("SELECT status, auth_revision, version FROM account").fetchone()
        assert dopo is not None and prima is not None
        assert dopo[0] == "in_attesa" and dopo[1] == prima[0] + 1 and dopo[2] == prima[1] + 1
        assert c.execute("SELECT count(*) FROM auth_challenge WHERE consumed_at IS NULL").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM session").fetchone() == (0,)  # nessun accesso avvenuto
    # positivo: la nuova temporanea apre la sua sfida e completa il primo accesso
    login = amb.client.post(
        "/api/v1/auth/login", json={**corpo, "password": nuova.json()["temporary_password"]}
    )
    assert login.status_code == 200 and login.json()["status"] == "password_change_required"
    ok = amb.client.post(
        "/api/v1/auth/password/initial-change",
        json={"challenge": login.json()["challenge"], "new_password": PWD},
    )
    assert ok.status_code == 200, ok.text


# =============================== separazione dei titoli ===============================


def rotte_d_azienda(app: Any, tenant: uuid.UUID) -> list[tuple[str, str, dict[str, Any]]]:
    """Ogni rotta (metodo, percorso, query obbligatoria) fuori da quelle pubbliche di accesso, di
    piattaforma e di salute. La query obbligatoria ha un valore valido: nessun 422 precede l'identita."""
    rotte = []
    for percorso, voci in app.openapi()["paths"].items():
        # pubbliche per costruzione: salute, accesso, link firmati degli allegati e il link di verifica email
        # (basta il token ricevuto per email, nessun ticket)
        if (
            percorso.startswith(("/health", "/api/v1/auth/", "/api/v1/platform/"))
            or "/allegati/" in percorso
            or percorso == "/api/v1/me/email/verification/complete"
        ):
            continue
        for metodo in voci:
            if metodo in ("get", "post", "put", "patch", "delete"):
                riempito = re.sub(r"\{tenant_id\}", str(tenant), percorso)
                riempito = re.sub(r"\{[a-z_]+\}", str(uuid.uuid4()), riempito)
                query = {
                    p["name"]: 0 if p["schema"].get("type") == "integer" else "x"
                    for p in voci[metodo].get("parameters", [])
                    if p["in"] == "query" and p.get("required")
                }
                rotte.append((metodo, riempito, query))
    return rotte


def test_il_ticket_del_gp_non_vale_su_nessuna_rotta_d_azienda_ne_su_ws_e_viceversa(
    amb: Ambiente, gp: Gp, owner_dsn: str
) -> None:
    s = amb.sessione(gp)
    az = amb.attiva(s["ticket"], codice_azienda()).json()
    tenant = uuid.UUID(az["id"])
    d = az["first_director"]
    login = amb.client.post(
        "/api/v1/auth/login",
        json={"company_code": az["code"], "username": d["username"], "password": d["temporary_password"]},
    ).json()
    ticket_az = amb.client.post(
        "/api/v1/auth/password/initial-change", json={"challenge": login["challenge"], "new_password": PWD}
    ).json()["ticket"]
    # positivo: il ticket d'azienda vale sulle rotte d'azienda
    assert amb.client.get("/api/v1/me", headers=amb.intest(ticket_az)).status_code == 200

    rotte = rotte_d_azienda(amb.client.app, tenant)
    assert len(rotte) > 30, "l'elenco delle rotte non e vuoto"
    prima = (
        conta(owner_dsn, "SELECT count(*) FROM platform_audit_event"),
        conta_azienda(owner_dsn, tenant, "security_audit_event"),
        conta_azienda(owner_dsn, tenant, "account"),
        conta_azienda(owner_dsn, tenant, "session"),
    )
    for metodo, percorso, query in rotte:
        r = amb.client.request(
            metodo,
            percorso,
            headers=amb.intest(s["ticket"]),
            params=query,
            json={} if metodo != "get" else None,
        )
        assert r.status_code == 401, (metodo, percorso, r.status_code)
        corpo = r.json()
        assert corpo["code"] == "non_autenticato"
    dopo = (
        conta(owner_dsn, "SELECT count(*) FROM platform_audit_event"),
        conta_azienda(owner_dsn, tenant, "security_audit_event"),
        conta_azienda(owner_dsn, tenant, "account"),
        conta_azienda(owner_dsn, tenant, "session"),
    )
    assert dopo == prima, "nessun effetto: ne audit ne dati"
    with (
        pytest.raises(WebSocketDisconnect),
        amb.client.websocket_connect("/api/v1/ws", headers=amb.intest(s["ticket"])),
    ):
        pass
    # viceversa: il ticket d'azienda non vale sulle rotte di piattaforma
    h = amb.intest(ticket_az)
    ammessi: tuple[tuple[str, str, dict[str, Any] | None], ...] = (
        ("get", "/api/v1/platform/tenants", None),
        ("post", "/api/v1/platform/tenants", {}),
        ("post", f"/api/v1/platform/tenants/{az['id']}/initial-credentials", None),
        ("post", "/api/v1/platform/auth/logout", None),
    )
    for metodo, percorso, corpo_richiesta in ammessi:
        r = amb.client.request(metodo, percorso, headers=h, json=corpo_richiesta)
        assert r.status_code == 401, (metodo, percorso, r.status_code)
    assert conta(owner_dsn, "SELECT count(*) FROM tenant WHERE id = %s", tenant) == 1
    assert conta(owner_dsn, "SELECT count(*) FROM platform_audit_event") == dopo[0]
    # il ticket del GP non e nemmeno un ticket d'azienda per il verificatore
    from hcm_backend.ticket import TicketHMAC

    assert TicketHMAC(CHIAVE_TICKET, orologio=amb.orologio).verifica_ticket(s["ticket"]) is None
    assert piattaforma.TitoliPiattaforma(CHIAVE_TICKET, (), amb.orologio).verifica_ticket(ticket_az) is None


def test_senza_configurazione_le_rotte_di_piattaforma_rispondono_503(amb: Ambiente, app_dsn: str) -> None:
    app = create_app(
        Settings(
            database_url=app_dsn, environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP
        )
    )
    with TestClient(app) as client:
        assert (
            client.post("/api/v1/platform/auth/login", json={"username": "x", "password": "y"}).status_code
            == 503
        )
        assert client.get("/api/v1/platform/tenants").status_code == 503


def test_connessioni_del_gp_non_toccano_i_dati_d_azienda(amb: Ambiente, platform_dsn: str, gp: Gp) -> None:
    """Il ruolo del GP e quello reale: nemmeno il suo processo legge account o credenziali (PER-003)."""
    s = amb.sessione(gp)
    az = amb.attiva(s["ticket"], codice_azienda()).json()
    with psycopg.connect(platform_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (az["id"],))
        for tabella in ("account", "credential", "session", "security_audit_event", "site"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(f"SELECT count(*) FROM {tabella}")  # noqa: S608
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (az["id"],))
