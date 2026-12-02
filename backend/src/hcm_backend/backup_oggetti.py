"""Copia degli allegati e controllo di coerenza con il database (W-SEC-013; HCM-10 INF-025, INF-027 punto 4).

- copia: ogni oggetto del bucket degli allegati pubblicati in una cartella datata, con manifest SHA-256.
  La quarantena non si copia: i file non ancora puliti o infetti non entrano nelle copie.
- ripristina: rimette nel bucket gli oggetti di una copia, solo se ogni file combacia col manifest.
- verifica: confronta le righe del database (tenant, id, stato, sha256) con gli oggetti presenti.
  Dopo un ripristino segnala gli allegati "pulito" senza oggetto (da rivedere: possibile rimozione legittima
  posteriore al punto di ripristino, da non far riapparire), gli oggetti senza allegato pubblicato (orfani)
  e quelli alterati. Nessuna correzione automatica: l'esito va al tecnico prima di riaprire gli accessi.

Uso (servizio compose backup-oggetti): python -m hcm_backend.backup_oggetti --cartella DIR AZIONE
AZIONE: copia | ripristina | verifica. `verifica` legge le righe CSV da stdin, estratte dal tecnico
con il ruolo di amministrazione.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import sys
import time
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Protocol

from hcm_backend import osservabilita
from hcm_backend.allegati import ALLEGATI


class Bucket(Protocol):
    def elenca(self) -> list[str]: ...

    def leggi(self, chiave: str) -> bytes: ...

    def metti(self, chiave: str, dati: bytes) -> None: ...


class CopiaNonValida(Exception):
    """File della copia diverso dal manifest: la copia non si usa."""


def _sha(dati: bytes) -> str:
    return hashlib.sha256(dati).hexdigest()


def copia(bucket: Bucket, radice: Path, ora: float | None = None) -> Path:
    nome = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime(time.time() if ora is None else ora))
    parziale, finale = radice / f".parziale-{nome}", radice / nome
    manifest: dict[str, str] = {}
    for chiave in sorted(bucket.elenca()):
        dati = bucket.leggi(chiave)
        destinazione = parziale / "oggetti" / chiave
        destinazione.parent.mkdir(parents=True, exist_ok=True)
        destinazione.write_bytes(dati)
        manifest[chiave] = _sha(dati)
    parziale.mkdir(parents=True, exist_ok=True)
    (parziale / "manifest.json").write_text(json.dumps(manifest, indent=1, sort_keys=True))
    parziale.rename(finale)
    osservabilita.log().info("backup_oggetti.copia", oggetti=len(manifest), copia=nome)
    return finale


def ultima_copia(radice: Path) -> Path:
    copie = sorted(p for p in radice.iterdir() if p.is_dir() and not p.name.startswith("."))
    if not copie:
        raise CopiaNonValida("nessuna copia")
    return copie[-1]


def ripristina(bucket: Bucket, cartella: Path) -> int:
    manifest: dict[str, str] = json.loads((cartella / "manifest.json").read_text())
    contenuti = {}
    for chiave, sha in manifest.items():  # tutto verificato prima di scrivere qualcosa
        dati = (cartella / "oggetti" / chiave).read_bytes()
        if _sha(dati) != sha:
            raise CopiaNonValida(f"oggetto alterato nella copia: {chiave}")
        contenuti[chiave] = dati
    for chiave, dati in contenuti.items():
        bucket.metti(chiave, dati)
    osservabilita.log().info("backup_oggetti.ripristino", oggetti=len(contenuti), copia=cartella.name)
    return len(contenuti)


@dataclass
class Coerenza:
    mancanti: list[str] = field(default_factory=list)
    orfani: list[str] = field(default_factory=list)
    alterati: list[str] = field(default_factory=list)

    @property
    def coerente(self) -> bool:
        return not (self.mancanti or self.orfani or self.alterati)


def verifica(righe: Iterable[tuple[str, str, str, str]], oggetti: dict[str, str]) -> Coerenza:
    """righe: (tenant_id, id, stato, sha256) dal DB; oggetti: chiave → sha256 del contenuto nel bucket."""
    esito = Coerenza()
    attesi: dict[str, str] = {}
    for tenant, allegato, stato, sha in righe:
        if stato == "pulito":
            attesi[f"{tenant}/{allegato}"] = sha
    for chiave, sha in sorted(attesi.items()):
        if chiave not in oggetti:
            esito.mancanti.append(chiave)
        elif oggetti[chiave] != sha:
            esito.alterati.append(chiave)
    esito.orfani = sorted(set(oggetti) - set(attesi))
    return esito


class BucketS3:
    def __init__(self, client: object, nome: str = ALLEGATI) -> None:
        self.client, self.nome = client, nome

    def elenca(self) -> list[str]:
        chiavi: list[str] = []
        pagine = self.client.get_paginator("list_objects_v2").paginate(Bucket=self.nome)  # type: ignore[attr-defined]
        for pagina in pagine:
            chiavi += [o["Key"] for o in pagina.get("Contents", [])]
        return chiavi

    def leggi(self, chiave: str) -> bytes:
        corpo: bytes = self.client.get_object(Bucket=self.nome, Key=chiave)["Body"].read()  # type: ignore[attr-defined]
        return corpo

    def metti(self, chiave: str, dati: bytes) -> None:
        self.client.put_object(Bucket=self.nome, Key=chiave, Body=dati)  # type: ignore[attr-defined]


def main(argv: list[str] | None = None) -> int:
    from hcm_backend.allegati import ArchivioS3
    from hcm_backend.config import Settings

    parser = argparse.ArgumentParser(description="Copia e verifica degli allegati (W-SEC-013)")
    parser.add_argument("--cartella", type=Path, required=True)
    parser.add_argument("azione", choices=["copia", "ripristina", "verifica"])
    args = parser.parse_args(argv)
    osservabilita.configura("backup-oggetti")
    s = Settings.from_env()
    if not (s.s3_url and s.s3_access_key and s.s3_secret_key):
        parser.error("storage S3 non configurato")
    archivio = ArchivioS3(s.s3_url, s.s3_access_key, s.s3_secret_key)
    archivio.assicura_bucket()
    bucket = BucketS3(archivio.client)
    if args.azione == "copia":
        print(f"copia {copia(bucket, args.cartella).name}")
    elif args.azione == "ripristina":
        cartella = ultima_copia(args.cartella)
        print(f"ripristinati {ripristina(bucket, cartella)} oggetti dalla copia {cartella.name}")
    else:
        righe = [(r[0], r[1], r[2], r[3]) for r in csv.reader(sys.stdin) if r]
        oggetti = {k: _sha(bucket.leggi(k)) for k in bucket.elenca()}
        esito = verifica(righe, oggetti)
        print(f"mancanti {len(esito.mancanti)} orfani {len(esito.orfani)} alterati {len(esito.alterati)}")
        for tipo in ("mancanti", "orfani", "alterati"):
            for chiave in getattr(esito, tipo):
                print(f"{tipo}: {chiave}")
        return 0 if esito.coerente else 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
