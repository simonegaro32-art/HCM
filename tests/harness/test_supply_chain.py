"""Collaudo di scripts/check_supply_chain.py senza rete (risposte di PyPI e Scorecard simulate)."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location("check_supply_chain", ROOT / "scripts" / "check_supply_chain.py")
scs = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scs)

ENTRY = {"nome": "foo", "versione": "1.0", "repository": "github.com/org/foo"}


def fake(files, provenance, score):
    """provenance: dict filename -> repository firmatario (None = nessuna firma)."""

    def get_json(url):
        if url.startswith("https://pypi.org/pypi/"):
            return {"urls": [{"filename": f} for f in files]}
        if "/integrity/" in url:
            fname = url.split("/")[-2]
            repo = provenance.get(fname)
            if repo is None:
                raise scs.NotFound(url)
            return {"attestation_bundles": [{"publisher": {"kind": "GitHub", "repository": repo}}]}
        if "securityscorecards" in url:
            if score is None:
                raise scs.NotFound(url)
            return {"score": score}
        raise AssertionError(url)

    return get_json


@pytest.fixture
def net(monkeypatch):
    monkeypatch.setattr(scs, "SCORECARD_ATTESA_404", 0)

    def setup(files=("a.whl", "a.tar.gz"), provenance=None, score=7.0):
        monkeypatch.setattr(scs, "get_json", fake(files, provenance or {}, score))

    return setup


def test_signed_ok(net):
    net(provenance={"a.whl": "org/foo", "a.tar.gz": "Org/Foo"})
    assert scs.run({**ENTRY, "firmata": True}, 5.0)[0] == []


def test_signature_missing_on_signed_entry_fails(net):
    net(provenance={"a.whl": "org/foo"})
    errs, _ = scs.run({**ENTRY, "firmata": True}, 5.0)
    assert any("senza firma" in e for e in errs)


def test_signature_from_other_repository_fails(net):
    net(provenance={"a.whl": "attacker/foo"})
    errs, _ = scs.run(ENTRY, 5.0)
    assert any("repository diverso" in e for e in errs)


def test_unsigned_entry_ok_and_new_signature_reported(net):
    net(provenance={})
    assert scs.run(ENTRY, 5.0)[0] == []
    net(provenance={"a.whl": "org/foo", "a.tar.gz": "org/foo"})
    errs, notes = scs.run(ENTRY, 5.0)
    assert errs == [] and any("firmata = true" in n for n in notes)


def test_low_or_missing_scorecard_needs_exception(net):
    for score in (3.2, None):
        net(score=score)
        assert any("Scorecard" in e for e in scs.run(ENTRY, 5.0)[0])
        errs, notes = scs.run({**ENTRY, "eccezione_scorecard": "progetto piccolo e stabile"}, 5.0)
        assert errs == [] and any("eccezione" in n for n in notes)


def test_network_error_fails_closed(monkeypatch):
    def boom(url):
        raise OSError("rete assente")

    monkeypatch.setattr(scs, "get_json", boom)
    errs, _ = scs.run(ENTRY, 5.0)
    assert errs and "non eseguito" in errs[0]


def test_scorecard_404_intermittente_si_riprova(monkeypatch):
    """L'API di Scorecard a volte risponde 404 per un repository con punteggio: si riprova."""
    monkeypatch.setattr(scs, "SCORECARD_ATTESA_404", 0)
    chiamate = []

    def get_json(url):
        if "securityscorecards" in url:
            chiamate.append(url)
            if len(chiamate) < scs.SCORECARD_TENTATIVI_404:
                raise scs.NotFound(url)
            return {"score": 7.0}
        return fake(("a.whl",), {}, 7.0)(url)

    monkeypatch.setattr(scs, "get_json", get_json)
    errs, notes = scs.run(ENTRY, 5.0)
    assert errs == [] and any("Scorecard 7.0" in n for n in notes)
    assert len(chiamate) == scs.SCORECARD_TENTATIVI_404


def test_scorecard_sempre_assente_resta_errore(net):
    net(score=None)
    errs, _ = scs.run(ENTRY, 5.0)
    assert any("assente" in e for e in errs)
