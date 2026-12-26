"""Scenari di riorganizzazione: come rimettere in piedi piu visite confermate insieme (W-STA-004, W-STA-010, W-VEH-005,
W-HUB-005, W-OPT-014; CA-STA-004-01, CA-STA-010-01, CA-VEH-005-01, CA-HUB-005-01; MAT-022...024; DEC-137; DoR M07 §9).

Regole PURE, senza database, rete ne orologio di sistema. Uno scenario PROPONE: nessuna visita cambia finche una persona non lo
conferma tutto intero.

1. Si parte dai giri che contengono le visite colpite. Una visita gia cominciata e congelata. Delle altre restano dove sono
   quelle che, tolte le colpite, si possono ancora fare con lo stesso mezzo e le stesse persone: il gruppo piu grande che
   regge (`tenute`), giudicato con la stessa regola della fattibilita corrente.
2. Le altre si ricollocano con il motore (`motore.risolvi`), tutte insieme e senza spostare nient'altro:
   - prima agli STESSI orari, cambiando solo persone o mezzo: nessuna telefonata;
   - se qualcuna resta fuori, quelle sole su tutta la loro finestra: per loro si richiama il paziente;
   - poi le alternative, senza le persone piu usate negli scenari gia trovati.
3. Una visita che nessuno puo fare resta confermata con la squadra di prima e non fattibile: lo scenario la elenca fra le
   irrisolte e tiene occupato il suo tempo, che nessuno riusa.
4. Al piu tre scenari diversi (stessa firma = stesso scenario), in ordine: piu visite recuperate, meno orari cambiati, meno
   cambi di mezzo, costo minore. Meno di tre se non ce ne sono: mai riempitivi.

Una visita con un ritardo gia approvato non si ricolloca qui (si usa la modifica assistita).
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import dataclasses
import itertools
import uuid
from collections import Counter
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from hcm_backend import giri, motore, slot, validatore, viaggi
from hcm_backend.fattibilita_corrente import MOTIVI, valuta
from hcm_backend.idoneita import Posto, puo_guidare
from hcm_backend.validatore import CambioProposto

SCENARI_MASSIMI = 3
TETTO_SECONDI = slot.TETTO_SECONDI  # PROVVISORIO: per tutti gli scenari di una ricerca
ENUMERATE = 8  # fino a qui si provano tutti i gruppi di visite che possono restare
TENTATIVI = 4  # ricalcoli perche una visita irrisolta tiene occupato il suo tempo
STESSO_ORARIO = timedelta(minutes=slot.GRIGLIA_MINUTI)
CODICI: tuple[str, ...] = (
    *MOTIVI, "ritardo_oltre_soglia", "turni_mancanti", "gia_iniziata", "ritardo_approvato", "tempo_scaduto",
)  # fmt: skip
_TRADUCI = {"cambio_mezzo": "cambio_non_approvato"}


@dataclass(frozen=True)
class Visita:
    """Una visita confermata di un giro colpito, com'e concordata."""

    id: uuid.UUID
    fermata: giri.Fermata
    occorrenza: slot.Occorrenza  # durata e domicilio dell'accordo, finestra dell'occorrenza
    assegnati: tuple[tuple[Posto, uuid.UUID], ...]
    da_spostare: bool = False  # non puo restare anche se il suo orario regge (ritardo del giro, sostituzione)


@dataclass(frozen=True)
class Giro:
    giro: giri.GiroAttivo
    visite: tuple[Visita, ...]

    @property
    def id(self) -> uuid.UUID:
        return self.giro.id


@dataclass(frozen=True)
class Scenario:
    cambi: tuple[CambioProposto, ...]
    irrisolte: tuple[tuple[uuid.UUID, tuple[str, ...]], ...]  # visita -> motivi
    costo: int
    orari_cambiati: int
    cambi_mezzo: int

    @property
    def firma(self) -> frozenset[tuple[object, ...]]:
        return frozenset(
            (c.occorrenza.id, c.inizio, c.veicolo, c.conducente, frozenset(c.assegnati)) for c in self.cambi
        )

    @property
    def ordine(self) -> tuple[int, int, int, int]:
        return (-len(self.cambi), self.orari_cambiati, self.cambi_mezzo, self.costo)


