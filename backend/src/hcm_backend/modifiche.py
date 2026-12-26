"""Modifica assistita di UNA visita e assegnazione manuale (W-HUB-009, W-HUB-003, W-REQ-009, W-HUB-005, W-HUB-030;
CA-HUB-009-01, CA-HUB-003-01, CA-REQ-009-01, CA-HUB-030-01; PER-023, PER-024; HCM-08:178-179; UI-VIS-02/03;
BR-ORG-004/005, BR-ADM-001, BR-VEH-002; DEC-105; DoR M06 §9).

- `POST S/planning/manual-previews` (PER-023): riceve cio che l'Amministrativo vorrebbe cambiare in UNA visita confermata
  (`visit_id`) oppure l'assegnazione completa di UNA occorrenza da pianificare (`occurrence_id`). Risponde con prima e
  dopo, violazioni, avvisi (attrezzature mancanti, cambi di mezzo nel turno), risorse compatibili e fino a tre
  alternative. Non applica nulla. Solo un'anteprima FATTIBILE che cambia qualcosa si salva e ha un `id` da confermare:
  una violazione non si puo forzare (nessuna deroga, BR-ORG-005).
- `POST S/planning/manual-previews/{id}/confirm` (PER-024, `Idempotency-Key`, `If-Match` = digest): rilegge tutto sotto
  gli stessi lock della conferma di una proposta e rivalida. Occorrenza: e la conferma ordinaria con i controlli in piu
  di questo modulo. Visita: nuova revisione di calendario `modifica` con motivo; le occupazioni vecchie si liberano e le
  nuove si prendono nello stesso istante; l'accordo cambia SOLO se cambiano inizio, durata o domicilio, e allora serve
  una nuova verifica col paziente. La revisione e l'accordo precedenti restano come storico.

Scelte dichiarate (DEC-105):
- Si parte sempre dall'ACCORDO della visita (durata e domicilio dello snapshot), non dall'anagrafica di oggi. Il domicilio
  nuovo del paziente entra solo su richiesta esplicita (`use_current_address`), una visita alla volta.
- Oltre al validatore valgono, per chi si assegna a mano, account sospeso, trasferimento altrove e sforamento: qui sono
  violazioni, perche la persona sta scegliendo adesso quella risorsa.
- Una visita il cui mezzo e gia dovuto partire non si modifica (esecuzione: M08).
- Le altre visite del giro non si spostano mai (DEC-119 p.7): la visita resta nel suo giro finche si puo, altrimenti ha
  un'uscita sua o entra in un altro giro dello stesso mezzo e della stessa squadra (`collocazione.py`); chi resta si
  ricompone in una revisione `ricomposizione`. L'anteprima dichiara le visite del giro (`other_stops`) e quelle il cui
  giro cambia (`affected_visit_ids`).
- Un cambio di mezzo fra due uscite dello stesso turno di un operatore si fa solo in sede e con un'approvazione esplicita
  dei cambi visti (`approved_vehicle_changes`, W-VEH-004); un'attrezzatura mancante si segnala e basta (W-VEH-006, DEC-76).

Solo UUID, codici e istanti in risposte, storico, audit, outbox e log: nessun dato personale.
"""

# ruff: noqa: E501 (testo lungo; SQL con frammenti costanti)
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import time
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Literal, get_args

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    ambito,
    caricamento,
    collocazione,
    conferma,
    contesto,
    giri,
    occupazioni,
    passaggi,
    percorso,
    permessi,
    pianificazione,
    previsioni,
    rimedi,
    rivalutazione,
    sedi,
    storico,
    validatore,
    viaggi,
)
from hcm_backend.assegnazione_veicoli import Uso, libero
from hcm_backend.cambio_mezzo import (
    Approvati,
    ManCambioMezzo,
    Uscita,
    cambi_di_mezzo,
    esigi_approvazione,
    uscite_del_turno,
)
from hcm_backend.conferma import ConfEsito, ConfVerifica
from hcm_backend.fattibilita import SENZA_MARGINE, verifica_entro_turno
from hcm_backend.fattibilita_corrente import visita_del_blocco
from hcm_backend.idoneita import Posto, dotazioni_mancanti, puo_guidare, qualifiche_attive
from hcm_backend.pianificazione import PianAssegnazione, PianCambio, Verifica
from hcm_backend.slot import Risorse
from hcm_backend.validatore import CambioProposto, Violazione

CH_SLOT = pianificazione.CH_SLOT  # PER-023
CH_CONFERMA = conferma.CH_CONFERMA  # PER-024
A_ANTEPRIMA = "pianificazione.anteprima_manuale"
A_CONFERMA = "pianificazione.conferma_manuale"
TIPO = pianificazione.TIPO
M_VISITA = "visita_non_disponibile"
M_ANTEPRIMA = "anteprima_non_disponibile"
ALGORITMO = "manuale-1"
EVENTO_STORICO = "visita.modificata"
EVENTO_OPERATORI = "visita.operatori_cambiati"
MASSIMO_POSTI = 50

Motivo = Literal[
    "richiesta_paziente", "indisponibilita_risorsa", "esigenza_operativa", "correzione_dati", "altro"
]
MOTIVI: tuple[str, ...] = get_args(Motivo)  # PROVVISORI (DEC-105); copia congelata nella migrazione 0050
Campo = Literal["start", "duration", "vehicle", "operators", "address", "travel"]
DELL_ACCORDO: frozenset[Campo] = frozenset({"start", "duration", "address"})


class VisitaNonModificabile(account.ConflittoRisorsa):
    voce = ("visita_non_modificabile", "La visita e annullata, gia partita o conclusa: non si modifica")


class MotivoMancante(account.RichiestaNonValida):
    voce = ("motivo_mancante", "Serve il motivo della modifica")


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------


class ManAnteprimaIn(BaseModel):
    """UNA visita confermata (solo i campi da cambiare) oppure UNA occorrenza da pianificare (assegnazione completa).
    Nessun elenco di visite: la modifica massiva non esiste (CA-HUB-005-01)."""

    model_config = ConfigDict(extra="forbid")

    visit_id: uuid.UUID | None = None
    occurrence_id: uuid.UUID | None = None
    start: AwareDatetime | None = None
    duration_s: int | None = Field(default=None, ge=1, le=86400)
    vehicle_id: uuid.UUID | None = None
    assignments: list[PianAssegnazione] | None = Field(default=None, min_length=1, max_length=MASSIMO_POSTI)
    use_current_address: bool = False

    @model_validator(mode="after")
    def _coerente(self) -> ManAnteprimaIn:
        if (self.visit_id is None) == (self.occurrence_id is None):
            raise ValueError("visita o occorrenza, una sola")
        if (
            self.start is not None and not 2000 <= self.start.year <= 2200
        ):  # oltre, i conti sugli istanti traboccano
            raise ValueError("inizio non plausibile")
        if self.occurrence_id is not None:
            if self.start is None or self.vehicle_id is None or self.assignments is None:
                raise ValueError("per un'occorrenza servono inizio, mezzo e assegnazioni")
            if self.duration_s is not None or self.use_current_address:
                raise ValueError("durata e domicilio di un'occorrenza vengono dalla richiesta")
        if self.assignments is not None:
            if sum(a.member_role == "conducente" for a in self.assignments) != 1:
                raise ValueError("un solo conducente")
            if len({a.occurrence_role_slot_id for a in self.assignments}) != len(self.assignments):
                raise ValueError("un posto si assegna una volta")
        return self


