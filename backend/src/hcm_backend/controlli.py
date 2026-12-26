"""Controlli programmati della pianificazione (W-HUB-034; REQ-HUB-034, CA-HUB-034-01; HCM-08 `S/planning/checks`; DEC-139; DoR
M07 §9).

Due volte per ogni giorno di lavoro, con l'hub chiuso: il giorno prima (`plan_check_d1_time`, 16:00) e la mattina
(`plan_check_prestart_time`, 07:00), nell'ora della sede. Il tick che accoda i riesami accoda anche questi
(`riesame_job.programma_azienda`): un job per sede, giorno e tipo, quindi una volta sola anche con due worker o dopo un
riavvio; un controllo in ritardo si recupera finche il giorno a cui serve non e finito.

Il controllo rilegge le visite confermate del giorno non ancora finite, aggiorna fattibilita e conflitti (gli alert), cerca gli
scenari per quelle da sistemare e conta le occorrenze ancora da pianificare. Le proposte restano salvate: NESSUNA visita
confermata cambia (la conferma e sempre di una persona).

Lo stesso controllo si chiede a mano (`POST S/planning/checks`): se dall'ultimo dello stesso giorno non e cambiato niente si
risponde con quello, senza rifarlo.
"""

# ruff: noqa: E501, S608 (SQL; i frammenti sono costanti)
from __future__ import annotations

import asyncio
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    ambito,
    audit,
    conferma,
    contesto,
    esecuzione,
    jobs,
    parametri,
    permessi,
    pianificazione,
    rivalutazione,
    scenari_servizio,
    sedi,
    turni,
)
from hcm_backend.orari_reali import FINE_VISITA
from hcm_backend.pianificazione import CH_SLOT, Verifica

TIPO = "pianificazione.controllo"
A_CONTROLLA = "pianificazione.controllo_crea"
A_ELENCO = "pianificazione.controllo_elenco"
M_GIORNO = "giorno_non_valido"
TIPI: tuple[str, ...] = ("giorno_prima", "pre_avvio", "manuale")
Programmato = Literal["giorno_prima", "pre_avvio"]
TipoControllo = Literal["giorno_prima", "pre_avvio", "manuale"]
PARAMETRI: dict[Programmato, str] = {
    "giorno_prima": "plan_check_d1_time",
    "pre_avvio": "plan_check_prestart_time",
}
GRUPPO = 50
GIORNI_AVANTI = 62
ELENCO_MASSIMO = 20
TENTATIVI = 5
ATTESA_S = 60.0
_IDS = ARRAY(PGUUID(as_uuid=True))


# --- Regola pura -------------------------------------------------------------------------------------------------------


def dovuti(adesso: datetime, fuso: str, orari: dict[Programmato, time]) -> list[tuple[Programmato, date]]:
    """I controlli gia dovuti adesso: per domani dopo l'orario del giorno prima, per oggi dopo quello del mattino. Prima del
    mattino si recupera quello del giorno prima; dopo lo sostituisce quello del mattino, che guarda le stesse visite."""
    locale = adesso.astimezone(ZoneInfo(fuso))
    oggi, ora = locale.date(), locale.time()
    esito: list[tuple[Programmato, date]] = []
    if ora >= orari["pre_avvio"]:
        esito.append(("pre_avvio", oggi))
    else:  # quello di ieri per oggi, se ieri non si e fatto
        esito.append(("giorno_prima", oggi))
    if ora >= orari["giorno_prima"]:
        esito.append(("giorno_prima", oggi + timedelta(days=1)))
    return esito


def chiave(sede: uuid.UUID, giorno: date, tipo: Programmato) -> str:
    return f"controllo:{sede}:{giorno.isoformat()}:{tipo}"


def leggi_chiave(valore: str) -> tuple[uuid.UUID, date, Programmato]:
    prefisso, sede, giorno, tipo = valore.split(":")
    if prefisso != "controllo" or tipo not in PARAMETRI:
        raise ValueError("chiave di controllo malformata")
    return uuid.UUID(sede), date.fromisoformat(giorno), tipo


# --- Modelli -----------------------------------------------------------------------------------------------------------


