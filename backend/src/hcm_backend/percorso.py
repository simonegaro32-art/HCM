"""Scrittura di un giro (W-HUB-006, W-HUB-003, W-OPT-007; HCM-07 §9 `route_block`, `route_block_member`, `route_stop`,
`route_leg`, `visit_role_assignment`; DEC-105, DEC-119).

Un blocco sede -> visite in ordine -> sede con equipaggio, fermate, tratte, assegnazioni e le occupazioni corrispondenti.
Lo usano la conferma di una proposta, la modifica assistita e l'annullamento, cosi le scritture non possono divergere.
Lavora nella transazione del chiamante, DOPO la rivalidazione sotto lock: qui non si decide nulla.

Le visite gia confermate che finiscono nel blocco nuovo (`Fermata.revisione`) prendono una nuova revisione con lo STESSO
accordo e le STESSE persone: cambia solo il giro a cui appartengono. Per ognuna lo storico registra `visita.giro_aggiornato`.
"""

# ruff: noqa: E501 (SQL; i frammenti sono costanti)
from __future__ import annotations

import dataclasses
import uuid
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass
from itertools import pairwise

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import giri, stime, storico, viaggi
from hcm_backend.occupazioni import NuovaOccupazione, Sostituita

EVENTO_GIRO = "visita.giro_aggiornato"
_IDS = ARRAY(PGUUID(as_uuid=True))
_STESSA_USCITA = (
    "FROM route_block o WHERE CAST(:corsa AS boolean) AND o.tenant_id = :t AND o.site_id = :s AND o.vehicle_id = :v "
    "AND o.planned_departure = :pd"
)
_BLOCCO = text(
    "INSERT INTO route_block (id, tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, "  # noqa: S608 (frammento costante)
    "planned_return, start_anchor_kind, end_anchor_kind, rewritten_en_route, out_until, next_from) "
    "VALUES (:id, :t, :s, :rev, :v, :pd, :pr, 'sede', 'sede', :corsa, "
    # la stessa uscita riscritta piu volte non dimentica la deviazione gia nota
    f"GREATEST(CAST(:fuori AS timestamptz), (SELECT max(o.out_until) {_STESSA_USCITA})), "
    f"GREATEST(CAST(:dal AS timestamptz), (SELECT max(o.next_from) {_STESSA_USCITA})))"
)
_MEMBRO = text(
    "INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role) "
    "VALUES (:t, :s, :b, :o, :r)"
)
_FERMATA = text(
    "INSERT INTO route_stop (id, tenant_id, site_id, route_block_id, stop_order, kind, visit_schedule_revision_id, "
    "planned_arrival, planned_start, planned_departure) VALUES (:id, :t, :s, :b, :n, :k, :vr, :ar, :st, :dp)"
)
_TRATTA = text(
    "INSERT INTO route_leg (tenant_id, site_id, route_block_id, from_stop_id, to_stop_id, planned_departure, "
    "planned_arrival, planned_distance_m, nominal_travel_s, buffer_s, travel_source) "
    "VALUES (:t, :s, :b, :da, :a, :pd, :pa, :m, :nom, :buf, 'matrice_finta')"
)
_COORDINATE_SEDE = text("SELECT coordinates[0], coordinates[1] FROM site WHERE tenant_id = :t AND id = :s")
# la stima della stessa tratta, nello stesso verso, piu vicina all'ora in cui si parte
_METRI_STIMATI = text(
    "SELECT e.distance_m FROM travel_estimate e WHERE e.tenant_id = :t AND e.site_id = :s AND e.origin_ref = :da "
    "AND e.destination_ref = :a AND e.source = :fonte AND e.reuse_policy_version = :regola AND e.valid_until > clock_timestamp() "
    "ORDER BY abs(extract(epoch FROM e.departure_at - CAST(:quando AS timestamptz))) LIMIT 1"
)
# stima scaduta: i minuti vengono dal giro di prima (DEC-122 p.3), quindi anche i metri. Nulla = la sede
_METRI_DI_PRIMA = text(
    "SELECT l.planned_distance_m FROM route_leg l "
    "JOIN route_block b ON b.tenant_id = l.tenant_id AND b.id = l.route_block_id "
    "JOIN route_stop da ON da.tenant_id = l.tenant_id AND da.id = l.from_stop_id "
    "JOIN route_stop a ON a.tenant_id = l.tenant_id AND a.id = l.to_stop_id "
    "LEFT JOIN visit_schedule_revision p ON p.tenant_id = l.tenant_id AND p.id = da.visit_schedule_revision_id "
    "LEFT JOIN visit_schedule_revision d ON d.tenant_id = l.tenant_id AND d.id = a.visit_schedule_revision_id "
    "WHERE l.tenant_id = :t AND l.site_id = :s AND b.id IN (SELECT r.route_block_id FROM route_stop r "
    "JOIN visit_schedule_revision x ON x.tenant_id = r.tenant_id AND x.id = r.visit_schedule_revision_id "
    "WHERE r.tenant_id = :t AND x.visit_id = COALESCE(CAST(:prima AS uuid), CAST(:dopo AS uuid))) "
    "AND p.visit_id IS NOT DISTINCT FROM CAST(:prima AS uuid) AND d.visit_id IS NOT DISTINCT FROM CAST(:dopo AS uuid) "
    "AND l.nominal_travel_s = :nom AND l.planned_distance_m IS NOT NULL "
    "ORDER BY b.created_at DESC, b.id LIMIT 1"
)
_ASSEGNA = text(
    "INSERT INTO visit_role_assignment (tenant_id, site_id, visit_id, visit_schedule_revision_id, occurrence_id, "
    "occurrence_role_slot_id, operator_id, route_block_id) VALUES (:t, :s, :v, :vr, :o, :slot, :op, :b)"
)
_BLOCCA_VISITE = text(
    "SELECT id FROM visit WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY id FOR NO KEY UPDATE"
).bindparams(bindparam("ids", type_=_IDS))
SUPERA = text(
    "UPDATE visit_schedule_revision SET state = 'superata' WHERE tenant_id = :t AND id = :i AND state = 'corrente'"
)
_REVISIONE_VICINA = text(
    "INSERT INTO visit_schedule_revision (id, tenant_id, site_id, visit_id, schedule_revision_id, agreement_revision_id, "
    "state, feasibility_at_commit, supersedes_id) SELECT :id, r.tenant_id, r.site_id, r.visit_id, :rev, "
    "r.agreement_revision_id, 'corrente', CASE WHEN :in_orario THEN COALESCE((SELECT c.evaluation_state "
    "FROM visit_feasibility_current c WHERE c.tenant_id = r.tenant_id AND c.visit_id = r.visit_id), 'da_verificare') "
    "ELSE 'da_verificare' END, r.id FROM visit_schedule_revision r WHERE r.tenant_id = :t AND r.id = :i"
)
_VISITA_VICINA = text("UPDATE visit SET current_schedule_revision_id = :rv WHERE tenant_id = :t AND id = :v")
# il ritardo gia segnalato resta noto: riscrivere il giro non lo cancella (DEC-138)
_PREVISTO_VICINA = text(
    "UPDATE visit_eta SET schedule_revision_id = :rv WHERE tenant_id = :t AND visit_id = :v AND schedule_revision_id = :i"
)
_ASSEGNA_VICINA = text(
    "INSERT INTO visit_role_assignment (tenant_id, site_id, visit_id, visit_schedule_revision_id, occurrence_id, "
    "occurrence_role_slot_id, operator_id, route_block_id) SELECT a.tenant_id, a.site_id, a.visit_id, :rv, "
    "a.occurrence_id, a.occurrence_role_slot_id, a.operator_id, :b FROM visit_role_assignment a "
    "WHERE a.tenant_id = :t AND a.visit_schedule_revision_id = :i"
)
_REVISIONE_RESTO = text(
    "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by) VALUES (:t, :s, 'ricomposizione', :by) "
    "RETURNING id, revision_no"
)
_OCCUPAZIONI_VECCHIE = text(
    "SELECT 'operatore', id FROM operator_commitment WHERE tenant_id = :t AND active AND route_block_id = ANY(:b) "
    "UNION ALL SELECT 'veicolo', id FROM vehicle_commitment WHERE tenant_id = :t AND active AND route_block_id = ANY(:b)"
).bindparams(bindparam("b", type_=_IDS))


