# ruff: noqa: E501 (testo lungo)
"""Validatore indipendente delle proposte (W-HUB-006, W-HUB-011; MAT-027). Regole PURE senza DB: una proposta valida
passa; ogni falsificazione produce la violazione con il suo codice fisso. Ogni prova negativa ha il suo positivo."""

from __future__ import annotations

import dataclasses
from datetime import timedelta

from hcm_backend import slot, validatore
from hcm_backend.idoneita import Posto, RuoloRichiesto
from hcm_backend.validatore import CambioProposto
from tests.slot_ambiente import (
    ADESSO,
    GIORNO,
    Q1,
    Q2,
    OrologioFinto,
    locale,
    mezzo,
    occorrenza,
    operatore,
    risorse,
    turno,
    u,
)


def _caso() -> tuple[slot.Occorrenza, slot.Risorse, slot.Slot]:
    o = occorrenza(da=(10, 0), a=(11, 0))
    r = risorse((operatore(1), operatore(2)), (mezzo(50, "A"), mezzo(51, "B")))
    return o, r, slot.cerca(o, r, ADESSO, OrologioFinto()).slot[0]


def _codici(cambi: list[CambioProposto], r: slot.Risorse) -> set[tuple[int, str]]:
    return {(v.occorrenza.int, v.codice) for v in validatore.verifica(cambi, r, ADESSO)}


def test_ogni_slot_generato_e_valido_per_il_validatore() -> None:
    o = occorrenza(da=(8, 0), a=(16, 0))
    r = risorse((operatore(1), operatore(2, (Q2,))), (mezzo(50, "A"),))
    for s in slot.cerca(o, r, ADESSO, OrologioFinto()).slot:
        assert validatore.verifica([CambioProposto.da_slot(o, s)], r, ADESSO) == []
    due = occorrenza(da=(8, 0), a=(16, 0), requisiti=(RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1)))
    for s in slot.cerca(due, r, ADESSO, OrologioFinto()).slot:  # equipaggio comune
        assert validatore.verifica([CambioProposto.da_slot(due, s)], r, ADESSO) == []


def test_blocco_falsificato_e_incoerente() -> None:
    o, r, s = _caso()
    ok = CambioProposto.da_slot(o, s)
    assert _codici([ok], r) == set()  # positivo
    corto = dataclasses.replace(ok, partenza=ok.partenza + timedelta(minutes=5))
    assert _codici([corto], r) == {(1, "blocco_incoerente")}
    breve = dataclasses.replace(ok, rientro=ok.rientro - timedelta(minutes=1))
    assert _codici([breve], r) == {(1, "blocco_incoerente")}


def test_istante_fuori_griglia_fuori_finestra_o_nel_passato() -> None:
    o, r, s = _caso()
    ok = CambioProposto.da_slot(o, s)
    for t in (ok.inizio + timedelta(minutes=1), locale(GIORNO, 11, 0), locale(GIORNO, 9, 45)):
        assert _codici([dataclasses.replace(ok, inizio=t)], r) == {(1, "fuori_finestra")}
    adesso_tardi = ok.inizio + timedelta(minutes=15)
    assert [v.codice for v in validatore.verifica([ok], r, adesso_tardi)] == ["fuori_finestra"]


def test_posti_scoperti_o_operatore_senza_qualifica_o_sconosciuto() -> None:
    o, r, s = _caso()
    ok = CambioProposto.da_slot(o, s)
    senza_posti = dataclasses.replace(ok, assegnati=())
    assert (1, "qualifica_mancante") in _codici([senza_posti], r)
    r2 = risorse((operatore(1, (Q2,)), operatore(2)), (mezzo(50, "A"),))
    sbagliato = dataclasses.replace(ok, assegnati=((Posto(Q1, 0), u(1)),), conducente=u(1))
    assert (1, "qualifica_mancante") in _codici([sbagliato], r2)
    ignoto = dataclasses.replace(ok, assegnati=((Posto(Q1, 0), u(99)),), conducente=u(99))
    assert (1, "qualifica_mancante") in _codici([ignoto], r)
    doppio = dataclasses.replace(ok, assegnati=((Posto(Q1, 0), u(1)), (Posto(Q1, 1), u(1))))
    assert (1, "qualifica_mancante") in _codici([doppio], r)


