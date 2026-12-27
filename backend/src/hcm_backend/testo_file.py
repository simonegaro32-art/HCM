"""Il testo dentro un file allegato, per poterlo cercare (W-CHT-020, REQ-CHT-020, SEC-POL-026; DEC-187, DEC-188; DoR M09 §8).

- PDF: il testo che contiene; le pagine senza testo sono scansioni e si leggono come immagini (OCR, Tesseract in italiano).
- Foto: OCR. Una foto senza parole da un testo vuoto, non un errore.
- Word ed Excel: solo l'XML dei testi, con la libreria standard; un `<!DOCTYPE` ferma la lettura (nessuna entita).
- Il file arriva da un utente. PDF e immagini li aprono programmi separati, uno per volta, senza le credenziali del processo, con limiti
  di memoria, tempo, processore e dimensione dell'uscita (`prlimit`). Se uno cade, cade solo quella lettura.
- La lettura delle scansioni sbaglia: serve a ritrovare un file, mai a sapere che cosa c'e scritto. Il testo non esce dal database.

Gira solo nel processo lettore (`lettura_file.py`), mai nell'API.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import io
import re
import shutil
import subprocess
import tempfile
import time
import unicodedata
import zipfile
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Literal, NamedTuple
from xml.parsers import expat

from hcm_backend import formati_file as ff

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

_WORD = re.compile(r"^word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$", re.IGNORECASE)
_EXCEL = re.compile(r"^xl/(workbook|sharedstrings|worksheets/[^/]+)\.xml$", re.IGNORECASE)


class StrumentoMancante(RuntimeError):
    """Manca un programma: e un guasto del lettore, non del file."""


class NonLeggibile(Exception):
    """Protetto da password, danneggiato o troppo pesante."""


class Letto(NamedTuple):
    testo: str
    esito: Esito


def verifica_strumenti() -> None:
    for nome in STRUMENTI:
        if shutil.which(nome) is None:
            raise StrumentoMancante(nome)


def _segni(testo: str) -> int:
    return sum(c.isalnum() for c in testo)


def pulito(testo: str) -> tuple[str, bool]:
    """Senza caratteri di controllo, spazi ripetuti e oltre il limite; vero se si e tagliato."""
    t = " ".join("".join(" " if unicodedata.category(c) in ("Cc", "Cs", "Cf") else c for c in testo).split())
    return t[:TESTO_MASSIMO].rstrip(), len(t) > TESTO_MASSIMO


# --- Programmi separati ----------------------------------------------------------------------------------------------


def _lancia(cartella: Path, *comando: str) -> bool:
    """Vero se il programma ha finito bene. Uscita e messaggi non si guardano e non si registrano: contengono il documento."""
    limiti = (
        "prlimit", f"--as={MEMORIA}", f"--cpu={TEMPO_PASSO_S}", f"--fsize={USCITA}", "--core=0", "--nofile=64", "--",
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
        return False
    if r.returncode == 127:
        raise StrumentoMancante(comando[0])
    return r.returncode == 0


def _uscita(percorso: Path) -> str:
    return percorso.read_text(encoding="utf-8", errors="replace") if percorso.is_file() else ""


def _ocr(cartella: Path, immagine: str) -> str | None:
    """`--psm 1`: riconosce anche una pagina fotografata di traverso."""
    if not _lancia(cartella, "tesseract", immagine, "ocr", "-l", "ita", "--psm", "1"):
        return None
    testo = _uscita(cartella / "ocr.txt")
    (cartella / "ocr.txt").unlink(missing_ok=True)
    return testo


def _pdf(cartella: Path, finisce: float) -> tuple[str, bool]:
    intero = _lancia(cartella, "pdftotext", "-enc", "UTF-8", "-l", str(PAGINE + 1), "file", "testo.txt")
    grezzo = _uscita(cartella / "testo.txt")
    if not intero and not _segni(grezzo):
        raise NonLeggibile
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
        fatto = _lancia(
            cartella, "pdftoppm", "-gray", "-scale-to", str(LATO), "-f", numero, "-l", numero, "-singlefile", "file", "pagina",
        )  # fmt: skip
        testo = _ocr(cartella, "pagina.pgm") if fatto else None
        (cartella / "pagina.pgm").unlink(missing_ok=True)
        if testo is not None:
            pagine[n] += "\n" + testo
            lette += 1
    if scansioni and not lette and not any(_segni(p) for p in pagine):
        raise NonLeggibile
    return "\n".join(pagine), parziale or lette < len(scansioni)


# --- Word ed Excel ---------------------------------------------------------------------------------------------------


class _Basta(Exception):
    """Testo sufficiente."""


class _Raccolta:
    def __init__(self) -> None:
        self.pezzi: list[str] = []
        self.quanti = 0

    def __call__(self, testo: str) -> None:
        self.pezzi.append(testo)
        self.quanti += len(testo)
        if self.quanti > 4 * TESTO_MASSIMO:
            raise _Basta


def _rifiuta(*_: object) -> None:
    raise NonLeggibile


def _lettore_xml(raccogli: Callable[[str], None]) -> expat.XMLParserType:
    """Testi di Word (`w:t`) e di Excel (`t`; `v` se non e il numero di una stringa condivisa; nomi dei fogli)."""
    dentro = False
    condivisa = False

    def apre(nome: str, attributi: dict[str, str]) -> None:
        nonlocal dentro, condivisa
        x = nome.rpartition(":")[2]
        if x == "c":
            condivisa = attributi.get("t") == "s"
        elif x == "sheet":
            raccogli(attributi.get("name", "") + "\n")
        dentro = x == "t" or (x == "v" and not condivisa)

    def chiude(nome: str) -> None:
        nonlocal dentro
        dentro = False
        # dentro un paragrafo di Word una parola puo essere divisa in piu pezzi: si separa solo qui
        if nome.rpartition(":")[2] in ("p", "tab", "br", "si", "c", "tc"):
            raccogli("\n")

    def testo(dati: str) -> None:
        if dentro:
            raccogli(dati)

    p = expat.ParserCreate()
    p.buffer_text = True
    p.StartDoctypeDeclHandler = _rifiuta
    p.EntityDeclHandler = _rifiuta
    p.StartElementHandler, p.EndElementHandler, p.CharacterDataHandler = apre, chiude, testo
    return p


def _office(dati: bytes, voci: re.Pattern[str], finisce: float) -> tuple[str, bool]:
    raccolta = _Raccolta()
    parziale, residuo = False, XML_TOTALE
    try:
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            for info in z.infolist():
                if voci.match(info.filename) is None:
                    continue
                p, letti = _lettore_xml(raccolta), 0
                with z.open(info) as f:
                    while blocco := f.read(64 * 1024):
                        letti += len(blocco)
                        if letti > min(XML_VOCE, residuo) or time.monotonic() > finisce:
                            parziale = True
                            break
                        p.Parse(blocco, False)
                    else:
                        p.Parse(b"", True)
                residuo -= letti
    except _Basta:
        parziale = True
    except (zipfile.BadZipFile, EOFError, OSError, NotImplementedError, RuntimeError, ValueError, zlib.error, expat.ExpatError) as exc:  # fmt: skip
        if not raccolta.quanti:
            raise NonLeggibile from exc
        parziale = True
    return "".join(raccolta.pezzi), parziale


def leggi(tipo: str, dati: bytes) -> Letto:
    """Non solleva per un file guasto: lo dice l'esito. `StrumentoMancante` se il guasto e nostro."""
    finisce = time.monotonic() + TEMPO_FILE_S
    try:
        if tipo == ff.WORD:
            grezzo, parziale = _office(dati, _WORD, finisce)
        elif tipo == ff.EXCEL:
            grezzo, parziale = _office(dati, _EXCEL, finisce)
        elif tipo in (ff.PDF, ff.JPEG, ff.PNG):
            with tempfile.TemporaryDirectory(prefix="hcm-testo-") as nome:
                cartella = Path(nome)
                (cartella / "file").write_bytes(dati)
                if tipo == ff.PDF:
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
