#!/usr/bin/env bash
# Quanto si perde (RPO) e quanto ci si mette (RTO) con molti dati (W-SEC-013, W-ARC-019; ARCH-VAL-021; DEC-222). Si lancia a mano:
#   scripts/misura_ripristino.sh <DSN di un database preparato con `benchmark_carico prepara`> <uscita.json>
# Ambiente compose usa e getta, chiamato `misura`: lo crea e lo toglie. Dati sintetici. Serve l'immagine hcm-backend.
# Due casi con la procedura vera: errore nei dati, e disco perso senza preavviso mentre si scrive.
set -euo pipefail
cd "$(dirname "$0")/.."
origine="$1"; uscita="$(realpath -m "$2")"
F="$(mktemp)"
rnd() { head -c 24 /dev/urandom | od -An -tx1 | tr -d ' \n'; }
dc() { docker compose -f infrastructure/compose/compose.yaml --env-file "$F" "$@"; }
trap 'dc --profile strumenti down -v >/dev/null 2>&1 || true; rm -f "$F"' EXIT
printf 'HCM_ENVIRONMENT=misura\nHCM_API_PORT=18002\n' > "$F"
for v in DB_PASSWORD BROKER_PASSWORD S3_ACCESS_KEY S3_SECRET_KEY FIRMA_ALLEGATI DB_ADMIN_PASSWORD DB_MIGRATOR_PASSWORD DB_BACKUP_PASSWORD \
  DB_MAINT_PASSWORD TICKET_CHIAVE TOTP_CHIAVE; do printf 'HCM_%s=%s\n' "$v" "$(rnd)" >> "$F"; done
sql() { dc exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d hcm -qtAc "$1"; }
pronta() { until curl -fsS http://127.0.0.1:18002/health/ready >/dev/null 2>&1; do sleep 1; done; }
passo() { echo "[$(date +%T)] $1"; }

passo "avvio e carico i dati"
dc up -d --wait db broker storage
dc run --rm migrazioni >/dev/null
tabelle="$(sql "select string_agg(format('%I', tablename), ',') from pg_tables where schemaname = 'public' and tablename <> 'alembic_version'")"
{ echo "set session_replication_role = replica; truncate $tabelle cascade;"
  pg_dump --data-only --no-owner --exclude-table=alembic_version "$origine"; } \
  | dc exec -T db psql -v ON_ERROR_STOP=1 -U postgres -d hcm -q >/dev/null
sql "vacuum analyze" ; sql "create table prova_battito (id bigint generated always as identity, quando timestamptz not null default clock_timestamp(), peso text)"
dc up -d api worker worker-urgente worker-statistiche metriche; pronta
visite="$(sql "select sum(n_live_tup) from pg_stat_user_tables where relname = 'visit'")"
dimensione="$(sql "select pg_database_size('hcm')")"

passo "copia completa"
inizio="$(date +%s)"; dc run --rm backup >/dev/null; copia=$(($(date +%s) - inizio))

passo "lavoro dopo la copia: 1,5 GB di registro da ripetere"
prima="$(sql 'select pg_current_wal_lsn()')"
for _ in 1 2 3 4 5 6; do
  sql "insert into prova_battito (peso) select string_agg(md5(random()::text), '') from generate_series(1, 2000000) g group by g / 200"
  sql checkpoint
done
battito() { # una riga al secondo, come il lavoro di ogni giorno: dice fin dove arrivano i dati
  while true; do sql "insert into prova_battito default values" 2>/dev/null || true; sleep 1; done; }
battito & chi=$!
sleep 5

passo "caso 1: errore nei dati"
punto="$(sql "select to_char(clock_timestamp() at time zone 'UTC', 'YYYY-MM-DD HH24:MI:SS.US') || '+00'")"; sleep 2
registro="$(sql "select pg_wal_lsn_diff(pg_current_wal_lsn(), '$prima')::bigint")"
kill "$chi"; wait "$chi" 2>/dev/null || true
sql "update prova_battito set peso = 'rovinata'"
rotto="$(date +%s)"
infrastructure/compose/ripristina.sh "$F" "$punto" --sostituisci; pronta
rto1=$(($(date +%s) - rotto))
[ "$(sql "select count(*) from prova_battito where peso = 'rovinata'")" = 0 ]
rpo1="$(sql "select round(extract(epoch from timestamptz '$punto' - max(quando)))::int from prova_battito")"

passo "caso 2: disco perso senza preavviso"
battito & chi=$!
sleep "${ATTESA_DISCO:-95}"   # oltre un minuto: l'archivio lavora al suo passo
rotto="$(date +%s)"
dc kill db >/dev/null; kill "$chi"; wait "$chi" 2>/dev/null || true
dc rm -f db >/dev/null; docker volume rm hcm-misura_pgdata >/dev/null
infrastructure/compose/ripristina.sh "$F" ultimo --sostituisci || [ $? = 4 ]
infrastructure/compose/ripristina.sh "$F" --riprendi --riapri; pronta
rto2=$(($(date +%s) - rotto))
rpo2="$(sql "select $rotto - floor(extract(epoch from max(quando)))::bigint from prova_battito")"
dopo="$(sql "select count(*) from visit")"

python3 - "$uscita" <<PY
import json, os, sys
json.dump({
    "che": "ripristino", "quando": "$(date -u +%FT%TZ)", "cpu_disponibili": os.cpu_count(),
    "database_byte": $dimensione, "visite": $visite, "visite_dopo": $dopo, "copia_completa_secondi": $copia, "registro_ripetuto_byte": $registro,
    "obiettivi_secondi": {"rpo": 300, "rto": 7200},
    "errore_nei_dati": {"rpo_secondi": $rpo1, "rto_secondi": $rto1},
    "disco_perso": {"rpo_secondi": $rpo2, "rto_secondi": $rto2},
}, open(sys.argv[1], "w"), indent=1)
PY
cat "$uscita"
[ "$rpo1" -le 300 ] && [ "$rpo2" -le 300 ] && [ "$rto1" -le 7200 ] && [ "$rto2" -le 7200 ]
