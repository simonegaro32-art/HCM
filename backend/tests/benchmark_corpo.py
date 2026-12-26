# ruff: noqa: E501, S311 (testo lungo; seme fisso, nessuna crittografia)
"""Casi SINTETICI del benchmark del motore (MAT-029, TST-016; W-ARC-018; DoR M07 §10). Nessun DB, nessun dato reale.

Ogni caso nasce da una classe e da un seme: stesso seme, stesso caso (`impronta`). I semi di calibrazione e quelli di
validazione sono diversi: i limiti si scelgono sui primi e si giudicano sui secondi (TST-016).

Una sede vera non e vuota: le ricerche per una visita sola, le urgenze, le assenze e i guasti partono da una giornata gia
confermata, costruita dal motore stesso con la sola costruzione e un orologio fermo, quindi sempre uguale."""

from __future__ import annotations

import dataclasses
import functools
import hashlib
import json
import random
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal

from hcm_backend import giri, motore, scenari, slot
from hcm_backend.fattibilita import Margine
from hcm_backend.idoneita import RuoloRichiesto
from hcm_backend.viaggi import Punto, Tempi, TempiMatrice, Tratta
from tests.slot_ambiente import (
    ADESSO,
    FUSO,
    GIORNO,
    PUNTO_SEDE,
    Q1,
    Q2,
    SEDE_ID,
    OrologioFinto,
    locale,
    mezzo,
    occorrenza,
    operatore,
    turno,
    u,
)

Azione = Literal["singola", "insieme", "urgenza", "scenari"]
NATI_IN_M08 = ("esecuzione", "in_corsa", "fuori_fino", "prossima_dal", "ritorno")
SEMI_CALIBRAZIONE = tuple(range(1, 6))
SEMI_VALIDAZIONE = tuple(range(101, 111))


class TempiContati(TempiMatrice):
    """La matrice finta che annota le tratte diverse chieste: quante ne pagherebbe un servizio vero, senza riuso."""

    def __init__(self, fuso: str) -> None:
        super().__init__(fuso)
        self.tratte: set[Tratta] = set()

    def _stima(self, t: Tratta) -> int:
        self.tratte.add(t)
        return super()._stima(t)


@dataclass(frozen=True)
class Caso:
    classe: str
    seme: int
    azione: Azione
    occorrenze: tuple[slot.Occorrenza, ...]
    risorse: slot.Risorse
    adesso: datetime = ADESSO
    colpiti: tuple[scenari.Giro, ...] = ()
    # classi di esito ammesse; None = qualunque esito con almeno una proposta (lo controlla `misura`)
    atteso: frozenset[str] | None = None
    tetto_s: float | None = None  # None = quello del prodotto

    @property
    def nome(self) -> str:
        return f"{self.classe}/{self.seme}"

    @property
    def eleggibili(self) -> int:
        """Il denominatore della copertura: le visite chieste, o quelle dei giri colpiti."""
        return len(self.occorrenze) if self.azione != "scenari" else sum(len(g.visite) for g in self.colpiti)


def _semplice(x: Any) -> Any:
    """Una forma sempre uguale del caso, per l'impronta: gli insiemi in ordine, i tempi di viaggio per nome."""
    if isinstance(x, Tempi):
        return "matrice_finta"
    if dataclasses.is_dataclass(x) and not isinstance(x, type):
        # questi campi sono nati in M08: finche sono vuoti non cambia il caso, e le misure di M07 restano confrontabili
        return {
            f.name: _semplice(getattr(x, f.name))
            for f in dataclasses.fields(x)
            if not (f.name in NATI_IN_M08 and not getattr(x, f.name))
        }
    if isinstance(x, (set, frozenset)):
        return sorted((_semplice(y) for y in x), key=str)
    if isinstance(x, (list, tuple)):
        return [_semplice(y) for y in x]
    return x if isinstance(x, (int, float, str, bool, type(None))) else str(x)


def impronta(casi: Iterable[Caso]) -> str:
    h = hashlib.sha256()
    for c in casi:
        h.update(json.dumps(_semplice(c), sort_keys=True).encode())
    return h.hexdigest()


