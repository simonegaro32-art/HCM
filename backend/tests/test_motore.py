# ruff: noqa: E501 (testo lungo)
"""Regole del motore (W-OPT-001/003/004/015, W-ARC-006/018; CA-OPT-001-01, CA-OPT-003-01, CA-OPT-004-01, CA-OPT-015-01,
CA-ARC-006-01, CA-ARC-018-01; DEC-125...128), senza DB. L'ottimo contro tutte le combinazioni e in `test_motore_oracolo`."""

from __future__ import annotations

import ast
import dataclasses
import itertools
import time
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from hcm_backend import giri, motore, slot, solutore, validatore
from hcm_backend.idoneita import RuoloRichiesto
from hcm_backend.motore import Problema, Soluzione
from hcm_backend.slot import Occorrenza, Risorse
from hcm_backend.turni import Segmento
from hcm_backend.validatore import CambioProposto
from hcm_backend.viaggi import Punto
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
    turno,
    u,
)

LONTANA = Punto(12.0, 42.1)
VICINA = Punto(12.05, 42.001)


def _risolvi(occ: list[Occorrenza], r: Risorse, *, passo: float = 0.0, tetto: float = 1000.0) -> Soluzione:
    return motore.risolvi(Problema(tuple(occ), r, ADESSO, insieme=True), OrologioFinto(passo), tetto)


def _servite(x: Soluzione) -> set[uuid.UUID]:
    return {s.occorrenza for p in x.piani for s in p.cambi}


def _valido(x: Soluzione, occ: list[Occorrenza], r: Risorse) -> bool:
    per_id = {o.id: o for o in occ}
    return (
        validatore.verifica(
            [CambioProposto.da_slot(per_id[s.occorrenza], s) for s in x.piani[0].cambi], r, ADESSO
        )
        == []
    )


def _tante(n: int) -> tuple[list[Occorrenza], Risorse]:
    """n visite nello stesso giorno, sparse, con 4 operatori e 4 mezzi."""
    case = [Punto(12.0 + 0.01 * (k % 7), 42.0 + 0.01 * (k % 5)) for k in range(n)]
    occ = [occorrenza(k + 1, da=(9 + k % 5, 0), a=(12 + k % 5, 0), domicilio=case[k]) for k in range(n)]
    return occ, risorse(
        tuple(operatore(100 + k) for k in range(4)), tuple(mezzo(50 + k, f"M{k}") for k in range(4))
    )


# --- ordine delle preferenze (CA-OPT-001-01, CA-OPT-003-01) ---


def test_l_urgente_passa_davanti_anche_se_costa_di_piu() -> None:
    ora = {"da": (10, 0), "a": (10, 15)}
    vicina, lontana = occorrenza(1, **ora), occorrenza(2, domicilio=LONTANA, **ora)  # type: ignore[arg-type]
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    assert _servite(_risolvi([vicina, lontana], r)) == {
        u(1)
    }  # controllo positivo: a parita vince la meno cara
    x = _risolvi([vicina, dataclasses.replace(lontana, urgente=True)], r)
    assert _servite(x) == {u(2)} and x.classe == "OPTIMAL" and x.piani[0].metriche.urgenti == 1


def test_una_visita_in_piu_vale_piu_di_qualunque_costo_e_il_costo_piu_della_continuita() -> None:
    # l'operatore 1 arriva lontano, il 2 no: servire entrambe costa molto di piu di servirne una
    a = occorrenza(1, da=(10, 0), a=(10, 15))
    b = occorrenza(2, da=(10, 0), a=(10, 15), domicilio=LONTANA)
    r = risorse((operatore(1), operatore(2)), (mezzo(50, "A"), mezzo(51, "B")))
    x = _risolvi([a, b], r)
    assert _servite(x) == {u(1), u(2)} and x.classe == "OPTIMAL"
    # due visite vicine: insieme costano meno, anche se i preferiti sono due persone diverse
    c = occorrenza(1, preferiti=frozenset({u(1)}))
    d = occorrenza(2, domicilio=VICINA, preferiti=frozenset({u(2)}))
    y = _risolvi([c, d], r)
    [s1, s2] = y.piani[0].cambi
    assert [f.occorrenza for f in s1.compagne] == [s2.occorrenza]
    assert (s1.operatori, s1.veicolo, s1.partenza, s1.rientro) == (
        s2.operatori,
        s2.veicolo,
        s2.partenza,
        s2.rientro,
    )
    assert y.piani[0].metriche.continuita == 1 and y.classe == "OPTIMAL"
    # con lo stesso costo decide la continuita
    e = _risolvi([occorrenza(1, preferiti=frozenset({u(2)}))], r)
    assert e.piani[0].cambi[0].operatori == {u(2)}


