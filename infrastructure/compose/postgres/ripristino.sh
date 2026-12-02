#!/bin/sh
# Ripristino di PostgreSQL a un istante (W-SEC-013; HCM-10 INF-027 punto 3). Servizio one-shot "ripristino".
# Uso: ripristino.sh "2026-12-02 18:00:00+00"   (oppure senza argomento: fino all'ultimo WAL archiviato)
# Solo su un volume dati vuoto (perdita o ambiente di recovery nuovo): non sovrascrive mai dati presenti.
# Sceglie l'ultima copia completa precedente all'istante, prepara recovery.signal e restore_command;
# PostgreSQL al riavvio rilegge i WAL fino all'istante e passa in produzione su una nuova timeline.
set -eu
dati=/var/lib/postgresql/data
obiettivo="${1:-}"
if [ -n "$(ls -A "$dati" 2>/dev/null)" ]; then
  echo "ERRORE: $dati non è vuoto, ripristino rifiutato"; exit 1
fi
if [ -n "$obiettivo" ]; then
  limite="$(date -u -d "$obiettivo" +%Y%m%dT%H%M%SZ)"
  base="$(ls -1d /backup/base/*Z | sort | awk -v l="$limite" '{ n=$0; sub(".*/", "", n); if (n <= l) b=$0 } END { print b }')"
else
  base="$(ls -1d /backup/base/*Z | sort | tail -n 1)"
fi
[ -n "$base" ] || { echo "ERRORE: nessuna copia completa adatta"; exit 1; }
pg_verifybackup -n "$base" >/dev/null   # integrità dei file della copia prima di usarla
cp -a "$base"/. "$dati"/
rm -f "$dati/backup_manifest"
{
  echo "restore_command = 'cp /wal/%f %p'"
  if [ -n "$obiettivo" ]; then
    echo "recovery_target_time = '$obiettivo'"
    echo "recovery_target_action = 'promote'"
  fi
} >> "$dati/postgresql.auto.conf"
touch "$dati/recovery.signal"
chown -R 999:999 "$dati" && chmod 700 "$dati"
echo "copia $(basename "$base") pronta per il recupero${obiettivo:+ fino a $obiettivo}"
