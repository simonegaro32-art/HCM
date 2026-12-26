"""Lettura dei dati della pianificazione dal database (W-HUB-006, W-HUB-011; DoR M06 §7.4; DEC-94, DEC-98).

Trasforma le righe in strutture delle regole PURE (`slot.Occorrenza`, `slot.Risorse`): le usano sia la ricerca
degli slot (lettura breve, calcolo fuori dalla transazione) sia la conferma (rilettura sotto i lock di ambito, poi
`validatore.verifica`). Nessuna scrittura. Nessun dato personale: del paziente si legge solo l'identificativo e
le coordinate del domicilio corrente (mai nome, indirizzo o recapiti).

Scelte dichiarate:
- Gli operatori considerati sono quelli con un turno CORRENTE (`shift_revision` non superata) della sede nel periodo:
  il turno e per sede, quindi l'operatore e operativo nella sede (`nella_sede` vero). Un operatore senza turno non
  e mai proponibile (nessun turno standard inferito, CA-STA-005-01).
- `preferiti` (continuita): gli operatori delle altre occorrenze GIA confermate della stessa richiesta. Per una prestazione
  ricorrente contano prima quelli della stessa serie, con quante visite hanno ciascuno (`storia`, DEC-133).
- `giorni_con_turni`: i giorni con almeno un turno corrente della sede, anche vuoto, o dentro il periodo di un file dei
  turni confermato: li la sede ha detto che non lavora nessuno (DEC-135).
- I turni si leggono MENO le assenze dell'operatore, in qualunque sede siano registrate (DEC-136).
- Con `blocca` i turni, gli operatori e i veicoli letti si prendono `FOR SHARE`: una modifica concorrente di turno,
  stato o fermo attende la fine della conferma (DoR §7.8).
"""

# ruff: noqa: E501 (SQL; i frammenti sono costanti)
from __future__ import annotations

import dataclasses
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import giri, orari_reali, parametri, slot, stime, viaggi
from hcm_backend.assegnazione_veicoli import VeicoloCandidato
from hcm_backend.fattibilita import Margine
from hcm_backend.idoneita import (
    DotazioneOperatore,
    Posto,
    ProfiloOperatore,
    QualificaOperatore,
    RuoloRichiesto,
    posti,
)
from hcm_backend.turni import Segmento, senza_assenze

_IDS = ARRAY(PGUUID(as_uuid=True))

