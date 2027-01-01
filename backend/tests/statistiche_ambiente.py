"""Fatti sintetici per le statistiche (M10): visite con esito, orari, squadra e recuperi, scritte direttamente nelle tabelle vere
con i vincoli di colonna attivi e i trigger sospesi, perche passare dalle rotte per centinaia di visite chiederebbe ore.
Che i conti valgano anche sui fatti scritti dalle rotte lo prova a parte `test_statistiche_api.py`."""

# ruff: noqa: E501 (SQL)
from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit, urlunsplit
from zoneinfo import ZoneInfo

import psycopg

from tests import conftest

ROMA = ZoneInfo("Europe/Rome")


@dataclass
class Fatto:
    """Una prestazione richiesta. `visite`: i suoi tentativi, dal primo; dal secondo in poi sono recuperi."""

    giorno: date
    visite: list[Tentativo] = field(default_factory=list)
    sede: uuid.UUID | None = None
    priorita: str = "ordinaria"
    linea: int | None = None  # stessa ricorrenza = stesso numero; None = prestazione singola
    ricevuta: datetime | None = None
    annullata: str | None = None  # `singola`, `termine` o `modifica`, senza visita
    servizio: uuid.UUID | None = None
    cambi: list[datetime] = field(
        default_factory=list
    )  # quando la priorita e cambiata; `priorita` e quella di adesso


@dataclass
class Tentativo:
    esito: str  # confermata, arrivata, in_corso, completata, interrotta, non_eseguita, annullata
    ora: float = 9.0  # orario concordato, ore locali
    ritardo: float = 0  # minuti
    durata: float = 30
    concordata: int = 30
    squadra: tuple[Any, ...] = ("a",)  # operatori, uno per posto
    motivo: str | None = None
    giorno: date | None = None  # se diverso da quello richiesto
    ora_prima: float | None = None  # orario concordato all'inizio, poi spostato
    squadra_prima: tuple[Any, ...] = ()  # chi era assegnato prima di un cambio di squadra


def istante(g: date, ora: float) -> datetime:
    return (datetime(g.year, g.month, g.day, tzinfo=ROMA) + timedelta(hours=ora)).astimezone(UTC)


def _superutente(owner_dsn: str) -> str:
    assert conftest.ADMIN_DSN is not None
    return urlunsplit(urlsplit(conftest.ADMIN_DSN)._replace(path=urlsplit(owner_dsn).path))


