# HCM-05 — Architettura tecnologica

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft.2  
**Data:** 1 dicembre 2026  
**Stato:** architettura logica consolidata; progettazione esecutiva, compatibilità, prestazioni e condizioni di produzione da validare  
**Riferimenti:** HCM-01 v1.0.0-draft; HCM-02 v1.0.0-draft.2; HCM-03 e HCM-04 v1.0.0-draft.

## 1. Scopo, fonti e autorità

Il documento definisce la topologia logica del prodotto, i confini dei componenti, i rapporti di dipendenza, i meccanismi di integrazione, la proprietà delle informazioni e i principi di realizzazione e verifica. È la base per HCM-06 (matematica), HCM-07 (dati), HCM-08 (API), HCM-09 (interfacce), HCM-10 (infrastruttura), HCM-11 (KPI), HCM-14 (test), HCM-15 (roadmap) e HCM-16 (Agent Harness). Non è ancora un progetto esecutivo né autorizza l'avvio del codice.

Fonti effettivamente aperte e confrontate: `HCM-01_Visione_Obiettivi_Perimetro.md` (§§ 6–11), `HCM-02_Specifiche_Requisiti_Funzionali_v1.0.0-draft.2.md` (in particolare §§ 4.1, 6.1, 7.1, 8.1 e D–H), `HCM-03_Regole_Operative_Vincoli_Aziendali.md` (regole e precedenze), `HCM-04_Ruoli_Autorizzazioni_Sicurezza.md` (autorizzazioni, confini di fiducia e politiche). Non si utilizza la prima bozza parziale di HCM-02 come specifica vigente. Le 20 decisioni 8.1.1–8.1.20 sono tracciate singolarmente al § 19.

Convenzioni: **V** = scelta vigente ricavata dalle fonti consolidate; **D** = formalizzazione architetturale derivata, non modifica sostanziale delle funzionalità; **C** = tecnologia candidata o soluzione da verificare; **TBD** = aspetto da chiudere. Gli identificativi `ARC-DES-*` e `ARCH-VAL-*` sono introdotti qui per tracciabilità, non sostituiscono i `REQ-*` di HCM-02. I nomi di moduli, componenti, porte logiche, eventi e code sono proposte strutturali, non contratti API/database definitivi. I riferimenti HCM-02 prevalgono su eventuali interpretazioni in questo documento; HCM-03 e HCM-04 fissano regole operative e autorizzazioni da preservare.

Limiti: la catena documentale deriva dal riepilogo delle decisioni originali, non dalla loro trascrizione integrale. Non è stato esaminato il codice di un eventuale prototipo precedente; non si presume che esso sia riutilizzabile o conforme. Nessun test eseguibile, benchmark, verifica di versioni/licenze, audit di cloud, configurazione reale di servizi o validazione giuridica è stato svolto. La selezione delle versioni e degli specifici fornitori sarà verificata prima dell'adozione; nessun costo o capacità viene garantito qui.

## 2. Driver architetturali e invarianti

| Driver | Conseguenza progettuale | Fonte HCM-02 |
|---|---|---|
| Pianificazione con vincoli duri e urgenze | Motore adattivo isolabile, validatore indipendente, capacità urgente protetta e conferma transazionale. | REQ-OPT-001, REQ-OPT-004, REQ-ARC-001, REQ-ARC-018 |
| Amministrativo responsabile degli impegni | Separare calcolo proposta, aggiornamento informativo ETA e modifica autorizzata del piano. | REQ-HUB-003, REQ-URG-002, REQ-VIS-003 |
| Operatività sul territorio con connessione intermittente | Android offline-first, cache minima cifrata, coda persistente, riconciliazione e revoca. | REQ-OPS-007, REQ-ARC-009, REQ-OFF-001 |
| Aziende distinte e sedi operative | RLS, controlli applicativi, scope per tutti i dati e canali. | REQ-ARC-005, REQ-SEC-001, REQ-HUB-016 |
| Risorse limitate e cloud definitivo rinviabile | Un prodotto completo, scalabilità selettiva, niente cluster complessi imposti, misure prima del dimensionamento. | REQ-ARC-001, REQ-ARC-013, REQ-ARC-019 |
| GPS veicolare e minimizzazione | Raccolta separata, posizione corrente senza archivio percorsi, attivazione subordinata a verifiche. | REQ-SEC-010, REQ-OPS-009 |
| Statistiche riservate, non critiche per dispatch | Elaborazione su domanda in coda a priorità bassa; controllo permessi anche sui risultati. | REQ-REP-009, REQ-ARC-007 |
| Evolvibilità | Moduli con contratti interni e adattatori, database relazionale, API versionabili e test di compatibilità. | REQ-ARC-016, REQ-ARC-017 |

**ARC-DES-001 (V) — Modello ibrido.** Un solo backend applicativo modulare, processi worker separati per calcoli e job, PostgreSQL fonte ufficiale, broker RabbitMQ, web hub e app Android. I processi condividono il modello di dominio e le regole autorizzative tramite codice organizzato in moduli; non costituiscono microservizi autonomi con database duplicati. Non si introduce Kubernetes, un service mesh, un bus di eventi distribuito alternativo o una piattaforma BI separata.

**ARC-DES-002 (V) — Completezza e semplicità.** La prima release operativa deve comprendere tutte le funzionalità consolidate. Sviluppo incrementale e ambienti intermedi non sono release aziendali funzionalmente incomplete. Infrastruttura iniziale proporzionata ai benchmark, purché rispetti sicurezza e requisiti; migrare o ampliare il deployment senza rifare il prodotto.

**ARC-DES-003 (D) — Dati ufficiali e dati derivati.** Database, storico e oggetti autorizzati sono riferimenti persistenti; cache, WebSocket, push, output solver, posizione operativa ed ETA non conferiscono autorizzazioni o modificano da soli un impegno. Gli eventi sono notifiche di fatti registrati, non una seconda fonte indipendente della verità.

## 3. Topologia logica

```mermaid
flowchart TB
    D[Direzione e amministrativi] --> WEB[Hub web SPA]
    O[Operatore] --> APP[App Android]
    GP[Gestore piattaforma] --> WEB
    WEB -->|HTTPS REST / WebSocket| EDGE[Ingresso HTTPS / reverse proxy]
    APP -->|HTTPS REST / WebSocket| EDGE
    EDGE --> API[Backend FastAPI modulare]
    APP <--> LOCAL[(SQLite cifrato / coda locale)]
    API <--> DB[(PostgreSQL / RLS)]
    API --> RELAY[Publisher outbox]
    RELAY --> MQ[(RabbitMQ)]
    MQ --> URG[Worker P1 / capacità urgente]
    MQ --> OPS[Worker operativi P2-P3]
    MQ --> LOW[Worker P4 / report e attività onerose]
    MQ --> RT[Distribuzione eventi realtime]
    RT --> API
    URG <--> DB
    OPS <--> DB
    LOW <--> DB
    API --> AD[Adattatori integrazioni]
    URG --> AD
    OPS --> AD
    LOW --> AD
    AD <--> OBJ[(Object storage compatibile S3)]
    AD <--> ROUTES[Google Routes / Geocoding]
    AD --> FCM[FCM]
    FCM -.-> APP
    AD --> EMAIL[Servizio email]
    GPS[Tracker veicoli / SIM] --> TR[Servizio GPS candidato Traccar]
    TR --> AD
    WEB --> GM[Google Maps JS]
    APP --> GM2[Google Maps Android / app Maps]
    API -.-> OBS[Telemetria tecnica]
    URG -.-> OBS
    OPS -.-> OBS
    LOW -.-> OBS
    DB --> BACKUP[(Copie protette / PITR)]
    OBJ --> BACKUP
```

Il diagramma rappresenta responsabilità logiche, non numero di server/container. Relay e distribuzione realtime possono essere processi o componenti del backend secondo carico e semantica da validare; non sono nuovi prodotti. I worker usano gli stessi adattatori in codice, non un gateway microservizio obbligatorio. Le mappe client sono SDK di visualizzazione; l'app può aprire Google Maps esterno per navigazione. Le credenziali server di routing non sono distribuite ai client. L'accesso diretto del client allo storage è limitato a operazioni firmate e autorizzate (non rappresentato nel diagramma). Il tracker è fuori dal dominio di fiducia applicativo; le posizioni devono essere validate. L'osservabilità raccoglie anche indicatori dei componenti infrastrutturali non disegnati per leggibilità.

### 3.1 Componenti e responsabilità

