# ruff: noqa: E501, S311, S603, S607 (testo lungo; seme fisso; comandi fissi; SQL di sole costanti)
"""Oltre il limite, picchi, telefoni che tornano in rete, guasti sotto carico e ore di lavoro continuo (LD-03…LD-09, FT-08,
ARCH-VAL-002, ARCH-VAL-020; REQ-ARC-019, REQ-ARC-007; DoR M11 §6; DEC-217, DEC-218). Dati SINTETICI di `misure_sintetiche`; pytest non lo
raccoglie. Prima `python -m tests.benchmark_carico prepara grande --admin DSN`; serve anche RabbitMQ (`HCM_BROKER_URL`). Da `backend/`:

    python -m tests.benchmark_limite limite --admin DSN --uscita limite.json      # LD-03: gradini fino a saturare, poi di nuovo pochi
    python -m tests.benchmark_limite picco --admin DSN --uscita picco.json        # LD-04, LD-07: accessi, urgenze e telefoni tutti insieme
    python -m tests.benchmark_limite lavori --admin DSN --uscita lavori.json      # LD-06, LD-08, ARCH-VAL-002: urgenze mentre P4 e piena
    python -m tests.benchmark_limite guasti --admin DSN --pgdata DIR --uscita guasti.json   # LD-09, FT-08: ferma davvero code e database
    python -m tests.benchmark_limite durata --admin DSN --minuti 120 --uscita durata.json   # LD-05
    python -m tests.benchmark_limite registri --admin DSN --uscita registri.json  # ARCH-VAL-020: quanto pesano registri e misure

`guasti` ferma e riaccende il PostgreSQL di `--pgdata` e RabbitMQ: solo su una macchina usa e getta."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import httpx
import psycopg

from hcm_backend import jobs, metriche, realtime
from tests import benchmark_carico as bc
from tests import misure_sintetiche as ms
from tests.auth_ambiente import PWD
from tests.benchmark_motore import ambiente, percentile
from tests.pian_ambiente import se, verifica

BROKER = os.environ.get("HCM_BROKER_URL", "")
MISURA = ms.MISURE["grande"]
PROCESSI = 3
SEPARATI = (("urgente", "p1", 2), ("ordinario", "p2,p3", 2), ("statistiche", "p4", 1))
COMPATTI = (("unico", "p1,p2,p3,p4", 5),)
Righe = list[tuple[str, float, str, float]]


def app_dsn(admin: str) -> str:
    return bc._dsn(admin, MISURA.nome, f"{bc.APP}:{bc.APP_PW}")


def uno(admin: str, sql: str, *p: Any) -> Any:
    with psycopg.connect(bc._dsn(admin, MISURA.nome)) as c:
        riga = c.execute(sql, p).fetchone()
        assert riga is not None
        return riga[0]


def riassunto(righe: Righe) -> dict[str, Any]:
    """Quante richieste, com'e andata e in quanto tempo; «pagine» e tutto tranne orari e statistiche."""
    per: dict[str, Righe] = defaultdict(list)
    for x in righe:
        per[x[0]].append(x)
        if not x[0].startswith(bc.PESANTI):
            per["tutte le pagine"].append(x)
    return {
        che: {
            "misure": len(v), "p50_s": round(percentile([x[1] for x in v], 0.5), 3), "p95_s": round(percentile([x[1] for x in v], 0.95), 3),
            "max_s": round(max(x[1] for x in v), 3), "esiti": dict(Counter(x[2] for x in v)),
        }
        for che, v in sorted(per.items())
    }  # fmt: skip


@contextlib.contextmanager
def lavoratori(
    admin: str, pool: tuple[tuple[str, str, int], ...]
) -> Iterator[dict[str, subprocess.Popen[bytes]]]:
    """Gli stessi processi del compose, piu i lavori di prova. Le code partono vuote."""
    jobs.app.conf.broker_url = BROKER
    with jobs.app.connection_for_write() as conn:
        for q in jobs.app.conf.task_queues:
            q.bind(conn.default_channel).declare()
            q.bind(conn.default_channel).purge()
    accesi = {n: avvia(admin, n, code, slot) for n, code, slot in pool}
    time.sleep(5)
    try:
        yield accesi
    finally:
        for p in accesi.values():
            p.terminate()
        for p in accesi.values():
            p.wait(timeout=60)


def avvia(admin: str, nome: str, code: str, slot: int) -> subprocess.Popen[bytes]:
    env = {**os.environ, "HCM_DATABASE_URL": app_dsn(admin), "PYTHONPATH": os.pathsep.join(sys.path)}
    cmd = [
        sys.executable,
        "-m",
        "celery",
        "-A",
        "hcm_backend.jobs",
        "worker",
        "--include",
        "tests.jobs_prova",
        "-Q",
        code,
    ]
    cmd += [
        "-c",
        str(slot),
        "-P",
        "threads",
        "-n",
        f"{nome}-{uuid.uuid4().hex[:6]}@carico",
        "--loglevel",
        "ERROR",
        "--without-gossip",
        "--without-mingle",
    ]
    return subprocess.Popen(cmd, env=env, stdout=subprocess.DEVNULL)


