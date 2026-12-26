"""Ritardo di una visita e nuovi orari previsti del giro (W-OPT-014; CA-OPT-014-01; HCM-08 `S/visits/{id}/delays`; DEC-138; DoR
M07 §9).

Chi segue il giro dall'ufficio dice quando la visita comincia e quando finira. Da li si ricalcolano gli orari previsti delle
visite dopo, senza motore, con la stessa regola delle registrazioni sul posto (`previsioni.py`). Di una visita gia cominciata si
dice solo quando finira, anche prima del previsto: l'inizio vero e quello registrato (REQ-HUB-020, DEC-155).

Con un rischio per il turno, o un ritardo oltre `delay_tolerance_minutes`, si cercano subito gli scenari di quel giro
(`scenari_servizio.py`); sotto la soglia c'e solo la segnalazione. L'orario concordato col paziente non cambia mai da solo. Una
segnalazione che non cambia nessun orario previsto non si registra di nuovo e non rilancia nessuna ricerca.

L'orario previsto cita la revisione della visita: vale finche la visita resta com'e, anche se il giro si
riscrive (`percorso.scrivi_resto`); non vale piu quando la visita stessa si sposta.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text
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
    previsioni,
    rivalutazione,
    scenari_servizio,
    sedi,
    slot,
    viaggi,
)
from hcm_backend.pianificazione import Verifica
from hcm_backend.previsioni import (
    ESITI,
    PARAMETRO,
    EsitoRitardo,
    Parola,
    Previsto,
    dai_fatti,
    peggiore,
    regola,
    serve_uno_scenario,
)
from hcm_backend.scenari_servizio import CH_CONFERMA

A_REGISTRA = "visite.ritardo_registra"
M_ISTANTE = "istante_non_valido"
M_DUPLICATO = "evento_duplicato"
MOTIVI: tuple[str, ...] = ("traffico", "prestazione_prolungata", "paziente_non_pronto", "imprevisto", "altro")
MotivoRitardo = Literal["traffico", "prestazione_prolungata", "paziente_non_pronto", "imprevisto", "altro"]
SCARTO_MASSIMO = timedelta(hours=12)


class EventoDuplicato(account.ConflittoRisorsa):
    voce = (M_DUPLICATO, "Lo stesso invio e gia stato registrato con dati diversi")


# --- Modelli ---------------------------------------------------------------------------------------------------------


class NuovoRitardo(BaseModel):
    """`expected_start`: quando la visita comincia; si puo lasciare vuoto solo se la squadra ha gia registrato l'inizio, che vale in
    ogni caso. `expected_end`: quando finira. Con gli orari di prima si dice che il ritardo e rientrato."""

    model_config = ConfigDict(extra="forbid")

    expected_start: AwareDatetime | None = None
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
_SEGNALAZIONE = text(
    "INSERT INTO visit_delay_report (id, tenant_id, site_id, visit_id, schedule_revision_id, expected_start, expected_end, "
    "reason_code, outcome, client_event_id, recorded_by) VALUES (:id, :t, :s, :v, :rev, :da, :a, :motivo, :esito, :cid, :by)"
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
        blocco = (await conn.execute(previsioni.BLOCCO, {"t": t, "s": s, "v": visita})).scalar_one_or_none()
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
        if (
            await conn.execute(previsioni.BLOCCO, {"t": t, "s": s, "v": visita})
        ).scalar_one_or_none() != blocco:
            raise modifiche.VisitaNonModificabile("visita_non_modificabile", visita, {s}, CH_CONFERMA)
        g = await self._giro(conn, t, s, blocco)
        f = next(x for x in g.fermate if x.visita == visita)
        fatti = await previsioni.fatti_di(conn, t, [x.visita for x in g.fermate])
        mio = fatti.get(visita)
        iniziata = mio.iniziata if mio is not None else None
        gia = (await conn.execute(_PER_CLIENTE, {"t": t, "cid": dati.client_event_id})).one_or_none()
        if gia is not None:
            # l'inizio registrato dalla squadra dopo il primo invio non fa di una ripetizione un invio diverso
            uguale = (gia[0], gia[1], gia[3], gia[4]) == (s, visita, dati.expected_end, dati.reason)
            if not uguale or (dati.expected_start not in (None, gia[2]) and gia[2] != iniziata):
                raise EventoDuplicato(M_DUPLICATO, visita, {s}, CH_CONFERMA)
        da = iniziata or dati.expected_start
        if da is None:
            raise account.RichiestaNonValida(M_ISTANTE, visita, {s}, CH_CONFERMA, "expected_start")
        chiesti = (da, dati.expected_end)
        if gia is None and (
            not chiesti[0] < chiesti[1]
            or (iniziata is None and not f.inizio <= chiesti[0] <= f.inizio + SCARTO_MASSIMO)
            or chiesti[1] > f.fine + SCARTO_MASSIMO
        ):
            raise account.RichiestaNonValida(M_ISTANTE, visita, {s}, CH_CONFERMA, "expected_end")
        risorse = await caricamento.carica_risorse(
            conn, t, s, g.partenza - timedelta(days=1), g.rientro + timedelta(days=1)
        )
        if gia is None and f.esecuzione in esecuzione.CHIUSE:
            raise modifiche.VisitaNonModificabile("visita_non_modificabile", visita, {s}, CH_CONFERMA)
        # cio che l'ufficio ha gia detto delle altre visite resta (DEC-153 p.5)
        parole, segnalazioni = await previsioni.parole_di(
            conn, t, [x.visita for x in g.fermate if x.visita is not None]
        )
        # una conferma dell'orario gia calcolato vale: da adesso lo dice l'ufficio, e i ricalcoli non lo cambiano
        detto = parole.get(visita) != Parola(*chiesti) and chiesti != (f.inizio, f.fine)
        segnalazioni.pop(visita, None)
        parole[visita] = Parola(*chiesti)
        previsti = dai_fatti(g, fatti, parole, slot.senza_giri(risorse, {g.id}, ritardi=True), visita)
        viaggi.esigi_completi()
        previsti = [p for p in previsti if not p.chiusa]  # di quelle gia chiuse non si prevede piu niente
        tolleranza = int(await parametri.valore_di_sede(conn, t, s, PARAMETRO))
        serve = serve_uno_scenario(previsti, tolleranza)
        nuovi, _ = await previsioni.novita(conn, t, g, previsti, tolleranza)
        if detto and visita not in {p.visita for p in nuovi}:
            nuovi += [p for p in previsti if p.visita == visita]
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
        await previsioni.scrivi(
            conn, t, s, nuovi, {p.visita: segnalazioni.get(p.visita, rapporto) for p in nuovi}
        )
        ids = sorted((p.visita for p in previsti), key=str)
        await rivalutazione.applica(conn, t, s, ids, "ritardo", rapporto, attore.account_id)
        evento = account.evento_audit(
            attore, A_REGISTRA, "consentito", visita, [s], "", oggetto=CH_CONFERMA, tipo="visita"
        )
        if evento is not None:
            await self.registro.registra(evento, conn)
        return esito, [
            p.visita for p in previsti if not p.cominciata and p.stato != "assorbito"
        ] if serve else []

    @staticmethod
    async def _giro(conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, blocco: uuid.UUID) -> giri.GiroAttivo:
        trovati = await caricamento.carica_giri(conn, t, s, ids=[blocco])
        if not trovati:
            raise modifiche.VisitaNonModificabile("visita_non_modificabile", None, {s}, CH_CONFERMA)
        return trovati[0]


__all__ = [
    "ESITI",
    "MOTIVI",
    "EsitoRitardo",
    "MotivoRitardo",
    "NuovoRitardo",
    "Previsto",
    "RitEsito",
    "RitOrario",
    "ServizioRitardi",
    "peggiore",
    "regola",
    "serve_uno_scenario",
]
