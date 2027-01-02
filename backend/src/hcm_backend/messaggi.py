"""Messaggi fra operatori e ufficio (W-CHT-001, W-CHT-002, W-CHT-008, W-CHT-009, W-CHT-014, W-CHT-016…019; PER-042, PER-043, PER-050;
HCM-08 §9; DEC-172…174; DoR M09 §4).

- Una conversazione e di un operatore in una sede. `sede`: la leggono e ci rispondono tutti gli autorizzati dell'ufficio di quella
  sede. `individuale`: solo l'operatore e la persona dell'ufficio scelta; per chiunque altro, Direzione compresa, non esiste (404).
- Nasce con il primo messaggio: chi scrive dice a chi, non in quale conversazione. Cosi si comincia anche senza rete.
- L'operatore scrive dal telefono con `chat.message_sent` di `POST M/sync/commands` (DEC-148) e legge solo la sede in cui lavora
  adesso: durante un trasferimento le conversazioni dell'altra sede non si vedono, al ritorno si ritrovano (REQ-CHT-014).
- L'ufficio scrive solo a chi puo leggere: account attivo e sede principale o di adesso. Un'assenza non cambia nulla (REQ-CHT-018).
- Un messaggio inviato non si modifica e non si cancella, qui e nel database: ci si corregge con un altro messaggio.
- `urgent`: solo dall'operatore e solo nel canale della sede; il caso da prendere in carico lo apre il database (`urgenze_chat.py`).
- Allegati (W-CHT-003): si caricano prima (`allegati_messaggi.py`) e si citano qui. Il testo puo mancare se c'e almeno un allegato e il
  messaggio non e urgente. Finche un file non e pronto il messaggio non parte.
- Nessuna telefonata, nessun legame con visite, pazienti o richieste. Il testo non va mai in audit, log o eventi.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import unicodedata
import uuid
from collections import defaultdict
from collections.abc import Awaitable, Callable, Sequence
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal, NamedTuple

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, file_comunicazioni, identita, permessi, sedi, turno_adesso, visite
from hcm_backend.realtime import Sessione

A_ELENCO = "messaggi.elenco"
A_LEGGI = "messaggi.conversazione"
A_SCRIVI = "messaggi.inviato"
A_LETTO = "messaggi.letto"
A_MIE = "messaggi.mie"
CH_CANALE = "operativo.comunicazioni.canale_sede"  # PER-042
CH_INDIVIDUALE = "operativo.comunicazioni.chat_individuale"  # PER-043
CH_URGENTE = "operativo.comunicazioni.urgente_marcare"  # PER-044
T_MESSAGGIO = "chat.message_sent"
M_CONVERSAZIONE = "conversazione_non_disponibile"
M_DESTINATARIO = "destinatario_non_disponibile"
M_NON_ATTIVO = "destinatario_non_attivo"
M_DUPLICATO = "evento_duplicato"
TESTO_MASSIMO = 2000
# VALORI PROVVISORI
PAGINA = 50
LIMITE_CONVERSAZIONI = 200
ANTEPRIMA = 120
URGENZE_RECENTI = 20  # per conversazione, oltre a quelle ancora aperte
DA_LEGGERE_ENTRO = timedelta(days=30)  # per l'ufficio: chi arriva oggi non trova da leggere anni di messaggi

Tipo = Literal["sede", "individuale"]
Lato = Literal["operatore", "ufficio"]
StatoUrgenza = Literal["in_attesa", "in_carico", "risolta"]


class MessaggioDuplicato(account.ConflittoRisorsa):
    voce = (M_DUPLICATO, "Lo stesso invio e gia stato registrato con dati diversi")


class DestinatarioNonAttivo(account.ConflittoRisorsa):
    voce = (M_NON_ATTIVO, "Questa persona non puo piu ricevere messaggi in questa sede")


def testo_pulito(v: str, massimo: int = TESTO_MASSIMO) -> str:
    pulito = v.replace("\r\n", "\n").replace("\r", "\n").strip()
    if not pulito or len(pulito) > massimo:
        raise ValueError("lunghezza non ammessa")
    if any(unicodedata.category(c) in ("Cc", "Cs") and c not in "\n\t" for c in pulito):
        raise ValueError("carattere non ammesso")
    return pulito


Testo = Annotated[
    str, Field(min_length=1, max_length=TESTO_MASSIMO + 200, description="Testo semplice, al piu 2000 caratteri"),
    AfterValidator(testo_pulito),
]  # fmt: skip
TestoOAllegati = Annotated[
    str, Field(max_length=TESTO_MASSIMO + 200, description="Testo semplice, al piu 2000 caratteri; vuoto solo con allegati"),
    AfterValidator(lambda v: testo_pulito(v) if v.strip() else ""),
]  # fmt: skip


def _elenco(v: object) -> object:
    """Nel comando del telefono i contenuti sono testi: gli id sono separati da virgole."""
    return v.split(",") if isinstance(v, str) else v


# --- Modelli ---------------------------------------------------------------------------------------------------------


class MesUrgenza(BaseModel):
    """Il caso di un messaggio urgente. `assigned_name`: chi se ne occupa, o l'ha risolta. `outcome`: com'e finita, lo legge anche
    l'operatore. Nessuna scadenza: resta in attesa finche una persona dell'ufficio non la prende."""

    id: uuid.UUID
    state: StatoUrgenza
    version: int
    opened_at: datetime
    assigned_name: str | None
    assigned_to_me: bool
    claimed_at: datetime | None
    resolved_at: datetime | None
    outcome: str | None


class MesMessaggio(BaseModel):
    """`written_at`: quando e stato scritto; molto prima di `sent_at` se il telefono era senza rete."""

    id: uuid.UUID
    sequence: int
    author_side: Lato
    author_name: str
    mine: bool
    body: str
    written_at: datetime
    sent_at: datetime
    client_message_id: uuid.UUID | None = Field(description="Solo per i propri: il telefono riconosce il suo")
    urgent: MesUrgenza | None
    attachments: list[file_comunicazioni.FilAllegato]


class MesPagina(BaseModel):
    """Dal piu vecchio al piu nuovo. `has_more`: ce ne sono di precedenti (`before` = il primo `sequence`)."""

    items: list[MesMessaggio]
    has_more: bool


class MesUltimo(BaseModel):
    """`preview` vuota: il messaggio ha solo allegati."""

    author_side: Lato
    author_name: str
    preview: str
    sent_at: datetime
    attachment_count: int


class MesConversazione(BaseModel):
    """`can_write` falso: account chiuso, l'operatore non lavora piu qui, o non puo leggere questi messaggi. `operator_here` falso: adesso lavora in
    un'altra sede e legge quando torna. `on_shift` falso: adesso l'app non lo avvisa, lo trova al
    prossimo turno (DEC-189); assente se lavora altrove o non puo ricevere."""

    id: uuid.UUID
    kind: Tipo
    operator_id: uuid.UUID
    operator_name: str
    last_sequence: int
    unread_count: int
    last_message: MesUltimo
    can_write: bool
    operator_here: bool
    on_shift: bool | None


class MesOperatore(BaseModel):
    """`reads_site`, `reads_direct`: se puo leggere il canale della sede e i messaggi individuali. `operator_here` falso: adesso
    lavora in un'altra sede e legge quando torna. `on_shift`: come in `MesConversazione`."""

    operator_id: uuid.UUID
    operator_name: str
    reads_site: bool
    reads_direct: bool
    operator_here: bool
    on_shift: bool | None


