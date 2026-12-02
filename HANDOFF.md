# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~21:00 (Roma), sessione cloud Claude Code (M02: ondate 1-5 chiuse, W-ARC-003 unito, W-ARC-004 in corso; DEC-20: l'agente unisce tutte le PR con CI verde). Record di M02: `docs/m02/README.md`.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…20). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-ARC-004          # M02 ondata 6, issue #44; W-ARC-003 unito (PR #43)
milestone: M02
baseline_commit: 4fc1fc2     # main dopo PR #43
branch: claude/project-thread-9k4gdd
worktree: null
requirements: [REQ-ARC-004]
acceptance: [CA-ARC-004-01]
implementation_state: IN_PROGRESS
verification_state: NOT_RUN       # locale: 18 test vitest, tsc strict, prebuild OK; APK solo in CI (niente SDK Android qui)
changed_files: [mobile/*, scripts/ci/android_build.sh, scripts/check_dependency_registry.py, tests/harness/test_dependency_registry.py, .github/workflows/ci.yml, project/dependencies.toml, docs/m02/README.md, HANDOFF.md]
checks:
  executed: [tsc strict, vitest 18 passed, expo prebuild dal modello fissato, licenze npm 0 difformità, registro 87 voci, harness 105 passed, baseline OK]
  not_run: [npm audit signatures (proxy locale), Scorecard npm, build APK (CI), prova sul telefono del titolare]
  failed: [npm audit: 7 avvisi negli strumenti di build di Expo (1 critico cross-spawn) in attesa della scelta del titolare]
blocking_tbd: []
open_decisions: [vulnerabilità degli strumenti di build Expo (scheda al titolare: eccezioni con scadenza raccomandate)]
next_action: "Applicare la scelta del titolare su npm audit dell'app, CI verde, merge; poi il titolare prova l'APK sul telefono; poi report G-M02."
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
