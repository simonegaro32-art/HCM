# HCM-12 — Registro delle decisioni progettuali

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft.2  
**Data:** 1 dicembre 2026  
**Stato:** registro consolidato sul materiale documentale disponibile; non certificazione integrale delle conversazioni né autorizzazione allo sviluppo o al rilascio.  
**Documenti di riferimento:** HCM-01–HCM-11; HCM-02 v1.0.0-draft.2 è la specifica consolidata di riferimento.  
**Destinatari:** titolare del progetto, progettisti, sviluppatori, revisori e agenti AI.

## 1. Finalità e autorità

Il registro risponde alla domanda «quale decisione è in vigore, da dove proviene, cosa è stato sostituito, cosa manca e chi può cambiare la regola?». Non è una seconda specifica funzionale indipendente: il comportamento normativo resta in HCM-02, le precedenze in HCM-03, le autorizzazioni in HCM-04; gli altri documenti dettagliano il modo di realizzarlo. HCM-13 dovrà collegare le decisioni ai requisiti, componenti, attività, casi di test e relative evidenze, senza duplicare funzionalità.

Il registro conserva i 192 riferimenti numerati disponibili, i 21 ID trasversali riferiti a sette riconciliazioni, le precedenze storiche recuperabili, le scelte di formalizzazione ingegneristica e i TBD. Gli ID delle decisioni primarie sono i riferimenti numerati preesistenti (ad es. 3.1.2); non ne viene creata una nuova numerazione che potrebbe rompere i rinvii. I nuovi identificativi `REV`, `ADR-DOC`, `GOV` e `RISK` identificano rispettivamente schede di precedenza, formalizzazioni tecniche, regole di governo e rischi documentali, non nuove decisioni aziendali. Gli ID dei requisiti sono mantenuti identici a HCM-02.

### 1.1 Fonti ed evidenza

Sono stati aperti i file effettivi HCM-01–11 disponibili nell'ambiente. Per le 192 voci l'evidenza è il testo consolidato di HCM-02, derivato a sua volta dal riepilogo delle conversazioni. Le schede in §3 riportano fedelmente il comportamento e i vincoli del requisito corrispondente; non sono trascrizioni verbatim del messaggio originario. La delega dell'utente a risolvere incongruenze non sostanziali e le risoluzioni CON-01–07 sono richiamate nella conversazione e in HCM-02 §D/E.1. Non è stato recuperato l'intero storico originario, inclusi date, alternative scartate, prototipi visivi e formulazioni letterali. Non attribuire date di approvazione, autore di un dettaglio o lettera di un'opzione quando non verificabili. Il 29 novembre è la data della registrazione documentale, non la data presunta di tutte le singole scelte.

Sono stati verificati i riferimenti meccanici tra le voci e l'indice E di HCM-02. Le altre specifiche sono state consultate nelle sezioni pertinenti per il catalogo delle formalizzazioni e degli aspetti aperti; non è stata eseguita una nuova revisione semantica integrale di ogni requisito in tutti i documenti. Le versioni delle librerie, i contratti dei provider, il diritto applicabile, i costi e i test effettivi non sono stati verificati esternamente.

### 1.2 Fotografia delle fonti

La tabella identifica i file consultati per consentire di riconoscere revisioni successive. L'hash SHA-256 identifica i byte della versione disponibile; non attesta veridicità o approvazione. I file precedenti di HCM-02 privi del suffisso draft.2 sono bozze parziali superate e non sono utilizzati come baseline.

| Documento | File consultato | SHA-256 |
|---|---|---|
| HCM-01 | `HCM-01_Visione_Obiettivi_Perimetro.md` | `4929bd830176ec267781aff9e43afed0e6ab97e7e445d30ee1df48cde46a1ab5` |
| HCM-02 | `HCM-02_Specifiche_Requisiti_Funzionali_v1.0.0-draft.2.md` | `9f9c18054d8e18d3a849249e15e0bae95867f0001bd52df1eb3b9a802f013995` |
| HCM-03 | `HCM-03_Regole_Operative_Vincoli_Aziendali.md` | `e0160956204c06b11648b231a26392724d3aabc0dbcfd7811a9dc2af68ae1f5e` |
| HCM-04 | `HCM-04_Ruoli_Autorizzazioni_Sicurezza.md` | `048321c9c4f11a96301ce4a9782ee5e44d063bb56cf703811beaa8550f730bb9` |
| HCM-05 | `HCM-05_Architettura_Tecnologica.md` | `c8180641af2cd12cb117bcaa48de6ba9f02fec9b33f902cc6b4c68a05b081ce6` |
| HCM-06 | `HCM-06_Modello_Matematico_Algoritmi.md` | `850b8c756477c3e3a85ddd0e467d530a4ceb9345508a5ce67fbfc7f68a3a61d9` |
| HCM-07 | `HCM-07_Modello_Dati_Database.md` | `0f1447874ecffe963ba1bfa2192c9ea30af2a6c51355f827f9ff529f6e8f35fe` |
| HCM-08 | `HCM-08_API_Integrazioni.md` | `c3ed9c75fb85d2c143d9355a654de836b5e1b48daae3be0f2b7288780c622e32` |
| HCM-09 | `HCM-09_Interfacce_Flussi_Utente.md` | `89e1bc4e303d3713b31ddeeed3428dab577f325a0f59acd0769b51c99dfb9f23` |
| HCM-10 | `HCM-10_Infrastruttura_Deployment.md` | `4181c040780638c5eb78eb85dc91bf780aa10d498022fb7f7d81dede3fc503d2` |
| HCM-11 | `HCM-11_Dizionario_Indicatori_Statistici.md` | `d41a63a9360fdcbf34a48e172779433252758aa5a37b218ee7b3f154da012936` |

### 1.3 Stati e regola di prevalenza

| Stato | Significato operativo |
|---|---|
| V — consolidata da riepilogo | Regola vigente nel materiale disponibile; non reinterpretare senza motivazione. |
| V/TBD — consolidata con dettagli aperti | Il comportamento è stabilito; i parametri, le modalità tecniche o la verifica indicati restano aperti. |
| ASS — assorbita | Conservare il riferimento, implementare tramite la voce prevalente. |
| SUP — superata | Conservare per storico; non implementare la scelta precedente. |
| CON — riconciliazione delegata | Regola trasversale vigente che risolve una specifica interazione; non vale come nuova funzione indipendente. |
| D — formalizzazione documentale/tecnica | Scelta derivata e motivata, non approvazione autonoma del titolare; verificare e revisionare se necessario. |
| C — candidato | Tecnologia/alternativa non ancora selezionata definitivamente; nessun acquisto o integrazione implicita. |
| TBD — aperta | Non inventare un valore di produzione o un obbligo. Chiudere con le evidenze e le autorizzazioni pertinenti. |

In caso di conflitto: rispettare le condizioni legali e di sicurezza applicabili e bloccare l'azione se non verificate; per il prodotto, prevalgono le decisioni originarie vigenti integrate dalle riconciliazioni delegate specifiche, poi i requisiti HCM-02 e le regole HCM-03/04 per il loro ambito. Una specifica tecnica o un esempio non può derogare a una decisione funzionale. Se si recupera una fonte originaria incompatibile, non scegliere silenziosamente: conservare entrambe, registrare il conflitto, valutare se è riconciliabile nella delega e aggiornare tutti i rinvii interessati. Un cambiamento sostanziale necessita dell'autorizzazione del titolare.

## 2. Quadro di copertura

| Macrosezione | Voci | Fonte normativa principale | Specifiche di dettaglio pertinenti |
|---|---:|---|---|
| 1. Richieste e ciclo di vita | 17 | HCM-02 §1 | HCM-03/07/08/09 |
| 2. Operatori e turnazione | 16 | HCM-02 §2 | HCM-03/06/07/08/09 |
| 3. Gestione operativa e interfacce | 88 | HCM-02 §3 | HCM-03/04/06/07/08/09 |
| 4. Ottimizzazione matematica | 16 | HCM-02 §4 | HCM-03/05/06/07/08 |
| 5. Reporting e statistiche | 9 | HCM-02 §5 | HCM-04/07/08/09/11 |
| 6. Sicurezza e protezione dati | 16 | HCM-02 §6 | HCM-04/05/07/08/10 |
| 7. Configurazione aziendale | 10 | HCM-02 §7 | HCM-03/04/07/08/09 |
| 8. Architettura e processo | 20 | HCM-02 §8 | HCM-05–10; HCM-14–16 da produrre |
| **Totale** | **192** | HCM-02 §E | Non sommare i 21 ID trasversali alle decisioni numerate. |

I 192 riferimenti comprendono 190 voci vigenti (incluse quelle con dettagli TBD e quelle di architettura), 1 assorbita e 1 superata. Le sette riconciliazioni sono registrate a parte. Il totale dei riferimenti REQ rimane 213; essi non equivalgono a 213 feature autonome. Le schede sono ordinate secondo il numero di decisione della fonte, non secondo priorità di sviluppo.

## 3. Registro delle 192 decisioni numerate

Ogni scheda identifica il riferimento originario riportato nel riepilogo, il requisito stabile, lo stato della fonte, e il testo vigente. Il criterio di accettazione è quello del corrispondente requisito HCM-02: HCM-12 non lo sostituisce. I riferimenti ai documenti tecnici per macrosezione sono in §2; le specifiche più puntuali sono richiamate nelle schede §6. Non sono state inventate motivazioni per le opzioni storiche non recuperate.

### 3.1 — Richieste e ciclo di vita

#### DEC 1.2.1 — Anagrafica minima del paziente

**Requisito:** `REQ-REQ-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Registrare nome, cognome, telefono e domicilio necessario alla visita; nessuna cartella clinica, diagnosi, PAI o terapia. I dati sono accessibili nel solo ambito autorizzato.

#### DEC 1.2.2 — Catalogo aziendale delle prestazioni

**Requisito:** `REQ-REQ-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire la definizione e modifica per azienda di nome, durata standard, qualifiche e numerosità necessarie, attrezzature ed eventuali extra. L'amministrativo può modificare risorse, durata e aggiungere operatori o attrezzature eccezionali per la singola visita senza alterare il catalogo; verifica eventuale approvvigionamento esternamente. Nessun inventario.

#### DEC 1.2.3 — Prestazioni singole e ricorrenti

**Requisito:** `REQ-REQ-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Acquisire richieste singole o ricorrenti; generare proposte automatiche modificabili e sottoposte a conferma amministrativa. La conferma è distinta dalla proposta.

#### DEC 1.2.4 — Priorità operativa

**Requisito:** `REQ-REQ-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Usare due priorità, ordinaria e urgente; il motore tratta le urgenze secondo 4.1.5–6, senza spostare automaticamente appuntamenti confermati. Superata l'ipotesi di tre livelli più urgente.

#### DEC 1.2.5 — Checklist attrezzature

**Requisito:** `REQ-REQ-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire all'amministrativo di definire checklist, indirizzate al personale della sede o a singoli operatori, e di ricevere esiti disponibile/non disponibile. La checklist giornaliera combina standard persistente ed extra dinamici (3.5.5); nessun magazzino.

#### DEC 1.2.6 — Scelta della sede

**Requisito:** `REQ-REQ-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Richiedere la selezione manuale della sede per ogni richiesta; non usare automaticamente risorse di altre sedi o aziende.

#### DEC 1.2.7 — Domicilio e accesso

**Requisito:** `REQ-REQ-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Memorizzare indirizzo geocodificato, telefono, eventuale referente, piano/ascensore, parcheggio, citofono e note di accesso; limitare tali informazioni alle esigenze operative e all'ambito autorizzato.

#### DEC 1.2.8 — Richiesta multiprestazione

**Requisito:** `REQ-REQ-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Una richiesta può comprendere più prestazioni, ognuna con frequenza, finestra, durata, qualifiche e attrezzature proprie. Ammettere prestazioni multidisciplinari quando necessarie, senza imporle alle ordinarie.

#### DEC 1.2.9 — Modifiche alle visite confermate

**Requisito:** `REQ-REQ-009` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Per modifiche sostanziali generare verifica e proposta locale con approvazione e storico. La cancellazione semplice libera risorse senza generare proposte di ottimizzazione (3.4.8); ETA e controlli correnti possono aggiornarsi.

#### DEC 1.3.1 — Ciclo di vita delle richieste

**Requisito:** `REQ-LIF-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Rappresentare bozza, da pianificare, in elaborazione, proposta disponibile, non pianificabile, confermata, parzialmente pianificata, in corso, completata, annullata secondo l'entità pertinente. Distinguere ciclo della richiesta da stato della visita (incluse interrotta e non eseguita); matrice esatta delle transizioni in HCM-07/HCM-09.

#### DEC 1.3.2 — Conferma parziale

**Requisito:** `REQ-LIF-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire di confermare soltanto le occorrenze fattibili e lasciare le altre pendenti; proteggere le confermate nei tentativi successivi.

#### DEC 1.3.3 — Alternative per richieste non pianificabili

**Requisito:** `REQ-LIF-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Presentare fino a tre proposte confrontabili, ove esistenti, con motivazione degli impedimenti e degli effetti; non inventare soluzioni non fattibili.

#### DEC 1.3.4 — Riesame delle richieste pendenti

**Requisito:** `REQ-LIF-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Riesaminare le richieste non pianificate tramite eventi, controllo periodico configurabile e azione manuale; trattare prima le urgenze, deduplicare elaborazioni e non confermare automaticamente.

#### DEC 1.3.5 — Scadenze operative

**Requisito:** `REQ-LIF-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Derivare scadenze da date e frequenze autorizzate; segnalare all'amministrativo le situazioni a rischio, mantenendo supervisione e senza modificare automaticamente gli appuntamenti.

#### DEC 1.3.6 — Notifiche multilivello

**Requisito:** `REQ-LIF-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Supportare notifiche centrali, contestuali e azionabili, con severità, raggruppamento, tracciabilità e distinzione letto/risolto. Non nascondere le criticità obbligatorie.

#### DEC 1.3.7 — Ruoli e autorizzazioni

**Requisito:** `REQ-LIF-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Applicare ruoli standard con eccezioni individuali autorizzate, vincoli di tenant e sede lato server; diritti direzionali esclusivi secondo 6.1.1 e 5.1.1.

#### DEC 1.3.8 — Storici separati

**Requisito:** `REQ-LIF-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Conservare uno storico operativo e un audit di sicurezza distinto, protetto e soggetto alle regole di conservazione; gli amministrativi accedono allo storico operativo autorizzato, non all'audit di sicurezza.

### 3.2 — Operatori e turnazione

#### DEC 2.1.1 — Qualifiche multiple

**Requisito:** `REQ-STA-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Associare più qualifiche a ciascun operatore; idoneità determinata dalle qualifiche richieste, senza matrice di abilità o livelli di esperienza aggiuntivi.

#### DEC 2.1.2 — Sede principale e trasferimenti

**Requisito:** `REQ-STA-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Definire sede principale e assegnazioni temporanee esclusive a sedi della stessa azienda, senza sovrapposizioni di assegnazione; applicare ambito e permessi coerenti nel periodo.

#### DEC 2.1.3 — Turni da Excel

