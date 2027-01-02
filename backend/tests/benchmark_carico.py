# ruff: noqa: E501, S311, S603 (testo lungo; seme fisso; comando fisso; SQL di sole costanti)
"""Tempi del programma con molti dati e con piu persone insieme (LD-01, LD-02, ARCH-VAL-001; TST-017, TST-018; REQ-ARC-019; DoR M11 §5;
DEC-214, DEC-215). Dati SINTETICI di `misure_sintetiche`; pytest non lo raccoglie. Da `backend/`, con PostgreSQL usa e getta:

    python -m tests.benchmark_carico prepara grande --admin DSN        # un database nuovo `hcm_carico_grande`, con i dati
    python -m tests.benchmark_carico singole grande --admin DSN --uscita singole.json
    python -m tests.benchmark_carico insieme grande --admin DSN --persone 10 30 60 --uscita insieme.json
    python -m tests.benchmark_carico insieme grande --admin DSN --persone 30 --calcoli 2 --uscita calcoli.json
    python -m tests.benchmark_carico tabelle singole.json insieme.json calcoli.json

Il server e quello vero (uvicorn, un processo, come nell'immagine) e le richieste passano dalla rete locale: accesso, sessione, permessi,
RLS, lettura, scrittura. L'orologio dell'applicazione parte dal giorno base dei dati. Chi fa le richieste sta in un altro processo.

`singole`: una richiesta alla volta. «A freddo» e la prima dopo la partenza del server; poi due di riscaldamento non contate, poi le misure.
«Server» e il processore usato dal processo dell'API (conti del motore compresi): il resto del tempo e PostgreSQL. Le strade sono finte: il
fornitore non conta. `insieme`: gradini di persone. Ognuna fa una richiesta, aspetta la risposta, si ferma in media `PAUSA_S` secondi e ne fa un'altra, scelta con i
pesi di `MANSIONI`. I primi secondi di ogni gradino non contano. Contano anche le richieste rifiutate o senza risposta. Con `--calcoli N`
altre N persone chiedono orari senza fermarsi mai, e si guarda che cosa succede ai tempi di tutti gli altri. Alla fine ogni visita confermata
durante la prova si ricontrolla con le regole del programma."""

from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import random
import subprocess
import sys
import time
import uuid
from collections import Counter, defaultdict
from collections.abc import Awaitable, Callable, Iterator
from dataclasses import dataclass, field
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit, urlunsplit

import httpx
import psycopg

from hcm_backend import rivalutazione
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests import misure_sintetiche as ms
from tests.account_ambiente import T0
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, hash_di
from tests.benchmark_motore import _numero, ambiente, percentile

APP, APP_PW = "hcm_carico_app", "carico"
AVVIO = "HCM_CARICO_AVVIO"
STRADE = "HCM_CARICO_STRADE"
PAUSA_S = 4.0
RISCALDAMENTO_S = 5.0
ATTESA_MASSIMA_S = 60.0
OGGI, IERI = ms.BASE, ms.BASE - timedelta(days=1)
RARA, ASSENTE = "zozozo", "inesistente"
# quante persone di ogni mestiere su venti, e quanto spesso ognuna fa che cosa
MESTIERI = ("operatore",) * 12 + ("ufficio",) * 7 + ("direzione",)
MANSIONI: dict[str, dict[str, int]] = {
    "operatore": {"agenda dell'operatore": 6, "conversazioni dell'operatore": 3, "profilo dell'operatore": 1, "ricerca dell'operatore": 1},
    "ufficio": {
        "visite del giorno": 6, "visite della settimana": 3, "quadro della sede": 4, "pazienti per cognome": 3, "richieste": 2, "operatori": 1,
        "turni della settimana": 1, "mezzi": 1, "avvisi": 4, "conversazioni": 4, "messaggi di un operatore": 4, "ricerca generale": 1,
        "messaggi con una parola comune": 1, "messaggio inviato": 3, "nuova visita": 3,
    },
    "direzione": {"quadro della sede": 4, "visite del giorno": 2, "statistiche di un mese, una sede": 2, "statistiche di un mese, tutte le sedi": 1},
}  # fmt: skip
OBIETTIVI = {
    "statistiche": None,
    "orari per una visita": 5.0,
}  # secondi, p95, preliminari (HCM-14 §8); le altre 0,5
PESANTI = ("orari per una visita", "statistiche")  # non hanno l'obiettivo delle pagine