| Componente | Responsabilità | Limite |
|---|---|---|
| Hub web | Piano, anagrafiche, risorse, richieste, configurazione, alert, comunicazioni; funzioni direzionali secondo permessi. | Non calcola fattibilità autorevole; non accede direttamente al DB. |
| App Android | Esecuzione, agenda, mappa, checklist, chat, profilo, notifiche, cache e sync. | Non crea richieste formali, non ottimizza o modifica un piano confermato. |
| Ingresso HTTPS | Terminazione/protezione del traffico, limiti richieste e instradamento web/API/realtime. | Non decide autorizzazioni di dominio. |
| Backend | Identità, accesso, regole, API, coordinamento use case, conferme, validazione, persistenza. | Non esegue lavori pesanti nel percorso HTTP sincrono. |
| Worker | Pianificazione, controlli programmati, report, import, OCR, manutenzione lecita e notifiche asincrone. | Nessun nuovo privilegio, nessuna conferma automatica. |
| PostgreSQL | Stato corrente, storico, audit, metadati, stato job, outbox, dati relazionali. | Non archivio dei binari o dei tracciati GPS completi. |
| RabbitMQ | Trasporto di messaggi/job ed eventi interni, disaccoppiamento. | Non fonte ufficiale dello stato business. |
| Object storage | File, allegati, report temporanei, copie secondo politiche. | Nessun bucket pubblico di dati aziendali. |
| Adattatori | Contratti applicativi verso provider esterni, validazione, protezioni e misure. | Nessuna integrazione PAI o turnazione API v1. |
| Osservabilità | Metriche, log e trace tecnici; monitoraggio e alert. | Separata da storico operativo, audit direzionale e statistiche aziendali. |

## 4. Stack tecnologico e stato delle scelte

| Livello | Tecnologia vigente (V) | Dettagli candidati (C) / verifica |
|---|---|---|
| API e servizi | Python, FastAPI, REST/OpenAPI | Pydantic, Uvicorn, SQLAlchemy, Alembic; versioni compatibili, gestione async e pool. |
| Dati | PostgreSQL, RLS, modello relazionale | Psycopg/driver compatibile da selezionare; UUID, PgBouncer e PostGIS solo se utili e validati. |
| Ottimizzazione | OR-Tools CP-SAT/Routing, algoritmi Python | NumPy se utile, HiGHS gratuito facoltativo e motivato. Nessun Gurobi/solver a pagamento. |
| Job | Celery, RabbitMQ; stato in PostgreSQL | Configurazione code, scheduler periodico, timeout, lease e recovery. |
| Hub | React, TypeScript, Vite, SPA; tipi da OpenAPI | MUI, React Router, TanStack Query, Zustand, FullCalendar, TanStack Table, Recharts, React Grid Layout. |
| App | React Native, TypeScript, Expo, Android standalone | Expo Router, React Native Maps, Expo SQLite/SQLCipher, SecureStore, Notifications, LocalAuthentication, Location; compatibilità nativa. |
| Realtime | WebSocket, FCM, outbox transazionale | Fan-out, ticket handshake, replay e registrazione token/dispositivi. |
| Mappe | Google Maps e Routes; Google Geocoding | SDK JS/Android; navigazione esterna Maps URLs; limiti e policy provider. |
| GPS | Hardware veicolare 4G/SIM | Traccar candidato; tracker, protocolli, capacità e configurazione privacy da verificare. |
| File | Interfaccia object storage compatibile S3 | Boto3, implementazione gestita o SeaweedFS candidato; ClamAV, Pillow, Tesseract. |
| Cache | TanStack Query, cache Python locale, indici SQL | Valkey solo se benchmark e necessità operativa giustificano. |
| Osservabilità | OpenTelemetry, Prometheus, Grafana, Loki, Tempo, Alertmanager, Structlog | Versioni, distribuzione, campionamento e limiti retention. |
| Deployment | Docker Compose, immagini OCI | Nginx candidato, registry, Trivy e scansione compatibili. |
| Delivery | Monorepo GitHub privato, SemVer | GitHub Actions candidato, protezioni branch, procedure firma e migrazioni. |
| Test | Strategia multilivello e generatore sintetico | Pytest, Playwright, test Android nativi/e2e, strumenti scansione definiti da HCM-14. |

**ARC-DES-004 (D) — Gate dipendenze.** Prima di introdurre un pacchetto, registrare funzione, versione esatta, compatibilità transitive, licenza e uso commerciale, supporto/manutenzione, impatto dati e alternative. Evitare duplicazione di librerie equivalenti e servizi inutilizzati. Lockfile e build riproducibili; non imporre il pacchetto candidato quando la verifica tecnica lo sconsiglia. Una variazione di tecnologia portante va registrata in HCM-12 e sottoposta al titolare se sostanziale. Nessuna attestazione di compatibilità concreta è implicita nella tabella.

## 5. Organizzazione logica del backend

La suddivisione seguente costituisce una proposta di confini interni (D). Ogni modulo possiede le regole e le scritture dei propri aggregati, espone servizi applicativi a uso degli altri moduli e non legge arbitrariamente tabelle altrui per mutarne lo stato. I servizi di query possono aggregare proiezioni autorizzate per hub e reporting. La proprietà è logica: rimane un unico database relazionale. Le operazioni che richiedono più moduli usano un orchestratore applicativo e un'unica transazione, senza ricorrere a saghe distribuite per operazioni atomiche locali.

| Modulo logico | Responsabilità e dati di competenza | Dipendenze consentite (concettuali) |
|---|---|---|
| Identity & Access | Account, ruoli, eccezioni, deleghe, sessioni, recupero, contesto autorizzativo. | Tenant/organizzazione; audit tramite porta. |
| Organization & Config | Aziende, sedi, stato attivazione, parametri, onboarding e cataloghi aziendali. | Politiche di accesso; registro modifiche. |
| Patient & Requests | Anagrafica minima, indirizzi, richieste, prestazioni e regole ricorrenti. | Organizzazione/cataloghi; geocoding via adattatore. |
| Workforce | Operatori, qualifiche, trasferimenti, turni, pause, disponibilità e import Excel. | Organizzazione, identità; segnalazione effetti su piano. |
| Fleet & Equipment | Veicoli, disponibilità, guasti, attrezzature per ruolo e checklist. | Organizzazione/qualifiche; eventi operativi. |
| Scheduling | Slot, proposte, assegnazioni, calendario, versioni, conferme, modifiche e impatti. | Richieste, risorse, regole, costi logistici e motore tramite interfacce. |
| Optimization | Preparazione scenario, algoritmo, valutazione, validazione e classificazione degli esiti. | Snapshot normalizzato e regole; nessuna scrittura diretta del piano. |
| Field Operations | Arrivo/inizio/fine/interruzione/non esecuzione, eventi operatore, istruzioni, correzioni proposte e ETA. | Piano e risorse tramite servizi autorizzati. |
| Logistics | Tempi di viaggio, geocoding, posizione veicolo, freschezza, stime e rientri. | Adattatori mappe/GPS; dati minimi. |
| Messaging & Announcements | Chat, urgenze chat, presa in carico, annunci, visualizzazioni e presenza. | Identità/sede, file e notifiche. Non richiede collegamento alle visite. |
| Notification & Sync | Notifiche applicative, push, cursor/replay, eventi client, stato delivery. | Identità, turni e servizi di dominio; non modifica direttamente il piano. |
| Attachments & Search | Metadati, upload/download, quarantena, OCR e query autorizzate. | Chat o altri casi approvati, storage adapter, accesso. |
| Reporting & Exports | KPI direzionali, report, esportazioni operative autorizzate e template. | Query/istantanee storiche da moduli competenti; nessuna scrittura nel piano. |
| Audit & Privacy | Audit protetto, storico tramite interfacce, retention, procedure GDPR, eventi sicurezza. | Identità e porte dei moduli; operazioni autorizzate. |
| Jobs & Integration | Coordinamento dei job, outbox, gateway/adattatori e monitoraggio tecnico. | Porte applicative; nessuna regola decisionale autonoma. |

**ARC-DES-005 (D) — Livelli.** Per ciascun modulo distinguere dominio/regole pure, use case, porte e adattatori (DB, HTTP, code, provider). Domain e motore non importano FastAPI, Celery o client UI. Il backend è il punto autoritativo dei comandi; il client può riprodurre controlli per usabilità senza sostituire la verifica server. Le dipendenze circolari di business (evento esecuzione → ricalcolo → nuova proposta → conferma) passano per use case ed eventi, non per import circolari di moduli. Testare le regole pure senza broker o rete.

## 6. Dati, isolamento e concorrenza

**ARC-DES-006 (V/D) — Persistenza.** Schema relazionale normalizzato, snapshot storici dei valori rilevanti e versioni ottimistiche. FK e vincoli evitano associazioni invalide; per riferimenti tenant-scoped utilizzare chiavi e controlli che includano l'ambito tenant, evitando che un ID globale sia interpretato come autorizzazione. Indici per tenant/sede/intervallo/stato e query effettive; nessuna denormalizzazione preventiva senza misura. Ricerca testuale PostgreSQL iniziale, eventuali indici OCR isolati; niente NoSQL o motore esterno di ricerca. Partizionamento e viste materializzate soltanto se misure lo giustificano. HCM-07 definirà tabelle, campi, chiavi, migrazioni e conservazione.

