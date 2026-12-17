"""Proposta di assegnazione automatica dei veicoli (W-VEH-001; REQ-VEH-001, CA-VEH-001-01, TV-VEH-001;
HCM-03 BR-VEH-001, BR-TIM-007; HCM-06 MAT-009; DAT-013 «gli output sono candidati senza effetto sulle
prenotazioni»).

Regola PURA, senza database, orologio ne rete. Riceve gli usi da coprire (un blocco di percorso con la sua
sede e l'intervallo di occupazione del mezzo, viaggi e rientro compresi) e i veicoli candidati con lo stato,
i blocchi non annullati e le occupazioni attive gia confermate; restituisce una PROPOSTA:

- solo veicoli della STESSA sede dell'uso (un veicolo non cambia mai sede, HCM-07:140; CA-VEH-001-01:
  «un veicolo di altra sede non e usato automaticamente»), nessuna preassegnazione fissa agli operatori;
- un veicolo e libero per l'uso se e attivo, nessun blocco vi si sovrappone (`veicoli.disponibile`, lo stesso
  predicato di W-VEH-002/008) e nessuna occupazione gia confermata ne alcun altro uso della stessa proposta
  vi si sovrappone (nessuna sovrapposizione di utilizzo, viaggi compresi: l'intervallo li contiene);
- ordine stabile: usi per inizio, fine e id; veicoli per codice (senza distinzione di maiuscole) e id; a
  ciascun uso il primo veicolo libero. Non e un ottimo: l'ottimizzazione e del motore di M06. E una soluzione
  valida, ripetibile e verificabile;
- un uso senza veicolo libero resta NON assegnato con il codice D14 `veicolo_indisponibile` (DEC-80): mai un
  veicolo di un'altra sede, mai un mezzo gia occupato;
- la proposta `richiede_conferma` SEMPRE: nulla e prenotato finche un Amministrativo non conferma, e la
  conferma (`occupazioni.conferma`) riverifica tutto sul database con il vincolo di esclusione. Con due usi
  simultanei e un solo veicolo la proposta ne assegna uno; anche forzando, il database rifiuta il secondo.

Il rientro reale (W-VEH-007, `veicoli_rientri.rientro_reale`) serve all'ESEGUIBILITA del giorno stesso: la
proposta futura puo basarsi sull'occupazione pianificata (MAT-009, HCM-07 DAT-011); la verifica di
eseguibilita con il rientro reale e del flusso del giorno (M06/M08).

Dati: solo UUID, istanti e codici di veicolo per l'ordinamento; nessuna targa, nessun nome di persona.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from hcm_backend.veicoli import disponibile

Intervallo = tuple[datetime, datetime]


def _sovrapposti(a: Intervallo, b: Intervallo) -> bool:
    return a[0] < b[1] and b[0] < a[1]


@dataclass(frozen=True)
class Uso:
    """Un uso del mezzo da coprire: blocco di percorso `[inizio, fine)` della sede."""

    id: uuid.UUID
    sede: uuid.UUID
    inizio: datetime
    fine: datetime

    def __post_init__(self) -> None:
        if not self.inizio < self.fine:
            raise ValueError("uso vuoto")

    @property
    def intervallo(self) -> Intervallo:
        return self.inizio, self.fine


@dataclass(frozen=True)
class VeicoloCandidato:
    """Quello che serve alla proposta: sede, codice, stato, blocchi NON annullati (fine None = senza fine
    nota) e occupazioni ATTIVE gia confermate."""

    codice: str
    sede: uuid.UUID
    stato: str
    blocchi: tuple[tuple[datetime, datetime | None], ...] = field(default_factory=tuple)
    occupazioni: tuple[Intervallo, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class Proposta:
    """Uso -> veicolo proposto; usi non coperti con il codice D14. Sempre da confermare."""

    assegnazioni: Mapping[uuid.UUID, uuid.UUID]
    non_assegnati: Mapping[uuid.UUID, Literal["veicolo_indisponibile"]]
    richiede_conferma: Literal[True] = True


def libero(veicolo: VeicoloCandidato, uso: Uso, gia_proposti: Iterable[Intervallo] = ()) -> bool:
    """Vero se il veicolo puo coprire l'uso: stessa sede, disponibile, nessuna occupazione sovrapposta."""
    if veicolo.sede != uso.sede:
        return False
    if not disponibile(veicolo.stato, veicolo.blocchi, uso.inizio, uso.fine):
        return False
    occupati = (*veicolo.occupazioni, *gia_proposti)
    return not any(_sovrapposti(uso.intervallo, o) for o in occupati)


def proponi(usi: Iterable[Uso], veicoli: Mapping[uuid.UUID, VeicoloCandidato]) -> Proposta:
    """Una proposta valida e deterministica (vedi il docstring del modulo)."""
    usi = list(usi)
    if len({u.id for u in usi}) != len(usi):
        raise ValueError("usi con id duplicati")
    ordine = sorted(veicoli, key=lambda v: (veicoli[v].codice.lower(), v))
    proposti: dict[uuid.UUID, list[Intervallo]] = {v: [] for v in ordine}
    assegnazioni: dict[uuid.UUID, uuid.UUID] = {}
    non_assegnati: dict[uuid.UUID, Literal["veicolo_indisponibile"]] = {}
    for uso in sorted(usi, key=lambda u: (u.inizio, u.fine, u.id)):
        scelto = next((v for v in ordine if libero(veicoli[v], uso, proposti[v])), None)
        if scelto is None:
            non_assegnati[uso.id] = "veicolo_indisponibile"
            continue
        assegnazioni[uso.id] = scelto
        proposti[scelto].append(uso.intervallo)
    return Proposta(assegnazioni, non_assegnati)
