#!/usr/bin/env bash
# Prova dell'APK su emulatore Android in CI (W-ARC-004, CA-ARC-004-01, ARCH-VAL-024; W-APP-011):
# installa l'APK standalone, apre l'app, fa l'accesso vero contro il server di prova
# (scripts/ci/android_server_prova.sh), registra un'operazione offline (DB cifrato),
# chiude l'app e la riapre: la sessione resta senza password e l'operazione è ancora in coda.
# Residuo n.7 di G-M04: nome mostrato e logo dell'azienda nell'intestazione. W-REQ-005 (D18): checklist di oggi
# con la voce della sede, spunta «Manca» e conferma della segnalazione in sede. M08 ondata 1: l'app si apre
# sull'agenda; la visita sintetica di oggi si apre e si registrano arrivo, inizio e fine.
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

avvia() {
  "$ADB" shell am force-stop "$PACCHETTO"
  "$ADB" shell monkey -p "$PACCHETTO" -c android.intent.category.LAUNCHER 1 >/dev/null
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
  ui tocca "Sintetico Paziente" || return 1
  ui attendi "Stato: Da fare" 30 || return 1
  for passo in "Confermare l'arrivo|Fatto: arrivo registrato" "Iniziare la visita|Fatto: visita iniziata" \
    "Terminare la visita|Fatto: visita completata"; do
    ui tocca "${passo%%|*}" || return 1
    ui attendi "Si registra l'ora di adesso" 10 || return 1
    ui tocca_esatto "Confermare" || return 1
    ui attendi "${passo#*|}" 30 || return 1
  done
  ui attendi "Stato: Completata" 10 || return 1
  "$ADB" shell input keyevent 4  # Indietro: torna all'agenda, che si rilegge
  ui attendi "Cerca e filtra" 30 || return 1  # solo nell'agenda: la scheda si è chiusa
  ui attendi "Completata" 30 || return 1
  ui tocca_esatto "Profilo" || return 1
  ui attendi "Database locale cifrato (SQLCipher" 30 || return 1
  ui attendi "Operazioni in attesa di invio: 0" 10 || return 1
  ui tocca_esatto "Checklist" || return 1
  ui attendi "Checklist di oggi · Sede sintetica" 30 || return 1
  ui attendi "Borsa di prova" 10 || return 1
  ui attendi "Da controllare: 1" 10 || return 1
  ui tocca "Manca" || return 1
  ui attendi "Segnalato in sede: manca Borsa di prova" 30 || return 1
  ui attendi "mancanti: 1 (segnalate in sede)" 10 || return 1
  ui tocca_esatto "Profilo" || return 1
  ui attendi "Operazioni in attesa di invio: 0" 10 || return 1
  ui tocca "Registra evento di prova" || return 1
  ui attendi "Operazioni in attesa di invio: 1" 10 || return 1
  ui tocca "Sincronizza" || return 1
  ui attendi "le operazioni restano in coda" 10 || return 1
  # Riavvio dell'app: la sessione resta (rinnovo con il refresh, senza password) e la coda è nel DB
  # cifrato e deve sopravvivere.
  avvia || return 1
  ui attendi "Cerca e filtra" 60 || return 1
  ui tocca_esatto "Profilo" || return 1
  ui attendi "Database locale cifrato (SQLCipher" 30 || return 1
  ui attendi "Operazioni in attesa di invio: 1" 10 || return 1
  ui tocca "Vedi la coda" || return 1
  ui attendi "prova · in_attesa · tentativi 1" 10 || return 1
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
