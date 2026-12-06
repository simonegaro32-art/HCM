"""Suite negativa cross-tenant (CA-ARC-005-01; HCM-14 TST-019: ST-01, ST-03, ST-10, SV-04, SV-14;
HCM-05 ARCH-VAL-005 e ARCH-VAL-015).

Due aziende sintetiche (generatore di `tests/fixtures/`) con sedi, risorse e testi omonimi. Ogni prova
negativa ha il suo controllo positivo: il tenant giusto ottiene i propri dati, quello sbagliato nulla.
Percorsi coperti: database (ruolo runtime reale), API con autenticatore di prova lato server, code e job
(messaggio alterato), oggetti e link firmati, cache, outbox e WebSocket, adattatore push finto, pool di
connessioni riusato dopo rollback ed errore. L'autenticazione di sessione reale arriva con W-SEC-004:
oggi l'API si prova con un autenticatore di prova che vive solo sul server.
"""

from __future__ import annotations

import asyncio
import json
import re
import uuid
from collections.abc import Awaitable, Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, cast

import psycopg
import pytest
from fastapi.testclient import TestClient
from kombu.connection import Connection
from kombu.entity import Queue
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from starlette.websockets import WebSocket, WebSocketDisconnect

from hcm_backend import allegati as al
from hcm_backend import contesto, db, integrazioni, integrity, jobs, migrate, realtime
from hcm_backend.cache import CacheLocale, Evento
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.conftest import BROKER_URL, carica_aziende, nuovo_tenant
from tests.test_allegati import PDF, SEGRETO, ArchivioMemoria, ScannerFinto

T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
H = timedelta(hours=1)
SRC = Path(__file__).resolve().parents[1] / "src" / "hcm_backend"
db_ = pytest.mark.db


@dataclass
class Mondo:
    """Due aziende sintetiche e i loro dati nel database di prova."""

    dsn: str
    maint: str
    dataset: Any
    eventi: dict[str, list[integrity.Prenotazione]] = field(default_factory=dict)

    @property
    def a(self) -> uuid.UUID:
        return cast(uuid.UUID, self.dataset.azienda("alfa").id)

    @property
    def b(self) -> uuid.UUID:
        return cast(uuid.UUID, self.dataset.azienda("beta").id)

    def risorsa(self, code: str, n: int = 0) -> uuid.UUID:
        return cast(uuid.UUID, self.dataset.azienda(code).risorse[n].id)


def esegui[R](dsn: str, fn: Callable[[AsyncEngine], Awaitable[R]]) -> R:
    async def go() -> R:
        engine = db.make_engine(dsn)
        try:
            return await fn(engine)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def conferma(dsn: str, tenant: uuid.UUID, ore: int) -> integrity.Prenotazione:
    async def una(engine: AsyncEngine) -> integrity.Prenotazione:
        return await integrity.conferma(engine, tenant, uuid.uuid4(), T0 + ore * H, T0 + (ore + 1) * H)

    return esegui(dsn, una)


@pytest.fixture(scope="module")
def mondo(owner_dsn: str, app_dsn: str, maint_dsn: str) -> Iterator[Mondo]:
    migrate.run(owner_dsn, "upgrade", "head")
    m = Mondo(app_dsn, maint_dsn, carica_aziende(owner_dsn))

    async def prenota(engine: Any) -> None:
        # Alfa 2 conferme, Beta 3, sulla stessa fascia oraria e con risorse omonime: contare mescolerebbe.
        for code, ore in (("alfa", (0, 2)), ("beta", (0, 1, 2))):
            tenant = m.dataset.azienda(code).id
            m.eventi[code] = [
                await integrity.conferma(engine, tenant, m.risorsa(code), T0 + o * H, T0 + (o + 1) * H)
                for o in ore
            ]

    esegui(app_dsn, prenota)
    yield m
    migrate.run(owner_dsn, "downgrade", "base")


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None) -> Iterator[psycopg.Connection[Any]]:
    """Connessione del ruolo indicato, una transazione con (o senza) contesto tenant."""
    with psycopg.connect(dsn) as conn:
        if tenant is not None:
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield conn


def scalare(conn: psycopg.Connection[Any], sql: Any, *args: Any) -> Any:
    riga = conn.execute(sql, args).fetchone()
    assert riga is not None
    return riga[0]


# =============================== database (ST-01, ST-03, SV-04, ARCH-VAL-005) ======================


@db_
def test_db_ogni_azienda_vede_solo_le_proprie_righe(mondo: Mondo) -> None:
    for propria, altra in ((mondo.a, mondo.b), (mondo.b, mondo.a)):
        with come(mondo.dsn, propria) as c:
            assert scalare(c, "SELECT count(*) FROM site") == 2, "positivo: le proprie sedi"
            assert scalare(c, "SELECT count(*) FROM site WHERE tenant_id = %s", altra) == 0
            assert scalare(c, "SELECT count(*) FROM tenant") == 1, (
                "il registro mostra solo la propria azienda"
            )
            assert scalare(c, "SELECT id FROM tenant") == propria
            assert scalare(c, "SELECT count(*) FROM tenant WHERE id = %s", altra) == 0


