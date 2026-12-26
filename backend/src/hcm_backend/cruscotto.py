"""Quadro operativo della sede e ricerca globale (W-HUB-001, W-HUB-014, W-HUB-018; REQ-HUB-001/014/018; CA-HUB-001-01,
CA-HUB-014-01, CA-HUB-018-01; PER-028, PER-039, PER-021, PER-029, PER-031; HCM-08 API-014; DEC-112, DEC-115).

- `GET S/dashboard`: la situazione di OGGI nella sede corrente, uguale per ogni Amministrativo della sede: avvisi aperti,
  visite, occorrenze da pianificare, operatori in turno, mezzi. Nessuna statistica, confronto o misura delle persone
  (BR-REP-003): solo cio che serve per lavorare. Nessuna mappa: la posizione dei mezzi e di M08.
- Gli avvisi arrivano SEMPRE, qualunque sia la disposizione salvata.
- `GET S/search`: testo semplice, parziale, senza distinguere le maiuscole; ogni parola deve comparire. Risultati per
  gruppo, solo della sede corrente e solo dei gruppi che l'account puo vedere: senza PER-021 niente pazienti, e una visita
  non si trova (ne si mostra) per nome del paziente.
Il testo cercato non finisce in log, audit o errori.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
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

from hcm_backend import (
    account,
    audit,
    contesto,
    esecuzione,
    identita,
    permessi,
    scadenze,
    sedi,
    visite,
)
from hcm_backend.conflitti_operativi import Causa
from hcm_backend.pazienti import _like
from hcm_backend.realtime import Sessione
from hcm_backend.sincronizzazione import APERTI

CH_CALENDARIO = "operativo.calendario.consultare"  # PER-028
CH_RICERCA = "operativo.ricerca.esportare"  # PER-039
CH_PAZIENTE = "operativo.paziente.anagrafica"  # PER-021
CH_RICHIESTE = "operativo.richieste.creare"  # PER-022
CH_OPERATORI = "operativo.operatori.gestire"  # PER-029
CH_RISORSE = "operativo.risorse.gestire"  # PER-031
A_QUADRO = "hub.quadro"
A_RICERCA = "hub.ricerca"
# VALORI PROVVISORI
AVVISI_MOSTRATI = 10
RIGHE_MOSTRATE = 50
RISULTATI = 10
RISULTATI_MASSIMI = 50
PAROLE_MASSIME = 5


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------------


class CruAvviso(BaseModel):
    id: uuid.UUID
    cause_code: Causa
    visit_id: uuid.UUID | None
    request_id: uuid.UUID | None
    agreed_start: datetime | None
    detected_at: datetime


class CruNonConclusa(BaseModel):
    visit_id: uuid.UUID
    agreed_start: datetime
    service_name: str
    execution_state: Literal["interrotta", "non_eseguita"]
    reason_code: esecuzione.MotivoEsecuzione
    closed_at: datetime


class CruDaAvvisare(BaseModel):
    """Un operatore che ha ancora davanti una visita non piu sua. `blocking`: finche non e avvisato nessuno la puo cominciare."""

    notice_id: uuid.UUID
    visit_id: uuid.UUID
    agreed_start: datetime
    operator_name: str
    cause: Literal["riassegnata", "annullata"]
    blocking: bool


class CruVisite(BaseModel):
    """Visite confermate di oggi (giorno locale della sede)."""

    total: int
    not_feasible: int
    to_check: int
    completed: int
    in_progress: int
    ready: int  # ancora da cominciare e senza problemi noti
    # non eseguite o interrotte: l'ufficio decide se e come recuperarle, niente si riprogramma da solo
    # comprese quelle concordate prima di oggi e chiuse oggi (a cavallo della mezzanotte)
    not_done: list[CruNonConclusa]
    not_done_total: int


class CruPendente(BaseModel):
    occurrence_id: uuid.UUID
    request_id: uuid.UUID
    intended_date: date
    priority: Literal["ordinaria", "urgente"]
    service_name: str
    deadline_at: datetime
    deadline_state: scadenze.StatoScadenza


class CruPendenti(BaseModel):
    total: int
    urgent: int
    items: list[CruPendente]


class CruOperatore(BaseModel):
    id: uuid.UUID
    name: str
    shift_start: datetime
    shift_end: datetime


class CruMezzo(BaseModel):
    id: uuid.UUID
    code: str
    unavailable: bool


class CruQuadro(BaseModel):
    day: date
    as_of: datetime
    alerts_total: int
    alerts: list[CruAvviso]
    # registrazioni arrivate dai telefoni che l'ufficio deve controllare (W-ARC-009)
    phone_records_to_check: int
    # al piu 50, prima quelli che tengono ferma una visita
    to_inform: list[CruDaAvvisare]
    visits: CruVisite
    # None: l'account non puo vedere le richieste, gli operatori o i mezzi di questa sede
    to_schedule: CruPendenti | None
    operators: list[CruOperatore] | None
    vehicles: list[CruMezzo] | None


class RicPaziente(BaseModel):
    id: uuid.UUID
    first_name: str
    last_name: str
    phone: str


class RicVisita(BaseModel):
    id: uuid.UUID
    request_id: uuid.UUID
    agreed_start: datetime
    confirmation_state: Literal["confermata", "annullata"]
    service_name: str
    patient_name: str | None


class RicOperatore(BaseModel):
    id: uuid.UUID
    code: str
    first_name: str
    last_name: str
    status: Literal["attivo", "non_attivo"]


class RicVeicolo(BaseModel):
    id: uuid.UUID
    code: str
    plate: str | None
    status: Literal["attivo", "non_attivo"]


class RicPazienti(BaseModel):
    items: list[RicPaziente]
    has_more: bool


class RicVisite(BaseModel):
    items: list[RicVisita]
    has_more: bool


class RicOperatori(BaseModel):
    items: list[RicOperatore]
    has_more: bool


class RicVeicoli(BaseModel):
    items: list[RicVeicolo]
    has_more: bool


class RicEsito(BaseModel):
    """Un gruppo assente (null) e un gruppo che l'account non puo consultare in questa sede."""

    patients: RicPazienti | None
    visits: RicVisite | None
    operators: RicOperatori | None
    vehicles: RicVeicoli | None


