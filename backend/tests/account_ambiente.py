"""Ambiente di prova per gli account (W-SEC-002): aziende e account sintetici, autenticatore di prova.

Solo dati sintetici: UUID casuali, nomi inventati. L'autenticatore di prova vive in `tests/`, mai in `src/`:
associa un ticket a `(sessione, tenant, account)` e non porta ruolo, stato o ambiti (si leggono dal database).
Gli account di partenza li inserisce il migrator, come farebbe il provisioning (il primo D arriva con M04).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

import psycopg
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, audit, realtime
from hcm_backend.password import calcola_hash

HASH_SINTETICO = calcola_hash("password sintetica 1234")
T0 = datetime(2030, 1, 7, 8, 0, tzinfo=UTC)


@dataclass
class Azienda:
    id: uuid.UUID
    s1: uuid.UUID
    s2: uuid.UUID


def azienda_nuova(owner_dsn: str) -> Azienda:
    """Una azienda con due sedi, col migrator (provisioning)."""
    az = Azienda(uuid.uuid4(), uuid.uuid4(), uuid.uuid4())
    with psycopg.connect(owner_dsn) as c:
        c.execute(
            "INSERT INTO tenant (id, code, name) VALUES (%s, %s, 'Azienda sintetica')", (az.id, az.id.hex)
        )
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        for sede, codice in ((az.s1, "S1"), (az.s2, "S2")):
            c.execute(
                "INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, %s, 'Sede omonima')",
                (sede, az.id, codice),
            )
    return az


def inserisci(
    owner_dsn: str,
    az: Azienda,
    ruolo: str,
    sedi: list[uuid.UUID],
    stato: str = "attivo",
    da_cambiare: bool = False,
    username: str | None = None,
) -> uuid.UUID:
    nuovo = uuid.uuid4()
    with psycopg.connect(owner_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code, status) "
            "VALUES (%s, %s, %s, 'Nome sintetico', %s, %s)",
            (nuovo, az.id, username or f"u-{nuovo.hex[:12]}", ruolo, stato),
        )
        for sede in sedi:
            c.execute(
                "INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_by) "
                "VALUES (%s, %s, %s, %s)",
                (az.id, nuovo, sede, nuovo),
            )
        c.execute(
            "INSERT INTO credential (tenant_id, account_id, password_hash, algorithm_params, must_change, "
            "temp_expires_at) VALUES (%s, %s, %s, 'argon2id', %s, %s)",
            (az.id, nuovo, HASH_SINTETICO, da_cambiare, T0 if da_cambiare else None),
        )
    return nuovo


def riga(owner_dsn: str, az: Azienda, sql: str, *args: Any) -> tuple[Any, ...] | None:
    """Una riga letta col migrator, nel contesto dell'azienda indicata."""
    with psycopg.connect(owner_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        return c.execute(sql, args).fetchone()


def righe(owner_dsn: str, az: Azienda, sql: str, *args: Any) -> list[tuple[Any, ...]]:
    with psycopg.connect(owner_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        return c.execute(sql, args).fetchall()


@dataclass
class AutenticatoreProva:
    """Vive sul server: ticket -> sessione con account. Nessun ruolo, nessuno stato, nessun ambito."""

    tickets: dict[str, realtime.Sessione] = field(default_factory=dict)

    def emetti(self, tenant: uuid.UUID, account_id: uuid.UUID | None) -> str:
        ticket = uuid.uuid4().hex
        self.tickets[ticket] = realtime.Sessione(uuid.uuid4().hex, tenant, account_id)
        return ticket

    def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
        return self.tickets.get(ticket)

    def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
        return ambito == "tenant"


@dataclass
class CatturaAudit:
    eventi: list[audit.EventoAudit] = field(default_factory=list)

    def registra(self, evento: audit.EventoAudit) -> None:
        self.eventi.append(evento)


@dataclass
class ImpattiFinti:
    """Implementazione finta dell'aggancio visite (M06): registra le chiamate e restituisce o solleva."""

    risultato: list[account.Impatto] = field(default_factory=list)
    errore: Exception | None = None
    chiamate: list[tuple[uuid.UUID, uuid.UUID]] = field(default_factory=list)

    async def analizza(
        self, conn: AsyncConnection, tenant_id: uuid.UUID, account_id: uuid.UUID
    ) -> list[account.Impatto]:
        self.chiamate.append((tenant_id, account_id))
        if self.errore is not None:
            raise self.errore
        return self.risultato


class Orologio:
    def __init__(self) -> None:
        self.ora = T0

    def __call__(self) -> datetime:
        return self.ora


def senza_correlazione(corpo: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in corpo.items() if k != "correlation_id"}
