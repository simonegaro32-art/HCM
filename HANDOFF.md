# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-03 ~17:35 (Roma), sessione cloud Claude Code (M03: ondata 1 chiusa: W-ARC-005, W-SEC-002, W-SEC-001, W-LIF-007 unite; DEC-27…33). Record di M03: `docs/m03/README.md`; di M02: `docs/m02/README.md`.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…33). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-SEC-003             # ondata 2 di M03; ondata 1 chiusa
milestone: M03
baseline_commit: 7187fa8     # main dopo PR #61
branch: null                 # ogni W su un branch dedicato claude/w-...
worktree: null
requirements: [REQ-SEC-003]
acceptance: []
implementation_state: NOT_STARTED
verification_state: NOT_RUN
last_verified_commit: 7187fa8   # ci-ok verde su PR #61
changed_files: [HANDOFF.md]
checks:
  executed: ["W-ARC-005 PR #54, W-SEC-002 PR #58, W-SEC-001 PR #60, W-LIF-007 PR #61: ci-ok verde e revisione indipendente domain-architect (W-LIF-007 solo prove)", "prova a secco difetto RLS M03: PR #55 rossa, chiusa senza unire"]
  not_run: [prova su telefono Android fisico (il titolare non ne ha uno), staging (DEC-17), revoca WebSocket fra repliche (W-SEC-004)]
  failed: []
blocking_tbd: []   # TBD-22 aperto: valori provvisori restrittivi, verifiche al massimo PASS parziale
open_decisions: ["deny di sede che resta quando la sede viene tolta al bersaglio (chiesta al titolare il 2026-12-03, consigliata: resta; implementato così) → DEC-34"]
deadlines: ["2026-12-20: scadono le 5 eccezioni npm audit dell'app (project/npm_audit_eccezioni.toml): aggiornare Expo tra il 4 e il 20 dicembre (promemoria il 14/12)"]
uso:
  modello: non registrato
  sessioni: 1 (thread M03)
  run_ci: non misurati
  limite_raggiunto: si   # una volta, limite delle 5 ore, ripreso dopo il reset
  token: non misurati
next_action: "Ondata 2: W-SEC-003 (login e password), poi W-SEC-004, W-SEC-006, W-SEC-005: hcm-plan, backend-data in worktree, revisione domain-architect, PR, ci-ok verde, merge. Residui per W in docs/m03/README.md."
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
