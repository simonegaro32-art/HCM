#!/bin/sh
# Preparazione dev/CI: certificati TLS di PostgreSQL (W-SEC-014; HCM-10 INF-009) e permessi dei volumi di backup. Eseguito una volta dal servizio
# one-shot "certificati" con l'immagine postgres (contiene openssl). Una CA locale firma il certificato del
# server (nome "db"); la chiave della CA viene cancellata subito dopo: nessun altro certificato potrà
# essere firmato. Il server riceve chiave e certificato (volume tls), le applicazioni solo il certificato
# della CA (volume tlsca) per verificare il server (sslmode=verify-full). In staging/produzione certificati
# e rotazione li gestisce il provider (residuo, TBD-25).
set -eu
# Cartelle dei backup (W-SEC-013): archivio WAL scritto da PostgreSQL (999), copie complete dal servizio
# backup (999), copie degli allegati dal servizio backup-oggetti (10001, utente dell'immagine backend).
chown 999:999 /wal /backup && chmod 700 /wal /backup
chown 10001:10001 /backup-oggetti && chmod 700 /backup-oggetti
if [ -s /tls/server.key ] && [ -s /tlsca/ca.crt ]; then
  echo "certificati già presenti"; exit 0
fi
lavoro="$(mktemp -d)"
cd "$lavoro"
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -days 825 \
  -subj "/CN=hcm-ca-locale" -keyout ca.key -out ca.crt 2>/dev/null
openssl req -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -subj "/CN=db" \
  -keyout server.key -out server.csr 2>/dev/null
printf 'subjectAltName=DNS:db\nextendedKeyUsage=serverAuth\n' > ext.cnf
openssl x509 -req -in server.csr -CA ca.crt -CAkey ca.key -CAcreateserial -days 825 \
  -extfile ext.cnf -out server.crt 2>/dev/null
install -m 600 -o 999 -g 999 server.key /tls/server.key   # 999 = utente postgres dell'immagine
install -m 644 -o 999 -g 999 server.crt /tls/server.crt
install -m 644 ca.crt /tlsca/ca.crt
cd / && rm -rf "$lavoro"   # la chiave della CA non sopravvive
echo "certificati creati"
