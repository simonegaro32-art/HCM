"""Ritardo di una visita e nuovi orari previsti del giro (W-OPT-014; CA-OPT-014-01; HCM-08 `S/visits/{id}/delays`; DEC-138; DoR
M07 §9).

Chi segue il giro dice quando la visita comincia (o e cominciata) e quando finira. Da li si ricalcolano gli orari previsti delle
visite dopo, senza motore: ognuna comincia al suo orario oppure appena la squadra arriva. Ogni visita finisce in uno di tre stati:

- `assorbito`: comincia comunque all'orario previsto dal giro;
- `orario_mancato`: comincia almeno un minuto dopo. La visita diventa «da verificare», con un conflitto aperto;
- `rischio_turno`: finendola, la squadra rientrerebbe oltre il turno o oltre il proprio impegno successivo, o il mezzo oltre il
  suo. La visita diventa «non fattibile».

Con un rischio per il turno, o un ritardo oltre `delay_tolerance_minutes`, si cercano subito gli scenari di quel giro
(`scenari_servizio.py`); sotto la soglia c'e solo la segnalazione. L'orario concordato col paziente non cambia mai da solo. Una
segnalazione che non cambia nessun orario previsto non si registra di nuovo e non rilancia nessuna ricerca.

`regola` e pura. L'orario previsto cita la revisione della visita: vale finche la visita resta com'e, anche se il giro si
riscrive (`percorso.scrivi_resto`); non vale piu quando la visita stessa si sposta.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    ambito,
    caricamento,
    conferma,
    esecuzione,
    giri,
    modifiche,
    osservabilita,
    parametri,
    percorso,
    permessi,
    rivalutazione,
    scenari_servizio,
    sedi,
    slot,
    viaggi,
)
from hcm_backend.pianificazione import Verifica
from hcm_backend.scenari_servizio import CH_CONFERMA

A_REGISTRA = "visite.ritardo_registra"
M_ISTANTE = "istante_non_valido"
M_DUPLICATO = "evento_duplicato"
MOTIVI: tuple[str, ...] = ("traffico", "prestazione_prolungata", "paziente_non_pronto", "imprevisto", "altro")
ESITI: tuple[str, ...] = ("assorbito", "orario_mancato", "rischio_turno")  # dal meno grave
MotivoRitardo = Literal["traffico", "prestazione_prolungata", "paziente_non_pronto", "imprevisto", "altro"]
EsitoRitardo = Literal["assorbito", "orario_mancato", "rischio_turno"]
PARAMETRO = "delay_tolerance_minutes"
RITARDO_MINIMO = timedelta(minutes=1)
SCARTO_MASSIMO = timedelta(hours=12)
_IDS = ARRAY(PGUUID(as_uuid=True))


class EventoDuplicato(account.ConflittoRisorsa):
    voce = (M_DUPLICATO, "Lo stesso invio e gia stato registrato con dati diversi")


# --- Regola pura -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Previsto:
    visita: uuid.UUID
    revisione: uuid.UUID
    inizio: datetime
    fine: datetime
    stato: EsitoRitardo
    ritardo: timedelta  # sull'orario previsto dal giro


def _limite(risorse: slot.Risorse, g: giri.GiroAttivo) -> datetime | None:
    """Entro quando squadra e mezzo devono essere in sede: la fine dei turni e il primo impegno dopo il giro. None: non si sa."""
    limiti: list[datetime] = []
    for o in risorse.operatori:
        if o.id not in g.equipaggio:
            continue
        limiti += [max(x.fine for x in lavoro)] if (lavoro := [x for x in o.segmenti if x.tipo == "lavoro" and x.inizio < g.rientro]) else []  # fmt: skip
        limiti += [a for a, _ in o.occupazioni if a >= g.rientro]
    for m in risorse.mezzi:
        if m.id == g.veicolo:
            limiti += [a for a, _ in m.dati.occupazioni if a >= g.rientro]
    return min(limiti, default=None)


def regola(
    g: giri.GiroAttivo, visita: uuid.UUID, inizio: datetime, fine: datetime, risorse: slot.Risorse
) -> list[Previsto]:
    """Gli orari previsti della visita segnalata e di quelle dopo. `risorse` senza le occupazioni del giro stesso."""
    n = next(i for i, f in enumerate(g.fermate) if f.visita == visita)
    limite = _limite(risorse, g)
    esito: list[Previsto] = []
    precedente: giri.Fermata | None = None
    for f in g.fermate[n:]:
        if precedente is None:
            da, durata = inizio, int((fine - inizio).total_seconds())
        else:
            da, durata = max(f.inizio, giri.arrivo_a(precedente, f, risorse.sede)), f.durata_s
        ora = giri.Fermata(f.occorrenza, da, durata, f.domicilio)
        rientro = giri.calcola([ora], risorse.sede).rientro
        ritardo = da - f.inizio
        in_ritardo = ora.fine > f.fine
        stato: EsitoRitardo = (
            "rischio_turno"
            if in_ritardo and limite is not None and rientro > limite
            else "orario_mancato"
            if ritardo >= RITARDO_MINIMO
            else "assorbito"
        )
        assert f.visita is not None and f.revisione is not None  # noqa: S101 (fermate di un giro confermato)
        esito.append(Previsto(f.visita, f.revisione, da, ora.fine, stato, ritardo))
        precedente = ora
    return esito


def peggiore(previsti: Collection[Previsto]) -> EsitoRitardo:
    return max((p.stato for p in previsti), key=ESITI.index, default="assorbito")


def serve_uno_scenario(previsti: Collection[Previsto], tolleranza_min: int) -> bool:
    """Solo se il ritardo tocca un turno, un altro impegno o un paziente oltre la tolleranza della sede."""
    soglia = timedelta(minutes=tolleranza_min)
    return any(p.stato == "rischio_turno" or p.ritardo > soglia for p in previsti)


# --- Modelli ---------------------------------------------------------------------------------------------------------


class NuovoRitardo(BaseModel):
    """`expected_start`: quando la visita comincia o e cominciata. `expected_end`: quando finira. Con gli orari di prima
    si dice che il ritardo e rientrato."""

    model_config = ConfigDict(extra="forbid")

    expected_start: AwareDatetime
    expected_end: AwareDatetime
    reason: MotivoRitardo
    client_event_id: uuid.UUID = Field(description="Id generato da chi invia: rende l'invio idempotente")


class RitOrario(BaseModel):
    """`delay_minutes`: sull'orario previsto dal giro, mai negativi."""

    visit_id: uuid.UUID
    expected_start: datetime
    expected_end: datetime
    state: EsitoRitardo
    delay_minutes: int


