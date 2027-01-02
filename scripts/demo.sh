#!/usr/bin/env bash
# Demo locale dell'hub e dell'app con dati INVENTATI (prova guidata L13, D33). Serve Docker Desktop; per l'app anche Android Studio.
#   bash scripts/demo.sh             avvia la demo (la prima volta costruisce tutto e crea i dati)
#   bash scripts/demo.sh credenziali rilegge nomi utente e password
#   bash scripts/demo.sh codice      codice a 6 cifre del gestore piattaforma, valido circa 30 secondi
#   bash scripts/demo.sh app         installa l'app nell'emulatore Android acceso e la collega alla demo
#   bash scripts/demo.sh giro        crea due visite di oggi che partono fra pochi minuti, per l'app
#   bash scripts/demo.sh passaggio   crea una visita fra circa tre ore, da passare a un'altra persona
#   bash scripts/demo.sh stacca      l'app resta senza rete
#   bash scripts/demo.sh riattacca   l'app ritrova la rete
#   bash scripts/demo.sh ferma       spegne la demo e conserva i dati
#   bash scripts/demo.sh azzera      cancella la demo e i suoi dati (chiede conferma)
# Le password nascono qui, sul tuo computer, in infrastructure/demo/.stato/ (escluso da Git). Nulla esce dal computer: la
# demo ascolta solo su 127.0.0.1. Funziona anche con la bash 3.2 del Mac.
set -euo pipefail
cd "$(dirname "$0")/.."
STATO=infrastructure/demo/.stato
ENV_FILE="$STATO/demo.env"
PORTA="${HCM_HUB_PORT:-}"
# la porta scelta alla creazione resta quella: sta nel file della demo
if [ -f "$ENV_FILE" ]; then PORTA="$(grep '^HCM_HUB_PORT=' "$ENV_FILE" | cut -d= -f2- || true)"; fi
PORTA="${PORTA:-8090}"
export HCM_HUB_PORT="$PORTA"
umask 077

rnd() { head -c "${1:-24}" /dev/urandom | od -An -tx1 | tr -d ' \n'; }
dc() { docker compose -p hcm-demo --profile programmatore -f infrastructure/compose/compose.yaml -f infrastructure/demo/compose.demo.yaml --env-file "$ENV_FILE" "$@"; }
dal_file() { grep "^$1=" "$2" | cut -d= -f2-; }

serve_docker() {
  command -v docker >/dev/null 2>&1 || { echo "Manca Docker Desktop. Installalo da https://www.docker.com/products/docker-desktop/ e riprova."; exit 1; }
  docker info >/dev/null 2>&1 || { echo "Docker Desktop non è avviato. Aprilo, aspetta che dica «Engine running» e riprova."; exit 1; }
}
serve_pronta() { [ -f "$STATO/pronta" ] || { echo "La demo non è ancora pronta. Avviala con: bash scripts/demo.sh"; exit 1; }; }
serve_stato() { [ -f "$ENV_FILE" ] || { echo "La demo non è ancora stata creata. Avviala con: bash scripts/demo.sh"; exit 1; }; }

credenziali() {
  serve_stato
  serve_pronta
  local pw; pw="$(dal_file HCM_DEMO_PASSWORD "$STATO/accessi")"
  cat <<TESTO

Indirizzo (con Google Chrome, non con Safari):  http://localhost:${PORTA}

  Codice azienda   demo
  Password         ${pw}   (uguale per tutti, solo per questa demo)

  Nome utente      Chi è
  direzione        Direzione
  laura.conti      Amministrativo
  marco.riva       Amministrativo

Nell'app Android (bash scripts/demo.sh app), stessa azienda e stessa password:
  anna.neri        Operatore
  elena.azzurri    Operatore

Gestore piattaforma:  http://localhost:${PORTA}/#/piattaforma
  Nome utente      gestore
  Password         ${pw}
  Codice           bash scripts/demo.sh codice

TESTO
}

codice() {
  serve_stato
  dal_file HCM_DEMO_TOTP "$STATO/accessi" | dc exec -T api python -c '
import base64, sys
from datetime import UTC, datetime
from hcm_backend import totp
s = sys.stdin.read().strip()
print(totp.codice(base64.b32decode(s + "=" * (-len(s) % 8)), datetime.now(UTC)))'
}

