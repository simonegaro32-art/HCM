"""Controllo e pulizia dei file allegati a messaggi e annunci (W-CHT-003, SEC-POL-026, DEC-181, DEC-182).

- Formati: foto JPEG e PNG, PDF, Word `.docx`, Excel `.xlsx`. Vale il contenuto, non il nome ne il tipo dichiarato. Quelli vecchi
  (`.doc`, `.xls`) e quelli con macro si rifiutano.
- Dalle foto si tolgono i dati nascosti: posizione GPS, telefono, ora, commenti, miniature. L'operatore non deve far sapere dove si
  trova mandando una foto. Resta solo il verso in cui mostrarla. I pixel non si toccano e non si ricomprimono.
- Il file arriva da un utente: nessun parser di immagini, PDF o XML; si leggono solo le intestazioni, con limiti fissi.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import io
import re
import struct
import unicodedata
import zipfile
import zlib

JPEG, PNG, PDF = "image/jpeg", "image/png", "application/pdf"
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
ESTENSIONI: dict[str, tuple[str, ...]] = {
    JPEG: (".jpg", ".jpeg"), PNG: (".png",), PDF: (".pdf",), WORD: (".docx",), EXCEL: (".xlsx",),
}  # fmt: skip
# VALORI PROVVISORI (TBD-23)
MAX_BYTE = 10 * 1024 * 1024
NOME_MASSIMO = 120
MAX_PIXEL = 100_000_000  # oltre, aprirla puo bloccare un telefono
MAX_VOCI = 2000
MAX_VOCE = 100 * 1024 * 1024
MAX_TOTALE = 200 * 1024 * 1024
MAX_RAPPORTO = 200
MAX_TIPI = 1024 * 1024

E_TIPO = "file_tipo_non_ammesso"
E_VUOTO = "file_vuoto"
E_GRANDE = "file_troppo_grande"
E_DANNEGGIATO = "file_danneggiato"
E_MACRO = "file_con_macro"
E_NOME = "file_nome_non_valido"


class FileNonValido(ValueError):
    def __init__(self, codice: str) -> None:
        super().__init__(codice)
        self.codice = codice


def nome_pulito(nome: str, tipo: str) -> str:
    """Il nome da mostrare: senza cartelle, caratteri di controllo o di direzione, con l'estensione del contenuto vero."""
    if tipo not in ESTENSIONI:
        raise FileNonValido(E_TIPO)
    n = unicodedata.normalize("NFC", nome).replace("\\", "/").rpartition("/")[2]
    n = " ".join("".join(c for c in n if unicodedata.category(c)[0] != "C" and c not in '<>:"|?*').split())
    base, punto, estensione = n.rpartition(".")
    vere = ESTENSIONI[tipo]
    if punto and f".{estensione.lower()}" in vere:
        fine = f".{estensione.lower()}"
    else:
        base, fine = n, vere[0]
    base = base.strip(" .")[: NOME_MASSIMO - len(fine)].rstrip(" .")
    if not base:
        raise FileNonValido(E_NOME)
    return base + fine


def _dimensioni(larghezza: int, altezza: int) -> None:
    if larghezza < 1 or altezza < 1:
        raise FileNonValido(E_DANNEGGIATO)
    if larghezza * altezza > MAX_PIXEL:
        raise FileNonValido(E_GRANDE)


# --- JPEG ------------------------------------------------------------------------------------------------------------

_MARCATORE = re.compile(rb"\xff+([^\x00\xff])")
# dentro i dati compressi: un solo FF, altrimenti una lunga fila di FF costerebbe il quadrato della sua lunghezza
_NEI_DATI = re.compile(rb"\xff([^\x00\xff])")
_SOF = frozenset({0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF})


def _verso(segmento: bytes) -> int | None:
    """L'orientamento (1…8) dentro un segmento EXIF; None se non c'e o non si legge."""
    if not segmento.startswith(b"Exif\x00\x00"):
        return None
    t = segmento[6:]
    ordine = {b"II*\x00": "<", b"MM\x00*": ">"}.get(t[:4])
    if ordine is None:
        return None
    try:
        (inizio,) = struct.unpack_from(ordine + "I", t, 4)
        (quante,) = struct.unpack_from(ordine + "H", t, inizio)
        for i in range(quante):
            etichetta, tipo, _, valore = struct.unpack_from(ordine + "HHIH", t, inizio + 2 + 12 * i)
            if etichetta == 0x0112 and tipo == 3:
                return valore if 1 <= valore <= 8 else None
    except struct.error:
        return None
    return None


