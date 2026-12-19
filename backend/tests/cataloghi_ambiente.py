"""Ambiente di prova per i cataloghi (W-CFG-007): pulizia delle tabelle di sola aggiunta,
inserimenti sintetici.

`svuota_cataloghi_di_prova` serve solo ai test: revisioni, requisiti ed eventi sono di sola aggiunta e il
`downgrade` della 0028 rifiuta (prova) se esiste anche una riga. Prima del `downgrade base` il proprietario
sospende i soli trigger di sola aggiunta (DDL, il limite noto dei registri) e toglie le righe sintetiche,
azienda per azienda.
"""

from __future__ import annotations

import uuid
from typing import Any

import psycopg

from tests.pianificazione_ambiente import svuota_pianificazione_di_prova

PERMESSO_CATALOGHI = "configurazione.cataloghi"
SOLA_AGGIUNTA = (
    "service_revision",
    "service_role_requirement",
    "service_equipment_requirement",
    "catalog_event",
)
ORDINE_CANCELLAZIONE = (
    "catalog_event",
    "service_equipment_requirement",
    "service_role_requirement",
    "service_revision",
)


def svuota_cataloghi_di_prova(owner_dsn: str) -> None:
    svuota_pianificazione_di_prova(owner_dsn)  # 0047: le tabelle di pianificazione citano queste
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('catalog_event')").fetchone()[0]:  # type: ignore[index]
            return
        for tabella in SOLA_AGGIUNTA:
            conn.execute(f"ALTER TABLE {tabella} DISABLE TRIGGER {tabella}_no_change")
        conn.execute("ALTER TABLE service_catalog DISABLE TRIGGER service_catalog_revisione")
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            conn.execute("UPDATE service_catalog SET current_revision_id = NULL")
            for tabella in ORDINE_CANCELLAZIONE:
                conn.execute(f"DELETE FROM {tabella}")  # noqa: S608
            conn.execute("DELETE FROM service_catalog")
            conn.execute("DELETE FROM equipment_type")
            conn.execute("DELETE FROM qualification")
        for tabella in SOLA_AGGIUNTA:
            conn.execute(f"ALTER TABLE {tabella} ENABLE TRIGGER {tabella}_no_change")
        conn.execute("ALTER TABLE service_catalog ENABLE TRIGGER service_catalog_revisione")


def inserisci_voce(
    dsn: str, tenant: uuid.UUID, tabella: str, codice: str, etichetta: str = "Etichetta", attiva: bool = True
) -> uuid.UUID:
    """Una qualifica o un tipo di dotazione inseriti direttamente (ruolo e DSN a scelta del chiamante)."""
    colonna = "name" if tabella == "service_catalog" else "label"
    with psycopg.connect(dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        riga: Any = c.execute(
            f"INSERT INTO {tabella} (tenant_id, code, {colonna}, active) VALUES (%s, %s, %s, %s) "  # noqa: S608
            f"RETURNING id",
            (tenant, codice, etichetta, attiva),
        ).fetchone()
    return uuid.UUID(str(riga[0]))
