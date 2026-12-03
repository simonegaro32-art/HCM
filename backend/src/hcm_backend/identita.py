"""Identita dell'attore: chi agisce, con quale ruolo e su quali sedi (W-SEC-002; HCM-04 SEC-POL-006).

Il ticket (o, dopo W-SEC-004, la sessione) porta solo `(sessione, tenant, account)`: il ruolo, lo stato e
gli ambiti NON viaggiano nel ticket e non si fidano mai del client. Si rileggono dal database, sotto RLS,
nella transazione del comando: una sospensione ha effetto dalla richiesta successiva (nessuna cache).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass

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


@dataclass(frozen=True)
class Attore:
    """Account che esegue il comando, ricaricato dal database: mai dal client."""

    account_id: uuid.UUID
    tenant_id: uuid.UUID
    ruolo: str
    site_ids: frozenset[uuid.UUID]


async def carica_attore(conn: AsyncConnection, sessione: Sessione) -> Attore | None:
    """Attore attivo della sessione, o None (account assente, di altra azienda, non attivo, senza account).

    Il contesto tenant deve essere gia impostato dal modulo `contesto` nella stessa transazione: l'account di
    un'altra azienda non e visibile (RLS) e produce lo stesso None di un account inesistente.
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
    return Attore(sessione.account_id, sessione.tenant_id, str(riga[0]), frozenset(riga[3]))
