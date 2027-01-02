# ruff: noqa: E501 (testo lungo)
"""Costi e durate agli estremi ammessi dentro il motore (MT-22; CA-OPT-001-01, CA-ARC-019-01), senza DB: o si rifiuta l'ingresso, o i conti
restano giusti. Mai una visita che non ci sta data per possibile. Ogni piano si ricontrolla qui con conti scritti a parte."""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta

import pytest
from pydantic import ValidationError

from hcm_backend import motore, validatore
from hcm_backend.fattibilita import Margine
from hcm_backend.motore import Problema, Soluzione
from hcm_backend.richieste import LIMITE_DURATA_S, NuovaRiga
from hcm_backend.slot import Occorrenza, Risorse
from hcm_backend.stime import _valide
from hcm_backend.turni import Segmento
from hcm_backend.validatore import CambioProposto
from hcm_backend.viaggi import Punto, Tempi, Tratta
from tests.slot_ambiente import (
    ADESSO,
    FUSO,
    GIORNO,
    OrologioFinto,
    locale,
    mezzo,
    occorrenza,
    operatore,
    risorse,
    u,
)

TRATTA_MASSIMA_MIN = 24 * 60  # una stima piu lunga di un giorno si scarta (`stime._valide`)
CASA_2 = Punto(12.3, 42.3)


class TempiFissi(Tempi):
    def __init__(self, minuti: int) -> None:
        super().__init__(FUSO)
        self.minuti = minuti

    def _stima(self, t: Tratta) -> int:
        return self.minuti


def _con(r: Risorse, viaggio: int, margine: Margine | None = None, preparazione: int = 0) -> Risorse:
    sede = dataclasses.replace(r.sede, tempi=TempiFissi(viaggio), preparazione_min=preparazione)
    return dataclasses.replace(
        r, sede=sede if margine is None else dataclasses.replace(sede, margine=margine)
    )


def _lungo(giorni: int) -> tuple[Segmento, ...]:
    """Un turno solo di tanti giorni: nessuno lo fa, ma toglie ogni altro limite e lascia soltanto i conti."""
    return (Segmento(locale(GIORNO, 0), locale(GIORNO, 0) + timedelta(days=giorni), "lavoro"),)


def _risolvi(occ: list[Occorrenza], r: Risorse) -> Soluzione:
    return motore.risolvi(Problema(tuple(occ), r, ADESSO, insieme=True), OrologioFinto(), 1000.0)


def _controlla(x: Soluzione, occ: list[Occorrenza], r: Risorse, viaggio: int, fine_turno: datetime) -> int:
    """Quante visite serve, dopo aver ricontrollato i conti senza usare quelli del motore."""
    if not x.piani:
        return 0
    per_id = {o.id: o for o in occ}
    for s in x.piani[0].cambi:
        o = per_id[s.occorrenza]
        assert s.fine - s.inizio == timedelta(seconds=o.durata_s)
        assert o.inizio_finestra <= s.inizio <= o.fine_finestra
        assert s.partenza + timedelta(minutes=viaggio) <= s.inizio
        assert s.fine + timedelta(minutes=viaggio) <= s.rientro <= fine_turno
    assert (
        validatore.verifica(
            [CambioProposto.da_slot(per_id[s.occorrenza], s) for s in x.piani[0].cambi], r, ADESSO
        )
        == []
    )
    return len(x.piani[0].cambi)


def test_mt_22_la_durata_massima_che_ci_sta_e_un_secondo_di_troppo() -> None:
    fine = locale(GIORNO, 18)
    r = _con(risorse((operatore(1),), (mezzo(50, "A"),)), 30)
    # dalle 10:00, con mezz'ora di ritorno, restano sette ore e mezza esatte
    giusta = 7 * 3600 + 1800
    for durata, quante in ((1, 1), (giusta, 1), (giusta + 1, 0), (LIMITE_DURATA_S, 0)):
        occ = [occorrenza(1, da=(10, 0), a=(10, 1), durata_s=durata)]
        x = _risolvi(occ, r)
        assert _controlla(x, occ, r, 30, fine) == quante, durata
        assert quante or x.classe == "INFEASIBLE_PROVEN"


