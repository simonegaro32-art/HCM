# HCM-04 — Ruoli, autorizzazioni e sicurezza

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft  
**Data:** 29 novembre 2026  
**Stato:** specifica consolidata sul materiale disponibile; verifica tecnica e giuridica ancora da completare  
**Documenti correlati:** HCM-01, HCM-02 v1.0.0-draft.2, HCM-03; successive specifiche HCM-05, HCM-07, HCM-08, HCM-09, HCM-10, HCM-14, HCM-16.

## 1. Scopo, fonti e autorità

Il documento definisce chi può accedere a quali informazioni, compiere quali azioni e in quale ambito, nonché le regole di autenticazione, isolamento, protezione dei dati, sicurezza operativa e continuità del servizio. È destinato a guidare la progettazione tecnica e i test, non a certificare la conformità del prodotto o autorizzare il trattamento di dati reali.

Fonti effettivamente consultate: `HCM-01_Visione_Obiettivi_Perimetro.md` (§§ 4, 6–10); `HCM-02_Specifiche_Requisiti_Funzionali_v1.0.0-draft.2.md` (in particolare §§ 6.1, 7.1, 8.1, D, G, H); `HCM-03_Regole_Operative_Vincoli_Aziendali.md` (§§ 2, 11–14, 16–18). La versione parziale precedente di HCM-02 è sostituita dalla draft.2. I riferimenti ai requisiti mantengono gli ID di HCM-02. Le decisioni 6.1.1–6.1.16 sono tutte riprese nella matrice di tracciabilità finale.

La baseline dipende dal riepilogo delle decisioni progettuali, non dalla verifica letterale di ogni messaggio storico. I criteri di controllo, la struttura della matrice e le proposte tecniche di sicurezza sono formalizzazioni dell'autore; non introducono nuovi poteri aziendali. Gli aspetti marcati TBD sono da chiudere nei documenti successivi. La progettazione dei dati e delle API dovrà rispettare questa specifica e HCM-02; un'eventuale divergenza non può essere risolta ampliando silenziosamente le autorizzazioni.

Non sono stati eseguiti test su software, penetration test, audit di fornitori o verifiche legali. I riferimenti a GDPR e art. 4 L. 300/1970 derivano dai requisiti già consolidati; questo documento non è un parere giuridico.

## 2. Attori e confini di fiducia

| Attore | Responsabilità | Confine |
|---|---|---|
| Gestore della piattaforma (GP) | Attiva/disattiva aziende e inizializza il primo account Direzione. | Piano di controllo della piattaforma; nessun accesso automatico ai dati tenant. |
| Direzione/Admin (D) | Governo aziendale, politica di sicurezza, permessi, account direzionali, statistiche, configurazione e GDPR. | Una singola azienda; visibilità nei limiti del mandato aziendale. |
| Amministrativo (A) | Gestione ordinaria di pazienti, richieste, visite, risorse, operatori, account ordinari, comunicazioni e supervisione. | Sedi autorizzate della stessa azienda; una sede operativa per volta. |
| Operatore (O) | Consulta il proprio piano, esegue visite, comunica eventi, usa checklist e chat. | Proprie assegnazioni, sede operativa corrente e canali autorizzati. |
| Paziente | Destinatario della prestazione. | Non dispone di account o portale in v1. |
| Identità tecnica | Esegue esclusivamente operazioni necessarie a servizio, worker, integrazione o ripristino. | Ambito tecnico esplicito, non un ruolo utente aggiuntivo; nessun accesso umano implicito. |

**SEC-POL-001 — Separazione dei ruoli.** Tre ruoli utente tenant: D, A, O. Il gestore piattaforma è separato. Non sono previsti ruoli personalizzati, gruppi di permessi creati dagli utenti o deleghe temporanee automatiche. Le eccezioni individuali sono amministrate dalla Direzione nel rispetto dei limiti del ruolo.

**SEC-POL-002 — Minimo privilegio.** Nessun accesso derivante soltanto dal possesso di un identificativo, da un link, dal ruolo dichiarato dal client o dal fatto di lavorare presso un'azienda. L'autorizzazione deve essere valutata dal backend rispetto ad attore, account, azienda, sede, operazione, oggetto e condizioni attuali. In assenza di una regola che consenta un'azione, l'azione è negata.

**SEC-POL-003 — Divieti prevalenti.** Isolamento tenant, limitazioni di ruolo non delegabili, requisiti legali e vincoli di eseguibilità prevalgono su ogni permesso operativo. La facoltà di modificare un piano non autorizza la violazione dei vincoli duri, l'alterazione diretta dello storico o il superamento delle regole di comunicazione offline.

### 2.1 Ambito aziendale e sede

- Ogni azienda è un tenant isolato, anche per dati storici, allegati, cache e notifiche. Non esiste un cruscotto statistico interaziendale.
- L'hub richiede selezione della sede; la selezione non conferisce accesso se la sede non è autorizzata. La stessa persona può avere più sedi autorizzate nella stessa azienda, senza aggregare l'operatività dei piani.
- Le notifiche amministrative possono aggregare le sole sedi autorizzate del tenant; l'apertura del dettaglio richiede un controllo attuale e il cambio della sede, ove necessario.
- Le statistiche della Direzione possono comprendere più sedi della stessa azienda; non sono trasferibili come diritto agli amministrativi.
- Un operatore trasferito temporaneamente è assegnato in maniera esclusiva alla sede di destinazione per l'intervallo interessato. I canali della sede di origine non restano accessibili durante il trasferimento. Al termine si ripristinano i diritti pertinenti alla sede di origine. I dettagli dei dati pregressi consultabili sul dispositivo durante il trasferimento devono rispettare necessità operativa, conservazione e revoca; non attribuire accesso all'archivio della sede precedente.
- I trasferimenti di richieste non confermate tra sedi della stessa azienda richiedono permessi pertinenti nelle sedi coinvolte. Non sono trasferimenti tra tenant; la sede ricevente prende in carico e pianifica secondo HCM-03.

Riferimenti: REQ-LIF-007, REQ-STA-002, REQ-HUB-016, REQ-HUB-017, REQ-HUB-032, REQ-CHT-014, REQ-REP-006, REQ-SEC-001, REQ-CFG-001, REQ-ARC-005; HCM-03 BR-AUT-001–004.

## 3. Modello di autorizzazione e matrice

### 3.1 Convenzioni

`S` = consentito nei limiti del ruolo e dello scope; `Dg` = soltanto dopo delega individuale prevista; `P` = soltanto per proprie assegnazioni/sessioni o canali autorizzati; `C` = consentito con condizione operativa/giuridica indicata; `—` = non attribuito; `A*` = capacità operativa ordinaria utilizzabile dalla Direzione se rientra nel mandato e scope applicativo; la composizione esatta dei permessi ordinari D rispetto ad A sarà esplicitata in HCM-07/08 (TBD-22), senza attribuzione automatica del ruolo GP. La colonna GP non disciplina gli accessi eccezionali di personale tecnico alla produzione, che rimangono separatamente autorizzati e da formalizzare.

Le matrici sono la rappresentazione operativa delle decisioni approvate, non definizioni di endpoint o nomi definitivi delle permission key. Le operazioni sono distinte dove hanno un diverso impatto di sicurezza. Per una delega vale sempre il ruolo massimo consentito; gli amministrativi non possono attribuirsi o attribuire ad altri privilegi.

### 3.2 Gestione piattaforma, account e autorizzazioni

| ID | Operazione | GP | D | A | O | Condizione / riferimento |
|---|---|:---:|:---:|:---:|:---:|---|
| PER-001 | Inizializzare tenant e primo account D | S | — | — | — | REQ-CFG-001; consegna sicura delle credenziali iniziali |
| PER-002 | Disattivare/riattivare tenant | C | — | — | — | REQ-CFG-009; conferma, motivo, audit, retention |
| PER-003 | Consultare dati operativi tenant dal solo ruolo GP | — | — | — | — | Nessun diritto automatico del GP; REQ-CFG-001 |
| PER-004 | Creare/modificare/sospendere/riattivare account direzionali | — | S | — | — | REQ-SEC-002; non implica elevazione da A |
| PER-005 | Creare/modificare account amministrativi ordinari | — | S | S | — | REQ-SEC-002; sede/scope e ruolo invariati rispetto al limite autorizzato |
| PER-006 | Creare/modificare account operatori | — | S | S | — | REQ-SEC-002; senza approvazione D caso per caso |
| PER-007 | Sospendere/riattivare/disattivare account ordinari | — | S | S | — | REQ-SEC-002, REQ-CHT-017; revoca, visite impattate e storico |
| PER-008 | Reset password account D | — | C | — | — | REQ-SEC-005; verifica identità; ultimo D TBD |
| PER-009 | Reset password account A/O | — | C | C | — | REQ-SEC-005; verifica identità, cambio, revoca sessioni |
| PER-010 | Recuperare autonomamente il proprio accesso | — | P | P | P | REQ-SEC-005; email verificata e account idoneo |
| PER-011 | Gestire le proprie sessioni | — | P | P | P | REQ-SEC-006; revoca singola/tutte le altre |
| PER-012 | Gestire sessioni di altri account ordinari | — | S | S | — | REQ-SEC-006; solo account gestibili in scope |
| PER-013 | Gestire sessioni di altri account D | — | S | — | — | REQ-SEC-006 |
| PER-014 | Reset verificato secondo fattore di account gestibile | — | C | C | — | REQ-SEC-005; A limitato agli account ordinari, verifica identità |
| PER-015 | Concedere/revocare eccezioni individuali | — | S | — | — | REQ-SEC-001; audit e limiti non delegabili |
| PER-016 | Concedere/revocare delega GDPR | — | S | — | — | REQ-SEC-011 |
| PER-017 | Concedere/revocare delega configurazione | — | S | — | — | REQ-CFG-003 |
| PER-018 | Cancellare da remoto dati HomeCare su dispositivo O | — | C | C | — | REQ-SEC-007; motivazione, conferma sensibile e audit; raggiungibilità |
| PER-019 | Definire politica di sicurezza aziendale | — | S | — | — | REQ-SEC-001, REQ-CFG-003; nel quadro della baseline, non override di vincoli |
| PER-020 | Gestire le proprie credenziali e 2FA | — | P | P | P | REQ-SEC-003, REQ-SEC-005; senza accesso ai segreti di altri |

