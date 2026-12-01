# HCM-09 — Interfacce e flussi utente

**Progetto:** HomeCare Management 2.0  
**Versione:** 1.0.0-draft  
**Data:** 29 novembre 2026  
**Stato:** specifica di interazione preliminare; non mockup approvato, non codice implementato  
**Destinatari:** progettazione UX/UI, sviluppo web e Android, QA, responsabili funzionali, Agent Harness.

## 1. Scopo, fonti e autorità

HCM-09 traduce i requisiti in schermate, componenti, percorsi decisionali e condizioni osservabili. Non introduce servizi nuovi, non modifica il modello dei ruoli e non prescrive un'estetica definitiva. Le scelte di navigazione, le denominazioni dei componenti e gli identificativi `UI-*`/`FLOW-*`/`UXT-*` sono proposte ingegneristiche documentali coerenti con il perimetro vigente.

Fonti consultate nel workspace: HCM-01 (visione), HCM-02 v1.0.0-draft.2 (requisiti), HCM-03 (regole operative), HCM-04 (ruoli e sicurezza), HCM-05 (architettura), HCM-06 (ottimizzazione), HCM-07 (dati), HCM-08 (API). HCM-02 rimane il riferimento normativo per gli ID REQ; HCM-03 e HCM-04 per le regole e i permessi; HCM-05–08 per i contratti tecnici preliminari. Le sette riconciliazioni CON-01–07 prevalgono sulle interpretazioni precedenti incompatibili. Non elevare un dettaglio di layout a nuovo vincolo aziendale. In caso di conflitto fermare la modifica interessata e registrare la discrepanza, non inventare un endpoint o un requisito.

Convenzioni: D = Direzione/Admin aziendale; A = amministrativo operativo; O = operatore; GP = gestore piattaforma. D può operare nei contesti previsti da HCM-04; A con delega esercita soltanto i permessi esplicitamente attribuiti. Le sigle `S`, `T`, `M`, `P` nei rinvii REST sono esattamente i prefissi simbolici definiti in HCM-08; non sono URL letterali. Ogni azione scrivente è soggetta alla validazione backend, anche se il client mostra già un controllo. I nomi degli stati qui riportati sono etichette UX, non nuovi enum del database. I diagrammi sono schemi di interazione, non schermate definitive.

## 2. Principi di interazione e sistema visivo

**UI-PR-01 — Contesto esplicito.** L'hub mostra sempre azienda e sede corrente; D/A non lavorano su più sedi contemporaneamente. Eccezioni: notifiche autorizzate dello stesso tenant e analisi multisede esclusivamente direzionali. Cambio sede annulla richieste obsolete, chiude sottoscrizioni del vecchio contesto e invalida le proiezioni pertinenti; non mostrare neppure temporaneamente dati precedenti. Una bozza rimane nella sede di origine. O vede la propria sede effettiva determinata dal server, non può sceglierla arbitrariamente. GP è in un'area separata, non entra automaticamente nell'hub aziendale. (REQ-HUB-016, REQ-HUB-017, REQ-STA-002, REQ-CHT-014, REQ-CFG-001, REQ-ARC-005.)

**UI-PR-02 — Controlli orientati all'azione.** Una schermata distingue lettura, proposta, anteprima e conferma. La conferma è esplicita, contestualizzata, mostra risorse/tempi interessati e non viene sostituita da una checkbox generica di responsabilità. Conferme pericolose richiedono motivo solo dove previsto. Disabilitare invio ripetuto e conservare l'identificativo idempotente; un timeout non equivale a fallimento certo. A fronte di risposta persa recuperare l'esito autorevole. Niente indicazione ottimistica di conferma riuscita prima del commit. (REQ-HUB-003, REQ-HUB-009, REQ-HUB-011, REQ-ARC-017.)

**UI-PR-03 — Leggibilità.** Proposta: sistema visivo unitario con gerarchia di titoli, label permanenti, spaziatura coerente, icone accompagnate da testo quando ambigue e una sola azione primaria per passo. Colori semantici accompagnati da simboli e testo, non unico mezzo per distinguere stato/gravità. Nome e logo aziendali personalizzabili, nessuna palette per tenant, nessun white label. Componenti comuni: shell, header, pulsanti, input validati, tabella, filtri, card, badge testuali, pannello laterale, dialogo di conferma, calendario, mappa, timeline, stato job, stato connessione, anteprima allegato. La scelta puntuale di font, palette e densità non è ancora definitiva. (REQ-CFG-005, REQ-ARC-003, REQ-ARC-004.)

**UI-PR-04 — Accessibilità e operatività sul campo.** Target progettuale proposto: WCAG 2.2 AA per il web e verifiche native equivalenti per Android, da validare mediante audit e test. Tastiera, focus visibile, ordine logico, label e messaggi annunciabili, contrasto sufficiente, alternative tabellari alle mappe e ai grafici, testo scalabile e touch target adeguati. Drag/resize della dashboard deve avere alternativa utilizzabile senza trascinamento. Non perdere contenuto al ridimensionamento del testo. Android privilegia leggibilità all'aperto, azioni grandi, poche digitazioni e assenza di interazioni che richiedano attenzione durante la guida; nessuna notifica impone risposta immediata. Non è un'attestazione di conformità.

**UI-PR-05 — Privacy by interface.** Minimizzare proiezioni e dati nelle notifiche, nessun dato clinico, nessuna nota interna o lista globale pazienti su O. Non anticipare autorizzazioni tramite cache, breadcrumb, conteggi, autocomplete, anteprime, messaggi di errore o link diretti. Nascondere azioni non ammesse e verificare comunque l'accesso a ogni apertura e comando. Non mostrare credenziali, segreti, token o payload tecnici; i messaggi diagnostici utilizzano riferimenti sicuri. Nessun controllo di produttività individuale. (REQ-REQ-001, REQ-HUB-019, REQ-REP-008, REQ-SEC-001, REQ-ARC-005.)

**UI-PR-06 — Data e ora.** Visualizzare orari nel fuso operativo della sede, con data e fuso espliciti quando necessari, usare le convenzioni di HCM-07/08 e non interpretare timestamp locali come assoluti. Usare orari distinti per concordato, stimato ed effettivo. Mostrare data di ultimo aggiornamento e fonte per stime/posizioni. Non arrotondare i tempi reali alla griglia prenotazioni. Non visualizzare un ETA scaduto come posizione attuale. (REQ-SCH-001, REQ-SCH-002, REQ-SCH-003, REQ-OPT-008, REQ-OPS-010.)

## 3. Architettura informativa

### 3.1 Hub amministrativo (A; D se autorizzato nel contesto operativo)

| Area di navigazione proposta | Destinazioni | Note |
|---|---|---|
| Home | Dashboard operativa | Moduli personali, alert obbligatori. |
| Pianificazione | Richieste, calendario/tabella visite, dettaglio, proposte e conflitti | Un flusso coerente, non un centro crisi separato. |
| Risorse | Operatori, turni, import Excel, veicoli, dotazioni/checklist | Ambito sede, import e disponibilità autorevoli. |
| Pazienti | Ricerca e anagrafica minima | Nessuna cartella clinica, nessun archivio attivo/inattivo. |
| Comunicazioni | Dashboard chat, conversazioni, archivio, annunci | No gestione telefonica. |
| Storico | Storico operativo, export operativi | Non audit sicurezza, non statistiche. |
| Impostazioni | Profilo/sicurezza, viste, account gestibili, configurazione se autorizzata | Sottosezioni dipendenti dai permessi. |

Header persistente: logo/nome, azienda/sede, ricerca globale semplice, campanella, profilo, indicatore di connessione. Il menu non deve duplicare funzionalità con versioni incoerenti. Link interni conservano il contesto autorizzato, non contengono dati personali nella URL. Alert contestuali nelle sezioni rilevanti e centro notifiche globale di tenant filtrato.

### 3.2 Direzione (D)

Accesso distinto a Statistiche (dashboard, indicatori, report e parametri economici), Sicurezza (audit, anomalie, account e autorizzazioni) e Configurazione (aziende/sedi di competenza, cataloghi, parametri, onboarding). Gli strumenti GDPR possono comparire anche per A con delega attiva e scope valido. La presenza di una sezione in navigazione non implica autorizzazione a tutte le azioni interne. Nessuna vista statistica accessibile ad A, neppure via export, URL diretto o delega.

### 3.3 App Android (O)

Dock persistente con **Agenda – Mappa – Checklist – Chat – Profilo**. Home all'apertura = agenda del giorno. Campanella nell'header apre il centro notifiche, non un sesto tab. Le schermate di dettaglio mantengono il comportamento di navigazione previsto dal prototipo; il tasto indietro ritorna al contesto precedente senza perdere data o filtri. Agenda, mappa e checklist condividono la data quando pertinente; il cambio data deve essere esplicito. Profilo non contiene un veicolo fisso assegnato o un riepilogo di prestazioni. Nessun tab pazienti, nuova richiesta, statistiche o gestione telefonica. (REQ-APP-001–012; tracciabilità puntuale in §15.)

### 3.4 Gestore piattaforma (GP)

Pannello separato e poco frequentato: elenco aziende con metadati tecnici minimi, creazione azienda, impostazioni account aziendale (inclusa rara disattivazione). Non un dashboard aggregato operativo. Nessuna visibilità automatica su pazienti, visite, turni, GPS, chat o statistiche dei tenant. L'attivazione produce lo stato tecnico e il primo account D; l'onboarding aziendale avviene nel contesto D.

```mermaid
flowchart TD
  AUTH[Accesso e verifiche] --> R{Ruolo autorizzato}
  R -->|GP| P[Pannello piattaforma]
  R -->|D/A| S[Selezione azienda e sede]
  R -->|O| O[Agenda Android]
  S --> H[Hub operativo]
  S -->|Solo D| D[Statistiche e sicurezza]
  S -->|Permesso valido| C[Configurazione e strumenti GDPR]
  O --> M[Mappa]
  O --> K[Checklist]
  O --> CH[Chat]
  O --> PR[Profilo]
```

## 4. Catalogo schermate — autenticazione e contesto

| ID | Schermata | Elementi e comportamento | Contratto HCM-08 |
|---|---|---|---|
| UI-AUTH-01 | Login | Username/password, errore generico; passaggio challenge se richiesto. Sessione persistente entro validità; nessun timeout di inattività aggiunto. | `/auth/login`, `/me` |
| UI-AUTH-02 | Cambio password iniziale e 2FA | Se richiesti dal server, percorso obbligatorio prima dell'accesso. TOTP facoltativa nella policy vigente, non aggirabile se attiva. | `/auth/password/initial-change`, `/auth/totp/verify` |
| UI-AUTH-03 | Recupero accesso | Email verificata, esito pubblico generico, link monouso, password nuova; non rimuove 2FA o sospensione. | `/auth/recovery/start`, `/auth/recovery/complete` |
| UI-AUTH-04 | Selettore contesto | Solo D/A, lista di aziende/sedi autorizzate, conferma, nome sede in header. In caso di perdita di autorizzazione torna alla selezione o all'accesso, senza dati residui. | `/me`, `/me/context`, `T/sites` |
| UI-AUTH-05 | Profilo sicurezza | Verifica email, cambio password, attivazione/disattivazione TOTP secondo policy, gestione proprie sessioni, logout. | `/me/password/change`, `/me/email/verification/start`, `/me/totp/setup`, `/me/sessions` |
| UI-AUTH-06 | Sessioni | Tipo dispositivo, OS, ultima attività, corrente; revoca individuale o altre sessioni. Nessun numero massimo imposto. | `/me/sessions`, `/me/sessions/revoke-others` |
| UI-AUTH-07 | Accesso non disponibile | Account sospeso/disattivato, titolo offline scaduto, aggiornamento obbligatorio o autorizzazione assente; descrizione minima e percorso autorizzato. Non riattivare accesso da UI. | `/me`, `M/sync/handshake` |

