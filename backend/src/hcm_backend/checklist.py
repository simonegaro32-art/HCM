"""Checklist giornaliera delle attrezzature (W-REQ-005; REQ-REQ-005, CA-REQ-005-01, TV-REQ-005; HCM-03
BR-EQP-002/003, SC-03-27; HCM-07 §8, DAT-011, DBT-23; HCM-08 `S/checklists`, `M/checklists/daily`,
`M/checklists/{id}/events`; migrazione 0042; DEC-85).

Fonti di una checklist (operatore, sede, giorno di servizio):
- `standard_operatore`: dotazioni standard dell'operatore valide quel giorno (`operator_equipment`);
- `standard_sede`: la checklist della sede valida quel giorno (`site_checklist_standard`), per TUTTO il
  personale che lavora per la sede quel giorno (sede principale fuori dai trasferimenti, destinazione
  durante un trasferimento, W-STA-002);
- `manuale`: extra di quel giorno aggiunti dall'Amministrativo a quell'operatore (`checklist_extra`).
Gli extra derivati dalle visite confermate (SC-03-27, DEC-109) sono la quarta origine `visita`.

Composizione (regola pura `componi`): UNA voce per tipo di dotazione, con tutte le sue origini (DBT-23: lo
standard e l'extra dello stesso tipo sono una sola voce, una sola spunta). Una voce resta finche ha almeno
un'origine; se le fonti cambiano la spunta di una voce ancora pertinente resta (BR-EQP-002).

Rotte dell'hub (`S`, guardia di sede, rilettura con `sedi.verifica_in`), permesso `operativo.risorse.gestire`
(PER-031, D `A*`, A `S`):
- `GET S/checklists/standard` e `PUT S/checklists/standard`: la checklist della sede (insieme di tipi;
  sostituire chiude le righe tolte da oggi e apre le nuove da oggi, giorno locale della sede; un tipo
  disattivato, inesistente o di un'altra azienda: 422 `dotazione_non_disponibile`; lo storico resta);
- `POST S/checklists/extras`: un extra a un operatore per un giorno (oggi o fino a 60 giorni avanti);
  l'operatore deve lavorare per la sede quel giorno (altrimenti 404 uniforme `operatore_non_disponibile`);
  lo stesso extra gia attivo: 409 `extra_gia_presente`;
- `DELETE S/checklists/extras/{id}`: rimuove l'extra (la riga resta con `removed_at`); la spunta gia data
  resta nello storico;
- `GET S/checklists?service_date=`: per ogni operatore attivo che lavora per la sede quel giorno, le voci
  con origini, stato e ultimo controllo, e le MANCANZE (`non_disponibile`): e la segnalazione all'
  Amministrativo (BR-EQP-003), senza alcun annullamento automatico. Sola lettura.

Rotte dell'app (`M`, solo Operatore collegato a un operatore, permesso `operativo.checklist.compilare`,
PER-035 O `P`):
- `GET M/checklists/daily?service_date=` (predefinito: oggi; per D e A sempre un elenco vuoto: nessuna
  checklist personale, stessa risposta in ogni azienda, TV-CFG-006): una checklist per ogni sede dell'ambito
  EFFETTIVO dell'operatore (di norma una sola) per cui lavora quel giorno; allinea le righe materializzate
  alle fonti (crea testata, voci e origini mancanti e chiude le origini non piu valide), poi restituisce le
  voci pertinenti con stato e `revision`. Giorni ammessi: da ieri a 7 giorni avanti.
- `POST M/checklists/{id}/events`: la spunta di UNA voce (`disponibile` o `non_disponibile`) con
  `client_event_id` (idempotente: stesso id e stessi dati = stesso esito anche ripetuto; dati diversi 409
  `evento_duplicato`) e la `revision` della voce vista dal telefono (diversa: 409 `voce_cambiata`, si
  rilegge). Solo per la checklist propria, della sede dell'ambito effettivo, di oggi o di ieri; una voce non
  piu pertinente: 409 `voce_non_pertinente`. Ripetere la stessa spunta con un nuovo id e un nuovo controllo
  (nuovo evento e nuova `revision`).

Dati: audit con soli codici e UUID; nessun nome in audit, eventi o errori. Nessuna quantita, numero di serie
o magazzino (DAT-011).
"""

from __future__ import annotations

import uuid
import zoneinfo
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Mapping
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, permessi
from hcm_backend.realtime import Sessione
from hcm_backend.turni import _ASSEGNAZIONI, _BLOCCA, _FUSO, confini_giorno, intervalli_effettivi

CH_RISORSE = "operativo.risorse.gestire"  # PER-031 (D `A*`, A `S`, O `-`)
CH_CHECKLIST = "operativo.checklist.compilare"  # PER-035 (D `-`, A `-`, O `P`)
TIPO = "daily_checklist"

A_STANDARD_LEGGI = "checklist.standard_lettura"
A_STANDARD = "checklist.standard_sostituita"
A_EXTRA = "checklist.extra_aggiunto"
A_EXTRA_RIMOSSO = "checklist.extra_rimosso"
A_ESITI = "checklist.esiti_lettura"
A_GIORNO = "checklist.giorno_lettura"
A_SPUNTA = "checklist.spunta"

M_DOTAZIONE = "dotazione_non_disponibile"
M_OPERATORE = "operatore_non_disponibile"
M_GIORNO = "giorno_non_ammesso"
M_EXTRA = "extra_non_trovato"
M_CHECKLIST = "checklist_non_trovata"
M_GIA = "extra_gia_presente"
M_NON_PERTINENTE = "voce_non_pertinente"
M_CAMBIATA = "voce_cambiata"
M_DUPLICATO = "evento_duplicato"
M_STATO = "stato_cambiato"

Origine = Literal["standard_operatore", "standard_sede", "manuale", "visita"]
Stato = Literal["non_controllato", "disponibile", "non_disponibile"]
Spunta = Literal["disponibile", "non_disponibile"]
ORDINE_ORIGINI: tuple[Origine, ...] = ("standard_operatore", "standard_sede", "manuale", "visita")

GIORNI_EXTRA = 60  # un extra si prepara fino a 60 giorni avanti (DEC-85)
GIORNI_ESITI_INDIETRO = 30  # l'hub legge gli esiti fino a 30 giorni fa
GIORNI_APP_AVANTI = 7  # l'app vede la checklist fino a 7 giorni avanti
GIORNI_SPUNTA_INDIETRO = 1  # la spunta vale per oggi e, inviata in ritardo dal telefono, per ieri


