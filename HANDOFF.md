# HANDOFF — stato di ripresa

Unica fonte di stato del bootstrap insieme alle issue/PR GitHub. Aggiornata con la skill `hcm-handoff`.
Ultimo aggiornamento: 2027-01-02 (Roma), fine dell'ondata 3 di 7 di M11 (tre processi del server, carico oltre il limite, guasti e ore di lavoro continuo misurati). **G-M06, G-M07, G-M08, G-M09 e G-M10 firmati dal titolare il 2027-01-02, PASS con residui**. Provando la demo ha trovato diverse cose da sistemare, non ancora elencate: si vedono a sviluppo finito, per sua scelta, e le prove guidate L13 non risultano superate. Mancano G-M11 e G-M12.
Decisioni e deroghe alla baseline: `docs/DECISIONI.md` (DEC-01…221). Record di M11: `docs/m11/README.md`, con la mappa di che cosa è provato e che cosa manca `docs/m11/Mappa_prove.md`; di M10: `docs/m10/README.md`; di M09: `docs/m09/README.md`; di M08: `docs/m08/README.md`; di M07: `docs/m07/README.md`; report di gate: `docs/m10/G-M10_Report_Gate.md`, `docs/m09/G-M09_Report_Gate.md`, `docs/m08/G-M08_Report_Gate.md`, `docs/m07/G-M07_Report_Gate.md` e `docs/m06/G-M06_Report_Gate.md`; guide per il titolare: `docs/m10/L13_Guida_Prova_M10.md`, `docs/m09/L13_Guida_Prova_M09.md`, `docs/m06/L13_Guida_Prova_Hub.md`, `docs/m07/L13_Guida_Prova_M07.md` e `docs/m08/L13_Guida_Prova_M08.md`.

**Fase Design** (nuova interfaccia, chiesta dal titolare, DEC-219 e DEC-220): stile approvato il 2027-01-02, piano in 6 ondate in `docs/design/01_Piano_Fase_Design.md`. Si chiude prima dell'ondata 6 di M11 e va avanti accanto alle ondate 4 e 5. **D1 fatta** (menu a 4 sezioni, colori, carattere, parole; DEC-221, record `docs/design/pacchetti/D1.md`; vale se la sua PR è unita). Prossima: **D2**, agenda ibrida con visita a lato, in un thread nuovo, da `hcm-plan`.

