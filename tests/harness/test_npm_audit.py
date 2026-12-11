"""Collaudo di scripts/check_npm_audit.py (eccezioni npm audit con scadenza, W-ARC-004)."""
from __future__ import annotations

import datetime as dt
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_npm_audit", ROOT / "scripts" / "check_npm_audit.py")
cna = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cna)

OGGI = dt.date(2026, 12, 2)
ECC = {"progetto": "mobile", "avviso": "GHSA-aaaa-bbbb-cccc", "pacchetto": "terser", "percorso": "expo > terser",
       "motivo": "solo build", "registrata": "2026-12-02", "scadenza": "2026-12-20", "approvazione": "test"}


def audit(*voci, diretto=False):
    vuln = {}
    for nome, ghsa in voci:
        vuln.setdefault(nome, {"isDirect": diretto, "via": []})["via"].append(
            {"name": nome, "url": f"https://github.com/advisories/{ghsa}"})
    # un pacchetto che segnala solo per effetto di un altro: "via" è una stringa, non un avviso
    vuln["expo"] = {"isDirect": True, "via": ["terser"]}
    return {"vulnerabilities": vuln}


def test_avviso_coperto_ok():
    assert cna.controlla("mobile", audit(("terser", "GHSA-aaaa-bbbb-cccc")), {"eccezione": [ECC]}, OGGI) == []


def test_nessun_avviso_nessuna_eccezione_ok():
    assert cna.controlla("mobile", {"vulnerabilities": {}}, {}, OGGI) == []


def test_avviso_nuovo_senza_eccezione_fallisce():
    errs = cna.controlla("mobile", audit(("terser", "GHSA-aaaa-bbbb-cccc"), ("lodash", "GHSA-zzzz")),
                         {"eccezione": [ECC]}, OGGI)
    assert errs == ["mobile: avviso GHSA-zzzz su lodash senza eccezione"]


def test_eccezione_di_altro_progetto_non_vale():
    errs = cna.controlla("frontend", audit(("terser", "GHSA-aaaa-bbbb-cccc")), {"eccezione": [ECC]}, OGGI)
    assert any("senza eccezione" in e for e in errs)


def test_eccezione_scaduta_fallisce():
    errs = cna.controlla("mobile", audit(("terser", "GHSA-aaaa-bbbb-cccc")), {"eccezione": [ECC]},
                         dt.date(2026, 12, 21))
    assert len(errs) == 1 and "SCADUTA" in errs[0]


def test_scadenza_troppo_lunga_fallisce():
    errs = cna.controlla("mobile", audit(("terser", "GHSA-aaaa-bbbb-cccc")),
                         {"eccezione": [{**ECC, "scadenza": "2027-01-10"}]}, OGGI)
    assert any("oltre 31 giorni" in e for e in errs)


def test_eccezione_inutile_fallisce():
    errs = cna.controlla("mobile", {"vulnerabilities": {}}, {"eccezione": [ECC]}, OGGI)
    assert any("non più presente" in e for e in errs)


def test_dipendenza_diretta_non_ammessa():
    errs = cna.controlla("mobile", audit(("terser", "GHSA-aaaa-bbbb-cccc"), diretto=True), {"eccezione": [ECC]}, OGGI)
    assert any("dipendenza diretta" in e for e in errs)


def test_voce_incompleta_o_doppia_fallisce():
    errs = cna.controlla("mobile", audit(("terser", "GHSA-aaaa-bbbb-cccc")), {"eccezione": [{**ECC, "motivo": ""}]}, OGGI)
    assert any("mancano motivo" in e for e in errs)
    errs = cna.controlla("mobile", audit(("terser", "GHSA-aaaa-bbbb-cccc")), {"eccezione": [ECC, dict(ECC)]}, OGGI)
    assert any("due volte" in e for e in errs)


def test_audit_illeggibile_fallisce_chiuso(tmp_path):
    f = tmp_path / "a.json"
    f.write_text('{"error": {"code": "ENOLOCK"}}', encoding="utf-8")
    assert cna.main(["mobile", "--audit-json", str(f)]) == 2
    f.write_text("non json", encoding="utf-8")
    assert cna.main(["mobile", "--audit-json", str(f)]) == 2


def test_registro_del_repository_valido():
    reg = cna.tomllib.loads(cna.REGISTRO.read_text(encoding="utf-8"))
    for e in reg.get("eccezione", []):  # registro vuoto ammesso (nessuna eccezione attiva)
        assert dt.date.fromisoformat(e["scadenza"]) - dt.date.fromisoformat(e["registrata"]) <= cna.DURATA_MASSIMA
        assert e["progetto"] == "mobile"  # l'hub web non ha eccezioni
