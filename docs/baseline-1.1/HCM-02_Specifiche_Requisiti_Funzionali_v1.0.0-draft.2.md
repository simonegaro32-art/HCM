# HCM-02 — Specifiche dei requisiti funzionali

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft.2  
**Data:** 29 novembre 2026  
**Stato:** bozza consolidata a copertura integrale delle 192 voci del riepilogo disponibile; non baseline certificata sullo storico originale  
**Documento precedente:** HCM-01 — Visione, obiettivi e perimetro, versione 1.0.0-draft  
**Sostituisce:** HCM-02, versione 1.0.0-draft (bozza parziale).

## A. Scopo, fonti e autorità documentale

HCM-02 specifica il comportamento atteso del prodotto, i vincoli funzionali e le condizioni osservabili per verificarli. È la base per HCM-03–HCM-16, per la progettazione tecnica e per la tracciabilità delle attività di sviluppo. Non autorizza ancora l'avvio del codice né attesta la conformità giuridica o prestazionale del sistema.

Fonti utilizzate:

- **SRC-A:** riepilogo dettagliato disponibile nella conversazione HomeCare delle otto macrosezioni (decisioni numerate 1.2.1–8.1.20), inclusi aggiornamenti e scelte sostituite. È una ricostruzione delle decisioni, non la trascrizione integrale. I numeri di origine sono quelli del riepilogo e devono essere riconciliati con l'originale se recuperato.
- **SRC-B:** audit di congruità CON-01–07 e successiva delega dell'utente all'assistente per le riconciliazioni non sostanziali, con esiti consolidati nella conversazione corrente.
- **SRC-C:** HCM-01 v1.0.0-draft, file effettivamente aperto e confrontato nel presente consolidamento (visione, perimetro, principi, tecnologia e governance).
- **SRC-D:** HCM-02 v1.0.0-draft, file precedente effettivamente aperto, utile per mantenere gli ID esistenti, i criteri e i TBD. Tale file dichiarava copertura parziale, non era fonte sufficiente delle decisioni originarie.

La fonte prevalente per le scelte funzionali è SRC-A integrata da SRC-B: le riconciliazioni delegate precisano le interazioni, senza modifiche sostanziali non autorizzate. SRC-C è un riepilogo di livello superiore coerente con le regole dettagliate qui riportate. SRC-D viene sostituita da questa versione, ma gli ID già assegnati sono preservati. La numerazione e la redazione dei test sono convenzioni documentali, non nuove decisioni di prodotto. I criteri sono scenari di accettazione progettati, non test già eseguiti.

**Limiti:** non è stata verificata la trascrizione integrale delle decisioni originarie, né i prototipi visivi originali; nessun benchmark, controllo di licenze/versioni o verifica legale esterna è stato effettuato. Un vecchio documento sulle urgenze riportava la numerazione 2.1.15, mentre il riepilogo vigente usa tale riferimento per l'ultimo Excel: si mantiene la numerazione del riepilogo senza cancellare questa incertezza. Non si presume che la copertura del riepilogo garantisca assenza di omissioni nell'intera conversazione.

## B. Perimetro e principi trasversali

Il gestionale è esclusivamente operativo e logistico: richieste, prenotazioni, assegnazioni, turni, risorse, percorsi, esecuzione, comunicazioni e supervisione. PAI, cartella clinica, diagnosi, terapia e prescrizioni restano in software separato. Prima release con inserimento amministrativo e import Excel; integrazioni cliniche e turnazione API future. Nessun portale paziente, inventario, contabilità, fatturazione, elaborazione paghe, valutazione clinica o ranking individuale, telefonia integrata o GPS continuo dello smartphone. Prima release operativa completa; investimento in cloud definitivo rinviabile, non funzionalità, sicurezza o architettura.

| Attore | Ambito |
|---|---|
| Gestore piattaforma | Attiva/disattiva tenant e inizializza il primo account Direzione; non ha accesso automatico ai dati operativi delle aziende. |
| Direzione/Admin | Governo aziendale, statistiche non delegabili, sicurezza/audit, autorizzazioni e configurazione. Il termine Admin in questo documento indica il ruolo direzionale, non l'amministrativo ordinario. |
| Amministrativo | Gestione operativa e account ordinari entro l'ambito autorizzato; conferma proposte, verifica pazienti, gestione operatori. Delega GDPR e configurazione solo nei limiti stabiliti. |
| Operatore | Consulta piano e istruzioni, naviga, compila checklist, registra eventi e comunica; non crea richieste formali né conferma assegnazioni. |
| Paziente | Destinatario della prestazione, contatto e disponibilità verificati dall'amministrativo; nessun account/portale v1. |

Regole comuni a tutte le sezioni: isolamento per tenant e sede; nessuna assegnazione interaziendale; risorse di sede non intercambiabili automaticamente; amministrativo può correggere proposte e approvare ma non derogare ai vincoli duri; un'assenza/guasto/importazione reale può rendere non fattibile una visita già confermata senza annullarla; nessuna modifica silente dell'accordo o delle assegnazioni confermate; ETA e stime possono aggiornarsi automaticamente. La pubblicazione delle confermate è immediata online e alla sync offline, con blocco specifico di eseguibilità per riassegnazioni critiche non comunicate. Distinguere pubblicazione, notifica push, conferma, fattibilità, eseguibilità ed esecuzione reale.

## C. Convenzioni e copertura

Ogni voce possiede ID univoco `REQ-<DOMINIO>-<NNN>`, riferimento alla decisione numerata di SRC-A, comportamento e criterio verificabile. L'ID resta stabile anche se il titolo o testo viene revisionato. Per le voci di esclusione il comportamento atteso è l'assenza della funzione esclusa. Le voci assorbite/superate conservano un ID di tracciabilità, senza implementazione indipendente. I 21 ID di riconciliazione già presenti in SRC-D sono mantenuti come requisiti trasversali nella sezione D; REQ-VEH-001 rimane il requisito primario 3.1.2. Non duplicare funzionalità per gli ID trasversali: sono vincoli applicabili a requisiti primari collegati.

Stati: **Consolidato da riepilogo** = decisione riportata nel riepilogo disponibile e coerente con le riconciliazioni; **Consolidato / dettagli TBD** = comportamento stabilito ma specifica tecnica o parametri ancora da definire; **Assorbito** = applicare i riferimenti indicati; **Superato** = non implementare la scelta precedente. I vincoli architetturali hanno la stessa provenienza ma sono riportati separatamente, non spacciati per requisiti puramente funzionali. I TBD numerici non vanno assunti come default di produzione; un test parametrico può usare dati sintetici dichiarati come tali. Criteri indicati con CA-<dominio>-<numero>-01: scenario composto verificabile, da scomporre in test atomici durante HCM-14.

| Macrosezione | Voci di origine |
|---|---:|
| 1 — Richieste e ciclo di vita | 17 |
| 2 — Operatori e turnazione | 16 |
| 3 — Gestione operativa e interfacce | 88 |
| 4 — Ottimizzazione matematica | 16 |
| 5 — Reporting | 9 |
| 6 — Sicurezza | 16 |
| 7 — Configurazione | 10 |
| 8 — Vincoli architetturali | 20 |
| **Totale** | **192** |

Le 192 voci comprendono 172 voci delle sezioni 1–7 e 20 della sezione 8. Fra le 172, 3.2.4 è assorbita e 4.1.2 superata: la cifra non equivale al numero di funzionalità implementabili indipendentemente. In aggiunta, 21 ID trasversali preesistenti (CON-01–07) sono mantenuti per tracciabilità. La copertura è 192/192 sul riepilogo disponibile, non sullo storico integrale. La sezione E contiene l'indice esplicito decisione→ID.

### C.1 Glossario operativo

| Termine | Definizione |
|---|---|
| Richiesta | Domanda amministrativa, singola o multiprestazione, che può generare più visite. |
| Visita | Singola occorrenza operativa di una prestazione, con risorse e riferimenti temporali propri. |
| Finestra | Intervallo utile alla ricerca degli slot, prima della conferma puntuale. |
| Orario concordato / ETA / effettivo | Impegno verso il paziente, previsione operativa, evento reale: non intercambiabili. |
| Fattibilità corrente | Compatibilità di una visita con vincoli e condizioni operative correnti; non coincide con stato di conferma. |
| Eseguibilità | Possibilità di rendere operativo un piano confermato, incluse condizioni di comunicazione critica e autorizzazione. |
| Turno / pausa / intervallo fuori turno | Intervallo di lavoro disponibile; pausa interna esclusa dalla pianificazione e gestita per push secondo 3.3.15; intervallo fra turni spezzati fuori turno. |
| Territorio | Operatore/mezzo già impegnato fuori sede secondo posizione operativa autorizzata e piano; non una preferenza territoriale personale. |
| Continuità | Preferenza di mantenere lo stesso operatore per il paziente, con regola economica specifica per ricorrenze. |
| Proposta | Alternativa non confermata, senza riserva definitiva delle risorse, rivalidata prima della conferma. |

## Specifiche numerate — decisioni 1–8

## 1.2 — Dati e acquisizione delle richieste

### REQ-REQ-001 — Anagrafica minima del paziente

- **Origine:** SRC-A, decisione 1.2.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Registrare nome, cognome, telefono e domicilio necessario alla visita; nessuna cartella clinica, diagnosi, PAI o terapia. I dati sono accessibili nel solo ambito autorizzato.
- **Accettazione (CA-REQ-001-01):** Creare un paziente con i dati operativi; verificare che la richiesta non necessiti di dati clinici e che un utente di altra azienda non acceda all'anagrafica.

### REQ-REQ-002 — Catalogo aziendale delle prestazioni

- **Origine:** SRC-A, decisione 1.2.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire la definizione e modifica per azienda di nome, durata standard, qualifiche e numerosità necessarie, attrezzature ed eventuali extra. L'amministrativo può modificare risorse, durata e aggiungere operatori o attrezzature eccezionali per la singola visita senza alterare il catalogo; verifica eventuale approvvigionamento esternamente. Nessun inventario.
- **Accettazione (CA-REQ-002-01):** Creare una prestazione con due qualifiche e attrezzatura; aggiungere un ulteriore operatore e un extra a una visita; verificare che il catalogo e le altre visite restino invariati e che la fattibilità sia rivalutata.

### REQ-REQ-003 — Prestazioni singole e ricorrenti

- **Origine:** SRC-A, decisione 1.2.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Acquisire richieste singole o ricorrenti; generare proposte automatiche modificabili e sottoposte a conferma amministrativa. La conferma è distinta dalla proposta.
- **Accettazione (CA-REQ-003-01):** Inserire una richiesta singola e una ricorrente; verificare che nessuna occorrenza sia confermata senza azione autorizzata.

### REQ-REQ-004 — Priorità operativa

- **Origine:** SRC-A, decisione 1.2.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Usare due priorità, ordinaria e urgente; il motore tratta le urgenze secondo 4.1.5–6, senza spostare automaticamente appuntamenti confermati. Superata l'ipotesi di tre livelli più urgente.
- **Accettazione (CA-REQ-004-01):** Verificare che siano selezionabili le due priorità; generare un'urgenza conflittuale e verificare che il piano confermato non cambi senza approvazione.

### REQ-REQ-005 — Checklist attrezzature

- **Origine:** SRC-A, decisione 1.2.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire all'amministrativo di definire checklist, indirizzate al personale della sede o a singoli operatori, e di ricevere esiti disponibile/non disponibile. La checklist giornaliera combina standard persistente ed extra dinamici (3.5.5); nessun magazzino.
- **Accettazione (CA-REQ-005-01):** Assegnare una checklist a una sede e un extra a un operatore; verificare destinatari corretti, spunta in app e segnalazione della mancanza.

### REQ-REQ-006 — Scelta della sede

- **Origine:** SRC-A, decisione 1.2.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Richiedere la selezione manuale della sede per ogni richiesta; non usare automaticamente risorse di altre sedi o aziende.
- **Accettazione (CA-REQ-006-01):** Tentare inserimento senza sede: impedito; selezionare una sede e verificare che le proposte usino esclusivamente risorse disponibili per quella sede.

### REQ-REQ-007 — Domicilio e accesso

- **Origine:** SRC-A, decisione 1.2.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Memorizzare indirizzo geocodificato, telefono, eventuale referente, piano/ascensore, parcheggio, citofono e note di accesso; limitare tali informazioni alle esigenze operative e all'ambito autorizzato.
- **Accettazione (CA-REQ-007-01):** Registrare un domicilio con coordinate e istruzioni; verificare che l'operatore assegnato possa consultarle e che altro tenant non possa farlo.

### REQ-REQ-008 — Richiesta multiprestazione

- **Origine:** SRC-A, decisione 1.2.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Una richiesta può comprendere più prestazioni, ognuna con frequenza, finestra, durata, qualifiche e attrezzature proprie. Ammettere prestazioni multidisciplinari quando necessarie, senza imporle alle ordinarie.
- **Accettazione (CA-REQ-008-01):** Creare una richiesta con due prestazioni di diversa frequenza; verificare pianificazione e criteri di fattibilità indipendenti, mantenendo il riferimento alla richiesta unica.

### REQ-REQ-009 — Modifiche alle visite confermate

- **Origine:** SRC-A, decisione 1.2.9.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Per modifiche sostanziali generare verifica e proposta locale con approvazione e storico. La cancellazione semplice libera risorse senza generare proposte di ottimizzazione (3.4.8); ETA e controlli correnti possono aggiornarsi.
- **Accettazione (CA-REQ-009-01):** Cambiare durata di una visita confermata e verificare impatti prima del commit; cancellarne una con motivo e verificare liberazione delle risorse senza ripianificazione automatica.

## 1.3 — Ciclo di vita e governance

### REQ-LIF-001 — Ciclo di vita delle richieste

- **Origine:** SRC-A, decisione 1.3.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Rappresentare bozza, da pianificare, in elaborazione, proposta disponibile, non pianificabile, confermata, parzialmente pianificata, in corso, completata, annullata secondo l'entità pertinente. Distinguere ciclo della richiesta da stato della visita (incluse interrotta e non eseguita); matrice esatta delle transizioni in HCM-07/HCM-09.
- **Accettazione (CA-LIF-001-01):** Salvare bozza, elaborare, confermare una parte e completare una visita; verificare che richiesta e occorrenza mantengano informazioni coerenti, senza confondere proposta e conferma.

### REQ-LIF-002 — Conferma parziale

- **Origine:** SRC-A, decisione 1.3.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire di confermare soltanto le occorrenze fattibili e lasciare le altre pendenti; proteggere le confermate nei tentativi successivi.
- **Accettazione (CA-LIF-002-01):** Richiesta con tre occorrenze di cui due fattibili: confermare due e mantenere una pendente; il retry non modifica le due confermate.

### REQ-LIF-003 — Alternative per richieste non pianificabili

- **Origine:** SRC-A, decisione 1.3.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Presentare fino a tre proposte confrontabili, ove esistenti, con motivazione degli impedimenti e degli effetti; non inventare soluzioni non fattibili.
- **Accettazione (CA-LIF-003-01):** Con risorse insufficienti ottenere motivazione; con due alternative fattibili mostrarne due, entrambe verificate, senza forzare una terza.

### REQ-LIF-004 — Riesame delle richieste pendenti

- **Origine:** SRC-A, decisione 1.3.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Riesaminare le richieste non pianificate tramite eventi, controllo periodico configurabile e azione manuale; trattare prima le urgenze, deduplicare elaborazioni e non confermare automaticamente.
- **Accettazione (CA-LIF-004-01):** Generare variazione di disponibilità e trigger periodico simultanei; verificare un riesame non duplicato, priorità urgente e proposta da approvare.

### REQ-LIF-005 — Scadenze operative

- **Origine:** SRC-A, decisione 1.3.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Derivare scadenze da date e frequenze autorizzate; segnalare all'amministrativo le situazioni a rischio, mantenendo supervisione e senza modificare automaticamente gli appuntamenti.
- **Accettazione (CA-LIF-005-01):** Impostare un programma con occorrenza in scadenza non pianificata; verificare segnalazione e assenza di conferma automatica.

### REQ-LIF-006 — Notifiche multilivello

- **Origine:** SRC-A, decisione 1.3.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Supportare notifiche centrali, contestuali e azionabili, con severità, raggruppamento, tracciabilità e distinzione letto/risolto. Non nascondere le criticità obbligatorie.
- **Accettazione (CA-LIF-006-01):** Provocare un conflitto veicolo; verificarne presenza nel contesto e nel centro notifiche, raggruppamento e persistenza dopo sola lettura.

### REQ-LIF-007 — Ruoli e autorizzazioni

- **Origine:** SRC-A, decisione 1.3.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Applicare ruoli standard con eccezioni individuali autorizzate, vincoli di tenant e sede lato server; diritti direzionali esclusivi secondo 6.1.1 e 5.1.1.
- **Accettazione (CA-LIF-007-01):** Tentare accesso o modifica fuori sede/azienda e delega di statistiche: negati; verificare un'eccezione consentita e la sua revoca.

### REQ-LIF-008 — Storici separati

- **Origine:** SRC-A, decisione 1.3.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Conservare uno storico operativo e un audit di sicurezza distinto, protetto e soggetto alle regole di conservazione; gli amministrativi accedono allo storico operativo autorizzato, non all'audit di sicurezza.
- **Accettazione (CA-LIF-008-01):** Eseguire cambio visita e revoca permessi; verificare eventi distinti e accessi conformi ai ruoli.

## 2.1 — Operatori, turnazione e disponibilità

### REQ-STA-001 — Qualifiche multiple

- **Origine:** SRC-A, decisione 2.1.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Associare più qualifiche a ciascun operatore; idoneità determinata dalle qualifiche richieste, senza matrice di abilità o livelli di esperienza aggiuntivi.
- **Accettazione (CA-STA-001-01):** Assegnare due qualifiche allo stesso operatore; proporlo per prestazioni idonee ed escluderlo per una qualifica mancante.

### REQ-STA-002 — Sede principale e trasferimenti

- **Origine:** SRC-A, decisione 2.1.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Definire sede principale e assegnazioni temporanee esclusive a sedi della stessa azienda, senza sovrapposizioni di assegnazione; applicare ambito e permessi coerenti nel periodo.
- **Accettazione (CA-STA-002-01):** Trasferire temporaneamente un operatore; verificare che non sia contemporaneamente disponibile nella sede originaria, e rifiutare un trasferimento interaziendale.

### REQ-STA-003 — Turni da Excel

- **Origine:** SRC-A, decisione 2.1.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Importare turnazione settimanale o mensile da Excel, con modifiche manuali autorizzate; predisporre futuro adattatore API senza implementarlo nella prima release.
- **Accettazione (CA-STA-003-01):** Importare una settimana e un mese, modificare un turno e verificare i nuovi intervalli nel piano; l'importazione non richiede un servizio di turnazione esterno.

### REQ-STA-004 — Assenza improvvisa

- **Origine:** SRC-A, decisione 2.1.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** In caso di assenza improvvisa proporre fino a tre scenari confrontabili ove fattibili, con visite impattate e verifica vincoli; approvazione amministrativa obbligatoria.
- **Accettazione (CA-STA-004-01):** Rendere indisponibile un operatore con visite confermate; verificare segnalazione e alternative fattibili senza modifica silente.

### REQ-STA-005 — Turni spezzati e pause

- **Origine:** SRC-A, decisione 2.1.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Usare gli intervalli effettivi importati, inclusi turni di mezza giornata o spezzati. Acquisire pause da Excel e consentire aggiunte manuali; niente posizionamento automatico delle pause nella prima release. Nessuna visita/viaggio pianificato in una pausa o fuori intervallo disponibile.
- **Accettazione (CA-STA-005-01):** Importare due intervalli con pausa; escludere una visita che li attraversa e recepire una pausa manuale. Non inferire turni standard in assenza di dati.

### REQ-STA-006 — Straordinari e sforamenti

- **Origine:** SRC-A, decisione 2.1.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Non pianificare straordinari; gli sforamenti effettivi generano anomalie, avvisi e proposte, non annullamenti automatici o alterazione dei dati reali.
- **Accettazione (CA-STA-006-01):** Rifiutare una nuova visita che termina dopo il turno includendo ritorno; registrare uno sforamento reale mantenendo i tempi effettivi e segnalando il conflitto.

### REQ-STA-007 — Abilitazione alla guida

- **Origine:** SRC-A, decisione 2.1.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Assumere, secondo la scelta di perimetro, che tutti gli operatori gestiti siano patentati e abilitati alla guida; l'azienda verifica il presupposto organizzativo. Non introdurre selezione per preferenze di guida o gestione scadenze patenti non approvata.
- **Accettazione (CA-STA-007-01):** Con operatori idonei alla prestazione, verificare che non vi sia un filtro aggiuntivo per preferenza di guida; una risorsa non autorizzata dall'azienda non deve essere resa disponibile come conducente.

### REQ-STA-008 — Continuità operatore-paziente

