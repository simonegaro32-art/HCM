"""Agenda dell'operatore ed esecuzione della visita dall'app (W-HUB-031, W-APP-001/002/003, W-OPS-005/006, W-HUB-023, W-SCH-003;
CA-HUB-031-01, CA-APP-002-01, CA-APP-003-01, CA-OPS-005-01, CA-OPS-006-01; PER-033, PER-034, PER-021; HCM-08 `M/agenda`,
`M/visits/{id}/events`; DEC-145, DEC-146, DEC-147; DoR M08 §4).

- `GET M/agenda`: le visite confermate assegnate a chi chiede, nella revisione di adesso: una visita appena confermata c'e subito,
  senza nessuna pubblicazione. Giorni locali della sede della visita. Solo sedi in cui la chiave e consentita, solo pazienti a
  cui quella sede ha ancora accesso. Sola lettura: da qui nessun orario cambia.
- `POST M/visits/{id}/events`: arrivo, inizio, fine, interruzione, non eseguita. Vale per la visita, quindi per tutta la squadra
  (DEC-84); l'evento dice chi l'ha registrato. L'ora e quella del server. Idempotente per `client_event_id`.
- Storico, audit e avviso all'hub nascono nella stessa transazione, senza la nota.
- Una squadra segue una visita alla volta: con un'altra aperta nello stesso periodo l'arrivo si rifiuta.

Nessun conteggio e nessuna misura di chi lavora (REQ-APP-012).
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import json
import unicodedata
import uuid
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, esecuzione, identita, percorso, permessi, storico, visite
from hcm_backend.realtime import Sessione
from hcm_backend.turni import _BLOCCA

A_AGENDA = "visite.mia_agenda"
A_REGISTRA = "visite.esecuzione_registra"
OUTBOX = "visit.execution_changed"
# VALORI PROVVISORI
GIORNI_MASSIMI = 42  # un mese intero visto per settimane
GIORNI_INDIETRO = 31
GIORNI_AVANTI = 90
VOCI_MASSIME = 500

M_DUPLICATO = "evento_duplicato"
M_CAMBIATA = "visita_cambiata"
M_NON_AMMESSA = "azione_non_ammessa"
M_NON_PARTITO = "giro_non_partito"
M_SCADUTA = "registrazione_scaduta"
M_ALTRA_APERTA = "altra_visita_aperta"
M_MOTIVO = "motivo_non_valido"
M_NOTA = "nota_obbligatoria"


class EventoDuplicato(account.ConflittoRisorsa):
    voce = (M_DUPLICATO, "Lo stesso invio e gia stato registrato con dati diversi")


class VisitaCambiata(account.ConflittoRisorsa):
    voce = (M_CAMBIATA, "La visita e stata aggiornata: rileggerla prima di registrare")


class AzioneNonAmmessa(account.ConflittoRisorsa):
    voce = (M_NON_AMMESSA, "Azione non ammessa nello stato attuale della visita")


class GiroNonPartito(account.ConflittoRisorsa):
    voce = (M_NON_PARTITO, "Si registra dalla partenza prevista del giro in poi")


class RegistrazioneScaduta(account.ConflittoRisorsa):
    voce = (M_SCADUTA, "E passato troppo tempo dalla visita: serve l'ufficio")


class AltraVisitaAperta(account.ConflittoRisorsa):
    voce = (M_ALTRA_APERTA, "La squadra ha un'altra visita aperta: va chiusa prima")


# --- Modelli ---------------------------------------------------------------------------------------------------------


class AgeVisita(BaseModel):
    id: uuid.UUID
    site_id: uuid.UUID
    site_name: str
    timezone: str
    service_date: date
    agreed_start: datetime
    expected_start: datetime
    delay: visite.VisRitardo | None
    duration_s: int
    patient_name: str | None
    service_name: str
    priority: Literal["ordinaria", "urgente"]
    address: str
    city: str
    operators: list[visite.VisOperatore]
    vehicle: visite.VisMezzo | None
    execution_state: esecuzione.StatoEsecuzione
    execution: esecuzione.VisEsecuzione | None
    version: int


class AgeAgenda(BaseModel):
    """`truncated`: il periodo contiene piu visite di quante se ne restituiscano."""

    items: list[AgeVisita]
    truncated: bool
    as_of: datetime


class AgeEvento(BaseModel):
    """`observed_version`: la versione della visita che l'operatore aveva davanti."""

    model_config = ConfigDict(extra="forbid")

    action: esecuzione.Azione
    observed_version: int = Field(ge=1)
    client_event_id: uuid.UUID = Field(description="Id generato dall'app: rende l'invio idempotente")
    reason: esecuzione.MotivoEsecuzione | None = None
    note: str | None = Field(default=None, max_length=esecuzione.NOTA_MASSIMA)

    @field_validator("note")
    @classmethod
    def _nota(cls, v: str | None) -> str | None:
        pulita = " ".join(v.split()) if v else ""
        if any(unicodedata.category(c) in ("Cc", "Cs") for c in pulita):
            raise ValueError("nota non ammessa")
        return pulita or None