**Requisito:** `REQ-STA-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Importare turnazione settimanale o mensile da Excel, con modifiche manuali autorizzate; predisporre futuro adattatore API senza implementarlo nella prima release.

#### DEC 2.1.4 — Assenza improvvisa

**Requisito:** `REQ-STA-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** In caso di assenza improvvisa proporre fino a tre scenari confrontabili ove fattibili, con visite impattate e verifica vincoli; approvazione amministrativa obbligatoria.

#### DEC 2.1.5 — Turni spezzati e pause

**Requisito:** `REQ-STA-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Usare gli intervalli effettivi importati, inclusi turni di mezza giornata o spezzati. Acquisire pause da Excel e consentire aggiunte manuali; niente posizionamento automatico delle pause nella prima release. Nessuna visita/viaggio pianificato in una pausa o fuori intervallo disponibile.

#### DEC 2.1.6 — Straordinari e sforamenti

**Requisito:** `REQ-STA-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Non pianificare straordinari; gli sforamenti effettivi generano anomalie, avvisi e proposte, non annullamenti automatici o alterazione dei dati reali.

#### DEC 2.1.7 — Abilitazione alla guida

**Requisito:** `REQ-STA-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Assumere, secondo la scelta di perimetro, che tutti gli operatori gestiti siano patentati e abilitati alla guida; l'azienda verifica il presupposto organizzativo. Non introdurre selezione per preferenze di guida o gestione scadenze patenti non approvata.

#### DEC 2.1.8 — Continuità operatore-paziente

**Requisito:** `REQ-STA-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Favorire la continuità come preferenza non vincolante; nella funzione generale viene dopo costo e copertura, mentre nelle ricorrenze applicare la tolleranza economica CON-04 (4.1.11).

#### DEC 2.1.9 — Nessuna preferenza individuale

**Requisito:** `REQ-STA-009` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Non modellare preferenze individuali o territoriali degli operatori; la selezione è guidata da requisiti e disponibilità. La priorità territoriale urgente è una strategia operativa, non una preferenza personale.

#### DEC 2.1.10 — Sostituzione locale

**Requisito:** `REQ-STA-010` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire sostituzione manuale assistita, con verifica locale delle visite impattate e proposta di correzione; l'amministrativo conferma.

#### DEC 2.1.11 — Idoneità per qualifica

**Requisito:** `REQ-STA-011` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Assegnare prestazioni solo a operatori che soddisfano qualifiche e numerosità richieste oltre agli altri vincoli; nessuna deroga manuale a qualifica mancante.

#### DEC 2.1.12 — Fine turno anticipata

**Requisito:** `REQ-STA-012` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire all'operatore di segnalare dall'app la fine anticipata del turno; avvisare l'hub e proporre alternative per gli impegni residui. La segnalazione non ripianifica automaticamente.

#### DEC 2.1.13 — Ritardi operativi

**Requisito:** `REQ-STA-013` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Aggiornare ETA e rilevare gli effetti dei ritardi, privilegiando il recupero sul territorio ove fattibile e senza ripetere elaborazioni equivalenti; applicare 4.1.14 per escalation e proposta.

#### DEC 2.1.14 — Nuova importazione autorevole

**Requisito:** `REQ-STA-014` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Un'importazione completa aggiorna i turni del periodo/scope coperto; evidenzia incompatibilità con le confermate e propone soluzioni senza cambiarle automaticamente (CON-03).

#### DEC 2.1.15 — Prevalenza dell'ultimo Excel

**Requisito:** `REQ-STA-015` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** L'ultimo Excel confermato prevale sulle precedenti importazioni e sulle modifiche manuali e pause nel periodo coperto, con storico. Non sovrascrivere periodi o sedi fuori ambito. Numerazione da verificare rispetto a un precedente documento urgenze.

#### DEC 2.1.16 — Fattibilità entro il turno

**Requisito:** `REQ-STA-016` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Prestazione intera, viaggi, attese e ritorno finale in sede devono rientrare negli intervalli effettivamente disponibili; nessuna visita spezzata né straordinario pianificato.

### 3.3 — Gestione operativa e interfacce

#### DEC 3.1.1 — Anagrafica e calendario veicoli

**Requisito:** `REQ-VEH-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Registrare ID/targa, sede, stato, disponibilità e periodi di manutenzione/indisponibilità. Nessun modulo scadenze assicurative o matrice avanzata di compatibilità.

#### DEC 3.1.2 — Assegnazione automatica dei veicoli

**Requisito:** `REQ-VEH-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Il pianificatore seleziona veicoli disponibili della sede, senza preassegnazione fissa agli operatori. Conferma amministrativa e verifica finale; nessuna sovrapposizione di utilizzo, inclusi viaggi e disponibilità reale.

#### DEC 3.1.3 — Equipaggi dinamici

**Requisito:** `REQ-VEH-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire equipaggi stabili o ricomposti in sede; per visite multidisciplinari rare, più professionisti possono raggiungere lo stesso domicilio con più veicoli sincronizzati. Caso ordinario un professionista/un veicolo; niente scambio equipaggio sul territorio o drop-off/pick-up. Ogni veicolo è assegnato senza sovrapposizione.

#### DEC 3.1.4 — Stabilità del veicolo nel turno

**Requisito:** `REQ-VEH-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Mantenere normalmente il mezzo assegnato nel turno; cambio solo in sede per necessità e con approvazione amministrativa.

#### DEC 3.1.5 — Guasto veicolo

**Requisito:** `REQ-VEH-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Gestire guasti con fino a tre scenari alternativi, ove disponibili, tenendo conto di mezzo immobilizzato e necessità di recupero dell'operatore; approvazione obbligatoria.

#### DEC 3.1.6 — Attrezzature per operatore

**Requisito:** `REQ-VEH-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Associare dotazioni all'operatore, verificare checklist e mancanze, consentire extra per visita; non associare inventario al mezzo né gestire quantità a magazzino.

#### DEC 3.1.7 — Riutilizzo del mezzo al rientro

**Requisito:** `REQ-VEH-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Rendere il veicolo disponibile al ritorno effettivo in sede, salvo periodo di preparazione/indisponibilità definito dall'amministrativo; evitare utilizzo prima del rientro.

#### DEC 3.1.8 — Indisponibilità manuale veicolo

**Requisito:** `REQ-VEH-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire all'amministrativo di registrare subito indisponibilità, anche conflittuale con visite confermate; alert e fino a tre scenari, senza cambio silente delle visite.

#### DEC 3.1.9 — Ritardo rientro veicolo

**Requisito:** `REQ-VEH-009` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Segnalare ritardo stimato al rientro oltre soglia configurabile; segnalare comunque qualunque conflitto effettivo anche sotto soglia e proporre alternative quando necessario.

#### DEC 3.2.1 — Aggiornamento dopo conclusione visita

**Requisito:** `REQ-OPS-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Alla registrazione di fine aggiornare ETA, valutare eventuale riordino locale e proporre miglioramenti all'amministrativo; nessuna modifica silente delle visite confermate.

#### DEC 3.2.2 — Rientri intermedi e finali

**Requisito:** `REQ-OPS-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Valutare rientro intermedio se buco supera soglia configurabile e viaggio di andata/ritorno più prossimo appuntamento lo consentono; altrimenti attesa sul territorio. Rientro finale entro turno obbligatorio; esigenze di equipaggio/attrezzatura possono imporre rientro.

#### DEC 3.2.3 — Nessun modulo anticipo appuntamenti

**Requisito:** `REQ-OPS-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Non introdurre una funzione dedicata di anticipo; rispettare la finestra utile nella ricerca e l'orario puntuale concordato dopo conferma. Qualsiasi modifica dell'accordo richiede verifica con il paziente (3.4.28).

#### DEC 3.2.4 — Eventi operativi (voce assorbita)

**Requisito:** `REQ-OPS-004` · **Stato:** ASS (Assorbito — nessuna implementazione autonoma).  
**Decisione consolidata:** Non duplicare la gestione eventi e ricalcolo: applicare 3.2.1, 3.2.5, 3.2.11, 3.5.2 e 4.1.14. Voce mantenuta per tracciabilità, senza requisito autonomo.

#### DEC 3.2.5 — Visita non eseguita

**Requisito:** `REQ-OPS-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire all'operatore di registrare mancata esecuzione con motivo strutturato e nota operativa facoltativa; avvisare l'hub, proporre recupero nello stesso giorno se fattibile, previa verifica del paziente e conferma amministrativa.

#### DEC 3.2.6 — Contatto paziente non riuscito

**Requisito:** `REQ-OPS-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Non imporre tempi di attesa, numero di telefonate o procedure minime in app; lasciare discrezionalità organizzativa all'operatore, che registra l'esito non eseguito con motivo.

#### DEC 3.2.7 — Operatività offline estesa

**Requisito:** `REQ-OPS-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Memorizzare localmente e in modo protetto agenda, indirizzi, note operative e dati di percorso necessari; consentire eventi arrivo/inizio/fine/non eseguita/interrotta, checklist e incidenti. Accodare e sincronizzare affidabilmente, deduplicare e segnalare conflitti. Nessuna ripianificazione offline o sovrascrittura silente. Applicare validità/revoca (6.1.7, CON-06).

#### DEC 3.2.8 — Piano modificato mentre operatore offline

**Requisito:** `REQ-OPS-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Evidenziare all'hub aggiornamento non consegnato, sincronizzare alla riconnessione; l'amministrativo decide se contattare fuori app. Con riassegnazione critica applicare CON-02: nuova eseguibilità solo dopo verifica comunicazione; consegna non equivale a lettura.

#### DEC 3.2.9 — Posizione operativa dei veicoli

**Requisito:** `REQ-OPS-009` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Usare GPS veicolare come sorgente per mappa ed ETA, non tracciamento continuo dello smartphone. Associare mezzo a piano operativo senza dedurre posizione certa del singolo; nessun pulsante partenza manuale. Attivazione GPS subordinata a verifiche giuridiche e privacy (6.1.10).

#### DEC 3.2.10 — GPS veicolare non aggiornato

**Requisito:** `REQ-OPS-010` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Segnalare posizione obsoleta dopo soglia configurabile; mostrare ultima posizione e relativo timestamp, non una posizione inventata. Risolvere automaticamente avviso al nuovo dato valido; operatività offline invariata.

#### DEC 3.2.11 — Arrivo mediante prossimità

**Requisito:** `REQ-OPS-011` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Con GPS locale autorizzato dello smartphone rilevare prossimità e suggerire conferma di arrivo; arrivo distinto da inizio e fine. Fallback manuale e funzionamento offline; nessuna raccolta continua del tragitto.

#### DEC 3.2.12 — Correzione indirizzi proposta da operatore

**Requisito:** `REQ-OPS-012` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire proposta di indirizzo/coordinate/pin/posizione locale e nota, anche offline; amministrativo approva/rifiuta prima di modificare anagrafica e future visite. Consentire navigazione corrente adattata, audit e isolamento.

#### DEC 3.2.13 — Navigazione e deviazioni stradali

**Requisito:** `REQ-OPS-013` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Demandare navigazione, deviazioni e chiusure a Google Maps; HomeCare gestisce ETA, alert e ripianificazione, non un navigatore proprietario né un flusso separato di segnalazione deviazioni.

#### DEC 3.3.1 — Chat testuale integrata

**Requisito:** `REQ-CHT-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Fornire chat di testo tra operatori e amministrazione, con allegati secondo 3.3.3. L'iniziale ipotesi chat+telefonia è superata da 3.3.16: nessuna gestione integrata di chiamate.

#### DEC 3.3.2 — Canali di sede e individuali

**Requisito:** `REQ-CHT-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Fornire canale condiviso con amministrativi autorizzati della sede, identificando autore, e chat individuali tra operatore e amministrativo autorizzato; storico, notifiche e coda offline. Isolamento tenant e sede.

#### DEC 3.3.3 — Allegati in chat

**Requisito:** `REQ-CHT-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Supportare testo, foto e documenti PDF, Word, Excel, con limiti configurabili di dimensione/formato, protezione, anteprima/download ove supportati, coda offline e conservazione. Non destinare a documentazione clinica.

#### DEC 3.3.4 — Messaggi urgenti

**Requisito:** `REQ-CHT-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire all'operatore di marcare urgente un messaggio; evidenziarlo e notificarlo in hub. Un amministrativo lo prende esplicitamente in carico; stati in attesa, in carico, risolto, responsabile visibile all'operatore e storico. Nessuna escalation temporale o ripianificazione automatica.

#### DEC 3.3.5 — Riassegnazione delle urgenze chat

**Requisito:** `REQ-CHT-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Se l'amministrativo responsabile termina la disponibilità, riassegnare automaticamente a un altro amministrativo disponibile e autorizzato della sede; notificare e conservare storico, consentendo correzione manuale. Se nessuno è disponibile, lasciare aperto non assegnato e segnalare; mai chiudere automaticamente.

#### DEC 3.3.6 — Disponibilità dell'amministrativo

**Requisito:** `REQ-CHT-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Determinare disponibilità per presa in carico mediante presenza/sessione attiva in hub, comando non disponibile e soglia di inattività; nessun calendario turni amministrativi. Presenza operativa distinta da scadenza login (6.1.4).

#### DEC 3.3.7 — Dashboard e archivio comunicazioni

**Requisito:** `REQ-CHT-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Offrire dashboard con urgenze aperte, conversazioni non lette o aggiornate e accesso diretto; archivio filtrabile per operatore, periodo, tipo, allegati e stato urgente.

#### DEC 3.3.8 — Immutabilità dei messaggi

