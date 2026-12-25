"""Uscite proposte e loro enumerazione (W-OPT-001, W-OPT-004, W-ARC-018; HCM-06 §6, MAT-007...015; DEC-125; DoR M07 §6).

Regole PURE, senza database, orologio ne rete. Un'`Uscita` e un giro nuovo o un giro confermato che accoglie visite nuove:
mezzo, squadra, visite nuove con il loro orario e giri confermati che sostituisce (`basi`, al piu due come nel
contratto). Orario, persone e mezzo delle visite confermate non cambiano MAI (DEC-119).

`forme` elenca tutte le uscite possibili di un gruppo di occorrenze SENZA scegliere persone e mezzo quando sono liberi: sono
le colonne `K` di HCM-06 §6.1. L'elenco e completo sul dominio dichiarato (griglia di 15 minuti, regole di DEC-119, al piu
due giri confermati uniti) oppure lo dice: solo un elenco completo permette di dimostrare un ottimo o un'impossibilita.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from functools import cached_property
from itertools import pairwise

from hcm_backend import ambito, giri, slot, viaggi
from hcm_backend.assegnazione_veicoli import Uso, libero
from hcm_backend.continuita import continuita
from hcm_backend.fattibilita import SENZA_MARGINE, Visita, verifica_entro_turno
from hcm_backend.idoneita import copertura, dotazioni_mancanti, posti, puo_guidare, ruoli_coperti

GIRI_UNITI_MASSIMI = 2  # `proposal_change` ne conserva due (0053)
_SPAZIO = uuid.UUID("5b0f6c1e-6d0e-4d55-9a57-0d6b7a1c4e55")  # identificativi dei giri non ancora scritti


@dataclass(frozen=True)
class Uscita:
    """Un giro della soluzione. `percorso` comprende le visite confermate di `basi`; `costo` e la differenza prima/dopo."""

    veicolo: uuid.UUID
    equipaggio: frozenset[uuid.UUID]
    conducente: uuid.UUID
    nuove: tuple[giri.Fermata, ...]
    basi: tuple[giri.GiroAttivo, ...]
    percorso: giri.Percorso
    costo: int

    @cached_property
    def id(self) -> uuid.UUID:
        return uuid.uuid5(_SPAZIO, "|".join(sorted(str(f.occorrenza) for f in self.nuove)))

    @property
    def come_giro(self) -> giri.GiroAttivo:
        """Come un giro gia confermato, per provare a farci entrare un'altra visita nuova."""
        p = self.percorso
        return giri.GiroAttivo(
            self.id, self.veicolo, self.equipaggio, self.conducente, p.fermate, p.partenza, p.rientro
        )


def con_uscite(r: slot.Risorse, uscite: Iterable[Uscita]) -> slot.Risorse:
    """Le risorse con le uscite gia decise: mezzo e squadra occupati, giri sostituiti tolti, giri nuovi estendibili."""
    for u in uscite:
        r = slot.senza_giri(r, {g.id for g in u.basi})
        r = slot.con_occupazioni(r, u.veicolo, u.equipaggio, [(u.percorso.partenza, u.percorso.rientro)])
        r = slot.Risorse(r.sede, r.operatori, r.mezzi, (*r.giri, u.come_giro))
    return r


def con_slot(
    uscite: Sequence[Uscita], s: slot.Slot, nuova: giri.Fermata, r: slot.Risorse
) -> tuple[Uscita, ...] | None:
    """Le uscite dopo aver scelto lo slot `s`, trovato sulle risorse `r` di `con_uscite`: una nuova, oppure quella (o le
    due) in cui la visita entra. None se il giro unirebbe piu giri confermati di quanti il contratto ne porti."""
    toccate = [u for u in uscite if u.id in s.blocchi]
    basi = tuple(
        sorted(
            [*(g for u in toccate for g in u.basi), *(g for g in r.giri if g.id in s.blocchi and all(g.id != u.id for u in toccate))],
            key=lambda g: (g.partenza, g.id),
        )
    )  # fmt: skip
    if len(basi) > GIRI_UNITI_MASSIMI:
        return None
    nuove = giri.ordina([nuova, *(f for u in toccate for f in u.nuove)])
    p = giri.calcola([nuova, *s.vicine], r.sede)
    costo = s.costo + sum(u.costo for u in toccate)
    u = Uscita(s.veicolo, s.operatori, s.conducente, nuove, basi, p, costo)
    return (*(x for x in uscite if x not in toccate), u)


