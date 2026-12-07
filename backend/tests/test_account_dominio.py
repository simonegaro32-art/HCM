"""Regole di dominio degli account, senza database (W-SEC-002; HCM-04 SV-02/03/09; HCM-14 TV-SEC-002).

Funzioni pure: tabella di verita di `autorizza` (default nega), transizioni, normalizzazione dello username,
password temporanea (alfabeto, lunghezza, scadenza a 72 h esatte e 72 h + 1 s), If-Match. In piu: l'API in
produzione resta fail-closed (nessun autenticatore: ogni rotta tenant e 401), la validazione risponde 422
problem+json senza riflettere i valori, e nessuna classe di prova entra in `src/`.
Dati sintetici: UUID casuali.
"""

from __future__ import annotations

import ast
import itertools
import re
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from hcm_backend import account, audit, identita, realtime
from hcm_backend.account import Azione
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from hcm_backend.password import verifica

SRC = Path(__file__).resolve().parents[1] / "src" / "hcm_backend"
S1, S2 = uuid.uuid4(), uuid.uuid4()
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741


# --- tabella di verita ---------------------------------------------------------------------------


def atteso(ruolo_attore: str, ruolo_bersaglio: str) -> bool:
    return {
        D: {D, A, O},
        A: {A, O},
        O: set(),
    }[ruolo_attore] >= {ruolo_bersaglio}


@pytest.mark.parametrize(
    ("ruolo_attore", "azione", "ruolo_bersaglio"), list(itertools.product((D, A, O), list(Azione), (D, A, O)))
)
def test_matrice_ruoli_per_ogni_azione(ruolo_attore: str, azione: Azione, ruolo_bersaglio: str) -> None:
    stessa_sede = account.autorizza(
        ruolo_attore,
        azione,
        ruolo_bersaglio,
        scope_attore=frozenset({S1}),
        scope_bersaglio=frozenset({S1}),
    )
    assert stessa_sede is atteso(ruolo_attore, ruolo_bersaglio)
    # Sede diversa: sempre negato, per ogni ruolo e azione.
    assert not account.autorizza(
        ruolo_attore, azione, ruolo_bersaglio, scope_attore=frozenset({S1}), scope_bersaglio=frozenset({S2})
    )


def test_account_multisede_richiede_di_coprire_tutte_le_sedi() -> None:
    for azione in Azione:
        assert not account.autorizza(
            A, azione, O, scope_attore=frozenset({S1}), scope_bersaglio=frozenset({S1, S2})
        )
        assert account.autorizza(
            A, azione, O, scope_attore=frozenset({S1, S2}), scope_bersaglio=frozenset({S1, S2})
        )


def aut(
    ruolo_attore: str,
    azione: Azione,
    ruolo_bersaglio: str,
    *,
    stesso: bool = False,
    tocca_scope: bool = False,
) -> bool:
    """Attore e bersaglio sulla stessa sede S1."""
    return account.autorizza(
        ruolo_attore,
        azione,
        ruolo_bersaglio,
        scope_attore=frozenset({S1}),
        scope_bersaglio=frozenset({S1}),
        stesso_account=stesso,
        tocca_scope=tocca_scope,
    )


def test_default_nega() -> None:
    vuoto: frozenset[uuid.UUID] = frozenset()
    assert not aut("gp", Azione.CREA, O)  # ruolo ignoto
    assert not aut(D, Azione.CREA, "gp")  # ruolo bersaglio ignoto
    assert not aut(D, "cancella", O)  # type: ignore[arg-type]
    assert not account.autorizza(D, Azione.CREA, O, scope_attore=vuoto, scope_bersaglio=frozenset({S1}))
    assert not account.autorizza(D, Azione.MODIFICA, O, scope_attore=frozenset({S1}), scope_bersaglio=vuoto)


@pytest.mark.parametrize("ruolo", (D, A, O))
def test_nessuna_auto_escalation(ruolo: str) -> None:
    assert not aut(ruolo, Azione.MODIFICA, ruolo, stesso=True, tocca_scope=True)
    assert not aut(ruolo, Azione.RIATTIVA, ruolo, stesso=True)
    assert not aut(ruolo, Azione.CREA, ruolo, stesso=True)
    if ruolo != O:  # il proprio nome si puo cambiare, gli ambiti no
        assert aut(ruolo, Azione.MODIFICA, ruolo, stesso=True)


