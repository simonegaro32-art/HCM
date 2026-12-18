"""Tempi di viaggio della pianificazione: matrice FINTA deterministica (W-HUB-006; DEC-88, DEC-98 p.2-3; HCM-14:42, 57).

Regole PURE, senza database, orologio ne rete. La matrice e dichiarata NON REALE: serve a provare slot, conferma e
validatore con tempi ripetibili; nessuna chiamata a Google ne ad altri servizi a consumo (DEC-09). Il provider vero
(TBD-25) arrivera dietro lo stesso `Adattatore` (`integrazioni.py`), senza cambiare le regole.

Formula (DEC-98 p.3), per due punti `a` e `b`:
- distanza equirettangolare in km (raggio terrestre 6371,0088 km), mai negativa;
- minuti = arrotondamento PER ECCESSO di `2 x km`; ASIMMETRIA: +1 minuto in un solo verso (da `a` a `b` quando
  `a < b` nell'ordine lessicografico delle coordinate), 0 nel verso opposto; due punti uguali: 0 minuti, senza
  asimmetria;
- fascia di punta: +20 % (ancora per eccesso, in interi) se l'istante di RIFERIMENTO del tratto cade, nell'ora
  LOCALE della sede, fra le 7 e le 9 oppure fra le 17 e le 19 (estremo finale escluso). Il riferimento e l'istante
  di arrivo al domicilio per l'andata e l'istante di partenza dal domicilio per il ritorno (dichiarato, non
  circolare: la partenza dell'andata dipende dal viaggio stesso).

Coordinate ASSENTI (`None`, sede o domicilio): il viaggio NON esiste, mai zero: `minuti` solleva
`DatiNonDisponibili`, `minuti_o_nessuno` restituisce `None` e la ricerca di slot chiude con `DATA_UNAVAILABLE`
(DEC-98 p.2). Nessun punto e inventato. `Punto` ha `x` (gradi est) e `y` (gradi nord).
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from zoneinfo import ZoneInfo

from hcm_backend.integrazioni import Adattatore, ErroreProvider, ProviderNonDisponibile

DATA_UNAVAILABLE = "DATA_UNAVAILABLE"
RAGGIO_KM = 6371.0088
FASCE_DI_PUNTA = ((7, 9), (17, 19))  # ore locali, [da, a)
NOME_PROVIDER = "matrice_finta"


class DatiNonDisponibili(Exception):
    """Mancano le coordinate di un estremo: nessun tempo di viaggio (mai zero)."""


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


def minuti_o_nessuno(a: Punto | None, b: Punto | None, riferimento: datetime, fuso: str) -> int | None:
    try:
        return minuti(a, b, riferimento, fuso)
    except DatiNonDisponibili:
        return None


class MatriceFinta:
    """Provider finto dietro `Adattatore`: operazione `viaggio` con `da`/`a` come `[x, y]`, `riferimento` ISO e `fuso`."""

    nome = NOME_PROVIDER

    async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]:
        if operazione != "viaggio":
            raise ErroreProvider("operazione non supportata")
        da, a = dati.get("da"), dati.get("a")
        punti = [Punto(*p) if p is not None else None for p in (da, a)]
        try:
            m = minuti(punti[0], punti[1], datetime.fromisoformat(dati["riferimento"]), dati["fuso"])
        except DatiNonDisponibili:
            raise ErroreProvider(DATA_UNAVAILABLE) from None
        return {"minuti": m, "fonte": NOME_PROVIDER}


async def minuti_da_adattatore(
    adattatore: Adattatore, a: Punto | None, b: Punto | None, riferimento: datetime, fuso: str
) -> int | None:
    """Stesso risultato di `minuti_o_nessuno` ma attraverso l'`Adattatore` (timeout, retry, circuit breaker).
    `None` se mancano le coordinate (il provider non si chiama nemmeno) o il provider non e disponibile. MAI da
    dentro la transazione di conferma: i viaggi si ricalcolano PRIMA (DoR M06 §7.4)."""
    if a is None or b is None:
        return None
    try:
        r = await adattatore.chiama(
            "viaggio",
            {"da": [a.x, a.y], "a": [b.x, b.y], "riferimento": riferimento.isoformat(), "fuso": fuso},
        )
    except (ProviderNonDisponibile, ErroreProvider):
        return None
    return int(r["minuti"])