**ARC-DES-007 (V/D) — RLS e autorizzazioni.** Il contesto tenant è ottenuto dal server dopo autenticazione, verifica dell'account e autorizzazione della sede; mai dal solo parametro client. Impostarlo in modo transazionale e pulirlo prima del riuso di una connessione; con pool o worker paralleli testare contaminazione e rollback. Ruoli runtime senza `BYPASSRLS`, senza privilegi di proprietario delle tabelle che consentano aggiramento, e separati dal ruolo di migrazione/backup. Applicare RLS anche in query dirette, job e letture tecniche del tenant. La RLS non sostituisce le regole di sede, ruolo, assegnazione e singola operazione di HCM-04. Separare il piano di controllo del gestore piattaforma dai dati operativi; nessuna impersonazione automatica. Per manutenzione cross-tenant autorizzata definire identità e procedure dedicate con audit, senza usare un contesto universale nelle normali API.

| Superficie | Controllo obbligatorio |
|---|---|
| Tabelle e query | Tenant esplicito, RLS, autorizzazione applicativa, vincoli relazionali. |
| Job e proposte | Identità/ambito espliciti, versione e tipo di operazione; rivalidazione alla presa in carico e prima di consegnare risultato. |
| Cache e ricerca | Chiavi/scope sufficienti; invalidazione al mutare di ruoli/sedi; nessun indice globale leggibile senza filtro. |
| Eventi e WebSocket | Destinatari autorizzati, ri-verifica al cambio scope, revoca e recupero per cursore sicuro. |
| Storage ed export | Metadati, oggetto e accesso firmato autorizzati sullo stesso tenant; ri-verifica al download. |
| App offline | Solo dati dell'operatore e dello scope concesso; eliminazione/limitazione alla revoca e al trasferimento. |

**ARC-DES-008 (D) — Conferma atomica.** Una proposta contiene riferimenti alle versioni delle risorse e del piano considerati, ai parametri e alle stime utilizzate. La conferma rivalida dati ufficiali, vincoli temporali, qualifiche, assegnazioni, disponibilità, regole di comunicazione e autorizzazione; una proposta calcolata non è un lock sulle risorse. Effettuare verifica finale e scritture in una transazione con protezione contro conferme concorrenti. Adottare vincoli di esclusione sugli intervalli delle allocazioni esclusive ove esprimibili, con lock/versioni o altra strategia transazionale per vincoli combinati di percorso. Proteggere anche il conflitto inserimento simultaneo su risorse non ancora allocate: il controllo applicativo da solo non basta. Ordine coerente di acquisizione dei lock e gestione di retry/deadlock da progettare. Non attendere chiamate provider o calcolo lungo in transazioni di conferma; se i dati necessari diventano obsoleti, richiedere nuova verifica e ripetere il ciclo.

```mermaid
sequenceDiagram
    participant H as Hub
    participant A as API
    participant P as PostgreSQL
    participant W as Worker
    H->>A: Ricerca / richiesta proposta
    A->>P: Legge contesto autorizzato e versioni
    A->>W: Calcolo (diretto o via job)
    W-->>A: Proposta + evidenze di fattibilità
    A-->>H: Alternative e versioni
    H->>A: Conferma esplicita con versione
    A->>P: Transazione: controlli, lock/versioni
    alt Tutti i vincoli rispettati
        A->>P: Piano + storico + outbox nello stesso commit
        A-->>H: Conferma riuscita
    else Versione obsoleta o altro vincolo violato
        A->>P: Nessuna modifica / rollback
        A-->>H: Conflitto e nuova valutazione necessaria
    end
```

**ARC-DES-009 (V/D) — Fatti e impegni distinti.** Assenza, nuovo Excel o guasto possono rendere non fattibile un piano già confermato (CON-03); la transazione deve registrare la nuova condizione reale e il conflitto senza cancellare o riprogrammare implicitamente la visita. I vincoli di esclusione sulle allocazioni non devono impedire la registrazione delle indisponibilità reali. Trattare calendari di disponibilità e impegni come concetti distinti. Le bozze concorrenti non prenotano risorse. La prima conferma valida prevale; i conflitti successivi richiedono nuova valutazione, non sovrascrittura. Tutte le modifiche a orario concordato, operatore e mezzo passano dai servizi di Scheduling autorizzati; ETA e orari effettivi non sostituiscono il concordato.

## 7. Motore di pianificazione e ottimizzazione

**ARC-DES-010 (V) — Motore unico adattivo.** Algoritmi Python, OR-Tools CP-SAT e Routing; HiGHS soltanto se risulta opportuno e senza licenza solver commerciale onerosa. Selettore deterministico per classi di problemi, senza scelta del metodo da parte dell'amministrativo. Input immutabile/versionato e normalizzato; output strutturato con proposta, esito, motivazione, metriche, assunzioni e versioni. Il motore non contatta direttamente provider, non legge dati clinici e non conferma visite. Il backend prepara tempi di viaggio e disponibilità; il motore riceve dati sufficienti, non nomi pazienti o recapiti quando bastano identificativi.

| Classe | Strategia architetturale | Vincolo |
|---|---|---|
| Prenotazione ordinaria | Slot deterministici, costo incrementale e filtro risorse; lavoro rapido diretto se misurato come tale. | Non riordinare confermate; griglia 15 min, verifica viaggi e rientro. |
| Urgenza | Inserimento progressivo territorio/sede, valutazione soglie; ricerca locale selettiva. | CON-01 e CON-05; nessun ritardo oltre limite, nessun cambio accordo implicito. |
| Ritardo assorbito | Aggiornamento ETA e controlli; niente solver pesante. | Segnalare rischio per accordi anche se non si ripianifica. |
| Assenza/guasto | Euristiche e CP-SAT, confronto fino a tre scenari quando previsto. | Risorse/turni/mezzi, rientro e approvazione umana. |
| Ricorrenze | Costruzione selettiva sulle disponibilità note, preferenza continuità entro tolleranza. | Orizzonte 7 giorni non è limite prenotazioni. |
| Scenari complessi | Ottimizzazione vincolata entro limiti di tempo e risorse. | Stabilità piano, confronto significativo, nessuna garanzia di ottimo non provato. |

**ARC-DES-011 (V/D) — Validatore indipendente.** Verificare ogni proposta con regole indipendenti dall'algoritmo che l'ha generata: qualifiche, sovrapposizioni, veicoli, tempi inclusi viaggi/rientro, pause, finestre, sede, attrezzature, soglie urgenti e vincoli di sincronizzazione. Validatore e solutore devono condividere specifiche/semantica, ma non una semplice funzione che restituisce la validità dichiarata dal solver. Ripetere la verifica finale sulle versioni correnti nella conferma. Risultato ottimo, fattibile, infattibile provato, timeout con incumbent, timeout senza incumbent, errore tecnico: distinti. Un timeout senza incumbent non prova l'impossibilità. HCM-06 formalizzerà funzione obiettivo lexicografica, tolleranze, buffer, soglie, equità dei job e scenari; nessun coefficiente è fissato qui.

## 8. Job asincroni, priorità e affidabilità

**ARC-DES-012 (V) — Code.** Celery/RabbitMQ; PostgreSQL conserva lo stato autorevole del job e dei risultati, incluse versioni input, contesto, esito e motivazione. I nomi delle code e i processi seguenti sono convenzioni D, non configurazioni definitive. La sola priorità numerica nel broker non garantisce preemption o capacità riservata; usare worker/pool dedicati o riserva misurata, limiti di concorrenza e controllo della prefetch per proteggere P1.

| Classe | Carichi principali | Politica |
|---|---|---|
| P1 | Urgenze, assenze, guasti con impatto significativo | Capacità riservata; risposta prioritaria, limiti per tenant e lavoro. |
| P2 | Slot ordinari e ripianificazione ordinaria | Servizio normale con limite concorrenza e controllo stabilità. |
| P3 | Controlli D-1/pre-giornata, ricorrenze, import Excel | Pianificare e deduplicare; non bloccare P1/P2. |
| P4 | Statistiche su richiesta ed export | Risorse contenute, nessuna elaborazione continua dei KPI. |

OCR, scansione file, retention, notifiche e consegna outbox sono attività tecniche da collocare per SLA e costo; non saturare pool urgente. Le notifiche e l'applicazione delle revoche non devono attendere la fine di report o calcoli lunghi. Definire capacità minima per lavori ordinari e anti-starvation evitando P4 indefinitamente bloccata. Le attività periodiche hanno una singola responsabilità di scheduling o dedup coordinato, non duplicazione per ogni replica. Gli aggiornamenti urgenti chat non equivalgono a urgenze del solver.