# Foto e file dei messaggi (M09): archivio e antivirus, tutto sul computer. Se non partono il resto della demo funziona lo stesso.
accendi_file() {
  if dc up -d storage && dc exec -T api python -c '
import time
from hcm_backend.allegati import ArchivioS3
from hcm_backend.config import Settings
s = Settings.from_env()
for i in range(30):
    try:
        ArchivioS3(s.s3_url, s.s3_access_key, s.s3_secret_key).assicura_bucket()
        break
    except Exception:
        if i == 29:
            raise
        time.sleep(2)' >/dev/null; then
    if dc up -d antivirus; then
      echo "        L'antivirus è pronto fra un minuto circa: fino ad allora gli allegati restano «in controllo»."
    else
      echo "        Attenzione: l'antivirus non è partito. Gli allegati restano «in controllo» e non si mandano. Mandami: docker logs hcm-demo-antivirus-1"
    fi
  else
    echo "        Attenzione: l'archivio dei file non è partito. Messaggi e annunci funzionano, gli allegati no. Mandami: docker logs hcm-demo-storage-1"
  fi
}

# Il lettore dei file per la ricerca (W-CHT-020): se non si prepara o non legge, il resto della demo funziona lo stesso.
accendi_lettore() {
  local giro
  if { [ -n "${HCM_DEMO_SENZA_COSTRUIRE:-}" ] || dc build -q lettore; } && dc up -d --no-build lettore \
    && giro="$(dc run --rm -T lettore python -m hcm_backend.worker --once testi 2>/dev/null)" && printf '%s\n' "$giro" | grep -q '^testi: aziende .*, errori 0$'; then
    return 0
  fi
  echo "        Attenzione: la ricerca non guarda dentro i file. Messaggi, annunci e allegati funzionano. Mandami: docker logs hcm-demo-lettore-1"
}

avvia() {
  serve_docker
  mkdir -p "$STATO"
  if [ ! -f "$ENV_FILE" ]; then
    if docker volume inspect hcm-demo_pgdata >/dev/null 2>&1; then
      echo "Ci sono dati di una demo precedente, ma non le loro password. Per ricominciare: bash scripts/demo.sh azzera"; exit 1
    fi
    {
      printf 'HCM_MEZZI_SIMULATI=1\n'   # posizioni inventate dei mezzi (DEC-165)
      printf 'HCM_ENVIRONMENT=demo\nHCM_IMAGE_TAG=demo\nHCM_API_PORT=18090\nHCM_HUB_PORT=%s\n' "$PORTA"
      for v in HCM_DB_PASSWORD HCM_DB_ADMIN_PASSWORD HCM_DB_MIGRATOR_PASSWORD HCM_DB_BACKUP_PASSWORD HCM_DB_MAINT_PASSWORD HCM_DB_PLATFORM_PASSWORD HCM_BROKER_PASSWORD \
               HCM_S3_ACCESS_KEY HCM_S3_SECRET_KEY HCM_FIRMA_ALLEGATI HCM_TICKET_CHIAVE HCM_TOTP_CHIAVE; do
        printf '%s=%s\n' "$v" "$(rnd)"
      done
    } > "$ENV_FILE"
    printf 'HCM_DEMO_PASSWORD=Prova-%s-%s\n' "$(rnd 3)" "$(rnd 3)" > "$STATO/accessi"
  fi
  echo "1 di 4. Preparo i programmi (la prima volta servono alcuni minuti)…"
  [ -n "${HCM_DEMO_SENZA_COSTRUIRE:-}" ] || dc build -q api hub   # la CI usa le immagini gia costruite
  echo "2 di 4. Accendo il database…"
  dc up -d --wait db broker
  dc run --rm migrazioni >/dev/null
  echo "3 di 4. Accendo il server e l'hub…"
  dc up -d --wait api
  accendi_file
  # i lavori in sottofondo: orari ricalcolati, avvisi, mappa dei mezzi (M08)
  if grep -q '^HCM_DB_MAINT_PASSWORD=' "$ENV_FILE"; then
    dc up -d hub worker worker-urgente worker-statistiche programmatore
    accendi_lettore
  else
    dc up -d hub worker worker-urgente worker-statistiche
    echo "Questa demo è di prima di M08: la mappa dei mezzi resta vuota e la ricerca non guarda dentro i file. Per averle: bash scripts/demo.sh azzera, poi di nuovo avvia."
  fi
  if [ ! -f "$STATO/pronta" ]; then
    echo "4 di 4. Creo l'azienda inventata con operatori, turni, veicoli, pazienti e visite…"
    HCM_DEMO_PASSWORD="$(dal_file HCM_DEMO_PASSWORD "$STATO/accessi")"
    HCM_TOTP_CHIAVE="$(dal_file HCM_TOTP_CHIAVE "$ENV_FILE")"
    export HCM_DEMO_PASSWORD HCM_TOTP_CHIAVE
    if ! grep -q '^HCM_DEMO_TOTP=' "$STATO/accessi"; then
      uri="$(printf '%s\n' "$HCM_DEMO_PASSWORD" | dc run --rm -T -e HCM_TOTP_CHIAVE migrazioni sh -c \
        'HCM_DATABASE_URL_MIGRATOR="$HCM_DATABASE_URL" python -m hcm_backend.piattaforma crea-gestore --username gestore --nome "Gestore della demo" --senza-conferma-totp' 2>/dev/null)" \
        || { echo "Non sono riuscito a creare il gestore. Prova: bash scripts/demo.sh azzera, poi di nuovo avvia."; exit 1; }
      printf 'HCM_DEMO_TOTP=%s\n' "$(printf '%s' "$uri" | sed -n 's/.*[?&]secret=\([A-Z2-7]*\).*/\1/p')" >> "$STATO/accessi"
    fi
    HCM_DEMO_TOTP="$(dal_file HCM_DEMO_TOTP "$STATO/accessi")"
    export HCM_DEMO_TOTP
    dc exec -T -e HCM_DEMO_PASSWORD -e HCM_DEMO_TOTP api python - < infrastructure/demo/semina.py \
      || { echo "I dati della demo non sono completi. Ricomincia con: bash scripts/demo.sh azzera, poi: bash scripts/demo.sh"; exit 1; }
    touch "$STATO/pronta"
  else
    echo "4 di 4. I dati ci sono già."
  fi
  for _ in $(seq 1 30); do curl -fsS -o /dev/null "http://127.0.0.1:${PORTA}/" 2>/dev/null && break; sleep 1; done
  curl -fsS -o /dev/null "http://127.0.0.1:${PORTA}/" || { echo "L'hub non risponde. Mandami quello che vedi con: docker logs hcm-demo-hub-1"; exit 1; }
  local accesi s; accesi="$(dc ps --status running --services)"
  for s in worker worker-urgente worker-statistiche programmatore; do
    [ "$s" != programmatore ] || grep -q '^HCM_DB_MAINT_PASSWORD=' "$ENV_FILE" || continue
    printf '%s\n' "$accesi" | grep -qx "$s" || { echo "Un lavoro in sottofondo non è partito. Mandami quello che vedi con: docker logs hcm-demo-$s-1"; exit 1; }
  done
  for s in storage antivirus; do   # senza, gli allegati non vanno ma il resto sì
    printf '%s\n' "$accesi" | grep -qx "$s" || echo "Attenzione: gli allegati non funzionano. Mandami quello che vedi con: docker logs hcm-demo-$s-1"
  done
  echo "Pronta."
  credenziali
}

