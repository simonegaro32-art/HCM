"""Lettura delle visite confermate (W-HUB-006, W-HUB-028; REQ-HUB-006/028; PER-028, PER-033, PER-021; HCM-08 API-011,
API-013, API-016; DEC-96; DoR M06 §7.4).

- `GET S/visits` (PER-028 sulla sede, Operatore 403 prima di leggere): al piu 31 giorni locali della sede, pagina al
  piu 100, cursore = id di una visita della sede stessa. Ordine (inizio concordato, id).
- `GET S/visits/{id}` (PER-028): dettaglio con accordo, verifica col paziente, blocco, assegnazioni e revisioni;
  ETag = versione. L'indirizzo dello snapshot e i contatti solo a chi ha anche PER-021. Visita di un'altra sede o
  azienda: 404 uniforme.
- `GET M/visits/{id}` (`/me/visits/{id}`, PER-033): SOLO l'operatore assegnato nella revisione CORRENTE, sulla sede
  della visita; ogni altro caso (visita di un collega, di un'altra sede o azienda, inesistente) e un 404 uniforme.
  Campi operativi (orario, durata, prestazione, indirizzo e accesso, squadra, mezzo, dotazioni, esecuzione); il nome del
  paziente solo con PER-021 (DEC-147); nessuna nota interna, nessun margine di viaggio (API-013, API-016).
- Stati distinti (API-013): `confirmation_state` (confermata), `feasibility_state` (fattibilita CORRENTE con i suoi
  motivi e il numero di conflitti aperti, W-VIS-001/002: cambia senza toccare la conferma); `execution_state` (cio che e
  successo sul posto, `esecuzione.py`; `non_applicabile` se annullata); `assignment_execution_state` (la squadra di adesso puo
  cominciare?, `passaggi.py`); `delivery_state` (i telefoni hanno confermato cio che vale adesso? non dice che qualcuno l'ha letto).

Solo UUID, codici e i campi di indirizzo richiesti: mai nel log, nell'audit o nello storico.
"""

# ruff: noqa: E501, S608 (testo lungo)
from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, esecuzione, identita, passaggi, permessi, sedi
from hcm_backend.realtime import Sessione

CH_CALENDARIO = "operativo.calendario.consultare"  # PER-028
CH_AGENDA = "operativo.agenda_visita.consultare"  # PER-033
CH_PAZIENTE = "operativo.paziente.anagrafica"  # PER-021
A_ELENCO = "visite.elenco"
A_DETTAGLIO = "visite.dettaglio"
A_MIA = "visite.mia_dettaglio"
TIPO = "visit"
M_NON_TROVATA = "visita_non_disponibile"
M_FINESTRA = "finestra_non_valida"
GIORNI_MASSIMI = 31
# le visite che il telefono tiene con se: di quelle piu avanti la consegna non si aspetta ancora
CONSEGNA_DA, CONSEGNA_A = timedelta(days=1), timedelta(days=7)
LIMITE_PAGINA = 100
NON_APPLICABILE: Literal["non_applicabile"] = "non_applicabile"
# `aggiornamento_non_consegnato`: qualcuno ha ancora davanti una versione vecchia, o una visita che non e piu sua
StatoConsegna = Literal["non_applicabile", "consegnata", "non_consegnata", "aggiornamento_non_consegnato"]
Fattibilita = Literal["fattibile", "non_fattibile", "da_verificare"]


class VisMezzo(BaseModel):
    id: uuid.UUID
    code: str


class VisOperatore(BaseModel):
    id: uuid.UUID
    name: str


class VisRitardo(BaseModel):
    """Ultimo orario previsto, da una segnalazione dell'ufficio (DEC-138) o da cio che la squadra ha registrato (DEC-153).
    L'orario concordato non cambia. `return_to_site_possible`: prima di questa visita c'e il tempo di rientrare in sede."""

    expected_start: datetime
    expected_end: datetime
    state: Literal["assorbito", "orario_mancato", "rischio_turno"]
    return_to_site_possible: bool = False


class VisRiga(BaseModel):
    id: uuid.UUID
    occurrence_id: uuid.UUID
    request_id: uuid.UUID
    patient_id: uuid.UUID
    # solo con PER-021 e con l'accesso della sede al paziente (W-HUB-002, DEC-111)
    patient_name: str | None
    service_name: str
    priority: Literal["ordinaria", "urgente"]
    vehicle: VisMezzo | None
    operators: list[VisOperatore]
    confirmation_state: Literal["confermata", "annullata"]
    feasibility_state: Fattibilita
    feasibility_reasons: list[str]
    open_conflicts: int
    address_changed: bool
    execution_state: esecuzione.StatoEsecuzione
    execution: esecuzione.VisEsecuzione | None
    assignment_execution_state: passaggi.StatoAssegnazione
    delivery_state: StatoConsegna
    agreed_start: datetime
    # quando comincia secondo il giro: dopo `agreed_start` solo per il ritardo di un'urgenza, approvato col paziente (DEC-129)
    expected_start: datetime
    delay: VisRitardo | None
    duration_s: int
    operator_ids: list[uuid.UUID]
    version: int


class VisElenco(BaseModel):
    items: list[VisRiga]
    next_cursor: uuid.UUID | None
    as_of: datetime


class VisAssegnazione(BaseModel):
    occurrence_role_slot_id: uuid.UUID
    operator_id: uuid.UUID
    member_role: Literal["conducente", "passeggero"]


class VisIndirizzo(BaseModel):
    street: str
    civic: str
    city: str
    postal_code: str | None
    floor: str | None
    lift: bool | None
    parking: str | None
    intercom: str | None
    access_notes: str | None
    contact_name: str | None
    contact_phone: str | None