Non introdurre autenticazione sociale, auto-registrazione o gestione credenziali via email non autorizzata. La modalità sicura di consegna della password temporanea è da definire in HCM-04/08; l'interfaccia non mostra la password dopo la creazione o nei log. L'eventuale biometria Android è sblocco locale, non 2FA server.

## 5. Hub amministrativo — organizzazione delle schermate

### 5.1 Dashboard, calendario, ricerca e notifiche

| ID | Schermata | Dati e interazioni | Contratto HCM-08 |
|---|---|---|---|
| UI-HUB-01 | Dashboard | Riepilogo operativo attuale, calendario, mappa, visite, operatori/veicoli, alert. Personalizza spostamento, ridimensionamento, mostra/nascondi moduli e reset; salva per autore/sede. Alert critici sempre visibili. | `S/dashboard`, `S/dashboard-preference` |
| UI-HUB-02 | Calendario visite | Giorno/settimana, filtri condivisi con tabella, visite confermate, risorse, stato e alert. Dettaglio tramite selezione, non salvataggio diretto del drag. | `S/visits` |
| UI-HUB-03 | Tabella visite | Colonne selezionabili/ordinabili, filtri, ricerca contestuale, ordinamento e paginazione. Stesso giorno/range e selezione del calendario; nessun editor massivo. | `S/visits`, `S/saved-views` |
| UI-HUB-04 | Mappa operativa | Sede, unità/mezzi in servizio, posizione ultima valida, tempo e stato dato, itinerari autorizzati; dettaglio mezzo/visita. Se GPS non lecitamente attivo nessuna posizione live. | `S/logistics/vehicles` |
| UI-HUB-05 | Ricerca globale | Input semplice, invio ricerca, risultati per pazienti/visite/operatori/veicoli sede corrente; parziale case insensitive. Nessun autocomplete, typo matching o NL. | `S/search` |
| UI-HUB-06 | Notifiche | Gravità, origine sede, stato, categoria; raggruppamento e azione; lettura separata da risoluzione. Click su altra sede autorizzata = cambio esplicito del contesto e recheck. | `T/notifications`, `S/notifications/{id}/resolve` |
| UI-HUB-07 | Viste salvate | Nome, default, date dinamiche, colonne, filtri, sort; modifica, duplica, elimina, reset. Personali, per sede/sezione; non condivise. | `S/saved-views` |
| UI-HUB-08 | Bozze | Riprendi/scarta bozza personale anche dopo logout; mostra sede/versione e dati da rivalidare; nessuna riserva di risorse. | `S/drafts` |

Layout orientativo desktop (non mockup approvato):

```text
┌──────────────────────────────────────────────────────────────────────┐
│ HomeCare · Azienda / Sede ▼    Ricerca     Notifiche       Profilo    │
├─────────────┬────────────────────────────────────────────────────────┤
│ Home        │ Alert obbligatori · causa · sede · azione              │
│ Piano       ├─────────────────────────────┬──────────────────────────┤
│ Risorse     │ Calendario / visite         │ Unità sul territorio     │
│ Pazienti    │ filtri e data               │ posizione + aggiornamento│
│ Chat        ├─────────────────────────────┼──────────────────────────┤
│ Storico     │ Risorse disponibili          │ Attività da verificare   │
│ Impostaz.   │                              │                          │
└─────────────┴─────────────────────────────┴──────────────────────────┘
```

Dashboard non è un contenitore di KPI direzionali. Il numero di alert correnti, i mezzi in servizio e le visite operative sono proiezioni di lavoro, non classifiche o analisi storiche di produttività. Su schermi più stretti, pannelli impilati o pannello dettaglio a pagina intera; conservare accesso agli alert e non rimuovere azioni per sole ragioni di larghezza.

### 5.2 Pazienti, richieste e pianificazione

| ID | Schermata | Dati e azioni | Contratto HCM-08 |
|---|---|---|---|
| UI-REQ-01 | Anagrafica paziente | Nome/cognome/telefono, domicilio, citofono, piano/ascensore, parcheggio, note d'accesso, contatto eventuale. Ricerca e modifica minima. Nessun PAI, diagnosi, anamnesi, archivio attivi/inattivi. | `S/patients`, `S/addresses/geocode` |
| UI-REQ-02 | Richieste | Stato richiesta, priorità ordinaria/urgente, righe e occorrenze, scadenze, motivi non pianificabile; filtri e accesso al dettaglio. | `S/requests` |
| UI-REQ-03 | Nuova/modifica richiesta | Selezione sede (contesto obbligatorio), paziente, righe prestazioni, durata, qualifiche/numero, dotazioni, data/finestre, ricorrenza. Override per appuntamento senza alterare catalogo. Avviso duplicato non bloccante. | `S/requests`, `S/requests/{id}/duplicate-check`, `S/drafts` |
| UI-REQ-04 | Dettaglio richiesta | Stato e timeline, righe/occorrenze confermate e pendenti, motivi e scadenze, proposte, ricalcolo manuale dedup, conferma parziale, trasferimento non confermate ove ammesso. | `S/requests/{id}/occurrences`, `S/requests/{id}/retry-planning` |
| UI-REQ-05 | Slot ordinari | Cinque migliori slot per costo incrementale, non ordinati necessariamente per orario; a parità criterio definito in HCM-06. Data richiesta prima, altre date per prossimità, altri slot su richiesta. | `S/planning/slot-searches` |
| UI-REQ-06 | Proposte urgenti e imprevisti | Fino a tre scenari se previsto, livello ricerca, visita urgente, altre visite impattate, ritardi stimati, risorse, ragioni scarto, fattibilità. Nessun cambio automatico. | `S/planning/urgent-searches`, `S/planning/proposals` |
| UI-REQ-07 | Anteprima e conferma | Dati concordati, orari/risorse proposti, vincoli e alert, verifiche paziente pertinenti, selezione parti compatibili e conferma. Esito server distinto da proposta. | `S/planning/proposals/{id}/confirm` |
| UI-REQ-08 | Ricorrenze | Elenco occorrenze, modifica singola o dalla data in avanti con anteprima, annullamento singolo o termine definitivo. Nessuna sospensione/riattivazione. | `S/recurrences/{id}/preview-change`, `S/recurrences/{id}/apply-change`, `S/recurrences/{id}/terminate` |
| UI-REQ-09 | Trasferimento richiesta | Righe non confermate, sede destinataria stesso tenant e autorizzata, conferma, presa in carico lato destinazione. No trasferimento automatico o cross-company. | `S/requests/{id}/transfer`, `S/request-transfers/{id}/claim` |
| UI-REQ-10 | Correzioni domicilio | Confronta indirizzo/pin proposto dall'O e anagrafica; accetta/rifiuta con storico. Non riscrive visite confermate future automaticamente. | `S/address-correction-proposals`, `S/address-correction-proposals/{id}/resolve` |

**Regola di presentazione degli slot.** Mostrare l'orario proponibile, la data, la compatibilità e l'informazione sufficiente a concordarlo con il paziente. Non mostrare slot impossibili come selezionabili. Il dettaglio delle risorse è disponibile nelle fasi previste di assegnazione e anteprima, non trasformare la prenotazione in un editor di algoritmi o in un elenco di tutte le combinazioni operatori/mezzi. L'ordinamento economico rimane quello del backend; la UI non ricalcola o manipola il ranking e non espone punteggi economici direzionali non autorizzati. Se non esistono alternative, presentare una causa comprensibile e la permanenza della richiesta non pianificabile; non creare una visita confermata senza risorse. Se il calcolo è scaduto senza incumbent, non dichiarare l'impossibilità matematica. La disponibilità del paziente non ha un calendario dedicato: è verificata da A nel processo di accordo.

**Form richiesta, articolazione proposta:** identificazione → prestazioni → disponibilità e ricorrenza → ricerca → scelta → verifica paziente → conferma. Passi logici, non wizard rigido obbligatorio: salvare bozza mentre si lavora, permettere ritorno ai campi senza perdere quanto inserito, rivalidare dipendenze in caso di modifica. Durata standard, qualifiche e attrezzature sono precompilate dal catalogo; extra manuali e risorse aggiuntive sono specifiche della visita. Richiesta multiprestazione rimane un'unica richiesta con righe distinte. Il sistema segnala geocodifica ambigua, mostra candidati e richiede scelta verificata; non inventa un indirizzo valido.

### 5.3 Dettaglio visita, modifiche e storico

| ID | Schermata o pannello | Contenuto e comandi ammessi | Contratto HCM-08 |
|---|---|---|---|
| UI-VIS-01 | Dettaglio visita | Paziente, servizio, sede, domicilio snapshot, orari distinti, operatori/mezzi, dotazioni, stato, fattibilità, eseguibilità, consegna, note e istruzioni; azioni per stato. | `S/visits/{id}` |
| UI-VIS-02 | Modifica assistita | Pannello rapido o pagina completa; singola visita, cambia campi ammessi, verifica e anteprima; mostra conflitti e fino a tre alternative quando previsto. | `S/planning/manual-previews`, `S/planning/manual-previews/{id}/confirm` |
| UI-VIS-03 | Assegnazione assistita | Operatori/mezzi compatibili, vincoli di turno, itinerario/impianto equipaggio, impatto; nessuna forzatura vincoli duri. | `S/planning/manual-previews` |
| UI-VIS-04 | Conflitto concorrenza | Presenza editor, versione cambiata, nuova situazione e bozza propria recuperabile; nessun lock o merge silente. | `S/edit-presence`, `S/drafts`, `S/visits/{id}` |
| UI-VIS-05 | Modifica in corso | Solo note interne, istruzioni operative e stima residua/fine stimata. Dati di risorsa, servizio, indirizzo e inizio non editabili in questa fase. | `S/visits/{id}/notes`, `S/visits/{id}/remaining-estimate` |
| UI-VIS-06 | Cancellazione singola | Motivo e conferma, avviso liberazione risorse; nessuna proposta di ottimizzazione dedicata. Distingue singola occorrenza dal termine ricorrenza. | `S/visits/{id}/cancel` |
| UI-VIS-07 | Rettifica tempi effettivi | Valori originali/corretti, motivo, cronologia valida, anteprima, conferma; non altera accordo o ripianifica retroattivamente. | `S/visits/{id}/actual-time-corrections` |
| UI-VIS-08 | Riapertura | Completata per errore, motivo, compatibilità, avviso su effetti correnti, conferma. Mantiene inizio e fine invalidata, non duplica conteggio. | `S/visits/{id}/reopen` |
| UI-VIS-09 | Storico visita | Timeline evento, prima/dopo, autore, data, motivo; nessuna modifica o restore versioni. | `S/visits/{id}/history` |
| UI-VIS-10 | Storico sede | Filtri data/paziente/visita/risorsa/autore/tipo; pagina, dettaglio autorizzato, export operativo. | `S/operational-history`, `S/exports` |
| UI-VIS-11 | Conflitto operativo e rimedi | Alert contestuale su disponibilità/ETA/piano, causa, visite interessate, ricerca rimedi e anteprima. Non centro crisi separato. | `S/planning/conflicts`, `S/planning/conflicts/{id}/search-remedies` |
| UI-VIS-12 | Verifica riassegnazione offline | Stato della consegna e vecchia/nuova assegnazione, avviso rischio duplicazione, verifica amministrativa della comunicazione secondo procedura. Fino a verifica nuova esecuzione bloccata. | `S/planning/handovers/{id}`, `S/planning/handovers/{id}/verify-communication` |
| UI-VIS-13 | Export operativo | Dataset visite/operatori/veicoli/storico autorizzato, intervallo, filtri, colonne e ordine, formato XLSX/CSV/PDF, configurazione personale riusabile. Job e download temporaneo, no invio email/schedule. | `S/export-templates`, `S/exports`, `T/jobs/{id}` |

