"""Generatore di slot (W-HUB-006, W-HUB-027; REQ-HUB-006, CA-HUB-006; TV-STA-016, TV-VEH-003, TV-STA-008; HCM-06
MAT-017; DEC-63, DEC-93 p.5, DEC-94 (D26), DEC-98; DoR M06 §7.3).

Regole PURE, senza database, orologio ne rete: ricevono dati gia letti, l'istante `adesso` e un `orologio`
monotono INIETTATI (la prova usa un orologio finto). Nessuna scrittura, nessun nome di persona (solo UUID).
Semplice e deterministico: esamina UNA occorrenza; piu occorrenze insieme le decide `motore.py`, che usa queste stesse
regole. Non dichiara mai `OPTIMAL` ne `INFEASIBLE_PROVEN`.

1. Griglia di 15 minuti nell'ORA LOCALE della sede dentro la finestra assoluta dell'occorrenza. Modo `inizio`:
   l'arrivo `t` cade in `[ws, we)`; modo `servizio`: `t >= ws` e `t + durata <= we`. Un'ora locale inesistente
   (salto dell'ora legale) e saltata; una ambigua vale una volta sola (fold=0, la prima). Mai nel passato.
2. Prefiltri: operatori attivi della sede con almeno una qualifica richiesta; veicoli della sede attivi.
3. Due modi di servire la visita, confrontati per ogni orario (DEC-119, sostituisce DEC-98 p.1): un'uscita sua, sede ->
   domicilio -> sede, oppure l'inserimento in un giro gia confermato e non ancora partito con lo stesso mezzo e la stessa
   squadra (`giri.py`), senza spostare nessun'altra visita. Uscita sua: partenza = `t` - (andata + margine) -
   preparazione del mezzo; rientro = `t + durata` + (ritorno + margine) (DEC-63; margine = `fattibilita.Margine`).
   Ogni membro deve stare entro il turno con la stessa regola di W-STA-016 (`verifica_entro_turno`, la
   preparazione conta come viaggio di andata) e libero; almeno un conducente (`puo_guidare`), altrimenti
   `guida_mancante`; veicolo scelto con `assegnazione_veicoli.libero` in ordine di codice.
4. Equipaggio: `idoneita.copertura` completa (un operatore un posto). Spareggio per CONTINUITA (operatori
   preferiti, `continuita.continuita`), poi per id: la squadra ha tanti preferiti quanti ne ammettono
   qualifiche e guida (`_con_preferiti`); senza preferiti vale la copertura massima generale.
5. Costo = differenza fra i giri dopo e prima (viaggio nominale e attese, `giri.Percorso.costo`; puo essere negativo);
   per un'uscita sua e il viaggio di andata e ritorno, senza margine. A ogni orario resta il candidato meno caro; ordine (costo, orario, -continuita,
   veicolo, operatori). Si CONSERVANO al piu 50 slot; se ne mostrano 5 per volta con un cursore (`pagina`).
   Solo per una visita RICORRENTE (`serie`), CON-04: gli orari che costano al piu `TOLLERANZA` piu del meno caro vengono
   prima, da quelli con piu operatori abituali (`preferiti`); oltre la tolleranza conta solo il costo (DEC-134).
6. Date alternative: le piu vicine prima, da un giorno a 7 giorni di distanza (PROVVISORIO), sia prima (mai nel
   passato) sia dopo (REQ-OPT-005, MT-15), saltando le date che hanno gia un'altra occorrenza della stessa
   riga e quelle con finestra inesistente.
7. Tetto di 5 secondi (PROVVISORIO) controllato FRA un orario e l'altro con l'orologio iniettato; per le date
   alternative e UNA scadenza condivisa da tutte le ricerche, non 5 s per ciascuna: oltre il tetto
   si chiude con `TIME_LIMIT_FEASIBLE` (qualche slot) o `TIME_LIMIT_NO_SOLUTION`. Un esame completo senza slot e
   `SEARCH_EXHAUSTED_SUBDOMAIN` con i CODICI di scarto e i loro conteggi. Coordinate di sede o domicilio assenti, o
   nessuno slot e almeno un orario senza stima di viaggio valida: `DATA_UNAVAILABLE`, mai un viaggio a zero.
8. Dotazioni della visita (DEC-93 p.5, condivise dall'equipaggio): un tipo e coperto se ALMENO UN membro lo
   possiede al giorno; i mancanti sono un AVVISO sullo slot (`dotazioni_mancanti`), mai un'esclusione
   (DEC-76, DEC-105 p.7).
9. Giorno per cui la sede non ha ancora nessun turno: senza slot l'esito e `DATA_UNAVAILABLE` con il solo codice
   `turni_mancanti`, mai «nessun orario possibile»: la visita resta in attesa dei turni (REQ-OPT-012, DEC-135).

Codici di scarto: quelli di `fattibilita.CODICI` piu `guida_mancante` e `dati_non_disponibili` (DEC-98 p.9); solo per
un'urgenza `ritardo_oltre_soglia` (DEC-129); `turni_mancanti` da solo (punto 9).
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import dataclasses
import uuid
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from hcm_backend import giri, ritardi, viaggi
from hcm_backend.assegnazione_veicoli import Uso, VeicoloCandidato, libero
from hcm_backend.continuita import TOLLERANZA, continuita, riferimento
from hcm_backend.fattibilita import CODICI, SENZA_MARGINE, Margine, Visita, verifica_entro_turno
from hcm_backend.idoneita import (
    DotazioneOperatore,
    Posto,
    ProfiloOperatore,
    RuoloRichiesto,
    copertura,
    dotazioni_mancanti,
    posti,
    puo_guidare,
    ruoli_coperti,
)
from hcm_backend.ricorrenze import FinestraRifiutata, finestra_assoluta
from hcm_backend.turni import Segmento

GRIGLIA_MINUTI = 15
VISIBILI = 5
CONSERVATI = 50  # PROVVISORIO (DEC-98 p.10)
TETTO_SECONDI = 5.0  # PROVVISORIO (DEC-94)
GIORNI_ALTERNATIVI = 7  # PROVVISORIO
Intervallo = tuple[datetime, datetime]
ClasseRisultato = Literal[
    "FEASIBLE",
    "TIME_LIMIT_FEASIBLE",
    "TIME_LIMIT_NO_SOLUTION",
    "SEARCH_EXHAUSTED_SUBDOMAIN",
    "DATA_UNAVAILABLE",
]
CODICI_SCARTO: tuple[str, ...] = (
    *CODICI,
    "guida_mancante",
    "dati_non_disponibili",
    ritardi.CODICE,
    "blocco_incoerente",
    "cambio_mezzo",
    "turni_mancanti",
)
SENZA_TURNI = "turni_mancanti"
Livello = Literal["territorio", "sede"]


@dataclass(frozen=True)
class SedeDati:
    id: uuid.UUID
    fuso: str
    coordinate: viaggi.Punto | None = None
    preparazione_min: int = 0  # parametro `vehicle_prep_minutes` (DEC-63)
    margine: Margine = SENZA_MARGINE
    soglia_rientro_min: int = 60  # parametro `intermediate_return_threshold_minutes` (DEC-63)
    # senza stime ogni viaggio e `DatiNonDisponibili`: chi legge i dati le mette (`caricamento.con_tempi`)
    tempi: viaggi.Tempi = field(default_factory=lambda: viaggi.Tempi("UTC"), compare=False, repr=False)
    # parametro `urgent_max_delay_minutes` (DEC-129): quanto un'urgenza puo far ritardare le visite dopo di lei
    ritardo_massimo_min: int = 0


@dataclass(frozen=True)
class OperatoreDati:
    """Un operatore con quanto serve al giudizio: profilo, turno (segmenti assoluti), occupazioni attive."""

    profilo: ProfiloOperatore
    autorizzato_guida: bool = True
    nella_sede: bool = True  # sede operativa per il giorno (trasferimenti), deciso da chi legge i dati
    segmenti: tuple[Segmento, ...] = ()
    occupazioni: tuple[Intervallo, ...] = ()
    dotazioni: tuple[DotazioneOperatore, ...] = ()

    @property
    def id(self) -> uuid.UUID:
        return self.profilo.operator_id


@dataclass(frozen=True)
class MezzoDati:
    id: uuid.UUID
    dati: VeicoloCandidato


@dataclass(frozen=True)
class Risorse:
    sede: SedeDati
    operatori: tuple[OperatoreDati, ...] = ()
    mezzi: tuple[MezzoDati, ...] = ()
    giri: tuple[giri.GiroAttivo, ...] = ()  # uscite confermate della sede nel periodo
    # i giorni per cui la sede ha almeno un turno, anche vuoto; None = non si sa, e nessun giorno si dice senza turni
    giorni_con_turni: frozenset[date] | None = None

    def senza_turni(self, giorno: date) -> bool:
        return self.giorni_con_turni is not None and giorno not in self.giorni_con_turni


@dataclass(frozen=True)
class Occorrenza:
    """Un'occorrenza da pianificare: finestra assoluta, durata MAI arrotondata, posti e dotazioni della visita."""

    id: uuid.UUID
    giorno: date
    inizio_finestra: datetime
    fine_finestra: datetime
    modalita: Literal["inizio", "servizio"]
    durata_s: int
    requisiti: tuple[RuoloRichiesto, ...]
    dotazioni: tuple[uuid.UUID, ...] = ()
    domicilio: viaggi.Punto | None = None
    preferiti: frozenset[uuid.UUID] = frozenset()  # operatori di riferimento (continuita)
    urgente: bool = False  # priorita della richiesta: viene prima nella gerarchia (MAT-014)
    serie: uuid.UUID | None = (
        None  # la prestazione RICORRENTE di cui fa parte (CON-04); None = visita singola
    )
    storia: tuple[tuple[uuid.UUID, int], ...] = ()  # operatore -> visite gia confermate della stessa serie

    def __post_init__(self) -> None:
        if not self.inizio_finestra < self.fine_finestra or self.durata_s < 1:
            raise ValueError("finestra o durata non valide")
        if self.inizio_finestra.tzinfo is None or self.fine_finestra.tzinfo is None:
            raise ValueError("istanti senza fuso")


