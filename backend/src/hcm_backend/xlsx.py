"""Lettore e scrittore minimi di file `.xlsx` (W-STA-003; DoR M05 punto 5, DEC-78).

Nessuna dipendenza esterna: un `.xlsx` e uno ZIP di XML (Office Open XML, ECMA-376). Si legge SOLO il primo
foglio, come tabella di valori; niente stili, niente formule valutate, niente macro.

Difese (il file arriva da un utente e si legge nella richiesta, in memoria):
- dimensione compressa limitata dal chiamante; qui: numero di voci dello ZIP, dimensione decompressa di
  ogni voce e del totale, rapporto di compressione (anti zip-bomb), lettura a blocchi con tetto rigido
  (non ci si fida delle dimensioni dichiarate nell'indice dello ZIP);
- XML senza `<!DOCTYPE` (niente entita, ne interne ne esterne: si rifiuta prima di analizzare);
- file con macro (`vbaProject.bin` o tipo `macroEnabled`) rifiutati: un `.xlsm` rinominato non passa;
- una cella con formula (`<f>`) non si legge mai come valore: si segnala con `FORMULA`, cosi il chiamante
  rifiuta la riga (la formula non si valuta e il valore in cache potrebbe non essere quello atteso);
- righe e colonne limitate.

Errori con codice fisso (`XlsxNonValido.codice`): `file_non_xlsx`, `file_danneggiato`, `file_con_macro`,
`file_troppo_grande`, `troppe_righe`.
"""

from __future__ import annotations

import io
import re
import zipfile
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from xml.etree import ElementTree as ET
from xml.parsers import expat

TIPO_XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MAX_VOCI = 200
MAX_VOCE = 16 * 1024 * 1024
MAX_TOTALE = 40 * 1024 * 1024
MAX_RAPPORTO = 200
MAX_COLONNE = 64

E_NON_XLSX = "file_non_xlsx"
E_DANNEGGIATO = "file_danneggiato"
E_MACRO = "file_con_macro"
E_TROPPO_GRANDE = "file_troppo_grande"
E_TROPPE_RIGHE = "troppe_righe"

_NS = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_NS_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_NS_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_RIF = re.compile(r"^([A-Z]{1,3})([0-9]{1,7})$")


class XlsxNonValido(ValueError):
    def __init__(self, codice: str) -> None:
        super().__init__(codice)
        self.codice = codice


class _Formula:
    def __repr__(self) -> str:
        return "FORMULA"


FORMULA = _Formula()
"""Segnaposto di una cella con formula: mai valutata, mai letta come valore."""

Valore = str | float | bool | _Formula | None


@dataclass(frozen=True)
class Riga:
    numero: int  # numero di riga del foglio (1 = prima riga), per i messaggi all'utente
    celle: tuple[Valore, ...]


@dataclass(frozen=True)
class Foglio:
    righe: tuple[Riga, ...]
    data1904: bool  # sistema di date del file (numeri seriali dal 1904 invece che dal 1900)


def _leggi_voce(archivio: zipfile.ZipFile, nome: str, residuo: list[int]) -> bytes:
    try:
        info = archivio.getinfo(nome)
    except KeyError:
        raise XlsxNonValido(E_DANNEGGIATO) from None
    limite = min(MAX_VOCE, residuo[0])
    if info.file_size > limite or (
        info.compress_size > 0 and info.file_size / info.compress_size > MAX_RAPPORTO
    ):
        raise XlsxNonValido(E_TROPPO_GRANDE)
    pezzi: list[bytes] = []
    letti = 0
    try:
        with archivio.open(info) as f:
            while blocco := f.read(64 * 1024):
                letti += len(blocco)
                if letti > limite:  # dimensione dichiarata falsa: tetto rigido sui byte reali
                    raise XlsxNonValido(E_TROPPO_GRANDE)
                pezzi.append(blocco)
    except (zipfile.BadZipFile, EOFError, OSError, NotImplementedError, RuntimeError, zlib.error) as exc:
        raise XlsxNonValido(E_DANNEGGIATO) from exc
    residuo[0] -= letti
    return b"".join(pezzi)


def _rifiuta(*_: object) -> None:
    raise XlsxNonValido(E_DANNEGGIATO)


