# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-03 ~14:20 (Roma), sessione cloud Claude Code (M03 avviata: DoR dei 22 W). Record di M03: `docs/m03/README.md`; di M02: `docs/m02/README.md`.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…20). Record di M01: `docs/m01/README.md`.

```yaml
work_key: M03-DoR             # DoR dei 22 W e piano di W-ARC-005 (docs/m03/)
milestone: M03
baseline_commit: 4632a77     # main dopo PR #51
branch: claude/project-thread-1chm0h
worktree: null
requirements: [HCM-15 §M03, REQ-ARC-005]
acceptance: []
implementation_state: NOT_STARTED
verification_state: NOT_RUN
changed_files: [docs/m03/README.md, docs/m03/01_DoR_M03.md, HANDOFF.md]
checks:
  executed: [G-M02 firmato; CA-ARC-004-01 PASS sull'emulatore del titolare (APK PR #50)]
  not_run: [prova su telefono Android fisico (il titolare non ne ha uno), staging (DEC-17)]
  failed: []
blocking_tbd: []
open_decisions: [D-M03-01 ambiente senza provider, D-M03-02 durata offline, D-M03-03 visita in corso alla scadenza, D-M03-04 attività non inviate dopo revoca/wipe]
deadlines: ["2026-12-20: scadono le 5 eccezioni npm audit dell'app (project/npm_audit_eccezioni.toml): aggiornare Expo tra il 4 e il 20 dicembre (promemoria il 14/12)"]
next_action: "Unire la PR del DoR M03; poi W-ARC-005 (piano in docs/m03/README.md) con backend-data in worktree e revisione di domain-architect."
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
