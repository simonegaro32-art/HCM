# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-03 ~01:15 (Roma), sessione cloud Claude Code (M02: 15/15 W unite; report G-M02 pronto, da firmare dal titolare). Record di M02: `docs/m02/README.md`.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…20). Record di M01: `docs/m01/README.md`.

```yaml
work_key: G-M02              # report di gate M02; W-ARC-004 unito (PR #45)
milestone: M02
baseline_commit: 80d94df     # main dopo PR #45
branch: claude/project-thread-9k4gdd
worktree: null
requirements: [tutti i REQ di M02, HCM-15 §M02]
acceptance: [criteri G-M02 HCM-15 r.115, GX-ARC-020]
implementation_state: IMPLEMENTED   # 15/15 pacchetti W uniti con ci-ok verde
verification_state: IN_REVIEW       # report docs/m02/G-M02_Report_Gate.md: PASS con residui proposto, firma del titolare
changed_files: [docs/m02/G-M02_Report_Gate.md, docs/m02/Installare_APK_Android.md, docs/m02/README.md, HANDOFF.md]
checks:
  executed: [CI PR #45 tutta verde (android-build con APK), GX-ARC-020 (release rossa bloccata; merge PR #45 rifiutato con CI rossa)]
  not_run: [prova APK sul telefono del titolare, staging (DEC-17)]
  failed: []
blocking_tbd: []
open_decisions: [firma G-M02 (titolare)]
deadlines: ["2026-12-20: scadono le 5 eccezioni npm audit dell'app (project/npm_audit_eccezioni.toml): aggiornare Expo tra il 4 e il 20 dicembre"]
next_action: "Il titolare prova l'APK (docs/m02/Installare_APK_Android.md) e firma G-M02; poi M03 (sicurezza e multitenancy): DoR e piano del primo W."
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