**Requisito:** `REQ-CHT-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Messaggi e allegati inviati non sono modificabili o eliminabili dagli utenti; correzioni mediante nuovi messaggi. Applicare procedure autorizzate di conservazione/cancellazione e CON-07.

#### DEC 3.3.9 — Nessun collegamento chat-visita

**Requisito:** `REQ-CHT-009` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Non introdurre associazione diretta strutturata di conversazioni a visite; il canale resta comunicazione operativa generica.

#### DEC 3.3.10 — Annunci di sede

**Requisito:** `REQ-CHT-010` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Canale annunci in sola lettura per operatori assegnati alla sede, pubblicato da amministrativi autorizzati; foto/documenti, notifiche, archivio e cache offline. Nessun gruppo personalizzato o conferma manuale obbligatoria.

#### DEC 3.3.11 — Visualizzazione degli annunci

**Requisito:** `REQ-CHT-011` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Registrare automaticamente apertura di annuncio, con timestamp individuale e aggregato, sincronizzabile offline. Apertura non equivale a comprensione; nessun sollecito o attestazione manuale.

#### DEC 3.3.12 — Archiviazione degli annunci

**Requisito:** `REQ-CHT-012` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire archiviazione manuale o scadenza opzionale programmata; senza scadenza rimane attivo. Archivio distinto dalla cancellazione dei dati.

#### DEC 3.3.13 — Push limitate al turno

**Requisito:** `REQ-CHT-013` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Inviare push agli operatori esclusivamente negli intervalli di turno effettivo, anche per urgenze; fuori turno conservare messaggi e notifiche per riepilogo dei non letti al turno successivo. Pausa interna al turno trattata da 3.3.15, intervallo tra turni spezzati escluso.

#### DEC 3.3.14 — Comunicazioni durante trasferimento

**Requisito:** `REQ-CHT-014` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Durante assegnazione temporanea, accesso esclusivo alle comunicazioni della sede corrente nella medesima azienda; ripristino alla sede di origine al termine. Applicare regole backend e cache locale; mai accesso interaziendale.

#### DEC 3.3.15 — Notifiche durante visita e pausa

**Requisito:** `REQ-CHT-015` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Mantenere notifiche abilitate nell'intero turno, incluse visita e pausa interna; nessun obbligo di interrompere prestazione e nessuna interazione con telefono durante guida. Rispettare i periodi fuori turno.

#### DEC 3.3.16 — Esclusione della telefonia

**Requisito:** `REQ-CHT-016` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Nessuna gestione di chiamate, VoIP, registrazioni, dialer, rubrica telefonica integrata o log chiamate; eventuali telefonate avvengono fuori HomeCare. La visualizzazione del telefono del paziente resta dato operativo.

#### DEC 3.3.17 — Cessazione del rapporto

**Requisito:** `REQ-CHT-017` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Disattivare account, revocare sessioni e rendere inaccessibili dati offline secondo limiti tecnici; mantenere conversazioni pregresse per gli amministrativi autorizzati nei termini di conservazione. Nessun archivio separato e nessun nuovo invio all'account inattivo.

#### DEC 3.3.18 — Assenza temporanea e chat

**Requisito:** `REQ-CHT-018` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Nessun trattamento speciale della chat per assenze temporanee; amministrativi possono inviare messaggi, ma si applicano le limitazioni push fuori turno.

#### DEC 3.3.19 — Invio affidabile

**Requisito:** `REQ-CHT-019` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** In caso di errore accodare e ritentare automaticamente con persistenza, backoff e deduplicazione; segnalare errore persistente, verificare permessi e non creare escalation o sistema di ricevute avanzato.

#### DEC 3.3.20 — Ricerca avanzata delle comunicazioni

**Requisito:** `REQ-CHT-020` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Ricercare messaggi, nomi e tipi allegati, testo estratto da PDF/Word e OCR di immagini/PDF scannerizzati; indicizzare con permessi, isolamento e conservazione. Non promettere OCR perfetto.

#### DEC 3.4.1 — Dashboard amministrativa

**Requisito:** `REQ-HUB-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Dashboard per amministrativo/sede personalizzabile con riepilogo, calendario, mappa, visite, personale, veicoli e criticità; moduli spostabili, ridimensionabili, visibili/nascosti, impostazioni persistenti e aggiornamenti live. Criticità obbligatorie non occultabili.

#### DEC 3.4.2 — Calendario e tabella visite

**Requisito:** `REQ-HUB-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Sincronizzare calendario giorno/settimana e tabella visite ordinabile, filtrabile, ricercabile, configurabile; condividere date, filtri e visita selezionata.

#### DEC 3.4.3 — Modifica manuale assistita

**Requisito:** `REQ-HUB-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Permettere modifica rapida tramite pannello laterale o dettaglio, verifica vincoli, anteprima impatti e fino a tre alternative quando pertinenti, con conferma esplicita. Non forzare violazioni.

#### DEC 3.4.4 — Alert contestuali

**Requisito:** `REQ-HUB-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Mostrare criticità nel contesto operativo pertinente e nel centro notifiche esistente; nessun centro crisi separato.

#### DEC 3.4.5 — Modifiche singole

**Requisito:** `REQ-HUB-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Le modifiche manuali si applicano a singole visite, senza editor massivo; sono ammesse proposte automatiche multi-visita per eventi che lo richiedono con approvazione.

#### DEC 3.4.6 — Nessuna visita ordinaria confermata senza risorse

**Requisito:** `REQ-HUB-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Ricercare slot e assegnazioni all'inserimento; soltanto visite con risorse complete e verifica positiva possono essere confermate. Se impossibile, mantenere richiesta non pianificabile; una confermata resa non fattibile da evento è eccezione CON-03.

#### DEC 3.4.7 — Modifica delle ricorrenze

**Requisito:** `REQ-HUB-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire modifica di singola occorrenza oppure di quella selezionata e successive, con anteprima, verifica/ricalcolo e conferma; passato immutato.

#### DEC 3.4.8 — Cancellazione semplice

**Requisito:** `REQ-HUB-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Annullare una visita con motivo, conferma e storico; liberare risorse senza generare proposte di ottimizzazione dedicate. Aggiornamenti operativi ETA ammessi; annullamento della singola ricorrenza non modifica la regola.

#### DEC 3.4.9 — Assegnazione manuale assistita

**Requisito:** `REQ-HUB-009` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Dopo proposta automatica permettere modifiche manuali a operatori/veicoli compatibili, con controlli in tempo reale, anteprima e possibilità di correzione; nessuna deroga ai vincoli duri.

#### DEC 3.4.10 — Bozze personali

**Requisito:** `REQ-HUB-010` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Salvare automaticamente bozze per amministrativo e sede, recuperabili o eliminabili anche dopo logout; nessuna prenotazione delle risorse, rivalidazione alla conferma.

#### DEC 3.4.11 — Concorrenza di modifica

**Requisito:** `REQ-HUB-011` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Indicare presenza di altri amministrativi che modificano la stessa visita, mantenere bozze separate senza blocchi esclusivi; prima conferma valida prevale, seconda rivalidata tramite versione e transazione. Nessuna fusione silente.

#### DEC 3.4.12 — Storico operativo

**Requisito:** `REQ-HUB-012` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Storico per visita e centralizzato per sede, cronologico con eventi, prima/dopo, autore, data, motivo; filtri periodo, paziente, visita, operatore, veicolo, autore, tipo, sede autorizzata. Non modificabile in via ordinaria, nessun restore versioni; separato audit sicurezza.

#### DEC 3.4.13 — Esportazioni operative

**Requisito:** `REQ-HUB-013` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire export personalizzati XLSX/CSV/PDF di visite, operatori, veicoli e storico autorizzati; scelta periodo, filtri, colonne/ordine e configurazioni riusabili; no invio email o schedulazione automatica; permessi e audit.

#### DEC 3.4.14 — Ricerca globale

**Requisito:** `REQ-HUB-014` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Ricerca semplice su pazienti, visite, operatori e veicoli della sede corrente, parziale e non sensibile a maiuscole, risultati raggruppati. Nessun autocomplete, tolleranza errori o linguaggio naturale.

#### DEC 3.4.15 — Viste personali salvate

**Requisito:** `REQ-HUB-015` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Salvare viste personali per amministrativo/sede/sezione, con nome, default, date dinamiche, modifica/duplicazione/eliminazione/reset; nessuna condivisione o vista imposta aziendalmente; non occultare alert obbligatori.

#### DEC 3.4.16 — Una sede operativa alla volta

**Requisito:** `REQ-HUB-016` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Imporre selezione azienda/sede, identificazione chiara nell'header, nessuna operatività aggregata; backend verifica ambito. Le bozze restano nella sede originaria.

#### DEC 3.4.17 — Notifiche multisede autorizzate

**Requisito:** `REQ-HUB-017` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Centro notifiche mostra eventi di tutte le sedi autorizzate della medesima azienda, indicando origine, severità e filtri; il click permette cambio sede autorizzato, non concede diritti aggiuntivi.

#### DEC 3.4.18 — Nessun passaggio consegne dedicato

**Requisito:** `REQ-HUB-018` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Dashboard, chat, notifiche e attività persistenti consentono continuità amministrativa; nessun modulo handover. Bozze personali non trasferite; presa in carico urgente segue 3.3.5.

#### DEC 3.4.19 — Due campi note per visita

**Requisito:** `REQ-HUB-019` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Separare note interne visibili ai soli amministrativi autorizzati e istruzioni operative per operatore assegnato, sincronizzabili offline e con storico. Non inserire dati clinici.

#### DEC 3.4.20 — Modifiche durante una visita

**Requisito:** `REQ-HUB-020` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Durante esecuzione consentire solo note/istruzioni e stima della durata residua/fine; aggiornare ETA e proposte, distinguendo pianificato/stimato/effettivo. Non modificare risorse, servizio, domicilio o inizio reale durante attività.

#### DEC 3.4.21 — Rettifica tempi effettivi

**Requisito:** `REQ-HUB-021` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire a un amministrativo autorizzato di correggere arrivo/inizio/fine di visita completata con motivo, anteprima, conferma e validazione cronologica; conservare originale e revisione, aggiornare statistiche senza ripianificare il passato o elaborare paghe. L'operatore segnala via chat.

#### DEC 3.4.22 — Riapertura di una visita erroneamente completata

**Requisito:** `REQ-HUB-022` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Solo amministrativo, motivo e verifica di risorse compatibili, conferma, sync e aggiornamento ETA. Conservare inizio originale e precedente fine invalidata; una sola contabilizzazione, nessun undo automatico.

#### DEC 3.4.23 — Visita interrotta

**Requisito:** `REQ-HUB-023` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire stato interrotta per visita iniziata e non completata, azione operatore con causa strutturata obbligatoria (paziente, attrezzatura, operatore, ambiente, altro con nota); tempi reali, ETA, alert, storico, offline. Nessuna ripresa o recupero automatici: nuovo intervento manuale dell'amministrativo.

#### DEC 3.4.24 — Annullamento delle ricorrenze

**Requisito:** `REQ-HUB-024` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Annullare singola occorrenza o terminare definitivamente la serie da data selezionata, con anteprima, motivo obbligatorio, approvazione; non modificare passato o già iniziate; niente sospensione/riattivazione o recupero automatico, per ricominciare nuova regola.

#### DEC 3.4.25 — Avviso duplicati

**Requisito:** `REQ-HUB-025` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Segnalare potenziali duplicati per stesso paziente, prestazione e giorno nella sede, escludendo annullate; mostrare esistente e consentire prosecuzione senza motivo obbligatorio. Idempotenza tecnica distinta e sempre obbligatoria.

#### DEC 3.4.26 — Disponibilità del paziente

**Requisito:** `REQ-HUB-026` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Non creare calendario personale di indisponibilità; amministrativo verifica disponibilità e registra le finestre della richiesta e l'accordo puntuale.

#### DEC 3.4.27 — Festività

**Requisito:** `REQ-HUB-027` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Trattare giorni festivi secondo turni e risorse effettivamente disponibili, senza divieto o regola speciale automatica.

#### DEC 3.4.28 — Orario puntuale concordato

**Requisito:** `REQ-HUB-028` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Dopo verifica col paziente confermare orario puntuale; finestra iniziale è vincolo di ricerca. Modifica dell'accordo richiede nuova verifica del paziente e approvazione. ETA distinta; ritardo urgente previsto entro soglia secondo CON-01, con verifica dei pazienti interessati, senza alterare automaticamente l'accordo.

#### DEC 3.4.29 — Nessun archivio pazienti attivi/inattivi

**Requisito:** `REQ-HUB-029` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Non aggiungere classificazione o flusso di archiviazione pazienti attivi/inattivi; mantenere anagrafica minima e procedure di conservazione e cancellazione autorizzata.

#### DEC 3.4.30 — Modifica del domicilio

**Requisito:** `REQ-HUB-030` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire modifica ordinaria dell'anagrafica, senza flusso dedicato né ripianificazione automatica delle future confermate; modificare individualmente le visite interessate e conservare indirizzo storico. Proposte operatore secondo 3.2.12.

#### DEC 3.4.31 — Pubblicazione immediata delle confermate

**Requisito:** `REQ-HUB-031` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Una visita confermata compare immediatamente nell'app dell'operatore online, anche per date future; offline alla sincronizzazione, salvo blocco di eseguibilità CON-02. Nessuna pubblicazione manuale o attesa del controllo D-1; push solo in turno.

#### DEC 3.4.32 — Trasferimento richieste tra sedi

**Requisito:** `REQ-HUB-032` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire trasferimento manuale di richieste non confermate tra sedi della stessa azienda da amministrativo autorizzato; sede ricevente prende in carico e pianifica, senza approvazione gerarchica aggiuntiva. Tracciare; nessun trasferimento automatico/interaziendale; confermate seguono regole di modifica.

#### DEC 3.4.33 — Origine amministrativa delle richieste

**Requisito:** `REQ-HUB-033` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Solo amministrativo crea nuove richieste di prestazioni; l'operatore può comunicare via chat, non generare una richiesta formale dall'app.

#### DEC 3.4.34 — Controlli programmati del piano

**Requisito:** `REQ-HUB-034` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Eseguire verifica automatica dell'intero piano il giorno precedente alle 16:00 e prima dell'inizio giornata (orario configurabile, configurabilità del primo controllo secondo 7.1.2); oltre ai controlli evento/manuali, deduplicare segnalazioni e proposte. Server opera senza amministrativo collegato; niente modifiche silenti o vincolo di pubblicazione.

#### DEC 3.5.1 — Home agenda e navigazione app

**Requisito:** `REQ-APP-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Home con agenda giornaliera e prossima visita evidenziata; dock persistente Agenda, Mappa, Checklist, Chat, Profilo, secondo prototipo approvato. Dettagli visuali HCM-09.

#### DEC 3.5.2 — Dettaglio visita e azioni operative

**Requisito:** `REQ-APP-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Scheda a scorrimento strutturata con data/stato/orario/paziente/ID/prestazione/durata, indirizzo/piano/ascensore/telefono/parcheggio/accesso, mappa e stima tragitto, checklist pertinente, risorse e istruzioni. Azioni navigazione facoltativa, conferma arrivo, inizio, fine; non eseguita/interrotta secondo stato; niente partenza manuale. Stato/ETA/checklist e azione principale aggiornati.

#### DEC 3.5.3 — Agenda multiorizzonte

**Requisito:** `REQ-APP-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Agenda giornaliera, settimanale e mensile con selezione data, filtri e ricerca paziente/prestazione/stato, passato e futuro assegnati, sola lettura per pianificazione e cache offline autorizzata.

#### DEC 3.5.4 — Mappa operatore

**Requisito:** `REQ-APP-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Mappa Google reale con posizione locale autorizzata, sede, visite giornaliere e percorso pianificato, selezione data, filtri per stato, legenda, distanza/tempo stimati, ritorno, lista cronologica e dettaglio/navigazione esterna. Non mostrare posizione colleghi o riordinare automaticamente il piano.

#### DEC 3.5.5 — Checklist giornaliera unificata

**Requisito:** `REQ-APP-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Combinare dotazione standard persistente per operatore ed extra dinamici da visite confermate/catalogo/override; deduplicare, registrare spunte giornaliere disponibile/non disponibile, alert mancanze. Dettaglio visita mostra sola lettura; nuovi extra aggiornano lista conservando spunte esistenti. Niente inventario o cancellazione automatica.

#### DEC 3.5.6 — Profilo operatore

**Requisito:** `REQ-APP-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Mostrare nome, ID, qualifiche, sede principale/corrente e assegnazione temporanea, turni odierni e settimanali/mensili, sicurezza/privacy/info app/logout. Niente veicolo assegnato nel profilo, statistiche o modifica autonoma dati lavorativi.

#### DEC 3.5.7 — Segnalazione imprevisti

**Requisito:** `REQ-APP-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire segnalazione generale con categoria e nota facoltativa, alert hub e sincronizzazione offline. Il contatto diretto con amministrazione avviene secondo prassi aziendale fuori dal modulo telefonia; nessuna ripianificazione automatica.

