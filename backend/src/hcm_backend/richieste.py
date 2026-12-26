"""Richieste di prestazione e occorrenze da pianificare (W-REQ-006, W-REQ-003, W-REQ-008, W-REQ-004, W-REQ-002,
W-HUB-033, W-HUB-025, W-HUB-026; REQ-REQ-002/003/004/006/008, REQ-HUB-025/026/033; CA-REQ-002-01,
CA-REQ-003-01, CA-REQ-004-01, CA-REQ-006-01, CA-REQ-008-01, CA-HUB-025-01; HCM-04 PER-021/PER-022; HCM-07 §6
DAT-009 e migrazione 0046; HCM-08 API-011; DEC-91, DEC-92, DEC-93).

Rotte `S` (`/tenants/{t}/sites/{s}/requests...`): guardia di sede (ambito 404 uniforme, contesto 409, Operatore
403 PRIMA di leggere qualunque riga). La sede della richiesta e SOLO quella del percorso (i corpi rifiutano
ogni campo non previsto: nessun `site_id`). Nessuna rotta `/me/` o di azienda crea richieste (BR-REQ-001,
HUB-033): l'origine e sempre amministrativa.

Regole:
- Permesso: `operativo.richieste.creare` (PER-022: D `A*`, A `S`, O `-`) sulla sede, deny compreso, per OGNI rotta
  anche in lettura (DEC-93). Il nome del paziente (`patient_display`) compare solo a chi ha anche
  `operativo.paziente.anagrafica` (PER-021) e solo se il paziente e ancora visibile nella sede.
- Visibilita: una richiesta di un'altra sede o azienda e per l'attore come una inesistente: 404 uniforme
  (`richiesta_non_disponibile`). Il paziente della richiesta deve essere visibile nella sede (DEC-89), altrimenti
  404 `paziente_non_disponibile`. Cursori = id di una richiesta della sede stessa: mai dati personali.
- Flusso (DEC-93): `POST` crea in `bozza`; `PATCH` (If-Match) cambia priorita e scadenza e porta `bozza` ->
  `da_pianificare`, generando le occorrenze (stessa transazione). Nessuna occorrenza e confermata: nessuna visita
  esiste in questa ondata e nessuna rotta di questo modulo tocca `operator_commitment` o `vehicle_commitment`
  (DEC-92: un'urgenza non sposta mai le confermate).
- Idempotenza (HUB-025, API): `Idempotency-Key` (UUID) obbligatoria sulla creazione. Ricevuta per azienda,
  account e operazione con l'impronta SHA-256 del corpo canonico piu la sede. Stessa chiave e stesso corpo: la
  richiesta originale (stessa risorsa, mai una seconda); corpo diverso: 409 `chiave_riutilizzata`; due invii
  concorrenti si serializzano sull'indice unico. Un invio che fallisce non consuma la chiave.
- Duplicati funzionali (stesso paziente, prestazione e data nella sede): `duplicate-check` e un AVVISO, mai un
  vincolo ne un rifiuto; restituisce solo id e date, al piu 50.
- Catalogo: la prestazione e la sua revisione corrente si leggono, mai si scrivono. Posti e dotazioni
  aggiuntivi sono della singola riga (`origin` aggiuntivo).

Dati personali: il paziente e un id. Audit con codici fissi e UUID, `request_event` e storico operativo con
codici e UUID (`aggregate_type = richiesta`), messaggi d'errore con soli codici fissi.
"""

# ruff: noqa: E501 (testo lungo: docstring e SQL su righe intere)
from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, permessi, ricorrenze, scadenze, storico, visite
from hcm_backend.realtime import Sessione

CH_RICHIESTE = "operativo.richieste.creare"  # PER-022 (D `A*`, A `S`, O `-`)
CH_PAZIENTE = "operativo.paziente.anagrafica"  # PER-021
CH_CALENDARIO = "operativo.calendario.consultare"  # PER-028
A_ELENCO = "richieste.elenco"
A_CREA = "richieste.crea"
A_DETTAGLIO = "richieste.dettaglio"
A_MODIFICA = "richieste.modifica"
A_OCCORRENZE = "richieste.occorrenze"
A_DUPLICATI = "richieste.controllo_duplicati"
TIPO = "service_request"
TIPO_STORICO = "richiesta"
OPERAZIONE_CREA = "richiesta_crea"

M_NON_TROVATA = "richiesta_non_disponibile"
M_PAZIENTE = "paziente_non_disponibile"
M_STATO = "stato_cambiato"
M_CHIAVE = "chiave_riutilizzata"

LIMITE_PAGINA = 100  # PROVVISORIO (DEC-93)
LIMITE_DUPLICATI = 50  # PROVVISORIO (DEC-93)
LIMITE_RIGHE = 20
LIMITE_ALTRE_RIGHE = 500  # PROVVISORIO (DEC-93): righe altrui lette dal controllo duplicati
LIMITE_DURATA_S = 86400  # PROVVISORIO (DEC-93)
LIMITE_OCCORRENZE_RICHIESTA = 400  # PROVVISORIO (DEC-93): occorrenze totali di una richiesta
LIMITE_POSTI_RICHIESTA = 2000  # PROVVISORIO (DEC-93): occorrenze x posti totali di una richiesta
LIMITE_POSTI_OCCORRENZA = 100  # = CHECK su `occurrence_role_slot.slot_no`
M_OLTRE_LIMITE = "richiesta_oltre_limite"
Priorita = Literal["ordinaria", "urgente"]
StatoRichiesta = Literal["bozza", "da_pianificare", "parzialmente_pianificata", "pianificata", "annullata"]
StatoOccorrenza = Literal["da_pianificare", "non_pianificabile", "confermata", "annullata"]
Modo = Literal["inizio", "servizio"]
_ORA = re.compile(r"^(?:([01][0-9]|2[0-3]):([0-5][0-9])|(24):(00))$")
_CHIAVE = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


class ChiaveRiutilizzata(account.ErroreAccount):
    """409: la stessa `Idempotency-Key` con un corpo diverso."""

    status = 409
    voce = ("chiave_riutilizzata", "Chiave di idempotenza gia usata con un corpo diverso")


class TrasferimentoInAttesa(account.ConflittoRisorsa):
    """La richiesta e arrivata da un'altra sede e nessuno l'ha ancora presa in carico (DEC-108)."""

    voce = ("trasferimento_in_attesa", "La richiesta trasferita va prima presa in carico")


class RichiestaConDate(account.RichiestaNonValida):
    """422 con le DATE interessate (ISO): mai altri valori ricevuti."""

    def __init__(
        self,
        motivo: str,
        sedi: set[uuid.UUID],
        date_interessate: Sequence[date],
        campo: str = "lines",
    ) -> None:
        super().__init__(motivo, None, sedi, CH_RICHIESTE, campo)
        self.date_interessate = [d.isoformat() for d in date_interessate][:50]


def chiave_idempotenza(valore: str | None) -> uuid.UUID:
    """`Idempotency-Key`: UUID in forma canonica. Assente o illeggibile: 428 (nessuna negazione da registrare)."""
    pulito = (valore or "").strip()
    if not _CHIAVE.fullmatch(pulito):
        raise account.PrecondizioneRichiesta
    return uuid.UUID(pulito)


def _minuti(valore: str, *, fine: bool) -> int:
    m = _ORA.fullmatch(valore)
    if m is None:
        raise ValueError("orario non valido")
    if m.group(3):
        if not fine:
            raise ValueError("24:00 solo come fine")
        return ricorrenze.MINUTI_GIORNO
    minuti = int(m.group(1)) * 60 + int(m.group(2))
    if minuti % ricorrenze.GRIGLIA_MINUTI:
        raise ValueError("fuori dalla griglia di 15 minuti")
    return minuti


def _ora(minuti: int) -> str:
    return f"{minuti // 60:02d}:{minuti % 60:02d}"


# --- Contratti ---------------------------------------------------------------------------------------


class Finestra(BaseModel):
    """Finestra oraria LOCALE della sede, sulla griglia di 15 minuti, entro la giornata (`24:00` solo come
    fine). `mode`: `inizio` (l'arrivo cade nella finestra) o `servizio` (tutta la prestazione sta dentro)."""

    model_config = ConfigDict(extra="forbid")

    start: str
    end: str
    mode: Modo

    @model_validator(mode="after")
    def _valida(self) -> Finestra:
        if _minuti(self.start, fine=False) >= _minuti(self.end, fine=True):
            raise ValueError("la fine deve seguire l'inizio")
        return self


