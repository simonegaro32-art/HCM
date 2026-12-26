"""Agenda dell'operatore ed esecuzione della visita dall'app (W-HUB-031, W-APP-001/002/003, W-OPS-005/006, W-HUB-023, W-SCH-003;
CA-HUB-031-01, CA-APP-002-01, CA-APP-003-01, CA-OPS-005-01, CA-OPS-006-01; PER-033, PER-034, PER-021; HCM-08 `M/agenda`,
`M/visits/{id}/events`; DEC-145, DEC-146, DEC-147; DoR M08 §4).

- `GET M/agenda`: le visite confermate assegnate a chi chiede, nella revisione di adesso: una visita appena confermata c'e subito,
  senza nessuna pubblicazione. Giorni locali della sede della visita. Solo sedi in cui la chiave e consentita, solo pazienti a
  cui quella sede ha ancora accesso. Sola lettura: da qui nessun orario cambia.
- `POST M/visits/{id}/events`: arrivo, inizio, fine, interruzione, non eseguita. Vale per la visita, quindi per tutta la squadra
  (DEC-84); l'evento dice chi l'ha registrato. L'ora e quella del server. Idempotente per `client_event_id`.
- La stessa registrazione fatta senza rete arriva da `sincronizzazione.py`, con l'istante in cui e avvenuta (`Accaduto`): stesse
  regole, valutate a quell'istante.
- La prima volta che una visita arriva a un operatore se ne ricorda l'impronta: se poi cambia, `modified` finche non si apre il
  dettaglio (`POST M/visits/{id}/detail-opened`).
- Storico, audit e avviso all'hub nascono nella stessa transazione, senza la nota.
- Una squadra segue una visita alla volta: con un'altra aperta nello stesso periodo l'arrivo si rifiuta.

Nessun conteggio e nessuna misura di chi lavora (REQ-APP-012).
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import asyncio
import json
import unicodedata
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    ambito,
    conferma,
    esecuzione,
    identita,
    passaggi,
    percorso,
    permessi,
    previsioni_job,
    storico,
    visite,
)
from hcm_backend.realtime import Sessione
from hcm_backend.turni import _BLOCCA

A_AGENDA = "visite.mia_agenda"
A_REGISTRA = "visite.esecuzione_registra"
A_APERTA = "visite.dettaglio_aperto"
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
M_NON_ESEGUIBILE = "assegnazione_non_eseguibile"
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


class AssegnazioneNonEseguibile(account.ConflittoRisorsa):
    voce = (M_NON_ESEGUIBILE, "L'ufficio deve ancora avvisare chi aveva questa visita prima")


# --- Modelli ---------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Accaduto:
    """Registrazione arrivata dal telefono dopo il fatto. `ora`: quando e avvenuta, gia riportata all'ora del server."""

    ora: datetime
    dispositivo: uuid.UUID
    accordo: int | None  # la revisione dell'accordo che l'operatore aveva davanti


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
    assignment_execution_state: passaggi.StatoAssegnazione
    revision: str
    modified: bool
    version: int