def _senza_dtd(dati: bytes) -> None:
    """Rifiuta qualsiasi dichiarazione DOCTYPE o ENTITY in qualunque codifica (anche UTF-16): l'analizzatore
    expat la segnala prima di espandere qualcosa."""
    analizzatore = expat.ParserCreate()
    analizzatore.StartDoctypeDeclHandler = _rifiuta
    analizzatore.EntityDeclHandler = _rifiuta
    try:
        analizzatore.Parse(dati, True)
    except expat.ExpatError as exc:
        raise XlsxNonValido(E_DANNEGGIATO) from exc


def _xml(dati: bytes) -> ET.Element:
    if b"<!DOCTYPE" in dati or b"<!ENTITY" in dati:
        raise XlsxNonValido(E_DANNEGGIATO)
    _senza_dtd(dati)
    try:
        return ET.fromstring(dati)  # noqa: S314 - nessun DOCTYPE, quindi nessuna entita
    except ET.ParseError as exc:
        raise XlsxNonValido(E_DANNEGGIATO) from exc


def indice_colonna(lettere: str) -> int:
    """`A` -> 0, `Z` -> 25, `AA` -> 26."""
    n = 0
    for c in lettere:
        n = n * 26 + (ord(c) - 64)
    return n - 1


def _testo(elemento: ET.Element) -> str:
    """Testo di una stringa condivisa o in linea: `<t>` diretto o la somma dei `<r><t>` (testo formattato)."""
    t = elemento.find(f"{_NS}t")
    if t is not None:
        return t.text or ""
    return "".join(x.text or "" for x in elemento.iter(f"{_NS}t"))


def _primo_foglio(archivio: zipfile.ZipFile, residuo: list[int]) -> str:
    libro = _xml(_leggi_voce(archivio, "xl/workbook.xml", residuo))
    fogli = libro.find(f"{_NS}sheets")
    primo = fogli.find(f"{_NS}sheet") if fogli is not None else None
    rid = primo.get(f"{_NS_REL}id") if primo is not None else None
    if rid is None:
        raise XlsxNonValido(E_DANNEGGIATO)
    relazioni = _xml(_leggi_voce(archivio, "xl/_rels/workbook.xml.rels", residuo))
    for r in relazioni.iter(f"{_NS_PKG}Relationship"):
        if r.get("Id") == rid:
            destinazione = (r.get("Target") or "").lstrip("/")
            percorso = destinazione if destinazione.startswith("xl/") else f"xl/{destinazione}"
            if ".." in percorso.split("/"):
                raise XlsxNonValido(E_DANNEGGIATO)
            return percorso
    raise XlsxNonValido(E_DANNEGGIATO)


def leggi(dati: bytes, max_righe: int) -> Foglio:
    """Il primo foglio come righe di valori (celle vuote = None; righe tutte vuote omesse). Numeri come
    `float`, testi come `str` (spazi esterni tolti), booleani come `bool`, formule come `FORMULA`."""
    if not dati.startswith(b"PK\x03\x04"):
        raise XlsxNonValido(E_NON_XLSX)
    try:
        archivio = zipfile.ZipFile(io.BytesIO(dati))
        nomi = archivio.namelist()
    except (zipfile.BadZipFile, OSError, ValueError, RuntimeError, zlib.error) as exc:
        raise XlsxNonValido(E_DANNEGGIATO) from exc
    if len(nomi) > MAX_VOCI:
        raise XlsxNonValido(E_TROPPO_GRANDE)
    if "[Content_Types].xml" not in nomi or "xl/workbook.xml" not in nomi:
        raise XlsxNonValido(E_NON_XLSX)
    if any(n.lower().endswith("vbaproject.bin") for n in nomi):
        raise XlsxNonValido(E_MACRO)
    residuo = [MAX_TOTALE]
    tipi = _leggi_voce(archivio, "[Content_Types].xml", residuo)
    if b"macroEnabled" in tipi:
        raise XlsxNonValido(E_MACRO)
    _xml(tipi)
    percorso = _primo_foglio(archivio, residuo)
    libro = _xml(_leggi_voce(archivio, "xl/workbook.xml", residuo))
    proprieta = libro.find(f"{_NS}workbookPr")
    data1904 = proprieta is not None and (proprieta.get("date1904") or "").lower() in ("1", "true")
    condivise: list[str] = []
    if "xl/sharedStrings.xml" in nomi:
        sst = _xml(_leggi_voce(archivio, "xl/sharedStrings.xml", residuo))
        condivise = [_testo(si) for si in sst.iter(f"{_NS}si")]
    foglio = _xml(_leggi_voce(archivio, percorso, residuo))
    dati_foglio = foglio.find(f"{_NS}sheetData")
    righe: list[Riga] = []
    ultima = 0
    for riga in dati_foglio.iter(f"{_NS}row") if dati_foglio is not None else ():
        try:
            numero = int(riga.get("r") or ultima + 1)
        except ValueError as exc:
            raise XlsxNonValido(E_DANNEGGIATO) from exc
        if numero <= ultima:
            raise XlsxNonValido(E_DANNEGGIATO)
        ultima = numero
        celle: dict[int, Valore] = {}
        prossima = 0
        for c in riga.iter(f"{_NS}c"):
            rif = c.get("r")
            if rif is not None:
                m = _RIF.match(rif)
                if m is None or int(m.group(2)) != numero:
                    raise XlsxNonValido(E_DANNEGGIATO)
                indice = indice_colonna(m.group(1))
            else:
                indice = prossima
            prossima = indice + 1
            if indice >= MAX_COLONNE:
                continue  # colonne oltre il limite: ignorate (il modello ne usa poche)
            celle[indice] = _valore(c, condivise)
        if not any(v is not None and v != "" for v in celle.values()):
            continue
        if len(righe) >= max_righe:
            raise XlsxNonValido(E_TROPPE_RIGHE)
        larghezza = max(celle) + 1
        righe.append(Riga(numero, tuple(celle.get(i) for i in range(larghezza))))
    return Foglio(tuple(righe), data1904)