@db_
def test_db_omonimi_non_si_confondono(mondo: Mondo) -> None:
    with come(mondo.dsn, mondo.a) as c:
        nomi_a = {r[0] for r in c.execute("SELECT name FROM site")}
        ids_a = {r[0] for r in c.execute("SELECT id FROM site")}
    with come(mondo.dsn, mondo.b) as c:
        nomi_b = {r[0] for r in c.execute("SELECT name FROM site")}
        ids_b = {r[0] for r in c.execute("SELECT id FROM site")}
    assert nomi_a == nomi_b == {"Sede Centro", "Sede Nord"}, "omonimie volute"
    assert ids_a.isdisjoint(ids_b) and len(ids_a) == len(ids_b) == 2


@db_
def test_db_scrittura_cross_tenant_negata(mondo: Mondo) -> None:
    sede_b = mondo.dataset.azienda("beta").sedi[0].id
    with come(mondo.dsn, mondo.a) as c:
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute("INSERT INTO site (tenant_id, code, name) VALUES (%s, 'X9', 'intrusa')", (mondo.b,))
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute("UPDATE site SET tenant_id = %s WHERE code = 'S1'", (mondo.b,))  # spostare una riga
        assert c.execute("UPDATE site SET name = 'x' WHERE id = %s", (sede_b,)).rowcount == 0
        assert c.execute("DELETE FROM site WHERE id = %s", (sede_b,)).rowcount == 0
        assert c.execute("UPDATE site SET name = 'Sede Centro' WHERE code = 'S1'").rowcount == 1, "positivo"
    with come(mondo.dsn, mondo.b) as c:
        assert scalare(c, "SELECT count(*) FROM site WHERE name = 'x' OR code = 'X9'") == 0
        assert scalare(c, "SELECT count(*) FROM site") == 2


@db_
def test_db_senza_contesto_o_con_contesto_invalido_si_chiude(mondo: Mondo) -> None:
    with come(mondo.dsn, None) as c:
        assert scalare(c, "SELECT count(*) FROM site") == 0
        assert scalare(c, "SELECT count(*) FROM tec_outbox") == 0
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute("INSERT INTO site (tenant_id, code, name) VALUES (%s, 'Z', 'z')", (mondo.a,))
    with come(mondo.dsn, None) as c:
        c.execute("SELECT set_config('hcm.tenant_id', '', true)")
        assert scalare(c, "SELECT count(*) FROM site") == 0
    with come(mondo.dsn, None) as c:
        c.execute("SELECT set_config('hcm.tenant_id', 'non-un-uuid', true)")
        with pytest.raises(psycopg.errors.DataError):  # fail closed: errore, non "tutte le righe"
            c.execute("SELECT count(*) FROM site")


@db_
def test_db_registro_aziende_in_sola_lettura_per_il_runtime(mondo: Mondo) -> None:
    for sql in (
        "INSERT INTO tenant (code, name) VALUES ('intrusa', 'x')",
        "UPDATE tenant SET name = 'x'",
        "DELETE FROM tenant",
        "TRUNCATE tenant",
    ):
        with come(mondo.dsn, mondo.a) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)


@db_
def test_db_fk_composta_vieta_riferimenti_fra_aziende(mondo: Mondo) -> None:
    """DAT-003: l'indice di un allegato di Beta non può essere agganciato da Alfa (l'RI bypassa la RLS)."""
    allegato_b = uuid.uuid4()
    with come(mondo.dsn, mondo.b) as c:
        c.execute(
            "INSERT INTO tec_allegato (id, tenant_id, tipo_mime, dimensione, sha256) "
            "VALUES (%s, %s, 'text/plain', 1, 'x')",
            (allegato_b, mondo.b),
        )
    with come(mondo.dsn, mondo.a) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(
            "INSERT INTO tec_indice_allegato (allegato_id, tenant_id, testo) VALUES (%s, %s, 'x')",
            (allegato_b, mondo.a),
        )
    with come(mondo.dsn, mondo.b) as c:  # positivo: Beta lo può fare
        c.execute(
            "INSERT INTO tec_indice_allegato (allegato_id, tenant_id, testo) VALUES (%s, %s, 'x')",
            (allegato_b, mondo.b),
        )


@db_
def test_db_tenant_inesistente_rifiutato_dalla_fk(mondo: Mondo) -> None:
    ignoto = uuid.uuid4()
    with come(mondo.dsn, ignoto) as c, pytest.raises(psycopg.errors.ForeignKeyViolation):
        c.execute(
            "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload) VALUES (%s, 'x', %s, '{}')",
            (ignoto, uuid.uuid4()),
        )


@db_
def test_db_prenotazioni_e_outbox_isolate_con_risorse_omonime(mondo: Mondo) -> None:
    for code, attese in (("alfa", 2), ("beta", 3)):
        tenant = mondo.dataset.azienda(code).id
        with come(mondo.dsn, tenant) as c:
            assert scalare(c, "SELECT count(*) FROM tec_prenotazione") == attese
            assert (
                scalare(c, "SELECT count(*) FROM tec_outbox WHERE tipo = 'prenotazione.confermata'") == attese
            )
            assert scalare(c, "SELECT count(DISTINCT tenant_id) FROM tec_prenotazione") == 1


# =============================== API con autenticatore di prova lato server (ST-01, API-002/004) ====