@dataclass(frozen=True)
class VisitaNuova:
    """Una visita per cui si scrive il giro: la sua revisione la crea il chiamante. `posti` = (posto, operatore)."""

    occorrenza: uuid.UUID
    visita: uuid.UUID
    revisione: uuid.UUID
    posti: tuple[tuple[uuid.UUID, uuid.UUID], ...]


# il primo impegno della squadra o del mezzo dopo il giro `b`
_IMPEGNO_DOPO = text(
    "SELECT min(x.da) FROM (SELECT min(lower(occupied_range)) da FROM vehicle_commitment WHERE tenant_id = :t AND active "
    "AND vehicle_id = :v AND route_block_id IS DISTINCT FROM :b AND lower(occupied_range) >= :dopo "
    "UNION ALL SELECT min(lower(occupied_range)) FROM operator_commitment WHERE tenant_id = :t AND active "
    "AND operator_id = ANY(:ops) AND route_block_id IS DISTINCT FROM :b AND lower(occupied_range) >= :dopo) x"
)


@dataclass(frozen=True)
class Contesto:
    """Azienda, sede, chi conferma e la revisione di calendario a cui appartengono i giri scritti."""

    tenant: uuid.UUID
    sede: uuid.UUID
    autore: uuid.UUID
    revisione: uuid.UUID
    numero: int


