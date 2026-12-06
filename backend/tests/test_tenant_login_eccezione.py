"""Eccezioni DEC-35 e DEC-37 al "tenant solo dall'identita": un solo campo, due sole rotte (W-SEC-003/005).

Il codice azienda e ammesso SOLO nel corpo di `POST /api/v1/auth/login` (DEC-35) e di `POST
/api/v1/auth/recovery/start` (DEC-37), sempre come `company_code`. Questo test legge il
contratto OpenAPI dell'app vera, risolve i `$ref`, e verifica che in TUTTE le altre rotte (pubbliche o no) non
compaia alcun parametro (percorso, query, header, cookie) o campo del corpo che indichi un'azienda, tranne il
parametro di percorso `tenant_id` delle rotte sotto `/api/v1/tenants/{tenant_id}` (DEC-31: confrontato con
l'identita, mai usato come identita). Poi prova a runtime che le rotte pubbliche di accesso rifiutano un campo
d'azienda in piu (422) e che il login non si lascia dirigere da query o intestazioni. Senza database.
"""

from __future__ import annotations

import re
import uuid
from typing import Any

from fastapi.testclient import TestClient

from hcm_backend.config import Settings
from hcm_backend.main import create_app

NOME_TENANT = re.compile(r"tenant|azienda|company", re.IGNORECASE)
ECCEZIONE = ("post", "/api/v1/auth/login", "body", "company_code")  # DEC-35
ECCEZIONE_RECUPERO = ("post", "/api/v1/auth/recovery/start", "body", "company_code")  # DEC-37
ECCEZIONI = {ECCEZIONE, ECCEZIONE_RECUPERO}  # e nessun'altra: `recovery/complete` compresa
METODI = {"get", "post", "put", "patch", "delete"}


def app() -> Any:
    return create_app(Settings(database_url=None, environment="dev"))


def risolvi(schema: dict[str, Any], radice: dict[str, Any]) -> dict[str, Any]:
    while "$ref" in schema:
        nodo: Any = radice
        for parte in schema["$ref"].removeprefix("#/").split("/"):
            nodo = nodo[parte]
        schema = nodo
    return schema


def campi_corpo(
    schema: dict[str, Any], radice: dict[str, Any], visti: frozenset[str] = frozenset()
) -> set[str]:
    """Nomi dei campi di un corpo, anche annidati (oggetti, liste, anyOf)."""
    chiave = schema.get("$ref", "")
    if chiave in visti:
        return set()
    schema = risolvi(schema, radice)
    nomi: set[str] = set()
    for nome, sotto in schema.get("properties", {}).items():
        nomi.add(nome)
        nomi |= campi_corpo(sotto, radice, visti | {chiave})
    for sotto in (*schema.get("anyOf", []), *schema.get("allOf", []), *schema.get("oneOf", [])):
        nomi |= campi_corpo(sotto, radice, visti | {chiave})
    if "items" in schema:
        nomi |= campi_corpo(schema["items"], radice, visti | {chiave})
    return nomi


def ingressi_d_azienda() -> set[tuple[str, str, str, str]]:
    """(metodo, percorso, dove, nome) di ogni ingresso che sembra un'azienda, esclusi i parametri di percorso
    `tenant_id` delle rotte tenant (DEC-31)."""
    contratto = app().openapi()
    trovati: set[tuple[str, str, str, str]] = set()
    for percorso, voci in contratto["paths"].items():
        for metodo, op in voci.items():
            if metodo not in METODI:
                continue
            for p in op.get("parameters", []):
                if NOME_TENANT.search(p["name"]):
                    if (
                        p["in"] == "path"
                        and p["name"] == "tenant_id"
                        and percorso.startswith("/api/v1/tenants/{tenant_id}")
                    ):
                        continue
                    trovati.add((metodo, percorso, p["in"], p["name"]))
            corpo = op.get("requestBody", {}).get("content", {})
            for contenuto in corpo.values():
                for nome in campi_corpo(contenuto.get("schema", {}), contratto):
                    if NOME_TENANT.search(nome):
                        trovati.add((metodo, percorso, "body", nome))
    return trovati


