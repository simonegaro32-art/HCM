# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-06 ~13:30 (Roma), sessione cloud Claude Code (M03 ondata 2: W-SEC-003 e W-SEC-004 unite; W-SEC-006 in PR; W-SEC-005 attende una scelta del titolare).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…36). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-SEC-006             # ondata 2 di M03
milestone: M03
baseline_commit: f13c8cb     # main dopo PR #65 (W-SEC-004)
branch: claude/w-sec-006-sessioni-altrui
worktree: .claude/worktrees/w-sec-006
requirements: [REQ-SEC-006]
acceptance: [CA-SEC-006-01]
implementation_state: IN_REVIEW
verification_state: NOT_RUN     # locale: 776 test backend, 118 harness, 17 RLS verdi; manca ci-ok; TV-SEC-006 al massimo parziale (parte 2 del CA richiede sync M04+ e visite M06)
last_verified_commit: 72d8092
changed_files: [backend/src/hcm_backend/*, backend/tests/*, backend/openapi.json, packages/api-types/schema.d.ts, docs/m03/README.md, HANDOFF.md]
checks:
  executed: ["W-SEC-003 (PR #63) e W-SEC-004 (PR #65) unite con ci-ok verde", "DEC-36 modello sessioni confermato dal titolare", "W-SEC-006: revisione indipendente (0 bloccanti, 2 importanti, 6 minori), correzioni in 72d8092, controlli locali verdi"]
  not_run: [ci-ok su W-SEC-006, seconda revisione indipendente delle correzioni, prove su browser e dispositivo reali, repliche in processi separati, staging (DEC-17)]
  failed: []
blocking_tbd: []   # TBD-09/22/11/25 provvisori restrittivi, non bloccanti
open_decisions: ["W-SEC-005: forma della richiesta di recupero accesso (codice azienda + email?), scheda 2026-12-06", "W-SEC-006: un deny su account.*.gestire toglie anche la chiusura delle sessioni? (scheda 2026-12-06; implementato: permessi separati sessioni.*.gestire)"]
deadlines: ["2026-12-20: scadono le eccezioni npm audit dell'app (cross-spawn): aggiornare Expo tra il 12 e il 20 dicembre"]
uso:
  modello: non registrato
  sessioni: 1 (thread M03)
  run_ci: non misurati
  limite_raggiunto: no   # ripresa il 2026-12-06 su segnale del titolare
  token: non misurati
next_action: "Unire la PR di W-SEC-006 con ci-ok verde dopo la seconda revisione; registrare in DEC la scelta del titolare sulle chiavi sessioni; poi W-SEC-005 secondo la scheda sul recupero accesso."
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
