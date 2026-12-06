"""Struttura del registro di sicurezza (W-SEC-009), senza database: nessun registro su log, ogni scrittura
attesa. Una chiamata non attesa a `registra` sarebbe un evento perso in silenzio (coroutine mai eseguita)."""

from __future__ import annotations

import ast
from pathlib import Path

from hcm_backend import audit

SRC = Path(audit.__file__).parent


def _sorgenti() -> list[Path]:
    return [p for p in sorted(SRC.rglob("*.py")) if "migrations" not in p.parts]


def test_nessun_registro_su_log_e_nessuna_stringa_di_log_dell_audit() -> None:
    for p in _sorgenti():
        testo = p.read_text()
        assert "RegistroAuditLog" not in testo, p.name
        assert "audit.sicurezza" not in testo, p.name


def test_ogni_chiamata_a_registra_e_attesa() -> None:
    trovate = 0
    for p in _sorgenti():
        albero = ast.parse(p.read_text())
        attesi = {
            id(n.value)
            for n in ast.walk(albero)
            if isinstance(n, ast.Await) and isinstance(n.value, ast.Call)
        }
        for n in ast.walk(albero):
            if (
                isinstance(n, ast.Call)
                and isinstance(n.func, ast.Attribute)
                and n.func.attr == "registra"
                and isinstance(n.func.value, ast.Attribute | ast.Name)
                and "registro" in ast.unparse(n.func.value)
            ):
                trovate += 1
                assert id(n) in attesi, f"{p.name}:{n.lineno}: registra() non attesa"
    assert trovate >= 10, "il controllo deve vedere le chiamate vere"