@pytest.mark.parametrize(
    ("azione", "stato", "da_cambiare", "atteso_stato"),
    [
        (Azione.SOSPENDI, "attivo", False, "sospeso"),
        (Azione.SOSPENDI, "in_attesa", True, "sospeso"),
        (Azione.SOSPENDI, "sospeso", False, None),
        (Azione.SOSPENDI, "disattivato", False, None),
        (Azione.DISATTIVA, "attivo", False, "disattivato"),
        (Azione.DISATTIVA, "in_attesa", True, "disattivato"),
        (Azione.DISATTIVA, "sospeso", False, "disattivato"),
        (Azione.DISATTIVA, "disattivato", False, None),
        (Azione.RIATTIVA, "sospeso", False, "attivo"),
        (Azione.RIATTIVA, "sospeso", True, "in_attesa"),
        (Azione.RIATTIVA, "attivo", False, None),
        (Azione.RIATTIVA, "in_attesa", True, None),
        (Azione.RIATTIVA, "disattivato", False, None),
        (Azione.CREA, "attivo", False, None),
        (Azione.MODIFICA, "attivo", False, None),
    ],
)
def test_transizioni(azione: Azione, stato: str, da_cambiare: bool, atteso_stato: str | None) -> None:
    assert account.prossimo_stato(azione, stato, da_cambiare) == atteso_stato


# --- username ------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("grezzo", "normalizzato"),
    [
        ("Mario.Rossi", "mario.rossi"),
        ("\uff21\uff22\uff23-01", "abc-01"),
        ("Ünï", None),
        ("ab", None),
        ("a b c", None),
    ],
)
def test_normalizzazione_username(grezzo: str, normalizzato: str | None) -> None:
    if normalizzato is None:
        with pytest.raises(ValueError, match="username"):
            account.normalizza_username(grezzo)
    else:
        assert account.normalizza_username(grezzo) == normalizzato


def test_username_limiti() -> None:
    assert account.normalizza_username("a" * 64) == "a" * 64
    for cattivo in ("a" * 65, "-abc", ".abc", "abc/def", "abc\nx", "", "ab\u0301c"):
        with pytest.raises(ValueError, match="username"):
            account.normalizza_username(cattivo)
    assert account.normalizza_username("\u00dfeta") == "sseta", "casefold: stesso account di SSETA"
    assert account.normalizza_username("SSETA") == "sseta"


# --- password temporanea ------------------------------------------------------------------------


def test_password_temporanea_alfabeto_e_lunghezza() -> None:
    generate = {account.genera_password_temporanea() for _ in range(50)}
    assert len(generate) == 50, "casuali"
    for p in generate:
        assert len(p) == 8  # DEC-53
        assert not set(p) & set("IlO01"), "nessun carattere ambiguo"
        assert re.fullmatch(r"[A-Za-z2-9]+", p)


def test_scadenza_a_72_ore_esatte_e_un_secondo_dopo() -> None:
    assert account.VALIDITA_PASSWORD_TEMPORANEA == timedelta(hours=72)  # TBD-22 provvisorio
    creata = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
    cred = account.StatoCredenziale(True, creata + account.VALIDITA_PASSWORD_TEMPORANEA)
    assert account.credenziale_utilizzabile(cred, creata + timedelta(hours=72))
    assert not account.credenziale_utilizzabile(cred, creata + timedelta(hours=72, seconds=1))
    assert account.credenziale_utilizzabile(cred, creata)
    assert not account.credenziale_utilizzabile(account.StatoCredenziale(True, None), creata)  # fail closed
    assert account.credenziale_utilizzabile(account.StatoCredenziale(False, None), creata)


def test_parametri_algoritmo_dall_hash() -> None:
    from hcm_backend.password import calcola_hash

    h = calcola_hash("password sintetica 1234")
    assert account.parametri_algoritmo(h).startswith("argon2id;v=")
    assert verifica(h, "password sintetica 1234")


@pytest.mark.parametrize(("valore", "versione"), [('"3"', 3), ('W/"7"', 7), ("12", 12), (' "1" ', 1)])
def test_if_match_valido(valore: str, versione: int) -> None:
    assert account.versione_da_if_match(valore) == versione


@pytest.mark.parametrize("valore", [None, "", "*", '"abc"', '"-1"', '"1","2"', "9" * 30])
def test_if_match_assente_o_illeggibile_428(valore: str | None) -> None:
    with pytest.raises(account.PrecondizioneRichiesta):
        account.versione_da_if_match(valore)


# --- API: produzione fail-closed, 422 senza valori, nessuna classe di prova in src ---------------


