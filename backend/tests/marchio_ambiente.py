"""Ambiente di prova per il marchio (W-CFG-005): costruzione di PNG sintetici e pulizia delle tabelle.

I PNG si costruiscono a mano (blocchi con lunghezza, tipo, dati e CRC): nessuna libreria di immagini.
`svuota_marchio_di_prova` serve solo ai test: lo storico degli eventi e di sola aggiunta e il `downgrade`
della 0029 rifiuta (prova) se esiste anche una riga. Prima del `downgrade base` il proprietario sospende il
solo trigger di sola aggiunta (DDL, il limite noto dei registri) e toglie le righe sintetiche, azienda per
azienda.
"""

from __future__ import annotations

import struct
import zlib

import psycopg

PERMESSO_MARCHIO = "configurazione.identita_azienda"
FIRMA = b"\x89PNG\r\n\x1a\n"


def blocco(tipo: bytes, dati: bytes = b"", crc: int | None = None) -> bytes:
    giusto = zlib.crc32(tipo + dati)
    return struct.pack(">I", len(dati)) + tipo + dati + struct.pack(">I", giusto if crc is None else crc)


def ihdr(larghezza: int, altezza: int, profondita: int = 8, colore: int = 6, intreccio: int = 0) -> bytes:
    return blocco(b"IHDR", struct.pack(">IIBBBBB", larghezza, altezza, profondita, colore, 0, 0, intreccio))


def dati_immagine(larghezza: int, altezza: int, profondita: int = 8, colore: int = 6, seme: int = 0) -> bytes:
    """Flusso zlib di un'immagine non intrecciata, filtro 0, byte che dipendono dal `seme`."""
    canali = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}[colore]
    riga = (larghezza * canali * profondita + 7) // 8
    return zlib.compress((b"\x00" + bytes([seme % 256]) * riga) * altezza)


def png(
    larghezza: int = 4,
    altezza: int = 4,
    *,
    seme: int = 0,
    profondita: int = 8,
    colore: int = 6,
    prima_di_idat: list[bytes] | None = None,
    dopo_idat: list[bytes] | None = None,
    dopo_iend: bytes = b"",
) -> bytes:
    """PNG valido; i blocchi aggiuntivi si inseriscono prima o dopo gli IDAT."""
    return (
        FIRMA
        + ihdr(larghezza, altezza, profondita, colore)
        + b"".join(prima_di_idat or [])
        + blocco(b"IDAT", dati_immagine(larghezza, altezza, profondita, colore, seme))
        + b"".join(dopo_idat or [])
        + blocco(b"IEND")
        + dopo_iend
    )


def tipi_di_blocco(dati: bytes) -> list[bytes]:
    """Tipi dei blocchi di un PNG gia valido, in ordine."""
    tipi: list[bytes] = []
    pos = len(FIRMA)
    while pos < len(dati):
        (n,) = struct.unpack(">I", dati[pos : pos + 4])
        tipi.append(dati[pos + 4 : pos + 8])
        pos += 12 + n
    return tipi


def svuota_marchio_di_prova(owner_dsn: str) -> None:
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('tenant_branding_event')").fetchone()[0]:  # type: ignore[index]
            return
        conn.execute("ALTER TABLE tenant_branding_event DISABLE TRIGGER tenant_branding_event_no_change")
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            conn.execute("DELETE FROM tenant_branding_event")
            conn.execute("DELETE FROM tenant_branding")
        conn.execute("ALTER TABLE tenant_branding_event ENABLE TRIGGER tenant_branding_event_no_change")
