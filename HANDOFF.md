# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-26 (Roma), fine dell'ondata 6 di M07. **G-M06 NON è firmato**: il titolare prova la demo e poi decide; M07 è partita prima su sua richiesta.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…140). Record di M07: `docs/m07/README.md`; DoR e ondate: `docs/m07/01_DoR_M07.md`. Gate aperto di M06: `docs/m06/G-M06_Report_Gate.md` e guida `docs/m06/L13_Guida_Prova_Hub.md`.

```yaml
work_key: M07-ondata-6   # assenze, guasti, scenari su piu visite, ritardi, controlli programmati
milestone: M07
baseline_commit: a4834d9   # main dopo PR #158
branch: claude/project-thread-5zomqx
pr: "PR dell'ondata 6 di M07 dal branch qui sopra (migrazione 0058, server, hub, documenti): vale come chiusura solo se unita"
requirements: [REQ-STA-004, REQ-STA-010, REQ-VEH-005, REQ-OPT-014, REQ-HUB-034, REQ-HUB-005, REQ-TER-002]
acceptance: [CA-STA-004-01, CA-STA-010-01, CA-VEH-005-01, CA-OPT-014-01, CA-HUB-034-01, CA-HUB-005-01, CA-TER-002-01]   # residui nel record W-STA-004
implementation_state: IMPLEMENTED
verification_state: PASS            # ci-ok verde della PR (condizione per unirla); G-M06: L13 NOT_RUN, firma assente
changed_files: [backend/src/hcm_backend/, backend/tests/, frontend/src/, frontend/test/, packages/api-types/, scripts/ci/durate_test_backend.json, docs/DECISIONI.md, docs/m07/]
last_verified_commit: null       # vedi ci-ok della PR
checks:
  executed: ["Server: suite completa in locale prima delle revisioni (6 prove da adeguare, adeguate) e di nuovo durante le correzioni; la suite completa finale la esegue la CI", "Hub: 496 test unitari e 24 prove nel browser", "Revisione DEC-26 e code-reviewer: rilievi corretti o dichiarati nel record", "ruff, mypy, tsc, harness, baseline"]
  not_run: ["L13 col titolare e demo su un Mac vero", "demo ricostruita dopo le migrazioni da 0054 a 0058 (il compose lo prova la CI)", "stallo fra guasto e conferma: corretto l'ordine dei blocchi, non riprodotto con una prova", "contrasto AA e audit WCAG (UX-TBD-12)", "security-review, silent-failure-hunter, pr-test-analyzer e type-design-analyzer: temi affidati a domain-architect e code-reviewer"]
  failed: []
blocking_tbd: []
open_decisions: ["Avvisare la sede di destinazione quando arriva una richiesta trasferita (oggi la vede ricaricando l'elenco)", "Elenchi dei motivi provvisori di annullamento e trasferimento (DEC-106, DEC-108)", "Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 3 job (DEC-87, DEC-110); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurate il 25/12: 2790 s in tutto; le macchine della CI vanno da 0,75 a 1,15 volte questi tempi, quindi da DEC-110 le parti sono 3)", "Demo locale: scripts/demo.sh; prove hub-reale con scripts/ci/hub_reale.sh; nel container cloud le immagini Docker si costruiscono solo passando proxy e CA alla build, poi HCM_DEMO_SENZA_COSTRUIRE=1", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0058)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M07 ondata 6 assenze e guasti», 26/12; subagent domain-architect e code-reviewer)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Due strade indipendenti. (1) Titolare: prova L13 (docs/m06/L13_Guida_Prova_Hub.md) e firma G-M06; i problemi trovati si correggono, poi esiti e firma si registrano con una PR. (2) Agente, in un thread NUOVO: ondata 7 di M07 (benchmark, demo aggiornata, report di G-M07) da hcm-plan e docs/m07/01_DoR_M07.md §2; i residui dell'ondata 6 sono in docs/m07/pacchetti/W-STA-004.md. Il fornitore vero dei tempi di viaggio (Google o altri, a consumo) lo decide il titolare (TBD-25); fino ad allora resta la matrice finta."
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
