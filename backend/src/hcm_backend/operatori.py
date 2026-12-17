"""Operatori e qualifiche multiple (W-STA-001; REQ-STA-001, CA-STA-001-01, TV-STA-001; HCM-08 API-008).

HCM-07 DAT-010 (`operator`, `operator_qualification`) e HCM-07:81 (`account.operator_id`); PER-029
`operativo.operatori.gestire` (D `A*`, A `S`, O `-`). Scelte provvisorie D1, D2, D5, D6 della DoR di M05
(`docs/m05/01_DoR_M05.md` §4.1), da confermare dal titolare.

Rotte `S` (`/tenants/{t}/sites/{s}/operators...`): passano dalla guardia di sede (ambito 404 uniforme,
contesto 409, Operatore 403) e il gestore RILEGGE ambito e contesto nella PROPRIA transazione
(`sedi.verifica_in`).

Regole:
- Un operatore appartiene alla sede PRINCIPALE con cui nasce (immutabile) ed e gestibile (anagrafica,
  stato, qualifiche, account) SOLO da essa. Con W-STA-002 (DEC-72, `trasferimenti.py`) la sede EFFETTIVA
  dipende dal tempo: durante un'assegnazione la sede di destinazione lo vede nell'elenco (marcato `in`) e ne
  legge il dettaglio in SOLA LETTURA (senza eventi ne account) per un'assegnazione corrente o futura; la sede
  principale lo vede marcato `out`. `GET S/operators?service_id=&on=` usa la sede effettiva all'istante (oggi:
  adesso; altro giorno: inizio del giorno locale della sede): esclude i trasferiti fuori, include i trasferiti
  dentro. Un operatore fuori da queste regole o di un'altra azienda e per l'attore come uno inesistente: 404
  uniforme (`operatore_non_disponibile`), mai un 403 che lo riveli.
- Permesso: `operativo.operatori.gestire` sulla sede del percorso (deny per sede compresi) per ogni rotta, in
  lettura e in scrittura. Direzione e Amministrativo dell'ambito; l'Operatore non entra (403 dalla guardia).
- CODICE (D2): obbligatorio, scelto dall'azienda, unico per azienda senza distinzione di maiuscole,
  IMMUTABILE (campo `code` in PATCH = 422). Duplicato: 409 uniforme, mai col codice o col nome in risposta.
  Nessuna scelta automatica fra omonimi: due persone con lo stesso nome sono due operatori; la creazione
  SEGNALA gli omonimi della stessa sede (`homonym_operator_ids`, solo UUID) e non li unisce mai.
- Account (D1): l'operatore puo non avere account. Si collega un account Operatore ESISTENTE dell'azienda
  (non disattivato, non gia collegato, con ambito ESATTAMENTE la sede dell'operatore) oppure se ne CREA uno
  nella STESSA transazione con `ServizioAccount.crea_in` (stesse regole, stesso audit, password temporanea
  DEC-53 mostrata una sola volta). Lo si fa alla creazione o con `POST .../operators/{id}/account` (solo se
  l'operatore non ha un account non disattivato). Il collegamento di un account non si cambia (trigger).
  Serve anche `account.ordinari.gestire`. Un account collegato non cambia piu ambito con
  `account.modifica` (422 `ambito_gestito_da_operatore`): l'ambito dell'Operatore e derivato dai trasferimenti
  (`identita.ambito_operatore`).
- Stato: `attivo` o `non_attivo` con motivo (elenco CHIUSO e PROVVISORIO di 4 codici, da confermare dal
  titolare). `non_attivo` non cancella nulla ne cambia le visite (M06); l'operatore non attivo non e
  proponibile. Abilitazione alla guida (D6): vera per default, la modifica resta nello storico.
- Qualifiche: `PUT .../qualifications` SOSTITUISCE l'insieme (idempotente). Le associazioni tolte si CHIUDONO
  (`valid_to` = oggi della sede, escluso), mai si cancellano: lo storico resta. Una qualifica DISATTIVATA non
  si assegna (422 `qualifica_non_disponibile`, stesso codice per inesistente, disattivata e di un'altra
  azienda); quelle gia assegnate restano finche non si tolgono (CA-CFG-007). Il database lo impone con un
  trigger.
- Scritture: `If-Match` = `version` dell'operatore (diversa 412, assente 428); riga bloccata con
  `FOR UPDATE`; nessuna modifica effettiva = nessuna scrittura, nessun evento, nessun incremento di versione.
- Dotazioni standard (W-VEH-006, DEC-76): `PUT .../equipment` (`equipment_type_ids`) SOSTITUISCE l'insieme
  come le qualifiche (stesso permesso, ambito, 404 uniforme, `If-Match`, idempotenza; le tolte si CHIUDONO con
  `valid_to` = oggi della sede). Un tipo inesistente, DISATTIVATO o di un'altra azienda: 422
  `dotazione_non_disponibile`. Nessuna quantita, serie o legame col veicolo (BR-ORG-007). Dettaglio ed elenco
  mostrano `equipment` (associazioni aperte). Con `service_id`, ogni elemento dell'elenco ha
  `missing_equipment`: i tipi richiesti dalla revisione corrente della prestazione e non posseduti alla data
  `on` (`idoneita.dotazioni_mancanti`); e SOLO una segnalazione (BR-EQP-003) e non cambia il filtro. Senza
  `service_id` il campo e SEMPRE presente e vuoto.
- Idoneita: la funzione pura `idoneita` e l'oracolo; `GET .../operators?service_id=` ne applica la regola
  IN SQL (nessun costo per gli scartati) alla revisione CORRENTE di una prestazione ATTIVA (operatore attivo
  che copre almeno un ruolo richiesto alla data `on`); una prestazione disattivata e come inesistente (404).
- Guida (W-STA-007, BR-RES-005): `idoneita.puo_guidare` (attivo E `driving_eligible`) e l'UNICO oracolo del
  futuro ruolo di conducente (W-VEH-003). `?driving_eligible=true|false` filtra con lo stesso predicato
  (abilitazione AZIENDALE, non una preferenza: nessun campo o parametro di preferenza di guida esiste). Il
  filtro di idoneita alla prestazione NON dipende dalla guida: un operatore non autorizzato alla guida resta
  idoneo alla prestazione.

Dati personali: nome e cognome compaiono SOLO nelle risposte della rotta e nella tabella `operator`. Mai in
audit (codici fissi, UUID, chiave di permesso), `operator_event` (codici e UUID), log, outbox o messaggi
d'errore (risposte senza input riflesso).
"""

from __future__ import annotations

import uuid
import zoneinfo
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, idoneita, permessi, sedi
from hcm_backend.account import AccountPubblico
from hcm_backend.cataloghi import CODICE, testo_pulito
from hcm_backend.realtime import Sessione

CH_OPERATORI = "operativo.operatori.gestire"  # PER-029 (D `A*`, A `S`, O `-`)
A_ELENCO = "operatori.elenco"
A_DETTAGLIO = "operatori.dettaglio"
A_CREA = "operatori.crea"
A_MODIFICA = "operatori.modifica"
A_QUALIFICHE = "operatori.qualifiche_sostituisci"
A_DOTAZIONI = "operatori.dotazioni_sostituisci"
A_ACCOUNT_COLLEGA = "operatori.account_collega"  # evento di audit e azione di `POST S/operators/{id}/account`
TIPO = "operator"

