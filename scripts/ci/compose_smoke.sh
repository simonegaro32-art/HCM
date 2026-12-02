#!/usr/bin/env bash
# Prova di W-ARC-013 (CA-ARC-013-01, parte locale/CI; HCM-05 ARCH-VAL-022):
# 1. avvio dello stack e API pronta (DB raggiungibile dal container);
# 2. dato sintetico scritto, container ricreati, dato ancora presente (persistenza fuori dai container);
# 3. worker scalato a 2 istanze, entrambe in esecuzione;
# 4. ambienti separati: un secondo progetto (ci-b) non vede il volume del primo.
# W-ARC-001 (CA-ARC-001-01, INF-006): scalare il worker non riavvia API né pool urgente;
# ogni container ha limiti di CPU, memoria e processi.
# W-ARC-012 (CA-ARC-012-01): coda bloccata e backup fallito generano allarmi in Alertmanager;
# log JSON con correlation ID e senza password.
# W-ARC-010 (CA-ARC-010-01): file pulito pubblicato, file EICAR in quarantena, link scaduto o alterato
# rifiutato, rimozione coordinata di indice e storage (SeaweedFS e ClamAV veri).
# W-SEC-014 (CA-SEC-014-01, parte locale/CI): PostgreSQL solo via TLS verificato, connessioni in chiaro o
# verso un nome sbagliato rifiutate; runtime senza privilegi; rotazione della password senza perdita di dati.
# Uso: HCM_IMAGE_TAG=ci scripts/ci/compose_smoke.sh   (richiede Docker con il plugin compose)
set -euo pipefail
cd "$(dirname "$0")/../.."
FILE=infrastructure/compose/compose.yaml
ENV_FILE="$(mktemp)"
ENV_B="$(mktemp)"
trap 'docker compose -f "$FILE" --env-file "$ENV_FILE" down -v >/dev/null 2>&1 || true;
      docker compose -f "$FILE" --env-file "$ENV_B" down -v >/dev/null 2>&1 || true;
      rm -f "$ENV_FILE" "$ENV_B"' EXIT
# Password casuale e usa e getta: nessun segreto versionato o stampato.
rnd() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
printf 'HCM_ENVIRONMENT=ci\nHCM_DB_PASSWORD=%s\nHCM_BROKER_PASSWORD=%s\nHCM_API_PORT=18000\n' "$(rnd)" "$(rnd)" > "$ENV_FILE"
printf 'HCM_ENVIRONMENT=ci-b\nHCM_DB_PASSWORD=%s\nHCM_BROKER_PASSWORD=%s\nHCM_API_PORT=18001\n' "$(rnd)" "$(rnd)" > "$ENV_B"
for f in "$ENV_FILE" "$ENV_B"; do
  printf 'HCM_S3_ACCESS_KEY=%s\nHCM_S3_SECRET_KEY=%s\nHCM_FIRMA_ALLEGATI=%s\n' "$(rnd)" "$(rnd)" "$(rnd)" >> "$f"
  printf 'HCM_DB_ADMIN_PASSWORD=%s\nHCM_DB_MIGRATOR_PASSWORD=%s\n' "$(rnd)" "$(rnd)" >> "$f"
done
dc() { docker compose -f "$FILE" --env-file "$ENV_FILE" "$@"; }
psql_q() { dc exec -T db psql -U postgres -d hcm -tAc "$1"; }

wait_ready() {
  local port="$1"
  for _ in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:${port}/health/ready" >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  echo "FAIL: /health/ready non pronta sulla porta ${port}"; return 1
}

echo "== 1. avvio"
dc up -d --wait db broker
dc run --rm migrazioni
dc up -d api worker worker-urgente
wait_ready 18000
echo "PASS: API pronta con database"

echo "== 2. persistenza"
psql_q "create table if not exists prova_persistenza (id int primary key, nota text);
        insert into prova_persistenza values (1, 'dato sintetico') on conflict do nothing;"
dc down                                # rimuove i container, non il volume
dc up -d --wait db broker
dc up -d api worker worker-urgente
wait_ready 18000
[ "$(psql_q 'select nota from prova_persistenza where id = 1')" = "dato sintetico" ] \
  || { echo "FAIL: dato perso dopo la ricreazione"; exit 1; }
echo "PASS: dato conservato dopo la ricreazione dei container"

echo "== 3. worker scalati"
started() { docker inspect -f '{{.Id}} {{.State.StartedAt}}' "$(dc ps -q "$1")"; }
api_prima="$(started api)"; urg_prima="$(started worker-urgente)"
dc up -d --no-deps --scale worker=2 worker
sleep 3
running="$(dc ps --status running --format '{{.Service}}' | grep -c '^worker$' || true)"
[ "$running" = "2" ] || { echo "FAIL: worker in esecuzione = $running, attesi 2"; dc logs worker; exit 1; }
# Log letti prima del grep: con pipefail, grep -q chiude la pipe e "compose logs" fallirebbe per SIGPIPE.
for _ in $(seq 1 30); do
  worker_logs="$(dc logs worker worker-urgente)"
  [ "$(grep -c "ready" <<<"$worker_logs" || true)" -ge 3 ] && break
  sleep 2
