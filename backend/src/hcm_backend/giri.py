"""Giri con piu visite: tragitti da un domicilio al successivo, attese, rientri e costo (W-OPT-005 parte ordinaria,
W-OPT-007, W-OPT-009; MAT-005, MAT-012, MAT-013, MAT-014, MAT-017; BR-OPS-002; DEC-119, DEC-120; DoR M07 §4).

Regole PURE, senza database, orologio ne rete. Un giro e un'uscita sede -> visita -> ... -> visita -> sede con UN mezzo e
UN equipaggio fissi. Sostituisce il blocco di una sola visita di DEC-98 p.1, che ne resta il caso con una fermata.

1. Ogni visita parte appena finita la precedente; il tragitto e quello fra i due domicili, stimato all'istante di
   partenza, con il margine della sede (DEC-63) applicato a OGNI tratta una sola volta. Se si arriva prima dell'orario
   previsto si aspetta li; se si arriva dopo, il giro non e percorribile (`in_orario` falso). L'orario CONCORDATO non si
   sposta MAI; quello previsto e lo stesso, tranne dopo un'urgenza approvata che lo ritarda (`ritardi.py`, DEC-129).
2. Rientro intermedio (MAT-013): fra due visite con un vuoto superiore alla soglia della sede
   (`intermediate_return_threshold_minutes`) e il tempo per passare dalla sede, si rientra: sono due giri distinti.
3. Una visita entra in un giro solo se l'equipaggio la copre ESATTAMENTE (nessun accompagnatore inutile, HCM-06 §6.2):
   tutte le visite di un giro hanno la stessa squadra e lo stesso mezzo.
4. Costo L = minuti di viaggio del mezzo + minuti di attesa di ogni persona + penalita per le attese lunghe. I
   coefficienti sono PROVVISORI (TBD-07, DEC-120); i km non si contano a parte perche nella matrice finta sono
   proporzionali ai minuti. Il costo di un inserimento e la DIFFERENZA fra il giro nuovo e quelli che sostituisce.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import pairwise
from typing import TYPE_CHECKING

from hcm_backend import viaggi

if TYPE_CHECKING:
    from hcm_backend.slot import SedeDati

Intervallo = tuple[datetime, datetime]
# PROVVISORI (TBD-07, DEC-120)
C_VIAGGIO = 1  # per minuto di viaggio del mezzo
C_ATTESA = 1  # per minuto di attesa di ogni persona
ATTESA_LUNGA_MIN = 30  # oltre, ogni minuto di attesa costa il doppio


@dataclass(frozen=True)
class Previsto:
    """Quando una visita comincia e finisce davvero, secondo l'ultimo ritardo segnalato (DEC-138). `segnalata`: lo ha detto
    chi ha segnalato; altrimenti e il calcolo per una visita che viene dopo."""

    inizio: datetime
    fine: datetime
    segnalata: bool


@dataclass(frozen=True)
class Fermata:
    """Una visita dentro un giro. `inizio` e l'orario PREVISTO: quello concordato piu il ritardo gia approvato (quasi
    sempre zero)."""

    occorrenza: uuid.UUID
    inizio: datetime
    durata_s: int
    domicilio: viaggi.Punto | None
    # solo per una visita gia confermata: la visita e la sua revisione corrente
    visita: uuid.UUID | None = None
    revisione: uuid.UUID | None = None
    ritardo_s: int = 0
    previsto: Previsto | None = field(default=None, compare=False)
    # lo stato registrato sul posto (`esecuzione.py`); None: nessuno ha registrato niente
    esecuzione: str | None = field(default=None, compare=False)

    def cominciata(self, adesso: datetime) -> bool:
        """Registrata dalla squadra, anche in anticipo, oppure passata l'ora in cui doveva cominciare."""
        return self.esecuzione is not None or self.inizio_reale <= adesso

    @property
    def inizio_reale(self) -> datetime:
        return self.previsto.inizio if self.previsto is not None else self.inizio

    @property
    def fine_reale(self) -> datetime:
        return self.previsto.fine if self.previsto is not None else self.fine

    @property
    def fine(self) -> datetime:
        return self.inizio + timedelta(seconds=self.durata_s)

    @property
    def concordato(self) -> datetime:
        return self.inizio - timedelta(seconds=self.ritardo_s)

    def prevista(self, inizio: datetime) -> Fermata:
        """La stessa visita, con lo stesso orario concordato, che si prevede cominci a `inizio`."""
        ritardo = int((inizio - self.concordato).total_seconds())
        return dataclasses.replace(self, inizio=inizio, ritardo_s=ritardo)