def server() -> Any:
    """L'applicazione vera, con l'orologio spostato al giorno base dei dati."""
    partenza = float(os.environ[AVVIO])
    # solo per misurare quanto pesano (`benchmark_limite registri`)
    if os.environ.get("HCM_CARICO_SENZA_REGISTRI"):
        import structlog

        from hcm_backend import metriche, osservabilita

        metriche.API_DURATA.labels = lambda *_: type("Muta", (), {"observe": staticmethod(lambda _: None)})  # type: ignore[method-assign,assignment]
        osservabilita.log = lambda: structlog.wrap_logger(structlog.ReturnLogger(), processors=[])
    # finche quel file esiste, il servizio delle strade non risponde in tempo
    if interruttore := os.environ.get(STRADE):
        from hcm_backend import stime

        adattatore = stime.adattatore_predefinito()
        pronto = adattatore.provider

        class Lento:
            nome = pronto.nome

            async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]:
                if os.path.exists(str(interruttore)):  # noqa: ASYNC240 (un file locale)
                    await asyncio.sleep(30)
                return await pronto.esegui(operazione, dati)

        adattatore.provider = Lento()
    return create_app(
        Settings(
            database_url=os.environ["HCM_DATABASE_URL"], environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP,
            broker_url=os.environ.get("HCM_BROKER_URL") or None,
        ),
        orologio=lambda: T0 + timedelta(seconds=time.time() - partenza),
    )  # fmt: skip


# --- Database e server --------------------------------------------------------------------------------------------------


def _dsn(admin: str, misura: str, chi: str | None = None) -> str:
    p = urlsplit(admin)
    dove = f"{chi}@{p.hostname}:{p.port or 5432}" if chi else p.netloc
    return urlunsplit((p.scheme, dove, f"/hcm_carico_{misura}", p.query, ""))


def prepara(admin: str, m: ms.Misura) -> None:
    """Database nuovo, migrazioni, dati, riferimenti controllati, accessi. Ruoli con nome fisso: solo su un PostgreSQL usa e getta."""
    os.environ["HCM_PG_ADMIN_DSN"] = admin
    from hcm_backend import migrate
    from tests import conftest

    with psycopg.connect(admin, autocommit=True) as c:
        for ruolo in (conftest.RUNTIME, conftest.MANUTENZIONE):
            if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ruolo,)).fetchone():
                c.execute(f"CREATE ROLE {ruolo} NOLOGIN NOBYPASSRLS")
        conftest._prepara_retention(c, "x")
        conftest._prepara_piattaforma(c, "x")
        if not c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (APP,)).fetchone():
            c.execute(
                f"CREATE ROLE {APP} LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD '{APP_PW}' IN ROLE {conftest.RUNTIME}"
            )
        c.execute(f"CREATE DATABASE hcm_carico_{m.nome}")
    dsn = _dsn(admin, m.nome)
    migrate.run(dsn, "upgrade", "head")
    avvio = time.monotonic()
    fatto = ms.serializza(ms.carica(dsn, m))
    print(f"{m.nome}: dati caricati in {time.monotonic() - avvio:.0f} s")
    if fatto != (ms.MANIFESTI / f"{m.nome}.json").read_text(encoding="utf-8"):
        raise SystemExit("i dati caricati non sono quelli del manifesto")
    if persi := ms.orfani(dsn):
        raise SystemExit(f"riferimenti senza riga: {persi}")
    with psycopg.connect(dsn) as c:
        c.execute("INSERT INTO credential (tenant_id, account_id, password_hash, algorithm_params, must_change) SELECT tenant_id, id, %s, 'argon2id', false FROM account", (hash_di(PWD),))  # fmt: skip