Struttura suggerita del dettaglio: header con ID/servizio/paziente e stato, tre riquadri temporali, sezioni risorse/domicilio/dotazioni, due aree note separate, alert e azioni pertinenti, timeline. Non usare un solo colore o una sola etichetta per rappresentare stato, fattibilità e consegna. L'operatore non riceve note interne. La data futura o la prossimità al giorno operativo non limitano la pubblicazione delle confermate.

### 5.4 Risorse, veicoli e turnazione

| ID | Schermata | Dati e azioni | Contratto HCM-08 |
|---|---|---|---|
| UI-RES-01 | Operatori | Elenco per sede, filtri qualifica/disponibilità/stato, dettaglio account operativo. Nessun ranking o performance. | `S/operators` |
| UI-RES-02 | Dettaglio operatore | Qualifiche multiple, sede principale/effettiva, trasferimenti temporanei esclusivi, turni, dotazioni, indisponibilità; operazioni account in sezione dedicata. | `S/operators/{id}`, `S/operators/{id}/qualifications`, `S/operators/{id}/site-assignments` |
| UI-RES-03 | Assenza/sostituzione | Indisponibilità e intervallo, motivo minimo, impatti su confermate, scenari comparabili e conferma separata delle modifiche di piano. | `S/operators/{id}/unavailability`, `S/planning/conflicts` |
| UI-RES-04 | Calendario turni | Giorno/settimana/mese secondo esigenza, segmenti, pause Excel/manuali, editing autorizzato, impatto. Non pianificare straordinario. | `S/shifts` |
| UI-RES-05 | Import Excel | File standard o mapping autorizzato, periodo e scope, anteprima, errori bloccanti, avvisi, conferma, nuovo piano turni, conflitti risultanti. | `S/shift-imports/template`, `S/shift-imports`, `S/shift-imports/{id}/confirm` |
| UI-RES-06 | Veicoli | Targa/ID, sede, stato, disponibilità e calendario; dettagli assegnazioni pertinenti, niente assicurazioni o polizze. | `S/vehicles` |
| UI-RES-07 | Disponibilità veicolo | Intervallo/manutenzione/guasto/preparazione, causa operativa, impatti; registra indisponibilità immediatamente e propone scenari se necessari. | `S/vehicles/{id}/unavailability`, `S/planning/conflicts` |
| UI-RES-08 | Equipaggi e itinerari | All'interno di visita/piano: operatori, qualifiche, mezzi, rientri, sincronizzazione; nessuno scambio fuori sede. Non modulo autonomo di equipaggi permanenti. | `S/planning/proposals/{id}`, `S/visits/{id}` |
| UI-RES-09 | Dotazioni/checklist | Standard persistente per operatore, extra per giornata/visita, stato disponibile/non disponibile e carenze. Nessuna quantità inventariale, ordini o magazzino. | `S/operators/{id}/equipment`, `S/checklists` |
| UI-RES-10 | Mezzo sulla mappa | Timestamp ultima posizione, aggiornato/stale/non disponibile, assegnazione associata con natura stimata, avviso ritardo rientro e impatto. Nessuna cronologia completa percorso. | `S/logistics/vehicles` |

L'ultima importazione confermata è autorevole per l'intervallo coperto, comprese modifiche e pause precedenti. L'interfaccia mostra cosa sarà sostituito (periodo, operatori, mapping, avvisi e conflitti individuabili) ma non deve richiedere autorizzazione gerarchica ulteriore o bloccare la registrazione di un'assenza reale perché esistono visite. Le modifiche delle visite restano proposte e conferme separate. Un conflitto di turni non è equivalente a una cancellazione. L'abilitazione alla guida è assunta secondo requisito vigente: nessun workflow verifica patente o preferenze personali introdotto.

## 6. Comunicazioni, notifiche e annunci

| ID | Schermata | Dati e azioni | Contratto HCM-08 |
|---|---|---|---|
| UI-CHT-01 | Dashboard comunicazioni (A) | Urgenze aperte, conversazioni non lette e recenti; accesso rapido alla conversazione. Separata da lista generale notifiche. | `S/chat/dashboard` |
| UI-CHT-02 | Conversazioni | Canale amministrativo condiviso di sede con autore identificato e chat individuali O–A autorizzate; lista, non letti e cronologia. Su Android solo contesto corrente e proprie partecipazioni. | `S/conversations`, `M/conversations` |
| UI-CHT-03 | Conversazione e composizione | Testo, foto, PDF/Word/Excel consentiti; anteprime e stati invio/allegato. O può contrassegnare urgente; A e O non modificano/eliminano messaggi inviati. | `S/conversations/{id}/messages`, `M/conversations/{id}/messages` |
| UI-CHT-04 | Caso urgente chat | In attesa, in carico, risolto; responsabile visibile a O; presa in carico esplicita, riassegnazione e risoluzione A. | `S/chat/urgent-cases`, `S/chat/urgent-cases/{id}/claim`, `S/chat/urgent-cases/{id}/resolve` |
| UI-CHT-05 | Disponibilità amministrativo | Stato determinato dalla sessione/presenza, indicazione e comando manuale non disponibile. Distinto da logout, nessun calendario turni A. | `S/admin-presence/self` |
| UI-CHT-06 | Archivio e ricerca | Filtri operatore/periodo/tipo conversazione/allegati/urgenza; ricerca testo, nome/tipo file, contenuto indicizzato e OCR sotto ACL. | `S/chat/search`, `M/chat/search` |
| UI-CHT-07 | Annunci A | Pubblica testo e allegati di sede, scadenza opzionale, archivia manualmente, consulta attivi/archiviati. | `S/announcements`, `S/announcements/{id}/archive` |
| UI-CHT-08 | Annunci O | Canale di sola lettura, dettaglio, allegati autorizzati, storico e notifiche; apertura registra visualizzazione senza conferma obbligatoria. | `M/announcements`, `M/announcements/{id}/view` |
| UI-CHT-09 | Visualizzazioni annunci | Conteggio aggregato e singoli utenti con timestamp quando disponibili; esplicitare apertura, non comprensione. | `S/announcements/{id}/views` |
| UI-CHT-10 | Allegato | Nome, tipo, dimensione, stato, anteprima/download solo se pronto e autorizzato; quarantena, rifiuto, retry e indisponibilità distinti. | `T/files/upload-intents`, `T/files/{id}/complete-upload`, `T/files/{id}/download-intent` |

**Comportamenti comuni.** Niente telefonia, VoIP, registrazione, log chiamate, directory telefonica o pulsante di chiamata integrato. Il telefono del paziente è testo operativo autorizzato; il contatto avviene fuori dal gestionale. Non legare chat direttamente a visita né trasformare messaggio urgente in richiesta di visita urgente: la presa in carico di una comunicazione non autorizza cambi di piano. Per correggere un messaggio inviato scriverne uno nuovo. I processi GDPR e di conservazione rimangono separati e autorizzati.

La chat individuale non deve essere resa visibile a tutti gli amministrativi per comodità di ricerca. Finché l'estensione delle ACL non è formalizzata, mostrare solo quanto effettivamente autorizzato dal server, distinguendo il canale condiviso da quello individuale. Trasferimenti di O limitano le comunicazioni alla sede effettiva; revoche e tombstone aggiornano cache e ricerca. Account cessati non sono selezionabili per nuove conversazioni; lo storico resta accessibile secondo ACL e retention. L'assenza temporanea di O non comporta un blocco degli invii; le push sono soppresse fuori turno.

Quando un amministrativo responsabile di un caso urgente diventa non disponibile secondo la regola di presenza, il sistema riassegna automaticamente il caso a un altro amministrativo disponibile e autorizzato della sede; se nessuno è idoneo, il caso resta aperto e non assegnato con avviso, mai chiuso per inattività. Mostrare lo storico della responsabilità pertinente e l'esito autorevole. Niente escalation temporizzata. La presa in carico concorrente è transazionale e non può risultare confermata a due amministrativi contemporaneamente.

Gli invii offline mostrano «In attesa di invio» o «Invio non riuscito» con retry automatico persistente; una risposta persa non duplica il messaggio. Gli allegati hanno un ciclo distinto: caricamento, verifica/scansione, disponibile o rifiutato. Non presentare un file come accessibile mentre è in quarantena. La ricerca OCR può non essere ancora pronta; indicare eventuale incompletezza, non bypassare ACL o aprire file scaduti. Non aggiungere ricevute obbligatorie di comprensione o escalation di mancata lettura.

## 7. App Android — catalogo schermate e interazione

### 7.1 Agenda e scheda visita

| ID | Schermata | Contenuto e interazione | Contratto HCM-08 |
|---|---|---|---|
| UI-APP-01 | Agenda giorno (home) | Data, prossima visita evidenziata, elenco cronologico, sede corrente, orario concordato, eventuale ETA distinto, stato e badge modificata/pendente. Nessun contatore produttività. | `M/agenda` |
| UI-APP-02 | Agenda settimana/mese | Selettore vista/data, filtri paziente/prestazione/stato, ricerca e visite proprie passate/future, lettura. | `M/agenda` |
| UI-APP-03 | Scheda visita | Card a scorrimento strutturata con data/stato/tempi/paziente/ID/prestazione/durata, indirizzo e accesso, telefono, percorso e stime, dotazioni, equipaggio/mezzo e istruzioni. | `M/visits/{id}`, `M/visits/{id}/detail-opened` |
| UI-APP-04 | Azioni esecuzione | Navigazione facoltativa, conferma arrivo, inizio, fine; alternative non eseguita/interrotta secondo stato. Azione primaria cambia con lo stato valido. | `M/visits/{id}/events` |
| UI-APP-05 | Non eseguita/interrotta | Selezione motivo strutturato, nota secondo regole (altro richiede nota per interrotta), conferma, feedback online/pendente. Nessuna nuova prenotazione O. | `M/visits/{id}/events` |
| UI-APP-06 | Correzione domicilio | Indirizzo corretto o pin, coordinate correnti solo quando consentite e volontarie, nota. Proposta ad A, navigazione corrente può adattarsi; nessuna modifica permanente autonoma. | `M/visits/{id}/address-correction-proposals` |
| UI-APP-07 | Segnalazione imprevisto | Categoria e nota facoltativa, conferma/invio pendente, alert A; percorso fine turno anticipata come evento autorizzato. | `M/incidents`, `M/operational-events` |