def _solo_verso(verso: int) -> bytes:
    exif = (
        b"Exif\x00\x00MM\x00*"
        + struct.pack(">IH", 8, 1)
        + struct.pack(">HHIHH", 0x0112, 3, 1, verso, 0)
        + b"\x00" * 4
    )
    return b"\xff\xe1" + struct.pack(">H", len(exif) + 2) + exif


def pulisci_jpeg(dati: bytes) -> bytes:
    if not dati.startswith(b"\xff\xd8\xff"):
        raise FileNonValido(E_TIPO)
    testa: list[bytes] = []  # JFIF, che deve restare per primo
    corpo: list[bytes] = []
    verso: int | None = None
    misurata = scansioni = False
    i = 2
    while True:
        m = _MARCATORE.match(dati, i)
        if m is None:
            raise FileNonValido(E_DANNEGGIATO)
        tipo, i = m.group(1)[0], m.end()
        if tipo == 0xD9:  # fine: cio che segue (video, altre foto) non fa parte dell'immagine
            break
        if tipo == 0x01 or 0xD0 <= tipo <= 0xD8 or i + 2 > len(dati):
            raise FileNonValido(E_DANNEGGIATO)
        (lunga,) = struct.unpack_from(">H", dati, i)
        fine = i + lunga
        if lunga < 2 or fine > len(dati):
            raise FileNonValido(E_DANNEGGIATO)
        contenuto = dati[i + 2 : fine]
        pezzo = b"\xff" + bytes([tipo]) + dati[i:fine]
        if tipo == 0xE0 and contenuto.startswith(b"JFIF\x00") and len(contenuto) >= 14:
            # senza la miniatura
            testa = [b"\xff\xe0\x00\x10" + contenuto[:12] + b"\x00\x00"]
        elif tipo == 0xE1:
            verso = verso or _verso(contenuto)
        elif (tipo == 0xE2 and contenuto.startswith(b"ICC_PROFILE\x00")) or (
            tipo == 0xEE and contenuto.startswith(b"Adobe")
        ):
            corpo.append(pezzo)  # servono per i colori
        elif 0xE0 <= tipo <= 0xEF or tipo == 0xFE:
            pass  # altri dati nascosti e commenti
        else:
            corpo.append(pezzo)
        if tipo in _SOF:
            if len(contenuto) < 6:
                raise FileNonValido(E_DANNEGGIATO)
            altezza, larghezza = struct.unpack_from(">HH", contenuto, 1)
            _dimensioni(larghezza, altezza)
            misurata = True
        i = fine
        if tipo == 0xDA:  # dopo l'intestazione vengono i dati compressi, fino al marcatore dopo
            scansioni = True
            for m in _NEI_DATI.finditer(dati, i):
                if not 0xD0 <= m.group(1)[0] <= 0xD7:
                    corpo.append(dati[i : m.start()])
                    i = m.start()
                    break
            else:
                raise FileNonValido(E_DANNEGGIATO)
    if not (misurata and scansioni):
        raise FileNonValido(E_DANNEGGIATO)
    if verso is not None and verso != 1:
        testa.append(_solo_verso(verso))
    return b"".join([b"\xff\xd8", *testa, *corpo, b"\xff\xd9"])


# --- PNG -------------------------------------------------------------------------------------------------------------

_FIRMA_PNG = b"\x89PNG\r\n\x1a\n"
_BLOCCHI_PNG = frozenset(
    {b"IHDR", b"PLTE", b"tRNS", b"IDAT", b"IEND", b"gAMA", b"cHRM", b"sRGB", b"iCCP", b"sBIT", b"pHYs"}
)


