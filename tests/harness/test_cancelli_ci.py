"""I cancelli della CI non si possono aggirare per sbaglio (CA-SEC-015-01, CA-ARC-014-01, CA-ARC-019-01).

Un job aggiunto e dimenticato fuori da `ci-ok` sarebbe rosso senza fermare niente: qui si controlla che ogni job di `ci.yml`
decida l'unione, che nessuno possa fallire in silenzio e che la release passi da tutta la CI. Gli esiti si provano eseguendo
davvero lo script di `ci-ok` e di `release-gate` con risultati finti."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

FLUSSI = Path(__file__).resolve().parents[2] / ".github" / "workflows"
CI = (FLUSSI / "ci.yml").read_text(encoding="utf-8")
RELEASE = (FLUSSI / "release.yml").read_text(encoding="utf-8")


def job(testo: str) -> dict[str, str]:
    """Nome e testo di ogni job (due spazi di rientro sotto `jobs:`)."""
    pezzi = re.split(r"^  ([A-Za-z_][\w-]*):[ \t]*(?:#.*)?\n", testo.split("\njobs:\n", 1)[1], flags=re.M)
    return dict(zip(pezzi[1::2], pezzi[2::2], strict=True))


def serve(corpo: str) -> set[str]:
    return set(re.search(r"^    needs: \[([^\]]+)\]", corpo, flags=re.M)[1].replace(" ", "").split(","))


def esegui(corpo: str, **ambiente: str) -> int:
    """Lo script del primo passo, tolto il rientro, con gli esiti scelti qui."""
    righe = corpo.split("        run: |\n", 1)[1].splitlines()
    script = "\n".join(r[10:] for r in righe[: next((i for i, r in enumerate(righe) if r[:10].strip()), len(righe))])
    return subprocess.run(["bash", "-e", "-c", script], env={"PATH": "/usr/bin:/bin", **ambiente}, capture_output=True).returncode


def test_ogni_job_decide_l_unione_e_nessuno_fallisce_in_silenzio():
    tutti = job(CI)
    assert len(tutti) > 5
    assert set(job("\njobs:\n  a:\n    x: 1\n  E2e_2: # nota\n    x: 1\n")) == {"a", "E2e_2"}  # nessun nome sfugge
    assert serve(tutti["ci-ok"]) == set(tutti) - {"ci-ok"}
    assert "if: always()" in tutti["ci-ok"]
    assert "continue-on-error" not in CI + RELEASE


@pytest.mark.parametrize("esito", ["failure", "cancelled", "skipped"])
def test_un_solo_controllo_non_verde_ferma_l_unione(esito):
    ci_ok = job(CI)["ci-ok"]
    assert esegui(ci_ok, RESULTS="success success success") == 0
    assert esegui(ci_ok, RESULTS=f"success {esito} success") != 0


def test_la_release_passa_da_tutta_la_ci_e_non_pubblica_nulla():
    tutti = job(RELEASE)
    assert "uses: ./.github/workflows/ci.yml" in tutti["ci"]
    assert serve(tutti["release-gate"]) == {"semver", "ci"}
    assert esegui(tutti["release-gate"], SEMVER="success", CI="success") == 0
    assert esegui(tutti["release-gate"], SEMVER="success", CI="failure") != 0
    assert "contents: write" not in RELEASE and "packages: write" not in RELEASE
