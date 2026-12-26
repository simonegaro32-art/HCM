"""Conflitti operativi via API (W-VIS-001, W-VIS-002, W-VIS-003, W-LIF-003; PER-023, PER-024, PER-028; UI-VIS-11;
HCM-08:189-190; CA-VIS-002-01, CA-VEH-008-01, CA-LIF-003-01; DEC-100, DEC-102; DoR M06 §8.4).

- `GET S/planning/conflicts` (PER-028): elenco della sede, dal piu recente, pagina al piu 100, filtri per stato
  (predefinito `aperto`), causa e visita; `open_count` = conflitti aperti della sede (badge dell'hub).
- `POST S/planning/conflicts/{id}/search-remedies` (PER-023): fino a TRE rimedi verificati col validatore, calcolati
  ora. Nessuna scrittura: sono anteprime, non si salvano; si applicano con la modifica assistita (`modifiche.py`). Meno di tre fattibili = se ne
  mostrano meno; nessuno = lista vuota con i motivi (CA-LIF-003-01).
- `POST S/planning/conflicts/{id}/verify` (PER-024, `If-Match` = versione): verifica amministrativa. Rifiutata con 409
  `conflitto_non_risolto` se la visita, rivalutata ADESSO, e ancora in programma e non fattibile, e per le scadenze, che si chiudono
  solo confermando o annullando. Un conflitto senza visita (uno sforamento) si puo verificare. Non cambia mai la visita.

L'Operatore riceve 403 prima di ogni lettura (guardia di sede); conflitto di un'altra sede o azienda: 404 uniforme.
Solo UUID, codici e istanti: nessun dato personale.
"""

# ruff: noqa: E501, S608 (SQL composto solo da frammenti costanti)
from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import (
    account,
    audit,
    caricamento,
    conflitti,
    contesto,
    identita,
    permessi,
    pianificazione,
    rimedi,
    rivalutazione,
    sedi,
    stime,
    viaggi,
)
from hcm_backend.realtime import Sessione

CH_CALENDARIO = "operativo.calendario.consultare"  # PER-028
CH_SLOT = pianificazione.CH_SLOT  # PER-023
CH_CONFERMA = "operativo.piano.confermare"  # PER-024
A_ELENCO = "conflitti.elenco"
A_RIMEDI = "conflitti.rimedi"
A_VERIFICA = "conflitti.verifica"
TIPO = "operational_conflict"
M_NON_TROVATO = "conflitto_non_disponibile"
LIMITE_PAGINA = 100
Stato = Literal["aperto", "risolto", "verificato"]
Causa = Literal[
    "fuori_turno", "in_pausa", "rientro_oltre_turno", "qualifica_mancante", "veicolo_indisponibile",
    "sovrapposizione", "ricomposizione_fuori_sede", "professionista_assente", "non_sincronizzati",
    "rientro_non_in_sede", "cambio_non_approvato", "non_consentito_fuori_sede", "da_approvare", "guida_mancante",
    "dati_non_disponibili", "fuori_finestra", "blocco_incoerente", "fermo_dopo_conferma",
    "trasferimento_dopo_conferma", "turno_cambiato", "account_sospeso", "oltre_turno", "scadenza_a_rischio",
    "scadenza_superata", "assenza_dopo_conferma", "orario_mancato", "rischio_turno",
]  # fmt: skip


class ConflittoNonRisolto(account.ConflittoRisorsa):
    voce = ("conflitto_non_risolto", "La visita non e ancora fattibile: il conflitto resta aperto")


class ConflittoChiuso(account.ConflittoRisorsa):
    voce = ("conflitto_chiuso", "Il conflitto e gia chiuso")


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------


class OpConflitto(BaseModel):
    id: uuid.UUID
    visit_id: uuid.UUID | None
    occurrence_id: uuid.UUID | None
    request_id: uuid.UUID | None
    operator_id: uuid.UUID | None
    vehicle_id: uuid.UUID | None
    cause_code: Causa
    reason_codes: list[str]
    source_kind: str
    state: Stato
    occurrences: int
    detected_at: datetime
    last_seen_at: datetime
    resolved_at: datetime | None
    resolved_by: uuid.UUID | None
    resolution_code: Literal["rivalutazione", "conferma", "annullamento", "verifica_amministrativa"] | None
    # della visita, se c'e: la conferma resta distinta dalla fattibilita corrente
    feasibility_state: Literal["fattibile", "non_fattibile", "da_verificare"] | None
    agreed_start: datetime | None
    version: int