async def scrivi_giro(
    conn: AsyncConnection,
    x: Contesto,
    p: giri.Percorso,
    veicolo: uuid.UUID,
    equipaggio: Collection[uuid.UUID],
    conducente: uuid.UUID,
    nuove: Sequence[VisitaNuova] = (),
) -> list[NuovaOccupazione]:
    """Blocco, membri, fermate, tratte e assegnazioni. Restituisce le occupazioni da prendere (un'unica chiamata a
    `occupazioni.conferma` del chiamante le scambia con quelle dei giri sostituiti)."""
    viaggi.esigi_completi()
    t, s, blocco = x.tenant, x.sede, uuid.uuid4()
    per_occorrenza = {n.occorrenza: n for n in nuove}
    base = {"t": t, "s": s, "b": blocco}
    await conn.execute(
        _BLOCCO,
        {
            "id": blocco,
            "t": t,
            "s": s,
            "rev": x.revisione,
            "v": veicolo,
            "pd": p.partenza,
            "pr": p.rientro,
            "corsa": p.in_corsa,
            "fuori": p.fuori_fino,
            "dal": p.prossima_dal,
        },
    )
    squadra = sorted(equipaggio, key=str)
    for o in squadra:
        ruolo = "conducente" if o == conducente else "passeggero"
        await conn.execute(_MEMBRO, {**base, "o": o, "r": ruolo})
    tappe = [uuid.uuid4() for _ in range(len(p.fermate) + 2)]
    riga = {**base, "k": "sede", "vr": None, "st": None, "dp": None}
    await conn.execute(_FERMATA, {**riga, "id": tappe[0], "n": 1, "ar": p.partenza})
    for i, f in enumerate(p.fermate, start=1):
        nuova = per_occorrenza.get(f.occorrenza)
        if nuova is not None:
            revisione = nuova.revisione
            for posto, op in nuova.posti:
                await conn.execute(
                    _ASSEGNA,
                    {**base, "v": nuova.visita, "vr": revisione, "o": f.occorrenza, "slot": posto, "op": op},
                )
        else:
            revisione = await _sposta(conn, x, blocco, f, p.in_orario)
        # la prima si raggiunge in orario; se una stima non basta l'arrivo non supera l'inizio (lo segnala la rivalutazione)
        arrivo = min(p.tratte[i - 1].arrivo, f.inizio) if p.tratte else f.inizio
        await conn.execute(
            _FERMATA,
            {**base, "id": tappe[i], "n": i + 1, "k": "visita", "vr": revisione, "ar": arrivo, "st": f.inizio, "dp": f.fine},
        )  # fmt: skip
    await conn.execute(_FERMATA, {**riga, "id": tappe[-1], "n": len(tappe), "ar": p.rientro})
    metri = await _metri(conn, x, p)
    for i, ((da, a), tr) in enumerate(zip(pairwise(tappe), p.tratte, strict=False)):
        partenza = p.partenza if i == 0 else tr.partenza  # la preparazione del mezzo sta nella prima
        await conn.execute(
            _TRATTA,
            {**base, "da": da, "a": a, "pd": partenza, "pa": max(tr.arrivo, partenza), "m": metri[i], "nom": tr.viaggio_min * 60,
             "buf": tr.margine_min * 60},
        )  # fmt: skip
    periodo = (s, p.partenza, p.rientro, blocco, x.revisione)
    return [
        *(NuovaOccupazione("operatore", o, *periodo) for o in squadra),
        NuovaOccupazione("veicolo", veicolo, *periodo),
    ]


async def _metri(conn: AsyncConnection, x: Contesto, p: giri.Percorso) -> list[int | None]:
    """La lunghezza di ogni tratta, dalle stime gia ricevute: nessuna richiesta in piu. Se non si trova resta nulla, mai ricavata
    dai minuti ne dalle coordinate (REQ-REP-003, DEC-197)."""
    if not p.tratte:
        return []
    r = (await conn.execute(_COORDINATE_SEDE, {"t": x.tenant, "s": x.sede})).one()
    sede = viaggi.Punto(float(r[0]), float(r[1])) if r[0] is not None else None
    punti = [sede, *(f.domicilio for f in p.fermate), sede]
    visite = [None, *(f.visita for f in p.fermate), None]
    esito: list[int | None] = []
    for i, tr in enumerate(p.tratte):
        da, a = punti[i], punti[i + 1]
        metri: int | None = None
        if da is not None and da == a:
            metri = 0
        elif da is not None and a is not None:
            rif = {
                "da": stime.impronta(x.tenant, da),
                "a": stime.impronta(x.tenant, a),
                "quando": tr.partenza,
                "fonte": viaggi.NOME_PROVIDER,
                "regola": stime.REGOLA_RIUSO,
            }
            metri = (
                await conn.execute(_METRI_STIMATI, {"t": x.tenant, "s": x.sede, **rif})
            ).scalar_one_or_none()
            prima, dopo = visite[i], visite[i + 1]
            if metri is None and (i == 0 or prima is not None) and (i == len(p.fermate) or dopo is not None):
                vecchia = {"prima": prima, "dopo": dopo, "nom": tr.viaggio_min * 60}
                metri = (
                    await conn.execute(_METRI_DI_PRIMA, {"t": x.tenant, "s": x.sede, **vecchia})
                ).scalar_one_or_none()
        esito.append(metri)
    return esito


