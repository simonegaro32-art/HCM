"""Orari previsti di un giro calcolati dai fatti (W-OPS-002, W-OPS-003, W-SCH-001; CA-OPS-002-01, CA-OPS-003-01; MAT-013, MAT-017;
DEC-153, DEC-154; DoR M08 §6). Regole pure, senza database. Dati SINTETICI."""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import dataclasses
import uuid
from datetime import datetime, timedelta

import pytest

from hcm_backend import giri, slot, viaggi
from hcm_backend.previsioni import Fatto, Parola, Previsto, dai_fatti, serve_uno_scenario
from hcm_backend.turni import Segmento
from tests.slot_ambiente import mezzo, operatore, risorse
from tests.test_giri import VICINO, alle, fermata, giro

T = timedelta


def mondo(*ore: tuple[int, int], fine: tuple[int, int] = (20, 0)) -> tuple[giri.GiroAttivo, slot.Risorse]:
    r = risorse((operatore(1, segmenti=(Segmento(alle(7), alle(*fine), "lavoro"),)),), (mezzo(50, "M50"),))
    casa = [None if i < 0 else VICINO for i in range(len(ore))]
    return giro(9, [fermata(i + 1, h, m, casa=casa[i]) for i, (h, m) in enumerate(ore)], r.sede, 1), r


def fatto(stato: str, *ore: datetime | None) -> Fatto:
    arrivata, iniziata, chiusa = (*ore, None, None, None)[:3]
    return Fatto(stato, arrivata, iniziata, chiusa)


def per_numero(g: giri.GiroAttivo, x: list[Previsto]) -> dict[int, Previsto]:
    n = {f.visita: i + 1 for i, f in enumerate(g.fermate)}
    return {n[p.visita]: p for p in x}


def test_ca_ops_003_finire_prima_non_anticipa_la_visita_dopo() -> None:
    g, r = mondo((9, 0), (9, 45), (10, 30))
    v = g.fermate[0].visita
    x = per_numero(g, dai_fatti(g, {v: fatto("completata", alle(8, 55), alle(9), alle(9, 10))}, {}, r))
    assert x[1].chiusa and (x[1].inizio, x[1].fine) == (alle(9), alle(9, 10))
    assert [(x[n].inizio, x[n].stato, x[n].ritardo) for n in (2, 3)] == [
        (alle(9, 45), "assorbito", T(0)),
        (alle(10, 30), "assorbito", T(0)),
    ]


def test_finire_dopo_sposta_solo_finche_il_giro_non_recupera() -> None:
    g, r = mondo((9, 0), (9, 45), (12, 0))
    v = g.fermate[0].visita
    x = per_numero(g, dai_fatti(g, {v: fatto("completata", alle(9), alle(9), alle(10, 5))}, {}, r))
    assert x[2].inizio == alle(10, 5) and x[2].stato == "orario_mancato"
    assert x[2].ritardo == x[2].inizio - alle(9, 45) and x[2].fine - x[2].inizio == T(minutes=30)
    assert (x[3].inizio, x[3].stato) == (alle(12), "assorbito")


def test_la_visita_in_corso_comincia_quando_e_cominciata() -> None:
    g, r = mondo((9, 0), (9, 45))
    v = g.fermate[0].visita
    x = per_numero(g, dai_fatti(g, {v: fatto("in_corso", alle(9, 20), alle(9, 25))}, {}, r))
    assert (x[1].inizio, x[1].fine, x[1].stato) == (alle(9, 25), alle(9, 55), "orario_mancato")
    # arrivati prima: comincia al suo orario
    x = per_numero(g, dai_fatti(g, {v: fatto("arrivata", alle(8, 50))}, {}, r))
    assert (x[1].inizio, x[1].stato) == (alle(9), "assorbito")