- **Origine:** SRC-A, decisione 2.1.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Favorire la continuità come preferenza non vincolante; nella funzione generale viene dopo costo e copertura, mentre nelle ricorrenze applicare la tolleranza economica CON-04 (4.1.11).
- **Accettazione (CA-STA-008-01):** Con due soluzioni generali equivalenti nei criteri precedenti favorire la continuità; con ricorrenza entro tolleranza applicare la regola specifica senza violare vincoli o ridurre copertura.

### REQ-STA-009 — Nessuna preferenza individuale

- **Origine:** SRC-A, decisione 2.1.9.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Non modellare preferenze individuali o territoriali degli operatori; la selezione è guidata da requisiti e disponibilità. La priorità territoriale urgente è una strategia operativa, non una preferenza personale.
- **Accettazione (CA-STA-009-01):** Verificare che la ricerca di un operatore non dipenda da un campo preferenza personale o zona preferita.

### REQ-STA-010 — Sostituzione locale

- **Origine:** SRC-A, decisione 2.1.10.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire sostituzione manuale assistita, con verifica locale delle visite impattate e proposta di correzione; l'amministrativo conferma.
- **Accettazione (CA-STA-010-01):** Selezionare un sostituto incompatibile: blocco; selezionare uno fattibile: mostrare impatto e confermare solo su azione autorizzata.

### REQ-STA-011 — Idoneità per qualifica

- **Origine:** SRC-A, decisione 2.1.11.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Assegnare prestazioni solo a operatori che soddisfano qualifiche e numerosità richieste oltre agli altri vincoli; nessuna deroga manuale a qualifica mancante.
- **Accettazione (CA-STA-011-01):** Provare a sostituire un operatore con uno privo della qualifica necessaria; il sistema impedisce la conferma anche manuale.

### REQ-STA-012 — Fine turno anticipata

- **Origine:** SRC-A, decisione 2.1.12.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire all'operatore di segnalare dall'app la fine anticipata del turno; avvisare l'hub e proporre alternative per gli impegni residui. La segnalazione non ripianifica automaticamente.
- **Accettazione (CA-STA-012-01):** Segnalare fine turno con due visite residue; verificare alert e proposte; nessuna assegnazione cambia prima dell'approvazione.

### REQ-STA-013 — Ritardi operativi

- **Origine:** SRC-A, decisione 2.1.13.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Aggiornare ETA e rilevare gli effetti dei ritardi, privilegiando il recupero sul territorio ove fattibile e senza ripetere elaborazioni equivalenti; applicare 4.1.14 per escalation e proposta.
- **Accettazione (CA-STA-013-01):** Simulare un ritardo assorbito e uno non assorbito; il primo aggiorna ETA, il secondo attiva verifica e, se necessario, proposta non duplicata.

### REQ-STA-014 — Nuova importazione autorevole

- **Origine:** SRC-A, decisione 2.1.14.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Un'importazione completa aggiorna i turni del periodo/scope coperto; evidenzia incompatibilità con le confermate e propone soluzioni senza cambiarle automaticamente (CON-03).
- **Accettazione (CA-STA-014-01):** Importare un turno ridotto che confligge con una visita; verificare nuovo turno, visita ancora confermata ma non fattibile, alert e proposta.

### REQ-STA-015 — Prevalenza dell'ultimo Excel

- **Origine:** SRC-A, decisione 2.1.15.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** L'ultimo Excel confermato prevale sulle precedenti importazioni e sulle modifiche manuali e pause nel periodo coperto, con storico. Non sovrascrivere periodi o sedi fuori ambito. Numerazione da verificare rispetto a un precedente documento urgenze.
- **Accettazione (CA-STA-015-01):** Modificare manualmente un turno, importare un nuovo Excel per lo stesso periodo e verificare prevalenza e storico; turno fuori ambito invariato.

### REQ-STA-016 — Fattibilità entro il turno

- **Origine:** SRC-A, decisione 2.1.16.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Prestazione intera, viaggi, attese e ritorno finale in sede devono rientrare negli intervalli effettivamente disponibili; nessuna visita spezzata né straordinario pianificato.
- **Accettazione (CA-STA-016-01):** Proporre una visita che termina in turno ma richiede rientro oltre turno: rifiuto; una visita con rientro entro turno e pause rispettate: ammissibile se gli altri vincoli lo sono.

## 3.1 — Veicoli, equipaggi e attrezzature

### REQ-VEH-002 — Anagrafica e calendario veicoli

- **Origine:** SRC-A, decisione 3.1.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Registrare ID/targa, sede, stato, disponibilità e periodi di manutenzione/indisponibilità. Nessun modulo scadenze assicurative o matrice avanzata di compatibilità.
- **Accettazione (CA-VEH-002-01):** Creare veicolo e bloccare manutenzione; verificare esclusione nelle fasce bloccate e disponibilità in quelle libere.

### REQ-VEH-001 — Assegnazione automatica dei veicoli

- **Origine:** SRC-A, decisione 3.1.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Il pianificatore seleziona veicoli disponibili della sede, senza preassegnazione fissa agli operatori. Conferma amministrativa e verifica finale; nessuna sovrapposizione di utilizzo, inclusi viaggi e disponibilità reale.
- **Accettazione (CA-VEH-001-01):** Con due visite simultanee e un veicolo, non confermare entrambe sullo stesso veicolo; con due veicoli disponibili proporre una soluzione e richiedere conferma. Un veicolo di altra sede non è usato automaticamente.

### REQ-VEH-003 — Equipaggi dinamici

- **Origine:** SRC-A, decisione 3.1.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire equipaggi stabili o ricomposti in sede; per visite multidisciplinari rare, più professionisti possono raggiungere lo stesso domicilio con più veicoli sincronizzati. Caso ordinario un professionista/un veicolo; niente scambio equipaggio sul territorio o drop-off/pick-up. Ogni veicolo è assegnato senza sovrapposizione.
- **Accettazione (CA-VEH-003-01):** Pianificare una visita a due professionisti con un equipaggio comune oppure due mezzi sincronizzati; verificare contemporaneità, ritorno e impossibilità di ricomposizione fuori sede.

### REQ-VEH-004 — Stabilità del veicolo nel turno

- **Origine:** SRC-A, decisione 3.1.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Mantenere normalmente il mezzo assegnato nel turno; cambio solo in sede per necessità e con approvazione amministrativa.
- **Accettazione (CA-VEH-004-01):** Proporre cambio sul territorio: non consentito; proporre cambio in sede con risorse disponibili: confermabile previa verifica e approvazione.

### REQ-VEH-005 — Guasto veicolo

- **Origine:** SRC-A, decisione 3.1.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Gestire guasti con fino a tre scenari alternativi, ove disponibili, tenendo conto di mezzo immobilizzato e necessità di recupero dell'operatore; approvazione obbligatoria.
- **Accettazione (CA-VEH-005-01):** Simulare guasto con mezzo immobilizzato e visita residua; verificare che il piano non riutilizzi il mezzo e che le proposte considerino il recupero.

### REQ-VEH-006 — Attrezzature per operatore

- **Origine:** SRC-A, decisione 3.1.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Associare dotazioni all'operatore, verificare checklist e mancanze, consentire extra per visita; non associare inventario al mezzo né gestire quantità a magazzino.
- **Accettazione (CA-VEH-006-01):** Inserire attrezzatura richiesta e mancante; verificare segnalazione e controllo dell'assegnazione senza decremento inventariale.

### REQ-VEH-007 — Riutilizzo del mezzo al rientro

- **Origine:** SRC-A, decisione 3.1.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Rendere il veicolo disponibile al ritorno effettivo in sede, salvo periodo di preparazione/indisponibilità definito dall'amministrativo; evitare utilizzo prima del rientro.
- **Accettazione (CA-VEH-007-01):** Registrare rientro senza blocco: nuovo utilizzo possibile; impostare intervallo di preparazione e verificare indisponibilità fino alla sua fine.

### REQ-VEH-008 — Indisponibilità manuale veicolo

- **Origine:** SRC-A, decisione 3.1.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire all'amministrativo di registrare subito indisponibilità, anche conflittuale con visite confermate; alert e fino a tre scenari, senza cambio silente delle visite.
- **Accettazione (CA-VEH-008-01):** Bloccare un veicolo già prenotato; verificare aggiornamento disponibilità, conflitto evidente e alternative da approvare.

### REQ-VEH-009 — Ritardo rientro veicolo

- **Origine:** SRC-A, decisione 3.1.9.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Segnalare ritardo stimato al rientro oltre soglia configurabile; segnalare comunque qualunque conflitto effettivo anche sotto soglia e proporre alternative quando necessario.
- **Accettazione (CA-VEH-009-01):** Simulare ETA sotto soglia ma incompatibile con visita successiva: alert comunque; simulare ritardo assorbito senza conflitto e verificare comportamento della soglia.

## 3.2 — Percorsi ed esecuzione

### REQ-OPS-001 — Aggiornamento dopo conclusione visita

- **Origine:** SRC-A, decisione 3.2.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Alla registrazione di fine aggiornare ETA, valutare eventuale riordino locale e proporre miglioramenti all'amministrativo; nessuna modifica silente delle visite confermate.
- **Accettazione (CA-OPS-001-01):** Concludere in anticipo e poi in ritardo due visite di prova; verificare ETA aggiornate e che eventuale riordino resti proposta.

### REQ-OPS-002 — Rientri intermedi e finali

- **Origine:** SRC-A, decisione 3.2.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Valutare rientro intermedio se buco supera soglia configurabile e viaggio di andata/ritorno più prossimo appuntamento lo consentono; altrimenti attesa sul territorio. Rientro finale entro turno obbligatorio; esigenze di equipaggio/attrezzatura possono imporre rientro.
- **Accettazione (CA-OPS-002-01):** Con buco lungo ma viaggio incompatibile, non imporre rientro; con buco compatibile e sopra soglia proporlo; verificare sempre il rientro finale.

### REQ-OPS-003 — Nessun modulo anticipo appuntamenti

- **Origine:** SRC-A, decisione 3.2.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Non introdurre una funzione dedicata di anticipo; rispettare la finestra utile nella ricerca e l'orario puntuale concordato dopo conferma. Qualsiasi modifica dell'accordo richiede verifica con il paziente (3.4.28).
- **Accettazione (CA-OPS-003-01):** Registrare conclusione anticipata; non anticipare automaticamente l'appuntamento successivo né proporre un orario fuori finestra senza nuova verifica.

### REQ-OPS-004 — Eventi operativi (voce assorbita)

- **Origine:** SRC-A, decisione 3.2.4.
- **Stato:** Assorbito — nessuna implementazione autonoma.
- **Comportamento e vincoli:** Non duplicare la gestione eventi e ricalcolo: applicare 3.2.1, 3.2.5, 3.2.11, 3.5.2 e 4.1.14. Voce mantenuta per tracciabilità, senza requisito autonomo.
- **Accettazione (CA-OPS-004-01):** Verificare in integrazione che arrivo, inizio, fine ed esiti generino gli aggiornamenti pertinenti senza un secondo flusso concorrente.

### REQ-OPS-005 — Visita non eseguita

- **Origine:** SRC-A, decisione 3.2.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire all'operatore di registrare mancata esecuzione con motivo strutturato e nota operativa facoltativa; avvisare l'hub, proporre recupero nello stesso giorno se fattibile, previa verifica del paziente e conferma amministrativa.
- **Accettazione (CA-OPS-005-01):** Registrare paziente assente; verificare stato non eseguita, motivo e proposta eventuale; nessuna riprogrammazione automatica.

### REQ-OPS-006 — Contatto paziente non riuscito

- **Origine:** SRC-A, decisione 3.2.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Non imporre tempi di attesa, numero di telefonate o procedure minime in app; lasciare discrezionalità organizzativa all'operatore, che registra l'esito non eseguito con motivo.
- **Accettazione (CA-OPS-006-01):** Registrare mancato contatto senza timer obbligatorio o conteggio chiamate; verificare accettazione del motivo e segnalazione.

### REQ-OPS-007 — Operatività offline estesa

- **Origine:** SRC-A, decisione 3.2.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Memorizzare localmente e in modo protetto agenda, indirizzi, note operative e dati di percorso necessari; consentire eventi arrivo/inizio/fine/non eseguita/interrotta, checklist e incidenti. Accodare e sincronizzare affidabilmente, deduplicare e segnalare conflitti. Nessuna ripianificazione offline o sovrascrittura silente. Applicare validità/revoca (6.1.7, CON-06).
- **Accettazione (CA-OPS-007-01):** Disconnettere durante una visita, registrare eventi e checklist, riavviare app e riconnettere; verificare persistenza, sincronizzazione una sola volta e segnalazione di eventuali conflitti.

### REQ-OPS-008 — Piano modificato mentre operatore offline

- **Origine:** SRC-A, decisione 3.2.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Evidenziare all'hub aggiornamento non consegnato, sincronizzare alla riconnessione; l'amministrativo decide se contattare fuori app. Con riassegnazione critica applicare CON-02: nuova eseguibilità solo dopo verifica comunicazione; consegna non equivale a lettura.
- **Accettazione (CA-OPS-008-01):** Riassegnare una visita da un operatore offline; verificare avviso e blocco di eseguibilità finché l'amministrativo accerta la comunicazione; al ritorno online sincronizzare lo stato.

### REQ-OPS-009 — Posizione operativa dei veicoli

- **Origine:** SRC-A, decisione 3.2.9.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Usare GPS veicolare come sorgente per mappa ed ETA, non tracciamento continuo dello smartphone. Associare mezzo a piano operativo senza dedurre posizione certa del singolo; nessun pulsante partenza manuale. Attivazione GPS subordinata a verifiche giuridiche e privacy (6.1.10).
- **Accettazione (CA-OPS-009-01):** In ambiente di test, ricevere posizione simulata del mezzo e mostrarla in hub; non acquisire flussi GPS continui da telefono né richiedere evento partenza.

### REQ-OPS-010 — GPS veicolare non aggiornato

- **Origine:** SRC-A, decisione 3.2.10.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Segnalare posizione obsoleta dopo soglia configurabile; mostrare ultima posizione e relativo timestamp, non una posizione inventata. Risolvere automaticamente avviso al nuovo dato valido; operatività offline invariata.
- **Accettazione (CA-OPS-010-01):** Sospendere invio GPS oltre soglia; verificare dato marcato obsoleto e alert, quindi ripristinare invio e verificarne risoluzione.

### REQ-OPS-011 — Arrivo mediante prossimità

- **Origine:** SRC-A, decisione 3.2.11.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Con GPS locale autorizzato dello smartphone rilevare prossimità e suggerire conferma di arrivo; arrivo distinto da inizio e fine. Fallback manuale e funzionamento offline; nessuna raccolta continua del tragitto.
- **Accettazione (CA-OPS-011-01):** Simulare prossimità: prompt, non arrivo automatico; disattivare GPS: conferma manuale disponibile e sincronizzabile.

### REQ-OPS-012 — Correzione indirizzi proposta da operatore

- **Origine:** SRC-A, decisione 3.2.12.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire proposta di indirizzo/coordinate/pin/posizione locale e nota, anche offline; amministrativo approva/rifiuta prima di modificare anagrafica e future visite. Consentire navigazione corrente adattata, audit e isolamento.
- **Accettazione (CA-OPS-012-01):** Proporre un pin corretto offline; sincronizzare e verificare che anagrafica non cambi fino ad approvazione; rifiuto mantiene il dato precedente.

### REQ-OPS-013 — Navigazione e deviazioni stradali

- **Origine:** SRC-A, decisione 3.2.13.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Demandare navigazione, deviazioni e chiusure a Google Maps; HomeCare gestisce ETA, alert e ripianificazione, non un navigatore proprietario né un flusso separato di segnalazione deviazioni.
- **Accettazione (CA-OPS-013-01):** Aprire navigazione esterna; verificare che HomeCare non richieda gestione manuale delle deviazioni e che ETA/alert restino indipendenti dal navigatore.

## 3.3 — Comunicazioni

### REQ-CHT-001 — Chat testuale integrata

- **Origine:** SRC-A, decisione 3.3.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Fornire chat di testo tra operatori e amministrazione, con allegati secondo 3.3.3. L'iniziale ipotesi chat+telefonia è superata da 3.3.16: nessuna gestione integrata di chiamate.
- **Accettazione (CA-CHT-001-01):** Inviare e ricevere messaggio; verificare assenza di chiamate VoIP, registro chiamate o integrazione dialer nel gestionale.

### REQ-CHT-002 — Canali di sede e individuali

- **Origine:** SRC-A, decisione 3.3.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Fornire canale condiviso con amministrativi autorizzati della sede, identificando autore, e chat individuali tra operatore e amministrativo autorizzato; storico, notifiche e coda offline. Isolamento tenant e sede.
- **Accettazione (CA-CHT-002-01):** Inviare messaggio al canale e uno individuale; verificare visibilità condivisa solo nel primo e assenza di accesso fuori ambito.

### REQ-CHT-003 — Allegati in chat

- **Origine:** SRC-A, decisione 3.3.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Supportare testo, foto e documenti PDF, Word, Excel, con limiti configurabili di dimensione/formato, protezione, anteprima/download ove supportati, coda offline e conservazione. Non destinare a documentazione clinica.
- **Accettazione (CA-CHT-003-01):** Inviare un PDF offline e sincronizzarlo; verificare autorizzazioni, anteprima/download, rifiuto di formato o dimensione non ammessi.

### REQ-CHT-004 — Messaggi urgenti

- **Origine:** SRC-A, decisione 3.3.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire all'operatore di marcare urgente un messaggio; evidenziarlo e notificarlo in hub. Un amministrativo lo prende esplicitamente in carico; stati in attesa, in carico, risolto, responsabile visibile all'operatore e storico. Nessuna escalation temporale o ripianificazione automatica.
- **Accettazione (CA-CHT-004-01):** Due amministrativi tentano presa in carico contemporanea: unico responsabile; l'operatore vede assegnatario e risoluzione; il messaggio non modifica visite.

### REQ-CHT-005 — Riassegnazione delle urgenze chat

- **Origine:** SRC-A, decisione 3.3.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Se l'amministrativo responsabile termina la disponibilità, riassegnare automaticamente a un altro amministrativo disponibile e autorizzato della sede; notificare e conservare storico, consentendo correzione manuale. Se nessuno è disponibile, lasciare aperto non assegnato e segnalare; mai chiudere automaticamente.
- **Accettazione (CA-CHT-005-01):** Rendere indisponibile responsabile con un altro presente: riassegnazione; senza altri presenti: richiesta aperta non assegnata e alert.

### REQ-CHT-006 — Disponibilità dell'amministrativo

- **Origine:** SRC-A, decisione 3.3.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Determinare disponibilità per presa in carico mediante presenza/sessione attiva in hub, comando non disponibile e soglia di inattività; nessun calendario turni amministrativi. Presenza operativa distinta da scadenza login (6.1.4).
- **Accettazione (CA-CHT-006-01):** Dichiarare non disponibile un amministrativo con login valido; escluderlo dalle riassegnazioni senza disconnetterlo; verificare inattività oltre soglia.

### REQ-CHT-007 — Dashboard e archivio comunicazioni

- **Origine:** SRC-A, decisione 3.3.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Offrire dashboard con urgenze aperte, conversazioni non lette o aggiornate e accesso diretto; archivio filtrabile per operatore, periodo, tipo, allegati e stato urgente.
- **Accettazione (CA-CHT-007-01):** Creare messaggi letti/non letti e urgenze risolte; verificare riepilogo operativo e filtri archivio.

### REQ-CHT-008 — Immutabilità dei messaggi

- **Origine:** SRC-A, decisione 3.3.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Messaggi e allegati inviati non sono modificabili o eliminabili dagli utenti; correzioni mediante nuovi messaggi. Applicare procedure autorizzate di conservazione/cancellazione e CON-07.
- **Accettazione (CA-CHT-008-01):** Tentare modifica o cancellazione ordinaria di messaggio inviato: negata; verificare che una correzione aggiunga un messaggio senza riscrivere il precedente.

### REQ-CHT-009 — Nessun collegamento chat-visita

- **Origine:** SRC-A, decisione 3.3.9.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Non introdurre associazione diretta strutturata di conversazioni a visite; il canale resta comunicazione operativa generica.
- **Accettazione (CA-CHT-009-01):** Aprire una conversazione e verificare che non sia obbligatorio associarla a una visita né creato un legame automatico.

### REQ-CHT-010 — Annunci di sede

- **Origine:** SRC-A, decisione 3.3.10.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Canale annunci in sola lettura per operatori assegnati alla sede, pubblicato da amministrativi autorizzati; foto/documenti, notifiche, archivio e cache offline. Nessun gruppo personalizzato o conferma manuale obbligatoria.
- **Accettazione (CA-CHT-010-01):** Pubblicare un annuncio; verificarne visibilità ai destinatari, assenza di risposte o modifica da operatore e consultazione offline.

