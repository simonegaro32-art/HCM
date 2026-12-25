# ruff: noqa: E501 (testo lungo)
"""Generatore di slot (W-HUB-006, W-HUB-027; TV-STA-016, TV-VEH-003, TV-STA-008; DEC-63, DEC-93 p.5, DEC-94, DEC-98).
Regole PURE: nessun DB, orologio o rete (orologio e `adesso` iniettati). Ogni prova negativa ha il suo controllo
positivo. Date di ora legale a Europe/Rome nel 2031: 30/3 (salto) e 26/10 (ora doppia)."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest

from hcm_backend import slot
from hcm_backend.fattibilita import Margine
from hcm_backend.idoneita import DotazioneOperatore, RuoloRichiesto
from tests.slot_ambiente import (
    ADESSO,
    FUSO,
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

ROMA = ZoneInfo(FUSO)


def _locali(orari: list[datetime]) -> list[str]:
    return [o.astimezone(ROMA).strftime("%H:%M") for o in orari]


# --- griglia -------------------------------------------------------------------------------------------


def test_griglia_di_15_minuti_modo_inizio_estremo_finale_escluso() -> None:
    o = occorrenza(da=(9, 0), a=(10, 0))
    orari = slot.orari_griglia(o.inizio_finestra, o.fine_finestra, o.durata_s, "inizio", FUSO)
    assert _locali(orari) == ["09:00", "09:15", "09:30", "09:45"]  # 10:00 escluso: l'arrivo e in [ws, we)


def test_griglia_modo_servizio_tutta_la_prestazione_nella_finestra() -> None:
    o = occorrenza(da=(9, 0), a=(10, 0), durata_s=1800)
    orari = slot.orari_griglia(o.inizio_finestra, o.fine_finestra, o.durata_s, "servizio", FUSO)
    assert _locali(orari) == ["09:00", "09:15", "09:30"]  # 09:30 + 30 min = 10:00 compreso; 09:45 no
    assert "09:45" in _locali(
        slot.orari_griglia(o.inizio_finestra, o.fine_finestra, o.durata_s, "inizio", FUSO)
    )  # controllo


def test_ora_legale_primavera_l_ora_inesistente_e_saltata() -> None:
    g = date(2031, 3, 30)  # alle 02:00 locali si passa alle 03:00
    ws, we = locale(g, 1, 0), locale(g, 4, 0)
    assert we - ws == timedelta(hours=2)  # un'ora in meno
    assert _locali(slot.orari_griglia(ws, we, 1800, "inizio", FUSO)) == [
        "01:00", "01:15", "01:30", "01:45", "03:00", "03:15", "03:30", "03:45",
    ]  # fmt: skip
    g2 = date(2031, 3, 29)  # il giorno prima nulla e saltato (controllo positivo)
    assert len(slot.orari_griglia(locale(g2, 1), locale(g2, 4), 1800, "inizio", FUSO)) == 12


def test_ora_legale_autunno_l_ora_doppia_vale_una_volta_la_prima() -> None:
    g = date(2031, 10, 26)  # alle 03:00 CEST si torna alle 02:00 CET: 02:00-02:59 due volte
    ws, we = locale(g, 1, 0), locale(g, 4, 0)
    assert we - ws == timedelta(hours=4)  # un'ora in piu
    orari = slot.orari_griglia(ws, we, 1800, "inizio", FUSO)
    assert _locali(orari) == [
        f"{h:02d}:{m:02d}" for h in (1, 2, 3) for m in (0, 15, 30, 45)
    ]  # nessun doppione
    due_e_mezza = next(o for o in orari if o.astimezone(ROMA).strftime("%H:%M") == "02:30")
    assert due_e_mezza.hour == 0 and due_e_mezza.minute == 30  # fold=0: la prima occorrenza (CEST = UTC+2)
    assert len(orari) == len(set(orari))


def test_mezzanotte_la_finestra_fino_alle_24_non_include_00_00_del_giorno_dopo() -> None:
    o = occorrenza(da=(23, 0), a=(24, 0))
    assert o.fine_finestra == locale(GIORNO + timedelta(days=1), 0)
    assert _locali(slot.orari_griglia(o.inizio_finestra, o.fine_finestra, 1800, "inizio", FUSO)) == [
        "23:00",
        "23:15",
        "23:30",
        "23:45",
    ]
    assert _locali(slot.orari_griglia(o.inizio_finestra, o.fine_finestra, 1800, "servizio", FUSO)) == [
        "23:00",
        "23:15",
        "23:30",
    ]
    # a cavallo di mezzanotte: la griglia attraversa i due giorni locali
    ws = locale(GIORNO, 23, 30)
    assert _locali(slot.orari_griglia(ws, ws + timedelta(hours=1), 600, "inizio", FUSO)) == [
        "23:30",
        "23:45",
        "00:00",
        "00:15",
    ]


def test_mai_nel_passato() -> None:
    o = occorrenza(da=(9, 0), a=(11, 0))
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    adesso = locale(GIORNO, 10, 0)  # 10:00: l'arrivo delle 10:00 e ammesso (non nel passato), le 09:45 no
    e = slot.cerca(o, r, adesso, OrologioFinto())
    assert e.slot and min(s.inizio for s in e.slot) >= adesso
    assert (
        min(s.inizio for s in slot.cerca(o, r, ADESSO, OrologioFinto()).slot) < adesso
    )  # controllo positivo


# --- ricerca di base -----------------------------------------------------------------------------------


def _base() -> tuple[slot.Occorrenza, slot.Risorse]:
    return occorrenza(), risorse((operatore(1),), (mezzo(50, "A"),))


def test_blocco_sede_domicilio_sede_con_margine_e_preparazione() -> None:
    o = occorrenza(da=(10, 0), a=(10, 15))
    r = risorse((operatore(1),), (mezzo(50, "A"),), margine=Margine(True, 10, 5, 20), preparazione=7)
    (s,) = slot.cerca(o, r, ADESSO, OrologioFinto()).slot
    assert (s.andata_min, s.ritorno_min) == (10, 9)  # matrice finta fuori punta
    assert (s.margine_andata_min, s.margine_ritorno_min) == (5, 5)  # 10 % arrotondato per eccesso, minimo 5
    assert s.partenza == s.inizio - timedelta(minutes=10 + 5 + 7)  # andata + margine + preparazione
    assert s.rientro == s.fine + timedelta(minutes=9 + 5)  # DEC-63: ritorno + margine
    assert s.fine - s.inizio == timedelta(seconds=o.durata_s)  # durata mai arrotondata
    assert s.costo == 10 + 9  # minuti di viaggio interi, senza margine


def test_ordine_per_costo_poi_orario_e_cinque_visibili_con_cursore() -> None:
    o, r = occorrenza(da=(10, 0), a=(13, 0)), None
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    e = slot.cerca(o, r, ADESSO, OrologioFinto())
    assert e.classe == "FEASIBLE" and len(e.slot) == 12
    assert [s.inizio for s in e.slot] == sorted(s.inizio for s in e.slot)  # costo uguale: per orario
    prima, cur = slot.pagina(e, 0)
    assert len(prima) == 5 and cur == 5
    seconda, cur = slot.pagina(e, cur)
    assert len(seconda) == 5 and cur == 10
    ultima, cur = slot.pagina(e, cur)
    assert len(ultima) == 2 and cur is None
    assert {s.inizio for s in (*prima, *seconda, *ultima)} == {s.inizio for s in e.slot}


def test_il_costo_ordina_prima_dell_orario_fascia_di_punta() -> None:
    # finestra 06:00-10:00: nelle fasce 7-9 il viaggio costa il 20 % in piu, quindi gli orari di punta vengono dopo
    o = occorrenza(da=(6, 0), a=(10, 0))
    r = risorse((operatore(1, segmenti=turno(GIORNO, 5, 20)),), (mezzo(50, "A"),))
    e = slot.cerca(o, r, ADESSO, OrologioFinto())
    costi = [s.costo for s in e.slot]
    assert costi == sorted(costi) and len(set(costi)) > 1  # almeno due costi diversi: la punta pesa
    assert e.slot[0].inizio.astimezone(ROMA).hour not in (7, 8)  # il migliore e fuori punta
    assert any(
        s.inizio.astimezone(ROMA).hour in (7, 8) for s in e.slot[5:]
    )  # gli orari di punta sono in coda


def test_al_piu_cinquanta_slot_conservati() -> None:
    o = occorrenza(da=(0, 0), a=(24, 0))  # 96 orari
    r = risorse((operatore(1, segmenti=turno(GIORNO, 0, 23)),), (mezzo(50, "A"),))
    e = slot.cerca(o, r, ADESSO, OrologioFinto())
    assert len(e.slot) == slot.CONSERVATI == 50 and e.classe == "FEASIBLE"


def test_festivo_con_turno_ha_slot_senza_turno_nessuno_nessun_calendario_festivo() -> None:
    festa = date(2031, 6, 2)  # Festa della Repubblica
    o = occorrenza(giorno=festa, da=(9, 0), a=(11, 0))
    con = risorse((operatore(1, segmenti=turno(festa, 8, 18)),), (mezzo(50, "A"),))
    senza = risorse((operatore(1, segmenti=()),), (mezzo(50, "A"),))
    assert slot.cerca(o, con, ADESSO, OrologioFinto()).slot  # W-HUB-027: il turno basta
    e = slot.cerca(o, senza, ADESSO, OrologioFinto())
    assert not e.slot and e.classe == "SEARCH_EXHAUSTED_SUBDOMAIN" and e.scarti == {"fuori_turno": 8}


# --- chiusure di M05 -----------------------------------------------------------------------------------


def test_tv_sta_016_il_rientro_oltre_il_turno_toglie_gli_orari_tardivi() -> None:
    o = occorrenza(da=(9, 0), a=(12, 0), durata_s=1800)
    r = risorse((operatore(1, segmenti=turno(GIORNO, 8, 11)),), (mezzo(50, "A"),))
    e = slot.cerca(o, r, ADESSO, OrologioFinto())
    fine_turno = locale(GIORNO, 11)
    assert e.slot and all(s.rientro <= fine_turno for s in e.slot)
    ultimo = max(s.inizio for s in e.slot)
    assert (
        ultimo.astimezone(ROMA).strftime("%H:%M") == "10:15"
    )  # 10:15 + 30' + 9' = 10:54; 10:30 rientra alle 11:09
    assert e.scarti.get("rientro_oltre_turno", 0) > 0  # il servizio finisce nel turno ma il ritorno no
    assert (
        e.scarti.get("fuori_turno", 0) > 0
    )  # dopo le 10:30 + ... fino a 12:00 il servizio e fuori dal turno


def test_pausa_non_si_attraversa() -> None:
    o = occorrenza(da=(9, 0), a=(14, 0))
    r = risorse((operatore(1, segmenti=turno(GIORNO, 8, 17, pausa=(11, 12))),), (mezzo(50, "A"),))
    e = slot.cerca(o, r, ADESSO, OrologioFinto())
    assert all(not (s.partenza < locale(GIORNO, 12) and locale(GIORNO, 11) < s.rientro) for s in e.slot)
    assert e.scarti.get("in_pausa", 0) > 0 and e.slot


def test_tv_veh_003_equipaggio_comune_un_mezzo_due_professionisti() -> None:
    req = (RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1))
    o = occorrenza(requisiti=req, da=(10, 0), a=(11, 0))
    ops = (operatore(1, (Q1,), guida=False), operatore(2, (Q2,)), operatore(3, (Q1,)))
    r = risorse(ops, (mezzo(50, "A"), mezzo(51, "B")))
    (*_, s) = slot.cerca(o, r, ADESSO, OrologioFinto()).slot
    assert len(s.assegnati) == 2 and s.veicolo == u(50)  # un solo mezzo per tutti: il blocco e uno
    assert {q.qualification_id for q, _ in s.assegnati} == {Q1, Q2}
    assert s.conducente in s.operatori
    # il blocco ha lo stesso arrivo per tutti: equipaggio comune secondo le regole di M05
    from hcm_backend.equipaggi import Blocco, Presenza, VisitaCongiunta, verifica_visita_congiunta

    blocco = Blocco(u(7), u(900), s.veicolo, s.operatori, s.partenza, s.rientro, u(900), u(900))
    vis = VisitaCongiunta(
        u(8), s.inizio, s.fine, s.operatori, tuple(Presenza(op, u(7), s.inizio) for op in s.operatori)
    )
    esito = verifica_visita_congiunta(vis, [blocco])
    assert esito.valida and esito.modalita == "equipaggio_comune"


def test_tv_sta_008_la_continuita_e_lo_spareggio_poi_l_id() -> None:
    ops = (operatore(1), operatore(2), operatore(3))
    r = risorse(ops, (mezzo(50, "A"),))
    senza = slot.cerca(occorrenza(), r, ADESSO, OrologioFinto()).slot[0]
    assert senza.operatori == {u(1)} and senza.continuita == 0  # nessun riferimento: l'id piu basso
    con = slot.cerca(occorrenza(preferiti=frozenset({u(3)})), r, ADESSO, OrologioFinto()).slot[0]
    assert con.operatori == {u(3)} and con.continuita == 1  # stesso costo e orario: vince chi ha continuita
    assert (con.costo, con.inizio) == (senza.costo, senza.inizio)  # la continuita non cambia il costo
    # il preferito non e mai forzato se non e idoneo: resta l'id piu basso
    inidoneo = risorse((operatore(1), operatore(3, (Q2,))), (mezzo(50, "A"),))
    assert slot.cerca(occorrenza(preferiti=frozenset({u(3)})), inidoneo, ADESSO, OrologioFinto()).slot[
        0
    ].operatori == {u(1)}


def test_continuita_con_due_posti_i_preferiti_prima_poi_gli_altri() -> None:
    req = (RuoloRichiesto(Q1, 2),)
    ops = (operatore(1), operatore(2), operatore(3))
    r = risorse(ops, (mezzo(50, "A"),))
    s = slot.cerca(occorrenza(requisiti=req, preferiti=frozenset({u(3)})), r, ADESSO, OrologioFinto()).slot[0]
    assert s.operatori == {u(1), u(3)} and s.continuita == 1


def test_guida_mancante_e_conducente_forzato() -> None:
    nessuno = risorse((operatore(1, guida=False), operatore(2, guida=False)), (mezzo(50, "A"),))
    e = slot.cerca(occorrenza(), nessuno, ADESSO, OrologioFinto())
    assert not e.slot and e.scarti == {"guida_mancante": 12} and e.classe == "SEARCH_EXHAUSTED_SUBDOMAIN"
    # controllo positivo: un conducente c'e fra gli idonei ma non e quello scelto per primo
    uno = risorse((operatore(1, guida=False), operatore(2)), (mezzo(50, "A"),))
    s = slot.cerca(occorrenza(), uno, ADESSO, OrologioFinto()).slot[0]
    assert s.operatori == {u(2)} and s.conducente == u(2)
    # due posti: il conducente deve occupare uno dei posti, l'altro lo copre chi non guida
    due = risorse((operatore(1, guida=False), operatore(2, guida=False), operatore(3)), (mezzo(50, "A"),))
    s2 = slot.cerca(occorrenza(requisiti=(RuoloRichiesto(Q1, 2),)), due, ADESSO, OrologioFinto()).slot[0]
    assert u(3) in s2.operatori and s2.conducente == u(3) and len(s2.operatori) == 2


def test_veicolo_e_qualifica_codici_di_scarto() -> None:
    o = occorrenza(da=(10, 0), a=(11, 0))
    occupato = (locale(GIORNO, 0), locale(GIORNO, 23))
    senza_mezzo = risorse(
        (operatore(1),), (mezzo(50, "A", occupazioni=(occupato,)), mezzo(51, "B", stato="non_attivo"))
    )
    e = slot.cerca(o, senza_mezzo, ADESSO, OrologioFinto())
    assert not e.slot and e.scarti == {"veicolo_indisponibile": 4}
    assert slot.cerca(
        o, risorse((operatore(1),), (mezzo(50, "A"),)), ADESSO, OrologioFinto()
    ).slot  # controllo positivo
    senza_qualifica = risorse((operatore(1, (Q2,)),), (mezzo(50, "A"),))
    assert slot.cerca(o, senza_qualifica, ADESSO, OrologioFinto()).scarti == {"qualifica_mancante": 4}
    spento = risorse((operatore(1, attivo=False),), (mezzo(50, "A"),))
    assert slot.cerca(o, spento, ADESSO, OrologioFinto()).scarti == {"qualifica_mancante": 4}


def test_operatore_occupato_sovrapposizione() -> None:
    occ_op = (locale(GIORNO, 10, 0), locale(GIORNO, 10, 40))
    r = risorse((operatore(1, occupazioni=(occ_op,)),), (mezzo(50, "A"),))
    e = slot.cerca(occorrenza(da=(10, 0), a=(11, 0)), r, ADESSO, OrologioFinto())
    assert e.scarti.get("sovrapposizione", 0) > 0
    assert all(s.partenza >= occ_op[1] or s.rientro <= occ_op[0] for s in e.slot)


# --- dati non disponibili e tetto ----------------------------------------------------------------------


def test_coordinate_assenti_data_unavailable_mai_zero() -> None:
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    senza_domicilio = slot.cerca(occorrenza(domicilio=None), r, ADESSO, OrologioFinto())
    assert (senza_domicilio.classe, senza_domicilio.slot) == ("DATA_UNAVAILABLE", ())
    assert senza_domicilio.scarti == {"dati_non_disponibili": 1}
    senza_sede = slot.cerca(
        occorrenza(), risorse((operatore(1),), (mezzo(50, "A"),), coordinate=None), ADESSO, OrologioFinto()
    )
    assert senza_sede.classe == "DATA_UNAVAILABLE" and not senza_sede.slot
    assert slot.cerca(occorrenza(), r, ADESSO, OrologioFinto()).classe == "FEASIBLE"  # controllo positivo


def test_tetto_di_cinque_secondi_con_orologio_finto() -> None:
    o = occorrenza(da=(9, 0), a=(12, 0))
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    # ogni lettura vale 2 secondi: dopo l'avvio (0) si esaminano gli orari a 2 s e 4 s, poi 6 s > 5 s: si ferma
    e = slot.cerca(o, r, ADESSO, OrologioFinto(2.0))
    assert e.classe == "TIME_LIMIT_FEASIBLE" and e.esaminati == 2 and len(e.slot) == 2
    # nessuno slot fra quelli esaminati: TIME_LIMIT_NO_SOLUTION (non prova l'infattibilita)
    tardi = risorse((operatore(1, segmenti=turno(GIORNO, 11, 18)),), (mezzo(50, "A"),))
    e2 = slot.cerca(o, tardi, ADESSO, OrologioFinto(2.0))
    assert e2.classe == "TIME_LIMIT_NO_SOLUTION" and not e2.slot and e2.esaminati == 2
    # senza ritardo l'esame e completo
    assert slot.cerca(o, r, ADESSO, OrologioFinto(0.0)).classe == "FEASIBLE"
    presto = occorrenza(da=(9, 0), a=(10, 30))
    assert slot.cerca(presto, tardi, ADESSO, OrologioFinto(0.0)).classe == "SEARCH_EXHAUSTED_SUBDOMAIN"


def test_mai_optimal_ne_infeasible_proven() -> None:
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    classi = {
        slot.cerca(occorrenza(), r, ADESSO, OrologioFinto()).classe,
        slot.cerca(occorrenza(domicilio=None), r, ADESSO, OrologioFinto()).classe,
        slot.cerca(occorrenza(), risorse((), ()), ADESSO, OrologioFinto()).classe,
    }
    assert classi == {"FEASIBLE", "DATA_UNAVAILABLE", "SEARCH_EXHAUSTED_SUBDOMAIN"}
    assert not classi & {"OPTIMAL", "INFEASIBLE_PROVEN"}


# --- dotazioni (DEC-93 p.5) ---------------------------------------------------------------------------


def test_dotazione_condivisa_solo_avviso_mai_esclusione() -> None:
    tipo = u(2001)
    o = occorrenza(requisiti=(RuoloRichiesto(Q1, 2),), dotazioni=(tipo,), da=(10, 0), a=(10, 30))
    senza = risorse((operatore(1), operatore(2)), (mezzo(50, "A"),))
    s = slot.cerca(o, senza, ADESSO, OrologioFinto()).slot[0]
    assert s.dotazioni_mancanti == (tipo,)  # avviso, lo slot c'e
    ha = operatore(2)
    ha = ha.__class__(**{**ha.__dict__, "dotazioni": (DotazioneOperatore(tipo, date(2020, 1, 1)),)})
    con = risorse((operatore(1), ha), (mezzo(50, "A"),))
    s2 = slot.cerca(o, con, ADESSO, OrologioFinto()).slot[0]
    assert s2.dotazioni_mancanti == ()  # basta un membro: la dotazione e dell'intera visita


# --- date alternative e serie ---------------------------------------------------------------------------


def test_date_alternative_le_piu_vicine_prima_e_dopo_senza_altre_occorrenze_della_riga() -> None:
    o = occorrenza(da=(9, 0), a=(10, 0))

    def del_giorno(g: date) -> slot.Risorse:
        return risorse((operatore(1, segmenti=turno(g, 8, 18)),), (mezzo(50, "A"),))

    occupate = {GIORNO + timedelta(days=2)}
    alt = slot.date_alternative(o, (540, 600), FUSO, occupate, del_giorno, ADESSO, OrologioFinto())
    # oggi e il 1 giugno alle 10 e la visita il 3: il giorno prima (oggi la finestra e passata), poi fino a sette dopo
    vicine = [GIORNO + timedelta(days=k) for k in (-1, 1, 2, 3, 4, 5, 6, 7)]
    assert [a.giorno for a in alt] == [g for g in vicine if g not in occupate]
    assert all(a.esito.slot and a.esito.classe == "FEASIBLE" for a in alt)
    assert GIORNO + timedelta(days=8) not in [a.giorno for a in alt]  # oltre i 7 giorni
    # senza turno quel giorno la data non e proposta
    senza_turno = slot.date_alternative(
        o,
        (540, 600),
        FUSO,
        (),
        lambda g: risorse((operatore(1, segmenti=()),), (mezzo(50, "A"),)),
        ADESSO,
        OrologioFinto(),
    )
    assert senza_turno == []


def test_date_alternative_salta_la_finestra_inesistente_dell_ora_legale() -> None:
    o = occorrenza(giorno=date(2031, 3, 29), da=(2, 0), a=(3, 0), durata_s=900)
    alt = slot.date_alternative(
        o,
        (120, 180),
        FUSO,
        (),
        lambda g: risorse((operatore(1, segmenti=turno(g, 0, 23)),), (mezzo(50, "A"),)),
        datetime(2031, 3, 1, tzinfo=UTC),
        OrologioFinto(),
    )
    assert alt, "controllo positivo: le altre date hanno slot"
    assert date(2031, 3, 30) not in [a.giorno for a in alt]  # 02:00-03:00 non esiste: data saltata
    assert date(2031, 3, 31) in [a.giorno for a in alt]


def test_serie_le_scelte_occupano_le_risorse_per_le_successive_e_le_scoperte_restano() -> None:
    g1, g2 = GIORNO, GIORNO + timedelta(days=1)
    stesso_giorno = [
        occorrenza(1, giorno=g1, da=(10, 0), a=(10, 15)),
        occorrenza(2, giorno=g1, da=(10, 0), a=(10, 15)),
        occorrenza(3, giorno=g2, da=(10, 0), a=(10, 15)),
    ]
    ops = (operatore(1, segmenti=(*turno(g1, 8, 18), *turno(g2, 8, 18))),)
    r = risorse(ops, (mezzo(50, "A"),))
    scelte = slot.serie(stesso_giorno, r, ADESSO, OrologioFinto())
    assert [s.occorrenza for s in scelte] == [u(1), u(2), u(3)]  # ordine di data e id
    assert scelte[0].slot is not None and scelte[2].slot is not None
    assert scelte[1].slot is None and scelte[1].codici  # la seconda non ha risorse: scoperta con i codici
    assert scelte[1].classe == "SEARCH_EXHAUSTED_SUBDOMAIN"
    # con una finestra piu larga la seconda trova un orario che non si sovrappone alla prima
    larga = [occorrenza(1, giorno=g1, da=(10, 0), a=(12, 0)), occorrenza(2, giorno=g1, da=(10, 0), a=(12, 0))]
    a, b = (x.slot for x in slot.serie(larga, r, ADESSO, OrologioFinto()))
    assert a is not None and b is not None
    assert b.partenza >= a.rientro or b.rientro <= a.partenza  # stesso operatore e stesso mezzo: mai insieme


def test_il_tetto_e_una_scadenza_condivisa_dalla_serie() -> None:
    giorni = [GIORNO + timedelta(days=k) for k in range(3)]
    ops = (operatore(1, segmenti=tuple(x for g in giorni for x in turno(g, 8, 18))),)
    r = risorse(ops, (mezzo(50, "A"),))
    occ = [occorrenza(k + 1, giorno=g, da=(9, 0), a=(12, 0)) for k, g in enumerate(giorni)]
    # controllo positivo: senza ritardo tutte le occorrenze sono coperte
    assert [x.classe for x in slot.serie(occ, r, ADESSO, OrologioFinto(0.0))] == ["FEASIBLE"] * 3
    # ogni lettura vale 1 s e la scadenza e a 5 s DALL'AVVIO DELLA SERIE: la prima occorrenza consuma il tetto,
    # le altre non hanno piu tempo (con 5 s per ogni chiamata ne avrebbero avuto altri 5 ciascuna)
    orologio = OrologioFinto(1.0)
    scelte = slot.serie(occ, r, ADESSO, orologio)
    assert [x.classe for x in scelte] == [
        "TIME_LIMIT_FEASIBLE",
        "TIME_LIMIT_NO_SOLUTION",
        "TIME_LIMIT_NO_SOLUTION",
    ]
    assert scelte[0].slot is not None and scelte[1].slot is None and scelte[2].slot is None
    assert orologio.letture <= 9  # nessuna ricerca prosegue oltre la scadenza


def test_il_tetto_e_una_scadenza_condivisa_dalle_date_alternative() -> None:
    o = occorrenza(da=(9, 0), a=(12, 0))

    def del_giorno(g: date) -> slot.Risorse:
        return risorse((operatore(1, segmenti=turno(g, 8, 18)),), (mezzo(50, "A"),))

    libere = slot.date_alternative(o, (540, 720), FUSO, (), del_giorno, ADESSO, OrologioFinto(0.0))
    assert len(libere) == 9 and all(a.esito.classe == "FEASIBLE" for a in libere)  # controllo positivo
    lente = slot.date_alternative(o, (540, 720), FUSO, (), del_giorno, ADESSO, OrologioFinto(1.0))
    assert [a.giorno for a in lente] == [GIORNO - timedelta(days=1)]  # solo la prima data entra nei 5 s
    assert lente[0].esito.classe == "TIME_LIMIT_FEASIBLE"


def test_serie_non_modifica_le_risorse_in_ingresso() -> None:
    r = risorse((operatore(1),), (mezzo(50, "A"),))
    prima = (r.operatori[0].occupazioni, r.mezzi[0].dati.occupazioni)
    slot.serie([occorrenza(1), occorrenza(2)], r, ADESSO, OrologioFinto())
    assert (r.operatori[0].occupazioni, r.mezzi[0].dati.occupazioni) == prima == ((), ())


def test_occorrenza_non_valida_rifiutata() -> None:
    with pytest.raises(ValueError):
        occorrenza(da=(12, 0), a=(9, 0))
    with pytest.raises(ValueError):
        occorrenza(durata_s=0)
    assert uuid.UUID(int=1) == u(1) and PUNTO_CASA is not None  # controllo positivo dei costruttori
