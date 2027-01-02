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
from datetime import datetime, timedelta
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


@dataclass(frozen=True)
class Momento:
    """Data, con o senza l'ora, gia nel fuso della sede: in Excel e una data vera, che si ordina e si filtra."""

    quando: datetime
    ora: bool = True

    def __str__(self) -> str:
        return self.quando.strftime("%d/%m/%Y %H:%M" if self.ora else "%d/%m/%Y")

    @property
    def seriale(self) -> float:
        """Giorni dal 30/12/1899, come li conta un foglio di calcolo."""
        passati = self.quando.replace(tzinfo=None) - datetime(1899, 12, 30)
        return round(passati / timedelta(days=1), 8) if self.ora else float(passati.days)


Cella = str | Numero | Momento | None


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


@dataclass
class Elenco:
    """Righe di lavoro scelte da chi scarica (W-HUB-013): una tabella sola, senza calcoli. `pesi`: larghezza di ogni colonna."""

    titolo: str
    dati: list[tuple[str, str]]
    avvisi: list[str]
    colonne: Sequence[str]
    pesi: Sequence[float]
    righe: list[list[Cella]]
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


def _testo_csv(c: Cella) -> str:
    if isinstance(c, Numero):
        return _semplice(c.valore)
    return str(c) if isinstance(c, Momento) else _innocuo(c or "")


def _csv(d: Documento) -> bytes:
    """Punto e virgola, virgola decimale e BOM: Excel in italiano lo apre senza chiedere niente. Un valore che manca e una cella vuota."""
    return _righe_csv(d.dettaglio.colonne, d.dettaglio.righe)


def _righe_csv(colonne: Sequence[str], righe: list[list[Cella]]) -> bytes:
    uscita = io.StringIO()
    w = csv.writer(uscita, delimiter=";", lineterminator="\r\n")
    w.writerow(colonne)
    for riga in righe:
        w.writerow([_testo_csv(c) for c in riga])
    return uscita.getvalue().encode("utf-8-sig")


def _cella_xlsx(c: Cella, unita: bool) -> xlsx.Cella:
    if isinstance(c, Numero):
        return xlsx.Cella(c.valore, cifre=c.cifre, unita=c.unita if unita else "")
    if isinstance(c, Momento):
        return xlsx.Cella(c.seriale, formato="dd/mm/yyyy hh:mm" if c.ora else "dd/mm/yyyy")
    return xlsx.Cella(c, a_capo=True)


def _xlsx(d: Documento) -> bytes:
    F = xlsx.Cella
    testa = [[F(d.titolo, grassetto=True)], *([F(k, grassetto=True), F(v)] for k, v in d.dati)]
    testa += [[F(a)] for a in d.avvisi]

    def tabella(t: Tabella, unita: bool) -> list[list[xlsx.Cella]]:
        righe = [[F(c, grassetto=True, a_capo=True) for c in t.colonne]]
        for r in t.righe:
            righe.append([_cella_xlsx(c, unita) for c in r])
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


def scrivi_elenco(e: Elenco, formato: Formato) -> bytes:
    """Le stesse righe nei tre formati. In Excel la tabella comincia dalla prima riga, per filtrarla; periodo e filtri stanno nell'altro foglio."""
    if formato == "csv":
        return _righe_csv(e.colonne, e.righe)
    if formato == "xlsx":
        F = xlsx.Cella
        righe = [[F(c, grassetto=True, a_capo=True) for c in e.colonne]]
        righe += [[_cella_xlsx(c, False) for c in r] for r in e.righe]
        info = [
            [F(e.titolo, grassetto=True)],
            *([F(k, grassetto=True), F(v, a_capo=True)] for k, v in e.dati),
        ]
        info += [[F(a)] for a in e.avvisi]
        return xlsx.scrivi_fogli(
            [
                xlsx.FoglioNuovo("Dati", righe, [round(18 * p) for p in e.pesi]),
                xlsx.FoglioNuovo("Informazioni", info, [24, 90]),
            ]
        )
    f = pdf.Foglio(e.titolo, e.creato)
    f.titolo(e.titolo)
    for k, v in e.dati:
        f.testo(f"{k}: {v}")
    for a in e.avvisi:
        f.testo(a)
    if any(isinstance(c, str) and not c.isascii() and pdf.perde(c) for r in e.righe for c in r):
        f.testo(
            "Attenzione: un PDF non sa scrivere alcuni caratteri e al loro posto c'è «?». In Excel e in CSV i testi sono interi."
        )
    f.tabella(
        "Righe",
        e.colonne,
        [[("" if c is None else str(c), isinstance(c, Numero)) for c in r] for r in e.righe],
        e.pesi,
    )
    return f.chiudi()
