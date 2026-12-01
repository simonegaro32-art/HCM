# HCM-03 — Regole operative e vincoli aziendali

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft  
**Data:** 29 novembre 2026  
**Stato:** bozza consolidata sul materiale disponibile; non baseline certificata sullo storico originale  
**Documenti di riferimento:** HCM-01 v1.0.0-draft; HCM-02 v1.0.0-draft.2.

## 1. Scopo e autorità documentale

HCM-03 traduce i requisiti funzionali in regole applicabili ai processi aziendali, in condizioni di ammissibilità, in precedenze tra decisioni e in condizioni di gestione delle eccezioni. È destinato agli amministrativi, alla Direzione, ai progettisti del motore di pianificazione e agli agenti di sviluppo. Non sostituisce HCM-02 e non introduce un secondo insieme indipendente di funzionalità.

Fonti effettivamente consultate: `HCM-01_Visione_Obiettivi_Perimetro.md` e `HCM-02_Specifiche_Requisiti_Funzionali_v1.0.0-draft.2.md`, incluse le sezioni D (riconciliazioni), G (TBD), H (precedenze) e le 192 voci censite. HCM-02 deriva dal riepilogo delle decisioni originali e dalla delega di riconciliazione CON-01–07; non è una trascrizione integrale. I riferimenti `REQ-*` rinviano agli identificativi stabili di HCM-02. I nuovi `BR-*` identificano regole derivate, non nuove decisioni di prodotto. I passaggi procedurali sono una formalizzazione operativa; non attestano l'esistenza di implementazioni o test eseguiti.

### 1.1 Convenzioni

| Categoria | Significato |
|---|---|
| H — Vincolo duro | Non derogabile nella pianificazione o nella conferma. Un evento reale può violare le previsioni, ma non autorizza nuove assegnazioni incompatibili. |
| G — Governance | Condizione di autorizzazione, controllo umano, tracciabilità o eseguibilità. |
| P — Preferenza | Criterio di ordinamento/ottimizzazione subordinato a vincoli e precedenze. |
| C — Configurabile | Regola definita; valore o impostazione modificabile nei limiti previsti. |
| E — Eccezione operativa | Evento reale da registrare, contenere e gestire, senza alterare silenziosamente gli impegni. |
| X — Esclusione | Comportamento o funzionalità che non deve essere introdotta. |
| TBD | Dettaglio da definire, calibrare o verificare; non equivale a libertà di scelta dell'implementatore. |

Nel seguito, «confermare» indica l'azione autorizzata sull'impegno operativo, «pubblicare» la disponibilità del piano sull'app, «eseguibile» il soddisfacimento delle condizioni operative per procedere. Una visita pubblicata può non essere eseguibile; una proposta fattibile non è una visita confermata.

## 2. Regole fondamentali e ordine di precedenza

| ID | Tipo | Regola operativa | Riferimenti HCM-02 |
|---|---|---|---|
| BR-ORG-001 | H | Ogni operazione deve appartenere a un tenant identificato; nessun dato, operatore, veicolo o piano è condivisibile tra aziende. | REQ-LIF-007, REQ-ARC-005 |
| BR-ORG-002 | H | La sede è selezionata obbligatoriamente. L'hub opera su una sede alla volta; le notifiche multisede e le statistiche autorizzate non ampliano le autorizzazioni operative. | REQ-REQ-006, REQ-HUB-016, REQ-HUB-017, REQ-REP-006 |
| BR-ORG-003 | H | Un operatore ha una sede operativa corrente esclusiva nell'intervallo interessato. Un trasferimento temporaneo nella stessa azienda non autorizza sovrapposizioni fra sedi. | REQ-STA-002, REQ-CHT-014 |
| BR-ORG-004 | G | L'amministrativo autorizzato conferma le proposte e le modifiche conseguenti; il motore non modifica automaticamente appuntamenti e risorse confermate. | REQ-REQ-003, REQ-REQ-009, REQ-HUB-003, REQ-HUB-009 |
| BR-ORG-005 | H | Non è possibile utilizzare la conferma umana per superare un vincolo duro. La proposta è rivalidata sulle condizioni correnti al momento della conferma. | REQ-HUB-009, REQ-ARC-017, REQ-OPT-001 |
| BR-ORG-006 | E | Le variazioni reali di disponibilità devono essere registrabili anche quando invalidano un piano. La conferma preesistente resta distinta dalla fattibilità corrente; alert e risoluzione assistita. | REQ-VIS-001, REQ-VIS-002, REQ-VIS-003, REQ-STA-014, REQ-VEH-008 |
| BR-ORG-007 | X | Il sistema è operativo/logistico: nessun PAI, cartella clinica, diagnosi, terapia, inventario, fatturazione, contabilità o paghe. | REQ-REQ-001, REQ-VEH-006, REQ-REP-005 |
| BR-ORG-008 | G | Le modifiche sostanziali e le rettifiche sono attribuibili; lo storico operativo è separato dall'audit di sicurezza. | REQ-LIF-008, REQ-HUB-012, REQ-SEC-009 |

### 2.1 Precedenza fra regole concorrenti

1. Isolamento dei dati, autorizzazioni, condizioni di sicurezza e presupposti giuridici applicabili sono precondizioni, non termini della funzione economica.
2. Fattibilità delle nuove assegnazioni: qualifiche, sede, risorse, disponibilità, intervalli, spostamenti, rientro e assenza di sovrapposizioni.
3. Protezione degli impegni confermati: in ordinario non spostare appuntamenti esistenti; in urgenza applicare il percorso specifico di ricerca e le soglie inderogabili sui ritardi previsti. Un cambiamento dell'orario concordato richiede nuova verifica del paziente e conferma.
4. Ricerca e ordinamento delle alternative: criteri della sezione 7, subordinati ai punti precedenti. L'urgenza non è un'autorizzazione a superare vincoli o a operare tra aziende.
5. Approvazione dell'amministrativo e controllo delle comunicazioni critiche; solo allora l'assegnazione può divenire operativa.
6. Pubblicazione, registrazione degli eventi effettivi e aggiornamento ETA. Gli eventi reali si registrano come avvenuti, anche quando evidenziano anomalie: non falsificare i dati per conformarli al piano.

## 3. Sedi, operatori, turni e disponibilità

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-RES-001 | H | L'idoneità è verificata per qualifica richiesta; l'operatore può possedere più qualifiche ma non occupare simultaneamente due attività incompatibili. Non usare preferenze personali o territoriali individuali per assegnare. | REQ-STA-001, REQ-STA-009, REQ-STA-011 |
| BR-RES-002 | H | Turni settimanali/mensili, mezze giornate, turni spezzati e pause importate o inserite manualmente costituiscono la disponibilità effettiva. Non pianificare pause autonomamente nella v1. | REQ-STA-003, REQ-STA-005 |
| BR-RES-003 | H | Ogni visita e gli spostamenti correlati, eventuale attesa, nonché il rientro finale necessario devono essere contenuti nel turno utilizzabile. Nessuno straordinario pianificato. | REQ-STA-006, REQ-STA-016, REQ-OPS-002 |
| BR-RES-004 | E | Ritardi o prolungamenti realmente avvenuti si registrano; avvisare per rischio o sforamento effettivo e proporre rimedi quando opportuno. Non cancellare l'evento reale. | REQ-STA-006, REQ-STA-013 |
| BR-RES-005 | G | Tutti gli operatori sono considerati abilitati alla guida secondo la decisione disponibile. Non introdurre preferenze o un modulo di gestione scadenze patente; la premessa va garantita dall'azienda. | REQ-STA-007 |
| BR-RES-006 | G | Per assenza improvvisa il motore genera fino a tre scenari comparabili; per sostituzione manuale propone ripianificazione locale. L'amministrativo seleziona e conferma. | REQ-STA-004, REQ-STA-010 |
| BR-RES-007 | E | L'operatore può segnalare la fine anticipata del turno; l'hub aggiorna la valutazione di disponibilità, segnala impatti e propone alternative, senza trasferire silenziosamente visite. | REQ-STA-012 |
| BR-RES-008 | C | Festivi trattati come giorni ordinari sulla base di turni e risorse reali. Nessun blocco festivo autonomo. | REQ-HUB-027 |

