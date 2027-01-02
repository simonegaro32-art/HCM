#!/bin/sh
# Ripristino di PostgreSQL a un istante (W-SEC-013; HCM-10 INF-027 punto 3). Servizio one-shot "ripristino".
# Uso: ripristino.sh "2026-12-02 18:00:00+00"   (oppure senza argomento: fino all'ultimo WAL archiviato)
#      ripristino.sh --quale ["istante"]        (dice solo da quale copia partirebbe)
# Solo su un volume dati vuoto (perdita o ambiente di recovery nuovo): non sovrascrive mai dati presenti.
# Sceglie l'ultima copia completa FINITA prima dell'istante (da una ancora in corso non si puo tornare a meta), prepara recovery.signal e restore_command;
# PostgreSQL al riavvio rilegge i WAL fino all'istante e passa in produzione su una nuova timeline.
set -eu
dati=/var/lib/postgresql/data
quale=
if [ "${1:-}" = --quale ]; then quale=si; shift; fi
obiettivo="${1:-}"
if [ -z "$quale" ] && [ -n "$(ls -A "$dati" 2>/dev/null)" ]; then
  echo "ERRORE: $dati non è vuoto, ripristino rifiutato"; exit 1
fi
base=
for copia in $(ls -1d /backup/base/*Z 2>/dev/null | sort); do
  # backup_manifest è l'ultimo file scritto da pg_basebackup: la sua ora è la fine della copia
  if [ -z "$obiettivo" ] || [ "$(stat -c %Y "$copia/backup_manifest")" -lt "$(date -u -d "$obiettivo" +%s)" ]; then base="$copia"; fi
done
[ -n "$base" ] || { echo "ERRORE: nessuna copia completa adatta" >&2; exit 1; }
if [ -n "$quale" ]; then basename "$base"; exit 0; fi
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