@dataclass
class AutenticatoreProva:
    """Vive sul server: associa ticket a sessioni (e quindi al tenant). Il client non dichiara il tenant."""

    tickets: dict[str, realtime.Sessione] = field(default_factory=dict)
    ambiti: dict[str, set[str]] = field(default_factory=dict)

    def emetti(self, tenant: uuid.UUID, ambiti: set[str] | None = None) -> str:
        sessione = realtime.Sessione(uuid.uuid4().hex, tenant, da_ticket=False)
        ticket = uuid.uuid4().hex
        self.tickets[ticket] = sessione
        self.ambiti[sessione.id] = {"tenant"} if ambiti is None else set(ambiti)
        return ticket

    def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
        return self.tickets.get(ticket)

    def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
        return ambito in self.ambiti.get(sessione.id, set())


@dataclass
class Api:
    client: TestClient
    auth: AutenticatoreProva
    allegati: al.Allegati
    archivio: ArchivioMemoria


@pytest.fixture
def api(mondo: Mondo) -> Iterator[Api]:
    auth, archivio = AutenticatoreProva(), ArchivioMemoria()
    servizio = al.Allegati(mondo.dsn, archivio, ScannerFinto(), SEGRETO)
    app = create_app(
        Settings(database_url=mondo.dsn, environment="test"), autorizzazione=auth, allegati=servizio
    )
    with TestClient(app) as client:
        yield Api(client, auth, servizio, archivio)


def senza_correlazione(corpo: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in corpo.items() if k != "correlation_id"}


@db_
def test_api_il_tenant_viene_dalla_sessione_non_dal_client(mondo: Mondo, api: Api) -> None:
    ticket_a, ticket_b = api.auth.emetti(mondo.a), api.auth.emetti(mondo.b)
    url = "/api/v1/eventi"
    attesi = {
        "alfa": {str(p.id) for p in mondo.eventi["alfa"]},
        "beta": {str(p.id) for p in mondo.eventi["beta"]},
    }

    def aggregati(ticket: str, **extra: Any) -> set[str]:
        r = api.client.get(
            url,
            params={"ambito": "tenant", "dopo": 0, **extra.get("params", {})},
            headers={"Authorization": f"Bearer {ticket}", **extra.get("headers", {})},
        )
        assert r.status_code == 200
        return {e["aggregate_id"] for e in r.json()["eventi"]}

    assert aggregati(ticket_a) == attesi["alfa"] and aggregati(ticket_b) == attesi["beta"]
    # Un tenant dichiarato dal client (parametro, intestazione) non cambia nulla.
    ostile = {
        "params": {"tenant_id": str(mondo.b), "t": str(mondo.b)},
        "headers": {"X-Tenant-Id": str(mondo.b)},
    }
    assert aggregati(ticket_a, **ostile) == attesi["alfa"]
    assert attesi["alfa"].isdisjoint(attesi["beta"])


@db_
def test_api_errori_uniformi_problem_json(mondo: Mondo, api: Api) -> None:
    anonimo = api.client.get("/api/v1/eventi", params={"ambito": "tenant", "dopo": 0})
    assert anonimo.status_code == 401
    falso = api.client.get(
        "/api/v1/eventi",
        params={"ambito": "tenant", "dopo": 0},
        headers={"Authorization": f"Bearer {mondo.b}"},  # un id azienda non è un ticket
    )
    for risposta in (anonimo, falso):
        assert risposta.headers["content-type"] == "application/problem+json"
        corpo = risposta.json()
        assert set(corpo) == {"type", "title", "status", "code", "correlation_id"}
        assert corpo["code"] == "non_autenticato" and corpo["status"] == 401
        assert corpo["correlation_id"] == risposta.headers["x-correlation-id"]
    assert senza_correlazione(anonimo.json()) == senza_correlazione(falso.json()), "stessa risposta"
    # Ambito non concesso: 403 uniforme, nessun dettaglio.
    ticket = api.auth.emetti(mondo.a, set())
    vietato = api.client.get(
        "/api/v1/eventi",
        params={"ambito": "tenant", "dopo": 0},
        headers={"Authorization": f"Bearer {ticket}"},
    )
    assert vietato.status_code == 403 and vietato.json()["code"] == "non_consentito"
    # Il correlation ID inviato (valido) torna nell'errore.
    cid = "richiesta-prova-0001"
    eco = api.client.get("/api/v1/eventi/inesistente", headers={"X-Correlation-ID": cid})
    assert eco.status_code == 404 and eco.json()["correlation_id"] == cid


@db_
def test_api_allegato_altrui_e_inesistente_hanno_la_stessa_risposta(mondo: Mondo, api: Api) -> None:
    s = api.allegati
    a_id = s.carica(mondo.a, "application/pdf", PDF)
    b_id = s.carica(mondo.b, "application/pdf", PDF)
    assert s.scansiona(mondo.a, a_id) == s.scansiona(mondo.b, b_id) == "pulito"
    url = "/api/v1/allegati/{}/contenuto"

    def scarica(tenant: uuid.UUID, allegato: uuid.UUID, **mod: Any) -> Any:
        link = s.link(tenant, allegato)
        return api.client.get(url.format(allegato), params={**link.query(), **mod})

    assert scarica(mondo.a, a_id).content == PDF, "positivo"
    # Link firmato dal server per (Alfa, allegato di Beta): la RLS lo nasconde, come se non esistesse.
    altrui, inesistente = scarica(mondo.a, b_id), scarica(mondo.a, uuid.uuid4())
    assert altrui.status_code == inesistente.status_code == 404
    assert altrui.headers["content-type"] == "application/problem+json"
    assert senza_correlazione(altrui.json()) == senza_correlazione(inesistente.json())
    assert altrui.json()["code"] == "risorsa_non_disponibile"
    assert str(b_id) not in altrui.text and str(mondo.b) not in altrui.text
    # Link alterato (altro tenant o altro allegato con la firma di Alfa): firma non valida, 403 uniforme.
    link_a = s.link(mondo.a, a_id)
    for alterazione in (
        api.client.get(url.format(a_id), params={**link_a.query(), "t": str(mondo.b)}),
        api.client.get(url.format(b_id), params=link_a.query()),
    ):
        assert alterazione.status_code == 403
        assert alterazione.json()["code"] == "link_non_valido"
        assert alterazione.headers["content-type"] == "application/problem+json"
    assert b_id != a_id and PDF not in alterazione.content


