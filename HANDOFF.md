# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-18 (Roma), fine dell'ondata 2 di M06 (richieste e occorrenze).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…98). Record di M06: `docs/m06/README.md`; DoR e ondate: `docs/m06/01_DoR_M06.md`.

```yaml
work_key: M06-ondata-2   # W-REQ-006 -> W-REQ-003 -> W-REQ-008 -> W-REQ-004 -> W-REQ-002 -> W-HUB-033 -> W-HUB-025 -> W-HUB-026, CHIUSA
milestone: M06
baseline_commit: d0e80c4        # main dopo PR #140 (ondata 2)
branch: claude/project-thread-avxzym
pr: "#140 (ondata 2) unita; PR di questo HANDOFF da unire con ci-ok verde"
requirements: [REQ-REQ-006, REQ-REQ-003, REQ-REQ-008, REQ-REQ-004, REQ-REQ-002, REQ-HUB-033, REQ-HUB-025, REQ-HUB-026]
acceptance: [CA-REQ-006-01, CA-REQ-003-01, CA-REQ-008-01, CA-REQ-004-01, CA-REQ-002-01, CA-HUB-033-01, CA-HUB-025-01, CA-HUB-026-01]   # 006, 002, 008, 004 e 026 parziali fino all'ondata 3 (slot, conferma, fattibilità, verifica col paziente)
implementation_state: IMPLEMENTED   # 0046 richieste e occorrenze, ricorrenze.py (regole pure), richieste.py e 6 rotte S/requests, pagina Richieste dell'hub
verification_state: PASS            # ci-ok verde della PR #140 su 1f8df35
changed_files: [backend/src/hcm_backend/migrations/versions/0046_richieste.py, backend/src/hcm_backend/ricorrenze.py, backend/src/hcm_backend/richieste.py, backend/src/hcm_backend/main.py, backend/src/hcm_backend/storico.py, backend/src/hcm_backend/errori.py, backend/openapi.json, backend/tests/, frontend/src/richieste/, frontend/src/pagine/Richieste.tsx, frontend/src/App.tsx, frontend/test/, packages/api-types/schema.d.ts, docs/m06/, docs/DECISIONI.md]
last_verified_commit: 1f8df35
checks:
  executed: ["server: revisione DEC-26 (0 bloccanti; 2 maggiori corretti: tetto complessivo di occorrenze e posti per richiesta con inserimenti in blocco, replica idempotente formalizzata in DEC-93; 6 minori corretti: trigger di bozza su extra e ricorrenze, FOR SHARE, duplicati troncati, storico richieste solo con PER-022, test negativi, noqa per riga)", "hub: code-reviewer (nessun alto; 2 medi corretti: qualifica ripetuta, impronta con extra ordinati; 4 bassi corretti)", "locale con PostgreSQL 16: suite backend 2110 PASS, 20 SKIPPED (broker assente = NOT_RUN); Vitest 348, Playwright 15, tsc e build", "ci-ok verde della PR #140"]
  not_run: ["gitleaks locale (solo in CI)", "contrasto AA e prova da tastiera completa della pagina Richieste", "ramo ON CONFLICT della generazione sotto concorrenza reale (i PATCH concorrenti sono serializzati da FOR UPDATE)", "test di integrazione hub contro il backend reale"]
  failed: ["PR #140 su b7bcc9d: frontend-checks rosso perché lo schema OpenAPI ElencoRichieste (trasferimenti M05) era stato prefissato per collisione con un modello nuovo: rinominato ElencoRichiesteServizio", "android-build: EMISSINGSIGNATUREKEY (DEC-68) su 1f8df35, verde al rilancio", "suite locale: una volta deadlock in test_occupazioni::test_sc_03_11 (M05, preesistente): issue #141"]
blocking_tbd: []
open_decisions: ["Dotazione di catalogo legata a una qualifica con più posti: oggi sul primo posto (DEC-93 p.5, provvisoria) da confermare prima della pianificazione dell'ondata 3", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (precedente dell'ondata 1): da decidere", "Date nel passato non rifiutate dal server per richieste e ricorrenze (nessuna fonte lo chiede)", "Valori provvisori nuovi: 20 righe per richiesta, 10 posti per extra, 400 occorrenze e 2000 posti per richiesta, 100 posti per occorrenza, durata 86400 s, 50 duplicati, pagina 100", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica (dall'ondata 1)", "Residui M05 ancora validi: valori provvisori da confermare in blocco, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso", "backend-checks diviso in 2 job (DEC-87), circa 9-12 minuti ciascuno; ripartizione per file in scripts/ci/ripartisci_test_backend.py", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "compose-integration: l'avvio dei container puo fallire (exit 255) per cause esterne; un rilancio basta", "Versione di testa delle migrazioni: una sola costante in backend/tests/versione_testa.py (ora 0046)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12; mai due pytest in parallelo; suite completa circa 23 minuti", "Playwright locale: npm run build prima, poi HCM_CHROMIUM=/opt/pw-browsers/chromium npx playwright test --trace off", "TV-CFG-006 (test_prodotto_unico): nessun nome con plan, piano, module, feature, latitude, longitude", "Schemi OpenAPI: un modello Pydantic con lo stesso nome di uno esistente viene prefissato da FastAPI e rompe i tipi dell'hub: usare nomi unici", "schema.d.ts senza node_modules: openapi-typescript 7.13.0 installato in una cartella temporanea fuori dal repo"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Sviluppare M06 ondata 2 richieste», 18/12; subagent domain-architect x2, backend-data x2, frontend-mobile, code-reviewer)
  run_ci: 4
  limite_raggiunto: no
  token: non misurati
next_action: "Ondata 3 di M06 in un THREAD NUOVO: W-HUB-006 -> W-HUB-028 -> W-HUB-027 -> W-LIF-002 -> W-HUB-011 -> W-VIS-003 -> W-LIF-001 (slot e conferma atomica, D26-D28 e D34 con la consigliata della DoR §4.2; issue #141 deadlock delle occupazioni da chiudere con la conferma atomica). Leggere HANDOFF, DECISIONI (DEC-87…93), docs/m06/README.md, DoR §3-§6 e il record docs/m06/pacchetti/W-REQ-003.md."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m06/README.md`); poi solo il record del pacchetto su cui lavori (`docs/m06/pacchetti/W-xxx.md`). I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