La card di visita conserva l'ordine fisso dei blocchi, con cambi dinamici limitati a stato, ETA, checklist e azione principale. Non rendere la navigazione esterna obbligatoria per iniziare la sequenza; non esiste un pulsante «partenza». Arrivo e inizio sono azioni distinte, così come fine e interruzione. Il prompt da prossimità, se lecitamente abilitato e disponibile, invita a confermare l'arrivo ma non effettua la registrazione. Se il permesso posizione non è disponibile l'operatore può confermare manualmente. Durante visita, azioni non ammesse dallo stato non sono presentate come disponibili. Non offrire un comando «riprendi visita interrotta»: recupero amministrativo manuale secondo HCM-03.

```text
┌─────────────────────────────────────┐
│ ‹ Agenda     Visita          🔔    │
│ [Confermata]   [Modificata]         │
│ Oggi · 10:15 concordato            │
│ ETA 10:20 (stima)                   │
│ Paziente di esempio · ID visita    │
│ Prestazione · durata pianificata   │
├─────────────────────────────────────┤
│ Domicilio · piano · citofono        │
│ Ascensore · parcheggio · accesso     │
│ Contatto: testo                    │
│ [Mappa] · durata/distanza stimata   │
│ Dotazioni richieste · sola lettura  │
│ Equipaggio / mezzo                  │
│ Istruzioni operative                │
├─────────────────────────────────────┤
│ [Apri navigazione] (facoltativa)    │
│ [Conferma arrivo]                  │
│ Altre azioni pertinenti allo stato  │
├─────────────────────────────────────┤
│ Agenda | Mappa | Checklist | Chat | Profilo │
└─────────────────────────────────────┘
```

Il testo è un wireframe, non un'immagine del prototipo già approvato. Non è stato ricostruito graficamente il prototipo originario: HCM-02 riporta le caratteristiche approvate, ma la disposizione pixel-perfect deve essere validata. Usare esclusivamente dati fittizi nei mockup/test, nessun nome o domicilio reale.

### 7.2 Mappa, checklist e profilo

| ID | Schermata | Contenuto e interazione | Contratto HCM-08 |
|---|---|---|---|
| UI-APP-08 | Mappa giorno | Google Maps reale, sede, visite, percorso pianificato e ritorno, posizione locale se consentita, legenda, filtri stato, data, distanza e durata viaggio stimate. | `M/routes` |
| UI-APP-09 | Lista percorso/dettaglio marker | Ordine cronologico, selezione marker o riga, accesso alla scheda visita e navigazione Google Maps esterna. Non riordinare il piano. | `M/routes`, `M/visits/{id}` |
| UI-APP-10 | Checklist giorno | Standard + extra dinamici dedup, indicazione disponibile/non disponibile e non verificato, origine pertinente, spunte persistenti e stato sync. | `M/checklists/daily`, `M/checklists/{id}/events` |
| UI-APP-11 | Profilo | Nome, ID, qualifiche, sede principale/effettiva e assegnazione temporanea, turni, sicurezza/privacy/info app, logout; dati lavorativi in sola lettura. | `M/profile`, `M/shifts` |
| UI-APP-12 | Turni personali | Giorno/settimana/mese, segmenti e pause, visione aggiornata/offline se sincronizzata; nessuna modifica autonoma. | `M/shifts` |
| UI-APP-13 | Centro notifiche | Header campanella/non letti, categorie, urgenti in evidenza, apertura del contesto autorizzato e cache offline. | `M/notifications`, `M/notifications/{id}/read` |
| UI-APP-14 | Stato connessione e sync | Banner trasversale e indicatore per attività in attesa, rifiutata o conflittuale; nessun centro sync dedicato. | `M/sync/handshake`, `M/sync/changes`, `M/sync/commands` |
| UI-APP-15 | Accesso/sicurezza app | Sessione persistente, eventuale biometria locale facoltativa, stato aggiornamento versione, reautenticazione se scaduto, logout. | `/me`, `M/sync/handshake` |

La mappa non mostra colleghi, mezzi di altre persone o tracce storiche. La posizione smartphone rimane locale per navigazione/prossimità, nei limiti autorizzati, senza tracciamento continuo né fuori turno. Aprire Google Maps esterno con destinazione minima, senza trasferire nome del paziente o informazioni cliniche. Deviazioni stradali sono gestite da Google Maps; HomeCare non implementa guida turn-by-turn proprietaria. Non promettere ETA provenienti dal navigatore esterno. In assenza rete o mappa mostrare l'indirizzo e le istruzioni già sincronizzate; visualizzare l'eventuale dato percorso cache solo nei limiti di licenza e validità. Non fabbricare un percorso in tempo reale.

Checklist: una voce per tipo attrezzatura, non una per visita; elenco standard persistente per operatore più extra dalle confermate della giornata. Una nuova conferma aggiorna gli extra e mantiene le spunte precedenti pertinenti. Una mancanza genera alert, non cancella la visita. Il dettaglio visita non contiene una seconda checklist scrivente: mostra lo stato pertinente in sola lettura e può rinviare alla checklist giornaliera. Niente inventario o ordini. La data selezionata consente la consultazione delle liste disponibili, ma la possibilità di spunta fuori giornata è limitata dalle regole operative e dal backend; non inventare spunte retroattive.

### 7.3 Stati di connessione, titolo offline e modifica del piano

| Stato mostrato | Significato | Comportamento utente |
|---|---|---|
| Online / aggiornato | Ultimo dato autorevole acquisito | Azioni ammesse secondo stato/versione; errore di rete successivo trattato separatamente. |
| Offline – dati al … | Snapshot locale con titolo valido | Consultazione minima e azioni offline autorizzate; nessuna ripianificazione. |
| In attesa di sincronizzazione | Evento salvato durevolmente sul dispositivo | Non dichiararlo registrato dal server; invio automatico quando possibile. |
| Sincronizzato | ACK durevole `applied` o `duplicate` | Rimuovi pendente; aggiorna proiezione/versione. |
| Conflitto | Server rileva incompatibilità | Indicare azione non recepita; evidenza gestita da A, non retry cieco o sovrascrittura. |
| Non riuscito / da verificare | Rifiuto non temporaneo o esito indeterminato | Messaggio comprensibile; non perdere l'evento secondo policy; non fingere successo. |
| Accesso scaduto / revocato | Titolo non valido o revoca conosciuta | Limitare accesso, bloccare operazioni non autorizzate e applicare procedura HCM-04/08. |
| Aggiornamento richiesto | Versione non compatibile o critica | Percorso aggiornamento controllato, salvaguardia delle attività pendenti secondo policy; niente perdita silente. |

Badge «Modificata» identifica la revisione corrente finché il dettaglio di quella revisione viene aperto; una nuova revisione lo riattiva. L'apertura non equivale ad avvenuta comunicazione verificata per una riassegnazione critica. A non deve leggere «Pubblicata» come «Ricevuta». In assenza connessione O può lavorare solo entro titolo e assegnazioni localmente autorizzate; il sistema non può conoscere una revoca non ricevuta. Alla riconnessione handshake prima del trattamento ordinario dei pendenti, quindi riconciliazione scope/versioni ed eventuale wipe. Non promettere recupero di attività non sincronizzate quando un wipe autorizzato distrugge dati locali. Non inserire un pulsante obbligatorio per sincronizzare, una schermata di log tecnico o uno storico utente delle versioni precedenti.

## 8. Direzione, amministrazione degli account e configurazione

| ID | Schermata | Contenuto e interazione | Contratto HCM-08 |
|---|---|---|---|
| UI-ADM-01 | Account gestibili | Elenco e stati (attesa/attivo/sospeso/disattivato), ricerca, creazione manuale e dettaglio. D gestisce D/A/O; A solo A/O in ambito. | `T/accounts` |
| UI-ADM-02 | Dettaglio account e credenziali | Dati e ruolo consentiti, reset password/TOTP con verifica identità, sospensione/riattivazione/disattivazione e conseguenze. Nessuna elevazione di ruolo A. | `T/accounts/{id}`, `T/accounts/{id}/reset-password`, `T/accounts/{id}/suspend` |
| UI-ADM-03 | Sessioni e dispositivi | Elenco sessioni pertinenti, revoca autorizzata, wipe HomeCare solo per dispositivo O in scope. Stato richiesta/applicazione, avviso perdita non sincronizzati, motivo e conferma. | `T/accounts/{id}/sessions`, `T/accounts/{id}/devices/{did}/wipe` |
| UI-ADM-04 | Permessi e deleghe | Solo D: baseline del ruolo, eccezioni individuali, delega GDPR/configurazione, scope e revoca. Non delegabili statistiche, audit sicurezza e concessione deleghe. | `T/accounts/{id}/permissions`, `T/accounts/{id}/permission-exceptions`, `T/accounts/{id}/delegations` |
| UI-CFG-01 | Onboarding | Progressi e step: azienda/sedi, qualifiche, operatori, veicoli, servizi, turni, parametri, verifica prontezza, completamento; riuso schermate standard. | `T/onboarding`, `T/onboarding/complete` |
| UI-CFG-02 | Sedi e dati azienda | Configurazione autorizzata, logo e nome, sedi; no personalizzazione colori o domini. | `T/sites`, `T/branding` |
| UI-CFG-03 | Parametri | Valori azienda ereditati, origine e override per sede, reset a ereditato, label/unità/spiegazione, validazione, avvisi, conferma e storico. | `T/parameters`, `S/parameters` |
| UI-CFG-04 | Cataloghi | Qualifiche, tipi dotazioni, prestazioni con durata/qualifica/numero/dotazioni; aggiungi/rinomina/disattiva/riattiva, dipendenze e ID stabile; no modifica retroattiva. | `T/qualifications`, `T/equipment-types`, `T/services` |
| UI-CFG-05 | Formati Excel | Mapping salvati multipli aziendali per formati ammessi, anteprima di corrispondenze, validazione; import operativo distinto dalla configurazione. | `T/shift-import-mappings` |
| UI-GP-01 | Aziende piattaforma | Metadati tecnici minimi e creazione, inizializzazione primo D. | `P/tenants` |
| UI-GP-02 | Impostazioni avanzate azienda | Disattivazione/riattivazione rara, non in home, motivo/conferma/audit, blocco accesso e job, retention. | `P/tenants/{id}/activation` |

Le configurazioni operative cambiano tramite validazione e conferma esplicita, non attraverso simulazione preventiva o ottimizzazione automatica dei parametri. Dopo il cambio il piano è verificato dai meccanismi normali; nessuna visita confermata viene spostata silenziosamente. I range e i default numerici non sono definiti in HCM-09. Non mostrare interruttori per moduli, piano commerciale, override hard constraint, retention libera o politiche di sicurezza non consentite. L'onboarding salva i progressi e scompare come wizard dopo completamento verificato dal backend; le schermate ordinarie rimangono disponibili. Non definire qui le condizioni minime quantitative per il go-live o la gestione d'emergenza dell'ultimo D.

## 9. Reporting, audit e strumenti GDPR

