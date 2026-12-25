# ruff: noqa: E501, S311 (testo lungo; seme fisso, nessuna crittografia; stampa la tabella)
"""Benchmark riproducibile del motore (W-ARC-006, W-ARC-018; DEC-126, DEC-127; TBD-26). Dati SINTETICI a seme fisso,
tempi della matrice finta, nessun DB. Non e una prova e pytest non lo raccoglie: serve a scegliere i limiti provvisori.

Da `backend/`, circa un minuto: `PYTHONPATH=src python -m tests.benchmark_motore`
"""

from __future__ import annotations

import random
import resource
import time

from hcm_backend import motore, slot, solutore, uscite
from hcm_backend.fattibilita import Margine
from hcm_backend.idoneita import RuoloRichiesto
from hcm_backend.viaggi import Punto
from tests.slot_ambiente import ADESSO, GIORNO, Q1, Q2, mezzo, occorrenza, operatore, sede, turno, u

# visite, operatori, mezzi di una giornata
DIMENSIONI = (
    (1, 10, 5),
    (2, 10, 5),
    (4, 20, 8),
    (6, 20, 8),
    (8, 20, 8),
    (10, 20, 8),
    (15, 30, 10),
    (30, 40, 15),
)
SEMI = (1, 2, 3)


def caso(seme: int, visite: int, operatori: int, mezzi: int) -> tuple[list[slot.Occorrenza], slot.Risorse]:
    rnd = random.Random(seme)
    occ = []
    for i in range(visite):
        ora = rnd.randint(8, 16)
        una = (RuoloRichiesto(rnd.choice([Q1, Q1, Q2]), 1),)
        occ.append(
            occorrenza(
                i + 1,
                da=(ora, 0),
                a=(min(ora + rnd.choice([1, 2, 3]), 20), 0),
                domicilio=Punto(12 + rnd.choice([0, 0.02, 0.05, 0.1]), 42 + rnd.choice([0, 0.03, 0.06])),
                durata_s=rnd.choice([1800, 2700, 3600]),
                requisiti=una if rnd.random() < 0.8 else (RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1)),
                preferiti=frozenset({u(101)}) if rnd.random() < 0.3 else frozenset(),
            )
        )
    ops = tuple(
        operatore(100 + i, rnd.choice([(Q1,), (Q2,), (Q1, Q2)]), turno(GIORNO, rnd.choice([7, 8, 12]), 20), guida=rnd.random() < 0.8)
        for i in range(operatori)
    )  # fmt: skip
    return occ, slot.Risorse(
        sede(Margine(True, 10, 5, 20), 5), ops, tuple(mezzo(500 + i, f"V{i}") for i in range(mezzi))
    )


def main() -> None:
    print(
        "| Visite | Operatori | Mezzi | Seme | Uscite possibili | Letterali | Metodo | Esito | Servite | Secondi |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|")
    for visite, operatori, mezzi in DIMENSIONI:
        for seme in SEMI:
            occ, r = caso(seme, visite, operatori, mezzi)
            elenco = (
                uscite.forme(occ, r, ADESSO, motore.FORME_MASSIME, lambda: False)
                if visite <= motore.VISITE_PER_SOLVER
                else None
            )
            quante = "oltre il limite" if elenco is None or not elenco.completo else str(len(elenco.forme))
            letterali = (
                "" if elenco is None or not elenco.completo else str(solutore.dimensione(elenco.forme))
            )
            avvio = time.monotonic()
            x = motore.risolvi(motore.Problema(tuple(occ), r, ADESSO, insieme=True), time.monotonic)
            durata = time.monotonic() - avvio
            servite = x.piani[0].metriche.servite if x.piani else 0
            print(
                f"| {visite} | {operatori} | {mezzi} | {seme} | {quante} | {letterali} | {x.algoritmo.split('/')[1]} | {x.classe} | {servite} | {durata:.2f} |"
            )
    print(f"\nMemoria massima del processo: {resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024} MB")


if __name__ == "__main__":
    main()
