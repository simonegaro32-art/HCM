# ruff: noqa: E501 (testo lungo)
"""Oracolo del motore (HCM-14 L09; MAT-007...015, MAT-029; CA-OPT-001-01, CA-OPT-003-01, CA-ARC-018-01; DEC-125, DEC-126).

Istanze minuscole a seme fisso, senza DB. L'oracolo NON usa `motore.py`, `uscite.py`, `solutore.py`, `giri.py` ne
`slot.py` per decidere: prova ogni combinazione di visite servite, orari, raggruppamenti in uscite (anche dentro giri
confermati), squadre e mezzi, con l'aritmetica di `test_giri_oracolo`, e tiene la migliore nell'ordine urgenti, servite,
costo, continuita. Il motore deve dichiarare `OPTIMAL` con le stesse quattro misure; il validatore della conferma deve
accettare il piano."""

from __future__ import annotations

import dataclasses
import itertools
import random
from collections.abc import Iterator
from datetime import datetime, timedelta
from typing import Any

import pytest

from hcm_backend import giri, motore, slot, validatore, viaggi
from hcm_backend.fattibilita import Margine
from hcm_backend.idoneita import RuoloRichiesto
from hcm_backend.slot import Occorrenza, Risorse, SedeDati
from hcm_backend.validatore import CambioProposto
from hcm_backend.viaggi import Punto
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
from tests.test_giri_oracolo import Tappa, _copre, _dalla_sede, _percorri

# in piu, tre casi in cui un parametro del solver lo faceva sbagliare (`solutore._solver`)
SEMI = [*range(80), 5442, 6750, 7767]
DUE_GIRI = 100_000  # da qui in su la stessa squadra ha due giri confermati
SEMI += range(DUE_GIRI, DUE_GIRI + 40)
Uso = tuple[datetime, datetime, frozenset[Any], Any]  # partenza, rientro, squadra, mezzo


def _istanza(seme: int) -> tuple[list[Occorrenza], Risorse]:
    rnd = random.Random(seme)  # noqa: S311 (seme fisso, nessuna crittografia)

    def casa() -> Punto:
        return Punto(12.0 + rnd.choice([0.0, 0.02, 0.05]), 42.0 + rnd.choice([0.01, 0.04]))

    s = SedeDati(
        SEDE_ID, FUSO, PUNTO_SEDE, rnd.choice([0, 10]), rnd.choice([Margine(False, 0, 0, 0), Margine(True, 10, 5, 20)]),
        rnd.choice([30, 60]), viaggi.TempiMatrice(FUSO),
    )  # fmt: skip
    quali = [(Q1,), (Q1, Q2), rnd.choice([(Q1,), (Q2,)])]
    ops = tuple(
        operatore(
            10 + i, q, turno(GIORNO, rnd.choice([8, 9]), rnd.choice([12, 14])), guida=rnd.random() < 0.8
        )
        for i, q in enumerate(quali)
    )
    r = Risorse(s, ops, tuple(mezzo(50 + i, "AB"[i]) for i in range(rnd.choice([1, 2, 2]))))
    if rnd.random() < 0.6 and ops[0].autorizzato_guida:
        f = giri.Fermata(u(700), locale(GIORNO, 10), 1800, casa(), u(701), u(702))
        _, da, a, _ = _percorri([(f.inizio, f.fine, f.domicilio)], 1, s)  # type: ignore[list-item]
        r = slot.con_occupazioni(r, u(50), {u(10)}, [(da, a)])
        g = giri.GiroAttivo(u(703), u(50), frozenset({u(10)}), u(10), (f,), da, a)
        r = dataclasses.replace(r, giri=(g,))
        if seme >= DUE_GIRI:
            f = giri.Fermata(u(710), locale(GIORNO, 11, 30), 1800, casa(), u(711), u(712))
            _, da, a, _ = _percorri([(f.inizio, f.fine, f.domicilio)], 1, s)  # type: ignore[list-item]
            r = dataclasses.replace(
                r,
                operatori=(
                    dataclasses.replace(r.operatori[0], segmenti=turno(GIORNO, 8, 16)),
                    *r.operatori[1:],
                ),
            )
            if da >= g.rientro:
                r = slot.con_occupazioni(r, u(50), {u(10)}, [(da, a)])
                r = dataclasses.replace(
                    r, giri=(g, giri.GiroAttivo(u(713), u(50), frozenset({u(10)}), u(10), (f,), da, a))
                )
    occ = []
    for n in range(rnd.choice([2, 2, 3])):
        ora = rnd.choice([9, 10, 11])
        occ.append(
            dataclasses.replace(
                occorrenza(
                    n + 1, da=(ora, rnd.choice([0, 30])), a=(ora + 1, rnd.choice([0, 15])), domicilio=casa(),
                    durata_s=rnd.choice([1200, 1800]),
                    requisiti=rnd.choice([(RuoloRichiesto(Q1, 1),), (RuoloRichiesto(Q1, 1),), (RuoloRichiesto(Q2, 1),), (RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1))]),
                    preferiti=frozenset({u(rnd.choice([10, 11, 12]))}) if rnd.random() < 0.6 else frozenset(),
                ),
                urgente=rnd.random() < 0.3,
            )
        )  # fmt: skip
    return occ, r


