# ruff: noqa: E501 (testo lungo)
"""Controllo delle proposte del benchmark con conti PROPRI (MAT-027, MAT-029; TST-016 «violazioni hard»).

Il validatore della conferma e gia indipendente da chi genera, ma usa le stesse funzioni di `giri.py`. Qui si rifanno i conti
con l'aritmetica dell'oracolo (`test_giri_oracolo`): strada, margini, partenza, rientro, turni, qualifiche, guida, persone
sospese o di un'altra sede, impegni e fermi, sovrapposizioni di persone e mezzi, finestra e griglia, durate, ritardi
ammessi. Una proposta che ne viola uno conta come violazione dura, e l'obiettivo e zero.

Non guarda le dotazioni (sono un avviso, non un'esclusione, e i casi non ne hanno) ne l'uso di un secondo mezzo nello stesso
turno (lo approva una persona, DEC-105). Negli scenari il resto dei giri toccati lo calcola il prodotto
(`scenari.dopo`): qui se ne rifanno i conti."""

from __future__ import annotations

import dataclasses
import itertools
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from hcm_backend import giri, scenari, slot
from hcm_backend.idoneita import Posto
from hcm_backend.validatore import CambioProposto
from tests.benchmark_corpo import Caso
from tests.test_giri_oracolo import _percorri

MIN = timedelta(minutes=1)
RITARDI_MASSIMI = 3  # DEC-129: visite ritardate in un giro
Cambio = slot.Slot | CambioProposto


@dataclass(frozen=True)
class Uscita:
    veicolo: uuid.UUID
    equipaggio: frozenset[uuid.UUID]
    conducente: uuid.UUID
    partenza: datetime
    rientro: datetime
    fermate: tuple[giri.Fermata, ...]
    assegnati: tuple[
        tuple[uuid.UUID, tuple[tuple[Posto, uuid.UUID], ...]], ...
    ] = ()  # solo per le visite nuove
    nuova: bool = True


def _occ(c: Cambio) -> uuid.UUID:
    return c.occorrenza.id if isinstance(c, CambioProposto) else c.occorrenza


def uscite_di(cambi: Sequence[Cambio], occ: dict[uuid.UUID, slot.Occorrenza]) -> list[Uscita]:
    """I cambi raccolti per mezzo, partenza e rientro."""
    gruppi: dict[tuple[uuid.UUID, datetime, datetime], list[Cambio]] = {}
    for c in cambi:
        gruppi.setdefault((c.veicolo, c.partenza, c.rientro), []).append(c)
    esito = []
    for (veicolo, da, a), membri in gruppi.items():
        fermate = {f.occorrenza: f for c in membri for f in c.vicine}
        for c in membri:
            o = occ[_occ(c)]
            fermate[o.id] = giri.Fermata(o.id, c.inizio, o.durata_s, o.domicilio)
        primo = membri[0]
        esito.append(
            Uscita(
                veicolo, frozenset(x for _, x in primo.assegnati), primo.conducente, da, a,
                tuple(sorted(fermate.values(), key=lambda f: f.inizio)),
                tuple((_occ(c), c.assegnati) for c in membri),
            )
        )  # fmt: skip
    return esito


def _nel_turno(o: slot.OperatoreDati, da: datetime, a: datetime) -> bool:
    return any(s.tipo == "lavoro" and s.inizio <= da and a <= s.fine for s in o.segmenti)


def _qualificato(o: slot.OperatoreDati, q: uuid.UUID, giorno: date) -> bool:
    return any(
        x.qualification_id == q and x.valid_from <= giorno and (x.valid_to is None or giorno < x.valid_to)
        for x in o.profilo.qualifiche
    )