#### DEC 3.5.8 — Centro notifiche app

**Requisito:** `REQ-APP-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Campanella e indicatore non letti nell'header, categorie, urgenti in evidenza, collegamenti al contesto e cache offline; push solo in turno.

#### DEC 3.5.9 — Indicatore visita modificata

**Requisito:** `REQ-APP-009` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Mostrare badge temporaneo fino all'apertura del dettaglio aggiornato; una nuova modifica lo riattiva. App espone dati correnti, non storico prima/dopo.

#### DEC 3.5.10 — Indicazione sincronizzazione

**Requisito:** `REQ-APP-010` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Mostrare banner offline e indicatore per attività in attesa; sincronizzazione automatica persistente e deduplicata, conflitti segnalati; nessun centro sync dedicato o comando manuale obbligatorio.

#### DEC 3.5.11 — Accesso persistente Android

**Requisito:** `REQ-APP-011` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Login persistente con biometria nativa locale facoltativa, senza conservare biometria lato HomeCare; scadenza di sicurezza/offline e revoca come 6.1.3–7, nessun tracciamento GPS smartphone fuori turno.

#### DEC 3.5.12 — Nessun riepilogo statistico operatore

**Requisito:** `REQ-APP-012` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Non implementare contatori di produttività, riepilogo giornaliero, progress report o statistiche di fine turno per l'operatore; agenda e mappa sono sufficienti.

### 3.4 — Ottimizzazione matematica

#### DEC 4.1.1 — Ottimizzazione gerarchica

**Requisito:** `REQ-OPT-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Adottare obiettivi lessicografici con vincoli duri sempre soddisfatti per nuove conferme; niente unico punteggio che compensi violazioni. Amministrativo approva le modifiche sostanziali.

#### DEC 4.1.2 — Gerarchia originaria (superata)

**Requisito:** `REQ-OPT-002` · **Stato:** SUP (Superato — solo tracciabilità).  
**Decisione consolidata:** La scelta iniziale sull'ordinamento degli obiettivi è sostituita da 4.1.3; non implementare una seconda gerarchia. Voce mantenuta per tracciabilità.

#### DEC 4.1.3 — Funzione obiettivo vigente

**Requisito:** `REQ-OPT-003` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Massimizzare in ordine U (urgenze servite), N (totale visite servite), minimizzare L (costo logistico combinato) e massimizzare C (continuità). L = c_k K + c_v V + c_a A + P, con K distanza, V tempo di viaggio, A inattività e P penalità crescente per attese lunghe. Tolleranze economiche, miglioramenti significativi e stabilità del piano; non richiedere ottimo esatto né solver per casi banali. Le ricorrenze applicano CON-04, le urgenze la ricerca CON-05; coefficienti e metrica TBD HCM-06.

#### DEC 4.1.4 — Motore adattivo unico

**Requisito:** `REQ-OPT-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Usare un motore automatico comune con scelta interna fra euristiche, ricerca locale e solver; nessuna selezione di algoritmo da parte dell'amministrativo. Limiti temporali e validazione condivisa; classificare risultato e alternative.

#### DEC 4.1.5 — Prenotazione ordinaria e urgenze

**Requisito:** `REQ-OPT-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Ordinaria: data richiesta, slot che rispettino viaggio precedente/nuovo/successivo, senza spostare confermate; proporre date alternative per prossimità, antecedenti future o successive. Urgente: prima slot o inserimento di operatore già sul territorio con ritardo contenuto su tutte le visite successive, poi operatore e veicolo liberi in sede per intero percorso, quindi eventuali proposte di riorganizzazione entro vincoli (CON-05). Verifica con pazienti e approvazione; nessuna modifica automatica di orario concordato. Nessun cross-tenant o violazione del turno.

#### DEC 4.1.6 — Ammissibilità del ritardo urgente

**Requisito:** `REQ-OPT-006` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Valutare ritardo per visita, somma, numero di visite impattate, assorbimento nei buchi, condizioni geografiche, risorse sede e fine turno; massimo assoluto configurabile inderogabile e regola deterministica. Nessuno straordinario pianificato. Soglie e coefficienti TBD.

#### DEC 4.1.7 — Buffer tempi di percorrenza

**Requisito:** `REQ-OPT-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Prevedere buffer proporzionale sui tempi viaggio con minimo/massimo e attivazione configurabili; valori da calibrare, nessun valore illustrativo già definitivo. Applicare nei controlli di fattibilità in modo consistente.

#### DEC 4.1.8 — Griglia degli slot

**Requisito:** `REQ-OPT-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Proporre inizi su griglia di 15 minuti, arrotondando in avanti e rivalidando; non arrotondare durate, tempi di viaggio, ETA o tempi effettivi. Applicazione anche alle urgenze salvo eccezione successivamente autorizzata (nessuna eccezione vigente).

#### DEC 4.1.9 — Scelta risorse a parità di slot

**Requisito:** `REQ-OPT-009` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Per lo stesso orario ordinario scegliere il candidato fattibile a minimo costo incrementale L, senza bilanciamento del carico, senza tolleranza generale e senza riordino di appuntamenti; spareggi esatti TBD. Ricorrenze e urgenze seguono regole specifiche.

#### DEC 4.1.10 — Presentazione degli slot

**Requisito:** `REQ-OPT-010` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Mostrare inizialmente cinque migliori slot unici per orario, classificati per costo incrementale nella data richiesta, a parità di costo per orario cronologico; alternative di data per vicinanza, possibilità di vedere altri slot. L'amministrativo sceglie e il server rivalida. Nessun punteggio matematico obbligatorio nell'interfaccia.

#### DEC 4.1.11 — Continuità nelle ricorrenze

**Requisito:** `REQ-OPT-011` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Favorire lo stesso operatore per le visite ricorrenti, non lo stesso orario, entro tolleranza economica specifica CON-04. Non ridurre copertura o violare vincoli; riusare i controlli giornalieri, senza solver globale settimanale obbligatorio. Tolleranza e metrica TBD.

#### DEC 4.1.12 — Orizzonti di pianificazione

**Requisito:** `REQ-OPT-012` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Ricorrenza con opzione frequenza, numero/periodo; pianificare tutte le occorrenze per cui esistono turni, lasciare residue pendenti e proporle dopo nuove disponibilità/importazione. Conferma amministrativa. Sette giorni è orizzonte di ottimizzazione generale, non limite di prenotazione; niente conferme su turni ignoti.

#### DEC 4.1.13 — Tempi di viaggio e Google Maps

**Requisito:** `REQ-OPT-013` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Usare Google Routes con traffico predittivo per tratte rilevanti e orario partenza atteso, dopo filtraggio risorse; chiamate selettive per costo/necessità, nessun modello traffico proprietario o provider secondario v1. Mappa Android con SDK Google Maps e navigazione esterna tramite collegamento; niente Navigation SDK o presunta ETA live restituita dal navigatore. ETA da piano/GPS veicolare autorizzato/eventi/consultazioni selettive. Termini, privacy e costi da verificare.

#### DEC 4.1.14 — Trigger selettivi di ripianificazione

**Requisito:** `REQ-OPT-014` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Usare evento, impatto, tolleranza e richiesta manuale: ritardo assorbito aggiorna ETA senza solver, ritardo contenuto segnala senza ricalcolo complesso; rischio significativo/risorse/vincoli produce verifica locale e fino a tre proposte, chiamate selettive e dedup. Segnalare anche piccolo ritardo se manca orario concordato. Amministrativo verifica pazienti e approva; nessuna modifica silente.

#### DEC 4.1.15 — Tempi massimi e classificazione esiti

**Requisito:** `REQ-OPT-015` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Limiti differenziati e arresto anticipato per soluzione sufficientemente buona; validatore indipendente. Distinguere soluzione ottima, fattibile, infattibilità provata, timeout con/senza soluzione, errore. Un timeout senza incumbent non prova infattibilità. Tempi esemplificativi non definitivi, da benchmark.

#### DEC 4.1.16 — Indisponibilità dei servizi esterni

**Requisito:** `REQ-OPT-016` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Se provider viaggio non disponibile, riusare soltanto dati ancora validi e riutilizzabili secondo condizioni applicabili; se insufficienti bloccare la nuova conferma interessata, lasciare pendente, avvisare e ritentare con log. Conservare confermate e altre funzioni; nessun fallback a tempi manuali inventati o secondo provider v1.

### 3.5 — Reporting e statistiche

#### DEC 5.1.1 — Dashboard direzionale delle statistiche

**Requisito:** `REQ-REP-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Riservare statistiche alla Direzione/Admin, non delegabili. Dashboard separata con KPI predefiniti, grafici/tabelle interattivi, filtri, confronti periodo, layout modificabile, configurazioni personali ed export. Nessuna formula libera o BI esterna obbligatoria.

#### DEC 5.1.2 — Indicatori sulle visite

**Requisito:** `REQ-REP-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Fornire richieste, pianificate, completate, annullate, interrotte, non eseguite, completamento, puntualità, ritardo, durata/scostamento, soddisfacimento domanda, attesa, urgenze, continuità e motivi; filtri, confronto ed export. Nessuna qualità clinica o previsione; denominatori e unità HCM-11.

#### DEC 5.1.3 — Indicatori logistici

**Requisito:** `REQ-REP-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Distanze, tempi viaggio/inattività escluse pause, ritorni in sede, rapporto viaggio/servizio, pianificato vs effettivo, costo per visita e parametri €/km; metriche GPS veicolari solo se lecite, dati mancanti marcati, nessuna ricostruzione fittizia o extra chiamate Google a fini statistici, nessuna simulazione.

#### DEC 5.1.4 — Indicatori di utilizzo risorse

**Requisito:** `REQ-REP-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Disponibilità, impegno, residuo, utilizzo, carico e saturazione per qualifica, uso veicoli, pianificato vs effettivo e trend; evitare doppio conteggio degli operatori multiqualifica. Nessuna classifica individuale o simulazione assunzioni.

#### DEC 5.1.5 — Indicatori economici diretti

**Requisito:** `REQ-REP-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Stimare costi di personale, viaggio, inattività e prestazione, ricavo unitario facoltativo e margine diretto assoluto/percentuale per servizio; costo orario per qualifica ed eventuale individuale, €/km, confronto. Nessuna contabilità, paghe, fatturazione, budget o centri di costo avanzati.

#### DEC 5.1.6 — Statistiche multisede

**Requisito:** `REQ-REP-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Direzione può selezionare una, più o tutte le sedi della stessa azienda, confrontare e approfondire, esportare e salvare viste; aggregare numeratori/denominatori, evitare doppio conteggio trasferiti. Nessun aggregato tra aziende.

#### DEC 5.1.7 — Report manuali riusabili

**Requisito:** `REQ-REP-007` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Generare report direzionali su richiesta con configurazioni riusabili di KPI, periodo, sedi, formato PDF/XLSX/CSV. Nessuna schedulazione, archivio funzionale permanente o invio email automatico.

#### DEC 5.1.8 — Esclusione obiettivi di performance

**Requisito:** `REQ-REP-008` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Nessun modulo obiettivi, target, soglie di performance del personale o valutazione; soglie tecniche/operative restano distinte.

#### DEC 5.1.9 — Elaborazione su richiesta

**Requisito:** `REQ-REP-009` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Statistiche on demand, indici/cache temporanea valida, lavori pesanti asincroni e limitati; pianificazione/urgenze prioritarie. Conservare parametri economici storici pertinenti; niente ricalcolo continuo o chiamate Google aggiuntive e infrastruttura dedicata non giustificata.

### 3.6 — Sicurezza e protezione dati

#### DEC 6.1.1 — RBAC e permessi individuali

**Requisito:** `REQ-SEC-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Tre ruoli tenant: Direzione/Admin, Amministrativo e Operatore, con eccezioni individuali entro limiti di ruolo e ambito. Solo Direzione concede/revoca eccezioni; statistiche e audit sicurezza non delegabili. Nessun ruolo/gruppo custom o delega temporanea; gestore piattaforma separato (7.1.1).

#### DEC 6.1.2 — Gestione account e risorse umane operative

**Requisito:** `REQ-SEC-002` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Creazione manuale con password temporanea a scadenza, consegna sicura e cambio al primo accesso; stati in attesa, attivo, sospeso, disattivato. Amministrativo gestisce integralmente operatori (anagrafica, qualifiche, sede, turni, trasferimenti, dotazioni, account/reset/stato/storico) e account amministrativi ordinari nel proprio ambito, senza autorizzazione direzionale caso per caso. Direzione gestisce anche account direzionali e permessi; no auto-escalation. Sospensione revoca sessioni e segnala visite impattate. Nessun invito email o integrazione HR massiva/attivazione schedulata.

#### DEC 6.1.3 — Autenticazione

**Requisito:** `REQ-SEC-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Username/password e 2FA TOTP facoltativa per tutti i ruoli; biometria Android locale facoltativa distinta. Password robuste con verifica debole/compromessa, hash sicuro, rate limiting, HTTPS, audit; niente cambio periodico arbitrario salvo necessità di sicurezza. Rischi e configurazione tecnica da validare.

#### DEC 6.1.4 — Sessioni persistenti

**Requisito:** `REQ-SEC-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Web e Android mantengono sessione valida alla chiusura/riapertura, senza timeout di inattività come logout ordinario; limite massimo di sicurezza, offline finito e revoca obbligatoria. Nessun login quotidiano o pannello durata; raccomandare blocco workstation. Presenza operativa chat distinta dall'autenticazione.

#### DEC 6.1.5 — Recupero accesso

**Requisito:** `REQ-SEC-005` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Recupero autonomo con email univoca verificata e link temporaneo monouso, oppure reset manuale autorizzato dopo verifica identità con password temporanea e cambio obbligatorio. Direzione gestisce tutti i ruoli tenant, amministrativo operatori e amministrativi ordinari in scope. Revocare sessioni, audit, non riattivare sospesi, nessuna lettura password o enumerazione utenti. Email reset non aggira 2FA; reset 2FA manuale verificato. Provider, durata e recupero ultimo direzionale TBD.

#### DEC 6.1.6 — Sessioni simultanee

**Requisito:** `REQ-SEC-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire più sessioni per ruolo senza limite numerico prestabilito né autorizzazione preventiva. Lista proprie sessioni con tipo/OS/ultima attività/corrente, revoca singola o tutte le altre; amministrativo gestisce sessioni operatori/amministrativi ordinari autorizzati, Direzione tutte del tenant. Idempotenza e conflitti multi-dispositivo; nessuna scelta singola sorgente GPS smartphone.

#### DEC 6.1.7 — Protezione locale Android e cancellazione remota

**Requisito:** `REQ-SEC-007` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Cifrare cache minima con chiavi protette Android Keystore, dati ufficiali server. Blocco schermo obbligatorio, versioni supportate e rilevamento compromissioni per quanto possibile, escludere backup personali, offline limitato, biometria facoltativa, niente MDM. Direzione/amministrativo autorizzato può cancellare dati HomeCare sul dispositivo operatore quando raggiungibile; non tocca dati server o personali, possibili dati pendenti non recuperabili, avvertire. Regole di preservazione e limiti tecnici TBD.

