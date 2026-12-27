"""Annunci di sede (W-CHT-010, W-CHT-011, W-CHT-012, W-CHT-014; CA-CHT-010-01, CA-CHT-011-01, CA-CHT-012-01, CA-CHT-014-01; PER-047…049;
HCM-08 §9; DEC-178…180; DoR M09 §6).

- L'ufficio pubblica, tutti gli operatori che lavorano adesso in quella sede leggono. Nessuna risposta, nessun gruppo, nessuna conferma.
- Un annuncio pubblicato non si modifica: per correggerlo si archivia e se ne pubblica un altro.
- Archiviato: a mano, oppure passato l'ultimo giorno scelto (`expires_at`, mezzanotte della sede). Lo stato si ricava dall'ora, quindi
  vale all'istante e senza lavori in sottofondo. Si legge ancora, e non si cancella.
- Apertura: la prima di ogni operatore, anche fatta senza rete e arrivata dopo. Due telefoni, o due invii, fanno una sola apertura.
  Vuol dire «aperto», non «capito»: nessun sollecito. Le letture dell'ufficio non si registrano.
- L'operatore legge solo la sede in cui lavora adesso (REQ-CHT-014). Un'apertura fatta prima di cambiare sede si registra lo stesso, se
  allora lavorava li.
- Allegati (W-CHT-003): si caricano prima (`allegati_messaggi.py`) e si citano pubblicando. Dopo non se ne aggiungono.
- Titolo e testo non vanno mai in audit, log o eventi.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import AfterValidator, AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, file_comunicazioni, identita, messaggi, permessi, sedi, visite
from hcm_backend.realtime import Sessione

A_ELENCO = "annunci.elenco"
A_PUBBLICA = "annunci.pubblicato"
A_ARCHIVIA = "annunci.archiviato"
A_APERTURE = "annunci.aperture"
A_MIEI = "annunci.miei"
A_LEGGI = "annunci.letto"
A_APERTO = "annunci.aperto"
TIPO = "announcement"
CH_PUBBLICA = "operativo.comunicazioni.annunci_pubblicare"  # PER-047
CH_LEGGI = "operativo.comunicazioni.annunci_leggere"  # PER-048
CH_APERTURE = "operativo.comunicazioni.annunci_visualizzazioni"  # PER-049
M_ANNUNCIO = "annuncio_non_disponibile"
M_ARCHIVIATO = "annuncio_gia_archiviato"
M_TROPPI = "troppi_annunci_attivi"
M_GIORNO = "ultimo_giorno_non_valido"
TITOLO_MASSIMO = 120
TESTO_MASSIMO = 4000
# VALORI PROVVISORI
ATTIVI_MASSIMI = 50  # per sede: cosi stanno tutti in un elenco, anche sul telefono senza rete
PAGINA = 20
ANTEPRIMA = 120
GIORNI_MASSIMI = 366

Stato = Literal["attivi", "archiviati"]
Verifica = Callable[[AsyncConnection], Awaitable[identita.Attore]]


class AnnuncioArchiviato(account.ConflittoRisorsa):
    voce = (M_ARCHIVIATO, "L'annuncio e gia stato archiviato")


class TroppiAnnunci(account.ConflittoRisorsa):
    voce = (M_TROPPI, "Nella sede ci sono gia troppi annunci attivi: archiviane uno")


def _titolo(v: str) -> str:
    return " ".join(messaggi.testo_pulito(v).split())


def _testo(v: str) -> str:
    return messaggi.testo_pulito(v, TESTO_MASSIMO)


Titolo = Annotated[str, Field(min_length=1, max_length=TITOLO_MASSIMO, description="Una riga sola"), AfterValidator(_titolo)]  # fmt: skip
Testo = Annotated[
    str, Field(min_length=1, max_length=TESTO_MASSIMO + 200, description="Testo semplice, al piu 4000 caratteri"), AfterValidator(_testo)
]  # fmt: skip


# --- Modelli ---------------------------------------------------------------------------------------------------------


class AnnVoce(BaseModel):
    """`archived_at`: quando e finito in archivio, a mano o perche scaduto (`expired`). `opened_count`: quanti operatori l'hanno
    aperto. `not_opened_count`: quanti di quelli che lavorano adesso nella sede non l'hanno ancora aperto; solo se e attivo. I due
    conti mancano senza PER-049."""

    id: uuid.UUID
    version: int
    title: str
    body: str
    author_name: str
    published_at: datetime
    expires_at: datetime | None
    archived_at: datetime | None
    expired: bool
    opened_count: int | None
    not_opened_count: int | None
    attachments: list[file_comunicazioni.FilAllegato]


class AnnElenco(BaseModel):
    """Attivi: tutti, dal piu recente. Archiviati: dall'ultimo archiviato; `has_more`: ce ne sono altri (`before` = l'ultimo id)."""

    items: list[AnnVoce]
    has_more: bool
    can_publish: bool
    can_see_views: bool
    can_attach: bool = Field(description="Puo allegare e aprire file (PER-051)")
    as_of: datetime


class AnnPubblica(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: Titolo
    body: Testo
    last_day: date | None = Field(
        default=None,
        description="Ultimo giorno in cui e attivo, nel calendario della sede; senza, resta attivo",
    )
    client_announcement_id: uuid.UUID = Field(
        description="Generato da chi pubblica: un nuovo tentativo non lo duplica"
    )
    attachments: file_comunicazioni.Allegati = Field(default_factory=list)


class AnnArchivia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    observed_version: int = Field(ge=1)


class AnnApertura(BaseModel):
    """`received_at` molto dopo `first_opened_at`: aperto senza rete, l'ora e quella stimata dal telefono."""

    operator_name: str
    first_opened_at: datetime
    received_at: datetime