def _client(base: str) -> httpx.AsyncClient:
    senza = httpx.Limits(max_connections=None, max_keepalive_connections=None)
    return httpx.AsyncClient(base_url=base, timeout=bc.ATTESA_MASSIMA_S, limits=senza)


def _posto(client: httpx.AsyncClient, n: int, mestiere: str, rnd: random.Random) -> bc.Persona:
    m, posto = MISURA, n % (MISURA.aziende * MISURA.sedi)
    numero = n // (m.aziende * m.sedi) % m.operatori
    return bc.Persona(
        client, m, posto % m.aziende, posto // m.aziende, mestiere, numero, random.Random(rnd.random())
    )


async def folla(client: httpx.AsyncClient, quante: int, rnd: random.Random) -> list[bc.Persona]:
    tutte = [_posto(client, n, bc.MESTIERI[n * 7 % len(bc.MESTIERI)], rnd) for n in range(quante)]
    for p in tutte:
        await p.entra()
    return tutte


# --- Oltre il limite (LD-03) --------------------------------------------------------------------------------------------


def limite(admin: str, persone: list[int], durata: float) -> dict[str, Any]:
    """Gradini oltre la capacita, poi di nuovo i primi: si guarda dove si ferma, come rifiuta e se torna com'era."""
    gradini = [*persone, persone[0]]
    with bc.acceso(admin, MISURA.nome, PROCESSI) as (base, pid):
        fatti = [asyncio.run(bc._gradino(base, pid, MISURA, n, 0, durata)) for n in gradini]
        vivi = set(Path(f"/proc/{pid}/task/{pid}/children").read_text().split())
    return {"gradini": fatti, "processi_alla_fine": len(vivi)}


# --- Picco e ritorno in rete (LD-04, LD-07) -----------------------------------------------------------------------------


class Telefono:
    """Un telefono rimasto senza rete: una coda di registrazioni, rimandata finche ognuna non ha un esito definitivo."""

    DEFINITIVI = frozenset({"applied", "duplicate", "conflict", "rejected"})

    def __init__(self, p: bc.Persona, messaggi: int) -> None:
        self.p, self.messaggi = p, messaggi
        self.coda: list[dict[str, Any]] = []
        self.esiti: Counter[str] = Counter()

    async def prepara(self) -> None:
        """Con la rete: accesso, controllo del telefono, giro di oggi. Poi la rete cade e la coda si riempie."""
        p = self.p
        await p.entra()
        (
            await p.scrivi(
                "/api/v1/me/sync/handshake", {"app_instance_id": str(p.k("app", p.sede, p.numero))}
            )
        ).raise_for_status()
        r = await p.leggi("/api/v1/me/agenda", **{"from": bc.OGGI, "to": bc.OGGI})
        r.raise_for_status()
        ora = r.json()["as_of"]
        for v in r.json()["items"][:2]:
            vista = (await p.leggi(f"/api/v1/me/visits/{v['id']}")).json()
            self.coda.append(
                self._comando(
                    "visit.arrival_confirmed",
                    v["id"],
                    ora,
                    {},
                    observed_version=vista["version"],
                    agreement_revision=vista["agreement_revision"],
                )
            )
        for n in range(self.messaggi):
            corpo = {
                "kind": "sede",
                "site_id": p.k("sede", p.sede),
                "body": ms.testo(p.rnd, 12),
                **({"urgent": "true"} if n == 0 else {}),
            }
            self.coda.append(self._comando("chat.message_sent", p.k("sede", p.sede), ora, corpo))

    @staticmethod
    def _comando(tipo: str, su: str, ora: str, contenuto: dict[str, Any], **altro: Any) -> dict[str, Any]:
        return {
            "client_event_id": str(uuid.uuid4()),
            "schema_version": 1,
            "type": tipo,
            "target_id": su,
            "occurred_at": ora,
            "payload": contenuto,
            **altro,
        }

    async def torna(self, registro: bc.Registro, ripeti: bool) -> None:
        """La rete torna: invia, e con `ripeti` rimanda tutto una seconda volta, come quando la risposta si e persa."""
        resto, giro = self.coda, 0
        while resto:
            r = await registro(
                "coda di un telefono", self.p.scrivi("/api/v1/me/sync/commands", {"commands": resto[:50]})
            )
            if r is not None and r.status_code == 200:
                esiti = {x["client_event_id"]: x["outcome"] for x in r.json()["results"]}
                self.esiti.update(e for e in esiti.values() if e in self.DEFINITIVI)
                resto = [c for c in resto if esiti.get(c["client_event_id"]) not in self.DEFINITIVI]
            if resto:
                giro += 1
                assert giro < 40, "la coda non si svuota"
                await asyncio.sleep(min(10, 0.5 * 2**giro) * self.p.rnd.uniform(0.5, 1))
        if ripeti:
            r = await registro(
                "coda rimandata", self.p.scrivi("/api/v1/me/sync/commands", {"commands": self.coda[:50]})
            )
            assert r is not None
            assert {x["outcome"] for x in r.json()["results"]} <= {"duplicate", "conflict"}, r.text


