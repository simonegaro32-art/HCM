# HCM-10 — Infrastruttura e deployment

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft.2  
**Data:** 1 dicembre 2026  
**Stato:** specifica infrastrutturale preliminare; non autorizza la messa in produzione  
**Destinatari:** responsabili del progetto, sviluppatori, amministratori tecnici e agenti AI autorizzati

## 1. Scopo, fonti e autorità

Il documento definisce l'organizzazione degli ambienti, la distribuzione dei componenti, i controlli operativi, la protezione delle copie, il processo di rilascio, il dimensionamento e la continuità del servizio. È il riferimento infrastrutturale per le future attività implementative e per HCM-14 (testing), HCM-15 (roadmap) e HCM-16 (Agent Harness). Non contiene configurazioni eseguibili né credenziali, non acquista risorse e non modifica il repository.

Fonti direttamente consultate nella sessione: HCM-01, HCM-02 v1.0.0-draft.2, HCM-03–09. Per i requisiti normativi prevale HCM-02, per le regole operative HCM-03, per autorizzazioni e sicurezza HCM-04; HCM-05 definisce i confini architetturali, HCM-06 la qualità e i limiti del motore, HCM-07 le garanzie di persistenza, HCM-08 i contratti e HCM-09 i comportamenti osservabili nelle interfacce. In caso di conflitto non risolvere modificando tacitamente una funzionalità.

Convenzioni: **V** = vincolo consolidato; **D** = formalizzazione ingegneristica adottata in bozza, verificabile e reversibile; **TBD** = decisione o parametro non ancora chiuso. Gli ID INF-xxx sono identificativi documentali nuovi, non scelte aziendali indipendenti. I riferimenti a requisiti usano gli ID HCM-02. Le proposte tecniche non costituiscono prezzi, SLA, licenze o risultati di test verificati. Non vengono indicati SKU, versioni, quote o prezzi attuali di provider: tali dati andranno controllati al momento della selezione.

## 2. Principi e confini

**INF-001 (V) — Completezza funzionale prima del dimensionamento definitivo.** L'infrastruttura iniziale deve sostenere tutte le funzionalità approvate; è possibile rimandare l'investimento in capacità definitiva, non l'isolamento multi-tenant, la sincronizzazione, i worker, il controllo dei conflitti, le copie o la sicurezza. Non usare l'etichetta MVP per giustificare la rimozione di funzionalità. Non adottare Kubernetes, microservizi generalizzati o failover automatico iniziale; restano possibili estensioni future previa valutazione. Nessuna licenza solver a pagamento. REQ-ARC-001, REQ-ARC-006, REQ-ARC-013, REQ-CFG-006.

**INF-002 (V/D) — Autorità e isolamento.** PostgreSQL è la fonte autorevole; nessuna cache, coda, replica di lettura o dispositivo offline può confermare una visita in sua vece. Tenant ID, RLS e autorizzazioni applicative sono obbligatori anche per worker, export, storage, ricerca, eventi e ripristini. L'infrastruttura è condivisibile; la visibilità tra tenant non lo è. La Direzione aziendale e il gestore piattaforma non acquisiscono per il solo ruolo accesso a DB, host, log tecnici o segreti. REQ-ARC-005, REQ-ARC-017, REQ-SEC-001, REQ-SEC-014.

**INF-003 (V) — Localizzazione e dati.** Infrastruttura centrale e backup nello SEE; l'Italia non è vincolante. Trattare servizi esterni e loro subprocessori, accessi di supporto, trasferimenti e chiavi secondo HCM-04. Non equivale a imporre che ogni servizio esterno sia necessariamente ospitato nello SEE. Non introdurre dati clinici; pazienti e indirizzi sono comunque dati personali e il contesto assistenziale richiede particolare cautela. Vietare dati reali in dev/staging salvo dati effettivamente anonimizzati secondo procedura verificata. GPS veicolare subordinato ai gate giuridici e tecnici; no GPS telefonico continuo, no storico completo di posizioni. REQ-SEC-010, REQ-SEC-016.

## 3. Ambienti e promozione degli artefatti

**INF-004 (V/D) — Tre ambienti separati.** La separazione è di identità, credenziali, dati e risorse, non solo un nome nel file di configurazione.

| Oggetto | Dev | Staging | Produzione |
|---|---|---|---|
| Obiettivo | Sviluppo e prove riproducibili | Validazione integrata e pre-release | Servizio operativo |
| Dati | Sintetici, seed riproducibili | Sintetici rappresentativi o realmente anonimizzati | Dati reali autorizzati |
| DB, broker, storage | Separati | Separati | Separati e protetti |
| Identità e segreti | Credenziali limitate | Distinte, privilegi minimi | Distinte, accesso strettamente controllato |
| Integrazioni | Mock di default, test mirati | Progetti/credenziali di test | Account e restrizioni di produzione |
| Android | APK firmato dev, ID dedicato | APK firmato staging, ID dedicato | AAB, Play App Signing |
| Telemetria | Diagnostica con redazione | Metriche e prove di allarme | Metriche, alert e retention approvati |
| Accesso | Team autorizzato | Team e utenti di collaudo | Utenti operativi e tecnici autorizzati |
| Copie e restore | Dataset rigenerabile | Prove con dati non reali | Copie isolate e procedura DR |

Il restore tecnico di una copia di produzione va eseguito in un perimetro di recovery protetto **di produzione**, isolato da staging/dev ordinari, con controlli e conservazione equivalenti. Per prove ripetibili ordinarie usare dataset sintetici. Nessuna sincronizzazione automatica prod→staging. Gli stessi artefatti OCI verificati sono promossi per digest; configurazioni e segreti sono esterni. Differenze inevitabili di capacità e servizi devono essere elencate nella prova pre-produzione. Per Android le build differiscono per configurazione e ID; verificare anche la variante di produzione, non assumere identità del binario staging. REQ-SEC-015, REQ-ARC-013, REQ-ARC-014, REQ-ARC-015, REQ-ARC-019.

## 4. Topologia e collocazione fisica

**INF-005 (D) — Topologia logica di riferimento.** I componenti possono essere collocati sullo stesso host o su servizi differenti se rispettano isolamento, disponibilità e prestazioni misurate. Nessuna equivalenza fra un container e una macchina virtuale. L'edge serve l'hub e instrada API e WebSocket; il traffico verso DB e broker resta privato. Accessi S3 autorizzati possono usare URL firmati circoscritti e temporanei, non rendere pubblico il bucket.

```mermaid
flowchart TD
  U[Hub web / App Android] -->|HTTPS e WSS| E[Reverse proxy / TLS]
  E --> WEB[Hub SPA]
  E --> API[FastAPI]
  API --> DB[(PostgreSQL + RLS)]
  API --> MQ[RabbitMQ]
  API --> OS[(Object Storage)]
  DB --> PUB[Publisher outbox]
  PUB --> MQ
  MQ --> W1[Worker P1 riservati]
  MQ --> W2[Worker P2 e P3]
  MQ --> W4[Worker P4]
  MQ --> WT[Worker tecnici e notifiche]
  W1 --> DB
  W2 --> DB
  W4 --> DB
  WT --> DB
  WT --> OS
  API --> EXT[Adattatori esterni]
  W1 --> EXT
  W2 --> EXT
  WT --> EXT
  API -. telemetria .-> OBS[Stack osservabilita]
  DB --> B[(Backup isolati)]
  OS --> B
```

Il diagramma rappresenta dipendenze, non esposizione pubblica, numero repliche o routing fisico. I provider client (Maps SDK e FCM, dove necessario) possono comunicare direttamente con l'app tramite le modalità approvate da HCM-08. Gli accessi diretti non devono trasmettere dati eccedenti il servizio necessario. Il gestore telemetria non riceve payload completi.

