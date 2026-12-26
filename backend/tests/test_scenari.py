# ruff: noqa: E501 (testo lungo)
"""Scenari di riorganizzazione: regole pure (W-STA-004, W-STA-010, W-VEH-005, W-HUB-005; MAT-022...024; DEC-137). Senza
database: un giro di tre visite vicine (persona 1, mezzo 50) e chi resta per rimediare."""

from __future__ import annotations

import dataclasses
import uuid
from datetime import datetime

from hcm_backend import giri, scenari, slot, validatore
from hcm_backend.idoneita import Posto
from hcm_backend.turni import Segmento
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
    sede,
    turno,
    u,
)
from tests.test_giri import alle, fermata, giro

ORE = (9, 10, 11)


def situazione(
    *persone: slot.OperatoreDati, mezzi: tuple[int, ...] = (50, 51), da_spostare: bool = False
) -> tuple[scenari.Giro, slot.Risorse]:
    """Il giro della persona 1 alle 9, alle 10 e alle 11; finestra di ogni visita: dalla sua ora alle 17."""
    s = sede()
    g = giro(900, [fermata(n, ore) for n, ore in enumerate(ORE, 1)], s)
    r = slot.Risorse(s, persone, tuple(mezzo(m, f"M{m}") for m in mezzi))
    r = dataclasses.replace(slot.con_occupazioni(r, g.veicolo, g.equipaggio, [g.intervallo]), giri=(g,))
    visite = []
    for f in g.fermate:
        assert f.visita is not None
        o = dataclasses.replace(
            occorrenza(1, da=(9, 0), a=(17, 0)), id=f.occorrenza, inizio_finestra=f.inizio
        )
        visite.append(scenari.Visita(f.visita, f, o, ((Posto(Q1, 0), u(1)),), da_spostare))
    return scenari.Giro(g, tuple(visite)), r


def cerca(g: scenari.Giro, r: slot.Risorse, adesso: datetime = ADESSO) -> scenari.Esito:
    return scenari.cerca([g], r, adesso, OrologioFinto())


def persone(s: scenari.Scenario) -> set[uuid.UUID]:
    return {o for c in s.cambi for _, o in c.assegnati}


ASSENTE = operatore(1, segmenti=())


def test_assente_tutto_il_giorno_il_primo_scenario_tiene_gli_orari_e_cambia_solo_la_squadra() -> None:
    g, r = situazione(ASSENTE, operatore(2), operatore(3))
    e = cerca(g, r)
    assert e.classe == "FEASIBLE" and len(e.da_ricollocare) == 3 and not e.colpite
    primo = e.scenari[0]
    assert len(primo.cambi) == 3 and not primo.irrisolte and primo.orari_cambiati == 0
    assert u(1) not in persone(primo)
    # al piu tre, tutti diversi, in ordine
    assert 2 <= len(e.scenari) <= scenari.SCENARI_MASSIMI
    assert len({s.firma for s in e.scenari}) == len(e.scenari)
    assert [s.ordine for s in e.scenari] == sorted(s.ordine for s in e.scenari)


def test_ogni_scenario_passa_dal_validatore_della_conferma() -> None:
    g, r = situazione(ASSENTE, operatore(2), operatore(3, segmenti=turno(GIORNO, 12, 18)))
    e = cerca(g, r)
    assert e.scenari
    for s in e.scenari:
        ids = {v.id for v in g.visite if v.occorrenza.id in {c.occorrenza.id for c in s.cambi}}
        libere, _ = scenari.dopo(
            slot.senza_giri(r, {g.id}), [g.giro], ids, [v for v, _ in s.irrisolte], ADESSO
        )
        assert validatore.verifica(s.cambi, libere, ADESSO) == []


def test_chi_puo_restare_resta_si_spostano_solo_le_visite_scoperte() -> None:
    """Il turno finisce alle 10:45: la visita delle 11 si riassegna, le prime due non si toccano (piano minimo)."""
    g, r = situazione(operatore(1, segmenti=(Segmento(alle(8), alle(10, 45), "lavoro"),)), operatore(2))
    assert scenari.tenute(g, slot.senza_giri(r, {g.id}), ADESSO) == {g.visite[0].id, g.visite[1].id}
    e = cerca(g, r)
    assert e.da_ricollocare == (g.visite[2].id,)
    assert [c.inizio for c in e.scenari[0].cambi] == [alle(11)] and persone(e.scenari[0]) == {u(2)}


def test_una_visita_cominciata_non_si_sposta_mai() -> None:
    g, r = situazione(ASSENTE, operatore(2))
    e = cerca(g, r, alle(9, 5))
    assert g.visite[0].id not in e.da_ricollocare
    assert all(c.occorrenza.id != g.visite[0].occorrenza.id for s in e.scenari for c in s.cambi)


def test_senza_nessuno_che_possa_farle_non_si_inventa_uno_scenario() -> None:
    g, r = situazione(ASSENTE, operatore(2, (Q2,)))
    e = cerca(g, r)
    assert e.scenari == () and e.classe == "SEARCH_EXHAUSTED_SUBDOMAIN"
    assert e.codici and set(e.codici) <= set(scenari.CODICI)