```yaml
work_key: M11-ondata-3   # W-ARC-019 carico oltre il limite e guasti
milestone: M11           # ondata 3 di 7; G-M06…G-M10 firmati il 2027-01-02 con residui
baseline_commit: ace3809   # main dopo PR #181
branch: claude/project-thread-642r7z
pr: "#182, ondata 3 di M11: vale come chiusura solo se unita"
requirements: [REQ-ARC-019]   # parziale: si chiude nell'ondata 7
acceptance: [CA-ARC-019-01]   # parziale; scenari LD-01…LD-04, LD-07, LD-09, FT-08, ARCH-VAL-002, ARCH-VAL-020 completi; LD-05, LD-06, LD-08, ARCH-VAL-001 parziali (M12)
implementation_state: IN_PROGRESS   # M11; ondate 1, 2 e 3 IMPLEMENTED
verification_state: PASS            # della sola ondata 3, con ci-ok verde della PR (condizione per unirla); L13 di M06…M10 non superate
changed_files: [backend/src/hcm_backend/, backend/Dockerfile, backend/tests/, frontend/src/richieste/Conferma.tsx, infrastructure/compose/, scripts/ci/, docs/, HANDOFF.md]
last_verified_commit: ace3809   # PR #181 con ci-ok verde; per la #182 vedi GitHub
checks:
  executed: ["prove delle parti toccate, harness, RLS, baseline, ruff, mypy", "limite, picco, guasti, ore di lavoro: docs/m11/benchmark/", "revisioni: vedi docs/m11/pacchetti/W-ARC-019_ondata3.md"]
  not_run: ["suite completa del server e gitleaks in locale: li esegue la CI", "tutto ciò che Mappa_prove.md elenca in «Che cosa manca»", "L13 col titolare (M06…M10): demo provata, difetti trovati e da elencare", "telefono Android vero", "contrasto AA e audit WCAG (UX-TBD-12)", "caratteri ingranditi 1,3 e 2,0 nell'app"]
  failed: []
blocking_tbd: []
open_decisions: ["Difetti che il titolare ha trovato nella demo: da elencare con lui a sviluppo finito (sua scelta, 2027-01-02)", "DEC-192…200 e DEC-202…211 da mostrare al titolare con G-M10 (elenco in docs/m10/G-M10_Report_Gate.md §4); regole per custodire i file scaricati, prima dei dati reali; orari in cui ogni mezzo si può usare (TBD-STAT-04): servono per la percentuale di uso dei mezzi, scelta del titolare; numeri piccoli e tariffa di una persona ricavabile dai costi, da valutare prima dei dati reali (TBD-STAT-06)", "Messaggi individuali di una persona dell'ufficio andata via: chi li può rileggere (TBD-22, DEC-172 p.6)", "DEC-172, DEC-173, DEC-176, DEC-177, DEC-178, DEC-180…189 da mostrare al titolare con G-M09 (elenco in docs/m09/G-M09_Report_Gate.md §4)", "Google Maps come sfondo e GPS vero dei mezzi: scelte del titolare, con verifica giuridica (TBD-10, TBD-13, TBD-25, SV-27; DEC-165)", "Notifiche del telefono ad app chiusa: fornitore esterno, scelta del titolare (TBD-23, DEC-162)", "Elenchi dei motivi provvisori di annullamento e trasferimento (DEC-106, DEC-108)", "Ricerca dei rimedi: dire quando si ferma al tetto di 5 s", "Conservazione di tec_job, optimization_run ed esiti del riesame (DEC-104)", "Spostare un'occorrenza su una data alternativa (oggi solo indicativa, DEC-99 p.5)", "PER-024 controllato dopo la validazione del corpo (DEC-99 p.9)", "Storico degli eventi paziente leggibile con PER-028 senza PER-021 (dall'ondata 1)", "Date nel passato non rifiutate per richieste e ricorrenze", "Valori provvisori di DEC-93 p.6, DEC-98 p.10 e DEC-99", "Audit delle letture dell'anagrafica", "Residui M05: valori provvisori, CON-04 senza valore, rettifica sforamenti (M08), pulizia anteprime import (TBD-11/12)"]
residui_harness: ["Misure di carico mentre gira pytest: RabbitMQ con un vhost a parte per le prove (HCM_BROKER_URL=.../prova) e PostgreSQL su un altro cluster", "In main.py il contesto del tenant viene da un'identità, anche nei riesami dei WebSocket (test_tenant_ast); ogni revoca passa da diffondi o revoca_account_dopo_commit, mai dal solo hub locale (tre processi, DEC-217)", "Chi rinomina, toglie o aggiunge una prova citata aggiorna docs/m11/mappa_prove.toml e lancia python3 scripts/check_mappa_prove.py --scrivi, altrimenti il job harness è rosso (DEC-213)", "Nei thread cloud hook e permission di .claude/settings.json non girano e l'isolamento worktree dei subagent e negato: creare il worktree a mano (git worktree add) e passarne il percorso; nel worktree esportare PYTHONPATH=<worktree>/backend/src in ogni comando", "backend-checks diviso in 7 job (DEC-87, DEC-110, DEC-143, DEC-169, DEC-201); ripartizione in scripts/ci/ripartisci_test_backend.py pesata con le durate misurate di scripts/ci/durate_test_backend.json (rimisurate il 25/12: 2790 s in tutto; le macchine della CI vanno da 0,75 a 1,15 volte questi tempi, nell'ondata 6 anche 1,3: sulla PR #175 un gruppo ha superato i 25 minuti: quindi da DEC-201 le parti sono 7)", "Demo locale: scripts/demo.sh; prove hub-reale con scripts/ci/hub_reale.sh; nel container cloud le immagini Docker si costruiscono solo passando proxy e CA alla build, poi HCM_DEMO_SENZA_COSTRUIRE=1", "android-build: EMISSINGSIGNATUREKEY (DEC-68): rilanciare i job falliti a run finito", "dependency-registry: a volte manca il punteggio Scorecard (servizio esterno), rilanciare il job","compose-integration: exit 255 esterno, un rilancio basta", "Versione di testa delle migrazioni: backend/tests/versione_testa.py (ora 0074)", "test locali: PostgreSQL usa e getta come utente postgres sulla porta 5433, HCM_PG_ADMIN_DSN=postgresql://postgres@localhost:5433/postgres; venv con python3.12 e backend/requirements-dev.lock; due pytest in parallelo solo su cluster PostgreSQL diversi (porte diverse); Chromium del container: HCM_CHROMIUM=/opt/pw-browsers/chromium", "La prova CA-HUB-018-01 vieta «handover» in ogni rotta: gli avvisi stanno sotto assignment-notices", "TV-CFG-006: nessun nome con plan, piano, module, feature, latitude, longitude, posizione, nemmeno nei trigger", "Prove nel browser in locale: prima npm run build, poi npx playwright test", "hub_reale.sh aspetta la partenza del giro di prova (pochi minuti); dopo le 22 di Roma la prova dell'operatore si salta, dopo le 19 quella del passaggio", "Schemi OpenAPI: nomi di modelli Pydantic unici"]
deadlines: ["2027-01-22: scadono le 17 eccezioni npm audit di mobile; aggiornare dal 2027-01-10 node-forge, minimatch e glob-match (project/npm_audit_eccezioni.toml), altrimenti CI rossa"]
uso:
  modello: claude-opus-5-6
  sessioni: 1 (thread «Sviluppare M11 ondata 3 carico», 02/01)
  run_ci: non misurate
  limite_raggiunto: no
  token: non misurati
next_action: "In un thread NUOVO: ondata 4 di M11 (ripristino e continuità; docs/m11/01_DoR_M11.md §2), a partire da hcm-plan. A sviluppo finito: difetti della demo col titolare. Dal 2027-01-10 al 2027-01-22: aggiornare node-forge, minimatch e glob-match di mobile. Le durate di conservazione (TBD-11, TBD-13) le decide il titolare con un consulente."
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
1. Leggi questo file, `docs/DECISIONI.md` e l'indice della milestone in corso (`docs/m11/README.md`; ondate nella DoR, §2); poi solo il record del pacchetto su cui lavori. I documenti di BOOT (`docs/boot/`) e delle milestone chiuse (`docs/m01/`, `docs/m02/`) si aprono solo se servono per un riferimento preciso.
2. Controlla PR aperte e CI: `gh api repos/simonegaro32-art/hcm/pulls?state=open`.
3. Nessuna PR si unisce con `ci-ok` rosso. Merge dell'agente solo con `scripts/hcm_merge_pr.py`; PR di governance e pubblicazione finale del titolare (DEC-14).