### 3.1 Importazione turni: regole di prevalenza

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-IMP-001 | G | Importazione Excel completa per il perimetro/periodo dichiarato, mediante mapping salvabile, anteprima e validazione bloccante degli errori. Conferma esplicita prima di applicare. | REQ-STA-003, REQ-CFG-008 |
| BR-IMP-002 | G | L'ultimo Excel validamente confermato è autorevole nel periodo e perimetro coperto: sostituisce le precedenti disponibilità e modifiche manuali, comprese pause. Fuori dal perimetro non modifica i dati. | REQ-STA-014, REQ-STA-015 |
| BR-IMP-003 | E | Se l'importazione rende incompatibile una visita confermata, conservare l'impegno, marcare la fattibilità corrente come negativa, evidenziare causa e proporre soluzione. Non rifiutare l'intera realtà dei turni per salvare il piano precedente. | REQ-STA-014, REQ-VIS-001, REQ-VIS-002, REQ-VIS-003 |
| BR-IMP-004 | H | Una proposta calcolata sui turni precedenti non può essere confermata senza rivalidazione. Modifiche concorrenti devono essere protette da controlli transazionali/versione. | REQ-HUB-011, REQ-ARC-017 |

Procedura: acquisire file → scegliere formato/mapping → identificare periodo e sede → mostrare anteprima ed errori → confermare import → aggiornare disponibilità → valutare piani e richieste pendenti → notificare incompatibilità → generare proposte dove previsto → confermare eventuali cambiamenti separatamente. La semantica dei campi vuoti, del matching e delle strutture accettate resta TBD-20; non interpretare silenziosamente un dato ambiguo.

## 4. Veicoli, equipaggi e attrezzature

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-VEH-001 | H | Solo veicoli della sede e disponibili nel periodo effettivo; no doppia assegnazione. Assegnazione automatica in proposta e approvazione amministrativa. | REQ-VEH-001, REQ-VEH-002 |
| BR-VEH-002 | H | Un mezzo resta normalmente lo stesso durante il turno; cambi necessari si effettuano in sede e con approvazione. Nessuno scambio di equipaggio sul territorio o itinerario di prelievo/rilascio degli operatori. | REQ-VEH-003, REQ-VEH-004 |
| BR-VEH-003 | H | Visita normale: un operatore e un mezzo. Quando servono più professionisti, sincronizzarne la presenza mediante equipaggi ricomposti in sede o mezzi distinti che raggiungono lo stesso paziente. Verificare tutte le risorse e tutti i viaggi necessari. | REQ-VEH-003, REQ-REQ-002 |
| BR-VEH-004 | C | Il mezzo tornato in sede è riutilizzabile subito salvo preparazione o indisponibilità impostata dall'amministrativo. Un ETA di rientro non equivale a disponibilità reale certa. | REQ-VEH-007, REQ-VEH-009 |
| BR-VEH-005 | E | Il guasto o l'indisponibilità manuale possono essere registrati immediatamente; analizzare impatti sulle confermate, proporre fino a tre scenari e considerare il recupero del mezzo/operatori se immobilizzati. Nessuna cancellazione automatica. | REQ-VEH-005, REQ-VEH-008, REQ-VIS-002 |
| BR-VEH-006 | E/C | Segnalare ritardo stimato di rientro oltre soglia; segnalare comunque i conflitti reali anche sotto soglia. Rientro stimato ed effettivo restano distinti. | REQ-VEH-009 |
| BR-EQP-001 | H | Attrezzature associate agli operatori; il catalogo indica le necessarie e l'amministrativo può aggiungerne eccezionalmente per visita. Nessuna sostituzione automatica del requisito o funzione di inventario. | REQ-REQ-002, REQ-VEH-006 |
| BR-EQP-002 | G | Checklist giornaliera unica: dotazione standard persistente + extra deduplicati derivanti dalle visite confermate e dalle aggiunte manuali; aggiornamenti preservano le spunte già pertinenti. | REQ-REQ-005, REQ-APP-005 |
| BR-EQP-003 | E | Attrezzatura non disponibile: avviso all'amministrativo e decisione operativa, senza annullamento automatico della visita. L'approvvigionamento si verifica fuori dal sistema; non rappresentare come disponibile un'attrezzatura dichiarata mancante. | REQ-VEH-006, REQ-APP-005 |

Il controllo di attrezzatura prevista in fase di pianificazione non equivale alla spunta effettiva giornaliera. La spunta negativa segnala una nuova condizione reale; non costituisce da sola una decisione sulla cancellazione. Il modello puntuale di indisponibilità/risoluzione è da precisare in HCM-06/07/09 senza introdurre inventario.

## 5. Acquisizione, richieste e ricorrenze

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-REQ-001 | G | Solo l'amministrativo crea richieste formali; l'operatore può segnalare via chat, non creare visite o richieste. | REQ-HUB-033, REQ-REQ-003 |
| BR-REQ-002 | H | Anagrafica minima (nome, cognome, telefono, domicilio) e informazioni operative di accesso; nessun dato clinico. | REQ-REQ-001, REQ-REQ-007 |
| BR-REQ-003 | G | Prestazioni dal catalogo aziendale: durata standard, qualifiche, quantità, attrezzature, extra. Le modifiche per singola visita non riscrivono automaticamente il catalogo. | REQ-REQ-002 |
| BR-REQ-004 | H | Due priorità operative: ordinaria e urgente. Nessun terzo livello per prenotazioni. Un messaggio urgente in chat non è automaticamente una richiesta urgente di prestazione. | REQ-REQ-004, REQ-CHT-004 |
| BR-REQ-005 | G | Richiesta unica multiprestazione ammessa, con regole proprie per ogni prestazione; si possono confermare le sole occorrenze fattibili. | REQ-REQ-008, REQ-LIF-002 |
| BR-REQ-006 | G | In mancanza di soluzione, conservare la richiesta come non pianificabile/pendente e mostrare fino a tre alternative pertinenti con motivazioni. Nessuna visita ordinaria confermata senza risorse. | REQ-LIF-003, REQ-HUB-006 |
| BR-REQ-007 | C | Riesame richieste pendenti in modo ibrido: eventi, controllo periodico configurabile o manuale, urgenze prima e deduplicazione delle elaborazioni. | REQ-LIF-004 |
| BR-REQ-008 | G | Scadenze operative derivate dai dati autorizzati; supervisione e notifiche, senza creazione automatica di un impegno. | REQ-LIF-005, REQ-LIF-006 |
| BR-REQ-009 | G | Segnalare possibile duplicato stesso paziente/prestazione/giorno in sede, escludendo annullate; avviso non bloccante. La deduplicazione tecnica delle richieste ripetute è invece obbligatoria. | REQ-HUB-025, REQ-ARC-017 |
| BR-REQ-010 | G | Trasferimento manuale di richieste non confermate tra sedi della stessa azienda da amministrativi autorizzati; ricezione e presa in carico, storico. Nessun trasferimento automatico o interaziendale. | REQ-HUB-032 |
| BR-REQ-011 | X | Nessun calendario dedicato di indisponibilità paziente, nessun archivio attivo/inattivo; l'amministrativo verifica disponibilità e gestisce i dati secondo retention. | REQ-HUB-026, REQ-HUB-029 |
| BR-REQ-012 | G | Correzione del domicilio nel normale flusso anagrafico; visite future già confermate da verificare/modificare singolarmente; conservare indirizzo storico. Proposte operatore soggette ad approvazione. | REQ-HUB-030, REQ-OPS-012 |

### 5.1 Ricorrenze

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-REC-001 | G | Acquisire frequenza, numero/estensione delle occorrenze secondo richiesta; elaborare l'intero programma nella misura in cui sono disponibili turni e risorse. Occorrenze residue riproposte quando arrivano nuovi dati; conferma parziale esplicita. | REQ-REQ-003, REQ-LIF-002, REQ-OPT-012 |
| BR-REC-002 | P | Favorire lo stesso operatore nei programmi ricorrenti entro tolleranza economica, senza sacrificare copertura e fattibilità; non imporre il medesimo orario. | REQ-STA-008, REQ-OPT-011, REQ-ECO-001, REQ-ECO-002, REQ-ECO-003 |
| BR-REC-003 | G | Modifica di una singola occorrenza oppure di questa e delle successive, con preview e conferma; passato non modificato. | REQ-HUB-007 |
| BR-REC-004 | G | Annullare singola occorrenza o terminare definitivamente la serie da una data, con motivo e conferma. Nessuna sospensione/riattivazione dedicata; eventuale nuovo programma è una nuova richiesta. | REQ-HUB-024 |
| BR-REC-005 | H | L'orizzonte di sette giorni riguarda l'ottimizzazione operativa generale, non impedisce di prenotare oltre sette giorni se esistono dati di disponibilità. | REQ-OPT-012 |

