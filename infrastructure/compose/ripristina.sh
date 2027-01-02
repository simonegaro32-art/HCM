#!/usr/bin/env bash
# Riporta il database a un istante e riapre solo se e sicuro farlo (W-SEC-013; HCM-10 INF-027; DEC-222; runbook docs/m11/Ripristino.md).
#   infrastructure/compose/ripristina.sh <file env> "<istante con il fuso>" --sostituisci [--senza-elenco] [--lascia-attivo <id>]...
#   infrastructure/compose/ripristina.sh <file env> ultimo --sostituisci        # perso il disco: fin dove arriva l'archivio
#   ... "<istante>" --riprendi <elenco>   # la riconciliazione si e fermata: si rifa da li, senza ripristinare di nuovo
# `--sostituisci` perche i dati attuali del database vengono tolti. Succede solo dopo aver ricostruito, a parte, lo stato piu recente da
# copia e WAL: e la prova che niente di cio che si toglie manca dall'archivio. Se un passo fallisce gli accessi restano chiusi.
set -euo pipefail
cd "$(dirname "$0")"
env_file="$1"; punto="$2"; shift 2
sostituisci=; senza_elenco=; elenco=; ultimo=; lascia=()
while [ $# -gt 0 ]; do
  case "$1" in
    --sostituisci) sostituisci=si ;;
    --senza-elenco) senza_elenco=si ;;
    --riprendi) elenco="$2"; shift ;;
    --lascia-attivo) lascia+=(--lascia-attivo "$2"); shift ;;
    *) echo "opzione sconosciuta: $1" >&2; exit 2 ;;
  esac
  shift
done
dc() { docker compose -f compose.yaml --env-file "$env_file" "$@"; }
sql() { dc exec -T "$1" psql -U postgres -d hcm -tAc "$2"; }
progetto="$(dc config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])')"
fermati() { echo "ERRORE: $1. Gli accessi restano chiusi." >&2; exit 1; }
su() { # avvia un database ripristinato e aspetta che abbia finito di recuperare
  dc up -d --no-deps "$1"
  for _ in $(seq 1 7200); do
    if [ "$(sql "$1" 'select pg_is_in_recovery()' 2>/dev/null)" = f ]; then dc up -d --no-deps --wait "$1"; return; fi
    sleep 1
  done
  fermati "il recupero di $1 non finisce"
}
butta() { dc rm -sf "$1" >/dev/null; docker volume rm -f "${progetto}_$2" >/dev/null; }
passo() { echo "[$(date -u +%H:%M:%S)] $1"; }

if [ -n "$elenco" ]; then
  [ "$punto" != ultimo ] && [ -s "$elenco" ] || { echo "ERRORE: con --riprendi servono l'istante del ripristino e il suo elenco" >&2; exit 2; }
else
  [ -n "$sostituisci" ] || { echo "ERRORE: i dati attuali del database verranno tolti: confermare con --sostituisci" >&2; exit 2; }
  if [ "$punto" != ultimo ]; then
    [[ "$punto" =~ (Z|[+-][0-9]{2}(:?[0-9]{2})?)$ ]] || { echo "ERRORE: l'istante deve avere il fuso, per esempio 2027-01-02 15:00:00+01" >&2; exit 2; }
    [ "$(date -u -d "$punto" +%s)" -le "$(date +%s)" ] || { echo "ERRORE: l'istante e nel futuro" >&2; exit 2; }
  fi
  passo "chiudo gli accessi"
  dc stop api worker worker-urgente worker-statistiche metriche programmatore lettore
  if dc exec -T db pg_isready -q -U postgres 2>/dev/null; then
    passo "il database risponde: archivio anche l'ultimo file"
    segmento="$(sql db 'select pg_walfile_name(pg_switch_wal())')"
    archiviato=
    for _ in $(seq 1 60); do
      [[ ! "$(sql db 'select last_archived_wal from pg_stat_archiver')" < "$segmento" ]] && { archiviato=si; break; }
      sleep 1
    done
    [ -n "$archiviato" ] || fermati "l'ultimo file non arriva nell'archivio: togliere i dati adesso lo perderebbe"
  else
    echo "ATTENZIONE: il database non risponde: cio che non era ancora nell'archivio e perso"
  fi
  dc stop db
  if [ "$punto" != ultimo ]; then
    passo "ricostruisco a parte lo stato piu recente"
    butta db-esame pgdataesame
    dc run --rm --no-deps ripristino-esame || fermati "copia o archivio non utilizzabili"
    su db-esame
    if [ -z "$senza_elenco" ]; then
      elenco="$(umask 077; mktemp "${TMPDIR:-/tmp}/hcm-ripristino.XXXXXX")"
      dc run --rm -T --no-deps riconciliazione esporta > "$elenco" </dev/null \
        || fermati "non si legge che cosa e stato tolto dopo il punto (con --senza-elenco si prosegue, e va rifatto a mano)"
      passo "elenco degli accessi tolti: $elenco (solo codici; da cancellare a lavoro finito)"
    fi
    butta db-esame pgdataesame
  fi
  passo "ripristino a: $punto"
  butta db pgdata
  if [ "$punto" = ultimo ]; then dc run --rm --no-deps ripristino; else dc run --rm --no-deps ripristino "$punto"; fi
  su db
  # si legge subito: un riavvio del database lo dimentica
  ultimo="$(sql db "select to_char(pg_last_xact_replay_timestamp() at time zone 'UTC', 'YYYY-MM-DD HH24:MI:SS.US') || '+00'")"
fi
for p in restore_command recovery_target_time recovery_target_action; do sql db "alter system reset $p" >/dev/null; done
sql db "select pg_reload_conf()" >/dev/null
passo "schema del programma"
dc run --rm --no-deps migrazioni
if [ "$punto" = ultimo ]; then
  elenco="$(umask 077; mktemp "${TMPDIR:-/tmp}/hcm-ripristino.XXXXXX")" # lo stato piu recente e questo
  dc run --rm -T --no-deps riconciliazione esporta > "$elenco" </dev/null || fermati "elenco non leggibile"
  [ -n "$ultimo" ] || fermati "non si sa fin dove arrivano i dati: rilanciare con un istante prudente e --riprendi $elenco"
  punto="$ultimo"
  echo "ATTENZIONE: l'archivio arriva a $punto. Gli accessi tolti dopo quel momento vanno tolti di nuovo a mano"
fi
passo "riconciliazione"
argomenti=(--punto "$(date -u -d "$punto" +%Y-%m-%dT%H:%M:%S.%6N+00:00)" "${lascia[@]}")
if [ -n "$senza_elenco" ]; then
  dc run --rm -T --no-deps riconciliazione riconcilia "${argomenti[@]}" --senza-elenco </dev/null || fermati "riconciliazione non riuscita"
else
  dc run --rm -T --no-deps riconciliazione riconcilia "${argomenti[@]}" < "$elenco" \
    || fermati "riconciliazione non riuscita: correggere e rilanciare con l'istante \"$punto\" e --riprendi $elenco"
fi
dc run --rm -T --no-deps riconciliazione verifica </dev/null || fermati "la verifica dice di non riaprire"
passo "riapro"
dc up -d api worker worker-urgente worker-statistiche metriche
passo "fatto. Programmatore e lettore, se usati, si riavviano a parte"
