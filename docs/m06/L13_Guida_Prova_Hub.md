# L13 — Guida alla prova dell'hub sul Mac

Per il titolare. Scenari UA-01, UA-02, UA-05 e UA-12 (HCM-14), più gli account (residuo di G-M03 e G-M04). Scelta D33,
decisione DEC-117. Tutto gira sul Mac con dati **inventati**: niente internet dopo l'installazione, niente costi. Non inserire
dati di persone vere.

Serve circa un'ora. Si può fare in più volte: la demo resta com'è finché non la cancelli.

## A. Preparare il Mac (solo la prima volta)

1. **Google Chrome.** Se non c'è, scaricalo da <https://www.google.com/chrome/>. Con Safari l'accesso alla demo non funziona.
2. **Docker Desktop**, il programma che fa girare il server sul Mac. Vai su <https://www.docker.com/products/docker-desktop/>,
   scarica la versione per Mac. Per sapere quale: menu mela, «Informazioni su questo Mac». Se leggi «Chip Apple M…» scegli
   «Apple Silicon», se leggi «Intel» scegli «Intel chip». Apri il file scaricato e trascina Docker in Applicazioni.
3. Apri Docker dalle Applicazioni e accetta le condizioni. Se chiede di creare un account, si può saltare («Skip»). Aspetta
   che in basso a sinistra compaia «Engine running». Docker deve restare aperto durante la prova.
4. **Il progetto.** Apri <https://github.com/simonegaro32-art/hcm/archive/refs/heads/main.zip>: si scarica un file ZIP.
   Se nella cartella Download non compare già la cartella `hcm-main`, fai doppio clic sullo ZIP.

## B. Avviare la demo

1. Apri **Terminale** (tasti Cmd e Spazio insieme, scrivi `Terminale`, Invio).
2. Copia questa riga, incollala nel Terminale e premi Invio:

   ```
   cd ~/Downloads/hcm-main && bash scripts/demo.sh
   ```

   Se il Mac chiede se il Terminale può leggere la cartella Download, rispondi «Consenti».
3. Aspetta la scritta **Pronta.** La prima volta scarica i programmi e può volerci parecchio, dipende dalla connessione.
4. Sotto «Pronta.» trovi l'indirizzo, i nomi utente e la **password**, uguale per tutti. Per rivederli:
   `bash scripts/demo.sh credenziali`

## C. Entrare

1. In Chrome apri <http://localhost:8090>.
2. Codice azienda `demo`, nome utente `laura.conti`, la password del Terminale. Premi «Accedi».
3. Scegli «Roma Centro (ROMA)» e conferma la sede.

**Deve succedere:** vedi «Oggi in sede» con un riquadro giallo «Da sistemare (1 conflitto aperto)», le visite di oggi, le
richieste da pianificare e gli operatori in turno.

## D. Le prove

Segui l'ordine. Per ogni prova segna l'esito nella tabella del punto F.

### 1. Da una richiesta a una visita confermata (UA-01)

1. In «Inizio», fra le richieste da pianificare, premi quella di **Medicazione** (paziente Greco Aldo).
2. Premi «Cerca slot». Compaiono fino a cinque orari possibili, in ordine.
3. Sul primo premi «Anteprima e conferma»: vedi orario, viaggio, veicolo e operatore. Non è ancora una visita.
4. Premi subito «Conferma le visite» senza compilare altro. **Deve rifiutare**: manca la verifica col paziente.
5. Scegli canale «Telefono», esito «Il paziente accetta», premi «Usa l'ora attuale», poi «Conferma le visite».

**Deve succedere:** «Fatto: il server ha confermato 1 visita». La visita compare nella pagina «Visite», nel giorno scelto.

### 2. Una serie di visite, con turni inseriti solo in parte (UA-02)

1. Torna a «Inizio» e premi la richiesta di **Logopedia** (Sartori Nadia).
2. Premi «Proponi per la serie» e aspetta.
3. Premi «Anteprima e conferma della serie». Sulla prima visita compila la verifica col paziente come prima, poi «Copia la
   prima verifica sulle altre spuntate» e «Conferma le visite».

**Deve succedere:** si confermano solo le date per cui ci sono turni. Le altre restano «Da pianificare», con il motivo.

### 3. Un veicolo si ferma: il conflitto (parte di UA-04)

1. In alto premi «Conflitti operativi», poi «Apri» sulla riga «Veicolo fermato dopo la conferma».
2. Nota che la visita è **ancora confermata**: il sistema segnala, non sposta nulla da solo.
3. Premi «Cerca rimedi»: compaiono al massimo tre alternative. Su una premi «Usa questo rimedio».
4. Scegli il motivo, come hai sentito il paziente, la sua risposta, l'ora, poi «Conferma la modifica».

**Deve succedere:** «Fatto: visita modificata» e i conflitti aperti diventano 0.

### 4. Due persone sulla stessa visita (UA-05)

1. Lascia aperta la finestra di Laura. Apri una finestra in incognito di Chrome (Cmd, Maiuscole e N insieme), vai su
   <http://localhost:8090> ed entra come `marco.riva`, stessa password e stessa sede.