# --- Mattoni ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Taglia:
    """Una sede: persone, mezzi e visite gia confermate nel giorno."""

    operatori: int
    mezzi: int
    confermate: int = 0
    giorni: int = 1


def _casa(rnd: random.Random) -> Punto:
    """Entro circa 8 km dalla sede, piu fitte vicino."""
    return Punto(round(12 + rnd.gauss(0, 0.045), 3), round(42 + rnd.gauss(0, 0.035), 3))


def _requisiti(rnd: random.Random) -> tuple[RuoloRichiesto, ...]:
    if rnd.random() < 0.15:
        return (RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1))
    return (RuoloRichiesto(rnd.choice([Q1, Q1, Q2]), 1),)


def _visita(rnd: random.Random, n: int, g: date = GIORNO, urgenti: float = 0.0) -> slot.Occorrenza:
    ora = rnd.randint(8, 16)
    o = occorrenza(
        n,
        giorno=g,
        da=(ora, rnd.choice([0, 30])),
        a=(min(ora + rnd.choice([1, 2, 3, 4]), 19), 0 if rnd.random() < 0.5 else 30),
        domicilio=_casa(rnd),
        durata_s=rnd.choice([1200, 1800, 1800, 2700, 3600]),
        requisiti=_requisiti(rnd),
    )
    return dataclasses.replace(o, urgente=rnd.random() < urgenti)


def _sede() -> slot.SedeDati:
    return slot.SedeDati(
        SEDE_ID, FUSO, PUNTO_SEDE, 5, Margine(True, 10, 5, 20), 60, TempiContati(FUSO), ritardo_massimo_min=30
    )


def _ore(rnd: random.Random, giorni: Sequence[date]) -> tuple[datetime, datetime]:
    da = locale(rnd.choice(giorni), rnd.randint(9, 15))
    return da, da + timedelta(hours=2)


def _con_impedimento(rnd: random.Random, o: slot.OperatoreDati, giorni: Sequence[date]) -> slot.OperatoreDati:
    """Ogni tanto una persona che non si puo usare, o non sempre: sospesa, in un'altra sede, impegnata per due ore."""
    caso = rnd.random()
    if caso < 0.04:
        return dataclasses.replace(o, profilo=dataclasses.replace(o.profilo, attivo=False))
    if caso < 0.08:
        return dataclasses.replace(o, nella_sede=False)
    return dataclasses.replace(o, occupazioni=(_ore(rnd, giorni),)) if caso < 0.18 else o


def _mezzo_con_impedimento(rnd: random.Random, m: slot.MezzoDati, giorni: Sequence[date]) -> slot.MezzoDati:
    """Come sopra per un mezzo: di un'altra sede, con un fermo programmato, gia preso per due ore."""
    caso = rnd.random()
    if caso < 0.05:
        return dataclasses.replace(m, dati=dataclasses.replace(m.dati, sede=u(9)))
    if caso < 0.15:
        return dataclasses.replace(m, dati=dataclasses.replace(m.dati, blocchi=(_ore(rnd, giorni),)))
    if caso < 0.2:
        return dataclasses.replace(m, dati=dataclasses.replace(m.dati, occupazioni=(_ore(rnd, giorni),)))
    return m