| Componente | Collocazione iniziale da valutare | Persistenza/condizioni |
|---|---|---|
| Edge + hub | Container, reverse proxy Nginx candidato | Artefatti immutabili; TLS e cache asset versionati |
| FastAPI | Container separabile | Stateless rispetto a dati autorevoli; sessioni e contesto condivisibili in sicurezza |
| PostgreSQL | Servizio gestito o istanza dedicata conforme | Volumi persistenti, WAL/PITR, RLS, backup e chiavi |
| RabbitMQ | Container/servizio privato | Configurazione e code durevoli; ripristino attraverso stato job/outbox |
| Worker P1 | Pool dedicato | Riserva CPU, RAM e accessi DB; timeout e limiti |
| Worker P2/P3 | Pool ordinario e pianificato | Risorse limitate, separabili in base alle misure |
| Worker P4 | Pool report/export | Concorrenza bassa, limiti query e storage temporaneo |
| Worker tecnici | Outbox, notifiche, scansione, OCR, retention | Protezione delle funzioni critiche; OCR non deve bloccare revoche |
| Object storage | S3-compatible gestito o servizio conforme | Oggetti, quarantena, retention, accessi firmati, recovery coerente |
| Scheduler periodico | Processo coordinato | Una responsabilità logica per schedule, dedup anche dopo crash |
| Telemetria | Stack separabile e limitato | Retention, accesso tecnico, backup delle configurazioni |
| Traccar | Candidato, servizio isolato | Gate legale, configurazione minimizzata, nessuna traccia completa |

REQ-ARC-001, REQ-ARC-007, REQ-ARC-008, REQ-ARC-010, REQ-ARC-012, REQ-ARC-013, REQ-ARC-016.

## 5. Containerizzazione e configurazione

**INF-006 (V/D) — Docker Compose e immagini OCI.** Descrittori Compose versionati in `infrastructure/`; configurazione comune più override di ambiente non contenenti segreti. Build multistage se utile, immagini di base fissate a versioni/digest verificati; utente non root ove tecnicamente possibile, filesystem read-only dove compatibile, capabilities minime, nessun accesso al socket Docker da runtime applicativo, nessuna modalità privileged non giustificata. Health check, limiti CPU/RAM/PID e logging bounded. I dati persistenti non risiedono nel layer scrivibile del container. Non esporre PostgreSQL, broker management, Grafana o endpoint tecnici all'internet pubblico. L'eventuale uso di Docker Desktop è una scelta locale, non un vincolo di sviluppo o licenza del progetto. Valutare strumenti/servizi e licenze effettive prima dell'acquisto. REQ-ARC-013, REQ-SEC-014, REQ-SEC-015.

**INF-007 (D) — Configurazione riproducibile.** Inventario di variabili e segreti con tipo, obbligatorietà, ambito, consumer e rotazione; valori sensibili esclusivamente in Secret Manager o meccanismo protetto equivalente da valutare in locale. Non usare segreti reali in `.env.example`, output CI, immagini, log o istruzioni Claude. Validazione all'avvio, configurazione mancante esplicita, fail-closed per dipendenze di sicurezza. Separare configurazione infrastrutturale da parametri azienda/sede gestiti nell'app (HCM-03). Non permettere all'utente ordinario di cambiare timeout globali, chiavi o RLS. Ogni rollout è associato a versione, digest, revisione schema e configurazione non segreta. REQ-SEC-014, REQ-ARC-014, REQ-CFG-002, REQ-CFG-003.

**INF-008 (D) — Avvio e arresto.** Health di processo distinto da readiness per dipendenze necessarie. Non dichiarare unhealthy l'intero backend per guasto di un provider non essenziale. Avvio: controllare segreti, rete, DB e schema atteso; migrazioni esplicite eseguite da processo autorizzato; avviare API e worker; verificare disponibilità e recovery di job/outbox; rendere raggiungibile il traffico solo quando il servizio è pronto. Arresto: cessare accettazione di nuovi carichi, drain per API e worker entro limite controllato, persistendo/reconciliando lavoro interrotto; assicurare che riconnessioni WebSocket e code offline recuperino i dati. Un restart non è una strategia di recovery. In caso di errore di migrazione non avviare repliche incompatibili. REQ-ARC-007, REQ-ARC-008, REQ-ARC-013, REQ-ARC-014, REQ-ARC-017.

## 6. Rete, identità tecnica e protezione degli ingressi

**INF-009 (D) — Segmentazione.** L'edge espone solo HTTPS/WSS necessari; reti private separate logicamente per applicazioni/dati/management, policy deny-by-default per ingressi amministrativi. DNS, certificati e rinnovo automatico monitorato; hostname definitivi TBD. Accesso tecnico tramite canale protetto (VPN/bastion o equivalente candidato), account individuali, privilegi limitati, audit, accessi eccezionali autorizzati. Non confondere gli utenti della Direzione con amministratori di infrastruttura. Accesso remoto DB per manutenzione solo controllato, mai porte pubbliche per comodità. Controllare TLS sia ai bordi sia sulle connessioni interne in funzione della topologia e del rischio, evitando plaintext su reti non fidate. Verificare limiti body, timeout, headers, origini WebSocket, rate limit e protezioni anti-CSRF/replay previste da HCM-08. Non bloccare WebSocket legittimi per timeout proxy incompatibili. REQ-SEC-012, REQ-SEC-014, REQ-ARC-008, REQ-ARC-013.

**INF-010 (V/D) — IAM e chiavi.** Ruoli tecnici distinti per deploy, migrazioni, runtime API, worker, outbox, scanner/OCR, backup, restore e monitoraggio, da accorpare solo se il minimo privilegio resta dimostrabile. Il runtime non possiede privilegi DDL o bypass RLS; il migrator non è usato dalle richieste utente. Il contesto tenant è impostato e verificato per transazione; nessun ruolo runtime con privilegi superuser, proprietario delle tabelle protette o BYPASSRLS non controllato. Identità workload e credenziali temporanee dove il provider lo consente. KMS/Secret Manager, cifratura DB, oggetti, copie, TLS e chiavi recuperabili; audit e rotazione provata. Nessuna crittografia proprietaria. Non imporre chiavi per tenant o cifratura applicativa universale senza giustificazione di rischio. 2FA opzionale degli utenti del gestionale resta la decisione HCM-04; protezioni rafforzate degli account infrastrutturali privilegiati sono distinte e dovranno essere formalizzate nel piano IAM. REQ-SEC-003, REQ-SEC-009, REQ-SEC-013, REQ-SEC-014, REQ-ARC-005, REQ-ARC-017.

## 7. Database, storage, backup di configurazione e cache

**INF-011 (V/D) — PostgreSQL.** Servizio con dati e WAL persistenti, pool dimensionato per API, worker, publisher e manutenzione, timeouts e query limitate per categoria. Misurare connessioni attive, code pool, locks, deadlock, durata transazioni, crescita, vacuum e latenze I/O. Indici secondo HCM-07; testare migrazioni, RLS ed exclusion constraints su PostgreSQL effettivo, non sostituto SQLite. Il DB deve respingere doppie assegnazioni concorrenti, anche con repliche API. Verificare compatibilità del pooling con contesto transazionale RLS; PgBouncer è candidato, non necessario a priori. Replica read-only solo se misure giustificano e con evidenza di freschezza; mai fonte di conferma. Non eseguire backup/migrazioni pesanti contemporaneamente ai picchi senza verifica. REQ-ARC-005, REQ-ARC-011, REQ-ARC-017, REQ-SEC-013.

