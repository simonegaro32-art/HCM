"""Prova di cifratura e ruoli su PostgreSQL vero (W-SEC-014, CA-SEC-014-01; HCM-10 INF-009/010).

Eseguito dentro il container api dalla prova compose: `docker compose exec -T api python - < questo file`.
Usa il DSN del container (ruolo hcm_app, TLS verify-full). Stampa righe "PASS ..."; al primo errore esce con 1.
"""

from __future__ import annotations

import os
import socket
import sys
from urllib.parse import urlsplit

import psycopg

URL = os.environ["HCM_DATABASE_URL"]


def fallisci(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


def rifiutata(url: str) -> bool:
    try:
        psycopg.connect(url, connect_timeout=5).close()
    except psycopg.OperationalError:
        return True
    return False


with psycopg.connect(URL, connect_timeout=5) as conn:
    ssl = conn.execute("SELECT ssl, version FROM pg_stat_ssl WHERE pid = pg_backend_pid()").fetchone()
    if ssl is None or ssl[0] is not True or ssl[1] != "TLSv1.3":
        fallisci(f"connessione applicativa non cifrata con TLS 1.3 ({ssl})")
print("PASS: connessione API → PostgreSQL cifrata (TLS 1.3, certificato verificato)")

u = urlsplit(URL)
in_chiaro = URL.replace("sslmode=verify-full", "sslmode=disable")
if not rifiutata(in_chiaro):
    fallisci("connessione in chiaro accettata")
ip = socket.gethostbyname(u.hostname or "db")
nome_sbagliato = u._replace(netloc=f"{u.username}:{u.password}@{ip}:{u.port}").geturl()
if not rifiutata(nome_sbagliato):
    fallisci("certificato accettato per un nome diverso da quello del server")
print("PASS: connessione in chiaro e nome del server non corrispondente rifiutati")

with psycopg.connect(URL, connect_timeout=5) as conn:
    attr = conn.execute(
        "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user"
    ).fetchone()
    if attr != (False, False):
        fallisci(f"ruolo applicativo privilegiato {attr}")
    try:
        conn.execute("CREATE TABLE intrusa (id int)")
        fallisci("il ruolo applicativo può creare tabelle")
    except psycopg.errors.InsufficientPrivilege:
        conn.rollback()
    if conn.execute("SELECT count(*) FROM tec_allegato").fetchone() != (0,):
        fallisci("senza tenant il ruolo applicativo vede righe (RLS non applicata)")
print("PASS: ruolo applicativo senza superutente, BYPASSRLS e DDL; RLS applicata")
