"""Cataloghi di qualifiche, tipi di dotazione e prestazioni (W-CFG-007; REQ-CFG-007, CA-CFG-007-01).

HCM-07 DAT-007 (`qualification`, `equipment_type`, `service_catalog`, `service_revision`,
`service_role_requirement`, `service_equipment_requirement`), HCM-08 API-007, HCM-03 BR-CFG-004; PER-054
`configurazione.cataloghi` (D `S`, A `Dg`, O `-`).

I cataloghi sono comuni alle sedi di un'azienda (HCM-02 REQ-CFG-007): sono un oggetto di livello AZIENDA e
vale D9 c) / DEC-64, come `PUT T/parameters`:
- SCRITTURA (crea, rinomina, disattiva, riattiva, nuova revisione): solo la Direzione, e solo se la chiave
  `configurazione.cataloghi` e consentita su TUTTE le sedi dell'azienda (deny per sede compresi: mandato
  parziale = 403). L'Amministrativo, anche con la delega di configurazione (che e per sede), e
  l'Operatore: 403.
- LETTURA: la Direzione (con la chiave consentita su almeno una sede) e l'Amministrativo con ambito su almeno
  una sede (HCM-08 r.105 «solo lettura operativa per A senza delega»; un deny su tutte le sue sedi la toglie).
  L'Operatore: 403.

Regole del dominio:
- Il CODICE e immutabile (formato come le sedi, unico per azienda senza distinzione di maiuscole,
  409 se usato);
  l'ID e stabile. Etichetta e nome: NFKC, niente caratteri di controllo, 1-120 caratteri.
- Nessuna cancellazione: si disattiva e si riattiva. Disattivare un elemento IN USO e ammesso: la
  risposta riporta
  le DIPENDENZE (le prestazioni la cui revisione CORRENTE lo richiede e, per le qualifiche, il NUMERO degli
  operatori con l'associazione aperta, W-STA-001: mai nomi); le revisioni vecchie e le associazioni gia fatte
  non cambiano. Una qualifica disattivata non si assegna piu a nessun operatore (`operatori`, e trigger).
- Una prestazione ha REVISIONI immutabili (durata, ruoli per qualifica, dotazioni): ogni cambio crea una nuova
  revisione, resa corrente nella stessa transazione. Una nuova revisione (o una nuova prestazione) non puo
  richiedere qualifiche o tipi di dotazione DISATTIVATI ne di altre aziende (422 `qualifica_non_disponibile` o
  `tipo_dotazione_non_disponibile`, stesso codice per «inesistente», «disattivato» e «di un'altra azienda»).
- Un requisito di dotazione puo legarsi a un ruolo della STESSA revisione (per qualifica); senza
  ruolo e comune.
- Storico: le revisioni e il registro di sola aggiunta `catalog_event` (creato, rinominato, disattivato,
  riattivato, nuova_revisione), con attore e data dal database.

Scritture: transazione unica con lock consultivo per azienda (`pg_advisory_xact_lock`), PRIMA di rileggere
l'attore (la copertura delle sedi e attuale) e di leggere lo stato (If-Match e controlli leggono lo
stato che si
scrive). `If-Match` = `version` dell'entita: diversa = 412, assente = 428. Nessuna modifica effettiva (stessi
valori) = nessuna scrittura, nessun evento, nessun incremento di versione.

Audit con codici fissi in transazione col fatto (`cataloghi.*`): bersaglio = l'entita,
`object_code` = chiave di
permesso, mai testo libero ne dati personali (le etichette di catalogo non sono dati personali, ma non entrano
comunque nell'audit). Negazioni con motivo fisso.
"""

from __future__ import annotations

import unicodedata
import uuid
from collections.abc import Sequence
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, field_validator, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, permessi
from hcm_backend.realtime import Sessione

CH_CATALOGHI = "configurazione.cataloghi"  # PER-054 (D `S`, A `Dg`, O `-`)
RUOLI_LETTURA = (identita.DIREZIONE, identita.AMMINISTRATIVO)
CODICE = r"^[A-Za-z0-9][A-Za-z0-9._-]{0,31}$"  # come il codice sede
MAX_DURATA_S = 86_400  # una prestazione dura al piu 24 ore (limite di sanita, non una regola clinica)
MAX_RUOLI = 20
MAX_DOTAZIONI = 40
MAX_CONTEGGIO = 20
EVENTI_MASSIMI = 200  # eventi restituiti nel dettaglio (i piu recenti)

TIPO_QUALIFICA = "qualification"
TIPO_DOTAZIONE = "equipment_type"
TIPO_PRESTAZIONE = "service"
Tipo = Literal["qualification", "equipment_type", "service"]

# Codici di audit fissi (mai input).
A_QUALIFICHE_ELENCO = "cataloghi.qualifica_elenco"
A_QUALIFICA_DETTAGLIO = "cataloghi.qualifica_dettaglio"
A_QUALIFICA_CREA = "cataloghi.qualifica_crea"
A_QUALIFICA_MODIFICA = "cataloghi.qualifica_modifica"
A_DOTAZIONI_ELENCO = "cataloghi.dotazione_elenco"
A_DOTAZIONE_DETTAGLIO = "cataloghi.dotazione_dettaglio"
A_DOTAZIONE_CREA = "cataloghi.dotazione_crea"
A_DOTAZIONE_MODIFICA = "cataloghi.dotazione_modifica"
A_PRESTAZIONI_ELENCO = "cataloghi.prestazione_elenco"
A_PRESTAZIONE_DETTAGLIO = "cataloghi.prestazione_dettaglio"
A_PRESTAZIONE_CREA = "cataloghi.prestazione_crea"
A_PRESTAZIONE_MODIFICA = "cataloghi.prestazione_modifica"