class AgeEsito(BaseModel):
    """`repeated`: l'invio era gia arrivato, niente di nuovo. `visit`: la visita com'e adesso."""

    event_id: uuid.UUID
    repeated: bool
    visit: visite.VisMiaDettaglio


# --- SQL -------------------------------------------------------------------------------------------------------------

_AGENDA = text(
    visite._BASE + "WHERE v.tenant_id = :t AND v.site_id = :s AND v.lifecycle_state = 'confermata' "
    "AND g.agreed_start >= :da AND g.agreed_start < :a "
    "AND v.current_schedule_revision_id IN (SELECT a.visit_schedule_revision_id FROM visit_role_assignment a "
    "WHERE a.tenant_id = :t AND a.operator_id = :op) "
    "AND EXISTS (SELECT 1 FROM patient_site_access x WHERE x.tenant_id = v.tenant_id AND x.site_id = v.site_id "
    "AND x.patient_id = q.patient_id AND x.revoked_at IS NULL) "
    "ORDER BY g.agreed_start, v.id LIMIT :lim"
)
_LUOGHI = text(
    "SELECT v.id, n.street || ' ' || n.civic, n.city FROM visit v "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "JOIN visit_address_snapshot n ON n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id "
    "WHERE v.tenant_id = :t AND v.id = ANY(:ids)"
)
_CORRENTE = text(
    "SELECT v.site_id, v.version, v.lifecycle_state, v.current_schedule_revision_id, b.planned_departure, b.planned_return, "
    "COALESCE((SELECT y.state FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active), 'da_eseguire'), "
    "(SELECT GREATEST(y.arrived_at, y.started_at) FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active) "
    "FROM visit v JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "AND a.operator_id = :op JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE v.tenant_id = :t AND v.id = :v LIMIT 1"
)
_SQUADRA = text(
    "SELECT a.operator_id FROM visit v JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id "
    "AND a.visit_schedule_revision_id = v.current_schedule_revision_id WHERE v.tenant_id = :t AND v.id = :v ORDER BY a.operator_id"
)
_PER_CLIENTE = text(
    "SELECT id, visit_id, event_type, actor_account_id, reason_code, note FROM visit_execution_event "
    "WHERE tenant_id = :t AND client_event_id = :cid"
)
# una visita aperta e dimenticata da tempo non ferma il lavoro di oggi
_ALTRA_APERTA = text(
    "SELECT EXISTS (SELECT 1 FROM visit_execution y JOIN visit v ON v.tenant_id = y.tenant_id AND v.id = y.visit_id "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE y.tenant_id = :t AND y.active AND y.closed_at IS NULL AND y.visit_id <> :v AND a.operator_id = ANY(:ops) "
    "AND b.planned_return > :soglia)"
)
_REGISTRA = text(
    "INSERT INTO visit_execution_event (id, tenant_id, site_id, visit_id, visit_schedule_revision_id, actor_account_id, operator_id, "
    "event_type, occurred_at, received_at, client_event_id, reason_code, note) "
    "VALUES (:id, :t, :s, :v, :rev, :by, :op, :tipo, :ora, :ora, :cid, :motivo, :nota)"
)
_OUTBOX = text(
    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload, ambito) "
    "VALUES (:t, :tipo, :agg, CAST(:payload AS jsonb), :ambito)"
)