async def _sposta(
    conn: AsyncConnection, x: Contesto, blocco: uuid.UUID, f: giri.Fermata, in_orario: bool
) -> uuid.UUID:
    """Una visita gia confermata passa al blocco nuovo: stesso accordo, stesse persone. Lo storico conserva la
    fattibilita che aveva in quel momento, che puo gia essere `non_fattibile` (mezzo fermo)."""
    if f.visita is None or f.revisione is None:
        raise ValueError("visita del giro senza revisione")
    t, revisione = x.tenant, uuid.uuid4()
    await conn.execute(SUPERA, {"t": t, "i": f.revisione})
    await conn.execute(
        _REVISIONE_VICINA,
        {"id": revisione, "t": t, "rev": x.revisione, "i": f.revisione, "in_orario": in_orario},
    )
    await conn.execute(_VISITA_VICINA, {"t": t, "v": f.visita, "rv": revisione})
    await conn.execute(_ASSEGNA_VICINA, {"t": t, "i": f.revisione, "rv": revisione, "b": blocco})
    await conn.execute(_PREVISTO_VICINA, {"t": t, "v": f.visita, "i": f.revisione, "rv": revisione})
    await storico.registra(
        conn,
        tenant_id=t,
        site_id=x.sede,
        aggregate_type="visita",
        aggregate_id=f.visita,
        event_type=EVENTO_GIRO,
        actor_account_id=x.autore,
        after={"revisione": str(x.numero)},
    )
    return revisione


async def scrivi_resto(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    autore: uuid.UUID,
    lasciati: Iterable[tuple[giri.GiroAttivo, Sequence[giri.Percorso]]],
) -> list[NuovaOccupazione]:
    """Le visite rimaste nei giri da cui una e uscita, in una revisione `ricomposizione`: stesso mezzo e stesse persone."""
    da_scrivere = [(g, p) for g, percorsi in lasciati for p in percorsi]
    if not da_scrivere:
        return []
    rev, numero = (await conn.execute(_REVISIONE_RESTO, {"t": tenant, "s": sede, "by": autore})).one()
    x = Contesto(tenant, sede, autore, rev, int(numero))
    nuove: list[NuovaOccupazione] = []
    for g, p in da_scrivere:
        if p.in_corsa and p.rientro > g.rientro:
            valori = {"t": tenant, "b": g.id, "v": g.veicolo, "ops": list(g.equipaggio), "dopo": g.rientro}
            limite = (await conn.execute(_IMPEGNO_DOPO, valori)).scalar_one()
            p = giri.accorcia(p, max(limite, g.rientro)) if limite is not None else p
        if g.in_corsa and not p.in_corsa:  # uno scenario riscrive un giro gia riscritto in corsa: resta tale
            p = dataclasses.replace(p, in_corsa=True)
        nuove += await scrivi_giro(conn, x, p, g.veicolo, g.equipaggio, g.conducente)
    return nuove


async def blocca_visite(conn: AsyncConnection, tenant: uuid.UUID, visite: Collection[uuid.UUID]) -> None:
    """Le visite che cambiano giro, in ordine di id. Prima vengono sempre i lock di ambito dei loro giorni."""
    if visite:
        await conn.execute(_BLOCCA_VISITE, {"t": tenant, "ids": sorted(visite, key=lambda u: u.int)})


async def occupazioni_dei_blocchi(
    conn: AsyncConnection, tenant: uuid.UUID, blocchi: Collection[uuid.UUID]
) -> list[Sostituita]:
    if not blocchi:
        return []
    righe = await conn.execute(_OCCUPAZIONI_VECCHIE, {"t": tenant, "b": list(blocchi)})
    return [Sostituita(r[0], r[1]) for r in righe]


__all__ = [
    "Contesto",
    "VisitaNuova",
    "blocca_visite",
    "occupazioni_dei_blocchi",
    "scrivi_giro",
    "scrivi_resto",
]
