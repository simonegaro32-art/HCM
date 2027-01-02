"""Fatti sintetici su turni, assenze, mezzi e giri per le statistiche (M10, ondata 2), scritti nelle tabelle vere come fa
`statistiche_ambiente.semina`: vincoli di colonna attivi, trigger sospesi. Ore locali in decimali, minuti per viaggi e visite."""

# ruff: noqa: E501 (righe lunghe nei test)
from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any

import psycopg
from psycopg.types.range import TimestamptzRange

from tests.statistiche_ambiente import _superutente, istante


@dataclass
class Visita:
    durata: float = 30
    attesa: float = 0  # minuti fra l'arrivo e l'inizio
    chi: tuple[tuple[str, str], ...] = (("a", "oss"),)  # (persona, qualifica del posto)
    esito: str = "confermata"
    svolta: float | None = None  # minuti veri, se diversi da quelli previsti
    prestazione: str | None = None  # nome; None = quella del mondo di prova
    concordata: float | None = None  # ora locale concordata, se diversa da quella prevista


@dataclass
class Giro:
    """Partenza, poi tratta, visita, tratta, ..., tratta. `tratte`: (viaggio, margine, metri); vuoto = giro senza tempi."""

    giorno: date
    ora: float
    visite: Sequence[Visita]
    tratte: Sequence[tuple[float, float, int | None]]
    squadra: tuple[str, ...] = ("a",)
    mezzo: str = "m1"
    sede: uuid.UUID | None = None
    preparazione: float = 0
    attivo: bool = True
    durata: float | None = None  # senza tratte: quanto dura tutto il giro


@dataclass
class Risorse:
    turni: Sequence[tuple[str, date, Sequence[tuple[str, float, float]]]] = field(
        default_factory=list
    )  # persona, giorno, [(tipo, da, a)]
    turni_altrove: Sequence[tuple[str, date, Sequence[tuple[str, float, float]]]] = field(
        default_factory=list
    )  # nella seconda sede
    qualifiche: dict[str, list[tuple[str, date, date | None]]] = field(default_factory=dict)
    assenze: list[tuple[str, datetime, datetime | None]] = field(default_factory=list)
    trasferimenti: list[tuple[str, datetime, datetime]] = field(
        default_factory=list
    )  # dalla prima alla seconda sede
    non_attivi: list[tuple[str, datetime]] = field(default_factory=list)
    fermi: list[tuple[str, datetime, datetime | None]] = field(default_factory=list)
    giri: list[Giro] = field(default_factory=list)


