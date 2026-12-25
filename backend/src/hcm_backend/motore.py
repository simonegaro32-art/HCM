"""Motore di ottimizzazione (W-OPT-001, W-OPT-003, W-OPT-004, W-OPT-015, W-ARC-018; REQ-OPT-001/003/004/015, REQ-ARC-018;
CA-OPT-001-01, CA-OPT-003-01, CA-OPT-004-01, CA-OPT-015-01, CA-ARC-018-01; HCM-06 §7, §12, §13; DEC-125...128; DoR M07 §6).

Un solo ingresso, `risolvi(Problema) -> Soluzione`, per una sola visita e per tante insieme. Regole PURE: niente
database, rete ne orologio di sistema (`adesso` e l'orologio sono INIETTATI). Il motore PROPONE: non scrive e non conferma.

Ordine di preferenza, mai compensabile (MAT-014): urgenti servite, visite servite, costo piu basso, continuita. A parita
completa l'orario piu presto. I vincoli duri non sono un costo: una soluzione che ne viola uno non esiste.

Il metodo lo sceglie il motore e chi lo usa non lo vede (REQ-OPT-004):
- una occorrenza: `enumerazione` di tutti gli orari (`slot.cerca`), con le alternative in ordine di costo; se e un'urgenza,
  per livelli dal territorio alla sede (`urgenze.cerca`);
- piu occorrenze: si dividono in gruppi che non dovrebbero darsi fastidio (giorni e turni diversi). Per ogni gruppo una soluzione
  rapida, una visita per volta al costo minore (`costruzione`). Se tutte le uscite possibili si possono elencare
  (`uscite.forme`) decide il solver (`cp_sat`), che ne dimostra l'ottimo; altrimenti si migliora la soluzione rapida
  disfacendo e rifacendo pochi giri per volta (`ricerca_locale`), che si ferma quando non migliora piu.

Validatore INDIPENDENTE (MAT-027): ogni piano passa da `validatore.verifica`, lo stesso della conferma. Un piano con una
violazione non esce mai, chiunque l'abbia prodotto.

Esiti (MAT-026, MAT-027): `OPTIMAL` e `INFEASIBLE_PROVEN` solo con un elenco completo delle uscite, nessuna stima di
viaggio mancante e la dimostrazione finita. Un tempo scaduto senza soluzione e `TIME_LIMIT_NO_SOLUTION`, mai
un'impossibilita. «Dimostrato» vale sul dominio dichiarato: griglia di 15 minuti, visite confermate ferme, regole dei giri di
DEC-119, un solo mezzo per giorno e per turno di ogni operatore, dati del momento.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import contextlib
import itertools
import random
import uuid
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Literal

from hcm_backend import giri, osservabilita, slot, solutore, urgenze, validatore, viaggi
from hcm_backend.uscite import (
    Elenco,
    Uscita,
    con_slot,
    con_uscite,
    forme,
    mezzi_usati,
    resta_sul_mezzo,
    slot_di,
    turni_di,
)

VERSIONE = "motore-1"
# PROVVISORI (TBD-26, DEC-127), misurati con `backend/tests/benchmark_motore.py`
TETTO_SECONDI = slot.TETTO_SECONDI  # costruzione, solver e controllo finale insieme
QUOTA_CONTROLLO = 0.1  # parte del tetto che il calcolo non puo usare: serve al validatore
VISITE_PER_SOLVER = 10  # in un gruppo; oltre, le uscite possibili sono troppe
FORME_MASSIME = 6_000
QUOTA_ELENCHI = 0.5  # oltre questa parte del tetto non si comincia a elencare le uscite di un altro gruppo
SECONDI_A_LETTERALE = 4e-5  # per scrivere il modello del solver e chiederne una prima risposta
GIRI_A_VUOTO = 40  # tentativi di miglioramento falliti di seguito prima di fermarsi
VIAGGIO = timedelta(
    hours=2
)  # quanto un'uscita puo sporgere dalla finestra, per capire quali giorni e turni tocca
DISTACCO = timedelta(hours=4)  # visite piu lontane di cosi non possono stare nella stessa uscita
VICINANZA = timedelta(days=2)
SEME = 7

Metodo = Literal["enumerazione", "costruzione", "ricerca_locale", "cp_sat"]
ClasseEsito = Literal[
    "OPTIMAL",
    "FEASIBLE",
    "INFEASIBLE_PROVEN",
    "TIME_LIMIT_FEASIBLE",
    "TIME_LIMIT_NO_SOLUTION",
    "SEARCH_EXHAUSTED_SUBDOMAIN",
    "DATA_UNAVAILABLE",
    "ERROR",
]
Orologio = Callable[[], float]


@dataclass(frozen=True)
class Problema:
    """Cio che serve a decidere, letto in un solo momento. `insieme` falso: una sola occorrenza, con le alternative."""

    occorrenze: tuple[slot.Occorrenza, ...]
    risorse: slot.Risorse
    adesso: datetime
    insieme: bool = False
    # con `insieme` falso: ricerca per livelli dal territorio alla sede, con i ritardi ammessi (`urgenze.py`)
    urgenza: bool = False

    def __post_init__(self) -> None:
        if self.urgenza and self.insieme:
            raise ValueError("un'urgenza si cerca da sola")
        if len({o.id for o in self.occorrenze}) != len(self.occorrenze):
            raise ValueError("occorrenze duplicate")
        if not self.insieme and len(self.occorrenze) != 1:
            raise ValueError("una sola occorrenza, oppure `insieme`")


@dataclass(frozen=True)
class Metriche:
    urgenti: int
    servite: int
    costo: int
    continuita: int

    @property
    def chiave(self) -> tuple[int, int, int, int]:
        """Piu grande = migliore, nell'ordine di MAT-014."""
        return (self.urgenti, self.servite, -self.costo, self.continuita)