@contextlib.contextmanager
def acceso(admin: str, misura: str, processi: int = 1, **altro: str) -> Iterator[tuple[str, int]]:
    """Il server in un processo suo, con le opzioni dell'immagine: indirizzo e numero di processo. `altro`: variabili d'ambiente in piu;
    RabbitMQ e acceso solo se lo si passa di li."""
    from tests.test_architettura import porta_libera

    porta = porta_libera()
    env = {
        **os.environ,
        "HCM_BROKER_URL": "",
        "HCM_DATABASE_URL": _dsn(admin, misura, f"{APP}:{APP_PW}"),
        AVVIO: str(time.time()),
        **altro,
    }
    cmd = [
        sys.executable,
        "-m",
        "uvicorn",
        "tests.benchmark_carico:server",
        "--factory",
        "--host",
        "127.0.0.1",
        "--timeout-keep-alive",
        "75",
        "--timeout-worker-healthcheck",
        "30",
    ]
    p = subprocess.Popen(
        [*cmd, "--port", str(porta), "--no-access-log", "--log-level", "warning", "--workers", str(processi)],
        env=env,
    )
    base = f"http://127.0.0.1:{porta}"
    try:
        for _ in range(300):
            with contextlib.suppress(httpx.HTTPError):
                if httpx.get(f"{base}/health/ready", timeout=1).status_code == 200:
                    break
            time.sleep(0.1)
        else:
            raise RuntimeError("il server non parte")
        yield base, p.pid
    finally:
        p.terminate()
        p.wait(timeout=30)


def consumo(pid: int) -> tuple[float, float]:
    """Secondi di processore usati finora e memoria in MB, processi figli compresi."""
    figli = Path(f"/proc/{pid}/task/{pid}/children").read_text().split()
    cpu = memoria = 0.0
    for p in (pid, *map(int, figli)):
        campi = Path(f"/proc/{p}/stat").read_text().rsplit(") ", 1)[1].split()
        cpu += (int(campi[11]) + int(campi[12])) / os.sysconf("SC_CLK_TCK")
        memoria += int(campi[21]) * os.sysconf("SC_PAGE_SIZE") / 1e6
    return cpu, memoria


# --- Che cosa si chiede -------------------------------------------------------------------------------------------------


@dataclass
class Persona:
    """Un utente con la sua sessione."""

    client: httpx.AsyncClient
    m: ms.Misura
    azienda: int
    sede: int
    mestiere: str
    numero: int
    rnd: random.Random
    h: dict[str, str] = field(default_factory=dict)

    @property
    def k(self) -> ms.Chiavi:
        return ms.Chiavi(ms.SEME, self.m.nome, self.azienda)

    def t(self, resto: str) -> str:
        return f"/api/v1/tenants/{self.k.t}/{resto}"

    def s(self, resto: str) -> str:
        return self.t(f"sites/{self.k('sede', self.sede)}/{resto}")

    async def entra(self) -> None:
        nome = {"direzione": "direzione", "ufficio": f"ufficio-{self.sede}-{self.numero % 2}"}.get(self.mestiere, f"operatore-{self.sede}-{self.numero}")  # fmt: skip
        r = await self.client.post("/api/v1/auth/login", json={"company_code": ms.codice_azienda(self.m, self.azienda), "username": nome, "password": PWD})  # fmt: skip
        r.raise_for_status()
        self.h = {"Authorization": f"Bearer {r.json()['ticket']}"}
        if self.mestiere != "operatore":
            (await self.client.post("/api/v1/me/context", headers=self.h, json={"site_id": self.k("sede", self.sede)})).raise_for_status()  # fmt: skip

    async def leggi(self, dove: str, **q: Any) -> httpx.Response:
        return await self.client.get(dove, headers=self.h, params=q)

    async def scrivi(self, dove: str, corpo: Any, **h: str) -> httpx.Response:
        return await self.client.post(dove, headers={**self.h, **h}, json=corpo)

    async def domanda(self, registro: Registro) -> str | None:
        """Una richiesta nuova per un paziente a caso, in un giorno a caso delle prossime due settimane: la sua occorrenza."""
        giorno = (OGGI + timedelta(days=self.rnd.randint(1, 14))).isoformat()
        riga = {"service_id": self.k("prestazione", 0), "requested_date": giorno, "window": {"start": "08:00", "end": "17:30", "mode": "inizio"}}  # fmt: skip
        paziente = self.k("paziente", self.sede, self.rnd.randrange(self.m.pazienti))
        r = await registro("richiesta salvata", self.scrivi(self.s("requests"), {"patient_id": paziente, "lines": [riga]}, **{"Idempotency-Key": str(uuid.uuid4())}))  # fmt: skip
        if r is None or r.status_code >= 300:
            return None
        nata = r.json()
        r = await registro("richiesta pronta", self.client.patch(self.s(f"requests/{nata['id']}"), headers={**self.h, "If-Match": f'"{nata["version"]}"'}, json={"state": "da_pianificare"}))  # fmt: skip
        if r is None or r.status_code >= 300:
            return None
        r = await registro(
            "visite di una richiesta", self.leggi(self.s(f"requests/{nata['id']}/occurrences"))
        )
        return None if r is None or r.status_code >= 300 else str(r.json()["items"][0]["id"])