#### DEC 6.1.8 — Conservazione, cancellazione e anonimizzazione

**Requisito:** `REQ-SEC-008` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Politiche centralizzate per categoria, finalità, obblighi e blocchi di conservazione legittimi; nessuna configurazione arbitraria da utenti. Automatizzare scadenze autorizzate fuori percorso critico, trattenere originali se obbligatori, anonimizzare realmente/aggregare statistiche utili e rimuovere originali quando non necessari. Statistiche anonime direzionali, audit, nessuno storage separato imposto. Periodi, backup e liceità TBD prima produzione.

#### DEC 6.1.9 — Audit di sicurezza

**Requisito:** `REQ-SEC-009` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Audit centralizzato protetto distinto da storico operativo, accessibile solo Direzione, con ricerca/filtri e avvisi deterministici per accessi negati ripetuti, cross-tenant, esportazioni anomale e alterazioni permessi. Tracciare login, insuccessi, accessi ai dati, export, account, permessi, sessioni e interventi pertinenti; niente password/token o payload personali superflui. Nessuna AI comportamentale/SOC esterno o report periodico; soglie e retention TBD.

#### DEC 6.1.10 — Geolocalizzazione veicolare

**Requisito:** `REQ-SEC-010` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** GPS hardware 4G/SIM per veicolo, backend via servizio Traccar candidato, posizione associata al piano, mappa hub ed ETA. Nessun GPS continuo smartphone; GPS locale per navigazione/prossimità autorizzate. Nessuno storico completo degli spostamenti, sovrascrivere posizioni e conservare solo metriche lecite. Frequenza, pause, fuori turno, conservazione presso tracker/servizio e costi TBD; valutazione GDPR/DPIA e art. 4 L. 300/1970 e adempimenti applicabili prima attivazione reale.

#### DEC 6.1.11 — Strumenti GDPR delegabili

**Requisito:** `REQ-SEC-011` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Strumenti per ricerca dati personali, export, rettifica, limitazione, cancellazione quando lecita e anonimizzazione; conferme sensibili e audit, protezione terzi, rispetto retention. Direzione può concedere a singoli amministrativi l'intera autorizzazione GDPR entro sedi autorizzate, revocabile, senza approvazione caso per caso; solo Direzione concede/revoca. Nessun nuovo ruolo, registro richieste, scadenziario, portale o comunicazione automatica; procedure aziendali esterne per identità e valutazione.

#### DEC 6.1.12 — Risposta agli incidenti

**Requisito:** `REQ-SEC-012` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Blocchi automatici per minacce tecniche certe (token invalido, accesso non autorizzato, rate limit); anomalie incerte generano avvisi e valutazione umana. Sospensione precauzionale, revoca o wipe da autorizzati; Direzione supervisione, amministrativo gestione account/dispositivi in scope, operatore segnalazioni e proprie sessioni. Nessun registro incidenti dedicato o notifiche automatiche autorità/interessati; valutazioni e documentazione legale esterne.

#### DEC 6.1.13 — Backup e ripristino

**Requisito:** `REQ-SEC-013` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Backup completi giornalieri più incrementali/PITR, cifrati, isolati, monitorati, con alert e test periodici di ripristino e piano DR. Includere DB, file, configurazioni, audit e componenti necessari; ripristino solo tecnico autorizzato, nessun pulsante hub o HA/failover iniziale. App offline mantiene dati validi e si riconcilia dopo ripristino; non reintrodurre dati lecitamente cancellati. RPO 5 min/RTO 2 h obiettivi preliminari, frequenze/retention/geografia da validare.

#### DEC 6.1.14 — Cifratura e segreti

**Requisito:** `REQ-SEC-014` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Cifratura in transito e a riposo DB/file/backup, gestione nativa cloud con KMS controllato dall'organizzazione, rotazione/audit e gestione segreti; hash password robusto, Keystore Android, IAM minimo privilegio e recupero chiavi. Niente crittografia proprietaria o chiave per tenant obbligatoria v1; cifratura applicativa selettiva se giustificata da rischio/DPIA. Provider/rotazione TBD.

#### DEC 6.1.15 — Verifiche di sicurezza e rilascio

**Requisito:** `REQ-SEC-015` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Test automatizzati codice, dipendenze, segreti, vulnerabilità, API e isolamento; penetration test indipendente prima produzione e periodico, ambienti separati con dati sintetici o realmente anonimizzati. Approvazione tecnica, vulnerabilità critiche irrisolte bloccano release, patch prioritarie e rollback compatibile. Niente SOC avanzato; strumenti, frequenze e SLA TBD.

#### DEC 6.1.16 — Localizzazione dati e servizi esterni

**Requisito:** `REQ-SEC-016` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Infrastruttura centrale e backup nello SEE, Italia non obbligatoria; servizi internazionali esterni ammissibili solo con basi/contratti/salvaguardie trasferimento, controllo subfornitori e minimizzazione. Nessuna regione per tenant; provider rimandato. Google riceve solo dati necessari a mappe/routing, niente nominativi o prestazioni.

### 3.7 — Configurazione aziendale

#### DEC 7.1.1 — Attivazione delle aziende

**Requisito:** `REQ-CFG-001` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Gestore piattaforma attiva tenant da pannello centrale, inizializza ID/isolamento/sicurezza, ruoli, parametri e primo account Direzione con consegna sicura; onboarding aziendale riusa configurazione ordinaria. Nessun accesso automatico del gestore ai dati operativi tenant, niente signup pubblico o gestione abbonamenti iniziale; attivazione senza modifica codice.

#### DEC 7.1.2 — Parametri azienda e sede

**Requisito:** `REQ-CFG-002` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Impostazioni predefinite aziendali ereditate dalle sedi, override per singolo parametro e reset, validazione e storico. Parametri: buffer viaggio, soglia ritorno intermedio, tolleranza ritardi, massimo urgente, GPS obsoleto, orari verifiche, preparazione veicolo e retry pendenti; valori numerici TBD. Nessun parametro per singolo operatore o modifica vincoli duri/sicurezza. Nessuna simulazione preventiva; controlli ordinari dopo modifica senza cambiare confermate.

#### DEC 7.1.3 — Delega configurazione

**Requisito:** `REQ-CFG-003` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Direzione concede deleghe individuali per configurazione aziendale e/o sedi autorizzate; amministrativo delegato opera autonomamente. Non delegabili politica sicurezza, concessione/revoca deleghe, statistiche e audit sicurezza. Nessun ruolo nuovo o permessi per singolo parametro; audit e protezione confermate.

#### DEC 7.1.4 — Configurazione guidata

**Requisito:** `REQ-CFG-004` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Fornire valori iniziali, validazione, descrizioni, range consigliati, avvisi, reset, conferma e storico. Nessuna simulazione preventiva d'impatto o auto-ottimizzazione; verifica ordinaria dopo cambio. Calibrare valori in test.

#### DEC 7.1.5 — Personalizzazione del marchio

**Requisito:** `REQ-CFG-005` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Consentire nome e logo azienda in hub e Android, mantenendo stile e marchio HomeCare comuni, singolo codice/app; nessun white label o dominio per azienda iniziale.

#### DEC 7.1.6 — Prodotto unico completo

**Requisito:** `REQ-CFG-006` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Tutte le aziende ricevono l'intero prodotto approvato; nessun modulo disattivabile commercialmente, feature flag per tenant, livelli premium. Modularità interna ammessa; prerequisiti legali e hardware possono impedire attivazione reale del GPS senza eliminare capacità dal software.

#### DEC 7.1.7 — Cataloghi qualifiche e risorse

**Requisito:** `REQ-CFG-007` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Fornire catalogo aziendale standard estendibile con aggiunta/rinomina/disattivazione/riattivazione, ID permanenti, dipendenze evidenziate e storico, comune alle sedi della stessa azienda. Niente gerarchia, equivalenze, esperienza o compatibilità veicolo avanzata. Cataloghi prestazioni e attrezzature seguono specifiche; elenco iniziale TBD.

#### DEC 7.1.8 — Importazione Excel configurabile

**Requisito:** `REQ-CFG-008` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Template standard scaricabile e formati propri, mapping manuale riusabile multiplo per azienda; supportare formati per righe e calendario, settimana/mese, turni spezzati/pausa, anteprima e validazione bloccante errori. Conferma esplicita, prevalenza ultimo file nell'ambito coperto, conflitti segnalati e proposte senza modifica confermate. Modello interno comune a futura API, niente parser universale AI; formati/codici/matching dettagliati TBD.

#### DEC 7.1.9 — Disattivazione azienda

**Requisito:** `REQ-CFG-009` · **Stato:** V (Consolidato da riepilogo).  
**Decisione consolidata:** Comando raro di attivazione/disattivazione azienda riservato al gestore piattaforma in impostazioni avanzate, con conferma esplicita, motivo e audit. Disabilitare accessi e processi operativi, mantenere dati secondo retention; nessun workflow di cessazione dedicato. Offline soggetto a limiti CON-06 e continuità sicura.

#### DEC 7.1.10 — Onboarding guidato

**Requisito:** `REQ-CFG-010` · **Stato:** V/TBD (Consolidato / dettagli TBD).  
**Decisione consolidata:** Wizard al primo accesso Direzione per azienda, sedi, qualifiche, operatori, veicoli, prestazioni, turni, parametri, verifica readiness e avvio. Salvataggio avanzamento/ripresa, default e riuso schermate standard, verifica backend, senza approvazione aggiuntiva gestore; scompare al completamento. Minimi e granularità attivazione TBD.

### 3.8 — Architettura e processo

#### DEC 8.1.1 — Architettura a monolite modulare e worker

**Requisito:** `REQ-ARC-001` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Backend monolitico modulare, worker di calcolo e job separati, code e PostgreSQL, scalabilità indipendente e limiti risorse. Niente microservizi generalizzati/Kubernetes; priorità urgente e rivalidazione. Specifica tecnica HCM-05.

#### DEC 8.1.2 — Stack backend

**Requisito:** `REQ-ARC-002` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Python/FastAPI REST/OpenAPI e worker Python, PostgreSQL, I/O asincrono ove appropriato. Pydantic/SQLAlchemy/Alembic/Uvicorn/Pytest e librerie dati candidati, non versioni o pacchetti tutti definitivi.

#### DEC 8.1.3 — Stack hub

**Requisito:** `REQ-ARC-003` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** React con TypeScript e Vite SPA, design system riusabile, tipi da OpenAPI, lazy loading, backend autoritativo; niente SSR obbligatorio. Librerie UI, routing, query, calendario, tabella, grafici, grid, mappe e test candidate da validare.

#### DEC 8.1.4 — Stack Android

**Requisito:** `REQ-ARC-004` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** React Native/TypeScript/Expo, APK/AAB autonomi Android, mappe Google, DB locale cifrato, REST HTTPS e sync offline; native modules ammessi, cloud Expo a pagamento non obbligatorio, iOS futuro. Expo Go per demo soltanto.

#### DEC 8.1.5 — Isolamento multi-tenant

**Requisito:** `REQ-ARC-005` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** PostgreSQL condiviso con tenant_id e RLS più controlli applicativi di ruolo/sede, contesto sicuro e ruoli runtime senza bypass; isolamento anche in file, cache, job, notifiche, export. Nessun DB ibrido per tenant inizialmente; infrastruttura cloud definitiva può essere rimandata, non la sicurezza.

#### DEC 8.1.6 — Solver e licenze

**Requisito:** `REQ-ARC-006` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** OR-Tools CP-SAT/Routing come base, euristiche Python e HiGHS gratuito facoltativo solo se giustificato; interfaccia comune, benchmark e validatore indipendente. Nessun solver commerciale a pagamento, Gurobi o dipendenza da licenze accademiche.

#### DEC 8.1.7 — Code e priorità dei job

**Requisito:** `REQ-ARC-007` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Celery/RabbitMQ, stato autorevole job in PostgreSQL; P1 urgenze/assenze/guasti, P2 slot/ripianificazione ordinaria, P3 controlli/ricorrenze/importazioni, P4 statistiche/export. Capacità riservata urgente, equità, anti-starvation, dedup, retry, timeout, limiti e monitoraggio; casi rapidi diretti backend.

#### DEC 8.1.8 — Aggiornamenti in tempo reale

**Requisito:** `REQ-ARC-008` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** REST, WebSocket e push FCM in turno, eventi RabbitMQ, transactional outbox, PostgreSQL autoritativo; catch-up REST alla riconnessione, canali autorizzati, dedup e revoche. Aggiornamenti GPS selettivi.

#### DEC 8.1.9 — Sincronizzazione offline-first

**Requisito:** `REQ-ARC-009` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** DB SQLite cifrato (SQLCipher candidato), Keystore, coda persistente di eventi UUID, sync incrementale REST, versioni e idempotenza. Conflitti compatibili conciliabili, incompatibili segnalati, niente sovrascrittura silente. Ack, revoca e retention; regola CON-02 per eseguibilità.

#### DEC 8.1.10 — Storage allegati

**Requisito:** `REQ-ARC-010` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Object storage S3 compatibile con interfaccia astratta, metadati PostgreSQL, cifratura, URL firmati, upload autorizzato, quarantena e antivirus, limiti formato/dimensione, isolamento/retention, report temporanei, OCR/indice e backup. Implementazioni/librerie candidate in HCM-05.

#### DEC 8.1.11 — Cache selettiva

**Requisito:** `REQ-ARC-011` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Cache UI TanStack Query, cache Python locale e indici DB; Valkey solo se benchmark lo giustifica. Invalidazione via eventi, isolamento, controlli aggiornati in conferma, fallback se cache guasta e rispetto termini provider mappe.

#### DEC 8.1.12 — Osservabilità

**Requisito:** `REQ-ARC-012` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Stack OpenTelemetry/Prometheus/Grafana/Loki/Tempo/Alertmanager/Structlog, configurazione da dettagliare. Dashboard tecniche e alert separati per API, DB, solver, code, app, GPS, provider/costi, storage, backup e risorse; logging minimizzato, campionamento e retention limitati, asincroni.

#### DEC 8.1.13 — Distribuzione containerizzata

**Requisito:** `REQ-ARC-013` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Docker Compose e immagini OCI modulari, reverse proxy Nginx candidato, registry e scansione, dev/staging/prod separati, dati persistenti fuori container, worker scalabili; niente Kubernetes o obbligo Docker Desktop. App Android APK/AAB nativi.

#### DEC 8.1.14 — Continuous Delivery controllata

**Requisito:** `REQ-ARC-014` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Monorepo GitHub privato, Actions candidato, SemVer, test/scansione/build/staging automatici, approvazione umana per produzione, blocco test falliti, migrazioni Alembic e rollback compatibile. Gestire compatibilità Android e coda pendente; struttura repo da definire in dettaglio.

#### DEC 8.1.15 — Distribuzione e aggiornamento Android

**Requisito:** `REQ-ARC-015` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** App pubblicamente scaricabile da Google Play, accesso solo account autorizzati, AAB prod/Play App Signing, APK firmati per dev/staging/eccezioni, ID separati. Update consigliati non bloccanti, obbligatori solo sicurezza/incompatibilità; backend min version, preservare pendenti offline e consentire conclusione visita normalmente prima update. Niente MDM/updater proprietario/EAS obbligatorio.

