"""Ricerca, lettura e conferma degli scenari di riorganizzazione (W-STA-004, W-STA-010, W-VEH-005, W-HUB-005, W-OPT-014;
CA-STA-004-01, CA-STA-010-01, CA-HUB-005-01; HCM-08 `S/planning`; BR-ORG-006; DEC-137; DoR M07 §9).

Come per ogni proposta: lettura in un solo istante, calcolo fuori dalla transazione (`scenari.py`), scrittura breve. Uno
scenario e una proposta di tipo `scenario`: piu visite di richieste diverse, ognuna con la revisione da cui parte. Nessuna
visita, nessuna occupazione e nessun accordo cambia finche una persona non lo conferma.

La conferma e TUTTO O NIENTE: stessi lock, stesso validatore e stesse scritture della modifica assistita e della conferma
ordinaria. Basta che una sola visita sia cambiata dopo la ricerca (o sia cominciata) e si rifiuta tutto. Serve il motivo; la
verifica col paziente serve per ogni visita che cambia orario e per quella nuova, e non si accetta per le altre. I cambi di
mezzo nel turno vanno approvati uno per uno. Le visite irrisolte restano confermate com'erano, con il loro conflitto aperto.

Una visita gia finita di un giro riscritto non ha piu niente da pianificare: i suoi conflitti si chiudono.
"""

# ruff: noqa: E501, S608 (SQL; i frammenti sono costanti)
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import time
import uuid
from collections.abc import AsyncIterator, Callable, Collection, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    ambito,
    cambio_mezzo,
    caricamento,
    conferma,
    contesto,
    giri,
    identita,
    modifiche,
    motore,
    occupazioni,
    passaggi,
    percorso,
    permessi,
    pianificazione,
    richieste,
    rivalutazione,
    scenari,
    sedi,
    slot,
    storico,
    validatore,
    viaggi,
)
from hcm_backend.cambio_mezzo import ManCambioMezzo, Uscita
from hcm_backend.conferma import ConfVerifica, ConfVisita
from hcm_backend.pianificazione import PianAssegnazione, PianCambio, Verifica
from hcm_backend.validatore import CambioProposto, Violazione

CH_SLOT = pianificazione.CH_SLOT  # PER-023
CH_CONFERMA = conferma.CH_CONFERMA  # PER-024
A_CERCA = "pianificazione.scenari_ricerca"
A_LEGGI = "pianificazione.scenari_leggi"
A_ELENCO = "pianificazione.scenari_elenco"
A_CONFERMA = "pianificazione.scenario_conferma"
M_RICERCA = pianificazione.M_RICERCA
M_SCENARIO = "scenario_non_disponibile"
M_NIENTE = "nessuna_visita_da_sistemare"
VISITE_MASSIME = 20
ELENCO_MASSIMO = 20
GIRI_LIBERABILI = 12  # per un'urgenza: quanti giri si prova a liberare, uno per volta
VICINANZA = timedelta(hours=4)
_IDS = ARRAY(PGUUID(as_uuid=True))


class NienteDaSistemare(account.ConflittoRisorsa):
    voce = (M_NIENTE, "Nessuna di queste visite ha bisogno di essere riorganizzata")


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------


Origine = Literal["richiesta", "controllo", "ritardo"]


class SceRicercaIn(BaseModel):
    """Le visite da rimettere in piedi: con loro si guardano i giri interi in cui stanno. Con la coppia
    `replaced_operator_id` e `substitute_operator_id` si prova solo quella sostituzione, sull'intero giro."""

    model_config = ConfigDict(extra="forbid")

    visit_ids: list[uuid.UUID] = Field(min_length=1, max_length=VISITE_MASSIME)
    replaced_operator_id: uuid.UUID | None = None
    substitute_operator_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _coppia(self) -> SceRicercaIn:
        if (self.replaced_operator_id is None) != (self.substitute_operator_id is None):
            raise ValueError("chi esce e chi entra, insieme")
        if self.replaced_operator_id is not None and self.replaced_operator_id == self.substitute_operator_id:
            raise ValueError("la stessa persona")
        if len(set(self.visit_ids)) != len(self.visit_ids):
            raise ValueError("visite ripetute")
        return self


class SceVisita(BaseModel):
    """Una visita e i codici che dicono perche e colpita, o perche lo scenario non la risolve."""

    visit_id: uuid.UUID
    reason_codes: list[str]


class SceCambio(BaseModel):
    """Che cosa succede a UNA visita. `visit_id` nullo: e la visita urgente a cui si fa posto."""

    visit_id: uuid.UUID | None
    change: PianCambio
    previous_start: datetime | None
    previous_vehicle_id: uuid.UUID | None
    previous_operator_ids: list[uuid.UUID]
    start_changed: bool
    vehicle_changed: bool
    operators_changed: bool
    patient_verification_required: bool


class SceMezzo(ManCambioMezzo):
    """Un operatore che nello stesso turno usa due mezzi: chi conferma lo approva."""

    occurrence_id: uuid.UUID


class Scenario(BaseModel):
    """`unresolved`: visite che restano confermate com'erano e non fattibili. `affected_visit_ids`: visite a cui cambia solo
    il giro (orario, persone e mezzo restano)."""

    id: uuid.UUID
    rank: int
    state: pianificazione.StatoProposta
    digest: str
    expires_at: datetime
    changes: list[SceCambio]
    unresolved: list[SceVisita]
    affected_visit_ids: list[uuid.UUID]
    vehicle_changes: list[SceMezzo]


class SceRicerca(BaseModel):
    """Al piu tre scenari, in ordine. `source`: chi l'ha chiesta (`controllo` = verifica
    programmata, `ritardo` = orari previsti cambiati da una registrazione sul posto)."""

    id: uuid.UUID
    source: Origine
    reference_at: datetime
    result_class: motore.ClasseEsito
    diagnostic_codes: list[str]
    affected: list[SceVisita]
    scenarios: list[Scenario]


class SceRiga(BaseModel):
    id: uuid.UUID
    source: Origine
    reference_at: datetime
    result_class: motore.ClasseEsito
    affected_visit_ids: list[uuid.UUID]
    available_scenarios: int


class SceElenco(BaseModel):
    items: list[SceRiga]


class SceConferma(BaseModel):
    """`patient_verifications`: una per ogni cambio con `patient_verification_required`, nessuna per gli altri."""

    model_config = ConfigDict(extra="forbid")

    reason_code: modifiche.Motivo
    patient_verifications: list[ConfVerifica] = Field(default_factory=list, max_length=VISITE_MASSIME * 5)
    approved_vehicle_changes: list[modifiche.ManCambioApprovato] = Field(default_factory=list, max_length=200)

    def approvati(self) -> frozenset[tuple[uuid.UUID, uuid.UUID]]:
        return frozenset((x.operator_id, x.other_vehicle_id) for x in self.approved_vehicle_changes)


class SceEsito(BaseModel):
    scenario_id: uuid.UUID
    schedule_revision_id: uuid.UUID
    revision_no: int
    revalidated: bool
    visits: list[ConfVisita]
    unresolved_visit_ids: list[uuid.UUID]


# --- SQL ---------------------------------------------------------------------------------------------------------

