"""File SINTETICI per le prove degli allegati: foto con posizione nascosta, PDF, Word ed Excel."""

# ruff: noqa: E501 (righe lunghe nei test)
from __future__ import annotations

import io
import struct
import zipfile
import zlib
from pathlib import Path

from hcm_backend import formati_file as ff

PDF = b"%PDF-1.7\n% documento sintetico\n%%EOF\n"
# costruito a pezzi: la stringa intera di prova dell'antivirus non sta nel repository
EICAR = b"%PDF-1.7\n" + b"EICAR-STANDARD-ANTIVIRUS-" + b"TEST-FILE"
SEGRETO_FOTO = b"GPS-45.4642-9.1900"


def segmento(tipo: int, dati: bytes) -> bytes:
    return b"\xff" + bytes([tipo]) + struct.pack(">H", len(dati) + 2) + dati


def exif(verso: int, ordine: str = "<") -> bytes:
    capo = b"II*\x00" if ordine == "<" else b"MM\x00*"
    voce = struct.pack(ordine + "HHIHH", 0x0112, 3, 1, verso, 0)
    return b"Exif\x00\x00" + capo + struct.pack(ordine + "IH", 8, 1) + voce + b"\x00" * 4 + SEGRETO_FOTO


def jpeg(verso: int = 6, larghezza: int = 8, altezza: int = 8, ordine: str = "<") -> bytes:
    sof = struct.pack(">BHHB", 8, altezza, larghezza, 1) + b"\x01\x11\x00"
    return b"".join(
        (
            b"\xff\xd8",
            segmento(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x01\x01" + b"\x00\x00\x00"),
            segmento(0xE1, exif(verso, ordine)),
            segmento(0xE1, b"http://ns.adobe.com/xap/1.0/\x00" + SEGRETO_FOTO),
            segmento(0xE2, b"ICC_PROFILE\x00\x01\x01profilo"),
            segmento(0xED, SEGRETO_FOTO),
            segmento(0xFE, SEGRETO_FOTO),
            segmento(0xDB, b"\x00" + b"\x01" * 64),
            segmento(0xC0, sof),
            segmento(0xDA, b"\x01\x01\x00\x00\x3f\x00"),
            b"\x12\xff\x00\x34\xff\xd0\x56",
            b"\xff\xd9",
            SEGRETO_FOTO,
        )
    )


def blocco(nome: bytes, dati: bytes) -> bytes:
    return struct.pack(">I", len(dati)) + nome + dati + struct.pack(">I", zlib.crc32(nome + dati))


def png(larghezza: int = 2, altezza: int = 2, *altri: bytes) -> bytes:
    righe = b"".join(b"\x00" + b"\x00" * 3 * 2 for _ in range(2))
    return b"".join(
        (
            b"\x89PNG\r\n\x1a\n",
            blocco(b"IHDR", struct.pack(">IIBBBBB", larghezza, altezza, 8, 2, 0, 0, 0)),
            blocco(b"tEXt", b"Comment\x00" + SEGRETO_FOTO),
            blocco(b"eXIf", SEGRETO_FOTO),
            *altri,
            blocco(b"IDAT", zlib.compress(righe)),
            blocco(b"IEND", b""),
            SEGRETO_FOTO,
        )
    )


def office(tipo: str = ff.WORD, contenuto: str | None = None, altre: dict[str, bytes] | None = None) -> bytes:
    principale, atteso = ff._PRINCIPALE[tipo]
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f'<Types ContentType="{contenuto or atteso.decode()}"/>')
        z.writestr(principale, "<x/>")
        for nome, dati in (altre or {}).items():
            z.writestr(nome, dati)
    return b.getvalue()


def pdf(*pagine: bytes | None) -> bytes:
    """Un PDF vero: di ogni pagina il testo (Helvetica), oppure None per una pagina scansionata senza testo dentro."""
    larghezza, altezza, idat = _scansione()
    oggetti: list[bytes] = [
        b"",
        b"",
        b"<</Type/Font/Subtype/Type1/BaseFont/Helvetica/Encoding/WinAnsiEncoding>>",
    ]
    oggetti.append(
        b"<</Type/XObject/Subtype/Image/Width %d/Height %d/ColorSpace/DeviceGray/BitsPerComponent 8/Filter/FlateDecode"
        b"/DecodeParms<</Predictor 15/Colors 1/BitsPerComponent 8/Columns %d>>/Length %d>>\nstream\n%s\nendstream"
        % (larghezza, altezza, larghezza, len(idat), idat)
    )
    figli = []
    for testo in pagine:
        corpo = (
            b"q 595 0 0 404 0 200 cm /Im Do Q"
            if testo is None
            else b"BT /F1 14 Tf 40 700 Td (%s) Tj ET" % testo
        )
        oggetti.append(b"<</Length %d>>\nstream\n%s\nendstream" % (len(corpo), corpo))
        oggetti.append(
            b"<</Type/Page/Parent 2 0 R/MediaBox[0 0 595 842]/Contents %d 0 R/Resources<</Font<</F1 3 0 R>>/XObject<</Im 4 0 R>>>>>>"
            % len(oggetti)
        )
        figli.append(b"%d 0 R" % len(oggetti))
    oggetti[0] = b"<</Type/Catalog/Pages 2 0 R>>"
    oggetti[1] = b"<</Type/Pages/Kids[%s]/Count %d>>" % (b" ".join(figli), len(figli))
    fuori, inizi = b"%PDF-1.4\n", []
    for n, o in enumerate(oggetti, 1):
        inizi.append(len(fuori))
        fuori += b"%d 0 obj\n%s\nendobj\n" % (n, o)
    tavola = b"".join(b"%010d 00000 n \n" % i for i in inizi)
    return fuori + b"xref\n0 %d\n0000000000 65535 f \n%strailer\n<</Size %d/Root 1 0 R>>\nstartxref\n%d\n%%%%EOF\n" % (
        len(oggetti) + 1, tavola, len(oggetti) + 1, len(fuori),
    )  # fmt: skip


# foglio disegnato per la prova, in toni di grigio: «La consegna dei guanti monouso avviene presso il magazzino di Lambrate…»
SCANSIONE = (Path(__file__).parent / "scansione_di_prova.png").read_bytes()


def _scansione() -> tuple[int, int, bytes]:
    """Larghezza, altezza e punti compressi del PNG: un PDF li accetta cosi come sono."""
    larghezza, altezza = struct.unpack(">II", SCANSIONE[16:24])
    dati, i = b"", 8
    while i < len(SCANSIONE):
        n = int.from_bytes(SCANSIONE[i : i + 4])
        if SCANSIONE[i + 4 : i + 8] == b"IDAT":
            dati += SCANSIONE[i + 8 : i + 8 + n]
        i += n + 12
    return larghezza, altezza, dati


def word(*paragrafi: str, altre: dict[str, bytes] | None = None) -> bytes:
    """Un documento Word con questi paragrafi; `|` divide una parola in due pezzi, come fa Word."""
    testo = "".join(
        f"<w:p>{''.join(f'<w:r><w:t>{x}</w:t></w:r>' for x in p.split('|'))}</w:p>" for p in paragrafi
    )
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        tipo = ff._PRINCIPALE[ff.WORD][1].decode()
        z.writestr("[Content_Types].xml", f'<Types ContentType="{tipo}"/>')
        z.writestr("word/document.xml", f'<w:document xmlns:w="w"><w:body>{testo}</w:body></w:document>')
        for nome, dati in (altre or {}).items():
            z.writestr(nome, dati)
    return b.getvalue()
