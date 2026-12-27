"""Messaggi urgenti e presenza dell'ufficio (W-CHT-004…007; CA-CHT-004-01, CA-CHT-005-01, CA-CHT-006-01, CA-CHT-007-01; PER-042, PER-045,
PER-046; HCM-08 §9; DEC-175…177; DoR M09 §5). `urgenze.py` e un'altra cosa: le richieste urgenti di prestazione.

- Un messaggio urgente apre un caso (lo fa il database). Una persona dell'ufficio lo prende in carico, una sola alla volta; lo risolve
  lei, con un esito che legge anche l'operatore. Chiunque possa gestirli lo passa a un collega disponibile, o a se.
- Se chi lo ha in carico non e piu disponibile, il caso passa da solo a un amministrativo disponibile della sede, quello con meno casi;
  se non c'e nessuno torna in attesa e si segnala. Un caso in attesa non si assegna mai da solo, non scade e non si chiude da solo.
- Disponibile: account attivo con quella sede e i permessi, una sessione valida che lavora in quella sede, l'hub aperto da poco, qualche
  attivita di recente, e non ha detto «non disponibile». Nessun turno. Non tocca mai la sessione: chi non e disponibile resta collegato.
- La presenza si vede solo come disponibile o no: mai orari, durate o storia di chi lavora in ufficio. Unica eccezione, la storia di
  un'urgenza: dice quando e perche e passata di mano (REQ-CHT-005).
- `riassegna` gira a ogni segnale dell'hub, quando una persona dice «non disponibile» e ogni minuto dal programmatore.

Niente di tutto questo cambia visite, richieste o giri. Testo del messaggio ed esito non vanno mai in audit, log o eventi.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, contesto, identita, messaggi, osservabilita, permessi, sedi, visite

A_ELENCO = "messaggi.urgenze"
A_PRENDI = "messaggi.urgenza_presa"
A_PASSA = "messaggi.urgenza_passata"
A_RISOLVI = "messaggi.urgenza_risolta"
A_PRESENZA = "messaggi.presenza"
A_QUADRO = "messaggi.quadro"
TIPO = "chat_urgent_case"
CH_GESTIRE = "operativo.comunicazioni.urgenza_risolvere"  # PER-045
CH_QUADRO = "operativo.comunicazioni.archivio"  # PER-046
M_URGENZA = "urgenza_non_disponibile"
M_PRESA = "urgenza_gia_presa"
M_CAMBIATA = "urgenza_cambiata"
M_NON_TUA = "urgenza_non_in_carico"
M_RISOLTA = "urgenza_gia_risolta"
M_ASSENTE = "non_disponibile"
M_COLLEGA = "collega_non_disponibile"
ESITO_MASSIMO = 500
# VALORI PROVVISORI (TBD-18). Il segnale dell'hub arriva ogni minuto: ne possono mancare due
SEGNALE_VALIDO = timedelta(minutes=3)
INATTIVITA = timedelta(minutes=10)
RISOLTE_DA = timedelta(days=30)
RISOLTE_QUADRO = timedelta(days=7)
LIMITE = 100
RECENTI = 8
_IDS = ARRAY(PGUUID(as_uuid=True))

Evento = Literal["aperta", "presa", "assegnata", "passata", "passata_da_sola", "rimasta_senza", "risolta"]
Verifica = Callable[[AsyncConnection], Awaitable[identita.Attore]]


class UrgenzaPresa(account.ConflittoRisorsa):
    voce = (M_PRESA, "Se ne sta gia occupando un'altra persona")


class UrgenzaCambiata(account.ConflittoRisorsa):
    voce = (M_CAMBIATA, "Intanto l'urgenza e cambiata")


class UrgenzaNonTua(account.ConflittoRisorsa):
    voce = (M_NON_TUA, "La risolve solo chi l'ha in carico")


class UrgenzaRisolta(account.ConflittoRisorsa):
    voce = (M_RISOLTA, "L'urgenza e gia stata risolta")


class SeiNonDisponibile(account.ConflittoRisorsa):
    voce = (M_ASSENTE, "Risulti non disponibile: torna disponibile per prendere un'urgenza")


class CollegaNonDisponibile(account.ConflittoRisorsa):
    voce = (M_COLLEGA, "Questa persona non e disponibile adesso")


def _esito(v: str) -> str:
    pulito = messaggi.testo_pulito(v)
    if len(pulito) > ESITO_MASSIMO:
        raise ValueError("lunghezza non ammessa")
    return pulito


# --- Modelli ---------------------------------------------------------------------------------------------------------


class UrgPassaggio(BaseModel):
    """`by_name` vuoto: e successo da solo."""

    kind: Evento
    from_name: str | None
    to_name: str | None
    by_name: str | None
    occurred_at: datetime


class UrgVoce(messaggi.MesUrgenza):
    """`passed_to_me`: me l'ha data un collega, o e arrivata da sola. `left_without`: era in carico, poi non c'era piu nessuno."""

    message_id: uuid.UUID
    conversation_id: uuid.UUID
    operator_id: uuid.UUID
    operator_name: str
    preview: str
    written_at: datetime
    passed_to_me: bool
    left_without: bool
    history: list[UrgPassaggio]


class UrgCollega(BaseModel):
    account_id: uuid.UUID
    name: str
    me: bool


class UrgIo(BaseModel):
    """`unavailable`: l'ha detto la persona, vale in tutte le sue sedi finche non lo toglie. `available`: puo ricevere urgenze adesso."""

    available: bool
    unavailable: bool