@dataclass(frozen=True)
class Esito:
    classe: motore.ClasseEsito
    scenari: tuple[Scenario, ...] = ()
    colpite: tuple[tuple[uuid.UUID, tuple[str, ...]], ...] = ()  # non si ricollocano: visita -> motivi
    da_ricollocare: tuple[uuid.UUID, ...] = ()
    codici: Mapping[str, int] = field(default_factory=dict)
    algoritmo: str = motore.VERSIONE


def codici_noti(codici: Collection[str]) -> tuple[str, ...]:
    """Solo codici dell'elenco chiuso; un codice che il motore non spiega diventa `non_valutata`."""
    tradotti = {_TRADUCI.get(c, c) for c in codici}
    return tuple(c for c in CODICI if c in {x if x in CODICI else "non_valutata" for x in tradotti})


def allo_stesso_orario(o: slot.Occorrenza, inizio: datetime) -> slot.Occorrenza:
    """L'occorrenza che ammette solo l'orario gia concordato col paziente, qualunque sia oggi la sua finestra."""
    return dataclasses.replace(
        o, inizio_finestra=inizio, fine_finestra=inizio + STESSO_ORARIO, modalita="inizio"
    )


def congelata(v: Visita, adesso: datetime) -> bool:
    """MAT-023: una visita gia cominciata non si sposta. Conta cio che ha registrato la squadra (DEC-145); se si sa in ritardo,
    quando comincia davvero (DEC-138)."""
    return v.fermata.cominciata(adesso)


# --- Cio che resta di un giro ---------------------------------------------------------------------------------------


def resto(g: giri.GiroAttivo, fuori: Collection[uuid.UUID], irrisolte: Collection[uuid.UUID], sede: slot.SedeDati) -> list[giri.Percorso]:  # fmt: skip
    """Come si riscrive il giro `g` quando ne escono le visite `fuori`: stesso mezzo e stesse persone, mai oltre il tempo che
    occupava. Le irrisolte fanno uscita a se se si puo, cosi non rendono incerte quelle che restano. Lo usano la ricerca e la
    conferma: non possono divergere."""
    restano = [f for f in g.fermate if f.visita not in fuori]
    ferme = [f for f in restano if f.visita in irrisolte]
    buone = [f for f in restano if f.visita not in irrisolte]
    if ferme and buone:
        separati = [
            *giri.ricomponi(buone, sede, g.intervallo),
            *giri.ricomponi(ferme, sede, g.intervallo),
        ]
        separati.sort(key=lambda p: p.partenza)
        if all(a.rientro <= b.partenza for a, b in itertools.pairwise(separati)):
            return separati
    return giri.ricomponi(restano, sede, g.intervallo)


def dopo(
    libere: slot.Risorse,
    toccati: Sequence[giri.GiroAttivo],
    cambiate: Collection[uuid.UUID],
    irrisolte: Collection[uuid.UUID],
    adesso: datetime,
) -> tuple[slot.Risorse, list[tuple[giri.GiroAttivo, list[giri.Percorso]]]]:
    """Le risorse `libere` (senza i giri `toccati`) con occupato cio che di quei giri si riscrive, e come si riscrive. Chi e in
    ritardo o gia per strada e occupato anche per il tempo vero (`giri.impegni_reali`)."""
    riscritti = [(g, resto(g, cambiate, irrisolte, libere.sede)) for g in toccati]
    for g, percorsi in riscritti:
        restano = {f.visita for f in g.fermate if f.visita is not None} - set(cambiate)
        impegni = [(p.partenza, p.rientro) for p in percorsi]
        impegni += giri.impegni_reali(g, restano, libere.sede, adesso)
        libere = slot.con_occupazioni(libere, g.veicolo, g.equipaggio, impegni)
    return libere, riscritti


