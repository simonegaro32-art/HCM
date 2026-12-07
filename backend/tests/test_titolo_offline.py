"""Titolo offline: scadenza e revoca distinte (W-OFF-003; REQ-OFF-003, CA-OFF-003-01; TV-OFF-003).

`POST /me/sync/handshake` con sessioni vere, ticket HMAC, orologio finto del server e PostgreSQL con il ruolo
applicativo reale. Dati sintetici. Ogni prova negativa ha il suo controllo positivo.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine

from hcm_backend import account, identita, migrate, sessioni, titolo_offline
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import T0, Azienda, azienda_nuova, senza_correlazione
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, Banco, esegui, utente

pytestmark = pytest.mark.db
URL = "/api/v1/me/sync/handshake"
ORIGINE_WEB = "https://hub.prova"
WEB = {"X-HCM-Client": "web", "Origin": ORIGINE_WEB}
O, D, A = identita.OPERATORE, identita.DIREZIONE, identita.AMMINISTRATIVO  # noqa: E741
Q = titolo_offline.VALIDITA


class Amb:
    def __init__(self, banco: Banco, client: TestClient, web: TestClient) -> None:
        self.banco, self.client, self.web = banco, client, web

    def login(self, az: Azienda, nome: str) -> dict[str, Any]:
        r = self.client.post(
            "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": PWD}
        )
        assert r.status_code == 200, r.text
        corpo: dict[str, Any] = r.json()
        return corpo

    def accedi(self, az: Azienda, nome: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.login(az, nome)['ticket']}"}

    def hs(self, h: dict[str, str], istanza: uuid.UUID, titolo: Any = None) -> Any:
        corpo: dict[str, Any] = {"app_instance_id": str(istanza)}
        if titolo is not None:
            corpo["grant_id"] = str(titolo)
        return self.client.post(URL, headers=h, json=corpo)

    def sql(self, az: Azienda, sql: str, *args: Any) -> list[tuple[Any, ...]]:
        """Legge (SELECT) o scrive (altro) col migrator, nel contesto dell'azienda indicata."""
        with psycopg.connect(self.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            cursore = c.execute(sql, args)
            return cursore.fetchall() if sql.lstrip().upper().startswith("SELECT") else []

    def titoli(self, az: Azienda) -> dict[uuid.UUID, tuple[Any, ...]]:
        righe = self.sql(
            az,
            "SELECT id, scope_site_id, issued_at, expires_at, revocation_version, revoked_at, "
            "revoked_reason, device_id FROM offline_grant",
        )
        return {r[0]: r for r in righe}

    def eventi(self, az: Azienda, azione: str) -> list[tuple[Any, ...]]:
        return self.sql(
            az,
            "SELECT outcome, reason_code, target_ref, scope_site_id FROM security_audit_event "
            "WHERE action_code = %s ORDER BY occurred_at, id",
            azione,
        )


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


@pytest.fixture
def op(amb: Amb, az: Azienda) -> tuple[uuid.UUID, str]:
    return utente(amb.banco.owner, az, ruolo=O, sedi=[az.s1, az.s2])


def attivi(amb: Amb, az: Azienda) -> dict[uuid.UUID, tuple[Any, ...]]:
    return {k: v for k, v in amb.titoli(az).items() if v[5] is None}


# --- emissione ----------------------------------------------------------------------------------------


def test_emette_un_titolo_per_sede_con_scadenza_a_24_ore(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    account_id, nome = op
    h = amb.accedi(az, nome)
    r = amb.hs(h, uuid.uuid4())
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["presented_grant_status"] == "assente" and corpo["device_revoked"] is False
    assert corpo["server_time"].startswith("2030-01-07T08:00:00")
    assert {g["site_id"] for g in corpo["grants"]} == {str(az.s1), str(az.s2)}
    assert corpo["scope_revision"] == 1
    db = amb.titoli(az)
    assert {str(k) for k in db} == {g["id"] for g in corpo["grants"]}
    for riga in db.values():
        assert riga[2] == T0 and riga[3] == T0 + Q and riga[4] == 1 and riga[5] is None
    assert corpo["offline_grant_expires_at"].startswith("2030-01-08T08:00:00")
    # nessun campo d'azienda in uscita o in ingresso (DEC-31) e nessun segreto
    assert "tenant" not in str(corpo).lower() and "token" not in str(corpo).lower()
    assert account_id and [e[0] for e in amb.eventi(az, "offline.handshake")] == ["consentito"]
    assert len(amb.eventi(az, "offline.grant_issue")) == 2


def test_scadenza_limitata_dalla_sessione_assoluta(amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]) -> None:
    _, nome = op
    corpo = amb.login(az, nome)
    amb.banco.avanza(
        days=29, hours=23
    )  # il ticket e scaduto: si rinnova col refresh, la sessione vive ancora
    r = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]})
    assert r.status_code == 200, r.text
    h = {"Authorization": f"Bearer {r.json()['ticket']}"}
    scade = T0 + timedelta(days=30)
    esito = amb.hs(h, uuid.uuid4()).json()
    assert esito["grants"] and all(g["expires_at"].startswith("2030-02-06T08:00:00") for g in esito["grants"])
    assert all(riga[3] == scade for riga in amb.titoli(az).values())
    assert all(riga[3] - riga[2] <= Q for riga in amb.titoli(az).values())


