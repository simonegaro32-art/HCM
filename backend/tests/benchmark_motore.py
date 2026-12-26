# ruff: noqa: E501 (testo lungo; stampa le tabelle)
"""Benchmark riproducibile del motore (W-ARC-006, W-ARC-018; MAT-029, TST-016; DEC-126, DEC-127; TBD-26; DoR M07 §10).

Dati SINTETICI a seme fisso (`benchmark_corpo.py`), tempi della matrice finta, nessun DB. Non e una prova e pytest non lo
raccoglie: `test_benchmark.py` ne esegue in CI una versione piccola. Da `backend/`, con `PYTHONPATH=src`:

    python -m tests.benchmark_motore corpo --semi validazione --ripetizioni 3 --uscita X.json
    python -m tests.benchmark_motore strategie --uscita Y.json     stesso caso e stesso tempo, metodi e limiti diversi
    python -m tests.benchmark_motore oracolo --uscita Z.json       casi minuscoli contro l'enumerazione completa
    python -m tests.benchmark_motore tabelle X.json Y.json Z.json  le tabelle in Markdown

Ogni proposta passa dal validatore della conferma e da un controllo con conti propri (`benchmark_controllo.py`). Una sola
violazione fa uscire il comando con errore: un motore veloce che sbaglia non si misura."""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import resource
import statistics
import subprocess
import sys
import time
import uuid
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib.metadata import version
from pathlib import Path
from typing import Any

from hcm_backend import giri, motore, scenari, slot, solutore, urgenze, validatore
from hcm_backend.validatore import CambioProposto
from tests import benchmark_controllo as controllo
from tests.benchmark_corpo import (
    CLASSI,
    SEMI_CALIBRAZIONE,
    SEMI_VALIDAZIONE,
    Caso,
    TempiContati,
    impronta,
    limiti,
)
from tests.slot_ambiente import ADESSO

Riga = dict[str, Any]
SEMI = {"calibrazione": SEMI_CALIBRAZIONE, "validazione": SEMI_VALIDAZIONE}
LIMITI = (
    "dati e strade inventati, una macchina sola, un calcolo alla volta per processo; nessuna prova di carico"
)
PER_CHIAMATA = 100  # come `stime.TRATTE_PER_CHIAMATA`

# Le strategie a confronto, a parita di caso e di tetto. `adattivo` e il prodotto com'e.
STRATEGIE: dict[str, dict[str, float]] = {
    "costruzione": {"VISITE_PER_SOLVER": 0, "GIRI_A_VUOTO": 0},
    "ricerca_locale": {"VISITE_PER_SOLVER": 0},
    "adattivo": {},
    "solver_fino_a_6": {"VISITE_PER_SOLVER": 6},
    "solver_fino_a_15": {"VISITE_PER_SOLVER": 15, "FORME_MASSIME": 20_000},
    "ricerca_breve": {"GIRI_A_VUOTO": 15},
    "ricerca_lunga": {"GIRI_A_VUOTO": 120},
}
CLASSI_STRATEGIE = (
    "giornata_4",
    "giornata_8",
    "giornata_15",
    "giornata_30",
    "giornata_60",
    "settimana_90",
    "serie_30",
    "assenza_media",
    "guasto_media",
)
TETTI = (2.0, 5.0, 15.0)


# --- Una misura -------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Risposta:
    classe: str
    algoritmo: str
    cambi: tuple[slot.Slot | CambioProposto, ...]  # della prima proposta
    proposte: int
    urgenti: int
    servite: int
    continuita: int
    violazioni: tuple[str, ...]


def _validatore(c: Caso, cambi: Sequence[slot.Slot]) -> list[str]:
    occ = {o.id: o for o in c.occorrenze}
    proposti = [CambioProposto.da_slot(occ[s.occorrenza], s) for s in cambi]
    return [f"validatore: {v.codice}" for v in validatore.verifica(proposti, c.risorse, c.adesso)]


def _validatore_scenario(c: Caso, s: scenari.Scenario) -> list[str]:
    visite = {v.occorrenza.id: v.id for g in c.colpiti for v in g.visite}
    ids = {visite[x.occorrenza.id] for x in s.cambi}
    toccati = [g.giro for g in c.colpiti if any(v.id in ids for v in g.visite)]
    libere = slot.senza_giri(c.risorse, {g.id for g in toccati}, ritardi=True)
    r, _ = scenari.dopo(libere, toccati, ids, [v for v, _ in s.irrisolte], c.adesso)
    return [f"validatore: {v.codice}" for v in validatore.verifica(s.cambi, r, c.adesso)]