M_NON_TROVATO = "operatore_non_disponibile"
M_CODICE_ESISTENTE = "codice_operatore_esistente"
M_ACCOUNT_NON_TROVATO = "account_non_disponibile"
M_ACCOUNT_NON_COLLEGABILE = "account_non_collegabile"
M_ACCOUNT_GIA_COLLEGATO = "account_gia_collegato"
M_OPERATORE_CON_ACCOUNT = "operatore_con_account"
M_QUALIFICA = "qualifica_non_disponibile"  # stesso codice dei cataloghi
M_DOTAZIONE = "dotazione_non_disponibile"
M_PRESTAZIONE = "prestazione_non_disponibile"

LIMITE_PAGINA = 100
MAX_QUALIFICHE = 50
MAX_DOTAZIONI = 50
EVENTI_MASSIMI = 200
_UUIDS = ARRAY(UUID(as_uuid=True))
Stato = Literal["attivo", "non_attivo"]
# Elenco CHIUSO e PROVVISORIO dei motivi di "non attivo" (stile API-TBD-01; DoR M05 D5): da CONFERMARE dal
# titolare. Nessun testo libero; lo impone anche il CHECK della migrazione 0031.
MotivoNonAttivo = Literal["cessazione_rapporto", "sospensione_temporanea", "errore_inserimento", "altro"]

# --- Modelli di ingresso -----------------------------------------------------------------------------


class NuovoAccountOperatore(BaseModel):
    """Account Operatore da creare nella stessa operazione: ambito = la sede principale dell'operatore."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(max_length=128)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)


class CreaOperatore(BaseModel):
    """Corpo di `POST S/operators`. `account_id` (collega) e `new_account` (crea) si escludono a vicenda;
    nessuno dei due = operatore senza account (D1 a)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=32, pattern=CODICE)
    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=120)
    driving_eligible: bool = True
    account_id: uuid.UUID | None = None
    new_account: NuovoAccountOperatore | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _nome(cls, v: str) -> str:
        return testo_pulito(v)

    @model_validator(mode="after")
    def _un_solo_account(self) -> CreaOperatore:
        if self.account_id is not None and self.new_account is not None:
            raise ValueError("account esistente o nuovo, non entrambi")
        return self


class CollegaAccount(BaseModel):
    """Corpo di `POST S/operators/{id}/account`: ESATTAMENTE uno fra `account_id` (collega un account
    Operatore esistente) e `new_account` (lo crea con password temporanea)."""

    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID | None = None
    new_account: NuovoAccountOperatore | None = None

    @model_validator(mode="after")
    def _uno_solo(self) -> CollegaAccount:
        if (self.account_id is None) == (self.new_account is None):
            raise ValueError("account esistente o nuovo: uno solo")
        return self


class ModificaOperatore(BaseModel):
    """Corpo di `PATCH S/operators/{id}`: nome, cognome, guida e/o stato. Il codice e la sede principale non
    cambiano (campo ignoto: 422). Il motivo serve (e solo) per `non_attivo`. Almeno un campo."""

    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, min_length=1, max_length=120)
    last_name: str | None = Field(default=None, min_length=1, max_length=120)
    driving_eligible: bool | None = None
    status: Stato | None = None
    reason_code: MotivoNonAttivo | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _nome(cls, v: str | None) -> str | None:
        return None if v is None else testo_pulito(v)

    @model_validator(mode="after")
    def _coerente(self) -> ModificaOperatore:
        if not self.model_fields_set or all(
            getattr(self, c) is None
            for c in ("first_name", "last_name", "driving_eligible", "status", "reason_code")
        ):
            raise ValueError("nessun campo da modificare")
        if self.status == "non_attivo" and self.reason_code is None:
            raise ValueError("motivo obbligatorio")
        if self.status != "non_attivo" and self.reason_code is not None:
            raise ValueError("motivo ammesso solo per non_attivo")
        return self


class SostituisciQualifiche(BaseModel):
    """Corpo di `PUT S/operators/{id}/qualifications`: l'insieme COMPLETO delle qualifiche (anche vuoto)."""

    model_config = ConfigDict(extra="forbid")

    qualification_ids: list[uuid.UUID] = Field(max_length=MAX_QUALIFICHE)

    @field_validator("qualification_ids")
    @classmethod
    def _senza_doppioni(cls, v: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(v)) != len(v):
            raise ValueError("qualifica ripetuta")
        return v


class SostituisciDotazioni(BaseModel):
    """Corpo di `PUT S/operators/{id}/equipment`: l'insieme COMPLETO dei tipi di dotazione (anche vuoto)."""

    model_config = ConfigDict(extra="forbid")

    equipment_type_ids: list[uuid.UUID] = Field(max_length=MAX_DOTAZIONI)

    @field_validator("equipment_type_ids")
    @classmethod
    def _senza_doppioni(cls, v: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(v)) != len(v):
            raise ValueError("tipo di dotazione ripetuto")
        return v


# --- Modelli di uscita -------------------------------------------------------------------------------


class QualificaAssegnata(BaseModel):
    qualification_id: uuid.UUID
    code: str
    label: str
    valid_from: date


class DotazioneAssegnata(BaseModel):
    equipment_type_id: uuid.UUID
    code: str
    label: str
    valid_from: date


class DotazioneMancante(BaseModel):
    """Tipo richiesto dalla prestazione e non posseduto: solo segnalazione."""

    equipment_type_id: uuid.UUID
    code: str
    label: str
    # tipo disattivato nel catalogo ma ancora richiesto dalla revisione corrente: la mancanza resta segnalata
    # (BR-EQP-003, mai rappresentarla come disponibile) e non si sana assegnandolo (il PUT lo rifiuta)
    type_active: bool


class OperatorePubblico(BaseModel):
    id: uuid.UUID
    code: str
    first_name: str
    last_name: str
    main_site_id: uuid.UUID
    status: Stato
    status_reason_code: MotivoNonAttivo | None
    driving_eligible: bool
    account_id: uuid.UUID | None
    qualifications: list[QualificaAssegnata]
    # W-VEH-006: dotazioni standard aperte OGGI (giorno della sede); `missing_equipment` solo con `service_id`
    # nell'elenco, valutate alla data `on` (con `on` diverso da oggi un tipo può comparire in entrambe);
    # sempre presenti, vuote senza `service_id`: segnalazione, mai esclusione
    equipment: list[DotazioneAssegnata]
    missing_equipment: list[DotazioneMancante]
    version: int
    # W-STA-002: sede effettiva ADESSO (la destinazione durante un'assegnazione) e marcatura rispetto alla
    # sede da cui si guarda: `out` = trasferito fuori da questa sede (e la principale), `in` = di un'altra
    # sede, trasferito qui; `none` altrimenti.
    effective_site_id: uuid.UUID
    transfer: Literal["none", "out", "in"] = "none"