def test_se_l_orario_non_regge_si_sposta_nella_finestra_e_lo_si_conta() -> None:
    g, r = situazione(ASSENTE, operatore(2, segmenti=turno(GIORNO, 12, 18)))
    primo = cerca(g, r).scenari[0]
    assert len(primo.cambi) == 3 and primo.orari_cambiati == 3
    assert min(c.partenza for c in primo.cambi) >= locale(GIORNO, 12)


def test_un_ritardo_approvato_resta_fuori_e_lo_si_dice() -> None:
    g, r = situazione(ASSENTE, operatore(2))
    v = g.visite[1]
    # un ritardo di un minuto gia accettato dal paziente: la visita non si ricolloca da qui
    con = dataclasses.replace(v, fermata=dataclasses.replace(v.fermata, ritardo_s=60))
    g = dataclasses.replace(g, visite=(g.visite[0], con, g.visite[2]))
    assert dict(cerca(g, r).colpite) == {v.id: ("ritardo_approvato",)}


def test_sostituzione_intera_o_niente_con_il_motivo() -> None:
    g, r = situazione(operatore(1), operatore(2), operatore(3, (Q2,)))
    e = scenari.sostituisci([g], r, ADESSO, u(1), u(2))
    assert [c.inizio for c in e.scenari[0].cambi] == [alle(o) for o in ORE]
    assert persone(e.scenari[0]) == {u(2)} and {c.veicolo for c in e.scenari[0].cambi} == {u(50)}
    e = scenari.sostituisci([g], r, ADESSO, u(1), u(3))
    assert e.scenari == () and {m for _, ms in e.colpite for m in ms} == {"qualifica_mancante"}


def test_stessa_situazione_stesso_risultato_e_codici_solo_dall_elenco() -> None:
    g, r = situazione(ASSENTE, operatore(2), operatore(3))
    assert [s.firma for s in cerca(g, r).scenari] == [s.firma for s in cerca(g, r).scenari]
    assert set(scenari.codici_noti(["cambio_mezzo", "mai_visto"])) == {"cambio_non_approvato", "non_valutata"}


# --- Giri in ritardo o gia per strada: gli orari veri (DEC-138) ------------------------------------------------------------


def in_ritardo(g: scenari.Giro, n: int, *orari: tuple[datetime, datetime]) -> scenari.Giro:
    """Dalla visita `n`, segnalata, gli orari previsti; quelle con un orario diverso dal concordato sono da spostare."""
    fermate = list(g.giro.fermate)
    for i, (da, a) in enumerate(orari, n):
        fermate[i] = dataclasses.replace(fermate[i], previsto=giri.Previsto(da, a, i == n))
    nuovo = dataclasses.replace(g.giro, fermate=tuple(fermate))
    visite = tuple(
        dataclasses.replace(v, fermata=f, da_spostare=f.inizio_reale > f.inizio)
        for v, f in zip(g.visite, fermate, strict=True)
    )
    return scenari.Giro(nuovo, visite)


def con_giro(r: slot.Risorse, g: scenari.Giro) -> slot.Risorse:
    r = slot.con_occupazioni(r, g.giro.veicolo, g.giro.equipaggio, [g.giro.impegno_reale])
    return dataclasses.replace(r, giri=(g.giro,))


def test_tolta_la_visita_in_ritardo_le_altre_possono_restare_alla_stessa_squadra() -> None:
    g, r = situazione(operatore(1), operatore(2))
    g = in_ritardo(g, 0, (alle(9, 40), alle(10, 10)), (alle(10, 20), alle(10, 50)))
    e = cerca(g, con_giro(r, g))
    assert e.scenari, e
    prima = next(c for c in e.scenari[0].cambi if c.occorrenza.id == g.visite[0].occorrenza.id)
    assert (prima.inizio, {o for _, o in prima.assegnati}) != (alle(9), {u(1)})


def test_una_visita_dopo_quella_tolta_non_torna_in_orario_se_la_squadra_non_ci_arriva() -> None:
    g, _ = situazione(operatore(1))
    g = in_ritardo(g, 0, (alle(10, 20), alle(10, 50)), (alle(11), alle(11, 30)))
    restano = {v.id for v in g.visite[1:]}
    [(_, libera)] = giri.impegni_reali(g.giro, set(), sede(), ADESSO)
    vere = giri.catena(g.giro, restano, sede(), ADESSO)
    assert vere[0].inizio > alle(10) and vere[0].inizio >= libera


def test_squadra_in_viaggio_fra_due_visite_il_mezzo_non_e_in_sede() -> None:
    g, r = situazione(operatore(1), operatore(2), mezzi=(50,))
    adesso = alle(9, 45)  # la prima e finita alle 9:30, stanno andando alla seconda
    e = scenari.sostituisci([g], r, adesso, u(1), u(2))
    assert e.scenari == ()
    [(da, a), *_] = giri.impegni_reali(g.giro, {g.visite[0].id}, sede(), adesso)[-1:]
    assert da < adesso and a > alle(10)