@pytest.mark.parametrize("viaggio", [1, 600, TRATTA_MASSIMA_MIN])
def test_mt_22_visite_di_un_giorno_intero_e_viaggi_di_un_giorno(viaggio: int) -> None:
    """Il giro piu caro possibile: tratte, attese e visite lunghe un giorno. Il costo resta un numero intero esatto."""
    giorni = 12
    fine = locale(GIORNO, 0) + timedelta(days=giorni)
    squadra = tuple(operatore(k, segmenti=_lungo(giorni)) for k in (1, 2))
    r = _con(risorse(squadra, (mezzo(50, "A"), mezzo(51, "B"))), viaggio)
    poi = GIORNO + timedelta(days=5)
    occ = [
        occorrenza(1, giorno=GIORNO + timedelta(days=2), durata_s=LIMITE_DURATA_S),
        occorrenza(2, giorno=poi, durata_s=LIMITE_DURATA_S, domicilio=CASA_2),
    ]
    x = _risolvi(occ, r)
    assert _controlla(x, occ, r, viaggio, fine) == 2
    assert "cp_sat" in x.metodi  # i costi sono passati dal solver
    costo = x.piani[0].metriche.costo
    assert type(costo) is int and 4 * viaggio - viaggio <= costo <= 4 * viaggio + 2 * giorni * 1440


def test_mt_22_un_viaggio_piu_lungo_del_turno_non_diventa_possibile() -> None:
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    for viaggio in (5 * 60, TRATTA_MASSIMA_MIN, 10**9):
        x = _risolvi([occorrenza(1)], _con(r, viaggio))
        assert x.piani == () or not x.piani[0].cambi
        assert x.classe == "INFEASIBLE_PROVEN"


def test_mt_22_margine_e_preparazione_ai_massimi() -> None:
    """Margine al 50 % fino a un'ora e un'ora di preparazione: due ore e mezza prima della visita, due e mezza dopo con 90 minuti di strada."""
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    estremo = _con(r, 90, Margine(True, 50, 30, 60), 60)
    # turno 8-18: preparazione 60 + viaggio 90 + margine 45 = non prima delle 11:15; dopo, 90 + 45 = finita entro le 15:45
    for durata, quante in ((16200, 1), (16201, 0)):
        occ = [occorrenza(1, da=(11, 15), a=(11, 16), durata_s=durata)]
        assert _controlla(_risolvi(occ, estremo), occ, estremo, 90, locale(GIORNO, 18)) == quante
    prima = occorrenza(1, da=(11, 0), a=(11, 14), durata_s=60)
    assert _risolvi([prima], estremo).classe == "INFEASIBLE_PROVEN"


def test_mt_22_fuori_dai_valori_ammessi_si_rifiuta() -> None:
    for durata in (0, -1, -LIMITE_DURATA_S):
        with pytest.raises(ValueError):
            occorrenza(1, durata_s=durata)
    # oltre un giorno non entra: il confine e l'API
    riga = {"service_id": str(u(1)), "requested_date": "2030-01-07", "window": {"start": "09:00", "end": "12:00", "mode": "inizio"}}  # fmt: skip
    assert NuovaRiga.model_validate({**riga, "authorized_duration_s": 86_400}).authorized_duration_s == 86_400
    with pytest.raises(ValidationError, match="authorized_duration_s"):
        NuovaRiga.model_validate({**riga, "authorized_duration_s": 86_401})
    with pytest.raises(ValueError):
        Margine(True, 50, 61, 60)
    with pytest.raises(ValueError):
        Margine(True, 50, 0, 60).minuti(-1)


def test_mt_22_una_stima_fuori_misura_si_scarta() -> None:
    t = Tratta(Punto(12, 42), CASA_2, ADESSO)
    for secondi in (0, -1, 86_401, 2**31, 10**30, 60.5, float("inf"), float("nan"), "60", None):
        assert _valide([t], {"tratte": [{"secondi": secondi, "metri": 1}]}) == [], secondi
    [buona] = _valide([t], {"tratte": [{"secondi": 86_400, "metri": 10**30}]})
    assert (buona.secondi, buona.metri) == (86_400, None)
