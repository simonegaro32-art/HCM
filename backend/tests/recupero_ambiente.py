"""Ambiente di prova del recupero dell'accesso (W-SEC-005): app vera, ruolo applicativo reale, posta finta.

Solo dati sintetici: indirizzi `@esempio.test`, UUID casuali, codici azienda inventati. Il provider finto
conserva i messaggi in memoria (nessuna rete). Il token del link si legge dal frammento del corpo del
messaggio finto, come farebbe l'utente; non esiste altro modo di ottenerlo (il database conserva solo il
digest).
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from hcm_backend.posta import MessaggioEmail, Posta
from tests.account_ambiente import T0, Azienda, azienda_nuova, riga, righe
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, Banco, utente

SEGNAPOSTO = uuid.UUID("00000000-0000-0000-0000-00000000fa11")
URL_PUBBLICO = "https://hub.prova"
ORIGINE_WEB = "https://hub.prova"
WEB = {"X-HCM-Client": "web", "Origin": ORIGINE_WEB}
_TOKEN = re.compile(r"#t=([A-Za-z0-9_-]{86})")
START = "/api/v1/auth/recovery/start"
COMPLETE = "/api/v1/auth/recovery/complete"
VERIFICA_START = "/api/v1/me/email/verification/start"
VERIFICA_COMPLETE = "/api/v1/me/email/verification/complete"


def email_nuova(prefisso: str = "u") -> str:
    return f"{prefisso}-{uuid.uuid4().hex[:10]}@esempio.test"


def con_email(owner: str, az: Azienda, account_id: uuid.UUID, email: str | None = None) -> str:
    """Email verificata assegnata dal migrator (il provisioning): il runtime non puo scriverla in SQL."""
    email = email or email_nuova()
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE account SET verified_email = %s, email_verified_at = %s WHERE id = %s",
            (email, T0, account_id),
        )
    return email


def totp_diretto(app_dsn: str, az: Azienda, account_id: uuid.UUID) -> None:
    """TOTP attivo senza passare dall'API (segreto sintetico: non genera codici validi)."""
    with psycopg.connect(app_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("SELECT auth_totp_prepara(%s, %s, 'abcdef01', %s)", (account_id, b"\x01" * 40, T0))
        c.execute("SELECT auth_totp_attiva(%s, 1, %s)", (account_id, T0))


def sql(owner: str, az: Azienda | uuid.UUID, testo: str, *args: Any) -> list[tuple[Any, ...]]:
    """Righe lette col migrator nel contesto dell'azienda (anche il segnaposto)."""
    tenant = az.id if isinstance(az, Azienda) else az
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        return c.execute(testo, args).fetchall()


def scrivi(owner: str, az: Azienda, testo: str, *args: Any) -> None:
    with psycopg.connect(owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(testo, args)


def eventi(owner: str, az: Azienda | uuid.UUID, azione: str) -> list[tuple[Any, ...]]:
    """(esito, motivo, tipo dell'attore, bersaglio, soggetto, attore verificato) in ordine di tempo."""
    return sql(
        owner,
        az,
        "SELECT outcome, reason_code, actor_kind, target_ref, subject_account_ref, attore_verificato "
        "FROM security_audit_event WHERE action_code = %s ORDER BY occurred_at, id",
        azione,
    )


class Rec:
    """App con posta finta e due client (Bearer e web con cookie)."""

    def __init__(self, banco: Banco, client: TestClient, web: TestClient, posta: Posta) -> None:
        self.banco, self.client, self.web, self.posta = banco, client, web, posta
        self.owner, self.app_dsn = banco.owner, banco.app

    @property
    def finta(self) -> Any:
        assert self.posta.finta is not None
        return self.posta.finta

    def azienda(self) -> Azienda:
        return azienda_nuova(self.owner)

    def messaggi(self, destinatario: str, categoria: str | None = None) -> list[MessaggioEmail]:
        return [
            m
            for m in self.finta.per_destinatario(destinatario)
            if categoria is None or m.categoria == categoria
        ]

    def token(self, destinatario: str, categoria: str = "recupero") -> str:
        """Token dell'ULTIMO messaggio di quella categoria all'indirizzo (dal frammento del link)."""
        trovati = self.messaggi(destinatario, categoria)
        assert trovati, "nessun messaggio"
        m = _TOKEN.search(trovati[-1].corpo)
        assert m is not None, "nessun token nel messaggio"
        return m.group(1)

    def avvia(self, codice: str, email: str, **kw: Any) -> Any:
        return self.client.post(START, json={"company_code": codice, "email": email}, **kw)

    def completa(self, token: str, nuova: str, codice: str | None = None, **kw: Any) -> Any:
        corpo: dict[str, Any] = {"token": token, "new_password": nuova}
        if codice is not None:
            corpo["totp_code"] = codice
        return self.client.post(COMPLETE, json=corpo, **kw)

    def login(self, az: Azienda, nome: str, pw: str = PWD, client: TestClient | None = None) -> Any:
        return (client or self.client).post(
            "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": pw}
        )

    def sessione(self, az: Azienda, nome: str, pw: str = PWD) -> dict[str, Any]:
        r = self.login(az, nome, pw)
        assert r.status_code == 200 and r.json()["status"] == "authenticated", r.text
        corpo: dict[str, Any] = r.json()
        return corpo

    @staticmethod
    def bearer(corpo: dict[str, Any]) -> dict[str, str]:
        return {"Authorization": f"Bearer {corpo['ticket']}"}

    def utente_con_email(
        self, az: Azienda, ruolo: str = "operatore", **kw: Any
    ) -> tuple[uuid.UUID, str, str]:
        """(id, username, email verificata) di un account con la password di prova."""
        account_id, nome = utente(self.owner, az, ruolo=ruolo, **kw)
        return account_id, nome, con_email(self.owner, az, account_id)

    def stato_account(self, az: Azienda, account_id: uuid.UUID) -> tuple[Any, ...]:
        r = riga(
            self.owner,
            az,
            "SELECT status, version, auth_revision, verified_email FROM account WHERE id = %s",
            account_id,
        )
        assert r is not None
        return r

    def sfide(self, az: Azienda, account_id: uuid.UUID, kind: str) -> list[tuple[Any, ...]]:
        return righe(
            self.owner,
            az,
            "SELECT consumed_at, attempts, delivery_state FROM auth_challenge "
            "WHERE account_id = %s AND kind = %s ORDER BY created_at, id",
            account_id,
            kind,
        )


def costruisci(owner_dsn: str, app_dsn: str, **extra: Any) -> tuple[Rec, Any]:
    """App + banco + posta; restituisce (Rec, app). Il chiamante possiede il ciclo di vita del TestClient."""
    banco = Banco(owner_dsn, app_dsn)
    posta = Posta.con_provider_finto()
    app = create_app(
        Settings(
            database_url=app_dsn,
            environment="test",
            ticket_chiave=CHIAVE_TICKET,
            totp_chiave=CHIAVE_TOTP,
            origini_ws=(ORIGINE_WEB,),
            url_pubblico=URL_PUBBLICO,
            email_adattatore="finto",
            **extra,
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
        posta=posta,
    )
    banco.audit.collega(app)
    client = TestClient(app).__enter__()
    web = TestClient(app, base_url=ORIGINE_WEB)
    return Rec(banco, client, web, posta), app


@pytest.fixture(scope="module")
def rec(owner_dsn: str, app_dsn: str) -> Iterator[Rec]:
    migrate.run(owner_dsn, "upgrade", "head")
    r, _app = costruisci(owner_dsn, app_dsn)
    try:
        yield r
    finally:
        r.client.__exit__(None, None, None)
        migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=False)
def pulito(rec: Rec) -> Iterator[Rec]:
    """Orologio e casella ripartono da zero per ogni prova (le aziende sono nuove: nessuna interferenza)."""
    rec.banco.reset()
    rec.finta.svuota()
    yield rec


@pytest.fixture
def az(pulito: Rec) -> Azienda:
    return pulito.azienda()