class Ricorrenza(BaseModel):
    """Giorni della settimana fissi (ISO 1=lunedi..7=domenica) da `start_date`, con UNA e una sola tra
    `end_date` e `occurrence_count` (DEC-91). Tetti provvisori: 366 giorni e 200 occorrenze (rifiuto)."""

    model_config = ConfigDict(extra="forbid")

    weekdays: list[int] = Field(min_length=1, max_length=7)
    start_date: date
    end_date: date | None = None
    occurrence_count: int | None = Field(default=None, ge=1, le=ricorrenze.MAX_OCCORRENZE)

    @field_validator("weekdays")
    @classmethod
    def _giorni(cls, v: list[int]) -> list[int]:
        if any(g < 1 or g > 7 for g in v) or len(set(v)) != len(v):
            raise ValueError("giorni non validi")
        return sorted(v)

    @model_validator(mode="after")
    def _fine(self) -> Ricorrenza:
        if (self.end_date is None) == (self.occurrence_count is None):
            raise ValueError("serve una e una sola tra data di fine e numero di occorrenze")
        return self


class PostoAggiuntivo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    qualification_id: uuid.UUID
    count: int = Field(default=1, ge=1, le=10)


class DotazioneAggiuntiva(BaseModel):
    model_config = ConfigDict(extra="forbid")

    equipment_type_id: uuid.UUID


class NuovaRiga(BaseModel):
    """Una prestazione: UNA data (`requested_date`) oppure una `recurrence`. `authorized_duration_s` facoltativa
    (default: durata della revisione corrente del catalogo), mai arrotondata. Extra solo di questa riga: il
    catalogo non cambia."""

    model_config = ConfigDict(extra="forbid")

    service_id: uuid.UUID
    authorized_duration_s: int | None = Field(default=None, ge=1, le=LIMITE_DURATA_S)
    requested_date: date | None = None
    recurrence: Ricorrenza | None = None
    window: Finestra
    extra_roles: list[PostoAggiuntivo] = Field(default_factory=list, max_length=10)
    extra_equipment: list[DotazioneAggiuntiva] = Field(default_factory=list, max_length=10)

    @model_validator(mode="after")
    def _singola_o_ricorrente(self) -> NuovaRiga:
        if (self.requested_date is None) == (self.recurrence is None):
            raise ValueError("serve una e una sola tra data e ricorrenza")
        if len({p.qualification_id for p in self.extra_roles}) != len(self.extra_roles) or len(
            {d.equipment_type_id for d in self.extra_equipment}
        ) != len(self.extra_equipment):
            raise ValueError("extra ripetuti")
        self.extra_roles.sort(key=lambda p: str(p.qualification_id))  # forma canonica (impronta stabile)
        self.extra_equipment.sort(key=lambda d: str(d.equipment_type_id))
        return self


def _con_fuso(v: datetime | None) -> datetime | None:
    if v is not None and v.tzinfo is None:
        raise ValueError("serve il fuso orario")
    return v


class CreaRichiesta(BaseModel):
    """Corpo di `POST S/requests`. La sede arriva SOLO dal percorso (nessun `site_id`)."""

    model_config = ConfigDict(extra="forbid")

    patient_id: uuid.UUID
    priority: Priorita = "ordinaria"
    deadline: datetime | None = None
    lines: list[NuovaRiga] = Field(min_length=1, max_length=LIMITE_RIGHE)

    _fuso = field_validator("deadline")(_con_fuso)


class ModificaRichiesta(BaseModel):
    """`PATCH`: priorita, scadenza (`null` la toglie) e/o il passaggio `bozza` -> `da_pianificare`."""

    model_config = ConfigDict(extra="forbid")

    priority: Priorita | None = None
    deadline: datetime | None = None
    state: Literal["da_pianificare"] | None = None

    _fuso = field_validator("deadline")(_con_fuso)

    @model_validator(mode="after")
    def _almeno_uno(self) -> ModificaRichiesta:
        if not self.model_fields_set:
            raise ValueError("nessun campo da modificare")
        for campo in ("priority", "state"):
            if campo in self.model_fields_set and getattr(self, campo) is None:
                raise ValueError("valore nullo non ammesso")
        return self


class RicorrenzaUscita(BaseModel):
    """Revisione CORRENTE della regola. `ended_from`: dal quel giorno la serie e terminata (DEC-107)."""

    id: uuid.UUID
    ended_from: date | None
    weekdays: list[int]
    start_date: date
    end_date: date | None
    occurrence_count: int | None


class PostoUscita(BaseModel):
    qualification_id: uuid.UUID
    count: int


class RigaUscita(BaseModel):
    line_no: int
    kind: Literal["singola", "ricorrente"]
    requested_date: date | None
    service_id: uuid.UUID
    service_revision_id: uuid.UUID
    service_name: str
    authorized_duration_s: int
    window: Finestra
    recurrence: RicorrenzaUscita | None
    extra_roles: list[PostoUscita]
    extra_equipment: list[DotazioneAggiuntiva]
    occurrences: int


class RichiestaRiga(BaseModel):
    id: uuid.UUID
    patient_id: uuid.UUID
    patient_display: str | None = Field(
        default=None, description="Cognome e nome: solo con PER-021 e paziente visibile nella sede."
    )
    priority: Priorita
    intake_at: datetime
    deadline: datetime | None
    state: StatoRichiesta
    version: int
    lines_count: int
    pending_transfer_id: uuid.UUID | None = Field(
        default=None, description="Trasferimento da prendere in carico: fino ad allora non si pianifica."
    )


class RichiestaDettaglio(RichiestaRiga):
    created_at: datetime
    lines: list[RigaUscita]


class ElencoRichiesteServizio(BaseModel):
    items: list[RichiestaRiga]
    next_cursor: uuid.UUID | None
    as_of: datetime


class PostoOccorrenza(BaseModel):
    slot_no: int
    qualification_id: uuid.UUID
    origin: Literal["catalogo", "aggiuntivo"]


class DotazioneOccorrenza(BaseModel):
    equipment_type_id: uuid.UUID
    slot_no: int | None
    origin: Literal["catalogo", "aggiuntivo"]


class VisitaOccorrenza(BaseModel):
    """Visita confermata: l'accordo resta tale anche quando la fattibilita di adesso cambia."""

    visit_id: uuid.UUID
    agreed_start: datetime | None
    feasibility_state: Literal["fattibile", "non_fattibile", "da_verificare"]
    reason_codes: list[str]
    evaluated_at: datetime | None
    address_changed: bool
    version: int = Field(description="`If-Match` dell'annullamento della visita.")


class Annullamento(BaseModel):
    """Perche e quando un'occorrenza (con la sua visita, se c'era) e stata annullata."""

    reason_code: str
    scope: Literal["singola", "termine", "modifica"]
    cancelled_at: datetime
    visit_id: uuid.UUID | None


class OccorrenzaUscita(BaseModel):
    id: uuid.UUID
    line_no: int
    occurrence_key: str
    intended_date: date
    window_start: datetime
    window_end: datetime
    planning_state: StatoOccorrenza
    pending_reasons: list[str] = Field(
        default_factory=list, description="Codici dell'ultimo riesame, se ancora da confermare."
    )
    deadline_at: datetime | None = Field(
        default=None, description="Prima fra fine finestra e scadenza della richiesta; nulla se confermata."
    )
    deadline_state: scadenze.StatoScadenza | None = None
    last_reviewed_at: datetime | None = None
    visit: VisitaOccorrenza | None = Field(
        default=None, description="Solo se confermata e con PER-028 sulla sede."
    )
    version: int = Field(description="`If-Match` dell'annullamento di un'occorrenza non confermata.")
    cancellation: Annullamento | None = None
    role_slots: list[PostoOccorrenza]
    equipment: list[DotazioneOccorrenza]


class ElencoOccorrenze(BaseModel):
    items: list[OccorrenzaUscita]
    next_cursor: uuid.UUID | None


class DuplicatoTrovato(BaseModel):
    request_id: uuid.UUID
    line_no: int
    date: date


