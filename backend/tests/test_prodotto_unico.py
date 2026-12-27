"""Prodotto unico completo (W-CFG-006; REQ-CFG-006, CA-CFG-006-01, TV-CFG-006; HCM-02:INT-16 parte M04).

Nessuna migrazione: il pacchetto e fatto di prove che impediscono di introdurre per errore moduli, piani,
livelli o interruttori di funzioni per azienda (HCM-02:1269-1274, BR-CFG-005).

- Contratto OpenAPI: nessuna rotta, schema, campo o valore che parli di moduli, piani, licenze, funzioni o
  posizione; le rotte del gestore piattaforma sono solo quelle note (attivazione, disattivazione, credenziali
  iniziali) e la richiesta di attivazione non accetta altro che codice, nome, prima sede e prima Direzione.
- Schema reale migrato: nessuna tabella o colonna con quei nomi; la tabella `tenant` ha solo le colonne note
  (una colonna nuova richiede di rileggere REQ-CFG-006 e aggiornare l'elenco).
- Due aziende attivate con W-CFG-001: stesse rotte e stessa base di permessi per ruolo, letta via API.
- Il blocco GPS non autorizzato resta: nessun interruttore di posizione per azienda qui; lato app la prova
  e `mobile/test/nessuna-posizione.test.ts` (permessi di posizione bloccati, nessuna libreria). GPS reale:
  SV-27.
Dati sintetici.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate, openapi
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Orologio
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, PWD_2
from tests.piattaforma_ambiente import Ambiente, Gp, nuovo_gp, svuota_piattaforma_di_prova

# Parole vietate negli identificatori (per parola intera, singolare o plurale, italiano e inglese). Non
# «location»: e il titolo del campo `loc` degli errori di validazione di FastAPI.
VIETATE = {
    "module", "modules", "modulo", "moduli",
    "feature", "features", "funzionalita", "flag", "flags", "toggle", "toggles", "interruttore",
    "plan", "plans", "piano", "piani", "tier", "tiers", "premium", "edition", "addon", "addons",
    "license", "licenses", "licenza", "licenze", "subscription", "subscriptions", "abbonamento",
    "entitlement", "entitlements", "commerciale",
    "gps", "geolocation", "geolocalizzazione", "geofence", "posizione", "latitude", "longitude",
}  # fmt: skip
# Interruttori: vietati salvo negli istanti (`enabled_at`, come `platform_totp.enabled_at`).
INTERRUTTORI = {"enabled", "disabled", "abilitato", "abilitata", "disabilitato", "disabilitata"}
ROTTE_PIATTAFORMA = {
    "/api/v1/platform/auth/login",
    "/api/v1/platform/auth/logout",
    "/api/v1/platform/auth/refresh",
    "/api/v1/platform/auth/totp/verify",
    "/api/v1/platform/tenants",
    "/api/v1/platform/tenants/{id}/activation",
    "/api/v1/platform/tenants/{id}/initial-credentials",
}
COLONNE_TENANT = {"id", "code", "name", "status", "status_changed_at", "creato_il", "access_revision"}


def parole(nome: str) -> set[str]:
    """Parole di un identificatore: snake_case, kebab-case, camelCase, percorsi e punti."""
    spezzato = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", nome)
    return {p.lower() for p in re.split(r"[^A-Za-z0-9]+", spezzato) if p}


def identificatori(nodo: Any) -> Iterator[str]:
    """Chiavi e valori di `enum`, `const`, `title`, `name` e `operationId` (non le descrizioni)."""
    if isinstance(nodo, dict):
        for k, v in nodo.items():
            yield str(k)
            if k in ("title", "operationId", "const", "name") and isinstance(v, str):
                yield v
            elif k == "enum" and isinstance(v, list):
                yield from (x for x in v if isinstance(x, str))
            elif k not in ("description", "summary", "example", "examples"):
                yield from identificatori(v)
    elif isinstance(nodo, list):
        for x in nodo:
            yield from identificatori(x)


def vietati(nomi: Iterator[str] | list[str]) -> list[str]:
    return sorted(
        {n for n in nomi if parole(n) & VIETATE or (parole(n) & INTERRUTTORI and not n.endswith("_at"))}
    )


# =============================== contratto ===============================


def test_il_filtro_delle_parole_riconosce_i_nomi_vietati() -> None:
    # controllo positivo: il filtro trova davvero quello che deve vietare
    trovati = [
        "/api/v1/x/modules",
        "feature_flag",
        "gps-enabled",
        "moduli_attivi",
        "tenantPlan",
        "visite_enabled",
    ]
    assert vietati(list(reversed(trovati))) == trovati
    assert (
        vietati(["platform", "explanation", "site_ids", "permission_key", "displayName", "enabled_at"]) == []
    )


def test_tv_cfg_006_il_contratto_non_ha_moduli_piani_ne_interruttori() -> None:
    spec = openapi.contract()
    assert vietati(list(spec["paths"])) == []
    assert vietati(identificatori(spec["components"])) == []
    assert vietati(identificatori(spec["paths"])) == []


def test_il_gestore_piattaforma_ha_solo_le_rotte_note_e_nessuna_per_le_funzioni() -> None:
    spec = openapi.contract()
    assert {p for p in spec["paths"] if p.startswith("/api/v1/platform")} == ROTTE_PIATTAFORMA
    corpo = spec["paths"]["/api/v1/platform/tenants"]["post"]["requestBody"]["content"]
    rif = corpo["application/json"]["schema"]["$ref"].rsplit("/", 1)[-1]
    schema = spec["components"]["schemas"][rif]
    assert set(schema["properties"]) == {"code", "name", "first_site", "first_director"}
    assert schema.get("additionalProperties") is False  # campi in piu rifiutati (extra="forbid")


# =============================== schema reale ===============================


@pytest.mark.db
def test_tv_cfg_006_lo_schema_non_ha_tabelle_o_colonne_di_funzioni(owner_dsn: str) -> None:
    migrate.run(owner_dsn, "upgrade", "head")
    try:
        with psycopg.connect(owner_dsn) as c:
            colonne = c.execute(
                "SELECT table_name, column_name FROM information_schema.columns WHERE table_schema = 'public'"
            ).fetchall()
            tipi = c.execute(
                "SELECT t.typname, e.enumlabel FROM pg_enum e JOIN pg_type t ON t.oid = e.enumtypid"
            ).fetchall()
            vincoli = c.execute(
                "SELECT conname FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace "
                "WHERE n.nspname = 'public'"
            ).fetchall()
    finally:
        migrate.run(owner_dsn, "downgrade", "base")
    assert colonne, "schema vuoto: la migrazione non e stata applicata"
    tabelle = {t for t, _ in colonne}
    assert vietati(list(tabelle)) == []
    assert vietati([f"{t}.{col}" for t, col in colonne]) == []
    assert vietati([x for riga in tipi for x in riga]) == []
    assert vietati([n for (n,) in vincoli]) == []
    assert {col for t, col in colonne if t == "tenant"} == COLONNE_TENANT


# =============================== due aziende ===============================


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


@pytest.fixture
def gp(amb: Ambiente) -> Gp:
    return nuovo_gp(amb.owner)


def _direzione(amb: Ambiente, azienda: dict[str, Any], pw: str) -> dict[str, str]:
    """Primo accesso della Direzione con la password temporanea e cambio obbligatorio: intestazioni."""
    d = azienda["first_director"]
    credenziali = {"username": d["username"], "password": d["temporary_password"]}
    r = amb.client.post("/api/v1/auth/login", json={"company_code": azienda["code"], **credenziali})
    assert r.status_code == 200, r.text
    c = amb.client.post(
        "/api/v1/auth/password/initial-change", json={"challenge": r.json()["challenge"], "new_password": pw}
    )
    assert c.status_code == 200, c.text
    return amb.intest(c.json()["ticket"])


def _aziende(amb: Ambiente) -> int:
    with psycopg.connect(amb.owner) as c:
        riga = c.execute("SELECT count(*) FROM tenant").fetchone()
    assert riga is not None
    return int(riga[0])


def _esiti_rotte_d_azienda(amb: Ambiente, tenant: str, h: dict[str, str]) -> list[tuple[str, int]]:
    """Esito di ogni GET d'azienda senza altri parametri di percorso (elenchi, profilo, sessioni)."""
    esiti = []
    for percorso, operazioni in sorted(openapi.contract()["paths"].items()):
        if "get" not in operazioni or "/platform" in percorso or not percorso.startswith("/api/v1/"):
            continue
        if re.findall(r"\{(\w+)\}", percorso) not in ([], ["tenant_id"]):
            continue
        r = amb.client.get(percorso.replace("{tenant_id}", tenant), headers=h)
        esiti.append((percorso, r.status_code))
    return esiti