def _senza(r: slot.Risorse, colpiti: Sequence[Giro]) -> slot.Risorse:
    """Le risorse come se i giri non ci fossero, ritardi compresi."""
    return slot.senza_giri(r, {g.id for g in colpiti}, ritardi=True)


def _cambio(v: Visita, g: giri.GiroAttivo, p: giri.Percorso) -> CambioProposto:
    return CambioProposto(
        occorrenza=v.occorrenza,
        inizio=v.fermata.concordato,
        veicolo=g.veicolo,
        assegnati=v.assegnati,
        conducente=g.conducente,
        partenza=p.partenza,
        rientro=p.rientro,
        vicine=tuple(f for f in p.fermate if f.visita != v.id),
        ritardo_s=v.fermata.ritardo_s,
    )


def _regge(
    g: Giro,
    tenute: Collection[uuid.UUID],
    ferme: Collection[uuid.UUID],
    libere: slot.Risorse,
    adesso: datetime,
) -> bool:
    """Tutte le visite `tenute` si possono fare con la squadra e il mezzo di prima, tolte le altre: secondo il giro e, se si sa
    in ritardo, anche agli orari veri."""
    fuori = {v.id for v in g.visite} - set(tenute) - set(ferme)
    per_id = {v.id: v for v in g.visite}
    percorsi = resto(g.giro, fuori, (), libere.sede)
    if g.giro.in_ritardo or g.giro.partenza <= adesso:
        orari = {f.visita: f.inizio for f in g.giro.fermate}
        restano = {f.visita for f in g.giro.fermate if f.visita is not None} - fuori
        try:
            veri = giri.catena(g.giro, restano, libere.sede, adesso)
            if any(f.visita in tenute and f.inizio > orari[f.visita] for f in veri):
                return False
            percorsi += [giri.calcola(x, libere.sede) for x in giri.scomponi(veri, libere.sede)]
        except viaggi.DatiNonDisponibili:
            return False
    for p in percorsi:
        for f in p.fermate:
            if f.visita in tenute and f.visita is not None:
                if valuta(_cambio(per_id[f.visita], g.giro, p), libere).stato != "fattibile":
                    return False
    return True


def tenute(g: Giro, libere: slot.Risorse, adesso: datetime) -> frozenset[uuid.UUID]:
    """Il gruppo piu grande di visite non cominciate che puo restare nel giro (a parita, le prime in orario)."""
    ferme = [v.id for v in g.visite if congelata(v, adesso)]
    possibili = [
        v.id
        for v in sorted(g.visite, key=lambda v: (v.fermata.inizio, v.id))
        if not congelata(v, adesso) and not v.da_spostare
    ]
    if len(possibili) <= ENUMERATE:
        for n in range(len(possibili), 0, -1):
            for gruppo in itertools.combinations(possibili, n):
                if _regge(g, gruppo, ferme, libere, adesso):
                    return frozenset(gruppo)
        return frozenset()
    scelte: list[uuid.UUID] = []  # troppe per provarle tutte: una per volta, in ordine di orario
    for v in possibili:
        if _regge(g, [*scelte, v], ferme, libere, adesso):
            scelte.append(v)
    return frozenset(scelte)


# --- Ricerca ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Posate:
    slot: tuple[slot.Slot, ...]
    fuori: dict[uuid.UUID, tuple[str, ...]]  # occorrenza -> motivi


