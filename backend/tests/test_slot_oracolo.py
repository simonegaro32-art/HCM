# ruff: noqa: E501 (testo lungo)
"""L09: oracolo per ENUMERAZIONE del generatore di slot (HCM-14 L09; MAT-017; DEC-94). ~30 istanze piccole a seme
fisso, senza DB. L'oracolo non usa le regole di `slot.py` ne di `fattibilita.py`: enumera ogni orario della griglia,
ogni veicolo e ogni assegnazione operatori-posti con aritmetica di intervalli propria, e dice quali orari sono
ammissibili e a quale costo. Si confrontano gli INSIEMI (orari, costi, minimi) e si verifica che l'equipaggio scelto
sia fra quelli enumerati e che la continuita non superi il massimo enumerato."""

from __future__ import annotations

import itertools
import math
import random
import uuid
from datetime import date, datetime, timedelta
from typing import Literal

import pytest

from hcm_backend import slot, viaggi
from hcm_backend.assegnazione_veicoli import VeicoloCandidato
from hcm_backend.fattibilita import Margine
from hcm_backend.idoneita import ProfiloOperatore, QualificaOperatore, RuoloRichiesto
from hcm_backend.slot import MezzoDati, OperatoreDati, Risorse, SedeDati
from hcm_backend.turni import Segmento
from hcm_backend.viaggi import Punto
from tests.slot_ambiente import ADESSO, FUSO, GIORNO, PUNTO_SEDE, SEDE_ID, OrologioFinto, locale, u

QUAL = (u(1001), u(1002))
SEMI = list(range(30))


def _istanza(seme: int) -> tuple[slot.Occorrenza, Risorse, dict[str, object]]:
    rnd = random.Random(seme)  # noqa: S311 (seme fisso, nessuna crittografia)
    casa = Punto(12.0 + rnd.choice([0.0, 0.02, 0.05, 0.1]), 42.0 + rnd.choice([0.0, 0.01, 0.03]))
    durata = rnd.choice([900, 1800, 2700])
    posti_richiesti = rnd.choice([(1,), (2,), (1, 1)])  # un posto, due posti stessa qualifica, due qualifiche
    if posti_richiesti == (1, 1):
        requisiti = (RuoloRichiesto(QUAL[0], 1), RuoloRichiesto(QUAL[1], 1))
    else:
        requisiti = (RuoloRichiesto(QUAL[0], posti_richiesti[0]),)  # type: ignore[assignment]
    operatori = []
    for i in range(rnd.randint(2, 4)):
        inizio = rnd.choice([7, 8, 9, 10])
        fine = rnd.choice([12, 14, 16, 18])
        segmenti = [Segmento(locale(GIORNO, inizio), locale(GIORNO, fine), "lavoro")]
        if fine - inizio >= 6 and rnd.random() < 0.5:  # pausa interna
            segmenti = [
                Segmento(locale(GIORNO, inizio), locale(GIORNO, inizio + 3), "lavoro"),
                Segmento(locale(GIORNO, inizio + 3), locale(GIORNO, inizio + 4), "pausa"),
                Segmento(locale(GIORNO, inizio + 4), locale(GIORNO, fine), "lavoro"),
            ]
        occ: tuple[tuple[datetime, datetime], ...] = ()
        if rnd.random() < 0.4:
            da = locale(GIORNO, rnd.choice([9, 10, 11, 12]), rnd.choice([0, 30]))
            occ = ((da, da + timedelta(minutes=rnd.choice([30, 60, 90]))),)
        quals = tuple(q for q in QUAL if rnd.random() < 0.7) or (QUAL[0],)
        profilo = ProfiloOperatore(
            u(10 + i), rnd.random() < 0.9, tuple(QualificaOperatore(q, date(2020, 1, 1)) for q in quals)
        )
        operatori.append(OperatoreDati(profilo, rnd.random() < 0.7, True, tuple(segmenti), occ))
    mezzi = []
    for j in range(rnd.randint(1, 2)):
        occ_m: tuple[tuple[datetime, datetime], ...] = ()
        if rnd.random() < 0.4:
            da = locale(GIORNO, rnd.choice([9, 10, 11, 12]), rnd.choice([0, 30]))
            occ_m = ((da, da + timedelta(minutes=rnd.choice([60, 120]))),)
        mezzi.append(
            MezzoDati(
                u(50 + j),
                VeicoloCandidato(
                    f"M{j}", SEDE_ID, rnd.choice(["attivo", "attivo", "attivo", "non_attivo"]), (), occ_m
                ),
            )
        )
    margine = rnd.choice([Margine(False, 0, 0, 0), Margine(True, 10, 5, 20)])
    prep = rnd.choice([0, 0, 10])
    sede = SedeDati(SEDE_ID, FUSO, PUNTO_SEDE, prep, margine, tempi=viaggi.TempiMatrice(FUSO))
    preferiti = frozenset(o.id for o in operatori if rnd.random() < 0.3)
    modalita: Literal["inizio", "servizio"] = rnd.choice(["inizio", "servizio"])
    ws, we = rnd.choice([(8, 12), (9, 14), (7, 18)])
    occ_ = slot.Occorrenza(
        u(1), GIORNO, locale(GIORNO, ws), locale(GIORNO, we), modalita, durata, requisiti, (), casa, preferiti
    )
    return occ_, Risorse(sede, tuple(operatori), tuple(mezzi)), {"posti": posti_richiesti}


