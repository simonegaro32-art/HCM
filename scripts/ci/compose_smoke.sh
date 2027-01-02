#!/usr/bin/env bash
# Prova di W-ARC-013 (CA-ARC-013-01, parte locale/CI; HCM-05 ARCH-VAL-022):
# 1. avvio dello stack e API pronta (DB raggiungibile dal container);
# 2. dato sintetico scritto, container ricreati, dato ancora presente (persistenza fuori dai container);
# 3. worker scalato a 2 istanze, entrambe in esecuzione;
# 4. ambienti separati: un secondo progetto (ci-b) non vede il volume del primo.
# W-ARC-001 (CA-ARC-001-01, INF-006): scalare il worker non riavvia API né pool urgente;
# ogni container ha limiti di CPU, memoria e processi.
# W-LIF-004 (CA-LIF-004-01): il programmatore del riesame periodico si collega e completa un giro.
# W-ARC-012 (CA-ARC-012-01): coda bloccata e backup fallito generano allarmi in Alertmanager;
# log JSON con correlation ID e senza password.
# W-ARC-010 (CA-ARC-010-01): file pulito pubblicato, file EICAR in quarantena, link scaduto o alterato
# rifiutato, rimozione coordinata di indice e storage (SeaweedFS e ClamAV veri).
# W-CHT-020 (CA-CHT-020-01): il lettore apre un PDF, una scansione e una foto con i programmi veri e completa un giro.
# W-SEC-014 (CA-SEC-014-01, parte locale/CI): PostgreSQL solo via TLS verificato, connessioni in chiaro o
# verso un nome sbagliato rifiutate; runtime senza privilegi; rotazione della password senza perdita di dati.
# W-SEC-013 (CA-SEC-013-01, parte locale/CI): backup completo verificato e allegati copiati; errore logico e
# perdita del volume del database; ripristino al punto scelto; dati, RLS e allegati coerenti; RPO/RTO misurati.
# W-ARC-003 (CA-ARC-003-01): il client dell'hub generato dal contratto parla con l'API vera; permessi dal backend.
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
  printf 'HCM_DB_ADMIN_PASSWORD=%s\nHCM_DB_MIGRATOR_PASSWORD=%s\nHCM_DB_BACKUP_PASSWORD=%s\n' "$(rnd)" "$(rnd)" "$(rnd)" >> "$f"
  printf 'HCM_DB_MAINT_PASSWORD=%s\n' "$(rnd)" >> "$f"
  printf 'HCM_TICKET_CHIAVE=%s\nHCM_TOTP_CHIAVE=%s\n' "$(rnd)" "$(rnd)" >> "$f"  # 48 caratteri esadecimali ciascuna
done
dc() { docker compose -f "$FILE" --env-file "$ENV_FILE" "$@"; }
psql_q() { dc exec -T db psql -U postgres -d hcm -tAc "$1"; }

wait_ready() {
  local port="$1"
  for _ in $(seq 1 60); do
    if curl -fsS "http://127.0.0.1:${port}/health/ready" >/dev/null 2>&1; then return 0; fi
    sleep 2
  done
  echo "FAIL: /health/ready non pronta sulla porta ${port}"
  dc logs --tail 40 api; return 1
}

echo "== 1. avvio"
dc up -d --wait db broker
dc run --rm migrazioni
dc up -d api worker worker-urgente worker-statistiche
wait_ready 18000
echo "PASS: API pronta con database"

echo "== 1b. programmatore del riesame (W-LIF-004): ruolo di manutenzione via TLS, un giro completo"
giro="$(dc --profile programmatore run --rm programmatore python -m hcm_backend.worker --once riesame)"
grep -q "^riesame: aziende [0-9]*, nuovi 0, errori 0$" <<<"$giro" || { echo "FAIL: programmatore: $giro"; exit 1; }
echo "PASS: il programmatore elenca le aziende e accoda col ruolo applicativo"

echo "== 2. persistenza"
psql_q "create table if not exists prova_persistenza (id int primary key, nota text);
        insert into prova_persistenza values (1, 'dato sintetico') on conflict do nothing;"
