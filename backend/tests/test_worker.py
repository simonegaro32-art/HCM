"""Worker eseguibile e testabile separatamente dalle API (CA-ARC-002-01)."""

from __future__ import annotations

import subprocess
import sys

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