class RitEsito(BaseModel):
    """`changed` falso: la segnalazione ripete orari gia noti. `reorganization_needed`: il ritardo supera la soglia;
    `scenario_search` e la ricerca fatta subito (nulla se non serve, o se ora non si e potuta fare: la si puo richiedere)."""

    outcome: EsitoRitardo
    changed: bool
    visits: list[RitOrario]
    reorganization_needed: bool
    scenario_search: scenari_servizio.SceRicerca | None = None


# --- SQL -------------------------------------------------------------------------------------------------------------

_PER_CLIENTE = text(
    "SELECT site_id, visit_id, expected_start, expected_end, reason_code FROM visit_delay_report "
    "WHERE tenant_id = :t AND client_event_id = :cid"
)
_BLOCCO = text(
    "SELECT DISTINCT a.route_block_id FROM visit v JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id "
    "AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = :v AND v.lifecycle_state = 'confermata'"
)
_NOTI = text(
    "SELECT visit_id, schedule_revision_id, expected_start, expected_end, state FROM visit_eta "
    "WHERE tenant_id = :t AND visit_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_SEGNALAZIONE = text(
    "INSERT INTO visit_delay_report (id, tenant_id, site_id, visit_id, schedule_revision_id, expected_start, expected_end, "
    "reason_code, outcome, client_event_id, recorded_by) VALUES (:id, :t, :s, :v, :rev, :da, :a, :motivo, :esito, :cid, :by)"
)
_PREVISTO = text(
    "INSERT INTO visit_eta (tenant_id, site_id, visit_id, schedule_revision_id, expected_start, expected_end, state, report_id) "
    "VALUES (:t, :s, :v, :rev, :da, :a, :stato, :rep) ON CONFLICT (tenant_id, visit_id) DO UPDATE SET "
    "schedule_revision_id = EXCLUDED.schedule_revision_id, expected_start = EXCLUDED.expected_start, "
    "expected_end = EXCLUDED.expected_end, state = EXCLUDED.state, report_id = EXCLUDED.report_id"
)