def doppioni(admin: str, telefoni: list[Telefono]) -> dict[str, int]:
    """Ogni messaggio della coda c'e, una volta sola; ogni arrivo e applicato oppure conservato per l'ufficio, mai tutti e due."""
    mess = [c["client_event_id"] for t in telefoni for c in t.coda if c["type"] == "chat.message_sent"]
    arrivi = [c["client_event_id"] for t in telefoni for c in t.coda if c["type"] != "chat.message_sent"]
    with psycopg.connect(bc._dsn(admin, MISURA.nome)) as c:
        trovati = Counter(
            str(r[0])
            for r in c.execute(
                "SELECT client_message_id FROM chat_message WHERE client_message_id = ANY(%s::uuid[])",
                (mess,),
            )
        )
        fatti = Counter(
            str(r[0])
            for r in c.execute(
                "SELECT client_event_id FROM visit_execution_event WHERE client_event_id = ANY(%s::uuid[]) UNION ALL SELECT client_event_id FROM sync_conflict WHERE client_event_id = ANY(%s::uuid[])",
                (arrivi, arrivi),
            )
        )
    return {
        "messaggi_mandati": len(mess), "messaggi_persi": len(set(mess) - set(trovati)), "messaggi_doppi": sum(n > 1 for n in trovati.values()),
        "arrivi_mandati": len(arrivi), "arrivi_registrati": len(fatti), "arrivi_doppi": sum(n > 1 for n in fatti.values()),
    }  # fmt: skip


async def _picco(
    base: str, telefoni: int, accessi: int, durata: float, urgenze: Callable[[], None]
) -> tuple[dict[str, Any], list[Telefono]]:
    rnd, registro = random.Random(f"{ms.SEME}/picco"), bc.Registro()
    async with _client(base) as client:
        gente = await folla(client, 30, rnd)
        flotta = [Telefono(_posto(client, n, "operatore", rnd), 8) for n in range(telefoni)]
        for t in flotta:
            await t.prepara()
        avvio = time.monotonic()
        fine = avvio + durata
        lavoro = asyncio.gather(*(bc._persona(p, registro, fine, False) for p in gente))
        await asyncio.sleep(durata / 3)
        picco, suoi = time.monotonic(), bc.Registro()
        mandate = asyncio.create_task(asyncio.to_thread(urgenze))

        async def entra(n: int) -> None:
            p = _posto(client, n, "operatore", rnd)
            await suoi(
                "accesso",
                client.post(
                    "/api/v1/auth/login",
                    json={
                        "company_code": ms.codice_azienda(MISURA, p.azienda),
                        "username": f"operatore-{p.sede}-{p.numero}",
                        "password": PWD,
                    },
                ),
            )

        await asyncio.gather(
            *(t.torna(suoi, n % 2 == 0) for n, t in enumerate(flotta)), *(entra(n) for n in range(accessi))
        )
        smaltito = time.monotonic()
        await mandate
        await lavoro
    return {
        "telefoni": telefoni, "accessi": accessi, "smaltito_in_s": round(smaltito - picco, 1), "picco": riassunto(suoi.righe),
        "altri_prima": riassunto([x for x in registro.righe if x[3] < picco]),
        "altri_durante": riassunto([x for x in registro.righe if picco <= x[3] < smaltito]),
        "altri_dopo": riassunto([x for x in registro.righe if x[3] >= smaltito + 2]),
        "esiti_dei_telefoni": dict(sum((t.esiti for t in flotta), Counter())),
    }, flotta  # fmt: skip


def picco(admin: str, telefoni: int, accessi: int, durata: float) -> dict[str, Any]:
    """Tutto nello stesso momento: code lente gia piene, telefoni che tornano in rete, accessi, 50 urgenze, avvisi."""
    dsn, tenant = app_dsn(admin), uuid.UUID(ms.Chiavi(ms.SEME, MISURA.nome, 0).t)
    inviati: dict[str, list[uuid.UUID]] = defaultdict(list)
    finito = threading.Event()
    fermi = "SELECT count(*) FROM tec_outbox WHERE pubblicato_il IS NULL AND creato_il > now() - interval '1 hour'"
    in_attesa: list[int] = []

    def avvisi() -> None:  # come il programmatore, ma senza pause lunghe
        while not finito.wait(1):
            in_attesa.append(uno(admin, fermi))
            for a in range(MISURA.aziende):
                realtime.relay(dsn, uuid.UUID(ms.Chiavi(ms.SEME, MISURA.nome, a).t), BROKER)

    with (
        tempfile.TemporaryDirectory() as d,
        lavoratori(admin, SEPARATI),
        bc.acceso(admin, MISURA.nome, PROCESSI, HCM_BROKER_URL=BROKER) as (base, _),
    ):

        def manda(coda: str, tipo: str, secondi: float) -> None:
            par = {"traccia": f"{d}/{coda}", "secondi": secondi}
            invio = jobs.invia(dsn, tenant, tipo, jobs.Priorita[coda], f"picco-{uuid.uuid4()}", par)
            inviati[coda].append(invio.job_id)

        def urgenze() -> None:
            for _ in range(20):
                manda("P4", "prova.calcolo", 2.0)
            for _ in range(50):
                manda("P1", "prova.attesa", 0.05)
                time.sleep(0.2)

        filo = threading.Thread(target=avvisi)
        filo.start()
        try:
            esito, flotta = asyncio.run(_picco(base, telefoni, accessi, durata, urgenze))
            _aspetta(admin, [i for v in inviati.values() for i in v], 300)
        finally:
            finito.set()
            filo.join()
    attese = {
        k: {"lavori": len(t), "p95_s": round(percentile(t, 0.95), 2), "max_s": round(max(t), 2)}
        for k, t in ((k, _attese(admin, v)) for k, v in inviati.items())
    }
    eventi = {"massimo_in_attesa": max(in_attesa), "rimasti": in_attesa[-1]}
    return {**esito, "code": attese, "eventi_da_pubblicare": eventi, "controllo": doppioni(admin, flotta)}