**INF-012 (V/D) — Object storage e ricerca.** Bucket privati separati per ambiente; isolamento tenant mediante policy, metadati DB e autorizzazione per oggetto. Quarantena, scansione malware e controlli MIME/formato prima della pubblicazione; preview e OCR solo in processi con privilegi circoscritti. Non indicizzare contenuti prima della validazione; invalidare l'indice con revoca/cancellazione. Limitare spazio e durata degli export temporanei, upload incompleti e orfani; non eliminare riferimenti validi senza riconciliazione DB. Versioning e policy di copie non devono rendere inefficace la retention; determinare la gestione di versioni non correnti, legal hold e cancellazioni con HCM-04. Accesso mediante link firmati a scadenza breve da calibrare; riconoscere che un URL già emesso può restare utilizzabile entro scadenza, valutare download via proxy quando la revoca immediata è essenziale. REQ-ARC-010, REQ-SEC-008, REQ-SEC-014.

**INF-013 (V/D) — Cache e dati derivati.** TanStack Query e cache locali selective secondo HCM-05; Valkey solo dopo evidenza di beneficio. Chiavi comprendono tenant/scope/versione e dati rilevanti, invalidazione su commit/revoca, limiti dimensione e TTL. Nessuna cache condivisa con dati personali senza isolamento verificato. Cache provider solo secondo termini e necessità, con validità e contesto temporale; assenza di stima valida impedisce la conferma dipendente. Cache non è copia di sicurezza né autorità. Testare che la sua indisponibilità degradi le prestazioni ma non aggiri i vincoli. REQ-ARC-011, REQ-OPT-016, REQ-ARC-017.

## 8. Code, scheduling, priorità e scalabilità

**INF-014 (V/D) — RabbitMQ, Celery e capacità riservata.** Separare i pool logici e limitare le risorse dei carichi lunghi. La priorità della coda da sola non interrompe un job in esecuzione. Il numero di processi e i thread del solver devono rispettare CPU/RAM effettivamente disponibili; evitare oversubscription. Limitare prefetch e concorrenza per non prenotare intere code su un worker. DB conserva lo stato autorevole dei job; outbox, conferme di pubblicazione, ack, idempotenza e retry limitati con backoff. Distinguere input obsoleto, revoca, errore tecnico, timeout con/senza incumbent e infeasibilità provata. Una proposta del worker non scrive autonomamente una conferma. REQ-ARC-007, REQ-ARC-018, REQ-ARC-017.

| Classe | Pool logico | Protezione e verifica |
|---|---|---|
| P1 | Urgenze, assenze, guasti significativi | Riserva effettiva CPU/RAM/connessioni; p95 end-to-end con P4 saturo |
| P2 | Slot e ripianificazione ordinaria | Concorrenza controllata; disponibilità minima anche sotto P1 |
| P3 | Import, controlli, ricorrenze | Scaglionamento e dedup; non occupa riserva urgente |
| P4 | Report, export, statistiche su richiesta | Limiti query, CPU, RAM, I/O; no calcolo continuo |
| Tecnici | Outbox, notifiche, revoche, OCR, scansione, retention | Separare operazioni tempestive da batch; nessuna nuova priorità aziendale |

**INF-015 (D) — Attività periodiche e carico multi-tenant.** Un solo scheduler logico oppure lock/lease e dedup persistente; chiave di esecuzione per tipo, finestra, azienda/sede e revisione pertinente. Orario locale della sede e gestione DST esplicita; controlli D-1 e pre-giornata non dipendono da presenza amministrativi. Retry pending e pulizia/retention separati dalle conferme; niente replica di scheduler che duplichi attività. Fairness tra tenant con limiti concorrenti e monitoraggio età job; capacità minima delle classi ordinarie e nessuna starvation indefinita. La revoca di account/tenant è verificata prima di esecuzione e pubblicazione. Chat urgente resta flusso distinto dalle priorità del solver. REQ-ARC-007, REQ-ARC-020, REQ-CFG-009.

**INF-016 (D) — Scalare per evidenza.** Prima ottimizzare query, chiamate provider e strategia algoritmica; poi separare pool saturi o aumentare capacità indipendentemente da API. La scalabilità orizzontale richiede fan-out WebSocket, context RLS e gestione condivisa sessioni/dedup; non si risolve aggiungendo repliche senza test. Budget connessioni DB e quote provider devono essere rispettati anche in scale-out. Evitare scale-to-zero su funzioni critiche non compatibili con tempi di risposta; non introdurre autoscaling automatico come requisito iniziale. REQ-ARC-001, REQ-ARC-007, REQ-ARC-008, REQ-ARC-011, REQ-ARC-018.

## 9. Provider esterni e distribuzione Android

**INF-017 (V/D) — Configurazione integrazioni.** Adattatori HCM-08, progetti/account distinti per ambiente, segreti server protetti, chiavi client ristrette per SDK/app/origine secondo supporto. Testare timeout, retry/backoff, circuit breaker, limiti chiamate, scadenze, errore di quota e costo. Alert economici non costituiscono un blocco automatico non approvato. Le chiamate di geocodifica e routing non inviano nominativi o dettagli prestazione. Non attivare un secondo routing provider in v1; nessuna stima inventata. Traccar è candidato: configurare ricezione autenticata, associare mezzo e tenant, staleness, minimizzazione, sicurezza delle SIM e cancellazione anche nei sistemi intermedi e backup; non attivare tracker o traffico reale prima del gate legale. FCM usa contenuto minimo, recupero REST e rispetto del turno; non garantisce consegna puntuale. Email con recupero manuale autorizzato se il provider non risponde. REQ-ARC-016, REQ-ARC-008, REQ-SEC-005, REQ-SEC-010, REQ-SEC-016, REQ-OPT-016.

**INF-018 (V/D) — Android.** Build Android autonome React Native/Expo; APK firmati per dev/staging ed eccezioni, AAB prod tramite Google Play, Play App Signing, account e ID diversi per ambiente. EAS cloud non obbligatorio. Chiavi upload e account store protetti, accesso separato dal repository; procedura di recupero chiavi e revoca. Verificare requisiti target API, privacy store, policy permessi, firme, compatibilità dei moduli nativi e disponibilità del dispositivo al momento della release. Aggiornamento ordinario raccomandato, obbligatorio per sicurezza/incompatibilità; il backend decide versione minima e compatibilità di eventi, preservando la coda offline. Non cancellare dati pendenti per forzare l'update; normalmente consentire completamento della visita prima di update obbligatorio nei limiti di sicurezza e revoca. Testare upgrade da versioni supportate, sync, local encryption e migrazioni SQLite. Distribuzione pubblica non comporta accesso ai dati senza account autorizzato. REQ-ARC-004, REQ-ARC-009, REQ-ARC-015, REQ-SEC-007.

## 10. Repository, integrazione continua e gate di release

**INF-019 (V/D) — Repository e build.** Monorepo GitHub privato come HCM-05; GitHub Actions candidato, non configurato. `infrastructure/` contiene descrittori e procedure, `observability/` regole/dashboards, `scripts/` operazioni riproducibili, `tests/` prove e fixture sintetiche, `docs/` specifiche e decisioni. Vietare segreti e dati reali anche nei commit intermedi. Dipendenze con lockfile, scansione licenze e vulnerabilità, immagini per digest, manifest delle versioni e distinta dei componenti (SBOM proposta). Branch protetti e review umana per cambiamenti sensibili; accessi CI minimi e ambienti protetti. Nessun agente con autorizzazione implicita a deploy in produzione o ad aggirare i gate. HCM-16 disciplinerà l'harness. REQ-ARC-014, REQ-SEC-015, REQ-ARC-020.