### 3.3 Operatività, risorse e pianificazione

| ID | Operazione | GP | D | A | O | Condizione / riferimento |
|---|---|:---:|:---:|:---:|:---:|---|
| PER-021 | Consultare/gestire anagrafica minima paziente | — | A* | S | P | REQ-REQ-001, REQ-REQ-007; O solo dati necessari alle visite proprie, lettura |
| PER-022 | Creare richieste e prestazioni | — | A* | S | — | REQ-REQ-003, REQ-HUB-033 |
| PER-023 | Consultare slot, proposte e alternative | — | A* | S | — | REQ-LIF-003, REQ-OPT-010 |
| PER-024 | Confermare o modificare piano/assegnazione | — | A* | C | — | REQ-HUB-003, REQ-HUB-009, REQ-COM-002; verifica finale, orari concordati e regole offline |
| PER-025 | Annullare visita o terminare ricorrenza | — | A* | C | — | REQ-HUB-008, REQ-HUB-024; motivazione e conferma secondo flusso |
| PER-026 | Modificare note durante esecuzione | — | A* | C | — | REQ-HUB-019, REQ-HUB-020; campi ammessi soltanto |
| PER-027 | Rettificare orari effettivi/riaprire completata | — | A* | C | — | REQ-HUB-021/022; verifica, motivo, storico, no riscrittura diretta |
| PER-028 | Consultare calendario, piano e storico operativo di sede | — | A* | S | P | REQ-HUB-002, REQ-HUB-012, REQ-APP-003; O non consulta storico centralizzato, solo proprie visite |
| PER-029 | Gestire qualifiche assegnate, sede, disponibilità, turni O | — | A* | S | — | REQ-SEC-002, REQ-STA-001/002/003; O consulta proprio profilo/turni |
| PER-030 | Importare turni e modificarli | — | A* | S | — | REQ-STA-003/014/015; preview e conferma |
| PER-031 | Gestire veicoli/disponibilità/attrezzature | — | A* | S | — | REQ-VEH-002/006/008; O segnala eventi e spunta checklist, non altera registri |
| PER-032 | Consultare mappa operativa mezzi | — | A* | C | — | REQ-OPS-009, REQ-SEC-010; solo sede autorizzata e GPS lecitamente attivo |
| PER-033 | Consultare agenda e dettaglio visita O | — | A* | S | P | REQ-APP-001/002/003; limitare dati a proprie assegnazioni |
| PER-034 | Confermare arrivo, inizio, fine, interruzione, mancata esecuzione | — | — | — | P | REQ-APP-002, REQ-OPS-005/011, REQ-HUB-023; A usa solo rettifiche autorizzate, non impersona O |
| PER-035 | Compilare checklist giornaliera | — | — | — | P | REQ-APP-005; A vede esito e gestisce definizioni, non finge verifica O |
| PER-036 | Proporre correzione domicilio/segnalare imprevisto | — | — | — | P | REQ-OPS-012, REQ-APP-007; nessuna modifica definitiva dell'anagrafica da O |
| PER-037 | Approvare correzione domicilio | — | A* | S | — | REQ-OPS-012; storico e impatto operativo |
| PER-038 | Trasferire richieste tra sedi | — | A* | C | — | REQ-HUB-032; stessa azienda, autorizzazioni pertinenti, presa in carico |
| PER-039 | Ricercare dati operativi/esportare XLSX, CSV, PDF | — | A* | S | — | REQ-HUB-013/014; ambito corrente, filtri, audit; non include statistiche D |
| PER-040 | Salvare proprie viste o bozze | — | A* | P | — | REQ-HUB-010/015; proprietà, nessuna prenotazione risorse |
| PER-041 | Ricevere/consultare notifiche operative | — | A* | S | P | REQ-HUB-017, REQ-APP-008; scope aggiornato, push O solo turno |

### 3.4 Comunicazioni

| ID | Operazione | GP | D | A | O | Condizione / riferimento |
|---|---|:---:|:---:|:---:|:---:|---|
| PER-042 | Leggere/scrivere nel canale amministrativo di sede | — | A* | S | P | REQ-CHT-002; comunicazioni pertinenti, autori identificati |
| PER-043 | Chat individuale O–A | — | A* | P | P | REQ-CHT-002; partecipanti autorizzati, nessun accesso indiscriminato a chat individuali altrui |
| PER-044 | Marcare urgente un messaggio O | — | — | — | P | REQ-CHT-004 |
| PER-045 | Prendere in carico e risolvere urgenza chat | — | A* | S | — | REQ-CHT-004/005; una responsabilità attiva, eventuale riassegnazione automatica autorizzata |
| PER-046 | Dashboard, archivio e ricerca chat | — | A* | S | P | REQ-CHT-007/020; O solo conversazioni proprie; esatta estensione archivio A alle chat individuali da formalizzare senza ampliamento implicito |
| PER-047 | Pubblicare/archiviare annunci di sede | — | A* | S | — | REQ-CHT-010/012 |
| PER-048 | Leggere annunci e allegati di sede | — | A* | S | P | REQ-CHT-010/011/014; sede corrente, visualizzazione tracciata |
| PER-049 | Consultare visualizzazioni annunci | — | A* | S | — | REQ-CHT-011; apertura non prova comprensione |
| PER-050 | Modificare/eliminare direttamente messaggi inviati | — | — | — | — | REQ-CHT-008, REQ-HIS-001; correzioni con nuovo messaggio; procedure GDPR distinte |
| PER-051 | Scaricare/consultare allegato autorizzato | — | A* | S | P | REQ-CHT-003, REQ-ARC-010; accesso limitato al contesto chat/annuncio autorizzato |

### 3.5 Configurazione, statistiche, privacy e audit

| ID | Operazione | GP | D | A | O | Condizione / riferimento |
|---|---|:---:|:---:|:---:|:---:|---|
| PER-052 | Onboarding, configurazione aziendale e sedi | — | S | Dg | — | REQ-CFG-002/003/010; perimetro di delega |
| PER-053 | Parametri operativi e override sede | — | S | Dg | — | REQ-CFG-002/004; validazione, conferma, storico |
| PER-054 | Configurazione cataloghi aziendali | — | S | Dg | — | REQ-CFG-003/007, REQ-REQ-002; distinguere catalogo aziendale da assegnazione operativa e dotazioni per visita; eventuali eccezioni specifiche da D |
| PER-055 | Mapping formati Excel aziendali | — | S | Dg | — | REQ-CFG-008, REQ-CFG-003; import ordinario PER-030 distinto |
| PER-056 | Configurazione logo/nome azienda | — | S | Dg | — | REQ-CFG-005/003; niente white label |
| PER-057 | Consultare dashboard KPI, logistica, capacità, economia | — | S | — | — | REQ-REP-001–006; non delegabile |
| PER-058 | Configurare costi e ricavi unitari direzionali | — | S | — | — | REQ-REP-005; no contabilità o paghe |
| PER-059 | Esportare report statistici/manuali e confronti multisede | — | S | — | — | REQ-REP-006/007; non delegabile |
| PER-060 | Consultare/filtrare audit di sicurezza e relativi avvisi | — | S | — | — | REQ-SEC-009; non delegabile |
| PER-061 | Cercare/esportare dati mediante strumenti GDPR | — | C | Dg | — | REQ-SEC-011; verifica identità, scopo, terzi e scope |
| PER-062 | Rettificare/limitare dati tramite strumenti GDPR | — | C | Dg | — | REQ-SEC-011; controllo di liceità, conferma e audit |
| PER-063 | Cancellare/anonimizzare mediante strumenti GDPR | — | C | Dg | — | REQ-SEC-008/011, REQ-HIS-002/003; retention e blocchi di conservazione prevalgono |
| PER-064 | Alterare direttamente storico operativo o audit | — | — | — | — | REQ-HIS-001, REQ-SEC-009; interventi autorizzati di retention/rettifica distinti |
| PER-065 | Avviare ripristino infrastrutturale da hub | — | — | — | — | REQ-SEC-013; solo procedura tecnica autorizzata, fuori interfaccia ordinaria |
| PER-066 | Cambiare arbitrariamente retention o disabilitare vincoli sicurezza | — | — | — | — | REQ-SEC-008, REQ-CFG-002/003; policy validata, non configurazione libera |

