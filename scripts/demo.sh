#!/usr/bin/env bash
# Demo locale dell'hub con dati INVENTATI (prova guidata L13, D33). Serve solo Docker Desktop.
#   bash scripts/demo.sh             avvia la demo (la prima volta costruisce tutto e crea i dati)
#   bash scripts/demo.sh credenziali rilegge nomi utente e password
#   bash scripts/demo.sh codice      codice a 6 cifre del gestore piattaforma, valido circa 30 secondi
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
dc() { docker compose -p hcm-demo -f infrastructure/compose/compose.yaml -f infrastructure/demo/compose.demo.yaml --env-file "$ENV_FILE" "$@"; }
dal_file() { grep "^$1=" "$2" | cut -d= -f2-; }

serve_docker() {
  command -v docker >/dev/null 2>&1 || { echo "Manca Docker Desktop. Installalo da https://www.docker.com/products/docker-desktop/ e riprova."; exit 1; }
  docker info >/dev/null 2>&1 || { echo "Docker Desktop non è avviato. Aprilo, aspetta che dica «Engine running» e riprova."; exit 1; }
}
serve_stato() { [ -f "$ENV_FILE" ] || { echo "La demo non è ancora stata creata. Avviala con: bash scripts/demo.sh"; exit 1; }; }

credenziali() {
  serve_stato
  [ -f "$STATO/pronta" ] || { echo "La demo non è ancora pronta. Avviala con: bash scripts/demo.sh"; exit 1; }
  local pw; pw="$(dal_file HCM_DEMO_PASSWORD "$STATO/accessi")"
  cat <<TESTO

Indirizzo (con Google Chrome, non con Safari):  http://localhost:${PORTA}

  Codice azienda   demo
  Password         ${pw}   (uguale per tutti, solo per questa demo)

  Nome utente      Chi è
  direzione        Direzione
  laura.conti      Amministrativo
  marco.riva       Amministrativo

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

avvia() {
  serve_docker
  mkdir -p "$STATO"
  if [ ! -f "$ENV_FILE" ]; then
    if docker volume inspect hcm-demo_pgdata >/dev/null 2>&1; then
      echo "Ci sono dati di una demo precedente, ma non le loro password. Per ricominciare: bash scripts/demo.sh azzera"; exit 1
    fi
    {
      printf 'HCM_ENVIRONMENT=demo\nHCM_IMAGE_TAG=demo\nHCM_API_PORT=18090\nHCM_HUB_PORT=%s\n' "$PORTA"
      for v in HCM_DB_PASSWORD HCM_DB_ADMIN_PASSWORD HCM_DB_MIGRATOR_PASSWORD HCM_DB_BACKUP_PASSWORD HCM_DB_PLATFORM_PASSWORD HCM_BROKER_PASSWORD \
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
  dc up -d hub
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
  echo "Pronta."
  credenziali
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
    for v in HCM_DB_PASSWORD HCM_DB_ADMIN_PASSWORD HCM_DB_MIGRATOR_PASSWORD HCM_DB_BACKUP_PASSWORD HCM_DB_PLATFORM_PASSWORD HCM_BROKER_PASSWORD \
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
  ferma) serve_docker; serve_stato; dc stop; echo "Demo spenta: i dati restano. Per riaprirla: bash scripts/demo.sh" ;;
  azzera) azzera "${2:-}" ;;
  *) sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'; exit 2 ;;
esac
