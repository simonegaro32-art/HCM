"""Code e priorità dei job (W-ARC-007, REQ-ARC-007; HCM-05 ARC-DES-012/013, ARCH-VAL-002/009).

- Stato autorevole in PostgreSQL (tec_job); RabbitMQ trasporta solo l'identificativo.
- Quattro code: p1 urgenze, p2 ripianificazione, p3 controlli/import, p4 statistiche/export.
- Capacità riservata: il pool "urgente" consuma solo p1, il pool "ordinario" p2 e p3, il pool "statistiche"
  solo p4, un lavoro alla volta (DEC-206): un report lungo non toglie posti al resto e non resta mai fermo.
  Prefetch 1 e ack tardivo: un worker non accumula lavoro e un job interrotto torna in coda.
- Deduplica per (tenant, tipo, chiave); esecuzione idempotente con "presa" atomica del job;
  errori transitori ritentati con backoff fino a max_tentativi; errori permanenti non ritentati.
- Un job pubblicato ma non partito, o con lease scaduta, si ripubblica con riconcilia().
- Azienda disattivata (W-CFG-009, DEC-62): `invia` rifiuta i job nuovi (`AziendaNonAttiva`), la presa non
  prende nessun job (resta `in_coda`, mai eseguito: la riconciliazione lo ripubblica dopo la riattivazione) e
  `riconcilia` non ripubblica nulla. Finestra TOCTOU dichiarata: la verifica e quella della stessa istruzione
  di presa (READ COMMITTED), quindi un job gia preso quando la disattivazione si conferma finisce il suo
  tentativo; non si interrompono i job in corso e il runtime non puo bloccare la riga di `tenant`.
- Job nati prima di una disattivazione (issue #102, DEC-77): ogni job porta la revisione di accesso
  dell'azienda al momento dell'invio; alla presa, se l'azienda nel frattempo e stata disattivata (e
  riattivata), la revisione e diversa e il job diventa `scartato` senza essere eseguito: si rilancia da capo.
- Il correlation ID (W-ARC-012) viaggia in un'intestazione del messaggio e finisce nei log del job;
  i log non contengono parametri, esiti o testo degli errori, solo tipo, stato e classe dell'errore.
"""

from __future__ import annotations

import importlib
import json
import os
import random
import time
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from dataclasses import dataclass
from enum import IntEnum
from typing import Any

from celery import Celery, Task
from celery.signals import worker_init
from kombu.entity import Queue
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import contesto, osservabilita
from hcm_backend.db import sync_url

LEASE_SECONDI = 300
INTESTAZIONE_CORRELAZIONE = "hcm_correlazione"


class Priorita(IntEnum):
    P1 = 1  # urgenze, assenze, guasti
    P2 = 2  # slot e ripianificazione ordinaria
    P3 = 3  # controlli, ricorrenze, importazioni
    P4 = 4  # statistiche ed export

    @property
    def coda(self) -> str:
        return f"p{self.value}"


CODE_URGENTI = [Priorita.P1.coda]
CODE_ORDINARIE = [Priorita.P2.coda, Priorita.P3.coda]
CODE_STATISTICHE = [Priorita.P4.coda]
CODE = CODE_URGENTI + CODE_ORDINARIE + CODE_STATISTICHE


class AziendaNonAttiva(Exception):
    """L'azienda e disattivata: nessun job nuovo (D7-ii). Mai un dato dell'azienda nel messaggio."""


class ErroreTransitorio(Exception):
    """Errore che può risolversi riprovando (rete, risorsa occupata).

    `attesa` = secondi prima del nuovo tentativo (senza: attesa breve crescente)."""

    def __init__(self, messaggio: str = "", attesa: float | None = None) -> None:
        super().__init__(messaggio)
        self.attesa = attesa


Handler = Callable[[dict[str, Any]], dict[str, Any]]
HANDLERS: dict[str, Handler] = {}
# Moduli che registrano gli handler di produzione: caricati alla prima esecuzione, mai dal processo API.
MODULI_HANDLER = (
    "hcm_backend.riesame_job",
    "hcm_backend.controlli",
    "hcm_backend.previsioni_job",
    "hcm_backend.statistiche_job",
)


@dataclass(frozen=True)
class Lavoro:
    """Azienda e identificativo del job in esecuzione, gia verificati alla presa: mai presi dai parametri."""

    tenant_id: uuid.UUID
    job_id: uuid.UUID


_LAVORO: ContextVar[Lavoro | None] = ContextVar("hcm_lavoro", default=None)


def lavoro_corrente() -> Lavoro:
    lavoro = _LAVORO.get()
    if lavoro is None:
        raise RuntimeError("nessun job in esecuzione")
    return lavoro


