# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-19 (Roma), fine dell'ondata 3 di M06 (slot e conferma).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…99). Record di M06: `docs/m06/README.md`; DoR e ondate: `docs/m06/01_DoR_M06.md` (piano dell'ondata 3 in §7).

```yaml
work_key: M06-ondata-3   # W-HUB-006 -> W-HUB-028 -> W-HUB-027 -> W-LIF-002 -> W-HUB-011 -> W-VIS-003 -> W-LIF-001, CHIUSA con la PR3
milestone: M06
baseline_commit: 41a4934        # main dopo PR #145 (PR2 dell'ondata 3)
branch: claude/project-thread-t4i64y
pr: "#143 (PR0), #144 (PR1), #145 (PR2: conferma.py, pianificazione.py, caricamento.py, visite.py, rotte S/planning, S/visits, me/visits, coordinate della sede) UNITE; PR3 (hub ricerca slot e conferma, coordinate nella pagina Sedi, DEC-99, questo HANDOFF) da unire con ci-ok verde"
requirements: [REQ-HUB-006, REQ-HUB-028, REQ-HUB-027, REQ-LIF-002, REQ-HUB-011, REQ-VIS-003, REQ-LIF-001]
acceptance: [CA-HUB-006-01, CA-HUB-028-01, CA-HUB-027-01, CA-LIF-002-01, CA-HUB-011-01, CA-VIS-003-01, CA-LIF-001-01]   # VIS-003: alert all'ondata 4; LIF-001 «completare»: M08
implementation_state: IMPLEMENTED   # backend PR0-PR2 unite; hub PR3
verification_state: PASS            # ci-ok verde della PR #145 su a46ac8a; PR3 in attesa di ci-ok
changed_files: [backend/src/hcm_backend/conferma.py, backend/src/hcm_backend/pianificazione.py, backend/src/hcm_backend/caricamento.py, backend/src/hcm_backend/visite.py, backend/src/hcm_backend/sedi.py, backend/src/hcm_backend/main.py, backend/src/hcm_backend/richieste.py, backend/openapi.json, packages/api-types/schema.d.ts, backend/tests/, frontend/src/richieste/, frontend/src/sedi/, frontend/test/, docs/DECISIONI.md, docs/m06/]
last_verified_commit: a46ac8a       # ci-ok verde della PR #145
checks:
  executed: ["PR #144 unita con ci-ok verde (la seconda revisione DEC-26 delle sue correzioni e confluita nella revisione della PR2)", "PR2: revisione DEC-26 (0 bloccanti; 3 maggiori corretti: barriere reali nei test di concorrenza, me/visits nell'INT-16, «superata» uguale in lettura e conferma; minori corretti: codici di errore, mappa errori DB con 503, replica prima della finestra di verifica, UTC nell'impronta, test mancanti)", "PR2 locale con PostgreSQL 16: suite backend 2287 PASS, 20 SKIPPED (broker = NOT_RUN); ruff, mypy, OpenAPI --check; ci-ok verde PR #145", "PR3: code-reviewer (nessun alto; 1 medio corretto: pulsanti spenti durante l'invio e ricarica indipendente dal montaggio; 2 bassi corretti); Vitest 371 PASS 1 SKIPPED, Playwright 18 PASS, tsc, build"]
  not_run: ["23505 reale su visit_una_confermata_key (intercettato prima dal controllo sotto lock; provato solo simulato)", "contrasto AA e audit WCAG delle schermate nuove (UX-TBD-12)", "test di integrazione hub contro il backend reale", "ci-ok della PR3"]
  failed: ["PR2 locale: 2 test di test_parametri_api per la chiave coordinates null nella risposta della sede, corretti con exclude_unset"]
blocking_tbd: []
open_decisions: ["Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 2 job (DEC-87); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurare con --junitxml quando una parte si avvicina ai 25 minuti: il 19/12 la parte 2 superava il limite)", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0048)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; mai due pytest in parallelo; suite completa circa 26 minuti", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-5
  sessioni: 1 (thread «Riprendere M06 ondata 3 slot e conferma», 19/12; subagent backend-data x2, domain-architect, frontend-mobile x2, code-reviewer)
  run_ci: 2
  limite_raggiunto: no
  token: non misurati
next_action: "Unire la PR3 dell'ondata 3 con ci-ok verde se ancora aperta. Poi ondata 4 di M06 in un THREAD NUOVO: W-VIS-001, W-VIS-002, W-LIF-003, W-LIF-004, W-LIF-005 (conflitti e scadenze, D29-D30 con la consigliata della DoR §4.2; non_pianificabile salvato dal riesame, alert, fattibilita corrente, alert di VIS-003). Preparare prima il piano tecnico dell'ondata 4 nella DoR con domain-architect. Leggere HANDOFF, DECISIONI (DEC-94…99), docs/m06/README.md e la DoR §4.2 e §7."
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
