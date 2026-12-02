# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~11:40 (Roma), sessione cloud Claude Code (M02: ondata 1 chiusa, W-ARC-013 in review). Record di M02: `docs/m02/README.md`.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…19). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-ARC-013          # M02 ondata 2, issue #20; ondata 1 chiusa (W-ARC-014 PR #16-#17, W-ARC-002 PR #19)
milestone: M02
baseline_commit: f7388b1     # main dopo PR #19
branch: claude/project-thread-9k4gdd
worktree: null
requirements: [REQ-ARC-013]
acceptance: [CA-ARC-013-01]
implementation_state: IN_REVIEW   # tocca .github/: la unisce il titolare
verification_state: NOT_RUN       # locale: compose_smoke 5/5 PASS; CI e Trivy da vedere sulla PR
changed_files: [backend/Dockerfile, backend/.dockerignore, backend/requirements-build.*, backend/src/hcm_backend/worker.py, backend/tests/test_worker.py, infrastructure/compose/*, scripts/ci/compose_smoke.sh, .github/workflows/ci.yml, project/tools-register.yaml, docs/m02/README.md, HANDOFF.md]
checks:
  executed: [compose_smoke locale 5/5 PASS, backend pytest 22 passed 1 skipped, ruff, mypy strict, contratto invariato]
  not_run: [Trivy (solo CI), accesso DB del backend in pytest (W-ARC-017)]
  failed: []
blocking_tbd: []
open_decisions: []
next_action: "M02 IN PAUSA su richiesta del titolare fino al merge della PR #21 (W-ARC-013 + controllo librerie: httpx al posto di httpx2, scripts/check_supply_chain.py). Poi W-ARC-017 (Alembic, job PostgreSQL per il backend, meccanismi di integrità su tabelle tecniche)."
```

## Stato M01

| # | Consegna | Stato |
|---|---|---|
| 1 | Record, riesame baseline/TBD, stima, piano Git, rischi | IMPLEMENTED (PR #10) |
| 2 | DoR e contratti dei 15 W di M02 | IMPLEMENTED (PR #11) |
| 3 | Piano CI e dati sintetici; DEC-15…19 | IMPLEMENTED (PR #12) |
| 4 | HT-13 e HT-21 | PASS (PR #13) |
| 5 | Report G-M01 | PASS con residui, firmato dal titolare il 2026-12-02 (PR #14) |

## Stato BOOT (piano snellito in 6 passi)

| Passo | Contenuto | Stato |
|---|---|---|
| 1 | BOOT-01 integrità baseline | PASS (19/19, anche in CI) |
| 2 | Ambiente + CLI | Sostituito dalla scelta delle sessioni cloud Claude Code (2026-12-02) |
| 3 | Repo e CI | PASS: PR #1 verde in CI. Branch protection assente (residuo HT-15 accettato, DEC-08) |
| 4 | Configurazione minima | PASS; residuo hook nei thread accettato (DEC-12), pyright-lsp revocato (DEC-13) |
| 5 | Prova a secco difetto RLS | PASS: PR #2 rossa in CI e chiusa senza unire |
| 6 | Smoke test + firma H0 | Smoke test 5/6 PASS; HT-04 PASS dopo DEC-11; **H0 PASS**, firmato il 2026-12-02 |

## Come riprendere
1. Leggi questo file, `docs/DECISIONI.md`, `docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md` e `docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md`.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