class ManCompatibili(BaseModel):
    """Chi puo occupare il posto e quale mezzo e libero per l'uscita proposta (UI-VIS-03)."""

    occurrence_role_slot_id: uuid.UUID
    operator_ids: list[uuid.UUID]


class ManAlternativa(BaseModel):
    kind: Literal["veicolo", "operatore", "slot"]
    change: PianCambio


class ManAnteprima(BaseModel):
    """`id`, `digest` ed `expires_at` solo se l'anteprima si puo confermare. `proposed` nullo: orario fuori dalla
    disponibilita o coordinate mancanti, quindi nessuna uscita calcolabile (mai un viaggio a zero)."""

    id: uuid.UUID | None
    digest: str | None
    expires_at: datetime | None
    visit_id: uuid.UUID | None
    occurrence_id: uuid.UUID
    request_id: uuid.UUID
    window_start: datetime
    window_end: datetime
    feasible: bool
    violations: list[str]
    current: PianCambio | None
    proposed: PianCambio | None
    # dopo la modifica la visita comincia comunque piu tardi dell'orario concordato (ritardo gia approvato, DEC-130)
    expected_start: datetime | None = None
    address_changed: bool
    changed_fields: list[Campo]
    patient_verification_required: bool
    missing_equipment: list[uuid.UUID]
    vehicle_changes: list[ManCambioMezzo]
    alternatives: list[ManAlternativa]
    compatible_vehicle_ids: list[uuid.UUID]
    compatible_operators: list[ManCompatibili]
    driver_ids: list[uuid.UUID]
    # visite gia confermate il cui giro cambia (orario, persone e mezzo restano): quelle lasciate e quelle raggiunte
    affected_visit_ids: list[uuid.UUID]
    as_of: datetime


class ManCambioApprovato(BaseModel):
    """Un cambio di mezzo VISTO nell'anteprima (`vehicle_changes`) e approvato da chi conferma."""

    model_config = ConfigDict(extra="forbid")

    operator_id: uuid.UUID
    other_vehicle_id: uuid.UUID


class ManConferma(BaseModel):
    """`reason_code` obbligatorio per una visita, assente per un'occorrenza. `patient_verification` obbligatoria se
    cambia l'accordo (o per un'occorrenza), altrimenti assente."""

    model_config = ConfigDict(extra="forbid")

    reason_code: Motivo | None = None
    patient_verification: conferma.ConfVerifica | None = None
    approved_vehicle_changes: list[ManCambioApprovato] = Field(default_factory=list, max_length=MASSIMO_POSTI)

    def approvati(self) -> frozenset[tuple[uuid.UUID, uuid.UUID]]:
        return frozenset((x.operator_id, x.other_vehicle_id) for x in self.approved_vehicle_changes)


class ManEsito(BaseModel):
    preview_id: uuid.UUID
    visit_id: uuid.UUID
    occurrence_id: uuid.UUID
    schedule_revision_id: uuid.UUID
    revision_no: int
    revalidated: bool


# --- SQL ---------------------------------------------------------------------------------------------------------

_VISITA = "SELECT occurrence_id, lifecycle_state, current_schedule_revision_id, current_agreement_id FROM visit WHERE tenant_id = :t AND site_id = :s AND id = :i"
_USCITA_VISITA = text(
    "SELECT min(b.planned_departure), max(b.planned_return) FROM visit_role_assignment a "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE a.tenant_id = :t AND a.visit_schedule_revision_id = :r"
)
_CAMBIO = text(
    "INSERT INTO proposal_change (id, tenant_id, site_id, proposal_id, occurrence_id, proposed_start, duration_s, "
    "vehicle_id, planned_departure, planned_return, visit_id, base_schedule_revision_id, source_address_id, "
    "joined_block_id, second_joined_block_id) "
    "VALUES (:id, :t, :s, :p, :o, :st, :d, :v, :pd, :pr, :vis, :base, :ind, :g1, :g2)"
)
_ANTEPRIMA = text(
    "SELECT p.digest, p.state, p.expires_at, c.id, c.occurrence_id, c.proposed_start, c.duration_s, c.vehicle_id, "
    "c.planned_departure, c.planned_return, c.visit_id, c.base_schedule_revision_id, c.source_address_id, "
    "array_remove(ARRAY[c.joined_block_id, c.second_joined_block_id], NULL) "
    "FROM planning_proposal p JOIN proposal_change c ON c.tenant_id = p.tenant_id AND c.proposal_id = p.id "
    "WHERE p.tenant_id = :t AND p.site_id = :s AND p.id = :i AND p.kind = 'manuale' FOR UPDATE OF p"
)
_BERSAGLIO = text(
    "SELECT c.visit_id, c.occurrence_id FROM planning_proposal p "
    "JOIN proposal_change c ON c.tenant_id = p.tenant_id AND c.proposal_id = p.id "
    "WHERE p.tenant_id = :t AND p.site_id = :s AND p.id = :i AND p.kind = 'manuale'"
)
_REVISIONE = text(
    "INSERT INTO schedule_revision (tenant_id, site_id, cause, reason_code, source_proposal_id, approved_by) "
    "VALUES (:t, :s, 'modifica', :m, :p, :by) RETURNING id, revision_no"
)
_SNAPSHOT_COPIA = text(
    "INSERT INTO visit_address_snapshot (id, tenant_id, site_id, source_address_id, street, civic, city, postal_code, "
    "coordinates, geocode_quality, contact_name, contact_phone, floor, lift, parking, intercom, access_notes) "
    "SELECT :id, n.tenant_id, n.site_id, n.source_address_id, n.street, n.civic, n.city, n.postal_code, n.coordinates, "
    "n.geocode_quality, n.contact_name, n.contact_phone, n.floor, n.lift, n.parking, n.intercom, n.access_notes "
    "FROM visit_agreement_revision g JOIN visit_address_snapshot n ON n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id "
    "WHERE g.tenant_id = :t AND g.id = :g"
)
# il domicilio scelto resta quello corrente fino al commit (un cambio di anagrafica concorrente aspetta)
_DOMICILIO_CORRENTE = text(
    "SELECT 1 FROM patient_address WHERE tenant_id = :t AND id = :i AND superseded_at IS NULL FOR SHARE"
)
_ACCORDO = text(
    "INSERT INTO visit_agreement_revision (id, tenant_id, site_id, visit_id, revision_no, agreed_start, duration_s, "
    "service_revision_id, address_snapshot_id, patient_verification_id, confirmed_by) "
    "SELECT :id, g.tenant_id, g.site_id, g.visit_id, g.revision_no + 1, :st, :d, g.service_revision_id, :sn, :ver, :by "
    "FROM visit_agreement_revision g WHERE g.tenant_id = :t AND g.id = :g"
)
_REV_VISITA = text(
    "INSERT INTO visit_schedule_revision (id, tenant_id, site_id, visit_id, schedule_revision_id, agreement_revision_id, "
    "state, feasibility_at_commit, supersedes_id) VALUES (:id, :t, :s, :v, :rev, :ag, 'corrente', 'fattibile', :prima)"
)
_AGGIORNA_VISITA = text(
    "UPDATE visit SET current_agreement_id = :ag, current_schedule_revision_id = :rv WHERE tenant_id = :t AND id = :v"
)
_OUTBOX = text(
    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload, ambito) "
    "VALUES (:t, 'visita_modificata', :agg, CAST(:payload AS jsonb), :ambito)"
)