class _Ricerca:
    def __init__(
        self,
        colpiti: Sequence[Giro],
        risorse: slot.Risorse,
        adesso: datetime,
        orologio: Callable[[], float],
        tetto_s: float,
        urgente: slot.Occorrenza | None,
    ) -> None:
        self.colpiti, self.adesso, self.orologio = tuple(colpiti), adesso, orologio
        self.risorse, self.urgente = risorse, urgente
        self.fine = orologio() + tetto_s
        self.libere = _senza(risorse, colpiti)
        self.visite = {v.occorrenza.id: v for g in colpiti for v in g.visite}
        self.spostabili: list[Visita] = []
        self.escluse: dict[uuid.UUID, tuple[str, ...]] = {}  # da sistemare, ma non da qui
        self.metodi: set[str] = set()
        self.classi: set[str] = set()
        self.fermi: dict[
            uuid.UUID, tuple[str, ...]
        ] = {}  # perche l'ultimo tentativo non ha dato uno scenario
        for g in colpiti:
            restano = tenute(g, self.libere, adesso)
            for v in g.visite:
                if congelata(v, adesso):
                    if v.da_spostare:
                        self.escluse[v.id] = ("gia_iniziata",)
                elif v.id in restano:
                    continue
                elif v.fermata.ritardo_s:
                    self.escluse[v.id] = ("ritardo_approvato",)
                else:
                    self.spostabili.append(v)
        self.spostabili.sort(key=lambda v: (v.fermata.inizio, v.id))

    def _occorrenza(self, v: Visita, stesso_orario: bool) -> slot.Occorrenza:
        squadra = frozenset(o for _, o in v.assegnati)
        o = dataclasses.replace(v.occorrenza, preferiti=squadra, serie=None, storia=())
        return allo_stesso_orario(o, v.fermata.concordato) if stesso_orario else o

    def occupate(
        self,
        cambiate: Collection[uuid.UUID],
        irrisolte: Collection[uuid.UUID],
        esclusi: Collection[uuid.UUID] = (),
    ) -> slot.Risorse:
        toccati = [g for g in self.colpiti if any(v.id in cambiate for v in g.visite)]
        r, _ = dopo(
            _senza(self.risorse, toccati), [g.giro for g in toccati], cambiate, irrisolte, self.adesso
        )
        if esclusi:
            r = dataclasses.replace(r, operatori=tuple(o for o in r.operatori if o.id not in esclusi))
        return r

    def _risolvi(self, occ: Sequence[slot.Occorrenza], r: slot.Risorse, quota: float) -> _Posate:
        tempo = (self.fine - self.orologio()) * quota
        if tempo <= 0 or not occ:
            return _Posate((), {o.id: ("tempo_scaduto",) for o in occ})
        x = motore.risolvi(motore.Problema(tuple(occ), r, self.adesso, insieme=True), self.orologio, tempo)
        self.metodi.add(x.algoritmo)
        self.classi.add(x.classe)
        servite = x.piani[0].cambi if x.piani else ()
        posate = {s.occorrenza for s in servite}
        motivi = {u.occorrenza: u for u in x.scoperte}
        fuori: dict[uuid.UUID, tuple[str, ...]] = {}
        for o in occ:
            if o.id in posate:
                continue
            u = motivi.get(o.id)
            codici = codici_noti(u.codici) if u is not None else ()
            scaduto = u is None or u.classe.startswith("TIME_LIMIT")
            fuori[o.id] = codici or (("tempo_scaduto",) if scaduto else ("non_valutata",))
        return _Posate(servite, fuori)

    def piano(self, esclusi: Collection[uuid.UUID], altri_orari: bool, quota: float) -> Scenario | None:
        """Uno scenario: tutte le visite agli stessi orari; con `altri_orari` quelle rimaste fuori su tutta la finestra."""
        cercate = list(self.spostabili)
        irrisolte = dict(self.escluse)
        for _ in range(TENTATIVI):
            ids = {v.id for v in cercate}
            r = self.occupate(ids, irrisolte, esclusi)
            occ = [self._occorrenza(v, True) for v in cercate]
            extra = [self.urgente] if self.urgente is not None else []
            x = self._risolvi([*occ, *extra], r, quota)
            larghe: set[uuid.UUID] = set()
            if altri_orari and x.fuori:
                larghe = set(x.fuori) if self.urgente is None else {v.occorrenza.id for v in cercate}
                occ = [self._occorrenza(v, v.occorrenza.id not in larghe) for v in cercate]
                y = self._risolvi([*occ, *extra], r, quota)
                if len(y.slot) > len(x.slot):
                    x = y
            self.fermi = x.fuori
            if self.urgente is not None and (x.fuori or irrisolte):
                return None  # per far posto a un'urgenza non se ne perde nessuna
            nuove = {self.visite[o].id: m for o, m in x.fuori.items()}
            if not nuove:
                return self._scenario(x.slot, irrisolte)
            irrisolte |= nuove  # tengono occupato il loro tempo: le altre si ricontrollano sapendolo
            cercate = [v for v in cercate if v.id not in nuove]
            if not cercate:
                return None
            if self._valide(x.slot, irrisolte, esclusi):
                return self._scenario(x.slot, irrisolte)
        return None

    def _valide(self, servite: Sequence[slot.Slot], irrisolte: Collection[uuid.UUID], esclusi: Collection[uuid.UUID]) -> bool:  # fmt: skip
        cambi = [self._proposto(s) for s in servite]
        r = self.occupate({self.visite[s.occorrenza].id for s in servite}, irrisolte, esclusi)
        return not validatore.verifica(cambi, r, self.adesso)

    def _proposto(self, s: slot.Slot) -> CambioProposto:
        v = self.visite.get(s.occorrenza)
        if v is None:
            assert self.urgente is not None  # noqa: S101 (l'unica occorrenza che non e una visita)
            return CambioProposto.da_slot(self.urgente, s)
        return CambioProposto.da_slot(self._occorrenza(v, s.inizio == v.fermata.concordato), s)

    def _scenario(self, servite: Sequence[slot.Slot], irrisolte: Mapping[uuid.UUID, tuple[str, ...]]) -> Scenario | None:  # fmt: skip
        if not servite:
            return None
        cambi = [self._proposto(s) for s in servite]
        ordinati = sorted(cambi, key=lambda c: (c.inizio, c.occorrenza.id))
        return Scenario(
            tuple(ordinati),
            tuple(sorted(irrisolte.items(), key=lambda x: x[0].int)),
            sum(s.costo for s in servite),
            sum(
                c.inizio != self.visite[c.occorrenza.id].fermata.concordato
                for c in cambi
                if c.occorrenza.id in self.visite
            ),
            self._cambi_mezzo(cambi),
        )

    def non_cambia(self, s: Scenario) -> bool:
        """Il piano di prima con un altro nome: nessuna visita cambia persone, mezzo o orario, oppure resta com'era proprio
        quella segnalata. Una visita dopo invece puo restare: tolta la causa, torna in orario."""
        if self.urgente is not None:
            return False
        uguali = 0
        for c in s.cambi:
            v = self.visite[c.occorrenza.id]
            g = next(g.giro for g in self.colpiti if v in g.visite)
            if (c.inizio, c.veicolo, {o for _, o in c.assegnati}) == (
                v.fermata.concordato, g.veicolo, {o for _, o in v.assegnati},
            ):  # fmt: skip
                if v.fermata.previsto is not None and v.fermata.previsto.segnalata:
                    return True
                uguali += 1
        return uguali == len(s.cambi)

    def _cambi_mezzo(self, cambi: Sequence[CambioProposto]) -> int:
        """Quante persone usano piu di un mezzo in un giorno, contando i giri che restano."""
        mezzi: dict[tuple[uuid.UUID, object], set[uuid.UUID]] = {}
        fuso = ZoneInfo(self.risorse.sede.fuso)
        cambiate = {c.occorrenza.id for c in cambi}
        for g in self.risorse.giri:
            if any(f.occorrenza not in cambiate for f in g.fermate):
                for o in g.equipaggio:
                    mezzi.setdefault((o, g.partenza.astimezone(fuso).date()), set()).add(g.veicolo)
        for c in cambi:
            for _, o in c.assegnati:
                mezzi.setdefault((o, c.partenza.astimezone(fuso).date()), set()).add(c.veicolo)
        toccati = {o for c in cambi for _, o in c.assegnati}
        return sum(len(m) - 1 for (o, _), m in mezzi.items() if o in toccati)

    def algoritmo(self) -> str:
        return max(self.metodi, default=motore.VERSIONE)


