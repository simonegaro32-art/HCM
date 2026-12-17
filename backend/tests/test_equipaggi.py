"""Equipaggi dinamici e stabilita del mezzo, regole pure (W-VEH-003, W-VEH-004; REQ-VEH-003, CA-VEH-003-01,
REQ-VEH-004, CA-VEH-004-01, TV-VEH-003, TV-VEH-004; BR-VEH-002/003, BR-TIM-004, SC-03-04, MAT-009; D16).
Dati sintetici."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest

from hcm_backend.equipaggi import (
    TOLLERANZA_ARRIVI,
    Blocco,
    CambioMezzo,
    Presenza,
    VisitaCongiunta,
    valuta_cambio,
    verifica_blocchi,
    verifica_turno,
    verifica_visita_congiunta,
)

T0 = datetime(2031, 3, 3, 8, 0, tzinfo=UTC)
SEDE, DOMICILIO, ALTRO = uuid.UUID(int=1), uuid.UUID(int=2), uuid.UUID(int=3)
M1, M2, M3 = uuid.UUID(int=11), uuid.UUID(int=12), uuid.UUID(int=13)
INF, FIS = uuid.UUID(int=21), uuid.UUID(int=22)  # due professionisti
B1, B2, B3 = uuid.UUID(int=31), uuid.UUID(int=32), uuid.UUID(int=33)
VISITA = uuid.UUID(int=41)


def h(ore: float) -> datetime:
    return T0 + timedelta(hours=ore)


def blocco(
    i: uuid.UUID,
    veicolo: uuid.UUID,
    *persone: uuid.UUID,
    da: float = 0,
    a: float = 3,
    parte: uuid.UUID = SEDE,
    rientra: uuid.UUID = SEDE,
) -> Blocco:
    return Blocco(i, SEDE, veicolo, frozenset(persone), h(da), h(a), parte, rientra)


def visita(*presenze: Presenza, inizio: float = 1, fine: float = 2) -> VisitaCongiunta:
    return VisitaCongiunta(VISITA, h(inizio), h(fine), frozenset({INF, FIS}), presenze)


def test_ca_equipaggio_comune_valido() -> None:
    b = blocco(B1, M1, INF, FIS)
    esito = verifica_visita_congiunta(visita(Presenza(INF, B1, h(0.75)), Presenza(FIS, B1, h(0.75))), [b])
    assert esito.valida and esito.modalita == "equipaggio_comune"
    assert verifica_blocchi([b]) == []  # un blocco a due occupa il mezzo una volta


def test_ca_due_mezzi_sincronizzati_contemporaneita_entro_d16() -> None:
    blocchi = [blocco(B1, M1, INF), blocco(B2, M2, FIS)]
    ok = visita(Presenza(INF, B1, h(0.75)), Presenza(FIS, B2, h(0.75) + TOLLERANZA_ARRIVI))
    esito = verifica_visita_congiunta(ok, blocchi)
    assert esito.valida and esito.modalita == "mezzi_sincronizzati"
    tardi = visita(
        Presenza(INF, B1, h(0.5)), Presenza(FIS, B2, h(0.5) + TOLLERANZA_ARRIVI + timedelta(minutes=1))
    )
    assert verifica_visita_congiunta(tardi, blocchi).codici == ("non_sincronizzati",)


def test_ca_contemporaneita_presenza_per_tutta_la_visita() -> None:
    blocchi = [blocco(B1, M1, INF), blocco(B2, M2, FIS, a=1.5)]  # il secondo riparte a meta visita
    v = visita(Presenza(INF, B1, h(0.9)), Presenza(FIS, B2, h(0.9)))
    assert verifica_visita_congiunta(v, blocchi).codici == ("professionista_assente",)
    dopo_inizio = visita(Presenza(INF, B1, h(0.9)), Presenza(FIS, B1, h(1.1)))  # arriva a visita iniziata
    assert (
        "professionista_assente" in verifica_visita_congiunta(dopo_inizio, [blocco(B1, M1, INF, FIS)]).codici
    )
    non_a_bordo = visita(Presenza(INF, B1, h(0.9)), Presenza(FIS, B1, h(0.9)))
    assert verifica_visita_congiunta(non_a_bordo, [blocco(B1, M1, INF)]).codici == ("professionista_assente",)
    manca = visita(Presenza(INF, B1, h(0.9)))
    assert verifica_visita_congiunta(manca, [blocco(B1, M1, INF)]).codici == ("professionista_assente",)


def test_ca_ritorno_in_sede_e_nessuna_ricomposizione_fuori_sede() -> None:
    blocchi = [blocco(B1, M1, INF, rientra=ALTRO), blocco(B2, M2, FIS, parte=DOMICILIO)]
    v = visita(Presenza(INF, B1, h(0.9)), Presenza(FIS, B2, h(0.9)))
    assert verifica_visita_congiunta(v, blocchi).codici == (
        "rientro_non_in_sede",
        "ricomposizione_fuori_sede",
    )
    # scambio di equipaggio sul territorio: un blocco che lascia un operatore al domicilio e un altro che lo
    # riprende non sono blocchi validi
    lascia = blocco(B1, M1, INF, FIS, a=1, rientra=DOMICILIO)
    riprende = blocco(B2, M1, INF, da=1, a=3, parte=DOMICILIO)
    assert [x.codice for x in verifica_blocchi([lascia, riprende])] == ["ricomposizione_fuori_sede"] * 2


def test_blocchi_sovrapposti_stessa_persona_o_stesso_mezzo() -> None:
    a = blocco(B1, M1, INF, da=0, a=2)
    b = blocco(B2, M2, INF, da=1, a=3)  # stessa persona su due mezzi
    c = blocco(B3, M1, FIS, da=1.5, a=4)  # stesso mezzo con un'altra persona
    assert [(x.codice, x.blocchi) for x in verifica_blocchi([c, b, a])] == [
        ("sovrapposizione", (B1, B2)),
        ("sovrapposizione", (B1, B3)),
    ]
    assert verifica_blocchi([a, blocco(B2, M1, INF, FIS, da=2, a=3)]) == []  # ricomposto in sede, contiguo


def test_ca_veh_004_cambio_fuori_sede_mai_in_sede_con_approvazione() -> None:
    fuori = CambioMezzo(INF, M1, M2, DOMICILIO, SEDE)
    assert valuta_cambio(fuori, nuovo_disponibile=True, approvato=True) == "non_consentito_fuori_sede"
    in_sede = CambioMezzo(INF, M1, M2, SEDE, SEDE)
    assert valuta_cambio(in_sede, nuovo_disponibile=False, approvato=True) == "veicolo_indisponibile"
    assert valuta_cambio(in_sede, nuovo_disponibile=True, approvato=False) == "da_approvare"
    assert valuta_cambio(in_sede, nuovo_disponibile=True, approvato=True) == "confermabile"


def test_stabilita_del_mezzo_nel_turno() -> None:
    giro = [blocco(B1, M1, INF, da=0, a=2), blocco(B2, M1, INF, da=3, a=5), blocco(B3, M2, INF, da=6, a=7)]
    assert verifica_turno(INF, giro, {}) == [(B3, "cambio_non_approvato")]
    assert verifica_turno(INF, giro, {B3: M2}) == []
    assert verifica_turno(INF, giro, {B3: M3}) == [(B3, "cambio_non_approvato")]  # approvato un altro mezzo
    assert verifica_turno(FIS, giro, {}) == []  # non e nel turno
    fuori = [
        blocco(B1, M1, INF, da=0, a=2, rientra=DOMICILIO),
        blocco(B2, M2, INF, da=2, a=4, parte=DOMICILIO),
    ]
    assert verifica_turno(INF, fuori, {B2: M2}) == [(B2, "non_consentito_fuori_sede")]


def test_stesso_blocco_arrivo_unico() -> None:
    insieme = [blocco(B1, M1, INF, FIS)]
    v = visita(Presenza(INF, B1, h(0.75)), Presenza(FIS, B1, h(0.8)))
    esito = verifica_visita_congiunta(v, insieme)
    assert esito.codici == ("non_sincronizzati",) and esito.modalita == "equipaggio_comune"


def test_valori_non_validi() -> None:
    with pytest.raises(ValueError, match="vuoto"):
        blocco(B1, M1, INF, da=1, a=1)
    with pytest.raises(ValueError, match="equipaggio"):
        blocco(B1, M1)
    with pytest.raises(ValueError, match="due professionisti"):
        VisitaCongiunta(VISITA, h(1), h(2), frozenset({INF}), ())
