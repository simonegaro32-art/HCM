"""Passaggio di una visita ad altri e consegna ai telefoni (W-OPS-008, W-COM-001, W-COM-002; REQ-OPS-008, REQ-COM-001/002; CON-02;
CA-OPS-008-01, CA-COM-001-01, CA-COM-002-01; HCM-07 `assignment_handover`; DEC-159, DEC-160; DoR M08 §7).

- La modifica vale subito: la visita e della squadra nuova. Ma se a chi l'aveva prima il telefono permetteva ancora di lavorare senza
  rete (un titolo valido oltre la partenza), quella visita non si puo COMINCIARE finche non si sa che e stato avvisato.
- Lo si sa in due modi. Il suo telefono conferma di avere salvato l'agenda nuova entro `IN_RETE` dal cambiamento, ed e il solo che
  ha: era in rete. Oppure l'ufficio dichiara di averlo avvisato (`consegne.py`). Una conferma arrivata piu tardi si mostra, ma non
  sblocca: una consegna tecnica non prova che l'operatore l'abbia saputo in tempo.
- Dopo la verifica dell'ufficio la visita si rivaluta: se non e piu fattibile resta ferma, finche una modifica non la sistema.
- Il telefono dice quale agenda ha salvato (`known_as_of`): cosi l'ufficio vede quali cambiamenti non sono ancora arrivati.

Qui le scritture e il frammento SQL, nella transazione di chi chiama; nessuna nota e nessun testo libero.
"""

# ruff: noqa: E501 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import json
import uuid
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal, get_args

from pydantic import BaseModel
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import storico

IN_RETE = timedelta(minutes=5)  # VALORE PROVVISORIO (DEC-159); copia congelata nella migrazione 0062
OUTBOX = "assignment.handover_changed"
EVENTO_APERTO = "visita.in_attesa_comunicazione"
EVENTO_RICEVUTO = "visita.avviso_ricevuto"
Canale = Literal["telefono", "di_persona", "altro"]
CANALI: tuple[str, ...] = get_args(Canale)  # copia congelata nella migrazione 0062
StatoAssegnazione = Literal["non_applicabile", "eseguibile", "in_attesa_comunicazione", "non_fattibile"]
StatoPassaggio = Literal["aperto", "consegnato", "comunicato", "superato"]
_IDS = ARRAY(PGUUID(as_uuid=True))

# Perche `v` (visit) non si puo cominciare; nullo se si puo. Copia congelata nella migrazione 0062 (trigger degli eventi).
STATO_SQL = (
    "(SELECT CASE WHEN bool_or(h.state = 'aperto') THEN 'in_attesa_comunicazione' "
    "WHEN bool_or(h.state = 'comunicato') AND EXISTS (SELECT 1 FROM visit_feasibility_current hf WHERE hf.tenant_id = v.tenant_id "
    "AND hf.visit_id = v.id AND hf.evaluation_state = 'non_fattibile') THEN 'non_fattibile' END "
    "FROM assignment_handover h WHERE h.tenant_id = v.tenant_id AND h.visit_id = v.id AND h.blocking)"
)


class VisPassaggio(BaseModel):
    """Un operatore che aveva ricevuto la visita e non l'ha piu. `blocking`: finche `state` e `aperto` nessuno la puo cominciare.
    `informed_at`: quando il suo telefono ha confermato; dopo `created_at` di piu di 5 minuti si mostra, ma non sblocca."""

    id: uuid.UUID
    operator_id: uuid.UUID
    operator_name: str
    cause: Literal["riassegnata", "annullata"]
    blocking: bool
    state: StatoPassaggio
    created_at: datetime
    informed_at: datetime | None
    channel: Canale | None
    verified_at: datetime | None
    verified_by_name: str | None


# --- SQL -------------------------------------------------------------------------------------------------------------

