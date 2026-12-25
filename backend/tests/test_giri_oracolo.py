# ruff: noqa: E501 (testo lungo)
"""L09 per i giri con piu visite (HCM-14 L09; MAT-012, MAT-013, MAT-017; W-OPT-007, W-OPT-009; DEC-119, DEC-120).

Istanze piccole a seme fisso, senza DB. L'oracolo NON usa `giri.py`, `slot.py` ne `fattibilita.py`: per ogni orario prova
l'uscita separata e l'unione con OGNI sottoinsieme di giri confermati, ricalcola tratte, attese, turni e costi con
aritmetica propria e tiene il minimo. Si confrontano gli insiemi degli orari e i costi; ogni proposta passa poi dal
validatore della conferma."""

from __future__ import annotations

import dataclasses
import itertools
import math
import random
from datetime import datetime, timedelta

import pytest

from hcm_backend import giri, slot, validatore, viaggi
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
    SEDE_ID,
    OrologioFinto,
    locale,
    mezzo,
    occorrenza,
    operatore,
    turno,
    u,
)

SEMI = list(range(60))
MIN = timedelta(minutes=1)
Tappa = tuple[datetime, datetime, Punto]  # inizio, fine, casa


def _margine(m: int, mg: Margine) -> int:
    if not mg.abilitato or m == 0:
        return 0
    return min(mg.massimo, max(mg.minimo, math.ceil(m * mg.percentuale / 100)))


def _strada(a: Punto | None, b: Punto | None, quando: datetime, s: SedeDati) -> tuple[int, int]:
    m = viaggi.minuti(a, b, quando, FUSO)
    return m, m + _margine(m, s.margine)


def _percorri(tappe: list[Tappa], persone: int, s: SedeDati) -> tuple[bool, datetime, datetime, int]:
    """(in orario, partenza, rientro, costo) di sede -> tappe -> sede."""
    prima, ultima = tappe[0], tappe[-1]
    # DEC-122: si sa quando si arriva; vale la stima piu lunga fra l'ora di arrivo e quella in cui si parte
    m, tot = _strada(s.coordinate, prima[2], prima[0], s)
    m, tot = max((m, tot), _strada(s.coordinate, prima[2], prima[0] - m * MIN, s))
    partenza = prima[0] - (tot + s.preparazione_min) * MIN
    costo, ok = m, True
    for (_, fine, casa), (inizio, _, dopo) in itertools.pairwise(tappe):
        m, tot = _strada(casa, dopo, fine, s)
        attesa = (inizio - fine) / MIN - tot
        if attesa < 0:
            ok = False
            attesa = 0
        costo += m + persone * int(attesa + max(0, attesa - 30))
    m, tot = _strada(ultima[2], s.coordinate, ultima[1], s)
    return ok, partenza, ultima[1] + tot * MIN, costo + m


def _dalla_sede(a: Tappa, b: Tappa, s: SedeDati) -> bool:
    if (b[0] - a[1]) / MIN <= s.soglia_rientro_min:
        return False
    return _percorri([a], 1, s)[2] <= _percorri([b], 1, s)[1]


def _copre(o: slot.OperatoreDati, da: datetime, a: datetime, libere: list[tuple[datetime, datetime]]) -> bool:
    nel_turno = any(x.tipo == "lavoro" and x.inizio <= da and a <= x.fine for x in o.segmenti)
    altri = list(o.occupazioni)
    for i in libere:
        altri.remove(i)
    return nel_turno and all(a <= x or y <= da for x, y in altri)


def _istanza(seme: int) -> tuple[Occorrenza, Risorse]:
    rnd = random.Random(seme)  # noqa: S311 (seme fisso, nessuna crittografia)

    def casa() -> Punto:
        return Punto(12.0 + rnd.choice([0.0, 0.03, 0.06, 0.15]), 42.0 + rnd.choice([0.0, 0.01, 0.05]))

    s = SedeDati(
        SEDE_ID, FUSO, PUNTO_SEDE, rnd.choice([0, 10]), rnd.choice([Margine(False, 0, 0, 0), Margine(True, 10, 5, 20)]),
        rnd.choice([0, 30, 60, 120]), viaggi.TempiMatrice(FUSO),
    )  # fmt: skip
    persone = rnd.choice([1, 1, 2])
    pausa = rnd.choice([None, (12, 13)])
    r = Risorse(
        s,
        tuple(
            operatore(10 + i, segmenti=turno(GIORNO, rnd.choice([7, 8]), rnd.choice([15, 18]), pausa=pausa))
            for i in range(3)
        ),
        (mezzo(50, "A"), mezzo(51, "B")),
    )
    attivi: list[giri.GiroAttivo] = []
    n = 100
    for squadra, veicolo in ((range(persone), 50), (range(persone, 3), 51)):
        ids = tuple(u(10 + i) for i in squadra)
        libero_da = locale(GIORNO, 8)
        for _ in range(rnd.choice([0, 1, 2]) if ids else 0):
            fermate = []
            quando = libero_da + timedelta(minutes=rnd.choice([60, 75, 105]))
            for _ in range(rnd.choice([1, 2])):
                n += 1
                f = giri.Fermata(u(n), quando, 1800, casa(), u(3000 + n), u(4000 + n))
                fermate.append(f)
                quando = f.fine + timedelta(minutes=rnd.choice([45, 60]))
            ok, da, a, _ = _percorri([(f.inizio, f.fine, f.domicilio) for f in fermate if f.domicilio], 1, s)
            if not ok or da < libero_da:
                continue
            attivi.append(
                giri.GiroAttivo(u(700 + n), u(veicolo), frozenset(ids), ids[0], tuple(fermate), da, a)
            )
            r = slot.con_occupazioni(r, u(veicolo), ids, [(da, a)])
            libero_da = a
    occ = occorrenza(
        1, domicilio=casa(), da=(8, 0), a=(16, 0), requisiti=(RuoloRichiesto(Q1, persone),), durata_s=rnd.choice([900, 1800, 2700])
    )  # fmt: skip
    return occ, dataclasses.replace(r, giri=tuple(attivi))