class AgeAperto(BaseModel):
    model_config = ConfigDict(extra="forbid")

    revision: str = Field(pattern="^[0-9a-f]{64}$", description="`revision` del dettaglio mostrato")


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
    "(SELECT GREATEST(y.arrived_at, y.started_at, y.reopened_at) FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active), "
    "(SELECT g.revision_no FROM visit_agreement_revision g WHERE g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id), "
    "(SELECT y.reopened_at FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active), "
    f"{passaggi.STATO_SQL} "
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
# una visita aperta e dimenticata da tempo non ferma il lavoro di oggi; nemmeno quella che lo stesso telefono ha chiuso senza rete
# e che l'ufficio deve ancora controllare
_ALTRA_APERTA = text(
    "SELECT EXISTS (SELECT 1 FROM visit_execution y JOIN visit v ON v.tenant_id = y.tenant_id AND v.id = y.visit_id "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "WHERE y.tenant_id = :t AND y.active AND y.closed_at IS NULL AND y.visit_id <> :v AND a.operator_id = ANY(:ops) "
    "AND b.planned_return > :soglia AND y.arrived_at <= :ora "
    "AND NOT EXISTS (SELECT 1 FROM sync_conflict k WHERE k.tenant_id = y.tenant_id AND k.visit_id = y.visit_id "
    "AND k.actor_account_id = :by AND k.event_type IN ('fine', 'interruzione', 'non_eseguita') "
    "AND k.resolution IS DISTINCT FROM 'non_valida'))"
)
_REGISTRA = text(
    "INSERT INTO visit_execution_event (id, tenant_id, site_id, visit_id, visit_schedule_revision_id, actor_account_id, operator_id, "
    "event_type, occurred_at, received_at, client_event_id, reason_code, note, device_id) "
    "VALUES (:id, :t, :s, :v, :rev, :by, :op, :tipo, :ora, :ricevuta, :cid, :motivo, :nota, :dispositivo)"
)
# in fila con una modifica in corso: se la visita sta passando ad altri si rilegge, altrimenti chi modifica sa che e gia consegnata
_FERME = text(
    "SELECT id FROM visit WHERE tenant_id = :t AND id = ANY(CAST(:visite AS uuid[])) ORDER BY id FOR SHARE"
)
_CONSEGNA = text(
    "INSERT INTO visit_known_content (tenant_id, site_id, visit_id, operator_id, content_hash, delivered_at) "
    "SELECT :t, :s, x.v, :op, x.h, :ora FROM unnest(CAST(:visite AS uuid[]), CAST(:impronte AS text[])) AS x(v, h) "
    "ON CONFLICT (tenant_id, visit_id, operator_id) DO NOTHING"
)
_APERTA = text(
    "INSERT INTO visit_known_content (tenant_id, site_id, visit_id, operator_id, content_hash, delivered_at, opened_at) "
    "VALUES (:t, :s, :v, :op, :h, :ora, :ora) ON CONFLICT (tenant_id, visit_id, operator_id) "
    "DO UPDATE SET content_hash = EXCLUDED.content_hash, opened_at = EXCLUDED.opened_at"
)
_OUTBOX = text(
    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload, ambito) "
    "VALUES (:t, :tipo, :agg, CAST(:payload AS jsonb), :ambito)"
)


Pubblica = Callable[[uuid.UUID, uuid.UUID], None]