class EventoOperatore(BaseModel):
    """Solo codici e UUID: nessun nome."""

    action: Literal[
        "creato",
        "anagrafica_modificata",
        "stato_cambiato",
        "guida_modificata",
        "qualifiche_aggiornate",
        "account_collegato",
        "dotazioni_aggiornate",
    ]
    actor_account_id: uuid.UUID
    created_at: datetime
    status_after: Stato | None = None
    reason_code: MotivoNonAttivo | None = None
    driving_eligible_after: bool | None = None
    linked_account_id: uuid.UUID | None = None
    added_qualification_ids: list[uuid.UUID] = []
    removed_qualification_ids: list[uuid.UUID] = []
    added_equipment_type_ids: list[uuid.UUID] = []
    removed_equipment_type_ids: list[uuid.UUID] = []


class OperatoreDettaglio(OperatorePubblico):
    events: list[EventoOperatore]


class ElencoOperatori(BaseModel):
    items: list[OperatorePubblico]
    next_cursor: uuid.UUID | None
    as_of: datetime


class OperatoreCreato(BaseModel):
    """Esito della creazione. `account` e `password_temporanea` solo se l'account e stato creato qui (la
    password si mostra UNA volta, mai in log o audit); `homonym_operator_ids`: omonimi della sede, mai
    uniti."""

    operator: OperatorePubblico
    homonym_operator_ids: list[uuid.UUID]
    account: AccountPubblico | None = None
    password_temporanea: str | None = None
    temp_expires_at: datetime | None = None


class AccountCollegato(BaseModel):
    """Esito di `POST S/operators/{id}/account`: `account` e `password_temporanea` solo se l'account e stato
    creato qui (la password si mostra UNA volta, mai in log o audit)."""

    operator: OperatorePubblico
    account: AccountPubblico | None = None
    password_temporanea: str | None = None
    temp_expires_at: datetime | None = None


# --- Accesso ai dati ---------------------------------------------------------------------------------

