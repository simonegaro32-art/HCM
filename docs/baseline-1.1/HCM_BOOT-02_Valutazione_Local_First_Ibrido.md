# BOOT-02 — Valutazione e piano operativo Local-first ibrido

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.1-draft · **Data:** 1 dicembre 2026  
**Stato:** strategia approvata dal titolare (ADR-DEV-01); ambiente non validato, H0 NOT_RUN.  
**Sostituisce:** HCM_BOOT-02_Valutazione_Cloud_First.md (29/11/2026), conservato nello storico, non fonte operativa corrente.  
**Riferimenti:** HCM-05 §21, HCM-10 §19, HCM-12 §12, HCM-14 §18, HCM-15 §12, HCM-16 §16.11/16.17.2/16.18, verbale v1.1.

## 1. Decisione e motivazione

Il titolare, dopo la discussione sul proprio MacBook, ha confermato il passaggio da ipotesi Cloud-first a **Local-first ibrido adattivo**. Il Mac è la postazione primaria per authoring e test mirati, sempre entro un confine locale realmente isolato quando operano Claude Code e strumenti agentici; il cloud Anthropic è complementare e GitHub Actions resta la verifica indipendente. Non si acquista ora una VM, un Mac o un abbonamento supplementare. Non si impone l'esecuzione simultanea di tutti i servizi. Se il locale non supera le prove, il percorso locale resta bloccato; un percorso remoto ammesso è il fallback, previa autorizzazione di eventuali costi/permessi. Nessun cambiamento a prodotto, solver, requisiti, ambienti applicativi, provider di produzione o gate di sicurezza.

La decisione è approvata come strategia; non implica approvazione delle condizioni del servizio AI, autorizzazione al trasferimento di codice, ammissione di plugin o successo del collaudo. Il rapporto originario è una verifica documentale autonoma, non il testo integrale di Deep Research. La revisione usa i file originali e l'inventario inviato dall'utente, non una nuova verifica delle offerte commerciali. Le informazioni pubbliche della precedente analisi rimangono riferimenti storici da riconfermare prima dell'attivazione.

## 2. Inventario e blocchi iniziali

| Elemento | Rilevamento comunicato |
|---|---|
| Hardware | MacBook Air M1 2020, 8 GB memoria unificata |
| OS | macOS 26.1 (25B78) |
| Filesystem Data | Size 228 GiB, Used 192 GiB, Avail 6,4 GiB, Capacity 97% |
| Disponibili nel PATH | Git 2.50.1 Apple Git-155, Python 3.12.2, Node.js v24.15.0, npm 11.12.1 |
| Non rilevati nel PATH | brew, gh, docker, docker compose, colima, claude, code |

Non dedurre l'assenza del programma dal solo PATH. Non registrare nome account, numero di serie o altri identificativi hardware personali. I valori sono una fotografia, non una configurazione imposta. Il titolare sta liberando spazio: **non installare strumenti o immagini pesanti finché non viene effettuata una nuova misura**. Target progettuale prudenziale: almeno 30 GiB liberi prima di preparare il runtime, 60 GiB preferibili; verificare riserva effettiva per swap, cache, build e aggiornamenti. Non è un requisito ufficiale e non dimostra sufficienza per Android o test di carico. Non eliminare la demo HomeCare precedente, dati personali o backup per raggiungere il target. La pulizia non è eseguita da questo documento.

## 3. Ripartizione delle attività

| Attività | Default | Fallback/condizione |
|---|---|---|
| Supervisione, editor e gestione umana del runtime | macOS host | Nessun accesso GUI host ai plugin non ammessi |
| Claude Code CLI, Harness e sviluppo quotidiano | Dev Container/VM Linux ARM64 isolato candidato | Cloud ordinario ammesso se locale non idoneo |
| Test unitari e piccoli solver | Locale isolato | CI/remoto se pressione memoria o tempi elevati |
| DB, API, broker e worker | Profili Compose selettivi, host autorizzato avvia i servizi | CI per prove complete e riproducibili |
| Attività parallele, task a Mac spento | Cloud Anthropic, su branch separato | VM/Codespaces solo se necessario e autorizzato |
| Test di isolamento, integrazione, sicurezza e build | GitHub Actions | Runner dedicato autorizzato se necessario; gate non aggirabili |
| Benchmark matematici intensivi | CI o ambiente remoto stabile, controllato | Non assimilare VM/CI variabili a produzione |
| Android | Dispositivo fisico e Mac per debug mirato | Build CI; evitare emulatore locale pesante, nessun EAS cloud obbligatorio |
| Staging e produzione | Infrastruttura separata, non decisa qui | Produzione e backup SEE secondo HCM-04/10; nessun accesso dagli agenti |

