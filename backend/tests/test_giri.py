# ruff: noqa: E501 (testo lungo)
"""Giri con piu visite: regole pure (W-OPT-005, W-OPT-007, W-OPT-009, W-OPT-010; MAT-012, MAT-013, MAT-014; casi MT di HCM-06
§ esempi; DEC-119, DEC-120). Senza database. L'oracolo per enumerazione e in `test_giri_oracolo.py`."""

from __future__ import annotations

import dataclasses
from datetime import datetime, timedelta

import pytest

from hcm_backend import collocazione, giri, rimedi, slot, validatore
from hcm_backend.fattibilita import Margine
from hcm_backend.fattibilita_corrente import valuta
from hcm_backend.idoneita import Posto, RuoloRichiesto
from hcm_backend.slot import Risorse
from hcm_backend.validatore import CambioProposto
from hcm_backend.viaggi import DatiNonDisponibili, Punto
from tests.slot_ambiente import (
    ADESSO,
    GIORNO,
    PUNTO_CASA,
    Q1,
    Q2,
    OrologioFinto,
    locale,
    mezzo,
    occorrenza,
    operatore,
    risorse,
    sede,
    turno,
    u,
)

VICINO = Punto(12.06, 42.0)  # a meno di un km da PUNTO_CASA: 2-3 minuti
P1 = Posto(Q1, 0)


def alle(ore: int, minuti: int = 0) -> datetime:
    return locale(GIORNO, ore, minuti)


def fermata(
    n: int,
    ore: int,
    minuti: int = 0,
    durata: int = 30,
    casa: Punto | None = PUNTO_CASA,
    confermata: bool = True,
) -> giri.Fermata:
    v = (u(3000 + n), u(4000 + n)) if confermata else (None, None)
    return giri.Fermata(u(n), alle(ore, minuti), durata * 60, casa, *v)


def giro(
    n: int, fermate: list[giri.Fermata], s: slot.SedeDati, *ops: int, veicolo: int = 50
) -> giri.GiroAttivo:
    p = giri.calcola(fermate, s)
    ids = ops or (1,)
    return giri.GiroAttivo(
        u(n), u(veicolo), frozenset(u(o) for o in ids), u(ids[0]), p.fermate, p.partenza, p.rientro
    )


def con_giri(r: Risorse, *attivi: giri.GiroAttivo) -> Risorse:
    for g in attivi:
        r = slot.con_occupazioni(r, g.veicolo, g.equipaggio, [g.intervallo])
    return dataclasses.replace(r, giri=attivi)


def base(*, ops: tuple[int, ...] = (1,), mezzi: tuple[int, ...] = (50,), **kw: object) -> Risorse:
    return risorse(tuple(operatore(o) for o in ops), tuple(mezzo(m, f"M{m}") for m in mezzi), **kw)


def al(occ: slot.Occorrenza, r: Risorse, t: datetime) -> slot.Slot | None:
    esito = slot.cerca(occ, r, ADESSO, OrologioFinto())
    return next((s for s in esito.slot if s.inizio == t), None)


# --- calcolo del giro -----------------------------------------------------------------------------------------------------


def test_una_sola_visita_e_il_blocco_di_prima() -> None:
    s = sede(Margine(True, 10, 5, 20), preparazione=10)
    p = giri.calcola([fermata(1, 10)], s)
    # 10 minuti all'andata, 9 al ritorno, margine minimo 5 per tratta, 10 di preparazione
    assert (p.partenza, p.rientro) == (alle(9, 35), alle(10, 44))
    assert [(t.viaggio_min, t.margine_min) for t in p.tratte] == [(10, 5), (9, 5)]
    assert p.costo(1) == p.costo(3) == 19  # nessuna attesa: conta solo la strada del mezzo


def test_due_visite_in_fila_tragitto_diretto_margine_per_tratta_e_attesa() -> None:
    s = sede(Margine(True, 10, 5, 20), preparazione=10)
    p = giri.calcola([fermata(2, 11, casa=VICINO), fermata(1, 10)], s)  # l'ordine e sempre quello degli orari
    assert [f.occorrenza for f in p.fermate] == [u(1), u(2)]
    assert [t.viaggio_min for t in p.tratte][:2] == [10, 3]
    intermedia = p.tratte[1]
    # si parte appena finita la prima, il margine vale una volta per tratta e la preparazione solo alla partenza
    assert (intermedia.partenza, intermedia.arrivo) == (alle(10, 30), alle(10, 38))
    assert p.in_orario and p.attese_min == (22,)
    assert p.partenza == alle(9, 35)
    assert p.costo(1) == p.viaggio_min + 22 and p.costo(2) == p.viaggio_min + 44