def test_operatore_fuori_turno_in_pausa_o_gia_occupato() -> None:
    o, _, _ = _caso()
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    s = slot.cerca(o, r, ADESSO, OrologioFinto()).slot[0]
    ok = CambioProposto.da_slot(o, s)
    corto = risorse((operatore(1, segmenti=turno(GIORNO, 12, 18)),), (mezzo(50, "A"),))
    assert _codici([ok], corto) == {(1, "fuori_turno")}
    occupato = risorse((operatore(1, occupazioni=((ok.partenza, ok.rientro),)),), (mezzo(50, "A"),))
    assert _codici([ok], occupato) == {(1, "sovrapposizione")}
    assert _codici([ok], r) == set()  # positivo


def test_guida_mancante_e_conducente_non_in_squadra() -> None:
    o = occorrenza(da=(10, 0), a=(11, 0))
    r = risorse((operatore(1, guida=False), operatore(2)), (mezzo(50, "A"),))
    s = slot.cerca(o, r, ADESSO, OrologioFinto()).slot[0]
    ok = CambioProposto.da_slot(o, s)
    assert s.operatori == {u(2)} and _codici([ok], r) == set()
    solo_che_non_guida = dataclasses.replace(ok, assegnati=((Posto(Q1, 0), u(1)),), conducente=u(1))
    assert _codici([solo_che_non_guida], r) == {(1, "guida_mancante")}
    estraneo = dataclasses.replace(ok, conducente=u(1))
    assert _codici([estraneo], r) == {(1, "guida_mancante")}


def test_veicolo_gia_occupato_o_inesistente() -> None:
    o, r, s = _caso()
    ok = CambioProposto.da_slot(o, s)
    occupato = risorse(
        r.operatori, (mezzo(50, "A", occupazioni=((ok.partenza, ok.rientro),)), mezzo(51, "B"))
    )
    assert _codici([ok], occupato) == {(1, "veicolo_indisponibile")}
    assert _codici([dataclasses.replace(ok, veicolo=u(77))], r) == {(1, "veicolo_indisponibile")}
    assert _codici([dataclasses.replace(ok, veicolo=u(51))], r) == set()  # un altro mezzo libero va bene


def test_coordinate_assenti_dati_non_disponibili() -> None:
    o, r, s = _caso()
    ok = CambioProposto.da_slot(o, s)
    senza = dataclasses.replace(o, domicilio=None)
    assert _codici([dataclasses.replace(ok, occorrenza=senza)], r) == {(1, "dati_non_disponibili")}


def test_due_cambi_della_stessa_proposta_non_si_sovrappongono() -> None:
    r = risorse((operatore(1),), (mezzo(50, "A"), mezzo(51, "B")))
    o1, o2 = occorrenza(1, da=(10, 0), a=(11, 0)), occorrenza(2, da=(10, 0), a=(11, 0))
    s1 = slot.cerca(o1, r, ADESSO, OrologioFinto()).slot[0]
    c1 = CambioProposto.da_slot(o1, s1)
    c2 = CambioProposto.da_slot(
        o2, dataclasses.replace(s1, occorrenza=o2.id)
    )  # stesso istante, stesso operatore e mezzo
    assert _codici([c1, c2], r) == {(1, "sovrapposizione"), (2, "sovrapposizione")}
    larghe = [dataclasses.replace(o, fine_finestra=o.fine_finestra + timedelta(hours=3)) for o in (o1, o2)]
    seconda = slot.serie(larghe, r, ADESSO, OrologioFinto())
    cambi = [CambioProposto.da_slot(o, x.slot) for o, x in zip(larghe, seconda, strict=True) if x.slot]
    assert (
        len(cambi) == 2 and _codici(cambi, r) == set()
    )  # positivo: la serie genera cambi che non si sovrappongono


def test_equipaggio_comune_valido_e_occorrenze_duplicate_rifiutate() -> None:
    import pytest

    o = occorrenza(requisiti=(RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1)), da=(10, 0), a=(11, 0))
    r = risorse((operatore(1), operatore(2, (Q2,))), (mezzo(50, "A"),))
    s = slot.cerca(o, r, ADESSO, OrologioFinto()).slot[0]
    c = CambioProposto.da_slot(o, s)
    assert _codici([c], r) == set()
    with pytest.raises(ValueError):
        validatore.verifica([c, c], r, ADESSO)