def test_squadra_con_ruoli_diversi_e_mezzo_stabile_nel_giorno() -> None:
    due = (RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1))
    occ = [
        occorrenza(1, da=(9, 0), a=(9, 15), requisiti=due),
        occorrenza(2, da=(15, 0), a=(15, 15), requisiti=due),
        occorrenza(3, da=(9, 0), a=(9, 15), domicilio=LONTANA),
    ]
    r = risorse(
        (operatore(1, (Q1,)), operatore(2, (Q2,)), operatore(3, (Q1,))), (mezzo(50, "A"), mezzo(51, "B"))
    )
    x = _risolvi(occ, r)
    assert x.classe == "OPTIMAL" and _servite(x) == {u(1), u(2), u(3)} and _valido(x, occ, r)
    usati: dict[uuid.UUID, set[uuid.UUID]] = {}
    for s in x.piani[0].cambi:
        for o in s.operatori:
            usati.setdefault(o, set()).add(s.veicolo)
    assert all(len(v) == 1 for v in usati.values())  # nessun cambio di mezzo proposto da solo
    assert all(u(2) in s.operatori for s in x.piani[0].cambi if s.occorrenza != u(3))


# --- una visita e molte: lo stesso contratto (CA-OPT-004-01) ---


def test_stesso_contratto_per_il_caso_semplice_e_per_quello_complesso() -> None:
    semplice = _risolvi([occorrenza(1)], risorse((operatore(1),), (mezzo(50, "A"),)))
    occ, r = _tante(4)
    medio = _risolvi(occ, r)
    occ2, r2 = _tante(14)
    complesso = _risolvi(occ2, r2)
    assert (semplice.algoritmo, medio.algoritmo, complesso.algoritmo) == (
        "motore-1/enumerazione", "motore-1/cp_sat", "motore-1/ricerca_locale",
    )  # fmt: skip
    for x, attese, quante, ris in (
        (semplice, [occorrenza(1)], 1, risorse((operatore(1),), (mezzo(50, "A"),))),
        (medio, occ, 4, r),
        (complesso, occ2, 14, r2),
    ):
        assert type(x) is Soluzione and len(x.piani) == 1 and x.piani[0].metriche.servite == quante
        assert _valido(x, attese, ris)
    assert semplice.classe == medio.classe == "OPTIMAL"
    assert complesso.classe == "FEASIBLE"  # la ricerca locale non dimostra nulla


def test_una_visita_sola_da_le_alternative_in_ordine_di_costo_uguali_alla_ricerca_degli_slot() -> None:
    o, r = occorrenza(1), risorse((operatore(1), operatore(2)), (mezzo(50, "A"),))
    x = motore.risolvi(Problema((o,), r, ADESSO), OrologioFinto())
    e = slot.cerca(o, r, ADESSO, OrologioFinto())
    assert len(x.piani) > 1 and [p.cambi for p in x.piani] == [(s,) for s in e.slot]
    assert x.classe == e.classe and x.algoritmo == "motore-1/enumerazione"
    # la prima alternativa costa quanto l'ottimo dell'altro ingresso
    assert _risolvi([o], r).piani[0].metriche.costo == x.piani[0].metriche.costo


def test_problema_malformato_rifiutato() -> None:
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    with pytest.raises(ValueError, match="duplicate"):
        Problema((occorrenza(1), occorrenza(1)), r, ADESSO, insieme=True)
    with pytest.raises(ValueError, match="una sola"):
        Problema((occorrenza(1), occorrenza(2)), r, ADESSO)
    assert _risolvi([], r).piani == ()


# --- piu giorni e risorse condivise ---