**ARC-DES-013 (D) — Semantica job.** Creazione autorizzata e persistita, pubblicazione affidabile, esecuzione idempotente, risultato persistito, acknowledgment; nessuna garanzia di exactly-once del trasporto. Identificativo stabile e dedup per evento o richiesta; tentativi limitati con backoff e jitter dove appropriato. Distinguere errori transitori, errori permanenti, input obsoleto, revoca e timeout; evitare retry infiniti. Lavori interrotti per crash devono essere recuperabili o riconciliati. Un eventuale retry di una conferma non crea nuove visite; non ripetere azioni esterne non idempotenti in modo cieco. Stato tecnico dei job distinto dallo stato della richiesta/visita. Controllare il contesto e l'attualità del risultato prima di renderlo visibile all'utente. HCM-08 specificherà contratti e semantica dei job; HCM-10 il dimensionamento.

## 9. Eventi, realtime e notifiche

**ARC-DES-014 (V/D) — Transactional outbox.** Ogni modifica rilevante al piano deve registrare il fatto e gli eventi da distribuire nello stesso commit PostgreSQL. Un publisher legge solo eventi committati, pubblica con conferma broker e gestisce duplicati; i consumer deduplicano per ID e usano versioni/ordinamento per aggregato. Un crash tra invio e marcatura può causare duplicato, non deve perdere l'evento. Contratti minimi proposti: ID evento, tipo/versione schema, tenant/scope, riferimento oggetto, versione, timestamp e correlation ID; payload minimizzato. Non full event sourcing: lo stato corrente e lo storico autorizzato rimangono nel database.

| Evento concettuale (D) | Effetto consentito |
|---|---|
| Visita confermata/modificata | Aggiorna hub/app immediatamente se online; recuperabile via sync. |
| Turno importato/risorsa indisponibile | Rileva impatti, segnala e avvia proposta; non cancella impegni. |
| Fine visita/ritardo | Aggiorna stime; calcolo selettivo su impatto reale. |
| Messaggio/annuncio creato | Aggiorna canali autorizzati; push soltanto durante turno. |
| Delega/sessione/tenant revocato | Invalida contesti, canali e accessi; offline secondo scadenze. |
| Allegato validato | Rende accessibile il file autorizzato, non prima. |

**ARC-DES-015 (D) — Realtime.** REST è canale di lettura ufficiale e mutazione; WebSocket accelera aggiornamenti, presenza e avvisi. Con replica multipla garantire fan-out verso le istanze con sessioni interessate (una singola coda competing-consumers non invia automaticamente a ogni replica); progettare instradamento per ambito e recovery. Autenticare handshake, verificare origine ove applicabile, autorizzare ogni sottoscrizione, revocare accessi aperti. In caso di connessione interrotta usare REST incrementale con cursori scope-aware o snapshot autorizzato quando il cursore non è più valido. Nessun affidamento su ordine globale dei messaggi o consegna WebSocket garantita; riaggiornare il dato autoritativo. Distinguere pubblicato, consegnato, visualizzato e risolto secondo HCM-02.

**ARC-DES-016 (V/D) — FCM.** Push è segnale per aggiornare l'app, non fonte autorevole. Applicare il turno effettivo, incluse pause interne ma non intervalli tra turni spezzati, al momento dell'invio; gestire trasferimenti, dispositivi/sessioni revocati e notifiche in coda. Usare contenuti minimi, preferibilmente avvisi senza dati personali in lock screen. TTL, rinnovo token e soppressione di notifiche tardive da verificare sul provider e sui dispositivi: non si può garantire un orario esatto di ricezione né che un push già accettato dal provider sia revocabile. Recupero dei messaggi all'inizio del turno anche se il push non viene consegnato. Non introdurre escalation temporizzate non approvate o telefonia integrata.

## 10. Architettura dell'hub amministrativo

**ARC-DES-017 (V/D) — SPA React/TypeScript.** Vite per build, routing client e caricamento differito dei moduli. Il backend serve dati/API, non impone SSR. Layout e componenti accessibili e riusabili; moduli calendario, tabella, mappa, dashboard, pannelli di dettaglio, notifiche, chat, configurazione e reporting secondo HCM-09. Separare dati server, stato di navigazione, preferenze locali, bozze personali persistite e sessione. TanStack Query gestisce cache server-side nel client e invalidazione; Zustand è candidato per stato puramente UI, non copia globale del database. Tipi TypeScript da OpenAPI, con build/test che evidenzino drift dei contratti; tipi statici non sostituiscono validazione runtime. Gli errori e i conflitti devono essere comprensibili: evitare UI che indica una modifica riuscita prima del commit autorevole.

La selezione obbligatoria di azienda/sede si riflette in query, cache, sottoscrizioni e link; un cambio sede interrompe richieste/sottoscrizioni precedenti e non mostra temporaneamente dati di altro contesto. Le notifiche di altre sedi autorizzate della stessa azienda possono essere visibili senza aprire automaticamente permessi operativi; un click cambia contesto e ri-verifica accesso. Bozze e viste personali restano riferite alla sede e all'utente. Le statistiche direzionali si caricano solo su richiesta, separate dalle metriche operative di dashboard; nessuna schermata o route client rende autorizzata un'API. Logout e revoca svuotano dati in memoria e cache pertinenti; non prevedere cache browser persistente di dati personali non necessaria. Gestione delle sessioni e protezione CSRF/XSS dipendono dal meccanismo token/cookie da definire in HCM-08; rispettare HCM-04, non introdurre logout per sola inattività.

## 11. Architettura Android e funzionamento offline

**ARC-DES-018 (V) — Build Android autonoma.** React Native/TypeScript/Expo, con supporto ai moduli nativi necessari. Expo Go resta strumento dimostrativo; build APK/AAB installabile e test su dispositivi Android reali. Nessun servizio cloud Expo a pagamento obbligatorio. Le librerie candidate per SQLite cifrato, mappe, notifiche e Keystore devono essere provate sulla stessa combinazione di runtime e sistema operativo supportato. Non presupporre che ogni dipendenza funzioni in Expo Go o con qualsiasi modalità di build. Nessuna versione minima Android è fissata in HCM-05.

**ARC-DES-019 (V/D) — Offline-first.** Database locale SQLite cifrato, SQLCipher candidato; chiavi protette mediante Android Keystore (libreria di accesso da validare); niente esportazione in backup personali. Dati minimi di agenda, dettagli autorizzati, istruzioni, checklist, comunicazioni e stato della sincronizzazione. Token/chiavi non memorizzati in chiaro nella DB locale né nei log; protezione biometrica locale facoltativa, blocco schermo e titolo offline a validità limitata secondo HCM-04. La cache non amplia lo scope e non rende fattibile una visita bloccata. Dati mappe/cache percorso solo nei limiti contrattuali e tecnici; nessuna promessa di funzionamento offline dell'app Google Maps o dell'SDK quando dati mappa non disponibili. Conservare indirizzo e istruzioni essenziali accessibili offline nel perimetro approvato.

Il server conserva stato ufficiale. L'app registra prima localmente le azioni offline autorizzate e mostra la pendenza fino all'esito server. Proposta di envelope evento (non schema API definitivo): ID UUID persistente, tipo e versione schema, riferimento oggetto e sua versione osservata, timestamp evento e contesto dispositivo/sessione; il server verifica tenant, account, assegnazione e regole. Timestamp device non prova da solo l'orario reale, il turno o la validità della credenziale; preservare il dato dichiarato e quello ricevuto dal server secondo HCM-07. Eventi ammessi: arrivo, inizio/fine, interruzione/non esecuzione, checklist, segnalazioni e correzioni indirizzo proposte, comunicazioni e altri eventi autorizzati. Niente ripianificazione autonoma offline.

```mermaid
sequenceDiagram
    participant M as App Android
    participant L as DB locale cifrato
    participant A as API REST
    participant P as PostgreSQL
    M->>L: Evento autorizzato + ID stabile
    Note over M,L: Offline: azione in coda, UI pendente
    M->>A: Riconnessione, verifica sessione e scope
    alt Accesso valido
        M->>A: Sincronizzazione incrementale / invio pendenti
        A->>P: Dedup, verifica versione e regole
        alt Compatibile
            A->>P: Applica una sola volta e registra esito
            A-->>M: Ack e aggiornamenti
        else Conflitto incompatibile
            A-->>M: Esito esplicito, gestione autorizzata
        end
        M->>L: Aggiorna cache e stati coda
    else Revoca o scadenza
        A-->>M: Applica restrizioni e procedura HCM-04
        Note over M,L: Nessun upload ordinario con accesso revocato
    end
```

