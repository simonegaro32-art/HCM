"""Rivalutazione della fattibilita corrente delle visite confermate (W-VIS-001, W-VIS-002, W-VIS-003, W-STA-014,
W-STA-006, W-VEH-008; CA-VIS-001-01, CA-VIS-002-01, CA-VIS-003-01; HCM-07:240; DEC-100, DEC-102; DoR M06 §8.4).

Un evento (import, turno, fermo, stato del mezzo, trasferimento, sforamento, sospensione) cambia la FATTIBILITA delle
visite future della risorsa, mai la loro conferma: qui non si scrive nessuna colonna di `visit`, accordo, assegnazione,
blocco o occupazione. Tutto avviene NELLA TRANSAZIONE dell'evento: `rivaluta` legge lo stato appena scritto, valuta con
lo stesso validatore della conferma e scrive fattibilita, conflitti, storico `visita`, outbox e +1 sul contatore di
riesame della sede. Un errore annulla anche l'evento (503 `servizio_non_disponibile`, `evento`): nessun fatto resta
registrato senza la sua segnalazione.

Scelte dichiarate:
- Le righe di fattibilita delle visite toccate si bloccano (`FOR UPDATE`, in ordine di visita) PRIMA di leggere le
  risorse: due eventi concorrenti sulla stessa visita si mettono in fila e il secondo vede cio che ha scritto il primo.
- Al domicilio e alla durata correnti si sostituiscono quelli dell'ACCORDO (snapshot): e la visita concordata che
  si valuta, non l'anagrafica di oggi.
- Motivi che il validatore non conosce, ricavati dai dati a ogni valutazione (mai ricordati): `account_sospeso`,
  `trasferimento_dopo_conferma` (il blocco non e coperto dalla sede effettiva dell'operatore), `oltre_turno` (uno
  sforamento registrato si sovrappone al blocco), `assenza_dopo_conferma` (DEC-136), `orario_mancato` e `rischio_turno`
  (il ritardo segnalato per la revisione corrente, DEC-138).
- Un evento apre il conflitto con la PROPRIA causa solo se il motivo e pertinente (un turno cambiato non si accusa di
  un mezzo fermo). Gli altri motivi comparsi ora aprono un conflitto con il motivo stesso come causa: niente resta
  senza segnalazione. Un motivo gia noto e non pertinente non riapre e non incrementa nulla.
- Uno sforamento e un conflitto anche quando non tocca visite future (CA-STA-006-01): conflitto del solo operatore.

Solo UUID e codici in conflitti, storico, outbox e log.
"""

# ruff: noqa: E501, S608 (SQL; i frammenti sono costanti)
from __future__ import annotations

import dataclasses
import json
import uuid
from collections import defaultdict
from collections.abc import AsyncIterator, Collection, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    caricamento,
    conflitti,
    esecuzione,
    fattibilita_corrente,
    osservabilita,
    storico,
    viaggi,
)
from hcm_backend.fattibilita import ImpegnoOperatore, impatti_import
from hcm_backend.fattibilita_corrente import Valutazione, visita_del_blocco
from hcm_backend.orari_reali import FINE_VISITA, RIENTRO_GIRO
from hcm_backend.slot import Intervallo, Risorse
from hcm_backend.turni import intervalli_effettivi
from hcm_backend.validatore import CambioProposto

_IDS = ARRAY(PGUUID(as_uuid=True))
EVENTO_STORICO = "visita.fattibilita_cambiata"
OUTBOX_FATTIBILITA = "visit.feasibility_changed"
OUTBOX_CONFLITTO = "planning.conflict_changed"
_TURNO = frozenset({"fuori_turno", "in_pausa", "rientro_oltre_turno"})
# origine dell'evento -> motivi che quell'evento puo spiegare
PERTINENTI: dict[str, frozenset[str]] = {
    "import_turni": _TURNO,
    "turno_manuale": _TURNO,
    "fermo_veicolo": frozenset({"veicolo_indisponibile"}),
    "stato_veicolo": frozenset({"veicolo_indisponibile"}),
    "trasferimento": frozenset({"trasferimento_dopo_conferma"}),
    "sforamento": frozenset({"oltre_turno"}),
    "sospensione_account": frozenset({"account_sospeso"}),
    # un'assenza toglie il turno: i motivi del turno che ne nascono non aprono un secondo conflitto
    "assenza_operatore": frozenset({"assenza_dopo_conferma"}) | _TURNO,
}


class RivalutazioneFallita(account.ErroreAccount):
    """503 `servizio_non_disponibile`: la rivalutazione non e riuscita e l'evento NON e stato registrato."""

    status = 503
    voce = ("servizio_non_disponibile", "Servizio non disponibile: nulla e stato registrato, riprovare")


@asynccontextmanager
async def evento(sede: uuid.UUID) -> AsyncIterator[None]:
    """Ogni errore della rivalutazione diventa 503 e annulla la transazione dell'evento. Nel log solo la classe."""
    try:
        yield
    except account.ErroreAccount:
        raise
    except Exception as exc:
        osservabilita.log().warning(
            "rivalutazione.fallita",
            errore=exc.__class__.__name__,
            sqlstate=str(getattr(getattr(exc, "orig", None), "sqlstate", "") or ""),
        )
        raise RivalutazioneFallita("servizio_non_disponibile", None, {sede}) from None


# --- SQL ---------------------------------------------------------------------------------------------------------

