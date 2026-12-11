"""Marchio dell'azienda: nome mostrato e logo PNG (W-CFG-005; REQ-CFG-005, CA-CFG-005-01, TV-CFG-005).

HCM-03 BR-CFG-005 (nessuna palette per azienda, nessun dominio, nessun white label), HCM-08 `GET/PATCH
T/branding`, HCM-07 DAT-007; DEC-67 (logo SOLO PNG, nome mostrato modificabile); PER-056
`configurazione.identita_azienda` (D `S`, A `Dg`, O `-`). Tabelle e privilegi: migrazione 0029.

- LETTURA (nome, logo): ogni account attivo dell'azienda con ambito su almeno una sede (Direzione,
  Amministrativo, Operatore): servono all'intestazione dell'hub e dell'app.
- SCRITTURA (nome, carica, togli): Direzione, o Amministrativo con la delega di configurazione, con la chiave
  consentita su TUTTE le sedi (`cataloghi.scrittura_azienda_consentita`, come i cataloghi). Confermata dal
  titolare il 2026-12-11 (scheda «Chi puo cambiare logo e nome dell'azienda?», scelta «Come i cataloghi»,
  DEC-67 punto 3).

Nome mostrato: stessa normalizzazione delle etichette dei cataloghi (NFKC, niente caratteri di controllo,
1-120 caratteri CONTROLLATI DOPO la normalizzazione); `null` torna al nome di registro dell'azienda.

Logo: SOLO PNG (TBD-23, valori provvisori: al massimo 256 KB in ingresso, 1024x1024 px). Il file e un dato
non fidato: `pulisci_png` lo valida in Python puro (firma, blocchi con lunghezza e CRC, IHDR primo e coerente,
IEND ultimo senza dati dopo, flusso zlib degli IDAT con la dimensione attesa dai dati dell'IHDR) e lo
RICOSTRUISCE con i soli blocchi IHDR, PLTE, tRNS, IDAT e IEND: testo, metadati, profili e ogni altro blocco
accessorio si perdono. Rifiuto: 422 con codice fisso (`logo_non_png`, `logo_danneggiato`,
`logo_troppo_grande`, `logo_dimensioni`), nessuna scrittura, mai il contenuto nella risposta o nell'audit.

Scritture: transazione unica con lock consultivo per azienda PRIMA di rileggere l'attore e lo stato.
`If-Match` = `version` del marchio (0 finche non esiste la riga, creata alla prima scrittura): diversa = 412,
assente = 428. Nessuna modifica effettiva = nessuna scrittura, nessun evento, nessun incremento. Eventi di
sola aggiunta (`tenant_branding_event`) e audit con codici fissi (`marchio.*`) nella stessa transazione.
"""

from __future__ import annotations

import hashlib
import struct
import uuid
import zlib
from collections.abc import Callable
from typing import NoReturn

from fastapi import Request
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine
from starlette.requests import ClientDisconnect

from hcm_backend import account, audit, cataloghi, contesto, identita
from hcm_backend.realtime import Sessione

CH_MARCHIO = "configurazione.identita_azienda"  # PER-056 (D `S`, A `Dg`, O `-`)
MAX_LOGO_BYTE = 256 * 1024  # TBD-23, provvisorio
MAX_LATO_PX = 1024  # TBD-23, provvisorio
FIRMA_PNG = b"\x89PNG\r\n\x1a\n"
TIPO_PNG = "image/png"

# Codici fissi dei rifiuti del logo (422) e dei motivi di audit.
E_NON_PNG = "logo_non_png"
E_DANNEGGIATO = "logo_danneggiato"
E_TROPPO_GRANDE = "logo_troppo_grande"
E_DIMENSIONI = "logo_dimensioni"

# Codici di audit fissi (mai input).
A_LEGGI = "marchio.lettura"
A_LOGO_LEGGI = "marchio.logo_lettura"
A_NOME_MODIFICA = "marchio.nome_modifica"
A_LOGO_CARICA = "marchio.logo_carica"
A_LOGO_TOGLI = "marchio.logo_togli"
TIPO_AUDIT = "tenant_branding"