def _esegui(c: Caso, tetto: float) -> motore.Soluzione | scenari.Esito:
    if c.azione == "scenari":
        return scenari.cerca(c.colpiti, c.risorse, c.adesso, time.monotonic, tetto)
    p = motore.Problema(c.occorrenze, c.risorse, c.adesso, c.azione == "insieme", c.azione == "urgenza")
    return motore.risolvi(p, time.monotonic, tetto)


def _leggi(c: Caso, x: motore.Soluzione | scenari.Esito) -> Risposta:
    violate: list[str] = []
    if isinstance(x, scenari.Esito):
        for s in x.scenari:
            violate += controllo.violazioni_scenario(c, s) + _validatore_scenario(c, s)
        primo = x.scenari[0] if x.scenari else None
        cambi = primo.cambi if primo else ()
        return Risposta(x.classe, x.algoritmo, cambi, len(x.scenari), 0, len(cambi), 0, tuple(violate))
    for p in x.piani:
        violate += controllo.violazioni(c, p.cambi) + _validatore(c, p.cambi)
    m = x.piani[0].metriche if x.piani else motore.Metriche(0, 0, 0, 0)
    primi = x.piani[0].cambi if x.piani else ()
    return Risposta(
        x.classe, x.algoritmo.split("/")[-1], primi, len(x.piani), m.urgenti, m.servite, m.continuita, tuple(violate)
    )  # fmt: skip


def _componenti(c: Caso, cambi: Sequence[slot.Slot | CambioProposto]) -> Riga:
    """Costo del piano separato nelle sue parti (MAT-014): strada, attese, mezzi. E quello in piu rispetto ai giri che gia ci
    sono."""
    strada = attesa = costo = 0
    occ = {o.id: o for o in c.occorrenze} | {
        v.occorrenza.id: v.occorrenza for g in c.colpiti for v in g.visite
    }
    uscite = controllo.uscite_di(cambi, occ)
    sede = c.risorse.sede
    for x in uscite:
        p = giri.calcola(x.fermate, sede)
        strada, attesa = strada + p.viaggio_min, attesa + sum(p.attese_min) * len(x.equipaggio)
        costo += p.costo(len(x.equipaggio))
    basi = {b for x in cambi for b in x.blocchi}
    for g in (g for g in c.risorse.giri if g.id in basi):
        p = giri.calcola(g.fermate, sede)
        strada, attesa = strada - p.viaggio_min, attesa - sum(p.attese_min) * len(g.equipaggio)
        costo -= p.costo(len(g.equipaggio))
    return {
        "costo": costo, "strada_min": strada, "attesa_min": attesa, "uscite": len(uscite),
        "mezzi": len({x.veicolo for x in uscite}),
    }  # fmt: skip