class ConRichiesta(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_date: date


class ConControllo(BaseModel):
    """`scenario_search_id`: la ricerca che propone come sistemare le visite (`GET S/planning/scenario-searches/{id}`)."""

    id: uuid.UUID
    service_date: date
    kind: TipoControllo
    started_at: datetime
    visits_checked: int
    visits_to_fix: int
    pending_occurrences: int
    scenario_search_id: uuid.UUID | None


class ConEsito(ConControllo):
    """`repeated`: dall'ultimo controllo di quel giorno non e cambiato niente, e quello."""

    repeated: bool


class ConElenco(BaseModel):
    items: list[ConControllo]


# --- SQL -----------------------------------------------------------------------------------------------------------------

_COLONNE = "id, service_date, kind, started_at, visits_checked, visits_to_fix, pending_occurrences, run_id"
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_REVISIONE = text("SELECT revision FROM planning_review_request WHERE tenant_id = :t AND site_id = :s")
# le visite gia finite non si ricontrollano
_VISITE = text(
    "SELECT v.id FROM visit v JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "JOIN route_stop f ON f.tenant_id = v.tenant_id AND f.visit_schedule_revision_id = v.current_schedule_revision_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.lifecycle_state = 'confermata' "
    "AND g.agreed_start >= :da AND g.agreed_start < :a "
    f"AND {FINE_VISITA} > :ora AND {esecuzione.NON_CHIUSA_SQL} "
    "GROUP BY v.id ORDER BY min(g.agreed_start), v.id"
)
_CONFERMATE = text(
    "SELECT id FROM visit WHERE tenant_id = :t AND site_id = :s AND lifecycle_state = 'confermata' AND id = ANY(:ids) "
    "ORDER BY id"
).bindparams(bindparam("ids", type_=_IDS))
_DA_SISTEMARE = text(
    "SELECT v.id FROM visit v JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "JOIN visit_feasibility_current f ON f.tenant_id = v.tenant_id AND f.visit_id = v.id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = ANY(:ids) AND v.lifecycle_state = 'confermata' "
    "AND f.evaluation_state <> 'fattibile' ORDER BY g.agreed_start, v.id"
).bindparams(bindparam("ids", type_=_IDS))
_PENDENTI = text(
    "SELECT count(*) FROM occurrence o JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    "WHERE o.tenant_id = :t AND o.site_id = :s AND o.planning_state IN ('da_pianificare', 'non_pianificabile') "
    "AND q.state IN ('da_pianificare', 'parzialmente_pianificata') AND o.window_start < :a AND o.window_end > :da"
)
_CORSA_DEL_JOB = text(
    "SELECT id FROM optimization_run WHERE tenant_id = :t AND site_id = :s AND source_job_id = :j ORDER BY created_at LIMIT 1"
)
_SCRIVI = text(
    "INSERT INTO planning_check (id, tenant_id, site_id, service_date, kind, observed_revision, visits_checked, visits_to_fix, "
    "pending_occurrences, run_id, source_job_id, requested_by, started_at) VALUES (:id, :t, :s, :g, :k, :rev, :n, :m, :p, :run, "
    f":job, :by, :ora) RETURNING {_COLONNE}"
)
_FATTO = text(
    f"SELECT {_COLONNE} FROM planning_check WHERE tenant_id = :t AND site_id = :s AND service_date = :g AND kind = :k"
)
# l'ultimo dello stesso giorno, se da allora non sono cambiati disponibilita, visite, occorrenze ne orari previsti e i suoi
# scenari si possono ancora confermare
_EQUIVALENTE = text(
    f"SELECT {_COLONNE} FROM planning_check c WHERE c.tenant_id = :t AND c.site_id = :s AND c.service_date = :g "
    "AND c.id = (SELECT x.id FROM planning_check x WHERE x.tenant_id = c.tenant_id AND x.site_id = c.site_id "
    "AND x.service_date = c.service_date ORDER BY x.created_at DESC, x.id LIMIT 1) AND c.observed_revision = :rev "
    "AND NOT EXISTS (SELECT 1 FROM schedule_revision r WHERE r.tenant_id = c.tenant_id AND r.site_id = c.site_id "
    "AND r.approved_at > c.created_at) "
    "AND NOT EXISTS (SELECT 1 FROM visit_eta e WHERE e.tenant_id = c.tenant_id AND e.site_id = c.site_id "
    "AND e.updated_at > c.created_at) "
    # una visita da sistemare che intanto si e chiusa sul posto: il risultato di prima non vale piu
    "AND NOT EXISTS (SELECT 1 FROM visit_execution y WHERE y.tenant_id = c.tenant_id AND y.site_id = c.site_id "
    "AND y.closed_at IS NOT NULL AND y.updated_at > c.created_at) "
    "AND (SELECT count(*) FROM visit v JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "JOIN visit_feasibility_current f ON f.tenant_id = v.tenant_id AND f.visit_id = v.id WHERE v.tenant_id = c.tenant_id "
    "AND v.site_id = c.site_id AND v.lifecycle_state = 'confermata' AND g.agreed_start >= :da AND g.agreed_start < :a "
    f"AND f.evaluation_state <> 'fattibile' AND {esecuzione.NON_CHIUSA_SQL}) = c.visits_to_fix AND c.pending_occurrences = :pend "
    "AND (c.run_id IS NULL OR NOT EXISTS (SELECT 1 FROM planning_proposal p WHERE p.tenant_id = c.tenant_id "
    "AND p.run_id = c.run_id AND p.expires_at < :ora))"
)
_ELENCO = text(
    f"SELECT {_COLONNE} FROM planning_check WHERE tenant_id = :t AND site_id = :s "
    "AND (CAST(:g AS date) IS NULL OR service_date = CAST(:g AS date)) ORDER BY created_at DESC, id LIMIT :n"
)
_CHIAVE = text("SELECT chiave_dedup FROM tec_job WHERE tenant_id = :t AND id = :i")


def _pubblico(r: Any) -> ConControllo:
    return ConControllo(
        id=r[0], service_date=r[1], kind=r[2], started_at=r[3], visits_checked=r[4], visits_to_fix=r[5],
        pending_occurrences=r[6], scenario_search_id=r[7],
    )  # fmt: skip


@dataclass(frozen=True)
class _Verificate:
    revisione: int
    visite: int
    da_sistemare: list[uuid.UUID]
    pendenti: int


# --- Accodamento ---------------------------------------------------------------------------------------------------------


async def da_accodare(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, adesso: datetime
) -> list[str]:
    """Le chiavi dei controlli dovuti e non ancora fatti."""
    fuso = str((await conn.execute(_FUSO, {"t": tenant, "s": sede})).scalar_one())
    orari = {
        tipo: time.fromisoformat(str(await parametri.valore_di_sede(conn, tenant, sede, p)))
        for tipo, p in PARAMETRI.items()
    }
    return [
        chiave(sede, giorno, tipo)
        for tipo, giorno in dovuti(adesso, fuso, orari)
        if (await conn.execute(_FATTO, {"t": tenant, "s": sede, "g": giorno, "k": tipo})).first() is None
    ]


# --- Esecuzione ------------------------------------------------------------------------------------------------------------


class ServizioControlli:
    def __init__(self, scenari: scenari_servizio.ServizioScenari) -> None:
        self.scenari = scenari
        self.engine, self.registro, self.orologio = scenari.engine, scenari.registro, scenari.orologio

    async def _confini(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, giorno: date
    ) -> tuple[datetime, datetime]:
        fuso = str((await conn.execute(_FUSO, {"t": t, "s": s})).scalar_one())
        return turni.confini_giorno(giorno, ZoneInfo(fuso))

    async def _verifica(
        self, t: uuid.UUID, s: uuid.UUID, giorno: date, adesso: datetime, rif: uuid.UUID, by: uuid.UUID | None
    ) -> _Verificate:
        """Aggiorna fattibilita e conflitti delle visite del giorno, a gruppi."""
        async with contesto.transazione_async(self.engine, t) as conn:
            revisione = int((await conn.execute(_REVISIONE, {"t": t, "s": s})).scalar_one_or_none() or 0)
            da, a = await self._confini(conn, t, s, giorno)
            valori = {"t": t, "s": s, "da": da, "a": a}
            ids = list((await conn.execute(_VISITE, {**valori, "ora": adesso})).scalars())
            pendenti = int((await conn.execute(_PENDENTI, valori)).scalar_one())
        for i in range(0, len(ids), GRUPPO):
            await self._rivaluta(t, s, ids[i : i + GRUPPO], rif, by)
        async with contesto.transazione_async(self.engine, t) as conn:
            storte = list((await conn.execute(_DA_SISTEMARE, {"t": t, "s": s, "ids": ids})).scalars())
        return _Verificate(revisione, len(ids), storte, pendenti)

    async def _rivaluta(
        self, t: uuid.UUID, s: uuid.UUID, gruppo: Sequence[uuid.UUID], rif: uuid.UUID, by: uuid.UUID | None
    ) -> None:
        async def tentativo() -> None:
            async with contesto.transazione_async(self.engine, t) as conn:
                righe = await conn.execute(_CONFERMATE, {"t": t, "s": s, "ids": list(gruppo)})
                await rivalutazione.applica(conn, t, s, list(righe.scalars()), "controllo", rif, by)

        await self.scenari.base.stime.con_stime(t, s, lambda: ambito.ripeti_su_stallo(tentativo))

    async def esegui_job(
        self, t: uuid.UUID, s: uuid.UUID, giorno: date, tipo: Programmato, job: uuid.UUID
    ) -> ConControllo | None:
        """Un controllo programmato. None: gia fatto, o il giorno e finito mentre il job aspettava."""
        adesso = self.orologio()
        async with contesto.transazione_async(self.engine, t) as conn:
            if (await conn.execute(_FATTO, {"t": t, "s": s, "g": giorno, "k": tipo})).first() is not None:
                return None
            _, fine = await self._confini(conn, t, s, giorno)
            # da un tentativo precedente di questo job
            corsa = (await conn.execute(_CORSA_DEL_JOB, {"t": t, "s": s, "j": job})).scalar_one_or_none()
        if fine <= adesso:
            return None
        x = await self._verifica(t, s, giorno, adesso, job, None)
        if corsa is None and x.da_sistemare:
            trovata = await self.scenari.cerca_per_job(
                t, s, x.da_sistemare[: scenari_servizio.VISITE_MASSIME], job, fine
            )
            corsa = trovata.id if trovata is not None else None
        async with contesto.transazione_async(self.engine, t) as conn:
            riga = await conn.execute(
                _SCRIVI, self._valori(t, s, giorno, tipo, x, corsa, adesso) | {"job": job, "by": None}
            )
            return _pubblico(riga.one())

    @staticmethod
    def _valori(
        t: uuid.UUID, s: uuid.UUID, giorno: date, tipo: str, x: _Verificate, corsa: uuid.UUID | None, adesso: datetime
    ) -> dict[str, Any]:  # fmt: skip
        return {
            "id": uuid.uuid4(), "t": t, "s": s, "g": giorno, "k": tipo, "rev": x.revisione, "n": x.visite,
            "m": len(x.da_sistemare), "p": x.pendenti, "run": corsa, "ora": adesso,
        }  # fmt: skip

    async def controlla(self, sede: sedi.SedeAttiva, dati: ConRichiesta, verifica: Verifica) -> ConEsito:
        """`POST S/planning/checks`: subito, per un giorno da oggi in poi."""
        t, s, giorno = sede.sessione.tenant_id, sede.site_id, dati.service_date
        adesso = self.orologio()
        async with self.scenari.base.scrittura(sede.sessione, A_CONTROLLA) as conn:
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH_SLOT, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_SLOT)
            fuso = str((await conn.execute(_FUSO, {"t": t, "s": s})).scalar_one())
            oggi = adesso.astimezone(ZoneInfo(fuso)).date()
            if not oggi <= giorno <= oggi + timedelta(days=GIORNI_AVANTI):
                raise account.RichiestaNonValida(M_GIORNO, None, {s}, CH_SLOT, "service_date")
            da, a = await self._confini(conn, t, s, giorno)
            valori = {"t": t, "s": s, "da": da, "a": a}
            revisione = int((await conn.execute(_REVISIONE, {"t": t, "s": s})).scalar_one_or_none() or 0)
            pendenti = (await conn.execute(_PENDENTI, valori)).scalar_one()
            uguale = (
                await conn.execute(
                    _EQUIVALENTE, {**valori, "g": giorno, "rev": revisione, "pend": pendenti, "ora": adesso}
                )
            ).one_or_none()
            if uguale is not None:
                return ConEsito(**_pubblico(uguale).model_dump(), repeated=True)
        x = await self._verifica(t, s, giorno, adesso, attore.account_id, attore.account_id)
        corsa: uuid.UUID | None = None
        if x.da_sistemare:
            richiesta = scenari_servizio.SceRicercaIn(
                visit_ids=x.da_sistemare[: scenari_servizio.VISITE_MASSIME]
            )
            try:
                corsa = (await self.scenari.cerca(sede, richiesta, verifica)).id
            except (scenari_servizio.NienteDaSistemare, account.NonTrovato):
                pass  # sistemate o annullate da qualcun altro nel frattempo
        async with self.scenari.base.scrittura(sede.sessione, A_CONTROLLA) as conn:
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH_SLOT, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_SLOT)
            riga = await conn.execute(
                _SCRIVI,
                self._valori(t, s, giorno, "manuale", x, corsa, adesso)
                | {"job": None, "by": attore.account_id},
            )
            esito = _pubblico(riga.one())
            evento = account.evento_audit(
                attore, A_CONTROLLA, "consentito", esito.id, [s], "", oggetto=CH_SLOT, tipo="planning_check"
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
        return ConEsito(**esito.model_dump(), repeated=False)

    async def elenco(self, sede: sedi.SedeAttiva, giorno: date | None, verifica: Verifica) -> ConElenco:
        t, s = sede.sessione.tenant_id, sede.site_id
        async with self.scenari.base.scrittura(sede.sessione, A_ELENCO) as conn:
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH_SLOT, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_SLOT)
            righe = await conn.execute(_ELENCO, {"t": t, "s": s, "g": giorno, "n": ELENCO_MASSIMO})
            return ConElenco(items=[_pubblico(r) for r in righe])


