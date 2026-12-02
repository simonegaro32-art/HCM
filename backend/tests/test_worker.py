"""Worker eseguibile e testabile separatamente dalle API (CA-ARC-002-01)."""

from __future__ import annotations

import signal
import subprocess
import sys
import threading

import pytest

from hcm_backend import __version__, worker


def test_heartbeat_job() -> None:
    assert worker.run("heartbeat") == f"worker {__version__} ok"


def test_unknown_job_refused() -> None:
    with pytest.raises(ValueError, match="sconosciuto"):
        worker.run("non-esiste")


def test_worker_runs_as_separate_process() -> None:
    res = subprocess.run(
        [sys.executable, "-m", "hcm_backend.worker", "--once", "heartbeat"],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert res.returncode == 0, res.stderr
    assert "ok" in res.stdout


def test_loop_stops_when_requested() -> None:
    stop = threading.Event()
    timer = threading.Timer(0.3, stop.set)
    timer.start()
    try:
        assert worker.loop("heartbeat", 0.05, stop) >= 2
    finally:
        timer.cancel()


def test_loop_process_stops_on_sigterm() -> None:
    proc = subprocess.Popen(
        [sys.executable, "-m", "hcm_backend.worker", "--loop", "heartbeat", "--every", "0.1"],
        stdout=subprocess.PIPE,
        text=True,
    )
    assert proc.stdout is not None
    assert "ok" in proc.stdout.readline()
    proc.send_signal(signal.SIGTERM)
    out, _ = proc.communicate(timeout=10)
    assert proc.returncode == 0
    assert "worker arrestato" in out


def test_every_must_be_positive() -> None:
    with pytest.raises(SystemExit):
        worker.main(["--loop", "heartbeat", "--every", "0"])