def test_l_attesa_oltre_30_minuti_costa_il_doppio() -> None:
    p = giri.calcola([fermata(1, 10), fermata(2, 11, 20)], sede())
    assert p.attese_min == (50,)  # stessa casa: nessun tragitto
    assert p.costo(1) - p.viaggio_min == 50 + 20


def test_un_arrivo_in_ritardo_non_sposta_la_visita_e_rende_il_giro_non_percorribile() -> None:
    p = giri.calcola(
        [fermata(1, 10), fermata(2, 10, 32, casa=VICINO)], sede()
    )  # servono 3 minuti, ce ne sono 2
    assert not p.in_orario
    assert [f.inizio for f in p.fermate] == [alle(10), alle(10, 32)]
    assert giri.calcola([fermata(1, 10), fermata(2, 10, 33, casa=VICINO)], sede()).in_orario


def test_coordinate_mancanti_mai_un_viaggio_a_zero() -> None:
    with pytest.raises(DatiNonDisponibili):
        giri.calcola([fermata(1, 10), fermata(2, 11, casa=None)], sede())
    with pytest.raises(DatiNonDisponibili):
        giri.calcola([fermata(1, 10)], sede(coordinate=None))


# --- rientro intermedio (MAT-013) -------------------------------------------------------------------------------------------


def test_mat_013_sopra_la_soglia_si_passa_dalla_sede_sotto_si_resta_fuori() -> None:
    s = sede()
    prima = fermata(1, 9)
    assert not giri.passa_dalla_sede(prima, fermata(2, 10, 30), s)  # vuoto di 60 minuti: non SUPERA la soglia
    assert giri.passa_dalla_sede(prima, fermata(2, 10, 31), s)
    stretta = dataclasses.replace(s, soglia_rientro_min=30)
    assert giri.passa_dalla_sede(prima, fermata(2, 10, 15), stretta)  # la soglia e quella della sede


def test_mt_35_sopra_la_soglia_ma_senza_tempo_per_la_sede_si_aspetta_fuori() -> None:
    lontano = Punto(12.4, 42.0)  # circa 33 km: oltre un'ora fra andata e ritorno
    s = sede()
    a, b = fermata(1, 9, casa=lontano), fermata(2, 10, 45, casa=lontano)
    assert not giri.passa_dalla_sede(a, b, s)
    nuova = dataclasses.replace(b, visita=None, revisione=None)
    p = giri.unisci(nuova, [giro(700, [a], s)], s)
    assert p is not None and p.attese_min == (75,)


def test_unisci_mai_sovrapposta_mai_in_ritardo_mai_oltre_la_soglia() -> None:
    s = sede()
    g = giro(700, [fermata(1, 10), fermata(2, 11, casa=VICINO)], s)
    assert giri.unisci(fermata(9, 10, 15, confermata=False), [g], s) is None  # sopra la prima
    assert (
        giri.unisci(fermata(9, 10, 30, confermata=False), [g], s) is None
    )  # la seconda si raggiungerebbe in ritardo
    assert giri.unisci(fermata(9, 13, confermata=False), [g], s) is None  # vuoto lungo: e un'altra uscita
    ok = giri.unisci(fermata(9, 11, 45, confermata=False), [g], s)
    assert ok is not None and [f.occorrenza for f in ok.fermate] == [u(1), u(2), u(9)]
    assert [f.inizio for f in ok.fermate[:2]] == [f.inizio for f in g.fermate]  # confermate: ferme


def test_basi_possibili_il_giro_che_contiene_l_orario_o_i_due_vicini() -> None:
    s = sede()
    a, b, c = (giro(700 + i, [fermata(i, ore)], s) for i, ore in ((1, 8), (2, 11), (3, 15)))
    assert giri.basi_possibili([c, a, b], alle(9)) == [(a,), (b,), (a, b)]
    assert giri.basi_possibili([a, b, c], alle(7)) == [(a,)]
    assert giri.basi_possibili([a, b, c], alle(16)) == [(c,)]
    lungo = giro(704, [fermata(4, 9), fermata(5, 10)], s)
    assert giri.basi_possibili([a, lungo, c], alle(9, 45)) == [(lungo,)]