def turni_di(o: slot.OperatoreDati, da: datetime, a: datetime, fuso: str) -> frozenset[date]:
    """In quali giorni e turni dell'operatore cade un'uscita da `da` ad `a`: i giorni locali, piu l'inizio (un istante) dei
    periodi di lavoro continuo che passano la mezzanotte, cosi un turno di notte resta uno. Gli altri turni stanno gia
    per intero in un giorno."""
    periodi: list[tuple[datetime, datetime]] = []
    for s in sorted(o.segmenti, key=lambda s: s.inizio):
        if periodi and s.inizio <= periodi[-1][1]:
            periodi[-1] = (periodi[-1][0], max(periodi[-1][1], s.fine))
        else:
            periodi.append((s.inizio, s.fine))
    notti = {i for i, f in periodi if i < a and da < f and len(ambito.giorni_toccati(i, f, fuso)) > 1}
    return frozenset({*ambito.giorni_toccati(da, a, fuso), *notti})


# (operatore, giorno o turno) -> mezzi usati
Usati = Mapping[tuple[uuid.UUID, date], Collection[uuid.UUID]]


def mezzi_usati(r: slot.Risorse) -> dict[tuple[uuid.UUID, date], set[uuid.UUID]]:
    """Con quali mezzi e gia fuori ogni operatore: chi e uscito con un mezzo resta su quello per tutto il giorno e per tutto
    il turno (MAT-009). Il cambio chiede un'approvazione, quindi non si propone da solo (BR-VEH-002)."""
    usati: dict[tuple[uuid.UUID, date], set[uuid.UUID]] = {}
    per_id = {o.id: o for o in r.operatori}
    for g in r.giri:
        for o in g.equipaggio & per_id.keys():
            for k in turni_di(per_id[o], g.partenza, g.rientro, r.sede.fuso):
                usati.setdefault((o, k), set()).add(g.veicolo)
    return usati


def resta_sul_mezzo(
    o: slot.OperatoreDati, veicolo: uuid.UUID, da: datetime, a: datetime, usati: Usati, fuso: str
) -> bool:
    return all(set(usati.get((o.id, k), ())) <= {veicolo} for k in turni_di(o, da, a, fuso))


def slot_di(u: Uscita, occorrenze: Mapping[uuid.UUID, slot.Occorrenza], r: slot.Risorse) -> list[slot.Slot]:
    """Le visite nuove dell'uscita nella forma della proposta. Il costo dell'uscita sta sulla prima: la somma dei costi
    della proposta e quella dei giri, una volta sola."""
    per_id = {o.id: o for o in r.operatori}
    squadra = [per_id[o] for o in sorted(u.equipaggio, key=lambda x: x.int)]
    p, esito = u.percorso, []
    confermate = tuple(f for f in p.fermate if f.visita is not None)
    for n, f in enumerate(u.nuove):
        occ, i = occorrenze[f.occorrenza], p.fermate.index(f)
        coperti = copertura(occ.requisiti, [o.profilo for o in squadra], occ.giorno)
        esito.append(
            slot.Slot(
                occorrenza=occ.id,
                inizio=f.inizio,
                fine=f.fine,
                costo=u.costo if n == 0 else 0,
                veicolo=u.veicolo,
                assegnati=tuple(
                    sorted(
                        coperti.assegnati.items(), key=lambda kv: (kv[0].qualification_id.int, kv[0].indice)
                    )
                ),
                conducente=u.conducente,
                partenza=p.partenza,
                rientro=p.rientro,
                andata_min=p.tratte[i].viaggio_min,
                ritorno_min=p.tratte[i + 1].viaggio_min,
                margine_andata_min=p.tratte[i].margine_min,
                margine_ritorno_min=p.tratte[i + 1].margine_min,
                continuita=continuita({x: x for x in u.equipaggio}, {x: x for x in occ.preferiti}),
                dotazioni_mancanti=dotazioni_mancanti(
                    occ.dotazioni, [d for o in squadra for d in o.dotazioni], occ.giorno
                ),
                vicine=confermate,
                blocchi=tuple(g.id for g in u.basi),
                compagne=tuple(x for x in u.nuove if x is not f),
            )
        )
    return esito