def test_le_visite_dello_stesso_minuto_si_dividono_le_risorse_e_chi_resta_fuori_ha_il_motivo() -> None:
    g2 = GIORNO + timedelta(days=1)
    occ = [
        occorrenza(1, da=(10, 0), a=(10, 15)),
        occorrenza(2, da=(10, 0), a=(10, 15)),
        occorrenza(3, giorno=g2, da=(10, 0), a=(10, 15)),
    ]
    r = risorse((operatore(1, segmenti=(*turno(GIORNO, 8, 18), *turno(g2, 8, 18))),), (mezzo(50, "A"),))
    prima = (r.operatori[0].occupazioni, r.mezzi[0].dati.occupazioni)
    x = _risolvi(occ, r)
    assert x.classe == "OPTIMAL" and _valido(x, occ, r) and u(3) in _servite(x) and len(_servite(x)) == 2
    [fuori] = x.scoperte
    assert fuori.classe == "SEARCH_EXHAUSTED_SUBDOMAIN" and fuori.codici  # da sola avrebbe un orario
    assert (r.operatori[0].occupazioni, r.mezzi[0].dati.occupazioni) == prima == ((), ())
    larghe = [occorrenza(1, domicilio=LONTANA), occorrenza(2, domicilio=Punto(12.0, 41.9))]
    y = _risolvi(larghe, r)
    assert len(_servite(y)) == 2 and _valido(y, larghe, r)
    for a, b in itertools.combinations(y.piani[0].cambi, 2):
        assert (
            a.occorrenza in {f.occorrenza for f in b.compagne}
            or a.rientro <= b.partenza
            or b.rientro <= a.partenza
        )


# --- esiti (CA-OPT-015-01, MAT-026, MAT-027) ---


def test_impossibile_e_dimostrato_solo_se_nemmeno_da_sola_ci_sta() -> None:
    r = risorse((operatore(1, (Q2,)),), (mezzo(50, "A"),))
    x = _risolvi([occorrenza(1), occorrenza(2)], r)
    assert (
        x.classe == "INFEASIBLE_PROVEN"
        and x.piani == ()
        and {k.classe for k in x.scoperte} == {"INFEASIBLE_PROVEN"}
    )
    assert x.codici and all(k.codici for k in x.scoperte)


def test_dati_mancanti_non_diventano_impossibilita() -> None:
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    x = _risolvi([occorrenza(1, domicilio=None)], r)
    assert x.classe == "DATA_UNAVAILABLE" and [k.classe for k in x.scoperte] == ["DATA_UNAVAILABLE"]
    # una visita senza coordinate toglie la dimostrazione anche all'altra, che resta proposta
    y = _risolvi([occorrenza(1, domicilio=None), occorrenza(2)], r)
    assert _servite(y) == {u(2)} and y.classe == "FEASIBLE"
    assert [k.classe for k in y.scoperte] == ["DATA_UNAVAILABLE"]


@pytest.mark.parametrize("quante", [3, 14])
def test_tempo_scaduto_senza_soluzione_non_e_mai_impossibile(quante: int) -> None:
    occ, r = _tante(quante)
    x = _risolvi(occ, r, passo=1.0, tetto=0.5)
    assert x.classe == "TIME_LIMIT_NO_SOLUTION" and x.piani == ()
    assert {k.classe for k in x.scoperte} == {"TIME_LIMIT_NO_SOLUTION"} and len(x.scoperte) == quante


@pytest.mark.parametrize("quante", [6, 14])
def test_tempo_scaduto_con_soluzione_la_propone_valida_e_lo_dice(quante: int) -> None:
    occ, r = _tante(quante)
    x = _risolvi(occ, r, passo=1.0, tetto=4.0)
    assert x.classe == "TIME_LIMIT_FEASIBLE" and 0 < len(_servite(x)) < quante and _valido(x, occ, r)
    assert {k.classe for k in x.scoperte} == {"TIME_LIMIT_NO_SOLUTION"}


def test_il_tetto_vale_per_tutti_i_giorni_insieme() -> None:
    giorni = [GIORNO + timedelta(days=k) for k in range(6)]
    r = risorse(
        (operatore(1, segmenti=tuple(x for g in giorni for x in turno(g, 8, 18))),), (mezzo(50, "A"),)
    )
    occ = [occorrenza(k + 1, giorno=g) for k, g in enumerate(giorni)]
    assert len(_servite(_risolvi(occ, r))) == 6  # controllo positivo
    orologio = OrologioFinto(1.0)
    x = motore.risolvi(Problema(tuple(occ), r, ADESSO, insieme=True), orologio, 5.0)
    assert x.classe.startswith("TIME_LIMIT") and len(_servite(x)) < 6
    assert orologio.letture < 40  # nessun gruppo ricomincia col proprio tetto