### REQ-CHT-011 — Visualizzazione degli annunci

- **Origine:** SRC-A, decisione 3.3.11.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Registrare automaticamente apertura di annuncio, con timestamp individuale e aggregato, sincronizzabile offline. Apertura non equivale a comprensione; nessun sollecito o attestazione manuale.
- **Accettazione (CA-CHT-011-01):** Aprire offline un annuncio e sincronizzare; verificare singolo evento e conteggio; non indicare comprensione o richiesta di conferma.

### REQ-CHT-012 — Archiviazione degli annunci

- **Origine:** SRC-A, decisione 3.3.12.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire archiviazione manuale o scadenza opzionale programmata; senza scadenza rimane attivo. Archivio distinto dalla cancellazione dei dati.
- **Accettazione (CA-CHT-012-01):** Pubblicare annunci con e senza scadenza; alla scadenza archiviare solo il primo; entrambi consultabili secondo autorizzazione e conservazione.

### REQ-CHT-013 — Push limitate al turno

- **Origine:** SRC-A, decisione 3.3.13.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Inviare push agli operatori esclusivamente negli intervalli di turno effettivo, anche per urgenze; fuori turno conservare messaggi e notifiche per riepilogo dei non letti al turno successivo. Pausa interna al turno trattata da 3.3.15, intervallo tra turni spezzati escluso.
- **Accettazione (CA-CHT-013-01):** Inviare messaggio urgente fuori turno e durante turno: niente push nel primo caso, push nel secondo; riepilogo disponibile al rientro.

### REQ-CHT-014 — Comunicazioni durante trasferimento

- **Origine:** SRC-A, decisione 3.3.14.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Durante assegnazione temporanea, accesso esclusivo alle comunicazioni della sede corrente nella medesima azienda; ripristino alla sede di origine al termine. Applicare regole backend e cache locale; mai accesso interaziendale.
- **Accettazione (CA-CHT-014-01):** Trasferire temporaneamente operatore, verificare ambito chat e annunci dopo sincronizzazione, poi ritorno alla sede originaria; nessuna consultazione non autorizzata.

### REQ-CHT-015 — Notifiche durante visita e pausa

- **Origine:** SRC-A, decisione 3.3.15.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Mantenere notifiche abilitate nell'intero turno, incluse visita e pausa interna; nessun obbligo di interrompere prestazione e nessuna interazione con telefono durante guida. Rispettare i periodi fuori turno.
- **Accettazione (CA-CHT-015-01):** Inviare messaggi durante visita, pausa interna e intervallo tra turni; verificare regola push senza imporre risposta durante visita o guida.

### REQ-CHT-016 — Esclusione della telefonia

- **Origine:** SRC-A, decisione 3.3.16.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Nessuna gestione di chiamate, VoIP, registrazioni, dialer, rubrica telefonica integrata o log chiamate; eventuali telefonate avvengono fuori HomeCare. La visualizzazione del telefono del paziente resta dato operativo.
- **Accettazione (CA-CHT-016-01):** Verificare che il numero possa essere consultato nella visita, senza flusso di chiamata o registrazione in HomeCare.

### REQ-CHT-017 — Cessazione del rapporto

- **Origine:** SRC-A, decisione 3.3.17.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Disattivare account, revocare sessioni e rendere inaccessibili dati offline secondo limiti tecnici; mantenere conversazioni pregresse per gli amministrativi autorizzati nei termini di conservazione. Nessun archivio separato e nessun nuovo invio all'account inattivo.
- **Accettazione (CA-CHT-017-01):** Disattivare operatore; impedire nuovi accessi e messaggi diretti, mantenere storico autorizzato e applicare revoca al dispositivo quando raggiungibile.

### REQ-CHT-018 — Assenza temporanea e chat

- **Origine:** SRC-A, decisione 3.3.18.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Nessun trattamento speciale della chat per assenze temporanee; amministrativi possono inviare messaggi, ma si applicano le limitazioni push fuori turno.
- **Accettazione (CA-CHT-018-01):** Segnare assenza e inviare messaggio; conservarlo senza push fuori turno, consentendone lettura successiva autorizzata.

### REQ-CHT-019 — Invio affidabile

- **Origine:** SRC-A, decisione 3.3.19.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** In caso di errore accodare e ritentare automaticamente con persistenza, backoff e deduplicazione; segnalare errore persistente, verificare permessi e non creare escalation o sistema di ricevute avanzato.
- **Accettazione (CA-CHT-019-01):** Simulare errore temporaneo, riavvio e invii ripetuti; un solo messaggio ricevuto; errore permanente segnalato.

### REQ-CHT-020 — Ricerca avanzata delle comunicazioni

- **Origine:** SRC-A, decisione 3.3.20.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Ricercare messaggi, nomi e tipi allegati, testo estratto da PDF/Word e OCR di immagini/PDF scannerizzati; indicizzare con permessi, isolamento e conservazione. Non promettere OCR perfetto.
- **Accettazione (CA-CHT-020-01):** Cercare testo noto in messaggio, PDF testuale e scansione di prova; limitare risultati agli autorizzati e rimuovere dall'indice contenuti cancellati legittimamente.

## 3.4 — Hub amministrativo

### REQ-HUB-001 — Dashboard amministrativa

- **Origine:** SRC-A, decisione 3.4.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Dashboard per amministrativo/sede personalizzabile con riepilogo, calendario, mappa, visite, personale, veicoli e criticità; moduli spostabili, ridimensionabili, visibili/nascosti, impostazioni persistenti e aggiornamenti live. Criticità obbligatorie non occultabili.
- **Accettazione (CA-HUB-001-01):** Personalizzare dashboard e riaprire sessione; verificare layout persistente e alert critico visibile anche se si nasconde un modulo ordinario.

### REQ-HUB-002 — Calendario e tabella visite

- **Origine:** SRC-A, decisione 3.4.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Sincronizzare calendario giorno/settimana e tabella visite ordinabile, filtrabile, ricercabile, configurabile; condividere date, filtri e visita selezionata.
- **Accettazione (CA-HUB-002-01):** Applicare filtro in calendario e selezionare visita; verificare tabella coerente e modifica filtro riflessa in entrambe le viste.

### REQ-HUB-003 — Modifica manuale assistita

- **Origine:** SRC-A, decisione 3.4.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Permettere modifica rapida tramite pannello laterale o dettaglio, verifica vincoli, anteprima impatti e fino a tre alternative quando pertinenti, con conferma esplicita. Non forzare violazioni.
- **Accettazione (CA-HUB-003-01):** Cambiare risorsa o orario; visualizzare effetti e alternative fattibili; confermare esplicitamente e bloccare se risorse nel frattempo non più disponibili.

### REQ-HUB-004 — Alert contestuali

- **Origine:** SRC-A, decisione 3.4.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Mostrare criticità nel contesto operativo pertinente e nel centro notifiche esistente; nessun centro crisi separato.
- **Accettazione (CA-HUB-004-01):** Generare conflitto turno; accedere alla visita dall'alert contestuale e centrale senza dover usare modulo crisi dedicato.

### REQ-HUB-005 — Modifiche singole

- **Origine:** SRC-A, decisione 3.4.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Le modifiche manuali si applicano a singole visite, senza editor massivo; sono ammesse proposte automatiche multi-visita per eventi che lo richiedono con approvazione.
- **Accettazione (CA-HUB-005-01):** Modificare manualmente una visita e verificare assenza di azione bulk; simulare assenza e verificare proposta coordinata multi-visita.

### REQ-HUB-006 — Nessuna visita ordinaria confermata senza risorse

- **Origine:** SRC-A, decisione 3.4.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Ricercare slot e assegnazioni all'inserimento; soltanto visite con risorse complete e verifica positiva possono essere confermate. Se impossibile, mantenere richiesta non pianificabile; una confermata resa non fattibile da evento è eccezione CON-03.
- **Accettazione (CA-HUB-006-01):** Inserire richiesta senza risorse: nessuna visita confermata; con risorse disponibili e approvazione: visita confermata completa.

### REQ-HUB-007 — Modifica delle ricorrenze

- **Origine:** SRC-A, decisione 3.4.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire modifica di singola occorrenza oppure di quella selezionata e successive, con anteprima, verifica/ricalcolo e conferma; passato immutato.
- **Accettazione (CA-HUB-007-01):** Modificare singola occorrenza e poi regola futura; verificare rispetto del perimetro e assenza di alterazione delle occorrenze passate.

### REQ-HUB-008 — Cancellazione semplice

- **Origine:** SRC-A, decisione 3.4.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Annullare una visita con motivo, conferma e storico; liberare risorse senza generare proposte di ottimizzazione dedicate. Aggiornamenti operativi ETA ammessi; annullamento della singola ricorrenza non modifica la regola.
- **Accettazione (CA-HUB-008-01):** Cancellare un'occorrenza futura; verificare risorse libere, motivo, nessuna proposta di riordino per la sola cancellazione e altre occorrenze immutate.

### REQ-HUB-009 — Assegnazione manuale assistita

- **Origine:** SRC-A, decisione 3.4.9.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Dopo proposta automatica permettere modifiche manuali a operatori/veicoli compatibili, con controlli in tempo reale, anteprima e possibilità di correzione; nessuna deroga ai vincoli duri.
- **Accettazione (CA-HUB-009-01):** Sostituire con operatore non qualificato: conferma negata; con risorse compatibili: conferma dopo verifica finale.

### REQ-HUB-010 — Bozze personali

- **Origine:** SRC-A, decisione 3.4.10.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Salvare automaticamente bozze per amministrativo e sede, recuperabili o eliminabili anche dopo logout; nessuna prenotazione delle risorse, rivalidazione alla conferma.
- **Accettazione (CA-HUB-010-01):** Aprire bozza, uscire, riaprire; verificare recupero e assenza di riserva. Se altra visita occupa la risorsa, rifiutare conferma obsoleta.

### REQ-HUB-011 — Concorrenza di modifica

- **Origine:** SRC-A, decisione 3.4.11.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Indicare presenza di altri amministrativi che modificano la stessa visita, mantenere bozze separate senza blocchi esclusivi; prima conferma valida prevale, seconda rivalidata tramite versione e transazione. Nessuna fusione silente.
- **Accettazione (CA-HUB-011-01):** Due amministrativi aprono stessa versione, confermano modifiche concorrenti; solo primo commit valido, il secondo riceve conflitto e deve aggiornare/rivalutare.

### REQ-HUB-012 — Storico operativo

- **Origine:** SRC-A, decisione 3.4.12.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Storico per visita e centralizzato per sede, cronologico con eventi, prima/dopo, autore, data, motivo; filtri periodo, paziente, visita, operatore, veicolo, autore, tipo, sede autorizzata. Non modificabile in via ordinaria, nessun restore versioni; separato audit sicurezza.
- **Accettazione (CA-HUB-012-01):** Modificare durata con motivo; verificare storico individuale e filtro centralizzato, accesso negato a sede non autorizzata e assenza di modifica diretta.

### REQ-HUB-013 — Esportazioni operative

- **Origine:** SRC-A, decisione 3.4.13.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire export personalizzati XLSX/CSV/PDF di visite, operatori, veicoli e storico autorizzati; scelta periodo, filtri, colonne/ordine e configurazioni riusabili; no invio email o schedulazione automatica; permessi e audit.
- **Accettazione (CA-HUB-013-01):** Esportare visite filtrate con colonne scelte, riusare configurazione e verificare audit; tentare export fuori sede: negato.

### REQ-HUB-014 — Ricerca globale

- **Origine:** SRC-A, decisione 3.4.14.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Ricerca semplice su pazienti, visite, operatori e veicoli della sede corrente, parziale e non sensibile a maiuscole, risultati raggruppati. Nessun autocomplete, tolleranza errori o linguaggio naturale.
- **Accettazione (CA-HUB-014-01):** Cercare frammento di cognome e targa con maiuscole diverse; risultati raggruppati solo nella sede corrente.

### REQ-HUB-015 — Viste personali salvate

- **Origine:** SRC-A, decisione 3.4.15.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Salvare viste personali per amministrativo/sede/sezione, con nome, default, date dinamiche, modifica/duplicazione/eliminazione/reset; nessuna condivisione o vista imposta aziendalmente; non occultare alert obbligatori.
- **Accettazione (CA-HUB-015-01):** Salvare vista con data relativa, riaprire giorno seguente; verificare nuova data, impostazioni personali e criticità visibili.

### REQ-HUB-016 — Una sede operativa alla volta

- **Origine:** SRC-A, decisione 3.4.16.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Imporre selezione azienda/sede, identificazione chiara nell'header, nessuna operatività aggregata; backend verifica ambito. Le bozze restano nella sede originaria.
- **Accettazione (CA-HUB-016-01):** Passare da una sede a un'altra; verificare dati e bozze separati, rifiuto modifica con ID di sede diversa.

### REQ-HUB-017 — Notifiche multisede autorizzate

- **Origine:** SRC-A, decisione 3.4.17.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Centro notifiche mostra eventi di tutte le sedi autorizzate della medesima azienda, indicando origine, severità e filtri; il click permette cambio sede autorizzato, non concede diritti aggiuntivi.
- **Accettazione (CA-HUB-017-01):** Ricevere alert sede B mentre si opera in A; aprirlo e cambiare sede se autorizzato; nessun alert interaziendale.

### REQ-HUB-018 — Nessun passaggio consegne dedicato

- **Origine:** SRC-A, decisione 3.4.18.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Dashboard, chat, notifiche e attività persistenti consentono continuità amministrativa; nessun modulo handover. Bozze personali non trasferite; presa in carico urgente segue 3.3.5.
- **Accettazione (CA-HUB-018-01):** Cambiare amministrativo disponibile; verificare criticità condivise e bozze non trasferite, senza procedura di consegna obbligatoria.

### REQ-HUB-019 — Due campi note per visita

- **Origine:** SRC-A, decisione 3.4.19.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Separare note interne visibili ai soli amministrativi autorizzati e istruzioni operative per operatore assegnato, sincronizzabili offline e con storico. Non inserire dati clinici.
- **Accettazione (CA-HUB-019-01):** Scrivere entrambe le note; verificare che app operatore riceva solo istruzioni e che siano accessibili offline nel proprio ambito.

### REQ-HUB-020 — Modifiche durante una visita

- **Origine:** SRC-A, decisione 3.4.20.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Durante esecuzione consentire solo note/istruzioni e stima della durata residua/fine; aggiornare ETA e proposte, distinguendo pianificato/stimato/effettivo. Non modificare risorse, servizio, domicilio o inizio reale durante attività.
- **Accettazione (CA-HUB-020-01):** Avviare visita; modificare nota e stima fine con aggiornamento ETA; tentare modifica operatore o indirizzo: negata.

### REQ-HUB-021 — Rettifica tempi effettivi

- **Origine:** SRC-A, decisione 3.4.21.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire a un amministrativo autorizzato di correggere arrivo/inizio/fine di visita completata con motivo, anteprima, conferma e validazione cronologica; conservare originale e revisione, aggiornare statistiche senza ripianificare il passato o elaborare paghe. L'operatore segnala via chat.
- **Accettazione (CA-HUB-021-01):** Correggere fine effettiva con motivo; rifiutare fine prima di inizio, preservare valori originali e verificare KPI aggiornato.

### REQ-HUB-022 — Riapertura di una visita erroneamente completata

- **Origine:** SRC-A, decisione 3.4.22.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Solo amministrativo, motivo e verifica di risorse compatibili, conferma, sync e aggiornamento ETA. Conservare inizio originale e precedente fine invalidata; una sola contabilizzazione, nessun undo automatico.
- **Accettazione (CA-HUB-022-01):** Completare erroneamente e riaprire; verificare inizio originario, precedente fine storicizzata e nuovo completamento contato una sola volta.

### REQ-HUB-023 — Visita interrotta

- **Origine:** SRC-A, decisione 3.4.23.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire stato interrotta per visita iniziata e non completata, azione operatore con causa strutturata obbligatoria (paziente, attrezzatura, operatore, ambiente, altro con nota); tempi reali, ETA, alert, storico, offline. Nessuna ripresa o recupero automatici: nuovo intervento manuale dell'amministrativo.
- **Accettazione (CA-HUB-023-01):** Interrompere visita iniziata offline con motivo; sincronizzare, avvisare hub e preservare tempi; nessuna nuova visita generata automaticamente.

### REQ-HUB-024 — Annullamento delle ricorrenze

- **Origine:** SRC-A, decisione 3.4.24.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Annullare singola occorrenza o terminare definitivamente la serie da data selezionata, con anteprima, motivo obbligatorio, approvazione; non modificare passato o già iniziate; niente sospensione/riattivazione o recupero automatico, per ricominciare nuova regola.
- **Accettazione (CA-HUB-024-01):** Terminare serie da data futura e verificare preservazione delle precedenti/iniziate; per nuova ricorrenza creare una nuova regola.

### REQ-HUB-025 — Avviso duplicati

- **Origine:** SRC-A, decisione 3.4.25.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Segnalare potenziali duplicati per stesso paziente, prestazione e giorno nella sede, escludendo annullate; mostrare esistente e consentire prosecuzione senza motivo obbligatorio. Idempotenza tecnica distinta e sempre obbligatoria.
- **Accettazione (CA-HUB-025-01):** Inserire due prestazioni identiche intenzionali: alert non bloccante; ripetere identica richiesta tecnica con stesso ID: nessun duplicato tecnico.

### REQ-HUB-026 — Disponibilità del paziente

- **Origine:** SRC-A, decisione 3.4.26.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Non creare calendario personale di indisponibilità; amministrativo verifica disponibilità e registra le finestre della richiesta e l'accordo puntuale.
- **Accettazione (CA-HUB-026-01):** Pianificare ricorrenza con finestra e verifica amministrativa; nessun calendario paziente obbligatorio.

### REQ-HUB-027 — Festività

- **Origine:** SRC-A, decisione 3.4.27.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Trattare giorni festivi secondo turni e risorse effettivamente disponibili, senza divieto o regola speciale automatica.
- **Accettazione (CA-HUB-027-01):** Con turno e mezzo disponibili in giorno festivo, ottenere slot; senza disponibilità, nessuno slot.

### REQ-HUB-028 — Orario puntuale concordato

- **Origine:** SRC-A, decisione 3.4.28.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Dopo verifica col paziente confermare orario puntuale; finestra iniziale è vincolo di ricerca. Modifica dell'accordo richiede nuova verifica del paziente e approvazione. ETA distinta; ritardo urgente previsto entro soglia secondo CON-01, con verifica dei pazienti interessati, senza alterare automaticamente l'accordo.
- **Accettazione (CA-HUB-028-01):** Confermare orario A; aggiornare ETA a B senza riscrivere A; tentare modifica dell'accordo senza verifica amministrativa col paziente: non confermabile.

### REQ-HUB-029 — Nessun archivio pazienti attivi/inattivi

- **Origine:** SRC-A, decisione 3.4.29.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Non aggiungere classificazione o flusso di archiviazione pazienti attivi/inattivi; mantenere anagrafica minima e procedure di conservazione e cancellazione autorizzata.
- **Accettazione (CA-HUB-029-01):** Verificare assenza di stato operativo attivo/inattivo obbligatorio e possibilità di applicare regole di conservazione.

### REQ-HUB-030 — Modifica del domicilio

- **Origine:** SRC-A, decisione 3.4.30.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire modifica ordinaria dell'anagrafica, senza flusso dedicato né ripianificazione automatica delle future confermate; modificare individualmente le visite interessate e conservare indirizzo storico. Proposte operatore secondo 3.2.12.
- **Accettazione (CA-HUB-030-01):** Cambiare domicilio anagrafico; verificare indirizzo storico e confermate non riscritte; modifica di visita futura passa da verifica assistita.

### REQ-HUB-031 — Pubblicazione immediata delle confermate

- **Origine:** SRC-A, decisione 3.4.31.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Una visita confermata compare immediatamente nell'app dell'operatore online, anche per date future; offline alla sincronizzazione, salvo blocco di eseguibilità CON-02. Nessuna pubblicazione manuale o attesa del controllo D-1; push solo in turno.
- **Accettazione (CA-HUB-031-01):** Confermare visita futura dopo le 16 e verificarne presenza online senza pubblicazione; disconnettere operatore e verificare aggiornamento al ritorno.

### REQ-HUB-032 — Trasferimento richieste tra sedi

- **Origine:** SRC-A, decisione 3.4.32.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire trasferimento manuale di richieste non confermate tra sedi della stessa azienda da amministrativo autorizzato; sede ricevente prende in carico e pianifica, senza approvazione gerarchica aggiuntiva. Tracciare; nessun trasferimento automatico/interaziendale; confermate seguono regole di modifica.
- **Accettazione (CA-HUB-032-01):** Trasferire richiesta pendente da A a B con autorizzazione e verificare storico e presa in carico; rifiutare trasferimento interaziendale o uso su confermata come se pendente.