#### DEC 8.1.16 — Adattatori integrazioni

**Requisito:** `REQ-ARC-016` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Adattatori nel monolite, credenziali centralizzate, timeout/retry/backoff/circuit breaker, validazione/dedup/alert costi; guasti localizzati, niente marketplace o pannello provider, nessun cutoff automatico per costo. Google Maps/Routes/Geocoding, servizio GPS candidato, FCM, object storage ed email iniziali; API turnazione/PAI/clinica future.

#### DEC 8.1.17 — Integrità del database

**Requisito:** `REQ-ARC-017` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Modello relazionale normalizzato 3NF PostgreSQL, vincoli applicativi/DB e validatore; protezione intervalli risorse incl. viaggi/mezzi con vincoli e transazioni, commit atomico di piano/storico/outbox, versione ottimistica. Distinguere storico e corrente/audit, snapshot storici, niente event sourcing completo, NoSQL o motore ricerca esterno iniziali; indici/pooling/paginazione/full text e ottimizzazioni solo giustificate. Exclusion constraints non impediscono di registrare una nuova indisponibilità reale (CON-03).

#### DEC 8.1.18 — Strategia algoritmica adattiva

**Requisito:** `REQ-ARC-018` · **Stato:** V/TBD (Consolidato / dettagli TBD — vincolo tecnico/di processo).  
**Decisione consolidata:** Preprocessing esclude incompatibili; vincoli, funzione obiettivo e validatore comuni. Slot deterministico/incrementale, inserimento urgenze euristico, ritardi assorbiti solo ETA, ricerca locale, assenze/guasti euristiche+CP-SAT, casi complessi OR-Tools, ricorrenze costruttive selettive; niente ML o solver a pagamento, HiGHS opzionale. Classificare esiti come 4.1.15; formulazioni, tempi, thread, coefficienti e qualità minima TBD.

#### DEC 8.1.19 — Testing e validazione

**Requisito:** `REQ-ARC-019` · **Stato:** V (Consolidato da riepilogo — vincolo tecnico/di processo).  
**Decisione consolidata:** Test automatici/manuali multilivello, generatore sintetico riproducibile dev/staging senza GUI, clock simulato, scenari fattibili e non, eventi, benchmark con stessi seed, metriche copertura/costo/km/idle/vincoli/chiamate/CPU/RAM/gap se disponibile, load/stress/spike/soak e failure test. Mock provider più integrazioni reali limitate e autorizzate; UAT sintetica, dimensionamento cloud da benchmark. Obiettivi preliminari: zero violazioni hard/doppie assegnazioni/cross-tenant/perdita sync normale/vulnerabilità critiche note, p95 API 500 ms, slot 5 s, locale 15 s, giorno 60 s, RPO 5 min/RTO 2 h da validare.

#### DEC 8.1.20 — Sviluppo per milestone

**Requisito:** `REQ-ARC-020` · **Stato:** V/TBD (Consolidato / dettagli TBD — vincolo tecnico/di processo).  
**Decisione consolidata:** Sviluppo ibrido guidato da dipendenze e parallelizzazione selettiva: progettazione tecnica, fondazioni, sicurezza/multitenancy, configurazione, risorse, richieste/slot, ottimizzazione avanzata, esecuzione/logistica, comunicazioni, reporting, test integrati, produzione. GitHub Issues/Projects, tracciabilità requisito→implementazione→test; DoD comprende UI/backend/DB/sicurezza/errori/test/prestazioni/docs. Agent Harness prima della progettazione tecnica di dettaglio; niente MVP funzionalmente incompleto e niente codice prima delle specifiche pertinenti. Durate e risorse TBD.

## 4. Registro delle sette riconciliazioni delegate

Queste schede precisano le interazioni tra le scelte approvate. L'utente ha delegato le riconciliazioni non sostanziali; la loro applicazione è stata dichiarata conclusa sul materiale disponibile. Le regole non autorizzano ulteriori deroghe, raccolte dati, cambi di ruoli o scostamenti di costo. Il massimo urgente rimane un limite inderogabile e un ritardo reale non viene cancellato dal sistema; una previsione non modifica l'accordo con il paziente. Una condizione non fattibile non è un permesso per iniziare una visita.

| ID | ID trasversali | Risoluzione consolidata |
|---|---|---|
| CON-01 | REQ-SCH-001, REQ-SCH-002, REQ-SCH-003, REQ-URG-001, REQ-URG-002 | Orario concordato, ETA ed effettivo separati; deroga urgente entro soglie e verifica/approvazione. |
| CON-02 | REQ-COM-001, REQ-COM-002 | Riassegnazione critica offline eseguibile soltanto dopo avvenuta comunicazione accertata. |
| CON-03 | REQ-VIS-001, REQ-VIS-002, REQ-VIS-003 | Conferma separata dalla fattibilità corrente; nessun annullamento silente per imprevisti. |
| CON-04 | REQ-ECO-001, REQ-ECO-002, REQ-ECO-003 | Tolleranza economica specifica per ricorrenze, senza violare vincoli o copertura. |
| CON-05 | REQ-TER-001, REQ-TER-002 | Ricerca urgente progressiva con priorità territorio, costo all’interno del livello. |
| CON-06 | REQ-OFF-001, REQ-OFF-002, REQ-OFF-003 | Autorizzazioni offline limitate, revoca e wipe applicati quando raggiungibile. |
| CON-07 | REQ-HIS-001, REQ-HIS-002, REQ-HIS-003 | Immutabilità ordinaria compatibile con procedure lecite di conservazione/cancellazione. |

### CON-01 — requisiti trasversali preservati

- **REQ-SCH-001 — Orario concordato distinto:** Conservare il riferimento concordato; aggiornarlo soltanto tramite modifica autorizzata con verifica del paziente. Una nuova ETA non lo riscrive.
- **REQ-SCH-002 — Orario stimato distinto:** ETA aggiornabile automaticamente da eventi e stime, separata da concordato ed effettivo; non rappresenta una conferma.
- **REQ-SCH-003 — Orario effettivo distinto:** Conservare eventi reali di arrivo/inizio/fine separati; rettifiche amministrative tracciate non derivano automaticamente dall'ETA.
- **REQ-URG-001 — Soglia di ritardo urgente:** Ritardo previsto per urgenze ammissibile soltanto entro regola di impatto globale e massimo assoluto configurabile, rispettando turno e vincoli duri.
- **REQ-URG-002 — Approvazione amministrativa del ritardo:** Per proposta urgente che impatta appuntamenti occorrono verifica amministrativa dei pazienti interessati e approvazione; nessuna modifica tacita dell'orario concordato.

### CON-02 — requisiti trasversali preservati

- **REQ-COM-001 — Verifica amministrativa dell'avvenuta comunicazione:** In riassegnazione critica con operatore offline, evidenziare piano precedente potenzialmente ancora eseguibile; l'amministrativo accerta che il destinatario sia stato informato. Tentativo invio non equivale a verifica.
- **REQ-COM-002 — Blocco di eseguibilità della nuova assegnazione:** Non rendere eseguibile nuova assegnazione prima della verifica della comunicazione; pubblicazione/informazione distinta da eseguibilità. Verificare anche risorse e versioni correnti.

### CON-03 — requisiti trasversali preservati

- **REQ-VIS-001 — Stato di conferma:** Conferma amministrativa indipendente dalla fattibilità corrente; visita originariamente confermata conserva tale stato a seguito di imprevisto finché non interviene modifica autorizzata.
- **REQ-VIS-002 — Fattibilità corrente:** Rivalutare condizioni a eventi/controlli; non fattibile per assenza, guasto o cambiamento reale genera alert e proposta ove possibile.
- **REQ-VIS-003 — Conferma e fattibilità indipendenti:** Nessuna nuova conferma invalida; una confermata resa non fattibile da un evento resta distinta da una nuova proposta non confermata.

### CON-04 — requisiti trasversali preservati

- **REQ-ECO-001 — Contesto ricorrente:** Identificare occorrenze della regola ricorrente; usare continuità specifica soltanto nel relativo contesto.
- **REQ-ECO-002 — Tolleranza economica per continuità:** Nelle ricorrenze favorire continuità entro tolleranza rispetto a soluzione comparabile di costo; valore TBD, niente deroga ai vincoli/copertura.
- **REQ-ECO-003 — Confronto e continuità:** Gerarchia generale costo prima di continuità, con eccezione specifica ricorrente entro tolleranza; niente obbligo di stesso orario.

### CON-05 — requisiti trasversali preservati

- **REQ-TER-001 — Priorità operativa territoriale:** Per urgenze cercare prioritariamente soluzione sul territorio fattibile entro soglie; confrontare costi all'interno del livello, senza ignorare vincoli o copertura.
- **REQ-TER-002 — Progressione ricerca urgente:** Se il livello territoriale non produce soluzione ammissibile, valutare risorse libere in sede e scenari di riorganizzazione ove previsti; se nessuna soluzione, mantenere pendente e segnalare. Nessuna ricerca automatica interaziendale.

### CON-06 — requisiti trasversali preservati

- **REQ-OFF-001 — Validità offline limitata:** Autorizzazione offline con scadenza massima di sicurezza non indefinita; durata e gestione operazioni pendenti TBD, protezione locale obbligatoria.
- **REQ-OFF-002 — Revoca alla riconnessione:** Revoche account/sessione/tenant e wipe autorizzato si applicano quando dispositivo raggiungibile. Non dichiarare revoca istantanea su dispositivo disconnesso.
- **REQ-OFF-003 — Scadenza e revoca distinte:** Scadenza e revoca sono condizioni indipendenti; riconnessione non ripristina automaticamente un titolo scaduto o revocato.

### CON-07 — requisiti trasversali preservati

- **REQ-HIS-001 — Immutabilità operativa:** Utenti ordinari non alterano messaggi/storico/audit; rettifiche autorizzate aggiungono revisioni, non riscrivono storia.
- **REQ-HIS-002 — Cancellazione lecita:** Procedure autorizzate possono cancellare, limitare o anonimizzare quando lecito; estendere trattamento a indice, copie e ripristini secondo regole applicabili.
- **REQ-HIS-003 — Conservazione lecita:** Rispettare finalità, obblighi e blocchi di conservazione; immutabilità non è conservazione infinita. Periodi e gestione conflitti legali TBD.

## 5. Registro di sostituzioni e precedenze

Non tutte le voci seguenti erano necessariamente decisioni definitive: HCM-02 §H distingue interpretazioni da non implementare e regole vigenti. I riferimenti `REV-H12` sono assegnati oggi per rintracciabilità e non ricostruiscono date o numerazioni storiche. La sola voce primaria esplicitamente marcata superata è 4.1.2; 3.2.4 è assorbita. Per tutte le altre modifiche, l'ID primario resta vigente nella formulazione aggiornata.

| Scheda | Riferimenti | Interpretazione da non implementare | Regola vigente |
|---|---|---|---|
| REV-H12-01 | 1.2.4 | Tre priorità più urgente | Ordinaria/urgente, due livelli. |
| REV-H12-02 | 1.2.5 | Checklist separata per singola visita come unica lista o inventario | Checklist giornaliera standard + extra dinamici (3.5.5). |
| REV-H12-03 | 1.2.9 | Ripianificazione/ottimizzazione obbligatoria anche per sola cancellazione | Cancellazione semplice 3.4.8, senza proposta dedicata. |
| REV-H12-04 | 2.1.8 / 4.1.3 | Continuità come priorità assoluta generale | Dopo costo, con specifica tolleranza ricorrenze. |
| REV-H12-05 | 3.2.9–11 / 4.1.13 / 5.1.3 / 6.1.6 | Tracciamento continuo telefono o selezione smartphone sorgente GPS | GPS del veicolo, posizione locale smartphone solo autorizzata, nessuno storico completo. |
| REV-H12-06 | 3.3.1 / 3.3.16 | Chat e telefonia integrata | Chat testuale e allegati, telefonia fuori prodotto. |
| REV-H12-07 | 3.4.31 / 3.4.34 | Pubblicazione ritardata fino a D-1 ore 16 o manuale | Immediata conferma/pubblicazione, controlli D-1 separati. |
| REV-H12-08 | 4.1.2 / 4.1.3 | Gerarchia obiettivi iniziale non più vigente | U, N, -L, C con CON-04/05 e vincoli duri. |
| REV-H12-09 | 4.1.12 | Limite di prenotazione a sette giorni | Orizzonte 7 gg solo ottimizzazione generale. |
| REV-H12-10 | 7.1.2 / 7.1.4 | Simulazione preventiva obbligatoria ad ogni cambio parametro | Validazione/avvisi e normale controllo successivo. |
| REV-H12-11 | CON-01–07 | Interpretazioni incompatibili riportate nella vecchia HCM-02 | Applicare requisiti trasversali sezione D. |
| REV-H12-12 | 3.2.4 | Duplicare la gestione ritardi/ETA come funzione autonoma | Assorbita dalle regole di ritardi, aggiornamento ETA e ripianificazione già vigenti. |

**Anomalia di numerazione.** HCM-02 §A/G dichiara che una precedente ricerca sulle urgenze riportava 2.1.15, mentre nel riepilogo corrente 2.1.15 riguarda la prevalenza dell'ultimo Excel. Mantenere la numerazione corrente finché il testo storico non venga recuperato; non sovrascrivere il requisito turni e non attribuire automaticamente alla ricerca la stessa autorità delle decisioni. Analogamente, gli orari dei mezzi 8:30–18:00 e la pausa iniziale di 30 minuti sono citati come ipotesi precedenti non confermate quale regola universale: valgono le disponibilità effettive e le pause importate/manuali, con la verifica storica ancora aperta. Non fissare nuovi default.

## 6. Registro delle formalizzazioni ingegneristiche (ADR documentali)

Le schede seguenti registrano le principali scelte di dettaglio documentate in HCM-03–11, distinguendole dai vincoli già vigenti. Non sono un elenco di librerie approvate né un nuovo mandato di sviluppo. Dove una scheda descrive un principio già vigente e un meccanismo derivato, soltanto il meccanismo è D: il principio mantiene l'autorità di HCM-02. I test indicati sono condizioni di validazione futura, non risultati. Non vengono aggiunte nuove funzionalità.

