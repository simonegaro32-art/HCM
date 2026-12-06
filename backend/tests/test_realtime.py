"""Aggiornamenti in tempo reale (CA-ARC-008-01; HCM-05 ARCH-VAL-008/010). Dati sintetici: UUID casuali.

API reale (uvicorn in un thread) con PostgreSQL e RabbitMQ: WebSocket interrotto mentre il piano
cambia, riconnessione con cursore senza perdite né duplicati, revoca di ambito e di sessione.
"""

from __future__ import annotations

import asyncio
import json
import socket
import threading
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
import uvicorn
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import ClientConnection, connect
from websockets.typing import Origin

from hcm_backend import db, integrity, migrate, realtime
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.conftest import BROKER_URL, nuovo_tenant

pytestmark = [pytest.mark.db, pytest.mark.broker]
T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
H = timedelta(hours=1)


@dataclass
class AutorizzazioneProva:
    """Ticket e ambiti in memoria, solo per i test (gli account reali arrivano in M03)."""

    tickets: dict[str, realtime.Sessione] = field(default_factory=dict)
    ambiti: dict[str, set[str]] = field(default_factory=dict)

    def nuova(self, tenant: uuid.UUID, ambiti: set[str]) -> tuple[str, realtime.Sessione]:
        s = realtime.Sessione(uuid.uuid4().hex, tenant, da_ticket=False)
        ticket = uuid.uuid4().hex
        self.tickets[ticket], self.ambiti[s.id] = s, set(ambiti)
        return ticket, s

    def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
        return self.tickets.get(ticket)

    def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
        return ambito in self.ambiti.get(sessione.id, set())

    def revoca(self, sessione: realtime.Sessione) -> None:
        self.ambiti.pop(sessione.id, None)
        for t in [t for t, s in self.tickets.items() if s.id == sessione.id]:
            del self.tickets[t]


def porta_libera() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@dataclass
class Ambiente:
    dsn: str
    base: str
    auth: AutorizzazioneProva
    server: uvicorn.Server
    app: Any


@pytest.fixture(scope="module")
def ambiente(owner_dsn: str, app_dsn: str) -> Iterator[Ambiente]:
    assert BROKER_URL
    migrate.run(owner_dsn, "upgrade", "head")
    auth = AutorizzazioneProva()
    settings = Settings(
        database_url=app_dsn, environment="test", broker_url=BROKER_URL, origini_ws=("https://hub.prova",)
    )
    app = create_app(settings, autorizzazione=auth)
    porta = porta_libera()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=porta, log_level="warning", ws="websockets-sansio")
    )
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    for _ in range(100):
        if server.started and app.state.ricevitore.pronto.is_set():
            break
        time.sleep(0.1)
    assert server.started, "API non avviata"
    try:
        yield Ambiente(app_dsn, f"127.0.0.1:{porta}", auth, server, app)
    finally:
        server.should_exit = True
        t.join(timeout=10)
        migrate.run(owner_dsn, "downgrade", "base")


def conferma(dsn: str, tenant: uuid.UUID, ore: int) -> integrity.Prenotazione:
    async def go() -> integrity.Prenotazione:
        engine = db.make_engine(dsn)
        try:
            return await integrity.conferma(engine, tenant, uuid.uuid4(), T0 + ore * H, T0 + (ore + 1) * H)
        finally:
            await engine.dispose()

    return asyncio.run(go())


def ricevi(ws: ClientConnection, timeout: float = 5) -> dict[str, Any]:
    return dict(json.loads(ws.recv(timeout=timeout)))


def ricevi_eventi(ws: ClientConnection, n: int) -> list[dict[str, Any]]:
    return [ricevi(ws) for _ in range(n)]


def nessun_messaggio(ws: ClientConnection, attesa: float = 1.5) -> None:
    with pytest.raises(TimeoutError):
        ws.recv(timeout=attesa)


def apri(amb: Ambiente, ticket: str, ambito: str = "tenant", dopo: int | None = None) -> ClientConnection:
    ws = connect(
        f"ws://{amb.base}/api/v1/ws",
        additional_headers={"Authorization": f"Bearer {ticket}"},
        open_timeout=5,
        legacy=True,
    )
    msg: dict[str, Any] = {"tipo": "subscribe", "ambito": ambito}
    if dopo is not None:
        msg["dopo"] = dopo
    ws.send(json.dumps(msg))
    assert ricevi(ws) == {"kind": "subscribed", "ambito": ambito}
    return ws