class MesElenco(BaseModel):
    """Le conversazioni della sede, dalla piu recente; con `truncated` ci sono di sicuro quelle da leggere. `operators`: a chi si puo scrivere adesso. `unread_count` le conta tutte."""

    items: list[MesConversazione]
    truncated: bool
    unread_count: int
    operators: list[MesOperatore]
    can_write_site: bool
    can_write_direct: bool
    can_attach: bool = Field(description="Puo allegare e aprire file (PER-051)")
    as_of: datetime


class MesInvia(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Tipo
    operator_id: uuid.UUID
    body: TestoOAllegati
    client_message_id: uuid.UUID = Field(
        description="Generato da chi invia: un nuovo tentativo non lo duplica"
    )
    attachments: file_comunicazioni.Allegati = Field(default_factory=list)

    @model_validator(mode="after")
    def _qualcosa(self) -> MesInvia:
        if not self.body and not self.attachments:
            raise ValueError("messaggio vuoto")
        return self


class MesInviato(BaseModel):
    conversation_id: uuid.UUID
    message: MesMessaggio


class MesLetto(BaseModel):
    model_config = ConfigDict(extra="forbid")

    last_seen_sequence: int = Field(ge=1, le=2**62)


class MesMiaUrgenza(MesUrgenza):
    message_id: uuid.UUID


class MesMia(BaseModel):
    """`office_account_id` e `office_name` solo se individuale. `urgent_cases`: quelle aperte e le ultime risolte, dalla piu recente:
    cambiano senza un messaggio nuovo."""

    id: uuid.UUID
    kind: Tipo
    site_id: uuid.UUID
    office_account_id: uuid.UUID | None
    office_name: str | None
    last_sequence: int
    read_sequence: int
    unread_count: int
    last_message: MesUltimo
    can_write: bool
    urgent_cases: list[MesMiaUrgenza]


class MesCanale(BaseModel):
    site_id: uuid.UUID
    site_name: str
    timezone: str


class MesPersona(BaseModel):
    account_id: uuid.UUID
    name: str


class MesMie(BaseModel):
    """`site`: la sede in cui lavora adesso (None: nessuna). `site_channel`: puo scrivere a tutto l'ufficio. `people`: le persone
    dell'ufficio a cui puo scrivere da solo; nomi, nessun recapito."""

    site: MesCanale | None
    site_channel: bool
    can_mark_urgent: bool
    can_attach: bool = Field(description="Puo allegare e aprire file (PER-051)")
    items: list[MesMia]
    people: list[MesPersona]
    unread_count: int
    as_of: datetime


class Messaggio(BaseModel):
    """Contenuto di `chat.message_sent`. `target_id` del comando: la sede, oppure la persona dell'ufficio."""

    model_config = ConfigDict(extra="forbid")

    kind: Tipo
    site_id: uuid.UUID
    body: TestoOAllegati
    urgent: bool = False  # nel comando `"true"`: i contenuti della coda sono testi
    attachments: Annotated[file_comunicazioni.Allegati, BeforeValidator(_elenco)] = Field(
        default_factory=list
    )

    @model_validator(mode="after")
    def _qualcosa(self) -> Messaggio:
        # un urgente si capisce senza aprire un file
        if not self.body and (self.urgent or not self.attachments):
            raise ValueError("messaggio vuoto")
        return self


# --- SQL -------------------------------------------------------------------------------------------------------------

# la sede in cui l'operatore `o` lavora adesso
SEDE_ADESSO = (
    "COALESCE((SELECT a.destination_site_id FROM operator_site_assignment a WHERE a.tenant_id = o.tenant_id AND a.operator_id = o.id "
    "AND a.cancelled_at IS NULL AND a.period @> CAST(:ora AS timestamptz) LIMIT 1), o.main_site_id)"
)
_OPERATORE_ATTIVO = (
    "(o.status = 'attivo' AND EXISTS (SELECT 1 FROM account w WHERE w.tenant_id = o.tenant_id AND w.operator_id = o.id "
    "AND w.role_code = 'operatore' AND w.status = 'attivo'))"
)
# l'operatore `o` puo leggere quel tipo di conversazione nella sede `:s`: nessuna eccezione glielo toglie
LEGGE = (
    "NOT EXISTS (SELECT 1 FROM account w JOIN permission_exception e ON e.tenant_id = w.tenant_id AND e.account_id = w.id "
    "WHERE w.tenant_id = o.tenant_id AND w.operator_id = o.id AND w.role_code = 'operatore' AND w.status = 'attivo' "
    "AND e.permission_key = {} AND e.effect = 'deny' AND e.revoked_at IS NULL AND (e.scope_site_id IS NULL OR e.scope_site_id = :s))"
)
_LEGGE_SEDE, _LEGGE_INDIVIDUALE = LEGGE.format(f"'{CH_CANALE}'"), LEGGE.format(f"'{CH_INDIVIDUALE}'")
# la persona dell'ufficio `u` puo ancora scrivere da sola nella sede `:s`
_UFFICIO_ATTIVO = (
    "(u.status = 'attivo' AND u.role_code IN ('direzione', 'amministrativo') AND EXISTS (SELECT 1 FROM account_site_scope z "
    "WHERE z.tenant_id = u.tenant_id AND z.account_id = u.id AND z.site_id = :s AND z.revoked_at IS NULL) "
    "AND NOT EXISTS (SELECT 1 FROM permission_exception e WHERE e.tenant_id = u.tenant_id AND e.account_id = u.id "
    "AND e.permission_key = :chiave AND e.effect = 'deny' AND e.revoked_at IS NULL AND (e.scope_site_id IS NULL OR e.scope_site_id = :s)))"
)
_ULTIMO = (
    "JOIN chat_message m ON m.tenant_id = c.tenant_id AND m.conversation_id = c.id AND m.sequence = c.last_sequence "
    "JOIN account w ON w.tenant_id = m.tenant_id AND w.id = m.author_account_id "
    "LEFT JOIN conversation_read_cursor r ON r.tenant_id = c.tenant_id AND r.conversation_id = c.id AND r.account_id = :a "
)
# CASE e non COALESCE: cosi il confronto entra nell'indice e non si rilegge tutta la conversazione
_NON_LETTI = (
    "(SELECT count(*) FROM chat_message x WHERE x.tenant_id = c.tenant_id AND x.conversation_id = c.id "
    "AND x.sequence > CASE WHEN r.last_seen_sequence IS NULL THEN 0 ELSE r.last_seen_sequence END AND x.author_side = '{}'{})"
)
AMMESSA = "((c.kind = 'sede' AND :canale) OR (c.kind = 'individuale' AND :individuale AND c.office_account_id = :a))"
AMMESSA_OPERATORE = (
    "c.operator_id = :op AND ((c.kind = 'sede' AND :canale) OR (c.kind = 'individuale' AND :individuale))"
)
# prima quelle da leggere: oltre il limite non se ne perde nessuna di vista
_UFFICIO = text(
    "SELECT * FROM (SELECT c.id, c.kind, c.operator_id, o.last_name || ' ' || o.first_name, c.last_sequence, "
    "z.nuovi, m.author_side, w.display_name, left(m.body, :anteprima), m.sent_at, "
    f"{_OPERATORE_ATTIVO} AND (o.main_site_id = :s OR {SEDE_ADESSO} = :s) "
    f"AND CASE c.kind WHEN 'sede' THEN {_LEGGE_SEDE} ELSE {_LEGGE_INDIVIDUALE} END, {SEDE_ADESSO} = :s, "
    "sum(z.nuovi) OVER (), count(*) FILTER (WHERE z.nuovi > 0) OVER (), m.attachment_count, "
    f"{turno_adesso.IN_TURNO} "
    "FROM conversation c JOIN operator o ON o.tenant_id = c.tenant_id AND o.id = c.operator_id " + _ULTIMO +
    "CROSS JOIN LATERAL (SELECT " + _NON_LETTI.format("operatore", " AND x.sent_at > :da") + " AS nuovi OFFSET 0) z "
    f"WHERE c.tenant_id = :t AND c.site_id = :s AND {AMMESSA} "
    "AND (CAST(:solo AS uuid) IS NULL OR c.operator_id = :solo)) q ORDER BY (q.nuovi = 0), q.sent_at DESC, q.id LIMIT :lim"
)  # fmt: skip
_OPERATORI = text(
    f"SELECT o.id, o.last_name || ' ' || o.first_name, {_LEGGE_SEDE}, {_LEGGE_INDIVIDUALE}, {SEDE_ADESSO} = :s, {turno_adesso.IN_TURNO} "
    f"FROM operator o WHERE o.tenant_id = :t AND {_OPERATORE_ATTIVO} "
    f"AND (o.main_site_id = :s OR {SEDE_ADESSO} = :s) ORDER BY o.last_name, o.first_name, o.id"
)
_DESTINATARIO = text(
    f"SELECT {_OPERATORE_ATTIVO} AND CASE WHEN :sede THEN {_LEGGE_SEDE} ELSE {_LEGGE_INDIVIDUALE} END, "
    f"o.main_site_id = :s OR {SEDE_ADESSO} = :s, "
    "EXISTS (SELECT 1 FROM conversation c WHERE c.tenant_id = o.tenant_id AND c.site_id = :s AND c.operator_id = o.id "
    f"AND {AMMESSA}) FROM operator o WHERE o.tenant_id = :t AND o.id = :op"
)
_MIE = text(
    "SELECT c.id, c.kind, c.site_id, c.office_account_id, u.display_name, c.last_sequence, COALESCE(r.last_seen_sequence, 0), "
    f"{_NON_LETTI.format('ufficio', '')}, m.author_side, w.display_name, left(m.body, :anteprima), m.sent_at, "
    f"c.kind = 'sede' OR {_UFFICIO_ATTIVO}, m.attachment_count "
    "FROM conversation c LEFT JOIN account u ON u.tenant_id = c.tenant_id AND u.id = c.office_account_id " + _ULTIMO +
    "WHERE c.tenant_id = :t AND c.site_id = :s AND " + AMMESSA_OPERATORE +
    " ORDER BY c.last_message_at DESC, c.id LIMIT :lim"
)  # fmt: skip
SEDE = text("SELECT name, timezone FROM site WHERE tenant_id = :t AND id = :s")
# si comincia solo con un amministrativo; alla Direzione si risponde, se ha scritto lei
_PERSONE = text(
    f"SELECT u.id, u.display_name FROM account u WHERE u.tenant_id = :t AND u.role_code = 'amministrativo' AND {_UFFICIO_ATTIVO} "
    "ORDER BY u.display_name, u.id"
)
_PERSONA = text(
    f"SELECT u.role_code, {_UFFICIO_ATTIVO}, EXISTS (SELECT 1 FROM conversation c WHERE c.tenant_id = u.tenant_id AND c.site_id = :s "
    "AND c.operator_id = :op AND c.office_account_id = u.id) FROM account u WHERE u.tenant_id = :t AND u.id = :u"
)
_CONVERSAZIONE_UFFICIO = text(
    f"SELECT c.id FROM conversation c WHERE c.tenant_id = :t AND c.id = :i AND c.site_id = :s AND {AMMESSA}"
)
_CONVERSAZIONE_MIA = text(
    "SELECT c.id FROM conversation c WHERE c.tenant_id = :t AND c.id = :i AND c.site_id = :s AND "
    + AMMESSA_OPERATORE
)
# le colonne di `urgenza`, dal caso `q` e dal suo responsabile `k`
CAMPI_URGENZA = "q.id, q.state, q.version, q.opened_at, k.display_name, q.assigned_account_id = :a, q.claimed_at, q.resolved_at, q.outcome"
RESPONSABILE = "LEFT JOIN account k ON k.tenant_id = q.tenant_id AND k.id = q.assigned_account_id "
CAMPI = (
    "SELECT m.id, m.sequence, m.author_side, w.display_name, m.author_account_id = :a, m.body, m.written_at, m.sent_at, m.client_message_id, "
    f"{CAMPI_URGENZA}, {file_comunicazioni.colonna('message_id', 'm')} FROM chat_message m JOIN account w ON w.tenant_id = m.tenant_id AND w.id = m.author_account_id "
    f"LEFT JOIN chat_urgent_case q ON q.tenant_id = m.tenant_id AND q.message_id = m.id {RESPONSABILE}WHERE m.tenant_id = :t "
)
# tutte le aperte, e le ultime risolte contate a parte: un'aperta non ne nasconde una
_MIE_URGENZE = text(
    "SELECT x.* FROM (SELECT q.conversation_id, q.message_id, "
    f"{CAMPI_URGENZA}, row_number() OVER (PARTITION BY q.conversation_id, q.state = 'risolta' ORDER BY q.opened_at DESC, q.id) AS n "
    f"FROM chat_urgent_case q {RESPONSABILE}JOIN conversation c ON c.tenant_id = q.tenant_id AND c.id = q.conversation_id "
    "WHERE q.tenant_id = :t AND c.site_id = :s AND c.operator_id = :op) x WHERE x.state <> 'risolta' OR x.n <= :recenti ORDER BY x.opened_at DESC, x.id"
)
_PAGINA = text(
    CAMPI + "AND m.conversation_id = :i AND (CAST(:prima AS bigint) IS NULL OR m.sequence < :prima) "
    "ORDER BY m.sequence DESC LIMIT :lim"
)
_UNO = text(CAMPI + "AND m.id = :m")
_LETTO = text(
    "INSERT INTO conversation_read_cursor AS r (tenant_id, conversation_id, account_id, last_seen_sequence) "
    "SELECT c.tenant_id, c.id, :a, LEAST(c.last_sequence, CAST(:fino AS bigint)) FROM conversation c WHERE c.tenant_id = :t AND c.id = :i "
    "ON CONFLICT (tenant_id, conversation_id, account_id) "
    "DO UPDATE SET last_seen_sequence = GREATEST(r.last_seen_sequence, EXCLUDED.last_seen_sequence)"
)
# due invii insieme della stessa persona: in fila, cosi il secondo riconosce il primo
_FILA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_PER_CLIENTE = text(
    "SELECT m.id, c.id, c.site_id, c.kind, c.operator_id, c.office_account_id, m.body, m.urgent, "
    f"{file_comunicazioni.id_cliente('message_id', 'm')} FROM chat_message m "
    "JOIN conversation c ON c.tenant_id = m.tenant_id AND c.id = m.conversation_id "
    "WHERE m.tenant_id = :t AND m.author_account_id = :a AND m.client_message_id = :cid"
)
_CREA_CONVERSAZIONE = text(
    "INSERT INTO conversation (tenant_id, site_id, kind, operator_id, office_account_id) VALUES (:t, :s, :tipo, :op, :u) ON CONFLICT DO NOTHING"
)
_TROVA_CONVERSAZIONE = text(
    "SELECT id FROM conversation WHERE tenant_id = :t AND site_id = :s AND kind = :tipo AND operator_id = :op "
    "AND office_account_id IS NOT DISTINCT FROM CAST(:u AS uuid)"
)
_CREA = text(
    "INSERT INTO chat_message (id, tenant_id, site_id, conversation_id, author_account_id, author_side, body, client_message_id, device_id, "
    "written_at, sent_at, urgent, attachment_count) VALUES (:id, :t, :s, :c, :a, :lato, :testo, :cid, :d, :scritto, :ora, :urgente, :allegati)"
)


class _Dove(NamedTuple):
    sede: uuid.UUID
    tipo: Tipo
    operatore: uuid.UUID
    ufficio: uuid.UUID | None


def urgenza(r: Sequence[Any]) -> MesUrgenza | None:
    """Dalle colonne di `CAMPI_URGENZA`."""
    if r[0] is None:
        return None
    return MesUrgenza(
        id=r[0], state=r[1], version=r[2], opened_at=r[3], assigned_name=r[4], assigned_to_me=r[5] is True, claimed_at=r[6],
        resolved_at=r[7], outcome=r[8],
    )  # fmt: skip


def _conversazione(r: Any) -> MesConversazione:
    return MesConversazione(
        id=r[0], kind=r[1], operator_id=r[2], operator_name=r[3], last_sequence=r[4], unread_count=r[5],
        last_message=MesUltimo(author_side=r[6], author_name=r[7], preview=r[8], sent_at=r[9], attachment_count=r[14]),
        can_write=r[10], operator_here=r[11],
        on_shift=r[15] if r[10] and r[11] else None,
    )  # fmt: skip


def messaggio(r: Any) -> MesMessaggio:
    return MesMessaggio(
        id=r[0], sequence=r[1], author_side=r[2], author_name=r[3], mine=r[4], body=r[5], written_at=r[6], sent_at=r[7],
        client_message_id=r[8] if r[4] else None, urgent=urgenza(r[9:18]), attachments=file_comunicazioni.leggi(r[18], r[4]),
    )  # fmt: skip


async def _in_fila(conn: AsyncConnection, attore: identita.Attore) -> None:
    await conn.execute(_FILA, {"chiave": f"messaggi:{attore.tenant_id}:{attore.account_id}"})


async def _gia_inviato(
    conn: AsyncConnection,
    attore: identita.Attore,
    cliente: uuid.UUID,
    dove: _Dove,
    testo: str,
    allegati: list[uuid.UUID],
    urgente: bool = False,
) -> tuple[uuid.UUID, uuid.UUID] | None:
    """(messaggio, conversazione) di un invio gia arrivato."""
    valori = {"t": attore.tenant_id, "a": attore.account_id, "cid": cliente}
    r = (await conn.execute(_PER_CLIENTE, valori)).one_or_none()
    if r is None:
        return None
    if tuple(r)[2:] != (*dove, testo, urgente, allegati):
        raise MessaggioDuplicato(M_DUPLICATO, None, {dove.sede}, _chiave(dove.tipo))
    return r[0], r[1]


async def _scrivi(
    conn: AsyncConnection,
    attore: identita.Attore,
    lato: Lato,
    dove: _Dove,
    testo: str,
    cliente: uuid.UUID,
    istanti: tuple[datetime, datetime],
    dispositivo: uuid.UUID | None,
    file: list[uuid.UUID],
    urgente: bool = False,
) -> tuple[uuid.UUID, uuid.UUID]:
    t = attore.tenant_id
    chi = {"t": t, "s": dove.sede, "tipo": dove.tipo, "op": dove.operatore, "u": dove.ufficio}
    await conn.execute(_CREA_CONVERSAZIONE, chi)
    conversazione: uuid.UUID = (await conn.execute(_TROVA_CONVERSAZIONE, chi)).scalar_one()
    messaggio = uuid.uuid4()
    await conn.execute(
        _CREA,
        {
            "id": messaggio, "t": t, "s": dove.sede, "c": conversazione, "a": attore.account_id, "lato": lato, "testo": testo,
            "cid": cliente, "d": dispositivo, "scritto": istanti[0], "ora": istanti[1], "urgente": urgente,
            "allegati": len(file),
        },
    )  # fmt: skip
    await file_comunicazioni.collega(conn, t, "message_id", messaggio, file)
    return messaggio, conversazione


def _chiave(tipo: Tipo) -> str:
    return CH_CANALE if tipo == "sede" else CH_INDIVIDUALE


async def ricevi(
    conn: AsyncConnection,
    attore: identita.Attore,
    op: uuid.UUID,
    dispositivo: uuid.UUID,
    cliente: uuid.UUID,
    bersaglio: uuid.UUID,
    dati: Messaggio,
    scritto: datetime,
    ricevuta: datetime,
    revocato: str | None,
) -> Literal["applied", "duplicate"]:
    """Il messaggio di un operatore, dalla coda del telefono. Vale chi e adesso: se intanto ha cambiato sede, o la persona non c'e
    piu, il messaggio non parte e il telefono glielo dice. `revocato`: motivo del rifiuto di cio che era su un telefono revocato; uno gia
    arrivato si riconosce lo stesso."""
    if (dati.kind == "sede" and bersaglio != dati.site_id) or (dati.urgent and dati.kind != "sede"):
        raise account.RichiestaNonValida("comando_non_valido", None, None, CH_CANALE)
    dove = _Dove(dati.site_id, dati.kind, op, None if dati.kind == "sede" else bersaglio)
    chiave = _chiave(dati.kind)
    await _in_fila(conn, attore)
    if await _gia_inviato(conn, attore, cliente, dove, dati.body, dati.attachments, dati.urgent) is not None:
        return "duplicate"
    if revocato is not None:
        raise account.ConflittoRisorsa(revocato, None, attore.site_ids, chiave)
    if dati.site_id not in attore.site_ids:
        raise account.NonTrovato(M_CONVERSAZIONE, None, None, chiave)
    if not permessi.consentito(attore, chiave, dati.site_id):
        raise account.NonConsentito("permesso_negato", None, {dati.site_id}, chiave)
    if dati.urgent and not permessi.consentito(attore, CH_URGENTE, dati.site_id):
        raise account.NonConsentito("permesso_negato", None, {dati.site_id}, CH_URGENTE)
    if dove.ufficio is not None:
        valori = {
            "t": attore.tenant_id,
            "s": dove.sede,
            "op": op,
            "u": dove.ufficio,
            "chiave": CH_INDIVIDUALE,
        }
        r = (await conn.execute(_PERSONA, valori)).one_or_none()
        if r is None or not (r[2] or (r[1] and r[0] == identita.AMMINISTRATIVO)):
            raise account.NonTrovato(M_DESTINATARIO, None, {dove.sede}, chiave)
        if not r[1]:
            raise DestinatarioNonAttivo(M_NON_ATTIVO, None, {dove.sede}, chiave)
    file = await file_comunicazioni.risolvi(conn, attore, dove.sede, dati.attachments)
    istanti = (min(scritto.astimezone(UTC), ricevuta), ricevuta)
    await _scrivi(
        conn, attore, "operatore", dove, dati.body, cliente, istanti, dispositivo, file, dati.urgent
    )
    return "applied"


async def recenti(
    conn: AsyncConnection, filtro: dict[str, Any], ora: datetime, quante: int
) -> tuple[list[MesConversazione], int, int]:
    """Le prime conversazioni della sede (quelle da leggere, poi le piu recenti), i messaggi da leggere e in quante sono."""
    valori = {
        **filtro,
        "ora": ora,
        "da": ora - DA_LEGGERE_ENTRO,
        "anteprima": ANTEPRIMA,
        "lim": quante,
        "solo": None,
    }
    righe = (await conn.execute(_UFFICIO, valori)).all()
    return (
        [_conversazione(r) for r in righe],
        int(righe[0][12]) if righe else 0,
        int(righe[0][13]) if righe else 0,
    )


class ServizioMessaggi:
    def __init__(self, servizio: visite.ServizioVisite) -> None:
        self.visite, self.orologio = servizio, servizio.orologio

    async def _pagina(
        self, conn: AsyncConnection, attore: identita.Attore, conversazione: uuid.UUID, prima: int | None
    ) -> MesPagina:
        valori = {
            "t": attore.tenant_id, "a": attore.account_id, "i": conversazione, "prima": prima, "lim": PAGINA + 1,
        }  # fmt: skip
        righe: Sequence[Any] = (await conn.execute(_PAGINA, valori)).all()
        return MesPagina(items=[messaggio(r) for r in reversed(righe[:PAGINA])], has_more=len(righe) > PAGINA)

    async def _segna(
        self, conn: AsyncConnection, attore: identita.Attore, conversazione: uuid.UUID, dati: MesLetto
    ) -> None:
        valori = {
            "t": attore.tenant_id, "a": attore.account_id, "i": conversazione, "fino": dati.last_seen_sequence,
        }  # fmt: skip
        await conn.execute(_LETTO, valori)

    # --- hub -------------------------------------------------------------------------------------------------------

    @staticmethod
    def filtro(attore: identita.Attore, s: uuid.UUID) -> dict[str, Any]:
        """Che cosa puo vedere in quella sede; 403 se niente."""
        canale, individuale = (permessi.consentito(attore, k, s) for k in (CH_CANALE, CH_INDIVIDUALE))
        if not canale and not individuale:
            raise account.NonConsentito("permesso_negato", None, {s}, CH_CANALE)
        return {
            "t": attore.tenant_id, "a": attore.account_id, "s": s, "canale": canale, "individuale": individuale,
        }  # fmt: skip

    async def _della_sede(
        self, conn: AsyncConnection, attore: identita.Attore, s: uuid.UUID, conversazione: uuid.UUID
    ) -> None:
        valori = {**self.filtro(attore, s), "i": conversazione}
        if (await conn.execute(_CONVERSAZIONE_UFFICIO, valori)).first() is None:
            raise account.NonTrovato(M_CONVERSAZIONE, None, {s}, CH_CANALE)

    async def elenco(self, sede: sedi.SedeAttiva, operatore: uuid.UUID | None = None) -> MesElenco:
        async with self.visite.scrittura(sede.sessione, A_ELENCO) as conn:
            ora = self.orologio()
            attore = await sedi.verifica_in(conn, sede, ora)
            valori = {**self.filtro(attore, sede.site_id), "ora": ora}
            altri = {"da": ora - DA_LEGGERE_ENTRO, "anteprima": ANTEPRIMA, "lim": LIMITE_CONVERSAZIONI + 1}
            righe = (await conn.execute(_UFFICIO, {**valori, **altri, "solo": operatore})).all()
            operatori = (await conn.execute(_OPERATORI, valori)).all()
        return MesElenco(
            items=[
                _conversazione(r)
                for r in sorted(righe[:LIMITE_CONVERSAZIONI], key=lambda r: r[9], reverse=True)
            ],
            truncated=len(righe) > LIMITE_CONVERSAZIONI,
            unread_count=int(righe[0][12]) if righe else 0,
            operators=[
                MesOperatore(
                    operator_id=r[0], operator_name=r[1], reads_site=r[2], reads_direct=r[3], operator_here=r[4],
                    on_shift=r[5] if r[4] and (r[2] or r[3]) else None,
                )
                for r in operatori
            ],
            can_write_site=valori["canale"],
            can_write_direct=valori["individuale"],
            can_attach=permessi.consentito(attore, file_comunicazioni.CH_ALLEGATI, sede.site_id),
            as_of=ora,
        )  # fmt: skip

    async def leggi(self, sede: sedi.SedeAttiva, conversazione: uuid.UUID, prima: int | None) -> MesPagina:
        async with self.visite.scrittura(sede.sessione, A_LEGGI) as conn:
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            await self._della_sede(conn, attore, sede.site_id, conversazione)
            return await self._pagina(conn, attore, conversazione, prima)

    async def letto(
        self,
        sede: sedi.SedeAttiva,
        conversazione: uuid.UUID,
        dati: MesLetto,
        verifica: Callable[[AsyncConnection], Awaitable[identita.Attore]],
    ) -> None:
        async with self.visite.scrittura(sede.sessione, A_LETTO) as conn:
            attore = await verifica(conn)
            await self._della_sede(conn, attore, sede.site_id, conversazione)
            await self._segna(conn, attore, conversazione, dati)

    async def invia(
        self,
        sede: sedi.SedeAttiva,
        dati: MesInvia,
        verifica: Callable[[AsyncConnection], Awaitable[identita.Attore]],
    ) -> MesInviato:
        s, chiave = sede.site_id, _chiave(dati.kind)
        async with self.visite.scrittura(sede.sessione, A_SCRIVI) as conn:
            attore = await verifica(conn)
            filtro = self.filtro(attore, s)
            if not permessi.consentito(attore, chiave, s):
                raise account.NonConsentito("permesso_negato", None, {s}, chiave)
            dove = _Dove(s, dati.kind, dati.operator_id, None if dati.kind == "sede" else attore.account_id)
            await _in_fila(conn, attore)
            fatto = await _gia_inviato(
                conn, attore, dati.client_message_id, dove, dati.body, dati.attachments
            )
            if fatto is None:
                ora = self.orologio()
                r = (
                    await conn.execute(
                        _DESTINATARIO,
                        {**filtro, "op": dati.operator_id, "ora": ora, "sede": dati.kind == "sede"},
                    )
                ).one_or_none()
                if r is None or not (r[1] or r[2]):  # inesistente, o mai stato di questa sede
                    raise account.NonTrovato(M_DESTINATARIO, None, {s}, chiave)
                if not (r[0] and r[1]):
                    raise DestinatarioNonAttivo(M_NON_ATTIVO, None, {s}, chiave)
                file = await file_comunicazioni.risolvi(conn, attore, s, dati.attachments)
                fatto = await _scrivi(
                    conn, attore, "ufficio", dove, dati.body, dati.client_message_id, (ora, ora), None, file
                )
            valori = {"t": attore.tenant_id, "a": attore.account_id, "m": fatto[0]}
            return MesInviato(
                conversation_id=fatto[1], message=messaggio((await conn.execute(_UNO, valori)).one())
            )

    # --- app -------------------------------------------------------------------------------------------------------

    async def _io(
        self, conn: AsyncConnection, sessione: Sessione
    ) -> tuple[identita.Attore, dict[str, Any] | None]:
        """L'operatore e che cosa puo vedere nella sede di adesso; None: nessun operatore collegato."""
        attore, op = await self.visite.operatore_m(conn, sessione, CH_CANALE)
        canale, individuale = (permessi.sedi_abilitate(attore, k) for k in (CH_CANALE, CH_INDIVIDUALE))
        ammesse = sorted(canale | individuale, key=str)
        if not ammesse:
            raise account.NonConsentito("permesso_negato", None, attore.site_ids, CH_CANALE)
        if op is None:
            return attore, None
        s = ammesse[0]  # un operatore collegato lavora in una sede sola per volta
        return attore, {
            "t": attore.tenant_id, "a": attore.account_id, "op": op, "s": s, "canale": s in canale, "individuale": s in individuale,
            "urgente": s in canale and permessi.consentito(attore, CH_URGENTE, s),
        }  # fmt: skip

    async def _mia(self, conn: AsyncConnection, sessione: Sessione, i: uuid.UUID) -> identita.Attore:
        attore, valori = await self._io(conn, sessione)
        if valori is None or (await conn.execute(_CONVERSAZIONE_MIA, {**valori, "i": i})).first() is None:
            raise account.NonTrovato(M_CONVERSAZIONE, None, None, CH_CANALE)
        return attore

    async def mie(self, sessione: Sessione) -> MesMie:
        async with self.visite.scrittura(sessione, A_MIE) as conn:
            attore, valori = await self._io(conn, sessione)
            ora = self.orologio()
            if valori is None:
                return MesMie(
                    site=None,
                    site_channel=False,
                    can_mark_urgent=False,
                    can_attach=False,
                    items=[],
                    people=[],
                    unread_count=0,
                    as_of=ora,
                )
            valori |= {
                "chiave": CH_INDIVIDUALE,
                "anteprima": ANTEPRIMA,
                "lim": LIMITE_CONVERSAZIONI,
                "recenti": URGENZE_RECENTI,
            }
            nome, fuso = (await conn.execute(SEDE, valori)).one()
            righe = (await conn.execute(_MIE, valori)).all()
            persone = (await conn.execute(_PERSONE, valori)).all() if valori["individuale"] else []
            urgenze: dict[uuid.UUID, list[MesMiaUrgenza]] = defaultdict(list)
            for conversazione, messaggio, *campi in await conn.execute(_MIE_URGENZE, valori):
                caso = urgenza(campi)
                if caso is not None:
                    urgenze[conversazione].append(MesMiaUrgenza(message_id=messaggio, **caso.model_dump()))
        return MesMie(
            site=MesCanale(site_id=valori["s"], site_name=nome, timezone=fuso),
            site_channel=valori["canale"],
            can_mark_urgent=valori["urgente"],
            can_attach=permessi.consentito(attore, file_comunicazioni.CH_ALLEGATI, valori["s"]),
            items=[
                MesMia(
                    id=r[0], kind=r[1], site_id=r[2], office_account_id=r[3], office_name=r[4], last_sequence=r[5], read_sequence=r[6],
                    unread_count=r[7], last_message=MesUltimo(author_side=r[8], author_name=r[9], preview=r[10], sent_at=r[11], attachment_count=r[13]),
                    can_write=r[12], urgent_cases=urgenze[r[0]],
                )
                for r in righe
            ],
            people=[MesPersona(account_id=r[0], name=r[1]) for r in persone],
            unread_count=sum(r[7] for r in righe),
            as_of=ora,
        )  # fmt: skip

    async def mia(self, sessione: Sessione, conversazione: uuid.UUID, prima: int | None) -> MesPagina:
        async with self.visite.scrittura(sessione, A_LEGGI) as conn:
            attore = await self._mia(conn, sessione, conversazione)
            return await self._pagina(conn, attore, conversazione, prima)

    async def mia_letta(self, sessione: Sessione, conversazione: uuid.UUID, dati: MesLetto) -> None:
        async with self.visite.scrittura(sessione, A_LETTO) as conn:
            attore = await self._mia(conn, sessione, conversazione)
            await self._segna(conn, attore, conversazione, dati)
