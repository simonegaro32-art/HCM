"""I file dentro messaggi e annunci: modelli, lettura e collegamento (W-CHT-003, W-CHT-010; PER-051; DEC-181…184; DoR M09 §7).

Un file si carica prima (`allegati_messaggi.py`), poi un messaggio o un annuncio lo cita con il `client_file_id` scelto da chi lo ha
caricato. Si collega solo se e pulito, dello stesso autore e della stessa sede, e non e gia in un altro messaggio: lo ricontrolla il
database (0068). Un file mandato non si toglie e non si cambia.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, identita, permessi

CH_ALLEGATI = "operativo.comunicazioni.allegati"  # PER-051
MASSIMI = 5  # VALORE PROVVISORIO (TBD-23): per messaggio o annuncio
M_NON_PRONTO = "allegato_non_pronto"
M_RIFIUTATO = "allegato_rifiutato"
M_USATO = "allegato_gia_usato"

Contenitore = Literal["message_id", "announcement_id"]


class AllegatoNonPronto(account.ConflittoRisorsa):
    """Non ancora arrivato o in controllo: si riprova fra poco. Senza motivo: non e una negazione da registrare."""

    voce = (M_NON_PRONTO, "Un allegato non e ancora pronto")


class AllegatoUsato(account.ConflittoRisorsa):
    voce = (M_USATO, "Un allegato e gia in un altro messaggio")


class FilAllegato(BaseModel):
    """`client_file_id` solo per i propri: il telefono riconosce il file che ha gia."""

    id: uuid.UUID
    name: str
    media_type: str
    size_bytes: int
    client_file_id: uuid.UUID | None


def _diversi(v: list[uuid.UUID]) -> list[uuid.UUID]:
    if len(set(v)) != len(v):
        raise ValueError("allegato ripetuto")
    return v


Allegati = Annotated[
    list[uuid.UUID],
    Field(max_length=MASSIMI, description="I `client_file_id` dei file gia caricati, nell'ordine in cui si mostrano"),
    AfterValidator(_diversi),
]  # fmt: skip


def colonna(contenitore: Contenitore, riga: str) -> str:
    """Gli allegati della riga, come elenco JSON."""
    return (
        "COALESCE((SELECT jsonb_agg(jsonb_build_object('id', f.id, 'name', f.original_name, 'media_type', f.media_type, "
        "'size_bytes', f.size_bytes, 'client_file_id', f.client_file_id) ORDER BY k.position) FROM communication_attachment k "
        "JOIN communication_file f ON f.tenant_id = k.tenant_id AND f.id = k.file_id "
        f"WHERE k.tenant_id = {riga}.tenant_id AND k.{contenitore} = {riga}.id), '[]'::jsonb)"
    )


def id_cliente(contenitore: Contenitore, riga: str) -> str:
    """Solo i `client_file_id`, nell'ordine: per riconoscere lo stesso invio."""
    return (
        "ARRAY(SELECT f.client_file_id FROM communication_attachment k "
        "JOIN communication_file f ON f.tenant_id = k.tenant_id AND f.id = k.file_id "
        f"WHERE k.tenant_id = {riga}.tenant_id AND k.{contenitore} = {riga}.id ORDER BY k.position)"
    )


def leggi(valore: list[dict[str, Any]], proprio: bool) -> list[FilAllegato]:
    return [FilAllegato(**(v if proprio else {**v, "client_file_id": None})) for v in valore]


_FILA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_TROVA = text(
    "SELECT f.client_file_id, f.id, f.site_id, c.stato, "
    "EXISTS (SELECT 1 FROM communication_attachment k WHERE k.tenant_id = f.tenant_id AND k.file_id = f.id) "
    "FROM communication_file f JOIN tec_allegato c ON c.tenant_id = f.tenant_id AND c.id = f.id "
    "WHERE f.tenant_id = :t AND f.author_account_id = :a AND f.client_file_id = ANY(:quali)"
)
_COLLEGA = {
    k: text(
        f"INSERT INTO communication_attachment (tenant_id, file_id, {k}, position) VALUES (:t, :f, :dove, :n)"
    )
    for k in ("message_id", "announcement_id")
}


def chiave_fila(tenant: uuid.UUID, autore: uuid.UUID) -> str:
    return f"file:{tenant}:{autore}"


async def in_fila(conn: AsyncConnection, tenant: uuid.UUID, autore: uuid.UUID) -> None:
    """Caricare, collegare e fare pulizia si aspettano, un autore per volta. Sempre DOPO i blocchi di messaggi e annunci."""
    await conn.execute(_FILA, {"chiave": chiave_fila(tenant, autore)})


async def risolvi(
    conn: AsyncConnection, attore: identita.Attore, s: uuid.UUID, quali: list[uuid.UUID]
) -> list[uuid.UUID]:
    """Gli id dei file da collegare, nell'ordine chiesto; un errore se anche uno solo non si puo mandare."""
    if not quali:
        return []
    if not permessi.consentito(attore, CH_ALLEGATI, s):
        raise account.NonConsentito("permesso_negato", None, {s}, CH_ALLEGATI)
    await in_fila(conn, attore.tenant_id, attore.account_id)
    valori = {"t": attore.tenant_id, "a": attore.account_id, "quali": quali}
    trovati = {r[0]: r for r in (await conn.execute(_TROVA, valori)).all()}
    # prima cio che non si risolve aspettando
    for r in trovati.values():
        if r[2] != s or r[3] in ("infetto", "rimosso"):
            raise account.RichiestaNonValida(M_RIFIUTATO, None, {s}, CH_ALLEGATI, "attachments")
        if r[4]:
            raise AllegatoUsato(M_USATO, None, {s}, CH_ALLEGATI)
    if len(trovati) < len(quali) or any(r[3] != "pulito" for r in trovati.values()):
        raise AllegatoNonPronto()
    return [trovati[i][1] for i in quali]


async def collega(
    conn: AsyncConnection, tenant: uuid.UUID, contenitore: Contenitore, dove: uuid.UUID, file: list[uuid.UUID]
) -> None:
    for n, f in enumerate(file, 1):
        await conn.execute(_COLLEGA[contenitore], {"t": tenant, "f": f, "dove": dove, "n": n})