| ID | Fonte puntuale | Scelta derivata / motivazione | Alternativa o vincolo da rispettare | Validazione / stato |
|---|---|---|---|---|
| ADR-DOC-01 | HCM-03 §2–16 | Classificare regole H/G/P/C/E/X e definire precedenze operative; rendere distinguibili vincoli e preferenze. | Nessun punteggio economico può superare un vincolo duro; override non implicito. | D — scenari BR e HCM-14. |
| ADR-DOC-02 | HCM-03 §7–12, 16 | Matrice imprevisti e gestione separate di conferma, fattibilità ed eseguibilità; preservare il piano storico. | Nessun annullamento silente per assenza, guasto o nuovo Excel; CON-03. | D — scenari concorrenti e recuperi. |
| ADR-DOC-03 | HCM-04 §2–4 | Matrice per operazione e ambito, controllo server-side su tenant/sede/ruolo; deleghe specifiche. | No escalation autonoma; statistiche e sicurezza non delegabili; gestore piattaforma senza accesso automatico. | D — prove positive/negative RLS/API e TBD-22. |
| ADR-DOC-04 | HCM-04 §5–6 | Separare sessione, presenza amministrativa, titolo offline e identità dispositivo. | 2FA facoltativa e sessioni persistenti restano vigenti; rischio residuo non chiuso. | D — test revoca, perdita device e rischio. |
| ADR-DOC-05 | HCM-04 §7–8 | Separare storico operativo e audit sicurezza; minimizzazione, accesso autorizzato, procedure GDPR tracciate. | Non interpretare immutabilità come retention eterna; CON-07. | D — verifica privacy, accessi e restore. |
| ADR-DOC-06 | HCM-04 §9–11 | Gate trattamento GPS reale, cifratura e controlli pre-release; tracciamento del veicolo e non del telefono. | No raccolta GPS extra né attivazione senza verifica; cloud SEE per dati primari e backup. | D — DPIA/adempimenti ove applicabili, test e sicurezza. |
| ADR-DOC-07 | HCM-05 §3–5 | Quindici moduli con proprietà logica dei dati, servizi applicativi, porte e adattatori; un orchestratore locale per transazioni comuni. | Non introdurre microservizi generalizzati, saghe per transazioni locali o nuovi database per modulo. | D — test confini e dipendenze; review architettura. |
| ADR-DOC-08 | HCM-05 §4 | Gate dipendenze con versione, licenza commerciale e transitiva, compatibilità, lockfile e riproducibilità. | Librerie candidate restano candidate; nessun solver a pagamento. | D — verifica pacchetti prima dell’adozione. |
| ADR-DOC-09 | HCM-05 §6–9, HCM-07 §16 | Preparazione proposte su snapshot; conferma transazionale con revisioni, controllo indipendente e outbox atomico. | Prima conferma valida prevale; nessuna scrittura diretta del solver sul piano. | D — race test, rollback, replay. |
| ADR-DOC-10 | HCM-05 §8, HCM-10 §8 | Stato job ufficiale in PostgreSQL; code P1–P4, riserva capacità P1 e limiti per elaborazioni lente. | Non far bloccare statistiche/exports le urgenze; prevenire starvation. | D — benchmark, saturazione, retry e recovery. |
| ADR-DOC-11 | HCM-05 §9/11, HCM-08 §8/11 | WebSocket come segnalazione e REST per recupero autoritativo; FCM on-shift e dedup; sync locale persistente. | Non trattare push come conferma di lettura né autorizzazione; no dati sensibili in payload inutili. | D — perdita/riordino eventi, rete intermittente. |
| ADR-DOC-12 | HCM-05 §12–13, HCM-08 §13 | Adattatori isolati per provider; caching solo consentito e giustificato, failure localizzato. | Nessun doppio provider automatico; niente stime inventate per confermare. | D — mock, test reali limitati e termini. |
| ADR-DOC-13 | HCM-06 §3–6 | Formulazione di riferimento per blocchi di itinerario e occupazioni sincronizzate; qualifiche, risorse, tempi e rientri. | Non ridurre il problema a una visita = un solo operatore quando multidisciplinare; rispettare le regole sui mezzi. | D — istanze sintetiche e validatore indipendente. |
| ADR-DOC-14 | HCM-06 §7–8 | Formalizzare costo incrementale, gerarchia U,N,−L,C e slot; tolleranza continuità specifica per ricorrenze. | Non alterare numero di visite o vincoli per ridurre costi; coefficienti non fissati. | D — confronti riproducibili, TBD-06/07. |
| ADR-DOC-15 | HCM-06 §9–13 | Ricerca deterministica/euristica/locale/CP-SAT selezionata per scenario; propagazione dei ritardi, esiti distinti e validatore comune. | Timeout senza incumbent non prova infattibilità; nessun solver generalizzato per ogni richiesta. | D — benchmark tempi, qualità e falsi negativi. |
| ADR-DOC-16 | HCM-07 §2–3, §9, §16 | Modello relazionale in 3NF, UUID e chiavi composte di tenant; esclusioni temporali su risorse e versioni ottimistiche. | Non confondere occupazioni impegnate e disponibilità reali; RLS non sostituisce autorizzazione applicativa. | D — DDL/migrazioni da implementare, test SQL e accessi. |
| ADR-DOC-17 | HCM-07 §9–11 | Separare occorrenza, visita, proposta, assegnazioni, occupazioni e proiezioni di stato/ETA; snapshot storico mirato. | Nessun full event sourcing; non riscrivere orario concordato a ogni stima. | D — test transizioni, riaperture, riconciliazione. |
| ADR-DOC-18 | HCM-07 §12–17 | Metadati allegati e ricevute client, storico/audit separati, outbox, indici mirati e ricerca SQL. | Nessun NoSQL o motore ricerca esterno iniziale; cancellazione lecita deve propagarsi. | D — test dedup, query, retention, recovery. |
| ADR-DOC-19 | HCM-08 §2–6 | REST /api/v1, contratto OpenAPI, versionamento risorse, idempotenza e formato errori; conferme rivalidate server-side. | Non usare sola ETag per proteggere disponibilità concorrenti; no provider call sotto lock. | D — test contratto e concorrenza. |
| ADR-DOC-20 | HCM-08 §8–11 | Contratto incrementale Android con ricevute di comando e recupero eventi; autorizzazioni e cursori limitati. | Nessun overwrite silente, dispositivo revocato non recupera accesso. | D — replay, scadenze, account cambio sede. |
| ADR-DOC-21 | HCM-08 §10/13 | Upload/download autorizzati, quarantena e adattatori separati; file non disponibile prima degli accertamenti. | URL firmati non devono consentire accesso cross-tenant; nessuna evidenza di licenze/provider testati. | D — prove scansione, revoca e scadenza. |
| ADR-DOC-22 | HCM-09 §2–9 | Architettura informativa per hub, Android, Direzione e gestore; componenti, menu, schede e wireframe testuali. | Non introdurre portale paziente o statistiche operatore; prototipi originali ancora da verificare. | D — test UX e accessibilità su dispositivi. |
| ADR-DOC-23 | HCM-09 §10–11 | Flussi task-based con conferma esplicita, conflitti, stato offline e consegna distinta da lettura. | Nessun nuovo obbligo telefonico, nessuna pubblicazione ritardata. | D — scenari FLOW e prove utenti. |
| ADR-DOC-24 | HCM-10 §3–8 | Separazione ambienti, container OCI/Docker Compose, rete e credenziali distinte; topologia di riferimento senza sizing definitivo. | No Kubernetes/failover automatico iniziali; nessun acquisto cloud. | D — test ambienti, load, costi. |
| ADR-DOC-25 | HCM-10 §10–13 | Gate CI/CD con staging e approvazione umana; rollback, migrazioni compatibili, monitoraggio e ripristino. | Nessun rilascio autonomo degli agenti; RPO/RTO preliminari, non SLA. | D — restore reale, prove compatibilità e deployment. |
| ADR-DOC-26 | HCM-10 §14–17 | Dimensionare solo dopo benchmark; readiness, riserva urgente e condizioni degradate esplicite. | Non rinviare funzionalità o sicurezza per risparmiare infrastruttura. | D — misure, budget e approvazione titolare. |
| ADR-DOC-27 | HCM-11 §2–7 | Coorti temporali, denominatori e distinzione pianificato/stimato/effettivo; aggregare numeratori/denominatori, trattare null esplicitamente. | Niente ranking individuale o qualità clinica; dati effettivi mancanti non stimati silenziosamente. | D — riconciliazione con fatti e test numerici. |
| ADR-DOC-28 | HCM-11 §8 | Attribuzione costi comuni con quote per durata concordata, residui non attribuiti, tassi storici e chilometri per mezzo una volta. | Non equivalgono a costi contabili o causalità marginale; nessun prezzo inventato. | D — conservazione quote e validazione costi. |
| ADR-DOC-29 | HCM-11 §9–12 | Confronti multisede entro azienda, KPI on demand, cache e protezione priorità, limiti privacy. | Non sommare percentuali né duplicare operatori con più qualifiche; nessuna raccolta GPS aggiuntiva. | D — benchmark/report, verifica privacy e missing. |

### 6.1 Scelte tecniche vigenti e componenti candidati

Le tecnologie portanti di HCM-02 8.1.1–8.1.20 sono registrate già nelle 20 schede della sezione 3.8. La tabella HCM-05 §4 qui ripresa distingue scelte vigenti da candidati, senza trasformare esempi in acquisti o versioni definitive.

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

**Regola di adozione:** per ciascun candidato selezionato, aprire una scheda ADR tecnica successiva con versione esatta, motivazione, alternativa, verifica licenze/compatibilità, impatto privacy/costi, esito di test e data di adozione; mantenere lo stato C finché il gate non è superato. I dettagli proposti in HCM-05 non sono prova di installazione o compatibilità. In caso di differenze tra un candidato e una decisione architetturale vigente, la decisione architetturale non cambia automaticamente.

## 7. Registro delle questioni aperte e condizioni di chiusura

La tabella seguente preserva gli ID generali di HCM-02 §G. L'esistenza di una bozza tecnica successiva non implica la chiusura del corrispondente TBD. Per esempio HCM-11 contiene formule, ma la loro validazione è ancora da effettuare; HCM-07/08 contengono strutture e contratti, ma non DDL e OpenAPI eseguiti. Lo stato chiuso del TBD-15 riguarda solo accesso e perimetro di HCM-01. Il TBD-16 è aperto per verifica letterale delle fonti e per la numerazione. Il registro conserva le lavorazioni senza trasformarle in domande da rivolgere automaticamente all'utente.

| ID generale | Oggetto | Destinazione / condizione originale | Stato in HCM-12 |
|---|---|---|---|
| TBD-01 | Misura ritardi urgenti, soglie individuali/globali, confini e criteri di assorbimento. Il massimo assoluto non è superabile per deroga ordinaria. | HCM-03/06/14; benchmark e scenari, validazione limiti. | Aperto |
| TBD-02 | Dettaglio flusso amministrativo e registrazione verifica pazienti; responsabilità già stabilita. | HCM-03/09; specificare passaggi osservabili senza creare nuovi ruoli. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-03 | Casi di riassegnazione critica offline, destinatari e registrazione dell'avvenuta comunicazione. | HCM-03/08/09; almeno cambio operatore/assegnazione che può causare doppia visita, verificare casi limite e idempotenza. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-04 | Matrici complete di stati/transizioni separate richiesta, visita, proposta, fattibilità, eseguibilità. | HCM-03/07/09; preservare stati e regole consolidati. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-05 | Modellazione cause/trigger di infattibilità e conflitti, priorità e dedup. | HCM-03/06/07/08; imprevisti già definiti, dettaglio formalizzazione. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-06 | Metrica di continuità per ricorrenze, trattamento multioperatore e conteggi. | HCM-06/11; ricorrenze e preferenza già definite. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-07 | Coefficienti costo, penalty attesa lunga, tolleranza ricorrenze, tie-break risorse a parità esatta, stabilità e miglioramento minimo. | HCM-06/14; nessuna alterazione della gerarchia generale. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-08 | Condizioni puntuali di avanzamento/arresto della ricerca urgente, scenari di riorganizzazione/fallback e motivazioni. | HCM-03/06; ordine territorio/sede già definito; nessun automatismo interaziendale. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-09 | Scadenze massime sessioni web/app/offline, rinnovi, clock e durata cache. | HCM-04/07/08; analisi rischio e test continuità. | Aperto |
| TBD-10 | Ordine di sync/revoca/wipe, trattamento eventi pendenti, errori, dispositivo compromesso o aggiornamento obbligatorio. | HCM-04/08/14; evitare perdita evitabile, preservare dati ufficiali e sicurezza. | Aperto |
| TBD-11 | Schema dettagliato storico e audit, campi, filtri, indici, eventi e minimizzazione. | HCM-04/07; ruoli e perimetro già stabiliti. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-12 | Modalità rettifica e procedure GDPR, delega/controlli, terzi, cancellazione e anonimizzazione tecnica. | HCM-04/07/08; verifica con responsabilità privacy. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-13 | Liceità GPS e monitoraggio dipendenti, DPIA/adempimenti applicabili, pause/fuori turno, retention per categorie, legal hold, backup e fornitori/trasferimenti. | HCM-04/10; verifica giuridica prima di attivazione reale, nessuna dichiarazione di conformità anticipata. | Aperto |
| TBD-14 | Dettaglio intervalli veicolo, disponibilità e sincronizzazione equipaggi; regola di assegnazione già ricostruita da 3.1.2. | HCM-03/06/07; il precedente dubbio di assenza totale del requisito è risolto sul riepilogo, non sulla trascrizione integrale. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-15 | Verifica HCM-01 (precedente gap). | File recuperato e confrontato nella presente revisione; chiuso per accesso e coerenza di perimetro sul materiale disponibile. | Chiuso documentale; nessuna attestazione di release |
| TBD-16 | Recupero dello storico originario e prototipi, controllo numerazione e scelte superate. | Copertura del riepilogo 192/192 ora verificata; verifica letterale delle fonti originarie resta aperta, da HCM-12/13. | Aperto — fonte integrale |
| TBD-17 | Modello matematico, DB/API, cloud, benchmark e sicurezza sperimentale. | HCM-05–08/10/14/15; dettaglio tecnico ancora da produrre. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-18 | Valori buffer/min/max, soglie rientro/ritardo/GPS stale, preparazione mezzo, retry e orari controlli, presenza chat. | HCM-03/06/09/14; mantenere 15 min slot, orizzonte 7 gg e controllo D-1 ore 16 come scelte riportate, con configurabilità prevista. | Aperto |
| TBD-19 | GPS hardware/SIM, configurazione Traccar o implementazione candidata, frequenza, accesso/retention servizio, qualità e costi. | HCM-05/08/10, subordinato a TBD-13. | Aperto |
| TBD-20 | Import Excel: formati esatti, codici operatori, matching, casi dati mancanti, mapping e confini periodo. | HCM-07/08/09/14; esempi sintetici, nessun parser universale. | Aperto |
| TBD-21 | Cataloghi iniziali standard, requisiti minimi onboarding e granularità attivazione sito/azienda. | HCM-03/07/09; determinare minimi coerenti con risorse necessarie. | Aperto |
| TBD-22 | Matrice permessi e scope per operazione, recupero ultimo account Direzione, provider email, link/password temporanee, 2FA, soglie audit/rate limit. | HCM-04/07/08; non modificare 2FA facoltativa o sessioni multiple senza decisione esplicita, ma evidenziare rischio in verifica sicurezza. | Aperto |
| TBD-23 | Android minimo, compatibilità, Keystore/cache locale, formato allegati e limiti, OCR e policy notifiche. | HCM-05/08/09/14; prototipi da recuperare, test dispositivi reali. | Aperto |
| TBD-24 | Dizionario KPI, denominatori, unità, attribuzione per qualifica/sede/periodo, stime vs effettivi, costi e margini storici. | HCM-11/14; nessun ranking individuale. | Aperto / dettaglio documentale disponibile, da validare |
| TBD-25 | Provider, servizi SEE, dimensionamento e costi, licenze/versioni dipendenze, termini e cache Google, sicurezza e frequenze test/backup/restore. | HCM-05/08/10/14; non dare per verificati provider o costi. | Aperto |
| TBD-26 | Formulazioni, limiti differenziati dei solver, thread, quality stop, benchmark e soglie prestazioni. | HCM-06/14; target iniziali non definitivi, timeout senza soluzione non prova infattibilità. | Aperto |
| TBD-27 | Roadmap esecutiva, risorse, tempi, budget, strategia CI/CD e configurazione Agent Harness. | HCM-15/16; dopo consolidamento funzionale e prima del codice. | Aperto |

