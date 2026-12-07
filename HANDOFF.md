# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-07 (Roma), sessione cloud Claude Code (M03: W-OFF-002 unita in PR #82, W-SEC-007 parte 1 in PR).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…45). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-SEC-007             # ondata 5 di M03, parte 1 (server)
milestone: M03
baseline_commit: 24d478c     # main dopo PR #82 (W-OFF-002)
branch: claude/project-thread-20xlia
pr: da aprire
requirements: [REQ-HUB-016]
acceptance: [CA-HUB-016-01]
implementation_state: IN_REVIEW
verification_state: NOT_RUN     # locale: 1002 test backend verdi (20 skipped, broker assente), harness 118, tipi frontend; manca ci-ok; E2E su browser NOT_RUN (DEC-16); parte 2 (hub) NOT_STARTED
changed_files: [backend/src/hcm_backend/{sedi,main,sessioni,errori}.py, migrations/versions/0016_contesto_sede.py, backend/tests/{test_sede_attiva,test_migrazione_0016}.py + adeguamenti della testa 0015->0016, backend/openapi.json, packages/api-types/schema.d.ts, docs/m03/README.md, HANDOFF.md]
checks:
  executed: ["W-OFF-002 unita (PR #82)", "W-SEC-007 parte 1: pytest 1103 passed, ruff, mypy, harness, revisione indipendente OK"]
  not_run: [ci-ok sulla PR di W-SEC-007 parte 1, prova reale di Keystore/biometria/root (TBD-23), staging (DEC-17)]
  failed: []
blocking_tbd: []   # TBD-11/12/13 non bloccanti; valori provvisori H1-H8 in docs/m03/README.md
open_decisions: ["W-HIS-001: valori provvisori H1-H8 (solo visite rettificabili, una rettifica per evento, chiave PER-027) da confermare", "W-SEC-005: valori provvisori (link 30 min, 3 invii/ora, TOTP richiesto nel recupero) in docs/m03/README.md", "W-SEC-006: un deny su account.*.gestire toglie anche la chiusura delle sessioni? (scheda 2026-12-06)", "W-SEC-009: valori provvisori D2-D8 in docs/m03/README.md da confermare prima del PASS", "W-HUB-016: scelte provvisorie U1-U7 in docs/m03/README.md (sede nel percorso + contesto di sessione, solo D/A, ultima sede non ricordata)"]
residui_harness: ["graphify: aggiungere uv tool install graphifyy==0.9.127 allo script di configurazione dell'ambiente cloud (impostazione del titolare); senza, gli hook graphify restano inattivi"]
deadlines: ["2026-12-20: scadono le eccezioni npm audit dell'app (cross-spawn): aggiornare Expo tra il 12 e il 20 dicembre"]
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M03, sostituto)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "Unire la PR di W-SEC-007 parte 1 con ci-ok verde; poi parte 2 (rotta wipe con sessioni limitate DEC-43, conferma, app con DEC-44 e DEC-45), poi W-SEC-012. Piano: docs/m03/README.md e DEC-43..45."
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