def test_nuovi_titoli_sostituiscono_gli_attivi_dello_stesso_dispositivo_e_sede(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    _, nome = op
    h, app = amb.accedi(az, nome), uuid.uuid4()
    primo = amb.hs(h, app).json()
    amb.banco.avanza(minutes=5)
    h = amb.accedi(az, nome)
    secondo = amb.hs(h, app, primo["grants"][0]["id"]).json()
    assert secondo["presented_grant_status"] == "valido"
    vecchi, nuovi = {g["id"] for g in primo["grants"]}, {g["id"] for g in secondo["grants"]}
    assert vecchi.isdisjoint(nuovi) and len(nuovi) == 2
    db = amb.titoli(az)
    assert {str(k) for k, v in db.items() if v[5] is None} == nuovi
    assert {v[6] for k, v in db.items() if str(k) in vecchi} == {"superseded"}
    # un titolo sostituito, presentato, e revocato (mai valido)
    h = amb.accedi(az, nome)
    terzo = amb.hs(h, app, primo["grants"][0]["id"]).json()
    assert terzo["presented_grant_status"] == "revocato"
    assert len(attivi(amb, az)) == 2, "un solo titolo attivo per sede"


def test_un_altro_dispositivo_non_sostituisce_i_titoli(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    _, nome = op
    amb.hs(amb.accedi(az, nome), uuid.uuid4())
    amb.hs(amb.accedi(az, nome), uuid.uuid4())  # un'altra sessione: ogni sessione ha il suo dispositivo
    assert len(attivi(amb, az)) == 4
    assert len({v[7] for v in amb.titoli(az).values()}) == 2


def test_handshake_ripetuto_e_concorrente_lascia_un_titolo_attivo_per_sede(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str], app_dsn: str
) -> None:
    _, nome = op
    corpo = amb.login(az, nome)
    sessione = amb.banco.emettitore.verifica_ticket(corpo["ticket"])
    assert sessione is not None
    app = uuid.uuid4()

    async def scenario(engine: AsyncEngine) -> None:
        servizio = titolo_offline.ServizioTitoloOffline(engine, amb.banco.audit, amb.banco.orologio)
        dati = titolo_offline.RichiestaHandshake(app_instance_id=app)
        await asyncio.gather(*(servizio.handshake(sessione, dati) for _ in range(5)))

    esegui(app_dsn, scenario)
    assert len(attivi(amb, az)) == 2
    assert len(amb.titoli(az)) == 10
    assert len(amb.sql(az, "SELECT id FROM device")) == 1


# --- CA-OFF-003-01: scaduto non riattivato ------------------------------------------------------------


def test_titolo_scaduto_non_e_riattivato_dal_reconnect(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    _, nome = op
    app = uuid.uuid4()
    h = amb.accedi(az, nome)
    primo = amb.hs(h, app).json()
    vecchio = primo["grants"][0]["id"]
    prima = amb.titoli(az)[uuid.UUID(vecchio)]
    amb.banco.avanza(hours=25)  # l'orologio e quello del SERVER
    h = amb.accedi(az, nome)  # il reconnect: accesso nuovo e handshake
    r = amb.hs(h, app, vecchio).json()
    assert r["presented_grant_status"] == "scaduto"
    assert vecchio not in {g["id"] for g in r["grants"]}, "un titolo nuovo con un altro id"
    assert len(r["grants"]) == 2
    dopo = amb.titoli(az)[uuid.UUID(vecchio)]
    assert dopo == prima, "il titolo scaduto resta invariato: ne' esteso, ne' revocato, ne' toccato"
    assert dopo[3] == T0 + Q and dopo[5] is None
    # presentato di nuovo, e ancora scaduto
    h = amb.accedi(az, nome)
    assert amb.hs(h, app, vecchio).json()["presented_grant_status"] == "scaduto"
    assert amb.titoli(az)[uuid.UUID(vecchio)] == prima


@pytest.mark.parametrize(
    ("trascorso", "atteso"),
    [
        (Q - timedelta(seconds=1), "valido"),
        (Q, "scaduto"),
        (Q + timedelta(seconds=1), "scaduto"),
    ],
)
def test_il_titolo_scade_alla_scadenza_esatta_dell_orologio_del_server(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str], trascorso: timedelta, atteso: str
) -> None:
    _, nome = op
    app = uuid.uuid4()
    titolo = amb.hs(amb.accedi(az, nome), app).json()["grants"][0]["id"]
    amb.banco.avanza(seconds=trascorso.total_seconds())
    assert amb.hs(amb.accedi(az, nome), app, titolo).json()["presented_grant_status"] == atteso


# --- CA-OFF-003-01: non scaduto ma revocato non accettato ---------------------------------------------


def presenta_dopo(
    amb: Amb, az: Azienda, nome: str, evento: Any, attesa: str
) -> tuple[dict[str, Any], uuid.UUID]:
    """Titolo emesso, un evento di revoca, poi nuovo accesso e handshake col titolo (non scaduto): la revoca
    si registra sulla riga con il motivo vero."""
    app = uuid.uuid4()
    titolo = amb.hs(amb.accedi(az, nome), app).json()["grants"][0]["id"]
    evento(app, titolo)
    amb.banco.avanza(minutes=1)
    esito = amb.hs(amb.accedi(az, nome), app, titolo).json()
    assert esito["presented_grant_status"] == "revocato", esito
    riga = amb.titoli(az)[uuid.UUID(titolo)]
    assert riga[5] is not None and riga[6] == attesa, riga
    assert titolo not in {g["id"] for g in esito["grants"]}
    return esito, uuid.UUID(titolo)


def test_revisione_aumentata_revoca_il_titolo(amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]) -> None:
    account_id, nome = op

    def sospendi_e_riattiva(app: uuid.UUID, titolo: str) -> None:
        amb.sql(az, "UPDATE account SET auth_revision = auth_revision + 1 WHERE id = %s", account_id)

    esito, _ = presenta_dopo(amb, az, nome, sospendi_e_riattiva, "account")
    assert esito["scope_revision"] == 2 and len(esito["grants"]) == 2  # titoli nuovi con la revisione nuova
    assert {v[4] for v in attivi(amb, az).values()} == {2}