# Chi non ha mai ricevuto la visita non ha niente da sapere. Un titolo chiuso prima della scadenza conta lo stesso: un telefono
# senza rete non lo sa.
_APRI = text(
    "INSERT INTO assignment_handover (tenant_id, site_id, visit_id, affected_operator_id, cause, old_visit_revision_id, "
    "new_visit_revision_id, blocking, created_at) "
    "SELECT v.tenant_id, v.site_id, v.id, a.operator_id, CASE WHEN x.nuova THEN 'riassegnata' ELSE 'annullata' END, x.rev, "
    "CASE WHEN x.nuova THEN v.current_schedule_revision_id END, "
    "x.nuova AND EXISTS (SELECT 1 FROM offline_grant g JOIN account c ON c.tenant_id = g.tenant_id AND c.id = g.account_id "
    "WHERE g.tenant_id = v.tenant_id AND c.operator_id = a.operator_id AND g.scope_site_id = v.site_id "
    "AND g.expires_at > GREATEST(b.planned_departure, CAST(:ora AS timestamptz))), :ora "
    "FROM (SELECT u.v, u.rev, CAST(:nuova AS boolean) AS nuova FROM unnest(CAST(:visite AS uuid[]), CAST(:revisioni AS uuid[])) AS u(v, rev)) x "
    "JOIN visit v ON v.tenant_id = :t AND v.id = x.v "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = x.rev "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "JOIN visit_known_content k ON k.tenant_id = v.tenant_id AND k.visit_id = v.id AND k.operator_id = a.operator_id "
    "WHERE NOT x.nuova OR NOT EXISTS (SELECT 1 FROM visit_role_assignment n WHERE n.tenant_id = v.tenant_id "
    "AND n.visit_schedule_revision_id = v.current_schedule_revision_id AND n.operator_id = a.operator_id) "
    "ORDER BY v.id, a.operator_id "
    "ON CONFLICT (tenant_id, visit_id, affected_operator_id) WHERE state = 'aperto' DO NOTHING "
    "RETURNING visit_id, affected_operator_id, blocking"
)
_SUPERA = text(
    "UPDATE assignment_handover h SET state = 'superato' FROM visit v JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id "
    "AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "WHERE h.tenant_id = :t AND h.visit_id = ANY(:visite) AND h.state = 'aperto' AND v.tenant_id = h.tenant_id AND v.id = h.visit_id "
    "AND a.operator_id = h.affected_operator_id"
).bindparams(bindparam("visite", type_=_IDS))
_CONFERMATI = text(
    "UPDATE visit_known_content SET received_hash = sent_hash, received_at = :ora WHERE tenant_id = :t AND operator_id = :op "
    "AND sent_at <= :noto AND received_hash IS DISTINCT FROM sent_hash"
)
# il telefono che scrive e il solo di quell'operatore che poteva lavorare senza rete quando la visita e cambiata
_INFORMATI = text(
    "SELECT h.id, h.site_id, h.visit_id, h.blocking, h.created_at, (SELECT count(DISTINCT d.app_instance_id) = 1 "
    "AND bool_and(d.app_instance_id = (SELECT x.app_instance_id FROM session s JOIN device x ON x.tenant_id = s.tenant_id "
    "AND x.id = s.device_id WHERE s.tenant_id = h.tenant_id AND s.id = :sessione)) IS TRUE FROM offline_grant g "
    "JOIN device d ON d.tenant_id = g.tenant_id AND d.id = g.device_id JOIN account c ON c.tenant_id = g.tenant_id AND c.id = g.account_id "
    "WHERE g.tenant_id = h.tenant_id AND c.operator_id = h.affected_operator_id AND g.scope_site_id = h.site_id "
    "AND g.expires_at > h.created_at) FROM assignment_handover h "
    "WHERE h.tenant_id = :t AND h.affected_operator_id = :op AND h.state = 'aperto' AND h.informed_at IS NULL AND h.sent_at <= :noto "
    "ORDER BY h.visit_id FOR UPDATE OF h"
)
_INFORMA = text(
    "UPDATE assignment_handover SET informed_at = :ora, state = :stato WHERE tenant_id = :t AND id = :i"
)
_MANDATI = text(
    "UPDATE visit_known_content k SET sent_hash = x.h, sent_at = :ora FROM unnest(CAST(:visite AS uuid[]), CAST(:impronte AS text[])) AS x(v, h) "
    "WHERE k.tenant_id = :t AND k.operator_id = :op AND k.visit_id = x.v AND k.sent_hash IS DISTINCT FROM x.h"
)
# solo se l'agenda copre il giorno in cui la visita stava: li il telefono la vede sparire
_MANDA = text(
    "UPDATE assignment_handover h SET sent_at = :ora WHERE h.tenant_id = :t AND h.affected_operator_id = :op AND h.state = 'aperto' "
    "AND h.sent_at IS NULL AND EXISTS (SELECT 1 FROM visit_role_assignment a JOIN route_block b ON b.tenant_id = a.tenant_id "
    "AND b.id = a.route_block_id WHERE a.tenant_id = h.tenant_id AND a.visit_schedule_revision_id = h.old_visit_revision_id "
    "AND a.operator_id = h.affected_operator_id AND b.planned_departure < :a AND b.planned_return >= :da)"
)
_OUTBOX = text(
    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload, ambito) "
    "VALUES (:t, :tipo, :agg, CAST(:payload AS jsonb), :ambito)"
)
_BASE = (
    "SELECT h.id, h.affected_operator_id, w.last_name || ' ' || w.first_name, h.cause, h.blocking, h.state, h.created_at, "
    "h.informed_at, h.channel, h.verified_at, c.display_name FROM assignment_handover h "
    "JOIN operator w ON w.tenant_id = h.tenant_id AND w.id = h.affected_operator_id "
    "LEFT JOIN account c ON c.tenant_id = h.tenant_id AND c.id = h.verified_by "
    "WHERE h.tenant_id = :t "
)
_ELENCO = text(_BASE + "AND h.visit_id = :v AND h.state <> 'superato' ORDER BY h.created_at DESC, h.id")
_PER_ID = text(_BASE + "AND h.id = :i")