### 3.6 Confini da non confondere

La possibilità di gestire account ordinari non equivale alla gestione dei loro privilegi: A non crea D, non aggiunge una sede oltre il proprio mandato e non concede a sé o a terzi deleghe. Le autorizzazioni degli account che insistono su più sedi non devono essere modificate globalmente da un amministrativo autorizzato solo a una parte: operazioni con effetti più ampi (ad esempio sospensione globale, reset o revoca di sessioni) richiedono verifica dell'autorità sull'intero account interessato. Il dettaglio di ownership per account multisede è TBD-22; non presumere un potere cross-scope. Questa è una salvaguardia interpretativa del minimo privilegio, non un nuovo livello di approvazione per l'operatività ordinaria.

L'esportazione operativa non deve diventare un percorso alternativo per ottenere dashboard, indicatori economici o report riservati. L'accesso alla gestione account non consente lettura dell'audit di sicurezza. Le deleghe GDPR/configurazione non sono ruoli nuovi, non comprendono l'audit di sicurezza e non consentono di aggirare i vincoli di sede. Non attribuire privilegi GDPR a chi può soltanto correggere dati operativi.

L'esatta visibilità direzionale delle chat individuali, l'ereditarietà dei permessi ordinari D e l'eventuale eccezione di gestione cataloghi a specifici A non sono dettagliati nelle fonti al livello della singola azione; le matrici applicano la lettura restrittiva, da verificare in HCM-07/08/09. Se l'implementazione necessita di ampliare il perimetro approvato, occorre una decisione esplicita, non un default più permissivo.

## 4. Applicazione dei controlli e isolamento multi-tenant

**SEC-POL-004 — Autorizzazione end-to-end.** Il controllo deve valere su API REST, WebSocket, job, import/export, storage, ricerca, cache, notifiche push, accesso offline e integrazioni. Nascondere un pulsante nel frontend non è una barriera di sicurezza.

**SEC-POL-005 — Isolamento del database.** PostgreSQL condiviso con `tenant_id`, Row-Level Security e verifica applicativa di ruolo/sede; ruoli runtime senza bypass. Il contesto tenant viene stabilito da un'identità autorizzata e non da un campo arbitrario della richiesta. La progettazione HCM-07 deve garantire che connessioni riusate, transazioni e processi asincroni non ereditino scope di altri tenant. Vincoli relazionali devono impedire associazioni tra oggetti di aziende differenti. Nessun database separato per ogni tenant in v1.

**SEC-POL-006 — Dati derivati.** Chiavi cache, indici di ricerca, metadati degli allegati, URL firmati, report, risultati di solver, bozze, eventi outbox e code di elaborazione devono mantenere identità tenant e scope. L'autorizzazione di una richiesta iniziale non è sufficiente se al momento di scaricare il risultato i permessi sono revocati. I link firmati hanno durata limitata; durata e rischio residuo fino a scadenza TBD in HCM-08.

**SEC-POL-007 — Azioni asincrone.** Job creati per conto di un utente conservano il contesto minimo necessario. La conferma finale di modifiche operative o divulgazione di risultati privati richiede nuova verifica dell'autorizzazione e dello stato attuale, quando pertinente. I worker di sistema ricevono solo le capacità indispensabili, non credenziali direzionali. Disattivare il tenant blocca accessi e processi operativi senza cancellare automaticamente i dati o pregiudicare obblighi di conservazione.

### 4.1 Sequenza logica di autorizzazione

1. Accertare identità/sessione oppure identità tecnica valida.
2. Verificare stato di account e azienda, revoche e scadenze.
3. Determinare tenant e scope autorizzati da fonte server.
4. Verificare ruolo, delega/permesso e limiti non delegabili.
5. Verificare pertinenza dell'oggetto, appartenenza a sede e relazione con l'utente.
6. Verificare condizioni specifiche (stato visita, legal hold, conferma, eseguibilità, turno, versione, raggiungibilità ove pertinente).
7. Consentire l'operazione minima prevista oppure negarla senza rivelare dati fuori ambito; registrare gli eventi pertinenti secondo § 8.

Il modello è logico; codici di errore, mapping permessi, token, transazioni e contesto DB saranno definiti in HCM-07/08. La revoca deve avere effetto al primo controllo online successivo; non attendere una nuova autenticazione volontaria. La propagazione alle connessioni realtime e ai job è oggetto di test; gli accessi offline hanno limiti fisici distinti (§ 6).

Riferimenti: REQ-ARC-005/007/008/010/011/016/017, REQ-SEC-001/006/009, REQ-CFG-009.

## 5. Identità, autenticazione e sessioni

### 5.1 Ciclo di vita dell'account

| Stato | Regola |
|---|---|
| In attesa | Account creato manualmente; primo accesso con credenziale temporanea valida e cambio obbligatorio. |
| Attivo | Accesso consentito se credenziali, azienda, autorizzazioni e sessione sono valide. |
| Sospeso | Accessi bloccati, sessioni revocate; risorsa operativa non disponibile; segnalare visite impattate e proporre rimedi, senza cancellazioni automatiche. |
| Disattivato | Nessun accesso ordinario e nessuna nuova comunicazione verso account inattivo; storico accessibile solo agli autorizzati secondo retention. |

La creazione è manuale. Credenziali iniziali e reset manuali utilizzano password temporanea con scadenza e consegna sicura; nessuna password persistente comunicata in chiaro o recuperabile dagli amministratori. Nessun invito via email come modalità automatica di attivazione, nessuna creazione massiva da HR, nessuna attivazione futura programmata. L'email verificata serve invece al recupero autonomo. La sospensione e la disattivazione sono distinte dalla semplice assenza o indisponibilità al lavoro. La procedura di riattivazione di account definitivamente disattivati e il significato tecnico delle transizioni devono preservare identità/storico e saranno formalizzati in HCM-07/08.

### 5.2 Credenziali e secondo fattore

**SEC-POL-008 — Autenticazione.** Username/password per tutti i ruoli tenant; 2FA TOTP facoltativa per tutti, secondo decisione 6.1.3. Password robuste con verifica di debolezza/compromissione, hash moderno (Argon2id candidato), rate limiting, canali HTTPS e audit. Non imporre cambi periodici arbitrari; richiedere cambio per reset, primo accesso o necessità di sicurezza. Segreti TOTP, password e token non appaiono in log, ticket o messaggi diagnostici.

**SEC-POL-009 — Biometria.** Eventuale biometria Android è una protezione locale facoltativa tramite API native; non si conservano dati biometrici sul server. Non equivale al secondo fattore TOTP del server e non abilita sessioni scadute/revocate.

**Rischio residuo:** TOTP facoltativo e sessioni persistenti lasciano esposizione a furto credenziali/dispositivo e workstation incustodite. Mitigazioni già previste: blocco schermo, revoche, scadenze massime, rate limit, monitoraggio, autenticazione robusta e test. L'eventuale obbligatorietà della 2FA per ruoli privilegiati o reautenticazione aggiuntiva per determinate operazioni non è qui approvata; se l'analisi di rischio la rende necessaria dovrà essere esplicitamente sottoposta al titolare del progetto prima della produzione. Non modificare la decisione 6.1.3 di nascosto.

### 5.3 Recupero e reset

| Flusso | Condizioni e comportamento |
|---|---|
| Recupero autonomo | Email univoca verificata, link monouso a scadenza. Risposte che non consentono enumerazione account, rate limit e audit. |
| Reset manuale | Autorità della matrice PER-008/009, previa verifica identità; password temporanea, cambio obbligatorio, revoca delle sessioni precedenti. |
| TOTP perso | Reset separato dopo verifica dell'identità, da parte dell'autorità competente; il link di reset password non aggira automaticamente la 2FA. |
| Account sospeso | Il recupero non lo riattiva; un reset non annulla il blocco amministrativo. |
| Ultimo account Direzione non accessibile | Procedura di recupero straordinaria da progettare; niente credenziali universali o potere implicito del GP. |

Durata di password temporanee/link, provider email, registrazione email, prova di identità, gestione ultimo D e meccanismi di protezione dei token: TBD-22. Un'operazione di reset non deve esporre la password precedente né alterare le deleghe dell'account.

### 5.4 Sessioni e presenza operativa

