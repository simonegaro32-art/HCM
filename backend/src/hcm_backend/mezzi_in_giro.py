"""Posizione SIMULATA dei mezzi, rientro in ritardo e mappa dell'ufficio (W-OPS-009, W-OPS-010, W-SEC-010, W-VEH-009; CA-OPS-009-01,
CA-OPS-010-01, CA-SEC-010-01, CA-VEH-009-01; PER-032; BR-GPS-001…006, BR-VEH-004, BR-VEH-006; DEC-165, DEC-166; DoR M08 §9).

- Una posizione e del MEZZO, mai di una persona. Arriva solo da una sorgente simulata: il database non accetta altro. Quella nuova
  sovrascrive quella di prima; una piu vecchia si ignora; dopo 24 ore si cancella. I punti non entrano in audit, storico, avvisi o log.
- `stale`: calcolato quando si legge, con `gps_stale_minutes` della sede. L'avviso invece riguarda solo un mezzo che adesso e fuori: lo
  apre `controlla` (ogni minuto, dal programmatore) e lo chiude il primo dato valido.
- Rientro atteso: gli orari previsti di `previsioni.py`, non la posizione; finche una visita resta aperta non puo essere prima di
  adesso. Si segnala oltre `delay_tolerance_minutes`, oppure, anche sotto la soglia, se il mezzo ha un'altra uscita prima.
- Rientrato (DEC-75): la squadra ha chiuso tutte le visite e l'ora attesa e passata, oppure l'ufficio ha registrato il rientro. L'ora
  prevista da sola non basta mai (BR-VEH-004).
- La posizione simulata non cambia nessun orario previsto e nessuna visita.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import re
import uuid
from collections import defaultdict
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, Field
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, esecuzione, parametri, permessi, sedi, viaggi, visite
from hcm_backend.orari_reali import RIENTRO_GIRO

A_MAPPA = "mezzi.mappa"
CH_MAPPA = "operativo.mappa_mezzi.consultare"  # PER-032
SOGLIA_SEGNALE = "gps_stale_minutes"
SOGLIA_RITARDO = "delay_tolerance_minutes"
SORGENTE = "simulata"
# VALORI PROVVISORI
CONSERVA = timedelta(hours=24)
TOLLERANZA_FUTURO = timedelta(minutes=5)
SENZA_RIENTRO = timedelta(
    hours=12
)  # nessuno ha registrato il rientro: dopo, il ritardo previsto non dice piu nulla
_IDS = ARRAY(PGUUID(as_uuid=True))


class MapPunto(BaseModel):
    """Gradi: `x` est, `y` nord, come le coordinate della sede."""

    x: float
    y: float


class MapSegnale(BaseModel):
    """L'ultimo dato ricevuto. `stale`: piu vecchio della soglia, quindi non dice dov'e adesso."""

    coordinates: MapPunto
    observed_at: datetime
    stale: bool
    source: Literal["simulata"]


class MapTappa(BaseModel):
    visit_id: uuid.UUID
    coordinates: MapPunto | None
    agreed_start: datetime
    expected_start: datetime
    execution_state: esecuzione.StatoEsecuzione
    patient_name: str | None


class MapGiro(BaseModel):
    """`expected_return`: mai prima di adesso finche una visita e aperta. `late`: rientro oltre la tolleranza della sede, o dopo l'ora in cui lo stesso mezzo deve ripartire (`next_departure`)."""

    id: uuid.UUID
    planned_departure: datetime
    planned_return: datetime
    expected_return: datetime
    next_departure: datetime | None
    late: bool
    conflict: bool
    team: list[visite.VisOperatore] = Field(description="La squadra prevista sul mezzo, non dove si trova")
    stops: list[MapTappa]


class MapMezzo(BaseModel):
    vehicle_id: uuid.UUID
    code: str
    signal: MapSegnale | None
    route: MapGiro | None = Field(description="Il giro in corso; nullo se il mezzo non dovrebbe essere fuori")


class MapMappa(BaseModel):
    """I mezzi fuori adesso e quelli con un dato delle ultime 24 ore. `simulated`: nessun dato viene da un GPS vero."""

    site_name: str
    timezone: str
    site_coordinates: MapPunto | None
    stale_after_minutes: int
    simulated: Literal[True] = True
    vehicles: list[MapMezzo]
    as_of: datetime


# --- SQL -------------------------------------------------------------------------------------------------------------