class VisVerifica(BaseModel):
    channel: Literal["telefono", "di_persona", "altro"]
    outcome: Literal["accettato"]
    declared_at: datetime
    verified_by: uuid.UUID


class VisTappa(BaseModel):
    """Una visita del giro, con il tragitto che la precede (dalla sede o dalla visita prima)."""

    visit_id: uuid.UUID
    travel_min: int | None
    buffer_min: int | None
    arrival: datetime
    start: datetime
    end: datetime


class VisBlocco(BaseModel):
    """Il giro: sede, visite in ordine di orario, sede. `return_travel_min` e `return_buffer_min` sono dell'ultimo
    tragitto; i minuti sono nulli se il percorso non e calcolabile (mai zero)."""

    vehicle_id: uuid.UUID
    planned_departure: datetime
    planned_return: datetime
    stops: list[VisTappa]
    return_travel_min: int | None
    return_buffer_min: int | None


class VisRevisione(BaseModel):
    schedule_revision_id: uuid.UUID
    revision_no: int
    state: Literal["corrente", "superata"]
    cause: Literal["conferma", "modifica", "ricomposizione"]
    reason_code: str | None


class VisAnnullamento(BaseModel):
    reason_code: str
    scope: Literal["singola", "termine"]
    cancelled_at: datetime
    cancelled_by: uuid.UUID


class VisRecupero(BaseModel):
    """Recupero in giornata di una visita non eseguita (DEC-156): l'occorrenza nata per questo e, se confermata, la sua visita."""

    occurrence_id: uuid.UUID
    planning_state: Literal["da_pianificare", "non_pianificabile", "confermata"]
    visit_id: uuid.UUID | None


class VisConsegna(BaseModel):
    """Un operatore assegnato: il suo telefono ha confermato la visita com'e adesso? `opened`: ne ha aperto il dettaglio."""

    operator_id: uuid.UUID
    operator_name: str
    state: Literal["consegnata", "non_consegnata", "aggiornamento_non_consegnato"]
    received_at: datetime | None
    opened: bool


class VisModificaOrari(BaseModel):
    """Una rettifica o una riapertura dell'ufficio, con gli orari di prima e di dopo. La fine manca dopo una riapertura."""

    kind: Literal["rettifica", "riapertura"]
    changed_at: datetime
    changed_by_name: str
    reason_code: str
    note: str | None
    before: esecuzione.VisOrari
    after: esecuzione.VisOrari


class VisDettaglio(VisRiga):
    """`changeable`: si puo ancora modificare, perche non e cominciata (DEC-154). `previous_registration`: la squadra di prima ha registrato
    qualcosa e la nuova e ferma; `valida`: la visita l'ha gia cominciata lei. `cancellable`: anche annullare; passata l'ora solo
    se la squadra nuova e ferma (DEC-159). `recoverable`: non eseguita oggi e
    senza un recupero vivo. `recovers_visit_id`: la visita non eseguita che questa recupera."""

    changeable: bool
    cancellable: bool
    recoverable: bool
    recovery: VisRecupero | None
    recovers_visit_id: uuid.UUID | None
    cancellation: VisAnnullamento | None
    agreement_revision_no: int
    service_revision_id: uuid.UUID
    confirmed_at: datetime
    verification: VisVerifica
    route_block: VisBlocco
    assignments: list[VisAssegnazione]
    revisions: list[VisRevisione]
    address: VisIndirizzo | None
    execution_events: list[esecuzione.VisEventoEsecuzione]
    execution_changes: list[VisModificaOrari]
    deliveries: list[VisConsegna]
    handovers: list[passaggi.VisPassaggio]
    previous_registration: passaggi.Registrata | None


class VisMiaDettaglio(BaseModel):
    """Proiezione dell'Operatore assegnato: nessuna nota interna, nessun margine. `instructions`: cio che l'ufficio ha scritto
    per lui (DEC-155). `actions`: cio che si puo registrare
    adesso; `actions_from`: da quando (la partenza prevista del giro); `actions_until`: fino a quando si puo ancora cominciare,
    nullo se questo account non registra. `agreement_revision`: l'accordo col paziente che l'app aveva davanti. `revision`:
    impronta di cio che l'operatore legge; `modified`: e cambiata da quando l'ha vista (REQ-APP-009)."""

    id: uuid.UUID
    site_id: uuid.UUID
    site_name: str
    timezone: str
    service_date: date
    patient_name: str | None
    service_name: str
    priority: Literal["ordinaria", "urgente"]
    delay: VisRitardo | None
    agreed_start: datetime
    expected_start: datetime  # come in `VisRiga`
    duration_s: int
    confirmation_state: Literal["confermata", "annullata"]
    execution_state: esecuzione.StatoEsecuzione
    execution: esecuzione.VisEsecuzione | None
    execution_events: list[esecuzione.VisEventoEsecuzione]
    actions: list[esecuzione.Azione]
    actions_from: datetime
    actions_until: datetime | None
    agreement_revision: int
    revision: str
    modified: bool
    assignment_execution_state: passaggi.StatoAssegnazione
    delivery_state: StatoConsegna
    address: VisIndirizzo
    team: list[VisAssegnazione]
    operators: list[VisOperatore]
    vehicle_id: uuid.UUID
    vehicle: VisMezzo | None
    equipment: list[str]
    instructions: str | None
    version: int


