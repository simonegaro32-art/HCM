"""Archivio e ricerca di messaggi e annunci (W-CHT-020, W-CHT-007; REQ-CHT-020, REQ-CHT-007; PER-046; HCM-08 §9 `chat/search`;
DEC-185…187; DoR M09 §8).

- Si trova solo cio che si puo leggere adesso, con gli stessi filtri dell'elenco dei messaggi: le conversazioni individuali altrui non
  escono e non si contano. L'operatore cerca nella sede in cui lavora adesso.
- Ogni parola cercata deve stare da qualche parte: nel testo, nel nome di un allegato o nel suo contenuto. Basta l'inizio della parola;
  maiuscole, accenti e punteggiatura non contano.
- Il contenuto dei file si cerca solo con PER-051: senza, trovarlo direbbe che cosa c'e scritto. `found_in_files` dice in quali file.
- Senza parole e l'archivio: tutto, dal piu recente, con i filtri.
- `pending_files`, `partial_files` e `unreadable_files`: che cosa la ricerca non ha potuto guardare. Non si tace.
- Le parole cercate non vanno in audit, log o eventi.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import base64
import binascii
import unicodedata
import uuid
from collections.abc import Sequence
from datetime import date, datetime, time, timedelta
from typing import Any, Literal, NamedTuple
from zoneinfo import ZoneInfo

from pydantic import BaseModel, Field
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    annunci,
    file_comunicazioni,
    formati_file,
    identita,
    messaggi,
    permessi,
    sedi,
    visite,
)
from hcm_backend.realtime import Sessione

A_CERCA = "messaggi.cercati"
CH = "operativo.comunicazioni.archivio"  # PER-046
CERCA_MASSIMO = 80
PAROLE_MASSIME = 8
E_CURSORE = "cursore_non_valido"
E_PERIODO = "periodo_non_valido"
E_PAROLE = "ricerca_senza_parole"
# VALORI PROVVISORI
PAGINA = 25

Dove = Literal["sede", "individuale", "annuncio"]
Allegato = Literal["qualsiasi", "foto", "pdf", "word", "excel"]
Urgente = Literal["qualsiasi", "in_attesa", "in_carico", "risolta"]
_FOTO = [formati_file.JPEG, formati_file.PNG]
_TIPI: dict[Allegato, list[str]] = {
    "qualsiasi": [*_FOTO, formati_file.PDF, formati_file.WORD, formati_file.EXCEL],
    "foto": _FOTO,
    "pdf": [formati_file.PDF],
    "word": [formati_file.WORD],
    "excel": [formati_file.EXCEL],
}


class CerFiltri(NamedTuple):
    """`da` e `a`: giorni della sede, compresi."""

    q: str = ""
    dove: Dove | None = None
    operatore: uuid.UUID | None = None
    da: date | None = None
    a: date | None = None
    allegato: Allegato | None = None
    urgente: Urgente | None = None
    cursore: str | None = None


class CerVoce(BaseModel):
    """Un messaggio o un annuncio (`kind` = `annuncio`: con `title`, senza conversazione). `preview`: `body` e solo l'inizio, il resto si
    legge aprendo l'annuncio. `archived_at`: l'annuncio non vale piu, archiviato o scaduto. `found_in_files`: gli allegati nel cui contenuto c'e una parola che il testo non ha."""

    id: uuid.UUID
    kind: Dove
    conversation_id: uuid.UUID | None
    operator_id: uuid.UUID | None
    operator_name: str | None
    office_account_id: uuid.UUID | None
    office_name: str | None
    sequence: int | None
    title: str | None
    body: str
    preview: bool
    archived_at: datetime | None
    author_side: messaggi.Lato
    author_name: str
    mine: bool
    sent_at: datetime
    urgent: messaggi.MesUrgenza | None
    attachments: list[file_comunicazioni.FilAllegato]
    found_in_files: list[uuid.UUID]


class CerPagina(BaseModel):
    """Dal piu recente. `next_cursor`: ce ne sono altri. `pending_files`: allegati il cui contenuto non e ancora stato letto;
    `partial_files`: letti solo in parte, perche lunghi o rovinati; `unreadable_files`: quelli che non si riescono a leggere, si
    trovano solo dal nome. Tutti 0 senza parole da cercare o
    senza PER-051."""

    items: list[CerVoce]
    next_cursor: str | None
    searches_files: bool = Field(description="Cerca anche nel contenuto dei file (PER-051)")
    pending_files: int
    partial_files: int
    unreadable_files: int
    as_of: datetime


# --- SQL -------------------------------------------------------------------------------------------------------------