def _partizioni(elenco: list[Any]) -> Iterator[list[list[Any]]]:
    if not elenco:
        yield []
        return
    primo, resto = elenco[0], elenco[1:]
    for p in _partizioni(resto):
        yield [[primo], *p]
        for i in range(len(p)):
            yield [*p[:i], [primo, *p[i]], *p[i + 1 :]]


class _Oracolo:
    def __init__(self, occ: list[Occorrenza], r: Risorse) -> None:
        self.occ, self.r, self.memoria = occ, r, dict[Any, list[tuple[int, int, Uso]]]()

    def _copre_posti(self, squadra: tuple[slot.OperatoreDati, ...], o: Occorrenza) -> bool:
        posti = [q.qualification_id for q in o.requisiti for _ in range(q.count)]
        return len(posti) == len(squadra) and any(
            all(any(x.qualification_id == q for x in op.profilo.qualifiche) for op, q in zip(ordine, posti, strict=True))
            for ordine in itertools.permutations(squadra)
        )  # fmt: skip

    def uscita(self, gruppo: tuple[tuple[int, datetime], ...]) -> list[tuple[int, int, Uso]]:
        """(costo, continuita, uso) di ogni modo di servire insieme le visite `gruppo` agli orari dati."""
        if gruppo not in self.memoria:
            self.memoria[gruppo] = list(self._uscita(gruppo))
        return self.memoria[gruppo]

    def _uscita(self, gruppo: tuple[tuple[int, datetime], ...]) -> Iterator[tuple[int, int, Uso]]:
        s = self.r.sede
        visite = [self.occ[i] for i, _ in gruppo]
        nuove: list[Tappa] = [
            (t, t + timedelta(seconds=o.durata_s), o.domicilio)
            for o, (_, t) in zip(visite, gruppo, strict=True)
            if o.domicilio
        ]
        for basi in ((), *((g,) for g in self.r.giri), *([self.r.giri] if len(self.r.giri) == 2 else [])):
            tappe = sorted(
                [*nuove, *((f.inizio, f.fine, f.domicilio) for g in basi for f in g.fermate if f.domicilio)],
                key=lambda x: x[0],
            )
            if len(basi) == 2 and not any(
                basi[0].fermate[0].inizio < x[0] < basi[1].fermate[0].inizio for x in nuove
            ):
                continue
            coppie = list(itertools.pairwise(tappe))
            if any(a[1] > b[0] for a, b in coppie):
                continue
            if any(_dalla_sede(a, b, s) for a, b in coppie if a in nuove or b in nuove):
                continue
            for n in (1, 2):
                for squadra in itertools.combinations(self.r.operatori, n):
                    ids = frozenset(o.id for o in squadra)
                    if basi and ids != basi[0].equipaggio:
                        continue
                    if not all(self._copre_posti(squadra, o) for o in visite):
                        continue
                    if not any(o.autorizzato_guida for o in squadra):
                        continue
                    ok, da, a, costo = _percorri(tappe, n, s)
                    liberi = [g.intervallo for g in basi]
                    if not ok or not all(_copre(o, da, a, liberi) for o in squadra):
                        continue
                    for g in basi:
                        costo -= _percorri([(f.inizio, f.fine, f.domicilio) for f in g.fermate if f.domicilio], n, s)[3]  # fmt: skip
                    continuita = sum(len(ids & o.preferiti) for o in visite)
                    for m in self.r.mezzi:
                        if basi and m.id != basi[0].veicolo:
                            continue
                        if all(a <= x or y <= da for x, y in m.dati.occupazioni if (x, y) not in liberi):
                            yield costo, continuita, (da, a, ids, m.id)

    def _insieme(self, usi: tuple[Uso, ...]) -> bool:
        for (da1, a1, s1, m1), (da2, a2, s2, m2) in itertools.combinations(usi, 2):
            if da1 < a2 and da2 < a1 and (m1 == m2 or s1 & s2):
                return False
            if s1 & s2 and m1 != m2:
                return False  # un solo mezzo al giorno
        return all(m == g.veicolo or not (s & g.equipaggio) for _, _, s, m in usi for g in self.r.giri)

    def migliore(self) -> tuple[int, int, int, int]:
        orari = [
            [None, *(t for k in range(96) if o.inizio_finestra <= (t := locale(GIORNO, k // 4, k % 4 * 15)) < o.fine_finestra)]
            for o in self.occ
        ]  # fmt: skip
        meglio = (0, 0, 0, 0)
        for scelta in itertools.product(*orari):
            servite = [(i, t) for i, t in enumerate(scelta) if t is not None]
            urgenti = sum(self.occ[i].urgente for i, _ in servite)
            if (urgenti, len(servite)) < meglio[:2]:
                continue
            for parti in _partizioni(servite):
                modi = [self.uscita(tuple(sorted(p, key=lambda x: x[1]))) for p in parti]
                for combinazione in itertools.product(*modi):
                    chiave = (
                        urgenti,
                        len(servite),
                        -sum(c for c, _, _ in combinazione),
                        sum(k for _, k, _ in combinazione),
                    )
                    if chiave > meglio and self._insieme(tuple(x for _, _, x in combinazione)):
                        meglio = chiave
        return meglio


def _risolvi(seme: int) -> tuple[list[Occorrenza], Risorse, motore.Soluzione]:
    occ, r = _istanza(seme)
    return occ, r, motore.risolvi(motore.Problema(tuple(occ), r, ADESSO, True), OrologioFinto(), 1000.0)


@pytest.mark.parametrize("seme", SEMI)
def test_il_motore_trova_e_dimostra_l_ottimo_enumerato(seme: int) -> None:
    occ, r, x = _risolvi(seme)
    atteso = _Oracolo(occ, r).migliore()
    trovato = x.piani[0].metriche.chiave if x.piani else (0, 0, 0, 0)
    assert trovato == atteso
    if x.piani:
        assert x.classe == "OPTIMAL"
        per_id = {o.id: o for o in occ}
        cambi = [CambioProposto.da_slot(per_id[s.occorrenza], s) for s in x.piani[0].cambi]
        assert validatore.verifica(cambi, r, ADESSO) == []
        assert {s.occorrenza for s in x.piani[0].cambi} | {k.occorrenza for k in x.scoperte} == set(per_id)
    else:
        assert x.classe == "INFEASIBLE_PROVEN"


def test_le_istanze_provano_davvero_i_casi_difficili() -> None:
    """Controllo positivo: giri con piu visite nuove, giri confermati estesi, visite fuori, urgenti e solver compaiono."""
    esiti = [_risolvi(s) for s in SEMI]
    cambi = [c for _, _, x in esiti for p in x.piani for c in p.cambi]
    assert sum(bool(c.compagne) for c in cambi) > 20
    assert sum(bool(c.blocchi) for c in cambi) > 10
    assert sum(bool(c.compagne and c.blocchi) for c in cambi) >= 2
    assert sum(len(c.blocchi) == 2 for c in cambi) >= 3  # due giri confermati uniti da una visita nuova
    assert sum(len(c.assegnati) == 2 for c in cambi) > 5
    assert sum(bool(x.scoperte and x.piani) for _, _, x in esiti) > 5
    assert sum("cp_sat" in x.metodi for _, _, x in esiti) > 40
    assert any(o.urgente for occ, _, x in esiti for o in occ if x.scoperte)
