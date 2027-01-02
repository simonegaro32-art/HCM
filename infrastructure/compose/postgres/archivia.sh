#!/bin/sh
# Archivia un file WAL (W-SEC-013; HCM-10 INF-025): `archive_command` di PostgreSQL, con il percorso e il nome del file.
# Il file compare nell'archivio solo intero: prima una copia a parte, poi il nome vero. Senza, un guasto a meta copia lascerebbe un file
# tronco, e l'archivio resterebbe fermo per sempre perche quel nome c'e gia. Uno gia presente va bene solo se e identico: PostgreSQL puo
# ripetere un file gia archiviato, e uno diverso non si sovrascrive mai.
set -eu
archivio="${HCM_WAL:-/wal}"
if [ -e "$archivio/$2" ]; then
  cmp -s "$1" "$archivio/$2"
  exit
fi
cp "$1" "$archivio/.$2.parziale"
sync "$archivio/.$2.parziale"
mv "$archivio/.$2.parziale" "$archivio/$2"
