"""Regole pure dei turni (W-STA-005; REQ-STA-005, CA-STA-005-01, TV-STA-005, GX-STA-005, BR-RES-002, DAT-004).

Senza database. Provati: normalizzazione (due intervalli di lavoro con pausa, adiacenti uniti, pausa tolta dal
lavoro, errori con l'indice del segmento), oracolo `attivita_ammessa` (visita che attraversa la pausa o la
lacuna, che termina nella pausa o oltre il turno: esclusa; nessun turno = nessuna attivita), ore locali con i
cambi d'ora legale (giorno di 23 e 25 ore, ora inesistente rifiutata, ora ripetuta = prima occorrenza) e sede
effettiva con un trasferimento a meta giornata. Dati sintetici."""

from __future__ import annotations

import uuid
import zoneinfo
from datetime import UTC, date, datetime, timedelta

import pytest

from hcm_backend.turni import (
    SegmentiNonValidi,
    Segmento,
    attivita_ammessa,
    confini_giorno,
    intervalli_effettivi,
    istante_locale,
    normalizza,
)

ROMA = zoneinfo.ZoneInfo("Europe/Rome")
G = date(2030, 1, 8)


def h(ora: str, giorno: date = G) -> datetime:
    return istante_locale(giorno, ora, ROMA)


def test_ore_locali_in_utc_e_mezzanotte_del_giorno_dopo() -> None:
    assert h("08:00") == datetime(2030, 1, 8, 7, 0, tzinfo=UTC)  # inverno: UTC+1
    assert h("08:00", date(2030, 7, 8)) == datetime(2030, 7, 8, 6, 0, tzinfo=UTC)  # estate: UTC+2
    assert h("24:00") == datetime(2030, 1, 8, 23, 0, tzinfo=UTC)


def test_cambi_d_ora_legale_giorni_di_23_e_25_ore() -> None:
    legale, solare = date(2030, 3, 31), date(2030, 10, 27)
    a, b = confini_giorno(legale, ROMA)
    assert b - a == timedelta(hours=23)
    a, b = confini_giorno(solare, ROMA)
    assert b - a == timedelta(hours=25)
    with pytest.raises(ValueError, match="ora_inesistente"):
        istante_locale(legale, "02:30", ROMA)
    # 02:30 si ripete al ritorno all'ora solare: vale la prima occorrenza (ancora UTC+2)
    assert istante_locale(solare, "02:30", ROMA) == datetime(2030, 10, 27, 0, 30, tzinfo=UTC)
    # un turno 00:00-06:00 del giorno di 25 ore dura 7 ore reali
    segmenti = normalizza([("lavoro", h("00:00", solare), h("06:00", solare))])
    assert segmenti[0].fine - segmenti[0].inizio == timedelta(hours=7)


def test_fuso_con_mezzanotte_inesistente_confini_senza_errore() -> None:
    santiago = zoneinfo.ZoneInfo("America/Santiago")  # in Cile l'ora legale inizia a mezzanotte
    giorni = [date(2030, 1, 1) + timedelta(days=i) for i in range(366)]
    senza_mezzanotte = []
    for g in giorni:
        try:
            istante_locale(g, "00:00", santiago)
        except ValueError:
            senza_mezzanotte.append(g)
    assert senza_mezzanotte  # il caso esiste davvero nel fuso
    a, b = confini_giorno(senza_mezzanotte[0], santiago)
    assert b - a == timedelta(hours=23)
    assert a.astimezone(santiago).hour == 1  # il giorno comincia all'01:00 locale


def test_tv_sta_005_due_intervalli_con_pausa_normalizzati() -> None:
    segmenti = normalizza(
        [
            ("lavoro", h("08:00"), h("12:00")),
            ("pausa", h("10:00"), h("10:15")),
            ("lavoro", h("15:00"), h("19:00")),
        ]
    )
    assert segmenti == [
        Segmento(h("08:00"), h("10:00"), "lavoro"),
        Segmento(h("10:00"), h("10:15"), "pausa"),
        Segmento(h("10:15"), h("12:00"), "lavoro"),
        Segmento(h("15:00"), h("19:00"), "lavoro"),
    ]


def test_lavori_adiacenti_uniti_e_pausa_a_cavallo_del_punto_di_unione() -> None:
    segmenti = normalizza(
        [
            ("lavoro", h("12:00"), h("16:00")),
            ("lavoro", h("08:00"), h("12:00")),
            ("pausa", h("11:45"), h("12:30")),
        ]
    )
    assert segmenti == [
        Segmento(h("08:00"), h("11:45"), "lavoro"),
        Segmento(h("11:45"), h("12:30"), "pausa"),
        Segmento(h("12:30"), h("16:00"), "lavoro"),
    ]