# la visita non e ancora finita: in un giro in corso quelle gia fatte non le tocca nessun evento (DEC-136)
NON_CONCLUSA = (
    f"{RIENTRO_GIRO} > :ora AND NOT EXISTS (SELECT 1 FROM route_stop f WHERE f.tenant_id = a.tenant_id "
    "AND f.route_block_id = b.id AND f.visit_schedule_revision_id = v.current_schedule_revision_id "
    f"AND {FINE_VISITA} <= :ora) "
    # chiusa sul posto prima del previsto: non c'e piu niente da rivalutare
    f"AND {esecuzione.NON_CHIUSA_SQL}"
)
_VISITE = text(
    "SELECT v.id FROM visit v "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    f"WHERE v.tenant_id = :t AND v.site_id = :s AND v.lifecycle_state = 'confermata' AND {NON_CONCLUSA} "
    "AND (a.operator_id = ANY(:operatori) OR b.vehicle_id = ANY(:veicoli)) "
    f"AND tstzrange(b.planned_departure, {RIENTRO_GIRO}) && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz)) "
    "GROUP BY v.id ORDER BY v.id"
).bindparams(bindparam("operatori", type_=_IDS), bindparam("veicoli", type_=_IDS))
_FATTIBILITA_BLOCCO = text(
    "SELECT visit_id, evaluated_schedule_revision_id, evaluation_state, reason_codes FROM visit_feasibility_current "
    "WHERE tenant_id = :t AND site_id = :s AND visit_id = ANY(:ids) ORDER BY visit_id FOR UPDATE"
).bindparams(bindparam("ids", type_=_IDS))
_DATI = text(
    "SELECT v.id, v.occurrence_id, v.current_schedule_revision_id, g.agreed_start, g.duration_s, "
    "n.coordinates[0], n.coordinates[1] FROM visit v "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "JOIN visit_address_snapshot n ON n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = ANY(:ids) ORDER BY v.id"
).bindparams(bindparam("ids", type_=_IDS))
_SQUADRE = text(
    "SELECT v.id, a.occurrence_role_slot_id, a.operator_id, m.member_role, b.id, b.vehicle_id, b.planned_departure, "
    "b.planned_return FROM visit v "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "JOIN route_block_member m ON m.tenant_id = a.tenant_id AND m.route_block_id = b.id AND m.operator_id = a.operator_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = ANY(:ids) ORDER BY v.id, a.occurrence_role_slot_id"
).bindparams(bindparam("ids", type_=_IDS))
_PROPRIE = text(
    "SELECT route_block_id, operator_id, lower(occupied_range), upper(occupied_range) FROM operator_commitment "
    "WHERE tenant_id = :t AND active AND route_block_id = ANY(:ids) UNION ALL "
    "SELECT route_block_id, vehicle_id, lower(occupied_range), upper(occupied_range) FROM vehicle_commitment "
    "WHERE tenant_id = :t AND active AND route_block_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
# senza un account utilizzabile: almeno un account collegato e tutti sospesi o disattivati (DEC-102)
_SOSPESI = text(
    "SELECT operator_id FROM account WHERE tenant_id = :t AND operator_id = ANY(:ids) GROUP BY operator_id "
    "HAVING bool_and(status IN ('sospeso', 'disattivato'))"
).bindparams(bindparam("ids", type_=_IDS))
_SEDI_PRINCIPALI = text(
    "SELECT id, main_site_id FROM operator WHERE tenant_id = :t AND id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_TRASFERIMENTI = text(
    "SELECT operator_id, lower(period), upper(period), destination_site_id FROM operator_site_assignment "
    "WHERE tenant_id = :t AND operator_id = ANY(:ids) AND cancelled_at IS NULL "
    "AND period && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz))"
).bindparams(bindparam("ids", type_=_IDS))
_SFORAMENTI = text(
    "SELECT operator_id, planned_end, occurred_at FROM operator_operational_event WHERE tenant_id = :t "
    "AND operator_id = ANY(:ids) AND type = 'sforamento' AND planned_end < CAST(:a AS timestamptz) "
    "AND occurred_at > CAST(:da AS timestamptz)"
).bindparams(bindparam("ids", type_=_IDS))
_ASSENZE = text(
    "SELECT operator_id, lower(period), upper(period) FROM operator_unavailability WHERE tenant_id = :t "
    "AND operator_id = ANY(:ids) AND cancelled_at IS NULL "
    "AND period && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz))"
).bindparams(bindparam("ids", type_=_IDS))
# l'orario previsto vale per la revisione a cui e stato segnalato: dopo una modifica non dice piu nulla (DEC-138)
_ORARI_PREVISTI = text(
    "SELECT e.visit_id, e.state FROM visit_eta e JOIN visit v ON v.tenant_id = e.tenant_id AND v.id = e.visit_id "
    "AND v.current_schedule_revision_id = e.schedule_revision_id "
    "WHERE e.tenant_id = :t AND e.visit_id = ANY(:ids) AND e.state <> 'assorbito'"
).bindparams(bindparam("ids", type_=_IDS))
_SCRIVI_FATTIBILITA = text(
    "INSERT INTO visit_feasibility_current (tenant_id, site_id, visit_id, evaluated_schedule_revision_id, "
    "evaluation_state, reason_codes, source_kind, source_ref) VALUES (:t, :s, :v, :rev, :stato, CAST(:motivi AS text[]), :origine, :rif) "
    "ON CONFLICT (tenant_id, visit_id) DO UPDATE SET evaluated_schedule_revision_id = EXCLUDED.evaluated_schedule_revision_id, "
    "evaluation_state = EXCLUDED.evaluation_state, reason_codes = EXCLUDED.reason_codes, "
    "source_kind = EXCLUDED.source_kind, source_ref = EXCLUDED.source_ref"
)
_APERTI = text(
    "SELECT id, dedup_key, visit_id FROM operational_conflict WHERE tenant_id = :t AND site_id = :s "
    "AND state = 'aperto' AND visit_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_APRI = text(
    "INSERT INTO operational_conflict (tenant_id, site_id, visit_id, occurrence_id, operator_id, vehicle_id, "
    "cause_code, reason_codes, source_kind, source_ref, dedup_key) VALUES (:t, :s, :v, :o, :op, :m, :causa, CAST(:motivi AS text[]), "
    ":origine, :rif, :chiave) ON CONFLICT (tenant_id, dedup_key) WHERE state = 'aperto' DO UPDATE SET "
    "occurrences = operational_conflict.occurrences + 1, reason_codes = EXCLUDED.reason_codes, "
    "source_kind = EXCLUDED.source_kind, source_ref = EXCLUDED.source_ref RETURNING id"
)
_RISOLVI = text(
    "UPDATE operational_conflict SET state = 'risolto', resolution_code = :codice "
    "WHERE tenant_id = :t AND site_id = :s AND id = :i AND state = 'aperto'"
)
_ANCORA_CONFERMATE = text(
    "SELECT v.id FROM visit v WHERE v.tenant_id = :t AND v.site_id = :s AND v.lifecycle_state = 'confermata' "
    f"AND v.id = ANY(:ids) AND {esecuzione.NON_CHIUSA_SQL} ORDER BY v.id"
).bindparams(bindparam("ids", type_=_IDS))
_SCADENZE_APERTE = text(
    "SELECT id FROM operational_conflict WHERE tenant_id = :t AND site_id = :s AND state = 'aperto' "
    "AND occurrence_id = ANY(:ids) AND cause_code IN ('scadenza_a_rischio', 'scadenza_superata')"
).bindparams(bindparam("ids", type_=_IDS))
_RIESAME = text(
    "INSERT INTO planning_review_request (tenant_id, site_id, last_reasons) VALUES (:t, :s, CAST(:motivi AS text[])) "
    "ON CONFLICT (tenant_id, site_id) DO UPDATE SET revision = planning_review_request.revision + 1, "
    "last_reasons = EXCLUDED.last_reasons"
)
_OUTBOX = text(
    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload, ambito) "
    "VALUES (:t, :tipo, :agg, CAST(:payload AS jsonb), :ambito)"
)