def test_le_parole_dell_ufficio_valgono_finche_la_visita_non_comincia() -> None:
    g, r = mondo((9, 0), (9, 45))
    a, b = (f.visita for f in g.fermate)
    parole = {b: Parola(alle(10), alle(11))}
    x = per_numero(g, dai_fatti(g, {a: fatto("completata", alle(9), alle(9), alle(9, 20))}, parole, r))
    assert (x[2].inizio, x[2].fine) == (alle(10), alle(11))
    # cominciata: vale l'inizio vero, della previsione resta la durata
    fatti = {a: fatto("completata", alle(9), alle(9), alle(9, 20)), b: fatto("in_corso", alle(9, 45), alle(9, 46))}  # fmt: skip
    x = per_numero(g, dai_fatti(g, fatti, parole, r))
    assert (x[2].inizio, x[2].fine) == (alle(9, 46), alle(10, 46))


def test_fuori_ordine_lo_stesso_risultato_e_nessuna_previsione_per_chi_e_saltato() -> None:
    g, r = mondo((9, 0), (9, 45), (10, 30))
    a, b, c = (f.visita for f in g.fermate)
    # la terza registrata senza che la seconda lo sia mai stata
    fatti = {a: fatto("completata", alle(9), alle(9), alle(9, 30)), c: fatto("in_corso", alle(10, 40), alle(10, 40))}  # fmt: skip
    x = per_numero(g, dai_fatti(g, fatti, {}, r))
    assert set(x) == {1, 3} and x[3].inizio == alle(10, 40)
    # quando arriva anche la seconda, il calcolo non dipende dall'ordine di arrivo
    tutti = {**fatti, b: fatto("completata", alle(9, 45), alle(9, 45), alle(10, 20))}
    girati = dict(reversed(list(tutti.items())))
    assert dai_fatti(g, tutti, {}, r) == dai_fatti(g, girati, {}, r)


def test_una_non_eseguita_al_telefono_non_dice_dove_sta_la_squadra() -> None:
    g, r = mondo((9, 0), (9, 45), (10, 30))
    c = g.fermate[2].visita
    x = per_numero(g, dai_fatti(g, {c: Fatto("non_eseguita", None, None, alle(8, 30))}, {}, r))
    assert [(x[n].inizio, x[n].stato) for n in (1, 2)] == [(alle(9), "assorbito"), (alle(9, 45), "assorbito")]
    assert 3 not in x


def test_rischio_turno_quando_il_rientro_va_oltre_la_fine_del_turno() -> None:
    g, r = mondo((9, 0), (9, 45), fine=(10, 40))
    v = g.fermate[0].visita
    x = per_numero(g, dai_fatti(g, {v: fatto("completata", alle(9), alle(9), alle(10, 10))}, {}, r))
    assert x[2].stato == "rischio_turno"


@pytest.mark.parametrize(
    ("dopo", "strada", "consiglio"),
    [((13, 0), "vicina", True), ((13, 0), "lontana", False), ((10, 0), "vicina", False)],
)
def test_ca_ops_002_si_rientra_solo_se_il_vuoto_e_lungo_e_la_strada_lo_permette(
    monkeypatch: pytest.MonkeyPatch, dopo: tuple[int, int], strada: str, consiglio: bool
) -> None:
    g, r = mondo((9, 0), dopo)
    if strada == "lontana":  # piu di un'ora e mezza per andare e altrettanto per tornare: il vuoto non basta
        vero = giri.calcola

        def lontano(
            fermate: list[giri.Fermata], sede: slot.SedeDati, *a: object, **k: object
        ) -> giri.Percorso:
            p = vero(fermate, sede, *a, **k)
            return dataclasses.replace(p, partenza=p.partenza - T(minutes=110), rientro=p.rientro + T(minutes=110))  # fmt: skip

        monkeypatch.setattr(giri, "calcola", lontano)
    v = g.fermate[0].visita
    x = per_numero(g, dai_fatti(g, {v: fatto("completata", alle(9), alle(9), alle(9, 30))}, {}, r))
    assert x[2].rientro_sede is consiglio and not x[1].rientro_sede
    assert x[2].inizio == alle(*dopo)  # e un consiglio: gli orari non cambiano