# il domicilio dell'anagrafica e cambiato dopo l'accordo di una visita futura (W-HUB-030): solo una segnalazione.
# Alias attesi: `g` accordo corrente, `q` richiesta; parametro `ora`
DOMICILIO_CAMBIATO = (
    "g.agreed_start > :ora AND EXISTS (SELECT 1 FROM visit_address_snapshot n JOIN patient_address pa "
    "ON pa.tenant_id = n.tenant_id AND pa.patient_id = q.patient_id AND pa.superseded_at IS NULL "
    "WHERE n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id AND n.source_address_id IS DISTINCT FROM pa.id)"
)
_BASE = (
    "SELECT v.id, v.occurrence_id, o.request_id, q.patient_id, v.lifecycle_state, COALESCE(f.evaluation_state, 'da_verificare'), "
    "g.agreed_start, g.duration_s, v.version, COALESCE((SELECT array_agg(a.operator_id ORDER BY a.operator_id) "
    "FROM visit_role_assignment a WHERE a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id), "
    "'{}'), COALESCE(f.reason_codes, ARRAY['non_valutata']), (SELECT count(*) FROM operational_conflict k "
    "WHERE k.tenant_id = v.tenant_id AND k.visit_id = v.id AND k.state = 'aperto'), "
    f"{DOMICILIO_CAMBIATO}, "
    "CASE WHEN CAST(:paz AS boolean) AND EXISTS (SELECT 1 FROM patient_site_access x WHERE x.tenant_id = v.tenant_id "
    "AND x.site_id = v.site_id AND x.patient_id = q.patient_id AND x.revoked_at IS NULL) THEN (SELECT p.last_name || ' ' || p.first_name "
    "FROM patient p WHERE p.tenant_id = q.tenant_id AND p.id = q.patient_id) END, "
    "(SELECT c.name FROM request_line l JOIN service_catalog c ON c.tenant_id = l.tenant_id AND c.id = l.service_id "
    "WHERE l.tenant_id = o.tenant_id AND l.id = o.request_line_id), q.priority, "
    "(SELECT jsonb_build_object('id', m.id, 'code', m.code) FROM visit_role_assignment a "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "JOIN vehicle m ON m.tenant_id = b.tenant_id AND m.id = b.vehicle_id "
    "WHERE a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id LIMIT 1), "
    "COALESCE((SELECT jsonb_agg(jsonb_build_object('id', w.id, 'name', w.last_name || ' ' || w.first_name) ORDER BY w.last_name, w.id) "
    "FROM visit_role_assignment a JOIN operator w ON w.tenant_id = a.tenant_id AND w.id = a.operator_id "
    "WHERE a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id), '[]'::jsonb), "
    "GREATEST(g.agreed_start, (SELECT max(st.planned_start) FROM route_stop st WHERE st.tenant_id = v.tenant_id "
    "AND st.visit_schedule_revision_id = v.current_schedule_revision_id)), "
    # riguarda la revisione corrente: quando il giro si riscrive non vale piu
    "(SELECT jsonb_build_object('expected_start', e.expected_start, 'expected_end', e.expected_end, 'state', e.state, "
    "'return_to_site_possible', e.intermediate_return) FROM visit_eta e WHERE e.tenant_id = v.tenant_id AND e.visit_id = v.id "
    "AND e.schedule_revision_id = v.current_schedule_revision_id), "
    f"{esecuzione.ESECUZIONE_SQL}, {passaggi.STATO_SQL} "
    "FROM visit v "
    "JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "JOIN visit_schedule_revision vr ON vr.tenant_id = v.tenant_id AND vr.visit_id = v.id AND vr.id = v.current_schedule_revision_id "
    "LEFT JOIN visit_feasibility_current f ON f.tenant_id = v.tenant_id AND f.visit_id = v.id "
)
_ELENCO = text(
    _BASE + "WHERE v.tenant_id = :t AND v.site_id = :s AND g.agreed_start >= :da AND g.agreed_start < :a "
    "AND (CAST(:cursore AS uuid) IS NULL OR (g.agreed_start, v.id) > (SELECT g2.agreed_start, v2.id FROM visit v2 "
    "JOIN visit_agreement_revision g2 ON g2.tenant_id = v2.tenant_id AND g2.visit_id = v2.id AND g2.id = v2.current_agreement_id "
    "WHERE v2.tenant_id = v.tenant_id AND v2.site_id = v.site_id AND v2.id = CAST(:cursore AS uuid))) "
    "ORDER BY g.agreed_start, v.id LIMIT :lim"
)
_PER_ID = text(_BASE + "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = :i")
_PER_ID_MIA = text(
    _BASE + "WHERE v.tenant_id = :t AND v.id = :i AND EXISTS (SELECT 1 FROM visit_role_assignment a "
    "WHERE a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "AND a.operator_id = :op)"
)
_DETTAGLIO = text(
    "SELECT g.revision_no, g.service_revision_id, v.confirmed_at, ve.channel, ve.outcome, ve.declared_at, "
    "ve.patient_contact_verified_by, g.address_snapshot_id, vr.schedule_revision_id FROM visit v "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "JOIN appointment_change_verification ve ON ve.tenant_id = g.tenant_id AND ve.id = g.patient_verification_id "
    "JOIN visit_schedule_revision vr ON vr.tenant_id = v.tenant_id AND vr.id = v.current_schedule_revision_id "
    "WHERE v.tenant_id = :t AND v.id = :i"
)
_INDIRIZZO = text(
    "SELECT street, civic, city, postal_code, floor, lift, parking, intercom, access_notes, contact_name, contact_phone "
    "FROM visit_address_snapshot WHERE tenant_id = :t AND id = :i"
)
# una visita annullata puo appartenere a una richiesta poi passata a un'altra sede, che ha portato con se l'accesso (DEC-108)
_ACCESSO_PAZIENTE = text(
    "SELECT EXISTS (SELECT 1 FROM patient_site_access WHERE tenant_id = :t AND site_id = :s AND patient_id = :p "
    "AND revoked_at IS NULL)"
)
_ASSEGNAZIONI = text(
    "SELECT a.occurrence_role_slot_id, a.operator_id, m.member_role, b.vehicle_id, b.planned_departure, b.planned_return, b.id "
    "FROM visit v JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN route_block_member m ON m.tenant_id = a.tenant_id AND m.route_block_id = a.route_block_id AND m.operator_id = a.operator_id "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE v.tenant_id = :t AND v.id = :i ORDER BY a.occurrence_role_slot_id"
)
_GIRO = text(
    "SELECT r.visit_id, f.planned_arrival, COALESCE(f.planned_start, f.planned_arrival), "
    "COALESCE(f.planned_departure, f.planned_start, f.planned_arrival), l.nominal_travel_s / 60, l.buffer_s / 60 "
    "FROM route_stop f LEFT JOIN route_leg l ON l.tenant_id = f.tenant_id AND l.route_block_id = f.route_block_id AND l.to_stop_id = f.id "
    "LEFT JOIN visit_schedule_revision r ON r.tenant_id = f.tenant_id AND r.id = f.visit_schedule_revision_id "
    "WHERE f.tenant_id = :t AND f.route_block_id = :b AND f.stop_order > 1 ORDER BY f.stop_order"
)
# una conferma o una modifica di UN'ALTRA visita dello stesso giro ha cambiato solo il giro: per questa e una ricomposizione
_REVISIONI = text(
    "SELECT r.schedule_revision_id, s.revision_no, r.state, CASE WHEN x.altrui THEN 'ricomposizione' ELSE s.cause END, "
    "CASE WHEN NOT x.altrui THEN s.reason_code END FROM visit_schedule_revision r "
    "JOIN schedule_revision s ON s.tenant_id = r.tenant_id AND s.id = r.schedule_revision_id "
    "JOIN visit v ON v.tenant_id = r.tenant_id AND v.id = r.visit_id "
    "CROSS JOIN LATERAL (SELECT s.source_proposal_id IS NOT NULL AND NOT EXISTS (SELECT 1 FROM proposal_change c "
    "WHERE c.tenant_id = s.tenant_id AND c.proposal_id = s.source_proposal_id AND c.occurrence_id = v.occurrence_id) AS altrui) x "
    "WHERE r.tenant_id = :t AND r.visit_id = :i ORDER BY s.revision_no"
)
_ANNULLAMENTO = text(
    "SELECT reason_code, scope, cancelled_at, cancelled_by FROM occurrence_cancellation "
    "WHERE tenant_id = :t AND visit_id = :i"
)
_EVENTI = text(
    "SELECT x.id, x.event_type, x.occurred_at, x.operator_id, w.last_name || ' ' || w.first_name, x.reason_code, x.note, x.received_at, "
    "EXISTS (SELECT 1 FROM visit_reopen_event u WHERE u.tenant_id = x.tenant_id AND u.invalidated_end_event_id = x.id) "
    "FROM visit_execution_event x JOIN operator w ON w.tenant_id = x.tenant_id AND w.id = x.operator_id "
    "WHERE x.tenant_id = :t AND x.visit_id = :i ORDER BY x.occurred_at, x.created_at"
)
_DOTAZIONI = text(
    "SELECT DISTINCT q.label FROM occurrence_equipment_requirement e JOIN equipment_type q ON q.tenant_id = e.tenant_id "
    "AND q.id = e.equipment_type_id WHERE e.tenant_id = :t AND e.occurrence_id = :o ORDER BY q.label"
)
# Cio che l'operatore legge di una visita: orario, durata, prestazione, luogo, dotazioni, squadra e mezzo. L'ultima colonna e
# l'impronta che quell'operatore conosce gia (nulla: visita mai ricevuta). Chi registra sul posto non la cambia.
# Di un orario previsto conta solo cio che l'ufficio ha segnalato su quella visita prima che la squadra arrivasse: i ricalcoli
# automatici non fanno comparire «modificata» (DEC-155 p.6). Le istruzioni entrano nell'impronta solo se ci sono.
_IMPRONTE = text(
    "SELECT v.id, g.revision_no, encode(sha256(convert_to((jsonb_build_array(extract(epoch FROM g.agreed_start), "
    "extract(epoch FROM GREATEST(g.agreed_start, (SELECT max(st.planned_start) FROM route_stop st WHERE st.tenant_id = v.tenant_id "
    "AND st.visit_schedule_revision_id = v.current_schedule_revision_id), (SELECT p.expected_start FROM visit_eta e "
    "JOIN visit_delay_report p ON p.tenant_id = e.tenant_id AND p.id = e.report_id AND p.visit_id = e.visit_id "
    "WHERE e.tenant_id = v.tenant_id AND e.visit_id = v.id AND e.schedule_revision_id = v.current_schedule_revision_id "
    "AND NOT EXISTS (SELECT 1 FROM visit_execution_event y WHERE y.tenant_id = p.tenant_id AND y.visit_id = p.visit_id "
    "AND y.received_at <= p.created_at)))), "
    "g.duration_s, q.priority, (SELECT c.name FROM request_line l JOIN service_catalog c ON c.tenant_id = l.tenant_id AND c.id = l.service_id "
    "WHERE l.tenant_id = o.tenant_id AND l.id = o.request_line_id), "
    "jsonb_build_array(n.street, n.civic, n.city, n.postal_code, n.floor, n.lift, n.parking, n.intercom, n.access_notes, n.contact_name, n.contact_phone), "
    "(SELECT jsonb_agg(DISTINCT t.equipment_type_id) FROM occurrence_equipment_requirement t WHERE t.tenant_id = v.tenant_id AND t.occurrence_id = v.occurrence_id), "
    "(SELECT jsonb_agg(DISTINCT jsonb_build_array(a.operator_id, b.vehicle_id)) FROM visit_role_assignment a "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id)) "
    "|| COALESCE((SELECT CASE WHEN x.body IS NOT NULL THEN jsonb_build_array(x.body) END FROM visit_note_revision x "
    "WHERE x.tenant_id = v.tenant_id AND x.visit_id = v.id AND x.note_kind = 'istruzioni' ORDER BY x.revision_no DESC LIMIT 1), '[]'::jsonb)"
    ")::text, 'UTF8')), 'hex'), "
    "k.content_hash, k.received_hash FROM visit v "
    "JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "JOIN visit_address_snapshot n ON n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id "
    "LEFT JOIN visit_known_content k ON k.tenant_id = v.tenant_id AND k.visit_id = v.id AND k.operator_id = :op "
    "WHERE v.tenant_id = :t AND v.id = ANY(:ids)"
)
_MODIFICHE_ORARI = text(
    "SELECT m.tipo, m.quando, c.display_name, m.reason_code, m.note, p.arrived_at, p.started_at, p.ended_at, m.arrivo, m.inizio, m.fine "
    "FROM (SELECT 'rettifica' AS tipo, tenant_id, visit_id, observed_revision, corrected_at AS quando, actor_account_id, reason_code, note, "
    "arrived_at AS arrivo, started_at AS inizio, ended_at AS fine FROM visit_execution_correction "
    "UNION ALL SELECT 'riapertura', tenant_id, visit_id, observed_revision, reopened_at, actor_account_id, reason_code, note, NULL, NULL, NULL "
    "FROM visit_reopen_event) m "
    "JOIN visit_execution p ON p.tenant_id = m.tenant_id AND p.visit_id = m.visit_id AND p.execution_revision = m.observed_revision "
    "JOIN account c ON c.tenant_id = m.tenant_id AND c.id = m.actor_account_id "
    "WHERE m.tenant_id = :t AND m.visit_id = :i ORDER BY m.observed_revision DESC"
)
_NOTI = text(
    "SELECT visit_id, operator_id, received_hash, received_at, content_hash, opened_at, sent_hash, sent_at FROM visit_known_content "
    "WHERE tenant_id = :t AND visit_id = ANY(:ids)"
)
_DA_AVVISARE = text(
    "SELECT DISTINCT visit_id FROM assignment_handover WHERE tenant_id = :t AND visit_id = ANY(:ids) AND state = 'aperto' "
    "AND informed_at IS NULL"
)
_ISTRUZIONI = text(
    "SELECT body FROM visit_note_revision WHERE tenant_id = :t AND visit_id = :i AND note_kind = 'istruzioni' "
    "ORDER BY revision_no DESC LIMIT 1"
)
_RECUPERO = text(
    "SELECT o.id, o.planning_state, v.id FROM occurrence o LEFT JOIN visit v ON v.tenant_id = o.tenant_id AND v.occurrence_id = o.id "
    "AND v.lifecycle_state = 'confermata' WHERE o.tenant_id = :t AND o.recovers_visit_id = :i AND o.planning_state <> 'annullata'"
)
_RECUPERA = text(
    "SELECT o.recovers_visit_id, o.intended_date, (CAST(:ora AS timestamptz) AT TIME ZONE s.timezone)::date FROM occurrence o "
    "JOIN site s ON s.tenant_id = o.tenant_id AND s.id = o.site_id WHERE o.tenant_id = :t AND o.id = :o"
)
_SEDE = text("SELECT name, timezone FROM site WHERE tenant_id = :t AND id = :s")
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_OPERATORE = text(
    "SELECT o.id FROM account a JOIN operator o ON o.tenant_id = a.tenant_id AND o.id = a.operator_id "
    "WHERE a.tenant_id = :t AND a.id = :a AND o.status = 'attivo'"
)
_SEDE_VISITA = text("SELECT site_id FROM visit WHERE tenant_id = :t AND id = :i")


