"""Revoca alla riconnessione: parte server (W-OFF-002; REQ-OFF-002, CA-OFF-002-01; TV-OFF-002, SY-05/06/07).

Il telefono fa un handshake, poi "va offline": fra due handshake avviene una revoca. Alla riconnessione il
server deve rifiutare l'handshake (401/403) o dichiarare `revocato` il titolo presentato, non emettere
nessun titolo nuovo e rifiutare refresh e GET /me dove la sessione e caduta. I dati del server restano
intatti: nessuna riga persa o riscritta (salvo la sola revoca registrata), audit senza identificativo
dell'installazione ne token. API vere, ticket HMAC, orologio finto, PostgreSQL con il ruolo applicativo reale.
Dati sintetici. Ogni prova negativa ha il suo controllo positivo.

Residuo: la rotta di disattivazione dell'azienda e di M04; qui lo stato si imposta col migrator.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncEngine

from hcm_backend import identita, migrate, titolo_offline
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import T0, Azienda, azienda_nuova, senza_correlazione
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, PWD_2, Banco, esegui, utente

pytestmark = pytest.mark.db
HANDSHAKE = "/api/v1/me/sync/handshake"
O, D = identita.OPERATORE, identita.DIREZIONE  # noqa: E741
CHIAVE_PERMESSO = "operativo.paziente.anagrafica"
UA_ANDROID = "HCM-Android/1.0 (Linux; Android 14; Pixel 8) okhttp/4.12"

# Colonne che una revoca puo legittimamente cambiare: tutto il resto della riga deve restare identico.
ESCLUSE = {
    "offline_grant": ["revoked_at", "revoked_reason"],
    "device": ["revoked_at", "revoked_reason", "last_seen_at"],
    "session": [
        "revoked_at", "revoked_reason", "revoked_by", "last_activity_at", "refresh_digest",
        "refresh_generation", "previous_refresh_digest", "rotated_at", "auth_revision", "device_id",
    ],
    "account": ["status", "version", "auth_revision", "updated_at"],
    "security_audit_event": [],
    "operational_history_event": [],
}  # fmt: skip
INTATTE = ("security_audit_event", "operational_history_event")  # append-only: righe vecchie identiche


class Amb:
    def __init__(self, banco: Banco, client: TestClient) -> None:
        self.banco, self.client = banco, client

    def login(self, az: Azienda, nome: str, password: str = PWD) -> dict[str, Any]:
        r = self.client.post(
            "/api/v1/auth/login",
            headers={"User-Agent": UA_ANDROID},
            json={"company_code": az.id.hex, "username": nome, "password": password},
        )
        assert r.status_code == 200, r.text
        corpo: dict[str, Any] = r.json()
        return corpo

    @staticmethod
    def bearer(corpo: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": f"Bearer {corpo['ticket']}"}

    def hs(
        self, corpo: dict[str, Any] | dict[str, str], istanza: uuid.UUID, titolo: str | None = None
    ) -> Any:
        intestazioni = corpo if "Authorization" in corpo else self.bearer(corpo)
        dati: dict[str, Any] = {"app_instance_id": str(istanza)}
        if titolo is not None:
            dati["grant_id"] = titolo
        return self.client.post(HANDSHAKE, headers=intestazioni, json=dati)

    def sql(self, az: Azienda, sql: str, *args: Any) -> list[tuple[Any, ...]]:
        """Legge (SELECT) o scrive (altro) col migrator, nel contesto dell'azienda indicata."""
        with psycopg.connect(self.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            cursore = c.execute(sql, args)
            return cursore.fetchall() if sql.lstrip().upper().startswith("SELECT") else []

    def stato(self, az: Azienda) -> dict[str, dict[uuid.UUID, str]]:
        """Istantanea: per ogni tabella, id -> riga (JSON) senza le colonne che una revoca puo cambiare."""
        foto: dict[str, dict[uuid.UUID, str]] = {}
        for tabella, escluse in ESCLUSE.items():
            righe = self.sql(
                az,
                f"SELECT id, (to_jsonb(t) - %s::text[])::text FROM {tabella} t",  # noqa: S608
                escluse,
            )
            foto[tabella] = {r[0]: r[1] for r in righe}
        return foto

    def revoche(self, az: Azienda) -> dict[uuid.UUID, tuple[Any, ...]]:
        righe = self.sql(az, "SELECT id, revoked_at, revoked_reason FROM offline_grant")
        return {r[0]: r for r in righe}

    def eventi(self, az: Azienda, azione: str) -> list[tuple[Any, ...]]:
        return self.sql(
            az,
            "SELECT outcome, reason_code, target_ref FROM security_audit_event "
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
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.banco.owner)


@dataclass
class Telefono:
    """Un operatore con il telefono: ha fatto login e un handshake, poi e andato offline."""

    amb: Amb
    az: Azienda
    account_id: uuid.UUID
    nome: str
    app: uuid.UUID
    sessione: dict[str, Any]
    titoli: dict[str, str]  # sede -> titolo emesso

    @property
    def titolo(self) -> str:
        return self.titoli[str(self.az.s2)]

    def riconnetti(self, **durata: float) -> Any:
        self.amb.banco.avanza(**(durata or {"minutes": 1}))  # il ticket (15 minuti) vale ancora
        return self.amb.hs(self.sessione, self.app, self.titolo)

    def vivo(self) -> bool:
        return bool(
            self.amb.client.get("/api/v1/me", headers=self.amb.bearer(self.sessione)).status_code == 200
        )

    def refresh(self) -> int:
        r = self.amb.client.post(
            "/api/v1/auth/refresh", json={"refresh_token": self.sessione["refresh_token"]}
        )
        return int(r.status_code)


@pytest.fixture
def tel(amb: Amb, az: Azienda) -> Telefono:
    account_id, nome = utente(amb.banco.owner, az, ruolo=O, sedi=[az.s1, az.s2])
    # storico operativo sintetico (scritto dal migrator): non deve mai perdere righe
    for sede in (az.s1, az.s2):
        amb.sql(
            az,
            "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, "
            "event_type, before_after_minimal, actor_account_id, correlation_id) "
            "VALUES (%s, %s, 'visita', %s, 'visita.spostata', %s::jsonb, %s, %s)",
            az.id, sede, uuid.uuid4(), json.dumps({"before": {"slot": "s1"}, "after": {"slot": "s2"}}),
            account_id, uuid.uuid4().hex,
        )  # fmt: skip
    sessione, app = amb.login(az, nome), uuid.uuid4()
    r = amb.hs(sessione, app)
    assert r.status_code == 200, r.text
    titoli = {g["site_id"]: g["id"] for g in r.json()["grants"]}
    assert set(titoli) == {str(az.s1), str(az.s2)}
    return Telefono(amb, az, account_id, nome, app, sessione, titoli)


def direzione(amb: Amb, az: Azienda) -> tuple[uuid.UUID, dict[str, str]]:
    d_id, d_nome = utente(amb.banco.owner, az, ruolo=D, sedi=[az.s1, az.s2])
    return d_id, amb.bearer(amb.login(az, d_nome, PWD))


def versione(amb: Amb, az: Azienda, account_id: uuid.UUID) -> dict[str, str]:
    v = amb.sql(az, "SELECT version FROM account WHERE id = %s", account_id)[0][0]
    return {"If-Match": f'"{v}"'}


def esito_revocato(r: Any) -> bool:
    return bool(r.status_code == 200 and r.json()["presented_grant_status"] == "revocato")


def verifica_integrita(
    amb: Amb, az: Azienda, prima: dict[str, dict[uuid.UUID, str]], revoche_prima: dict[uuid.UUID, Any]
) -> None:
    """Nessun DELETE ne riga riscritta; nessun titolo nuovo; revoca solo da NULL e con motivo fisso."""
    dopo = amb.stato(az)
    for tabella, righe in prima.items():
        assert righe.keys() <= dopo[tabella].keys(), f"{tabella}: riga persa"
        assert {k: dopo[tabella][k] for k in righe} == righe, f"{tabella}: riga riscritta"
    assert dopo["offline_grant"].keys() == prima["offline_grant"].keys(), "nessun titolo nuovo"
    assert dopo["device"].keys() == prima["device"].keys(), "nessun dispositivo nuovo"
    assert dopo["operational_history_event"] == prima["operational_history_event"]
    assert len(dopo["security_audit_event"]) >= len(prima["security_audit_event"])
    for gid, (_, revocato_il, motivo) in amb.revoche(az).items():
        vecchio = revoche_prima[gid]
        if vecchio[1] is not None:
            assert (revocato_il, motivo) == (vecchio[1], vecchio[2]), "una revoca non si riscrive"
        elif revocato_il is not None:
            assert motivo in titolo_offline.MOTIVI_REVOCA, "la revoca registrata ha un motivo fisso"


def verifica_audit_pulito(amb: Amb, az: Azienda, tel: Telefono) -> None:
    """Mai l'identificativo dell'installazione ne token (ticket, refresh) nell'audit."""
    segreti = [str(tel.app), tel.app.hex, tel.sessione["ticket"], tel.sessione["refresh_token"]]
    righe = amb.sql(az, "SELECT t::text FROM security_audit_event t")
    assert righe
    for segreto in segreti:
        assert all(segreto not in r[0] for r in righe)
        assert all(segreto not in str(e.__dict__) for e in amb.banco.audit.eventi)


def nuovo_accesso(tel: Telefono, password: str = PWD) -> Any:
    """Il telefono riconnesso rifa il login (se ancora possibile)."""
    r = tel.amb.client.post(
        "/api/v1/auth/login",
        headers={"User-Agent": UA_ANDROID},
        json={"company_code": tel.az.id.hex, "username": tel.nome, "password": password},
    )
    return r


# --- (1) sessione revocata dall'amministratore --------------------------------------------------------


def test_sessione_revocata_dall_amministratore_alla_riconnessione(
    amb: Amb, az: Azienda, tel: Telefono
) -> None:
    _, h_dir = direzione(amb, az)
    assert tel.vivo(), "positivo: prima della revoca la sessione e viva"
    r = amb.client.delete(
        f"/api/v1/tenants/{az.id}/accounts/{tel.account_id}/sessions/{tel.sessione['session_id']}",
        headers=h_dir,
    )
    assert r.status_code == 204
    prima = amb.stato(az)  # la revoca amministrativa e l'evento: la foto e quella dopo di essa
    revoche = amb.revoche(az)
    assert tel.riconnetti().status_code == 401
    assert not tel.vivo() and tel.refresh() == 401
    verifica_integrita(amb, az, prima, revoche)
    assert all(v[1] is None for v in amb.revoche(az).values()), "il rifiuto non tocca i titoli"
    verifica_audit_pulito(amb, az, tel)
    # nuovo accesso dello stesso telefono: il titolo di prima e revocato (sessione), nessun titolo nuovo
    # per quel titolo e uno nuovo per ogni sede (positivo: l'account e valido)
    nuova = amb.login(az, tel.nome)
    esito = amb.hs(nuova, tel.app, tel.titolo)
    assert esito_revocato(esito) and tel.titolo not in {g["id"] for g in esito.json()["grants"]}
    assert amb.revoche(az)[uuid.UUID(tel.titolo)][2] == "session"
    verifica_audit_pulito(amb, az, tel)


# --- (2) account sospeso ------------------------------------------------------------------------------


def test_account_sospeso_alla_riconnessione(amb: Amb, az: Azienda, tel: Telefono) -> None:
    _, h_dir = direzione(amb, az)
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{tel.account_id}/suspend",
        headers={**h_dir, **versione(amb, az, tel.account_id)},
        json={"reason_code": "prova"},
    )
    assert r.status_code == 200, r.text
    prima, revoche = amb.stato(az), amb.revoche(az)
    assert tel.riconnetti().status_code == 401
    assert not tel.vivo() and tel.refresh() == 401
    assert nuovo_accesso(tel).status_code == 401, "l'account sospeso non rientra"
    verifica_integrita(amb, az, prima, revoche)
    assert all(v[1] is None for v in amb.revoche(az).values())
    verifica_audit_pulito(amb, az, tel)
    # positivo: riattivato, la sessione di prima NON torna valida, un accesso nuovo si
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{tel.account_id}/reactivate",
        headers={**h_dir, **versione(amb, az, tel.account_id)},
    )
    assert r.status_code == 200, r.text
    assert tel.riconnetti().status_code == 401 and tel.refresh() == 401
    esito = amb.hs(amb.login(az, tel.nome), tel.app, tel.titolo)
    assert esito_revocato(esito) and len(esito.json()["grants"]) == 2


