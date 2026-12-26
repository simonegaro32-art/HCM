# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-26 (Roma), fine dell'ondata 2 di M08. **G-M06 e G-M07 NON sono firmati**: «in attesa di firma». Il titolare prova la demo e poi decide; il lavoro prosegue su sua richiesta.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…152). Record di M08: `docs/m08/README.md`; di M07: `docs/m07/README.md`; report di gate: `docs/m07/G-M07_Report_Gate.md` e `docs/m06/G-M06_Report_Gate.md`; guide per il titolare: `docs/m06/L13_Guida_Prova_Hub.md` e `docs/m07/L13_Guida_Prova_M07.md`.

```yaml
work_key: M08-ondata-2   # lavoro dell'app senza rete
milestone: M08           # ondata 2 chiusa; prossima: ondata 3, effetti sul giro in corso
baseline_commit: 3dfa911   # main dopo PR #161
branch: claude/project-thread-ibr1m9
pr: "PR dell'ondata 2 di M08 dal branch qui sopra (migrazione 0060, server, hub, app, prova su emulatore senza rete): vale come chiusura solo se unita"
requirements: [REQ-OPS-007, REQ-ARC-009, REQ-APP-010, REQ-APP-005, REQ-APP-009]
acceptance: [CA-OPS-007-01, CA-ARC-009-01, CA-APP-010-01, CA-APP-005-01, CA-APP-009-01]   # prove in docs/m08/01_DoR_M08.md §5.0
implementation_state: IMPLEMENTED
verification_state: PASS            # ci-ok verde della PR (condizione per unirla); L13 di M06 e M07 NOT_RUN, firme assenti
changed_files: [backend/, frontend/, mobile/, packages/api-types/, scripts/ci/, docs/]
last_verified_commit: null       # vedi ci-ok della PR
checks:
  executed: ["Suite del server in locale: 3519 verdi e 5 falliti negli inventari di rotte e privilegi, poi aggiornati e verdi; dopo le revisioni rilanciati i file toccati", "vitest hub e app, tsc, ruff, mypy, harness, baseline", "Revisione DEC-26: 14 rilievi corretti; /code-review alto: 7, silent-failure-hunter: 7, pr-test-analyzer: 8, tutti corretti; dettagli in docs/m08/pacchetti/W-OPS-007.md"]
  not_run: ["L13 col titolare (M06, M07) e app sull'emulatore del Mac (ondata 7)", "prova su emulatore Android e hub contro il server vero: le esegue la CI", "contrasto AA e audit WCAG (UX-TBD-12)", "type-design-analyzer, comment-analyzer e /security-review come passo a sé"]
  failed: []
blocking_tbd: []
open_decisions: ["Avvisare la sede di destinazione quando arriva una richiesta trasferita (oggi la vede ricaricando l'elenco)", "Elenchi dei motivi provvisori di annullamento e trasferimento (DEC-106, DEC-108)", "Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 4 job (DEC-87, DEC-110, DEC-143); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurate il 25/12: 2790 s in tutto; le macchine della CI vanno da 0,75 a 1,15 volte questi tempi, quindi da DEC-143 le parti sono 4)", "Demo locale: scripts/demo.sh; prove hub-reale con scripts/ci/hub_reale.sh; nel container cloud le immagini Docker si costruiscono solo passando proxy e CA alla build, poi HCM_DEMO_SENZA_COSTRUIRE=1", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0060)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M08 ondata 2 senza rete», 26/12; subagent domain-architect e revisori)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Due strade indipendenti. (1) Titolare: prove L13 di M06 e M07 e firme di G-M06 e G-M07; i problemi trovati si correggono, poi esiti e firme si registrano con una PR. (2) Agente, in un thread NUOVO: ondata 3 di M08, effetti sul giro in corso (W-OPS-001, W-OPS-002, W-OPS-003, W-STA-013, W-SCH-001, W-SCH-002, W-HUB-020, W-HUB-019, W-OPS-005 recupero), da hcm-plan e docs/m08/01_DoR_M08.md §2: orari previsti ricalcolati da ciò che succede davvero, visite successive di un giro già partito che si modificano e si annullano (DEC-119 p.11), note, recupero in giornata. Le registrazioni possono arrivare in ritardo e fuori ordine (sincronizzazione.py, DEC-148…150): il ricalcolo parte da agenda.applica, che serve sia l'invio diretto sia quello senza rete. Residui in docs/m08/pacchetti/W-APP-002.md e W-OPS-007.md. Google, GPS vero e notifiche esterne li decide il titolare (TBD-10, TBD-13, TBD-25)."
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