**SEC-POL-010 — Persistenza.** Sessione web/app conservata alla chiusura e riapertura se ancora valida; nessun logout ordinario per inattività e nessun login obbligatorio ogni giorno. Scadenza massima di sicurezza non indefinita, revoca e rinnovo controllati; i massimi non sono configurabili da pannello operativo. La scadenza della presenza chat o il cambio turno non sono scadenze della sessione di autenticazione. Il GPS è indipendente dalla sessione del telefono.

**SEC-POL-011 — Sessioni multiple.** Accessi simultanei consentiti senza limite numerico prestabilito né autorizzazione preventiva. Lista delle proprie sessioni con tipo dispositivo/sistema operativo, ultima attività e indicazione di quella corrente; revoca singola o tutte le altre. Gestione delle sessioni altrui conforme a PER-012/013. La revoca di una sola sessione non deve inutilmente interrompere le altre, mentre reset/sospensione/disattivazione applicano le revoche richieste.

La scadenza dei titoli, il formato delle credenziali di sessione, il rinnovo, la protezione browser da furto token/CSRF secondo il meccanismo scelto, il comportamento delle connessioni attive e la revoca distribuita sono dettagli di HCM-07/08. Le durate offline sono distinte da quelle online. Il dispositivo deve poter concludere e sincronizzare gli eventi operativi secondo § 6 senza aggirare un'autorizzazione scaduta o revocata.

Riferimenti: REQ-SEC-002–006, REQ-APP-011, REQ-CHT-006/017, REQ-OFF-001–003.

## 6. Android, offline e cancellazione remota

**SEC-POL-012 — Protezione locale.** Memorizzare soltanto dati necessari alle funzioni offline approvate: piano e dettagli pertinenti, checklist, istruzioni operative, chat/allegati autorizzati e coda attività. Archivio locale cifrato, chiavi protette da Android Keystore (SQLite cifrato/SQLCipher candidato), blocco schermo obbligatorio, versioni Android supportate, verifica delle condizioni di compromissione nei limiti tecnici. Escludere cache e segreti dai backup personali. PostgreSQL/server resta fonte ufficiale per gli eventi sincronizzati. Nessun MDM obbligatorio; cancellare solo dati HomeCare, mai i dati personali del dispositivo.

**SEC-POL-013 — Autorizzazione offline limitata (CON-06).** In assenza di rete l'app usa un titolo offline già autorizzato e ancora valido entro durata e scope. Una revoca non ricevuta non può essere applicata istantaneamente; il limite temporale riduce questa finestra. Alla scadenza non utilizzare il titolo per nuove operazioni protette. Alla riconnessione verificare subito stato tenant/account, permessi, revoche e versione compatibile prima di esporre dati aggiornati o ammettere azioni non autorizzate. Nessun rinnovo basato soltanto sul clock locale. Come proteggere il tempo e consentire la gestione sicura di una visita in corso alla scadenza è TBD-09/10, da verificare con test reali; non autorizzare estensioni indefinite.

**SEC-POL-014 — Eventi pendenti.** La coda offline persistente contiene identificativi univoci e versioni. Il server distingue evento duplicato, compatibile, conflitto e operazione non autorizzata. Gli eventi incompatibili o di autorizzazione incerta non sovrascrivono silenziosamente i dati ufficiali. La validità dell'evento, il momento della sua acquisizione e la validità del titolo di invio sono problemi distinti. La procedura di riconciliazione deve preservare le attività legittimamente compiute quando possibile, senza riaprire accessi revocati o accettare automaticamente eventi da dispositivo compromesso. Il trattamento dei dati non sincronizzati dopo revoca/wipe è un TBD esplicito; non promettere recupero sempre possibile.

**SEC-POL-015 — Riassegnazione critica (CON-02).** Una riassegnazione che può portare un operatore offline a eseguire il piano precedente resta non eseguibile per il nuovo assegnatario finché l'amministrativo non verifica l'avvenuta comunicazione. L'hub mostra mancata consegna e rischio. Una push inviata non costituisce prova di avvenuta comunicazione; l'amministrativo può contattare l'operatore fuori software. Nessuna telefonia integrata o obbligo di lettura generalizzato. La conferma della visita è distinta da fattibilità ed eseguibilità.

### 6.1 Stati e comportamenti da verificare

| Caso | Accesso locale | Azione server / hub |
|---|---|---|
| Connessione disponibile, sessione valida | Dati in scope | Sync, dedup, controllo versione, aggiornamento piano. |
| Offline e titolo valido | Funzioni offline approvate | Eventi pendenti; nessuna ripianificazione automatica locale. |
| Offline e titolo scaduto | Non autorizzare nuove operazioni protette | Gestione visita in corso e custodia eventi pendenti da formalizzare. |
| Account sospeso mentre offline | Non conoscibile subito dal dispositivo | Revoca server immediata; applicazione alla riconnessione o scadenza offline. |
| Trasferimento di sede mentre offline | Cache precedente potenzialmente presente fino a ricezione cambio/scadenza | Revoca scope precedente, verifica delle riassegnazioni critiche; rimuovere o rendere inaccessibili dati non più autorizzati alla riconnessione. |
| Wipe richiesto, dispositivo irraggiungibile | Cancellazione non garantita istantaneamente | Stato pendente, applicare quando raggiungibile; non dichiarare completato senza evidenza. |
| Evento duplicato o conflitto | Indicatore pendente fino a esito | Idempotenza; conflitto incompatibile segnalato agli autorizzati. |

### 6.2 Dispositivo perso e wipe

D/A autorizzato può revocare sessioni e disporre la cancellazione remota dei dati HomeCare su dispositivo operatore, con registrazione dell'azione. Prima della cancellazione considerare il rischio di dati non sincronizzati, informando l'autorità che dispone l'intervento; non subordinare in modo automatico la sicurezza a un recupero impossibile. Wipe non cancella i dati ufficiali già sincronizzati e non ripristina account. Dispositivi senza rete o app non raggiungibile possono impedire l'esecuzione immediata: l'interfaccia non deve confondere richiesta, ricezione e risultato. I dettagli dell'ordine revoca/sync/wipe, della prova di completamento, del clock, delle durate e del caso di visita in corso sono TBD-09/10/23.

Riferimenti: REQ-SEC-007, REQ-OPS-007/008, REQ-ARC-009/015, REQ-COM-001/002, REQ-OFF-001–003, REQ-APP-010/011, REQ-CHT-014, REQ-CFG-009.

## 7. Dati personali, conservazione e procedure GDPR

### 7.1 Minimizzazione e inventario logico

HomeCare è esclusivamente operativo/logistico. PAI, diagnosi, prescrizioni, terapie e cartelle cliniche non fanno parte del prodotto. Ciò non rende i dati necessariamente non sensibili: indirizzo, frequenza, tipologia di assistenza e associazione a prestazioni possono rivelare informazioni personali rilevanti. La qualificazione giuridica deve essere verificata, senza presumere che l'esclusione della cartella clinica elimini gli obblighi privacy.

| Categoria | Scopo e perimetro | Presidio richiesto |
|---|---|---|
| Pazienti e contatti | Anagrafica minima, indirizzo/accesso e telefono per prestazioni | Scope sede, accesso O alle sole visite pertinenti, rettifica e snapshot storico nei limiti leciti. |
| Richieste, visite e piani | Prestazioni operative, durata, orari, risorse, eventi | Separare concordato/stimato/effettivo; no dati clinici; storico protetto. |
| Personale e account | Qualifiche, sede, turni, dotazioni, identità/accesso | A gestisce ordinario, D privilegi; password hash, segreti protetti. |
| Note operative | Istruzioni al personale e note interne A | Separazione dei due campi; non inviare la nota interna al client O. |
| Chat e allegati | Comunicazioni pertinenti e annunci | Accessi autorizzati, immutabilità ordinaria, scansione, ricerca isolata; vietata documentazione clinica nel prodotto. |
| Posizione veicolo | Stato logistico e ETA | Posizione corrente e metriche lecite, nessuno storico completo degli spostamenti. |
| KPI e costi | Statistiche direzionali | Solo D, su richiesta, anonimizzazione reale ove prevista. |
| Audit e log tecnici | Sicurezza, diagnosi e tracciabilità | Minimizzazione, no segreti o payload inutili; ruoli e retention distinti. |
| Copie locali, cache, indici, export, backup | Continuità, prestazioni, ricerca e recupero | Stesso confine di autorizzazione; scadenze e trattamento cancellazioni da formalizzare. |

### 7.2 Conservazione e anonimizzazione

**SEC-POL-016 — Politica centralizzata.** Conservazione per categoria, finalità, obblighi applicabili ed eventuali blocchi legittimi di conservazione (legal hold). Non offrire un pannello di cancellazione automatica arbitrariamente configurabile da utenti. Automatizzare scadenze approvate tramite attività in background, fuori dal percorso critico di scheduling. Prima dell'eliminazione verificare la regola di retention e il blocco; gli originali obbligatori sono conservati fino alla scadenza pertinente.