def _handler(tipo: str) -> Handler:
    if tipo not in HANDLERS:
        for modulo in MODULI_HANDLER:
            importlib.import_module(modulo)
    if tipo not in HANDLERS:
        raise LookupError(f"tipo di job sconosciuto: {tipo}")
    return HANDLERS[tipo]


def registra(tipo: str) -> Callable[[Handler], Handler]:
    def deco(fn: Handler) -> Handler:
        HANDLERS[tipo] = fn
        return fn

    return deco


def crea_app(broker_url: str | None = None) -> Celery:
    app = Celery("hcm", broker=broker_url or os.environ.get("HCM_BROKER_URL", "amqp://localhost//"))
    app.conf.update(
        task_queues=[Queue(q) for q in CODE],
        task_default_queue=Priorita.P3.coda,
        task_acks_late=True,
        task_reject_on_worker_lost=True,
        worker_prefetch_multiplier=1,
        task_serializer="json",
        accept_content=["json"],
        result_backend=None,
        task_ignore_result=True,
        broker_connection_retry_on_startup=True,
    )
    return app


app = crea_app()
_ENGINES: dict[str, Engine] = {}
# Stato dell'azienda del contesto corrente (RLS: il runtime vede solo la propria, la manutenzione l'elenco).
_ATTIVA = text("SELECT status = 'attivo' FROM tenant WHERE id = :t")
_RILANCIA = text(
    "UPDATE tec_job SET stato = 'in_coda', tentativi = 0, errore = NULL, esito = NULL, lease_fino = NULL, "
    "parametri = CAST(:par AS jsonb), max_tentativi = :m, priorita = :p, aggiornato_il = now(), "
    "tenant_access_revision = (SELECT access_revision FROM tenant WHERE id = :t) "
    "WHERE tipo = :tipo AND chiave_dedup = :k "
    "AND (stato = 'scartato' OR (:falliti AND stato = 'fallito')) RETURNING id, tenant_access_revision"
)
# Job in coda (o con lease scaduta) nato in una revisione di accesso diversa da quella attuale: scartato.
_SCARTA = text(
    "UPDATE tec_job SET stato = 'scartato', errore = 'azienda_disattivata_dopo_l_invio', lease_fino = NULL, "
    "aggiornato_il = now() WHERE id = :id "
    "AND (stato = 'in_coda' OR (stato = 'in_esecuzione' AND lease_fino < now())) "
    "AND tenant_access_revision IS DISTINCT FROM (SELECT access_revision FROM tenant WHERE id = :t) "
    "AND tenant_access_revision IS NOT NULL RETURNING id"
)
_DSN_WORKER: str | None = None


def configura_worker(dsn: str) -> None:
    """DSN usato dai worker. Il messaggio nel broker non contiene mai credenziali, solo id e tenant."""
    global _DSN_WORKER
    _DSN_WORKER = dsn


def dsn_worker(dsn: str | None = None) -> str:
    dsn = dsn or _DSN_WORKER or os.environ.get("HCM_DATABASE_URL")
    if not dsn:
        raise RuntimeError("HCM_DATABASE_URL non impostata per il worker")
    return dsn


def _engine(dsn: str | None = None) -> Engine:
    dsn = dsn_worker(dsn)
    if dsn not in _ENGINES:
        _ENGINES[dsn] = create_engine(sync_url(dsn), pool_pre_ping=True, hide_parameters=True)
    return _ENGINES[dsn]


@dataclass(frozen=True)
class Invio:
    job_id: uuid.UUID
    nuovo: bool