@dataclass(frozen=True)
class Slot:
    occorrenza: uuid.UUID
    inizio: datetime
    fine: datetime
    costo: int
    veicolo: uuid.UUID
    assegnati: tuple[tuple[Posto, uuid.UUID], ...]
    conducente: uuid.UUID
    partenza: datetime
    rientro: datetime
    andata_min: int
    ritorno_min: int
    margine_andata_min: int
    margine_ritorno_min: int
    continuita: int = 0
    dotazioni_mancanti: tuple[uuid.UUID, ...] = ()
    # inserimento in un giro: le altre visite del giro e i blocchi confermati che il giro nuovo sostituisce
    vicine: tuple[giri.Fermata, ...] = ()
    blocchi: tuple[uuid.UUID, ...] = ()
    # le altre visite nuove della stessa proposta nello stesso giro (`motore.py`)
    compagne: tuple[giri.Fermata, ...] = ()
    # solo dalla ricerca urgente (`urgenze.py`): il livello che ha trovato lo slot, le visite che ritarda, e se il giro
    # e gia partito
    livello: Livello | None = None
    impatti: tuple[ritardi.Impatto, ...] = ()
    in_corso: bool = False

    @property
    def operatori(self) -> frozenset[uuid.UUID]:
        return frozenset(o for _, o in self.assegnati)


