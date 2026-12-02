# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~10:45 (Roma), sessione cloud Claude Code (M01 avviata, consegna 1 in PR #10).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md`. Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-ARC-020          # unico pacchetto di M01, issue #9
milestone: M01
baseline_commit: ab1489a     # main dopo H0 (PR #8)
branch: claude/project-thread-n53jq5
worktree: null
requirements: [REQ-ARC-020]
acceptance: [CA-ARC-020-01]
read_specs: [HCM-15 §4/§6/§7/§8/§10, HCM-12 §7, HCM-14 §15/§16, HCM-16 §16.13]
implementation_state: IN_PROGRESS   # consegna 1 IN_REVIEW (PR #10), consegne 2-5 NOT_STARTED
verification_state: NOT_RUN
changed_files: [docs/m01/*, HANDOFF.md]
checks:
  executed: [check_baseline OK, pytest tests/harness 81 passed]
  not_run: [tests/rls in locale (manca PostgreSQL, gira in CI), HT-13, HT-21]
  failed: []
blocking_tbd: []
open_decisions: []
next_action: "Unire PR #10 con ci-ok verde (hcm_merge_pr.py); poi consegna 2: DoR e contratti dei 15 W di M02."
```

## Piano M01 (approvato dal titolare il 2026-12-02)

| # | Consegna | Stato |
|---|---|---|
| 1 | Record, riesame baseline/TBD, metodo di stima, piano Git, registro rischi | IN_REVIEW (PR #10) |
| 2 | DoR e contratti dei 15 W di M02 | NOT_STARTED |
| 3 | Piano CI (L01, L12) e dati sintetici | NOT_STARTED |
| 4 | HT-13 e HT-21 con verbale | NOT_STARTED |
| 5 | Report G-M01 firmato dal titolare | NOT_STARTED |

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