class AnnAperture(BaseModel):
    """Chi ha aperto l'annuncio, dal primo. Aperto non vuol dire capito."""

    announcement_id: uuid.UUID
    opened_count: int
    not_opened_count: int | None
    items: list[AnnApertura]
    as_of: datetime


class AnnMio(BaseModel):
    """`opened_at`: la prima volta che chi chiede l'ha aperto."""

    id: uuid.UUID
    title: str
    preview: str
    author_name: str
    published_at: datetime
    expires_at: datetime | None
    archived_at: datetime | None
    opened_at: datetime | None
    attachments: list[file_comunicazioni.FilAllegato]


class AnnMiei(BaseModel):
    """`site`: la sede in cui lavora adesso (None: nessuna). `unread_count`: attivi mai aperti."""

    site: messaggi.MesCanale | None
    items: list[AnnMio]
    has_more: bool
    unread_count: int
    can_attach: bool = Field(description="Puo aprire i file allegati (PER-051)")
    as_of: datetime


class AnnMioTesto(AnnMio):
    body: str


def _plausibile(v: datetime) -> datetime:
    if not 2000 <= v.year <= 2200:  # fuori da qui non si converte nemmeno in UTC
        raise ValueError("ora non plausibile")
    return v


class AnnAperto(BaseModel):
    model_config = ConfigDict(extra="forbid")

    opened_at: Annotated[AwareDatetime, AfterValidator(_plausibile)] = Field(
        description="Quando e stato aperto: ora del server stimata dal telefono"
    )


# --- SQL -------------------------------------------------------------------------------------------------------------