def test_sede_tolta_dall_ambito_revoca_il_titolo_di_quella_sede(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    account_id, nome = op
    app = uuid.uuid4()
    emessi = {g["site_id"]: g["id"] for g in amb.hs(amb.accedi(az, nome), app).json()["grants"]}
    amb.sql(
        az,
        "UPDATE account_site_scope SET revoked_at = %s, revoked_by = account_id "
        "WHERE account_id = %s AND site_id = %s",
        T0,
        account_id,
        az.s2,
    )
    amb.banco.avanza(minutes=1)
    h = amb.accedi(az, nome)
    r_s2 = amb.hs(h, app, emessi[str(az.s2)]).json()
    assert r_s2["presented_grant_status"] == "revocato"
    assert amb.titoli(az)[uuid.UUID(emessi[str(az.s2)])][6] == "scope"
    assert {g["site_id"] for g in r_s2["grants"]} == {str(az.s1)}, "nuovi titoli solo per le sedi nell'ambito"
    # il titolo dell'altra sede (positivo) e valido finche non e sostituito
    amb.banco.avanza(minutes=1)
    assert (
        amb.hs(amb.accedi(az, nome), app, emessi[str(az.s1)]).json()["presented_grant_status"] == "revocato"
    )
    assert amb.titoli(az)[uuid.UUID(emessi[str(az.s1)])][6] == "superseded"


def test_sessione_revocata_revoca_il_titolo(amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]) -> None:
    _, nome = op

    def esci(app: uuid.UUID, titolo: str) -> None:
        # la sessione che ha emesso il titolo e l'ultima: la revoca il logout
        sid = amb.sql(az, "SELECT session_id FROM offline_grant WHERE id = %s", uuid.UUID(titolo))[0][0]
        amb.sql(az, "UPDATE session SET revoked_at = %s, revoked_reason = 'logout' WHERE id = %s", T0, sid)

    presenta_dopo(amb, az, nome, esci, "session")


