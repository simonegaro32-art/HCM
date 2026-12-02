# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~10:25 (Roma), sessione cloud Claude Code (fase C: DEC-08…13 decise, PR #5 unita).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md`. Piano d'azione approvato il 2026-12-02: fasi A riordino (fatta), B residui H0 (fatta, PR #4), C decisioni e firma H0 (in corso), D M01.

```yaml
work_key: BOOT passo 6, fase C (DEC-08…10 registrate con PR #6, unita; DEC-14 merge delegato)
baseline_commit: 3b603f5        # commit iniziale su main
branch: claude/project-thread-bmrr7g   # PR delle decisioni DEC-08…10; partenza da main 1a06ff0 (PR #5 unita)
worktree: null
requirements: []                # bootstrap: nessun REQ applicativo
acceptance: []
read_specs: [HCM-16 §16.3/16.7.1/16.18]
implementation_state: IN_REVIEW
verification_state: PASS        # 81 test harness verdi; HT-04 PASS (PR #5)
changed_files: [AGENTS.md, CLAUDE.md, README.md, HANDOFF.md, docs/DECISIONI.md, project/tools-register.yaml, .claude/hooks/pre_tool_use.py, .claude/hooks/session_start.py, .claude/agents/backend-data.md, scripts/hcm_merge_pr.py, tests/harness/test_pre_tool_use.py, tests/harness/test_merge_pr.py]
last_verified_commit: b1d24d0   # HT-04 rieseguito su questo commit
checks:
  executed: [pytest tests/harness 66 passed, nuovi test falliscono senza la correzione (3), HT-04 con backend-data in worktree PASS, HT-12 revoca plugin PASS]
  not_run: [HT-13, HT-21]
  failed: []
blocking_tbd: []
open_decisions: []            # DEC-08…13 decise il 2026-12-02 (docs/DECISIONI.md)
next_action: "Il titolare unisce la PR di DEC-14 (tocca file di governance, quindi la unisce lui). Poi firma H0: una sessione prepara il verbale di firma in docs/boot/ dalla checklist di BOOT-10-11. Dopo la firma, fase D: M01."
```

## Stato BOOT (piano snellito in 6 passi)

| Passo | Contenuto | Stato |
|---|---|---|
| 1 | BOOT-01 integrità baseline | PASS (19/19, anche in CI) |
| 2 | Ambiente + CLI | Sostituito dalla scelta delle sessioni cloud Claude Code (2026-12-02) |
| 3 | Repo e CI | PASS: PR #1 verde in CI. Branch protection assente (residuo HT-15 accettato, DEC-08) |
| 4 | Configurazione minima | PASS; residuo hook nei thread accettato (DEC-12), pyright-lsp revocato (DEC-13) |
| 5 | Prova a secco difetto RLS | PASS: PR #2 rossa in CI e chiusa senza unire |
| 6 | Smoke test + firma H0 | Smoke test 5/6 PASS; HT-04 PASS dopo DEC-11; firma del titolare NOT_RUN |

## Come riprendere
1. Leggi questo file, `docs/DECISIONI.md`, `docs/boot/BOOT-04-05-09_Repo_CI_Configurazione.md` e `docs/boot/BOOT-10-11_Smoke_Test_e_Checklist_H0.md`.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