Azione = Callable[[Persona], Awaitable[httpx.Response]]


def _get(dove: Callable[[Persona], str], **q: Any) -> Azione:
    async def fai(p: Persona) -> httpx.Response:
        return await p.leggi(dove(p), **{k: v(p) if callable(v) else v for k, v in q.items()})

    return fai


def _statistiche(giorni: int, sedi: bool = False, **extra: Any) -> Azione:
    async def fai(p: Persona) -> httpx.Response:
        corpo = {
            "period_start": (OGGI - timedelta(days=giorni)).isoformat(),
            "period_end": OGGI.isoformat(),
            **extra,
        }
        if sedi:
            corpo["site_ids"] = [p.k("sede", p.sede)]
        return await p.scrivi(p.t("reporting/queries"), corpo)

    return fai


async def _invia(p: Persona) -> httpx.Response:
    corpo = {"kind": "sede", "operator_id": p.k("operatore", p.sede, p.rnd.randrange(p.m.operatori)), "body": ms.testo(p.rnd, 12), "client_message_id": str(uuid.uuid4())}  # fmt: skip
    return await p.scrivi(p.s("conversations/messages"), corpo)


async def _esporta(p: Persona) -> httpx.Response:
    return await p.scrivi(p.s("exports"), {"dataset": "visite", "columns": ["inizio", "paziente", "prestazione", "operatori", "veicolo", "stato"], "format": "csv", "period_start": (OGGI - timedelta(days=30)).isoformat(), "period_end": IERI.isoformat()})  # fmt: skip


def _comune(p: Persona) -> str:
    return p.rnd.choice(ms.COMUNI)