_CONFERMATE = text(
    "SELECT id FROM visit WHERE tenant_id = :t AND site_id = :s AND lifecycle_state = 'confermata' AND id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_ORARI_PREVISTI = text(
    "SELECT e.visit_id, e.state FROM visit_eta e JOIN visit v ON v.tenant_id = e.tenant_id "
    "AND v.id = e.visit_id AND v.current_schedule_revision_id = e.schedule_revision_id "
    "WHERE e.tenant_id = :t AND e.site_id = :s AND e.visit_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_PREVISTO_NUOVO = text(
    "UPDATE visit_eta SET expected_start = :da, expected_end = :a, state = CASE WHEN :ok THEN 'assorbito' ELSE state END "
    "WHERE tenant_id = :t AND visit_id = :v"
)
_VISITA_COLPITA = text(
    "INSERT INTO scenario_visit (tenant_id, site_id, run_id, proposal_id, visit_id, reason_codes) "
    "VALUES (:t, :s, :run, :p, :v, CAST(:motivi AS text[]))"
)
# chi ha chiesto la ricerca, dal lavoro che l'ha fatta: `r` = optimization_run
_ORIGINE = (
    "CASE WHEN r.source_job_id IS NULL THEN 'richiesta' WHEN (SELECT j.tipo FROM tec_job j WHERE j.tenant_id = r.tenant_id "
    "AND j.id = r.source_job_id) = 'pianificazione.previsioni' THEN 'ritardo' ELSE 'controllo' END"
)
_CORSA = text(
    f"SELECT r.id, r.reference_at, r.result_class, r.diagnostic_codes, {_ORIGINE} FROM optimization_run r "
    "WHERE r.tenant_id = :t AND r.site_id = :s AND r.id = :i AND r.run_kind = 'scenario'"
)
_ELENCO = text(
    f"SELECT r.id, {_ORIGINE}, r.reference_at, r.result_class, "
    "ARRAY(SELECT x.visit_id FROM scenario_visit x WHERE x.tenant_id = r.tenant_id AND x.run_id = r.id "
    "AND x.proposal_id IS NULL ORDER BY x.visit_id), "
    "(SELECT count(*) FROM planning_proposal p WHERE p.tenant_id = r.tenant_id AND p.run_id = r.id "
    "AND p.state = 'disponibile' AND p.expires_at >= :now) FROM optimization_run r "
    "WHERE r.tenant_id = :t AND r.site_id = :s AND r.run_kind = 'scenario' "
    "AND (CAST(:v AS uuid) IS NULL OR EXISTS (SELECT 1 FROM scenario_visit x WHERE x.tenant_id = r.tenant_id "
    "AND x.run_id = r.id AND x.visit_id = CAST(:v AS uuid))) ORDER BY r.reference_at DESC, r.id LIMIT :n"
)
_VISITE_DI_CORSA = text(
    "SELECT proposal_id, visit_id, reason_codes FROM scenario_visit WHERE tenant_id = :t AND site_id = :s "
    "AND run_id = :run ORDER BY visit_id"
)
_SCENARI = text(
    "SELECT id, rank, state, digest, expires_at FROM planning_proposal WHERE tenant_id = :t AND site_id = :s "
    "AND run_id = :run ORDER BY rank"
)
# ogni cambio con la visita com'era nella revisione da cui parte e se quella revisione e ancora la corrente
_CAMBI = text(
    "SELECT c.proposal_id, c.id, c.occurrence_id, c.proposed_start, c.duration_s, c.vehicle_id, c.planned_departure, "
    "c.planned_return, array_remove(ARRAY[c.joined_block_id, c.second_joined_block_id], NULL), c.visit_id, "
    "c.base_schedule_revision_id, CASE WHEN c.visit_id IS NULL THEN o.planning_state IN ('da_pianificare', 'non_pianificabile') "
    "AND o.site_id = c.site_id ELSE v.lifecycle_state = 'confermata' "
    "AND v.current_schedule_revision_id = c.base_schedule_revision_id END, g.agreed_start, "
    "(SELECT a.route_block_id FROM visit_role_assignment a WHERE a.tenant_id = c.tenant_id "
    "AND a.visit_schedule_revision_id = c.base_schedule_revision_id LIMIT 1) "
    "FROM proposal_change c JOIN occurrence o ON o.tenant_id = c.tenant_id AND o.id = c.occurrence_id "
    "LEFT JOIN visit v ON v.tenant_id = c.tenant_id AND v.id = c.visit_id "
    "LEFT JOIN visit_schedule_revision r ON r.tenant_id = c.tenant_id AND r.id = c.base_schedule_revision_id "
    "LEFT JOIN visit_agreement_revision g ON g.tenant_id = r.tenant_id AND g.id = r.agreement_revision_id "
    "WHERE c.tenant_id = :t AND c.site_id = :s AND c.proposal_id = ANY(:ids) "
    "ORDER BY c.proposal_id, c.proposed_start, c.occurrence_id"
).bindparams(bindparam("ids", type_=_IDS))
_GIRI = text(
    "SELECT b.id, b.vehicle_id, b.planned_departure, b.planned_return, "
    "ARRAY(SELECT m.operator_id FROM route_block_member m WHERE m.tenant_id = b.tenant_id AND m.route_block_id = b.id "
    "ORDER BY m.operator_id) FROM route_block b WHERE b.tenant_id = :t AND b.site_id = :s AND b.id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_SCENARIO = text(
    "SELECT digest, state, expires_at FROM planning_proposal WHERE tenant_id = :t AND site_id = :s AND id = :i "
    "AND kind = 'scenario' FOR UPDATE"
)
_IRRISOLTE = text(
    "SELECT visit_id FROM scenario_visit WHERE tenant_id = :t AND site_id = :s AND proposal_id = :p ORDER BY visit_id"
)
_CORRENTI = text(
    "SELECT id, current_schedule_revision_id, current_agreement_id, lifecycle_state FROM visit WHERE tenant_id = :t "
    "AND site_id = :s AND id = ANY(:ids) ORDER BY id FOR NO KEY UPDATE"
).bindparams(bindparam("ids", type_=_IDS))


# --- Lettura dei giri colpiti -----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Lettura:
    colpiti: list[scenari.Giro]
    valutate: dict[uuid.UUID, rivalutazione.VisitaValutata]
    dati: dict[uuid.UUID, caricamento.DatiOccorrenza]  # per occorrenza
    risorse: slot.Risorse
    contatori: dict[Any, int]
    urgente: caricamento.DatiOccorrenza | None = None


async def _risorse(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, da: datetime, a: datetime, *, blocca: bool = False
) -> slot.Risorse:
    """Chi e che cosa si puo proporre: senza sospesi e assenti, con i turni della sede effettiva e il lavoro sforato."""
    r = await caricamento.carica_risorse(conn, t, s, da, a, blocca=blocca)
    r = await rivalutazione.risorse_proponibili(conn, t, r, da, a)
    return await rivalutazione.con_sforamenti(conn, t, r, da, a)


def _periodo(
    occorrenze: Collection[slot.Occorrenza], attivi: Collection[giri.GiroAttivo]
) -> tuple[datetime, datetime]:
    inizi = [*(o.inizio_finestra for o in occorrenze), *(g.partenza for g in attivi)]
    fini = [
        *(o.fine_finestra + timedelta(seconds=o.durata_s) for o in occorrenze),
        *(g.rientro for g in attivi),
    ]
    return min(inizi) - timedelta(days=1), max(fini) + timedelta(days=1)


async def _orari_previsti(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, visite: Collection[uuid.UUID]
) -> dict[uuid.UUID, str]:
    """Stato delle visite con un ritardo segnalato sulla revisione corrente."""
    righe = await conn.execute(_ORARI_PREVISTI, {"t": t, "s": s, "ids": list(visite)})
    return {r[0]: str(r[1]) for r in righe}


