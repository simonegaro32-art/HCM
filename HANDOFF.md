# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-06 ~15:00 (Roma), sessione cloud Claude Code (M03: ondata 2 unita tranne W-SEC-005, che attende una scelta del titolare; ondata 3 avviata con W-SEC-009 in PR).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…37). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-SEC-009             # ondata 3 di M03 (avviata prima di W-SEC-005 su indicazione del coordinatore: nessuna dipendenza)
milestone: M03
baseline_commit: 7dbb9cb     # main dopo PR #67 (W-SEC-006)
branch: claude/w-sec-009-audit
worktree: .claude/worktrees/agent-a96dfb5a21095e79c
requirements: [REQ-SEC-009]
acceptance: [CA-SEC-009-01]
implementation_state: IN_REVIEW
verification_state: NOT_RUN     # locale: 853 test backend, 118 harness, 17 RLS verdi; manca ci-ok; TV-SEC-009 al massimo parziale (TBD-11/22, valori provvisori D2-D8)
last_verified_commit: 8fa5576
changed_files: [backend/src/hcm_backend/*, backend/src/hcm_backend/migrations/versions/0012_audit_sicurezza.py, backend/tests/*, backend/openapi.json, packages/api-types/schema.d.ts, docs/m03/README.md, HANDOFF.md]
checks:
  executed: ["DEC-37: graphify ammesso come skill esterna (PR #70, unita con ci-ok verde il 2026-12-06, sessione separata dal thread M03)", "W-SEC-004 (PR #65) e W-SEC-006 (PR #67) unite con ci-ok verde", "W-SEC-009: revisione indipendente (0 bloccanti, 4 importanti, 5 minori), correzioni in 8fa5576, controlli locali verdi"]
  not_run: [ci-ok su W-SEC-009, seconda revisione delle correzioni, prova del difetto (PR sintetica senza policy sull'audit), prove su browser e dispositivo reali, staging (DEC-17)]
  failed: []
blocking_tbd: []   # TBD-11/13/22 provvisori restrittivi, non bloccanti
open_decisions: ["W-SEC-005: forma della richiesta di recupero accesso (codice azienda + email?), scheda 2026-12-06", "W-SEC-006: un deny su account.*.gestire toglie anche la chiusura delle sessioni? (scheda 2026-12-06; implementato: permessi separati sessioni.*.gestire)", "W-SEC-009: valori provvisori D2-D8 in docs/m03/README.md da confermare prima del PASS"]
residui_harness: ["graphify: aggiungere uv tool install graphifyy==0.9.127 allo script di configurazione dell'ambiente cloud (impostazione del titolare); senza, gli hook graphify restano inattivi"]
deadlines: ["2026-12-20: scadono le eccezioni npm audit dell'app (cross-spawn): aggiornare Expo tra il 12 e il 20 dicembre"]
uso:
  modello: non registrato
  sessioni: 1 (thread M03)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "Unire la PR di W-SEC-009 con ci-ok verde dopo seconda revisione e prova del difetto; poi W-LIF-008, W-HIS-001; W-SEC-005 appena il titolare sceglie."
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