# --- ricomposizione delle visite rimaste --------------------------------------------------------------------------------------


def test_ricomponi_resta_nel_tempo_gia_occupato() -> None:
    s = sede()
    tre = [fermata(1, 9), fermata(2, 10, casa=VICINO), fermata(3, 11)]
    g = giro(700, tre, s)
    divisi = giri.ricomponi([tre[0], tre[2]], s, g.intervallo)
    assert [len(p.fermate) for p in divisi] == [1, 1]  # 90 minuti di vuoto: si passa dalla sede
    uniti = giri.ricomponi([tre[1], tre[2]], s, g.intervallo)
    assert [len(p.fermate) for p in uniti] == [2]
    for p in (*divisi, *uniti):
        assert p.in_orario and g.partenza <= p.partenza < p.rientro <= g.rientro
    assert divisi[0].rientro <= divisi[1].partenza
    assert giri.ricomponi([], s, g.intervallo) == []


def test_ricomponi_taglia_la_partenza_e_lo_dichiara() -> None:
    lontano = Punto(12.4, 42.0)
    s = sede()
    # l'intervallo di prima comincia tardi: dalla sede alla seconda servono molti piu minuti
    [p] = giri.ricomponi([fermata(2, 10, casa=lontano)], s, (alle(9, 40), alle(12)))
    assert p.partenza == alle(9, 40) and not p.in_orario
    assert p.fermate[0].inizio == alle(10)


def test_ricomponi_senza_coordinate_tiene_il_tempo_e_non_inventa_tratte() -> None:
    [p] = giri.ricomponi([fermata(2, 10), fermata(3, 13, casa=None)], sede(), (alle(9), alle(14)))
    assert (p.partenza, p.rientro, p.tratte, p.in_orario) == (alle(9), alle(14), (), False)


# --- ricerca: costo incrementale (W-OPT-007, W-OPT-009) -------------------------------------------------------------------------


def test_la_visita_vicina_entra_nel_giro_e_costa_solo_la_differenza() -> None:
    r = base(ops=(1, 2), mezzi=(50, 51))
    g = giro(700, [fermata(7, 10)], r.sede)
    r = con_giri(r, g)
    s = al(occorrenza(domicilio=VICINO), r, alle(10, 45))
    assert s is not None and s.blocchi == (g.id,) and s.vicine == g.fermate
    assert (s.veicolo, set(s.operatori)) == (g.veicolo, {u(1)})
    nuovo = giri.calcola([*g.fermate, giri.Fermata(u(1), alle(10, 45), 1800, VICINO)], r.sede)
    assert (s.partenza, s.rientro) == (nuovo.partenza, nuovo.rientro)
    assert s.costo == nuovo.costo(1) - giri.calcola(g.fermate, r.sede).costo(1)
    da_sola = al(occorrenza(domicilio=VICINO), base(ops=(2,), mezzi=(51,)), alle(10, 45))
    assert da_sola is not None and s.costo < da_sola.costo  # si risparmia la strada da e per la sede


def test_mt_13_a_ogni_orario_una_sola_combinazione_la_meno_cara() -> None:
    r = base(ops=(1, 2), mezzi=(50, 51))
    r = con_giri(r, giro(700, [fermata(7, 10)], r.sede))
    e = slot.cerca(occorrenza(domicilio=VICINO), r, ADESSO, OrologioFinto())
    assert len({s.inizio for s in e.slot}) == len(e.slot)
    assert [s.costo for s in e.slot] == sorted(s.costo for s in e.slot)
    assert any(s.blocchi for s in e.slot) and any(not s.blocchi for s in e.slot)


def test_mt_14_cinque_visibili_e_gli_altri_restano_accessibili() -> None:
    r = base(ops=(1, 2), mezzi=(50, 51))
    r = con_giri(r, giro(700, [fermata(7, 10)], r.sede))
    e = slot.cerca(occorrenza(domicilio=VICINO), r, ADESSO, OrologioFinto())
    assert slot.VISIBILI == 5 < len(e.slot)