class UrgElenco(BaseModel):
    """Aperte: prima quelle in attesa, dalla piu vecchia. Risolte: degli ultimi 30 giorni, dalla piu recente. `people`: chi e
    disponibile adesso."""

    items: list[UrgVoce]
    truncated: bool
    waiting_count: int
    mine_count: int
    people: list[UrgCollega]
    can_manage: bool
    me: UrgIo
    as_of: datetime


class UrgPrendi(BaseModel):
    model_config = ConfigDict(extra="forbid")

    version: int = Field(ge=1)


class UrgPassa(UrgPrendi):
    to_account_id: uuid.UUID


class UrgRisolvi(UrgPrendi):
    outcome: Annotated[
        str, Field(min_length=1, max_length=ESITO_MASSIMO + 100, description="Com'e finita, al piu 500 caratteri. Lo legge l'operatore"),
        AfterValidator(_esito),
    ]  # fmt: skip


class UrgPresenza(BaseModel):
    """`idle_seconds`: da quanto la persona non usa l'hub. `unavailable`: assente = resta com'era."""

    model_config = ConfigDict(extra="forbid")

    idle_seconds: int = Field(ge=0, le=86_400)
    unavailable: bool | None = None


class UrgQuadro(BaseModel):
    """I conti delle urgenze mancano a chi non puo leggerle (PER-042). `resolved_count`: negli ultimi 7 giorni. `conversations`: prima quelle da leggere, poi le piu recenti."""

    waiting_count: int | None
    in_charge_count: int | None
    mine_count: int | None
    resolved_count: int | None
    unread_count: int
    unread_conversations: int
    conversations: list[messaggi.MesConversazione]
    as_of: datetime


# --- SQL -------------------------------------------------------------------------------------------------------------


