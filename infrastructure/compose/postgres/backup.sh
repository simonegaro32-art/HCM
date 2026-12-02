#!/bin/sh
# Backup completo di PostgreSQL (W-SEC-013; HCM-10 INF-025/026). Servizio one-shot "backup", utente 999.
# pg_basebackup via TLS col ruolo hcm_backup (solo REPLICATION), WAL inclusi, manifest con SHA-256 verificato
# da pg_verifybackup: una copia non verificata non viene mai promossa. Conserva le ultime HCM_BACKUP_CONSERVA
# copie e toglie dall'archivio i WAL più vecchi della copia più vecchia rimasta. Insieme all'archivio WAL
# continuo (archive_command, archive_timeout 60 s) permette il ripristino a un istante (PITR).
set -eu
conserva="${HCM_BACKUP_CONSERVA:-7}"
ora="$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p /backup/base
parziale="/backup/base/.parziale-$ora"
trap 'rm -rf "$parziale"' EXIT
pg_basebackup -h db -U hcm_backup -D "$parziale" -Fp -X stream --checkpoint=fast \
  --manifest-checksums=SHA256 --no-password
pg_verifybackup "$parziale" >/dev/null
mv "$parziale" "/backup/base/$ora"
trap - EXIT
ls -1d /backup/base/*Z | sort | head -n "-$conserva" | xargs -r rm -rf
piu_vecchia="$(ls -1d /backup/base/*Z | sort | head -n 1)"
inizio="$(sed -n 's/^START WAL LOCATION: .*(file \([0-9A-F]*\)).*/\1/p' "$piu_vecchia/backup_label")"
[ -n "$inizio" ] && pg_archivecleanup /wal "$inizio"
echo "backup $ora verificato; copie conservate: $(ls -1d /backup/base/*Z | wc -l)"