@dataclass(frozen=True)
class Esito:
    classe: ClasseRisultato
    slot: tuple[Slot, ...] = ()
    scarti: Mapping[str, int] = field(default_factory=dict)
    esaminati: int = 0


def pagina(esito: Esito, cursore: int = 0, dimensione: int = VISIBILI) -> tuple[tuple[Slot, ...], int | None]:
    """I prossimi `dimensione` slot dal `cursore`; il cursore successivo e None quando finiscono."""
    if cursore < 0 or dimensione < 1:
        raise ValueError("cursore o dimensione non validi")
    fine = cursore + dimensione
    return esito.slot[cursore:fine], (fine if fine < len(esito.slot) else None)


def orari_griglia(
    inizio_finestra: datetime, fine_finestra: datetime, durata_s: int, modalita: str, fuso: str
) -> list[datetime]:
    """Istanti UTC della griglia di 15 minuti locali ammessi dalla finestra, in ordine crescente."""
    z = ZoneInfo(fuso)
    primo = inizio_finestra.astimezone(z).date()
    ultimo = (fine_finestra - timedelta(microseconds=1)).astimezone(z).date()
    durata = timedelta(seconds=durata_s)
    esito: list[datetime] = []
    for k in range((ultimo - primo).days + 1):
        g = primo + timedelta(days=k)
        base = datetime(g.year, g.month, g.day)
        for m in range(0, 1440, GRIGLIA_MINUTI):
            locale = base + timedelta(minutes=m)
            utc = locale.replace(tzinfo=z, fold=0).astimezone(UTC)
            if utc.astimezone(z).replace(tzinfo=None) != locale:  # ora inesistente: saltata
                continue
            if modalita == "inizio":
                ok = inizio_finestra <= utc < fine_finestra
            else:
                ok = utc >= inizio_finestra and utc + durata <= fine_finestra
            if ok:
                esito.append(utc)
    return sorted(set(esito))


