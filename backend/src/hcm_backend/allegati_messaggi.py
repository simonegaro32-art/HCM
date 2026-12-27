"""Caricare e aprire i file di messaggi e annunci (W-CHT-003, W-CHT-010; REQ-CHT-003, CA-CHT-003-01, SV-21; PER-051; DEC-181…184; DoR M09 §7).

- Si carica prima di inviare: il file va in quarantena, si pulisce dai dati nascosti (`formati_file.py`), passa l'antivirus e solo
  allora si puo mandare. Antivirus fermo: resta `in_verifica` e non si manda. Un file infetto non si apre mai.
- `client_file_id` lo sceglie chi carica: ripetere l'invio non crea un secondo file.
- Si apre solo passando di qui, e il permesso si ricontrolla ogni volta: chi non puo leggere il messaggio o l'annuncio che lo contiene
  riceve 404. Nessun indirizzo che funzioni da solo.
- Un file caricato e mai mandato si cancella dopo un giorno. Uno mandato resta, come il suo messaggio.
- Nome e contenuto non vanno mai in audit, log, eventi o indirizzi.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import hashlib
import uuid
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Any, Literal, NamedTuple
from urllib.parse import quote, unquote

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection
from starlette.concurrency import run_in_threadpool

from hcm_backend import (
    account,
    annunci,
    contesto,
    file_comunicazioni,
    formati_file,
    identita,
    messaggi,
    osservabilita,
    permessi,
    sedi,
    visite,
)
from hcm_backend import allegati as archivio
from hcm_backend.realtime import Sessione

A_CARICA = "messaggi.file_caricato"
A_CONTROLLA = "messaggi.file_controllato"
A_APRI = "messaggi.file_aperto"
CH = file_comunicazioni.CH_ALLEGATI
M_FILE = "file_non_disponibile"
M_TROPPI = "troppi_file_in_attesa"
NOME_CODIFICATO_MASSIMO = 2000
# VALORI PROVVISORI
IN_ATTESA_MASSIMI = 20  # caricati e non ancora mandati, per persona
VITA_NON_MANDATO = timedelta(hours=24)
PULIZIA = 20  # per volta

Stato = Literal["pronto", "in_verifica", "rifiutato"]
_STATI: dict[str, Stato] = {"pulito": "pronto", "in_quarantena": "in_verifica", "infetto": "rifiutato"}
Verifica = Callable[[AsyncConnection], Awaitable[identita.Attore]]


class TroppiFile(account.ConflittoRisorsa):
    voce = (M_TROPPI, "Ci sono troppi file caricati e non ancora inviati")


class ArchivioNonRaggiungibile(account.ErroreAccount):
    """Il file non si puo conservare o leggere adesso: si riprova."""

    status = 503


class FilCaricato(BaseModel):
    """`pronto`: si puo mandare. `in_verifica`: il controllo non e finito, si chiede di nuovo. `rifiutato`: non ha passato il
    controllo antivirus, non si manda e non si apre."""

    client_file_id: uuid.UUID
    state: Stato
    name: str
    media_type: str
    size_bytes: int


class Contenuto(NamedTuple):
    nome: str
    tipo: str
    dati: bytes

    def intestazioni(self) -> dict[str, str]:
        return {
            "Content-Disposition": f"attachment; filename*=UTF-8''{quote(self.nome, safe='')}",
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "default-src 'none'; sandbox",
            "Cross-Origin-Resource-Policy": "same-origin",
        }


class Preparato(NamedTuple):
    """Il file ripulito, oppure il codice del rifiuto."""

    nome: str
    tipo: str
    dati: bytes
    rifiuto: str | None


def prepara(nome_codificato: str, tipo: str, dati: bytes | None) -> Preparato:
    """`nome_codificato`: UTF-8 con `%XX`, com'e nell'intestazione. `dati` None: oltre il limite. Lavoro di CPU: in un thread."""
    try:
        if len(nome_codificato) > NOME_CODIFICATO_MASSIMO:
            raise formati_file.FileNonValido(formati_file.E_NOME)
        try:
            grezzo = unquote(nome_codificato, errors="strict")
        except UnicodeDecodeError:
            raise formati_file.FileNonValido(formati_file.E_NOME) from None
        nome = formati_file.nome_pulito(grezzo, tipo)
        if dati is None:
            raise formati_file.FileNonValido(formati_file.E_GRANDE)
        return Preparato(nome, tipo, formati_file.prepara(tipo, dati), None)
    except formati_file.FileNonValido as exc:
        return Preparato("", "", b"", exc.codice)


_MIO = (
    "SELECT f.id, c.stato, f.original_name, f.media_type, f.size_bytes, c.sha256, f.site_id FROM communication_file f "
    "JOIN tec_allegato c ON c.tenant_id = f.tenant_id AND c.id = f.id "
    "WHERE f.tenant_id = :t AND f.author_account_id = :a AND f.client_file_id = :cid"
)
_PER_CLIENTE = text(_MIO)
_MAI_MANDATO = "NOT EXISTS (SELECT 1 FROM communication_attachment k WHERE k.tenant_id = f.tenant_id AND k.file_id = f.id)"
_IN_ATTESA = text(
    f"SELECT count(*) FROM communication_file f WHERE f.tenant_id = :t AND f.author_account_id = :a AND {_MAI_MANDATO}"
)
_CONTENUTO = text(
    "INSERT INTO tec_allegato (id, tenant_id, tipo_mime, dimensione, sha256) VALUES (:i, :t, :tipo, :byte, :sha)"
)
_CREA = text(
    "INSERT INTO communication_file (id, tenant_id, site_id, author_account_id, client_file_id, original_name, media_type, size_bytes, "
    "created_at) VALUES (:i, :t, :s, :a, :cid, :nome, :tipo, :byte, :ora)"
)
# chi puo leggere il messaggio o l'annuncio che lo contiene; `:io_*` sono quelli dell'operatore
_APRIBILE = (
    "SELECT f.original_name, f.media_type, c.sha256 FROM communication_attachment k "
    "JOIN communication_file f ON f.tenant_id = k.tenant_id AND f.id = k.file_id "
    "JOIN tec_allegato c ON c.tenant_id = f.tenant_id AND c.id = f.id AND c.stato = 'pulito' "
    "WHERE k.tenant_id = :t AND k.file_id = :i AND ("
    "EXISTS (SELECT 1 FROM announcement n WHERE :annunci AND n.tenant_id = k.tenant_id AND n.id = k.announcement_id AND n.site_id = :s) "
    "OR EXISTS (SELECT 1 FROM chat_message m JOIN conversation c ON c.tenant_id = m.tenant_id AND c.id = m.conversation_id "
    "WHERE m.tenant_id = k.tenant_id AND m.id = k.message_id AND c.site_id = :s AND {}))"
)
_APRE_UFFICIO = text(_APRIBILE.format(messaggi.AMMESSA))
_APRE_OPERATORE = text(_APRIBILE.format(messaggi.AMMESSA_OPERATORE))
_VECCHI = text(
    f"SELECT DISTINCT q.author_account_id FROM (SELECT f.author_account_id FROM communication_file f WHERE f.tenant_id = :t "
    f"AND f.created_at < :prima AND {_MAI_MANDATO} ORDER BY f.created_at LIMIT :lim) q ORDER BY 1"
)
_PROVA_FILA = text("SELECT pg_try_advisory_xact_lock(hashtextextended(:chiave, 0))")
_TOGLI = text(
    f"DELETE FROM communication_file f WHERE f.tenant_id = :t AND f.author_account_id = :a AND f.created_at < :prima AND {_MAI_MANDATO} "
    "RETURNING f.id"
)
_RIMOSSI = text(
    "UPDATE tec_allegato SET stato = 'rimosso', aggiornato_il = now() WHERE tenant_id = :t AND id = ANY(:quali)"
)


def _caricato(cliente: uuid.UUID, stato: str, r: Any) -> FilCaricato:
    if stato not in _STATI:  # tolto dalla pulizia mentre lo si controllava: va mandato di nuovo
        raise account.NonTrovato()
    return FilCaricato(
        client_file_id=cliente,
        state=_STATI[stato],
        name=r[2],
        media_type=r[3],
        size_bytes=r[4],
    )


class ServizioFile:
    def __init__(self, servizio: visite.ServizioVisite, contenuti: archivio.Allegati | None) -> None:
        self.visite, self.orologio = servizio, servizio.orologio
        self._contenuti = contenuti

    @property
    def contenuti(self) -> archivio.Allegati:
        if self._contenuti is None:
            raise ArchivioNonRaggiungibile()
        return self._contenuti

    # --- caricare --------------------------------------------------------------------------------------------------

    async def _carica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        s: uuid.UUID,
        cliente: uuid.UUID,
        file: Preparato,
    ) -> Any:
        """Registra il file e restituisce la sua riga; se c'era gia, quella."""
        if not permessi.consentito(attore, CH, s):
            raise account.NonConsentito("permesso_negato", None, {s}, CH)
        if file.rifiuto is not None:
            raise account.RichiestaNonValida(file.rifiuto, None, {s}, CH, "file")
        t, a = attore.tenant_id, attore.account_id
        await file_comunicazioni.in_fila(conn, t, a)
        chi = {"t": t, "a": a, "cid": cliente}
        sha = hashlib.sha256(file.dati).hexdigest()
        r = (await conn.execute(_PER_CLIENTE, chi)).one_or_none()
        if r is not None:
            if tuple(r)[2:] != (file.nome, file.tipo, len(file.dati), sha, s):
                raise messaggi.MessaggioDuplicato(messaggi.M_DUPLICATO, None, {s}, CH)
            return r
        if (await conn.execute(_IN_ATTESA, chi)).scalar_one() >= IN_ATTESA_MASSIMI:
            # i suoi scaduti non contano: la pulizia in sottofondo parte solo dopo un caricamento riuscito
            await self._togli_scaduti(conn, t, a)
        if (await conn.execute(_IN_ATTESA, chi)).scalar_one() >= IN_ATTESA_MASSIMI:
            raise TroppiFile(M_TROPPI, None, {s}, CH)
        valori = {
            **chi, "i": uuid.uuid4(), "s": s, "nome": file.nome, "tipo": file.tipo, "byte": len(file.dati), "sha": sha, "ora": self.orologio(),
        }  # fmt: skip
        await conn.execute(_CONTENUTO, valori)
        await conn.execute(_CREA, valori)
        return (await conn.execute(_PER_CLIENTE, chi)).one()

    async def _conserva(
        self, tenant: uuid.UUID, cliente: uuid.UUID, r: Any, dati: bytes | None
    ) -> FilCaricato:
        """Contenuto in quarantena e controllo antivirus, fuori dalla transazione. `dati` None: c'e gia, si controlla soltanto."""
        stato = r[1]
        if stato == "in_quarantena":

            def lavora() -> str:
                chiave = f"{tenant}/{r[0]}"
                if dati is not None:
                    self.contenuti.archivio.metti(archivio.QUARANTENA, chiave, dati)
                dopo = self.contenuti.scansiona(tenant, r[0])
                if dati is not None and dopo == "pulito":
                    # un altro invio dello stesso file puo averlo gia controllato: la copia appena messa non serve a nessuno
                    self.contenuti.archivio.elimina(archivio.QUARANTENA, chiave)
                return dopo

            try:
                stato = await run_in_threadpool(lavora)
            except account.ErroreAccount:
                raise
            except Exception as exc:  # qualunque guasto dell'archivio: nulla e mandabile, si riprova
                osservabilita.log().error(
                    "file.non_conservato", allegato_id=str(r[0]), errore=type(exc).__name__
                )
                # un altro invio dello stesso file puo aver finito nel frattempo
                stato = await run_in_threadpool(self.contenuti.stato, tenant, r[0])
                if stato == "in_quarantena":
                    # registrato ma mai arrivato: come se non ci fosse, va mandato di nuovo
                    if dati is None and isinstance(exc, archivio.OggettoMancante):
                        raise account.NonTrovato() from exc
                    raise ArchivioNonRaggiungibile() from exc
        return _caricato(cliente, stato, r)

    async def carica(
        self, sede: sedi.SedeAttiva, cliente: uuid.UUID, file: Preparato, verifica: Verifica
    ) -> FilCaricato:
        _ = self.contenuti  # senza archivio non si registra nulla
        async with self.visite.scrittura(sede.sessione, A_CARICA) as conn:
            attore = await verifica(conn)
            r = await self._carica(conn, attore, sede.site_id, cliente, file)
        return await self._conserva(attore.tenant_id, cliente, r, file.dati)

    async def carica_mio(self, sessione: Sessione, cliente: uuid.UUID, file: Preparato) -> FilCaricato:
        _ = self.contenuti
        async with self.visite.scrittura(sessione, A_CARICA) as conn:
            attore, s = await self._io(conn, sessione)
            r = await self._carica(conn, attore, s, cliente, file)
        return await self._conserva(attore.tenant_id, cliente, r, file.dati)

    async def _controlla(self, conn: AsyncConnection, attore: identita.Attore, cliente: uuid.UUID) -> Any:
        valori = {"t": attore.tenant_id, "a": attore.account_id, "cid": cliente}
        r = (await conn.execute(_PER_CLIENTE, valori)).one_or_none()
        if r is None:
            # senza motivo: il telefono chiede cosi se deve ancora mandarlo, non e una negazione
            raise account.NonTrovato()
        return r

    async def controlla(self, sede: sedi.SedeAttiva, cliente: uuid.UUID, verifica: Verifica) -> FilCaricato:
        async with self.visite.scrittura(sede.sessione, A_CONTROLLA) as conn:
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH, sede.site_id):
                raise account.NonConsentito("permesso_negato", None, {sede.site_id}, CH)
            r = await self._controlla(conn, attore, cliente)
        return await self._conserva(attore.tenant_id, cliente, r, None)

    async def controlla_mio(self, sessione: Sessione, cliente: uuid.UUID) -> FilCaricato:
        async with self.visite.scrittura(sessione, A_CONTROLLA) as conn:
            attore, _s = await self._io(conn, sessione)
            r = await self._controlla(conn, attore, cliente)
        return await self._conserva(attore.tenant_id, cliente, r, None)

    # --- aprire ----------------------------------------------------------------------------------------------------

    async def _io(self, conn: AsyncConnection, sessione: Sessione) -> tuple[identita.Attore, uuid.UUID]:
        """L'operatore e la sede in cui lavora adesso."""
        attore, op = await self.visite.operatore_m(conn, sessione, CH)
        ammesse = sorted(permessi.sedi_abilitate(attore, CH), key=str)
        if not ammesse or op is None:
            raise account.NonConsentito("permesso_negato", None, attore.site_ids, CH)
        return attore, ammesse[0]

    @staticmethod
    def _vede(attore: identita.Attore, s: uuid.UUID, i: uuid.UUID) -> dict[str, Any]:
        def puo(chiave: str) -> bool:
            return permessi.consentito(attore, chiave, s)

        return {
            "t": attore.tenant_id, "a": attore.account_id, "s": s, "i": i, "annunci": puo(annunci.CH_LEGGI),
            "canale": puo(messaggi.CH_CANALE), "individuale": puo(messaggi.CH_INDIVIDUALE),
        }  # fmt: skip

    async def _contenuto(self, tenant: uuid.UUID, i: uuid.UUID, r: Any) -> Contenuto:
        try:
            dati = await run_in_threadpool(self.contenuti.archivio.leggi, archivio.ALLEGATI, f"{tenant}/{i}")
        except account.ErroreAccount:
            raise
        except Exception as exc:
            osservabilita.log().error("file.non_leggibile", allegato_id=str(i), errore=type(exc).__name__)
            raise ArchivioNonRaggiungibile() from exc
        if hashlib.sha256(dati).hexdigest() != r[2]:
            osservabilita.log().error("file.contenuto_alterato", allegato_id=str(i))
            raise ArchivioNonRaggiungibile()
        return Contenuto(r[0], r[1], dati)

    async def apri(self, sede: sedi.SedeAttiva, i: uuid.UUID) -> Contenuto:
        async with self.visite.scrittura(sede.sessione, A_APRI) as conn:
            s = sede.site_id
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            if not permessi.consentito(attore, CH, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH)
            r = (await conn.execute(_APRE_UFFICIO, self._vede(attore, s, i))).one_or_none()
            if r is None:
                raise account.NonTrovato(M_FILE, None, {s}, CH)
        return await self._contenuto(attore.tenant_id, i, r)

    async def apri_mio(self, sessione: Sessione, i: uuid.UUID) -> Contenuto:
        async with self.visite.scrittura(sessione, A_APRI) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione, CH)
            _, s = await self._io(conn, sessione)
            r = (await conn.execute(_APRE_OPERATORE, {**self._vede(attore, s, i), "op": op})).one_or_none()
            if r is None:
                raise account.NonTrovato(M_FILE, None, None, CH)
        return await self._contenuto(attore.tenant_id, i, r)

    # --- pulizia ---------------------------------------------------------------------------------------------------

    async def _togli_scaduti(self, conn: AsyncConnection, t: uuid.UUID, a: uuid.UUID) -> int:
        """Solo con la fila dell'autore gia presa. Il contenuto lo toglie poi `riconcilia_rimozioni`."""
        prima: datetime = self.orologio() - VITA_NON_MANDATO
        quali = (await conn.execute(_TOGLI, {"t": t, "a": a, "prima": prima})).scalars().all()
        await conn.execute(_RIMOSSI, {"t": t, "quali": list(quali)})
        return len(quali)

    async def pulisci(self, sessione: Sessione) -> int:
        """Toglie i file dell'azienda caricati da oltre un giorno e mai mandati. Chi sta inviando non si aspetta: la volta dopo."""
        t, tolti = sessione.tenant_id, 0
        prima: datetime = self.orologio() - VITA_NON_MANDATO
        async with contesto.transazione_async(self.visite.engine, sessione) as conn:
            autori = (await conn.execute(_VECCHI, {"t": t, "prima": prima, "lim": PULIZIA})).scalars().all()
            for a in autori:
                chiave = {"chiave": file_comunicazioni.chiave_fila(t, a)}
                if not (await conn.execute(_PROVA_FILA, chiave)).scalar_one():
                    continue
                tolti += await self._togli_scaduti(conn, t, a)
        if self._contenuti is not None:  # anche quelli rimasti da una volta in cui l'archivio non rispondeva
            await run_in_threadpool(self._contenuti.riconcilia_rimozioni, t)
        return tolti

    async def pulisci_in_sottofondo(self, sessione: Sessione) -> None:
        """Dopo un caricamento o un'apertura, a risposta gia data: un guasto si vede nel log e si riprova al prossimo."""
        try:
            await self.pulisci(sessione)
        except Exception as exc:
            osservabilita.log().error("file.pulizia_non_riuscita", errore=type(exc).__name__)
