# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-02 ~10:55 (Roma), sessione cloud Claude Code (M01: consegne 1-4 unite, report G-M01 in attesa di firma).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…19). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-ARC-020          # unico pacchetto di M01, issue #9
milestone: M01
baseline_commit: 3cce1db     # main dopo PR #13
branch: claude/project-thread-n53jq5
worktree: null
requirements: [REQ-ARC-020]
acceptance: [CA-ARC-020-01]
implementation_state: IMPLEMENTED   # consegne 1-5; gate in attesa di firma
verification_state: PASS            # CA-ARC-020-01 per il perimetro M01; HT-13 PASS, HT-21 PASS; GX-ARC-020 NOT_RUN (G-M02)
changed_files: [docs/m01/*, docs/DECISIONI.md, HANDOFF.md]
checks:
  executed: [check_baseline OK, pytest tests/harness 81 passed, CI verde su PR #10-#13, HT-13, HT-21]
  not_run: [GX-ARC-020 (al primo gate con codice)]
  failed: []
blocking_tbd: []
open_decisions: [firma G-M01 del titolare]
next_action: "Dopo la firma di G-M01: M02 ondata 1 (W-ARC-014 pipeline, W-ARC-002 scheletro backend) con hcm-plan, un pacchetto alla volta; prima rivalutare gli hook nei thread (DEC-12)."
```

## Stato M01

| # | Consegna | Stato |
|---|---|---|
| 1 | Record, riesame baseline/TBD, stima, piano Git, rischi | IMPLEMENTED (PR #10) |
| 2 | DoR e contratti dei 15 W di M02 | IMPLEMENTED (PR #11) |
| 3 | Piano CI e dati sintetici; DEC-15…19 | IMPLEMENTED (PR #12) |
| 4 | HT-13 e HT-21 | PASS (PR #13) |
| 5 | Report G-M01 | In attesa di firma del titolare |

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