# --- Valutazione (sola lettura) ------------------------------------------------------------------------------------


@dataclass(frozen=True)
class VisitaValutata:
    id: uuid.UUID
    occorrenza: uuid.UUID
    revisione: uuid.UUID
    blocco: uuid.UUID  # il giro confermato, che puo comprendere altre visite (`cambio.vicine`)
    cambio: CambioProposto
    proprie: tuple[tuple[uuid.UUID, Intervallo], ...]
    valutazione: Valutazione
    # operatore -> motivi che dipendono da lui e che il validatore non conosce
    motivi_operatore: dict[uuid.UUID, frozenset[str]]


@dataclass(frozen=True)
class StatoOperatori:
    """Cio che di un operatore il validatore non conosce, nel periodo letto."""

    sospesi: frozenset[uuid.UUID]
    effettivi: dict[uuid.UUID, list[Intervallo]]  # quando lavora per la sede
    sforati: dict[uuid.UUID, list[Intervallo]]
    assenti: dict[uuid.UUID, list[tuple[datetime, datetime | None]]]


async def stato_operatori(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    operatori: Collection[uuid.UUID],
    da: datetime,
    a: datetime,
) -> StatoOperatori:
    ids = list(operatori)
    valori = {"t": tenant, "ids": ids, "da": da, "a": a}
    sforati: dict[uuid.UUID, list[Intervallo]] = defaultdict(list)
    for op, prevista, reale in await conn.execute(_SFORAMENTI, valori):
        sforati[op].append((prevista, reale))
    assenti: dict[uuid.UUID, list[tuple[datetime, datetime | None]]] = defaultdict(list)
    for op, inizio, fine in await conn.execute(_ASSENZE, valori):
        assenti[op].append((inizio, fine))
    return StatoOperatori(
        await sospesi_fra(conn, tenant, ids),
        await sedi_effettive(conn, tenant, sede, ids, da, a),
        sforati,
        assenti,
    )


def _motivi_operatore(cambio: CambioProposto, x: StatoOperatori) -> dict[uuid.UUID, frozenset[str]]:
    esito: dict[uuid.UUID, frozenset[str]] = {}
    for _, op in cambio.assegnati:
        motivi: set[str] = set()
        if op in x.sospesi:
            motivi.add("account_sospeso")
        if not any(da <= cambio.partenza and cambio.rientro <= a for da, a in x.effettivi.get(op, [])):
            motivi.add("trasferimento_dopo_conferma")
        if any(da < cambio.rientro and cambio.partenza < a for da, a in x.sforati.get(op, [])):
            motivi.add("oltre_turno")
        if any(da < cambio.rientro and (a is None or cambio.partenza < a) for da, a in x.assenti.get(op, [])):
            motivi.add("assenza_dopo_conferma")
        if motivi:
            esito[op] = frozenset(motivi)
    return esito