def _valore(c: ET.Element, condivise: list[str]) -> Valore:
    if c.find(f"{_NS}f") is not None:
        return FORMULA
    tipo = c.get("t") or "n"
    if tipo == "inlineStr":
        is_ = c.find(f"{_NS}is")
        return _testo(is_).strip() if is_ is not None else None
    v = c.find(f"{_NS}v")
    if v is None or v.text is None:
        return None
    grezzo = v.text
    if tipo == "s":
        try:
            return condivise[int(grezzo)].strip()
        except (ValueError, IndexError) as exc:
            raise XlsxNonValido(E_DANNEGGIATO) from exc
    if tipo == "b":
        return grezzo.strip() == "1"
    if tipo in ("str", "e"):
        return grezzo.strip()  # stringa (o errore) senza formula: testo
    try:
        return float(grezzo)
    except ValueError as exc:
        raise XlsxNonValido(E_DANNEGGIATO) from exc


# --- scrittura del modello -----------------------------------------------------------------------


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")


def nome_colonna(i: int) -> str:
    """0 -> `A`, 26 -> `AA`."""
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


def scrivi(nome_foglio: str, righe: Sequence[Sequence[str]]) -> bytes:
    """Un `.xlsx` con un solo foglio di testi (stringhe in linea, nessuno stile): il modello scaricabile."""
    xml_righe = []
    for n, riga in enumerate(righe, start=1):
        celle = "".join(
            f'<c r="{nome_colonna(i)}{n}" t="inlineStr"><is><t>{_esc(v)}</t></is></c>'
            for i, v in enumerate(riga)
        )
        xml_righe.append(f'<row r="{n}">{celle}</row>')
    voci = {
        "[Content_Types].xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
            '<Default Extension="rels" '
            'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
            '<Default Extension="xml" ContentType="application/xml"/>'
            '<Override PartName="/xl/workbook.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
            '<Override PartName="/xl/worksheets/sheet1.xml" '
            'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
            "</Types>"
        ),
        "_rels/.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
            'Target="xl/workbook.xml"/></Relationships>'
        ),
        "xl/workbook.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
            f'<sheets><sheet name="{_esc(nome_foglio)}" sheetId="1" r:id="rId1"/></sheets></workbook>'
        ),
        "xl/_rels/workbook.xml.rels": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" '
            'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
            'Target="worksheets/sheet1.xml"/></Relationships>'
        ),
        "xl/worksheets/sheet1.xml": (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            f"<sheetData>{''.join(xml_righe)}</sheetData></worksheet>"
        ),
    }
    uscita = io.BytesIO()
    with zipfile.ZipFile(uscita, "w", zipfile.ZIP_DEFLATED) as z:
        for nome, contenuto in voci.items():
            info = zipfile.ZipInfo(nome, date_time=(2026, 1, 1, 0, 0, 0))  # byte stabili: stesso modello
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, contenuto)
    return uscita.getvalue()