### REQ-HUB-033 — Origine amministrativa delle richieste

- **Origine:** SRC-A, decisione 3.4.33.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Solo amministrativo crea nuove richieste di prestazioni; l'operatore può comunicare via chat, non generare una richiesta formale dall'app.
- **Accettazione (CA-HUB-033-01):** Tentare creazione dall'app operatore: non disponibile/negata; amministrativo può creare richiesta dopo comunicazione.

### REQ-HUB-034 — Controlli programmati del piano

- **Origine:** SRC-A, decisione 3.4.34.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Eseguire verifica automatica dell'intero piano il giorno precedente alle 16:00 e prima dell'inizio giornata (orario configurabile, configurabilità del primo controllo secondo 7.1.2); oltre ai controlli evento/manuali, deduplicare segnalazioni e proposte. Server opera senza amministrativo collegato; niente modifiche silenti o vincolo di pubblicazione.
- **Accettazione (CA-HUB-034-01):** Con hub chiuso simulare D-1 e pre-avvio; verificare controlli, alert e proposte persistenti senza alterazione delle confermate o ritardo pubblicazione.

## 3.5 — App Android

### REQ-APP-001 — Home agenda e navigazione app

- **Origine:** SRC-A, decisione 3.5.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Home con agenda giornaliera e prossima visita evidenziata; dock persistente Agenda, Mappa, Checklist, Chat, Profilo, secondo prototipo approvato. Dettagli visuali HCM-09.
- **Accettazione (CA-APP-001-01):** Aprire app con visite assegnate; verificare prossima visita evidente e accesso alle cinque sezioni dal dock.

### REQ-APP-002 — Dettaglio visita e azioni operative

- **Origine:** SRC-A, decisione 3.5.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Scheda a scorrimento strutturata con data/stato/orario/paziente/ID/prestazione/durata, indirizzo/piano/ascensore/telefono/parcheggio/accesso, mappa e stima tragitto, checklist pertinente, risorse e istruzioni. Azioni navigazione facoltativa, conferma arrivo, inizio, fine; non eseguita/interrotta secondo stato; niente partenza manuale. Stato/ETA/checklist e azione principale aggiornati.
- **Accettazione (CA-APP-002-01):** Aprire visita e verificare informazioni e istruzioni autorizzate; registrare arrivo-inizio-fine, verificare ordine; consentire alternativa non eseguita o interruzione pertinente.

### REQ-APP-003 — Agenda multiorizzonte

- **Origine:** SRC-A, decisione 3.5.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Agenda giornaliera, settimanale e mensile con selezione data, filtri e ricerca paziente/prestazione/stato, passato e futuro assegnati, sola lettura per pianificazione e cache offline autorizzata.
- **Accettazione (CA-APP-003-01):** Cambiare vista e cercare una visita assegnata futura; verificarne consultazione offline se sincronizzata e impossibilità di cambiare appuntamento dall'agenda.

### REQ-APP-004 — Mappa operatore

- **Origine:** SRC-A, decisione 3.5.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Mappa Google reale con posizione locale autorizzata, sede, visite giornaliere e percorso pianificato, selezione data, filtri per stato, legenda, distanza/tempo stimati, ritorno, lista cronologica e dettaglio/navigazione esterna. Non mostrare posizione colleghi o riordinare automaticamente il piano.
- **Accettazione (CA-APP-004-01):** Aprire mappa per giorno selezionato; verificare marker, percorso, legenda, riepilogo, collegamento navigazione e assenza posizione colleghi.

### REQ-APP-005 — Checklist giornaliera unificata

- **Origine:** SRC-A, decisione 3.5.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Combinare dotazione standard persistente per operatore ed extra dinamici da visite confermate/catalogo/override; deduplicare, registrare spunte giornaliere disponibile/non disponibile, alert mancanze. Dettaglio visita mostra sola lettura; nuovi extra aggiornano lista conservando spunte esistenti. Niente inventario o cancellazione automatica.
- **Accettazione (CA-APP-005-01):** Spuntare dotazione e aggiungere visita con extra; verificare nuova voce senza perdita delle spunte, una sola voce per attrezzatura duplicata e alert per mancanza.

### REQ-APP-006 — Profilo operatore

- **Origine:** SRC-A, decisione 3.5.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Mostrare nome, ID, qualifiche, sede principale/corrente e assegnazione temporanea, turni odierni e settimanali/mensili, sicurezza/privacy/info app/logout. Niente veicolo assegnato nel profilo, statistiche o modifica autonoma dati lavorativi.
- **Accettazione (CA-APP-006-01):** Aprire profilo durante trasferimento; verificare sedi e turni aggiornati, assenza statistiche e modifica qualifiche o veicolo.

### REQ-APP-007 — Segnalazione imprevisti

- **Origine:** SRC-A, decisione 3.5.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire segnalazione generale con categoria e nota facoltativa, alert hub e sincronizzazione offline. Il contatto diretto con amministrazione avviene secondo prassi aziendale fuori dal modulo telefonia; nessuna ripianificazione automatica.
- **Accettazione (CA-APP-007-01):** Inviare segnalazione offline, riconnettere e verificare notifica hub una sola volta; non avviare chiamata né modificare piano.

### REQ-APP-008 — Centro notifiche app

- **Origine:** SRC-A, decisione 3.5.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Campanella e indicatore non letti nell'header, categorie, urgenti in evidenza, collegamenti al contesto e cache offline; push solo in turno.
- **Accettazione (CA-APP-008-01):** Ricevere notifiche ordinarie/urgenti e verificarne ordine, deep link e conteggio, anche consultando quelle già sincronizzate offline.

### REQ-APP-009 — Indicatore visita modificata

- **Origine:** SRC-A, decisione 3.5.9.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Mostrare badge temporaneo fino all'apertura del dettaglio aggiornato; una nuova modifica lo riattiva. App espone dati correnti, non storico prima/dopo.
- **Accettazione (CA-APP-009-01):** Modificare visita, aprire dettaglio e verificare scomparsa badge; modificarla nuovamente e verificare riapparizione.

### REQ-APP-010 — Indicazione sincronizzazione

- **Origine:** SRC-A, decisione 3.5.10.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Mostrare banner offline e indicatore per attività in attesa; sincronizzazione automatica persistente e deduplicata, conflitti segnalati; nessun centro sync dedicato o comando manuale obbligatorio.
- **Accettazione (CA-APP-010-01):** Registrare evento offline, verificare badge pendente, poi ritorno online e rimozione dopo conferma server; in conflitto non sovrascrivere silenziosamente.

### REQ-APP-011 — Accesso persistente Android

- **Origine:** SRC-A, decisione 3.5.11.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Login persistente con biometria nativa locale facoltativa, senza conservare biometria lato HomeCare; scadenza di sicurezza/offline e revoca come 6.1.3–7, nessun tracciamento GPS smartphone fuori turno.
- **Accettazione (CA-APP-011-01):** Riavviare app con sessione valida e biometria facoltativa; revocare sessione e verificare blocco quando noto; nessun flusso GPS continuo.

### REQ-APP-012 — Nessun riepilogo statistico operatore

- **Origine:** SRC-A, decisione 3.5.12.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Non implementare contatori di produttività, riepilogo giornaliero, progress report o statistiche di fine turno per l'operatore; agenda e mappa sono sufficienti.
- **Accettazione (CA-APP-012-01):** Verificare che profilo e home non presentino indicatori individuali di performance o riepilogo statistico di fine turno.

## 4.1 — Ottimizzazione e pianificazione

### REQ-OPT-001 — Ottimizzazione gerarchica

- **Origine:** SRC-A, decisione 4.1.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Adottare obiettivi lessicografici con vincoli duri sempre soddisfatti per nuove conferme; niente unico punteggio che compensi violazioni. Amministrativo approva le modifiche sostanziali.
- **Accettazione (CA-OPT-001-01):** Confrontare soluzione economica ma non fattibile con una fattibile; escludere la prima; a parità di fattibilità rispettare gerarchia di 4.1.3.

### REQ-OPT-002 — Gerarchia originaria (superata)

- **Origine:** SRC-A, decisione 4.1.2.
- **Stato:** Superato — solo tracciabilità.
- **Comportamento e vincoli:** La scelta iniziale sull'ordinamento degli obiettivi è sostituita da 4.1.3; non implementare una seconda gerarchia. Voce mantenuta per tracciabilità.
- **Accettazione (CA-OPT-002-01):** Verificare che ogni confronto generale richiami la gerarchia vigente 4.1.3 e non l'ordinamento originario.

### REQ-OPT-003 — Funzione obiettivo vigente

- **Origine:** SRC-A, decisione 4.1.3.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Massimizzare in ordine U (urgenze servite), N (totale visite servite), minimizzare L (costo logistico combinato) e massimizzare C (continuità). L = c_k K + c_v V + c_a A + P, con K distanza, V tempo di viaggio, A inattività e P penalità crescente per attese lunghe. Tolleranze economiche, miglioramenti significativi e stabilità del piano; non richiedere ottimo esatto né solver per casi banali. Le ricorrenze applicano CON-04, le urgenze la ricerca CON-05; coefficienti e metrica TBD HCM-06.
- **Accettazione (CA-OPT-003-01):** Due soluzioni con diversa copertura: prevale copertura secondo gerarchia, non costo inferiore. A parità di copertura, ridurre L e usare C secondo regola; verificare che una soluzione non fattibile sia esclusa e che un timeout sia classificato correttamente.

### REQ-OPT-004 — Motore adattivo unico

- **Origine:** SRC-A, decisione 4.1.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Usare un motore automatico comune con scelta interna fra euristiche, ricerca locale e solver; nessuna selezione di algoritmo da parte dell'amministrativo. Limiti temporali e validazione condivisa; classificare risultato e alternative.
- **Accettazione (CA-OPT-004-01):** Eseguire casi singolo slot e ripianificazione complessa; verificare stesso contratto funzionale e validatore, senza chiedere all'utente algoritmo da usare.

### REQ-OPT-005 — Prenotazione ordinaria e urgenze

- **Origine:** SRC-A, decisione 4.1.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Ordinaria: data richiesta, slot che rispettino viaggio precedente/nuovo/successivo, senza spostare confermate; proporre date alternative per prossimità, antecedenti future o successive. Urgente: prima slot o inserimento di operatore già sul territorio con ritardo contenuto su tutte le visite successive, poi operatore e veicolo liberi in sede per intero percorso, quindi eventuali proposte di riorganizzazione entro vincoli (CON-05). Verifica con pazienti e approvazione; nessuna modifica automatica di orario concordato. Nessun cross-tenant o violazione del turno.
- **Accettazione (CA-OPT-005-01):** Con richiesta ordinaria senza slot, proporre date vicine fattibili; con urgenza, simulare soluzione territoriale entro soglie e una fuori soglia, scartare quest'ultima e cercare alternativa, mostrando impatti e richiedendo approvazione.

### REQ-OPT-006 — Ammissibilità del ritardo urgente

- **Origine:** SRC-A, decisione 4.1.6.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Valutare ritardo per visita, somma, numero di visite impattate, assorbimento nei buchi, condizioni geografiche, risorse sede e fine turno; massimo assoluto configurabile inderogabile e regola deterministica. Nessuno straordinario pianificato. Soglie e coefficienti TBD.
- **Accettazione (CA-OPT-006-01):** Simulare due scenari con stesso ritardo urgente iniziale ma diverso impatto residuo; verificare applicazione della regola approvata a tutte le visite, scarto fuori massimo e rispetto rientro.

### REQ-OPT-007 — Buffer tempi di percorrenza

- **Origine:** SRC-A, decisione 4.1.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Prevedere buffer proporzionale sui tempi viaggio con minimo/massimo e attivazione configurabili; valori da calibrare, nessun valore illustrativo già definitivo. Applicare nei controlli di fattibilità in modo consistente.
- **Accettazione (CA-OPT-007-01):** Per viaggi brevi/lunghi verificare applicazione dei limiti del buffer configurato e che il buffer possa essere escluso solo secondo la configurazione autorizzata; ricontrollare fattibilità.

### REQ-OPT-008 — Griglia degli slot

- **Origine:** SRC-A, decisione 4.1.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Proporre inizi su griglia di 15 minuti, arrotondando in avanti e rivalidando; non arrotondare durate, tempi di viaggio, ETA o tempi effettivi. Applicazione anche alle urgenze salvo eccezione successivamente autorizzata (nessuna eccezione vigente).
- **Accettazione (CA-OPT-008-01):** Con primo istante fattibile 10:07, proporre 10:15 se ancora fattibile; non proporre 10:15 se viola prossimo impegno; mantenere tempi reali non arrotondati.

### REQ-OPT-009 — Scelta risorse a parità di slot

- **Origine:** SRC-A, decisione 4.1.9.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Per lo stesso orario ordinario scegliere il candidato fattibile a minimo costo incrementale L, senza bilanciamento del carico, senza tolleranza generale e senza riordino di appuntamenti; spareggi esatti TBD. Ricorrenze e urgenze seguono regole specifiche.
- **Accettazione (CA-OPT-009-01):** Con due operatori fattibili allo stesso orario e costi incrementali differenti, selezionare il meno costoso nel caso ordinario non ricorrente; scartare candidato non fattibile.

### REQ-OPT-010 — Presentazione degli slot

- **Origine:** SRC-A, decisione 4.1.10.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Mostrare inizialmente cinque migliori slot unici per orario, classificati per costo incrementale nella data richiesta, a parità di costo per orario cronologico; alternative di data per vicinanza, possibilità di vedere altri slot. L'amministrativo sceglie e il server rivalida. Nessun punteggio matematico obbligatorio nell'interfaccia.
- **Accettazione (CA-OPT-010-01):** Con più di cinque slot, visualizzare i cinque migliori, consentire altri risultati; a ogni orario associare la migliore risorsa fattibile secondo la regola e rivalidare alla scelta.

### REQ-OPT-011 — Continuità nelle ricorrenze

- **Origine:** SRC-A, decisione 4.1.11.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Favorire lo stesso operatore per le visite ricorrenti, non lo stesso orario, entro tolleranza economica specifica CON-04. Non ridurre copertura o violare vincoli; riusare i controlli giornalieri, senza solver globale settimanale obbligatorio. Tolleranza e metrica TBD.
- **Accettazione (CA-OPT-011-01):** Confrontare due programmi a uguale copertura, uno più continuo entro soglia e uno meno continuo; favorire il primo. Se il primo eccede soglia o viola vincoli, non privilegiarlo per sola continuità.

### REQ-OPT-012 — Orizzonti di pianificazione

- **Origine:** SRC-A, decisione 4.1.12.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Ricorrenza con opzione frequenza, numero/periodo; pianificare tutte le occorrenze per cui esistono turni, lasciare residue pendenti e proporle dopo nuove disponibilità/importazione. Conferma amministrativa. Sette giorni è orizzonte di ottimizzazione generale, non limite di prenotazione; niente conferme su turni ignoti.
- **Accettazione (CA-OPT-012-01):** Richiesta a 30 giorni con turni noti: consentire pianificazione oltre sette giorni; senza turni per ultima settimana mantenerla pendente e proporla dopo importazione.

### REQ-OPT-013 — Tempi di viaggio e Google Maps

- **Origine:** SRC-A, decisione 4.1.13.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Usare Google Routes con traffico predittivo per tratte rilevanti e orario partenza atteso, dopo filtraggio risorse; chiamate selettive per costo/necessità, nessun modello traffico proprietario o provider secondario v1. Mappa Android con SDK Google Maps e navigazione esterna tramite collegamento; niente Navigation SDK o presunta ETA live restituita dal navigatore. ETA da piano/GPS veicolare autorizzato/eventi/consultazioni selettive. Termini, privacy e costi da verificare.
- **Accettazione (CA-OPT-013-01):** Con provider simulato verificare richieste su tratte filtrate, dati minimi senza nominativi e uso di orario atteso; navigazione esterna funziona senza attribuire al navigatore dati live non forniti; app mostra mappa e stime corrette.

### REQ-OPT-014 — Trigger selettivi di ripianificazione

- **Origine:** SRC-A, decisione 4.1.14.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Usare evento, impatto, tolleranza e richiesta manuale: ritardo assorbito aggiorna ETA senza solver, ritardo contenuto segnala senza ricalcolo complesso; rischio significativo/risorse/vincoli produce verifica locale e fino a tre proposte, chiamate selettive e dedup. Segnalare anche piccolo ritardo se manca orario concordato. Amministrativo verifica pazienti e approva; nessuna modifica silente.
- **Accettazione (CA-OPT-014-01):** Simulare ritardo assorbito, mancato orario lieve e rischio di violazione turno; verificare rispettivamente aggiornamento, alert e proposta locale quando fattibile, senza trigger ripetuti equivalenti.

### REQ-OPT-015 — Tempi massimi e classificazione esiti

- **Origine:** SRC-A, decisione 4.1.15.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Limiti differenziati e arresto anticipato per soluzione sufficientemente buona; validatore indipendente. Distinguere soluzione ottima, fattibile, infattibilità provata, timeout con/senza soluzione, errore. Un timeout senza incumbent non prova infattibilità. Tempi esemplificativi non definitivi, da benchmark.
- **Accettazione (CA-OPT-015-01):** Forzare timeout con soluzione valida e senza soluzione; restituire rispettivamente fattibile e ricerca inconclusa, senza etichettare quest'ultima come impossibilità provata.

### REQ-OPT-016 — Indisponibilità dei servizi esterni

- **Origine:** SRC-A, decisione 4.1.16.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Se provider viaggio non disponibile, riusare soltanto dati ancora validi e riutilizzabili secondo condizioni applicabili; se insufficienti bloccare la nuova conferma interessata, lasciare pendente, avvisare e ritentare con log. Conservare confermate e altre funzioni; nessun fallback a tempi manuali inventati o secondo provider v1.
- **Accettazione (CA-OPT-016-01):** Simulare errore provider con cache valida e senza dati validi; nel secondo caso nessuna nuova conferma non verificata, confermate preservate e alert/retry.

## 5.1 — Reporting e statistiche

### REQ-REP-001 — Dashboard direzionale delle statistiche

- **Origine:** SRC-A, decisione 5.1.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Riservare statistiche alla Direzione/Admin, non delegabili. Dashboard separata con KPI predefiniti, grafici/tabelle interattivi, filtri, confronti periodo, layout modificabile, configurazioni personali ed export. Nessuna formula libera o BI esterna obbligatoria.
- **Accettazione (CA-REP-001-01):** Accedere come Direzione e personalizzare dashboard; tentare accesso statistiche via UI/API come amministrativo anche con eccezioni: negato; dashboard operativa ordinaria resta disponibile.

### REQ-REP-002 — Indicatori sulle visite

- **Origine:** SRC-A, decisione 5.1.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Fornire richieste, pianificate, completate, annullate, interrotte, non eseguite, completamento, puntualità, ritardo, durata/scostamento, soddisfacimento domanda, attesa, urgenze, continuità e motivi; filtri, confronto ed export. Nessuna qualità clinica o previsione; denominatori e unità HCM-11.
- **Accettazione (CA-REP-002-01):** Su dataset sintetico con tutti gli esiti, verificare conteggi distinti e indicatori contro dizionario KPI; nessuna classificazione di qualità clinica.

### REQ-REP-003 — Indicatori logistici

- **Origine:** SRC-A, decisione 5.1.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Distanze, tempi viaggio/inattività escluse pause, ritorni in sede, rapporto viaggio/servizio, pianificato vs effettivo, costo per visita e parametri €/km; metriche GPS veicolari solo se lecite, dati mancanti marcati, nessuna ricostruzione fittizia o extra chiamate Google a fini statistici, nessuna simulazione.
- **Accettazione (CA-REP-003-01):** Calcolare KPI con pause e GPS mancante; escludere pause dall'inattività, distinguere stimato/effettivo e segnalare mancante senza richieste aggiuntive al provider.

### REQ-REP-004 — Indicatori di utilizzo risorse

- **Origine:** SRC-A, decisione 5.1.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Disponibilità, impegno, residuo, utilizzo, carico e saturazione per qualifica, uso veicoli, pianificato vs effettivo e trend; evitare doppio conteggio degli operatori multiqualifica. Nessuna classifica individuale o simulazione assunzioni.
- **Accettazione (CA-REP-004-01):** Con operatore multiqualifica e turno di prova, verificare totale ore non duplicato; controllare attribuzione per qualifica secondo dizionario e assenza ranking dipendenti.

### REQ-REP-005 — Indicatori economici diretti

- **Origine:** SRC-A, decisione 5.1.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Stimare costi di personale, viaggio, inattività e prestazione, ricavo unitario facoltativo e margine diretto assoluto/percentuale per servizio; costo orario per qualifica ed eventuale individuale, €/km, confronto. Nessuna contabilità, paghe, fatturazione, budget o centri di costo avanzati.
- **Accettazione (CA-REP-005-01):** Configurare costo orario e chilometrico e ricavo; calcolare costo/margine stimato su dati prova, indicare margine non calcolabile se ricavo manca, senza generare scritture contabili.