_SEDE = "SELECT timezone, coordinates[0], coordinates[1] FROM site WHERE tenant_id = :t AND id = :s"
_OCCORRENZE = (
    "SELECT o.id, o.request_id, o.planning_state, o.intended_date, o.window_start, o.window_end, "
    "l.window_mode, l.authorized_duration_s, l.service_revision_id, "
    # trasferita e non ancora presa in carico: nessuno la puo pianificare (DEC-108)
    "CASE WHEN EXISTS (SELECT 1 FROM request_transfer x WHERE x.tenant_id = r.tenant_id AND x.request_id = r.id "
    "AND x.state = 'in_attesa') THEN 'da_prendere_in_carico' ELSE r.state END, r.patient_id, a.id, "
    "a.coordinates[0], a.coordinates[1], l.id, "
    # la finestra dell'OCCORRENZA (puo essere stata spostata, DEC-107), in minuti dalla mezzanotte locale
    "extract(epoch FROM (o.window_start AT TIME ZONE s.timezone) - o.intended_date) / 60, "
    "extract(epoch FROM (o.window_end AT TIME ZONE s.timezone) - o.intended_date) / 60, r.priority, l.kind "
    "FROM occurrence o "
    "JOIN request_line l ON l.tenant_id = o.tenant_id AND l.request_id = o.request_id AND l.id = o.request_line_id "
    "JOIN service_request r ON r.tenant_id = o.tenant_id AND r.id = o.request_id "
    "JOIN site s ON s.tenant_id = o.tenant_id AND s.id = o.site_id "
    "LEFT JOIN patient_address a ON a.tenant_id = r.tenant_id AND a.patient_id = r.patient_id "
    "AND a.superseded_at IS NULL "
    "WHERE o.tenant_id = :t AND o.site_id = :s AND o.id = ANY(:ids) ORDER BY o.intended_date, o.id"
)
_POSTI = text(
    "SELECT occurrence_id, id, qualification_id FROM occurrence_role_slot "
    "WHERE tenant_id = :t AND occurrence_id = ANY(:ids) ORDER BY occurrence_id, slot_no"
).bindparams(bindparam("ids", type_=_IDS))
_DOTAZIONI_OCC = text(
    "SELECT DISTINCT occurrence_id, equipment_type_id FROM occurrence_equipment_requirement "
    "WHERE tenant_id = :t AND occurrence_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_PREFERITI = text(
    "SELECT x.id, a.operator_id, count(DISTINCT y.id) FILTER (WHERE y.request_line_id = x.request_line_id) FROM occurrence x "
    "JOIN occurrence y ON y.tenant_id = x.tenant_id AND y.request_id = x.request_id AND y.id <> x.id "
    "AND y.planning_state = 'confermata' "
    "JOIN visit v ON v.tenant_id = y.tenant_id AND v.occurrence_id = y.id AND v.lifecycle_state = 'confermata' "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "WHERE x.tenant_id = :t AND x.id = ANY(:ids) GROUP BY x.id, a.operator_id"
).bindparams(bindparam("ids", type_=_IDS))
_ALTRE_DATE = text(
    "SELECT o.request_line_id, o.intended_date FROM occurrence o WHERE o.tenant_id = :t AND o.site_id = :s "
    "AND o.request_line_id = ANY(:righe) AND o.planning_state <> 'annullata' AND NOT (o.id = ANY(:ids))"
).bindparams(bindparam("righe", type_=_IDS), bindparam("ids", type_=_IDS))


@dataclass(frozen=True)
class DatiOccorrenza:
    """Un'occorrenza letta dal database con cio che serve alla conferma (stati, riga, paziente, posti)."""

    occorrenza: slot.Occorrenza
    richiesta: uuid.UUID
    stato: str  # planning_state
    stato_richiesta: str
    paziente: uuid.UUID
    indirizzo: uuid.UUID | None  # domicilio corrente (None = nessun domicilio: DATA_UNAVAILABLE)
    riga: uuid.UUID
    revisione_prestazione: uuid.UUID
    finestra_locale: tuple[int, int]  # minuti dalla mezzanotte locale (inizio, fine)
    posti_id: dict[Posto, uuid.UUID]  # posto -> occurrence_role_slot.id