@dataclass(frozen=True)
class Tratta:
    partenza: datetime
    arrivo: datetime  # margine compreso
    viaggio_min: int
    margine_min: int


@dataclass(frozen=True)
class Percorso:
    """Un giro calcolato: `tratte` ha una voce in piu delle fermate (dalla sede e verso la sede)."""

    fermate: tuple[Fermata, ...]
    tratte: tuple[Tratta, ...]
    partenza: datetime  # preparazione del mezzo compresa
    rientro: datetime
    in_orario: bool

    @property
    def viaggio_min(self) -> int:
        return sum(x.viaggio_min for x in self.tratte)

    @property
    def attese_min(self) -> tuple[int, ...]:
        """Minuti interi di attesa davanti a ogni visita dopo la prima."""
        return tuple(
            max(0, int((f.inizio - x.arrivo).total_seconds() // 60))
            for f, x in zip(self.fermate[1:], self.tratte[1:-1], strict=True)
        )

    def costo(self, persone: int) -> int:
        attesa = sum(a + max(0, a - ATTESA_LUNGA_MIN) for a in self.attese_min)
        return C_VIAGGIO * self.viaggio_min + C_ATTESA * persone * attesa


@dataclass(frozen=True)
class GiroAttivo:
    """Un giro confermato: mezzo ed equipaggio sono occupati per tutto `intervallo`."""

    id: uuid.UUID
    veicolo: uuid.UUID
    equipaggio: frozenset[uuid.UUID]
    conducente: uuid.UUID
    fermate: tuple[Fermata, ...]
    partenza: datetime
    rientro: datetime

    @property
    def intervallo(self) -> Intervallo:
        return (self.partenza, self.rientro)

    @property
    def in_ritardo(self) -> bool:
        return any(f.inizio_reale > f.inizio or f.fine_reale > f.fine for f in self.fermate)

    @property
    def impegno_reale(self) -> Intervallo:
        """Fin quando squadra e mezzo sono fuori davvero, mai meno di `intervallo`."""
        ultima = self.fermate[-1]
        return (self.partenza, self.rientro + max(timedelta(0), ultima.fine_reale - ultima.fine))


def ordina(fermate: Iterable[Fermata]) -> tuple[Fermata, ...]:
    return tuple(sorted(fermate, key=lambda f: (f.inizio, f.occorrenza)))


def arrivo(da: Fermata, viaggio_min: int, sede: SedeDati) -> datetime:
    """Quando si arriva ripartendo appena finita `da`, con il margine della sede."""
    return da.fine + timedelta(minutes=viaggio_min + sede.margine.minuti(viaggio_min))


def _tratta(da: Fermata, a: Fermata | None, sede: SedeDati) -> Tratta:
    """Si riparte appena finita la visita `da`; `a` None = si torna in sede."""
    partenza = da.fine
    arrivo, estremo = (a.domicilio, a.occorrenza) if a is not None else (sede.coordinate, None)
    m = sede.tempi.partendo(da.domicilio, arrivo, partenza, (da.occorrenza, estremo))
    g = sede.margine.minuti(m)
    return Tratta(partenza, partenza + timedelta(minutes=m + g), m, g)


def arrivo_a(da: Fermata, a: Fermata, sede: SedeDati) -> datetime:
    """Quando si arriva da `a` ripartendo appena finita `da`, margine compreso."""
    return _tratta(da, a, sede).arrivo


def calcola(fermate: Iterable[Fermata], sede: SedeDati) -> Percorso:
    """Il giro sede -> fermate in ordine di orario -> sede. `DatiNonDisponibili` se mancano coordinate (mai zero)."""
    elenco = ordina(fermate)
    if not elenco:
        raise ValueError("giro senza visite")
    prima, ultima = elenco[0], elenco[-1]
    andata = sede.tempi.arrivando(sede.coordinate, prima.domicilio, prima.inizio, (None, prima.occorrenza))
    marg = sede.margine.minuti(andata)
    via = prima.inizio - timedelta(minutes=andata + marg)
    tratte = [Tratta(via, prima.inizio, andata, marg)]
    in_orario = True
    for i, j in pairwise(elenco):
        x = _tratta(i, j, sede)
        in_orario = in_orario and x.arrivo <= j.inizio
        tratte.append(x)
    ritorno = _tratta(ultima, None, sede)
    tratte.append(ritorno)
    # la preparazione del mezzo e un'attesa prima della partenza: sta nell'occupazione e nel turno (DEC-63)
    return Percorso(
        elenco, tuple(tratte), via - timedelta(minutes=sede.preparazione_min), ritorno.arrivo, in_orario
    )


def passa_dalla_sede(i: Fermata, j: Fermata, sede: SedeDati) -> bool:
    """MAT-013: il vuoto lordo fra due visite supera la soglia e c'e il tempo di rientrare, preparare il mezzo e ripartire."""
    if j.inizio - i.fine <= timedelta(minutes=sede.soglia_rientro_min):
        return False
    return calcola([i], sede).rientro <= calcola([j], sede).partenza


def scomponi(fermate: Iterable[Fermata], sede: SedeDati) -> list[tuple[Fermata, ...]]:
    """Le visite rimaste quando una esce dal giro: si resta fuori dove il vuoto e breve, altrimenti si passa dalla sede."""
    gruppi: list[list[Fermata]] = []
    for f in ordina(fermate):
        if gruppi and not passa_dalla_sede(gruppi[-1][-1], f, sede):
            gruppi[-1].append(f)
        else:
            gruppi.append([f])
    return [tuple(g) for g in gruppi]


def unisci(nuova: Fermata, basi: Sequence[GiroAttivo], sede: SedeDati) -> Percorso | None:
    """Il giro con la visita nuova dentro (o accanto a) i giri `basi`. None se non e percorribile in orario, se due
    visite si sovrappongono o se in un punto toccato dalla visita nuova si dovrebbe passare dalla sede."""
    elenco = ordina([nuova, *(f for g in basi for f in g.fermate)])
    if any(i.fine > j.inizio for i, j in pairwise(elenco)):
        return None
    p = calcola(elenco, sede)
    if not p.in_orario:
        return None
    if any(passa_dalla_sede(i, j, sede) for i, j in pairwise(elenco) if nuova in (i, j)):
        return None
    return p


def basi_possibili(giri: Iterable[GiroAttivo], inizio: datetime) -> list[tuple[GiroAttivo, ...]]:
    """Per giri dello STESSO mezzo ed equipaggio: quello che contiene l'orario, oppure il precedente, il successivo e i
    due insieme. Quelli piu lontani hanno in mezzo un altro giro."""
    elenco = sorted(giri, key=lambda g: (g.fermate[0].inizio, g.id))
    prima = next((g for g in reversed(elenco) if g.fermate[0].inizio <= inizio), None)
    dopo = next((g for g in elenco if g.fermate[0].inizio > inizio), None)
    if prima is not None and prima.fermate[-1].inizio >= inizio:
        return [(prima,)]
    esito = [(g,) for g in (prima, dopo) if g is not None]
    return [*esito, (prima, dopo)] if prima is not None and dopo is not None else [*esito]


def costo_giri(giri: Iterable[GiroAttivo], sede: SedeDati) -> int:
    """Costo dei giri com'erano prima dell'inserimento, con le stesse stime del giro nuovo."""
    return sum(calcola(g.fermate, sede).costo(len(g.equipaggio)) for g in giri)


def ricomponi(fermate: Sequence[Fermata], sede: SedeDati, intervallo: Intervallo) -> list[Percorso]:
    """I giri delle visite rimaste quando una lascia il giro che occupava `intervallo`: uno per ogni gruppo di `scomponi`.

    Mezzo ed equipaggio restano impegnati al massimo dentro `intervallo`: togliere una visita non prende mai tempo nuovo,
    quindi riesce sempre. Se il tempo non basta (o mancano le coordinate, e allora le tratte sono vuote) lo segnala la
    rivalutazione con `blocco_incoerente` o `dati_non_disponibili`."""
    if not fermate:
        return []
    try:
        percorsi = [calcola(g, sede) for g in scomponi(fermate, sede)]
    except viaggi.DatiNonDisponibili:
        return [Percorso(ordina(fermate), (), *intervallo, False)]
    return [_entro(p, intervallo) for p in percorsi]


def _reale(f: Fermata, inizio: datetime, fine: datetime) -> Fermata:
    return dataclasses.replace(f, inizio=inizio, durata_s=int((fine - inizio).total_seconds()), previsto=None)


def _per_le_tolte(
    g: GiroAttivo, restano: Collection[uuid.UUID], sede: SedeDati, adesso: datetime
) -> list[tuple[Fermata, datetime]]:
    """Per ogni visita tolta che tiene comunque fuori la squadra: fin quando non e di nuovo in sede. Sono la prossima visita, se
    ci stanno gia andando (arrivano li e tornano), e quelle segnalate in ritardo, prima del quale non si muovono."""
    esito: list[tuple[Fermata, datetime]] = []
    prossima = next((f for f in g.fermate if not f.cominciata(adesso)), None)
    # una visita piu avanti gia segnata come non eseguita non dice dove si trova la squadra
    iniziate = [
        f for f in g.fermate if f.cominciata(adesso) and (prossima is None or f.inizio < prossima.inizio)
    ]
    if prossima is not None and prossima.visita not in restano:
        if iniziate:
            u = _reale(iniziate[-1], iniziate[-1].inizio_reale, iniziate[-1].fine_reale)
            per_strada = u.fine <= adesso and not passa_dalla_sede(u, prossima, sede)
        else:
            per_strada = g.partenza <= adesso
        if per_strada:
            arrivo = _reale(prossima, prossima.inizio_reale, prossima.inizio_reale)
            esito.append((prossima, calcola([arrivo], sede).rientro))
    for f in g.fermate:
        if f.visita in restano or f.previsto is None or not f.previsto.segnalata:
            continue
        if f.previsto.inizio > f.inizio:
            esito.append((f, calcola([_reale(f, f.previsto.inizio, f.previsto.fine)], sede).partenza))
    return esito


def catena(g: GiroAttivo, restano: Collection[uuid.UUID], sede: SedeDati, adesso: datetime) -> list[Fermata]:
    """Le visite `restano` di un giro agli orari VERI, se le altre si tolgono: quelle cominciate o segnalate come segnalato, le
    altre al loro orario oppure appena la squadra arriva."""
    limiti = _per_le_tolte(g, restano, sede, adesso)
    esito: list[Fermata] = []
    for f in g.fermate:
        if f.visita not in restano:
            continue
        da, fine = f.inizio, f.fine
        if f.previsto is not None and (f.previsto.segnalata or f.previsto.inizio <= adesso):
            da, fine = f.previsto.inizio, f.previsto.fine
        durata = fine - da
        if da > adesso:
            andata = f.inizio - calcola([_reale(f, f.inizio, f.fine)], sede).partenza if limiti else None
            for tolta, libera in limiti:
                if andata is not None and tolta.inizio < f.inizio:
                    da = max(da, libera + andata)
            if esito:
                da = max(da, arrivo_a(esito[-1], f, sede))
        esito.append(_reale(f, da, da + durata))
    return esito


def impegni_reali(
    g: GiroAttivo, restano: Collection[uuid.UUID], sede: SedeDati, adesso: datetime
) -> list[Intervallo]:
    """Quando squadra e mezzo di `g` sono impegnati DAVVERO, se le visite `restano` rimangono a loro e le altre no. Vuoto se il
    giro va come previsto. Lo usano la ricerca e la conferma di uno scenario."""
    esito: list[Intervallo] = []
    try:
        limiti = _per_le_tolte(g, restano, sede, adesso)
        vere = catena(g, restano, sede, adesso) if g.in_ritardo or limiti else []
        if vere:
            esito += [(p.partenza, p.rientro) for p in (calcola(x, sede) for x in scomponi(vere, sede))]
        for f, libera in limiti:
            fatte = [x for x in vere if x.inizio < f.inizio]
            da = calcola([fatte[-1]], sede).rientro if fatte else g.partenza
            if libera > da:
                esito.append((da, libera))
    except viaggi.DatiNonDisponibili:
        return [g.impegno_reale]
    return esito


def _entro(p: Percorso, intervallo: Intervallo) -> Percorso:
    partenza, rientro = max(p.partenza, intervallo[0]), min(p.rientro, intervallo[1])
    if (partenza, rientro) == (p.partenza, p.rientro):
        return p
    prima, ultima = p.tratte[0], p.tratte[-1]
    tratte = (
        dataclasses.replace(prima, partenza=max(prima.partenza, partenza)),
        *p.tratte[1:-1],
        dataclasses.replace(ultima, arrivo=rientro),
    )
    return Percorso(p.fermate, tratte, partenza, rientro, False)
