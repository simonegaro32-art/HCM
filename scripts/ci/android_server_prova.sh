#!/usr/bin/env bash
# Server di prova per la prova su emulatore (W-APP-011, scelta del titolare 2026-12-07: l'emulatore fa
# l'accesso vero e riprova coda cifrata e riavvio). Avvia db, broker e API con lo stack compose e crea
# un'azienda, una sede e un operatore SINTETICI con password casuale usa e getta (mai stampata).
# W-REQ-005 e residuo n.7 di G-M04: l'azienda ha nome mostrato e logo PNG sintetici e la sede una checklist con
# un tipo di dotazione («Borsa di prova»), per provare sull'emulatore intestazione e spunta.
# Uso: scripts/ci/android_server_prova.sh <file-credenziali>
# Il file contiene HCM_PROVA_AZIENDA, HCM_PROVA_UTENTE, HCM_PROVA_PASSWORD (permessi 600).
# L'API ascolta su 127.0.0.1:18000; l'emulatore la raggiunge con `adb reverse tcp:18000 tcp:18000`.
set -euo pipefail
cd "$(dirname "$0")/../.."
CRED="${1:?file delle credenziali}"
FILE=infrastructure/compose/compose.yaml
ENV_FILE="${RUNNER_TEMP:-/tmp}/hcm_android_server.env"
rnd() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
umask 077
{
  printf 'HCM_ENVIRONMENT=ci\nHCM_DB_PASSWORD=%s\nHCM_BROKER_PASSWORD=%s\nHCM_API_PORT=18000\n' "$(rnd)" "$(rnd)"
  printf 'HCM_S3_ACCESS_KEY=%s\nHCM_S3_SECRET_KEY=%s\nHCM_FIRMA_ALLEGATI=%s\n' "$(rnd)" "$(rnd)" "$(rnd)"
  printf 'HCM_DB_ADMIN_PASSWORD=%s\nHCM_DB_MIGRATOR_PASSWORD=%s\nHCM_DB_BACKUP_PASSWORD=%s\n' "$(rnd)" "$(rnd)" "$(rnd)"
  printf 'HCM_TICKET_CHIAVE=%s\nHCM_TOTP_CHIAVE=%s\n' "$(rnd)" "$(rnd)"
} > "$ENV_FILE"
dc() { docker compose -f "$FILE" --env-file "$ENV_FILE" "$@"; }

# Spazio disco: dopo la build Gradle il runner è quasi pieno (stessa pulizia della prova su emulatore).
rm -rf "$HOME/.gradle/caches" mobile/android/app/build/intermediates mobile/android/app/.cxx \
  mobile/android/build mobile/node_modules/.cache 2>/dev/null || true
sudo rm -rf /usr/share/dotnet /opt/ghc /usr/local/.ghcup /usr/local/share/boost /opt/hostedtoolcache/CodeQL \
  /usr/local/lib/node_modules /usr/share/swift 2>/dev/null || true
docker build -q -t hcm-backend:ci backend >/dev/null
export HCM_IMAGE_TAG=ci
dc up -d --wait db broker
dc run --rm migrazioni
dc up -d api
for _ in $(seq 1 60); do
  curl -fsS http://127.0.0.1:18000/health/ready >/dev/null 2>&1 && break
  sleep 2
done
curl -fsS http://127.0.0.1:18000/health/ready >/dev/null || { echo "FAIL: API non pronta"; dc logs api | tail -40; exit 1; }

AZIENDA="ciprova"
UTENTE="operatore.prova"
PASSWORD="$(rnd)"
TENANT="$(cat /proc/sys/kernel/random/uuid)"
SEDE="$(cat /proc/sys/kernel/random/uuid)"
ACCOUNT="$(cat /proc/sys/kernel/random/uuid)"
OPERATORE="$(cat /proc/sys/kernel/random/uuid)"
TIPO="$(cat /proc/sys/kernel/random/uuid)"
UFFICIO="$(cat /proc/sys/kernel/random/uuid)"
CONVERSAZIONE="$(cat /proc/sys/kernel/random/uuid)"
# Logo sintetico: PNG 32x32 a tinta unita (nessun marchio reale).
LOGO='iVBORw0KGgoAAAANSUhEUgAAACAAAAAgCAIAAAD8GO2jAAAAKklEQVR42mOQj/GlKWIYtWDUglELRi0YtWDUglELRi0YtWDUglELhooFAHBOIC6/zRDVAAAAAElFTkSuQmCC'
# Hash calcolato dal codice dell'API (stessi parametri Argon2id della produzione); la password passa da stdin.
HASH="$(printf '%s' "$PASSWORD" | dc exec -T api python -c 'import sys; from hcm_backend import password; print(password.calcola_hash(sys.stdin.read()))')"
dc exec -T db psql -v ON_ERROR_STOP=1 -q -U postgres -d hcm <<SQL
BEGIN;
SELECT set_config('hcm.tenant_id', '${TENANT}', true);
INSERT INTO tenant (id, code, name) VALUES ('${TENANT}', '${AZIENDA}', 'Azienda sintetica della CI');
INSERT INTO site (id, tenant_id, code, name, coordinates, coordinates_quality)
  VALUES ('${SEDE}', '${TENANT}', 'S1', 'Sede sintetica', point(11.25, 43.77), 'manuale');
