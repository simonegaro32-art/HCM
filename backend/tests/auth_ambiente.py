"""Ambiente di prova per l'autenticazione (W-SEC-003): account con password note, servizio e clock finto.

Solo dati sintetici. Le password sono inventate; gli hash si calcolano una volta sola per password (cache).
Il servizio si costruisce con le stesse chiavi dell'app di prova: i ticket dell'uno valgono per l'altra.
"""

from __future__ import annotations

import asyncio
import functools
import uuid
from collections.abc import Awaitable, Callable
from datetime import timedelta
from typing import Any

import psycopg
from sqlalchemy.ext.asyncio import AsyncEngine

from hcm_backend import autenticazione, db, password, totp
from hcm_backend.ticket import TicketHMAC, derivata
from tests.account_ambiente import T0, Azienda, CatturaAudit, Orologio

CHIAVE_TICKET = "t" * 40
CHIAVE_TOTP = "o" * 40
CHIAVE_SFIDE = derivata(CHIAVE_TICKET, "sfida")
PWD = "Nuvola-Verde-Cavolo-41"  # noqa: S105  password robusta di prova
PWD_2 = "Tramonto-Rosso-Pesca-58"  # noqa: S105
TEMP = "Zk9Qw4Tn7Xp2Rb5Ym8Ls"  # password temporanea di prova (20 caratteri)
ORIGINE = "203.0.113.7"  # documentazione RFC 5737


@functools.cache
def hash_di(valore: str) -> str:
    return password.calcola_hash(valore)


def utente(
    owner: str,
    az: Azienda,
    *,
    ruolo: str = "operatore",
    sedi: list[uuid.UUID] | None = None,
    stato: str = "attivo",
    pw: str = PWD,
    temporanea: bool = False,
    scade: Any = None,
    username: str | None = None,
) -> tuple[uuid.UUID, str]:
    """Account con credenziale nota, inserito dal migrator (come farebbe il provisioning)."""
    nuovo = uuid.uuid4()
    nome = username or f"u{nuovo.hex[:10]}"
    h = hash_di(pw)
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO account (id, tenant_id, username_normalized, display_name, role_code, status) "
            "VALUES (%s, %s, %s, 'Nome sintetico', %s, %s)",
            (nuovo, az.id, nome, ruolo, stato),
        )
        for sede in sedi if sedi is not None else [az.s1]:
            c.execute(
                "INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_by) "
                "VALUES (%s, %s, %s, %s)",
                (az.id, nuovo, sede, nuovo),
            )
        c.execute(
            "INSERT INTO credential (tenant_id, account_id, password_hash, algorithm_params, must_change, "
            "temp_expires_at, changed_at) VALUES (%s, %s, %s, 'argon2id', %s, %s, %s)",
            (az.id, nuovo, h, temporanea, (scade or T0 + timedelta(hours=72)) if temporanea else None, T0),
        )
    return nuovo, nome


def leggi(owner: str, az: Azienda, sql: str, *args: Any) -> list[tuple[Any, ...]]:
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        return c.execute(sql, args).fetchall()


def revisione(owner: str, az: Azienda, account_id: uuid.UUID) -> int:
    return int(leggi(owner, az, "SELECT auth_revision FROM account WHERE id = %s", account_id)[0][0])


def esegui[R](dsn: str, scenario: Callable[[AsyncEngine], Awaitable[R]]) -> R:
    """Esegue uno scenario asincrono con un motore del ruolo applicativo reale, poi lo chiude."""

    async def go() -> R:
        engine = db.make_engine(dsn)
        try:
            return await scenario(engine)
        finally:
            await engine.dispose()

    return asyncio.run(go())


class Banco:
    """Servizio di autenticazione con orologio e audit finti; `servizio(engine)` lo lega al motore."""

    def __init__(self, owner: str, app: str) -> None:
        self.owner, self.app = owner, app
        self.orologio = Orologio()
        self.audit = CatturaAudit()
        self.emettitore = TicketHMAC(CHIAVE_TICKET, orologio=self.orologio)
        self.cifratore = totp.Cifratore(CHIAVE_TOTP)

    def servizio(
        self, engine: AsyncEngine, cifratore: totp.Cifratore | None = None
    ) -> autenticazione.ServizioAutenticazione:
        self.audit.collega_motore(engine)  # scrittura reale sul registro, come in produzione
        return autenticazione.ServizioAutenticazione(
            engine, self.audit, self.emettitore, cifratore or self.cifratore, CHIAVE_TICKET, self.orologio
        )

    def avanza(self, **durata: float) -> None:
        self.orologio.ora = self.orologio.ora + timedelta(**durata)

    def reset(self) -> None:
        self.orologio.ora = T0
        self.audit.eventi.clear()
