"""Ricerca per un'urgenza, dal territorio alla sede (W-URG-001, W-OPT-005 parte urgente, W-TER-001, W-TER-002; REQ-URG-001,
REQ-OPT-005, REQ-TER-001/002; MAT-018, MAT-019; BR-URG-003; SC-03-05/06/07; DEC-129…131; DoR M07 §7).

Regole PURE, senza database, orologio ne rete: `adesso` e `orologio` sono iniettati, come in `slot.py`, da cui vengono
griglia, squadre, turni e mezzi. Una sola occorrenza alla volta.

Livelli (HCM-06 §9), sempre in quest'ordine: un livello successivo non passa mai davanti a quello prima.
1. `territorio`: la squadra che e gia fuori, o che ha gia un giro confermato, con lo stesso mezzo. La visita si aggiunge al
   giro; le visite dopo di lei possono ritardare entro la soglia (`ritardi.py`), quelle prima mai. Un giro gia partito vale
   solo finche la squadra e ancora alla visita precedente. Per ogni orario si provano tutte le posizioni utili: anche
   davanti a una visita gia prevista per quell'ora. Prima le soluzioni che non ritardano nessuno, poi per costo e ritardo.
2. `sede`: un'uscita sua, con chi e libero in sede (`slot.uscita_sua`).
3. `riorganizzazione` di piu giri: non ancora disponibile (ondata 6 di M07), e lo si dice. Mai cercata in silenzio.
4. Senza soluzione la richiesta resta da pianificare con i motivi.

Nessuna visita gia confermata si sposta da sola: la proposta elenca gli `impatti`, che si approvano uno per uno dopo aver
sentito ogni paziente (`conferma.py`). Ogni livello dichiara com'e finito: `esaurito` vuol dire che tutti gli orari sono
stati guardati, `parziale` che il tempo e finito prima.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import dataclasses
import uuid
from collections import Counter
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import pairwise
from typing import Literal

from hcm_backend import giri, ritardi, slot, uscite, viaggi

EsitoLivello = Literal["trovati", "esaurito", "parziale", "dati_mancanti"]
QUOTA_TERRITORIO = 0.6  # del tempo della ricerca: il resto e della sede (PROVVISORIO)
CONSERVATI_TERRITORIO = 40  # dei `slot.CONSERVATI`: la sede ha sempre posto
_ISTANTE = timedelta(microseconds=1)


@dataclass(frozen=True)
class LivelloCercato:
    livello: slot.Livello
    esito: EsitoLivello
    completo: bool = True  # tutti gli orari guardati: falso se il tempo e finito prima
    codici: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class EsitoUrgente:
    classe: slot.ClasseRisultato
    slot: tuple[slot.Slot, ...] = ()
    livelli: tuple[LivelloCercato, ...] = ()
    esaminati: int = 0

    @property
    def scarti(self) -> dict[str, int]:
        return dict(sum((Counter(x.codici) for x in self.livelli), Counter()))


def _posizioni(
    q: slot.SquadraFuori, t: datetime, soglia: timedelta
) -> Iterator[tuple[tuple[giri.GiroAttivo, ...], list[giri.Fermata], list[giri.Fermata]]]:
    """I giri da estendere e le visite prima e dopo l'urgenza delle `t`: al suo posto nell'orario, oppure davanti a una
    visita prevista poco prima, che allora si ritarda."""
    fermate = sorted(f.inizio for g in q.giri for f in g.fermate)
    for istante in [t, *(i - _ISTANTE for i in fermate if t - soglia < i <= t)]:
        for basi in giri.basi_possibili(q.giri, istante):
            tutte = giri.ordina(f for g in basi for f in g.fermate)
            yield basi, [f for f in tutte if f.inizio <= istante], [f for f in tutte if f.inizio > istante]


def _inserisci(
    occ: slot.Occorrenza,
    r: slot.Risorse,
    q: slot.SquadraFuori,
    t: datetime,
    adesso: datetime,
    basi: Sequence[giri.GiroAttivo],
    prima: list[giri.Fermata],
    dopo: list[giri.Fermata],
) -> slot.Slot | str | None:
    """Lo slot, il codice di scarto, oppure None se la visita li non ci sta (e un codice non aiuterebbe chi legge)."""
    sede = r.sede
    nuova = giri.Fermata(occ.id, t, occ.durata_s, occ.domicilio)
    if prima and prima[-1].fine > t:
        return None
    partito = any(g.partenza <= adesso for g in basi)
    if partito and not ritardi.raggiungibile(prima, adesso):
        return None
    # senza chiedere la strada: gia cosi la visita dopo passerebbe la soglia
    if (
        dopo
        and nuova.fine - dopo[0].concordato > timedelta(minutes=sede.ritardo_massimo_min)
        and nuova.fine > dopo[0].inizio
    ):
        return ritardi.CODICE
    fermate = ritardi.inserisci(nuova, prima, dopo, sede)
    if fermate is None:
        return None
    colpite = ritardi.impatti([*prima, *dopo], fermate)
    if colpite and not ritardi.ammessi(fermate, sede.ritardo_massimo_min):
        return ritardi.CODICE
    i = fermate.index(nuova)
    if any(giri.passa_dalla_sede(a, b, sede) for a, b in pairwise(fermate[max(0, i - 1) : i + 2])):
        return None  # ci si passa dalla sede: e un'uscita sua
    p = giri.calcola(fermate, sede)
    if not p.in_orario:
        return None
    if partito:
        if p.partenza != min(g.partenza for g in basi):
            return "blocco_incoerente"  # margini o tempi di strada cambiati dopo la partenza: il giro non si rifa
    elif p.partenza < adesso:
        return None
    s = slot.nel_giro(occ, r, q, nuova, p, basi, giri.costo_giri(basi, sede))
    if isinstance(s, str):
        return s
    return dataclasses.replace(s, livello="territorio", impatti=colpite, in_corso=partito)


def _chiave(s: slot.Slot) -> tuple[bool, int, int, datetime, int, uuid.UUID, tuple[int, ...]]:
    """Nel livello: prima chi non ritarda nessuno, poi il costo, il ritardo aggiunto in tutto, l'orario."""
    return (
        bool(s.impatti),
        s.costo,
        sum(x.aggiunto_s for x in s.impatti),
        s.inizio,
        -s.continuita,
        s.veicolo,
        tuple(sorted(o.int for o in s.operatori)),
    )


