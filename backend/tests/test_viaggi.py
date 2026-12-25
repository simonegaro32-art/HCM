"""Matrice finta dei viaggi (W-HUB-006; DEC-88, DEC-98 p.2-3). Regole pure: nessun DB, nessuna rete."""

from __future__ import annotations

import asyncio
import math
import uuid
from datetime import UTC, datetime, timedelta

import pytest

from hcm_backend import integrazioni, viaggi
from hcm_backend.viaggi import DatiNonDisponibili, Estremi, Punto, TempiNoti, Tratta
from tests.slot_ambiente import FUSO, GIORNO, PUNTO_CASA, PUNTO_SEDE, locale

MEZZOGIORNO = locale(GIORNO, 12)
PUNTA = locale(GIORNO, 8)


def test_distanza_e_minuti_per_eccesso_con_asimmetria() -> None:
    km = viaggi.distanza_km(PUNTO_SEDE, PUNTO_CASA)
    assert 4.0 < km < 4.3
    base = math.ceil(2 * km)
    assert viaggi.minuti(PUNTO_SEDE, PUNTO_CASA, MEZZOGIORNO, FUSO) == base + 1  # nel verso `a < b`
    assert viaggi.minuti(PUNTO_CASA, PUNTO_SEDE, MEZZOGIORNO, FUSO) == base  # verso opposto: asimmetrica
    assert viaggi.minuti(PUNTO_SEDE, PUNTO_SEDE, MEZZOGIORNO, FUSO) == 0  # stesso punto: nessun viaggio


def test_deterministica_e_intera() -> None:
    a = [viaggi.minuti(PUNTO_SEDE, PUNTO_CASA, MEZZOGIORNO, FUSO) for _ in range(3)]
    assert len(set(a)) == 1 and isinstance(a[0], int)