**INF-020 (V/D) — Pipeline.** Continuous Delivery, non Continuous Deployment autonomo. Ogni passaggio genera evidenza versionata; la stessa revisione e lo stesso digest devono essere approvati e promossi. Pipeline di riferimento:

```mermaid
flowchart TD
  A[Commit / pull request] --> B[Lint, tipi, unit test, secret scan]
  B --> C[Integrazione PostgreSQL, contratti, isolamento, solver]
  C --> D[Build OCI / bundle / scansioni]
  D --> E[Deployment staging e migrazione di prova]
  E --> F[E2E, performance, sicurezza e prove Android]
  F --> G{Gate umani e prove soddisfatti?}
  G -->|No| X[Bloccare, correggere e ripetere]
  G -->|Si| H[Promuovere digest e release approvati]
  H --> I[Migrazione controllata, rollout, smoke test]
  I --> J{Esito operativo?}
  J -->|Errore| K[Contenere, rollback compatibile / forward fix]
  J -->|OK| L[Registrare release e osservare]
```

| Gate | Controllo minimo | Evidenza |
|---|---|---|
| G1 | Requisiti/test collegati, lint, type check, unit test, secret scan | Esiti CI per commit |
| G2 | Integrazione reale DB/broker, RLS, concorrenza, idempotenza, validatore | Report automatizzati |
| G3 | Dipendenze/immagini, licenze, vulnerabilità, build e digest | Manifest, risultati scanner |
| G4 | Staging, schema e migrazione, API/versioni client, E2E e sync | Report compatibilità e smoke |
| G5 | Prestazioni e sicurezza pertinenti; pentest prima del lancio, prove backup/restore | Evidenze HCM-14/04 |
| G6 | Approvazione umana per prod, piano di recovery, dati e GPS se applicabile | Decisione e versione |
| G7 | Rollout, verifiche post-deploy, audit e osservazione | Registro release e alert |

Un test bloccante fallito, difetto isolamento o vulnerabilità critica nota non risolta impedisce rilascio; nessuna deroga silenziosa tramite disattivazione test. Non richiedere test costosi su ogni commit se esiste una copertura stratificata adeguata; il gate pertinente deve comunque essere superato prima della promozione. REQ-ARC-014, REQ-ARC-019, REQ-SEC-015.

## 11. Migrazioni, aggiornamento e rollback

**INF-021 (D) — Evoluzione compatibile.** Alembic e SQLAlchemy secondo HCM-07; migrazioni versionate, prova su DB rappresentativo, review di lock, indici, backfill, RLS, constraint e spazio. Usare expand/contract: aggiungere strutture compatibili, introdurre codice compatibile, eseguire backfill ripetibile e verificabile, ritirare campi solo quando non servono più a versioni supportate. Non avviare `create_all` automatico in prod. Migrazione singleton autorizzata, backup/PITR disponibili e verificati prima di cambiamenti rischiosi. Evitare lock lunghi durante finestre operative senza piano. Prima di rimuovere schema o campi eventi, verificare consumer, client offline e dati pendenti. REQ-ARC-014, REQ-ARC-015, REQ-ARC-017.

**INF-022 (D) — Piano di rilascio e recovery.** Per ogni release registrare responsabile, commit/digest, versione precedente, schema prima/dopo, dipendenze, finestra, compatibilità, controlli, piano di arresto e rollback. Un rollout su un solo host può richiedere una breve indisponibilità; non promettere zero downtime. Comunicare l'impatto operativo con procedure aziendali senza introdurre nuove funzioni. Se fallisce prima di migrare, ritirare l'artefatto; se schema è compatibile, ripristinare il codice precedente; se la migrazione è irreversibile o ha mutato dati, scegliere forward-fix o recovery controllato dopo valutazione perdita e riconciliazione, mai rollback distruttivo automatico. Se un'operazione non è chiaramente committata, verificare stato e ID prima di retry. La vecchia app continua nelle versioni supportate; notifiche e WebSocket non sono garanzie di consegna. REQ-ARC-014, REQ-ARC-015, REQ-ARC-009, REQ-SEC-013.

## 12. Osservabilità e risposta operativa tecnica

**INF-023 (V/D) — Stack di riferimento.** OpenTelemetry per strumentazione, Prometheus per metriche, Grafana per dashboard, Loki per log, Tempo per trace, Alertmanager per routing alert, Structlog per logging strutturato. Configurazioni e dashboard versionate. La telemetria non deve sottrarre capacità alle urgenze: sampling, retention e cardinalità limitati, buffer bounded e invio asincrono ove possibile. Un guasto della telemetria non blocca il flusso normale, ma audit di sicurezza obbligatorio non è eliminabile per comodità. Correlation ID opachi per API/job/integrazioni, niente credenziali, indirizzi, nomi, coordinate puntuali, messaggi, token, link firmati, SQL con parametri sensibili o payload completi. Metriche con etichette a bassa cardinalità; evitare ID di pazienti, operatori, visite e sessioni. Pseudonimi eventualmente necessari rimangono soggetti a protezione. Dashboard tecniche non sono statistiche direzionali, né strumenti di valutazione individuale. REQ-ARC-012, REQ-SEC-009, REQ-SEC-014.

| Area | Metriche principali | Segnale di intervento (soglie TBD) |
|---|---|---|
| Edge/API | Disponibilità, p50/p95/p99, errori 5xx, rate limit, saturazione | Degrado persistente, certificato in scadenza |
| WebSocket | Connessioni, fan-out lag, reconnect, code invio | Lag, riconnessioni ripetute |
| PostgreSQL | Pool, lock, deadlock, query lente, CPU/I/O, disco/WAL | Saturazione e rischio esaurimento spazio |
| Worker | Età coda per classe, attivi, retry, timeout, crash, RAM/CPU | P1 fuori budget, starvation, OOM |
| Solver | Latenza totale e calcolo, esiti, gap quando valido | Timeout crescente o violazione validatore |
| App sync | Latenza sync, conflitti, duplicati e versioni in aggregato | Accumulo eventi o compatibilità rotta |
| Provider | Latenza, errori, quota, spesa, staleness GPS aggregata | Errori persistenti, spesa anomala |
| Storage/OCR | Spazio, upload falliti, quarantena e backlog | Quarantena bloccata o volume saturo |
| Backup | Ultima copia verificata, lag WAL, manifest, restore test | Copia mancante o RPO a rischio |
| Sicurezza tecnica | Errori autenticazione aggregati, scansioni, scadenze chiavi | Anomalia da valutare secondo HCM-04 |

**INF-024 (D) — Alert e runbook.** Distinguere alert tecnico da notifica operativa all'amministrativo e da audit direzionale. Routing a personale tecnico autorizzato, dedup, severity, owner e escalation secondo responsabilità da definire; non introdurre automaticamente SLA di reperibilità o nuove funzioni di chat. Ogni alert ha causa possibile, controlli non invasivi, azioni consentite, escalation e criterio di risoluzione. Non inviare dati personali nei canali di notifica tecnica. Per eventi di sicurezza HCM-04 governa blocco automatico certo e decisione umana sui casi dubbi. Le notifiche tecniche non equivalgono a comunicazioni con autorità o interessati. REQ-ARC-012, REQ-SEC-009, REQ-SEC-012.

## 13. Backup, integrità e disaster recovery

