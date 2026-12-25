# ruff: noqa: E501 (testo lungo)
"""Urgenze sul territorio e ritardi ammessi: regole pure (W-TER-001, W-TER-002, W-URG-001, W-URG-002, W-OPT-005,
W-OPT-006; TV-TER-001/002, TV-URG-001/002, TV-OPT-005/006; MT-11, MT-12; SC-03-05/06/07; DEC-129…132). Senza database.

In fondo l'oracolo per enumerazione (L09): NON usa `ritardi.py`, `urgenze.py` ne `giri.py`."""

from __future__ import annotations

import dataclasses
import itertools
import random
from datetime import datetime, timedelta

import pytest

from hcm_backend import giri, motore, riesame, ritardi, slot, urgenze, validatore
from hcm_backend.slot import Occorrenza, Risorse
from hcm_backend.validatore import CambioProposto
from hcm_backend.viaggi import Punto, Tempi
from tests.slot_ambiente import (
    ADESSO,
    GIORNO,
    PUNTO_SEDE,
    OrologioFinto,
    locale,
    occorrenza,
    u,
)
from tests.test_giri import VICINO, alle, base, con_giri, fermata, giro
from tests.test_giri_oracolo import MIN, Tappa, _copre, _dalla_sede, _istanza, _percorri, _strada

SOGLIA = 30


def con_soglia(r: Risorse, minuti: int = SOGLIA) -> Risorse:
    return dataclasses.replace(r, sede=dataclasses.replace(r.sede, ritardo_massimo_min=minuti))


def urgenza(da: tuple[int, int], a: tuple[int, int], durata: int = 30, casa: Punto = VICINO) -> Occorrenza:
    return dataclasses.replace(occorrenza(1, da=da, a=a, durata_s=durata * 60, domicilio=casa), urgente=True)


def cerca(occ: Occorrenza, r: Risorse, adesso: datetime = ADESSO) -> urgenze.EsitoUrgente:
    return urgenze.cerca(occ, r, adesso, OrologioFinto())


def codici(
    occ: Occorrenza, s: slot.Slot, r: Risorse, adesso: datetime = ADESSO, **cambi: object
) -> list[str]:
    c = dataclasses.replace(CambioProposto.da_slot(occ, s), **cambi)  # type: ignore[arg-type]
    return [v.codice for v in validatore.verifica([c], r, adesso)]


def una_squadra_fuori(*fermate: giri.Fermata, soglia: int = SOGLIA, ops: tuple[int, ...] = (1,)) -> Risorse:
    """L'operatore 1 con il mezzo 50 ha un giro solo; nessun altro mezzo, quindi nessuna uscita dalla sede."""
    r = con_soglia(base(ops=ops), soglia)
    return con_giri(r, giro(700, list(fermate), r.sede))


# --- propagazione del ritardo (MAT-019) -------------------------------------------------------------------------------------