# --- Regole pure ---------------------------------------------------------------------------------------------------


def campi_cambiati(prima: CambioProposto, dopo: CambioProposto, domicilio: bool) -> list[Campo]:
    """Cosa cambia davvero fra la revisione corrente e la proposta, in ordine stabile. Il conducente fa parte
    della squadra. `travel`: solo partenza, rientro o altre visite del giro, perche margini, coordinate o giri vicini
    sono cambiati dopo la conferma."""
    esito: list[Campo] = []
    if prima.inizio != dopo.inizio:
        esito.append("start")
    if prima.occorrenza.durata_s != dopo.occorrenza.durata_s:
        esito.append("duration")
    if prima.veicolo != dopo.veicolo:
        esito.append("vehicle")
    if dict(prima.assegnati) != dict(dopo.assegnati) or prima.conducente != dopo.conducente:
        esito.append("operators")
    if domicilio:
        esito.append("address")
    if not DELL_ACCORDO & set(esito) and (prima.partenza, prima.rientro, _altre(prima)) != (
        dopo.partenza,
        dopo.rientro,
        _altre(dopo),
    ):
        esito.append("travel")
    return esito


def _altre(c: CambioProposto) -> set[uuid.UUID]:
    return {f.occorrenza for f in c.vicine}


def coinvolte(x: collocazione.Collocazione, prima: CambioProposto | None) -> list[uuid.UUID]:
    """Le visite gia confermate il cui giro cambia, in ordine di orario."""
    vicine = {f for f in (*x.cambio.vicine, *(prima.vicine if prima is not None else ()))}
    return [f.visita for f in giri.ordina(vicine) if f.visita is not None]


def _uscite_rimaste(
    x: collocazione.Collocazione | None, corrente: rivalutazione.VisitaValutata | None
) -> list[Uscita]:
    """Le uscite delle visite lasciate, con il mezzo di prima: se la visita ne prende un altro e un cambio di mezzo."""
    if x is None or corrente is None:
        return []
    prima = corrente.cambio
    return [
        Uscita(op, uuid.uuid5(corrente.blocco, str(n)), prima.veicolo, p.partenza, p.rientro)
        for n, p in enumerate(x.resto)
        for _, op in prima.assegnati
    ]


def violazioni(
    c: CambioProposto, r: Risorse, adesso: datetime, per_operatore: Mapping[uuid.UUID, frozenset[str]]
) -> list[str]:
    """Codici del validatore piu quelli delle persone scelte; un'uscita gia passata non si propone."""
    codici = validatore.codici(c, r, adesso)
    if c.partenza < adesso and not c.in_corsa:
        codici.append("fuori_finestra")
    noti = {o.id for o in r.operatori}  # chi non ha un turno qui ha gia il codice del validatore
    codici.extend(m for op in sorted(per_operatore, key=str) if op in noti for m in sorted(per_operatore[op]))
    return list(dict.fromkeys(codici))


def attrezzature_mancanti(c: CambioProposto, r: Risorse) -> list[uuid.UUID]:
    """Attrezzature della visita che NESSUN membro della squadra possiede (sono condivise, DEC-93 p.5)."""
    scelti = {o for _, o in c.assegnati}
    possedute = [d for o in r.operatori if o.id in scelti for d in o.dotazioni]
    return list(dotazioni_mancanti(c.occorrenza.dotazioni, possedute, c.occorrenza.giorno))


def compatibili(
    c: CambioProposto, r: Risorse, posti_id: Mapping[Posto, uuid.UUID]
) -> tuple[list[uuid.UUID], list[ManCompatibili], list[uuid.UUID]]:
    """Mezzi liberi, operatori adatti a ogni posto e chi fra loro puo guidare, per l'uscita proposta."""
    uso = Uso(c.occorrenza.id, r.sede.id, c.partenza, c.rientro)
    mezzi = [m.id for m in sorted(r.mezzi, key=lambda m: m.dati.codice) if libero(m.dati, uso)]
    visita = visita_del_blocco(c)
    liberi = [
        o
        for o in r.operatori
        if o.profilo.attivo
        and o.nella_sede
        and verifica_entro_turno(o.segmenti, visita, SENZA_MARGINE, o.occupazioni) is None
    ]
    posti = [
        ManCompatibili(
            occurrence_role_slot_id=sid,
            operator_ids=[
                o.id
                for o in liberi
                if p.qualification_id in qualifiche_attive(o.profilo, c.occorrenza.giorno)
            ],
        )
        for p, sid in sorted(posti_id.items(), key=lambda x: (x[0].qualification_id.int, x[0].indice))
    ]
    utili = {o for x in posti for o in x.operator_ids}
    guida = [o.id for o in liberi if o.id in utili and puo_guidare(o.profilo, o.autorizzato_guida)]
    return mezzi, posti, guida


def _con_scelta(
    c: CambioProposto,
    posti_id: Mapping[Posto, uuid.UUID],
    mezzi: list[uuid.UUID],
    posti: list[ManCompatibili],
    guida: list[uuid.UUID],
) -> tuple[list[uuid.UUID], list[ManCompatibili], list[uuid.UUID]]:
    """Gli elenchi con in piu il mezzo, la squadra e il conducente della proposta fattibile."""

    def con(ids: list[uuid.UUID], x: uuid.UUID) -> list[uuid.UUID]:
        return ids if x in ids else [x, *ids]

    scelti = {posti_id[p]: o for p, o in c.assegnati}
    return (
        con(mezzi, c.veicolo),
        [
            ManCompatibili(
                occurrence_role_slot_id=p.occurrence_role_slot_id,
                operator_ids=con(p.operator_ids, scelti[p.occurrence_role_slot_id]),
            )
            for p in posti
        ],
        con(guida, c.conducente),
    )


def _approvazione(dati: ManConferma) -> list[str]:
    return sorted(f"{o}:{v}" for o, v in dati.approvati())


def _impronta(sede: uuid.UUID, anteprima: uuid.UUID, digest: str, dati: ManConferma) -> str:
    v = dati.patient_verification
    corpo = {
        "s": str(sede),
        "p": str(anteprima),
        "d": digest,
        "m": dati.reason_code,
        "mezzo": _approvazione(dati),
        "v": None
        if v is None
        else [str(v.occurrence_id), v.channel, v.outcome, v.declared_at.astimezone(UTC).isoformat()],
    }
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