def _attese(admin: str, ids: list[uuid.UUID]) -> list[float]:
    """Secondi fra la richiesta e la fine di ogni lavoro; tutti devono essere finiti."""
    with psycopg.connect(bc._dsn(admin, MISURA.nome)) as c:
        righe = c.execute(
            "SELECT stato, tentativi, extract(epoch FROM aggiornato_il - creato_il) FROM tec_job WHERE id = ANY(%s)",
            (ids,),
        ).fetchall()
    assert len(righe) == len(ids) and {r[0] for r in righe} == {"completato"}, Counter(r[0] for r in righe)
    return [float(r[2]) for r in righe]


def _aspetta(admin: str, ids: list[uuid.UUID], secondi: float) -> None:
    fine = time.monotonic() + secondi
    while uno(
        admin,
        "SELECT count(*) FROM tec_job WHERE id = ANY(%s) AND stato NOT IN ('completato', 'fallito')",
        ids,
    ):
        assert time.monotonic() < fine, "lavori non finiti"
        time.sleep(0.5)


def lavori(admin: str, durata: float) -> dict[str, Any]:
    """Con P4 piena e un flusso continuo di P2 e P3, arrivano urgenze senza sosta. Le stesse, con i processi separati e con uno solo."""
    tenant = ms.Chiavi(ms.SEME, MISURA.nome, 0).t
    dsn, esito = app_dsn(admin), {}
    for nome, pool in (("separati", SEPARATI), ("insieme", COMPATTI)):
        with tempfile.TemporaryDirectory() as d, lavoratori(admin, pool) as accesi:
            inviati: dict[str, list[uuid.UUID]] = defaultdict(list)

            def manda(coda: str, secondi: float, tipo: str = "prova.attesa", dove: str = d) -> None:
                p = jobs.invia(
                    dsn,
                    uuid.UUID(tenant),
                    tipo,
                    jobs.Priorita[coda],
                    f"{coda}-{uuid.uuid4()}",
                    {"traccia": f"{dove}/{coda}", "secondi": secondi},
                )
                inviati[coda].append(p.job_id)  # noqa: B023

            for _ in range(int(durata / 2)):
                manda("P4", 2.0, "prova.calcolo")
            avvio, n = time.monotonic(), 0
            while time.monotonic() < avvio + durata:
                manda("P1", 0.05)
                if n % 2 == 0:
                    manda("P2", 0.5)
                if n % 4 == 0:
                    manda("P3", 0.5)
                n += 1
                time.sleep(max(0.0, avvio + n * 0.5 - time.monotonic()))
            finiti = uno(
                admin,
                "SELECT count(*) FROM tec_job WHERE id = ANY(%s) AND stato = 'completato'",
                inviati["P4"],
            )
            _aspetta(admin, [i for v in inviati.values() for i in v], 600)
            memoria = round(sum(bc.consumo(p.pid)[1] for p in accesi.values()))
        esito[nome] = {"memoria_mb": memoria, "p4_finiti_durante_le_urgenze": finiti}
        for coda, ids in sorted(inviati.items()):
            t = _attese(admin, ids)
            esito[nome][coda] = {
                "lavori": len(t),
                "p50_s": round(percentile(t, 0.5), 2),
                "p95_s": round(percentile(t, 0.95), 2),
                "max_s": round(max(t), 2),
            }
            print(nome, coda, esito[nome][coda], flush=True)
    return esito


# --- Guasti sotto carico (LD-09, FT-08) ---------------------------------------------------------------------------------


class Confermatore:
    """Chi conferma visite e, se non sa com'e andata, ripete la stessa richiesta con la stessa chiave: come fa l'hub."""

    def __init__(self, p: bc.Persona) -> None:
        self.p = p
        self.si: list[str] = []
        self.no: list[str] = []
        self.incerte = 0
        self.rifiuti: Counter[str] = Counter()

    async def lavora(self, registro: bc.Registro, fine: float) -> None:
        while time.monotonic() < fine:
            occ = await self.p.domanda(registro)
            if occ is None:
                await asyncio.sleep(1)
                continue
            r = await registro(
                "orari per una visita",
                self.p.scrivi(self.p.s("planning/slot-searches"), {"occurrence_id": occ}),
            )
            if r is None or r.status_code != 200 or not r.json()["proposals"]:
                await asyncio.sleep(1)
                continue
            x = r.json()["proposals"][0]
            corpo = {"selected_occurrence_ids": [occ], "patient_verifications": [verifica(occ)]}
            h = {"Idempotency-Key": str(uuid.uuid4()), **se(x["digest"])}
            incerta = False
            while True:
                r = await registro(
                    "conferma di una visita",
                    self.p.scrivi(self.p.s(f"planning/proposals/{x['id']}/confirm"), corpo, **h),
                )
                if r is not None and r.status_code < 500:
                    break
                incerta = True
                await asyncio.sleep(1)
            self.incerte += incerta
            if r.status_code == 200:
                self.si.append(occ)
            else:
                self.no.append(occ)
                self.rifiuti[r.json()["code"]] += 1


