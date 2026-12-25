# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-26 (Roma), fine dell'ondata 5 di M07. **G-M06 NON è firmato**: il titolare prova la demo e poi decide; M07 è partita prima su sua richiesta.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…135). Record di M07: `docs/m07/README.md`; DoR e ondate: `docs/m07/01_DoR_M07.md`. Gate aperto di M06: `docs/m06/G-M06_Report_Gate.md` e guida `docs/m06/L13_Guida_Prova_Hub.md`.

```yaml
work_key: M07-ondata-5   # ricorrenze: operatore abituale, tolleranza, turni non ancora caricati
milestone: M07
baseline_commit: 487414b   # main dopo PR #157
branch: claude/project-thread-acam5c
pr: "PR dell'ondata 5 di M07 dal branch qui sopra (continuità nelle ricorrenze, turni mancanti, migrazione 0057, hub, documenti): vale come chiusura solo se unita"
requirements: [REQ-ECO-001, REQ-ECO-002, REQ-ECO-003, REQ-OPT-011, REQ-OPT-012]
acceptance: [CA-ECO-001-01, CA-ECO-002-01, CA-ECO-003-01, CA-OPT-011-01, CA-OPT-012-01]   # residui nel record W-OPT-011
implementation_state: IMPLEMENTED
verification_state: PASS            # ci-ok verde della PR (condizione per unirla); G-M06: L13 NOT_RUN, firma assente
changed_files: [backend/src/hcm_backend/, backend/tests/, frontend/src/, frontend/test/, scripts/ci/durate_test_backend.json, docs/DECISIONI.md, docs/m07/]
last_verified_commit: null       # vedi ci-ok della PR
checks:
  executed: ["Server: suite completa in locale prima delle correzioni di revisione (3 prove da adattare, adattate), poi di nuovo tutti i file che toccano pianificazione, motore, visite e riesame; la suite completa finale la esegue la CI", "Hub: 474 test unitari", "Confronto con l'enumerazione completa: 120 casi in CI e 1600 una volta sola", "Revisione DEC-26 e code-reviewer: rilievi corretti o dichiarati nel record", "ruff, mypy, tsc, harness, baseline"]
  not_run: ["L13 col titolare e demo su un Mac vero", "demo ricostruita dopo le migrazioni 0054, 0055, 0056 e 0057 (il compose lo prova la CI)", "contrasto AA e audit WCAG (UX-TBD-12)", "security-review, silent-failure-hunter, pr-test-analyzer e type-design-analyzer: temi affidati a domain-architect e code-reviewer"]
  failed: []
blocking_tbd: []
open_decisions: ["Avvisare la sede di destinazione quando arriva una richiesta trasferita (oggi la vede ricaricando l'elenco)", "Elenchi dei motivi provvisori di annullamento e trasferimento (DEC-106, DEC-108)", "Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 3 job (DEC-87, DEC-110); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurate il 25/12: 2790 s in tutto; le macchine della CI vanno da 0,75 a 1,15 volte questi tempi, quindi da DEC-110 le parti sono 3)", "Demo locale: scripts/demo.sh; prove hub-reale con scripts/ci/hub_reale.sh; nel container cloud le immagini Docker si costruiscono solo passando proxy e CA alla build, poi HCM_DEMO_SENZA_COSTRUIRE=1", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0057)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M07 ondata 5 ricorrenze», 26/12; subagent domain-architect e code-reviewer)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Due strade indipendenti. (1) Titolare: prova L13 (docs/m06/L13_Guida_Prova_Hub.md) e firma G-M06; i problemi trovati si correggono, poi esiti e firma si registrano con una PR. (2) Agente, in un thread NUOVO: ondata 6 di M07 (assenze e guasti: W-STA-004, W-STA-010, W-VEH-005, W-OPT-014, W-HUB-034, e il livello «riorganizzazione» delle urgenze, DEC-131 p.3) da hcm-plan e docs/m07/01_DoR_M07.md §2. Il fornitore vero dei tempi di viaggio (Google o altri, a consumo) lo decide il titolare (TBD-25); fino ad allora resta la matrice finta."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m07/README.md`); poi solo il record del pacchetto su cui lavori (`docs/m07/pacchetti/W-xxx.md`). I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
