#!/usr/bin/env bash
# Backup giornaliero dell'ambiente compose (W-SEC-013; HCM-10 INF-025/026), da lanciare con cron o a mano:
#   infrastructure/compose/esegui_backup.sh <file env>
# Copia completa verificata di PostgreSQL, copia degli allegati, poi registra l'esito per il monitoraggio:
# un backup fallito fa scattare BackupFallito, nessun backup riuscito in 26 ore fa scattare BackupScaduto.
set -uo pipefail
cd "$(dirname "$0")"
env_file="$1"
dc() { docker compose -f compose.yaml --env-file "$env_file" "$@"; }
if dc run --rm backup && dc run --rm backup-oggetti copia; then esito=ok; else esito=fallito; fi
dc exec -T metriche python -m hcm_backend.metriche backup --esito "$esito"
echo "backup: $esito"
[ "$esito" = ok ]