class ExtraGiaPresente(account.ConflittoRisorsa):
    voce = (M_GIA, "Lo stesso extra e gia presente per quell'operatore e quel giorno")


class VoceNonPertinente(account.ConflittoRisorsa):
    voce = (M_NON_PERTINENTE, "La voce non fa piu parte della checklist")


class VoceCambiata(account.ConflittoRisorsa):
    voce = (M_CAMBIATA, "La voce e stata aggiornata: rileggere la checklist")


class EventoDuplicato(account.ConflittoRisorsa):
    voce = (M_DUPLICATO, "Lo stesso invio e gia stato registrato con dati diversi")


# --- Regola pura -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Fonti:
    """Origini di ogni tipo di dotazione per una checklist: tipo -> origini; `extra`: tipo -> id degli extra
    manuali attivi (un extra per tipo e giorno: indice unico); `visite`: tipo -> occorrenze confermate del
    giorno che lo richiedono (DEC-109)."""

    origini: Mapping[uuid.UUID, frozenset[Origine]]
    extra: Mapping[uuid.UUID, uuid.UUID] = field(default_factory=dict)
    visite: Mapping[uuid.UUID, frozenset[uuid.UUID]] = field(default_factory=dict)


@dataclass(frozen=True)
class StatoVoce:
    item_id: uuid.UUID
    stato: Stato
    controllata_il: datetime | None
    revisione: int


@dataclass(frozen=True)
class VoceComposta:
    tipo: uuid.UUID
    origini: tuple[Origine, ...]
    stato: Stato
    controllata_il: datetime | None
    item_id: uuid.UUID | None
    revisione: int


def fonti_da(
    standard_operatore: Iterable[uuid.UUID],
    standard_sede: Iterable[uuid.UUID],
    extra: Iterable[tuple[uuid.UUID, uuid.UUID]],
    visite: Iterable[tuple[uuid.UUID, uuid.UUID]] = (),
) -> Fonti:
    """Riunisce le quattro fonti per tipo (`extra`: coppie (id dell'extra, tipo);
    `visite`: (occorrenza, tipo))."""
    origini: dict[uuid.UUID, set[Origine]] = {}
    for t in standard_operatore:
        origini.setdefault(t, set()).add("standard_operatore")
    for t in standard_sede:
        origini.setdefault(t, set()).add("standard_sede")
    per_tipo: dict[uuid.UUID, uuid.UUID] = {}
    for e, t in extra:
        origini.setdefault(t, set()).add("manuale")
        per_tipo[t] = e
    per_visita: dict[uuid.UUID, set[uuid.UUID]] = {}
    for o, t in visite:
        origini.setdefault(t, set()).add("visita")
        per_visita.setdefault(t, set()).add(o)
    return Fonti(
        {t: frozenset(v) for t, v in origini.items()},
        per_tipo,
        {t: frozenset(v) for t, v in per_visita.items()},
    )


def componi(
    fonti: Fonti, stati: Mapping[uuid.UUID, StatoVoce], *, storico: bool = False
) -> list[VoceComposta]:
    """Una voce per tipo pertinente (almeno un'origine), con lo stato gia registrato per quel tipo (spunta
    preservata) o `non_controllato`. Tipi con uno stato ma senza origini non compaiono, salvo `storico`:
    allora compaiono, senza origini, le voci gia spuntate, perche una mancanza dichiarata resti visibile in
    sede anche dopo il cambio delle fonti (BR-EQP-003). Ordine stabile per id del tipo."""
    esito: list[VoceComposta] = []
    tipi = set(fonti.origini)
    if storico:
        tipi |= {t for t, s in stati.items() if s.stato != "non_controllato"}
    for tipo in sorted(tipi, key=str):
        origini = tuple(o for o in ORDINE_ORIGINI if o in fonti.origini.get(tipo, frozenset()))
        if not origini and not storico:
            continue
        s = stati.get(tipo)
        esito.append(
            VoceComposta(
                tipo=tipo,
                origini=origini,
                stato=s.stato if s else "non_controllato",
                controllata_il=s.controllata_il if s else None,
                item_id=s.item_id if s else None,
                revisione=s.revisione if s else 1,
            )
        )
    return esito


# --- Modelli ---------------------------------------------------------------------------------------------


class SostituisciStandard(BaseModel):
    """Corpo di `PUT S/checklists/standard`: l'insieme dei tipi (anche vuoto, senza doppioni)."""

    model_config = ConfigDict(extra="forbid")

    equipment_type_ids: list[uuid.UUID] = Field(max_length=200)


class VoceStandard(BaseModel):
    equipment_type_id: uuid.UUID
    code: str
    label: str
    type_active: bool
    since: date = Field(description="Giorno della sede da cui la voce fa parte della checklist della sede")


class ChecklistStandard(BaseModel):
    site_id: uuid.UUID
    items: list[VoceStandard]


class NuovoExtra(BaseModel):
    """Corpo di `POST S/checklists/extras`."""

    model_config = ConfigDict(extra="forbid")

    operator_id: uuid.UUID
    service_date: date = Field(description="Giorno di servizio (data locale della sede)")
    equipment_type_id: uuid.UUID


class Extra(BaseModel):
    id: uuid.UUID
    site_id: uuid.UUID
    operator_id: uuid.UUID
    service_date: date
    equipment_type_id: uuid.UUID
    created_by: uuid.UUID
    created_at: datetime


class VoceChecklist(BaseModel):
    equipment_type_id: uuid.UUID
    code: str
    label: str
    origins: list[Origine] = Field(
        description="Perche la voce c'e: dotazione propria, checklist della sede, extra, visita del giorno"
    )
    status: Stato
    last_checked_at: datetime | None
    item_id: uuid.UUID | None = Field(description="Voce materializzata (assente finche l'app non la apre)")
    revision: int
    extra_id: uuid.UUID | None = Field(description="Extra manuale attivo di questo tipo, se c'e")


class ChecklistOperatore(BaseModel):
    operator_id: uuid.UUID
    code: str
    first_name: str
    last_name: str
    checklist_id: uuid.UUID | None
    items: list[VoceChecklist]
    shortages: int = Field(description="Voci dichiarate non disponibili")


class EsitiSede(BaseModel):
    site_id: uuid.UUID
    service_date: date
    operators: list[ChecklistOperatore]
    shortages: int


class VoceMia(BaseModel):
    item_id: uuid.UUID
    equipment_type_id: uuid.UUID
    label: str
    origins: list[Origine]
    status: Stato
    last_checked_at: datetime | None
    revision: int