def _ora() -> datetime:
    return datetime.now(UTC)


async def _esegui(dsn: str, lavoro: jobs.Lavoro, sede: uuid.UUID) -> dict[str, Any]:
    from hcm_backend.riesame_job import JobNonValido, motore

    engine = motore(dsn)
    t = lavoro.tenant_id
    try:
        base = pianificazione.ServizioPianificazione(engine, audit.RegistroAuditDb(engine), _ora)
        servizio = ServizioControlli(scenari_servizio.ServizioScenari(conferma.ServizioConferma(base)))
        async with contesto.transazione_async(engine, t) as conn:
            valore = str((await conn.execute(_CHIAVE, {"t": t, "i": lavoro.job_id})).scalar_one())
        della_chiave, giorno, tipo = leggi_chiave(valore)
        if della_chiave != sede:
            raise JobNonValido("la sede non e quella del job")
        x = await servizio.esegui_job(t, sede, giorno, tipo, lavoro.job_id)
    finally:
        await engine.dispose()
    if x is None:
        return {"superato": 1}
    return {
        "superato": 0,
        "visite": x.visits_checked,
        "da_sistemare": x.visits_to_fix,
        "pendenti": x.pending_occurrences,
    }


@jobs.registra(TIPO)
def handler(par: dict[str, Any]) -> dict[str, Any]:
    """Azienda dalla presa del job (RLS), giorno e tipo dalla chiave: mai dai parametri."""
    from hcm_backend.riesame_job import JobNonValido

    lavoro = jobs.lavoro_corrente()
    try:
        sede = uuid.UUID(str(par["sede"]))
    except (KeyError, ValueError):
        raise JobNonValido("sede mancante o malformata") from None
    try:
        return asyncio.run(_esegui(jobs.dsn_worker(), lavoro, sede))
    except (jobs.ErroreTransitorio, JobNonValido):
        raise
    except Exception as exc:  # il testo dell'errore non arriva in `tec_job` (L12)
        raise jobs.ErroreTransitorio(exc.__class__.__name__, ATTESA_S) from None