dc down                                # rimuove i container, non il volume
dc up -d --wait db broker
dc up -d api worker worker-urgente worker-statistiche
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
  worker_logs="$(dc logs worker worker-urgente worker-statistiche)"
  [ "$(grep -c "ready" <<<"$worker_logs" || true)" -ge 4 ] && break
  sleep 2
done
[ "$(grep -c "ready" <<<"$worker_logs" || true)" -ge 4 ] || { echo "FAIL: worker Celery non pronti"; echo "$worker_logs" | tail -20; exit 1; }
echo "PASS: 2 worker ordinari, 1 urgente e 1 per le statistiche collegati al broker"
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
# Piu processi dell'API (DEC-217): lavorano tutti e le loro misure escono sommate da una porta sola.
processi="$(dc exec -T api python -c 'import os, pathlib; print(sum(b"spawn_main" in p.read_bytes() for p in pathlib.Path("/proc").glob("[0-9]*/cmdline") if p.parent.name != str(os.getpid())))')"
[ "$processi" -eq 3 ] || { echo "FAIL: processi dell'API: $processi, attesi 3"; exit 1; }
somma="$(dc exec -T api python - <<'PY'
import urllib.request

def conta():
    testo = urllib.request.urlopen("http://127.0.0.1:9101/metrics").read().decode()
    righe = [x for x in testo.splitlines() if x.startswith("hcm_api_durata_secondi_count{") and '"/health/live"' in x]
    return sum(float(x.rsplit(" ", 1)[1]) for x in righe)

prima = conta()
for _ in range(60):
    urllib.request.urlopen("http://127.0.0.1:8000/health/live").read()
print(int(conta() - prima))
PY
)"
[ "$somma" -ge 60 ] || { echo "FAIL: le misure dei processi non si sommano ($somma richieste contate su 60)"; exit 1; }
echo "PASS: $processi processi dell'API, misure sommate"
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
tutti_logs="$(dc logs --no-log-prefix api worker worker-urgente worker-statistiche metriche prometheus alertmanager)$allarmi"
for var in HCM_DB_PASSWORD HCM_DB_ADMIN_PASSWORD HCM_DB_MIGRATOR_PASSWORD HCM_DB_BACKUP_PASSWORD HCM_BROKER_PASSWORD \
           HCM_S3_SECRET_KEY HCM_FIRMA_ALLEGATI HCM_TICKET_CHIAVE HCM_TOTP_CHIAVE; do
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
# Dalla migrazione 0006 ogni tenant_id deve esistere nel registro aziende (FK): l'azienda sintetica la registra
# l'amministratore, perché il runtime ha il registro in sola lettura (W-ARC-005).
tenant_smoke="$(psql_q "insert into tenant (code, name) values ('smoke-allegati', 'Azienda sintetica smoke') returning id" | head -n1)"
esito="$(dc exec -T -e HCM_SMOKE_TENANT="$tenant_smoke" api python - < scripts/ci/allegati_smoke.py)" || { echo "FAIL: prova allegati"; echo "$esito"; dc logs --tail 40 storage antivirus; exit 1; }
echo "$esito" | grep '^PASS'
url() { echo "$esito" | grep "^$1 " | cut -d' ' -f2; }
codice() { curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:18000$1"; }
[ "$(codice "$(url VALIDO)")" = "200" ] || { echo "FAIL: download con link valido"; exit 1; }
[ "$(codice "$(url SCADUTO)")" = "403" ] || { echo "FAIL: link scaduto accettato"; exit 1; }
[ "$(codice "$(url ALTERATO)")" = "403" ] || { echo "FAIL: link alterato accettato"; exit 1; }
[ "$(codice "$(url INFETTO)")" = "404" ] || { echo "FAIL: file infetto scaricabile"; exit 1; }
[ "$(codice "$(url RIMOSSO)")" = "404" ] || { echo "FAIL: allegato rimosso scaricabile"; exit 1; }

echo "== lettore dei file (W-CHT-020)"
lettore() { dc --profile programmatore run --rm -T "$@"; }
letto="$(lettore -v "$PWD/backend/tests/file_di_prova.py:/prova/file_di_prova.py:ro" \
  -v "$PWD/backend/tests/scansione_di_prova.png:/prova/scansione_di_prova.png:ro" lettore python - < scripts/ci/lettore_smoke.py)" \
  || { echo "FAIL: lettura dei file"; echo "$letto"; exit 1; }
echo "$letto" | grep '^PASS'
giro="$(lettore lettore python -m hcm_backend.worker --once testi)" || { echo "FAIL: giro del lettore: $giro"; exit 1; }
grep -q "^testi: aziende [1-9][0-9]*, letti 0, non leggibili 0, errori 0$" <<<"$giro" || { echo "FAIL: lettore: $giro"; exit 1; }
echo "PASS: il lettore elenca le aziende e cerca i file col ruolo applicativo"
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
dc up -d api worker worker-urgente worker-statistiche metriche   # tutti i servizi che usano hcm_app ricevono la nuova password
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
echo "== 9. backup e ripristino a un istante"
psql_q "create table prova_pitr (id int primary key, scritto_il timestamptz not null default clock_timestamp());
        insert into prova_pitr (id) values (1);" >/dev/null
infrastructure/compose/esegui_backup.sh "$ENV_FILE" || { echo "FAIL: backup"; exit 1; }
metriche_backup="$(dc exec -T metriche python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:9100/metrics").read().decode())')"
grep -qx 'hcm_backup_ultimo_esito 1.0' <<<"$metriche_backup" \
  || { echo "FAIL: esito del backup non esposto alle metriche"; exit 1; }
