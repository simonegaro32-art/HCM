# Installare l'app HCM di prova su un telefono Android

Guida per il titolare (W-ARC-004, CA-ARC-004-01). Serve un telefono Android 7 o successivo con processore a 64 bit (praticamente tutti i telefoni degli ultimi anni). Ci vogliono circa 10 minuti.

Questa è una versione di prova: è firmata con una chiave di test, non contiene dati reali e non si collega ancora al server.

## 1. Scaricare il file

Il file si chiama `app-release.apk` (circa 30 MB) e si scarica da GitHub. Conviene farlo dal computer e poi passarlo al telefono, oppure direttamente dal telefono:

1. Accedi a github.com con il tuo account.
2. Apri questa pagina: [esecuzione della CI che ha costruito l'app](https://github.com/simonegaro32-art/hcm/actions/runs/46997930960). In alternativa: repository `hcm` → scheda *Actions* → l'ultima esecuzione verde di *ci*.
3. In fondo alla pagina, sotto *Artifacts*, tocca `hcm-android-apk`. Scarichi uno zip (14 MB) con dentro `app-release.apk`. GitHub lo tiene per 14 giorni; ogni nuova modifica all'app ne costruisce uno nuovo.
4. Apri lo zip ed estrai `app-release.apk`. Se l'hai scaricato sul computer, mandalo al telefono (cavo USB, Google Drive o email a te stesso).

Controllo facoltativo: l'impronta SHA-256 dell'APK di quella esecuzione è `675af7af67fee619bafeae685f25a694070556f85dce9e8fef3804e4665753e7` (registro della CI, passo "Build APK standalone").

## 2. Permettere l'installazione

Android blocca le app che non vengono da Google Play. Per questa app:

1. Tocca il file `app-release.apk` (dall'app *File* o dalle notifiche dei download).
2. Se compare "Per motivi di sicurezza, il telefono non può installare app sconosciute da questa fonte", tocca **Impostazioni** e attiva **Consenti da questa fonte** solo per l'app che stai usando (per esempio *File* o *Chrome*). Torna indietro.
3. Tocca **Installa**.
4. Se Google Play Protect avvisa che l'app è sconosciuta, tocca **Altri dettagli** → **Installa comunque**. È normale: l'app non è su Google Play (DEC-19).

Dopo l'installazione puoi disattivare di nuovo **Consenti da questa fonte**.

## 3. Cosa provare (5 minuti)

| # | Azione | Cosa deve succedere |
|---|---|---|
| 1 | Apri l'app **HCM** | Si apre senza Expo Go. In alto c'è scritto "Database locale cifrato (SQLCipher …)" |
| 2 | Tocca **Registra evento di prova** 3 volte | "Operazioni in attesa di invio: 3" |
| 3 | Tocca **Sincronizza** | "Server non raggiungibile: le operazioni restano in coda." (il server di sincronizzazione arriva più avanti) |
| 4 | Tocca **Vedi la coda**, poi torna indietro | Elenco di 3 operazioni "in_attesa", con i tentativi; il tasto indietro funziona |
| 5 | Chiudi l'app del tutto (dalle app recenti, scorri via) e riaprila | Ancora "Operazioni in attesa di invio: 3": la coda è salvata nel database cifrato |
| 6 | Metti il telefono in modalità aereo e riapri l'app | "Rete: assente o sconosciuta", le operazioni sono ancora lì |

Se uno di questi punti non va come scritto, scrivi nel thread il numero del punto e cosa vedi (una foto dello schermo aiuta).

## 4. Togliere l'app

Tieni premuta l'icona **HCM** → **Disinstalla**. Si cancellano anche i dati di prova e la chiave del database.
