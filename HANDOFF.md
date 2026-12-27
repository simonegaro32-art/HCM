# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2026-12-27 (Roma), ondata 5 di M09 (archivio e ricerca) sviluppata, **fermata su richiesta del titolare prima dell'unione della PR #172**. Sviluppo di M08 finito. **G-M06, G-M07 e G-M08 NON sono firmati**: «in attesa di firma». Il titolare prova la demo e poi decide; il lavoro prosegue su sua richiesta.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…188). Record di M09: `docs/m09/README.md`; di M08: `docs/m08/README.md`; di M07: `docs/m07/README.md`; report di gate: `docs/m08/G-M08_Report_Gate.md`, `docs/m07/G-M07_Report_Gate.md` e `docs/m06/G-M06_Report_Gate.md`; guide per il titolare: `docs/m06/L13_Guida_Prova_Hub.md`, `docs/m07/L13_Guida_Prova_M07.md` e `docs/m08/L13_Guida_Prova_M08.md`.

```yaml
work_key: M09-ondata-5   # archivio e ricerca nei messaggi, negli annunci e dentro i file (PDF, Word, Excel, foto e scansioni)
milestone: M09           # in corso, 6 ondate (DoR §2); G-M06, G-M07 e G-M08 in attesa di firma
baseline_commit: 4efe768   # main dopo PR #171
branch: claude/project-thread-hq7y2p
pr: "#172, aperta e NON unita: serve ci-ok verde sull'ultimo commit"
requirements: [REQ-CHT-020, REQ-CHT-007]
acceptance: [CA-CHT-020-01, CA-CHT-007-01]
implementation_state: IMPLEMENTED
verification_state: NOT_RUN         # ci-ok mai ancora verde sulla PR #172 (vedi checks); L13 di M06, M07 e M08 NOT_RUN, firme assenti
changed_files: [backend/, frontend/, mobile/, packages/api-types/, infrastructure/compose/, .github/workflows/ci.yml, project/tools-register.yaml, scripts/, docs/]
last_verified_commit: null       # nessun commit della PR #172 ha ancora ci-ok verde
checks:
  executed: ["prove della ricerca, del lettore dei file (programmi veri) e della migrazione 0069", "hub: unitarie e browser complete", "app: unitarie complete", "harness, RLS, baseline, ruff, mypy, tsc", "Revisioni: vedi docs/m09/pacchetti/W-CHT-020.md", "CI su a30014d alle 10:07 UTC del 27/12: verdi hub-reale (ricerca con lettore vero), compose-integration, frontend, harness, gitleaks, dipendenze e backend 1, 5 e 6"]
  not_run: ["backend 2, 3 e 4 su a30014d: ancora in corso alla fermata", "schermata di ricerca dell'app su emulatore o telefono", "L13 col titolare (M06, M07, M08)", "telefono Android vero", "contrasto AA e audit WCAG (UX-TBD-12)", "caratteri ingranditi 1,3 e 2,0 nell'app"]
  failed: ["android-build su a30014d: EMISSINGSIGNATUREKEY del registro npm, esterno (DEC-68), pacchetto diverso a ogni giro", "rls-postgres su a30014d: GitHub non ha scaricato le azioni (tempo scaduto), esterno; verde nel giro prima"]
blocking_tbd: []
open_decisions: ["Messaggi individuali di una persona dell'ufficio andata via: chi li può rileggere (TBD-22, DEC-172 p.6)", "DEC-172, DEC-173, DEC-176, DEC-177, DEC-178 e DEC-180…188 da mostrare al titolare con G-M09", "Google Maps come sfondo e GPS vero dei mezzi: scelte del titolare, con verifica giuridica (TBD-10, TBD-13, TBD-25, SV-27; DEC-165)", "Notifiche del telefono ad app chiusa: fornitore esterno, scelta del titolare (TBD-23, DEC-162)", "Elenchi dei motivi provvisori di annullamento e trasferimento (DEC-106, DEC-108)", "Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Export dei pazienti (M06 o M10) e audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 6 job (DEC-87, DEC-110, DEC-143, DEC-169); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurate il 25/12: 2790 s in tutto; le macchine della CI vanno da 0,75 a 1,15 volte questi tempi, nell'ondata 6 anche 1,3: quindi da DEC-169 le parti sono 6)", "Demo locale: scripts/demo.sh; prove hub-reale con scripts/ci/hub_reale.sh; nel container cloud le immagini Docker si costruiscono solo passando proxy e CA alla build, poi HCM_DEMO_SENZA_COSTRUIRE=1", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0069)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "La prova CA-HUB-018-01 vieta «handover» in ogni rotta: gli avvisi stanno sotto assignment-notices", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione, nemmeno nei trigger", "Prove nel browser in locale: prima npm run build, poi npx playwright test", "hub_reale.sh aspetta la partenza del giro di prova (pochi minuti); dopo le 22 di Roma la prova dell'operatore si salta, dopo le 19 quella del passaggio", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: []
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M09 ondata 5 archivio e ricerca», 27/12)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "Due strade indipendenti. (1) Titolare: prove L13 di M06, M07 e M08 e firme di G-M06, G-M07 e G-M08; i problemi trovati si correggono, poi esiti e firme si registrano con una PR. (2) Agente, in un thread NUOVO, quando il titolare dice di riprendere: chiudere l'ondata 5. Primo passo: leggere la CI dell'ultimo commit della PR #172; se cadono solo android-build (EMISSINGSIGNATUREKEY) o lo scaricamento delle azioni, rilanciare i job falliti a run finito; con ci-ok verde unire con python3 scripts/hcm_merge_pr.py 172. Il codice è completo, non restano sviluppi. Poi M09 ondata 6, avvisi solo in turno, demo e gate G-M09 (docs/m09/01_DoR_M09.md §2), da main aggiornato. Residui delle ondate 1…5 in docs/m09/pacchetti/W-CHT-002.md, W-CHT-004.md, W-CHT-010.md, W-CHT-003.md e W-CHT-020.md; di M08 in docs/m08/G-M08_Report_Gate.md §6. Google, GPS vero e notifiche esterne li decide il titolare (TBD-10, TBD-13, TBD-23, TBD-25)."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m09/README.md`; ondate nella DoR, §2); poi solo il record del pacchetto su cui lavori. I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