Claude CLI locale non esegue il modello AI localmente. Il luogo degli strumenti non determina da solo token o prezzo. Persistenza e log selettivi possono ridurre overhead; il benchmark misura, non presume, il vantaggio. Remote Control di una sessione locale non permette di continuare il processo quando il Mac è spento. Il cloud Anthropic può eseguire task remoti entro limiti effettivi del servizio, non garantisce continuità H24.

## 4. Alternative e scelta del runtime

| Alternativa | Posizione | Condizioni |
|---|---|---|
| Dev Container/VM locale leggera | Candidato di default | ARM64, non root, confine OS, profili selettivi; prova risorse, volumi, rete e licenze |
| macOS nativo non isolato | Escluso per esecuzione agentica | Host riservato a supervisione e operazioni umane autorizzate |
| Anthropic Cloud ordinario | Complementare / fallback | Compatibilità di ciascun elemento Harness, termini e permessi; non usare Projects se omette controlli |
| GitHub Codespaces/VM Linux | Fallback eventuale | Solo dopo prova di necessità, preventivo, approvazione e audit |
| GitHub Actions | Obbligatorio per gate | CI non è l'ambiente interattivo principale; runner a minimo privilegio |

Valutare Colima, Docker Desktop o altro runtime compatibile solo dopo nuova misura di disco, verifica licenze e documentazione corrente. Nessun runtime è già selezionato. Limiti RAM/CPU da determinare con misure; evitare di assegnare tutta la memoria alla VM. Usare immagini ARM64 native dove disponibili; provare compatibilità x86_64 in CI/cloud, non ricorrere automaticamente a emulazione. Compose versionato con profili di sviluppo; i test integrati restano completi. Nessun socket Docker host montato nell'ambiente Claude, nessun privilegio elevato; l'host autorizzato avvia servizi o si usa una soluzione isolata verificata. Non montare home, SSH agent, keychain, credenziali reali o backup. Per plugin non ammessi usare ambiente sacrificabile privo di sorgente reale, con egress limitato e canary sintetici.

## 5. Sicurezza e governance

Manteniamo tutti i controlli HCM-04 e HCM-16: repository privato, policy e workflow protetti, approvazione umana, Git worktree per scritture concorrenti nello stesso ambiente, branch e risorse di test distinti, ammissione PA-01–10 per ciascuna piattaforma. Nessun dato reale dei pazienti o segreto produttivo, neppure nei prompt/log/issue. La riservatezza del codice e le condizioni del fornitore valgono anche per Claude locale; verificare retention, training, contratti, trasferimenti e account prima di inviare codice reale. Il confinamento locale non sostituisce la verifica dei flussi verso il modello.

Il modello e gli hook non sono barriere di sicurezza. RLS su PostgreSQL reale, test positivi/negativi, ruolo applicativo senza bypass, isolamento job, WS, storage e pool, controlli obbligatori CI e protezione degli stessi test. Riprodurre il gate negativo introducendo un difetto deliberato solo su branch sintetico e poi rimuoverlo. Nessun accesso agli account personali o produzione, nessun merge/release automatico. H0 precede M01 e non sostituisce i controlli applicativi delle milestone M02/M03.

## 6. Compatibilità strumenti e handoff

I quattro specialisti, cinque plugin candidati e sei skills HCM restano quelli di HCM-16. CLI locale persistente non significa ammissione automatica; ogni componente viene verificato prima di attivarlo. Per il cloud verificare separatamente caricamento di AGENTS/CLAUDE, rules scoped, subagent, hooks, LSP, plugin, MCP, CLI e worktree. Il report 29/11 documentava potenziali limiti del caricamento plugin e della modalità Projects: riconfermare nella versione effettiva e non assegnare task che richiedono controlli mancanti. Nessun MCP/EAS obbligatorio. I fallback non possono indebolire i controlli. Non adottare indiscriminatamente Superpowers o altri strumenti sperimentali.

Per spostare un task tra Mac e cloud, registrare W/REQ, commit/branch, perimetro, versione baseline/Harness, stato e test, dipendenze/fixture, problemi aperti. Iniziare da clone pulito e setup dichiarato; non copiare home, credenziali o database. Usare PR/CI per il ritorno, non sovrascrivere worktree locali. Le evidenze sono versionate e conservate con retention adeguata; nessun risultato è attestato sulla sola base della risposta AI.

