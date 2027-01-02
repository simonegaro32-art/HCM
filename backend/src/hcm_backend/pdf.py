"""Scrittore minimo di PDF con testo e tabelle (W-REP-007; DEC-207). Nessuna libreria esterna, come `xlsx.py` (DEC-16).

PDF 1.4, A4 orizzontale, caratteri standard Helvetica (non incorporati) in codifica WinAnsi: accenti italiani ed euro ci sono. Di un
carattere che non c'e si scrive la lettera senza segni, o «?»: nel file Excel e nel CSV il nome e intero.
Le tabelle vanno a capo da sole, continuano nella pagina dopo e ripetono l'intestazione.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import unicodedata
import zlib
from collections.abc import Sequence
from datetime import UTC, datetime
from functools import lru_cache

LARGA, ALTA, MARGINE = 842.0, 595.0, 40.0
CORPO, INTERLINEA, BORDO = 8.5, 11.0, 4.0
# larghezze dei caratteri da 32 a 126, in millesimi del corpo (metriche standard Adobe)
_NORMALE = (
    "278 278 355 556 556 889 667 191 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 278 278 584 584 584 556 "
    "1015 667 667 722 722 667 611 778 722 278 500 667 556 833 722 778 667 778 722 667 611 722 667 944 667 667 611 278 278 278 469 556 "
    "333 556 556 500 556 556 278 556 556 222 222 500 222 833 556 556 556 556 333 500 278 556 500 722 500 500 500 334 260 334 584"
)
_GRASSETTO = (
    "278 333 474 556 556 889 722 238 333 333 389 584 278 333 278 278 556 556 556 556 556 556 556 556 556 556 333 333 584 584 584 611 "
    "975 722 722 722 722 667 611 778 722 278 556 722 611 833 722 778 667 778 722 667 611 722 667 944 667 667 611 333 278 333 584 556 "
    "333 556 611 556 611 556 333 611 611 278 278 556 278 889 611 611 611 611 389 556 333 611 556 778 556 556 500 389 280 389 584"
)
_LARGHEZZE = {
    grassetto: {chr(32 + i): int(x) for i, x in enumerate(tabella.split())}
    for grassetto, tabella in ((False, _NORMALE), (True, _GRASSETTO))
}
_SENZA_SEGNI = str.maketrans(
    {"ł": "l", "Ł": "L", "đ": "d", "Đ": "D", "\u0131": "i", "\u202f": " ", "\u2212": "-"}
)


def _ammesso(c: str) -> str:
    if not c.isprintable():
        return " "
    try:
        c.encode("cp1252")
        return c
    except UnicodeEncodeError:
        base = unicodedata.normalize("NFKD", c)[0]
        return base if base.isascii() and base.isprintable() else "?"


def pulito(testo: str) -> str:
    """Solo caratteri che il foglio sa scrivere."""
    return "".join(_ammesso(c) for c in unicodedata.normalize("NFC", testo).translate(_SENZA_SEGNI))


def perde(testo: str) -> bool:
    """Ha caratteri che il foglio scriverebbe «?»."""
    return pulito(testo).count("?") > testo.count("?")


def larghezza(testo: str, corpo: float, grassetto: bool = False) -> float:
    tabella = _LARGHEZZE[grassetto]
    return (
        sum(tabella.get(c) or tabella.get(unicodedata.normalize("NFKD", c)[0], 600) for c in testo)
        * corpo
        / 1000
    )


@lru_cache(maxsize=64)  # la stessa riga si misura, si spezza e si scrive
def a_capo(testo: str, spazio: float, corpo: float, grassetto: bool = False) -> tuple[str, ...]:
    """Sulle parole; una parola piu lunga dello spazio si spezza. Somma le larghezze: un testo lungo costa quanto e lungo."""
    righe: list[str] = []
    corrente: list[str] = []
    piena, vuoto = 0.0, larghezza(" ", corpo, grassetto)
    for parola in pulito(testo).split():
        larga = larghezza(parola, corpo, grassetto)
        if corrente and piena + vuoto + larga <= spazio:
            corrente.append(parola)
            piena += vuoto + larga
            continue
        if corrente:
            righe.append(" ".join(corrente))
        while len(parola) > 1 and larga > spazio:
            n, presa = 1, larghezza(parola[0], corpo, grassetto)
            while (
                n < len(parola) - 1 and (di_piu := presa + larghezza(parola[n], corpo, grassetto)) <= spazio
            ):
                n, presa = n + 1, di_piu
            righe.append(parola[:n])
            parola = parola[n:]
            larga = larghezza(parola, corpo, grassetto)
        corrente, piena = [parola], larga
    return (*righe, " ".join(corrente)) if corrente or not righe else tuple(righe)


def _stringa(testo: str) -> bytes:
    b = pulito(testo).encode("cp1252")
    return b"(" + b.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


Riga = Sequence[tuple[str, bool]]  # testo e se va allineato a destra


class Foglio:
    def __init__(self, nome: str, creato: datetime) -> None:
        self.nome, self.creato = nome, creato
        self.pagine: list[list[bytes]] = [[]]
        self.y = ALTA - MARGINE

    # --- a basso livello ---

    def _scrivi(self, x: float, y: float, testo: str, corpo: float, grassetto: bool) -> None:
        self.pagine[-1].append(
            b"BT /%s %.1f Tf %.1f %.1f Td %s Tj ET"
            % (b"F2" if grassetto else b"F1", corpo, x, y, _stringa(testo))
        )

    def _linea(self, y: float) -> None:
        self.pagine[-1].append(b"0.6 G 0.5 w %.1f %.1f m %.1f %.1f l S" % (MARGINE, y, LARGA - MARGINE, y))

    def _spazio(self, serve: float) -> bool:
        """Falso se si e dovuta cominciare una pagina nuova."""
        if self.y - serve >= MARGINE:
            return True
        self.pagine.append([])
        self.y = ALTA - MARGINE
        return False

    # --- parti del documento ---

    def titolo(self, testo: str, corpo: float = 16) -> None:
        for r in a_capo(testo, LARGA - 2 * MARGINE, corpo, True):
            self._spazio(corpo * 1.4)
            self.y -= corpo * 1.4
            self._scrivi(MARGINE, self.y, r, corpo, True)
        self.y -= 4

    def testo(self, testo: str, grassetto: bool = False) -> None:
        for r in a_capo(testo, LARGA - 2 * MARGINE, 9, grassetto):
            self._spazio(12)
            self.y -= 12
            self._scrivi(MARGINE, self.y, r, 9, grassetto)
        self.y -= 2

    def tabella(
        self, titolo: str, colonne: Sequence[str], righe: Sequence[Riga], pesi: Sequence[float]
    ) -> None:
        unita = (LARGA - 2 * MARGINE) / sum(pesi)
        larghe = [p * unita for p in pesi]
        # una colonna di numeri ha l'intestazione a destra, sopra i numeri
        destra = [bool(righe) and any(r[i][1] for r in righe) for i in range(len(colonne))]
        testa = [(c, destra[i]) for i, c in enumerate(colonne)]
        alta = self._altezza(testa, larghe, True)
        self._spazio(24 + alta + 2 * INTERLINEA)
        self.y -= 10
        self.titolo(titolo, 11)
        self._riga(testa, larghe, True)
        pezzi = int((ALTA - 2 * MARGINE - alta - 5) // INTERLINEA)  # quante linee stanno in una pagina
        for intera in righe:
            for r in self._a_pezzi(intera, larghe, pezzi):
                if not self._spazio(self._altezza(r, larghe, False)):
                    self._riga(testa, larghe, True)
                self._riga(r, larghe, False)
        self.y -= 4

    @staticmethod
    def _a_pezzi(riga: Riga, larghe: Sequence[float], linee: int) -> list[Riga]:
        """Una riga piu alta della pagina (un messaggio lungo) continua in quella dopo: niente si perde oltre il bordo."""
        celle = [a_capo(t, w - 2 * BORDO, CORPO) for (t, _), w in zip(riga, larghe, strict=True)]
        alte = max(map(len, celle))
        if alte <= linee:
            return [riga]
        return [
            [(" ".join(c[i : i + linee]), d) for c, (_, d) in zip(celle, riga, strict=True)]
            for i in range(0, alte, linee)
        ]

    @staticmethod
    def _altezza(riga: Riga, larghe: Sequence[float], grassetto: bool) -> float:
        quante = (
            len(a_capo(t, w - 2 * BORDO, CORPO, grassetto)) for (t, _), w in zip(riga, larghe, strict=True)
        )
        return max(quante) * INTERLINEA + 5

    def _riga(self, riga: Riga, larghe: Sequence[float], grassetto: bool) -> None:
        alta = self._altezza(riga, larghe, grassetto)
        x = MARGINE
        for (testo, a_destra), w in zip(riga, larghe, strict=True):
            for n, pezzo in enumerate(a_capo(testo, w - 2 * BORDO, CORPO, grassetto)):
                sposta = w - BORDO - larghezza(pezzo, CORPO, grassetto) if a_destra else BORDO
                self._scrivi(x + sposta, self.y - (n + 1) * INTERLINEA + 1, pezzo, CORPO, grassetto)
            x += w
        self.y -= alta
        self._linea(self.y)

    def chiudi(self) -> bytes:
        oggetti: list[bytes] = [b"", b""]  # catalogo e pagine, scritti alla fine
        font = b"<< /Type /Font /Subtype /Type1 /BaseFont /%s /Encoding /WinAnsiEncoding >>"
        oggetti += [font % b"Helvetica", font % b"Helvetica-Bold"]
        figli = []
        for n, righe in enumerate(self.pagine, start=1):
            piede = f"{self.nome}. Pagina {n} di {len(self.pagine)}"
            fondo = b"BT /F1 8.0 Tf %.1f 22.0 Td %s Tj ET" % (MARGINE, _stringa(piede))
            dati = zlib.compress(b"\n".join([*righe, fondo]))
            oggetti.append(
                b"<< /Length %d /Filter /FlateDecode >>\nstream\n%s\nendstream" % (len(dati), dati)
            )
            oggetti.append(
                b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 %d %d] /Resources << /Font << /F1 3 0 R /F2 4 0 R >> >> /Contents %d 0 R >>"
                % (LARGA, ALTA, len(oggetti))
            )  # fmt: skip
            figli.append(b"%d 0 R" % len(oggetti))
        quando = self.creato.astimezone(UTC).strftime("D:%Y%m%d%H%M%SZ").encode()
        oggetti.append(
            b"<< /Title %s /Producer (HomeCare Management) /CreationDate (%s) >>"
            % (_stringa(self.nome), quando)
        )
        oggetti[0] = b"<< /Type /Catalog /Pages 2 0 R /Lang (it-IT) >>"
        oggetti[1] = b"<< /Type /Pages /Kids [%s] /Count %d >>" % (b" ".join(figli), len(figli))
        uscita = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        dove = []
        for n, o in enumerate(oggetti, start=1):
            dove.append(len(uscita))
            uscita += b"%d 0 obj\n%s\nendobj\n" % (n, o)
        inizio = len(uscita)
        uscita += b"xref\n0 %d\n0000000000 65535 f \n" % (len(oggetti) + 1)
        for p in dove:
            uscita += b"%010d 00000 n \n" % p
        uscita += b"trailer\n<< /Size %d /Root 1 0 R /Info %d 0 R >>\n" % (len(oggetti) + 1, len(oggetti))
        uscita += b"startxref\n%d\n%%%%EOF\n" % inizio
        return bytes(uscita)
