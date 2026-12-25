"""Ambiente di prova per le richieste (W-REQ-006, W-REQ-003 e seguenti): pulizia e dati SINTETICI.

`svuota_richieste_di_prova` serve solo ai test: righe, revisioni, ricevuti ed eventi sono di sola aggiunta, lo
storico operativo e immutabile e il `downgrade` della 0046 rifiuta (prova) se esiste anche una riga. Prima del
`downgrade base` il proprietario sospende i soli trigger utente delle tabelle (DDL, il limite noto dei registri)
e toglie le righe sintetiche, azienda per azienda. Va chiamata PRIMA di pazienti e cataloghi (le richieste li
citano). Nessuna persona o luogo reale: qualifiche, prestazioni e date inventate."""

# ruff: noqa: E501 (righe lunghe di SQL e commenti nei test)
from __future__ import annotations

import uuid
from typing import Any

import psycopg

from tests.pianificazione_ambiente import svuota_pianificazione_di_prova

PERMESSO_RICHIESTE = "operativo.richieste.creare"
TABELLE_IN_ORDINE = (
    "request_command_receipt",
    "request_event",
    "request_transfer",  # 0051
    "occurrence_change",
    "recurrence_termination",
    "occurrence_equipment_requirement",
    "occurrence_role_slot",
    "occurrence",
    "recurrence_revision",  # il legame regola -> revisione corrente si azzera prima
    "recurrence_rule",
    "request_line_extra",
    "request_line",
    "service_request",
)


def svuota_richieste_di_prova(owner_dsn: str) -> None:
    svuota_pianificazione_di_prova(owner_dsn)  # 0047: le tabelle di pianificazione citano queste
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('request_event')").fetchone()[0]:  # type: ignore[index]
            return
        # quelle di 0051 mancano dopo un rollback parziale
        tabelle = [t for t in TABELLE_IN_ORDINE if conn.execute("SELECT to_regclass(%s)", (t,)).fetchone()[0]]  # type: ignore[index]
        for tabella in (*tabelle, "operational_history_event"):
            if tabella == "operational_history_event":
                conn.execute(
                    "ALTER TABLE operational_history_event DISABLE TRIGGER operational_history_event_no_delete"
                )
            else:
                conn.execute(f"ALTER TABLE {tabella} DISABLE TRIGGER USER")
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            conn.execute("DELETE FROM operational_history_event WHERE aggregate_type = 'richiesta'")
            conn.execute("UPDATE recurrence_rule SET current_revision_id = NULL")
            for tabella in tabelle:
                conn.execute(f"DELETE FROM {tabella}")  # noqa: S608
        conn.commit()  # gli eventi dei vincoli differiti si esauriscono prima di riattivare i trigger
        for tabella in (*tabelle, "operational_history_event"):
            if tabella == "operational_history_event":
                conn.execute(
                    "ALTER TABLE operational_history_event ENABLE TRIGGER operational_history_event_no_delete"
                )
            else:
                conn.execute(f"ALTER TABLE {tabella} ENABLE TRIGGER USER")


def inserisci_prestazione(
    dsn: str,
    tenant: uuid.UUID,
    attore: uuid.UUID,
    codice: str = "P1",
    ruoli: tuple[tuple[uuid.UUID, int], ...] = (),
    dotazioni: tuple[tuple[uuid.UUID, uuid.UUID | None], ...] = (),
    durata: int = 1800,
) -> tuple[uuid.UUID, uuid.UUID]:
    """Prestazione con la revisione 1 e i requisiti in UNA transazione (come fa il servizio di catalogo).
    Ritorna (prestazione, revisione)."""
    with psycopg.connect(dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        s: Any = c.execute(
            "INSERT INTO service_catalog (tenant_id, code, name) VALUES (%s, %s, 'Prestazione di prova') "
            "RETURNING id",
            (tenant, codice),
        ).fetchone()
        r: Any = c.execute(
            "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, actor_account_id) "
            "VALUES (%s, %s, 1, %s, %s) RETURNING id",
            (tenant, s[0], durata, attore),
        ).fetchone()
        per_ruolo: dict[uuid.UUID, uuid.UUID] = {}
        for qualifica, n in ruoli:
            x: Any = c.execute(
                "INSERT INTO service_role_requirement (tenant_id, service_revision_id, qualification_id, count) "
                "VALUES (%s, %s, %s, %s) RETURNING id",
                (tenant, r[0], qualifica, n),
            ).fetchone()
            per_ruolo[qualifica] = x[0]
        for tipo, per_q in dotazioni:
            c.execute(
                "INSERT INTO service_equipment_requirement (tenant_id, service_revision_id, equipment_type_id, "
                "role_requirement_id) VALUES (%s, %s, %s, %s)",
                (tenant, r[0], tipo, None if per_q is None else per_ruolo[per_q]),
            )
        c.execute("UPDATE service_catalog SET current_revision_id = %s WHERE id = %s", (r[0], s[0]))
    return uuid.UUID(str(s[0])), uuid.UUID(str(r[0]))


def riga(service_id: uuid.UUID, **extra: Any) -> dict[str, Any]:
    """Una riga singola di prova: 8:00-12:00 (inizio) il 3 giugno 2030 (lunedi, data dopo l'orologio finto del server)."""
    base: dict[str, Any] = {
        "service_id": str(service_id),
        "requested_date": "2030-06-03",
        "window": {"start": "08:00", "end": "12:00", "mode": "inizio"},
    }
    base.update(extra)
    return base


def corpo(paziente: uuid.UUID, *righe: dict[str, Any], **extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"patient_id": str(paziente), "lines": list(righe)}
    base.update(extra)
    return base