## 7. POC — piano aggiornato, repository sintetico

Usare un repo privato di laboratorio separato, con due tenant fittizi, due sedi ciascuno, PostgreSQL reale, un'API minimale, broker e worker, piccola istanza OR-Tools, UI e build Android di prova. Il repo non è il prodotto. Nessun accesso al monorepo reale prima delle prove e delle autorizzazioni richieste. Configurazioni e installazioni saranno derivate dalle versioni e fonti correnti al momento del bootstrap; nessun comando installato o eseguito qui.

### 7.1 Prove esistenti POC-01–20 (identificativi preservati)

| ID | Prova | Evidenza e criterio di accettazione | Priorità |
|---|---|---|---|
| POC-01 | Account e piano | Verifica condizioni Claude CLI/cloud e GitHub, extra controllato, nessun costo implicito | Bloccante per ambiente attivato |
| POC-02 | Collegamento repository | Clone lab autorizzato locale e, se usato, cloud; scope circoscritto, altri repo non accessibili | Bloccante |
| POC-03 | Risorse runtime | CPU/RAM/disco/architettura/pressione memoria, toolchain e limiti registrati per locale e remoto | Dimensionamento e blocco se insufficiente |
| POC-04 | Setup riproducibile | Due ambienti freschi dallo stesso commit e lockfile; versioni e test equivalenti ove compatibili; annotare architettura | Bloccante |
| POC-05 | Compose | PostgreSQL, RabbitMQ e servizio FastAPI raggiungibili solo sulla rete di test; health check e teardown corretti | Bloccante nel percorso complessivo; CI alternativa ammessa |
| POC-06 | RLS | A legge/scrive solo dati A, B solo B; tentativi cross-tenant negati; controlli sul ruolo DB e pooling | Bloccante in CI |
| POC-07 | Gate negativo | In branch di test rimuovere deliberatamente una policy RLS o introdurre bug di autorizzazione; test fallisce e merge impossibile. Ripristinare branch | Bloccante |
| POC-08 | Queue | Job di test Celery attraversa RabbitMQ, retry non produce effetto duplicato, tenant esplicito | Bloccante nel percorso complessivo |
| POC-09 | Solver | Micro-istanza OR-Tools risolta e validata con controllo indipendente; caso infeasible e timeout distinti | Bloccante nel percorso complessivo |
| POC-10 | Web | Build TS e test browser headless con flusso sintetico, screenshot senza dati reali | Bloccante nel percorso complessivo |
| POC-11 | Istruzioni Harness | AGENTS.md importato, rules scoped, skill e ciascun subagent disponibile nell’ambiente selezionato; verificare anche cloud se attivato | Bloccante per HCM-16 |
| POC-12 | Hooks | Canary in ogni ambiente che li usa; operazione non autorizzata negata, CI efficace anche se hook assente | Bloccante |
| POC-13 | Parallelismo e handoff | Worktree/branch separati nel medesimo ambiente, branch distinti tra ambienti; conflitto intenzionale integrato senza perdita via PR | Bloccante |
| POC-14 | Permessi e rete | Canary file/egress bloccato; no account personali, produzione, socket host o token ampi; prova separata per ogni ambiente attivato | Bloccante |
| POC-15 | Controllo CI | Push diretto e merge senza gate negati; workflow non modificabile senza revisione autorizzata | Bloccante |
| POC-16 | Persistenza | Checkpoint Git, ricostruzione da clone pulito, ripresa dopo stop locale o VM scaduta; fixture rigenerabili | Bloccante |
| POC-17 | Mac spento | Task sintetico cloud avviato, Mac spento/disconnesso; verificare da altro dispositivo commit e stato. Non usare Remote Control locale | Bloccante per dichiarare operativo il percorso a Mac spento; se non attivato documentare rinuncia temporanea, non blocca il locale |
| POC-18 | Mobile | Build Android di debug con modulo nativo/SQLite cifrato di prova; installazione su dispositivo fisico, test offline/reconnect | Bloccante prima della relativa fase tecnica |
| POC-19 | Plugin singoli | Ammissione HCM-16 PA-01–10 per piattaforma, versione, prova funzionale, egress e rimozione; facoltativi non ammessi disattivi | Condizionale per ciascun plugin |
| POC-20 | Costi e durata | Quota AI, token se disponibili, minuti CI, setup/test, RAM/swap/disco, errori; nessuna spesa non autorizzata | Bloccante prima dell’estensione |