def _oracolo(occ: Occorrenza, r: Risorse) -> dict[datetime, tuple[int, bool]]:
    """orario -> (costo minimo, il minimo si ottiene SOLO dentro un giro)."""
    esito: dict[datetime, tuple[int, bool]] = {}
    persone = sum(x.count for x in occ.requisiti)
    assert occ.domicilio is not None
    for k in range(0, 24 * 60, 15):
        t = locale(GIORNO, k // 60, k % 60)
        nuova = (t, t + timedelta(seconds=occ.durata_s), occ.domicilio)
        if not occ.inizio_finestra <= t < occ.fine_finestra:
            continue
        _, da, a, costo = _percorri([nuova], persone, r.sede)
        separata = None
        if (
            sum(_copre(o, da, a, []) for o in r.operatori) >= persone
            and any(all(a <= x or y <= da for x, y in m.dati.occupazioni) for m in r.mezzi)
        ):  # fmt: skip
            separata = costo
        dentro: list[int] = []
        for quanti in (1, 2, 3):
            for basi in itertools.combinations(r.giri, quanti):
                squadre = {(g.veicolo, g.equipaggio, g.conducente) for g in basi}
                if len(squadre) != 1 or len(basi[0].equipaggio) != persone:
                    continue
                per_giro = [[(f.inizio, f.fine, f.domicilio) for f in g.fermate if f.domicilio] for g in basi]
                tappe = sorted([nuova, *itertools.chain(*per_giro)], key=lambda x: x[0])
                if any(x[1] > y[0] for x, y in itertools.pairwise(tappe)):
                    continue
                i = tappe.index(nuova)
                accanto = [*tappe[max(0, i - 1) : i], *tappe[i + 1 : i + 2]]
                if not all(any(x in g for x in accanto) for g in per_giro):
                    continue  # un giro che la visita nuova non tocca non c'e motivo di unirlo
                ok, da, a, costo = _percorri(tappe, persone, r.sede)
                coppie = [(x, y) for x, y in itertools.pairwise(tappe) if nuova in (x, y)]
                if not ok or any(_dalla_sede(x, y, r.sede) for x, y in coppie):
                    continue
                liberi = [g.intervallo for g in basi]
                squadra = [o for o in r.operatori if o.id in basi[0].equipaggio]
                [m] = [m for m in r.mezzi if m.id == basi[0].veicolo]
                altri = [x for x in m.dati.occupazioni if x not in liberi]
                if all(_copre(o, da, a, liberi) for o in squadra) and all(
                    a <= x or y <= da for x, y in altri
                ):
                    dentro.append(costo - sum(_percorri(g, persone, r.sede)[3] for g in per_giro))
        costi = [*dentro, *([] if separata is None else [separata])]
        if costi:
            esito[t] = (min(costi), separata is None or min(costi) < separata)
    return esito


@pytest.mark.parametrize("seme", SEMI)
def test_l09_ogni_orario_ha_il_costo_minimo_enumerato(seme: int) -> None:
    occ, r = _istanza(seme)
    atteso = _oracolo(occ, r)
    trovati = slot.cerca(occ, r, ADESSO, OrologioFinto()).slot
    assert len(atteso) <= slot.CONSERVATI
    assert {s.inizio: (s.costo, bool(s.blocchi)) for s in trovati} == atteso
    for s in trovati:  # e il validatore della conferma e d'accordo
        assert validatore.verifica([CambioProposto.da_slot(occ, s)], r, ADESSO) == []


def test_l09_le_istanze_provano_davvero_i_giri() -> None:
    """Controllo positivo: inserimenti in un giro, unioni di due giri e uscite separate compaiono tutti."""
    blocchi = [len(s.blocchi) for x in SEMI for s in slot.cerca(*_istanza(x), ADESSO, OrologioFinto()).slot]
    assert blocchi.count(0) > 50 and blocchi.count(1) > 50 and blocchi.count(2) >= 3