def _uscita(
    x: Uscita, occ: dict[uuid.UUID, slot.Occorrenza], r: slot.Risorse, adesso: datetime
) -> Iterable[str]:
    per_id = {o.id: o for o in r.operatori}
    ok, da, a, _ = _percorri([(f.inizio, f.fine, f.domicilio) for f in x.fermate if f.domicilio], 1, r.sede)
    if len([f for f in x.fermate if f.domicilio]) != len(x.fermate):
        yield "domicilio mancante"
    if not ok:
        yield "una tratta non arriva in orario"
    if (da, a) != (x.partenza, x.rientro):
        yield "partenza o rientro sbagliati"
    for o in x.equipaggio:
        if not _nel_turno(per_id[o], da, a):
            yield "fuori turno"
        if not per_id[o].profilo.attivo or not per_id[o].nella_sede:
            yield "persona non disponibile"
    if x.conducente not in x.equipaggio or not per_id[x.conducente].autorizzato_guida:
        yield "chi guida non puo guidare"
    mezzo = next((m for m in r.mezzi if m.id == x.veicolo), None)
    if mezzo is None or mezzo.dati.stato != "attivo":
        yield "mezzo fermo"
    elif mezzo.dati.sede != r.sede.id:
        yield "mezzo di un'altra sede"
    elif any(b < x.rientro and (e is None or x.partenza < e) for b, e in mezzo.dati.blocchi):
        yield "mezzo con un fermo programmato"
    for i, assegnati in x.assegnati:
        chiesta = occ[i]
        inizio = next(f.inizio for f in x.fermate if f.occorrenza == i)
        locale = inizio.astimezone(ZoneInfo(r.sede.fuso))
        if not chiesta.inizio_finestra <= inizio < chiesta.fine_finestra or inizio < adesso:
            yield "fuori dalla finestra"
        if locale.minute % 15 or locale.second:
            yield "fuori dalla griglia"
        chiesti = sorted(str(q.qualification_id) for q in chiesta.requisiti for _ in range(q.count))
        if sorted(str(p.qualification_id) for p, _ in assegnati) != chiesti:
            yield "posti non coperti"
        if {k for _, k in assegnati} != x.equipaggio or len(assegnati) != len(x.equipaggio):
            yield "squadra diversa fra le visite dello stesso giro"
        if not all(_qualificato(per_id[k], p.qualification_id, chiesta.giorno) for p, k in assegnati):
            yield "qualifica mancante"


def _sovrapposte(uscite: Sequence[Uscita]) -> Iterable[str]:
    for a, b in itertools.combinations(uscite, 2):
        if not (a.nuova or b.nuova) or a.partenza >= b.rientro or b.partenza >= a.rientro:
            continue
        if a.veicolo == b.veicolo:
            yield "mezzo in due posti"
        if a.equipaggio & b.equipaggio:
            yield "persona in due posti"


def _impegnate(uscite: Sequence[Uscita], r: slot.Risorse) -> Iterable[str]:
    """Impegni che non vengono dai giri della sede: quelli dei giri si guardano in `_sovrapposte`."""
    dei_giri: dict[uuid.UUID, list[tuple[datetime, datetime]]] = {}
    for g in r.giri:
        for k in (g.veicolo, *g.equipaggio):
            dei_giri.setdefault(k, []).append((g.partenza, g.rientro))
    occupati = {o.id: o.occupazioni for o in r.operatori} | {m.id: m.dati.occupazioni for m in r.mezzi}
    for x in uscite:
        for k in (x.veicolo, *x.equipaggio):
            altri = list(occupati.get(k, ()))
            for i in dei_giri.get(k, ()):
                altri.remove(i)
            if any(da < x.rientro and x.partenza < a for da, a in altri):
                yield "impegno gia preso"


def _da_giro(g: giri.GiroAttivo) -> Uscita:
    return Uscita(g.veicolo, g.equipaggio, g.conducente, g.partenza, g.rientro, g.fermate, nuova=False)