Il diagramma non fissa l'ordine completo pull/push né la gestione delle evidenze pendenti in caso di revoca, wipe o aggiornamento obbligatorio: questi aspetti sono TBD-09/10 e HCM-08. Compatibilità degli eventi valutata per tipo e regole di dominio, non con una generica strategia last-write-wins. Incompatibilità è segnalata e trattata con i permessi previsti; non sovrascrivere piano o dati ufficiali. Riprova con ID invariato e ACK persistente; dedup non limitato alla vita del processo API. Se una risposta è persa dopo il commit, il secondo invio restituisce esito coerente senza duplicare l'azione. Gli allegati hanno un ciclo di upload distinto, con verifica dell'accesso prima del completamento.

**ARC-DES-020 (V/D) — Offline e riassegnazioni.** Pubblicazione immediata del piano confermato non equivale a consegna offline; l'hub mostra la mancata consegna. Per riassegnazione critica il nuovo incarico non diventa eseguibile senza verifica amministrativa che il precedente operatore sia stato informato (CON-02). Nessun semplice ack tecnico costituisce automaticamente questa verifica. Alla riconnessione, un evento tardivo della precedente assegnazione può descrivere un fatto reale: il sistema lo tratta come conflitto/evidenza secondo regole autorizzate, senza far rivivere l'incarico né far partire una seconda visita. La scadenza del titolo offline limita il rischio di revoca non ricevuta, non lo azzera; nessuna promessa di wipe istantaneo offline.

## 12. Integrazioni, GPS e mappe

**ARC-DES-021 (V/D) — Adattatori.** Contratti specifici e indipendenti dai SDK provider, implementati all'interno del monolite/worker. Non creare un marketplace di connettori, una piattaforma integrazioni generalista o una seconda implementazione operativa per ogni provider. Normalizzare input, output, errori, timeout, limiti, eventuale freschezza e correlation ID; tenere credenziali server in gestione segreti e limitare quelle client per app/origine/API. Retry selettivo e bounded; backoff e circuit breaker per servizi degradabili. Misurare costi e anomalie senza disattivare automaticamente un servizio per soglie economiche arbitrarie. Chiamate esterne fuori dalle transazioni di conferma; distinguere stime valide e dati insufficienti. HCM-08 dettaglierà specifiche, autenticazione, quote, error mapping e test contrattuali.

| Integrazione | Input minimo / output | Comportamento al guasto |
|---|---|---|
| Google Geocoding | Indirizzo necessario / coordinate e qualità esito; no nominativi e note cliniche. | Segnalare ambiguità/errore, non accettare posizione inventata. |
| Google Routes | Origine/destinazione, partenza stimata, parametri percorso; restituisce stime di viaggio. | Riutilizzo solo dati ancora validi e consentiti; se insufficiente non confermare nuova assegnazione interessata. |
| Google Maps JS/Android | Marker, percorsi e mappe secondo necessità del client. | Mantenere dati testuali/agenda; indicare indisponibilità della mappa. |
| Google Maps esterno | Destinazione per navigazione tramite Maps URL. | Percorso/navigazione dipendono dall'app esterna; no promessa di ritorno ETA al backend. |
| Servizio GPS candidato | ID tracker, posizione veicolo, timestamp e qualità secondo contratto. | Ultima posizione nota e timestamp; alert staleness, nessuna posizione simulata. |
| FCM | Token dispositivo e payload minimo. | Conservare notifica applicativa e recupero REST; nessuna garanzia di consegna istantanea. |
| Email | Indirizzo verificato e comunicazione di recupero con link sicuro. | Errore e retry controllato, nessuna attivazione automatica utente; reset manuale resta disponibile. |
| Object storage | Chiavi oggetti, metadata autorizzati, upload/download limitati. | Segnalare indisponibilità file, non bloccare agenda o solver non dipendente dal file. |
| Excel | File turni, mapping, anteprima, errori, conferma. | Import fallito non cambia piano; nessun parser universale AI. |
| API turnazione/PAI/clinica | Solo confini di estendibilità futura. | Non incluse in v1, nessun invio o recupero clinico. |

### 12.1 GPS veicolare

**ARC-DES-022 (V/D) — Fonte e flusso.** Tracker dedicato 4G/SIM → piattaforma di raccolta (Traccar candidato) → adattatore HomeCare → posizione corrente autorizzata, hub ed eventuali valutazioni ETA selettive. Mappatura tracker-veicolo esclusiva nel periodo; associazione operatore-veicolo deriva dal piano e non prova posizione effettiva di una persona. Verificare autenticità del dato secondo protocollo, ordinamento, timestamp, duplicazioni e freschezza; impedire che un dato vecchio sovrascriva la posizione nuova. La modalità push/pull da Traccar, frequenza, accesso e limitazioni del tracker sono da provare. Nessun GPS continuo dello smartphone; uso locale per mappa/navigazione/prossimità nei limiti autorizzati, con conferma arrivo e fallback manuale. Nessuna raccolta completa delle tracce, nemmeno tramite retention predefinita del servizio esterno, log, code o copie. Solo posizione corrente e metriche logistiche lecite; progetto privacy end-to-end da validare prima dell'attivazione, incluse pause e fuori turno. Fino alla verifica usare dati sintetici/test autorizzati, non tracking reale del personale. Non includere dati clinici nella richiesta alle mappe. L'eventuale impossibilità del candidato di rispettare minimizzazione richiede altra implementazione conforme o decisione esplicita, non deroga silenziosa.

### 12.2 Contenimento delle chiamate e qualità dei dati

Filtrare risorse incompatibili prima di calcolare percorsi; richiedere stime solo per tratte rilevanti e orari di partenza pertinenti. Evitare ricalcoli generalizzati ogni posizione ricevuta; soglie e trigger per ETA e ripianificazione sono descritti in HCM-03/06. Non implementare provider secondario o motore di navigazione proprietario v1. Non usare dati di routing scaduti o cache non consentita dai termini del provider; verificare esplicitamente le condizioni contrattuali per ogni tipologia di dato. Un incremento costi genera un avviso e analisi, non cutoff automatico; limiti tecnici del provider possono comunque causare errori reali, gestiti come indisponibilità. Nessun valore tariffario viene fissato qui.

## 13. Storage, ricerca, cache e reporting

**ARC-DES-023 (V/D) — Ciclo di vita oggetti.** Metadata e accesso autorevoli in PostgreSQL; oggetto in storage compatibile S3. Ciclo proposto: richiesta upload autorizzata → oggetto in area/condizione non accessibile agli utenti → verifica dimensione/formato e completamento → scansione antivirus → stato disponibile o rifiutato/quarantena → eventuale OCR/indicizzazione → conservazione/scadenza secondo regole. Un URL firmato è una capability temporanea, non un nuovo diritto: generarlo solo dopo autorizzazione, limitarlo a oggetto/azione e durata, non inserire dati personali nel path, non loggarlo. Verificare revoca/limiti di un URL già emesso; minimizzare la finestra residua con durata limitata e accesso mediato dove necessario. Upload interrotti o orfani si riconciliano; nessuna transazione DB lasciata aperta durante trasferimento. Per file in quarantena non generare preview/download utente. Scansione, OCR e parser operano con risorse limitate e senza credenziali eccedenti; gestire file malevoli, archivi espansi, PDF e immagini complesse. Dimensioni/formati consentiti, timeout e durata URL TBD-23. Nessun caricamento documenti clinici come funzionalità prevista.

Ricerca avanzata chat per contenuto testuale, allegati e OCR ove approvato; indicizzazione asincrona, filtro autorizzativo anche sui risultati, snippet e conteggi. Nessun motore di ricerca esterno iniziale. La rimozione lecita di un file riguarda anche preview, testo estratto, cache e indice; eventuali copie protette seguono politica backup/retention. Report e export temporanei sono oggetti sensibili: controllare ruolo e scope all'avvio job, generazione, presentazione e download, cancellarli secondo durata stabilita. L'export operativo autorizzato non conferisce accesso ai KPI direzionali.

**ARC-DES-024 (V/D) — Cache selettiva.** Client query cache, cache Python locale per dati adatti e indici DB; Valkey soltanto dopo benchmark. Identificare chiave, ambito, origine, scadenza, invalidazione, effetto di guasto e policy dati prima di introdurre cache. Chiave include tenant, sede, utente/permessi quando necessari, versione e parametri rilevanti; non condividere una risposta personalizzata tra utenti per mera uguaglianza della URL. In presenza di aggiornamenti da altre istanze usare eventi per invalidare, e verifica autorevole alla conferma. Se cache indisponibile, leggere origine autorizzata o restituire indisponibilità specifica; nessuna conferma basata su cache obsoleta. Cache di dati Google soltanto nei limiti verificati. Non usare Redis/Valkey come fonte primaria di pianificazione o broker alternativo aggiuntivo.