def cerca(
    colpiti: Sequence[Giro],
    risorse: slot.Risorse,
    adesso: datetime,
    orologio: Callable[[], float],
    tetto_s: float = TETTO_SECONDI,
    urgente: slot.Occorrenza | None = None,
    massimo: int = SCENARI_MASSIMI,
) -> Esito:
    """Gli scenari per le visite dei giri `colpiti`. Con `urgente` si fa posto a un'occorrenza nuova: o entrano tutte o niente."""
    x = _Ricerca(colpiti, risorse, adesso, orologio, tetto_s, urgente)
    escluse = tuple(sorted(x.escluse.items(), key=lambda k: k[0].int))
    da_ricollocare = tuple(v.id for v in x.spostabili)
    if risorse.sede.coordinate is None or any(v.occorrenza.domicilio is None for v in x.spostabili):
        return Esito("DATA_UNAVAILABLE", (), escluse, da_ricollocare, {"dati_non_disponibili": 1})
    if not x.spostabili:
        return Esito("SEARCH_EXHAUSTED_SUBDOMAIN", (), escluse, ())
    trovati: dict[frozenset[tuple[object, ...]], Scenario] = {}

    def prova(esclusi: Collection[uuid.UUID], altri_orari: bool) -> Scenario | None:
        s = x.piano(esclusi, altri_orari, 0.4)
        if s is not None and x.non_cambia(s):
            return None
        if s is not None:
            trovati.setdefault(s.firma, s)
        return s

    primo = prova((), False)
    if primo is None or len(primo.cambi) < len(x.spostabili) + (urgente is not None):
        prova((), True)
    if not trovati and urgente is None:  # il motore preferisce chi c'era: si prova anche senza di loro
        di_prima = {o for g in colpiti for o in g.giro.equipaggio}
        if prova(di_prima, False) is None:
            prova(di_prima, True)
    esclusi: set[uuid.UUID] = set()
    while trovati and len(trovati) < massimo and orologio() < x.fine:
        # chi regge gli scenari trovati finora: senza di lui, come si farebbe?
        uso = Counter(
            o for s in trovati.values() for c in s.cambi for _, o in c.assegnati if o not in esclusi
        )
        if not uso:
            break
        esclusi.add(min(uso, key=lambda o: (-uso[o], o.int)))
        prima = len(trovati)
        prova(esclusi, True)
        if len(trovati) == prima:
            break
    ordinati = tuple(sorted(trovati.values(), key=lambda s: s.ordine))[:massimo]
    fermi = [m for _, m in ordinati[0].irrisolte] if ordinati else [*x.fermi.values(), *x.escluse.values()]
    codici = Counter(c for motivi in fermi for c in motivi)
    if ordinati:
        classe: motore.ClasseEsito = "TIME_LIMIT_FEASIBLE" if orologio() >= x.fine else "FEASIBLE"
    elif "DATA_UNAVAILABLE" in x.classi:
        classe = "DATA_UNAVAILABLE"
    elif orologio() >= x.fine or "TIME_LIMIT_NO_SOLUTION" in x.classi:
        classe = "TIME_LIMIT_NO_SOLUTION"
    else:
        classe = "SEARCH_EXHAUSTED_SUBDOMAIN"
    return Esito(classe, ordinati, escluse, da_ricollocare, codici, x.algoritmo())