| ID | Schermata | Contenuto e interazione | Contratto HCM-08 |
|---|---|---|---|
| UI-REP-01 | Dashboard statistiche D | Moduli personalizzabili, KPI predefiniti, grafici/tabelle, filtri periodo/sedi, confronto e salvataggio preferenze. Caricamento su richiesta, non continuo. | `T/reporting/dashboard-preference`, `T/reporting/queries` |
| UI-REP-02 | Visite | Volumi, esiti, puntualità/ritardi/durate, soddisfazione domanda, attese, urgenze, continuità e motivi; denominatori/versione HCM-11. | `T/reporting/metrics`, `T/reporting/queries/{id}` |
| UI-REP-03 | Logistica e risorse | Km/tempi/attesa senza pause, rientri, utilizzo/capacità e saturazione per qualifica; pianificato vs effettivo, qualità dati e missing. | `T/reporting/queries` |
| UI-REP-04 | Economia diretta | Costi stimati e ricavi unitari facoltativi, margini per prestazione, filtri e confronto. Nessuna contabilità/payroll o budget. | `T/reporting/queries` |
| UI-REP-05 | Parametri economici | Revisioni costo orario/qualifica ed eventuale individuale, costo/km, ricavo unitario facoltativo e date efficacia. Non retrodatare automaticamente il tasso. | `T/reporting/rates`, `T/reporting/rates/{id}/revise` |
| UI-REP-06 | Report manuali | Modelli personali riusabili, KPI, periodo, sedi, formato PDF/XLSX/CSV; job e download temporaneo. Nessun invio periodico/email/archivio permanente report. | `T/reporting/templates`, `T/reporting/exports` |
| UI-SEC-01 | Audit sicurezza D | Eventi e filtri, dettagli minimi, cronologia, accesso esclusivo non delegabile, separato da storico operativo. | `T/security/audit` |
| UI-SEC-02 | Alert sicurezza D | Anomalie significative, motivazioni protette, stato/esito e azioni autorizzate; nessuna modifica log grezzi. | `T/security/alerts`, `T/security/alerts/{id}/resolve` |
| UI-PRV-01 | Ricerca e export GDPR | D o A delegato, identificazione persona/scope/scopo, risultati minimi e controllo terzi, export autorizzato, audit. | `T/privacy/data-searches`, `T/privacy/exports` |
| UI-PRV-02 | Interventi GDPR | Rettifica/limitazione/cancellazione/anonimizzazione, anteprima impatti, vincoli di conservazione e blocchi, conferma sensibile, job/esito e audit. | `T/privacy/actions/preview`, `T/privacy/actions/{id}/confirm` |

I grafici riportano unità, periodo, filtri attivi, data elaborazione e qualità dei dati. Distinguere zero, mancante e non applicabile; se denominatore nullo non visualizzare una percentuale zero inventata. Confronti multisede sono interni alla stessa azienda e aggregati secondo definizioni HCM-11, non media cieca delle percentuali; risorse trasferite e qualifiche multiple non doppio conteggio. Le misure GPS effettive sono disponibili solo in condizioni legittime e con qualità sufficiente; non confondere assenza dato e zero km. La dashboard non presenta classifiche dipendenti, obiettivi performance o simulazioni di assunzione. Il job statistico è a priorità bassa; l'utente può lasciare la vista senza perdere il risultato autorizzato, nel periodo di disponibilità previsto. Le statistiche non sono aggiornate ad ogni evento operativo.

Gli strumenti GDPR non costituiscono un portale interessati, registro delle richieste o agenda delle scadenze legali. Identità e liceità sono verificate secondo procedura aziendale; non automatizzare una decisione giuridica. Se esiste obbligo di conservazione, il comando non è liberamente eseguibile; l'interfaccia spiega il blocco nei limiti autorizzati. Niente restore infrastrutturale, editing audit, impostazione libera dei tempi di retention o pannello SOC aggiuntivo. Le azioni su incidenti non certi richiedono valutazione umana; i blocchi tecnici certi possono essere automatici come HCM-04. La UI non produce notifiche automatiche al Garante o agli interessati.

## 10. Flussi operativi principali

Ogni flusso presuppone account/scope validi; le schermate non trasferiscono privilegi. Le transizioni effettive sono quelle ammesse da HCM-02–04 e dal contratto HCM-08. Gli step logici non impongono un numero esatto di click o pagine. Le azioni automatiche del sistema devono essere chiaramente distinte dalle decisioni umane.

### FLOW-01 — Prenotazione ordinaria singola (A)

1. A entra nella sede, seleziona o crea anagrafica minima, verifica domicilio/accesso.
2. Seleziona prestazione, durata/qualifiche/attrezzature precompilate ed eventuali override; inserisce data e disponibilità del paziente. Segnalazione duplicato non bloccante; nessuna duplicazione tecnica di submit.
3. Avvia ricerca slot. Durante il job mostra stato; se cambia data o dati, non utilizzare l'esito relativo alla versione precedente. Presenta al massimo le cinque migliori opzioni iniziali con possibilità di ulteriori risultati; in assenza di slot espone altre date ordinate secondo HCM-06.
4. A sceglie, verifica e concorda orario puntuale con il paziente. Anteprima risorse e impatti, nessuna modifica alle visite esistenti in questo flusso. Se mancanti dati stradali non confermare l'opzione interessata.
5. A conferma; il server verifica versioni, fattibilità, disponibilità e concorrenza. Se commit riuscito, mostra conferma e pubblicazione immediata ad O. Se conflitto, presenta nuova situazione e possibilità di rifare ricerca. Non usare messaggi «prenotato» durante il job o la sola selezione.

```mermaid
flowchart TD
  A[Richiesta e disponibilità] --> B[Ricerca slot]
  B --> C{Esito utilizzabile?}
  C -->|Sì| D[Scelta e accordo con paziente]
  C -->|No| E[Motivi e altre date o richiesta pendente]
  E --> B
  D --> F[Anteprima e conferma A]
  F --> G{Rivalidazione server}
  G -->|OK| H[Visita confermata e pubblicata]
  G -->|Conflitto| I[Aggiorna dati e nuova proposta]
  I --> B
```

### FLOW-02 — Multiprestazione, ricorrenza e conferma parziale (A)

A compone più righe e frequenze/numero occorrenze. L'hub mostra tabella occorrenze con stato, data/orario, proposta, disponibilità risorse e ragioni di pendenza. Pianificare fino a copertura dei turni disponibili, senza interpretare i sette giorni di ottimizzazione generale come limite di prenotazione. A può confermare subset compatibili verificando accordi pertinenti; le altre occorrenze rimangono pendenti, con revisione automatica/periodica/manuale deduplicata e nuove proposte. Non confermare automaticamente una serie completa quando una parte è impossibile. Riepilogo esplicito di confermate, pendenti e non pianificabili; le già confermate sono protette. Continuità stesso O favorita nelle ricorrenti secondo tolleranza economica, non vincolo assoluto e non sacrificio del numero di visite. Modifica singola/future con preview, terminazione definitiva da data e motivo, mai riscrivere passato o avviate.

### FLOW-03 — Urgenza di visita (A)

A classifica urgente una richiesta operativa e avvia ricerca. La UI non richiede di selezionare un solver o livello manualmente. Presenta gli scenari ammissibili ottenuti dai livelli progressivi, con priorità agli operatori sul territorio, indicando dove si colloca la visita urgente, eventuali successive coinvolte, ritardo previsto per ciascuna e rientro nel turno. Non mostrare «urgente» come autorizzazione a superare hard constraint o soglia assoluta. Distinguere il dato concordato da ETA e nuovo accordo eventualmente verificato; A controlla con i pazienti interessati quando previsto e approva prima di rendere operativo lo scenario. Se nessuna soluzione ammissibile, richiesta pendente e motivi, non un incarico impossibile. La soglia numerica e il dettaglio del controllo paziente sono rinviati alle regole pertinenti, senza default inventati.

### FLOW-04 — Assenza, guasto o modifica disponibilità (A)

A registra il fatto reale nell'anagrafica/turni/veicolo; la registrazione ha autorità sulla disponibilità anche in presenza di confermate. L'hub segnala visite diventate non fattibili, preservando la conferma. Se necessario, ricerca fino a tre scenari comparativi; A confronta visite recuperate, spostamenti, risorse, ritardi e motivi, verifica pazienti e approva esplicitamente le modifiche. Guasto immobilizzante considera esigenze di recupero secondo HCM-03/06; non sostituire automaticamente il veicolo a distanza. Un ritardo sotto soglia configurata non sopprime un conflitto reale. Se non c'è rimedio, mantenere alert e stato effettivo, nessuna cancellazione silente.

### FLOW-05 — Import Excel settimanale o mensile (A)

Scelta file e mapping ammesso (oppure modello standard). Stato parsing e scansione file, anteprima paginata delle righe, operatori associati, date, segmenti, pause, scope e anomalie. Gli errori bloccanti impediscono conferma; gli avvisi sono distinguibili e non alterano automaticamente i dati. A verifica copertura e conferma la revisione; se un'altra operazione ha cambiato base/versione durante anteprima, nuova verifica. Il più recente import valido prevale nell'intervallo interessato; non sovrascrive altri periodi. Le incompatibilità con visite confermate sono visibili come alert e rimedi proposti, non rollback arbitrario dell'intera nuova disponibilità e non aggiornamenti automatici delle visite. La UI non offre parser universale AI o mapping impliciti non verificati.

### FLOW-06 — Modifica assistita e concorrenza (A)

Aprendo il dettaglio, acquisire revisione corrente e registrare presenza effimera. Un altro editor è segnalato ma non blocca il lavoro. A modifica una sola visita, salva bozza personale, visualizza anteprima con differenze, controlli, risorse e impatti; se cambia l'orario concordato verifica il paziente. La conferma è atomica con controllo versione e vincoli. Il secondo editor che ha una base obsoleta riceve conflitto, non merge automatico: confronta i dati correnti con la propria bozza e ricrea la proposta. Le bozze non bloccano né prenotano risorse. Se l'operatore è offline e la modifica critica coinvolge una riassegnazione si applica FLOW-07.

### FLOW-07 — Riassegnazione critica con O offline (A/O)

L'hub evidenzia che l'operatore originario potrebbe ancora seguire il precedente piano. Mostra versione e stato consegna conosciuto, nuovo incarico e condizione di eseguibilità. A verifica l'avvenuta comunicazione secondo procedura aziendale; se necessaria chiama fuori dall'app, senza integrare la telefonia. Il semplice invio push o ACK tecnico non dimostra l'informazione effettiva. Registra la verifica con il comando autorizzato `S/planning/handovers/{id}/verify-communication`; server rivalida gli altri vincoli prima dell'eseguibilità. Fino a quel momento l'app del nuovo O non mostra la visita come eseguibile; la pubblicazione può già essere avvenuta secondo HCM-02/08. Se O originario si riconnette con evento tardivo, l'evidenza viene gestita come conflitto, non resuscita l'assegnazione né autorizza una seconda esecuzione.

```mermaid
sequenceDiagram
    participant A as Hub A
    participant B as Backend
    participant O1 as Operatore precedente
    participant O2 as Nuovo operatore
    A->>B: Proposta e conferma autorizzata
    B-->>A: Offline, verifica comunicazione necessaria
    B-->>O2: Nuovo incarico non eseguibile
    Note over A,O1: Comunicazione fuori app se necessaria
    A->>B: Verifica amministrativa dell'avvenuta comunicazione
    B->>B: Rivalidazione delle condizioni
    alt Condizioni valide
        B-->>O2: Aggiornamento eseguibilità
        B-->>A: Esito autorevole
    else Condizioni non valide
        B-->>A: Blocco e causa
    end
    O1->>B: Eventuale evento offline tardivo
    B-->>A: Conflitto/evidenza da trattare
```

### FLOW-08 — Esecuzione visita sul territorio (O)

