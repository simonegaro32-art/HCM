"""Copia degli allegati e coerenza DB ↔ storage (W-SEC-013, CA-SEC-013-01). Storage finto, dati sintetici."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from hcm_backend import backup_oggetti as bo


class BucketMemoria:
    def __init__(self, oggetti: dict[str, bytes] | None = None) -> None:
        self.oggetti = dict(oggetti or {})

    def elenca(self) -> list[str]:
        return list(self.oggetti)

    def leggi(self, chiave: str) -> bytes:
        return self.oggetti[chiave]

    def metti(self, chiave: str, dati: bytes) -> None:
        self.oggetti[chiave] = dati


def sha(d: bytes) -> str:
    return hashlib.sha256(d).hexdigest()


T, A, B = (
    "aaaaaaaa-0000-4000-8000-000000000001",
    "11111111-0000-4000-8000-000000000001",
    "22222222-0000-4000-8000-000000000002",
)


def test_copy_and_restore_after_loss(tmp_path: Path) -> None:
    sorgente = BucketMemoria({f"{T}/{A}": b"uno", f"{T}/{B}": b"due"})
    cartella = bo.copia(sorgente, tmp_path, ora=0)
    assert cartella.name == "19700101T000000Z"
    assert json.loads((cartella / "manifest.json").read_text()) == {
        f"{T}/{A}": sha(b"uno"),
        f"{T}/{B}": sha(b"due"),
    }
    perso = BucketMemoria()  # storage perso
    assert bo.ripristina(perso, bo.ultima_copia(tmp_path)) == 2
    assert perso.oggetti == sorgente.oggetti


def test_tampered_copy_is_refused_and_nothing_written(tmp_path: Path) -> None:
    cartella = bo.copia(BucketMemoria({f"{T}/{A}": b"uno", f"{T}/{B}": b"due"}), tmp_path, ora=0)
    (cartella / "oggetti" / T / B).write_bytes(b"manomesso")
    vuoto = BucketMemoria()
    with pytest.raises(bo.CopiaNonValida):
        bo.ripristina(vuoto, cartella)
    assert vuoto.oggetti == {}, "nessun oggetto scritto da una copia non valida"


def test_consistency_flags_missing_orphan_and_altered() -> None:
    righe = [
        (T, A, "pulito", sha(b"uno")),
        (T, B, "pulito", sha(b"due")),
        (T, "33333333-0000-4000-8000-000000000003", "rimosso", sha(b"tre")),
        (T, "44444444-0000-4000-8000-000000000004", "pulito", sha(b"quattro")),
    ]
    oggetti = {
        f"{T}/{A}": sha(b"uno"),
        f"{T}/{B}": sha(b"cambiato"),
        f"{T}/33333333-0000-4000-8000-000000000003": sha(b"tre"),  # rimosso nel DB: non deve riapparire
    }
    esito = bo.verifica(righe, oggetti)
    assert not esito.coerente
    assert esito.alterati == [f"{T}/{B}"]
    assert esito.mancanti == [f"{T}/44444444-0000-4000-8000-000000000004"]
    assert esito.orfani == [f"{T}/33333333-0000-4000-8000-000000000003"]
    assert bo.verifica(righe[:1], {f"{T}/{A}": sha(b"uno")}).coerente
