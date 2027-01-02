#!/usr/bin/env bash
# Prova dell'APK su emulatore Android in CI (W-ARC-004, CA-ARC-004-01, ARCH-VAL-024; W-APP-011):
# installa l'APK standalone, apre l'app, fa l'accesso vero contro il server di prova
# (scripts/ci/android_server_prova.sh) e registra l'arrivo con la rete. Poi, senza rete (M08 ondata 2): spunta della
# checklist, inizio visita, riavvio dell'app (restano sessione, agenda e registrazioni, DB cifrato), fine visita.
# Tornata la rete, tutto arriva in sede da solo. M08 ondata 5: profilo, centro avvisi e un imprevisto segnalato senza rete.
# M08 ondata 6: mappa del giorno, arrivo suggerito dalla posizione di prova, indirizzo corretto senza rete.
# M09 ondata 1: un messaggio dell'ufficio da leggere e la risposta scritta senza rete.
# M09 ondata 6: messaggi e annunci segnalati in turno, anche durante la visita; ricerca nell'archivio.
# Residuo n.7 di G-M04: nome mostrato e logo dell'azienda nell'intestazione. W-REQ-005 (D18): checklist di oggi
# con la voce della sede, spunta «Manca» e conferma della segnalazione in sede.
# Uso: HCM_PROVA_AZIENDA=.. HCM_PROVA_UTENTE=.. HCM_PROVA_PASSWORD=.. scripts/ci/android_emulatore.sh <apk>
set -euo pipefail
APK="$1"
API=34
IMMAGINE="system-images;android-${API};default;x86_64"
PACCHETTO="it.hcm.mobile"
QUI="$(cd "$(dirname "$0")" && pwd)"
export ANDROID_SDK_ROOT="$ANDROID_HOME" ANDROID_AVD_HOME="$HOME/.android/avd"

# Spazio disco: dopo la build Gradle il runner è quasi pieno. Si liberano le cache della build
# (l'APK resta in app/build/outputs) e strumenti preinstallati che questo job non usa.
df -h / | tail -1
rm -rf "$HOME/.gradle/caches" mobile/android/app/build/intermediates mobile/android/app/.cxx \
  mobile/android/build mobile/node_modules/.cache 2>/dev/null || true
sudo rm -rf /usr/share/dotnet /opt/ghc /usr/local/.ghcup /usr/local/share/boost /opt/hostedtoolcache/CodeQL \
  /usr/local/lib/node_modules /usr/share/swift 2>/dev/null || true
df -h / | tail -1

# KVM per l'emulatore accelerato sul runner Linux.
echo 'KERNEL=="kvm", GROUP="kvm", MODE="0666", OPTIONS+="static_node=kvm"' | sudo tee /etc/udev/rules.d/99-kvm4all.rules >/dev/null
sudo udevadm control --reload-rules && sudo udevadm trigger --name-match=kvm

SDKM="$ANDROID_HOME/cmdline-tools/latest/bin/sdkmanager"
AVDM="$ANDROID_HOME/cmdline-tools/latest/bin/avdmanager"
yes | "$SDKM" --licenses >/dev/null || true
"$SDKM" --install "emulator" "platform-tools" "$IMMAGINE" >/dev/null
mkdir -p "$ANDROID_AVD_HOME"
echo no | "$AVDM" create avd -n hcm -k "$IMMAGINE" -d pixel_6 -p "$ANDROID_AVD_HOME/hcm.avd" --force
# Gli avdmanager meno recenti possono scrivere l'indice hcm.ini altrove: lo si scrive dove l'emulatore cerca.
if [ ! -f "$ANDROID_AVD_HOME/hcm.ini" ]; then
  timeout 60 find "$HOME" "$ANDROID_HOME" -name hcm.ini 2>/dev/null | head -5 || true
  printf 'avd.ini.encoding=UTF-8\npath=%s\npath.rel=avd/hcm.avd\ntarget=android-%s\n' \
    "$ANDROID_AVD_HOME/hcm.avd" "$API" > "$ANDROID_AVD_HOME/hcm.ini"
fi
ls -la "$ANDROID_AVD_HOME" "$ANDROID_AVD_HOME/hcm.avd" | head -20
"$ANDROID_HOME/emulator/emulator" -list-avds
ADB="$ANDROID_HOME/platform-tools/adb"

