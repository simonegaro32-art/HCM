# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-11 21:45 (Roma), thread M04 ondata 3 (Expo, cataloghi, logo e nome).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…70). Record di M01: `docs/m01/README.md`.

```yaml
work_key: W-CFG-005   # M04 ondata 3 (W-CFG-007 e W-CFG-005, aggiornamento Expo)
milestone: M04
baseline_commit: 0f99509        # main dopo PR #111
branch: claude/project-thread-tjcwf2
pr: "ondata 3: #110 (Expo 58.1.2, eccezioni npm audit tolte) unita, #111 (W-CFG-007 cataloghi, server e hub; retry firme npm in CI) unita, #112 (W-CFG-005 logo e nome, server, hub e app, con questo aggiornamento) aperta, da unire con ci-ok verde"
requirements: [REQ-CFG-005, REQ-CFG-007]
acceptance: [CA-CFG-005-01, CA-CFG-007-01]
implementation_state: IN_REVIEW     # W-CFG-007 IMPLEMENTED (PR #111); W-CFG-005 IN_REVIEW (PR #112)
verification_state: NOT_RUN         # CI verde su #110 e #111; #112 in attesa di CI; Android su emulatore NOT_RUN
changed_files: [HANDOFF.md, docs/m04/README.md]
last_verified_commit: 0f99509       # ci-ok verde sulla PR #111
checks:
  executed: ["CI ci-ok verde sulle PR #110 e #111", "suite backend locale 1667 PASS (W-CFG-005), 1580 PASS (W-CFG-007)", "Vitest hub 181 PASS", "Vitest app 218 PASS", "Playwright hub 8 PASS in locale", "revisioni DEC-26 di W-CFG-007 e W-CFG-005: OK con correzioni, chiuse"]
  not_run: [CI della PR #112, Android su emulatore e telefono fisico (TBD-23), contrasto WCAG con strumento, test con broker in locale, L13 col titolare (rimandata a fine M06), staging (DEC-17)]
  failed: []
blocking_tbd: []
open_decisions: []   # D10, D11 e chi scrive cataloghi/marchio chiuse con DEC-67; logo nel DB, lettura D/A/O e retry firme npm con DEC-68
residui_harness: ["graphify: installato dallo script dell'ambiente cloud Default (graphify 0.9.127). Nei thread di progetto cloud gli hook e le permission di .claude/settings.json NON vengono eseguiti: grafo da generare a mano con graphify update . e perimetro HK-02 solo come regola scritta più controlli CI", "npm audit signatures dell'app: il registro a volte serve attestazioni vecchie (EMISSINGSIGNATUREKEY) per pacchetti pubblicati di recente; la CI ripete fino a 3 volte solo per quell'errore (DEC-68)"]
deadlines: []   # eccezioni npm audit del 2026-12-20 chiuse con l'aggiornamento di Expo (PR #110)
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread M04 ondata 3, con subagent backend-data, frontend-mobile, domain-architect)
  run_ci: non misurati
  limite_raggiunto: no
  token: non misurati
next_action: "Unire la PR #112 con ci-ok verde (python3 scripts/hcm_merge_pr.py 112). Poi ondata 4 di M04 in un THREAD NUOVO: W-CFG-010 (onboarding guidato) con D12 da chiedere al titolare (minimi dell'onboarding, TBD-21), poi G-M04 con UA-12. L13 (prova guidata dell'hub sul Mac) rimandata a fine M06 con le demo. Residui piccoli: issue #102; RiquadroCredenziali del GP con role alertdialog senza trappola del focus; catalogo provvisorio dei motivi (API-TBD-01); conservazione di catalog_event e tenant_branding_event da definire; prova dell'app su emulatore per logo e nome."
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
