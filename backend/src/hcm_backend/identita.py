"""Identita dell'attore: chi agisce, con quale ruolo e su quali sedi (W-SEC-002; HCM-04 SEC-POL-006).

Il ticket (o, dopo W-SEC-004, la sessione) porta solo `(sessione, tenant, account)`: il ruolo, lo stato e
gli ambiti NON viaggiano nel ticket e non si fidano mai del client. Si rileggono dal database, sotto RLS,
nella transazione del comando: una sospensione ha effetto dalla richiesta successiva (nessuna cache).
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime, timedelta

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
# Sessione persistente (W-SEC-004): non revocata, entro la scadenza assoluta, con la stessa `auth_revision`
# dell'account (JOIN con `account`), di un'azienda attiva e con la stessa revisione di accesso dell'emissione
# (W-CFG-009, DEC-62: dopo una riattivazione le sessioni emesse prima restano invalide). Stessa
# transazione e stesso contesto RLS della rilettura dell'attore.
# La colonna `limitata` (DEC-43): la sessione e legata a un dispositivo con wipe richiesto e non confermato.
_SESSIONE = text(
    "SELECT s.last_activity_at, COALESCE(d.wipe_requested_at IS NOT NULL AND d.wipe_ack_at IS NULL, false) "
    "FROM session s "
    "JOIN account a ON a.tenant_id = s.tenant_id AND a.id = s.account_id "
    "JOIN tenant t ON t.id = s.tenant_id AND t.status = 'attivo' "
    "AND t.access_revision = s.tenant_access_revision "
    "LEFT JOIN device d ON d.tenant_id = s.tenant_id AND d.id = s.device_id "
    "WHERE s.tenant_id = :t AND s.id = :s AND s.account_id = :a AND s.revoked_at IS NULL "
    "AND s.absolute_expires_at > :now AND s.auth_revision = a.auth_revision"
)
_ATTIVITA = text(
    "UPDATE session SET last_activity_at = :now "
    "WHERE tenant_id = :t AND id = :s AND revoked_at IS NULL AND last_activity_at < :soglia"
)
AGGIORNA_ATTIVITA = timedelta(minutes=5)
_SEDI_AZIENDA = text("SELECT id FROM site WHERE tenant_id = :t")
# Ambito dipendente dal tempo dell'account Operatore collegato a un operatore (W-STA-002, D4, SV-05): la sede
# di destinazione dell'assegnazione non annullata che contiene `now` (al piu una: vincolo di esclusione) e il
# prossimo CONFINE, cioe il primo istante futuro in cui la sede effettiva cambia (fine dell'assegnazione in
# corso o inizio della prossima). Nessun job: il ritorno alla sede principale e un fatto del tempo.
_OPERATORE_SEDE = text(
    "SELECT o.main_site_id, "
    "(SELECT s.destination_site_id FROM operator_site_assignment s WHERE s.tenant_id = o.tenant_id "
    "AND s.operator_id = o.id AND s.cancelled_at IS NULL AND s.period @> CAST(:now AS timestamptz)), "
    "(SELECT min(c.confine) FROM ("
    "SELECT upper(s.period) AS confine FROM operator_site_assignment s WHERE s.tenant_id = o.tenant_id "
    "AND s.operator_id = o.id AND s.cancelled_at IS NULL AND s.period @> CAST(:now AS timestamptz) "
    "UNION ALL "
    "SELECT lower(s.period) FROM operator_site_assignment s WHERE s.tenant_id = o.tenant_id "
    "AND s.operator_id = o.id AND s.cancelled_at IS NULL AND lower(s.period) > CAST(:now AS timestamptz)"
    ") c) "
    "FROM account a JOIN operator o ON o.tenant_id = a.tenant_id AND o.id = a.operator_id "
    "WHERE a.tenant_id = :t AND a.id = :a"
)
# Eccezioni e deleghe attive (W-SEC-001): rilette a ogni richiesta, nessuna cache.
_ECCEZIONI = text(
    "SELECT permission_key, scope_site_id, effect FROM permission_exception "
    "WHERE tenant_id = :t AND account_id = :a AND revoked_at IS NULL ORDER BY permission_key, scope_site_id"
)
_DELEGHE = text(
    "SELECT kind, site_id FROM delegation "
    "WHERE tenant_id = :t AND account_id = :a AND revoked_at IS NULL ORDER BY kind, site_id"
)


class SessioneLimitata(Exception):
    """Sessione legata a un dispositivo con cancellazione remota richiesta e non confermata (DEC-43): ammette
    solo rinnovo, handshake, conferma del wipe e logout. L'unico punto che la solleva e `carica_attore`; il
    gestore di `main` la mappa su 403 `dispositivo_in_cancellazione`, il WebSocket la rifiuta."""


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
    # Solo per un account Operatore collegato a un operatore (W-STA-002): il primo istante futuro in cui
    # `site_ids` cambia (fine del trasferimento in corso o inizio del prossimo). None = nessun confine noto.
    confine: datetime | None = None


async def ambito_operatore(
    conn: AsyncConnection,
    tenant_id: uuid.UUID,
    account_id: uuid.UUID,
    base: frozenset[uuid.UUID],
    adesso: datetime,
) -> tuple[frozenset[uuid.UUID], datetime | None]:
    """Ambito EFFETTIVO di un account Operatore a `adesso` e prossimo confine (D4, SV-05).

    Un account NON collegato a un operatore conserva `account_site_scope` (`base`). Un account collegato ha:
    la sede di destinazione se un'assegnazione non annullata contiene `adesso`, altrimenti la sede principale
    dell'operatore; l'insieme VUOTO se la sede principale non e piu fra le sedi dell'account (fail closed:
    l'ambito dell'account non si allarga ne si sposta da qui). Calcolato a ogni richiesta, mai in cache.
    """
    riga = (
        await conn.execute(_OPERATORE_SEDE, {"t": tenant_id, "a": account_id, "now": adesso})
    ).one_or_none()
    if riga is None:
        return base, None
    if riga[0] not in base:
        return frozenset(), None
    return frozenset({riga[1] if riga[1] is not None else riga[0]}), riga[2]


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


def id_sessione(sessione: Sessione) -> uuid.UUID | None:
    """Id della sessione persistente (ticket con `s` = `p` + 32 esadecimali), altrimenti None."""
    if len(sessione.id) != 33 or sessione.id[0] != "p":
        return None
    try:
        return uuid.UUID(hex=sessione.id[1:])
    except ValueError:
        return None


async def sessione_valida(
    conn: AsyncConnection, sessione: Sessione, adesso: datetime, *, ammetti_limitata: bool = False
) -> bool:
    """Una sessione persistente vale solo se la riga esiste, non e revocata, non e scaduta in assoluto e ha
    la revisione dell'account. Aggiorna `last_activity_at` al massimo ogni 5 minuti (nessun timeout di
    inattivita, SEC-POL-010). Una sessione limitata dal wipe (DEC-43) vale solo con `ammetti_limitata`:
    altrimenti solleva `SessioneLimitata`."""
    sid = id_sessione(sessione)
    if sid is None or sessione.account_id is None:
        return False
    riga = (
        await conn.execute(
            _SESSIONE, {"t": sessione.tenant_id, "s": sid, "a": sessione.account_id, "now": adesso}
        )
    ).one_or_none()
    if riga is None:
        return False
    if riga[1] and not ammetti_limitata:
        raise SessioneLimitata
    if riga[0] < adesso - AGGIORNA_ATTIVITA:
        await conn.execute(
            _ATTIVITA,
            {"t": sessione.tenant_id, "s": sid, "now": adesso, "soglia": adesso - AGGIORNA_ATTIVITA},
        )
    return True


async def carica_attore(
    conn: AsyncConnection,
    sessione: Sessione,
    adesso: datetime | None = None,
    *,
    ammetti_limitata: bool = False,
) -> Attore | None:
    """Attore attivo della sessione, o None (account assente, di altra azienda, non attivo, senza account).

    Il contesto tenant deve essere gia impostato dal modulo `contesto` nella stessa transazione: l'account di
    un'altra azienda non e visibile (RLS) e produce lo stesso None di un account inesistente. Ruolo, ambiti,
    eccezioni e deleghe si rileggono a ogni richiesta (nessuna cache): una revoca ha effetto subito.

    Sessione limitata dal wipe (DEC-43): `SessioneLimitata`, salvo `ammetti_limitata` (solo handshake e
    conferma del wipe). Qui, e solo qui, si decide che cosa ammette una sessione limitata.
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
    # Sessione persistente: verifica a ogni richiesta (un ticket senza riga valida non apre nulla). Un ticket
    # firmato dal server (`da_ticket`) senza id di sessione persistente non vale: fail closed.
    persistente = id_sessione(sessione) is not None
    if sessione.da_ticket and not persistente:
        return None
    if persistente and not await sessione_valida(
        conn, sessione, adesso or datetime.now(UTC), ammetti_limitata=ammetti_limitata
    ):
        return None
    adesso = adesso or datetime.now(UTC)
    sedi, confine = await _ambito(
        conn, sessione.tenant_id, sessione.account_id, str(riga[0]), riga[3], adesso
    )
    base = Attore(
        sessione.account_id, sessione.tenant_id, str(riga[0]), sedi, revisione=int(riga[2]), confine=confine
    )
    return await _completa(conn, sessione.tenant_id, sessione.account_id, base)


