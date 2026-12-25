"""Motore di ottimizzazione (W-OPT-001, W-OPT-003, W-OPT-004, W-OPT-015, W-ARC-018; REQ-OPT-001/003/004/015, REQ-ARC-018;
CA-OPT-001-01, CA-OPT-003-01, CA-OPT-004-01, CA-OPT-015-01, CA-ARC-018-01; HCM-06 §7, §12, §13; DEC-125...128; DoR M07 §6).

Un solo ingresso, `risolvi(Problema) -> Soluzione`, per una sola visita e per tante insieme. Regole PURE: niente
database, rete ne orologio di sistema (`adesso` e l'orologio sono INIETTATI). Il motore PROPONE: non scrive e non conferma.

Ordine di preferenza, mai compensabile (MAT-014): urgenti servite, visite servite, costo piu basso, continuita. A parita
completa l'orario piu presto. I vincoli duri non sono un costo: una soluzione che ne viola uno non esiste.

Il metodo lo sceglie il motore e chi lo usa non lo vede (REQ-OPT-004):
- una occorrenza: `enumerazione` di tutti gli orari (`slot.cerca`), con le alternative in ordine di costo;
- piu occorrenze: si dividono in gruppi che non possono darsi fastidio (giorni diversi). Per ogni gruppo una soluzione
  rapida, una visita per volta al costo minore (`costruzione`). Se tutte le uscite possibili si possono elencare
  (`uscite.forme`) decide il solver (`cp_sat`), che ne dimostra l'ottimo; altrimenti si migliora la soluzione rapida
  disfacendo e rifacendo pochi giri per volta (`ricerca_locale`), che si ferma quando non migliora piu.

Validatore INDIPENDENTE (MAT-027): ogni piano passa da `validatore.verifica`, lo stesso della conferma. Un piano con una
violazione non esce mai, chiunque l'abbia prodotto.

Esiti (MAT-026, MAT-027): `OPTIMAL` e `INFEASIBLE_PROVEN` solo con un elenco completo delle uscite, nessuna stima di
viaggio mancante e la dimostrazione finita. Un tempo scaduto senza soluzione e `TIME_LIMIT_NO_SOLUTION`, mai
un'impossibilita. «Dimostrato» vale sul dominio dichiarato: griglia di 15 minuti, visite confermate ferme, regole dei giri di
DEC-119, un solo mezzo al giorno per operatore, dati del momento.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import contextlib
import itertools
import random
import uuid
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from hcm_backend import ambito, giri, osservabilita, slot, solutore, validatore, viaggi
from hcm_backend.uscite import Elenco, Uscita, con_slot, con_uscite, forme, mezzi_del_giorno, slot_di

VERSIONE = "motore-1"
# PROVVISORI (TBD-26, DEC-127), misurati con `backend/tests/benchmark_motore.py`
TETTO_SECONDI = slot.TETTO_SECONDI  # costruzione, solver e controllo finale insieme
QUOTA_CONTROLLO = 0.1  # parte del tetto che il calcolo non puo usare: serve al validatore
VISITE_PER_SOLVER = 10  # in un gruppo; oltre, le uscite possibili sono troppe
FORME_MASSIME = 6_000
GIRI_A_VUOTO = 40  # tentativi di miglioramento falliti di seguito prima di fermarsi
DISTACCO = timedelta(hours=4)  # visite piu lontane di cosi non possono stare nella stessa uscita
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

    def __post_init__(self) -> None:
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


def _segnala(violazioni: Sequence[validatore.Violazione], metodo: Metodo) -> None:
    osservabilita.log().error(
        "motore.piano_non_valido", metodo=metodo, codici=sorted({v.codice for v in violazioni})
    )


def _una(p: Problema, orologio: Orologio, tetto_s: float) -> Soluzione:
    occ = {o.id: o for o in p.occorrenze}
    e = slot.cerca(p.occorrenze[0], p.risorse, p.adesso, orologio, tetto_s)
    piani = []
    for s in e.slot:
        if v := _violazioni([s], occ, p):
            _segnala(v, "enumerazione")
        else:
            piani.append(Piano((s,), metriche([s], occ)))
    classe: ClasseEsito = "ERROR" if e.slot and not piani else e.classe
    return Soluzione(classe, tuple(piani), (), e.scarti, e.esaminati, ("enumerazione",))


@dataclass(frozen=True)
class _Gruppo:
    """L'esito di un gruppo di occorrenze che non dipende dagli altri."""

    uscite: tuple[Uscita, ...]
    metodo: Metodo
    dimostrato: bool = False
    tempo_scaduto: bool = False
    periodo: tuple[datetime, datetime] | None = None  # quando possono stare fuori le uscite elencate


@dataclass(frozen=True)
class _Preparato:
    uscite: tuple[Uscita, ...]
    finita: bool
    elenco: Elenco | None  # None: troppe uscite possibili per elencarle tutte


def _periodo(elenco: Elenco) -> tuple[datetime, datetime] | None:
    if not elenco.forme:
        return None
    return min(f.percorso.partenza for f in elenco.forme), max(f.percorso.rientro for f in elenco.forme)