def invia(
    dsn: str,
    tenant_id: uuid.UUID,
    tipo: str,
    priorita: Priorita,
    chiave_dedup: str,
    parametri: dict[str, Any] | None = None,
    max_tentativi: int = 3,
    rilancia_falliti: bool = False,
) -> Invio:
    """Crea il job (o restituisce quello esistente con la stessa chiave) e lo pubblica se nuovo.
    `rilancia_falliti`: un job che ha finito i tentativi riparte da capo, finche chi lo chiede lo richiede."""
    with contesto.transazione(_engine(dsn), tenant_id) as conn:
        if conn.execute(_ATTIVA, {"t": tenant_id}).scalar() is not True:
            raise AziendaNonAttiva
        row = conn.execute(
            text(
                "INSERT INTO tec_job (tenant_id, tipo, priorita, chiave_dedup, parametri, max_tentativi, "
                "tenant_access_revision) VALUES (:t, :tipo, :p, :k, CAST(:par AS jsonb), :m, "
                "(SELECT access_revision FROM tenant WHERE id = :t)) "
                "ON CONFLICT (tenant_id, tipo, chiave_dedup) DO NOTHING RETURNING id, tenant_access_revision"
            ),
            {
                "t": tenant_id,
                "tipo": tipo,
                "p": int(priorita),
                "k": chiave_dedup,
                "par": json.dumps(parametri or {}),
                "m": max_tentativi,
            },
        ).one_or_none()
        if row is None:
            # Un job `scartato` (azienda disattivata dopo l'invio, #102) si rilancia da capo con gli stessi
            # tipo e chiave: torna in coda con la revisione di accesso e i parametri di adesso.
            row = conn.execute(
                _RILANCIA,
                {
                    "tipo": tipo,
                    "k": chiave_dedup,
                    "t": tenant_id,
                    "par": json.dumps(parametri or {}),
                    "m": max_tentativi,
                    "p": int(priorita),
                    "falliti": rilancia_falliti,
                },
            ).one_or_none()
            if row is None:
                existing = conn.execute(
                    text("SELECT id FROM tec_job WHERE tipo = :tipo AND chiave_dedup = :k"),
                    {"tipo": tipo, "k": chiave_dedup},
                ).scalar_one()
                return Invio(existing, False)
        if row.tenant_access_revision is None:  # fail closed: un job nuovo porta sempre la revisione
            raise RuntimeError("tec_job senza revisione di accesso dell'azienda")
    pubblica(tenant_id, row.id, priorita)
    return Invio(row.id, True)


_ACCODA = text(
    "INSERT INTO tec_job (id, tenant_id, tipo, priorita, chiave_dedup, parametri, max_tentativi, tenant_access_revision) "  # noqa: E501
    "VALUES (:id, :t, :tipo, :p, :k, '{}', :m, (SELECT access_revision FROM tenant WHERE id = :t))"
)


async def accoda(
    conn: AsyncConnection,
    tenant_id: uuid.UUID,
    job_id: uuid.UUID,
    tipo: str,
    priorita: Priorita,
    chiave: str,
    max_tentativi: int = 3,
) -> None:
    """Un job nella transazione di chi chiama: nasce solo se il resto si conferma. Poi va pubblicato con `pubblica`."""  # noqa: E501
    await conn.execute(
        _ACCODA,
        {"id": job_id, "t": tenant_id, "tipo": tipo, "p": int(priorita), "k": chiave, "m": max_tentativi},
    )


def pubblica(tenant_id: uuid.UUID, job_id: uuid.UUID, priorita: Priorita, ritardo: float = 0) -> None:
    cid = osservabilita.correlazione_corrente() or osservabilita.nuovo_id()
    esegui.apply_async(
        args=[str(tenant_id), str(job_id)],
        queue=priorita.coda,
        countdown=ritardo,
        headers={INTESTAZIONE_CORRELAZIONE: cid},
    )


@worker_init.connect
def _log_worker(**_: Any) -> None:
    osservabilita.configura("worker")


@app.task(name="hcm.esegui_job", bind=True)
def esegui(self: Task, tenant: str, job: str) -> str:
    """Esegue un job una sola volta anche se il messaggio arriva più volte."""
    cid = osservabilita.id_valido(self.request.get(INTESTAZIONE_CORRELAZIONE))
    osservabilita.lega_correlazione(cid)
    try:
        return _esegui(tenant, job)
    finally:
        osservabilita.sciogli_correlazione()