@db_
def test_api_websocket_recupero_solo_del_proprio_tenant(mondo: Mondo, api: Api) -> None:
    ticket = api.auth.emetti(mondo.b)
    attesi = {str(p.id) for p in mondo.eventi["beta"]}
    with api.client.websocket_connect("/api/v1/ws", headers={"Authorization": f"Bearer {ticket}"}) as ws:
        ws.send_json({"tipo": "subscribe", "ambito": "tenant", "dopo": 0})
        assert ws.receive_json() == {"kind": "subscribed", "ambito": "tenant"}
        visti = {ws.receive_json()["aggregate_id"] for _ in attesi}
        assert visti == attesi
        ws.send_json({"tipo": "subscribe", "ambito": "non-concesso", "dopo": 0})
        assert ws.receive_json() == {"kind": "error", "codice": "sottoscrizione_rifiutata"}
    with (
        pytest.raises(WebSocketDisconnect),
        api.client.websocket_connect("/api/v1/ws", headers={"Authorization": f"Bearer {mondo.a}"}),
    ):
        pass  # un identificativo d'azienda non è un ticket


def test_api_nessun_parametro_o_corpo_dichiara_il_tenant() -> None:
    """API-002: il contratto non espone un tenant dichiarabile dal client, salvo `t` del link firmato.

    Eccezione (DEC-31, HCM-08 API-002: `T` = `/tenants/{tenant_id}`): `tenant_id` come parametro di percorso,
    obbligatorio, di formato uuid, una sola volta e solo nel prefisso `/api/v1/tenants/{tenant_id}/`.
    Il server lo confronta con l'identita (diverso: 404) e non lo usa mai per scegliere il contesto.
    Resta vietato come query, intestazione, cookie, corpo, proprieta di uno schema e altrove; restano vietati
    `tenant`, `azienda`, `company`, `x-tenant-id` ovunque.
    """
    spec = create_app(Settings(database_url=None, environment="contract")).openapi()
    vietati = {"tenant", "tenant_id", "azienda", "company", "x-tenant-id"}
    prefisso = "/api/v1/tenants/{tenant_id}/"
    for percorso, operazioni in spec["paths"].items():
        parametri_percorso = operazioni.get("parameters", [])
        for metodo, op in operazioni.items():
            if metodo == "parameters":
                continue
            for p in [*parametri_percorso, *op.get("parameters", [])]:
                if p["name"].lower() in vietati:
                    ammesso = (
                        p["name"] == "tenant_id"
                        and p["in"] == "path"
                        and p.get("required") is True
                        and p["schema"].get("format") == "uuid"
                        and percorso.startswith(prefisso)
                        and percorso.count("{tenant_id}") == 1
                    )
                    if not ammesso:
                        pytest.fail(f"{percorso}: parametro tenant dichiarabile ({p['name']} in {p['in']})")
                if p["name"] == "t":
                    nomi = {q["name"] for q in op["parameters"]}
                    assert {"firma", "scade"} <= nomi, "`t` ammesso solo con firma HMAC del server"
            # Il segmento {tenant_id} nel percorso richiede il parametro dichiarato, e viceversa.
            dichiara = any(p["name"] == "tenant_id" for p in [*parametri_percorso, *op.get("parameters", [])])
            assert dichiara == ("{tenant_id}" in percorso), f"{percorso}: parametro e segmento non coincidono"
        if "{tenant_id}" in percorso:
            assert percorso.startswith(prefisso) and percorso.count("{tenant_id}") == 1, percorso
    # DEC-40: eccezione nominata, solo in USCITA. `ProfiloPubblico` (risposta di GET /me) mostra
    # la propria azienda con `tenant_id` e `tenant_name`; lo schema non deve mai comparire in un
    # corpo di richiesta o in un parametro.
    solo_uscita = {"ProfiloPubblico": {"tenant_id", "tenant_name"}}
    for operazioni in spec["paths"].values():
        for metodo, op in operazioni.items():
            if metodo == "parameters":
                continue
            ingresso = json.dumps([op.get("requestBody", {}), op.get("parameters", [])])
            for nome in solo_uscita:
                riferimento = f'#/components/schemas/{nome}"'
                assert riferimento not in ingresso, f"{nome}: DEC-40 ammesso solo in uscita"
    for nome, schema in spec.get("components", {}).get("schemas", {}).items():
        proprieta = set(schema.get("properties", {})) - solo_uscita.get(nome, set())
        assert not vietati & proprieta, f"{nome}: tenant nel corpo"


def test_un_solo_punto_imposta_il_contesto_tenant() -> None:
    """L'helper `contesto` è l'unico a scrivere `hcm.tenant_id`: nessun set_config sparso nei moduli."""
    fuori = [
        p.name
        for p in SRC.glob("*.py")
        if p.name != "contesto.py"
        and re.search(r"set_config\s*\(\s*['\"]hcm\.tenant_id", p.read_text("utf-8"))
    ]
    assert fuori == []
    for modulo in ("integrity", "jobs", "realtime", "allegati"):
        assert "contesto." in (SRC / f"{modulo}.py").read_text("utf-8"), modulo


