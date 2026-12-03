"""Prova allegati con SeaweedFS e ClamAV veri (W-ARC-010, CA-ARC-010-01; ARCH-VAL-015).

Eseguito dentro il container api dalla prova compose: `docker compose exec -T api python - < questo file`.
Usa la configurazione del container (variabili d'ambiente), dati sintetici e l'azienda sintetica registrata dalla
prova compose (HCM_SMOKE_TENANT, registro aziende della migrazione 0006).
Stampa righe "PASS ..." e le URL di download da verificare via HTTP ("VALIDO <url>", ...).
"""

from __future__ import annotations

import os
import sys
import time
import uuid
from urllib.parse import urlencode

from hcm_backend import allegati as al
from hcm_backend.config import Settings

EICAR = ("X5O!P%@AP[4\\PZX54(P^)7CC)7}$" + "EICAR-STANDARD-ANTIVIRUS-" + "TEST-FILE!$H+H*").encode()
PDF = b"%PDF-1.7\n% documento sintetico di prova\n"


def fallisci(msg: str) -> None:
    print(f"FAIL: {msg}")
    sys.exit(1)


settings = Settings.from_env()
assert settings.database_url
# Migrazioni già eseguite dal servizio "migrazioni" (ruolo proprietario): il runtime non può farle.
servizio = settings.servizio_allegati()
if servizio is None:
    fallisci("allegati non configurati nel container")
assert servizio is not None
archivio = servizio.archivio
assert isinstance(archivio, al.ArchivioS3)
for _ in range(60):  # SeaweedFS in avvio
    try:
        archivio.assicura_bucket()
        break
    except Exception:
        time.sleep(2)
else:
    fallisci("storage S3 non raggiungibile")

tenant = uuid.UUID(os.environ["HCM_SMOKE_TENANT"])
buono = servizio.carica(tenant, "application/pdf", PDF)
cattivo = servizio.carica(tenant, "text/plain", EICAR)
testo = servizio.carica(tenant, "text/plain", "verbale sintetico da rimuovere".encode())
stati: dict[uuid.UUID, str] = {}
for _ in range(90):  # ClamAV carica le firme in 30-60 s: intanto i file restano in quarantena
    stati = {a: servizio.scansiona(tenant, a) for a in (buono, cattivo, testo)}
    if "in_quarantena" not in stati.values():
        break
    time.sleep(2)
if stati != {buono: "pulito", cattivo: "infetto", testo: "pulito"}:
    fallisci(f"stati inattesi {sorted(stati.values())}")
print("PASS: file pulito pubblicato, file EICAR rilevato da ClamAV e trattenuto")

nomi = {o["Key"] for o in archivio.client.list_objects_v2(Bucket=al.QUARANTENA).get("Contents", [])}
pubblicati = {o["Key"] for o in archivio.client.list_objects_v2(Bucket=al.ALLEGATI).get("Contents", [])}
if f"{tenant}/{cattivo}" not in nomi or f"{tenant}/{cattivo}" in pubblicati:
    fallisci("il file infetto non è (solo) nel bucket di quarantena")
print("PASS: file infetto solo nel bucket di quarantena")

if servizio.cerca(tenant, "sintetico") != [testo]:
    fallisci("indice di ricerca")
link_testo = servizio.link(tenant, testo)
servizio.rimuovi(tenant, testo)
if servizio.cerca(tenant, "sintetico") != [] or f"{tenant}/{testo}" in {
    o["Key"] for o in archivio.client.list_objects_v2(Bucket=al.ALLEGATI).get("Contents", [])
}:
    fallisci("rimozione coordinata incompleta")
print("PASS: rimozione coordinata di indice e storage")


def url(allegato: uuid.UUID, query: dict[str, str]) -> str:
    return f"/api/v1/allegati/{allegato}/contenuto?{urlencode(query)}"


valido = servizio.link(tenant, buono)
print("VALIDO", url(buono, valido.query()))
print("SCADUTO", url(buono, servizio.link(tenant, buono, durata=-5).query()))
print("ALTERATO", url(buono, {**valido.query(), "scade": str(valido.scade + 3600)}))
print("INFETTO", url(cattivo, servizio.link(tenant, cattivo).query()))
print("RIMOSSO", url(testo, link_testo.query()))
