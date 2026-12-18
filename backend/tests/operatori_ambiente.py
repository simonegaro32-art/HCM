"""Ambiente di prova per gli operatori (W-STA-001): pulizia delle tabelle di storico, inserimenti sintetici.

`svuota_operatori_di_prova` serve solo ai test: gli eventi sono di sola aggiunta, il collegamento account-
operatore e immutabile e il `downgrade` della 0031 rifiuta (prova) se esiste anche una riga. Prima del
`downgrade base` il proprietario sospende i soli trigger di sola aggiunta e di immutabilita (DDL, il limite
noto dei registri) e toglie le righe sintetiche, azienda per azienda (anche assegnazioni e richieste di
trasferimento della 0032, a vincoli rinviati: le due tabelle si riferiscono a vicenda). Va chiamata PRIMA di
`svuota_cataloghi_di_prova` (le qualifiche sono referenziate dalle associazioni). Nomi e codici inventati."""

from __future__ import annotations

import uuid
from typing import Any

import psycopg

from tests.pianificazione_ambiente import svuota_pianificazione_di_prova

PERMESSO_OPERATORI = "operativo.operatori.gestire"
NOME = "Zxqvbrunhild"  # nomi sentinella: non devono comparire in audit, eventi, log, outbox o errori
COGNOME = "Qwertzmann"
CHECKLIST = (  # W-REQ-005 (0042), nell'ordine delle FK
    "site_checklist_standard",
    "checklist_extra",
    "daily_checklist",
    "daily_checklist_item",
    "checklist_item_origin",
    "checklist_event",
)