@dataclass(frozen=True)
class Piano:
    """Una proposta: le visite scelte insieme."""

    cambi: tuple[slot.Slot, ...]
    metriche: Metriche


@dataclass(frozen=True)
class Scoperta:
    """Un'occorrenza rimasta fuori, con i motivi per orario."""

    occorrenza: uuid.UUID
    classe: ClasseEsito
    codici: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Soluzione:
    """`piani` in ordine di preferenza: le alternative di una sola visita, oppure un piano unico."""

    classe: ClasseEsito
    piani: tuple[Piano, ...] = ()
    scoperte: tuple[Scoperta, ...] = ()
    codici: Mapping[str, int] = field(default_factory=dict)
    esaminati: int = 0
    metodi: tuple[Metodo, ...] = ()
    livelli: tuple[urgenze.LivelloCercato, ...] = ()  # solo per un'urgenza

    @property
    def algoritmo(self) -> str:
        """Per il registro delle ricerche: versione e metodo piu impegnativo usato. Non esce dall'API."""
        ordine: tuple[Metodo, ...] = ("cp_sat", "ricerca_locale", "costruzione", "enumerazione")
        return f"{VERSIONE}/{next((m for m in ordine if m in self.metodi), 'enumerazione')}"


def metriche(cambi: Sequence[slot.Slot], occorrenze: Mapping[uuid.UUID, slot.Occorrenza]) -> Metriche:
    return Metriche(
        sum(occorrenze[s.occorrenza].urgente for s in cambi),
        len(cambi),
        sum(s.costo for s in cambi),
        sum(s.continuita for s in cambi),
    )


def risolvi(p: Problema, orologio: Orologio, tetto_s: float = TETTO_SECONDI) -> Soluzione:
    """L'unico ingresso del motore. `tetto_s` vale per tutto il lavoro, controllo finale compreso."""
    if not p.insieme:
        return _una(p, orologio, tetto_s)
    return _Insieme(p, orologio, tetto_s).risolvi()


