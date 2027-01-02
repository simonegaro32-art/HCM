"""Ambiente di prova per i parametri di azienda e sede (W-CFG-002): login reale, ruolo applicativo reale.

Sessioni persistenti vere (login, ticket HMAC): le rotte `S` richiedono il contesto di sede. Dati sintetici.
`svuota_parametri_di_prova` serve solo ai test: lo storico dei parametri e di sola aggiunta e il `downgrade`
della 0027 lo rifiuta (prova): prima del `downgrade base` il proprietario sospende il solo trigger di
immutabilita (DDL, il limite noto del registro) e toglie le revisioni sintetiche, azienda per azienda.
"""

from __future__ import annotations

import uuid
from typing import Any

import psycopg
from fastapi.testclient import TestClient

from hcm_backend import identita
from tests.account_ambiente import Azienda
from tests.auth_ambiente import PWD, Banco, utente

D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
PERMESSO = "configurazione.parametri"
PERMESSO_SEDI = "configurazione.azienda_sedi"


def svuota_parametri_di_prova(owner_dsn: str) -> None:
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('parameter_revision')").fetchone()[0]:  # type: ignore[index]
            return
        conn.execute("ALTER TABLE parameter_revision DISABLE TRIGGER parameter_revision_no_change")
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            conn.execute("DELETE FROM parameter_revision")
        conn.execute("ALTER TABLE parameter_revision ENABLE TRIGGER parameter_revision_no_change")


def svuota_tariffe_di_prova(owner_dsn: str) -> None:
    """Prima di qualifiche, operatori e prestazioni: le tariffe li citano (W-REP-005)."""
    with psycopg.connect(owner_dsn) as conn:
        if not conn.execute("SELECT to_regclass('economic_rate_revision')").fetchone()[0]:  # type: ignore[index]
            return
        conn.execute("ALTER TABLE economic_rate_revision DISABLE TRIGGER economic_rate_revision_no_delete")
        for (tenant,) in conn.execute("SELECT id FROM tenant").fetchall():
            conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            conn.execute("DELETE FROM economic_rate_revision")
        conn.execute("ALTER TABLE economic_rate_revision ENABLE TRIGGER economic_rate_revision_no_delete")


class Amb:
    def __init__(self, banco: Banco, client: TestClient) -> None:
        self.banco, self.client = banco, client

    @property
    def owner(self) -> str:
        return self.banco.owner

    def accesso(self, az: Azienda, nome: str, pw: str = PWD) -> dict[str, str]:
        r = self.client.post(
            "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": pw}
        )
        assert r.status_code == 200, r.text
        return {"Authorization": f"Bearer {r.json()['ticket']}"}

    def utente(
        self, az: Azienda, ruolo: str, sedi: list[uuid.UUID] | None = None
    ) -> tuple[uuid.UUID, dict[str, str]]:
        account_id, nome = utente(self.owner, az, ruolo=ruolo, sedi=sedi)
        return account_id, self.accesso(az, nome)

    def sede(self, h: dict[str, str], sede: uuid.UUID) -> dict[str, str]:
        """Imposta la sede attiva della sessione (richiesta dalle rotte `S`) e restituisce le intestazioni."""
        r = self.client.post("/api/v1/me/context", headers=h, json={"site_id": str(sede)})
        assert r.status_code == 200, r.text
        return h

    def delega(
        self, az: Azienda, a: uuid.UUID, d: uuid.UUID, sede: uuid.UUID, tipo: str = "configurazione"
    ) -> None:
        with psycopg.connect(self.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute(
                "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by) "
                "VALUES (%s, %s, %s, %s, %s)",
                (az.id, a, tipo, sede, d),
            )

    def nega(
        self, az: Azienda, account_id: uuid.UUID, d: uuid.UUID, chiave: str, sede: uuid.UUID | None
    ) -> None:
        with psycopg.connect(self.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute(
                "INSERT INTO permission_exception (tenant_id, account_id, permission_key, scope_site_id, "
                "effect, granted_by) VALUES (%s, %s, %s, %s, 'deny', %s)",
                (az.id, account_id, chiave, sede, d),
            )

    def righe(self, az: Azienda, sql: str, *args: Any) -> list[tuple[Any, ...]]:
        with psycopg.connect(self.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            return c.execute(sql, args).fetchall()

    def revisioni(self, az: Azienda, chiave: str | None = None) -> list[tuple[Any, ...]]:
        """(chiave, sede, revision_no, value, reset) in ordine di scrittura."""
        return self.righe(
            az,
            "SELECT parameter_key, site_id, revision_no, value, reset_to_inherited FROM parameter_revision "
            "WHERE (%s::text IS NULL OR parameter_key = %s) ORDER BY created_at, id",
            chiave,
            chiave,
        )

    def eventi(self, az: Azienda, prefisso: str) -> list[tuple[Any, ...]]:
        """(azione, esito, motivo, sede, bersaglio, tipo, oggetto) degli eventi con quel prefisso."""
        return self.righe(
            az,
            "SELECT action_code, outcome, reason_code, scope_site_id, target_ref, target_type, object_code "
            "FROM security_audit_event WHERE action_code LIKE %s ORDER BY occurred_at, id",
            prefisso + "%",
        )

    def t(self, az: Azienda, *parti: Any) -> str:
        return "/".join([f"/api/v1/tenants/{az.id}", *map(str, parti)])

    def s(self, az: Azienda, sede: uuid.UUID, *parti: Any) -> str:
        return "/".join([f"/api/v1/tenants/{az.id}/sites/{sede}", *map(str, parti)])
