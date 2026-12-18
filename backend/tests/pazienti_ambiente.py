"""Ambiente di prova per i pazienti (W-REQ-001, W-REQ-007, W-HUB-029): pulizia e dati SINTETICI.

`svuota_pazienti_di_prova` serve solo ai test: gli eventi sono di sola aggiunta, lo storico operativo e
immutabile e il `downgrade` della 0044 rifiuta (prova) se esiste anche una riga. Prima del `downgrade base` il
proprietario sospende i soli trigger di sola aggiunta (DDL, il limite noto dei registri) e toglie le righe
sintetiche, azienda per azienda. Va chiamata PRIMA delle altre pulizie (i pazienti si riferiscono a sedi e
account). Nomi, telefoni e indirizzi INVENTATI, coordinate ARTIFICIALI: nessuna persona o luogo reale."""

from __future__ import annotations

import uuid
from typing import Any

import psycopg

from tests.pianificazione_ambiente import svuota_pianificazione_di_prova

PERMESSO_PAZIENTE = "operativo.paziente.anagrafica"
# Sentinelle: non devono comparire in audit, eventi, storico, log, outbox o messaggi d'errore.
NOME = "Zefirina"
COGNOME = "Quarantotti"
TELEFONO = "+39 055 0100777"
VIA = "Via dei Girasoli Inventati"
CIVICO = "88z"
CITTA = "Cittanova Fittizia"
CAP = "99901"
REFERENTE = "Ottone Inesistente"
TEL_REFERENTE = "055 0100888"
CITOFONO = "Citofono Zq7"
NOTE = "Cancello verde, suonare due volte, cortile interno senza scalini"
SENTINELLE = (NOME, COGNOME, TELEFONO, VIA, CITTA, REFERENTE, TEL_REFERENTE, CITOFONO, "cancello verde")


def corpo_paziente(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {"first_name": NOME, "last_name": COGNOME, "phone": TELEFONO}
    base.update(extra)
    return base


def domicilio(**extra: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "street": VIA,
        "civic": CIVICO,
        "city": CITTA,
        "postal_code": CAP,
        "coordinates": {"east": 100.25, "north": 10.75},
        "contact_name": REFERENTE,
        "contact_phone": TEL_REFERENTE,
        "floor": "2",
        "lift": False,
        "parking": "in cortile",
        "intercom": CITOFONO,
        "access_notes": NOTE,
    }
    base.update(extra)
    return base


def svuota_pazienti_di_prova(owner_dsn: str) -> None:
    svuota_pianificazione_di_prova(owner_dsn)  # 0047: le tabelle di pianificazione citano queste
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('patient_event')").fetchone()[0]:  # type: ignore[index]
            return
        conn.execute("ALTER TABLE patient_event DISABLE TRIGGER patient_event_no_change")
        conn.execute(
            "ALTER TABLE operational_history_event DISABLE TRIGGER operational_history_event_no_delete"
        )
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            conn.execute("DELETE FROM operational_history_event WHERE aggregate_type = 'paziente'")
            conn.execute("DELETE FROM patient_event")
            conn.execute("DELETE FROM patient_address")
            conn.execute("DELETE FROM patient_site_access")
            conn.execute("DELETE FROM patient")
        conn.execute(
            "ALTER TABLE operational_history_event ENABLE TRIGGER operational_history_event_no_delete"
        )
        conn.execute("ALTER TABLE patient_event ENABLE TRIGGER patient_event_no_change")


def inserisci_paziente(
    dsn: str,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    autore: uuid.UUID,
    nome: str = "Ada",
    cognome: str = "Fittizi",
) -> uuid.UUID:
    """Un paziente con l'accesso `creazione` alla sede (ruolo e DSN a scelta del chiamante)."""
    with psycopg.connect(dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        riga: Any = c.execute(
            "INSERT INTO patient (tenant_id, first_name, last_name, phone, created_by) "
            "VALUES (%s, %s, %s, '055 0100123', %s) RETURNING id",
            (tenant, nome, cognome, autore),
        ).fetchone()
        c.execute(
            "INSERT INTO patient_site_access (tenant_id, patient_id, site_id, access_basis, granted_by) "
            "VALUES (%s, %s, %s, 'creazione', %s)",
            (tenant, riga[0], sede, autore),
        )
    return uuid.UUID(str(riga[0]))