LETTURE: dict[str, dict[str, Azione]] = {
    "ufficio": {
        "visite del giorno": _get(lambda p: p.s("visits"), **{"from": OGGI, "to": OGGI, "limit": 100}),
        "visite della settimana": _get(lambda p: p.s("visits"), **{"from": OGGI, "to": OGGI + timedelta(days=6), "limit": 100}),
        "quadro della sede": _get(lambda p: p.s("dashboard")),
        "pazienti per cognome": _get(lambda p: p.s("patients"), q=lambda p: f"paziente{p.rnd.randrange(p.m.pazienti) // 10:03d}"),
        "richieste": _get(lambda p: p.s("requests"), limit=50),
        "operatori": _get(lambda p: p.s("operators"), limit=50),
        "turni della settimana": _get(lambda p: p.s("shifts"), **{"from": OGGI, "to": OGGI + timedelta(days=6)}),
        "mezzi": _get(lambda p: p.s("vehicles"), limit=50),
        "avvisi": _get(lambda p: p.t("notifications")),
        "conversazioni": _get(lambda p: p.s("conversations")),
        "messaggi di un operatore": _get(lambda p: p.s(f"conversations/{p.k('canale', p.sede, p.rnd.randrange(p.m.operatori))}/messages")),
        "ricerca generale": _get(lambda p: p.s("search"), q="paziente00"),
        "storico di un mese": _get(lambda p: p.t("operational-history"), **{"from": f"{OGGI - timedelta(days=30)}T00:00:00Z", "to": f"{OGGI}T00:00:00Z", "site_id": lambda p: p.k("sede", p.sede)}),
        "archivio dei messaggi": _get(lambda p: p.s("chat/search")),
        "messaggi con una parola comune": _get(lambda p: p.s("chat/search"), q=_comune),
        "messaggi con una parola rara": _get(lambda p: p.s("chat/search"), q=RARA),
        "messaggi con una parola assente": _get(lambda p: p.s("chat/search"), q=ASSENTE),
        "messaggi con tre parole": _get(lambda p: p.s("chat/search"), q=lambda p: f"{_comune(p)} {_comune(p)} {RARA[:4]}"),
        "messaggi con foto": _get(lambda p: p.s("chat/search"), attachment="foto"),
        "messaggi urgenti in attesa": _get(lambda p: p.s("chat/search"), urgent="in_attesa"),
    },
    "operatore": {
        "agenda dell'operatore": _get(lambda p: "/api/v1/me/agenda", **{"from": IERI, "to": OGGI + timedelta(days=7)}),
        "conversazioni dell'operatore": _get(lambda p: "/api/v1/me/conversations"),
        "profilo dell'operatore": _get(lambda p: "/api/v1/me/profile"),
        "ricerca dell'operatore": _get(lambda p: "/api/v1/me/chat/search", q=RARA),
    },
    "direzione": {
        "statistiche di un mese, una sede": _statistiche(30, sedi=True),
        "statistiche di un mese, tutte le sedi": _statistiche(30),
        "statistiche di un anno, una sede": _statistiche(365, sedi=True),
        "statistiche di un anno, tutte le sedi": _statistiche(365),
    },
}  # fmt: skip


@dataclass
class Registro:
    """Ogni richiesta fatta: classe, secondi, esito, istante in cui e partita."""

    righe: list[tuple[str, float, str, float]] = field(default_factory=list)

    async def __call__(self, che: str, chiama: Awaitable[httpx.Response]) -> httpx.Response | None:
        avvio = time.monotonic()
        r = None
        try:
            r = await chiama
            esito = "ok" if r.status_code < 300 else str(r.status_code)
        except httpx.TimeoutException:
            esito = "senza risposta"
        except httpx.HTTPError as exc:
            esito = type(exc).__name__
        self.righe.append((che, time.monotonic() - avvio, esito, avvio))
        return r


def _conferma(p: Persona, proposta: dict[str, Any]) -> Awaitable[httpx.Response]:
    from tests.pian_ambiente import se, verifica

    occ = [c["occurrence_id"] for c in proposta["changes"]]
    corpo = {"selected_occurrence_ids": occ, "patient_verifications": [verifica(o) for o in occ]}
    return p.scrivi(p.s(f"planning/proposals/{proposta['id']}/confirm"), corpo, **{"Idempotency-Key": str(uuid.uuid4()), **se(proposta["digest"])})  # fmt: skip


async def pianifica(p: Persona, registro: Registro) -> None:
    """Richiesta nuova, orari possibili, conferma del primo."""
    if (occ := await p.domanda(registro)) is None:
        return
    r = await registro(
        "orari per una visita", p.scrivi(p.s("planning/slot-searches"), {"occurrence_id": occ})
    )
    if r is not None and r.status_code == 200 and (proposte := r.json()["proposals"]):
        await registro("conferma di una visita", _conferma(p, proposte[0]))