def test_dispositivo_revocato_revoca_i_titoli_e_non_ne_emette_di_nuovi(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str], app_dsn: str
) -> None:
    _, nome = op
    app = uuid.uuid4()
    corpo = amb.login(az, nome)
    h = {"Authorization": f"Bearer {corpo['ticket']}"}
    titolo = amb.hs(h, app).json()["grants"][0]["id"]
    did = amb.sql(az, "SELECT id FROM device")[0][0]
    corpo2 = amb.login(az, nome)  # un'altra sessione dello stesso account (non legata): revoca e poi usa
    altra = {"Authorization": f"Bearer {corpo2['ticket']}"}
    assert amb.sql(az, "SELECT count(*) FROM session WHERE device_id = %s", did) == [(1,)]
    sessione = amb.banco.emettitore.verifica_ticket(corpo2["ticket"])
    assert sessione is not None

    async def revoca(engine: AsyncEngine) -> tuple[bool, bool]:
        s = titolo_offline.ServizioTitoloOffline(engine, amb.banco.audit, amb.banco.orologio)
        return await s.revoca_dispositivo(sessione, did), await s.revoca_dispositivo(sessione, did)

    assert esegui(app_dsn, revoca) == (True, False), "idempotente"
    assert {v[6] for v in amb.titoli(az).values()} == {"device"}
    prima = len(amb.titoli(az))
    # la sessione legata al dispositivo e revocata con esso: la stessa sessione non puo piu nulla (401)
    assert amb.hs(h, app, titolo).status_code == 401
    assert amb.sql(az, "SELECT revoked_at, revoked_reason FROM session WHERE device_id = %s", did) == [
        (T0, "user_revoke")
    ]
    # una sessione nuova con la stessa installazione: titolo revocato, nessun titolo nuovo
    r = amb.hs(altra, app, titolo).json()
    assert r["presented_grant_status"] == "revocato" and r["device_revoked"] is True
    assert r["grants"] == [] and r["offline_grant_expires_at"] is None
    assert len(amb.titoli(az)) == prima, "nessun titolo nuovo per un dispositivo revocato"
    # un altro dispositivo dello stesso account (sessione nuova) non e toccato (positivo)
    assert len(amb.hs(amb.accedi(az, nome), uuid.uuid4()).json()["grants"]) == 2