@pytest.mark.parametrize(
    ("ora", "punta"),
    [(6, False), (7, True), (8, True), (9, False), (16, False), (17, True), (18, True), (19, False)],
)
def test_fasce_di_punta_nell_ora_locale_estremo_finale_escluso(ora: int, punta: bool) -> None:
    base = viaggi.minuti(PUNTO_SEDE, PUNTO_CASA, MEZZOGIORNO, FUSO)
    atteso = -(-base * 12 // 10) if punta else base
    assert viaggi.minuti(PUNTO_SEDE, PUNTO_CASA, locale(GIORNO, ora), FUSO) == atteso
    assert viaggi.in_punta(locale(GIORNO, ora), FUSO) is punta
    assert viaggi.minuti(PUNTO_SEDE, PUNTO_CASA, locale(GIORNO, 12), FUSO) == base  # controllo positivo


def test_la_fascia_e_locale_non_utc() -> None:
    # 07:30 UTC sono le 09:30 a Roma d'estate: fuori punta; 05:30 UTC sono le 07:30 locali: in punta
    assert not viaggi.in_punta(datetime(2031, 6, 3, 7, 30, tzinfo=UTC), FUSO)
    assert viaggi.in_punta(datetime(2031, 6, 3, 5, 30, tzinfo=UTC), FUSO)


def test_coordinate_assenti_mai_zero() -> None:
    for a, b in ((None, PUNTO_CASA), (PUNTO_SEDE, None), (None, None)):
        with pytest.raises(DatiNonDisponibili):
            viaggi.minuti(a, b, MEZZOGIORNO, FUSO)
    assert viaggi.minuti(PUNTO_SEDE, PUNTO_CASA, MEZZOGIORNO, FUSO) > 0  # controllo positivo
    assert viaggi.DATA_UNAVAILABLE == "DATA_UNAVAILABLE"


def test_punto_fuori_intervallo_rifiutato() -> None:
    with pytest.raises(ValueError):
        Punto(181, 0)
    with pytest.raises(ValueError):
        Punto(0, -91)


def _chiave(t: Tratta) -> tuple[str, str, datetime]:
    return str(t.da), str(t.a), t.partenza


def _noti(
    stime: dict[Tratta, int], confermati: dict[tuple[Punto, Punto, Estremi, datetime], int] | None = None
) -> TempiNoti:
    return TempiNoti(FUSO, _chiave, {_chiave(t): m for t, m in stime.items()}, confermati or {})


V1, V2 = uuid.UUID(int=1), uuid.UUID(int=2)


def test_una_stima_vale_per_direzione_e_ora_locale_di_partenza() -> None:
    dieci = locale(GIORNO, 10)
    t = _noti({Tratta(PUNTO_SEDE, PUNTO_CASA, dieci): 12})
    assert viaggi.ora_di_partenza(locale(GIORNO, 10, 59), FUSO) == dieci
    assert t.partendo(PUNTO_SEDE, PUNTO_CASA, locale(GIORNO, 10, 59), (None, V1)) == 12
    for a, b, quando in (
        (PUNTO_CASA, PUNTO_SEDE, dieci),  # il verso opposto
        (PUNTO_SEDE, PUNTO_CASA, locale(GIORNO, 11)),  # un'altra ora
        (PUNTO_SEDE, None, dieci),
    ):
        with pytest.raises(DatiNonDisponibili):
            t.partendo(a, b, quando, (None, V1))
    assert t.partendo(PUNTO_SEDE, PUNTO_SEDE, locale(GIORNO, 11), (None, V1)) == 0  # nessuno spostamento


def test_per_un_arrivo_si_usa_l_ora_in_cui_si_parte_se_il_viaggio_e_piu_lungo() -> None:
    # arrivo alle 9:05, viaggio di 20 minuti: si parte alle 8, quando ce ne vogliono 30
    t = _noti(
        {
            Tratta(PUNTO_SEDE, PUNTO_CASA, locale(GIORNO, 9)): 20,
            Tratta(PUNTO_SEDE, PUNTO_CASA, locale(GIORNO, 8)): 30,
        }
    )
    assert t.arrivando(PUNTO_SEDE, PUNTO_CASA, locale(GIORNO, 9, 5), (None, V1)) == 30
    assert t.arrivando(PUNTO_SEDE, PUNTO_CASA, locale(GIORNO, 9, 40), (None, V1)) == 20


def test_i_minuti_di_un_giro_confermato_valgono_solo_per_la_stessa_tratta() -> None:
    quando = locale(GIORNO, 10, 30)
    t = _noti(
        {Tratta(PUNTO_SEDE, PUNTO_CASA, locale(GIORNO, 10)): 12},
        {(PUNTO_SEDE, PUNTO_CASA, (None, V1), quando): 9},
    )
    assert t.arrivando(PUNTO_SEDE, PUNTO_CASA, quando, (None, V1)) == 9
    assert t.arrivando(PUNTO_SEDE, PUNTO_CASA, quando, (None, V2)) == 12  # un'altra visita: stima valida
    assert t.arrivando(PUNTO_SEDE, PUNTO_CASA, quando + timedelta(minutes=15), (None, V1)) == 12


def test_la_raccolta_segna_ogni_tratta_mancante_e_ferma_chi_scrive() -> None:
    with viaggi.raccolta() as r:
        t = _noti({})
        viaggi.esigi_completi()  # finora non manca nulla
        assert t.partendo(PUNTO_SEDE, PUNTO_CASA, MEZZOGIORNO, (None, V1)) == 0
        assert t.partendo(PUNTO_CASA, PUNTO_SEDE, MEZZOGIORNO, (V1, None)) == 0
        with pytest.raises(viaggi.StimeMancanti):
            viaggi.esigi_completi()
        with pytest.raises(DatiNonDisponibili):  # le coordinate assenti non si possono chiedere
            t.partendo(None, PUNTO_CASA, MEZZOGIORNO, (None, V1))
    assert r.mancanti == {
        Tratta(PUNTO_SEDE, PUNTO_CASA, MEZZOGIORNO),
        Tratta(PUNTO_CASA, PUNTO_SEDE, MEZZOGIORNO),
    }
    viaggi.esigi_completi()  # fuori dalla raccolta non c'e nulla da fermare
    with pytest.raises(DatiNonDisponibili):
        _noti({}).partendo(PUNTO_SEDE, PUNTO_CASA, MEZZOGIORNO, (None, V1))


def test_provider_finto_dietro_l_adattatore_stesso_risultato() -> None:
    adattatore = integrazioni.Adattatore("routes_finto", viaggi.MatriceFinta())
    corpo = {
        "fuso": FUSO,
        "tratte": [
            {"da": [a.x, a.y], "a": [b.x, b.y], "partenza": PUNTA.isoformat()}
            for a, b in ((PUNTO_SEDE, PUNTO_CASA), (PUNTO_CASA, PUNTO_SEDE))
        ],
    }
    r = asyncio.run(adattatore.chiama("stime", corpo, unita=2))
    assert [x["secondi"] for x in r["tratte"]] == [
        60 * viaggi.minuti(PUNTO_SEDE, PUNTO_CASA, PUNTA, FUSO),
        60 * viaggi.minuti(PUNTO_CASA, PUNTO_SEDE, PUNTA, FUSO),
    ]
    assert all(4000 < x["metri"] < 4300 for x in r["tratte"])
    with pytest.raises(integrazioni.ErroreProvider):
        asyncio.run(viaggi.MatriceFinta().esegui("viaggio", corpo))