@pytest.mark.db
def test_tv_cfg_006_due_aziende_attivate_hanno_lo_stesso_prodotto(amb: Ambiente, gp: Gp) -> None:
    s = amb.sessione(gp)
    aziende = []
    for _ in range(2):
        r = amb.attiva(s["ticket"], f"az-{uuid.uuid4().hex[:10]}")
        assert r.status_code == 201, r.text
        aziende.append(r.json())
    a, b = aziende
    assert a["id"] != b["id"]
    # la richiesta di attivazione non accetta piani, moduli o interruttori: 422 senza effetti
    prima = _aziende(amb)
    for extra in ({"modules": ["visite"]}, {"plan": "premium"}, {"gps_enabled": True}):
        rifiuto = amb.attiva(s["ticket"], f"az-{uuid.uuid4().hex[:10]}", **extra)
        assert rifiuto.status_code == 422, (extra, rifiuto.text)
    assert _aziende(amb) == prima
    # la base dei permessi della Direzione e la stessa nelle due aziende (a meno degli id di sede)
    basi, esiti = [], []
    for az, pw in ((a, PWD), (b, PWD_2)):
        h = _direzione(amb, az, pw)
        esiti.append(_esiti_rotte_d_azienda(amb, az["id"], h))
        me = amb.client.get("/api/v1/me", headers=h)
        assert me.status_code == 200, me.text
        assert me.json()["role"] == "direzione"
        account = me.json()["account_id"]
        r = amb.client.get(f"/api/v1/tenants/{az['id']}/accounts/{account}/permissions", headers=h)
        assert r.status_code == 200, r.text
        vista = r.json()
        assert vista["exceptions"] == [] and vista["delegations"] == []
        sede = az["first_site"]["id"]
        voci = []
        for v in vista["baseline"]:
            assert set(v["site_ids"]) <= {sede}  # solo la propria sede, mai quella dell'altra azienda
            voci.append(
                (v["permission_key"], tuple(v["per"]), v["value"], v["delegable"], bool(v["site_ids"]))
            )
        assert voci, "base dei permessi vuota"
        basi.append(sorted(voci))
    assert basi[0] == basi[1]
    # le stesse rotte d'azienda rispondono allo stesso modo alle due Direzioni (nessun blocco per azienda)
    assert esiti[0] and esiti[0] == esiti[1]
    # 422: rotte che chiedono parametri obbligatori (stesso esito nelle due aziende), mai 403 o 404
    # unica eccezione (W-CFG-005): il logo di un'azienda nuova non c'e ancora, 404 identico nelle due aziende
    logo = "/api/v1/tenants/{tenant_id}/branding/logo"
    # M08 ondata 5: letture della sola app dell'Operatore: 403 per il ruolo, identico nelle due aziende
    solo_operatore = {
        "/api/v1/me/notifications",
        "/api/v1/me/announcements",
        "/api/v1/me/chat/search",
        "/api/v1/me/conversations",
        "/api/v1/me/profile",
    }
    assert {(p, s) for p, s in esiti[0] if p in solo_operatore} == {(p, 403) for p in solo_operatore}
    altre = {stato for percorso, stato in esiti[0] if percorso not in {logo, *solo_operatore}}
    assert altre <= {200, 422}, esiti[0]
    assert [stato for percorso, stato in esiti[0] if percorso == logo] == [404]
