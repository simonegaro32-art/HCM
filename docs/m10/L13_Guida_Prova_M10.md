# L13 — Guida alla prova di M10: statistiche, report ed esportazioni

Per il titolare. Scenario UA-10 (HCM-14). Basta il Mac con Chrome: l'app non serve. Dati inventati, niente costi. Serve circa mezz'ora.

## A. Preparare

Segui A1 della [guida di M08](../m08/L13_Guida_Prova_M08.md): scaricare di nuovo il progetto e avviare la demo. Quella di prima non ha le statistiche. Tieni visibile la password.

In Chrome entra come `direzione`, codice azienda `demo`, sede Roma Centro.

## B. Le prove

### 1. I numeri di due sedi

1. In alto premi «Statistiche».
2. In «Periodo» scegli «Scegli le date»: primo giorno oggi, ultimo giorno fra due settimane. Premi «Calcola».
3. Segna il numero accanto a «Visite confermate».
4. Togli la spunta a «Ostia» e premi di nuovo «Calcola». Poi rimetti Ostia, togli «Roma Centro» e calcola ancora.

**Deve succedere:** i numeri delle due sedi, sommati, fanno quello di prima. La pagina avverte che il periodo non è ancora finito. Dove un dato manca c'è scritto perché, e non compare uno zero.

### 2. Costi e ricavi

1. Premi «Tariffe per costi e ricavi». Apri una qualifica, scrivi un costo orario inventato e «Salva tariffa». Fai lo stesso per le altre qualifiche e per il costo al chilometro.
2. «Torna alle statistiche», rimetti tutte e due le sedi, «Calcola».

**Deve succedere:** compare il costo diretto stimato. C'è scritto che è una stima.

### 3. Confrontare

1. In «Che cosa vedere» scegli «Confronto fra le sedi» e «Calcola».
2. Poi «Andamento nel tempo», un punto «Ogni giorno», e «Calcola».

**Deve succedere:** le sedi sono in ordine di nome, non di risultato. Da nessuna parte trovi una classifica delle persone o un giudizio su di loro.

### 4. Un report

1. In «Che cosa vedere» torna a «I numeri del periodo», «Calcola», poi premi «Scarica PDF» e apri il file.
2. Premi «Report», «Salva un modello», dagli un nome, «Salva modello». Poi «Prepara» e «Prepara il report».

**Deve succedere:** il PDF ha gli stessi numeri della pagina. Il report è pronto entro un minuto e si può scaricare per un'ora.

### 5. L'ufficio non vede le statistiche

1. Apri una finestra in incognito (menu «File») ed entra come `laura.conti`, sede Roma Centro.

**Deve succedere:** il pulsante «Statistiche» non c'è.

### 6. Esportare un elenco

1. Nella finestra di Laura, fra le pagine della sede, premi «Esporta».
2. Scegli «Visite», periodo «Prossimi 7 giorni, oggi compreso». Aggiungi la colonna «Indirizzo», poi togline una che non ti serve (in un PDF ne entrano 8). Apri «Cambia l'ordine delle colonne» e sposta «Paziente» in cima. Premi «Scarica il file».
3. Scegli «Pazienti», formato «Excel», e scarica.
4. Premi «Salva come nuovo modello» e dagli un nome.

**Deve succedere:** nei file ci sono le colonne scelte, in quell'ordine, e solo la sede aperta. In Excel c'è un secondo foglio con sede, filtri e data.

5. In alto premi «Cambia sede», scegli Ostia, torna in «Esporta» e premi «Usa» sul modello.

**Deve succedere:** il modello c'è anche qui. Nel file non c'è nessun paziente di Roma.

### 7. Le comunicazioni

1. Scegli «Comunicazioni».

**Deve succedere:** la pagina dice che i messaggi individuali non si esportano. È una cosa da decidere: ti va bene?

### 8. Sguardo libero

Segna parole poco chiare, pulsanti che non trovi, passaggi di troppo.

## C. Se qualcosa non va

| Che cosa vedi | Che cosa fare |
|---|---|
| Un report resta «In attesa» per più di due minuti | Copia nel thread quello che dice il Terminale, **senza** la password |
| «Statistiche» non c'è nemmeno per la Direzione | Hai la demo vecchia: rifai A1 |
| Excel mostra CAP senza lo zero davanti | Succede con il formato CSV: scegli «Excel» |
| Altro | La tabella C della guida di M08 |

Alla fine cancella i file scaricati e scrivi `bash scripts/demo.sh ferma`. I dati della demo restano.

## D. Esiti

| # | Prova | Esito (va bene / non va / non provata) | Note |
|---|---|---|---|
| 1 | Numeri di due sedi | | |
| 2 | Costi e ricavi | | |
| 3 | Confrontare | | |
| 4 | Report | | |
| 5 | L'ufficio non vede le statistiche | | |
| 6 | Esportare un elenco | | |
| 7 | Comunicazioni | | |
| 8 | Sguardo libero | | |

Basta scrivere gli esiti nel thread, anche con parole tue.

Stato: **NOT_RUN** finché il titolare non fa la prova. Una parte dei passi gira anche da sola a ogni modifica (`frontend/test/reale/hub.spec.ts`): non sostituisce la prova.