_COLONNE = (
    "o.id, o.code, o.first_name, o.last_name, o.main_site_id, o.status, o.status_reason_code, "
    "o.driving_eligible, o.version, "
    "(SELECT a.id FROM account a WHERE a.tenant_id = o.tenant_id AND a.operator_id = o.id "
    "AND a.status <> 'disattivato') AS account_id"
)
_PER_ID = text(
    f"SELECT {_COLONNE} FROM operator o "  # noqa: S608
    "WHERE o.tenant_id = :t AND o.main_site_id = :s AND o.id = :i"
)
_PER_ID_BLOCCO = text(
    f"SELECT {_COLONNE} FROM operator o "  # noqa: S608
    "WHERE o.tenant_id = :t AND o.main_site_id = :s AND o.id = :i FOR UPDATE OF o"
)
# Assegnazione non annullata che contiene l'istante `:ora` (al piu una: vincolo di esclusione della 0032)
_CORRENTE = (
    "FROM operator_site_assignment a WHERE a.tenant_id = o.tenant_id AND a.operator_id = o.id "
    "AND a.cancelled_at IS NULL AND a.period @> CAST(:ora AS timestamptz)"
)
_PER_ID_DESTINAZIONE = text(
    f"SELECT {_COLONNE} FROM operator o "  # noqa: S608
    "WHERE o.tenant_id = :t AND o.id = :i AND EXISTS (SELECT 1 FROM operator_site_assignment a "
    "WHERE a.tenant_id = o.tenant_id AND a.operator_id = o.id AND a.destination_site_id = :s "
    "AND a.cancelled_at IS NULL AND upper(a.period) > CAST(:ora AS timestamptz))"
)
_CORRENTI = text(
    "SELECT a.operator_id, a.destination_site_id FROM operator_site_assignment a "
    "WHERE a.tenant_id = :t AND a.operator_id = ANY(:ids) AND a.cancelled_at IS NULL "
    "AND a.period @> CAST(:ora AS timestamptz)"
).bindparams(bindparam("ids", type_=_UUIDS))
_ELENCO = text(
    f"SELECT {_COLONNE} FROM operator o "  # noqa: S608
    # sede effettiva (W-STA-002): della sede principale, salvo (con `effettiva`, cioe per l'idoneita) chi e
    # trasferito fuori all'istante; piu chi vi e trasferito dentro all'istante
    "WHERE o.tenant_id = :t AND ((o.main_site_id = :s AND "
    f"(NOT CAST(:effettiva AS boolean) OR NOT EXISTS (SELECT 1 {_CORRENTE}))) "
    f"OR EXISTS (SELECT 1 {_CORRENTE} AND a.destination_site_id = :s)) "
    "AND (CAST(:stato AS text) IS NULL OR o.status = CAST(:stato AS text)) "
    "AND (CAST(:qualifica AS uuid) IS NULL OR EXISTS (SELECT 1 FROM operator_qualification q "
    "WHERE q.tenant_id = o.tenant_id AND q.operator_id = o.id "
    "AND q.qualification_id = CAST(:qualifica AS uuid) AND q.valid_to IS NULL)) "
    # idoneita (CA-STA-001-01): operatore attivo con una qualifica richiesta ATTIVA al giorno (estremo finale
    # escluso); senza requisiti di qualifica nessun vincolo. Filtro in SQL: il costo non dipende dal numero
    # di operatori scartati e la pagina e di `limite` + 1 righe.
    "AND (CAST(:giorno AS date) IS NULL OR (o.status = 'attivo' AND (CAST(:richieste AS uuid[]) IS NULL "
    "OR EXISTS (SELECT 1 FROM operator_qualification g WHERE g.tenant_id = o.tenant_id "
    "AND g.operator_id = o.id AND g.qualification_id = ANY(CAST(:richieste AS uuid[])) "
    "AND g.valid_from <= CAST(:giorno AS date) "
    "AND (g.valid_to IS NULL OR CAST(:giorno AS date) < g.valid_to))))) "
    # conducente (W-STA-007, BR-RES-005): stesso predicato di `idoneita.puo_guidare`; indipendente dal filtro
    # di idoneita alla prestazione (nessun legame fra i due)
    "AND (CAST(:guida AS boolean) IS NULL "
    "OR (o.status = 'attivo' AND o.driving_eligible) = CAST(:guida AS boolean)) "
    "AND (CAST(:cursore AS uuid) IS NULL OR o.id > CAST(:cursore AS uuid)) ORDER BY o.id LIMIT :limite"
).bindparams(bindparam("richieste", type_=_UUIDS))
_SEDE = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_APERTE = text(
    "SELECT oq.operator_id, oq.qualification_id, q.code, q.label, oq.valid_from "
    "FROM operator_qualification oq JOIN qualification q "
    "ON q.tenant_id = oq.tenant_id AND q.id = oq.qualification_id "
    "WHERE oq.tenant_id = :t AND oq.operator_id = ANY(:ids) AND oq.valid_to IS NULL "
    "ORDER BY lower(q.code), q.id"
).bindparams(bindparam("ids", type_=_UUIDS))
_APERTE_DOTAZIONI = text(
    "SELECT oe.operator_id, oe.equipment_type_id, t.code, t.label, oe.valid_from "
    "FROM operator_equipment oe JOIN equipment_type t "
    "ON t.tenant_id = oe.tenant_id AND t.id = oe.equipment_type_id "
    "WHERE oe.tenant_id = :t AND oe.operator_id = ANY(:ids) AND oe.valid_to IS NULL "
    "ORDER BY lower(t.code), t.id"
).bindparams(bindparam("ids", type_=_UUIDS))
# associazioni (anche chiuse o future) dei tipi richiesti: la funzione pura `dotazioni_mancanti` le giudica
_DOTAZIONI_ALLA_DATA = text(
    "SELECT operator_id, equipment_type_id, valid_from, valid_to FROM operator_equipment "
    "WHERE tenant_id = :t AND operator_id = ANY(:ids) AND equipment_type_id = ANY(:tipi)"
).bindparams(bindparam("ids", type_=_UUIDS), bindparam("tipi", type_=_UUIDS))
_DOTAZIONI_RICHIESTE = text(
    "SELECT DISTINCT t.id, t.code, t.label, t.active FROM service_catalog s "
    "JOIN service_equipment_requirement e ON e.tenant_id = s.tenant_id "
    "AND e.service_revision_id = s.current_revision_id "
    "JOIN equipment_type t ON t.tenant_id = e.tenant_id AND t.id = e.equipment_type_id "
    "WHERE s.tenant_id = :t AND s.id = :sid ORDER BY t.id"
)
_TIPI_ATTIVI = text(
    "SELECT id FROM equipment_type WHERE tenant_id = :t AND id = ANY(:ids) AND active ORDER BY id FOR SHARE"
).bindparams(bindparam("ids", type_=_UUIDS))
_ATTIVE = text(
    "SELECT id FROM qualification WHERE tenant_id = :t AND id = ANY(:ids) AND active ORDER BY id FOR SHARE"
).bindparams(bindparam("ids", type_=_UUIDS))
_REQUISITI = text(
    "SELECT r.qualification_id, r.count FROM service_catalog s "
    "JOIN service_role_requirement r ON r.tenant_id = s.tenant_id "
    "AND r.service_revision_id = s.current_revision_id "
    "WHERE s.tenant_id = :t AND s.id = :sid"
)
# una prestazione DISATTIVATA non si propone (scelta provvisoria): per l'idoneita e come inesistente
_PRESTAZIONE = text("SELECT 1 FROM service_catalog WHERE tenant_id = :t AND id = :sid AND active")
_OMONIMI = text(
    "SELECT id FROM operator WHERE tenant_id = :t AND main_site_id = :s "
    "AND lower(first_name) = lower(:f) AND lower(last_name) = lower(:l) ORDER BY id"
)
_CREA = text(
    "INSERT INTO operator (tenant_id, code, first_name, last_name, main_site_id, driving_eligible) "
    "VALUES (:t, :code, :f, :l, :s, :guida) RETURNING id"
)
_AGGIORNA = text(
    "UPDATE operator SET first_name = :f, last_name = :l, status = :stato, status_reason_code = :motivo, "
    "driving_eligible = :guida WHERE tenant_id = :t AND id = :i"
)
_APRI = text(
    "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, valid_from, created_by) "
    "VALUES (:t, :o, :q, :da, :a)"
)
_CHIUDI = text(
    "UPDATE operator_qualification SET valid_to = :a_data, closed_by = :a WHERE tenant_id = :t "
    "AND operator_id = :o AND qualification_id = ANY(:ids) AND valid_to IS NULL"
).bindparams(bindparam("ids", type_=_UUIDS))
_APRI_DOTAZIONE = text(
    "INSERT INTO operator_equipment (tenant_id, operator_id, equipment_type_id, valid_from, created_by) "
    "VALUES (:t, :o, :q, :da, :a)"
)
_CHIUDI_DOTAZIONI = text(
    "UPDATE operator_equipment SET valid_to = :a_data, closed_by = :a WHERE tenant_id = :t "
    "AND operator_id = :o AND equipment_type_id = ANY(:ids) AND valid_to IS NULL"
).bindparams(bindparam("ids", type_=_UUIDS))
_EVENTO = text(
    "INSERT INTO operator_event (tenant_id, operator_id, action, actor_account_id, status_after, "
    "reason_code, driving_eligible_after, linked_account_id, added_qualification_ids, "
    "removed_qualification_ids, added_equipment_type_ids, removed_equipment_type_ids) "
    "VALUES (:t, :o, :azione, :a, :stato, :motivo, :guida, :account, :aggiunte, :tolte, "
    ":aggiunte_dot, :tolte_dot)"
).bindparams(
    bindparam("aggiunte", type_=_UUIDS),
    bindparam("tolte", type_=_UUIDS),
    bindparam("aggiunte_dot", type_=_UUIDS),
    bindparam("tolte_dot", type_=_UUIDS),
)
_EVENTI = text(
    "SELECT action, actor_account_id, created_at, status_after, reason_code, driving_eligible_after, "
    "linked_account_id, added_qualification_ids, removed_qualification_ids, added_equipment_type_ids, "
    "removed_equipment_type_ids FROM ("
    "SELECT * FROM operator_event WHERE tenant_id = :t AND operator_id = :o "
    "ORDER BY created_at DESC, id DESC LIMIT :n) e ORDER BY created_at, id"
)
_ACCOUNT = text(
    "SELECT a.role_code, a.status, a.operator_id, "
    "COALESCE((SELECT array_agg(s.site_id ORDER BY s.site_id) FROM account_site_scope s "
    "WHERE s.tenant_id = a.tenant_id AND s.account_id = a.id AND s.revoked_at IS NULL), '{}') "
    "FROM account a WHERE a.tenant_id = :t AND a.id = :a FOR NO KEY UPDATE OF a"
)
_COLLEGA = text(
    "UPDATE account SET operator_id = :o, version = version + 1, updated_at = :now, updated_by = :actor "
    "WHERE tenant_id = :t AND id = :a"
)


def _operatore(
    riga: Any,
    qualifiche: list[QualificaAssegnata],
    sede: uuid.UUID | None = None,
    corrente: uuid.UUID | None = None,
    dotazioni: list[DotazioneAssegnata] | None = None,
    mancanti: list[DotazioneMancante] | None = None,
) -> OperatorePubblico:
    """`sede` = la sede da cui si guarda; `corrente` = destinazione dell'assegnazione in corso adesso."""
    estraneo = sede is not None and riga[4] != sede  # visto dalla destinazione: nessun account
    return OperatorePubblico(
        id=riga[0],
        code=str(riga[1]),
        first_name=str(riga[2]),
        last_name=str(riga[3]),
        main_site_id=riga[4],
        status=riga[5],
        status_reason_code=riga[6],
        driving_eligible=bool(riga[7]),
        version=int(riga[8]),
        account_id=None if estraneo else riga[9],
        qualifications=qualifiche,
        equipment=dotazioni or [],
        missing_equipment=mancanti or [],
        effective_site_id=corrente if corrente is not None else riga[4],
        transfer="in" if estraneo else ("out" if corrente is not None and riga[4] == sede else "none"),
    )


def _evento(riga: Any) -> EventoOperatore:
    return EventoOperatore(
        action=riga[0],
        actor_account_id=riga[1],
        created_at=riga[2],
        status_after=riga[3],
        reason_code=riga[4],
        driving_eligible_after=riga[5],
        linked_account_id=riga[6],
        added_qualification_ids=list(riga[7] or []),
        removed_qualification_ids=list(riga[8] or []),
        added_equipment_type_ids=list(riga[9] or []),
        removed_equipment_type_ids=list(riga[10] or []),
    )