**INF-025 (V/D) — Strategia delle copie.** Backup completi giornalieri e incrementali/PITR; PostgreSQL con copie coerenti e archiviazione WAL; object storage e metadati con strategia coerente al punto di recupero; configurazioni infrastrutturali versionate, audit e account inclusi; chiavi e procedure di recupero protette. Copie cifrate e isolate da credenziali runtime e da guasto logico della produzione. Valutare account/area separata SEE, protezione da cancellazione impropria e immutabilità limitata compatibile con retention. Non conservare tracce GPS complete nelle copie. Il broker non è fonte di verità, ricostruire job/outbox da dati persistenti con dedup. Il backup della cache e dei log tecnici non è automaticamente necessario: applicare necessità, retention e minimizzazione. REQ-SEC-008, REQ-SEC-013, REQ-SEC-014, REQ-SEC-016, REQ-ARC-017.

| Oggetto | Meccanismo di riferimento | Prova di recupero |
|---|---|---|
| PostgreSQL | Backup completo + WAL/PITR | Replay al punto scelto; schema, RLS, constraint, record e audit |
| Storage | Copie/versioni protette secondo policy | Manifest, checksum, coerenza riferimenti DB e quarantena |
| Configurazione e release | Git privato + artefatti e manifest protetti | Ricreazione ambiente, digest e versioni |
| KMS/Secret Manager | Recupero/rotazione secondo provider e autorizzazioni | Decifrabilità delle copie e accesso limitato |
| Job/outbox | Stato PostgreSQL e riconciliazione broker | Nessun doppio effetto, nessuna conferma inventata |
| Android | Cache locale cifrata e coda sincronizzata quando possibile | Sync legittima dopo restore; eventi non inviati su telefono perso non garantibili |

**INF-026 (D) — Obiettivi e misure.** RPO preliminare 5 minuti, RTO preliminare 2 ore; nessuna promessa di SLA. Backup completi giornalieri; verifica automatica di esito e freschezza; test di restore periodici. Come cadenza candidata: controllo quotidiano delle copie e prova mensile in ambiente protetto/sintetico rappresentativo, da validare per costo e rischio. Misurare RPO effettivo = differenza tra istante di incidente e ultimo punto coerente recuperato per i dati autorevoli; includere storage, non solo WAL. RTO effettivo = tempo da indisponibilità rilevata a ripresa verificata delle funzioni essenziali, includendo provisioning, recupero chiavi, restore, controlli, riattivazione e riconciliazione. Registrare anche tempo di rilevazione e di ripristino di funzioni secondarie. Non usare solo l'esito positivo di un backup come prova. Se i target non sono raggiungibili con risorse sostenibili, sottoporre scostamento e alternative sostanziali al titolare. REQ-SEC-013, REQ-ARC-019.

**INF-027 (D) — Runbook DR.** 1) Dichiarare incidente e classificare perdita/compromissione; isolare ambiente e limitare scritture; preservare evidenze senza raccogliere dati eccedenti. 2) Determinare punto coerente di recovery, compatibilità schema/artefatti, stato delle chiavi; autorizzare tecnici e registrare operazioni. 3) Ripristinare ambiente protetto, DB e oggetti, bloccare egress non necessario e notifiche durante prove. 4) Verificare integrità referenziale, RLS, account, deleghe, versioni e coerenza manifest; confrontare eliminazioni legittime, revoche e retention posteriori al punto scelto tramite informazioni protette strettamente necessarie, prima di riaprire accessi. 5) Riconciliare job/outbox, ricevute, operazioni client pendenti e cursori; evitare replay cieco, invalidare sessioni/cursori dove necessario e mettere in evidenza casi incerti. 6) Riattivare ingressi, worker e notifiche progressivamente con smoke test e verifiche funzionali (CON-01–07). 7) Misurare RPO/RTO, documentare dati eventualmente persi, cause, remediation, comunicazioni e eventuale valutazione data breach secondo HCM-04. Nessuna procedura di restore self-service nell'hub, nessun failover automatico iniziale. L'app offline resta limitata all'autorizzazione valida e al piano noto; non promettere nuove conferme durante il guasto. REQ-SEC-012, REQ-SEC-013, REQ-ARC-009, REQ-ARC-017, REQ-HIS-002, REQ-HIS-003.

## 14. Dimensionamento, benchmark e costi

**INF-028 (D) — Modello di carico.** Non fissare numero di macchine, vCPU, RAM o capacità definitive in assenza di misure. Preparare scenari sintetici con numero aziende/sedi, operatori/veicoli, visite giornaliere, ricorrenze, amministrativi concorrenti, dispositivi attivi, eventi di sync, messaggi, file, import e job per classe. Distinguere normale attività, picchi D-1, inizio turno, import massivo, urgenze concorrenti, recupero dopo offline, report ed export contemporanei. Le dimensioni rappresentative, inclusa crescita, vanno confermate prima del benchmark finale. Non dedurre utenti concorrenti dal solo numero di account. Generare dati con seed e registrare versione software, hardware, configurazione, provider mock/reali, scala, mix e durata. HCM-06 regola la qualità del solver; HCM-14 definisce i test di carico. REQ-ARC-007, REQ-ARC-018, REQ-ARC-019.

| Risorsa | Stima parametrica iniziale | Dati necessari |
|---|---|---|
| CPU API | richieste/s × secondi CPU medi per richiesta / utilizzo target | Mix lettura/scrittura, tempo CPU, p95 |
| Worker classe i | arrivi/s × durata media job × thread/CPU effettiva / utilizzo target | Distribuzione durata, burst, concorrenza e riserva P1 |
| RAM | memoria base + picco misurato processi concorrenti + margine | RSS picco, solver, OCR, cache, DB, telemetria |
| Connessioni DB | somma dei massimi dei pool + riserva manutenzione | Repliche, worker, pooling, capacità server |
| Storage DB | base + crescita giornaliera × periodo + margini WAL/indici/migrazione | Dataset, tassi di crescita, retention e compattazione |
| Storage oggetti | byte medi per classe × arrivi × retention + copie/versioni ammissibili | File, OCR, quarantena, export, backup |
| Rete | throughput medio/picco API, WS, sync, file e backup | Dimensioni payload, riconnessioni e egress |
| Google/servizi esterni | chiamate per operazione × volume, corrette per cache/retry | SKU, cache consentita, quote e prezzi verificati |

Le formule sono strumenti di screening, non capacity planning dimostrato. Per i worker, valutare separatamente slot di concorrenza (arrivi × durata) e consumo CPU reale; il prodotto con thread è solo una stima se l'uso CPU per thread è noto. La capacità deve assorbire burst, code, tail latency, failover non previsto e limiti provider; l'utilizzo medio non garantisce tempi p95. Calibrare attraverso prove a gradini, spike, soak e guasto. Verificare che P4 e OCR non esauriscano I/O e connessioni necessarie a P1. Scartare dimensionamenti che violano vincoli duri o costringono a togliere funzionalità.

**INF-029 (D) — Obiettivi e metodo di selezione.** Riferimenti preliminari già indicati in HCM-02/05/06: zero violazioni dure, doppie prenotazioni e accessi cross-tenant; nessuna perdita nei normali flussi di sincronizzazione testati; nessuna vulnerabilità critica nota irrisolta; p95 API ordinaria 500 ms, ricerca slot 5 s, ripianificazione locale 15 s, elaborazione giornata 60 s come obiettivi da verificare nelle classi pertinenti, non promesse contrattuali. Distinguere tempo di elaborazione dal tempo totale (coda, provider, validazione, API). Prove di integrità e sicurezza sono condizioni di accettazione, non scambiabili con performance. RPO/RTO secondo INF-026. Registrare risultati per percentile, carico e classe, non media globale. Prima di produzione: (1) benchmark componenti; (2) carico integrato; (3) confronto topologie compatte e separate; (4) prova sicurezza/recovery nella topologia candidata; (5) stima costi e margine; (6) ripetizione su ambiente effettivo. Il target di latenze andrà precisamente attribuito alle operazioni e ai carichi in HCM-14, senza trasformare esempi preliminari in obblighi non approvati. REQ-ARC-018, REQ-ARC-019, REQ-SEC-013, REQ-SEC-015.