# --- (3) riduzione dei permessi e cambio password (DEC-36: auth_revision) -----------------------------


def test_riduzione_dei_permessi_alla_riconnessione(amb: Amb, az: Azienda, tel: Telefono) -> None:
    _, h_dir = direzione(amb, az)
    r = amb.client.put(
        f"/api/v1/tenants/{az.id}/accounts/{tel.account_id}/permission-exceptions",
        headers={**h_dir, **versione(amb, az, tel.account_id)},
        json={"exceptions": [{"permission_key": CHIAVE_PERMESSO, "site_id": None, "effect": "deny"}]},
    )
    assert r.status_code == 200, r.text
    prima, revoche = amb.stato(az), amb.revoche(az)  # dopo l'evento: la foto e quella da proteggere
    rev = amb.sql(az, "SELECT auth_revision FROM account WHERE id = %s", tel.account_id)[0][0]
    assert rev == 2, "la riduzione dei permessi aumenta auth_revision"
    assert tel.riconnetti().status_code == 401, "il ticket con la revisione vecchia non vale piu"
    assert not tel.vivo() and tel.refresh() == 401
    verifica_integrita(amb, az, prima, revoche)
    verifica_audit_pulito(amb, az, tel)
    # un accesso nuovo: il titolo vecchio e revocato (sessione e revisione), i nuovi portano la revisione 2
    esito = amb.hs(amb.login(az, tel.nome), tel.app, tel.titolo)
    assert esito_revocato(esito) and len(esito.json()["grants"]) == 2
    assert esito.json()["scope_revision"] == 2
    assert tel.titolo not in {g["id"] for g in esito.json()["grants"]}