def _margine(m: int, mg: Margine) -> int:
    if not mg.abilitato or m == 0:
        return 0
    return min(mg.massimo, max(mg.minimo, math.ceil(m * mg.percentuale / 100)))


def _sovrapposti(a: tuple[datetime, datetime], b: tuple[datetime, datetime]) -> bool:
    return a[0] < b[1] and b[0] < a[1]


def _oracolo(occ: slot.Occorrenza, r: Risorse) -> dict[datetime, tuple[int, int]]:
    """orario -> (costo, massima continuita) per ogni orario ammissibile, per enumerazione."""
    esito: dict[datetime, tuple[int, int]] = {}
    per_posto = [q for ruolo in occ.requisiti for q in [ruolo.qualification_id] * ruolo.count]
    for k in range(
        0, 24 * 60, 15
    ):  # nessun cambio d'ora nel giorno scelto: ora locale -> UTC con offset costante
        t = locale(GIORNO, k // 60, k % 60)
        ora_fine = t + timedelta(seconds=occ.durata_s)
        if t < ADESSO or not (
            (occ.inizio_finestra <= t < occ.fine_finestra)
            if occ.modalita == "inizio"
            else (t >= occ.inizio_finestra and ora_fine <= occ.fine_finestra)
        ):
            continue
        andata = viaggi.minuti(r.sede.coordinate, occ.domicilio, t, FUSO)
        # DEC-122: la stima piu lunga fra l'ora di arrivo e quella in cui si parte davvero
        andata = max(
            andata, viaggi.minuti(r.sede.coordinate, occ.domicilio, t - timedelta(minutes=andata), FUSO)
        )
        ritorno = viaggi.minuti(occ.domicilio, r.sede.coordinate, ora_fine, FUSO)
        partenza = t - timedelta(minutes=andata + _margine(andata, r.sede.margine) + r.sede.preparazione_min)
        rientro = ora_fine + timedelta(minutes=ritorno + _margine(ritorno, r.sede.margine))
        blocco = (partenza, rientro)
        # almeno un mezzo attivo e libero
        if not any(
            m.dati.stato == "attivo" and not any(_sovrapposti(blocco, o) for o in m.dati.occupazioni)
            for m in r.mezzi
        ):
            continue
        liberi = []
        for o in r.operatori:
            if not o.profilo.attivo:
                continue
            nel_turno = any(
                s.tipo == "lavoro" and s.inizio <= partenza and rientro <= s.fine for s in o.segmenti
            )
            if nel_turno and not any(_sovrapposti(blocco, x) for x in o.occupazioni):
                liberi.append(o)
        migliore = -1
        for scelta in itertools.permutations(liberi, len(per_posto)):
            if all(
                q in {x.qualification_id for x in o.profilo.qualifiche}
                for q, o in zip(per_posto, scelta, strict=True)
            ) and any(o.autorizzato_guida for o in scelta):
                migliore = max(migliore, sum(1 for o in scelta if o.id in occ.preferiti))
        if migliore >= 0:
            esito[t] = (andata + ritorno, migliore)
    return esito


@pytest.mark.parametrize("seme", SEMI)
def test_l09_il_generatore_coincide_con_l_enumerazione(seme: int) -> None:
    occ, r, _ = _istanza(seme)
    atteso = _oracolo(occ, r)
    e = slot.cerca(occ, r, ADESSO, OrologioFinto())
    assert len(atteso) <= slot.CONSERVATI  # istanza piccola: nessun taglio a 50
    assert {s.inizio for s in e.slot} == set(atteso)
    assert e.classe == ("FEASIBLE" if atteso else "SEARCH_EXHAUSTED_SUBDOMAIN")
    for s in e.slot:
        costo, massima = atteso[s.inizio]
        assert s.costo == costo
        assert s.continuita <= massima  # l'euristica non supera mai l'ottimo enumerato
        assert len(s.operatori) == len(s.assegnati)
    if atteso:
        assert e.slot[0].costo == min(c for c, _ in atteso.values())  # il primo ha il costo minimo
        assert [s.costo for s in e.slot] == sorted(s.costo for s in e.slot)


def test_l09_le_istanze_non_sono_tutte_vuote_ne_tutte_piene() -> None:
    """Controllo positivo dell'oracolo: un mix di istanze con e senza slot, altrimenti l'uguaglianza sarebbe banale."""
    conteggi = [len(_oracolo(*_istanza(s)[:2])) for s in SEMI]
    assert sum(1 for c in conteggi if c == 0) >= 3 and sum(1 for c in conteggi if c > 0) >= 10
    assert max(conteggi) >= 5 and uuid.UUID(int=1) == u(1)