_APERTE = (
    "EXISTS (SELECT 1 FROM visit_role_assignment a JOIN visit v ON v.tenant_id = a.tenant_id AND v.id = a.visit_id "
    "AND v.current_schedule_revision_id = a.visit_schedule_revision_id AND v.lifecycle_state = 'confermata' "
    f"WHERE a.tenant_id = b.tenant_id AND a.route_block_id = b.id AND {esecuzione.NON_CHIUSA_SQL})"
)
# I giri partiti e non ancora rientrati. Rientrato: tutte le visite chiuse e l'ora attesa passata; una registrazione dopo che la
# squadra era gia dalla prima visita; un lavoro fatto in un giro successivo dello stesso mezzo. Alias `b`.
# Un rientro registrato prima che il giro abbia un arrivo puo essere quello del giro PRIMA, tornato tardi: allora chiude solo quello.
_DI_PRIMA = (
    "EXISTS (SELECT 1 FROM vehicle_commitment k JOIN route_block pr ON pr.tenant_id = k.tenant_id AND pr.id = k.route_block_id "
    "WHERE k.tenant_id = b.tenant_id AND k.vehicle_id = b.vehicle_id AND k.active AND pr.planned_departure < b.planned_departure "
    "AND pr.planned_return > b.planned_departure - interval '2 days' "
    # oltre questo tempo quel giro non conta piu come fuori (`FUORI`)
    f"AND {re.sub(r'\bb\.', 'pr.', RIENTRO_GIRO)} > CAST(:ora AS timestamptz) - CAST(:oltre AS interval) "
    f"AND ({re.sub(r'\bb\.', 'pr.', RIENTRO_GIRO)} > b.planned_departure OR {re.sub(r'\bb\.', 'pr.', _APERTE)}) "
    "AND NOT EXISTS (SELECT 1 FROM vehicle_operational_event r2 WHERE r2.tenant_id = r.tenant_id AND r2.vehicle_id = r.vehicle_id "
    "AND r2.type = 'rientro' AND r2.occurred_at > pr.planned_departure AND r2.occurred_at < r.occurred_at) "
    "AND NOT EXISTS (SELECT 1 FROM visit_role_assignment a JOIN visit_execution y ON y.tenant_id = a.tenant_id AND y.visit_id = a.visit_id "
    "AND y.active AND y.arrived_at <= r.occurred_at WHERE a.tenant_id = b.tenant_id AND a.route_block_id = b.id))"
)
_RIENTRATO = (
    f"(NOT {_APERTE} AND {RIENTRO_GIRO} <= CAST(:ora AS timestamptz)) OR "
    "EXISTS (SELECT 1 FROM vehicle_operational_event r WHERE r.tenant_id = b.tenant_id AND r.vehicle_id = b.vehicle_id "
    "AND r.type = 'rientro' AND r.occurred_at > COALESCE((SELECT min(COALESCE(y.arrived_at, y.closed_at)) FROM route_stop z "
    "JOIN visit_schedule_revision vr ON vr.tenant_id = z.tenant_id AND vr.id = z.visit_schedule_revision_id "
    "JOIN visit_execution y ON y.tenant_id = vr.tenant_id AND y.visit_id = vr.visit_id AND y.active "
    "WHERE z.tenant_id = b.tenant_id AND z.route_block_id = b.id), b.planned_departure) "
    f"AND NOT {_DI_PRIMA}) "
    "OR EXISTS (SELECT 1 FROM vehicle_commitment k JOIN route_block d ON d.tenant_id = k.tenant_id AND d.id = k.route_block_id "
    "AND d.planned_departure > b.planned_departure JOIN route_stop z ON z.tenant_id = d.tenant_id AND z.route_block_id = d.id "
    "JOIN visit_schedule_revision vr ON vr.tenant_id = z.tenant_id AND vr.id = z.visit_schedule_revision_id "
    "JOIN visit_execution y ON y.tenant_id = vr.tenant_id AND y.visit_id = vr.visit_id AND y.active AND y.arrived_at IS NOT NULL "
    "WHERE k.tenant_id = b.tenant_id AND k.vehicle_id = b.vehicle_id AND k.active)"
)
FUORI = text(
    f"SELECT b.id, b.vehicle_id, b.planned_departure, b.planned_return, GREATEST({RIENTRO_GIRO}, CAST(:ora AS timestamptz)) AS atteso, "
    "(SELECT min(d.planned_departure) FROM vehicle_commitment k JOIN route_block d ON d.tenant_id = k.tenant_id AND d.id = k.route_block_id "
    "WHERE k.tenant_id = b.tenant_id AND k.vehicle_id = b.vehicle_id AND k.active AND d.planned_departure >= b.planned_return), "
    f"{RIENTRO_GIRO} AS dalle_registrazioni "
    "FROM route_block b JOIN vehicle_commitment c ON c.tenant_id = b.tenant_id AND c.route_block_id = b.id AND c.active "
    "WHERE b.tenant_id = :t AND b.site_id = :s AND b.planned_departure <= CAST(:ora AS timestamptz) "
    "AND b.planned_return > CAST(:ora AS timestamptz) - interval '2 days' "
    f"AND {RIENTRO_GIRO} > CAST(:ora AS timestamptz) - CAST(:oltre AS interval) AND NOT ({_RIENTRATO}) "
    "ORDER BY b.vehicle_id, b.planned_departure"
)
_RITARDO = text(
    "INSERT INTO vehicle_late_return AS r (tenant_id, site_id, vehicle_id, route_block_id, planned_return, expected_return, reported_return, next_departure, state) "
    "VALUES (:t, :s, :m, :b, :previsto, :atteso, :registrato, :prossima, 'aperto') ON CONFLICT (tenant_id, vehicle_id) DO UPDATE SET "
    "route_block_id = EXCLUDED.route_block_id, planned_return = EXCLUDED.planned_return, expected_return = EXCLUDED.expected_return, "
    "reported_return = EXCLUDED.reported_return, next_departure = EXCLUDED.next_departure, state = 'aperto' "
    "WHERE (r.state, r.route_block_id, r.planned_return, r.expected_return, r.reported_return, r.next_departure) IS DISTINCT FROM "
    "('aperto', EXCLUDED.route_block_id, EXCLUDED.planned_return, EXCLUDED.expected_return, EXCLUDED.reported_return, EXCLUDED.next_departure)"
)
_RITARDI_APERTI = text(
    "SELECT vehicle_id, route_block_id, reported_return FROM vehicle_late_return "
    "WHERE tenant_id = :t AND site_id = :s AND state = 'aperto' ORDER BY vehicle_id FOR UPDATE"
)
_RITARDO_CHIUDI = text(
    "UPDATE vehicle_late_return SET state = 'chiuso' WHERE tenant_id = :t AND vehicle_id = :m AND state = 'aperto'"
)
# un'uscita dello stesso mezzo che il ritardo registrato tocca adesso e prima non toccava
_NUOVO_SCONTRO = text(
    "SELECT EXISTS (SELECT 1 FROM vehicle_commitment k JOIN route_block d ON d.tenant_id = k.tenant_id AND d.id = k.route_block_id "
    "WHERE k.tenant_id = :t AND k.vehicle_id = :m AND k.active AND d.planned_departure >= CAST(:prima AS timestamptz) "
    "AND d.planned_departure < CAST(:adesso AS timestamptz))"
)
# le uscite che il mezzo di quel giro non riesce a cominciare in tempo (`previsioni_job.dopo_rientro`)
GIRI_DOPO = text(
    "SELECT d.id FROM vehicle_late_return r JOIN vehicle_commitment k ON k.tenant_id = r.tenant_id AND k.vehicle_id = r.vehicle_id AND k.active "
    "JOIN route_block d ON d.tenant_id = k.tenant_id AND d.id = k.route_block_id "
    "WHERE r.tenant_id = :t AND r.site_id = :s AND r.route_block_id = :b AND r.state = 'aperto' "
    "AND d.planned_departure >= r.planned_return AND d.planned_departure < r.expected_return ORDER BY d.planned_departure, d.id"
)
# le sedi con un mezzo che puo essere fuori, un dato ancora conservato o un ritardo ancora aperto
SEDI = text(
    "SELECT s.id FROM site s WHERE s.tenant_id = :t AND ("
    "EXISTS (SELECT 1 FROM route_block b JOIN vehicle_commitment c ON c.tenant_id = b.tenant_id AND c.route_block_id = b.id AND c.active "
    "WHERE b.tenant_id = s.tenant_id AND b.site_id = s.id AND b.planned_departure <= CAST(:ora AS timestamptz) "
    "AND b.planned_return > CAST(:ora AS timestamptz) - interval '2 days') "
    "OR EXISTS (SELECT 1 FROM vehicle_position_current p WHERE p.tenant_id = s.tenant_id AND p.site_id = s.id) "
    "OR EXISTS (SELECT 1 FROM vehicle_late_return r WHERE r.tenant_id = s.tenant_id AND r.site_id = s.id AND r.state = 'aperto')) ORDER BY s.id"
)
_RICEVI = text(
    "INSERT INTO vehicle_position_current AS p (tenant_id, site_id, vehicle_id, observed_at, received_at, coordinates, source) "
    "SELECT m.tenant_id, m.site_id, m.id, CAST(:osservata AS timestamptz), CAST(:ricevuta AS timestamptz), "
    "point(CAST(:x AS float8), CAST(:y AS float8)), :sorgente FROM vehicle m "
    "WHERE m.tenant_id = :t AND m.id = :m ON CONFLICT (tenant_id, vehicle_id) DO UPDATE SET observed_at = EXCLUDED.observed_at, "
    "received_at = EXCLUDED.received_at, coordinates = EXCLUDED.coordinates, "
    "stale_since = CASE WHEN EXCLUDED.observed_at > p.observed_at AND EXCLUDED.observed_at >= :valido THEN NULL ELSE p.stale_since END "
    "WHERE EXCLUDED.observed_at > p.observed_at RETURNING 1"
)
# la riga di un mezzo ancora fuori resta, senza il punto: l'avviso si chiude con un dato nuovo o col rientro, non perche passa il tempo
_DIMENTICA = text(
    "UPDATE vehicle_position_current SET coordinates = NULL WHERE tenant_id = :t AND site_id = :s AND observed_at < :limite "
    "AND coordinates IS NOT NULL"
)
_VECCHIE = text(
    "UPDATE vehicle_position_current SET stale_since = CASE WHEN vehicle_id = ANY(:fuori) AND observed_at < :soglia "
    "THEN CAST(:ora AS timestamptz) END WHERE tenant_id = :t AND site_id = :s "
    "AND (stale_since IS NOT NULL) <> (vehicle_id = ANY(:fuori) AND observed_at < :soglia)"
).bindparams(bindparam("fuori", type_=_IDS))
_CANCELLA = text(
    "DELETE FROM vehicle_position_current WHERE tenant_id = :t AND site_id = :s AND observed_at < :limite "
    "AND NOT vehicle_id = ANY(:fuori)"
).bindparams(bindparam("fuori", type_=_IDS))
_SEGNALI = text(
    "SELECT vehicle_id, coordinates[0], coordinates[1], observed_at FROM vehicle_position_current "
    "WHERE tenant_id = :t AND site_id = :s AND observed_at >= :limite"
)
_MEZZI = text(
    "SELECT id, code FROM vehicle WHERE tenant_id = :t AND site_id = :s AND id = ANY(:ids) ORDER BY code, id"
).bindparams(bindparam("ids", type_=_IDS))
_SQUADRE = text(
    "SELECT m.route_block_id, o.id, o.last_name || ' ' || o.first_name FROM route_block_member m "
    "JOIN operator o ON o.tenant_id = m.tenant_id AND o.id = m.operator_id WHERE m.tenant_id = :t AND m.route_block_id = ANY(:ids) "
    "ORDER BY o.last_name, o.id"
).bindparams(bindparam("ids", type_=_IDS))
_VEDE_PAZIENTE = (
    "CAST(:paz AS boolean) AND EXISTS (SELECT 1 FROM patient_site_access x WHERE x.tenant_id = v.tenant_id AND x.site_id = v.site_id "
    "AND x.patient_id = q.patient_id AND x.revoked_at IS NULL)"
)
_TAPPE = text(
    # il punto e l'indirizzo del paziente: come il nome, solo a chi puo vederlo
    f"SELECT DISTINCT a.route_block_id, v.id, CASE WHEN {_VEDE_PAZIENTE} THEN n.coordinates[0] END, "
    f"CASE WHEN {_VEDE_PAZIENTE} THEN n.coordinates[1] END, g.agreed_start, "
    "COALESCE((SELECT e.expected_start FROM visit_eta e WHERE e.tenant_id = v.tenant_id AND e.visit_id = v.id "
    "AND e.schedule_revision_id = v.current_schedule_revision_id), GREATEST(g.agreed_start, (SELECT max(st.planned_start) FROM route_stop st "
    "WHERE st.tenant_id = v.tenant_id AND st.visit_schedule_revision_id = v.current_schedule_revision_id))) AS atteso, "
    "COALESCE((SELECT y.state FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active), 'da_eseguire'), "
    f"CASE WHEN {_VEDE_PAZIENTE} THEN (SELECT p.last_name || ' ' || p.first_name FROM patient p "
    "WHERE p.tenant_id = q.tenant_id AND p.id = q.patient_id) END, f.stop_order "
    "FROM visit_role_assignment a JOIN visit v ON v.tenant_id = a.tenant_id AND v.id = a.visit_id "
    "AND v.current_schedule_revision_id = a.visit_schedule_revision_id AND v.lifecycle_state = 'confermata' "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "JOIN visit_address_snapshot n ON n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id "
    "JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "JOIN service_request q ON q.tenant_id = o.tenant_id AND q.id = o.request_id "
    # l'ordine e quello del giro: un'urgenza puo stare davanti a una visita concordata prima
    "LEFT JOIN route_stop f ON f.tenant_id = a.tenant_id AND f.route_block_id = a.route_block_id "
    "AND f.visit_schedule_revision_id = a.visit_schedule_revision_id "
    "WHERE a.tenant_id = :t AND a.route_block_id = ANY(:ids) ORDER BY f.stop_order, g.agreed_start, v.id"
).bindparams(bindparam("ids", type_=_IDS))
_SEDE = text(
    "SELECT name, timezone, coordinates[0], coordinates[1] FROM site WHERE tenant_id = :t AND id = :s"
)


