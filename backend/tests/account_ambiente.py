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
from fastapi.testclient import TestClient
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

    def emetti(self, tenant: uuid.UUID, account_id: uuid.UUID | None, auth_revision: int | None = 1) -> str:
        ticket = uuid.uuid4().hex
        self.tickets[ticket] = realtime.Sessione(
            uuid.uuid4().hex, tenant, account_id, auth_revision, da_ticket=False
        )
        return ticket

    def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
        return self.tickets.get(ticket)

    def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
        # Solo identita: l'autorizzazione degli ambiti e `permessi.ambito_consentito` sull'attore riletto dal
        # database (W-SEC-001). Qui basta che l'ambito abbia la forma della grammatica.
        return ambito == "tenant" or ambito.startswith(("site:", "account:"))


@dataclass
class CatturaAudit:
    """Registro di prova (W-SEC-009): tiene gli eventi in memoria E li scrive sul database reale con lo stesso
    `RegistroAuditDb` di produzione (stessa transazione, stessi vincoli, stessi alert). Cosi ogni prova
    esistente esercita anche la scrittura vera e un evento fuori forma farebbe fallire il test. Un evento
    entra in memoria solo se la scrittura e riuscita (o, per una negazione, e stata tentata)."""

    eventi: list[audit.EventoAudit] = field(default_factory=list)
    reale: audit.RegistroAuditDb | None = None

    def collega(self, app: Any) -> None:
        """Lega la scrittura reale al motore dell'app (`app.state.engine`, esposto per le prove)."""
        self.reale = audit.RegistroAuditDb(app.state.engine)

    def collega_motore(self, engine: Any) -> None:
        self.reale = audit.RegistroAuditDb(engine)

    async def registra(self, evento: audit.EventoAudit, conn: AsyncConnection | None = None) -> None:
        if self.reale is not None:
            await self.reale.registra(evento, conn)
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


class Env:
    def __init__(self, owner: str, dsn: str, client: TestClient) -> None:
        self.owner, self.dsn, self.client = owner, dsn, client
        self.auth, self.audit, self.impatti, self.orologio = (
            AutenticatoreProva(),
            CatturaAudit(),
            ImpattiFinti(),
            Orologio(),
        )

    def azienda(self) -> Azienda:
        return azienda_nuova(self.owner)

    def utente(
        self, az: Azienda, ruolo: str, sedi: list[uuid.UUID] | None = None, stato: str = "attivo"
    ) -> tuple[uuid.UUID, dict[str, str]]:
        """Account sintetico attivo (ambito S1 se non indicato) e le sue intestazioni di accesso."""
        sedi = sedi if sedi is not None else [az.s1]
        account_id = inserisci(self.owner, az, ruolo, sedi, stato)
        return account_id, self.intestazioni(az, account_id)

    def intestazioni(self, az: Azienda, account_id: uuid.UUID | None, **extra: str) -> dict[str, str]:
        revisione = 1
        if account_id is not None:  # come una sessione vera: la revisione corrente all'emissione
            r = riga(self.owner, az, "SELECT auth_revision FROM account WHERE id = %s", account_id)
            revisione = int(r[0]) if r else 1
        return {"Authorization": f"Bearer {self.auth.emetti(az.id, account_id, revisione)}", **extra}

    def url(self, az: Azienda | uuid.UUID, *parti: Any) -> str:
        tenant = az.id if isinstance(az, Azienda) else az
        return "/".join([f"/api/v1/tenants/{tenant}/accounts", *map(str, parti)]).rstrip("/")

    def versione(self, az: Azienda, account_id: uuid.UUID) -> int:
        r = riga(self.owner, az, "SELECT version FROM account WHERE id = %s", account_id)
        assert r is not None
        return int(r[0])

    def stato(self, az: Azienda, account_id: uuid.UUID) -> tuple[Any, ...]:
        r = riga(
            self.owner,
            az,
            "SELECT status, version, auth_revision, display_name FROM account WHERE id = %s",
            account_id,
        )
        assert r is not None
        return r

    def crea(
        self,
        az: Azienda | uuid.UUID,
        h: dict[str, str],
        ruolo: str,
        sedi: list[uuid.UUID],
        nome: str | None = None,
    ) -> Any:
        return self.client.post(
            self.url(az),
            headers=h,
            json={
                "username": f"nuovo-{uuid.uuid4().hex[:10]}",
                "display_name": nome or "Nome sintetico",
                "role_code": ruolo,
                "site_ids": [str(s) for s in sedi],
            },
        )

    def se(self, az: Azienda, account_id: uuid.UUID) -> dict[str, str]:
        return {"If-Match": f'"{self.versione(az, account_id)}"'}


def svuota_rettifiche_di_prova(owner_dsn: str) -> None:
    """Solo per i test: toglie le rettifiche sintetiche prima di un `downgrade`, che per PER-064 le rifiuta.

    Il proprietario sospende il solo trigger di cancellazione (DDL, il limite noto di W-HIS-001) per ogni
    azienda, nella stessa transazione, poi lo ripristina. Nessuna via analoga nel codice applicativo.
    """
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('operational_history_event')").fetchone()[0]:  # type: ignore[index]
            return
        colonna = conn.execute(
            "SELECT 1 FROM pg_attribute WHERE attrelid = 'operational_history_event'::regclass "
            "AND attname = 'corrects_event_id' AND NOT attisdropped"
        ).fetchone()
        if colonna is None:
            return
        conn.execute(
            "ALTER TABLE operational_history_event DISABLE TRIGGER operational_history_event_no_delete"
        )
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            conn.execute("DELETE FROM operational_history_event WHERE corrects_event_id IS NOT NULL")
        conn.execute(
            "ALTER TABLE operational_history_event ENABLE TRIGGER operational_history_event_no_delete"
        )


def svuota_dispositivi_riusati_di_prova(owner_dsn: str) -> None:
    """Solo per i test: separa le righe `device` revocate della stessa installazione (DEC-46) prima di un
    `downgrade`, che per 0019 le rifiuta in modo esplicito.

    Il proprietario sospende il solo trigger di immutabilita (DDL, come `svuota_rettifiche_di_prova`) e
    assegna alle righe revocate un'installazione casuale, per ogni azienda, nella stessa transazione, poi lo
    ripristina. Le righe restano (le FK da sessioni e titoli non si toccano). Nessuna via analoga nell'app.
    """
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('device')").fetchone()[0]:  # type: ignore[index]
            return
        conn.execute("ALTER TABLE device DISABLE TRIGGER device_invarianti")
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            conn.execute(
                "UPDATE device d SET app_instance_id = gen_random_uuid() WHERE d.revoked_at IS NOT NULL "
                "AND EXISTS (SELECT 1 FROM device e WHERE e.tenant_id = d.tenant_id "
                "AND e.account_id = d.account_id AND e.app_instance_id = d.app_instance_id AND e.id <> d.id)"
            )
        conn.execute("ALTER TABLE device ENABLE TRIGGER device_invarianti")
