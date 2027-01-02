"""Collaudo della ripartizione dei test del backend fra i job paralleli di CI (DEC-87): nessun file perso o ripetuto."""
from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "ripartisci_test_backend", ROOT / "scripts" / "ci" / "ripartisci_test_backend.py"
)
rt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rt)


def test_ogni_file_in_una_sola_parte_sui_test_veri():
    pesi = rt.file_di_test(ROOT / "backend" / "tests")
    assert pesi, "nessun test del backend trovato"
    for parti in (1, 2, 3, 4, 6, 7):
        gruppi = rt.ripartisci(pesi, parti)
        tutti = [f for g in gruppi for f in g]
        assert sorted(tutti) == sorted(pesi)
        assert len(tutti) == len(set(tutti))


def test_deterministica_e_bilanciata():
    pesi = {"tests/test_a.py": 10, "tests/test_b.py": 9, "tests/test_c.py": 5, "tests/test_d.py": 4}
    assert rt.ripartisci(pesi, 2) == rt.ripartisci(dict(reversed(pesi.items())), 2)
    assert rt.ripartisci(pesi, 2) == [["tests/test_a.py", "tests/test_d.py"], ["tests/test_b.py", "tests/test_c.py"]]


def test_parte_fuori_intervallo_rifiutata(capsys):
    assert rt.main(["x", "3", "2"]) == 2
    assert rt.main(["x", "0", "2"]) == 2


def test_cartella_vuota_fallisce(tmp_path):
    assert rt.main(["x", "1", "2", str(tmp_path)]) == 1


def test_pesi_dalle_durate_misurate_e_stima_per_i_file_nuovi():
    dimensioni = {"tests/test_a.py": 100, "tests/test_b.py": 300, "tests/test_nuovo.py": 200}
    p = rt.pesi(dimensioni, {"tests/test_a.py": 10, "tests/test_b.py": 30})
    assert p == {"tests/test_a.py": 10_000, "tests/test_b.py": 30_000, "tests/test_nuovo.py": 20_000}
    assert rt.pesi({"tests/test_x.py": 7}, {}) == {"tests/test_x.py": 7}


def test_durate_misurate_coprono_file_esistenti():
    durate = rt.durate_misurate()
    assert durate, "durate_test_backend.json mancante o vuoto"
    esistenti = rt.file_di_test(ROOT / "backend" / "tests")
    assert set(durate) <= set(esistenti), sorted(set(durate) - set(esistenti))