def _violazioni(
    cambi: Sequence[slot.Slot], occorrenze: Mapping[uuid.UUID, slot.Occorrenza], p: Problema
) -> list[validatore.Violazione]:
    proposti = [validatore.CambioProposto.da_slot(occorrenze[s.occorrenza], s) for s in cambi]
    return validatore.verifica(proposti, p.risorse, p.adesso)


def _segnala(codici: set[str], metodo: Metodo) -> None:
    osservabilita.log().error("motore.piano_non_valido", metodo=metodo, codici=sorted(codici))


def _una(p: Problema, orologio: Orologio, tetto_s: float) -> Soluzione:
    occ = {o.id: o for o in p.occorrenze}
    cerca = urgenze.cerca if p.urgenza else slot.cerca
    e = cerca(p.occorrenze[0], p.risorse, p.adesso, orologio, tetto_s * (1 - QUOTA_CONTROLLO))
    livelli = e.livelli if isinstance(e, urgenze.EsitoUrgente) else ()
    piani = []
    for s in e.slot:
        if v := _violazioni([s], occ, p):
            _segnala({x.codice for x in v}, "enumerazione")
        else:
            piani.append(Piano((s,), metriche([s], occ)))
    classe: ClasseEsito = "ERROR" if e.slot and not piani else e.classe
    return Soluzione(classe, tuple(piani), (), e.scarti, e.esaminati, ("enumerazione",), livelli)


@dataclass(frozen=True)
class _Gruppo:
    """L'esito di un gruppo di occorrenze che non dipende dagli altri."""

    uscite: tuple[Uscita, ...]
    metodo: Metodo
    dimostrato: bool = False
    tempo_scaduto: bool = False
    guasto: bool = False
    periodo: tuple[datetime, datetime] | None = None  # quando possono stare fuori le uscite elencate


@dataclass(frozen=True)
class _Preparato:
    uscite: tuple[Uscita, ...]  # la soluzione rapida
    finita: bool
    risorse: slot.Risorse  # solo quelle intorno alle date del gruppo
    elenco: Elenco | None  # None: troppe uscite possibili per elencarle tutte


def _ritaglia(r: slot.Risorse, gruppo: Sequence[slot.Occorrenza]) -> slot.Risorse:
    """Le risorse intorno alle date del gruppo: una serie lunga non rilegge ogni volta i turni di un anno. Due giorni
    prima e dopo bastano per qualunque uscita (una prestazione dura al massimo 24 ore)."""
    da = min(o.inizio_finestra for o in gruppo) - VICINANZA
    a = max(o.fine_finestra + timedelta(seconds=o.durata_s) for o in gruppo) + VICINANZA

    def vicine(xs: Iterable[tuple[datetime, datetime]]) -> tuple[tuple[datetime, datetime], ...]:
        return tuple(x for x in xs if x[0] < a and da < x[1])

    operatori = tuple(
        replace(
            o,
            segmenti=tuple(s for s in o.segmenti if s.inizio < a and da < s.fine),
            occupazioni=vicine(o.occupazioni),
        )
        for o in r.operatori
    )
    mezzi = tuple(replace(m, dati=replace(m.dati, occupazioni=vicine(m.dati.occupazioni))) for m in r.mezzi)
    return replace(
        r,
        operatori=operatori,
        mezzi=mezzi,
        giri=tuple(g for g in r.giri if g.partenza < a and da < g.rientro),
    )


def _periodo(elenco: Elenco) -> tuple[datetime, datetime] | None:
    if not elenco.forme:
        return None
    return min(f.percorso.partenza for f in elenco.forme), max(f.percorso.rientro for f in elenco.forme)


