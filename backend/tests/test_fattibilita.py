"""TV-STA-016 e TV-STA-014 (parte di dominio, W-STA-016, W-STA-014; DEC-80): fattibilita entro il turno e
impatti di un nuovo import sugli impegni gia pianificati. Prove pure: le visite reali arrivano in M06;
import, prevalenza e concorrenza sono provati con PostgreSQL in `test_turni_import_api.py`."""

from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import pytest

from hcm_backend.fattibilita import (
    CODICI,
    SENZA_MARGINE,
    Impatto,
    ImpegnoOperatore,
    Margine,
    Visita,
    impatti_import,
    occupazione,
    verifica_entro_turno,
)
from hcm_backend.turni import Segmento, normalizza

GIORNO = date(2030, 1, 7)
MIN = timedelta(minutes=1)


def t(ora: str) -> datetime:
    h, m = (int(x) for x in ora.split(":"))
    return datetime(2030, 1, 7, h, m, tzinfo=UTC)


def turno(*voci: tuple[str, str, str]) -> list[Segmento]:
    return normalizza([(tipo, t(da), t(a)) for tipo, da, a in voci])  # type: ignore[misc]


# 08:00-14:00 con pausa 11:00-11:30
MATTINA = turno(("lavoro", "08:00", "14:00"), ("pausa", "11:00", "11:30"))
# turno spezzato 08:00-12:00 e 15:00-18:00
SPEZZATO = turno(("lavoro", "08:00", "12:00"), ("lavoro", "15:00", "18:00"))


def visita(da: str, a: str, andata: int = 0, ritorno: int = 0) -> Visita:
    return Visita(t(da), t(a), andata, ritorno)


def test_ca_sta_016_rientro_oltre_turno_rifiutato_e_rientro_entro_turno_ammesso() -> None:
    # visita 13:00-13:40 nel turno, rientro di 30 minuti: termina alle 14:10, oltre il turno (SC-03-02)
    assert verifica_entro_turno(MATTINA, visita("13:00", "13:40", 15, 30)) == "rientro_oltre_turno"
    # stessa visita con rientro di 20 minuti: termina alle 14:00, il bordo finale e escluso: ammessa
    assert verifica_entro_turno(MATTINA, visita("13:00", "13:40", 15, 20)) is None
    # pause rispettate: visita 09:00-10:30 con viaggi entro la prima parte del turno
    assert verifica_entro_turno(MATTINA, visita("09:00", "10:30", 20, 30)) is None


def test_pause_mai_attraversate_ne_dal_servizio_ne_dai_viaggi() -> None:
    assert verifica_entro_turno(MATTINA, visita("10:45", "11:15")) == "in_pausa"  # servizio nella pausa
    assert verifica_entro_turno(MATTINA, visita("10:00", "10:50", 0, 15)) == "in_pausa"  # ritorno nella pausa
    assert verifica_entro_turno(MATTINA, visita("11:40", "12:30", 15)) == "in_pausa"  # andata nella pausa
    assert verifica_entro_turno(MATTINA, visita("11:45", "12:30", 15)) is None  # parte alle 11:30: ammessa


def test_fuori_turno_lacuna_del_turno_spezzato_partenza_anticipata_e_nessun_turno() -> None:
    assert verifica_entro_turno(SPEZZATO, visita("12:30", "13:00")) == "fuori_turno"  # nella lacuna
    assert verifica_entro_turno(SPEZZATO, visita("11:30", "15:30")) == "fuori_turno"  # mai spezzata
    assert verifica_entro_turno(SPEZZATO, visita("15:10", "16:00", 20)) == "fuori_turno"  # parte alle 14:50
    assert verifica_entro_turno(SPEZZATO, visita("11:00", "11:50", 0, 20)) == "rientro_oltre_turno"
    assert verifica_entro_turno([], visita("09:00", "10:00")) == "fuori_turno"  # nessun turno inferito
    assert verifica_entro_turno(MATTINA, visita("07:30", "08:30")) == "fuori_turno"


