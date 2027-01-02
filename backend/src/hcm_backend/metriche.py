"""Metriche Prometheus (W-ARC-012, REQ-ARC-012; HCM-05 ARC-DES-029; HCM-10 INF-023/024).

- API: durata delle richieste per metodo, rotta (modello, non il percorso con gli ID) e classe di stato.
- Code: messaggi in attesa e consumatori per coda, letti dal broker a ogni raccolta.
- Backup: esito dell'ultimo backup e ora dell'ultimo successo, da un file di stato scritto dal
  processo di backup (`registra_backup`).
- Archivio continuo del database: acceso, fallito, quanti file aspettano (DEC-223).
Etichette a bassa cardinalità: mai ID di tenant, pazienti, operatori, visite o sessioni.

- Piu processi dell'API (DEC-217): con `PROMETHEUS_MULTIPROC_DIR` ogni processo scrive i suoi conti in quella
  cartella e uno solo li espone, sommati. Se quel processo muore, la porta passa a chi lo sostituisce.

Uso: python -m hcm_backend.metriche serve [--porta 9100]
     python -m hcm_backend.metriche backup --esito ok|fallito
"""

from __future__ import annotations

import argparse
import contextlib
import errno
import json
import os
import signal
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from prometheus_client import REGISTRY, CollectorRegistry, Counter, Histogram, start_http_server
from prometheus_client.core import GaugeMetricFamily
from prometheus_client.multiprocess import MultiProcessCollector, mark_process_dead
from prometheus_client.registry import Collector

from hcm_backend import osservabilita

API_DURATA = Histogram(
    "hcm_api_durata_secondi",
    "Durata delle richieste API",
    ["metodo", "rotta", "classe"],
    buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0),
)
# Audit di sicurezza (W-SEC-009): contatori senza etichette, mai un riferimento ad aziende o persone.
AUDIT_SCRITTURA_FALLITA = Counter(
    "hcm_audit_scrittura_fallita_total",
    "Scritture dell'audit di una negazione non riuscite (risposta invariata)",
)
AUDIT_NON_REGISTRATO = Counter(
    "hcm_audit_non_registrato_total", "Eventi di audit non registrati perche il database non e configurato"
)
STATO_DIR_DEFAULT = "/var/lib/hcm-stato"


def file_backup() -> Path:
    return Path(os.environ.get("HCM_STATO_DIR", STATO_DIR_DEFAULT)) / "backup.json"


def registra_backup(esito: str, path: Path | None = None, alle: float | None = None) -> None:
    """Scrive l'esito di un backup (ok/fallito), conservando l'ora dell'ultimo successo."""
    if esito not in {"ok", "fallito"}:
        raise ValueError("esito deve essere ok o fallito")
    path = path or file_backup()
    alle = time.time() if alle is None else alle
    precedente: dict[str, Any] = {}
    if path.exists():
        precedente = json.loads(path.read_text(encoding="utf-8"))
    stato = {
        "esito": esito,
        "alle": alle,
        "ultimo_successo": alle if esito == "ok" else precedente.get("ultimo_successo"),
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(stato), encoding="utf-8")
    tmp.replace(path)
    osservabilita.log().info("backup.registrato", risultato=esito)


class StatoBackup(Collector):
    def __init__(self, path: Path | None = None) -> None:
        self.path = path

    def collect(self) -> Iterator[GaugeMetricFamily]:
        path = self.path or file_backup()
        presente = GaugeMetricFamily("hcm_backup_stato_presente", "1 se esiste un esito di backup registrato")
        try:
            stato = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            presente.add_metric([], 0)
            yield presente
            return
        presente.add_metric([], 1)
        yield presente
        esito = GaugeMetricFamily("hcm_backup_ultimo_esito", "Esito dell'ultimo backup: 1 ok, 0 fallito")
        esito.add_metric([], 1 if stato.get("esito") == "ok" else 0)
        yield esito
        if stato.get("ultimo_successo") is not None:
            ultimo = GaugeMetricFamily(
                "hcm_backup_ultimo_successo_timestamp_secondi", "Ora (Unix) dell'ultimo backup riuscito"
            )
            ultimo.add_metric([], float(stato["ultimo_successo"]))
            yield ultimo


def _segmento(nome: str) -> int | None:
    """Posizione di un file dell'archivio (16 MB l'uno), senza la timeline; None per i file `.history`."""
    try:
        return int(nome[8:16], 16) * 256 + int(nome[16:24], 16)
    except ValueError:
        return None


