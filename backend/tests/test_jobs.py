"""Code e priorità dei job con RabbitMQ e PostgreSQL reali (CA-ARC-007-01; ARCH-VAL-002, ARCH-VAL-009).

Worker Celery avviati nel processo di test con gli stessi pool della produzione:
"urgente" (solo p1, 1 slot), "ordinario" (p2, p3, 2 slot) e "statistiche" (solo p4, 1 slot).
Handler di prova sintetici.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import psycopg
import pytest

from hcm_backend import jobs, migrate, osservabilita
from tests.conftest import BROKER_URL, nuovo_tenant

pytestmark = [pytest.mark.db, pytest.mark.broker]
BACKEND = Path(__file__).resolve().parents[1]


def avvia_worker(nome: str, code: list[str], slot: int, dsn: str) -> subprocess.Popen[bytes]:
    env = {
        **os.environ,
        "HCM_DATABASE_URL": dsn,
        "HCM_BROKER_URL": BROKER_URL or "",
        "PYTHONPATH": str(BACKEND),
    }
    cmd = [sys.executable, "-m", "celery", "-A", "hcm_backend.jobs", "worker"]
    cmd += ["--include", "tests.jobs_prova", "-Q", ",".join(code), "-c", str(slot), "-P", "threads"]
    cmd += ["-n", f"{nome}@test", "--loglevel", "WARNING", "--without-gossip", "--without-mingle"]
    cmd += ["--without-heartbeat"]
    return subprocess.Popen(cmd, cwd=BACKEND, env=env)  # noqa: S603 (comando fisso del test)


@pytest.fixture(scope="module")
def ambiente(owner_dsn: str, app_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    jobs.app.conf.broker_url = BROKER_URL
    with jobs.app.connection_for_write() as conn:
        for q in jobs.app.conf.task_queues:
            q.bind(conn.default_channel).declare()
            q.bind(conn.default_channel).purge()
    workers = [
        avvia_worker("urgente", jobs.CODE_URGENTI, 1, app_dsn),
        avvia_worker("ordinario", jobs.CODE_ORDINARIE, 2, app_dsn),
        avvia_worker("statistiche", jobs.CODE_STATISTICHE, 1, app_dsn),
    ]
    time.sleep(4)
    assert all(w.poll() is None for w in workers), "worker non partiti"
    try:
        yield app_dsn
    finally:
        for w in workers:
            w.terminate()
        for w in workers:
            w.wait(timeout=30)
        migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def traccia(tmp_path: Path) -> Iterator[Path]:
    yield tmp_path / "traccia.txt"


def esecuzioni(path: Path) -> int:
    return len(path.read_text(encoding="utf-8").splitlines()) if path.exists() else 0


def stato(dsn: str, tenant: uuid.UUID, job: uuid.UUID) -> tuple[Any, ...]:
    with psycopg.connect(dsn) as conn:
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        row = conn.execute(
            "SELECT stato, tentativi, esito, errore FROM tec_job WHERE id = %s", (job,)
        ).fetchone()
    assert row is not None
    return tuple(row)


def attendi(
    dsn: str, tenant: uuid.UUID, job: uuid.UUID, stati: set[str], timeout: float = 30
) -> tuple[Any, ...]:
    fine = time.monotonic() + timeout
    while time.monotonic() < fine:
        s = stato(dsn, tenant, job)
        if s[0] in stati:
            return s
        time.sleep(0.05)
    raise AssertionError(f"job {job} ancora in {stato(dsn, tenant, job)}")


def test_p1_served_while_p4_saturated_and_p4_not_starved(ambiente: str, tmp_path: Path) -> None:
    """ARCH-VAL-002: P4 saturata, P1 servita subito, P2 non attende la fine di P4, P4 completata."""
    tenant = nuovo_tenant()
    par = {"traccia": str(tmp_path / "t"), "secondi": 0.4}
    p4 = [jobs.invia(ambiente, tenant, "prova.attesa", jobs.Priorita.P4, f"p4-{i}", par) for i in range(16)]
    time.sleep(0.5)
    inviato = time.time()
    p1 = jobs.invia(ambiente, tenant, "prova.attesa", jobs.Priorita.P1, "p1", {**par, "secondi": 0})
    esito_p1 = attendi(ambiente, tenant, p1.job_id, {"completato"}, timeout=5)
    assert esito_p1[2]["alle"] - inviato < 2.0
    p2 = jobs.invia(ambiente, tenant, "prova.attesa", jobs.Priorita.P2, "p2", {**par, "secondi": 0})
    attendi(ambiente, tenant, p2.job_id, {"completato"}, timeout=10)
    in_attesa = sum(1 for j in p4 if stato(ambiente, tenant, j.job_id)[0] != "completato")
    assert in_attesa > 0, "P2 avrebbe dovuto completarsi prima della fine di tutti i P4"
    for j in p4:
        attendi(ambiente, tenant, j.job_id, {"completato"}, timeout=30)


def test_dedup_and_duplicate_delivery_execute_once(ambiente: str, traccia: Path) -> None:
    tenant = nuovo_tenant()
    par = {"traccia": str(traccia), "secondi": 0.2}
    first = jobs.invia(ambiente, tenant, "prova.attesa", jobs.Priorita.P3, "stessa-chiave", par)
    second = jobs.invia(ambiente, tenant, "prova.attesa", jobs.Priorita.P3, "stessa-chiave", par)
    assert first.nuovo and not second.nuovo and first.job_id == second.job_id
    jobs.pubblica(tenant, first.job_id, jobs.Priorita.P3)  # consegne duplicate del trasporto
    jobs.pubblica(tenant, first.job_id, jobs.Priorita.P3)
    s = attendi(ambiente, tenant, first.job_id, {"completato"})
    time.sleep(1.0)
    assert esecuzioni(traccia) == 1 and s[1] == 1


def test_transient_errors_retried_then_completed(ambiente: str, traccia: Path) -> None:
    tenant = nuovo_tenant()
    j = jobs.invia(
        ambiente,
        tenant,
        "prova.transitorio",
        jobs.Priorita.P2,
        "t",
        {"traccia": str(traccia), "fallimenti": 2},
    )
    s = attendi(ambiente, tenant, j.job_id, {"completato", "fallito"})
    assert s[0] == "completato" and s[1] == 3 and s[2] == {"tentativi": 3}


def test_transient_errors_stop_at_max_attempts(ambiente: str, traccia: Path) -> None:
    tenant = nuovo_tenant()
    par = {"traccia": str(traccia), "fallimenti": 9}
    j = jobs.invia(ambiente, tenant, "prova.transitorio", jobs.Priorita.P2, "t", par, max_tentativi=2)
    s = attendi(ambiente, tenant, j.job_id, {"fallito"})
    assert s[1] == 2 and "transitorio" in s[3]
    time.sleep(1.5)
    assert esecuzioni(traccia) == 2


def test_permanent_error_not_retried(ambiente: str, traccia: Path) -> None:
    tenant = nuovo_tenant()
    j = jobs.invia(ambiente, tenant, "prova.permanente", jobs.Priorita.P3, "x", {"traccia": str(traccia)})
    s = attendi(ambiente, tenant, j.job_id, {"fallito"})
    assert s[1] == 1 and "permanente" in s[3]
    time.sleep(0.5)
    assert esecuzioni(traccia) == 1


def test_crashed_worker_job_recovered_once(ambiente: str, traccia: Path) -> None:
    """ARCH-VAL-009: job preso da un worker caduto (lease scaduta) viene ripreso una sola volta."""
    tenant = nuovo_tenant()
    with psycopg.connect(ambiente) as conn:
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        row = conn.execute(
            "INSERT INTO tec_job (tenant_id, tipo, priorita, chiave_dedup, parametri, stato, tentativi, "
            "lease_fino) VALUES (%s, 'prova.attesa', 3, 'c', %s, 'in_esecuzione', 1, "
            "now() - interval '1 second') RETURNING id",
            (tenant, psycopg.types.json.Jsonb({"traccia": str(traccia), "secondi": 0})),
        ).fetchone()
    assert row is not None
    job_id = row[0]
    assert jobs.riconcilia(ambiente, tenant) == [job_id]
    jobs.pubblica(tenant, job_id, jobs.Priorita.P3)  # anche un duplicato della ripubblicazione
    s = attendi(ambiente, tenant, job_id, {"completato"})
    time.sleep(1.0)
    assert esecuzioni(traccia) == 1 and s[1] == 2
    assert jobs.riconcilia(ambiente, tenant) == []


def test_correlation_id_travels_from_sender_to_job(ambiente: str, traccia: Path) -> None:
    """W-ARC-012: il correlation ID di chi invia arriva al job, senza passare dai parametri."""
    tenant = nuovo_tenant()
    osservabilita.lega_correlazione("prova-correlazione-0001")
    try:
        j = jobs.invia(
            ambiente, tenant, "prova.correlazione", jobs.Priorita.P2, "c", {"traccia": str(traccia)}
        )
    finally:
        osservabilita.sciogli_correlazione()
    s = attendi(ambiente, tenant, j.job_id, {"completato"})
    assert s[2] == {"correlation_id": "prova-correlazione-0001"}