# --- SQL -------------------------------------------------------------------------------------------------------------

_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_AVVISI_TOTALE = text(
    "SELECT count(*) FROM operational_conflict WHERE tenant_id = :t AND site_id = :s AND state = 'aperto'"
)
# prima le visite ancora da fare, dalla piu vicina; poi il resto, dal piu recente
_AVVISI = text(
    "SELECT c.id, c.cause_code, c.visit_id, o.request_id, g.agreed_start, c.detected_at FROM operational_conflict c "
    "LEFT JOIN visit v ON v.tenant_id = c.tenant_id AND v.id = c.visit_id "
    "LEFT JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "LEFT JOIN occurrence o ON o.tenant_id = c.tenant_id AND o.id = COALESCE(c.occurrence_id, v.occurrence_id) "
    "WHERE c.tenant_id = :t AND c.site_id = :s AND c.state = 'aperto' "
    "ORDER BY (g.agreed_start >= :ora) DESC NULLS LAST, CASE WHEN g.agreed_start >= :ora THEN g.agreed_start END, "
    "c.detected_at DESC, c.id LIMIT :lim"
)
# una visita gia chiusa sul posto non ha piu una fattibilita da guardare
_VISITE = text(
    "SELECT count(*), count(*) FILTER (WHERE y.closed_at IS NULL AND f.evaluation_state = 'non_fattibile'), "
    "count(*) FILTER (WHERE y.closed_at IS NULL AND COALESCE(f.evaluation_state, 'da_verificare') = 'da_verificare'), "
    "count(*) FILTER (WHERE y.state = 'completata'), count(*) FILTER (WHERE y.state IN ('arrivata', 'in_corso')), "
    "count(*) FILTER (WHERE y.state IS NULL AND f.evaluation_state = 'fattibile') FROM visit v "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "LEFT JOIN visit_execution y ON y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active "
    "LEFT JOIN visit_feasibility_current f ON f.tenant_id = v.tenant_id AND f.visit_id = v.id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.lifecycle_state = 'confermata' "
    "AND g.agreed_start >= :da AND g.agreed_start < :a"
)
_NON_CONCLUSE = text(
    "SELECT v.id, g.agreed_start, c.name, y.state, y.reason_code, y.closed_at, count(*) OVER () FROM visit_execution y "
    "JOIN visit v ON v.tenant_id = y.tenant_id AND v.id = y.visit_id "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id "
    "JOIN service_catalog c ON c.tenant_id = l.tenant_id AND c.id = l.service_id "
    "WHERE y.tenant_id = :t AND y.site_id = :s AND y.active AND y.state IN ('interrotta', 'non_eseguita') "
    "AND ((g.agreed_start >= :da AND g.agreed_start < :a) OR (y.closed_at >= :da AND y.closed_at < :a)) "
    "ORDER BY y.closed_at DESC, v.id LIMIT :lim"
)
# riassegnate: finche non si comincia; annullate: finche il telefono non lo sa. Solo cio che un telefono ha con se
_DA_AVVISARE = text(
    "SELECT h.id, h.visit_id, g.agreed_start, w.last_name || ' ' || w.first_name, h.cause, h.blocking AND v.lifecycle_state = 'confermata' "
    "FROM assignment_handover h JOIN visit v ON v.tenant_id = h.tenant_id AND v.id = h.visit_id "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "JOIN operator w ON w.tenant_id = h.tenant_id AND w.id = h.affected_operator_id "
    "WHERE h.tenant_id = :t AND h.site_id = :s AND h.state = 'aperto' "
    "AND (h.informed_at IS NULL OR (h.blocking AND v.lifecycle_state = 'confermata')) "
    "AND (g.agreed_start BETWEEN :da AND :a OR EXISTS (SELECT 1 FROM visit_role_assignment p JOIN route_block b ON b.tenant_id = p.tenant_id "
    "AND b.id = p.route_block_id WHERE p.tenant_id = h.tenant_id AND p.visit_schedule_revision_id = h.old_visit_revision_id "
    "AND b.planned_departure BETWEEN :da AND :a)) "
    f"AND {esecuzione.NON_CHIUSA_SQL} ORDER BY 6 DESC, g.agreed_start, h.id LIMIT :lim"
)
_PENDENTI_DA = (
    "FROM occurrence o JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id "
    "JOIN service_catalog c ON c.tenant_id = l.tenant_id AND c.id = l.service_id "
    "WHERE o.tenant_id = :t AND o.site_id = :s AND q.state NOT IN ('bozza', 'annullata') "
    "AND o.planning_state IN ('da_pianificare', 'non_pianificabile')"
)
_PENDENTI_TOTALE = text(f"SELECT count(*), count(*) FILTER (WHERE q.priority = 'urgente') {_PENDENTI_DA}")
_PENDENTI = text(
    f"SELECT o.id, o.request_id, o.intended_date, q.priority, c.name, o.window_end, q.deadline {_PENDENTI_DA} "
    "ORDER BY (q.priority = 'urgente') DESC, LEAST(o.window_end, COALESCE(q.deadline, o.window_end)), o.id LIMIT :lim"
)
_IN_TURNO = text(
    "SELECT o.id, o.last_name || ' ' || o.first_name, min(lower(g.period)), max(upper(g.period)) FROM shift_revision r "
    "JOIN shift_segment g ON g.tenant_id = r.tenant_id AND g.shift_revision_id = r.id AND g.kind = 'lavoro' "
    "JOIN operator o ON o.tenant_id = r.tenant_id AND o.id = r.operator_id AND o.status = 'attivo' "
    "WHERE r.tenant_id = :t AND r.site_id = :s AND r.service_date = :g AND r.superseded_at IS NULL "
    "GROUP BY o.id, o.last_name, o.first_name ORDER BY lower(o.last_name), lower(o.first_name), o.id LIMIT :lim"
)
_MEZZI = text(
    "SELECT v.id, v.code, EXISTS (SELECT 1 FROM vehicle_unavailability u WHERE u.tenant_id = v.tenant_id AND u.vehicle_id = v.id "
    "AND u.cancelled_at IS NULL AND u.period @> CAST(:ora AS timestamptz)) FROM vehicle v "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.status = 'attivo' ORDER BY lower(v.code), v.id LIMIT :lim"
)

