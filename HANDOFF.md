# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~12:45 (Roma), sessione cloud Claude Code (M02: ondate 1-2 chiuse, W-ARC-007 e W-ARC-001 uniti, W-ARC-012 in review). Record di M02: `docs/m02/README.md`.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…19). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-ARC-012          # M02 ondata 3, issue #28; W-ARC-001 unito (PR #27)
milestone: M02
baseline_commit: 51b7da6     # main dopo PR #27
branch: claude/project-thread-9k4gdd
worktree: null
requirements: [REQ-ARC-012]
acceptance: [CA-ARC-012-01]
implementation_state: IN_REVIEW   # 2 librerie e 2 immagini nuove: la unisce il titolare
verification_state: NOT_RUN       # locale: 52 passed, compose PASS con allarmi
changed_files: [backend/*, infrastructure/compose/*, infrastructure/observability/*, scripts/ci/compose_smoke.sh, project/dependencies.toml, project/tools-register.yaml, docs/m02/README.md, HANDOFF.md]
checks:
  executed: [backend 52 passed locale, compose_smoke PASS, promtool, ruff, mypy strict, contratto invariato, registro 51 voci]
  not_run: [CI della PR (Scorecard di structlog e prometheus-client)]
  failed: []
blocking_tbd: []
open_decisions: [portata W-ARC-012 (scheda posta; procedo con la consigliata)]
next_action: "Dopo il merge del titolare di W-ARC-012: ondata 4 (W-ARC-008, W-ARC-010, W-ARC-011, W-ARC-016)."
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