def confini(da: date, a: date, z: ZoneInfo) -> tuple[datetime, datetime]:
    """Dall'inizio del primo giorno locale alla fine dell'ultimo."""
    return (
        datetime.combine(da, time.min, z).astimezone(UTC),
        datetime.combine(a + timedelta(days=1), time.min, z).astimezone(UTC),
    )


def _stato_esecuzione(r: Any) -> esecuzione.StatoEsecuzione:
    if r[4] != "confermata":
        return NON_APPLICABILE
    stato: esecuzione.StatoEsecuzione = r[20]["state"] if r[20] else "da_eseguire"
    return stato


async def _eventi(
    conn: AsyncConnection, t: uuid.UUID, visita: uuid.UUID
) -> list[esecuzione.VisEventoEsecuzione]:
    return [
        esecuzione.VisEventoEsecuzione(
            id=x[0], event_type=x[1], occurred_at=x[2], operator_id=x[3], operator_name=x[4],
            reason_code=x[5], note=x[6], received_at=x[7], invalidated=x[8],
        )
        for x in await conn.execute(_EVENTI, {"t": t, "i": visita})
    ]  # fmt: skip


def _ritardo(r: Any) -> VisRitardo | None:
    """Di una visita conclusa o annullata non si prevede piu niente."""
    if r[19] is None or r[4] != "confermata" or (r[20] and r[20]["state"] in esecuzione.CHIUSE):
        return None
    return VisRitardo.model_validate(r[19])


