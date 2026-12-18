# ruff: noqa: E501 (righe lunghe di SQL; nomi di tabella fissi)
"""Costruttore SINTETICO di una visita confermata completa per le prove di migrazione (0047, 0048).

Scrive con il RUOLO APPLICATIVO e col contesto dell'azienda, come fara la conferma di PR2: revisione, blocco, membri,
visita (con gli identificativi di accordo e revisione gia scelti: le FK sono differite), snapshot, verifica, accordo,
revisione della visita, fermate, tratta, assegnazioni e occupazioni, in UNA transazione. `omit` toglie un pezzo per
provare il vincolo differito «visita completa». Nessun dato reale: nomi, codici e date inventati."""

from __future__ import annotations

import secrets
import uuid
from collections.abc import Collection
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg

from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.cataloghi_ambiente import inserisci_voce
from tests.operatori_ambiente import inserisci_operatore
from tests.pazienti_ambiente import inserisci_paziente
from tests.richieste_ambiente import inserisci_prestazione
from tests.veicoli_ambiente import inserisci_veicolo

INIZIO = datetime(2031, 6, 3, 8, 0, tzinfo=UTC)


def come(dsn: str, tenant: uuid.UUID | None) -> psycopg.Connection[Any]:
    c = psycopg.connect(dsn)
    if tenant is not None:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(tenant),))
    return c


@dataclass
class Visita:
    occorrenza: uuid.UUID
    richiesta: uuid.UUID
    visita: uuid.UUID
    revisione: uuid.UUID
    blocco: uuid.UUID
    accordo: uuid.UUID
    snapshot: uuid.UUID
    verifica: uuid.UUID
    rev_visita: uuid.UUID
    assegnazioni: list[uuid.UUID]
    occ_operatore: uuid.UUID | None
    occ_veicolo: uuid.UUID | None