def _secondo_per_secondo(righe: Righe, da: float, a: float) -> dict[str, Any]:
    """Quanto dura il guasto per chi lavora: dal primo errore all'ultimo, e il p95 dopo."""
    rotte = [x for x in righe if x[2] != "ok" and not x[2].startswith("4") and x[3] >= da - 1]
    dopo = [x for x in righe if x[3] > a + 5]
    return {
        "fermo_s": round(a - da, 1),
        "richieste_fallite": dict(Counter(x[2] for x in rotte)),
        "ultimo_errore_dopo_la_ripresa_s": round(max((x[3] + x[1] - a for x in rotte), default=0), 1),
        "dopo": riassunto(dopo).get("tutte le pagine"),
    }


async def _con_guasto(
    base: str, durata: float, rompi: Callable[[], None], ripara: Callable[[], None], fermo: float
) -> tuple[dict[str, Any], list[Confermatore], list[Telefono]]:
    rnd, registro = random.Random(f"{ms.SEME}/guasti/{rompi}"), bc.Registro()
    async with _client(base) as client:
        gente = [p for p in await folla(client, 30, rnd) if p.mestiere != "ufficio"]
        conf = [Confermatore(_posto(client, n, "ufficio", rnd)) for n in range(6)]
        flotta = [Telefono(_posto(client, n, "operatore", rnd), 8) for n in range(24)]
        for c in conf:
            await c.p.entra()
        for t in flotta:
            await t.prepara()
        avvio = time.monotonic()
        fine = avvio + durata
        lavoro = asyncio.gather(
            *(bc._persona(p, registro, fine, False) for p in gente), *(c.lavora(registro, fine) for c in conf)
        )
        await asyncio.sleep(durata / 4)
        da = time.monotonic()
        await asyncio.to_thread(rompi)
        rientro = asyncio.gather(
            *(t.torna(registro, True) for t in flotta)
        )  # i telefoni tornano in rete proprio adesso
        await asyncio.sleep(fermo)
        await asyncio.to_thread(ripara)
        a = time.monotonic()
        await rientro
        await lavoro
    return (
        _secondo_per_secondo(registro.righe, da, a)
        | {"prima": riassunto([x for x in registro.righe if x[3] < da])["tutte le pagine"]},
        conf,
        flotta,
    )


def _integre(admin: str, conf: list[Confermatore]) -> dict[str, Any]:
    """Ogni conferma riuscita e una visita sola, con il suo giro; ogni conferma rifiutata non ha lasciato niente."""
    si, no = [o for c in conf for o in c.si], [o for c in conf for o in c.no]
    with psycopg.connect(bc._dsn(admin, MISURA.nome)) as c:
        visite = Counter(
            str(r[0])
            for r in c.execute(
                "SELECT occurrence_id FROM visit WHERE occurrence_id = ANY(%s::uuid[])", (si + no,)
            )
        )
        zoppe = c.execute(
            "SELECT count(*) FROM visit v WHERE v.occurrence_id = ANY(%s::uuid[]) AND (NOT EXISTS (SELECT 1 FROM visit_schedule_revision r WHERE r.tenant_id = v.tenant_id AND r.id = v.current_schedule_revision_id) "
            "OR NOT EXISTS (SELECT 1 FROM visit_role_assignment a WHERE a.tenant_id = v.tenant_id AND a.visit_id = v.id) OR NOT EXISTS (SELECT 1 FROM visit_schedule_revision r JOIN tec_outbox o ON o.tenant_id = r.tenant_id AND o.aggregato_id = r.schedule_revision_id WHERE r.tenant_id = v.tenant_id AND r.visit_id = v.id))", (si,),
        ).fetchone()  # fmt: skip
    assert zoppe is not None
    return {
        "conferme_riuscite": len(si), "ripetute_perche_incerte": sum(c.incerte for c in conf), "riuscite_senza_visita": sum(visite[o] != 1 for o in si),
        "rifiutate": dict(sum((c.rifiuti for c in conf), Counter())), "rifiutate_con_visita": sum(visite[o] for o in no), "visite_incomplete": zoppe[0],
    }  # fmt: skip