def test_cambio_password_alla_riconnessione(amb: Amb, az: Azienda, tel: Telefono) -> None:
    # un secondo dispositivo dello stesso account cambia la password: la sessione del telefono cessa
    altro = amb.login(az, tel.nome)
    r = amb.client.post(
        "/api/v1/me/password/change",
        headers=amb.bearer(altro),
        json={"current_password": PWD, "new_password": PWD_2},
    )
    assert r.status_code == 200, r.text
    prima, revoche = amb.stato(az), amb.revoche(az)
    assert tel.riconnetti().status_code == 401
    assert not tel.vivo() and tel.refresh() == 401
    verifica_integrita(amb, az, prima, revoche)
    verifica_audit_pulito(amb, az, tel)
    assert nuovo_accesso(tel, PWD).status_code == 401, "la vecchia password non vale"
    esito = amb.hs(amb.login(az, tel.nome, PWD_2), tel.app, tel.titolo)
    assert esito_revocato(esito), "il titolo emesso con la password vecchia e revocato (auth_revision)"
    assert tel.titolo not in {g["id"] for g in esito.json()["grants"]}


# --- (4) sede tolta dall'ambito -----------------------------------------------------------------------


def test_sede_tolta_dall_ambito_alla_riconnessione(amb: Amb, az: Azienda, tel: Telefono) -> None:
    amb.sql(
        az,
        "UPDATE account_site_scope SET revoked_at = %s, revoked_by = account_id "
        "WHERE account_id = %s AND site_id = %s",
        T0, tel.account_id, az.s2,
    )  # fmt: skip
    prima, revoche = amb.stato(az), amb.revoche(az)
    r = tel.riconnetti()
    # la sessione sopravvive (la sede e un ambito, non l'identita): il titolo di quella sede e revocato e
    # i titoli nuovi sono solo per le sedi rimaste
    assert esito_revocato(r), r.text
    assert {g["site_id"] for g in r.json()["grants"]} == {str(az.s1)}
    assert tel.titoli[str(az.s2)] not in {g["id"] for g in r.json()["grants"]}
    dopo_revoche = amb.revoche(az)
    assert dopo_revoche[uuid.UUID(tel.titolo)][2] == "scope"
    assert dopo_revoche[uuid.UUID(tel.titoli[str(az.s1)])][2] == "superseded"
    assert len(set(dopo_revoche) - set(revoche)) == 1, "un solo titolo nuovo: per la sede rimasta"
    # positivo: la sessione e viva e si rinnova
    assert tel.vivo() and tel.refresh() == 200
    # nessuna riga persa o riscritta: le sole scritture sono le revoche dei titoli e i titoli nuovi
    dopo = amb.stato(az)
    for tabella in ("device", "session", "account", *INTATTE):
        assert {k: dopo[tabella][k] for k in prima[tabella]} == prima[tabella], tabella
    assert {k: dopo["offline_grant"][k] for k in prima["offline_grant"]} == prima["offline_grant"]
    assert dopo["device"].keys() == prima["device"].keys()
    assert dopo["operational_history_event"] == prima["operational_history_event"]
    verifica_audit_pulito(amb, az, tel)