def test_revoca_del_dispositivo_non_si_aggira_con_un_altra_installazione_sulla_stessa_sessione(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    _, nome = op
    app, nuova = uuid.uuid4(), uuid.uuid4()
    h = amb.accedi(az, nome)
    assert amb.hs(h, app).status_code == 200
    # positivo: la stessa installazione sulla stessa sessione continua a funzionare
    assert amb.hs(h, app).status_code == 200
    amb.sql(az, "UPDATE device SET revoked_at = %s, revoked_reason = 'user'", T0)  # revoca senza sessioni
    prima = amb.titoli(az)
    r = amb.hs(h, nuova)
    assert r.status_code == 403
    assert amb.titoli(az) == prima, "nessun titolo per la nuova installazione"
    assert len(amb.sql(az, "SELECT id FROM device")) == 1, "il rifiuto non lascia un dispositivo"
    assert [e[1] for e in amb.eventi(az, "offline.handshake") if e[0] == "negato"] == ["dispositivo_diverso"]
    # il 403 e uniforme rispetto agli altri 403
    _, altro = utente(amb.banco.owner, az, ruolo=D, sedi=[az.s1])
    per_ruolo = amb.hs(amb.accedi(az, altro), uuid.uuid4())
    assert per_ruolo.status_code == 403
    assert senza_correlazione(per_ruolo.json()) == senza_correlazione(r.json())


def test_il_legame_sessione_dispositivo_non_cambia(amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]) -> None:
    _, nome = op
    h = amb.accedi(az, nome)
    amb.hs(h, uuid.uuid4())
    legame = amb.sql(az, "SELECT id, device_id FROM session WHERE device_id IS NOT NULL")
    assert len(legame) == 1
    altro = uuid.uuid4()
    with pytest.raises(psycopg.errors.CheckViolation):
        amb.sql(az, "UPDATE session SET device_id = %s WHERE id = %s", altro, legame[0][0])