# Motivi fissi dei rifiuti.
M_CODICE_ESISTENTE = "codice_esistente"
M_QUALIFICA = "qualifica_non_disponibile"
M_DOTAZIONE = "tipo_dotazione_non_disponibile"
M_RUOLO_DUPLICATO = "ruolo_duplicato"
M_DOTAZIONE_DUPLICATA = "dotazione_duplicata"
M_RUOLO_DOTAZIONE = "ruolo_dotazione_non_in_revisione"


class Catalogo:
    """Nomi fissi di tabella e colonna (mai input): l'unico SQL costruito da stringhe."""

    def __init__(
        self,
        tabella: str,
        etichetta: str,
        requisiti: str | None,
        colonna_req: str | None,
        operatori: str | None = None,
        colonna_op: str | None = None,
    ) -> None:
        self.tabella, self.etichetta = tabella, etichetta
        self.requisiti, self.colonna_req = requisiti, colonna_req
        self.operatori = operatori  # tabella delle associazioni agli operatori (W-STA-001, W-VEH-006)
        self.colonna_op = colonna_op  # colonna della voce di catalogo in quella tabella


QUALIFICHE = Catalogo(
    "qualification",
    "label",
    "service_role_requirement",
    "qualification_id",
    "operator_qualification",
    "qualification_id",
)
# Le dotazioni standard degli operatori (`operator_equipment`, W-VEH-006): un tipo usato conta come usato.
DOTAZIONI = Catalogo(
    "equipment_type",
    "label",
    "service_equipment_requirement",
    "equipment_type_id",
    "operator_equipment",
    "equipment_type_id",
)
_UUIDS = ARRAY(UUID(as_uuid=True))


# --- Modelli di ingresso -----------------------------------------------------------------------------


def _testo_pulito(v: str) -> str:
    normale = unicodedata.normalize("NFKC", v).strip()
    if not normale or any(unicodedata.category(c).startswith("C") for c in normale):
        raise ValueError("testo non ammesso")
    if len(normale) > 120:  # NFKC puo allungare (es. U+3392): il limite vale sul testo salvato
        raise ValueError("testo troppo lungo dopo la normalizzazione")
    return normale


testo_pulito = _testo_pulito  # stessa normalizzazione per i nomi di altri moduli (marchio)


class CreaVoce(BaseModel):
    """Corpo di `POST T/qualifications` e `POST T/equipment-types`: codice (immutabile) ed etichetta."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=32, pattern=CODICE)
    label: str = Field(min_length=1, max_length=120)

    @field_validator("label")
    @classmethod
    def _etichetta(cls, v: str) -> str:
        return _testo_pulito(v)


class ModificaVoce(BaseModel):
    """Corpo di `PATCH` di una qualifica o di un tipo di dotazione: etichetta e/o stato. Il codice non si
    cambia (campo ignoto: 422). Almeno un campo."""

    model_config = ConfigDict(extra="forbid")

    label: str | None = Field(default=None, min_length=1, max_length=120)
    active: StrictBool | None = None

    @field_validator("label")
    @classmethod
    def _etichetta(cls, v: str | None) -> str | None:
        return None if v is None else _testo_pulito(v)

    @model_validator(mode="after")
    def _almeno_un_campo(self) -> ModificaVoce:
        if not self.model_fields_set or (self.label is None and self.active is None):
            raise ValueError("nessun campo da modificare")
        return self


class RuoloRichiesto(BaseModel):
    """Una qualifica richiesta, con il numero di operatori (nessun ruolo gerarchico implicito)."""

    model_config = ConfigDict(extra="forbid")

    qualification_id: uuid.UUID
    count: StrictInt = Field(ge=1, le=MAX_CONTEGGIO)


class DotazioneRichiesta(BaseModel):
    """Un tipo di dotazione richiesto: comune alla prestazione, o riferito a UN ruolo della stessa revisione
    (identificato dalla sua qualifica)."""

    model_config = ConfigDict(extra="forbid")

    equipment_type_id: uuid.UUID
    role_qualification_id: uuid.UUID | None = None


class BloccoRevisione(BaseModel):
    """Contenuto di una nuova revisione: durata, ruoli e dotazioni. Crea una revisione immutabile."""

    model_config = ConfigDict(extra="forbid")

    duration_s: StrictInt = Field(ge=1, le=MAX_DURATA_S)
    roles: list[RuoloRichiesto] = Field(default_factory=list, max_length=MAX_RUOLI)
    equipment: list[DotazioneRichiesta] = Field(default_factory=list, max_length=MAX_DOTAZIONI)


class CreaPrestazione(BaseModel):
    """Corpo di `POST T/services`: codice (immutabile), nome e prima revisione (obbligatoria: una prestazione
    ha sempre una revisione corrente)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=32, pattern=CODICE)
    name: str = Field(min_length=1, max_length=120)
    revision: BloccoRevisione

    @field_validator("name")
    @classmethod
    def _nome(cls, v: str) -> str:
        return _testo_pulito(v)