# --- (5) dispositivo revocato -------------------------------------------------------------------------


def test_dispositivo_revocato_alla_riconnessione(amb: Amb, az: Azienda, tel: Telefono, app_dsn: str) -> None:
    did = amb.sql(az, "SELECT id FROM device")[0][0]
    # la revoca la chiede un'altra sessione dello stesso account (il proprietario del dispositivo)
    altra = amb.login(az, tel.nome)
    ticket = amb.banco.emettitore.verifica_ticket(altra["ticket"])
    assert ticket is not None

    async def revoca(engine: AsyncEngine) -> bool:
        s = titolo_offline.ServizioTitoloOffline(engine, amb.banco.audit, amb.banco.orologio)
        return await s.revoca_dispositivo(ticket, did)

    assert esegui(app_dsn, revoca) is True
    prima, revoche = amb.stato(az), amb.revoche(az)
    assert {v[2] for v in revoche.values()} == {"device"}, "i titoli del dispositivo sono gia revocati"
    assert tel.riconnetti().status_code == 401, "la sessione legata al dispositivo e revocata con esso"
    assert not tel.vivo() and tel.refresh() == 401
    verifica_integrita(amb, az, prima, revoche)
    verifica_audit_pulito(amb, az, tel)
    # stessa installazione con un accesso nuovo: titolo revocato, dispositivo revocato, nessun titolo nuovo
    r = amb.hs(amb.login(az, tel.nome), tel.app, tel.titolo)
    assert esito_revocato(r) and r.json()["device_revoked"] is True
    assert r.json()["grants"] == [] and r.json()["offline_grant_expires_at"] is None
    assert amb.revoche(az).keys() == revoche.keys()
    # positivo: un'altra installazione dello stesso account non e toccata
    assert len(amb.hs(amb.login(az, tel.nome), uuid.uuid4()).json()["grants"]) == 2
    verifica_audit_pulito(amb, az, tel)


