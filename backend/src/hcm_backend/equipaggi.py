"""Equipaggi dinamici e stabilita del mezzo nel turno (W-VEH-003, W-VEH-004; REQ-VEH-003, CA-VEH-003-01,
REQ-VEH-004, CA-VEH-004-01, TV-VEH-003, TV-VEH-004; HCM-03 BR-VEH-002, BR-VEH-003, BR-TIM-004, SC-03-04;
HCM-06 MAT-009; HCM-07:176; D16 e DEC-84).

Regole PURE, senza database, orologio ne rete: l'oracolo delle prove e la base del validatore di M06
(HCM-07:176 «il validatore verifica ... sincronizzazione, rientro, ... stabilita del mezzo; gli intervalli
da soli non verificano
tali condizioni»). Solo UUID, istanti e codici; nessun nome.

Modello. Un BLOCCO e un'uscita di un mezzo dalla sede con un equipaggio FISSO, dalla partenza al rientro
(`[uscita, rientro)`). Un equipaggio si compone o si ricompone solo in sede: cambiare persone a meta giro
significa chiudere il blocco in sede e aprirne un altro. Un blocco occupa il mezzo UNA volta, qualunque sia
il numero di persone a bordo (HCM-07:168 e :176).

Blocchi (`verifica_blocchi`, W-VEH-003):
- `ricomposizione_fuori_sede`: il blocco parte da un luogo diverso dalla sede o rientra altrove (scambio di
  equipaggio sul territorio, prelievo o rilascio di operatori: vietati, BR-VEH-002);
- `sovrapposizione`: la stessa persona in due blocchi che si sovrappongono, o lo stesso mezzo in due blocchi
  sovrapposti (BR-TIM-007; il database lo impedisce anche con le occupazioni della 0041).

Visita congiunta (`verifica_visita_congiunta`, CA-VEH-003-01, SC-03-04): una visita che richiede piu
professionisti si fa con un EQUIPAGGIO COMUNE (tutti nello stesso blocco) oppure con MEZZI SINCRONIZZATI (piu
blocchi che raggiungono lo stesso domicilio). Per ogni professionista richiesto:
- `professionista_assente`: manca la sua presenza, oppure il suo blocco non lo ha a bordo, oppure il blocco
  non copre l'intera visita (arrivo dopo l'uscita e non dopo l'inizio, rientro non prima della fine: la durata
  non si riduce per rendere fattibile un piano, BR-TIM-004);
- `non_sincronizzati`: gli arrivi al domicilio non stanno nella stessa fascia di `TOLLERANZA_ARRIVI` (D16,
  15 minuti, valore PROVVISORIO solo per l'oracolo dei test, TBD-14);
- `rientro_non_in_sede` e `ricomposizione_fuori_sede`: un blocco coinvolto non rientra in sede o non parte
  dalla sede (il ritorno di ogni mezzo e parte della visita). Due persone nello stesso blocco arrivano
  insieme: arrivi diversi nello stesso blocco sono `non_sincronizzati`.

Stabilita del mezzo (W-VEH-004, CA-VEH-004-01, BR-VEH-002, MAT-009):
- `valuta_cambio`: una richiesta di cambio mezzo fuori sede e `non_consentito_fuori_sede` sempre; in sede con
  il nuovo mezzo non disponibile e `veicolo_indisponibile` (D14); in sede con il mezzo disponibile e
  `da_approvare` finche l'Amministrativo non approva, poi `confermabile` (la prenotazione vera del nuovo mezzo
  resta della conferma con le occupazioni della 0041);
- `verifica_turno`: nei blocchi di UN turno di un operatore, un mezzo diverso dal precedente e
  `non_consentito_fuori_sede` se il passaggio non avviene in sede, `cambio_non_approvato` se manca
  l'approvazione di quel cambio verso QUEL mezzo.

I codici fuori dall'elenco D14 (`ricomposizione_fuori_sede`, `professionista_assente`, `non_sincronizzati`,
`rientro_non_in_sede`, `cambio_non_approvato`, `non_consentito_fuori_sede`, `da_approvare`) sono PROVVISORI,
da confermare in blocco con il titolare come quelli di DEC-80 (DEC-84).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Literal

TOLLERANZA_ARRIVI = timedelta(minutes=15)  # D16, provvisorio (TBD-14), solo oracolo dei test

CodiceBlocchi = Literal["ricomposizione_fuori_sede", "sovrapposizione"]
CodiceVisita = Literal[
    "professionista_assente", "non_sincronizzati", "rientro_non_in_sede", "ricomposizione_fuori_sede"
]
EsitoCambio = Literal["non_consentito_fuori_sede", "veicolo_indisponibile", "da_approvare", "confermabile"]


@dataclass(frozen=True)
class Blocco:
    """Un'uscita del mezzo `[uscita, rientro)` con equipaggio fisso; `parte_da` e `rientra_a` sono luoghi
    (l'UUID della sede, oppure quello di un altro luogo)."""

    id: uuid.UUID
    sede: uuid.UUID
    veicolo: uuid.UUID
    equipaggio: frozenset[uuid.UUID]
    uscita: datetime
    rientro: datetime
    parte_da: uuid.UUID
    rientra_a: uuid.UUID

    def __post_init__(self) -> None:
        if not self.uscita < self.rientro:
            raise ValueError("blocco vuoto")
        if not self.equipaggio:
            raise ValueError("blocco senza equipaggio")

    @property
    def in_sede(self) -> bool:
        return self.parte_da == self.sede and self.rientra_a == self.sede


@dataclass(frozen=True)
class Violazione:
    codice: CodiceBlocchi
    blocchi: tuple[uuid.UUID, ...]


def _sovrapposti(a: Blocco, b: Blocco) -> bool:
    return a.uscita < b.rientro and b.uscita < a.rientro


def verifica_blocchi(blocchi: Iterable[Blocco]) -> list[Violazione]:
    """Violazioni dei blocchi, in ordine stabile (per uscita e id)."""
    elenco = sorted(blocchi, key=lambda b: (b.uscita, b.id))
    esito = [Violazione("ricomposizione_fuori_sede", (b.id,)) for b in elenco if not b.in_sede]
    for i, a in enumerate(elenco):
        for b in elenco[i + 1 :]:
            if _sovrapposti(a, b) and (a.veicolo == b.veicolo or a.equipaggio & b.equipaggio):
                esito.append(Violazione("sovrapposizione", (a.id, b.id)))
    return esito


@dataclass(frozen=True)
class Presenza:
    """Il professionista arriva al domicilio con il blocco indicato all'istante `arrivo`."""

    operatore: uuid.UUID
    blocco: uuid.UUID
    arrivo: datetime


@dataclass(frozen=True)
class VisitaCongiunta:
    """Servizio `[inizio, fine)` che richiede tutti i `professionisti` presenti insieme."""

    id: uuid.UUID
    inizio: datetime
    fine: datetime
    professionisti: frozenset[uuid.UUID]
    presenze: tuple[Presenza, ...]

    def __post_init__(self) -> None:
        if not self.inizio < self.fine:
            raise ValueError("visita vuota")
        if len(self.professionisti) < 2:
            raise ValueError("una visita congiunta richiede almeno due professionisti")


@dataclass(frozen=True)
class EsitoVisita:
    modalita: Literal["equipaggio_comune", "mezzi_sincronizzati"] | None
    codici: tuple[CodiceVisita, ...]

    @property
    def valida(self) -> bool:
        return not self.codici


def verifica_visita_congiunta(
    visita: VisitaCongiunta, blocchi_noti: Iterable[Blocco], tolleranza: timedelta = TOLLERANZA_ARRIVI
) -> EsitoVisita:
    """Equipaggio comune o mezzi sincronizzati; codici senza ripetizioni, nell'ordine del modulo."""
    blocchi = {b.id: b for b in blocchi_noti}
    codici: list[CodiceVisita] = []
    per_operatore: dict[uuid.UUID, list[Presenza]] = {}
    for presenza in visita.presenze:
        per_operatore.setdefault(presenza.operatore, []).append(presenza)
    usati: list[Blocco] = []
    arrivi: dict[uuid.UUID, set[datetime]] = {}
    for operatore in sorted(visita.professionisti):
        presenze = per_operatore.get(operatore, [])
        p = presenze[0] if len(presenze) == 1 else None
        b = blocchi.get(p.blocco) if p is not None else None
        if (
            b is None
            or p is None
            or operatore not in b.equipaggio
            or not b.uscita <= p.arrivo <= visita.inizio
            or b.rientro < visita.fine
        ):
            codici.append("professionista_assente")
            continue
        arrivi.setdefault(b.id, set()).add(p.arrivo)
        if b not in usati:
            usati.append(b)
    # nello stesso mezzo si arriva insieme; fra mezzi diversi entro la tolleranza (D16)
    per_mezzo = [min(x) for x in arrivi.values()]
    if any(len(x) > 1 for x in arrivi.values()) or (
        len(per_mezzo) > 1 and max(per_mezzo) - min(per_mezzo) > tolleranza
    ):
        codici.append("non_sincronizzati")
    if any(b.rientra_a != b.sede for b in usati):
        codici.append("rientro_non_in_sede")
    if any(b.parte_da != b.sede for b in usati):
        codici.append("ricomposizione_fuori_sede")
    modalita: Literal["equipaggio_comune", "mezzi_sincronizzati"] | None = None
    if usati:
        modalita = "equipaggio_comune" if len(usati) == 1 else "mezzi_sincronizzati"
    return EsitoVisita(modalita, tuple(dict.fromkeys(codici)))


@dataclass(frozen=True)
class CambioMezzo:
    """Richiesta di passare un operatore a un altro mezzo, fatta nel luogo indicato."""

    operatore: uuid.UUID
    da_veicolo: uuid.UUID
    a_veicolo: uuid.UUID
    luogo: uuid.UUID
    sede: uuid.UUID


def valuta_cambio(cambio: CambioMezzo, nuovo_disponibile: bool, approvato: bool) -> EsitoCambio:
    """CA-VEH-004-01: fuori sede mai; in sede solo con il mezzo disponibile e l'approvazione."""
    if cambio.luogo != cambio.sede:
        return "non_consentito_fuori_sede"
    if not nuovo_disponibile:
        return "veicolo_indisponibile"
    return "confermabile" if approvato else "da_approvare"


def verifica_turno(
    operatore: uuid.UUID, blocchi_del_turno: Iterable[Blocco], cambi_approvati: Mapping[uuid.UUID, uuid.UUID]
) -> list[tuple[uuid.UUID, Literal["cambio_non_approvato", "non_consentito_fuori_sede"]]]:
    """Blocchi di UN turno dell'operatore (il chiamante passa un solo turno: un turno nuovo puo partire con un
    altro mezzo) che cambiano mezzo rispetto al blocco precedente. Il cambio e ammesso solo in sede (il blocco
    precedente rientra in sede e il successivo ne parte) e solo se `cambi_approvati` (id del blocco successivo
    -> mezzo approvato) indica proprio quel mezzo."""
    suoi = sorted((b for b in blocchi_del_turno if operatore in b.equipaggio), key=lambda b: (b.uscita, b.id))
    esito: list[tuple[uuid.UUID, Literal["cambio_non_approvato", "non_consentito_fuori_sede"]]] = []
    for prima, dopo in pairwise(suoi):
        if dopo.veicolo == prima.veicolo:
            continue
        if prima.rientra_a != prima.sede or dopo.parte_da != dopo.sede:
            esito.append((dopo.id, "non_consentito_fuori_sede"))
        elif cambi_approvati.get(dopo.id) != dopo.veicolo:
            esito.append((dopo.id, "cambio_non_approvato"))
    return esito