def pulisci_png(dati: bytes) -> bytes:
    if not dati.startswith(_FIRMA_PNG):
        raise FileNonValido(E_TIPO)
    pezzi = [_FIRMA_PNG]
    i = len(_FIRMA_PNG)
    visti: set[bytes] = set()
    while b"IEND" not in visti:
        if i + 12 > len(dati):
            raise FileNonValido(E_DANNEGGIATO)
        (lunga,) = struct.unpack_from(">I", dati, i)
        nome, fine = dati[i + 4 : i + 8], i + 12 + lunga
        if fine > len(dati) or (not visti and nome != b"IHDR"):
            raise FileNonValido(E_DANNEGGIATO)
        if zlib.crc32(dati[i + 4 : fine - 4]) != struct.unpack_from(">I", dati, fine - 4)[0]:
            raise FileNonValido(E_DANNEGGIATO)
        if nome == b"IHDR":
            if lunga != 13:
                raise FileNonValido(E_DANNEGGIATO)
            _dimensioni(*struct.unpack_from(">II", dati, i + 8))
        if nome in _BLOCCHI_PNG:
            pezzi.append(dati[i:fine])
        visti.add(nome)
        i = fine
    if b"IDAT" not in visti:
        raise FileNonValido(E_DANNEGGIATO)
    return b"".join(pezzi)


# --- Word ed Excel ---------------------------------------------------------------------------------------------------

_PRINCIPALE = {
    WORD: ("word/document.xml", b"wordprocessingml.document.main+xml"),
    EXCEL: ("xl/workbook.xml", b"spreadsheetml.sheet.main+xml"),
}


def _controlla_office(tipo: str, dati: bytes) -> None:
    """Un ZIP di XML: si guarda l'elenco delle voci e si legge solo `[Content_Types].xml`."""
    if not dati.startswith(b"PK\x03\x04"):
        raise FileNonValido(E_TIPO)
    try:
        with zipfile.ZipFile(io.BytesIO(dati)) as z:
            voci = z.infolist()
            nomi = {v.filename.lower() for v in voci}
            if len(voci) > MAX_VOCI or len(nomi) != len(voci) or any(v.flag_bits & 0x1 for v in voci):
                raise FileNonValido(E_DANNEGGIATO)
            if any(v.file_size > MAX_VOCE for v in voci) or sum(v.file_size for v in voci) > MAX_TOTALE:
                raise FileNonValido(E_GRANDE)
            if any(
                v.file_size > MAX_TIPI and v.file_size > MAX_RAPPORTO * max(v.compress_size, 1) for v in voci
            ):
                raise FileNonValido(E_GRANDE)
            if any(n.endswith("vbaproject.bin") for n in nomi):
                raise FileNonValido(E_MACRO)
            principale, contenuto = _PRINCIPALE[tipo]
            if principale not in nomi or "[content_types].xml" not in nomi:
                raise FileNonValido(E_TIPO)
            voce = next(v for v in voci if v.filename.lower() == "[content_types].xml")
            with z.open(voce) as f:
                tipi = f.read(MAX_TIPI + 1)
    except FileNonValido:
        raise
    except (
        zipfile.BadZipFile,
        EOFError,
        OSError,
        NotImplementedError,
        RuntimeError,
        ValueError,
        zlib.error,
    ) as exc:
        raise FileNonValido(E_DANNEGGIATO) from exc
    if len(tipi) > MAX_TIPI:
        raise FileNonValido(E_GRANDE)
    if b"macroenabled" in tipi.lower():
        raise FileNonValido(E_MACRO)
    if contenuto not in tipi:
        raise FileNonValido(E_TIPO)


def prepara(tipo: str, dati: bytes) -> bytes:
    """Il contenuto da conservare, oppure `FileNonValido` con un codice fisso."""
    if tipo not in ESTENSIONI:
        raise FileNonValido(E_TIPO)
    if not dati:
        raise FileNonValido(E_VUOTO)
    if len(dati) > MAX_BYTE:
        raise FileNonValido(E_GRANDE)
    if tipo == JPEG:
        return pulisci_jpeg(dati)
    if tipo == PNG:
        return pulisci_png(dati)
    if tipo == PDF:
        if not dati.startswith(b"%PDF-"):
            raise FileNonValido(E_TIPO)
        return dati
    _controlla_office(tipo, dati)
    return dati