Apre agenda del giorno e prossimo appuntamento, consulta istruzioni, dotazioni e percorso. Può aprire Google Maps esterno; può confermare arrivo anche senza navigazione o GPS. Se prossimità disponibile e consentita, l'app suggerisce conferma. Dopo arrivo, azione primaria inizio; durante esecuzione, fine oppure interruzione pertinente. Il server valida l'ordine degli eventi, le assegnazioni e le versioni. Per offline, il comando viene salvato localmente prima del feedback pendente; al ritorno online sincronizzazione automatica. A conclusione, ETA delle successive aggiornate e eventuali alert/proposte, non una ripianificazione automatica. Nessun bottone partenza e nessuna raccolta continua posizione smartphone.

```mermaid
stateDiagram-v2
    [*] --> Confermata
    Confermata --> ArrivoConfermato: Conferma arrivo
    Confermata --> NonEseguita: Motivo prima dell'inizio
    ArrivoConfermato --> InCorso: Inizio
    ArrivoConfermato --> NonEseguita: Motivo prima dell'inizio
    InCorso --> Completata: Fine
    InCorso --> Interrotta: Motivo
    Completata --> InCorso: Riapertura A autorizzata
```

Questo diagramma rappresenta azioni UX e non sostituisce le macchine a stati HCM-07. In particolare l'arrivo può essere un evento e non uno stato persistito separato; eventuale blocco di fattibilità, consegna o eseguibilità è una dimensione distinta.

### FLOW-09 — Non eseguita, interrotta e contatto paziente (O/A)

Se non è iniziata, O registra non eseguita con motivo strutturato e nota operativa facoltativa secondo regola. Contatto non riuscito non impone un numero di tentativi o tempo di attesa. A è notificato e può ricevere proposta di recupero in giornata, previa verifica del paziente e conferma. Se è iniziata, O usa interrotta, motivo strutturato obbligatorio (paziente/attrezzatura/operatore/ambiente/altro con nota), conserva orari e durata effettivi. Non viene riaperta o recuperata automaticamente: A gestisce nuova prenotazione se necessaria. Non confondere interruzione con fine per errore; la riapertura di una completata erronea è percorso diverso e riservato ad A.

### FLOW-10 — Checklist e nuove assegnazioni (O/A)

O apre lista giornaliera, vede standard ed extra deduplicati, marca disponibile/non disponibile. Stato locale pendente se offline; A riceve alert per mancanza dopo applicazione server. Una nuova conferma aggiunge le dotazioni extra pertinenti senza resettare verifiche già effettuate. Se dotazione compare in più visite, rimane una voce per tipo. A può modificare dotazioni e override autorizzati, non registrare falsamente una verifica O; eventuale rimedio operativo è distinto dalla checklist. Il controllo non cancella automaticamente visite.

### FLOW-11 — Rettifica e riapertura (A)

Completata con tempi inesatti: A apre rettifica, legge originale, inserisce valori e motivo, controlla anteprima e cronologia, conferma. Lo storico conserva entrambe le rappresentazioni e la statistica pertinente usa rettificato secondo HCM-11, non modifica retroattivamente il piano. Completata per errore: comando di riapertura distinto, verifica compatibilità risorse e stato, mantiene inizio, invalida fine senza cancellarla, aggiorna app e ETA. Non duplica visita nei conteggi. Un evento incompatibile offline è risolto tramite percorso autorizzato, non modifica diretta dei record o impersonificazione O.

### FLOW-12 — Urgenza chat e responsabilità (O/A)

O scrive messaggio urgente in conversazione autorizzata, vede stato invio. L'hub lo evidenzia, A prende in carico con commit unico, O vede responsabile e stato. A può risolvere esplicitamente; in caso di indisponibilità del responsabile, il sistema riassegna a un A disponibile della stessa sede o lascia aperto non assegnato con alert. La risoluzione di chat non chiude una richiesta o un conflitto di piano e non produce spostamenti. Nessuna escalation temporizzata, nessuna chiamata in app.

### FLOW-13 — Annunci, notifiche e trasferimento (A/O)

A pubblica annuncio e eventuale scadenza; O lo consulta, apertura registrata anche offline. Archiviazione manuale o per scadenza non è cancellazione. Le notifiche O sono memorizzate; push soltanto durante effettivo turno, anche visita e pause interne, non tra segmenti spezzati, né fuori turno anche se urgente. Al prossimo turno recupera non letti. Trasferimento temporaneo esclusivo: riceve canali, annunci e notifiche della sede effettiva; vecchie proiezioni invalidate, ripristino scope quando ritorna, senza rivelare dati non autorizzati. Niente GPS smartphone fuori turno.

### FLOW-14 — Onboarding e parametri (GP/D/A delegato)

GP inizializza tenant e primo account D, credenziali consegnate per procedura sicura; D configura azienda/sedi, cataloghi, risorse, turni, parametri; wizard salva progressi e backend verifica condizioni minime prima del completamento. D delega configurazione ove necessario, non serve nuovo assenso per ogni modifica in scope. Per override sede mostra valore ereditato, valore efficace, unità e validazione, conferma; reset ripristina ereditato. Normale verifica operativa dopo il cambio, nessuna simulazione preventiva dedicata. Se la disattivazione tenant è richiesta, GP la esegue nelle impostazioni avanzate con motivazione e conferma: non promettere revoca istantanea dei dispositivi offline.

### FLOW-15 — Statistiche e report (D)

D apre area dedicata, seleziona periodo/sedi autorizzate dello stesso tenant e KPI predefiniti; richiesta esplicita, stato job, risultato con qualità e definizione/versione. Filtra o confronta con una nuova richiesta se cambia parametri; esporta manualmente o salva configurazione. Il job non blocca la pianificazione; output pronto non implica diritto permanente al download, che viene rivalidato. A non vede dati o accessi alle statistiche e non può ottenerli cambiando URL, template o export operativo.

### FLOW-16 — Gestione account, revoca e wipe (D/A autorizzato)

Creazione manuale e verifica scope, password temporanea con percorso di consegna sicuro. Utente completa cambio iniziale e 2FA se attiva. In caso di sospensione/cessazione, revoca accessi, storico conservato secondo policy, analisi disponibilità e impatti sulle visite senza modifiche silenti. Gestione delle sessioni e reset solo se autorità copre l'account; wipe dispositivo O in scope richiede conferma sensibile e mostra stato richiesto/applicato e possibile perdita non sincronizzati. Un dispositivo offline non riceve istantaneamente comando. A non può concedere a sé stesso o ad altri permessi D.

### FLOW-17 — Strumenti GDPR (D/A delegato)

Verifica esterna dell'identità e scopo; ricerca delimitata, revisione risultati e dati di terzi, eventuale export protetto. Se rettifica/limitazione/cancellazione/anonimizzazione, anteprima e vincoli, conferma esplicita, verifica delega e retention server, job/esito e audit. Storico ordinario non editabile; le procedure autorizzate non significano cancellazione arbitraria. Se delega revocata tra anteprima e conferma, il comando è negato. Non generare automaticamente comunicazioni ai soggetti o autorità.

### FLOW-18 — Controlli automatici del piano e ritardi (sistema/A)

Controlli programmati D-1 ore 16 e pre-inizio giornata secondo configurazione, oltre a trigger di evento. L'hub presenta nuovi alert e proposte deduplicate, non una coda di tutti i calcoli tecnici. Se ritardo assorbito, aggiorna stime; se ETA supera concordato, alert anche quando sotto soglia configurata; in caso di impatto significativo propone alternative. A verifica paziente e conferma eventuali cambi. Nessuna pubblicazione manuale D-1, nessun job che altera confermate di nascosto. Alert collegato alla causa corrente può risolversi automaticamente quando la condizione viene meno; la semplice apertura non equivale a risoluzione.

## 11. Stato, errori e feedback trasversali

| Situazione | Rappresentazione consigliata | Azione ammessa e significato |
|---|---|---|
| Richiesta in bozza | Bozza personale, ultima modifica | Riprendi/scarta; nessuna occupazione. |
| Ricerca/calcolo in corso | Elaborazione, data avvio, nessuna stima fittizia di completamento | Attendere nel flusso o navigare altrove se il job è recuperabile; nessuna conferma. |
| Proposta disponibile | Proposta non confermata, versione/esito, scadenza se applicabile | Anteprima/rivalidazione e conferma. |
| Non pianificabile | Motivi espliciti | Altre date/alternative/riesame; nessuna visita senza risorse. |
| Tempo massimo senza soluzione | Ricerca non conclusiva | Non chiamarla infattibilità provata; rivalutazione ammessa. |
| Dati stradali insufficienti | Tempi non verificabili | Blocco nuove conferme interessate, altre funzioni utilizzabili. |
| Confermata ma non fattibile | Due etichette: confermata + non fattibile, causa | A valuta conflitto, nessuna cancellazione silente. |
| Pubblicata non consegnata | Pubblicata, consegna non verificata | Verifica condizioni; se critica, nuova esecuzione bloccata. |
| ETA in ritardo | Concordato e stima distinti | A valuta paziente e rimedi, nessuna modifica implicita. |
| GPS stale | Ultima posizione alle … / non aggiornata | Nessuna posizione inventata, alert secondo soglia. |
| Allegato in verifica | Quarantena o elaborazione | Attendere esito; nessun download prima di autorizzazione e prontezza. |
| Versione modificata | Conflitto, dati correnti | Riprendi bozza e ricrea proposta; niente merge silente. |
| Accesso negato/scope non valido | Messaggio generico e azione di ritorno | Non rivelare contenuto di altra sede/tenant. |
| Commit non verificabile | Esito da verificare | Recupero stato con stessa chiave, non duplicare comando. |
| Risultato vuoto | Nessun dato corrispondente ai filtri | Cambiare filtri se lecito; non confondere con errore. |
| Servizio esterno degradato | Avviso contestuale, dati disponibili e timestamp | Retry autorizzato, nessun blocco generalizzato non necessario. |
| Cache obsoleta | Ultimo aggiornamento, ricaricamento | Conferme solo su dati rivalidati dal server. |
| App in aggiornamento | Stato update consigliato o richiesto | Preservare dati pendenti; non interrompere inutilmente visita. |

Le componenti di stato devono essere coerenti tra tabella, calendario, dettaglio, app, notifiche e API. Gli errori di campo hanno testo vicino al controllo; errori di dominio espongono causa e percorso possibile; errori inattesi un riferimento tecnico non sensibile. Messaggi di successo solo dopo esito coerente con operazione: locale pendente non è commit server, file uploaded non è file pronto, annuncio aperto non è compreso, proposta matematica non è appuntamento confermato. Nessun alert critico occultabile attraverso personalizzazione. Non usare dialoghi modali per ogni warning: riservarli alla conferma sensibile o quando impediscono la progressione.

## 12. Matrice delle riconciliazioni nell'interfaccia

