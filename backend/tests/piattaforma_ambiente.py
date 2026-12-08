"""Ambiente di prova del gestore piattaforma (W-CFG-001): identita sintetiche, accesso e pulizia.

Solo dati sintetici. Il GP si crea come il provisioning, col proprietario dello schema (la riga di comando e
provata a parte); l'app di prova usa i tre ruoli reali (applicativo, piattaforma) e un orologio finto.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import timedelta
from typing import Any

import psycopg
from fastapi.testclient import TestClient

from hcm_backend import password, piattaforma, totp
from tests.account_ambiente import Orologio
from tests.auth_ambiente import CHIAVE_TOTP

PWD_GP = "Cometa-Blu-Lampone-77"  # noqa: S105  password robusta di prova del GP
PWD_GP_ERRATA = "Cometa-Blu-Lampone-00"  # noqa: S105


class Gp:
    """Un gestore piattaforma sintetico con segreto TOTP noto alla prova."""

    def __init__(self, id_: uuid.UUID, username: str, segreto: bytes) -> None:
        self.id, self.username, self.segreto = id_, username, segreto


def nuovo_gp(owner_dsn: str, username: str | None = None, pw: str = PWD_GP) -> Gp:
    """Inserisce un'identita di piattaforma completa (credenziale e TOTP cifrato) col proprietario."""
    gid = uuid.uuid4()
    nome = username or f"gp{gid.hex[:10]}"
    segreto = totp.nuovo_segreto()
    cifrato = totp.Cifratore(CHIAVE_TOTP)
    with psycopg.connect(owner_dsn) as c:
        c.execute(
            "INSERT INTO platform_identity (id, username_normalized, display_name) VALUES (%s, %s, 'Gestore')",  # noqa: E501
            (gid, nome),
        )
        h = password.calcola_hash(pw)
        c.execute(
            "INSERT INTO platform_credential (identity_id, password_hash, algorithm_params) "
            "VALUES (%s, %s, 'argon2id')",
            (gid, h),
        )
        c.execute(
            "INSERT INTO platform_totp (identity_id, secret_cipher, key_version) VALUES (%s, %s, %s)",
            (gid, cifrato.cifra(segreto, piattaforma.RIFERIMENTO_TOTP, gid), cifrato.versione),
        )
    return Gp(gid, nome, segreto)


class Ambiente:
    def __init__(self, owner: str, client: TestClient, orologio: Orologio) -> None:
        self.owner, self.client, self.orologio = owner, client, orologio

    def avanza(self, **durata: float) -> None:
        self.orologio.ora = self.orologio.ora + timedelta(**durata)

    def codice(self, gp: Gp) -> str:
        """Codice TOTP dell'istante corrente; ogni uso avanza l'orologio oltre un passo (niente riuso)."""
        self.avanza(seconds=61)
        return totp.codice(gp.segreto, self.orologio())

    def login(self, gp: Gp, pw: str = PWD_GP) -> Any:
        return self.client.post("/api/v1/platform/auth/login", json={"username": gp.username, "password": pw})

    def sessione(self, gp: Gp) -> dict[str, Any]:
        """Accesso completo (password e TOTP): il corpo della sessione."""
        sfida = self.login(gp)
        assert sfida.status_code == 200, sfida.text
        r = self.client.post(
            "/api/v1/platform/auth/totp/verify",
            json={"challenge": sfida.json()["challenge"], "code": self.codice(gp)},
        )
        assert r.status_code == 200, r.text
        corpo: dict[str, Any] = r.json()
        return corpo

    @staticmethod
    def intest(ticket: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {ticket}"}

    def attiva(self, ticket: str, codice: str, **extra: Any) -> Any:
        corpo = {
            "code": codice,
            "name": "Azienda sintetica " + codice,
            "first_site": {"code": "S1", "name": "Sede uno", "timezone": "Europe/Rome"},
            "first_director": {"username": f"dir.{codice}", "display_name": "Direzione sintetica"},
            **extra,
        }
        return self.client.post("/api/v1/platform/tenants", json=corpo, headers=self.intest(ticket))


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None = None) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(dsn) as c:
        if tenant is not None:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield c


def svuota_piattaforma_di_prova(owner_dsn: str) -> None:
    """Solo per i test: toglie identita, sessioni ed eventi di piattaforma prima di un `downgrade`, che la
    0025 rifiuta (sono prova). Il proprietario sospende i trigger degli eventi (DDL, limite noto) e li
    ripristina nella stessa transazione. Nessuna via analoga nel codice applicativo."""
    with psycopg.connect(owner_dsn) as c:
        if not c.execute("SELECT to_regclass('platform_identity')").fetchone()[0]:  # type: ignore[index]
            return
        if c.execute("SELECT to_regclass('tenant_status_event')").fetchone()[0]:  # type: ignore[index]
            # 0026 (W-CFG-009): eventi di stato (sola aggiunta) e aziende disattivate: il downgrade li rifiuta
            c.execute("ALTER TABLE tenant_status_event DISABLE TRIGGER USER")
            c.execute("DELETE FROM tenant_status_event")
            c.execute("ALTER TABLE tenant_status_event ENABLE TRIGGER USER")
            c.execute(
                "UPDATE tenant SET status = 'attivo' "
                "WHERE status = 'disattivato' AND id <> '00000000-0000-0000-0000-00000000fa11'"
            )
        c.execute("ALTER TABLE platform_audit_event DISABLE TRIGGER USER")
        for tabella in (
            "platform_audit_event",
            "platform_session",
            "platform_throttle",
            "platform_totp",
            "platform_credential",
            "platform_identity",
        ):
            c.execute(f"DELETE FROM {tabella}")  # noqa: S608
        c.execute("ALTER TABLE platform_audit_event ENABLE TRIGGER USER")
        c.execute("ALTER TABLE security_audit_event DISABLE TRIGGER USER")
        for (tenant,) in c.execute("SELECT id FROM tenant").fetchall():
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            c.execute("DELETE FROM security_audit_event WHERE actor_kind = 'piattaforma'")
        c.execute("ALTER TABLE security_audit_event ENABLE TRIGGER USER")


def allinea_scadenza_temporanea(owner_dsn: str, tenant: uuid.UUID, orologio: Orologio) -> None:
    """Solo per i test. La scadenza della temporanea rigenerata la calcola il database (`now()`, DEC-59),
    mentre le prove usano un orologio finto nel 2030: la si porta a 72 ore dall'orologio finto, come farebbe
    un database con lo stesso orologio dell'applicazione."""
    with psycopg.connect(owner_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        # Prima di spostarla: la scadenza salvata deve essere quella calcolata dal database (now() + 72 ore),
        # su una sola credenziale temporanea (la prima Direzione dell'azienda nuova).
        righe = c.execute(
            "SELECT account_id, abs(extract(epoch FROM temp_expires_at - (now() + interval '72 hours'))) "
            "FROM credential WHERE must_change AND temp_expires_at IS NOT NULL"
        ).fetchall()
        assert len(righe) == 1, righe
        account_id, scarto = righe[0]
        assert scarto < 300, "la scadenza rigenerata non e' now() + 72 ore del database"
        c.execute(
            "UPDATE credential SET temp_expires_at = %s WHERE account_id = %s",
            (orologio() + timedelta(hours=72), account_id),
        )