## 6. Tempo operativo e vincoli di pianificazione

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-TIM-001 | H | La finestra iniziale è un vincolo per individuare slot; dopo verifica col paziente si conferma un orario puntuale. Non spostarlo automaticamente entro la finestra originaria. | REQ-HUB-028 |
| BR-TIM-002 | H | Distinguere orario concordato, stimato (ETA) ed effettivo. Aggiornare le previsioni senza riscrivere l'accordo o il dato realmente registrato. | REQ-SCH-001, REQ-SCH-002, REQ-SCH-003 |
| BR-TIM-003 | H | Inizio prenotabile su griglia di 15 minuti; arrotondare in avanti il primo inizio utile e rivalidare. Durata, spostamenti, ETA e tempi reali non vengono arrotondati alla griglia. | REQ-OPT-008 |
| BR-TIM-004 | H | Durata della visita secondo prestazione/override autorizzato, non ridotta per rendere fattibile un piano; presenza sincronizzata dei professionisti richiesti. | REQ-REQ-002, REQ-VEH-003 |
| BR-TIM-005 | H/C | Verificare la disponibilità per tutti i tratti di viaggio necessari prima e dopo la visita e per il rientro; applicare buffer proporzionale configurabile, entro minimo/massimo, quando abilitato. | REQ-STA-016, REQ-OPT-005, REQ-OPT-007 |
| BR-TIM-006 | C | Rientro intermedio in sede se il vuoto supera soglia e il tragitto andata/ritorno è compatibile con prossima visita; altrimenti attesa sul territorio. Rientro necessario per cambi equipaggio/mezzo/attrezzatura ove applicabile. Rientro finale inderogabile in pianificazione. | REQ-OPS-002, REQ-STA-016 |
| BR-TIM-007 | H | Nessuna sovrapposizione di occupazioni incompatibili per operatore o veicolo; considerare intervalli di servizio, viaggio, attese e impegni necessari. Nessuna divisione della visita per aggirare il turno. | REQ-STA-016, REQ-VEH-001, REQ-ARC-017 |
| BR-TIM-008 | H/G | Tempi di percorrenza con Google Routes secondo fasce di partenza e traffico previsionale, dopo filtro delle risorse; se dati validi insufficienti, non confermare l'assegnazione interessata. Conservare piani già confermati e segnalare il degrado. | REQ-OPT-013, REQ-OPT-016 |

### 6.1 Condizione di fattibilità astratta

Una nuova assegnazione è ammissibile soltanto quando risultano contemporaneamente vere le condizioni pertinenti: tenant/sede autorizzati; prestazione e numero di professionisti richiesti; qualifiche; disponibilità del personale; mezzi e attrezzatura prevista; assenza di conflitti; viaggio e rientro fattibili; rispetto dei vincoli temporali e degli impegni protetti; informazioni sufficienti e aggiornate per verificarli. Una proposta ammissibile resta non confermata finché l'amministrativo non approva. Non confondere tale predicato con una formulazione matematica già approvata: intervalli, matrici tempi, buffer, soglie, tolleranze e sincronizzazione saranno formalizzati in HCM-06 e HCM-07.

## 7. Pianificazione ordinaria e priorità urgente

### 7.1 Ordinaria

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-PLN-001 | H | Cercare sulla data richiesta senza spostare visite confermate. Filtrare risorse incompatibili prima di calcolare i viaggi necessari. | REQ-OPT-005, REQ-OPT-013 |
| BR-PLN-002 | P | A parità di slot selezionare la combinazione ammissibile a minor costo incrementale; non introdurre bilanciamento individuale o tolleranza generale. La parità esatta resta TBD-07. | REQ-OPT-009 |
| BR-PLN-003 | P/G | Mostrare cinque migliori slot distinti ordinati per costo incrementale, con ordinamento cronologico a parità; possibilità di mostrare altri slot. Se data richiesta non soddisfatta, cercare date alternative vicine (anche precedenti ma future) e ordinare per prossimità. | REQ-OPT-005, REQ-OPT-010 |
| BR-PLN-004 | G | L'amministrativo sceglie, verifica orario con paziente, può modificare proposta assistita; conferma dopo rivalidazione. Non mostrare soluzioni incompatibili come disponibili. | REQ-HUB-009, REQ-HUB-028, REQ-OPT-010 |
| BR-PLN-005 | H | Se manca soluzione, non generare una visita ordinaria confermata senza risorse. Mantenere richiesta pendente con alternative/motivazioni. | REQ-HUB-006, REQ-LIF-003 |

### 7.2 Urgente: ricerca progressiva

| Livello | Ricerca prevista | Esito se non ammissibile |
|---|---|---|
| 1 — Territorio/slot | Cercare uno slot o inserire la prestazione a un operatore idoneo già sul territorio; valutare tutti gli impatti successivi e il rientro. | Scartare alternative che non rispettano vincoli/soglie; proseguire al livello successivo secondo regole di arresto/avanzamento. |
| 2 — Sede | Cercare operatore qualificato e mezzo liberi presso la sede per l'intero percorso, incluso rientro. | Se nessuna soluzione ammissibile, valutare riorganizzazione entro vincoli. |
| 3 — Riorganizzazione | Generare scenari alternativi pertinenti, localizzati quando possibile, con impatti espliciti sulle visite e sulle risorse. | Se non risolvibile, mantenere la richiesta pendente/non pianificabile e informare l'amministrativo. |
| 4 — Fallback | Supervisione amministrativa dell'impossibilità e decisione organizzativa esterna, senza dichiarare una soluzione non fattibile come ammissibile. | Nessun automatismo interaziendale, straordinario pianificato o violazione dei vincoli. |

La tabella formalizza il percorso indicato da REQ-OPT-005, REQ-OPT-006, REQ-TER-001/002 e CON-05; non introduce ulteriori poteri o servizi. Il dettaglio del livello 3 e delle condizioni esatte di arresto e avanzamento resta TBD-08, inclusa la distinzione tra disponibilità di slot e inserimento sul territorio. Il criterio economico confronta soluzioni all'interno del livello applicabile, non annulla la precedenza territoriale.

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-URG-001 | P | Priorità territoriale applicata come strategia di ricerca specifica dell'urgenza, non preferenza territoriale personale o esclusione degli operatori in sede. | REQ-TER-001, REQ-TER-002 |
| BR-URG-002 | H/C | Valutare ritardi previsti su tutte le visite successive interessate: individuali, complessivi, numero di visite, assorbimento nei vuoti e rispetto del turno; limite massimo assoluto configurabile ma inderogabile per la proposta. | REQ-OPT-006, REQ-URG-001 |
| BR-URG-003 | G | Se scenario ammissibile entro soglia, mostrare gli impatti, richiedere verifica dei pazienti interessati e previa approvazione amministrativa; non aggiornare automaticamente l'orario concordato. | REQ-URG-002, REQ-HUB-028, REQ-OPT-005 |
| BR-URG-004 | H | Un ritardo previsto da inserimento urgente oltre soglia non è autorizzabile in questo percorso, anche con conferma umana. Un ritardo reale oltre soglia è invece un'anomalia da registrare e gestire. | REQ-URG-001, REQ-STA-006, REQ-OPT-014 |
| BR-URG-005 | G | Se non esistono soluzioni ammissibili note, segnalare l'esito correttamente e tenere la richiesta in supervisione. Un timeout senza soluzione non prova l'infattibilità. | REQ-LIF-003, REQ-OPT-015 |

### 7.3 Gerarchia economica

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-OPT-001 | P | Dopo vincoli duri, gerarchia generale lessicografica: massimizzare urgenze soddisfatte (U), poi numero totale (N), minimizzare costo logistico (L), infine favorire continuità (C). | REQ-OPT-001, REQ-OPT-003 |
| BR-OPT-002 | P | L comprende distanza, tempo di viaggio, inattività e penalità crescente per attese lunghe; coefficienti e unità in HCM-06. | REQ-OPT-003 |
| BR-OPT-003 | P | Per ricorrenze, specifica tolleranza economica può privilegiare continuità a parità dei livelli superiori; nessuna preferenza assoluta e nessun obbligo dello stesso orario. | REQ-OPT-011, REQ-ECO-002, REQ-ECO-003 |
| BR-OPT-004 | G | Motore unico adattivo; evitare solver e ricalcoli costosi quando sufficiente un controllo diretto, usare limiti temporali e validazione indipendente. Non presentare una soluzione euristica come ottima senza evidenza. | REQ-OPT-004, REQ-OPT-015, REQ-ARC-018 |