def semina_risorse(owner_dsn: str, m: Any, r: Risorse) -> dict[str, uuid.UUID]:
    """Crea persone (`a`, `b`...), mezzi e qualifiche nominati nei fatti. Restituisce gli id per nome."""
    t, altra = m.az.id, m.az.s2
    ids: dict[str, uuid.UUID] = {}
    with psycopg.connect(_superutente(owner_dsn)) as c:
        c.execute("SET LOCAL session_replication_role = replica")

        def metti(tabella: str, **campi: Any) -> uuid.UUID:
            id_: uuid.UUID = campi.pop("id", None) or uuid.uuid4()
            v = {"id": id_, "tenant_id": t, **campi}
            c.execute(
                f"INSERT INTO {tabella} ({', '.join(v)}) VALUES ({', '.join(['%s'] * len(v))})",  # noqa: S608
                list(v.values()),
            )
            return id_

        def intervallo(da: datetime, a: datetime | None) -> Any:
            return TimestamptzRange(da, a, "[)")

        def persona(nome: str) -> uuid.UUID:
            if nome not in ids:
                ids[nome] = metti("operator", code=f"R{uuid.uuid4().hex[:8].upper()}", first_name="Nome", last_name="Cognome", main_site_id=m.sede)  # fmt: skip
            return ids[nome]

        def mezzo(nome: str, sede: uuid.UUID) -> uuid.UUID:
            if nome not in ids:
                ids[nome] = metti("vehicle", site_id=sede, code=f"M{uuid.uuid4().hex[:8].upper()}")
            return ids[nome]

        def qualifica(nome: str) -> uuid.UUID:
            if nome not in ids:
                ids[nome] = metti("qualification", code=f"Q{uuid.uuid4().hex[:8].upper()}", label=nome)
            return ids[nome]

        def prestazione(nome: str | None) -> uuid.UUID:
            if nome is None:
                return m.svc  # type: ignore[no-any-return]
            if nome not in ids:
                ids[nome] = metti("service_catalog", code=f"S{uuid.uuid4().hex[:8].upper()}", name=nome)
            return ids[nome]

        for sede, turni in ((m.sede, r.turni), (altra, r.turni_altrove)):
            for p, g, segmenti in turni:
                rev = metti("shift_revision", site_id=sede, operator_id=persona(p), service_date=g, revision_no=1, source_kind="manuale", created_by=m.d)  # fmt: skip
                for tipo, da, a in segmenti:
                    metti("shift_segment", shift_revision_id=rev, kind=tipo, period=intervallo(istante(g, da), istante(g, a)))  # fmt: skip
        for p, elenco in r.qualifiche.items():
            for q, dal, al in elenco:
                metti("operator_qualification", operator_id=persona(p), qualification_id=qualifica(q), valid_from=dal, valid_to=al, created_by=m.d, closed_by=m.d if al else None)  # fmt: skip
        for p, dal_, fine in r.assenze:
            metti("operator_unavailability", site_id=m.sede, operator_id=persona(p), period=intervallo(dal_, fine), reason_code="assenza_programmata", created_by=m.d)  # fmt: skip
        for p, dal_, fine in r.trasferimenti:
            metti("operator_site_assignment", operator_id=persona(p), origin_site_id=m.sede, destination_site_id=altra, period=intervallo(dal_, fine), approved_by=m.d)  # fmt: skip
        for p, dal_ in r.non_attivi:
            metti("operator_event", operator_id=persona(p), action="stato_cambiato", actor_account_id=m.d, status_after="non_attivo", reason_code="altro", created_at=dal_)  # fmt: skip
        for v, dal_, fine in r.fermi:
            metti("vehicle_unavailability", vehicle_id=mezzo(v, m.sede), period=intervallo(dal_, fine), reason_code="manutenzione", created_by=m.d)  # fmt: skip
        for uscita in r.giri:
            _giro(metti, intervallo, persona, mezzo, qualifica, prestazione, m, uscita, uscita.sede or m.sede)
    return ids


