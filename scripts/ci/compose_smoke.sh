#!/usr/bin/env bash
# Prova di W-ARC-013 (CA-ARC-013-01, parte locale/CI; HCM-05 ARCH-VAL-022):
# 1. avvio dello stack e API pronta (DB raggiungibile dal container);
# 2. dato sintetico scritto, container ricreati, dato ancora presente (persistenza fuori dai container);
# 3. worker scalato a 2 istanze, entrambe in esecuzione;
# 4. ambienti separati: un secondo progetto (ci-b) non vede il volume del primo.
# W-ARC-001 (CA-ARC-001-01, INF-006): scalare il worker non riavvia API né pool urgente;
# ogni container ha limiti di CPU, memoria e processi.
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
dc() { docker compose -f "$FILE" --env-file "$ENV_FILE" "$@"; }
psql_q() { dc exec -T db psql -U hcm -d hcm -tAc "$1"; }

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
for id in $(dc ps -q); do
  read -r name cpu mem pids < <(docker inspect -f '{{.Name}} {{.HostConfig.NanoCpus}} {{.HostConfig.Memory}} {{.HostConfig.PidsLimit}}' "$id")
  if [ "$cpu" -le 0 ] || [ "$mem" -le 0 ] || [ "${pids:-0}" = "<nil>" ] || [ "${pids:-0}" -le 0 ]; then
    echo "FAIL: $name senza limiti (cpu=$cpu mem=$mem pids=$pids)"; exit 1
  fi
done
echo "PASS: ogni container ha limiti di CPU, memoria e processi"

echo "== 4. ambienti separati"
docker compose -f "$FILE" --env-file "$ENV_B" up -d --wait db
found="$(docker compose -f "$FILE" --env-file "$ENV_B" exec -T db psql -U hcm -d hcm -tAc \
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
echo "Prova compose: tutte le verifiche PASS"