2. In tutte e due le finestre: pagina «Visite», in «Trova fra queste visite» scrivi `Costa` (se non c'è premi «Settimana
   dopo»), apri la visita e premi «Modifica la visita».
3. Aspetta mezzo minuto: Marco vede l'avviso che Laura Conti sta lavorando sulla stessa visita.
4. Cambia la durata: 25 minuti da Laura, 20 da Marco. In tutte e due premi «Calcola l'anteprima» e compila motivo e verifica
   col paziente.
5. Conferma **prima** da Laura, **poi** da Marco.

**Deve succedere:** quella di Laura passa. Quella di Marco viene rifiutata con una spiegazione e nulla viene sovrascritto. Nella
pagina «Bozze» di Marco c'è ancora il suo lavoro.

### 5. Gli account

Esci dalla finestra in incognito ed entra come `direzione`.

1. **Creare.** In alto premi «Account», «Nuovo account»: nome utente `prova.rossi`, nome «Paola Rossi», ruolo Amministrativo,
   sede Roma Centro, «Crea account». Copia la password temporanea: si vede una volta sola.
2. **Primo accesso.** Nella finestra normale esci da Laura ed entra come `prova.rossi` con la password temporanea. Deve
   chiederti di sceglierne una nuova.
3. **Delega.** Come `direzione`, apri Paola Rossi, «Apri permessi e deleghe di questo account». Tipo «Configurazione della
   sede», sede Roma Centro, «Concedi delega» e conferma.
4. **Sospendere.** Torna in «Account», apri Paola Rossi, «Sospendi account», scegli un motivo e conferma. Nella finestra di
   Paola ricarica la pagina: deve tornare alla schermata di accesso e non farla più entrare.
5. **Riattivare e nuova password.** Premi «Riattiva account», poi «Reimposta password». Paola rientra solo con la password
   temporanea nuova.
6. **Verifica in due passaggi** (facoltativa: serve un'app di codici sul telefono, per esempio Google Authenticator). Come
   Paola, «Il mio account», «Verifica in due passaggi»: segui i passi, esci e rientra. Deve chiedere il codice.

### 6. Il gestore attiva una nuova azienda (UA-12)

1. Apri <http://localhost:8090/#/piattaforma>. Nome utente `gestore`, stessa password.
2. Per il codice a 6 cifre scrivi nel Terminale `bash scripts/demo.sh codice` e copialo subito: dura circa 30 secondi.
3. In «Crea una nuova azienda» compila: codice `nuova`, un nome, sede `MI` Milano, nome utente della Direzione `dirigente` e il
   suo nome. Premi «Crea azienda e scarica il PDF» e copia la password temporanea.
4. In una finestra in incognito apri <http://localhost:8090>, codice azienda `nuova`, utente `dirigente`, la password temporanea,
   poi scegline una nuova.
5. Apri «Pazienti».

**Deve succedere:** la nuova azienda è vuota e non vede nessun paziente dell'azienda demo. Il gestore vede solo l'elenco delle
aziende, non i loro pazienti.

### 7. Uno sguardo libero

**Il tragitto fra due case** (nuovo): in «Visite» cerca `Serra` e apri la visita. La tabella «Il giro» mostra la partenza dalla
sede, la casa di un'altra paziente, quella di Serra e il rientro, con i minuti di strada. I tempi sono ancora inventati.

Prova «Cerca», «Storico» e le viste salvate in «Visite». Segna tutto quello che non capisci: parole, colori, pulsanti,
ordine delle cose. È la parte più utile.

### 8. Le novità di M07

Giri, serie, urgenze e assenze hanno una guida a parte: [prova di M07](../m07/L13_Guida_Prova_M07.md). Si fa sulla stessa demo.

## E. Spegnere, ricominciare, problemi

| Cosa vuoi fare | Comando nel Terminale |
|---|---|
| Spegnere e conservare tutto | `bash scripts/demo.sh ferma` |
| Riaccendere | `bash scripts/demo.sh` |
| Cancellare tutto e ripartire da capo | `bash scripts/demo.sh azzera`, scrivi `SI`, poi `bash scripts/demo.sh` |

Se apri un Terminale nuovo, prima scrivi `cd ~/Downloads/hcm-main`.

- «Docker non risponde» o simile: apri Docker Desktop e aspetta «Engine running», poi ripeti il comando.
- Qualsiasi altro errore: copia le ultime righe del Terminale e mandale nel thread, **senza** la password.
- La demo parla di «oggi» e «domani»: se passano giorni dall'avvio, conviene cancellarla e ricrearla.

## F. Esiti

| # | Prova | Esito (va bene / non va / non provata) | Note |
|---|---|---|---|
| 1 | UA-01 richiesta e conferma | | |
| 2 | UA-02 serie | | |
| 3 | Conflitto e rimedio | | |
| 4 | UA-05 due persone | | |
| 5 | Account | | |
| 6 | UA-12 nuova azienda | | |
| 7 | Sguardo libero | | |

Basta scrivere gli esiti nel thread, anche con parole tue: li registro io qui.

Stato: **NOT_RUN** finché il titolare non fa la prova. Gli stessi passi sono stati eseguiti da un browser automatico contro il
server vero (record [W-HUB-002](pacchetti/W-HUB-002.md)), tranne il punto 5.6 e l'installazione su un Mac.