done
[ "$(grep -c "ready" <<<"$worker_logs" || true)" -ge 3 ] || { echo "FAIL: worker Celery non pronti"; echo "$worker_logs" | tail -20; exit 1; }
echo "PASS: 2 worker ordinari e 1 urgente collegati al broker"
[ "$(started api)" = "$api_prima" ] || { echo "FAIL: l'API è stata riavviata scalando il worker"; exit 1; }
[ "$(started worker-urgente)" = "$urg_prima" ] || { echo "FAIL: il pool urgente è stato riavviato"; exit 1; }
curl -fsS http://127.0.0.1:18000/health/ready >/dev/null || { echo "FAIL: API non pronta dopo la scala"; exit 1; }
echo "PASS: worker scalato senza riavviare API e pool urgente"

echo "== 3b. limiti di risorse"
check_limits() {
  for id in $(dc ps -q); do
    read -r name cpu mem pids < <(docker inspect -f '{{.Name}} {{.HostConfig.NanoCpus}} {{.HostConfig.Memory}} {{.HostConfig.PidsLimit}}' "$id")
    if [ "$cpu" -le 0 ] || [ "$mem" -le 0 ] || [ "${pids:-0}" = "<nil>" ] || [ "${pids:-0}" -le 0 ]; then
      echo "FAIL: $name senza limiti (cpu=$cpu mem=$mem pids=$pids)"; exit 1
    fi
  done
}
check_limits
echo "PASS: ogni container ha limiti di CPU, memoria e processi"

echo "== 4. ambienti separati"
docker compose -f "$FILE" --env-file "$ENV_B" up -d --wait db
found="$(docker compose -f "$FILE" --env-file "$ENV_B" exec -T db psql -U postgres -d hcm -tAc \
  "select count(*) from information_schema.tables where table_name = 'prova_persistenza'")"
[ "$found" = "0" ] || { echo "FAIL: l'ambiente ci-b vede i dati di ci"; exit 1; }
echo "PASS: l'ambiente ci-b ha un volume proprio"

echo "== 5. porte"
for svc in db broker; do
  case "$(dc ps "$svc" --format '{{.Ports}}')" in
    *"->"*) echo "FAIL: porta di $svc esposta"; exit 1 ;;
  esac
done
case "$(dc ps api --format '{{.Ports}}')" in
  *"127.0.0.1:18000->"*) ;;
  *) echo "FAIL: API non limitata a 127.0.0.1"; exit 1 ;;
esac
echo "PASS: database e broker non esposti, API solo su 127.0.0.1"
echo "== 6. monitoraggio: regole, coda bloccata, backup fallito, log"
dc run --rm --no-deps --entrypoint promtool prometheus test rules /etc/prometheus/test_regole.yml
dc run --rm --no-deps --entrypoint promtool prometheus check config /etc/prometheus/prometheus.yml
dc up -d metriche prometheus alertmanager
check_limits
for svc in metriche prometheus alertmanager; do
  case "$(dc ps "$svc" --format '{{.Ports}}')" in
    *"->"*) echo "FAIL: porta di $svc esposta"; exit 1 ;;
  esac
done
# Coda bloccata: si ferma il pool urgente e si mette un messaggio su p1 (id casuali, nessun dato).
dc stop worker-urgente
dc exec -T api python -c "import uuid; from hcm_backend import jobs; jobs.pubblica(uuid.uuid4(), uuid.uuid4(), jobs.Priorita.P1)"
dc exec -T metriche python -m hcm_backend.metriche backup --esito fallito
allarmi=""
for _ in $(seq 1 60); do
  allarmi="$(dc exec -T alertmanager wget -qO- http://127.0.0.1:9093/api/v2/alerts || true)"
  if grep -q '"alertname":"CodaBloccata"' <<<"$allarmi" && grep -q '"alertname":"BackupFallito"' <<<"$allarmi"; then break; fi
  sleep 5