def svuota_operatori_di_prova(owner_dsn: str) -> None:
    svuota_pianificazione_di_prova(owner_dsn)  # 0047: le tabelle di pianificazione citano queste
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('operator_event')").fetchone()[0]:  # type: ignore[index]
            return
        conn.execute("ALTER TABLE operator_event DISABLE TRIGGER operator_event_no_change")
        conn.execute("ALTER TABLE account DISABLE TRIGGER account_operator_invarianti")
        dotazioni = bool(conn.execute("SELECT to_regclass('operator_equipment')").fetchone()[0])  # type: ignore[index]
        trasferimenti = bool(conn.execute("SELECT to_regclass('operator_site_assignment')").fetchone()[0])  # type: ignore[index]
        turni = bool(conn.execute("SELECT to_regclass('shift_revision')").fetchone()[0])  # type: ignore[index]
        importazioni = bool(conn.execute("SELECT to_regclass('shift_import_batch')").fetchone()[0])  # type: ignore[index]
        sforamenti = bool(conn.execute("SELECT to_regclass('operator_operational_event')").fetchone()[0])  # type: ignore[index]
        occupazioni = bool(conn.execute("SELECT to_regclass('operator_commitment')").fetchone()[0])  # type: ignore[index]
        checklist = bool(conn.execute("SELECT to_regclass('checklist_event')").fetchone()[0])  # type: ignore[index]
        if checklist:  # W-REQ-005 (0042): storico della checklist senza DELETE
            for t in CHECKLIST:
                conn.execute(f"ALTER TABLE {t} DISABLE TRIGGER {t}_invarianti")
        if occupazioni:  # W-VEH-001 (0041): nessun DELETE
            conn.execute("ALTER TABLE operator_commitment DISABLE TRIGGER operator_commitment_invarianti")
        if sforamenti:  # W-STA-006 (0040): registro di sola aggiunta
            conn.execute(
                "ALTER TABLE operator_operational_event DISABLE TRIGGER operator_operational_event_invarianti"
            )
        if turni:  # W-STA-005 (0036): revisioni e segmenti senza DELETE
            conn.execute("ALTER TABLE shift_segment DISABLE TRIGGER shift_segment_no_change")
            conn.execute("ALTER TABLE shift_revision DISABLE TRIGGER shift_revision_no_delete")
        formati = bool(conn.execute("SELECT to_regclass('shift_import_mapping')").fetchone()[0])  # type: ignore[index]
        if formati:  # W-CFG-008 (0039): formati e versioni senza DELETE
            conn.execute("ALTER TABLE shift_import_mapping DISABLE TRIGGER shift_import_mapping_no_delete")
            conn.execute(
                "ALTER TABLE shift_import_mapping_version "
                "DISABLE TRIGGER shift_import_mapping_version_no_change"
            )
        if importazioni:  # W-STA-003 (0038): lotti senza DELETE, righe solo fuori dall'anteprima
            conn.execute("ALTER TABLE shift_import_row DISABLE TRIGGER shift_import_row_invarianti")
            conn.execute("ALTER TABLE shift_import_batch DISABLE TRIGGER shift_import_batch_no_delete")
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            if checklist:
                for t in reversed(CHECKLIST):
                    conn.execute(f"DELETE FROM {t}")  # noqa: S608 (nomi fissi)
            if occupazioni:
                conn.execute("DELETE FROM operator_commitment")
            if sforamenti:
                conn.execute("DELETE FROM operator_operational_event")
            if turni:
                conn.execute("DELETE FROM shift_segment")
                conn.execute("DELETE FROM shift_revision")
            if importazioni:
                conn.execute("DELETE FROM shift_import_row")
                conn.execute("DELETE FROM shift_import_batch")
            if formati:
                conn.execute("DELETE FROM shift_import_mapping_version")
                conn.execute("DELETE FROM shift_import_mapping")
            if trasferimenti:  # W-STA-002 (0032): FK circolari rinviabili, poi assegnazioni e richieste
                conn.execute("SET CONSTRAINTS ALL DEFERRED")
                conn.execute("DELETE FROM operator_site_assignment")
                conn.execute("DELETE FROM operator_transfer_request")
            conn.execute("DELETE FROM operator_event")
            conn.execute("UPDATE account SET operator_id = NULL WHERE operator_id IS NOT NULL")
            if dotazioni:  # W-VEH-006 (0035)
                conn.execute("DELETE FROM operator_equipment")
            conn.execute("DELETE FROM operator_qualification")
            conn.execute("DELETE FROM operator")
        conn.execute("ALTER TABLE account ENABLE TRIGGER account_operator_invarianti")
        if checklist:
            for t in CHECKLIST:
                conn.execute(f"ALTER TABLE {t} ENABLE TRIGGER {t}_invarianti")
        if occupazioni:
            conn.execute("ALTER TABLE operator_commitment ENABLE TRIGGER operator_commitment_invarianti")
        if sforamenti:
            conn.execute(
                "ALTER TABLE operator_operational_event ENABLE TRIGGER operator_operational_event_invarianti"
            )
        if turni:
            conn.execute("ALTER TABLE shift_segment ENABLE TRIGGER shift_segment_no_change")
            conn.execute("ALTER TABLE shift_revision ENABLE TRIGGER shift_revision_no_delete")
        if importazioni:
            conn.execute("ALTER TABLE shift_import_row ENABLE TRIGGER shift_import_row_invarianti")
            conn.execute("ALTER TABLE shift_import_batch ENABLE TRIGGER shift_import_batch_no_delete")
        if formati:
            conn.execute("ALTER TABLE shift_import_mapping ENABLE TRIGGER shift_import_mapping_no_delete")
            conn.execute(
                "ALTER TABLE shift_import_mapping_version "
                "ENABLE TRIGGER shift_import_mapping_version_no_change"
            )
        conn.execute("ALTER TABLE operator_event ENABLE TRIGGER operator_event_no_change")


def inserisci_operatore(
    dsn: str,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    codice: str,
    nome: str = "Nome",
    cognome: str = "Cognome",
    stato: str = "attivo",
) -> uuid.UUID:
    """Un operatore inserito direttamente (ruolo e DSN a scelta del chiamante), contesto dell'azienda."""
    with psycopg.connect(dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        riga: Any = c.execute(
            "INSERT INTO operator (tenant_id, code, first_name, last_name, main_site_id) "
            "VALUES (%s, %s, %s, %s, %s) RETURNING id",
            (tenant, codice, nome, cognome, sede),
        ).fetchone()
        if stato != "attivo":
            c.execute(
                "UPDATE operator SET status = %s, status_reason_code = 'altro' WHERE id = %s",
                (stato, riga[0]),
            )
    return uuid.UUID(str(riga[0]))
