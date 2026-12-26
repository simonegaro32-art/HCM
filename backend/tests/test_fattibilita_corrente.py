# ruff: noqa: E501 (testo lungo)
"""Fattibilita corrente della visita (W-VIS-001/002; DEC-80/84/96/102). Regole PURE senza DB: ogni prova negativa ha il
suo controllo positivo. I codici del codice coincidono con l'elenco chiuso della migrazione 0049."""

from __future__ import annotations

import dataclasses
import importlib
import uuid
from datetime import timedelta

import pytest

from hcm_backend import conflitti, slot, validatore
from hcm_backend.fattibilita_corrente import (
    FATTIBILE,
    MOTIVI,
    Valutazione,
    da_codici,
    escludi_proprie,
    valuta,
)
from hcm_backend.validatore import CambioProposto
from tests.slot_ambiente import (
    ADESSO,
    GIORNO,
    OrologioFinto,
    mezzo,
    occorrenza,
    operatore,
    risorse,
    turno,
    u,
)


def _caso(**kw: object) -> tuple[slot.Occorrenza, slot.Risorse, CambioProposto]:
    o = occorrenza(da=(10, 0), a=(11, 0), **kw)  # type: ignore[arg-type]
    r = risorse((operatore(1), operatore(2)), (mezzo(50, "A"), mezzo(51, "B")))
    return o, r, CambioProposto.da_slot(o, slot.cerca(o, r, ADESSO, OrologioFinto()).slot[0])


def _con_occupazioni_proprie(r: slot.Risorse, c: CambioProposto) -> slot.Risorse:
    blocco = ((c.partenza, c.rientro),)
    propri = {x for _, x in c.assegnati}
    return dataclasses.replace(
        r,
        operatori=tuple(
            dataclasses.replace(o, occupazioni=blocco) if o.id in propri else o for o in r.operatori
        ),
        mezzi=tuple(
            slot.MezzoDati(m.id, dataclasses.replace(m.dati, occupazioni=blocco)) if m.id == c.veicolo else m
            for m in r.mezzi
        ),
    )


def test_i_codici_del_codice_coincidono_con_la_migrazione() -> None:
    m = importlib.import_module("hcm_backend.migrations.versions.0058_assenze_scenari")
    assert tuple(m.MOTIVI) == MOTIVI
    assert conflitti.CAUSE == (*(x for x in MOTIVI if x != "non_valutata"), *m.SCADENZE)
    assert len(set(MOTIVI)) == len(MOTIVI)
    assert "non_valutata" in MOTIVI and "non_valutata" not in conflitti.CAUSE


def _proprie(c: CambioProposto) -> list[tuple[uuid.UUID, slot.Intervallo]]:
    """Le occupazioni della visita come le leggerebbe il database per `route_block_id`: una per risorsa."""
    blocco = (c.partenza, c.rientro)
    return [(x, blocco) for _, x in c.assegnati] + [(c.veicolo, blocco)]


def test_visita_fattibile_con_le_proprie_occupazioni_escluse_per_identita() -> None:
    _o, r, c = _caso()
    pieno = _con_occupazioni_proprie(r, c)
    # senza escluderle il validatore vedrebbe una sovrapposizione con se stessa (controllo del metodo)
    assert {"sovrapposizione", "veicolo_indisponibile"} & set(
        validatore.codici(c, pieno, ADESSO - timedelta(days=1))
    )
    assert valuta(c, pieno, proprie=_proprie(c)) == FATTIBILE
    assert valuta(c, r) == FATTIBILE
    assert valuta(c, pieno).stato == "non_fattibile"  # senza identita nulla si esclude
    assert escludi_proprie(pieno, _proprie(c)).operatori[0].occupazioni == ()


def test_occupazione_altrui_che_contiene_il_blocco_non_si_esclude() -> None:
    """BLOCCANTE della revisione: un'altra visita piu lunga sulla stessa risorsa non sparisce."""
    _o, r, c = _caso()
    pieno = _con_occupazioni_proprie(r, c)
    lunga = (c.partenza - timedelta(hours=1), c.rientro + timedelta(hours=1))  # altrui, contiene il blocco
    solo_altrui = dataclasses.replace(
        r,
        mezzi=tuple(
            slot.MezzoDati(m.id, dataclasses.replace(m.dati, occupazioni=(lunga,)))
            if m.id == c.veicolo
            else m
            for m in r.mezzi
        ),
    )
    v = valuta(c, solo_altrui, proprie=_proprie(c))  # le proprie non esistono fra le occupazioni lette
    assert v == Valutazione("non_fattibile", ("veicolo_indisponibile",))
    assert escludi_proprie(solo_altrui, _proprie(c)).mezzi == solo_altrui.mezzi
    # propria + altrui sulla stessa risorsa: si toglie UNA sola occorrenza, l'altrui resta
    entrambe = dataclasses.replace(
        pieno,
        mezzi=tuple(
            slot.MezzoDati(m.id, dataclasses.replace(m.dati, occupazioni=((c.partenza, c.rientro), lunga)))
            if m.id == c.veicolo
            else m
            for m in pieno.mezzi
        ),
    )
    assert valuta(c, entrambe, proprie=_proprie(c)) == Valutazione(
        "non_fattibile", ("veicolo_indisponibile",)
    )
    # identica a quella propria ma altrui: ne resta una
    doppia = dataclasses.replace(
        pieno,
        mezzi=tuple(
            slot.MezzoDati(
                m.id,
                dataclasses.replace(m.dati, occupazioni=((c.partenza, c.rientro), (c.partenza, c.rientro))),
            )
            if m.id == c.veicolo
            else m
            for m in pieno.mezzi
        ),
    )
    assert valuta(c, doppia, proprie=_proprie(c)).stato == "non_fattibile"
    # positivo: le sole occupazioni proprie
    assert valuta(c, pieno, proprie=_proprie(c)) == FATTIBILE


