"""File SINTETICI per le prove degli allegati: foto con posizione nascosta, PDF, Word ed Excel."""

from __future__ import annotations

import io
import struct
import zipfile
import zlib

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
