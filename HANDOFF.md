# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~20:10 (Roma), sessione cloud Claude Code (M02: ondate 1-4 chiuse, W-SEC-014 unito, W-SEC-013 in review; DEC-20: l'agente unisce tutte le PR con CI verde). Record di M02: `docs/m02/README.md`.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…19). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-SEC-013          # M02 ondata 5, issue #40; W-SEC-014 unito (PR #39)
milestone: M02
baseline_commit: 3443038     # main dopo PR #39
branch: claude/project-thread-9k4gdd
worktree: null
requirements: [REQ-SEC-013]
acceptance: [CA-SEC-013-01]
implementation_state: IN_REVIEW   # merge dell'agente con CI verde (DEC-20)
verification_state: NOT_RUN       # locale: 102 passed, compose PASS (passo 9: PITR, RPO 1 s, RTO 14 s)
changed_files: [backend/*, infrastructure/compose/*, scripts/ci/compose_smoke.sh, docs/m02/README.md, HANDOFF.md]
checks:
  executed: [backend 102 passed locale, compose_smoke PASS, ruff, mypy strict, harness 101 passed]
  not_run: [CI della PR]
  failed: []
blocking_tbd: []
open_decisions: []
next_action: "Dopo il merge di W-SEC-013: ondata 6 (W-ARC-003 hub, W-ARC-004 Android), poi report G-M02 da far firmare al titolare."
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
