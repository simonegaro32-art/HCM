"""Ambiente di prova per i veicoli (W-VEH-002): pulizia delle tabelle di storico, inserimenti sintetici.

`svuota_veicoli_di_prova` serve solo ai test: gli eventi sono di sola aggiunta e il `downgrade` della
0033 rifiuta (prova) se esiste anche una riga. Prima del `downgrade base` il proprietario sospende il solo
trigger di sola aggiunta (DDL, il limite noto dei registri) e toglie le righe sintetiche, azienda per
azienda. Va chiamata PRIMA delle altre pulizie (i veicoli si riferiscono a sedi e account). Codici e targhe
inventati."""

from __future__ import annotations

import uuid
from typing import Any

import psycopg

from tests.pianificazione_ambiente import svuota_pianificazione_di_prova

PERMESSO_RISORSE = "operativo.risorse.gestire"
TARGA = "ZQ987XW"  # targa sentinella: non deve comparire in audit, eventi, log, outbox o errori
CODICE = "MEZZOZQX"


def svuota_veicoli_di_prova(owner_dsn: str) -> None:
    svuota_pianificazione_di_prova(owner_dsn)  # 0047: le tabelle di pianificazione citano queste
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('vehicle_event')").fetchone()[0]:  # type: ignore[index]
            return
        rientri = bool(conn.execute("SELECT to_regclass('vehicle_operational_event')").fetchone()[0])  # type: ignore[index]
        occupazioni = bool(conn.execute("SELECT to_regclass('vehicle_commitment')").fetchone()[0])  # type: ignore[index]
        conn.execute("ALTER TABLE vehicle_event DISABLE TRIGGER vehicle_event_no_change")
        if occupazioni:  # 0041 (W-VEH-001): nessun DELETE
            conn.execute("ALTER TABLE vehicle_commitment DISABLE TRIGGER vehicle_commitment_invarianti")
        if rientri:  # 0034 (W-VEH-007)
            conn.execute(
                "ALTER TABLE vehicle_operational_event DISABLE TRIGGER vehicle_operational_event_invarianti"
            )
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            if occupazioni:
                conn.execute("DELETE FROM vehicle_commitment")
            if rientri:
                conn.execute("DELETE FROM vehicle_operational_event")
            conn.execute("DELETE FROM vehicle_event")
            conn.execute("DELETE FROM vehicle_unavailability")
            conn.execute("DELETE FROM vehicle")
        conn.execute("ALTER TABLE vehicle_event ENABLE TRIGGER vehicle_event_no_change")
        if occupazioni:
            conn.execute("ALTER TABLE vehicle_commitment ENABLE TRIGGER vehicle_commitment_invarianti")
        if rientri:
            conn.execute(
                "ALTER TABLE vehicle_operational_event ENABLE TRIGGER vehicle_operational_event_invarianti"
            )


def inserisci_veicolo(
    dsn: str, tenant: uuid.UUID, sede: uuid.UUID, codice: str, targa: str, stato: str = "attivo"
) -> uuid.UUID:
    """Un veicolo inserito direttamente (ruolo e DSN a scelta del chiamante), contesto dell'azienda."""
    with psycopg.connect(dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        riga: Any = c.execute(
            "INSERT INTO vehicle (tenant_id, site_id, code, plate_normalized) VALUES (%s, %s, %s, %s) "
            "RETURNING id",
            (tenant, sede, codice, targa),
        ).fetchone()
        if stato != "attivo":
            c.execute("UPDATE vehicle SET status = %s WHERE id = %s", (stato, riga[0]))
    return uuid.UUID(str(riga[0]))
