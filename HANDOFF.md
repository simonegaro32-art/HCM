# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-26 (Roma), fine dell'ondata 6 di M08. **G-M06 e G-M07 NON sono firmati**: «in attesa di firma». Il titolare prova la demo e poi decide; il lavoro prosegue su sua richiesta.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…169). Record di M08: `docs/m08/README.md`; di M07: `docs/m07/README.md`; report di gate: `docs/m07/G-M07_Report_Gate.md` e `docs/m06/G-M06_Report_Gate.md`; guide per il titolare: `docs/m06/L13_Guida_Prova_Hub.md` e `docs/m07/L13_Guida_Prova_M07.md`.

```yaml
work_key: M08-ondata-6   # mappa, posizione simulata, rientro in ritardo, indirizzi
milestone: M08           # ondata 6 chiusa; prossima: ondata 7, demo, app sull'emulatore del Mac e gate
baseline_commit: eda3e88   # main dopo PR #165
branch: claude/project-thread-e15w9s
pr: "PR dell'ondata 6 di M08 dal branch qui sopra (migrazione 0064, server, hub, app): vale come chiusura solo se unita"
requirements: [REQ-OPS-009, REQ-OPS-010, REQ-OPS-011, REQ-OPS-012, REQ-VEH-009, REQ-SEC-010, REQ-APP-004]
acceptance: [CA-OPS-009-01, CA-OPS-010-01, CA-OPS-011-01, CA-OPS-012-01, CA-VEH-009-01, CA-SEC-010-01, CA-APP-004-01]   # posizioni solo simulate; mappa come schema, senza Google (DEC-165, DEC-168)
implementation_state: IMPLEMENTED
verification_state: PASS            # ci-ok verde della PR (condizione per unirla); L13 di M06 e M07 NOT_RUN, firme assenti
changed_files: [backend/, frontend/, mobile/, packages/api-types/, scripts/ci/, infrastructure/compose/, docs/]
last_verified_commit: null       # vedi ci-ok della PR
checks:
  executed: ["Suite del server in locale prima delle revisioni: 3751 verdi e 1 fallita (test_agenda_api, elenco dei campi), corretta; dopo le revisioni rilanciati i file toccati, la suite intera la rifà la CI", "vitest hub e app, prove nel browser, tsc, ruff, mypy, harness, baseline", "Revisione DEC-26: 14 rilievi; /code-review high: 10; silent-failure-hunter: 12; pr-test-analyzer: 9; corretti o dichiarati, dettagli in docs/m08/pacchetti/W-OPS-009.md"]
  not_run: ["L13 col titolare (M06, M07) e app sull'emulatore del Mac (ondata 7)", "prova su emulatore Android e hub contro il server vero: le esegue la CI", "contrasto AA e audit WCAG (UX-TBD-12)", "caratteri ingranditi 1,3 e 2,0 nelle schermate nuove dell'app", "code-reviewer a sé, type-design-analyzer, comment-analyzer e /security-review come passo a sé"]
  failed: []
blocking_tbd: []
open_decisions: ["Google Maps come sfondo e GPS vero dei mezzi: scelte del titolare, con verifica giuridica (TBD-10, TBD-13, TBD-25, SV-27; DEC-165)", "Notifiche del telefono ad app chiusa: fornitore esterno, scelta del titolare (TBD-23, DEC-162)", "Elenchi dei motivi provvisori di annullamento e trasferimento (DEC-106, DEC-108)", "Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 6 job (DEC-87, DEC-110, DEC-143, DEC-169); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurate il 25/12: 2790 s in tutto; le macchine della CI vanno da 0,75 a 1,15 volte questi tempi, nell'ondata 6 anche 1,3: quindi da DEC-169 le parti sono 6)", "Demo locale: scripts/demo.sh; prove hub-reale con scripts/ci/hub_reale.sh; nel container cloud le immagini Docker si costruiscono solo passando proxy e CA alla build, poi HCM_DEMO_SENZA_COSTRUIRE=1", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0064)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "La prova CA-HUB-018-01 vieta «handover» in ogni rotta: gli avvisi stanno sotto assignment-notices", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione, nemmeno nei trigger", "Prove nel browser in locale: prima npm run build, poi npx playwright test", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M08 ondata 6 mappa», 26/12; subagent domain-architect e revisori)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Due strade indipendenti. (1) Titolare: prove L13 di M06 e M07 e firme di G-M06 e G-M07; i problemi trovati si correggono, poi esiti e firme si registrano con una PR. (2) Agente, in un thread NUOVO: ondata 7 di M08 (demo, app sull'emulatore Android del Mac, gli altri pacchetti e report G-M08), da hcm-plan e docs/m08/01_DoR_M08.md §2. La demo (scripts/demo.sh) deve avviare anche il servizio programmatore con HCM_MEZZI_SIMULATI=1: senza, niente posizioni, ritardi e avvisi periodici. Un avviso nuovo si aggiunge nei trigger con una migrazione nuova, mai dal programma (DEC-161). Residui in docs/m08/pacchetti/. Google, GPS vero e notifiche esterne li decide il titolare (TBD-10, TBD-13, TBD-23, TBD-25)."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m08/README.md`; ondate nella DoR, §2); poi solo il record del pacchetto su cui lavori. I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
