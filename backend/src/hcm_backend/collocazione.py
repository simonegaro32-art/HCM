"""Dove si mette UNA visita scelta a mano: un'uscita sua, il giro in cui sta gia oppure un altro giro dello stesso mezzo
e della stessa squadra (W-OPT-007, W-HUB-009; REQ-OPT-005/007; DEC-119 p.7; DoR M07 §4).

Regole PURE, usate dalla modifica assistita (`modifiche.py`) sia per l'anteprima sia per la conferma: chi conferma
ricostruisce la stessa collocazione dai giri uniti dell'anteprima, senza scegliere di nuovo.

Una visita gia confermata con altre visite nel giro (`Propria`) resta nel suo giro finche si puo. Se esce, o se con il
nuovo orario il giro si divide, le altre visite si ricompongono (`giri.ricomponi`): stesso orario, stesse persone, stesso
mezzo, e mai fuori dal tempo che il giro occupava. Fra le altre collocazioni valide si sceglie la meno cara.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise

from hcm_backend import giri, validatore, viaggi
from hcm_backend.fattibilita_corrente import escludi_proprie
from hcm_backend.slot import Intervallo, Risorse, SedeDati, con_occupazioni
from hcm_backend.validatore import CambioProposto


@dataclass(frozen=True)
class Propria:
    """Il giro confermato in cui sta la visita da modificare: `cambio` com'e adesso, `giro` il suo blocco."""

    giro: uuid.UUID
    cambio: CambioProposto
    proprie: tuple[tuple[uuid.UUID, Intervallo], ...]


@dataclass(frozen=True)
class Collocazione:
    cambio: CambioProposto
    risorse: Risorse  # cio che resta occupato: impegni altrui e giri delle visite rimaste
    uniti: tuple[uuid.UUID, ...] = ()  # giri confermati di cui la visita fa parte dopo (il suo, o altri)
    resto: tuple[giri.Percorso, ...] = ()  # le visite rimaste del giro lasciato


def senza_propria(risorse: Risorse, p: Propria | None) -> Risorse:
    if p is None:
        return risorse
    altrui = escludi_proprie(risorse, p.proprie)
    return dataclasses.replace(altrui, giri=tuple(g for g in altrui.giri if g.id != p.giro))


def partito(risorse: Risorse, p: Propria | None, adesso: datetime) -> giri.GiroAttivo | None:
    """Il giro della visita, se la squadra e gia partita (DEC-154)."""
    if p is None:
        return None
    return next((g for g in risorse.giri if g.id == p.giro and g.partenza <= adesso), None)


def _lascia(
    risorse: Risorse, p: Propria | None, rimaste: Sequence[giri.Fermata], adesso: datetime
) -> tuple[Risorse, tuple[giri.Percorso, ...]]:
    altrui = senza_propria(risorse, p)
    if p is None:
        return altrui, ()
    prima = p.cambio
    equipaggio = {o for _, o in prima.assegnati}
    g = partito(risorse, p, adesso)
    if g is not None:
        restano = {f.visita for f in rimaste if f.visita is not None}
        fuori = giri.resta_fuori(g, restano, altrui.sede, adesso)
        resto: tuple[giri.Percorso, ...] = (fuori,) if fuori is not None else ()
        veri = giri.impegni_reali(g, restano, altrui.sede, adesso)
        intervalli = [*((x.partenza, x.rientro) for x in resto), *veri]
        return con_occupazioni(altrui, prima.veicolo, equipaggio, intervalli), resto
    if not rimaste:
        return altrui, ()
    resto = tuple(giri.ricomponi(rimaste, altrui.sede, (prima.partenza, prima.rientro)))
    intervalli = [(x.partenza, x.rientro) for x in resto]
    return con_occupazioni(altrui, prima.veicolo, equipaggio, intervalli), resto


def _col_ritardo(c: CambioProposto, sede: SedeDati, p: Propria | None) -> CambioProposto:
    """Con lo stesso orario concordato resta il ritardo gia approvato (DEC-130 p.4): il paziente aspetta la visita a
    quell'ora anche se cambiano il mezzo, la squadra o il giro."""
    if p is None or not p.cambio.ritardo_s or c.inizio != p.cambio.inizio:
        return c
    c = dataclasses.replace(c, ritardo_s=p.cambio.ritardo_s)
    x = validatore.percorso(c, sede)
    return dataclasses.replace(c, partenza=x.partenza, rientro=x.rientro)


def sola(c: CambioProposto, risorse: Risorse, adesso: datetime, p: Propria | None = None) -> Collocazione:
    """Un'uscita sua. `c` ha gia partenza e rientro dell'uscita sua, senza vicine."""
    r, resto = _lascia(risorse, p, p.cambio.vicine if p is not None else (), adesso)
    return Collocazione(c, r, (), resto)


def _stessa_squadra(c: CambioProposto, altro: CambioProposto) -> bool:
    return (
        c.veicolo == altro.veicolo
        and c.conducente == altro.conducente
        and {o for _, o in c.assegnati} == {o for _, o in altro.assegnati}
    )