def _ritardi(prima: Iterable[giri.GiroAttivo], x: Uscita, urgente: bool, soglia: int) -> Iterable[str]:
    """Le visite gia confermate non si muovono; per un'urgenza cominciano al massimo un po' dopo, mai prima."""
    orari = {f.occorrenza: f.inizio for g in prima for f in g.fermate}
    uguali = {(f.occorrenza, f.durata_s, f.domicilio) for g in prima for f in g.fermate}
    if not uguali <= {(f.occorrenza, f.durata_s, f.domicilio) for f in x.fermate}:
        yield "una visita confermata ha cambiato durata o domicilio"
    ora = {f.occorrenza: f.inizio for f in x.fermate}
    ritardi = [(ora[k] - v) / MIN for k, v in orari.items() if k in ora]
    if len(ritardi) != len(orari):
        yield "una visita confermata e sparita"
    if any(r < 0 for r in ritardi) or (not urgente and any(ritardi)):
        yield "una visita confermata si e spostata"
    if (
        any(r > soglia for r in ritardi)
        or sum(ritardi) > 2 * soglia
        or sum(r > 0 for r in ritardi) > RITARDI_MASSIMI
    ):
        yield "ritardo oltre il limite"


def _squadra_gia_fuori(basi: Sequence[giri.GiroAttivo], x: Uscita, adesso: datetime) -> Iterable[str]:
    """Chi e gia partito e partito quando e partito, e si raggiunge solo se non ha ancora lasciato la visita di prima."""
    if x.partenza != min(g.partenza for g in basi):
        yield "partenza passata cambiata"
    gia = {f.occorrenza for g in basi for f in g.fermate}
    for prima, dopo in itertools.pairwise((None, *x.fermate)):
        if dopo is not None and dopo.occorrenza not in gia and (prima is None or prima.fine < adesso):
            yield "squadra non piu raggiungibile"


def _nuove(
    cambi: Sequence[Cambio], occ: dict[uuid.UUID, slot.Occorrenza], c: Caso, fermi: Sequence[giri.GiroAttivo]
) -> tuple[list[str], list[Uscita], set[uuid.UUID]]:
    """Le uscite dei cambi con le loro violazioni, e i giri confermati (fra i `fermi`) in cui le visite entrano."""
    trovate: list[str] = []
    sostituiti: set[uuid.UUID] = set()
    nuove = uscite_di(cambi, occ)
    trovate += [
        "fine sbagliata"
        for s in cambi
        if isinstance(s, slot.Slot) and s.fine != s.inizio + timedelta(seconds=occ[s.occorrenza].durata_s)
    ]
    trovate += _impegnate(nuove, c.risorse)
    for x in nuove:
        trovate += _uscita(x, occ, c.risorse, c.adesso)
        blocchi = {b for s in cambi if (s.veicolo, s.partenza) == (x.veicolo, x.partenza) for b in s.blocchi}
        basi = [g for g in fermi if g.id in blocchi]
        if len(basi) != len(blocchi):
            trovate.append("giro sconosciuto")
        if blocchi & sostituiti:
            trovate.append("giro riscritto due volte")
        if any(g.veicolo != x.veicolo or g.equipaggio != x.equipaggio for g in basi):
            trovate.append("giro di un'altra squadra")
        trovate += _ritardi(basi, x, c.azione == "urgenza", c.risorse.sede.ritardo_massimo_min)
        if x.partenza < c.adesso and not any(g.partenza <= c.adesso for g in basi):
            trovate.append("partenza gia passata")
        if any(g.partenza <= c.adesso for g in basi):
            trovate += _squadra_gia_fuori(basi, x, c.adesso)
        sostituiti |= blocchi
    return trovate, nuove, sostituiti


def violazioni(c: Caso, cambi: Sequence[slot.Slot]) -> list[str]:
    """Le regole violate da un piano: vuoto se e valido."""
    occ = {o.id: o for o in c.occorrenze}
    if len({s.occorrenza for s in cambi}) != len(cambi):
        return ["una visita proposta due volte"]
    trovate, nuove, sostituiti = _nuove(cambi, occ, c, c.risorse.giri)
    return [
        *trovate,
        *_sovrapposte([*nuove, *(_da_giro(g) for g in c.risorse.giri if g.id not in sostituiti)]),
    ]


