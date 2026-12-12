# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-12 11:30 (Roma), thread M04 ondata 4 (W-CFG-010 e gate G-M04).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…70). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-CFG-010   # M04 ondata 4 (onboarding guidato) e gate G-M04
milestone: M04
baseline_commit: 170a2f0        # main dopo PR #112
branch: claude/project-thread-ajycsg
pr: "ondata 4: #113 (W-CFG-010 onboarding, server e hub, DEC-69/70, report G-M04) aperta: si unisce con ci-ok verde DOPO l'ok del titolare su DEC-70 (proposta)"
requirements: [REQ-CFG-010]
acceptance: [CA-CFG-010-01]
implementation_state: IN_REVIEW     # W-CFG-010 IN_REVIEW (PR #113); gli altri 8 W di M04 IMPLEMENTED
verification_state: NOT_RUN         # CI della PR #113 in corso; G-M04 da firmare
changed_files: [backend/src/hcm_backend/onboarding.py, backend/src/hcm_backend/migrations/versions/0030_onboarding.py, backend/src/hcm_backend/main.py, frontend/src/pagine/Onboarding.tsx, frontend/src/App.tsx, docs/m04/G-M04_Report_Gate.md, docs/DECISIONI.md]
last_verified_commit: 170a2f0       # ci-ok verde sulla PR #112
checks:
  executed: ["pytest onboarding e migrazione 0030: 19 PASS in locale", "Vitest hub 194 PASS", "Playwright hub 9 PASS in locale", "ruff, mypy, tsc, build, harness 118 PASS", "revisione DEC-26 di W-CFG-010: OK con correzioni, applicate"]
  not_run: [CI della PR #113, suite backend completa in locale (fa fede la CI), L13/UA-12 col titolare (rimandata a fine M06), Android su emulatore per logo e nome, staging (DEC-17)]
  failed: []
blocking_tbd: []
open_decisions: [DEC-70 regole tecniche dell'onboarding (proposta, chiesta al titolare il 2026-12-12)]
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti: grafo da generare a mano con graphify update . e perimetro HK-02 solo come regola scritta più controlli CI", "npm audit signatures dell'app: retry x3 solo per EMISSINGSIGNATUREKEY (DEC-68)", "test locali: non lanciare due sessioni pytest in parallelo sullo stesso PostgreSQL (i ruoli sono del cluster)"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M04 ondata 4, con revisione domain-architect)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "Con l'ok del titolare su DEC-70 (segnarla APPROVATA) e ci-ok verde: python3 scripts/hcm_merge_pr.py 113. Poi chiedere la firma di G-M04 (docs/m04/G-M04_Report_Gate.md) con notifica. Dopo la firma: M05 (risorse) in un THREAD NUOVO, con DoR. Residui in §4 del report."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m04/README.md`); poi solo il record del pacchetto su cui lavori (`docs/m04/pacchetti/W-xxx.md`). I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