async def sospesi_fra(
    conn: AsyncConnection, tenant: uuid.UUID, operatori: Collection[uuid.UUID]
) -> frozenset[uuid.UUID]:
    righe = await conn.execute(_SOSPESI, {"t": tenant, "ids": list(operatori)})
    return frozenset(r[0] for r in righe)


async def sedi_effettive(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    operatori: Collection[uuid.UUID],
    da: datetime,
    a: datetime,
) -> dict[uuid.UUID, list[Intervallo]]:
    """Parti di `[da, a)` in cui ciascun operatore lavora per `sede` (trasferimenti compresi)."""
    ids = list(operatori)
    principali = {r[0]: r[1] for r in await conn.execute(_SEDI_PRINCIPALI, {"t": tenant, "ids": ids})}
    trasferimenti: dict[uuid.UUID, list[tuple[datetime, datetime, uuid.UUID]]] = defaultdict(list)
    for op, i, f, dest in await conn.execute(_TRASFERIMENTI, {"t": tenant, "ids": ids, "da": da, "a": a}):
        trasferimenti[op].append((i, f, dest))
    return {op: intervalli_effettivi(p, trasferimenti[op], (da, a), sede) for op, p in principali.items()}


async def motivi_operatore(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, cambio: CambioProposto
) -> dict[uuid.UUID, frozenset[str]]:
    """Motivi che dipendono dagli operatori di un cambio PROPOSTO e che il validatore non conosce (account sospeso,
    trasferimento, sforamento, assenza): gli stessi della fattibilita corrente."""
    ids = [o for _, o in cambio.assegnati]
    stato = await stato_operatori(conn, tenant, sede, ids, cambio.partenza, cambio.rientro)
    return _motivi_operatore(cambio, stato)


async def risorse_proponibili(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    risorse: Risorse,
    da: datetime,
    a: datetime,
    esclusi: Collection[uuid.UUID] = (),
) -> Risorse:
    """Risorse che si possono PROPORRE in `[da, a)` (ricerca, riesame, rimedi): senza operatori sospesi o esclusi, e con
    i turni limitati alla sede effettiva (chi e trasferito altrove non e disponibile). `[da, a)` deve comprendere i
    BLOCCHI (viaggio e rientro), non solo la finestra del paziente: fuori di li i turni si considerano assenti."""
    ids = [o.id for o in risorse.operatori]
    sospesi = await sospesi_fra(conn, tenant, ids)
    effettivi = await sedi_effettive(conn, tenant, risorse.sede.id, ids, da, a)
    operatori = []
    for o in risorse.operatori:
        if o.id in sospesi or o.id in esclusi:
            continue
        segmenti = tuple(
            dataclasses.replace(s, inizio=max(s.inizio, i), fine=min(s.fine, f))
            for s in o.segmenti
            for i, f in effettivi.get(o.id, [])
            if max(s.inizio, i) < min(s.fine, f)
        )
        operatori.append(dataclasses.replace(o, segmenti=segmenti))
    return dataclasses.replace(risorse, operatori=tuple(operatori))


async def con_sforamenti(
    conn: AsyncConnection, tenant: uuid.UUID, risorse: Risorse, da: datetime, a: datetime
) -> Risorse:
    """Il lavoro finito davvero oltre il turno e un impegno come gli altri: chi pianifica non lo vede altrove."""
    ids = [o.id for o in risorse.operatori]
    sforati: dict[uuid.UUID, list[Intervallo]] = defaultdict(list)
    for op, prevista, reale in await conn.execute(_SFORAMENTI, {"t": tenant, "ids": ids, "da": da, "a": a}):
        sforati[op].append((prevista, reale))
    return dataclasses.replace(
        risorse,
        operatori=tuple(
            dataclasses.replace(o, occupazioni=(*o.occupazioni, *sforati[o.id])) if o.id in sforati else o
            for o in risorse.operatori
        ),
    )