# Con la demo ferma adb riesce lo stesso, ma l'app non si collega: meglio dirlo subito.
serve_accesa() {
  curl -sS -o /dev/null "http://127.0.0.1:$(dal_file HCM_API_PORT "$ENV_FILE")/" 2>/dev/null \
    || { echo "La demo è spenta. Accendila con: bash scripts/demo.sh"; exit 1; }
}

visite_app() {   # $1: giro o passaggio
  serve_docker; serve_pronta; serve_accesa
  HCM_DEMO_PASSWORD="$(dal_file HCM_DEMO_PASSWORD "$STATO/accessi")"
  export HCM_DEMO_PASSWORD
  dc exec -T -e HCM_DEMO_PASSWORD api python - "$1" < infrastructure/demo/semina.py
}

# Solo un emulatore, mai un telefono vero: i comandi vanno sempre al numero di serie «emulator-…».
trova_emulatore() {
  ADB=""
  for c in "$(command -v adb || true)" "${ANDROID_HOME:-}/platform-tools/adb" "$HOME/Library/Android/sdk/platform-tools/adb"; do
    if [ -n "$c" ] && [ -x "$c" ]; then ADB="$c"; break; fi
  done
  [ -n "$ADB" ] || { echo "Non trovo Android Studio. Installalo da https://developer.android.com/studio, aprilo una volta e riprova."; exit 1; }
  EMU="$("$ADB" devices | awk '$1 ~ /^emulator-/ && $2 == "device" {print $1; exit}')"
  [ -n "$EMU" ] || { echo "L'emulatore non è acceso. In Android Studio apri «Device Manager», premi il triangolo ▶ accanto al telefono, aspetta la schermata iniziale e riprova."; exit 1; }
}
collega() { "$ADB" -s "$EMU" reverse tcp:18000 "tcp:$(dal_file HCM_API_PORT "$ENV_FILE")" >/dev/null; }