# --- Regole ----------------------------------------------------------------------------------------------------------


def in_ritardo(
    previsto: datetime, atteso: datetime, prossima: datetime | None, tolleranza_min: int
) -> tuple[bool, bool]:
    """(da segnalare, tocca l'uscita dopo). Un ritardo che tocca un impegno si segnala anche sotto la soglia (BR-VEH-006)."""
    scontro = prossima is not None and atteso > prossima
    return atteso > previsto and (scontro or atteso - previsto > timedelta(minutes=tolleranza_min)), scontro


async def fuori(conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, ora: datetime) -> list[Any]:
    return list((await conn.execute(FUORI, {"t": t, "s": s, "ora": ora, "oltre": SENZA_RIENTRO})).all())


def in_corso(righe: list[Any]) -> dict[uuid.UUID, Any]:
    """Il giro che ogni mezzo sta facendo: se ce ne sono due aperti, il primo, perche dal primo non e ancora tornato."""
    giri: dict[uuid.UUID, Any] = {}
    for r in righe:
        giri.setdefault(r[1], r)
    return giri


async def aggiorna_rientri(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, ora: datetime
) -> list[uuid.UUID]:
    """Apre, aggiorna o chiude il ritardo di ogni mezzo della sede. Restituisce i giri che da ADESSO impediscono l'uscita dopo dello
    stesso mezzo: per quelle visite si cercano le alternative."""
    tolleranza = int(await parametri.valore_di_sede(conn, t, s, SOGLIA_RITARDO))
    gia = {r[0]: (r[1], r[2]) for r in await conn.execute(_RITARDI_APERTI, {"t": t, "s": s})}
    giri = in_corso(await fuori(conn, t, s, ora))
    tardi = {m: r for m, r in giri.items() if in_ritardo(r[3], r[4], r[5], tolleranza)[0]}
    nuovi: list[uuid.UUID] = []
    for m in sorted({*gia, *tardi}, key=str):
        if m not in tardi:
            await conn.execute(_RITARDO_CHIUDI, {"t": t, "m": m})
            continue
        r = tardi[m]
        await conn.execute(
            _RITARDO,
            {
                "t": t,
                "s": s,
                "m": m,
                "b": r[0],
                "previsto": r[3],
                "atteso": r[4],
                "registrato": r[6],
                "prossima": r[5],
            },
        )
        prima = max(gia[m][1], r[3]) if m in gia and gia[m][0] == r[0] else r[3]
        if (
            await conn.execute(_NUOVO_SCONTRO, {"t": t, "m": m, "prima": prima, "adesso": r[6]})
        ).scalar_one():
            nuovi.append(r[0])
    return nuovi