def resta(c: CambioProposto, risorse: Risorse, p: Propria, adesso: datetime) -> Collocazione | None:
    """La visita nel suo giro con il nuovo orario, la nuova durata o il nuovo domicilio. None se cambia la squadra o il
    mezzo, se si sovrappone alle altre o se da sola nel suo gruppo (allora e `sola`)."""
    if not _stessa_squadra(c, p.cambio):
        return None
    sede = risorse.sede
    g = partito(risorse, p, adesso)
    if g is not None:
        return _nel_giro_partito(c, risorse, p, g, adesso)
    if not p.cambio.vicine:
        return None
    tutte = giri.ordina([c.fermata, *p.cambio.vicine])
    if any(i.fine > j.inizio for i, j in pairwise(tutte)):
        return None
    gruppo = next(g for g in giri.scomponi(tutte, sede) if c.fermata in g)
    percorso = giri.calcola(gruppo, sede)
    if len(gruppo) == 1 or not percorso.in_orario:
        return None
    r, resto = _lascia(risorse, p, [f for f in p.cambio.vicine if f not in gruppo], adesso)
    return Collocazione(_nel_giro(c, percorso), r, (p.giro,), resto)


def _nel_giro_partito(
    c: CambioProposto, risorse: Risorse, p: Propria, g: giri.GiroAttivo, adesso: datetime
) -> Collocazione | None:
    """Come `resta`, con la squadra gia fuori: il giro non si divide e parte quando e partito davvero. Un orario o un luogo nuovo
    vale solo se la squadra ci arriva da dov'e. None altrimenti."""
    sede = risorse.sede
    tutte = giri.ordina([c.fermata, *p.cambio.vicine])
    if any(i.fine > j.inizio for i, j in pairwise(tutte)):
        return None
    percorso = giri.calcola(tutte, sede)
    spostata = c.inizio != p.cambio.inizio or c.occorrenza.domicilio != p.cambio.occorrenza.domicilio
    mia = dataclasses.replace(
        c.fermata, visita=next(f.visita for f in g.fermate if f.occorrenza == c.occorrenza.id)
    )
    if not percorso.in_orario or (spostata and not giri.raggiungibile(g, mia, sede, adesso)):
        return None
    dentro = dataclasses.replace(_nel_giro(c, percorso), partenza=g.partenza, in_corsa=True)
    return Collocazione(dentro, senza_propria(risorse, p), (p.giro,))


def _nel_giro(
    c: CambioProposto, percorso: giri.Percorso, blocchi: tuple[uuid.UUID, ...] = ()
) -> CambioProposto:
    return dataclasses.replace(
        c,
        partenza=percorso.partenza,
        rientro=percorso.rientro,
        vicine=tuple(f for f in percorso.fermate if f != c.fermata),
        blocchi=blocchi,
    )


def _compatibili(c: CambioProposto, r: Risorse, adesso: datetime) -> list[giri.GiroAttivo]:
    squadra = {o for _, o in c.assegnati}
    return [
        g
        for g in r.giri
        if g.partenza > adesso
        and g.veicolo == c.veicolo
        and g.conducente == c.conducente
        and g.equipaggio == squadra
    ]


def _unita(da_sola: Collocazione, basi: Sequence[giri.GiroAttivo]) -> Collocazione | None:
    """La visita nei giri `basi`. None se non ci sta; `DatiNonDisponibili` se la strada non si conosce."""
    c, r = da_sola.cambio, da_sola.risorse
    percorso = giri.unisci(c.fermata, basi, r.sede)
    if percorso is None:
        return None
    ids = tuple(g.id for g in basi)
    return Collocazione(_nel_giro(c, percorso, ids), r, ids, da_sola.resto)


def scegli(
    c: CambioProposto, risorse: Risorse, adesso: datetime, p: Propria | None = None
) -> tuple[Collocazione, Collocazione]:
    """La collocazione scelta e quella dell'uscita sua. Se nessuna e valida si restituisce quella nel proprio giro, o in
    mancanza l'uscita sua, con le sue violazioni. `DatiNonDisponibili` se nessuna e valida e di un giro non si conosce la
    strada: non si puo dire che la visita non ci stia."""
    c = _col_ritardo(c, risorse.sede, p)
    da_sola = sola(c, risorse, adesso, p)
    sede = risorse.sede
    persone = len(c.assegnati)
    alternative: list[tuple[int, int, Collocazione]] = [
        (validatore.percorso(c, sede).costo(persone), 0, da_sola)
    ]
    ignoti = False
    for basi in giri.basi_possibili(_compatibili(c, da_sola.risorse, adesso), c.fermata.inizio):
        try:
            unita = _unita(da_sola, basi)
        except viaggi.DatiNonDisponibili:
            ignoti = True
            continue
        if unita is not None:
            costo = validatore.percorso(unita.cambio, sede).costo(persone) - giri.costo_giri(basi, sede)
            alternative.append((costo, len(basi), unita))
    nel_suo = resta(c, risorse, p, adesso) if p is not None else None
    ordine = [x for *_, x in sorted(alternative, key=lambda a: a[:2])]
    if nel_suo is not None:
        ordine.insert(0, nel_suo)
    valida = next((x for x in ordine if not validatore.codici(x.cambio, x.risorse, adesso)), None)
    if valida is None and ignoti:
        raise viaggi.DatiNonDisponibili
    return valida or nel_suo or da_sola, da_sola


def ricostruisci(
    c: CambioProposto,
    risorse: Risorse,
    adesso: datetime,
    uniti: Sequence[uuid.UUID],
    p: Propria | None = None,
) -> Collocazione | None:
    """La collocazione dell'anteprima, dai soli giri uniti. None se nel frattempo e cambiato uno di quei giri."""
    c = _col_ritardo(c, risorse.sede, p)
    if not uniti:
        return sola(c, risorse, adesso, p)
    if p is not None and tuple(uniti) == (p.giro,):
        return resta(c, risorse, p, adesso)
    da_sola = sola(c, risorse, adesso, p)
    basi = [g for g in _compatibili(c, da_sola.risorse, adesso) if g.id in uniti]
    return _unita(da_sola, basi) if len(basi) == len(uniti) else None
