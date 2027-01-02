"""Piu processi dell'API insieme, come nell'immagine (DEC-217; ARCH-VAL-001, ARCH-VAL-010; CA-ARC-001-01). Dati sintetici.

Un uvicorn vero con tre processi, PostgreSQL e RabbitMQ: ogni connessione finisce su un processo a caso, e chi la usa non deve
accorgersene. Le rotte `/prova/*` esistono solo qui: dicono quale processo ha risposto e quanti WebSocket tiene.
"""

# ruff: noqa: E501, S603 (testo lungo; comando fisso)
from __future__ import annotations

import asyncio
import json
import os
import signal
import subprocess
import sys
import time
from collections import Counter
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import httpx
import psycopg
import pytest
from websockets.sync.client import ClientConnection, connect

from hcm_backend import audit, db, identita, integrazioni, migrate, realtime, statistiche
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, utente
from tests.conftest import BROKER_URL
from tests.privacy_ambiente import svuota_privacy_di_prova
from tests.test_realtime import conferma, porta_libera, ricevi

pytestmark = [pytest.mark.db, pytest.mark.broker]
BACKEND = Path(__file__).resolve().parents[1]
PROCESSI, SOCKET = 3, 18


def server() -> Any:
    app = create_app(
        Settings(
            database_url=os.environ["HCM_DATABASE_URL"],
            environment="test",
            ticket_chiave=CHIAVE_TICKET,
            totp_chiave=CHIAVE_TOTP,
            broker_url=BROKER_URL,
        )
    )

    async def stato() -> dict[str, Any]:
        pronti = app.state.ricevitore.pronto.is_set() and app.state.ricevitore_revoche.pronto.is_set()
        return {"pid": os.getpid(), "socket": len(app.state.hub.connessioni), "pronto": pronti}

    async def strade_ferme() -> int:
        integrazioni.DISPONIBILE.labels("routes").set(0)
        return os.getpid()

    app.add_api_route("/prova/stato", stato, include_in_schema=False)
    app.add_api_route("/prova/strade-ferme", strade_ferme, include_in_schema=False)
    return app


@pytest.fixture(scope="module")
def amb(owner_dsn: str, app_dsn: str, tmp_path_factory: pytest.TempPathFactory) -> Iterator[SimpleNamespace]:
    migrate.run(owner_dsn, "upgrade", "head")
    porta, misure = porta_libera(), porta_libera()
    env = {
        **os.environ,
        "HCM_DATABASE_URL": app_dsn,
        "HCM_METRICS_PORT": str(misure),
        "PROMETHEUS_MULTIPROC_DIR": str(tmp_path_factory.mktemp("misure")),
        "WEB_CONCURRENCY": str(PROCESSI),
        "PYTHONPATH": os.pathsep.join([str(BACKEND), str(BACKEND / "src")]),
    }
    p = subprocess.Popen(
        [sys.executable, "-m", "uvicorn", "tests.test_piu_processi:server", "--factory", "--host", "127.0.0.1", "--port", str(porta), "--log-level", "warning", "--ws", "websockets-sansio", "--timeout-keep-alive", "75", "--timeout-worker-healthcheck", "30"],
        cwd=BACKEND,
        env=env,
    )  # fmt: skip
    a = SimpleNamespace(
        owner=owner_dsn, app=app_dsn, base=f"127.0.0.1:{porta}", misure=f"http://127.0.0.1:{misure}/metrics"
    )
    try:
        processi(a)
        yield a
    finally:
        p.terminate()
        p.wait(timeout=30)
        svuota_privacy_di_prova(owner_dsn)
        migrate.run(owner_dsn, "downgrade", "base")


def processi(a: SimpleNamespace, senza: int = 0) -> dict[int, int]:
    """I processi pronti e quanti WebSocket tiene ciascuno: si chiede finche non hanno risposto tutti."""
    visti: dict[int, int] = {}
    fine = time.monotonic() + 60
    while len(visti) < PROCESSI:
        assert time.monotonic() < fine, f"hanno risposto solo {visti}"
        try:
            r = httpx.get(f"http://{a.base}/prova/stato", timeout=5).json()
        except httpx.HTTPError:
            time.sleep(0.2)
            continue
        if r["pronto"] and r["pid"] != senza:
            visti[r["pid"]] = r["socket"]
    return visti


def accedi(a: SimpleNamespace, az: Any, nome: str) -> dict[str, str]:
    r = httpx.post(f"http://{a.base}/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": PWD}, timeout=20)  # fmt: skip
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['ticket']}"}