"$ANDROID_HOME/emulator/emulator" -avd hcm -no-window -no-audio -no-boot-anim -no-snapshot -gpu swiftshader_indirect \
  -camera-back none -camera-front none >/tmp/emulatore.log 2>&1 &
"$ANDROID_HOME/emulator/emulator" -accel-check || true
if ! timeout 300 "$ADB" wait-for-device; then
  echo "emulatore non raggiungibile in 5 minuti"; tail -80 /tmp/emulatore.log; exit 1
fi
for _ in $(seq 1 120); do
  [ "$("$ADB" shell getprop sys.boot_completed 2>/dev/null | tr -d '\r')" = "1" ] && break
  sleep 2
done
[ "$("$ADB" shell getprop sys.boot_completed | tr -d '\r')" = "1" ] || { tail -50 /tmp/emulatore.log; echo "emulatore non avviato"; exit 1; }
"$ADB" shell settings put global window_animation_scale 0
"$ADB" shell settings put global transition_animation_scale 0
"$ADB" shell settings put global animator_duration_scale 0

"$ADB" install -r "$APK"
# Server di prova (scripts/ci/android_server_prova.sh) raggiunto dall'emulatore come localhost:18000.
: "${HCM_PROVA_AZIENDA:?}" "${HCM_PROVA_UTENTE:?}" "${HCM_PROVA_PASSWORD:?}"
"$ADB" reverse tcp:18000 tcp:18000
"$ADB" logcat -c
ui() { python3 "$QUI/android_ui.py" "$ADB" "$@"; }
# PIN del solo emulatore di prova (nessun dato reale): serve al controllo del blocco schermo.
PIN_EMULATORE="$(( RANDOM % 9000 + 1000 ))"

apertura_arrivata() {
  local db righe
  db="$(docker ps -q -f label=com.docker.compose.service=db | head -1)"
  for _ in $(seq 1 45); do
    righe="$(docker exec "$db" psql -tA -U postgres -d hcm \
      -c "SELECT count(*), bool_and(first_opened_at < received_at - interval '5 seconds') FROM announcement_view")"
    [ "$righe" = "1|t" ] && return 0
    sleep 2
  done
  echo "aperture nel database: $righe"; return 1
}

avvia() {
  "$ADB" shell am force-stop "$PACCHETTO"
  "$ADB" shell monkey -p "$PACCHETTO" -c android.intent.category.LAUNCHER 1 >/dev/null
}

# Un passo della visita: pulsante, conferma, messaggio atteso.
registra() {
  ui attendi "$1" 30 || return 1
  ui tocca "$1" || return 1
  ui attendi "Si registra l'ora di adesso" 10 || return 1
  ui tocca_esatto "Confermare" || return 1
  ui attendi "$2" 30 || return 1
}

# Il Profilo comincia con la persona e i turni: telefono, registrazioni e uscita stanno in fondo.
in_fondo() {
  for _ in 1 2 3; do "$ADB" shell input swipe 540 1700 540 500 300 || return 1; done
  sleep 1
}