# i filtri assenti arrivano come NULL: un piano unico per tutte le ricerche non puo toglierli e rilegge i messaggi dal lato sbagliato
# (misurato: 2,9 s invece di 0,5 dalla sesta ricerca in poi). Vale solo per la transazione
_PIANO = text("SET LOCAL plan_cache_mode = force_custom_plan")
_IDS = ARRAY(PGUUID(as_uuid=True))
_PAROLE = text("SELECT ricerca_parole(:q)")
# le parole sono gia ridotte a lettere e cifre da `ricerca_parole`: diventano tsquery senza altro
_CERCATE = "unnest(CAST(:parole AS text[])) p"
_QUERY = "CAST(p || ':*' AS tsquery)"
_FILE = (
    "communication_attachment k JOIN communication_file f ON f.tenant_id = k.tenant_id AND f.id = k.file_id "
    "JOIN tec_allegato z ON z.tenant_id = f.tenant_id AND z.id = f.id AND z.stato = 'pulito' "
    "LEFT JOIN tec_indice_allegato i ON i.tenant_id = f.tenant_id AND i.allegato_id = f.id AND :nei_file "
)


def _condizioni(riga: str, chiave: str, quando: str) -> str:
    """Parole, allegati, periodo e punto da cui ripartire: uguali per messaggi e annunci."""
    miei = f"k.tenant_id = {riga}.tenant_id AND k.{chiave} = {riga}.id"
    return (
        # il testo ha tutte le parole: un confronto solo. Parola per parola soltanto dove ci sono allegati, che sono pochi
        f"AND (CAST(:tutte AS tsquery) IS NULL OR {riga}.ricerca @@ CAST(:tutte AS tsquery) OR ({riga}.attachment_count > 0 AND NOT EXISTS ("
        f"SELECT 1 FROM {_CERCATE} WHERE NOT ({riga}.ricerca @@ {_QUERY} OR EXISTS ("
        f"SELECT 1 FROM {_FILE} WHERE {miei} AND (f.ricerca @@ {_QUERY} OR COALESCE(i.ricerca @@ {_QUERY}, false))))))) "
        f"AND (CAST(:tipi AS text[]) IS NULL OR ({riga}.attachment_count > 0 AND EXISTS (SELECT 1 FROM {_FILE} WHERE {miei} "
        "AND f.media_type = ANY(CAST(:tipi AS text[]))))) "
        f"AND (CAST(:da AS timestamptz) IS NULL OR {quando} >= :da) AND (CAST(:a_fine AS timestamptz) IS NULL OR {quando} < :a_fine) "
        f"AND (CAST(:prima AS timestamptz) IS NULL OR ({quando}, {riga}.id) < (:prima, CAST(:prima_id AS uuid))) "
        f"ORDER BY {quando} DESC, {riga}.id DESC LIMIT :lim"
    )


def _trovati(riga: str, chiave: str) -> str:
    return (
        f"ARRAY(SELECT f.id FROM {_FILE} WHERE k.tenant_id = {riga}.tenant_id AND k.{chiave} = {riga}.id AND EXISTS (SELECT 1 FROM {_CERCATE} "
        f"WHERE i.ricerca @@ {_QUERY} AND NOT {riga}.ricerca @@ {_QUERY}) ORDER BY k.position)"
    )


def _messaggi(ammessa: str) -> Any:
    return text(
        f"SELECT m.id, m.sent_at, c.kind, c.id, c.operator_id, o.last_name || ' ' || o.first_name, c.office_account_id, u.display_name, {_trovati('m', 'message_id')} "
        "FROM chat_message m JOIN conversation c ON c.tenant_id = m.tenant_id AND c.id = m.conversation_id "
        "JOIN operator o ON o.tenant_id = c.tenant_id AND o.id = c.operator_id "
        "LEFT JOIN account u ON u.tenant_id = c.tenant_id AND u.id = c.office_account_id "
        f"WHERE m.tenant_id = :t AND m.site_id = :s AND c.site_id = :s AND {ammessa} "
        "AND (CAST(:dove AS text) IS NULL OR c.kind = :dove) AND (CAST(:operatore AS uuid) IS NULL OR c.operator_id = :operatore) "
        "AND (CAST(:urgente AS text) IS NULL OR (m.urgent AND EXISTS (SELECT 1 FROM chat_urgent_case q WHERE q.tenant_id = m.tenant_id "
        "AND q.message_id = m.id AND :urgente IN ('qualsiasi', q.state)))) "
        + _condizioni("m", "message_id", "m.sent_at")
    )