# =============================== code e job (ST-10, ARCH-VAL-005) ===================================


def inserisci_job(
    dsn: str, tenant: uuid.UUID, tipo: str = "isolamento.prova", chiave: str = "k"
) -> uuid.UUID:
    with come(dsn, tenant) as c:
        return cast(
            uuid.UUID,
            scalare(
                c,
                "INSERT INTO tec_job (tenant_id, tipo, priorita, chiave_dedup, parametri) "
                "VALUES (%s, %s, 3, %s, '{\"x\": 1}') RETURNING id",
                tenant,
                tipo,
                chiave,
            ),
        )


def stato_job(dsn: str, tenant: uuid.UUID, job: uuid.UUID) -> tuple[Any, ...]:
    with come(dsn, tenant) as c:
        riga = c.execute("SELECT stato, tentativi FROM tec_job WHERE id = %s", (job,)).fetchone()
    assert riga is not None
    return tuple(riga)


@pytest.fixture
def worker(mondo: Mondo, monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    eseguiti: list[dict[str, Any]] = []

    def gestore(parametri: dict[str, Any]) -> dict[str, Any]:
        eseguiti.append(parametri)
        return {"ok": True}

    monkeypatch.setitem(jobs.HANDLERS, "isolamento.prova", gestore)
    monkeypatch.setattr(jobs, "_DSN_WORKER", mondo.dsn)
    return eseguiti


@db_
def test_job_messaggio_alterato_verso_altro_tenant_non_viene_eseguito(
    mondo: Mondo, worker: list[dict[str, Any]]
) -> None:
    job_a = inserisci_job(mondo.dsn, mondo.a, chiave="alterato")
    # Il messaggio nel broker è (tenant, job): un attaccante cambia il tenant e lascia l'id del job di Alfa.
    assert jobs._esegui(str(mondo.b), str(job_a)) == "duplicato"
    assert worker == [], "nessun handler eseguito"
    assert stato_job(mondo.dsn, mondo.a, job_a) == ("in_coda", 0), "il job di Alfa è intatto"
    # Positivo: il messaggio corretto lo esegue, una volta sola.
    assert jobs._esegui(str(mondo.a), str(job_a)) == "completato"
    assert worker == [{"x": 1}]
    assert jobs._esegui(str(mondo.a), str(job_a)) == "duplicato"
    assert len(worker) == 1


@db_
@pytest.mark.parametrize(
    ("tenant", "job"),
    [("non-un-uuid", str(uuid.uuid4())), (str(uuid.uuid4()), "x"), ("", ""), ("0" * 32, "0" * 32)],
)
def test_job_messaggio_malformato_rifiutato_senza_effetti(
    mondo: Mondo, worker: list[dict[str, Any]], tenant: str, job: str
) -> None:
    risultato = jobs._esegui(tenant, job)
    assert risultato in {"rifiutato", "duplicato"}
    assert worker == []


@db_
def test_job_stessa_chiave_di_deduplica_in_due_aziende_sono_job_distinti(mondo: Mondo) -> None:
    a = inserisci_job(mondo.dsn, mondo.a, chiave="omonimo")
    b = inserisci_job(mondo.dsn, mondo.b, chiave="omonimo")
    assert a != b
    with come(mondo.dsn, mondo.b) as c:
        assert scalare(c, "SELECT count(*) FROM tec_job WHERE chiave_dedup = 'omonimo'") == 1
        assert scalare(c, "SELECT count(*) FROM tec_job WHERE id = %s", a) == 0


@db_
def test_riconcilia_rispetta_il_tenant_e_la_manutenzione_li_itera(
    mondo: Mondo, monkeypatch: pytest.MonkeyPatch
) -> None:
    ta, tb = nuovo_tenant(), nuovo_tenant()
    ja, jb = inserisci_job(mondo.dsn, ta, chiave="vecchio"), inserisci_job(mondo.dsn, tb, chiave="vecchio")
    for t in (ta, tb):  # resi vecchi dal proprietario di prova... tramite il runtime stesso
        with come(mondo.dsn, t) as c:
            c.execute("UPDATE tec_job SET aggiornato_il = now() - interval '1 hour'")
    pubblicati: list[tuple[uuid.UUID, uuid.UUID]] = []
    monkeypatch.setattr(jobs, "pubblica", lambda t, j, p, ritardo=0: pubblicati.append((t, j)))
    assert jobs.riconcilia(mondo.dsn, ta) == [ja]
    assert pubblicati == [(ta, ja)], "il runtime riconcilia solo il tenant richiesto"
    pubblicati.clear()
    # Il runtime non può iterare le aziende: l'elenco, senza contesto, è vuoto.
    assert jobs.riconcilia_tutti(mondo.dsn).per_tenant == {} and pubblicati == []
    # Ruolo di manutenzione: itera tutte le aziende, ciascuna col proprio contesto, senza incroci.
    r = jobs.riconcilia_tutti(mondo.maint)
    assert r.completo and r.per_tenant[ta] == [ja] and r.per_tenant[tb] == [jb]
    nostri = [p for p in pubblicati if p[0] in {ta, tb}]
    assert sorted(nostri) == sorted([(ta, ja), (tb, jb)]), "ogni job è pubblicato col proprio tenant"


@db_
def test_riconcilia_tutti_un_guasto_non_ferma_le_altre_aziende(
    mondo: Mondo, monkeypatch: pytest.MonkeyPatch
) -> None:
    ta, tb = nuovo_tenant(), nuovo_tenant()
    ja, jb = inserisci_job(mondo.dsn, ta, chiave="g"), inserisci_job(mondo.dsn, tb, chiave="g")
    for t in (ta, tb):
        with come(mondo.dsn, t) as c:
            c.execute("UPDATE tec_job SET aggiornato_il = now() - interval '1 hour'")
    visti: list[uuid.UUID] = []

    def pubblica(t: uuid.UUID, j: uuid.UUID, p: Any, ritardo: float = 0) -> None:
        if t == ta:
            raise ConnectionError("broker giù per un tenant")
        visti.append(j)

    monkeypatch.setattr(jobs, "pubblica", pubblica)
    r = jobs.riconcilia_tutti(mondo.maint)
    assert r.errori.get(ta) == "ConnectionError" and r.per_tenant[tb] == [jb]
    assert jb in visti and ja not in visti


# =============================== outbox, relay, WebSocket (ST-03, ARCH-VAL-005/015) ==================


@db_
def test_outbox_recupero_per_tenant(mondo: Mondo) -> None:
    async def go(engine: Any) -> dict[str, set[uuid.UUID]]:
        return {
            code: {
                e.aggregato_id
                for e in await realtime.eventi_dopo(engine, mondo.dataset.azienda(code).id, "tenant", 0)
            }
            for code in ("alfa", "beta")
        }

    visti = esegui(mondo.dsn, go)
    assert visti["alfa"] == {p.id for p in mondo.eventi["alfa"]}
    assert visti["beta"] == {p.id for p in mondo.eventi["beta"]}
    assert visti["alfa"].isdisjoint(visti["beta"])


class WebSocketFinto:
    def __init__(self) -> None:
        self.inviati: list[dict[str, Any]] = []

    async def send_json(self, dati: dict[str, Any]) -> None:
        self.inviati.append(dati)

    async def close(self, code: int = 1000) -> None:
        return None


class TuttoConsentito:
    def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
        return None

    def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
        return True


def test_hub_consegna_solo_alle_connessioni_del_tenant_dell_evento() -> None:
    """Anche con un messaggio del broker alterato (tenant cambiato) nessuna connessione altrui lo riceve."""
    a, b = uuid.uuid4(), uuid.uuid4()
    hub = realtime.Hub(TuttoConsentito())
    ws_a, ws_b = WebSocketFinto(), WebSocketFinto()
    for ws, t in ((ws_a, a), (ws_b, b)):
        c = hub.aggiungi(cast(WebSocket, ws), realtime.Sessione(uuid.uuid4().hex, t, da_ticket=False))
        c.ambiti["tenant"] = 0
    ev = realtime.Evento(1, a, "tenant", "prenotazione.confermata", uuid.uuid4(), 1, T0)

    async def go() -> None:
        await hub.consegna(ev)
        alterato = realtime.Evento.da_messaggio({**ev.messaggio(), "tenant_id": str(b), "event_id": "2"})
        await hub.consegna(alterato)
        await hub.consegna(realtime.Evento(3, uuid.uuid4(), "tenant", "x", uuid.uuid4(), None, T0))  # terzo

    asyncio.run(go())
    assert [m["event_id"] for m in ws_a.inviati] == ["1"]
    assert [m["event_id"] for m in ws_b.inviati] == ["2"], "l'evento alterato va solo al tenant che dichiara"
    assert all("tenant_id" not in m for m in ws_a.inviati + ws_b.inviati), (
        "il messaggio pubblico non porta tenant"
    )


@db_
def test_relay_tutti_senza_manutenzione_non_vede_aziende(mondo: Mondo) -> None:
    risultato = realtime.relay_tutti(mondo.dsn, "amqp://guest:guest@127.0.0.1:1//")
    assert risultato.per_tenant == {} and risultato.errori == {}


@db_
def test_relay_con_broker_irraggiungibile_non_segna_nulla_e_non_ferma_gli_altri(mondo: Mondo) -> None:
    ta, tb = nuovo_tenant(), nuovo_tenant()
    for t in (ta, tb):
        conferma(mondo.dsn, t, 0)
    r = realtime.relay_tutti(mondo.maint, "amqp://guest:guest@127.0.0.1:1//")
    assert {ta, tb} <= set(r.errori), "ogni azienda fallisce da sola, tutte tentate"
    for t in (ta, tb):
        with come(mondo.dsn, t) as c:
            assert scalare(c, "SELECT count(*) FROM tec_outbox WHERE pubblicato_il IS NULL") == 1


@db_
@pytest.mark.broker
def test_relay_tutti_pubblica_ogni_evento_col_proprio_tenant(mondo: Mondo) -> None:
    assert BROKER_URL
    ta, tb = nuovo_tenant(), nuovo_tenant()
    attesi = {ta: {str(conferma(mondo.dsn, ta, i).id) for i in range(2)}}
    attesi[tb] = {str(conferma(mondo.dsn, tb, i).id) for i in range(3)}
    coda = Queue(f"hcm.prova.{uuid.uuid4().hex}", realtime.SCAMBIO, exclusive=True, auto_delete=True)  # type: ignore[no-untyped-call]
    ricevuti: list[dict[str, Any]] = []

    def raccogli(corpo: dict[str, Any], messaggio: Any) -> None:
        ricevuti.append(corpo)
        messaggio.ack()

    with (
        Connection(BROKER_URL) as conn,  # type: ignore[no-untyped-call]
        conn.Consumer([coda], callbacks=[raccogli]),
    ):
        r = realtime.relay_tutti(mondo.maint, BROKER_URL)
        assert r.completo and r.per_tenant[ta] == 2 and r.per_tenant[tb] == 3
        for _ in range(60):
            if len([m for m in ricevuti if m["tenant_id"] in {str(ta), str(tb)}]) >= 5:
                break
            try:
                conn.drain_events(timeout=0.5)
            except TimeoutError:
                continue
    per_tenant: dict[str, set[str]] = {}
    for m in ricevuti:
        per_tenant.setdefault(m["tenant_id"], set()).add(m["aggregate_id"])
    assert per_tenant[str(ta)] == attesi[ta] and per_tenant[str(tb)] == attesi[tb]
    assert per_tenant[str(ta)].isdisjoint(per_tenant[str(tb)])
    # Il messaggio pubblico non contiene il payload.
    assert all("payload" not in m for m in ricevuti)


# =============================== oggetti e link firmati (ST-03, ARCH-VAL-015) =======================


@dataclass
class ServizioAllegati:
    s: al.Allegati
    archivio: ArchivioMemoria


@pytest.fixture
def allegati_svc(mondo: Mondo) -> ServizioAllegati:
    archivio = ArchivioMemoria()
    return ServizioAllegati(al.Allegati(mondo.dsn, archivio, ScannerFinto(), SEGRETO), archivio)


@db_
def test_oggetti_chiavi_per_tenant_ricerca_e_rimozione_isolate(
    mondo: Mondo, allegati_svc: ServizioAllegati
) -> None:
    s, archivio = allegati_svc.s, allegati_svc.archivio
    ta, tb = (
        nuovo_tenant(),
        nuovo_tenant(),
    )  # la rimozione scrive in outbox: non si sporcano le aziende comuni
    testo = b"verbale sintetico omonimo"
    a = s.carica(ta, "text/plain", testo)
    b = s.carica(tb, "text/plain", testo)
    assert s.scansiona(ta, a) == s.scansiona(tb, b) == "pulito"
    for bucket in (al.QUARANTENA, al.ALLEGATI):
        for chiave in archivio.in_bucket(bucket):
            assert chiave.split("/")[0] in {str(ta), str(tb)}
    assert archivio.in_bucket(al.ALLEGATI) == {f"{ta}/{a}", f"{tb}/{b}"}
    # Ricerca: stesso testo in due aziende, ciascuna trova solo il proprio.
    assert s.cerca(ta, "omonimo") == [a] and s.cerca(tb, "omonimo") == [b]
    # Download con link legato al tenant: il link di Beta non apre l'allegato di Alfa, nemmeno ben firmato.
    link_b_su_a = s.link(tb, a)
    with pytest.raises(al.NonDisponibile):
        s.scarica(tb, a, link_b_su_a.scade, link_b_su_a.firma)
    link_a = s.link(ta, a)
    with pytest.raises(al.LinkNonValido):
        s.scarica(tb, a, link_a.scade, link_a.firma)  # firma di Alfa presentata come Beta
    assert s.scarica(ta, a, link_a.scade, link_a.firma)[1] == testo, "positivo"
    # Rimozione: Beta non può rimuovere l'allegato di Alfa; Alfa sì, e Beta resta intatto.
    with pytest.raises(al.NonDisponibile):
        s.rimuovi(tb, a)
    assert s.cerca(ta, "omonimo") == [a]
    s.rimuovi(ta, a)
    assert s.cerca(ta, "omonimo") == [] and s.cerca(tb, "omonimo") == [b]
    assert archivio.in_bucket(al.ALLEGATI) == {f"{tb}/{b}"}


@db_
def test_oggetti_riconciliazione_rimozioni_non_tocca_altre_aziende(
    mondo: Mondo, allegati_svc: ServizioAllegati
) -> None:
    s, archivio = allegati_svc.s, allegati_svc.archivio
    ta, tb = nuovo_tenant(), nuovo_tenant()
    a, b = s.carica(ta, "application/pdf", PDF), s.carica(tb, "application/pdf", PDF)
    s.scansiona(ta, a)
    s.scansiona(tb, b)
    archivio.guasto = True  # lo storage non risponde: le rimozioni restano da completare
    s.rimuovi(ta, a)
    s.rimuovi(tb, b)
    archivio.guasto = False
    assert s.riconcilia_rimozioni(ta) == 1
    assert (al.ALLEGATI, f"{tb}/{b}") in archivio.oggetti, "Beta non è toccata dalla riconciliazione di Alfa"
    assert (al.ALLEGATI, f"{ta}/{a}") not in archivio.oggetti
    assert s.riconcilia_rimozioni(tb) == 1


@db_
def test_oggetti_tenant_non_valido_non_lascia_oggetti(mondo: Mondo, allegati_svc: ServizioAllegati) -> None:
    for cattivo in ("non-un-uuid", None, uuid.UUID(int=0)):
        with pytest.raises(contesto.ErroreContestoTenant):
            allegati_svc.s.carica(cast(uuid.UUID, cattivo), "application/pdf", PDF)
    assert allegati_svc.archivio.oggetti == {}


# =============================== cache (ST-03, ARCH-VAL-005) ========================================


def test_cache_chiavi_e_invalidazioni_per_tenant() -> None:
    cache = CacheLocale()
    a, b = uuid.uuid4(), uuid.uuid4()
    risorsa = "Risorsa omonima 01"  # stessa chiave logica in due aziende

    async def go() -> None:
        async def valore(x: str) -> str:
            return x

        assert await cache.leggi(a, "disponibilita", risorsa, lambda: valore("A")) == "A"
        assert await cache.leggi(b, "disponibilita", risorsa, lambda: valore("B")) == "B", (
            "mai il valore di A"
        )
        assert await cache.leggi(a, "disponibilita", risorsa, lambda: valore("X")) == "A", (
            "positivo: cache di A"
        )
        # Invalidare Alfa (per ambito o per evento) non svuota Beta.
        assert cache.invalida(a, "disponibilita") == 1
        assert await cache.leggi(b, "disponibilita", risorsa, lambda: valore("Y")) == "B"
        cache.applica_eventi([Evento(a, "prenotazione.confermata")])
        assert await cache.leggi(b, "disponibilita", risorsa, lambda: valore("Z")) == "B"
        cache.applica_eventi([Evento(b, "prenotazione.confermata")])
        assert await cache.leggi(b, "disponibilita", risorsa, lambda: valore("Z")) == "Z"

    asyncio.run(go())


# =============================== adattatore push finto (ST-03) ======================================


class PushFinto:
    nome = "push"

    def __init__(self) -> None:
        self.richieste: list[dict[str, Any]] = []

    async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]:
        self.richieste.append({"operazione": operazione, **dati})
        return {"inviato": True}