def test_unire_due_giri_puo_far_risparmiare_strada() -> None:
    lontano = Punto(12.3, 42.0)
    r = base()
    a, b = (
        giro(701, [fermata(7, 10, casa=lontano)], r.sede),
        giro(702, [fermata(8, 12, casa=lontano)], r.sede),
    )
    r = con_giri(r, a, b)
    s = al(occorrenza(domicilio=lontano), r, alle(11))
    assert s is not None and s.blocchi == (a.id, b.id) and s.costo < 0
    assert validatore.verifica([CambioProposto.da_slot(occorrenza(domicilio=lontano), s)], r, ADESSO) == []


def test_mt_02_un_orario_che_farebbe_tardare_la_visita_dopo_non_si_propone() -> None:
    r = base()
    g = giro(700, [fermata(7, 11)], r.sede)
    r = con_giri(r, g)
    o = occorrenza(domicilio=VICINO)
    assert al(o, r, alle(10, 30)) is None  # finirebbe alle 11:00, con due minuti ancora di strada
    assert al(o, r, alle(10, 15)) is not None


def test_mt_03_e_mt_04_turno_e_pausa_valgono_per_tutto_il_giro_nuovo() -> None:
    spezzato = operatore(1, segmenti=turno(GIORNO, 8, 14, pausa=(11, 12)))
    r = risorse((spezzato,), (mezzo(50, "A"),))
    r = con_giri(r, giro(700, [fermata(7, 9, 30)], r.sede))
    o = occorrenza(da=(9, 0), a=(14, 0))
    trovati = {s.inizio: s for s in slot.cerca(o, r, ADESSO, OrologioFinto()).slot}
    assert alle(10, 15) in trovati and trovati[alle(10, 15)].blocchi
    assert alle(10, 30) not in trovati  # rientro alle 11:09, dentro la pausa
    assert alle(13, 30) not in trovati  # rientro oltre la fine del turno


def test_mt_07_solo_la_stessa_squadra_senza_accompagnatori_inutili() -> None:
    r = base(ops=(1, 2), mezzi=(50,))
    r = con_giri(r, giro(700, [fermata(7, 10)], r.sede, 1, 2))
    uno = al(occorrenza(domicilio=VICINO), r, alle(10, 45))
    assert (
        uno is None
    )  # un solo posto richiesto: il giro in due non si allunga, e mezzo e persone sono occupati
    due = al(occorrenza(domicilio=VICINO, requisiti=(RuoloRichiesto(Q1, 2),)), r, alle(10, 45))
    assert due is not None and set(due.operatori) == {u(1), u(2)}


def test_mt_10_nessun_cambio_di_mezzo_sul_territorio() -> None:
    r = base(ops=(1,), mezzi=(50, 51))
    g = giro(700, [fermata(7, 10)], r.sede)
    r = con_giri(r, g)
    for s in slot.cerca(occorrenza(domicilio=VICINO), r, ADESSO, OrologioFinto()).slot:
        if s.blocchi:
            assert s.veicolo == g.veicolo
        else:  # uscita sua: prima della partenza o dopo il rientro in sede
            assert s.rientro <= g.partenza or s.partenza >= g.rientro


def test_mt_09_la_preparazione_del_mezzo_fra_due_uscite_resta() -> None:
    r = base(preparazione=10)
    g = giro(700, [fermata(7, 9)], r.sede)
    r = con_giri(r, g)
    for s in slot.cerca(occorrenza(a=(15, 0)), r, ADESSO, OrologioFinto()).slot:
        if not s.blocchi:
            assert s.inizio >= g.rientro + timedelta(minutes=20)  # 10 di preparazione e 10 di strada


def test_un_giro_gia_partito_non_si_allunga() -> None:
    r = base()
    g = giro(700, [fermata(7, 10)], r.sede)
    r = con_giri(r, g)
    o = occorrenza(domicilio=VICINO)
    prima = slot.cerca(o, r, g.partenza - timedelta(minutes=1), OrologioFinto())
    dopo = slot.cerca(o, r, g.partenza, OrologioFinto())
    assert any(s.blocchi for s in prima.slot) and not any(s.blocchi for s in dopo.slot)