### REQ-REP-006 — Statistiche multisede

- **Origine:** SRC-A, decisione 5.1.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Direzione può selezionare una, più o tutte le sedi della stessa azienda, confrontare e approfondire, esportare e salvare viste; aggregare numeratori/denominatori, evitare doppio conteggio trasferiti. Nessun aggregato tra aziende.
- **Accettazione (CA-REP-006-01):** Con operatore trasferito e KPI su due sedi, aggregare correttamente e impedire selezione di un'altra azienda; verificare rapporto ponderato anziché media impropria delle percentuali.

### REQ-REP-007 — Report manuali riusabili

- **Origine:** SRC-A, decisione 5.1.7.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Generare report direzionali su richiesta con configurazioni riusabili di KPI, periodo, sedi, formato PDF/XLSX/CSV. Nessuna schedulazione, archivio funzionale permanente o invio email automatico.
- **Accettazione (CA-REP-007-01):** Salvare modello, generare report per due periodi ed esportare; non avviare produzione automatica periodica o invio email.

### REQ-REP-008 — Esclusione obiettivi di performance

- **Origine:** SRC-A, decisione 5.1.8.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Nessun modulo obiettivi, target, soglie di performance del personale o valutazione; soglie tecniche/operative restano distinte.
- **Accettazione (CA-REP-008-01):** Verificare assenza di assegnazione obiettivi a operatori e giudizi di performance; mantenere alert operativi su conflitti.

### REQ-REP-009 — Elaborazione su richiesta

- **Origine:** SRC-A, decisione 5.1.9.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Statistiche on demand, indici/cache temporanea valida, lavori pesanti asincroni e limitati; pianificazione/urgenze prioritarie. Conservare parametri economici storici pertinenti; niente ricalcolo continuo o chiamate Google aggiuntive e infrastruttura dedicata non giustificata.
- **Accettazione (CA-REP-009-01):** Avviare report pesante contemporaneamente a urgenza: verificare precedenza operativa e limite concorrenza; cambiare parametro economico e verificare corretta attribuzione storica.

## 6.1 — Sicurezza e protezione dei dati

### REQ-SEC-001 — RBAC e permessi individuali

- **Origine:** SRC-A, decisione 6.1.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Tre ruoli tenant: Direzione/Admin, Amministrativo e Operatore, con eccezioni individuali entro limiti di ruolo e ambito. Solo Direzione concede/revoca eccezioni; statistiche e audit sicurezza non delegabili. Nessun ruolo/gruppo custom o delega temporanea; gestore piattaforma separato (7.1.1).
- **Accettazione (CA-SEC-001-01):** Verificare matrice dei permessi su API/UI, tentativo auto-escalation negato, revoca effettiva e impossibilità di delegare statistiche.

### REQ-SEC-002 — Gestione account e risorse umane operative

- **Origine:** SRC-A, decisione 6.1.2.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Creazione manuale con password temporanea a scadenza, consegna sicura e cambio al primo accesso; stati in attesa, attivo, sospeso, disattivato. Amministrativo gestisce integralmente operatori (anagrafica, qualifiche, sede, turni, trasferimenti, dotazioni, account/reset/stato/storico) e account amministrativi ordinari nel proprio ambito, senza autorizzazione direzionale caso per caso. Direzione gestisce anche account direzionali e permessi; no auto-escalation. Sospensione revoca sessioni e segnala visite impattate. Nessun invito email o integrazione HR massiva/attivazione schedulata.
- **Accettazione (CA-SEC-002-01):** Come amministrativo creare/modificare operatore e amministrativo ordinario autorizzati, tentare creazione direzionale e modifica permessi: negate; sospendere operatore con visite e verificare revoca e proposta di gestione.

### REQ-SEC-003 — Autenticazione

- **Origine:** SRC-A, decisione 6.1.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Username/password e 2FA TOTP facoltativa per tutti i ruoli; biometria Android locale facoltativa distinta. Password robuste con verifica debole/compromessa, hash sicuro, rate limiting, HTTPS, audit; niente cambio periodico arbitrario salvo necessità di sicurezza. Rischi e configurazione tecnica da validare.
- **Accettazione (CA-SEC-003-01):** Testare login con 2FA attiva e disattiva, password debole rifiutata, ripetuti tentativi limitati e audit senza credenziali in chiaro; biometria non sostituisce TOTP server.

### REQ-SEC-004 — Sessioni persistenti

- **Origine:** SRC-A, decisione 6.1.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Web e Android mantengono sessione valida alla chiusura/riapertura, senza timeout di inattività come logout ordinario; limite massimo di sicurezza, offline finito e revoca obbligatoria. Nessun login quotidiano o pannello durata; raccomandare blocco workstation. Presenza operativa chat distinta dall'autenticazione.
- **Accettazione (CA-SEC-004-01):** Chiudere e riaprire browser con sessione valida, verificare accesso; alla scadenza massima o revoca richiedere autenticazione. Inattività chat non termina da sola la sessione.

### REQ-SEC-005 — Recupero accesso

- **Origine:** SRC-A, decisione 6.1.5.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Recupero autonomo con email univoca verificata e link temporaneo monouso, oppure reset manuale autorizzato dopo verifica identità con password temporanea e cambio obbligatorio. Direzione gestisce tutti i ruoli tenant, amministrativo operatori e amministrativi ordinari in scope. Revocare sessioni, audit, non riattivare sospesi, nessuna lettura password o enumerazione utenti. Email reset non aggira 2FA; reset 2FA manuale verificato. Provider, durata e recupero ultimo direzionale TBD.
- **Accettazione (CA-SEC-005-01):** Usare link una volta, ripeterlo: rifiuto; reset account sospeso non lo riattiva; con TOTP attiva email reset non bypassa secondo fattore; reset fuori ambito negato.

### REQ-SEC-006 — Sessioni simultanee

- **Origine:** SRC-A, decisione 6.1.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire più sessioni per ruolo senza limite numerico prestabilito né autorizzazione preventiva. Lista proprie sessioni con tipo/OS/ultima attività/corrente, revoca singola o tutte le altre; amministrativo gestisce sessioni operatori/amministrativi ordinari autorizzati, Direzione tutte del tenant. Idempotenza e conflitti multi-dispositivo; nessuna scelta singola sorgente GPS smartphone.
- **Accettazione (CA-SEC-006-01):** Accedere da più dispositivi, revocare uno senza interrompere gli altri e verificare aggiornamento; ripetere evento offline da due dispositivi senza duplicare esecuzione.

### REQ-SEC-007 — Protezione locale Android e cancellazione remota

- **Origine:** SRC-A, decisione 6.1.7.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Cifrare cache minima con chiavi protette Android Keystore, dati ufficiali server. Blocco schermo obbligatorio, versioni supportate e rilevamento compromissioni per quanto possibile, escludere backup personali, offline limitato, biometria facoltativa, niente MDM. Direzione/amministrativo autorizzato può cancellare dati HomeCare sul dispositivo operatore quando raggiungibile; non tocca dati server o personali, possibili dati pendenti non recuperabili, avvertire. Regole di preservazione e limiti tecnici TBD.
- **Accettazione (CA-SEC-007-01):** Testare cache cifrata e blocco schermo, revocare/cancellare dispositivo online e offline; al reconnect applicare, verificare dati server intatti e indicazione del rischio su attività non sincronizzate.

### REQ-SEC-008 — Conservazione, cancellazione e anonimizzazione

- **Origine:** SRC-A, decisione 6.1.8.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Politiche centralizzate per categoria, finalità, obblighi e blocchi di conservazione legittimi; nessuna configurazione arbitraria da utenti. Automatizzare scadenze autorizzate fuori percorso critico, trattenere originali se obbligatori, anonimizzare realmente/aggregare statistiche utili e rimuovere originali quando non necessari. Statistiche anonime direzionali, audit, nessuno storage separato imposto. Periodi, backup e liceità TBD prima produzione.
- **Accettazione (CA-SEC-008-01):** Con record scaduto, uno vincolato e uno utile per aggregato anonimo, verificare rispettivamente cancellazione, conservazione e anonimizzazione non reversibile secondo regola validata; audit senza copie inutili.

### REQ-SEC-009 — Audit di sicurezza

- **Origine:** SRC-A, decisione 6.1.9.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Audit centralizzato protetto distinto da storico operativo, accessibile solo Direzione, con ricerca/filtri e avvisi deterministici per accessi negati ripetuti, cross-tenant, esportazioni anomale e alterazioni permessi. Tracciare login, insuccessi, accessi ai dati, export, account, permessi, sessioni e interventi pertinenti; niente password/token o payload personali superflui. Nessuna AI comportamentale/SOC esterno o report periodico; soglie e retention TBD.
- **Accettazione (CA-SEC-009-01):** Simulare accesso cross-tenant e cambio permesso; generare evento protetto e alert Direzione; amministrativo non consulta audit, log non contiene credenziali.

### REQ-SEC-010 — Geolocalizzazione veicolare

- **Origine:** SRC-A, decisione 6.1.10.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** GPS hardware 4G/SIM per veicolo, backend via servizio Traccar candidato, posizione associata al piano, mappa hub ed ETA. Nessun GPS continuo smartphone; GPS locale per navigazione/prossimità autorizzate. Nessuno storico completo degli spostamenti, sovrascrivere posizioni e conservare solo metriche lecite. Frequenza, pause, fuori turno, conservazione presso tracker/servizio e costi TBD; valutazione GDPR/DPIA e art. 4 L. 300/1970 e adempimenti applicabili prima attivazione reale.
- **Accettazione (CA-SEC-010-01):** Con sorgente simulata verificare posizione e timestamp, assenza raccolta telefonica continua e assenza storico completo anche nel servizio intermedio; non abilitare monitoraggio reale prima della verifica e autorizzazione applicabili.

### REQ-SEC-011 — Strumenti GDPR delegabili

- **Origine:** SRC-A, decisione 6.1.11.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Strumenti per ricerca dati personali, export, rettifica, limitazione, cancellazione quando lecita e anonimizzazione; conferme sensibili e audit, protezione terzi, rispetto retention. Direzione può concedere a singoli amministrativi l'intera autorizzazione GDPR entro sedi autorizzate, revocabile, senza approvazione caso per caso; solo Direzione concede/revoca. Nessun nuovo ruolo, registro richieste, scadenziario, portale o comunicazione automatica; procedure aziendali esterne per identità e valutazione.
- **Accettazione (CA-SEC-011-01):** Delegare autorizzazione, eseguire operazione lecita su dati in scope e verificare audit; tentare dati fuori sede, cancellazione in legal hold o uso dopo revoca: negati.

### REQ-SEC-012 — Risposta agli incidenti

- **Origine:** SRC-A, decisione 6.1.12.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Blocchi automatici per minacce tecniche certe (token invalido, accesso non autorizzato, rate limit); anomalie incerte generano avvisi e valutazione umana. Sospensione precauzionale, revoca o wipe da autorizzati; Direzione supervisione, amministrativo gestione account/dispositivi in scope, operatore segnalazioni e proprie sessioni. Nessun registro incidenti dedicato o notifiche automatiche autorità/interessati; valutazioni e documentazione legale esterne.
- **Accettazione (CA-SEC-012-01):** Simulare accesso invalido: blocco; export anomalo incerto: alert senza sospensione arbitraria; dispositivo perso: revoca/wipe autorizzati e audit.

### REQ-SEC-013 — Backup e ripristino

- **Origine:** SRC-A, decisione 6.1.13.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Backup completi giornalieri più incrementali/PITR, cifrati, isolati, monitorati, con alert e test periodici di ripristino e piano DR. Includere DB, file, configurazioni, audit e componenti necessari; ripristino solo tecnico autorizzato, nessun pulsante hub o HA/failover iniziale. App offline mantiene dati validi e si riconcilia dopo ripristino; non reintrodurre dati lecitamente cancellati. RPO 5 min/RTO 2 h obiettivi preliminari, frequenze/retention/geografia da validare.
- **Accettazione (CA-SEC-013-01):** Simulare perdita e ripristino in staging con DB e allegati coerenti; misurare RPO/RTO, riconciliare coda offline e impedire riapparizione dei dati cancellati; allertare per backup fallito.

### REQ-SEC-014 — Cifratura e segreti

- **Origine:** SRC-A, decisione 6.1.14.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Cifratura in transito e a riposo DB/file/backup, gestione nativa cloud con KMS controllato dall'organizzazione, rotazione/audit e gestione segreti; hash password robusto, Keystore Android, IAM minimo privilegio e recupero chiavi. Niente crittografia proprietaria o chiave per tenant obbligatoria v1; cifratura applicativa selettiva se giustificata da rischio/DPIA. Provider/rotazione TBD.
- **Accettazione (CA-SEC-014-01):** Verificare connessioni cifrate e storage protetto, accessi KMS autorizzati e recupero documentato; nessun segreto in repository/log; rotazione senza perdita dei dati.

### REQ-SEC-015 — Verifiche di sicurezza e rilascio

- **Origine:** SRC-A, decisione 6.1.15.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Test automatizzati codice, dipendenze, segreti, vulnerabilità, API e isolamento; penetration test indipendente prima produzione e periodico, ambienti separati con dati sintetici o realmente anonimizzati. Approvazione tecnica, vulnerabilità critiche irrisolte bloccano release, patch prioritarie e rollback compatibile. Niente SOC avanzato; strumenti, frequenze e SLA TBD.
- **Accettazione (CA-SEC-015-01):** Inserire vulnerabilità critica o test isolamento fallito in pipeline: impedire rilascio; verificare evidenze pentest e dati non produttivi in staging.

### REQ-SEC-016 — Localizzazione dati e servizi esterni

- **Origine:** SRC-A, decisione 6.1.16.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Infrastruttura centrale e backup nello SEE, Italia non obbligatoria; servizi internazionali esterni ammissibili solo con basi/contratti/salvaguardie trasferimento, controllo subfornitori e minimizzazione. Nessuna regione per tenant; provider rimandato. Google riceve solo dati necessari a mappe/routing, niente nominativi o prestazioni.
- **Accettazione (CA-SEC-016-01):** Verificare regioni di DB e backup e payload di integrazioni; bloccare attivazione del fornitore senza verifica privacy/contrattuale pertinente.

## 7.1 — Configurazione aziendale

### REQ-CFG-001 — Attivazione delle aziende

- **Origine:** SRC-A, decisione 7.1.1.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Gestore piattaforma attiva tenant da pannello centrale, inizializza ID/isolamento/sicurezza, ruoli, parametri e primo account Direzione con consegna sicura; onboarding aziendale riusa configurazione ordinaria. Nessun accesso automatico del gestore ai dati operativi tenant, niente signup pubblico o gestione abbonamenti iniziale; attivazione senza modifica codice.
- **Accettazione (CA-CFG-001-01):** Attivare due aziende da pannello e verificare isolamento, credenziali iniziali sicure e assenza di accesso del gestore ai dati operativi senza autorizzazione distinta.

### REQ-CFG-002 — Parametri azienda e sede

- **Origine:** SRC-A, decisione 7.1.2.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Impostazioni predefinite aziendali ereditate dalle sedi, override per singolo parametro e reset, validazione e storico. Parametri: buffer viaggio, soglia ritorno intermedio, tolleranza ritardi, massimo urgente, GPS obsoleto, orari verifiche, preparazione veicolo e retry pendenti; valori numerici TBD. Nessun parametro per singolo operatore o modifica vincoli duri/sicurezza. Nessuna simulazione preventiva; controlli ordinari dopo modifica senza cambiare confermate.
- **Accettazione (CA-CFG-002-01):** Modificare parametro aziendale, verificare ereditarietà e override sede, reset e storico; accettare modifica valida senza simulazione preventiva, segnalando eventuali conflitti al normale controllo.

### REQ-CFG-003 — Delega configurazione

- **Origine:** SRC-A, decisione 7.1.3.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Direzione concede deleghe individuali per configurazione aziendale e/o sedi autorizzate; amministrativo delegato opera autonomamente. Non delegabili politica sicurezza, concessione/revoca deleghe, statistiche e audit sicurezza. Nessun ruolo nuovo o permessi per singolo parametro; audit e protezione confermate.
- **Accettazione (CA-CFG-003-01):** Delegare amministrativo a configurare sede A, negare sede B e concessione di delega a terzi; revocare e verificare blocco.

### REQ-CFG-004 — Configurazione guidata

- **Origine:** SRC-A, decisione 7.1.4.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Fornire valori iniziali, validazione, descrizioni, range consigliati, avvisi, reset, conferma e storico. Nessuna simulazione preventiva d'impatto o auto-ottimizzazione; verifica ordinaria dopo cambio. Calibrare valori in test.
- **Accettazione (CA-CFG-004-01):** Inserire valore fuori range consentito: rifiuto; confermare valido, verificare storico e reset, senza suggerire automaticamente nuovo parametro da una simulazione.

### REQ-CFG-005 — Personalizzazione del marchio

- **Origine:** SRC-A, decisione 7.1.5.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Consentire nome e logo azienda in hub e Android, mantenendo stile e marchio HomeCare comuni, singolo codice/app; nessun white label o dominio per azienda iniziale.
- **Accettazione (CA-CFG-005-01):** Configurare loghi diversi per due aziende e verificare visualizzazione corretta senza modifica di codice o palette separata.

### REQ-CFG-006 — Prodotto unico completo

- **Origine:** SRC-A, decisione 7.1.6.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Tutte le aziende ricevono l'intero prodotto approvato; nessun modulo disattivabile commercialmente, feature flag per tenant, livelli premium. Modularità interna ammessa; prerequisiti legali e hardware possono impedire attivazione reale del GPS senza eliminare capacità dal software.
- **Accettazione (CA-CFG-006-01):** Attivare due tenant con medesime funzioni; nessun pannello per disabilitare moduli commercialmente, mantenendo blocco GPS non autorizzato.

### REQ-CFG-007 — Cataloghi qualifiche e risorse

- **Origine:** SRC-A, decisione 7.1.7.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Fornire catalogo aziendale standard estendibile con aggiunta/rinomina/disattivazione/riattivazione, ID permanenti, dipendenze evidenziate e storico, comune alle sedi della stessa azienda. Niente gerarchia, equivalenze, esperienza o compatibilità veicolo avanzata. Cataloghi prestazioni e attrezzature seguono specifiche; elenco iniziale TBD.
- **Accettazione (CA-CFG-007-01):** Rinominare e disattivare qualifica in uso; verificare ID e storico preservati, dipendenze visibili e nessuna nuova assegnazione incompatibile.

### REQ-CFG-008 — Importazione Excel configurabile

- **Origine:** SRC-A, decisione 7.1.8.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Template standard scaricabile e formati propri, mapping manuale riusabile multiplo per azienda; supportare formati per righe e calendario, settimana/mese, turni spezzati/pausa, anteprima e validazione bloccante errori. Conferma esplicita, prevalenza ultimo file nell'ambito coperto, conflitti segnalati e proposte senza modifica confermate. Modello interno comune a futura API, niente parser universale AI; formati/codici/matching dettagliati TBD.
- **Accettazione (CA-CFG-008-01):** Mappare due formati e riusare mapping; bloccare import con errore, confermare import valida e verificare prevalenza, storico e gestione conflitto.

### REQ-CFG-009 — Disattivazione azienda

- **Origine:** SRC-A, decisione 7.1.9.
- **Stato:** Consolidato da riepilogo.
- **Comportamento e vincoli:** Comando raro di attivazione/disattivazione azienda riservato al gestore piattaforma in impostazioni avanzate, con conferma esplicita, motivo e audit. Disabilitare accessi e processi operativi, mantenere dati secondo retention; nessun workflow di cessazione dedicato. Offline soggetto a limiti CON-06 e continuità sicura.
- **Accettazione (CA-CFG-009-01):** Disattivare tenant in test: accessi online e job bloccati, dati preservati, altri tenant attivi; verificare revoca al reconnect e audit, poi riattivazione autorizzata.

### REQ-CFG-010 — Onboarding guidato

- **Origine:** SRC-A, decisione 7.1.10.
- **Stato:** Consolidato / dettagli TBD.
- **Comportamento e vincoli:** Wizard al primo accesso Direzione per azienda, sedi, qualifiche, operatori, veicoli, prestazioni, turni, parametri, verifica readiness e avvio. Salvataggio avanzamento/ripresa, default e riuso schermate standard, verifica backend, senza approvazione aggiuntiva gestore; scompare al completamento. Minimi e granularità attivazione TBD.
- **Accettazione (CA-CFG-010-01):** Interrompere wizard e riprendere; impedire avvio con prerequisiti mancanti secondo regole definite; completare e verificare passaggio all'interfaccia ordinaria.

## 8.1 — Vincoli architetturali e di rilascio (allegato normativo)

### REQ-ARC-001 — Architettura a monolite modulare e worker

