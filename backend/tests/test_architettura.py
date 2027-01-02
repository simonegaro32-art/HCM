"""Monolite modulare e worker separati (CA-ARC-001-01; HCM-05 ARCH-VAL-001; HCM-10 INF-014).

1. Un calcolo pesante nei worker non rallenta l'API: si misura la latenza dell'API (processo uvicorn
   reale) mentre i worker sono occupati da calcoli CPU.
2. Una proposta del worker non scrive una conferma: la conferma è un passo separato che il database
   rivalida, e una proposta superata da un'altra conferma viene respinta.
Dati sintetici: UUID casuali, nessuna persona o luogo.
"""

from __future__ import annotations

import asyncio
import os
import socket
import statistics
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import psycopg
import pytest

from hcm_backend import db, integrity, jobs
from tests.conftest import nuovo_tenant
from tests.test_jobs import BACKEND, ambiente, attendi

pytestmark = [pytest.mark.db, pytest.mark.broker]
__all__ = ["ambiente"]
SORGENTI = BACKEND / "src" / "hcm_backend"
P95_MASSIMO = 0.5  # target preliminare REQ-ARC-019 (p95 API 500 ms), non un valore definitivo


def porta_libera() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


@pytest.fixture(scope="module")
def api(ambiente: str) -> Iterator[str]:
    porta = porta_libera()
    env = {**os.environ, "HCM_DATABASE_URL": ambiente, "PYTHONPATH": str(BACKEND)}
    cmd = [sys.executable, "-m", "uvicorn", "hcm_backend.main:create_app", "--factory"]
    cmd += ["--host", "127.0.0.1", "--port", str(porta), "--log-level", "warning"]
    proc = subprocess.Popen(cmd, cwd=BACKEND, env=env)  # noqa: S603 (comando fisso del test)
    base = f"http://127.0.0.1:{porta}"
    try:
        for _ in range(100):
            try:
                if httpx.get(f"{base}/health/ready", timeout=1).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            time.sleep(0.1)
        else:
            raise AssertionError("API non pronta")
        yield base
    finally:
        proc.terminate()
        proc.wait(timeout=30)


def latenze(base: str, n: int) -> list[float]:
    out = []
    with httpx.Client(base_url=base, timeout=5) as client:
        for _ in range(n):
            t = time.perf_counter()
            assert client.get("/health/ready").status_code == 200
            out.append(time.perf_counter() - t)
            time.sleep(0.02)
    return out


def p95(valori: list[float]) -> float:
    return statistics.quantiles(valori, n=20)[18]


def test_heavy_work_in_workers_does_not_block_api(ambiente: str, api: str, tmp_path: Path) -> None:
    """ARCH-VAL-001: con i worker saturi di calcolo CPU, l'API resta entro il target p95."""
    tenant = nuovo_tenant()
    par = {"traccia": str(tmp_path / "t"), "secondi": 4}
    calcoli = [
        # tutti i posti che non sono delle urgenze: due ordinari e quello delle statistiche (DEC-206)
        jobs.invia(ambiente, tenant, "prova.calcolo", priorita, f"calcolo-{i}", par)
        for i, priorita in enumerate((jobs.Priorita.P4, jobs.Priorita.P3, jobs.Priorita.P2))
    ]
    time.sleep(0.5)
    inizio_misura = time.time()
    misure = latenze(api, 80)
    fine_misura = time.time()
    esiti = [attendi(ambiente, tenant, c.job_id, {"completato"}, timeout=30)[2] for c in calcoli]
    # I calcoli erano davvero in corso durante la misura (altrimenti la prova non dimostra nulla).
    for e in esiti:
        assert e["inizio"] < inizio_misura and e["fine"] > fine_misura, (e, inizio_misura, fine_misura)
    assert p95(misure) < P95_MASSIMO, f"p95 API {p95(misure):.3f}s con i worker occupati"


def test_worker_proposal_is_revalidated_by_db_at_confirmation(ambiente: str, tmp_path: Path) -> None:
    """INF-014: la proposta del worker non è una conferma; la conferma successiva la rivalida sul DB."""
    tenant, risorsa = nuovo_tenant(), uuid.uuid4()
    t0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)
    par = {
        "traccia": str(tmp_path / "t"),
        "secondi": 1,
        "risorsa_id": str(risorsa),
        "inizio": t0.isoformat(),
        "fine": (t0 + timedelta(hours=1)).isoformat(),
    }
    job = jobs.invia(ambiente, tenant, "prova.proposta", jobs.Priorita.P2, "proposta", par)

    async def conferma(inizio: datetime, fine: datetime) -> integrity.Prenotazione:
        engine = db.make_engine(ambiente)
        try:
            return await integrity.conferma(engine, tenant, risorsa, inizio, fine)
        finally:
            await engine.dispose()

    # Mentre il worker calcola, un'altra conferma occupa la stessa risorsa in un periodo sovrapposto.
    asyncio.run(conferma(t0 + timedelta(minutes=30), t0 + timedelta(minutes=90)))
    proposta = attendi(ambiente, tenant, job.job_id, {"completato"}, timeout=15)[2]
    with psycopg.connect(ambiente) as conn:
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        row = conn.execute("SELECT count(*) FROM tec_prenotazione").fetchone()
    assert row is not None and row[0] == 1, "il worker non deve scrivere conferme"
    with pytest.raises(integrity.Conflitto):
        asyncio.run(
            conferma(datetime.fromisoformat(proposta["inizio"]), datetime.fromisoformat(proposta["fine"]))
        )


def test_only_integrity_module_writes_confirmations() -> None:
    """Le scritture su tec_prenotazione passano solo da integrity (conferma rivalidata), mai da jobs o API."""
    scrittori = {
        p.relative_to(SORGENTI).as_posix()
        for p in SORGENTI.rglob("*.py")
        if "migrations" not in p.parts and "tec_prenotazione" in p.read_text(encoding="utf-8")
    }
    assert scrittori == {"integrity.py"}