async def leggi_giri(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    attivi: Sequence[giri.GiroAttivo],
    adesso: datetime,
    tutte: bool = False,
    urgente: caricamento.DatiOccorrenza | None = None,
) -> Lettura:
    """Le visite dei giri `attivi` com'e concordata ciascuna, e le risorse intorno alle loro finestre. `tutte`: nessuna deve
    restare dov'e (per far posto a un'urgenza)."""
    ids = [f.visita for g in attivi for f in g.fermate if f.visita is not None]
    valutate, _ = await rivalutazione.valuta_visite(conn, t, s, ids)
    dati = await caricamento.carica_occorrenze(conn, t, s, [v.occorrenza for v in valutate.values()])
    previsti = await _orari_previsti(conn, t, s, ids)
    occorrenze = [v.cambio.occorrenza for v in valutate.values()]
    if urgente is not None:
        occorrenze.append(urgente.occorrenza)
    da, a = _periodo(occorrenze, attivi)
    risorse = await _risorse(conn, t, s, da, a)
    colpiti = [
        scenari.Giro(
            g,
            tuple(
                scenari.Visita(
                    f.visita,
                    f,
                    valutate[f.visita].cambio.occorrenza,
                    valutate[f.visita].cambio.assegnati,
                    tutte or previsti.get(f.visita, "assorbito") != "assorbito",
                )
                for f in g.fermate
                if f.visita is not None
            ),
        )
        for g in attivi
    ]
    contatori = await pianificazione.leggi_contatori(conn, t, s, da, a)
    if urgente is not None:
        dati[urgente.occorrenza.id] = urgente
    return Lettura(colpiti, valutate, dati, risorse, contatori, urgente)


def libera_un_giro(x: Lettura, adesso: datetime, orologio: Callable[[], float]) -> scenari.Esito:
    """REQ-OPT-006, ultimo livello di un'urgenza: si libera un giro ordinario non ancora partito per volta, prima i piu
    piccoli, e si ricollocano insieme l'urgenza e tutte le sue visite. Nessuna si perde."""
    assert x.urgente is not None  # noqa: S101 (chiamata solo per un'urgenza)
    fine = orologio() + scenari.TETTO_SECONDI
    trovati: list[scenari.Scenario] = []
    dati_mancanti = False
    for g in x.colpiti:
        if len(trovati) == scenari.SCENARI_MASSIMI or orologio() >= fine:
            break
        e = scenari.cerca(
            [g], x.risorse, adesso, orologio, fine - orologio(), x.urgente.occorrenza, massimo=1
        )
        trovati += [y for y in e.scenari if y.firma not in {z.firma for z in trovati}]
        dati_mancanti |= e.classe == "DATA_UNAVAILABLE"
    scaduto = orologio() >= fine
    classe: motore.ClasseEsito = (
        ("TIME_LIMIT_FEASIBLE" if scaduto else "FEASIBLE")
        if trovati
        else "DATA_UNAVAILABLE"
        if dati_mancanti
        else "TIME_LIMIT_NO_SOLUTION"
        if scaduto
        else "SEARCH_EXHAUSTED_SUBDOMAIN"
    )
    trovati.sort(key=lambda y: (y.orari_cambiati, y.cambi_mezzo, len(y.cambi), y.costo))
    # le visite che almeno uno scenario sposta
    toccate = {c.occorrenza.id for y in trovati for c in y.cambi}
    visite = tuple(v.id for g in x.colpiti for v in g.visite if v.occorrenza.id in toccate)
    return scenari.Esito(classe, tuple(trovati), (), visite)


def _impronta(digest: str, irrisolte: Collection[uuid.UUID], basi: Mapping[uuid.UUID, uuid.UUID]) -> str:
    """L'impronta comprende le visite che lo scenario NON risolve e le revisioni da cui parte: chi conferma le ha viste."""
    corpo = {
        "d": digest,
        "u": sorted(map(str, irrisolte)),
        "b": sorted((str(o), str(r)) for o, r in basi.items()),
    }
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _impronta_corpo(sede: uuid.UUID, scenario: uuid.UUID, digest: str, dati: SceConferma) -> str:
    corpo = {
        "s": str(sede),
        "p": str(scenario),
        "d": digest,
        "m": dati.reason_code,
        "mezzo": sorted(f"{o}:{v}" for o, v in dati.approvati()),
        "ver": sorted(
            (str(v.occurrence_id), v.channel, v.outcome, v.declared_at.astimezone(UTC).isoformat())
            for v in dati.patient_verifications
        ),
    }
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


async def _cambi_di_mezzo(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    c: CambioProposto,
    proposti: Sequence[CambioProposto],
    sostituiti: Collection[uuid.UUID],
    rimaste: Sequence[Uscita],
) -> list[ManCambioMezzo]:
    altre = await cambio_mezzo.uscite_del_turno(conn, t, s, c, {*sostituiti, *c.blocchi})
    altre += cambio_mezzo.uscite_proposte(c, proposti)
    altre += [u for u in rimaste if u.operatore in {o for _, o in c.assegnati}]
    return [x for x in cambio_mezzo.cambi_di_mezzo(c, s, altre) if x.other_vehicle_id != c.veicolo]


Apri = Callable[[str, bool], AbstractAsyncContextManager[tuple[AsyncConnection, identita.Attore | None]]]


