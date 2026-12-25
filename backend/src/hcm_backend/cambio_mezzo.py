"""Cambio di mezzo fra due uscite dello stesso turno di un operatore (W-VEH-004; CA-VEH-004-01; BR-VEH-002; DEC-84 p.3;
DEC-105 p.7).

L'equipaggio resta sullo stesso mezzo per tutto il turno. Cambiarlo e ammesso solo in sede, con il mezzo nuovo
disponibile (lo ha gia controllato il validatore sotto lock) e con l'approvazione di chi conferma. L'approvazione non e
un si in bianco: elenca operatore e altro mezzo di ogni cambio VISTO. Un cambio comparso dopo l'anteprima si rifiuta.

Vale per ogni conferma: la modifica assistita puo portare le approvazioni, la conferma di una proposta automatica no
(l'Amministrativo assegna la stessa uscita a mano e li approva).
"""

# ruff: noqa: E501 (SQL)
from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime

from pydantic import BaseModel
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, equipaggi
from hcm_backend.validatore import CambioProposto

# (operatore, altro mezzo) approvato da chi conferma
Approvati = Collection[tuple[uuid.UUID, uuid.UUID]]


class CambioMezzoDaApprovare(account.ConflittoRisorsa):
    voce = ("cambio_mezzo_da_approvare", "Un operatore cambia mezzo nel turno: serve l'approvazione")


class ManCambioMezzo(BaseModel):
    """L'operatore usa un altro mezzo in un'altra uscita dello stesso turno: il cambio avviene in sede."""

    operator_id: uuid.UUID
    other_vehicle_id: uuid.UUID
    other_departure: datetime
    other_return: datetime


@dataclass(frozen=True)
class Uscita:
    operatore: uuid.UUID
    blocco: uuid.UUID
    veicolo: uuid.UUID
    partenza: datetime
    rientro: datetime


# altre uscite attive degli operatori nel turno (corrente, della sede) che contiene l'uscita proposta
_USCITE_DEL_TURNO = text(
    "WITH turno AS (SELECT r.operator_id AS op, min(lower(g.period)) AS i, max(upper(g.period)) AS f "
    "FROM shift_revision r JOIN shift_segment g ON g.tenant_id = r.tenant_id AND g.shift_revision_id = r.id "
    "WHERE r.tenant_id = :t AND r.site_id = :s AND r.superseded_at IS NULL AND r.operator_id = ANY(:ids) "
    "GROUP BY r.id, r.operator_id "
    "HAVING min(lower(g.period)) < CAST(:rientro AS timestamptz) AND max(upper(g.period)) > CAST(:partenza AS timestamptz)) "
    "SELECT DISTINCT t.op, b.id, b.vehicle_id, b.planned_departure, b.planned_return FROM turno t "
    "JOIN operator_commitment c ON c.tenant_id = :t AND c.operator_id = t.op AND c.active "
    "AND c.occupied_range && tstzrange(t.i, t.f, '[)') "
    "JOIN route_block b ON b.tenant_id = c.tenant_id AND b.id = c.route_block_id "
    "WHERE b.site_id = :s ORDER BY t.op, b.planned_departure, b.id"
).bindparams(bindparam("ids", type_=ARRAY(PGUUID(as_uuid=True))))


async def uscite_del_turno(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    c: CambioProposto,
    escluse: Collection[uuid.UUID] = (),
) -> list[Uscita]:
    """Le altre uscite confermate del turno; `escluse` = i blocchi che questa conferma sta per sostituire."""
    righe = await conn.execute(
        _USCITE_DEL_TURNO,
        {"t": t, "s": s, "ids": [o for _, o in c.assegnati], "partenza": c.partenza, "rientro": c.rientro},
    )
    return [Uscita(*r) for r in righe if r[1] not in escluse]


def uscite_proposte(c: CambioProposto, altri: Sequence[CambioProposto]) -> list[Uscita]:
    """Le ALTRE uscite dello stesso giorno nella stessa proposta: le visite dello stesso giro sono un'uscita sola."""
    insieme = {c.occorrenza.id, *(f.occorrenza for f in c.compagne)}
    return [
        Uscita(op, x.occorrenza.id, x.veicolo, x.partenza, x.rientro)
        for x in altri
        if x.occorrenza.id not in insieme and x.occorrenza.giorno == c.occorrenza.giorno
        for _, op in x.assegnati
    ]


def cambi_di_mezzo(c: CambioProposto, sede: uuid.UUID, altre: Sequence[Uscita]) -> list[ManCambioMezzo]:
    """Per ogni operatore, le uscite del turno subito prima e subito dopo con un ALTRO mezzo (`equipaggi.verifica_turno`)."""
    nuovo = uuid.uuid4()
    esito: list[ManCambioMezzo] = []
    for op in sorted({o for _, o in c.assegnati}, key=str):
        sue = {u.blocco: u for u in altre if u.operatore == op}
        blocchi = [
            equipaggi.Blocco(u.blocco, sede, u.veicolo, frozenset({op}), u.partenza, u.rientro, sede, sede)
            for u in sue.values()
        ]
        blocchi.append(
            equipaggi.Blocco(nuovo, sede, c.veicolo, frozenset({op}), c.partenza, c.rientro, sede, sede)
        )
        ordine = [b.id for b in sorted(blocchi, key=lambda b: (b.uscita, b.id))]
        i = ordine.index(nuovo)
        segnalati = {b for b, _ in equipaggi.verifica_turno(op, blocchi, {})}
        vicini = []
        if i > 0 and nuovo in segnalati:
            vicini.append(ordine[i - 1])
        if i + 1 < len(ordine) and ordine[i + 1] in segnalati:
            vicini.append(ordine[i + 1])
        esito.extend(
            ManCambioMezzo(
                operator_id=op,
                other_vehicle_id=sue[b].veicolo,
                other_departure=sue[b].partenza,
                other_return=sue[b].rientro,
            )
            for b in vicini
        )
    return esito


def esigi_approvazione(
    cambi: Sequence[ManCambioMezzo], c: CambioProposto, sede: uuid.UUID, approvati: Approvati, chiave: str
) -> None:
    for x in cambi:
        approvato = (x.operator_id, x.other_vehicle_id) in approvati
        esito = equipaggi.valuta_cambio(
            equipaggi.CambioMezzo(x.operator_id, x.other_vehicle_id, c.veicolo, sede, sede), True, approvato
        )
        if esito != "confermabile":
            raise CambioMezzoDaApprovare("cambio_mezzo_da_approvare", c.occorrenza.id, {sede}, chiave)