done
grep -q '"alertname":"CodaBloccata"' <<<"$allarmi" || { echo "FAIL: allarme CodaBloccata assente"; echo "$allarmi"; exit 1; }
grep -q '"alertname":"BackupFallito"' <<<"$allarmi" || { echo "FAIL: allarme BackupFallito assente"; echo "$allarmi"; exit 1; }
grep -q '"coda":"p1"' <<<"$allarmi" || { echo "FAIL: CodaBloccata non indica la coda p1"; exit 1; }
echo "PASS: coda bloccata e backup fallito arrivano ad Alertmanager"
dc start worker-urgente
# Correlation ID e minimizzazione dei log.
curl -s -o /dev/null http://127.0.0.1:18000/percorso/0f0f0f0f-1111-2222-3333-444444444444 || true
hdr="$(curl -fsS -D - -o /dev/null -H 'X-Correlation-ID: prova-smoke-0001' http://127.0.0.1:18000/health/ready)"
grep -qi '^x-correlation-id: prova-smoke-0001' <<<"$hdr" || { echo "FAIL: correlation ID non restituito"; exit 1; }
sleep 1
api_logs="$(dc logs --no-log-prefix api)"
grep -q '"correlation_id": "prova-smoke-0001"' <<<"$api_logs" || { echo "FAIL: correlation ID assente nei log API"; exit 1; }
if grep -q '0f0f0f0f-1111' <<<"$api_logs"; then echo "FAIL: percorso con ID nei log API"; exit 1; fi
tutti_logs="$(dc logs --no-log-prefix api worker worker-urgente metriche prometheus alertmanager)$allarmi"
for var in HCM_DB_PASSWORD HCM_DB_ADMIN_PASSWORD HCM_DB_MIGRATOR_PASSWORD HCM_BROKER_PASSWORD \
           HCM_S3_SECRET_KEY HCM_FIRMA_ALLEGATI; do
  segreto="$(grep "^$var=" "$ENV_FILE" | cut -d= -f2)"
  if grep -qF "$segreto" <<<"$tutti_logs"; then echo "FAIL: $var presente nei log o negli allarmi"; exit 1; fi
done
echo "PASS: correlation ID nei log, nessuna password nei log e negli allarmi"
echo "== 7. allegati: quarantena, antivirus, link firmati, rimozione coordinata"
dc up -d storage antivirus
check_limits
for svc in storage antivirus; do
  case "$(dc ps "$svc" --format '{{.Ports}}')" in
    *"->"*) echo "FAIL: porta di $svc esposta"; exit 1 ;;
  esac
done
esito="$(dc exec -T api python - < scripts/ci/allegati_smoke.py)" || { echo "FAIL: prova allegati"; echo "$esito"; dc logs --tail 40 storage antivirus; exit 1; }
echo "$esito" | grep '^PASS'
url() { echo "$esito" | grep "^$1 " | cut -d' ' -f2; }
codice() { curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:18000$1"; }
[ "$(codice "$(url VALIDO)")" = "200" ] || { echo "FAIL: download con link valido"; exit 1; }
[ "$(codice "$(url SCADUTO)")" = "403" ] || { echo "FAIL: link scaduto accettato"; exit 1; }
[ "$(codice "$(url ALTERATO)")" = "403" ] || { echo "FAIL: link alterato accettato"; exit 1; }
[ "$(codice "$(url INFETTO)")" = "404" ] || { echo "FAIL: file infetto scaricabile"; exit 1; }
[ "$(codice "$(url RIMOSSO)")" = "404" ] || { echo "FAIL: allegato rimosso scaricabile"; exit 1; }
echo "PASS: via API link valido 200, scaduto/alterato 403, infetto/rimosso 404"
echo "== 8. cifratura e segreti: TLS PostgreSQL, ruoli, rotazione della password"
esito="$(dc exec -T api python - < scripts/ci/sicurezza_smoke.py)" || { echo "FAIL: prova sicurezza"; echo "$esito"; exit 1; }
echo "$esito" | grep '^PASS'
# Rotazione della password di hcm_app: nuova password nel DB e nel file env, API ricreata, dati intatti.
prima="$(psql_q 'select count(*) from tec_allegato')"
[ "$prima" -gt 0 ] || { echo "FAIL: nessun dato da conservare nella rotazione"; exit 1; }
vecchia="$(grep '^HCM_DB_PASSWORD=' "$ENV_FILE" | cut -d= -f2)"
nuova="$(rnd)"
psql_q "alter role hcm_app password '$nuova'" >/dev/null
sed -i "s/^HCM_DB_PASSWORD=.*/HCM_DB_PASSWORD=$nuova/" "$ENV_FILE"
dc up -d api worker worker-urgente metriche   # tutti i servizi che usano hcm_app ricevono la nuova password
wait_ready 18000
[ "$(psql_q 'select count(*) from tec_allegato')" = "$prima" ] || { echo "FAIL: dati cambiati dopo la rotazione"; exit 1; }
dc exec -T -e HCM_VECCHIA="$vecchia" api python -c '
import os, psycopg
from urllib.parse import urlsplit
u = urlsplit(os.environ["HCM_DATABASE_URL"])
vecchia = os.environ["HCM_VECCHIA"]
url = u._replace(netloc=f"{u.username}:{vecchia}@{u.hostname}:{u.port}").geturl()
try:
    psycopg.connect(url, connect_timeout=5).close()
except psycopg.OperationalError:
    raise SystemExit(0)
raise SystemExit("vecchia password ancora valida")
' || { echo "FAIL: la vecchia password di hcm_app funziona ancora"; exit 1; }
echo "PASS: password di hcm_app ruotata, API di nuovo pronta, dati intatti, vecchia password rifiutata"
echo "Prova compose: tutte le verifiche PASS"