def test_senza_autenticatore_ogni_rotta_tenant_e_401() -> None:
    """Produzione (nessun autenticatore, nessun database): nessuna rotta degli account risponde con dati."""
    t, a = uuid.uuid4(), uuid.uuid4()
    base = f"/api/v1/tenants/{t}/accounts"
    with TestClient(create_app(Settings(database_url=None, environment="test"))) as client:
        for metodo, url in (
            ("GET", base),
            ("POST", base),
            ("GET", f"{base}/{a}"),
            ("PATCH", f"{base}/{a}"),
            ("POST", f"{base}/{a}/suspend"),
            ("POST", f"{base}/{a}/reactivate"),
            ("POST", f"{base}/{a}/deactivate"),
        ):
            r = client.request(metodo, url, json={})
            # L'identita precede la validazione (dipendenza, e gestore `prima` per gli errori che FastAPI
            # produce prima delle dipendenze: JSON malformato, tenant_id non UUID): 401, mai 422 ne 2xx.
            assert r.status_code == 401, (metodo, url, r.status_code)
            assert r.headers["content-type"] == "application/problem+json"
        r = client.get(base, headers={"Authorization": f"Bearer {uuid.uuid4().hex}"})
        assert r.status_code == 401
        assert r.json()["code"] == "non_autenticato"
        assert r.headers["cache-control"] == "no-store"


class _Identita:
    """Ticket fisso valido per un account di un tenant: serve solo a superare l'identita nei test di 422."""

    def __init__(self, tenant: uuid.UUID) -> None:
        self.sessione = realtime.Sessione("s", tenant, uuid.uuid4(), 1, da_ticket=False)

    def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
        return self.sessione if ticket == "t" else None

    def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
        return False


def _client_422(tenant: uuid.UUID) -> TestClient:
    app = create_app(Settings(database_url=None, environment="test"), autorizzazione=_Identita(tenant))
    return TestClient(app, headers={"Authorization": "Bearer t"})


class _Cattura:
    def __init__(self) -> None:
        self.eventi: list[audit.EventoAudit] = []

    async def registra(self, evento: audit.EventoAudit, conn: object = None) -> None:
        self.eventi.append(evento)


def test_m1_senza_ticket_json_malformato_e_tenant_non_uuid_sono_401() -> None:
    """Minore m1: l'identita precede la validazione; nessun 422 per chi non e autenticato."""
    t = uuid.uuid4()
    with TestClient(create_app(Settings(database_url=None, environment="test"))) as client:
        for url, metodo, corpo in (
            (f"/api/v1/tenants/{t}/accounts", "POST", b"{non json"),
            (f"/api/v1/tenants/{t}/accounts/{uuid.uuid4()}", "PATCH", b"[1,"),
            ("/api/v1/tenants/abc/accounts", "GET", None),
            ("/api/v1/tenants/abc/accounts", "POST", b"{}"),
            (f"/api/v1/tenants/{t}/accounts/xyz", "GET", None),
        ):
            r = client.request(metodo, url, content=corpo, headers={"Content-Type": "application/json"})
            assert r.status_code == 401, (metodo, url, r.status_code)
            assert r.headers["content-type"] == "application/problem+json"
            assert r.json()["code"] == "non_autenticato"
        # Controllo positivo: fuori da /api/v1/tenants/ la validazione resta quella di prima.
        assert client.get("/api/v1/eventi").status_code == 422


def test_m1_con_ticket_tenant_malformato_404_uniforme_con_audit_e_senza_database() -> None:
    t = uuid.uuid4()
    cattura = _Cattura()
    app = create_app(
        Settings(database_url=None, environment="test"),
        autorizzazione=_Identita(t),
        registro_audit=cattura,
    )
    with TestClient(app, headers={"Authorization": "Bearer t"}) as client:
        diverso = client.get(f"/api/v1/tenants/{uuid.uuid4()}/accounts")
        malformato = client.get("/api/v1/tenants/non-un-uuid/accounts")
        malformato_json = client.post("/api/v1/tenants/non-un-uuid/accounts", content=b"{rotto")
        for r in (diverso, malformato, malformato_json):
            assert r.status_code == 404, r.text
            assert r.headers["content-type"] == "application/problem+json"
        corpi = [{k: v for k, v in r.json().items() if k != "correlation_id"} for r in (diverso, malformato)]
        assert corpi[0] == corpi[1] and corpi[0]["code"] == "risorsa_non_disponibile"
        assert "non-un-uuid" not in malformato.text
        # Con il proprio tenant e un corpo non valido, il 422 di prima (positivo: il gestore non copre tutto).
        assert client.post(f"/api/v1/tenants/{t}/accounts", json={}).status_code == 422
    negati = [e for e in cattura.eventi if e.reason_code == "tenant_diverso"]
    assert len(negati) == 3 and all(e.tenant_ref == t and e.outcome == "negato" for e in negati)


