"""Ambiente di prova per la pianificazione (W-HUB-006, migrazioni 0047-0048): pulizia e origini SINTETICHE.

Dopo 0048 ogni occupazione attiva cita una revisione di calendario e un blocco di percorso della propria sede
(`CHECK ... NOT VALID` + FK composte): le prove di M05 che scrivono occupazioni creano prima quei due oggetti con
le funzioni di questo modulo, senza cambiare le asserzioni. `svuota_pianificazione_di_prova` serve solo ai test:
le tabelle di 0047 sono di sola aggiunta e il `downgrade` rifiuta se esiste una riga; prima del `downgrade base` il
proprietario sospende i soli trigger utente e toglie le righe sintetiche, azienda per azienda. Va chiamata PRIMA
di veicoli, operatori, richieste, pazienti e cataloghi (li citano). Nessuna persona o luogo reale."""

# ruff: noqa: E501, S608 (righe lunghe di SQL; nomi di tabella fissi)
from __future__ import annotations

import secrets
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from datetime import datetime
from typing import Any

import psycopg

TABELLE_IN_ORDINE = (
    "vehicle_position_current",  # 0064: citano mezzi, giri e visite
    "vehicle_late_return",
    "address_correction_proposal",
    "communication_attachment",  # 0068: citano messaggi, annunci e account
    "communication_file",
    "announcement_view",  # 0067: citano account
    "announcement",
    "chat_urgent_event",  # 0066: citano messaggi e account
    "chat_urgent_case",
    "office_presence",
    "office_availability",
    "conversation_read_cursor",  # 0065: citano operatori e account
    "chat_message",
    "conversation",
    "notification_recipient",  # 0063: citano visite, richieste, operatori e segnalazioni
    "notification",
    "operator_operational_event",  # da 0063 cita la visita
    "assignment_handover",  # 0062: citano la visita e la sua esecuzione
    "visit_reopen_event",
    "visit_execution_correction",
    "visit_note_revision",  # 0061: cita la visita
    "sync_conflict",  # 0060: citano la visita
    "visit_known_content",
    "visit_execution",  # 0059: cita la visita e il suo ultimo evento
    "visit_execution_event",
    "personal_draft",  # 0052: cita visite, sedi e account
    "saved_view",
    "dashboard_preference",
    "report_run",  # 0072: citano account
    "export_template",
    "edit_presence",
    "planning_check",  # 0058: citano visite, corse, proposte, fermi e operatori
    "visit_eta",
    "visit_delay_report",
    "scenario_visit",
    "operator_unavailability",
    "occurrence_review_outcome",
    "operational_conflict",
    "visit_feasibility_current",
    "planning_review_request",
    "proposal_acceptance",
    "proposal_change_assignment",
    "proposal_change",  # da 0050 cita visita e revisione
    "operator_commitment",
    "vehicle_commitment",
    "visit_role_assignment",
    "route_leg",
    "route_stop",
    "route_block_member",
    "route_block",
    "visit_schedule_revision",
    "occurrence_cancellation",
    "visit_agreement_revision",
    "appointment_change_verification",
    "urgent_impact",  # 0056: cita la visita
    "visit",
    "visit_address_snapshot",
    "schedule_revision",
    "proposal_scope",
    "planning_proposal",
    "optimization_run",
    "planning_scope_revision",
)


def svuota_pianificazione_di_prova(owner_dsn: str) -> None:
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('schedule_revision')").fetchone()[0]:  # type: ignore[index]
            return
        # le tabelle di 0049 esistono solo con la testa a 0049 (dopo un rollback parziale mancano)
        tabelle = [t for t in TABELLE_IN_ORDINE if conn.execute("SELECT to_regclass(%s)", (t,)).fetchone()[0]]  # type: ignore[index]
        for tabella in tabelle:
            conn.execute(f"ALTER TABLE {tabella} DISABLE TRIGGER USER")
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            if (
                "visit_note_revision" in tabelle
            ):  # 0061: un recupero cita la visita, che cita la sua occorrenza
                conn.execute("ALTER TABLE occurrence DISABLE TRIGGER USER")
                conn.execute(
                    "UPDATE occurrence SET recovers_visit_id = NULL, occurrence_key = 'r9' || substr(occurrence_key, 2) "
                    "WHERE recovers_visit_id IS NOT NULL"
                )
                conn.execute("ALTER TABLE occurrence ENABLE TRIGGER USER")
            for tabella in tabelle:
                conn.execute(f"DELETE FROM {tabella}")
            if "occurrence_cancellation" in tabelle:  # 0051: le origini `visita` citano le occorrenze
                conn.execute("ALTER TABLE checklist_item_origin DISABLE TRIGGER USER")
                conn.execute("DELETE FROM checklist_item_origin WHERE occurrence_id IS NOT NULL")
                conn.execute("ALTER TABLE checklist_item_origin ENABLE TRIGGER USER")
            conn.execute(
                "UPDATE site SET coordinates = NULL, coordinates_quality = NULL"
            )  # PR2: PATCH delle sedi
        conn.commit()  # gli eventi dei vincoli differiti si esauriscono prima di riattivare i trigger
        for tabella in tabelle:
            conn.execute(f"ALTER TABLE {tabella} ENABLE TRIGGER USER")