class ServizioAgenda:
    def __init__(self, servizio: visite.ServizioVisite) -> None:
        self.visite = servizio
        self.registro, self.orologio = servizio.registro, servizio.orologio

    async def agenda(self, sessione: Sessione, da: date, a: date) -> AgeAgenda:
        async with self.visite.scrittura(sessione, A_AGENDA) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione)
            adesso = self.orologio()
            sedi = sorted(permessi.sedi_abilitate(attore, visite.CH_AGENDA), key=str)
            if not sedi:
                raise account.NonConsentito("permesso_negato", None, attore.site_ids, visite.CH_AGENDA)
            if not 0 <= (a - da).days < GIORNI_MASSIMI:
                raise account.RichiestaNonValida(visite.M_FINESTRA, None, set(sedi), visite.CH_AGENDA, "to")
            voci: list[AgeVisita] = []
            for s in sedi:
                nome, fuso = (await conn.execute(visite._SEDE, {"t": attore.tenant_id, "s": s})).one()
                z = ZoneInfo(fuso)
                oggi = adesso.astimezone(z).date()
                # un giorno di tolleranza: l'orologio del telefono e un'altra sede possono stare gia su un altro giorno
                if da < oggi - timedelta(days=GIORNI_INDIETRO + 1) or a > oggi + timedelta(
                    days=GIORNI_AVANTI + 1
                ):
                    raise account.RichiestaNonValida(visite.M_FINESTRA, None, {s}, visite.CH_AGENDA, "from")
                if op is not None:
                    voci += await self._di_sede(conn, attore, op, s, nome, z, (da, a), adesso)
            voci.sort(key=lambda v: (v.agreed_start, v.id.int))
            return AgeAgenda(items=voci[:VOCI_MASSIME], truncated=len(voci) > VOCI_MASSIME, as_of=adesso)

    @staticmethod
    async def _di_sede(
        conn: AsyncConnection,
        attore: identita.Attore,
        op: uuid.UUID,
        s: uuid.UUID,
        nome: str,
        z: ZoneInfo,
        giorni: tuple[date, date],
        adesso: datetime,
    ) -> list[AgeVisita]:
        t = attore.tenant_id
        inizio, fine = visite.confini(*giorni, z)
        valori = {
            "t": t, "s": s, "op": op, "da": inizio, "a": fine, "ora": adesso, "lim": VOCI_MASSIME + 1,
            "paz": permessi.consentito(attore, visite.CH_PAZIENTE, s),
        }  # fmt: skip
        righe = [visite._riga(r) for r in await conn.execute(_AGENDA, valori)]
        luoghi = {r[0]: (r[1], r[2]) for r in await conn.execute(_LUOGHI, {"t": t, "ids": [r.id for r in righe]})}  # fmt: skip
        comuni = set(AgeVisita.model_fields) & set(visite.VisRiga.model_fields)
        return [
            AgeVisita(
                site_id=s,
                site_name=nome,
                timezone=z.key,
                service_date=r.agreed_start.astimezone(z).date(),
                address=luoghi[r.id][0],
                city=luoghi[r.id][1],
                **r.model_dump(include=comuni),
            )
            for r in righe
        ]

    async def registra(self, sessione: Sessione, visita: uuid.UUID, dati: AgeEvento) -> AgeEsito:
        async with self.visite.scrittura(sessione, A_REGISTRA) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione, esecuzione.CH_ESECUZIONE)
            t = attore.tenant_id
            # stessi controlli della lettura: chi non vede la visita riceve lo stesso 404
            vista = await self.visite.leggi_mia(conn, attore, op, visita)
            assert op is not None  # noqa: S101 (altrimenti 404)
            s = vista.site_id
            ch = esecuzione.CH_ESECUZIONE
            if not permessi.consentito(attore, ch, s):
                raise account.NonConsentito("permesso_negato", visita, {s}, ch)
            self._motivo(dati, visita, s)
            # in fila: prima chi condivide un operatore, poi la visita
            squadra = (await conn.execute(_SQUADRA, {"t": t, "v": visita})).scalars().all()
            for o in squadra:
                await conn.execute(_BLOCCA, {"chiave": f"esecuzione:{t}:{o}"})
            await percorso.blocca_visite(conn, t, [visita])
            gia = (await conn.execute(_PER_CLIENTE, {"t": t, "cid": dati.client_event_id})).one_or_none()
            if gia is not None:
                if tuple(gia)[1:] != (visita, dati.action, attore.account_id, dati.reason, dati.note):
                    raise EventoDuplicato(M_DUPLICATO, visita, {s}, ch)
                return AgeEsito(event_id=gia[0], repeated=True, visit=await self.visite.leggi_mia(conn, attore, op, visita))  # fmt: skip
            v = (await conn.execute(_CORRENTE, {"t": t, "v": visita, "op": op})).one_or_none()
            # cominciata: persone, mezzo e orario sono fermi (0059); se cambia versione e solo il resto del giro
            if v is None or (v[6] == "da_eseguire" and v[1] != dati.observed_version):
                raise VisitaCambiata(M_CAMBIATA, visita, {s}, ch)
            ora, stato = self.orologio(), v[6]
            nuovo = esecuzione.TRANSIZIONI.get((stato, dati.action))
            if v[2] != "confermata" or nuovo is None:
                raise AzioneNonAmmessa(M_NON_AMMESSA, visita, {s}, ch)
            if ora < v[4]:
                raise GiroNonPartito(M_NON_PARTITO, visita, {s}, ch)
            if esecuzione.scaduta(stato, ora, v[5]):
                raise RegistrazioneScaduta(M_SCADUTA, visita, {s}, ch)
            if dati.action in ("arrivo", "inizio"):
                soglia = ora - esecuzione.SCADENZA_APERTURA
                altra = {"t": t, "v": visita, "ops": list(squadra), "soglia": soglia}
                if (await conn.execute(_ALTRA_APERTA, altra)).scalar_one():
                    raise AltraVisitaAperta(M_ALTRA_APERTA, visita, {s}, ch)
            if v[7] is not None:
                ora = max(ora, v[7])  # l'orologio del server puo tornare indietro di poco: l'ordine resta
            evento = uuid.uuid4()
            riga = {
                "id": evento, "t": t, "s": s, "v": visita, "rev": v[3], "by": attore.account_id, "op": op, "tipo": dati.action,
                "ora": ora, "cid": dati.client_event_id, "motivo": dati.reason, "nota": dati.note,
            }  # fmt: skip
            try:
                await conn.execute(_REGISTRA, riga)
            except IntegrityError as exc:  # lo stesso id usato insieme per un'altra visita
                if getattr(exc.orig, "sqlstate", None) != "23505":
                    raise
                raise EventoDuplicato(M_DUPLICATO, visita, {s}, ch) from exc
            await storico.registra(
                conn,
                tenant_id=t,
                site_id=s,
                aggregate_type="visita",
                aggregate_id=visita,
                event_type=esecuzione.EVENTI_STORICO[dati.action],
                actor_account_id=attore.account_id,
                before={"stato": stato},
                after={"stato": nuovo},
                reason_code=dati.reason,
            )
            await conn.execute(
                _OUTBOX,
                {"t": t, "tipo": OUTBOX, "agg": visita, "ambito": f"site:{s}",
                 "payload": json.dumps({"visit_id": str(visita), "execution_state": nuovo})},
            )  # fmt: skip
            traccia = account.evento_audit(
                attore, A_REGISTRA, "consentito", visita, [s], "", oggetto=ch, tipo="visita"
            )
            if traccia is not None:
                await self.registro.registra(traccia, conn)
            return AgeEsito(
                event_id=evento, repeated=False, visit=await self.visite.leggi_mia(conn, attore, op, visita)
            )

    @staticmethod
    def _motivo(dati: AgeEvento, visita: uuid.UUID, s: uuid.UUID) -> None:
        ammessi = esecuzione.MOTIVI_PER_AZIONE.get(dati.action, ())
        ch = esecuzione.CH_ESECUZIONE
        if (dati.reason in ammessi) if ammessi else (dati.reason is None and dati.note is None):
            if dati.action == "interruzione" and dati.reason == "altro" and dati.note is None:
                raise account.RichiestaNonValida(M_NOTA, visita, {s}, ch, "note")
            return
        raise account.RichiestaNonValida(M_MOTIVO, visita, {s}, ch, "reason")