**SEC-POL-017 — Dati derivati e anonimizzazione.** Se utile e lecito, ricavare statistiche realmente anonime/aggregate prima della rimozione degli originali non più necessari. La semplice rimozione del nominativo o sostituzione con ID reversibile non è anonimizzazione. Le statistiche rimangono riservate alla Direzione. Non introdurre storage separato obbligatorio. Le eliminazioni devono includere, secondo regole validate, copie operative, cache, file, indici OCR/full text, report temporanei e dati presso fornitori pertinenti. I backup hanno ciclo di conservazione e ripristino coerente (§ 10); non promettere cancellazione fisica immediata da ogni copia senza verifica tecnica.

La tabella delle durate per categoria, l'evento di decorrenza, le basi per conservazione, blocchi, eccezioni e propagazione sono TBD-12/13/25, da concordare con le responsabilità privacy prima di trattare dati reali. Non adottare durate inventate. Le procedure automatiche devono registrare esito e anomalie senza replicare dati cancellati nello storico.

### 7.3 Strumenti GDPR e delega

**SEC-POL-018 — Autonomia autorizzata.** La Direzione può concedere a singoli amministrativi l'intera autorizzazione GDPR nelle sedi autorizzate, revocabile, senza nuova approvazione D per ciascun uso. Nessun ruolo dedicato. Solo D concede e revoca. Non sono incluse nel software gestione delle richieste come ticket legali, scadenziario, portale paziente o comunicazioni automatiche agli interessati. Identità, rappresentanza, valutazione delle basi e gestione delle scadenze sono procedure aziendali esterne.

| Operazione | Controllo minimo |
|---|---|
| Ricerca | Tenant e sede, identità del soggetto verificata secondo procedura aziendale; non ampliare l'accesso a dati di terzi. |
| Esportazione | Selezione pertinente, formato da definire, minimizzazione dei terzi, conferma e audit; trasferimento al destinatario secondo procedura esterna sicura. |
| Rettifica | Correggere i dati applicabili senza riscrivere direttamente lo storico; distinguere rettifica operativa, rettifica privacy e snapshot dove necessario/legittimo. |
| Limitazione | Applicare la condizione validata al trattamento pertinente, senza trasformarla arbitrariamente in cancellazione; dettaglio delle operazioni consentite TBD. |
| Cancellazione | Verificare autorità, condizioni, retention/legal hold, scope; conferma sensibile, esecuzione controllata e audit minimizzato. |
| Anonimizzazione | Metodo e rischio di reidentificazione verificati; non conservarne una chiave reversibile se dichiarata anonima. |

**SEC-POL-019 — CON-07.** Immutabilità significa che gli utenti ordinari non modificano direttamente messaggi, storico e audit. Non significa conservazione eterna. Rettifiche, cancellazioni legittime, limitazioni e anonimizzazioni sono interventi separati e autorizzati; nessuna cancellazione in conflitto con un obbligo di conservazione accertato. Un'eccezione privacy non concede accesso diretto all'audit di sicurezza riservato. L'esecuzione tecnica di una richiesta GDPR deve operare con capacità mirate; eventuali informazioni di terzi o elementi riservati devono essere gestiti secondo procedura validata, non resi indiscriminatamente visibili all'amministrativo delegato.

Riferimenti: REQ-REQ-001/007, REQ-HUB-012/019/021, REQ-CHT-003/008/020, REQ-SEC-008/009/011, REQ-HIS-001–003, REQ-REP-001/005/009.

## 8. Storico operativo, audit e risposta agli incidenti

### 8.1 Separazione delle tracce

| Traccia | Finalità | Accesso | Contenuto |
|---|---|---|---|
| Storico operativo | Ricostruire decisioni, visite, modifiche e rettifiche | A autorizzato per sede e D secondo scope | Autore, data, oggetto, modifica e motivo ove previsto; filtri HCM-02. |
| Audit sicurezza | Ricostruire accessi e azioni rilevanti per sicurezza/privacy | Esclusivamente D nel tenant; strumenti tecnici separati con autorità limitata | Autenticazione, accessi pertinenti, account, permessi, export, revoche, procedure GDPR, incidenti. |
| Telemetria tecnica | Disponibilità, errori, prestazioni e diagnostica | Personale tecnico autorizzato, non nuovo ruolo aziendale | Metriche e log minimizzati, senza dati personali superflui, segreti o contenuti clinici. |

**SEC-POL-020 — Audit protetto.** Backend registra eventi rilevanti, con identificatori di attore, ambito, azione, oggetto pertinente, esito e timestamp; eventuale correlazione tecnica non deve duplicare payload personali. Gli amministrativi non leggono l'audit sicurezza anche se gestiscono gli account ordinari. Nessuna modifica diretta/cancellazione libera di eventi. Politica di conservazione e rettifica tramite procedure autorizzate. Separare eventi tecnici di GP da audit del tenant; non usare un archivio condiviso leggibile tra aziende.

### 8.2 Catalogo minimo degli eventi

| Gruppo | Eventi da tracciare | Informazioni da non riportare |
|---|---|---|
| Autenticazione | Login riuscito/fallito, reset, secondo fattore, revoca/scadenza pertinenti | Password, codici TOTP, link reset, token di sessione. |
| Autorizzazione | Negazione significativa, tentativo cross-tenant, concessione/revoca delega e permesso | Dati dell'oggetto fuori ambito non necessari. |
| Account e tenant | Creazione, sospensione, disattivazione, riattivazione, cambi di scope, inizializzazione tenant | Credenziali temporanee, copie anagrafiche inutili. |
| Accesso ed export | Accessi pertinenti a dati personali, creazione/scaricamento export, anomalie | Contenuti integrali delle esportazioni, URL firmati in chiaro. |
| Offline e dispositivi | Revoca, richiesta/esito wipe, anomalie significative di sync/autorizzazione | Cache locale completa, dati biometrici. |
| Privacy | Ricerca/export/rettifica/limitazione/cancellazione/anonimizzazione autorizzate, esiti retention | Duplicazione delle informazioni eliminate o dei dati di terzi. |
| Sicurezza operativa | Incidenti tecnici significativi, blocchi, modifiche policy, interventi autorizzati | Segreti, payload di sfruttamento superflui, tracciati completi GPS. |
| Continuità | Esiti backup, ripristini e verifiche rilevanti | Contenuto dei backup, chiavi e credenziali. |

Schema definitivo, obblighi di logging, eventi di accesso pertinenti, dettagli di correlazione, indicizzazione, protezione e retention: TBD-11/13/22. Non utilizzare l'audit come sistema di sorveglianza del personale o di classifiche. Il servizio non deve esporre payload di chat, coordinate complete o informazioni sanitarie superflue nei log tecnici.

### 8.3 Alert e trattamento degli incidenti

**SEC-POL-021 — Rilevamento deterministico.** Avvisi alla Direzione per anomalie significative: ripetuti fallimenti di login, tentativi cross-tenant/accessi negati significativi, export anomali e modifiche sospette ai permessi. Soglie da calibrare, raggruppare duplicati ed evitare che il sistema di alert saturi l'operatività. Nessuna AI comportamentale, report sicurezza periodici obbligatori o SOC avanzato introdotti in v1.

| Evento | Azione automatica | Decisione umana |
|---|---|---|
| Token invalido / accesso fuori scope | Negazione, audit pertinente | Valutare eventuale incidente se significativo. |
| Ripetuti tentativi di login | Rate limit/blocco tecnico secondo regola | D valuta segnali di compromissione. |
| Export anomalo non certamente illecito | Alert e registrazione | D valuta e decide misure; no sospensione arbitraria automatica. |
| Compromissione sospetta account | Bloccare azioni certamente invalide; alert | D/A nei rispettivi ambiti valuta revoca o sospensione precauzionale. |
| Dispositivo perso | Applicare revoca/wipe dopo comando autorizzato quando possibile | O segnala; A/D valuta rischio e intervento. |
| Possibile violazione di dati | Contenimento tecnico, preservazione delle evidenze pertinenti | Valutazione e documentazione aziendali; comunicazioni e adempimenti esterni secondo necessità. |
| Disservizio o backup fallito | Alert tecnico, modalità degradata prevista | Intervento tecnico autorizzato; eventuale ripristino controllato. |

Nessun registro incidenti dedicato nel prodotto, nessun invio automatico alle autorità o agli interessati. Questo non elimina gli obblighi esterni: l'organizzazione deve definire ruoli, procedure, valutazioni e tempi applicabili. HCM-10/14 dettaglieranno runbook tecnico e scenari di contenimento. L'incidente non autorizza il GP ad accedere automaticamente ai dati tenant; eventuale intervento tecnico con accesso necessario richiede un procedimento distinto, tracciato e delimitato, da definire prima della produzione.

Riferimenti: REQ-LIF-008, REQ-HUB-012/013, REQ-SEC-009/012, REQ-ARC-012, REQ-HIS-001–003.