def test_una_serie_lunga_quanto_ammesso_sta_nel_tetto_vero() -> None:
    """400 visite in 400 giorni (`LIMITE_SERIE`) con l'orologio di sistema: il controllo finale e uno solo. Il doppio del
    tetto e la tolleranza per una macchina lenta; prima costava 41 secondi."""
    giorni = [GIORNO + timedelta(days=k) for k in range(400)]
    segmenti = tuple(x for g in giorni for x in turno(g, 8, 18))
    r = risorse(tuple(operatore(k, segmenti=segmenti) for k in (1, 2, 3)), (mezzo(50, "A"), mezzo(51, "B")))
    occ = tuple(occorrenza(1000 + k, giorno=g) for k, g in enumerate(giorni))
    avvio = time.monotonic()
    x = motore.risolvi(Problema(occ, r, ADESSO, insieme=True), time.monotonic)
    assert time.monotonic() - avvio < 2 * motore.TETTO_SECONDI
    assert x.classe in ("OPTIMAL", "TIME_LIMIT_FEASIBLE") and len(_servite(x)) > 100


def test_molti_giorni_pieni_prima_si_servono_tutti_poi_si_migliora() -> None:
    """Il tempo non se lo prendono i primi giorni: con l'orologio vero tutte le visite hanno un orario (DEC-125 p.2)."""
    giorni = [GIORNO + timedelta(days=k) for k in range(20)]
    segmenti = tuple(x for g in giorni for x in turno(g, 7, 20))
    r = risorse(
        tuple(operatore(100 + k, segmenti=segmenti) for k in range(12)),
        tuple(mezzo(50 + k, f"M{k}") for k in range(8)),
    )
    occ = [
        occorrenza(
            1000 * n + k,
            giorno=g,
            da=(9 + k, 0),
            a=(11 + k, 0),
            domicilio=Punto(12.0 + 0.02 * (k % 3), 42.03),
        )
        for n, g in enumerate(giorni, 1)
        for k in range(6)
    ]
    avvio = time.monotonic()
    x = motore.risolvi(Problema(tuple(occ), r, ADESSO, insieme=True), time.monotonic)
    assert time.monotonic() - avvio < 2 * motore.TETTO_SECONDI
    assert len(_servite(x)) == len(occ) and _valido(x, occ, r)


def test_due_turni_diversi_nello_stesso_giorno_restano_su_un_mezzo() -> None:
    """La visita di mezzanotte parte dalla sede il giorno prima: stesso giorno di quella delle 18, quindi stesso gruppo."""
    domani = GIORNO + timedelta(days=1)
    turni = (
        Segmento(locale(GIORNO, 17), locale(GIORNO, 20), "lavoro"),
        Segmento(locale(GIORNO, 23), locale(domani, 5), "lavoro"),
    )
    occ = [occorrenza(1, da=(18, 0), a=(18, 15)), occorrenza(2, giorno=domani, da=(0, 0), a=(0, 15))]
    r = risorse((operatore(1, segmenti=turni),), (mezzo(50, "A"), mezzo(51, "B")))
    x = _risolvi(occ, r)
    assert x.classe == "OPTIMAL" and _servite(x) == {u(1), u(2)}
    assert len({s.veicolo for s in x.piani[0].cambi}) == 1


def test_senza_tempo_per_spiegare_non_si_inventa_un_motivo(monkeypatch: pytest.MonkeyPatch) -> None:
    r = risorse((operatore(1, (Q2,)),), (mezzo(50, "A"),))
    monkeypatch.setattr(slot, "cerca", lambda *_a, **_k: slot.Esito("TIME_LIMIT_NO_SOLUTION"))
    x = _risolvi([occorrenza(1), occorrenza(2)], r)
    assert x.classe == "TIME_LIMIT_NO_SOLUTION" and {k.classe for k in x.scoperte} == {
        "TIME_LIMIT_NO_SOLUTION"
    }