async def rivedi_visita(
    conn: AsyncConnection,
    x: percorso.Contesto,
    c: PianCambio,
    visita: uuid.UUID,
    base: uuid.UUID,
    accordo: uuid.UUID,
    v: ConfVerifica | None,
    nuovo_domicilio: uuid.UUID | None = None,
) -> percorso.VisitaNuova:
    """La revisione nuova di una visita confermata, al posto di `base`. Con la verifica del paziente nasce anche un accordo
    nuovo; senza, resta quello di prima. Il giro lo scrive poi `percorso.scrivi_giro`."""
    t, s, by, rv_id = x.tenant, x.sede, x.autore, uuid.uuid4()
    if v is not None:
        nuovo, ver, snap = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        if nuovo_domicilio is not None:
            await conn.execute(conferma._SNAPSHOT, {"id": snap, "t": t, "s": s, "ind": nuovo_domicilio})
        else:
            await conn.execute(_SNAPSHOT_COPIA, {"id": snap, "t": t, "g": accordo})
        await conn.execute(
            conferma._VERIFICA_DB,
            {
                "id": ver,
                "t": t,
                "s": s,
                "v": visita,
                "ch": v.channel,
                "dc": v.declared_at,
                "by": by,
                "imp": None,
            },
        )
        await conn.execute(
            _ACCORDO,
            {"id": nuovo, "t": t, "g": accordo, "st": c.proposed_start, "d": c.duration_s, "sn": snap, "ver": ver,
             "by": by},
        )  # fmt: skip
        accordo = nuovo
    await conn.execute(percorso.SUPERA, {"t": t, "i": base})
    await conn.execute(
        _REV_VISITA,
        {"id": rv_id, "t": t, "s": s, "v": visita, "rev": x.revisione, "ag": accordo, "prima": base},
    )
    await conn.execute(_AGGIORNA_VISITA, {"t": t, "v": visita, "ag": accordo, "rv": rv_id})
    return percorso.VisitaNuova(c.occurrence_id, visita, rv_id, pianificazione.posti_assegnati(c))


# --- Servizio ------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Lettura:
    dati: caricamento.DatiOccorrenza
    corrente: rivalutazione.VisitaValutata | None
    cambio: CambioProposto | None  # None: nessuna uscita calcolabile
    diverso: bool  # l'anagrafica ha un domicilio diverso da quello dell'accordo
    bloccanti: list[str]  # perche `cambio` manca
    domicilio: uuid.UUID | None  # indirizzo corrente, se l'accordo ci passa
    scelta: collocazione.Collocazione | None
    sola: (
        collocazione.Collocazione | None
    )  # la stessa visita con un'uscita sua: base di risorse compatibili e rimedi
    risorse: Risorse  # senza le occupazioni della visita stessa
    proponibili: Risorse  # per un'uscita sua
    per_operatore: dict[uuid.UUID, frozenset[str]]
    cambi: list[ManCambioMezzo]
    contatori: dict[date, int]


