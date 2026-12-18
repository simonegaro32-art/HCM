"""Regole pure delle ricorrenze e delle occorrenze (W-REQ-003, W-REQ-008, W-REQ-002; REQ-REQ-003; CA-REQ-003-01;
BR-REC, BR-TIM-003; DEC-91; HCM-07:110, 116).

Nessun accesso a database, rete o orologio: funzioni deterministiche, provate con prove unitarie.

- Date: giorni della settimana fissi (ISO 1=lunedi..7=domenica) da `start_date`, con UNA e una sola tra
  `end_date` e `occurrence_count`. Tetti PROVVISORI (DEC-91): arco di al piu 366 giorni E al piu 200
  occorrenze. Oltre i tetti la generazione e RIFIUTATA (mai troncata) con `RicorrenzaRifiutata`.
- Chiave stabile (HCM-07:110): `s:AAAA-MM-GG` per la singola, `r<n>:AAAA-MM-GG` per la revisione n della
  regola: la stessa riga, revisione e data danno sempre la stessa chiave, quindi due generazioni concorrenti
  non duplicano (UNIQUE nel database, `ON CONFLICT DO NOTHING`).
- Finestra assoluta: la finestra locale (minuti dalla mezzanotte, griglia di 15, fine fino a 1440 = mezzanotte)
  si applica alla data NEL FUSO DELLA SEDE. Ora legale: orario ambiguo = prima occorrenza (fold=0); orario
  inesistente (salto in avanti) o finestra `servizio` piu corta della durata autorizzata (giorno di 23 ore):
  `FinestraRifiutata` con le DATE interessate. Durata mai arrotondata.
- Posti: quelli del catalogo (per qualifica, `count` posti) piu gli extra della riga, con `origin`; il catalogo
  non si tocca.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

MAX_GIORNI = 366  # PROVVISORIO (DEC-91)
MAX_OCCORRENZE = 200  # PROVVISORIO (DEC-91)
GRIGLIA_MINUTI = 15
MINUTI_GIORNO = 1440
ORIGINE_CATALOGO = "catalogo"
ORIGINE_AGGIUNTIVO = "aggiuntivo"


class RicorrenzaRifiutata(Exception):
    """La regola non e ammessa: `codice` fisso, mai testo libero."""

    def __init__(self, codice: str) -> None:
        super().__init__(codice)
        self.codice = codice


class FinestraRifiutata(Exception):
    """Finestra inesistente o troppo corta in alcune date (cambio dell'ora): le date sono ISO, in ordine."""

    def __init__(self, codice: str, date_interessate: Sequence[date]) -> None:
        super().__init__(codice)
        self.codice = codice
        self.date = tuple(sorted(date_interessate))


def chiave_singola(giorno: date) -> str:
    return f"s:{giorno.isoformat()}"


def chiave_ricorrente(revisione: int, giorno: date) -> str:
    return f"r{revisione}:{giorno.isoformat()}"


def genera_date(
    giorni_settimana: Sequence[int],
    inizio: date,
    fine: date | None,
    conteggio: int | None,
) -> list[date]:
    """Date della regola, in ordine. Rifiuta (mai tronca) oltre i tetti o con una regola mal formata."""
    if not giorni_settimana or any(g < 1 or g > 7 for g in giorni_settimana):
        raise RicorrenzaRifiutata("giorni_non_validi")
    if len(set(giorni_settimana)) != len(giorni_settimana):
        raise RicorrenzaRifiutata("giorni_ripetuti")
    if (fine is None) == (conteggio is None):
        raise RicorrenzaRifiutata("fine_o_conteggio")
    giorni = set(giorni_settimana)
    if fine is not None:
        if fine < inizio:
            raise RicorrenzaRifiutata("fine_prima_dell_inizio")
        if (fine - inizio).days + 1 > MAX_GIORNI:
            raise RicorrenzaRifiutata("arco_troppo_lungo")
        limite = fine
    else:
        if conteggio is None:  # irraggiungibile: `(fine is None) != (conteggio is None)` sopra
            raise RicorrenzaRifiutata("fine_o_conteggio")
        if conteggio < 1:
            raise RicorrenzaRifiutata("conteggio_non_valido")
        if conteggio > MAX_OCCORRENZE:
            raise RicorrenzaRifiutata("troppe_occorrenze")
        limite = inizio + timedelta(days=MAX_GIORNI - 1)
    trovate: list[date] = []
    corrente = inizio
    while corrente <= limite:
        if corrente.isoweekday() in giorni:
            trovate.append(corrente)
            if len(trovate) > MAX_OCCORRENZE:
                raise RicorrenzaRifiutata("troppe_occorrenze")
            if conteggio is not None and len(trovate) == conteggio:
                return trovate
        corrente += timedelta(days=1)
    if conteggio is not None:  # il conteggio non sta nell'arco massimo: rifiuto, mai troncamento
        raise RicorrenzaRifiutata("arco_troppo_lungo")
    if not trovate:
        raise RicorrenzaRifiutata("nessuna_occorrenza")
    return trovate


def _locale_a_utc(giorno: date, minuti: int, fuso: ZoneInfo) -> datetime | None:
    """Istante UTC dell'ora locale `giorno + minuti` (fold=0); None se l'ora locale non esiste."""
    base = datetime(giorno.year, giorno.month, giorno.day) + timedelta(minutes=minuti)
    locale = base.replace(tzinfo=fuso, fold=0)
    utc = locale.astimezone(UTC)
    if utc.astimezone(fuso).replace(tzinfo=None) != base:  # salto in avanti: l'ora non esiste
        return None
    return utc


def finestra_assoluta(
    giorno: date, fuso: str, inizio_min: int, fine_min: int, durata_s: int, modo: str
) -> tuple[datetime, datetime]:
    """Finestra assoluta (UTC) di una data nell'ora della sede. Solleva `FinestraRifiutata` con la data."""
    if not (
        0 <= inizio_min < fine_min <= MINUTI_GIORNO
        and inizio_min % GRIGLIA_MINUTI == 0
        and fine_min % GRIGLIA_MINUTI == 0
    ):
        raise ValueError("finestra fuori dalla griglia di 15 minuti")
    z = ZoneInfo(fuso)
    inizio = _locale_a_utc(giorno, inizio_min, z)
    fine = _locale_a_utc(giorno, fine_min, z)  # 1440 = mezzanotte del giorno dopo
    if inizio is None or fine is None:
        raise FinestraRifiutata("finestra_inesistente", [giorno])
    if fine <= inizio or (modo == "servizio" and (fine - inizio).total_seconds() < durata_s):
        raise FinestraRifiutata("finestra_troppo_corta", [giorno])
    return inizio, fine


@dataclass(frozen=True)
class OccorrenzaPrevista:
    chiave: str
    data: date
    inizio: datetime
    fine: datetime


def occorrenze(
    date_previste: Sequence[date],
    *,
    revisione: int | None,
    fuso: str,
    inizio_min: int,
    fine_min: int,
    durata_s: int,
    modo: str,
) -> list[OccorrenzaPrevista]:
    """Occorrenze (chiave, data, finestra assoluta). Se una o piu date non hanno una finestra valida, le
    rifiuta TUTTE insieme indicando ogni data interessata (un solo errore, mai un troncamento)."""
    risultato: list[OccorrenzaPrevista] = []
    rifiuti: dict[str, list[date]] = {}
    for giorno in date_previste:
        try:
            a, b = finestra_assoluta(giorno, fuso, inizio_min, fine_min, durata_s, modo)
        except FinestraRifiutata as exc:
            rifiuti.setdefault(exc.codice, []).extend(exc.date)
            continue
        chiave = chiave_singola(giorno) if revisione is None else chiave_ricorrente(revisione, giorno)
        risultato.append(OccorrenzaPrevista(chiave, giorno, a, b))
    if rifiuti:
        codice = "finestra_inesistente" if "finestra_inesistente" in rifiuti else "finestra_troppo_corta"
        tutte = [d for lista in rifiuti.values() for d in lista]
        raise FinestraRifiutata(codice, tutte)
    return risultato


@dataclass(frozen=True)
class PostoPrevisto:
    numero: int
    qualifica: uuid.UUID
    origine: str


@dataclass(frozen=True)
class DotazionePrevista:
    tipo: uuid.UUID
    numero_posto: int | None  # None = requisito comune
    origine: str


def posti(
    catalogo: Sequence[tuple[uuid.UUID, int]], extra: Sequence[tuple[uuid.UUID, int]]
) -> list[PostoPrevisto]:
    """Posti numerati da 1: prima quelli del catalogo (nell'ordine dato), poi gli extra (`origin`
    aggiuntivo). Il catalogo non si modifica: l'extra e solo della singola visita."""
    risultato: list[PostoPrevisto] = []
    for origine, elenco in ((ORIGINE_CATALOGO, catalogo), (ORIGINE_AGGIUNTIVO, extra)):
        for qualifica, quanti in elenco:
            for _ in range(quanti):
                risultato.append(PostoPrevisto(len(risultato) + 1, qualifica, origine))
    return risultato