async def ricevi(
    conn: AsyncConnection,
    t: uuid.UUID,
    mezzo: uuid.UUID,
    punto: viaggi.Punto,
    osservata: datetime,
    ora: datetime,
    soglia_min: int,
) -> bool:
    """Un dato dalla sorgente simulata. False se si ignora: mezzo sconosciuto, istante impossibile, dato gia superato."""
    if osservata > ora + TOLLERANZA_FUTURO or osservata < ora - CONSERVA:
        return False
    osservata = min(osservata, ora)
    valori = {
        "t": t, "m": mezzo, "x": punto.x, "y": punto.y, "osservata": osservata, "ricevuta": ora, "sorgente": SORGENTE,
        "valido": ora - timedelta(minutes=soglia_min),
    }  # fmt: skip
    return (await conn.execute(_RICEVI, valori)).first() is not None


async def controlla(conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, ora: datetime) -> list[uuid.UUID]:
    """Il controllo di ogni minuto: segnali vecchi dei mezzi fuori, punti da cancellare, rientri in ritardo. Vedi `aggiorna_rientri`."""
    minuti = int(await parametri.valore_di_sede(conn, t, s, SOGLIA_SEGNALE))
    in_giro = {r[1] for r in await fuori(conn, t, s, ora)}
    vecchi = {"t": t, "s": s, "limite": ora - CONSERVA}
    await conn.execute(_CANCELLA, {**vecchi, "fuori": list(in_giro)})
    await conn.execute(_DIMENTICA, vecchi)
    await conn.execute(
        _VECCHIE,
        {"t": t, "s": s, "ora": ora, "soglia": ora - timedelta(minutes=minuti), "fuori": list(in_giro)},
    )
    return await aggiorna_rientri(conn, t, s, ora)