class _Insieme:
    """Piu occorrenze insieme. Il calcolo si ferma a `limite`, le diagnosi a `fine`; il validatore gira sempre."""

    def __init__(self, p: Problema, orologio: Orologio, tetto_s: float) -> None:
        self.p, self.orologio = p, orologio
        avvio = orologio()
        self.fine, self.limite = avvio + tetto_s, avvio + tetto_s * (1 - QUOTA_CONTROLLO)
        self.occ = {o.id: o for o in p.occorrenze}

    def scaduto(self) -> bool:
        return self.orologio() > self.limite

    def residuo(self) -> float:
        return self.limite - self.orologio()

    # -- gruppi ----------------------------------------------------------------------------------------

    def gruppi(self) -> list[list[slot.Occorrenza]]:
        """Occorrenze nello stesso giorno, o abbastanza vicine da poter stare nella stessa uscita."""
        elenco: list[list[slot.Occorrenza]] = []
        fine = None
        for o in sorted(self.p.occorrenze, key=lambda o: (o.inizio_finestra, o.id)):
            if elenco and fine is not None and (
                o.giorno in {x.giorno for x in elenco[-1]} or o.inizio_finestra < fine + DISTACCO
            ):  # fmt: skip
                elenco[-1].append(o)
                fine = max(fine, o.fine_finestra)
            else:
                elenco.append([o])
                fine = o.fine_finestra
        return elenco

    # -- costruzione -------------------------------------------------------------------------------------

    def _migliore(
        self, occ: slot.Occorrenza, r: slot.Risorse, uscite: tuple[Uscita, ...]
    ) -> tuple[Uscita, ...] | None:
        """La visita al costo minore con le uscite gia decise. Ogni mezzo si prova a parte, con i soli operatori che
        quel giorno non ne hanno usato un altro; di mezzi del tutto uguali se ne prova uno."""
        usati = mezzi_del_giorno(r, [occ.giorno])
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
            operatori = tuple(o for o in r.operatori if usati.get(o.id, {m.id}) == {m.id})
            solo = slot.Risorse(r.sede, operatori, (m,), tuple(g for g in r.giri if g.veicolo == m.id))
            for t in orari:
                trovati += slot.candidati(occ, solo, t, self.p.adesso)[0]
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
        self, ordine: Sequence[slot.Occorrenza], partenza: tuple[Uscita, ...] = ()
    ) -> tuple[tuple[Uscita, ...], bool]:
        """Una visita per volta, nell'ordine dato. Vero se il tempo e bastato per provarle tutte."""
        uscite = partenza
        for occ in ordine:
            if self.scaduto():
                return uscite, False
            r = con_uscite(self.p.risorse, uscite)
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
        self, gruppo: Sequence[slot.Occorrenza], uscite: tuple[Uscita, ...]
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
            nuova, finita = self.costruisci(libere, restano)
            if not finita:
                return migliore, False
            if self.chiave(nuova) > self.chiave(migliore):
                migliore, a_vuoto = nuova, 0
            else:
                a_vuoto += 1
        return migliore, True

    # -- un gruppo -----------------------------------------------------------------------------------------

    def _prepara(self, gruppo: list[slot.Occorrenza]) -> _Preparato:
        """La soluzione rapida e l'elenco delle uscite. Cerca tutte le tratte che serviranno, cosi le stime mancanti di
        tutti i gruppi si chiedono insieme."""
        ordine = sorted(gruppo, key=lambda o: (not o.urgente, o.fine_finestra, o.inizio_finestra, o.id))
        uscite, finita = self.costruisci(ordine)
        if not finita:
            return _Preparato(uscite, False, None)
        if len(gruppo) <= VISITE_PER_SOLVER:
            elenco = forme(gruppo, self.p.risorse, self.p.adesso, FORME_MASSIME, self.scaduto)
            if elenco.completo and solutore.dimensione(elenco.forme) <= solutore.LETTERALI_MASSIMI:
                return _Preparato(uscite, True, elenco)
        self._cerca_tratte(gruppo)
        return _Preparato(uscite, True, None)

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
        if x.elenco is None:
            migliore, finita = self.migliora(gruppo, x.uscite) if x.uscite else ((), True)
            return _Gruppo(migliore, "ricerca_locale", tempo_scaduto=not finita)
        if len(gruppo) == 1 and x.uscite:
            # caso banale: la costruzione ha gia confrontato tutte le uscite; resta da provare la sola continuita
            [o], [u] = gruppo, x.uscite
            if len(u.equipaggio & o.preferiti) == min(len(u.equipaggio), len(o.preferiti)):
                return _Gruppo(x.uscite, "enumerazione", not x.elenco.ignoti, False, _periodo(x.elenco))
        return self._solver(gruppo, x.uscite, x.elenco)

    def _solver(self, gruppo: list[slot.Occorrenza], uscite: tuple[Uscita, ...], elenco: Elenco) -> _Gruppo:
        r = self.p.risorse
        giorni = {
            g
            for f in elenco.forme
            for g in ambito.giorni_toccati(f.percorso.partenza, f.percorso.rientro, r.sede.fuso)
        }
        usati = {g: mezzi_del_giorno(r, [g]) for g in giorni}
        try:
            scelta = solutore.scegli(elenco.forme, gruppo, r, usati, self.residuo, uscite)
        except solutore.ErroreSolutore as exc:
            osservabilita.log().error("motore.solver_guasto", stato=str(exc))
            return _Gruppo(uscite, "costruzione")  # resta la soluzione rapida, senza alcuna dimostrazione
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
        preparati = [self._prepara(g) for g in gruppi]
        viaggi.esigi_completi()  # con tratte ancora da chiedere tutto si rifa: inutile ottimizzare ora
        esiti = [self._decidi(g, x) for g, x in zip(gruppi, preparati, strict=True)]
        cambi: list[slot.Slot] = []
        errore = False
        for n, e in enumerate(esiti):
            suoi = [s for u in e.uscite for s in slot_di(u, self.occ, base)]
            if v := _violazioni([*cambi, *suoi], self.occ, self.p):
                _segnala(v, e.metodo)
                errore = True
                esiti[n] = _Gruppo((), e.metodo)
            else:
                cambi += suoi
        cambi.sort(key=lambda s: (s.inizio, s.occorrenza))
        servite = {s.occorrenza for s in cambi}
        finale = con_uscite(base, [u for e in esiti for u in e.uscite])
        scoperte = tuple(
            self._perche(o, e, finale)
            for g, e in zip(gruppi, esiti, strict=True)
            for o in g
            if o.id not in servite
        )
        codici: dict[str, int] = {}
        for x in scoperte:
            for k, q in x.codici.items():
                codici[k] = codici.get(k, 0) + q
        metodi = tuple(dict.fromkeys(e.metodo for e in esiti))
        piani = (Piano(tuple(cambi), metriche(cambi, self.occ)),) if cambi else ()
        return Soluzione(
            self._classe(esiti, scoperte, bool(cambi), errore), piani, scoperte, codici, 0, metodi
        )

    def _perche(self, o: slot.Occorrenza, e: _Gruppo, finale: slot.Risorse) -> Scoperta:
        """Perche un'occorrenza e rimasta fuori. L'impossibilita e dimostrata se non ci sarebbe un orario nemmeno senza le
        altre; se invece un orario c'e, sono le altre visite (o il mezzo gia usato quel giorno) a toglierlo."""
        if e.tempo_scaduto:
            return Scoperta(o.id, "TIME_LIMIT_NO_SOLUTION")
        sola = slot.cerca(o, self.p.risorse, self.p.adesso, self.orologio, scadenza=self.fine)
        if sola.classe == "DATA_UNAVAILABLE" or sola.scarti.get("dati_non_disponibili"):
            return Scoperta(o.id, "DATA_UNAVAILABLE", sola.scarti)
        if sola.classe in ("TIME_LIMIT_FEASIBLE", "TIME_LIMIT_NO_SOLUTION"):
            return Scoperta(o.id, "SEARCH_EXHAUSTED_SUBDOMAIN")  # manca solo la spiegazione
        if not sola.slot:
            return Scoperta(o.id, "INFEASIBLE_PROVEN", sola.scarti)
        insieme = slot.cerca(o, finale, self.p.adesso, self.orologio, scadenza=self.fine)
        codici = {"veicolo_indisponibile": insieme.esaminati} if insieme.slot else insieme.scarti
        return Scoperta(o.id, "SEARCH_EXHAUSTED_SUBDOMAIN", codici)

    @staticmethod
    def _separati(esiti: Sequence[_Gruppo]) -> bool:
        """Nessuna uscita possibile di un gruppo tocca quelle di un altro: gli ottimi si sommano."""
        periodi = sorted(e.periodo for e in esiti if e.periodo is not None)
        return all(a[1] <= b[0] for a, b in itertools.pairwise(periodi))

    def _classe(
        self, esiti: Sequence[_Gruppo], scoperte: Sequence[Scoperta], con_piano: bool, errore: bool
    ) -> ClasseEsito:
        if errore and not con_piano:
            return "ERROR"
        if any(e.tempo_scaduto for e in esiti):
            return "TIME_LIMIT_FEASIBLE" if con_piano else "TIME_LIMIT_NO_SOLUTION"
        classi = {x.classe for x in scoperte}
        if con_piano:
            provato = not errore and all(e.dimostrato for e in esiti) and self._separati(esiti)
            return "OPTIMAL" if provato else "FEASIBLE"
        if "DATA_UNAVAILABLE" in classi:
            return "DATA_UNAVAILABLE"
        return "INFEASIBLE_PROVEN" if classi == {"INFEASIBLE_PROVEN"} else "SEARCH_EXHAUSTED_SUBDOMAIN"


__all__ = [
    "ClasseEsito", "Metriche", "Piano", "Problema", "Scoperta", "Soluzione", "metriche", "risolvi",
]  # fmt: skip