# --- Scritture -------------------------------------------------------------------------------------------------------


async def avvisa(conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, visita: uuid.UUID, stato: str) -> None:
    payload = json.dumps({"visit_id": str(visita), "state": stato})
    valori = {"t": t, "tipo": OUTBOX, "agg": visita, "payload": payload, "ambito": f"site:{s}"}
    await conn.execute(_OUTBOX, valori)


async def squadra_cambiata(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    prima: Mapping[uuid.UUID, uuid.UUID],
    adesso: datetime,
    by: uuid.UUID,
    *,
    annullate: bool = False,
) -> None:
    """Dopo una modifica (`prima`: visita -> sua revisione di prima, con le assegnazioni nuove gia scritte) o un annullamento
    (`prima`: la revisione di adesso)."""
    if not prima:
        return
    visite = sorted(prima, key=str)
    if not annullate:
        await conn.execute(_SUPERA, {"t": t, "visite": visite})
    valori: dict[str, Any] = {
        "t": t, "ora": adesso, "nuova": not annullate, "visite": visite, "revisioni": [prima[v] for v in visite],
    }  # fmt: skip
    ferme: dict[uuid.UUID, uuid.UUID] = {}
    for visita, operatore, blocca in (await conn.execute(_APRI, valori)).all():
        if blocca:
            ferme[visita] = operatore
            await storico.registra(
                conn,
                tenant_id=t,
                site_id=s,
                aggregate_type="visita",
                aggregate_id=visita,
                event_type=EVENTO_APERTO,
                actor_account_id=by,
                after={"operatore": str(operatore)},
            )
    for visita in ferme:
        await avvisa(conn, t, s, visita, "aperto")


async def ricevuta(
    conn: AsyncConnection,
    t: uuid.UUID,
    op: uuid.UUID,
    conto: uuid.UUID,
    sessione: uuid.UUID | None,
    noto: datetime,
    adesso: datetime,
) -> None:
    """Il telefono ha salvato l'agenda delle `noto`: tutto cio che gli era stato mandato fin li gli e arrivato."""
    valori = {"t": t, "op": op, "noto": noto, "ora": adesso, "sessione": sessione}
    await conn.execute(_CONFERMATI, valori)
    for i, s, visita, blocca, creato, unico in (await conn.execute(_INFORMATI, valori)).all():
        chiuso = not blocca or (unico and adesso <= creato + IN_RETE)
        await conn.execute(_INFORMA, {"t": t, "i": i, "ora": max(adesso, creato), "stato": "consegnato" if chiuso else "aperto"})  # fmt: skip
        await avvisa(conn, t, s, visita, "consegnato" if chiuso else "aperto")
        if blocca and chiuso:
            await storico.registra(
                conn,
                tenant_id=t,
                site_id=s,
                aggregate_type="visita",
                aggregate_id=visita,
                event_type=EVENTO_RICEVUTO,
                actor_account_id=conto,
                after={"operatore": str(op)},
            )


async def manda_passaggi(
    conn: AsyncConnection, t: uuid.UUID, op: uuid.UUID, da: datetime, a: datetime, adesso: datetime
) -> None:
    """PRIMA di leggere l'agenda: un passaggio visto qui e gia dentro cio che si legge dopo."""
    await conn.execute(_MANDA, {"t": t, "op": op, "da": da, "a": a, "ora": adesso})


async def mandate(
    conn: AsyncConnection, t: uuid.UUID, op: uuid.UUID, impronte: Mapping[uuid.UUID, str], adesso: datetime
) -> None:
    visite: Sequence[uuid.UUID] = sorted(impronte, key=str)
    if visite:
        valori = {
            "t": t,
            "op": op,
            "ora": adesso,
            "visite": visite,
            "impronte": [impronte[v] for v in visite],
        }
        await conn.execute(_MANDATI, valori)


def _passaggio(r: Any) -> VisPassaggio:
    return VisPassaggio(
        id=r[0], operator_id=r[1], operator_name=r[2], cause=r[3], blocking=r[4], state=r[5], created_at=r[6], informed_at=r[7],
        channel=r[8], verified_at=r[9], verified_by_name=r[10],
    )  # fmt: skip


async def di_visita(conn: AsyncConnection, t: uuid.UUID, visita: uuid.UUID) -> list[VisPassaggio]:
    return [_passaggio(r) for r in await conn.execute(_ELENCO, {"t": t, "v": visita})]


async def uno(conn: AsyncConnection, t: uuid.UUID, passaggio: uuid.UUID) -> VisPassaggio:
    return _passaggio((await conn.execute(_PER_ID, {"t": t, "i": passaggio})).one())