def test_mc_tenant_diverso_con_json_malformato_404_con_audit_e_proprio_tenant_422() -> None:
    """m-c: con ticket valido e tenant del percorso diverso, 404 anche con corpo JSON malformato."""
    t, altro = uuid.uuid4(), uuid.uuid4()
    cattura = _Cattura()
    app = create_app(
        Settings(database_url=None, environment="test"),
        autorizzazione=_Identita(t),
        registro_audit=cattura,
    )
    intestazioni = {"Content-Type": "application/json"}
    with TestClient(app, headers={"Authorization": "Bearer t"}) as client:
        for metodo, url in (
            ("POST", f"/api/v1/tenants/{altro}/accounts"),
            ("PATCH", f"/api/v1/tenants/{altro}/accounts/{uuid.uuid4()}"),
            ("PUT", f"/api/v1/tenants/{altro}/accounts/{uuid.uuid4()}/permission-exceptions"),
            ("PUT", f"/api/v1/tenants/{altro}/accounts/{uuid.uuid4()}/delegations"),
        ):
            r = client.request(metodo, url, content=b"{rotto", headers=intestazioni)
            assert r.status_code == 404 and r.json()["code"] == "risorsa_non_disponibile", (url, r.text)
        # positivo: stesso corpo malformato sul proprio tenant, la validazione resta 422
        assert (
            client.post(f"/api/v1/tenants/{t}/accounts", content=b"{rotto", headers=intestazioni).status_code
            == 422
        )
    negati = [e for e in cattura.eventi if e.reason_code == "tenant_diverso"]
    assert len(negati) == 4 and all(e.tenant_ref == t and e.outcome == "negato" for e in negati)


def test_m1_il_parametro_tenant_id_resta_uuid_nel_contratto() -> None:
    schema = create_app(Settings(database_url=None, environment="test")).openapi()
    for percorso, operazioni in schema["paths"].items():
        if "{tenant_id}" not in percorso:
            continue
        for operazione in operazioni.values():
            tenant = [p for p in operazione["parameters"] if p["name"] == "tenant_id"]
            assert [(p["in"], p["required"], p["schema"]) for p in tenant] == [
                ("path", True, {"type": "string", "format": "uuid", "title": "Tenant Id"})
            ]


def test_422_problem_json_senza_valori() -> None:
    t = uuid.uuid4()
    segreto = "VALORE-SEGRETO-DA-NON-RIFLETTERE"
    with _client_422(t) as client:
        r = client.post(
            f"/api/v1/tenants/{t}/accounts",
            json={
                "username": segreto,
                "display_name": "",
                "role_code": segreto,
                "site_ids": [segreto],
                "x": 1,
            },
        )
    assert r.status_code == 422
    assert r.headers["content-type"] == "application/problem+json"
    corpo = r.json()
    assert corpo["code"] == "richiesta_non_valida" and corpo["status"] == 422
    campi = {(e["field"], e["code"]) for e in corpo["field_errors"]}
    assert ("display_name", "string_too_short") in campi
    assert ("sconosciuto", "extra_forbidden") in campi
    assert segreto not in r.text
    assert set(corpo) == {"type", "title", "status", "code", "correlation_id", "field_errors"}
    for e in corpo["field_errors"]:
        assert set(e) == {"field", "code"}


def test_422_nome_di_campo_ostile_non_si_riflette() -> None:
    t = uuid.uuid4()
    with _client_422(t) as client:
        r = client.post(f"/api/v1/tenants/{t}/accounts", json={"<script>alert(1)</script>": 1})
    assert r.status_code == 422
    assert "script" not in r.text


def test_nessuna_classe_di_prova_nei_sorgenti() -> None:
    """Gli autenticatori di prova vivono solo in tests/: in src/ nessuna classe `*Prova`."""
    trovate = [
        f"{p.name}:{n.name}"
        for p in SRC.rglob("*.py")
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
        if isinstance(n, ast.ClassDef) and n.name.endswith("Prova")
    ]
    assert trovate == []