async def valuta_visite(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, ids: Sequence[uuid.UUID]
) -> tuple[dict[uuid.UUID, VisitaValutata], Risorse | None]:
    """Fattibilita ADESSO delle visite della sede (altre sedi o aziende: assenti), con le risorse lette. Non scrive."""
    dati = (await conn.execute(_DATI, {"t": tenant, "s": sede, "ids": list(ids)})).all()
    if not dati:
        return {}, None
    squadre: dict[uuid.UUID, list[Any]] = defaultdict(list)
    for r in await conn.execute(_SQUADRE, {"t": tenant, "s": sede, "ids": list(ids)}):
        squadre[r[0]].append(r)
    occ = await caricamento.carica_occorrenze(conn, tenant, sede, [r[1] for r in dati])
    blocchi = {righe[0][4] for righe in squadre.values()}
    # le occupazioni sono del giro: valgono per ogni sua visita
    proprie: dict[uuid.UUID, list[tuple[uuid.UUID, Intervallo]]] = defaultdict(list)
    for blocco, risorsa, i, f in await conn.execute(_PROPRIE, {"t": tenant, "ids": list(blocchi)}):
        proprie[blocco].append((risorsa, (i, f)))
    inizio = min(r[0][6] for r in squadre.values())
    fine = max(r[0][7] for r in squadre.values())
    risorse = await caricamento.carica_risorse(conn, tenant, sede, inizio, fine)
    giri_attivi = {g.id: g for g in risorse.giri}
    for g in risorse.giri:  # un giro in ritardo non e in conflitto con se stesso
        if g.id in blocchi and g.in_ritardo:
            proprie[g.id] += [(risorsa, g.impegno_reale) for risorsa in (g.veicolo, *g.equipaggio)]
    operatori = {r[2] for righe in squadre.values() for r in righe}
    stato = await stato_operatori(conn, tenant, sede, operatori, inizio, fine)
    previsti = {r[0]: str(r[1]) for r in await conn.execute(_ORARI_PREVISTI, {"t": tenant, "ids": list(ids)})}
    esito: dict[uuid.UUID, VisitaValutata] = {}
    for vid, oid, rev, concordato, durata, x, y in dati:
        righe = squadre[vid]
        d = occ[oid]
        posti = {slot_id: posto for posto, slot_id in d.posti_id.items()}
        blocco = righe[0][4]
        giro = giri_attivi.get(blocco)
        fermate = giro.fermate if giro is not None else ()
        cambio = CambioProposto(
            occorrenza=dataclasses.replace(
                d.occorrenza,
                durata_s=int(durata),
                domicilio=viaggi.Punto(float(x), float(y)) if x is not None else None,
            ),
            inizio=concordato,
            veicolo=righe[0][5],
            assegnati=tuple((posti[r[1]], r[2]) for r in righe),
            conducente=next(r[2] for r in righe if r[3] == "conducente"),
            partenza=righe[0][6],
            rientro=righe[0][7],
            vicine=tuple(f for f in fermate if f.visita != vid),
            ritardo_s=next((f.ritardo_s for f in fermate if f.visita == vid), 0),
            in_corsa=giro is not None and giro.in_corsa,
        )
        per_operatore = _motivi_operatore(cambio, stato)
        base = fattibilita_corrente.valuta(cambio, risorse, stato.sospesi, proprie[blocco])
        ritardo = [previsti[vid]] if vid in previsti else []
        esito[vid] = VisitaValutata(
            id=vid,
            occorrenza=oid,
            revisione=rev,
            blocco=blocco,
            cambio=cambio,
            proprie=tuple(proprie[blocco]),
            valutazione=fattibilita_corrente.da_codici(
                [*base.motivi, *ritardo, *(m for ms in per_operatore.values() for m in ms)]
            ),
            motivi_operatore=per_operatore,
        )
    return esito, risorse


# --- Conflitti di un evento (regola pura) --------------------------------------------------------------------------


def _fuori_turno(v: VisitaValutata, risorse: Risorse, operatori: Collection[uuid.UUID]) -> set[uuid.UUID]:
    """Operatori dell'evento il cui turno NON copre piu la visita: lo stesso oracolo dell'import (`impatti_import`)."""
    c = v.cambio
    visita = visita_del_blocco(c)
    giorno = c.occorrenza.giorno
    segmenti = {o.id: o.segmenti for o in risorse.operatori}
    interessati = [o for _, o in c.assegnati if o in set(operatori)]
    impatti = impatti_import(
        {(o, giorno): segmenti.get(o, ()) for o in interessati},
        [ImpegnoOperatore(o, o, giorno, visita, True) for o in interessati],
    )
    return {i.impegno for i in impatti}


def rilevati(
    origine: str,
    v: VisitaValutata,
    risorse: Risorse,
    noti: Collection[str],
    operatori: Collection[uuid.UUID],
    ripristino: bool = False,
) -> list[conflitti.Rilevato]:
    """Conflitti che l'evento `origine` apre (o conferma) sulla visita. `noti` = motivi gia registrati prima.
    `ripristino` = l'evento toglie un impedimento (fine di un fermo, mezzo di nuovo attivo): non e mai la causa di cio
    che resta."""
    if v.valutazione.stato == "fattibile":
        return []
    motivi = set(v.valutazione.motivi)
    pertinenti = frozenset() if ripristino else PERTINENTI.get(origine, frozenset()) & motivi
    esito: list[conflitti.Rilevato] = []
    if pertinenti:
        responsabili: set[uuid.UUID | None] = {None}
        if conflitti.CAUSA_DA_ORIGINE[origine] in conflitti.CAUSE_DI_OPERATORE:
            responsabili = set(
                _fuori_turno(v, risorse, operatori)
                if PERTINENTI[origine] is _TURNO
                else (o for o, ms in v.motivi_operatore.items() if o in set(operatori) and ms & pertinenti)
            )
        for op in responsabili:
            esito.extend(
                conflitti.da_valutazione(origine, v.id, v.occorrenza, v.valutazione, op, v.cambio.veicolo)
            )
        if not responsabili:  # il motivo c'e ma non dipende da chi ha cambiato: lo si tratta come gli altri
            pertinenti = frozenset()
    for m in v.valutazione.motivi:
        if m in pertinenti or m in noti or m not in conflitti.CAUSE:
            continue
        mezzo = v.cambio.veicolo if m in conflitti.CAUSE_DI_VEICOLO else None
        colpiti: list[uuid.UUID | None] = [o for o, ms in v.motivi_operatore.items() if m in ms]
        for op in colpiti or [None]:
            rif = conflitti.Riferimenti(v.id, v.occorrenza, op, mezzo)
            esito.append(conflitti.rilevato(m, rif, origine, v.valutazione.motivi))
    return esito