def test_qualifica_e_guida_valgono_anche_nel_giro() -> None:
    r = base()
    r = con_giri(r, giro(700, [fermata(7, 10)], r.sede))
    assert not slot.cerca(occorrenza(requisiti=(RuoloRichiesto(Q2, 1),)), r, ADESSO, OrologioFinto()).slot
    fermo = dataclasses.replace(r, operatori=(operatore(1, guida=False),))
    assert not slot.cerca(occorrenza(), fermo, ADESSO, OrologioFinto()).slot


def test_nella_serie_un_giro_si_allunga_una_volta_sola() -> None:
    r = base(ops=(1, 2), mezzi=(50, 51))
    g = giro(700, [fermata(7, 10)], r.sede)
    r = con_giri(r, g)
    occ = [occorrenza(n, domicilio=VICINO, da=(10, 0), a=(12, 0)) for n in (1, 2)]
    scelte = [x.slot for x in slot.serie(occ, r, ADESSO, OrologioFinto())]
    assert all(s is not None for s in scelte)
    assert [len(s.blocchi) for s in scelte if s is not None] == [1, 0]
    cambi = [CambioProposto.da_slot(o, s) for o, s in zip(occ, scelte, strict=True) if s is not None]
    assert validatore.verifica(cambi, r, ADESSO) == []
    for c in cambi:  # vale anche confermandone una sola
        assert validatore.verifica([c], r, ADESSO) == []


# --- validatore ----------------------------------------------------------------------------------------------------------------


def _proposta_nel_giro() -> tuple[CambioProposto, Risorse, giri.GiroAttivo]:
    r = base(ops=(1, 2), mezzi=(50, 51))
    g = giro(700, [fermata(7, 10)], r.sede)
    r = con_giri(r, g)
    o = occorrenza(domicilio=VICINO)
    s = al(o, r, alle(10, 45))
    assert s is not None
    return CambioProposto.da_slot(o, s), r, g


def test_il_validatore_rifiuta_un_giro_cambiato_sparito_partito_o_con_altra_squadra() -> None:
    c, r, g = _proposta_nel_giro()
    assert validatore.codici(c, r, ADESSO) == []
    sparito = dataclasses.replace(r, giri=())
    assert "blocco_incoerente" in validatore.codici(c, sparito, ADESSO)
    cresciuto = dataclasses.replace(r, giri=(dataclasses.replace(g, fermate=(*g.fermate, fermata(8, 12))),))
    assert "blocco_incoerente" in validatore.codici(c, cresciuto, ADESSO)
    assert "blocco_incoerente" in validatore.codici(c, r, g.partenza)
    altro_mezzo = dataclasses.replace(c, veicolo=u(51))
    assert "blocco_incoerente" in validatore.codici(altro_mezzo, r, ADESSO)
    altra_persona = dataclasses.replace(c, assegnati=((P1, u(2)),), conducente=u(2))
    assert "blocco_incoerente" in validatore.codici(altra_persona, r, ADESSO)
    corto = dataclasses.replace(c, rientro=c.rientro - timedelta(minutes=1))
    assert validatore.codici(corto, r, ADESSO) == ["blocco_incoerente"]
    senza_vicine = dataclasses.replace(c, vicine=())
    assert "blocco_incoerente" in validatore.codici(senza_vicine, r, ADESSO)


def test_il_validatore_rifiuta_una_partenza_nuova_gia_passata_anche_se_il_giro_non_e_partito() -> None:
    r = base()
    g = giro(700, [fermata(7, 11)], r.sede)
    r = con_giri(r, g)
    o = occorrenza(domicilio=VICINO)
    s = al(o, r, alle(10, 15))
    assert s is not None and s.blocchi == (g.id,) and s.partenza < g.partenza
    c = CambioProposto.da_slot(o, s)
    assert validatore.codici(c, r, s.partenza) == []
    assert validatore.codici(c, r, s.partenza + timedelta(minutes=1)) == ["fuori_finestra"]