def test_la_revoca_prevale_sulla_scadenza_ma_la_riga_scaduta_non_si_tocca(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    _, nome = op
    app = uuid.uuid4()
    titolo = amb.hs(amb.accedi(az, nome), app).json()["grants"][0]["id"]
    amb.sql(az, "UPDATE device SET revoked_at = %s, revoked_reason = 'admin'", T0)
    amb.sql(az, "UPDATE session SET revoked_at = %s, revoked_reason = 'logout'", T0)
    prima = amb.titoli(az)
    amb.banco.avanza(hours=30)
    audit_prima = len(amb.eventi(az, "offline.grant_revoke"))
    # scaduto E con una revoca reale (dispositivo): lo stato e revocato, ma la riga non cambia
    esito = amb.hs(amb.accedi(az, nome), app, titolo).json()
    assert esito["presented_grant_status"] == "revocato" and esito["device_revoked"] is True
    assert amb.titoli(az) == prima, "un titolo scaduto non si modifica"
    assert len(amb.eventi(az, "offline.grant_revoke")) == audit_prima, "nessun audit di revoca"


def test_revoca_gia_registrata_prevale_sulla_scadenza(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    _, nome = op
    app = uuid.uuid4()
    titolo = amb.hs(amb.accedi(az, nome), app).json()["grants"][0]["id"]
    amb.sql(
        az,
        "UPDATE offline_grant SET revoked_at = %s, revoked_reason = 'scope' WHERE id = %s",
        T0,
        uuid.UUID(titolo),
    )
    prima = amb.titoli(az)[uuid.UUID(titolo)]
    amb.banco.avanza(hours=30)
    assert amb.hs(amb.accedi(az, nome), app, titolo).json()["presented_grant_status"] == "revocato"
    assert amb.titoli(az)[uuid.UUID(titolo)] == prima


def test_titolo_limitato_dalla_sessione_assoluta_presentato_dopo_e_scaduto_non_revocato(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    """La scadenza naturale della sessione non e una revoca: il titolo e solo scaduto e la riga non cambia."""
    _, nome = op
    app = uuid.uuid4()
    corpo = amb.login(az, nome)
    amb.banco.avanza(days=29, hours=23)
    r = amb.client.post("/api/v1/auth/refresh", json={"refresh_token": corpo["refresh_token"]})
    h = {"Authorization": f"Bearer {r.json()['ticket']}"}
    titolo = amb.hs(h, app).json()["grants"][0]["id"]
    prima = amb.titoli(az)
    assert prima[uuid.UUID(titolo)][3] == T0 + timedelta(days=30), "limitato dalla sessione"
    amb.banco.avanza(hours=2)  # la sessione e scaduta in assoluto, il titolo con essa
    esito = amb.hs(amb.accedi(az, nome), app, titolo).json()  # un nuovo login: nuova sessione
    assert esito["presented_grant_status"] == "scaduto"
    dopo = amb.titoli(az)
    assert dopo[uuid.UUID(titolo)] == prima[uuid.UUID(titolo)], "riga identica"
    assert dopo[uuid.UUID(titolo)][5] is None
    assert amb.eventi(az, "offline.grant_revoke") == []


def test_revoca_dispositivo_di_un_altro_account_e_404(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str], app_dsn: str
) -> None:
    _, nome = op
    _, nome2 = utente(amb.banco.owner, az, ruolo=O, sedi=[az.s1])
    amb.hs(amb.accedi(az, nome), uuid.uuid4())
    did = amb.sql(az, "SELECT id FROM device")[0][0]
    corpo2 = amb.login(az, nome2)
    sessione2 = amb.banco.emettitore.verifica_ticket(corpo2["ticket"])
    assert sessione2 is not None

    async def revoca(engine: AsyncEngine) -> None:
        s = titolo_offline.ServizioTitoloOffline(engine, amb.banco.audit, amb.banco.orologio)
        with pytest.raises(account.NonTrovato):
            await s.revoca_dispositivo(sessione2, did)
        with pytest.raises(ValueError):
            await s.revoca_dispositivo(sessione2, did, "testo libero")

    esegui(app_dsn, revoca)
    assert amb.sql(az, "SELECT revoked_at FROM device") == [(None,)]
    assert {v[5] for v in amb.titoli(az).values()} == {None}


# --- valutazione pura: tutti i motivi, nell'ordine ----------------------------------------------------


def letto(**kw: Any) -> titolo_offline.TitoloLetto:
    base: dict[str, Any] = {
        "id": uuid.uuid4(), "site_id": uuid.uuid4(), "expires_at": T0 + Q, "revocation_version": 1,
        "revoked_at": None, "revoked_reason": None, "session_revoked_at": None,
        "account_status": "attivo", "account_revision": 1,
        "tenant_status": "attivo", "device_revoked_at": None, "site_in_scope": True,
    }  # fmt: skip
    return titolo_offline.TitoloLetto(**(base | kw))


@pytest.mark.parametrize(
    ("difetto", "motivo"),
    [
        ({"revoked_at": T0, "revoked_reason": "superseded"}, "superseded"),
        ({"tenant_status": "sospeso"}, "tenant"),
        ({"session_revoked_at": T0}, "session"),
        ({"account_status": "sospeso"}, "account"),
        ({"account_status": "disattivato"}, "account"),
        ({"account_revision": 2}, "account"),
        ({"device_revoked_at": T0}, "device"),
        ({"site_in_scope": False}, "scope"),
    ],
)
def test_valuta_ogni_causa_di_revoca_prevale_sulla_scadenza(difetto: dict[str, Any], motivo: str) -> None:
    ora = T0 + timedelta(hours=1)
    assert titolo_offline.valuta(letto(**difetto), ora) == ("revocato", motivo)
    scaduto = difetto | {"expires_at": T0 + timedelta(minutes=30)}
    assert titolo_offline.valuta(letto(**scaduto), ora) == ("revocato", motivo), "revocato prevale su scaduto"


def test_valuta_valido_scaduto_e_scadenza_inclusiva() -> None:
    assert titolo_offline.valuta(letto(), T0) == ("valido", None)
    assert titolo_offline.valuta(letto(), T0 + Q - timedelta(microseconds=1)) == ("valido", None)
    assert titolo_offline.valuta(letto(), T0 + Q) == ("scaduto", None)
    assert titolo_offline.valuta(letto(), T0 + Q + timedelta(days=9)) == ("scaduto", None)


# --- negativi: ruoli, client, altro account, altra azienda, corpo -------------------------------------


def test_solo_operatore_android(amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]) -> None:
    _, nome = op
    assert amb.hs(amb.accedi(az, nome), uuid.uuid4()).status_code == 200  # positivo
    for ruolo in (D, A):
        _, n = utente(amb.banco.owner, az, ruolo=ruolo, sedi=[az.s1])
        r = amb.hs(amb.accedi(az, n), uuid.uuid4())
        assert r.status_code == 403
    # client web (cookie): 403 anche per un O, nessun dispositivo e nessun titolo
    _, nome_web = utente(amb.banco.owner, az, ruolo=O, sedi=[az.s1])
    r = amb.web.post(
        "/api/v1/auth/login",
        headers=WEB,
        json={"company_code": az.id.hex, "username": nome_web, "password": PWD},
    )
    assert r.status_code == 200
    ticket = amb.web.cookies.get(sessioni.COOKIE_ACCESSO)
    assert ticket
    web = amb.hs({"Authorization": f"Bearer {ticket}"}, uuid.uuid4())
    assert web.status_code == 403
    assert len(amb.sql(az, "SELECT id FROM device")) == 1 and len(amb.titoli(az)) == 2
    motivi = {e[1] for e in amb.eventi(az, "offline.handshake") if e[0] == "negato"}
    assert motivi == {"ruolo_non_consentito", "client_non_consentito"}
    # i 403 di ruolo e di client sono indistinguibili fra loro (salvo l'identificativo di correlazione)
    _, altro = utente(amb.banco.owner, az, ruolo=D, sedi=[az.s1])
    per_ruolo = amb.hs(amb.accedi(az, altro), uuid.uuid4())
    assert senza_correlazione(per_ruolo.json()) == senza_correlazione(web.json())


def test_senza_ticket_o_con_ticket_non_valido_401(amb: Amb) -> None:
    assert amb.client.post(URL, json={"app_instance_id": str(uuid.uuid4())}).status_code == 401
    r = amb.client.post(
        URL, headers={"Authorization": "Bearer x.y.z"}, json={"app_instance_id": str(uuid.uuid4())}
    )
    assert r.status_code == 401


def test_titolo_di_altro_account_dispositivo_o_azienda_e_404_uniforme(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    _, nome = op
    _, altro_nome = utente(amb.banco.owner, az, ruolo=O, sedi=[az.s1])
    altra = azienda_nuova(amb.banco.owner)
    _, nome_b = utente(amb.banco.owner, altra, ruolo=O, sedi=[altra.s1])
    h, app = amb.accedi(az, nome), uuid.uuid4()
    mio = amb.hs(h, app).json()["grants"][0]["id"]
    amb.hs(amb.accedi(az, altro_nome), uuid.uuid4())
    suo = next(
        k for k, v in amb.titoli(az).items() if str(k) != mio and v[7] != amb.titoli(az)[uuid.UUID(mio)][7]
    )
    titoli_b = amb.hs(amb.accedi(altra, nome_b), uuid.uuid4()).json()["grants"][0]["id"]
    prima = (amb.titoli(az), amb.titoli(altra), amb.sql(az, "SELECT id FROM device"))
    inesistente = str(uuid.uuid4())
    risposte = [
        amb.hs(h, app, mio),  # positivo (il proprio, stesso dispositivo)
        amb.hs(h, app, suo),  # altro account (e altro dispositivo)
        amb.hs(amb.accedi(az, nome), uuid.uuid4(), mio),  # altro dispositivo dello stesso account
        amb.hs(h, app, titoli_b),  # altra azienda
        amb.hs(h, app, inesistente),
    ]
    assert risposte[0].status_code == 200
    assert [r.status_code for r in risposte[1:]] == [404, 404, 404, 404]
    assert len({r.json()["detail"] if "detail" in r.json() else r.json()["title"] for r in risposte[1:]}) == 1
    # nessun effetto: ne' titoli, ne' dispositivi nuovi, ne' dati dell'altra azienda toccati
    dopo_az = amb.titoli(az)
    assert {k: v for k, v in dopo_az.items() if k in prima[0]}.keys() == prima[0].keys()
    assert amb.titoli(altra) == prima[1]
    assert len(amb.sql(az, "SELECT id FROM device")) == len(prima[2]), "il 404 non lascia un dispositivo"
    negati = [e for e in amb.eventi(az, "offline.handshake") if e[0] == "negato"]
    assert {e[1] for e in negati} == {"titolo_non_disponibile"}
    assert len(negati) == 4


@pytest.mark.parametrize(
    "corpo",
    [
        {},
        {"app_instance_id": "non-un-uuid"},
        {"app_instance_id": str(uuid.uuid4()), "grant_id": "x"},
        {"app_instance_id": str(uuid.uuid4()), "tenant_id": str(uuid.uuid4())},
        {"app_instance_id": str(uuid.uuid4()), "company_code": "abc"},
        {"app_instance_id": str(uuid.uuid4()), "extra": 1},
    ],
)
def test_il_corpo_non_ammette_campi_estranei_ne_azienda(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str], corpo: dict[str, Any]
) -> None:
    _, nome = op
    h = amb.accedi(az, nome)
    assert amb.client.post(URL, headers=h, json=corpo).status_code == 422
    assert amb.titoli(az) == {}
    assert amb.hs(h, uuid.uuid4()).status_code == 200  # positivo


def test_l_azienda_viene_solo_dall_identita(amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]) -> None:
    """L'intestazione o la query con un'altra azienda non cambiano nulla: i titoli nascono nella propria."""
    _, nome = op
    altra = azienda_nuova(amb.banco.owner)
    h = amb.accedi(az, nome)
    r = amb.client.post(
        URL + f"?tenant_id={altra.id}&company_code={altra.id.hex}",
        headers=h | {"X-Tenant-Id": str(altra.id)},
        json={"app_instance_id": str(uuid.uuid4())},
    )
    assert r.status_code == 200
    assert len(amb.titoli(az)) == 2 and amb.titoli(altra) == {}