class ModificaPrestazione(BaseModel):
    """Corpo di `PATCH T/services/{id}`: nome, stato e/o blocco `revision` (nuova revisione corrente)."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    active: StrictBool | None = None
    revision: BloccoRevisione | None = None

    @field_validator("name")
    @classmethod
    def _nome(cls, v: str | None) -> str | None:
        return None if v is None else _testo_pulito(v)

    @model_validator(mode="after")
    def _almeno_un_campo(self) -> ModificaPrestazione:
        if self.name is None and self.active is None and self.revision is None:
            raise ValueError("nessun campo da modificare")
        return self


# --- Modelli di uscita -------------------------------------------------------------------------------


class DipendenzaPrestazione(BaseModel):
    """Una prestazione la cui revisione CORRENTE richiede l'elemento."""

    id: uuid.UUID
    code: str
    name: str
    active: bool


class EventoCatalogo(BaseModel):
    action: Literal["creato", "rinominato", "disattivato", "riattivato", "nuova_revisione"]
    actor_account_id: uuid.UUID
    created_at: datetime
    label_before: str | None = None
    label_after: str | None = None


class VoceCatalogo(BaseModel):
    """Qualifica o tipo di dotazione. `used_by`: prestazioni la cui revisione corrente lo richiede;
    `used_by_operators`: operatori con l'associazione APERTA (solo il numero, mai nomi, W-STA-001)."""

    id: uuid.UUID
    code: str
    label: str
    active: bool
    version: int
    used_by: list[DipendenzaPrestazione]
    used_by_operators: int = 0


class VoceDettaglio(VoceCatalogo):
    events: list[EventoCatalogo]


class ElencoVoci(BaseModel):
    items: list[VoceCatalogo]


class RuoloPubblico(BaseModel):
    qualification_id: uuid.UUID
    code: str
    label: str
    count: int


class DotazionePubblica(BaseModel):
    equipment_type_id: uuid.UUID
    code: str
    label: str
    role_qualification_id: uuid.UUID | None


class RevisionePrestazione(BaseModel):
    id: uuid.UUID
    revision_no: int
    duration_s: int
    effective_at: datetime
    actor_account_id: uuid.UUID
    roles: list[RuoloPubblico]
    equipment: list[DotazionePubblica]