# --- Sostituzione locale (W-STA-010) ------------------------------------------------------------------------------------


def sostituisci(
    colpiti: Sequence[Giro],
    risorse: slot.Risorse,
    adesso: datetime,
    assente: uuid.UUID,
    sostituto: uuid.UUID,
) -> Esito:
    """Il `sostituto` al posto di `assente` in tutte le visite non cominciate dei suoi giri, agli stessi orari e con lo stesso
    mezzo. Se non regge anche una sola visita non si propone niente: si dice quale regola la ferma."""
    cambiate = {
        v.id: v
        for g in colpiti
        for v in g.visite
        if not congelata(v, adesso) and assente in {o for _, o in v.assegnati}
    }
    escluse = tuple((i, ("ritardo_approvato",)) for i, v in cambiate.items() if v.fermata.ritardo_s)
    if escluse or not cambiate:
        return Esito("SEARCH_EXHAUSTED_SUBDOMAIN", (), escluse, tuple(cambiate))
    toccati = [g for g in colpiti if any(v.id in cambiate for v in g.visite)]
    r, _ = dopo(_senza(risorse, toccati), [g.giro for g in toccati], cambiate, (), adesso)
    per_id = {o.id: o for o in risorse.operatori}
    cambi: list[CambioProposto] = []
    costo = 0
    try:
        for g in colpiti:
            nel_giro = [v for v in g.visite if v.id in cambiate]
            if not nel_giro:
                continue
            squadra = [
                sostituto if o == assente else o for o in sorted(g.giro.equipaggio, key=lambda u: u.int)
            ]
            guida = g.giro.conducente
            if guida == assente:
                idonei = [
                    o
                    for o in (sostituto, *(o for o in squadra if o != sostituto))
                    if o in per_id and puo_guidare(per_id[o].profilo, per_id[o].autorizzato_guida)
                ]
                guida = idonei[0] if idonei else sostituto
            for gruppo in giri.scomponi([giri.Fermata(v.occorrenza.id, v.fermata.inizio, v.occorrenza.durata_s, v.occorrenza.domicilio) for v in nel_giro], r.sede):  # fmt: skip
                p = giri.calcola(gruppo, r.sede)
                costo += p.costo(len(squadra))
                for v in nel_giro:
                    mia = next((f for f in gruppo if f.occorrenza == v.occorrenza.id), None)
                    if mia is None:
                        continue
                    inizio = v.fermata.concordato
                    o = allo_stesso_orario(v.occorrenza, inizio)
                    assegnati = tuple((posto, sostituto if x == assente else x) for posto, x in v.assegnati)
                    cambi.append(
                        CambioProposto(
                            o, inizio, g.giro.veicolo, assegnati, guida, p.partenza, p.rientro,
                            compagne=tuple(f for f in gruppo if f is not mia),
                        )
                    )  # fmt: skip
    except viaggi.DatiNonDisponibili:
        return Esito(
            "DATA_UNAVAILABLE", (), tuple((i, ("dati_non_disponibili",)) for i in cambiate), tuple(cambiate)
        )
    visite = {v.occorrenza.id: v.id for v in cambiate.values()}
    motivi: dict[uuid.UUID, set[str]] = {}
    for x in validatore.verifica(cambi, r, adesso):
        motivi.setdefault(visite[x.occorrenza], set()).add(x.codice)
    if motivi:
        return Esito(
            "SEARCH_EXHAUSTED_SUBDOMAIN",
            (),
            tuple((i, codici_noti(m)) for i, m in motivi.items()),
            tuple(cambiate),
            Counter(c for m in motivi.values() for c in codici_noti(m)),
        )
    cambi.sort(key=lambda c: (c.inizio, c.occorrenza.id))
    return Esito("FEASIBLE", (Scenario(tuple(cambi), (), costo, 0, 0),), (), tuple(cambiate))
