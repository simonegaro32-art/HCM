"""Cache selettiva locale (W-ARC-011, REQ-ARC-011; HCM-05 ARCH-VAL-016; HCM-10 INF-013).

- Solo letture di supporto (es. disponibilità mostrate in UI): la conferma non legge mai dalla cache,
  la decide il database (vincolo di esclusione in integrity.conferma).
- Chiave = (tenant, ambito, chiave): un tenant non può ricevere voci di un altro.
- Limiti: numero massimo di voci (LRU) e durata (TTL). Valori provvisori, da misurare (TBD-25).
- Invalidazione su evento: gli eventi dell'outbox svuotano l'ambito interessato del tenant.
- Guasto della cache: si legge dalla fonte; un errore della cache non restituisce mai dati vecchi.
- Valkey escluso salvo benchmark (HCM-05): la cache è in memoria del processo.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Hashable, Iterable
from dataclasses import dataclass
from typing import Any

from hcm_backend import osservabilita

Chiave = tuple[uuid.UUID, str, Hashable]
# Quali ambiti invalida ciascun tipo di evento dell'outbox.
INVALIDAZIONI: dict[str, tuple[str, ...]] = {
    "prenotazione.confermata": ("disponibilita",),
    "prenotazione.annullata": ("disponibilita",),
    "prenotazione.non_fattibile": ("disponibilita",),
}


@dataclass(frozen=True)
class Evento:
    tenant_id: uuid.UUID
    tipo: str


class CacheLocale:
    def __init__(
        self, max_voci: int = 1024, ttl_secondi: float = 30.0, orologio: Callable[[], float] | None = None
    ):
        self.max_voci = max_voci
        self.ttl = ttl_secondi
        self._orologio = orologio or time.monotonic
        self._voci: OrderedDict[Chiave, tuple[float, Any]] = OrderedDict()
        self._lock = threading.Lock()

    def _get(self, chiave: Chiave) -> tuple[bool, Any]:
        with self._lock:
            voce = self._voci.get(chiave)
            if voce is None:
                return False, None
            scade, valore = voce
            if self._orologio() >= scade:
                del self._voci[chiave]
                return False, None
            self._voci.move_to_end(chiave)
            return True, valore

    def _set(self, chiave: Chiave, valore: Any) -> None:
        with self._lock:
            self._voci[chiave] = (self._orologio() + self.ttl, valore)
            self._voci.move_to_end(chiave)
            while len(self._voci) > self.max_voci:
                self._voci.popitem(last=False)

    def invalida(self, tenant_id: uuid.UUID, ambito: str) -> int:
        with self._lock:
            via = [k for k in self._voci if k[0] == tenant_id and k[1] == ambito]
            for k in via:
                del self._voci[k]
            return len(via)

    def invalida_tenant(self, tenant_id: uuid.UUID) -> int:
        """Toglie TUTTE le voci dell'azienda, di ogni ambito (disattivazione o riattivazione, W-CFG-009).
        Le altre aziende non si toccano. Restituisce quante voci ha tolto."""
        with self._lock:
            via = [k for k in self._voci if k[0] == tenant_id]
            for k in via:
                del self._voci[k]
            return len(via)

    def applica_eventi(self, eventi: Iterable[Evento]) -> None:
        for e in eventi:
            for ambito in INVALIDAZIONI.get(e.tipo, ()):
                self.invalida(e.tenant_id, ambito)

    def __len__(self) -> int:
        return len(self._voci)

    async def leggi[T](
        self, tenant_id: uuid.UUID, ambito: str, chiave: Hashable, fonte: Callable[[], Awaitable[T]]
    ) -> T:
        """Valore dalla cache se valido, altrimenti dalla fonte. Un guasto della cache porta alla fonte."""
        k: Chiave = (tenant_id, ambito, chiave)
        try:
            trovato, valore = self._get(k)
        except Exception as exc:
            osservabilita.log().warning("cache.guasto_lettura", ambito=ambito, errore=exc.__class__.__name__)
            return await fonte()
        if trovato:
            return valore  # type: ignore[no-any-return]
        valore = await fonte()
        try:
            self._set(k, valore)
        except Exception as exc:
            osservabilita.log().warning(
                "cache.guasto_scrittura", ambito=ambito, errore=exc.__class__.__name__
            )
        return valore