# --- (6) azienda disattivata (solo fixture/SQL: la rotta e di M04) ------------------------------------


def test_azienda_disattivata_alla_riconnessione(amb: Amb, az: Azienda, tel: Telefono) -> None:
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (az.id,))
    prima, revoche = amb.stato(az), amb.revoche(az)
    assert tel.riconnetti().status_code == 401
    assert not tel.vivo() and tel.refresh() == 401
    assert nuovo_accesso(tel).status_code == 401, "nessun nuovo accesso in un'azienda disattivata"
    verifica_integrita(amb, az, prima, revoche)
    assert all(v[1] is None for v in amb.revoche(az).values()), "le righe dei titoli restano intatte"
    verifica_audit_pulito(amb, az, tel)
    # positivo: riattivata, un accesso nuovo funziona (un'altra installazione, titoli nuovi)
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("UPDATE tenant SET status = 'attivo' WHERE id = %s", (az.id,))
    assert amb.hs(amb.login(az, tel.nome), uuid.uuid4()).status_code == 200


# --- negativi cross-tenant sull'handshake -------------------------------------------------------------


def test_handshake_cross_tenant_errore_uniforme(amb: Amb, az: Azienda, tel: Telefono) -> None:
    altra = azienda_nuova(amb.banco.owner)
    b_id, b_nome = utente(amb.banco.owner, altra, ruolo=O, sedi=[altra.s1])
    sessione_b = amb.login(altra, b_nome)
    app_b = uuid.uuid4()
    assert amb.hs(sessione_b, app_b).status_code == 200  # positivo
    prima_a, prima_b = amb.stato(az), amb.stato(altra)
    rev_a = amb.revoche(az)

    # titolo dell'azienda A presentato da B (e viceversa): 404 identico a un titolo inesistente
    inesistente = amb.hs(sessione_b, app_b, str(uuid.uuid4()))
    altrui = [
        amb.hs(sessione_b, app_b, tel.titolo),
        amb.hs(tel.sessione, tel.app, str(next(iter(amb.revoche(altra))))),
    ]
    assert inesistente.status_code == 404
    for r in altrui:
        assert r.status_code == 404
        assert senza_correlazione(r.json()) == senza_correlazione(inesistente.json())

    # sessione di un'altra azienda: ticket firmato per l'azienda A con la sessione di B, o per B con quella
    # di A (firma valida, identita incoerente): lo stesso 401 di una sessione inesistente
    emettitore = amb.banco.emettitore
    sid_a, sid_b = uuid.UUID(tel.sessione["session_id"]), uuid.UUID(sessione_b["session_id"])
    falsi = [
        emettitore.emetti(az.id, tel.account_id, 1, sid_b).valore,
        emettitore.emetti(altra.id, b_id, 1, sid_a).valore,
        emettitore.emetti(altra.id, tel.account_id, 1, sid_a).valore,
        emettitore.emetti(az.id, tel.account_id, 1, uuid.uuid4()).valore,
    ]
    risposte = [amb.hs({"Authorization": f"Bearer {t}"}, uuid.uuid4(), tel.titolo) for t in falsi]
    assert [r.status_code for r in risposte] == [401] * 4
    assert len({str(senza_correlazione(r.json())) for r in risposte}) == 1

    # nessun effetto: ne titoli, ne dispositivi, ne sessioni di nessuna delle due aziende
    assert amb.revoche(az) == rev_a
    for tabella in ("offline_grant", "device", "session", "operational_history_event"):
        assert amb.stato(az)[tabella] == prima_a[tabella] and amb.stato(altra)[tabella] == prima_b[tabella]
    # positivo: le due sessioni vere continuano a funzionare nelle rispettive aziende
    assert tel.vivo() and amb.hs(sessione_b, app_b).status_code == 200
