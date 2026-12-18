"""Regole pure degli ambiti di conferma (issue #141; DEC-98 p.4): giorni locali toccati, chiavi ordinate,
ripetizione su stallo con esito di dominio. Nessun database."""

from __future__ import annotations

import asyncio
import random
import uuid
from datetime import UTC, date, datetime

import pytest
from sqlalchemy.exc import DBAPIError, OperationalError

from hcm_backend import ambito

ROMA = "Europe/Rome"


def utc(anno: int, mese: int, giorno: int, ora: int = 0, minuto: int = 0) -> datetime:
    return datetime(anno, mese, giorno, ora, minuto, tzinfo=UTC)


def test_giorni_toccati_mezzanotte_e_ora_legale() -> None:
    # 22:30-23:30 UTC del 3 marzo = 23:30-00:30 a Roma: due giorni locali
    assert ambito.giorni_toccati(utc(2031, 3, 3, 22, 30), utc(2031, 3, 3, 23, 30), ROMA) == [
        date(2031, 3, 3),
        date(2031, 3, 4),
    ]
    # fine esattamente a mezzanotte locale: intervallo semiaperto, un solo giorno
    assert ambito.giorni_toccati(utc(2031, 3, 3, 21, 0), utc(2031, 3, 3, 23, 0), ROMA) == [date(2031, 3, 3)]
    # notte del cambio d'ora (30 marzo 2031): 00:30-04:00 locali restano un solo giorno
    notte = ambito.giorni_toccati(utc(2031, 3, 29, 23, 30), utc(2031, 3, 30, 2, 0), ROMA)
    assert notte == [date(2031, 3, 30)]
    with pytest.raises(ValueError, match="vuoto"):
        ambito.giorni_toccati(utc(2031, 3, 3, 8), utc(2031, 3, 3, 8), ROMA)
    with pytest.raises(ValueError, match="fuso"):
        ambito.giorni_toccati(datetime(2031, 3, 3, 8), utc(2031, 3, 3, 9), ROMA)


def test_chiavi_distinte_ordinate_indipendenti_dall_ordine_di_ingresso() -> None:
    t, s1, s2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    a = [(s1, date(2031, 3, 4)), (s2, date(2031, 3, 3)), (s1, date(2031, 3, 3)), (s1, date(2031, 3, 4))]
    k = ambito.chiavi_ambito(t, a)
    assert k == sorted(k) and len(k) == 3
    assert ambito.chiavi_ambito(t, reversed(a)) == k
    assert all(str(t) in x and "hcm_ambito:" in x for x in k)


class _Errore(Exception):
    def __init__(self, sqlstate: str) -> None:
        super().__init__(sqlstate)
        self.sqlstate = sqlstate


def _db(sqlstate: str) -> DBAPIError:
    return OperationalError("stmt", {}, _Errore(sqlstate))


def test_ripeti_su_stallo_riprova_e_poi_conflitto_di_dominio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(random, "uniform", lambda *_: 0.0)
    chiamate: list[int] = []

    async def una_volta_poi_ok() -> str:
        chiamate.append(1)
        if len(chiamate) == 1:
            raise _db("40P01")
        return "ok"

    assert asyncio.run(ambito.ripeti_su_stallo(una_volta_poi_ok)) == "ok"
    assert len(chiamate) == 2

    sempre: list[int] = []

    async def sempre_stallo() -> str:
        sempre.append(1)
        raise _db("40P01")

    with pytest.raises(ambito.ConflittoConcorrente):
        asyncio.run(ambito.ripeti_su_stallo(sempre_stallo))
    assert len(sempre) == ambito.TENTATIVI_STALLO

    altro: list[int] = []

    async def altro_errore() -> str:
        altro.append(1)
        raise _db("23505")

    with pytest.raises(DBAPIError):
        asyncio.run(ambito.ripeti_su_stallo(altro_errore))
    assert len(altro) == 1  # nessuna ripetizione per errori diversi dallo stallo
