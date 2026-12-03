#!/bin/sh
# Ruoli PostgreSQL (W-SEC-014; HCM-10 INF-010). Eseguito una sola volta, alla creazione del volume.
# - postgres: superutente, solo amministrazione dal socket interno;
# - hcm_migrator: proprietario del database, esegue le migrazioni (servizio "migrazioni"), mai le richieste;
# - hcm_app: ruolo delle API e dei worker, membro di hcm_runtime (solo DML, concesso dalla migrazione 0005);
# - hcm_maintenance: ruolo di gruppo NOLOGIN (W-ARC-005, alternativa A) per relay e riconciliazione su tutte le
#   aziende: NOBYPASSRLS, nessun DDL, legge solo l'elenco degli id azienda e imposta il contesto di ciascuna
#   (privilegi minimi concessi dalla migrazione 0006). Il login hcm_maint nasce solo se la password
#   HCM_DB_MAINT_PASSWORD è nell'ambiente (facoltativa, cablata in compose/env); manca ancora il processo
#   che chiama relay_tutti e riconcilia_tutti (vedi docs/m03/README.md);
# - hcm_backup: solo REPLICATION per pg_basebackup (W-SEC-013), nessun accesso SQL ai dati.
# Nessuno dei due è superutente o ha BYPASSRLS. Le password arrivano dal file env, mai dal repository.
set -eu
psql -v ON_ERROR_STOP=1 -U postgres -d hcm \
  -v pw_mig="$HCM_DB_MIGRATOR_PASSWORD" -v pw_app="$HCM_DB_APP_PASSWORD" \
  -v pw_bak="$HCM_DB_BACKUP_PASSWORD" <<'SQL'
CREATE ROLE hcm_runtime NOLOGIN NOBYPASSRLS;
CREATE ROLE hcm_maintenance NOLOGIN NOBYPASSRLS;
CREATE ROLE hcm_migrator LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'pw_mig';
CREATE ROLE hcm_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'pw_app' IN ROLE hcm_runtime;
ALTER DATABASE hcm OWNER TO hcm_migrator;
REVOKE ALL ON DATABASE hcm FROM PUBLIC;
GRANT CONNECT ON DATABASE hcm TO hcm_migrator, hcm_app;
CREATE ROLE hcm_backup LOGIN REPLICATION NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'pw_bak';
SQL

if [ -n "${HCM_DB_MAINT_PASSWORD:-}" ]; then
  psql -v ON_ERROR_STOP=1 -U postgres -d hcm -v pw_maint="$HCM_DB_MAINT_PASSWORD" <<'SQL'
CREATE ROLE hcm_maint LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'pw_maint' IN ROLE hcm_maintenance;
GRANT CONNECT ON DATABASE hcm TO hcm_maint;
SQL
fi
