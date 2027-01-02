"""Statistiche della Direzione su visite, operatori, mezzi, viaggi, costi e ricavi (W-REP-001...006, W-REP-008, W-REP-009; REQ-REP-001...006/008/009;
HCM-04 PER-057; HCM-08 API-015 `T/reporting/metrics`, `T/reporting/queries`; HCM-11 §2, §4, §5, §9; DEC-191...194; DoR M10 §4).

- Solo la Direzione, mai delegabile: A, O, deleghe ed eccezioni ricevono 403 registrato PRIMA di validare il corpo (un JSON illeggibile si ferma prima ancora: 422, niente esce).
- Sedi: una, alcune o tutte quelle del proprio mandato; una sede fuori mandato, di un'altra azienda o inesistente e la stessa 404.
- Periodo [inizio, fine) nel calendario di ogni sede: i giorni del cambio dell'ora durano 23 o 25 ore.
- Tre istruzioni SQL di lettura: visite, operatori mezzi e viaggi (`statistiche_risorse.py`), costi e ricavi (`statistiche_economia.py`). I numeri dello stesso
  gruppo vedono gli stessi fatti e nessun rapporto unisce due gruppi. Si fa solo quella che serve agli indicatori chiesti. Si legge a richiesta: niente si
  ricalcola in sottofondo, niente si salva, nessuna chiamata a servizi esterni.
- Coorti (STAT-003): richieste per data di ingresso e sede che le ha ricevute; prestazioni per data richiesta; visite per orario
  concordato. Il recupero di una visita non eseguita resta la stessa prestazione (§4).
- Nessun nome, nessun id di persona o di visita nella risposta; nessuna dimensione per operatore.
- Priorita: quella che la richiesta aveva alla fine del giorno che conta (ingresso o data richiesta). Cambiarla dopo non riscrive il passato.
- Freno (STAT-023): una lettura alla volta per azienda e poche per processo, prese prima della connessione; attesa e lettura hanno
  un tempo massimo, poi un 503 che lo dice.
"""

# ruff: noqa: E501 (SQL)
from __future__ import annotations

import asyncio
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime, time
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.exc import TimeoutError as AttesaConnessione
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import (
    account,
    audit,
    contesto,
    identita,
    indicatori,
    permessi,
    statistiche_economia,
    statistiche_risorse,
)
from hcm_backend.realtime import Sessione
from hcm_backend.statistiche_filtri import filtri, priorita

CH_STATISTICHE = "statistiche.consultare"  # PER-057
A_CONSULTA = "statistiche.consulta"
M_SEDE = "sede_non_disponibile"
M_PRESTAZIONE = "prestazione_non_disponibile"
M_LENTA = "statistiche_troppo_lente"
M_OCCUPATE = "statistiche_occupate"
# VALORI PROVVISORI (TBD-STAT-08)
GIORNI_MASSIMI = 366
SEDI_MASSIME = 200
INSIEME = 2
TEMPO_MASSIMO_MS = 15_000
ATTESA_MASSIMA_S = 5.0
_ANNULLATA_PER_TEMPO = "57014"

Giorno = Annotated[date, Field(ge=date(2000, 1, 1), le=date(2200, 1, 1))]


class LetturaTroppoLenta(account.ErroreAccount):
    status = 503
    voce = (M_LENTA, "La statistica richiede troppo tempo: scegliere un periodo piu breve o meno sedi")


class LettureInCoda(account.ErroreAccount):
    status = 503
    voce = (M_OCCUPATE, "Altre statistiche sono in corso: riprovare tra poco")