_R_PAZIENTI = (
    "SELECT p.id, p.first_name, p.last_name, p.phone FROM patient p JOIN patient_site_access x ON x.tenant_id = p.tenant_id "
    "AND x.patient_id = p.id AND x.site_id = :s AND x.revoked_at IS NULL WHERE p.tenant_id = :t {parole} "
    "ORDER BY lower(p.last_name), lower(p.first_name), p.id LIMIT :lim"
)
_R_VISITE = (
    "SELECT v.id, o.request_id, g.agreed_start, v.lifecycle_state, c.name, p.last_name || ' ' || p.first_name FROM visit v "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id "
    "JOIN service_catalog c ON c.tenant_id = l.tenant_id AND c.id = l.service_id "
    "JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    # il nome solo con PER-021 e finche la sede ha accesso al paziente: altrimenti non si mostra e non si cerca
    "LEFT JOIN patient p ON p.tenant_id = q.tenant_id AND p.id = q.patient_id AND :paz AND EXISTS (SELECT 1 "
    "FROM patient_site_access x WHERE x.tenant_id = p.tenant_id AND x.patient_id = p.id AND x.site_id = v.site_id "
    "AND x.revoked_at IS NULL) WHERE v.tenant_id = :t AND v.site_id = :s {parole} "
    "ORDER BY abs(extract(epoch FROM g.agreed_start - CAST(:ora AS timestamptz))), v.id LIMIT :lim"
)
_R_OPERATORI = (
    "SELECT o.id, o.code, o.first_name, o.last_name, o.status FROM operator o WHERE o.tenant_id = :t "
    "AND (o.main_site_id = :s OR EXISTS (SELECT 1 FROM operator_site_assignment a WHERE a.tenant_id = o.tenant_id "
    "AND a.operator_id = o.id AND a.destination_site_id = :s AND a.cancelled_at IS NULL "
    "AND a.period @> CAST(:ora AS timestamptz))) {parole} "
    "ORDER BY lower(o.last_name), lower(o.first_name), o.id LIMIT :lim"
)
_R_VEICOLI = (
    "SELECT v.id, v.code, v.plate_normalized, v.status FROM vehicle v WHERE v.tenant_id = :t AND v.site_id = :s {parole} "
    "ORDER BY lower(v.code), v.id LIMIT :lim"
)