def test_interrupted_websocket_recovers_missed_events_without_duplicates(ambiente: Ambiente) -> None:
    tenant = nuovo_tenant()
    ticket, _ = ambiente.auth.nuova(tenant, {"tenant"})
    ws = apri(ambiente, ticket, dopo=0)
    conferma(ambiente.dsn, tenant, 0)
    assert realtime.relay(ambiente.dsn, tenant, BROKER_URL or "") == 1
    primo = ricevi(ws)
    assert primo["event_type"] == "prenotazione.confermata" and set(primo) == {
        "kind",
        "event_id",
        "event_type",
        "aggregate_id",
        "aggregate_version",
        "occurred_at",
    }, "nessun payload nel messaggio pubblico"
    ws.close()
    # Mentre il client è disconnesso il piano cambia due volte.
    conferma(ambiente.dsn, tenant, 2)
    conferma(ambiente.dsn, tenant, 4)
    assert realtime.relay(ambiente.dsn, tenant, BROKER_URL or "") == 2
    ws = apri(ambiente, ticket, dopo=int(primo["event_id"]))
    recuperati = ricevi_eventi(ws, 2)
    assert [int(e["event_id"]) for e in recuperati] == sorted(int(e["event_id"]) for e in recuperati)
    assert int(recuperati[0]["event_id"]) > int(primo["event_id"])
    # Relay caduto dopo la pubblicazione e prima della marcatura: lo stesso evento arriva di nuovo.
    with psycopg_tenant(ambiente.dsn, tenant) as conn:
        conn.execute("UPDATE tec_outbox SET pubblicato_il = NULL")
    assert realtime.relay(ambiente.dsn, tenant, BROKER_URL or "") == 3
    nessun_messaggio(ws)
    # Un nuovo evento in diretta arriva una volta sola.
    conferma(ambiente.dsn, tenant, 6)
    realtime.relay(ambiente.dsn, tenant, BROKER_URL or "")
    nuovo = ricevi(ws)
    assert int(nuovo["event_id"]) > int(recuperati[-1]["event_id"])
    nessun_messaggio(ws)
    ws.close()


def test_rest_catch_up_matches_websocket_cursor(ambiente: Ambiente) -> None:
    tenant = nuovo_tenant()
    ticket, _ = ambiente.auth.nuova(tenant, {"tenant"})
    conferma(ambiente.dsn, tenant, 0)
    conferma(ambiente.dsn, tenant, 2)
    url = f"http://{ambiente.base}/api/v1/eventi"
    r = httpx.get(url, params={"ambito": "tenant", "dopo": 0}, headers={"Authorization": f"Bearer {ticket}"})
    assert r.status_code == 200 and len(r.json()["eventi"]) == 2 and r.json()["completo"] is True
    cursore = r.json()["cursore"]
    r2 = httpx.get(
        url, params={"ambito": "tenant", "dopo": cursore}, headers={"Authorization": f"Bearer {ticket}"}
    )
    assert r2.json()["eventi"] == [] and r2.json()["cursore"] == cursore
    assert httpx.get(url, params={"ambito": "tenant", "dopo": 0}).status_code == 401
    vietato = httpx.get(
        url, params={"ambito": "sede:altra", "dopo": 0}, headers={"Authorization": f"Bearer {ticket}"}
    )
    assert vietato.status_code == 403


def test_other_tenant_never_receives_events(ambiente: Ambiente) -> None:
    a, b = nuovo_tenant(), nuovo_tenant()
    ticket_b, _ = ambiente.auth.nuova(b, {"tenant"})
    ws_b = apri(ambiente, ticket_b, dopo=0)
    conferma(ambiente.dsn, a, 0)
    realtime.relay(ambiente.dsn, a, BROKER_URL or "")
    nessun_messaggio(ws_b)
    ws_b.close()