def test_ricerca_e_conferma_scartano_le_stesse_partenze_passate() -> None:
    r = base()
    o = occorrenza()
    primo = min(slot.cerca(o, r, ADESSO, OrologioFinto()).slot, key=lambda s: s.inizio)
    for adesso in (primo.partenza, primo.partenza + timedelta(minutes=1), primo.inizio):
        trovati = slot.cerca(o, r, adesso, OrologioFinto())
        assert trovati.slot and all(
            validatore.codici(CambioProposto.da_slot(o, s), r, adesso) == [] for s in trovati.slot
        )
        # l'orario c'e finche il mezzo puo ancora partire; dopo non conta neppure fra quelli esaminati
        assert (primo.inizio in {s.inizio for s in trovati.slot}) == (adesso == primo.partenza)
        assert trovati.scarti == {}


def test_a_parita_di_costo_l_uscita_sua_anche_con_un_preferito_nel_giro() -> None:
    r = base(ops=(1, 2), mezzi=(50, 51))
    s = al(occorrenza(domicilio=VICINO), r, alle(10))
    assert s is not None
    nel_giro = dataclasses.replace(s, blocchi=(u(700),), continuita=1)
    assert min([nel_giro, s], key=slot._chiave) is s


def test_il_validatore_vede_un_impegno_altrui_sul_giro_allungato() -> None:
    c, r, _ = _proposta_nel_giro()
    altrui = slot.con_occupazioni(
        r, u(50), (), [(c.rientro - timedelta(minutes=5), c.rientro + timedelta(hours=1))]
    )
    assert validatore.codici(c, altrui, ADESSO) == ["veicolo_indisponibile"]


def test_due_visite_della_stessa_proposta_non_allungano_lo_stesso_giro() -> None:
    c, r, _ = _proposta_nel_giro()
    prima = occorrenza(2, domicilio=VICINO)
    s = al(prima, r, alle(9, 15))
    assert s is not None and s.blocchi == c.blocchi
    violazioni = validatore.verifica([c, CambioProposto.da_slot(prima, s)], r, ADESSO)
    assert {v.codice for v in violazioni} == {"sovrapposizione"}


# --- collocazione di una visita scelta a mano e rimedi ----------------------------------------------------------------------------


def _confermato(r: Risorse, g: giri.GiroAttivo, n: int) -> collocazione.Propria:
    f = next(x for x in g.fermate if x.occorrenza == u(n))
    assert f.domicilio is not None
    c = CambioProposto(
        occorrenza(n, domicilio=f.domicilio, a=(16, 0)), f.inizio, g.veicolo, ((P1, g.conducente),), g.conducente,
        g.partenza, g.rientro, tuple(x for x in g.fermate if x != f),
    )  # fmt: skip
    return collocazione.Propria(g.id, c, ((g.veicolo, g.intervallo), (g.conducente, g.intervallo)))


def _sola(c: CambioProposto, r: Risorse, **cambi: object) -> CambioProposto:
    x = dataclasses.replace(c, vicine=(), blocchi=(), **cambi)  # type: ignore[arg-type]
    partenza, rientro = validatore.blocco(x.occorrenza, x.inizio, r.sede)
    return dataclasses.replace(x, partenza=partenza, rientro=rientro)


def _tre() -> tuple[Risorse, giri.GiroAttivo]:
    r = base(ops=(1, 2), mezzi=(50, 51))
    g = giro(700, [fermata(1, 9), fermata(2, 10, casa=VICINO), fermata(3, 11)], r.sede)
    return con_giri(r, g), g


def test_spostata_di_poco_resta_nel_suo_giro() -> None:
    r, g = _tre()
    p = _confermato(r, g, 2)
    scelta, sola = collocazione.scegli(_sola(p.cambio, r, inizio=alle(10, 15)), r, ADESSO, p)
    assert scelta.uniti == (g.id,) and scelta.resto == () and scelta.cambio.blocchi == ()
    assert [f.occorrenza for f in scelta.cambio.vicine] == [u(1), u(3)]
    assert validatore.codici(scelta.cambio, scelta.risorse, ADESSO) == []
    assert sola.uniti == () and [len(x.fermate) for x in sola.resto] == [1, 1]
    rifatta = collocazione.ricostruisci(_sola(p.cambio, r, inizio=alle(10, 15)), r, ADESSO, scelta.uniti, p)
    assert rifatta == scelta