class ServizioScenari:
    def __init__(self, servizio: conferma.ServizioConferma) -> None:
        self.servizio = servizio
        self.base = servizio.base
        self.engine, self.registro, self.orologio = servizio.engine, servizio.registro, servizio.orologio

    # -- ricerca -------------------------------------------------------------------------------------

    def _per_persona(self, sede: sedi.SedeAttiva, verifica: Verifica) -> Apri:
        @asynccontextmanager
        async def apri(
            azione: str, istantanea: bool
        ) -> AsyncIterator[tuple[AsyncConnection, identita.Attore]]:
            async with self.base.scrittura(sede.sessione, azione, istantanea=istantanea) as conn:
                attore = await verifica(conn)
                if not permessi.consentito(attore, CH_SLOT, sede.site_id):
                    raise account.NonConsentito("permesso_negato", None, {sede.site_id}, CH_SLOT)
                yield conn, attore

        return apri

    def _per_job(self, tenant: uuid.UUID) -> Apri:
        @asynccontextmanager
        async def apri(azione: str, istantanea: bool) -> AsyncIterator[tuple[AsyncConnection, None]]:
            del azione
            motore_db = self.base.engine_rr if istantanea else self.engine
            async with contesto.transazione_async(motore_db, tenant) as conn:
                yield conn, None

        return apri

    async def cerca(self, sede: sedi.SedeAttiva, dati: SceRicercaIn, verifica: Verifica) -> SceRicerca:
        """`POST S/planning/scenario-searches`."""
        t, s = sede.sessione.tenant_id, sede.site_id
        coppia = (
            (dati.replaced_operator_id, dati.substitute_operator_id)
            if dati.replaced_operator_id is not None and dati.substitute_operator_id is not None
            else None
        )
        esito = await self._cerca(self._per_persona(sede, verifica), t, s, dati.visit_ids, coppia, None)
        assert esito is not None  # noqa: S101 (senza niente da sistemare per una persona e un errore)
        return esito

    async def cerca_per_job(
        self,
        tenant: uuid.UUID,
        sede: uuid.UUID,
        visite: Sequence[uuid.UUID],
        job: uuid.UUID,
        scadenza: datetime,
    ) -> SceRicerca | None:
        """La stessa ricerca di un controllo programmato. None: nel frattempo non c'e piu niente da sistemare."""
        return await self._cerca(self._per_job(tenant), tenant, sede, visite, None, (job, scadenza))

    async def _cerca(
        self,
        apri: Apri,
        t: uuid.UUID,
        s: uuid.UUID,
        visite: Sequence[uuid.UUID],
        coppia: tuple[uuid.UUID, uuid.UUID] | None,
        job: tuple[uuid.UUID, datetime] | None,
    ) -> SceRicerca | None:
        adesso = self.orologio()

        async def lettura_e_calcolo() -> tuple[Lettura, scenari.Esito] | None:
            async with apri(A_CERCA, True) as (conn, _):
                trovate = set(
                    (await conn.execute(_CONFERMATE, {"t": t, "s": s, "ids": list(visite)})).scalars()
                )
                if job is None and len(trovate) != len(visite):
                    # inesistente, annullata, di un'altra sede o di un'altra azienda: la stessa risposta
                    raise account.NonTrovato(modifiche.M_VISITA, None, {s}, CH_SLOT)
                if not trovate:
                    return None
                valutate, r = await rivalutazione.valuta_visite(conn, t, s, sorted(trovate, key=str))
                blocchi = {v.blocco for v in valutate.values()}
                attivi = [g for g in r.giri if g.id in blocchi] if r is not None else []
                if not attivi:
                    return None
                x = await leggi_giri(conn, t, s, attivi, adesso)
            e = await asyncio.to_thread(
                scenari.sostituisci if coppia is not None else scenari.cerca,
                x.colpiti,
                x.risorse,
                adesso,
                *(coppia if coppia is not None else (time.monotonic,)),
            )
            viaggi.esigi_completi()
            return x, e

        trovata = await self.base.stime.con_stime(t, s, lettura_e_calcolo)
        if trovata is None or not (trovata[1].da_ricollocare or trovata[1].colpite):
            if job is not None:
                return None
            raise NienteDaSistemare(M_NIENTE, None, {s}, CH_SLOT)
        return await self._registra(apri, t, s, adesso, *trovata, job)

    async def riorganizza(
        self, sede: sedi.SedeAttiva, occorrenza: uuid.UUID, verifica: Verifica
    ) -> tuple[pianificazione.PianLivello, SceRicerca | None]:
        """L'ultimo livello di una ricerca urgente senza proposte: far posto liberando un giro ordinario (DEC-131 p.3)."""
        t, s = sede.sessione.tenant_id, sede.site_id
        apri = self._per_persona(sede, verifica)
        adesso = self.orologio()

        async def lettura_e_calcolo() -> tuple[Lettura, scenari.Esito] | None:
            async with apri(A_CERCA, True) as (conn, _):
                d = (await caricamento.carica_occorrenze(conn, t, s, [occorrenza])).get(occorrenza)
                if (
                    d is None
                    or d.stato not in pianificazione.PENDENTI
                    or d.stato_richiesta not in pianificazione.RICHIESTA_APERTA
                ):
                    return None  # confermata o trasferita mentre si cercava
                o = d.occorrenza
                da, a = max(adesso, o.inizio_finestra - VICINANZA), o.fine_finestra + VICINANZA
                if da >= a:
                    return None
                attivi = [
                    g
                    for g in await caricamento.carica_giri(conn, t, s, periodo=(da, a))
                    if g.partenza > adesso and not g.in_ritardo and not any(f.ritardo_s for f in g.fermate)
                ]
                occ = await caricamento.carica_occorrenze(
                    conn, t, s, [f.occorrenza for g in attivi for f in g.fermate]
                )
                attivi = [
                    g for g in attivi if not any(occ[f.occorrenza].occorrenza.urgente for f in g.fermate)
                ]
                attivi.sort(key=lambda g: (len(g.fermate), g.partenza, g.id))
                if not attivi:
                    return None
                x = await leggi_giri(conn, t, s, attivi[:GIRI_LIBERABILI], adesso, True, d)
            e = await asyncio.to_thread(libera_un_giro, x, adesso, time.monotonic)
            viaggi.esigi_completi()
            return x, e

        trovata = await self.base.stime.con_stime(t, s, lettura_e_calcolo)
        if trovata is None:
            livello = pianificazione.PianLivello(
                level="riorganizzazione", outcome="esaurito", complete=True, codes={}
            )
            return livello, None
        esito = trovata[1]
        ricerca = await self._registra(apri, t, s, adesso, *trovata, None) if esito.scenari else None
        livello = pianificazione.PianLivello(
            level="riorganizzazione",
            outcome="trovati"
            if esito.scenari
            else "dati_mancanti"
            if esito.classe == "DATA_UNAVAILABLE"
            else "parziale"
            if esito.classe.startswith("TIME_LIMIT")
            else "esaurito",
            complete=not esito.classe.startswith("TIME_LIMIT"),
            codes=dict(esito.codici),
        )
        return livello, ricerca

    async def _registra(
        self,
        apri: Apri,
        t: uuid.UUID,
        s: uuid.UUID,
        adesso: datetime,
        x: Lettura,
        e: scenari.Esito,
        job: tuple[uuid.UUID, datetime] | None,
    ) -> SceRicerca:
        fuso = x.risorse.sede.fuso
        corsa = uuid.uuid4()
        scadenza = job[1] if job is not None else adesso + pianificazione.VALIDITA
        toccate = {i: () for i in e.da_ricollocare} | dict(e.colpite)
        occupati = {g.id: g.giro for g in x.colpiti}
        per_occ = {v.occorrenza: v for v in x.valutate.values()}
        async with apri(A_CERCA, False) as (conn, attore):
            if x.urgente is not None:
                await pianificazione.richiesta_ancora_qui(conn, t, s, x.urgente.richiesta)
            await conn.execute(
                pianificazione._RUN,
                {
                    "id": corsa, "t": t, "s": s, "r": x.urgente.richiesta if x.urgente is not None else None,
                    "k": "scenario", "ref": adesso, "dg": self._ingresso(x, adesso), "alg": e.algoritmo,
                    "cls": e.classe, "cod": sorted(e.codici), "i": adesso, "f": max(self.orologio(), adesso),
                    "by": attore.account_id if attore is not None else None,
                    "job": job[0] if job is not None else None,
                },
            )  # fmt: skip
            for v, motivi in toccate.items():
                codici = scenari.codici_noti([*x.valutate[v].valutazione.motivi, *motivi])
                await conn.execute(
                    _VISITA_COLPITA, {"t": t, "s": s, "run": corsa, "p": None, "v": v, "motivi": list(codici)}
                )
            for rank, sc in enumerate(e.scenari, start=1):
                pid = uuid.uuid4()
                cambi = [pianificazione.cambio_da_proposto(x.dati[c.occorrenza.id], c) for c in sc.cambi]
                basi = {
                    c.occorrenza.id: per_occ[c.occorrenza.id] for c in sc.cambi if c.occorrenza.id in per_occ
                }
                giorni = {x.dati[c.occorrenza.id].occorrenza.giorno for c in sc.cambi}
                interi = [(c.planned_departure, c.planned_return) for c in cambi]
                interi += [occupati[v.blocco].intervallo for v in basi.values()]
                uniti = {b for c in cambi for b in c.joined_block_ids}
                interi += [g.intervallo for g in x.risorse.giri if g.id in uniti]
                for da, a in interi:
                    giorni.update(ambito.giorni_toccati(da, a, fuso))
                scope = {g: x.contatori.get(g, 1) for g in sorted(giorni)}
                dg = _impronta(
                    pianificazione.digest_proposta(pid, "scenario", cambi, scope),
                    [v for v, _ in sc.irrisolte],
                    {o: v.revisione for o, v in basi.items()},
                )
                for g in scope:
                    await conn.execute(pianificazione._SCOPE_RIGA, {"t": t, "s": s, "g": g})
                await conn.execute(
                    pianificazione._PROPOSTA,
                    {"id": pid, "t": t, "s": s, "run": corsa, "rank": rank, "k": "scenario", "l": sc.costo,
                     "exp": scadenza, "dg": dg, "lv": None},
                )  # fmt: skip
                for c in cambi:
                    base, cid = basi.get(c.occurrence_id), uuid.uuid4()
                    await conn.execute(
                        modifiche._CAMBIO,
                        {
                            "id": cid, "t": t, "s": s, "p": pid, "o": c.occurrence_id, "st": c.proposed_start,
                            "d": c.duration_s, "v": c.vehicle_id, "pd": c.planned_departure,
                            "pr": c.planned_return, "vis": base.id if base is not None else None,
                            "base": base.revisione if base is not None else None, "ind": None,
                            **pianificazione.colonne_giri(c),
                        },
                    )  # fmt: skip
                    for y in c.assignments:
                        await conn.execute(
                            pianificazione._ASSEGNAZIONE,
                            {"t": t, "c": cid, "o": c.occurrence_id, "slot": y.occurrence_role_slot_id,
                             "op": y.operator_id, "ruolo": y.member_role},
                        )  # fmt: skip
                for v, motivi in sc.irrisolte:
                    await conn.execute(
                        _VISITA_COLPITA,
                        {"t": t, "s": s, "run": corsa, "p": pid, "v": v, "motivi": list(motivi)},
                    )
                for g, n in scope.items():
                    await conn.execute(pianificazione._AMBITO, {"t": t, "s": s, "p": pid, "g": g, "n": n})
            if attore is not None:
                evento = account.evento_audit(
                    attore, A_CERCA, "consentito", corsa, [s], "", oggetto=CH_SLOT, tipo="optimization_run"
                )
                if evento is not None:
                    await self.registro.registra(evento, conn)
            esito = await self._leggi(conn, t, s, corsa)
        assert esito is not None  # noqa: S101 (appena scritta)
        return esito

    @staticmethod
    def _ingresso(x: Lettura, adesso: datetime) -> str:
        corpo = {
            "ref": adesso.isoformat(),
            "v": sorted((str(v.id), str(v.revisione)) for v in x.valutate.values()),
            "op": sorted(str(o.id) for o in x.risorse.operatori),
            "m": sorted(str(m.id) for m in x.risorse.mezzi),
            "c": sorted((g.isoformat(), n) for g, n in x.contatori.items()),
        }
        return hashlib.sha256(json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode()).hexdigest()

    # -- letture -------------------------------------------------------------------------------------

    async def leggi(self, sede: sedi.SedeAttiva, ricerca: uuid.UUID, verifica: Verifica) -> SceRicerca:
        s = sede.site_id
        async with self._per_persona(sede, verifica)(A_LEGGI, False) as (conn, _):
            esito = await self._leggi(conn, sede.sessione.tenant_id, s, ricerca)
            if esito is None:  # altra sede, altra azienda, altro tipo o inesistente: la stessa risposta
                raise account.NonTrovato(M_RICERCA, None, {s}, CH_SLOT)
            return esito

    async def elenco(self, sede: sedi.SedeAttiva, visita: uuid.UUID | None, verifica: Verifica) -> SceElenco:
        valori = {"t": sede.sessione.tenant_id, "s": sede.site_id, "v": visita, "n": ELENCO_MASSIMO}
        async with self._per_persona(sede, verifica)(A_ELENCO, False) as (conn, _):
            righe = await conn.execute(_ELENCO, {**valori, "now": self.orologio()})
            return SceElenco(
                items=[
                    SceRiga(
                        id=r[0],
                        source=r[1],
                        reference_at=r[2],
                        result_class=r[3],
                        affected_visit_ids=list(r[4]),
                        available_scenarios=int(r[5]),
                    )
                    for r in righe
                ]
            )

    async def _leggi(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, ricerca: uuid.UUID
    ) -> SceRicerca | None:
        corsa = (await conn.execute(_CORSA, {"t": t, "s": s, "i": ricerca})).one_or_none()
        if corsa is None:
            return None
        colpite: list[SceVisita] = []
        irrisolte: dict[uuid.UUID, list[SceVisita]] = {}
        for p, v, motivi in await conn.execute(_VISITE_DI_CORSA, {"t": t, "s": s, "run": ricerca}):
            riga = SceVisita(visit_id=v, reason_codes=list(motivi))
            if p is None:
                colpite.append(riga)
            else:
                irrisolte.setdefault(p, []).append(riga)
        righe = (await conn.execute(_SCENARI, {"t": t, "s": s, "run": ricerca})).all()
        completi = await self._completi(conn, t, s, righe, irrisolte)
        return SceRicerca(
            id=corsa[0],
            source=corsa[4],
            reference_at=corsa[1],
            result_class=corsa[2],
            diagnostic_codes=list(corsa[3]),
            affected=colpite,
            scenarios=completi,
        )

    async def _completi(
        self,
        conn: AsyncConnection,
        t: uuid.UUID,
        s: uuid.UUID,
        righe: Sequence[Any],
        irrisolte: Mapping[uuid.UUID, list[SceVisita]],
    ) -> list[Scenario]:
        ids = [r[0] for r in righe]
        if not ids:
            return []
        adesso = self.orologio()
        cambi = (await conn.execute(_CAMBI, {"t": t, "s": s, "ids": ids})).all()
        ass: dict[uuid.UUID, list[PianAssegnazione]] = {}
        for cid, posto, op, ruolo in await conn.execute(
            pianificazione._ASSEGNAZIONI, {"t": t, "s": s, "ids": ids}
        ):
            ass.setdefault(cid, []).append(
                PianAssegnazione(occurrence_role_slot_id=posto, operator_id=op, member_role=ruolo)
            )
        blocchi = sorted({b for c in cambi for b in (*c[8], c[13]) if b is not None}, key=str)
        giro = {r[0]: r for r in await conn.execute(_GIRI, {"t": t, "s": s, "ids": blocchi})}
        tappe: dict[uuid.UUID, list[pianificazione.PianTappa]] = {}
        for b, visita, inizio, durata in await conn.execute(
            pianificazione._TAPPE, {"t": t, "s": s, "ids": blocchi}
        ):
            tappe.setdefault(b, []).append(
                pianificazione.PianTappa(
                    visit_id=visita, start=inizio, end=inizio + timedelta(seconds=durata)
                )
            )
        occ = await caricamento.carica_occorrenze(conn, t, s, sorted({c[2] for c in cambi}, key=str))
        fuso = slot.Risorse(slot.SedeDati(s, "UTC"))
        esito: list[Scenario] = []
        for pid, rank, stato, digest, scade in righe:
            sue = [c for c in cambi if c[0] == pid]
            pian = pianificazione.stesso_giro(
                [
                    PianCambio(
                        occurrence_id=c[2],
                        proposed_start=c[3],
                        proposed_end=c[3] + timedelta(seconds=c[4]),
                        duration_s=c[4],
                        vehicle_id=c[5],
                        planned_departure=c[6],
                        planned_return=c[7],
                        assignments=ass.get(c[1], []),
                        joined_block_ids=c[8],
                        other_stops=sorted(
                            (x for b in c[8] for x in tappe.get(b, [])), key=lambda x: (x.start, x.visit_id)
                        ),
                    )
                    for c in sue
                ]
            )
            valida = stato == "disponibile" and scade >= adesso and all(c[11] for c in sue)
            spostate = {c[9] for c in sue if c[9] is not None}
            lasciati = {c[13] for c in sue if c[13] is not None}
            ferme = {v.visit_id for v in irrisolte.get(pid, [])}
            uniti = {b for c in sue for b in c[8]}
            altre = {x.visit_id for b in (*lasciati, *uniti) for x in tappe.get(b, [])}
            mezzi: list[SceMezzo] = []
            if valida and all(c[2] in occ for c in sue):
                # del giro lasciato resta fuori la squadra di prima, se le resta qualche visita
                rimaste = [
                    Uscita(op, b, giro[b][1], giro[b][2], giro[b][3])
                    for b in lasciati
                    if any(x.visit_id not in spostate for x in tappe.get(b, []))
                    for op in giro[b][4]
                ]
                proposti = pianificazione.cambi_scelti(occ, pian, fuso)
                for c in proposti:
                    mezzi += [
                        SceMezzo(occurrence_id=c.occorrenza.id, **m.model_dump())
                        for m in await _cambi_di_mezzo(conn, t, s, c, proposti, {*lasciati, *uniti}, rimaste)
                    ]
            esito.append(
                Scenario(
                    id=pid,
                    rank=rank,
                    state="disponibile" if valida else "confermata" if stato == "confermata" else "superata",
                    digest=digest,
                    expires_at=scade,
                    changes=[
                        self._cambio(c, p, giro.get(c[13]) if c[13] is not None else None)
                        for c, p in zip(sue, pian, strict=True)
                    ],
                    unresolved=irrisolte.get(pid, []),
                    affected_visit_ids=sorted(altre - spostate - ferme, key=str),
                    vehicle_changes=mezzi,
                )
            )
        return esito

    @staticmethod
    def _cambio(r: Any, c: PianCambio, prima: Any) -> SceCambio:
        squadra = list(prima[4]) if prima is not None else []
        orario = r[12] != r[3] if r[9] is not None else False
        return SceCambio(
            visit_id=r[9],
            change=c,
            previous_start=r[12],
            previous_vehicle_id=prima[1] if prima is not None else None,
            previous_operator_ids=squadra,
            start_changed=orario,
            vehicle_changed=prima is not None and prima[1] != c.vehicle_id,
            operators_changed=prima is not None and set(squadra) != {a.operator_id for a in c.assignments},
            patient_verification_required=orario or r[9] is None,
        )

    # -- conferma ------------------------------------------------------------------------------------

    async def conferma(
        self,
        sede: sedi.SedeAttiva,
        scenario: uuid.UUID,
        digest: str,
        chiave: uuid.UUID,
        dati: SceConferma,
        verifica: Verifica,
    ) -> tuple[SceEsito, bool]:
        """`POST S/planning/scenarios/{id}/confirm`. Restituisce (esito, replica)."""
        t, s = sede.sessione.tenant_id, sede.site_id
        verifiche = {v.occurrence_id: v for v in dati.patient_verifications}
        async with account.registra_negazioni(self.registro, sede.sessione, A_CONFERMA, pianificazione.TIPO):
            if len(verifiche) != len(dati.patient_verifications) or any(
                v.declared_at.tzinfo is None for v in verifiche.values()
            ):
                raise conferma.SelezioneNonValida(s)
            if any(v.outcome != "accettato" for v in verifiche.values()):
                raise conferma.VerificaPazienteNegativa(s)
            h = _impronta_corpo(s, scenario, digest, dati)

            async def tentativo() -> tuple[SceEsito, bool]:
                try:
                    return await self._transazione(
                        sede, scenario, digest, chiave, dati, verifiche, h, verifica
                    )
                except account.ErroreAccount:
                    raise
                except IntegrityError as exc:
                    raise self.servizio._mappa(exc, s) from exc
                except DBAPIError as exc:
                    if getattr(exc.orig, "sqlstate", None) == ambito.STALLO:
                        raise
                    raise self.servizio._mappa(exc, s) from exc

            try:
                return await self.base.stime.con_stime(t, s, lambda: ambito.ripeti_su_stallo(tentativo))
            except ambito.ConflittoConcorrente as exc:
                raise conferma.ConflittoConcorrente(
                    "conflitto_concorrente", scenario, {s}, CH_CONFERMA
                ) from exc

    async def _replica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        s: uuid.UUID,
        scenario: uuid.UUID,
        chiave: uuid.UUID,
        h: str,
    ) -> SceEsito | None:
        e = await self.servizio._replica(conn, attore, s, chiave, h)
        if e is None:
            return None
        righe = await conn.execute(_IRRISOLTE, {"t": attore.tenant_id, "s": s, "p": scenario})
        return SceEsito(
            scenario_id=e.proposal_id,
            schedule_revision_id=e.schedule_revision_id,
            revision_no=e.revision_no,
            revalidated=e.revalidated,
            visits=e.visits,
            unresolved_visit_ids=list(righe.scalars()),
        )

    async def _transazione(
        self,
        sede: sedi.SedeAttiva,
        scenario: uuid.UUID,
        digest: str,
        chiave: uuid.UUID,
        dati: SceConferma,
        verifiche: dict[uuid.UUID, ConfVerifica],
        h: str,
        verifica: Verifica,
    ) -> tuple[SceEsito, bool]:
        t, s = sede.sessione.tenant_id, sede.site_id
        sessione = sede.sessione
        superata = conferma.PropostaSuperata("proposta_superata", scenario, {s}, CH_CONFERMA)
        async with contesto.transazione_async(self.engine, sessione) as conn:
            await conn.execute(text(f"SET LOCAL lock_timeout = '{conferma.LOCK_TIMEOUT}'"))
            adesso = self.orologio()
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH_CONFERMA, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_CONFERMA)
            replica = await self._replica(conn, attore, s, scenario, chiave, h)
            if replica is not None:
                return replica, True
            p = (await conn.execute(_SCENARIO, {"t": t, "s": s, "i": scenario})).one_or_none()
            if p is None:  # altra sede, altra azienda, altro tipo o inesistente: la stessa risposta
                raise account.NonTrovato(M_SCENARIO, None, {s}, CH_CONFERMA)
            replica = await self._replica(conn, attore, s, scenario, chiave, h)  # stessa chiave in parallelo
            if replica is not None:
                return replica, True
            if p[0] != digest:
                raise account.VersioneDiversa("digest_diverso", scenario, {s}, CH_CONFERMA)
            if p[1] == "confermata":
                raise conferma.PropostaGiaConfermata("proposta_gia_confermata", scenario, {s}, CH_CONFERMA)
            if p[1] != "disponibile" or p[2] < adesso:
                raise superata
            ora_db = (await conn.execute(conferma._ORA_DB)).scalar_one()
            for v in verifiche.values():
                if (
                    not ora_db - conferma.VERIFICA_PASSATO
                    <= v.declared_at
                    <= ora_db + conferma.VERIFICA_FUTURO
                ):
                    raise conferma.VerificaPazienteFuoriFinestra(s)
            # stesso ordine della conferma: ambito, visite, risorse, account, fattibilita
            osservati = {
                r[0]: int(r[1])
                for r in await conn.execute(conferma._OSSERVATI, {"t": t, "s": s, "p": scenario})
            }
            giorni = sorted(osservati)
            await ambito.blocca(conn, ambito.chiavi_ambito(t, [(s, g) for g in giorni]))
            ora = {
                r[0]: int(r[1])
                for r in await conn.execute(conferma._CONTATORI, {"t": t, "s": s, "g": giorni})
            }
            revalidated = any(ora.get(g) != n for g, n in osservati.items())
            cambi = (await conn.execute(_CAMBI, {"t": t, "s": s, "ids": [scenario]})).all()
            basi = {c[9]: c[10] for c in cambi if c[9] is not None}
            correnti = {r[0]: r for r in await conn.execute(_CORRENTI, {"t": t, "s": s, "ids": list(basi)})}
            if any(
                v not in correnti or correnti[v][1] != base or correnti[v][3] != "confermata"
                for v, base in basi.items()
            ):  # qualcun altro ha gia cambiato una di queste visite
                raise superata
            ass: dict[uuid.UUID, list[PianAssegnazione]] = {}
            for cid, posto, op, ruolo in await conn.execute(
                conferma._ASSEGNAZIONI, {"t": t, "ids": [c[1] for c in cambi]}
            ):
                ass.setdefault(cid, []).append(
                    PianAssegnazione(occurrence_role_slot_id=posto, operator_id=op, member_role=ruolo)
                )
            pian = pianificazione.stesso_giro(
                [
                    PianCambio(
                        occurrence_id=c[2],
                        proposed_start=c[3],
                        proposed_end=c[3] + timedelta(seconds=c[4]),
                        duration_s=c[4],
                        vehicle_id=c[5],
                        planned_departure=c[6],
                        planned_return=c[7],
                        assignments=ass.get(c[1], []),
                        joined_block_ids=c[8],
                    )
                    for c in cambi
                ]
            )
            lasciati = {c[13] for c in cambi if c[13] is not None}
            irrisolte = list((await conn.execute(_IRRISOLTE, {"t": t, "s": s, "p": scenario})).scalars())
            vecchi = await conn.execute(_GIRI, {"t": t, "s": s, "ids": sorted(lasciati, key=str)})
            estremi = [(r[2], r[3]) for r in vecchi]
            estremi += [(c.planned_departure, c.planned_return) for c in pian]
            await rivalutazione.sospesi_bloccati(
                conn, t, {a.operator_id for c in pian for a in c.assignments}
            )
            risorse = await _risorse(
                conn, t, s, min(i for i, _ in estremi), max(f for _, f in estremi), blocca=True
            )
            toccati = [g for g in risorse.giri if g.id in lasciati]
            if len(toccati) != len(lasciati):
                raise superata
            dei_giri = {f.visita for g in toccati for f in g.fermate if f.visita is not None}
            valutate, _ = await rivalutazione.valuta_visite(conn, t, s, list(basi))
            iniziate = {f.visita for g in toccati for f in g.fermate if f.cominciata(adesso)}
            for x in valutate.values():
                if x.id in iniziate:  # cominciata mentre si decideva
                    raise modifiche.VisitaNonModificabile("visita_non_modificabile", x.id, {s}, CH_CONFERMA)
            occ = await self._occorrenze(conn, t, s, scenario, cambi, valutate)
            libere = slot.senza_giri(risorse, lasciati, ritardi=True)
            libere, riscritti = scenari.dopo(libere, toccati, set(basi), set(irrisolte), adesso)
            proposti = pianificazione.cambi_scelti(occ, pian, libere)
            violazioni = validatore.verifica(proposti, libere, adesso)
            viaggi.esigi_completi()
            if violazioni:
                raise conferma.PropostaNonValida(violazioni, {s}, revalidated)
            self._verifiche(s, cambi, verifiche)
            if basi:
                ultime = dict(
                    (r[0], r[1])
                    for r in await conn.execute(conferma._ULTIME_VERIFICHE, {"t": t, "ids": list(basi)})
                )
                for c in cambi:
                    nuova = verifiche.get(c[2])
                    if nuova is not None and c[9] in ultime and nuova.declared_at <= ultime[c[9]]:
                        raise conferma.VerificaPazienteFuoriFinestra(s)  # e una telefonata di prima
            rimaste = [
                Uscita(op, uuid.uuid5(g.id, str(n)), g.veicolo, q.partenza, q.rientro)
                for g, percorsi in riscritti
                for n, q in enumerate(percorsi)
                for op in g.equipaggio
            ]
            mezzi: dict[uuid.UUID, list[ManCambioMezzo]] = {}
            for y in proposti:
                trovati = await _cambi_di_mezzo(conn, t, s, y, proposti, lasciati, rimaste)
                cambio_mezzo.esigi_approvazione(trovati, y, s, dati.approvati(), CH_CONFERMA)
                mezzi[y.occorrenza.id] = trovati
            # --- scritture ---------------------------------------------------------------------------
            by = attore.account_id
            uniti = {b for y in proposti for b in y.blocchi}
            vicine = {f.visita for y in proposti for f in y.vicine if f.visita is not None}
            await percorso.blocca_visite(conn, t, (dei_giri | vicine) - set(basi))
            rev, numero = (
                await conn.execute(
                    modifiche._REVISIONE, {"t": t, "s": s, "m": dati.reason_code, "p": scenario, "by": by}
                )
            ).one()
            giro = percorso.Contesto(t, s, by, rev, int(numero))
            per_occ = {c.occurrence_id: c for c in pian}
            visita_di = {c[2]: c[9] for c in cambi if c[9] is not None}
            scritte: dict[uuid.UUID, percorso.VisitaNuova] = {}
            for y in proposti:
                o = y.occorrenza.id
                vecchia = visita_di.get(o)
                if vecchia is None:
                    scritte[o] = await conferma.crea_visita(conn, giro, per_occ[o], occ[o], verifiche[o])
                else:
                    riga = correnti[vecchia]
                    scritte[o] = await modifiche.rivedi_visita(
                        conn, giro, per_occ[o], vecchia, riga[1], riga[2], verifiche.get(o)
                    )
            vecchie = await percorso.occupazioni_dei_blocchi(conn, t, lasciati | uniti)
            nuove: list[occupazioni.NuovaOccupazione] = []
            fatte: set[uuid.UUID] = set()
            for y in proposti:
                insieme = [y.occorrenza.id, *(f.occorrenza for f in y.compagne)]
                if fatte.intersection(insieme):
                    continue  # gia scritto con un'altra visita dello stesso giro
                fatte.update(insieme)
                nuove += await percorso.scrivi_giro(
                    conn,
                    giro,
                    validatore.percorso(y, libere.sede),
                    y.veicolo,
                    [op for _, op in y.assegnati],
                    y.conducente,
                    [scritte[o] for o in insieme],
                )
            nuove += await percorso.scrivi_resto(conn, t, s, by, riscritti)
            await self._aggiorna_previsti(conn, t, toccati, set(basi), libere.sede, adesso)
            prima_occ = proposti[0].occorrenza.id
            try:
                await occupazioni.conferma(conn, t, by, nuove, vecchie)
            except occupazioni.OccupazioneNonAttiva as exc:
                raise superata from exc
            except occupazioni.NonConfermabile as exc:
                raise conferma.PropostaNonValida(
                    [Violazione(prima_occ, exc.codice)], {s}, revalidated
                ) from exc
            except occupazioni.RisorsaNonValida as exc:
                raise conferma.PropostaNonValida(
                    [Violazione(prima_occ, "fuori_turno")], {s}, revalidated
                ) from exc
            await conn.execute(conferma._INCREMENTA, {"t": t, "s": s, "g": giorni})
            await conn.execute(conferma._PROPOSTA_CONFERMATA, {"t": t, "s": s, "i": scenario})
            await conn.execute(
                conferma._RICEVUTA_SCRIVI,
                {"t": t, "s": s, "p": scenario, "by": by, "k": chiave, "h": h, "rev": rev, "rv": revalidated},
            )
            for y in proposti:
                o = y.occorrenza.id
                await self._storico(conn, t, s, by, scritte[o].visita, y, valutate.get(scritte[o].visita), dati.reason_code, int(numero))  # fmt: skip
                await conferma.registra_cambi_mezzo(conn, t, s, scritte[o].visita, y.veicolo, mezzi[o], by)
            finite = {
                f.visita
                for g in toccati
                for f in g.fermate
                if f.visita is not None and f.fine_reale <= adesso
            }
            await self._chiudi_finite(conn, t, s, finite)
            tutte = {n.visita for n in scritte.values()} | dei_giri | vicine
            await rivalutazione.applica(conn, t, s, sorted(tutte - finite, key=str), "conferma", rev, by)
            await passaggi.squadra_cambiata(conn, t, s, basi, adesso, by)
            await self._urgente(conn, attore, s, [occ[c[2]] for c in cambi if c[9] is None])
            evento = account.evento_audit(
                attore,
                A_CONFERMA,
                "consentito",
                scenario,
                [s],
                "",
                oggetto=CH_CONFERMA,
                tipo=pianificazione.TIPO,
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            for n in scritte.values():
                await conn.execute(
                    modifiche._OUTBOX,
                    {"t": t, "agg": n.visita, "payload": json.dumps({"versione": int(numero)}),
                     "ambito": f"site:{s}"},
                )  # fmt: skip
            esito = SceEsito(
                scenario_id=scenario,
                schedule_revision_id=rev,
                revision_no=int(numero),
                revalidated=revalidated,
                visits=[
                    ConfVisita(occurrence_id=n.occorrenza, visit_id=n.visita)
                    for n in sorted(scritte.values(), key=lambda n: n.occorrenza)
                ],
                unresolved_visit_ids=irrisolte,
            )
        return esito, False

    async def _occorrenze(
        self,
        conn: AsyncConnection,
        t: uuid.UUID,
        s: uuid.UUID,
        scenario: uuid.UUID,
        cambi: Sequence[Any],
        valutate: Mapping[uuid.UUID, rivalutazione.VisitaValutata],
    ) -> dict[uuid.UUID, caricamento.DatiOccorrenza]:
        """Di ogni visita confermata contano durata e domicilio dell'accordo; allo stesso orario vale l'accordo, non la
        finestra di oggi. L'occorrenza nuova deve essere ancora da pianificare."""
        occ = await caricamento.carica_occorrenze(conn, t, s, [c[2] for c in cambi])
        if len(occ) != len(cambi):
            raise conferma.PropostaSuperata("proposta_superata", scenario, {s}, CH_CONFERMA)
        for c in cambi:
            d = occ[c[2]]
            if c[9] is None:
                if d.stato == "confermata":
                    raise conferma.OccorrenzaGiaConfermata(
                        "occorrenza_gia_confermata", c[2], {s}, CH_CONFERMA
                    )
                if (
                    d.stato not in pianificazione.PENDENTI
                    or d.stato_richiesta not in pianificazione.RICHIESTA_APERTA
                ):
                    raise conferma.PropostaSuperata("proposta_superata", scenario, {s}, CH_CONFERMA)
                continue
            o = valutate[c[9]].cambio.occorrenza
            if c[3] == c[12]:
                o = scenari.allo_stesso_orario(o, c[12])
            occ[c[2]] = dataclasses.replace(d, occorrenza=o)
        return occ

    @staticmethod
    def _verifiche(s: uuid.UUID, cambi: Sequence[Any], verifiche: Mapping[uuid.UUID, ConfVerifica]) -> None:
        servono = {c[2] for c in cambi if c[9] is None or c[3] != c[12]}
        if set(verifiche) - servono:  # l'accordo non cambia: niente verifica da registrare
            raise conferma.SelezioneNonValida(s)
        if servono - set(verifiche):
            raise conferma.VerificaPazienteMancante(s)

    async def _storico(
        self,
        conn: AsyncConnection,
        t: uuid.UUID,
        s: uuid.UUID,
        by: uuid.UUID,
        visita: uuid.UUID,
        dopo: CambioProposto,
        prima: rivalutazione.VisitaValutata | None,
        motivo: str,
        numero: int,
    ) -> None:
        async def scrivi(tipo: str, before: dict[str, str] | None, after: dict[str, str]) -> None:
            await storico.registra(
                conn,
                tenant_id=t,
                site_id=s,
                aggregate_type="visita",
                aggregate_id=visita,
                event_type=tipo,
                actor_account_id=by,
                before=before,
                after=after,
                reason_code=motivo if prima is not None else None,
            )

        if prima is None:
            await scrivi("visita.confermata", None, {"stato": "confermata"})
            return
        campi = modifiche.campi_cambiati(prima.cambio, dopo, False)
        await scrivi(
            modifiche.EVENTO_STORICO,
            modifiche._per_storico(prima.cambio, campi),
            {**modifiche._per_storico(dopo, campi), "revisione": str(numero)},
        )
        if "operators" in campi:
            a, b = {o for _, o in prima.cambio.assegnati}, {o for _, o in dopo.assegnati}
            await scrivi(
                modifiche.EVENTO_OPERATORI,
                modifiche._squadra(prima.cambio.conducente, a - b),
                modifiche._squadra(dopo.conducente, b - a),
            )

    @staticmethod
    async def _aggiorna_previsti(
        conn: AsyncConnection,
        t: uuid.UUID,
        toccati: Collection[giri.GiroAttivo],
        cambiate: Collection[uuid.UUID],
        sede: slot.SedeDati,
        adesso: datetime,
    ) -> None:
        """Tolte alcune visite, quelle rimaste nel giro possono tornare in orario. Chi resta in ritardo lo resta anche per chi
        guarda l'hub: confermare uno scenario non cancella un ritardo che c'e ancora."""
        for g in toccati:
            prima = {f.visita: f for f in g.fermate if f.visita not in cambiate}
            if not g.in_ritardo or not prima:
                continue
            for ora in giri.catena(g, {v for v in prima if v is not None}, sede, adesso):
                f = prima[ora.visita]
                if f.previsto is None or (f.previsto.inizio, f.previsto.fine) == (ora.inizio, ora.fine):
                    continue
                in_orario = ora.inizio <= f.inizio and ora.fine <= f.fine
                await conn.execute(
                    _PREVISTO_NUOVO,
                    {"t": t, "v": ora.visita, "da": ora.inizio, "a": ora.fine, "ok": in_orario},
                )

    async def _chiudi_finite(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, finite: Collection[uuid.UUID]
    ) -> None:
        if not finite:
            return
        ids = sorted(finite, key=str)
        for r in (await conn.execute(_CORRENTI, {"t": t, "s": s, "ids": ids})).all():
            await rivalutazione.segna_fattibile(conn, t, s, r[0], r[1])
        aperti = await conn.execute(rivalutazione._APERTI, {"t": t, "s": s, "ids": ids})
        await rivalutazione.risolvi_conflitti(conn, t, s, [r[0] for r in aperti], "rivalutazione")

    async def _urgente(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        s: uuid.UUID,
        nuove: Sequence[caricamento.DatiOccorrenza],
    ) -> None:
        """La visita nuova chiude la sua scadenza e aggiorna la storia della sua richiesta, come una conferma ordinaria."""
        t = attore.tenant_id
        if nuove:
            await rivalutazione.chiudi_scadenze(conn, t, s, [d.occorrenza.id for d in nuove])
        for d in nuove:
            stato = (await conn.execute(conferma._STATO_RICHIESTA, {"t": t, "i": d.richiesta})).scalar_one()
            await richieste.registra_evento(
                conn, attore, s, d.richiesta, "visite_confermate", after={"stato": str(stato)}
            )