def guasti(admin: str, pgdata: Path, durata: float) -> dict[str, Any]:
    """Uno alla volta, con persone, conferme e telefoni al lavoro: le strade lente, un processo dei lavori ucciso, le code ferme, il database spento di colpo."""
    tenant, dsn = uuid.UUID(ms.Chiavi(ms.SEME, MISURA.nome, 0).t), app_dsn(admin)
    pg = (
        Path(
            subprocess.run(
                ["pg_config", "--bindir"], check=True, capture_output=True, text=True
            ).stdout.strip()
        )
        / "pg_ctl"
    )

    def postgres(che: str, *altro: str) -> None:
        subprocess.run(
            ["su", "postgres", "-c", f"{pg} -w -D {pgdata} {che} {' '.join(altro)}"],
            check=True,
            stdout=subprocess.DEVNULL,
        )

    def broker(che: str) -> None:
        subprocess.run(["rabbitmqctl", "-q", che], check=True, stdout=subprocess.DEVNULL)

    esito: dict[str, Any] = {}
    with (
        lavoratori(admin, SEPARATI) as accesi,
        tempfile.TemporaryDirectory() as d,
        bc.acceso(admin, MISURA.nome, PROCESSI, HCM_BROKER_URL=BROKER, **{bc.STRADE: f"{d}/strade"}) as (
            base,
            _,
        ),
    ):

        def ammazza() -> None:
            accesi["ordinario"].kill()
            accesi["ordinario"].wait()

        def rimetti() -> None:
            accesi["ordinario"] = avvia(admin, "ordinario", "p2,p3", 2)

        casi: dict[str, tuple[Callable[[], None], Callable[[], None]]] = {
            "servizio delle strade lento": (
                lambda: Path(d, "strade").touch(),
                lambda: Path(d, "strade").unlink(),
            ),
            "processo dei lavori ucciso": (ammazza, rimetti),
            "code ferme": (lambda: broker("stop_app"), lambda: broker("start_app")),
            "database spento di colpo": (
                lambda: postgres("stop", "-m", "immediate"),
                lambda: postgres("start", "-l", f"{pgdata}.log"),
            ),
        }
        for nome, (rompi, ripara) in casi.items():
            prima = bc._confermate(bc._dsn(admin, MISURA.nome))
            prefisso = f"guasti-{uuid.uuid4()}"

            def manda(n: int, chi: str = prefisso) -> None:
                par = {"traccia": f"{d}/{n}", "secondi": 1}
                jobs.invia(dsn, tenant, "prova.attesa", jobs.Priorita.P2, f"{chi}-{n}", par)

            def rompi_al_lavoro(rompi: Callable[[], None] = rompi, nome: str = nome) -> None:
                """Il guasto arriva con due lavori a meta e gli altri in coda; a code ferme se ne mandano altri."""
                for n in range(30):
                    manda(n)
                time.sleep(3)
                rompi()
                for n in range(30, 35) if nome == "code ferme" else ():
                    with contextlib.suppress(
                        Exception
                    ):  # il lavoro e scritto, la consegna alla coda fallisce
                        manda(n)

            fatto, conf, flotta = asyncio.run(_con_guasto(base, durata, rompi_al_lavoro, ripara, 15))
            with psycopg.connect(bc._dsn(admin, MISURA.nome)) as c:
                mandati = [
                    r[0]
                    for r in c.execute(
                        "SELECT id FROM tec_job WHERE chiave_dedup LIKE %s", (f"{prefisso}-%",)
                    )
                ]
            # chi ha perso il posto o il messaggio lo ripubblica il programmatore; qui la presa scade subito, non dopo 5 minuti
            with psycopg.connect(bc._dsn(admin, MISURA.nome)) as c:
                c.execute(
                    "UPDATE tec_job SET lease_fino = now() - interval '1 second' WHERE id = ANY(%s) AND stato = 'in_esecuzione' AND aggiornato_il < now() - interval '20 seconds'",
                    (mandati,),
                )
            jobs.riconcilia(dsn, tenant, 5)
            _aspetta(admin, mandati, 300)
            volte = Counter(len((Path(d) / str(n)).read_text().splitlines()) for n in range(len(mandati)))
            da_pubblicare = "SELECT count(*) FROM tec_outbox WHERE pubblicato_il IS NULL AND creato_il > now() - interval '1 hour'"
            limite_attesa = time.monotonic() + 180  # i riesami rimasti in coda scrivono ancora eventi
            while uno(admin, da_pubblicare) and time.monotonic() < limite_attesa:
                for a in range(MISURA.aziende):
                    realtime.relay(dsn, uuid.UUID(ms.Chiavi(ms.SEME, MISURA.nome, a).t), BROKER)
                time.sleep(2)
            nuove = bc._confermate(bc._dsn(admin, MISURA.nome)) - prima
            esito[nome] = {
                **fatto, "conferme": _integre(admin, conf), "telefoni": doppioni(admin, flotta), "regole": asyncio.run(bc._giudica(bc._dsn(admin, MISURA.nome), nuove)),
                "lavori": {"mandati": len(mandati), "stati": dict(Counter(_stati(admin, mandati))), "volte_eseguiti": dict(volte)},
                "eventi_non_pubblicati": uno(admin, da_pubblicare),
            }  # fmt: skip
            for n in range(len(mandati)):
                (Path(d) / str(n)).unlink()
            print(nome, json.dumps(esito[nome], ensure_ascii=False), flush=True)
    return esito