## 9. Geolocalizzazione veicolare, integrazioni e dati esterni

**SEC-POL-022 — Fonte di posizione.** La posizione remota operativa è quella del veicolo, acquisita tramite hardware GPS 4G/SIM e un servizio di raccolta (Traccar candidato), consumato dal backend HomeCare. Non costituisce prova della presenza della singola persona nel mezzo. La mappa hub è limitata a unità/mezzi pertinenti alla sede autorizzata; l'app O mostra il proprio piano, mappa e posizione locale autorizzata, non la posizione di colleghi. Nessun tracciamento continuo dello smartphone o fallback di tracking remoto da smartphone. La rilevazione di prossimità suggerisce conferma arrivo e non sostituisce un evento effettivo.

**SEC-POL-023 — Minimizzazione end-to-end.** Non conservare un tracciato completo degli spostamenti. Posizione corrente sovrascritta; mantenere timestamp per qualità e ultimo aggiornamento e soltanto metriche logistiche lecite e necessarie. La regola riguarda anche servizio di raccolta GPS, log, code, cache, backup e piattaforme di monitoraggio: non è sufficiente eliminare lo storico nel solo database HomeCare. La frequenza e il trattamento dei dati raccolti per calcolare metriche vanno progettati in modo compatibile con il divieto di storico completo. Se un dato GPS non è aggiornato, mostrare ultimo dato/timestamp e alert secondo soglia, non una posizione inventata. GPS non disponibile non impedisce l'operatività offline delle visite.

**SEC-POL-024 — Condizione di attivazione.** Prima di abilitare il GPS reale o funzioni di prossimità che comportano trattamento di dati del personale, verificare necessità, proporzionalità, finalità, informative, eventuale DPIA, adempimenti e autorizzazioni applicabili alla luce delle norme in materia di lavoro e protezione dei dati. Definire pause, fuori turno, limiti di raccolta dal tracker, accessibilità, durata, fornitori, responsabilità e modalità di prova. La sola installazione di un tracker o la disponibilità di una funzione tecnica non costituisce autorizzazione. Usare sorgenti sintetiche per sviluppo e test fino alla verifica. I dettagli hardware, SIM, compatibilità, frequenze, accessi al servizio e costi sono TBD-19; non assumere un modello o prezzo già approvato. Le questioni giuridiche restano TBD-13.

### 9.1 Fornitori, regioni e minimizzazione degli scambi

| Servizio | Dati necessari / limite | Controllo previsto |
|---|---|---|
| Google Maps, Routes, Geocoding | Coordinate/indirizzi, parametri itinerario e richiesta tecnica necessaria | Nessun nominativo, prestazione o note personali; verifica contratti, termini e cache, credenziali e quote. |
| GPS / Traccar candidato | Identificativo tecnico mezzo, posizione e timestamp necessari | Autenticazione della sorgente, accessi delimitati, no storico completo, verifica configurazione di conservazione. |
| FCM | Identificatore consegna e notifica minima | Non mostrare dettagli personali superflui su schermata bloccata; deep link con verifica accesso, push O solo durante turno. |
| Object storage | File, metadati tecnici necessari | Cifratura, isolamento oggetti, link a durata limitata, autorizzazione anche al download. |
| Provider email | Indirizzo verificato e comunicazione necessaria per recupero | Link temporanei, no invio di password persistenti o dati delle visite. |
| Monitoraggio tecnico | Metriche, identificativi tecnici minimizzati | Nessun dato personale superfluo o segreto; retention limitata. |

**SEC-POL-025 — Localizzazione.** Infrastruttura centrale, dati e backup nello Spazio economico europeo; Italia non obbligatoria. Servizi esterni internazionali ammissibili solo a seguito di verifica dei ruoli privacy, contratti, subfornitori, trasferimenti e salvaguardie applicabili, oltre a minimizzazione e sicurezza. Nessuna scelta di regione per tenant in v1. Non è selezionato un cloud provider definitivo. La scelta architetturale e le verifiche economiche, contrattuali e di localizzazione sono rinviate a HCM-05/08/10. Non inferire che l'uso di una regione SEE elimini ogni possibile trasferimento attraverso supporto, telemetria o subfornitori.

### 9.2 Gestione sicura degli allegati e della ricerca

**SEC-POL-026 — Storage e indicizzazione.** Allegati in object storage compatibile S3 con metadati PostgreSQL, accesso autorizzato, cifratura, limiti di tipo/dimensione, controllo dei formati, quarantena e antivirus. Autorizzare anche anteprime, OCR e risultati di ricerca; verificare il tipo effettivo del file e trattare il contenuto come dato non fidato. Non rendere pubblico il bucket, non utilizzare l'identificatore del file come prova di autorizzazione. L'indice full text e OCR deve rispettare scope e rimozione secondo retention; le copie derivate sono incluse nel ciclo di protezione. Invio offline accodato e sincronizzato secondo regole di § 6. Formati, dimensioni, scanner e durata link sono dettagli HCM-08/10 (TBD-23/25). Non autorizzare il caricamento di documentazione clinica, come già escluso dal perimetro.

Riferimenti: REQ-OPS-009–011, REQ-APP-004/008, REQ-CHT-003/013/020, REQ-OPT-013, REQ-REP-003, REQ-SEC-008/010/016, REQ-ARC-008/010/011/012/016.

## 10. Cifratura, backup, segreti e continuità

### 10.1 Protezione crittografica e accessi infrastrutturali

**SEC-POL-027 — Cifratura e gestione chiavi.** Cifratura del traffico, con TLS moderno (1.2/1.3 come riferimento tecnico da validare), e dei dati a riposo in DB, storage, backup e cache locale sensibile. Utilizzare servizi nativi di gestione chiavi e segreti, KMS sotto controllo organizzativo, IAM a minimo privilegio, rotazione e audit; definire recupero delle chiavi affinché un backup non risulti inutilizzabile. Hash sicuro per password (non cifratura reversibile). Niente crittografia proprietaria. Nessuna chiave separata per singolo tenant obbligatoria v1; valutare cifratura applicativa selettiva se necessaria in base al rischio/DPIA. Provider, modalità e tempi di rotazione sono TBD-25, non fissati qui.

**SEC-POL-028 — Segreti e ambienti.** Separare dev, staging e prod, incluse credenziali, chiavi, account tecnici e accessi. Non scrivere segreti in repository, immagini container, log, configurazioni distribuite o documenti consultati dagli agenti AI. Le credenziali server non devono essere incorporate nei client; le credenziali di integrazione che devono stare in un client devono essere limitate per uso e ambiente secondo possibilità del fornitore. Privilegi di migrazione DB, amministrazione infrastrutturale e runtime separati. Accessi tecnici straordinari alla produzione con autorizzazione distinta, durata e ambito limitati e audit; nessun ruolo utente acquisisce accesso infrastrutturale dal solo ruolo tenant. Definire dettaglio IAM in HCM-05/10.

### 10.2 Backup e ripristino

**SEC-POL-029 — Protezione delle copie.** Backup completi giornalieri e incrementali/PITR, cifrati, isolati, protetti da accesso/cancellazione impropri, monitorati; alert in caso di fallimento. Includere DB, allegati, configurazioni, audit e componenti necessari al recupero; conservazione chiavi, manifest e compatibilità delle copie. Coerenza tra DB e storage è requisito, non mera presenza di file di backup. Geografia SEE e retention validate; durata e soluzione concreta TBD-13/25.

**SEC-POL-030 — Ripristino controllato.** Solo personale tecnico autorizzato attraverso procedura di disaster recovery, non pulsante nell'hub, nessun failover/HA iniziale obbligatorio. Prevedere esercitazioni periodiche reali in ambiente isolato, verifica di completezza, account/permessi, dati e allegati, riconciliazione delle code e controllo che dati già legittimamente eliminati non riappaiano disponibili. L'app offline conserva il piano utilizzabile entro le autorizzazioni valide e sincronizza quando il servizio torna; non garantire accessi o conferme nuove senza verifica di fattibilità/permessi. Durante il ripristino evitare ripetizione di notifiche, eventi e conferme già applicati; incertezza segnalata e trattata, non risolta mediante sovrascrittura.

### 10.3 Obiettivi e prova di continuità

| Misura | Riferimento preliminare | Condizione |
|---|---|---|
| RPO — perdita dati tollerata | 5 minuti | Obiettivo preliminare HCM-02; verificare con PITR e coerenza storage. |
| RTO — tempo di ripristino | 2 ore | Obiettivo preliminare, non SLA dimostrato. |
| Backup completi | Giornalieri | Decisione vigente. |
| Monitoraggio | Automatico, con alert | Modalità e frequenze tecniche da definire. |
| Restore test | Periodici | Frequenza esatta e scenari HCM-10/14; non adottare esempi come obblighi. |

