# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-25 (Roma), fine dell'ondata 3 di M07. **G-M06 NON è firmato**: il titolare prova la demo e poi decide; M07 è partita prima su sua richiesta.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…128). Record di M07: `docs/m07/README.md`; DoR e ondate: `docs/m07/01_DoR_M07.md`. Gate aperto di M06: `docs/m06/G-M06_Report_Gate.md` e guida `docs/m06/L13_Guida_Prova_Hub.md`.

```yaml
work_key: M07-ondata-3   # motore di ottimizzazione
milestone: M07
baseline_commit: 69ff3a4   # main dopo PR #155
branch: claude/project-thread-xc74lz
pr: "PR dell'ondata 3 di M07 dal branch qui sopra (motore, OR-Tools, migrazione 0055, testi dell'hub, documenti): vale come chiusura solo se unita"
requirements: [REQ-OPT-001, REQ-OPT-003, REQ-OPT-004, REQ-OPT-015, REQ-ARC-006, REQ-ARC-018]
acceptance: [CA-OPT-001-01, CA-OPT-003-01, CA-OPT-004-01, CA-OPT-015-01, CA-ARC-006-01, CA-ARC-018-01]   # residui nel record W-OPT-004
implementation_state: IMPLEMENTED
verification_state: PASS            # ci-ok verde della PR (condizione per unirla); G-M06: L13 NOT_RUN, firma assente
changed_files: [backend/src/hcm_backend/, backend/tests/, backend/requirements*, frontend/src/richieste/, frontend/test/unit/, packages/api-types/, project/, .claude/agents/optimization.md, CLAUDE.md, scripts/ci/durate_test_backend.json, docs/DECISIONI.md, docs/m07/]
last_verified_commit: null       # vedi ci-ok della PR
checks:
  executed: ["Server: regole pure, oracolo del motore contro tutte le combinazioni, migrazione 0055 e i file che toccano slot, conferma, modifica, annullamento, serie, conflitti, giri, riesame e trasferimenti; la suite completa la esegue la CI", "Hub: 462 test unitari, poi solo i due file modificati", "Benchmark del motore (record W-OPT-004)", "Revisione DEC-26 e code-reviewer: rilievi corretti o dichiarati nel record", "ruff, mypy, harness, baseline"]
  not_run: ["L13 col titolare e demo su un Mac vero", "demo ricostruita dopo le migrazioni 0054 e 0055 (il compose lo prova la CI)", "contrasto AA e audit WCAG (UX-TBD-12)", "security-review, silent-failure-hunter, pr-test-analyzer e type-design-analyzer: temi affidati a domain-architect e code-reviewer"]
  failed: []
blocking_tbd: []
open_decisions: ["Avvisare la sede di destinazione quando arriva una richiesta trasferita (oggi la vede ricaricando l'elenco)", "Elenchi dei motivi provvisori di annullamento e trasferimento (DEC-106, DEC-108)", "Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 3 job (DEC-87, DEC-110); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurate il 25/12: 2790 s in tutto; le macchine della CI vanno da 0,75 a 1,15 volte questi tempi, quindi da DEC-110 le parti sono 3)", "Demo locale: scripts/demo.sh; prove hub-reale con scripts/ci/hub_reale.sh; nel container cloud le immagini Docker si costruiscono solo passando proxy e CA alla build, poi HCM_DEMO_SENZA_COSTRUIRE=1", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0055)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M07 ondata 3 motore», 25/12; subagent domain-architect e code-reviewer)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Due strade indipendenti. (1) Titolare: prova L13 (docs/m06/L13_Guida_Prova_Hub.md) e firma G-M06; i problemi trovati si correggono, poi esiti e firma si registrano con una PR. (2) Agente, in un thread NUOVO: ondata 4 di M07 (urgenze sul territorio e ritardi ammessi: W-TER-001, W-TER-002, W-OPT-005 urgenze, W-OPT-006, W-URG-001, W-URG-002) da hcm-plan e docs/m07/01_DoR_M07.md §2. Il fornitore vero dei tempi di viaggio (Google o altri, a consumo) lo decide il titolare (TBD-25); fino ad allora resta la matrice finta."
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