INSERT INTO operator (id, tenant_id, code, first_name, last_name, main_site_id)
  VALUES ('${OPERATORE}', '${TENANT}', 'OPCI', 'Operatore', 'Sintetico', '${SEDE}');
INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code, status, operator_id)
  VALUES ('${ACCOUNT}', '${TENANT}', '${UTENTE}', 'Operatore sintetico', 'operatore', 'attivo', '${OPERATORE}');
INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_by)
  VALUES ('${TENANT}', '${ACCOUNT}', '${SEDE}', '${ACCOUNT}');
INSERT INTO credential (tenant_id, account_id, password_hash, algorithm_params, must_change, changed_at)
  VALUES ('${TENANT}', '${ACCOUNT}', '${HASH}', 'argon2id', false, now());
INSERT INTO tenant_branding (tenant_id, display_name, logo_png, logo_sha256, updated_by)
  VALUES ('${TENANT}', 'Cooperativa di prova CI', decode('${LOGO}', 'base64'), sha256(decode('${LOGO}', 'base64')),
          '${ACCOUNT}');
INSERT INTO equipment_type (id, tenant_id, code, label) VALUES ('${TIPO}', '${TENANT}', 'BORSA', 'Borsa di prova');
INSERT INTO site_checklist_standard (tenant_id, site_id, equipment_type_id, valid_from, created_by)
  VALUES ('${TENANT}', '${SEDE}', '${TIPO}', current_date - 1, '${ACCOUNT}');
-- M09 ondata 1: un messaggio dell'ufficio da leggere. Account senza credenziali: nessuno ci entra.
INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code, status)
  VALUES ('${UFFICIO}', '${TENANT}', 'ufficio.prova', 'Ufficio Sintetico', 'amministrativo', 'attivo');
INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_by)
  VALUES ('${TENANT}', '${UFFICIO}', '${SEDE}', '${UFFICIO}');
INSERT INTO conversation (id, tenant_id, site_id, kind, operator_id)
  VALUES ('${CONVERSAZIONE}', '${TENANT}', '${SEDE}', 'sede', '${OPERATORE}');
INSERT INTO chat_message (tenant_id, site_id, conversation_id, author_account_id, author_side, body, client_message_id,
    written_at, sent_at)
  VALUES ('${TENANT}', '${SEDE}', '${CONVERSAZIONE}', '${UFFICIO}', 'ufficio', 'Buongiorno dalla sede', gen_random_uuid(),
          now(), now());
-- M09 ondata 3: un annuncio della sede, da leggere senza rete.
INSERT INTO announcement (id, tenant_id, site_id, author_account_id, client_announcement_id, title, body, published_at)
  VALUES (gen_random_uuid(), '${TENANT}', '${SEDE}', '${UFFICIO}', gen_random_uuid(), 'Riunione di prova',
          'Portare il calendario dei turni', now());
COMMIT;
SQL
# M08 ondata 1: una visita sintetica di oggi, con il giro già partito, da registrare dall'app.
{
  printf "BEGIN;\nSELECT set_config('hcm.prova_azienda', '%s', true), set_config('hcm.prova_sede', '%s', true),\n" "$TENANT" "$SEDE"
  printf "  set_config('hcm.prova_operatore', '%s', true), set_config('hcm.prova_account', '%s', true);\n" "$OPERATORE" "$ACCOUNT"
  cat scripts/ci/visita_sintetica.sql
  echo 'COMMIT;'
} | dc exec -T db psql -v ON_ERROR_STOP=1 -q -U postgres -d hcm >/dev/null

# Prova dal runner che l'accesso funzioni prima di passare all'emulatore (stesso corpo dell'app, DEC-35).
stato="$(curl -s -o /dev/null -w '%{http_code}' -X POST http://127.0.0.1:18000/api/v1/auth/login \
  -H 'Content-Type: application/json' -H 'X-HCM-Client: android' \
  --data-binary @- <<JSON
{"company_code": "${AZIENDA}", "username": "${UTENTE}", "password": "${PASSWORD}"}
JSON
)"
[ "$stato" = "200" ] || { echo "FAIL: accesso di prova dal runner: HTTP ${stato}"; dc logs api | tail -40; exit 1; }
printf 'HCM_PROVA_AZIENDA=%s\nHCM_PROVA_UTENTE=%s\nHCM_PROVA_PASSWORD=%s\n' "$AZIENDA" "$UTENTE" "$PASSWORD" > "$CRED"
echo "PASS: server di prova pronto su 127.0.0.1:18000 con operatore sintetico"