def misura(c: Caso, tetto_s: float | None = None) -> Riga:
    tempi = c.risorse.sede.tempi
    assert isinstance(tempi, TempiContati)
    tempi.tratte.clear()
    cpu, avvio = time.process_time(), time.monotonic()
    x = _esegui(c, tetto_s or c.tetto_s or motore.TETTO_SECONDI)
    secondi, cpu = time.monotonic() - avvio, time.process_time() - cpu
    tratte = len(tempi.tratte)
    r = _leggi(c, x)
    violate = list(r.violazioni)
    if c.atteso is not None and r.classe not in c.atteso:
        violate.append(f"esito {r.classe} non atteso")
    if c.atteso is None and not r.proposte:
        violate.append("nessuna proposta")  # un motore che non risponde non passa a vuoto
    return {
        "classe": c.classe, "seme": c.seme, "esito": r.classe, "metodo": r.algoritmo.split("/")[-1],
        "secondi": round(secondi, 4), "cpu_s": round(cpu, 4), "eleggibili": c.eleggibili, "servite": r.servite,
        "urgenti_chieste": sum(o.urgente for o in c.occorrenze), "urgenti": r.urgenti, "proposte": r.proposte,
        "continuita": r.continuita,
        "ritardate": sum(len(s.impatti) for s in r.cambi[:1] if isinstance(s, slot.Slot)),
        "tratte": tratte, "chiamate": -(-tratte // PER_CHIAMATA), "violazioni": violate, **_componenti(c, r.cambi),
    }  # fmt: skip


# --- Serie di misure --------------------------------------------------------------------------------------------------


def _casi_di(seme: int, classi: Sequence[str]) -> list[Caso]:
    return [CLASSI[c].caso(seme) for c in classi]


def prepara(classi: Sequence[str], semi: Sequence[int], processi: int) -> list[Caso]:
    """Tutti i casi, costruiti una volta sola: per i piu grandi serve piu tempo che per risolverli."""
    with ProcessPoolExecutor(processi) as squadra:
        per_seme = list(squadra.map(_casi_di, semi, [classi] * len(semi)))
    return [x for casi in zip(*per_seme, strict=True) for x in casi]


def _misure(lavoro: tuple[Caso, int, dict[str, float], float | None, str]) -> list[Riga]:
    caso, ripetizioni, valori, tetto, nome = lavoro
    with limiti(**valori):
        righe = [misura(caso, tetto) for _ in range(ripetizioni)]
    memoria = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    return [
        {**r, "ripetizione": n, "strategia": nome, "tetto_s": tetto, "memoria_mb": memoria}
        for n, r in enumerate(righe)
    ]


def _tutte(lavori: Sequence[Any], processi: int) -> list[Riga]:
    righe: list[Riga] = []
    # un caso per processo nuovo: nessuno eredita qualcosa dal precedente (la memoria comprende i casi gia caricati)
    with ProcessPoolExecutor(processi, max_tasks_per_child=1) as squadra:
        for n, r in enumerate(squadra.map(_misure, lavori), 1):
            righe += r
            print(f"{n}/{len(lavori)} {r[0]['classe']}/{r[0]['seme']} {r[0]['strategia']}", file=sys.stderr)
    return righe


def ambiente(processi: int) -> Riga:
    def git(*x: str) -> str:
        r = subprocess.run(["git", *x], capture_output=True, text=True, check=False)  # noqa: S603, S607
        return r.stdout.strip()

    cpu = platform.processor()
    info = Path("/proc/cpuinfo")
    if info.is_file():
        cpu = next(
            (x.split(":")[1].strip() for x in info.read_text().splitlines() if x.startswith("model name")),
            cpu,
        )
    parametri = {
        k: getattr(m, k)
        for m, nomi in (
            (motore, ("TETTO_SECONDI", "QUOTA_CONTROLLO", "VISITE_PER_SOLVER", "FORME_MASSIME", "QUOTA_ELENCHI",
                      "SECONDI_A_LETTERALE", "GIRI_A_VUOTO", "TOLLERANZA", "SEME")),
            (solutore, ("LETTERALI_MASSIMI",)),
            (urgenze, ("QUOTA_TERRITORIO", "CONSERVATI_TERRITORIO")),
            (giri, ("C_VIAGGIO", "C_ATTESA", "ATTESA_LUNGA_MIN")),
        )
        for k in nomi
    }  # fmt: skip
    return {
        "commit": git("rev-parse", "HEAD"), "modifiche_locali": bool(git("status", "--porcelain", "--", "src", "tests", "requirements-dev.lock")),
        "quando": datetime.now(UTC).isoformat(timespec="seconds"), "cpu": cpu, "architettura": platform.machine(),
        "cpu_disponibili": os.cpu_count(), "ram_mb": os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") // 2**20,
        "sistema": platform.platform(), "python": platform.python_version(), "ortools": version("ortools"),
        "thread_del_solver": 1, "processi_insieme": processi, "viaggi": "matrice finta", "parametri": parametri,
        "config_hash": hashlib.sha256(json.dumps(parametri, sort_keys=True).encode()).hexdigest(),
    }  # fmt: skip


def corpo(casi: Sequence[Caso], ripetizioni: int, processi: int) -> list[Riga]:
    return _tutte([(c, ripetizioni, {}, None, "adattivo") for c in casi], processi)


def strategie(casi: Sequence[Caso], processi: int) -> list[Riga]:
    tetto = motore.TETTO_SECONDI
    lavori: list[Any] = [(c, 1, v, tetto, n) for c in casi for n, v in STRATEGIE.items()]
    lavori += [(c, 1, {}, t, f"tetto_{t:g}") for c in casi for t in TETTI if t != tetto]
    return _tutte(lavori, processi)


SENZA_PIANO = ("impossibile", "senza_strada", "senza_tempo")  # nessuna proposta puo essere la risposta giusta


def a_vuoto(righe: Sequence[Riga]) -> list[str]:
    """Le classi in cui nessun caso ha dato una proposta: zero violazioni non proverebbe nulla."""
    classi = dict.fromkeys(r["classe"] for r in righe if "classe" in r and r["classe"] not in SENZA_PIANO)
    return [k for k in classi if not any(r["proposte"] for r in righe if r["classe"] == k)]


def _impronta_oracolo(semi: Sequence[int]) -> str:
    from tests.test_motore_oracolo import _istanza

    return impronta(Caso("oracolo", s, "insieme", tuple(o), r) for s in semi for o, r in [_istanza(s)])


def _oracolo(seme: int) -> Riga:
    from tests.test_motore_oracolo import _istanza, _Oracolo

    occ, r = _istanza(seme)
    atteso = _Oracolo(occ, r).migliore()
    avvio = time.monotonic()
    x = motore.risolvi(motore.Problema(tuple(occ), r, ADESSO, insieme=True), time.monotonic)
    secondi = time.monotonic() - avvio
    trovato = x.piani[0].metriche.chiave if x.piani else (0, 0, 0, 0)
    c = Caso("oracolo", seme, "insieme", tuple(occ), r)
    violate = [v for p in x.piani for v in (*controllo.violazioni(c, p.cambi), *_validatore(c, p.cambi))]
    return {
        "seme": seme, "esito": x.classe, "metodo": x.algoritmo.split("/")[-1], "secondi": round(secondi, 4),
        "ottimo": atteso, "trovato": trovato, "uguale": atteso == trovato, "violazioni": violate,
    }  # fmt: skip


# --- Tabelle ----------------------------------------------------------------------------------------------------------


def percentile(valori: Sequence[float], p: float) -> float:
    """Il valore osservato sotto cui sta almeno la quota `p` (nessuna interpolazione)."""
    ordinati = sorted(valori)
    return ordinati[max(0, math.ceil(p * len(ordinati)) - 1)]


def _numero(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def tabella_corpo(righe: Sequence[Riga]) -> str:
    testo = [
        "| Classe | Casi | Misure | Esiti | Metodo | Servite | Urgenti | Proposte per caso | p50 s | p95 s | max s | CPU s | RAM MB | Tratte | Violazioni |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|",
    ]
    for classe in dict.fromkeys(r["classe"] for r in righe):
        rs = [r for r in righe if r["classe"] == classe]
        prime = [r for r in rs if r["ripetizione"] == 0]
        tempi = [r["secondi"] for r in rs]
        esiti = ", ".join(f"{k} {v}" for k, v in Counter(r["esito"] for r in rs).most_common())
        metodi = ", ".join(k for k, _ in Counter(r["metodo"] for r in rs).most_common())
        urgenti = sum(r["urgenti_chieste"] for r in prime)
        testo.append(
            f"| {classe} | {len(prime)} | {len(rs)} | {esiti} | {metodi} | {sum(r['servite'] for r in prime)}/{sum(r['eleggibili'] for r in prime)} | "
            f"{sum(r['urgenti'] for r in prime)}/{urgenti} | {_numero(statistics.mean(r['proposte'] for r in prime))} | "
            f"{_numero(percentile(tempi, 0.5))} | {_numero(percentile(tempi, 0.95))} | {_numero(max(tempi))} | "
            f"{_numero(statistics.mean(r['cpu_s'] for r in rs))} | {max(r['memoria_mb'] for r in rs)} | "
            f"{round(statistics.mean(r['tratte'] for r in prime))} | {sum(len(r['violazioni']) for r in rs)} |"
        )
    return "\n".join(testo)


def _qualita(r: Riga) -> tuple[int, int, int]:
    return (r["urgenti"], r["servite"], -r["costo"])


def tabella_strategie(righe: Sequence[Riga]) -> str:
    """Per ogni classe e strategia: quante volte trova il migliore CONOSCIUTO, quante visite perde, e il costo in piu nei soli
    casi con le stesse visite servite (costi di piani diversi per copertura non si confrontano)."""
    testo = [
        "| Classe | Strategia | Uguale al migliore conosciuto | Visite in meno | Costo in più, a parità di visite | Dimostrati ottimi | p50 s | max s |",
        "|---|---|---|---|---|---|---|---|",
    ]
    per_caso: dict[tuple[str, int], list[Riga]] = {}
    for r in righe:
        per_caso.setdefault((r["classe"], r["seme"]), []).append(r)
    migliori = {k: max(map(_qualita, rs)) for k, rs in per_caso.items()}
    for classe in dict.fromkeys(r["classe"] for r in righe):
        for nome in dict.fromkeys(r["strategia"] for r in righe):
            rs = [r for r in righe if (r["classe"], r["strategia"]) == (classe, nome)]
            uguali = perse = 0
            extra = []
            for r in rs:
                m, q = migliori[(classe, r["seme"])], _qualita(r)
                uguali += q == m
                perse += m[1] - q[1]
                if q[:2] == m[:2]:
                    extra.append(100 * (m[2] - q[2]) / max(1, -m[2]))
            media = (
                f"{_numero(statistics.mean(extra))} % ({len(extra)} casi)" if extra else "non confrontabile"
            )
            tempi = [r["secondi"] for r in rs]
            ottimi = sum(r["esito"] == "OPTIMAL" for r in rs)
            testo.append(
                f"| {classe} | {nome} | {uguali}/{len(rs)} | {perse} | {media} | {ottimi}/{len(rs)} | "
                f"{_numero(percentile(tempi, 0.5))} | {_numero(max(tempi))} |"
            )
    return "\n".join(testo)


def tabella_oracolo(righe: Sequence[Riga]) -> str:
    esiti = ", ".join(f"{k} {v}" for k, v in Counter(r["esito"] for r in righe).most_common())
    return "\n".join(
        (
            "| Casi | Uguali all'ottimo enumerato | Esiti | Violazioni | max s |", "|---|---|---|---|---|",
            f"| {len(righe)} | {sum(r['uguale'] for r in righe)} | {esiti} | {sum(len(r['violazioni']) for r in righe)} | {_numero(max(r['secondi'] for r in righe))} |",
        )
    )  # fmt: skip


TABELLE = {"corpo": tabella_corpo, "strategie": tabella_strategie, "oracolo": tabella_oracolo}


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Benchmark del motore, dati sintetici")
    p.add_argument("che", choices=("corpo", "strategie", "oracolo", "tabelle"))
    p.add_argument("file", nargs="*", help="per `tabelle`: i risultati da leggere")
    p.add_argument("--semi", choices=tuple(SEMI), default="calibrazione")
    p.add_argument("--ripetizioni", type=int, default=1)
    p.add_argument(
        "--processi", type=int, default=1, help="1 per misurare i tempi, di piu per confrontare la qualita"
    )
    p.add_argument("--classi", nargs="*", default=list(CLASSI), choices=tuple(CLASSI))
    p.add_argument("--uscita", type=Path)
    a = p.parse_args(argv)
    if a.che == "tabelle":
        for f in a.file:
            d = json.loads(Path(f).read_text(encoding="utf-8"))
            print(f"### {d['che']}, semi {d['semi']}\n\n{TABELLE[d['che']](d['righe'])}\n")
        return 0
    semi: Sequence[int] = SEMI[a.semi]
    avvio = time.monotonic()
    if a.che == "corpo":
        casi = prepara(a.classi, semi, os.cpu_count() or 1)
        righe = corpo(casi, a.ripetizioni, a.processi)
    elif a.che == "strategie":
        casi = prepara(CLASSI_STRATEGIE, semi, os.cpu_count() or 1)
        righe = strategie(casi, a.processi)
    else:
        casi, semi = [], range(1000, 1200)  # diversi da quelli della prova in CI
        with ProcessPoolExecutor(a.processi) as squadra:
            righe = list(squadra.map(_oracolo, semi))
    violate = sum(len(r["violazioni"]) for r in righe) + sum(not r.get("uguale", True) for r in righe)
    vuote = a_vuoto(righe)
    dati = {
        "id": str(uuid.uuid4()), "test_id": ["TV-ARC-018", "TV-OPT-015"], "che": a.che, "semi": f"{min(semi)}-{max(semi)}", "requisiti": ["REQ-ARC-018", "REQ-OPT-015"],
        "accettazione": ["CA-ARC-018-01", "CA-OPT-015-01"], "ambiente": ambiente(a.processi),
        "impronte": {k: impronta(c for c in casi if c.classe == k) for k in dict.fromkeys(c.classe for c in casi)}
        or {"oracolo": _impronta_oracolo(semi)},
        "limiti": LIMITI, "durata_s": round(time.monotonic() - avvio),
        "esito": "FAIL" if violate or vuote else "PASS", "righe": righe,
    }  # fmt: skip
    if a.uscita:
        testata = {k: v for k, v in dati.items() if k != "righe"}
        corpo_righe = ",\n".join(json.dumps(r, ensure_ascii=False) for r in righe)
        testo = (
            json.dumps(testata, ensure_ascii=False, indent=1)[:-2]
            + f',\n "righe": [\n{corpo_righe}\n ]\n}}\n'
        )
        a.uscita.write_text(testo, encoding="utf-8")
    print(TABELLE[a.che](righe))
    for r in righe:
        if r["violazioni"]:
            print(
                f"VIOLAZIONI {r.get('classe', 'oracolo')}/{r['seme']}: {Counter(r['violazioni'])}",
                file=sys.stderr,
            )
    if vuote:
        print(f"SENZA PROPOSTE: {', '.join(vuote)}", file=sys.stderr)
    return 1 if violate or vuote else 0


if __name__ == "__main__":
    sys.exit(main())