class RepFiltri(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_id: uuid.UUID | None = None
    priority: Literal["ordinaria", "urgente"] | None = None
    kind: Literal["singola", "ricorrente"] | None = None


class RepDomanda(BaseModel):
    """`period_end` escluso. Senza `site_ids` valgono tutte le sedi del mandato; senza `metrics` tutti gli indicatori."""

    model_config = ConfigDict(extra="forbid")

    period_start: Giorno
    period_end: Giorno
    site_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=SEDI_MASSIME)] | None = None
    metrics: Annotated[list[str], Field(min_length=1, max_length=100)] | None = None
    filters: RepFiltri = RepFiltri()


class RepMotivo(BaseModel):
    """KPI-VIS-19. `share`: percentuale sulle visite con quell'esito."""

    outcome: Literal["annullata", "interrotta", "non_eseguita"]
    reason_code: str
    count: int
    share: float


class RepSede(BaseModel):
    id: uuid.UUID
    name: str


class RepEsito(BaseModel):
    period_start: date
    period_end: date
    # «in_corso» e «futuro»: i numeri cambieranno ancora, non vanno letti come un periodo finito
    period_state: Literal["concluso", "in_corso", "futuro"]
    sites: list[RepSede]
    filters: RepFiltri
    data_as_of: datetime
    metric_version: str
    results: list[indicatori.RepMisura]
    reasons: list[RepMotivo] | None
    # KPI-RIS-07 e KPI-RIS-08, una riga per qualifica; nullo se non chieste o con un filtro sulle visite
    qualifications: list[indicatori.RepQualifica] | None
    # KPI-ECO-09 e KPI-ECO-11, una riga per prestazione; nullo se non chieste
    services: list[indicatori.RepPrestazione] | None
    # le tariffe che servono a completare costi e ricavi di questa risposta; nullo se non si sono chiesti costi e ricavi
    missing_rates: list[indicatori.RepTariffaMancante] | None


class RepRegistro(BaseModel):
    version: str
    max_days: int
    sites: list[RepSede]
    items: list[indicatori.RepDefinizione]


_SEDI = text("SELECT id, name, timezone FROM site WHERE tenant_id = :t AND id = ANY(:sedi) ORDER BY name, id")

_PRESTAZIONE = text("SELECT 1 FROM service_catalog WHERE tenant_id = :t AND id = :i")