_CHIUSO = "COALESCE(n.archived_at, CASE WHEN n.expires_at <= :ora THEN n.expires_at END)"
# gli operatori che lavorano adesso nella sede e possono leggere gli annunci
_DESTINATARI = (
    f"SELECT w.id FROM operator o JOIN account w ON w.tenant_id = o.tenant_id AND w.operator_id = o.id AND w.role_code = 'operatore' "
    f"AND w.status = 'attivo' WHERE o.tenant_id = :t AND o.status = 'attivo' AND {messaggi.SEDE_ADESSO} = :s "
    f"AND {messaggi.LEGGE.format(f"'{CH_LEGGI}'")}"
)
_CAMPI = (
    f"SELECT n.id, n.version, n.title, n.body, w.display_name, n.published_at, n.expires_at, {_CHIUSO} AS chiuso, n.archived_at IS NULL, "
    "CASE WHEN :conti THEN (SELECT count(*) FROM announcement_view v WHERE v.tenant_id = n.tenant_id AND v.announcement_id = n.id) END, "
    f"CASE WHEN :conti AND {_CHIUSO} IS NULL THEN (SELECT count(*) FROM ({_DESTINATARI}) d WHERE NOT EXISTS (SELECT 1 "
    "FROM announcement_view v WHERE v.tenant_id = n.tenant_id AND v.announcement_id = n.id AND v.account_id = d.id)) END, "
    f"{file_comunicazioni.colonna('announcement_id', 'n')} "
    "FROM announcement n JOIN account w ON w.tenant_id = n.tenant_id AND w.id = n.author_account_id WHERE n.tenant_id = :t AND n.site_id = :s "
)
_PRIMA = (
    f"AND (CAST(:prima AS uuid) IS NULL OR ({_CHIUSO}, n.id) < (SELECT {_CHIUSO}, n.id FROM announcement n "
    "WHERE n.tenant_id = :t AND n.site_id = :s AND n.id = :prima)) "
)
_FILTRO: dict[Stato, str] = {
    "attivi": f"AND {_CHIUSO} IS NULL ORDER BY n.published_at DESC, n.id DESC",
    "archiviati": f"AND {_CHIUSO} IS NOT NULL {_PRIMA}ORDER BY {_CHIUSO} DESC, n.id DESC LIMIT :lim",
}
_ELENCO = {k: text(_CAMPI + v) for k, v in _FILTRO.items()}
_UNO = text(_CAMPI + "AND n.id = :i")
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
# una pubblicazione per volta nella sede: due invii uguali si riconoscono e il limite vale davvero
_FILA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_ATTIVI = text(
    f"SELECT count(*) FROM announcement n WHERE n.tenant_id = :t AND n.site_id = :s AND {_CHIUSO} IS NULL"
)
_PER_CLIENTE = text(
    f"SELECT n.id, n.site_id, n.title, n.body, n.expires_at, {file_comunicazioni.id_cliente('announcement_id', 'n')} FROM announcement n "
    "WHERE n.tenant_id = :t AND n.author_account_id = :a AND n.client_announcement_id = :cid"
)
_CREA = text(
    "INSERT INTO announcement (id, tenant_id, site_id, author_account_id, client_announcement_id, title, body, published_at, expires_at, "
    "attachment_count) VALUES (:i, :t, :s, :a, :cid, :titolo, :testo, :ora, :scade, :allegati)"
)
_BLOCCA = text(
    f"SELECT n.version, {_CHIUSO} FROM announcement n WHERE n.tenant_id = :t AND n.site_id = :s AND n.id = :i FOR UPDATE"
)
_ARCHIVIA = text(
    "UPDATE announcement SET archived_at = :ora, archived_by = :a, version = version + 1 WHERE tenant_id = :t AND id = :i"
)
_APERTURE = text(
    "SELECT COALESCE(o.last_name || ' ' || o.first_name, w.display_name), v.first_opened_at, v.received_at FROM announcement_view v "
    "JOIN account w ON w.tenant_id = v.tenant_id AND w.id = v.account_id "
    "LEFT JOIN operator o ON o.tenant_id = w.tenant_id AND o.id = w.operator_id "
    "WHERE v.tenant_id = :t AND v.announcement_id = :i ORDER BY v.first_opened_at, v.account_id"
)
_MIO = (
    f"SELECT n.id, n.title, left(n.body, {ANTEPRIMA}), w.display_name, n.published_at, n.expires_at, {_CHIUSO}, v.first_opened_at, n.body, "
    f"{file_comunicazioni.colonna('announcement_id', 'n')} "
    "FROM announcement n JOIN account w ON w.tenant_id = n.tenant_id AND w.id = n.author_account_id "
    "LEFT JOIN announcement_view v ON v.tenant_id = n.tenant_id AND v.announcement_id = n.id AND v.account_id = :a "
    "WHERE n.tenant_id = :t AND n.site_id = :s "
)
_MIEI = {k: text(_MIO + v) for k, v in _FILTRO.items()}
_UNO_MIO = text(_MIO + "AND n.id = :i")
_DA_APRIRE = text(
    f"SELECT count(*) FROM announcement n WHERE n.tenant_id = :t AND n.site_id = :s AND {_CHIUSO} IS NULL "
    "AND NOT EXISTS (SELECT 1 FROM announcement_view v WHERE v.tenant_id = n.tenant_id AND v.announcement_id = n.id AND v.account_id = :a)"
)
# l'annuncio, se quando l'ha aperto (`:ora`, mai prima della pubblicazione) l'operatore lavorava in quella sede; il permesso e quello di adesso
_SEDE_ALLORA = messaggi.SEDE_ADESSO.replace(
    "CAST(:ora AS timestamptz)", "GREATEST(CAST(:ora AS timestamptz), n.published_at)"
)
_APRIBILE = text(
    "SELECT n.published_at FROM announcement n JOIN operator o ON o.tenant_id = n.tenant_id AND o.id = :op "
    f"WHERE n.tenant_id = :t AND n.id = :i AND n.site_id = {_SEDE_ALLORA} "
    f"AND {messaggi.LEGGE.format(f"'{CH_LEGGI}'").replace(':s', 'n.site_id')}"
)
_APRI = text(
    "INSERT INTO announcement_view AS v (tenant_id, announcement_id, account_id, first_opened_at, received_at) "
    "VALUES (:t, :i, :a, :aperto, :ora) ON CONFLICT (tenant_id, announcement_id, account_id) DO UPDATE "
    "SET first_opened_at = EXCLUDED.first_opened_at, received_at = EXCLUDED.received_at WHERE EXCLUDED.first_opened_at < v.first_opened_at"
)