**INF-030 (D) — Confronto delle alternative cloud.** La scelta del provider è rinviata, non già effettuata. Valutare almeno una topologia compatta con Docker Compose e servizi persistenti conformi, una con DB/storage gestiti e applicazioni/worker separabili; eventuale separazione ulteriore dei worker o del broker soltanto se misure e rischio la giustificano. Nessuna alternativa può eludere SEE, backup isolati, IAM/KMS, protezione dati, RLS o completezza funzionale. I servizi gestiti possono ridurre manutenzione e facilitare backup/chiavi; istanze autogestite possono ridurre alcuni costi diretti ma trasferiscono responsabilità operative al team. Non assumere che una sia sempre più economica. Richiedere preventivi o listini aggiornati con regioni, configurazione, condizioni contrattuali e supporto al momento della selezione. REQ-ARC-013, REQ-ARC-020, REQ-SEC-014, REQ-SEC-016.

| Criterio di confronto | Evidenza richiesta |
|---|---|
| Localizzazione e trattamento | Regione primaria, copie, supporto/subprocessori e accordi |
| Prestazioni | Benchmark ripetuto e capacità residua P1 |
| Continuità | Restore coerente, accesso chiavi, RPO/RTO misurati |
| Sicurezza | IAM, segmentazione, gestione segreti e test isolamento |
| Costo totale | Compute, DB, broker, storage, backup, rete, telemetria, servizi esterni e gestione |
| Operabilità | Provisioning, patch, monitoring, recovery e competenze richieste |
| Evoluzione | Incrementi di capacità e portabilità ragionevole senza riscrittura |

Costo mensile stimato = costo base ambienti + compute e servizi dati + copie e retention + traffico + servizi esterni a consumo + monitoraggio + attività operative e supporto. Separare costi una tantum (hardware GPS/SIM dove pertinente, configurazione, pentest, eventuali account e setup) dai ricorrenti. Considerare staging e CI, volumi minimi, sconti e margine senza confondere stima con preventivo. Il costo di Google Routes dipende dalle richieste effettive e dalle condizioni del servizio: misurare il numero di richieste per prenotazione/urgenza/replan e non moltiplicare in modo cieco tutti i percorsi possibili. Nessuna licenza solver a pagamento. Nessun budget definitivo o soglia di spesa automatica viene fissato qui. Cambi sostanziali di costo, livelli di servizio o responsabilità richiedono intervento del titolare.

## 15. Gestione delle condizioni degradate

**INF-031 (V/D) — Contenimento selettivo dei guasti.** Le decisioni operative rimangono valide durante incidenti tecnici; i percorsi di recovery non creano deroghe alle autorizzazioni e ai vincoli duri. Le procedure sono tecniche e non nuovi moduli utente. REQ-ARC-007, REQ-ARC-008, REQ-ARC-009, REQ-ARC-016, REQ-SEC-012, REQ-SEC-013.

| Incidente | Comportamento immediato | Verifica prima di riattivare |
|---|---|---|
| DB non raggiungibile | No conferme/scritture autorevoli, app offline secondo titolo valido | Schema, RLS, dati, transazioni incerte |
| Broker o publisher indisponibile | Outbox persistente, job non dichiarati terminati | Conferme broker, replay e dedup |
| Worker P1 in crash | Recupero controllato, stato tecnico, eventuale proposta validata | Riserva P1 e nessun doppio effetto |
| Report satura risorse | Limitare carico P4, non aggirare autorizzazioni | Capacità urgente e assenza starvation |
| Google Routes senza stima valida | No conferme dipendenti, preservare agenda | Stime lecite e rivalidazione |
| GPS stantio | Ultima posizione nota e timestamp; alert | Dato valido, associazione corretta e gate legale |
| FCM/WS indisponibili | Stato DB intatto, sync REST, no falsa consegna | Recupero delta e revoche |
| Upload/scan/OCR indisponibili | Quarantena, file non pubblicato, ricerca parziale segnalata | Validazione, policy e indice aggiornato |
| Email indisponibile | Retry limitato, reset manuale autorizzato | Consegna/identità, token single-use |
| Spazio DB o storage insufficiente | Alert, contenere job non critici e scritture insicure | Spazio, integrità e copie verificate |
| Dispositivo perso o offline | Revoca/wipe alla riconnessione, scadenza titolo | Non garantire wipe immediato; verificare sync pendente |
| Sospetta compromissione | Isolare, blocchi certi e valutazione umana secondo HCM-04 | Credenziali, evidenze, incident response |
| Guasto host | Procedura DR manuale, non failover promesso | Ripristino completo e riconciliazione |

## 16. Scenari di verifica infrastrutturale

Gli scenari sono proposti per HCM-14; non sono test eseguiti. Le prove con guasti, restore e carico si eseguono in ambiente di test o perimetro di recovery autorizzato, mai direttamente sui dati reali senza procedura. Quando il criterio dipende da un target TBD, la chiusura del test resta subordinata alla calibrazione. I risultati devono essere conservati con configurazione, versione, seed, timestamp e responsabile.

| ID | Scenario | Risultato atteso | Rif. INF |
|---|---|---|---|
| INF-T01 | Tentativo di usare credenziali dev contro produzione | Accesso negato; nessun dato esposto | 003,004,010 |
| INF-T02 | Ispezione porte da rete pubblica | Solo ingressi autorizzati raggiungibili | 006,009 |
| INF-T03 | Segreto mancante o scaduto | Errore chiaro; nessun fallback insicuro | 007,010 |
| INF-T04 | Avvio con schema DB incompatibile | Readiness negativa e nessun traffico incoerente | 008,021 |
| INF-T05 | Due conferme concorrenti su stesso operatore/mezzo | Al massimo una conferma valida; conflitto esplicito | 002,011 |
| INF-T06 | Riutilizzo connessione DB tra tenant | Nessuna perdita di isolamento | 010,011 |
| INF-T07 | Arresto broker dopo commit | Outbox presente; ripresa senza perdita/doppio effetto | 014,031 |
| INF-T08 | Worker termina tra effetto e ack | Replay idempotente, stato verificato | 014 |
| INF-T09 | Report, OCR e P3 saturi con urgenza | P1 conserva risorse; misurare p95 e fairness | 014,016,029 |
| INF-T10 | Scheduler duplicato o riavviato in finestra D-1 | Nessun doppio effetto; controllo non perso | 015 |
| INF-T11 | Due repliche API/WS con utenti distinti | Fan-out autorizzato e recovery delta | 016 |
| INF-T12 | Revoca tenant con job e canali pendenti | Nuovi accessi bloccati, risultati non esposti | 002,015 |
| INF-T13 | Cache stale o indisponibile | Nessuna conferma su dato stale; fallback autorizzato | 013 |
| INF-T14 | File malevolo in upload | Quarantena; non leggibile/indicizzabile | 012 |
| INF-T15 | Link firmato scaduto e accesso cross-tenant | Accesso negato secondo policy, finestra revoca verificata | 012 |
| INF-T16 | Google Routes guasto o quota superata | No stime inventate, no conferma dipendente | 017,031 |
| INF-T17 | Simulazione GPS stantio | Ultima posizione con timestamp, alert, no posizione falsa | 017 |
| INF-T18 | Push ritardato e fuori turno | Soppressione nei limiti del provider, recupero messaggi autorizzato | 017 |
| INF-T19 | Aggiornamento Android con eventi offline pendenti | Nessuna perdita nel caso supportato; sync e compatibilità | 018,022 |
| INF-T20 | Test bloccante o vulnerabilità critica nota | Pipeline non promuove a prod | 019,020 |
| INF-T21 | Migrazione compatibile con versione precedente | Integrità, RLS, applicazioni supportate | 021 |
| INF-T22 | Rollout fallito dopo migrazione | Recovery documentato; nessun rollback distruttivo automatico | 022 |
| INF-T23 | Telemetria non disponibile | Flussi normali non bloccati, audit obbligatorio protetto | 023 |
| INF-T24 | Verifica log e metriche su richieste sintetiche | Nessun segreto/payload personale; cardinalità controllata | 023,024 |
| INF-T25 | Backup fallito o WAL arretrato | Alert tecnico e rischio RPO evidente | 025,026 |
| INF-T26 | Restore DB e oggetti a punto coerente | Integrità e decifrabilità; misure RPO/RTO | 025,026,027 |
| INF-T27 | Restore anteriore a cancellazione/revoca | Nessuna riapparizione accessibile di dati cancellati o permessi revocati | 027 |
| INF-T28 | Device offline durante outage e riassegnazione | Nuova assegnazione critica non eseguibile senza verifica; sync controllata | 002,027,031 |
| INF-T29 | Soak, spike e carico multi-tenant | Target valutati per classe; nessuna violazione dura | 028,029 |
| INF-T30 | Confronto di topologie candidate | Decisione basata su misure, costi e requisiti; no riduzione funzionale | 030 |
| INF-T31 | Simulazione perdita host completo | DR controllato, nessun failover dichiarato se non implementato | 027,031 |
| INF-T32 | Verifica release con app meno recente | Compatibilità dichiarata, aggiornamento secondo policy | 018,020,022 |

