"""Contesto tenant: l'unico punto in cui il backend imposta `hcm.tenant_id` (W-ARC-005, REQ-ARC-005).

HCM-04 SEC-POL-005, HCM-08 API-002, HCM-07 DAT-019; HCM-05 ARCH-VAL-005/015.

- Il tenant arriva sempre dall'identità autenticata lato server (una `Sessione`, un job già
  rivalidato, il ciclo di manutenzione): mai dal JSON, dai parametri o dalle intestazioni del client.
  Qui si accetta un `uuid.UUID` o un `PrincipalServer` (tipo nominale); stringhe e duck typing sono rifiutati.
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

from sqlalchemy import Connection, Engine, text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import osservabilita

VARIABILE = "hcm.tenant_id"
_IMPOSTA = text("SELECT set_config('hcm.tenant_id', :t, true)")
_LEGGI = text("SELECT current_setting('hcm.tenant_id', true)")
_E_MANUTENZIONE = text("SELECT pg_has_role(current_user, 'hcm_maintenance', 'member')")
_ELENCO = text("SELECT id FROM tenant ORDER BY id")


class ErroreContestoTenant(Exception):
    """Contesto tenant non impostabile in modo sicuro."""


class FuoriTransazione(ErroreContestoTenant):
    """Il contesto tenant richiede una transazione aperta: fuori, non si opera."""


class PrincipalServer:
    """Base nominale delle identità autenticate lato server (es. `realtime.Sessione`).

    Solo le sottoclassi dichiarate nel codice del server sono accettate come origine del tenant: niente
    duck typing, quindi un modello costruito da input del client (anche con un campo `tenant_id`) è rifiutato.
    """

    tenant_id: uuid.UUID


def tenant_di(origine: uuid.UUID | PrincipalServer) -> uuid.UUID:
    """Estrae e valida il tenant. Solo UUID o PrincipalServer: niente stringhe, niente UUID nullo."""
    if isinstance(origine, uuid.UUID):
        tenant: object = origine
    elif isinstance(origine, PrincipalServer):
        tenant = origine.tenant_id
    else:
        raise ErroreContestoTenant("origine del tenant non ammessa")
    if not isinstance(tenant, uuid.UUID) or tenant.int == 0:
        raise ErroreContestoTenant("tenant non valido")
    return tenant


def imposta_sync(conn: Connection, origine: uuid.UUID | PrincipalServer) -> uuid.UUID:
    """Imposta il tenant nella transazione già aperta di `conn`; rifiuta se non c'è."""
    tenant = tenant_di(origine)
    if not conn.in_transaction():
        raise FuoriTransazione("contesto tenant senza transazione aperta")
    conn.execute(_IMPOSTA, {"t": str(tenant)})
    if conn.execute(_LEGGI).scalar() != str(tenant):  # autocommit o pooler: il valore sarebbe perso
        raise FuoriTransazione("contesto tenant non persistito nella transazione")
    return tenant


async def imposta(conn: AsyncConnection, origine: uuid.UUID | PrincipalServer) -> uuid.UUID:
    """Versione asincrona di `imposta_sync`."""
    tenant = tenant_di(origine)
    if not conn.in_transaction():
        raise FuoriTransazione("contesto tenant senza transazione aperta")
    await conn.execute(_IMPOSTA, {"t": str(tenant)})
    if (await conn.execute(_LEGGI)).scalar() != str(tenant):
        raise FuoriTransazione("contesto tenant non persistito nella transazione")
    return tenant


@contextmanager
def transazione(engine: Engine, origine: uuid.UUID | PrincipalServer) -> Iterator[Connection]:
    """Apre la transazione (commit in uscita, rollback su errore) con il contesto tenant impostato."""
    with engine.begin() as conn:
        imposta_sync(conn, origine)
        yield conn


@asynccontextmanager
async def transazione_async(
    engine: AsyncEngine, origine: uuid.UUID | PrincipalServer
) -> AsyncIterator[AsyncConnection]:
    async with engine.begin() as conn:
        await imposta(conn, origine)
        yield conn


# --- Ruolo di manutenzione: elenco dei tenant e iterazione ---------------------------------------


def tenant_registrati(engine: Engine) -> list[uuid.UUID]:
    """Id dei tenant, letti col ruolo di manutenzione (SELECT sulla sola colonna `id`).

    Col ruolo runtime, o senza grant, l'elenco è vuoto o vietato: nessuna fuga dell'elenco delle aziende.
    """
    with engine.begin() as conn:
        if conn.execute(_E_MANUTENZIONE).scalar() is not True:
            raise ErroreContestoTenant("l'elenco dei tenant è riservato al ruolo di manutenzione")
        return [r.id for r in conn.execute(_ELENCO)]


@dataclass
class RisultatoManutenzione[T]:
    per_tenant: dict[uuid.UUID, T] = field(default_factory=dict)
    errori: dict[uuid.UUID, str] = field(default_factory=dict)  # solo la classe dell'errore, mai il testo

    @property
    def completo(self) -> bool:
        return not self.errori


def per_ogni_tenant[T](engine: Engine, azione: Callable[[uuid.UUID], T]) -> RisultatoManutenzione[T]:
    """Esegue `azione(tenant)` per ogni tenant; il guasto di uno non ferma gli altri.

    `azione` deve aprire la propria transazione col contesto del tenant ricevuto (helper `transazione`).
    """
    risultato: RisultatoManutenzione[T] = RisultatoManutenzione()
    for tenant in tenant_registrati(engine):
        try:
            risultato.per_tenant[tenant] = azione(tenant)
        except Exception as exc:
            risultato.errori[tenant] = exc.__class__.__name__
            osservabilita.log().warning("manutenzione.tenant_fallito", errore=exc.__class__.__name__)
    return risultato