### 7.2 Prove locali supplementari

| ID | Prova | Criterio di accettazione | Passo |
|---|---|---|---|
| LPOC-01 | Spazio dopo pulizia | Nuovo output df e valutazione riserva, target prudenziale iniziale ≥30 GiB; nessuna installazione pesante se insufficiente | BOOT-02.1 |
| LPOC-02 | Confine OS e runtime | Canary fuori workspace non leggibile; utente non root, niente mount personali/socket Docker/SSH, egress autorizzato, nessuna credenziale reale | BOOT-02.2, prima di plugin |
| LPOC-03 | Risorse leggere | Un profilo minimo con CLI/toolchain e test ripetibili; pressione memoria e disco accettabili, nessuna degradazione grave; budget esplicito dopo misura | BOOT-02/03 |
| LPOC-04 | Profili Compose | DB e servizi selettivi avviati da meccanismo autorizzato; salute, teardown, volumi sintetici distinti; stack completo coperto in CI | BOOT-02/09 |
| LPOC-05 | Portabilità ARM64/x86_64 | Stesso commit e lockfile su locale e CI/remoto, test funzionali equivalenti, differenze documentate e moduli nativi validati | BOOT-03/09, Android in fase pertinente |
| LPOC-06 | Handoff locale/cloud | Branch e scope, checkpoint, PR, CI, niente conflitti silenziosi o copia segreti; stato riprendibile dopo arresto | BOOT-08 |

Tutti i 26 casi restano NOT_RUN (inventario diagnostico iniziale raccolto ma non equivale a POC-03 completo o LPOC-01). Usare PASS/FAIL/BLOCKED/NOT_RUN con output reali, commit, run ID, log redatti, limiti e motivazione. Le prove che richiedono installazione/CI/Harness si chiudono nei passi BOOT-03–09, non impediscono di predisporre prima il confine BOOT-02. Le prove Android complete si eseguono prima della relativa fase tecnica secondo HCM-14/16; le eventuali non applicabilità sono esplicite e non equivalgono a PASS. Nessuna prova negativa viene effettuata con dati reali.

## 8. Go/no-go e fallback

| Condizione | GO | NO-GO |
|---|---|---|
| Spazio locale | Riserva verificata | Nessuna installazione pesante; liberare spazio o valutare remoto |
| Isolamento | Canary, egress, accessi e permessi dimostrati | Non eseguire strumenti agentici in ambiente non isolato |
| Condizioni e costi | Codice/termini, quota, eventuale spesa autorizzati | Nessun upload reale o consumo aggiuntivo non autorizzato |
| Compatibilità | Task e test riproducibili; plugin ammessi o fallback equivalente | Disabilitare componenti opzionali, non ridurre sicurezza |
| Git e CI | Required checks non aggirabili e prova negativa | Non avviare sviluppo prodotto |
| Capacità | Carichi leggeri sostenibili e prove complete coperte da CI/remoto | Trasferire workload; non saltare prove |
| Continuità | Checkpoint, handoff e POC-17 se si dichiara cloud autonomo | Non promettere lavoro a Mac spento finché non provato |
| H0 | Evidenze, responsabilità e approvazione registrate | M01 non avviata |

La scelta ibrida resta valida anche se singoli compiti sono eseguiti interamente in remoto. Qualsiasi fallback che richieda nuova spesa, accessi o cambio contrattuale va approvato. I risultati prestazionali non sono compensazione di fallimenti di sicurezza.

## 9. Costi e benchmark

Nessun nuovo canone autorizzato; Mac già posseduto, costi locali di energia/spazio/tempo non quantificati. Claude locale e cloud usano il modello remoto; non garantiscono minori token. Verificare quota Claude, tariffe, trattamento del codice, condizioni della licenza runtime e disponibilità di protezioni del repo privato sul piano GitHub effettivo. Il vecchio report contiene prezzi indicativi del 29/11, non riportati come prezzi correnti: verificarli prima di qualsiasi acquisto. VM/Codespaces solo in caso di necessità documentata. CI con budget, timeout e retention, senza compromettere required checks.