async def _correnti(
    conn: AsyncConnection, tenant: uuid.UUID, ids: list[uuid.UUID], ora: datetime
) -> dict[uuid.UUID, uuid.UUID]:
    """Operatore -> sede di destinazione dell'assegnazione in corso all'istante `ora`."""
    if not ids:
        return {}
    return {r[0]: r[1] for r in await conn.execute(_CORRENTI, {"t": tenant, "ids": ids, "ora": ora})}


async def _aperte(
    conn: AsyncConnection, tenant: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[QualificaAssegnata]]:
    trovate: dict[uuid.UUID, list[QualificaAssegnata]] = {}
    if not ids:
        return trovate
    for r in await conn.execute(_APERTE, {"t": tenant, "ids": ids}):
        trovate.setdefault(r[0], []).append(
            QualificaAssegnata(qualification_id=r[1], code=str(r[2]), label=str(r[3]), valid_from=r[4])
        )
    return trovate


async def _aperte_dotazioni(
    conn: AsyncConnection, tenant: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[DotazioneAssegnata]]:
    trovate: dict[uuid.UUID, list[DotazioneAssegnata]] = {}
    if not ids:
        return trovate
    for r in await conn.execute(_APERTE_DOTAZIONI, {"t": tenant, "ids": ids}):
        trovate.setdefault(r[0], []).append(
            DotazioneAssegnata(equipment_type_id=r[1], code=str(r[2]), label=str(r[3]), valid_from=r[4])
        )
    return trovate


async def _mancanti(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    ids: list[uuid.UUID],
    prestazione: uuid.UUID,
    giorno: date,
) -> dict[uuid.UUID, list[DotazioneMancante]]:
    """Per operatore, i tipi richiesti dalla revisione corrente della prestazione e non posseduti al giorno.
    Solo segnalazione (`idoneita.dotazioni_mancanti`): non filtra nessuno."""
    richieste = {
        r[0]: DotazioneMancante(
            equipment_type_id=r[0], code=str(r[1]), label=str(r[2]), type_active=bool(r[3])
        )
        for r in await conn.execute(_DOTAZIONI_RICHIESTE, {"t": tenant, "sid": prestazione})
    }
    if not richieste or not ids:
        return {}
    possedute: dict[uuid.UUID, list[idoneita.DotazioneOperatore]] = {}
    for r in await conn.execute(_DOTAZIONI_ALLA_DATA, {"t": tenant, "ids": ids, "tipi": list(richieste)}):
        possedute.setdefault(r[0], []).append(idoneita.DotazioneOperatore(r[1], r[2], r[3]))
    esito: dict[uuid.UUID, list[DotazioneMancante]] = {}
    for o in ids:
        manca = idoneita.dotazioni_mancanti(richieste, possedute.get(o, []), giorno)
        if manca:
            esito[o] = [richieste[t] for t in manca]
    return esito


# --- Servizio ----------------------------------------------------------------------------------------