**ARC-DES-025 (V/D) — Statistiche.** Job P4 su domanda con query bounded e aggregazione in PostgreSQL, eventuale cache temporanea per risultati autorizzati. Parametri economici storici e distinguibilità stimato/effettivo; no KPI calcolati continuamente, data warehouse o BI separato in v1. Aggregazione multisede di una azienda senza duplicare risorse trasferite; nessun ranking individuale o obiettivi performance. HCM-11 fissa denominatori, formule e attribuzioni. Limiti di CPU, RAM, connessioni e durata evitano che report gravosi compromettano dispatch; una query pesante non diventa leggera solo perché eseguita in worker. Nessuna cancellazione automatica di un piano per un errore di report.

## 14. Sicurezza architetturale e continuità

**ARC-DES-026 (V/D) — Difesa multilivello.** Applicare HCM-04 a tutti gli ingressi; TLS, password hash moderno, segreti/TOTP protetti, autorizzazioni per azione e risorsa, rate limit, sessioni persistenti a scadenza massima, più sessioni revocabili e 2FA TOTP facoltativa secondo decisione vigente. Biometria locale separata. Il rischio residuo di 2FA non obbligatoria e sessioni persistenti resta segnalato; un'eventuale modifica sostanziale per ruoli privilegiati va sottoposta al titolare. Non usare token con permessi incorporati irrevocabili per lungo tempo; verificare attualità dei permessi e disattivazioni al backend. HCM-08 definisce cookie/token e refresh, recovery, handshake, revoche e controlli anti-CSRF/replay. Le chiavi SDK client non sono segreti equivalenti alle chiavi server: limitarne privilegi e uso. Nessun accesso automatico del gestore piattaforma ai contenuti tenant. Non scambiare la possibilità tecnica di accesso di un operatore infrastrutturale per autorizzazione aziendale.

**ARC-DES-027 (V/D) — Dati e ambienti.** Separare dev/staging/prod, database, broker, storage, segreti, chiavi firma e account tecnici; sintetici o realmente anonimizzati in ambienti non produttivi. In produzione infrastruttura centrale e copie nello SEE; servizi esterni soggetti a verifica di accordi, trasferimenti e minimizzazione. Cifratura in transito e a riposo, KMS/Secret Manager e chiavi controllate dall'organizzazione secondo HCM-04, Keystore mobile. Non imporre cifratura applicativa di ogni colonna o chiave dedicata per azienda senza analisi rischio. Audit accessi ed export distinto da log tecnici e storico operativo; procedure GDPR autorizzate possono incidere sul dato quando lecito senza rendere lo storico liberamente modificabile (CON-07). Nessuna nuova funzionalità clinica. I dati reali non entrano nell'ambiente prima dei gate privacy/sicurezza.

**ARC-DES-028 (V/D) — Backup e recovery.** Copie complete giornaliere e incrementali/PITR, cifrate e isolate, monitoraggio automatico e test di ripristino. PostgreSQL, file e metadati, configurazione necessaria, account, audit e informazioni per ricostruire infrastruttura/app. Verificare coerenza tra DB e oggetti, chiavi di decifratura, recupero job/outbox ed eventi pendenti app. Dopo restore non ripubblicare ciecamente vecchi eventi o rendere di nuovo disponibili dati già rimossi lecitamente; riconciliare stato, revoche, retention e dispositivi prima della ripresa. Nessun backup completo delle tracce GPS. Restore solo tecnico autorizzato, non da hub, nessun failover/HA automatico iniziale. App offline può continuare funzioni autorizzate finché titolo valido; non garantire nuove conferme durante indisponibilità server. RPO 5 min e RTO 2 h sono obiettivi preliminari, non SLA dimostrati. HCM-10 dettaglierà copie, restore, DR, costi e prove.

## 15. Osservabilità e controllo delle risorse

**ARC-DES-029 (V/D) — Telemetria.** Stack OpenTelemetry, Prometheus, Grafana, Loki, Tempo, Alertmanager, Structlog. Usare correlation ID per API, job, provider ed eventi, evitando di propagare contenuti personali ai backend tecnici. Tracce e log non contengono nomi pazienti, indirizzi, messaggi, coordinate puntuali, credenziali, link firmati, token o payload completi; eventuali ID tecnici pseudonimi sono comunque trattati come dati potenzialmente personali. Metriche con cardinalità controllata (non ID paziente, visita, operatore o sessione come label), campionamento e retention limitati. Audit di sicurezza direzionale distinto dalla telemetria; accesso tecnico esplicito, nessuna esposizione di metriche individuali del personale.

| Area | Metriche candidate per test e monitoraggio |
|---|---|
| API e realtime | Latenza per classe, p95, errori, connessioni, lag eventi, reconnect. |
| Database | Connessioni/pool, durata query, lock/deadlock, spazio, replica/backup ove applicabile. |
| Code e solver | Backlog, età job, durata per classe, retry, timeout, esito, CPU/RAM, gap se disponibile. |
| Sync app | Pendenti in aggregato, ritardi, conflitti, duplicati, errori e versioni app. |
| Provider | Latenza/errori/quote, richieste, spesa, staleness GPS in aggregato. |
| Storage e OCR | Spazio, upload falliti, quarantena, backlog scansioni/OCR, tempi elaborazione. |
| Continuità | Esito e freschezza backup, test restore, spazio, errori critici. |

Gli alert tecnici vanno a personale autorizzato e non equivalgono alle notifiche operative in hub. Monitorare anche saturazione di DB/CPU dovuta ai worker P4, non solo il conteggio messaggi. Campionamento e invio asincrono con limiti affinché telemetria indisponibile non blocchi operazioni normali; l'audit obbligatorio, invece, non può essere silenziosamente scartato. Soglie, ruoli tecnici, canali e budget HCM-10/14. Dati di utilizzo del sistema non costituiscono valutazione individuale degli operatori.

## 16. Distribuzione, repository e ciclo di rilascio

**ARC-DES-030 (V/D) — Deployment modulare.** Docker Compose, immagini OCI, registry protetto, reverse proxy Nginx candidato, scansione immagini e persistenza fuori dai container. API, worker per classe, broker e servizi tecnici separabili; PostgreSQL/object storage possono essere servizi gestiti o componenti distribuiti conformi alle decisioni. Non presumere un server per componente: la collocazione dipende da misure, isolamento risorse, gestione, costi e requisiti di continuità. Inizialmente niente Kubernetes, HA/failover automatico, obbligo Docker Desktop o piattaforma costosa definitiva. Nessuna porta DB/broker/storage amministrativo esposta pubblicamente; reti interne, minimi privilegi, accessi di manutenzione autorizzati. Health/readiness e riavvio controllato, dipendenze disponibili, migrazioni esplicite; non assumere che restart risolva perdita di dati. Scalare worker e API separatamente mantenendo limiti DB e provider; testare fan-out WebSocket con più repliche. HCM-10 definirà topologia fisica e configurazioni.

Struttura monorepo proposta (D), da armonizzare con l'Agent Harness prima di creare codice:

```text
homecare-management/
  backend/             # API, moduli di dominio, accesso dati, job e adattatori
  optimization/        # motore, selettore, algoritmi, validatore, benchmark
  frontend/            # hub React/TypeScript
  mobile/              # Android React Native/Expo
  packages/            # tipi API generati e componenti condivisi ove compatibili
  infrastructure/      # definizioni deployment, configurazioni senza segreti
  observability/       # dashboard, regole alert e configurazioni telemetria
  tests/               # suite trasversali e dati sintetici riproducibili
  docs/                # HCM-01–16 e decisioni versionate
  scripts/             # procedure tecniche riproducibili
  .github/             # workflow e template di governance
```

Le librerie pure condivise non duplicano la fonte normativa dei vincoli. I tipi generati API sono versionati o rigenerati in CI secondo regola HCM-16/08; evitare divergenza manuale. Non mettere segreti o dati di produzione in repository. La struttura non è una modifica effettuata al repository reale.

**ARC-DES-031 (V/D) — Delivery controllata.** GitHub privato, SemVer, GitHub Actions candidato. Integrazione → test/scansione → build riproducibile → staging → evidenze → approvazione umana → produzione. Un test bloccante fallito, una vulnerabilità critica nota irrisolta o un difetto di isolamento impedisce release. Migrazioni Alembic compatibili e testate; modifiche incompatibili richiedono strategia di migrazione/compatibilità, non affidarsi a rollback di binari per annullare dati già modificati. Versionare API ed eventi; preservare app Android precedenti durante finestra di compatibilità definita, incluse code offline e versioni schema. Le versioni definitive dei framework non sono stabilite. Rilascio produzione autorizzato soltanto dopo completamento funzionalità, verifiche e responsabilità definite.

