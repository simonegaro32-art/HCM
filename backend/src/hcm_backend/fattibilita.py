"""Fattibilita di un'attivita entro il turno e impatti di un nuovo import (W-STA-016, W-STA-014; REQ-STA-016,
CA-STA-016-01, REQ-STA-014, CA-STA-014-01, TV-STA-016, TV-STA-014; BR-RES-003, BR-TIM-005/006/007,
BR-IMP-002/003, BR-ORG-006, CON-03; DEC-80).

Regole PURE, senza database, orologio ne rete. Ricevono segmenti di turno gia letti (quelli salvati da
`turni.normalizza`: `lavoro` e `pausa` non sovrapposti, della sede corretta) e restituiscono un esito con un
codice FISSO di non fattibilita (D14, DEC-80, elenco provvisorio da confermare in blocco col titolare). Le
useranno la proposta e la conferma delle visite (M06); qui sono l'oracolo delle prove.

Fattibilita entro il turno (CA-STA-016-01, BR-RES-003, SC-03-02):
- L'OCCUPAZIONE di una visita va dalla partenza (inizio del servizio meno il viaggio di andata e il suo
  margine) al termine (fine del servizio piu il viaggio di ritorno, verso la sede o il luogo successivo, e il
  suo margine). Tutta l'occupazione deve stare in UN SOLO segmento di lavoro: viaggio, attesa, servizio e
  rientro finale. Nessuna visita spezzata (la visita e un intervallo unico per costruzione), nessuno
  straordinario pianificato (non esiste parametro di deroga), una pausa non si attraversa mai: durante la
  pausa interna non c'e disponibilita sul territorio (HCM-07 DAT-010).
- Codici (il primo che vale, in quest'ordine):
  `fuori_turno` il servizio non sta in un segmento di lavoro e non tocca pause (prima, dopo o tra due parti
  di un turno spezzato, o nessun turno); `in_pausa` il servizio o il viaggio toccano una pausa;
  `fuori_turno` anche quando il servizio sta nel turno ma la partenza cade prima dell'inizio del segmento;
  `rientro_oltre_turno` il servizio finisce entro il turno ma il viaggio di ritorno lo oltrepassa (SC-03-02);
  `sovrapposizione` l'occupazione si sovrappone a un'altra occupazione dello stesso operatore (BR-TIM-007).
- Margine di viaggio (BR-TIM-005, parametri `travel_buffer_*` di W-CFG-002, DEC-63): se abilitato, per
  ogni tratto di viaggio non nullo `percentuale` del tempo arrotondata per eccesso al minuto, limitata fra
  `minimo` e `massimo`; un tratto nullo (nessun viaggio) non ha margine.

Impatti di un nuovo import autorevole (CA-STA-014-01, BR-IMP-002/003, SC-03-10):
- L'import confermato prevale sempre (W-STA-003/015, DEC-78): queste regole NON lo rifiutano. Dopo la
  conferma si rivaluta ogni impegno dell'operatore nel perimetro con i NUOVI segmenti e si elencano quelli
  non piu fattibili, con il codice e lo stato di conferma INVARIATO (la conferma resta distinta dalla
  fattibilita corrente, BR-ORG-006, CON-03). Nessun impegno viene modificato o cancellato: il risultato e
  una lista nuova; alert e proposta si costruiscono su di essa (M06, quando esistono le visite).
- Un giorno senza turno nel nuovo import rende `fuori_turno` ogni impegno di quel giorno (nessun turno
  standard inferito, CA-STA-005-01).

Dati: solo UUID, istanti e codici; nessun nome di persona.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal

from hcm_backend.turni import Segmento

Codice = Literal[
    "fuori_turno",
    "in_pausa",
    "rientro_oltre_turno",
    "qualifica_mancante",
    "veicolo_indisponibile",
    "sovrapposizione",
]
# D14 / DEC-80: elenco chiuso e PROVVISORIO dei codici di non fattibilita (TBD-05), da confermare in blocco.
CODICI: tuple[Codice, ...] = (
    "fuori_turno",
    "in_pausa",
    "rientro_oltre_turno",
    "qualifica_mancante",
    "veicolo_indisponibile",
    "sovrapposizione",
)


@dataclass(frozen=True)
class Margine:
    """Margine proporzionale sui tratti di viaggio (BR-TIM-005), dai parametri efficaci della sede."""

    abilitato: bool
    percentuale: int
    minimo: int
    massimo: int

    def __post_init__(self) -> None:
        if self.percentuale < 0 or self.minimo < 0 or self.massimo < self.minimo:
            raise ValueError("margine non valido")

    def minuti(self, viaggio: int) -> int:
        if viaggio < 0:
            raise ValueError("viaggio negativo")
        if not self.abilitato or viaggio == 0:
            return 0
        return min(self.massimo, max(self.minimo, math.ceil(viaggio * self.percentuale / 100)))


SENZA_MARGINE = Margine(False, 0, 0, 0)


@dataclass(frozen=True)
class Visita:
    """Un'attivita da valutare: servizio `[inizio, fine)` e minuti dei viaggi prima e dopo (il ritorno e
    verso la sede per l'ultima visita, verso il luogo successivo altrimenti)."""

    inizio: datetime
    fine: datetime
    viaggio_andata: int = 0
    viaggio_ritorno: int = 0

    def __post_init__(self) -> None:
        if not self.inizio < self.fine:
            raise ValueError("servizio vuoto")
        if self.viaggio_andata < 0 or self.viaggio_ritorno < 0:
            raise ValueError("viaggio negativo")