def _esegui(tenant: str, job: str) -> str:
    engine = _engine()
    inizio = time.monotonic()
    try:
        tenant_id = contesto.tenant_di(uuid.UUID(tenant))
        uuid.UUID(job)
    except (ValueError, contesto.ErroreContestoTenant):
        # Messaggio malformato o alterato: non si esegue e non si ritenta (nessun dato nel log).
        osservabilita.log().warning("job.messaggio_non_valido")
        return "rifiutato"
    with contesto.transazione(engine, tenant_id) as conn:
        claimed = conn.execute(
            text(
                "UPDATE tec_job SET stato = 'in_esecuzione', tentativi = tentativi + 1, "
                "lease_fino = now() + make_interval(secs => :lease), aggiornato_il = now() "
                "WHERE id = :id AND (stato = 'in_coda' OR (stato = 'in_esecuzione' AND lease_fino < now())) "
                "AND EXISTS (SELECT 1 FROM tenant WHERE id = tec_job.tenant_id AND status = 'attivo' "
                "AND (tec_job.tenant_access_revision IS NULL "
                "OR tec_job.tenant_access_revision = tenant.access_revision)) "
                "RETURNING tipo, priorita, parametri, tentativi, max_tentativi"
            ),
            {"id": job, "lease": LEASE_SECONDI},
        ).one_or_none()
        attiva = claimed is not None or conn.execute(_ATTIVA, {"t": tenant_id}).scalar() is True
        scartato = (
            claimed is None
            and attiva
            and conn.execute(_SCARTA, {"id": job, "t": tenant_id}).one_or_none() is not None
        )
    if scartato:  # nato prima di una disattivazione: mai eseguito, si rilancia da capo (#102)
        osservabilita.log().info("job.scartato", job_id=job)
        return "scartato"
    if claimed is None:
        if not attiva:  # D7-ii: il job resta com'e (in coda), non si esegue
            osservabilita.log().info("job.azienda_non_attiva", job_id=job)
            return "azienda_non_attiva"
        osservabilita.log().info("job.duplicato", job_id=job)
        return "duplicato"
    osservabilita.lega_job(job, claimed.tipo)
    stato, esito, errore, ripubblica, classe_errore = "completato", None, None, False, None
    attesa: float | None = None
    segno = _LAVORO.set(Lavoro(tenant_id, uuid.UUID(job)))
    try:
        esito = _handler(claimed.tipo)(dict(claimed.parametri))
    except ErroreTransitorio as exc:
        errore, classe_errore = f"transitorio: {exc}", exc.__class__.__name__
        if claimed.tentativi < claimed.max_tentativi:
            stato, ripubblica, attesa = "in_coda", True, exc.attesa
        else:
            stato = "fallito"
    except Exception as exc:  # errore permanente: nessun retry cieco (ARC-DES-013)
        stato, errore = "fallito", f"permanente: {exc.__class__.__name__}: {exc}"
        classe_errore = exc.__class__.__name__
    finally:
        _LAVORO.reset(segno)
    # Nel log solo dati tecnici: niente parametri, esito o testo dell'errore (ARC-DES-029).
    osservabilita.log().info(
        "job.eseguito",
        stato=stato,
        tentativo=claimed.tentativi,
        priorita=claimed.priorita,
        classe_errore=classe_errore,
        durata_ms=round((time.monotonic() - inizio) * 1000),
    )
    with contesto.transazione(engine, tenant_id) as conn:
        scritto = conn.execute(
            text(
                "UPDATE tec_job SET stato = :s, esito = CAST(:e AS jsonb), errore = :err, lease_fino = NULL, "
                "aggiornato_il = now() WHERE id = :id AND stato = 'in_esecuzione' AND tentativi = :n"
            ),
            {
                "n": claimed.tentativi,
                "s": stato,
                "e": json.dumps(esito) if esito is not None else None,
                "err": errore,
                "id": job,
            },
        )
    if not scritto.rowcount:  # presa scaduta: il job e gia di un altro worker, che ne scrive l'esito
        osservabilita.log().warning("job.presa_persa", job_id=job)
        return "presa_persa"
    if ripubblica:
        backoff = min(30.0, 0.2 * 2 ** (claimed.tentativi - 1)) * (1 + random.random() / 2)  # noqa: S311
        if attesa is not None:
            backoff = attesa
        pubblica(tenant_id, uuid.UUID(job), Priorita(claimed.priorita), backoff)
    return stato


def riconcilia(dsn: str, tenant_id: uuid.UUID, piu_vecchi_di_secondi: float = 60) -> list[uuid.UUID]:
    """Ripubblica i job in coda da troppo tempo o con lease scaduta (worker caduto, pubblicazione persa).

    Duplicati innocui: l'esecuzione prende il job una sola volta.
    """
    with contesto.transazione(_engine(dsn), tenant_id) as conn:
        if conn.execute(_ATTIVA, {"t": tenant_id}).scalar() is not True:
            return []  # azienda disattivata: nulla da ripubblicare finche non e riattivata
        rows = conn.execute(
            text(
                "SELECT id, priorita FROM tec_job WHERE "
                "(stato = 'in_coda' AND aggiornato_il < now() - make_interval(secs => :s)) "
                "OR (stato = 'in_esecuzione' AND lease_fino < now())"
            ),
            {"s": piu_vecchi_di_secondi},
        ).all()
    for r in rows:
        pubblica(tenant_id, r.id, Priorita(r.priorita))
    return [r.id for r in rows]


def riconcilia_tutti(
    dsn_manutenzione: str, piu_vecchi_di_secondi: float = 60
) -> contesto.RisultatoManutenzione[list[uuid.UUID]]:
    """Riconcilia i job di tutti i tenant con il ruolo di manutenzione (residuo M02, W-ARC-005).

    Il ruolo non bypassa la RLS: legge l'elenco degli id e, per ciascun tenant, imposta il contesto
    con lo stesso helper dei percorsi normali. Il guasto di un tenant non ferma gli altri.
    """
    return contesto.per_ogni_tenant(
        _engine(dsn_manutenzione), lambda t: riconcilia(dsn_manutenzione, t, piu_vecchi_di_secondi)
    )