# --- Scritture -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Esito:
    """Visite valutate con il loro stato, in ordine di id."""

    visite: tuple[tuple[uuid.UUID, str], ...] = ()

    @property
    def impattate(self) -> list[uuid.UUID]:
        return [v for v, stato in self.visite if stato != "fattibile"]


async def _outbox(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    tipo: str,
    aggregato: uuid.UUID,
    payload: dict[str, Any],
) -> None:
    await conn.execute(
        _OUTBOX,
        {
            "t": tenant,
            "tipo": tipo,
            "agg": aggregato,
            "payload": json.dumps(payload),
            "ambito": f"site:{sede}",
        },
    )


async def annuncia_conflitto(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, conflitto: uuid.UUID, payload: dict[str, Any]
) -> None:
    await _outbox(conn, tenant, sede, OUTBOX_CONFLITTO, conflitto, payload)


async def apri_conflitti(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    trovati: Iterable[conflitti.Rilevato],
    aperti: Iterable[conflitti.Aperto],
    riferimento: uuid.UUID | None,
) -> None:
    """Apre o incrementa, in ordine di chiave. L'indice unico parziale decide anche fra transazioni concorrenti."""
    azioni = conflitti.riconcilia(trovati, aperti)
    tutti = sorted([*azioni.da_aprire, *(r for _, r in azioni.da_incrementare)], key=lambda r: r.chiave)
    for r in tutti:
        i = (
            await conn.execute(
                _APRI,
                {
                    "t": tenant,
                    "s": sede,
                    "v": r.rif.visita,
                    "o": r.rif.occorrenza,
                    "op": r.rif.operatore,
                    "m": r.rif.veicolo,
                    "causa": r.causa,
                    "motivi": list(r.motivi),
                    "origine": r.origine,
                    "rif": riferimento,
                    "chiave": r.chiave,
                },
            )
        ).scalar_one()
        await annuncia_conflitto(conn, tenant, sede, i, {"stato": "aperto", "causa": r.causa})


async def risolvi_conflitti(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, ids: Iterable[uuid.UUID], codice: str
) -> None:
    for i in sorted(ids, key=lambda u: u.int):
        fatto = await conn.execute(_RISOLVI, {"t": tenant, "s": sede, "i": i, "codice": codice})
        if fatto.rowcount:
            await annuncia_conflitto(conn, tenant, sede, i, {"stato": "risolto", "codice": codice})


async def chiudi_scadenze(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    occorrenze: Sequence[uuid.UUID],
    codice: str = "conferma",
) -> None:
    """Le occorrenze appena confermate, annullate o trasferite non hanno piu qui una scadenza da segnalare (DEC-101)."""
    aperti = (
        await conn.execute(_SCADENZE_APERTE, {"t": tenant, "s": sede, "ids": list(occorrenze)})
    ).scalars()
    await risolvi_conflitti(conn, tenant, sede, list(aperti), codice)


async def segna_fattibile(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, visita: uuid.UUID, revisione: uuid.UUID
) -> None:
    """Prima riga di fattibilita, alla conferma (il validatore e appena passato sotto lock)."""
    await conn.execute(
        _SCRIVI_FATTIBILITA,
        {"t": tenant, "s": sede, "v": visita, "rev": revisione, "stato": "fattibile", "motivi": [],
         "origine": "conferma", "rif": None},
    )  # fmt: skip


_BLOCCA_ACCOUNT = text(
    "SELECT 1 FROM account WHERE tenant_id = :t AND operator_id = ANY(:ids) ORDER BY id FOR SHARE"
).bindparams(bindparam("ids", type_=_IDS))


async def sospesi_bloccati(
    conn: AsyncConnection, tenant: uuid.UUID, operatori: Collection[uuid.UUID]
) -> frozenset[uuid.UUID]:
    """Operatori sospesi, con le righe degli account in `FOR SHARE`: una sospensione concorrente alla conferma attende
    e, quando riparte, vede la visita appena confermata."""
    await conn.execute(_BLOCCA_ACCOUNT, {"t": tenant, "ids": list(operatori)})
    return await sospesi_fra(conn, tenant, operatori)


async def richiedi_riesame(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, motivi: Sequence[str]
) -> None:
    """+1 al contatore delle variazioni della sede (chiave del job di riesame, DEC-102 p.4)."""
    await conn.execute(_RIESAME, {"t": tenant, "s": sede, "motivi": list(motivi)})


async def rivaluta(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    origine: str,
    riferimento: uuid.UUID | None,
    attore: uuid.UUID | None,
    adesso: datetime,
    *,
    da: datetime,
    a: datetime | None,
    operatori: Collection[uuid.UUID] = (),
    veicoli: Collection[uuid.UUID] = (),
    ripristino: bool = False,
) -> Esito:
    """Rivaluta le visite confermate non ancora concluse della sede che usano le risorse in `[da, a)` (`a` None =
    senza fine) e scrive tutte le conseguenze. Va chiamata DOPO la scrittura dell'evento, nella sua transazione.
    Le chiamate su piu sedi vanno in ordine di sede."""
    ids = list(
        (
            await conn.execute(
                _VISITE,
                {
                    "t": tenant,
                    "s": sede,
                    "ora": adesso,
                    "operatori": list(operatori),
                    "veicoli": list(veicoli),
                    "da": da,
                    "a": a,
                },
            )
        ).scalars()
    )
    causa = conflitti.CAUSA_DA_ORIGINE[origine]
    esito, trovati = await applica(
        conn, tenant, sede, ids, origine, riferimento, attore, operatori=operatori, ripristino=ripristino
    )
    if origine == "sforamento":
        colpiti = {r.rif.operatore for r in trovati if r.causa == causa}
        # il fatto reale si segnala sempre, anche senza visite future (CA-STA-006-01)
        soli = [
            conflitti.rilevato(causa, conflitti.Riferimenti(operatore=op), origine, [causa])
            for op in operatori
            if op not in colpiti
        ]
        await apri_conflitti(conn, tenant, sede, soli, [], riferimento)
    await richiedi_riesame(conn, tenant, sede, [causa])
    return esito


