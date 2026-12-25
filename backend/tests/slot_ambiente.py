"""Costruttori SINTETICI per le prove delle regole pure di pianificazione (slot, viaggi, validatore, oracolo L09).
Nessun nome, targa o indirizzo reali: solo UUID costruiti da interi e coordinate inventate."""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from hcm_backend.assegnazione_veicoli import VeicoloCandidato
from hcm_backend.fattibilita import SENZA_MARGINE, Margine
from hcm_backend.idoneita import ProfiloOperatore, QualificaOperatore, RuoloRichiesto
from hcm_backend.slot import MezzoDati, Occorrenza, OperatoreDati, Risorse, SedeDati
from hcm_backend.turni import Segmento
from hcm_backend.viaggi import Punto, TempiMatrice

FUSO = "Europe/Rome"
GIORNO = date(2031, 6, 3)  # martedi, ora legale estiva (UTC+2)
SEDE_ID = uuid.UUID(int=900)
Q1 = uuid.UUID(int=1001)
Q2 = uuid.UUID(int=1002)
PUNTO_SEDE = Punto(12.0, 42.0)
PUNTO_CASA = Punto(12.05, 42.0)  # a circa 4 km: 10 minuti all'andata, 9 al ritorno (fuori punta)
ADESSO = datetime(2031, 6, 1, 8, 0, tzinfo=UTC)


def u(n: int) -> uuid.UUID:
    return uuid.UUID(int=n)


def locale(g: date, ore: int, minuti: int = 0, fuso: str = FUSO) -> datetime:
    """Istante UTC dell'ora locale (fold=0)."""
    return datetime(g.year, g.month, g.day, ore, minuti, tzinfo=ZoneInfo(fuso)).astimezone(UTC)


def turno(g: date, da: int, a: int, *, pausa: tuple[int, int] | None = None) -> tuple[Segmento, ...]:
    if pausa is None:
        return (Segmento(locale(g, da), locale(g, a), "lavoro"),)
    return (
        Segmento(locale(g, da), locale(g, pausa[0]), "lavoro"),
        Segmento(locale(g, pausa[0]), locale(g, pausa[1]), "pausa"),
        Segmento(locale(g, pausa[1]), locale(g, a), "lavoro"),
    )


def operatore(
    n: int,
    qualifiche: tuple[uuid.UUID, ...] = (Q1,),
    segmenti: tuple[Segmento, ...] | None = None,
    *,
    guida: bool = True,
    attivo: bool = True,
    occupazioni: tuple[tuple[datetime, datetime], ...] = (),
) -> OperatoreDati:
    qs = tuple(QualificaOperatore(q, date(2020, 1, 1)) for q in qualifiche)
    return OperatoreDati(
        ProfiloOperatore(u(n), attivo, qs),
        autorizzato_guida=guida,
        segmenti=turno(GIORNO, 8, 18) if segmenti is None else segmenti,
        occupazioni=occupazioni,
    )


def mezzo(
    n: int, codice: str, stato: str = "attivo", occupazioni: tuple[tuple[datetime, datetime], ...] = ()
) -> MezzoDati:
    return MezzoDati(u(n), VeicoloCandidato(codice, SEDE_ID, stato, (), occupazioni))


def sede(
    margine: Margine = SENZA_MARGINE, preparazione: int = 0, coordinate: Punto | None = PUNTO_SEDE
) -> SedeDati:
    return SedeDati(SEDE_ID, FUSO, coordinate, preparazione, margine, tempi=TempiMatrice(FUSO))


def risorse(operatori: tuple[OperatoreDati, ...], mezzi: tuple[MezzoDati, ...], **kw: object) -> Risorse:
    return Risorse(sede(**kw), operatori, mezzi)  # type: ignore[arg-type]


def occorrenza(
    n: int = 1,
    *,
    giorno: date = GIORNO,
    da: tuple[int, int] = (9, 0),
    a: tuple[int, int] = (12, 0),
    modalita: str = "inizio",
    durata_s: int = 1800,
    requisiti: tuple[RuoloRichiesto, ...] = (RuoloRichiesto(Q1, 1),),
    dotazioni: tuple[uuid.UUID, ...] = (),
    domicilio: Punto | None = PUNTO_CASA,
    preferiti: frozenset[uuid.UUID] = frozenset(),
) -> Occorrenza:
    fine = locale(giorno, a[0], a[1]) if a[0] < 24 else locale(giorno, 0) + timedelta(days=1)
    return Occorrenza(
        u(n),
        giorno,
        locale(giorno, *da),
        fine,
        modalita,  # type: ignore[arg-type]
        durata_s,
        requisiti,
        dotazioni,
        domicilio,
        preferiti,
    )


class OrologioFinto:
    """Orologio monotono finto: ogni lettura avanza di `passo` secondi."""

    def __init__(self, passo: float = 0.0) -> None:
        self.t, self.passo, self.letture = 0.0, passo, 0

    def __call__(self) -> float:
        self.letture += 1
        v = self.t
        self.t += self.passo
        return v
