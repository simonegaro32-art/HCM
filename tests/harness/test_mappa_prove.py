"""La mappa fra requisiti e prove (CA-ARC-019-01, CA-ARC-020-01): quella vera torna, e il controllo vede gli errori."""
from __future__ import annotations

import importlib.util
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_mappa_prove", ROOT / "scripts" / "check_mappa_prove.py")
mp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mp)

VOCI = {"requisiti": {"REQ-XXX-001": "Uno"}, "scenari": {"UA-01": "Due"}}
PROVA = "a/test_x.py::test_vera"


@pytest.fixture
def radice(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "a" / "test_x.py").write_text(
        "def test_vera():\n    pass\n\n\n@pytest.mark.skip(reason='x')\ndef test_spenta():\n    pass\n\n\n"
        "@pytest.mark.skip(\n    reason='x'\n)\n@pytest.mark.db\ndef test_spenta_su_piu_righe():\n    pass\n\n\n"
        "# def test_commentata(): una volta\n"
    )
    (tmp_path / "a" / "y.test.ts").write_text("it(\"dice \\\"ciao\\\"\", () => {});\n")
    (tmp_path / "a" / "gruppo.test.ts").write_text("describe.skip('gruppo', () => {\n  it('dentro', () => {});\n});\n")
    (tmp_path / "a" / "isolata.test.ts").write_text("it('dentro', () => {});\nit.only('sola', () => {});\n")
    (tmp_path / "a" / "test_modulo.py").write_text("pytestmark = [pytest.mark.skip]\n\n\ndef test_vera():\n    pass\n")
    (tmp_path / "a" / "z.sh").write_text('echo "PASS: fatto"\n')
    return tmp_path


def mappa(**requisito):
    return {
        "requisiti": {"REQ-XXX-001": requisito},
        "scenari": {"UA-01": {"copertura": "assente", "manca": "tutto", "quando": ["M12"]}},
    }


def test_la_mappa_vera_torna_e_la_tabella_e_aggiornata(capsys):
    assert mp.main([]) == 0, capsys.readouterr().out
    voci = mp.attesi()
    assert len(voci["requisiti"]) == 213  # HCM-15 §11
    assert {k.rsplit("-", 1)[0] for k in voci["scenari"]} == {"UA", "SY", "FT", "ST", "LD", "MT", "ARCH-VAL"}
    assert len(voci["scenari"]) == 12 + 10 + 12 + 18 + 9 + 24 + 25


def test_le_lacune_di_m11_impediscono_la_chiusura(capsys):
    vera = tomllib.loads(mp.MAPPA.read_text(encoding="utf-8"))
    aperte = [k for s in vera.values() for k, v in s.items() if any(q.startswith("M11") for q in v.get("quando", []))]
    assert mp.main(["--chiusura"]) == (1 if aperte else 0)
    capsys.readouterr()


@pytest.mark.parametrize("prova", [PROVA, 'a/y.test.ts::dice "ciao"', "a/z.sh::PASS: fatto"])
def test_le_prove_vere_si_trovano(radice, prova):
    assert mp.errori(mappa(copertura="completa", prove=[prova]), VOCI, radice) == []


@pytest.mark.parametrize(
    "prova",
    [
        "a/test_x.py::test_ver", "a/test_x.py::test_spenta", "a/test_x.py::test_spenta_su_piu_righe", "a/test_x.py::test_commentata",
        "a/test_x.py", "a/manca.py::test_vera", "a/y.test.ts::altro", "a/gruppo.test.ts::dentro", "a/isolata.test.ts::dentro", "a/test_modulo.py::test_vera", "a/z.sh::PASS: altro",
    ],
)  # fmt: skip
def test_una_prova_inesistente_o_spenta_non_vale(radice, prova):
    assert any("inesistente" in e for e in mp.errori(mappa(copertura="completa", prove=[prova]), VOCI, radice))


@pytest.mark.parametrize(
    "requisito",
    [
        {"copertura": "completa"},
        {"copertura": "ottima", "prove": [PROVA]},
        {"copertura": "parziale", "prove": [PROVA]},
        {"copertura": "parziale", "prove": [PROVA], "manca": "qualcosa", "quando": ["M12", "prima o poi"]},
        {"copertura": "completa", "prove": [PROVA], "manca": "qualcosa", "quando": ["M12"]},
        {"copertura": "assente", "prove": [PROVA], "manca": "qualcosa", "quando": ["M12"]},
        {"copertura": "parziale", "prove": [PROVA], "manca": "qualcosa", "quando": []},
        {"copertura": "completa", "prove": [PROVA, PROVA]},
        {"copertura": "completa", "prove": [PROVA], "esito": "PASS"},
    ],
)
def test_una_voce_scritta_male_si_vede(radice, requisito):
    assert mp.errori(mappa(**requisito), VOCI, radice)


SPENTE = {
    "test_a.py": [
        "pytestmark = [\n    pytest.mark.db,\n    pytest.mark.skip,\n]\ndef test_x():\n    pass\n",
        "@pytest.mark.skip(reason='x')\n# spenta per ora\n\ndef test_x():\n    pass\n",
        "def test_x():\n    pytest.skip('dopo')\n",
    ],
    "a.spec.ts": [
        "test.describe.fixme('g', () => {\n  test('test_x', () => {});\n});\n",
        "describe.skipIf(true)('g', () => {\n  it('test_x', () => {});\n});\n",
        "/*\ntest('test_x', () => {});\n*/\n",
        "test('test_x', () => {\n  test.skip(true, 'dopo');\n});\n",
        "// test('test_x', () => {});\n",
    ],
    "a.sh": ["# test_x\n"],
}


@pytest.mark.parametrize(("file", "testo"), [(f, t) for f, testi in SPENTE.items() for t in testi])
def test_ogni_modo_di_spegnere_una_prova_si_vede(tmp_path, file, testo):
    (tmp_path / file).write_text(testo)
    assert not mp.prova_esiste(f"{file}::test_x", tmp_path)


def test_una_prova_saltata_solo_a_certe_condizioni_vale(tmp_path):
    (tmp_path / "test_a.py").write_text("@pytest.mark.skipif(SENZA_DB, reason='x')\ndef test_x():\n    if A:\n        pytest.skip('b')\n")
    (tmp_path / "a.spec.ts").write_text("test('test_x', () => {\n  test.skip(ora > 22, 'notte');\n});\n")
    assert mp.prova_esiste("test_a.py::test_x", tmp_path) and mp.prova_esiste("a.spec.ts::test_x", tmp_path)


def test_voci_mancanti_o_in_piu(radice):
    assert mp.errori({"requisiti": {}, "scenari": {}}, VOCI, radice) == [
        "REQ-XXX-001: manca nella mappa", "UA-01: manca nella mappa",
    ]  # fmt: skip
    extra = mappa(copertura="completa", prove=[PROVA])
    extra["requisiti"]["REQ-XXX-002"] = {"copertura": "completa", "prove": [PROVA]}
    extra["altro"] = {}
    assert mp.errori(extra, VOCI, radice) == ["sezione sconosciuta: altro", "REQ-XXX-002: non esiste nella baseline"]
