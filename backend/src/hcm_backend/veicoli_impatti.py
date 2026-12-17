"""Impatti di un'indisponibilita manuale su un veicolo gia prenotato (W-VEH-008; REQ-VEH-008,
CA-VEH-008-01, TV-VEH-008; BR-VEH-005, BR-ORG-006; HCM-06 §11 «Import Excel / indisponibilita manuale»).

Regole pure, senza database, che le rotte di prenotazione useranno quando esisteranno gli impegni dei
veicoli (occupazioni di W-VEH-001, ondata 5) e le visite confermate (M06):

- La registrazione dell'indisponibilita NON dipende da queste regole: avviene subito e comunque
  (W-VEH-002, `POST .../unavailability` senza `If-Match`, UI-RES-07). Qui si calcola solo cosa diventa in
  conflitto DOPO.
- `impegni_in_conflitto`: gli impegni del veicolo che non sono piu eseguibili, con lo STESSO predicato della
  disponibilita (`veicoli.disponibile`): un impegno `[inizio, fine)` e in conflitto se il veicolo non e attivo
  o se un blocco non annullato vi si sovrappone. Restituisce una lista nuova ordinata: gli impegni non si
  modificano mai (nessun cambio silente, nessuna cancellazione automatica: BR-VEH-005).
- `veicoli_alternativi`: per un impegno in conflitto, fino a TRE veicoli della stessa sede disponibili per
  tutto l'intervallo (HCM-06 §11, «fino a tre scenari»), in ordine stabile per codice. Sono PROPOSTE: la
  scelta resta a chi approva (CA-VEH-008-01, «alternative da approvare»). Il chiamante passa solo veicoli
  della sede dell'impegno (un veicolo non cambia mai sede, HCM-07:140) e senza i blocchi annullati.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime

from hcm_backend.veicoli import disponibile

MASSIMO_ALTERNATIVE = 3

Blocco = tuple[datetime, datetime | None]


@dataclass(frozen=True)
class Impegno:
    """Un uso pianificato del veicolo `[inizio, fine)`; `confermato` distingue le visite gia confermate
    (la conferma resta distinta dalla fattibilita corrente, BR-ORG-006)."""

    id: uuid.UUID
    inizio: datetime
    fine: datetime
    confermato: bool = False

    def __post_init__(self) -> None:
        if not self.inizio < self.fine:
            raise ValueError("impegno vuoto")


@dataclass(frozen=True)
class StatoVeicolo:
    """Quello che serve all'oracolo: stato e blocchi NON annullati (fine None = senza fine nota)."""

    codice: str
    stato: str
    blocchi: tuple[Blocco, ...] = field(default_factory=tuple)


def impegni_in_conflitto(veicolo: StatoVeicolo, impegni: Iterable[Impegno]) -> list[Impegno]:
    """Impegni non piu eseguibili con lo stato e i blocchi attuali, ordinati per inizio e id."""
    return sorted(
        (i for i in impegni if not disponibile(veicolo.stato, veicolo.blocchi, i.inizio, i.fine)),
        key=lambda i: (i.inizio, i.id),
    )


def veicoli_alternativi(
    impegno: Impegno, candidati: Mapping[uuid.UUID, StatoVeicolo], escluso: uuid.UUID
) -> list[uuid.UUID]:
    """Fino a `MASSIMO_ALTERNATIVE` veicoli disponibili per tutto l'impegno, escluso quello bloccato,
    ordinati per codice (senza distinzione di maiuscole) e poi per id."""
    liberi = [
        (s.codice.lower(), vid)
        for vid, s in candidati.items()
        if vid != escluso and disponibile(s.stato, s.blocchi, impegno.inizio, impegno.fine)
    ]
    return [vid for _, vid in sorted(liberi)[:MASSIMO_ALTERNATIVE]]