def semina(owner_dsn: str, m: Any, fatti: list[Fatto]) -> None:
    """`m`: il mondo di `pian_ambiente` (azienda, sede, paziente, prestazione, qualifica, direzione)."""
    t = m.az.id
    linee: dict[int, tuple[uuid.UUID, uuid.UUID]] = {}
    persone: dict[Any, uuid.UUID] = {}
    with psycopg.connect(_superutente(owner_dsn)) as c:
        c.execute("SET LOCAL session_replication_role = replica")

        def metti(tabella: str, **campi: Any) -> uuid.UUID:
            id_: uuid.UUID = campi.pop("id", None) or uuid.uuid4()
            v = {"id": id_, "tenant_id": t, **campi}
            c.execute(
                f"INSERT INTO {tabella} ({', '.join(v)}) VALUES ({', '.join(['%s'] * len(v))})",  # noqa: S608
                list(v.values()),
            )
            return id_

        for n, f in enumerate(fatti):
            s = f.sede or m.sede
            if f.linea is None or f.linea not in linee:
                ricevuta = f.ricevuta or istante(f.giorno - timedelta(days=2), 9)
                rich = metti(
                    "service_request", site_id=s, patient_id=m.paz, priority=f.priorita, intake_at=ricevuta,
                    state="da_pianificare", created_by=m.d,
                )  # fmt: skip
                for quando in f.cambi:
                    metti("request_event", request_id=rich, site_id=s, action="priorita_modificata", actor_account_id=m.d, created_at=quando)  # fmt: skip
                riga = metti(
                    "request_line", request_id=rich, line_no=1, kind="singola" if f.linea is None else "ricorrente",
                    requested_date=f.giorno if f.linea is None else None, service_id=f.servizio or m.svc, service_revision_id=m.rev,
                    authorized_duration_s=1800, window_start_min=480, window_end_min=1080, window_mode="inizio",
                )  # fmt: skip
                if f.linea is not None:
                    linee[f.linea] = (rich, riga)
            else:
                rich, riga = linee[f.linea]
            recupera = None
            for k, x in enumerate(f.visite or [None]):
                occ = metti(
                    "occurrence", site_id=s, request_id=rich, request_line_id=riga, intended_date=f.giorno,
                    occurrence_key=f"{'v' if recupera else 'r'}{n * 10 + k}:{f.giorno.isoformat()}", recovers_visit_id=recupera,
                    window_start=istante(f.giorno, 8), window_end=istante(f.giorno, 18),
                    planning_state="annullata" if f.annullata or (x and x.esito == "annullata") else "confermata" if x else "da_pianificare",
                )  # fmt: skip
                if f.annullata:
                    metti(
                        "occurrence_cancellation", site_id=s, occurrence_id=occ, scope=f.annullata, cancelled_by=m.d,
                        reason_code="ricorrenza_modificata" if f.annullata == "modifica" else "altro",
                    )  # fmt: skip
                if x is None:
                    continue
                accordo, revisione = uuid.uuid4(), uuid.uuid4()
                concordato = istante(x.giorno or f.giorno, x.ora)
                v = metti(
                    "visit", site_id=s, occurrence_id=occ, current_agreement_id=accordo, current_schedule_revision_id=revisione,
                    lifecycle_state="annullata" if x.esito == "annullata" else "confermata",
                )  # fmt: skip
                metti(
                    "visit_agreement_revision", id=accordo, site_id=s, visit_id=v, revision_no=1, agreed_start=concordato,
                    duration_s=x.concordata * 60, service_revision_id=m.rev, address_snapshot_id=uuid.uuid4(),
                    patient_verification_id=uuid.uuid4(), confirmed_by=m.d,
                )  # fmt: skip
                if x.ora_prima is not None:
                    metti(
                        "visit_agreement_revision", site_id=s, visit_id=v, revision_no=2, agreed_start=istante(f.giorno, x.ora_prima),
                        duration_s=7200, service_revision_id=m.rev, address_snapshot_id=uuid.uuid4(),
                        patient_verification_id=uuid.uuid4(), confirmed_by=m.d,
                    )  # fmt: skip
                superata = uuid.uuid4()
                for i, o in enumerate(x.squadra):
                    posto = metti("occurrence_role_slot", occurrence_id=occ, slot_no=i + 1, qualification_id=m.q, origin="catalogo")  # fmt: skip
                    metti(
                        "visit_role_assignment", site_id=s, visit_id=v, visit_schedule_revision_id=revisione, occurrence_id=occ,
                        occurrence_role_slot_id=posto, operator_id=persone.setdefault(o, uuid.uuid4()), route_block_id=uuid.uuid4(),
                    )  # fmt: skip
                    for vecchio in x.squadra_prima[i : i + 1]:
                        metti(
                            "visit_role_assignment", site_id=s, visit_id=v, visit_schedule_revision_id=superata, occurrence_id=occ,
                            occurrence_role_slot_id=posto, operator_id=persone.setdefault(vecchio, uuid.uuid4()), route_block_id=uuid.uuid4(),
                        )  # fmt: skip
                if x.esito == "annullata":
                    metti(
                        "occurrence_cancellation", site_id=s, occurrence_id=occ, visit_id=v, scope="singola", cancelled_by=m.d,
                        reason_code=x.motivo or "richiesta_paziente",
                    )  # fmt: skip
                elif x.esito != "confermata":
                    inizio = concordato + timedelta(minutes=x.ritardo)
                    fine = inizio + timedelta(minutes=x.durata)
                    chiusa = x.esito in ("completata", "interrotta")
                    iniziata = chiusa or x.esito == "in_corso"
                    metti(
                        "visit_execution", site_id=s, visit_id=v, state=x.esito, last_event_id=uuid.uuid4(),
                        arrived_at=None if x.esito == "non_eseguita" else inizio, started_at=inizio if iniziata else None,
                        ended_at=fine if chiusa else None, closed_at=fine if chiusa else inizio if x.esito == "non_eseguita" else None,
                        reason_code=x.motivo or {"non_eseguita": "paziente_assente", "interrotta": "paziente"}.get(x.esito),
                    )  # fmt: skip
                recupera = v
