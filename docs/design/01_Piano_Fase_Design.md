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

1. 2027-01-02, prima versione: A «Giornata» (elenco, verde petrolio, Atkinson Hyperlegible Next), B «Lavagna» (persone e orari, blu, IBM Plex Sans), C «Passo passo» (una cosa per volta, viola, Figtree). Copia nei file del progetto, `design/proposte_v1.html`.
2. Risposta del titolare, stesso giorno: «Voglio sia lavagna che giornata, comunque riduci il numero di sezioni. Per quelle in cui è possibile mettere in un punto impostazioni metti l'icona e raggruppale lì, cerca di semplificare il più possibile così è troppo confusionaria»; poi «Fai una interfaccia ibrida dalle due».
3. Seconda versione, **ibrida**: una pagina «Agenda» senza cambio di vista. A sinistra la lavagna, una riga per persona e le ore in alto; a destra «Da sistemare» e le prossime visite. Toccando una visita, la scheda prende il posto della colonna di destra. Colori e carattere della A. Copia in `design/index.html`.

**Approvazione della versione ibrida: in attesa del titolare.** Quando arriva si registra con una DEC, insieme al menu e alla deroga del §4.

Controllo del disegno con le regole di `ui-ux-pro-max` (`references/quick-reference.md`, 2027-01-02, solo sul disegno): corretti parola accanto a ogni icona (`nav-label-icon`), un solo pulsante principale per schermata (`primary-action`), «Esci» separato (`destructive-nav-separation`), pulsanti alti almeno 44 px (`touch-target-size`), numeri allineati (`number-tabular`). Contrasti calcolati sulle coppie principali di testo: da 7,3 a 16,5. Le stesse regole si ripassano a ogni ondata sulle pagine vere.

Da provare nella D2, perché il disegno mostra quattro persone e sette visite: molte persone, visite brevi o sovrapposte, orari fuori dalla fascia mostrata, alternativa alla lavagna per tastiera e lettore di schermo (UI-PR-04).

## 4. Menu della versione ibrida

| Voce | Pagine di oggi |
|---|---|
| Agenda | Inizio, Visite, Richieste, Bozze, Conflitti operativi, Avvisi, Indirizzi da controllare, controllo delle visite |
| Pazienti | Pazienti |
| Squadra | Operatori, Turni, Veicoli, Mappa dei mezzi, Checklist |
| Messaggi | Messaggi, urgenze, Annunci |
| Ingranaggio, Impostazioni | Sedi, Logo e nome, Cataloghi, Parametri, Formati Excel, Account, Permessi e deleghe, Eventi, Il mio account, disponibilità per le urgenze, Esci; Statistiche (solo Direzione), Storico, Esporta; configurazione iniziale finché non è completata |
| Sempre in alto | azienda e sede, con il cambio di sede; Cerca |

App: in basso Oggi e Messaggi; da Oggi si aprono mappa, materiale da controllare, altri giorni e turni; profilo e telefono stanno sotto l'ingranaggio. **È una deroga** a REQ-APP-001, CA-APP-001-01 e HCM-09 §3.3 (dock con cinque sezioni): vale solo se il titolare approva la versione ibrida.

## 5. Ondate (un thread nuovo ciascuna): 6

| Ondata | Contenuto |
|---|---|
| D1 | Colori, carattere e misure nei file di token di hub e app; carattere incluso nel pacchetto (DEC-16); componenti comuni; menu nuovo dell'hub con le pagine di oggi dentro; elenco unico delle parole |
| D2 | Hub: Agenda ibrida e visita aperta accanto |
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