def _territorio(
    occ: slot.Occorrenza, r: slot.Risorse, t: datetime, adesso: datetime, squadre: Sequence[slot.SquadraFuori]
) -> slot.Slot | str | None:
    trovati: list[slot.Slot] = []
    scarti: Counter[str] = Counter()
    soglia = timedelta(minutes=r.sede.ritardo_massimo_min)
    for q in squadre:
        for basi, prima, dopo in _posizioni(q, t, soglia):
            try:
                x = _inserisci(occ, r, q, t, adesso, basi, prima, dopo)
            except viaggi.DatiNonDisponibili:
                x = "dati_non_disponibili"
            if isinstance(x, slot.Slot):
                trovati.append(x)
            elif x is not None:
                scarti[x] += 1
    if trovati:
        return min(trovati, key=_chiave)
    if scarti["dati_non_disponibili"]:
        return "dati_non_disponibili"  # non si puo dire che l'orario non sia possibile
    return slot.punta(scarti) if scarti else None


class _Sede:
    """Le uscite sue. Ogni mezzo si prova con i soli operatori che in quel giorno e in quel turno non ne usano un altro (il
    cambio chiede un'approvazione, BR-VEH-002); di mezzi liberi del tutto uguali se ne prova uno."""

    def __init__(self, occ: slot.Occorrenza, r: slot.Risorse, adesso: datetime, usati: uscite.Usati) -> None:
        self.occ, self.r, self.adesso, self.usati = occ, r, adesso, usati
        impegnati = {v for mezzi in usati.values() for v in mezzi}
        visti: list[object] = []
        self.mezzi: list[slot.MezzoDati] = []
        for m in sorted(r.mezzi, key=lambda m: (m.dati.codice.lower(), m.id)):
            uguale = (m.dati.sede, m.dati.stato, m.dati.blocchi, m.dati.occupazioni)
            if m.id not in impegnati:
                if uguale in visti:
                    continue
                visti.append(uguale)
            self.mezzi.append(m)

    def _resta(self, o: slot.OperatoreDati, veicolo: uuid.UUID, da: datetime, a: datetime) -> bool:
        return uscite.resta_sul_mezzo(o, veicolo, da, a, self.usati, self.r.sede.fuso)

    def __call__(self, t: datetime) -> slot.Slot | str | None:
        occ, r = self.occ, self.r
        fine = t + timedelta(seconds=occ.durata_s)
        trovati: list[slot.Slot] = []
        scarti: Counter[str] = Counter()
        tardi = False
        for m in self.mezzi:
            operatori = tuple(o for o in r.operatori if self._resta(o, m.id, t, fine))
            x = slot.uscita_sua(occ, slot.Risorse(r.sede, operatori, (m,)), t)
            if isinstance(x, str):
                scarti[x] += 1
            elif x.partenza < self.adesso:
                tardi = True
            elif all(self._resta(o, m.id, x.partenza, x.rientro) for o in operatori if o.id in x.operatori):
                trovati.append(dataclasses.replace(x, livello="sede"))
            else:
                scarti["cambio_mezzo"] += 1
        if trovati:
            return min(trovati, key=lambda s: (s.costo, -s.continuita))
        if tardi:
            return None
        if scarti["dati_non_disponibili"]:
            return "dati_non_disponibili"
        if scarti["cambio_mezzo"] or self._basta_un_cambio(t):
            return "cambio_mezzo"
        return slot.punta(scarti) if scarti else "veicolo_indisponibile"

    def _basta_un_cambio(self, t: datetime) -> bool:
        """Con tutti gli operatori l'uscita ci sarebbe: manca solo l'approvazione di un cambio di mezzo."""
        fine = t + timedelta(seconds=self.occ.durata_s)
        for m in self.mezzi:
            if all(self._resta(o, m.id, t, fine) for o in self.r.operatori):
                continue  # gia provato cosi
            x = slot.uscita_sua(self.occ, slot.Risorse(self.r.sede, self.r.operatori, (m,)), t)
            if isinstance(x, slot.Slot) and x.partenza >= self.adesso:
                return True
        return False