async def applica(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    ids: Sequence[uuid.UUID],
    origine: str,
    riferimento: uuid.UUID | None,
    attore: uuid.UUID | None,
    *,
    operatori: Collection[uuid.UUID] = (),
    ripristino: bool = False,
) -> tuple[Esito, list[conflitti.Rilevato]]:
    """Valuta le visite `ids` (confermate, della sede, in ordine) e scrive fattibilita, storico, outbox e conflitti.
    Senza `attore` (riesame periodico) lo storico, che richiede un account, non si scrive: restano fattibilita,
    conflitti e outbox."""
    trovati: list[conflitti.Rilevato] = []
    chiudere: list[uuid.UUID] = []
    aperti: list[conflitti.Aperto] = []
    esito: list[tuple[uuid.UUID, str]] = []
    if ids:
        prima = {
            r[0]: (r[1], str(r[2]), tuple(r[3]))
            for r in await conn.execute(_FATTIBILITA_BLOCCO, {"t": tenant, "s": sede, "ids": ids})
        }
        # una visita annullata mentre si aspettava la sua fattibilita non si valuta piu (DEC-106), e nemmeno
        # una chiusa sul posto, chiunque lo chieda (DEC-145)
        ids = list(
            (await conn.execute(_ANCORA_CONFERMATE, {"t": tenant, "s": sede, "ids": list(ids)})).scalars()
        )
    if ids:
        valutate, risorse = await valuta_visite(conn, tenant, sede, ids)
        viaggi.esigi_completi()
        if risorse is None or set(valutate) != set(ids):
            raise RuntimeError("visite non valutabili")
        aperti = [
            conflitti.Aperto(r[0], str(r[1]), r[2])
            for r in await conn.execute(_APERTI, {"t": tenant, "s": sede, "ids": ids})
        ]
        for vid in ids:
            v = valutate[vid]
            esito.append((vid, v.valutazione.stato))
            _, stato, motivi = prima.get(vid, (None, "da_verificare", ("non_valutata",)))
            trovati.extend(rilevati(origine, v, risorse, motivi, operatori, ripristino))
            chiudere.extend(conflitti.da_chiudere(aperti, vid, v.valutazione))
            if prima.get(vid) == (v.revisione, v.valutazione.stato, v.valutazione.motivi):
                continue
            await conn.execute(
                _SCRIVI_FATTIBILITA,
                {
                    "t": tenant,
                    "s": sede,
                    "v": vid,
                    "rev": v.revisione,
                    "stato": v.valutazione.stato,
                    "motivi": list(v.valutazione.motivi),
                    "origine": origine,
                    "rif": riferimento,
                },
            )
            await _outbox(
                conn,
                tenant,
                sede,
                OUTBOX_FATTIBILITA,
                vid,
                {"stato": v.valutazione.stato, "motivi": list(v.valutazione.motivi)},
            )
            if attore is not None and stato != v.valutazione.stato:
                await storico.registra(
                    conn,
                    tenant_id=tenant,
                    site_id=sede,
                    aggregate_type="visita",
                    aggregate_id=vid,
                    event_type=EVENTO_STORICO,
                    actor_account_id=attore,
                    before={"fattibilita": stato},
                    after={"fattibilita": v.valutazione.stato, "origine": origine},
                )
    await apri_conflitti(conn, tenant, sede, trovati, aperti, riferimento)
    await risolvi_conflitti(conn, tenant, sede, chiudere, "rivalutazione")
    return Esito(tuple(esito)), trovati


# --- Agganci degli eventi ------------------------------------------------------------------------------------------


async def turni_cambiati(
    conn: AsyncConnection,
    attore: Any,
    sede: uuid.UUID,
    origine: str,
    riferimento: uuid.UUID,
    adesso: datetime,
    fuso: ZoneInfo,
    variazioni: Collection[tuple[uuid.UUID, Any]],
) -> None:
    """Turni di (operatore, giorno) cambiati. Un turno della sera arriva al giorno dopo: si guarda un giorno in piu."""
    if not variazioni:
        return
    giorni = [g for _, g in variazioni]
    async with evento(sede):
        inizio = datetime.combine(min(giorni), datetime.min.time(), fuso)
        fine = datetime.combine(max(giorni) + timedelta(days=2), datetime.min.time(), fuso)
        await rivaluta(
            conn,
            attore.tenant_id,
            sede,
            origine,
            riferimento,
            attore.account_id,
            adesso,
            da=inizio,
            a=fine,
            operatori={o for o, _ in variazioni},
        )


async def veicolo_cambiato(
    conn: AsyncConnection,
    attore: Any,
    sede: uuid.UUID,
    origine: str,
    riferimento: uuid.UUID,
    adesso: datetime,
    veicolo: uuid.UUID,
    da: datetime,
    a: datetime | None,
    ripristino: bool,
) -> None:
    async with evento(sede):
        await rivaluta(
            conn,
            attore.tenant_id,
            sede,
            origine,
            riferimento,
            attore.account_id,
            adesso,
            da=da,
            a=a,
            veicoli=[veicolo],
            ripristino=ripristino,
        )


