"""Recupero in giornata di una visita non eseguita (W-OPS-005; REQ-OPS-005; CA-OPS-005-01; BR-EXE-005; PER-022; DEC-156; DoR M08 §6).

L'ufficio chiede il recupero: nella stessa richiesta nasce un'occorrenza in attesa, con la stessa prestazione e la finestra da adesso
a fine giornata. Non prenota niente: ricerca degli slot, verifica col paziente e conferma restano quelle di sempre. La visita non
eseguita resta com'e, col suo motivo. Un recupero vivo per visita: chiederlo di nuovo restituisce quello che c'e.
"""

# ruff: noqa: E501 (testo lungo; SQL)
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    annullamenti,
    conferma,
    identita,
    modifiche,
    richieste,
    ricorrenze,
    sedi,
    storico,
    visite,
)
from hcm_backend.pianificazione import Verifica

CH_RECUPERO = richieste.CH_RICHIESTE  # PER-022: nasce un'occorrenza della richiesta
A_RECUPERO = "visite.recupero"
EVENTO = "visita.recupero_chiesto"
M_NON_RECUPERABILE = "visita_non_recuperabile"
M_TARDI = "recupero_troppo_tardi"


class VisitaNonRecuperabile(account.ConflittoRisorsa):
    voce = (M_NON_RECUPERABILE, "Si recupera solo una visita non eseguita, nello stesso giorno")


class RecuperoTroppoTardi(account.ConflittoRisorsa):
    voce = (M_TARDI, "La visita non sta piu nel resto della giornata")


class RecEsito(BaseModel):
    """`created` falso: il recupero c'era gia."""

    request_id: uuid.UUID
    occurrence_id: uuid.UUID
    created: bool


_VISITA = text(
    "SELECT o.request_id, o.request_line_id, l.service_revision_id, l.authorized_duration_s, o.intended_date, s.timezone, "
    "COALESCE((SELECT y.state FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active), 'da_eseguire'), "
    "v.lifecycle_state FROM visit v JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id "
    "JOIN site s ON s.tenant_id = v.tenant_id AND s.id = v.site_id WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = :v"
)
_NUMERO = text(
    "SELECT count(*) + 1 FROM occurrence WHERE tenant_id = :t AND request_line_id = :l AND recovers_visit_id IS NOT NULL "
    "AND intended_date = :g"
)


def finestra(adesso: datetime, giorno: date, fuso: str) -> tuple[datetime, datetime]:
    """Dal prossimo minuto intero alla mezzanotte locale."""
    inizio = adesso.replace(second=0, microsecond=0) + timedelta(minutes=1)
    fine = datetime.combine(giorno + timedelta(days=1), time.min, ZoneInfo(fuso)).astimezone(UTC)
    return inizio, fine


async def recupera(
    servizio: conferma.ServizioConferma, sede: sedi.SedeAttiva, visita: uuid.UUID, verifica: Verifica
) -> RecEsito:
    s = sede.site_id

    async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> RecEsito:
        t = attore.tenant_id
        chiave = {"t": t, "s": s, "v": visita}
        r = (await conn.execute(_VISITA, chiave)).one_or_none()
        if r is None:
            raise account.NonTrovato(modifiche.M_VISITA, None, {s}, CH_RECUPERO)
        richiesta, riga, revisione, durata, giorno, fuso = r[:6]
        await annullamenti.blocca_giorni(conn, t, s, [giorno])
        await annullamenti.blocca_richiesta(conn, t, s, richiesta, CH_RECUPERO)
        r = (await conn.execute(_VISITA, chiave)).one()  # riletta sotto lock
        if (
            r[7] != "confermata"
            or r[6] != "non_eseguita"
            or adesso.astimezone(ZoneInfo(fuso)).date() != giorno
        ):
            raise VisitaNonRecuperabile(M_NON_RECUPERABILE, visita, {s}, CH_RECUPERO)
        vivo = (await conn.execute(visite._RECUPERO, {"t": t, "i": visita})).one_or_none()
        if vivo is not None:
            return RecEsito(request_id=richiesta, occurrence_id=vivo[0], created=False)
        inizio, fine = finestra(adesso, giorno, fuso)
        if inizio + timedelta(seconds=durata) > fine:
            raise RecuperoTroppoTardi(M_TARDI, visita, {s}, CH_RECUPERO)
        numero = (await conn.execute(_NUMERO, {"t": t, "l": riga, "g": giorno})).scalar_one()
        prevista = ricorrenze.OccorrenzaPrevista(f"v{numero}:{giorno.isoformat()}", giorno, inizio, fine)
        [nuova] = await richieste.inserisci_occorrenze(
            conn, t, s, richiesta, riga, None, revisione, [prevista], visita
        )
        await annullamenti.incrementa_giorni(conn, t, s, [giorno])
        await storico.registra(
            conn,
            tenant_id=t,
            site_id=s,
            aggregate_type="visita",
            aggregate_id=visita,
            event_type=EVENTO,
            actor_account_id=attore.account_id,
            after={"occorrenza": str(nuova)},
        )
        await richieste.registra_evento(
            conn, attore, s, richiesta, "recupero_chiesto", None,
            {"occorrenza": str(nuova), "state": await annullamenti.stato_richiesta(conn, t, richiesta)},
        )  # fmt: skip
        return RecEsito(request_id=richiesta, occurrence_id=nuova, created=True)

    return await annullamenti.in_transazione(
        servizio, sede, A_RECUPERO, visite.TIPO, CH_RECUPERO, visita, verifica, corpo
    )