La verifica deve misurare gli obiettivi in ambiente rappresentativo; il semplice successo di un comando di backup non equivale a prova di ripristino. Se infrastruttura o costi non consentono gli obiettivi preliminari, sottoporre scostamento e alternative sostanziali al titolare del progetto, non dichiarare SLA non testati. Non esiste garanzia assoluta di assenza di perdita degli eventi non ancora sincronizzati da un dispositivo perso o compromesso.

Riferimenti: REQ-SEC-007/013/014/016, REQ-ARC-005/009/010/012/013/017/019, REQ-HIS-002/003.

## 11. Verifica di sicurezza e rilascio controllato

**SEC-POL-031 — Security by design e test.** Integrare controlli automatici su codice, dipendenze, segreti, API, immagini container, isolamento, ruoli e permessi; penetration test indipendente prima della produzione e periodicamente. Dati di prova sintetici o realmente anonimizzati in dev/staging; vietare copie produttive non protette. Selezione strumenti, periodicità, criteri di gravità, SLA di correzione e responsabilità tecniche da dettagliare in HCM-10/14/16. Non è prevista piattaforma SOC avanzata.

**SEC-POL-032 — Gate di rilascio.** Vulnerabilità critiche note irrisolte o fallimenti di isolamento/controllo accessi bloccano rilascio. Rilascio in produzione richiede approvazione tecnica, evidenze di test, gestione delle migrazioni e rollback compatibile. Le patch di sicurezza hanno priorità; il costo della cloud definitiva può essere differito, non i controlli di sicurezza. L'aggiornamento app deve preservare le attività offline pendenti quando possibile, con aggiornamento obbligatorio solo quando richiesto da sicurezza/incompatibilità e gestione sicura della visita in corso. Non autorizzare il mantenimento indefinito di versioni incompatibili o vulnerabili.

### 11.1 Minacce e contromisure da sottoporre a test

| Minaccia | Controllo di progetto | Rischio da verificare |
|---|---|---|
| Furto credenziali | Password robuste, rate limit, TOTP opzionale, audit, reset sicuro | TOTP disattivata, account privilegiati, recupero ultimo D. |
| Furto sessione / workstation aperta | Revoca, scadenze massime, protezione client, blocco schermo | Persistenza senza logout per inattività; durata e azioni sensibili. |
| Escalation di privilegio | RBAC, eccezioni entro ruolo, delega solo D, check backend | Account multisede e oggetti indiretti. |
| Esposizione cross-tenant | RLS + check applicativo, scope nei dati derivati | Connessioni riusate, job, export, storage, ricerca, WebSocket. |
| Dispositivo perso/offline | Cache cifrata, limite offline, revoca e wipe | Intervallo senza connessione, titolo scaduto, eventi pendenti. |
| Allegato malevolo | Quarantena, antivirus, controllo contenuto, accesso firmato | Anteprima/OCR, download dopo revoca, file non supportato. |
| Esfiltrazione mediante report | Autorizzazione, separazione statistiche, audit, alert anomalie | Export di dati operativi leciti ma anomali; non bloccare indiscriminatamente. |
| Abuso da account privilegiato | Limiti non delegabili, audit protetto, privilegio minimo | Compromissione di D o tecnico, approvazioni operative sensibili. |
| Ransomware / perdita infrastruttura | Backup isolati, cifratura, restore test, DR | Coerenza tra DB e storage, chiavi, RPO/RTO, dati cancellati. |
| Monitoraggio sproporzionato | GPS mezzo, minimizzazione, no storico completo, gate legale | Raccolta fuori turno, provider, metriche derivate. |
| Dati clinici accidentalmente condivisi | Perimetro e istruzioni, accesso e retention | Note/allegati inappropriati; procedura aziendale di gestione, no classificatore AI inventato. |

Riferimenti: REQ-SEC-003/004/007/009/012–016, REQ-ARC-014/015/019/020.

## 12. Scenari di verifica e criteri di accettazione

Gli scenari seguono HCM-02; sono specifiche di test non ancora eseguiti. Per scenari parametrici o giuridici definire prima i TBD pertinenti. Ogni esito positivo presuppone che le altre condizioni di autorizzazione e fattibilità siano soddisfatte. Includere test negativi sia a livello UI sia API/database/worker e canali indiretti.

| ID | Scenario | Esito atteso | Riferimenti |
|---|---|---|---|
| SV-01 | GP attiva due tenant e tenta di aprire un paziente dal solo ruolo GP | Tenant inizializzati e separati; accesso ai dati operativi negato. | REQ-CFG-001, REQ-ARC-005 |
| SV-02 | A crea e modifica O e A ordinario nella propria sede | Operazione consentita senza approvazione D caso per caso; nessun aumento privilegi. | REQ-SEC-002 |
| SV-03 | A tenta creazione D o concessione di delega/statistiche | Negazione backend e audit pertinente. | REQ-SEC-001/002/011 |
| SV-04 | A accede a oggetto fuori sede o tenant tramite ID alterato | Nessun accesso o dato divulgato; traccia di sicurezza pertinente. | REQ-LIF-007, REQ-ARC-005 |
| SV-05 | Operatore temporaneamente trasferito tra due sedi | Canali e dati autorizzati coerenti con destinazione; nessun accesso corrente a origine; ripristino diritti pertinenti al rientro. | REQ-STA-002, REQ-CHT-014 |
| SV-06 | A tenta export KPI, audit o indicatori economici da API diretta | Negato anche se può esportare dati operativi. | REQ-REP-001/005/007, REQ-SEC-009 |
| SV-07 | D concede delega GDPR a un A, poi la revoca | Operazioni lecite in scope durante delega; nessuna dopo revoca; audit; statistiche ancora negate. | REQ-SEC-011 |
| SV-08 | A delegato configura sede A e tenta sede B o concessione a terzi | Solo sede autorizzata; negazione delle azioni estranee alla delega. | REQ-CFG-003 |
| SV-09 | Creazione account con password temporanea e primo login | Credenziale a scadenza, cambio obbligatorio; nessuna password nei log. | REQ-SEC-002/003 |
| SV-10 | Login con TOTP attiva e disattiva; password debole e tentativi ripetuti | Comportamenti secondo configurazione approvata; password debole rifiutata, rate limit e audit. | REQ-SEC-003 |
| SV-11 | Recupero email con token usato due volte e TOTP attiva | Secondo uso negato, reset non bypassa TOTP e non espone account. | REQ-SEC-005 |
| SV-12 | Sospensione O con visite confermate e sessioni attive | Revoca, segnalazione e proposta; confermate non cancellate silenziosamente. | REQ-SEC-002, REQ-VIS-001/002 |
| SV-13 | Due dispositivi validi, revoca di uno; riapertura browser con sessione valida | Una sessione revocata senza interrompere l'altra; sessione persistente nei limiti; scadenza massima verificata. | REQ-SEC-004/006 |
| SV-14 | Tentativo di riusare connessione DB o cache di tenant precedente | Nessuna lettura/scrittura cross-tenant. | REQ-ARC-005/011 |
| SV-15 | Tentativo di ricevere WS/notifica/export dopo revoca scope | Nessuna nuova divulgazione non autorizzata; link emessi verificati secondo limiti tecnici definiti. | REQ-ARC-005/008/010 |
| SV-16 | Visita offline, invio ripetuto e evento da due dispositivi | Idempotenza; conflitti incompatibili visibili, no sovrascrittura. | REQ-OPS-007, REQ-ARC-009 |
| SV-17 | Riassegnazione critica con operatore irraggiungibile | Nuova assegnazione non eseguibile senza verifica comunicazione; hub segnala. | REQ-COM-001/002 |
| SV-18 | Titolo offline scaduto o revocato | Nuove operazioni protette non ammesse dopo scadenza/revoca nota; al reconnect applicare revoca; coda trattata secondo regola validata. | REQ-OFF-001–003 |
| SV-19 | Wipe di dispositivo O irraggiungibile, poi riconnesso | Non dichiarare wipe completato finché non verificato; applicare quando possibile, dati server intatti. | REQ-SEC-007 |
| SV-20 | Operatore cerca nota interna A o agenda di altro operatore | Non esporre dati neppure nei payload o cache. | REQ-HUB-019, REQ-APP-002/003 |
| SV-21 | Allegato malevolo o download senza scope | Quarantena/negazione; nessuna indicizzazione non autorizzata. | REQ-CHT-003/020, REQ-ARC-010 |
| SV-22 | Utente ordinario tenta cancellazione diretta storico e chat | Negazione; procedura GDPR legittima resta separatamente possibile. | REQ-CHT-008, REQ-HIS-001/002 |
| SV-23 | Procedura GDPR su dati soggetti a obbligo di conservazione | Nessuna cancellazione in contrasto con obbligo; esito registrato. | REQ-SEC-008/011, REQ-HIS-003 |
| SV-24 | Scadenza dato e copia in indice OCR/cache | Rimozione derivati secondo policy validata; audit non replica dato eliminato. | REQ-SEC-008, REQ-CHT-020 |
| SV-25 | GPS simulato, dato obsoleto e ispezione del servizio intermedio | Ultimo dato e timestamp; nessun falso live, nessun storico completo, niente fallback smartphone. | REQ-SEC-010, REQ-OPS-010 |
| SV-26 | Richiesta Maps/Routes e push ispezionate | Solo dati necessari, niente nominativi/prestazioni a Google, push O solo turno. | REQ-SEC-016, REQ-CHT-013 |
| SV-27 | Tentativo di attivare GPS reale senza verifiche applicabili | Attivazione non autorizzata; test sintetici consentiti. | REQ-SEC-010 |
| SV-28 | Export anomalo incerto e token invalido | Alert per il primo senza sospensione arbitraria; negazione certa per il secondo. | REQ-SEC-009/012 |
| SV-29 | Backup fallito, restore e riconciliazione | Alert; misure RPO/RTO, coerenza file/DB, no riapparizione dei dati cancellati. | REQ-SEC-013 |
| SV-30 | Segreto in codice o log; vulnerabilità critica/isolamento fallito in pipeline | Controllo e blocco rilascio secondo criticità; nessun segreto persistente nei log. | REQ-SEC-014/015 |
| SV-31 | Disattivazione tenant mentre altri lavorano e un O è offline | Accessi e job operativi del tenant bloccati, altri isolati, dati preservati e revoca offline applicata nei limiti previsti. | REQ-CFG-009, REQ-OFF-002 |
| SV-32 | Aggiornamento obbligatorio dell'app con attività pendenti | Gestione sicura delle attività e compatibilità senza perdita evitabile; blocco versione secondo regola validata. | REQ-ARC-015, REQ-SEC-007 |