@db_
def test_push_finto_riceve_solo_notifiche_del_proprio_tenant(mondo: Mondo) -> None:
    provider = PushFinto()
    adattatore = integrazioni.Adattatore("push", provider)

    async def notifica(engine: Any) -> None:
        for code in ("alfa", "beta"):
            tenant = mondo.dataset.azienda(code).id
            for e in await realtime.eventi_dopo(engine, tenant, "tenant", 0):
                # Come per il WebSocket: id, tipo e aggregato, mai il payload.
                await adattatore.chiama(
                    "invia", {"tenant_id": str(tenant), "evento": e.tipo, "aggregato": str(e.aggregato_id)}
                )

    esegui(mondo.dsn, notifica)
    per_tenant: dict[str, set[str]] = {}
    for r in provider.richieste:
        per_tenant.setdefault(r["tenant_id"], set()).add(r["aggregato"])
        assert set(r) == {"operazione", "tenant_id", "evento", "aggregato"}
    assert per_tenant[str(mondo.a)] == {str(p.id) for p in mondo.eventi["alfa"]}
    assert per_tenant[str(mondo.b)] == {str(p.id) for p in mondo.eventi["beta"]}
    assert len(provider.richieste) == 5


# =============================== pool riusato dopo rollback ed errore (ARCH-VAL-006, SV-14) ==========