def _disponibile(sede: str) -> str:
    """La persona `u` puo occuparsi adesso di un'urgenza della sede."""
    return (
        "(u.status = 'attivo' AND u.role_code IN ('direzione', 'amministrativo') "
        f"AND EXISTS (SELECT 1 FROM account_site_scope z WHERE z.tenant_id = u.tenant_id AND z.account_id = u.id AND z.site_id = {sede} AND z.revoked_at IS NULL) "
        "AND NOT EXISTS (SELECT 1 FROM permission_exception e WHERE e.tenant_id = u.tenant_id AND e.account_id = u.id AND e.effect = 'deny' "
        f"AND e.revoked_at IS NULL AND e.permission_key IN ('{messaggi.CH_CANALE}', '{CH_GESTIRE}') AND (e.scope_site_id IS NULL OR e.scope_site_id = {sede})) "
        "AND NOT EXISTS (SELECT 1 FROM office_availability d WHERE d.tenant_id = u.tenant_id AND d.account_id = u.id AND d.unavailable) "
        f"AND EXISTS (SELECT 1 FROM office_presence p WHERE p.tenant_id = u.tenant_id AND p.account_id = u.id AND p.site_id = {sede} "
        "AND p.heartbeat_at > :segnale AND p.active_at > :attiva) "
        # la stessa sessione valida di `identita._SESSIONE`
        "AND EXISTS (SELECT 1 FROM session k JOIN tenant i ON i.id = k.tenant_id AND i.status = 'attivo' AND i.access_revision = k.tenant_access_revision "
        "WHERE k.tenant_id = u.tenant_id AND k.account_id = u.id AND k.auth_revision = u.auth_revision AND k.revoked_at IS NULL "
        f"AND k.absolute_expires_at > :ora AND k.context_site_id = {sede}))"
    )