@pytest.fixture
def scena(amb: SimpleNamespace) -> Iterator[SimpleNamespace]:
    """Due Direzioni di tutta l'azienda; la seconda con tanti WebSocket aperti quanti bastano a toccare ogni processo."""
    az = azienda_nuova(amb.owner)
    _, d = utente(amb.owner, az, ruolo=identita.DIREZIONE, sedi=[az.s1, az.s2])
    a_id, a = utente(amb.owner, az, ruolo=identita.DIREZIONE, sedi=[az.s1, az.s2])
    h = accedi(amb, az, a)
    aperti: list[ClientConnection] = []
    fermo = 0
    try:
        for n in range(SOCKET):
            if (
                n == SOCKET // 2
            ):  # a riposo puo accettare tutto un processo solo: quello si ferma, e il resto va altrove
                tenuti = processi(amb)
                fermo = max(tenuti, key=lambda pid: tenuti[pid])
                os.kill(fermo, signal.SIGSTOP)
            ws = connect(f"ws://{amb.base}/api/v1/ws", additional_headers=h)
            aperti.append(ws)
            ws.send(json.dumps({"tipo": "subscribe", "ambito": "tenant"}))
            assert ricevi(ws)["kind"] == "subscribed"
        os.kill(fermo, signal.SIGCONT)
        tenuti = processi(amb)
        assert sum(tenuti.values()) == SOCKET and sum(n > 0 for n in tenuti.values()) >= 2, tenuti
        yield SimpleNamespace(az=az, d=accedi(amb, az, d), a_id=a_id, a=h, ws=aperti)
    finally:
        if fermo:
            os.kill(fermo, signal.SIGCONT)
        for ws in aperti:
            ws.close()


def test_un_avviso_arriva_una_volta_a_chiunque_qualunque_processo_lo_tenga(amb: SimpleNamespace, scena: SimpleNamespace) -> None:  # fmt: skip
    conferma(amb.app, scena.az.id, ore=1)
    assert realtime.relay(amb.app, scena.az.id, str(BROKER_URL)) == 1
    arrivati = [ricevi(ws) for ws in scena.ws]
    assert len({e["event_id"] for e in arrivati}) == 1 and {e["kind"] for e in arrivati} == {"event"}
    conferma(amb.app, scena.az.id, ore=2)
    realtime.relay(amb.app, scena.az.id, str(BROKER_URL))
    assert {ricevi(ws)["event_id"] for ws in scena.ws}.isdisjoint({e["event_id"] for e in arrivati}), "nessun doppione in mezzo"  # fmt: skip


def test_chi_perde_un_ambito_lo_perde_su_ogni_processo(amb: SimpleNamespace, scena: SimpleNamespace) -> None:
    """La richiesta arriva a un processo solo. Prima di DEC-217 le connessioni degli altri continuavano a ricevere."""
    with psycopg.connect(amb.owner) as c:  # il mandato si riduce nel database: nessun processo lo sa ancora
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(scena.az.id),))
        c.execute("UPDATE account_site_scope SET revoked_at = now(), revoked_by = account_id WHERE account_id = %s AND site_id = %s", (scena.a_id, scena.az.s2))  # fmt: skip
    nuova = {"code": "S3", "name": "Terza sede", "timezone": "Europe/Rome"}
    r = httpx.post(f"http://{amb.base}/api/v1/tenants/{scena.az.id}/sites", headers=scena.d, json=nuova, timeout=20)  # fmt: skip
    assert r.status_code == 201, r.text
    assert [ricevi(ws) for ws in scena.ws] == [{"kind": "scope_changed", "ambito": "tenant"}] * SOCKET
    conto = f"http://{amb.base}/api/v1/tenants/{scena.az.id}/accounts/{scena.a_id}"
    etag = httpx.get(conto, headers=scena.d, timeout=20).headers["etag"]
    r = httpx.patch(conto, headers={**scena.d, "If-Match": etag}, json={"site_ids": [str(scena.az.s2)]}, timeout=20)  # fmt: skip
    assert r.status_code == 200, r.text
    assert [ricevi(ws) for ws in scena.ws] == [{"kind": "session_revoked"}] * SOCKET


@pytest.mark.parametrize(
    ("comando", "motivo"),
    [("suspend", "prova"), ("restrict", "richiesta_interessato"), ("anonymize", "richiesta_interessato")],
)
def test_sospendere_limitare_o_anonimizzare_chiude_su_ogni_processo(
    amb: SimpleNamespace, scena: SimpleNamespace, comando: str, motivo: str
) -> None:
    conto = f"http://{amb.base}/api/v1/tenants/{scena.az.id}/accounts/{scena.a_id}"
    etag = httpx.get(conto, headers=scena.d, timeout=20).headers["etag"]
    r = httpx.post(f"{conto}/{comando}", headers={**scena.d, "If-Match": etag}, json={"reason_code": motivo}, timeout=20)  # fmt: skip
    assert r.status_code == 200, r.text
    assert [ricevi(ws) for ws in scena.ws] == [{"kind": "session_revoked"}] * SOCKET


