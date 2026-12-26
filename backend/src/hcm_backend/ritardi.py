"""Ritardi ammessi di un'urgenza sul territorio (W-URG-001, W-TER-001, W-OPT-006; REQ-URG-001/002, REQ-TER-001,
REQ-OPT-006; MAT-019, MAT-020; BR-URG-001/002; DEC-129, DEC-130; DoR M07 §7).

Regole PURE, senza database, orologio ne rete. Le usano la ricerca urgente (`urgenze.py`) e il validatore, ciascuno per
conto suo.

1. L'orario CONCORDATO col paziente non cambia mai (`giri.Fermata.concordato`). Un'urgenza inserita in un giro puo far
   arrivare piu tardi alle visite DOPO di lei: cambia solo il loro orario PREVISTO (`giri.Fermata.inizio`). Le visite
   prima dell'urgenza e gli altri giri non si toccano.
2. Il ritardo si propaga da una visita alla successiva: ognuna comincia all'arrivo della squadra, o all'orario gia
   previsto se si arriva prima. Un'attesa assorbe il ritardo. Un ritardo gia approvato in passato non si recupera da se:
   resta l'orario detto al paziente.
3. Ammesso solo se, nel giro nuovo: ogni visita ritardata sta entro la soglia della sede (ritardo TOTALE rispetto al
   concordato, soglia compresa), la somma dei ritardi non supera due soglie e le visite in ritardo sono al piu tre.
   PROVVISORIO (TBD-01, TBD-08). Oltre, `ritardo_oltre_soglia`: nessuna approvazione lo supera (BR-URG-002).
4. Se il giro e gia partito l'urgenza entra solo dopo una visita non ancora finita: fino a quel momento la squadra e li,
   secondo il piano. Partenza e visite fatte non cambiano.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from hcm_backend import esecuzione, giri

if TYPE_CHECKING:
    from hcm_backend.slot import SedeDati

CODICE = "ritardo_oltre_soglia"
# PROVVISORI (TBD-08, DEC-129)
SOGLIE_IN_TUTTO = 2  # la somma dei ritardi del giro, in soglie
VISITE_IN_RITARDO = 3


@dataclass(frozen=True)
class Impatto:
    """Una visita confermata che l'urgenza fa cominciare piu tardi di quanto previsto finora."""

    visita: uuid.UUID
    occorrenza: uuid.UUID
    concordato: datetime
    prima: datetime  # l'orario previsto finora: il concordato, o quello di un ritardo gia approvato
    previsto: datetime

    @property
    def ritardo_s(self) -> int:
        """Rispetto all'orario concordato: e il ritardo che si confronta con la soglia."""
        return int((self.previsto - self.concordato).total_seconds())

    @property
    def aggiunto_s(self) -> int:
        return int((self.previsto - self.prima).total_seconds())


def inserisci(
    nuova: giri.Fermata, prima: Sequence[giri.Fermata], dopo: Sequence[giri.Fermata], sede: SedeDati
) -> tuple[giri.Fermata, ...] | None:
    """Le fermate con `nuova` fra `prima` e `dopo`, con gli orari previsti di `dopo` spostati quanto serve. None se la
    squadra non arriva all'urgenza in orario, o se una visita dopo e gia registrata sul posto: non si ritarda. `DatiNonDisponibili` se di una tratta non si conosce la strada."""
    if prima and giri.arrivo_a(prima[-1], nuova, sede) > nuova.inizio:
        return None
    if any(f.esecuzione in esecuzione.APERTE for f in dopo):  # la squadra e gia li
        return None
    esito = [*prima, nuova]
    for f in dopo:
        arrivo = giri.arrivo_a(esito[-1], f, sede)
        if f.esecuzione is not None and arrivo > f.inizio:
            return None
        esito.append(f.prevista(max(f.inizio, arrivo)))
    return tuple(esito)


def impatti(prima: Iterable[giri.Fermata], dopo: Iterable[giri.Fermata]) -> tuple[Impatto, ...]:
    """Le visite confermate che cominciano piu tardi, in ordine di orario."""
    vecchie = {f.occorrenza: f for f in prima}
    return tuple(
        Impatto(f.visita, f.occorrenza, f.concordato, vecchie[f.occorrenza].inizio, f.inizio)
        for f in giri.ordina(dopo)
        if f.visita is not None and f.occorrenza in vecchie and f.inizio > vecchie[f.occorrenza].inizio
    )


def ammessi(fermate: Iterable[giri.Fermata], soglia_min: int) -> bool:
    """La regola 3 sul giro nuovo, compresi i ritardi gia approvati in passato."""
    ritardi = [f.ritardo_s for f in fermate if f.ritardo_s > 0]
    soglia = timedelta(minutes=soglia_min).total_seconds()
    return (
        all(r <= soglia for r in ritardi)
        and sum(ritardi) <= SOGLIE_IN_TUTTO * soglia
        and len(ritardi) <= VISITE_IN_RITARDO
    )


def raggiungibile(prima: Sequence[giri.Fermata], adesso: datetime) -> bool:
    """La regola 4: la squadra non ha ancora lasciato la visita che precede l'urgenza."""
    return bool(prima) and prima[-1].fine >= adesso


def con_previsti(
    fermate: Iterable[giri.Fermata], previsti: Mapping[uuid.UUID, datetime]
) -> tuple[giri.Fermata, ...]:
    """Le fermate con gli orari previsti di una proposta (visita -> orario)."""
    return giri.ordina(
        f.prevista(previsti[f.visita]) if f.visita is not None and f.visita in previsti else f
        for f in fermate
    )


def stessa_visita(a: giri.Fermata, b: giri.Fermata) -> bool:
    """Uguali in tutto tranne l'orario previsto."""
    return dataclasses.replace(a, inizio=a.concordato, ritardo_s=0) == dataclasses.replace(
        b, inizio=b.concordato, ritardo_s=0
    )


__all__ = [
    "CODICE",
    "Impatto",
    "ammessi",
    "con_previsti",
    "impatti",
    "inserisci",
    "raggiungibile",
    "stessa_visita",
]