class OpElencoConflitti(BaseModel):
    items: list[OpConflitto]
    next_cursor: uuid.UUID | None
    open_count: int
    as_of: datetime


class OpRimedio(BaseModel):
    """Anteprima verificata adesso: non salvata; si applica con la modifica assistita."""

    kind: Literal["veicolo", "operatore", "slot"]
    change: pianificazione.PianCambio


class OpRimedi(BaseModel):
    conflict_id: uuid.UUID
    feasibility_state: Literal["fattibile", "non_fattibile", "da_verificare"] | None
    reason_codes: list[str]
    remedies: list[OpRimedio]
    as_of: datetime


# --- SQL ---------------------------------------------------------------------------------------------------------

_BASE = (
    "SELECT c.id, c.visit_id, c.occurrence_id, o.request_id, c.operator_id, c.vehicle_id, c.cause_code, c.reason_codes, "
    "c.source_kind, c.state, c.occurrences, c.detected_at, c.last_seen_at, c.resolved_at, c.resolved_by, "
    "c.resolution_code, CASE WHEN c.visit_id IS NOT NULL THEN COALESCE(f.evaluation_state, 'da_verificare') END, "
    "g.agreed_start, c.version FROM operational_conflict c "
    "LEFT JOIN occurrence o ON o.tenant_id = c.tenant_id AND o.id = c.occurrence_id "
    "LEFT JOIN visit v ON v.tenant_id = c.tenant_id AND v.id = c.visit_id "
    "LEFT JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "LEFT JOIN visit_feasibility_current f ON f.tenant_id = c.tenant_id AND f.visit_id = c.visit_id "
    "WHERE c.tenant_id = :t AND c.site_id = :s "
)
_ELENCO = text(
    _BASE + "AND (CAST(:stato AS text) IS NULL OR c.state = CAST(:stato AS text)) "
    "AND (CAST(:causa AS text) IS NULL OR c.cause_code = CAST(:causa AS text)) "
    "AND (CAST(:visita AS uuid) IS NULL OR c.visit_id = CAST(:visita AS uuid)) "
    "AND (CAST(:cursore AS uuid) IS NULL OR (c.detected_at, c.id) < (SELECT q.detected_at, q.id FROM operational_conflict q "
    "WHERE q.tenant_id = c.tenant_id AND q.site_id = c.site_id AND q.id = CAST(:cursore AS uuid))) "
    "ORDER BY c.detected_at DESC, c.id DESC LIMIT :lim"
)
_PER_ID = _BASE + "AND c.id = :i"
_APERTI = text(
    "SELECT count(*) FROM operational_conflict WHERE tenant_id = :t AND site_id = :s AND state = 'aperto'"
)
_BLOCCA_FATTIBILITA = text(
    "SELECT 1 FROM visit_feasibility_current WHERE tenant_id = :t AND site_id = :s AND visit_id = :v FOR UPDATE"
)
_VERIFICA = text(
    "UPDATE operational_conflict SET state = 'verificato', resolved_by = :by, "
    "resolution_code = 'verifica_amministrativa' WHERE tenant_id = :t AND site_id = :s AND id = :i"
)


def _riga(r: Any) -> OpConflitto:
    return OpConflitto(
        id=r[0], visit_id=r[1], occurrence_id=r[2], request_id=r[3], operator_id=r[4], vehicle_id=r[5], cause_code=r[6],
        reason_codes=list(r[7]), source_kind=r[8], state=r[9], occurrences=r[10], detected_at=r[11], last_seen_at=r[12],
        resolved_at=r[13], resolved_by=r[14], resolution_code=r[15], feasibility_state=r[16], agreed_start=r[17],
        version=r[18],
    )  # fmt: skip