**ARC-DES-032 (V/D) — Distribuzione Android.** Google Play download pubblico con accesso esclusivamente per account autorizzati; AAB produzione, Play App Signing, APK firmati per dev/staging ed eccezioni; identificativi applicativi e credenziali separati per ambiente. Aggiornamento raccomandato non bloccante, obbligatorio soltanto per sicurezza o incompatibilità reale, versione minima gestita lato server; politica di compatibilità e trattamento degli eventi pendenti documentati prima del rilascio. Consentire normalmente di completare visita in corso prima di aggiornamento obbligatorio, nel limite della sicurezza: caso di revoca/vulnerabilità critica va disciplinato da HCM-04/08 e non lasciato a scelta arbitraria del client. Non promettere disponibilità immediata di una build sui dispositivi o installazione in automatico. Niente MDM o updater proprietario; cloud EAS non obbligatorio. Verificare signing, SDK/target API e requisiti Play effettivi prima della distribuzione.

## 17. Comportamento in condizioni degradate

| Evento | Comportamento architetturale | Non consentito |
|---|---|---|
| Worker P1 in crash | Job persistito, recupero/errore esplicito, riprova controllata; nessun impegno da sola proposta. | Dichiarare infattibile perché solver non ha risposto. |
| Broker non disponibile | Commit di operazioni locali ammissibili con outbox persistente; distinguere job accettato da elaborazione, alert tecnico; retry dopo recovery. | Perdere eventi committati o fingere notifiche consegnate. |
| PostgreSQL indisponibile | Nessuna nuova conferma ufficiale; errori espliciti, app offline secondo regole. | Scritture autorevoli sulla cache. |
| WebSocket interrotto | REST e recupero incrementale. | Credere che nessun evento sia avvenuto. |
| FCM assente o tardivo | Notifiche applicative recuperabili; stato coerente, soppressione fuori turno per quanto controllabile. | Considerare push come conferma di lettura. |
| GPS assente/stale | Ultima posizione con timestamp, alert e gestione manuale, nessuna coordinata inventata. | Ripiegare sul GPS continuo del telefono. |
| Routes/Geocoding indisponibili | Degradare funzioni dipendenti e impedire conferma senza stima valida; preservare confermate. | Tempi manuali inventati o provider alternativo automatico non approvato. |
| Storage/OCR indisponibile | Alert/retry, allegati indisponibili o in attesa; altre funzioni non dipendenti operative. | Esporre file non scansionato o indice non autorizzato. |
| Report saturo | Limitare coda/risorse e mantenere priorità operative. | Affamare P1 o creare KPI continui per aggirare coda. |
| Dispositivo perso/offline | Revoca, scadenza titolo, wipe alla connessione secondo HCM-04; esito pendenti gestito. | Garantire cancellazione remota immediata senza rete. |
| Aggiornamento app incompatibile | Gestire versioni, comunicazione update e dati pendenti secondo politica. | Resettare coda per comodità o autorizzare accesso revocato. |
| Restore | Riconciliare stato, oggetti, outbox, revoche e retention; riaprire traffico dopo verifica. | Rieseguire indiscriminatamente eventi o ripristinare dati lecitamente cancellati come attivi. |

La matrice non promette alta disponibilità automatica; definisce effetti ammessi e limiti di correttezza durante guasti. Durate e ripristino dipendono da HCM-10 e dai test.

## 18. Validazione architetturale

Scenari da realizzare in HCM-14; qui sono criteri di verifica progettati, non risultati di esecuzione.

| ID | Scenario | Esito osservabile |
|---|---|---|
| ARCH-VAL-001 | Avviare calcolo pesante e misurare API con carico concorrente. | Processo API non esegue il calcolo bloccante; isolamento misurato e target verificati. |
| ARCH-VAL-002 | Saturare P4, poi inoltrare P1 e P2. | Capacità urgente disponibile, lavoro ordinario non affamato indefinitamente. |
| ARCH-VAL-003 | Confermare due proposte incompatibili per medesimo operatore/mezzo simultaneamente. | Una sola nuova allocazione valida; seconda in conflitto con dati aggiornati. |
| ARCH-VAL-004 | Importare nuovo Excel che rende non fattibile visita confermata. | Nuova disponibilità registrata, conferma preservata, alert/proposta, nessuna cancellazione silente. |
| ARCH-VAL-005 | Tentare letture e scritture cross-tenant con ID indovinati, link o scope alterato. | Nessun dato/operazione autorizzata indebitamente. |
| ARCH-VAL-006 | Riutilizzare connessione DB dopo rollback e tenant diverso. | Nessun contesto precedente riutilizzato; RLS applicata. |
| ARCH-VAL-007 | Modificare delega/sede durante job, WebSocket e download. | Risultato e nuovi accessi rispettano autorizzazioni correnti; limite URL già emessi documentato. |
| ARCH-VAL-008 | Arrestare publisher dopo commit, prima e dopo invio broker. | Eventi recuperabili; duplicati non provocano doppie mutazioni. |
| ARCH-VAL-009 | Arrestare worker durante job e riprovare lo stesso ID. | Esito persistente, dedup/recupero senza perdita silente o nuova conferma. |
| ARCH-VAL-010 | Riconnettere client dopo eventi persi e con più repliche API. | Catch-up corretto, fan-out autorizzato e versioni coerenti. |
| ARCH-VAL-011 | Registrare eventi offline da due dispositivi, perdere ACK e inviare duplicati. | Una sola applicazione per ID; incompatibilità segnalate senza sovrascrittura silente. |
| ARCH-VAL-012 | Riassegnare visita a operatore nuovo mentre il precedente è offline. | Nuovo incarico non eseguibile finché comunicazione verificata (CON-02). |
| ARCH-VAL-013 | Revocare sessione/tenant durante offline e far scadere il titolo. | Nessuna autorizzazione offline indefinita, revoca applicata al reconnect e pendenti gestiti. |
| ARCH-VAL-014 | Simulare fine turno e pausa tra turni spezzati con messaggio urgente. | Push non inviato fuori turno; messaggio conservato e recuperabile; ritardi provider trattati. |
| ARCH-VAL-015 | Inviare file malevolo di test, URL scaduto, oggetto altro tenant e OCR non autorizzato. | Quarantena, accessi negati e nessuna fuga tramite ricerca. |
| ARCH-VAL-016 | Modificare una risorsa mentre cache contiene disponibilità precedente. | Conferma rivalidata e conflitto impedito; guasto cache non aggira validazione. |
| ARCH-VAL-017 | Indisponibilità Routes e aumento richieste provider. | Alert e degradazione selettiva; nessuna nuova conferma con dati insufficienti. |
| ARCH-VAL-018 | Inviare GPS obsoleto/duplicato e simulare tracker irraggiungibile. | Timestamp corretto, alert, posizione corrente non sovrascritta da dato vecchio, nessun tracciato completo. |
| ARCH-VAL-019 | Terminare solver con e senza incumbent; forzare proposta non valida. | Classificazione distinta e validatore indipendente impedisce conferma. |
| ARCH-VAL-020 | Verificare logs/traces e cardinalità metriche sotto stress. | Nessun contenuto personale superfluo o segreto; overhead misurato. |
| ARCH-VAL-021 | Restore DB/file e confronto con eventi, revoche e cancellazioni successive. | Recovery coerente, nessuna riattivazione indebita, misurazione RPO/RTO. |
| ARCH-VAL-022 | Ricreare container e scalare worker in staging. | Dati persistenti e job affidabili, separazione ambienti, risorse controllate. |
| ARCH-VAL-023 | Fallire test CI, migrazione e simulazione rollback. | Release bloccata; nessuna migrazione/rollback non compatibile attuata automaticamente. |
| ARCH-VAL-024 | Build Android standalone e aggiornamento con pendenti offline. | App installabile senza Expo Go, cache cifrata e pendenti preservati secondo sicurezza. |
| ARCH-VAL-025 | Eseguire build con contratto API incompatibile e test con dati sintetici. | Drift rilevato, evidenze riproducibili, nessun dato reale in staging. |

Target preliminari provenienti da REQ-ARC-019: zero violazioni hard/doppie assegnazioni/cross-tenant/perdita sync normale/vulnerabilità critiche note, p95 API 500 ms, slot 5 s, locale 15 s, giorno 60 s, RPO 5 min, RTO 2 h. Le metriche temporali richiedono definizione di carico, ambiente, mix casi, inclusione chiamate provider e percentile; nessun numero costituisce una promessa o un valore di configurazione definitivo. Test benchmark con generatore sintetico e seed riproducibili, clock simulato, mock esterni e prove reali limitate autorizzate. Load, stress, spike, soak e failure test; validazione indipendente del solver e test negativi di sicurezza. La validazione su infrastruttura definitiva è distinta dai test locali/staging; dimensionamento dopo risultati. Il piano di prova esecutivo è HCM-14.

## 19. Tracciabilità delle decisioni architetturali

