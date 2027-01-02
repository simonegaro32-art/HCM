"""Un documento da scaricare, uguale per PDF, Excel e CSV (W-REP-007; REQ-REP-007; HCM-11 STAT-020; DEC-207).

Parte pura: nessun database, nessuna rete, nessuna libreria esterna. Chi chiama prepara tabelle e note una volta sola; qui si scrivono
nei tre formati, quindi i numeri sono gli stessi. Un valore che manca resta vuoto nelle celle di calcolo e a parole in quelle da leggere,
mai zero. I nomi scritti dalle persone (sedi, prestazioni) non diventano mai formule.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import csv
import io
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from hcm_backend import pdf, xlsx

Formato = Literal["pdf", "xlsx", "csv"]
TIPI: dict[Formato, str] = {
    "pdf": "application/pdf",
    "xlsx": xlsx.TIPO_XLSX,
    "csv": "text/csv; charset=utf-8",
}


@dataclass(frozen=True)
class Numero:
    """Un numero vero, con quante cifre mostrare e l'unita da scrivere accanto dove si legge."""

    valore: float
    cifre: int = 0
    unita: str = ""

    def __str__(self) -> str:
        testo = numero(self.valore, self.cifre)
        return f"{testo}{'' if self.unita == '%' else ' '}{self.unita}" if self.unita else testo


Cella = str | Numero | None


@dataclass
class Tabella:
    titolo: str
    colonne: Sequence[str]
    righe: list[list[Cella]]
    note: list[str] = field(default_factory=list)
    larghe: int = 1  # quante colonne, dalla prima, contengono frasi


@dataclass
class Documento:
    titolo: str
    dati: list[tuple[str, str]]  # periodo, sedi, filtri, ora dei dati
    avvisi: list[str]
    tabelle: list[Tabella]
    dettaglio: Tabella  # una riga per numero, con tutti i metadati: e tutto il CSV
    definizioni: Tabella
    creato: datetime


def numero(v: float, cifre: int) -> str:
    """1234.5 -> «1.234,5»."""
    testo = f"{v:,.{cifre}f}"
    if float(f"{v:.{cifre}f}") == 0:
        testo = testo.lstrip("-")
    return testo.translate(str.maketrans(",.", ".,"))


def _semplice(v: float) -> str:
    """1234.5 -> «1234,5»: come lo legge un foglio di calcolo, senza zeri in fondo e mai «-0»."""
    testo = f"{v:.6f}".rstrip("0").rstrip(".").replace(".", ",")
    return "0" if testo == "-0" else testo


def scrivi(d: Documento, formato: Formato) -> bytes:
    return {"pdf": _pdf, "xlsx": _xlsx, "csv": _csv}[formato](d)


def _innocuo(testo: str) -> str:
    """Un foglio di calcolo esegue il testo che comincia cosi: un apostrofo davanti lo ferma."""
    return f"'{testo}" if testo[:1] in ("=", "+", "-", "@", "\t", "\r") else testo


def _csv(d: Documento) -> bytes:
    """Punto e virgola, virgola decimale e BOM: Excel in italiano lo apre senza chiedere niente. Un valore che manca e una cella vuota."""
    uscita = io.StringIO()
    w = csv.writer(uscita, delimiter=";", lineterminator="\r\n")
    w.writerow(d.dettaglio.colonne)
    for riga in d.dettaglio.righe:
        w.writerow([_semplice(c.valore) if isinstance(c, Numero) else _innocuo(c or "") for c in riga])
    return uscita.getvalue().encode("utf-8-sig")


def _xlsx(d: Documento) -> bytes:
    F = xlsx.Cella
    testa = [[F(d.titolo, grassetto=True)], *([F(k, grassetto=True), F(v)] for k, v in d.dati)]
    testa += [[F(a)] for a in d.avvisi]

    def tabella(t: Tabella, unita: bool) -> list[list[xlsx.Cella]]:
        righe = [[F(c, grassetto=True, a_capo=True) for c in t.colonne]]
        for r in t.righe:
            righe.append(
                [
                    F(c.valore, cifre=c.cifre, unita=c.unita if unita else "")
                    if isinstance(c, Numero)
                    else F(c, a_capo=True)
                    for c in r
                ]
            )
        return righe

    report = list(testa)
    for t in d.tabelle:
        report += [[], [F(t.titolo, grassetto=True)], *tabella(t, True), *([F(n)] for n in t.note)]
    fogli = [
        xlsx.FoglioNuovo("Report", report, [46, 22, 22, 22, 22, 22, 22, 22]),
        xlsx.FoglioNuovo("Dettaglio", tabella(d.dettaglio, False), [18] * len(d.dettaglio.colonne)),
        xlsx.FoglioNuovo("Definizioni", tabella(d.definizioni, False), [40, 100, 16, 20]),
    ]
    return xlsx.scrivi_fogli(fogli)


COLONNE_PER_PAGINA = 7


def _pdf(d: Documento) -> bytes:
    f = pdf.Foglio(d.titolo, d.creato)
    f.titolo(d.titolo)
    for k, v in d.dati:
        f.testo(f"{k}: {v}")
    for a in d.avvisi:
        f.testo(a, grassetto=a.startswith("Attenzione"))
    for t in [*d.tabelle, d.definizioni]:
        # troppe colonne per la pagina: piu tabelle, con la prima colonna ripetuta
        passo = COLONNE_PER_PAGINA - 1
        altre = list(range(1, len(t.colonne)))
        gruppi = [altre[i : i + passo] for i in range(0, len(altre), passo)]
        for i, g in enumerate(gruppi):
            quali = [0, *g]
            f.tabella(
                t.titolo if i == 0 else f"{t.titolo} (continua)",
                [t.colonne[c] for c in quali],
                [
                    [("" if r[c] is None else str(r[c]), isinstance(r[c], Numero)) for c in quali]
                    for r in t.righe
                ],
                [3.0 if c < t.larghe else 1.0 for c in quali],
            )
        for n in t.note:
            f.testo(n)
    return f.chiudi()