def occupazione(visita: Visita, margine: Margine = SENZA_MARGINE) -> tuple[datetime, datetime]:
    """`[partenza, termine)` dell'operatore per la visita, margini compresi."""
    andata = visita.viaggio_andata + margine.minuti(visita.viaggio_andata)
    ritorno = visita.viaggio_ritorno + margine.minuti(visita.viaggio_ritorno)
    return visita.inizio - timedelta(minutes=andata), visita.fine + timedelta(minutes=ritorno)


def _tocca_pausa(segmenti: Sequence[Segmento], da: datetime, a: datetime) -> bool:
    return any(s.tipo == "pausa" and s.inizio < a and da < s.fine for s in segmenti)


def verifica_entro_turno(
    segmenti: Iterable[Segmento],
    visita: Visita,
    margine: Margine = SENZA_MARGINE,
    altre: Iterable[tuple[datetime, datetime]] = (),
) -> Codice | None:
    """None se la visita e fattibile entro il turno (CA-STA-016-01), altrimenti il codice fisso."""
    segs = sorted(segmenti)
    contenitore = next(
        (s for s in segs if s.tipo == "lavoro" and s.inizio <= visita.inizio and visita.fine <= s.fine),
        None,
    )
    if contenitore is None:
        return "in_pausa" if _tocca_pausa(segs, visita.inizio, visita.fine) else "fuori_turno"
    partenza, termine = occupazione(visita, margine)
    if partenza < contenitore.inizio:
        return "in_pausa" if _tocca_pausa(segs, partenza, contenitore.inizio) else "fuori_turno"
    if termine > contenitore.fine:
        return "in_pausa" if _tocca_pausa(segs, contenitore.fine, termine) else "rientro_oltre_turno"
    if any(da < termine and partenza < a for da, a in altre):
        return "sovrapposizione"
    return None


@dataclass(frozen=True)
class ImpegnoOperatore:
    """Un impegno gia pianificato di un operatore in un giorno di servizio della sede."""

    id: uuid.UUID
    operatore: uuid.UUID
    giorno: date
    visita: Visita
    confermato: bool = False


@dataclass(frozen=True)
class Impatto:
    """Un impegno non piu fattibile dopo il nuovo import: codice e conferma INVARIATA (BR-IMP-003)."""

    impegno: uuid.UUID
    codice: Codice
    confermato: bool


def impatti_import(
    nuovi: Mapping[tuple[uuid.UUID, date], Sequence[Segmento]],
    impegni: Iterable[ImpegnoOperatore],
    margine: Margine = SENZA_MARGINE,
    perimetro: tuple[date, date] | None = None,
) -> list[Impatto]:
    """Impegni del perimetro `[da, a]` (giorni compresi) che i NUOVI segmenti rendono non fattibili, ordinati
    per giorno, inizio e id. Gli impegni non si toccano; fuori perimetro nulla si valuta (BR-IMP-002). Le
    sovrapposizioni fra impegni non si rivalutano qui: l'import cambia solo i turni."""
    esito: list[tuple[date, datetime, uuid.UUID, Impatto]] = []
    for imp in impegni:
        if perimetro is not None and not perimetro[0] <= imp.giorno <= perimetro[1]:
            continue
        codice = verifica_entro_turno(nuovi.get((imp.operatore, imp.giorno), ()), imp.visita, margine)
        if codice is not None:
            esito.append((imp.giorno, imp.visita.inizio, imp.id, Impatto(imp.id, codice, imp.confermato)))
    return [i for *_, i in sorted(esito, key=lambda x: (x[0], x[1], x[2]))]
