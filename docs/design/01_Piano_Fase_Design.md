# Fase Design — nuova interfaccia, più semplice

Data 2027-01-02, sopra `ace3809`. Richiesta del titolare (2027-01-02): «aggiungi una fase in cui Cambia il design dell'interfaccia, usa il plug in ad hoc che ti ho installato e poi rendi la user interface molto più semplice e intuitiva questo fallo prima del 12». Decisione: DEC-219. Fonti: HCM-09 §2, §3, §7; REQ-HUB-001, REQ-APP-001; skill `hcm-design` e `ui-ux-pro-max`.

Questo è il **piano**: non autorizza codice finché il titolare non sceglie lo stile (DEC-22). Ogni ondata ripassa da `hcm-plan`.

## 1. Quando

Dopo l'ondata 5 di M11 e prima delle ondate 6 (accessibilità) e 7 (prove finali), così quelle controllano l'interfaccia nuova. È una fase a sé, senza un gate in più: l'esito entra nel report di G-M11.

## 2. Che cosa complica l'interfaccia di oggi

Guardato il 2027-01-02: l'hub in Chromium con dati finti (Direzione, una sede), l'app leggendo il codice delle schermate (**non** su un telefono).

| Dove | Che cosa si vede | Fonte |
|---|---|---|
| Hub, in alto | 20 voci di menu più disponibilità ed «Esci», tutte uguali, su quattro righe; sotto altre 8 pagine | `frontend/src/App.tsx`, `componenti/Lavoro.tsx` |
| Hub, problemi | conflitti, avvisi, indirizzi da controllare e controlli in quattro posti. HCM-09 §3.1 chiede «un flusso coerente, non un centro crisi separato» | idem |
| Hub, Visite | viste salvate, date e filtri sempre aperti (9 campi); calendario e tabella con le stesse visite uno sotto l'altro; il dettaglio si apre in fondo | `frontend/src/hub/Visite.tsx` |
| App, Agenda | 8 pulsanti prima della prima visita | `mobile/src/schermate/Agenda.tsx` |
| App, Visita | indirizzo dopo stato, istruzioni e orario; fino a sei sezioni; azioni rare accanto a quelle di ogni giorno | `mobile/src/schermate/Visita.tsx` |
| Parole | «fattibilità», «occorrenza», «conflitti operativi», «cataloghi», «parametri» | testi di hub e app |

## 3. Proposte mostrate al titolare

Pagina privata del titolare con le schermate finte: «Tre proposte per la nuova interfaccia» (2027-01-02); copia nei file del progetto, `design/index.html`.

| Proposta | Idea | Carattere, colore | Limite |
|---|---|---|---|
| **A. Giornata** (consigliata) | menu a sinistra, elenco della giornata con «Da sistemare» in cima, visita aperta accanto | Atkinson Hyperlegible Next, verde petrolio | chi è libero si vede meno che in B |
| B. Lavagna | menu in alto, una riga per persona e gli orari in colonna | IBM Plex Sans, blu | più ricca da leggere, si scorre con molte persone |
| C. Passo passo | una cosa per volta, pulsanti grandi | Figtree, viola | più passaggi per chi la usa tutto il giorno |

**Scelta: in attesa del titolare.** Quando arriva si registra con una DEC, insieme al menu e alla deroga del §4.

## 4. Menu proposto, uguale nelle tre

| Voce | Pagine di oggi |
|---|---|
| Oggi | Inizio, Conflitti operativi, Avvisi, Indirizzi da controllare, controllo delle visite |
| Visite | Visite, Richieste, Bozze, Mappa dei mezzi, Storico, Esporta |
| Pazienti | Pazienti |
| Squadra | Operatori, Turni, Veicoli, Checklist |
| Messaggi | Messaggi, urgenze, Annunci |
| Statistiche | Statistiche (solo Direzione) |
| Impostazioni | Sedi, Cataloghi, Parametri, Logo e nome, Formati Excel, Account, Permessi e deleghe, Eventi, configurazione iniziale finché non è completata |
| Sempre in alto | azienda e sede, Cerca, il proprio nome (Il mio account, disponibilità per le urgenze, Esci) |

App: in basso Oggi, Mappa, Messaggi, Profilo; la checklist si apre dalla cima di Oggi. **È una deroga** a REQ-APP-001, CA-APP-001-01 e HCM-09 §3.3 (dock con cinque sezioni): vale solo se il titolare la accetta scegliendo la proposta.

## 5. Ondate (un thread nuovo ciascuna): 6

| Ondata | Contenuto |
|---|---|
| D1 | Colori, carattere e misure nei file di token di hub e app; carattere incluso nel pacchetto (DEC-16); componenti comuni; menu nuovo dell'hub con le pagine di oggi dentro; elenco unico delle parole |
| D2 | Hub: Oggi, Visite e visita aperta accanto |
| D3 | Hub: richieste, programmazione, problemi da sistemare, bozze, pazienti |
| D4 | Hub: Squadra, Messaggi, Statistiche, Impostazioni, accesso (con l'avviso se la password copiata ha uno spazio) |
| D5 | App: barra in basso, Oggi, visita e sue azioni, accesso |
| D6 | App: il resto. Poi demo aggiornata, guide L13 riviste, prova con il titolare |

Dopo ogni ondata l'hub e l'app restano usabili: si uniscono solo pezzi finiti, con CI verde.

## 6. Che cosa non cambia

1. Server, contratto API, permessi, RLS e dati. Se una pagina nuova chiede una lettura che non c'è, l'ondata si ferma e lo scrive.
2. Una voce di menu nascosta resta solo una comodità: decide il server.
3. Azienda e sede sempre visibili (UI-PR-01); anteprima prima di ogni conferma (UI-PR-02); i problemi importanti non si possono nascondere e i riquadri restano personalizzabili (REQ-HUB-001).
4. Nell'app arrivo, inizio e fine restano azioni distinte e confermate; restano lo stato senza rete e la coda.
5. Tastiera, focus e testo ingrandito provati in ogni ondata; l'audit completo resta all'ondata 6 di M11 (UX-TBD-12).
6. Nessuna libreria a pagamento, nessun carattere o icona caricati da Internet.

## 7. Rischi

| Rischio | Come si evita |
|---|---|
| Molte prove cercano pulsanti per nome o posizione e diventano rosse | Si aggiorna il percorso della prova, mai ciò che verifica; prove citate: `docs/m11/mappa_prove.toml` (DEC-213) |
| Una funzione sparisce nel riordino | Il §4 è l'elenco di controllo: ogni pagina di oggi deve essere raggiungibile |
| Un permesso negato lascia una voce vuota | Le regole che oggi nascondono le voci passano al menu nuovo, con le loro prove |
| Due thread sugli stessi file | La fase parte dopo l'ondata 5 di M11 |

Gli altri difetti che il titolare ha visto nella demo si raccolgono con lui a sviluppo finito (sua scelta). Se riguardano una pagina in corso, li dice nel thread dell'ondata.