# prende, passa, risolve e riassegna: uno alla volta per azienda, sempre prima di bloccare i casi
_FILA = text("SELECT pg_advisory_xact_lock(hashtextextended('urgenze:' || CAST(:t AS text), 0))")
_SCOPERTE = text(
    "SELECT q.id, q.site_id, q.assigned_account_id FROM chat_urgent_case q WHERE q.tenant_id = :t AND q.state = 'in_carico' "
    "AND (CAST(:s AS uuid) IS NULL OR q.site_id = :s) AND NOT EXISTS (SELECT 1 FROM account u WHERE u.tenant_id = q.tenant_id "
    f"AND u.id = q.assigned_account_id AND {_disponibile('q.site_id')}) ORDER BY q.opened_at, q.id"
)
_CANDIDATO = text(
    f"SELECT u.id FROM account u WHERE u.tenant_id = :t AND u.role_code = 'amministrativo' AND u.id <> :da AND {_disponibile(':s')} "
    "ORDER BY (SELECT count(*) FROM chat_urgent_case q WHERE q.tenant_id = u.tenant_id AND q.assigned_account_id = u.id AND q.state = 'in_carico'), "
    "u.id LIMIT 1"
)
_CAMBIA = text(
    "UPDATE chat_urgent_case SET state = :stato, assigned_account_id = :chi, outcome = :esito, changed_by = :da_chi, changed_at = :ora "
    "WHERE tenant_id = :t AND id = :i"
)
_CASO = text(
    "SELECT state, assigned_account_id, version, outcome FROM chat_urgent_case WHERE tenant_id = :t AND site_id = :s AND id = :i FOR UPDATE"
)
_SEGNALE = text(
    "INSERT INTO office_presence AS p (tenant_id, account_id, site_id, heartbeat_at, active_at) VALUES (:t, :a, :s, :ora, :attivo_alle) "
    "ON CONFLICT (tenant_id, account_id, site_id) DO UPDATE SET heartbeat_at = GREATEST(p.heartbeat_at, EXCLUDED.heartbeat_at), "
    "active_at = GREATEST(p.active_at, EXCLUDED.active_at)"
)
_ASSENTE = text(
    "INSERT INTO office_availability (tenant_id, account_id, unavailable) VALUES (:t, :a, :no) "
    "ON CONFLICT (tenant_id, account_id) DO UPDATE SET unavailable = EXCLUDED.unavailable"
)
_IO = text(
    f"SELECT {_disponibile(':s')}, EXISTS (SELECT 1 FROM office_availability d WHERE d.tenant_id = u.tenant_id AND d.account_id = u.id "
    "AND d.unavailable) FROM account u WHERE u.tenant_id = :t AND u.id = :a"
)
_DISPONIBILI = text(
    f"SELECT u.id, u.display_name FROM account u WHERE u.tenant_id = :t AND {_disponibile(':s')} ORDER BY u.display_name, u.id"
)
_E_DISPONIBILE = text(
    f"SELECT 1 FROM account u WHERE u.tenant_id = :t AND u.id = :chi AND {_disponibile(':s')}"
)
_VOCI = (
    f"SELECT {messaggi.CAMPI_URGENZA}, q.message_id, q.conversation_id, c.operator_id, o.last_name || ' ' || o.first_name, "
    "left(m.body, :anteprima), m.written_at FROM chat_urgent_case q "
    + messaggi.RESPONSABILE
    + "JOIN conversation c ON c.tenant_id = q.tenant_id AND c.id = q.conversation_id "
    "JOIN operator o ON o.tenant_id = c.tenant_id AND o.id = c.operator_id "
    "JOIN chat_message m ON m.tenant_id = q.tenant_id AND m.id = q.message_id WHERE q.tenant_id = :t AND q.site_id = :s "
)
_APERTE = text(
    _VOCI + "AND q.state <> 'risolta' ORDER BY (q.state <> 'in_attesa'), q.opened_at, q.id LIMIT :lim"
)
_RISOLTE = text(
    _VOCI + "AND q.state = 'risolta' AND q.resolved_at > :da ORDER BY q.resolved_at DESC, q.id LIMIT :lim"
)
_UNA = text(_VOCI + "AND q.id = :i")
_STORIA = text(
    "SELECT e.urgent_case_id, e.kind, f.display_name, d.display_name, b.display_name, e.occurred_at, COALESCE(e.by_account_id = :a, false) "
    "FROM chat_urgent_event e LEFT JOIN account f ON f.tenant_id = e.tenant_id AND f.id = e.from_account_id "
    "LEFT JOIN account d ON d.tenant_id = e.tenant_id AND d.id = e.to_account_id "
    "LEFT JOIN account b ON b.tenant_id = e.tenant_id AND b.id = e.by_account_id "
    "WHERE e.tenant_id = :t AND e.urgent_case_id = ANY(:ids) ORDER BY e.urgent_case_id, e.version"
).bindparams(bindparam("ids", type_=_IDS))
_CONTI = text(
    "SELECT count(*) FILTER (WHERE q.state = 'in_attesa'), count(*) FILTER (WHERE q.state = 'in_carico'), "
    "count(*) FILTER (WHERE q.state = 'in_carico' AND q.assigned_account_id = :a), count(*) FILTER (WHERE q.state = 'risolta') "
    "FROM chat_urgent_case q WHERE q.tenant_id = :t AND q.site_id = :s AND (q.state <> 'risolta' OR q.resolved_at > :da)"
)


def _soglie(ora: datetime) -> dict[str, Any]:
    return {"ora": ora, "segnale": ora - SEGNALE_VALIDO, "attiva": ora - INATTIVITA}


async def _cambia(
    conn: AsyncConnection,
    t: uuid.UUID,
    caso: uuid.UUID,
    stato: messaggi.StatoUrgenza,
    chi: uuid.UUID | None,
    da_chi: uuid.UUID | None,
    ora: datetime,
    esito: str | None = None,
) -> None:
    valori = {"t": t, "i": caso, "stato": stato, "chi": chi, "da_chi": da_chi, "ora": ora, "esito": esito}
    await conn.execute(_CAMBIA, valori)