class StatoArchivio(Collector):
    """L'archivio continuo di PostgreSQL, da cui dipende quanto si perde in un guasto (FT-10; DEC-223).

    Conta i file gia pieni che l'archivio non ha ancora: zero quando il database riposa."""

    def __init__(self, url: str) -> None:
        self.url = url

    def collect(self) -> Iterator[GaugeMetricFamily]:
        import psycopg  # import locale: l'API non apre questa connessione

        leggibile = GaugeMetricFamily("hcm_archivio_leggibile", "1 se lo stato dell'archivio si legge")
        try:
            with psycopg.connect(self.url, connect_timeout=5, options="-c statement_timeout=5000") as conn:
                riga = conn.execute(
                    "SELECT current_setting('archive_mode') <> 'off' AND "
                    "(SELECT setting::int BETWEEN 1 AND 300 FROM pg_settings "
                    "WHERE name = 'archive_timeout'), "
                    "COALESCE(last_failed_time > COALESCE(last_archived_time, '-infinity'), false), "
                    "COALESCE(last_archived_wal, ''), pg_walfile_name(pg_current_wal_lsn()) "
                    "FROM pg_stat_archiver"
                ).fetchone()
        except Exception as exc:  # database giu: lo dice la metrica, non un'eccezione
            osservabilita.log().warning("metriche.archivio_non_leggibile", errore=exc.__class__.__name__)
            riga = None
        leggibile.add_metric([], 0 if riga is None else 1)
        yield leggibile
        if riga is None:
            return
        ultimo, corrente = _segmento(riga[2]), _segmento(riga[3])
        attesa = 0 if ultimo is None or corrente is None else max(0, corrente - ultimo - 1)
        for nome, testo, valore in (
            (
                "hcm_archivio_attivo",
                "1 se l'archivio e acceso e chiude un file ogni 5 minuti",
                riga[0],
            ),
            ("hcm_archivio_fallito", "1 se l'ultimo tentativo di archiviare e fallito", riga[1]),
            ("hcm_archivio_segmenti_in_attesa", "File pieni che l'archivio non ha ancora", attesa),
        ):
            m = GaugeMetricFamily(nome, testo)
            m.add_metric([], float(valore))
            yield m


class StatoCode(Collector):
    """Legge dal broker messaggi pronti e consumatori di ogni coda (dichiarazione passiva)."""

    def __init__(self, broker_url: str | None = None) -> None:
        self.broker_url = broker_url

    def collect(self) -> Iterator[GaugeMetricFamily]:
        from kombu.connection import Connection  # import locale: l'API non carica il client del broker

        from hcm_backend import jobs

        messaggi = GaugeMetricFamily("hcm_coda_messaggi", "Messaggi in attesa nella coda", labels=["coda"])
        consumatori = GaugeMetricFamily("hcm_coda_consumatori", "Worker collegati alla coda", labels=["coda"])
        raggiungibile = GaugeMetricFamily("hcm_broker_raggiungibile", "1 se il broker risponde")
        try:
            url = self.broker_url or os.environ.get("HCM_BROKER_URL", "amqp://localhost//")
            with Connection(url, connect_timeout=5) as conn:
                conn.ensure_connection(max_retries=1)
                canale = conn.default_channel
                for coda in jobs.CODE:
                    ok = canale.queue_declare(queue=coda, passive=True)
                    messaggi.add_metric([coda], ok.message_count)
                    consumatori.add_metric([coda], ok.consumer_count)
            raggiungibile.add_metric([], 1)
        except Exception as exc:  # broker giù o coda assente: lo dice la metrica, non un'eccezione
            osservabilita.log().warning("metriche.broker_non_raggiungibile", errore=exc.__class__.__name__)
            raggiungibile.add_metric([], 0)
            yield raggiungibile
            return
        yield messaggi
        yield consumatori
        yield raggiungibile


def avvia_server(porta: int) -> bool:
    """Espone le misure. Con piu processi dell'API lo fa il primo che arriva; gli altri danno False."""
    cartella = os.environ.get("PROMETHEUS_MULTIPROC_DIR")
    registro = CollectorRegistry() if cartella else REGISTRY
    if cartella:
        MultiProcessCollector(registro)
        for f in Path(cartella).glob(
            "gauge_live*.db"
        ):  # lo stato di chi e morto non vale piu; i conti restano
            pid = int(f.stem.rpartition("_")[2])
            if not Path(f"/proc/{pid}").exists():
                with contextlib.suppress(FileNotFoundError):  # un altro processo lo ha gia tolto
                    mark_process_dead(pid)
    try:
        start_http_server(porta, addr="0.0.0.0", registry=registro)  # noqa: S104 (rete interna del container)
    except OSError as exc:
        if cartella and exc.errno == errno.EADDRINUSE:
            return False
        raise
    return True


def serve(porta: int) -> None:
    osservabilita.configura("metriche")
    REGISTRY.register(StatoCode())
    REGISTRY.register(StatoBackup())
    if url := os.environ.get("HCM_DATABASE_URL"):
        REGISTRY.register(StatoArchivio(url))
    avvia_server(porta)
    osservabilita.log().info("metriche.avviato", porta=porta)
    fine = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: fine.set())
    signal.signal(signal.SIGINT, lambda *_: fine.set())
    fine.wait()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="hcm_backend.metriche")
    sub = parser.add_subparsers(dest="comando", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--porta", type=int, default=9100)
    b = sub.add_parser("backup")
    b.add_argument("--esito", choices=["ok", "fallito"], required=True)
    args = parser.parse_args(argv)
    if args.comando == "serve":
        serve(args.porta)
    else:
        osservabilita.configura("backup")
        registra_backup(args.esito)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
