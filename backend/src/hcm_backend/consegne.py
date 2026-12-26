"""L'ufficio verifica che chi aveva una visita sia stato avvisato (W-OPS-008, W-COM-001, W-COM-002; UI-VIS-12; CON-02; PER-024, PER-028;
CA-OPS-008-01, CA-COM-001-01, CA-COM-002-01; HCM-08 r.191-192, qui `S/planning/assignment-notices/{id}`
e `…/verify-communication`; DEC-159, DEC-160; DoR M08 §7).

La regola e in `passaggi.py`. Qui l'ufficio legge un passaggio e dichiara di avere parlato con l'operatore: resta scritto chi, quando e
come. Intanto la visita si rivaluta: se non e piu fattibile la squadra nuova resta ferma. Se il telefono di prima ha intanto mandato una
registrazione di quella visita, la verifica si rifiuta: prima si guarda che cosa e successo.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    annullamenti,
    conferma,
    identita,
    passaggi,
    percorso,
    permessi,
    rivalutazione,
    sedi,
    storico,
    visite,
)
from hcm_backend.pianificazione import Verifica

CH_CONFERMA = conferma.CH_CONFERMA  # PER-024
A_LEGGI = "visite.passaggio"
A_VERIFICA = "visite.passaggio_verificato"
TIPO = "assignment_handover"
EVENTO = "visita.comunicazione_verificata"
M_NON_TROVATO = "passaggio_non_disponibile"
M_CHIUSO = "passaggio_gia_chiuso"
M_REGISTRAZIONE = "registrazione_da_controllare"


class PassaggioChiuso(account.ConflittoRisorsa):
    voce = (M_CHIUSO, "Non c'e piu niente da comunicare a questo operatore")


class RegistrazioneDaControllare(account.ConflittoRisorsa):
    voce = (
        M_REGISTRAZIONE,
        "L'operatore di prima ha registrato questa visita: va controllata prima di farla rifare",
    )


class ConPassaggio(BaseModel):
    """`assignment_execution_state`: la squadra di adesso puo cominciare? `previous` e `current`: chi aveva la visita e chi l'ha."""

    visit_id: uuid.UUID
    agreed_start: datetime
    handover: passaggi.VisPassaggio
    previous: list[visite.VisOperatore]
    current: list[visite.VisOperatore]
    assignment_execution_state: passaggi.StatoAssegnazione
    feasibility_state: visite.Fattibilita


class ConVerifica(BaseModel):
    """`channel`: come si e parlato con l'operatore. Inviarlo dichiara che sa di non dover piu fare la visita."""

    model_config = ConfigDict(extra="forbid")

    channel: passaggi.Canale


_PASSAGGIO = text(
    "SELECT h.visit_id, h.state, h.affected_operator_id, h.old_visit_revision_id FROM assignment_handover h "
    "WHERE h.tenant_id = :t AND h.site_id = :s AND h.id = :i"
)
_BLOCCA = text("SELECT state FROM assignment_handover WHERE tenant_id = :t AND id = :i FOR UPDATE")
_SQUADRA = text(
    "SELECT w.id, w.last_name || ' ' || w.first_name FROM visit_role_assignment a JOIN operator w ON w.tenant_id = a.tenant_id "
    "AND w.id = a.operator_id WHERE a.tenant_id = :t AND a.visit_schedule_revision_id = :r ORDER BY w.last_name, w.id"
)
# ancora da controllare, oppure valida: la visita l'ha fatta (o cominciata) chi l'aveva prima
_REGISTRATA = text(
    f"SELECT {passaggi.REGISTRATA_SQL} FROM assignment_handover h WHERE h.tenant_id = :t AND h.id = :i"
)
_FATTIBILE = text(
    "SELECT NOT EXISTS (SELECT 1 FROM visit_feasibility_current f WHERE f.tenant_id = :t AND f.visit_id = :v "
    "AND f.evaluation_state = 'non_fattibile' AND NOT f.reason_codes <@ CAST(:ritardo AS text[]))"
)
_VERIFICA = text(
    "UPDATE assignment_handover SET state = 'comunicato', channel = :canale, verified_at = :ora, verified_by = :by, "
    "verified_feasible = :fattibile "
    "WHERE tenant_id = :t AND id = :i"
)