def _stati(admin: str, ids: list[uuid.UUID]) -> list[str]:
    with psycopg.connect(bc._dsn(admin, MISURA.nome)) as c:
        return [str(r[0]) for r in c.execute("SELECT stato FROM tec_job WHERE id = ANY(%s)", (ids,))]


# --- Ore di lavoro continuo (LD-05) -------------------------------------------------------------------------------------


async def _durata(
    admin: str,
    base: str,
    pid: int,
    accesi: dict[str, subprocess.Popen[bytes]],
    minuti: int,
    uscita: Path | None,
) -> dict[str, Any]:
    rnd, registro = random.Random(f"{ms.SEME}/durata"), bc.Registro()
    campioni: list[dict[str, Any]] = []
    tenant = uuid.UUID(ms.Chiavi(ms.SEME, MISURA.nome, 0).t)
    async with _client(base) as client:
        gente = await folla(client, 30, rnd)
        avvio = time.monotonic()
        fine = avvio + minuti * 60

        async def turno() -> None:
            """Ogni dieci minuti si esce e si rientra, come a un cambio di turno: le sessioni nascono e muoiono."""
            while time.monotonic() < fine - 600:
                await asyncio.sleep(600)
                for p in gente:
                    vecchia = p.h
                    await p.entra()
                    await client.post("/api/v1/auth/logout", headers=vecchia)

        async def guarda() -> None:
            n = 0
            while time.monotonic() < fine:
                inizio = time.monotonic()
                await asyncio.sleep(min(60, max(0.0, fine - inizio)))
                n += 1
                campioni.append(await asyncio.to_thread(_campione, admin, pid, accesi, n))
                campioni[-1] |= {
                    "pagine": riassunto([x for x in registro.righe if x[3] >= inizio]).get("tutte le pagine")
                }
                with tempfile.TemporaryDirectory() as d:
                    for coda in jobs.Priorita:
                        await asyncio.to_thread(
                            jobs.invia,
                            app_dsn(admin),
                            tenant,
                            "prova.attesa",
                            coda,
                            f"durata-{uuid.uuid4()}",
                            {"traccia": f"{d}/x", "secondi": 0},
                        )
                    await asyncio.sleep(2)
                for a in range(MISURA.aziende):
                    await asyncio.to_thread(
                        realtime.relay,
                        app_dsn(admin),
                        uuid.UUID(ms.Chiavi(ms.SEME, MISURA.nome, a).t),
                        BROKER,
                    )
                if uscita:
                    uscita.with_suffix(".corso").write_text(json.dumps(campioni, ensure_ascii=False))

        await asyncio.gather(*(bc._persona(p, registro, fine, False) for p in gente), turno(), guarda())
    return {"minuti": minuti, "campioni": campioni, "tutto": riassunto(registro.righe)}


def _campione(admin: str, pid: int, accesi: dict[str, subprocess.Popen[bytes]], n: int) -> dict[str, Any]:
    figli = [pid, *map(int, Path(f"/proc/{pid}/task/{pid}/children").read_text().split())]
    with psycopg.connect(bc._dsn(admin, MISURA.nome)) as c:
        riga = c.execute(
            "SELECT count(*), count(*) FILTER (WHERE state = 'idle in transaction' AND state_change < now() - interval '30 seconds'), pg_database_size(current_database()) / 1000000, "
            "(SELECT count(*) FROM tec_outbox WHERE pubblicato_il IS NULL AND creato_il < now() - interval '5 minutes' AND creato_il > now() - interval '1 day'), "
            "(SELECT count(*) FROM tec_job WHERE stato IN ('in_coda', 'in_esecuzione') AND creato_il < now() - interval '5 minutes' AND creato_il > now() - interval '1 day') FROM pg_stat_activity WHERE datname = current_database()"
        ).fetchone()  # fmt: skip
    assert riga is not None
    code = {
        s.labels["coda"]: int(s.value)
        for m in metriche.StatoCode(BROKER).collect()
        for s in m.samples
        if s.name == "hcm_coda_messaggi"
    }
    return {
        "minuto": n, "memoria_server_mb": round(bc.consumo(pid)[1]), "file_aperti_server": sum(len(list(Path(f"/proc/{p}/fd").iterdir())) for p in figli),
        "memoria_lavori_mb": {k: round(bc.consumo(p.pid)[1]) for k, p in accesi.items()}, "connessioni": riga[0], "transazioni_dimenticate": riga[1],
        "database_mb": int(riga[2]), "eventi_fermi": riga[3], "lavori_fermi": riga[4], "code": code,
    }  # fmt: skip


def durata(admin: str, minuti: int, uscita: Path | None) -> dict[str, Any]:
    with (
        lavoratori(admin, SEPARATI) as accesi,
        bc.acceso(admin, MISURA.nome, PROCESSI, HCM_BROKER_URL=BROKER) as (base, pid),
    ):
        return asyncio.run(_durata(admin, base, pid, accesi, minuti, uscita))


# --- Quanto pesano registri e misure (ARCH-VAL-020) ---------------------------------------------------------------------


