"""Adattatori delle integrazioni esterne (W-ARC-016, REQ-ARC-016; HCM-05 ARC-DES-021, ARCH-VAL-017).

- Un adattatore per servizio (routes, geocodifica, email, push, storage), dentro il monolite/worker,
  con un solo fornitore: nessun cambio automatico di fornitore.
- Timeout, retry limitato con backoff solo per errori transitori, circuit breaker per servizio:
  il guasto di un provider degrada solo le funzioni che lo usano.
- Costi: ogni chiamata conta le proprie unità di costo in una metrica; l'aumento genera un allarme
  (regola ProviderCostiInAumento) ma non blocca mai le chiamate: nessun cutoff economico automatico.
- Dati insufficienti (provider giù o stima scaduta) impediscono le conferme che ne dipendono.
- In M02 esistono solo provider finti: nessuna chiave o chiamata reale (TBD-25, DEC-09).
"""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, Protocol

from prometheus_client import Counter, Gauge

from hcm_backend import osservabilita

CHIAMATE = Counter("hcm_provider_chiamate", "Chiamate ai provider esterni", ["servizio", "esito"])
COSTO = Counter("hcm_provider_unita_costo", "Unità di costo consumate dai provider", ["servizio"])
# Con piu processi vale il peggiore fra quelli vivi (DEC-217).
DISPONIBILE = Gauge(
    "hcm_provider_disponibile",
    "1 se il circuito del provider è chiuso",
    ["servizio"],
    multiprocess_mode="livemin",
)


class ErroreProvider(Exception):
    """Errore restituito dal provider."""


class ErroreTransitorioProvider(ErroreProvider):
    """Errore che può risolversi riprovando (rete, 5xx, quota temporanea)."""


class ProviderNonDisponibile(Exception):
    """Il servizio non è utilizzabile ora: la funzione che ne dipende si degrada."""


class DatiInsufficienti(Exception):
    """Manca un dato valido (es. stima di percorrenza): nessuna conferma che ne dipende."""


class Provider(Protocol):
    nome: str

    async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]: ...


class CircuitBreaker:
    """Chiuso → aperto dopo `soglia` errori consecutivi; dopo `riapertura` secondi una prova (semiaperto)."""

    def __init__(
        self, soglia: int = 5, riapertura: float = 30.0, orologio: Callable[[], float] | None = None
    ):
        self.soglia, self.riapertura = soglia, riapertura
        self._orologio = orologio or time.monotonic
        self.errori = 0
        self.aperto_dal: float | None = None

    @property
    def aperto(self) -> bool:
        return self.aperto_dal is not None and self._orologio() - self.aperto_dal < self.riapertura

    def successo(self) -> None:
        self.errori, self.aperto_dal = 0, None

    def errore(self) -> None:
        self.errori += 1
        if self.errori >= self.soglia:
            self.aperto_dal = self._orologio()


@dataclass(frozen=True)
class Politica:
    """Valori provvisori (TBD-25), da tarare con i termini e le misure di ciascun provider."""

    timeout: float = 5.0
    tentativi: int = 3
    backoff_base: float = 0.2
    soglia_circuito: int = 5
    riapertura_circuito: float = 30.0
    unita_costo_per_chiamata: float = 1.0


class Adattatore:
    def __init__(
        self,
        servizio: str,
        provider: Provider,
        politica: Politica | None = None,
        orologio: Callable[[], float] | None = None,
        attesa: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.servizio, self.provider = servizio, provider
        self.politica = politica or Politica()
        self.circuito = CircuitBreaker(
            self.politica.soglia_circuito, self.politica.riapertura_circuito, orologio
        )
        self._attesa = attesa
        DISPONIBILE.labels(servizio).set(1)

    def _conta(self, esito: str) -> None:
        CHIAMATE.labels(self.servizio, esito).inc()
        DISPONIBILE.labels(self.servizio).set(0 if self.circuito.aperto else 1)

    async def chiama(self, operazione: str, dati: dict[str, Any], unita: int = 1) -> dict[str, Any]:
        """Chiamata con timeout, retry limitato e circuit breaker. Mai dentro una transazione di conferma.
        `unita` = elementi fatturabili della chiamata (per esempio le tratte), per la metrica dei costi."""
        if self.circuito.aperto:
            self._conta("circuito_aperto")
            raise ProviderNonDisponibile(self.servizio)
        p = self.politica
        for tentativo in range(1, p.tentativi + 1):
            COSTO.labels(self.servizio).inc(p.unita_costo_per_chiamata * unita)
            try:
                risposta = await asyncio.wait_for(self.provider.esegui(operazione, dati), p.timeout)
            except (TimeoutError, ErroreTransitorioProvider) as exc:
                esito = "timeout" if isinstance(exc, TimeoutError) else "errore_transitorio"
                self.circuito.errore()
                self._conta(esito)
                osservabilita.log().warning(
                    "provider.errore",
                    servizio=self.servizio,
                    operazione=operazione,
                    esito=esito,
                    tentativo=tentativo,
                )
                if self.circuito.aperto or tentativo == p.tentativi:
                    raise ProviderNonDisponibile(self.servizio) from None
                ritardo = p.backoff_base * 2 ** (tentativo - 1) * (1 + random.random() / 2)  # noqa: S311
                await self._attesa(ritardo)
                continue
            except ErroreProvider:
                self._conta("errore")  # errore permanente (dato non valido): nessun retry
                raise
            self.circuito.successo()
            self._conta("ok")
            return risposta
        raise ProviderNonDisponibile(self.servizio)  # pragma: no cover


@dataclass(frozen=True)
class Stima:
    minuti: float
    calcolata_il: float


def stima_valida(stima: Stima | None, ora: float, validita_secondi: float = 900.0) -> Stima:
    """Una conferma che dipende da una stima richiede una stima presente e fresca (ARCH-VAL-017)."""
    if stima is None or ora - stima.calcolata_il > validita_secondi:
        raise DatiInsufficienti("stima di percorrenza assente o scaduta")
    return stima


async def stima_percorrenza(
    routes: Adattatore, origine: str, destinazione: str, ora: Callable[[], float] = time.time
) -> Stima | None:
    """Stima dal servizio routes. Se il provider non è disponibile restituisce None (funzione degradata)."""
    try:
        r = await routes.chiama("stima", {"origine": origine, "destinazione": destinazione})
    except ProviderNonDisponibile:
        return None
    return Stima(float(r["minuti"]), ora())