_RICEVUTA = "CAST(r.intake_at AT TIME ZONE x.fuso AS date)"
_CONTA = text(
    f"""
WITH RECURSIVE ambito AS (
    SELECT * FROM unnest(CAST(:sedi AS uuid[]), CAST(:da AS timestamptz[]), CAST(:a AS timestamptz[]), CAST(:fusi AS text[])) AS x(site_id, da, a, fuso)
),
-- KPI-VIS-01: la sede e quella che ha ricevuto la richiesta, anche se poi l'ha trasferita
ricevute AS (
    SELECT count(*) AS richieste FROM service_request r
    JOIN ambito x ON x.site_id = COALESCE((SELECT t.from_site_id FROM request_transfer t
        WHERE t.tenant_id = r.tenant_id AND t.request_id = r.id ORDER BY t.transferred_at, t.id LIMIT 1), r.site_id)
    WHERE r.tenant_id = :t AND r.state <> 'bozza' AND r.intake_at >= x.da AND r.intake_at < x.a
      AND EXISTS (SELECT 1 FROM request_line l WHERE l.tenant_id = r.tenant_id AND l.request_id = r.id AND {filtri(_RICEVUTA)})
),
-- O(P): una prestazione sostituita da una modifica della ricorrenza non si conta piu: al suo posto c'e la ricorrenza nuova (DEC-192)
dovute AS (
    SELECT o.id, {priorita("o.intended_date")} AS priority, r.intake_at FROM occurrence o
    JOIN ambito x ON x.site_id = o.site_id
    JOIN service_request r ON r.tenant_id = o.tenant_id AND r.id = o.request_id
    JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id
    WHERE o.tenant_id = :t AND o.recovers_visit_id IS NULL AND o.intended_date >= :g0 AND o.intended_date < :g1 AND {filtri("o.intended_date")}
      AND NOT EXISTS (SELECT 1 FROM occurrence_cancellation c WHERE c.tenant_id = o.tenant_id AND c.occurrence_id = o.id AND c.scope = 'modifica')
),
-- la prestazione e i suoi recuperi, anche il recupero di un recupero
tentativi AS (
    SELECT d.id AS dovuta, d.id AS occorrenza FROM dovute d
    UNION
    SELECT t.dovuta, n.id FROM tentativi t
    JOIN visit v ON v.tenant_id = :t AND v.occurrence_id = t.occorrenza AND v.lifecycle_state = 'confermata'
    JOIN occurrence n ON n.tenant_id = v.tenant_id AND n.recovers_visit_id = v.id
),
esiti AS (
    SELECT d.id, d.priority, d.intake_at, COALESCE(bool_or(v.lifecycle_state = 'confermata'), false) AS coperta,
        min(x.started_at) FILTER (WHERE x.state = 'completata') AS inizio
    FROM dovute d JOIN tentativi t ON t.dovuta = d.id
    LEFT JOIN visit v ON v.tenant_id = :t AND v.occurrence_id = t.occorrenza
    LEFT JOIN visit_execution x ON x.tenant_id = v.tenant_id AND x.visit_id = v.id AND x.active
    GROUP BY d.id, d.priority, d.intake_at
),
domanda AS (
    SELECT count(*) AS domanda, count(*) FILTER (WHERE coperta) AS coperte, count(inizio) AS soddisfatte,
        COALESCE(sum(extract(epoch FROM inizio - intake_at)), 0) AS s_attesa,
        count(*) FILTER (WHERE priority = 'urgente') AS urgenti, count(inizio) FILTER (WHERE priority = 'urgente') AS urgenti_soddisfatte,
        COALESCE(sum(extract(epoch FROM inizio - intake_at)) FILTER (WHERE priority = 'urgente'), 0) AS s_attesa_urgenti
    FROM esiti
),
-- V(P): per l'orario concordato valido alla chiusura (dopo l'inizio o l'annullamento non cambia piu)
visite AS (
    SELECT v.id, o.request_line_id, l.kind, g.agreed_start, g.duration_s, e.started_at, e.ended_at,
        CASE WHEN v.lifecycle_state = 'annullata' THEN 'annullata'
             WHEN e.state IN ('completata', 'interrotta', 'non_eseguita') THEN e.state ELSE 'aperta' END AS esito,
        COALESCE(e.reason_code, c.reason_code) AS motivo
    FROM visit v
    JOIN ambito x ON x.site_id = v.site_id
    JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id
    JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id
    JOIN service_request r ON r.tenant_id = o.tenant_id AND r.id = o.request_id
    JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id
    LEFT JOIN visit_execution e ON e.tenant_id = v.tenant_id AND e.visit_id = v.id AND e.active
    LEFT JOIN occurrence_cancellation c ON c.tenant_id = v.tenant_id AND c.visit_id = v.id
    WHERE v.tenant_id = :t AND g.agreed_start >= x.da AND g.agreed_start < x.a AND {filtri("o.intended_date")}
),
appuntamenti AS (
    SELECT count(*) AS visite, count(*) FILTER (WHERE esito = 'completata') AS completate,
        count(*) FILTER (WHERE esito = 'annullata') AS annullate, count(*) FILTER (WHERE esito = 'interrotta') AS interrotte,
        count(*) FILTER (WHERE esito = 'non_eseguita') AS non_eseguite, count(started_at) AS iniziate,
        count(*) FILTER (WHERE esito = 'aperta' AND started_at IS NULL) AS da_cominciare,
        count(*) FILTER (WHERE started_at > agreed_start) AS in_ritardo, count(*) FILTER (WHERE started_at < agreed_start) AS in_anticipo,
        COALESCE(sum(extract(epoch FROM started_at - agreed_start)) FILTER (WHERE started_at > agreed_start), 0) AS s_ritardo,
        COALESCE(sum(extract(epoch FROM agreed_start - started_at)) FILTER (WHERE started_at < agreed_start), 0) AS s_anticipo,
        COALESCE(sum(extract(epoch FROM ended_at - started_at)) FILTER (WHERE esito = 'completata'), 0) AS s_durata,
        COALESCE(sum(duration_s) FILTER (WHERE esito = 'completata'), 0) AS s_concordata
    FROM visite
),
-- KPI-VIS-22: ogni visita completata con quella completata prima della stessa ricorrenza, anche se cade prima del periodo.
-- Chi ha eseguito si sa solo con un posto solo: un'azione la registra un telefono per tutta la squadra (TBD-STAT-02).
serie AS (
    SELECT v.id, o.request_line_id, x.started_at, s.posti, s.qualifica, s.operatore
    FROM visit v
    -- `confermata`: un'eseguita lo e sempre, e cosi si usa l'indice per occorrenza (senza, un anno di visite chiede minuti)
    JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id AND v.lifecycle_state = 'confermata'
    JOIN visit_execution x ON x.tenant_id = v.tenant_id AND x.visit_id = v.id AND x.active AND x.state = 'completata'
    CROSS JOIN LATERAL (
        SELECT count(*) AS posti, min(p.qualification_id::text) AS qualifica, min(w.operator_id::text) AS operatore
        FROM occurrence_role_slot p
        LEFT JOIN visit_role_assignment w ON w.tenant_id = p.tenant_id AND w.occurrence_role_slot_id = p.id
            AND w.visit_schedule_revision_id = v.current_schedule_revision_id
        WHERE p.tenant_id = o.tenant_id AND p.occurrence_id = o.id
    ) s
    WHERE v.tenant_id = :t AND o.request_line_id IN (SELECT request_line_id FROM visite WHERE kind = 'ricorrente' AND esito = 'completata')
),
passi AS (
    SELECT id, posti = 1 AND lag(posti) OVER w = 1 AND qualifica = lag(qualifica) OVER w AND operatore IS NOT NULL
            AND lag(operatore) OVER w IS NOT NULL AS confrontabile,
        operatore = lag(operatore) OVER w AS stesso, lag(id) OVER w AS prima
    FROM serie WINDOW w AS (PARTITION BY request_line_id ORDER BY started_at, id)
),
continuita AS (
    SELECT count(*) AS coppie, count(*) FILTER (WHERE confrontabile) AS confrontabili,
        count(*) FILTER (WHERE confrontabile AND stesso) AS stesso_operatore
    FROM passi JOIN visite USING (id) WHERE prima IS NOT NULL
)
SELECT richieste, d.*, a.*, k.*,
    (SELECT COALESCE(jsonb_agg(jsonb_build_array(esito, motivo, n) ORDER BY esito, n DESC, motivo), '[]') FROM (
        SELECT esito, motivo, count(*) AS n FROM visite WHERE esito IN ('annullata', 'interrotta', 'non_eseguita') GROUP BY esito, motivo
    ) m) AS motivi
FROM ricevute CROSS JOIN domanda d CROSS JOIN appuntamenti a CROSS JOIN continuita k
"""  # noqa: S608 (solo frammenti costanti; ogni valore e un parametro)
)
_TOTALE = {"annullata": "annullate", "interrotta": "interrotte", "non_eseguita": "non_eseguite"}