async def _raffica(base: str, quante: int) -> float:
    async with _client(base) as client:
        p = _posto(client, 0, "ufficio", random.Random(ms.SEME))
        await p.entra()
        for _ in range(50):
            await bc.LETTURE["ufficio"]["mezzi"](p)
        avvio = time.monotonic()
        for _ in range(quante):
            (await bc.LETTURE["ufficio"]["mezzi"](p)).raise_for_status()
        return (time.monotonic() - avvio) / quante


def registri(admin: str, persone: int, durata_s: float) -> dict[str, Any]:
    """La stessa lettura con registri e misure accesi e spenti; poi, sotto carico, quante serie e quanti byte, e che cosa c'e scritto."""
    from tests.test_architettura import porta_libera

    tempi: dict[str, list[float]] = defaultdict(list)
    for _ in range(3):
        for nome, altro in (("accesi", {}), ("spenti", {"HCM_CARICO_SENZA_REGISTRI": "1"})):
            with bc.acceso(admin, MISURA.nome, 1, **altro) as (base, _pid):
                tempi[nome].append(asyncio.run(_raffica(base, 400)))
    porta = porta_libera()
    with tempfile.TemporaryDirectory() as d, tempfile.TemporaryFile("w+") as scritto:
        fuori = os.dup(1)
        os.dup2(scritto.fileno(), 1)  # il server eredita l'uscita: cosi si legge tutto cio che registra
        try:
            with bc.acceso(
                admin, MISURA.nome, PROCESSI, HCM_METRICS_PORT=str(porta), PROMETHEUS_MULTIPROC_DIR=d
            ) as (base, pid):
                gradino = asyncio.run(bc._gradino(base, pid, MISURA, persone, 0, durata_s))
                avvio = time.monotonic()
                misure = httpx.get(f"http://127.0.0.1:{porta}/metrics", timeout=30).text
                raccolta = time.monotonic() - avvio
        finally:
            sys.stdout.flush()
            os.dup2(fuori, 1)
            os.close(fuori)
        scritto.seek(0)
        testo = scritto.read()
    righe = [x for x in testo.splitlines() if x.startswith("{")]
    personali = {
        "nomi": r"(?i)paziente\d|cognome|operatore-\d|ufficio-\d", "password_o_ticket": re.escape(PWD) + r"|eyJ|Bearer", "parole_cercate": rf"{bc.RARA}|{bc.ASSENTE}", "indirizzi_o_telefoni": r"(?i)\bvia \w+|\+39",
    }  # fmt: skip
    serie = [x for x in misure.splitlines() if x and not x.startswith("#")]
    return {
        "lettura_ms": {k: round(1000 * sorted(v)[1], 2) for k, v in tempi.items()},
        "richieste": sum(r["misure"] for r in gradino["classi"] if r["operazione"] == "tutte le pagine"),
        "righe_di_registro": len(righe), "byte_per_riga": round(sum(map(len, righe)) / max(1, len(righe))),
        "trovati_nei_registri": {k: len(re.findall(v, "\n".join(righe))) for k, v in personali.items()},
        "serie": len(serie), "serie_con_un_codice": sum(bool(re.search(r"[0-9a-f]{8}-[0-9a-f]{4}", x)) for x in serie), "raccolta_delle_misure_s": round(raccolta, 3),
    }  # fmt: skip


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sotto = p.add_subparsers(dest="che", required=True)
    for che in ("limite", "picco", "lavori", "guasti", "durata", "registri"):
        x = sotto.add_parser(che)
        x.add_argument("--admin", required=True)
        x.add_argument("--uscita", type=Path)
        x.add_argument("--durata", type=float, default=60.0)
        x.add_argument("--persone", type=int, nargs="+", default=[30, 60, 120, 240, 480])
        x.add_argument("--telefoni", type=int, default=150)
        x.add_argument("--accessi", type=int, default=60)
        x.add_argument("--minuti", type=int, default=120)
        x.add_argument("--pgdata", type=Path, required=che == "guasti")
    a = p.parse_args(argv)
    if a.che in ("picco", "lavori", "guasti", "durata") and not BROKER:
        raise SystemExit("serve HCM_BROKER_URL")
    fai: dict[str, Callable[[], dict[str, Any]]] = {
        "limite": lambda: limite(a.admin, a.persone, a.durata),
        "picco": lambda: picco(a.admin, a.telefoni, a.accessi, a.durata),
        "lavori": lambda: lavori(a.admin, a.durata),
        "guasti": lambda: guasti(a.admin, a.pgdata, a.durata),
        "durata": lambda: durata(a.admin, a.minuti, a.uscita),
        "registri": lambda: registri(a.admin, a.persone[0], a.durata),
    }
    d = {
        "che": a.che,
        "misura": MISURA.nome,
        "versione_dati": ms.VERSIONE,
        "ambiente": ambiente(1),
        "processi_del_server": PROCESSI,
        **fai[a.che](),
    }
    testo = json.dumps(d, ensure_ascii=False, indent=1)
    if a.uscita:
        a.uscita.write_text(testo + "\n", encoding="utf-8")
    print(testo)
    return 0


if __name__ == "__main__":
    sys.exit(main())