def _livello(
    nome: slot.Livello,
    orari: Sequence[datetime],
    prova: Callable[[datetime], slot.Slot | str | None],
    orologio: Callable[[], float],
    scadenza: float,
    esaminati: set[datetime],
) -> tuple[LivelloCercato, list[slot.Slot]]:
    """In `esaminati` gli orari con uno slot o un motivo: quelli ormai passati per la partenza non contano."""
    trovati: list[slot.Slot] = []
    scarti: Counter[str] = Counter()
    finito = True
    for t in orari:
        if orologio() > scadenza:
            finito = False
            break
        x = prova(t)
        if x is not None:
            esaminati.add(t)
        if isinstance(x, slot.Slot):
            trovati.append(x)
        elif x is not None:
            scarti[x] += 1
    esito: EsitoLivello
    if trovati:
        esito = "trovati"
    elif not finito:
        esito = "parziale"
    elif scarti["dati_non_disponibili"]:
        esito = "dati_mancanti"
    else:
        esito = "esaurito"
    trovati.sort(key=_chiave)
    return LivelloCercato(nome, esito, finito, dict(scarti)), trovati


def cerca(
    occ: slot.Occorrenza,
    risorse: slot.Risorse,
    adesso: datetime,
    orologio: Callable[[], float],
    tetto_s: float = slot.TETTO_SECONDI,
) -> EsitoUrgente:
    """Gli slot per l'urgenza, prima quelli sul territorio e poi quelli dalla sede. `tetto_s` vale per tutti i livelli."""
    if not occ.urgente:
        raise ValueError("solo per un'urgenza")
    sede = risorse.sede
    if sede.coordinate is None or occ.domicilio is None:
        nomi: tuple[slot.Livello, ...] = ("territorio", "sede")
        mancanti = tuple(LivelloCercato(n, "dati_mancanti", True, {"dati_non_disponibili": 1}) for n in nomi)
        return EsitoUrgente("DATA_UNAVAILABLE", (), mancanti)
    avvio = orologio()
    griglia = slot.orari_griglia(
        occ.inizio_finestra, occ.fine_finestra, occ.durata_s, occ.modalita, sede.fuso
    )
    orari = [t for t in griglia if t >= adesso]
    usati = uscite.mezzi_usati(risorse)
    dalla_base = _Sede(occ, risorse, adesso, usati)
    squadre = [
        q
        for q in slot.squadre_fuori(
            occ, risorse, lambda g: g.partenza > adesso or g.fermate[-1].fine >= adesso
        )
        if all(
            uscite.resta_sul_mezzo(o, q.veicolo, g.partenza, g.rientro, usati, sede.fuso)
            for g in q.giri
            for o in q.squadra
        )
    ]
    esaminati: set[datetime] = set()
    territorio, fuori = _livello(
        "territorio",
        orari,
        lambda t: _territorio(occ, risorse, t, adesso, squadre),
        orologio,
        avvio + tetto_s * QUOTA_TERRITORIO,
        esaminati,
    )
    dalla_sede, in_sede = _livello("sede", orari, dalla_base, orologio, avvio + tetto_s, esaminati)
    fuori = fuori[:CONSERVATI_TERRITORIO]
    trovati = tuple([*fuori, *in_sede][: slot.CONSERVATI])
    livelli: tuple[LivelloCercato, ...] = (territorio, dalla_sede)
    if not trovati and esaminati and all(x.completo for x in livelli) and risorse.senza_turni(occ.giorno):
        # nessun turno caricato per quel giorno: si aspetta, non e «nessun orario possibile» (REQ-OPT-012)
        senza = {slot.SENZA_TURNI: len(esaminati)}
        livelli = tuple(dataclasses.replace(x, esito="dati_mancanti", codici=senza) for x in livelli)
    if not all(x.completo for x in livelli):
        classe: slot.ClasseRisultato = "TIME_LIMIT_FEASIBLE" if trovati else "TIME_LIMIT_NO_SOLUTION"
    elif not trovati and any(x.esito == "dati_mancanti" for x in livelli):
        classe = "DATA_UNAVAILABLE"
    else:
        classe = "FEASIBLE" if trovati else "SEARCH_EXHAUSTED_SUBDOMAIN"
    return EsitoUrgente(classe, trovati, livelli, len(esaminati))


__all__ = ["EsitoUrgente", "LivelloCercato", "cerca"]
