# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-17 15:00 (Roma), fine dell'ondata 3 di M05 (turni e import da Excel).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…79). Record di M05: `docs/m05/README.md`.

```yaml
work_key: M05-ondata-3   # W-STA-005 -> W-STA-003 (+ issue #102) -> W-CFG-008 -> W-STA-015, CHIUSA lato codice
milestone: M05
baseline_commit: 1f5a199        # main dopo PR #128
branch: claude/project-thread-j30oji
pr: "#127 (W-STA-005) e #128 (W-STA-003 + W-STA-015 + issue #102) unite con ci-ok verde; #129 (W-CFG-008 con questo HANDOFF) da unire con ci-ok verde"
requirements: [REQ-STA-005, REQ-STA-003, REQ-STA-015, REQ-CFG-008]
acceptance: [CA-STA-005-01, CA-STA-003-01, CA-STA-015-01, CA-CFG-008-01]
implementation_state: IMPLEMENTED   # i 4 W dell'ondata 3, server e hub
verification_state: NOT_RUN         # PASS in CI per W-STA-005, W-STA-003 e W-STA-015 (#127, #128); W-CFG-008 fino al ci-ok di #129
changed_files: [backend/src/hcm_backend/migrations/versions/0039_mapping_excel.py, backend/src/hcm_backend/turni_formati.py, backend/src/hcm_backend/turni_import.py, backend/src/hcm_backend/xlsx.py, backend/src/hcm_backend/main.py, backend/openapi.json, packages/api-types/schema.d.ts, frontend/src/pagine/Formati.tsx, frontend/src/turni/, frontend/src/App.tsx, frontend/test/unit/, backend/tests/, docs/DECISIONI.md, docs/m05/, HANDOFF.md]
last_verified_commit: 8dff71c       # ci-ok verde sulla PR #128
checks:
  executed: ["W-STA-003: revisione DEC-26 (5 maggiori e 6 minori corretti, 2 residui)", "W-CFG-008: revisione DEC-26 in due giri (2 bloccanti, 5 maggiori, 5 minori chiusi; seconda revisione OK con 5 minori, 3 corretti)", "locale W-CFG-008: test_migrazione_0039/0038, test_turni_formati_api/regole, test_turni_import_api PASS con PostgreSQL 16; harness 118, Vitest 287, tsc, build, Playwright 12 PASS; openapi invariato"]
  not_run: [ci-ok di #129, suite backend completa in locale (solo in CI), prova di concorrenza reale (due conferme, PATCH durante un'anteprima), Android]
  failed: []
blocking_tbd: []
open_decisions: ["Motivi provvisori (fermo veicoli, 'non attivo' operatori) e limiti provvisori dell'import (2 MB, 5.000 righe, 24 ore, 120 caratteri per cella) da confermare in blocco col titolare", "CA-VEH-006-01 e CA-VEH-008-01 parziali (assegnazioni in W-VEH-001/M06), da riportare nel report G-M05", "Pulizia periodica delle anteprime di import abbandonate (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano: perimetro come regola scritta più CI", "backend-checks: limite 25 minuti (DEC-71); con ondata 3 il job dura circa 20-25 minuti", "android-build: npm audit signatures può fallire 3 volte di fila con EMISSINGSIGNATUREKEY (DEC-68); un rilancio dei job falliti basta", "frontend-checks: due test Vitest con tempi stretti (sessioniDispositivi, operatori) a volte falliscono sotto carico in CI e passano al rilancio", "test locali: PostgreSQL usa e getta come utente postgres, avviato con -o \"-p 5433 -k /tmp -c listen_addresses=localhost\", HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; mai due pytest in parallelo (un run interrotto lascia database hcm_test_*: DROP DATABASE ... WITH (FORCE))", "test_tenant_ast: l'origine di transazione_async deve essere un nome semplice (es. sessione = sede.sessione)"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Sviluppare M05 ondata 3», 17/12; una pausa per limite d'uso, ripresa al ripristino)
  run_ci: non misurati
  limite_raggiunto: si (una volta, durante la PR #128)
  token: non misurati
next_action: "1) Se #129 non è unita: unirla con ci-ok verde (python3 scripts/hcm_merge_pr.py 129). 2) Ondata 4 di M05 in un THREAD NUOVO: W-STA-014 -> W-STA-016 -> W-STA-006 -> W-STA-011 (DoR docs/m05/01_DoR_M05.md, scelte D14+ con le consigliate per la delega del titolare del 17/12, registrate in DECISIONI). Leggere HANDOFF, DECISIONI, docs/m05/README.md e la DoR."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m05/README.md`); poi solo il record del pacchetto su cui lavori (`docs/m05/pacchetti/W-xxx.md`). I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
