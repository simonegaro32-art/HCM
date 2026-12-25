# ruff: noqa: E501 (testo lungo)
"""Fattibilita CORRENTE di una visita confermata (W-VIS-001/002/003; BR-ORG-006, BR-IMP-003; DEC-80/84, DEC-96,
DEC-100, DEC-102; DoR M06 §8.3).

Regola PURA, senza database, orologio ne rete. La conferma di una visita resta distinta dalla sua fattibilita:
questa funzione non modifica nulla e non decide mai di annullare (HCM-07:240). Ricostruisce la revisione corrente
della visita con LO STESSO validatore della conferma (`validatore.codici`: griglia, viaggi, turno, squadra, guida,
mezzo, blocchi), con tre differenze volute:
- turno, occupazioni e mezzo si controllano sul blocco CONFERMATO, quello che occupa davvero le risorse: il ricalcolo
  con i parametri di oggi serve solo a dire se il blocco e ancora coerente (un parametro cambiato non nasconde un
  fermo e non rende da solo «non fattibile» una visita), e vale anche senza coordinate;
- non esiste il controllo «nel passato» (una visita di oggi resta valutabile): si passa un `adesso` minimo;
- le occupazioni della visita stessa non contano (`escludi_proprie`), altrimenti ogni visita sarebbe in
  `sovrapposizione` con se stessa. Si escludono PER IDENTITA, mai per contenimento: il chiamante legge dal database le
  occupazioni della visita (`route_block_id` del suo blocco, 0048) e passa le coppie (risorsa, intervallo); di ognuna
  si toglie UNA sola occorrenza. Un'occupazione altrui, anche piu lunga e contenente il blocco, resta e conta.
Il `blocco_incoerente` (il ricalcolo con i parametri di oggi non coincide col blocco confermato) e un motivo MORBIDO:
non invalida la conferma ne rende la visita non fattibile, ma non si scarta in silenzio (sarebbe un falso
«fattibile»): da `da_verificare` finche non lo esamina una persona (scelta piu sicura).

Stati (DEC-96): `fattibile` (nessun motivo); `non_fattibile` (almeno un motivo duro); `da_verificare` (solo motivi
morbidi: dati mancanti, coordinate assenti, mai uno zero, o account sospeso, DEC-102). Un motivo duro prevale.
Solo UUID e codici: nessun dato personale.
"""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from typing import Literal

from hcm_backend import validatore
from hcm_backend.assegnazione_veicoli import Uso, libero
from hcm_backend.fattibilita import SENZA_MARGINE, Visita, verifica_entro_turno
from hcm_backend.slot import Intervallo, MezzoDati, Risorse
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
MOTIVI_MORBIDI: frozenset[str] = frozenset(
    {"dati_non_disponibili", "account_sospeso", "non_valutata", "blocco_incoerente"}
)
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


def escludi_proprie(risorse: Risorse, proprie: Collection[tuple[uuid.UUID, Intervallo]] = ()) -> Risorse:
    """Risorse senza le occupazioni della visita stessa, escluse PER IDENTITA.

    `proprie` sono le coppie (id della risorsa, intervallo) delle occupazioni della visita, lette dal database per
    `route_block_id`. Per ogni coppia si toglie UNA sola occorrenza di quell'intervallo dalla risorsa: un'occupazione
    altrui che contiene (o coincide con) il blocco resta, quindi un doppio impegno continua a vedersi."""
    da_togliere: dict[uuid.UUID, list[Intervallo]] = {}
    for rid, intervallo in proprie:
        da_togliere.setdefault(rid, []).append(intervallo)

    def altre(rid: uuid.UUID, intervalli: tuple[Intervallo, ...]) -> tuple[Intervallo, ...]:
        residui = list(da_togliere.get(rid, ()))
        resto: list[Intervallo] = []
        for i in intervalli:
            if i in residui:
                residui.remove(i)
            else:
                resto.append(i)
        return tuple(resto)

    operatori = tuple(
        dataclasses.replace(o, occupazioni=altre(o.id, o.occupazioni)) if o.id in da_togliere else o
        for o in risorse.operatori
    )
    mezzi = tuple(
        MezzoDati(m.id, dataclasses.replace(m.dati, occupazioni=altre(m.id, m.dati.occupazioni)))
        if m.id in da_togliere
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


# motivi che dipendono dal blocco: valgono sul blocco CONFERMATO, non su quello ricalcolato con i parametri di oggi
_DI_BLOCCO = frozenset(
    {"fuori_turno", "in_pausa", "rientro_oltre_turno", "sovrapposizione", "veicolo_indisponibile"}
)


def visita_del_blocco(c: CambioProposto) -> Visita:
    """La visita con i viaggi del blocco confermato (margini e preparazione gia compresi)."""
    fine = c.inizio + timedelta(seconds=c.occorrenza.durata_s)
    return Visita(
        c.inizio,
        fine,
        int((c.inizio - c.partenza).total_seconds() // 60),
        int((c.rientro - fine).total_seconds() // 60),
    )


def _sul_blocco(c: CambioProposto, r: Risorse) -> list[str]:
    """Turno e occupazioni di ogni assegnato e disponibilita del mezzo per il blocco confermato [partenza, rientro)."""
    visita = visita_del_blocco(c)
    per_id = {o.id: o for o in r.operatori}
    codici: list[str] = []
    for _, oid in c.assegnati:
        o = per_id.get(oid)
        if (
            o is None or not o.nella_sede or not o.profilo.attivo
        ):  # nessun turno in quel periodo, o non attivo
            codici.append("fuori_turno")
            continue
        codice = verifica_entro_turno(o.segmenti, visita, SENZA_MARGINE, o.occupazioni)
        if codice is not None:
            codici.append(codice)
    mezzo = next((m for m in r.mezzi if m.id == c.veicolo), None)
    if mezzo is None or not libero(mezzo.dati, Uso(c.occorrenza.id, r.sede.id, c.partenza, c.rientro)):
        codici.append("veicolo_indisponibile")
    return codici


def valuta(
    cambio: CambioProposto,
    risorse: Risorse,
    operatori_sospesi: Collection[uuid.UUID] = (),
    proprie: Collection[tuple[uuid.UUID, Intervallo]] = (),
) -> Valutazione:
    """Fattibilita corrente della revisione corrente `cambio` con le `risorse` lette ORA (turni, mezzi, occupazioni
    altrui; `proprie` = occupazioni della visita, per identita). Coordinate di sede o domicilio assenti = `da_verificare`/`dati_non_disponibili`, mai un viaggio a zero."""
    sede = risorse.sede
    altrui = escludi_proprie(risorse, proprie)
    codici: list[str] = _sul_blocco(cambio, altrui)
    if sede.coordinate is None or cambio.occorrenza.domicilio is None:
        codici.append("dati_non_disponibili")
    else:
        codici.extend(c for c in validatore.codici(cambio, altrui, _MINIMO) if c not in _DI_BLOCCO)
    sospesi = set(operatori_sospesi)
    if any(o in sospesi for _, o in cambio.assegnati):
        codici.append("account_sospeso")
    return da_codici(codici)