def _giro(
    metti: Any,
    intervallo: Any,
    persona: Any,
    mezzo: Any,
    qualifica: Any,
    prestazione: Any,
    m: Any,
    g: Giro,
    sede: uuid.UUID,
) -> None:
    def minuti(x: float) -> timedelta:
        return timedelta(minutes=x)

    via = istante(g.giorno, g.ora)
    blocco, rev = uuid.uuid4(), uuid.uuid4()
    fermate: list[dict[str, Any]] = [{"kind": "sede", "planned_arrival": via}]
    tratte: list[dict[str, Any]] = []
    ora, parte = via + minuti(g.preparazione), via
    for i, v in enumerate(g.visite):
        if g.tratte:
            viaggio, margine, metri = g.tratte[i]
            arrivo = ora + minuti(viaggio + margine)
            tratte.append({"planned_departure": parte, "planned_arrival": arrivo, "planned_distance_m": metri, "nominal_travel_s": viaggio * 60, "buffer_s": margine * 60})  # fmt: skip
            ora = arrivo
        inizio = ora + minuti(v.attesa)
        fine = inizio + minuti(v.durata)
        visita, revisione = uuid.uuid4(), uuid.uuid4()
        concordato = inizio if v.concordata is None else istante(g.giorno, v.concordata)
        rich = metti("service_request", site_id=sede, patient_id=m.paz, priority="ordinaria", intake_at=via - timedelta(days=2), state="da_pianificare", created_by=m.d)  # fmt: skip
        riga = metti("request_line", request_id=rich, line_no=1, kind="singola", requested_date=g.giorno, service_id=prestazione(v.prestazione), service_revision_id=m.rev, authorized_duration_s=1800, window_start_min=480, window_end_min=1080, window_mode="inizio")  # fmt: skip
        metti("occurrence", id=visita, site_id=sede, request_id=rich, request_line_id=riga, intended_date=g.giorno, occurrence_key=f"r1:{g.giorno.isoformat()}", window_start=via, window_end=via + timedelta(hours=10), planning_state="confermata")  # fmt: skip
        accordo = metti("visit_agreement_revision", site_id=sede, visit_id=visita, revision_no=1, agreed_start=concordato, duration_s=max(60, round(v.durata * 60)), service_revision_id=m.rev, address_snapshot_id=uuid.uuid4(), patient_verification_id=uuid.uuid4(), confirmed_by=m.d)  # fmt: skip
        metti("visit", id=visita, site_id=sede, occurrence_id=visita, current_agreement_id=accordo, current_schedule_revision_id=revisione, lifecycle_state="confermata")  # fmt: skip
        for n, (p, q) in enumerate(v.chi):
            posto = metti("occurrence_role_slot", occurrence_id=visita, slot_no=n + 1, qualification_id=qualifica(q), origin="catalogo")  # fmt: skip
            metti("visit_role_assignment", site_id=sede, visit_id=visita, visit_schedule_revision_id=revisione, occurrence_id=visita, occurrence_role_slot_id=posto, operator_id=persona(p), route_block_id=blocco)  # fmt: skip
        if v.esito != "confermata":
            chiusa = v.esito in ("completata", "interrotta")
            fine_vera = inizio + minuti(v.durata if v.svolta is None else v.svolta)
            metti(
                "visit_execution", site_id=sede, visit_id=visita, state=v.esito, last_event_id=uuid.uuid4(),
                arrived_at=None if v.esito == "non_eseguita" else inizio, started_at=None if v.esito == "non_eseguita" else inizio,
                ended_at=fine_vera if chiusa else None, closed_at=None if v.esito == "in_corso" else fine_vera,
                reason_code={"non_eseguita": "paziente_assente", "interrotta": "paziente"}.get(v.esito),
            )  # fmt: skip
        fermate.append({"kind": "visita", "planned_arrival": ora, "planned_start": inizio, "planned_departure": fine, "visit_schedule_revision_id": revisione})  # fmt: skip
        ora = parte = fine
    if g.tratte:
        viaggio, margine, metri = g.tratte[-1]
        ora = ora + minuti(viaggio + margine)
        tratte.append({"planned_departure": parte, "planned_arrival": ora, "planned_distance_m": metri, "nominal_travel_s": viaggio * 60, "buffer_s": margine * 60})  # fmt: skip
    rientro = ora if g.durata is None else via + minuti(g.durata)
    fermate.append({"kind": "sede", "planned_arrival": rientro})
    mezzo_id = mezzo(g.mezzo, sede)
    metti("route_block", id=blocco, site_id=sede, schedule_revision_id=rev, vehicle_id=mezzo_id, planned_departure=via, planned_return=rientro, start_anchor_kind="sede", end_anchor_kind="sede")  # fmt: skip
    for n, p in enumerate(g.squadra):
        metti("route_block_member", site_id=sede, route_block_id=blocco, operator_id=persona(p), member_role="conducente" if n == 0 else "passeggero")  # fmt: skip
    tappe = [metti("route_stop", site_id=sede, route_block_id=blocco, stop_order=n, **f) for n, f in enumerate(fermate, 1)]  # fmt: skip
    for n, x in enumerate(tratte):
        metti("route_leg", site_id=sede, route_block_id=blocco, from_stop_id=tappe[n], to_stop_id=tappe[n + 1], travel_source="matrice_finta", **x)  # fmt: skip
    stato = {"active": g.attivo, "deactivated_at": None if g.attivo else via, "deactivated_by": None if g.attivo else m.d}  # fmt: skip
    comune = {"site_id": sede, "occupied_range": intervallo(via, rientro), "route_block_id": blocco, "source_schedule_revision_id": rev, "created_by": m.d, **stato}  # fmt: skip
    for p in g.squadra:
        metti("operator_commitment", operator_id=persona(p), **comune)
    metti("vehicle_commitment", vehicle_id=mezzo_id, **comune)