async def carica_occorrenze(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    ids: Sequence[uuid.UUID],
    *,
    blocca: bool = False,
) -> dict[uuid.UUID, DatiOccorrenza]:
    """Occorrenze della SEDE indicata (altre sedi o aziende: assenti dal risultato). `blocca` e accettato per
    simmetria ma NON blocca: il ruolo applicativo non ha UPDATE su `occurrence`; la conferma si serializza con i
    lock di ambito e l'indice unico `visit_una_confermata_key`."""
    if not ids:
        return {}
    del blocca
    istruzione = text(_OCCORRENZE).bindparams(bindparam("ids", type_=_IDS))
    righe = (await conn.execute(istruzione, {"t": tenant, "s": sede, "ids": list(ids)})).all()
    if not righe:
        return {}
    trovate = [r[0] for r in righe]
    per_occ: dict[uuid.UUID, list[tuple[uuid.UUID, uuid.UUID]]] = defaultdict(list)
    for o, s, q in await conn.execute(_POSTI, {"t": tenant, "ids": trovate}):
        per_occ[o].append((s, q))
    dotazioni: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for o, d in await conn.execute(_DOTAZIONI_OCC, {"t": tenant, "ids": trovate}):
        dotazioni[o].append(d)
    preferiti: dict[uuid.UUID, dict[uuid.UUID, int]] = defaultdict(dict)  # con le visite della stessa serie
    for o, op, n in await conn.execute(_PREFERITI, {"t": tenant, "ids": trovate}):
        preferiti[o][op] = int(n)
    esito: dict[uuid.UUID, DatiOccorrenza] = {}
    for r in righe:
        oid = r[0]
        conteggi: dict[uuid.UUID, int] = defaultdict(int)
        for _, q in per_occ[oid]:
            conteggi[q] += 1
        requisiti = tuple(RuoloRichiesto(q, n) for q, n in sorted(conteggi.items(), key=lambda kv: kv[0].int))
        posto_id: dict[Posto, uuid.UUID] = {}
        contati: dict[uuid.UUID, int] = defaultdict(int)
        for sid, q in per_occ[oid]:  # in ordine di `slot_no`: il k-esimo posto della qualifica
            posto_id[Posto(q, contati[q])] = sid
            contati[q] += 1
        if set(posto_id) != set(posti(requisiti)):
            raise ValueError("posti incoerenti")
        domicilio = viaggi.Punto(float(r[12]), float(r[13])) if r[12] is not None else None
        durata = int(r[7])
        ricorrente = r[18] == "ricorrente"
        storia = {op: n for op, n in preferiti[oid].items() if n} if ricorrente else {}
        occ = slot.Occorrenza(
            id=oid,
            giorno=r[3],
            inizio_finestra=r[4],
            fine_finestra=r[5],
            modalita=r[6],
            durata_s=durata,
            requisiti=requisiti,
            dotazioni=tuple(sorted(dotazioni[oid], key=lambda u: u.int)),
            domicilio=domicilio,
            preferiti=frozenset(storia or preferiti[oid]),
            urgente=r[17] == "urgente",
            serie=r[14] if ricorrente else None,
            storia=tuple(sorted(storia.items(), key=lambda x: x[0].int)),
        )
        esito[oid] = DatiOccorrenza(
            occorrenza=occ,
            richiesta=r[1],
            stato=r[2],
            stato_richiesta=r[9],
            paziente=r[10],
            indirizzo=r[11],
            riga=r[14],
            revisione_prestazione=r[8],
            finestra_locale=(int(r[15]), int(r[16])),
            posti_id=posto_id,
        )
    return esito


async def date_altre_occorrenze(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, dati: Sequence[DatiOccorrenza]
) -> dict[uuid.UUID, frozenset[date]]:
    """Per ogni occorrenza: le date delle ALTRE occorrenze della stessa riga (non vanno proposte come alternative)."""
    righe = {d.riga for d in dati}
    ids = [d.occorrenza.id for d in dati]
    per_riga: dict[uuid.UUID, set[date]] = defaultdict(set)
    for riga, giorno in await conn.execute(
        _ALTRE_DATE, {"t": tenant, "s": sede, "righe": list(righe), "ids": ids}
    ):
        per_riga[riga].add(giorno)
    return {d.occorrenza.id: frozenset(per_riga[d.riga]) for d in dati}


# --- Risorse --------------------------------------------------------------------------------------------------