## 13. Tracciabilità delle decisioni di sicurezza

| Decisione origine | Requisito HCM-02 | Formalizzazione HCM-04 | Verifica prevista |
|---|---|---|---|
| 6.1.1 | REQ-SEC-001 | §§ 2–4, PER-015–017/019 | SV-03/04/06–08 |
| 6.1.2 | REQ-SEC-002 | §§ 3.2, 5.1 | SV-02/03/09/12 |
| 6.1.3 | REQ-SEC-003 | § 5.2 | SV-10 |
| 6.1.4 | REQ-SEC-004 | § 5.4 | SV-13/18 |
| 6.1.5 | REQ-SEC-005 | § 5.3 | SV-11 |
| 6.1.6 | REQ-SEC-006 | §§ 3.2, 5.4, 6 | SV-13/16 |
| 6.1.7 | REQ-SEC-007 | § 6 | SV-18/19/32 |
| 6.1.8 | REQ-SEC-008 | §§ 7.2, 10.2 | SV-23/24/29 |
| 6.1.9 | REQ-SEC-009 | § 8 | SV-03/06/28 |
| 6.1.10 | REQ-SEC-010 | § 9 | SV-25/27 |
| 6.1.11 | REQ-SEC-011 | §§ 3.5, 7.3 | SV-07/22/23 |
| 6.1.12 | REQ-SEC-012 | § 8.3 | SV-19/28 |
| 6.1.13 | REQ-SEC-013 | §§ 10.2–10.3 | SV-29 |
| 6.1.14 | REQ-SEC-014 | § 10.1 | SV-30 |
| 6.1.15 | REQ-SEC-015 | § 11 | SV-30 |
| 6.1.16 | REQ-SEC-016 | § 9.1 | SV-26 e verifica fornitori/regioni |
| CON-02 | REQ-COM-001/002 | § 6 | SV-17 |
| CON-06 | REQ-OFF-001/002/003 | §§ 5–6 | SV-18/19/31 |
| CON-07 | REQ-HIS-001/002/003 | §§ 7–8, 10.2 | SV-22–24/29 |

Riferimenti trasversali operativi e architetturali: HCM-03 BR-AUT-001–004, BR-HIS-001–002, BR-GPS-001–006, BR-REP-001, BR-CFG-006; HCM-02 REQ-CFG-001/003/009, REQ-ARC-005/008/009/010/012/014/015/016/017/019. CON-01 e CON-03 sono mantenute nelle condizioni di conferma e autorizzazione operativa; CON-04/05 rimangono regole matematiche, non attribuzioni di accesso.

## 14. Aspetti aperti, rischi e decisioni da sottoporre

| Rif. HCM-02 | Questione | Chiusura prevista |
|---|---|---|
| TBD-09 | Durate massime web/app/offline, rinnovi, clock e cache; comportamento alla scadenza durante visita. | HCM-07/08/09/14; analisi del rischio e prove su app. |
| TBD-10 | Ordine revoca/sync/wipe, eventi pendenti, errore e device compromesso. | HCM-08/14; progettare senza garantire ciò che è impossibile offline. |
| TBD-11 | Schema audit/storico, eventi, filtri, indici, accessi e minimizzazione. | HCM-07/08; definire dettaglio e verificare non divulgazione. |
| TBD-12 | Rettifica/limitazione/cancellazione/anonimizzazione, gestione terzi e accessi riservati. | HCM-07/08 e procedure privacy aziendali. |
| TBD-13 | Liceità e adempimenti GPS, dati personali, DPIA, conservazione, backup e trasferimenti. | Verifica giuridica prima del trattamento reale, HCM-10. |
| TBD-19 | Hardware, SIM, servizio GPS, frequenza, accesso, qualità e costi. | HCM-05/08/10, subordinato a TBD-13. |
| TBD-22 | Permission key e scope esatto (D operatività, account multisede, chat individuali, eventuali eccezioni cataloghi); recupero ultimo D, email/link, secondo fattore e soglie rate limit/audit. | HCM-07/08/09/14; analisi rischio e test, nessun ampliamento implicito. |
| TBD-23 | Minimo Android, cache/Keystore, formati/limiti file, OCR e notifiche. | HCM-05/08/09/14; verifica su dispositivi. |
| TBD-25 | Provider, servizi SEE, IAM, KMS, retention/backup/restore, test periodici, SLA e costi. | HCM-05/08/10/14; verifica tecnica ed economica. |
| TBD-16 | Verifica letterale delle decisioni originali e numerazione. | HCM-12/13; fonti e tracciabilità. |

### 14.1 Decisioni sostanziali e condizioni di escalation

Non si individua, alla data della presente bozza e sulla base delle fonti consultate, una nuova scelta funzionale che debba essere presa subito dal titolare del progetto per produrre HCM-05. Non è però approvata l'attivazione in produzione. Se la verifica successiva richiede uno dei cambiamenti seguenti, sottoporlo esplicitamente prima dell'implementazione o attivazione interessata:

- Rendere TOTP obbligatoria, introdurre un diverso modello di sessione o reautenticazione sensibile con impatto significativo sull'operatività.
- Ampliare l'accesso di A, D o GP a dati, chat individuali, sedi o account altrui oltre il perimetro documentato; definire eventuali recuperi straordinari con responsabilità aziendali nuove.
- Scegliere una durata offline che comporti un compromesso sostanziale tra protezione e continuità delle visite.
- Approvare il trattamento GPS reale, le procedure legali applicabili, l'acquisizione durante pause/fuori turno e le politiche di conservazione effettive.
- Accettare costi di infrastruttura/fornitori o scostamenti sostanziali dagli obiettivi preliminari di continuità.

Le decisioni tecniche di dettaglio possono essere formalizzate autonomamente entro i vincoli approvati; quelle sopra non sono decisioni già prese. I rischi di TOTP facoltativa, scadenza offline e accesso tecnico eccezionale non sono occultati né dichiarati risolti mediante la sola documentazione.

## 15. Condizioni di validazione e revisioni

Per la futura messa in produzione: verificare la matrice con casi consentiti e negati; chiudere i TBD bloccanti; garantire isolamento cross-tenant anche sui canali indiretti; dimostrare sicurezza del recupero account, revoca, offline e cancellazione; completare verifiche giuridiche e dei fornitori; eseguire penetration test e restore test; approvare il rilascio secondo HCM-14/15. La configurazione dell'Agent Harness in HCM-16 dovrà vietare agli agenti di ampliare permessi, usare dati reali non autorizzati, accedere a segreti o modificare unilateralmente i vincoli di sicurezza.

La matrice PER-001–066, le policy SEC-POL-001–032 e gli scenari SV-01–32 sono identificativi documentali introdotti in HCM-04. Non rappresentano nuove funzionalità indipendenti. Le regole di minimo privilegio, il controllo dei dati derivati, la gestione dei link, il trattamento degli account multisede e gli scenari sono formalizzazioni tecniche prudenziali, non modifiche approvate del perimetro. Resta aperto il confronto con l'intera trascrizione originale.

| Versione | Data | Modifica | Stato |
|---|---|---|---|
| 1.0.0-draft | 29/11/2026 | Prima formalizzazione di ruoli, permessi, isolamento, autenticazione, offline, GDPR, audit, GPS, sicurezza e continuità | Bozza consolidata sul materiale disponibile; non certificazione di conformità |

**Fine HCM-04.**