## 8. Ciclo di vita, stati ed eseguibilità

### 8.1 Dimensioni distinte

| Dimensione | Stati/concetti riportati dalle fonti | Regola |
|---|---|---|
| Richiesta | Bozza, da pianificare, in elaborazione, proposta disponibile, non pianificabile, parzialmente pianificata, confermata, in corso, completata, annullata (secondo entità pertinente). | Rappresentare la copertura complessiva; la conferma parziale non rende confermate le occorrenze residue. |
| Proposta | Alternativa non confermata, soggetta a rivalidazione; selezione amministrativa. | Non riserva definitivamente risorse e non è un incarico eseguibile. |
| Visita | Confermata, in corso, completata, annullata, non eseguita, interrotta; arrivo come evento distinto dall'inizio. | Gli eventi reali e le rettifiche non vanno confusi con lo stato della richiesta. |
| Fattibilità corrente | Compatibilità attuale, conflitto/non fattibilità con causa. | Una confermata può diventare non fattibile; non perdere l'accordo originario. |
| Eseguibilità/comunicazione | Condizioni di autorizzazione e di comunicazione critica soddisfatte o non soddisfatte. | Una riassegnazione critica non è eseguibile fino alla verifica di avvenuta comunicazione. |
| Pubblicazione e sincronizzazione | Visibile online; consegna/sync pendente in offline; consegna distinta da lettura. | Pubblicazione immediata delle confermate, senza attendere controllo D-1. |

Questi sono concetti funzionali e non enumerazioni di database definitive. Non si introduce uno stato numerico aggiuntivo per ogni casistica. La matrice completa delle transizioni, in particolare gli aggregati richiesta/occorrenze e gli esiti misti, resta TBD-04 per HCM-07/09.

### 8.2 Transizioni operative principali

| Evento | Precondizione | Esito da preservare | Riferimenti |
|---|---|---|---|
| Creazione richiesta | Amministrativo autorizzato; sede e dati minimi. | Bozza o avvio ricerca; non confermata automaticamente. | REQ-REQ-003, REQ-REQ-006, REQ-LIF-001 |
| Ricerca completata | Dati sufficienti. | Proposte fattibili o esito motivato non pianificabile; timeout distinto. | REQ-LIF-003, REQ-OPT-015 |
| Conferma | Rivalidazione, verifica col paziente, approvazione. | Impegno, risorse assegnate, pubblicazione immediata; eventuale condizione critica offline. | REQ-HUB-028, REQ-HUB-031, REQ-COM-002 |
| Evento reale di indisponibilità | Visita già confermata. | Conferma preservata, fattibilità aggiornata, alert/proposte. | REQ-VIS-001, REQ-VIS-002, REQ-VIS-003 |
| Arrivo | Operatore assegnato, con azione di conferma; fallback manuale. | Evento di arrivo distinto dall'avvio. | REQ-OPS-011, REQ-APP-002 |
| Inizio | Visita da eseguire, autorizzazioni e condizioni applicabili. | In corso, tempo effettivo. | REQ-APP-002 |
| Fine | Visita iniziata. | Completata, tempo effettivo, ETA successive aggiornate. | REQ-APP-002, REQ-OPS-001 |
| Mancata esecuzione | Visita non effettuata. | Non eseguita con causa; possibile proposta recupero in giornata, previa approvazione/verifica. | REQ-OPS-005, REQ-OPS-006 |
| Interruzione | Visita già iniziata e non completata. | Interrotta con causa obbligatoria, tempi e alert; nessuna ripresa/recupero automatici. | REQ-HUB-023 |
| Annullamento | Azione amministrativa consentita. | Motivo, conferma, rilascio risorse e storico; nessuna ottimizzazione dedicata. | REQ-HUB-008, REQ-HUB-024 |
| Riapertura | Completamento erroneo, risorse compatibili e autorizzazione. | Ritorno operativo alla visita, inizio conservato e fine precedente invalidata nello storico; conteggio unico. | REQ-HUB-022 |

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-LIF-001 | G | Conservare distinzione delle dimensioni di cui sopra, compresa conferma parziale e pubblicazione. | REQ-LIF-001, REQ-LIF-002, REQ-VIS-001, REQ-VIS-003 |
| BR-LIF-002 | G | Una confermata non viene automaticamente annullata, spostata o riassegnata a causa di un evento reale; proporre risoluzione ove previsto. | REQ-VIS-002, REQ-REQ-009 |
| BR-LIF-003 | G | Pubblicazione immediata dopo conferma indipendentemente da data visita; l'operatore offline riceve alla sincronizzazione, fermo il blocco critico. | REQ-HUB-031, REQ-OPS-008, REQ-COM-002 |
| BR-LIF-004 | G | Controllo del piano D-1 ore 16 e prima dell'avvio della giornata, più controlli a evento. Orari configurabili come previsto; verifica non equivale a pubblicazione o modifica automatica. | REQ-HUB-034, REQ-CFG-002 |

## 9. Esecuzione sul territorio e gestione delle anomalie

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-EXE-001 | G | Agenda operatore consultabile per giorno/settimana/mese; dettaglio visita e istruzioni operative. Navigazione, conferma arrivo, inizio, fine; nessun pulsante partenza obbligatorio. | REQ-APP-001, REQ-APP-002, REQ-APP-003, REQ-OPS-009 |
| BR-EXE-002 | G | Prossimità geolocalizzata del telefono solo se autorizzata, con conferma dell'operatore e fallback manuale; arrivo distinto da inizio. Google Maps gestisce navigazione e deviazioni stradali. | REQ-OPS-011, REQ-OPS-013, REQ-APP-004 |
| BR-EXE-003 | E | Fine visita aggiorna ETA e fattibilità delle successive; se ritardo assorbito, evitare solver non necessario. Ritardo rispetto all'orario concordato segnalato anche se piccolo; impatti significativi producono proposte locali fino a tre. | REQ-OPS-001, REQ-STA-013, REQ-OPT-014 |
| BR-EXE-004 | E | Mancato contatto: nessuna attesa minima o numero di chiamate imposto dal software. Operatore decide secondo pratica aziendale e registra non eseguita con causa se la visita non avviene. | REQ-OPS-005, REQ-OPS-006 |
| BR-EXE-005 | E | Non eseguita: ragione strutturata ed eventuale nota operativa; avvisare hub e cercare eventuale recupero in giornata, soggetto a fattibilità, disponibilità paziente e approvazione. | REQ-OPS-005 |
| BR-EXE-006 | E | Interrotta: causa obbligatoria tra paziente/attrezzatura/operatore/ambiente/altro con nota, tempi reali, alert e storico. Nuovo intervento solo su decisione amministrativa, non ripresa automatica. | REQ-HUB-023 |
| BR-EXE-007 | E | Imprevisto generale: segnalazione da app con categoria/nota prevista, alert hub e contatto esterno secondo pratica aziendale. Nessuna telefonia gestita dal software. | REQ-APP-007, REQ-CHT-016 |
| BR-EXE-008 | G | Proposta operatore per indirizzo/coordinate, possibile adattamento della navigazione corrente, modifica permanente soltanto con approvazione amministrativa, storico e perimetro. | REQ-OPS-012, REQ-HUB-030 |
| BR-EXE-009 | G | Nessun modulo dedicato di anticipo; anche in caso di fine anticipata non alterare l'orario concordato senza nuova verifica. | REQ-OPS-003, REQ-HUB-028 |

### 9.1 Matrice degli imprevisti e risposta operativa

