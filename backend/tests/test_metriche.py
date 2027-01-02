"""Metriche di code e backup per gli allarmi (W-ARC-012, CA-ARC-012-01).

Etichette a bassa cardinalità: solo il nome della coda, mai ID di tenant, persone o job.
"""

from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import pytest
from prometheus_client import CollectorRegistry

from hcm_backend import jobs, metriche
from tests.conftest import BROKER_URL


def valori(collector: object) -> dict[tuple[str, tuple[tuple[str, str], ...]], float]:
    reg = CollectorRegistry()
    reg.register(collector)  # type: ignore[arg-type]
    return {(s.name, tuple(sorted(s.labels.items()))): s.value for m in reg.collect() for s in m.samples}


def test_backup_failure_keeps_last_success(tmp_path: Path) -> None:
    path = tmp_path / "backup.json"
    assert valori(metriche.StatoBackup(path)) == {("hcm_backup_stato_presente", ()): 0}
    metriche.registra_backup("ok", path, alle=1000.0)
    metriche.registra_backup("fallito", path, alle=2000.0)
    v = valori(metriche.StatoBackup(path))
    assert v[("hcm_backup_ultimo_esito", ())] == 0
    assert v[("hcm_backup_ultimo_successo_timestamp_secondi", ())] == 1000.0
    with pytest.raises(ValueError):
        metriche.registra_backup("forse", path)


def test_unreachable_broker_is_a_metric_not_an_error() -> None:
    v = valori(metriche.StatoCode("amqp://nessuno:nessuno@127.0.0.1:1//"))
    assert v == {("hcm_broker_raggiungibile", ()): 0}


@pytest.mark.broker
def test_blocked_queue_visible_as_messages_without_consumers() -> None:
    """Coda senza worker con messaggi in attesa: è la condizione dell'allarme CodaBloccata."""
    jobs.app.conf.broker_url = BROKER_URL
    with jobs.app.connection_for_write() as conn:
        for q in jobs.app.conf.task_queues:
            q.bind(conn.default_channel).declare()
            q.bind(conn.default_channel).purge()
    try:
        jobs.pubblica(uuid.uuid4(), uuid.uuid4(), jobs.Priorita.P4)
        v = valori(metriche.StatoCode(BROKER_URL))
        assert v[("hcm_broker_raggiungibile", ())] == 1
        assert v[("hcm_coda_messaggi", (("coda", "p4"),))] == 1
        assert v[("hcm_coda_consumatori", (("coda", "p4"),))] == 0
        assert {k[1] for k in v if k[0] == "hcm_coda_messaggi"} == {(("coda", f"p{i}"),) for i in range(1, 5)}
    finally:
        with jobs.app.connection_for_write() as conn:
            for q in jobs.app.conf.task_queues:
                q.bind(conn.default_channel).purge()


def test_api_metric_labels_are_low_cardinality() -> None:
    assert metriche.API_DURATA._labelnames == ("metodo", "rotta", "classe")


# --- archivio continuo del database (FT-10, DEC-223) ---------------------------------------------------


def test_archivio_irraggiungibile_e_una_metrica_non_un_errore() -> None:
    v = valori(metriche.StatoArchivio("postgresql://nessuno@127.0.0.1:1/x"))
    assert v == {("hcm_archivio_leggibile", ()): 0}


@pytest.mark.db
def test_archivio_spento_si_vede_col_ruolo_dell_applicazione(app_dsn: str) -> None:
    v = valori(metriche.StatoArchivio(app_dsn))  # il PostgreSQL delle prove non archivia
    assert v[("hcm_archivio_leggibile", ())] == 1 and v[("hcm_archivio_attivo", ())] == 0
    assert v[("hcm_archivio_segmenti_in_attesa", ())] == 0


@pytest.mark.parametrize(
    ("ultimo", "corrente", "attesa"),
    [
        ("000000010000000000000005", "000000010000000000000006", 0),  # a riposo
        ("000000010000000000000005", "000000010000000000000008", 2),
        ("0000000100000000000000FF", "000000010000000100000001", 1),
        ("000000010000000000000005.00000028.backup", "000000010000000000000007", 1),
        ("000000010000000000000007", "000000020000000000000007", 0),  # appena ripristinato
        ("00000002.history", "000000020000000000000007", 0),
        ("", "000000010000000000000007", 0),
    ],
)
def test_file_in_attesa(monkeypatch: pytest.MonkeyPatch, ultimo: str, corrente: str, attesa: int) -> None:
    class Finta:
        def __enter__(self) -> Finta:
            return self

        def __exit__(self, *_: object) -> None: ...

        def execute(self, _sql: str) -> Finta:
            return self

        def fetchone(self) -> tuple[bool, bool, str, str]:
            return True, False, ultimo, corrente

    monkeypatch.setattr("psycopg.connect", lambda *_a, **_k: Finta())
    assert valori(metriche.StatoArchivio("x"))[("hcm_archivio_segmenti_in_attesa", ())] == attesa


def test_archivia_solo_file_interi_e_non_sovrascrive(tmp_path: Path) -> None:
    script = Path(__file__).parents[2] / "infrastructure/compose/postgres/archivia.sh"
    wal, origine = tmp_path / "wal", tmp_path / "000000010000000000000001"
    wal.mkdir()
    origine.write_bytes(b"intero" * 1000)

    def archivia() -> int:
        comando = ["/bin/sh", str(script), str(origine), origine.name]
        return subprocess.run(comando, env={"HCM_WAL": str(wal), "PATH": "/usr/bin:/bin"}).returncode  # noqa: S603

    (wal / f".{origine.name}.parziale").write_bytes(b"int")  # caduto a meta copia
    assert archivia() == 0 and (wal / origine.name).read_bytes() == origine.read_bytes()
    assert archivia() == 0  # PostgreSQL puo ripeterlo
    assert [f.name for f in wal.iterdir()] == [origine.name]
    origine.write_bytes(b"altro")
    assert archivia() != 0 and (wal / origine.name).read_bytes() == b"intero" * 1000
