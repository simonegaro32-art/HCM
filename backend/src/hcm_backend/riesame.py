# ruff: noqa: E501 (testo lungo)
"""Riesame delle occorrenze pendenti (W-LIF-003, W-LIF-004; CA-LIF-004-01; DEC-63, DEC-96, DEC-102; DoR M06 §8.3).

Regole PURE, senza database, orologio ne rete. Qui stanno: l'ORDINE di esame (urgenti prima), la CHIAVE del job con un
helper UNICO (evento e tick danno la stessa chiave nella stessa finestra: un solo job), la FINESTRA e la transizione
di stato dall'esito. Valori PROVVISORI: orizzonte 62 giorni, al piu 200 occorrenze per ciclo, 3 proposte per
occorrenza, tick di 60 secondi.

Transizione (DEC-102 p.3): `SEARCH_EXHAUSTED_SUBDOMAIN` (esame completo senza slot) porta `da_pianificare` a
`non_pianificabile`; `FEASIBLE` o `TIME_LIMIT_FEASIBLE` riportano a `da_pianificare`; `TIME_LIMIT_NO_SOLUTION` e
`DATA_UNAVAILABLE` non cambiano lo stato (un timeout non e mai «non pianificabile»); `confermata` non cambia mai.
Il database applica la stessa tabella nel trigger di `occurrence_review_outcome` (0049)."""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

from hcm_backend import fattibilita_corrente, ritardi, slot

ORIZZONTE_GIORNI = 62
MASSIMO_PENDENTI = 200
PROPOSTE_PER_OCCORRENZA = 3
TICK_SECONDI = 60
STATI_OCCORRENZA = ("da_pianificare", "non_pianificabile", "confermata")


@dataclass(frozen=True)
class Pendente:
    occorrenza: uuid.UUID
    urgente: bool
    scadenza: datetime | None
    giorno: date
    ultimo_ciclo: int = -1  # finestra dell'ultimo esame (-1 = mai esaminata)


def ordina(pendenti: Iterable[Pendente]) -> list[Pendente]:
    """Urgenti prima, poi chi non si esamina da piu cicli (nessuna occorrenza resta sempre fuori dal tetto), scadenza
    piu vicina (senza scadenza per ultime), data, id."""
    ultima = datetime.max.replace(tzinfo=UTC)
    return sorted(
        pendenti,
        key=lambda p: (
            not p.urgente,
            p.ultimo_ciclo,
            p.scadenza if p.scadenza is not None else ultima,
            p.giorno,
            p.occorrenza.int,
        ),
    )


# I motivi per cui un'occorrenza aspetta: quelli delle visite confermate, il ritardo oltre la soglia, che ha solo la
# ricerca urgente, e i turni non ancora caricati. Copia della migrazione 0057 (un test le confronta).
MOTIVI_ATTESA: tuple[str, ...] = (*fattibilita_corrente.MOTIVI, ritardi.CODICE, slot.SENZA_TURNI)


def motivi_attesa(codici: Iterable[str]) -> list[str]:
    """I codici di scarto di una ricerca come motivi dell'esito. Un cambio di mezzo da approvare ha gia il suo nome."""
    tradotti = {"cambio_non_approvato" if c == "cambio_mezzo" else c for c in codici}
    return sorted(tradotti & set(MOTIVI_ATTESA))


def da_esaminare(pendenti: Iterable[Pendente], massimo: int = MASSIMO_PENDENTI) -> list[Pendente]:
    """Le prime `massimo` in ordine di esame (il resto al ciclo successivo). Le urgenti vanno prima ma occupano al piu
    tre quarti dei posti, se ci sono ordinarie in attesa: nessuna ordinaria resta fuori per sempre."""
    if massimo < 1:
        raise ValueError("massimo non valido")
    ordinate = ordina(pendenti)
    urgenti = [p for p in ordinate if p.urgente]
    ordinarie = [p for p in ordinate if not p.urgente]
    riservati = min(len(ordinarie), massimo // 4)
    scelte = urgenti[: massimo - riservati]
    return scelte + ordinarie[: massimo - len(scelte)]


def finestra(istante: datetime, minuti: int) -> int:
    """Numero della finestra di `minuti` (parametro `pending_review_minutes`) che contiene `istante`."""
    if istante.tzinfo is None:
        raise ValueError("istante senza fuso")
    if minuti < 1:
        raise ValueError("finestra non valida")
    return int(istante.timestamp() // (minuti * 60))


def fine_finestra(numero: int, minuti: int) -> datetime:
    """Inizio della finestra SUCCESSIVA a `numero`: le proposte del riesame scadono qui."""
    if minuti < 1 or numero < 0:
        raise ValueError("finestra non valida")
    return datetime.fromtimestamp((numero + 1) * minuti * 60, tz=UTC)


def chiave_job(sede: uuid.UUID, revisione: int, numero_finestra: int) -> str:
    """Chiave di deduplica del job `pianificazione.riesame`: l'UNICO punto in cui si compone."""
    if revisione < 0 or numero_finestra < 0:
        raise ValueError("revisione o finestra negative")
    return f"riesame:{sede}:{revisione}:{numero_finestra}"


def chiave_da_istante(sede: uuid.UUID, revisione: int, istante: datetime, minuti: int) -> str:
    return chiave_job(sede, revisione, finestra(istante, minuti))


def leggi_chiave(chiave: str) -> tuple[uuid.UUID, int, int]:
    """(sede, revisione, finestra) dalla chiave del job: l'inverso di `chiave_job`."""
    tipo, sede, revisione, numero = chiave.split(":")
    if tipo != "riesame":
        raise ValueError("chiave di un altro tipo")
    return uuid.UUID(sede), int(revisione), int(numero)


def da_riesaminare(revisione: int, riesaminata: int) -> bool:
    """C'e almeno una variazione non ancora riesaminata."""
    return revisione > riesaminata


def transizione(classe: str, stato_corrente: str) -> str:
    """Stato dell'occorrenza dopo l'esito del riesame (vedi il docstring del modulo)."""
    if stato_corrente not in STATI_OCCORRENZA:
        raise ValueError("stato dell'occorrenza sconosciuto")
    if classe not in (
        "FEASIBLE",
        "TIME_LIMIT_FEASIBLE",
        "TIME_LIMIT_NO_SOLUTION",
        "SEARCH_EXHAUSTED_SUBDOMAIN",
        "DATA_UNAVAILABLE",
    ):
        raise ValueError("classe di risultato sconosciuta")
    if stato_corrente == "da_pianificare" and classe == "SEARCH_EXHAUSTED_SUBDOMAIN":
        return "non_pianificabile"
    if stato_corrente == "non_pianificabile" and classe in ("FEASIBLE", "TIME_LIMIT_FEASIBLE"):
        return "da_pianificare"
    return stato_corrente


def orizzonte(adesso: datetime) -> tuple[datetime, datetime]:
    """Intervallo di esame delle visite confermate: da adesso a +62 giorni."""
    if adesso.tzinfo is None:
        raise ValueError("istante senza fuso")
    return adesso, adesso + timedelta(days=ORIZZONTE_GIORNI)