def _voce(r: Any) -> AnnVoce:
    return AnnVoce(
        id=r[0], version=r[1], title=r[2], body=r[3], author_name=r[4], published_at=r[5], expires_at=r[6], archived_at=r[7],
        expired=r[7] is not None and r[8], opened_count=r[9], not_opened_count=r[10], attachments=file_comunicazioni.leggi(r[11], False),
    )  # fmt: skip


def _mio(r: Any) -> dict[str, Any]:
    return {
        "id": r[0], "title": r[1], "preview": r[2], "author_name": r[3], "published_at": r[4], "expires_at": r[5], "archived_at": r[6],
        "opened_at": r[7], "attachments": file_comunicazioni.leggi(r[9], False),
    }  # fmt: skip


class ServizioAnnunci:
    def __init__(self, servizio: visite.ServizioVisite) -> None:
        self.visite = servizio
        self.registro, self.orologio = servizio.registro, servizio.orologio

    # --- hub -------------------------------------------------------------------------------------------------------

    @staticmethod
    def _ammesso(attore: identita.Attore, s: uuid.UUID, *chiavi: str) -> None:
        for chiave in chiavi:
            if not permessi.consentito(attore, chiave, s):
                raise account.NonConsentito("permesso_negato", None, {s}, chiave)

    def _valori(self, attore: identita.Attore, s: uuid.UUID, ora: datetime) -> dict[str, Any]:
        return {
            "t": attore.tenant_id, "a": attore.account_id, "s": s, "ora": ora, "conti": permessi.consentito(attore, CH_APERTURE, s),
        }  # fmt: skip

    async def _traccia(
        self, conn: AsyncConnection, attore: identita.Attore, azione: str, i: uuid.UUID, s: uuid.UUID
    ) -> None:
        traccia = account.evento_audit(
            attore, azione, "consentito", i, [s], oggetto=CH_PUBBLICA, tipo=TIPO
        )  # fmt: skip
        if traccia is not None:
            await self.registro.registra(traccia, conn)

    async def elenco(self, sede: sedi.SedeAttiva, stato: Stato, prima: uuid.UUID | None) -> AnnElenco:
        async with self.visite.scrittura(sede.sessione, A_ELENCO, TIPO) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await sedi.verifica_in(conn, sede, ora)
            self._ammesso(attore, s, CH_LEGGI)
            valori = {**self._valori(attore, s, ora), "prima": prima, "lim": PAGINA + 1}
            righe = (await conn.execute(_ELENCO[stato], valori)).all()
        altri = stato == "archiviati" and len(righe) > PAGINA
        return AnnElenco(
            items=[_voce(r) for r in (righe[:PAGINA] if altri else righe)],
            has_more=altri,
            can_publish=permessi.consentito(attore, CH_PUBBLICA, s),
            can_see_views=valori["conti"],
            can_attach=permessi.consentito(attore, file_comunicazioni.CH_ALLEGATI, s),
            as_of=ora,
        )

    async def pubblica(self, sede: sedi.SedeAttiva, dati: AnnPubblica, verifica: Verifica) -> AnnVoce:
        async with self.visite.scrittura(sede.sessione, A_PUBBLICA, TIPO) as conn:
            s = sede.site_id
            attore = await verifica(conn)
            self._ammesso(attore, s, CH_LEGGI, CH_PUBBLICA)
            # prima l'autore, poi la sede, sempre in quest'ordine: l'id di un invio e unico per autore anche fra due sedi
            for chi in (attore.account_id, s):
                await conn.execute(_FILA, {"chiave": f"annunci:{attore.tenant_id}:{chi}"})
            ora = self.orologio()
            valori = {**self._valori(attore, s, ora), "cid": dati.client_announcement_id}
            z = ZoneInfo(str((await conn.execute(_FUSO, valori)).scalar_one()))
            scade = None
            if dati.last_day is not None:
                if dati.last_day > ora.astimezone(z).date() + timedelta(days=GIORNI_MASSIMI):
                    raise account.RichiestaNonValida(M_GIORNO, None, {s}, CH_PUBBLICA, "last_day")
                g = dati.last_day + timedelta(days=1)
                scade = datetime(g.year, g.month, g.day, tzinfo=z).astimezone(UTC)
            gia = (await conn.execute(_PER_CLIENTE, valori)).one_or_none()
            if gia is not None:
                if tuple(gia)[1:] != (s, dati.title, dati.body, scade, dati.attachments):
                    raise messaggi.MessaggioDuplicato(messaggi.M_DUPLICATO, None, {s}, CH_PUBBLICA)
                i = gia[0]
            else:
                if scade is not None and scade <= ora:  # un giorno gia finito
                    raise account.RichiestaNonValida(M_GIORNO, None, {s}, CH_PUBBLICA, "last_day")
                if (await conn.execute(_ATTIVI, valori)).scalar_one() >= ATTIVI_MASSIMI:
                    raise TroppiAnnunci(M_TROPPI, None, {s}, CH_PUBBLICA)
                file = await file_comunicazioni.risolvi(conn, attore, s, dati.attachments)
                i = uuid.uuid4()
                creato = {
                    **valori, "i": i, "titolo": dati.title, "testo": dati.body, "scade": scade, "allegati": len(file),
                }  # fmt: skip
                await account.esegui_protetto(conn, _CREA, creato, i)
                await file_comunicazioni.collega(conn, attore.tenant_id, "announcement_id", i, file)
                await self._traccia(conn, attore, A_PUBBLICA, i, s)
            return _voce((await conn.execute(_UNO, {**valori, "i": i})).one())

    async def archivia(
        self, sede: sedi.SedeAttiva, annuncio: uuid.UUID, dati: AnnArchivia, verifica: Verifica
    ) -> AnnVoce:
        async with self.visite.scrittura(sede.sessione, A_ARCHIVIA, TIPO) as conn:
            s = sede.site_id
            attore = await verifica(conn)
            self._ammesso(attore, s, CH_LEGGI, CH_PUBBLICA)
            valori = {**self._valori(attore, s, self.orologio()), "i": annuncio}
            r = (await conn.execute(_BLOCCA, valori)).one_or_none()
            if r is None:
                raise account.NonTrovato(M_ANNUNCIO, None, {s}, CH_PUBBLICA)
            # la versione cambia solo archiviando: una diversa da quella di adesso vuol dire la stessa cosa
            if r[1] is not None or r[0] != dati.observed_version:
                raise AnnuncioArchiviato(M_ARCHIVIATO, annuncio, {s}, CH_PUBBLICA)
            await account.esegui_protetto(conn, _ARCHIVIA, valori, annuncio)
            await self._traccia(conn, attore, A_ARCHIVIA, annuncio, s)
            return _voce((await conn.execute(_UNO, valori)).one())

    async def aperture(self, sede: sedi.SedeAttiva, annuncio: uuid.UUID) -> AnnAperture:
        async with self.visite.scrittura(sede.sessione, A_APERTURE, TIPO) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await sedi.verifica_in(conn, sede, ora)
            self._ammesso(attore, s, CH_LEGGI, CH_APERTURE)
            valori = {**self._valori(attore, s, ora), "i": annuncio}
            r = (await conn.execute(_UNO, valori)).one_or_none()
            if r is None:
                raise account.NonTrovato(M_ANNUNCIO, None, {s}, CH_APERTURE)
            righe = (await conn.execute(_APERTURE, valori)).all()
        return AnnAperture(
            announcement_id=annuncio,
            opened_count=len(righe),
            not_opened_count=r[10],
            items=[AnnApertura(operator_name=x[0], first_opened_at=x[1], received_at=x[2]) for x in righe],
            as_of=ora,
        )

    # --- app -------------------------------------------------------------------------------------------------------

    async def _io(self, conn: AsyncConnection, sessione: Sessione, ora: datetime) -> dict[str, Any] | None:
        """L'operatore e la sede di adesso; None: nessun operatore collegato."""
        attore, op = await self.visite.operatore_m(conn, sessione, CH_LEGGI)
        ammesse = sorted(permessi.sedi_abilitate(attore, CH_LEGGI), key=str)
        if not ammesse:
            raise account.NonConsentito("permesso_negato", None, attore.site_ids, CH_LEGGI)
        if op is None:
            return None
        # un operatore collegato lavora in una sede sola per volta
        s = ammesse[0]
        puo_file = permessi.consentito(attore, file_comunicazioni.CH_ALLEGATI, s)
        return {"t": attore.tenant_id, "a": attore.account_id, "op": op, "s": s, "ora": ora, "file": puo_file}

    async def miei(self, sessione: Sessione, stato: Stato, prima: uuid.UUID | None) -> AnnMiei:
        async with self.visite.scrittura(sessione, A_MIEI, TIPO) as conn:
            ora = self.orologio()
            valori = await self._io(conn, sessione, ora)
            if valori is None:
                return AnnMiei(
                    site=None, items=[], has_more=False, unread_count=0, can_attach=False, as_of=ora
                )
            nome, fuso = (await conn.execute(messaggi.SEDE, valori)).one()
            righe = (await conn.execute(_MIEI[stato], {**valori, "prima": prima, "lim": PAGINA + 1})).all()
            nuovi = (await conn.execute(_DA_APRIRE, valori)).scalar_one()
        altri = stato == "archiviati" and len(righe) > PAGINA
        return AnnMiei(
            site=messaggi.MesCanale(site_id=valori["s"], site_name=nome, timezone=fuso),
            items=[AnnMio(**_mio(r)) for r in (righe[:PAGINA] if altri else righe)],
            has_more=altri,
            unread_count=nuovi,
            can_attach=valori["file"],
            as_of=ora,
        )

    async def mio(self, sessione: Sessione, annuncio: uuid.UUID) -> AnnMioTesto:
        """Il testo intero. Leggerlo cosi non lo segna come aperto: il telefono lo tiene pronto per quando manca la rete."""
        async with self.visite.scrittura(sessione, A_LEGGI, TIPO) as conn:
            valori = await self._io(conn, sessione, self.orologio())
            r = None
            if valori is not None:
                r = (await conn.execute(_UNO_MIO, {**valori, "i": annuncio})).one_or_none()
            if r is None:
                raise account.NonTrovato(M_ANNUNCIO, None, None, CH_LEGGI)
            return AnnMioTesto(**_mio(r), body=r[8])

    async def aperto(self, sessione: Sessione, annuncio: uuid.UUID, dati: AnnAperto) -> None:
        async with self.visite.scrittura(sessione, A_APERTO, TIPO) as conn:
            ora = self.orologio()
            attore, op = await self.visite.operatore_m(conn, sessione, CH_LEGGI)
            if (
                op is not None and not attore.site_ids
            ):  # la sede principale non e piu fra le sue: non legge, quindi non apre
                raise account.NonConsentito("permesso_negato", None, None, CH_LEGGI)
            quando = min(dati.opened_at.astimezone(UTC), ora)
            valori = {"t": attore.tenant_id, "a": attore.account_id, "op": op, "i": annuncio}
            pubblicato = (await conn.execute(_APRIBILE, {**valori, "ora": quando})).scalar_one_or_none()
            if pubblicato is None:
                raise account.NonTrovato(M_ANNUNCIO, None, None, CH_LEGGI)
            # l'orologio stimato puo essere indietro di poco: non si apre prima della pubblicazione
            await conn.execute(_APRI, {**valori, "aperto": max(quando, pubblicato), "ora": ora})