### 7.1 Rinvii ai registri tecnici locali

Gli identificativi locali sono sottoquestioni del registro generale, non nuove decisioni aziendali. Per chiuderli fare riferimento alla sezione originaria, all'evidenza di test e alle responsabilità ivi indicate. La tabella mappa il perimetro di ciascun registro; non presume una relazione uno-a-uno tra ID locali e generali.

| Documento e sezione | Oggetti | TBD generali correlati |
|---|---|---|
| HCM-03 §17 | Soglie, workflow, stati, equipaggi, offline, sicurezza, parametri e fonti | 01–14, 16–27 secondo pertinenza |
| HCM-04 §14 | Scadenze, wipe, audit, privacy, GPS, scope, recupero ultimo D, rischio 2FA | 09–13, 16, 19, 22, 23, 25 |
| HCM-05 §20 | Dipendenze, motore, transazioni, API, Android, fornitori, osservabilità e rilascio | 01, 03–14, 16–19, 22–27 |
| HCM-06 §16 | Parametri del solver, buffer, soglie, tolleranze, spareggi e stime | 01, 06–08, 14, 18, 19, 25, 26 |
| HCM-07 §19 | Schema, chiavi, cardinalità, regole transazionali, metadati e retention | 04, 05, 09–14, 20–25 |
| HCM-08 §16 | API-TBD: contratti, sincronizzazione, quote, servizi e revoche | 02–05, 09–14, 17–25 |
| HCM-09 §14 | UX-TBD: prototipi, accessibilità, menu, terminologia, permessi, sync | 02–04, 09–10, 13, 16, 18–24 |
| HCM-10 §18 | INF-TBD: provider, dimensione, release, DR, GPS e IAM | 09, 10, 13, 17, 19, 22–23, 25–27 |
| HCM-11 §15 | TBD-STAT: coorti, misure, allocazione, qualità, contratto e privacy | 06, 11–14, 17, 19, 24–26 |

I valori già consolidati non vanno riaperti in nome della calibrazione: due priorità, cinque migliori slot ordinari, griglia 15 minuti per gli inizi pianificati, massimo tre scenari dove previsto, orizzonte generale 7 giorni (non limite prenotazioni) e controllo D-1 ore 16 con le configurabilità previste. Le soglie esemplificative del costo, dei tempi di risposta o dei tempi di solver, gli obiettivi RPO/RTO e le frequenze candidate non sono SLA o default di produzione. Non fissare valori di legge sulla base di analogie. I dati reali di costo/ricavo spettano alla Direzione nei limiti del perimetro.

## 8. Rischi, blocchi ed escalation

| ID | Rischio o ambiguità | Azione e condizione | Escalation |
|---|---|---|---|
| RISK-01 | Storico originale/prototipi incompleti, numerazione 2.1.15 divergente | Conservare fonti, marcare l'incertezza, confrontare ogni nuova evidenza | Solo divergenza sostanziale non riconciliabile |
| RISK-02 | 2FA facoltativa, sessioni persistenti e accesso a dati operativi | Threat model, test token/revoche, valutazione rischio | Obbligo 2FA o cambi significativi di policy al titolare |
| RISK-03 | Riassegnazione offline e potenziale doppia visita | CON-02; accertamento comunicazione e gate eseguibilità | Se serve nuovo obbligo operativo, sottoporre |
| RISK-04 | Revoca/wipe non ricevibili offline; eventi non sincronizzati | Titolo finito, riconciliazione, minimizzazione, test device | Compromesso sostanziale sicurezza/continuità |
| RISK-05 | GPS veicolare e monitoraggio personale anche indiretti | Verifica giuridica, minimizzazione in tutti i sistemi, tracker candidato, niente GPS reale prima del gate | Trattamento reale e responsabilità privacy competenti |
| RISK-06 | Isolamento tenant e sede, privilegi operativi e chat | Test RLS/job/pool/exports; no accesso tecnico implicito | Qualsiasi ampliamento sostanziale dei permessi |
| RISK-07 | Conferme concorrenti, nuovo Excel o guasto | Validator, protezioni transazionali, distinzione fattibilità/conferma | Nuove deroghe ai vincoli richiedono approvazione |
| RISK-08 | Solver, integrazioni o quote non garantiscono fattibilità/costo | Benchmark, classificazione timeout, nessuna stima inventata; costi misurati | Scostamento sostanziale target, scelta provider o spesa |
| RISK-09 | Backup ripristina dati cancellati o audit contiene dati non necessari | Procedure di restore, legal hold, retention e test cancellazioni | Verifica privacy e adempimenti prima del reale |
| RISK-10 | KPI parziali, attribuzioni e tassi mancanti | Null/coverage espliciti, metodologia validata, niente ranking | Nuova raccolta dati o modifica responsabilità |
| RISK-11 | Dipendenze/librerie candidate o Android reale non compatibili | Spike, CI, licenze e dispositivi reali | Cambio stack portante se sostanziale |
| RISK-12 | Documenti presenti ma nessuna prova di software funzionante | HCM-14 test eseguibili, HCM-15 attività, HCM-16 governance | Rilascio produzione richiede approvazione umana e gate |

Non emerge una decisione sostanziale che debba essere presa subito per redigere HCM-13. Le approvazioni sopra non sono risolte dalla delega di consolidamento e saranno indispensabili quando ricorrono le rispettive condizioni. Non è stato effettuato un nuovo audit legale o di sicurezza. Nessun dato personale reale, credenziale, costo effettivo o acquisto è necessario per il presente registro.

## 9. Governance delle revisioni e delle decisioni

| ID | Regola | Fonte |
|---|---|---|
| GOV-01 | Git privato come futura fonte ufficiale; documenti Markdown, SemVer, ID stabili; mantenere storico. | HCM-02 §I; HCM-05 §16 |
| GOV-02 | Un agente AI non cambia autonomamente un requisito approvato. Formalizzazioni non sostanziali sono ammesse se tracciate, esplicitate e compatibili. | HCM-02 §I; HCM-04 §14 |
| GOV-03 | Per nuove decisioni con impatto significativo su perimetro, costo, modalità operative, trattamento dati o responsabilità coinvolgere il titolare; non utilizzare una precedente delega come autorizzazione generale. | HCM-02 §G/I; HCM-03 §17 |
| GOV-04 | Niente cancellazione o riuso di ID storici; sostituzione mediante riferimento bidirezionale, ragione, versione e test da aggiornare. | HCM-02 §C/H/I |
| GOV-05 | Prima della progettazione esecutiva condotta dagli agenti e comunque prima del codice predisporre HCM-16; HCM-05–11 sono bozze di progettazione logica, non autorizzazione allo sviluppo. | HCM-02 §I; HCM-05 §20 |
| GOV-06 | Ogni attività di sviluppo rinvia a requisito, test ed evidenza. DoD include interfacce, backend, database, sicurezza, errori, prestazioni, test e documentazione ove pertinenti. | HCM-02 8.1.19–20; HCM-05 §20 |
| GOV-07 | Pipeline di Continuous Delivery con gate automatici, staging, approvazione umana, rollback e verifica post-rilascio. | HCM-10 §10–17 |
| GOV-08 | Nessun MVP funzionalmente incompleto; si rinvia il dimensionamento cloud definitivo, non le funzionalità, l'architettura o la sicurezza. | HCM-01; HCM-02 §B/8.1.20 |

### 9.1 Procedura di modifica (formalizzazione D)

1. Aprire una proposta con ID non riutilizzato e riferimenti a decisioni/requisiti/documenti impattati; riportare la regola attuale, la nuova regola, la ragione e le alternative considerate.
2. Determinare se si tratta di correzione editoriale, formalizzazione tecnica compatibile, chiusura di TBD o modifica sostanziale. Un errore tecnico non costituisce di per sé autorizzazione ad alterare la funzionalità.
3. Per modifiche sostanziali, acquisire decisione esplicita del titolare prima di sostituire la regola. Per questioni giuridiche e di sicurezza acquisire anche le verifiche di competenza; non promettere conformità sulla base di un testo.
4. Registrare esito, stato, data e riferimento verificabile all'approvazione/evidenza. Se respinta o superata, conservare motivazione e rinvio al successore. Non inventare approvazioni o date retroattive.
5. Aggiornare in modo coordinato HCM-02 e i documenti derivati pertinenti; aggiornare HCM-13, test HCM-14 e attività HCM-15. Prima di chiudere una modifica rilevante controllare i riferimenti e gli eventuali conflitti; le evidenze di test non vanno confuse con la loro pianificazione.

### 9.2 Modello scheda per una decisione futura

```markdown
ID: [DEC/ADR nuovo, stabile]
Titolo:
Data di registrazione:
Stato: proposta | candidato | approvata | respinta | superata | TBD
Fonte e riferimento verificabile:
Contesto e problema:
Regola precedente (ID/versione):
Alternative effettivamente considerate:
Decisione e motivazione:
Effetti su perimetro, costi, utenti, privacy, sicurezza e dipendenze:
Tipo: editoriale | tecnico compatibile | TBD | sostanziale
Autorizzazione richiesta e relativa evidenza:
Requisiti/documenti/test da aggiornare:
Condizione di validazione e prova:
Sostituisce / è sostituita da:
```

Il modello è una convenzione di governance proposta. Non creare un pannello di gestione delle decisioni nel prodotto: il registro appartiene alla documentazione del repository.

## 10. Collegamento con HCM-13–16 e condizioni di avanzamento

| Documento | Uso del presente registro | Condizione |
|---|---|---|
| HCM-13 — Matrice di tracciabilità | 192 riferimenti primari, 21 requisiti trasversali, REV-H12, ADR-DOC e TBD; collegare specifiche e test senza doppio conteggio. | Stato implementazione ed evidenza inizialmente non eseguiti. |
| HCM-14 — Strategia di testing | Derivare prove atomiche e integrate, generatori sintetici, criteri di accettazione, benchmark e gate. | Non trasformare target preliminari in risultati o SLA. |
| HCM-15 — Roadmap | Pianificare secondo dipendenze e milestone vigenti, chiusura TBD, staffing e approvazioni. | Nessun impegno temporale/economico arbitrario. |
| HCM-16 — Agent Harness | Tradurre GOV, autorità fonti, disciplina change control, accessi e gate in regole operative dell'agente. | Configurazione prima della progettazione esecutiva agentica e del codice; nessun accesso automatico produzione. |

## 11. Verifica documentale e revisioni

Controlli meccanici eseguiti durante la produzione: 192 riferimenti primari distinti, corrispondenza esatta riferimento→ID con l'indice E di HCM-02, 21 ID trasversali distinti con gruppi CON-01–07, assenza di ID REQ duplicati tra le due categorie, conteggi per macrosezione conformi alla fonte, ripresa dei 27 TBD generali, elenco delle precedenze di HCM-02 §H. Controlli di contenuto limitati alle sezioni consultate; nessuna attestazione indipendente dell'intera conversazione originaria. Le 29 ADR-DOC rappresentano schede di sintesi delle formalizzazioni già documentate, non una certificazione che ogni scelta tecnica minore di ogni documento sia stata censita separatamente. La futura HCM-13 dovrà espandere i rinvii a specifiche e test puntuali.

| Versione | Data | Variazione | Stato |
|---|---|---|---|
| 1.0.0-draft | 2026-11-29 | Registro delle 192 voci, 7 CON (21 REQ trasversali), precedenze, 29 ADR-DOC, TBD, rischi e governance. | Bozza consolidata; verifica integrale delle fonti e validazione tecnica aperte. |
| 1.0.0-draft.2 | 2026-12-01 | ADR-DEV-01 approvata; aggiornamento riferimenti alla baseline. | V/TBD per ambiente di sviluppo; requisiti invariati. |

## 12. Decisione successiva alla prima stesura — ADR-DEV-01

| Campo | Valore |
|---|---|
| Identificativo | ADR-DEV-01 (governance dell'ambiente di sviluppo, separata da ADR-DOC-01–29) |
| Data e autorità | 1 dicembre 2026 — conferma esplicita del titolare in conversazione («conferma questa scelta dell'ibrido e modifica i documenti da modificare») |
| Stato | V/TBD: strategia approvata; idoneità tecnica, sicurezza e costi non ancora verificati |
| Contesto | MacBook Air M1 2020, 8 GB; macOS 26.1; 6,4 GiB liberi al rilevamento. Obiettivo: ambiente persistente, massimo controllo Harness, uso selettivo del cloud per carichi pesanti e lavoro remoto |
| Decisione | Local-first ibrido adattivo: Mac per authoring leggero e test mirati entro ambiente isolato; Claude Cloud complementare; GitHub privato e CI indipendente obbligatori; Android fisico per collaudo; nessuna VM acquistata adesso |
| Sostituisce | Raccomandazione preliminare Cloud-first del rapporto BOOT-02 del 29/11/2026. Non sostituisce 8.1.13–20, nessun CON, nessun requisito funzionale |
| Alternative | Solo macOS nativo non isolato: escluso per confine agenti; cloud-first: fallback se locale non idoneo; VM/Codespaces: eventuale alternativa dopo evidenze e approvazione costi |
| Ragioni | Persistenza del setup, maggiore controllo strumenti, hardware disponibile ma RAM/disco limitati; nessun risparmio diretto di token garantito |
| Impatti | HCM-05 §21, HCM-10 §19, HCM-14 §18, HCM-15 §12, HCM-16 §16.11/16.17–18; HCM-13 allineamento integrità; rapporto BOOT-02 e manifest aggiornati |
| Gate | Prima installazione pesante: rivalutare spazio. Prima uso del repo reale: confini, termini, credenziali, rete, POC e ammissioni. H0 precede M01. Se locale non supera gate, stop locale e fallback remoto autorizzato |
| Aspetti aperti | Runtime e versioni, limiti risorse, compatibilità ARM64/x86_64, piano Claude/GitHub, costi, plugin e performance. Nessun nuovo acquisto o accesso a servizi autorizzato implicitamente |
| Verifica | POC-01–20 aggiornati e prove locali LPOC-01–06; benchmark HCM-16; stato NOT_RUN salvo inventario diagnostico iniziale |

La decisione riguarda esclusivamente il processo di sviluppo e non appartiene alle 192 voci funzionali numerate o ai 213 REQ. Le 29 ADR-DOC della prima stesura rimangono inalterate. I file precedenti sono conservati come fotografia storica; i nuovi hash identificano la baseline candidata aggiornata. L'autorizzazione alla strategia non equivale a H0, né a validazione semantica integrale della baseline.

**Fine del documento HCM-12.**
