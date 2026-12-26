"""Scelta delle uscite con OR-Tools CP-SAT (W-ARC-006, W-OPT-003; REQ-ARC-006; HCM-06 MAT-007...009, MAT-014, MAT-015;
DEC-125, DEC-126; DoR M07 §6). Unico modulo che conosce il solver; licenza Apache-2.0, nessun servizio esterno.

Le variabili sono le `Forma` di `uscite.py`: quali fare, con quali operatori e con quale mezzo. Vincoli duri: ogni visita al
piu una volta; ogni posto di ogni visita coperto da un operatore diverso con la qualifica, e nessuno a bordo senza un
posto; almeno chi guida; nessun operatore e nessun mezzo in due uscite sovrapposte; un solo mezzo per giorno e per turno di ogni operatore.

Obiettivi lessicografici risolti UNO PER VOLTA, fissando il valore trovato prima di passare al successivo: urgenti
servite, visite servite, costo, continuita; per ultimo l'orario piu presto, solo per scegliere sempre la stessa fra
soluzioni pari. Con visite ricorrenti (CON-04, DEC-134), trovato il costo minimo si cerca la massima continuita delle sole
ricorrenti fra le soluzioni che costano al piu `tolleranza` in piu, e fra quelle di nuovo la meno cara. Mai un punteggio unico con pesi, che potrebbe scambiare una visita con dei minuti di strada.

Un solo thread e seme fisso: stessi dati e tempo sufficiente danno la stessa soluzione.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import math
import uuid
from collections import defaultdict
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime

from ortools.sat.python import cp_model

from hcm_backend import slot
from hcm_backend.idoneita import puo_guidare, qualifiche_attive
from hcm_backend.uscite import Forma, Usati, Uscita, turni_di

SEME = 7
THREAD = 1
# oltre, il modello costa piu di quanto rende: decide la ricerca locale (PROVVISORIO, TBD-26)
LETTERALI_MASSIMI = 150_000


class ErroreSolutore(Exception):
    """Il modello non e valido o il solver si e guastato: difetto tecnico, mai «impossibile»."""


@dataclass(frozen=True)
class Scelta:
    uscite: tuple[Uscita, ...]
    ottima: bool  # tutti gli obiettivi dimostrati sulle forme date
    costo_minimo: int | None = None  # se dimostrato: il riferimento della tolleranza


def dimensione(forme: Sequence[Forma]) -> int:
    return sum(1 if f.basi else (len(f.nuove) + 1) * len(f.operatori) + len(f.mezzi) for f in forme)


def scegli(
    forme: Sequence[Forma],
    occorrenze: Sequence[slot.Occorrenza],
    r: slot.Risorse,
    usati: Usati,
    residuo: Callable[[], float],
    avvio: Sequence[Uscita] = (),
    tolleranza: int = 0,
) -> Scelta | None:
    """La migliore combinazione di `forme`, partendo dalla soluzione `avvio`. `usati` = i mezzi con cui ogni
    operatore e gia fuori, per giorno e turno; `residuo` = secondi
    ancora disponibili; `tolleranza` = quanto si puo spendere in tutto per la continuita delle visite ricorrenti. None se il
    tempo finisce prima di trovarne una."""
    if not forme:
        return Scelta((), True)
    m = cp_model.CpModel()
    occ = {o.id: o for o in occorrenze}
    per_id = {o.id: o for o in r.operatori}
    indice = {x.id: n for n, x in enumerate(r.mezzi)}
    zero = min(f.percorso.partenza for f in forme)

    def secondo(t: datetime) -> int:
        return int((t - zero).total_seconds())

    def gia(o: uuid.UUID, g: date) -> list[int]:
        # -1: un mezzo che la sede non ha piu; quell'operatore non puo uscire con un altro
        return [indice.get(v, -1) for v in usati.get((o, g), ())]

    fa: list[cp_model.IntVar] = []
    a: dict[tuple[int, uuid.UUID], cp_model.IntVar] = {}
    w: dict[tuple[int, uuid.UUID], cp_model.IntVar] = {}
    per_occ: dict[uuid.UUID, list[cp_model.IntVar]] = defaultdict(list)
    del_mezzo: dict[uuid.UUID, list[cp_model.IntervalVar]] = defaultdict(list)
    dell_operatore: dict[uuid.UUID, list[cp_model.IntervalVar]] = defaultdict(list)
    mezzo_di: dict[tuple[uuid.UUID, date], cp_model.IntVar] = {}

    def guida(o: uuid.UUID) -> bool:
        return puo_guidare(per_id[o].profilo, per_id[o].autorizzato_guida)

    for k, f in enumerate(forme):
        z = m.new_bool_var(f"z{k}")
        fa.append(z)
        for x in f.nuove:
            per_occ[x.occorrenza].append(z)
        inizio, fine = secondo(f.percorso.partenza), secondo(f.percorso.rientro)
        turni = {
            o: turni_di(per_id[o], f.percorso.partenza, f.percorso.rientro, r.sede.fuso) for o in f.operatori
        }
        # chi ha gia usato due mezzi nel giorno (cambio approvato a mano) non si propone da solo
        operatori = [o for o in f.operatori if all(len(gia(o, g)) <= 1 for g in turni[o])]
        for v in f.mezzi:
            w[k, v] = z if len(f.mezzi) == 1 else m.new_bool_var(f"w{k}_{indice[v]}")
            del_mezzo[v].append(
                m.new_optional_fixed_size_interval_var(inizio, fine - inizio, w[k, v], f"v{k}")
            )
        if len(f.mezzi) > 1:
            m.add_exactly_one([w[k, v] for v in f.mezzi] + [z.negated()])
        if f.basi and len(operatori) < f.persone:
            m.add(z == 0)
            continue
        for o in operatori:
            a[k, o] = z if f.basi else m.new_bool_var(f"a{k}_{o.int}")
            dell_operatore[o].append(
                m.new_optional_fixed_size_interval_var(inizio, fine - inizio, a[k, o], f"o{k}")
            )
            for g in turni[o]:
                if (o, g) not in mezzo_di:
                    fisso = gia(o, g)
                    estremi = (fisso[0], fisso[0]) if fisso else (0, len(indice) - 1)
                    mezzo_di[o, g] = m.new_int_var(*estremi, f"m{o.int}")
                m.add(mezzo_di[o, g] == sum(indice[v] * w[k, v] for v in f.mezzi)).only_enforce_if(a[k, o])
        if f.basi:
            continue
        m.add(sum(a[k, o] for o in operatori) == f.persone * z)
        m.add(sum(a[k, o] for o in operatori if guida(o)) >= z)
        for n, x in enumerate(f.nuove):
            _copertura(m, k, n, occ[x.occorrenza], operatori, per_id, a, z)
    for zs in per_occ.values():
        m.add_at_most_one(zs)
    for intervalli in (*del_mezzo.values(), *dell_operatore.values()):
        m.add_no_overlap(intervalli)

    coppie = list(zip(fa, forme, strict=True))
    urgenti = sum(z * sum(occ[x.occorrenza].urgente for x in f.nuove) for z, f in coppie)
    servite = sum(z * len(f.nuove) for z, f in coppie)
    costo = sum(z * f.costo for z, f in coppie)
    preferenze = {(k, o): sum(o in occ[x.occorrenza].preferiti for x in forme[k].nuove) for k, o in a}
    # l'orario in quarti d'ora dalla prima partenza possibile sceglie solo fra soluzioni pari. Pesa meno di UN punto di
    # continuita anche nel caso peggiore (`tardi`), quindi non lo scambia mai: MAT-015 ammette solo pesi cosi
    quarti = [sum(secondo(x.inizio) // 900 for x in f.nuove) for f in forme]
    tardi = sum(
        max((secondo(x.inizio) // 900 for f in forme for x in f.nuove if x.occorrenza == i), default=0)
        for i in occ
    )
    pari = sum(z * q for z, q in zip(fa, quarti, strict=True)) - sum(
        v * preferenze[k, o] * (tardi + 1) for (k, o), v in a.items() if preferenze[k, o]
    )
    u0, n0 = (
        sum(occ[x.occorrenza].urgente for u in avvio for x in u.nuove),
        sum(len(u.nuove) for u in avvio),
    )
    abituali = sum(
        v * n
        for (k, o), v in a.items()
        if (n := sum(o in occ[x.occorrenza].preferiti for x in forme[k].nuove if occ[x.occorrenza].serie))
    )
    livelli: list[tuple[cp_model.LinearExprT, bool, int]] = []
    if any(o.urgente for o in occorrenze):
        livelli.append((-urgenti, u0 == sum(o.urgente for o in occorrenze), -u0))
    # se la soluzione rapida serve gia tutte le visite non c'e niente da dimostrare: di piu non si puo
    livelli += [(-servite, n0 == len(occ), -n0), (costo, False, 0)]
    primo_costo = len(livelli) - 1
    if tolleranza and not isinstance(abituali, int):
        livelli += [(-abituali, False, 0), (costo, False, 0)]
    else:
        tolleranza = 0
    livelli.append((pari, False, 0))
    _suggerisci(m, forme, avvio, fa, a, w)
    if residuo() <= 0:
        return None
    if n0 == len(occ):
        m.add(costo >= _costo_minimo(forme, occ))
    s = _solver()
    trovata: tuple[Uscita, ...] | None = None
    minimo: int | None = None
    for n, (obiettivo, noto, valore) in enumerate(livelli):
        if noto:
            m.add(obiettivo == valore)
            continue
        tempo = residuo()
        if tempo <= 0:
            break
        s.parameters.max_time_in_seconds = tempo
        m.minimize(obiettivo)
        stato = s.solve(m)
        if stato == cp_model.UNKNOWN:
            break
        if stato not in (cp_model.OPTIMAL, cp_model.FEASIBLE):  # il piano vuoto e sempre valido
            raise ErroreSolutore(s.status_name(stato))
        trovata = _leggi(forme, per_id, a, w, fa, occ, s)
        if stato == cp_model.FEASIBLE:
            break
        trovato = round(s.objective_value)
        if n == primo_costo:
            minimo = trovato
            m.add(obiettivo <= trovato + tolleranza)
        else:
            m.add(obiettivo == trovato)
        m.clear_hints()  # type: ignore[no-untyped-call]
        for var in {y.index: y for y in (*fa, *a.values(), *w.values())}.values():
            m.add_hint(var, s.value(var))
    else:
        return Scelta(trovata or (), True, minimo)
    return None if trovata is None else Scelta(trovata, False, minimo)


def _solver() -> cp_model.CpSolver:
    s = cp_model.CpSolver()
    s.parameters.random_seed = SEME
    s.parameters.num_workers = THREAD
    # niente preparazione del modello: costa piu della ricerca, e alleggerirla con `cp_model_probing_level = 0` fa
    # dichiarare INFEASIBLE modelli risolvibili (OR-Tools 9.15; `test_motore_oracolo`, semi 5442, 6750 e 7767)
    s.parameters.cp_model_presolve = False
    s.parameters.symmetry_level = 0
    return s


def _costo_minimo(forme: Sequence[Forma], occ: Mapping[uuid.UUID, slot.Occorrenza]) -> int:
    """Il costo per servire tutte le visite se persone e mezzi non finissero mai: nessuna soluzione vera costa meno. E un
    problema piccolo, e spesso basta a dimostrare che la soluzione rapida e gia la migliore."""
    m = cp_model.CpModel()
    z = [m.new_bool_var(f"z{k}") for k in range(len(forme))]
    for i in occ:
        m.add_exactly_one([z[k] for k, f in enumerate(forme) if any(x.occorrenza == i for x in f.nuove)])
    m.minimize(sum(v * f.costo for v, f in zip(z, forme, strict=True)))
    s = _solver()
    s.parameters.max_deterministic_time = 0.2
    if s.solve(m) not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return sum(min(0, f.costo) for f in forme)
    return math.floor(s.best_objective_bound)


def _suggerisci(
    m: cp_model.CpModel,
    forme: Sequence[Forma],
    avvio: Sequence[Uscita],
    fa: Sequence[cp_model.IntVar],
    a: Mapping[tuple[int, uuid.UUID], cp_model.IntVar],
    w: Mapping[tuple[int, uuid.UUID], cp_model.IntVar],
) -> None:
    """La soluzione rapida come punto di partenza: solo un suggerimento, il solver la ricontrolla."""
    note = {(u.nuove, tuple(g.id for g in u.basi)): u for u in avvio}
    valori: dict[int, tuple[cp_model.IntVar, bool]] = {}
    scelte = [note.get((f.nuove, tuple(g.id for g in f.basi))) for f in forme]
    for (k, o), v in a.items():
        u = scelte[k]
        valori[v.index] = (v, u is not None and o in u.equipaggio)
    for (k, x), v in w.items():
        u = scelte[k]
        valori[v.index] = (v, u is not None and u.veicolo == x)
    for z, u in zip(fa, scelte, strict=True):
        valori[z.index] = (z, u is not None)
    for v, si in valori.values():
        m.add_hint(v, si)


def _copertura(
    m: cp_model.CpModel,
    k: int,
    n: int,
    occ: slot.Occorrenza,
    operatori: Sequence[uuid.UUID],
    per_id: Mapping[uuid.UUID, slot.OperatoreDati],
    a: Mapping[tuple[int, uuid.UUID], cp_model.IntVar],
    z: cp_model.IntVar,
) -> None:
    """MAT-007: ogni operatore a bordo copre esattamente un posto della visita, con una qualifica che ha."""
    ruoli = {x.qualification_id: x.count for x in occ.requisiti}
    if len(ruoli) == 1:
        return  # tutti quelli della forma hanno la qualifica e sono tanti quanti i posti
    posti_di: dict[uuid.UUID, list[cp_model.IntVar]] = defaultdict(list)
    for o in operatori:
        sue = [q for q in ruoli if q in qualifiche_attive(per_id[o].profilo, occ.giorno)]
        p = [m.new_bool_var(f"p{k}_{n}_{o.int}_{i}") for i in range(len(sue))]
        m.add(sum(p) == a[k, o])
        for q, v in zip(sue, p, strict=True):
            posti_di[q].append(v)
    for q, quanti in ruoli.items():
        m.add(sum(posti_di[q]) == quanti * z)


def _leggi(
    forme: Sequence[Forma],
    per_id: Mapping[uuid.UUID, slot.OperatoreDati],
    a: Mapping[tuple[int, uuid.UUID], cp_model.IntVar],
    w: Mapping[tuple[int, uuid.UUID], cp_model.IntVar],
    fa: Sequence[cp_model.IntVar],
    occ: Mapping[uuid.UUID, slot.Occorrenza],
    s: cp_model.CpSolver,
) -> tuple[Uscita, ...]:
    esito = []
    for k, f in enumerate(forme):
        if not s.boolean_value(fa[k]):
            continue
        veicolo = next(v for v in f.mezzi if s.boolean_value(w[k, v]))
        squadra = frozenset(o for o in f.operatori if (k, o) in a and s.boolean_value(a[k, o]))
        if f.basi:
            conducente = f.basi[0].conducente
        else:
            preferiti = {o for x in f.nuove for o in occ[x.occorrenza].preferiti}
            conducente = min(
                (o for o in squadra if puo_guidare(per_id[o].profilo, per_id[o].autorizzato_guida)),
                key=lambda o: (o not in preferiti, o.int),
            )
        esito.append(Uscita(veicolo, squadra, conducente, f.nuove, f.basi, f.percorso, f.costo))
    return tuple(esito)


__all__ = ["ErroreSolutore", "Scelta", "dimensione", "scegli"]
