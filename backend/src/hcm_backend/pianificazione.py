"""Ricerca di slot, proposte e loro lettura (W-HUB-006, W-HUB-027, W-LIF-002; REQ-HUB-006; PER-023; HCM-08 API-011;
DEC-94, DEC-98; DoR M06 §7.4).

Rotte `S` (`/tenants/{t}/sites/{s}/planning/...`): guardia di sede (ambito 404 uniforme, Operatore 403 PRIMA di
leggere), PER-023 sulla sede (deny compreso) per OGNI rotta, `verifica_in` nella propria transazione.

`POST slot-searches` e SINCRONA e in tre tempi (DoR §7.4): lettura BREVE in REPEATABLE READ (occorrenze, risorse,
contatori di ambito); calcolo con `motore.py` FUORI dalla transazione (nessun lock tenuto durante il calcolo); scrittura
BREVE di `optimization_run`, `planning_proposal` e figli. La ricerca NON cambia lo stato di nessuna occorrenza
(DEC-98 p.6) e non scrive occupazioni: la proposta e solo una proiezione. Le proposte sono IMMUTABILI: il `digest`
(SHA-256 del contenuto, dell'identificativo e dei contatori osservati) e l'ETag e l'`If-Match` della conferma.

Esposizione: il costo (`metric_l`) serve solo all'ordinamento e non esce mai dall'API. Lo stato `superata` e
DERIVATO in lettura (scadenza dopo 15 minuti, o un'occorrenza della proposta non piu da pianificare): la conferma
non riscrive le altre proposte (evita attese incrociate fra conferme diverse).

Le «altre date» (fino a 7 giorni prima o dopo) sono un'informazione della sola risposta del POST: non sono persistite ne
confermabili in questa ondata (la conferma accetta solo orari dentro la finestra dell'occorrenza).

`POST urgent-searches` (W-URG-001; DEC-129…131; DoR M07 §7) e la stessa ricerca in tre tempi per UNA occorrenza di una
richiesta urgente: tre proposte per volta, prima quelle sul territorio e poi quelle dalla sede, ciascuna con le visite che
ritarda (`urgent_impact`). `levels` dice come e finito ogni livello: sta nella sola risposta del POST.

Dati personali: del paziente solo l'identificativo e le coordinate del domicilio corrente (lette dal database,
mai restituite). Storico, audit, errori e proposte contengono soli codici e UUID.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL con frammenti costanti)
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import math
import time
import uuid
from collections.abc import AsyncIterator, Awaitable, Callable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from types import MappingProxyType
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import (
    account,
    ambito,
    audit,
    caricamento,
    contesto,
    giri,
    identita,
    motore,
    permessi,
    ritardi,
    rivalutazione,
    sedi,
    slot,
    stime,
    urgenze,
    viaggi,
)
from hcm_backend.realtime import Sessione
from hcm_backend.validatore import CambioProposto

# Rilettura di ambito e contesto nella transazione del servizio, fornita dal gestore della rotta (TOCTOU).
Verifica = Callable[[AsyncConnection], Awaitable[identita.Attore]]

CH_SLOT = "operativo.slot.consultare"  # PER-023 (D `A*`, A `S`, O `-`)
A_RICERCA = "pianificazione.ricerca_slot"
A_RICERCA_LEGGI = "pianificazione.ricerca_leggi"
A_PROPOSTE = "pianificazione.proposte_elenco"
A_PROPOSTA = "pianificazione.proposta_dettaglio"
A_RIPROVA = "pianificazione.riprova"
TIPO = "planning_proposal"
M_OCCORRENZA = "occorrenza_non_disponibile"
M_RICERCA = "ricerca_non_disponibile"
M_PROPOSTA = "proposta_non_disponibile"
M_NON_PIANIFICABILE = "occorrenza_non_pianificabile"
M_RICHIESTA = "richiesta_non_disponibile"
VALIDITA = timedelta(minutes=15)  # PROVVISORIO (DEC-98 p.10)
LIMITE_PAGINA = 100
LIMITE_SERIE = 400
VISIBILI_URGENTI = 3  # UI-REQ-06: al piu tre scenari insieme, gli altri con il cursore
# `non_pianificabile` resta pendente: la ricerca e la conferma la accettano (DEC-102 p.3)
PENDENTI = ("da_pianificare", "non_pianificabile")
RICHIESTA_APERTA = ("da_pianificare", "parzialmente_pianificata")

_IDS = ARRAY(PGUUID(as_uuid=True))
Classe = motore.ClasseEsito
StatoProposta = Literal["disponibile", "confermata", "superata"]
Tipo = Literal["slot", "serie", "urgente"]


class OccorrenzaNonPianificabile(account.ErroreAccount):
    status = 409
    voce = ("occorrenza_non_pianificabile", "L'occorrenza non e da pianificare")


class RichiestaNonUrgente(account.ErroreAccount):
    status = 409
    voce = ("richiesta_non_urgente", "La ricerca urgente vale solo per una richiesta urgente")


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------


class RicercaSlotIn(BaseModel):
    """Corpo di `POST slot-searches`: UNA occorrenza (slot) oppure UNA richiesta (serie). La sede e quella del
    percorso (nessun `site_id`)."""

    model_config = ConfigDict(extra="forbid")

    occurrence_id: uuid.UUID | None = None
    request_id: uuid.UUID | None = None
    include_alternative_dates: bool = False

    @model_validator(mode="after")
    def _uno_solo(self) -> RicercaSlotIn:
        if (self.occurrence_id is None) == (self.request_id is None):
            raise ValueError("occorrenza o richiesta, una sola")
        return self


class RicercaUrgenteIn(BaseModel):
    """Corpo di `POST urgent-searches`: UNA occorrenza di una richiesta urgente."""

    model_config = ConfigDict(extra="forbid")

    occurrence_id: uuid.UUID
    include_alternative_dates: bool = False


class PianAssegnazione(BaseModel):
    occurrence_role_slot_id: uuid.UUID
    operator_id: uuid.UUID
    member_role: Literal["conducente", "passeggero"]


class PianTappa(BaseModel):
    """Una visita gia confermata dello stesso giro: orario e persone restano quelli."""

    visit_id: uuid.UUID
    start: datetime
    end: datetime


class PianCambio(BaseModel):
    """`planned_departure` e `planned_return` sono dell'intero giro. `joined_block_ids`: i giri confermati che il giro
    proposto sostituisce; `other_stops`: le loro visite, in ordine di orario. `same_route_occurrence_ids`: le altre
    occorrenze della STESSA proposta servite nello stesso giro (tutto vuoto = un'uscita sua)."""

    occurrence_id: uuid.UUID
    proposed_start: datetime
    proposed_end: datetime
    duration_s: int
    vehicle_id: uuid.UUID
    planned_departure: datetime
    planned_return: datetime
    assignments: list[PianAssegnazione]
    joined_block_ids: list[uuid.UUID] = Field(default_factory=list, max_length=2)
    other_stops: list[PianTappa] = Field(default_factory=list)
    same_route_occurrence_ids: list[uuid.UUID] = Field(default_factory=list)


class PianImpatto(BaseModel):
    """Una visita gia confermata che la proposta urgente fa cominciare piu tardi. L'orario concordato non cambia.
    `previous_start`: l'orario previsto finora; `delay_minutes`: il ritardo totale rispetto al concordato, che si confronta
    con `max_delay_minutes`."""

    visit_id: uuid.UUID
    agreed_start: datetime
    previous_start: datetime
    expected_start: datetime
    delay_minutes: int
    max_delay_minutes: int


class PianLivello(BaseModel):
    """Come e finito un livello della ricerca urgente (HCM-06 MAT-018). `complete` falso: il tempo e finito prima di guardare
    tutti gli orari. La `riorganizzazione` (liberare un giro ordinario) si prova solo se gli altri due non trovano niente:
    altrimenti `non_disponibile`."""

    level: Literal["territorio", "sede", "riorganizzazione"]
    outcome: Literal["trovati", "esaurito", "parziale", "dati_mancanti", "non_disponibile"]
    complete: bool
    codes: dict[str, int]


class PianProposta(BaseModel):
    """Proposta: nessun costo, nessuna metrica. `digest` = ETag e `If-Match` della conferma. `search_level`,
    `urgent_impacts` e `route_in_progress` (adesso il giro e gia partito) solo per una proposta urgente."""

    id: uuid.UUID
    run_id: uuid.UUID
    rank: int
    kind: Tipo
    state: StatoProposta
    feasibility_result: Literal["fattibile"]
    expires_at: datetime
    digest: str
    changes: list[PianCambio]
    search_level: slot.Livello | None = None
    urgent_impacts: list[PianImpatto] = Field(default_factory=list)
    route_in_progress: bool = False


class PianPropostaRiga(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    rank: int
    kind: Tipo
    state: StatoProposta
    expires_at: datetime
    digest: str
    occurrence_ids: list[uuid.UUID]


class PianRiesame(BaseModel):
    """Riesame richiesto: `new` falso se nella finestra corrente ne esiste gia uno con la stessa disponibilita."""

    job_id: uuid.UUID
    new: bool
    state: Literal["in_coda", "in_esecuzione", "completato", "fallito", "scartato"]


class PianElencoProposte(BaseModel):
    items: list[PianPropostaRiga]
    next_cursor: uuid.UUID | None
    as_of: datetime


class PianDataAlternativa(BaseModel):
    service_date: date
    first_start: datetime
    slots_count: int


class PianScoperta(BaseModel):
    occurrence_id: uuid.UUID
    result_class: Classe
    codes: dict[str, int]


class PianRicerca(BaseModel):
    id: uuid.UUID
    kind: Tipo
    request_id: uuid.UUID
    result_class: Classe
    diagnostic_codes: list[str]
    reference_at: datetime
    proposals: list[PianProposta]
    next_cursor: int | None
    alternative_dates: list[PianDataAlternativa]
    uncovered: list[PianScoperta]
    levels: list[PianLivello] = Field(default_factory=list)
    reorganization_search_id: uuid.UUID | None = None  # gli scenari che fanno posto all'urgenza


# --- Funzioni pure di costruzione -------------------------------------------------------------------------------


def giorni_blocco(partenza: datetime, rientro: datetime, fuso: str) -> list[date]:
    return ambito.giorni_toccati(partenza, rientro, fuso)


def digest_proposta(
    pid: uuid.UUID,
    kind: str,
    cambi: Sequence[PianCambio],
    scope: dict[date, int],
    impatti: Sequence[PianImpatto] = (),
) -> str:
    """SHA-256 canonico del contenuto: identificativo, tipo, cambi, assegnazioni, visite ritardate e contatori osservati."""
    corpo = {
        "id": str(pid),
        "kind": kind,
        "changes": [
            {
                "o": str(c.occurrence_id),
                "s": c.proposed_start.isoformat(),
                "d": c.duration_s,
                "v": str(c.vehicle_id),
                "p": c.planned_departure.isoformat(),
                "r": c.planned_return.isoformat(),
                "a": sorted(
                    (str(a.occurrence_role_slot_id), str(a.operator_id), a.member_role) for a in c.assignments
                ),
                # solo per un inserimento in un giro: l'impronta di un'uscita sua non cambia
                **({"g": [str(b) for b in c.joined_block_ids]} if c.joined_block_ids else {}),
                **(
                    {"c": sorted(map(str, c.same_route_occurrence_ids))}
                    if c.same_route_occurrence_ids
                    else {}
                ),
            }
            for c in sorted(cambi, key=lambda c: str(c.occurrence_id))
        ],
        "scope": sorted((g.isoformat(), n) for g, n in scope.items()),
        **(
            {
                "i": sorted(
                    (str(x.visit_id), x.agreed_start.isoformat(), x.expected_start.isoformat())
                    for x in impatti
                )
            }
            if impatti
            else {}
        ),
    }
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def tappe(vicine: Sequence[giri.Fermata]) -> list[PianTappa]:
    """Le visite vicine con l'orario CONCORDATO, che nessuna proposta cambia."""
    return [
        PianTappa(visit_id=f.visita, start=f.concordato, end=f.prevista(f.concordato).fine)
        for f in vicine
        if f.visita is not None
    ]


def impatto(
    visita: uuid.UUID, concordato: datetime, prima: datetime, previsto: datetime, soglia_s: int
) -> PianImpatto:
    return PianImpatto(
        visit_id=visita,
        agreed_start=concordato,
        previous_start=prima,
        expected_start=previsto,
        delay_minutes=math.ceil((previsto - concordato).total_seconds() / 60),
        max_delay_minutes=soglia_s // 60,
    )


def impatti_di(s: slot.Slot, sede: slot.SedeDati) -> list[PianImpatto]:
    return [
        impatto(x.visita, x.concordato, x.prima, x.previsto, sede.ritardo_massimo_min * 60) for x in s.impatti
    ]


def cambio_da_slot(dati: caricamento.DatiOccorrenza, s: slot.Slot) -> PianCambio:
    return PianCambio(
        occurrence_id=s.occorrenza,
        proposed_start=s.inizio,
        proposed_end=s.fine,
        duration_s=dati.occorrenza.durata_s,
        vehicle_id=s.veicolo,
        planned_departure=s.partenza,
        planned_return=s.rientro,
        assignments=[
            PianAssegnazione(
                occurrence_role_slot_id=dati.posti_id[p],
                operator_id=o,
                member_role="conducente" if o == s.conducente else "passeggero",
            )
            for p, o in s.assegnati
        ],
        joined_block_ids=list(s.blocchi),
        other_stops=tappe(s.vicine),
        same_route_occurrence_ids=[f.occorrenza for f in s.compagne],
    )


def cambio_da_proposto(dati: caricamento.DatiOccorrenza, c: CambioProposto) -> PianCambio:
    """L'inverso di `cambio_proposto`: un cambio verificato (un rimedio) nella forma del contratto."""
    return PianCambio(
        occurrence_id=c.occorrenza.id,
        proposed_start=c.inizio,
        proposed_end=c.inizio + timedelta(seconds=c.occorrenza.durata_s),
        duration_s=c.occorrenza.durata_s,
        vehicle_id=c.veicolo,
        planned_departure=c.partenza,
        planned_return=c.rientro,
        assignments=[
            PianAssegnazione(
                occurrence_role_slot_id=dati.posti_id[p],
                operator_id=o,
                member_role="conducente" if o == c.conducente else "passeggero",
            )
            for p, o in c.assegnati
        ],
        joined_block_ids=list(c.blocchi),
        other_stops=tappe(c.vicine),
    )


def cambio_proposto(
    dati: caricamento.DatiOccorrenza,
    c: PianCambio,
    attivi: Sequence[giri.GiroAttivo] = (),
    compagne: Sequence[giri.Fermata] = (),
    previsti: Mapping[uuid.UUID, datetime] = MappingProxyType({}),
) -> CambioProposto:
    """La proposta riletta dal database come input del validatore (che NON si fida dei dati del generatore). Le visite
    vicine si rileggono dai giri `attivi` ADESSO: un giro che non c'e piu lascia il cambio incoerente. `previsti`: gli
    orari nuovi delle visite che la proposta urgente ritarda."""
    per_slot = {v: k for k, v in dati.posti_id.items()}
    conducente = next(a.operator_id for a in c.assignments if a.member_role == "conducente")
    return CambioProposto(
        occorrenza=dati.occorrenza,
        inizio=c.proposed_start,
        veicolo=c.vehicle_id,
        assegnati=tuple((per_slot[a.occurrence_role_slot_id], a.operator_id) for a in c.assignments),
        conducente=conducente,
        partenza=c.planned_departure,
        rientro=c.planned_return,
        vicine=ritardi.con_previsti(
            (f for g in attivi if g.id in c.joined_block_ids for f in g.fermate), previsti
        ),
        blocchi=tuple(c.joined_block_ids),
        compagne=tuple(compagne),
    )


def giro_partito(c: PianCambio, adesso: datetime) -> bool:
    """La proposta entra in un giro confermato che a quest'ora e gia partito."""
    return bool(c.joined_block_ids) and c.planned_departure <= adesso


def stesso_giro(cambi: Sequence[PianCambio]) -> list[PianCambio]:
    """I cambi di UNA proposta con `same_route_occurrence_ids` riempito. Il database non ha una colonna per dirlo: due
    visite sono nello stesso giro se hanno lo stesso mezzo, la stessa partenza e lo stesso rientro, perche un mezzo non
    puo fare due uscite insieme."""
    gruppi: dict[tuple[uuid.UUID, datetime, datetime], list[PianCambio]] = {}
    for c in cambi:
        gruppi.setdefault((c.vehicle_id, c.planned_departure, c.planned_return), []).append(c)
    return [
        c.model_copy(
            update={
                "same_route_occurrence_ids": [
                    x.occurrence_id
                    for x in sorted(
                        gruppi[c.vehicle_id, c.planned_departure, c.planned_return],
                        key=lambda x: (x.proposed_start, x.occurrence_id),
                    )
                    if x.occurrence_id != c.occurrence_id
                ]
            }
        )
        for c in cambi
    ]


def cambi_scelti(
    occ: Mapping[uuid.UUID, caricamento.DatiOccorrenza],
    cambi: Sequence[PianCambio],
    risorse: slot.Risorse,
    previsti: Mapping[uuid.UUID, datetime] = MappingProxyType({}),
) -> list[CambioProposto]:
    """I cambi SCELTI di una proposta come input del validatore. Se di un giro si confermano solo alcune visite, il giro
    si ricalcola con quelle: parte piu tardi o rientra prima, o si divide in due uscite se conviene passare dalla sede.
    Persone, mezzo e orari delle visite scelte restano quelli della proposta."""
    scelti = {c.occurrence_id: c for c in cambi}

    def fermata(c: PianCambio) -> giri.Fermata:
        o = occ[c.occurrence_id].occorrenza
        return giri.Fermata(o.id, c.proposed_start, o.durata_s, o.domicilio)

    esito: list[CambioProposto] = []
    for c in cambi:
        restano = [scelti[i] for i in c.same_route_occurrence_ids if i in scelti]
        x = cambio_proposto(occ[c.occurrence_id], c, risorse.giri, [fermata(k) for k in restano], previsti)
        if len(restano) < len(c.same_route_occurrence_ids):
            x = _giro_ridotto(x, risorse.sede)
        esito.append(x)
    return esito


def _giro_ridotto(x: CambioProposto, sede: slot.SedeDati) -> CambioProposto:
    """Il giro senza le visite non scelte. Se senza di loro un giro confermato andrebbe diviso
    (vuoto lungo, MAT-013) la conferma si rifiuta: serve una ricerca nuova."""
    try:
        gruppi = giri.scomponi([x.fermata, *x.vicine, *x.compagne], sede)
        if len(gruppi) > 1 and x.vicine:
            return dataclasses.replace(x, giro_da_rifare=True)
        mio = next(g for g in gruppi if x.fermata in g)
        p = giri.calcola(mio, sede)
    except viaggi.DatiNonDisponibili:
        return x  # il validatore ricalcola le stesse tratte e lo dice
    return dataclasses.replace(
        x, partenza=p.partenza, rientro=p.rientro, compagne=tuple(f for f in x.compagne if f in mio)
    )


def posti_assegnati(c: PianCambio) -> tuple[tuple[uuid.UUID, uuid.UUID], ...]:
    return tuple((a.occurrence_role_slot_id, a.operator_id) for a in c.assignments)


def colonne_giri(c: PianCambio) -> dict[str, uuid.UUID | None]:
    """Le due colonne di `proposal_change` per i giri uniti."""
    primo, secondo = [*c.joined_block_ids, None, None][:2]
    return {"g1": primo, "g2": secondo}


_RUN = text(
    "INSERT INTO optimization_run (id, tenant_id, site_id, request_id, run_kind, reference_at, input_digest, "
    "algorithm_version, result_class, diagnostic_codes, started_at, finished_at, created_by, source_job_id) "
    "VALUES (:id, :t, :s, :r, :k, :ref, :dg, :alg, :cls, :cod, :i, :f, :by, :job)"
)
_SCOPE_RIGA = text(
    "INSERT INTO planning_scope_revision (tenant_id, site_id, service_date) VALUES (:t, :s, :g) "
    "ON CONFLICT (tenant_id, site_id, service_date) DO NOTHING"
)
_PROPOSTA = text(
    "INSERT INTO planning_proposal (id, tenant_id, site_id, run_id, rank, kind, feasibility_result, metric_l, "
    "expires_at, digest, search_level) VALUES (:id, :t, :s, :run, :rank, :k, 'fattibile', :l, :exp, :dg, :lv)"
)
_IMPATTO = text(
    "INSERT INTO urgent_impact (tenant_id, site_id, proposal_id, affected_visit_id, agreed_start, previous_start, "
    "predicted_start, predicted_delay_s, threshold_s) VALUES (:t, :s, :p, :v, :ag, :pr, :st, :rit, :soglia)"
)
_IMPATTI = text(
    "SELECT proposal_id, affected_visit_id, agreed_start, previous_start, predicted_start, threshold_s, id "
    "FROM urgent_impact WHERE tenant_id = :t AND site_id = :s AND proposal_id = ANY(:ids) "
    "ORDER BY predicted_start, affected_visit_id"
).bindparams(bindparam("ids", type_=_IDS))
_CAMBIO = text(
    "INSERT INTO proposal_change (id, tenant_id, site_id, proposal_id, occurrence_id, proposed_start, duration_s, "
    "vehicle_id, planned_departure, planned_return, joined_block_id, second_joined_block_id) "
    "VALUES (:id, :t, :s, :p, :o, :st, :d, :v, :pd, :pr, :g1, :g2)"
)
_ASSEGNAZIONE = text(
    "INSERT INTO proposal_change_assignment (tenant_id, change_id, occurrence_id, occurrence_role_slot_id, "
    "operator_id, member_role) VALUES (:t, :c, :o, :slot, :op, :ruolo)"
)
_AMBITO = text(
    "INSERT INTO proposal_scope (tenant_id, site_id, proposal_id, service_date, observed_change_counter) "
    "VALUES (:t, :s, :p, :g, :n)"
)
_CONTATORI = text(
    "SELECT service_date, change_counter FROM planning_scope_revision WHERE tenant_id = :t AND site_id = :s "
    "AND service_date BETWEEN :da AND :a"
)
_CORSA = text(
    "SELECT id, request_id, run_kind, reference_at, result_class, diagnostic_codes FROM optimization_run "
    "WHERE tenant_id = :t AND site_id = :s AND id = :i AND run_kind NOT IN ('manuale', 'scenario')"
)
_STATO = (
    "CASE WHEN p.state <> 'disponibile' THEN p.state WHEN p.expires_at < :now OR EXISTS ("
    "SELECT 1 FROM proposal_change c JOIN occurrence o ON o.tenant_id = c.tenant_id AND o.id = c.occurrence_id "
    "WHERE c.tenant_id = p.tenant_id AND c.proposal_id = p.id "
    "AND (o.planning_state IN ('confermata', 'annullata') OR o.site_id <> p.site_id)) "
    "THEN 'superata' ELSE 'disponibile' END"
)
_PROPOSTE_DI_CORSA = text(
    f"SELECT p.id, p.run_id, p.rank, p.kind, {_STATO}, p.expires_at, p.digest, p.search_level "
    "FROM planning_proposal p WHERE p.tenant_id = :t AND p.site_id = :s AND p.run_id = :run AND p.rank > :dopo ORDER BY p.rank LIMIT :lim"
)
_PROPOSTA_PER_ID = text(
    f"SELECT p.id, p.run_id, p.rank, p.kind, {_STATO}, p.expires_at, p.digest, p.search_level "
    "FROM planning_proposal p WHERE p.tenant_id = :t AND p.site_id = :s AND p.id = :i "
    "AND p.kind NOT IN ('manuale', 'scenario')"  # anteprime manuali e scenari hanno rotte proprie
)
_CAMBI = text(
    "SELECT c.proposal_id, c.id, c.occurrence_id, c.proposed_start, c.duration_s, c.vehicle_id, c.planned_departure, "
    "c.planned_return, array_remove(ARRAY[c.joined_block_id, c.second_joined_block_id], NULL) FROM proposal_change c "
    "WHERE c.tenant_id = :t AND c.site_id = :s AND c.proposal_id = ANY(:ids) "
    "ORDER BY c.proposal_id, c.proposed_start, c.occurrence_id"
).bindparams(bindparam("ids", type_=_IDS))
_ASSEGNAZIONI = text(
    "SELECT a.change_id, a.occurrence_role_slot_id, a.operator_id, a.member_role FROM proposal_change_assignment a "
    "JOIN proposal_change c ON c.tenant_id = a.tenant_id AND c.id = a.change_id "
    "WHERE a.tenant_id = :t AND c.site_id = :s AND c.proposal_id = ANY(:ids) ORDER BY a.change_id, a.occurrence_role_slot_id"
).bindparams(bindparam("ids", type_=_IDS))
# le visite di un giro come erano nella proposta: le fermate di un blocco non cambiano mai
_TAPPE = text(
    "SELECT f.route_block_id, r.visit_id, g.agreed_start, g.duration_s FROM route_stop f "
    "JOIN visit_schedule_revision r ON r.tenant_id = f.tenant_id AND r.id = f.visit_schedule_revision_id "
    "JOIN visit_agreement_revision g ON g.tenant_id = r.tenant_id AND g.id = r.agreement_revision_id "
    "WHERE f.tenant_id = :t AND f.site_id = :s AND f.route_block_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_ELENCO = (
    f"SELECT p.id, p.run_id, p.rank, p.kind, {_STATO}, p.expires_at, p.digest, p.created_at FROM planning_proposal p "
    "JOIN optimization_run r ON r.tenant_id = p.tenant_id AND r.id = p.run_id "
    "WHERE p.tenant_id = :t AND p.site_id = :s AND p.kind NOT IN ('manuale', 'scenario') "
    "AND (CAST(:richiesta AS uuid) IS NULL OR r.request_id = CAST(:richiesta AS uuid)) "
    "AND (CAST(:occ AS uuid) IS NULL OR EXISTS (SELECT 1 FROM proposal_change c WHERE c.tenant_id = p.tenant_id "
    "AND c.proposal_id = p.id AND c.occurrence_id = CAST(:occ AS uuid))) "
    "AND (CAST(:cursore AS uuid) IS NULL OR (p.created_at, p.id) < (SELECT q.created_at, q.id FROM planning_proposal q "
    "WHERE q.tenant_id = p.tenant_id AND q.site_id = p.site_id AND q.id = CAST(:cursore AS uuid))) "
    "ORDER BY p.created_at DESC, p.id DESC LIMIT :lim"
)
_OCC_DI_PROPOSTE = text(
    "SELECT proposal_id, occurrence_id FROM proposal_change WHERE tenant_id = :t AND site_id = :s "
    "AND proposal_id = ANY(:ids) ORDER BY proposal_id, occurrence_id"
).bindparams(bindparam("ids", type_=_IDS))
_STATO_RICHIESTA = text(
    "SELECT CASE WHEN EXISTS (SELECT 1 FROM request_transfer x WHERE x.tenant_id = r.tenant_id AND x.request_id = r.id "
    "AND x.state = 'in_attesa') THEN 'da_prendere_in_carico' ELSE r.state END "
    "FROM service_request r WHERE r.tenant_id = :t AND r.site_id = :s AND r.id = :r"
)
_PENDENTI = text(
    "SELECT o.id FROM occurrence o WHERE o.tenant_id = :t AND o.site_id = :s AND o.request_id = :r "
    "AND o.planning_state IN ('da_pianificare', 'non_pianificabile') ORDER BY o.intended_date, o.id LIMIT :lim"
)


def _stato_proposta(valore: str) -> StatoProposta:
    return valore if valore in ("disponibile", "confermata", "superata") else "superata"  # type: ignore[return-value]


@dataclass
class Risultato:
    classe: Classe
    piani: list[list[tuple[caricamento.DatiOccorrenza, slot.Slot]]]  # una proposta per piano, in ordine
    metriche: list[int]
    codici: dict[str, int]
    scoperte: list[PianScoperta]
    alternative: list[PianDataAlternativa]
    kind: Tipo
    algoritmo: str
    livelli: tuple[urgenze.LivelloCercato, ...] = ()


def _calcola(
    dati: list[caricamento.DatiOccorrenza],
    risorse: slot.Risorse,
    altre_date: dict[uuid.UUID, frozenset[date]],
    adesso: datetime,
    alternative: bool,
    serie: bool = False,
    urgenza: bool = False,
) -> Risultato:
    """Calcolo PURO (nessun database): una occorrenza con le sue alternative, un'urgenza oppure la serie tutta insieme."""
    per_id = {d.occorrenza.id: d for d in dati}
    x = motore.risolvi(
        motore.Problema(tuple(d.occorrenza for d in dati), risorse, adesso, insieme=serie, urgenza=urgenza),
        time.monotonic,
    )
    alt: list[PianDataAlternativa] = []
    if not serie and (alternative or not x.piani):
        d = dati[0]
        for da in slot.date_alternative(
            d.occorrenza,
            d.finestra_locale,
            risorse.sede.fuso,
            altre_date.get(d.occorrenza.id, frozenset()),
            lambda g: risorse,
            adesso,
            time.monotonic,
        ):
            alt.append(
                PianDataAlternativa(
                    service_date=da.giorno,
                    first_start=da.esito.slot[0].inizio,
                    slots_count=len(da.esito.slot),
                )
            )
    return Risultato(
        x.classe,
        [[(per_id[s.occorrenza], s) for s in p.cambi] for p in x.piani],
        [p.metriche.costo for p in x.piani],
        dict(x.codici),
        [
            PianScoperta(occurrence_id=u.occorrenza, result_class=u.classe, codes=dict(u.codici))
            for u in x.scoperte
        ],
        alt,
        "serie" if serie else "urgente" if urgenza else "slot",
        x.algoritmo,
        x.livelli,
    )


TIPO_CORSA: dict[Tipo, Literal["slot_singolo", "slot_serie", "urgente"]] = {
    "slot": "slot_singolo",
    "serie": "slot_serie",
    "urgente": "urgente",
}


def _livelli(cercati: Sequence[urgenze.LivelloCercato]) -> list[PianLivello]:
    """I livelli guardati piu quello che non esiste ancora: chi legge sa che cosa NON e stato provato."""
    if not cercati:
        return []
    return [
        *(
            PianLivello(level=x.livello, outcome=x.esito, complete=x.completo, codes=dict(x.codici))
            for x in cercati
        ),
        PianLivello(level="riorganizzazione", outcome="non_disponibile", complete=False, codes={}),
    ]


@dataclass(frozen=True)
class Corsa:
    """Contesto di una ricerca da registrare: di un account (`autore`) o del riesame periodico (`job`)."""

    tenant: uuid.UUID
    sede: uuid.UUID
    richiesta: uuid.UUID
    tipo: Literal["slot_singolo", "slot_serie", "urgente", "riesame"]
    elenco: Sequence[caricamento.DatiOccorrenza]
    risorse: slot.Risorse
    contatori: dict[date, int]
    adesso: datetime
    avvio: datetime
    fine: datetime
    scadenza: datetime
    autore: uuid.UUID | None = None
    job: uuid.UUID | None = None


def _impronta(c: Corsa) -> str:
    corpo = {
        "s": str(c.sede),
        "o": sorted(str(d.occorrenza.id) for d in c.elenco),
        "ref": c.adesso.isoformat(),
        "op": sorted(str(o.id) for o in c.risorse.operatori),
        "v": sorted(str(m.id) for m in c.risorse.mezzi),
        "c": sorted((g.isoformat(), n) for g, n in c.contatori.items()),
    }
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


async def leggi_contatori(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, inizio: datetime, fine: datetime
) -> dict[date, int]:
    """Contatori di ambito dei giorni della ricerca (con due giorni di margine per i blocchi a cavallo)."""
    righe = await conn.execute(
        _CONTATORI,
        {
            "t": tenant,
            "s": sede,
            "da": inizio.date() - timedelta(days=2),
            "a": fine.date() + timedelta(days=2),
        },
    )
    return {r[0]: int(r[1]) for r in righe}


async def registra_corsa(
    conn: AsyncConnection, c: Corsa, r: Risultato
) -> tuple[uuid.UUID, list[PianProposta]]:
    """Scrive `optimization_run`, le proposte e i loro figli. Nessuna visita, nessuna occupazione."""
    t, s, z = c.tenant, c.sede, c.risorse.sede.fuso
    corsa = uuid.uuid4()
    proposte: list[PianProposta] = []
    await conn.execute(
        _RUN,
        {
            "id": corsa,
            "t": t,
            "s": s,
            "r": c.richiesta,
            "k": c.tipo,
            "ref": c.adesso,
            "dg": _impronta(c),
            "alg": r.algoritmo,
            "cls": r.classe,
            "cod": sorted(r.codici),
            "i": c.avvio,
            "f": c.fine,
            "by": c.autore,
            "job": c.job,
        },
    )
    for rank, (coppie, metrica) in enumerate(zip(r.piani, r.metriche, strict=True), start=1):
        pid = uuid.uuid4()
        cambi = [cambio_da_slot(d, sl) for d, sl in coppie]
        scope: dict[date, int] = {}
        for x in cambi:
            for partenza, rientro in [
                (x.planned_departure, x.planned_return),
                *(g.intervallo for g in c.risorse.giri if g.id in x.joined_block_ids),
            ]:
                for g in giorni_blocco(partenza, rientro, z):
                    scope[g] = c.contatori.get(g, 1)
        for d, _ in coppie:
            scope.setdefault(d.occorrenza.giorno, c.contatori.get(d.occorrenza.giorno, 1))
        for g in sorted(scope):
            await conn.execute(_SCOPE_RIGA, {"t": t, "s": s, "g": g})
        # una proposta urgente ha un cambio solo: livello, impatti e giro gia partito sono i suoi
        primo = coppie[0][1]
        colpite = impatti_di(primo, c.risorse.sede)
        dg = digest_proposta(pid, r.kind, cambi, scope, colpite)
        await conn.execute(
            _PROPOSTA,
            {
                "id": pid,
                "t": t,
                "s": s,
                "run": corsa,
                "rank": rank,
                "k": r.kind,
                "l": metrica,
                "exp": c.scadenza,
                "dg": dg,
                "lv": primo.livello if r.kind == "urgente" else None,
            },
        )
        for y in primo.impatti:
            await conn.execute(
                _IMPATTO,
                {
                    "t": t,
                    "s": s,
                    "p": pid,
                    "v": y.visita,
                    "ag": y.concordato,
                    "pr": y.prima,
                    "st": y.previsto,
                    "rit": y.ritardo_s,
                    "soglia": c.risorse.sede.ritardo_massimo_min * 60,
                },
            )
        for x in cambi:
            cid = uuid.uuid4()
            await conn.execute(
                _CAMBIO,
                {
                    "id": cid,
                    "t": t,
                    "s": s,
                    "p": pid,
                    "o": x.occurrence_id,
                    "st": x.proposed_start,
                    "d": x.duration_s,
                    "v": x.vehicle_id,
                    "pd": x.planned_departure,
                    "pr": x.planned_return,
                    **colonne_giri(x),
                },
            )
            await conn.execute(
                _ASSEGNAZIONE,
                [
                    {
                        "t": t,
                        "c": cid,
                        "o": x.occurrence_id,
                        "slot": a.occurrence_role_slot_id,
                        "op": a.operator_id,
                        "ruolo": a.member_role,
                    }
                    for a in x.assignments
                ],
            )
        for g, n in scope.items():
            await conn.execute(_AMBITO, {"t": t, "s": s, "p": pid, "g": g, "n": n})
        proposte.append(
            PianProposta(
                id=pid,
                run_id=corsa,
                rank=rank,
                kind=r.kind,
                state="disponibile",
                feasibility_result="fattibile",
                expires_at=c.scadenza,
                digest=dg,
                changes=cambi,
                search_level=primo.livello if r.kind == "urgente" else None,
                urgent_impacts=colpite,
                route_in_progress=primo.in_corso,
            )
        )
    return corsa, proposte


_RICHIESTA_ANCORA_QUI = text(
    "SELECT 1 FROM service_request WHERE tenant_id = :t AND site_id = :s AND id = :r FOR KEY SHARE"
)


async def richiesta_ancora_qui(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, richiesta: uuid.UUID
) -> None:
    """Prima di scrivere cio che si e calcolato fuori dalla transazione: la richiesta puo essere passata a un'altra
    sede nel frattempo (DEC-108). Il blocco la tiene ferma fino al commit; altrove vale il 404 uniforme."""
    if (await conn.execute(_RICHIESTA_ANCORA_QUI, {"t": t, "s": s, "r": richiesta})).first() is None:
        raise account.NonTrovato(M_OCCORRENZA, None, {s}, CH_SLOT)


@dataclass(frozen=True)
class _Ricerca:
    """Cio che una ricerca ha letto e calcolato, prima di essere registrata."""

    richiesta: uuid.UUID
    elenco: list[caricamento.DatiOccorrenza]
    risorse: slot.Risorse
    contatori: dict[date, int]
    avvio: datetime
    fine: datetime
    risultato: Risultato


class ServizioPianificazione:
    def __init__(
        self,
        engine: AsyncEngine,
        registro: audit.RegistroAudit,
        orologio: account.Orologio,
        stime_: stime.Stime | None = None,
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio
        self.stime = stime_ or stime.Stime(engine)
        self.engine_rr = engine.execution_options(isolation_level="REPEATABLE READ")

    @asynccontextmanager
    async def scrittura(
        self, sessione: Sessione, azione: str, *, istantanea: bool = False
    ) -> AsyncIterator[AsyncConnection]:
        """Transazione di una rotta di sede (audit di ogni negazione dopo il rollback). `istantanea`: lettura in
        REPEATABLE READ (un solo snapshot per tutta la lettura breve)."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine_rr if istantanea else self.engine, sessione) as conn,
        ):
            yield conn

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_SLOT, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_SLOT)

    # -- ricerca ---------------------------------------------------------------------------------

    async def cerca(
        self,
        sede: sedi.SedeAttiva,
        dati: RicercaSlotIn | RicercaUrgenteIn,
        verifica: Verifica | None = None,
    ) -> PianRicerca:
        urgenza = isinstance(dati, RicercaUrgenteIn)
        richiesta_in = None if isinstance(dati, RicercaUrgenteIn) else dati.request_id
        adesso = self.orologio()
        t, s = sede.sessione.tenant_id, sede.site_id

        async def lettura_e_calcolo() -> _Ricerca:
            # 1) lettura breve, un solo snapshot
            async with self.scrittura(sede.sessione, A_RICERCA, istantanea=True) as conn:
                attore = await (verifica(conn) if verifica else sedi.verifica_in(conn, sede, adesso))
                self._consentito(attore, s)
                if dati.occurrence_id is not None:
                    ids = [dati.occurrence_id]
                    richiesta = None
                else:
                    richiesta = richiesta_in
                    ids = [
                        r[0]
                        for r in await conn.execute(
                            _PENDENTI, {"t": t, "s": s, "r": richiesta, "lim": LIMITE_SERIE}
                        )
                    ]
                    if not ids:
                        raise account.NonTrovato(M_RICHIESTA, None, {s}, CH_SLOT)
                occ = await caricamento.carica_occorrenze(conn, t, s, ids)
                if len(occ) != len(
                    ids
                ):  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
                    raise account.NonTrovato(M_OCCORRENZA, None, {s}, CH_SLOT)
                elenco = [occ[i] for i in ids]
                for d in elenco:
                    if d.stato not in PENDENTI or d.stato_richiesta not in RICHIESTA_APERTA:
                        raise OccorrenzaNonPianificabile(M_NON_PIANIFICABILE, d.occorrenza.id, {s}, CH_SLOT)
                    if urgenza and not d.occorrenza.urgente:
                        raise RichiestaNonUrgente("richiesta_non_urgente", d.occorrenza.id, {s}, CH_SLOT)
                richiesta = elenco[0].richiesta
                # un giorno in piu: il blocco (viaggio, margini) comincia fuori dalla finestra, come turni e impegni
                prima = (
                    0 if richiesta_in is not None else slot.GIORNI_ALTERNATIVI
                )  # le date alternative precedenti
                inizio = min(d.occorrenza.inizio_finestra for d in elenco) - timedelta(days=prima + 1)
                fine = max(d.occorrenza.fine_finestra for d in elenco) + timedelta(
                    days=slot.GIORNI_ALTERNATIVI + 1
                )
                risorse = await rivalutazione.risorse_proponibili(
                    conn, t, await caricamento.carica_risorse(conn, t, s, inizio, fine), inizio, fine
                )
                altre = await caricamento.date_altre_occorrenze(conn, t, s, elenco)
                contatori = await leggi_contatori(conn, t, s, inizio, fine)
            # 2) calcolo FUORI dalla transazione
            avvio = self.orologio()
            r = await asyncio.to_thread(
                _calcola,
                elenco,
                risorse,
                altre,
                adesso,
                dati.include_alternative_dates,
                richiesta_in is not None,
                urgenza,
            )
            fine_calcolo = max(self.orologio(), avvio)
            viaggi.esigi_completi()
            return _Ricerca(richiesta, elenco, risorse, contatori, avvio, fine_calcolo, r)

        # con le stime di viaggio che servono (REQ-OPT-013); se il servizio e fermo valgono solo quelle non scadute
        x = await self.stime.con_stime(t, s, lettura_e_calcolo)
        richiesta, elenco, risorse, contatori = x.richiesta, x.elenco, x.risorse, x.contatori
        avvio, fine_calcolo, r = x.avvio, x.fine, x.risultato
        # 3) scrittura breve
        async with self.scrittura(sede.sessione, A_RICERCA) as conn:
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, s)
            await richiesta_ancora_qui(conn, t, s, richiesta)
            corsa, proposte = await registra_corsa(
                conn,
                Corsa(
                    tenant=t,
                    sede=s,
                    richiesta=richiesta,
                    tipo=TIPO_CORSA[r.kind],
                    elenco=elenco,
                    risorse=risorse,
                    contatori=contatori,
                    adesso=adesso,
                    avvio=min(adesso, avvio),
                    fine=max(fine_calcolo, adesso),
                    scadenza=adesso + VALIDITA,
                    autore=attore.account_id,
                ),
                r,
            )
            evento = account.evento_audit(
                attore, A_RICERCA, "consentito", corsa, [s], "", oggetto=CH_SLOT, tipo="optimization_run"
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
        quante = VISIBILI_URGENTI if urgenza else slot.VISIBILI
        return PianRicerca(
            id=corsa,
            kind=r.kind,
            request_id=richiesta,
            result_class=r.classe,
            diagnostic_codes=sorted(r.codici),
            reference_at=adesso,
            proposals=proposte[:quante],
            next_cursor=quante if len(proposte) > quante else None,
            alternative_dates=r.alternative,
            uncovered=r.scoperte,
            levels=_livelli(r.livelli),
        )

    async def riprova(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, richiesta: uuid.UUID
    ) -> None:
        """`POST S/requests/{id}/retry-planning`: controlli e audit. L'accodamento avviene dopo, fuori dalla
        transazione. Senza occorrenze da pianificare: 409 `occorrenza_non_pianificabile`."""
        self._consentito(attore, sede)
        t = attore.tenant_id
        stato = (
            await conn.execute(_STATO_RICHIESTA, {"t": t, "s": sede, "r": richiesta})
        ).scalar_one_or_none()
        if stato is None:  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_RICHIESTA, None, {sede}, CH_SLOT)
        pendenti = await conn.execute(_PENDENTI, {"t": t, "s": sede, "r": richiesta, "lim": 1})
        if stato not in RICHIESTA_APERTA or pendenti.first() is None:
            raise OccorrenzaNonPianificabile(M_NON_PIANIFICABILE, richiesta, {sede}, CH_SLOT)
        evento = account.evento_audit(
            attore, A_RIPROVA, "consentito", richiesta, [sede], "", oggetto=CH_SLOT, tipo="service_request"
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    # -- letture ---------------------------------------------------------------------------------

    async def _proposte_complete(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, righe: Sequence[Any]
    ) -> list[PianProposta]:
        adesso = self.orologio()
        ids = [r[0] for r in righe]
        if not ids:
            return []
        cambi = (await conn.execute(_CAMBI, {"t": t, "s": s, "ids": ids})).all()
        ass: dict[uuid.UUID, list[PianAssegnazione]] = {}
        for cid, slot_id, op, ruolo in await conn.execute(_ASSEGNAZIONI, {"t": t, "s": s, "ids": ids}):
            ass.setdefault(cid, []).append(
                PianAssegnazione(occurrence_role_slot_id=slot_id, operator_id=op, member_role=ruolo)
            )
        colpite: dict[uuid.UUID, list[PianImpatto]] = {}
        for p, visita, concordato, prima, previsto, soglia, _ in await conn.execute(
            _IMPATTI, {"t": t, "s": s, "ids": ids}
        ):
            colpite.setdefault(p, []).append(impatto(visita, concordato, prima, previsto, soglia))
        uniti = sorted({b for r in cambi for b in r[8]}, key=str)
        per_giro: dict[uuid.UUID, list[PianTappa]] = {}
        if uniti:
            for b, visita, inizio, durata in await conn.execute(_TAPPE, {"t": t, "s": s, "ids": uniti}):
                per_giro.setdefault(b, []).append(
                    PianTappa(visit_id=visita, start=inizio, end=inizio + timedelta(seconds=durata))
                )
        per_prop: dict[uuid.UUID, list[PianCambio]] = {}
        for pid, cid, occ, st, dur, veh, pd, pr, giri_uniti in cambi:
            per_prop.setdefault(pid, []).append(
                PianCambio(
                    occurrence_id=occ,
                    proposed_start=st,
                    proposed_end=st + timedelta(seconds=dur),
                    duration_s=dur,
                    vehicle_id=veh,
                    planned_departure=pd,
                    planned_return=pr,
                    assignments=ass.get(cid, []),
                    joined_block_ids=giri_uniti,
                    other_stops=sorted(
                        (x for b in giri_uniti for x in per_giro.get(b, [])),
                        key=lambda x: (x.start, x.visit_id),
                    ),
                )
            )
        return [
            PianProposta(
                id=r[0],
                run_id=r[1],
                rank=r[2],
                kind=r[3],
                state=_stato_proposta(r[4]),
                feasibility_result="fattibile",
                expires_at=r[5],
                digest=r[6],
                changes=stesso_giro(per_prop.get(r[0], [])),
                search_level=r[7],
                urgent_impacts=colpite.get(r[0], []),
                # adesso, non al momento della ricerca: il giro puo partire mentre si sentono i pazienti
                route_in_progress=r[3] == "urgente"
                and any(giro_partito(c, adesso) for c in per_prop.get(r[0], [])),
            )
            for r in righe
        ]

    async def leggi_ricerca(
        self, sede: sedi.SedeAttiva, ricerca: uuid.UUID, cursore: int, limite: int
    ) -> PianRicerca:
        t, s = sede.sessione.tenant_id, sede.site_id
        async with self.scrittura(sede.sessione, A_RICERCA_LEGGI) as conn:
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, s)
            corsa = (await conn.execute(_CORSA, {"t": t, "s": s, "i": ricerca})).one_or_none()
            if corsa is None:
                raise account.NonTrovato(M_RICERCA, None, {s}, CH_SLOT)
            limite = max(1, min(limite, LIMITE_PAGINA))
            righe = (
                await conn.execute(
                    _PROPOSTE_DI_CORSA,
                    {
                        "t": t,
                        "s": s,
                        "run": ricerca,
                        "dopo": max(cursore, 0),
                        "lim": limite + 1,
                        "now": self.orologio(),
                    },
                )
            ).all()
            pagina = righe[:limite]
            proposte = await self._proposte_complete(conn, t, s, pagina)
            ha_altre = len(righe) > limite
        return PianRicerca(
            id=corsa[0],
            kind="serie"
            if corsa[2] == "slot_serie"
            else "urgente"
            if corsa[2] == "urgente" or any(p.kind == "urgente" for p in proposte)
            else "slot",
            request_id=corsa[1],
            result_class=corsa[4],
            diagnostic_codes=list(corsa[5]),
            reference_at=corsa[3],
            proposals=proposte,
            next_cursor=pagina[-1][2] if ha_altre else None,
            alternative_dates=[],
            uncovered=[],
        )

    async def elenco_proposte(
        self,
        sede: sedi.SedeAttiva,
        *,
        occorrenza: uuid.UUID | None,
        richiesta: uuid.UUID | None,
        cursore: uuid.UUID | None,
        limite: int,
    ) -> PianElencoProposte:
        t, s = sede.sessione.tenant_id, sede.site_id
        async with self.scrittura(sede.sessione, A_PROPOSTE) as conn:
            adesso = self.orologio()
            attore = await sedi.verifica_in(conn, sede, adesso)
            self._consentito(attore, s)
            limite = max(1, min(limite, LIMITE_PAGINA))
            righe = (
                await conn.execute(
                    text(_ELENCO),
                    {
                        "t": t,
                        "s": s,
                        "richiesta": richiesta,
                        "occ": occorrenza,
                        "cursore": cursore,
                        "lim": limite + 1,
                        "now": adesso,
                    },
                )
            ).all()
            pagina = righe[:limite]
            occ: dict[uuid.UUID, list[uuid.UUID]] = {}
            if pagina:
                for pid, oid in await conn.execute(
                    _OCC_DI_PROPOSTE, {"t": t, "s": s, "ids": [r[0] for r in pagina]}
                ):
                    occ.setdefault(pid, []).append(oid)
            return PianElencoProposte(
                items=[
                    PianPropostaRiga(
                        id=r[0],
                        run_id=r[1],
                        rank=r[2],
                        kind=r[3],
                        state=_stato_proposta(r[4]),
                        expires_at=r[5],
                        digest=r[6],
                        occurrence_ids=occ.get(r[0], []),
                    )
                    for r in pagina
                ],
                next_cursor=pagina[-1][0] if len(righe) > limite else None,
                as_of=adesso,
            )

    async def proposta(self, sede: sedi.SedeAttiva, proposta: uuid.UUID) -> PianProposta:
        t, s = sede.sessione.tenant_id, sede.site_id
        async with self.scrittura(sede.sessione, A_PROPOSTA) as conn:
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, s)
            riga = (
                await conn.execute(_PROPOSTA_PER_ID, {"t": t, "s": s, "i": proposta, "now": self.orologio()})
            ).one_or_none()
            if riga is None:  # altra sede, altra azienda o inesistente: la stessa risposta
                raise account.NonTrovato(M_PROPOSTA, None, {s}, CH_SLOT)
            return (await self._proposte_complete(conn, t, s, [riga]))[0]