# --- Enumerazione ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Forma:
    """Un'uscita possibile prima di scegliere le persone. `squadre`: gli operatori che possono farla per intero (per un
    giro confermato esattamente la sua squadra); `mezzi`: quelli liberi per tutta l'uscita."""

    nuove: tuple[giri.Fermata, ...]
    basi: tuple[giri.GiroAttivo, ...]
    percorso: giri.Percorso
    persone: int
    costo: int
    operatori: tuple[uuid.UUID, ...]
    mezzi: tuple[uuid.UUID, ...]


@dataclass(frozen=True)
class Elenco:
    forme: tuple[Forma, ...]
    completo: bool  # vero se nessuna uscita possibile manca dall'elenco
    ignoti: frozenset[uuid.UUID]  # occorrenze per cui mancava una stima di viaggio


class _Enumeratore:
    def __init__(self, occorrenze: Sequence[slot.Occorrenza], r: slot.Risorse, adesso: datetime) -> None:
        self.occ = {o.id: o for o in occorrenze}
        self.r, self.adesso = r, adesso
        self.per_id = {o.id: o for o in r.operatori}
        self.persone = {o.id: len(posti(o.requisiti)) for o in occorrenze}
        attivi = [o for o in r.operatori if o.nella_sede and o.profilo.attivo]
        self.idonei = {
            x.id: frozenset(o.id for o in attivi if ruoli_coperti(o.profilo, x.requisiti, x.giorno))
            for x in occorrenze
        }
        self.fermate = [
            giri.Fermata(o.id, t, o.durata_s, o.domicilio)
            for o in occorrenze
            if o.domicilio is not None and self.persone[o.id]
            for t in slot.orari_griglia(
                o.inizio_finestra, o.fine_finestra, o.durata_s, o.modalita, r.sede.fuso
            )
            if t >= adesso
        ]
        self.ignoti: set[uuid.UUID] = set()
        self._liberi: dict[tuple[datetime, datetime, datetime, datetime], frozenset[uuid.UUID]] = {}
        self._mezzi: dict[tuple[datetime, datetime], tuple[uuid.UUID, ...]] = {}

    def liberi(
        self, partenza: datetime, inizio: datetime, fine: datetime, rientro: datetime
    ) -> frozenset[uuid.UUID]:
        """Gli operatori che possono stare fuori da `partenza` a `rientro`, con servizio fra `inizio` e `fine`."""
        k = (partenza, inizio, fine, rientro)
        if k not in self._liberi:
            v = Visita(inizio, fine, int((inizio - partenza).total_seconds() // 60), int((rientro - fine).total_seconds() // 60))  # fmt: skip
            self._liberi[k] = frozenset(
                o.id
                for o in self.r.operatori
                if verifica_entro_turno(o.segmenti, v, SENZA_MARGINE, o.occupazioni) is None
            )
        return self._liberi[k]

    def mezzi(self, partenza: datetime, rientro: datetime) -> tuple[uuid.UUID, ...]:
        k = (partenza, rientro)
        if k not in self._mezzi:
            uso = Uso(self.r.sede.id, self.r.sede.id, partenza, rientro)
            self._mezzi[k] = tuple(m.id for m in self.r.mezzi if libero(m.dati, uso))
        return self._mezzi[k]

    def in_fila(self, a: giri.Fermata, b: giri.Fermata) -> bool:
        """`b` puo venire subito dopo `a` nello stesso giro nuovo: in tempo e senza che convenga passare dalla sede."""
        if a.fine > b.inizio:
            return False
        sede = self.r.sede
        m = sede.tempi.partendo(a.domicilio, b.domicilio, a.fine, (a.occorrenza, b.occorrenza))
        arrivo = giri.arrivo(a, m, sede)
        return arrivo <= b.inizio and not giri.passa_dalla_sede(a, b, sede)

    def nuova(self, fermate: tuple[giri.Fermata, ...]) -> tuple[Forma | None, bool]:
        """L'uscita con sole visite nuove, e se ha senso allungarla: il solo servizio, che allungando cresce, deve gia
        stare nel turno di qualcuno."""
        idonei = frozenset.intersection(*(self.idonei[f.occorrenza] for f in fermate))
        inizio, fine = fermate[0].inizio, fermate[-1].fine
        n = self.persone[fermate[0].occorrenza]
        if len(idonei & self.liberi(inizio, inizio, fine, fine)) < n:
            return None, False
        try:
            p = giri.calcola(fermate, self.r.sede)
        except viaggi.DatiNonDisponibili:
            self.ignoti.update(f.occorrenza for f in fermate)
            return None, True
        if not p.in_orario or p.partenza < self.adesso:
            return None, True
        op = idonei & self.liberi(p.partenza, inizio, fine, p.rientro)
        mezzi = self.mezzi(p.partenza, p.rientro)
        if len(op) < n or not mezzi:
            return None, True
        return Forma(fermate, (), p, n, p.costo(n), tuple(sorted(op, key=lambda u: u.int)), mezzi), True

    def basi(self) -> list[tuple[giri.GiroAttivo, ...]]:
        """I giri confermati non ancora partiti, uno per volta o due di seguito con lo stesso mezzo e la stessa squadra."""
        gruppi: dict[tuple[uuid.UUID, uuid.UUID, frozenset[uuid.UUID]], list[giri.GiroAttivo]] = {}
        mezzi = {m.id for m in self.r.mezzi}
        for g in self.r.giri:
            membri = [self.per_id.get(o) for o in g.equipaggio]
            if g.partenza <= self.adesso or g.veicolo not in mezzi:
                continue
            if any(o is None or not o.nella_sede or not o.profilo.attivo for o in membri):
                continue
            guida = self.per_id[g.conducente]
            if puo_guidare(guida.profilo, guida.autorizzato_guida):
                gruppi.setdefault((g.veicolo, g.conducente, g.equipaggio), []).append(g)
        esito: list[tuple[giri.GiroAttivo, ...]] = []
        for elenco in gruppi.values():
            elenco.sort(key=lambda g: (g.fermate[0].inizio, g.id))
            esito += [(g,) for g in elenco]
            esito += list(pairwise(elenco))
        return esito

    def adatte(self, basi: tuple[giri.GiroAttivo, ...]) -> list[giri.Fermata]:
        """Le visite nuove che la squadra dei giri copre esattamente."""
        squadra = [self.per_id[o].profilo for o in sorted(basi[0].equipaggio, key=lambda u: u.int)]
        ok = {
            i
            for i, o in self.occ.items()
            if self.persone[i] == len(squadra) and copertura(o.requisiti, squadra, o.giorno).completa
        }
        return [f for f in self.fermate if f.occorrenza in ok]

    def estesa(
        self, nuove: tuple[giri.Fermata, ...], basi: tuple[giri.GiroAttivo, ...]
    ) -> tuple[Forma | None, bool]:
        """Il giro confermato con le visite nuove dentro, e se ha senso aggiungerne altre (due visite sovrapposte non si
        sistemano aggiungendone una terza)."""
        sede = self.r.sede
        tutte = giri.ordina([*nuove, *(f for g in basi for f in g.fermate)])
        coppie = list(pairwise(tutte))
        if any(a.fine > b.inizio for a, b in coppie):
            return None, False
        if len(basi) == 2 and not any(
            basi[0].fermate[-1].inizio <= f.inizio <= basi[1].fermate[0].inizio for f in nuove
        ):
            return None, True  # due giri si uniscono solo se una visita nuova sta fra i due
        toccate = {f.occorrenza for f in nuove}
        try:
            p = giri.calcola(tutte, sede)
            if not p.in_orario or p.partenza < self.adesso:
                return None, True
            if any(
                giri.passa_dalla_sede(a, b, sede) for a, b in coppie if {a.occorrenza, b.occorrenza} & toccate
            ):
                return None, True
            costo = p.costo(len(basi[0].equipaggio)) - giri.costo_giri(basi, sede)
        except viaggi.DatiNonDisponibili:
            self.ignoti |= toccate
            return None, True
        senza = slot.senza_giri(self.r, {g.id for g in basi})
        v = slot.visita_del_percorso(p)
        squadra = [o for o in senza.operatori if o.id in basi[0].equipaggio]
        if any(verifica_entro_turno(o.segmenti, v, SENZA_MARGINE, o.occupazioni) for o in squadra):
            return None, True
        mezzo = next(m.dati for m in senza.mezzi if m.id == basi[0].veicolo)
        if not libero(mezzo, Uso(sede.id, sede.id, p.partenza, p.rientro)):
            return None, True
        membri = tuple(sorted(basi[0].equipaggio, key=lambda u: u.int))
        return Forma(nuove, basi, p, len(membri), costo, membri, (basi[0].veicolo,)), True


def forme(
    occorrenze: Sequence[slot.Occorrenza],
    r: slot.Risorse,
    adesso: datetime,
    limite: int,
    scaduto: Callable[[], bool] = lambda: False,
) -> Elenco:
    """Tutte le uscite possibili delle occorrenze, dalle piu corte alle piu lunghe; oltre `limite` uscite provate, o a
    tempo scaduto, l'elenco si ferma e non e completo."""
    e = _Enumeratore(occorrenze, r, adesso)
    trovate: list[Forma] = []
    provate = 0

    def fermati() -> bool:
        return provate >= limite or (provate % 64 == 0 and scaduto())

    def esito(completo: bool) -> Elenco:
        senza = {o.id for o in occorrenze if o.domicilio is None or r.sede.coordinate is None}
        return Elenco(tuple(trovate), completo, frozenset(e.ignoti | senza))

    seguiti: dict[giri.Fermata, list[giri.Fermata]] = {}

    def dopo(a: giri.Fermata) -> list[giri.Fermata]:
        if a not in seguiti:
            seguiti[a] = []
            for b in e.fermate:
                if b.occorrenza == a.occorrenza or e.persone[b.occorrenza] != e.persone[a.occorrenza]:
                    continue
                try:
                    if e.in_fila(a, b):
                        seguiti[a].append(b)
                except viaggi.DatiNonDisponibili:
                    e.ignoti |= {a.occorrenza, b.occorrenza}
        return seguiti[a]

    livello: list[tuple[giri.Fermata, ...]] = [(f,) for f in e.fermate]
    while livello:
        prossimo: list[tuple[giri.Fermata, ...]] = []
        for fermate in livello:
            if fermati():
                return esito(False)
            provate += 1
            forma, avanti = e.nuova(fermate)
            if forma is not None:
                trovate.append(forma)
            if avanti and len(occorrenze) > len(fermate):
                gia = {f.occorrenza for f in fermate}
                prossimo += [(*fermate, b) for b in dopo(fermate[-1]) if b.occorrenza not in gia]
                if len(prossimo) > limite:
                    return esito(False)
        livello = prossimo
    for basi in e.basi():
        adatte = e.adatte(basi)
        livello = [(f,) for f in adatte]
        while livello:
            prossimo = []
            for fermate in livello:
                if fermati():
                    return esito(False)
                provate += 1
                forma, avanti = e.estesa(fermate, basi)
                if forma is not None:
                    trovate.append(forma)
                if avanti:
                    gia = {f.occorrenza for f in fermate}
                    prossimo += [
                        (*fermate, b)
                        for b in adatte
                        if b.occorrenza not in gia and b.inizio >= fermate[-1].fine
                    ]
                    if len(prossimo) > limite:
                        return esito(False)
            livello = prossimo
    return esito(True)


__all__ = [
    "Elenco",
    "Forma",
    "Uscita",
    "con_slot",
    "con_uscite",
    "forme",
    "mezzi_usati",
    "resta_sul_mezzo",
    "slot_di",
    "turni_di",
]