| Decisione origine | Requisito HCM-02 | Sezioni HCM-05 | Verifica prevista |
|---|---|---|---|
| 8.1.1 | REQ-ARC-001 | 2, 3, 5, 8, 16 | ARCH-VAL-001/002/022 |
| 8.1.2 | REQ-ARC-002 | 4, 5, 6 | ARCH-VAL-003/025 |
| 8.1.3 | REQ-ARC-003 | 4, 10 | ARCH-VAL-005/010/025 |
| 8.1.4 | REQ-ARC-004 | 4, 11, 16 | ARCH-VAL-011/024 |
| 8.1.5 | REQ-ARC-005 | 6, 9, 13, 14 | ARCH-VAL-005/006/007/015 |
| 8.1.6 | REQ-ARC-006 | 4, 7 | ARCH-VAL-019; gate licenze |
| 8.1.7 | REQ-ARC-007 | 8 | ARCH-VAL-002/009 |
| 8.1.8 | REQ-ARC-008 | 9 | ARCH-VAL-008/010/014 |
| 8.1.9 | REQ-ARC-009 | 11 | ARCH-VAL-011/012/013 |
| 8.1.10 | REQ-ARC-010 | 13 | ARCH-VAL-015/021 |
| 8.1.11 | REQ-ARC-011 | 13 | ARCH-VAL-016 |
| 8.1.12 | REQ-ARC-012 | 15 | ARCH-VAL-020 |
| 8.1.13 | REQ-ARC-013 | 16 | ARCH-VAL-022 |
| 8.1.14 | REQ-ARC-014 | 16 | ARCH-VAL-023/025 |
| 8.1.15 | REQ-ARC-015 | 16 | ARCH-VAL-024 |
| 8.1.16 | REQ-ARC-016 | 12 | ARCH-VAL-017/018 |
| 8.1.17 | REQ-ARC-017 | 6 | ARCH-VAL-003/004/006/008 |
| 8.1.18 | REQ-ARC-018 | 7 | ARCH-VAL-019 |
| 8.1.19 | REQ-ARC-019 | 18 | ARCH-VAL-001–025 e HCM-14 |
| 8.1.20 | REQ-ARC-020 | 1, 16, 20 | HCM-15/16; gate completezza/DoD |

Riconciliazioni: CON-01 (stima vs concordato e deroga urgente) §§ 6–7; CON-02 (riassegnazione offline) § 11; CON-03 (fattibilità vs conferma) § 6; CON-04 (continuità) § 7; CON-05 (priorità territoriale) § 7; CON-06 (revoca offline) §§ 11,14; CON-07 (immutabilità e conservazione) §§ 13–14. Nessuna è sostituita da una scelta infrastrutturale.

## 20. Questioni aperte, dipendenze e governance

| Area | Aspetto da chiudere | Documento / gate |
|---|---|---|
| Dipendenze software | Versioni, licenze anche transitive, compatibilità, build e supporto; selezione finalizzata dai test. | HCM-05 revisione tecnica/HCM-14/16; prima del codice pertinente. |
| Motore | Formulazioni, tolleranze, tempi/thread, validatore, qualità minima, trigger, costi e buffer. | HCM-06/14; TBD-01/06–08/14/18. |
| Dati e transazioni | Schema, chiavi, RLS policy, lock, isolamento, versioni, retention, dedup e migrazioni. | HCM-07/08; TBD-04/05/11/12/14. |
| API/async | Contratti REST, errori, auth, cursor, WS, envelope, code, idempotenza, recovery. | HCM-08; TBD-03/09/10/22. |
| Android | SDK min/target, device reali, cifratura, scadenza offline, ordine sync/revoca/wipe, update. | HCM-08/09/14; TBD-09/10/23. |
| Fornitori | Google Maps/Routes termini e quote, tracker/SIM/Traccar, email, FCM, object storage, scanner/OCR. | HCM-08/10; TBD-13/19/22/23. |
| Infrastruttura | Regioni SEE, provider, KMS, secret manager, rete, connessioni, worker, sizing, costi, backup e DR. | HCM-10 dopo benchmark; TBD-13/17. |
| KPI | Attribuzione storica, costi, denominatori, aggregazione e query. | HCM-11; TBD-24. |
| Sicurezza | Verifiche privacy/GPS, retention, rischio 2FA facoltativa e sessioni, pentest. | HCM-04/10/14; prima produzione, eventuale escalation. |
| Testing e rilascio | Soglie definitive, dataset sintetici, ambienti, CI, restore, aggiornamenti app, compatibilità. | HCM-14/15/16; gate prima produzione. |
| Fonti | Trascrizione originale e prototipi visivi, numerazione delle decisioni. | HCM-12/13; TBD-16. |

La documentazione funzionale consolidata e l'architettura logica precedono la configurazione dell'Agent Harness. HCM-16 deve essere predisposto prima della progettazione esecutiva condotta dagli agenti e comunque prima dello sviluppo: non utilizzare l'attuale HCM-05 come autorizzazione a creare codice. L'ordine numerico dei documenti è un indice, non l'ordine obbligatorio di tutte le attività. La roadmap HCM-15 mantiene milestone già approvate: progettazione tecnica; fondazioni; sicurezza e multi-tenancy; configurazione; risorse; richieste e slot; ottimizzazione avanzata; esecuzione/logistica; comunicazioni; reporting; test integrati; produzione. GitHub Issues/Projects, dipendenze e tracciabilità richiesta→codice→test; DoD include interfacce/backend/database/sicurezza/errori/prestazioni/test/documentazione. Niente MVP funzionalmente incompleto. Eventuali variazioni del perimetro, costo rilevante, responsabilità o modalità operative richiedono coinvolgimento del titolare; non decidere cloud definitivo, provider GPS, requisiti legali o durate SLA senza verifica.

**Esito:** le 20 decisioni architetturali del materiale consolidato sono rappresentate, con formalizzazioni D relative a confini dei moduli, transazioni, eventi, flussi, caching, integrazioni e test. Non risultano nuove scelte sostanziali da sottoporre immediatamente al titolare. Restano rischi da verificare: efficacia dell'isolamento RLS con pooling e job, semantica dei conflitti offline, capacità urgente sotto saturazione DB, trattamento GPS end-to-end, compatibilità Expo/SQLite cifrato e plugin nativi, dipendenze e licenze, rischio residuo sessioni/2FA, restore e cancellazione, delivery push fuori turno. Non dichiarare questi problemi risolti sperimentalmente: la presente architettura definisce come affrontarli e verificarli. Scelte di dettaglio non esplicitamente approvate sono indicate come proposte/candidati/TBD; i valori preliminari di prestazione non sono SLA.

| Versione | Data | Revisione |
|---|---|---|
| 1.0.0-draft | 29/11/2026 | Prima specifica di architettura logica, con tracciabilità delle 20 decisioni di HCM-02 e 25 scenari di verifica progettati. |
| 1.0.0-draft.2 | 01/12/2026 | ADR-DEV-01: addendum §21 sull’ambiente di sviluppo ibrido; architettura applicativa invariata. |

## 21. Addendum di revisione — ambiente di sviluppo Local-first ibrido

La decisione ADR-DEV-01 (HCM-12, 1 dicembre 2026) conferma l'uso del MacBook Air M1 2020 con 8 GB come postazione principale per attività leggere, con Claude Code Cloud e GitHub Actions a complemento. Non cambia la topologia del prodotto di §3–16, il monorepo, la separazione dev/staging/prod o i vincoli di rilascio. Il Mac non è un server di produzione. La generazione AI di Claude Code rimane remota anche se la CLI e gli strumenti sono eseguiti localmente; nessuna riduzione diretta dei token è garantita.

La CLI e i plugin attivi devono operare entro il confine isolato di HCM-16 §16.11: candidato Dev Container Linux ARM64 o VM locale configurata e verificata, non esecuzione nativa non isolata; i servizi Compose possono essere gestiti dall'host autorizzato o da un confine separato senza concedere il socket Docker all'agente. Profili selettivi consentono sviluppo e test mirati con le risorse disponibili; le prove integrate e i carichi pesanti restano coperti da CI o da ambiente remoto autorizzato. Il percorso remoto non sostituisce le protezioni di GitHub/CI e non eredita automaticamente ammissioni o permessi locali.

HCM-10 §19 definisce la collocazione delle attività, HCM-14 §18 la distribuzione delle prove, HCM-15 §12 il bootstrap e HCM-16 §16.17.2 i criteri di uso dei due ambienti. La configurazione concreta, inclusi runtime, compatibilità ARM64/x86_64, spazio, RAM, licenze e sicurezza, rimane da collaudare in BOOT-02. Nessun acquisto, nuovo provider di produzione o modifica dei requisiti è autorizzato da questa revisione.

**Fine del documento HCM-05.**