def _targa() -> str:
    return "ZP" + secrets.token_hex(4).upper()


def origine_di_prova(
    c: psycopg.Connection[Any],
    tenant: uuid.UUID,
    sede: uuid.UUID,
    attore: uuid.UUID,
    inizio: datetime,
    fine: datetime,
    *,
    veicolo: uuid.UUID | None = None,
    operatori: Sequence[uuid.UUID] = (),
) -> tuple[uuid.UUID, uuid.UUID]:
    """Revisione di calendario e blocco (con i membri) nella transazione `c`, contesto dell'azienda gia
    impostato. Senza `veicolo` ne crea uno di appoggio nella sede. Ritorna (revisione, blocco)."""
    rev: Any = c.execute(
        "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by) VALUES (%s, %s, 'conferma', %s) RETURNING id",
        (tenant, sede, attore),
    ).fetchone()
    if veicolo is None:
        v: Any = c.execute(
            "INSERT INTO vehicle (tenant_id, site_id, code, plate_normalized) VALUES (%s, %s, %s, %s) RETURNING id",
            (tenant, sede, "ZB" + secrets.token_hex(3).upper(), _targa()),
        ).fetchone()
        veicolo = v[0]
    blocco: Any = c.execute(
        "INSERT INTO route_block (tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, planned_return, start_anchor_kind, end_anchor_kind) "
        "VALUES (%s, %s, %s, %s, %s, %s, 'sede', 'sede') RETURNING id",
        (tenant, sede, rev[0], veicolo, inizio, fine),
    ).fetchone()
    for i, operatore in enumerate(dict.fromkeys(operatori)):
        c.execute(
            "INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role) VALUES (%s, %s, %s, %s, %s)",
            (tenant, sede, blocco[0], operatore, "conducente" if i == 0 else "passeggero"),
        )
    return uuid.UUID(str(rev[0])), uuid.UUID(str(blocco[0]))


@contextmanager
def senza_obbligo_di_origine(owner_dsn: str) -> Iterator[None]:
    """Simula i dati di M05 (occupazioni attive senza origine): il proprietario toglie per un istante il CHECK
    `NOT VALID` e lo ripristina identico (mai validato). Solo per le fixture delle prove di migrazione."""
    for t in ("operator_commitment", "vehicle_commitment"):
        with psycopg.connect(owner_dsn) as c:
            c.execute(f"ALTER TABLE {t} DROP CONSTRAINT {t}_origine_obbligatoria")
    try:
        yield
    finally:
        for t in ("operator_commitment", "vehicle_commitment"):
            with psycopg.connect(owner_dsn) as c:
                c.execute(
                    f"ALTER TABLE {t} ADD CONSTRAINT {t}_origine_obbligatoria "
                    "CHECK (NOT active OR (source_schedule_revision_id IS NOT NULL AND route_block_id IS NOT NULL)) NOT VALID"
                )


def scollega_e_svuota_origini(owner_dsn: str) -> None:
    """Solo per le prove di rollback delle migrazioni PRECEDENTI a 0047: toglie le FK di 0048 e le righe di revisione,
    blocco e membri, lasciando le occupazioni (che altrimenti farebbero rifiutare prima il rollback di 0047)."""
    with psycopg.connect(owner_dsn) as conn:
        for t in ("operator_commitment", "vehicle_commitment"):
            for v in ("origine_fk", "blocco_fk", "origine_blocco_fk", "blocco_risorsa_fk"):
                conn.execute(f"ALTER TABLE {t} DROP CONSTRAINT {t}_{v}")
        tabelle = ("route_block_member", "route_block", "schedule_revision")
        for t in tabelle:
            conn.execute(f"ALTER TABLE {t} DISABLE TRIGGER USER")
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            for t in tabelle:
                conn.execute(f"DELETE FROM {t}")
        conn.commit()
        for t in tabelle:
            conn.execute(f"ALTER TABLE {t} ENABLE TRIGGER USER")