echo "PASS: backup completo verificato (pg_verifybackup), allegati copiati con manifest, esito registrato"
# Archivio fermo (FT-10): al posto del prossimo file c'e gia un file diverso. Si vede dalle metriche, e tolto l'ostacolo riprende da solo.
archivio() { dc exec -T metriche python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:9100/metrics").read().decode())' | grep '^hcm_archivio_'; }
aspetta_archivio() { for _ in $(seq 1 60); do grep -qx "$1" <<<"$(archivio || true)" && return; sleep 1; done; echo "FAIL: archivio, atteso $1"; archivio; exit 1; }
aspetta_archivio 'hcm_archivio_attivo 1.0'
aspetta_archivio 'hcm_archivio_fallito 0.0'
ostacolo="$(psql_q 'select pg_walfile_name(pg_current_wal_lsn())')"
dc exec -T db sh -c "echo altro > /wal/$ostacolo"
psql_q "insert into prova_pitr (id) values (0)" >/dev/null
psql_q "select pg_switch_wal()" >/dev/null
psql_q "delete from prova_pitr where id = 0" >/dev/null
aspetta_archivio 'hcm_archivio_fallito 1.0'
aspetta_archivio 'hcm_archivio_segmenti_in_attesa 1.0'
dc exec -T db rm "/wal/$ostacolo"
aspetta_archivio 'hcm_archivio_segmenti_in_attesa 0.0'
aspetta_archivio 'hcm_archivio_fallito 0.0'
echo "PASS: archivio fermo visto dalle metriche, ripreso da solo"
allegati_prima="$(psql_q 'select count(*) from tec_allegato')"
policy_prima="$(psql_q 'select count(*) from pg_policies')"
psql_q "insert into prova_pitr (id) values (2)" >/dev/null
# Un'azienda con due persone: una perde l'accesso dopo il punto (ST-13).
azienda=aaaaaaaa-0000-4000-8000-000000000001; tolta=aaaaaaaa-0000-4000-8000-000000000002; resta=aaaaaaaa-0000-4000-8000-000000000003
psql_q "insert into tenant (id, code, name) values ('$azienda', 'ripristino', 'Azienda sintetica');
        insert into account (id, tenant_id, username_normalized, display_name, role_code, status) values
          ('$tolta', '$azienda', 'tolta', 'Nome sintetico', 'operatore', 'attivo'),
          ('$resta', '$azienda', 'resta', 'Nome sintetico', 'direzione', 'attivo')" >/dev/null
punto="$(psql_q "select to_char(clock_timestamp() at time zone 'UTC', 'YYYY-MM-DD HH24:MI:SS.US') || '+00'")"
sleep 1
psql_q "update account set status = 'sospeso', version = version + 1, auth_revision = auth_revision + 1 where id = '$tolta'" >/dev/null
# Incidente: errore logico (righe cancellate per sbaglio), poi si torna indietro con la procedura intera.
psql_q "delete from prova_pitr; delete from prova_persistenza;" >/dev/null
incidente="$(date +%s)"
ripristina() { infrastructure/compose/ripristina.sh "$ENV_FILE" "$@"; }
if ripristina "$punto"; then echo "FAIL: ripristino senza conferma"; exit 1; fi
# Un istante da cui non si puo tornare si scopre prima di togliere i dati: si rifiuta, e il database di adesso c'e ancora.
if ripristina "2020-01-01 00:00:00+00" --sostituisci; then echo "FAIL: ripristino senza una copia adatta"; exit 1; fi
dc up -d --wait --no-deps db
[ "$(psql_q "select status from account where id = '$tolta'")" = "sospeso" ] || { echo "FAIL: dati tolti senza una copia adatta"; exit 1; }
dc stop db   # e da fermo la procedura lo riaccende da sola, per non perdere l'ultimo file
# Interrotto a database gia sostituito: ripartire da capo perderebbe la sospensione, quindi si rifiuta; si riprende.
inizio="$(date +%s)"
setsid infrastructure/compose/ripristina.sh "$ENV_FILE" "$punto" --sostituisci & chi=$!
until [ "$(cat "$ENV_FILE.ripristino/fase" 2>/dev/null)" = riconciliazione ]; do
  kill -0 "$chi" 2>/dev/null || { echo "FAIL: ripristino"; dc logs --tail 40 db; exit 1; }
  sleep 0.2
done
kill -- "-$chi"; wait "$chi" || true
if ripristina "$punto" --sostituisci; then echo "FAIL: ripartito da capo dopo una interruzione"; exit 1; fi
ripristina --riprendi || { echo "FAIL: ripristino"; dc logs --tail 40 db; exit 1; }
wait_ready 18000
fine="$(date +%s)"
[ "$(psql_q "select string_agg(username_normalized || '=' || status, ',' order by username_normalized) from account where tenant_id = '$azienda'")" = "resta=attivo,tolta=sospeso" ] \
  || { echo "FAIL: una sospensione successiva al punto è andata persa"; exit 1; }
[ "$(psql_q "select count(*) from restore_event where tenant_id = '$azienda'")" = "1" ] || { echo "FAIL: i telefoni non sapranno del ripristino"; exit 1; }
echo "PASS: accesso tolto dopo il punto ancora tolto, telefoni avvisati"
[ "$(psql_q "select string_agg(id::text, ',' order by id) from prova_pitr")" = "1,2" ] \
  || { echo "FAIL: righe del punto di ripristino non coerenti"; exit 1; }
[ "$(psql_q 'select nota from prova_persistenza where id = 1')" = "dato sintetico" ] \
  || { echo "FAIL: cancellazione successiva al punto non annullata"; exit 1; }
[ "$(psql_q 'select count(*) from tec_allegato')" = "$allegati_prima" ] || { echo "FAIL: allegati persi"; exit 1; }
[ "$(psql_q 'select count(*) from pg_policies')" = "$policy_prima" ] || { echo "FAIL: policy RLS diverse"; exit 1; }
echo "PASS: database ripristinato al punto scelto: righe fino al punto presenti, errore logico annullato, RLS intatta"
ultimo="$(psql_q 'select extract(epoch from max(scritto_il))::bigint from prova_pitr')"
rpo=$((incidente - ultimo)); rto=$((fine - inizio))
echo "MISURA: RPO ${rpo} s (obiettivo 300), RTO ${rto} s (obiettivo 7200), dalla perdita all'API pronta"
[ "$rpo" -le 300 ] && [ "$rto" -le 7200 ] || { echo "FAIL: RPO/RTO oltre gli obiettivi preliminari"; exit 1; }
# Peggio ancora: si perde il disco del database, subito dopo un primo ripristino. Si torna fin dove arriva l'archivio.
psql_q "update account set status = 'sospeso', version = version + 1, auth_revision = auth_revision + 1 where id = '$resta';
        insert into account (id, tenant_id, username_normalized, display_name, role_code, status)
          values (gen_random_uuid(), '$azienda', 'nuova', 'Nome sintetico', 'direzione', 'attivo')" >/dev/null
segmento="$(psql_q 'select pg_walfile_name(pg_switch_wal())')"
for _ in $(seq 1 30); do [[ ! "$(psql_q 'select last_archived_wal from pg_stat_archiver')" < "$segmento" ]] && break; sleep 1; done
dc kill db >/dev/null; dc rm -f db >/dev/null; docker volume rm hcm-ci_pgdata >/dev/null
esito=0; ripristina ultimo --sostituisci || esito=$?
[ "$esito" = 4 ] || { echo "FAIL: ripristino dopo la perdita del disco, esito $esito"; dc logs --tail 40 db; exit 1; }
[ -z "$(dc ps -q --status running api)" ] || { echo "FAIL: riaperto senza conferma"; exit 1; }
ripristina --riprendi --riapri || { echo "FAIL: riapertura dopo la perdita del disco"; exit 1; }
wait_ready 18000
[ "$(psql_q "select string_agg(username_normalized || '=' || status, ',' order by username_normalized) from account where tenant_id = '$azienda'")" = "nuova=attivo,resta=sospeso,tolta=sospeso" ] \
  || { echo "FAIL: dati perduti con il disco"; exit 1; }
[ "$(psql_q "select count(*) from restore_event where tenant_id = '$azienda'")" = "2" ] || { echo "FAIL: i telefoni non sapranno del secondo ripristino"; exit 1; }
echo "PASS: perso il disco del database, ripristinato fin dove arriva l'archivio"
righe="$(psql_q "copy (select tenant_id, id, stato, sha256 from tec_allegato) to stdout with csv")"
coerenza="$(dc run --rm -T backup-oggetti verifica <<<"$righe")" || { echo "FAIL: allegati incoerenti"; echo "$coerenza"; exit 1; }
# Perdita dello storage: oggetti pubblicati cancellati, poi ripristinati dalla copia e ricontrollati.
dc exec -T api python -c '
from hcm_backend import allegati as al
from hcm_backend.config import Settings
s = Settings.from_env()
c = al.ArchivioS3(s.s3_url, s.s3_access_key, s.s3_secret_key).client
for o in c.list_objects_v2(Bucket=al.ALLEGATI).get("Contents", []):
    c.delete_object(Bucket=al.ALLEGATI, Key=o["Key"])
'
if dc run --rm -T backup-oggetti verifica <<<"$righe" >/dev/null; then echo "FAIL: perdita dello storage non rilevata"; exit 1; fi
dc run --rm backup-oggetti ripristina
coerenza="$(dc run --rm -T backup-oggetti verifica <<<"$righe")" || { echo "FAIL: allegati incoerenti dopo il ripristino"; echo "$coerenza"; exit 1; }
echo "PASS: allegati coerenti con il database; perdita dello storage rilevata e ripristinata dalla copia"
echo "== 10. hub: client tipizzato contro l'API vera (W-ARC-003)"
command -v npm >/dev/null || { echo "FAIL: npm assente, prova dell'hub non eseguibile"; exit 1; }
(cd frontend && npm ci --ignore-scripts --no-audit --silent && HCM_API_URL=http://127.0.0.1:18000 npm run -s test:integrazione) \
  || { echo "FAIL: client dell'hub contro l'API"; exit 1; }
echo "PASS: client generato dal contratto: API pronta, eventi senza ticket o con ticket falso rifiutati dal backend (401)"
echo "Prova compose: tutte le verifiche PASS"
