#!/usr/bin/env bash
# Riporta il database a un istante e riapre solo se e sicuro farlo (W-SEC-013; HCM-10 INF-027; DEC-222; runbook docs/m11/Ripristino.md).
#   infrastructure/compose/ripristina.sh <file env> "<istante con il fuso>" --sostituisci   # errore nei dati
#   infrastructure/compose/ripristina.sh <file env> ultimo --sostituisci                     # perso il disco: fin dove arriva l'archivio
#   infrastructure/compose/ripristina.sh <file env> --riprendi                               # si era fermato: continua da dov'era
# Opzioni: --lascia-attivo <id> (una Direzione verificata di persona), --senza-elenco (non si legge che cosa e stato tolto: si sospendono
# tutti), --riapri (il database non rispondeva: conferma di riaprire sapendo che le ultime revoche possono mancare).
# `--sostituisci` perche i dati attuali del database vengono tolti: solo dopo aver ricostruito, a parte, lo stato piu recente da copia e
# WAL. Finche la procedura non finisce, <file env>.ripristino/ ricorda istante ed elenco degli accessi tolti (solo codici): ripartire da
# capo leggerebbe uno stato che li ha gia dimenticati. Se un passo fallisce gli accessi restano chiusi.
set -euo pipefail
env_file="$(realpath "$1")"; shift
cd "$(dirname "$0")"
memoria="$env_file.ripristino"
punto=; riprendi=; sostituisci=; senza_elenco=; riapri=; lascia=()
while [ $# -gt 0 ]; do
  case "$1" in
    --riprendi) riprendi=si ;;
    --sostituisci) sostituisci=si ;;
    --senza-elenco) senza_elenco=si ;;
    --riapri) riapri=si ;;
    --lascia-attivo) lascia+=(--lascia-attivo "${2:?--lascia-attivo vuole un id}"); shift ;;
    -*) echo "ERRORE: opzione sconosciuta: $1" >&2; exit 2 ;;
    *) punto="$1" ;;
  esac
  shift
done
dc() { docker compose -f compose.yaml --env-file "$env_file" "$@"; }
sql() { dc exec -T "$1" psql -v ON_ERROR_STOP=1 -U postgres -d hcm -tAc "$2"; }
progetto="$(dc config --format json | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])')"
fermati() { echo "ERRORE: $1. Gli accessi restano chiusi." >&2; exit 1; }
passo() { echo "[$(date -u +%H:%M:%S)] $1"; }
butta() { dc rm -sf "$1" >/dev/null; docker volume rm -f "${progetto}_$2" >/dev/null; }
strumento() { dc run --rm -T --no-deps "$@" </dev/null; }
fase() { [ -z "${1:-}" ] || { echo "$1" > "$memoria/fase.nuova"; mv "$memoria/fase.nuova" "$memoria/fase"; }; cat "$memoria/fase"; }
su() { # avvia un database ripristinato e aspetta che abbia finito di recuperare
  dc up -d --no-deps "$1"
  for _ in $(seq 1 7200); do
    if [ "$(sql "$1" 'select pg_is_in_recovery()' 2>/dev/null)" = f ]; then dc up -d --no-deps --wait "$1"; return; fi
    [ -n "$(dc ps -q --status running "$1")" ] || { dc logs --tail 20 "$1" >&2; fermati "$1 non riesce a recuperare"; }
    sleep 1
  done
  fermati "il recupero di $1 non finisce"
}
risponde() { dc exec -T db pg_isready -q -U postgres -d hcm 2>/dev/null; }
esame() { # ricostruisce a parte, fino all'istante indicato o all'ultimo registro
  butta db-esame pgdataesame
  strumento ripristino-esame "$@" || fermati "copia o archivio non utilizzabili: i dati attuali non sono stati toccati"
  su db-esame
}

if [ -n "$riprendi" ]; then
  [ -z "$punto" ] && [ -s "$memoria/fase" ] || { echo "ERRORE: niente da riprendere, oppure istante di troppo: --riprendi usa quello di prima" >&2; exit 2; }
else
  [ ! -e "$memoria/fase" ] || { echo "ERRORE: un ripristino si e fermato a meta: continuare con --riprendi. Ripartire da capo perderebbe l'elenco degli accessi tolti" >&2; exit 2; }
  [ -n "$sostituisci" ] || { echo "ERRORE: i dati attuali del database verranno tolti: confermare con --sostituisci" >&2; exit 2; }
  if [ "$punto" != ultimo ]; then
    [[ "$punto" =~ (Z|[+-][0-9]{2}(:?[0-9]{2})?)$ ]] || { echo "ERRORE: serve l'istante con il fuso, per esempio \"2027-01-02 15:00:00+01\", oppure ultimo" >&2; exit 2; }
    secondi="$(date -u -d "$punto" +%s)" || exit 2
    [ "$secondi" -le "$(date +%s)" ] || { echo "ERRORE: l'istante e nel futuro" >&2; exit 2; }
    [ "$secondi" -ge "$(($(date +%s) - 604800))" ] || echo "ATTENZIONE: istante di piu di sette giorni fa: i telefoni non hanno piu tutte le registrazioni da rimandare"
  fi
