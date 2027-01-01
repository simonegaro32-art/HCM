# L13 — Guida alla prova di M09: messaggi, urgenti, annunci e ricerca

Per il titolare. Scenario UA-09 (HCM-14). Il Mac fa da ufficio, in Chrome; il telefono Android **finto**, dentro il Mac, fa da operatore.
Dati inventati, niente costi. Serve circa mezz'ora.

**Quando farla:** fra le 7 e le 21. Nella demo il turno di oggi va dalle 7 alle 21, e fuori turno l'app tace.

## A. Preparare

Segui la parte A della [guida di M08](../m08/L13_Guida_Prova_M08.md): demo aggiornata, telefono finto, app. Se le hai già fatte per M08,
rifai A1 (scaricare di nuovo il progetto) e A3 (l'app nuova): quelle di prima non hanno i messaggi. Usa il link **«Scarica l'app»** del
messaggio con cui ti ho mandato questa guida.

Poi apri due finestre di Chrome, così fai due persone dell'ufficio:

1. Una finestra normale: entra come `laura.conti`, sede Roma Centro.
2. Una finestra in incognito (menu «File», «Nuova finestra di navigazione in incognito»): entra come `marco.riva`, sede Roma Centro.

Nell'app entra come `anna.neri`, codice azienda `demo`.

## B. Le prove

### 1. Un messaggio

1. Nella finestra di Laura premi «Messaggi», poi «Scrivi a un operatore». Scegli Anna Neri, «L'operatore e tutto l'ufficio», «Apri la
   conversazione». Scrivi due parole e «Invia».
2. Guarda l'app, restando in «Agenda», e aspetta al massimo un minuto.

**Deve succedere:** in alto compare «1 messaggio da leggere.» e accanto a «Chat» il numero 1. L'app non suona e non copre niente.

3. Tocca la striscia, apri «Ufficio della sede», leggi e rispondi.

**Deve succedere:** la striscia sparisce. In Chrome arriva la risposta.

### 2. Un messaggio urgente

1. Nell'app, nella stessa conversazione, scrivi «Ho bisogno di aiuto», metti la spunta su «Segnare come urgente» e premi «Inviare come
   urgente».
2. Nella finestra di Laura, in «Messaggi», premi «Prendi in carico».

**Deve succedere:** nell'app, sotto il messaggio, c'è scritto che se ne occupa Laura.

3. Nella finestra di Marco muovi il mouse e premi qualcosa, così risulta al lavoro. Poi in quella di Laura, in alto, premi «Non sono
   disponibile».

**Deve succedere:** l'urgenza passa da sola a Marco.

4. Nella finestra di Marco, in «Messaggi», premi «Risolvi», scrivi com'è finita e «Segna come risolta». Poi Laura preme «Torna disponibile».

**Deve succedere:** nell'app Anna legge com'è finita.

### 3. Una foto e un documento

1. Nell'app, nella conversazione, premi «Allegare una foto o un file», poi «Scattare una foto». Invia.
2. Nella finestra di Laura, in quella conversazione, apri la foto. Poi allega un PDF qualsiasi **senza dati veri** e invialo.
3. Nell'app apri il PDF.

**Deve succedere:** ogni file si apre solo dopo il controllo antivirus. Se resta «in controllo», aspetta un minuto: l'antivirus si sta
avviando.

### 4. Un annuncio

1. Nella finestra di Laura premi «Annunci», «Scrivi un annuncio», metti titolo e testo, «Pubblica l'annuncio».
2. Nell'app tocca la striscia, poi «Annunci della sede», e apri l'annuncio.
3. In Chrome premi «Vedi chi l'ha aperto».

**Deve succedere:** c'è Anna con l'ora. È una cosa da decidere: ti va bene che l'ufficio lo veda?

### 5. Cercare

1. Nella finestra di Laura, in «Messaggi», premi «Cerca nell'archivio» e cerca una parola che sta **dentro** il PDF di prima. Se non la
   trova, riprova dopo un minuto: il file va prima letto.
2. Nell'app, in «Chat», premi «Cercare nei messaggi» e cerca una parola dell'annuncio.

**Deve succedere:** Laura trova il PDF, Anna trova l'annuncio.

### 6. Fuori turno

1. Nell'app apri «Profilo», «Finire il turno prima», scegli «Motivo personale» e conferma. Se dice che c'è una visita aperta, chiudila prima.
2. Aspetta un minuto. Nella finestra di Laura scrivi un altro messaggio ad Anna.

**Deve succedere:** in Chrome si legge che Anna adesso non è in turno e l'app non lo segnala. Il messaggio parte lo stesso. Nell'app
**non** compare la striscia: c'è solo il numero accanto a «Chat».

3. In Chrome apri «Operatori», poi Anna Neri, e sotto «Assenze» premi «Annulla assenza». Aspetta un minuto.

**Deve succedere:** nell'app torna la striscia con quello che c'è da leggere.

### 7. Sguardo libero

Segna parole poco chiare, pulsanti che non trovi, passaggi di troppo.

## C. Se qualcosa non va

| Che cosa vedi | Che cosa fare |
|---|---|
| L'app non si collega | `bash scripts/demo.sh riattacca` |
| La striscia non compare | Controlla di essere fra le 7 e le 21, e aspetta un minuto |
| Gli allegati non si mandano | Aspetta due minuti; poi copia nel thread quello che dice il Terminale, **senza** la password |
| Altro | La tabella C della guida di M08 |

Ricorda: con l'app **chiusa** il telefono non avvisa di niente. Non è un difetto della prova: serve un servizio esterno, che devi scegliere tu.

Alla fine: `bash scripts/demo.sh ferma`. I dati restano.

## D. Esiti

| # | Prova | Esito (va bene / non va / non provata) | Note |
|---|---|---|---|
| 1 | Messaggio | | |
| 2 | Urgente | | |
| 3 | Foto e documento | | |
| 4 | Annuncio | | |
| 5 | Cercare | | |
| 6 | Fuori turno | | |
| 7 | Sguardo libero | | |

Basta scrivere gli esiti nel thread, anche con parole tue.

Stato: **NOT_RUN** finché il titolare non fa la prova. Una parte dei passi gira anche da sola a ogni modifica
(`frontend/test/reale/comunicazioni.spec.ts`, `allegati.spec.ts`, `scripts/ci/android_emulatore.sh`): non sostituisce la prova.