def _orari(previsti: Sequence[Previsto]) -> list[RitOrario]:
    return [
        RitOrario(
            visit_id=p.visita,
            expected_start=p.inizio,
            expected_end=p.fine,
            state=p.stato,
            delay_minutes=max(0, int(p.ritardo.total_seconds() // 60)),
        )
        for p in previsti
    ]


class ServizioRitardi:
    def __init__(self, scenari: scenari_servizio.ServizioScenari) -> None:
        self.scenari = scenari
        self.engine, self.registro, self.orologio = scenari.engine, scenari.registro, scenari.orologio

    async def registra(
        self, sede: sedi.SedeAttiva, visita: uuid.UUID, dati: NuovoRitardo, verifica: Verifica
    ) -> RitEsito:
        """`POST S/visits/{id}/delays`."""
        t, s = sede.sessione.tenant_id, sede.site_id

        async def tentativo() -> tuple[RitEsito, list[uuid.UUID]]:
            async with self.scenari.base.scrittura(sede.sessione, A_REGISTRA) as conn:
                return await self._registra(conn, await verifica(conn), s, visita, dati)

        try:
            esito, da_sistemare = await self.scenari.base.stime.con_stime(
                t, s, lambda: ambito.ripeti_su_stallo(tentativo)
            )
        except ambito.ConflittoConcorrente as exc:
            raise conferma.ConflittoConcorrente("conflitto_concorrente", visita, {s}, CH_CONFERMA) from exc
        if da_sistemare:
            try:
                ricerca = scenari_servizio.SceRicercaIn(
                    visit_ids=da_sistemare[: scenari_servizio.VISITE_MASSIME]
                )
                esito.scenario_search = await self.scenari.cerca(sede, ricerca, verifica)
            except account.ErroreAccount as exc:
                # il ritardo e gia registrato e si vede: la ricerca si puo richiedere
                osservabilita.log().warning("ritardi.scenari_non_cercati", errore=exc.__class__.__name__)
        return esito

    async def _registra(
        self, conn: AsyncConnection, attore: Any, s: uuid.UUID, visita: uuid.UUID, dati: NuovoRitardo
    ) -> tuple[RitEsito, list[uuid.UUID]]:
        t = attore.tenant_id
        if not permessi.consentito(attore, CH_CONFERMA, s):
            raise account.NonConsentito("permesso_negato", None, {s}, CH_CONFERMA)
        blocco = (await conn.execute(_BLOCCO, {"t": t, "s": s, "v": visita})).scalar_one_or_none()
        if blocco is None:  # altra sede, altra azienda, annullata o inesistente: la stessa risposta
            raise account.NonTrovato(modifiche.M_VISITA, None, {s}, CH_CONFERMA)
        prima = await self._giro(conn, t, s, blocco)
        fuso = (await caricamento.carica_sede(conn, t, s)).fuso
        # stesso ordine della conferma: ambito dei giorni del giro, poi le sue visite
        await ambito.blocca(
            conn,
            ambito.chiavi_ambito(t, [(s, g) for g in ambito.giorni_toccati(*prima.intervallo, fuso)]),
        )
        await percorso.blocca_visite(conn, t, {f.visita for f in prima.fermate if f.visita is not None})
        if (await conn.execute(_BLOCCO, {"t": t, "s": s, "v": visita})).scalar_one_or_none() != blocco:
            raise modifiche.VisitaNonModificabile("visita_non_modificabile", visita, {s}, CH_CONFERMA)
        g = await self._giro(conn, t, s, blocco)
        f = next(x for x in g.fermate if x.visita == visita)
        chiesti = (dati.expected_start, dati.expected_end)
        gia = (await conn.execute(_PER_CLIENTE, {"t": t, "cid": dati.client_event_id})).one_or_none()
        if gia is not None and tuple(gia) != (s, visita, *chiesti, dati.reason):
            raise EventoDuplicato(M_DUPLICATO, visita, {s}, CH_CONFERMA)
        if (
            not chiesti[0] < chiesti[1]
            or not f.inizio <= chiesti[0] <= f.inizio + SCARTO_MASSIMO
            or chiesti[1] > f.fine + SCARTO_MASSIMO
        ):
            raise account.RichiestaNonValida(M_ISTANTE, visita, {s}, CH_CONFERMA, "expected_end")
        risorse = await caricamento.carica_risorse(
            conn, t, s, g.partenza - timedelta(days=1), g.rientro + timedelta(days=1)
        )
        if gia is None and f.esecuzione in esecuzione.CHIUSE:
            raise modifiche.VisitaNonModificabile("visita_non_modificabile", visita, {s}, CH_CONFERMA)
        previsti = regola(g, visita, *chiesti, slot.senza_giri(risorse, {g.id}, ritardi=True))
        viaggi.esigi_completi()
        chiuse = {x.visita for x in g.fermate if x.esecuzione in esecuzione.CHIUSE}
        previsti = [
            p for p in previsti if p.visita not in chiuse
        ]  # di quelle gia chiuse non si prevede piu niente
        tolleranza = int(await parametri.valore_di_sede(conn, t, s, PARAMETRO))
        serve = serve_uno_scenario(previsti, tolleranza)
        # finche nessuno segnala niente vale l'orario del giro: ripeterlo non e una novita
        noti = {x.visita: (x.revisione, x.inizio, x.fine, "assorbito") for x in g.fermate}
        for r in await conn.execute(_NOTI, {"t": t, "ids": [p.visita for p in previsti]}):
            if r[1] == noti[r[0]][0]:
                noti[r[0]] = (r[1], r[2], r[3], r[4])
        nuovi = [p for p in previsti if noti[p.visita] != (p.revisione, p.inizio, p.fine, p.stato)]
        esito = RitEsito(
            outcome=peggiore(previsti),
            changed=bool(nuovi) and gia is None,
            visits=_orari(previsti),
            reorganization_needed=serve,
        )
        if not esito.changed:
            return esito, []
        rapporto = uuid.uuid4()
        await conn.execute(
            _SEGNALAZIONE,
            {"id": rapporto, "t": t, "s": s, "v": visita, "rev": f.revisione, "da": chiesti[0], "a": chiesti[1],
             "motivo": dati.reason, "esito": esito.outcome, "cid": dati.client_event_id, "by": attore.account_id},
        )  # fmt: skip
        for p in nuovi:
            await conn.execute(
                _PREVISTO,
                {"t": t, "s": s, "v": p.visita, "rev": p.revisione, "da": p.inizio, "a": p.fine,
                 "stato": p.stato, "rep": rapporto},
            )  # fmt: skip
        ids = sorted((p.visita for p in previsti), key=str)
        await rivalutazione.applica(conn, t, s, ids, "ritardo", rapporto, attore.account_id)
        evento = account.evento_audit(
            attore, A_REGISTRA, "consentito", visita, [s], "", oggetto=CH_CONFERMA, tipo="visita"
        )
        if evento is not None:
            await self.registro.registra(evento, conn)
        return esito, [p.visita for p in previsti if p.stato != "assorbito"] if serve else []

    @staticmethod
    async def _giro(conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, blocco: uuid.UUID) -> giri.GiroAttivo:
        trovati = await caricamento.carica_giri(conn, t, s, ids=[blocco])
        if not trovati:
            raise modifiche.VisitaNonModificabile("visita_non_modificabile", None, {s}, CH_CONFERMA)
        return trovati[0]