def test_resta_fuori_conserva_partenza_e_orari_e_occupa_fino_al_rientro() -> None:
    g, r = mondo((9, 0), (9, 45), (12, 0))
    a, b, c = (f.visita for f in g.fermate)
    assert a and b and c
    x = giri.resta_fuori(g, {a, c}, r.sede, alle(9, 10))
    assert x is not None and x.partenza == g.partenza
    assert [(f.visita, f.inizio) for f in x.fermate] == [(a, alle(9)), (c, alle(12))]
    # tolta l'ultima mentre la squadra ci sta andando: nessuna visita, ma non e ancora in sede
    solo, r = mondo((9, 0))
    x = giri.resta_fuori(solo, set(), r.sede, alle(8, 55))
    assert x is not None and x.fermate == () and x.partenza == solo.partenza and x.rientro > alle(8, 55)


def test_una_visita_rimasta_aperta_non_cancella_il_ritardo_di_quelle_dopo() -> None:
    """La chiusura della prima e fra le registrazioni da controllare (DEC-150): la squadra intanto e andata avanti."""
    g, r = mondo((9, 0), (9, 45), (10, 30))
    a, b, _ = (f.visita for f in g.fermate)
    aperta = fatto("in_corso", alle(9), alle(9))
    x = per_numero(g, dai_fatti(g, {a: aperta, b: fatto("completata", alle(9, 45), alle(9, 45), alle(11))}, {}, r))  # fmt: skip
    assert x[3].stato == "orario_mancato" and x[3].inizio >= alle(11)


def test_una_visita_gia_cominciata_non_chiede_scenari() -> None:
    g, r = mondo((9, 0), (12, 0))
    x = dai_fatti(g, {g.fermate[0].visita: fatto("in_corso", alle(9, 40), alle(9, 40))}, {}, r)
    assert [p.stato for p in x] == ["orario_mancato", "assorbito"] and not serve_uno_scenario(x, 10)


def test_senza_visite_la_squadra_e_libera_solo_quando_rientra_davvero() -> None:
    g, r = mondo((9, 0))
    [f] = g.fermate
    tardi = dataclasses.replace(f, previsto=giri.Previsto(alle(9, 50), alle(10, 20), True))
    g = dataclasses.replace(g, fermate=(tardi,))
    x = giri.resta_fuori(g, set(), r.sede, alle(9, 45))
    assert x is not None and x.rientro > max(g.rientro, alle(9, 50))
    # c'e gia un altro impegno: ci si ferma li
    assert giri.accorcia(x, g.rientro).rientro == g.rientro and giri.accorcia(x, x.rientro) is x


def test_il_rientro_vero_conta_ogni_visita_non_solo_l_ultima() -> None:
    g, _ = mondo((9, 0), (9, 45))
    a, b = g.fermate
    # la seconda e segnata «non eseguita» al telefono, la prima finisce dopo l'ora in cui si doveva rientrare
    a = dataclasses.replace(a, previsto=giri.Previsto(alle(9), alle(11), False))
    g = dataclasses.replace(g, fermate=(a, dataclasses.replace(b, esecuzione="non_eseguita")))
    assert g.impegno_reale == (g.partenza, g.rientro + (alle(11) - b.fine))


def test_dec_154_si_arriva_partendo_da_adesso_e_da_dove_si_puo_essere() -> None:
    g, r = mondo((9, 0), (12, 0))
    a, b = g.fermate
    finita = dataclasses.replace(
        a, previsto=giri.Previsto(alle(9), alle(9, 20), False), esecuzione="completata"
    )
    g = dataclasses.replace(g, fermate=(finita, b))
    ora = alle(10, 30)

    def va(f: giri.Fermata, h: int, m: int, adesso: datetime = ora) -> bool:
        return giri.raggiungibile(g, dataclasses.replace(f, inizio=alle(h, m)), r.sede, adesso)

    assert va(b, 12, 0) and va(b, 12, 30)  # stesso indirizzo, piu tardi: aspettano
    assert not va(b, 10, 30) and va(b, 11, 45)  # non si parte nel passato
    # prima visita, squadra in strada: un altro indirizzo alla stessa ora non si raggiunge
    g = dataclasses.replace(g, fermate=(a, b))
    lontana = dataclasses.replace(a, domicilio=viaggi.Punto(45.9, 9.9))
    assert va(a, 9, 0, alle(8, 58)) and va(a, 9, 10, alle(8, 58))
    assert not va(lontana, 9, 0, alle(8, 58))


