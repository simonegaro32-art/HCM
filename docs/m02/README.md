# M02 — Fondazioni: record di milestone

Record datato (HCM-15 §9). Stato del lavoro corrente: [`HANDOFF.md`](../../HANDOFF.md). DoR e ordine dei 15 pacchetti: [`docs/m01/05_DoR_M02.md`](../m01/05_DoR_M02.md).

| Campo | Valore |
|---|---|
| Milestone | M02 — Fondazioni (HCM-15 §10) |
| Prerequisiti | G-M01 firmato il 2026-12-02; DEC-15…19 approvate |
| Avvio | 2026-12-02, ondata 1 (W-ARC-014, W-ARC-002) |
| Ambiente | Solo locale e CI, nessun provider (DEC-17) |
| Revisione baseline | 1.1, integrità OK sul commit `8d3ee5d` |

Report di gate: [G-M02_Report_Gate.md](G-M02_Report_Gate.md): **PASS con residui, firmato dal titolare il 2026-12-03**.

## Pacchetti

| Ondata | W | Issue | Stato implementazione | Stato verifica |
|---|---|---|---|---|
| 1 | W-ARC-014 Continuous Delivery | [#15](https://github.com/simonegaro32-art/hcm/issues/15) | IMPLEMENTED (PR #16, unita dal titolare) | PASS per la parte CI; residui sotto |
| 1 | W-ARC-002 Stack backend | [#18](https://github.com/simonegaro32-art/hcm/issues/18) | IMPLEMENTED (PR #19, unita dal titolare: elenco librerie approvato) | PASS per contratto, API e worker (CI PR #19); DB reale NOT_RUN |
| 2 | W-ARC-013 Distribuzione containerizzata | [#20](https://github.com/simonegaro32-art/hcm/issues/20) | IMPLEMENTED (PR #21, unita dal titolare) | PASS per la parte locale/CI; residui sotto |
| 2 | W-ARC-017 Integrità del database | [#22](https://github.com/simonegaro32-art/hcm/issues/22) | IMPLEMENTED (PR #23, unita dal titolare) | PASS nel perimetro M02 (CI: 30 passed, 8 su PostgreSQL) |
| 3 | W-ARC-007 Code e priorità dei job | [#24](https://github.com/simonegaro32-art/hcm/issues/24) | IMPLEMENTED (PR #25, unita dal titolare: 13 librerie e 6 eccezioni Scorecard) | PASS (CI PR #25 con RabbitMQ e PostgreSQL reali) |
| 3 | W-ARC-001 Monolite modulare e worker | [#26](https://github.com/simonegaro32-art/hcm/issues/26) | IMPLEMENTED (PR #27, unita dall'agente, DEC-14) | PASS nel perimetro M02 (CI PR #27) |
| 3 | W-ARC-012 Osservabilità | [#28](https://github.com/simonegaro32-art/hcm/issues/28) | IMPLEMENTED (PR #29, unita dal titolare: 2 librerie, 2 immagini) | PASS nel perimetro M02 (CI PR #29) |
| 4 | W-ARC-011 Cache selettiva | [#30](https://github.com/simonegaro32-art/hcm/issues/30) | IMPLEMENTED (PR #31, unita dall'agente, DEC-14) | PASS nel perimetro M02 (CI PR #31) |
| 4 | W-ARC-016 Adattatori integrazioni | [#32](https://github.com/simonegaro32-art/hcm/issues/32) | IMPLEMENTED (PR #33, unita dall'agente, DEC-14) | PASS nel perimetro M02 (CI PR #33) |
| 4 | W-ARC-008 Aggiornamenti in tempo reale | [#34](https://github.com/simonegaro32-art/hcm/issues/34) | IMPLEMENTED (PR #35) | PASS nel perimetro M02 (CI PR #35) |
| 5 | W-ARC-010 Allegati | [#36](https://github.com/simonegaro32-art/hcm/issues/36) | IMPLEMENTED (PR #37) | PASS nel perimetro M02 (CI PR #37) |
| 5 | W-SEC-014 Cifratura e segreti | [#38](https://github.com/simonegaro32-art/hcm/issues/38) | IMPLEMENTED (PR #39) | PASS nel perimetro M02 (CI PR #39) |
| 5 | W-SEC-013 Backup e ripristino | [#40](https://github.com/simonegaro32-art/hcm/issues/40) | IMPLEMENTED (PR #41) | PASS nel perimetro M02 (CI PR #41) |
| 6 | W-ARC-003 Scheletro hub web | [#42](https://github.com/simonegaro32-art/hcm/issues/42) | IMPLEMENTED (PR #43, unita dall'agente, DEC-20) | PASS nel perimetro M02 (CI PR #43) |
| 6 | W-ARC-004 Scheletro app Android | [#44](https://github.com/simonegaro32-art/hcm/issues/44) | IMPLEMENTED (PR #45, unita dall'agente, DEC-20) | PASS: CI (APK standalone) e prova del titolare sull'emulatore Android Studio, 2026-12-03 (APK della PR #50) |

## Controllo di sicurezza delle librerie, 2026-12-02

Richiesto dal titolare prima di proseguire. Esito, decisione e azioni: [controllo_librerie_2026-12-02.md](controllo_librerie_2026-12-02.md). Applicato con la PR #21 (unita dal titolare); M02 ripresa.

## Rivalutazione hook nei thread (DEC-12), 2026-12-02

Prova nel thread "Sviluppare M02 Fondazioni": un comando contenente `gh release` (bloccato da HK-02) è stato eseguito senza blocco e `CLAUDE_PROJECT_DIR` era vuota. La sessione del thread parte da `/home/user`, fuori dal repository, quindi `.claude/settings.json` non viene caricato: HK-01 e HK-02 **non sono attivi** nei thread.

Esito: il residuo DEC-12 resta. I controlli effettivi restano la CI (`ci-ok`), `scripts/hcm_merge_pr.py` (rifiuta le PR con file di governance) e la review del titolare. Rimedio possibile, da decidere dal titolare perché cambia la configurazione dell'ambiente cloud: uno script di setup dell'ambiente che avvii le sessioni nella cartella del repository o copi gli hook nelle impostazioni utente.

## W-ARC-014 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-014
requisiti: [REQ-ARC-014]
accettazione: [CA-ARC-014-01]
riferimenti:
  - HCM-02 r.1397 (REQ-ARC-014)
  - HCM-05 r.408, r.410 (ARCH-VAL-023, ARCH-VAL-025); §16 ARC-DES-031
  - HCM-10 r.140-161 (INF-019, INF-020 gate G1-G7), r.165-167 (INF-021, INF-022)
  - docs/m01/06_Piano_CI_dati_sintetici.md §2-3
perimetro_scrittura: [.github/workflows/, VERSION, project/dependencies.toml, scripts/check_dependency_registry.py,
  .claude/hooks/pre_tool_use.py, scripts/hcm_merge_pr.py, tests/harness/, docs/m02/, HANDOFF.md]
prove_previste:
  - TV-ARC-014 parte CI: release con test fallito bloccata (release-gate rosso)
  - TV-ARC-014 parte CI: prova a vuoto con controlli verdi, evidenza release-evidence.json
  - tests/harness (registro dipendenze, perimetro HK-02, merge)
tbd_bloccanti: []
rischi:
  - minuti di Actions (GitHub Free): job backend non applicabile finché manca backend/
  - approvazione umana senza ambienti protetti (non disponibili su repo privato Free)
piano:
  - ci.yml riusabile dalla release; job backend-checks (Ruff, mypy, Pytest, contratto OpenAPI) pronto per W-ARC-002
  - job dependency-registry e registro project/dependencies.toml (DEC-16), audit dei lockfile backend
  - release.yml: SemVer = VERSION, CI completa, release-gate, evidenza; nessuna pubblicazione
  - registro, script e VERSION diventano file di governance (HK-02 e merge)
  - dopo il merge del titolare: prove a vuoto verde e rossa, evidenze qui
```

### Scelte e motivi

- **Approvazione umana (G6).** Su repository privato con GitHub Free gli ambienti protetti con revisori obbligatori non sono disponibili. L'approvazione è il tag `vX.Y.Z`, che solo il titolare crea (DEC-14, HK-02); il workflow non pubblica né distribuisce nulla. Ambiente protetto vero: residuo.
- **Registro dipendenze protetto.** `project/dependencies.toml` e il suo controllo sono file di governance: una PR che aggiunge o cambia una libreria la unisce il titolare, e così l'approvazione di DEC-16 è imposta dalla CI e non solo dalla regola.
- **Tipi: mypy** invece di pyright da riga di comando (DEC-13): è un pacchetto Python puro, non scarica Node.js durante la CI. Entra nel registro con W-ARC-002.
- **Contratto del job backend** (lo rispetta W-ARC-002): `backend/pyproject.toml`, `backend/requirements-dev.lock` con hash (comprende il backend di build), pacchetto `hcm_backend` con `python -m hcm_backend.openapi --check openapi.json`, test in `backend/` con `python -m pytest`.

### Residui attesi (registrati, non PASS)

| Parte di CA-ARC-014-01 | Motivo | Quando |
|---|---|---|
| Staging e approvazione su ambiente protetto | Nessun provider (DEC-17), nessun ambiente protetto su Free | Scelta provider (TBD-25), prima di M11 |
| Migrazione e rollback con app precedente | Alembic arriva con W-ARC-017; app Android con W-ARC-004 | Ondate 2 e 6; prova completa su staging |

### Evidenze TV-ARC-014 (parte CI), 2026-12-02

Prove a vuoto con `workflow_dispatch`, versione `0.1.0`, nessun tag e nessuna pubblicazione.

| Prova | Revisione | Run | Esito atteso | Esito |
|---|---|---|---|---|
| Release con tutti i controlli verdi | `c61b0e8` (main dopo PR #16) | [46857694285](https://github.com/simonegaro32-art/hcm/actions/runs/46857694285) | `release-gate` verde, evidenza `release-evidence.json` (`published: false`) | PASS: 9 job verdi, artefatto `release-evidence` |
| Release con test fallito voluto | `67108e2` (`tests/harness/test_prova_release_rossa.py`, poi rimosso) | [46857718946](https://github.com/simonegaro32-art/hcm/actions/runs/46857718946) | `harness-tests` rosso → `ci-ok` rosso → `release-gate` rosso, release bloccata | PASS: release bloccata |

Verifica di W-ARC-014: **PASS** per gate G1–G3 e blocco della release in CI; **residui** per staging, approvazione su ambiente protetto e migrazione/rollback (tabella sopra). Il job `backend-checks` è verde come "non applicabile": la prova reale arriva con W-ARC-002.

## W-ARC-002 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-002
requisiti: [REQ-ARC-002]
accettazione: [CA-ARC-002-01]
riferimenti:
  - HCM-02 r.1313 (REQ-ARC-002)
  - HCM-05 §4 r.98-118 (stack, ARC-DES-004), ARC-DES-001 (API e worker), r.410 ARCH-VAL-025
  - contratto del job backend-checks (W-ARC-014, sopra)
perimetro_scrittura: [backend/, project/dependencies.toml, scripts/check_dependency_registry.py, tests/harness/,
  docs/m02/, HANDOFF.md, .gitignore]
prove_previste:
  - backend-checks in CI: Ruff, mypy strict, Pytest, contratto OpenAPI invariato
  - dependency-registry: 33 voci, licenze effettive dei pacchetti installati
  - dependency-audit: pip-audit e OSV sui lockfile del backend
tbd_bloccanti: []
rischi:
  - versioni recenti: lock risolto escludendo le uscite successive al 2026-11-15 (almeno due settimane)
  - accesso DB reale non provato in CI fino al job PostgreSQL di W-ARC-017
piano:
  - backend/ con pacchetto hcm_backend (src layout), FastAPI create_app, /health/live e /health/ready
  - accesso PostgreSQL con SQLAlchemy asincrono e psycopg 3; nessun DSN nel codice (HCM_DATABASE_URL)
  - worker come processo separato (python -m hcm_backend.worker), senza code: arrivano con W-ARC-007
  - openapi.json registrato e controllato; la versione dell'app è esclusa dal confronto
  - lockfile con hash (uv pip compile, Python 3.12, linux x86_64); registro dipendenze aggiornato
```

### Scelte

- **Elenco librerie**: registro `project/dependencies.toml` al posto di `docs/m02/dipendenze.md` previsto dalla DoR: è leggibile dalla CI, che lo impone. Approvazione del titolare = merge della PR (DEC-16).
- **httpx2** invece di httpx per i test: Starlette 1.x dichiara deprecato httpx nel suo client di prova.
- **uv** solo come strumento locale per generare i lockfile; non entra nel repository né nella CI.
- **SQLAlchemy asincrono** (`sqlalchemy[asyncio]`, porta `greenlet`): I/O asincrono per le API come da REQ-ARC-002.

### Residui attesi

| Parte di CA-ARC-002-01 | Motivo | Quando |
|---|---|---|
| Accesso DB su PostgreSQL reale in CI | Il job backend non ha ancora un servizio PostgreSQL; `test_ping_true_on_real_postgres` è SKIPPED = NOT_RUN | W-ARC-017 (job `db-migrations`) |
| Versioni validate registrate in HCM-05/HCM-08 | La baseline è in sola lettura: le versioni validate stanno nel registro, citato dal record di M02 | Riesame baseline (titolare) |

## W-ARC-013 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-013
requisiti: [REQ-ARC-013]
accettazione: [CA-ARC-013-01]
riferimenti:
  - HCM-02 r.1390 (REQ-ARC-013)
  - HCM-05 §16 ARC-DES-030; r.407 ARCH-VAL-022
  - docs/m01/06_Piano_CI_dati_sintetici.md §2 (compose-integration, image-scan)
perimetro_scrittura: [backend/Dockerfile, backend/.dockerignore, backend/requirements-build.*, backend/src/hcm_backend/worker.py,
  backend/tests/, infrastructure/compose/, scripts/ci/, .github/workflows/ci.yml, project/tools-register.yaml, docs/m02/, HANDOFF.md]
prove_previste:
  - scripts/ci/compose_smoke.sh: avvio, persistenza dopo ricreazione, 2 worker, ambienti separati, porte
  - Trivy 0.69.3 sull'immagine: vulnerabilità CRITICAL con correzione disponibile bloccano (TST-020)
tbd_bloccanti: []
rischi:
  - minuti di Actions: job con filtro di percorso dichiarato, gira su main e nelle release
  - ruolo DB: in dev il backend usa il proprietario del database; ruolo applicativo non privilegiato con RLS in M03
piano:
  - backend/Dockerfile a due stadi, base Python fissata per digest, lockfile con hash, utente non root
  - worker con modalità --loop e arresto pulito su SIGTERM (scalabile)
  - infrastructure/compose/compose.yaml: db (volume con nome, nessuna porta), api (solo 127.0.0.1), worker
  - job compose-integration in CI con Trivy e prova compose
```

### Evidenze locali, 2026-12-02

Docker 29.9.3 nel container della sessione; immagine costruita dallo stesso Dockerfile (in locale con il certificato del proxy della sessione aggiunto solo alla copia di prova). `scripts/ci/compose_smoke.sh`: 5/5 PASS (API pronta con DB, dato conservato dopo `down`/`up`, 2 worker in esecuzione, ambiente `ci-b` con volume proprio, DB non esposto e API solo su 127.0.0.1). Trivy: NOT_RUN in locale, gira in CI.

### Residui attesi

| Parte di CA-ARC-013-01 | Motivo | Quando |
|---|---|---|
| Ricreazione e scalatura in **staging**; ambienti dev/staging/prod reali | Nessun provider (DEC-17); in CI la separazione è provata con due progetti Compose | Scelta provider (TBD-25) |
| Registry protetto e firma delle immagini | Serve un registry: GHCR privato da valutare per costi/quote | Prima di M11 |
| Reverse proxy Nginx | Nessun servizio esposto fuori da 127.0.0.1 in M02 | Con staging |
| Job affidabili tra riavvii | Code e broker arrivano con W-ARC-007 | Ondata 3 |

## W-ARC-017 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-017
requisiti: [REQ-ARC-017]
accettazione: [CA-ARC-017-01]
riferimenti:
  - HCM-02 r.1418 (REQ-ARC-017, CON-03)
  - HCM-05 r.388-393 (ARCH-VAL-003, 004, 006, 008)
  - HCM-10 INF-021 (Alembic, migrazioni esplicite, niente create_all)
perimetro_scrittura: [backend/, project/dependencies.toml, .github/workflows/ci.yml, docs/m02/, HANDOFF.md]
prove_previste:
  - backend-checks con PostgreSQL 16.16: test db obbligatori (HCM_DB_REQUIRED=1)
  - migrazioni upgrade/downgrade/upgrade; 5 conferme concorrenti => 1 valida; outbox atomico
  - versione ottimistica; indisponibilità in conflitto registrata e segnalata (CON-03)
  - RLS forzata con ruolo non superutente; tenant non trapela tra transazioni del pool
tbd_bloccanti: []
rischi:
  - nuove librerie (alembic, mako, markupsafe): approvazione del titolare (DEC-16) e controllo firme/Scorecard
piano:
  - hcm_backend.migrate (esplicito) e migrazione 0001 con tabelle tecniche tec_*
  - hcm_backend.integrity: conferma, annulla, registra_indisponibilita, imposta_tenant (set_config locale)
  - fixture pytest che crea ruolo e database usa e getta via HCM_PG_ADMIN_DSN
```

### Evidenze locali, 2026-12-02

PostgreSQL 16.16 in container (stesso digest della CI): backend 30 passed (8 test db); senza DSN 22 passed, 8 skipped; con `HCM_DB_REQUIRED=1` e senza DSN la suite si rifiuta di partire. `python -m hcm_backend.migrate upgrade head` / `downgrade base` OK.

### Residui attesi

| Parte di CA-ARC-017-01 | Motivo | Quando |
|---|---|---|
| Conferme concorrenti sullo **stesso mezzo** e import turno incompatibile | Mezzi, turni, visite e import Excel sono dominio (M05–M08); qui il meccanismo è provato su tabelle tecniche | W di dominio |
| Ruolo applicativo distinto dal proprietario dello schema | In M02 il ruolo di prova è proprietario con RLS forzata; ruoli separati con M03 | M03 |

## W-ARC-007 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-007
requisiti: [REQ-ARC-007]
accettazione: [CA-ARC-007-01]
riferimenti:
  - HCM-02 REQ-ARC-007 (P1 urgenze ... P4 statistiche)
  - HCM-05 §8 ARC-DES-012 (Celery/RabbitMQ, stato in PostgreSQL, pool dedicati), ARC-DES-013 (semantica job)
  - HCM-05 r.387 ARCH-VAL-002, r.394 ARCH-VAL-009
perimetro_scrittura: [backend/, infrastructure/compose/, scripts/ci/, .github/workflows/ci.yml,
  project/dependencies.toml, project/tools-register.yaml, docs/m02/, HANDOFF.md]
prove_previste:
  - 16 job P4 in corso, P1 completato in meno di 2 s; P2 completato prima della fine dei P4; tutti i P4 completati
  - stessa chiave due volte e due consegne duplicate: un solo job, una sola esecuzione
  - errori transitori ritentati fino al successo o al massimo; errore permanente non ritentato
  - job di un worker caduto (lease scaduta) ripreso una sola volta da riconcilia()
tbd_bloccanti: []
rischi:
  - 13 librerie di Celery senza firma di provenienza (scelta del titolare, eccezioni Scorecard da registrare)
  - soglie di capacità provvisorie (TBD-17): 2 slot urgenti e 2 ordinari per istanza in Compose
piano:
  - migrazione 0002 tec_job (RLS forzata, deduplica per tenant/tipo/chiave, lease)
  - hcm_backend.jobs: invia, pubblica, esegui (presa atomica), riconcilia; il messaggio porta solo id e tenant
  - Compose: broker RabbitMQ, worker-urgente (p1) e worker ordinario scalabile (p2,p3,p4)
  - CI: RabbitMQ nel job backend-checks, test broker obbligatori
```

### Evidenze locali, 2026-12-02

RabbitMQ 4.1.8 e PostgreSQL 16.16 in container: backend 36 passed (6 test delle code con worker Celery reali in processi separati, come in produzione). Prova compose 5/5 PASS con broker e due pool di worker.

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| Soglie di capacità e numero di slot definitivi | Valori provvisori (TBD-17), da calibrare con carichi reali | Benchmark dopo M03 / M06 |
| Riconciliazione di tutti i tenant in un solo passaggio | Con la RLS forzata serve un ruolo di manutenzione dedicato | M03 |
| Pubblicazione tramite outbox con relay | Oggi il job si pubblica dopo il commit e la riconciliazione recupera le pubblicazioni perse | W-ARC-008 (outbox e realtime) |

## W-ARC-001 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-001
requisiti: [REQ-ARC-001]
accettazione: [CA-ARC-001-01]
riferimenti:
  - HCM-02 REQ-ARC-001 (monolite modulare, worker separati, limiti risorse, conferme rivalidate)
  - HCM-05 §2 ARC-DES-001; §18 ARCH-VAL-001, ARCH-VAL-022
  - HCM-10 INF-006 (limiti CPU/RAM/PID), INF-014 (la proposta del worker non scrive una conferma), INF-016
perimetro_scrittura: [infrastructure/compose/, scripts/ci/compose_smoke.sh, backend/tests/, docs/m02/, HANDOFF.md]
prove_previste:
  - API reale (uvicorn) misurata mentre due calcoli CPU da 4 s occupano il worker: p95 sotto 500 ms
  - proposta del worker superata da un'altra conferma: nessuna scrittura del worker, conferma respinta dal DB
  - solo integrity.py scrive tec_prenotazione (controllo statico)
  - Compose: scalare il worker non riavvia API e pool urgente; ogni container ha limiti CPU, memoria e processi
tbd_bloccanti: []
rischi:
  - valori dei limiti provvisori (TBD-25): 1 CPU, 512m-1g, configurabili da file env
  - p95 misurato in locale/CI, non su infrastruttura definitiva (target preliminare REQ-ARC-019)
piano:
  - limiti cpus/mem_limit/pids_limit su db, broker, api, worker-urgente, worker
  - compose_smoke: confronto avvio API/pool urgente prima e dopo la scala; verifica limiti con docker inspect
  - test_architettura.py con handler sintetici prova.calcolo e prova.proposta
```

Nessuna nuova libreria, nessun file di governance: PR unibile dall'agente con CI verde (DEC-14).

### Evidenze locali, 2026-12-02

Backend 39 passed con PostgreSQL e RabbitMQ reali (3 nuovi test di W-ARC-001). Prova compose: tutte le verifiche PASS, compresi scala senza riavvii e limiti su ogni container.

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| Valori definitivi dei limiti di risorse | Dimensionamento TBD-25, dopo le misure | Benchmark M06 / staging |
| Misura con carico concorrente realistico e solver vero | Oggi calcolo sintetico e richieste sequenziali | M06 (motore) e prove di carico HCM-14 |
| Scala in staging (ARCH-VAL-022 completo) | Nessun provider in M02 (DEC-17) | M08 |

## W-ARC-012 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-012
requisiti: [REQ-ARC-012]
accettazione: [CA-ARC-012-01]
riferimenti:
  - HCM-02 REQ-ARC-012 (stack OpenTelemetry/Prometheus/Grafana/Loki/Tempo/Alertmanager/Structlog; logging minimizzato)
  - HCM-05 §15 ARC-DES-029 (correlation ID, niente contenuti personali, cardinalità controllata); §18 ARCH-VAL-020
  - HCM-10 INF-023 (stack di riferimento), INF-006 (limiti, nessun endpoint tecnico pubblico)
perimetro_scrittura: [backend/, infrastructure/compose/, infrastructure/observability/, scripts/ci/compose_smoke.sh,
  project/dependencies.toml, project/tools-register.yaml, docs/m02/, HANDOFF.md]
prove_previste:
  - promtool: regole CodaBloccata, BackupFallito, BackupScaduto verificate su serie sintetiche
  - Compose: pool urgente fermo + messaggio su p1 => allarme CodaBloccata (coda p1) in Alertmanager
  - Compose: backup registrato come fallito => allarme BackupFallito in Alertmanager
  - log JSON con correlation ID (API e job), rotta modello e non percorso con ID, nessuna password nei log e negli allarmi
  - test: chiavi vietate rimosse, credenziali negli URL mascherate, ID di correlazione non validi sostituiti
tbd_bloccanti: []
rischi:
  - soglie, intervalli e retention provvisori (TBD-25)
  - nessun canale di notifica esterno: scelta del titolare con il provider (DEC-17)
piano:
  - osservabilita.py (structlog, minimizzazione, correlation ID); middleware API; intestazione di correlazione nei job
  - metriche.py: durata API, code dal broker, stato dei backup; esportatore come servizio Compose
  - Prometheus e Alertmanager in Compose con regole e test promtool
```

Portata scelta (scheda 2026-12-02, consigliata): base ora (structlog, prometheus-client, Prometheus, Alertmanager); Grafana, Loki, Tempo e SDK OpenTelemetry con lo staging.

### Evidenze locali, 2026-12-02

Backend 52 passed con PostgreSQL e RabbitMQ reali. Prova compose: tutte le verifiche PASS, compreso il passo 6 (regole promtool, allarmi CodaBloccata e BackupFallito in Alertmanager, correlation ID nei log, nessuna password né percorso con ID nei log).

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| Grafana, Loki, Tempo, SDK OpenTelemetry e tracce | Portata scelta: arrivano con lo staging | M08 |
| Canale di notifica degli allarmi (email/chat) | Scelta del titolare con il provider (DEC-17) | M08 |
| Backup reale che scrive il proprio esito | Oggi l'esito si registra con il comando `metriche backup`; il backup arriva con W-SEC-013 | W-SEC-013 |
| Metriche dei job nei worker (durata, esiti per tipo) | Servono metriche multiprocesso; oggi lo stato dei job è in `tec_job` e nei log | M03 |
| Overhead e cardinalità sotto stress (ARCH-VAL-020 completo) | Prove di carico HCM-14 | M06 |
| Soglie, intervalli, retention definitivi | TBD-25 | Dopo le misure |

## W-ARC-011 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-011
requisiti: [REQ-ARC-011]
accettazione: [CA-ARC-011-01]
riferimenti:
  - HCM-02 REQ-ARC-011 (cache locale, invalidazione via eventi, isolamento, controlli aggiornati in conferma, fallback)
  - HCM-05 §4 (Valkey solo con benchmark); §18 ARCH-VAL-016
  - HCM-10 INF-013 (chiavi con tenant, invalidazione su commit, limiti dimensione e TTL; la cache non è autorità)
perimetro_scrittura: [backend/, docs/m02/, HANDOFF.md]
prove_previste:
  - cache obsoleta ("libera") dopo prenotazione concorrente: conferma respinta dal DB (Conflitto)
  - evento dell'outbox: invalidazione dell'ambito del solo tenant interessato, lettura successiva aggiornata
  - cache guasta in lettura e scrittura: valore dalla fonte
  - isolamento per tenant, TTL e numero massimo di voci
tbd_bloccanti: []
rischi: [TTL e dimensione provvisori (TBD-25)]
piano:
  - cache.py (CacheLocale in memoria, LRU + TTL, invalidazione per evento, fallback su guasto)
  - integrity.risorsa_libera: lettura di disponibilità che può finire in cache; la conferma resta su integrity.conferma
```

Nessuna nuova libreria, nessun file di governance: PR unibile dall'agente con CI verde (DEC-14).

### Evidenze locali, 2026-12-02

Backend 57 passed con PostgreSQL e RabbitMQ reali (5 nuovi test di W-ARC-011).

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| Consumo automatico degli eventi dell'outbox per invalidare la cache | Il relay dell'outbox arriva con W-ARC-008 | W-ARC-008 |
| Cache UI (TanStack Query) | Nessuna interfaccia prima di W-ARC-003 / M04 | W-ARC-003 |
| Cache dei dati dei provider mappe nei limiti dei termini | Nessun provider attivo (TBD-25) | Con l'adattatore mappe |
| TTL e dimensioni definitivi; valutazione Valkey | Servono misure (TBD-25) | Benchmark M06 |

## W-ARC-016 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-016
requisiti: [REQ-ARC-016]
accettazione: [CA-ARC-016-01]
riferimenti:
  - HCM-02 REQ-ARC-016 (adattatori nel monolite, timeout/retry/backoff/circuit breaker, alert costi, nessun cutoff automatico)
  - HCM-05 §9 ARC-DES-021; §18 ARCH-VAL-017 (Routes giù: alert, degrado selettivo, nessuna conferma con dati insufficienti)
perimetro_scrittura: [backend/, infrastructure/observability/, docs/m02/, HANDOFF.md]
prove_previste:
  - routes giù: stima ETA assente (funzione degradata), email continua a funzionare, metrica di disponibilità per servizio
  - circuito aperto dopo errori consecutivi: nessuna chiamata al provider; riprova dopo il periodo di riapertura
  - timeout ed errori transitori ritentati in numero limitato; errore permanente non ritentato
  - costi 5 volte maggiori su 200 chiamate: misurati, nessuna chiamata bloccata
  - conferma dipendente da stima: DatiInsufficienti se assente o scaduta
  - promtool: ProviderNonDisponibile e ProviderCostiInAumento
tbd_bloccanti: []
rischi: [politiche (timeout, tentativi, soglie, validità stima) provvisorie, da tarare con termini e misure dei provider (TBD-25)]
piano:
  - integrazioni.py: Adattatore (un solo provider per servizio), CircuitBreaker, Politica, metriche di chiamate/costi/disponibilità
  - stima_percorrenza e stima_valida per il degrado selettivo dell'ETA
  - regole di allarme e test promtool
```

Nessuna nuova libreria, nessun file di governance: PR unibile dall'agente con CI verde (DEC-14).

### Evidenze locali, 2026-12-02

Backend 64 passed con PostgreSQL e RabbitMQ reali (7 nuovi test di W-ARC-016); test promtool delle regole SUCCESS. Una prima esecuzione subito dopo l'avvio dei container ha dato 1 fallimento non riprodotto nelle tre successive (broker ancora in avvio).

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| Adattatori reali (Google Routes/Geocoding, email, FCM, storage, GPS) e test contrattuali | Nessuna chiave né fornitore attivo (TBD-25, DEC-09); HCM-08 dettaglierà i contratti | Con l'attivazione di ciascun provider |
| Credenziali centralizzate nella gestione segreti | Arriva con W-SEC-014 | W-SEC-014 |
| Metriche dei provider chiamati dai worker | Metriche multiprocesso nei worker (residuo W-ARC-012) | M03 |
| Soglie di costo e di allarme definitive | Dipendono da quote e prezzi reali | Con il provider |

## W-ARC-008 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-008
requisiti: [REQ-ARC-008]
accettazione: [CA-ARC-008-01]
riferimenti:
  - HCM-02 REQ-ARC-008 (REST, WebSocket, outbox, catch-up REST, canali autorizzati, dedup e revoche)
  - HCM-05 §7 ARC-DES-015 (fan-out a tutte le repliche, handshake autenticato, Origin, autorizzazione per sottoscrizione); §18 ARCH-VAL-008/010
  - HCM-08 API-022 (outbox, dedup per id, nessun ordine globale), API-023 (/api/v1/ws, subscribed/event/scope_changed/resync_required/error)
perimetro_scrittura: [backend/, project/dependencies.toml, docs/m02/, HANDOFF.md]
prove_previste:
  - WebSocket chiuso mentre arrivano due conferme; riconnessione con cursore: i due eventi mancanti, in ordine, nessun duplicato
  - relay caduto dopo la pubblicazione (righe ripubblicate): nessun duplicato al client
  - recupero REST con cursore; 401 senza ticket, 403 per ambito non autorizzato
  - altro tenant non riceve eventi; messaggio pubblico senza payload
  - ambito revocato: scope_changed e nessun altro evento; sessione revocata: canale chiuso, ticket rifiutato
  - handshake: Origin estraneo e ticket mancante rifiutati
  - fan-out: due repliche ricevono entrambe lo stesso evento (code esclusive su scambio fanout)
tbd_bloccanti: []
rischi:
  - nessun account reale prima di M03: l'autorizzazione predefinita rifiuta tutto, i test usano un'autorizzazione di prova
  - relay per tenant (come riconcilia): il passaggio su tutti i tenant richiede il ruolo di manutenzione (M03)
piano:
  - migrazione 0003: ambito e indice cursore su tec_outbox
  - realtime.py: Evento pubblico senza payload, relay outbox→broker con conferma, Ricevitore fanout per replica, Hub con dedup e autorizzazione rivalutata a ogni consegna
  - API: /api/v1/ws e GET /api/v1/eventi (contratto OpenAPI aggiornato)
  - libreria websockets 17.4 (firmata) per uvicorn, implementazione sans-I/O
```

Nuova libreria `websockets` e registro dipendenze: PR del titolare (DEC-16).

### Evidenze locali, 2026-12-02

Backend 70 passed con PostgreSQL e RabbitMQ reali (6 nuovi test di W-ARC-008 con API uvicorn reale e client WebSocket). Prova compose: tutte le verifiche PASS.

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| Ticket e ambiti reali (sede, operatore), audience_policy | Account, ruoli e sedi arrivano in M03 | M03 |
| Relay eseguito di continuo su tutti i tenant | Serve il ruolo di manutenzione (come riconcilia) | M03 |
| Push FCM in turno (ARCH-VAL-014) | Nessun account Firebase (TBD-25); solo adattatore finto | Con il provider |
| Limiti di connessioni e messaggi, backpressure | Valori da misurare (TBD-25) | Prove di carico M06 |
| Invalidazione automatica della cache dagli eventi (residuo W-ARC-011) | Collegamento Hub → CacheLocale quando la cache servirà dati reali | M03 |

## W-ARC-010 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-010
requisiti: [REQ-ARC-010]
accettazione: [CA-ARC-010-01]
riferimenti:
  - HCM-02 REQ-ARC-010 (S3 compatibile, metadati PostgreSQL, URL firmati, quarantena e antivirus, limiti, rimozione coordinata)
  - HCM-05 ARCH-VAL-015; HCM-14 TV-ARC-010
perimetro_scrittura: [backend/, infrastructure/compose/, scripts/ci/, env.example, project/dependencies.toml, project/tools-register.yaml, docs/m02/, HANDOFF.md]
prove_previste:
  - file valido pubblicato, file di test EICAR rilevato e trattenuto nel bucket di quarantena (ClamAV reale in compose)
  - antivirus non disponibile: il file resta in quarantena (fail-closed)
  - formato controllato sul contenuto, file vuoto e oltre 20 MB rifiutati
  - link firmato: scaduto, scadenza alterata o altro tenant rifiutati (403); infetto o rimosso 404
  - rimozione coordinata: indice svuotato nella stessa transazione, oggetto rimosso o riconciliato se lo storage non risponde
tbd_bloccanti: []
rischi:
  - immagini nuove (SeaweedFS, ClamAV) e libreria boto3: PR del titolare (DEC-16)
piano:
  - migrazione 0004: tec_allegato e tec_indice_allegato con RLS forzata
  - antivirus.py: client clamd INSTREAM; allegati.py: quarantena → scansione → pubblicazione, link HMAC, ricerca, rimozione e riconciliazione
  - API GET /api/v1/allegati/{id}/contenuto (proxy, nosniff, no-store)
  - compose: servizi storage e antivirus senza porte esposte, con limiti; prova compose passo 7
```

Scelta del titolare (2026-12-02): SeaweedFS e ClamAV veri in locale e in CI. Nuove librerie `boto3` (con `botocore`, `s3transfer`, `jmespath`, `urllib3`) e immagini `chrislusf/seaweedfs` 4.56 e `clamav/clamav` 1.5.5: PR del titolare.

### Evidenze locali, 2026-12-02

Backend 81 passed con PostgreSQL e RabbitMQ reali (11 nuovi test di W-ARC-010 con storage e antivirus finti). Prova compose: tutte le verifiche PASS, incluso il passo 7 con SeaweedFS e ClamAV reali (EICAR rilevato come `Eicar-Test-Signature`, via API link valido 200, scaduto/alterato 403, infetto/rimosso 404).

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| Ruolo applicativo non superuser in compose (RLS effettiva anche lì) | Separazione dei ruoli DB | W-SEC-014 |
| Caricamento via API, autorizzazione per ruolo e sede | Account e ruoli arrivano in M03 | M03 |
| Scansione come job Celery e creazione dei bucket all'avvio | Oggi la chiama il servizio; il collegamento serve col primo caricamento reale | M03 |
| Cifratura a riposo, retention, report temporanei, backup dello storage | TBD-17, TBD-26, TBD-27 | Staging/M06 |
| OCR e indice dei PDF e immagini | Oggi solo testo semplice nell'indice | Con il primo caso d'uso |
| Aggiornamento delle firme ClamAV in produzione | In CI firme fissate nell'immagine per riproducibilità | Staging |

## W-SEC-014 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-SEC-014
requisiti: [REQ-SEC-014]
accettazione: [CA-SEC-014-01]
riferimenti:
  - HCM-02 REQ-SEC-014 (cifratura in transito e a riposo, KMS, rotazione, segreti, hash password, IAM minimo privilegio)
  - HCM-04 SEC-POL-008 (Argon2id candidato), SV-30 (nessun segreto in codice o log)
  - HCM-10 INF-007 (inventario segreti, fail-closed), INF-009 (TLS anche interno), INF-010 (ruoli tecnici distinti, runtime senza DDL né BYPASSRLS)
  - HCM-07 DAT-022; HCM-14 TV-SEC-014; DoR M02 (docs/m01/05_DoR_M02.md r.36)
perimetro_scrittura: [backend/, infrastructure/compose/, scripts/ci/, project/dependencies.toml, docs/m02/, HANDOFF.md]
prove_previste:
  - runtime non superutente, senza BYPASSRLS, non proprietario, nessun DDL né TRUNCATE, nessuna migrazione; RLS applicata
  - connessione API → PostgreSQL in TLS 1.3 con verifica del certificato; in chiaro e nome sbagliato rifiutati
  - Argon2id con sale, verifica, limiti di lunghezza, parametri vecchi da ricalcolare, password mai nei messaggi
  - rotazione del segreto dei link: vecchi link validi durante la rotazione, rifiutati dopo, dati intatti
  - rotazione della password di hcm_app: API di nuovo pronta, dati intatti, vecchia password rifiutata
  - avvio rifiutato in staging/produzione senza TLS su DB, broker e storage o con segreti corti
  - nessuna password o chiave nei log e negli allarmi
tbd_bloccanti: []
rischi:
  - KMS cloud, cifratura a riposo gestita e certificati del provider richiedono un fornitore (TBD-25, DEC-17): residui
  - nuova libreria argon2-cffi (+ argon2-cffi-bindings, cffi, pycparser); licenza MIT-0 di cffi aggiunta alle ammesse
piano:
  - migrazione 0005: DML a hcm_runtime, privilegi predefiniti per le tabelle future; fixture di test con migrator e runtime separati
  - password.py (Argon2id); rotazione del segreto dei link (HCM_FIRMA_ALLEGATI_PRECEDENTI); Settings.verifica fail-closed
  - compose: servizio certificati (CA locale, chiave della CA cancellata), PostgreSQL ssl=on TLS 1.3, pg_hba solo hostssl SCRAM, ruoli hcm_migrator e hcm_app, servizio migrazioni
  - prova compose passo 8
```

### Inventario dei segreti (HCM-10 INF-007)

Tutti obbligatori in compose (il servizio non parte senza), tutti da file env non versionato, mai nei log.

| Variabile | Usata da | Scopo | Rotazione |
|---|---|---|---|
| `HCM_DB_ADMIN_PASSWORD` | db | superutente `postgres`, solo amministrazione dal socket interno | a mano, `ALTER ROLE postgres PASSWORD` |
| `HCM_DB_MIGRATOR_PASSWORD` | db, migrazioni | `hcm_migrator`, proprietario dello schema | `ALTER ROLE hcm_migrator PASSWORD`, poi file env |
| `HCM_DB_PASSWORD` | db, api, worker, metriche | `hcm_app`, solo DML, soggetto alla RLS | `ALTER ROLE hcm_app PASSWORD`, file env, `up -d` dei servizi (provata nel passo 8) |
| `HCM_BROKER_PASSWORD` | broker, api, worker, metriche | utente RabbitMQ | `rabbitmqctl change_password`, file env, `up -d` |
| `HCM_S3_ACCESS_KEY`, `HCM_S3_SECRET_KEY` | storage, api, worker | credenziali dello storage | nuove chiavi, file env, `up -d` |
| `HCM_FIRMA_ALLEGATI` (+ `_PRECEDENTI`) | api, worker | firma dei link di download (≥ 32 byte) | nuovo segreto attivo, vecchio in `_PRECEDENTI` finché i link non scadono (provata nei test) |

I certificati TLS di PostgreSQL non sono segreti versionati: li crea il servizio `certificati` nei volumi `tls` (chiave del server) e `tlsca` (solo certificato della CA, in sola lettura per le applicazioni).

### Avvio locale dopo W-SEC-014

Il volume del database va ricreato (i ruoli si creano solo alla prima inizializzazione): `down -v`, poi le tre righe d'uso in testa a `compose.yaml` (avvio di db e broker, `run --rm migrazioni`, avvio del resto). Il file env deve avere le due nuove password.

### Evidenze locali, 2026-12-02

Backend 99 passed con PostgreSQL e RabbitMQ reali (18 nuovi test di W-SEC-014). Prova compose: tutte le verifiche PASS, incluso il passo 8 (TLS 1.3 verificato, in chiaro e nome sbagliato rifiutati, ruolo applicativo senza privilegi, rotazione della password senza perdita di dati).

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| KMS controllato dall'organizzazione, cifratura a riposo gestita di DB, storage e backup, audit degli accessi alle chiavi | Servono il provider e i suoi servizi (TBD-25, DEC-17) | Staging, prima di M11 |
| TLS interno verso broker e storage | Rete interna isolata in dev/CI; in staging/produzione l'avvio lo impone (`Settings.verifica`) | Staging |
| Certificati e rinnovo automatico del provider | La CA locale vale solo per dev/CI | Staging |
| Controllo password deboli o compromesse, rate limit del login | Account e login arrivano in M03 (TBD-22) | M03 |
| Keystore Android | App Android | W-ARC-004 / M03 |
| Ruoli distinti per outbox, scanner, backup, restore, monitoraggio | Oggi API e worker condividono hcm_app; separazione quando quei processi avranno credenziali proprie | W-SEC-013 / M03 |

## W-SEC-013 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-SEC-013
requisiti: [REQ-SEC-013]
accettazione: [CA-SEC-013-01]
riferimenti:
  - HCM-02 REQ-SEC-013 (backup completi + PITR, isolati, monitorati, test di ripristino; nessun dato cancellato che riappare)
  - HCM-10 INF-025 (strategia delle copie), INF-026 (RPO 5 min / RTO 2 h preliminari, misure), INF-027 (runbook DR), INF-010 (ruolo backup distinto)
  - HCM-07 DAT-022; HCM-14 TV-SEC-013; DoR M02 (docs/m01/05_DoR_M02.md r.37: staging e geografia al provider)
perimetro_scrittura: [backend/, infrastructure/compose/, scripts/ci/, docs/m02/, HANDOFF.md]
prove_previste:
  - backup completo verificato con pg_verifybackup; archivio WAL continuo (archive_timeout 60 s)
  - errore logico e perdita del volume del database; ripristino al punto scelto; righe fino al punto presenti, errore annullato, RLS intatta
  - RPO e RTO misurati e confrontati con gli obiettivi preliminari
  - allegati: copia con manifest, copia alterata rifiutata, coerenza DB ↔ storage (mancanti, orfani, alterati), perdita dello storage rilevata e ripristinata
  - esito del backup esposto alle metriche (allarmi BackupFallito e BackupScaduto già provati in W-ARC-012)
tbd_bloccanti: []
rischi:
  - staging, copie in area separata SEE, immutabilità e cifratura delle copie richiedono il provider (TBD-13, TBD-25, DEC-17): residui
  - coda offline dell'app e registro delle cancellazioni legittime arrivano con app e dominio (M03+)
piano:
  - ruolo hcm_backup (solo REPLICATION, solo TLS); archive_mode e archivio WAL in un volume dedicato
  - servizi one-shot backup (pg_basebackup + pg_verifybackup + retention + pulizia WAL) e ripristino (PITR su volume vuoto)
  - backup_oggetti.py (copia, ripristino verificato, coerenza) e servizio backup-oggetti; esegui_backup.sh registra l'esito
  - prova compose passo 9; runbook locale
```

### Runbook di ripristino (dev/CI, da HCM-10 INF-027)

> Dal 2027-01-02 (M11, DEC-222) il database si ripristina con `infrastructure/compose/ripristina.sh` e il runbook [docs/m11/Ripristino.md](../m11/Ripristino.md): i passi 1-3 e 6 a mano riaprirebbero accessi tolti dopo il punto. Qui restano validi gli allegati (passo 4).

Solo un tecnico autorizzato, mai dall'hub. Con `F` = file env e `C` = `docker compose -f infrastructure/compose/compose.yaml --env-file F`:

1. Fermare le scritture: `C stop api worker worker-urgente metriche`. Annotare l'ora dell'incidente.
2. Scegliere il punto di recupero (UTC), subito prima dell'errore. Per una perdita fisica: senza argomento si recupera fino all'ultimo WAL archiviato.
3. Database: `C stop db`, `C rm -f db`, eliminare il volume `<progetto>_pgdata` (o usarne uno nuovo), poi `C run --rm --no-deps ripristino "AAAA-MM-GG hh:mm:ss+00"` e `C up -d --wait db`. Attendere `select pg_is_in_recovery()` = `f`, poi `ALTER SYSTEM RESET` di `restore_command`, `recovery_target_time`, `recovery_target_action` e `select pg_reload_conf()`.
4. Verifiche prima di riaprire: conteggi, `pg_policies`, ruoli; allegati con `C run --rm -T backup-oggetti verifica` passando su stdin `copy (select tenant_id, id, stato, sha256 from tec_allegato) to stdout with csv` (come amministratore). Gli allegati "mancanti" possono essere rimozioni legittime successive al punto: vanno segnati come rimossi, non ripubblicati. Se lo storage è perso: `C run --rm backup-oggetti ripristina` e nuova verifica.
5. Outbox e job: il relay ripubblica gli eventi non marcati; i client deduplicano per id e recuperano col cursore (W-ARC-008). Nessun replay manuale.
6. Riattivare `api`, `worker`, `worker-urgente`, `metriche`; controllare `/health/ready`.
7. Misurare RPO (incidente − ultimo dato recuperato) e RTO (indisponibilità − API pronta) e registrarli.

Backup ordinario: `infrastructure/compose/esegui_backup.sh F` (cron giornaliero), che registra l'esito per gli allarmi.

### Evidenze locali, 2026-12-02

Backend 102 passed (3 nuovi test di W-SEC-013). Prova compose: tutte le verifiche PASS, incluso il passo 9. Misura locale con dati sintetici minimi: RPO 1 s (punto scelto subito prima dell'errore logico), RTO 14 s dalla perdita del volume all'API pronta. Non sono valori di produzione: con dati reali l'RTO cresce con la dimensione del database, e per una perdita fisica l'RPO è limitato dall'archivio WAL (archive_timeout 60 s).

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| Prova in staging con misura RPO/RTO su volume rappresentativo | Nessuno staging senza provider (DEC-17, TBD-25) | Staging, prima di M11 |
| Copie cifrate, in area separata SEE, con immutabilità limitata | Servizi del provider (KMS, object lock) | Staging |
| Copia continua degli allegati (versioni/replica) invece della copia giornaliera | Strategia del provider | Staging |
| Registro delle cancellazioni legittime per non farle riapparire dopo un ripristino | Arriva con le funzioni di dominio che cancellano dati | M03+ |
| Riconciliazione della coda offline dell'app dopo un ripristino | App Android | W-ARC-004 / M03 |
| Metrica di ritardo dell'archivio WAL e allarme dedicato | Da aggiungere a `metriche` con un ruolo di sola lettura | M03 |
| Prova di ripristino periodica automatica | Cadenza mensile candidata (INF-026), da pianificare in staging | Staging |

## W-ARC-003 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-003
requisiti: [REQ-ARC-003]
accettazione: [CA-ARC-003-01]
riferimenti:
  - HCM-02 REQ-ARC-003 (React + TypeScript + Vite SPA, tipi da OpenAPI, lazy loading, backend autoritativo, niente SSR)
  - DoR M02 (docs/m01/05_DoR_M02.md r.34: nessuna schermata funzionale prima di M04); piano CI M01 (frontend-static + frontend-unit)
perimetro_scrittura: [frontend/, packages/api-types/, scripts/ci/, scripts/check_*.py, .github/workflows/ci.yml, project/dependencies.toml, docs/m02/, HANDOFF.md]
prove_previste:
  - tipi committati identici a quelli generati ora da backend/openapi.json (il contratto non può divergere)
  - pagina caricata a richiesta in un pezzo separato del bundle
  - 401/403 del backend: accesso negato e nessun dato mostrato; dati mostrati solo come li restituisce il backend
  - client generato contro l'API vera (prova compose passo 10): senza ticket o con ticket falso il backend risponde 401
  - CI: TypeScript strict, test, build; npm audit senza vulnerabilità, firme del registro di ogni pacchetto, licenze di ogni pacchetto
tbd_bloccanti: []
rischi:
  - librerie npm: dirette nel registro con provenienza e Scorecard, indirette controllate dalla CI (scelta proposta al titolare)
  - ESLint non incluso: typescript-eslint dipende oggi da minimatch 10 con una vulnerabilità moderata senza correzione; con la regola "nessuna vulnerabilità nota" non entra. Si aggiunge quando c'è una versione corretta
piano:
  - frontend/: Vite + React 19 + TypeScript 5.9 strict; client openapi-fetch tipizzato; pagina di prova lazy
  - packages/api-types/schema.d.ts generato con openapi-typescript (npm run genera-tipi)
  - registro: ecosistema npm, package.json controllato; check_supply_chain con provenienza npm; check_npm_licenses.py
  - CI: job frontend-checks (Node 22 fissato per SHA-256), Node anche nella prova compose
```

Nessuna libreria UI (MUI ecc.), routing, query o grafici: si scelgono con le prime schermate (M04), quando servono.

### Evidenze locali, 2026-12-02

Hub: tipi strict OK, 5 test unitari passati, build con la pagina in un pezzo separato (`Eventi-*.js`). npm audit: 0 vulnerabilità su 117 pacchetti; licenze: 120 pacchetti, 0 difformità (aggiunte alle ammesse Python-2.0 e BlueOak-1.0.0, permissive OSI). Provenienza npm verificata per le 9 dirette firmate, prova negativa con repository sbagliato rifiutata. Prova compose: tutte le verifiche PASS, incluso il passo 10. `npm audit signatures` non eseguibile qui (proxy dell'ambiente): lo esegue la CI.

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| ESLint con regole React e TypeScript | Vulnerabilità senza correzione nella catena di typescript-eslint | Appena esce una versione corretta |
| Libreria UI, routing, gestione delle query, design system | Nessuna schermata prima di M04 | M04 |
| Login e ticket reali, permessi per ruolo e sede | Account in M03 | M03 |
| Servire la SPA dietro lo stesso dominio dell'API (CSP, intestazioni) | Edge e hosting di staging | Staging |

## W-ARC-004 — piano (hcm-plan)

```yaml
stato: READY
work_key: W-ARC-004
requisiti: [REQ-ARC-004]
accettazione: [CA-ARC-004-01]
riferimenti:
  - HCM-02 REQ-ARC-004 (React Native/TypeScript/Expo, APK autonomo, DB locale cifrato, REST HTTPS, sync offline; Expo Go solo demo; cloud Expo a pagamento non obbligatorio)
  - HCM-05 ARCH-VAL-011 (eventi offline da due dispositivi, ACK persi, duplicati: una sola applicazione per ID, niente sovrascritture silenti)
  - HCM-05 ARCH-VAL-024 (build standalone, cache cifrata, pendenti preservati)
  - DEC-19 (solo Android ora, APK installato direttamente, codice compatibile iOS)
perimetro_scrittura: [mobile/, scripts/ci/, scripts/check_dependency_registry.py, tests/harness/, .github/workflows/ci.yml, project/dependencies.toml, docs/m02/, HANDOFF.md]
prove_previste:
  - coda offline (vitest): ordine, attesa esponenziale limitata, ACK perso con reinvio dello stesso ID e una sola applicazione, due dispositivi con duplicati, conflitto conservato con motivo e mai reinviato da solo, risposta parziale, pendenti dopo riavvio, invii sovrapposti, lotto
  - chiave del DB: 256 bit casuali, solo esadecimale nel PRAGMA (prova negativa con iniezione)
  - CI: TypeScript strict, test, firme e licenze di ogni pacchetto, npm audit; prebuild dal modello fissato; Gradle verificato con SHA-256; SQLCipher attivo e allowBackup=false nel progetto generato; APK release standalone (JS incorporato, senza Expo Go) come artefatto
  - sul telefono del titolare: installazione, apertura del DB cifrato, navigazione, operazioni in coda conservate dopo chiusura dell'app (TBD-23)
tbd_bloccanti: []
rischi:
  - vulnerabilità note negli strumenti di build di Expo (cross-spawn, minimatch, terser, node-forge): correzioni uscite dopo la data limite di 2 settimane. Scelta del titolare (scheda 2026-12-02): "Eccezioni con scadenza". Registro project/npm_audit_eccezioni.toml (5 avvisi, scadenza 2026-12-20), controllo scripts/check_npm_audit.py: avviso nuovo, eccezione scaduta, oltre 31 giorni, su dipendenza diretta o non più necessaria = CI rossa; l'hub web resta senza eccezioni
  - React Navigation senza provenienza npm firmata: registrata con firmata = false
  - il server non ha ancora l'endpoint di sincronizzazione: la coda resta locale fino ai pacchetti funzionali
piano:
  - mobile/: Expo SDK 58, React Native 0.88, TypeScript strict; React Navigation native-stack; expo-sqlite con useSQLCipher; chiave da 256 bit in expo-secure-store (Keystore, solo questo dispositivo); allowBackup=false
  - coda di sincronizzazione in TypeScript puro con archivio iniettato (SQLite cifrato sul telefono, memoria nei test)
  - prebuild.mjs: progetto Android generato dal modello expo-template-bare-minimum fissato nel lockfile
  - registro: voci npm per nome e versione (react 19.3.0 per l'app, 19.3.1 per l'hub), package.json di mobile controllato; licenze 0BSD, Unlicense, CC-BY-4.0 (solo dati) ammesse
  - CI: job android-build con APK come artefatto per 14 giorni
```

### Evidenze, 2026-12-03

CI PR #45 (run [46997930960](https://github.com/simonegaro32-art/hcm/actions/runs/46997930960)): `android-build` verde. Tipi strict, 18 test vitest, firme npm, licenze (511 pacchetti), prebuild dal modello fissato, wrapper e distribuzione Gradle verificati, SQLCipher attivo e `allowBackup=false` nel progetto generato, APK release standalone (SHA-256 `675af7af…53e7`), `check_npm_audit.py` con 5 avvisi coperti da eccezioni a scadenza. Harness 116 test. Prova sul telefono: guida in [Installare_APK_Android.md](Installare_APK_Android.md), NOT_RUN fino alla prova del titolare.

### Prova del titolare, 2026-12-03

Dispositivo: emulatore Android Studio sul Mac del titolare (nessun telefono Android disponibile; vale come dispositivo di prova). APK della PR #50 (run 47098941670, SHA-256 `8ea323c5…470d`). Le 6 prove di [Installare_APK_Android.md](Installare_APK_Android.md) sono andate "esattamente come dice la tabella" (titolare, 13:17). Esito: PASS.

### Difetto trovato dal titolare, 2026-12-03

Prova sull'emulatore Android Studio del titolare (Mac): l'app si apriva con "Database non disponibile: file is not a database". Causa: la migrazione usava `withExclusiveTransactionAsync`, che in expo-sqlite apre una seconda connessione al file **senza** `PRAGMA key`; sul file cifrato la lettura fallisce. La CI costruiva l'APK ma non lo avviava, quindi non poteva accorgersene. Correzione: transazione sulla stessa connessione con la chiave; test che vieta le API che aprono connessioni nuove; prova su emulatore (`scripts/ci/android_emulatore.sh`, da attivare in CI con una PR separata: il primo tentativo non avviava l'emulatore sul runner): avvio, DB cifrato, operazione in coda, riavvio dell'app, operazione ancora presente, file del DB non leggibile come SQLite in chiaro. L'APK contiene ora anche x86_64 per l'emulatore della CI.

Niente mappe Google: servono una chiave e un accordo con Google (TBD-25, decisione del titolare); arrivano con le schermate delle visite.

### Residui attesi

| Parte | Motivo | Quando |
|---|---|---|
| Endpoint di sincronizzazione sul server con deduplica per ID | Arriva con i dati delle visite | M04 e seguenti |
| Chiave di firma vera dell'APK (custodita dal titolare) e aggiornamento firmato con pendenti preservati (ARCH-VAL-024 completo) | Distribuzione ai dispositivi (DEC-19) | Prima dell'uso con operatori |
| Mappe Google | Chiave e termini Google (TBD-25) | Con le schermate delle visite |
| Verifica delle dipendenze Gradle/Maven (checksum per artefatto) | Oggi verificati solo wrapper e distribuzione Gradle | Prima della distribuzione |
| iOS | DEC-19 | Dopo la v1 |
| Aggiornare Expo e togliere le 5 eccezioni npm audit | Correzioni ammesse quando hanno 2 settimane (4-13 dicembre) | Entro il 2026-12-20, altrimenti la CI diventa rossa |
