"""Rilegge i file scaricati dalle statistiche senza il codice che li scrive (W-REP-007)."""

from __future__ import annotations

import csv
import io
import re
import zipfile
import zlib
from xml.etree import ElementTree as ET

M = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"


def leggi_csv(dati: bytes) -> list[dict[str, str]]:
    assert dati.startswith(b"\xef\xbb\xbf"), "senza BOM Excel sbaglia gli accenti"
    return list(csv.DictReader(io.StringIO(dati.decode("utf-8-sig"), newline=""), delimiter=";"))


def leggi_xlsx(dati: bytes) -> dict[str, list[list[str | float | None]]]:
    """Nome del foglio -> righe; i numeri sono numeri, e una formula non c'e mai."""
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        assert z.testzip() is None
        nomi = [f.attrib["name"] for f in ET.fromstring(z.read("xl/workbook.xml")).iter(f"{M}sheet")]  # noqa: S314
        fogli = {}
        for n, nome in enumerate(nomi, start=1):
            radice = ET.fromstring(z.read(f"xl/worksheets/sheet{n}.xml"))  # noqa: S314
            assert radice.find(f".//{M}f") is None, "nessuna formula"
            righe: list[list[str | float | None]] = []
            for r in radice.iter(f"{M}row"):
                riga: list[str | float | None] = []
                for c in r.iter(f"{M}c"):
                    lettere = re.sub(r"\d", "", c.attrib["r"])
                    colonna = 0
                    for x in lettere:
                        colonna = colonna * 26 + ord(x) - 64
                    riga += [None] * (colonna - 1 - len(riga))
                    v, t = c.find(f"{M}v"), c.find(f".//{M}t")
                    testo = None if t is None else t.text or ""
                    riga.append(testo if v is None else float(v.text or ""))
                righe.append(riga)
            fogli[nome] = righe
        return fogli


def formati_xlsx(dati: bytes, foglio: int = 1) -> dict[str, list[str]]:
    """Prima cella della riga -> come Excel mostra i numeri di quella riga."""
    with zipfile.ZipFile(io.BytesIO(dati)) as z:
        stili = ET.fromstring(z.read("xl/styles.xml"))  # noqa: S314
        radice = ET.fromstring(z.read(f"xl/worksheets/sheet{foglio}.xml"))  # noqa: S314
    codici = {f.attrib["numFmtId"]: f.attrib["formatCode"] for f in stili.iter(f"{M}numFmt")}
    usati = [x.attrib.get("numFmtId", "0") for x in stili.find(f"{M}cellXfs") or []]
    righe = {}
    for r in radice.iter(f"{M}row"):
        celle = list(r.iter(f"{M}c"))
        nome = celle[0].find(f".//{M}t") if celle else None
        if nome is not None:
            righe[nome.text or ""] = [
                codici.get(usati[int(c.attrib["s"])], "") for c in celle if c.find(f"{M}v") is not None
            ]
    return righe


def leggi_pdf(dati: bytes) -> list[str]:
    """Il testo di ogni pagina; gli indici degli oggetti devono essere giusti."""
    assert dati.startswith(b"%PDF-1.4") and dati.endswith(b"%%EOF\n")
    inizio = int(dati.rsplit(b"startxref\n", 1)[1].split()[0])
    assert dati[inizio:].startswith(b"xref\n")
    posti = re.findall(rb"(\d{10}) 00000 n ", dati[inizio:])
    assert all(dati[int(p) :].startswith(b"%d 0 obj" % n) for n, p in enumerate(posti, start=1))
    pagine = []
    for x in re.finditer(rb"/Length (\d+) /Filter /FlateDecode >>\nstream\n", dati):
        corpo = dati[x.end() : x.end() + int(x[1])]
        pezzi = re.findall(rb"\(((?:\\.|[^\\()])*)\) Tj", zlib.decompress(corpo))
        pagine.append("\n".join(re.sub(rb"\\(.)", rb"\1", p).decode("cp1252") for p in pezzi))
    return pagine