class EsitoDuplicati(BaseModel):
    """AVVISO non bloccante: solo id e date. `truncated` se oltre il limite."""

    duplicates: list[DuplicatoTrovato]
    truncated: bool


def impronta(sede: uuid.UUID, dati: CreaRichiesta) -> str:
    """SHA-256 (esadecimale) del corpo CANONICO (chiavi ordinate, valori normalizzati, istanti in UTC) piu la sede."""
    corpo = dati.model_dump(mode="json", exclude_none=False)
    if dati.deadline is not None:
        corpo["deadline"] = dati.deadline.astimezone(UTC).isoformat()
    canonico = json.dumps(
        {"site": str(sede), "body": corpo}, sort_keys=True, separators=(",", ":"), ensure_ascii=True
    )
    return hashlib.sha256(canonico.encode()).hexdigest()


# --- SQL ---------------------------------------------------------------------------------------------

_COLONNE = "r.id, r.patient_id, r.priority, r.intake_at, r.deadline, r.state, r.version, r.created_at"
_NOME_PAZIENTE = (
    "(SELECT p.last_name || ' ' || p.first_name FROM patient p WHERE p.tenant_id = r.tenant_id "
    "AND p.id = r.patient_id AND :vedi AND EXISTS (SELECT 1 FROM patient_site_access a "
    "WHERE a.tenant_id = r.tenant_id AND a.patient_id = p.id AND a.site_id = r.site_id "
    "AND a.revoked_at IS NULL))"
)
_N_RIGHE = "(SELECT count(*) FROM request_line l WHERE l.tenant_id = r.tenant_id AND l.request_id = r.id)"
_TRASFERIMENTO = (
    "(SELECT x.id FROM request_transfer x WHERE x.tenant_id = r.tenant_id AND x.request_id = r.id "
    "AND x.state = 'in_attesa')"
)
_PER_ID = text(
    f"SELECT {_COLONNE}, {_NOME_PAZIENTE}, {_N_RIGHE}, {_TRASFERIMENTO} FROM service_request r "  # noqa: S608
    "WHERE r.tenant_id = :t AND r.site_id = :s AND r.id = :i"
)
_PER_ID_BLOCCO = text(
    f"SELECT {_COLONNE}, NULL, 0, {_TRASFERIMENTO} FROM service_request r "  # noqa: S608
    "WHERE r.tenant_id = :t AND r.site_id = :s AND r.id = :i FOR UPDATE OF r"
)
_ELENCO = (
    f"SELECT {_COLONNE}, {_NOME_PAZIENTE}, {_N_RIGHE}, {_TRASFERIMENTO} FROM service_request r "  # noqa: S608
    "WHERE r.tenant_id = :t AND r.site_id = :s "
    "AND (CAST(:cursore AS uuid) IS NULL OR (r.intake_at, r.id) < (SELECT c.intake_at, c.id "
    "FROM service_request c WHERE c.tenant_id = :t AND c.site_id = :s AND c.id = CAST(:cursore AS uuid))) "
    "AND (CAST(:stato AS text) IS NULL OR r.state = CAST(:stato AS text)) "
    "AND (CAST(:priorita AS text) IS NULL OR r.priority = CAST(:priorita AS text)) "
    "AND (CAST(:paziente AS uuid) IS NULL OR r.patient_id = CAST(:paziente AS uuid)) "
    "ORDER BY r.intake_at DESC, r.id DESC LIMIT :limite"
)
_RIGHE = text(
    "SELECT l.id, l.line_no, l.kind, l.requested_date, l.service_id, l.service_revision_id, c.name, "
    "l.authorized_duration_s, COALESCE(v.window_start_min, l.window_start_min), "
    "COALESCE(v.window_end_min, l.window_end_min), l.window_mode, "
    "v.weekdays, v.start_date, v.end_date, v.occurrence_count, "
    "(SELECT count(*) FROM occurrence o WHERE o.tenant_id = l.tenant_id AND o.request_line_id = l.id "
    "AND o.planning_state <> 'annullata'), u.id, w.from_date "
    "FROM request_line l JOIN service_catalog c ON c.tenant_id = l.tenant_id AND c.id = l.service_id "
    "LEFT JOIN recurrence_rule u ON u.tenant_id = l.tenant_id AND u.request_line_id = l.id "
    "LEFT JOIN recurrence_revision v ON v.tenant_id = u.tenant_id AND v.id = u.current_revision_id "
    "LEFT JOIN recurrence_termination w ON w.tenant_id = u.tenant_id AND w.rule_id = u.id "
    "WHERE l.tenant_id = :t AND l.request_id = :r ORDER BY l.line_no"
)
_EXTRA = text(
    "SELECT e.request_line_id, e.extra_kind, e.qualification_id, e.equipment_type_id, e.count "
    "FROM request_line_extra e JOIN request_line l ON l.tenant_id = e.tenant_id AND l.id = e.request_line_id "
    "WHERE e.tenant_id = :t AND l.request_id = :r ORDER BY e.qualification_id, e.equipment_type_id"
)
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_PAZIENTE_VISIBILE = text(
    "SELECT 1 FROM patient_site_access a WHERE a.tenant_id = :t AND a.patient_id = :p AND a.site_id = :s "
    "AND a.revoked_at IS NULL FOR SHARE OF a"
)
_SERVIZI = text(
    "SELECT s.id, s.name, s.active, s.current_revision_id, r.duration_s FROM service_catalog s "
    "LEFT JOIN service_revision r ON r.tenant_id = s.tenant_id AND r.id = s.current_revision_id "
    "WHERE s.tenant_id = :t AND s.id = ANY(:ids)"
)
_QUALIFICHE_ATTIVE = text("SELECT id FROM qualification WHERE tenant_id = :t AND id = ANY(:ids) AND active")
_DOTAZIONI_ATTIVE = text("SELECT id FROM equipment_type WHERE tenant_id = :t AND id = ANY(:ids) AND active")
_RUOLI_CATALOGO = text(
    "SELECT rr.id, rr.qualification_id, rr.count FROM service_role_requirement rr "
    "JOIN qualification q ON q.tenant_id = rr.tenant_id AND q.id = rr.qualification_id "
    "WHERE rr.tenant_id = :t AND rr.service_revision_id = :v ORDER BY lower(q.code), rr.id"
)
_DOTAZIONI_CATALOGO = text(
    "SELECT equipment_type_id, role_requirement_id FROM service_equipment_requirement "
    "WHERE tenant_id = :t AND service_revision_id = :v ORDER BY id"
)
_RICEVUTA = text(
    "INSERT INTO request_command_receipt (tenant_id, account_id, operation, idempotency_key, body_hash, "
    "site_id, request_id) VALUES (:t, :a, :op, :k, :h, :s, :r) "
    "ON CONFLICT (tenant_id, account_id, operation, idempotency_key) DO NOTHING RETURNING id"
)
_RICEVUTA_ESISTENTE = text(
    "SELECT body_hash, request_id FROM request_command_receipt "
    "WHERE tenant_id = :t AND account_id = :a AND operation = :op AND idempotency_key = :k"
)
_INSERISCI_RICHIESTA = text(
    "INSERT INTO service_request (id, tenant_id, site_id, patient_id, priority, deadline, state, created_by) "
    "VALUES (:i, :t, :s, :p, :priorita, :scadenza, 'bozza', :by)"
)
_INSERISCI_RIGA = text(
    "INSERT INTO request_line (tenant_id, request_id, line_no, kind, requested_date, service_id, "
    "service_revision_id, authorized_duration_s, window_start_min, window_end_min, window_mode) "
    "VALUES (:t, :r, :n, :kind, :data, :svc, :rev, :durata, :da, :a, :modo) RETURNING id"
)
_INSERISCI_EXTRA = text(
    "INSERT INTO request_line_extra (tenant_id, request_line_id, extra_kind, qualification_id, "
    "equipment_type_id, count) VALUES (:t, :l, :tipo, :q, :e, :n)"
)
_INSERISCI_REGOLA = text(
    "INSERT INTO recurrence_rule (tenant_id, request_line_id) VALUES (:t, :l) RETURNING id"
)
_INSERISCI_REVISIONE = text(
    "INSERT INTO recurrence_revision (tenant_id, rule_id, revision_no, weekdays, start_date, end_date, "
    "occurrence_count) VALUES (:t, :u, 1, CAST(:giorni AS smallint[]), :inizio, :fine, :n) RETURNING id"
)
_IMPOSTA_REVISIONE = text(
    "UPDATE recurrence_rule SET current_revision_id = :v WHERE tenant_id = :t AND id = :u"
)
_AGGIORNA = text(
    "UPDATE service_request SET priority = :priorita, deadline = :scadenza, state = :stato "
    "WHERE tenant_id = :t AND id = :i"
)
_RIGHE_DA_GENERARE = text(
    "SELECT l.id, l.kind, l.requested_date, l.service_revision_id, l.authorized_duration_s, "
    "l.window_start_min, l.window_end_min, l.window_mode, v.id, v.revision_no, v.weekdays, v.start_date, "
    "v.end_date, v.occurrence_count FROM request_line l "
    "LEFT JOIN recurrence_rule u ON u.tenant_id = l.tenant_id AND u.request_line_id = l.id "
    "LEFT JOIN recurrence_revision v ON v.tenant_id = u.tenant_id AND v.id = u.current_revision_id "
    "WHERE l.tenant_id = :t AND l.request_id = :r ORDER BY l.line_no"
)
_EXTRA_RIGA = text(
    "SELECT extra_kind, qualification_id, equipment_type_id, count FROM request_line_extra "
    "WHERE tenant_id = :t AND request_line_id = :l ORDER BY qualification_id, equipment_type_id"
)
_INSERISCI_OCCORRENZE = text(
    "INSERT INTO occurrence (tenant_id, site_id, request_id, request_line_id, recurrence_revision_id, "
    "occurrence_key, intended_date, window_start, window_end, recovers_visit_id) "
    "SELECT :t, :s, :r, :l, :v, k, d, a, b, CAST(:recupera AS uuid) FROM unnest(CAST(:chiavi AS text[]), CAST(:date AS date[]), "
    "CAST(:inizi AS timestamptz[]), CAST(:fini AS timestamptz[])) AS u(k, d, a, b) "
    "ON CONFLICT (tenant_id, request_line_id, occurrence_key) DO NOTHING RETURNING id, occurrence_key"
)
_INSERISCI_POSTI = text(
    "INSERT INTO occurrence_role_slot (tenant_id, occurrence_id, slot_no, qualification_id, origin) "
    "SELECT :t, o, n, q, g FROM unnest(CAST(:occorrenze AS uuid[]), CAST(:numeri AS integer[]), "
    "CAST(:qualifiche AS uuid[]), CAST(:origini AS text[])) AS u(o, n, q, g)"
)
_INSERISCI_DOTAZIONI = text(
    "INSERT INTO occurrence_equipment_requirement (tenant_id, occurrence_id, equipment_type_id, role_slot_id, "
    "origin) SELECT :t, o, e, p, g FROM unnest(CAST(:occorrenze AS uuid[]), CAST(:tipi AS uuid[]), "
    "CAST(:posti AS uuid[]), CAST(:origini AS text[])) AS u(o, e, p, g)"
)
_EVENTO = text(
    "INSERT INTO request_event (tenant_id, request_id, site_id, action, actor_account_id) "
    "VALUES (:t, :r, :s, :azione, :a)"
)
_OCCORRENZE = text(
    "SELECT o.id, l.line_no, o.occurrence_key, o.intended_date, "  # noqa: S608 (frammento costante)
    "o.window_start, o.window_end, o.planning_state, "
    "q.deadline, e.reason_codes, e.created_at, "
    "v.id, g.agreed_start, COALESCE(f.evaluation_state, 'da_verificare'), f.reason_codes, f.evaluated_at, "
    f"{visite.DOMICILIO_CAMBIATO}, "
    "o.version, v.version, n.reason_code, n.scope, n.cancelled_at, n.visit_id "
    "FROM occurrence o JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id "
    "JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "LEFT JOIN LATERAL (SELECT x.reason_codes, x.created_at FROM occurrence_review_outcome x "
    "WHERE x.tenant_id = o.tenant_id AND x.occurrence_id = o.id AND x.site_id = o.site_id "
    # l'esito vale per le risorse e per la finestra di allora: non dopo un passaggio di sede o uno spostamento
    "AND NOT EXISTS (SELECT 1 FROM request_transfer y WHERE y.tenant_id = o.tenant_id AND y.request_id = o.request_id "
    "AND y.transferred_at > x.created_at) AND NOT EXISTS (SELECT 1 FROM occurrence_change z "
    "WHERE z.tenant_id = o.tenant_id AND z.occurrence_id = o.id AND z.changed_at > x.created_at) "
    "ORDER BY x.created_at DESC LIMIT 1) e ON true "
    "LEFT JOIN occurrence_cancellation n ON n.tenant_id = o.tenant_id AND n.occurrence_id = o.id "
    "LEFT JOIN visit v ON v.tenant_id = o.tenant_id AND v.occurrence_id = o.id AND v.lifecycle_state = 'confermata' "
    "LEFT JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id "
    "AND g.id = v.current_agreement_id "
    "LEFT JOIN visit_feasibility_current f ON f.tenant_id = v.tenant_id AND f.visit_id = v.id "
    "WHERE o.tenant_id = :t AND o.site_id = :s AND o.request_id = :r "
    "AND (CAST(:cursore AS uuid) IS NULL OR (o.intended_date, l.line_no, o.id) > (SELECT c.intended_date, "
    "cl.line_no, c.id FROM occurrence c JOIN request_line cl ON cl.tenant_id = c.tenant_id "
    "AND cl.id = c.request_line_id WHERE c.tenant_id = :t AND c.site_id = :s AND c.request_id = :r "
    "AND c.id = CAST(:cursore AS uuid))) "
    "ORDER BY o.intended_date, l.line_no, o.id LIMIT :limite"
)
_POSTI = text(
    "SELECT occurrence_id, id, slot_no, qualification_id, origin FROM occurrence_role_slot "
    "WHERE tenant_id = :t AND occurrence_id = ANY(:ids) ORDER BY occurrence_id, slot_no"
)
_DOTAZIONI = text(
    "SELECT e.occurrence_id, e.equipment_type_id, s.slot_no, e.origin FROM occurrence_equipment_requirement e "
    "LEFT JOIN occurrence_role_slot s ON s.tenant_id = e.tenant_id AND s.id = e.role_slot_id "
    "WHERE e.tenant_id = :t AND e.occurrence_id = ANY(:ids) ORDER BY e.occurrence_id, e.origin, "
    "e.equipment_type_id"
)
# dopo la bozza contano le occorrenze vere: date spostate, serie modificate e annullamenti (DEC-106, DEC-107)
_DATE_REALI = (
    "(SELECT array_agg(o.intended_date) FROM occurrence o WHERE o.tenant_id = l.tenant_id "
    "AND o.request_line_id = l.id AND o.planning_state <> 'annullata')"
)
_MIE_DATE = text(
    f"SELECT l.id, q.state, {_DATE_REALI} FROM request_line l "  # noqa: S608
    "JOIN service_request q ON q.tenant_id = l.tenant_id AND q.id = l.request_id "
    "WHERE l.tenant_id = :t AND l.request_id = :r"
)
_ALTRE_RIGHE = text(
    "SELECT l.request_id, l.line_no, l.service_id, l.kind, l.requested_date, v.weekdays, v.start_date, "  # noqa: S608
    f"v.end_date, v.occurrence_count, q.state, {_DATE_REALI} FROM request_line l "
    "JOIN service_request q ON q.tenant_id = l.tenant_id AND q.id = l.request_id "
    "LEFT JOIN recurrence_rule u ON u.tenant_id = l.tenant_id AND u.request_line_id = l.id "
    "LEFT JOIN recurrence_revision v ON v.tenant_id = u.tenant_id AND v.id = u.current_revision_id "
    "WHERE l.tenant_id = :t AND q.site_id = :s AND q.patient_id = :p AND q.id <> :r "
    "AND l.service_id = ANY(:servizi) ORDER BY q.intake_at, l.request_id, l.line_no LIMIT :limite"
)


def _date_tolleranti(
    kind: str,
    data: date | None,
    giorni: Sequence[int] | None,
    inizio: date | None,
    fine: date | None,
    n: int | None,
) -> list[date]:
    """Date di una riga per il confronto dei duplicati: una regola fuori dai tetti non da date (mai errore)."""
    if kind == "singola":
        return [] if data is None else [data]
    if giorni is None or inizio is None:
        return []
    try:
        return ricorrenze.genera_date(list(giorni), inizio, fine, n)
    except ricorrenze.RicorrenzaRifiutata:
        return []


def _vincolo_scadenza(exc: IntegrityError) -> bool:
    """Violazione del CHECK `deadline > intake_at` (23514): e un rifiuto del corpo (422), non un conflitto di
    stato (409). Il nome del vincolo si legge dall'errore del driver."""
    diag = getattr(exc.orig, "diag", None)  # psycopg: diagnostica del server
    return getattr(diag, "constraint_name", None) == "service_request_scadenza_dopo_ricezione"


# --- Servizio ----------------------------------------------------------------------------------------


async def registra_evento(
    conn: AsyncConnection,
    attore: identita.Attore,
    sede: uuid.UUID,
    richiesta: uuid.UUID,
    azione: str,
    before: dict[str, str] | None = None,
    after: dict[str, str] | None = None,
) -> None:
    """`request_event` e storico operativo nella stessa transazione: solo codici e UUID."""
    await conn.execute(
        _EVENTO,
        {"t": attore.tenant_id, "r": richiesta, "s": sede, "azione": azione, "a": attore.account_id},
    )
    await storico.registra(
        conn,
        tenant_id=attore.tenant_id,
        site_id=sede,
        aggregate_type=TIPO_STORICO,
        aggregate_id=richiesta,
        event_type=f"richiesta.{azione}",
        actor_account_id=attore.account_id,
        before=before,
        after=after,
    )


async def inserisci_occorrenze(
    conn: AsyncConnection,
    t: uuid.UUID,
    sede: uuid.UUID,
    richiesta: uuid.UUID,
    riga: uuid.UUID,
    id_rev: uuid.UUID | None,
    revisione_prestazione: uuid.UUID,
    previste: Sequence[ricorrenze.OccorrenzaPrevista],
    recupera: uuid.UUID | None = None,
) -> list[uuid.UUID]:
    """Occorrenze di UNA riga con posti da catalogo piu extra (anche per una nuova revisione della regola, `serie.py`, e per il
    recupero in giornata della visita `recupera`, `recupero_visita.py`). Restituisce gli id delle nuove."""
    ruoli = (await conn.execute(_RUOLI_CATALOGO, {"t": t, "v": revisione_prestazione})).all()
    dotazioni = (await conn.execute(_DOTAZIONI_CATALOGO, {"t": t, "v": revisione_prestazione})).all()
    extra = (await conn.execute(_EXTRA_RIGA, {"t": t, "l": riga})).all()
    posti = ricorrenze.posti(
        [(r[1], r[2]) for r in ruoli],
        [(e[1], e[3]) for e in extra if e[0] == "posto"],
    )
    # inserimento IN BLOCCO (unnest): una istruzione per tabella e per riga, non una per occorrenza
    create = {
        str(k): i
        for i, k in (
            await conn.execute(
                _INSERISCI_OCCORRENZE,
                {
                    "t": t,
                    "s": sede,
                    "r": richiesta,
                    "l": riga,
                    "v": id_rev,
                    "chiavi": [o.chiave for o in previste],
                    "date": [o.data for o in previste],
                    "inizi": [o.inizio for o in previste],
                    "fini": [o.fine for o in previste],
                    "recupera": recupera,
                },
            )
        ).all()
    }  # chiave -> id; le gia generate (chiave stabile) non tornano: nulla da duplicare
    nuove = [i for i in (create.get(o.chiave) for o in previste) if i is not None]
    if not nuove:
        return []
    if posti:
        await conn.execute(
            _INSERISCI_POSTI,
            {
                "t": t,
                "occorrenze": [i for i in nuove for _ in posti],
                "numeri": [p.numero for _ in nuove for p in posti],
                "qualifiche": [p.qualifica for _ in nuove for p in posti],
                "origini": [p.origine for _ in nuove for p in posti],
            },
        )
    dot_occ: list[uuid.UUID] = []
    dot_tipo: list[uuid.UUID] = []
    dot_posto: list[uuid.UUID | None] = []
    dot_origine: list[str] = []
    for oid in nuove:
        # DEC-93 p.5 (decisione del titolare del 2026-12-18): la dotazione di catalogo e
        # dell'intera visita, condivisa dall'equipaggio, anche se il catalogo la lega a una
        # qualifica: nessun posto (role_slot_id NULL) e una sola riga per tipo
        for tipo in dict.fromkeys(d[0] for d in dotazioni):
            dot_occ.append(oid)
            dot_tipo.append(tipo)
            dot_posto.append(None)
            dot_origine.append(ricorrenze.ORIGINE_CATALOGO)
        for e in extra:
            if e[0] == "dotazione":
                dot_occ.append(oid)
                dot_tipo.append(e[2])
                dot_posto.append(None)
                dot_origine.append(ricorrenze.ORIGINE_AGGIUNTIVO)
    if dot_occ:
        await conn.execute(
            _INSERISCI_DOTAZIONI,
            {
                "t": t,
                "occorrenze": dot_occ,
                "tipi": dot_tipo,
                "posti": dot_posto,
                "origini": dot_origine,
            },
        )
    return nuove


class ServizioRichieste:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    @asynccontextmanager
    async def scrittura(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        """Transazione di una rotta di sede: audit di ogni negazione dopo il rollback e contesto RLS. Il gestore
        RILEGGE la sede con `sedi.verifica_in` su questa connessione prima di leggere o scrivere (TOCTOU)."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_RICHIESTE, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_RICHIESTE)

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        bersaglio: uuid.UUID | None,
        sede: uuid.UUID,
    ) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", bersaglio, [sede], "", oggetto=CH_RICHIESTE, tipo=TIPO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    @staticmethod
    async def _evento(
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        richiesta: uuid.UUID,
        azione: str,
        before: dict[str, str] | None = None,
        after: dict[str, str] | None = None,
    ) -> None:
        await registra_evento(conn, attore, sede, richiesta, azione, before, after)

    @staticmethod
    def _vede_paziente(attore: identita.Attore, sede: uuid.UUID) -> bool:
        return permessi.consentito(attore, CH_PAZIENTE, sede)

    async def _riga(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        richiesta: uuid.UUID,
        blocca: bool = False,
    ) -> Any:
        if blocca:
            risultato = await conn.execute(_PER_ID_BLOCCO, {"t": attore.tenant_id, "s": sede, "i": richiesta})
        else:
            risultato = await conn.execute(
                _PER_ID,
                {"t": attore.tenant_id, "s": sede, "i": richiesta, "vedi": self._vede_paziente(attore, sede)},
            )
        riga = risultato.one_or_none()
        if riga is None:  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_NON_TROVATA, None, {sede}, CH_RICHIESTE)
        return riga

    @staticmethod
    def _riga_uscita(r: Any) -> RichiestaRiga:
        return RichiestaRiga(
            id=r[0],
            patient_id=r[1],
            patient_display=r[8],
            priority=r[2],
            intake_at=r[3],
            deadline=r[4],
            state=r[5],
            version=r[6],
            lines_count=r[9],
            pending_transfer_id=r[10],
        )

    async def _dettaglio(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, richiesta: uuid.UUID
    ) -> RichiestaDettaglio:
        r = await self._riga(conn, attore, sede, richiesta)
        righe = (await conn.execute(_RIGHE, {"t": attore.tenant_id, "r": richiesta})).all()
        extra = (await conn.execute(_EXTRA, {"t": attore.tenant_id, "r": richiesta})).all()
        linee: list[RigaUscita] = []
        for x in righe:
            ricorrenza = (
                None
                if x[11] is None
                else RicorrenzaUscita(
                    id=x[16],
                    ended_from=x[17],
                    weekdays=sorted(x[11]),
                    start_date=x[12],
                    end_date=x[13],
                    occurrence_count=x[14],
                )
            )
            linee.append(
                RigaUscita(
                    line_no=x[1],
                    kind=x[2],
                    requested_date=x[3],
                    service_id=x[4],
                    service_revision_id=x[5],
                    service_name=x[6],
                    authorized_duration_s=x[7],
                    window=Finestra(start=_ora(x[8]), end=_ora(x[9]), mode=x[10]),
                    recurrence=ricorrenza,
                    extra_roles=[
                        PostoUscita(qualification_id=e[2], count=e[4])
                        for e in extra
                        if e[0] == x[0] and e[1] == "posto"
                    ],
                    extra_equipment=[
                        DotazioneAggiuntiva(equipment_type_id=e[3])
                        for e in extra
                        if e[0] == x[0] and e[1] == "dotazione"
                    ],
                    occurrences=x[15],
                )
            )
        base = self._riga_uscita(r)
        return RichiestaDettaglio(**base.model_dump(), created_at=r[7], lines=linee)

    # -- letture ---------------------------------------------------------------------------------

    async def elenco(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        *,
        stato: str | None,
        priorita: str | None,
        paziente: uuid.UUID | None,
        cursore: uuid.UUID | None,
        limite: int,
    ) -> ElencoRichiesteServizio:
        """`GET S/requests`: richieste della SEDE CORRENTE, dalla piu recente. Cursore = id di una richiesta."""
        self._consentito(attore, sede)
        limite = max(1, min(limite, LIMITE_PAGINA))
        righe = (
            await conn.execute(
                text(_ELENCO),
                {
                    "t": attore.tenant_id,
                    "s": sede,
                    "cursore": cursore,
                    "stato": stato,
                    "priorita": priorita,
                    "paziente": paziente,
                    "limite": limite + 1,
                    "vedi": self._vede_paziente(attore, sede),
                },
            )
        ).all()
        pagina = righe[:limite]
        return ElencoRichiesteServizio(
            items=[self._riga_uscita(r) for r in pagina],
            next_cursor=pagina[-1][0] if len(righe) > limite else None,
            as_of=self.orologio(),
        )

    async def dettaglio(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, richiesta: uuid.UUID
    ) -> RichiestaDettaglio:
        self._consentito(attore, sede)
        return await self._dettaglio(conn, attore, sede, richiesta)

    def _pendenza(self, r: Any) -> dict[str, Any]:
        """Motivi dell'ultimo riesame e scadenza di un'occorrenza ancora da confermare (DEC-101)."""
        if r[6] in ("confermata", "annullata"):
            return {}
        limite = scadenze.scadenza(r[5], r[7])
        return {
            "pending_reasons": list(r[8] or []),
            "last_reviewed_at": r[9],
            "deadline_at": limite,
            "deadline_state": scadenze.stato(limite, self.orologio()),
        }

    @staticmethod
    def _visita(r: Any) -> VisitaOccorrenza | None:
        if r[10] is None:
            return None
        return VisitaOccorrenza(
            visit_id=r[10],
            agreed_start=r[11],
            feasibility_state=r[12],
            reason_codes=list(r[13] or []),
            evaluated_at=r[14],
            address_changed=bool(r[15]),
            version=r[17],
        )

    @staticmethod
    def _annullamento(r: Any, calendario: bool) -> Annullamento | None:
        if r[18] is None:
            return None
        return Annullamento(
            reason_code=r[18], scope=r[19], cancelled_at=r[20], visit_id=r[21] if calendario else None
        )

    async def occorrenze(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        richiesta: uuid.UUID,
        *,
        cursore: uuid.UUID | None,
        limite: int,
    ) -> ElencoOccorrenze:
        """`GET S/requests/{id}/occurrences`: occorrenze con stato, scadenza, posti e dotazioni."""
        self._consentito(attore, sede)
        await self._riga(conn, attore, sede, richiesta)
        limite = max(1, min(limite, LIMITE_PAGINA))
        righe = (
            await conn.execute(
                _OCCORRENZE,
                {
                    "t": attore.tenant_id,
                    "s": sede,
                    "r": richiesta,
                    "cursore": cursore,
                    "limite": limite + 1,
                    "ora": self.orologio(),
                },
            )
        ).all()
        pagina = righe[:limite]
        calendario = permessi.consentito(attore, CH_CALENDARIO, sede)
        ids = [r[0] for r in pagina]
        posti = (await conn.execute(_POSTI, {"t": attore.tenant_id, "ids": ids})).all() if ids else []
        dotazioni = (await conn.execute(_DOTAZIONI, {"t": attore.tenant_id, "ids": ids})).all() if ids else []
        return ElencoOccorrenze(
            items=[
                OccorrenzaUscita(
                    id=r[0],
                    line_no=r[1],
                    occurrence_key=r[2],
                    intended_date=r[3],
                    window_start=r[4],
                    window_end=r[5],
                    planning_state=r[6],
                    **self._pendenza(r),
                    visit=self._visita(r) if calendario else None,
                    version=r[16],
                    cancellation=self._annullamento(r, calendario),
                    role_slots=[
                        PostoOccorrenza(slot_no=p[2], qualification_id=p[3], origin=p[4])
                        for p in posti
                        if p[0] == r[0]
                    ],
                    equipment=[
                        DotazioneOccorrenza(equipment_type_id=d[1], slot_no=d[2], origin=d[3])
                        for d in dotazioni
                        if d[0] == r[0]
                    ],
                )
                for r in pagina
            ],
            next_cursor=pagina[-1][0] if len(righe) > limite else None,
        )

    async def controllo_duplicati(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, richiesta: uuid.UUID
    ) -> EsitoDuplicati:
        """`POST S/requests/{id}/duplicate-check`: AVVISO non bloccante. Altre richieste della STESSA sede e dello
        stesso paziente con la stessa prestazione nella stessa data. Solo id e date, al piu 50. Non scrive."""
        self._consentito(attore, sede)
        r = await self._riga(conn, attore, sede, richiesta)
        mie = (await conn.execute(_RIGHE_DA_GENERARE, {"t": attore.tenant_id, "r": richiesta})).all()
        servizi = (
            await conn.execute(
                text("SELECT id, service_id FROM request_line WHERE tenant_id = :t AND request_id = :r"),
                {"t": attore.tenant_id, "r": richiesta},
            )
        ).all()
        per_riga = {s[0]: s[1] for s in servizi}
        date_mie: dict[uuid.UUID, tuple[int, list[date]]] = {}
        numeri = (
            await conn.execute(
                text("SELECT id, line_no FROM request_line WHERE tenant_id = :t AND request_id = :r"),
                {"t": attore.tenant_id, "r": richiesta},
            )
        ).all()
        n_riga = {x[0]: x[1] for x in numeri}
        reali = {
            x[0]: list(x[2] or [])
            for x in await conn.execute(_MIE_DATE, {"t": attore.tenant_id, "r": richiesta})
            if x[1] != "bozza"
        }
        for m in mie:
            date_mie[m[0]] = (
                n_riga[m[0]],
                reali[m[0]] if m[0] in reali else _date_tolleranti(m[1], m[2], m[10], m[11], m[12], m[13]),
            )
        if not per_riga:
            return EsitoDuplicati(duplicates=[], truncated=False)
        altre = (
            await conn.execute(
                _ALTRE_RIGHE,
                {
                    "t": attore.tenant_id,
                    "s": sede,
                    "p": r[1],
                    "r": richiesta,
                    "servizi": sorted(set(per_riga.values()), key=str),
                    "limite": LIMITE_ALTRE_RIGHE,
                },
            )
        ).all()
        trovati: set[tuple[date, str, int, int]] = set()
        for a in altre:
            date_altra = set(
                _date_tolleranti(a[3], a[4], a[5], a[6], a[7], a[8]) if a[9] == "bozza" else a[10] or []
            )
            for riga_id, (numero, date_riga) in date_mie.items():
                if per_riga[riga_id] != a[2]:
                    continue
                for giorno in date_altra.intersection(date_riga):
                    trovati.add((giorno, str(a[0]), a[1], numero))
        ordinati = sorted(trovati)
        return EsitoDuplicati(
            duplicates=[
                DuplicatoTrovato(request_id=uuid.UUID(rid), line_no=numero, date=giorno)
                for giorno, rid, _, numero in ordinati[:LIMITE_DUPLICATI]
            ],
            # troncato anche se la lettura delle righe altrui ha raggiunto il suo tetto: l'esito puo essere parziale
            truncated=len(ordinati) > LIMITE_DUPLICATI or len(altre) >= LIMITE_ALTRE_RIGHE,
        )

    # -- scritture (nella transazione del chiamante, dopo `sedi.verifica_in`) ----------------------

    async def _risolvi(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, dati: CreaRichiesta
    ) -> tuple[dict[uuid.UUID, Any], str]:
        """Prestazioni (attive, con revisione corrente) ed extra (attivi) dell'azienda; fuso della sede.
        Ogni rifiuto e un 422 con codice fisso, mai il valore ricevuto."""

        def rifiuta(codice: str, campo: str = "lines") -> account.RichiestaNonValida:
            return account.RichiestaNonValida(codice, None, {sede}, CH_RICHIESTE, campo)

        servizi_ids = sorted({x.service_id for x in dati.lines}, key=str)
        trovati = {
            s[0]: s for s in (await conn.execute(_SERVIZI, {"t": attore.tenant_id, "ids": servizi_ids})).all()
        }
        for sid in servizi_ids:
            s = trovati.get(sid)
            if s is None or not s[2] or s[3] is None:
                raise rifiuta("prestazione_non_disponibile")
        qualifiche = sorted({p.qualification_id for x in dati.lines for p in x.extra_roles}, key=str)
        if qualifiche:
            attive = {
                q[0]
                for q in (await conn.execute(_QUALIFICHE_ATTIVE, {"t": attore.tenant_id, "ids": qualifiche}))
            }
            if set(qualifiche) - attive:
                raise rifiuta("qualifica_non_disponibile")
        tipi = sorted({d.equipment_type_id for x in dati.lines for d in x.extra_equipment}, key=str)
        if tipi:
            attivi = {
                q[0] for q in (await conn.execute(_DOTAZIONI_ATTIVE, {"t": attore.tenant_id, "ids": tipi}))
            }
            if set(tipi) - attivi:
                raise rifiuta("dotazione_non_disponibile")
        fuso = (await conn.execute(_FUSO, {"t": attore.tenant_id, "s": sede})).scalar_one()
        return trovati, str(fuso)

    @staticmethod
    def _verifica_regole(
        sede: uuid.UUID,
        riga: NuovaRiga,
        durata: int,
        fuso: str,
    ) -> int:
        """Prova a secco la generazione: i rifiuti di ricorrenza e di finestra escono come 422 alla creazione,
        non al passaggio a `da_pianificare`. Restituisce il numero di occorrenze della riga."""
        da, a = _minuti(riga.window.start, fine=False), _minuti(riga.window.end, fine=True)
        if riga.window.mode == "servizio" and (a - da) * 60 < durata:
            raise account.RichiestaNonValida("finestra_troppo_corta", None, {sede}, CH_RICHIESTE, "lines")
        try:
            if riga.recurrence is not None:
                r = riga.recurrence
                giorni = ricorrenze.genera_date(r.weekdays, r.start_date, r.end_date, r.occurrence_count)
                revisione: int | None = 1
            else:
                if riga.requested_date is None:  # irraggiungibile: il modello impone data o ricorrenza
                    raise account.RichiestaNonValida("data_mancante", None, {sede}, CH_RICHIESTE, "lines")
                giorni, revisione = [riga.requested_date], None
            return len(
                ricorrenze.occorrenze(
                    giorni,
                    revisione=revisione,
                    fuso=fuso,
                    inizio_min=da,
                    fine_min=a,
                    durata_s=durata,
                    modo=riga.window.mode,
                )
            )
        except ricorrenze.RicorrenzaRifiutata as exc:
            raise account.RichiestaNonValida(exc.codice, None, {sede}, CH_RICHIESTE, "lines") from exc
        except ricorrenze.FinestraRifiutata as exc:
            raise RichiestaConDate(exc.codice, {sede}, exc.date) from exc

    async def _verifica_tetti(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        dati: CreaRichiesta,
        servizi: dict[uuid.UUID, Any],
        occorrenze_righe: Sequence[int],
    ) -> None:
        """Tetti PROVVISORI per richiesta (DEC-93), a secco: al piu 400 occorrenze, 100 posti per occorrenza e
        2000 posti totali (occorrenze x posti). Rifiuto 422 `richiesta_oltre_limite`, mai i numeri ricevuti."""
        if sum(occorrenze_righe) > LIMITE_OCCORRENZE_RICHIESTA:
            raise account.RichiestaNonValida(M_OLTRE_LIMITE, None, {sede}, CH_RICHIESTE, "lines")
        del_catalogo: dict[Any, int] = {}
        totale = 0
        for riga, n in zip(dati.lines, occorrenze_righe, strict=True):
            revisione = servizi[riga.service_id][3]
            if revisione not in del_catalogo:
                ruoli = (await conn.execute(_RUOLI_CATALOGO, {"t": attore.tenant_id, "v": revisione})).all()
                del_catalogo[revisione] = sum(int(r[2]) for r in ruoli)
            per_occorrenza = del_catalogo[revisione] + sum(p.count for p in riga.extra_roles)
            if per_occorrenza > LIMITE_POSTI_OCCORRENZA:
                raise account.RichiestaNonValida(M_OLTRE_LIMITE, None, {sede}, CH_RICHIESTE, "lines")
            totale += n * per_occorrenza
        if totale > LIMITE_POSTI_RICHIESTA:
            raise account.RichiestaNonValida(M_OLTRE_LIMITE, None, {sede}, CH_RICHIESTE, "lines")

    async def _replica(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, chiave: uuid.UUID, h: str
    ) -> uuid.UUID | None:
        """La ricevuta esistente per la chiave: stesso corpo = la richiesta; corpo diverso = 409."""
        esistente = (
            await conn.execute(
                _RICEVUTA_ESISTENTE,
                {"t": attore.tenant_id, "a": attore.account_id, "op": OPERAZIONE_CREA, "k": chiave},
            )
        ).one_or_none()
        if esistente is None:  # il primo invio e stato annullato nel frattempo: si procede
            return None
        if esistente[0] != h:
            raise ChiaveRiutilizzata(M_CHIAVE, None, {sede}, CH_RICHIESTE)
        return uuid.UUID(str(esistente[1]))

    @staticmethod
    async def _paziente_visibile(
        conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, paziente: uuid.UUID
    ) -> None:
        """Il paziente deve essere visibile nella sede (DEC-89): altrimenti 404 uniforme, come alla prima
        creazione. `FOR SHARE`: la revoca dell'accesso non passa nel mezzo della creazione."""
        visibile = await conn.execute(_PAZIENTE_VISIBILE, {"t": attore.tenant_id, "p": paziente, "s": sede})
        if visibile.one_or_none() is None:
            raise account.NonTrovato(M_PAZIENTE, None, {sede}, CH_RICHIESTE)

    async def crea(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        dati: CreaRichiesta,
        chiave: uuid.UUID,
    ) -> tuple[RichiestaDettaglio, bool]:
        """`POST S/requests`: richiesta in `bozza` per un paziente visibile nella sede, con le sue righe.
        Restituisce (dettaglio, replica): `replica` vero se la chiave era gia stata usata con lo stesso corpo."""
        self._consentito(attore, sede)
        h = impronta(sede, dati)
        nuova = uuid.uuid4()
        # la ricevuta si scrive PRIMA: l'indice unico serializza due invii concorrenti con la stessa chiave
        parametri = {
            "t": attore.tenant_id,
            "a": attore.account_id,
            "op": OPERAZIONE_CREA,
            "k": chiave,
            "h": h,
            "s": sede,
            "r": nuova,
        }
        for _ in range(3):
            if (await conn.execute(_RICEVUTA, parametri)).one_or_none() is not None:
                break  # prima volta: si procede
            esistente = await self._replica(conn, attore, sede, chiave, h)
            if esistente is not None:  # stessa chiave e stesso corpo: la richiesta originale, mai una seconda
                await self._paziente_visibile(
                    conn, attore, sede, dati.patient_id
                )  # DEC-93 p.2: si ricontrolla
                return await self._dettaglio(conn, attore, sede, esistente), True
            # la ricevuta e sparita (il primo invio e stato annullato nel frattempo): si riprova a scriverla
        else:
            raise account.TransizioneNonValida(M_STATO, None, {sede}, CH_RICHIESTE)
        await self._paziente_visibile(conn, attore, sede, dati.patient_id)
        if dati.deadline is not None and dati.deadline <= self.orologio():
            raise account.RichiestaNonValida("scadenza_non_valida", None, {sede}, CH_RICHIESTE, "deadline")
        servizi, fuso = await self._risolvi(conn, attore, sede, dati)
        durate = [x.authorized_duration_s or servizi[x.service_id][4] for x in dati.lines]
        occorrenze_righe = [
            self._verifica_regole(sede, riga, durata, fuso)
            for riga, durata in zip(dati.lines, durate, strict=True)
        ]
        await self._verifica_tetti(conn, attore, sede, dati, servizi, occorrenze_righe)
        try:
            async with conn.begin_nested():  # un vincolo violato non lascia la transazione in errore
                await conn.execute(
                    _INSERISCI_RICHIESTA,
                    {
                        "i": nuova,
                        "t": attore.tenant_id,
                        "s": sede,
                        "p": dati.patient_id,
                        "priorita": dati.priority,
                        "scadenza": dati.deadline,
                        "by": attore.account_id,
                    },
                )
                for numero, (riga, durata) in enumerate(zip(dati.lines, durate, strict=True), start=1):
                    await self._inserisci_riga(conn, attore, nuova, numero, riga, durata, servizi)
                await self._evento(conn, attore, sede, nuova, "creata")
        except IntegrityError as exc:
            if _vincolo_scadenza(exc):  # scadenza non successiva a `intake_at` (orologio del database)
                raise account.RichiestaNonValida(
                    "scadenza_non_valida", None, {sede}, CH_RICHIESTE, "deadline"
                ) from exc
            raise account.TransizioneNonValida(M_STATO, None, {sede}, CH_RICHIESTE) from exc
        await self._audit(conn, attore, A_CREA, nuova, sede)
        return await self._dettaglio(conn, attore, sede, nuova), False

    async def _inserisci_riga(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        richiesta: uuid.UUID,
        numero: int,
        riga: NuovaRiga,
        durata: int,
        servizi: dict[uuid.UUID, Any],
    ) -> None:
        t = attore.tenant_id
        id_riga = (
            await conn.execute(
                _INSERISCI_RIGA,
                {
                    "t": t,
                    "r": richiesta,
                    "n": numero,
                    "kind": "singola" if riga.recurrence is None else "ricorrente",
                    "data": riga.requested_date,
                    "svc": riga.service_id,
                    "rev": servizi[riga.service_id][3],
                    "durata": durata,
                    "da": _minuti(riga.window.start, fine=False),
                    "a": _minuti(riga.window.end, fine=True),
                    "modo": riga.window.mode,
                },
            )
        ).scalar_one()
        for p in riga.extra_roles:
            await conn.execute(
                _INSERISCI_EXTRA,
                {"t": t, "l": id_riga, "tipo": "posto", "q": p.qualification_id, "e": None, "n": p.count},
            )
        for d in riga.extra_equipment:
            await conn.execute(
                _INSERISCI_EXTRA,
                {"t": t, "l": id_riga, "tipo": "dotazione", "q": None, "e": d.equipment_type_id, "n": None},
            )
        if riga.recurrence is not None:
            r = riga.recurrence
            regola = (await conn.execute(_INSERISCI_REGOLA, {"t": t, "l": id_riga})).scalar_one()
            revisione = (
                await conn.execute(
                    _INSERISCI_REVISIONE,
                    {
                        "t": t,
                        "u": regola,
                        "giorni": "{" + ",".join(str(g) for g in r.weekdays) + "}",
                        "inizio": r.start_date,
                        "fine": r.end_date,
                        "n": r.occurrence_count,
                    },
                )
            ).scalar_one()
            await conn.execute(_IMPOSTA_REVISIONE, {"t": t, "u": regola, "v": revisione})

    async def _genera(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, richiesta: uuid.UUID
    ) -> None:
        """Occorrenze di tutte le righe, con posti da catalogo piu extra. Chiave stabile con ON CONFLICT DO
        NOTHING: una generazione ripetuta o concorrente non duplica. Il catalogo si legge soltanto."""
        t = attore.tenant_id
        fuso = str((await conn.execute(_FUSO, {"t": t, "s": sede})).scalar_one())
        righe = (await conn.execute(_RIGHE_DA_GENERARE, {"t": t, "r": richiesta})).all()
        for x in righe:
            try:
                if x[1] == "singola":
                    giorni, revisione, id_rev = [x[2]], None, None
                else:
                    giorni = ricorrenze.genera_date(list(x[10]), x[11], x[12], x[13])
                    revisione, id_rev = x[9], x[8]
                previste = ricorrenze.occorrenze(
                    giorni,
                    revisione=revisione,
                    fuso=fuso,
                    inizio_min=x[5],
                    fine_min=x[6],
                    durata_s=x[4],
                    modo=x[7],
                )
            except ricorrenze.RicorrenzaRifiutata as exc:
                raise account.RichiestaNonValida(exc.codice, None, {sede}, CH_RICHIESTE, "lines") from exc
            except ricorrenze.FinestraRifiutata as exc:
                raise RichiestaConDate(exc.codice, {sede}, exc.date) from exc
            await inserisci_occorrenze(conn, t, sede, richiesta, x[0], id_rev, x[3], previste)

    async def modifica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        richiesta: uuid.UUID,
        dati: ModificaRichiesta,
        versione: int,
    ) -> RichiestaDettaglio:
        """`PATCH S/requests/{id}`: priorita, scadenza e `bozza` -> `da_pianificare` (genera le occorrenze).
        `If-Match` = versione (diversa 412, assente 428). Nessuna modifica effettiva = nessuna scrittura."""
        self._consentito(attore, sede)
        attuale = await self._riga(conn, attore, sede, richiesta, blocca=True)
        if int(attuale[6]) != versione:
            raise account.VersioneDiversa("versione_diversa", richiesta, {sede}, CH_RICHIESTE)
        if attuale[10] is not None:
            raise TrasferimentoInAttesa("trasferimento_in_attesa", richiesta, {sede}, CH_RICHIESTE)
        priorita = attuale[2] if dati.priority is None else dati.priority
        scadenza = dati.deadline if "deadline" in dati.model_fields_set else attuale[4]
        passa = dati.state == "da_pianificare" and attuale[5] == "bozza"
        stato = "da_pianificare" if passa else attuale[5]
        cambia_priorita, cambia_scadenza = priorita != attuale[2], scadenza != attuale[4]
        if not (cambia_priorita or cambia_scadenza or passa):
            return await self._dettaglio(conn, attore, sede, richiesta)
        if cambia_scadenza and scadenza is not None and scadenza <= self.orologio():
            raise account.RichiestaNonValida(
                "scadenza_non_valida", richiesta, {sede}, CH_RICHIESTE, "deadline"
            )
        try:
            async with conn.begin_nested():
                await conn.execute(
                    _AGGIORNA,
                    {
                        "t": attore.tenant_id,
                        "i": richiesta,
                        "priorita": priorita,
                        "scadenza": scadenza,
                        "stato": stato,
                    },
                )
                if cambia_priorita:
                    await self._evento(
                        conn,
                        attore,
                        sede,
                        richiesta,
                        "priorita_modificata",
                        {"priority": attuale[2]},
                        {"priority": priorita},
                    )
                if cambia_scadenza:
                    await self._evento(conn, attore, sede, richiesta, "scadenza_modificata")
                if passa:
                    await self._evento(
                        conn,
                        attore,
                        sede,
                        richiesta,
                        "da_pianificare",
                        {"state": "bozza"},
                        {"state": "da_pianificare"},
                    )
                    await self._genera(conn, attore, sede, richiesta)
        except IntegrityError as exc:
            if _vincolo_scadenza(exc):
                raise account.RichiestaNonValida(
                    "scadenza_non_valida", richiesta, {sede}, CH_RICHIESTE, "deadline"
                ) from exc
            raise account.TransizioneNonValida(M_STATO, richiesta, {sede}, CH_RICHIESTE) from exc
        await self._audit(conn, attore, A_MODIFICA, richiesta, sede)
        return await self._dettaglio(conn, attore, sede, richiesta)
