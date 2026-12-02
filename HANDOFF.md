# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~12:10 (Roma), sessione cloud Claude Code (M02: ondate 1-2 chiuse, W-ARC-007 in review). Record di M02: `docs/m02/README.md`.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…19). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-ARC-007          # M02 ondata 3, issue #24; ondate 1-2 chiuse (PR #16-#23)
milestone: M02
baseline_commit: f64d833     # main dopo PR #23
branch: claude/project-thread-9k4gdd
worktree: null
requirements: [REQ-ARC-007]
acceptance: [CA-ARC-007-01]
implementation_state: IN_REVIEW   # 13 nuove librerie e ci.yml: la unisce il titolare
verification_state: NOT_RUN       # locale: 36 passed con RabbitMQ e PostgreSQL, compose 5/5
changed_files: [backend/*, infrastructure/compose/*, scripts/ci/compose_smoke.sh, .github/workflows/ci.yml, project/dependencies.toml, project/tools-register.yaml, docs/m02/README.md, HANDOFF.md]
checks:
  executed: [backend 36 passed locale, compose_smoke 5/5, ruff, mypy strict, contratto invariato, registro 49 voci]
  not_run: [CI della PR (Scorecard delle 13 librerie: possibili eccezioni da registrare)]
  failed: []
blocking_tbd: []
open_decisions: []
next_action: "Dopo il merge del titolare di W-ARC-007: W-ARC-001 (lavoro pesante non blocca le API, worker scalabili), poi W-ARC-012 (osservabilità)."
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