# --- Validazione e pulizia del PNG ----------------------------------------------------------------------

# tipo di colore -> (canali, profondita ammesse) (PNG 1.2, tabella 11.1)
_TIPI_COLORE: dict[int, tuple[int, frozenset[int]]] = {
    0: (1, frozenset({1, 2, 4, 8, 16})),
    2: (3, frozenset({8, 16})),
    3: (1, frozenset({1, 2, 4, 8})),
    4: (2, frozenset({8, 16})),
    6: (4, frozenset({8, 16})),
}
_ADAM7 = ((0, 0, 8, 8), (4, 0, 8, 8), (0, 4, 4, 8), (2, 0, 4, 4), (0, 2, 2, 4), (1, 0, 2, 2), (0, 1, 1, 2))


class RichiestaInterrotta(Exception):
    """Il client ha chiuso la connessione prima della fine del corpo: la rotta risponde 400
    `richiesta_interrotta` (codice fisso, nessun audit, nessuna scrittura: file mai validato)."""


class LogoNonValido(Exception):
    """Il file non e un PNG ammesso. `codice` e fisso: mai il contenuto del file."""

    def __init__(self, codice: str) -> None:
        super().__init__(codice)
        self.codice = codice


def _lunghezze_righe(
    larghezza: int, altezza: int, canali: int, profondita: int, intrecciato: int
) -> list[int]:
    """Byte di ogni riga dei dati decompressi (compreso il byte del filtro), nell'ordine del flusso."""
    bit_pixel = canali * profondita
    righe: list[int] = []
    passate = _ADAM7 if intrecciato else ((0, 0, 1, 1),)
    for x0, y0, dx, dy in passate:
        pw = (larghezza - x0 + dx - 1) // dx
        ph = (altezza - y0 + dy - 1) // dy
        if pw > 0 and ph > 0:
            righe.extend([1 + (pw * bit_pixel + 7) // 8] * ph)
    return righe


def _verifica_flusso(idat: bytes, righe: list[int]) -> None:
    """Il flusso zlib degli IDAT si decomprime (con tetto) alla dimensione attesa, senza dati in piu."""
    attesa = sum(righe)
    d = zlib.decompressobj()
    try:
        dati = d.decompress(idat, attesa + 1)
        if len(dati) > attesa or d.unconsumed_tail:
            raise LogoNonValido(E_DANNEGGIATO)
        dati += d.flush()
    except zlib.error as exc:
        raise LogoNonValido(E_DANNEGGIATO) from exc
    if len(dati) != attesa or not d.eof or d.unused_data:
        raise LogoNonValido(E_DANNEGGIATO)
    posizione = 0
    for n in righe:  # il byte del filtro di ogni riga e 0..4
        if dati[posizione] > 4:
            raise LogoNonValido(E_DANNEGGIATO)
        posizione += n


def pulisci_png(dati: bytes) -> bytes:
    """Valida un PNG e lo ricostruisce con i soli blocchi IHDR, PLTE, tRNS, IDAT e IEND.

    Solleva `LogoNonValido` con un codice fisso. Nessuna libreria: struttura dei blocchi (lunghezza, tipo,
    dati, CRC), ordine dei blocchi, coerenza con l'IHDR, flusso zlib. I blocchi accessori noti o ignoti
    (testo, metadati, profili, miniature) sono tolti; un blocco critico sconosciuto e un rifiuto.
    """
    if len(dati) > MAX_LOGO_BYTE:
        raise LogoNonValido(E_TROPPO_GRANDE)
    if not dati.startswith(FIRMA_PNG):
        raise LogoNonValido(E_NON_PNG)
    pos, fine = len(FIRMA_PNG), len(dati)
    ihdr: tuple[int, int, int, int, int] | None = None  # larghezza, altezza, profondita, tipo, intreccio
    conservati: list[bytes] = []
    idat: list[bytes] = []
    plte = trns = chiuso = False
    voci_plte = 0
    primo = True
    precedente = b""
    while pos < fine:
        if pos + 12 > fine:
            raise LogoNonValido(E_DANNEGGIATO)
        (lunghezza,) = struct.unpack(">I", dati[pos : pos + 4])
        tipo = dati[pos + 4 : pos + 8]
        if lunghezza > 0x7FFFFFFF or pos + 12 + lunghezza > fine or not tipo.isalpha():
            raise LogoNonValido(E_DANNEGGIATO)
        corpo = dati[pos + 8 : pos + 8 + lunghezza]
        (crc,) = struct.unpack(">I", dati[pos + 8 + lunghezza : pos + 12 + lunghezza])
        if zlib.crc32(tipo + corpo) != crc:
            raise LogoNonValido(E_DANNEGGIATO)
        blocco = dati[pos : pos + 12 + lunghezza]
        pos += 12 + lunghezza
        prec, precedente = precedente, tipo
        if primo:
            if tipo != b"IHDR" or lunghezza != 13:
                raise LogoNonValido(E_DANNEGGIATO)
            larghezza, altezza, profondita, colore, compressione, filtro, intreccio = struct.unpack(
                ">IIBBBBB", corpo
            )
            if not (1 <= larghezza <= MAX_LATO_PX and 1 <= altezza <= MAX_LATO_PX):
                raise LogoNonValido(E_DIMENSIONI)
            if (
                colore not in _TIPI_COLORE
                or profondita not in _TIPI_COLORE[colore][1]
                or compressione != 0
                or filtro != 0
                or intreccio not in (0, 1)
            ):
                raise LogoNonValido(E_DANNEGGIATO)
            ihdr = (larghezza, altezza, profondita, colore, intreccio)
            conservati.append(blocco)
            primo = False
            continue
        if ihdr is None or tipo == b"IHDR" or chiuso:
            raise LogoNonValido(E_DANNEGGIATO)
        colore = ihdr[3]
        if tipo == b"IEND":
            if lunghezza != 0 or pos != fine:  # niente dati dopo IEND
                raise LogoNonValido(E_DANNEGGIATO)
            chiuso = True
        elif tipo == b"IDAT":
            if idat and prec != b"IDAT":  # gli IDAT sono consecutivi
                raise LogoNonValido(E_DANNEGGIATO)
            idat.append(blocco)
            conservati.append(blocco)
        elif tipo == b"PLTE":
            voci = lunghezza // 3
            if (
                plte
                or idat
                or trns
                or colore in (0, 4)
                or lunghezza % 3
                or not 1 <= voci <= 256
                or (colore == 3 and voci > 1 << ihdr[2])
            ):
                raise LogoNonValido(E_DANNEGGIATO)
            plte = True
            voci_plte = voci
            conservati.append(blocco)
        elif tipo == b"tRNS":
            attesa = {0: 2, 2: 6}.get(colore)
            # colore 3: da 1 a tante voci quante la PLTE; colori 4 e 6: il blocco e vietato
            valido = (
                lunghezza == attesa
                if attesa is not None
                else colore == 3 and plte and 1 <= lunghezza <= voci_plte
            )
            if trns or idat or not valido:
                raise LogoNonValido(E_DANNEGGIATO)
            trns = True
            conservati.append(blocco)
        elif tipo[0] & 0x20 == 0:  # blocco critico sconosciuto: un decodificatore deve rifiutare
            raise LogoNonValido(E_DANNEGGIATO)
        # ogni altro blocco accessorio: tolto
    if ihdr is None or not chiuso or not idat or (ihdr[3] == 3 and not plte):
        raise LogoNonValido(E_DANNEGGIATO)
    flusso = b"".join(b[8:-4] for b in idat)
    righe = _lunghezze_righe(ihdr[0], ihdr[1], _TIPI_COLORE[ihdr[3]][0], ihdr[2], ihdr[4])
    _verifica_flusso(flusso, righe)
    iend = struct.pack(">I", 0) + b"IEND" + struct.pack(">I", zlib.crc32(b"IEND"))
    return FIRMA_PNG + b"".join(conservati) + iend


def impronta(png: bytes) -> bytes:
    return hashlib.sha256(png).digest()


def etag_corrisponde(intestazione: str | None, impronta: str) -> bool:
    """`If-None-Match` contiene l'ETag (forte o debole, anche in elenco) o `*`."""
    if not intestazione:
        return False
    candidati = {c.strip().removeprefix("W/").strip('"') for c in intestazione.split(",")}
    return (
        intestazione.strip() == "*"
        or "*" in {c.strip() for c in intestazione.split(",")}
        or impronta in candidati
    )


async def leggi_corpo_limitato(request: Request, massimo: int) -> bytes:
    """Legge il corpo della richiesta a pezzi e smette appena supera `massimo`: il limite vale PRIMA di
    caricare tutto in memoria (anche senza `Content-Length`, o con un valore falso)."""
    dichiarata = request.headers.get("content-length", "")
    if dichiarata.isdigit() and int(dichiarata) > massimo:
        raise LogoNonValido(E_TROPPO_GRANDE)
    pezzi: list[bytes] = []
    totale = 0
    try:
        async for pezzo in request.stream():
            totale += len(pezzo)
            if totale > massimo:
                raise LogoNonValido(E_TROPPO_GRANDE)
            pezzi.append(pezzo)
    except ClientDisconnect as exc:  # il client ha chiuso a meta: nessun file, nessuna scrittura
        raise RichiestaInterrotta from exc
    return b"".join(pezzi)


# --- Modelli ---------------------------------------------------------------------------------------------


class ModificaNome(BaseModel):
    """Corpo di `PATCH T/branding`: il campo e obbligatorio; `null` torna al nome di registro."""

    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(min_length=1, max_length=120)

    @field_validator("display_name")
    @classmethod
    def _nome(cls, v: str | None) -> str | None:
        return None if v is None else cataloghi.testo_pulito(v)


class Marchio(BaseModel):
    """Marchio dell'azienda. `display_name`: nome da mostrare (quello scelto, altrimenti `registry_name`).
    `version`: 0 finche il marchio non e mai stato scritto. `logo_url`: percorso relativo all'origine."""

    display_name: str
    registry_name: str
    name_is_custom: bool
    has_logo: bool
    logo_sha256: str | None
    logo_url: str | None
    version: int


class Logo:
    """Esito della lettura del logo: l'impronta e i byte (None se il client ha gia questa versione)."""

    def __init__(self, sha256: str, png: bytes | None) -> None:
        self.sha256, self.png = sha256, png


# --- Servizio ---------------------------------------------------------------------------------------------

_BLOCCA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_NOME_REGISTRO = text("SELECT name FROM tenant WHERE id = :t")
_STATO = text(
    "SELECT display_name, (logo_sha256 IS NOT NULL), encode(logo_sha256, 'hex'), version "
    "FROM tenant_branding WHERE tenant_id = :t"
)
_STATO_BLOCCO = text(str(_STATO) + " FOR UPDATE")
_CREA = text(
    "INSERT INTO tenant_branding (tenant_id, display_name, logo_png, logo_sha256, updated_by) "
    "VALUES (:t, :nome, :png, :hash, :a)"
)
_AGGIORNA_NOME = text("UPDATE tenant_branding SET display_name = :nome, updated_by = :a WHERE tenant_id = :t")
_AGGIORNA_LOGO = text(
    "UPDATE tenant_branding SET logo_png = :png, logo_sha256 = :hash, updated_by = :a WHERE tenant_id = :t"
)
_LOGO = text(
    "SELECT encode(logo_sha256, 'hex'), logo_png FROM tenant_branding "
    "WHERE tenant_id = :t AND logo_png IS NOT NULL AND logo_sha256 IS NOT NULL"
)
_EVENTO = text(
    "INSERT INTO tenant_branding_event (tenant_id, action, actor_account_id, name_before, name_after, "
    "logo_sha256) VALUES (:t, :azione, :a, :prima, :dopo, :hash)"
)


class ServizioMarchio:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    async def _attore(self, conn: AsyncConnection, sessione: Sessione) -> identita.Attore:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        return attore

    @staticmethod
    def _lettura_consentita(attore: identita.Attore) -> None:
        """Ogni account dell'azienda (D, A, O) con ambito su almeno una sede; senza ambito: 403."""
        if attore.ruolo not in (identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE):
            raise account.NonConsentito("ruolo_non_consentito", None, None, CH_MARCHIO)
        if not attore.site_ids:
            raise account.NonConsentito("permesso_negato", None, None, CH_MARCHIO)

    @staticmethod
    def _scrittura_consentita(attore: identita.Attore) -> None:
        """Chi puo scrivere: Direzione, o Amministrativo con la delega di configurazione, con la chiave su
        TUTTE le sedi, come i cataloghi (DEC-67 punto 3, scelta «Come i cataloghi» del 2026-12-11)."""
        cataloghi.scrittura_azienda_consentita(attore, CH_MARCHIO)

    async def _marchio(self, conn: AsyncConnection, tenant: uuid.UUID, blocco: bool = False) -> Marchio:
        registro = (await conn.execute(_NOME_REGISTRO, {"t": tenant})).scalar_one_or_none()
        if registro is None:  # l'azienda del contesto non e visibile: stesso esito di «non c'e»
            raise account.NonTrovato("marchio_non_disponibile", None, None, CH_MARCHIO)
        riga = (await conn.execute(_STATO_BLOCCO if blocco else _STATO, {"t": tenant})).one_or_none()
        nome, ha_logo, hash_hex, versione = (None, False, None, 0) if riga is None else tuple(riga)
        return Marchio(
            display_name=nome or registro,
            registry_name=registro,
            name_is_custom=nome is not None,
            has_logo=bool(ha_logo),
            logo_sha256=hash_hex,
            logo_url=f"/api/v1/tenants/{tenant}/branding/logo" if ha_logo else None,
            version=int(versione),
        )

    async def _evento(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        azione: str,
        prima: str | None = None,
        dopo: str | None = None,
        sha: bytes | None = None,
    ) -> None:
        await conn.execute(
            _EVENTO,
            {"t": attore.tenant_id, "azione": azione, "a": attore.account_id, "prima": prima, "dopo": dopo,
             "hash": sha},
        )  # fmt: skip

    async def _audit(self, conn: AsyncConnection, attore: identita.Attore, codice: str) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", attore.tenant_id, [], oggetto=CH_MARCHIO, tipo=TIPO_AUDIT
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    async def leggi(self, sessione: Sessione) -> Marchio:
        async with (
            account.registra_negazioni(self.registro, sessione, A_LEGGI, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            self._lettura_consentita(attore)
            return await self._marchio(conn, attore.tenant_id)

    async def logo(self, sessione: Sessione, noto: Callable[[str], bool]) -> Logo | None:
        """Logo dell'azienda del chiamante. `noto(impronta)`: vero se il client ha gia questa versione (i byte
        non si leggono). Senza logo: None (404 senza audit: non e una negazione)."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_LOGO_LEGGI, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            self._lettura_consentita(attore)
            riga = (
                await conn.execute(_LOGO, {"t": attore.tenant_id})
            ).one_or_none()  # hash e byte: una lettura
            if riga is None:
                return None
            hash_hex, png = riga
            return Logo(hash_hex, None if noto(hash_hex) else bytes(png))

    async def modifica_nome(self, sessione: Sessione, dati: ModificaNome, versione: int) -> Marchio:
        async with (
            account.registra_negazioni(self.registro, sessione, A_NOME_MODIFICA, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await conn.execute(_BLOCCA, {"chiave": f"marchio:{sessione.tenant_id}"})
            attore = await self._attore(conn, sessione)
            self._scrittura_consentita(attore)
            attuale = await self._marchio(conn, attore.tenant_id, blocco=True)
            if attuale.version != versione:
                raise account.VersioneDiversa("versione_diversa", None, None, CH_MARCHIO)
            precedente = attuale.display_name if attuale.name_is_custom else None
            if dati.display_name == precedente:
                return attuale  # nessuna modifica effettiva
            if attuale.version == 0:
                await conn.execute(
                    _CREA,
                    {"t": attore.tenant_id, "nome": dati.display_name, "png": None, "hash": None,
                     "a": attore.account_id},
                )  # fmt: skip
            else:
                await conn.execute(
                    _AGGIORNA_NOME,
                    {"t": attore.tenant_id, "nome": dati.display_name, "a": attore.account_id},
                )
            await self._evento(conn, attore, "nome_cambiato", precedente, dati.display_name)
            await self._audit(conn, attore, A_NOME_MODIFICA)
            return await self._marchio(conn, attore.tenant_id)

    async def rifiuta_logo(self, sessione: Sessione, codice: str) -> NoReturn:
        """Rifiuto di un ingresso gia scartato dalla rotta (tipo, dimensione): 403 se chi scrive non puo,
        altrimenti 422 con il codice fisso; in entrambi i casi l'audit della negazione, nessuna scrittura."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_LOGO_CARICA, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            self._scrittura_consentita(attore)
            raise rifiuto(LogoNonValido(codice))

    async def carica_logo(self, sessione: Sessione, grezzo: bytes, versione: int) -> Marchio:
        """`grezzo`: il corpo ricevuto (gia entro il limite). Ordine: permesso (403), validazione e pulizia
        (422), versione (412)."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_LOGO_CARICA, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await conn.execute(_BLOCCA, {"chiave": f"marchio:{sessione.tenant_id}"})
            attore = await self._attore(conn, sessione)
            self._scrittura_consentita(attore)
            try:
                png = pulisci_png(grezzo)
            except LogoNonValido as exc:
                raise rifiuto(exc) from exc
            sha = impronta(png)
            attuale = await self._marchio(conn, attore.tenant_id, blocco=True)
            if attuale.version != versione:
                raise account.VersioneDiversa("versione_diversa", None, None, CH_MARCHIO)
            if attuale.logo_sha256 == sha.hex():
                return attuale  # stesso logo: nessuna scrittura
            if attuale.version == 0:
                await conn.execute(
                    _CREA,
                    {"t": attore.tenant_id, "nome": None, "png": png, "hash": sha, "a": attore.account_id},
                )
            else:
                await conn.execute(
                    _AGGIORNA_LOGO, {"t": attore.tenant_id, "png": png, "hash": sha, "a": attore.account_id}
                )
            await self._evento(conn, attore, "logo_caricato", sha=sha)
            await self._audit(conn, attore, A_LOGO_CARICA)
            return await self._marchio(conn, attore.tenant_id)

    async def togli_logo(self, sessione: Sessione, versione: int) -> Marchio:
        async with (
            account.registra_negazioni(self.registro, sessione, A_LOGO_TOGLI, TIPO_AUDIT),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await conn.execute(_BLOCCA, {"chiave": f"marchio:{sessione.tenant_id}"})
            attore = await self._attore(conn, sessione)
            self._scrittura_consentita(attore)
            attuale = await self._marchio(conn, attore.tenant_id, blocco=True)
            if attuale.version != versione:
                raise account.VersioneDiversa("versione_diversa", None, None, CH_MARCHIO)
            if not attuale.has_logo:
                return attuale  # niente da togliere
            await conn.execute(
                _AGGIORNA_LOGO, {"t": attore.tenant_id, "png": None, "hash": None, "a": attore.account_id}
            )
            await self._evento(conn, attore, "logo_tolto")
            await self._audit(conn, attore, A_LOGO_TOGLI)
            return await self._marchio(conn, attore.tenant_id)


def rifiuto(exc: LogoNonValido) -> account.RichiestaNonValida:
    """422 con codice fisso e campo `logo` (mai il contenuto del file); l'audit della negazione e fatto da
    `registra_negazioni` del chiamante."""
    return account.RichiestaNonValida(exc.codice, None, None, CH_MARCHIO, "logo")