def confini(giorno: date, fuso: str) -> datetime:
    """Mezzanotte locale della sede, come istante."""
    return datetime.combine(giorno, time.min, ZoneInfo(fuso)).astimezone(UTC)


class ServizioStatistiche:
    tempo_massimo_ms, attesa_massima_s = TEMPO_MASSIMO_MS, ATTESA_MASSIMA_S

    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio
        self._insieme = asyncio.Semaphore(INSIEME)
        self._per_azienda: dict[uuid.UUID, asyncio.Lock] = {}

    @asynccontextmanager
    async def _posto(self, tenant: uuid.UUID) -> AsyncIterator[None]:
        """Un posto per leggere. Prima quello dell'azienda: chi ne chiede tante non toglie il posto alle altre."""
        azienda = self._per_azienda.setdefault(tenant, asyncio.Lock())
        presi: list[asyncio.Lock | asyncio.Semaphore] = []
        try:
            try:
                async with asyncio.timeout(self.attesa_massima_s):
                    for freno in (azienda, self._insieme):
                        await freno.acquire()
                        presi.append(freno)
            except TimeoutError as exc:
                raise LettureInCoda(M_OCCUPATE) from exc
            yield
        finally:
            for freno in presi:
                freno.release()

    async def _direzione(
        self, conn: AsyncConnection, sessione: Sessione
    ) -> tuple[identita.Attore, frozenset[uuid.UUID]]:
        """Direzione riletta dal database, con le sedi del suo mandato. A e O non arrivano a leggere una riga."""
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        if attore.ruolo != identita.DIREZIONE:
            raise account.NonConsentito("ruolo_non_consentito", oggetto=CH_STATISTICHE)
        sedi = frozenset(s for s in attore.site_ids if permessi.consentito(attore, CH_STATISTICHE, s))
        if not sedi:
            raise account.NonConsentito("permesso_negato", oggetto=CH_STATISTICHE)
        return attore, sedi

    async def verifica_direzione(self, sessione: Sessione) -> None:
        """Dipendenza della rotta: chi non e Direzione riceve 403 registrato anche con un corpo malformato."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_CONSULTA, "azienda"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await self._direzione(conn, sessione)

    async def definizioni(self, sessione: Sessione) -> RepRegistro:
        async with (
            account.registra_negazioni(self.registro, sessione, A_CONSULTA, "azienda"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, sedi = await self._direzione(conn, sessione)
            righe = (await conn.execute(_SEDI, {"t": attore.tenant_id, "sedi": sorted(sedi)})).all()
            return RepRegistro(
                version=indicatori.VERSIONE,
                max_days=GIORNI_MASSIMI,
                sites=[RepSede(id=r[0], name=r[1]) for r in righe],
                items=indicatori.definizioni(),
            )

    async def interroga(self, sessione: Sessione, domanda: RepDomanda) -> RepEsito:
        try:
            async with (
                self._posto(sessione.tenant_id),
                account.registra_negazioni(self.registro, sessione, A_CONSULTA, "azienda"),
                contesto.transazione_async(self.engine, sessione) as conn,
            ):
                return await self._interroga(conn, sessione, domanda)
        except AttesaConnessione as exc:  # nessuna connessione libera: non e un errore del calcolo
            raise LettureInCoda(M_OCCUPATE) from exc
        except DBAPIError as exc:
            if getattr(exc.orig, "sqlstate", None) == _ANNULLATA_PER_TEMPO:
                raise LetturaTroppoLenta(M_LENTA) from exc
            raise

    async def _interroga(self, conn: AsyncConnection, sessione: Sessione, domanda: RepDomanda) -> RepEsito:
        # solo per questa transazione; la compilazione JIT qui costa piu della lettura
        await conn.execute(text(f"SET LOCAL statement_timeout = {int(self.tempo_massimo_ms)}"))
        await conn.execute(text("SET LOCAL jit = off"))
        attore, mandato = await self._direzione(conn, sessione)
        da, a, f = domanda.period_start, domanda.period_end, domanda.filters
        if not da < a:
            raise account.RichiestaNonValida("periodo_non_valido", campo="period_end")
        if (a - da).days > GIORNI_MASSIMI:
            raise account.RichiestaNonValida("periodo_troppo_ampio", campo="period_end")
        chieste = set(domanda.metrics or (*indicatori.REGISTRO, *indicatori.ELENCHI))
        if not chieste <= {*indicatori.REGISTRO, *indicatori.ELENCHI}:
            raise account.RichiestaNonValida("indicatore_sconosciuto", campo="metrics")
        scelte = mandato if domanda.site_ids is None else frozenset(domanda.site_ids)
        if not scelte <= mandato:
            raise account.NonTrovato(M_SEDE, None, None, CH_STATISTICHE)
        sedi = (await conn.execute(_SEDI, {"t": attore.tenant_id, "sedi": sorted(scelte)})).all()
        if f.service_id is not None:
            cerca = {"t": attore.tenant_id, "i": f.service_id}
            if (await conn.execute(_PRESTAZIONE, cerca)).first() is None:
                raise account.NonTrovato(M_PRESTAZIONE, None, None, CH_STATISTICHE)
        ora = self.orologio()
        inizi = [confini(da, r[2]) for r in sedi]
        fini = [confini(a, r[2]) for r in sedi]
        parametri = {"t": attore.tenant_id, "sedi": [s[0] for s in sedi], "da": inizi, "a": fini, "fusi": [s[2] for s in sedi], "g0": da, "g1": a}  # fmt: skip
        misure: list[indicatori.RepMisura] = []
        motivi = qualifiche = prestazioni = mancanti = None
        scelti = {"prestazione": f.service_id, "tipo": f.kind, "priorita": f.priority}
        filtrato = any(v is not None for v in scelti.values())
        if chieste - indicatori.RISORSE - indicatori.ECONOMIA:
            r = (await conn.execute(_CONTA, {**parametri, **scelti})).one()._mapping
            # «urgente» non toglie niente agli indicatori sulle urgenze: solo «ordinaria» li rende senza senso
            attivi: frozenset[indicatori.Filtro] = frozenset(
                k for k in indicatori.TUTTI if getattr(f, k) not in (None, "urgente")
            )
            conti: dict[str, Any] = {k: v for k, v in r.items() if k != "motivi"}
            misure += indicatori.calcola(conti, attivi)
            if indicatori.MOTIVI in chieste:
                motivi = [
                    RepMotivo(outcome=e, reason_code=m, count=n, share=100 * n / conti[_TOTALE[e]])
                    for e, m, n in r["motivi"]
                ]
        if chieste & indicatori.RISORSE:
            # turni, mezzi e giri non hanno una prestazione o una priorita: con un filtro non si legge niente
            u = (
                None
                if filtrato
                else (await conn.execute(statistiche_risorse.CONTA, parametri)).one()._mapping
            )
            misure += indicatori.calcola_risorse(u)  # type: ignore[arg-type]
            if u is not None and indicatori.QUALIFICHE in chieste:
                qualifiche = indicatori.qualifiche(u["qualifiche"])
        if chieste & indicatori.ECONOMIA:
            e = (await conn.execute(statistiche_economia.CONTA, {**parametri, **scelti, "filtrato": filtrato})).one()._mapping  # fmt: skip
            misure += indicatori.calcola_economia(e, filtrato)  # type: ignore[arg-type]
            mancanti = [indicatori.RepTariffaMancante(kind=k, name=nome) for k, nome in e["mancanti"]]
            if indicatori.PRESTAZIONI in chieste:
                prestazioni = indicatori.prestazioni(e["prestazioni"])
        return RepEsito(
            period_start=da,
            period_end=a,
            period_state="concluso" if max(fini) <= ora else "futuro" if min(inizi) > ora else "in_corso",
            sites=[RepSede(id=s[0], name=s[1]) for s in sedi],
            filters=f,
            data_as_of=ora,
            metric_version=indicatori.VERSIONE,
            results=[m for m in misure if m.metric_key in chieste],
            reasons=motivi,
            qualifications=qualifiche,
            services=prestazioni,
            missing_rates=mancanti,
        )
