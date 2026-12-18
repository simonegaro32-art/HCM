"""Matrice finta dei viaggi (W-HUB-006; DEC-88, DEC-98 p.2-3). Regole pure: nessun DB, nessuna rete."""


from __future__ import annotations

import asyncio
import math
from datetime import UTC, datetime

import pytest

from hcm_backend import integrazioni, viaggi
from hcm_backend.viaggi import DatiNonDisponibili, Punto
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
        assert viaggi.minuti_o_nessuno(a, b, MEZZOGIORNO, FUSO) is None
    assert viaggi.minuti_o_nessuno(PUNTO_SEDE, PUNTO_CASA, MEZZOGIORNO, FUSO) not in (
        None,
        0,
    )  # controllo positivo
    assert viaggi.DATA_UNAVAILABLE == "DATA_UNAVAILABLE"


def test_punto_fuori_intervallo_rifiutato() -> None:
    with pytest.raises(ValueError):
        Punto(181, 0)
    with pytest.raises(ValueError):
        Punto(0, -91)


def test_provider_finto_dietro_l_adattatore_stesso_risultato_e_dati_assenti() -> None:
    adattatore = integrazioni.Adattatore("routes_finto", viaggi.MatriceFinta())
    atteso = viaggi.minuti(PUNTO_SEDE, PUNTO_CASA, PUNTA, FUSO)

    async def prova() -> tuple[int | None, int | None, int | None]:
        ok = await viaggi.minuti_da_adattatore(adattatore, PUNTO_SEDE, PUNTO_CASA, PUNTA, FUSO)
        senza = await viaggi.minuti_da_adattatore(adattatore, None, PUNTO_CASA, PUNTA, FUSO)
        # il provider rifiuta il dato assente anche se lo si chiama direttamente: nessuno zero
        try:
            await viaggi.MatriceFinta().esegui(
                "viaggio", {"da": None, "a": [12.0, 42.0], "riferimento": PUNTA.isoformat(), "fuso": FUSO}
            )
            diretto: int | None = 0
        except integrazioni.ErroreProvider:
            diretto = None
        return ok, senza, diretto

    ok, senza, diretto = asyncio.run(prova())
    assert ok == atteso and senza is None and diretto is None