async def trasferimento_cambiato(
    conn: AsyncConnection,
    attore: Any,
    sede: uuid.UUID,
    sedi: Collection[uuid.UUID],
    riferimento: uuid.UUID,
    adesso: datetime,
    operatore: uuid.UUID,
    da: datetime,
    a: datetime,
    rientro_in: uuid.UUID | None = None,
) -> None:
    """Origine e destinazione: le visite della prima possono perdere l'operatore, quelle della seconda pure (rientro).
    `rientro_in` = sede che riavra l'operatore (fine del trasferimento): li l'evento toglie un impedimento."""
    async with evento(sede):
        for s in sorted(set(sedi), key=str):
            await rivaluta(
                conn,
                attore.tenant_id,
                s,
                "trasferimento",
                riferimento,
                attore.account_id,
                adesso,
                da=da,
                a=a,
                operatori=[operatore],
                ripristino=s == rientro_in,
            )


async def sforamento_registrato(
    conn: AsyncConnection,
    attore: Any,
    sede: uuid.UUID,
    riferimento: uuid.UUID,
    adesso: datetime,
    operatore: uuid.UUID,
    da: datetime,
    a: datetime,
) -> None:
    async with evento(sede):
        await rivaluta(
            conn,
            attore.tenant_id,
            sede,
            "sforamento",
            riferimento,
            attore.account_id,
            adesso,
            da=da,
            a=a,
            operatori=[operatore],
        )


_ACCOUNT = text(
    "SELECT o.id, o.main_site_id, a.updated_by FROM account a "
    "JOIN operator o ON o.tenant_id = a.tenant_id AND o.id = a.operator_id "
    "WHERE a.tenant_id = :t AND a.id = :a FOR SHARE OF o"  # prima l'operatore, poi la fattibilita: come i trasferimenti
)
_AMBITO = text(
    "SELECT site_id FROM account_site_scope WHERE tenant_id = :t AND account_id = :a AND revoked_at IS NULL"
)
_SEDI_DI_VISITE = text(
    "SELECT DISTINCT v.site_id FROM visit v "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE v.tenant_id = :t AND v.lifecycle_state = 'confermata' AND a.operator_id = :o AND b.planned_return > :ora"
)


async def sedi_con_visite(
    conn: AsyncConnection, tenant: uuid.UUID, operatore: uuid.UUID, adesso: datetime
) -> list[uuid.UUID]:
    righe = await conn.execute(_SEDI_DI_VISITE, {"t": tenant, "o": operatore, "ora": adesso})
    return list(righe.scalars())


async def assenza_cambiata(
    conn: AsyncConnection,
    attore: Any,
    sede: uuid.UUID,
    riferimento: uuid.UUID,
    adesso: datetime,
    operatore: uuid.UUID,
    da: datetime,
    a: datetime | None,
    ripristino: bool,
) -> list[uuid.UUID]:
    """Un'assenza vale in ogni sede (DEC-136): si rivalutano le visite di tutte. Restituisce quelle non fattibili della
    sola sede di chi registra: le altre si aggiornano ma non si rivelano."""
    qui: list[uuid.UUID] = []
    async with evento(sede):
        for s in sorted({sede, *await sedi_con_visite(conn, attore.tenant_id, operatore, adesso)}, key=str):
            esito = await rivaluta(
                conn,
                attore.tenant_id,
                s,
                "assenza_operatore",
                riferimento,
                attore.account_id,
                adesso,
                da=da,
                a=a,
                operatori=[operatore],
                ripristino=ripristino,
            )
            if s == sede:
                qui = esito.impattate
    return qui


class ImpattiSospensione:
    """Aggancio `account.AnalisiImpattiSospensione` (SV-12): le visite future dell'operatore collegato diventano
    `da_verificare` con `account_sospeso`. Vale anche per la riattivazione, che le riporta a `fattibile`. L'autore
    e chi ha appena cambiato lo stato (`updated_by`, stessa transazione). Un account senza operatore non ha impatti."""

    def __init__(self, orologio: account.Orologio) -> None:
        self.orologio = orologio

    async def analizza(
        self, conn: AsyncConnection, tenant_id: uuid.UUID, account_id: uuid.UUID
    ) -> list[account.Impatto]:
        riga = (await conn.execute(_ACCOUNT, {"t": tenant_id, "a": account_id})).one_or_none()
        if riga is None:
            return []
        operatore, principale, autore = riga
        visibili = set((await conn.execute(_AMBITO, {"t": tenant_id, "a": autore})).scalars())
        adesso = self.orologio()
        sedi = await sedi_con_visite(conn, tenant_id, operatore, adesso)
        impatti: list[account.Impatto] = []
        for s in sorted({principale, *sedi}, key=str):
            esito = await rivaluta(
                conn,
                tenant_id,
                s,
                "sospensione_account",
                account_id,
                autore,
                adesso,
                da=adesso,
                a=None,
                operatori=[operatore],
            )
            if s in visibili:  # le altre sedi si aggiornano ma non si rivelano a chi non le vede
                impatti.extend(
                    account.Impatto(tipo="visita_da_verificare", riferimento_id=v) for v in esito.impattate
                )
        return impatti