class ServizioOperatori:
    def __init__(
        self,
        engine: AsyncEngine,
        registro: audit.RegistroAudit,
        orologio: account.Orologio,
        servizio_account: account.ServizioAccount,
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio
        self.account = servizio_account

    @asynccontextmanager
    async def scrittura(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        """Transazione di una scrittura: audit di ogni negazione dopo il rollback e contesto RLS.
        Il gestore RILEGGE la sede con `sedi.verifica_in` su questa connessione prima di scrivere (TOCTOU)."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_OPERATORI, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_OPERATORI)

    @staticmethod
    def _consentito_account(attore: identita.Attore, sede: uuid.UUID) -> None:
        """Creare o collegare un account richiede ANCHE `account.ordinari.gestire` (deny per sede inclusi)."""
        if not permessi.consentito(attore, permessi.CH_ORDINARI, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, permessi.CH_ORDINARI)

    async def _oggi(self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID) -> date:
        """Il giorno di oggi nel fuso della sede (le qualifiche valgono per giorni locali)."""
        fuso = (await conn.execute(_SEDE, {"t": attore.tenant_id, "s": sede})).scalar_one_or_none()
        if fuso is None:
            raise account.NonTrovato("sede_non_disponibile")
        return self.orologio().astimezone(zoneinfo.ZoneInfo(str(fuso))).date()

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        operatore: uuid.UUID,
        sede: uuid.UUID,
        soggetto: uuid.UUID | None = None,
    ) -> None:
        evento = account.evento_audit(
            attore,
            codice,
            "consentito",
            operatore,
            [sede],
            oggetto=CH_OPERATORI,
            tipo=TIPO,
            soggetto=soggetto,
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    @staticmethod
    async def _scrivi_evento(
        conn: AsyncConnection,
        attore: identita.Attore,
        operatore: uuid.UUID,
        azione: str,
        *,
        stato: str | None = None,
        motivo: str | None = None,
        guida: bool | None = None,
        collegato: uuid.UUID | None = None,
        aggiunte: list[uuid.UUID] | None = None,
        tolte: list[uuid.UUID] | None = None,
        aggiunte_dotazioni: list[uuid.UUID] | None = None,
        tolte_dotazioni: list[uuid.UUID] | None = None,
    ) -> None:
        await conn.execute(
            _EVENTO,
            {
                "t": attore.tenant_id,
                "o": operatore,
                "azione": azione,
                "a": attore.account_id,
                "stato": stato,
                "motivo": motivo,
                "guida": guida,
                "account": collegato,
                "aggiunte": aggiunte or [],
                "tolte": tolte or [],
                "aggiunte_dot": aggiunte_dotazioni or [],
                "tolte_dot": tolte_dotazioni or [],
            },
        )

    async def _riga(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        blocca: bool,
        *,
        lettura: bool = False,
    ) -> Any:
        """L'operatore della sede PRINCIPALE `sede`. Con `lettura` anche quello che la sede riceve
        (assegnazione corrente o futura, non annullata): sola lettura, mai per scrivere."""
        riga = (
            await conn.execute(
                _PER_ID_BLOCCO if blocca else _PER_ID,
                {"t": attore.tenant_id, "s": sede, "i": operatore},
            )
        ).one_or_none()
        if riga is None and lettura:
            riga = (
                await conn.execute(
                    _PER_ID_DESTINAZIONE,
                    {"t": attore.tenant_id, "s": sede, "i": operatore, "ora": self.orologio()},
                )
            ).one_or_none()
        if riga is None:  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_NON_TROVATO, None, {sede}, CH_OPERATORI)
        return riga

    async def _pubblico(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, riga: Any
    ) -> OperatorePubblico:
        """Operatore con qualifiche aperte, sede effettiva adesso e marcatura rispetto a `sede`."""
        qualifiche = await _aperte(conn, attore.tenant_id, [riga[0]])
        dotazioni = await _aperte_dotazioni(conn, attore.tenant_id, [riga[0]])
        correnti = await _correnti(conn, attore.tenant_id, [riga[0]], self.orologio())
        return _operatore(
            riga, qualifiche.get(riga[0], []), sede, correnti.get(riga[0]), dotazioni.get(riga[0], [])
        )

    # -- letture ---------------------------------------------------------------------------------

    async def elenco(
        self,
        sede: sedi.SedeAttiva,
        *,
        stato: str | None,
        qualifica: uuid.UUID | None,
        prestazione: uuid.UUID | None,
        giorno: date | None,
        cursore: uuid.UUID | None,
        limite: int,
        guida: bool | None = None,
    ) -> ElencoOperatori:
        """`GET S/operators`: operatori della sede, con filtri di stato, qualifica (associazione aperta) e
        idoneita a una prestazione (revisione corrente) a un giorno. Ordine per id; `next_cursor` opaco."""
        limite = max(1, min(limite, LIMITE_PAGINA))
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            richieste: list[uuid.UUID] | None = None
            data: date | None = None
            istante = self.orologio()
            if giorno is not None and giorno != await self._oggi(conn, attore, sede.site_id):
                # un altro giorno: la sede effettiva all'inizio del giorno locale della sede (W-STA-002)
                fuso = (
                    await conn.execute(_SEDE, {"t": attore.tenant_id, "s": sede.site_id})
                ).scalar_one_or_none()
                istante = datetime.combine(giorno, time.min, zoneinfo.ZoneInfo(str(fuso))).astimezone(UTC)
            if prestazione is not None:
                if (
                    await conn.execute(_PRESTAZIONE, {"t": attore.tenant_id, "sid": prestazione})
                ).first() is None:  # inesistente, disattivata o di un'altra azienda: lo stesso 404
                    raise account.NonTrovato(M_PRESTAZIONE, None, {sede.site_id}, CH_OPERATORI)
                requisiti = (
                    await conn.execute(_REQUISITI, {"t": attore.tenant_id, "sid": prestazione})
                ).all()
                richieste = sorted({r[0] for r in requisiti if int(r[1]) > 0}, key=lambda u: u.int)
                data = giorno or await self._oggi(conn, attore, sede.site_id)
            raccolte = (
                await conn.execute(
                    _ELENCO,
                    {
                        "t": attore.tenant_id,
                        "s": sede.site_id,
                        "ora": istante,
                        "effettiva": prestazione is not None,
                        "stato": stato,
                        "qualifica": qualifica,
                        "guida": guida,
                        "giorno": data,
                        "richieste": richieste or None,
                        "cursore": cursore,
                        "limite": limite + 1,
                    },
                )
            ).all()
            pagina = raccolte[:limite]
            qualifiche = await _aperte(conn, attore.tenant_id, [r[0] for r in pagina])
            dotazioni = await _aperte_dotazioni(conn, attore.tenant_id, [r[0] for r in pagina])
            mancanti = (
                await _mancanti(conn, attore.tenant_id, [r[0] for r in pagina], prestazione, data)
                if prestazione is not None and data is not None
                else {}
            )
            adesso = self.orologio()
            correnti = await _correnti(conn, attore.tenant_id, [r[0] for r in pagina], adesso)
        return ElencoOperatori(
            items=[
                _operatore(
                    r,
                    qualifiche.get(r[0], []),
                    sede.site_id,
                    correnti.get(r[0]),
                    dotazioni.get(r[0], []),
                    mancanti.get(r[0], []),
                )
                for r in pagina
            ],
            next_cursor=pagina[-1][0] if len(raccolte) > limite else None,
            as_of=adesso,
        )

    async def dettaglio(self, sede: sedi.SedeAttiva, operatore: uuid.UUID) -> OperatoreDettaglio:
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_DETTAGLIO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            riga = await self._riga(conn, attore, sede.site_id, operatore, False, lettura=True)
            base = await self._pubblico(conn, attore, sede.site_id, riga)
            eventi = (  # la sede di destinazione legge in sola lettura: nessun evento, nessun account
                []
                if riga[4] != sede.site_id
                else (
                    await conn.execute(_EVENTI, {"t": attore.tenant_id, "o": operatore, "n": EVENTI_MASSIMI})
                ).all()
            )
        return OperatoreDettaglio(**base.model_dump(), events=[_evento(e) for e in eventi])

    # -- scritture (nella transazione del chiamante, dopo `sedi.verifica_in`) ----------------------

    async def crea(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, dati: CreaOperatore
    ) -> OperatoreCreato:
        """`POST S/operators`: operatore e, se richiesto, collegamento o creazione dell'account NELLA STESSA
        transazione: se una parte fallisce non resta nulla."""
        self._consentito(attore, sede)
        if dati.account_id is not None or dati.new_account is not None:
            self._consentito_account(
                attore, sede
            )  # PER-029 e account.ordinari.gestire, prima di ogni lettura
        omonimi = [
            r[0]
            for r in await conn.execute(
                _OMONIMI, {"t": attore.tenant_id, "s": sede, "f": dati.first_name, "l": dati.last_name}
            )
        ]
        try:
            nuovo = (
                await conn.execute(
                    _CREA,
                    {
                        "t": attore.tenant_id,
                        "code": dati.code,
                        "f": dati.first_name,
                        "l": dati.last_name,
                        "s": sede,
                        "guida": dati.driving_eligible,
                    },
                )
            ).scalar_one()
        except IntegrityError as exc:
            if (
                getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                == "operator_tenant_code_lower_key"
            ):  # 409 uniforme: mai il codice o il nome nella risposta
                raise account.ConflittoRisorsa(M_CODICE_ESISTENTE, None, {sede}, CH_OPERATORI) from exc
            raise
        await self._scrivi_evento(conn, attore, nuovo, "creato", stato="attivo", guida=dati.driving_eligible)
        await self._audit(conn, attore, A_CREA, nuovo, sede)
        creato, collegato = await self._account(
            conn, attore, sede, nuovo, dati.first_name, dati.last_name, dati.account_id, dati.new_account
        )
        if collegato is not None:
            await self._scrivi_evento(conn, attore, nuovo, "account_collegato", collegato=collegato)
            await self._audit(conn, attore, A_ACCOUNT_COLLEGA, nuovo, sede, collegato)
        riga = await self._riga(conn, attore, sede, nuovo, False)
        return OperatoreCreato(
            operator=_operatore(riga, [], sede),
            homonym_operator_ids=omonimi,
            account=None if creato is None else creato.account,
            password_temporanea=None if creato is None else creato.password_temporanea,
            temp_expires_at=None if creato is None else creato.temp_expires_at,
        )

    async def _account(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        nome: str,
        cognome: str,
        esistente: uuid.UUID | None,
        nuovo: NuovoAccountOperatore | None,
    ) -> tuple[account.CreazioneAccount | None, uuid.UUID | None]:
        """Collega un account esistente o ne crea uno (ambito = la sede del percorso), nella transazione del
        chiamante. `display_name` di default = nome e cognome (residuo: anonimizzazione, TBD-11/12)."""
        if nuovo is not None:
            richiesta = account.CreaAccount(
                username=nuovo.username,
                display_name=nuovo.display_name or f"{nome} {cognome}"[:120],
                role_code="operatore",
                site_ids=[sede],
            )
            creato = await self.account.crea_in(
                conn, self.account.limita_gestione(attore), richiesta, operator_id=operatore
            )
            return creato, creato.account.id
        if esistente is not None:
            await self._collega(conn, attore, sede, operatore, esistente)
            return None, esistente
        return None, None

    async def collega_account(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        dati: CollegaAccount,
        versione: int,
    ) -> AccountCollegato:
        """`POST S/operators/{id}/account`: collega (o crea) l'account di un operatore che NON ne ha uno non
        disattivato. Serve PER-029 e `account.ordinari.gestire`. `If-Match` = versione dell'operatore; riga
        bloccata, quindi due richieste concorrenti si serializzano (la seconda trova l'account: 409)."""
        self._consentito(attore, sede)
        self._consentito_account(attore, sede)
        attuale = await self._riga(conn, attore, sede, operatore, True)
        if int(attuale[8]) != versione:
            raise account.VersioneDiversa("versione_diversa", operatore, {sede}, CH_OPERATORI)
        if attuale[9] is not None:  # l'account non disattivato c'e gia
            raise account.ConflittoRisorsa(M_OPERATORE_CON_ACCOUNT, operatore, {sede}, CH_OPERATORI)
        creato, collegato = await self._account(
            conn, attore, sede, operatore, str(attuale[2]), str(attuale[3]), dati.account_id, dati.new_account
        )
        # la versione dell'operatore avanza (If-Match e trigger): un UPDATE senza cambio di valori
        await conn.execute(
            text("UPDATE operator SET first_name = first_name WHERE tenant_id = :t AND id = :i"),
            {"t": attore.tenant_id, "i": operatore},
        )
        if collegato is None:  # irraggiungibile: il modello impone uno dei due
            raise account.RichiestaNonValida(
                M_ACCOUNT_NON_COLLEGABILE, None, {sede}, CH_OPERATORI, "account_id"
            )
        await self._scrivi_evento(conn, attore, operatore, "account_collegato", collegato=collegato)
        await self._audit(conn, attore, A_ACCOUNT_COLLEGA, operatore, sede, collegato)
        riga = await self._riga(conn, attore, sede, operatore, False)
        return AccountCollegato(
            operator=await self._pubblico(conn, attore, sede, riga),
            account=None if creato is None else creato.account,
            password_temporanea=None if creato is None else creato.password_temporanea,
            temp_expires_at=None if creato is None else creato.temp_expires_at,
        )

    async def _collega(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        conto: uuid.UUID,
    ) -> None:
        """Collega un account Operatore ESISTENTE della stessa azienda (RLS e FK composta) all'operatore."""
        riga = (await conn.execute(_ACCOUNT, {"t": attore.tenant_id, "a": conto})).one_or_none()
        sedi_conto = frozenset(riga[3]) if riga is not None else frozenset[uuid.UUID]()
        if riga is None or not sedi_conto & attore.site_ids:
            # inesistente, di un'altra azienda o fuori dall'ambito dell'attore: la stessa risposta
            raise account.NonTrovato(M_ACCOUNT_NON_TROVATO, None, {sede}, CH_OPERATORI)
        if riga[0] == identita.DIREZIONE and attore.ruolo != identita.DIREZIONE:
            raise account.NonTrovato(M_ACCOUNT_NON_TROVATO, None, {sede}, CH_OPERATORI)  # non gestibile
        if not account.autorizza(
            attore.ruolo,
            account.Azione.MODIFICA,
            str(riga[0]),
            scope_attore=attore.site_ids,
            scope_bersaglio=sedi_conto,
        ) or not all(permessi.consentito(attore, permessi.CH_ORDINARI, s) for s in sedi_conto):
            raise account.NonConsentito("ambito_insufficiente", conto, {sede}, CH_OPERATORI)
        # ruolo Operatore, non disattivato e con ambito ESATTAMENTE la sede dell'operatore (la sede del
        # percorso): un account con piu sedi o con un'altra sede non si collega (residuo W-STA-002)
        if riga[0] != identita.OPERATORE or riga[1] == "disattivato" or sedi_conto != {sede}:
            raise account.RichiestaNonValida(
                M_ACCOUNT_NON_COLLEGABILE, conto, {sede}, CH_OPERATORI, "account_id"
            )
        if riga[2] is not None:
            raise account.ConflittoRisorsa(M_ACCOUNT_GIA_COLLEGATO, conto, {sede}, CH_OPERATORI)
        try:
            await conn.execute(
                _COLLEGA,
                {
                    "o": operatore,
                    "now": self.orologio(),
                    "actor": attore.account_id,
                    "t": attore.tenant_id,
                    "a": conto,
                },
            )
        except IntegrityError as exc:
            sqlstate = getattr(exc.orig, "sqlstate", None)
            vincolo = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if sqlstate == "23505":  # l'operatore ha gia un account non disattivato (concorrenza)
                raise account.ConflittoRisorsa(M_OPERATORE_CON_ACCOUNT, conto, {sede}, CH_OPERATORI) from exc
            if sqlstate == "23514" and vincolo is None:
                # trigger: l'account e stato collegato nel frattempo e il collegamento non si cambia
                raise account.ConflittoRisorsa(M_ACCOUNT_GIA_COLLEGATO, conto, {sede}, CH_OPERATORI) from exc
            raise

    async def modifica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        dati: ModificaOperatore,
        versione: int,
    ) -> OperatoreDettaglio:
        """`PATCH S/operators/{id}`: nome, cognome, guida, stato (con motivo). `If-Match` = versione."""
        self._consentito(attore, sede)
        attuale = await self._riga(conn, attore, sede, operatore, True)
        if int(attuale[8]) != versione:
            raise account.VersioneDiversa("versione_diversa", operatore, {sede}, CH_OPERATORI)
        nome = attuale[2] if dati.first_name is None else dati.first_name
        cognome = attuale[3] if dati.last_name is None else dati.last_name
        guida = bool(attuale[7]) if dati.driving_eligible is None else dati.driving_eligible
        if dati.status is None:
            stato, motivo = attuale[5], attuale[6]
        else:
            stato, motivo = dati.status, dati.reason_code  # il modello impone il motivo solo con non_attivo
        anagrafica = (nome, cognome) != (attuale[2], attuale[3])
        cambia_stato = (stato, motivo) != (attuale[5], attuale[6])
        cambia_guida = guida != bool(attuale[7])
        if anagrafica or cambia_stato or cambia_guida:
            await conn.execute(
                _AGGIORNA,
                {
                    "t": attore.tenant_id,
                    "i": operatore,
                    "f": nome,
                    "l": cognome,
                    "stato": stato,
                    "motivo": motivo,
                    "guida": guida,
                },
            )
            if anagrafica:
                await self._scrivi_evento(conn, attore, operatore, "anagrafica_modificata")
            if cambia_stato:
                await self._scrivi_evento(
                    conn, attore, operatore, "stato_cambiato", stato=stato, motivo=motivo
                )
            if cambia_guida:
                await self._scrivi_evento(conn, attore, operatore, "guida_modificata", guida=guida)
            await self._audit(conn, attore, A_MODIFICA, operatore, sede)
        riga = await self._riga(conn, attore, sede, operatore, False)
        base = await self._pubblico(conn, attore, sede, riga)
        eventi = (
            await conn.execute(_EVENTI, {"t": attore.tenant_id, "o": operatore, "n": EVENTI_MASSIMI})
        ).all()
        return OperatoreDettaglio(**base.model_dump(), events=[_evento(e) for e in eventi])

    async def sostituisci_qualifiche(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        dati: SostituisciQualifiche,
        versione: int,
    ) -> OperatorePubblico:
        """`PUT S/operators/{id}/qualifications`: sostituisce l'insieme. Le tolte si chiudono (storico), le
        nuove si aprono se ATTIVE nel catalogo (422 altrimenti). `If-Match` = versione dell'operatore."""
        self._consentito(attore, sede)
        attuale = await self._riga(conn, attore, sede, operatore, True)
        if int(attuale[8]) != versione:
            raise account.VersioneDiversa("versione_diversa", operatore, {sede}, CH_OPERATORI)
        voluto = set(dati.qualification_ids)
        aperte = await _aperte(conn, attore.tenant_id, [operatore])
        correnti = {q.qualification_id for q in aperte.get(operatore, [])}
        da_aprire = sorted(voluto - correnti, key=lambda u: u.int)
        da_chiudere = sorted(correnti - voluto, key=lambda u: u.int)
        if da_aprire or da_chiudere:
            oggi = await self._oggi(conn, attore, sede)
            if da_aprire:
                attive = {
                    r[0] for r in await conn.execute(_ATTIVE, {"t": attore.tenant_id, "ids": da_aprire})
                }
                if attive != set(da_aprire):  # inesistente, disattivata o di un'altra azienda: stesso 422
                    raise account.RichiestaNonValida(
                        M_QUALIFICA, operatore, {sede}, CH_OPERATORI, "qualification_ids"
                    )
            try:
                if da_chiudere:
                    await conn.execute(
                        _CHIUDI,
                        {
                            "t": attore.tenant_id,
                            "o": operatore,
                            "ids": da_chiudere,
                            "a_data": oggi,
                            "a": attore.account_id,
                        },
                    )
                for q in da_aprire:
                    await conn.execute(
                        _APRI,
                        {"t": attore.tenant_id, "o": operatore, "q": q, "da": oggi, "a": attore.account_id},
                    )
            except IntegrityError as exc:
                sqlstate = getattr(exc.orig, "sqlstate", None)
                vincolo = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                if sqlstate == "23514" and vincolo == "operator_qualification_intervallo":
                    # chiusura prima dell'apertura (orologio o fuso cambiati): conflitto di stato, non un 422
                    raise account.TransizioneNonValida("stato_cambiato", operatore, {sede}) from exc
                if sqlstate == "23514" and vincolo is None:  # trigger, seconda barriera: qualifica non attiva
                    raise account.RichiestaNonValida(
                        M_QUALIFICA, operatore, {sede}, CH_OPERATORI, "qualification_ids"
                    ) from exc
                if sqlstate == "23P01":  # intervalli sovrapposti (orologio o fuso cambiati)
                    raise account.TransizioneNonValida("stato_cambiato", operatore, {sede}) from exc
                raise
            # la versione dell'operatore avanza (If-Match e trigger): un UPDATE senza cambio di valori
            await conn.execute(
                text("UPDATE operator SET first_name = first_name WHERE tenant_id = :t AND id = :i"),
                {"t": attore.tenant_id, "i": operatore},
            )
            await self._scrivi_evento(
                conn, attore, operatore, "qualifiche_aggiornate", aggiunte=da_aprire, tolte=da_chiudere
            )
            await self._audit(conn, attore, A_QUALIFICHE, operatore, sede)
        riga = await self._riga(conn, attore, sede, operatore, False)
        return await self._pubblico(conn, attore, sede, riga)

    async def sostituisci_dotazioni(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        dati: SostituisciDotazioni,
        versione: int,
    ) -> OperatorePubblico:
        """`PUT S/operators/{id}/equipment`: sostituisce l'insieme dei tipi di dotazione standard. Le tolte si
        chiudono (storico), le nuove si aprono se il tipo e ATTIVO (422 altrimenti). `If-Match` = versione."""
        self._consentito(attore, sede)
        attuale = await self._riga(conn, attore, sede, operatore, True)
        if int(attuale[8]) != versione:
            raise account.VersioneDiversa("versione_diversa", operatore, {sede}, CH_OPERATORI)
        voluto = set(dati.equipment_type_ids)
        aperte = await _aperte_dotazioni(conn, attore.tenant_id, [operatore])
        correnti = {d.equipment_type_id for d in aperte.get(operatore, [])}
        da_aprire = sorted(voluto - correnti, key=lambda u: u.int)
        da_chiudere = sorted(correnti - voluto, key=lambda u: u.int)
        if da_aprire or da_chiudere:
            oggi = await self._oggi(conn, attore, sede)
            if da_aprire:
                attivi = {
                    r[0] for r in await conn.execute(_TIPI_ATTIVI, {"t": attore.tenant_id, "ids": da_aprire})
                }
                if attivi != set(da_aprire):  # inesistente, disattivato o di un'altra azienda: stesso 422
                    raise account.RichiestaNonValida(
                        M_DOTAZIONE, operatore, {sede}, CH_OPERATORI, "equipment_type_ids"
                    )
            try:
                if da_chiudere:
                    await conn.execute(
                        _CHIUDI_DOTAZIONI,
                        {
                            "t": attore.tenant_id,
                            "o": operatore,
                            "ids": da_chiudere,
                            "a_data": oggi,
                            "a": attore.account_id,
                        },
                    )
                for tipo in da_aprire:
                    await conn.execute(
                        _APRI_DOTAZIONE,
                        {
                            "t": attore.tenant_id,
                            "o": operatore,
                            "q": tipo,
                            "da": oggi,
                            "a": attore.account_id,
                        },
                    )
            except IntegrityError as exc:
                sqlstate = getattr(exc.orig, "sqlstate", None)
                vincolo = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                if sqlstate == "23514" and vincolo == "operator_equipment_intervallo":
                    raise account.TransizioneNonValida("stato_cambiato", operatore, {sede}) from exc
                if sqlstate == "23514" and vincolo is None:  # trigger, seconda barriera: tipo non attivo
                    raise account.RichiestaNonValida(
                        M_DOTAZIONE, operatore, {sede}, CH_OPERATORI, "equipment_type_ids"
                    ) from exc
                if sqlstate in ("23P01", "23505"):  # intervalli sovrapposti o seconda aperta (concorrenza)
                    raise account.TransizioneNonValida("stato_cambiato", operatore, {sede}) from exc
                raise
            # la versione dell'operatore avanza (If-Match e trigger): un UPDATE senza cambio di valori
            await conn.execute(
                text("UPDATE operator SET first_name = first_name WHERE tenant_id = :t AND id = :i"),
                {"t": attore.tenant_id, "i": operatore},
            )
            await self._scrivi_evento(
                conn,
                attore,
                operatore,
                "dotazioni_aggiornate",
                aggiunte_dotazioni=da_aprire,
                tolte_dotazioni=da_chiudere,
            )
            await self._audit(conn, attore, A_DOTAZIONI, operatore, sede)
        riga = await self._riga(conn, attore, sede, operatore, False)
        return await self._pubblico(conn, attore, sede, riga)