async def _ambito(
    conn: AsyncConnection,
    tenant_id: uuid.UUID,
    account_id: uuid.UUID,
    ruolo: str,
    sedi: object,
    adesso: datetime,
) -> tuple[frozenset[uuid.UUID], datetime | None]:
    base = frozenset[uuid.UUID](sedi)  # type: ignore[call-overload]
    if ruolo != OPERATORE:  # Direzione e Amministrativo: l'ambito resta quello dell'account
        return base, None
    return await ambito_operatore(conn, tenant_id, account_id, base, adesso)


async def carica_attore_corrente(
    conn: AsyncConnection, tenant_id: uuid.UUID, account_id: uuid.UUID, adesso: datetime | None = None
) -> Attore | None:
    """Stato attuale di un account della stessa azienda, senza controllo della revisione del ticket.

    Serve a rivalutare gli ambiti dei WebSocket di un account dopo una riduzione dei suoi permessi (la
    revisione e appena avanzata: il suo ticket non vale piu per nuove richieste, ma la connessione aperta va
    ridotta, non solo ignorata). Il tenant viene dalla sessione di chi ha eseguito il comando, anche quando
    la riduzione arriva da un altro processo dell'API.
    """
    riga = (await conn.execute(_ATTORE, {"t": tenant_id, "a": account_id})).one_or_none()
    if riga is None or riga[1] != ATTIVO or riga[0] not in RUOLI:
        return None
    sedi, confine = await _ambito(
        conn, tenant_id, account_id, str(riga[0]), riga[3], adesso or datetime.now(UTC)
    )
    base = Attore(account_id, tenant_id, str(riga[0]), sedi, revisione=int(riga[2]), confine=confine)
    return await _completa(conn, tenant_id, account_id, base)
