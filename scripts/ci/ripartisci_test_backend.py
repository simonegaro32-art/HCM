#!/usr/bin/env python3
"""Ripartizione deterministica dei file di test del backend fra i job paralleli di CI (DEC-87).

Ogni file `backend/tests/test_*.py` finisce in esattamente una parte: si ordinano i file per
peso decrescente (a parità, per nome) e ciascuno va alla parte con il totale più basso
(a parità, la parte con l'indice più basso). Il peso è la durata misurata in
`durate_test_backend.json` (secondi); un file non ancora misurato pesa quanto la sua dimensione
convertita in secondi col rapporto medio dei file misurati (in mancanza di misure, la dimensione). Nessun file si perde né si ripete: l'unione delle
parti è l'elenco completo, controllato anche da `tests/harness/test_ripartisci_test_backend.py`.

Uso: python3 scripts/ci/ripartisci_test_backend.py <parte da 1 a N> <N> [cartella dei test]
Stampa i percorsi relativi alla cartella `backend/`, uno per riga.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DURATE = Path(__file__).resolve().parent / "durate_test_backend.json"


def ripartisci(file_e_pesi: dict[str, int], parti: int) -> list[list[str]]:
    if parti < 1:
        raise ValueError("servono almeno una parte")
    gruppi: list[list[str]] = [[] for _ in range(parti)]
    totali = [0] * parti
    for nome, peso in sorted(file_e_pesi.items(), key=lambda kv: (-kv[1], kv[0])):
        i = min(range(parti), key=lambda k: (totali[k], k))
        gruppi[i].append(nome)
        totali[i] += peso
    return [sorted(g) for g in gruppi]


def file_di_test(cartella: Path) -> dict[str, int]:
    return {
        f"tests/{p.name}": p.stat().st_size for p in sorted(cartella.glob("test_*.py")) if p.is_file()
    }


def durate_misurate(percorso: Path = DURATE) -> dict[str, int]:
    if not percorso.is_file():
        return {}
    return {k: int(v) for k, v in json.loads(percorso.read_text(encoding="utf-8"))["secondi"].items()}


def pesi(dimensioni: dict[str, int], durate: dict[str, int]) -> dict[str, int]:
    """Peso in millisecondi: durata misurata, oppure dimensione convertita col rapporto medio."""
    misurati = [f for f in dimensioni if f in durate]
    byte = sum(dimensioni[f] for f in misurati)
    rapporto = sum(durate[f] for f in misurati) * 1000 / byte if byte else 1.0
    return {
        f: durate[f] * 1000 if f in durate else max(1, round(dimensioni[f] * rapporto))
        for f in dimensioni
    }


def main(argv: list[str]) -> int:
    if len(argv) not in (3, 4):
        print(__doc__, file=sys.stderr)
        return 2
    parte, parti = int(argv[1]), int(argv[2])
    if not 1 <= parte <= parti:
        print(f"parte {parte} fuori da 1..{parti}", file=sys.stderr)
        return 2
    cartella = Path(argv[3]) if len(argv) == 4 else ROOT / "backend" / "tests"
    dimensioni = file_di_test(cartella)
    if not dimensioni:
        print(f"nessun file di test in {cartella}", file=sys.stderr)
        return 1
    for nome in ripartisci(pesi(dimensioni, durate_misurate()), parti)[parte - 1]:
        print(nome)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