- **Origine:** SRC-A, decisione 8.1.1.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Backend monolitico modulare, worker di calcolo e job separati, code e PostgreSQL, scalabilità indipendente e limiti risorse. Niente microservizi generalizzati/Kubernetes; priorità urgente e rivalidazione. Specifica tecnica HCM-05.
- **Accettazione (CA-ARC-001-01):** Verificare che un lavoro pesante non blocchi API e che worker possa essere scalato indipendentemente; conferme rivalidate sul DB.

### REQ-ARC-002 — Stack backend

- **Origine:** SRC-A, decisione 8.1.2.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Python/FastAPI REST/OpenAPI e worker Python, PostgreSQL, I/O asincrono ove appropriato. Pydantic/SQLAlchemy/Alembic/Uvicorn/Pytest e librerie dati candidati, non versioni o pacchetti tutti definitivi.
- **Accettazione (CA-ARC-002-01):** Verificare contratto OpenAPI, API e worker testabili e accesso DB coerente; registrare versioni validate in HCM-05/HCM-08.

### REQ-ARC-003 — Stack hub

- **Origine:** SRC-A, decisione 8.1.3.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** React con TypeScript e Vite SPA, design system riusabile, tipi da OpenAPI, lazy loading, backend autoritativo; niente SSR obbligatorio. Librerie UI, routing, query, calendario, tabella, grafici, grid, mappe e test candidate da validare.
- **Accettazione (CA-ARC-003-01):** Compilare app di prova con tipi generati; testare caricamento e verifica backend dei permessi senza affidarsi alla sola UI.

### REQ-ARC-004 — Stack Android

- **Origine:** SRC-A, decisione 8.1.4.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** React Native/TypeScript/Expo, APK/AAB autonomi Android, mappe Google, DB locale cifrato, REST HTTPS e sync offline; native modules ammessi, cloud Expo a pagamento non obbligatorio, iOS futuro. Expo Go per demo soltanto.
- **Accettazione (CA-ARC-004-01):** Build Android installabile senza Expo Go; testare cache cifrata, navigazione e sync offline su dispositivi supportati.

### REQ-ARC-005 — Isolamento multi-tenant

- **Origine:** SRC-A, decisione 8.1.5.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** PostgreSQL condiviso con tenant_id e RLS più controlli applicativi di ruolo/sede, contesto sicuro e ruoli runtime senza bypass; isolamento anche in file, cache, job, notifiche, export. Nessun DB ibrido per tenant inizialmente; infrastruttura cloud definitiva può essere rimandata, non la sicurezza.
- **Accettazione (CA-ARC-005-01):** Eseguire test negativi cross-tenant su DB/API, code, oggetti, cache e notifiche; nessuna lettura/scrittura o fuga di dati tra aziende.

### REQ-ARC-006 — Solver e licenze

- **Origine:** SRC-A, decisione 8.1.6.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** OR-Tools CP-SAT/Routing come base, euristiche Python e HiGHS gratuito facoltativo solo se giustificato; interfaccia comune, benchmark e validatore indipendente. Nessun solver commerciale a pagamento, Gurobi o dipendenza da licenze accademiche.
- **Accettazione (CA-ARC-006-01):** Verificare esecuzione dei casi di ottimizzazione con librerie autorizzate all'uso commerciale senza licenza solver a pagamento e validatore indipendente.

### REQ-ARC-007 — Code e priorità dei job

- **Origine:** SRC-A, decisione 8.1.7.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Celery/RabbitMQ, stato autorevole job in PostgreSQL; P1 urgenze/assenze/guasti, P2 slot/ripianificazione ordinaria, P3 controlli/ricorrenze/importazioni, P4 statistiche/export. Capacità riservata urgente, equità, anti-starvation, dedup, retry, timeout, limiti e monitoraggio; casi rapidi diretti backend.
- **Accettazione (CA-ARC-007-01):** Saturare P4 in test e avviare P1; verificare servizio prioritario senza starvation indefinita, retry deduplicato e stato persistente.

### REQ-ARC-008 — Aggiornamenti in tempo reale

- **Origine:** SRC-A, decisione 8.1.8.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** REST, WebSocket e push FCM in turno, eventi RabbitMQ, transactional outbox, PostgreSQL autoritativo; catch-up REST alla riconnessione, canali autorizzati, dedup e revoche. Aggiornamenti GPS selettivi.
- **Accettazione (CA-ARC-008-01):** Interrompere WebSocket mentre si modifica piano; riconnettere e recuperare eventi mancanti senza duplicazioni; revocare scope e impedire ulteriori eventi non autorizzati.

### REQ-ARC-009 — Sincronizzazione offline-first

- **Origine:** SRC-A, decisione 8.1.9.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** DB SQLite cifrato (SQLCipher candidato), Keystore, coda persistente di eventi UUID, sync incrementale REST, versioni e idempotenza. Conflitti compatibili conciliabili, incompatibili segnalati, niente sovrascrittura silente. Ack, revoca e retention; regola CON-02 per eseguibilità.
- **Accettazione (CA-ARC-009-01):** Registrare eventi offline da più dispositivi, ripetere invii e forzare conflitti; una sola applicazione di evento idempotente, conflitti incompatibili visibili e accesso revocato al reconnect.

### REQ-ARC-010 — Storage allegati

- **Origine:** SRC-A, decisione 8.1.10.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Object storage S3 compatibile con interfaccia astratta, metadati PostgreSQL, cifratura, URL firmati, upload autorizzato, quarantena e antivirus, limiti formato/dimensione, isolamento/retention, report temporanei, OCR/indice e backup. Implementazioni/librerie candidate in HCM-05.
- **Accettazione (CA-ARC-010-01):** Caricare file valido e file di test antivirus, verificare quarantena del secondo e rifiuto di URL scaduto o non autorizzato; verificare rimozione coordinata indice/storage.

### REQ-ARC-011 — Cache selettiva

- **Origine:** SRC-A, decisione 8.1.11.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Cache UI TanStack Query, cache Python locale e indici DB; Valkey solo se benchmark lo giustifica. Invalidazione via eventi, isolamento, controlli aggiornati in conferma, fallback se cache guasta e rispetto termini provider mappe.
- **Accettazione (CA-ARC-011-01):** Con cache obsoleta dopo prenotazione concorrente, la conferma usa dati aggiornati e impedisce conflitto; guasto cache non autorizza uso di dati non validi.

### REQ-ARC-012 — Osservabilità

- **Origine:** SRC-A, decisione 8.1.12.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Stack OpenTelemetry/Prometheus/Grafana/Loki/Tempo/Alertmanager/Structlog, configurazione da dettagliare. Dashboard tecniche e alert separati per API, DB, solver, code, app, GPS, provider/costi, storage, backup e risorse; logging minimizzato, campionamento e retention limitati, asincroni.
- **Accettazione (CA-ARC-012-01):** Simulare coda bloccata e backup fallito; verificare metrica/alert e correlazione tecnica senza payload personali superflui.

### REQ-ARC-013 — Distribuzione containerizzata

- **Origine:** SRC-A, decisione 8.1.13.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Docker Compose e immagini OCI modulari, reverse proxy Nginx candidato, registry e scansione, dev/staging/prod separati, dati persistenti fuori container, worker scalabili; niente Kubernetes o obbligo Docker Desktop. App Android APK/AAB nativi.
- **Accettazione (CA-ARC-013-01):** Ricreare container staging conservando dati e scalare worker; verificare scansione immagini e ambienti separati.

### REQ-ARC-014 — Continuous Delivery controllata

- **Origine:** SRC-A, decisione 8.1.14.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Monorepo GitHub privato, Actions candidato, SemVer, test/scansione/build/staging automatici, approvazione umana per produzione, blocco test falliti, migrazioni Alembic e rollback compatibile. Gestire compatibilità Android e coda pendente; struttura repo da definire in dettaglio.
- **Accettazione (CA-ARC-014-01):** Forzare test fallito: release bloccata; con test superati richiedere approvazione umana e verificare migrazione/rollback con app precedente compatibile.

### REQ-ARC-015 — Distribuzione e aggiornamento Android

- **Origine:** SRC-A, decisione 8.1.15.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** App pubblicamente scaricabile da Google Play, accesso solo account autorizzati, AAB prod/Play App Signing, APK firmati per dev/staging/eccezioni, ID separati. Update consigliati non bloccanti, obbligatori solo sicurezza/incompatibilità; backend min version, preservare pendenti offline e consentire conclusione visita normalmente prima update. Niente MDM/updater proprietario/EAS obbligatorio.
- **Accettazione (CA-ARC-015-01):** Installare build con ID distinti e simulare update facoltativo e obbligatorio, verificando accesso autenticato e preservazione degli eventi pendenti secondo politica di sicurezza.

### REQ-ARC-016 — Adattatori integrazioni

- **Origine:** SRC-A, decisione 8.1.16.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Adattatori nel monolite, credenziali centralizzate, timeout/retry/backoff/circuit breaker, validazione/dedup/alert costi; guasti localizzati, niente marketplace o pannello provider, nessun cutoff automatico per costo. Google Maps/Routes/Geocoding, servizio GPS candidato, FCM, object storage ed email iniziali; API turnazione/PAI/clinica future.
- **Accettazione (CA-ARC-016-01):** Simulare indisponibilità e aumento costi di provider; generare alert e degradare solo funzioni interessate, senza cambio automatico fornitore o cutoff economico arbitrario.

### REQ-ARC-017 — Integrità del database

- **Origine:** SRC-A, decisione 8.1.17.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Modello relazionale normalizzato 3NF PostgreSQL, vincoli applicativi/DB e validatore; protezione intervalli risorse incl. viaggi/mezzi con vincoli e transazioni, commit atomico di piano/storico/outbox, versione ottimistica. Distinguere storico e corrente/audit, snapshot storici, niente event sourcing completo, NoSQL o motore ricerca esterno iniziali; indici/pooling/paginazione/full text e ottimizzazioni solo giustificate. Exclusion constraints non impediscono di registrare una nuova indisponibilità reale (CON-03).
- **Accettazione (CA-ARC-017-01):** Conferme concorrenti su stesso mezzo: al più una valida; import turno incompatibile conserva visita confermata e segnala non fattibilità, senza creare nuova assegnazione invalida.

### REQ-ARC-018 — Strategia algoritmica adattiva

- **Origine:** SRC-A, decisione 8.1.18.
- **Stato:** Consolidato / dettagli TBD — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Preprocessing esclude incompatibili; vincoli, funzione obiettivo e validatore comuni. Slot deterministico/incrementale, inserimento urgenze euristico, ritardi assorbiti solo ETA, ricerca locale, assenze/guasti euristiche+CP-SAT, casi complessi OR-Tools, ricorrenze costruttive selettive; niente ML o solver a pagamento, HiGHS opzionale. Classificare esiti come 4.1.15; formulazioni, tempi, thread, coefficienti e qualità minima TBD.
- **Accettazione (CA-ARC-018-01):** Eseguire benchmark riproducibili su casi semplici e complessi; verificare scelta automatica del metodo, validità indipendente e classificazione timeout/infeasibilità.

### REQ-ARC-019 — Testing e validazione

- **Origine:** SRC-A, decisione 8.1.19.
- **Stato:** Consolidato da riepilogo — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Test automatici/manuali multilivello, generatore sintetico riproducibile dev/staging senza GUI, clock simulato, scenari fattibili e non, eventi, benchmark con stessi seed, metriche copertura/costo/km/idle/vincoli/chiamate/CPU/RAM/gap se disponibile, load/stress/spike/soak e failure test. Mock provider più integrazioni reali limitate e autorizzate; UAT sintetica, dimensionamento cloud da benchmark. Obiettivi preliminari: zero violazioni hard/doppie assegnazioni/cross-tenant/perdita sync normale/vulnerabilità critiche note, p95 API 500 ms, slot 5 s, locale 15 s, giorno 60 s, RPO 5 min/RTO 2 h da validare.
- **Accettazione (CA-ARC-019-01):** Verificare suite riproducibile e evidenze per ogni classe di test; bloccare rilascio con violazioni hard o isolamento; misurare e documentare target preliminari prima di renderli definitivi.

### REQ-ARC-020 — Sviluppo per milestone

- **Origine:** SRC-A, decisione 8.1.20.
- **Stato:** Consolidato / dettagli TBD — vincolo tecnico/di processo.
- **Comportamento e vincoli:** Sviluppo ibrido guidato da dipendenze e parallelizzazione selettiva: progettazione tecnica, fondazioni, sicurezza/multitenancy, configurazione, risorse, richieste/slot, ottimizzazione avanzata, esecuzione/logistica, comunicazioni, reporting, test integrati, produzione. GitHub Issues/Projects, tracciabilità requisito→implementazione→test; DoD comprende UI/backend/DB/sicurezza/errori/test/prestazioni/docs. Agent Harness prima della progettazione tecnica di dettaglio; niente MVP funzionalmente incompleto e niente codice prima delle specifiche pertinenti. Durate e risorse TBD.
- **Accettazione (CA-ARC-020-01):** Campionare attività e verificarne dipendenze, requisito, test ed evidenze DoD; non dichiarare pronta una release con funzionalità approvate non implementate o test bloccanti aperti.

## D. Requisiti trasversali derivanti dalle riconciliazioni

Gli ID sottostanti sono conservati dalla versione precedente; completano i requisiti primari, non rappresentano 21 funzioni aggiuntive.

### REQ-SCH-001 — Orario concordato distinto

- **Origine:** SRC-B, CON-01; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 3.4.28 (REQ-HUB-028), 3.4.20 (REQ-HUB-020).
- **Comportamento e vincoli:** Conservare il riferimento concordato; aggiornarlo soltanto tramite modifica autorizzata con verifica del paziente. Una nuova ETA non lo riscrive.
- **Accettazione (CA-SCH-001-01):** Con concordato A e stima B, verificare che A rimanga tale anche dopo nuovo ETA C.

### REQ-SCH-002 — Orario stimato distinto

- **Origine:** SRC-B, CON-01; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 3.2.1 (REQ-OPS-001), 3.4.20 (REQ-HUB-020), 4.1.14 (REQ-OPT-014).
- **Comportamento e vincoli:** ETA aggiornabile automaticamente da eventi e stime, separata da concordato ed effettivo; non rappresenta una conferma.
- **Accettazione (CA-SCH-002-01):** Generare ritardo e nuova stima; concordato ed effettivo restano invariati.

### REQ-SCH-003 — Orario effettivo distinto

- **Origine:** SRC-B, CON-01; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 3.5.2 (REQ-APP-002), 3.4.21 (REQ-HUB-021), 3.4.22 (REQ-HUB-022).
- **Comportamento e vincoli:** Conservare eventi reali di arrivo/inizio/fine separati; rettifiche amministrative tracciate non derivano automaticamente dall'ETA.
- **Accettazione (CA-SCH-003-01):** Registrare eventi reali diversi dal concordato e rettificarne uno con motivo; conservare originale e revisione.

### REQ-URG-001 — Soglia di ritardo urgente

- **Origine:** SRC-B, CON-01; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 4.1.5 (REQ-OPT-005), 4.1.6 (REQ-OPT-006).
- **Comportamento e vincoli:** Ritardo previsto per urgenze ammissibile soltanto entro regola di impatto globale e massimo assoluto configurabile, rispettando turno e vincoli duri.
- **Accettazione (CA-URG-001-01):** Scartare proposta oltre massimo anche con approvazione; accettare verifica soglia per caso entro limite, ferme altre condizioni.

### REQ-URG-002 — Approvazione amministrativa del ritardo

- **Origine:** SRC-B, CON-01; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 3.4.28 (REQ-HUB-028), 4.1.5 (REQ-OPT-005), 4.1.14 (REQ-OPT-014).
- **Comportamento e vincoli:** Per proposta urgente che impatta appuntamenti occorrono verifica amministrativa dei pazienti interessati e approvazione; nessuna modifica tacita dell'orario concordato.
- **Accettazione (CA-URG-002-01):** Proposta entro soglia senza verifica/approvazione resta non operativa; oltre soglia non può essere approvata come deroga ordinaria.

### REQ-COM-001 — Verifica amministrativa dell'avvenuta comunicazione

- **Origine:** SRC-B, CON-02; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 3.2.8 (REQ-OPS-008), 3.4.3 (REQ-HUB-003).
- **Comportamento e vincoli:** In riassegnazione critica con operatore offline, evidenziare piano precedente potenzialmente ancora eseguibile; l'amministrativo accerta che il destinatario sia stato informato. Tentativo invio non equivale a verifica.
- **Accettazione (CA-COM-001-01):** Riassegnare da operatore offline; solo dopo accertamento amministrativo può proseguire il flusso di eseguibilità.

### REQ-COM-002 — Blocco di eseguibilità della nuova assegnazione

- **Origine:** SRC-B, CON-02; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 3.2.8 (REQ-OPS-008), 3.4.31 (REQ-HUB-031), 8.1.9 (REQ-ARC-009).
- **Comportamento e vincoli:** Non rendere eseguibile nuova assegnazione prima della verifica della comunicazione; pubblicazione/informazione distinta da eseguibilità. Verificare anche risorse e versioni correnti.
- **Accettazione (CA-COM-002-01):** Con vecchia assegnazione offline e nuovo operatore online, impedire esecuzione del nuovo piano prima della verifica; dopo verifica rivalidare altri vincoli.

### REQ-VIS-001 — Stato di conferma

- **Origine:** SRC-B, CON-03; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 1.3.1 (REQ-LIF-001), 3.4.6 (REQ-HUB-006).
- **Comportamento e vincoli:** Conferma amministrativa indipendente dalla fattibilità corrente; visita originariamente confermata conserva tale stato a seguito di imprevisto finché non interviene modifica autorizzata.
- **Accettazione (CA-VIS-001-01):** Import turno incompatibile non annulla automaticamente la confermata.

### REQ-VIS-002 — Fattibilità corrente

- **Origine:** SRC-B, CON-03; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 2.1.14 (REQ-STA-014), 3.1.8 (REQ-VEH-008), 4.1.14 (REQ-OPT-014).
- **Comportamento e vincoli:** Rivalutare condizioni a eventi/controlli; non fattibile per assenza, guasto o cambiamento reale genera alert e proposta ove possibile.
- **Accettazione (CA-VIS-002-01):** Rendere indisponibile mezzo e verificare stato non fattibile corrente, motivazione e alternative senza cancellazione.

### REQ-VIS-003 — Conferma e fattibilità indipendenti

- **Origine:** SRC-B, CON-03; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 3.4.6 (REQ-HUB-006), 8.1.17 (REQ-ARC-017).
- **Comportamento e vincoli:** Nessuna nuova conferma invalida; una confermata resa non fattibile da un evento resta distinta da una nuova proposta non confermata.
- **Accettazione (CA-VIS-003-01):** Eseguire nuova conferma incompatibile (blocco), poi importazione reale incompatibile con visita preesistente (registrata e segnalata).

### REQ-ECO-001 — Contesto ricorrente

- **Origine:** SRC-B, CON-04; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 1.2.3 (REQ-REQ-003), 4.1.12 (REQ-OPT-012).
- **Comportamento e vincoli:** Identificare occorrenze della regola ricorrente; usare continuità specifica soltanto nel relativo contesto.
- **Accettazione (CA-ECO-001-01):** Confrontare richiesta singola e ricorrente: la tolleranza specifica non si applica automaticamente alla singola.

### REQ-ECO-002 — Tolleranza economica per continuità

- **Origine:** SRC-B, CON-04; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 4.1.3 (REQ-OPT-003), 4.1.11 (REQ-OPT-011).
- **Comportamento e vincoli:** Nelle ricorrenze favorire continuità entro tolleranza rispetto a soluzione comparabile di costo; valore TBD, niente deroga ai vincoli/copertura.
- **Accettazione (CA-ECO-002-01):** A uguale copertura, soluzione più continua entro tolleranza è favorita; fuori tolleranza non è privilegiata per sola continuità.

### REQ-ECO-003 — Confronto e continuità

- **Origine:** SRC-B, CON-04; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 2.1.8 (REQ-STA-008), 4.1.3 (REQ-OPT-003), 4.1.11 (REQ-OPT-011).
- **Comportamento e vincoli:** Gerarchia generale costo prima di continuità, con eccezione specifica ricorrente entro tolleranza; niente obbligo di stesso orario.
- **Accettazione (CA-ECO-003-01):** Con due piani equivalenti e ricorrenti, favorire stesso operatore anche a orario differente se ammissibile.

### REQ-TER-001 — Priorità operativa territoriale

- **Origine:** SRC-B, CON-05; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 4.1.5 (REQ-OPT-005), 4.1.6 (REQ-OPT-006).
- **Comportamento e vincoli:** Per urgenze cercare prioritariamente soluzione sul territorio fattibile entro soglie; confrontare costi all'interno del livello, senza ignorare vincoli o copertura.
- **Accettazione (CA-TER-001-01):** Con una soluzione territoriale ammissibile e una in sede più economica, applicare prima il livello territoriale; caso non urgente segue ricerca ordinaria.