@db_
def test_pool_asincrono_riusato_dopo_rollback_ed_errore(mondo: Mondo) -> None:
    async def go() -> list[Any]:
        engine = db.make_engine(mondo.dsn)
        osservazioni: list[Any] = []

        async def osserva() -> tuple[str | None, int]:
            async with engine.begin() as conn:  # senza contesto
                ctx = (await conn.execute(text("SELECT current_setting('hcm.tenant_id', true)"))).scalar()
                n = (await conn.execute(text("SELECT count(*) FROM tec_prenotazione"))).scalar_one()
                return ctx, int(n)

        try:
            with pytest.raises(RuntimeError):
                async with contesto.transazione_async(engine, mondo.b) as conn:
                    n = (await conn.execute(text("SELECT count(*) FROM tec_prenotazione"))).scalar_one()
                    osservazioni.append(("dentro", n))
                    raise RuntimeError("errore applicativo")
            osservazioni.append(await osserva())
            with pytest.raises(Exception, match=r"(?i)violates|permission"):
                async with contesto.transazione_async(engine, mondo.a) as conn:
                    await conn.execute(text("INSERT INTO tenant (code, name) VALUES ('x', 'x')"))
            osservazioni.append(await osserva())

            async def lavoro(t: uuid.UUID) -> tuple[uuid.UUID, int, int]:
                async with contesto.transazione_async(engine, t) as conn:
                    righe = (await conn.execute(text("SELECT count(*) FROM tec_prenotazione"))).scalar_one()
                    distinti = (
                        await conn.execute(text("SELECT count(DISTINCT tenant_id) FROM tec_prenotazione"))
                    ).scalar_one()
                return t, int(righe), int(distinti)

            esiti = await asyncio.gather(*[lavoro(mondo.a if i % 2 == 0 else mondo.b) for i in range(40)])
            osservazioni.append(esiti)
            osservazioni.append(await osserva())
        finally:
            await engine.dispose()
        return osservazioni

    dentro, dopo_errore, dopo_db, esiti, finale = asyncio.run(go())
    assert dentro == ("dentro", 3)
    assert dopo_errore == ("", 0) and dopo_db == ("", 0) and finale == ("", 0)
    assert all(d == 1 for _, _, d in esiti)
    assert {(t, n) for t, n, _ in esiti} == {(mondo.a, 2), (mondo.b, 3)}, "ciascuno solo le proprie righe"