| Evento | Aggiornamento automatico | Intervento amministrativo | Divieto |
|---|---|---|---|
| Fine visita in anticipo | ETA, verifica dei vuoti e della fattibilità. | Valutare proposta pertinente. | Nessun anticipo automatico dell'accordo. |
| Ritardo assorbibile | ETA e alert se impegno previsto non rispettato. | Verificare pazienti interessati. | Nessun solver obbligatorio per ogni scostamento. |
| Ritardo significativo o rischio di vincolo | Alert, check e fino a tre alternative locali. | Selezionare, verificare e confermare. | Nessuna riassegnazione silente. |
| Assenza/fine turno anticipata | Disponibilità e impatti, scenari. | Confermare rimedio. | Non pianificare straordinario per aggirare il vincolo. |
| Guasto/ritardo mezzo | Aggiornamento stato/ETA, alert e scenari se necessari. | Gestire recupero e risorse alternative. | Nessuna doppia assegnazione o cambio equipaggio fuori sede. |
| Attrezzatura mancante | Alert da checklist. | Verificare soluzione/approvvigionamento. | Nessuna cancellazione automatica. |
| Mancato contatto | Registrazione non eseguita se applicabile, eventuale proposta di recupero. | Verificare nuova disponibilità e approvare. | Nessuna procedura obbligatoria di chiamate/attesa. |
| Visita interrotta | Tempi, causa, alert, ETA. | Eventuale nuova prenotazione manuale. | Nessuna ripresa o recupero automatici. |
| API di routing indisponibile | Retry, log e indicazione di dati insufficienti; usare soltanto dati precedenti validi e consentiti. | Gestire richieste interessate. | Nessuna conferma senza verifica, nessun tempo arbitrario. |

Riferimenti: REQ-OPS-001/005/006, REQ-STA-004/006/012/013, REQ-VEH-005/006/009, REQ-HUB-023, REQ-OPT-014/016. Le notazioni abbreviate nelle tabelle indicano i requisiti del medesimo dominio, non nuovi ID.

## 10. Modifiche amministrative e integrità del piano

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-ADM-001 | G | Modifica manuale assistita di una singola visita: anteprima, controlli correnti, impatti e proposte pertinenti fino a tre; conferma esplicita. Nessuna interfaccia di modifica massiva ordinaria; scenari automatici multi-visita ammessi nelle emergenze. | REQ-HUB-003, REQ-HUB-005, REQ-HUB-009 |
| BR-ADM-002 | G | Bozze personali recuperabili, prive di riserva definitiva delle risorse. In modifica concorrente mostrare presenza degli altri amministrativi; prima conferma valida prevale, seconda proposta obsoleta deve essere rivalidata. Nessun merge silente. | REQ-HUB-010, REQ-HUB-011, REQ-ARC-017 |
| BR-ADM-003 | G | Due campi note distinti: interne agli amministrativi autorizzati e istruzioni operative all'operatore assegnato. Nessun dato clinico; conservare storico delle modifiche. | REQ-HUB-019 |
| BR-ADM-004 | H | Durante visita in corso consentire agli amministrativi la modifica delle sole note/istruzioni e della durata residua stimata/fine prevista. Non modificare retroattivamente risorse, prestazione, indirizzo o inizio attraverso tale flusso. | REQ-HUB-020 |
| BR-ADM-005 | G | Rettifica dei tempi effettivi di una visita completata: amministrativo, motivo, controllo cronologico, anteprima e conferma; conservare i valori originari, correggere gli indicatori senza ripianificare il passato o elaborare paghe. | REQ-HUB-021 |
| BR-ADM-006 | G | Riapertura di un completamento erroneo: motivo, verifica compatibilità risorse, conferma, sync ed ETA; conservare inizio originario e fine invalidata, contare una sola visita. | REQ-HUB-022 |
| BR-ADM-007 | G | Annullamento semplice: causa, conferma, storico e rilascio risorse; aggiornare le informazioni operative se necessario, senza generare scenari di ottimizzazione dedicati alla sola cancellazione. | REQ-HUB-008, REQ-REQ-009 |
| BR-ADM-008 | G | Hub con calendario/tabella sincronizzati, ricerca e filtri nel perimetro di sede, viste personali e dashboard configurabili senza nascondere alert obbligatori. Alert contestuali e notifiche centrali, nessun centro crisi o handover dedicato. | REQ-HUB-001, REQ-HUB-002, REQ-HUB-004, REQ-HUB-014, REQ-HUB-015, REQ-HUB-018 |
| BR-ADM-009 | G | Esportazioni operative manuali personalizzabili e storico consultabile nel perimetro autorizzato; non confondere esportazioni operative con statistiche direzionali. | REQ-HUB-012, REQ-HUB-013, REQ-REP-001 |

## 11. Comunicazioni, notifiche e lavoro offline

### 11.1 Chat e annunci

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-COM-001 | H/G | Chat di sede condivisa tra amministrativi autorizzati e operatore, più chat individuali; autore identificato. In trasferimento temporaneo l'accesso è limitato alla sede operativa corrente; nessun accesso interaziendale. | REQ-CHT-001, REQ-CHT-002, REQ-CHT-014 |
| BR-COM-002 | G | Messaggi testuali, foto e documenti ammessi secondo limiti tecnici; nessuna documentazione clinica, telefonia, VoIP, registro chiamate o link formale chat-visita. | REQ-CHT-003, REQ-CHT-009, REQ-CHT-016 |
| BR-COM-003 | G | Messaggio urgente: evidenza in hub, presa in carico esplicita di un amministrativo, responsabile visibile, stato in attesa/in carico/risolto. Non genera una prenotazione o ripianificazione automatica. | REQ-CHT-004 |
| BR-COM-004 | G | Se il responsabile di un'urgenza chat non è più disponibile, riassegnare automaticamente ad altro amministrativo disponibile e autorizzato nella sede; se assente, lasciare aperto/non assegnato e segnalare. Nessuna chiusura o escalation temporizzata automatica. | REQ-CHT-005, REQ-CHT-006 |
| BR-COM-005 | G | Disponibilità amministrativo desunta da sessione/presenza, inattività e impostazione manuale; nessun calendario turni dedicato agli amministrativi. La disponibilità in chat è distinta dalla validità della sessione di autenticazione. | REQ-CHT-006, REQ-SEC-004 |
| BR-COM-006 | G | Annunci di sede in sola lettura per operatori, archiviazione manuale o scadenza opzionale, tracking apertura automatico distinto da comprensione. Nessuna conferma di lettura obbligatoria. | REQ-CHT-010, REQ-CHT-011, REQ-CHT-012 |
| BR-COM-007 | G | Messaggi inviati e allegati immutabili per utenti ordinari, eventuali correzioni in nuovi messaggi; ricerca avanzata e archivio nei limiti di accesso e conservazione, inclusi indici/OCR. | REQ-CHT-007, REQ-CHT-008, REQ-CHT-020, REQ-HIS-001, REQ-HIS-002 |
| BR-COM-008 | G | Invio affidabile con coda persistente, retry e deduplicazione; errori persistenti visibili. Cessazione rapporto comporta revoca accessi; precedenti comunicazioni restano accessibili solo agli autorizzati secondo retention. Assenza temporanea non impedisce di ricevere messaggi conservati. | REQ-CHT-017, REQ-CHT-018, REQ-CHT-019 |

### 11.2 Notifiche: regole temporali

| Condizione dell'operatore | Push | Persistenza/visibilità |
|---|---|---|
| Durante il turno | Abilitate, anche durante una visita. | Centro notifiche e chat. |
| Pausa interna al turno | Abilitate secondo decisione 3.3.15. | Nessun obbligo di interrompere riposo o prestazione. |
| Intervallo tra turni spezzati | Disabilitate. | Conservare per riepilogo al turno successivo. |
| Fuori turno, anche urgenza | Disabilitate. | Conservare per riepilogo al turno successivo. |
| Assenza temporanea senza turno attivo | Disabilitate. | Conservare i messaggi. |

Riferimenti: REQ-CHT-013, REQ-CHT-015, REQ-CHT-018, REQ-APP-008. L'operatore non deve interagire con il telefono durante la guida. Lo stato letto/non letto non equivale a risoluzione di una segnalazione (REQ-LIF-006). Un avviso operativo critico non può essere nascosto mediante personalizzazione della dashboard (REQ-HUB-001).