def test_il_ritardo_si_propaga_e_l_attesa_lo_assorbe() -> None:
    s = base().sede
    dopo = [fermata(2, 10), fermata(3, 10, 40), fermata(4, 12)]  # stessa casa: nessun tragitto fra loro
    nuova = giri.Fermata(u(1), alle(9, 45), 1800, fermata(2, 10).domicilio)
    x = ritardi.inserisci(nuova, [], dopo, s)
    assert x is not None
    # l'urgenza finisce alle 10:15: la seconda slitta di 15, la terza di 5 (10 li assorbe il vuoto), la quarta di niente
    assert [f.inizio for f in x[1:]] == [alle(10, 15), alle(10, 45), alle(12)]
    assert [f.concordato for f in x[1:]] == [f.inizio for f in dopo]
    i = ritardi.impatti(dopo, x)
    assert [(k.visita, k.ritardo_s // 60, k.aggiunto_s // 60) for k in i] == [
        (u(3002), 15, 15),
        (u(3003), 5, 5),
    ]


def test_un_ritardo_gia_approvato_si_somma_e_si_misura_dal_concordato() -> None:
    s = base().sede
    gia = fermata(2, 10).prevista(alle(10, 10))
    x = ritardi.inserisci(giri.Fermata(u(1), alle(9, 45), 1800, gia.domicilio), [], [gia], s)
    assert x is not None
    (i,) = ritardi.impatti([gia], x)
    assert (i.concordato, i.prima, i.previsto) == (alle(10), alle(10, 10), alle(10, 15))
    assert (i.ritardo_s, i.aggiunto_s) == (900, 300)


@pytest.mark.parametrize(
    ("minuti", "ammesso"),
    [((30,), True), ((31,), False), ((30, 30), True), ((25, 25, 11), False), ((20, 20, 20), True), ((5, 5, 5, 5), False), ((), True)],
)  # fmt: skip
def test_soglia_compresa_somma_e_numero_di_visite(minuti: tuple[int, ...], ammesso: bool) -> None:
    fermate = [fermata(n, 9 + n).prevista(alle(9 + n, 0) + m * MIN) for n, m in enumerate(minuti, start=1)]
    assert ritardi.ammessi([*fermate, fermata(9, 20)], SOGLIA) is ammesso


# --- livello 1: territorio --------------------------------------------------------------------------------------------------


def test_l_urgenza_entra_nel_giro_senza_ritardare_nessuno() -> None:
    r = una_squadra_fuori(fermata(2, 10), fermata(3, 12))
    e = cerca(urgenza((11, 0), (11, 15)), r)
    assert e.classe == "FEASIBLE" and e.livelli[0].esito == "trovati"
    (s,) = e.slot
    assert (s.livello, s.impatti, s.in_corso, s.blocchi) == ("territorio", (), False, (u(700),))
    assert codici(urgenza((11, 0), (11, 15)), s, r) == []


def test_il_ritardo_entro_la_soglia_e_proposto_con_i_suoi_impatti() -> None:
    occ = urgenza((9, 45), (10, 0), 30)
    r = una_squadra_fuori(fermata(2, 10), fermata(3, 12))
    (s,) = cerca(occ, r).slot
    (i,) = s.impatti
    # 10:15 fine dell'urgenza, 2 minuti di strada
    assert (i.visita, i.concordato, i.previsto) == (u(3002), alle(10), alle(10, 17))
    assert [f.inizio for f in s.vicine] == [alle(10, 17), alle(12)]
    assert codici(occ, s, r) == []


def test_mt12_oltre_la_soglia_non_e_proposto_e_nessuno_lo_puo_forzare() -> None:
    occ = urgenza((9, 45), (10, 0), 45)  # la visita delle 10 comincerebbe alle 10:32
    r = una_squadra_fuori(fermata(2, 10))
    e = cerca(occ, r)
    assert e.slot == () and e.scarti.get(ritardi.CODICE) == 1
    # la stessa soluzione, ammessa con una soglia piu alta, non passa dal validatore con quella vera
    (s,) = cerca(occ, con_soglia(r, 32)).slot
    assert codici(occ, s, con_soglia(r, 32)) == []
    assert codici(occ, s, r) == [ritardi.CODICE]


def test_senza_soglia_nessun_ritardo() -> None:
    assert cerca(urgenza((9, 45), (10, 0)), una_squadra_fuori(fermata(2, 10), soglia=0)).slot == ()


def test_l_urgenza_passa_davanti_a_una_visita_prevista_alla_stessa_ora() -> None:
    occ = urgenza((10, 0), (10, 15), 15)
    (s,) = cerca(occ, una_squadra_fuori(fermata(2, 10))).slot
    assert s.inizio == alle(10) and [i.previsto for i in s.impatti] == [alle(10, 17)]


def test_le_visite_prima_dell_urgenza_e_gli_altri_giri_non_si_spostano() -> None:
    r = con_soglia(base())
    primo, secondo = giro(700, [fermata(2, 10)], r.sede), giro(701, [fermata(3, 12)], r.sede)
    r = con_giri(r, primo, secondo)
    e = cerca(urgenza((8, 30), (13, 0), 45), r)
    concordati = {f.occorrenza: f.inizio for g in (primo, secondo) for f in g.fermate}
    assert e.slot
    for s in e.slot:
        for f in s.vicine:
            assert f.inizio == concordati[f.occorrenza] or f.inizio > s.inizio
        fuori = [g for g in (primo, secondo) if g.id not in s.blocchi]
        assert all(s.rientro <= g.partenza or g.rientro <= s.partenza for g in fuori)


def test_solo_un_urgenza_puo_ritardare() -> None:
    occ = urgenza((9, 45), (10, 0))
    r = una_squadra_fuori(fermata(2, 10))
    (s,) = cerca(occ, r).slot
    assert codici(dataclasses.replace(occ, urgente=False), s, r) == ["blocco_incoerente"]
    with pytest.raises(ValueError, match="urgenza"):
        cerca(dataclasses.replace(occ, urgente=False), r)


@pytest.mark.parametrize("spostamento", [-1, 1, 30])
def test_un_orario_previsto_diverso_dal_ricalcolo_non_passa(spostamento: int) -> None:
    occ = urgenza((9, 45), (10, 0))
    r = una_squadra_fuori(fermata(2, 10), fermata(3, 12))
    (s,) = cerca(occ, r).slot
    x, y = s.vicine
    falsa = (x.prevista(x.inizio + spostamento * MIN), y)
    assert "blocco_incoerente" in codici(occ, s, r, vicine=falsa)


def test_un_concordato_riscritto_non_passa() -> None:
    occ = urgenza((9, 45), (10, 0))
    r = una_squadra_fuori(fermata(2, 10))
    (s,) = cerca(occ, r).slot
    falsa = tuple(dataclasses.replace(f, ritardo_s=0) for f in s.vicine)  # «era gia concordata piu tardi»
    assert codici(occ, s, r, vicine=falsa) == ["blocco_incoerente"]


def test_turno_e_rientro_restano_vincoli_duri() -> None:
    occ = urgenza((9, 45), (10, 0))
    r = una_squadra_fuori(fermata(2, 10))
    stretto = dataclasses.replace(r, operatori=(dataclasses.replace(r.operatori[0], segmenti=(
        dataclasses.replace(r.operatori[0].segmenti[0], fine=alle(10, 45)),)),))  # fmt: skip
    e = cerca(occ, stretto)  # finirebbe alle 10:47, piu il ritorno
    assert e.slot == () and "ritardo_oltre_soglia" not in e.scarti and e.scarti


# --- giro gia partito -------------------------------------------------------------------------------------------------------


def test_un_giro_gia_partito_accoglie_l_urgenza_dopo_la_visita_in_corso() -> None:
    r = una_squadra_fuori(fermata(2, 10), fermata(3, 12))
    occ, adesso = urgenza((10, 0), (13, 0)), alle(10, 10)
    e = cerca(occ, r, adesso)
    assert e.slot and all(s.in_corso and s.partenza == r.giri[0].partenza for s in e.slot)
    assert all(s.inizio >= alle(10, 45) for s in e.slot)
    assert all(codici(occ, s, r, adesso) == [] for s in e.slot)
    # alle 10:31 la squadra ha finito quella visita: non si sa piu dov'e, quella proposta non vale piu
    tardi = [s for s in e.slot if s.inizio < alle(12)]
    assert tardi and all(codici(occ, s, r, alle(10, 31)) == ["blocco_incoerente"] for s in tardi)


def test_un_giro_partito_senza_una_visita_in_corso_o_futura_non_conta() -> None:
    r = una_squadra_fuori(fermata(2, 10))
    assert cerca(urgenza((11, 0), (12, 0)), r, alle(10, 31)).livelli[0].codici == {}


def test_prima_della_prima_visita_di_un_giro_partito_non_si_entra() -> None:
    r = una_squadra_fuori(fermata(2, 10))
    e = cerca(urgenza((9, 45), (10, 15), 15), r, alle(9, 52))  # partito alle 9:50
    assert e.slot == ()


# --- livello 2, ordine e dichiarazioni (MAT-018) ------------------------------------------------------------------------------


def test_il_territorio_viene_prima_della_sede_anche_se_costa_di_piu() -> None:
    r = con_soglia(base(ops=(1, 2), mezzi=(50, 51)))
    r = con_giri(r, giro(700, [fermata(2, 10), fermata(3, 12)], r.sede))
    e = cerca(urgenza((9, 0), (13, 0)), r)
    livelli = [s.livello for s in e.slot]
    assert set(livelli) == {"territorio", "sede"}
    assert livelli == sorted(livelli, key=("territorio", "sede").index)
    territorio = [s for s in e.slot if s.livello == "territorio"]
    assert [bool(s.impatti) for s in territorio] == sorted(bool(s.impatti) for s in territorio)
    assert [(x.livello, x.esito, x.completo) for x in e.livelli] == [
        ("territorio", "trovati", True),
        ("sede", "trovati", True),
    ]
    for s in e.slot:
        assert codici(urgenza((9, 0), (13, 0)), s, r) == []


def test_sc0307_territorio_esaurito_si_passa_alla_sede_e_lo_si_dice() -> None:
    r = con_soglia(base(ops=(1, 2), mezzi=(50, 51)))
    r = con_giri(r, giro(700, [fermata(2, 10)], r.sede))
    occ = urgenza((10, 0), (10, 15), 60)
    e = cerca(occ, r)
    assert [(x.livello, x.esito) for x in e.livelli] == [("territorio", "esaurito"), ("sede", "trovati")]
    assert e.livelli[0].codici == {ritardi.CODICE: 1}
    assert {s.livello for s in e.slot} == {"sede"}


def test_nessuna_soluzione_resta_da_pianificare_con_i_motivi() -> None:
    e = cerca(urgenza((10, 0), (10, 15), 60), una_squadra_fuori(fermata(2, 10)))
    assert e.classe == "SEARCH_EXHAUSTED_SUBDOMAIN" and e.slot == ()
    assert [x.esito for x in e.livelli] == ["esaurito", "esaurito"]
    assert set(e.scarti) == {ritardi.CODICE, "sovrapposizione"}


def test_dalla_sede_nessuno_cambia_mezzo_nel_turno() -> None:
    # l'operatore 1 e fuori la mattina con il 50, che nel pomeriggio e fermo: il 51 vorrebbe un'approvazione
    r = con_soglia(base(mezzi=(50, 51)))
    r = con_giri(r, giro(700, [fermata(2, 9)], r.sede))
    r = slot.con_occupazioni(r, u(50), [], [(alle(14), alle(18))])
    e = cerca(urgenza((15, 0), (16, 0)), r)
    assert e.slot == ()
    assert set(e.livelli[1].codici) == {"cambio_mezzo"}  # il motivo vero, non «manca la qualifica»
    assert riesame.motivi_attesa(e.scarti) == ["cambio_non_approvato"]


def test_un_orario_troppo_vicino_per_partire_non_conta_fra_gli_esaminati() -> None:
    e = urgenze.cerca(urgenza((9, 0), (9, 15)), con_soglia(base()), alle(9, 14), OrologioFinto(0.0), 5.0)
    assert e.slot == () and e.scarti == {} and e.esaminati == 0


def test_senza_stime_di_viaggio_non_si_dichiara_esaurito() -> None:
    r = una_squadra_fuori(fermata(2, 10))
    r = dataclasses.replace(r, sede=dataclasses.replace(r.sede, tempi=Tempi("Europe/Rome")))
    e = cerca(urgenza((11, 0), (11, 15)), r)
    assert e.classe == "DATA_UNAVAILABLE" and e.livelli[0].esito == "dati_mancanti"
    senza = dataclasses.replace(urgenza((11, 0), (11, 15)), domicilio=None)
    assert cerca(senza, r).classe == "DATA_UNAVAILABLE"


def test_il_tempo_finito_nel_territorio_lascia_tempo_alla_sede_e_si_dichiara() -> None:
    r = con_soglia(base(ops=(1, 2), mezzi=(50, 51)))
    r = con_giri(r, giro(700, [fermata(2, 16)], r.sede))
    e = urgenze.cerca(urgenza((9, 0), (13, 0)), r, ADESSO, OrologioFinto(0.5), 5.0)
    assert not e.livelli[0].completo and e.classe == "TIME_LIMIT_FEASIBLE"
    assert any(s.livello == "sede" for s in e.slot)
    e = urgenze.cerca(urgenza((9, 0), (13, 0)), r, ADESSO, OrologioFinto(9.0), 5.0)
    assert e.classe == "TIME_LIMIT_NO_SOLUTION" and [x.esito for x in e.livelli] == ["parziale", "parziale"]


def test_il_motore_usa_i_livelli_e_ricontrolla_ogni_proposta() -> None:
    r = una_squadra_fuori(fermata(2, 10), fermata(3, 12))
    x = motore.risolvi(
        motore.Problema((urgenza((9, 45), (10, 0)),), r, ADESSO, urgenza=True), OrologioFinto()
    )
    assert [k.livello for k in x.livelli] == ["territorio", "sede"] and x.piani[0].cambi[0].impatti
    with pytest.raises(ValueError, match="da sola"):
        motore.Problema((urgenza((9, 45), (10, 0)),), r, ADESSO, insieme=True, urgenza=True)


# --- oracolo ----------------------------------------------------------------------------------------------------------------


def _tappa(f: giri.Fermata) -> Tappa:
    assert f.domicilio is not None
    return (f.inizio, f.fine, f.domicilio)


def _oracolo(occ: Occorrenza, r: Risorse, adesso: datetime, t: datetime) -> tuple[bool, int, int] | None:
    """Il migliore sul territorio alle `t`: (ritarda qualcuno, costo, secondi aggiunti). Prova ogni giro, ogni coppia di giri
    con l'urgenza in mezzo e ogni posizione."""
    s, soglia = r.sede, r.sede.ritardo_massimo_min
    persone = sum(x.count for x in occ.requisiti)
    nuova: Tappa = (t, t + occ.durata_s * timedelta(seconds=1), occ.domicilio or PUNTO_SEDE)
    trovati: list[tuple[bool, int, int]] = []
    casi: list[tuple[tuple[giri.GiroAttivo, ...], int]] = [
        ((g,), k) for g in r.giri for k in range(len(g.fermate) + 1)
    ]
    casi += [
        ((a, b), len(a.fermate)) for a, b in itertools.permutations(r.giri, 2) if a.rientro <= b.partenza
    ]
    for basi, k in casi:
        g = basi[0]
        if len(g.equipaggio) != persone or any(
            (x.veicolo, x.equipaggio) != (g.veicolo, g.equipaggio) for x in basi
        ):
            continue
        vecchie = [f for x in basi for f in x.fermate]
        prima, dopo = [_tappa(f) for f in vecchie[:k]], [_tappa(f) for f in vecchie[k:]]
        partito = any(x.partenza <= adesso for x in basi)
        if partito and (not prima or prima[-1][1] < adesso):
            continue
        nuove, aggiunti = [*prima, nuova], []
        for inizio, fine, casa in dopo:
            arrivo = nuove[-1][1] + _strada(nuove[-1][2], casa, nuove[-1][1], s)[1] * MIN
            aggiunti.append(max(timedelta(0), arrivo - inizio))
            nuove.append((max(inizio, arrivo), max(inizio, arrivo) + (fine - inizio), casa))
        totali = [x / MIN + f.ritardo_s / 60 for x, f in zip(aggiunti, vecchie[k:], strict=True)]
        totali += [f.ritardo_s / 60 for f in vecchie[:k]]
        in_ritardo = [x for x in totali if x > 0]
        if any(aggiunti) and (
            max(in_ritardo) > soglia or sum(in_ritardo) > 2 * soglia or len(in_ritardo) > 3
        ):
            continue
        if any(_dalla_sede(a, b, s) for a, b in itertools.pairwise(nuove) if nuova in (a, b)):
            continue
        ok, partenza, rientro, costo = _percorri(nuove, persone, s)
        if not ok or (partenza != min(x.partenza for x in basi) if partito else partenza < adesso):
            continue
        liberi = [(x.partenza, x.rientro) for x in basi]
        if not all(_copre(o, partenza, rientro, liberi) for o in r.operatori if o.id in g.equipaggio):
            continue
        vecchio = sum(_percorri([_tappa(f) for f in x.fermate], persone, s)[3] for x in basi)
        trovati.append((any(aggiunti), costo - vecchio, int(sum(aggiunti, timedelta(0)).total_seconds())))
    return min(trovati, default=None)


def _caso(seme: int) -> tuple[Occorrenza, Risorse, datetime]:
    occ, r = _istanza(seme)
    rnd = random.Random(f"urgenza {seme}")  # noqa: S311 (seme fisso, nessuna crittografia)
    adesso = rnd.choice([ADESSO, locale(GIORNO, 9, 20), locale(GIORNO, 10, 5), locale(GIORNO, 11, 10)])
    r = con_soglia(r, rnd.choice([0, 10, 30, 60]))
    # la meta delle volte una visita ha gia un ritardo approvato, piccolo
    attivi = tuple(
        dataclasses.replace(
            g, fermate=(*g.fermate[:-1], dataclasses.replace(g.fermate[-1], ritardo_s=rnd.choice([0, 300])))
        )
        for g in r.giri
    )
    return dataclasses.replace(occ, urgente=True), dataclasses.replace(r, giri=attivi), adesso


SEMI = range(100)


@pytest.mark.parametrize("seme", SEMI)
def test_sul_territorio_si_trova_il_migliore_di_ogni_orario(seme: int) -> None:
    occ, r, adesso = _caso(seme)
    e = cerca(occ, r, adesso)
    assert e.livelli[0].completo
    trovati = {
        s.inizio: (bool(s.impatti), s.costo, sum(i.aggiunto_s for i in s.impatti))
        for s in e.slot
        if s.livello == "territorio"
    }
    griglia = slot.orari_griglia(
        occ.inizio_finestra, occ.fine_finestra, occ.durata_s, occ.modalita, r.sede.fuso
    )
    attesi = {t: x for t in griglia if t >= adesso and (x := _oracolo(occ, r, adesso, t)) is not None}
    assert trovati == attesi
    for s in e.slot:
        assert codici(occ, s, r, adesso) == []


def test_i_casi_dell_oracolo_provano_davvero_ritardi_e_giri_partiti() -> None:
    visti = [s for seme in SEMI for s in cerca(*_caso(seme)[:2], _caso(seme)[2]).slot]
    assert sum(bool(s.impatti) for s in visti) >= 40
    assert sum(len(s.impatti) > 1 for s in visti) >= 3
    assert sum(s.in_corso for s in visti) >= 15
    assert sum(s.in_corso and bool(s.impatti) for s in visti) >= 3
    assert sum(len(s.blocchi) == 2 for s in visti) >= 5