### REQ-TER-002 — Progressione ricerca urgente

- **Origine:** SRC-B, CON-05; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 1.3.3 (REQ-LIF-003), 4.1.5 (REQ-OPT-005).
- **Comportamento e vincoli:** Se il livello territoriale non produce soluzione ammissibile, valutare risorse libere in sede e scenari di riorganizzazione ove previsti; se nessuna soluzione, mantenere pendente e segnalare. Nessuna ricerca automatica interaziendale.
- **Accettazione (CA-TER-002-01):** Scartare tutte le soluzioni territoriali fuori soglia; passare a sede; se nessuna alternativa fattibile, mostrare motivi senza falsa conferma.

### REQ-OFF-001 — Validità offline limitata

- **Origine:** SRC-B, CON-06; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 3.5.11 (REQ-APP-011), 6.1.4 (REQ-SEC-004), 6.1.7 (REQ-SEC-007).
- **Comportamento e vincoli:** Autorizzazione offline con scadenza massima di sicurezza non indefinita; durata e gestione operazioni pendenti TBD, protezione locale obbligatoria.
- **Accettazione (CA-OFF-001-01):** Con titolo scaduto offline, impedire ulteriori accessi non autorizzati; verificare protezione della coda pendente secondo regola tecnica.

### REQ-OFF-002 — Revoca alla riconnessione

- **Origine:** SRC-B, CON-06; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 6.1.6 (REQ-SEC-006), 6.1.7 (REQ-SEC-007), 7.1.9 (REQ-CFG-009).
- **Comportamento e vincoli:** Revoche account/sessione/tenant e wipe autorizzato si applicano quando dispositivo raggiungibile. Non dichiarare revoca istantanea su dispositivo disconnesso.
- **Accettazione (CA-OFF-002-01):** Revocare durante offline e riconnettere; applicare revoca e impedire nuovi accessi, dati server preservati.

### REQ-OFF-003 — Scadenza e revoca distinte

- **Origine:** SRC-B, CON-06; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 6.1.4 (REQ-SEC-004), 6.1.6 (REQ-SEC-006).
- **Comportamento e vincoli:** Scadenza e revoca sono condizioni indipendenti; riconnessione non ripristina automaticamente un titolo scaduto o revocato.
- **Accettazione (CA-OFF-003-01):** Titolo scaduto non riattivato dal reconnect, titolo non scaduto ma revocato non accettato.

### REQ-HIS-001 — Immutabilità operativa

- **Origine:** SRC-B, CON-07; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 3.3.8 (REQ-CHT-008), 3.4.12 (REQ-HUB-012), 6.1.9 (REQ-SEC-009).
- **Comportamento e vincoli:** Utenti ordinari non alterano messaggi/storico/audit; rettifiche autorizzate aggiungono revisioni, non riscrivono storia.
- **Accettazione (CA-HIS-001-01):** Tentare modifica diretta a storico: negata; rettifica consentita produce nuovo evento.

### REQ-HIS-002 — Cancellazione lecita

- **Origine:** SRC-B, CON-07; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 6.1.8 (REQ-SEC-008), 6.1.11 (REQ-SEC-011).
- **Comportamento e vincoli:** Procedure autorizzate possono cancellare, limitare o anonimizzare quando lecito; estendere trattamento a indice, copie e ripristini secondo regole applicabili.
- **Accettazione (CA-HIS-002-01):** Richiesta lecita e autorizzata applicata secondo politica validata, tentativo ordinario o record soggetto a blocco negati.

### REQ-HIS-003 — Conservazione lecita

- **Origine:** SRC-B, CON-07; ID preservato da SRC-D.
- **Stato:** Consolidato su delega; dettagli tecnici e parametri ove indicati restano TBD.
- **Requisiti primari:** 6.1.8 (REQ-SEC-008), 6.1.13 (REQ-SEC-013).
- **Comportamento e vincoli:** Rispettare finalità, obblighi e blocchi di conservazione; immutabilità non è conservazione infinita. Periodi e gestione conflitti legali TBD.
- **Accettazione (CA-HIS-003-01):** Scadenza di dato non più necessario avvia trattamento previsto; legal hold impedisce cancellazione non consentita.

## E. Indice di tracciabilità delle 192 voci

| Origine SRC-A | ID | Titolo | Stato |
|---|---|---|---|
| 1.2.1 | REQ-REQ-001 | Anagrafica minima del paziente | Consolidato da riepilogo |
| 1.2.2 | REQ-REQ-002 | Catalogo aziendale delle prestazioni | Consolidato da riepilogo |
| 1.2.3 | REQ-REQ-003 | Prestazioni singole e ricorrenti | Consolidato da riepilogo |
| 1.2.4 | REQ-REQ-004 | Priorità operativa | Consolidato da riepilogo |
| 1.2.5 | REQ-REQ-005 | Checklist attrezzature | Consolidato da riepilogo |
| 1.2.6 | REQ-REQ-006 | Scelta della sede | Consolidato da riepilogo |
| 1.2.7 | REQ-REQ-007 | Domicilio e accesso | Consolidato da riepilogo |
| 1.2.8 | REQ-REQ-008 | Richiesta multiprestazione | Consolidato da riepilogo |
| 1.2.9 | REQ-REQ-009 | Modifiche alle visite confermate | Consolidato da riepilogo |
| 1.3.1 | REQ-LIF-001 | Ciclo di vita delle richieste | Consolidato da riepilogo |
| 1.3.2 | REQ-LIF-002 | Conferma parziale | Consolidato da riepilogo |
| 1.3.3 | REQ-LIF-003 | Alternative per richieste non pianificabili | Consolidato da riepilogo |
| 1.3.4 | REQ-LIF-004 | Riesame delle richieste pendenti | Consolidato da riepilogo |
| 1.3.5 | REQ-LIF-005 | Scadenze operative | Consolidato da riepilogo |
| 1.3.6 | REQ-LIF-006 | Notifiche multilivello | Consolidato da riepilogo |
| 1.3.7 | REQ-LIF-007 | Ruoli e autorizzazioni | Consolidato da riepilogo |
| 1.3.8 | REQ-LIF-008 | Storici separati | Consolidato da riepilogo |
| 2.1.1 | REQ-STA-001 | Qualifiche multiple | Consolidato da riepilogo |
| 2.1.2 | REQ-STA-002 | Sede principale e trasferimenti | Consolidato da riepilogo |
| 2.1.3 | REQ-STA-003 | Turni da Excel | Consolidato da riepilogo |
| 2.1.4 | REQ-STA-004 | Assenza improvvisa | Consolidato da riepilogo |
| 2.1.5 | REQ-STA-005 | Turni spezzati e pause | Consolidato da riepilogo |
| 2.1.6 | REQ-STA-006 | Straordinari e sforamenti | Consolidato da riepilogo |
| 2.1.7 | REQ-STA-007 | Abilitazione alla guida | Consolidato da riepilogo |
| 2.1.8 | REQ-STA-008 | Continuità operatore-paziente | Consolidato da riepilogo |
| 2.1.9 | REQ-STA-009 | Nessuna preferenza individuale | Consolidato da riepilogo |
| 2.1.10 | REQ-STA-010 | Sostituzione locale | Consolidato da riepilogo |
| 2.1.11 | REQ-STA-011 | Idoneità per qualifica | Consolidato da riepilogo |
| 2.1.12 | REQ-STA-012 | Fine turno anticipata | Consolidato da riepilogo |
| 2.1.13 | REQ-STA-013 | Ritardi operativi | Consolidato da riepilogo |
| 2.1.14 | REQ-STA-014 | Nuova importazione autorevole | Consolidato da riepilogo |
| 2.1.15 | REQ-STA-015 | Prevalenza dell'ultimo Excel | Consolidato da riepilogo |
| 2.1.16 | REQ-STA-016 | Fattibilità entro il turno | Consolidato da riepilogo |
| 3.1.1 | REQ-VEH-002 | Anagrafica e calendario veicoli | Consolidato da riepilogo |
| 3.1.2 | REQ-VEH-001 | Assegnazione automatica dei veicoli | Consolidato da riepilogo |
| 3.1.3 | REQ-VEH-003 | Equipaggi dinamici | Consolidato da riepilogo |
| 3.1.4 | REQ-VEH-004 | Stabilità del veicolo nel turno | Consolidato da riepilogo |
| 3.1.5 | REQ-VEH-005 | Guasto veicolo | Consolidato da riepilogo |
| 3.1.6 | REQ-VEH-006 | Attrezzature per operatore | Consolidato da riepilogo |
| 3.1.7 | REQ-VEH-007 | Riutilizzo del mezzo al rientro | Consolidato da riepilogo |
| 3.1.8 | REQ-VEH-008 | Indisponibilità manuale veicolo | Consolidato da riepilogo |
| 3.1.9 | REQ-VEH-009 | Ritardo rientro veicolo | Consolidato da riepilogo |
| 3.2.1 | REQ-OPS-001 | Aggiornamento dopo conclusione visita | Consolidato da riepilogo |
| 3.2.2 | REQ-OPS-002 | Rientri intermedi e finali | Consolidato da riepilogo |
| 3.2.3 | REQ-OPS-003 | Nessun modulo anticipo appuntamenti | Consolidato da riepilogo |
| 3.2.4 | REQ-OPS-004 | Eventi operativi (voce assorbita) | Assorbito |
| 3.2.5 | REQ-OPS-005 | Visita non eseguita | Consolidato da riepilogo |
| 3.2.6 | REQ-OPS-006 | Contatto paziente non riuscito | Consolidato da riepilogo |
| 3.2.7 | REQ-OPS-007 | Operatività offline estesa | Consolidato da riepilogo |
| 3.2.8 | REQ-OPS-008 | Piano modificato mentre operatore offline | Consolidato da riepilogo |
| 3.2.9 | REQ-OPS-009 | Posizione operativa dei veicoli | Consolidato da riepilogo |
| 3.2.10 | REQ-OPS-010 | GPS veicolare non aggiornato | Consolidato da riepilogo |
| 3.2.11 | REQ-OPS-011 | Arrivo mediante prossimità | Consolidato da riepilogo |
| 3.2.12 | REQ-OPS-012 | Correzione indirizzi proposta da operatore | Consolidato da riepilogo |
| 3.2.13 | REQ-OPS-013 | Navigazione e deviazioni stradali | Consolidato da riepilogo |
| 3.3.1 | REQ-CHT-001 | Chat testuale integrata | Consolidato da riepilogo |
| 3.3.2 | REQ-CHT-002 | Canali di sede e individuali | Consolidato da riepilogo |
| 3.3.3 | REQ-CHT-003 | Allegati in chat | Consolidato da riepilogo |
| 3.3.4 | REQ-CHT-004 | Messaggi urgenti | Consolidato da riepilogo |
| 3.3.5 | REQ-CHT-005 | Riassegnazione delle urgenze chat | Consolidato da riepilogo |
| 3.3.6 | REQ-CHT-006 | Disponibilità dell'amministrativo | Consolidato da riepilogo |
| 3.3.7 | REQ-CHT-007 | Dashboard e archivio comunicazioni | Consolidato da riepilogo |
| 3.3.8 | REQ-CHT-008 | Immutabilità dei messaggi | Consolidato da riepilogo |
| 3.3.9 | REQ-CHT-009 | Nessun collegamento chat-visita | Consolidato da riepilogo |
| 3.3.10 | REQ-CHT-010 | Annunci di sede | Consolidato da riepilogo |
| 3.3.11 | REQ-CHT-011 | Visualizzazione degli annunci | Consolidato da riepilogo |
| 3.3.12 | REQ-CHT-012 | Archiviazione degli annunci | Consolidato da riepilogo |
| 3.3.13 | REQ-CHT-013 | Push limitate al turno | Consolidato da riepilogo |
| 3.3.14 | REQ-CHT-014 | Comunicazioni durante trasferimento | Consolidato da riepilogo |
| 3.3.15 | REQ-CHT-015 | Notifiche durante visita e pausa | Consolidato da riepilogo |
| 3.3.16 | REQ-CHT-016 | Esclusione della telefonia | Consolidato da riepilogo |
| 3.3.17 | REQ-CHT-017 | Cessazione del rapporto | Consolidato da riepilogo |
| 3.3.18 | REQ-CHT-018 | Assenza temporanea e chat | Consolidato da riepilogo |
| 3.3.19 | REQ-CHT-019 | Invio affidabile | Consolidato da riepilogo |
| 3.3.20 | REQ-CHT-020 | Ricerca avanzata delle comunicazioni | Consolidato da riepilogo |
| 3.4.1 | REQ-HUB-001 | Dashboard amministrativa | Consolidato da riepilogo |
| 3.4.2 | REQ-HUB-002 | Calendario e tabella visite | Consolidato da riepilogo |
| 3.4.3 | REQ-HUB-003 | Modifica manuale assistita | Consolidato da riepilogo |
| 3.4.4 | REQ-HUB-004 | Alert contestuali | Consolidato da riepilogo |
| 3.4.5 | REQ-HUB-005 | Modifiche singole | Consolidato da riepilogo |
| 3.4.6 | REQ-HUB-006 | Nessuna visita ordinaria confermata senza risorse | Consolidato da riepilogo |
| 3.4.7 | REQ-HUB-007 | Modifica delle ricorrenze | Consolidato da riepilogo |
| 3.4.8 | REQ-HUB-008 | Cancellazione semplice | Consolidato da riepilogo |
| 3.4.9 | REQ-HUB-009 | Assegnazione manuale assistita | Consolidato da riepilogo |
| 3.4.10 | REQ-HUB-010 | Bozze personali | Consolidato da riepilogo |
| 3.4.11 | REQ-HUB-011 | Concorrenza di modifica | Consolidato da riepilogo |
| 3.4.12 | REQ-HUB-012 | Storico operativo | Consolidato da riepilogo |
| 3.4.13 | REQ-HUB-013 | Esportazioni operative | Consolidato da riepilogo |
| 3.4.14 | REQ-HUB-014 | Ricerca globale | Consolidato da riepilogo |
| 3.4.15 | REQ-HUB-015 | Viste personali salvate | Consolidato da riepilogo |
| 3.4.16 | REQ-HUB-016 | Una sede operativa alla volta | Consolidato da riepilogo |
| 3.4.17 | REQ-HUB-017 | Notifiche multisede autorizzate | Consolidato da riepilogo |
| 3.4.18 | REQ-HUB-018 | Nessun passaggio consegne dedicato | Consolidato da riepilogo |
| 3.4.19 | REQ-HUB-019 | Due campi note per visita | Consolidato da riepilogo |
| 3.4.20 | REQ-HUB-020 | Modifiche durante una visita | Consolidato da riepilogo |
| 3.4.21 | REQ-HUB-021 | Rettifica tempi effettivi | Consolidato da riepilogo |
| 3.4.22 | REQ-HUB-022 | Riapertura di una visita erroneamente completata | Consolidato da riepilogo |
| 3.4.23 | REQ-HUB-023 | Visita interrotta | Consolidato da riepilogo |
| 3.4.24 | REQ-HUB-024 | Annullamento delle ricorrenze | Consolidato da riepilogo |
| 3.4.25 | REQ-HUB-025 | Avviso duplicati | Consolidato da riepilogo |
| 3.4.26 | REQ-HUB-026 | Disponibilità del paziente | Consolidato da riepilogo |
| 3.4.27 | REQ-HUB-027 | Festività | Consolidato da riepilogo |
| 3.4.28 | REQ-HUB-028 | Orario puntuale concordato | Consolidato da riepilogo |
| 3.4.29 | REQ-HUB-029 | Nessun archivio pazienti attivi/inattivi | Consolidato da riepilogo |
| 3.4.30 | REQ-HUB-030 | Modifica del domicilio | Consolidato da riepilogo |
| 3.4.31 | REQ-HUB-031 | Pubblicazione immediata delle confermate | Consolidato da riepilogo |
| 3.4.32 | REQ-HUB-032 | Trasferimento richieste tra sedi | Consolidato da riepilogo |
| 3.4.33 | REQ-HUB-033 | Origine amministrativa delle richieste | Consolidato da riepilogo |
| 3.4.34 | REQ-HUB-034 | Controlli programmati del piano | Consolidato da riepilogo |
| 3.5.1 | REQ-APP-001 | Home agenda e navigazione app | Consolidato da riepilogo |
| 3.5.2 | REQ-APP-002 | Dettaglio visita e azioni operative | Consolidato da riepilogo |
| 3.5.3 | REQ-APP-003 | Agenda multiorizzonte | Consolidato da riepilogo |
| 3.5.4 | REQ-APP-004 | Mappa operatore | Consolidato da riepilogo |
| 3.5.5 | REQ-APP-005 | Checklist giornaliera unificata | Consolidato da riepilogo |
| 3.5.6 | REQ-APP-006 | Profilo operatore | Consolidato da riepilogo |
| 3.5.7 | REQ-APP-007 | Segnalazione imprevisti | Consolidato da riepilogo |
| 3.5.8 | REQ-APP-008 | Centro notifiche app | Consolidato da riepilogo |
| 3.5.9 | REQ-APP-009 | Indicatore visita modificata | Consolidato da riepilogo |
| 3.5.10 | REQ-APP-010 | Indicazione sincronizzazione | Consolidato da riepilogo |
| 3.5.11 | REQ-APP-011 | Accesso persistente Android | Consolidato da riepilogo |
| 3.5.12 | REQ-APP-012 | Nessun riepilogo statistico operatore | Consolidato da riepilogo |
| 4.1.1 | REQ-OPT-001 | Ottimizzazione gerarchica | Consolidato da riepilogo |
| 4.1.2 | REQ-OPT-002 | Gerarchia originaria (superata) | Superato |
| 4.1.3 | REQ-OPT-003 | Funzione obiettivo vigente | Consolidato / TBD |
| 4.1.4 | REQ-OPT-004 | Motore adattivo unico | Consolidato da riepilogo |
| 4.1.5 | REQ-OPT-005 | Prenotazione ordinaria e urgenze | Consolidato da riepilogo |
| 4.1.6 | REQ-OPT-006 | Ammissibilità del ritardo urgente | Consolidato / TBD |
| 4.1.7 | REQ-OPT-007 | Buffer tempi di percorrenza | Consolidato da riepilogo |
| 4.1.8 | REQ-OPT-008 | Griglia degli slot | Consolidato da riepilogo |
| 4.1.9 | REQ-OPT-009 | Scelta risorse a parità di slot | Consolidato / TBD |
| 4.1.10 | REQ-OPT-010 | Presentazione degli slot | Consolidato da riepilogo |
| 4.1.11 | REQ-OPT-011 | Continuità nelle ricorrenze | Consolidato / TBD |
| 4.1.12 | REQ-OPT-012 | Orizzonti di pianificazione | Consolidato da riepilogo |
| 4.1.13 | REQ-OPT-013 | Tempi di viaggio e Google Maps | Consolidato da riepilogo |
| 4.1.14 | REQ-OPT-014 | Trigger selettivi di ripianificazione | Consolidato da riepilogo |
| 4.1.15 | REQ-OPT-015 | Tempi massimi e classificazione esiti | Consolidato da riepilogo |
| 4.1.16 | REQ-OPT-016 | Indisponibilità dei servizi esterni | Consolidato da riepilogo |
| 5.1.1 | REQ-REP-001 | Dashboard direzionale delle statistiche | Consolidato da riepilogo |
| 5.1.2 | REQ-REP-002 | Indicatori sulle visite | Consolidato da riepilogo |
| 5.1.3 | REQ-REP-003 | Indicatori logistici | Consolidato da riepilogo |
| 5.1.4 | REQ-REP-004 | Indicatori di utilizzo risorse | Consolidato da riepilogo |
| 5.1.5 | REQ-REP-005 | Indicatori economici diretti | Consolidato da riepilogo |
| 5.1.6 | REQ-REP-006 | Statistiche multisede | Consolidato da riepilogo |
| 5.1.7 | REQ-REP-007 | Report manuali riusabili | Consolidato da riepilogo |
| 5.1.8 | REQ-REP-008 | Esclusione obiettivi di performance | Consolidato da riepilogo |
| 5.1.9 | REQ-REP-009 | Elaborazione su richiesta | Consolidato da riepilogo |
| 6.1.1 | REQ-SEC-001 | RBAC e permessi individuali | Consolidato da riepilogo |
| 6.1.2 | REQ-SEC-002 | Gestione account e risorse umane operative | Consolidato da riepilogo |
| 6.1.3 | REQ-SEC-003 | Autenticazione | Consolidato da riepilogo |
| 6.1.4 | REQ-SEC-004 | Sessioni persistenti | Consolidato da riepilogo |
| 6.1.5 | REQ-SEC-005 | Recupero accesso | Consolidato / TBD |
| 6.1.6 | REQ-SEC-006 | Sessioni simultanee | Consolidato da riepilogo |
| 6.1.7 | REQ-SEC-007 | Protezione locale Android e cancellazione remota | Consolidato / TBD |
| 6.1.8 | REQ-SEC-008 | Conservazione, cancellazione e anonimizzazione | Consolidato / TBD |
| 6.1.9 | REQ-SEC-009 | Audit di sicurezza | Consolidato / TBD |
| 6.1.10 | REQ-SEC-010 | Geolocalizzazione veicolare | Consolidato / TBD |
| 6.1.11 | REQ-SEC-011 | Strumenti GDPR delegabili | Consolidato da riepilogo |
| 6.1.12 | REQ-SEC-012 | Risposta agli incidenti | Consolidato da riepilogo |
| 6.1.13 | REQ-SEC-013 | Backup e ripristino | Consolidato da riepilogo |
| 6.1.14 | REQ-SEC-014 | Cifratura e segreti | Consolidato / TBD |
| 6.1.15 | REQ-SEC-015 | Verifiche di sicurezza e rilascio | Consolidato / TBD |
| 6.1.16 | REQ-SEC-016 | Localizzazione dati e servizi esterni | Consolidato da riepilogo |
| 7.1.1 | REQ-CFG-001 | Attivazione delle aziende | Consolidato da riepilogo |
| 7.1.2 | REQ-CFG-002 | Parametri azienda e sede | Consolidato / TBD |
| 7.1.3 | REQ-CFG-003 | Delega configurazione | Consolidato da riepilogo |
| 7.1.4 | REQ-CFG-004 | Configurazione guidata | Consolidato da riepilogo |
| 7.1.5 | REQ-CFG-005 | Personalizzazione del marchio | Consolidato da riepilogo |
| 7.1.6 | REQ-CFG-006 | Prodotto unico completo | Consolidato da riepilogo |
| 7.1.7 | REQ-CFG-007 | Cataloghi qualifiche e risorse | Consolidato / TBD |
| 7.1.8 | REQ-CFG-008 | Importazione Excel configurabile | Consolidato / TBD |
| 7.1.9 | REQ-CFG-009 | Disattivazione azienda | Consolidato da riepilogo |
| 7.1.10 | REQ-CFG-010 | Onboarding guidato | Consolidato / TBD |
| 8.1.1 | REQ-ARC-001 | Architettura a monolite modulare e worker | Consolidato da riepilogo |
| 8.1.2 | REQ-ARC-002 | Stack backend | Consolidato da riepilogo |
| 8.1.3 | REQ-ARC-003 | Stack hub | Consolidato da riepilogo |
| 8.1.4 | REQ-ARC-004 | Stack Android | Consolidato da riepilogo |
| 8.1.5 | REQ-ARC-005 | Isolamento multi-tenant | Consolidato da riepilogo |
| 8.1.6 | REQ-ARC-006 | Solver e licenze | Consolidato da riepilogo |
| 8.1.7 | REQ-ARC-007 | Code e priorità dei job | Consolidato da riepilogo |
| 8.1.8 | REQ-ARC-008 | Aggiornamenti in tempo reale | Consolidato da riepilogo |
| 8.1.9 | REQ-ARC-009 | Sincronizzazione offline-first | Consolidato da riepilogo |
| 8.1.10 | REQ-ARC-010 | Storage allegati | Consolidato da riepilogo |
| 8.1.11 | REQ-ARC-011 | Cache selettiva | Consolidato da riepilogo |
| 8.1.12 | REQ-ARC-012 | Osservabilità | Consolidato da riepilogo |
| 8.1.13 | REQ-ARC-013 | Distribuzione containerizzata | Consolidato da riepilogo |
| 8.1.14 | REQ-ARC-014 | Continuous Delivery controllata | Consolidato da riepilogo |
| 8.1.15 | REQ-ARC-015 | Distribuzione e aggiornamento Android | Consolidato da riepilogo |
| 8.1.16 | REQ-ARC-016 | Adattatori integrazioni | Consolidato da riepilogo |
| 8.1.17 | REQ-ARC-017 | Integrità del database | Consolidato da riepilogo |
| 8.1.18 | REQ-ARC-018 | Strategia algoritmica adattiva | Consolidato / TBD |
| 8.1.19 | REQ-ARC-019 | Testing e validazione | Consolidato da riepilogo |
| 8.1.20 | REQ-ARC-020 | Sviluppo per milestone | Consolidato / TBD |