def test_nessun_segmento_nessun_turno_e_nessun_turno_standard() -> None:
    assert normalizza([]) == []
    assert not attivita_ammessa([], h("09:00"), h("10:00"))


@pytest.mark.parametrize(
    ("ingresso", "codice", "indice"),
    [
        ([("lavoro", "10:00", "09:00")], "fine_prima_inizio", 0),
        ([("lavoro", "08:00", "12:00"), ("lavoro", "11:00", "14:00")], "lavori_sovrapposti", 1),
        ([("pausa", "10:00", "10:30")], "pausa_fuori_lavoro", 0),
        (
            [("lavoro", "08:00", "12:00"), ("lavoro", "15:00", "19:00"), ("pausa", "13:00", "14:00")],
            "pausa_fuori_lavoro",
            2,
        ),
        ([("lavoro", "08:00", "12:00"), ("pausa", "11:30", "12:30")], "pausa_fuori_lavoro", 1),
        ([("lavoro", "08:00", "12:00"), ("pausa", "08:00", "08:30")], "pausa_al_bordo", 1),
        ([("lavoro", "08:00", "12:00"), ("pausa", "11:30", "12:00")], "pausa_al_bordo", 1),
        (
            [("lavoro", "08:00", "12:00"), ("pausa", "09:00", "10:00"), ("pausa", "09:30", "10:30")],
            "pause_sovrapposte",
            2,
        ),
    ],
)
def test_segmenti_non_validi_con_codice_e_indice(
    ingresso: list[tuple[str, str, str]], codice: str, indice: int
) -> None:
    grezzi = [(t, h(a), h(b)) for t, a, b in ingresso]
    with pytest.raises(SegmentiNonValidi) as err:
        normalizza(grezzi)  # type: ignore[arg-type]
    assert (err.value.codice, err.value.indice) == (codice, indice)


def test_ca_sta_005_01_e_gx_sta_005_visite_che_violano_l_intervallo_escluse() -> None:
    segmenti = normalizza(
        [
            ("lavoro", h("08:00"), h("12:00")),
            ("pausa", h("10:00"), h("10:30")),
            ("lavoro", h("15:00"), h("19:00")),
        ]
    )
    # dentro un segmento di lavoro, anche agli estremi semiaperti
    assert attivita_ammessa(segmenti, h("08:00"), h("10:00"))
    assert attivita_ammessa(segmenti, h("10:30"), h("12:00"))
    assert attivita_ammessa(segmenti, h("15:00"), h("19:00"))
    # attraversa la pausa manuale o la lacuna del turno spezzato
    assert not attivita_ammessa(segmenti, h("09:30"), h("10:45"))
    assert not attivita_ammessa(segmenti, h("11:30"), h("15:30"))
    # termina nella pausa, o richiede il rientro oltre il turno
    assert not attivita_ammessa(segmenti, h("09:30"), h("10:15"))
    assert not attivita_ammessa(segmenti, h("18:30"), h("19:15"))
    # tutta nella pausa o fuori dal turno
    assert not attivita_ammessa(segmenti, h("10:00"), h("10:30"))
    assert not attivita_ammessa(segmenti, h("06:00"), h("07:00"))
    with pytest.raises(ValueError):
        attivita_ammessa(segmenti, h("09:00"), h("09:00"))


def test_sede_effettiva_con_trasferimento_a_meta_giornata() -> None:
    origine, destinazione = uuid.uuid4(), uuid.uuid4()
    giorno = confini_giorno(G, ROMA)
    assegnazioni = [(h("13:00"), h("13:00", G + timedelta(days=3)), destinazione)]
    assert intervalli_effettivi(origine, assegnazioni, giorno, origine) == [(giorno[0], h("13:00"))]
    assert intervalli_effettivi(origine, assegnazioni, giorno, destinazione) == [(h("13:00"), giorno[1])]
    assert intervalli_effettivi(origine, [], giorno, destinazione) == []
    # due assegnazioni contigue verso la stessa sede: un unico intervallo
    contigue = [(h("08:00"), h("12:00"), destinazione), (h("12:00"), h("18:00"), destinazione)]
    assert intervalli_effettivi(origine, contigue, giorno, destinazione) == [(h("08:00"), h("18:00"))]