def test_scope_revocation_stops_events_and_session_revocation_closes(ambiente: Ambiente) -> None:
    tenant = nuovo_tenant()
    ticket, sessione = ambiente.auth.nuova(tenant, {"tenant"})
    ws = apri(ambiente, ticket, dopo=0)
    ambiente.auth.ambiti[sessione.id].discard("tenant")  # ambito tolto
    conferma(ambiente.dsn, tenant, 0)
    realtime.relay(ambiente.dsn, tenant, BROKER_URL or "")
    assert ricevi(ws) == {"kind": "scope_changed", "ambito": "tenant"}
    conferma(ambiente.dsn, tenant, 2)
    realtime.relay(ambiente.dsn, tenant, BROKER_URL or "")
    nessun_messaggio(ws)
    ws.send(json.dumps({"tipo": "subscribe", "ambito": "tenant", "dopo": 0}))
    assert ricevi(ws)["kind"] == "error", "nuova sottoscrizione non autorizzata rifiutata"
    # Revoca della sessione: canale chiuso, ticket non più valido.
    ambiente.auth.revoca(sessione)
    hub: realtime.Hub = ambiente.app.state.hub
    asyncio.run_coroutine_threadsafe(hub.revoca(sessione.id), ambiente_loop(ambiente)).result(5)
    assert ricevi(ws) == {"kind": "session_revoked"}
    with pytest.raises(ConnectionClosed):
        ws.recv(timeout=5)
    with pytest.raises(InvalidStatus):
        connect(
            f"ws://{ambiente.base}/api/v1/ws",
            additional_headers={"Authorization": f"Bearer {ticket}"},
            open_timeout=5,
            legacy=True,
        )


def test_handshake_rejects_foreign_origin_and_missing_ticket(ambiente: Ambiente) -> None:
    ticket, _ = ambiente.auth.nuova(uuid.uuid4(), {"tenant"})
    with pytest.raises(InvalidStatus):
        connect(
            f"ws://{ambiente.base}/api/v1/ws",
            additional_headers={"Authorization": f"Bearer {ticket}"},
            origin=Origin("https://altro.sito"),
            open_timeout=5,
            legacy=True,
        )
    with pytest.raises(InvalidStatus):
        connect(f"ws://{ambiente.base}/api/v1/ws", open_timeout=5, legacy=True)
    ws = connect(
        f"ws://{ambiente.base}/api/v1/ws",
        additional_headers={"Authorization": f"Bearer {ticket}"},
        origin=Origin("https://hub.prova"),
        open_timeout=5,
        legacy=True,
    )
    ws.close()


def test_fanout_reaches_every_api_replica(ambiente: Ambiente) -> None:
    """ARCH-VAL-010: ogni replica ha una coda propria sullo scambio fanout, non competing consumers."""
    tenant = nuovo_tenant()
    ricevuti: list[list[dict[str, Any]]] = [[], []]
    repliche = [realtime.Ricevitore(BROKER_URL or "", ricevuti[i].append) for i in range(2)]
    for r in repliche:
        r.start()
    try:
        for r in repliche:
            assert r.pronto.wait(10)
        conferma(ambiente.dsn, tenant, 0)
        realtime.relay(ambiente.dsn, tenant, BROKER_URL or "")
        fine = time.monotonic() + 5
        while time.monotonic() < fine and not all(
            any(m["tenant_id"] == str(tenant) for m in lista) for lista in ricevuti
        ):
            time.sleep(0.05)
        for lista in ricevuti:
            assert [m["event_type"] for m in lista if m["tenant_id"] == str(tenant)] == [
                "prenotazione.confermata"
            ]
    finally:
        for r in repliche:
            r.ferma()


# --- utilità ---


def psycopg_tenant(dsn: str, tenant: uuid.UUID) -> Any:
    import psycopg

    class _Ctx:
        def __enter__(self) -> psycopg.Connection[Any]:
            self.conn = psycopg.connect(dsn)
            self.conn.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(tenant),))
            return self.conn

        def __exit__(self, *exc: object) -> None:
            self.conn.commit()
            self.conn.close()

    return _Ctx()


def ambiente_loop(amb: Ambiente) -> asyncio.AbstractEventLoop:
    """Loop del server uvicorn (thread dell'API): le coroutine dell'Hub girano lì."""
    loop: asyncio.AbstractEventLoop = amb.app.state.loop
    return loop
