"""Generatore sintetico deterministico (W-ARC-005, P5 della DoR; HCM-14 TST-004).

2 aziende, 2 sedi ciascuna, risorse e sedi omonime fra aziende, stesso seme = stessi byte, manifest
committato in `tests/fixtures/manifest.json`. Nessun dato reale.
"""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.conftest import sintetici

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures"


def test_stesso_seme_stessi_byte() -> None:
    assert sintetici.serializza(sintetici.genera()) == sintetici.serializza(sintetici.genera())
    assert sintetici.serializza(sintetici.genera(1)) != sintetici.serializza(sintetici.genera(2))


def test_forma_richiesta_dal_piano() -> None:
    d = sintetici.genera()
    assert len(d.aziende) == 2
    assert all(len(a.sedi) == 2 for a in d.aziende)
    alfa, beta = d.aziende
    # Omonimie volute: stessi nomi di sede e di risorsa, identificativi diversi.
    assert {s.name for s in alfa.sedi} == {s.name for s in beta.sedi}
    assert {r.nome for r in alfa.risorse} == {r.nome for r in beta.risorse}
    tutti = [a.id for a in d.aziende] + [s.id for a in d.aziende for s in a.sedi]
    tutti += [r.id for a in d.aziende for r in a.risorse]
    assert len(set(tutti)) == len(tutti)
    assert all(isinstance(i, uuid.UUID) for i in tutti)


def test_manifest_committato_coincide_col_generato() -> None:
    assert sintetici.main(["--verifica", str(FIXTURES / "manifest.json")]) == 0
    committato = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    assert committato["dati_reali"] is False
    assert (FIXTURES / "seed.json").read_text(encoding="utf-8") == sintetici.serializza(sintetici.genera())


def test_manifest_alterato_viene_rilevato(tmp_path: Path) -> None:
    alterato = tmp_path / "manifest.json"
    dati = json.loads((FIXTURES / "manifest.json").read_text(encoding="utf-8"))
    dati["risorse"] += 1
    alterato.write_text(json.dumps(dati, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    assert sintetici.main(["--verifica", str(alterato)]) == 1


def test_scrittura_ripetibile(tmp_path: Path) -> None:
    assert sintetici.main(["--scrivi", str(tmp_path)]) == 0
    assert (tmp_path / "seed.json").read_text(encoding="utf-8") == (FIXTURES / "seed.json").read_text(
        encoding="utf-8"
    )


@pytest.mark.db
def test_caricamento_nel_database_rispetta_codici_unici_per_azienda(owner_dsn: str) -> None:
    migrate.run(owner_dsn, "upgrade", "head")
    try:
        dataset: Any = sintetici.genera()
        with psycopg.connect(owner_dsn) as conn:
            sintetici.carica(conn, dataset)
            # Stesso codice sede in due aziende: ammesso (omonimia); doppio nella stessa azienda: no.
            conn.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(dataset.aziende[0].id),))
            with pytest.raises(psycopg.errors.UniqueViolation):
                conn.execute(
                    "INSERT INTO site (tenant_id, code, name) VALUES (%s, 'S1', 'doppione')",
                    (dataset.aziende[0].id,),
                )
            conn.rollback()
            assert conn.execute("SELECT count(*) FROM tenant WHERE code = '_segnaposto'").fetchone() == (
                1,
            ), "il segnaposto di 0010 c'e esattamente una volta"
            # Le due aziende caricate; l'azienda segnaposto di 0010 (login con codice ignoto) non conta.
            assert conn.execute("SELECT count(*) FROM tenant WHERE code <> '_segnaposto'").fetchone() == (2,)
    finally:
        migrate.run(owner_dsn, "downgrade", "base")