class Mondo:
    def __init__(self, owner: str, app: str, posti: int = 1) -> None:
        self.owner, self.app = owner, app
        self.az: Azienda = azienda_nuova(owner)
        self.ua = inserisci(owner, self.az, "amministrativo", [self.az.s1, self.az.s2])
        self.paz = inserisci_paziente(app, self.az.id, self.az.s1, self.ua)
        with come(
            app, self.az.id
        ) as c:  # domicilio corrente del paziente (origine dello snapshot dell'accordo)
            ind: Any = c.execute(
                "INSERT INTO patient_address (tenant_id, patient_id, street, civic, city, created_by) "
                "VALUES (%s, %s, 'Via Prova', '1', 'Cittaprova', %s) RETURNING id",
                (self.az.id, self.paz, self.ua),
            ).fetchone()
            c.commit()
        self.indirizzo = uuid.UUID(str(ind[0]))
        self.qual = inserisci_voce(owner, self.az.id, "qualification", "Q1")
        self.svc, self.rev_svc = inserisci_prestazione(
            owner, self.az.id, self.ua, "P1", ruoli=((self.qual, posti),), durata=1800
        )
        sfx = secrets.token_hex(3).upper()
        self.ops = [
            inserisci_operatore(owner, self.az.id, self.az.s1, f"OP{i}{sfx}") for i in range(posti + 1)
        ]
        self.veicolo = inserisci_veicolo(owner, self.az.id, self.az.s1, f"MZ{sfx}", f"ZV{sfx}")
        self.posti = posti

    def occorrenza(
        self, giorno: str = "2031-06-03", chiave: str | None = None
    ) -> tuple[uuid.UUID, uuid.UUID, list[uuid.UUID]]:
        """(occorrenza, richiesta, posti) di una richiesta da_pianificare con una riga e `posti` posti."""
        with come(self.app, self.az.id) as c:
            r: Any = c.execute(
                "INSERT INTO service_request (tenant_id, site_id, patient_id, created_by, priority) VALUES (%s, %s, %s, %s, 'ordinaria') RETURNING id",
                (self.az.id, self.az.s1, self.paz, self.ua),
            ).fetchone()
            ln: Any = c.execute(
                "INSERT INTO request_line (tenant_id, request_id, line_no, kind, requested_date, service_id, service_revision_id, authorized_duration_s, window_start_min, window_end_min, window_mode) "
                "VALUES (%s, %s, 1, 'singola', %s, %s, %s, 1800, 480, 720, 'inizio') RETURNING id",
                (self.az.id, r[0], giorno, self.svc, self.rev_svc),
            ).fetchone()
            c.execute("UPDATE service_request SET state = 'da_pianificare' WHERE id = %s", (r[0],))
            o: Any = c.execute(
                "INSERT INTO occurrence (tenant_id, site_id, request_id, request_line_id, occurrence_key, intended_date, window_start, window_end) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    self.az.id,
                    self.az.s1,
                    r[0],
                    ln[0],
                    chiave or f"s:{giorno}",
                    giorno,
                    f"{giorno}T06:00Z",
                    f"{giorno}T10:00Z",
                ),
            ).fetchone()
            slots = []
            for n in range(1, self.posti + 1):
                s: Any = c.execute(
                    "INSERT INTO occurrence_role_slot (tenant_id, occurrence_id, slot_no, qualification_id, origin) VALUES (%s, %s, %s, %s, 'catalogo') RETURNING id",
                    (self.az.id, o[0], n, self.qual),
                ).fetchone()
                slots.append(uuid.UUID(str(s[0])))
            c.commit()
        return uuid.UUID(str(o[0])), uuid.UUID(str(r[0])), slots

    def seconda_occorrenza_stessa_richiesta(
        self, richiesta: uuid.UUID, giorno: str
    ) -> tuple[uuid.UUID, list[uuid.UUID]]:
        with come(self.app, self.az.id) as c:
            ln: Any = c.execute("SELECT id FROM request_line WHERE request_id = %s", (richiesta,)).fetchone()
            o: Any = c.execute(
                "INSERT INTO occurrence (tenant_id, site_id, request_id, request_line_id, occurrence_key, intended_date, window_start, window_end) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                (
                    self.az.id,
                    self.az.s1,
                    richiesta,
                    ln[0],
                    f"r1:{giorno}",
                    giorno,
                    f"{giorno}T06:00Z",
                    f"{giorno}T10:00Z",
                ),
            ).fetchone()
            slots = []
            for n in range(1, self.posti + 1):
                s: Any = c.execute(
                    "INSERT INTO occurrence_role_slot (tenant_id, occurrence_id, slot_no, qualification_id, origin) VALUES (%s, %s, %s, %s, 'catalogo') RETURNING id",
                    (self.az.id, o[0], n, self.qual),
                ).fetchone()
                slots.append(uuid.UUID(str(s[0])))
            c.commit()
        return uuid.UUID(str(o[0])), slots

    def conferma(
        self,
        occ: uuid.UUID,
        slots: list[uuid.UUID],
        richiesta: uuid.UUID,
        omit: Collection[str] = (),
        inizio: datetime = INIZIO,
        commit: bool = True,
        conn: psycopg.Connection[Any] | None = None,
        *,
        indirizzo: uuid.UUID | None = None,
        sede_snapshot: uuid.UUID | None = None,
        revisione_prestazione: uuid.UUID | None = None,
        extra_membro: str | None = None,
        stretta: str | None = None,
        snapshot_senza_origine: bool = False,
    ) -> Visita:
        """Varianti per le prove negative: `indirizzo` (origine dello snapshot, di default il domicilio del paziente),
        `sede_snapshot`, `revisione_prestazione` (dell'accordo), `extra_membro` ('conducente' o 'passeggero': un
        membro in piu del blocco, senza assegnazione; ha l'occupazione salvo `omit` = 'occupazione_extra') e `stretta`
        ('veicolo' o 'operatore': l'occupazione finisce un minuto prima del rientro),
        `snapshot_senza_origine` (nessun legame con un indirizzo del paziente)."""
        az = self.az
        ids = {k: uuid.uuid4() for k in ("visita", "accordo", "snapshot", "verifica", "rev_visita")}
        partenza, rientro = inizio - timedelta(minutes=10), inizio + timedelta(minutes=40)
        c = conn or come(self.app, az.id)
        try:
            rev: Any = c.execute(
                "INSERT INTO schedule_revision (tenant_id, site_id, cause, approved_by) VALUES (%s, %s, 'conferma', %s) RETURNING id",
                (az.id, az.s1, self.ua),
            ).fetchone()
            blocco: Any = c.execute(
                "INSERT INTO route_block (tenant_id, site_id, schedule_revision_id, vehicle_id, planned_departure, planned_return, start_anchor_kind, end_anchor_kind) "
                "VALUES (%s, %s, %s, %s, %s, %s, 'sede', 'sede') RETURNING id",
                (az.id, az.s1, rev[0], self.veicolo, partenza, rientro),
            ).fetchone()
            usati = self.ops[: len(slots)]
            extra = self.ops[len(slots)] if extra_membro else None
            for i, o in enumerate(usati):
                guida = i == 0 and "conducente" not in omit and extra_membro != "conducente"
                ruolo = "conducente" if guida else "passeggero"
                c.execute(
                    "INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role) VALUES (%s, %s, %s, %s, %s)",
                    (az.id, az.s1, blocco[0], o, ruolo),
                )
            if extra is not None:
                c.execute(
                    "INSERT INTO route_block_member (tenant_id, site_id, route_block_id, operator_id, member_role) VALUES (%s, %s, %s, %s, %s)",
                    (az.id, az.s1, blocco[0], extra, extra_membro),
                )
            c.execute(
                "INSERT INTO visit (id, tenant_id, site_id, occurrence_id, current_agreement_id, current_schedule_revision_id) VALUES (%s, %s, %s, %s, %s, %s)",
                (
                    ids["visita"],
                    az.id,
                    az.s1,
                    occ,
                    None if "accordo" in omit else ids["accordo"],
                    ids["rev_visita"],
                ),
            )
            c.execute(
                "INSERT INTO visit_address_snapshot (id, tenant_id, site_id, source_address_id, street, civic, city) VALUES (%s, %s, %s, %s, 'Via Prova', '1', 'Cittaprova')",
                (
                    ids["snapshot"],
                    az.id,
                    sede_snapshot or az.s1,
                    None if snapshot_senza_origine else (indirizzo or self.indirizzo),
                ),
            )
            c.execute(
                "INSERT INTO appointment_change_verification (id, tenant_id, site_id, visit_id, channel, outcome, declared_at, patient_contact_verified_by) "
                "VALUES (%s, %s, %s, %s, 'telefono', 'accettato', clock_timestamp(), %s)",
                (ids["verifica"], az.id, az.s1, ids["visita"], self.ua),
            )
            if "accordo" not in omit:
                c.execute(
                    "INSERT INTO visit_agreement_revision (id, tenant_id, site_id, visit_id, revision_no, agreed_start, duration_s, service_revision_id, address_snapshot_id, patient_verification_id, confirmed_by) "
                    "VALUES (%s, %s, %s, %s, 1, %s, 1800, %s, %s, %s, %s)",
                    (
                        ids["accordo"],
                        az.id,
                        az.s1,
                        ids["visita"],
                        inizio,
                        revisione_prestazione or self.rev_svc,
                        ids["snapshot"],
                        ids["verifica"],
                        self.ua,
                    ),
                )
            c.execute(
                "INSERT INTO visit_schedule_revision (id, tenant_id, site_id, visit_id, schedule_revision_id, agreement_revision_id, state, feasibility_at_commit) "
                "VALUES (%s, %s, %s, %s, %s, %s, 'corrente', 'fattibile')",
                (ids["rev_visita"], az.id, az.s1, ids["visita"], rev[0], ids["accordo"]),
            )
            fermate = []
            for n, (tipo, vr, arrivo) in enumerate(
                (("sede", None, partenza), ("visita", ids["rev_visita"], inizio), ("sede", None, rientro)),
                start=1,
            ):
                f: Any = c.execute(
                    "INSERT INTO route_stop (tenant_id, site_id, route_block_id, stop_order, kind, visit_schedule_revision_id, planned_arrival) VALUES (%s, %s, %s, %s, %s, %s, %s) RETURNING id",
                    (az.id, az.s1, blocco[0], n, tipo, vr, arrivo),
                ).fetchone()
                fermate.append(f[0])
            for da, a, ta, tb in (
                (fermate[0], fermate[1], partenza, inizio),
                (fermate[1], fermate[2], inizio + timedelta(minutes=30), rientro),
            ):
                c.execute(
                    "INSERT INTO route_leg (tenant_id, site_id, route_block_id, from_stop_id, to_stop_id, planned_departure, planned_arrival, nominal_travel_s, buffer_s, travel_source) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s, 540, 60, 'matrice_finta')",
                    (az.id, az.s1, blocco[0], da, a, ta, tb),
                )
            assegnazioni = []
            if "assegnazione" not in omit:
                for s, o in zip(slots, usati, strict=True):
                    asg: Any = c.execute(
                        "INSERT INTO visit_role_assignment (tenant_id, site_id, visit_id, visit_schedule_revision_id, occurrence_id, occurrence_role_slot_id, operator_id, route_block_id) "
                        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s) RETURNING id",
                        (az.id, az.s1, ids["visita"], ids["rev_visita"], occ, s, o, blocco[0]),
                    ).fetchone()
                    assegnazioni.append(asg[0])
            occ_op = occ_v = None
            fine_occ = rientro - timedelta(minutes=1) if stretta == "operatore" else rientro
            fine_veic = rientro - timedelta(minutes=1) if stretta == "veicolo" else rientro
            if "occupazione_operatore" not in omit:
                for o in usati:
                    x: Any = c.execute(
                        "INSERT INTO operator_commitment (tenant_id, site_id, operator_id, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
                        "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), %s, %s, %s) RETURNING id",
                        (az.id, az.s1, o, partenza, fine_occ, self.ua, rev[0], blocco[0]),
                    ).fetchone()
                    occ_op = x[0]
            if extra is not None and "occupazione_extra" in omit:
                pass
            elif extra is not None:
                c.execute(
                    "INSERT INTO operator_commitment (tenant_id, site_id, operator_id, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
                    "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), %s, %s, %s)",
                    (az.id, az.s1, extra, partenza, rientro, self.ua, rev[0], blocco[0]),
                )
            if "occupazione_veicolo" not in omit:
                y: Any = c.execute(
                    "INSERT INTO vehicle_commitment (tenant_id, site_id, vehicle_id, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
                    "VALUES (%s, %s, %s, tstzrange(%s, %s, '[)'), %s, %s, %s) RETURNING id",
                    (az.id, az.s1, self.veicolo, partenza, fine_veic, self.ua, rev[0], blocco[0]),
                ).fetchone()
                occ_v = y[0]
            if commit:
                c.commit()
        finally:
            if conn is None:
                c.close()
        return Visita(
            occ,
            richiesta,
            ids["visita"],
            rev[0],
            blocco[0],
            ids["accordo"],
            ids["snapshot"],
            ids["verifica"],
            ids["rev_visita"],
            assegnazioni,
            occ_op,
            occ_v,
        )