async def riassegna(conn: AsyncConnection, t: uuid.UUID, sede: uuid.UUID | None, ora: datetime) -> int:
    """I casi in carico a chi non e piu disponibile: a un collega, o di nuovo in attesa. Restituisce quanti."""
    valori = {"t": t, "s": sede, **_soglie(ora)}
    if not (await conn.execute(_SCOPERTE, valori)).first():
        return 0  # quasi sempre: nessuna fila
    await conn.execute(_FILA, {"t": t})
    casi = (await conn.execute(_SCOPERTE, valori)).all()  # riletti: intanto possono essere cambiati
    passati = 0
    for caso, s, da in casi:
        nuovo = (await conn.execute(_CANDIDATO, {**valori, "s": s, "da": da})).scalar_one_or_none()
        try:
            async with (
                conn.begin_nested()
            ):  # un caso guasto non ferma gli altri, ne il segnale di chi e davanti all'hub
                await _cambia(conn, t, caso, "in_attesa" if nuovo is None else "in_carico", nuovo, None, ora)
            passati += 1
        except DBAPIError as exc:
            osservabilita.log().error(
                "messaggi.urgenza_non_passata", errore=exc.__class__.__name__, sqlstate=str(getattr(exc.orig, "sqlstate", "") or "")
            )  # fmt: skip
    return passati


async def programma(engine: AsyncEngine, t: uuid.UUID, ora: datetime) -> int:
    """Ogni minuto: l'hub di chi le aveva in carico puo essersi chiuso senza dire niente."""
    async with contesto.transazione_async(engine, t) as conn:
        return await riassegna(conn, t, None, ora)


