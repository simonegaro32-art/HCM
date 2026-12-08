"""Contesto tenant: l'unico punto in cui il backend imposta `hcm.tenant_id` (W-ARC-005, REQ-ARC-005).

HCM-04 SEC-POL-005, HCM-08 API-002, HCM-07 DAT-019; HCM-05 ARCH-VAL-005/015.

- Il tenant arriva sempre dall'identità autenticata lato server (una `Sessione`, un job già
  rivalidato, il ciclo di manutenzione): mai dal JSON, dai parametri o dalle intestazioni del client.
  Qui si accetta un `uuid.UUID` o un oggetto con `tenant_id` (principal); una stringa è rifiutata.
- Il valore vale solo nella transazione corrente (`set_config(..., true)`): a commit o rollback sparisce,
  quindi una connessione riusata dal pool non lo eredita. Fuori da una transazione l'helper rifiuta
  di operare (il valore verrebbe perso o, peggio, resterebbe in una sessione condivisa) e lo verifica
  rileggendo la variabile subito dopo averla scritta.
- Ruolo di manutenzione (alternativa A): non bypassa la RLS e non legge dati di dominio senza contesto;
  legge solo l'elenco degli id dei tenant e itera impostando il contesto di ciascuno con lo stesso helper.
- Nessun altro modulo scrive `set_config('hcm.tenant_id'...)`: lo garantisce test_architettura.
"""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from contextlib import asynccontextmanager, contextmanager
from dataclasses import dataclass, field
from typing import Protocol

from sqlalchemy import Connection, Engine, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import osservabilita

VARIABILE = "hcm.tenant_id"
_IMPOSTA = text("SELECT set_config('hcm.tenant_id', :t, true)")
_LEGGI = text("SELECT current_setting('hcm.tenant_id', true)")
_ELENCO = text("SELECT id FROM tenant ORDER BY id")
_ELENCO_ATTIVI = text("SELECT id FROM tenant WHERE status = 'attivo' ORDER BY id")


class ErroreContestoTenant(Exception):
    """Contesto tenant non impostabile in modo sicuro."""


class FuoriTransazione(ErroreContestoTenant):
    """Il contesto tenant richiede una transazione aperta: fuori, non si opera."""


class Principal(Protocol):
    """Identità autenticata lato server: espone solo il tenant di appartenenza (es. `Sessione`)."""

    @property
    def tenant_id(self) -> uuid.UUID: ...


def tenant_di(origine: uuid.UUID | Principal) -> uuid.UUID:
    """Estrae e valida il tenant. Solo UUID veri: niente stringhe, niente UUID nullo."""
    tenant = origine if isinstance(origine, uuid.UUID) else getattr(origine, "tenant_id", None)
    if not isinstance(tenant, uuid.UUID) or tenant.int == 0:
        raise ErroreContestoTenant("tenant non valido")
    return tenant


def imposta_sync(conn: Connection, origine: uuid.UUID | Principal) -> uuid.UUID:
    """Imposta il tenant nella transazione già aperta di `conn`; rifiuta se non c'è."""
    tenant = tenant_di(origine)
    if not conn.in_transaction():
        raise FuoriTransazione("contesto tenant senza transazione aperta")
    conn.execute(_IMPOSTA, {"t": str(tenant)})
    if conn.execute(_LEGGI).scalar() != str(tenant):  # autocommit o pooler: il valore sarebbe perso
        raise FuoriTransazione("contesto tenant non persistito nella transazione")
    return tenant


async def imposta(conn: AsyncConnection, origine: uuid.UUID | Principal) -> uuid.UUID:
    """Versione asincrona di `imposta_sync`."""
    tenant = tenant_di(origine)
    if not conn.in_transaction():
        raise FuoriTransazione("contesto tenant senza transazione aperta")
    await conn.execute(_IMPOSTA, {"t": str(tenant)})
    if (await conn.execute(_LEGGI)).scalar() != str(tenant):
        raise FuoriTransazione("contesto tenant non persistito nella transazione")
    return tenant


@contextmanager
def transazione(engine: Engine, origine: uuid.UUID | Principal) -> Iterator[Connection]:
    """Apre la transazione (commit in uscita, rollback su errore) con il contesto tenant impostato."""
    with engine.begin() as conn:
        imposta_sync(conn, origine)
        yield conn


@asynccontextmanager
async def transazione_async(
    engine: AsyncEngine, origine: uuid.UUID | Principal
) -> AsyncIterator[AsyncConnection]:
    async with engine.begin() as conn:
        await imposta(conn, origine)
        yield conn


# --- Ruolo di manutenzione: elenco dei tenant e iterazione ---------------------------------------


def tenant_registrati(engine: Engine, *, solo_attivi: bool = True) -> list[uuid.UUID]:
    """Id dei tenant, letti col ruolo di manutenzione (SELECT sulle colonne `id`, `status`).

    Predefinito: SOLO le aziende attive (W-CFG-009, DEC-61): relay, riconciliazione e simili non toccano
    un'azienda disattivata. Chi deve continuare anche per le disattivate (la conservazione) lo dichiara con
    `solo_attivi=False`. Finestra TOCTOU: l'elenco e istantaneo (READ COMMITTED); un'azienda disattivata
    subito dopo la lettura viene ancora trattata in questo giro, mai nel successivo.

    Col ruolo runtime, o senza grant, l'elenco è vuoto o vietato: nessuna fuga dell'elenco delle aziende.
    """
    with engine.begin() as conn:
        return [r.id for r in conn.execute(_ELENCO_ATTIVI if solo_attivi else _ELENCO)]


@dataclass
class RisultatoManutenzione[T]:
    per_tenant: dict[uuid.UUID, T] = field(default_factory=dict)
    errori: dict[uuid.UUID, str] = field(default_factory=dict)  # solo la classe dell'errore, mai il testo

    @property
    def completo(self) -> bool:
        return not self.errori


def per_ogni_tenant[T](
    engine: Engine, azione: Callable[[uuid.UUID], T], *, solo_attivi: bool = True
) -> RisultatoManutenzione[T]:
    """Esegue `azione(tenant)` per ogni tenant attivo (`solo_attivi=False`: per ogni tenant, solo per la
    conservazione); il guasto di uno non ferma gli altri.

    `azione` deve aprire la propria transazione col contesto del tenant ricevuto (helper `transazione`).
    """
    risultato: RisultatoManutenzione[T] = RisultatoManutenzione()
    for tenant in tenant_registrati(engine, solo_attivi=solo_attivi):
        try:
            risultato.per_tenant[tenant] = azione(tenant)
        except Exception as exc:
            risultato.errori[tenant] = exc.__class__.__name__
            osservabilita.log().warning("manutenzione.tenant_fallito", errore=exc.__class__.__name__)
    return risultato