def _stato_assegnazione(r: Any) -> passaggi.StatoAssegnazione:
    if _stato_esecuzione(r) in ("non_applicabile", *esecuzione.CHIUSE):
        return "non_applicabile"
    # cominciata: chi l'aveva prima e gia stato avvisato
    stato: passaggi.StatoAssegnazione = (r[21] if r[20] is None else None) or "eseguibile"
    return stato


async def _modifiche_orari(conn: AsyncConnection, t: uuid.UUID, visita: uuid.UUID) -> list[VisModificaOrari]:
    esito = []
    for r in await conn.execute(_MODIFICHE_ORARI, {"t": t, "i": visita}):
        prima = esecuzione.VisOrari(arrived_at=r[5], started_at=r[6], ended_at=r[7])
        dopo = esecuzione.VisOrari(arrived_at=r[8] or r[5], started_at=r[9] or r[6], ended_at=r[10])
        esito.append(
            VisModificaOrari(
                kind=r[0], changed_at=r[1], changed_by_name=r[2], reason_code=r[3], note=r[4], before=prima, after=dopo
            )
        )  # fmt: skip
    return esito


def _consegna(
    x: Any, attuale: str
) -> Literal["consegnata", "non_consegnata", "aggiornamento_non_consegnato"]:
    """`x`: riga di `_NOTI`. «Consegnata» solo se l'ultima cosa mandata e quella di adesso e il telefono l'ha confermata dopo."""
    if x is None or x[2] is None or x[2] == passaggi.ASSENTE:
        return "non_consegnata"
    if x[2] != attuale:
        return "aggiornamento_non_consegnato"
    if x[6] == passaggi.ASSENTE:
        return "non_consegnata"
    return "consegnata" if x[6] == attuale and x[3] >= x[7] else "aggiornamento_non_consegnato"