def test_margine_di_viaggio_proporzionale_limitato_e_disattivabile() -> None:
    m = Margine(True, 10, 5, 20)
    assert [m.minuti(v) for v in (0, 10, 60, 100, 300)] == [0, 5, 6, 10, 20]
    assert Margine(True, 15, 0, 60).minuti(7) == 2  # 1,05 arrotondato per eccesso
    assert Margine(False, 10, 5, 20).minuti(60) == 0
    v = visita("13:00", "13:30", 30, 20)
    assert occupazione(v, m) == (t("12:25"), t("13:55"))  # 30+5 prima, 20+5 dopo
    # senza margine il rientro sta nel turno, con il margine lo supera: deve valere il margine
    v = visita("13:00", "13:30", 0, 28)
    assert verifica_entro_turno(MATTINA, v, SENZA_MARGINE) is None
    assert verifica_entro_turno(MATTINA, v, m) == "rientro_oltre_turno"
    with pytest.raises(ValueError):
        Margine(True, 10, 30, 20)
    with pytest.raises(ValueError):
        m.minuti(-1)


def test_sovrapposizione_con_altre_occupazioni_dello_stesso_operatore() -> None:
    altre = [(t("09:00"), t("10:00"))]
    assert verifica_entro_turno(MATTINA, visita("10:20", "10:50", 25), altre=altre) == "sovrapposizione"
    assert verifica_entro_turno(MATTINA, visita("10:20", "10:50", 20), altre=altre) is None  # adiacenti


def test_visita_non_valida_e_codici_fissi() -> None:
    with pytest.raises(ValueError):
        Visita(t("10:00"), t("10:00"))
    with pytest.raises(ValueError):
        Visita(t("10:00"), t("11:00"), -5)
    assert len(set(CODICI)) == 6 and "rientro_oltre_turno" in CODICI


def uid(n: int) -> uuid.UUID:
    return uuid.UUID(int=n)


def test_ca_sta_014_turno_ridotto_rende_non_fattibile_la_confermata_senza_toccarla() -> None:
    op, altro = uid(100), uid(200)
    impegni = [
        ImpegnoOperatore(uid(3), op, GIORNO, visita("12:30", "13:15", 15, 20), confermato=True),
        ImpegnoOperatore(uid(1), op, GIORNO, visita("09:00", "10:00", 15, 15), confermato=True),
        ImpegnoOperatore(uid(2), altro, GIORNO, visita("09:00", "10:00")),
        ImpegnoOperatore(uid(4), op, GIORNO + timedelta(1), visita("09:00", "10:00"), confermato=True),
        ImpegnoOperatore(uid(5), op, GIORNO + timedelta(9), visita("09:00", "10:00"), confermato=True),
    ]
    copia = list(impegni)
    prima = {(op, GIORNO): MATTINA, (altro, GIORNO): MATTINA, (op, GIORNO + timedelta(1)): MATTINA}
    assert impatti_import(prima, impegni, perimetro=(GIORNO, GIORNO + timedelta(6))) == []
    # nuovo Excel: turno ridotto 08:00-12:00 per `op`, giorno dopo senza turno; `altro` invariato
    ridotto = turno(("lavoro", "08:00", "12:00"))
    nuovi = {(op, GIORNO): ridotto, (altro, GIORNO): MATTINA}
    esito = impatti_import(nuovi, impegni, perimetro=(GIORNO, GIORNO + timedelta(6)))
    assert esito == [
        Impatto(uid(3), "fuori_turno", True),  # oltre il nuovo turno: confermata, non fattibile
        Impatto(uid(4), "fuori_turno", True),  # giorno senza turno nel nuovo import
    ]
    assert impegni == copia  # nessun impegno modificato, ne tolto, ne sconfermato
    # fuori perimetro (giorno +9) nulla si valuta; senza perimetro si valuta tutto
    assert uid(5) in {i.impegno for i in impatti_import(nuovi, impegni)}
    # turno ridotto che lascia la visita ma taglia il rientro
    ridotto2 = turno(("lavoro", "08:00", "13:30"))
    esito2 = impatti_import({(op, GIORNO): ridotto2}, impegni[:1])
    assert esito2 == [Impatto(uid(3), "rientro_oltre_turno", True)]
