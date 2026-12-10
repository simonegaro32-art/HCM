"""Sede operativa attiva (W-HUB-016; REQ-HUB-016, CA-HUB-016-01; HCM-08 API-002, DEC-31, DEC-36).

Sessioni persistenti vere (login, ticket HMAC), ruolo applicativo reale, PostgreSQL reale. Dati sintetici.
Nell'app di prova si registra UNA rotta `S` (`/tenants/{t}/sites/{s}/...`, assente dall'OpenAPI di produzione)
che usa la guardia `sessione_sede` e scrive in una lista in memoria: l'effetto osservabile del rifiuto.
Ogni prova negativa ha il suo controllo positivo.
"""

from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable, Iterator
from datetime import timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import account, audit, identita, migrate, permessi, sedi
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, Banco, esegui, utente
from tests.sede_ambiente import OPERAZIONE, aggiungi_prova

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741


class Amb:
    def __init__(self, banco: Banco, client: TestClient, scritture: list[uuid.UUID]) -> None:
        self.banco, self.client, self.scritture = banco, client, scritture
        self.fra: Callable[[], Awaitable[None]] | None = None  # azione fra la guardia e la scrittura

    def accesso(self, az: Azienda, nome: str, pw: str) -> dict[str, str]:
        r = self.client.post(
            "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": pw}
        )
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['ticket']}"}

    def utente(
        self, az: Azienda, ruolo: str, sedi_: list[uuid.UUID] | None = None
    ) -> tuple[uuid.UUID, str, dict[str, str]]:
        account_id, nome = utente(self.banco.owner, az, ruolo=ruolo, sedi=sedi_)
        return account_id, nome, self.accesso(az, nome, PWD)

    def nuova_sessione(self, az: Azienda, nome: str) -> dict[str, str]:
        return self.accesso(az, nome, PWD)

    def scegli(self, h: dict[str, str], sede: Any) -> Any:
        return self.client.post("/api/v1/me/context", headers=h, json={"site_id": str(sede)})

    def scrivi(self, az: Azienda | uuid.UUID, sede: Any, h: dict[str, str], **kw: Any) -> Any:
        tenant = az.id if isinstance(az, Azienda) else az
        return self.client.post(
            f"/api/v1/tenants/{tenant}/sites/{sede}/prova", headers=h, json={"nota": "x"}, **kw
        )

    def eventi(
        self, az: Azienda, azione: str | None = None, motivo: str | None = None
    ) -> list[tuple[Any, ...]]:
        """(azione, esito, motivo, sede, attore, bersaglio) degli eventi con quell'azione o quel motivo."""
        with psycopg.connect(self.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            return c.execute(
                "SELECT action_code, outcome, reason_code, scope_site_id, actor_ref, target_ref "
                "FROM security_audit_event WHERE (%s::text IS NULL OR action_code = %s) "
                "AND (%s::text IS NULL OR reason_code = %s) ORDER BY occurred_at, id",
                (azione, azione, motivo, motivo),
            ).fetchall()

    def verificati(self, az: Azienda, motivo: str) -> list[bool]:
        """`attore_verificato` degli eventi con quel motivo."""
        with psycopg.connect(self.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            return [
                r[0]
                for r in c.execute(
                    "SELECT attore_verificato FROM security_audit_event WHERE reason_code = %s "
                    "ORDER BY occurred_at, id",
                    (motivo,),
                )
            ]

    def contesto_db(self, az: Azienda) -> list[Any]:
        with psycopg.connect(self.banco.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            return [r[0] for r in c.execute("SELECT context_site_id FROM session ORDER BY issued_at, id")]


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(
            database_url=app_dsn, environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    scritture: list[uuid.UUID] = []
    ambiente: list[Amb] = []

    async def fra() -> None:
        if ambiente and ambiente[0].fra is not None:
            await ambiente[0].fra()

    aggiungi_prova(app, scritture, banco.audit, banco.orologio, fra)
    with TestClient(app) as client:
        ambiente.append(Amb(banco, client, scritture))
        yield ambiente[0]
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.banco.owner)


@pytest.fixture
def altra(amb: Amb) -> Azienda:
    return azienda_nuova(amb.banco.owner)


def senza_cid(r: Any) -> dict[str, Any]:
    return {k: v for k, v in r.json().items() if k != "correlation_id"}


def test_me_mostra_azienda_sedi_e_contesto_solo_del_proprio_ambito(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, _, h = amb.utente(az, D, [az.s1, az.s2])
    _, _, h_a = amb.utente(az, A, [az.s2])
    p = amb.client.get("/api/v1/me", headers=h).json()
    assert p["tenant_id"] == str(az.id) and p["tenant_name"] == "Azienda sintetica"
    assert set(p) == {
        "account_id",
        "role",
        "display_name",
        "site_ids",
        "session_id",
        "tenant_id",
        "tenant_name",
        "sites",
        "context_site_id",
        "totp_active",
        "recovery_email_verified",
    }, "insieme esatto dei campi di /me (i due booleani di W-CFG-003 sono gli ultimi aggiunti)"
    assert (p["totp_active"], p["recovery_email_verified"]) == (False, False)
    assert {s["id"] for s in p["sites"]} == {str(az.s1), str(az.s2)}
    assert set(p["sites"][0]) == {"id", "code", "name", "timezone"} and p["context_site_id"] is None
    assert str(altra.s1) not in str(p) and str(altra.id) not in str(p), "nessuna fuga dell'altra azienda"
    assert [s["id"] for s in amb.client.get("/api/v1/me", headers=h_a).json()["sites"]] == [str(az.s2)]
    assert amb.scegli(h, az.s1).status_code == 200
    assert amb.client.get("/api/v1/me", headers=h).json()["context_site_id"] == str(az.s1)


def test_elenco_sedi_solo_ambito_e_solo_da_a(amb: Amb, az: Azienda, altra: Azienda) -> None:
    _, _, hd = amb.utente(az, D, [az.s1, az.s2])
    _, _, ha = amb.utente(az, A, [az.s2])
    _, _, ho = amb.utente(az, O, [az.s1])
    url = f"/api/v1/tenants/{az.id}/sites"
    assert {s["id"] for s in amb.client.get(url, headers=hd).json()["items"]} == {str(az.s1), str(az.s2)}
    assert [s["id"] for s in amb.client.get(url, headers=ha).json()["items"]] == [str(az.s2)]
    assert amb.client.get(url, headers=ho).status_code == 403
    negati = amb.eventi(az, sedi.A_ELENCO, "ruolo_non_consentito")
    assert len(negati) == 1 and negati[0][:2] == (sedi.A_ELENCO, "negato")
    # DEC-31: il tenant dell'altra azienda nel percorso e un 404 uniforme (nessuna sede dell'altra azienda)
    assert amb.client.get(f"/api/v1/tenants/{altra.id}/sites", headers=hd).status_code == 404
    assert amb.client.get(url).status_code == 401


def test_scelta_del_contesto_registra_la_sede_e_l_audit_senza_dati_personali(amb: Amb, az: Azienda) -> None:
    account_id, _, h = amb.utente(az, A, [az.s1, az.s2])
    r = amb.scegli(h, az.s2)
    assert r.status_code == 200 and r.json() == {"site_id": str(az.s2)}
    assert amb.contesto_db(az) == [az.s2]
    ((azione, esito, _motivo, sede, attore, _),) = amb.eventi(az, sedi.A_CONTESTO)
    assert (azione, esito, sede, attore) == (sedi.A_CONTESTO, "consentito", az.s2, account_id)
    assert amb.scegli(h, az.s2).status_code == 200  # idempotente
    assert amb.scegli(h, az.s1).status_code == 200 and amb.contesto_db(az) == [az.s1]


def test_operatore_non_sceglie_il_contesto(amb: Amb, az: Azienda) -> None:
    _, _, ho = amb.utente(az, O, [az.s1])
    r = amb.scegli(ho, az.s1)
    assert r.status_code == 403 and r.json()["code"] == "non_consentito"
    assert amb.contesto_db(az) == [None]
    negati = amb.eventi(az, sedi.A_CONTESTO, "ruolo_non_consentito")
    assert len(negati) == 1 and negati[0][1] == "negato" and negati[0][3] is None
    _, _, hd = amb.utente(az, D, [az.s1])  # controllo positivo: D e A si
    assert amb.scegli(hd, az.s1).status_code == 200


def test_sede_di_altra_azienda_fuori_ambito_o_inesistente_e_lo_stesso_404(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, _, h = amb.utente(az, D, [az.s1])  # s2 esiste nella stessa azienda ma e fuori ambito
    inesistente = uuid.uuid4()
    risposte = [amb.scegli(h, x) for x in (altra.s1, az.s2, inesistente)]
    assert all(r.status_code == 404 for r in risposte)
    assert senza_cid(risposte[0]) == senza_cid(risposte[1]) == senza_cid(risposte[2])
    assert risposte[0].json()["code"] == "risorsa_non_disponibile"
    assert amb.contesto_db(az) == [None], "nessuna scrittura"
    negati = amb.eventi(az, sedi.A_CONTESTO, "sede_non_disponibile")
    assert len(negati) == 3 and all(e[1] == "negato" and e[3] is None for e in negati)
    assert str(altra.s1) not in repr(negati), "l'id dell'altra azienda non entra nell'audit"
    assert amb.eventi(altra) == [], "nulla nel registro dell'altra azienda"
    assert amb.scegli(h, az.s1).status_code == 200  # controllo positivo


def test_corpo_del_contesto_rigido(amb: Amb, az: Azienda) -> None:
    _, _, h = amb.utente(az, D, [az.s1])
    for corpo in ({"site_id": "non-un-uuid"}, {}, {"site_id": str(az.s1), "tenant_id": str(az.id)}):
        r = amb.client.post("/api/v1/me/context", headers=h, json=corpo)
        assert r.status_code == 422 and str(az.id) not in r.text
    assert amb.client.post("/api/v1/me/context", json={"site_id": str(az.s1)}).status_code == 401
    assert amb.contesto_db(az) == [None]


# --- guardia di sede -------------------------------------------------------------------------------------


def test_contesto_a_e_scrittura_su_b_e_409_senza_effetti(amb: Amb, az: Azienda) -> None:
    _, _, h = amb.utente(az, D, [az.s1, az.s2])
    assert amb.scegli(h, az.s1).status_code == 200
    r = amb.scrivi(az, az.s2, h)
    assert r.status_code == 409 and r.json()["code"] == "contesto_sede_diverso"
    assert r.headers["content-type"] == "application/problem+json"
    assert amb.scritture == [], "nessuna scrittura sulla sede diversa dal contesto"
    negati = amb.eventi(az, motivo="contesto_sede_diverso")
    assert len(negati) == 1 and negati[0][:2] == (f"sede.{OPERAZIONE}", "negato") and negati[0][3] == az.s2
    assert amb.scrivi(az, az.s1, h).status_code == 200 and amb.scritture == [az.s1]  # controllo positivo
    assert amb.scegli(h, az.s2).status_code == 200  # cambio di sede: ora il contrario
    assert amb.scrivi(az, az.s1, h).status_code == 409
    assert amb.scrivi(az, az.s2, h).status_code == 200 and amb.scritture == [az.s1, az.s2]


def test_senza_contesto_le_rotte_di_sede_sono_409(amb: Amb, az: Azienda) -> None:
    _, _, h = amb.utente(az, D, [az.s1])
    assert amb.scrivi(az, az.s1, h).status_code == 409 and amb.scritture == []
    assert amb.scegli(h, az.s1).status_code == 200
    assert amb.scrivi(az, az.s1, h).status_code == 200


def test_operatore_su_rotte_di_sede_e_403_con_audit_non_409(amb: Amb, az: Azienda) -> None:
    _, _, h = amb.utente(az, O, [az.s1])
    r = amb.scrivi(az, az.s1, h)
    assert r.status_code == 403 and r.json()["code"] == "non_consentito" and amb.scritture == []
    negati = amb.eventi(az, f"sede.{OPERAZIONE}", "ruolo_non_consentito")
    assert len(negati) == 1 and negati[0][1] == "negato"
    _, _, hd = amb.utente(az, D, [az.s1])  # controllo positivo: D senza contesto e 409, con contesto 200
    assert amb.scrivi(az, az.s1, hd).status_code == 409
    assert amb.scegli(hd, az.s1).status_code == 200 and amb.scrivi(az, az.s1, hd).status_code == 200


def test_me_dell_operatore_non_espone_sedi_ne_contesto(amb: Amb, az: Azienda) -> None:
    _, _, ho = amb.utente(az, O, [az.s1, az.s2])
    p = amb.client.get("/api/v1/me", headers=ho).json()
    assert p["sites"] == [] and p["context_site_id"] is None and p["role"] == O
    assert amb.client.get(f"/api/v1/tenants/{az.id}/sites", headers=ho).status_code == 403
    _, _, hd = amb.utente(az, D, [az.s1, az.s2])  # controllo positivo
    assert len(amb.client.get("/api/v1/me", headers=hd).json()["sites"]) == 2


def test_la_sede_si_legge_dal_percorso_mai_dalla_query(amb: Amb, az: Azienda) -> None:
    _, _, h = amb.utente(az, D, [az.s1])
    assert amb.scegli(h, az.s1).status_code == 200
    # percorso fuori ambito, query con la sede buona: vale il percorso -> 404
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/sites/{az.s2}/prova",
        params={"site_id": str(az.s1)},
        headers=h,
        json={"nota": "x"},
    )
    assert r.status_code == 404 and amb.scritture == []
    # percorso buono, query con una sede diversa: vale il percorso -> 200
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/sites/{az.s1}/prova",
        params={"site_id": str(az.s2)},
        headers=h,
        json={"nota": "x"},
    )
    assert r.status_code == 200 and amb.scritture == [az.s1]


def test_sede_valida_fuori_ambito_con_corpo_malformato_e_404_con_audit(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, _, h = amb.utente(az, D, [az.s1])
    assert amb.scegli(h, az.s1).status_code == 200
    ignota = amb.scrivi(az, uuid.uuid4(), h)
    prima = len(amb.eventi(az, f"sede.{OPERAZIONE}", "sede_non_disponibile"))
    for sede in (az.s2, altra.s1, uuid.uuid4()):
        for contenuto in (b"{non json", b'{"altro": 1}'):
            r = amb.client.post(
                f"/api/v1/tenants/{az.id}/sites/{sede}/prova",
                headers={**h, "Content-Type": "application/json"},
                content=contenuto,
            )
            assert r.status_code == 404 and senza_cid(r) == senza_cid(ignota), (sede, contenuto)
    assert len(amb.eventi(az, f"sede.{OPERAZIONE}", "sede_non_disponibile")) == prima + 6
    # in ambito resta il 422 (controllo positivo) e nessuna scrittura
    r = amb.client.post(
        f"/api/v1/tenants/{az.id}/sites/{az.s1}/prova",
        headers={**h, "Content-Type": "application/json"},
        content=b"{non json",
    )
    assert r.status_code == 422 and amb.scritture == []
    assert amb.eventi(altra) == []


def test_tenant_diverso_su_rotta_di_sede_ha_il_prefisso_sede(amb: Amb, az: Azienda, altra: Azienda) -> None:
    _, _, h = amb.utente(az, D, [az.s1])
    assert amb.scrivi(altra, az.s1, h).status_code == 404
    e = amb.eventi(az, motivo="tenant_diverso")
    assert [x[0] for x in e] == [f"sede.{OPERAZIONE}"]


def test_sede_di_altra_azienda_o_fuori_ambito_nel_percorso_e_404_con_audit(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, _, h = amb.utente(az, D, [az.s1])
    assert amb.scegli(h, az.s1).status_code == 200
    ignota = uuid.uuid4()
    risposte = [amb.scrivi(az, x, h) for x in (altra.s1, az.s2, ignota)]
    assert all(r.status_code == 404 for r in risposte)
    assert senza_cid(risposte[0]) == senza_cid(risposte[1]) == senza_cid(risposte[2])
    assert amb.scritture == []
    negati = amb.eventi(az, motivo="sede_non_disponibile")
    assert len(negati) == 3 and all(e[:2] == (f"sede.{OPERAZIONE}", "negato") for e in negati)
    assert str(altra.s1) not in repr(negati) and amb.eventi(altra) == []
    # DEC-31: tenant dell'altra azienda nel percorso -> 404, audit tenant_diverso nell'azienda dell'identita
    assert amb.scrivi(altra, az.s1, h).status_code == 404 and amb.scritture == []
    assert len(amb.eventi(az, motivo="tenant_diverso")) == 1 and amb.eventi(altra) == []
    assert amb.scrivi(az, az.s1, h).status_code == 200  # controllo positivo


def test_sede_malformata_e_404_prima_della_validazione(amb: Amb, az: Azienda) -> None:
    _, _, h = amb.utente(az, D, [az.s1])
    assert amb.scegli(h, az.s1).status_code == 200
    ignota = amb.scrivi(az, uuid.uuid4(), h)
    for sede in ("non-un-uuid", "123", "%20"):
        r = amb.scrivi(az, sede, h)
        assert r.status_code == 404 and senza_cid(r) == senza_cid(ignota), sede
    # anche con un corpo JSON malformato o non valido: nessun 422 che distingua la sede
    for contenuto in (b"{non json", b'{"altro": 1}'):
        r = amb.client.post(
            f"/api/v1/tenants/{az.id}/sites/non-un-uuid/prova",
            headers={**h, "Content-Type": "application/json"},
            content=contenuto,
        )
        assert r.status_code == 404 and senza_cid(r) == senza_cid(ignota)
    senza_ticket = amb.client.post(f"/api/v1/tenants/{az.id}/sites/non-un-uuid/prova", json={"nota": "x"})
    assert senza_ticket.status_code == 401
    assert len(amb.eventi(az, motivo="sede_non_disponibile")) == 1 + 3 + 2
    # I1: la sede malformata non ha letto il database -> attore NON verificato (come `tenant_diverso`);
    # la sede ignota (1) e stata invece valutata sul database con l'attore riletto -> verificato.
    verificati = amb.verificati(az, "sede_non_disponibile")
    assert sorted(verificati) == [False] * 5 + [True]
    assert amb.scritture == []
    assert amb.scrivi(az, az.s1, h).status_code == 200  # controllo positivo


def test_sede_tolta_dall_ambito_rende_il_contesto_non_valido(amb: Amb, az: Azienda) -> None:
    account_id, _, h = amb.utente(az, D, [az.s1, az.s2])
    assert amb.scegli(h, az.s1).status_code == 200 and amb.scrivi(az, az.s1, h).status_code == 200
    with psycopg.connect(amb.banco.owner) as c:  # la sede esce dall'ambito dell'account
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE account_site_scope SET revoked_at = now(), revoked_by = account_id "
            "WHERE account_id = %s AND site_id = %s",
            (account_id, az.s1),
        )
    p = amb.client.get("/api/v1/me", headers=h).json()
    assert p["context_site_id"] is None and [s["id"] for s in p["sites"]] == [str(az.s2)]
    assert amb.scrivi(az, az.s1, h).status_code == 404  # ormai fuori ambito
    assert amb.scrivi(az, az.s2, h).status_code == 409  # il contesto non e piu valido: scegliere di nuovo
    assert amb.scritture == [az.s1]
    assert amb.scegli(h, az.s1).status_code == 404
    assert amb.scegli(h, az.s2).status_code == 200 and amb.scrivi(az, az.s2, h).status_code == 200


def test_due_schede_sulla_stessa_sessione_non_scrivono_mai_sulla_sede_sbagliata(
    amb: Amb, az: Azienda
) -> None:
    _, nome, h = amb.utente(az, D, [az.s1, az.s2])
    assert amb.scegli(h, az.s1).status_code == 200  # scheda 1 sulla sede 1
    assert amb.scegli(h, az.s2).status_code == 200  # scheda 2 cambia la sede della sessione
    r = amb.scrivi(az, az.s1, h)  # la scheda 1, rimasta sulla sede 1, riceve 409: va riselezionata
    assert r.status_code == 409 and amb.scritture == []
    assert amb.scrivi(az, az.s2, h).status_code == 200 and amb.scritture == [az.s2]
    # un'altra sessione dello stesso account ha il proprio contesto
    h2 = amb.nuova_sessione(az, nome)
    assert amb.scrivi(az, az.s2, h2).status_code == 409
    assert amb.scegli(h2, az.s1).status_code == 200
    assert amb.scrivi(az, az.s1, h2).status_code == 200
    assert amb.scrivi(az, az.s2, h).status_code == 200, "la prima sessione e rimasta sulla sede 2"
    assert amb.scrivi(az, az.s1, h).status_code == 409


def test_il_contesto_non_amplia_i_permessi(amb: Amb, az: Azienda) -> None:
    account_id, _, h = amb.utente(az, A, [az.s1, az.s2])
    chiave = next(k for k, tipo in permessi.TIPO_DELEGA_DI_CHIAVE.items() if tipo == "gdpr")
    direttore = inserisci(amb.banco.owner, az, D, [az.s1, az.s2])
    with psycopg.connect(amb.banco.owner) as c:  # delega su s1 (non su s2) concessa dal D
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by) "
            "VALUES (%s, %s, 'gdpr', %s, %s)",
            (az.id, account_id, az.s1, direttore),
        )
    sessione = amb.banco.emettitore.verifica_ticket(h["Authorization"].removeprefix("Bearer "))
    assert sessione is not None

    async def permessi_effettivi(engine: Any) -> tuple[bool, bool]:
        from hcm_backend import contesto

        async with contesto.transazione_async(engine, sessione) as conn:
            attore = await identita.carica_attore(conn, sessione, amb.banco.orologio())
        assert attore is not None
        return permessi.consentito(attore, chiave, az.s1), permessi.consentito(attore, chiave, az.s2)

    assert esegui(amb.banco.app, permessi_effettivi) == (True, False)
    for sede in (az.s2, az.s1, az.s2):  # nessuna scelta del contesto cambia i permessi effettivi
        assert amb.scegli(h, sede).status_code == 200
        assert esegui(amb.banco.app, permessi_effettivi) == (True, False)
    assert amb.scegli(h, uuid.uuid4()).status_code == 404  # e non si scelgono sedi arbitrarie


def test_il_contesto_cade_con_la_revoca_e_con_la_scadenza(amb: Amb, az: Azienda) -> None:
    _, nome, h = amb.utente(az, D, [az.s1])
    assert amb.scegli(h, az.s1).status_code == 200 and amb.scrivi(az, az.s1, h).status_code == 200
    assert amb.client.post("/api/v1/auth/logout", headers=h).status_code == 204  # revoca (DEC-36)
    assert amb.scrivi(az, az.s1, h).status_code == 401
    assert amb.scegli(h, az.s1).status_code == 401
    # la riga revocata non cambia piu, nemmeno per il ruolo applicativo (trigger della sessione)
    with psycopg.connect(amb.banco.app) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute("UPDATE session SET context_site_id = NULL")
    # un nuovo accesso parte senza contesto
    h2 = amb.nuova_sessione(az, nome)
    assert amb.client.get("/api/v1/me", headers=h2).json()["context_site_id"] is None
    assert amb.scrivi(az, az.s1, h2).status_code == 409
    assert amb.scegli(h2, az.s1).status_code == 200 and amb.scrivi(az, az.s1, h2).status_code == 200
    amb.banco.avanza(days=31)  # scadenza assoluta
    assert amb.scrivi(az, az.s1, h2).status_code == 401 and amb.scegli(h2, az.s1).status_code == 401
    assert amb.scritture == [az.s1, az.s1]


# --- TOCTOU: la scrittura rilegge ambito e contesto nella propria transazione (I2) ------------------------


def _owner_esegue(amb: Amb, az: Azienda, sql: str, parametri: tuple[Any, ...]) -> None:
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(sql, parametri)


def test_cambio_di_contesto_fra_guardia_e_scrittura_non_scrive_sulla_sede_vecchia(
    amb: Amb, az: Azienda
) -> None:
    _, _, h = amb.utente(az, D, [az.s1, az.s2])
    assert amb.scegli(h, az.s1).status_code == 200

    async def cambia_scheda() -> None:  # un'altra scheda sceglie s2 dopo la guardia
        amb.fra = None
        _owner_esegue(amb, az, "UPDATE session SET context_site_id = %s", (az.s2,))

    amb.fra = cambia_scheda
    r = amb.scrivi(az, az.s1, h)  # la guardia vede s1; la scrittura rilegge s2
    assert r.status_code == 409 and r.json()["code"] == "contesto_sede_diverso"
    assert amb.scritture == [], "nessuna scrittura sulla sede non piu attiva"
    negati = amb.eventi(az, motivo="contesto_sede_diverso")
    assert len(negati) == 1 and negati[0][:2] == (f"sede.{OPERAZIONE}", "negato") and negati[0][3] == az.s1
    assert amb.scrivi(az, az.s2, h).status_code == 200 and amb.scritture == [az.s2]  # controllo positivo


def test_sede_tolta_dall_ambito_fra_guardia_e_scrittura_e_404_senza_effetti(amb: Amb, az: Azienda) -> None:
    account_id, _, h = amb.utente(az, D, [az.s1, az.s2])
    assert amb.scegli(h, az.s1).status_code == 200

    async def togli_ambito() -> None:
        amb.fra = None
        _owner_esegue(
            amb,
            az,
            "UPDATE account_site_scope SET revoked_at = now(), revoked_by = account_id "
            "WHERE account_id = %s AND site_id = %s",
            (account_id, az.s1),
        )

    amb.fra = togli_ambito
    r = amb.scrivi(az, az.s1, h)
    assert r.status_code == 404 and amb.scritture == []
    assert len(amb.eventi(az, motivo="sede_non_disponibile")) == 1


def test_scrittura_del_contesto_su_sessione_scaduta_fra_verifica_e_scrittura_e_401(
    amb: Amb, az: Azienda
) -> None:
    """Ramo `rowcount == 0` di `imposta_contesto` (M3): la sessione e valida alla verifica e scaduta alla
    scrittura (orologio iniettato, due letture); nessun contesto scritto, negazione registrata."""
    _, _, h = amb.utente(az, D, [az.s1])
    sessione = amb.banco.emettitore.verifica_ticket(h["Authorization"].removeprefix("Bearer "))
    assert sessione is not None
    base = amb.banco.orologio()
    letture: list[int] = []

    def orologio() -> Any:
        letture.append(1)
        return base if len(letture) == 1 else base + timedelta(days=31)

    async def scenario(engine: Any) -> None:
        servizio = sedi.ServizioSedi(engine, audit.RegistroAuditDb(engine), orologio)
        with pytest.raises(account.NonAutenticato):
            await servizio.imposta_contesto(sessione, az.s1)

    esegui(amb.banco.app, scenario)
    assert len(letture) == 2, "verifica e scrittura hanno letto l'orologio una volta ciascuna"
    assert amb.contesto_db(az) == [None], "nessuna scrittura"
    negati = amb.eventi(az, sedi.A_CONTESTO, "sessione_non_valida")
    assert len(negati) == 1 and negati[0][1] == "negato"
    assert amb.scegli(h, az.s1).status_code == 200  # controllo positivo: con l'orologio vero si scrive
