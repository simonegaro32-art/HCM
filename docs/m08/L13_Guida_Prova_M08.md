# L13 — Guida alla prova di M08: ufficio e app insieme

Per il titolare. Scenari UA-06, UA-07 e UA-08 (HCM-14). Il Mac fa da ufficio, in Chrome; un telefono Android **finto**, dentro il
Mac, fa da operatore. Dati inventati, niente costi, niente da collegare a internet dopo l'installazione. Serve circa un'ora.

Fai prima, se puoi, la [guida di M06](../m06/L13_Guida_Prova_Hub.md) e quella di [M07](../m07/L13_Guida_Prova_M07.md): spiegano come
si installa Docker, come si apre il Terminale e come si entra nell'ufficio.

**Quando farla:** prima delle 19. Più tardi le visite di prova finirebbero dopo mezzanotte e il programma non le crea.

## A. Preparare (una volta sola)

### A1. La demo aggiornata

1. Scarica di nuovo il progetto: <https://github.com/simonegaro32-art/hcm/archive/refs/heads/main.zip>. Se in Download c'è già una
   cartella `hcm-main`, **prima** apri il Terminale e scrivi `cd ~/Downloads/hcm-main && bash scripts/demo.sh azzera`, poi `SI`.
   Cancella solo i dati inventati. Poi butta la cartella vecchia nel Cestino e apri lo ZIP nuovo.
2. Controlla che Docker Desktop sia aperto e dica «Engine running».
3. Nel Terminale:

   ```
   cd ~/Downloads/hcm-main && bash scripts/demo.sh
   ```

4. Aspetta «Pronta.» e tieni visibile la **password**: è la stessa per l'ufficio e per l'app.

### A2. Il telefono finto

1. Apri **Android Studio**. Se non c'è più, si scarica da <https://developer.android.com/studio>.
2. Nella finestra iniziale premi «More Actions», poi «Virtual Device Manager». Se hai un progetto aperto: menu «Tools»,
   «Device Manager».
3. Accanto al telefono che avevi già usato premi il triangolo ▶. Se l'elenco è vuoto premi «+», scegli un Pixel, poi «Next» e
   «Finish», e aspetta che scarichi.
4. Aspetta la schermata iniziale del telefono. Lascialo aperto.

### A3. L'app

1. Entra in GitHub con il tuo account, poi apri il link **«Scarica l'app»** del messaggio con cui ti ho mandato questa guida. Si scarica
   `hcm-android-apk.zip`: lascialo nella cartella Download, non serve aprirlo. Se GitHub scrive «404», non sei entrato con l'account.
   Il file resta disponibile 14 giorni: se è scaduto, chiedimene uno nuovo.
2. Nel Terminale:

   ```
   bash scripts/demo.sh app
   ```

**Deve succedere:** «Fatto: l'app HCM è aperta nell'emulatore». Il comando mette al telefono finto il PIN `1234`, perché l'app si
apre solo su un telefono con il blocco schermo.

## B. Le prove

Tieni Chrome e il telefono finto uno accanto all'altro. In Chrome entra come `laura.conti`, sede Roma Centro.

### 1. Il giro comincia (UA-06)

1. Nel Terminale scrivi `bash scripts/demo.sh giro`. Risponde con due visite di oggi, l'**ora di partenza** (fra pochi minuti) e
   il nome con cui entrare nell'app: `anna.neri` oppure `elena.azzurri`. **Usa quello.**
2. Nell'app: codice azienda `demo`, quel nome utente, la password. Premi «Accedere».
3. Guarda l'agenda: ci sono le due visite. Apri la prima: prima della partenza dice da che ora potrai registrare.
4. In basso premi «Checklist» e segna «Ce l'ho» sulla borsa. Poi premi «Mappa»: vedi la sede, le due visite e l'ordine.

5. Torna alla visita e premi «Aprire in Google Maps»: si apre la mappa o il browser dell'emulatore. La via è inventata, quindi il
   punto può essere sbagliato. Poi torna all'app HCM.

**Deve succedere:** le visite confermate sono già sul telefono, senza fare niente.

### 2. L'ufficio vede il giro

1. Aspetta l'ora di partenza e ancora un minuto. In Chrome premi «Mappa dei mezzi», poi «Aggiorna la mappa».

**Deve succedere:** il veicolo è fuori, con il nome della persona e la scritta «Posizione simulata (prova)». Nessun GPS: la posizione
è inventata dal programma.

### 3. Una visita completa

1. Nell'app, in «Mappa», scorri fino a «Posizione di prova» e premi «Sono alla visita 1». L'app chiede se siete arrivati: non
   registra niente da sola. Premi «Aprire la visita».
2. Premi «Confermare l'arrivo» e conferma. Poi «Iniziare la visita» e conferma.
3. In Chrome, sotto la mappa, premi «Apri la visita» sulla prima tappa.

**Deve succedere:** l'ufficio vede arrivo e inizio con l'ora vera. L'orario concordato col paziente non è cambiato; se serve, accanto
compare quello previsto adesso.

### 4. Senza rete

