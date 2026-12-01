# HCM-01 --- Visione, obiettivi e perimetro

**Progetto:** HomeCare Management 2.0\
**Versione:** 1.0.0-draft\
**Data:** 29 novembre 2026\
**Stato:** baseline documentale preliminare

## 1. Finalità del documento

Definire la missione, il perimetro funzionale e i principi inderogabili del prodotto. Le specifiche di dettaglio saranno contenute nei documenti HCM-02--HCM-16. Questo documento non autorizza modifiche ai requisiti consolidati.

## 2. Visione del prodotto

HomeCare Management 2.0 è un sistema gestionale esclusivamente operativo e logistico per l'organizzazione dell'assistenza domiciliare. Supporta la trasformazione delle richieste di prestazioni in piani operativi fattibili, l'assegnazione delle risorse, l'esecuzione delle visite e la supervisione amministrativa. Il sistema propone decisioni; la responsabilità delle modifiche sostanziali della pianificazione rimane all'amministrazione.

## 3. Obiettivi

-   Aumentare la capacità di soddisfare le richieste ordinarie e urgenti.
-   Ridurre percorrenze, tempi di viaggio e inattività evitabile.
-   Garantire la compatibilità delle assegnazioni con qualifiche, turni, veicoli e attrezzature.
-   Favorire la continuità operatore-paziente, in particolare nelle ricorrenze.
-   Rendere visibili gli imprevisti e proporre alternative fattibili.
-   Assicurare tracciabilità, protezione dei dati e isolamento aziendale.
-   Fornire alla direzione indicatori operativi, logistici ed economici.
-   Contenere la complessità infrastrutturale e i costi senza rinunciare alla completezza funzionale.

## 4. Attori e organizzazione

  -------------------------------------------------------------------------------------------------------------------------------------------------------------
  Attore                              Responsabilità
  ----------------------------------- -------------------------------------------------------------------------------------------------------------------------
  Gestore della piattaforma           Attivazione e amministrazione tecnica delle aziende, senza accesso automatico ai loro dati operativi.

  Direzione/Admin                     Governo aziendale, autorizzazioni, sicurezza, statistiche e configurazione.

  Amministrativo                      Richieste, prenotazioni, risorse, supervisione, comunicazioni e conferma delle proposte nel proprio ambito autorizzato.

  Operatore                           Consultazione del piano, navigazione, checklist, registrazione degli eventi operativi e comunicazioni.

  Paziente                            Destinatario delle prestazioni; nessun portale paziente previsto nella prima release.
  -------------------------------------------------------------------------------------------------------------------------------------------------------------

Ogni azienda costituisce un tenant isolato. Le sedi dispongono di risorse e piani distinti. Sono ammesse assegnazioni temporanee esclusive degli operatori tra sedi della stessa azienda, non tra aziende diverse. L'hub opera su una sede alla volta; le notifiche autorizzate e le statistiche direzionali possono comprendere più sedi della stessa azienda.

## 5. Perimetro incluso

  -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------
  Area                                Capacità previste
  ----------------------------------- -------------------------------------------------------------------------------------------------------------------------------------------------------
  Richieste                           Anagrafica minima, catalogo aziendale, prestazioni singole e ricorrenti, priorità ordinaria e urgente, richieste multiprestazione, conferma parziale.

  Risorse                             Qualifiche multiple, turni Excel, pause, disponibilità, trasferimenti temporanei, veicoli, equipaggi dinamici, checklist attrezzature.

  Pianificazione                      Slot disponibili, assegnazioni, percorsi, proposte alternative, gestione delle urgenze, assenze, guasti e ritardi.

  Esecuzione                          Agenda Android, navigazione Google Maps, eventi di arrivo/inizio/fine, visite interrotte o non eseguite, funzionamento offline.

  Hub                                 Calendario, tabelle, mappa, notifiche, modifiche assistite, storico, ricerca ed esportazioni operative.

  Comunicazioni                       Chat individuali e di sede, allegati, annunci, presa in carico dei messaggi urgenti.

  Reporting                           KPI direzionali, confronti tra sedi, costi e margini diretti stimati, report su richiesta.

  Sicurezza                           Controllo degli accessi, isolamento tenant, audit, protezione dei dati, backup, gestione delle sessioni e strumenti GDPR.

  Configurazione                      Onboarding, cataloghi, parametri aziendali e di sede, importazioni configurabili.
  -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------

## 6. Perimetro escluso e integrazioni future

La cartella clinica, il PAI, le diagnosi, le prescrizioni, la terapia e la documentazione clinica rimangono nel software clinico separato. Non sono previste contabilità, fatturazione, elaborazione paghe, gestione inventariale, valutazione clinica o classifiche individuali del personale. Non è prevista gestione integrata delle telefonate, né tracciamento continuo dello smartphone.

Le integrazioni API con il software clinico e con sistemi esterni di turnazione sono rinviate a una fase successiva. Nella prima release l'inserimento delle richieste è amministrativo e l'importazione dei turni avviene tramite Excel. L'architettura dovrà consentire future integrazioni senza anticiparne l'implementazione.