## 17. Tracciabilità, riconciliazioni e gate di messa in produzione

### 17.1 Tracciabilità sintetica

| Decisione HCM-02 | Specifiche pertinenti |
|---|---|
| REQ-ARC-001 — monolite e worker | INF-001,005,016 |
| REQ-ARC-002 — backend | INF-005,006,019 |
| REQ-ARC-003 — hub | INF-004,005,019 |
| REQ-ARC-004 — Android | INF-004,018 |
| REQ-ARC-005 — multi-tenant | INF-002,010,011 |
| REQ-ARC-006 — solver | INF-001,014,028,030 |
| REQ-ARC-007 — job | INF-008,014,015,016 |
| REQ-ARC-008 — realtime | INF-005,009,016,017 |
| REQ-ARC-009 — offline | INF-018,022,027,031 |
| REQ-ARC-010 — storage | INF-005,012,025 |
| REQ-ARC-011 — cache | INF-011,013,016 |
| REQ-ARC-012 — osservabilità | INF-023,024 |
| REQ-ARC-013 — deployment | INF-001,004,005,006,008,030 |
| REQ-ARC-014 — delivery | INF-019–022 |
| REQ-ARC-015 — Android release | INF-018,020,021,022 |
| REQ-ARC-016 — integrazioni | INF-017,031 |
| REQ-ARC-017 — integrità DB | INF-002,010,011,021,027 |
| REQ-ARC-018 — motore adattivo | INF-014,016,028,029 |
| REQ-ARC-019 — testing | INF-004,020,026,028,029 e INF-T01–32 |
| REQ-ARC-020 — milestone | INF-015,019,030; HCM-15 |
| REQ-SEC-007 — Android locale | INF-018,025,031 |
| REQ-SEC-008 — retention | INF-012,025,027 |
| REQ-SEC-009 — audit | INF-010,023,024 |
| REQ-SEC-010 — GPS | INF-003,017 |
| REQ-SEC-012 — incidenti | INF-024,027,031 |
| REQ-SEC-013 — backup | INF-025–027 |
| REQ-SEC-014 — cifratura | INF-007,009,010,025 |
| REQ-SEC-015 — sicurezza rilascio | INF-019,020 |
| REQ-SEC-016 — geografia dati | INF-003,017,025,030 |

### 17.2 Riconciliazioni CON-01–07

| Riconciliazione | Implicazione infrastrutturale |
|---|---|
| CON-01 | Recupero di dati, eventi e proposte preserva concordato, stimato, effettivo; nessuna approvazione inventata. |
| CON-02 | Perdita rete o push non implica consegna; riassegnazione critica non eseguibile fino a verifica amministrativa. |
| CON-03 | Restore e replay non trasformano una visita confermata ma non fattibile in una nuova conferma/cancellazione. |
| CON-04 | Nessun taglio arbitrario delle regole di continuità per limiti computazionali; benchmark con tolleranza specifica. |
| CON-05 | Capacità P1 e timeout rispettano la ricerca progressiva; un timeout non equivale a prova di impossibilità. |
| CON-06 | Titolo offline limitato; revoche alla riconnessione; wipe offline non immediato; restore non riabilita account revocati. |
| CON-07 | Copie, indici, restore e retention preservano immutabilità ordinaria e adempimenti autorizzati di cancellazione/conservazione. |

### 17.3 Checklist di readiness (non ancora completata)

- [ ] Provider e regioni centrali/copie selezionati con evidenze SEE, accordi e rischio.
- [ ] Topologia e capacità verificate con benchmark, costi documentati, approvazione necessaria ottenuta.
- [ ] Ambienti isolati; inventario risorse, IAM, segreti e procedure di rotazione verificati.
- [ ] Certificati, DNS, reti e accesso tecnico verificati; nessun endpoint dati esposto indebitamente.
- [ ] Deployment riproducibile, immagini e versioni controllate, SBOM/scansioni secondo processo.
- [ ] Migrazioni testate, RLS e vincoli transazionali verificati, compatibilità API/app documentata.
- [ ] Funzionalità approvate implementate e criteri di accettazione HCM-02/HCM-14 superati.
- [ ] Backup completi e PITR attivi, copie isolate, restore reale provato e RPO/RTO misurati.
- [ ] Telemetria, alert, retention e runbook operativi; responsabilità tecniche e incidenti definite.
- [ ] Protezione dati, procedure GDPR, valutazione rischi, autorizzazioni GPS e verifiche legali pertinenti completate prima delle attività interessate.
- [ ] Pentest e verifiche sicurezza, nessuna vulnerabilità critica nota irrisolta né difetto isolamento.
- [ ] App firmata, Play e permessi verificati, aggiornamento e offline collaudati.
- [ ] Prova release, rollback/recovery e controllo post-deploy completati; approvazione umana registrata.

## 18. Aspetti aperti, responsabilità e revisioni

| ID locale | Oggetto | Chiusura e responsabilità proposta |
|---|---|---|
| INF-TBD-01 | Provider, regioni, servizi gestiti e contratti | Confronto e verifica SEE/accordi; approvazione titolare per spesa e responsabilità sostanziali |
| INF-TBD-02 | Dimensione compute, DB, code, pool, storage, rete | Benchmark HCM-06/14 e costo; team tecnico, escalation per compromessi sostanziali |
| INF-TBD-03 | Versioni, distribuzioni, licenze e registry | Verifica documentazione ufficiale e compatibilità in CI; team tecnico |
| INF-TBD-04 | DNS, TLS, accesso tecnico, IAM, chiavi e rotazione | Piano HCM-04/10, prove minimi privilegi e recovery; team tecnico |
| INF-TBD-05 | Retention, durata copie, cancellazioni e ripristino | Verifica legale e tecnica; responsabili autorizzati, nessun valore arbitrario |
| INF-TBD-06 | RPO/RTO, frequenza restore e piano DR definitivo | Prove realistiche; titolare se scostamento sostanziale |
| INF-TBD-07 | Alert, soglie, campionamento e retention telemetria | Misure e privacy; team tecnico, responsabilità di reperibilità da definire |
| INF-TBD-08 | Quote, licenze, costi e credenziali provider | Verifiche aggiornate e test; nessuna spesa non autorizzata |
| INF-TBD-09 | Target API Android, compatibilità, tempi sessioni/offline | HCM-04/08 e prove dispositivi; escalation per cambi di policy |
| INF-TBD-10 | Finestra release, approvazioni e responsabilità esercizio | HCM-15/16; approvazione umana prima di produzione |
| INF-TBD-11 | Gate GPS, hardware/SIM, configurazione Traccar | Verifica giuridica, minimizzazione e prove hardware; nessun GPS reale prima del gate |
| INF-TBD-12 | Policy di accesso privilegiato e rischio 2FA opzionale | HCM-04; modifiche sostanziali ai ruoli utente richiedono intervento del titolare |

