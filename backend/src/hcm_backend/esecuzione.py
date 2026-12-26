"""Regole dell'esecuzione di una visita (W-OPS-005, W-OPS-006, W-HUB-023, W-SCH-003; REQ-APP-002; DEC-145, DEC-146; DoR M08 §4).

Lo stato di esecuzione e una dimensione a parte: non tocca la conferma, l'orario concordato ne la fattibilita (API-013).

    da_eseguire --arrivo--> arrivata --inizio--> in_corso --fine--> completata
         |                     |                     \\--interruzione--> interrotta
         \\----non_eseguita-----/

- Le azioni si aprono alla partenza prevista del giro. Da li l'ufficio puo ancora modificare o annullare le visite non cominciate
  (DEC-154): registrazione e modifica si mettono in fila col blocco sulla visita.
- Una visita mai aperta si puo registrare fino a `SCADENZA_APERTURA` dal rientro previsto del giro; una gia aperta si puo sempre
  chiudere, anche tardi: nessuna visita resta «in corso» per forza.
- Nessuna ripresa, nessun orario ricavato, nessuna nuova visita creata da sola (REQ-OPS-005, REQ-HUB-023).
- L'ufficio puo correggere gli orari di una visita completata o riaprirla (`rettifiche.py`, DEC-157, DEC-158).

Qui solo elenchi, regola pura, modelli condivisi e il frammento SQL di lettura; chi registra e `agenda.py`.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field

CH_ESECUZIONE = "operativo.esecuzione.confermare"  # PER-034 (D `-`, A `-`, O `P`)
Azione = Literal["arrivo", "inizio", "fine", "interruzione", "non_eseguita"]
StatoEsecuzione = Literal[
    "non_applicabile", "da_eseguire", "arrivata", "in_corso", "completata", "interrotta", "non_eseguita"
]
MotivoEsecuzione = Literal[
    "paziente_assente", "contatto_non_riuscito", "paziente_rifiuta", "accesso_impossibile", "attrezzatura_mancante",
    "paziente", "attrezzatura", "operatore", "ambiente", "altro",
]  # fmt: skip
AZIONI: tuple[str, ...] = ("arrivo", "inizio", "fine", "interruzione", "non_eseguita")
MOTIVI_NON_ESEGUITA: tuple[str, ...] = (
    "paziente_assente", "contatto_non_riuscito", "paziente_rifiuta", "accesso_impossibile", "attrezzatura_mancante", "altro",
)  # fmt: skip
MOTIVI_INTERROTTA: tuple[str, ...] = ("paziente", "attrezzatura", "operatore", "ambiente", "altro")
MOTIVI_PER_AZIONE = {"non_eseguita": MOTIVI_NON_ESEGUITA, "interruzione": MOTIVI_INTERROTTA}
APERTE: tuple[str, ...] = ("arrivata", "in_corso")
CHIUSE: tuple[str, ...] = ("completata", "interrotta", "non_eseguita")
NOTA_MASSIMA = 300  # VALORE PROVVISORIO
SCADENZA_APERTURA = timedelta(hours=12)  # VALORE PROVVISORIO, come lo scarto massimo dei ritardi (DEC-138)
TRANSIZIONI: dict[tuple[str, str], StatoEsecuzione] = {
    ("da_eseguire", "arrivo"): "arrivata",
    ("arrivata", "inizio"): "in_corso",
    ("in_corso", "fine"): "completata",
    ("in_corso", "interruzione"): "interrotta",
    ("da_eseguire", "non_eseguita"): "non_eseguita",
    ("arrivata", "non_eseguita"): "non_eseguita",
}
# Evento dello storico operativo per ogni azione. `visita.completata` e quello che PER-027 ammette alla rettifica.
EVENTI_STORICO = {
    "arrivo": "visita.arrivo_registrato",
    "inizio": "visita.iniziata",
    "fine": "visita.completata",
    "interruzione": "visita.interrotta",
    "non_eseguita": "visita.non_eseguita",
}


class VisEsecuzione(BaseModel):
    """Orari veri, registrati da chi era sul posto. Un orario mancante resta nullo. `closed_at`: quando si e chiusa, in
    qualunque modo; `ended_at` solo se era cominciata."""

    revision: int = Field(description="Cresce a ogni rettifica o riapertura")
    corrected: bool = Field(description="Orari corretti dall'ufficio")
    reopened_at: datetime | None = Field(description="Quando l'ufficio l'ha riaperta: ne ha tolto la fine")
    arrived_at: datetime | None
    started_at: datetime | None
    ended_at: datetime | None
    closed_at: datetime | None
    reason_code: MotivoEsecuzione | None


class VisOrari(BaseModel):
    arrived_at: datetime
    started_at: datetime
    ended_at: datetime | None


class VisEventoEsecuzione(BaseModel):
    """`received_at` dopo `occurred_at`: registrata senza rete e arrivata quando il telefono si e ricollegato. `invalidated`: una
    fine che non vale piu, perche l'ufficio ha riaperto la visita."""

    id: uuid.UUID
    event_type: Azione
    occurred_at: datetime
    received_at: datetime
    operator_id: uuid.UUID
    operator_name: str
    reason_code: MotivoEsecuzione | None
    note: str | None
    invalidated: bool


def scaduta(stato: str, ora: datetime, rientro: datetime) -> bool:
    """Visita mai aperta e giro finito da troppo tempo."""
    return stato == "da_eseguire" and ora > rientro + SCADENZA_APERTURA


def azioni_ammesse(stato: str, ora: datetime, partenza: datetime, rientro: datetime) -> list[Azione]:
    if ora < partenza or scaduta(stato, ora, rientro):
        return []
    ammesse: tuple[Azione, ...] = ("arrivo", "inizio", "fine", "interruzione", "non_eseguita")
    return [a for a in ammesse if (stato, a) in TRANSIZIONI]


# Riga dell'esecuzione attiva di `v` (visit) come oggetto JSON, nulla se nessuno ha registrato niente
ESECUZIONE_SQL = (
    "(SELECT jsonb_build_object('state', y.state, 'revision', y.execution_revision, 'corrected', y.corrected, 'reopened_at', y.reopened_at, 'arrived_at', y.arrived_at, 'started_at', y.started_at, "
    "'ended_at', y.ended_at, 'closed_at', y.closed_at, 'reason_code', y.reason_code) FROM visit_execution y "
    "WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active)"
)
# `v` non si e ancora chiusa sul posto
NON_CHIUSA_SQL = (
    "NOT EXISTS (SELECT 1 FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id "
    "AND y.active AND y.closed_at IS NOT NULL)"
)