def _visite(*fermate: giri.Fermata) -> set[uuid.UUID]:
    return {f.visita for f in fermate if f.visita is not None}


def test_due_annullamenti_di_fila_non_liberano_la_squadra_prima() -> None:
    g, r = mondo((9, 0), (17, 0))
    _, b = g.fermate
    adesso = alle(8, 58)  # in strada verso la prima
    primo = giri.resta_fuori(g, _visite(b), r.sede, adesso)
    assert primo is not None and primo.fuori_fino is not None and alle(9) < primo.fuori_fino < alle(10)
    dopo = dataclasses.replace(
        g, fermate=(b,), rientro=primo.rientro, in_corsa=True, fuori_fino=primo.fuori_fino, ritorno=primo.rientro
    )  # fmt: skip
    # non sono a casa della seconda, che e la sera: tornano in sede dalla prima
    secondo = giri.resta_fuori(dopo, set(), r.sede, alle(8, 59))
    assert secondo is not None and secondo.rientro == primo.fuori_fino
    assert (g.partenza, primo.fuori_fino) in giri.impegni_reali(dopo, set(), r.sede, alle(8, 59))
    # una volta tornati non resta niente
    assert giri.resta_fuori(dopo, set(), r.sede, alle(12)) is None
    # intanto un orario che chiede di essere gia in sede non si puo dare
    assert not giri.raggiungibile(dopo, dataclasses.replace(b, inizio=alle(9, 5)), r.sede, alle(8, 59))
    assert giri.raggiungibile(dopo, dataclasses.replace(b, inizio=alle(12)), r.sede, alle(8, 59))


def test_il_ritardo_di_un_giro_riscritto_non_si_conta_due_volte() -> None:
    g, _ = mondo((9, 0))
    [f] = g.fermate
    tardi = dataclasses.replace(f, previsto=giri.Previsto(f.inizio, f.fine + timedelta(minutes=60), False))
    ritorno = g.rientro
    vero = g.rientro + timedelta(minutes=90)  # scritto quando si e tolta un'altra visita
    x = dataclasses.replace(g, fermate=(tardi,), rientro=vero, in_corsa=True, ritorno=ritorno)
    assert x.impegno_reale == (g.partenza, vero)
    ancora = dataclasses.replace(f, previsto=giri.Previsto(f.inizio, f.fine + timedelta(minutes=120), False))
    assert dataclasses.replace(x, fermate=(ancora,)).impegno_reale[1] == ritorno + timedelta(minutes=120)


def test_la_visita_dopo_tiene_conto_della_deviazione_verso_quella_annullata() -> None:
    g, r = mondo((9, 0), (9, 45), (10, 30))
    a, b, c = g.fermate
    fatti = {a.visita: fatto("completata", alle(9), alle(9), alle(10, 25))}
    tardi = dataclasses.replace(b, previsto=giri.Previsto(alle(10, 40), alle(11, 10), False), domicilio=viaggi.Punto(45.6, 9.3))  # fmt: skip
    finita = dataclasses.replace(
        a, previsto=giri.Previsto(alle(9), alle(10, 25), False), esecuzione="completata"
    )
    g = dataclasses.replace(g, fermate=(finita, tardi, c))
    x = giri.resta_fuori(g, _visite(a, c), r.sede, alle(10, 26))
    assert x is not None and x.prossima_dal is not None and x.prossima_dal > alle(10, 40)
    dopo = dataclasses.replace(g, fermate=(finita, c), in_corsa=True, prossima_dal=x.prossima_dal)
    [_, p] = dai_fatti(dopo, fatti, {}, r)
    assert p.inizio == max(c.inizio, x.prossima_dal)
    # quando parla l'ufficio vale quello che dice
    [q] = dai_fatti(dopo, fatti, {c.visita: Parola(alle(10, 35), alle(11, 5))}, r, c.visita)
    assert q.inizio == alle(10, 35)