class _Insieme:
    """Piu occorrenze insieme. Il calcolo si ferma a `limite`, le diagnosi a `fine`; il validatore gira sempre."""

    def __init__(self, p: Problema, orologio: Orologio, tetto_s: float) -> None:
        self.p, self.orologio = p, orologio
        avvio = orologio()
        self.elenchi = avvio + tetto_s * QUOTA_ELENCHI
        self.fine, self.limite = avvio + tetto_s, avvio + tetto_s * (1 - QUOTA_CONTROLLO)
        self.parte = self.limite  # quando si ferma il gruppo in corso: mai dopo `limite`
        self.occ = {o.id: o for o in p.occorrenze}

    def scaduto(self) -> bool:
        return self.orologio() > self.parte

    def residuo(self) -> float:
        return self.parte - self.orologio()

    # -- gruppi ----------------------------------------------------------------------------------------

    def gruppi(self) -> list[list[slot.Occorrenza]]:
        """Occorrenze nello stesso giorno, abbastanza vicine da poter stare nella stessa uscita, o raggiungibili nello
        stesso turno di qualcuno (che deve restare su un mezzo solo)."""
        fuso = self.p.risorse.sede.fuso

        def turni(o: slot.Occorrenza) -> frozenset[tuple[uuid.UUID, object]]:
            da = o.inizio_finestra - VIAGGIO
            a = o.fine_finestra + timedelta(seconds=o.durata_s) + VIAGGIO
            return frozenset((x.id, k) for x in self.p.risorse.operatori for k in turni_di(x, da, a, fuso))

        elenco: list[list[slot.Occorrenza]] = []
        fine, toccati = None, frozenset[tuple[uuid.UUID, object]]()
        for o in sorted(self.p.occorrenze, key=lambda o: (o.inizio_finestra, o.id)):
            suoi, sua_fine = turni(o), o.fine_finestra + timedelta(seconds=o.durata_s)
            if fine is not None and (
                o.giorno in {x.giorno for x in elenco[-1]} or o.inizio_finestra < fine + DISTACCO or suoi & toccati
            ):  # fmt: skip
                elenco[-1].append(o)
                fine, toccati = max(fine, sua_fine), toccati | suoi
            else:
                elenco.append([o])
                fine, toccati = sua_fine, suoi
        return elenco

    # -- costruzione -------------------------------------------------------------------------------------

    def _migliore(
        self, occ: slot.Occorrenza, r: slot.Risorse, uscite: tuple[Uscita, ...]
    ) -> tuple[Uscita, ...] | None:
        """La visita al costo minore con le uscite gia decise. Ogni mezzo si prova a parte, con i soli operatori che
        quel giorno e in quel turno non ne hanno usato un altro; di mezzi del tutto uguali se ne prova uno."""
        usati, fuso = mezzi_usati(r), r.sede.fuso
        orari = [
            t
            for t in slot.orari_griglia(
                occ.inizio_finestra, occ.fine_finestra, occ.durata_s, occ.modalita, r.sede.fuso
            )
            if t >= self.p.adesso
        ]
        impegnati = set().union(*usati.values()) if usati else set()
        visti: set[object] = set()
        trovati: list[slot.Slot] = []
        for m in sorted(r.mezzi, key=lambda m: (m.dati.codice.lower(), m.id)):
            if m.id not in impegnati:
                uguale = (m.dati.sede, m.dati.stato, m.dati.blocchi, m.dati.occupazioni)
                if uguale in visti:
                    continue
                visti.add(uguale)
            suoi_giri = tuple(g for g in r.giri if g.veicolo == m.id)
            for t in orari:
                fine = t + timedelta(seconds=occ.durata_s)
                operatori = tuple(o for o in r.operatori if resta_sul_mezzo(o, m.id, t, fine, usati, fuso))
                solo = slot.Risorse(r.sede, operatori, (m,), suoi_giri)
                trovati += [
                    s
                    for s in slot.candidati(occ, solo, t, self.p.adesso)[0]
                    if all(
                        resta_sul_mezzo(o, m.id, s.partenza, s.rientro, usati, fuso)
                        for o in operatori
                        if o.id in s.operatori
                    )
                ]
        trovati.sort(
            key=lambda s: (s.costo, -s.continuita, s.inizio, len(s.blocchi), s.veicolo, sorted(o.int for o in s.operatori))
        )  # fmt: skip
        for s in trovati:
            nuova = giri.Fermata(occ.id, s.inizio, occ.durata_s, occ.domicilio)
            esito = con_slot(uscite, s, nuova, r)
            if esito is not None:
                return esito
        return None

    def costruisci(
        self, ordine: Sequence[slot.Occorrenza], risorse: slot.Risorse, partenza: tuple[Uscita, ...] = ()
    ) -> tuple[tuple[Uscita, ...], bool]:
        """Una visita per volta, nell'ordine dato. Vero se il tempo e bastato per provarle tutte."""
        uscite = partenza
        for occ in ordine:
            if self.scaduto():
                return uscite, False
            r = con_uscite(risorse, uscite)
            nuove = self._migliore(occ, r, uscite)
            if nuove is not None:
                uscite = nuove
        return uscite, True

    def chiave(self, uscite: Sequence[Uscita]) -> tuple[int, int, int, int, int]:
        """Il confronto fra due soluzioni dello stesso gruppo; l'ultimo valore sceglie solo fra soluzioni pari."""
        nuove = [(f, u) for u in uscite for f in u.nuove]
        m = Metriche(
            sum(self.occ[f.occorrenza].urgente for f, _ in nuove),
            len(nuove),
            sum(u.costo for u in uscite),
            sum(len(u.equipaggio & self.occ[f.occorrenza].preferiti) for f, u in nuove),
        )
        return (*m.chiave, -int(sum(f.inizio.timestamp() // 60 for f, _ in nuove)))

    def migliora(
        self, gruppo: Sequence[slot.Occorrenza], risorse: slot.Risorse, uscite: tuple[Uscita, ...]
    ) -> tuple[tuple[Uscita, ...], bool]:
        """Ricerca locale: si disfano una o due uscite e si rifanno con le visite rimaste fuori, in un altro ordine.
        Si tiene solo cio che migliora. Falso se il tempo finisce prima."""
        rnd = random.Random(SEME)  # noqa: S311 (seme fisso, nessuna crittografia)
        migliore, a_vuoto = uscite, 0
        while a_vuoto < GIRI_A_VUOTO:
            if self.scaduto():
                return migliore, False
            quante = min(len(migliore), rnd.choice((1, 2, 2)))
            tolte = rnd.sample(range(len(migliore)), quante)
            restano = tuple(u for n, u in enumerate(migliore) if n not in tolte)
            servite = {f.occorrenza for u in restano for f in u.nuove}
            libere = [o for o in gruppo if o.id not in servite]
            rnd.shuffle(libere)
            libere.sort(key=lambda o: not o.urgente)
            nuova, finita = self.costruisci(libere, risorse, restano)
            if not finita:
                return migliore, False
            if self.chiave(nuova) > self.chiave(migliore):
                migliore, a_vuoto = nuova, 0
            else:
                a_vuoto += 1
        return migliore, True

    # -- un gruppo -----------------------------------------------------------------------------------------

    def _rapida(self, gruppo: list[slot.Occorrenza]) -> _Preparato:
        ordine = sorted(gruppo, key=lambda o: (not o.urgente, o.fine_finestra, o.inizio_finestra, o.id))
        r = _ritaglia(self.p.risorse, gruppo)
        uscite, finita = self.costruisci(ordine, r)
        return _Preparato(uscite, finita, r, None)

    def _elenca(self, gruppo: list[slot.Occorrenza], x: _Preparato) -> _Preparato:
        """L'elenco delle uscite possibili, se non sono troppe. Cerca tutte le tratte che serviranno, cosi le stime mancanti
        di tutti i gruppi si chiedono insieme."""
        if x.finita and len(gruppo) <= VISITE_PER_SOLVER and not self.scaduto():
            elenco = forme(gruppo, x.risorse, self.p.adesso, FORME_MASSIME, self.scaduto)
            if elenco.completo and solutore.dimensione(elenco.forme) <= solutore.LETTERALI_MASSIMI:
                return replace(x, elenco=elenco)
        self._cerca_tratte(gruppo)
        return x

    def _cerca_tratte(self, gruppo: Sequence[slot.Occorrenza]) -> None:
        tempi, fuso = self.p.risorse.sede.tempi, self.p.risorse.sede.fuso
        for a in gruppo:
            ore = {
                viaggi.ora_di_partenza(t + timedelta(seconds=a.durata_s), fuso)
                for t in slot.orari_griglia(a.inizio_finestra, a.fine_finestra, a.durata_s, a.modalita, fuso)
            }
            for b in gruppo:
                if a.id != b.id and a.inizio_finestra < b.fine_finestra:
                    for ora in ore:
                        with contextlib.suppress(viaggi.DatiNonDisponibili):
                            tempi.partendo(a.domicilio, b.domicilio, ora, (a.id, b.id))

    def _decidi(self, gruppo: list[slot.Occorrenza], x: _Preparato) -> _Gruppo:
        if not x.finita:
            return _Gruppo(x.uscite, "costruzione", tempo_scaduto=True)
        if len(gruppo) > 1 and x.elenco is not None:
            serve = solutore.dimensione(x.elenco.forme) * SECONDI_A_LETTERALE
            if serve > self.residuo():  # il solver non farebbe in tempo nemmeno a cominciare
                x = replace(x, elenco=None)
        if x.elenco is None:
            migliore, finita = self.migliora(gruppo, x.risorse, x.uscite) if x.uscite else ((), True)
            return _Gruppo(migliore, "ricerca_locale", tempo_scaduto=not finita)
        if len(gruppo) == 1 and x.uscite:
            # caso banale: la costruzione ha gia confrontato tutte le uscite; resta da provare la sola continuita
            [o], [u] = gruppo, x.uscite
            if len(u.equipaggio & o.preferiti) == min(len(u.equipaggio), len(o.preferiti)):
                return _Gruppo(x.uscite, "enumerazione", not x.elenco.ignoti, periodo=_periodo(x.elenco))
        return self._solver(gruppo, x.risorse, x.uscite, x.elenco)

    def _solver(
        self, gruppo: list[slot.Occorrenza], r: slot.Risorse, uscite: tuple[Uscita, ...], elenco: Elenco
    ) -> _Gruppo:
        try:
            scelta = solutore.scegli(elenco.forme, gruppo, r, mezzi_usati(r), self.residuo, uscite)
        except solutore.ErroreSolutore as exc:
            osservabilita.log().error("motore.solver_guasto", stato=str(exc))
            return _Gruppo(
                uscite, "costruzione", guasto=True
            )  # resta la soluzione rapida, senza dimostrazione
        if scelta is None:
            return _Gruppo(uscite, "cp_sat", tempo_scaduto=True)
        meglio = self.chiave(scelta.uscite) >= self.chiave(uscite)
        return _Gruppo(
            scelta.uscite if meglio else uscite,
            "cp_sat",
            dimostrato=scelta.ottima and meglio and not elenco.ignoti,
            tempo_scaduto=not scelta.ottima,
            periodo=_periodo(elenco),
        )

    # -- tutto ------------------------------------------------------------------------------------------------

    def risolvi(self) -> Soluzione:
        gruppi = self.gruppi()
        base = self.p.risorse
        # prima una soluzione per tutti, poi il tempo che resta si divide fra i gruppi per migliorarla
        preparati = [self._rapida(g) for g in gruppi]
        self.parte = min(self.limite, self.elenchi)
        preparati = [self._elenca(g, x) for g, x in zip(gruppi, preparati, strict=True)]
        viaggi.esigi_completi()  # con tratte ancora da chiedere tutto si rifa: inutile ottimizzare ora
        esiti: list[_Gruppo] = []
        for n, (g, x) in enumerate(zip(gruppi, preparati, strict=True)):
            ora = self.orologio()
            self.parte = ora + max(0.0, self.limite - ora) / (len(gruppi) - n)
            esiti.append(self._decidi(g, x))
        self.parte = self.limite
        uscite = tuple(u for e in esiti for u in e.uscite)
        if v := self._problemi(uscite, base):
            # non dovrebbe succedere: si ricostruisce tutto un gruppo per volta sulle risorse che restano
            _segnala(v, esiti[-1].metodo)
            uscite, esiti = self._ripiega(gruppi, esiti)
        cambi = self._slot(uscite)
        cambi.sort(key=lambda s: (s.inizio, s.occorrenza))
        servite = {s.occorrenza for s in cambi}
        finale = con_uscite(base, uscite)
        scoperte = tuple(
            self._perche(o, e, finale)
            for g, e in zip(gruppi, esiti, strict=True)
            for o in g
            if o.id not in servite
        )
        codici: dict[str, int] = {}
        for fuori in scoperte:
            for k, q in fuori.codici.items():
                codici[k] = codici.get(k, 0) + q
        metodi = tuple(dict.fromkeys(e.metodo for e in esiti))
        piani = (Piano(tuple(cambi), metriche(cambi, self.occ)),) if cambi else ()
        return Soluzione(self._classe(esiti, scoperte, bool(cambi)), piani, scoperte, codici, 0, metodi)

    def _slot(self, uscite: Sequence[Uscita]) -> list[slot.Slot]:
        return [s for u in uscite for s in slot_di(u, self.occ, self.p.risorse)]

    def _problemi(self, uscite: Sequence[Uscita], r: slot.Risorse) -> set[str]:
        """I motivi per cui la conferma rifiuterebbe queste uscite: il validatore, piu il cambio di mezzo nel turno, che la
        conferma controlla a parte."""
        trovati = {v.codice for v in _violazioni(self._slot(uscite), self.occ, replace(self.p, risorse=r))}
        per_id, usati = {o.id: o for o in r.operatori}, mezzi_usati(r)
        for u in uscite:
            da, a = u.percorso.partenza, u.percorso.rientro
            for o in u.equipaggio:
                if not resta_sul_mezzo(per_id[o], u.veicolo, da, a, usati, r.sede.fuso):
                    trovati.add("cambio_mezzo")
                for k in turni_di(per_id[o], da, a, r.sede.fuso):
                    usati.setdefault((o, k), set()).add(u.veicolo)
        return trovati

    def _ripiega(
        self, gruppi: Sequence[Sequence[slot.Occorrenza]], esiti: Sequence[_Gruppo]
    ) -> tuple[tuple[Uscita, ...], list[_Gruppo]]:
        """I gruppi si danno fastidio o uno non e valido: quelli buoni restano, gli altri si rifanno con la soluzione
        rapida sulle risorse rimaste. Niente dimostrazioni."""
        tenute: tuple[Uscita, ...] = ()
        nuovi: list[_Gruppo] = []
        for g, e in zip(gruppi, esiti, strict=True):
            r = _ritaglia(self.p.risorse, g)
            da, a = (
                min(o.inizio_finestra for o in g) - VICINANZA,
                max(o.fine_finestra for o in g) + 2 * VICINANZA,
            )
            vicine = tuple(u for u in tenute if u.percorso.partenza < a and da < u.percorso.rientro)
            prova, finita = (*vicine, *e.uscite), True
            problemi = self._problemi(prova, r)
            if problemi and self.scaduto():
                finita = False
            elif problemi:
                prova, finita = self.costruisci(sorted(g, key=lambda o: not o.urgente), r, vicine)
                problemi = self._problemi(prova, r)
            if not problemi:
                tenute = (*(u for u in tenute if u not in vicine), *prova)
            guasto = e.guasto or (finita and bool(problemi))
            nuovi.append(
                _Gruppo((), "costruzione", tempo_scaduto=e.tempo_scaduto or not finita, guasto=guasto)
            )
        return tenute, nuovi

    def _perche(self, o: slot.Occorrenza, e: _Gruppo, finale: slot.Risorse) -> Scoperta:
        """Perche un'occorrenza e rimasta fuori. L'impossibilita e dimostrata se non ci sarebbe un orario nemmeno senza le
        altre; se invece un orario c'e, sono le altre visite (o il mezzo gia usato quel giorno) a toglierlo."""
        if e.tempo_scaduto:
            return Scoperta(o.id, "TIME_LIMIT_NO_SOLUTION")
        sola = slot.cerca(o, self.p.risorse, self.p.adesso, self.orologio, scadenza=self.fine)
        if sola.classe == "DATA_UNAVAILABLE" or sola.scarti.get("dati_non_disponibili"):
            return Scoperta(o.id, "DATA_UNAVAILABLE", sola.scarti)
        if sola.classe in ("TIME_LIMIT_FEASIBLE", "TIME_LIMIT_NO_SOLUTION"):
            return Scoperta(o.id, "TIME_LIMIT_NO_SOLUTION")  # non si sa se da sola avrebbe un orario
        if not sola.slot:
            return Scoperta(o.id, "INFEASIBLE_PROVEN", sola.scarti)
        insieme = slot.cerca(o, finale, self.p.adesso, self.orologio, scadenza=self.fine)
        if insieme.slot:  # un orario resterebbe, ma solo con un secondo mezzo nello stesso turno
            return Scoperta(o.id, "SEARCH_EXHAUSTED_SUBDOMAIN", {"cambio_mezzo": insieme.esaminati})
        if insieme.classe == "TIME_LIMIT_NO_SOLUTION":
            return Scoperta(o.id, "TIME_LIMIT_NO_SOLUTION")
        return Scoperta(o.id, "SEARCH_EXHAUSTED_SUBDOMAIN", insieme.scarti)

    @staticmethod
    def _separati(esiti: Sequence[_Gruppo]) -> bool:
        """Nessuna uscita possibile di un gruppo tocca quelle di un altro: gli ottimi si sommano."""
        periodi = sorted(e.periodo for e in esiti if e.periodo is not None)
        return all(a[1] <= b[0] for a, b in itertools.pairwise(periodi))

    def _classe(self, esiti: Sequence[_Gruppo], scoperte: Sequence[Scoperta], con_piano: bool) -> ClasseEsito:
        if any(e.guasto for e in esiti) and not con_piano:
            return "ERROR"
        if any(e.tempo_scaduto for e in esiti):
            return "TIME_LIMIT_FEASIBLE" if con_piano else "TIME_LIMIT_NO_SOLUTION"
        classi = {x.classe for x in scoperte}
        if con_piano:
            provato = all(e.dimostrato for e in esiti) and self._separati(esiti)
            return "OPTIMAL" if provato else "FEASIBLE"
        if "DATA_UNAVAILABLE" in classi:
            return "DATA_UNAVAILABLE"
        if "TIME_LIMIT_NO_SOLUTION" in classi:
            return "TIME_LIMIT_NO_SOLUTION"
        return "INFEASIBLE_PROVEN" if classi == {"INFEASIBLE_PROVEN"} else "SEARCH_EXHAUSTED_SUBDOMAIN"


__all__ = [
    "ClasseEsito", "Metriche", "Piano", "Problema", "Scoperta", "Soluzione", "metriche", "risolvi",
]  # fmt: skip