def _risorse(rnd: random.Random, t: Taglia) -> slot.Risorse:
    giorni = [GIORNO + timedelta(days=k) for k in range(t.giorni)]
    ops = []
    for i in range(t.operatori):
        da = (7, 8, 12)[i % 3]
        segmenti = tuple(
            s
            for g in giorni
            if t.giorni == 1 or g.isoweekday() != 7 - i % 2
            for s in turno(g, da, da + 8, pausa=(da + 4, da + 5) if rnd.random() < 0.3 else None)
        )
        # una per qualifica in ogni fascia, le altre a caso
        qualifiche = ((Q1,), (Q2,), (Q1, Q2))[(i // 3) % 3]
        ops.append(
            _con_impedimento(rnd, operatore(100 + i, qualifiche, segmenti, guida=rnd.random() < 0.85), giorni)
        )
    mezzi = tuple(_mezzo_con_impedimento(rnd, mezzo(5000 + i, f"V{i:03d}"), giorni) for i in range(t.mezzi))
    return slot.Risorse(_sede(), tuple(ops), mezzi, giorni_con_turni=frozenset(giorni))


@functools.cache
def _giornata(seme: int, t: Taglia) -> tuple[slot.Risorse, tuple[scenari.Giro, ...]]:
    """Una sede con le sue visite gia confermate, e i giri come li legge chi cerca gli scenari."""
    rnd = random.Random(f"giornata/{seme}/{t}")
    r = _risorse(rnd, t)
    occ = {o.id: o for n in range(t.confermate) for o in [_visita(rnd, 10_000 + n)]}
    if not occ:
        return r, ()
    x = _solo_costruzione(motore.Problema(tuple(occ.values()), r, ADESSO, insieme=True))
    giri_: dict[tuple[uuid.UUID, datetime], list[slot.Slot]] = {}
    for s in x.piani[0].cambi:
        giri_.setdefault((s.veicolo, s.partenza), []).append(s)
    colpiti = []
    for n, slots in enumerate(giri_.values()):
        fermate = tuple(
            giri.Fermata(
                s.occorrenza, s.inizio, occ[s.occorrenza].durata_s, occ[s.occorrenza].domicilio,
                u(s.occorrenza.int + 100_000), u(s.occorrenza.int + 200_000),
            )
            for s in sorted(slots, key=lambda s: s.inizio)
        )  # fmt: skip
        primo = slots[0]
        g = giri.GiroAttivo(
            u(400_000 + n), primo.veicolo, primo.operatori, primo.conducente, fermate, primo.partenza, primo.rientro
        )  # fmt: skip
        r = slot.con_occupazioni(r, g.veicolo, g.equipaggio, [g.intervallo])
        assegnati = {s.occorrenza: s.assegnati for s in slots}
        visite = tuple(
            scenari.Visita(f.visita, f, occ[f.occorrenza], assegnati[f.occorrenza])
            for f in fermate
            if f.visita is not None
        )
        colpiti.append(scenari.Giro(g, visite))
    return dataclasses.replace(r, giri=tuple(c.giro for c in colpiti)), tuple(colpiti)


def _solo_costruzione(p: motore.Problema) -> motore.Soluzione:
    with limiti(VISITE_PER_SOLVER=0, GIRI_A_VUOTO=0):
        return motore.risolvi(p, OrologioFinto(), 1000.0)


class limiti:
    """Cambia per un momento i limiti del motore: solo per misurare."""

    def __init__(self, **valori: float) -> None:
        self.valori = valori
        self.prima: dict[str, Any] = {}

    def __enter__(self) -> None:
        for k, v in self.valori.items():
            self.prima[k] = getattr(motore, k)
            setattr(motore, k, v)

    def __exit__(self, *_: object) -> None:
        for k, v in self.prima.items():
            setattr(motore, k, v)


def _pulite(r: slot.Risorse) -> slot.Risorse:
    """Le stesse risorse con un contatore di tratte nuovo: ogni caso conta le sue."""
    return dataclasses.replace(r, sede=dataclasses.replace(r.sede, tempi=TempiContati(FUSO)))


# --- Classi -----------------------------------------------------------------------------------------------------------

PICCOLA, MEDIA, GRANDE = Taglia(10, 5, 12), Taglia(30, 12, 40), Taglia(80, 30, 120)
GIORNATE = {4: Taglia(12, 5), 8: Taglia(16, 7), 15: Taglia(24, 10), 30: Taglia(40, 15), 60: Taglia(70, 28)}
SERIE = {30: Taglia(12, 5, giorni=30), 62: Taglia(20, 8, giorni=62), 180: Taglia(20, 8, giorni=180)}


def _slot(classe: str, seme: int, t: Taglia) -> Caso:
    r, _ = _giornata(seme, t)
    rnd = random.Random(f"{classe}/{seme}")
    o = dataclasses.replace(
        _visita(rnd, 1), inizio_finestra=locale(GIORNO, 8), fine_finestra=locale(GIORNO, 18)
    )
    return Caso(classe, seme, "singola", (o,), _pulite(r))


def _insieme(classe: str, seme: int, visite: int, t: Taglia) -> Caso:
    rnd = random.Random(f"{classe}/{seme}")
    occ = tuple(_visita(rnd, n + 1, urgenti=0.1) for n in range(visite))
    return Caso(classe, seme, "insieme", occ, _risorse(rnd, t))


def _settimana(classe: str, seme: int) -> Caso:
    rnd = random.Random(f"{classe}/{seme}")
    giorni = [GIORNO + timedelta(days=k) for k in range(7)]
    occ = tuple(
        _visita(rnd, n * 100 + k, g, 0.05)
        for n, g in enumerate(giorni, 1)
        if g.isoweekday() != 7
        for k in range(15)
    )
    return Caso(classe, seme, "insieme", occ, _risorse(rnd, Taglia(24, 10, giorni=7)))


def _serie(classe: str, seme: int, giorni: int) -> Caso:
    """Tre visite alla settimana allo stesso paziente, con qualche visita gia fatta da due persone diverse."""
    rnd = random.Random(f"{classe}/{seme}")
    modello = _visita(rnd, 1)
    storia = ((u(100 + rnd.randrange(3)), 4), (u(103), 1))
    quando = [g for k in range(giorni) if (g := GIORNO + timedelta(days=k)).isoweekday() in (1, 3, 5)]
    ora = rnd.randint(9, 14)
    occ = tuple(
        dataclasses.replace(
            modello, id=u(n), giorno=g, inizio_finestra=locale(g, ora), fine_finestra=locale(g, ora + 2),
            serie=u(77), storia=storia, preferiti=frozenset(k for k, _ in storia),
        )
        for n, g in enumerate(quando, 1)
    )  # fmt: skip
    return Caso(classe, seme, "insieme", occ, _risorse(rnd, SERIE[giorni]))


def _urgenza(classe: str, seme: int, t: Taglia) -> Caso:
    """A meta mattina, con le squadre gia fuori: una visita da cominciare entro due ore."""
    r, _ = _giornata(seme, t)
    rnd = random.Random(f"{classe}/{seme}")
    adesso = locale(GIORNO, rnd.choice([9, 10, 11]), rnd.choice([5, 20, 40]))
    prima = adesso.replace(minute=0) + timedelta(hours=1)
    o = dataclasses.replace(
        occorrenza(1, domicilio=_casa(rnd), requisiti=(RuoloRichiesto(rnd.choice([Q1, Q2]), 1),)),
        inizio_finestra=prima, fine_finestra=prima + timedelta(hours=2), urgente=True,
    )  # fmt: skip
    return Caso(classe, seme, "urgenza", (o,), _pulite(r), adesso, atteso=RICERCA_FINITA)


RICERCA_FINITA = frozenset({"FEASIBLE", "SEARCH_EXHAUSTED_SUBDOMAIN"})


def _assenza(classe: str, seme: int, t: Taglia) -> Caso:
    """La persona con piu visite non viene: le sue visite vanno riorganizzate."""
    r, colpiti = _giornata(seme, t)
    quante: dict[uuid.UUID, int] = {}
    for c in colpiti:
        for o in c.giro.equipaggio:
            quante[o] = quante.get(o, 0) + len(c.visite)
    chi = min(quante, key=lambda o: (-quante[o], o.int))
    r = dataclasses.replace(
        r, operatori=tuple(dataclasses.replace(o, segmenti=()) if o.id == chi else o for o in r.operatori)
    )
    suoi = tuple(c for c in colpiti if chi in c.giro.equipaggio)
    return Caso(classe, seme, "scenari", (), _pulite(r), colpiti=suoi, atteso=RICERCA_FINITA)


def _guasto(classe: str, seme: int, t: Taglia) -> Caso:
    """Il mezzo con piu visite si ferma per tutto il giorno."""
    r, colpiti = _giornata(seme, t)
    quante: dict[uuid.UUID, int] = {}
    for c in colpiti:
        quante[c.giro.veicolo] = quante.get(c.giro.veicolo, 0) + len(c.visite)
    quale = min(quante, key=lambda v: (-quante[v], v.int))
    r = dataclasses.replace(
        r,
        mezzi=tuple(
            dataclasses.replace(m, dati=dataclasses.replace(m.dati, stato="fermo")) if m.id == quale else m
            for m in r.mezzi
        ),
    )
    suoi = tuple(c for c in colpiti if c.giro.veicolo == quale)
    return Caso(classe, seme, "scenari", (), _pulite(r), colpiti=suoi, atteso=RICERCA_FINITA)


def _impossibile(classe: str, seme: int) -> Caso:
    """Nessuno ha la qualifica richiesta: va detto, e dimostrato."""
    x = _insieme(classe, seme, 4, GIORNATE[4])
    solo_q1 = tuple(
        dataclasses.replace(o, profilo=operatore(o.id.int, (Q1,)).profilo) for o in x.risorse.operatori
    )
    occ = tuple(dataclasses.replace(o, requisiti=(RuoloRichiesto(Q2, 1),)) for o in x.occorrenze)
    return dataclasses.replace(
        x, occorrenze=occ, risorse=dataclasses.replace(x.risorse, operatori=solo_q1),
        atteso=frozenset({"INFEASIBLE_PROVEN"}),
    )  # fmt: skip


def _senza_strada(classe: str, seme: int) -> Caso:
    """Manca la posizione della sede: nessuna stima, nessuna proposta inventata."""
    x = _insieme(classe, seme, 4, GIORNATE[4])
    s = dataclasses.replace(x.risorse.sede, coordinate=None)
    return dataclasses.replace(
        x, risorse=dataclasses.replace(x.risorse, sede=s), atteso=frozenset({"DATA_UNAVAILABLE"})
    )


def _senza_tempo(classe: str, seme: int) -> Caso:
    """Un tetto minuscolo: con o senza una soluzione, mai «impossibile»."""
    x = _insieme(classe, seme, 30, GIORNATE[30])
    return dataclasses.replace(
        x, tetto_s=0.02, atteso=frozenset({"TIME_LIMIT_FEASIBLE", "TIME_LIMIT_NO_SOLUTION"})
    )


@dataclass(frozen=True)
class Classe:
    nome: str
    che_cosa: str
    crea: Any = field(repr=False)

    def caso(self, seme: int) -> Caso:
        x: Caso = self.crea(self.nome, seme)
        return x


CLASSI: dict[str, Classe] = {
    c.nome: c
    for c in (
        Classe("slot_piccola", "una visita, sede con 10 operatori e 12 visite gia fissate", lambda n, s: _slot(n, s, PICCOLA)),
        Classe("slot_media", "una visita, 30 operatori e 40 visite gia fissate", lambda n, s: _slot(n, s, MEDIA)),
        Classe("slot_grande", "una visita, 80 operatori e 120 visite gia fissate", lambda n, s: _slot(n, s, GRANDE)),
        *(
            Classe(f"giornata_{v}", f"{v} visite nuove insieme, {t.operatori} operatori", lambda n, s, v=v, t=t: _insieme(n, s, v, t))
            for v, t in GIORNATE.items()
        ),
        Classe("settimana_90", "90 visite nuove in sei giorni, 24 operatori", _settimana),
        *(
            Classe(f"serie_{g}", f"tre visite a settimana per {g} giorni, {t.operatori} operatori", lambda n, s, g=g: _serie(n, s, g))
            for g, t in SERIE.items()
        ),
        Classe("urgenza_media", "urgenza a giornata cominciata, 30 operatori", lambda n, s: _urgenza(n, s, MEDIA)),
        Classe("urgenza_grande", "urgenza a giornata cominciata, 80 operatori", lambda n, s: _urgenza(n, s, GRANDE)),
        Classe("assenza_media", "manca la persona con piu visite, 30 operatori", lambda n, s: _assenza(n, s, MEDIA)),
        Classe("assenza_grande", "manca la persona con piu visite, 80 operatori", lambda n, s: _assenza(n, s, GRANDE)),
        Classe("guasto_media", "si ferma il mezzo con piu visite, 30 operatori", lambda n, s: _guasto(n, s, MEDIA)),
        Classe("impossibile", "nessuno ha la qualifica", _impossibile),
        Classe("senza_strada", "manca la posizione della sede", _senza_strada),
        Classe("senza_tempo", "tetto di 0,02 secondi", _senza_tempo),
    )
}  # fmt: skip
