"""Tempi di viaggio della pianificazione (W-HUB-006, W-OPT-013, W-OPT-016; REQ-OPT-013/016; MAT-005, MAT-006; DEC-88,
DEC-98 p.2-3, DEC-122, DEC-123; HCM-14:42, 57).

Regole PURE, senza database, orologio ne rete. Chi cerca, valida o ricompone un giro chiede i minuti a `SedeDati.tempi`
(`Tempi`), mai a una formula: le stime vengono dal servizio dietro l'`Adattatore` e le legge `stime.py`.

Tempi (DEC-122):
- una stima vale per una tratta, in una direzione, per l'ora locale di partenza (`ora_di_partenza`): traffico previsto a
  quell'ora. Si conosce l'arrivo e non la partenza (dalla sede alla prima visita)? Si prende il valore maggiore fra l'ora di
  arrivo e l'ora in cui si parte davvero;
- le tratte di un giro GIA confermato tengono i minuti con cui e stato confermato (`TempiNoti.confermati`): una stima
  nuova non rende dubbia una visita gia concordata. Vale solo per la stessa tratta fra le stesse visite agli stessi orari;
- una stima assente o scaduta non e mai zero e non ha un valore di ripiego: `DatiNonDisponibili`.

Richieste solo per le tratte che servono (`Raccolta`): il calcolo gira una prima volta segnando le tratte che gli mancano
(viste come 0 minuti, quindi nessuna tratta utile sfugge), si chiedono quelle e si ricomincia. Un esito ottenuto con una
tratta mancante non esce mai: `esigi_completi` ferma ogni scrittura.

Matrice FINTA, dichiarata NON REALE: serve a provare slot, conferma e validatore con tempi ripetibili; nessuna chiamata a
Google ne ad altri servizi a consumo (DEC-09, TBD-25). Formula (DEC-98 p.3), per due punti `a` e `b`:
- distanza equirettangolare in km (raggio terrestre 6371,0088 km), mai negativa;
- minuti = arrotondamento PER ECCESSO di `2 x km`; ASIMMETRIA: +1 minuto in un solo verso (da `a` a `b` quando
  `a < b` nell'ordine lessicografico delle coordinate), 0 nel verso opposto; due punti uguali: 0 minuti, senza
  asimmetria;
- fascia di punta: +20 % (ancora per eccesso, in interi) se la partenza cade, nell'ora LOCALE della sede, fra le 7 e le 9
  oppure fra le 17 e le 19 (estremo finale escluso).

`Punto` ha `x` (gradi est) e `y` (gradi nord). Nessun punto e inventato.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import math
import uuid
from collections.abc import Callable, Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from hcm_backend.integrazioni import ErroreProvider

DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
RAGGIO_KM = 6371.0088
FASCE_DI_PUNTA = ((7, 9), (17, 19))  # ore locali, [da, a)
NOME_PROVIDER = "matrice_finta"


class DatiNonDisponibili(Exception):
    """Mancano le coordinate di un estremo o una stima valida: nessun tempo di viaggio (mai zero)."""


@dataclass(frozen=True, order=True)
class Punto:
    x: float  # gradi est, -180..180
    y: float  # gradi nord, -90..90

    def __post_init__(self) -> None:
        if not (-180 <= self.x <= 180 and -90 <= self.y <= 90):
            raise ValueError("coordinate fuori intervallo")


def distanza_km(a: Punto, b: Punto) -> float:
    medio = math.radians((a.y + b.y) / 2)
    dx = math.radians(b.x - a.x) * math.cos(medio) * RAGGIO_KM
    dy = math.radians(b.y - a.y) * RAGGIO_KM
    return math.hypot(dx, dy)


def in_punta(riferimento: datetime, fuso: str) -> bool:
    if riferimento.tzinfo is None:
        raise ValueError("istante senza fuso")
    ora = riferimento.astimezone(ZoneInfo(fuso)).hour
    return any(da <= ora < a for da, a in FASCE_DI_PUNTA)


def minuti(a: Punto | None, b: Punto | None, riferimento: datetime, fuso: str) -> int:
    """Minuti interi di viaggio da `a` a `b` (matrice finta). `DatiNonDisponibili` se manca un estremo."""
    if a is None or b is None:
        raise DatiNonDisponibili
    if a == b:
        return 0
    base = math.ceil(round(2 * distanza_km(a, b), 9))
    if a < b:
        base += 1
    if in_punta(riferimento, fuso):
        base = -(-base * 12 // 10)  # +20 % per eccesso, in interi
    return base


# --- Tempi usati dalle regole ------------------------------------------------------------------------------------------

# Le due visite agli estremi di una tratta (occorrenze); None = la sede.
Estremi = tuple[uuid.UUID | None, uuid.UUID | None]
# Come una stima sta nel database: impronta di origine e di destinazione, ora di partenza.
ChiaveStima = tuple[str, str, datetime]


def ora_di_partenza(istante: datetime, fuso: str) -> datetime:
    """L'inizio (UTC) dell'ora locale in cui si parte: la fascia per cui si chiede e si riusa una stima."""
    if istante.tzinfo is None:
        raise ValueError("istante senza fuso")
    locale = istante.astimezone(ZoneInfo(fuso))
    dentro = timedelta(minutes=locale.minute, seconds=locale.second, microseconds=locale.microsecond)
    return istante.astimezone(UTC) - dentro


@dataclass(frozen=True, order=True)
class Tratta:
    """Cio che si chiede al servizio: due punti e un'ora di partenza. Nient'altro (API-026)."""

    da: Punto
    a: Punto
    partenza: datetime


class Tempi:
    """Minuti nominali di viaggio, senza margine. Questa classe non conosce nessuna stima."""

    def __init__(self, fuso: str) -> None:
        self.fuso = fuso

    def _stima(self, t: Tratta) -> int:
        raise DatiNonDisponibili

    def _confermato(self, a: Punto, b: Punto, fra: Estremi, istante: datetime) -> int | None:
        return None

    def partendo(self, a: Punto | None, b: Punto | None, partenza: datetime, fra: Estremi) -> int:
        """Da `a` a `b` partendo a `partenza`."""
        if a is None or b is None:
            raise DatiNonDisponibili
        if a == b:
            return 0
        confermato = self._confermato(a, b, fra, partenza)
        if confermato is not None:
            return confermato
        return self._stima(Tratta(a, b, ora_di_partenza(partenza, self.fuso)))

    def arrivando(self, a: Punto | None, b: Punto | None, arrivo: datetime, fra: Estremi) -> int:
        """Da `a` a `b` per essere li ad `arrivo`. La partenza dipende dal viaggio: se cade in un'ora diversa da quella
        di arrivo si prende la stima maggiore (due richieste al massimo). Il margine della sede, che anticipa ancora la
        partenza, qui non conta: e gia tempo in piu sulla tratta."""
        if a is None or b is None:
            raise DatiNonDisponibili
        if a == b:
            return 0
        confermato = self._confermato(a, b, fra, arrivo)
        if confermato is not None:
            return confermato
        m = self._stima(Tratta(a, b, ora_di_partenza(arrivo, self.fuso)))
        prima = self._stima(Tratta(a, b, ora_di_partenza(arrivo - timedelta(minutes=m), self.fuso)))
        return max(m, prima)


class TempiMatrice(Tempi):
    """La matrice finta usata direttamente, senza servizio ne scadenze: solo per le prove delle regole pure."""

    def _stima(self, t: Tratta) -> int:
        return minuti(t.da, t.a, t.partenza, self.fuso)


@dataclass
class Raccolta:
    """Le tratte che un calcolo ha cercato senza trovarle."""

    mancanti: set[Tratta] = field(default_factory=set)
    fuso: str = "UTC"  # della sede che le ha chieste


class StimeMancanti(Exception):
    """Il calcolo ha usato tratte senza stima: la transazione torna indietro, si chiedono le stime e si riprova."""


_RACCOLTA: ContextVar[Raccolta | None] = ContextVar("hcm_raccolta_viaggi", default=None)


@contextmanager
def raccolta() -> Iterator[Raccolta]:
    """Dentro il blocco i `TempiNoti` creati segnano le tratte mancanti invece di fermarsi alla prima."""
    r = Raccolta()
    segno = _RACCOLTA.set(r)
    try:
        yield r
    finally:
        _RACCOLTA.reset(segno)


def esigi_completi() -> None:
    """Prima di scrivere o di restituire un esito: `StimeMancanti` se il calcolo ha visto una tratta senza stima."""
    r = _RACCOLTA.get()
    if r is not None and r.mancanti:
        raise StimeMancanti


class TempiNoti(Tempi):
    """Le stime valide lette dal database, per la chiave che `chiave` da a ogni tratta, e i minuti dei giri confermati."""

    def __init__(
        self,
        fuso: str,
        chiave: Callable[[Tratta], ChiaveStima],
        stime: Mapping[ChiaveStima, int],
        confermati: Mapping[tuple[Punto, Punto, Estremi, datetime], int],
    ) -> None:
        super().__init__(fuso)
        self.chiave, self.stime, self.confermati = chiave, stime, confermati
        self.raccolta = _RACCOLTA.get()

    def _confermato(self, a: Punto, b: Punto, fra: Estremi, istante: datetime) -> int | None:
        return self.confermati.get((a, b, fra, istante))

    def _stima(self, t: Tratta) -> int:
        trovata = self.stime.get(self.chiave(t))
        if trovata is not None:
            return trovata
        if self.raccolta is None:
            raise DatiNonDisponibili
        self.raccolta.mancanti.add(t)
        self.raccolta.fuso = self.fuso
        return 0


# --- Servizio finto -----------------------------------------------------------------------------------------------------


class MatriceFinta:
    """Provider finto dietro `Adattatore`: operazione `stime` (HCM-08 `estimate(legs, departure_times)`) con `fuso` e
    `tratte` = `[{da, a, partenza}]`, punti come `[x, y]`. Risponde nello stesso ordine con secondi e metri."""

    nome = NOME_PROVIDER

    async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]:
        if operazione != "stime":
            raise ErroreProvider("operazione non supportata")
        esito = []
        for t in dati["tratte"]:
            a, b = Punto(*t["da"]), Punto(*t["a"])
            m = minuti(a, b, datetime.fromisoformat(t["partenza"]), dati["fuso"])
            esito.append({"secondi": m * 60, "metri": round(distanza_km(a, b) * 1000)})
        return {"tratte": esito}