### E.1 Matrice delle riconciliazioni

| ID | ID trasversali | Risoluzione consolidata |
|---|---|---|
| CON-01 | REQ-SCH-001, REQ-SCH-002, REQ-SCH-003, REQ-URG-001, REQ-URG-002 | Orario concordato, ETA ed effettivo separati; deroga urgente entro soglie e verifica/approvazione. |
| CON-02 | REQ-COM-001, REQ-COM-002 | Riassegnazione critica offline eseguibile soltanto dopo avvenuta comunicazione accertata. |
| CON-03 | REQ-VIS-001, REQ-VIS-002, REQ-VIS-003 | Conferma separata dalla fattibilità corrente; nessun annullamento silente per imprevisti. |
| CON-04 | REQ-ECO-001, REQ-ECO-002, REQ-ECO-003 | Tolleranza economica specifica per ricorrenze, senza violare vincoli o copertura. |
| CON-05 | REQ-TER-001, REQ-TER-002 | Ricerca urgente progressiva con priorità territorio, costo all’interno del livello. |
| CON-06 | REQ-OFF-001, REQ-OFF-002, REQ-OFF-003 | Autorizzazioni offline limitate, revoca e wipe applicati quando raggiungibile. |
| CON-07 | REQ-HIS-001, REQ-HIS-002, REQ-HIS-003 | Immutabilità ordinaria compatibile con procedure lecite di conservazione/cancellazione. |

## F. Scenari integrati di accettazione

| ID | Scenario di prova | Esito atteso | Riferimenti origine |
|---|---|---|---|
| INT-01 | Nuova richiesta ordinaria, due amministrativi confermano simultaneamente sullo stesso veicolo | Al più una conferma valida; l'altra riceve conflitto, nessuna doppia prenotazione; rientro e turni rispettati. | 3.1.2, 3.4.11, 4.1.5, 8.1.17 |
| INT-02 | Nuovo Excel riduce turno dopo conferma | Disponibilità reale aggiornata, confermata preservata e marcata non fattibile, alert e alternative, nessuna modifica silente. | 2.1.14–16, CON-03 |
| INT-03 | Urgenza sul territorio con ritardo successivo entro e oltre soglia | Entro soglia solo proposta dopo verifica impatti; oltre soglia esclusa, ricerca livello successivo; concordato invariato e approvazione/verifica pazienti obbligatorie. | 4.1.5–6, CON-01/05 |
| INT-04 | Riassegnazione di visita da operatore offline a operatore online | Avviso, eseguibilità nuova bloccata sino a comunicazione verificata, controllo versioni, sincronizzazione senza doppio evento. | 3.2.7–8, 3.4.31, CON-02 |
| INT-05 | Visita non eseguita vs interrotta | Prima propone eventuale recupero stesso giorno; seconda non genera recupero automatico. Tempi/motivi/storico distinti, conferma amministrativa. | 3.2.5–6, 3.4.23 |
| INT-06 | Ricorrenza oltre sette giorni con turno parzialmente noto | Pianificazione delle date note, residue pendenti; mantenimento operatore entro tolleranza a copertura invariata; nessuna conferma su turni ignoti. | 1.3.2, 4.1.11–12, CON-04 |
| INT-07 | Visita multidisciplinare con mezzi separati o equipaggio ricomposto | Qualifiche e numerosità simultaneamente soddisfatte, nessuna sovrapposizione, ricomposizione solo in sede. | 3.1.3–4, 2.1.16 |
| INT-08 | Interruzione rete, registrazione di arrivo/inizio/fine e allegato, reconnect e retry | Eventi persistenti e una sola applicazione per ID; allegato autorizzato; conflitti non sovrascritti. | 3.2.7, 3.3.19, 3.5.10, 8.1.9 |
| INT-09 | Trasferimento temporaneo sede e revoca sessione durante offline | Scope corrente applicato dopo sync, nessun accesso interaziendale, scadenza offline finita e revoca al reconnect. | 2.1.2, 3.3.14, 6.1.6–7, CON-06 |
| INT-10 | Cancellazione lecita di contenuto storico, indice e ripristino backup | Utente ordinario non altera; procedimento autorizzato coerente con retention; indice e restore non reintroducono dati lecitamente eliminati. | 3.3.20, 6.1.8, 6.1.11, 6.1.13, CON-07 |
| INT-11 | Amministrativo ordinario tenta statistiche, audit sicurezza e delega | Tutte negate; può gestire account ordinari in scope e strumenti GDPR solo con delega Direzione. | 5.1.1, 6.1.1–2, 6.1.9, 6.1.11 |
| INT-12 | GPS veicolare simulato si interrompe durante attività | Ultimo dato e timestamp marcati obsoleti; alert risolto a nuovo dato valido; nessun GPS continuo smartphone; uso reale subordinato a verifica applicabile. | 3.2.9–11, 6.1.10 |
| INT-13 | Provider routing non disponibile senza dati validi | Nuove conferme interessate bloccate, piano esistente e altre funzioni conservati; retry e alert, niente tempi inventati. | 4.1.13, 4.1.16, 8.1.16 |
| INT-14 | Report oneroso contemporaneo a urgenza e importazione turni | Priorità al lavoro urgente, risorse limitate per report; conferma rivalidata sui turni correnti. | 5.1.9, 8.1.7, 8.1.17 |
| INT-15 | Modifica parametri di sede, override e reset | Inheritance e audit; nessuna simulazione preventiva, controllo ordinario del piano e nessuna modifica silente. | 7.1.2–4 |
| INT-16 | Onboarding tenant A/B, test API e storage incrociati | Entrambi con prodotto completo; nessuna fuga dati per UI, API, DB, notifiche, allegati o job. | 7.1.1, 7.1.6, 7.1.10, 8.1.5 |
| INT-17 | Ripristino in staging con eventi offline pendenti | Integrità DB/file, riconciliazione pendenti, cancellazioni legittime rispettate; RPO/RTO misurati rispetto a target preliminari. | 6.1.13, 8.1.19 |

## G. Aspetti aperti e rinvii tecnici

Non sono richieste nuove decisioni funzionali immediate sulla base del materiale disponibile. Le questioni sotto restano da specificare, calibrare o verificare nei documenti indicati. Quando un dettaglio produce una modifica sostanziale delle modalità operative, dei costi, delle responsabilità o del perimetro, deve essere sottoposto all'utente. I valori esemplificativi emersi in precedenza non sono default autorizzati. L'eventuale orario fisso mezzi 8:30–18:00 o pausa di 30 minuti nelle prime ipotesi non viene trasformato in vincolo globale: nel riepilogo vigente contano disponibilità effettive e pause importate/manuali (2.1.5, 3.1.1); verificare il riferimento originale prima di introdurre un orario standard.

| ID | Oggetto | Destinazione / condizione |
|---|---|---|
| TBD-01 | Misura ritardi urgenti, soglie individuali/globali, confini e criteri di assorbimento. Il massimo assoluto non è superabile per deroga ordinaria. | HCM-03/06/14; benchmark e scenari, validazione limiti. |
| TBD-02 | Dettaglio flusso amministrativo e registrazione verifica pazienti; responsabilità già stabilita. | HCM-03/09; specificare passaggi osservabili senza creare nuovi ruoli. |
| TBD-03 | Casi di riassegnazione critica offline, destinatari e registrazione dell'avvenuta comunicazione. | HCM-03/08/09; almeno cambio operatore/assegnazione che può causare doppia visita, verificare casi limite e idempotenza. |
| TBD-04 | Matrici complete di stati/transizioni separate richiesta, visita, proposta, fattibilità, eseguibilità. | HCM-03/07/09; preservare stati e regole consolidati. |
| TBD-05 | Modellazione cause/trigger di infattibilità e conflitti, priorità e dedup. | HCM-03/06/07/08; imprevisti già definiti, dettaglio formalizzazione. |
| TBD-06 | Metrica di continuità per ricorrenze, trattamento multioperatore e conteggi. | HCM-06/11; ricorrenze e preferenza già definite. |
| TBD-07 | Coefficienti costo, penalty attesa lunga, tolleranza ricorrenze, tie-break risorse a parità esatta, stabilità e miglioramento minimo. | HCM-06/14; nessuna alterazione della gerarchia generale. |
| TBD-08 | Condizioni puntuali di avanzamento/arresto della ricerca urgente, scenari di riorganizzazione/fallback e motivazioni. | HCM-03/06; ordine territorio/sede già definito; nessun automatismo interaziendale. |
| TBD-09 | Scadenze massime sessioni web/app/offline, rinnovi, clock e durata cache. | HCM-04/07/08; analisi rischio e test continuità. |
| TBD-10 | Ordine di sync/revoca/wipe, trattamento eventi pendenti, errori, dispositivo compromesso o aggiornamento obbligatorio. | HCM-04/08/14; evitare perdita evitabile, preservare dati ufficiali e sicurezza. |
| TBD-11 | Schema dettagliato storico e audit, campi, filtri, indici, eventi e minimizzazione. | HCM-04/07; ruoli e perimetro già stabiliti. |
| TBD-12 | Modalità rettifica e procedure GDPR, delega/controlli, terzi, cancellazione e anonimizzazione tecnica. | HCM-04/07/08; verifica con responsabilità privacy. |
| TBD-13 | Liceità GPS e monitoraggio dipendenti, DPIA/adempimenti applicabili, pause/fuori turno, retention per categorie, legal hold, backup e fornitori/trasferimenti. | HCM-04/10; verifica giuridica prima di attivazione reale, nessuna dichiarazione di conformità anticipata. |
| TBD-14 | Dettaglio intervalli veicolo, disponibilità e sincronizzazione equipaggi; regola di assegnazione già ricostruita da 3.1.2. | HCM-03/06/07; il precedente dubbio di assenza totale del requisito è risolto sul riepilogo, non sulla trascrizione integrale. |
| TBD-15 | Verifica HCM-01 (precedente gap). | File recuperato e confrontato nella presente revisione; chiuso per accesso e coerenza di perimetro sul materiale disponibile. |
| TBD-16 | Recupero dello storico originario e prototipi, controllo numerazione e scelte superate. | Copertura del riepilogo 192/192 ora verificata; verifica letterale delle fonti originarie resta aperta, da HCM-12/13. |
| TBD-17 | Modello matematico, DB/API, cloud, benchmark e sicurezza sperimentale. | HCM-05–08/10/14/15; dettaglio tecnico ancora da produrre. |
| TBD-18 | Valori buffer/min/max, soglie rientro/ritardo/GPS stale, preparazione mezzo, retry e orari controlli, presenza chat. | HCM-03/06/09/14; mantenere 15 min slot, orizzonte 7 gg e controllo D-1 ore 16 come scelte riportate, con configurabilità prevista. |
| TBD-19 | GPS hardware/SIM, configurazione Traccar o implementazione candidata, frequenza, accesso/retention servizio, qualità e costi. | HCM-05/08/10, subordinato a TBD-13. |
| TBD-20 | Import Excel: formati esatti, codici operatori, matching, casi dati mancanti, mapping e confini periodo. | HCM-07/08/09/14; esempi sintetici, nessun parser universale. |
| TBD-21 | Cataloghi iniziali standard, requisiti minimi onboarding e granularità attivazione sito/azienda. | HCM-03/07/09; determinare minimi coerenti con risorse necessarie. |
| TBD-22 | Matrice permessi e scope per operazione, recupero ultimo account Direzione, provider email, link/password temporanee, 2FA, soglie audit/rate limit. | HCM-04/07/08; non modificare 2FA facoltativa o sessioni multiple senza decisione esplicita, ma evidenziare rischio in verifica sicurezza. |
| TBD-23 | Android minimo, compatibilità, Keystore/cache locale, formato allegati e limiti, OCR e policy notifiche. | HCM-05/08/09/14; prototipi da recuperare, test dispositivi reali. |
| TBD-24 | Dizionario KPI, denominatori, unità, attribuzione per qualifica/sede/periodo, stime vs effettivi, costi e margini storici. | HCM-11/14; nessun ranking individuale. |
| TBD-25 | Provider, servizi SEE, dimensionamento e costi, licenze/versioni dipendenze, termini e cache Google, sicurezza e frequenze test/backup/restore. | HCM-05/08/10/14; non dare per verificati provider o costi. |
| TBD-26 | Formulazioni, limiti differenziati dei solver, thread, quality stop, benchmark e soglie prestazioni. | HCM-06/14; target iniziali non definitivi, timeout senza soluzione non prova infattibilità. |
| TBD-27 | Roadmap esecutiva, risorse, tempi, budget, strategia CI/CD e configurazione Agent Harness. | HCM-15/16; dopo consolidamento funzionale e prima del codice. |

I TBD-01–17 mantengono gli identificativi della bozza precedente; non sono tutti nuovi problemi. TBD-18–27 aggregano dettagli che il riepilogo più completo rende espliciti. La chiusura del TBD-15 non implica approvazione della release.

## H. Decisioni sostituite e precedenze

| Riferimento | Interpretazione da non implementare | Regola vigente |
|---|---|---|
| 1.2.4 | Tre priorità più urgente | Ordinaria/urgente, due livelli. |
| 1.2.5 | Checklist separata per singola visita come unica lista o inventario | Checklist giornaliera standard + extra dinamici (3.5.5). |
| 1.2.9 | Ripianificazione/ottimizzazione obbligatoria anche per sola cancellazione | Cancellazione semplice 3.4.8, senza proposta dedicata. |
| 2.1.8 / 4.1.3 | Continuità come priorità assoluta generale | Dopo costo, con specifica tolleranza ricorrenze. |
| 3.2.9–11 / 4.1.13 / 5.1.3 / 6.1.6 | Tracciamento continuo telefono o selezione smartphone sorgente GPS | GPS del veicolo, posizione locale smartphone solo autorizzata, nessuno storico completo. |
| 3.3.1 / 3.3.16 | Chat e telefonia integrata | Chat testuale e allegati, telefonia fuori prodotto. |
| 3.4.31 / 3.4.34 | Pubblicazione ritardata fino a D-1 ore 16 o manuale | Immediata conferma/pubblicazione, controlli D-1 separati. |
| 4.1.2 / 4.1.3 | Gerarchia obiettivi iniziale non più vigente | U, N, -L, C con CON-04/05 e vincoli duri. |
| 4.1.12 | Limite di prenotazione a sette giorni | Orizzonte 7 gg solo ottimizzazione generale. |
| 7.1.2 / 7.1.4 | Simulazione preventiva obbligatoria ad ogni cambio parametro | Validazione/avvisi e normale controllo successivo. |
| CON-01–07 | Interpretazioni incompatibili riportate nella vecchia HCM-02 | Applicare requisiti trasversali sezione D. |

Non si attribuisce alle formulazioni sintetiche di questa tabella il valore di citazione letterale delle decisioni superate. Le date e opzioni originarie non disponibili restano da ricostruire in HCM-12. I dettagli delle riconciliazioni già delegate non richiedono riapprovazione se non alterano il perimetro; eventuali nuovi conflitti sostanziali devono essere esplicitati.

## I. Governance, validazione e revisioni

1. Repository Git privato come fonte ufficiale una volta costituito; mantenere versioni e ID stabili. Nessun agente AI modifica autonomamente requisiti approvati; modifiche sostanziali autorizzate e registrate in HCM-12.
2. HCM-03–HCM-16 derivano dai requisiti consolidati, non devono contraddirli. Ogni attività di sviluppo rimanda a requisito, test ed evidenza; matrice HCM-13 estende l'indice E alle implementazioni e ai test effettivi.
3. Configurare Agent Harness di Claude Code dopo consolidamento documentale e prima della progettazione tecnica di dettaglio. Le specifiche tecniche e i TBD bloccanti della funzionalità vanno definiti prima di implementarla.
4. Condizioni di rilascio: verifiche automatiche e manuali, validazione vincoli, sicurezza e separazione tenant, restore e sync, UAT con dati sintetici, verifiche legali applicabili, test e misure dei target. Nessuna attestazione di conformità o superamento test in questo documento.
5. Ogni decisione originaria recuperata successivamente deve essere confrontata con questa versione e registrata se introduce divergenze. L'assenza di un dettaglio non autorizza l'agente a inventarlo, né ad aggiungere una funzione esclusa.

| Versione | Data | Modifica |
|---|---|---|
| 1.0.0-draft | 2026-11-29 | Bozza parziale: sette riconciliazioni e requisito veicolo esemplificativo. |
| 1.0.0-draft.2 | 2026-11-29 | Rigenerazione integrale sul riepilogo delle 192 voci; confronto HCM-01, preservati 22 ID precedenti, aggiunte specifiche e criteri di accettazione, matrice e TBD aggiornati. Nessun codice prodotto. |

**Fine del documento HCM-02.**