class ServizioUrgenze:
    def __init__(self, servizio: visite.ServizioVisite) -> None:
        self.visite = servizio
        self.registro, self.orologio = servizio.registro, servizio.orologio

    @staticmethod
    def _ammesso(attore: identita.Attore, s: uuid.UUID, *chiavi: str) -> None:
        for chiave in chiavi:
            if not permessi.consentito(attore, chiave, s):
                raise account.NonConsentito("permesso_negato", None, {s}, chiave)

    async def _voci(self, conn: AsyncConnection, attore: identita.Attore, righe: list[Any]) -> list[UrgVoce]:
        storia: dict[uuid.UUID, list[Any]] = defaultdict(list)
        if righe:
            valori = {"t": attore.tenant_id, "a": attore.account_id, "ids": [r[0] for r in righe]}
            for e in await conn.execute(_STORIA, valori):
                storia[e[0]].append(e)
        voci = []
        for r in righe:
            caso = messaggi.urgenza(r[:9])
            if caso is None:  # la riga viene dal caso: non succede
                continue
            passi = storia[caso.id]
            ultimo = passi[-1][1] if passi else ""
            voci.append(
                UrgVoce(
                    **caso.model_dump(), message_id=r[9], conversation_id=r[10], operator_id=r[11], operator_name=r[12], preview=r[13],
                    written_at=r[14],
                    passed_to_me=caso.state == "in_carico" and caso.assigned_to_me
                    and ultimo in ("assegnata", "passata", "passata_da_sola") and not passi[-1][6],
                    left_without=caso.state == "in_attesa" and ultimo == "rimasta_senza",
                    history=[UrgPassaggio(kind=e[1], from_name=e[2], to_name=e[3], by_name=e[4], occurred_at=e[5]) for e in passi],
                )
            )  # fmt: skip
        return voci

    async def _io(self, conn: AsyncConnection, valori: dict[str, Any]) -> UrgIo:
        r = (await conn.execute(_IO, valori)).one()
        return UrgIo(available=r[0], unavailable=r[1])

    async def elenco(self, sede: sedi.SedeAttiva, stato: Literal["aperte", "risolte"]) -> UrgElenco:
        async with self.visite.scrittura(sede.sessione, A_ELENCO) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await sedi.verifica_in(conn, sede, ora)
            self._ammesso(attore, s, messaggi.CH_CANALE)
            valori = {
                "t": attore.tenant_id, "a": attore.account_id, "s": s, "da": ora - RISOLTE_DA, "lim": LIMITE + 1,
                "anteprima": messaggi.ANTEPRIMA, **_soglie(ora),
            }  # fmt: skip
            righe = list((await conn.execute(_APERTE if stato == "aperte" else _RISOLTE, valori)).all())
            conti = (await conn.execute(_CONTI, valori)).one()
            persone = (await conn.execute(_DISPONIBILI, valori)).all()
            return UrgElenco(
                items=await self._voci(conn, attore, righe[:LIMITE]),
                truncated=len(righe) > LIMITE,
                waiting_count=conti[0],
                mine_count=conti[2],
                people=[
                    UrgCollega(account_id=r[0], name=r[1], me=r[0] == attore.account_id) for r in persone
                ],
                can_manage=permessi.consentito(attore, CH_GESTIRE, s),
                me=await self._io(conn, valori),
                as_of=ora,
            )

    async def quadro(self, sede: sedi.SedeAttiva) -> UrgQuadro:
        async with self.visite.scrittura(sede.sessione, A_QUADRO) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await sedi.verifica_in(conn, sede, ora)
            self._ammesso(attore, s, CH_QUADRO)
            filtro = messaggi.ServizioMessaggi.filtro(attore, s)
            conti: tuple[int | None, ...] = (None, None, None, None)
            if filtro["canale"]:  # i messaggi urgenti stanno solo nel canale della sede
                r = (await conn.execute(_CONTI, {**filtro, "da": ora - RISOLTE_QUADRO})).one()
                conti = (r[0], r[1], r[2], r[3])
            recenti, da_leggere, con_novita = await messaggi.recenti(conn, filtro, ora, RECENTI)
        return UrgQuadro(
            waiting_count=conti[0], in_charge_count=conti[1], mine_count=conti[2], resolved_count=conti[3], unread_count=da_leggere,
            unread_conversations=con_novita, conversations=recenti, as_of=ora,
        )  # fmt: skip

    async def presenza(self, sede: sedi.SedeAttiva, dati: UrgPresenza, verifica: Verifica) -> UrgIo:
        """Il segnale dell'hub aperto. Non allunga ne accorcia la sessione."""
        async with self.visite.scrittura(sede.sessione, A_PRESENZA) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await verifica(conn)
            self._ammesso(attore, s, messaggi.CH_CANALE, CH_GESTIRE)
            valori = {"t": attore.tenant_id, "a": attore.account_id, "s": s, **_soglie(ora)}
            await conn.execute(
                _SEGNALE, {**valori, "attivo_alle": ora - timedelta(seconds=dati.idle_seconds)}
            )
            if dati.unavailable is not None:
                await conn.execute(_ASSENTE, {**valori, "no": dati.unavailable})
            # chi dice «non disponibile» lo e in tutte le sue sedi
            await riassegna(conn, attore.tenant_id, None if dati.unavailable else s, ora)
            return await self._io(conn, valori)

    async def _agisci(
        self,
        sede: sedi.SedeAttiva,
        caso: uuid.UUID,
        azione: str,
        verifica: Verifica,
        cambia: Callable[[AsyncConnection, identita.Attore, Any, datetime], Awaitable[bool]],
    ) -> UrgVoce:
        """`cambia` riceve il caso bloccato; falso: era gia cosi, lo stesso comando ripetuto."""
        async with self.visite.scrittura(sede.sessione, azione) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await verifica(conn)
            self._ammesso(attore, s, messaggi.CH_CANALE, CH_GESTIRE)
            valori = {"t": attore.tenant_id, "a": attore.account_id, "s": s, "i": caso}
            # sta usando l'hub adesso. Prima della fila, come in `presenza`: nell'ordine opposto i due si aspetterebbero a vicenda
            await conn.execute(_SEGNALE, {**valori, "ora": ora, "attivo_alle": ora})
            await conn.execute(_FILA, {"t": attore.tenant_id})
            r = (await conn.execute(_CASO, valori)).one_or_none()
            if r is None:
                raise account.NonTrovato(M_URGENZA, None, {s}, CH_GESTIRE)
            if await cambia(conn, attore, r, ora):
                traccia = account.evento_audit(
                    attore, azione, "consentito", caso, [s], oggetto=CH_GESTIRE, tipo=TIPO
                )
                if traccia is not None:
                    await self.registro.registra(traccia, conn)
            riga = (await conn.execute(_UNA, {**valori, "anteprima": messaggi.ANTEPRIMA})).one()
            return (await self._voci(conn, attore, [riga]))[0]

    async def _serve_disponibile(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, chi: uuid.UUID, io: bool, caso: uuid.UUID, ora: datetime
    ) -> None:  # fmt: skip
        if (await conn.execute(_E_DISPONIBILE, {"t": t, "s": s, "chi": chi, **_soglie(ora)})).first() is None:
            if io:
                raise SeiNonDisponibile(M_ASSENTE, caso, {s}, CH_GESTIRE)
            raise CollegaNonDisponibile(M_COLLEGA, caso, {s}, CH_GESTIRE)

    async def prendi(
        self, sede: sedi.SedeAttiva, caso: uuid.UUID, dati: UrgPrendi, verifica: Verifica
    ) -> UrgVoce:
        s = sede.site_id

        async def cambia(conn: AsyncConnection, attore: identita.Attore, r: Any, ora: datetime) -> bool:
            if r[0] == "risolta":
                raise UrgenzaRisolta(M_RISOLTA, caso, {s}, CH_GESTIRE)
            if r[1] == attore.account_id:
                return False
            if r[0] != "in_attesa":
                raise UrgenzaPresa(M_PRESA, caso, {s}, CH_GESTIRE)
            if r[2] != dati.version:
                raise UrgenzaCambiata(M_CAMBIATA, caso, {s}, CH_GESTIRE)
            await self._serve_disponibile(conn, attore.tenant_id, s, attore.account_id, True, caso, ora)
            await _cambia(
                conn, attore.tenant_id, caso, "in_carico", attore.account_id, attore.account_id, ora
            )
            return True

        return await self._agisci(sede, caso, A_PRENDI, verifica, cambia)

    async def passa(
        self, sede: sedi.SedeAttiva, caso: uuid.UUID, dati: UrgPassa, verifica: Verifica
    ) -> UrgVoce:
        s = sede.site_id

        async def cambia(conn: AsyncConnection, attore: identita.Attore, r: Any, ora: datetime) -> bool:
            if r[0] == "risolta":
                raise UrgenzaRisolta(M_RISOLTA, caso, {s}, CH_GESTIRE)
            if r[1] == dati.to_account_id:
                return False
            if r[2] != dati.version:
                raise UrgenzaCambiata(M_CAMBIATA, caso, {s}, CH_GESTIRE)
            io = dati.to_account_id == attore.account_id
            await self._serve_disponibile(conn, attore.tenant_id, s, dati.to_account_id, io, caso, ora)
            await _cambia(
                conn, attore.tenant_id, caso, "in_carico", dati.to_account_id, attore.account_id, ora
            )
            return True

        return await self._agisci(sede, caso, A_PASSA, verifica, cambia)

    async def risolvi(
        self, sede: sedi.SedeAttiva, caso: uuid.UUID, dati: UrgRisolvi, verifica: Verifica
    ) -> UrgVoce:
        s = sede.site_id

        async def cambia(conn: AsyncConnection, attore: identita.Attore, r: Any, ora: datetime) -> bool:
            if r[0] == "risolta":
                if r[1] == attore.account_id and r[3] == dati.outcome:
                    return False
                raise UrgenzaRisolta(M_RISOLTA, caso, {s}, CH_GESTIRE)
            if r[1] != attore.account_id:
                raise UrgenzaNonTua(M_NON_TUA, caso, {s}, CH_GESTIRE)
            if r[2] != dati.version:
                raise UrgenzaCambiata(M_CAMBIATA, caso, {s}, CH_GESTIRE)
            io = attore.account_id
            await _cambia(conn, attore.tenant_id, caso, "risolta", io, io, ora, dati.outcome)
            return True

        return await self._agisci(sede, caso, A_RISOLVI, verifica, cambia)
