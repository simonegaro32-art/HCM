# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-25 (Roma), fine dell'ondata 5 di M06 (modifica assistita delle visite).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…105). Record di M06: `docs/m06/README.md`; DoR e ondate: `docs/m06/01_DoR_M06.md` (piano dell'ondata 5 in §9).

```yaml
work_key: M06-ondata-5   # W-HUB-009 -> W-HUB-003 -> W-REQ-009 -> W-HUB-005 -> W-HUB-030, CHIUSA con la PR #151
milestone: M06
baseline_commit: c022e4e   # main dopo PR #150
branch: claude/project-thread-c1iis1
pr: "#151 (server, migrazione 0050, hub, record): vale come chiusura solo se unita"
requirements: [REQ-HUB-009, REQ-HUB-003, REQ-REQ-009, REQ-HUB-005, REQ-HUB-030]
acceptance: [CA-HUB-009-01, CA-HUB-003-01, CA-REQ-009-01, CA-HUB-005-01, CA-HUB-030-01]   # CA-REQ-009-01 e CA-HUB-005-01 parziali, vedi record
implementation_state: IMPLEMENTED
verification_state: PASS            # ci-ok verde della PR #151 (condizione per unirla)
changed_files: [backend/src/hcm_backend/modifiche.py, backend/src/hcm_backend/percorso.py, backend/src/hcm_backend/cambio_mezzo.py, backend/src/hcm_backend/conferma.py, backend/migrations/versions/0050_modifiche_assistite.py, backend/tests/, frontend/src/richieste/, frontend/src/conflitti/, docs/DECISIONI.md, docs/m06/]
last_verified_commit: null       # vedi ci-ok della PR #151
checks:
  executed: ["Server locale con PostgreSQL 16: modifiche, migrazione 0050 e regressioni di pianificazione, conflitti, riesame, veicoli verdi; ruff, mypy, OpenAPI --check, harness, baseline", "Revisioni DEC-26 di server e hub e code-reviewer sul diff: rilievi maggiori corretti con test", "Hub: Vitest, Playwright 20 PASS, tsc, build"]
  not_run: ["suite backend completa in locale (la esegue la CI)", "prove con broker e Docker in locale (CI)", "security-review, silent-failure-hunter, pr-test-analyzer e type-design-analyzer: non eseguiti, temi affidati a domain-architect e code-reviewer", "contrasto AA e audit WCAG delle schermate nuove (UX-TBD-12)", "hub contro il backend reale"]
  failed: []
blocking_tbd: []
open_decisions: ["Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 2 job (DEC-87); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurare con --junitxml quando una parte si avvicina ai 25 minuti: il 19/12 la parte 2 superava il limite)", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0050)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M06 ondata 5», 25/12; subagent domain-architect e code-reviewer)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Ondata 6 di M06 in un thread NUOVO: W-HUB-008 (cancellazione con motivo, completa anche CA-REQ-009-01), W-HUB-007, W-HUB-024, W-HUB-032. Partire da main dopo la PR #151 con hcm-plan e DoR M06 §4.2; scrivere le scelte come DEC-106 e seguenti. Leggere HANDOFF, DECISIONI (DEC-94…105), docs/m06/README.md e docs/m06/pacchetti/W-HUB-009.md."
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
