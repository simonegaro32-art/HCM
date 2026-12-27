"""I testi di un file Word o Excel, dal suo XML (W-CHT-020; DEC-187). Solo libreria standard: gira dentro `recinto.py`, mai nel processo
che ha le credenziali. Un `<!DOCTYPE` ferma la lettura: nessuna entita."""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import re
import zipfile
import zlib
from collections.abc import Callable
from xml.parsers import expat

VOCI = {
    "word": re.compile(
        r"^word/(document|header\d*|footer\d*|footnotes|endnotes|comments)\.xml$", re.IGNORECASE
    ),
    "excel": re.compile(
        r"^xl/(workbook|sharedstrings|worksheets/[^/]+|comments\d*|comments/[^/]+|threadedcomments/[^/]+)\.xml$",
        re.IGNORECASE,
    ),
}


class _Basta(Exception):
    """Testo sufficiente."""


class _Raccolta:
    def __init__(self, massimo: int) -> None:
        self.massimo = massimo
        self.pezzi: list[str] = []
        self.quanti = 0

    def __call__(self, testo: str) -> None:
        self.pezzi.append(testo)
        self.quanti += len(testo)
        if self.quanti > self.massimo:
            raise _Basta


def _rifiuta(*_: object) -> None:
    raise ValueError("DOCTYPE o entita")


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
        dentro = x in ("t", "text") or (x == "v" and not condivisa)

    def chiude(nome: str) -> None:
        nonlocal dentro
        dentro = False
        # dentro un paragrafo di Word una parola puo essere divisa in piu pezzi: si separa solo qui
        if nome.rpartition(":")[2] in ("p", "tab", "br", "si", "c", "tc", "comment", "threadedComment"):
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


def leggi(percorso: str, tipo: str, voce: int, totale: int, massimo: int) -> tuple[str, bool]:
    """Il testo, e vero se e solo una parte. `voce` e `totale`: byte di XML aperto al piu; `massimo`: caratteri. `ValueError` se non
    si legge nulla per un guasto."""
    voci, raccolta = VOCI[tipo], _Raccolta(massimo)
    parziale, residuo = False, totale
    try:
        with zipfile.ZipFile(percorso) as z:
            # prima i testi, poi le celle: i numeri di un foglio grande non devono occupare tutto il posto
            scelte = [x for x in z.infolist() if voci.match(x.filename)]
            for info in sorted(scelte, key=lambda x: "worksheets/" in x.filename.lower()):
                p, letti = _lettore_xml(raccolta), 0
                with z.open(info) as f:
                    while blocco := f.read(64 * 1024):
                        letti += len(blocco)
                        if letti > min(voce, residuo):
                            parziale = True
                            break
                        p.Parse(blocco, False)
                    else:
                        p.Parse(b"", True)
                residuo -= letti
    except _Basta:
        parziale = True
    except (zipfile.BadZipFile, EOFError, NotImplementedError, LookupError, RuntimeError, ValueError, zlib.error, expat.ExpatError) as exc:  # fmt: skip
        if not raccolta.quanti:
            raise ValueError("non leggibile") from exc
        parziale = True
    return "".join(raccolta.pezzi), parziale