async def con_consegne(
    conn: AsyncConnection, t: uuid.UUID, righe: list[VisRiga], adesso: datetime
) -> dict[uuid.UUID, list[VisConsegna]]:
    """Scrive `delivery_state` in `righe` (nate `non_applicabile`) e restituisce la consegna di ogni operatore assegnato. Conta solo
    cio che un telefono ha ancora davanti: visite non concluse, da ieri ai prossimi 7 giorni, e quelle spostate piu avanti che un
    telefono mostra ancora col giorno di prima."""
    aperte = [
        r for r in righe
        if adesso - CONSEGNA_DA <= r.agreed_start and r.execution_state not in esecuzione.CHIUSE
    ]  # fmt: skip
    if not aperte:
        return {}
    ids = {"t": t, "ids": [r.id for r in aperte]}
    noti = {(x[0], x[1]): x for x in await conn.execute(_NOTI, ids)}
    da_avvisare = set((await conn.execute(_DA_AVVISARE, ids)).scalars())
    sul_telefono = da_avvisare | {v for (v, _), x in noti.items() if x[2] not in (None, passaggi.ASSENTE)}
    vicine = [r for r in aperte if r.agreed_start <= adesso + CONSEGNA_A or r.id in sul_telefono]
    ids["ids"] = [r.id for r in vicine]
    impronte = {x[0]: x[2] for x in await conn.execute(_IMPRONTE, {**ids, "op": None})}
    esito: dict[uuid.UUID, list[VisConsegna]] = {}
    for r in vicine:
        consegne: list[VisConsegna] = []
        for o in r.operators if r.confirmation_state == "confermata" else []:
            x = noti.get((r.id, o.id))
            attuale = impronte[r.id]
            stato = _consegna(x, attuale)
            if r.agreed_start > adesso + CONSEGNA_A and stato == "non_consegnata":
                continue  # troppo avanti: arrivera con i suoi giorni
            consegne.append(
                VisConsegna(
                    operator_id=o.id,
                    operator_name=o.name,
                    state=stato,
                    received_at=x[3] if x is not None and stato != "non_consegnata" else None,
                    opened=x is not None and x[5] is not None and x[4] == attuale,
                )
            )
        stati = {c.state for c in consegne}
        if r.id in da_avvisare or "aggiornamento_non_consegnato" in stati:
            r.delivery_state = "aggiornamento_non_consegnato"
        elif consegne:
            r.delivery_state = "non_consegnata" if "non_consegnata" in stati else "consegnata"
        esito[r.id] = consegne
    return esito


def _riga(r: Any) -> VisRiga:
    return VisRiga(
        id=r[0],
        occurrence_id=r[1],
        request_id=r[2],
        patient_id=r[3],
        patient_name=r[13],
        service_name=r[14],
        priority=r[15],
        vehicle=r[16],
        operators=r[17],
        confirmation_state=r[4],
        feasibility_state=r[5],
        feasibility_reasons=list(r[10]),
        open_conflicts=r[11],
        address_changed=bool(r[12]) and r[4] == "confermata",  # annullata: nulla da aggiornare
        execution_state=_stato_esecuzione(r),
        execution=r[20],
        assignment_execution_state=_stato_assegnazione(r),
        delivery_state=NON_APPLICABILE,
        agreed_start=r[6],
        expected_start=r[18],
        delay=_ritardo(r),
        duration_s=r[7],
        operator_ids=list(r[9]),
        version=r[8],
    )


