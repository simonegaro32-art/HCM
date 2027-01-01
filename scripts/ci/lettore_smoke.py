"""Il lettore con poppler e Tesseract della sua immagine (W-CHT-020, CA-CHT-020-01; DEC-188).

Eseguito dentro il container lettore dalla prova compose: `docker compose run -T lettore python - < questo file`, con i file sintetici dei
test montati in /prova. Stampa "PASS ..." oppure esce con un errore.
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, "/prova")

from file_di_prova import SCANSIONE, pdf, word  # noqa: E402

from hcm_backend import formati_file as ff  # noqa: E402
from hcm_backend import lettura_file, testo_file  # noqa: E402

testo_file.verifica_strumenti()
lettura_file._proteggi_ambiente()
CASI = {
    "PDF con testo": (ff.PDF, pdf(b"Il deambulatore si ritira in sede"), "deambulatore"),
    "PDF scansionato": (ff.PDF, pdf(None), "Lambrate"),
    "Word": (ff.WORD, word("Consegna del deambulatore"), "deambulatore"),
    "foto": (ff.PNG, SCANSIONE, "Lambrate"),
}
for nome, (tipo, dati, attesa) in CASI.items():
    letto = testo_file.leggi(tipo, dati)
    if letto.esito != "completo" or attesa not in letto.testo:
        sys.exit(f"FAIL: {nome}: {letto}")
CHIAMA = "import socket; socket.create_connection(('storage', 8333), 5)"
with tempfile.TemporaryDirectory() as cartella:
    if subprocess.run([sys.executable, "-c", CHIAMA], check=False).returncode != 0:
        sys.exit("FAIL: l'archivio dei file non risponde al lettore")
    if testo_file._lancia(Path(cartella), sys.executable, "-c", CHIAMA):
        sys.exit("FAIL: un programma che apre i file raggiunge l'archivio")
print("PASS: letti un PDF con testo, un PDF scansionato, un Word e una foto; chi li apre non ha la rete")