_UFFICIO, _OPERATORE = _messaggi(messaggi.AMMESSA), _messaggi(messaggi.AMMESSA_OPERATORE)
_ANNUNCI = text(
    f"SELECT n.id, n.published_at, n.title, n.body, w.display_name, n.author_account_id = :a, {file_comunicazioni.colonna('announcement_id', 'n')}, "
    f"{_trovati('n', 'announcement_id')}, {annunci.CHIUSO} FROM announcement n JOIN account w ON w.tenant_id = n.tenant_id AND w.id = n.author_account_id "
    "WHERE n.tenant_id = :t AND n.site_id = :s " + _condizioni("n", "announcement_id", "n.published_at")
)
_INTERI = text(messaggi.CAMPI + "AND m.id = ANY(:ids)").bindparams(bindparam("ids", type_=_IDS))


def _non_cercati(ammessa: str) -> Any:
    return text(
        "SELECT count(*) FILTER (WHERE i.allegato_id IS NULL OR i.esito = 'in_corso'), count(*) FILTER (WHERE i.esito = 'parziale'), "
        "count(*) FILTER (WHERE i.esito = 'non_leggibile') "
        f"FROM {_FILE} WHERE k.tenant_id = :t AND f.site_id = :s AND ("
        "EXISTS (SELECT 1 FROM announcement n WHERE :annunci AND n.tenant_id = k.tenant_id AND n.id = k.announcement_id AND n.site_id = :s) "
        "OR EXISTS (SELECT 1 FROM chat_message m JOIN conversation c ON c.tenant_id = m.tenant_id AND c.id = m.conversation_id "
        f"WHERE m.tenant_id = k.tenant_id AND m.id = k.message_id AND c.site_id = :s AND {ammessa}))"
    )


_NON_CERCATI_UFFICIO, _NON_CERCATI_OPERATORE = (
    _non_cercati(x) for x in (messaggi.AMMESSA, messaggi.AMMESSA_OPERATORE)
)


# --- Punto da cui ripartire ------------------------------------------------------------------------------------------