def test_una_visita_lunga_oltre_la_notte_non_toglie_le_risorse_all_urgente_del_mattino() -> None:
    domani = GIORNO + timedelta(days=1)
    lungo = (Segmento(locale(GIORNO, 12), locale(domani, 12), "lavoro"),)
    a = occorrenza(1, da=(20, 0), a=(21, 0), durata_s=12 * 3600)
    b = dataclasses.replace(occorrenza(2, giorno=domani, da=(6, 0), a=(7, 0)), urgente=True)
    r = risorse(
        (operatore(1, segmenti=lungo), operatore(2, segmenti=lungo)), (mezzo(50, "A"), mezzo(51, "B"))
    )
    x = _risolvi([a, b], r)
    assert x.classe == "OPTIMAL" and _servite(x) == {u(1), u(2)} and _valido(x, [a, b], r)


def test_nel_turno_di_notte_resta_sullo_stesso_mezzo_anche_dopo_mezzanotte() -> None:
    domani = GIORNO + timedelta(days=1)
    notte = (Segmento(locale(GIORNO, 20), locale(domani, 6), "lavoro"),)
    sera, mattina = occorrenza(1, da=(21, 0), a=(21, 15)), occorrenza(2, giorno=domani, da=(3, 0), a=(3, 15))
    libere = risorse((operatore(1, segmenti=notte),), (mezzo(50, "A"), mezzo(51, "B")))
    # insieme: un gruppo solo, un mezzo solo
    x = _risolvi([sera, mattina], libere)
    assert x.classe == "OPTIMAL" and len({s.veicolo for s in x.piani[0].cambi}) == 1 and len(_servite(x)) == 2
    # con la sera gia confermata sul mezzo B, la notte si propone con B e non con A
    da, a = locale(GIORNO, 20, 40), locale(GIORNO, 21, 45)
    f = giri.Fermata(u(700), locale(GIORNO, 21), 1800, PUNTO_CASA, u(701), u(702))
    r = slot.con_occupazioni(libere, u(51), {u(1)}, [(da, a)])
    r = dataclasses.replace(r, giri=(giri.GiroAttivo(u(703), u(51), frozenset({u(1)}), u(1), (f,), da, a),))
    y = _risolvi([mattina], r)
    assert [s.veicolo for s in y.piani[0].cambi] == [u(51)] and y.classe == "OPTIMAL"
    # se la sede quel mezzo non lo ha piu, nessun altro si propone da solo
    z = _risolvi(
        [mattina, occorrenza(3, giorno=domani, da=(4, 0), a=(4, 15))],
        dataclasses.replace(r, mezzi=r.mezzi[:1]),
    )
    assert z.piani == () and z.classe == "SEARCH_EXHAUSTED_SUBDOMAIN"
    assert all(k.codici.get("cambio_mezzo") for k in z.scoperte)


def _scaduto_dopo(vero: Any) -> Any:
    def problemi(self: Any, *a: Any) -> Any:
        self.parte = self.limite = -1.0  # il tempo finisce proprio al controllo finale
        return vero(self, *a)

    return problemi