## 7. Principi operativi inderogabili

1.  Nessuna nuova pianificazione può violare i vincoli inderogabili di risorse, qualifiche, turni, pause e rientro in sede. Gli imprevisti possono rendere non fattibile un piano già confermato: il sistema segnala il conflitto senza cancellarlo automaticamente.
2.  Nessuna modifica sostanziale delle visite confermate avviene senza approvazione amministrativa. L'orario concordato, l'ETA e l'orario effettivo sono distinti; eventuali ritardi previsti per urgenze richiedono valutazione e verifica amministrativa con i pazienti interessati.
3.  Le visite confermate sono pubblicate immediatamente nell'app, con sincronizzazione alla connessione. I controlli programmati del piano non costituiscono un vincolo di pubblicazione.
4.  L'orizzonte di sette giorni riguarda l'ottimizzazione operativa generale, non il limite delle prenotazioni. Le ricorrenze sono pianificabili in funzione delle disponibilità note.
5.  Le riassegnazioni critiche con operatori offline richiedono verifica dell'avvenuta comunicazione prima dell'eseguibilità della nuova assegnazione.
6.  Le statistiche sono riservate alla Direzione/Admin e non delegabili. Le autorizzazioni operative e gli strumenti GDPR seguono le regole specifiche approvate.
7.  La posizione operativa deriva dal GPS veicolare; il GPS locale dello smartphone è limitato alle funzioni autorizzate di navigazione e prossimità. L'attivazione del monitoraggio è subordinata alle verifiche giuridiche e privacy applicabili.
8.  Nessuno storico completo degli spostamenti è previsto. Conservazione, anonimizzazione e cancellazione dei dati seguono finalità e obblighi applicabili.

## 8. Principi tecnologici e di rilascio

Architettura a monolite modulare con worker separati; backend Python/FastAPI, PostgreSQL con isolamento tenant, hub React/TypeScript e applicazione Android React Native/Expo. OR-Tools e algoritmi Python costituiscono la base del motore di ottimizzazione, senza licenze solver commerciali a pagamento. Le tecnologie e le integrazioni di dettaglio saranno formalizzate in HCM-05 e HCM-08.

La prima release operativa deve comprendere tutte le funzionalità approvate, non un MVP funzionalmente incompleto. L'investimento nell'infrastruttura cloud definitiva può essere differito; sicurezza, architettura e capacità di elaborazione non sono rinviate. Il dimensionamento dipenderà dai benchmark.

## 9. Criteri generali di successo

-   Assenza di doppie assegnazioni e violazioni dei vincoli nelle nuove conferme.
-   Isolamento verificato tra aziende e rispetto delle autorizzazioni.
-   Proposte operative verificabili e approvate dall'amministrazione.
-   Sincronizzazione affidabile e gestione esplicita dei conflitti offline.
-   Tracciabilità tra requisiti, implementazione e test.
-   Prestazioni e sicurezza validate prima della produzione.

I valori numerici degli obiettivi prestazionali non sono definitivi e saranno validati nella progettazione tecnica e nei test.

## 10. Dipendenze e aspetti aperti

  --------------------------------------------------------------------------------------------
  Aspetto                                        Stato
  ---------------------------------------------- ---------------------------------------------
  Formulazione matematica e coefficienti         TBD --- HCM-06

  Modello dati e API                             TBD --- HCM-07/HCM-08

  Cloud, dimensionamento e costi                 TBD --- HCM-10

  KPI e attribuzione dei costi                   TBD --- HCM-11

  Liceità GPS, conservazione e protezione dati   Verifiche necessarie prima dell'attivazione

  Agent Harness Claude Code                      Da configurare prima dello sviluppo, HCM-16
  --------------------------------------------------------------------------------------------

## 11. Provenienza e governance

Fonti: decisioni progettuali della conversazione HomeCare Management 2.0, sezioni 1--8, e riconciliazioni CON-01--CON-07 delegate all'assistente. Il presente documento è ricostruito dal riepilogo disponibile e dai passaggi visibili della conversazione; la trascrizione integrale originale non è stata verificata. Non costituisce certificazione di completezza né validazione giuridica o sperimentale.

I requisiti di dettaglio prevalgono sulle formulazioni sintetiche di questo documento. Eventuali divergenze devono essere registrate e risolte nel registro HCM-12; gli agenti di sviluppo non possono modificare autonomamente requisiti approvati. La numerazione e il formato documentale sono convenzioni organizzative introdotte durante il consolidamento.

## 12. Registro revisioni

  ------------------------------------------------------------------------------------------------------------------
  Versione                Data                    Modifica
  ----------------------- ----------------------- ------------------------------------------------------------------
  1.0.0-draft             29/11/2026              Prima formalizzazione della visione e del perimetro consolidato.

  ------------------------------------------------------------------------------------------------------------------