fi
passo "chiudo gli accessi"
dc stop api worker worker-urgente worker-statistiche metriche programmatore lettore

if [ -z "$riprendi" ]; then
  perso=
  if ! risponde && strumento --entrypoint test ripristino -s /var/lib/postgresql/data/PG_VERSION 2>/dev/null; then
    passo "il database e fermo ma il suo disco c'e: provo a riaccenderlo"
    dc up -d --no-deps db || true
    for _ in $(seq 1 120); do risponde && break; sleep 1; done
    if ! risponde; then
      dc stop db
      strumento salva-registro || fermati "il registro rimasto sul disco non entra nell'archivio: togliere i dati adesso lo perderebbe"
    fi
  fi
  if risponde; then
    passo "il database risponde: archivio anche l'ultimo file"
    segmento="$(sql db 'select pg_walfile_name(pg_switch_wal())')"
    archiviato=
    for _ in $(seq 1 60); do
      [[ ! "$(sql db 'select last_archived_wal from pg_stat_archiver')" < "$segmento" ]] && { archiviato=si; break; }
      sleep 1
    done
    [ -n "$archiviato" ] || fermati "l'ultimo file non arriva nell'archivio: togliere i dati adesso lo perderebbe"
  else
    perso=si
    echo "ATTENZIONE: il database non risponde: cio che non era ancora nell'archivio e perso"
  fi
  dc stop db

  passo "ricostruisco a parte lo stato piu recente"
  esame
  copia="$(strumento ripristino --quale)"
  ultimo="$(sql db-esame "select to_char(pg_last_xact_replay_timestamp() at time zone 'UTC', 'YYYY-MM-DD HH24:MI:SS.US') || '+00'")"
  # nessuna scrittura dopo la copia: i dati arrivano almeno al suo inizio
  [ -n "$ultimo" ] || ultimo="$(sed -E 's/^(....)(..)(..)T(..)(..)(..)Z$/\1-\2-\3 \4:\5:\6+00/' <<<"$copia")"
  rm -rf "$memoria"; (umask 077; mkdir "$memoria")
  if [ -z "$senza_elenco" ]; then
    (umask 077; strumento riconciliazione esporta > "$memoria/elenco") \
      || fermati "non si legge che cosa e stato tolto dopo il punto (con --senza-elenco si sospendono tutti gli account)"
  fi
  obiettivo=
  if [ "$punto" = ultimo ]; then
    punto="$ultimo"
  elif [ "$(sql db-esame "select timestamptz '$punto' < timestamptz '$ultimo'")" = t ]; then # altrimenti dopo il punto non c'e niente
    obiettivo="$punto"
    di_allora="$(strumento ripristino --quale "$punto")" || fermati "nessuna copia finita prima di quell'istante: i dati attuali non sono stati toccati"
    if [ "$di_allora" != "$copia" ]; then
      passo "l'istante viene prima dell'ultima copia: provo a parte anche quello"
      esame "$punto"
    fi
  fi
  butta db-esame pgdataesame
  echo "$punto" > "$memoria/punto"; echo "$obiettivo" > "$memoria/obiettivo"; echo "$perso" > "$memoria/perso"
  fase sostituzione >/dev/null
fi
punto="$(cat "$memoria/punto")"; obiettivo="$(cat "$memoria/obiettivo")"; perso="$(cat "$memoria/perso")"

if [ "$(fase)" = sostituzione ]; then
  passo "ripristino a: $punto"
  butta db pgdata
  strumento ripristino ${obiettivo:+"$obiettivo"}
  su db
  fase riconciliazione >/dev/null
fi
dc up -d --no-deps --wait db
for p in restore_command recovery_target_time recovery_target_action; do sql db "alter system reset $p" >/dev/null; done
sql db "select pg_reload_conf()" >/dev/null
passo "schema del programma"
strumento migrazioni
passo "riconciliazione"
argomenti=(--punto "$(date -u -d "$punto" +%Y-%m-%dT%H:%M:%S.%6N+00:00)" "${lascia[@]}")
if [ -s "$memoria/elenco" ]; then
  dc run --rm -T --no-deps riconciliazione riconcilia "${argomenti[@]}" < "$memoria/elenco"
else
  strumento riconciliazione riconcilia "${argomenti[@]}" --senza-elenco
fi || fermati "riconciliazione non riuscita: correggere e rilanciare con --riprendi"
strumento riconciliazione verifica || fermati "la verifica dice di non riaprire: correggere e rilanciare con --riprendi"
if [ -n "$perso" ] && [ -z "$riapri" ]; then
  echo "DA CONFERMARE: i dati arrivano a $punto. Sospensioni, revoche e cancellazioni fatte dopo mancano, e vanno rifatte appena riaperto."
  echo "Gli accessi sono ancora chiusi. Per riaprire: --riprendi --riapri"
  exit 4
fi
passo "riapro"
dc up -d api worker worker-urgente worker-statistiche metriche
rm -rf "$memoria"
passo "fatto: database tornato a $punto. Programmatore e lettore, se usati, si riavviano a parte"