| Decisione | Implementazione UX verificabile | Riferimenti |
|---|---|---|
| CON-01 | Concordato, ETA ed effettivo separati; ritardo urgente, verifica e approvazione esplicite; limite non forzabile. | UI-REQ-06/07, UI-VIS-01, FLOW-03, REQ-SCH-001, REQ-SCH-002, REQ-SCH-003, REQ-URG-001, REQ-URG-002 |
| CON-02 | Indicazione non consegnata e prerequisito comunicazione verificata prima eseguibilità. | UI-VIS-12, FLOW-07, REQ-COM-001, REQ-COM-002 |
| CON-03 | Visita confermata separata da fattibilità corrente; conflitti non cancellano impegno. | UI-VIS-01/11, FLOW-04/05, REQ-VIS-001, REQ-VIS-002, REQ-VIS-003 |
| CON-04 | Ricorrenze: proposta continuità entro tolleranza, ranking server, nessuna priorità assoluta. | UI-REQ-05/08, FLOW-02, REQ-ECO-001, REQ-ECO-002, REQ-ECO-003 |
| CON-05 | Ricerca urgente progressiva e livello/motivo indicati, no scelta solver da utente. | UI-REQ-06, FLOW-03, REQ-TER-001, REQ-TER-002 |
| CON-06 | Titolo offline limitato, revoca nota e blocco, wipe solo alla riconnessione. | UI-AUTH-07, UI-APP-14/15, UI-ADM-03, REQ-OFF-001, REQ-OFF-002, REQ-OFF-003 |
| CON-07 | Storico ordinario non editabile, procedure GDPR distinte con vincoli retention. | UI-VIS-09/10, UI-PRV-02, FLOW-17, REQ-HIS-001, REQ-HIS-002, REQ-HIS-003 |

## 13. Scenari di verifica UX e accettazione

Gli scenari non sono test eseguiti. Devono essere trasformati in casi E2E e, ove applicabile, verifiche manuali di usabilità/accessibilità su browser e dispositivi reali. Dati sintetici; le aspettative su provider dipendono da condizioni tecniche e giuridiche. Per ciascun test verificare UI e stato autorevole tramite API/DB di test, non solo il testo a schermo.

| ID | Scenario | Risultato atteso |
|---|---|---|
| UXT-001 | Login primo accesso con password temporanea | Nessuna home prima del cambio obbligatorio; 2FA richiesta se attiva. |
| UXT-002 | Cambio sede con richieste in volo | Nessun dato vecchia sede nel nuovo contesto, bozze separate. |
| UXT-003 | Deep link non autorizzato o dopo revoca | Nessun contenuto/anteprima, errore minimo. |
| UXT-004 | Dashboard personalizzata, tentativo nascondere alert | Layout salvato, criticità obbligatorie sempre visibili. |
| UXT-005 | Filtro calendario e selezione visita | Tabella sincronizzata, dettaglio corretto. |
| UXT-006 | Viste personali con data relativa | Data ricalcolata alla riapertura, nessuna condivisione. |
| UXT-007 | Ricerca per frammento di cognome/targa | Risultati raggruppati, solo sede corrente, no autocomplete. |
| UXT-008 | Richiesta con duplicato operativo | Avviso non bloccante; doppio submit non crea doppia richiesta. |
| UXT-009 | Geocodifica ambigua | Richiede verifica candidato, non usa coordinata arbitraria. |
| UXT-010 | Ricerca ordinaria con più slot | Primi cinque per ranking backend; data/altre date e più slot corretti. |
| UXT-011 | Nessun dato viaggio valido | Non confermare opzione interessata; nessun tempo inventato. |
| UXT-012 | Timeout senza soluzione | Messaggio non conclusivo, non infattibilità certa. |
| UXT-013 | Conferma parziale ricorrenza | Solo occorrenze scelte/valide confermate; resto pendente. |
| UXT-014 | Ricorrenze oltre 7 giorni con turni disponibili | Nessun limite artificiale di prenotazione. |
| UXT-015 | Urgenza con ritardi | Impatti e tre orari distinti; verifica/approvazione; soglia non forzabile. |
| UXT-016 | Assenza improvvisa su confermata | Fatto registrato, confermata non fattibile, proposta non automatica. |
| UXT-017 | Ultimo Excel sovrascrive periodo | Preview, errori, conferma, nuove disponibilità e conflitti espliciti. |
| UXT-018 | Guasto veicolo con itinerario in corso | Stato reale e rimedi; nessuno scambio arbitrario fuori sede. |
| UXT-019 | Due amministrativi confermano risorsa contesa | Solo primo commit valido, secondo riceve conflitto comprensibile. |
| UXT-020 | Bozza recuperata dopo logout | Dati presenti, risorsa non prenotata, rivalidazione. |
| UXT-021 | Riassegnazione con operatore precedente offline | Non consegnata distinta, eseguibilità nuova bloccata fino a verifica. |
| UXT-022 | Modifica orario concordato | Anteprima e verifica paziente; ETA non riscrive accordo. |
| UXT-023 | Visita in corso | Solo note/istruzioni/stima residua modificabili da A. |
| UXT-024 | Cancellazione singola | Motivo/confirm, liberazione risorse, nessuna ottimizzazione dedicata. |
| UXT-025 | Rettifica tempi effettivi | Originali e revisioni, cronologia valida, nessuna ripianificazione retro. |
| UXT-026 | Riapertura completata erronea | Verifica risorse e conferma, inizio conservato e fine invalidata. |
| UXT-027 | Android agenda | Prossima visita, giorno/settimana/mese, cinque tab; no statistiche. |
| UXT-028 | Dettaglio visita | Solo dati autorizzati, no nota interna; scheda fissa e azione coerente. |
| UXT-029 | GPS telefono negato | Arrivo manuale disponibile, no tracciamento continuo. |
| UXT-030 | Sequenza arrivo/inizio/fine offline | Pendenza persistente, ACK una sola volta, niente doppio evento. |
| UXT-031 | Evento offline incompatibile | Conflitto esplicito, non sovrascrittura o retry cieco. |
| UXT-032 | Nuova revisione di visita aperta | Badge sparisce solo per revisione letta, riappare su nuova. |
| UXT-033 | Mappa O | Percorso/sede/visite, legenda e ritorno, niente colleghi, navigazione opzionale. |
| UXT-034 | GPS veicolo stale | Hub mostra ultima posizione e timestamp, non live falso. |
| UXT-035 | Checklist extra duplicata e aggiunta | Una voce per tipo, spunte precedenti preservate, carenza alert. |
| UXT-036 | Visita non eseguita vs interrotta | Percorsi e motivi distinti, niente recupero automatico interrotta. |
| UXT-037 | Correzione indirizzo da O | Solo proposta, approvazione A e nessuna riscrittura automatica confermate. |
| UXT-038 | Due A prendono in carico urgenza chat | Un responsabile attivo, nessun effetto sul piano. |
| UXT-039 | Responsabile chat non disponibile | Riassegnazione o aperta non assegnata; nessuna auto-chiusura. |
| UXT-040 | Ricerca allegati OCR cross-scope | Nessun risultato o conteggio non autorizzato. |
| UXT-041 | Invio allegato offline e quarantena | Stati distinti, nessuna esposizione prima di pronto. |
| UXT-042 | Messaggio inviato e annuncio aperto | Non modificabile; apertura non equivale comprensione, no reminder obbligatorio. |
| UXT-043 | Push fuori turno, pausa interna e intervallo spezzato | Soppressa fuori e tra segmenti, ammessa in pausa interna; non letti al rientro. |
| UXT-044 | Trasferimento temporaneo sede O | Scope corrente esclusivo, niente vecchi canali/visite non autorizzati. |
| UXT-045 | Scadenza titolo offline e wipe richiesto | Blocco alla scadenza/revoca nota; wipe non dichiarato applicato prima esito. |
| UXT-046 | A tenta statistica, audit o concessione delega | Azioni assenti e API negate; niente accesso tramite export o link. |
| UXT-047 | D aggrega sedi e dati mancanti | Filtri, qualità, versioni, niente percentuali inventate o cross-company. |
| UXT-048 | D revoca delega prima di conferma GDPR | Comando negato; storico ordinario rimane protetto. |
| UXT-049 | Override/reset parametro sede | Ereditarietà e origine esplicite, nessuna simulazione/variazione silente piano. |
| UXT-050 | GP inizializza e disabilita tenant | Solo metadati tecnici; audit e blocco; nessuna consultazione pazienti. |
| UXT-051 | Onboarding ripreso dopo logout | Progressi preservati, verifica minima server, scomparsa wizard dopo completamento. |
| UXT-052 | Keyboard e screen reader su hub | Tutte le azioni essenziali raggiungibili, focus e label corretti; alternative al drag. |
| UXT-053 | Testo Android ingrandito e tema accessibilità | Azione primaria leggibile, nessun clipping dati critici; stato non affidato solo al colore. |
| UXT-054 | Risposta persa dopo commit | Recupero esito con ID stabile, non crea seconda prenotazione/evento. |
| UXT-055 | Report pesante durante urgenza | Feedback P4 e operatività P1 non bloccata; verifica prestazioni in HCM-14. |
| UXT-056 | Aggiornamento obbligatorio con pendenti | Gestione coerente con policy, nessuna perdita silente o nuova azione incompatibile. |

## 14. Decisioni aperte e condizioni di chiusura

| ID | Oggetto | Condizione / responsabilità |
|---|---|---|
| UX-TBD-01 | Prototipi originali e identità grafica | Recupero riferimento visuale, verifica UX di agenda/scheda/mappa, palette e design token unitari. Non riscrivere le funzioni approvate. |
| UX-TBD-02 | Librerie componenti, calendario, tabella e griglia | Spike tecnico, versioni/licenze/accessibilità e prestazioni con dati sintetici. Nessuna libreria candidata promossa per sola preferenza. |
| UX-TBD-03 | Navigazione e layout responsive | Verifica prototipo su desktop e Android reali, densità, tasti indietro, testo lungo, contrasto. Nessuna versione minima fissata qui. |
| UX-TBD-04 | Stato e terminologia esatta delle viste | Allineare enum, transizioni, reason code, endpoint e azioni ammissibili a HCM-07/08 e test. |
| UX-TBD-05 | Visibilità chat individuali e account multisede | Chiusura con HCM-04/08, minimo privilegio. Ampliare diritti oltre decisioni richiede autorizzazione esplicita. |
| UX-TBD-06 | Comunicazione riassegnazione e accordo paziente | Formalizzare evidenze operative e casi critici senza imporre telefonia o nuovi obblighi non approvati. |
| UX-TBD-07 | Parametri, soglie, buffer e motivi | Derivare da HCM-03/06 e benchmark; definire spiegazioni, unità e range. Nessun numero di produzione inventato. |
| UX-TBD-08 | Titolo offline, revoche e aggiornamenti | Chiudere sicurezza, gestione pendenti/wipe e compatibilità in HCM-04/08/14, test Android. |
| UX-TBD-09 | Geolocalizzazione e mappe | Verifica giuridica, SDK/provider, licenze cache, comportamento senza rete/permessi. Nessuna attivazione prima clearance. |
| UX-TBD-10 | Metriche statistiche e qualità | Definizioni HCM-11, denominatori, unità, missing, revisione tariffe. |
| UX-TBD-11 | Consegna password temporanea e ultimo D | Procedura sicura e recupero emergenza secondo HCM-04/08, niente esposizione accidentale. |
| UX-TBD-12 | Verifica accessibilità e usabilità | Test task-based con ruoli, tastiera/lettore schermo, dispositivi reali, raccolta problemi; target preliminare non attestato. |
| UX-TBD-13 | Condizioni minime onboarding e cataloghi iniziali | Checklist backend e contenuti approvati, nessun minimo quantitativo arbitrario. |

La scelta di menu, sezioni logiche, wireframe, stati testuali e target preliminare di accessibilità può essere sviluppata senza riaprire i requisiti. Variazioni sostanziali di funzionalità, costi, permessi, obblighi del personale o modalità di trattamento dati devono invece essere esplicitamente sottoposte al responsabile del progetto. Le questioni giuridiche e di sicurezza non sono chiuse da questa specifica.