### 11.3 Offline e riassegnazioni critiche (CON-02, CON-06)

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-OFF-001 | G | In offline rendere disponibili le informazioni operative già sincronizzate autorizzate e registrare eventi, checklist, imprevisti e messaggi in coda persistente; cifratura e validità temporale limitata. Nessuna ripianificazione autonoma offline. | REQ-OPS-007, REQ-APP-010, REQ-ARC-009, REQ-OFF-001 |
| BR-OFF-002 | G | Aggiornamenti del piano non ricevuti: mostrare in hub la mancata consegna; in casi non critici l'amministrativo decide se contattare. Non confondere consegna con lettura. | REQ-OPS-008 |
| BR-OFF-003 | H/G | In una riassegnazione critica che coinvolge un operatore offline, verificare amministrativamente che la variazione sia stata comunicata prima di rendere eseguibile il nuovo incarico. Il semplice invio di una notifica non costituisce prova sufficiente. | REQ-COM-001, REQ-COM-002 |
| BR-OFF-004 | H/G | Almeno i cambi di assegnazione con rischio di doppia esecuzione rientrano nella criticità; quando l'avvenuta comunicazione non è accertabile, mantenere il blocco e la segnalazione. Non assegnare d'ufficio una deroga. | REQ-COM-001, REQ-COM-002 |
| BR-OFF-005 | H | Revoche e scadenze limitano l'accesso; alla riconnessione applicare le revoche, controllare autorizzazioni e integrità degli eventi. Non promettere cancellazione remota istantanea di un dispositivo disconnesso. | REQ-OFF-001, REQ-OFF-002, REQ-OFF-003, REQ-SEC-007 |
| BR-OFF-006 | G | Sincronizzare con deduplicazione e controllo conflitti/versioni; eventi incompatibili esposti all'amministrativo senza sovrascrittura silente. Preservare dati ufficiali e distinguere eventi accaduti dalle operazioni ancora da autorizzare. | REQ-OPS-007, REQ-APP-010, REQ-ARC-009 |

Procedura per riassegnazione critica: rilevare mancato aggiornamento → evidenziare rischio che il precedente incarico sia ancora operativo → amministrativo contatta l'operatore con mezzi esterni se necessario → registra la verifica di avvenuta comunicazione → rivalida assegnazione e condizioni di fattibilità → rende eseguibile la nuova assegnazione soltanto se tutte le condizioni risultano soddisfatte. In assenza di verifica, il nuovo incarico resta non eseguibile. Non si introduce telefonia, registro chiamate o obbligo di conferma di lettura generalizzato. Il dettaglio di quali destinatari, prova e registrazione siano necessari resta TBD-03; scadenza autorizzazione, ordini di sync, eventi pendenti dopo revoca e wipe restano TBD-09/10.

## 12. Posizione operativa, navigazione e protezione dei dati

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-GPS-001 | H/G | La fonte di posizione remota operativa è il GPS veicolare con hardware e connettività, subordinato agli adempimenti giuridici. Associare il mezzo alla pianificazione: posizione del mezzo non costituisce prova della posizione del singolo operatore. | REQ-OPS-009, REQ-SEC-010 |
| BR-GPS-002 | H | Nessun tracciamento continuo dello smartphone; posizione locale per navigazione/prossimità solo nei limiti autorizzati. Non usare il telefono come fallback di tracking remoto. | REQ-OPS-011, REQ-APP-004, REQ-SEC-010 |
| BR-GPS-003 | E/C | Indicare ultimo dato e orario se posizione del mezzo non aggiornata oltre soglia; segnalazione automatica e chiusura quando giunge nuova posizione. Non inventare posizione live e non bloccare per questo la registrazione offline delle visite. | REQ-OPS-010 |
| BR-GPS-004 | H/G | Nessuno storico completo dei percorsi/coordinate: sovrascrivere posizione corrente, conservare soltanto metriche logistiche lecite e necessarie; applicare minimizzazione anche nella piattaforma GPS e nei log. | REQ-SEC-010, REQ-REP-003, REQ-SEC-008 |
| BR-GPS-005 | G | In hub mappa dei mezzi/unità operative autorizzate; nell'app mappa del proprio piano, sede, visite, percorso e navigazione Google Maps, senza mostrare la posizione dei colleghi. | REQ-APP-004, REQ-HUB-001, REQ-OPT-013 |
| BR-GPS-006 | H/G | Prima di attivare il tracciamento reale, verificare liceità, necessità, proporzionalità, eventuali accordi/autorizzazioni e valutazioni previste; definire acquisizione durante pause e fuori turno, tempi di conservazione e fornitori. Non assumere conformità legale acquisita. | REQ-SEC-010, REQ-SEC-016 |

Posizione e tempi di viaggio hanno significati distinti: il GPS aggiorna la posizione del mezzo quando disponibile; Google Routes stima tempi di viaggio per i tratti necessari; Google Maps naviga, senza garantire un flusso di ETA live dall'app esterna a HomeCare. Non effettuare richieste a pagamento indiscriminate per ottenere aggiornamenti continui. La mancanza di posizione non va colmata con coordinate inventate. Dettagli tecnici/giuridici in HCM-04/05/08/10, TBD-13/19/25.

## 13. Autorizzazioni operative, storico e reporting

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-AUT-001 | H | Separazione ruolo gestore piattaforma / Direzione-Admin / amministrativo / operatore. Gestore senza accesso automatico ai dati tenant; controlli backend e perimetro di azienda/sede. | REQ-SEC-001, REQ-CFG-001, REQ-ARC-005 |
| BR-AUT-002 | G | Amministrativo gestisce autonomamente operatori e account amministrativi ordinari nel proprio ambito, incluse disponibilità, turni, qualifiche, trasferimenti, attrezzature e gestione account. Non serve conferma della Direzione per la normale operatività. | REQ-SEC-002, REQ-SEC-005, REQ-SEC-006 |
| BR-AUT-003 | H | Direzione riserva a sé gestione account direzionali, attribuzione delle eccezioni/permessi, politica di sicurezza e audit. Nessuna auto-escalation. Statistiche riservate alla Direzione/Admin, non delegabili. | REQ-SEC-001, REQ-SEC-002, REQ-SEC-009, REQ-REP-001 |
| BR-AUT-004 | G | Delega individuale delle funzioni GDPR e di configurazione nei limiti previsti, revocabile, senza nuovo ruolo e senza approvazione direzionale ripetuta per ogni azione delegata. | REQ-SEC-011, REQ-CFG-003 |
| BR-HIS-001 | H/G | Storico operativo consultabile dagli autorizzati, con modifiche attribuite; nessuna modifica diretta o ripristino versioni da utenti ordinari. Audit di sicurezza separato e riservato. | REQ-HUB-012, REQ-LIF-008, REQ-SEC-009, REQ-HIS-001 |
| BR-HIS-002 | H/G | Immutabilità operativa non equivale a conservazione indefinita: rettifiche, cancellazioni legittime, anonimizzazione e retention tramite procedura autorizzata. Proteggere dati dei terzi e rispettare legal hold. | REQ-SEC-008, REQ-SEC-011, REQ-HIS-002, REQ-HIS-003 |
| BR-REP-001 | H | Dashboard statistiche, report KPI e indicatori economici esclusivamente direzionali; non concedere via delega amministrativa. Una o più sedi della stessa azienda, mai consolidamento interaziendale. | REQ-REP-001, REQ-REP-006, REQ-REP-007 |
| BR-REP-002 | G | Misure di visite, logistica, capacità e costi/margini diretti stimati; distinguere stime ed effettivi, segnalare dati mancanti, non contare due volte operatori multiquali o temporaneamente trasferiti. | REQ-REP-002, REQ-REP-003, REQ-REP-004, REQ-REP-005, REQ-REP-006 |
| BR-REP-003 | X/G | Nessuna valutazione clinica, ranking individuale, obiettivi di performance, contabilità o paghe; elaborazioni statistiche su richiesta, report manuali, non saturare risorse destinate alla pianificazione. | REQ-REP-005, REQ-REP-007, REQ-REP-008, REQ-REP-009 |

HCM-04 definirà la matrice dettagliata delle operazioni e dei controlli di sicurezza. HCM-11 definirà formule, denominatori, fonti, attribuzione temporale e trattamento dei dati mancanti. Non introdurre formule statistiche o retention numeriche qui.

## 14. Configurazione aziendale e parametri