class ChecklistMia(BaseModel):
    checklist_id: uuid.UUID
    site_id: uuid.UUID
    site_name: str
    service_date: date
    items: list[VoceMia]


class ChecklistDelGiorno(BaseModel):
    service_date: date
    checklists: list[ChecklistMia]


class NuovaSpunta(BaseModel):
    """Corpo di `POST M/checklists/{id}/events`."""

    model_config = ConfigDict(extra="forbid")

    item_id: uuid.UUID
    status: Spunta
    item_revision: int = Field(ge=1, description="`revision` della voce vista dal telefono")
    client_event_id: uuid.UUID = Field(description="Id generato dal telefono: rende l'invio idempotente")


class EsitoSpunta(BaseModel):
    item: VoceMia
    event_id: uuid.UUID
    shortage: bool = Field(description="Vero se la voce e ora non disponibile (segnalata all'Amministrativo)")


# --- Accesso ai dati -------------------------------------------------------------------------------------

_UUIDS = ARRAY(UUID(as_uuid=True))
_TIPI = text(
    "SELECT id, code, label, active FROM equipment_type WHERE tenant_id = :t AND id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_UUIDS))
_STANDARD = text(
    "SELECT s.equipment_type_id, t.code, t.label, t.active, s.valid_from FROM site_checklist_standard s "
    "JOIN equipment_type t ON t.tenant_id = s.tenant_id AND t.id = s.equipment_type_id "
    "WHERE s.tenant_id = :t AND s.site_id = :s AND s.valid_to IS NULL ORDER BY t.code, t.id"
)
_STANDARD_APERTI = text(
    "SELECT id, equipment_type_id FROM site_checklist_standard "
    "WHERE tenant_id = :t AND site_id = :s AND valid_to IS NULL FOR UPDATE"
)
_STANDARD_CHIUDI = text(
    "UPDATE site_checklist_standard SET valid_to = :oggi, closed_by = :a WHERE tenant_id = :t AND id = :i"
)
_STANDARD_APRI = text(
    "INSERT INTO site_checklist_standard (tenant_id, site_id, equipment_type_id, valid_from, created_by) "
    "VALUES (:t, :s, :tipo, :oggi, :a)"
)
_STANDARD_SEDE_GIORNO = text(
    "SELECT equipment_type_id FROM site_checklist_standard WHERE tenant_id = :t AND site_id = :s "
    "AND valid_from <= :g AND (valid_to IS NULL OR valid_to > :g)"
)
_STANDARD_OPERATORI_GIORNO = text(
    "SELECT operator_id, equipment_type_id FROM operator_equipment WHERE tenant_id = :t "
    "AND operator_id = ANY(:ops) AND valid_from <= :g AND (valid_to IS NULL OR valid_to > :g)"
).bindparams(bindparam("ops", type_=_UUIDS))
_EXTRA_GIORNO = text(
    "SELECT operator_id, id, equipment_type_id FROM checklist_extra WHERE tenant_id = :t AND site_id = :s "
    "AND service_date = :g AND removed_at IS NULL AND operator_id = ANY(:ops)"
).bindparams(bindparam("ops", type_=_UUIDS))
# attrezzature richieste dalle visite confermate del giorno (locale della sede), per OGNI operatore
# assegnato (DEC-109)
_VISITE_GIORNO = text(
    "SELECT DISTINCT a.operator_id, v.occurrence_id, e.equipment_type_id FROM visit v "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id "
    "AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN occurrence_equipment_requirement e ON e.tenant_id = v.tenant_id "
    "AND e.occurrence_id = v.occurrence_id "
    "JOIN site s ON s.tenant_id = v.tenant_id AND s.id = v.site_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.lifecycle_state = 'confermata' "
    "AND a.operator_id = ANY(:ops) "
    "AND g.agreed_start >= (CAST(:g AS date)::timestamp AT TIME ZONE s.timezone) "
    "AND g.agreed_start < ((CAST(:g AS date) + 1)::timestamp AT TIME ZONE s.timezone)"
).bindparams(bindparam("ops", type_=_UUIDS))
_EXTRA_COLONNE = "id, site_id, operator_id, service_date, equipment_type_id, created_by, created_at"
_EXTRA_CREA = text(
    "INSERT INTO checklist_extra (tenant_id, site_id, operator_id, service_date, equipment_type_id, "  # noqa: S608
    f"created_by) VALUES (:t, :s, :o, :g, :tipo, :a) RETURNING {_EXTRA_COLONNE}"
)
_EXTRA_PER_ID = text(
    f"SELECT {_EXTRA_COLONNE}, removed_at FROM checklist_extra "  # noqa: S608
    "WHERE tenant_id = :t AND site_id = :s AND id = :i FOR UPDATE"
)
_EXTRA_RIMUOVI = text(
    "UPDATE checklist_extra SET removed_at = clock_timestamp(), removed_by = :a "
    "WHERE tenant_id = :t AND id = :i"
)
_CANDIDATI = text(
    "SELECT o.id, o.main_site_id, o.code, o.first_name, o.last_name FROM operator o "
    "WHERE o.tenant_id = :t AND o.status = 'attivo' AND (o.main_site_id = :s OR EXISTS ("
    "SELECT 1 FROM operator_site_assignment a WHERE a.tenant_id = o.tenant_id AND a.operator_id = o.id "
    "AND a.destination_site_id = :s AND a.cancelled_at IS NULL "
    "AND a.period && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)'))) "
    "ORDER BY o.code, o.id"
)
_OPERATORE = text(
    "SELECT o.id, o.main_site_id, o.code, o.first_name, o.last_name FROM operator o "
    "WHERE o.tenant_id = :t AND o.id = :o AND o.status = 'attivo'"
)
_OPERATORE_DI_ACCOUNT = text(
    "SELECT o.id, o.main_site_id, o.code, o.first_name, o.last_name FROM account a "
    "JOIN operator o ON o.tenant_id = a.tenant_id AND o.id = a.operator_id "
    "WHERE a.tenant_id = :t AND a.id = :a AND o.status = 'attivo'"
)
_SEDE = text("SELECT name, timezone FROM site WHERE tenant_id = :t AND id = :s")
_CHECKLIST = text(
    "SELECT id FROM daily_checklist WHERE tenant_id = :t AND operator_id = :o AND site_id = :s "
    "AND service_date = :g"
)
_CHECKLIST_CREA = text(
    "INSERT INTO daily_checklist (tenant_id, site_id, operator_id, service_date) VALUES (:t, :s, :o, :g) "
    "ON CONFLICT (tenant_id, operator_id, site_id, service_date) DO NOTHING"
)
_CHECKLIST_PER_ID = text(
    "SELECT id, site_id, operator_id, service_date FROM daily_checklist WHERE tenant_id = :t AND id = :i"
)
_CHECKLIST_GIORNO = text(
    "SELECT operator_id, id FROM daily_checklist WHERE tenant_id = :t AND site_id = :s AND service_date = :g"
)
_VOCI = text(
    "SELECT c.operator_id, i.equipment_type_id, i.id, i.current_status, i.last_checked_at, i.revision "
    "FROM daily_checklist_item i JOIN daily_checklist c "
    "ON c.tenant_id = i.tenant_id AND c.id = i.checklist_id "
    "WHERE c.tenant_id = :t AND c.id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_UUIDS))
_VOCE_CREA = text(
    "INSERT INTO daily_checklist_item (tenant_id, checklist_id, equipment_type_id) VALUES (:t, :c, :tipo) "
    "ON CONFLICT (tenant_id, checklist_id, equipment_type_id) DO NOTHING"
)
_VOCE_PER_ID = text(
    "SELECT id, checklist_id, equipment_type_id, current_status, last_checked_at, revision "
    "FROM daily_checklist_item WHERE tenant_id = :t AND id = :i FOR UPDATE"
)
_VOCE_SPUNTA = text(
    "UPDATE daily_checklist_item SET current_status = :stato, last_checked_at = clock_timestamp(), "
    "revision = revision + 1 WHERE tenant_id = :t AND id = :i "
    "RETURNING current_status, last_checked_at, revision"
)
_ORIGINI = text(
    "SELECT o.id, o.checklist_item_id, o.origin_kind, o.manual_reference, o.occurrence_id "
    "FROM checklist_item_origin o "
    "JOIN daily_checklist_item i ON i.tenant_id = o.tenant_id AND i.id = o.checklist_item_id "
    "WHERE o.tenant_id = :t AND i.checklist_id = :c AND o.removed_at IS NULL"
)
_ORIGINE_CREA = text(
    "INSERT INTO checklist_item_origin (tenant_id, checklist_item_id, origin_kind, manual_reference, "
    "occurrence_id) "
    "VALUES (:t, :i, :k, :m, :o)"
)
_ORIGINE_CHIUDI = text(
    "UPDATE checklist_item_origin SET removed_at = clock_timestamp() WHERE tenant_id = :t AND id = :i"
)
_EVENTO_CREA = text(
    "INSERT INTO checklist_event (tenant_id, checklist_item_id, actor_account_id, previous_status, "
    "new_status, "
    "client_event_id) VALUES (:t, :i, :a, :prima, :stato, :cid) RETURNING id"
)
# spunta fatta senza rete: l'istante e quello del telefono, gia riportato all'ora del server (0060)
_EVENTO_CREA_SENZA_RETE = text(
    "INSERT INTO checklist_event (tenant_id, checklist_item_id, actor_account_id, previous_status, "
    "new_status, client_event_id, occurred_at, received_at) "
    "VALUES (:t, :i, :a, :prima, :stato, :cid, :ora, :ricevuta)"
)
_EVENTO_PER_CLIENTE = text(
    "SELECT e.id, e.checklist_item_id, e.new_status, e.actor_account_id, i.checklist_id "
    "FROM checklist_event e "
    "JOIN daily_checklist_item i ON i.tenant_id = e.tenant_id AND i.id = e.checklist_item_id "
    "WHERE e.tenant_id = :t AND e.client_event_id = :cid"
)
_ULTIMO_EVENTO = text(
    "SELECT id FROM checklist_event WHERE tenant_id = :t AND checklist_item_id = :i "
    "ORDER BY occurred_at DESC, id DESC LIMIT 1"
)


def _blocco_sede(attore: identita.Attore, sede: uuid.UUID) -> dict[str, str]:
    """Stesso lock di turni e trasferimenti: chi lavora per la sede quel giorno non cambia sotto di noi."""
    return {"chiave": f"trasferimenti:{attore.tenant_id}:{sede}"}


TENTATIVI_FONTI = 3


class ServizioChecklist:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    @asynccontextmanager
    async def scrittura(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        """Transazione con audit di ogni negazione dopo il rollback. Le rotte `S` rileggono la sede con
        `sedi.verifica_in` su questa connessione; le rotte `M` ricaricano l'attore con `_operatore_m`."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    # --- supporto ---

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        bersaglio: uuid.UUID,
        sede: uuid.UUID,
        chiave: str,
    ) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", bersaglio, [sede], oggetto=chiave, tipo=TIPO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_RISORSE, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_RISORSE)

    async def _oggi(self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID) -> date:
        fuso = (await conn.execute(_FUSO, {"t": attore.tenant_id, "s": sede})).scalar_one()
        return self.orologio().astimezone(zoneinfo.ZoneInfo(str(fuso))).date()

    @staticmethod
    async def _confini(
        conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, giorno: date
    ) -> tuple[datetime, datetime]:
        fuso = (await conn.execute(_FUSO, {"t": attore.tenant_id, "s": sede})).scalar_one()
        return confini_giorno(giorno, zoneinfo.ZoneInfo(str(fuso)))

    @staticmethod
    async def _lavora_per(
        conn: AsyncConnection,
        attore: identita.Attore,
        operatore: uuid.UUID,
        principale: uuid.UUID,
        sede: uuid.UUID,
        giorno: tuple[datetime, datetime],
    ) -> bool:
        assegnazioni = [
            (r[0], r[1], r[2])
            for r in await conn.execute(
                _ASSEGNAZIONI, {"t": attore.tenant_id, "o": operatore, "da": giorno[0], "a": giorno[1]}
            )
        ]
        return bool(intervalli_effettivi(principale, assegnazioni, giorno, sede))

    async def _tipi(
        self, conn: AsyncConnection, attore: identita.Attore, ids: Iterable[uuid.UUID]
    ) -> dict[uuid.UUID, tuple[str, str, bool]]:
        elenco = list(set(ids))
        if not elenco:
            return {}
        righe = await conn.execute(_TIPI, {"t": attore.tenant_id, "ids": elenco})
        return {r[0]: (str(r[1]), str(r[2]), bool(r[3])) for r in righe}

    async def _fonti(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        giorno: date,
        operatori: list[uuid.UUID],
    ) -> dict[uuid.UUID, Fonti]:
        t = attore.tenant_id
        sede_std = [r[0] for r in await conn.execute(_STANDARD_SEDE_GIORNO, {"t": t, "s": sede, "g": giorno})]
        propri: dict[uuid.UUID, list[uuid.UUID]] = {o: [] for o in operatori}
        extra: dict[uuid.UUID, list[tuple[uuid.UUID, uuid.UUID]]] = {o: [] for o in operatori}
        visite: dict[uuid.UUID, list[tuple[uuid.UUID, uuid.UUID]]] = {o: [] for o in operatori}
        if operatori:
            for r in await conn.execute(_VISITE_GIORNO, {"t": t, "s": sede, "g": giorno, "ops": operatori}):
                visite[r[0]].append((r[1], r[2]))
            for r in await conn.execute(_STANDARD_OPERATORI_GIORNO, {"t": t, "ops": operatori, "g": giorno}):
                propri[r[0]].append(r[1])
            for r in await conn.execute(_EXTRA_GIORNO, {"t": t, "s": sede, "g": giorno, "ops": operatori}):
                extra[r[0]].append((r[1], r[2]))
        return {o: fonti_da(propri[o], sede_std, extra[o], visite[o]) for o in operatori}

    # --- checklist della sede ---

    async def standard(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID
    ) -> ChecklistStandard:
        self._consentito(attore, sede)
        righe = await conn.execute(_STANDARD, {"t": attore.tenant_id, "s": sede})
        return ChecklistStandard(
            site_id=sede,
            items=[
                VoceStandard(
                    equipment_type_id=r[0],
                    code=str(r[1]),
                    label=str(r[2]),
                    type_active=bool(r[3]),
                    since=r[4],
                )
                for r in righe
            ],
        )

    async def sostituisci_standard(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, dati: SostituisciStandard
    ) -> ChecklistStandard:
        self._consentito(attore, sede)
        voluti = set(dati.equipment_type_ids)
        if len(voluti) != len(dati.equipment_type_ids):
            raise account.RichiestaNonValida(M_DOTAZIONE, None, {sede}, CH_RISORSE, "equipment_type_ids")
        await conn.execute(_BLOCCA, {"chiave": f"checklist_sede:{attore.tenant_id}:{sede}"})
        aperti = {
            r[1]: r[0] for r in await conn.execute(_STANDARD_APERTI, {"t": attore.tenant_id, "s": sede})
        }
        nuovi = voluti - set(aperti)
        tolti = set(aperti) - voluti
        if nuovi:
            tipi = await self._tipi(conn, attore, nuovi)
            if any(t not in tipi or not tipi[t][2] for t in nuovi):
                raise account.RichiestaNonValida(M_DOTAZIONE, None, {sede}, CH_RISORSE, "equipment_type_ids")
        if not nuovi and not tolti:
            return await self.standard(conn, attore, sede)  # nessuna modifica effettiva
        oggi = await self._oggi(conn, attore, sede)
        try:
            async with conn.begin_nested():
                for tipo in sorted(tolti, key=str):
                    await conn.execute(
                        _STANDARD_CHIUDI,
                        {"t": attore.tenant_id, "i": aperti[tipo], "oggi": oggi, "a": attore.account_id},
                    )
                for tipo in sorted(nuovi, key=str):
                    await conn.execute(
                        _STANDARD_APRI,
                        {
                            "t": attore.tenant_id,
                            "s": sede,
                            "tipo": tipo,
                            "oggi": oggi,
                            "a": attore.account_id,
                        },
                    )
        except IntegrityError as exc:  # tipo disattivato nel frattempo (trigger): mai un 500
            raise account.RichiestaNonValida(
                M_DOTAZIONE, None, {sede}, CH_RISORSE, "equipment_type_ids"
            ) from exc
        await self._audit(conn, attore, A_STANDARD, sede, sede, CH_RISORSE)
        return await self.standard(conn, attore, sede)

    # --- extra manuali ---

    async def aggiungi_extra(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, dati: NuovoExtra
    ) -> Extra:
        self._consentito(attore, sede)
        await conn.execute(_BLOCCA, _blocco_sede(attore, sede))
        oggi = await self._oggi(conn, attore, sede)
        if not oggi <= dati.service_date <= oggi + timedelta(days=GIORNI_EXTRA):
            raise account.RichiestaNonValida(M_GIORNO, None, {sede}, CH_RISORSE, "service_date")
        op = (await conn.execute(_OPERATORE, {"t": attore.tenant_id, "o": dati.operator_id})).one_or_none()
        confini = await self._confini(conn, attore, sede, dati.service_date)
        if op is None or not await self._lavora_per(conn, attore, op[0], op[1], sede, confini):
            raise account.NonTrovato(M_OPERATORE, None, {sede}, CH_RISORSE)
        tipi = await self._tipi(conn, attore, [dati.equipment_type_id])
        if dati.equipment_type_id not in tipi or not tipi[dati.equipment_type_id][2]:
            raise account.RichiestaNonValida(M_DOTAZIONE, None, {sede}, CH_RISORSE, "equipment_type_id")
        try:
            async with conn.begin_nested():
                riga = (
                    await conn.execute(
                        _EXTRA_CREA,
                        {
                            "t": attore.tenant_id,
                            "s": sede,
                            "o": dati.operator_id,
                            "g": dati.service_date,
                            "tipo": dati.equipment_type_id,
                            "a": attore.account_id,
                        },
                    )
                ).one()
        except IntegrityError as exc:
            vincolo = str(getattr(getattr(exc.orig, "diag", None), "constraint_name", None) or "")
            if vincolo == "checklist_extra_uno_attivo_key":
                raise ExtraGiaPresente(M_GIA, None, {sede}, CH_RISORSE) from exc
            raise account.RichiestaNonValida(  # tipo disattivato nel frattempo (trigger)
                M_DOTAZIONE, None, {sede}, CH_RISORSE, "equipment_type_id"
            ) from exc
        await self._audit(conn, attore, A_EXTRA, riga[0], sede, CH_RISORSE)
        return Extra(
            id=riga[0],
            site_id=riga[1],
            operator_id=riga[2],
            service_date=riga[3],
            equipment_type_id=riga[4],
            created_by=riga[5],
            created_at=riga[6],
        )

    async def rimuovi_extra(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, extra: uuid.UUID
    ) -> None:
        self._consentito(attore, sede)
        await conn.execute(_BLOCCA, _blocco_sede(attore, sede))
        riga = (
            await conn.execute(_EXTRA_PER_ID, {"t": attore.tenant_id, "s": sede, "i": extra})
        ).one_or_none()
        if riga is None or riga[7] is not None:  # inesistente, altra sede o azienda, gia rimosso: 404
            raise account.NonTrovato(M_EXTRA, None, {sede}, CH_RISORSE)
        if riga[3] < await self._oggi(conn, attore, sede):  # i giorni passati restano come sono
            raise account.RichiestaNonValida(M_GIORNO, None, {sede}, CH_RISORSE, "extra_id")
        await conn.execute(_EXTRA_RIMUOVI, {"t": attore.tenant_id, "i": extra, "a": attore.account_id})
        await self._audit(conn, attore, A_EXTRA_RIMOSSO, extra, sede, CH_RISORSE)

    # --- esiti per l'hub ---

    async def esiti(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, giorno: date | None
    ) -> EsitiSede:
        self._consentito(attore, sede)
        oggi = await self._oggi(conn, attore, sede)
        g = giorno or oggi
        if not oggi - timedelta(days=GIORNI_ESITI_INDIETRO) <= g <= oggi + timedelta(days=GIORNI_EXTRA):
            raise account.RichiestaNonValida(M_GIORNO, None, {sede}, CH_RISORSE, "service_date")
        t = attore.tenant_id
        confini = await self._confini(conn, attore, sede, g)
        candidati = list(
            await conn.execute(_CANDIDATI, {"t": t, "s": sede, "da": confini[0], "a": confini[1]})
        )
        operatori = [r for r in candidati if await self._lavora_per(conn, attore, r[0], r[1], sede, confini)]
        ids = [r[0] for r in operatori]
        fonti = await self._fonti(conn, attore, sede, g, ids)
        checklist = {r[0]: r[1] for r in await conn.execute(_CHECKLIST_GIORNO, {"t": t, "s": sede, "g": g})}
        stati: dict[uuid.UUID, dict[uuid.UUID, StatoVoce]] = {o: {} for o in ids}
        if checklist:
            for r in await conn.execute(_VOCI, {"t": t, "ids": list(checklist.values())}):
                if r[0] in stati:
                    stati[r[0]][r[1]] = StatoVoce(r[2], r[3], r[4], int(r[5]))
        composte = {o: componi(fonti[o], stati[o], storico=True) for o in ids}
        tipi = await self._tipi(conn, attore, (v.tipo for vs in composte.values() for v in vs))
        elenco: list[ChecklistOperatore] = []
        for r in operatori:
            voci = [
                VoceChecklist(
                    equipment_type_id=v.tipo,
                    code=tipi.get(v.tipo, ("", "", False))[0],
                    label=tipi.get(v.tipo, ("", "", False))[1],
                    origins=list(v.origini),
                    status=v.stato,
                    last_checked_at=v.controllata_il,
                    item_id=v.item_id,
                    revision=v.revisione,
                    extra_id=fonti[r[0]].extra.get(v.tipo),
                )
                for v in composte[r[0]]
            ]
            elenco.append(
                ChecklistOperatore(
                    operator_id=r[0],
                    code=str(r[2]),
                    first_name=str(r[3]),
                    last_name=str(r[4]),
                    checklist_id=checklist.get(r[0]),
                    items=voci,
                    shortages=sum(1 for v in voci if v.status == "non_disponibile"),
                )
            )
        return EsitiSede(
            site_id=sede, service_date=g, operators=elenco, shortages=sum(o.shortages for o in elenco)
        )

    # --- app dell'Operatore ---

    async def _operatore_m(
        self, conn: AsyncConnection, sessione: Sessione, gia: identita.Attore | None = None
    ) -> tuple[identita.Attore, Any]:
        attore = gia or await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        if attore.ruolo != identita.OPERATORE:
            raise account.NonConsentito("ruolo_non_consentito", None, None, CH_CHECKLIST)
        sedi = [s for s in attore.site_ids if permessi.consentito(attore, CH_CHECKLIST, s)]
        if not sedi:
            raise account.NonConsentito("permesso_negato", None, attore.site_ids, CH_CHECKLIST)
        op = (
            await conn.execute(_OPERATORE_DI_ACCOUNT, {"t": attore.tenant_id, "a": attore.account_id})
        ).one_or_none()
        return attore, op

    async def _allinea(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, operatore: uuid.UUID, g: date
    ) -> tuple[uuid.UUID, list[VoceComposta]]:
        """Crea la testata se manca, crea voci e origini delle fonti attuali, chiude le origini non piu
        valide. Restituisce la checklist e le voci pertinenti (tutte materializzate)."""
        t = attore.tenant_id
        await conn.execute(_BLOCCA, {"chiave": f"checklist:{t}:{operatore}:{sede}:{g}"})
        await conn.execute(_CHECKLIST_CREA, {"t": t, "s": sede, "o": operatore, "g": g})
        cid = (await conn.execute(_CHECKLIST, {"t": t, "o": operatore, "s": sede, "g": g})).scalar_one()
        for rimasti in range(TENTATIVI_FONTI - 1, -1, -1):
            try:
                async with conn.begin_nested():
                    return cid, await self._allinea_voci(conn, attore, sede, operatore, g, cid)
            except DBAPIError as exc:
                # una visita annullata o cambiata fra la lettura delle fonti e la scrittura: si rilegge
                if getattr(exc.orig, "sqlstate", None) != "23514" or not rimasti:
                    raise
        raise AssertionError("irraggiungibile")

    async def _allinea_voci(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        g: date,
        cid: uuid.UUID,
    ) -> list[VoceComposta]:
        t = attore.tenant_id
        fonti = (await self._fonti(conn, attore, sede, g, [operatore]))[operatore]
        for tipo in fonti.origini:
            await conn.execute(_VOCE_CREA, {"t": t, "c": cid, "tipo": tipo})
        stati = {
            r[1]: StatoVoce(r[2], r[3], r[4], int(r[5]))
            for r in await conn.execute(_VOCI, {"t": t, "ids": [cid]})
        }
        per_item = {s.item_id: tipo for tipo, s in stati.items()}
        volute: set[tuple[uuid.UUID, str, uuid.UUID | None, uuid.UUID | None]] = set()
        for tipo, origini in fonti.origini.items():
            for k in origini:
                if k == "visita":  # un'origine per ogni visita che la richiede, una sola voce
                    volute |= {(tipo, k, None, o) for o in fonti.visite[tipo]}
                else:
                    volute.add((tipo, k, fonti.extra.get(tipo) if k == "manuale" else None, None))
        for r in await conn.execute(_ORIGINI, {"t": t, "c": cid}):
            tipo = per_item[r[1]]
            origine = (tipo, str(r[2]), r[3], r[4])
            if origine in volute:
                volute.discard(origine)
            else:
                await conn.execute(_ORIGINE_CHIUDI, {"t": t, "i": r[0]})
        for tipo_v, kv, rif, occ in sorted(volute, key=str):
            await conn.execute(
                _ORIGINE_CREA, {"t": t, "i": stati[tipo_v].item_id, "k": kv, "m": rif, "o": occ}
            )
        return componi(fonti, stati)

    async def mia_del_giorno(self, sessione: Sessione, giorno: date | None) -> ChecklistDelGiorno:
        async with self.scrittura(sessione, A_GIORNO) as conn:
            attore = await identita.carica_attore(conn, sessione, self.orologio())
            if attore is None:
                raise account.NonAutenticato("sessione_non_valida")
            if attore.ruolo != identita.OPERATORE:  # D e A non hanno una checklist personale: elenco vuoto
                prima = sorted(attore.site_ids, key=str)[:1]
                g_vuoto = giorno or (
                    await self._oggi(conn, attore, prima[0]) if prima else self.orologio().date()
                )
                return ChecklistDelGiorno(service_date=g_vuoto, checklists=[])
            attore, op = await self._operatore_m(conn, sessione, attore)
            sedi = sorted(
                (s for s in attore.site_ids if permessi.consentito(attore, CH_CHECKLIST, s)), key=str
            )
            elenco: list[ChecklistMia] = []
            g_esito: date | None = giorno
            for sede in sedi:
                oggi = await self._oggi(conn, attore, sede)
                g = giorno or oggi
                g_esito = g
                if (
                    not oggi - timedelta(days=GIORNI_SPUNTA_INDIETRO)
                    <= g
                    <= oggi + timedelta(days=GIORNI_APP_AVANTI)
                ):
                    raise account.RichiestaNonValida(M_GIORNO, None, {sede}, CH_CHECKLIST, "service_date")
                if op is None:
                    continue  # account senza operatore attivo: nessuna checklist
                await conn.execute(_BLOCCA, _blocco_sede(attore, sede))
                confini = await self._confini(conn, attore, sede, g)
                if not await self._lavora_per(conn, attore, op[0], op[1], sede, confini):
                    continue
                cid, voci = await self._allinea(conn, attore, sede, op[0], g)
                tipi = await self._tipi(conn, attore, (v.tipo for v in voci))
                nome = (await conn.execute(_SEDE, {"t": attore.tenant_id, "s": sede})).one()[0]
                elenco.append(
                    ChecklistMia(
                        checklist_id=cid,
                        site_id=sede,
                        site_name=str(nome),
                        service_date=g,
                        items=[_voce_mia(v, tipi) for v in voci],
                    )
                )
            if sedi and op is not None:
                await self._audit(conn, attore, A_GIORNO, op[0], sedi[0], CH_CHECKLIST)
            return ChecklistDelGiorno(service_date=g_esito or self.orologio().date(), checklists=elenco)

    async def spunta(self, sessione: Sessione, checklist: uuid.UUID, dati: NuovaSpunta) -> EsitoSpunta:
        async with self.scrittura(sessione, A_SPUNTA) as conn:
            attore, op = await self._operatore_m(conn, sessione)
            t = attore.tenant_id
            testata = (await conn.execute(_CHECKLIST_PER_ID, {"t": t, "i": checklist})).one_or_none()
            # altrui, di un'altra sede (anche dopo un trasferimento) o inesistente: la stessa risposta
            if (
                testata is None
                or op is None
                or testata[2] != op[0]
                or testata[1] not in attore.site_ids
                or not permessi.consentito(attore, CH_CHECKLIST, testata[1])
            ):
                raise account.NonTrovato(M_CHECKLIST, None, attore.site_ids, CH_CHECKLIST)
            sede, giorno = testata[1], testata[3]
            gia = (await conn.execute(_EVENTO_PER_CLIENTE, {"t": t, "cid": dati.client_event_id})).first()
            if gia is not None:
                return await self._ripetuta(conn, attore, gia, checklist, dati)
            oggi = await self._oggi(conn, attore, sede)
            if not oggi - timedelta(days=GIORNI_SPUNTA_INDIETRO) <= giorno <= oggi:
                raise account.RichiestaNonValida(M_GIORNO, None, {sede}, CH_CHECKLIST, "service_date")
            await conn.execute(_BLOCCA, _blocco_sede(attore, sede))
            confini = await self._confini(conn, attore, sede, giorno)
            if not await self._lavora_per(conn, attore, op[0], op[1], sede, confini):
                raise account.NonTrovato(M_CHECKLIST, None, {sede}, CH_CHECKLIST)
            _, voci = await self._allinea(conn, attore, sede, op[0], giorno)
            voce = next((v for v in voci if v.item_id == dati.item_id), None)
            if voce is None:
                riga = (await conn.execute(_VOCE_PER_ID, {"t": t, "i": dati.item_id})).one_or_none()
                if riga is None or riga[1] != checklist:
                    raise account.NonTrovato(M_CHECKLIST, None, {sede}, CH_CHECKLIST)
                raise VoceNonPertinente(M_NON_PERTINENTE, None, {sede}, CH_CHECKLIST)
            riga = (await conn.execute(_VOCE_PER_ID, {"t": t, "i": dati.item_id})).one()
            if int(riga[5]) != dati.item_revision:
                raise VoceCambiata(M_CAMBIATA, None, {sede}, CH_CHECKLIST)
            try:
                async with conn.begin_nested():
                    evento = (
                        await conn.execute(
                            _EVENTO_CREA,
                            {
                                "t": t,
                                "i": dati.item_id,
                                "a": attore.account_id,
                                "prima": riga[3],
                                "stato": dati.status,
                                "cid": dati.client_event_id,
                            },
                        )
                    ).scalar_one()
                    nuovo = (
                        await conn.execute(_VOCE_SPUNTA, {"t": t, "i": dati.item_id, "stato": dati.status})
                    ).one()
            except IntegrityError as exc:  # stesso invio in parallelo: stesso esito, mai un 500
                gia = (await conn.execute(_EVENTO_PER_CLIENTE, {"t": t, "cid": dati.client_event_id})).first()
                if gia is None:
                    raise account.TransizioneNonValida(M_STATO, None, {sede}, CH_CHECKLIST) from exc
                return await self._ripetuta(conn, attore, gia, checklist, dati)
            await self._audit(conn, attore, A_SPUNTA, dati.item_id, sede, CH_CHECKLIST)
            tipi = await self._tipi(conn, attore, [voce.tipo])
            aggiornata = VoceComposta(
                voce.tipo, voce.origini, nuovo[0], nuovo[1], voce.item_id, int(nuovo[2])
            )
            return EsitoSpunta(
                item=_voce_mia(aggiornata, tipi), event_id=evento, shortage=nuovo[0] == "non_disponibile"
            )

    async def spunta_senza_rete(
        self,
        conn: AsyncConnection,
        sessione: Sessione,
        checklist: uuid.UUID,
        voce: uuid.UUID,
        stato: Spunta,
        cliente: uuid.UUID,
        istanti: tuple[datetime, datetime],
        coperta: Callable[[identita.Attore, uuid.UUID], Awaitable[None]],
    ) -> Literal["applicata", "ripetuta", "superata"]:
        """La spunta fatta senza rete, nella transazione del chiamante (W-OPS-007, DEC-151). `istanti`: quando
        e avvenuta e quando e arrivata. Vale il controllo piu recente: uno piu vecchio di quello presente
        resta solo nella cronologia. `coperta` rifiuta se il titolo offline non la copriva."""
        attore, op = await self._operatore_m(conn, sessione)
        t = attore.tenant_id
        testata = (await conn.execute(_CHECKLIST_PER_ID, {"t": t, "i": checklist})).one_or_none()
        if testata is None or op is None or testata[2] != op[0]:
            raise account.NonTrovato(M_CHECKLIST, None, attore.site_ids, CH_CHECKLIST)

        async def ripetuta() -> bool:
            gia = (await conn.execute(_EVENTO_PER_CLIENTE, {"t": t, "cid": cliente})).first()
            if gia is None:
                return False
            if (gia[1], gia[2], gia[3], gia[4]) != (voce, stato, attore.account_id, checklist):
                raise EventoDuplicato(M_DUPLICATO, None, attore.site_ids, CH_CHECKLIST)
            return True

        if await ripetuta():
            return "ripetuta"
        sede, giorno = testata[1], testata[3]
        if sede not in attore.site_ids or not permessi.consentito(attore, CH_CHECKLIST, sede):
            raise account.NonTrovato(M_CHECKLIST, None, attore.site_ids, CH_CHECKLIST)
        ora, ricevuta = istanti
        await coperta(attore, sede)
        # il giorno si guarda a quando la spunta e stata fatta: il telefono puo ricollegarsi anche dopo
        fuso = zoneinfo.ZoneInfo(str((await conn.execute(_FUSO, {"t": t, "s": sede})).scalar_one()))
        quel_giorno = ora.astimezone(fuso).date()
        if not quel_giorno - timedelta(days=GIORNI_SPUNTA_INDIETRO) <= giorno <= quel_giorno:
            raise account.RichiestaNonValida(M_GIORNO, None, {sede}, CH_CHECKLIST, "service_date")
        await conn.execute(_BLOCCA, _blocco_sede(attore, sede))
        if await ripetuta():  # lo stesso invio in parallelo e passato mentre si aspettava la sede
            return "ripetuta"
        # i giorni passati restano come sono: si allineano alle fonti solo oggi e ieri
        if giorno >= await self._oggi(conn, attore, sede) - timedelta(days=GIORNI_SPUNTA_INDIETRO):
            confini = await self._confini(conn, attore, sede, giorno)
            if not await self._lavora_per(conn, attore, op[0], op[1], sede, confini):
                raise account.NonTrovato(M_CHECKLIST, None, {sede}, CH_CHECKLIST)
            _, voci = await self._allinea(conn, attore, sede, op[0], giorno)
            pertinente = any(v.item_id == voce for v in voci)
        else:
            pertinente = True
        riga = (await conn.execute(_VOCE_PER_ID, {"t": t, "i": voce})).one_or_none()
        if riga is None or riga[1] != checklist:
            raise account.NonTrovato(M_CHECKLIST, None, {sede}, CH_CHECKLIST)
        if not pertinente:
            raise VoceNonPertinente(M_NON_PERTINENTE, None, {sede}, CH_CHECKLIST)
        evento = {
            "t": t, "i": voce, "a": attore.account_id, "prima": riga[3], "stato": stato, "cid": cliente,
            "ora": ora, "ricevuta": ricevuta,
        }  # fmt: skip
        await conn.execute(_EVENTO_CREA_SENZA_RETE, evento)
        superata = riga[4] is not None and riga[4] > ora
        if not superata:
            await conn.execute(_VOCE_SPUNTA, {"t": t, "i": voce, "stato": stato})
        await self._audit(conn, attore, A_SPUNTA, voce, sede, CH_CHECKLIST)
        return "superata" if superata else "applicata"

    async def _ripetuta(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        gia: Any,
        checklist: uuid.UUID,
        dati: NuovaSpunta,
    ) -> EsitoSpunta:
        """Stesso `client_event_id`: stessa voce, stesso stato e stesso autore = lo stesso esito (con lo stato
        attuale della voce); altrimenti 409."""
        if (gia[1], gia[2], gia[3], gia[4]) != (dati.item_id, dati.status, attore.account_id, checklist):
            raise EventoDuplicato(M_DUPLICATO, None, attore.site_ids, CH_CHECKLIST)
        riga = (await conn.execute(_VOCE_PER_ID, {"t": attore.tenant_id, "i": dati.item_id})).one()
        presenti = {
            str(r[2])
            for r in await conn.execute(_ORIGINI, {"t": attore.tenant_id, "c": checklist})
            if r[1] == dati.item_id
        }
        origini = tuple(o for o in ORDINE_ORIGINI if o in presenti)
        tipi = await self._tipi(conn, attore, [riga[2]])
        voce = VoceComposta(riga[2], origini, riga[3], riga[4], riga[0], int(riga[5]))
        return EsitoSpunta(item=_voce_mia(voce, tipi), event_id=gia[0], shortage=riga[3] == "non_disponibile")


def _voce_mia(v: VoceComposta, tipi: Mapping[uuid.UUID, tuple[str, str, bool]]) -> VoceMia:
    if v.item_id is None:  # le voci dell'app sono sempre materializzate da `_allinea`
        raise RuntimeError("voce non materializzata")
    return VoceMia(
        item_id=v.item_id,
        equipment_type_id=v.tipo,
        label=tipi.get(v.tipo, ("", "", False))[1],
        origins=list(v.origini),
        status=v.stato,
        last_checked_at=v.controllata_il,
        revision=v.revisione,
    )
