"""Il testo dentro un file allegato, per poterlo cercare (W-CHT-020, REQ-CHT-020, SEC-POL-026; DEC-187, DEC-188; DoR M09 §8).

- PDF: il testo che contiene; le pagine senza testo sono scansioni e si leggono come immagini (OCR, Tesseract in italiano).
- Foto: OCR. Una foto senza parole da un testo vuoto, non un errore.
- Word ed Excel: solo l'XML dei testi (`testo_office.py`).
- Il file arriva da un utente. Lo aprono programmi separati, uno per volta, senza le credenziali del processo e senza rete (`recinto.py`),
  con limiti di memoria, tempo, processore e dimensione dell'uscita (`prlimit`). Se uno cade, cade solo quella lettura.
- La lettura delle scansioni sbaglia: serve a ritrovare un file, mai a sapere che cosa c'e scritto. Il testo non esce dal database.

Gira solo nel processo lettore (`lettura_file.py`), mai nell'API.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from functools import cache
from pathlib import Path
from typing import Literal, NamedTuple

from hcm_backend import formati_file as ff
from hcm_backend import recinto

Esito = Literal["completo", "parziale", "vuoto", "non_leggibile"]
STRUMENTI = ("prlimit", "pdftotext", "pdftoppm", "tesseract")
# VALORI PROVVISORI (TBD-23)
TESTO_MASSIMO = 150_000  # caratteri, circa 50 pagine fitte
PAGINE = 200  # di un PDF, per il testo che contiene
PAGINE_OCR = 20  # di un PDF, da leggere come immagini
LATO = 2800  # pixel del lato lungo di una pagina da leggere: circa 240 punti per pollice su un A4
TEMPO_FILE_S = 300.0
TEMPO_PASSO_S = 60
MEMORIA = 1024 * 1024 * 1024
USCITA = 32 * 1024 * 1024
XML_VOCE = 20 * 1024 * 1024
XML_TOTALE = 60 * 1024 * 1024
POCHE = 16  # lettere o cifre: sotto, la pagina e una scansione (o vuota)


class StrumentoMancante(RuntimeError):
    """Manca un programma: e un guasto del lettore, non del file."""


class NonLeggibile(Exception):
    """Protetto da password, danneggiato o troppo pesante."""


class Interrotto(Exception):
    """Il programma e caduto o ci ha messo troppo: puo essere il file, puo essere un momento difficile del lettore. Si riprova."""


class Letto(NamedTuple):
    testo: str
    esito: Esito


def verifica_strumenti() -> None:
    for nome in STRUMENTI:
        if shutil.which(nome) is None:
            raise StrumentoMancante(nome)
    if not {"ita", "osd"} <= _lingue():
        raise StrumentoMancante("tesseract: ita, osd")
    with tempfile.TemporaryDirectory(prefix="hcm-testo-") as nome:
        if not _lancia(Path(nome), "true"):
            raise StrumentoMancante("recinto")


@cache
def _lingue() -> frozenset[str]:
    r = subprocess.run(["tesseract", "--list-langs"], capture_output=True, text=True, check=False, timeout=30)  # noqa: S607 - comando costante
    return frozenset(r.stdout.split())


def _segni(testo: str) -> int:
    return sum(c.isalnum() for c in testo)


def pulito(testo: str) -> tuple[str, bool]:
    """Senza caratteri di controllo, spazi ripetuti e oltre il limite; vero se si e tagliato."""
    t = " ".join("".join(" " if unicodedata.category(c) in ("Cc", "Cs", "Cf") else c for c in testo).split())
    return t[:TESTO_MASSIMO].rstrip(), len(t) > TESTO_MASSIMO


# --- Programmi separati ----------------------------------------------------------------------------------------------


def _esegui(cartella: Path, *comando: str) -> int:
    """Come e finito il programma; `Interrotto` se e caduto o ci ha messo troppo. Uscita e messaggi non si guardano e non si registrano: contengono il documento."""
    limiti = (
        "prlimit", f"--as={MEMORIA}", f"--cpu={TEMPO_PASSO_S}", f"--fsize={USCITA}", "--core=0", "--nofile=64", "--",
        sys.executable, "-I", "-S", recinto.__file__,
    )  # fmt: skip
    try:
        r = subprocess.run(  # noqa: S603 - argomenti costanti e nomi di file nostri, nessuna shell
            [*limiti, *comando], cwd=cartella, timeout=TEMPO_PASSO_S, check=False,
            env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C.UTF-8", "HOME": str(cartella), "TMPDIR": str(cartella), "OMP_THREAD_LIMIT": "1"},
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )  # fmt: skip
    except FileNotFoundError as exc:
        raise StrumentoMancante("prlimit") from exc
    except subprocess.TimeoutExpired:
        raise Interrotto(f"{comando[0]}: tempo") from None
    if r.returncode == recinto.SENZA_RECINTO:
        raise StrumentoMancante("recinto")
    if r.returncode == recinto.MANCA:
        raise StrumentoMancante(comando[0])
    if r.returncode < 0 or r.returncode == recinto.GUASTO:
        raise Interrotto(f"{comando[0]}: {r.returncode}")
    return r.returncode


def _lancia(cartella: Path, *comando: str) -> bool:
    try:
        return _esegui(cartella, *comando) == 0
    except Interrotto:
        return False


def _uscita(percorso: Path) -> str:
    return percorso.read_text(encoding="utf-8", errors="replace") if percorso.is_file() else ""


def _ocr(cartella: Path, immagine: str) -> str | None:
    """`--psm 1`: riconosce anche una pagina fotografata di traverso."""
    if _esegui(cartella, "tesseract", immagine, "ocr", "-l", "ita", "--psm", "1") != 0:
        return None
    testo = _uscita(cartella / "ocr.txt")
    (cartella / "ocr.txt").unlink(missing_ok=True)
    return testo


def _pdf(cartella: Path, finisce: float) -> tuple[str, bool]:
    caduto: Interrotto | None = None
    intero = False
    try:
        intero = (
            _esegui(cartella, "pdftotext", "-enc", "UTF-8", "-l", str(PAGINE + 1), "file", "testo.txt") == 0
        )
    except Interrotto as exc:
        caduto = exc
    grezzo = _uscita(cartella / "testo.txt")
    if not intero and not _segni(grezzo):
        raise caduto or NonLeggibile
    pagine = grezzo.split("\f")
    if pagine and not pagine[-1].strip():
        pagine.pop()  # ogni pagina finisce con un salto
    parziale = not intero or len(pagine) > PAGINE
    pagine = pagine[:PAGINE]
    scansioni = [n for n, p in enumerate(pagine) if _segni(p) < POCHE]
    lette = 0
    for n in scansioni[:PAGINE_OCR]:
        if time.monotonic() > finisce:
            break
        numero = str(n + 1)
        testo = None
        try:
            fatto = _esegui(
                cartella, "pdftoppm", "-gray", "-scale-to", str(LATO), "-f", numero, "-l", numero, "-singlefile", "file", "pagina",
            )  # fmt: skip
            testo = _ocr(cartella, "pagina.pgm") if fatto == 0 else None
        except Interrotto as exc:  # le altre pagine si leggono lo stesso
            caduto = exc
        (cartella / "pagina.pgm").unlink(missing_ok=True)
        if testo is not None:
            pagine[n] += "\n" + testo
            lette += 1
    if scansioni and not lette and not any(_segni(p) for p in pagine):
        raise caduto or NonLeggibile
    return "\n".join(pagine), parziale or lette < len(scansioni)


# --- Word ed Excel ---------------------------------------------------------------------------------------------------


def _office(cartella: Path, tipo: str) -> tuple[str, bool]:
    codice = _esegui(cartella, recinto.OFFICE, tipo, str(XML_VOCE), str(XML_TOTALE), str(4 * TESTO_MASSIMO))
    if codice == recinto.NON_LEGGIBILE:
        raise NonLeggibile
    if codice not in (0, recinto.PARZIALE):  # per esempio Python che non parte
        raise Interrotto(f"office: {codice}")
    return _uscita(cartella / "testo.txt"), codice != 0


def leggi(tipo: str, dati: bytes) -> Letto:
    """Un file guasto lo dice l'esito. `Interrotto`: si riprova. `StrumentoMancante`: il guasto e nostro."""
    finisce = time.monotonic() + TEMPO_FILE_S
    try:
        if tipo in (ff.PDF, ff.JPEG, ff.PNG, ff.WORD, ff.EXCEL):
            with tempfile.TemporaryDirectory(prefix="hcm-testo-") as nome:
                cartella = Path(nome)
                (cartella / "file").write_bytes(dati)
                if tipo in (ff.WORD, ff.EXCEL):
                    grezzo, parziale = _office(cartella, "word" if tipo == ff.WORD else "excel")
                elif tipo == ff.PDF:
                    grezzo, parziale = _pdf(cartella, finisce)
                else:
                    letto = _ocr(cartella, "file")
                    if letto is None:
                        raise NonLeggibile
                    grezzo, parziale = letto, False
        else:
            raise NonLeggibile
    except NonLeggibile:
        return Letto("", "non_leggibile")
    testo, tagliato = pulito(grezzo)
    if not _segni(testo):
        return Letto("", "non_leggibile" if parziale else "vuoto")
    return Letto(testo, "parziale" if parziale or tagliato else "completo")