# --- Una alla volta -----------------------------------------------------------------------------------------------------


async def _singole(base: str, pid: int, m: ms.Misura, volte: int) -> list[dict[str, Any]]:
    esito = []
    async with httpx.AsyncClient(base_url=base, timeout=ATTESA_MASSIMA_S) as client:
        for mestiere, azioni in LETTURE.items():
            p = Persona(client, m, 0, 0, mestiere, 1, random.Random(ms.SEME))
            await p.entra()
            for che, azione in azioni.items():
                r = Registro()
                quante = volte if not che.startswith(PESANTI) else max(3, volte // 5)
                for n in range(3 + quante):
                    if n == 3:
                        prima = consumo(pid)[0]
                    await r(che, azione(p))
                esito.append(_riga(che, r.righe[3:]) | {"a_freddo_s": round(r.righe[0][1], 4), "server_s": round((consumo(pid)[0] - prima) / quante, 4)})  # fmt: skip
        p = Persona(client, m, 0, 0, "ufficio", 1, random.Random(ms.SEME))
        await p.entra()
        for che, scrittura in (
            ("messaggio inviato", _invia),
            ("esportazione di un mese di visite", _esporta),
        ):
            r = Registro()
            for _ in range(3 + volte // 2):
                await r(che, scrittura(p))
            esito.append(_riga(che, r.righe[3:]) | {"a_freddo_s": round(r.righe[0][1], 4)})
        r = Registro()
        for _ in range(3 + volte // 2):
            await pianifica(p, r)
        for che in dict.fromkeys(x[0] for x in r.righe):
            sue = [x for x in r.righe if x[0] == che]
            esito.append(_riga(che, sue[3:]) | {"a_freddo_s": round(sue[0][1], 4)})
    return esito


def _riga(che: str, righe: list[tuple[str, float, str, float]]) -> dict[str, Any]:
    t = [x[1] for x in righe]
    print(f"{che}: p50 {percentile(t, 0.5):.3f} s, max {max(t):.3f} s", flush=True)
    return {
        "operazione": che, "misure": len(t), "p50_s": round(percentile(t, 0.5), 4), "p95_s": round(percentile(t, 0.95), 4),
        "max_s": round(max(t), 4), "esiti": dict(Counter(x[2] for x in righe)),
    }  # fmt: skip


def singole(admin: str, m: ms.Misura, volte: int) -> dict[str, Any]:
    with acceso(admin, m.nome) as (base, pid):
        prima = consumo(pid)
        righe = asyncio.run(_singole(base, pid, m, volte))
        if falliti := [r["operazione"] for r in righe if set(r["esiti"]) != {"ok"}]:
            raise SystemExit(f"operazioni non riuscite: {falliti}")
        dopo = consumo(pid)
    return {"che": "singole", "righe": righe, "cpu_s": round(dopo[0] - prima[0], 1), "memoria_mb": [round(prima[1]), round(dopo[1])]}  # fmt: skip


# --- Insieme ------------------------------------------------------------------------------------------------------------


async def _persona(p: Persona, registro: Registro, fine: float, calcola: bool) -> None:
    """Una persona al lavoro fino a `fine`. Chi `calcola` non si ferma mai."""
    azioni = {**LETTURE["ufficio"], **LETTURE[p.mestiere], "messaggio inviato": _invia}
    pesi = MANSIONI[p.mestiere]
    if not calcola:
        await asyncio.sleep(p.rnd.uniform(0, PAUSA_S))
    while time.monotonic() < fine:
        che = "nuova visita" if calcola else p.rnd.choices(list(pesi), list(pesi.values()))[0]
        if che == "nuova visita":
            await pianifica(p, registro)
        else:
            await registro(che, azioni[che](p))
        if not calcola:
            await asyncio.sleep(p.rnd.expovariate(1 / PAUSA_S))


async def _gradino(
    base: str, pid: int, m: ms.Misura, persone: int, calcoli: int, durata: float
) -> dict[str, Any]:
    rnd, registro = random.Random(f"{ms.SEME}/{persone}/{calcoli}"), Registro()
    limiti = httpx.Limits(max_connections=None, max_keepalive_connections=None)
    async with httpx.AsyncClient(base_url=base, timeout=ATTESA_MASSIMA_S, limits=limiti) as client:
        tutte = []
        for n in range(persone + calcoli):
            mestiere = MESTIERI[n * 7 % len(MESTIERI)] if n < persone else "ufficio"
            posto = n % (m.aziende * m.sedi)  # una sede dopo l'altra
            p = Persona(
                client,
                m,
                posto % m.aziende,
                posto // m.aziende,
                mestiere,
                n // (m.aziende * m.sedi) % m.operatori,
                random.Random(rnd.random()),
            )
            await p.entra()
            tutte.append(p)
        avvio = time.monotonic()
        conta, fine = avvio + RISCALDAMENTO_S, avvio + RISCALDAMENTO_S + durata

        async def misura() -> tuple[float, float]:
            await asyncio.sleep(max(0.0, conta - time.monotonic()))
            server, io = consumo(pid)[0], time.process_time()
            await asyncio.sleep(max(0.0, fine - time.monotonic()))
            return consumo(pid)[0] - server, time.process_time() - io

        lavoro = asyncio.gather(*(_persona(p, registro, fine, n >= persone) for n, p in enumerate(tutte)))
        usato = await misura()
        await lavoro
    righe = [x for x in registro.righe if x[3] >= conta]
    per_classe = defaultdict(list)
    for x in righe:
        per_classe[x[0]].append(x)
        if not x[0].startswith(PESANTI):
            per_classe["tutte le pagine"].append(x)
    print(f"--- {persone} persone, {calcoli} calcoli")
    return {
        "persone": persone, "calcoli": calcoli, "secondi": durata, "richieste_al_secondo": round(len(righe) / durata, 1),
        "server_cpu": round(usato[0] / durata, 2), "generatore_cpu": round(usato[1] / durata, 2), "memoria_mb": round(consumo(pid)[1]),
        "classi": [_riga(che, per_classe[che]) for che in sorted(per_classe)],
    }  # fmt: skip


def _confermate(dsn: str) -> set[tuple[str, str, str]]:
    with psycopg.connect(dsn) as c:
        return {(str(a), str(b), str(d)) for a, b, d in c.execute("SELECT tenant_id, site_id, id FROM visit")}


async def _giudica(dsn: str, nuove: set[tuple[str, str, str]]) -> dict[str, int]:
    """Le visite confermate durante la prova e chi viaggia con loro, giudicate dalle regole del programma: quante e quali violazioni."""
    from sqlalchemy import text

    from hcm_backend import db

    engine, motivi, per_sede = db.make_engine(dsn), Counter[str](), defaultdict(list)
    for t, s, v in nuove:
        per_sede[t, s].append(uuid.UUID(v))
    try:
        for (t, s), ids in per_sede.items():
            async with engine.begin() as conn:
                await conn.execute(text("SELECT set_config('hcm.tenant_id', :t, true)"), {"t": t})
                esito, _ = await rivalutazione.valuta_visite(conn, uuid.UUID(t), uuid.UUID(s), ids)
                motivi["controllate"] += len(esito)
                for valutata in esito.values():
                    motivi.update(valutata.valutazione.motivi)
    finally:
        await engine.dispose()
    return dict(motivi)


def insieme(
    admin: str, m: ms.Misura, persone: list[int], calcoli: int, durata: float, processi: int
) -> dict[str, Any]:
    dsn = _dsn(admin, m.nome)
    prima = _confermate(dsn)
    with acceso(admin, m.nome, processi) as (base, pid):
        gradini = [asyncio.run(_gradino(base, pid, m, n, calcoli, durata)) for n in persone]
    nuove = _confermate(dsn) - prima
    return {
        "che": "insieme",
        "processi": processi,
        "gradini": gradini,
        "visite_confermate": len(nuove),
        "controllo": asyncio.run(_giudica(dsn, nuove)),
    }


# --- Tabelle ------------------------------------------------------------------------------------------------------------


def _obiettivo(che: str) -> float | None:
    return next((v for k, v in OBIETTIVI.items() if che.startswith(k)), 0.5)


def _esiti(e: dict[str, int]) -> str:
    return ", ".join(f"{k} {v}" for k, v in sorted(e.items(), key=lambda x: (x[0] != "ok", x[0])))


def tabelle(file: list[Path]) -> str:
    testo: list[str] = []
    for f in file:
        d = json.loads(f.read_text(encoding="utf-8"))
        if d["che"] == "singole":
            testo += [f"### Una richiesta alla volta, misura {d['misura']}", "", "| Operazione | Misure | Esiti | A freddo s | p50 s | p95 s | max s | Server s |", "|---|---|---|---|---|---|---|---|"]  # fmt: skip
            testo += [f"| {r['operazione']} | {r['misure']} | {_esiti(r['esiti'])} | {_numero(r['a_freddo_s'])} | {_numero(r['p50_s'])} | {_numero(r['p95_s'])} | {_numero(r['max_s'])} | {_numero(r['server_s']) if 'server_s' in r else '-'} |" for r in d["righe"]]  # fmt: skip
            testo.append("")
            continue
        for g in d["gradini"]:
            testo += [f"### {g['persone']} persone insieme, {g['calcoli']} calcoli senza sosta, processi del server {d['processi']}, misura {d['misura']}", "", f"{str(g['richieste_al_secondo']).replace('.', ',')} richieste al secondo; processori usati dal server {_numero(g['server_cpu'])}, da chi chiede {_numero(g['generatore_cpu'])}; memoria del server {g['memoria_mb']} MB.", "", "| Operazione | Misure | Esiti | p50 s | p95 s | max s | Obiettivo p95 s |", "|---|---|---|---|---|---|---|"]  # fmt: skip
            for r in g["classi"]:
                o = _obiettivo(r["operazione"])
                testo.append(f"| {r['operazione']} | {r['misure']} | {_esiti(r['esiti'])} | {_numero(r['p50_s'])} | {_numero(r['p95_s'])} | {_numero(r['max_s'])} | {'-' if o is None else _numero(o) + (' sì' if r['p95_s'] <= o else ' NO')} |")  # fmt: skip
            testo.append("")
        testo += [
            f"Visite confermate durante la prova: {d['visite_confermate']}. Controllo: {_esiti(d['controllo'])}.",
            "",
        ]
    return "\n".join(testo)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sotto = p.add_subparsers(dest="che", required=True)
    for che in ("prepara", "singole", "insieme"):
        x = sotto.add_parser(che)
        x.add_argument("misura", choices=tuple(ms.MISURE))
        x.add_argument("--admin", required=True)
        x.add_argument("--uscita", type=Path)
        x.add_argument("--volte", type=int, default=20)
        x.add_argument("--persone", type=int, nargs="+", default=[10, 30, 60])
        x.add_argument("--calcoli", type=int, default=0)
        x.add_argument("--processi", type=int, default=1)
        x.add_argument("--durata", type=float, default=60.0)
    sotto.add_parser("tabelle").add_argument("file", type=Path, nargs="+")
    a = p.parse_args(argv)
    if a.che == "tabelle":
        print(tabelle(a.file))
        return 0
    m = ms.MISURE[a.misura]
    if a.che == "prepara":
        prepara(a.admin, m)
        return 0
    d = (
        singole(a.admin, m, a.volte)
        if a.che == "singole"
        else insieme(a.admin, m, a.persone, a.calcoli, a.durata, a.processi)
    )
    d = {"misura": m.nome, "versione_dati": ms.VERSIONE, "ambiente": ambiente(1), **d}
    if a.uscita:
        a.uscita.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(tabelle([a.uscita]) if a.uscita else json.dumps(d, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
