# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-25 (Roma), fine dell'ondata 4 di M06 (conflitti, riesame, scadenze).
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…104). Record di M06: `docs/m06/README.md`; DoR e ondate: `docs/m06/01_DoR_M06.md` (piano dell'ondata 4 in §8).

```yaml
work_key: M06-ondata-4   # W-VIS-001 -> W-VIS-002 -> W-LIF-003 -> W-LIF-004 -> W-LIF-005, CHIUSA con la PR3
milestone: M06
baseline_commit: afbb16a        # main dopo PR #149
branch: claude/project-thread-d46dz5
pr: "#147 (piano), #148 (0049), #149 (conflitti, rimedi, verifica) UNITE; PR3 (riesame, scadenze, hub UI-VIS-11, questo HANDOFF) da unire con ci-ok verde"
requirements: [REQ-VIS-001, REQ-VIS-002, REQ-LIF-003, REQ-LIF-004, REQ-LIF-005]
acceptance: [CA-VIS-001-01, CA-VIS-002-01, CA-LIF-003-01, CA-LIF-004-01, CA-LIF-005-01]
implementation_state: IMPLEMENTED
verification_state: IN_REVIEW       # ci-ok verde della PR #149; PR3 in attesa di ci-ok
changed_files: [backend/src/hcm_backend/riesame_job.py, backend/src/hcm_backend/jobs.py, backend/src/hcm_backend/pianificazione.py, backend/src/hcm_backend/richieste.py, backend/src/hcm_backend/conflitti_operativi.py, backend/src/hcm_backend/rivalutazione.py, backend/tests/, frontend/src/conflitti/, frontend/src/pagine/Conflitti.tsx, frontend/src/richieste/, docs/DECISIONI.md, docs/m06/]
last_verified_commit: 4ca2fb0       # ci-ok verde della PR #149
checks:
  executed: ["PR #148 e #149 unite con ci-ok verde", "Revisioni DEC-26 di PR2 e PR3 (due letture della PR3): rilievi bloccanti e maggiori corretti con test", "PR3 locale con PostgreSQL 16: riesame, richieste, conflitti, architettura verdi; ruff, mypy src e tests, OpenAPI --check", "Hub: Vitest 389 PASS, Playwright 19 PASS, tsc, build"]
  not_run: ["suite backend completa della PR3 in locale (la esegue la CI)", "test_riesame_broker e prova del programmatore in compose in locale (servono broker e Docker: CI)", "contrasto AA e audit WCAG delle schermate nuove (UX-TBD-12)", "hub contro il backend reale"]
  failed: []
blocking_tbd: []
open_decisions: ["Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 2 job (DEC-87); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurare con --junitxml quando una parte si avvicina ai 25 minuti: il 19/12 la parte 2 superava il limite)", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0049)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Riprendere M06 ondata 4 conflitti», 25/12; subagent domain-architect)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Unire la PR3 dell'ondata 4 con ci-ok verde se ancora aperta. Poi ondata 5 di M06 in un THREAD NUOVO: W-HUB-009, W-HUB-003, W-REQ-009, W-HUB-005, W-HUB-030 (modifiche assistite delle visite, qui si applicano anche i rimedi dell'ondata 4). Preparare prima il piano tecnico nella DoR con domain-architect. Leggere HANDOFF, DECISIONI (DEC-94…104), docs/m06/README.md e la DoR §4.2 e §8."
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