_OPERATORI = (
    "SELECT o.id, o.status, o.driving_eligible FROM operator o WHERE o.tenant_id = :t AND o.id = ANY(:ids) "
    "ORDER BY o.id"
)
_TURNI = (
    "SELECT r.id, r.operator_id, r.service_date FROM shift_revision r WHERE r.tenant_id = :t AND r.site_id = :s "
    "AND r.superseded_at IS NULL AND r.service_date BETWEEN :da AND :a ORDER BY r.id"
)
_COPERTI = text(
    "SELECT DISTINCT CAST(g AS date) FROM shift_import_batch b, "
    "generate_series(greatest(b.coverage_start, :da), least(b.coverage_end, :a), interval '1 day') g "
    "WHERE b.tenant_id = :t AND b.site_id = :s AND b.status = 'confermato' "
    "AND b.coverage_start <= :a AND b.coverage_end >= :da"
)
_SEGMENTI = text(
    "SELECT shift_revision_id, kind, lower(period), upper(period) FROM shift_segment "
    "WHERE tenant_id = :t AND shift_revision_id = ANY(:ids) ORDER BY lower(period)"
).bindparams(bindparam("ids", type_=_IDS))
_QUALIFICHE = text(
    "SELECT operator_id, qualification_id, valid_from, valid_to FROM operator_qualification "
    "WHERE tenant_id = :t AND operator_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_DOTAZIONI_OP = text(
    "SELECT operator_id, equipment_type_id, valid_from, valid_to FROM operator_equipment "
    "WHERE tenant_id = :t AND operator_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_OCC_OPERATORI = text(
    "SELECT operator_id, lower(occupied_range), upper(occupied_range) FROM operator_commitment "
    "WHERE tenant_id = :t AND active AND operator_id = ANY(:ids) "
    "AND occupied_range && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)')"
).bindparams(bindparam("ids", type_=_IDS))
_ASSENZE = text(
    "SELECT operator_id, lower(period), upper(period) FROM operator_unavailability "
    "WHERE tenant_id = :t AND cancelled_at IS NULL AND operator_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_VEICOLI = "SELECT id, code, status FROM vehicle WHERE tenant_id = :t AND site_id = :s ORDER BY id"
_FERMI = text(
    "SELECT vehicle_id, lower(period), upper(period) FROM vehicle_unavailability "
    "WHERE tenant_id = :t AND cancelled_at IS NULL AND vehicle_id = ANY(:ids) "
    "AND period && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)')"
).bindparams(bindparam("ids", type_=_IDS))
_OCC_VEICOLI = text(
    "SELECT vehicle_id, lower(occupied_range), upper(occupied_range) FROM vehicle_commitment "
    "WHERE tenant_id = :t AND site_id = :s AND active AND vehicle_id = ANY(:ids) "
    "AND occupied_range && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)')"
).bindparams(bindparam("ids", type_=_IDS))


# giri confermati della sede: quelli con il mezzo ancora impegnato nel periodo, oppure quelli chiesti
_GIRI = (
    "SELECT DISTINCT b.id, b.vehicle_id, b.planned_departure, b.planned_return, b.rewritten_en_route, "  # noqa: S608 (frammento costante)
    f"b.out_until, b.next_from, {orari_reali.RITORNO_GIRO} FROM vehicle_commitment c "
    "JOIN route_block b ON b.tenant_id = c.tenant_id AND b.id = c.route_block_id "
    "WHERE c.tenant_id = :t AND c.site_id = :s AND c.active "
)
_GIRI_PERIODO = text(
    _GIRI + "AND c.occupied_range && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)')"
)
_GIRI_PER_ID = text(_GIRI + "AND b.id = ANY(:ids)").bindparams(bindparam("ids", type_=_IDS))
_GIRI_IN_RITARDO = text(
    "SELECT b.id FROM route_block b JOIN vehicle_commitment c ON c.tenant_id = b.tenant_id AND c.route_block_id = b.id "  # noqa: S608 (frammento costante)
    "AND c.active WHERE b.tenant_id = :t AND b.site_id = :s AND b.planned_return <= CAST(:da AS timestamptz) "
    "AND b.planned_return > CAST(:da AS timestamptz) - interval '2 days' "
    f"AND {orari_reali.RIENTRO_GIRO} > CAST(:da AS timestamptz)"
)
_MEMBRI_GIRI = text(
    "SELECT route_block_id, operator_id, member_role FROM route_block_member "
    "WHERE tenant_id = :t AND route_block_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
# orario, durata e domicilio dell'ACCORDO di ogni visita del giro, non l'anagrafica di oggi; l'orario previsto e quello
# del giro, che dopo un'urgenza approvata puo venire dopo il concordato (DEC-129)
_FERMATE_GIRI = text(
    "SELECT DISTINCT a.route_block_id, v.id, v.occurrence_id, v.current_schedule_revision_id, g.agreed_start, "
    "g.duration_s, n.coordinates[0], n.coordinates[1], GREATEST(f.planned_start, g.agreed_start), "
    "e.expected_start, e.expected_end, p.visit_id IS NOT DISTINCT FROM v.id, "
    "(SELECT y.state FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active) "
    "FROM visit_role_assignment a "
    "JOIN visit v ON v.tenant_id = a.tenant_id AND v.id = a.visit_id "
    "AND v.current_schedule_revision_id = a.visit_schedule_revision_id AND v.lifecycle_state = 'confermata' "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "JOIN visit_address_snapshot n ON n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id "
    "LEFT JOIN route_stop f ON f.tenant_id = a.tenant_id AND f.route_block_id = a.route_block_id "
    "AND f.visit_schedule_revision_id = a.visit_schedule_revision_id "
    "LEFT JOIN visit_eta e ON e.tenant_id = v.tenant_id AND e.visit_id = v.id "
    "AND e.schedule_revision_id = v.current_schedule_revision_id "
    "LEFT JOIN visit_delay_report p ON p.tenant_id = e.tenant_id AND p.id = e.report_id "
    "WHERE a.tenant_id = :t AND a.route_block_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))


async def carica_giri(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    *,
    periodo: tuple[datetime, datetime] | None = None,
    ids: Sequence[uuid.UUID] = (),
) -> tuple[giri.GiroAttivo, ...]:
    """I giri confermati e ancora attivi della sede nel `periodo` oppure con gli `ids` dati, in ordine di partenza."""
    if periodo is not None:
        righe = (
            await conn.execute(_GIRI_PERIODO, {"t": tenant, "s": sede, "da": periodo[0], "a": periodo[1]})
        ).all()
    else:
        righe = (await conn.execute(_GIRI_PER_ID, {"t": tenant, "s": sede, "ids": list(ids)})).all()
    if not righe:
        return ()
    trovati = [r[0] for r in righe]
    membri: dict[uuid.UUID, dict[uuid.UUID, str]] = defaultdict(dict)
    for b, op, ruolo in await conn.execute(_MEMBRI_GIRI, {"t": tenant, "ids": trovati}):
        membri[b][op] = ruolo
    fermate: dict[uuid.UUID, list[giri.Fermata]] = defaultdict(list)
    righe_f = await conn.execute(_FERMATE_GIRI, {"t": tenant, "ids": trovati})
    for b, v, o, rv, concordato, durata, x, y, previsto, reale_da, reale_a, segnalata, stato in righe_f:
        domicilio = viaggi.Punto(float(x), float(y)) if x is not None else None
        reale = giri.Previsto(reale_da, reale_a, bool(segnalata)) if reale_da is not None else None
        f = giri.Fermata(o, concordato, int(durata), domicilio, v, rv, previsto=reale, esecuzione=stato)
        fermate[b].append(f.prevista(previsto))
    return tuple(
        giri.GiroAttivo(
            id=b,
            veicolo=veicolo,
            equipaggio=frozenset(membri[b]),
            conducente=next(op for op, ruolo in membri[b].items() if ruolo == "conducente"),
            fermate=giri.ordina(fermate[b]),
            partenza=partenza,
            rientro=rientro,
            in_corsa=in_corsa,
            fuori_fino=fuori,
            prossima_dal=dal,
            ritorno=ritorno,
        )
        for b, veicolo, partenza, rientro, in_corsa, fuori, dal, ritorno in sorted(
            righe, key=lambda r: (r[2], r[0])
        )
        if fermate[b]
    )


async def carica_sede(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, *, blocca: bool = False
) -> slot.SedeDati:
    """Fuso, coordinate e parametri di viaggio della sede. Con `blocca` la sede non si sposta fino alla fine della
    transazione: i minuti calcolati e le coordinate copiate nel giro (0054) parlano dello stesso punto."""
    istruzione = text(_SEDE + (" FOR SHARE" if blocca else ""))
    riga = (await conn.execute(istruzione, {"t": tenant, "s": sede})).one()
    margine, preparazione = await _margine(conn, tenant, sede)
    soglia = await parametri.valore_di_sede(conn, tenant, sede, "intermediate_return_threshold_minutes")
    return slot.SedeDati(
        sede,
        str(riga[0]),
        viaggi.Punto(float(riga[1]), float(riga[2])) if riga[1] is not None else None,
        preparazione,
        margine,
        int(soglia),
        ritardo_massimo_min=int(
            await parametri.valore_di_sede(conn, tenant, sede, "urgent_max_delay_minutes")
        ),
    )


async def con_tempi(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: slot.SedeDati,
    da: datetime,
    a: datetime,
    giri_: Sequence[giri.GiroAttivo],
) -> slot.SedeDati:
    """La sede con i tempi di viaggio noti adesso per `[da, a)` (stime valide e minuti dei giri confermati)."""
    tempi = await stime.leggi(conn, tenant, sede.id, sede.fuso, sede.coordinate, da, a, giri_)
    return dataclasses.replace(sede, tempi=tempi)


async def _margine(conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID) -> tuple[Margine, int]:
    async def valore(chiave: str) -> Any:
        return await parametri.valore_di_sede(conn, tenant, sede, chiave)

    margine = Margine(
        bool(await valore("travel_buffer_enabled")),
        int(await valore("travel_buffer_percent")),
        int(await valore("travel_buffer_min_minutes")),
        int(await valore("travel_buffer_max_minutes")),
    )
    return margine, int(await valore("vehicle_preparation_minutes"))


async def carica_risorse(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    da: datetime,
    a: datetime,
    *,
    blocca: bool = False,
) -> slot.Risorse:
    """Sede, operatori con turno corrente nel periodo (segmenti, qualifiche, dotazioni, occupazioni attive) e
    veicoli della sede (stato, fermi non annullati, occupazioni attive) e giri confermati per `[da, a)`."""
    dati_sede = await carica_sede(conn, tenant, sede, blocca=blocca)
    z = ZoneInfo(dati_sede.fuso)
    g0, g1 = da.astimezone(z).date() - timedelta(days=1), a.astimezone(z).date() + timedelta(days=1)
    blocco = " FOR SHARE OF r" if blocca else ""
    turni = (await conn.execute(text(_TURNI + blocco), {"t": tenant, "s": sede, "da": g0, "a": g1})).all()
    coperti = await conn.execute(_COPERTI, {"t": tenant, "s": sede, "da": g0, "a": g1})
    con_turni = frozenset(r[2] for r in turni) | frozenset(r[0] for r in coperti)
    per_op: dict[uuid.UUID, list[uuid.UUID]] = defaultdict(list)
    for rid, oid, _ in turni:
        per_op[oid].append(rid)
    ids_op = sorted(per_op, key=lambda u: u.int)
    segmenti: dict[uuid.UUID, list[Segmento]] = defaultdict(list)
    if turni:
        for rid, tipo, inizio, fine in await conn.execute(
            _SEGMENTI, {"t": tenant, "ids": [r[0] for r in turni]}
        ):
            segmenti[rid].append(Segmento(inizio, fine, tipo))
    operatori: list[slot.OperatoreDati] = []
    if ids_op:
        istruzione = text(_OPERATORI + (" FOR SHARE OF o" if blocca else "")).bindparams(
            bindparam("ids", type_=_IDS)
        )
        stato = {
            r[0]: (r[1], bool(r[2])) for r in await conn.execute(istruzione, {"t": tenant, "ids": ids_op})
        }
        qualifiche: dict[uuid.UUID, list[QualificaOperatore]] = defaultdict(list)
        for oid, q, vf, vt in await conn.execute(_QUALIFICHE, {"t": tenant, "ids": ids_op}):
            qualifiche[oid].append(QualificaOperatore(q, vf, vt))
        dotazioni: dict[uuid.UUID, list[DotazioneOperatore]] = defaultdict(list)
        for oid, d, vf, vt in await conn.execute(_DOTAZIONI_OP, {"t": tenant, "ids": ids_op}):
            dotazioni[oid].append(DotazioneOperatore(d, vf, vt))
        occupazioni: dict[uuid.UUID, list[tuple[datetime, datetime]]] = defaultdict(list)
        for oid, i, f in await conn.execute(_OCC_OPERATORI, {"t": tenant, "ids": ids_op, "da": da, "a": a}):
            occupazioni[oid].append((i, f))
        assenti: dict[uuid.UUID, list[tuple[datetime, datetime | None]]] = defaultdict(list)
        for oid, i, f in await conn.execute(_ASSENZE, {"t": tenant, "ids": ids_op}):
            assenti[oid].append((i, f))
        for oid in ids_op:
            if oid not in stato:
                continue
            st, guida = stato[oid]
            tutti = sorted(
                (s for rid in per_op[oid] for s in segmenti[rid]), key=lambda s: (s.inizio, s.fine)
            )
            operatori.append(
                slot.OperatoreDati(
                    profilo=ProfiloOperatore(
                        oid,
                        st == "attivo",
                        tuple(sorted(qualifiche[oid], key=lambda q: (q.qualification_id.int, q.valid_from))),
                    ),
                    autorizzato_guida=guida,
                    nella_sede=True,
                    segmenti=senza_assenze(tutti, assenti[oid]),
                    occupazioni=tuple(sorted(occupazioni[oid])),
                    dotazioni=tuple(
                        sorted(dotazioni[oid], key=lambda d: (d.equipment_type_id.int, d.valid_from))
                    ),
                )
            )
    istruzione_v = text(_VEICOLI + (" FOR SHARE" if blocca else ""))
    veicoli = (await conn.execute(istruzione_v, {"t": tenant, "s": sede})).all()
    ids_v = [r[0] for r in veicoli]
    fermi: dict[uuid.UUID, list[tuple[datetime, datetime | None]]] = defaultdict(list)
    occ_v: dict[uuid.UUID, list[tuple[datetime, datetime]]] = defaultdict(list)
    if ids_v:
        for vid, i, f in await conn.execute(_FERMI, {"t": tenant, "ids": ids_v, "da": da, "a": a}):
            fermi[vid].append((i, f))
        for vid, i, f in await conn.execute(
            _OCC_VEICOLI, {"t": tenant, "s": sede, "ids": ids_v, "da": da, "a": a}
        ):
            occ_v[vid].append((i, f))
    mezzi = tuple(
        slot.MezzoDati(
            vid,
            VeicoloCandidato(
                str(codice), sede, str(st), tuple(sorted(fermi[vid])), tuple(sorted(occ_v[vid]))
            ),
        )
        for vid, codice, st in veicoli
    )
    attivi = await carica_giri(conn, tenant, sede, periodo=(da, a))
    risorse = slot.Risorse(
        await con_tempi(conn, tenant, dati_sede, da, a, attivi),
        tuple(operatori),
        mezzi,
        attivi,
        con_turni,
    )
    # un giro in ritardo tiene fuori squadra e mezzo oltre il previsto, anche se doveva finire prima del periodo
    altri = (await conn.execute(_GIRI_IN_RITARDO, {"t": tenant, "s": sede, "da": da})).scalars().all()
    tardi = [b for b in altri if b not in {g.id for g in attivi}]
    for g in (*attivi, *(await carica_giri(conn, tenant, sede, ids=tardi) if tardi else ())):
        if g.in_ritardo:
            risorse = slot.con_occupazioni(risorse, g.veicolo, g.equipaggio, [g.impegno_reale])
    return risorse