Questi identificativi locali dettagliano aspetti tecnici già aperti; non sostituiscono il registro generale TBD di HCM-02. Non è richiesta una decisione aziendale immediata nella fase di redazione di HCM-10. Restano necessarie, prima della produzione, le approvazioni economiche, le responsabilità operative e le verifiche di sicurezza e trattamento dati applicabili. Non sono state eseguite prove prestazionali, restore, chiamate ai provider o deploy. Il documento è basato sui documenti consolidati disponibili e non sulla verifica integrale della trascrizione originale delle 192 decisioni. Le specifiche INF, topologia proposta, runbook, gate e scenari sono formalizzazioni tecniche autonome, non nuove funzionalità. HCM-14 dovrà trasformare le prove in suite eseguibili; HCM-15 pianificare attività e dipendenze; HCM-16 imporre agli agenti le regole di accesso e rilascio.

| Versione | Data | Modifica | Stato |
|---|---|---|---|
| 1.0.0-draft | 2026-11-29 | Prima specifica infrastrutturale; 31 specifiche e 32 scenari | Bozza, da validare con misure e gate |
| 1.0.0-draft.2 | 2026-12-01 | §19: strategia ibrida, inventario locale, profili selettivi e ripartizione attività; nessun cambiamento produttivo | Strategia approvata, prove aperte |

## 19. Addendum operativo — sviluppo Local-first ibrido (ADR-DEV-01)

### 19.1 Decisione e separazione delle responsabilità

Scelta di strategia approvata dal titolare il 1 dicembre 2026; idoneità dell'ambiente da verificare. Dev comprende più luoghi di esecuzione, non nuovi ambienti produttivi. Staging e produzione restano separati come INF-004; nessun servizio produttivo, dato reale o backup produttivo sul Mac, nelle sessioni Claude o nella CI di sviluppo. Per gli agenti si impiegano soltanto dati sintetici. L'ubicazione e i fornitori di produzione rimangono TBD; il vincolo SEE di INF-003 non viene modificato. La verifica del trattamento del codice proprietario vale sia per Claude Code locale sia per Claude Cloud.

| Luogo | Attività di riferimento | Condizioni |
|---|---|---|
| macOS host | Supervisione umana, editor, Git sotto controllo umano, eventuale Android Studio e dispositivo fisico, runtime OCI gestito dall'utente | Non usare l'host come sandbox degli agenti; niente emulatore come requisito iniziale |
| Ambiente locale isolato | Claude Code CLI, subagent, LSP, skills, codice, test unitari, piccole istanze OR-Tools e servizi di test selettivi | Dev Container/VM candidato, ARM64 verificato, utente non root, limiti CPU/RAM/disco, egress controllato, niente montaggi personali o socket Docker/SSH |
| Claude Code Cloud | Task autonomi, sviluppo remoto a Mac spento, elaborazioni compatibili con le risorse e i controlli disponibili | Repository/branch dedicati al task, nessun accesso produttivo, compatibilità e permessi effettivi collaudati; tool non ammessi disabilitati |
| GitHub Actions | Test riproducibili obbligatori, PostgreSQL reale/RLS, integrazione, build e scansioni, Android build quando configurata | Runner e workflow protetti, credenziali minime; non delegare gate alla sessione AI |
| Ambiente remoto dedicato eventuale | Benchmark stabili o workload non sostenibili nei precedenti ambienti | Soltanto se necessario e previa approvazione di costi, termini e sicurezza |

### 19.2 Risorse e profili selettivi

Inventario comunicato dal titolare: MacBook Air Apple M1, 2020, 8 GB di memoria unificata; macOS 26.1 build 25B78; filesystem Data 228 GiB, 192 GiB utilizzati, 6,4 GiB disponibili, capacità riportata 97%. Le grandezze sono quelle dell'output, non ricostruite sottraendo Used da Size (APFS e spazio condiviso possono produrre differenze). Git 2.50.1 Apple Git-155, Python 3.12.2, Node.js 24.15.0, npm 11.12.1 rilevati; brew, gh, docker/compose, colima, claude e code non rilevati nel PATH, non necessariamente assenti. Queste versioni non sono pin di progetto. Non modificare la demo precedente né cancellare file personali.

**Blocco locale attuale:** con 6,4 GiB liberi non installare runtime, immagini o toolchain pesanti. Soglia prudenziale di avvio locale da verificare: almeno 30 GiB liberi dopo pulizia, preferibilmente 60 GiB, con riserva effettiva per macOS/swap, immagini, build e log. Valori progettuali, non requisiti dei vendor; rivalutare prima di Android/build e prove pesanti. Misurare pressione memoria, swap, spazio, CPU e tempi; interrompere carichi che compromettono la macchina. Non aumentare indiscriminatamente RAM assegnata alla VM. Runtime (Docker Desktop/Colima o altro compatibile) e licenze restano da scegliere.

Profilo leggero: CLI isolata, editor, test unitari e tool pertinenti. Profilo dati: aggiungere solo DB; profilo job: DB/broker e worker strettamente necessari; profilo web: API/hub e dipendenze minime; profilo matematico: fixture piccole; stack integrato, osservabilità completa, OCR, simulazioni estese e Android build pesanti preferibilmente in CI/cloud ammesso. Si tratta di profili di sviluppo da realizzare, non nuove feature flag o riduzioni del prodotto. Compose/lockfile e script devono riprodurre le dipendenze necessarie in tutti gli ambienti, con health check, teardown non distruttivo e volumi sintetici distinti. Verificare supporto ARM64 e x86_64 delle immagini e dei moduli nativi; nessuna emulazione obbligatoria sul Mac.

### 19.3 Stato, sicurezza e trasferimento del lavoro

Il repository Git privato è fonte condivisa di codice e manifest; checkpoint e PR tracciati, worktree isolati e branch distinti. Niente sincronizzazione indiscriminata della home o database tra ambienti: rigenerare dataset da seed, riprodurre schema con Alembic e setup versionati. Il passaggio locale→cloud richiede commit autorizzato, perimetro del task, strumenti ammessi per la specifica piattaforma, verifica di contesto e credenziali; al ritorno usare PR, CI e review, non sovrascrivere worktree locali. Il processo locale non deve essere in esecuzione a Mac spento; le attività cloud sono autonome soltanto nei limiti del servizio e dopo POC. La scelta ibrida non costituisce una garanzia di token risparmiati: registrare token/costi/tempo separati secondo HCM-16 e non confrontare hardware diversi come se fossero equivalenti.

Perimetro e criteri POC nel nuovo rapporto BOOT-02 Local-first ibrido; H0 resta NOT_RUN. Nessun costo, installazione, account o deploy eseguito. I gate di isolamento, supply chain, test e rilascio di INF-001–031 restano in vigore.

**Fine del documento HCM-10.**
