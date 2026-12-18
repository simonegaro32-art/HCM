"""Regole pure delle ricorrenze (W-REQ-003; TV-REQ-003; DEC-91): tetti con rifiuto, chiave stabile, ora legale
(Europe/Rome: 29 marzo e 25 ottobre 2026), mezzanotte, posti da catalogo piu extra. Senza database."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime

import pytest

from hcm_backend import ricorrenze as r

ROMA = "Europe/Rome"


def test_date_per_giorni_e_fine() -> None:
    d = r.genera_date([1, 3], date(2026, 6, 1), date(2026, 6, 14), None)  # lunedi 1 giugno 2026
    assert d == [date(2026, 6, 1), date(2026, 6, 3), date(2026, 6, 8), date(2026, 6, 10)]


def test_date_per_conteggio_esatto() -> None:
    d = r.genera_date([5], date(2026, 6, 1), None, 3)
    assert d == [date(2026, 6, 5), date(2026, 6, 12), date(2026, 6, 19)]


@pytest.mark.parametrize(
    ("giorni", "fine", "n", "codice"),
    [
        ([], date(2026, 7, 1), None, "giorni_non_validi"),
        ([0], date(2026, 7, 1), None, "giorni_non_validi"),
        ([8], date(2026, 7, 1), None, "giorni_non_validi"),
        ([1, 1], date(2026, 7, 1), None, "giorni_ripetuti"),
        ([1], None, None, "fine_o_conteggio"),
        ([1], date(2026, 7, 1), 3, "fine_o_conteggio"),
        ([1], date(2026, 5, 31), None, "fine_prima_dell_inizio"),
        ([2], date(2026, 6, 1), None, "nessuna_occorrenza"),
        ([1], None, 0, "conteggio_non_valido"),
    ],
)
def test_regole_mal_formate_rifiutate(
    giorni: list[int], fine: date | None, n: int | None, codice: str
) -> None:
    with pytest.raises(r.RicorrenzaRifiutata) as e:
        r.genera_date(giorni, date(2026, 6, 1), fine, n)
    assert e.value.codice == codice


def test_tetto_di_366_giorni_con_rifiuto_e_controllo_positivo() -> None:
    inizio = date(2026, 1, 1)
    ok = r.genera_date([1], inizio, date(2026, 12, 31), None)  # 365 giorni: ammesso
    assert len(ok) == 52
    ok = r.genera_date([1], date(2028, 1, 1), date(2028, 12, 31), None)  # 366 giorni (bisestile): ammesso
    assert ok
    with pytest.raises(r.RicorrenzaRifiutata) as e:
        r.genera_date([1], date(2028, 1, 1), date(2029, 1, 1), None)  # 367 giorni
    assert e.value.codice == "arco_troppo_lungo"


def test_tetto_di_200_occorrenze_con_rifiuto_e_controllo_positivo() -> None:
    assert len(r.genera_date([1, 2, 3, 4, 5, 6, 7], date(2026, 1, 1), None, 200)) == 200
    with pytest.raises(r.RicorrenzaRifiutata) as e:
        r.genera_date([1, 2, 3, 4, 5, 6, 7], date(2026, 1, 1), None, 201)
    assert e.value.codice == "troppe_occorrenze"
    # per data di fine: 366 giorni x 7 giorni = 366 date > 200, mai troncate a 200
    with pytest.raises(r.RicorrenzaRifiutata) as e:
        r.genera_date([1, 2, 3, 4, 5, 6, 7], date(2026, 1, 1), date(2026, 12, 31), None)
    assert e.value.codice == "troppe_occorrenze"
    # il conteggio che non sta nell'arco massimo e rifiutato, non troncato
    with pytest.raises(r.RicorrenzaRifiutata) as e:
        r.genera_date([1], date(2026, 1, 1), None, 100)  # 100 lunedi = 700 giorni
    assert e.value.codice == "arco_troppo_lungo"


def test_chiave_stabile() -> None:
    assert r.chiave_singola(date(2026, 6, 1)) == "s:2026-06-01"
    assert r.chiave_ricorrente(1, date(2026, 6, 1)) == "r1:2026-06-01"
    a = r.occorrenze(
        [date(2026, 6, 1)], revisione=1, fuso=ROMA, inizio_min=480, fine_min=720, durata_s=3600, modo="inizio"
    )
    b = r.occorrenze(
        [date(2026, 6, 1)], revisione=1, fuso=ROMA, inizio_min=480, fine_min=720, durata_s=3600, modo="inizio"
    )
    assert a == b and a[0].chiave == "r1:2026-06-01"
    assert (
        r.occorrenze(
            [date(2026, 6, 1)],
            revisione=None,
            fuso=ROMA,
            inizio_min=480,
            fine_min=720,
            durata_s=1,
            modo="inizio",
        )[0].chiave
        == "s:2026-06-01"
    )


def test_finestra_assoluta_ora_solare_e_legale() -> None:
    a, b = r.finestra_assoluta(date(2026, 3, 28), ROMA, 480, 720, 3600, "inizio")  # CET (+1)
    assert (a, b) == (datetime(2026, 3, 28, 7, tzinfo=UTC), datetime(2026, 3, 28, 11, tzinfo=UTC))
    a, b = r.finestra_assoluta(date(2026, 3, 30), ROMA, 480, 720, 3600, "inizio")  # CEST (+2)
    assert (a, b) == (datetime(2026, 3, 30, 6, tzinfo=UTC), datetime(2026, 3, 30, 10, tzinfo=UTC))


def test_ora_legale_fine_marzo_finestra_inesistente_rifiutata_con_le_date() -> None:
    giorno = date(2026, 3, 29)  # alle 02:00 le lancette vanno a 03:00
    with pytest.raises(r.FinestraRifiutata) as e:
        r.finestra_assoluta(giorno, ROMA, 120, 240, 1800, "inizio")  # 02:00-04:00
    assert e.value.codice == "finestra_inesistente" and e.value.date == (giorno,)
    with pytest.raises(r.FinestraRifiutata) as e:
        r.finestra_assoluta(giorno, ROMA, 60, 150, 1800, "inizio")  # fine 02:30 inesistente
    assert e.value.codice == "finestra_inesistente"
    # controllo positivo: il giorno prima e il giorno dopo la stessa finestra esiste
    r.finestra_assoluta(date(2026, 3, 28), ROMA, 120, 240, 1800, "inizio")
    r.finestra_assoluta(date(2026, 3, 30), ROMA, 120, 240, 1800, "inizio")


def test_ora_legale_fine_marzo_giornata_di_23_ore_finestra_servizio_troppo_corta() -> None:
    giorno = date(2026, 3, 29)
    # 01:00-04:00 nominali 3 ore, in realta 2: una prestazione di 3 ore non ci sta
    with pytest.raises(r.FinestraRifiutata) as e:
        r.finestra_assoluta(giorno, ROMA, 60, 240, 3 * 3600, "servizio")
    assert e.value.codice == "finestra_troppo_corta" and e.value.date == (giorno,)
    a, b = r.finestra_assoluta(giorno, ROMA, 60, 240, 2 * 3600, "servizio")  # 2 ore: ammessa
    assert (b - a).total_seconds() == 2 * 3600
    # la modalita `inizio` non richiede che la prestazione stia nella finestra
    r.finestra_assoluta(giorno, ROMA, 60, 240, 3 * 3600, "inizio")
    r.finestra_assoluta(date(2026, 3, 28), ROMA, 60, 240, 3 * 3600, "servizio")


def test_ora_legale_fine_ottobre_ora_ambigua_prima_occorrenza_e_giornata_di_25_ore() -> None:
    giorno = date(2026, 10, 25)  # alle 03:00 le lancette tornano alle 02:00
    a, b = r.finestra_assoluta(giorno, ROMA, 120, 240, 1800, "inizio")  # 02:00 ambiguo: fold=0 = CEST
    assert a == datetime(2026, 10, 25, 0, tzinfo=UTC)
    assert b == datetime(2026, 10, 25, 3, tzinfo=UTC)  # 04:00 CET
    a, b = r.finestra_assoluta(giorno, ROMA, 0, 1440, 86400, "servizio")  # il giorno dura 25 ore
    assert (b - a).total_seconds() == 25 * 3600


def test_mezzanotte_fine_giornata() -> None:
    a, b = r.finestra_assoluta(date(2026, 6, 1), ROMA, 1080, 1440, 3600, "servizio")  # 18:00-24:00
    assert b == datetime(2026, 6, 1, 22, tzinfo=UTC)  # 00:00 del 2 giugno (CEST)
    a, b = r.finestra_assoluta(date(2026, 3, 28), ROMA, 1080, 1440, 3600, "servizio")
    assert b == datetime(2026, 3, 28, 23, tzinfo=UTC)  # mezzanotte CET: 24 ore dopo il 29 e diversa
    a, b = r.finestra_assoluta(date(2026, 3, 29), ROMA, 1080, 1440, 3600, "servizio")
    assert b == datetime(2026, 3, 29, 22, tzinfo=UTC)  # mezzanotte CEST
    a, _ = r.finestra_assoluta(date(2026, 6, 1), ROMA, 0, 15, 900, "servizio")  # 00:00-00:15
    assert a == datetime(2026, 5, 31, 22, tzinfo=UTC)


def test_finestra_fuori_griglia_o_incoerente_non_ammessa() -> None:
    for inizio, fine in ((10, 60), (0, 1455), (60, 60), (120, 60), (-15, 60)):
        with pytest.raises(ValueError):
            r.finestra_assoluta(date(2026, 6, 1), ROMA, inizio, fine, 600, "inizio")


def test_occorrenze_rifiuta_tutte_le_date_interessate_insieme() -> None:
    previste = [date(2026, 3, 22), date(2026, 3, 29), date(2026, 4, 5)]
    with pytest.raises(r.FinestraRifiutata) as e:
        r.occorrenze(
            previste, revisione=1, fuso=ROMA, inizio_min=120, fine_min=240, durata_s=1800, modo="inizio"
        )
    assert e.value.date == (date(2026, 3, 29),)  # nessun troncamento: l'errore indica la data
    ok = r.occorrenze(
        previste, revisione=1, fuso=ROMA, inizio_min=180, fine_min=240, durata_s=1800, modo="inizio"
    )
    assert [o.data for o in ok] == previste


def test_posti_catalogo_piu_extra_senza_toccare_il_catalogo() -> None:
    inf, oss = uuid.uuid4(), uuid.uuid4()
    catalogo = [(inf, 2), (oss, 1)]
    p = r.posti(catalogo, [(inf, 1)])
    assert [(x.numero, x.qualifica, x.origine) for x in p] == [
        (1, inf, "catalogo"),
        (2, inf, "catalogo"),
        (3, oss, "catalogo"),
        (4, inf, "aggiuntivo"),
    ]
    assert catalogo == [(inf, 2), (oss, 1)]
    assert [x.origine for x in r.posti(catalogo, [])] == ["catalogo"] * 3
