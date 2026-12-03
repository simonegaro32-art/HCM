"""Identita dell'attore: chi agisce, con quale ruolo e su quali sedi (W-SEC-002; HCM-04 SEC-POL-006).

Il ticket (o, dopo W-SEC-004, la sessione) porta solo `(sessione, tenant, account)`: il ruolo, lo stato e
gli ambiti NON viaggiano nel ticket e non si fidano mai del client. Si rileggono dal database, sotto RLS,
nella transazione del comando: una sospensione ha effetto dalla richiesta successiva (nessuna cache).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend.realtime import Sessione

DIREZIONE = "direzione"
AMMINISTRATIVO = "amministrativo"
OPERATORE = "operatore"
RUOLI = (DIREZIONE, AMMINISTRATIVO, OPERATORE)
ATTIVO = "attivo"

_ATTORE = text(
    "SELECT a.role_code, a.status, a.auth_revision, "
    "COALESCE((SELECT array_agg(s.site_id ORDER BY s.site_id) FROM account_site_scope s "
    "WHERE s.tenant_id = a.tenant_id AND s.account_id = a.id AND s.revoked_at IS NULL), '{}') "
    "FROM account a WHERE a.tenant_id = :t AND a.id = :a"
)
_SEDI_AZIENDA = text("SELECT id FROM site WHERE tenant_id = :t")
# Eccezioni e deleghe attive (W-SEC-001): rilette a ogni richiesta, nessuna cache.
_ECCEZIONI = text(
    "SELECT permission_key, scope_site_id, effect FROM permission_exception "
    "WHERE tenant_id = :t AND account_id = :a AND revoked_at IS NULL ORDER BY permission_key, scope_site_id"
)
_DELEGHE = text(
    "SELECT kind, site_id FROM delegation "
    "WHERE tenant_id = :t AND account_id = :a AND revoked_at IS NULL ORDER BY kind, site_id"
)


@dataclass(frozen=True)
class EccezioneAttiva:
    """Eccezione individuale attiva: `sede` None = tutte le sedi (solo `deny`)."""

    chiave: str
    sede: uuid.UUID | None
    effetto: str


@dataclass(frozen=True)
class DelegaAttiva:
    tipo: str
    sede: uuid.UUID


@dataclass(frozen=True)
class Attore:
    """Account che esegue il comando, ricaricato dal database: mai dal client."""

    account_id: uuid.UUID
    tenant_id: uuid.UUID
    ruolo: str
    site_ids: frozenset[uuid.UUID]
    eccezioni: frozenset[EccezioneAttiva] = frozenset()
    deleghe: frozenset[DelegaAttiva] = frozenset()
    revisione: int | None = None  # `auth_revision` attuale dell'account (None se non caricata)
    # Tutte le sedi dell'azienda (m-d): serve all'ambito `tenant`, riservato a chi le copre tutte. None =
    # non caricate: l'ambito `tenant` e negato (fail closed).
    sedi_azienda: frozenset[uuid.UUID] | None = None


async def _completa(
    conn: AsyncConnection, tenant_id: uuid.UUID, account_id: uuid.UUID, base: Attore
) -> Attore:
    parametri = {"t": tenant_id, "a": account_id}
    eccezioni = frozenset(
        EccezioneAttiva(str(r[0]), r[1], str(r[2])) for r in await conn.execute(_ECCEZIONI, parametri)
    )
    deleghe = frozenset(DelegaAttiva(str(r[0]), r[1]) for r in await conn.execute(_DELEGHE, parametri))
    sedi = frozenset(r[0] for r in await conn.execute(_SEDI_AZIENDA, {"t": tenant_id}))
    return replace(base, eccezioni=eccezioni, deleghe=deleghe, sedi_azienda=sedi)


async def carica_attore(conn: AsyncConnection, sessione: Sessione) -> Attore | None:
    """Attore attivo della sessione, o None (account assente, di altra azienda, non attivo, senza account).

    Il contesto tenant deve essere gia impostato dal modulo `contesto` nella stessa transazione: l'account di
    un'altra azienda non e visibile (RLS) e produce lo stesso None di un account inesistente. Ruolo, ambiti,
    eccezioni e deleghe si rileggono a ogni richiesta (nessuna cache): una revoca ha effetto subito.
    """
    if sessione.account_id is None:
        return None
    riga = (await conn.execute(_ATTORE, {"t": sessione.tenant_id, "a": sessione.account_id})).one_or_none()
    if riga is None or riga[1] != ATTIVO or riga[0] not in RUOLI:
        return None
    # Fail closed: una sessione senza revisione, o con revisione diversa dal database, non vale. Una
    # riattivazione (o un cambio di ambiti) invalida cosi i ticket emessi prima (HCM-08 API-006).
    if sessione.auth_revision is None or sessione.auth_revision != riga[2]:
        return None
    base = Attore(
        sessione.account_id, sessione.tenant_id, str(riga[0]), frozenset(riga[3]), revisione=int(riga[2])
    )
    return await _completa(conn, sessione.tenant_id, sessione.account_id, base)


async def carica_attore_corrente(
    conn: AsyncConnection, sessione: Sessione, account_id: uuid.UUID
) -> Attore | None:
    """Stato attuale di un account della stessa azienda, senza controllo della revisione del ticket.

    Serve a rivalutare gli ambiti dei WebSocket di un account dopo una riduzione dei suoi permessi (la
    revisione e appena avanzata: il suo ticket non vale piu per nuove richieste, ma la connessione aperta va
    ridotta, non solo ignorata). Il tenant viene dalla sessione dell'attore che ha eseguito il comando.
    """
    riga = (await conn.execute(_ATTORE, {"t": sessione.tenant_id, "a": account_id})).one_or_none()
    if riga is None or riga[1] != ATTIVO or riga[0] not in RUOLI:
        return None
    base = Attore(account_id, sessione.tenant_id, str(riga[0]), frozenset(riga[3]), revisione=int(riga[2]))
    return await _completa(conn, sessione.tenant_id, account_id, base)