def _scrivi_cursore(quando: datetime, i: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{quando.isoformat()}|{i}".encode()).decode().rstrip("=")


def _leggi_cursore(v: str) -> tuple[datetime, uuid.UUID] | None:
    try:
        quando, _, i = base64.urlsafe_b64decode(v + "=" * (-len(v) % 4)).decode().partition("|")
        istante = datetime.fromisoformat(quando)
        if istante.tzinfo is None or not 2000 <= istante.year <= 2200:
            return None
        return istante, uuid.UUID(i)
    except (ValueError, binascii.Error):
        return None


def _giorno(g: date, fuso: ZoneInfo) -> datetime:
    return datetime.combine(g, time.min, fuso)


class ServizioRicerca:
    def __init__(self, servizio: visite.ServizioVisite) -> None:
        self.visite, self.orologio = servizio, servizio.orologio

    async def _cerca(
        self, conn: AsyncConnection, attore: identita.Attore, s: uuid.UUID, op: uuid.UUID | None, f: CerFiltri
    ) -> CerPagina:
        def puo(chiave: str) -> bool:
            return permessi.consentito(attore, chiave, s)

        def rifiuta(codice: str, campo: str) -> account.RichiestaNonValida:
            return account.RichiestaNonValida(codice, None, {s}, CH, campo)

        canale, individuale, degli_annunci = (
            puo(k) for k in (messaggi.CH_CANALE, messaggi.CH_INDIVIDUALE, annunci.CH_LEGGI)
        )
        if not puo(CH) or not (canale or individuale or degli_annunci):
            raise account.NonConsentito("permesso_negato", None, {s}, CH)
        prima = _leggi_cursore(f.cursore) if f.cursore else None
        if f.cursore and prima is None:
            raise rifiuta(E_CURSORE, "cursor")
        if any(g is not None and not 2000 <= g.year <= 2200 for g in (f.da, f.a)) or (
            f.da and f.a and f.a < f.da
        ):
            raise rifiuta(E_PERIODO, "to")
        cercato = "".join(" " if unicodedata.category(c)[0] == "C" else c for c in f.q)
        parole: list[str] = (await conn.execute(_PAROLE, {"q": cercato})).scalar_one()
        if (f.q.strip() and not parole) or len(parole) > PAROLE_MASSIME:
            raise rifiuta(E_PAROLE, "q")
        _nome, fuso_ = (await conn.execute(messaggi.SEDE, {"t": attore.tenant_id, "s": s})).one()
        fuso = ZoneInfo(fuso_)
        nei_file = puo(file_comunicazioni.CH_ALLEGATI)
        valori = {
            "ora": self.orologio(), "t": attore.tenant_id, "a": attore.account_id, "s": s, "op": op, "canale": canale, "individuale": individuale,
            "annunci": degli_annunci, "parole": parole, "tutte": " & ".join(f"{p}:*" for p in parole) or None, "nei_file": nei_file, "dove": f.dove, "operatore": f.operatore,
            "urgente": f.urgente, "tipi": _TIPI[f.allegato] if f.allegato else None, "lim": PAGINA + 1,
            "da": _giorno(f.da, fuso) if f.da else None, "a_fine": _giorno(f.a + timedelta(days=1), fuso) if f.a else None,
            "prima": prima[0] if prima else None, "prima_id": prima[1] if prima else None,
        }  # fmt: skip
        righe: list[Any] = []
        await conn.execute(_PIANO)
        if f.dove != "annuncio" and (canale or individuale):
            righe += (await conn.execute(_UFFICIO if op is None else _OPERATORE, valori)).all()
        di_messaggi = {r[0] for r in righe}
        # un annuncio non e di un operatore e non e urgente
        if f.dove in (None, "annuncio") and degli_annunci and f.operatore is None and f.urgente is None:
            righe += (await conn.execute(_ANNUNCI, valori)).all()
        righe.sort(key=lambda r: (r[1], r[0].int), reverse=True)
        pagina = righe[:PAGINA]
        ids = [r[0] for r in pagina if r[0] in di_messaggi]
        interi = {
            m.id: m
            for m in map(
                messaggi.messaggio, (await conn.execute(_INTERI, {**valori, "ids": ids})).all() if ids else []
            )
        }
        in_attesa = parziali = illeggibili = 0
        if parole and nei_file:
            conta = _NON_CERCATI_UFFICIO if op is None else _NON_CERCATI_OPERATORE
            in_attesa, parziali, illeggibili = (await conn.execute(conta, valori)).one()
        return CerPagina(
            items=[
                self._di_messaggio(r, interi[r[0]])
                if r[0] in di_messaggi
                else self._di_annuncio(r, op is not None)
                for r in pagina
            ],
            next_cursor=_scrivi_cursore(pagina[-1][1], pagina[-1][0]) if len(righe) > PAGINA else None,
            searches_files=nei_file,
            pending_files=in_attesa,
            partial_files=parziali,
            unreadable_files=illeggibili,
            as_of=self.orologio(),
        )

    @staticmethod
    def _di_messaggio(r: Sequence[Any], m: messaggi.MesMessaggio) -> CerVoce:
        return CerVoce(
            id=m.id, kind=r[2], conversation_id=r[3], operator_id=r[4], operator_name=r[5], office_account_id=r[6], office_name=r[7],
            sequence=m.sequence, title=None, body=m.body, preview=False, archived_at=None, author_side=m.author_side, author_name=m.author_name, mine=m.mine,
            sent_at=m.sent_at, urgent=m.urgent, attachments=m.attachments, found_in_files=r[8],
        )  # fmt: skip

    @staticmethod
    def _di_annuncio(r: Sequence[Any], operatore: bool) -> CerVoce:
        """All'operatore solo l'inizio: leggerlo tutto e aprirlo, e l'apertura si registra (DEC-180)."""
        corpo = r[3][: annunci.ANTEPRIMA] if operatore else r[3]
        return CerVoce(
            id=r[0], kind="annuncio", conversation_id=None, operator_id=None, operator_name=None, office_account_id=None, office_name=None,
            sequence=None, title=r[2], body=corpo, preview=corpo != r[3], archived_at=r[8], author_side="ufficio", author_name=r[4], mine=r[5], sent_at=r[1],
            urgent=None, attachments=file_comunicazioni.leggi(r[6], False), found_in_files=r[7],
        )  # fmt: skip

    async def cerca(self, sede: sedi.SedeAttiva, f: CerFiltri) -> CerPagina:
        async with self.visite.scrittura(sede.sessione, A_CERCA) as conn:
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            return await self._cerca(conn, attore, sede.site_id, None, f)

    async def cerca_mie(self, sessione: Sessione, f: CerFiltri) -> CerPagina:
        async with self.visite.scrittura(sessione, A_CERCA) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione, CH)
            ammesse = sorted(permessi.sedi_abilitate(attore, CH), key=str)
            if not ammesse or op is None:
                raise account.NonConsentito("permesso_negato", None, attore.site_ids, CH)
            return await self._cerca(conn, attore, ammesse[0], op, f)