def test_un_cambio_password_chiude_le_connessioni_vecchie_su_ogni_processo_e_non_le_nuove(amb: SimpleNamespace, scena: SimpleNamespace) -> None:  # fmt: skip
    nuova = "trattore-9-lilla-Ponte"
    r = httpx.post(f"http://{amb.base}/api/v1/me/password/change", headers=scena.a, json={"current_password": PWD, "new_password": nuova}, timeout=20)  # fmt: skip
    assert r.status_code == 200, r.text
    with connect(f"ws://{amb.base}/api/v1/ws", additional_headers={"Authorization": f"Bearer {r.json()['ticket']}"}) as ws:  # fmt: skip
        ws.send(json.dumps({"tipo": "subscribe", "ambito": "tenant"}))
        assert ricevi(ws)["kind"] == "subscribed"
        assert [ricevi(x) for x in scena.ws] == [{"kind": "session_revoked"}] * SOCKET
        conferma(amb.app, scena.az.id, ore=3)
        realtime.relay(amb.app, scena.az.id, str(BROKER_URL))
        assert ricevi(ws)["kind"] == "event", "chi si e ricollegato col ticket nuovo resta collegato"


def conti(a: SimpleNamespace) -> Counter[str]:
    """Le richieste contate per rotta, da chi espone le misure."""
    c: Counter[str] = Counter()
    for riga in httpx.get(a.misure, timeout=10).text.splitlines():
        if riga.startswith("hcm_api_durata_secondi_count"):
            c[riga.split('rotta="')[1].split('"')[0]] += int(float(riga.rsplit(" ", 1)[1]))
    return c


def chi_ascolta(porta: int, pids: set[int]) -> int:
    """Il processo che ha aperto `porta` in ascolto."""
    righe = [x.split() for x in Path("/proc/net/tcp").read_text().splitlines()[1:]]
    nodo = next(f"socket:[{x[9]}]" for x in righe if x[3] == "0A" and int(x[1].split(":")[1], 16) == porta)
    for pid in pids:
        if any(os.readlink(f) == nodo for f in Path(f"/proc/{pid}/fd").iterdir() if f.is_symlink()):
            return pid
    raise AssertionError("nessuno ascolta")


def test_le_misure_sommano_i_processi_e_sopravvivono_a_chi_le_espone(amb: SimpleNamespace) -> None:
    prima = conti(amb)["/health/live"]
    for _ in range(30):
        assert httpx.get(f"http://{amb.base}/health/live", timeout=5).status_code == 200
    assert conti(amb)["/health/live"] == prima + 30
    porta = int(amb.misure.split(":")[2].split("/")[0])
    vecchio = chi_ascolta(porta, set(processi(amb)))
    os.kill(vecchio, signal.SIGKILL)
    vivi = processi(amb, senza=vecchio)
    assert len(vivi) == PROCESSI, "il processo caduto e stato sostituito"
    assert chi_ascolta(porta, set(vivi)) != vecchio
    assert conti(amb)["/health/live"] == prima + 30, "i conti di chi e caduto restano"


def test_lo_stato_di_un_servizio_e_il_peggiore_fra_i_processi_vivi(amb: SimpleNamespace) -> None:
    """Un processo morto col servizio fermo non deve lasciare l'allarme acceso per sempre."""

    def strade() -> list[str]:
        righe = httpx.get(amb.misure, timeout=10).text.splitlines()
        return [x.rsplit(" ", 1)[1] for x in righe if x.startswith("hcm_provider_disponibile{")]

    pid = httpx.get(f"http://{amb.base}/prova/strade-ferme", timeout=5).json()
    assert strade() == ["0.0"]
    os.kill(pid, signal.SIGKILL)
    processi(amb, senza=pid)
    assert "0.0" not in strade()


def test_un_posto_per_azienda_e_due_in_tutto_anche_fra_processi(amb: SimpleNamespace) -> None:
    """Un servizio per processo: il freno di memoria non li vede, lo tiene il database."""

    async def prova() -> None:
        aziende = [realtime.Sessione("prova", azienda_nuova(amb.owner).id, da_ticket=False) for _ in range(3)]
        a, b, c = aziende
        motori = [db.make_engine(amb.app) for _ in range(3)]
        uno, due, tre = (statistiche.ServizioStatistiche(m, audit.RegistroSenzaDatabase(), lambda: None) for m in motori)  # type: ignore[arg-type,return-value]  # fmt: skip
        for s in (uno, due, tre):
            s.attesa_massima_s = 0.3
        try:
            async with uno.lettura(a):
                with pytest.raises(statistiche.LettureInCoda):
                    async with due.lettura(a):
                        pass
                async with due.lettura(b):  # un'altra azienda passa
                    with pytest.raises(statistiche.LettureInCoda):
                        async with tre.lettura(c):
                            pass
                async with tre.lettura(c):  # il posto lasciato e di nuovo libero
                    pass
                tre.attesa_massima_s = 10

                async def dopo() -> float:
                    async with tre.lettura(a):
                        return time.monotonic()

                in_attesa = asyncio.create_task(dopo())
                await asyncio.sleep(0.3)
                assert not in_attesa.done() and motori[2].pool.checkedout() == 0, "chi aspetta non tiene una connessione"  # type: ignore[attr-defined]  # fmt: skip
                lasciato = time.monotonic()
            assert await in_attesa > lasciato
        finally:
            for m in motori:
                await m.dispose()

    asyncio.run(prova())
