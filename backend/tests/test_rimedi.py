# ruff: noqa: E501 (testo lungo)
"""Rimedi per una visita non fattibile (W-LIF-003, W-VIS-002; CA-LIF-003-01). Regole PURE senza DB: fino a 3, tutti
verificati dal validatore, mai una terza alternativa forzata (con 2 alternative se ne mostrano 2)."""

from __future__ import annotations

import dataclasses

from hcm_backend import rimedi, slot, validatore
from hcm_backend.validatore import CambioProposto
from tests.slot_ambiente import ADESSO, GIORNO, OrologioFinto, mezzo, occorrenza, operatore, risorse, turno


def _corrente(n_mezzi: int, *, occupati: tuple[int, ...] = ()) -> tuple[CambioProposto, slot.Risorse]:
    o = occorrenza(da=(10, 0), a=(11, 0))
    mezzi = tuple(mezzo(50 + i, f"M{i}") for i in range(n_mezzi))
    r = risorse((operatore(1), operatore(2), operatore(3)), mezzi)
    c = CambioProposto.da_slot(o, slot.cerca(o, r, ADESSO, OrologioFinto()).slot[0])
    assert c.veicolo == mezzi[0].id
    # il mezzo della visita si ferma; qualcuno degli altri e occupato da un'altra visita
    nuovi = []
    for m in r.mezzi:
        d = m.dati
        if m.id == c.veicolo:
            d = dataclasses.replace(d, stato="manutenzione", occupazioni=((c.partenza, c.rientro),))
        elif m.id.int - 50 in occupati:
            d = dataclasses.replace(d, occupazioni=((c.partenza, c.rientro),))
        nuovi.append(slot.MezzoDati(m.id, d))
    return c, dataclasses.replace(r, mezzi=tuple(nuovi))


def _tutti_validi(rs: list[rimedi.Rimedio], r: slot.Risorse) -> bool:
    return all(validatore.verifica([x.cambio], r, ADESSO) == [] for x in rs)


def test_con_due_alternative_fattibili_se_ne_mostrano_esattamente_due() -> None:
    c, r = _corrente(3)  # 50 fermo, 51 e 52 liberi
    rs = rimedi.proponi(c, ["veicolo_indisponibile"], r, ADESSO, OrologioFinto())
    assert [x.tipo for x in rs] == ["veicolo", "veicolo"]
    assert [x.cambio.veicolo.int for x in rs] == [51, 52]
    assert _tutti_validi(rs, r)
    assert all(
        x.cambio.inizio == c.inizio and x.cambio.assegnati == c.assegnati for x in rs
    )  # cambia solo il mezzo


def test_al_piu_tre_e_un_mezzo_occupato_non_e_proposto() -> None:
    c, r = _corrente(6, occupati=(1,))  # 50 fermo, 51 occupato, 52..55 liberi
    rs = rimedi.proponi(c, ["fermo_dopo_conferma"], r, ADESSO, OrologioFinto())
    assert [x.cambio.veicolo.int for x in rs] == [52, 53, 54]
    assert len(rs) == rimedi.MASSIMO_RIMEDI == 3


def test_senza_risorse_nessun_rimedio_e_resta_la_motivazione() -> None:
    c, r = _corrente(2, occupati=(1,))
    assert rimedi.proponi(c, ["veicolo_indisponibile"], r, ADESSO, OrologioFinto()) == []


def test_sostituti_dell_operatore_verificati() -> None:
    o = occorrenza(da=(10, 0), a=(11, 0))
    ok = risorse((operatore(1), operatore(2), operatore(3)), (mezzo(50, "A"),))
    c = CambioProposto.da_slot(o, slot.cerca(o, ok, ADESSO, OrologioFinto()).slot[0])
    # l'operatore assegnato ora e fuori turno (turno cambiato); 2 e 3 sono liberi, 4 e fuori turno anch'esso
    corto = turno(GIORNO, 13, 18)
    r = risorse(
        (operatore(1, segmenti=corto), operatore(2), operatore(3), operatore(4, segmenti=corto)),
        (mezzo(50, "A"),),
    )
    assert c.conducente.int == 1
    rs = rimedi.proponi(c, ["fuori_turno"], r, ADESSO, OrologioFinto())
    assert [x.tipo for x in rs] == ["operatore", "operatore"]
    assert [x.cambio.conducente.int for x in rs] == [2, 3]  # il nuovo conducente e il sostituto
    for x in rs:
        assert validatore.verifica([x.cambio], r, ADESSO) == []


def test_motivo_di_altro_tipo_i_primi_slot_verificati() -> None:
    o = occorrenza(da=(9, 0), a=(12, 0))
    r = risorse((operatore(1), operatore(2)), (mezzo(50, "A"),))
    c = CambioProposto.da_slot(o, slot.cerca(o, r, ADESSO, OrologioFinto()).slot[0])
    rs = rimedi.proponi(c, ["dati_non_disponibili"], r, ADESSO, OrologioFinto())
    assert len(rs) == 3 and {x.tipo for x in rs} == {"slot"}
    assert all(validatore.verifica([x.cambio], r, ADESSO) == [] for x in rs)


def test_nessun_rimedio_mirato_ricade_sugli_slot() -> None:
    c, r = _corrente(2, occupati=(1,))  # nessun mezzo alternativo
    tardi = risorse(
        r.operatori,
        tuple(dataclasses.replace(m, dati=dataclasses.replace(m.dati, occupazioni=())) for m in r.mezzi[:1]),
    )
    rs = rimedi.proponi(c, ["veicolo_indisponibile"], tardi, ADESSO, OrologioFinto())
    assert rs == []  # con il solo mezzo fermo nemmeno gli slot esistono
