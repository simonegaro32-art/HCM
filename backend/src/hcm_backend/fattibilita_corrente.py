# ruff: noqa: E501 (testo lungo)
"""Fattibilita CORRENTE di una visita confermata (W-VIS-001/002/003; BR-ORG-006, BR-IMP-003; DEC-80/84, DEC-96,
DEC-100, DEC-102; DoR M06 §8.3).

Regola PURA, senza database, orologio ne rete. La conferma di una visita resta distinta dalla sua fattibilita:
questa funzione non modifica nulla e non decide mai di annullare (HCM-07:240). Ricostruisce la revisione corrente
della visita con LO STESSO validatore della conferma (`validatore.codici`: griglia, viaggi, turno, squadra, guida,
mezzo, blocchi), con due differenze volute:
- non esiste il controllo «nel passato» (una visita di oggi resta valutabile): si passa un `adesso` minimo;
- le occupazioni della visita stessa non contano (`escludi_proprie`: quelle che contengono il suo blocco, come
  impone il vincolo «visita completa» di 0047), altrimenti ogni visita sarebbe in `sovrapposizione` con se stessa.
Il `blocco_incoerente` non si segnala: il blocco confermato e quello dell'accordo, il ricalcolo con i parametri di
oggi non lo invalida (la fattibilita sul turno usa invece il ricalcolo).

Stati (DEC-96): `fattibile` (nessun motivo); `non_fattibile` (almeno un motivo duro); `da_verificare` (solo motivi
morbidi: dati mancanti, coordinate assenti, mai uno zero, o account sospeso, DEC-102). Un motivo duro prevale.
Solo UUID e codici: nessun dato personale.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Collection
from datetime import UTC, datetime
from typing import Literal

from hcm_backend import validatore
from hcm_backend.slot import MezzoDati, Risorse
from hcm_backend.validatore import CambioProposto

Stato = Literal["fattibile", "non_fattibile", "da_verificare"]
STATI: tuple[Stato, ...] = ("fattibile", "non_fattibile", "da_verificare")

# Elenco chiuso e PROVVISORIO (TBD-05): DEC-80, DEC-84, DEC-98 p.9, validatore, DEC-100/102. Copia della migrazione
# 0049 (un test le confronta).
MOTIVI: tuple[str, ...] = (
    "fuori_turno",
    "in_pausa",
    "rientro_oltre_turno",
    "qualifica_mancante",
    "veicolo_indisponibile",
    "sovrapposizione",
    "ricomposizione_fuori_sede",
    "professionista_assente",
    "non_sincronizzati",
    "rientro_non_in_sede",
    "cambio_non_approvato",
    "non_consentito_fuori_sede",
    "da_approvare",
    "guida_mancante",
    "dati_non_disponibili",
    "fuori_finestra",
    "blocco_incoerente",
    "fermo_dopo_conferma",
    "trasferimento_dopo_conferma",
    "turno_cambiato",
    "account_sospeso",
    "oltre_turno",
    "non_valutata",
)
MOTIVI_MORBIDI: frozenset[str] = frozenset({"dati_non_disponibili", "account_sospeso", "non_valutata"})
_MINIMO = datetime.min.replace(tzinfo=UTC)


@dataclasses.dataclass(frozen=True)
class Valutazione:
    stato: Stato
    motivi: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        if (self.stato == "fattibile") != (not self.motivi):
            raise ValueError("una valutazione fattibile non ha motivi, le altre ne hanno almeno uno")
        if any(m not in MOTIVI for m in self.motivi):
            raise ValueError("motivo fuori dall'elenco chiuso")


FATTIBILE = Valutazione("fattibile")
NON_VALUTATA = Valutazione("da_verificare", ("non_valutata",))


def escludi_proprie(risorse: Risorse, cambio: CambioProposto) -> Risorse:
    """Risorse senza le occupazioni della visita stessa: quelle che contengono il suo blocco `[partenza, rientro)`."""

    def altre(intervalli: tuple[tuple[datetime, datetime], ...]) -> tuple[tuple[datetime, datetime], ...]:
        return tuple(i for i in intervalli if not (i[0] <= cambio.partenza and cambio.rientro <= i[1]))

    proprio = {o for _, o in cambio.assegnati}
    operatori = tuple(
        dataclasses.replace(o, occupazioni=altre(o.occupazioni)) if o.id in proprio else o
        for o in risorse.operatori
    )
    mezzi = tuple(
        MezzoDati(m.id, dataclasses.replace(m.dati, occupazioni=altre(m.dati.occupazioni)))
        if m.id == cambio.veicolo
        else m
        for m in risorse.mezzi
    )
    return dataclasses.replace(risorse, operatori=operatori, mezzi=mezzi)


def da_codici(codici: Collection[str]) -> Valutazione:
    """Stato dai codici: un motivo duro prevale; solo morbidi = da verificare; nessuno = fattibile."""
    unici = tuple(dict.fromkeys(c for c in MOTIVI if c in set(codici)))
    if any(c not in MOTIVI for c in codici):
        raise ValueError("motivo fuori dall'elenco chiuso")
    if not unici:
        return FATTIBILE
    return Valutazione(
        "non_fattibile" if any(c not in MOTIVI_MORBIDI for c in unici) else "da_verificare", unici
    )


def valuta(
    cambio: CambioProposto,
    risorse: Risorse,
    operatori_sospesi: Collection[uuid.UUID] = (),
) -> Valutazione:
    """Fattibilita corrente della revisione corrente `cambio` con le `risorse` lette ORA (turni, mezzi, occupazioni
    altrui). Coordinate di sede o domicilio assenti = `da_verificare`/`dati_non_disponibili`, mai un viaggio a zero."""
    sede = risorse.sede
    codici: list[str] = []
    if sede.coordinate is None or cambio.occorrenza.domicilio is None:
        codici.append("dati_non_disponibili")
    else:
        proprie = escludi_proprie(risorse, cambio)
        codici.extend(c for c in validatore.codici(cambio, proprie, _MINIMO) if c != "blocco_incoerente")
    sospesi = set(operatori_sospesi)
    if any(o in sospesi for _, o in cambio.assegnati):
        codici.append("account_sospeso")
    return da_codici(codici)