## 15. Tracciabilità puntuale delle decisioni di interfaccia

La matrice seguente collega ogni decisione 3.3, 3.4 e 3.5 al requisito HCM-02 e al punto concreto di HCM-09. Non equipara una schermata a una funzionalità indipendente: componenti e pannelli possono essere condivisi. Le voci di altri domini sono richiamate nelle sezioni e nella matrice supplementare.

| Decisione | Requisito | Interfaccia / flusso |
|---|---|---|
| 3.3.1 | REQ-CHT-001 | UI-CHT-02/03 |
| 3.3.2 | REQ-CHT-002 | UI-CHT-02 |
| 3.3.3 | REQ-CHT-003 | UI-CHT-03/10 |
| 3.3.4 | REQ-CHT-004 | UI-CHT-04, FLOW-12 |
| 3.3.5 | REQ-CHT-005 | UI-CHT-04, FLOW-12 |
| 3.3.6 | REQ-CHT-006 | UI-CHT-05 |
| 3.3.7 | REQ-CHT-007 | UI-CHT-01/06 |
| 3.3.8 | REQ-CHT-008 | UI-CHT-03 |
| 3.3.9 | REQ-CHT-009 | §6, FLOW-12 |
| 3.3.10 | REQ-CHT-010 | UI-CHT-07/08 |
| 3.3.11 | REQ-CHT-011 | UI-CHT-09 |
| 3.3.12 | REQ-CHT-012 | UI-CHT-07, FLOW-13 |
| 3.3.13 | REQ-CHT-013 | FLOW-13 |
| 3.3.14 | REQ-CHT-014 | FLOW-13 |
| 3.3.15 | REQ-CHT-015 | FLOW-13 |
| 3.3.16 | REQ-CHT-016 | §6, §7.1 |
| 3.3.17 | REQ-CHT-017 | §6, FLOW-16 |
| 3.3.18 | REQ-CHT-018 | §6 |
| 3.3.19 | REQ-CHT-019 | UI-CHT-03/10 |
| 3.3.20 | REQ-CHT-020 | UI-CHT-06 |
| 3.4.1 | REQ-HUB-001 | UI-HUB-01 |
| 3.4.2 | REQ-HUB-002 | UI-HUB-02/03 |
| 3.4.3 | REQ-HUB-003 | UI-VIS-02 |
| 3.4.4 | REQ-HUB-004 | UI-HUB-06, UI-VIS-11 |
| 3.4.5 | REQ-HUB-005 | UI-VIS-02 |
| 3.4.6 | REQ-HUB-006 | UI-REQ-04/05 |
| 3.4.7 | REQ-HUB-007 | UI-REQ-08 |
| 3.4.8 | REQ-HUB-008 | UI-VIS-06 |
| 3.4.9 | REQ-HUB-009 | UI-VIS-03 |
| 3.4.10 | REQ-HUB-010 | UI-HUB-08 |
| 3.4.11 | REQ-HUB-011 | UI-VIS-04, FLOW-06 |
| 3.4.12 | REQ-HUB-012 | UI-VIS-09/10 |
| 3.4.13 | REQ-HUB-013 | UI-VIS-13 |
| 3.4.14 | REQ-HUB-014 | UI-HUB-05 |
| 3.4.15 | REQ-HUB-015 | UI-HUB-07 |
| 3.4.16 | REQ-HUB-016 | UI-AUTH-04 |
| 3.4.17 | REQ-HUB-017 | UI-HUB-06 |
| 3.4.18 | REQ-HUB-018 | §3.1, §6 |
| 3.4.19 | REQ-HUB-019 | UI-VIS-01/05 |
| 3.4.20 | REQ-HUB-020 | UI-VIS-05 |
| 3.4.21 | REQ-HUB-021 | UI-VIS-07 |
| 3.4.22 | REQ-HUB-022 | UI-VIS-08 |
| 3.4.23 | REQ-HUB-023 | UI-APP-05, FLOW-09 |
| 3.4.24 | REQ-HUB-024 | UI-REQ-08 |
| 3.4.25 | REQ-HUB-025 | UI-REQ-03 |
| 3.4.26 | REQ-HUB-026 | UI-REQ-05, FLOW-01 |
| 3.4.27 | REQ-HUB-027 | UI-RES-04, FLOW-01 (turni reali, nessun calendario festivi separato) |
| 3.4.28 | REQ-HUB-028 | FLOW-01/03/06 |
| 3.4.29 | REQ-HUB-029 | UI-REQ-01 |
| 3.4.30 | REQ-HUB-030 | UI-REQ-10 |
| 3.4.31 | REQ-HUB-031 | UI-VIS-01, FLOW-01 |
| 3.4.32 | REQ-HUB-032 | UI-REQ-09 |
| 3.4.33 | REQ-HUB-033 | UI-REQ-03, §3.3 |
| 3.4.34 | REQ-HUB-034 | FLOW-18 |
| 3.5.1 | REQ-APP-001 | UI-APP-01, §3.3 |
| 3.5.2 | REQ-APP-002 | UI-APP-03/04/05 |
| 3.5.3 | REQ-APP-003 | UI-APP-02 |
| 3.5.4 | REQ-APP-004 | UI-APP-08/09 |
| 3.5.5 | REQ-APP-005 | UI-APP-10, FLOW-10 |
| 3.5.6 | REQ-APP-006 | UI-APP-11/12 |
| 3.5.7 | REQ-APP-007 | UI-APP-07 |
| 3.5.8 | REQ-APP-008 | UI-APP-13 |
| 3.5.9 | REQ-APP-009 | §7.3 |
| 3.5.10 | REQ-APP-010 | UI-APP-14 |
| 3.5.11 | REQ-APP-011 | UI-APP-15 |
| 3.5.12 | REQ-APP-012 | UI-APP-01/11, §3.3 |

### 15.1 Tracciabilità degli altri domini con superficie utente

| Dominio | Requisiti espliciti | Punti HCM-09 |
|---|---|---|
| Richieste | REQ-REQ-001, REQ-REQ-002, REQ-REQ-003, REQ-REQ-004, REQ-REQ-005, REQ-REQ-006, REQ-REQ-007, REQ-REQ-008, REQ-REQ-009 | §5.2, FLOW-01/02/03, §5.3 |
| Ciclo vita | REQ-LIF-001, REQ-LIF-002, REQ-LIF-003, REQ-LIF-004, REQ-LIF-005, REQ-LIF-006, REQ-LIF-007, REQ-LIF-008 | §5.1/5.2/5.3, §9, FLOW-02, §11 |
| Operatori | REQ-STA-001, REQ-STA-002, REQ-STA-003, REQ-STA-004, REQ-STA-005, REQ-STA-006, REQ-STA-007, REQ-STA-008, REQ-STA-009, REQ-STA-010, REQ-STA-011, REQ-STA-012, REQ-STA-013, REQ-STA-014, REQ-STA-015, REQ-STA-016 | §5.4, §7.1, FLOW-02/04/05/08/18 |
| Veicoli | REQ-VEH-001, REQ-VEH-002, REQ-VEH-003, REQ-VEH-004, REQ-VEH-005, REQ-VEH-006, REQ-VEH-007, REQ-VEH-008, REQ-VEH-009 | §5.2/5.4, FLOW-04/10, §11; vincoli di rientro server HCM-03/06 |
| Percorsi | REQ-OPS-001, REQ-OPS-002, REQ-OPS-003, REQ-OPS-005, REQ-OPS-006, REQ-OPS-007, REQ-OPS-008, REQ-OPS-009, REQ-OPS-010, REQ-OPS-011, REQ-OPS-012, REQ-OPS-013 | §5.1/5.2/5.3, §7, FLOW-07/08/09/18; REQ-OPS-004 assorbito |
| Ottimizzazione | REQ-OPT-001, REQ-OPT-003, REQ-OPT-004, REQ-OPT-005, REQ-OPT-006, REQ-OPT-007, REQ-OPT-008, REQ-OPT-009, REQ-OPT-010, REQ-OPT-011, REQ-OPT-012, REQ-OPT-013, REQ-OPT-014, REQ-OPT-015, REQ-OPT-016 | §5.2, §8 parametri, FLOW-01/02/03/18, §11; REQ-OPT-002 superato |
| Reporting | REQ-REP-001, REQ-REP-002, REQ-REP-003, REQ-REP-004, REQ-REP-005, REQ-REP-006, REQ-REP-007, REQ-REP-008, REQ-REP-009 | §9, FLOW-15 |
| Sicurezza | REQ-SEC-001, REQ-SEC-002, REQ-SEC-003, REQ-SEC-004, REQ-SEC-005, REQ-SEC-006, REQ-SEC-007, REQ-SEC-008, REQ-SEC-009, REQ-SEC-010, REQ-SEC-011, REQ-SEC-012 | §2/4/7/8/9, FLOW-16/17, §12; requisiti infrastrutturali 6.1.13–16 non introducono UI ordinaria |
| Configurazione | REQ-CFG-001, REQ-CFG-002, REQ-CFG-003, REQ-CFG-004, REQ-CFG-005, REQ-CFG-006, REQ-CFG-007, REQ-CFG-008, REQ-CFG-009, REQ-CFG-010 | §3.4, §8, FLOW-14 |
| Architettura con impatti UX | REQ-ARC-003, REQ-ARC-004, REQ-ARC-005, REQ-ARC-008, REQ-ARC-009, REQ-ARC-010, REQ-ARC-011, REQ-ARC-015, REQ-ARC-017 | §2/3/5/6/7/11; HCM-05–08 per implementazione |

## 16. Esclusioni, limiti e revisioni

Non sono introdotti: cartella clinica/PAI, calendari indisponibilità paziente, telefonia/VoIP, inventario, paghe e contabilità, modifiche massive, cancellazione diretta chat, gestione consegne dedicata tra amministrativi, centro crisi separato, centro sync dedicato, statistiche O o A, obiettivi performance, configurazione arbitraria retention/sicurezza, GPS smartphone continuo, mappa colleghi su O, tracking storico completo GPS veicoli, ripristino infrastrutturale da hub, portale GDPR o registro legale. Il prodotto mantiene le funzionalità approvate nella prima versione operativa, non un MVP incompleto.

La specifica è stata elaborata dal riepilogo consolidato e dai file HCM-01–08; non è stata recuperata integralmente la trascrizione originale delle decisioni né verificato il disegno pixel-perfect del prototipo Android. Le scelte di layout, componenti, etichette, navigazione, scenari di accettazione e target accessibilità sono formalizzazioni preliminari, non nuove decisioni aziendali. Gli endpoint citati sono contratti preliminari di HCM-08, non chiamate reali. Non sono stati prodotti mockup interattivi, codice UI o test eseguiti. I riferimenti testuali non sostituiscono verifica di coerenza semantica completa. Prima del rilascio sono necessari prototipi, test UX/accessibilità, test contrattuali, verifica dei permessi e dei flussi offline con dispositivi reali. Le condizioni giuridiche GPS e le misure di sicurezza rimangono vincoli di produzione.

| Versione | Data | Revisione |
|---|---|---|
| 1.0.0-draft | 29 novembre 2026 | Prima formalizzazione delle interfacce e dei flussi, basata su HCM-01–08 e sulle sette riconciliazioni. |

**Fine HCM-09.**
