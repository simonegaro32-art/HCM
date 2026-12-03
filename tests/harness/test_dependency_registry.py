"""Collaudo di scripts/check_dependency_registry.py (W-ARC-014, DEC-16)."""
from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "check_dependency_registry.py"
spec = importlib.util.spec_from_file_location("check_dependency_registry", SCRIPT)
cdr = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cdr)

ENTRY = {"nome": "Foo_Bar", "versione": "1.2.3", "repository": "github.com/org/foo", "licenza": "MIT", "ambito": "runtime",
         "funzione": "prova", "alternative": "nessuna", "approvazione": "test"}


def registry(*entries, licenses=("MIT",)):
    return {"licenze_ammesse": list(licenses), "lockfile": ["backend/requirements*.lock"],
            "pacchetto": list(entries)}


def lock(tmp_path, text):
    (tmp_path / "backend").mkdir(exist_ok=True)
    (tmp_path / "backend" / "requirements.lock").write_text(text, encoding="utf-8")


def test_repository_registry_is_consistent():
    res = subprocess.run([sys.executable, str(SCRIPT)], capture_output=True, text=True, timeout=30)
    assert res.returncode == 0, res.stdout + res.stderr


def test_registered_pin_with_hashes_ok(tmp_path):
    lock(tmp_path, "foo-bar==1.2.3 \\\n    --hash=sha256:abc\n# commento\n")
    assert cdr.check(tmp_path, registry(ENTRY)) == []


def test_unregistered_package_fails(tmp_path):
    lock(tmp_path, "foo-bar==1.2.3\nbaz==0.1\n")
    errs = cdr.check(tmp_path, registry(ENTRY))
    assert len(errs) == 1 and "baz==0.1 non registrato" in errs[0]


def test_version_mismatch_fails(tmp_path):
    lock(tmp_path, "foo.bar[extra]==1.2.4 ; python_version >= '3.12'\n")
    errs = cdr.check(tmp_path, registry(ENTRY))
    assert len(errs) == 1 and "registro dice 1.2.3" in errs[0]


def test_license_not_allowed_fails(tmp_path):
    errs = cdr.check(tmp_path, registry({**ENTRY, "licenza": "GPL-3.0-only"}))
    assert any("non ammessa" in e for e in errs)


def test_incomplete_or_duplicate_entry_fails(tmp_path):
    errs = cdr.check(tmp_path, registry({**ENTRY, "alternative": ""}))
    assert any("senza alternative" in e for e in errs)
    errs = cdr.check(tmp_path, registry(ENTRY, {**ENTRY, "nome": "foo-bar"}))
    assert any("due volte" in e for e in errs)
    errs = cdr.check(tmp_path, registry({**ENTRY, "ambito": "prod"}))
    assert any("ambito" in e for e in errs)


def test_no_lockfile_is_ok(tmp_path):
    assert cdr.check(tmp_path, registry(ENTRY)) == []


def test_installed_check_reports_version_mismatch():
    reg = registry({**ENTRY, "nome": "pytest", "versione": "0.0.1", "licenza": "MIT"})
    errs = cdr.check_installed(reg)
    assert any("installato pytest" in e for e in errs)


def test_spdx_expressions(tmp_path):
    ok = registry({**ENTRY, "licenza": "(MIT OR Apache-2.0)"}, licenses=("MIT", "Apache-2.0"))
    assert cdr.check(tmp_path, ok) == []
    bad = registry({**ENTRY, "licenza": "MIT AND GPL-3.0-only"}, licenses=("MIT",))
    assert any("GPL-3.0-only" in e for e in cdr.check(tmp_path, bad))


NPM = {**ENTRY, "nome": "react", "versione": "19.3.1", "ecosistema": "npm"}


def npm_registry(*entries):
    return {**registry(*entries), "package_json": ["*/package.json"]}


def package_json(tmp_path, cartella, deps):
    (tmp_path / cartella).mkdir(exist_ok=True)
    (tmp_path / cartella / "package.json").write_text(
        '{"dependencies": {%s}}' % ", ".join(f'"{n}": "{v}"' for n, v in deps.items()), encoding="utf-8")


def test_npm_same_package_two_versions_in_two_projects(tmp_path):
    package_json(tmp_path, "frontend", {"react": "19.3.1"})
    package_json(tmp_path, "mobile", {"react": "19.3.0"})
    assert cdr.check(tmp_path, npm_registry(NPM, {**NPM, "versione": "19.3.0"})) == []


def test_npm_unregistered_version_fails(tmp_path):
    package_json(tmp_path, "mobile", {"react": "19.3.0"})
    errs = cdr.check(tmp_path, npm_registry(NPM))
    assert len(errs) == 1 and "registro dice 19.3.1" in errs[0]


def test_npm_unregistered_or_inexact_fails(tmp_path):
    package_json(tmp_path, "mobile", {"expo": "58.0.25", "react": "^19.3.1"})
    errs = cdr.check(tmp_path, npm_registry(NPM))
    assert any("expo@58.0.25 non registrato" in e for e in errs)
    assert any("non è una versione esatta" in e for e in errs)


def test_npm_duplicate_name_and_version_fails(tmp_path):
    errs = cdr.check(tmp_path, npm_registry(NPM, dict(NPM)))
    assert any("due volte" in e for e in errs)
