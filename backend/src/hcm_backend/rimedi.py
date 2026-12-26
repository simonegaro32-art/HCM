# ruff: noqa: E501 (testo lungo)
"""Rimedi proposti per una visita non fattibile (W-LIF-003, W-VIS-002; CA-LIF-003-01, CA-VEH-008-01; DEC-102 p.5;
DoR M06 §8.3).

Regola PURA, senza database, orologio ne rete (`adesso` e `orologio` iniettati). Fino a TRE rimedi, ciascuno
VERIFICATO col validatore della conferma (`validatore.verifica`: una proposta che il validatore rifiuta non esce mai).
Sono anteprime: non si salvano; si applicano con la modifica assistita (`modifiche.py`). Nessuna terza alternativa forzata: con due rimedi
fattibili se ne mostrano due.

- motivo di mezzo (`veicolo_indisponibile`, `fermo_dopo_conferma`): `veicoli_alternativi` (stessa sede, disponibili
  per tutto il blocco, ordine per codice), poi verificate;
- motivo di operatore: sostituti idonei, un operatore alla volta al posto di uno degli assegnati (stesso posto);
- nessun rimedio mirato (o motivo di altro tipo): i primi slot di `slot.cerca_abituali`, verificati.
`proprie` = le occupazioni della
visita stessa, da escludere per identita; `giro` = il suo giro confermato, che non si puo riproporre a lei stessa."""

from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Callable, Collection
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from hcm_backend import collocazione, slot, validatore, viaggi
from hcm_backend.assegnazione_veicoli import Uso, libero
from hcm_backend.conflitti import CAUSE_DI_OPERATORE, CAUSE_DI_VEICOLO
from hcm_backend.slot import Intervallo, Occorrenza, Risorse
from hcm_backend.validatore import CambioProposto
from hcm_backend.veicoli_impatti import MASSIMO_ALTERNATIVE, Impegno, StatoVeicolo, veicoli_alternativi

MASSIMO_RIMEDI = MASSIMO_ALTERNATIVE  # 3
TipoRimedio = Literal["veicolo", "operatore", "slot"]


@dataclass(frozen=True)
class Rimedio:
    tipo: TipoRimedio
    cambio: CambioProposto


def _valido(c: CambioProposto, r: Risorse, adesso: datetime) -> bool:
    return not validatore.verifica([c], r, adesso)


def _per_veicolo(c: CambioProposto, r: Risorse, adesso: datetime) -> list[Rimedio]:
    uso = Uso(c.occorrenza.id, r.sede.id, c.partenza, c.rientro)
    candidati = {
        m.id: StatoVeicolo(m.dati.codice, m.dati.stato, m.dati.blocchi)
        for m in r.mezzi
        if m.id == c.veicolo or libero(m.dati, uso)
    }
    ids = veicoli_alternativi(Impegno(c.occorrenza.id, c.partenza, c.rientro, True), candidati, c.veicolo)
    scelti = (dataclasses.replace(c, veicolo=v) for v in ids)
    return [Rimedio("veicolo", x) for x in scelti if _valido(x, r, adesso)][:MASSIMO_RIMEDI]


def _per_operatore(c: CambioProposto, r: Risorse, adesso: datetime) -> list[Rimedio]:
    assegnati = {o for _, o in c.assegnati}
    esito: list[Rimedio] = []
    for sostituto in sorted((o.id for o in r.operatori if o.id not in assegnati), key=lambda u: u.int):
        for i, (posto, vecchio) in enumerate(c.assegnati):
            nuovi = (*c.assegnati[:i], (posto, sostituto), *c.assegnati[i + 1 :])
            x = dataclasses.replace(
                c, assegnati=nuovi, conducente=sostituto if vecchio == c.conducente else c.conducente
            )
            if _valido(x, r, adesso):
                esito.append(Rimedio("operatore", x))
                break
        if len(esito) == MASSIMO_RIMEDI:
            break
    return esito


def per_occorrenza(
    occ: Occorrenza, r: Risorse, adesso: datetime, orologio: Callable[[], float]
) -> list[Rimedio]:
    """I primi slot verificati dell'occorrenza: per una pendente in scadenza (nessuna visita) o in mancanza di altro."""
    trovati = slot.cerca_abituali(occ, r, adesso, orologio).slot
    return [
        Rimedio("slot", x) for x in (CambioProposto.da_slot(occ, s) for s in trovati) if _valido(x, r, adesso)
    ][:MASSIMO_RIMEDI]


def _da_sola(
    c: CambioProposto,
    risorse: Risorse,
    proprie: Collection[tuple[uuid.UUID, Intervallo]],
    giro: uuid.UUID | None,
    adesso: datetime,
) -> tuple[CambioProposto, Risorse]:
    """I rimedi spostano SOLO questa visita: se sta in un giro si parte dalla sua uscita separata, e le altre visite del
    giro restano dove sono, con il loro mezzo e le loro persone."""
    propria = collocazione.Propria(giro or uuid.UUID(int=0), c, tuple(proprie))
    if not c.vicine and collocazione.partito(risorse, propria, adesso) is None:
        return c, collocazione.senza_propria(risorse, propria)
    try:
        # all'orario previsto, che dopo un'urgenza approvata puo venire dopo il concordato
        partenza, rientro = validatore.blocco(c.occorrenza, c.fermata.inizio, risorse.sede)
    except viaggi.DatiNonDisponibili:
        return c, collocazione.senza_propria(risorse, propria)
    sola = dataclasses.replace(c, partenza=partenza, rientro=rientro, vicine=(), blocchi=(), in_corsa=False)
    x = collocazione.sola(sola, risorse, adesso, propria)
    return x.cambio, x.risorse


def proponi(
    corrente: CambioProposto,
    motivi: Collection[str],
    risorse: Risorse,
    adesso: datetime,
    orologio: Callable[[], float],
    proprie: Collection[tuple[uuid.UUID, Intervallo]] = (),
    giro: uuid.UUID | None = None,
) -> list[Rimedio]:
    """Fino a 3 rimedi verificati, in ordine stabile. Lista vuota = risorse insufficienti (resta la motivazione)."""
    corrente, r = _da_sola(corrente, risorse, proprie, giro, adesso)
    esito: list[Rimedio] = []
    if any(m in CAUSE_DI_VEICOLO for m in motivi):
        esito = _per_veicolo(corrente, r, adesso)
    if not esito and any(m in CAUSE_DI_OPERATORE for m in motivi):
        esito = _per_operatore(corrente, r, adesso)
    if not esito:
        esito = per_occorrenza(corrente.occorrenza, r, adesso, orologio)
    return esito[:MASSIMO_RIMEDI]


__all__ = ["MASSIMO_RIMEDI", "Rimedio", "per_occorrenza", "proponi"]