prova() {
  avvia || return 1
  # W-APP-011: l'app parte dalla schermata di accesso; accesso vero contro il server di prova della CI.
  ui attendi "Codice azienda" 60 || return 1
  ui scrivi "Codice azienda" "$HCM_PROVA_AZIENDA" || return 1
  ui scrivi "Nome utente" "$HCM_PROVA_UTENTE" || return 1
  ui scrivi "Password" "$HCM_PROVA_PASSWORD" || return 1
  # Chiude la tastiera solo se è aperta (il tasto Indietro senza tastiera chiuderebbe l'app).
  if "$ADB" shell dumpsys input_method | grep -q 'mInputShown=true'; then "$ADB" shell input keyevent 4; sleep 1; fi
  ui tocca "Accedere" || return 1
  # W-SEC-007 (DEC-45): l'emulatore nasce senza blocco schermo, quindi l'app deve fermarsi prima dei dati.
  # Poi si imposta un PIN di prova (solo emulatore) e l'app deve proseguire.
  ui attendi "Serve il blocco schermo" 60 || return 1
  "$ADB" shell locksettings set-pin "$PIN_EMULATORE" >/dev/null || return 1
  ui tocca "Ho impostato il blocco schermo" || return 1
  ui attendi "Prossima visita" 60 || return 1
  ui attendi "Cooperativa di prova CI" 10 || return 1
  ui attendi_id "logo-azienda" 30 || return 1
  # M08 ondata 6: la mappa del giorno; con la posizione di prova l'app chiede se si è arrivati, ma non registra niente da sola.
  ui tocca_esatto "Mappa" || return 1
  ui attendi "S: la sede" 30 || return 1
  ui scorri "Sono alla visita 1" || return 1
  ui tocca "Sono alla visita 1" || return 1
  ui attendi "Siete arrivati da Sintetico Paziente" 30 || return 1
  ui tocca_esatto "Aprire la visita" || return 1
  # Con la rete: l'arrivo arriva subito alla sede.
  ui attendi "Stato: Da fare" 30 || return 1
  ui attendi "Sembra che siate arrivati" 10 || return 1
  registra "Confermare l'arrivo" "Fatto: arrivo registrato" || return 1
  # W-CHT-013, W-CHT-015: in turno, e anche durante una visita, l'app dice che c'è da leggere. Da lì si torna alla visita.
  ui attendi "1 messaggio e 1 annuncio da leggere" 30 || return 1
  ui tocca "1 messaggio e 1 annuncio da leggere" || return 1
  ui attendi "Messaggi con la sede Sede sintetica" 30 || return 1
  "$ADB" shell input keyevent 4
  ui attendi "Fatto: arrivo registrato" 30 || return 1
  "$ADB" shell input keyevent 4  # Indietro: torna alla mappa
  ui attendi "Posizione di prova" 30 || return 1
  ui tocca_esatto "Agenda" || return 1
  ui attendi "Cerca e filtra" 30 || return 1  # solo nell'agenda: la scheda si è chiusa
  ui tocca_esatto "Profilo" || return 1
  # M08 ondata 5: il profilo dice chi è l'operatore e in quale sede lavora; il centro avvisi si apre dall'intestazione.
  ui attendi "Operatore Sintetico" 30 || return 1
  ui attendi "Sede di adesso: Sede sintetica" 10 || return 1
  ui tocca "Avvisi" || return 1
  ui attendi "Istruzioni della sede cambiate" 30 || return 1
  ui tocca "Istruzioni della sede cambiate" || return 1  # dall'avviso si apre la visita
  ui attendi "Suonare due volte al cancello" 30 || return 1
  "$ADB" shell input keyevent 4
  ui attendi "Istruzioni della sede cambiate" 30 || return 1
  "$ADB" shell input keyevent 4
  ui attendi "Sede di adesso" 30 || return 1
  in_fondo || return 1
  ui attendi "Database locale cifrato (SQLCipher" 30 || return 1
  ui attendi "Registrazioni in attesa di invio: 0" 30 || return 1
  ui tocca_esatto "Checklist" || return 1
  ui attendi "Checklist di oggi · Sede sintetica" 30 || return 1
  ui attendi "Da controllare: 1" 10 || return 1

  # M09 ondata 1: accanto alla Chat il numero di messaggi e annunci da leggere; aperta la conversazione il numero cala.
  ui tocca_esatto "Chat (2)" || return 1
  ui attendi "Messaggi con la sede Sede sintetica" 30 || return 1
  ui tocca_esatto "Ufficio della sede" || return 1
  ui attendi "Buongiorno dalla sede" 30 || return 1
  ui attendi "Lo legge tutto l'ufficio della sede Sede sintetica" 10 || return 1
  "$ADB" shell input keyevent 4
  ui attendi "Messaggi con la sede Sede sintetica" 30 || return 1
  ui tocca_esatto "Chat (1)" || return 1  # il messaggio è letto, resta l'annuncio
  ui tocca_esatto "Checklist" || return 1
  ui attendi "Checklist di oggi · Sede sintetica" 30 || return 1

  # M08 ondata 2: il server non si raggiunge più. Spunta e inizio visita si salvano sul telefono.
  "$ADB" reverse --remove tcp:18000 || return 1
  # Il server tiene aperte 75 s le connessioni ferme (DEC-217): togliere l'inoltro non basta, si chiudono anche quelle.
  sudo ss -K dport = :18000 >/dev/null || return 1
  [ -z "$(ss -Htn state established dport = :18000)" ] || { echo "ERRORE: connessioni col server ancora aperte"; return 1; }
  # Una connessione già aperta sopravvive qualche secondo: si continua solo quando è l'app a dire che la rete non c'è.
  ui attendi "Senza rete: dati delle" 75 || return 1
  ui tocca "Manca" || return 1
  ui attendi "Salvato sul telefono: manca Borsa di prova" 30 || return 1
  ui tocca_esatto "Agenda" || return 1
  ui tocca "Sintetico Paziente" || return 1
  registra "Iniziare la visita" "Fatto: visita iniziata. È salvata sul telefono" || return 1

  "$ADB" shell input keyevent 4
  ui attendi "Cerca e filtra" 30 || return 1

  # W-APP-007: un imprevisto senza rete si salva sul telefono come il resto.
  ui tocca "Segnalare un imprevisto" || return 1
  ui tocca "Traffico o strada chiusa" || return 1
  in_fondo || return 1
  ui tocca "Inviare la segnalazione" || return 1
  ui attendi "Fatto: imprevisto segnalato. È salvata sul telefono" 30 || return 1

  # W-OPS-012: l'indirizzo sbagliato si segnala senza rete, con il punto giusto. L'anagrafica non cambia da qui.
  ui tocca "Tornare indietro" || return 1
  ui attendi "Cerca e filtra" 30 || return 1
  ui tocca "Sintetico Paziente" || return 1
  ui scorri "L'indirizzo è sbagliato" || return 1
  ui tocca "L'indirizzo è sbagliato" || return 1
  ui attendi "Qual è l'indirizzo giusto" 30 || return 1
  ui scorri "Due numeri separati da una virgola" || return 1
  ui scrivi "Punto sulla mappa (facoltativo)" "43.781,11.262" || return 1
  if "$ADB" shell dumpsys input_method | grep -q 'mInputShown=true'; then "$ADB" shell input keyevent 4; sleep 1; fi
  ui scorri "Inviare la correzione" || return 1
  ui tocca "Inviare la correzione" || return 1
  ui attendi "Fatto: correzione salvata. È salvata sul telefono" 30 || return 1

  # W-CHT-019: un messaggio scritto senza rete resta sul telefono, in attesa.
  ui tocca "Tornare alla visita" || return 1
  sleep 2  # la visita deve essere tornata davanti: solo allora «indietro» porta all'agenda
  "$ADB" shell input keyevent 4
  ui attendi "Cerca e filtra" 30 || return 1
  ui tocca_esatto "Chat (1)" || return 1
  # W-CHT-012: l'annuncio mai aperto si legge intero anche senza rete, e aprirlo toglie il numero.
  ui tocca "Annunci della sede" || return 1
  ui attendi "Riunione di prova" 30 || return 1
  "$ADB" shell input keyevent 4
  ui attendi "Messaggi con la sede Sede sintetica" 30 || return 1
  ui tocca_esatto "Chat (1)" || return 1  # vedere l'elenco non è aprirlo
  ui tocca "Annunci della sede" || return 1
  ui tocca "Riunione di prova" || return 1
  ui attendi "Agli annunci non si risponde" 30 || return 1
  ui attendi "Portare il calendario dei turni" 10 || return 1
  "$ADB" shell input keyevent 4
  ui attendi "Vedere l'archivio" 30 || return 1
  "$ADB" shell input keyevent 4
  ui attendi "Messaggi con la sede Sede sintetica" 30 || return 1
  ui tocca_esatto "Chat" || return 1  # senza numero: aperto
  ui tocca_esatto "Ufficio della sede" || return 1
  ui attendi "Buongiorno dalla sede" 30 || return 1
  ui scrivi "Messaggio per Ufficio della sede" "Strada_chiusa" || return 1
  ui tocca "Segnare come urgente" || return 1  # W-CHT-004
  ui tocca_esatto "Inviare come urgente" || return 1  # con la tastiera aperta: il pulsante deve restare in vista
  ui attendi "In attesa: parte da solo appena c'è rete" 30 || return 1
  ui attendi "Segnare come urgente" 10 || return 1  # il messaggio dopo torna normale
  ui attendi "l'ufficio non l'ha ancora ricevuto" 10 || return 1  # senza rete un urgente non sembra arrivato

  # Riavvio dell'app senza rete: la sessione resta senza password, agenda e registrazioni sono nel DB cifrato.
  avvia || return 1
  ui attendi "Cerca e filtra" 60 || return 1
  ui attendi "5 registrazioni in attesa di invio" 30 || return 1
  ui tocca "Sintetico Paziente" || return 1
  ui attendi "Suonare due volte al cancello" 30 || return 1  # W-HUB-020: le istruzioni si leggono anche senza rete
  ui scorri "Avete segnalato un altro indirizzo" || return 1
  registra "Terminare la visita" "Fatto: visita completata. È salvata sul telefono" || return 1
  "$ADB" shell input keyevent 4
  ui attendi "Cerca e filtra" 30 || return 1
  ui tocca_esatto "Profilo" || return 1
  ui attendi "Sede di adesso: Sede sintetica" 10 || return 1  # W-APP-006: il profilo si legge anche senza rete
  in_fondo || return 1
  ui attendi "Registrazioni in attesa di invio: 6" 10 || return 1

  # Torna la rete: parte tutto da solo. «Segnalate in sede» compare solo se la sede ha ricevuto.
  "$ADB" reverse tcp:18000 tcp:18000 || return 1
  ui attendi "Registrazioni in attesa di invio: 0" 90 || return 1
  ui tocca "Vedere le registrazioni" || return 1
  ui attendi "La sede ha ricevuto tutto" 10 || return 1
  "$ADB" shell input keyevent 4
  ui tocca_esatto "Checklist" || return 1
  ui attendi "mancanti: 1 (segnalate in sede)" 30 || return 1
  ui tocca_esatto "Agenda" || return 1
  ui attendi "Completata" 30 || return 1
  # W-CHT-011: la sede sa che l'annuncio è stato aperto, una volta, con l'ora di quando mancava la rete.
  apertura_arrivata || { echo "ERRORE: l'apertura dell'annuncio non è arrivata alla sede"; return 1; }
  # Il messaggio è arrivato una volta, con l'ora in cui era stato scritto.
  ui tocca_esatto "Chat" || return 1
  ui tocca_esatto "Ufficio della sede" || return 1
  ui attendi "Strada_chiusa" 30 || return 1
  ui attendi "nessuno se ne occupa ancora" 30 || return 1  # è arrivato urgente e aspetta l'ufficio
  ui attendi "nviato" 30 || return 1  # «Inviato», oppure «inviato quando è tornata la rete» se sono passati due minuti
  "$ADB" shell input keyevent 4
  ui attendi "Messaggi con la sede Sede sintetica" 30 || return 1
  # W-CHT-020: la ricerca, dalla schermata vera. Un risultato porta all'annuncio; «indietro» riporta ai risultati.
  ui tocca "Cercare nei messaggi" || return 1
  ui attendi "Basta l'inizio di una parola" 30 || return 1
  ui scrivi "Parole da cercare" "calend" || return 1
  ui tocca_esatto "Cercare" || return 1
  ui attendi "1 risultato per «calend»" 30 || return 1
  ui attendi "Portare il calendario dei turni" 10 || return 1
  ui tocca "Leggere l'annuncio" || return 1
  ui attendi "Agli annunci non si risponde" 30 || return 1
  "$ADB" shell input keyevent 4
  ui attendi "1 risultato per «calend»" 30 || return 1
  "$ADB" shell input keyevent 4
  ui attendi "Messaggi con la sede Sede sintetica" 30 || return 1
  # Niente resta da inviare: si può uscire, e si torna all'accesso.
  ui tocca_esatto "Profilo" || return 1
  in_fondo || return 1
  ui tocca "Uscire dall'account" || return 1
  ui attendi "Codice azienda" 60 || return 1
}
esito=0
prova || esito=1

if [ "$esito" -ne 0 ]; then
  echo "--- logcat (errori) ---"
  "$ADB" logcat -d '*:E' | tail -80
fi
# Il file del DB non deve essere leggibile come SQLite in chiaro. Su un APK release (non debuggable)
# run-as non è permesso: allora il controllo resta quello dell'app (SQLCipher attivo, altrimenti si ferma).
if intestazione="$("$ADB" shell run-as "$PACCHETTO" sh -c 'head -c 15 files/SQLite/hcm.db' 2>/dev/null)"; then
  if [ "$(printf %s "$intestazione" | tr -d '\0')" = "SQLite format 3" ]; then
    echo "DB in chiaro sul dispositivo"; esito=1
  else
    echo "OK: file del DB non in chiaro"
  fi
else
  echo "NOTA: file del DB non leggibile da adb (APK release): cifratura verificata dall'app (SQLCipher attivo)"
fi
"$ADB" emu kill >/dev/null 2>&1 || true
exit "$esito"