def _solo_a(o: slot.Occorrenza, quando: datetime) -> slot.Occorrenza:
    return dataclasses.replace(o, inizio_finestra=quando, fine_finestra=quando + MIN)


def _resto_giusto(
    c: Caso, riscritti: Iterable[tuple[giri.GiroAttivo, list[giri.Percorso]]], irrisolte: set[uuid.UUID]
) -> Iterable[str]:
    """I conti di cio che resta di un giro toccato: stessi orari, strada fattibile, squadra in turno e mezzo in servizio. Un
    pezzo in cui ogni visita e irrisolta e lasciato com'e, ed e dichiarato cosi."""
    for g, percorsi in riscritti:
        prima = {(f.visita, f.inizio, f.durata_s, f.domicilio) for f in g.fermate}
        for p in percorsi:
            if {f.visita for f in p.fermate} <= irrisolte:
                continue
            if not {(f.visita, f.inizio, f.durata_s, f.domicilio) for f in p.fermate} <= prima:
                yield "una visita rimasta e cambiata"
            x = Uscita(g.veicolo, g.equipaggio, g.conducente, p.partenza, p.rientro, p.fermate, nuova=False)
            yield from (f"resto del giro: {v}" for v in _uscita(x, {}, c.risorse, c.adesso))


def violazioni_scenario(c: Caso, s: scenari.Scenario) -> list[str]:
    """Come `violazioni`, per uno scenario: ogni visita dei giri colpiti e spostata, irrisolta o rimasta dov'era."""
    visite = {v.occorrenza.id: v for g in c.colpiti for v in g.visite}
    ids = [x.occorrenza.id for x in s.cambi]
    if len(set(ids)) != len(ids) or not set(ids) <= set(visite):
        return ["visite dello scenario sbagliate"]
    # chi resta allo stesso orario non deve rispettare la finestra di oggi: conta l'accordo gia preso
    occ = {
        x.occorrenza.id: _solo_a(visite[x.occorrenza.id].occorrenza, x.inizio)
        if x.inizio == visite[x.occorrenza.id].fermata.concordato
        else visite[x.occorrenza.id].occorrenza
        for x in s.cambi
    }
    cambiate = {visite[i].id for i in occ}
    irrisolte = {v for v, _ in s.irrisolte}
    toccati = [g.giro for g in c.colpiti if any(v.id in cambiate for v in g.visite)]
    fermi = [g for g in c.risorse.giri if g.id not in {t.id for t in toccati}]
    trovate, nuove, sostituiti = _nuove(s.cambi, occ, c, fermi)
    if cambiate & irrisolte:
        trovate.append("visita sia spostata sia irrisolta")
    libere = slot.senza_giri(c.risorse, {g.id for g in toccati}, ritardi=True)
    _, riscritti = scenari.dopo(libere, toccati, cambiate, irrisolte, c.adesso)
    restano = [
        Uscita(g.veicolo, g.equipaggio, g.conducente, p.partenza, p.rientro, p.fermate, nuova=False)
        for g, percorsi in riscritti
        for p in percorsi
    ]
    trovate += _resto_giusto(c, riscritti, irrisolte)
    # un giro colpito che lo scenario non tocca: o le sue visite sono dichiarate irrisolte, o si possono ancora fare
    for g in c.colpiti:
        if g.giro.id not in {t.id for t in toccati} and not {v.id for v in g.visite} <= irrisolte:
            fermo = _uscita(_da_giro(g.giro), {}, c.risorse, c.adesso)
            trovate += [f"giro lasciato senza dirlo: {v}" for v in fermo]
    if not irrisolte <= {v.id for v in visite.values()}:
        trovate.append("irrisolta una visita di un altro giro")
    if {f.visita for x in restano for f in x.fermate} | cambiate != {
        f.visita for g in toccati for f in g.fermate
    }:
        trovate.append("una visita e sparita dal giro")
    altri = [_da_giro(g) for g in fermi if g.id not in sostituiti]
    return [*trovate, *_sovrapposte([*nuove, *restano, *altri])]