def _indirizzo(r: Any) -> VisIndirizzo:
    return VisIndirizzo(
        street=r[0], civic=r[1], city=r[2], postal_code=r[3], floor=r[4], lift=r[5], parking=r[6],
        intercom=r[7], access_notes=r[8], contact_name=r[9], contact_phone=r[10],
    )  # fmt: skip


class ServizioVisite:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    @asynccontextmanager
    async def scrittura(
        self, sessione: Sessione, azione: str, tipo: str = TIPO
    ) -> AsyncIterator[AsyncConnection]:
        async with (
            account.registra_negazioni(self.registro, sessione, azione, tipo),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_CALENDARIO, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_CALENDARIO)

    @staticmethod
    async def _accesso(conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, paziente: uuid.UUID) -> bool:
        return bool((await conn.execute(_ACCESSO_PAZIENTE, {"t": t, "s": s, "p": paziente})).scalar_one())

    async def elenco(
        self, sede: sedi.SedeAttiva, *, da: date, a: date, cursore: uuid.UUID | None, limite: int
    ) -> VisElenco:
        t, s = sede.sessione.tenant_id, sede.site_id
        async with self.scrittura(sede.sessione, A_ELENCO) as conn:
            adesso = self.orologio()
            attore = await sedi.verifica_in(conn, sede, adesso)
            self._consentito(attore, s)
            if a < da or (a - da).days + 1 > GIORNI_MASSIMI:
                raise account.RichiestaNonValida(M_FINESTRA, None, {s}, CH_CALENDARIO, "to")
            z = ZoneInfo(str((await conn.execute(_FUSO, {"t": t, "s": s})).scalar_one()))
            inizio, fine = confini(da, a, z)
            limite = max(1, min(limite, LIMITE_PAGINA))
            righe = (
                await conn.execute(
                    _ELENCO,
                    {
                        "t": t,
                        "s": s,
                        "da": inizio,
                        "a": fine,
                        "cursore": cursore,
                        "lim": limite + 1,
                        "ora": adesso,
                        "paz": permessi.consentito(attore, CH_PAZIENTE, s),
                    },
                )
            ).all()
            pagina = righe[:limite]
            voci = [_riga(r) for r in pagina]
            await con_consegne(conn, t, voci, adesso)
            return VisElenco(
                items=voci,
                next_cursor=pagina[-1][0] if len(righe) > limite else None,
                as_of=adesso,
            )

    async def dettaglio(self, sede: sedi.SedeAttiva, visita: uuid.UUID) -> VisDettaglio:
        t, s = sede.sessione.tenant_id, sede.site_id
        async with self.scrittura(sede.sessione, A_DETTAGLIO) as conn:
            adesso = self.orologio()
            attore = await sedi.verifica_in(conn, sede, adesso)
            self._consentito(attore, s)
            vede = permessi.consentito(attore, CH_PAZIENTE, s)
            r = (
                await conn.execute(_PER_ID, {"t": t, "s": s, "i": visita, "ora": adesso, "paz": vede})
            ).one_or_none()
            if r is None:  # altra sede, altra azienda o inesistente: la stessa risposta
                raise account.NonTrovato(M_NON_TROVATA, None, {s}, CH_CALENDARIO)
            d = (await conn.execute(_DETTAGLIO, {"t": t, "i": visita})).one()
            ass = (await conn.execute(_ASSEGNAZIONI, {"t": t, "i": visita})).all()
            rev = (await conn.execute(_REVISIONI, {"t": t, "i": visita})).all()
            *soste, ritorno = (await conn.execute(_GIRO, {"t": t, "b": ass[0][6]})).all()
            ann = (await conn.execute(_ANNULLAMENTO, {"t": t, "i": visita})).one_or_none()
            indirizzo = None
            if vede and await self._accesso(conn, t, s, r[3]):
                indirizzo = _indirizzo((await conn.execute(_INDIRIZZO, {"t": t, "i": d[7]})).one())
            riga = _riga(r)
            consegne = (await con_consegne(conn, t, [riga], adesso)).get(visita, [])
            rec = (await conn.execute(_RECUPERO, {"t": t, "i": visita})).one_or_none()
            recuperata, giorno, oggi = (
                await conn.execute(_RECUPERA, {"t": t, "o": r[1], "ora": adesso})
            ).one()
            inizio = max(
                riga.expected_start, riga.delay.expected_start if riga.delay else riga.expected_start
            )
            return VisDettaglio(
                **riga.model_dump(),
                changeable=r[4] == "confermata" and r[20] is None and inizio > adesso,
                cancellable=r[4] == "confermata" and r[20] is None and (inizio > adesso or r[21] is not None),
                recoverable=riga.execution_state == "non_eseguita" and giorno == oggi and rec is None,
                recovery=None
                if rec is None
                else VisRecupero(occurrence_id=rec[0], planning_state=rec[1], visit_id=rec[2]),
                recovers_visit_id=recuperata,
                cancellation=None
                if ann is None
                else VisAnnullamento(
                    reason_code=ann[0], scope=ann[1], cancelled_at=ann[2], cancelled_by=ann[3]
                ),
                agreement_revision_no=d[0],
                service_revision_id=d[1],
                confirmed_at=d[2],
                verification=VisVerifica(channel=d[3], outcome=d[4], declared_at=d[5], verified_by=d[6]),
                route_block=VisBlocco(
                    vehicle_id=ass[0][3],
                    planned_departure=ass[0][4],
                    planned_return=ass[0][5],
                    stops=[
                        VisTappa(
                            visit_id=x[0],
                            arrival=x[1],
                            start=x[2],
                            end=x[3],
                            travel_min=x[4],
                            buffer_min=x[5],
                        )
                        for x in soste
                    ],
                    return_travel_min=ritorno[4],
                    return_buffer_min=ritorno[5],
                ),
                assignments=[
                    VisAssegnazione(occurrence_role_slot_id=x[0], operator_id=x[1], member_role=x[2])
                    for x in ass
                ],
                revisions=[
                    VisRevisione(
                        schedule_revision_id=x[0], revision_no=x[1], state=x[2], cause=x[3], reason_code=x[4]
                    )
                    for x in rev
                ],
                address=indirizzo,
                execution_events=await _eventi(conn, t, visita),
                execution_changes=await _modifiche_orari(conn, t, visita),
                deliveries=consegne,
                handovers=await passaggi.di_visita(conn, t, visita),
                previous_registration=None
                if r[20] is not None
                else await passaggi.registrata(conn, t, visita),
            )

    async def mia(self, sessione: Sessione, visita: uuid.UUID) -> VisMiaDettaglio:
        """`GET M/visits/{id}`: solo l'operatore assegnato nella revisione corrente (PER-033), altrimenti 404."""
        async with self.scrittura(sessione, A_MIA) as conn:
            attore, op = await self.operatore_m(conn, sessione)
            return await self.leggi_mia(conn, attore, op, visita)

    async def operatore_m(
        self, conn: AsyncConnection, sessione: Sessione, chiave: str = CH_AGENDA
    ) -> tuple[identita.Attore, uuid.UUID | None]:
        """L'attore e il suo operatore attivo (None: nessuno collegato). 403 a chi non e un Operatore, prima di leggere."""
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        if attore.ruolo != identita.OPERATORE:
            raise account.NonConsentito("ruolo_non_consentito", None, None, chiave)
        valori = {"t": attore.tenant_id, "a": attore.account_id}
        return attore, (await conn.execute(_OPERATORE, valori)).scalar_one_or_none()

    async def leggi_mia(
        self, conn: AsyncConnection, attore: identita.Attore, op: uuid.UUID | None, visita: uuid.UUID
    ) -> VisMiaDettaglio:
        t, ora = attore.tenant_id, self.orologio()
        sede_v = (await conn.execute(_SEDE_VISITA, {"t": t, "i": visita})).scalar_one_or_none()
        if op is None or sede_v is None or not permessi.consentito(attore, CH_AGENDA, sede_v):
            raise account.NonTrovato(M_NON_TROVATA, None, None, CH_AGENDA)
        vede = permessi.consentito(attore, CH_PAZIENTE, sede_v)
        valori = {"t": t, "i": visita, "op": op, "ora": ora, "paz": vede}
        r = (await conn.execute(_PER_ID_MIA, valori)).one_or_none()
        if r is None or not await self._accesso(conn, t, sede_v, r[3]):
            raise account.NonTrovato(M_NON_TROVATA, None, {sede_v}, CH_AGENDA)
        d = (await conn.execute(_DETTAGLIO, {"t": t, "i": visita})).one()
        ass = (await conn.execute(_ASSEGNAZIONI, {"t": t, "i": visita})).all()
        indirizzo = _indirizzo((await conn.execute(_INDIRIZZO, {"t": t, "i": d[7]})).one())
        if not vede:  # il contatto puo essere il paziente stesso
            indirizzo = indirizzo.model_copy(update={"contact_name": None, "contact_phone": None})
        nome, fuso = (await conn.execute(_SEDE, {"t": t, "s": sede_v})).one()
        dotazioni = (await conn.execute(_DOTAZIONI, {"t": t, "o": r[1]})).scalars().all()
        stato = _stato_esecuzione(r)
        visto = (await conn.execute(_IMPRONTE, {"t": t, "op": op, "ids": [visita]})).one()
        assegnazione = _stato_assegnazione(r)
        ferma = assegnazione in ("in_attesa_comunicazione", "non_fattibile")
        registra = r[4] == "confermata" and permessi.consentito(attore, esecuzione.CH_ESECUZIONE, sede_v)
        return VisMiaDettaglio(
            id=r[0],
            site_id=sede_v,
            site_name=nome,
            timezone=fuso,
            service_date=r[6].astimezone(ZoneInfo(fuso)).date(),
            patient_name=r[13],
            service_name=r[14],
            priority=r[15],
            delay=_ritardo(r),
            agreed_start=r[6],
            expected_start=r[18],
            duration_s=r[7],
            confirmation_state=r[4],
            execution_state=stato,
            execution=r[20],
            execution_events=await _eventi(conn, t, visita),
            actions=esecuzione.azioni_ammesse(stato, ora, ass[0][4], ass[0][5])
            if registra and not ferma
            else [],
            actions_from=ass[0][4],
            actions_until=ass[0][5] + esecuzione.SCADENZA_APERTURA if registra else None,
            agreement_revision=visto[1],
            revision=visto[2],
            modified=visto[3] is not None and visto[3] != visto[2],
            assignment_execution_state=assegnazione,
            delivery_state="consegnata"
            if visto[4] == visto[2]
            else "non_consegnata"
            if visto[4] is None
            else "aggiornamento_non_consegnato",
            address=indirizzo,
            team=[
                VisAssegnazione(occurrence_role_slot_id=x[0], operator_id=x[1], member_role=x[2]) for x in ass
            ],
            operators=r[17],
            vehicle_id=ass[0][3],
            vehicle=r[16],
            equipment=list(dotazioni),
            instructions=(await conn.execute(_ISTRUZIONI, {"t": t, "i": visita})).scalar_one_or_none(),
            version=r[8],
        )