class ServizioConflitti:
    def __init__(
        self,
        engine: AsyncEngine,
        registro: audit.RegistroAudit,
        orologio: account.Orologio,
        stime_: stime.Stime | None = None,
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio
        self.stime = stime_ or stime.Stime(engine)

    @asynccontextmanager
    async def transazione(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID, chiave: str) -> None:
        if not permessi.consentito(attore, chiave, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, chiave)

    async def elenco(
        self,
        sede: sedi.SedeAttiva,
        *,
        stato: Stato | None,
        causa: Causa | None,
        visita: uuid.UUID | None,
        cursore: uuid.UUID | None,
        limite: int,
    ) -> OpElencoConflitti:
        t, s = sede.sessione.tenant_id, sede.site_id
        async with self.transazione(sede.sessione, A_ELENCO) as conn:
            adesso = self.orologio()
            attore = await sedi.verifica_in(conn, sede, adesso)
            self._consentito(attore, s, CH_CALENDARIO)
            limite = max(1, min(limite, LIMITE_PAGINA))
            righe = (
                await conn.execute(
                    _ELENCO,
                    {
                        "t": t,
                        "s": s,
                        "stato": stato,
                        "causa": causa,
                        "visita": visita,
                        "cursore": cursore,
                        "lim": limite + 1,
                    },
                )
            ).all()
            aperti = (await conn.execute(_APERTI, {"t": t, "s": s})).scalar_one()
        pagina = righe[:limite]
        return OpElencoConflitti(
            items=[_riga(r) for r in pagina],
            next_cursor=pagina[-1][0] if len(righe) > limite else None,
            open_count=int(aperti),
            as_of=adesso,
        )

    async def _conflitto(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, i: uuid.UUID, chiave: str, blocca: bool
    ) -> OpConflitto:
        r = (
            await conn.execute(
                text(_PER_ID + (" FOR UPDATE OF c" if blocca else "")), {"t": t, "s": s, "i": i}
            )
        ).one_or_none()
        if r is None:  # altra sede, altra azienda o inesistente: la stessa risposta
            raise account.NonTrovato(M_NON_TROVATO, None, {s}, chiave)
        return _riga(r)

    async def rimedi(
        self, sede: sedi.SedeAttiva, conflitto: uuid.UUID, verifica: pianificazione.Verifica
    ) -> OpRimedi:
        """Lettura breve, poi calcolo fuori dalla transazione (al piu il tetto di 5 s della ricerca)."""
        t, s = sede.sessione.tenant_id, sede.site_id

        async def lettura_e_calcolo() -> OpRimedi:
            async with self.transazione(sede.sessione, A_RIMEDI) as conn:
                adesso = self.orologio()
                attore = await verifica(conn)
                self._consentito(attore, s, CH_SLOT)
                c = await self._conflitto(conn, t, s, conflitto, CH_SLOT, False)
                if c.state != "aperto":
                    raise ConflittoChiuso("conflitto_chiuso", conflitto, {s}, CH_SLOT)
                if c.occurrence_id is None:  # solo un operatore (sforamento): nessuna visita da riparare
                    return OpRimedi(
                        conflict_id=c.id,
                        feasibility_state=None,
                        reason_codes=c.reason_codes,
                        remedies=[],
                        as_of=adesso,
                    )
                trovate = await caricamento.carica_occorrenze(conn, t, s, [c.occurrence_id])
                dati = trovate.get(c.occurrence_id)
                # annullata, confermata o passata a un'altra sede: non c'e piu nulla da riparare qui
                if dati is None or (c.visit_id is None and dati.stato not in pianificazione.PENDENTI):
                    raise ConflittoChiuso("conflitto_chiuso", conflitto, {s}, CH_SLOT)
                v: rivalutazione.VisitaValutata | None = None
                if c.visit_id is not None:
                    v = (await rivalutazione.valuta_visite(conn, t, s, [c.visit_id]))[0][c.visit_id]
                occ = v.cambio.occorrenza if v is not None else dati.occorrenza
                limiti = [occ.inizio_finestra, occ.fine_finestra]
                if v is not None:
                    limiti += [v.cambio.partenza, v.cambio.rientro]
                da, a = min(limiti) - timedelta(days=1), max(limiti) + timedelta(days=1)  # viaggi compresi
                risorse = await rivalutazione.risorse_proponibili(
                    conn,
                    t,
                    await caricamento.carica_risorse(conn, t, s, da, a),
                    da,
                    a,
                    frozenset(v.motivi_operatore) if v is not None else frozenset(),
                )
            if v is None:
                trovati = await asyncio.to_thread(rimedi.per_occorrenza, occ, risorse, adesso, time.monotonic)
            elif v.valutazione.stato == "fattibile":
                trovati = []
            else:
                trovati = await asyncio.to_thread(
                    rimedi.proponi,
                    v.cambio,
                    v.valutazione.motivi,
                    risorse,
                    adesso,
                    time.monotonic,
                    v.proprie,
                    v.blocco,
                )
            viaggi.esigi_completi()
            return OpRimedi(
                conflict_id=c.id,
                feasibility_state=v.valutazione.stato if v is not None else None,
                reason_codes=list(v.valutazione.motivi) if v is not None else c.reason_codes,
                remedies=[
                    OpRimedio(kind=r.tipo, change=pianificazione.cambio_da_proposto(dati, r.cambio))
                    for r in trovati
                ],
                as_of=adesso,
            )

        return await self.stime.con_stime(t, s, lettura_e_calcolo)

    async def verifica(
        self,
        sede: sedi.SedeAttiva,
        conflitto: uuid.UUID,
        versione: int,
        verifica: pianificazione.Verifica,
    ) -> OpConflitto:
        t, s = sede.sessione.tenant_id, sede.site_id
        sessione = sede.sessione

        async def tentativo() -> OpConflitto:
            async with contesto.transazione_async(self.engine, sessione) as conn:
                adesso = self.orologio()
                attore = await verifica(conn)
                self._consentito(attore, s, CH_CONFERMA)
                c = await self._conflitto(conn, t, s, conflitto, CH_CONFERMA, False)
                if (
                    c.visit_id is not None
                ):  # stesso ordine degli eventi: prima la fattibilita, poi il conflitto
                    await conn.execute(_BLOCCA_FATTIBILITA, {"t": t, "s": s, "v": c.visit_id})
                c = await self._conflitto(conn, t, s, conflitto, CH_CONFERMA, True)
                if c.version != versione:
                    raise account.VersioneDiversa("versione_diversa", conflitto, {s}, CH_CONFERMA)
                if c.state != "aperto":
                    raise ConflittoChiuso("conflitto_chiuso", conflitto, {s}, CH_CONFERMA)
                in_programma = False
                if c.visit_id is not None:
                    v = (await rivalutazione.valuta_visite(conn, t, s, [c.visit_id]))[0][c.visit_id]
                    viaggi.esigi_completi()  # nessun rifiuto calcolato senza le stime
                    in_programma = v.cambio.rientro > adesso
                    # una visita conclusa non puo piu tornare fattibile: chi l'ha esaminata chiude il conflitto
                    ammessa = not in_programma or conflitti.verifica_ammessa(v.valutazione)
                else:
                    ammessa = c.cause_code not in conflitti.SCADENZE
                if not ammessa:
                    raise ConflittoNonRisolto("conflitto_non_risolto", conflitto, {s}, CH_CONFERMA)
                await conn.execute(_VERIFICA, {"t": t, "s": s, "i": conflitto, "by": attore.account_id})
                await rivalutazione.annuncia_conflitto(conn, t, s, conflitto, {"stato": "verificato"})
                if in_programma and c.visit_id is not None:  # la fattibilita appena letta non si perde
                    await rivalutazione.applica(
                        conn, t, s, [c.visit_id], "riesame", conflitto, attore.account_id
                    )
                evento = account.evento_audit(
                    attore, A_VERIFICA, "consentito", conflitto, [s], "", oggetto=CH_CONFERMA, tipo=TIPO
                )
                if evento is not None:
                    await self.registro.registra(evento, conn)
                return await self._conflitto(conn, t, s, conflitto, CH_CONFERMA, False)

        async with account.registra_negazioni(self.registro, sessione, A_VERIFICA, TIPO):
            return await self.stime.con_stime(t, s, tentativo)