1. Nel Terminale scrivi `bash scripts/demo.sh stacca`. Usa questo comando, non la modalità aereo: con l'emulatore non basta.
2. Torna all'agenda dell'app e aspetta che dica che è senza rete (al massimo un minuto).
3. Apri la prima visita, premi «Terminare la visita» e conferma.
4. Dall'agenda premi «Segnalare un imprevisto», scegli «Traffico o strada chiusa», scrivi due parole e invia.
5. In Chrome la visita è ancora in corso: è giusto, l'ufficio non può ancora saperlo.
6. Nel Terminale scrivi `bash scripts/demo.sh riattacca` e aspetta un minuto.

**Deve succedere:** l'app salva tutto e lo dice. Tornata la rete parte da solo, senza premere niente, e una volta sola. In
Chrome la visita è completata, con l'ora vera di quando l'hai chiusa, e in «Avvisi» c'è l'imprevisto.

### 5. Una visita non fatta (UA-07)

1. Nell'app apri la seconda visita, premi «Segnare come non eseguita», scegli «Paziente assente» e conferma.
2. In Chrome apri «Avvisi» e da lì la visita.
3. Premi «Recupera in giornata», poi «Cerca un orario».

**Deve succedere:** l'ufficio sa perché la visita non è stata fatta. Niente si riprogramma da solo: il recupero lo decidi tu.

### 6. L'ufficio corregge e riapre

1. In Chrome, in «Visite», apri la prima visita, quella completata, e premi «Correggi gli orari veri». Sposta la fine di qualche
   minuto, scegli il motivo, «Vedi che cosa cambia», poi conferma.

**Deve succedere:** nella visita restano gli orari di prima e quelli dopo, chi li ha cambiati e perché.

2. Premi «Riapri la visita», scegli il motivo e conferma. Se il sistema dice che la squadra è già andata a un'altra visita, va
   bene: in quel caso si correggono solo gli orari. Se invece si riapre, chiudila di nuovo dall'app prima di andare avanti.

### 7. La visita passa a un'altra persona (UA-08)

1. Nel Terminale scrivi `bash scripts/demo.sh passaggio`: crea una visita fra circa tre ore e dice di chi è. Se non è la persona
   che è nell'app, esci («Profilo», in fondo «Uscire dall'account») ed entra con quel nome.
2. Aspetta un minuto e controlla che la visita sia nell'agenda dell'app. Poi scrivi `bash scripts/demo.sh stacca`.
3. In Chrome, in «Visite», apri quella visita e premi «Modifica la visita». Cambia «Operatore» con l'altra persona (Anna Neri o
   Elena Azzurri), «Calcola l'anteprima», scegli il motivo. Se chiede di approvare un cambio di veicolo, metti la spunta.
   «Conferma la modifica».
4. Leggi il riquadro «Da avvisare». Premi «Ho avvisato…», lascia «Telefono» e conferma.
5. Nel Terminale scrivi `bash scripts/demo.sh riattacca`.

**Deve succedere:** finché non dici di avere avvisato chi è senza rete, la persona nuova **non può** cominciare: così due squadre non
vanno dallo stesso paziente. Tornata la rete, la visita sparisce dal telefono di chi non la fa più.

### 8. Un indirizzo sbagliato

1. Nell'app apri una visita, scorri fino a «L'indirizzo è sbagliato», scrivi una via inventata e il punto `41.9050,12.5000`, invia.
2. In Chrome premi «Indirizzi da controllare», «Controlla e correggi l'indirizzo» e conferma.

**Deve succedere:** l'indirizzo del paziente cambia solo dopo la conferma dell'ufficio.

### 9. Sguardo libero

Nell'app guarda «Profilo» e «Avvisi». Segna parole poco chiare, pulsanti che non trovi, passaggi di troppo: è la parte più utile.

## C. Se qualcosa non va

| Che cosa vedi | Che cosa fare |
|---|---|
| L'app non si collega, o hai spento e riacceso il telefono finto | `bash scripts/demo.sh riattacca` |
| «Nessun orario libero adesso» | Concludi nell'app le visite cominciate, oppure riprova fra un quarto d'ora |
| «Non trovo l'app nella cartella Download» | Riscarica `hcm-android-apk.zip` dal link e ripeti `bash scripts/demo.sh app` |
| Installazione non riuscita | Nel telefono finto tieni premuta l'icona HCM, «Disinstalla», e ripeti |
| L'app chiede il PIN | `1234` |
| Vuoi un altro giro | `bash scripts/demo.sh giro`: può dare l'altra persona |
| Altro | Copia le ultime righe del Terminale nel thread, **senza** la password |

Alla fine: `bash scripts/demo.sh ferma`. I dati restano.

## D. Esiti

| # | Prova | Esito (va bene / non va / non provata) | Note |
|---|---|---|---|
| 1 | Il giro sul telefono | | |
| 2 | La mappa dei mezzi | | |
| 3 | Visita completa | | |
| 4 | Senza rete | | |
| 5 | Visita non fatta | | |
| 6 | Correggere e riaprire | | |
| 7 | Passaggio a un'altra persona | | |
| 8 | Indirizzo sbagliato | | |
| 9 | Sguardo libero | | |

Basta scrivere gli esiti nel thread, anche con parole tue.

Stato: **NOT_RUN** finché il titolare non fa la prova. Una parte dei passi gira anche da sola a ogni modifica: l'ufficio con un
telefono simulato (`frontend/test/reale/operatore.spec.ts`) e l'app vera su un emulatore (`scripts/ci/android_emulatore.sh`). Non
sostituiscono la prova.