| ID | Tipo | Regola | Riferimenti |
|---|---|---|---|
| BR-CFG-001 | G | Il gestore abilita tenant e primo account Direzione; onboarding guidato aziendale, stato salvato e verifica prerequisiti; riuso dei normali strumenti di configurazione. | REQ-CFG-001, REQ-CFG-010 |
| BR-CFG-002 | C | Default aziendali ereditati dalle sedi con override per parametro e reset; validazione, spiegazioni, avvisi, conferma e storico. Nessun parametro per singolo operatore. | REQ-CFG-002, REQ-CFG-004 |
| BR-CFG-003 | H/G | Parametri non modificano isolamento, autorizzazioni, qualifiche, divieto di sovrapposizioni o altri vincoli duri. Modifiche valide senza simulazione preventiva obbligatoria; normali controlli dopo modifica, niente variazioni silenti delle confermate. | REQ-CFG-002, REQ-CFG-004, REQ-VIS-002 |
| BR-CFG-004 | G | Cataloghi aziendali estendibili, identificativi persistenti, modifica/disattivazione con dipendenze evidenziate; nessuna gerarchia di qualifiche, equivalenze o compatibilità veicoli avanzata non approvata. | REQ-CFG-007 |
| BR-CFG-005 | H/X | Prodotto completo comune a tutte le aziende, logo/nome personalizzabili; nessun white label o configurazione commerciale per moduli. | REQ-CFG-005, REQ-CFG-006 |
| BR-CFG-006 | G | Disattivazione azienda da gestore, funzione avanzata non frequente, motivo e conferma, accessi e processi bloccati, dati conservati; applicare limiti fisici della revoca offline. | REQ-CFG-009, REQ-OFF-002 |

### 14.1 Registro dei parametri operativi

| Parametro | Valore/vincolo consolidato | Configurabilità e destinazione |
|---|---|---|
| Priorità delle richieste | Due: ordinaria, urgente. | Regola funzionale, non numero configurabile. |
| Griglia slot di inizio | 15 minuti. | Scelta consolidata; non arrotondare durata/viaggio/effettivo. |
| Slot ordinari inizialmente esposti | Cinque migliori, se disponibili; altri su richiesta. | Comportamento consolidato. |
| Scenari per ripianificazione/alternative | Fino a tre nei flussi previsti. | Non trasformare in obbligo di produrne tre anche se ne esistono meno. |
| Orizzonte ottimizzazione generale | 7 giorni. | Non è limite di prenotazione. |
| Controllo piano D-1 | Ore 16 come riferimento consolidato; secondo controllo pre-avvio. | Orari configurabili; valore pre-avvio TBD. |
| Buffer viaggio | Proporzionale, min/max e possibilità di disabilitazione. | Azienda/sede, valori TBD-18. |
| Rientro intermedio | Soglia vuoto operativo e verifica fattibilità. | Azienda/sede, valore TBD-18. |
| Ritardi operativi e rientro mezzo | Soglie di avviso/trigger; conflitto reale comunque visibile. | Valori TBD-18, HCM-06/14. |
| Limite urgente | Massimo assoluto + criteri dinamici su visite interessate. | Valori e funzione TBD-01; non derogabile in conferma. |
| Continuità ricorrente | Tolleranza economica specifica. | Metrica e valore TBD-06/07; non assumere un'impostazione utente aggiuntiva. |
| Coefficienti economici | Distanza, viaggio, inattività, penalità attesa lunga. | TBD-07 in HCM-06; separati dalle metriche economiche storiche. |
| GPS obsoleto | Soglia temporale, ultimo dato visibile. | Valore TBD-18/19, dopo verifica giuridica. |
| Preparazione veicolo | Riutilizzo immediato salvo intervallo definito. | Intervallo configurabile, valore TBD-18. |
| Riesame pendenti | Eventi + periodico + manuale. | Frequenza TBD-18. |
| Presenza chat amministrativo | Sessione/presenza, manuale non disponibile, timeout di inattività. | Durata TBD-18; distinta dalla scadenza sessioni. |
| Scadenza offline e sessioni | Limitata per sicurezza; login persistente. | TBD-09 in HCM-04; non parametro liberamente alterabile da amministrativo. |
| Tempi massimi solver | Differenziati per tipo di problema. | TBD-26, benchmark in HCM-06/14; non adottare esempi come SLA. |

Non attribuire valore normativo ai numeri illustrativi dei documenti precedenti (buffer percentuale, minuti di rientro/ritardo, time limit e target prestazioni). Anche l'orario 8:30–18:00 dei mezzi e la pausa standard di 30 minuti delle prime ipotesi non sono qui assunti come vincoli globali: valgono calendari effettivi dei mezzi, turni e pause importate/manuali. Se un originale recuperato mostra una regola ancora vigente in contrasto, registrare il conflitto prima di modificare la baseline. Riferimento: HCM-02 § G e H.

## 15. Scenari operativi di verifica

Gli scenari seguenti sono controlli progettati, non test eseguiti. Gli orari e i valori eventualmente riportati sono dati sintetici per illustrare il comportamento, non valori di configurazione produttiva.

| ID | Condizione / evento | Esito atteso | Regole principali |
|---|---|---|---|
| SC-03-01 | Richiesta ordinaria in un vuoto che non consente il viaggio verso la visita successiva. | Slot escluso anche se la sola durata della visita rientra nel vuoto. | BR-TIM-005, BR-PLN-001 |
| SC-03-02 | Visita finisce entro turno ma il rientro lo oltrepassa. | Nuova assegnazione non ammissibile. | BR-RES-003, BR-TIM-007 |
| SC-03-03 | Operatore qualificato in altra sede, non trasferito. | Non utilizzabile; nessun automatismo multisede. | BR-ORG-002, BR-ORG-003 |
| SC-03-04 | Due professionisti devono eseguire contemporaneamente una prestazione. | Verifica congiunta di risorse, viaggi e sincronizzazione; nessuna doppia occupazione. | BR-VEH-003, BR-TIM-004 |
| SC-03-05 | Urgenza con alternativa ammissibile sul territorio e mezzo in sede a costo inferiore. | Applicare prima il livello territoriale; costi confrontati nel livello pertinente. | BR-URG-001, BR-OPT-001 |
| SC-03-06 | Inserimento urgente entro soglia su prima visita successiva ma oltre soglia su una visita più lontana. | Scenario escluso; cercare alternativa, nessuna deroga manuale al massimo. | BR-URG-002, BR-URG-004 |
| SC-03-07 | Scenario urgente entro soglie, pazienti non ancora verificati. | Non rendere operativo il cambiamento; conferma dopo verifica/approvazione. | BR-URG-003, BR-TIM-001 |
| SC-03-08 | Programma ricorrente oltre sette giorni con turni già disponibili. | Ricerca possibile oltre sette giorni, conferme parziali se necessario. | BR-REC-001, BR-REC-005 |
| SC-03-09 | Due alternative ricorrenti a parità di copertura, quella più continua entro tolleranza. | Valutare il beneficio di continuità secondo regola specifica; nessuna violazione dei vincoli. | BR-REC-002, BR-OPT-003 |
| SC-03-10 | Ultimo Excel riduce il turno e rende incompatibile una confermata. | Nuovo turno valido; visita ancora confermata ma non fattibile, alert e scenario. | BR-IMP-002, BR-IMP-003 |
| SC-03-11 | Amministrativi concorrenti confermano lo stesso mezzo. | Prima conferma valida prevale, seconda non può produrre doppio impiego. | BR-ADM-002, BR-TIM-007 |
| SC-03-12 | Operatore offline con vecchia visita, riassegnazione a nuovo operatore. | Nuovo incarico non eseguibile prima della verifica della comunicazione critica e rivalidazione. | BR-OFF-003, BR-OFF-004 |
| SC-03-13 | Fine anticipata di una visita rispetto al piano. | Aggiornamento ETA; nessun anticipo automatico della visita successiva. | BR-EXE-003, BR-EXE-009 |
| SC-03-14 | Visita iniziata, interrotta offline, causa obbligatoria registrata. | Sync di tempi e causa, alert, stato interrotta; nessun recupero automatico. | BR-EXE-006, BR-OFF-001 |
| SC-03-15 | Visita non eseguita per mancato contatto. | Motivo e proposta di recupero se fattibile, senza minima attesa obbligatoria. | BR-EXE-004, BR-EXE-005 |
| SC-03-16 | Visita annullata dall'amministrativo. | Motivo, conferma, rilascio risorse e storico; niente nuova ottimizzazione dedicata. | BR-ADM-007 |
| SC-03-17 | Completamento erroneo, riapertura con risorse compatibili e nuovo completamento. | Inizio invariato, precedente fine storicizzata, conteggio unico. | BR-ADM-006 |
| SC-03-18 | GPS mezzo diventa obsoleto. | Ultima posizione e timestamp indicati, alert; non inventare posizione, non attivare tracking del telefono. | BR-GPS-002, BR-GPS-003 |
| SC-03-19 | Google Routes non disponibile, tempi precedenti non validi o non utilizzabili. | Bloccare conferma interessata, salvaguardare confermate e altri moduli. | BR-TIM-008 |
| SC-03-20 | Messaggio urgente durante intervallo tra turni spezzati. | Niente push all'operatore, messaggio conservato e riepilogo al turno. | REQ-CHT-013, REQ-CHT-015 |
| SC-03-21 | Responsabile chat urgente diventa non disponibile e nessun collega è disponibile. | Urgenza aperta e non assegnata; avviso, nessuna chiusura. | BR-COM-004 |
| SC-03-22 | Revoca durante offline, poi riconnessione. | Applicazione revoca; nessuna autorizzazione sulla base del vecchio titolo. | BR-OFF-005 |
| SC-03-23 | Richiesta di cancellazione legittima su storico immutabile. | Procedura autorizzata secondo normativa/retention; utente ordinario non può alterare direttamente lo storico. | BR-HIS-001, BR-HIS-002 |
| SC-03-24 | Amministrativo con delega GDPR tenta statistiche direzionali. | Accesso negato; delega GDPR non implica statistiche. | BR-AUT-003, BR-AUT-004 |
| SC-03-25 | Cambio parametro sede che rende una visita confermata incompatibile. | Salvataggio valido con storico, normale controllo successivo, alert; conferma preservata. | BR-CFG-003, BR-ORG-006 |
| SC-03-26 | Visita confermata online molti giorni prima della data. | Disponibile immediatamente nell'app, non attende D-1. | BR-LIF-003, BR-LIF-004 |
| SC-03-27 | Checklist aggiornata con extra per nuova visita. | Nuovi elementi pertinenti, senza perdere le spunte già pertinenti. | BR-EQP-002 |
| SC-03-28 | Timeout del solver senza soluzione. | Esito distinto da prova di infattibilità; nessuna conferma di soluzione non validata. | BR-URG-005, BR-OPT-004 |

