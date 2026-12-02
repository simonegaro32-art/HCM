"""Metriche di code e backup per gli allarmi (W-ARC-012, CA-ARC-012-01).

Etichette a bassa cardinalità: solo il nome della coda, mai ID di tenant, persone o job.
"""

from __future__ import annotations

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