app() {
  serve_pronta; serve_accesa
  trova_emulatore
  local apk="${1:-}" zip provvisoria="" esito ok
  if [ -z "$apk" ]; then   # il più recente fra quelli scaricati; Safari può avere già aperto lo ZIP
    apk="$(ls -t "$HOME"/Downloads/HCM-prova*.apk "$HOME"/Downloads/app-release*.apk "$HOME"/Downloads/hcm-android-apk*/app-release.apk 2>/dev/null | head -1 || true)"
    if [ -z "$apk" ]; then
      zip="$(ls -t "$HOME"/Downloads/hcm-android-apk*.zip 2>/dev/null | head -1 || true)"
      if [ -n "$zip" ]; then
        provvisoria="$(mktemp -d)"
        unzip -q -o "$zip" app-release.apk -d "$provvisoria" || { echo "Il file $zip non si apre: scaricalo di nuovo."; exit 1; }
        apk="$provvisoria/app-release.apk"
      fi
    fi
  fi
  [ -f "$apk" ] || { echo "Non trovo l'app nella cartella Download. Scaricala dal link del messaggio con la guida (hcm-android-apk.zip) e riprova."; exit 1; }
  echo "Installo $(basename "$apk") nell'emulatore…"
  esito="$("$ADB" -s "$EMU" install -r "$apk" 2>&1)" && ok=1 || ok=0
  [ -z "$provvisoria" ] || rm -rf "$provvisoria"
  if [ "$ok" -eq 0 ]; then
    echo "$esito" | tail -3
    echo "Installazione non riuscita. Se nell'emulatore c'è già una vecchia HCM, tieni premuta la sua icona, «Disinstalla», e riprova."
    exit 1
  fi
  # L'app si apre solo su un telefono con il blocco schermo (DEC-45). Se un PIN c'è già non cambia.
  esito="$("$ADB" -s "$EMU" shell locksettings set-pin 1234 2>&1 || true)"
  case "$esito" in
    *"set to"*) echo "Ho messo all'emulatore il PIN 1234." ;;
    *[Oo]"ld password"*) echo "L'emulatore ha già un blocco schermo: resta quello." ;;
    *) echo "Non so se l'emulatore ha un blocco schermo ($esito). Se l'app lo chiede, metti un PIN nelle Impostazioni dell'emulatore, alla voce Security." ;;
  esac
  collega
  "$ADB" -s "$EMU" shell monkey -p it.hcm.mobile -c android.intent.category.LAUNCHER 1 >/dev/null 2>&1 \
    || { echo "L'app è installata ma non si è aperta: aprila tu dall'icona HCM nell'emulatore."; exit 1; }
  echo "Fatto: l'app HCM è aperta nell'emulatore. Se spegni e riaccendi l'emulatore, ripeti: bash scripts/demo.sh riattacca"
}

stacca() {
  serve_stato; trova_emulatore
  "$ADB" -s "$EMU" reverse --remove tcp:18000 >/dev/null 2>&1 || true   # già tolta: va bene
  local regole; regole="$("$ADB" -s "$EMU" reverse --list)" || { echo "L'emulatore non risponde. Aspetta qualche secondo e riprova."; exit 1; }
  case "$regole" in *tcp:18000*) echo "Non sono riuscito a togliere la rete all'app. Riprova."; exit 1 ;; esac
  echo "L'app è senza rete. Entro un minuto lo scrive in alto. Per ridarla: bash scripts/demo.sh riattacca"
}

riattacca() {
  serve_stato; serve_accesa; trova_emulatore; collega
  echo "L'app ha di nuovo la rete. Entro un minuto manda in sede quello che aveva salvato."
}

azzera() {
  serve_docker
  if [ "${1:-}" != "--si" ]; then
    printf 'Cancello la demo e tutti i suoi dati inventati. Scrivi SI per confermare: '
    read -r risposta
    [ "$risposta" = "SI" ] || { echo "Non ho cancellato nulla."; exit 0; }
  fi
  if [ ! -f "$ENV_FILE" ]; then   # senza password il file compose non si legge: valori vuoti bastano per cancellare
    mkdir -p "$STATO"
    for v in HCM_DB_PASSWORD HCM_DB_ADMIN_PASSWORD HCM_DB_MIGRATOR_PASSWORD HCM_DB_BACKUP_PASSWORD HCM_DB_MAINT_PASSWORD HCM_DB_PLATFORM_PASSWORD HCM_BROKER_PASSWORD \
             HCM_S3_ACCESS_KEY HCM_S3_SECRET_KEY HCM_FIRMA_ALLEGATI HCM_TICKET_CHIAVE HCM_TOTP_CHIAVE; do printf '%s=x\n' "$v"; done > "$ENV_FILE"
  fi
  dc down -v --remove-orphans
  rm -f "$ENV_FILE" "$STATO/accessi" "$STATO/pronta"
  echo "Demo cancellata."
}

case "${1:-avvia}" in
  avvia) avvia ;;
  credenziali) credenziali ;;
  codice) serve_docker; codice ;;
  app) app "${2:-}" ;;
  giro | passaggio) visite_app "$1" ;;
  stacca) stacca ;;
  riattacca) riattacca ;;
  ferma) serve_docker; serve_stato; dc stop; echo "Demo spenta: i dati restano. Per riaprirla: bash scripts/demo.sh" ;;
  azzera) azzera "${2:-}" ;;
  *) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
