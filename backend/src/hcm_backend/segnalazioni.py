"""Imprevisti e fine turno anticipata dal telefono (W-APP-007, W-STA-012; CA-APP-007-01, CA-STA-012-01; PER-036; HCM-07
`operator_operational_event`; DEC-163; DoR M08 §8).

Arrivano dallo stesso invio di ogni altra registrazione (`sincronizzazione.py`, DEC-148), con o senza rete, una volta sola per
`client_event_id`. Sono informazioni per l'ufficio: si accettano sempre, anche tardi o dopo una revoca, perche non cambiano nessuna
visita. L'avviso in ufficio nasce dal trigger di 0063.

- `incident.reported`: categoria da elenco chiuso, nota facoltativa, visita facoltativa. Nessuna telefonata e nessun ricalcolo.
- `shift.ended_early`: l'operatore smette prima. Da adesso alla fine del suo turno risulta assente (`fine_turno_anticipata`): le
  visite che restano diventano «non fattibili» con un conflitto e un job cerca le alternative. Nessuna visita cambia finche una
  persona dell'ufficio non sceglie. Arrivata a turno finito, o rimasta su un telefono revocato, resta solo la segnalazione. Se era
  uno sbaglio l'ufficio chiude l'assenza come ogni altra.

La nota e testo libero: sta solo nell'evento, mai in audit, job o log.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import unicodedata
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import Any, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, assenze, identita, permessi, previsioni, rivalutazione, visite

A_SEGNALA = "segnalazioni.ricevuta"
TIPO = "operator_operational_event"
CH_SEGNALA = "operativo.domicilio.segnalare"  # PER-036
T_IMPREVISTO = "incident.reported"
T_FINE_TURNO = "shift.ended_early"
TIPI: dict[str, str] = {T_IMPREVISTO: "imprevisto", T_FINE_TURNO: "fine_turno"}
MOTIVO_ASSENZA = "fine_turno_anticipata"
CAUSA_ASSENZA = "assenza_dopo_conferma"
SOGGETTO_JOB = "turno."
M_DUPLICATO = "evento_duplicato"
NOTA_MASSIMA = 300

MotivoImprevisto = Literal["traffico", "mezzo", "attrezzatura", "accesso", "sicurezza", "altro"]
MotivoFine = Literal["motivo_personale", "mezzo", "altro"]


class SegnalazioneDuplicata(account.ConflittoRisorsa):
    voce = (M_DUPLICATO, "Lo stesso invio e gia stato registrato con dati diversi")


class _ConNota(BaseModel):
    model_config = ConfigDict(extra="forbid")

    note: str | None = Field(default=None, max_length=NOTA_MASSIMA)

    @field_validator("note")
    @classmethod
    def _nota(cls, v: str | None) -> str | None:
        pulita = " ".join(v.split()) if v else ""
        if any(unicodedata.category(c) in ("Cc", "Cs") for c in pulita):
            raise ValueError("nota non ammessa")
        return pulita or None


class Imprevisto(_ConNota):
    category: MotivoImprevisto
    visit_id: uuid.UUID | None = None


class FineTurno(_ConNota):
    reason: MotivoFine


_PER_CLIENTE = text(
    "SELECT type, operator_id, structured_reason, note FROM operator_operational_event WHERE tenant_id = :t AND client_event_id = :cid"
)
# due invii insieme dello stesso telefono, o due «fine turno» una dopo l'altra: in fila
_FILA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_SUA_VISITA = text(
    "SELECT v.site_id FROM visit v WHERE v.tenant_id = :t AND v.id = :v AND EXISTS (SELECT 1 FROM visit_role_assignment a "
    "WHERE a.tenant_id = v.tenant_id AND a.visit_id = v.id AND a.operator_id = :op)"
)
# la sede in cui lavorava a quell'ora: chi e stato trasferito puo mandarla quando e gia tornato
_SEDE_ALLORA = text(
    "SELECT COALESCE((SELECT a.destination_site_id FROM operator_site_assignment a WHERE a.tenant_id = o.tenant_id "
    "AND a.operator_id = o.id AND a.cancelled_at IS NULL AND a.period @> CAST(:ora AS timestamptz) LIMIT 1), o.main_site_id) "
    "FROM operator o WHERE o.tenant_id = :t AND o.id = :op"
)
_TURNO = text(
    "SELECT r.id, r.site_id, r.service_date, max(upper(g.period)) FILTER (WHERE g.kind = 'lavoro') FROM shift_revision r "
    "JOIN shift_segment g ON g.tenant_id = r.tenant_id AND g.shift_revision_id = r.id "
    "WHERE r.tenant_id = :t AND r.operator_id = :op AND r.superseded_at IS NULL "
    "GROUP BY r.id, r.site_id, r.service_date HAVING min(lower(g.period)) <= :ora "
    "AND max(upper(g.period)) FILTER (WHERE g.kind = 'lavoro') > :ora ORDER BY r.service_date DESC LIMIT 1"
)
# la stessa fine turno detta di nuovo (due tocchi, o un altro telefono), senza niente in piu
_STESSA_FINE = text(
    "SELECT 1 FROM operator_operational_event WHERE tenant_id = :t AND operator_id = :op AND type = 'fine_turno' "
    "AND shift_revision_id = :turno AND structured_reason = :motivo AND (CAST(:nota AS text) IS NULL OR note = :nota) LIMIT 1"
)
_GIA_FINITO = text(
    "SELECT 1 FROM operator_unavailability WHERE tenant_id = :t AND operator_id = :op AND reason_code = :motivo "
    "AND cancelled_at IS NULL AND period @> CAST(:ora AS timestamptz) AND (upper(period) IS NULL OR upper(period) >= :fine) LIMIT 1"
)
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_CREA = text(
    "INSERT INTO operator_operational_event (tenant_id, site_id, operator_id, type, service_date, occurred_at, source, recorded_by, "
    "structured_reason, client_event_id, shift_revision_id, planned_end, note, related_visit_id, device_id, received_at) "
    "VALUES (:t, :s, :op, :tipo, :giorno, :ora, 'app', :a, :motivo, :cid, :turno, :fine, :nota, :v, :d, :ricevuta) RETURNING id"
)
# le visite rimaste scoperte per quella fine turno, ancora da fare
DA_RIPIANIFICARE = text(
    "SELECT DISTINCT c.visit_id, g.agreed_start FROM operator_operational_event e "
    "JOIN operational_conflict c ON c.tenant_id = e.tenant_id AND c.site_id = e.site_id AND c.operator_id = e.operator_id "
    "AND c.state = 'aperto' AND c.cause_code = 'assenza_dopo_conferma' AND c.visit_id IS NOT NULL "
    "JOIN visit v ON v.tenant_id = c.tenant_id AND v.id = c.visit_id AND v.lifecycle_state = 'confermata' "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "WHERE e.tenant_id = :t AND e.site_id = :s AND e.id = :e AND e.type = 'fine_turno' AND g.agreed_start < e.planned_end "
    "AND NOT EXISTS (SELECT 1 FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active) "
    "ORDER BY g.agreed_start, c.visit_id"
)


async def _traccia(
    registro: Any, conn: AsyncConnection, attore: identita.Attore, evento: uuid.UUID, sede: uuid.UUID
) -> None:
    voce = account.evento_audit(
        attore, A_SEGNALA, "consentito", evento, [sede], oggetto=CH_SEGNALA, tipo=TIPO
    )
    if voce is not None:
        await registro.registra(voce, conn)


async def registra(
    conn: AsyncConnection,
    servizio: visite.ServizioVisite,
    attore: identita.Attore,
    op: uuid.UUID,
    dispositivo: uuid.UUID,
    cliente: uuid.UUID,
    dati: Imprevisto | FineTurno,
    accaduto: datetime,
    ricevuta: datetime,
    solo_segnalazione: bool,
) -> tuple[Literal["applied", "duplicate"], uuid.UUID | None]:
    """L'esito e, se serve cercare alternative, il job da pubblicare a transazione conclusa."""
    t = attore.tenant_id
    fine = isinstance(dati, FineTurno)
    tipo = "fine_turno" if fine else "imprevisto"
    motivo = dati.reason if isinstance(dati, FineTurno) else dati.category
    await conn.execute(_FILA, {"chiave": f"segnalazione:{t}:{op}"})
    gia = (await conn.execute(_PER_CLIENTE, {"t": t, "cid": cliente})).one_or_none()
    if gia is not None:
        if tuple(gia) != (tipo, op, motivo, dati.note):
            raise SegnalazioneDuplicata(M_DUPLICATO, None, None, CH_SEGNALA)
        return "duplicate", None
    if not permessi.sedi_abilitate(attore, CH_SEGNALA):
        raise account.NonConsentito("permesso_negato", None, attore.site_ids, CH_SEGNALA)
    ora = min(accaduto.astimezone(UTC), ricevuta)
    sede: uuid.UUID = (await conn.execute(_SEDE_ALLORA, {"t": t, "op": op, "ora": ora})).scalar_one()
    visita, turno, gia_assente = None, None, False
    if isinstance(dati, Imprevisto) and dati.visit_id is not None:
        sua = (await conn.execute(_SUA_VISITA, {"t": t, "v": dati.visit_id, "op": op})).scalar_one_or_none()
        if sua is not None:  # mai stata sua: la segnalazione vale lo stesso, senza la visita
            sede, visita = sua, dati.visit_id
    if fine:
        turno = (await conn.execute(_TURNO, {"t": t, "op": op, "ora": ora})).one_or_none()
        if turno is not None:
            sede = turno[1]
            # gia assente fino alla fine di quel turno (se l'ufficio l'aveva accorciata, invece, si riparte)
            assente = {"t": t, "op": op, "motivo": MOTIVO_ASSENZA, "ora": ricevuta, "fine": turno[3]}
            gia_assente = (await conn.execute(_GIA_FINITO, assente)).first() is not None
            uguale = {"t": t, "op": op, "turno": turno[0], "motivo": motivo, "nota": dati.note}
            if gia_assente and (await conn.execute(_STESSA_FINE, uguale)).first() is not None:
                return "duplicate", None  # con un altro motivo o un'altra nota l'ufficio la riceve lo stesso
    fuso = ZoneInfo(str((await conn.execute(_FUSO, {"t": t, "s": sede})).scalar_one()))
    creata = await conn.execute(
        _CREA,
        {
            "t": t, "s": sede, "op": op, "tipo": tipo, "ora": ora, "a": attore.account_id, "motivo": motivo,
            "giorno": turno[2] if turno else ora.astimezone(fuso).date(), "cid": cliente, "turno": turno[0] if turno else None,
            "fine": turno[3] if turno else None, "nota": dati.note, "v": visita, "d": dispositivo, "ricevuta": ricevuta,
        },
    )  # fmt: skip
    evento: uuid.UUID = creata.scalar_one()
    await _traccia(servizio.registro, conn, attore, evento, sede)
    if turno is None or turno[3] <= ricevuta or solo_segnalazione or gia_assente:
        return "applied", None
    await assenze.blocca_operatori(conn, t, [op])
    assenza = uuid.uuid4()
    await conn.execute(
        assenze._CREA,
        {
            "id": assenza, "t": t, "s": sede, "o": op, "da": ricevuta, "a": turno[3], "motivo": MOTIVO_ASSENZA, "mezzo": None,
            "fermo": None, "by": attore.account_id,
        },
    )  # fmt: skip
    colpite = await rivalutazione.assenza_cambiata(
        conn, attore, sede, assenza, ricevuta, op, ricevuta, turno[3], False
    )
    if not colpite:
        return "applied", None
    lavoro = uuid.uuid4()
    await previsioni.accoda(conn, t, sede, lavoro, f"{SOGGETTO_JOB}{evento}")
    return "applied", lavoro


async def visite_scoperte(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, evento: uuid.UUID
) -> Sequence[uuid.UUID]:
    return [r[0] for r in await conn.execute(DA_RIPIANIFICARE, {"t": t, "s": s, "e": evento})]
