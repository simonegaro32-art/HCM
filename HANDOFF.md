# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~10:30 (Roma), sessione cloud Claude Code (fase C: DEC-11…13 applicate).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md`. Piano d'azione approvato il 2026-12-02: fasi A riordino (fatta), B residui H0 (fatta, PR #4), C decisioni e firma H0 (in corso), D M01.

```yaml
work_key: BOOT passo 6, fase C (DEC-11 correzione HK-02, DEC-12, DEC-13 revoca pyright-lsp, riesecuzione HT-04)
baseline_commit: 3b603f5        # commit iniziale su main
branch: claude/project-thread-bmrr7g   # PR della fase C; partenza da main 276b485 (PR #4 unita)
worktree: null
requirements: []                # bootstrap: nessun REQ applicativo
acceptance: []
read_specs: [HCM-16 §16.3/16.7.1/16.18]
implementation_state: IN_REVIEW
verification_state: PASS        # 66 test harness verdi; HT-04 PASS; CI della PR da confermare
changed_files: [.claude/hooks/pre_tool_use.py, .claude/settings.json, .gitignore, CLAUDE.md, project/tools-register.yaml, scripts/git-hooks/pre-commit, tests/harness/test_pre_tool_use.py, HANDOFF.md, docs/DECISIONI.md, docs/boot/README.md, docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md]
last_verified_commit: b1d24d0   # HT-04 rieseguito su questo commit
checks:
  executed: [pytest tests/harness 66 passed, nuovi test falliscono senza la correzione (3), HT-04 con backend-data in worktree PASS, HT-12 revoca plugin PASS]
  not_run: [HT-13, HT-21]
  failed: []
blocking_tbd: []
open_decisions:               # dettaglio in docs/DECISIONI.md
  - DEC-08 HT-15 senza branch protection (piano Free): accettare il residuo o valutare GitHub Pro
  - DEC-09 Condizioni del servizio AI, privacy dell'account e tetto di spesa (smoke test circa 2,34 USD)
  - DEC-10 Ruoli umani (HTBD-09): titolare revisore, sicurezza e rilascio
next_action: "Il titolare unisce la PR della fase C (solo con ci-ok verde), poi decide DEC-08…10 e firma H0 (docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md)."
```

## Stato BOOT (piano snellito in 6 passi)

| Passo | Contenuto | Stato |
|---|---|---|
| 1 | BOOT-01 integrità baseline | PASS (19/19, anche in CI) |
| 2 | Ambiente + CLI | Sostituito dalla scelta delle sessioni cloud Claude Code (2026-12-02) |
| 3 | Repo e CI | PASS: PR #1 verde in CI. Branch protection assente (residuo HT-15) |
| 4 | Configurazione minima | PASS; residuo hook nei thread accettato (DEC-12), pyright-lsp revocato (DEC-13) |
| 5 | Prova a secco difetto RLS | PASS: PR #2 rossa in CI e chiusa senza unire |
| 6 | Smoke test + firma H0 | Smoke test 5/6 PASS; HT-04 PASS dopo DEC-11; firma del titolare NOT_RUN |

## Come riprendere
1. Leggi questo file, `docs/DECISIONI.md`, `docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md` e `docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md`.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Il merge è del titolare.