def _ceil_div(a: int, b: int) -> int:
    return -(-a // b)


def _requisiti_da(rimasti: Iterable[Posto]) -> tuple[RuoloRichiesto, ...]:
    conteggi = Counter(p.qualification_id for p in rimasti)
    return tuple(RuoloRichiesto(q, n) for q, n in sorted(conteggi.items(), key=lambda kv: kv[0].int))


def _rimappa(rimasti: Sequence[Posto], assegnati: Mapping[Posto, uuid.UUID]) -> dict[Posto, uuid.UUID]:
    """I posti ridotti `Posto(q, k)` tornano ai k-esimi posti `rimasti` della stessa qualifica (ordine stabile)."""
    per_q: dict[uuid.UUID, list[Posto]] = {}
    for p in sorted(rimasti, key=lambda p: (p.qualification_id.int, p.indice)):
        per_q.setdefault(p.qualification_id, []).append(p)
    return {per_q[p.qualification_id][p.indice]: o for p, o in assegnati.items()}


def _con_preferiti(
    requisiti: Sequence[RuoloRichiesto],
    per_id: Mapping[uuid.UUID, OperatoreDati],
    giorno: date,
    preferiti: frozenset[uuid.UUID],
    guida: Callable[[uuid.UUID], bool],
) -> tuple[dict[Posto, uuid.UUID], uuid.UUID] | None:
    """La squadra completa con chi guida e con PIU operatori preferiti; `None` se non ce ne sono o se non esiste. Un operatore
    per volta, prima i preferiti, e resta solo se la squadra copre un posto in piu: cosi il numero di preferiti e il massimo."""
    if not preferiti & per_id.keys():
        return None
    ordine = sorted(per_id, key=lambda u: (u not in preferiti, u.int))
    quanti = len(posti(requisiti))

    def squadra(primo: uuid.UUID | None = None) -> dict[Posto, uuid.UUID] | None:
        dentro: list[uuid.UUID] = []
        coperti: dict[Posto, uuid.UUID] = {}
        for u in [primo, *(x for x in ordine if x != primo)] if primo else ordine:
            e = copertura(requisiti, [per_id[x].profilo for x in (*dentro, u)], giorno)
            if len(e.assegnati) > len(dentro):
                dentro.append(u)
                coperti = dict(e.assegnati)
            elif u == primo:
                return None
            if len(dentro) == quanti:
                return coperti
        return None

    scelta = squadra()
    if scelta is None:
        return None
    if not any(guida(u) for u in scelta.values()):
        # nessuno guida: si parte da ciascun conducente e si tiene la squadra con piu preferiti
        prove = [x for d in ordine if guida(d) and (x := squadra(d)) is not None]
        if not prove:
            return None
        scelta = max(prove, key=lambda x: len(preferiti & set(x.values())))
    return scelta, min((u for u in scelta.values() if guida(u)), key=lambda u: (u not in preferiti, u.int))


def _equipaggio(
    requisiti: Sequence[RuoloRichiesto],
    fattibili: Sequence[OperatoreDati],
    giorno: date,
    preferiti: frozenset[uuid.UUID],
) -> tuple[dict[Posto, uuid.UUID], uuid.UUID] | Literal["qualifica_mancante", "guida_mancante"]:
    """Equipaggio con copertura completa e almeno un conducente; spareggio per continuita, poi per id."""
    per_id = {o.id: o for o in fattibili}
    profili = [o.profilo for o in fattibili]
    tutti_posti = posti(requisiti)
    if not tutti_posti:
        return "qualifica_mancante"

    def guida(u: uuid.UUID) -> bool:
        return puo_guidare(per_id[u].profilo, per_id[u].autorizzato_guida)

    if con_preferiti := _con_preferiti(requisiti, per_id, giorno, preferiti, guida):
        return con_preferiti
    e = copertura(requisiti, profili, giorno)
    if not e.completa:
        return "qualifica_mancante"
    scelta = dict(e.assegnati)
    if any(guida(o) for o in scelta.values()):
        return scelta, min(
            (o for o in scelta.values() if guida(o)), key=lambda u: (u not in preferiti, u.int)
        )
    # nessun conducente fra gli scelti: si forza un operatore che guida e copre un posto, il resto coperto da altri
    candidati = sorted((u for u in per_id if guida(u)), key=lambda u: (u not in preferiti, u.int))
    for d in candidati:
        for q in sorted(ruoli_coperti(per_id[d].profilo, requisiti, giorno), key=lambda u: u.int):
            posto_d = Posto(q, 0)
            rimasti = [p for p in tutti_posti if p != posto_d]
            altri = [p for p in profili if p.operator_id != d]
            e = copertura(_requisiti_da(rimasti), altri, giorno)
            if e.completa:
                return {posto_d: d, **_rimappa(rimasti, e.assegnati)}, d
    return "guida_mancante"


def punta(codici: Counter[str]) -> str:
    """Il codice di scarto dominante (pari merito: ordine di `CODICI_SCARTO`)."""
    return min(codici, key=lambda c: (-codici[c], CODICI_SCARTO.index(c)))


def _possibile(occ: Occorrenza, r: Risorse, t: datetime, fine: datetime) -> str | None:
    """Prima del viaggio (BR-PLN-001): almeno un operatore qualificato e un mezzo liberi per il solo servizio. Il codice di
    scarto se mancano, e allora nessun tempo di viaggio si chiede: col viaggio il giudizio puo solo peggiorare."""
    visita = Visita(t, fine, r.sede.preparazione_min, 0)
    scarti: Counter[str] = Counter()
    for o in r.operatori:
        if (
            not o.nella_sede
            or not o.profilo.attivo
            or not ruoli_coperti(o.profilo, occ.requisiti, occ.giorno)
        ):
            continue
        codice = verifica_entro_turno(o.segmenti, visita, SENZA_MARGINE, o.occupazioni)
        if codice is None:
            break
        scarti[codice] += 1
    else:
        return punta(scarti) if scarti else "qualifica_mancante"
    uso = Uso(occ.id, r.sede.id, t - timedelta(minutes=r.sede.preparazione_min), fine)
    return None if any(libero(m.dati, uso) for m in r.mezzi) else "veicolo_indisponibile"


def uscita_sua(occ: Occorrenza, r: Risorse, t: datetime) -> Slot | str:
    sede = r.sede
    fine = t + timedelta(seconds=occ.durata_s)
    impedimento = _possibile(occ, r, t, fine)
    if impedimento is not None:
        return impedimento
    try:
        andata = sede.tempi.arrivando(sede.coordinate, occ.domicilio, t, (None, occ.id))
        ritorno = sede.tempi.partendo(occ.domicilio, sede.coordinate, fine, (occ.id, None))
    except viaggi.DatiNonDisponibili:
        return "dati_non_disponibili"
    marg_a, marg_r = sede.margine.minuti(andata), sede.margine.minuti(ritorno)
    # la preparazione del mezzo e un'attesa in piu prima della partenza: sta nell'occupazione e nel turno
    visita = Visita(t, fine, andata + marg_a + sede.preparazione_min, ritorno + marg_r)
    partenza = t - timedelta(minutes=visita.viaggio_andata)
    rientro = fine + timedelta(minutes=visita.viaggio_ritorno)
    scarti: Counter[str] = Counter()
    fattibili: list[OperatoreDati] = []
    for o in r.operatori:
        if (
            not o.nella_sede
            or not o.profilo.attivo
            or not ruoli_coperti(o.profilo, occ.requisiti, occ.giorno)
        ):
            continue
        codice = verifica_entro_turno(o.segmenti, visita, SENZA_MARGINE, o.occupazioni)
        if codice is None:
            fattibili.append(o)
        else:
            scarti[codice] += 1
    if not fattibili:
        return punta(scarti) if scarti else "qualifica_mancante"
    crew = _equipaggio(occ.requisiti, fattibili, occ.giorno, occ.preferiti)
    if isinstance(crew, str):
        return crew
    assegnati, conducente = crew
    uso = Uso(occ.id, sede.id, partenza, rientro)
    veicolo = next(
        (m for m in sorted(r.mezzi, key=lambda m: (m.dati.codice.lower(), m.id)) if libero(m.dati, uso)), None
    )
    if veicolo is None:
        return "veicolo_indisponibile"
    per_id = {o.id: o for o in fattibili}
    membri = set(assegnati.values())
    possedute = [d for u in sorted(membri, key=lambda u: u.int) for d in per_id[u].dotazioni]
    mancanti = dotazioni_mancanti(occ.dotazioni, possedute, occ.giorno)
    cont = continuita({u: u for u in membri}, {u: u for u in occ.preferiti})
    return Slot(
        occorrenza=occ.id,
        inizio=t,
        fine=fine,
        costo=andata + ritorno,
        veicolo=veicolo.id,
        assegnati=tuple(sorted(assegnati.items(), key=lambda kv: (kv[0].qualification_id.int, kv[0].indice))),
        conducente=conducente,
        partenza=partenza,
        rientro=rientro,
        andata_min=andata,
        ritorno_min=ritorno,
        margine_andata_min=marg_a,
        margine_ritorno_min=marg_r,
        continuita=cont,
        dotazioni_mancanti=mancanti,
    )


def senza_giri(r: Risorse, blocchi: Collection[uuid.UUID], *, ritardi: bool = False) -> Risorse:
    """Le risorse come se i giri `blocchi` non ci fossero: le loro occupazioni, per identita, si liberano. L'impegno di un giro
    in ritardo resta (cosi non riceve altre visite), salvo `ritardi`: il chiamante lo ricalcola."""
    via = [g for g in r.giri if g.id in blocchi]
    if not via:
        return r
    return dataclasses.replace(
        togli_occupazioni(r, _impegni(via, ritardi)), giri=tuple(g for g in r.giri if g.id not in blocchi)
    )


def _impegni(giri_: Iterable[giri.GiroAttivo], ritardi: bool) -> dict[uuid.UUID, list[Intervallo]]:
    per_risorsa: dict[uuid.UUID, list[Intervallo]] = {}
    for g in giri_:
        for risorsa in (g.veicolo, *g.equipaggio):
            per_risorsa.setdefault(risorsa, []).append(g.intervallo)
            if ritardi and g.in_ritardo:
                per_risorsa[risorsa].append(g.impegno_reale)
    return per_risorsa


def con_occupazioni(
    r: Risorse, veicolo: uuid.UUID, equipaggio: Collection[uuid.UUID], intervalli: Sequence[Intervallo]
) -> Risorse:
    """Le risorse con mezzo ed equipaggio occupati anche negli `intervalli`."""
    if not intervalli:
        return r
    operatori = tuple(
        dataclasses.replace(o, occupazioni=(*o.occupazioni, *intervalli)) if o.id in equipaggio else o
        for o in r.operatori
    )
    mezzi = tuple(
        MezzoDati(m.id, dataclasses.replace(m.dati, occupazioni=(*m.dati.occupazioni, *intervalli)))
        if m.id == veicolo
        else m
        for m in r.mezzi
    )
    return dataclasses.replace(r, operatori=operatori, mezzi=mezzi)


def _senza(intervalli: tuple[Intervallo, ...], da_togliere: Sequence[Intervallo]) -> tuple[Intervallo, ...]:
    """Di ogni intervallo si toglie UNA sola occorrenza: un'occupazione altrui, anche piu lunga, resta e conta."""
    residui = list(da_togliere)
    resto: list[Intervallo] = []
    for i in intervalli:
        if i in residui:
            residui.remove(i)
        else:
            resto.append(i)
    return tuple(resto)


def togli_occupazioni(r: Risorse, da_togliere: Mapping[uuid.UUID, Sequence[Intervallo]]) -> Risorse:
    operatori = tuple(
        dataclasses.replace(o, occupazioni=_senza(o.occupazioni, da_togliere[o.id]))
        if o.id in da_togliere
        else o
        for o in r.operatori
    )
    mezzi = tuple(
        MezzoDati(
            m.id, dataclasses.replace(m.dati, occupazioni=_senza(m.dati.occupazioni, da_togliere[m.id]))
        )
        if m.id in da_togliere
        else m
        for m in r.mezzi
    )
    return dataclasses.replace(r, operatori=operatori, mezzi=mezzi)


def visita_del_percorso(p: giri.Percorso) -> Visita:
    """Il giro come un solo impegno, dalla prima all'ultima visita: turno e pause valgono anche per tragitti e attese."""
    inizio, fine = p.fermate[0].inizio, p.fermate[-1].fine
    return Visita(
        inizio,
        fine,
        int((inizio - p.partenza).total_seconds() // 60),
        int((p.rientro - fine).total_seconds() // 60),
    )


@dataclass(frozen=True)
class SquadraFuori:
    """Chi e gia in giro con un mezzo e copre ESATTAMENTE i posti della visita, con i suoi giri confermati."""

    veicolo: uuid.UUID
    conducente: uuid.UUID
    equipaggio: frozenset[uuid.UUID]
    giri: tuple[giri.GiroAttivo, ...]
    squadra: tuple[OperatoreDati, ...]
    mezzo: VeicoloCandidato
    assegnati: tuple[tuple[Posto, uuid.UUID], ...]


def squadre_fuori(
    occ: Occorrenza, r: Risorse, ammesso: Callable[[giri.GiroAttivo], bool]
) -> list[SquadraFuori]:
    """Le squadre dei giri `ammesso` a cui la visita si puo aggiungere, per qualifiche, sede e guida."""
    per_id = {o.id: o for o in r.operatori}
    mezzi = {m.id: m.dati for m in r.mezzi}
    n_posti = len(posti(occ.requisiti))
    gruppi: dict[tuple[uuid.UUID, uuid.UUID, frozenset[uuid.UUID]], list[giri.GiroAttivo]] = {}
    for g in r.giri:
        if ammesso(g) and len(g.equipaggio) == n_posti and g.equipaggio <= per_id.keys():
            gruppi.setdefault((g.veicolo, g.conducente, g.equipaggio), []).append(g)
    esito: list[SquadraFuori] = []
    for (veicolo, conducente, equipaggio), elenco in gruppi.items():
        squadra = tuple(per_id[o] for o in sorted(equipaggio, key=lambda u: u.int))
        mezzo = mezzi.get(veicolo)
        if mezzo is None or not all(o.nella_sede and o.profilo.attivo for o in squadra):
            continue
        coperti = copertura(occ.requisiti, [o.profilo for o in squadra], occ.giorno)
        if not coperti.completa:
            continue
        if not puo_guidare(per_id[conducente].profilo, per_id[conducente].autorizzato_guida):
            continue
        assegnati = sorted(
            coperti.assegnati.items(), key=lambda kv: (kv[0].qualification_id.int, kv[0].indice)
        )
        esito.append(
            SquadraFuori(veicolo, conducente, equipaggio, tuple(elenco), squadra, mezzo, tuple(assegnati))
        )
    return esito


def nel_giro(
    occ: Occorrenza,
    r: Risorse,
    q: SquadraFuori,
    nuova: giri.Fermata,
    p: giri.Percorso,
    basi: Sequence[giri.GiroAttivo],
    costo_prima: int,
) -> Slot | str:
    """Lo slot della visita `nuova` nel giro `p`, che sostituisce i giri `basi`; il codice di scarto se la squadra non e in
    turno o se il giro si sovrappone a un altro impegno."""
    liberati = [g.intervallo for g in basi]
    visita = visita_del_percorso(p)
    for o in q.squadra:
        codice = verifica_entro_turno(o.segmenti, visita, SENZA_MARGINE, _senza(o.occupazioni, liberati))
        if codice is not None:
            return codice
    stato = dataclasses.replace(q.mezzo, occupazioni=_senza(q.mezzo.occupazioni, liberati))
    if not libero(stato, Uso(occ.id, r.sede.id, p.partenza, p.rientro)):
        return "veicolo_indisponibile"
    i = p.fermate.index(nuova)
    possedute = [d for o in q.squadra for d in o.dotazioni]
    return Slot(
        occorrenza=occ.id,
        inizio=nuova.inizio,
        fine=nuova.fine,
        costo=p.costo(len(q.equipaggio)) - costo_prima,
        veicolo=q.veicolo,
        assegnati=q.assegnati,
        conducente=q.conducente,
        partenza=p.partenza,
        rientro=p.rientro,
        andata_min=p.tratte[i].viaggio_min,
        ritorno_min=p.tratte[i + 1].viaggio_min,
        margine_andata_min=p.tratte[i].margine_min,
        margine_ritorno_min=p.tratte[i + 1].margine_min,
        continuita=continuita({u: u for u in q.equipaggio}, {u: u for u in occ.preferiti}),
        dotazioni_mancanti=dotazioni_mancanti(occ.dotazioni, possedute, occ.giorno),
        vicine=tuple(f for f in p.fermate if f is not nuova),
        blocchi=tuple(g.id for g in basi),
    )


def _inserimenti(occ: Occorrenza, r: Risorse, t: datetime, adesso: datetime) -> tuple[list[Slot], bool]:
    """Gli inserimenti validi della visita all'orario `t` nei giri confermati e non ancora partiti; vero se per almeno un
    giro mancava una stima di viaggio, quindi non si sa se la visita ci starebbe."""
    nuova = giri.Fermata(occ.id, t, occ.durata_s, occ.domicilio)
    esito: list[Slot] = []
    ignoti = False
    for q in squadre_fuori(occ, r, lambda g: g.partenza > adesso):
        for basi in giri.basi_possibili(q.giri, t):
            try:
                p = giri.unisci(nuova, basi, r.sede)
                prima = giri.costo_giri(basi, r.sede)
            except viaggi.DatiNonDisponibili:  # manca una tratta: quel giro non si estende, e si dice
                ignoti = True
                continue
            if p is None or p.partenza < adesso:
                continue
            s = nel_giro(occ, r, q, nuova, p, basi, prima)
            if isinstance(s, Slot):
                esito.append(s)
    return esito, ignoti


def candidati(
    occ: Occorrenza, r: Risorse, t: datetime, adesso: datetime
) -> tuple[list[Slot], str | None, bool]:
    """I modi validi di servire la visita all'orario `t`; il codice di scarto dell'uscita sua (None se vale, o se il mezzo
    dovrebbe essere gia partito); vero se per almeno un giro mancava una stima di viaggio."""
    sua = uscita_sua(occ, r, t)
    trovati, ignoti = _inserimenti(occ, r, t, adesso)
    if isinstance(sua, str):
        return trovati, sua, ignoti
    if sua.partenza >= adesso:
        trovati.append(sua)
    return trovati, None, ignoti


def _valuta(occ: Occorrenza, r: Risorse, t: datetime, adesso: datetime) -> list[Slot] | str | None:
    """I candidati all'orario `t` (REQ-OPT-009), oppure il codice di scarto dell'uscita sua. `None` = orario
    passato: con quell'uscita il mezzo sarebbe gia dovuto partire (la conferma la rifiuterebbe) e nessun giro la serve.
    Se nessun candidato vale e per un giro mancava una stima, il codice e `dati_non_disponibili`: non si puo dire che
    l'orario non sia possibile."""
    trovati, scarto, ignoti = candidati(occ, r, t, adesso)
    if trovati:
        return trovati
    return "dati_non_disponibili" if ignoti else scarto


def _chiave(s: Slot) -> tuple[int, datetime, int, int, uuid.UUID, tuple[int, ...]]:
    # a parita di costo meglio l'uscita sua: non tocca il giro di altre visite
    return (
        s.costo,
        s.inizio,
        len(s.blocchi),
        -s.continuita,
        s.veicolo,
        tuple(sorted(o.int for o in s.operatori)),
    )


def continua_prima(occ: Occorrenza, costo_minimo: int) -> Callable[[Slot], tuple[bool, int]]:
    """CON-04: chi viene prima, da mettere davanti al costo. Entro la tolleranza chi ha piu operatori abituali; oltre, e per
    una visita non ricorrente, tutti pari. Il confronto resta lessicografico: la continuita non fa superare la soglia."""
    if occ.serie is None:
        return lambda s: (False, 0)
    soglia = costo_minimo + TOLLERANZA
    return lambda s: (s.costo > soglia, -s.continuita if s.costo <= soglia else 0)


def _in_ordine(occ: Occorrenza, per_orario: Sequence[Sequence[Slot]]) -> list[Slot]:
    """Un candidato per orario, in ordine di preferenza."""
    # senza visite gia confermate della serie `preferiti` sono di un'altra prestazione: contano solo a pari costo
    con_storia = occ if occ.storia else dataclasses.replace(occ, serie=None)
    prima = continua_prima(con_storia, min((s.costo for xs in per_orario for s in xs), default=0))

    def chiave(s: Slot) -> tuple[object, ...]:
        return (*prima(s), *_chiave(s))

    return sorted((min(xs, key=chiave) for xs in per_orario), key=chiave)


def cerca(
    occ: Occorrenza,
    risorse: Risorse,
    adesso: datetime,
    orologio: Callable[[], float],
    tetto_s: float = TETTO_SECONDI,
    scadenza: float | None = None,
) -> Esito:
    """Slot dell'occorrenza (singola). `adesso` e `orologio` sono iniettati; il tetto si controlla fra orari.
    `scadenza` e un istante ASSOLUTO dell'orologio iniettato: chi chiama piu ricerche (motore, date alternative) ne
    calcola una sola e la passa a tutte, cosi il tetto vale per l'insieme e non per ogni chiamata. Senza
    `scadenza` vale `orologio() + tetto_s` dall'avvio di questa ricerca."""
    sede = risorse.sede
    if sede.coordinate is None or occ.domicilio is None:
        return Esito("DATA_UNAVAILABLE", (), {"dati_non_disponibili": 1}, 0)
    if scadenza is None:
        scadenza = orologio() + tetto_s
    scarti: Counter[str] = Counter()
    trovati: list[list[Slot]] = []
    esaminati = 0
    tempo_scaduto = False
    for t in orari_griglia(occ.inizio_finestra, occ.fine_finestra, occ.durata_s, occ.modalita, sede.fuso):
        if t < adesso:
            continue
        if orologio() > scadenza:
            tempo_scaduto = True
            break
        esito = _valuta(occ, risorse, t, adesso)
        if esito is None:
            continue
        esaminati += 1
        if isinstance(esito, str):
            scarti[esito] += 1
        else:
            trovati.append(esito)
    conservati = tuple(_in_ordine(occ, trovati)[:CONSERVATI])
    if tempo_scaduto:
        classe: ClasseRisultato = "TIME_LIMIT_FEASIBLE" if conservati else "TIME_LIMIT_NO_SOLUTION"
    elif not conservati and esaminati and risorse.senza_turni(occ.giorno):
        return Esito("DATA_UNAVAILABLE", (), {SENZA_TURNI: esaminati}, esaminati)
    elif not conservati and scarti["dati_non_disponibili"]:
        classe = "DATA_UNAVAILABLE"  # mancano stime di viaggio: non si puo dire che non ci siano orari (REQ-OPT-016)
    else:
        classe = "FEASIBLE" if conservati else "SEARCH_EXHAUSTED_SUBDOMAIN"
    return Esito(classe, conservati, dict(scarti), esaminati)


@dataclass(frozen=True)
class DataAlternativa:
    giorno: date
    esito: Esito


def cerca_abituali(
    occ: Occorrenza,
    risorse: Risorse,
    adesso: datetime,
    orologio: Callable[[], float],
    tetto_s: float = TETTO_SECONDI,
    scadenza: float | None = None,
) -> Esito:
    """`cerca` di una visita sola, con gli operatori abituali scelti dalla storia della serie (DEC-133): chi ha fatto piu
    visite; se quel giorno non puo, o costerebbe troppo, il successivo al suo posto. Senza storia e `cerca` e basta. Una
    ricerca successiva interrotta dal tempo non prende il posto di una gia completa."""
    if scadenza is None:
        scadenza = orologio() + tetto_s
    storia, profili = dict(occ.storia), {o.id: o.profilo for o in risorse.operatori}
    guidano = {o.id for o in risorse.operatori if puo_guidare(o.profilo, o.autorizzato_guida)}
    migliore: Esito | None = None
    while occ.serie is not None and (
        abituali := riferimento(occ.requisiti, occ.giorno, storia, profili, guidano)
    ):
        e = cerca(dataclasses.replace(occ, preferiti=abituali), risorse, adesso, orologio, scadenza=scadenza)
        if not e.slot or e.classe == "TIME_LIMIT_FEASIBLE":
            return migliore or e
        if migliore is None or e.slot[0].continuita > migliore.slot[0].continuita:
            migliore = e
        assenti = abituali - set(e.slot[0].operatori)
        if not assenti:
            break
        storia = {k: n for k, n in storia.items() if k not in assenti}
    return migliore or cerca(occ, risorse, adesso, orologio, scadenza=scadenza)


def date_alternative(
    occ: Occorrenza,
    finestra_locale: tuple[int, int],
    fuso: str,
    date_con_altre_occorrenze: Iterable[date],
    risorse_del_giorno: Callable[[date], Risorse],
    adesso: datetime,
    orologio: Callable[[], float],
    giorni: int = GIORNI_ALTERNATIVI,
    tetto_s: float = TETTO_SECONDI,
) -> list[DataAlternativa]:
    """Entro `giorni` giorni prima e dopo, le piu vicine prima (a pari distanza la precedente), la ricerca sulla STESSA
    finestra locale e durata; solo le date con almeno uno slot, mai prima di oggi, senza le date che hanno gia un'altra occorrenza della stessa riga e senza quelle con finestra inesistente."""
    occupate = set(date_con_altre_occorrenze)
    esito: list[DataAlternativa] = []
    scadenza = (
        orologio() + tetto_s
    )  # UNA scadenza per tutte le date: il tetto e dell'insieme, non di ogni data
    oggi = adesso.astimezone(ZoneInfo(fuso)).date()
    for k in (x for d in range(1, giorni + 1) for x in (-d, d)):
        if orologio() > scadenza:
            break
        g = occ.giorno + timedelta(days=k)
        if g in occupate or g < oggi:
            continue
        try:
            ws, we = finestra_assoluta(
                g, fuso, finestra_locale[0], finestra_locale[1], occ.durata_s, occ.modalita
            )
        except FinestraRifiutata:
            continue
        altra = dataclasses.replace(occ, giorno=g, inizio_finestra=ws, fine_finestra=we)
        e = cerca_abituali(altra, risorse_del_giorno(g), adesso, orologio, scadenza=scadenza)
        if e.slot:
            esito.append(DataAlternativa(g, e))
    return esito