class Prestazione(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    active: bool
    version: int
    current_revision: RevisionePrestazione | None


class PrestazioneDettaglio(Prestazione):
    revisions: list[RevisionePrestazione]
    events: list[EventoCatalogo]


class ElencoPrestazioni(BaseModel):
    items: list[Prestazione]


# --- Accesso ai dati ---------------------------------------------------------------------------------

_BLOCCA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")


async def blocca_cataloghi(conn: AsyncConnection, tenant: uuid.UUID) -> None:
    """Lock consultivo per azienda, fino a fine transazione: serializza le scritture dei cataloghi (rinomina,
    disattivazione e nuova revisione leggono lo stato che poi scrivono)."""
    await conn.execute(_BLOCCA, {"chiave": f"cataloghi:{tenant}"})


def _voci(t: Catalogo) -> Any:
    return text(
        f"SELECT id, code, {t.etichetta}, active, version FROM {t.tabella} "  # noqa: S608
        "WHERE tenant_id = :t ORDER BY lower(code), id"
    )


def _voce(t: Catalogo, blocco: bool = False) -> Any:
    return text(
        f"SELECT id, code, {t.etichetta}, active, version FROM {t.tabella} "  # noqa: S608
        f"WHERE tenant_id = :t AND id = :i{' FOR UPDATE' if blocco else ''}"
    )


def _crea(t: Catalogo) -> Any:
    return text(
        f"INSERT INTO {t.tabella} (tenant_id, code, {t.etichetta}, active) "  # noqa: S608
        f"VALUES (:t, :code, :etichetta, true) RETURNING id, code, {t.etichetta}, active, version"
    )


def _aggiorna(t: Catalogo) -> Any:
    return text(
        f"UPDATE {t.tabella} SET {t.etichetta} = :etichetta, active = :active "  # noqa: S608
        f"WHERE tenant_id = :t AND id = :i RETURNING id, code, {t.etichetta}, active, version"
    )


def _dipendenze(t: Catalogo, una: bool) -> Any:
    return text(
        f"SELECT DISTINCT r.{t.colonna_req}, s.id, s.code, s.name, s.active "  # noqa: S608
        f"FROM {t.requisiti} r JOIN service_catalog s "
        "ON s.tenant_id = r.tenant_id AND s.current_revision_id = r.service_revision_id "
        f"WHERE r.tenant_id = :t{f' AND r.{t.colonna_req} = :i' if una else ''} ORDER BY s.code, s.id"
    )


def _operatori_associati(t: Catalogo, una: bool) -> Any:
    """Numero di operatori con l'associazione aperta, per voce (W-STA-001, W-VEH-006): solo conteggio.
    Tabella e colonna sono nomi fissi del `Catalogo`, mai input."""
    return text(
        f"SELECT x.{t.colonna_op}, count(DISTINCT x.operator_id) FROM {t.operatori} x "  # noqa: S608
        "WHERE x.tenant_id = :t AND x.valid_to IS NULL"
        f"{f' AND x.{t.colonna_op} = :i' if una else ''} GROUP BY x.{t.colonna_op}"
    )


_EVENTI = text(
    "SELECT action, actor_account_id, created_at, label_before, label_after FROM ("
    "SELECT action, actor_account_id, created_at, id, label_before, label_after FROM catalog_event "
    "WHERE tenant_id = :t AND object_type = :tipo AND object_id = :i "
    "ORDER BY created_at DESC, id DESC LIMIT :n) e ORDER BY created_at, id"
)
_EVENTO = text(
    "INSERT INTO catalog_event (tenant_id, object_type, object_id, action, actor_account_id, "
    "label_before, label_after) VALUES (:t, :tipo, :i, :azione, :a, :prima, :dopo)"
)


def _attivi(tabella: str) -> Any:
    return text(
        f"SELECT id FROM {tabella} WHERE tenant_id = :t AND id = ANY(:ids) AND active "  # noqa: S608
        "ORDER BY id FOR SHARE"
    ).bindparams(bindparam("ids", type_=_UUIDS))


_PRESTAZIONI = text(
    "SELECT id, code, name, active, version, current_revision_id FROM service_catalog "
    "WHERE tenant_id = :t ORDER BY lower(code), id"
)
_PRESTAZIONE = text(
    "SELECT id, code, name, active, version, current_revision_id FROM service_catalog "
    "WHERE tenant_id = :t AND id = :i"
)
_PRESTAZIONE_BLOCCO = text(
    "SELECT id, code, name, active, version, current_revision_id FROM service_catalog "
    "WHERE tenant_id = :t AND id = :i FOR UPDATE"
)
_NUOVA_PRESTAZIONE = text(
    "INSERT INTO service_catalog (tenant_id, code, name, active) VALUES (:t, :code, :name, true) RETURNING id"
)
_AGGIORNA_PRESTAZIONE = text(
    "UPDATE service_catalog SET name = :name, active = :active, current_revision_id = :rev "
    "WHERE tenant_id = :t AND id = :i"
)
_REVISIONI = text(
    "SELECT id, service_id, revision_no, duration_s, effective_at, actor_account_id FROM service_revision "
    "WHERE tenant_id = :t AND service_id = :s ORDER BY revision_no"
)
_REVISIONI_ELENCO = text(
    "SELECT id, service_id, revision_no, duration_s, effective_at, actor_account_id FROM service_revision "
    "WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY service_id, revision_no"
).bindparams(bindparam("ids", type_=_UUIDS))
_RUOLI = text(
    "SELECT r.service_revision_id, r.qualification_id, q.code, q.label, r.count "
    "FROM service_role_requirement r JOIN qualification q "
    "ON q.tenant_id = r.tenant_id AND q.id = r.qualification_id "
    "WHERE r.tenant_id = :t AND r.service_revision_id = ANY(:ids) ORDER BY lower(q.code), q.id"
).bindparams(bindparam("ids", type_=_UUIDS))
_DOTAZIONI = text(
    "SELECT e.service_revision_id, e.equipment_type_id, t.code, t.label, x.qualification_id "
    "FROM service_equipment_requirement e JOIN equipment_type t "
    "ON t.tenant_id = e.tenant_id AND t.id = e.equipment_type_id "
    "LEFT JOIN service_role_requirement x ON x.tenant_id = e.tenant_id AND x.id = e.role_requirement_id "
    "WHERE e.tenant_id = :t AND e.service_revision_id = ANY(:ids) "
    "ORDER BY lower(t.code), t.id, x.qualification_id NULLS FIRST"
).bindparams(bindparam("ids", type_=_UUIDS))
_NUOVA_REVISIONE = text(
    "INSERT INTO service_revision (tenant_id, service_id, revision_no, duration_s, actor_account_id) "
    "VALUES (:t, :s, :n, :durata, :a) RETURNING id"
)
_NUOVO_RUOLO = text(
    "INSERT INTO service_role_requirement (tenant_id, service_revision_id, qualification_id, count) "
    "VALUES (:t, :r, :q, :n) RETURNING id"
)
_NUOVA_DOTAZIONE = text(
    "INSERT INTO service_equipment_requirement (tenant_id, service_revision_id, equipment_type_id, "
    "role_requirement_id) VALUES (:t, :r, :e, :ruolo)"
)
_ULTIMO_NUMERO = text(
    "SELECT COALESCE(max(revision_no), 0) FROM service_revision WHERE tenant_id = :t AND service_id = :s"
)


def _voce_da_riga(riga: Any, usata_da: list[DipendenzaPrestazione], operatori: int = 0) -> VoceCatalogo:
    return VoceCatalogo(
        id=riga[0],
        code=str(riga[1]),
        label=str(riga[2]),
        active=bool(riga[3]),
        version=int(riga[4]),
        used_by=usata_da,
        used_by_operators=operatori,
    )


def _eventi(righe: Sequence[Any]) -> list[EventoCatalogo]:
    return [
        EventoCatalogo(
            action=r[0], actor_account_id=r[1], created_at=r[2], label_before=r[3], label_after=r[4]
        )
        for r in righe
    ]


async def _dipendenze_di(
    conn: AsyncConnection, t: Catalogo, tenant: uuid.UUID, voce: uuid.UUID | None
) -> dict[uuid.UUID, list[DipendenzaPrestazione]]:
    parametri: dict[str, Any] = {"t": tenant}
    if voce is not None:
        parametri["i"] = voce
    trovate: dict[uuid.UUID, list[DipendenzaPrestazione]] = {}
    for r in await conn.execute(_dipendenze(t, voce is not None), parametri):
        trovate.setdefault(r[0], []).append(
            DipendenzaPrestazione(id=r[1], code=str(r[2]), name=str(r[3]), active=bool(r[4]))
        )
    return trovate


async def _operatori_di(
    conn: AsyncConnection, t: Catalogo, tenant: uuid.UUID, voce: uuid.UUID | None
) -> dict[uuid.UUID, int]:
    """Operatori con l'associazione aperta, per voce (qualifiche e dotazioni standard)."""
    if t.operatori is None or t.colonna_op is None:
        return {}
    parametri: dict[str, Any] = {"t": tenant}
    if voce is not None:
        parametri["i"] = voce
    return {r[0]: int(r[1]) for r in await conn.execute(_operatori_associati(t, voce is not None), parametri)}


async def _revisioni(
    conn: AsyncConnection, tenant: uuid.UUID, servizio: uuid.UUID | None, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[RevisionePrestazione]]:
    """Revisioni con ruoli e dotazioni, per prestazione: tutte (`servizio`) o solo quelle indicate (`ids`)."""
    if servizio is not None:
        righe = (await conn.execute(_REVISIONI, {"t": tenant, "s": servizio})).all()
    else:
        righe = (await conn.execute(_REVISIONI_ELENCO, {"t": tenant, "ids": ids})).all()
    if not righe:
        return {}
    rev_ids = [r[0] for r in righe]
    ruoli: dict[uuid.UUID, list[RuoloPubblico]] = {}
    for r in await conn.execute(_RUOLI, {"t": tenant, "ids": rev_ids}):
        ruoli.setdefault(r[0], []).append(
            RuoloPubblico(qualification_id=r[1], code=str(r[2]), label=str(r[3]), count=int(r[4]))
        )
    dotazioni: dict[uuid.UUID, list[DotazionePubblica]] = {}
    for r in await conn.execute(_DOTAZIONI, {"t": tenant, "ids": rev_ids}):
        dotazioni.setdefault(r[0], []).append(
            DotazionePubblica(
                equipment_type_id=r[1], code=str(r[2]), label=str(r[3]), role_qualification_id=r[4]
            )
        )
    per_servizio: dict[uuid.UUID, list[RevisionePrestazione]] = {}
    for r in righe:
        per_servizio.setdefault(r[1], []).append(
            RevisionePrestazione(
                id=r[0],
                revision_no=int(r[2]),
                duration_s=int(r[3]),
                effective_at=r[4],
                actor_account_id=r[5],
                roles=ruoli.get(r[0], []),
                equipment=dotazioni.get(r[0], []),
            )
        )
    return per_servizio


def _prestazione(riga: Any, correnti: dict[uuid.UUID, RevisionePrestazione]) -> Prestazione:
    return Prestazione(
        id=riga[0],
        code=str(riga[1]),
        name=str(riga[2]),
        active=bool(riga[3]),
        version=int(riga[4]),
        current_revision=None if riga[5] is None else correnti.get(riga[5]),
    )


def _correnti(
    per_servizio: dict[uuid.UUID, list[RevisionePrestazione]],
) -> dict[uuid.UUID, RevisionePrestazione]:
    return {r.id: r for rs in per_servizio.values() for r in rs}


def scrittura_azienda_consentita(attore: identita.Attore, chiave: str) -> None:
    """Regola di scrittura degli oggetti di livello AZIENDA (DEC-67): Direzione, o Amministrativo con la
    delega di configurazione, con la `chiave` consentita su TUTTE le sedi dell'azienda (deny compresi).
    Mandato o delega parziale: 403. Operatore e altri ruoli: 403. Usata dai cataloghi e dal marchio."""
    if attore.ruolo not in (identita.DIREZIONE, identita.AMMINISTRATIVO):
        raise account.NonConsentito("ruolo_non_consentito", None, None, chiave)
    tutte = attore.sedi_azienda
    if not tutte or not all(permessi.consentito(attore, chiave, s) for s in tutte):
        raise account.NonConsentito("permesso_negato", None, None, chiave)


# --- Servizio ----------------------------------------------------------------------------------------


class ServizioCataloghi:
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
        """Direzione con la chiave su almeno una sede; Amministrativo con ambito su almeno una sede (un deny
        su tutte le sue sedi la toglie). Operatore e altri ruoli: 403."""
        if attore.ruolo not in RUOLI_LETTURA:
            raise account.NonConsentito("ruolo_non_consentito", None, None, CH_CATALOGHI)
        if attore.ruolo == identita.DIREZIONE:
            consentita = bool(permessi.sedi_abilitate(attore, CH_CATALOGHI))
        else:
            consentita = any(
                not any(
                    e.effetto == permessi.DENY and e.chiave == CH_CATALOGHI and e.sede in (None, s)
                    for e in attore.eccezioni
                )
                for s in attore.site_ids
            )
        if not consentita:
            raise account.NonConsentito("permesso_negato", None, None, CH_CATALOGHI)

    @staticmethod
    def _scrittura_consentita(attore: identita.Attore) -> None:
        """DEC-67: Direzione, o Amministrativo con la delega di configurazione, con la chiave consentita
        su TUTTE le sedi dell'azienda (deny compresi). Mandato o delega parziale: 403. Operatore: 403."""
        scrittura_azienda_consentita(attore, CH_CATALOGHI)

    async def _evento(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        tipo: str,
        voce: uuid.UUID,
        azione: str,
        prima: str | None = None,
        dopo: str | None = None,
    ) -> None:
        """`prima`/`dopo`: nome precedente e nuovo (storico dei nomi), solo per creato e rinominato."""
        await conn.execute(
            _EVENTO,
            {
                "t": attore.tenant_id,
                "tipo": tipo,
                "i": voce,
                "azione": azione,
                "a": attore.account_id,
                "prima": prima,
                "dopo": dopo,
            },
        )

    async def _audit(
        self, conn: AsyncConnection, attore: identita.Attore, codice: str, voce: uuid.UUID, tipo: str
    ) -> None:
        evento = account.evento_audit(attore, codice, "consentito", voce, [], oggetto=CH_CATALOGHI, tipo=tipo)
        if evento is not None:
            await self.registro.registra(evento, conn)

    # -- qualifiche e tipi di dotazione --------------------------------------------------------------

    async def elenco_voci(self, sessione: Sessione, t: Catalogo, azione: str) -> ElencoVoci:
        async with (
            account.registra_negazioni(self.registro, sessione, azione),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            self._lettura_consentita(attore)
            usate = await _dipendenze_di(conn, t, attore.tenant_id, None)
            operatori = await _operatori_di(conn, t, attore.tenant_id, None)
            righe = (await conn.execute(_voci(t), {"t": attore.tenant_id})).all()
        return ElencoVoci(
            items=[_voce_da_riga(r, usate.get(r[0], []), operatori.get(r[0], 0)) for r in righe]
        )

    async def dettaglio_voce(
        self, sessione: Sessione, t: Catalogo, tipo: str, voce: uuid.UUID, azione: str
    ) -> VoceDettaglio:
        async with (
            account.registra_negazioni(self.registro, sessione, azione, tipo),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            self._lettura_consentita(attore)
            riga = (await conn.execute(_voce(t), {"t": attore.tenant_id, "i": voce})).one_or_none()
            if riga is None:
                raise account.NonTrovato("voce_non_disponibile", None, None, CH_CATALOGHI)
            usate = await _dipendenze_di(conn, t, attore.tenant_id, voce)
            operatori = await _operatori_di(conn, t, attore.tenant_id, voce)
            eventi = (
                await conn.execute(
                    _EVENTI, {"t": attore.tenant_id, "tipo": tipo, "i": voce, "n": EVENTI_MASSIMI}
                )
            ).all()
        base = _voce_da_riga(riga, usate.get(voce, []), operatori.get(voce, 0))
        return VoceDettaglio(**base.model_dump(), events=_eventi(eventi))

    async def crea_voce(
        self, sessione: Sessione, t: Catalogo, tipo: str, dati: CreaVoce, azione: str
    ) -> VoceCatalogo:
        async with (
            account.registra_negazioni(self.registro, sessione, azione, tipo),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await blocca_cataloghi(conn, sessione.tenant_id)  # prima di leggere le sedi: copertura attuale
            attore = await self._attore(conn, sessione)
            self._scrittura_consentita(attore)
            try:
                riga = (
                    await conn.execute(
                        _crea(t), {"t": attore.tenant_id, "code": dati.code, "etichetta": dati.label}
                    )
                ).one()
            except IntegrityError as exc:
                if getattr(exc.orig, "sqlstate", None) == "23505":
                    raise account.ConflittoRisorsa(M_CODICE_ESISTENTE, None, None, CH_CATALOGHI) from exc
                raise
            await self._evento(conn, attore, tipo, riga[0], "creato", None, dati.label)
            await self._audit(conn, attore, azione, riga[0], tipo)
        return _voce_da_riga(riga, [])

    async def modifica_voce(
        self,
        sessione: Sessione,
        t: Catalogo,
        tipo: str,
        voce: uuid.UUID,
        dati: ModificaVoce,
        versione: int,
        azione: str,
    ) -> VoceCatalogo:
        async with (
            account.registra_negazioni(self.registro, sessione, azione, tipo),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await blocca_cataloghi(conn, sessione.tenant_id)
            attore = await self._attore(conn, sessione)
            self._scrittura_consentita(attore)
            attuale = (await conn.execute(_voce(t, True), {"t": attore.tenant_id, "i": voce})).one_or_none()
            if attuale is None:
                raise account.NonTrovato("voce_non_disponibile", voce, None, CH_CATALOGHI)
            if int(attuale[4]) != versione:
                raise account.VersioneDiversa("versione_diversa", voce, None, CH_CATALOGHI)
            etichetta = attuale[2] if dati.label is None else dati.label
            attiva = bool(attuale[3]) if dati.active is None else dati.active
            riga = attuale
            if etichetta != attuale[2] or attiva != bool(attuale[3]):
                riga = (
                    await conn.execute(
                        _aggiorna(t),
                        {"t": attore.tenant_id, "i": voce, "etichetta": etichetta, "active": attiva},
                    )
                ).one()
                if etichetta != attuale[2]:
                    await self._evento(conn, attore, tipo, voce, "rinominato", attuale[2], etichetta)
                if attiva != bool(attuale[3]):
                    await self._evento(conn, attore, tipo, voce, "riattivato" if attiva else "disattivato")
                await self._audit(conn, attore, azione, voce, tipo)
            usate = await _dipendenze_di(conn, t, attore.tenant_id, voce)
            operatori = await _operatori_di(conn, t, attore.tenant_id, voce)
        return _voce_da_riga(riga, usate.get(voce, []), operatori.get(voce, 0))

    # -- prestazioni ---------------------------------------------------------------------------------

    async def elenco_prestazioni(self, sessione: Sessione) -> ElencoPrestazioni:
        async with (
            account.registra_negazioni(self.registro, sessione, A_PRESTAZIONI_ELENCO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            self._lettura_consentita(attore)
            righe = (await conn.execute(_PRESTAZIONI, {"t": attore.tenant_id})).all()
            correnti = _correnti(
                await _revisioni(conn, attore.tenant_id, None, [r[5] for r in righe if r[5] is not None])
            )
        return ElencoPrestazioni(items=[_prestazione(r, correnti) for r in righe])

    async def _dettaglio_prestazione(
        self, conn: AsyncConnection, tenant: uuid.UUID, servizio: uuid.UUID, riga: Any
    ) -> PrestazioneDettaglio:
        per_servizio = await _revisioni(conn, tenant, servizio, [])
        revisioni = per_servizio.get(servizio, [])
        eventi = (
            await conn.execute(
                _EVENTI, {"t": tenant, "tipo": TIPO_PRESTAZIONE, "i": servizio, "n": EVENTI_MASSIMI}
            )
        ).all()
        base = _prestazione(riga, _correnti(per_servizio))
        return PrestazioneDettaglio(**base.model_dump(), revisions=revisioni, events=_eventi(eventi))

    async def dettaglio_prestazione(self, sessione: Sessione, servizio: uuid.UUID) -> PrestazioneDettaglio:
        async with (
            account.registra_negazioni(self.registro, sessione, A_PRESTAZIONE_DETTAGLIO, TIPO_PRESTAZIONE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            self._lettura_consentita(attore)
            riga = (await conn.execute(_PRESTAZIONE, {"t": attore.tenant_id, "i": servizio})).one_or_none()
            if riga is None:
                raise account.NonTrovato("voce_non_disponibile", None, None, CH_CATALOGHI)
            return await self._dettaglio_prestazione(conn, attore.tenant_id, servizio, riga)

    async def _verifica_blocco(
        self, conn: AsyncConnection, tenant: uuid.UUID, blocco: BloccoRevisione, servizio: uuid.UUID | None
    ) -> None:
        """Forma e catalogo del blocco: qualifiche e tipi esistenti, ATTIVI e della stessa azienda (la RLS
        nasconde le altre: stesso rifiuto di «inesistente»); nessun doppione; ruolo della dotazione nella
        stessa revisione. Con `FOR SHARE` un elemento non si disattiva mentre la revisione si scrive."""
        oggetto = servizio
        qualifiche = [r.qualification_id for r in blocco.roles]
        if len(set(qualifiche)) != len(qualifiche):
            raise account.RichiestaNonValida(M_RUOLO_DUPLICATO, oggetto, None, CH_CATALOGHI, "revision.roles")
        coppie = [(d.equipment_type_id, d.role_qualification_id) for d in blocco.equipment]
        if len(set(coppie)) != len(coppie):
            raise account.RichiestaNonValida(
                M_DOTAZIONE_DUPLICATA, oggetto, None, CH_CATALOGHI, "revision.equipment"
            )
        if any(
            d.role_qualification_id is not None and d.role_qualification_id not in qualifiche
            for d in blocco.equipment
        ):
            raise account.RichiestaNonValida(
                M_RUOLO_DOTAZIONE, oggetto, None, CH_CATALOGHI, "revision.equipment"
            )
        tipi = sorted({d.equipment_type_id for d in blocco.equipment}, key=str)
        for tabella, richieste, motivo, campo in (
            ("qualification", sorted(set(qualifiche), key=str), M_QUALIFICA, "revision.roles"),
            ("equipment_type", tipi, M_DOTAZIONE, "revision.equipment"),
        ):
            if not richieste:
                continue
            attive = {r[0] for r in await conn.execute(_attivi(tabella), {"t": tenant, "ids": richieste})}
            if attive != set(richieste):
                raise account.RichiestaNonValida(motivo, oggetto, None, CH_CATALOGHI, campo)

    async def _scrivi_revisione(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        servizio: uuid.UUID,
        blocco: BloccoRevisione,
    ) -> uuid.UUID:
        """Nuova revisione immutabile con i suoi requisiti, NELLA transazione del chiamante."""
        await self._verifica_blocco(conn, attore.tenant_id, blocco, servizio)
        numero = int(
            (await conn.execute(_ULTIMO_NUMERO, {"t": attore.tenant_id, "s": servizio})).scalar_one()
        )
        try:
            revisione = (
                await conn.execute(
                    _NUOVA_REVISIONE,
                    {
                        "t": attore.tenant_id,
                        "s": servizio,
                        "n": numero + 1,
                        "durata": blocco.duration_s,
                        "a": attore.account_id,
                    },
                )
            ).scalar_one()
            ruoli: dict[uuid.UUID, uuid.UUID] = {}
            for ruolo in blocco.roles:
                ruoli[ruolo.qualification_id] = (
                    await conn.execute(
                        _NUOVO_RUOLO,
                        {
                            "t": attore.tenant_id,
                            "r": revisione,
                            "q": ruolo.qualification_id,
                            "n": ruolo.count,
                        },
                    )
                ).scalar_one()
            for dotazione in blocco.equipment:
                await conn.execute(
                    _NUOVA_DOTAZIONE,
                    {
                        "t": attore.tenant_id,
                        "r": revisione,
                        "e": dotazione.equipment_type_id,
                        "ruolo": None
                        if dotazione.role_qualification_id is None
                        else ruoli[dotazione.role_qualification_id],
                    },
                )
        except IntegrityError as exc:
            # seconda barriera del database (elemento disattivato nel frattempo, numero preso): mai un 500
            stato = getattr(exc.orig, "sqlstate", None)
            if stato == "23514":
                raise account.RichiestaNonValida(
                    M_QUALIFICA, servizio, None, CH_CATALOGHI, "revision"
                ) from exc
            if stato == "23505":
                raise account.VersioneDiversa("versione_diversa", servizio, None, CH_CATALOGHI) from exc
            raise
        return uuid.UUID(str(revisione))

    async def crea_prestazione(self, sessione: Sessione, dati: CreaPrestazione) -> PrestazioneDettaglio:
        async with (
            account.registra_negazioni(self.registro, sessione, A_PRESTAZIONE_CREA, TIPO_PRESTAZIONE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await blocca_cataloghi(conn, sessione.tenant_id)
            attore = await self._attore(conn, sessione)
            self._scrittura_consentita(attore)
            try:
                servizio = (
                    await conn.execute(
                        _NUOVA_PRESTAZIONE, {"t": attore.tenant_id, "code": dati.code, "name": dati.name}
                    )
                ).scalar_one()
            except IntegrityError as exc:
                if getattr(exc.orig, "sqlstate", None) == "23505":
                    raise account.ConflittoRisorsa(M_CODICE_ESISTENTE, None, None, CH_CATALOGHI) from exc
                raise
            revisione = await self._scrivi_revisione(conn, attore, servizio, dati.revision)
            await conn.execute(
                _AGGIORNA_PRESTAZIONE,
                {"t": attore.tenant_id, "i": servizio, "name": dati.name, "active": True, "rev": revisione},
            )
            await self._evento(conn, attore, TIPO_PRESTAZIONE, servizio, "creato", None, dati.name)
            await self._evento(conn, attore, TIPO_PRESTAZIONE, servizio, "nuova_revisione")
            await self._audit(conn, attore, A_PRESTAZIONE_CREA, servizio, TIPO_PRESTAZIONE)
            riga = (await conn.execute(_PRESTAZIONE, {"t": attore.tenant_id, "i": servizio})).one()
            return await self._dettaglio_prestazione(conn, attore.tenant_id, servizio, riga)

    async def modifica_prestazione(
        self, sessione: Sessione, servizio: uuid.UUID, dati: ModificaPrestazione, versione: int
    ) -> PrestazioneDettaglio:
        async with (
            account.registra_negazioni(self.registro, sessione, A_PRESTAZIONE_MODIFICA, TIPO_PRESTAZIONE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await blocca_cataloghi(conn, sessione.tenant_id)
            attore = await self._attore(conn, sessione)
            self._scrittura_consentita(attore)
            attuale = (
                await conn.execute(_PRESTAZIONE_BLOCCO, {"t": attore.tenant_id, "i": servizio})
            ).one_or_none()
            if attuale is None:
                raise account.NonTrovato("voce_non_disponibile", servizio, None, CH_CATALOGHI)
            if int(attuale[4]) != versione:
                raise account.VersioneDiversa("versione_diversa", servizio, None, CH_CATALOGHI)
            nome = attuale[2] if dati.name is None else dati.name
            attiva = bool(attuale[3]) if dati.active is None else dati.active
            corrente = attuale[5]
            if dati.revision is not None:
                corrente = await self._scrivi_revisione(conn, attore, servizio, dati.revision)
            cambiato = nome != attuale[2] or attiva != bool(attuale[3]) or corrente != attuale[5]
            if cambiato:
                await conn.execute(
                    _AGGIORNA_PRESTAZIONE,
                    {"t": attore.tenant_id, "i": servizio, "name": nome, "active": attiva, "rev": corrente},
                )
                if nome != attuale[2]:
                    await self._evento(
                        conn, attore, TIPO_PRESTAZIONE, servizio, "rinominato", attuale[2], nome
                    )
                if attiva != bool(attuale[3]):
                    await self._evento(
                        conn, attore, TIPO_PRESTAZIONE, servizio, "riattivato" if attiva else "disattivato"
                    )
                if corrente != attuale[5]:
                    await self._evento(conn, attore, TIPO_PRESTAZIONE, servizio, "nuova_revisione")
                await self._audit(conn, attore, A_PRESTAZIONE_MODIFICA, servizio, TIPO_PRESTAZIONE)
            riga = (await conn.execute(_PRESTAZIONE, {"t": attore.tenant_id, "i": servizio})).one()
            return await self._dettaglio_prestazione(conn, attore.tenant_id, servizio, riga)