class ServizioModifiche:
    def __init__(self, servizio: conferma.ServizioConferma) -> None:
        self.servizio = servizio
        self.base = servizio.base
        self.engine, self.registro, self.orologio = servizio.engine, servizio.registro, servizio.orologio

    # -- anteprima -------------------------------------------------------------------------------

    async def _leggi(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, dati: ManAnteprimaIn, adesso: datetime
    ) -> _Lettura:
        corrente: rivalutazione.VisitaValutata | None = None
        if dati.visit_id is not None:
            riga = (await conn.execute(text(_VISITA), {"t": t, "s": s, "i": dati.visit_id})).one_or_none()
            if riga is None:  # altra sede, altra azienda o inesistente: la stessa risposta
                raise account.NonTrovato(M_VISITA, None, {s}, CH_SLOT)
            if riga[1] != "confermata":
                raise VisitaNonModificabile("visita_non_modificabile", dati.visit_id, {s}, CH_SLOT)
            corrente = (await rivalutazione.valuta_visite(conn, t, s, [dati.visit_id]))[0][dati.visit_id]
            if await previsioni.cominciata(conn, t, s, dati.visit_id, adesso):
                raise VisitaNonModificabile("visita_non_modificabile", dati.visit_id, {s}, CH_SLOT)
            oid = corrente.occorrenza
        else:
            assert dati.occurrence_id is not None  # noqa: S101 (garantito dal modello)
            oid = dati.occurrence_id
        d = (await caricamento.carica_occorrenze(conn, t, s, [oid])).get(oid)
        if d is None:
            raise account.NonTrovato(pianificazione.M_OCCORRENZA, None, {s}, CH_SLOT)
        if corrente is None and (
            d.stato not in pianificazione.PENDENTI or d.stato_richiesta not in pianificazione.RICHIESTA_APERTA
        ):
            raise pianificazione.OccorrenzaNonPianificabile(
                pianificazione.M_NON_PIANIFICABILE, oid, {s}, CH_SLOT
            )
        base = corrente.cambio if corrente is not None else None
        occ = base.occorrenza if base is not None else d.occorrenza
        domicilio: uuid.UUID | None = None
        diverso = base is not None and await self._domicilio_diverso(conn, t, dati.visit_id, d.indirizzo)
        if dati.use_current_address and diverso:
            domicilio = d.indirizzo
            occ = dataclasses.replace(occ, domicilio=d.occorrenza.domicilio)
        if dati.duration_s is not None:
            occ = dataclasses.replace(occ, durata_s=dati.duration_s)
        limiti = [occ.inizio_finestra, occ.fine_finestra]
        if base is not None:
            limiti += [base.partenza, base.rientro]
        da, a = min(limiti) - timedelta(days=1), max(limiti) + timedelta(days=2)  # viaggi e durata compresi
        risorse = await caricamento.carica_risorse(conn, t, s, da, a)
        propria = self._propria(corrente)
        posti = {v: k for k, v in d.posti_id.items()}
        if dati.assignments is not None:
            if any(x.occurrence_role_slot_id not in posti for x in dati.assignments):
                raise conferma.SelezioneNonValida(s, "assignments")
            assegnati = tuple((posti[x.occurrence_role_slot_id], x.operator_id) for x in dati.assignments)
            conducente = next(x.operator_id for x in dati.assignments if x.member_role == "conducente")
        else:
            assert base is not None  # noqa: S101 (il modello le impone per un'occorrenza)
            assegnati, conducente = base.assegnati, base.conducente
        inizio = dati.start.astimezone(UTC) if dati.start is not None else None
        if inizio is None:
            assert base is not None  # noqa: S101
            inizio = base.inizio
        veicolo = dati.vehicle_id
        if veicolo is None:
            assert base is not None  # noqa: S101
            veicolo = base.veicolo
        scelta: collocazione.Collocazione | None = None
        sola: collocazione.Collocazione | None = None
        bloccanti: list[str] = []
        if (
            dati.use_current_address and d.indirizzo is None
        ):  # chiesto un domicilio che non c'e: mai quello vecchio
            bloccanti = ["dati_non_disponibili"]
        elif not occ.inizio_finestra <= inizio < occ.fine_finestra:
            bloccanti = ["fuori_finestra"]
        else:
            try:
                partenza, rientro = validatore.blocco(occ, inizio, risorse.sede)
                scelta, sola = collocazione.scegli(
                    CambioProposto(occ, inizio, veicolo, assegnati, conducente, partenza, rientro),
                    risorse,
                    adesso,
                    propria,
                )
            except viaggi.DatiNonDisponibili:
                bloccanti = ["dati_non_disponibili"]
        per_operatore: dict[uuid.UUID, frozenset[str]] = {}
        cambi: list[ManCambioMezzo] = []
        cambio = scelta.cambio if scelta is not None else None
        libere = collocazione.senza_propria(risorse, propria)
        if cambio is not None:
            per_operatore = await rivalutazione.motivi_operatore(conn, t, s, cambio)
            uscite = await uscite_del_turno(conn, t, s, cambio, self._sostituiti(cambio, corrente))
            uscite += _uscite_rimaste(scelta, corrente)
            cambi = cambi_di_mezzo(cambio, s, uscite)
        return _Lettura(
            dati=d,
            corrente=corrente,
            cambio=cambio,
            diverso=diverso,
            bloccanti=bloccanti,
            domicilio=domicilio,
            scelta=scelta,
            sola=sola,
            risorse=scelta.risorse if scelta is not None else libere,
            proponibili=await rivalutazione.risorse_proponibili(
                conn, t, sola.risorse if sola is not None else libere, da, a
            ),
            per_operatore=per_operatore,
            cambi=cambi,
            contatori=await pianificazione.leggi_contatori(conn, t, s, da, a),
        )

    @staticmethod
    async def _domicilio_diverso(
        conn: AsyncConnection, t: uuid.UUID, visita: uuid.UUID | None, indirizzo: uuid.UUID | None
    ) -> bool:
        origine = (
            await conn.execute(
                text(
                    "SELECT n.source_address_id FROM visit v "
                    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
                    "JOIN visit_address_snapshot n ON n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id "
                    "WHERE v.tenant_id = :t AND v.id = :v"
                ),
                {"t": t, "v": visita},
            )
        ).scalar_one_or_none()
        return indirizzo is not None and origine != indirizzo

    @staticmethod
    def _propria(corrente: rivalutazione.VisitaValutata | None) -> collocazione.Propria | None:
        if corrente is None:
            return None
        return collocazione.Propria(corrente.blocco, corrente.cambio, corrente.proprie)

    @staticmethod
    def _sostituiti(c: CambioProposto, corrente: rivalutazione.VisitaValutata | None) -> set[uuid.UUID]:
        """I giri che la modifica sostituira (quello della visita e quelli in cui entra): non contano come altre uscite
        del turno. Le visite lasciate si: `_uscite_rimaste`."""
        return {*c.blocchi, *([corrente.blocco] if corrente is not None else [])}

    async def anteprima(
        self, sede: sedi.SedeAttiva, dati: ManAnteprimaIn, verifica: Verifica
    ) -> ManAnteprima:
        adesso = self.orologio()
        t, s = sede.sessione.tenant_id, sede.site_id

        async def lettura_e_calcolo() -> tuple[_Lettura, list[str], list[rimedi.Rimedio]]:
            async with self.base.scrittura(sede.sessione, A_ANTEPRIMA, istantanea=True) as conn:
                attore = await verifica(conn)
                if not permessi.consentito(attore, CH_SLOT, s):
                    raise account.NonConsentito("permesso_negato", None, {s}, CH_SLOT)
                x = await self._leggi(conn, t, s, dati, adesso)
            c = x.cambio
            codici = x.bloccanti if c is None else violazioni(c, x.risorse, adesso, x.per_operatore)
            trovati: list[rimedi.Rimedio] = []
            if (
                codici and x.sola is not None
            ):  # calcolo fuori dalla transazione, al piu il tetto di 5 s della ricerca
                trovati = await asyncio.to_thread(
                    rimedi.proponi, x.sola.cambio, codici, x.proponibili, adesso, time.monotonic
                )
            viaggi.esigi_completi()
            return x, codici, trovati

        x, codici, trovati = await self.base.stime.con_stime(t, s, lettura_e_calcolo)
        base = x.corrente.cambio if x.corrente is not None else None
        c = x.cambio
        campi: list[Campo] = []
        if base is not None and c is not None:
            campi = campi_cambiati(base, c, x.domicilio is not None)
        elif base is not None:  # nessuna uscita calcolabile: cosa si e chiesto di cambiare
            inizio = dati.start.astimezone(UTC) if dati.start is not None else base.inizio
            campi = ["start"] if inizio != base.inizio else []
            if x.domicilio is not None:
                campi.append("address")
        mezzi: list[uuid.UUID] = []
        posti: list[ManCompatibili] = []
        guida: list[uuid.UUID] = []
        if c is not None and x.sola is not None:
            mezzi, posti, guida = compatibili(x.sola.cambio, x.proponibili, x.dati.posti_id)
            if (
                not codici
            ):  # nel giro il mezzo e la squadra scelti sono occupati solo da quel giro: restano compatibili
                mezzi, posti, guida = _con_scelta(c, x.dati.posti_id, mezzi, posti, guida)
        proposto = pianificazione.cambio_da_proposto(x.dati, c) if c is not None else None
        if proposto is not None and x.scelta is not None:
            proposto.joined_block_ids = list(x.scelta.uniti)
        fattibile = not codici
        salvata: tuple[uuid.UUID, str, datetime] | None = None
        if fattibile and proposto is not None and (base is None or campi):
            salvata = await self._salva(sede, dati, x, proposto, adesso)
        return ManAnteprima(
            id=salvata[0] if salvata else None,
            digest=salvata[1] if salvata else None,
            expires_at=salvata[2] if salvata else None,
            visit_id=dati.visit_id,
            occurrence_id=x.dati.occorrenza.id,
            request_id=x.dati.richiesta,
            window_start=x.dati.occorrenza.inizio_finestra,
            window_end=x.dati.occorrenza.fine_finestra,
            feasible=fattibile,
            violations=codici,
            current=pianificazione.cambio_da_proposto(x.dati, base) if base is not None else None,
            proposed=proposto,
            expected_start=c.fermata.inizio if c is not None and c.ritardo_s else None,
            address_changed=x.diverso,
            changed_fields=campi,
            patient_verification_required=base is None or bool(DELL_ACCORDO & set(campi)),
            missing_equipment=attrezzature_mancanti(c, x.risorse) if c is not None else [],
            vehicle_changes=x.cambi,
            alternatives=[
                ManAlternativa(kind=r.tipo, change=pianificazione.cambio_da_proposto(x.dati, r.cambio))
                for r in trovati
            ],
            compatible_vehicle_ids=mezzi,
            compatible_operators=posti,
            driver_ids=guida,
            affected_visit_ids=coinvolte(x.scelta, base)
            if x.scelta is not None and (campi or base is None)
            else [],
            as_of=adesso,
        )

    async def _salva(
        self, sede: sedi.SedeAttiva, dati: ManAnteprimaIn, x: _Lettura, c: PianCambio, adesso: datetime
    ) -> tuple[uuid.UUID, str, datetime]:
        """Proposta `manuale` con un solo cambio: nessuna visita, nessuna occupazione, nessun impegno."""
        t, s, fuso = sede.sessione.tenant_id, sede.site_id, x.risorse.sede.fuso
        corsa, pid, cid = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
        scadenza = adesso + pianificazione.VALIDITA
        giorni = set(ambito.giorni_toccati(c.planned_departure, c.planned_return, fuso))
        giorni.add(x.dati.occorrenza.giorno)
        if x.corrente is not None:
            giorni.update(ambito.giorni_toccati(x.corrente.cambio.partenza, x.corrente.cambio.rientro, fuso))
        for giro in x.risorse.giri:  # le visite rimaste stanno dentro l'uscita di prima: nessun giorno in piu
            if giro.id in c.joined_block_ids:
                giorni.update(ambito.giorni_toccati(*giro.intervallo, fuso))
        scope = {g: x.contatori.get(g, 1) for g in sorted(giorni)}
        dg = pianificazione.digest_proposta(pid, "manuale", [c], scope)
        async with self.base.scrittura(sede.sessione, A_ANTEPRIMA) as conn:
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            if not permessi.consentito(attore, CH_SLOT, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_SLOT)
            await pianificazione.richiesta_ancora_qui(conn, t, s, x.dati.richiesta)
            await conn.execute(
                pianificazione._RUN,
                {
                    "id": corsa, "t": t, "s": s, "r": x.dati.richiesta, "k": "manuale", "ref": adesso, "dg": dg,
                    "alg": ALGORITMO, "cls": "FEASIBLE", "cod": [], "i": adesso, "f": max(self.orologio(), adesso),
                    "by": attore.account_id, "job": None,
                },
            )  # fmt: skip
            for g in scope:
                await conn.execute(pianificazione._SCOPE_RIGA, {"t": t, "s": s, "g": g})
            assert x.scelta is not None  # noqa: S101 (si salva solo una proposta calcolata)
            viaggio = validatore.percorso(x.scelta.cambio, x.risorse.sede).viaggio_min
            await conn.execute(
                pianificazione._PROPOSTA,
                {
                    "id": pid, "t": t, "s": s, "run": corsa, "rank": 1, "k": "manuale",
                    "l": viaggio, "exp": scadenza, "dg": dg, "lv": None,
                },
            )  # fmt: skip
            await conn.execute(
                _CAMBIO,
                {
                    "id": cid, "t": t, "s": s, "p": pid, "o": c.occurrence_id, "st": c.proposed_start,
                    "d": c.duration_s, "v": c.vehicle_id, "pd": c.planned_departure, "pr": c.planned_return,
                    "vis": dati.visit_id, "base": x.corrente.revisione if x.corrente is not None else None,
                    "ind": x.domicilio, **pianificazione.colonne_giri(c),
                },
            )  # fmt: skip
            for a in c.assignments:
                await conn.execute(
                    pianificazione._ASSEGNAZIONE,
                    {"t": t, "c": cid, "o": c.occurrence_id, "slot": a.occurrence_role_slot_id,
                     "op": a.operator_id, "ruolo": a.member_role},
                )  # fmt: skip
            for g, n in scope.items():
                await conn.execute(pianificazione._AMBITO, {"t": t, "s": s, "p": pid, "g": g, "n": n})
            evento = account.evento_audit(
                attore, A_ANTEPRIMA, "consentito", pid, [s], "", oggetto=CH_SLOT, tipo=TIPO
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
        return pid, dg, scadenza

    # -- conferma --------------------------------------------------------------------------------

    async def conferma(
        self,
        sede: sedi.SedeAttiva,
        anteprima: uuid.UUID,
        digest: str,
        chiave: uuid.UUID,
        dati: ManConferma,
        verifica: Verifica,
    ) -> tuple[ManEsito, bool]:
        """Restituisce (esito, replica)."""
        t, s = sede.sessione.tenant_id, sede.site_id
        async with self.base.scrittura(sede.sessione, A_CONFERMA) as conn:
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH_CONFERMA, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_CONFERMA)
            riga = (await conn.execute(_BERSAGLIO, {"t": t, "s": s, "i": anteprima})).one_or_none()
            if riga is None:  # altra sede, altra azienda, altro tipo o inesistente: la stessa risposta
                raise account.NonTrovato(M_ANTEPRIMA, None, {s}, CH_CONFERMA)
        visita, occ = riga
        v = dati.patient_verification
        if v is not None:
            if v.occurrence_id != occ or v.declared_at.tzinfo is None:
                raise conferma.SelezioneNonValida(s, "patient_verification")
            if v.outcome != "accettato":
                raise conferma.VerificaPazienteNegativa(s, "patient_verification")
        if visita is None:
            if dati.reason_code is not None:  # una prima conferma non e una modifica
                raise conferma.SelezioneNonValida(s, "reason_code")
            if v is None:
                raise conferma.VerificaPazienteMancante(s, "patient_verification")
            return await self._conferma_occorrenza(sede, anteprima, digest, chiave, dati, v, verifica)
        if dati.reason_code is None:
            raise MotivoMancante("motivo_mancante", None, {s}, CH_CONFERMA, "reason_code")
        h = _impronta(s, anteprima, digest, dati)

        async def tentativo() -> tuple[ManEsito, bool]:
            try:
                return await self._modifica(sede, anteprima, digest, chiave, dati, h, verifica)
            except account.ErroreAccount:
                raise
            except IntegrityError as exc:
                raise self.servizio._mappa(exc, s) from exc
            except DBAPIError as exc:
                if getattr(exc.orig, "sqlstate", None) == ambito.STALLO:
                    raise
                raise self.servizio._mappa(exc, s) from exc

        async with account.registra_negazioni(self.registro, sede.sessione, A_CONFERMA, TIPO):
            try:
                return await self.base.stime.con_stime(t, s, lambda: ambito.ripeti_su_stallo(tentativo))
            except ambito.ConflittoConcorrente as exc:
                raise conferma.ConflittoConcorrente(
                    "conflitto_concorrente", anteprima, {s}, CH_CONFERMA
                ) from exc

    async def _conferma_occorrenza(
        self,
        sede: sedi.SedeAttiva,
        anteprima: uuid.UUID,
        digest: str,
        chiave: uuid.UUID,
        dati: ManConferma,
        v: ConfVerifica,
        verifica: Verifica,
    ) -> tuple[ManEsito, bool]:
        """La conferma ordinaria (stessi lock, validatore e scritture) piu i controlli della scelta manuale."""
        t, s = sede.sessione.tenant_id, sede.site_id

        async def controllo(
            conn: AsyncConnection, c: CambioProposto, r: Risorse, riv: bool
        ) -> list[ManCambioMezzo]:
            return await self._controlla(conn, t, s, c, r, None, self.orologio(), dati.approvati(), riv)

        esito, replica = await self.servizio.conferma(
            sede,
            anteprima,
            digest,
            chiave,
            conferma.ConfRichiesta(selected_occurrence_ids=[v.occurrence_id], patient_verifications=[v]),
            verifica,
            controllo,
            "|".join(_approvazione(dati)),
        )
        return self._esito(esito), replica

    @staticmethod
    def _esito(e: ConfEsito) -> ManEsito:
        x = e.visits[0]
        return ManEsito(
            preview_id=e.proposal_id,
            visit_id=x.visit_id,
            occurrence_id=x.occurrence_id,
            schedule_revision_id=e.schedule_revision_id,
            revision_no=e.revision_no,
            revalidated=e.revalidated,
        )

    async def _controlla(
        self,
        conn: AsyncConnection,
        t: uuid.UUID,
        s: uuid.UUID,
        c: CambioProposto,
        r: Risorse,
        corrente: rivalutazione.VisitaValutata | None,
        adesso: datetime,
        approvati: Approvati,
        revalidated: bool,
        rimaste: Sequence[Uscita] = (),
    ) -> list[ManCambioMezzo]:
        """Rivalidazione sotto lock: qualunque violazione rifiuta tutto. Restituisce i cambi di mezzo approvati. Gli account restano bloccati (`FOR SHARE`)."""
        await rivalutazione.sospesi_bloccati(conn, t, {o for _, o in c.assegnati})
        codici = violazioni(c, r, adesso, await rivalutazione.motivi_operatore(conn, t, s, c))
        viaggi.esigi_completi()
        if codici:
            raise conferma.PropostaNonValida(
                [Violazione(c.occorrenza.id, k) for k in codici], {s}, revalidated
            )
        uscite = await uscite_del_turno(conn, t, s, c, self._sostituiti(c, corrente)) + list(rimaste)
        cambi = cambi_di_mezzo(c, s, uscite)
        esigi_approvazione(cambi, c, s, approvati, CH_CONFERMA)
        return cambi

    async def _modifica(
        self,
        sede: sedi.SedeAttiva,
        anteprima: uuid.UUID,
        digest: str,
        chiave: uuid.UUID,
        dati: ManConferma,
        h: str,
        verifica: Verifica,
    ) -> tuple[ManEsito, bool]:
        t, s = sede.sessione.tenant_id, sede.site_id
        sessione = sede.sessione
        async with contesto.transazione_async(self.engine, sessione) as conn:
            await conn.execute(text(f"SET LOCAL lock_timeout = '{conferma.LOCK_TIMEOUT}'"))
            adesso = self.orologio()
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH_CONFERMA, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_CONFERMA)
            replica = await self.servizio._replica(conn, attore, s, chiave, h)
            if replica is not None:
                return self._esito(replica), True
            p = (await conn.execute(_ANTEPRIMA, {"t": t, "s": s, "i": anteprima})).one_or_none()
            if p is None:
                raise account.NonTrovato(M_ANTEPRIMA, None, {s}, CH_CONFERMA)
            replica = await self.servizio._replica(conn, attore, s, chiave, h)  # stessa chiave in parallelo
            if replica is not None:
                return self._esito(replica), True
            if p[0] != digest:
                raise account.VersioneDiversa("digest_diverso", anteprima, {s}, CH_CONFERMA)
            if p[1] == "confermata":
                raise conferma.PropostaGiaConfermata("proposta_gia_confermata", anteprima, {s}, CH_CONFERMA)
            if p[1] != "disponibile" or p[2] < adesso:
                raise conferma.PropostaSuperata("proposta_superata", anteprima, {s}, CH_CONFERMA)
            cid, oid, visita, base, nuovo_domicilio = p[3], p[4], p[10], p[11], p[12]
            assegnazioni = [
                PianAssegnazione(occurrence_role_slot_id=r[1], operator_id=r[2], member_role=r[3])
                for r in await conn.execute(conferma._ASSEGNAZIONI, {"t": t, "ids": [cid]})
            ]
            pc = PianCambio(
                occurrence_id=oid,
                proposed_start=p[5],
                proposed_end=p[5] + timedelta(seconds=p[6]),
                duration_s=p[6],
                vehicle_id=p[7],
                planned_departure=p[8],
                planned_return=p[9],
                assignments=assegnazioni,
                joined_block_ids=p[13],
            )
            # stesso ordine della conferma: ambito, risorse, account, fattibilita. I giorni osservati comprendono
            # quelli dell'uscita da sostituire (la base non cambia: si ricontrolla subito dopo il lock)
            osservati = {
                r[0]: int(r[1])
                for r in await conn.execute(conferma._OSSERVATI, {"t": t, "s": s, "p": anteprima})
            }
            giorni = sorted(osservati)
            await ambito.blocca(conn, ambito.chiavi_ambito(t, [(s, g) for g in giorni]))
            ora = {
                r[0]: int(r[1])
                for r in await conn.execute(conferma._CONTATORI, {"t": t, "s": s, "g": giorni})
            }
            revalidated = any(ora.get(g) != n for g, n in osservati.items())
            riga = (
                await conn.execute(text(_VISITA + " FOR NO KEY UPDATE"), {"t": t, "s": s, "i": visita})
            ).one()
            if riga[2] != base:  # qualcun altro ha gia cambiato questa visita
                raise conferma.PropostaSuperata("proposta_superata", visita, {s}, CH_CONFERMA)
            if nuovo_domicilio is not None:
                await conn.execute(_DOMICILIO_CORRENTE, {"t": t, "i": nuovo_domicilio})
            d = (await caricamento.carica_occorrenze(conn, t, s, [oid]))[oid]
            if nuovo_domicilio is not None and d.indirizzo != nuovo_domicilio:
                raise conferma.PropostaSuperata("proposta_superata", visita, {s}, CH_CONFERMA)
            uscita = (await conn.execute(_USCITA_VISITA, {"t": t, "r": base})).one()
            da, a = min(pc.planned_departure, uscita[0]), max(pc.planned_return, uscita[1])
            risorse = await caricamento.carica_risorse(conn, t, s, da, a, blocca=True)
            corrente = (await rivalutazione.valuta_visite(conn, t, s, [visita]))[0][visita]
            prima = corrente.cambio
            if riga[1] != "confermata" or await previsioni.cominciata(conn, t, s, visita, adesso):
                raise VisitaNonModificabile("visita_non_modificabile", visita, {s}, CH_CONFERMA)
            occ = dataclasses.replace(
                prima.occorrenza,
                durata_s=pc.duration_s,
                domicilio=d.occorrenza.domicilio
                if nuovo_domicilio is not None
                else prima.occorrenza.domicilio,
            )
            richiesto = pianificazione.cambio_proposto(dataclasses.replace(d, occorrenza=occ), pc)
            propria = self._propria(corrente)
            try:
                partenza, rientro = validatore.blocco(occ, pc.proposed_start, risorse.sede)
                scelta = collocazione.ricostruisci(
                    dataclasses.replace(richiesto, partenza=partenza, rientro=rientro, vicine=(), blocchi=()),
                    risorse,
                    adesso,
                    pc.joined_block_ids,
                    propria,
                )
            except viaggi.DatiNonDisponibili as exc:
                raise conferma.PropostaNonValida(
                    [Violazione(oid, "dati_non_disponibili")], {s}, revalidated
                ) from exc
            if scelta is None:  # un giro unito e cambiato dopo l'anteprima
                raise conferma.PropostaSuperata("proposta_superata", visita, {s}, CH_CONFERMA)
            if (
                scelta.cambio.in_corsa
                and (scelta.cambio.partenza, scelta.cambio.rientro)
                != (
                    pc.planned_departure,
                    pc.planned_return,
                )
            ):  # il giro in corso e cambiato: qui il validatore ammette un giro piu largo, quindi si confronta prima
                raise conferma.PropostaSuperata("proposta_superata", visita, {s}, CH_CONFERMA)
            # partenza e rientro restano quelli dell'anteprima: se il ricalcolo e diverso lo rifiuta il validatore
            dopo = dataclasses.replace(
                scelta.cambio, partenza=pc.planned_departure, rientro=pc.planned_return
            )
            campi = campi_cambiati(prima, dopo, nuovo_domicilio is not None)
            accordo_nuovo = bool(DELL_ACCORDO & set(campi))
            v = dati.patient_verification
            if accordo_nuovo and v is None:
                raise conferma.VerificaPazienteMancante(s, "patient_verification")
            if not accordo_nuovo and v is not None:  # l'accordo non cambia: niente verifica da registrare
                raise conferma.SelezioneNonValida(s, "patient_verification")
            if v is not None:
                ora_db = (await conn.execute(conferma._ORA_DB)).scalar_one()
                if not ora_db - timedelta(hours=72) <= v.declared_at <= ora_db + timedelta(minutes=5):
                    raise conferma.VerificaPazienteFuoriFinestra(s, "patient_verification")
                precedente = (
                    await conn.execute(conferma._ULTIME_VERIFICHE, {"t": t, "ids": [visita]})
                ).one()[1]
                if (
                    v.declared_at <= precedente
                ):  # e la telefonata dell'accordo o del ritardo di prima, non di questa modifica
                    raise conferma.VerificaPazienteFuoriFinestra(s, "patient_verification")
            cambi_mezzo = await self._controlla(
                conn,
                t,
                s,
                dopo,
                scelta.risorse,
                corrente,
                adesso,
                dati.approvati(),
                revalidated,
                _uscite_rimaste(scelta, corrente),
            )
            # --- scritture ---------------------------------------------------------------------------
            by = attore.account_id
            rev, numero = (
                await conn.execute(
                    _REVISIONE, {"t": t, "s": s, "m": dati.reason_code, "p": anteprima, "by": by}
                )
            ).one()
            altre = coinvolte(scelta, prima)
            await percorso.blocca_visite(conn, t, altre)
            vecchie = await percorso.occupazioni_dei_blocchi(conn, t, self._sostituiti(dopo, corrente))
            contesto_giro = percorso.Contesto(t, s, by, rev, int(numero))
            nuova = await rivedi_visita(conn, contesto_giro, pc, visita, base, riga[3], v, nuovo_domicilio)
            nuove = await percorso.scrivi_giro(
                conn,
                contesto_giro,
                validatore.percorso(dopo, risorse.sede),
                dopo.veicolo,
                [o for _, o in dopo.assegnati],
                dopo.conducente,
                [nuova],
            )
            lasciato = [(g, scelta.resto) for g in risorse.giri if g.id == corrente.blocco]
            nuove += await percorso.scrivi_resto(conn, t, s, by, lasciato)
            try:
                await occupazioni.conferma(conn, t, by, nuove, vecchie)
            except occupazioni.OccupazioneNonAttiva as exc:
                raise conferma.PropostaSuperata("proposta_superata", anteprima, {s}, CH_CONFERMA) from exc
            except occupazioni.NonConfermabile as exc:
                raise conferma.PropostaNonValida([Violazione(oid, exc.codice)], {s}, revalidated) from exc
            except occupazioni.RisorsaNonValida as exc:
                raise conferma.PropostaNonValida([Violazione(oid, "fuori_turno")], {s}, revalidated) from exc
            await conn.execute(conferma._INCREMENTA, {"t": t, "s": s, "g": giorni})
            await conn.execute(conferma._PROPOSTA_CONFERMATA, {"t": t, "s": s, "i": anteprima})
            await conn.execute(
                conferma._RICEVUTA_SCRIVI,
                {
                    "t": t,
                    "s": s,
                    "p": anteprima,
                    "by": by,
                    "k": chiave,
                    "h": h,
                    "rev": rev,
                    "rv": revalidated,
                },
            )
            squadra = ({o for _, o in prima.assegnati}, {o for _, o in dopo.assegnati})
            await storico.registra(
                conn,
                tenant_id=t,
                site_id=s,
                aggregate_type="visita",
                aggregate_id=visita,
                event_type=EVENTO_STORICO,
                actor_account_id=by,
                before=_per_storico(prima, campi),
                after={**_per_storico(dopo, campi), "revisione": str(numero)},
                reason_code=dati.reason_code,
            )
            if "operators" in campi:
                await storico.registra(
                    conn,
                    tenant_id=t,
                    site_id=s,
                    aggregate_type="visita",
                    aggregate_id=visita,
                    event_type=EVENTO_OPERATORI,
                    actor_account_id=by,
                    before=_squadra(prima.conducente, squadra[0] - squadra[1]),
                    after=_squadra(dopo.conducente, squadra[1] - squadra[0]),
                    reason_code=dati.reason_code,
                )
            await conferma.registra_cambi_mezzo(conn, t, s, visita, dopo.veicolo, cambi_mezzo, by)
            # fattibilita della nuova revisione e chiusura dei conflitti che la modifica ha risolto
            await rivalutazione.applica(conn, t, s, sorted({visita, *altre}, key=str), "conferma", rev, by)
            await passaggi.squadra_cambiata(conn, t, s, {visita: base}, adesso, by)
            if any(g.partenza <= adesso for g, _ in lasciato):
                await previsioni.aggiorna_e_accoda(conn, t, s, [visita, *altre], adesso, by)
            evento = account.evento_audit(
                attore, A_CONFERMA, "consentito", anteprima, [s], "", oggetto=CH_CONFERMA, tipo=TIPO
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            await conn.execute(
                _OUTBOX,
                {
                    "t": t,
                    "agg": visita,
                    "payload": json.dumps({"versione": int(numero)}),
                    "ambito": f"site:{s}",
                },
            )
            esito = ManEsito(
                preview_id=anteprima,
                visit_id=visita,
                occurrence_id=oid,
                schedule_revision_id=rev,
                revision_no=int(numero),
                revalidated=revalidated,
            )
        return esito, False


def _squadra(conducente: uuid.UUID, altri: Collection[uuid.UUID]) -> dict[str, str]:
    """Conducente e operatori usciti (prima) o entrati (dopo): al piu tre, il resto e nelle assegnazioni."""
    scelti = sorted(altri, key=str)[:3]
    return {
        "conducente": str(conducente),
        **{f"operatore_{i}": str(o) for i, o in enumerate(scelti, start=1)},
    }


def _per_storico(c: CambioProposto, campi: Sequence[Campo]) -> dict[str, str]:
    """Prima o dopo, solo i campi cambiati, come codici (il dettaglio completo e nelle revisioni).
    Gli operatori hanno un evento loro: insieme agli altri campi supererebbero i 512 byte del registro."""
    esito: dict[str, str] = {}
    if "start" in campi:
        esito["inizio"] = c.inizio.astimezone(UTC).strftime("%Y-%m-%dt%H:%Mz")
    if "duration" in campi:
        esito["durata_s"] = str(c.occorrenza.durata_s)
    if "vehicle" in campi:
        esito["veicolo"] = str(c.veicolo)
    if "address" in campi:
        esito["domicilio"] = "aggiornato"
    if "travel" in campi:
        esito["partenza"] = c.partenza.astimezone(UTC).strftime("%Y-%m-%dt%H:%Mz")
        esito["rientro"] = c.rientro.astimezone(UTC).strftime("%Y-%m-%dt%H:%Mz")
    return esito