class ServizioAgenda:
    def __init__(self, servizio: visite.ServizioVisite, pubblica: Pubblica | None = None) -> None:
        """`pubblica`: manda al worker il ricalcolo degli orari previsti (id = id dell'evento), a transazione conclusa."""
        self.visite, self._pubblica = servizio, pubblica
        self._invii: set[asyncio.Task[None]] = set()
        self.registro, self.orologio = servizio.registro, servizio.orologio

    async def agenda(
        self, sessione: Sessione, da: date, a: date, conserva: bool = False, noto: datetime | None = None
    ) -> AgeAgenda:
        """`conserva`: il telefono salva questa risposta. `noto`: `as_of` dell'ultima che ha salvato (`passaggi.ricevuta`).
        Blocca visite e passaggi, e chi modifica non segue un ordine solo: in caso di stallo si ripete."""
        try:
            return await ambito.ripeti_su_stallo(lambda: self._agenda(sessione, da, a, conserva, noto))
        except ambito.ConflittoConcorrente as exc:
            raise conferma.ConflittoConcorrente(
                "conflitto_concorrente", None, set(), visite.CH_AGENDA
            ) from exc

    async def _agenda(
        self, sessione: Sessione, da: date, a: date, conserva: bool, noto: datetime | None
    ) -> AgeAgenda:
        async with self.visite.scrittura(sessione, A_AGENDA) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione)
            adesso = self.orologio()
            sedi = sorted(permessi.sedi_abilitate(attore, visite.CH_AGENDA), key=str)
            if not sedi:
                raise account.NonConsentito("permesso_negato", None, attore.site_ids, visite.CH_AGENDA)
            if not 0 <= (a - da).days < GIORNI_MASSIMI:
                raise account.RichiestaNonValida(visite.M_FINESTRA, None, set(sedi), visite.CH_AGENDA, "to")
            voci: list[AgeVisita] = []
            if conserva and op is not None:
                if noto is not None and noto <= adesso:
                    dispositivo = identita.id_sessione(sessione)
                    await passaggi.ricevuta(
                        conn, attore.tenant_id, op, attore.account_id, dispositivo, noto, adesso
                    )
                periodo = visite.confini(da, a, ZoneInfo("UTC"))
                await passaggi.manda_passaggi(conn, attore.tenant_id, op, *periodo, adesso)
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
            if conserva and op is not None:
                impronte = {v.id: v.revision for v in voci}
                await passaggi.mandate(conn, attore.tenant_id, op, impronte, adesso)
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
        bloccate: set[uuid.UUID] = set()
        while True:
            righe = [visite._riga(r) for r in await conn.execute(_AGENDA, valori)]
            viste = {
                r[0]: (r[2], r[3])
                for r in await conn.execute(
                    visite._IMPRONTE, {"t": t, "op": op, "ids": [r.id for r in righe]}
                )
            }
            nuove = sorted((v for v, (_, nota) in viste.items() if nota is None), key=str)
            if bloccate.issuperset(nuove):
                break
            await conn.execute(_FERME, {"t": t, "visite": nuove})
            bloccate.update(nuove)
        luoghi = {r[0]: (r[1], r[2]) for r in await conn.execute(_LUOGHI, {"t": t, "ids": [r.id for r in righe]})}  # fmt: skip
        if nuove:
            consegna = {"t": t, "s": s, "op": op, "ora": adesso, "visite": nuove}
            await conn.execute(_CONSEGNA, {**consegna, "impronte": [viste[v][0] for v in nuove]})
        comuni = set(AgeVisita.model_fields) & set(visite.VisRiga.model_fields)
        return [
            AgeVisita(
                site_id=s,
                site_name=nome,
                timezone=z.key,
                service_date=r.agreed_start.astimezone(z).date(),
                address=luoghi[r.id][0],
                city=luoghi[r.id][1],
                revision=viste[r.id][0],
                modified=viste[r.id][1] not in (None, viste[r.id][0]),
                **r.model_dump(include=comuni),
            )
            for r in righe
        ]

    async def aperta(self, sessione: Sessione, visita: uuid.UUID, dati: AgeAperto) -> None:
        """L'operatore ha aperto il dettaglio: la visita non e piu «modificata». Se nel frattempo e cambiata ancora, 409."""
        async with self.visite.scrittura(sessione, A_APERTA) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione)
            vista = await self.visite.leggi_mia(conn, attore, op, visita)
            if vista.revision != dati.revision:
                raise VisitaCambiata(M_CAMBIATA, visita, {vista.site_id}, visite.CH_AGENDA)
            await conn.execute(
                _APERTA,
                {"t": attore.tenant_id, "s": vista.site_id, "v": visita, "op": op, "h": dati.revision, "ora": self.orologio()},
            )  # fmt: skip

    def ricalcola(self, tenant: uuid.UUID, eventi: Sequence[uuid.UUID]) -> None:
        """Dopo il commit, senza far aspettare chi registra: se il broker non risponde ci pensa il tick."""
        if self._pubblica is None:
            return
        for e in eventi:
            invio = asyncio.create_task(asyncio.to_thread(self._pubblica, tenant, e))
            self._invii.add(invio)
            invio.add_done_callback(self._invii.discard)

    async def registra(self, sessione: Sessione, visita: uuid.UUID, dati: AgeEvento) -> AgeEsito:
        async with self.visite.scrittura(sessione, A_REGISTRA) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione, esecuzione.CH_ESECUZIONE)
            evento, ripetuta = await self.applica(conn, attore, op, visita, dati)
            vista = await self.visite.leggi_mia(conn, attore, op, visita)
        if not ripetuta:
            self.ricalcola(attore.tenant_id, [evento])
        return AgeEsito(event_id=evento, repeated=ripetuta, visit=vista)

    async def applica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        op: uuid.UUID | None,
        visita: uuid.UUID,
        dati: AgeEvento,
        accaduto: Accaduto | None = None,
    ) -> tuple[uuid.UUID, bool]:
        """Registra l'azione nella transazione del chiamante: id dell'evento e se era gia arrivato."""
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
            return gia[0], True
        v = (await conn.execute(_CORRENTE, {"t": t, "v": visita, "op": op})).one_or_none()
        # cominciata: persone, mezzo e orario sono fermi (0059); se cambia versione e solo il resto del giro
        # senza rete basta che l'accordo col paziente sia lo stesso: il giro intorno puo essere stato riscritto
        if v is None or (
            v[6] == "da_eseguire"
            and v[1] != dati.observed_version
            and (accaduto is None or accaduto.accordo != v[8])
        ):
            raise VisitaCambiata(M_CAMBIATA, visita, {s}, ch)
        ricevuta = self.orologio()
        ora, stato = accaduto.ora if accaduto else ricevuta, v[6]
        nuovo = esecuzione.TRANSIZIONI.get((stato, dati.action))
        if v[2] != "confermata" or nuovo is None:
            raise AzioneNonAmmessa(M_NON_AMMESSA, visita, {s}, ch)
        if v[9] is not None and accaduto is not None and ora < v[9]:
            # una fine registrata prima che l'ufficio riaprisse la visita: non la richiude
            raise AzioneNonAmmessa(M_NON_AMMESSA, visita, {s}, ch)
        if stato == "da_eseguire" and v[10] is not None:
            raise AssegnazioneNonEseguibile(M_NON_ESEGUIBILE, visita, {s}, ch)
        if ora < v[4]:
            raise GiroNonPartito(M_NON_PARTITO, visita, {s}, ch)
        if esecuzione.scaduta(stato, ora, v[5]):
            raise RegistrazioneScaduta(M_SCADUTA, visita, {s}, ch)
        if dati.action in ("arrivo", "inizio"):
            soglia = ora - esecuzione.SCADENZA_APERTURA
            altra = {
                "t": t,
                "v": visita,
                "ops": list(squadra),
                "soglia": soglia,
                "ora": ora,
                "by": attore.account_id,
            }
            if (await conn.execute(_ALTRA_APERTA, altra)).scalar_one():
                raise AltraVisitaAperta(M_ALTRA_APERTA, visita, {s}, ch)
        if v[7] is not None:
            ora = max(ora, v[7])  # l'orologio del server puo tornare indietro di poco: l'ordine resta
        evento = uuid.uuid4()
        riga = {
            "id": evento, "t": t, "s": s, "v": visita, "rev": v[3], "by": attore.account_id, "op": op, "tipo": dati.action,
            "ora": ora, "ricevuta": max(ora, ricevuta), "cid": dati.client_event_id, "motivo": dati.reason, "nota": dati.note,
            "dispositivo": accaduto.dispositivo if accaduto else None,
        }  # fmt: skip
        try:
            await conn.execute(_REGISTRA, riga)
        except IntegrityError as exc:  # lo stesso id usato insieme per un'altra visita
            if getattr(exc.orig, "sqlstate", None) != "23505":
                raise
            raise EventoDuplicato(M_DUPLICATO, visita, {s}, ch) from exc
        await previsioni_job.accoda(conn, t, s, evento)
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
        return evento, False

    @staticmethod
    def _motivo(dati: AgeEvento, visita: uuid.UUID, s: uuid.UUID | None) -> None:
        sedi = {s} if s else set()
        ammessi = esecuzione.MOTIVI_PER_AZIONE.get(dati.action, ())
        ch = esecuzione.CH_ESECUZIONE
        if (dati.reason in ammessi) if ammessi else (dati.reason is None and dati.note is None):
            if dati.action == "interruzione" and dati.reason == "altro" and dati.note is None:
                raise account.RichiestaNonValida(M_NOTA, visita, sedi, ch, "note")
            return
        raise account.RichiestaNonValida(M_MOTIVO, visita, sedi, ch, "reason")