def test_gruppi_che_si_danno_fastidio_si_rifanno_sulle_risorse_rimaste(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Rete di sicurezza: anche se i gruppi fossero divisi male, nessuna visita si perde e nulla e «dimostrato»."""
    a, b = occorrenza(1, da=(10, 0), a=(10, 15)), occorrenza(2, da=(10, 0), a=(10, 15))
    r = risorse((operatore(1), operatore(2)), (mezzo(50, "A"), mezzo(51, "B")))
    monkeypatch.setattr(motore._Insieme, "gruppi", lambda self: [[o] for o in self.p.occorrenze])
    x = _risolvi([a, b], r)
    assert _servite(x) == {u(1), u(2)} and x.classe == "FEASIBLE" and _valido(x, [a, b], r)
    # a tempo finito quello buono resta: si perde solo quello che gli da fastidio
    monkeypatch.setattr(motore._Insieme, "_problemi", _scaduto_dopo(motore._Insieme._problemi))
    y = _risolvi([a, b], r)
    assert len(_servite(y)) == 1 and y.classe == "TIME_LIMIT_FEASIBLE" and _valido(y, [a, b], r)


def test_solver_senza_tempo_o_guasto_lascia_la_soluzione_rapida_senza_dimostrazione(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    occ, r = _tante(3)
    monkeypatch.setattr(solutore, "scegli", lambda *_a, **_k: None)
    x = _risolvi(occ, r)
    assert x.classe == "TIME_LIMIT_FEASIBLE" and len(_servite(x)) == 3 and _valido(x, occ, r)

    def guasto(*_a: Any, **_k: Any) -> None:
        raise solutore.ErroreSolutore("MODEL_INVALID")

    monkeypatch.setattr(solutore, "scegli", guasto)
    y = _risolvi(occ, r)
    assert y.classe == "FEASIBLE" and y.algoritmo == "motore-1/costruzione" and _valido(y, occ, r)
    # guasto e nessuna soluzione rapida: errore tecnico, mai «impossibile»
    monkeypatch.setattr(motore._Insieme, "_migliore", lambda *_a: None)
    z = _risolvi(occ, r)
    assert z.classe == "ERROR" and z.piani == ()


def test_un_piano_che_il_validatore_rifiuta_non_esce_e_l_esito_e_errore(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    occ, r = _tante(3)
    no = validatore.Violazione(occ[0].id, "sovrapposizione")
    monkeypatch.setattr(validatore, "verifica", lambda *_a, **_k: [no])
    x = _risolvi(occ, r)
    assert x.classe == "ERROR" and x.piani == ()
    y = motore.risolvi(Problema((occ[0],), r, ADESSO), OrologioFinto())
    assert y.classe == "ERROR" and y.piani == ()


def test_stessi_dati_stessa_soluzione() -> None:
    for n in (5, 12):
        occ, r = _tante(n)
        assert _risolvi(occ, r) == _risolvi(list(reversed(occ)), r)


# --- il validatore non si fida delle compagne (MAT-027, DEC-128) ---


def _coppia() -> tuple[Occorrenza, Occorrenza, Risorse, CambioProposto, CambioProposto]:
    a, b = occorrenza(1), occorrenza(2, domicilio=VICINA)
    r = risorse((operatore(1), operatore(2)), (mezzo(50, "A"), mezzo(51, "B")))
    s1, s2 = _risolvi([a, b], r).piani[0].cambi
    per_id = {a.id: a, b.id: b}
    return (
        a,
        b,
        r,
        CambioProposto.da_slot(per_id[s1.occorrenza], s1),
        CambioProposto.da_slot(per_id[s2.occorrenza], s2),
    )


def test_compagne_incoerenti_rifiutate() -> None:
    _, _, r, c1, c2 = _coppia()
    assert c1.compagne and validatore.verifica([c1, c2], r, ADESSO) == []  # controllo positivo
    assert validatore.verifica([c1], r, ADESSO)  # la compagna non c'e
    zitta = dataclasses.replace(c2, compagne=())
    assert validatore.verifica([c1, zitta], r, ADESSO)  # solo una delle due lo dice
    altro_mezzo = dataclasses.replace(c2, veicolo=u(51))
    assert validatore.verifica([c1, altro_mezzo], r, ADESSO)
    spostata = dataclasses.replace(c2, inizio=c1.inizio)
    assert validatore.verifica([c1, spostata], r, ADESSO)  # due visite nello stesso momento


# --- confini (CA-ARC-006-01, CA-ARC-018-01) ---


def test_solo_solutore_conosce_ortools_e_il_motore_e_puro() -> None:
    radice = Path(motore.__file__).parent

    def importati(f: Path) -> set[str]:
        nomi = set()
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.Import):
                nomi |= {a.name for a in n.names}
            elif isinstance(n, ast.ImportFrom) and n.module:
                nomi |= {n.module, *(f"{n.module}.{a.name}" for a in n.names)}
        return nomi

    chi = {f.name for f in radice.rglob("*.py") if any(x.split(".")[0] == "ortools" for x in importati(f))}
    assert chi == {"solutore.py"}
    for nome in ("motore.py", "uscite.py", "solutore.py"):
        vietati = {"sqlalchemy", "psycopg", "fastapi", "httpx", "socket", "time", "os"}
        assert not {x.split(".")[0] for x in importati(radice / nome)} & vietati, nome
        sorgente = (radice / nome).read_text(encoding="utf-8")
        assert "datetime.now" not in sorgente and "monotonic" not in sorgente, nome


def test_visite_gia_passate_non_si_propongono() -> None:
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    x = motore.risolvi(Problema((occorrenza(1),), r, locale(GIORNO, 13), insieme=True), OrologioFinto())
    assert x.piani == () and x.classe == "INFEASIBLE_PROVEN"