# --- Mappa -----------------------------------------------------------------------------------------------------------


def _punto(x: float | None, y: float | None) -> MapPunto | None:
    return None if x is None or y is None else MapPunto(x=float(x), y=float(y))


class ServizioMezziInGiro:
    def __init__(self, servizio: visite.ServizioVisite) -> None:
        self.visite, self.orologio = servizio, servizio.orologio

    async def mappa(self, sede: sedi.SedeAttiva) -> MapMappa:
        async with self.visite.scrittura(sede.sessione, A_MAPPA) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await sedi.verifica_in(conn, sede, ora)
            if not permessi.consentito(attore, CH_MAPPA, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_MAPPA)
            t = attore.tenant_id
            vede_piano = permessi.consentito(attore, visite.CH_CALENDARIO, s)
            nome, fuso, x, y = (await conn.execute(_SEDE, {"t": t, "s": s})).one()
            minuti = int(await parametri.valore_di_sede(conn, t, s, SOGLIA_SEGNALE))
            tolleranza = int(await parametri.valore_di_sede(conn, t, s, SOGLIA_RITARDO))
            giri = in_corso(await fuori(conn, t, s, ora))
            ids = [r[0] for r in giri.values()]
            squadre: dict[uuid.UUID, list[visite.VisOperatore]] = defaultdict(list)
            tappe: dict[uuid.UUID, list[MapTappa]] = defaultdict(list)
            if vede_piano:
                for b, op, chi in await conn.execute(_SQUADRE, {"t": t, "ids": ids}):
                    squadre[b].append(visite.VisOperatore(id=op, name=chi))
                valori = {"t": t, "ids": ids, "paz": permessi.consentito(attore, visite.CH_PAZIENTE, s)}
                for q in await conn.execute(_TAPPE, valori):
                    tappe[q[0]].append(
                        MapTappa(
                            visit_id=q[1], coordinates=_punto(q[2], q[3]), agreed_start=q[4], expected_start=q[5],
                            execution_state=q[6], patient_name=q[7],
                        )
                    )  # fmt: skip
            soglia = ora - timedelta(minutes=minuti)
            segnali = {
                r[0]: MapSegnale(coordinates=MapPunto(x=r[1], y=r[2]), observed_at=r[3], stale=r[3] < soglia, source="simulata")
                for r in await conn.execute(_SEGNALI, {"t": t, "s": s, "limite": ora - CONSERVA})
            }  # fmt: skip
            mezzi = (await conn.execute(_MEZZI, {"t": t, "s": s, "ids": [*{*giri, *segnali}]})).all()
        voci = []
        for m, codice in mezzi:
            giro = None
            if (g := giri.get(m)) is not None:
                tardi, scontro = in_ritardo(g[3], g[4], g[5], tolleranza)
                giro = MapGiro(
                    id=g[0], planned_departure=g[2], planned_return=g[3], expected_return=g[4], next_departure=g[5], late=tardi,
                    conflict=scontro, team=squadre[g[0]], stops=tappe[g[0]],
                )  # fmt: skip
            voci.append(MapMezzo(vehicle_id=m, code=codice, signal=segnali.get(m), route=giro))
        return MapMappa(
            site_name=nome,
            timezone=fuso,
            site_coordinates=_punto(x, y),
            stale_after_minutes=minuti,
            vehicles=voci,
            as_of=ora,
        )