def test_solo_il_login_e_l_avvio_del_recupero_accettano_un_codice_d_azienda() -> None:
    assert ingressi_d_azienda() == ECCEZIONI


def test_il_controllo_dinamico_e_esso_stesso_provato() -> None:
    """Su un contratto con un campo d'azienda in piu il controllo lo trova."""
    radice = {
        "components": {"schemas": {"X": {"properties": {"inner": {"$ref": "#/components/schemas/Y"}}}}},
    }
    radice["components"]["schemas"]["Y"] = {"properties": {"azienda_id": {"type": "string"}}}
    assert campi_corpo({"$ref": "#/components/schemas/X"}, radice) == {"inner", "azienda_id"}


def test_le_rotte_pubbliche_di_accesso_rifiutano_campi_d_azienda_in_piu() -> None:
    client = TestClient(app())
    corpi = {
        "/api/v1/auth/totp/verify": {"challenge": "A" * 86, "code": "123456"},
        "/api/v1/auth/password/initial-change": {"challenge": "A" * 86, "new_password": "x"},
        # W-SEC-005: nemmeno il completamento del recupero o la verifica dell'email accettano un'azienda
        "/api/v1/auth/recovery/complete": {"token": "A" * 86, "new_password": "x"},
        "/api/v1/me/email/verification/complete": {"token": "A" * 86},
    }
    for percorso, corpo in corpi.items():
        for extra in ({"company_code": "x"}, {"tenant_id": str(uuid.uuid4())}, {"azienda": "x"}):
            r = client.post(percorso, json={**corpo, **extra})
            assert r.status_code == 422, (percorso, extra)
            assert "field_errors" in r.json()


def test_il_login_con_un_campo_in_piu_o_senza_codice_e_422() -> None:
    client = TestClient(app())
    base = {"company_code": "x", "username": "u", "password": "p"}
    assert client.post("/api/v1/auth/login", json={**base, "tenant_id": str(uuid.uuid4())}).status_code == 422
    assert client.post("/api/v1/auth/login", json={"username": "u", "password": "p"}).status_code == 422
    # positivo: la forma valida arriva al servizio (non configurato in questo ambiente senza chiavi: 503)
    assert client.post("/api/v1/auth/login", json=base).status_code == 503


def test_l_avvio_del_recupero_con_un_campo_in_piu_o_senza_codice_e_422() -> None:
    client = TestClient(app())
    base = {"company_code": "x", "email": "a@esempio.test"}
    for extra in ({"tenant_id": str(uuid.uuid4())}, {"azienda": "x"}, {"company": "x"}, {"username": "u"}):
        r = client.post("/api/v1/auth/recovery/start", json={**base, **extra})
        assert r.status_code == 422, extra
        assert {e["field"] for e in r.json()["field_errors"]} == {"sconosciuto"}, (
            "mai il nome scelto dal client"
        )
    assert client.post("/api/v1/auth/recovery/start", json={"email": "a@esempio.test"}).status_code == 422
    assert client.post("/api/v1/auth/recovery/start", json={"company_code": "x"}).status_code == 422
    # positivo: la forma valida arriva al servizio (non configurato in questo ambiente: 503)
    assert client.post("/api/v1/auth/recovery/start", json=base).status_code == 503


def test_l_avvio_del_recupero_non_si_lascia_dirigere_da_query_o_intestazioni() -> None:
    client = TestClient(app())
    base = {"company_code": "x", "email": "a@esempio.test"}
    r = client.post(
        "/api/v1/auth/recovery/start?tenant_id=" + str(uuid.uuid4()) + "&company_code=altra",
        json=base,
        headers={"X-Tenant-Id": str(uuid.uuid4()), "X-Company-Code": "altra"},
    )
    assert r.status_code == 503, "parametri e intestazioni d'azienda ignorati: conta solo il corpo"