Benchmark HCM-16: A/B 16 task × 3 repliche × 2 configurazioni = 96 esecuzioni pianificate, C eventuale; budget da autorizzare. Non confondere il confronto di Harness con un confronto di ambiente: quest'ultimo separato, modello/effort, commit/task/fixture e profilo strumenti costanti per quanto possibile, almeno tre repliche, mediana e dispersione, cache warm/cold esplicitata. Qualità e sicurezza prima dell'efficienza; token, costo/quota, tempo, interventi umani separati. Se metrica indisponibile segnare non misurabile; nessun risparmio stimato senza misure. Benchmark OR-Tools distinti con risorse, architettura, CPU/thread, concorrenza e seed dichiarati; nessun SLA dedotto da M1 o runner variabili.

## 10. Sequenza immediata

1. L'utente libera spazio e invia nuovo output `df -h /System/Volumes/Data`. Verificare capacità residua e inventario, senza eliminare la demo.
2. Scegliere runtime locale e versione da fonti correnti, licenze e risorse; predisporre isolamento e rete, prova canary prima di qualsiasi plugin. Se non idoneo, valutare fallback.
3. BOOT-03–04: toolchain/Claude e repo lab con credenziali minime; verifica condizioni contrattuali e approvazioni necessarie, CI protetta.
4. BOOT-05–09: configurare Harness, prove POC pertinenti, ammissione strumenti per ambiente, worktree e handoff, gate negativo CI.
5. BOOT-10–11: benchmark replicato, verifiche finali, limiti e autorizzazione H0. Solo dopo M01.

La liberazione di spazio è in carico all'utente. Non sono stati eseguiti installazioni, comandi sul Mac, creazioni repository, acquisti, configurazioni o test software. L'utente ha approvato la strategia e la revisione documentale, non spese o privilegi aggiuntivi. La baseline rimane candidata, revisione semantica integrale e fonti originali ancora da validare.

## 11. Fonti e storico

Fonte diretta della decisione e dell'inventario: conversazione del 1 dicembre 2026, screenshot hardware e output Terminale comunicati dal titolare. Le fonti documentali sono i 16 HCM canonici della baseline 1.1 e il precedente rapporto BOOT-02 Cloud-first, conservato in archivio. I riferimenti pubblici riportati qui sotto provengono dal rapporto precedente; non sono stati riconfermati in questa revisione interna. Utilizzarli per la verifica operativa della release/condizioni correnti, non come prova di compatibilità già ottenuta.

| ID | Fonte | Oggetto |
|---|---|---|
| S1 | [Anthropic — Use Claude Code in the cloud](https://code.claude.com/docs/en/claude-code-on-the-web) | Sessioni, GitHub, limiti, sicurezza, continuità |
| S2 | [Anthropic — Configure cloud environments](https://code.claude.com/docs/en/cloud-environments) | Toolchain, risorse, Compose, setup, configurazioni, rete |
| S3 | [Anthropic — Projects](https://code.claude.com/docs/en/claude-projects) | Limiti specifici dei thread |
| S4 | [Anthropic — Claude Security](https://code.claude.com/docs/en/claude-security) | Scansione di sicurezza; disponibilità da riconfermare |
| S5 | [Anthropic — Training, offerte commerciali](https://privacy.claude.com/en/articles/7996868-is-my-data-used-for-model-training) | Trattamento commerciale e feedback |
| S6 | [Anthropic — Training, offerte consumer](https://privacy.claude.com/en/articles/10023580-is-my-data-used-for-model-training) | Impostazioni ed eccezioni |
| S7 | [Anthropic — Data usage](https://code.claude.com/docs/en/data-usage) e [retention consumer](https://privacy.claude.com/en/articles/10023548-how-long-do-you-store-my-data) | Conservazione e trattamento |
| S8 | [GitHub — PostgreSQL service containers](https://docs.github.com/en/actions/tutorials/use-containerized-services/create-postgresql-service-containers) | Test DB reale in CI |
| S9 | [Expo — Local app development](https://docs.expo.dev/guides/local-app-development/) e [local release builds](https://docs.expo.dev/guides/local-app-production/) | Android e build senza EAS obbligatorio |
| S10 | [GitHub — About protected branches](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches) | Protezioni e piani privati |
| S11 | [Anthropic — Pricing USD](https://claude.com/pricing?currency=USD) | Piani e tariffe |
| S12 | [GitHub — Actions runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing) e [Billing and usage](https://docs.github.com/en/actions/concepts/billing-and-usage) | Costi CI |
| S13 | [GitHub — Codespaces billing](https://docs.github.com/en/billing/concepts/product-billing/github-codespaces) | Compute e storage |

**Esito:** scelta Local-first ibrida approvata; BOOT-02 ancora in corso, LPOC-01 prossimo controllo; H0 NOT_RUN.
