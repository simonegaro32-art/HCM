"""Generatore sintetico deterministico per le prove di isolamento multi-tenant (W-ARC-005).

HCM-14 §4 e TST-004: almeno 2 aziende con 2 sedi ciascuna e risorse omonime fra aziende, così un test
che confonde i tenant fallisce davvero (con nomi distinti un filtro sbagliato passerebbe per caso).
Nessun dato reale: nomi inventati, indirizzi fittizi, nessuna persona. Stesso seme, stessi byte.

    python tests/fixtures/sintetici.py --scrivi DIR      # scrive seed.json e manifest.json
    python tests/fixtures/sintetici.py --verifica FILE   # il manifest committato coincide col generato

Gli identificativi sono UUID v5 derivati dal seme e dal percorso logico (azienda/sede/risorsa): non
cambiano da un'esecuzione all'altra né da una macchina all'altra.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

SEME_PREDEFINITO = 20261203
VERSIONE = 1
NAMESPACE = uuid.UUID("5d1a5e1c-0000-4000-8000-00000000a005")  # fisso: W-ARC-005

# Gli stessi nomi di sede e di risorsa in ogni azienda: le omonimie sono volute.
NOMI_SEDI = (("S1", "Sede Centro", "Via Fittizia 1"), ("S2", "Sede Nord", "Via Fittizia 2"))
NOMI_RISORSE = ("Risorsa omonima 01", "Risorsa omonima 02")
AZIENDE = (("alfa", "Azienda Sintetica Alfa"), ("beta", "Azienda Sintetica Beta"))
TESTO_ALLEGATO = "verbale sintetico omonimo"  # identico in ogni azienda: la ricerca non deve incrociarle


def _id(seme: int, *percorso: str) -> uuid.UUID:
    return uuid.uuid5(NAMESPACE, ":".join((str(seme), *percorso)))


@dataclass(frozen=True)
class Risorsa:
    id: uuid.UUID
    nome: str
    sede_id: uuid.UUID


@dataclass(frozen=True)
class Sede:
    id: uuid.UUID
    code: str
    name: str
    address: str


@dataclass(frozen=True)
class Azienda:
    id: uuid.UUID
    code: str
    name: str
    sedi: tuple[Sede, ...]
    risorse: tuple[Risorsa, ...]


@dataclass(frozen=True)
class Dataset:
    seme: int
    aziende: tuple[Azienda, ...]

    def azienda(self, code: str) -> Azienda:
        return next(a for a in self.aziende if a.code == code)

    def a_dict(self) -> dict[str, Any]:
        def pulito(x: Any) -> Any:
            if isinstance(x, uuid.UUID):
                return str(x)
            if isinstance(x, dict):
                return {k: pulito(v) for k, v in x.items()}
            if isinstance(x, (list, tuple)):
                return [pulito(v) for v in x]
            return x

        return {"versione": VERSIONE, "seme": self.seme, "aziende": pulito([asdict(a) for a in self.aziende])}


def genera(seme: int = SEME_PREDEFINITO) -> Dataset:
    aziende = []
    for code, nome in AZIENDE:
        sedi = tuple(Sede(_id(seme, code, "sede", c), c, n, ind) for c, n, ind in NOMI_SEDI)
        risorse = tuple(
            Risorsa(_id(seme, code, s.code, "risorsa", str(i)), r, s.id)
            for s in sedi
            for i, r in enumerate(NOMI_RISORSE)
        )
        aziende.append(Azienda(_id(seme, code, "azienda"), code, nome, sedi, risorse))
    return Dataset(seme, tuple(aziende))


def serializza(dataset: Dataset) -> str:
    return json.dumps(dataset.a_dict(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def manifest(dataset: Dataset) -> dict[str, Any]:
    return {
        "versione": VERSIONE,
        "seme": dataset.seme,
        "aziende": len(dataset.aziende),
        "sedi_per_azienda": sorted({len(a.sedi) for a in dataset.aziende}),
        "risorse": sum(len(a.risorse) for a in dataset.aziende),
        "nomi_omonimi_fra_aziende": sorted(
            {r.nome for r in dataset.aziende[0].risorse} & {r.nome for r in dataset.aziende[1].risorse}
        ),
        "sha256_seed": hashlib.sha256(serializza(dataset).encode("utf-8")).hexdigest(),
        "dati_reali": False,
    }


def carica(conn: Any, dataset: Dataset) -> None:
    """Inserisce aziende e sedi con una connessione psycopg del migrator (il provisioning, non il runtime).

    Le sedi sono tenant-scoped e protette da RLS forzata: per ciascuna azienda si imposta il contesto
    nella stessa transazione, come farebbe l'applicazione.
    """
    for a in dataset.aziende:
        with conn.transaction():
            conn.execute("INSERT INTO tenant (id, code, name) VALUES (%s, %s, %s)", (a.id, a.code, a.name))
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(a.id),))
            for s in a.sedi:
                conn.execute(
                    "INSERT INTO site (id, tenant_id, code, name, address) VALUES (%s, %s, %s, %s, %s)",
                    (s.id, a.id, s.code, s.name, s.address),
                )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    modo = parser.add_mutually_exclusive_group(required=True)
    modo.add_argument("--scrivi", type=Path, metavar="DIR")
    modo.add_argument("--verifica", type=Path, metavar="MANIFEST")
    parser.add_argument("--seme", type=int, default=SEME_PREDEFINITO)
    args = parser.parse_args(argv)
    dataset = genera(args.seme)
    atteso = json.dumps(manifest(dataset), indent=2, sort_keys=True) + "\n"
    if args.scrivi:
        args.scrivi.mkdir(parents=True, exist_ok=True)
        (args.scrivi / "seed.json").write_text(serializza(dataset), encoding="utf-8")
        (args.scrivi / "manifest.json").write_text(atteso, encoding="utf-8")
        return 0
    if not args.verifica.is_file() or args.verifica.read_text(encoding="utf-8") != atteso:
        print(f"Manifest diverso da {args.verifica}: dati sintetici non deterministici o cambiati", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