def test_spostata_lontano_esce_e_le_altre_si_ricompongono() -> None:
    r, g = _tre()
    p = _confermato(r, g, 2)
    scelta, _ = collocazione.scegli(_sola(p.cambio, r, inizio=alle(14)), r, ADESSO, p)
    assert scelta.uniti == () and scelta.cambio.vicine == ()
    assert sorted(f.occorrenza for x in scelta.resto for f in x.fermate) == [u(1), u(3)]
    assert all(g.partenza <= x.partenza and x.rientro <= g.rientro for x in scelta.resto)


def test_con_un_altro_mezzo_esce_dal_giro_e_non_lo_tocca() -> None:
    r, g = _tre()
    p = _confermato(r, g, 2)
    # stessa persona, altro mezzo: nel mezzo del giro degli altri la persona e ancora impegnata
    scelta, _ = collocazione.scegli(_sola(p.cambio, r, veicolo=u(51)), r, ADESSO, p)
    assert scelta.uniti == ()
    altra = _sola(p.cambio, r, veicolo=u(51), assegnati=((P1, u(2)),), conducente=u(2))
    scelta, _ = collocazione.scegli(altra, r, ADESSO, p)
    assert scelta.uniti == () and validatore.codici(scelta.cambio, scelta.risorse, ADESSO) == []


def test_sopra_un_altra_visita_del_giro_non_e_mai_valida() -> None:
    r, g = _tre()
    p = _confermato(r, g, 2)
    scelta, _ = collocazione.scegli(_sola(p.cambio, r, inizio=alle(11, 15)), r, ADESSO, p)
    assert validatore.codici(scelta.cambio, scelta.risorse, ADESSO)


def test_ricostruisci_none_se_il_giro_unito_non_c_e_piu() -> None:
    r = base()
    g = giro(700, [fermata(7, 10)], r.sede)
    con = con_giri(r, g)
    o = occorrenza(domicilio=VICINO)
    partenza, rientro = validatore.blocco(o, alle(10, 45), r.sede)
    c = CambioProposto(o, alle(10, 45), u(50), ((P1, u(1)),), u(1), partenza, rientro)
    scelta, _ = collocazione.scegli(c, con, ADESSO)
    assert scelta.uniti == (g.id,)
    assert collocazione.ricostruisci(c, con, ADESSO, scelta.uniti) == scelta
    assert collocazione.ricostruisci(c, r, ADESSO, scelta.uniti) is None


def test_un_rimedio_sposta_solo_la_visita_e_le_altre_restano_occupate() -> None:
    r, g = _tre()
    p = _confermato(r, g, 2)
    fermo = dataclasses.replace(
        r,
        mezzi=(
            dataclasses.replace(r.mezzi[0], dati=dataclasses.replace(r.mezzi[0].dati, stato="non_attivo")),
            r.mezzi[1],
        ),
    )
    trovati = rimedi.proponi(
        p.cambio, ["veicolo_indisponibile"], fermo, ADESSO, OrologioFinto(), p.proprie, p.giro
    )
    assert trovati
    resto = giri.ricomponi(p.cambio.vicine, r.sede, g.intervallo)
    for x in trovati:
        assert x.cambio.vicine == () and x.cambio.veicolo == u(51)
        if u(1) in {o for _, o in x.cambio.assegnati}:  # mai mentre serve le altre due visite
            assert all(x.cambio.rientro <= q.partenza or x.cambio.partenza >= q.rientro for q in resto)


def test_fattibilita_corrente_di_una_visita_nel_giro() -> None:
    r, g = _tre()
    p = _confermato(r, g, 2)
    assert valuta(p.cambio, r, (), p.proprie).stato == "fattibile"
    # il turno finisce prima del rientro dell'intero giro: riguarda anche la visita di mezzo
    corto = dataclasses.replace(
        r, operatori=(dataclasses.replace(r.operatori[0], segmenti=turno(GIORNO, 8, 11)), r.operatori[1])
    )
    assert valuta(p.cambio, corto, (), p.proprie).stato == "non_fattibile"
    # parametri cambiati dopo la conferma: da verificare, mai fattibile in silenzio
    lento = dataclasses.replace(r, sede=dataclasses.replace(r.sede, preparazione_min=15))
    esito = valuta(p.cambio, lento, (), p.proprie)
    assert (esito.stato, esito.motivi) == ("da_verificare", ("blocco_incoerente",))