def _filtro(colonne: tuple[str, ...], quante: int) -> str:
    """Ogni parola deve comparire in almeno una colonna (le parole sono parametri, mai testo dell'SQL)."""
    return "".join(
        " AND (" + " OR ".join(f"{c} ILIKE :q{i} ESCAPE '\\'" for c in colonne) + ")" for i in range(quante)
    )


def parole(q: str) -> list[str]:
    """Le parole da cercare; vuoto se il testo non e una ricerca valida (almeno due caratteri, al piu cinque parole)."""
    trovate = q.split()
    return trovate if len("".join(trovate)) >= 2 and len(trovate) <= PAROLE_MASSIME else []


class ServizioCruscotto:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    @asynccontextmanager
    async def _apri(
        self, sede: sedi.SedeAttiva, azione: str, chiave: str
    ) -> AsyncIterator[tuple[AsyncConnection, identita.Attore]]:
        sessione: Sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, azione, "sede"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            if not permessi.consentito(attore, chiave, sede.site_id):
                raise account.NonConsentito("permesso_negato", None, {sede.site_id}, chiave)
            yield conn, attore

    async def quadro(self, sede: sedi.SedeAttiva) -> CruQuadro:
        async with self._apri(sede, A_QUADRO, CH_CALENDARIO) as (conn, attore):
            s = sede.site_id
            ora = self.orologio()
            p: dict[str, Any] = {"t": attore.tenant_id, "s": s}
            z = ZoneInfo(str((await conn.execute(_FUSO, p)).scalar_one()))
            oggi = ora.astimezone(z).date()
            da = datetime.combine(oggi, time.min, z).astimezone(UTC)
            a = datetime.combine(oggi + timedelta(days=1), time.min, z).astimezone(UTC)
            totale = (await conn.execute(_AVVISI_TOTALE, p)).scalar_one()
            dai_telefoni = (await conn.execute(APERTI, p)).scalar_one()
            avvisi = (await conn.execute(_AVVISI, {**p, "ora": ora, "lim": AVVISI_MOSTRATI})).all()
            v = (await conn.execute(_VISITE, {**p, "da": da, "a": a})).one()
            giorno = {**p, "da": da, "a": a, "lim": RIGHE_MOSTRATE}
            righe_nc = (await conn.execute(_NON_CONCLUSE, giorno)).all()
            non_concluse = [
                CruNonConclusa(
                    visit_id=r[0], agreed_start=r[1], service_name=r[2], execution_state=r[3],
                    reason_code=r[4], closed_at=r[5],
                )
                for r in righe_nc
            ]  # fmt: skip
            periodo = {"da": ora - visite.CONSEGNA_DA, "a": ora + visite.CONSEGNA_A, "lim": RIGHE_MOSTRATE}
            da_avvisare = [
                CruDaAvvisare(
                    notice_id=r[0], visit_id=r[1], agreed_start=r[2], operator_name=r[3], cause=r[4], blocking=r[5]
                )
                for r in await conn.execute(_DA_AVVISARE, {**p, **periodo})
            ]  # fmt: skip
            pendenti = operatori = mezzi = None
            if permessi.consentito(attore, CH_RICHIESTE, s):
                n = (await conn.execute(_PENDENTI_TOTALE, p)).one()
                righe = (await conn.execute(_PENDENTI, {**p, "lim": AVVISI_MOSTRATI})).all()
                pendenti = CruPendenti(total=n[0], urgent=n[1], items=[self._pendente(r, ora) for r in righe])
            if permessi.consentito(attore, CH_OPERATORI, s):
                righe = (await conn.execute(_IN_TURNO, {**p, "g": oggi, "lim": RIGHE_MOSTRATE})).all()
                operatori = [
                    CruOperatore(id=r[0], name=r[1], shift_start=r[2], shift_end=r[3]) for r in righe
                ]
            if permessi.consentito(attore, CH_RISORSE, s):
                righe = (await conn.execute(_MEZZI, {**p, "ora": ora, "lim": RIGHE_MOSTRATE})).all()
                mezzi = [CruMezzo(id=r[0], code=r[1], unavailable=r[2]) for r in righe]
            return CruQuadro(
                day=oggi,
                as_of=ora,
                alerts_total=totale,
                phone_records_to_check=dai_telefoni,
                to_inform=da_avvisare,
                alerts=[
                    CruAvviso(
                        id=r[0],
                        cause_code=r[1],
                        visit_id=r[2],
                        request_id=r[3],
                        agreed_start=r[4],
                        detected_at=r[5],
                    )
                    for r in avvisi
                ],
                visits=CruVisite(
                    total=v[0],
                    not_feasible=v[1],
                    to_check=v[2],
                    completed=v[3],
                    in_progress=v[4],
                    ready=v[5],
                    not_done=non_concluse,
                    not_done_total=righe_nc[0][6] if righe_nc else 0,
                ),
                to_schedule=pendenti,
                operators=operatori,
                vehicles=mezzi,
            )

    @staticmethod
    def _pendente(r: Any, ora: datetime) -> CruPendente:
        limite = scadenze.scadenza(r[5], r[6])
        return CruPendente(
            occurrence_id=r[0],
            request_id=r[1],
            intended_date=r[2],
            priority=r[3],
            service_name=r[4],
            deadline_at=limite,
            deadline_state=scadenze.stato(limite, ora),
        )

    async def cerca(self, sede: sedi.SedeAttiva, q: str, limite: int) -> RicEsito:
        async with self._apri(sede, A_RICERCA, CH_RICERCA) as (conn, attore):
            s = sede.site_id
            cercate = parole(q)
            if not cercate:
                raise account.RichiestaNonValida("ricerca_non_valida", None, {s}, CH_RICERCA, "q")
            # PER-039 chiede l'audit: si registra che la ricerca c'e stata, mai il testo cercato
            evento = account.evento_audit(
                attore, A_RICERCA, "consentito", None, {s}, oggetto="ricerca", tipo="sede"
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            limite = max(1, min(limite, RISULTATI_MASSIMI))
            p: dict[str, Any] = {"t": attore.tenant_id, "s": s, "lim": limite + 1}
            p |= {f"q{i}": _like(w) for i, w in enumerate(cercate)}
            ora = self.orologio()

            async def trova(sql: str, *colonne: str, **altri: Any) -> tuple[list[Any], bool]:
                righe = (
                    await conn.execute(
                        text(sql.replace("{parole}", _filtro(colonne, len(cercate)))), {**p, **altri}
                    )
                ).all()
                return list(righe[:limite]), len(righe) > limite

            def puo(chiave: str) -> bool:
                return permessi.consentito(attore, chiave, s)

            esito = RicEsito(patients=None, visits=None, operators=None, vehicles=None)
            if puo(CH_PAZIENTE):
                righe, altre = await trova(_R_PAZIENTI, "p.first_name", "p.last_name", "p.phone")
                esito.patients = RicPazienti(
                    items=[RicPaziente(id=r[0], first_name=r[1], last_name=r[2], phone=r[3]) for r in righe],
                    has_more=altre,
                )
            if puo(CH_CALENDARIO):
                righe, altre = await trova(
                    _R_VISITE, "c.name", "p.first_name", "p.last_name", ora=ora, paz=puo(CH_PAZIENTE)
                )
                esito.visits = RicVisite(
                    items=[
                        RicVisita(
                            id=r[0], request_id=r[1], agreed_start=r[2], confirmation_state=r[3], service_name=r[4],
                            patient_name=r[5],
                        )
                        for r in righe
                    ],
                    has_more=altre,
                )  # fmt: skip
            if puo(CH_OPERATORI):
                righe, altre = await trova(_R_OPERATORI, "o.first_name", "o.last_name", "o.code", ora=ora)
                esito.operators = RicOperatori(
                    items=[
                        RicOperatore(id=r[0], code=r[1], first_name=r[2], last_name=r[3], status=r[4])
                        for r in righe
                    ],
                    has_more=altre,
                )
            if puo(CH_RISORSE):
                righe, altre = await trova(_R_VEICOLI, "v.code", "v.plate_normalized")
                esito.vehicles = RicVeicoli(
                    items=[RicVeicolo(id=r[0], code=r[1], plate=r[2], status=r[3]) for r in righe],
                    has_more=altre,
                )
            return esito