class ServizioConsegne:
    def __init__(self, servizio: visite.ServizioVisite) -> None:
        self.visite = servizio

    async def leggi(self, sede: sedi.SedeAttiva, passaggio: uuid.UUID) -> ConPassaggio:
        async with self.visite.scrittura(sede.sessione, A_LEGGI) as conn:
            adesso = self.visite.orologio()
            attore = await sedi.verifica_in(conn, sede, adesso)
            self.visite._consentito(attore, sede.site_id)
            return await self._leggi(conn, attore.tenant_id, sede.site_id, passaggio, adesso)

    @staticmethod
    async def _leggi(
        conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, passaggio: uuid.UUID, adesso: datetime
    ) -> ConPassaggio:
        r = (await conn.execute(_PASSAGGIO, {"t": t, "s": s, "i": passaggio})).one_or_none()
        if r is None:  # altra sede, altra azienda o inesistente: la stessa risposta
            raise account.NonTrovato(M_NON_TROVATO, None, {s}, visite.CH_CALENDARIO)
        valori = {"t": t, "s": s, "i": r[0], "ora": adesso, "paz": False}
        v = visite._riga((await conn.execute(visite._PER_ID, valori)).one())
        prima = await conn.execute(_SQUADRA, {"t": t, "r": r[3]})
        return ConPassaggio(
            visit_id=v.id,
            agreed_start=v.agreed_start,
            handover=await passaggi.uno(conn, t, passaggio),
            previous=[visite.VisOperatore(id=x[0], name=x[1]) for x in prima],
            current=v.operators,
            assignment_execution_state=v.assignment_execution_state,
            feasibility_state=v.feasibility_state,
        )

    async def verifica(
        self,
        servizio: conferma.ServizioConferma,
        sede: sedi.SedeAttiva,
        passaggio: uuid.UUID,
        dati: ConVerifica,
        verifica: Verifica,
    ) -> ConPassaggio:
        """Ripetuta: nessuna seconda verifica, ma la visita si rivaluta di nuovo."""
        s = sede.site_id

        async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> ConPassaggio:
            t, by = attore.tenant_id, attore.account_id
            if not permessi.consentito(attore, visite.CH_CALENDARIO, s):  # la risposta dice la visita
                raise account.NonConsentito("permesso_negato", None, {s}, visite.CH_CALENDARIO)
            r = (await conn.execute(_PASSAGGIO, {"t": t, "s": s, "i": passaggio})).one_or_none()
            if r is None:
                raise account.NonTrovato(M_NON_TROVATO, None, {s}, CH_CONFERMA)
            visita, _, operatore, _ = r
            await percorso.blocca_visite(conn, t, [visita])  # in fila con modifiche e registrazioni
            stato = (await conn.execute(_BLOCCA, {"t": t, "i": passaggio})).scalar_one()
            if stato not in ("aperto", "comunicato"):
                raise PassaggioChiuso(M_CHIUSO, visita, {s}, CH_CONFERMA)
            if (await conn.execute(_REGISTRATA, {"t": t, "i": passaggio})).scalar_one():
                raise RegistrazioneDaControllare(M_REGISTRAZIONE, visita, {s}, CH_CONFERMA)
            await rivalutazione.applica(conn, t, s, [visita], "conferma", None, by)
            if stato == "aperto":
                fattibile = (await conn.execute(_FATTIBILE, {"t": t, "v": visita, "ritardo": list(passaggi.DI_RITARDO)})).scalar_one()  # fmt: skip
                valori = {"t": t, "i": passaggio, "canale": dati.channel, "ora": adesso, "by": by, "fattibile": fattibile}  # fmt: skip
                await conn.execute(_VERIFICA, valori)
                await storico.registra(
                    conn,
                    tenant_id=t,
                    site_id=s,
                    aggregate_type="visita",
                    aggregate_id=visita,
                    event_type=EVENTO,
                    actor_account_id=by,
                    after={"operatore": str(operatore), "canale": dati.channel},
                )
                await passaggi.avvisa(conn, t, s, visita, "comunicato")
            return await self._leggi(conn, t, s, passaggio, adesso)

        return await annullamenti.in_transazione(
            servizio, sede, A_VERIFICA, TIPO, CH_CONFERMA, passaggio, verifica, corpo
        )
