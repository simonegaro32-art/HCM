"""Il profilo e i turni di chi usa l'app (W-APP-006; CA-APP-006-01; HCM-08 `M/profile`, `M/shifts`; DEC-164; DoR M08 §8).

Solo lettura e solo di se: nome, codice, qualifiche di oggi, sede principale e sede di adesso, trasferimenti in corso o in arrivo,
turni. Nessun mezzo, nessun conteggio di visite, nessuna modifica: i dati li cambia l'ufficio (REQ-APP-006, REQ-APP-012).
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from pydantic import BaseModel
from sqlalchemy import text

from hcm_backend import account, visite
from hcm_backend.realtime import Sessione
from hcm_backend.turni import Tipo

A_PROFILO = "profilo.mio"
A_TURNI = "profilo.miei_turni"
CH_PROFILO = "operativo.agenda_visita.consultare"  # PER-033: cio che lo riguarda nel suo lavoro
GIORNI_MASSIMI = 42


class ProSede(BaseModel):
    id: uuid.UUID
    name: str
    timezone: str


class ProTrasferimento(BaseModel):
    site_name: str
    timezone: str
    starts_at: datetime
    ends_at: datetime
    current: bool


class ProOperatore(BaseModel):
    code: str
    first_name: str
    last_name: str
    qualifications: list[str]
    main_site: ProSede
    current_site: ProSede
    transfers: list[ProTrasferimento]


class ProProfilo(BaseModel):
    """`operator` assente: l'accesso non e ancora collegato a un operatore."""

    username: str
    operator: ProOperatore | None
    as_of: datetime


class ProSegmento(BaseModel):
    kind: Tipo
    starts_at: datetime
    ends_at: datetime


class ProTurno(BaseModel):
    service_date: date
    site_name: str
    timezone: str
    segments: list[ProSegmento]


class ProAssenza(BaseModel):
    """Quando, mai perche."""

    starts_at: datetime
    ends_at: datetime | None


class ProTurni(BaseModel):
    items: list[ProTurno]
    absences: list[ProAssenza]
    timezone: str
    as_of: datetime


_OPERATORE = text(
    "SELECT o.code, o.first_name, o.last_name, o.main_site_id, s.name, s.timezone FROM operator o "
    "JOIN site s ON s.tenant_id = o.tenant_id AND s.id = o.main_site_id WHERE o.tenant_id = :t AND o.id = :op"
)
_UTENTE = text("SELECT username_normalized FROM account WHERE tenant_id = :t AND id = :a")
_QUALIFICHE = text(
    "SELECT q.label FROM operator_qualification x JOIN qualification q ON q.tenant_id = x.tenant_id AND q.id = x.qualification_id "
    "WHERE x.tenant_id = :t AND x.operator_id = :op AND x.valid_from <= :oggi AND (x.valid_to IS NULL OR x.valid_to >= :oggi) "
    "ORDER BY q.label"
)
_TRASFERIMENTI = text(
    "SELECT s.id, s.name, s.timezone, lower(a.period), upper(a.period) FROM operator_site_assignment a "
    "JOIN site s ON s.tenant_id = a.tenant_id AND s.id = a.destination_site_id "
    "WHERE a.tenant_id = :t AND a.operator_id = :op AND a.cancelled_at IS NULL AND upper(a.period) > :ora ORDER BY lower(a.period), a.id LIMIT 10"
)
_TURNI = text(
    "SELECT r.id, r.service_date, s.name, s.timezone, g.kind, lower(g.period), upper(g.period) FROM shift_revision r "
    "JOIN site s ON s.tenant_id = r.tenant_id AND s.id = r.site_id "
    "JOIN shift_segment g ON g.tenant_id = r.tenant_id AND g.shift_revision_id = r.id "
    "WHERE r.tenant_id = :t AND r.operator_id = :op AND r.superseded_at IS NULL AND r.service_date BETWEEN :da AND :a "
    "ORDER BY r.service_date, lower(g.period), r.id"
)
_ASSENZE = text(
    "SELECT lower(period), upper(period) FROM operator_unavailability WHERE tenant_id = :t AND operator_id = :op AND cancelled_at IS NULL "
    "AND period && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)') ORDER BY lower(period), id"
)


class ServizioProfilo:
    def __init__(self, servizio: visite.ServizioVisite) -> None:
        self.visite, self.orologio = servizio, servizio.orologio

    async def profilo(self, sessione: Sessione) -> ProProfilo:
        async with self.visite.scrittura(sessione, A_PROFILO) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione, CH_PROFILO)
            ora, t = self.orologio(), attore.tenant_id
            nome = (await conn.execute(_UTENTE, {"t": t, "a": attore.account_id})).scalar_one()
            if op is None:
                return ProProfilo(username=nome, operator=None, as_of=ora)
            r = (await conn.execute(_OPERATORE, {"t": t, "op": op})).one()
            principale = ProSede(id=r[3], name=r[4], timezone=r[5])
            oggi = ora.astimezone(ZoneInfo(r[5])).date()
            qualifiche = (await conn.execute(_QUALIFICHE, {"t": t, "op": op, "oggi": oggi})).scalars().all()
            righe = (await conn.execute(_TRASFERIMENTI, {"t": t, "op": op, "ora": ora})).all()
        adesso = next((ProSede(id=x[0], name=x[1], timezone=x[2]) for x in righe if x[3] <= ora), principale)
        return ProProfilo(
            username=nome,
            operator=ProOperatore(
                code=r[0],
                first_name=r[1],
                last_name=r[2],
                qualifications=list(qualifiche),
                main_site=principale,
                current_site=adesso,
                transfers=[
                    ProTrasferimento(
                        site_name=x[1], timezone=x[2], starts_at=x[3], ends_at=x[4], current=x[3] <= ora
                    )
                    for x in righe
                ],
            ),
            as_of=ora,
        )

    async def turni(self, sessione: Sessione, da: date, a: date) -> ProTurni:
        async with self.visite.scrittura(sessione, A_TURNI) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione, CH_PROFILO)
            if not 0 <= (a - da).days < GIORNI_MASSIMI:
                raise account.RichiestaNonValida(visite.M_FINESTRA, None, attore.site_ids, CH_PROFILO, "to")
            ora, t = self.orologio(), attore.tenant_id
            if op is None:
                return ProTurni(items=[], absences=[], timezone="Europe/Rome", as_of=ora)
            fuso = str((await conn.execute(_OPERATORE, {"t": t, "op": op})).one()[5])
            inizio, fine = visite.confini(da, a, ZoneInfo(fuso))
            righe = (await conn.execute(_TURNI, {"t": t, "op": op, "da": da, "a": a})).all()
            valori = {"t": t, "op": op, "da": inizio - timedelta(days=1), "a": fine + timedelta(days=1)}
            assenze = (await conn.execute(_ASSENZE, valori)).all()
        giorni: dict[uuid.UUID, ProTurno] = {}
        for i, giorno, sede, z, tipo, dal, al in righe:
            turno = giorni.setdefault(
                i, ProTurno(service_date=giorno, site_name=sede, timezone=z, segments=[])
            )
            turno.segments.append(ProSegmento(kind=tipo, starts_at=dal, ends_at=al))
        return ProTurni(
            items=list(giorni.values()),
            absences=[ProAssenza(starts_at=x[0], ends_at=x[1]) for x in assenze],
            timezone=fuso,
            as_of=ora,
        )