def test_l_audit_non_contiene_l_identificativo_dell_installazione(
    amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]
) -> None:
    _, nome = op
    app = uuid.uuid4()
    h = amb.accedi(az, nome)
    titolo = amb.hs(h, app).json()["grants"][0]["id"]
    amb.hs(h, app, titolo)
    righe = amb.sql(az, "SELECT t::text FROM security_audit_event t WHERE action_code LIKE 'offline.%%'")
    assert righe, "l'audit c'e"
    assert all(str(app) not in r[0] and app.hex not in r[0] for r in righe)
    assert all(str(app) not in str(e.__dict__) for e in amb.banco.audit.eventi)
    assert {e[1] for e in amb.eventi(az, "offline.handshake")} == {"titolo_assente", "titolo_valido"}


def test_revoca_rilevata_e_registrata_nell_audit(amb: Amb, az: Azienda, op: tuple[uuid.UUID, str]) -> None:
    _, nome = op

    def revoca(app: uuid.UUID, titolo: str) -> None:
        amb.sql(az, "UPDATE device SET revoked_at = %s, revoked_reason = 'user'", T0)

    _, gid = presenta_dopo(amb, az, nome, revoca, "device")
    eventi = amb.eventi(az, "offline.grant_revoke")
    assert [(e[0], e[1], e[2]) for e in eventi] == [("consentito", "device", gid)]