def test_occupazione_altrui_resta_e_rende_non_fattibile() -> None:
    _o, r, c = _caso()
    altra = (
        (c.partenza - timedelta(minutes=5), c.partenza + timedelta(minutes=5)),
    )  # NON contiene il blocco
    r2 = dataclasses.replace(
        r,
        mezzi=tuple(
            slot.MezzoDati(m.id, dataclasses.replace(m.dati, occupazioni=altra)) if m.id == c.veicolo else m
            for m in r.mezzi
        ),
    )
    v = valuta(c, r2)
    assert v == Valutazione("non_fattibile", ("veicolo_indisponibile",))
    assert valuta(c, r).stato == "fattibile"  # positivo


def test_turno_cambiato_fuori_turno_e_il_passato_non_conta() -> None:
    _o, r, c = _caso()
    corto = risorse(
        (operatore(1, segmenti=turno(GIORNO, 12, 18)), operatore(2, segmenti=turno(GIORNO, 12, 18))),
        (mezzo(50, "A"), mezzo(51, "B")),
    )
    assert valuta(c, corto) == Valutazione("non_fattibile", ("fuori_turno",))
    # nel passato: il validatore della conferma lo rifiuterebbe, la fattibilita corrente no
    tardi = c.inizio + timedelta(hours=1)
    assert [v.codice for v in validatore.verifica([c], r, tardi)] == ["fuori_finestra"]
    assert valuta(c, r) == FATTIBILE


def test_mezzo_non_attivo_e_blocco_confermato_non_ricalcolato() -> None:
    _o, r, c = _caso()
    fermo = dataclasses.replace(
        r,
        mezzi=tuple(
            slot.MezzoDati(m.id, dataclasses.replace(m.dati, stato="manutenzione"))
            if m.id == c.veicolo
            else m
            for m in r.mezzi
        ),
    )
    assert valuta(c, fermo) == Valutazione("non_fattibile", ("veicolo_indisponibile",))
    spostato = dataclasses.replace(
        c, partenza=c.partenza - timedelta(minutes=5)
    )  # blocco dell'accordo diverso
    # blocco incoerente: non scartato in silenzio, `da_verificare` (morbido); con un motivo duro prevale il duro
    assert valuta(spostato, r) == Valutazione("da_verificare", ("blocco_incoerente",))


def test_coordinate_assenti_da_verificare_mai_zero() -> None:
    o, r, c = _caso()
    senza_casa = dataclasses.replace(c, occorrenza=dataclasses.replace(o, domicilio=None))
    assert valuta(senza_casa, r) == Valutazione("da_verificare", ("dati_non_disponibili",))
    senza_sede = risorse(r.operatori, r.mezzi, coordinate=None)
    assert valuta(c, senza_sede) == Valutazione("da_verificare", ("dati_non_disponibili",))


def test_account_sospeso_da_verificare_ma_un_motivo_duro_prevale() -> None:
    _o, r, c = _caso()
    assigned = next(iter({x for _, x in c.assegnati}))
    assert valuta(c, r, {u(99)}) == FATTIBILE  # sospeso estraneo: nulla
    assert valuta(c, r, {assigned}) == Valutazione("da_verificare", ("account_sospeso",))
    corto = risorse(
        (operatore(1, segmenti=turno(GIORNO, 12, 18)), operatore(2, segmenti=turno(GIORNO, 12, 18))),
        (mezzo(50, "A"), mezzo(51, "B")),
    )
    v = valuta(c, corto, {assigned})
    assert v.stato == "non_fattibile" and v.motivi == ("fuori_turno", "account_sospeso")


def test_invarianti_della_valutazione() -> None:
    assert da_codici([]) == FATTIBILE
    assert da_codici(["non_valutata"]) == Valutazione("da_verificare", ("non_valutata",))
    assert da_codici(["account_sospeso", "in_pausa"]).stato == "non_fattibile"
    assert da_codici(["in_pausa", "fuori_turno", "in_pausa"]).motivi == (
        "fuori_turno",
        "in_pausa",
    )  # ordine dell'elenco
    with pytest.raises(ValueError):
        Valutazione("fattibile", ("fuori_turno",))
    with pytest.raises(ValueError):
        Valutazione("non_fattibile", ())
    with pytest.raises(ValueError):
        Valutazione("non_fattibile", ("inventato",))
    with pytest.raises(ValueError):
        da_codici(["inventato"])