## 16. Riconciliazioni e precedenze consolidate

| Decisione | Applicazione operativa | Regole correlate |
|---|---|---|
| CON-01 | Orari distinti, ritardo urgente previsto entro soglia e previa verifica/approvazione; non riscrivere l'accordo automaticamente. | BR-TIM-001/002, BR-URG-002/003/004 |
| CON-02 | Verifica dell'avvenuta comunicazione prima dell'eseguibilità di riassegnazioni critiche offline. | BR-OFF-002/003/004 |
| CON-03 | Variazioni reali aggiornano fattibilità ma non eliminano conferme; no nuove assegnazioni incompatibili. | BR-ORG-006, BR-IMP-003, BR-LIF-001/002 |
| CON-04 | Continuità ricorrente entro tolleranza economica e subordinata a fattibilità/copertura. | BR-REC-002, BR-OPT-003 |
| CON-05 | Ricerca urgente progressiva con priorità territoriale, confronto economico entro livello. | BR-URG-001, § 7.2 |
| CON-06 | Autorizzazione offline temporanea, revoche alla riconnessione e limiti fisici della cancellazione remota. | BR-OFF-001/005/006 |
| CON-07 | Immutabilità operativa non ostacola obblighi legittimi di conservazione/cancellazione. | BR-HIS-001/002 |

### 16.1 Interpretazioni da escludere

| Tema | Non implementare | Regola vigente |
|---|---|---|
| Priorità | Tre livelli più urgente. | Due livelli. |
| Attrezzature | Inventario o checklist unica per singola visita. | Checklist giornaliera standard + extra dinamici. |
| Cancellazione | Ricalcolo ottimizzante obbligatorio per sola cancellazione. | Annullamento semplice. |
| Continuità | Continuità come priorità assoluta generale. | Criterio dopo costo, tolleranza specifica nelle ricorrenze. |
| Territorio | Preferenze geografiche per operatore o esclusione della sede. | Strategia progressiva specifica urgenze. |
| GPS | Tracking continuo telefono o fallback di tracking remoto. | GPS veicolo; uso locale telefono solo autorizzato. |
| Telefonia | Telefonia/VoIP e registrazione chiamate nel gestionale. | Contatti esterni al prodotto. |
| Pubblicazione | Attendere D-1 ore 16 o rilascio manuale. | Pubblicazione immediata e check D-1 distinti. |
| Orizzonte | Impossibilità di prenotare oltre sette giorni. | Sette giorni per ottimizzazione generale. |
| Configurazione | Simulazione preventiva obbligatoria a ogni cambio. | Validazione/avvisi e controllo operativo successivo. |

## 17. Aspetti aperti e condizioni di chiusura

| Rinvio HCM-02 | Dettaglio necessario | Documento responsabile |
|---|---|---|
| TBD-01, 07, 18, 26 | Soglie urgenze, costo, tolleranza, buffer, rientri, attese, limiti di calcolo e benchmark. | HCM-06, HCM-14 |
| TBD-02, 03 | Passaggi registrabili di verifica paziente e prova comunicazione critica; individuazione casistiche limite senza introdurre nuove responsabilità. | HCM-08, HCM-09 |
| TBD-04, 05 | Matrice completa stati/transizioni, cause di conflitto, eseguibilità, eventi e controlli concorrenti. | HCM-07, HCM-08, HCM-09 |
| TBD-06, 24 | Continuità multioperatore, indicatori, attribuzione tempi e costi, denominatori. | HCM-06, HCM-11 |
| TBD-08, 14 | Regole puntuali di avanzamento urgente, riorganizzazione, sincronizzazione equipaggi e occupazioni. | HCM-06, HCM-07 |
| TBD-09, 10, 11, 12, 22 | Permessi, scadenze, revoche, sync, wipe, storico, delega, rettifiche e incidenti. | HCM-04, HCM-07, HCM-08, HCM-14 |
| TBD-13, 19, 25 | GPS e trattamento dati, eventuali autorizzazioni, retention, servizi/fornitori, termini e costi. | HCM-04, HCM-05, HCM-08, HCM-10 |
| TBD-20, 21, 23 | Formati/mapping Excel, cataloghi iniziali, prerequisiti onboarding, dettagli app e allegati. | HCM-07, HCM-08, HCM-09 |
| TBD-16 | Verifica trascrizioni originali, prototipi e numerazione storica. | HCM-12, HCM-13 |
| TBD-17, 27 | Progettazione tecnica, infrastruttura, sviluppo, test e harness. | HCM-05–16 |

Le regole documentate non richiedono nuove decisioni dell'utente per la sola formalizzazione. Se la chiusura di un TBD comporta un cambiamento sostanziale delle modalità operative, dei costi, delle responsabilità o del perimetro, fermarsi e sottoporlo all'utente. Non adottare una soglia numerica di produzione senza la verifica prevista. La verifica giuridica è un presupposto reale per attivare i trattamenti pertinenti e non viene assorbita da questa delega.

## 18. Validazione documentale, limiti e revisioni

Controlli documentali: identificativi BR distinti; riferimenti REQ verificabili nel file HCM-02; sette riconciliazioni presenti; rinvii TBD mantenuti; separazione tra vincolo duro, preferenza, parametro, eccezione e governance; nessuna funzione tecnica o giuridica dichiarata già validata. Gli scenari costituiscono una base per HCM-13/14, non dimostrano conformità dell'implementazione.

Limiti: le fonti effettivamente aperte sono documenti consolidati, non tutti i messaggi originali. La nomenclatura delle regole BR, le categorie, l'ordine espositivo delle procedure e gli scenari sono scelte redazionali dell'assistente. Il quarto livello di fallback urgente è esplicitato come supervisione dell'impossibilità (non un nuovo automatismo). Non sono stati stabiliti valori definitivi delle soglie, enumerazioni DB, ulteriori obblighi di comunicazione generalizzati, fornitori, nuove autorizzazioni, SLA o procedure legali aziendali. Non sono stati eseguiti benchmark o test del software. In caso di discordanza con decisioni originali successivamente recuperate, registrare la divergenza in HCM-12 prima di modificare requisiti consolidati.

| Versione | Data | Modifica |
|---|---|---|
| 1.0.0-draft | 2026-11-29 | Prima formalizzazione delle regole operative, delle precedenze e dei vincoli aziendali sulla base di HCM-01/HCM-02 draft.2. |

**Fine del documento HCM-03.**
