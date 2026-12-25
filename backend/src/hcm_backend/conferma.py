"""Conferma atomica di una proposta di pianificazione (W-HUB-006, W-HUB-011, W-HUB-028, W-LIF-002, W-VIS-003,
W-LIF-001; REQ-HUB-006/011/028; CA-HUB-006; PER-024; MAT-027, MAT-028; SC-03-08, SC-03-11; DEC-95, DEC-96, DEC-98;
DoR M06 §7.4; issue #141).

`POST S/planning/proposals/{id}/confirm`. FUORI dalla transazione: Operatore 403 (guardia di sede), PER-024 sulla sede,
`Idempotency-Key` (428), `If-Match` = digest della proposta (428, 412), forma del corpo e della verifica col paziente
per OGNI occorrenza selezionata (mancante: 422 `verifica_paziente_mancante`; esito diverso da `accettato`: 422
`verifica_paziente_negativa`; istante oltre 5 minuti nel futuro o 72 ore nel passato: 422
`verifica_paziente_fuori_finestra`, controllato sull'ora del DATABASE, la stessa del trigger).

Poi, con `ambito.ripeti_su_stallo` (5 tentativi su 40P01) e UNA transazione per tentativo, `lock_timeout` 5 s:
1. ricevuta (`proposal_acceptance`, per azienda, account e chiave): stessa impronta = stato corrente con
   `Idempotent-Replayed`; impronta diversa = 409 `chiave_riutilizzata`;
2. proposta `FOR UPDATE` (404 uniforme fra sedi e aziende; digest diverso 412; `confermata` 409
   `proposta_gia_confermata`; scaduta (15 minuti) o superata 409 `proposta_superata`); la ricevuta si ricontrolla
   dopo il lock (due invii con la stessa chiave si serializzano qui);
3. lock consultivi di ambito (azienda, sede, giorno locale) dei giorni toccati dai blocchi e dei giorni osservati,
   in ordine stabile e UNA sola serie (`ambito.chiavi_ambito`): lo stesso helper di `occupazioni.conferma`. La
   revisione di calendario si crea DOPO questi lock (il suo lock per sede segue sempre quelli di ambito);
4. contatori di ambito: se uno e cambiato dalla ricerca, `revalidated: true`. La rivalidazione COMPLETA col
   validatore indipendente (`validatore.verifica`: ricalcola griglia, viaggi, turni, squadra, conducente, mezzo e
   blocchi) gira SEMPRE sotto lock, sui dati riletti: una violazione rifiuta TUTTO (409 `proposta_non_valida` con
   `{occurrence_id, code}`), nessuna conferma parziale per violazione;
5. scritture complete, nell'ordine di `tests/visite_ambiente.py::Mondo.conferma`: revisione di calendario,
   blocco e membri, visita (il trigger porta occorrenza e richiesta allo stato derivato: qui non si scrive), snapshot
   del domicilio (copia lato database, `source_address_id` sempre valorizzato), verifica col paziente, accordo,
   revisione della visita, fermate, tratte, assegnazioni, occupazioni (`occupazioni.conferma`, con origine e blocco),
   contatori di ambito (+1), proposta `confermata`, ricevuta, storico (visita, richiesta), audit e outbox.

Esiti d'errore: mai 500. 23505 sull'indice di `visit` = 409 `occorrenza_gia_confermata`; 40P01 esaurito o 55P03
(`lock_timeout`) = 409 `conflitto_concorrente`; ogni altro errore del database = 409 `conflitto_concorrente` (si
registra solo classe e nome del vincolo, MAI `message_detail`, che potrebbe contenere valori).

Conferma parziale (DEC-98 p.5): tutto o niente SULLA SELEZIONE, con i codici per occorrenza; le occorrenze non
selezionate restano da pianificare (SC-03-08) e la proposta, usata, non si riusa: serve una nuova ricerca. La
proposta confermata non e una conferma finche non e scritta nella stessa transazione (W-LIF-001).

Urgenze (W-URG-002; MAT-020; DEC-132): una proposta urgente che ritarda visite gia confermate si conferma solo con una
verifica accettata per OGNUNA di quelle visite (`affected_visit_verifications`), raccolta dopo l'ultima verifica di quella
visita e dopo la prima proposta con quell'orario. Mancante: 422 `verifica_paziente_mancante`; non accettata: 422 `verifica_paziente_negativa`; di troppo: 422
`selezione_non_valida`. Resta una sola transazione: o l'urgenza con tutti i ritardi approvati, o niente. L'orario concordato
delle visite ritardate non cambia; cambia quello previsto nel giro. Storico: `visita.ritardo_approvato`.

Dati personali: l'indirizzo passa dal database allo snapshot senza transitare dal Python; storico, audit, outbox,
errori e log contengono soli codici e UUID.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL con frammenti costanti)
from __future__ import annotations

import hashlib
import json
import math
import re
import uuid
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import Date, bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.exc import DBAPIError, IntegrityError, OperationalError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    ambito,
    cambio_mezzo,
    caricamento,
    contesto,
    identita,
    occupazioni,
    osservabilita,
    percorso,
    permessi,
    pianificazione,
    richieste,
    rivalutazione,
    sedi,
    slot,
    storico,
    validatore,
    viaggi,
)

CH_CONFERMA = "operativo.piano.confermare"  # PER-024 (D `A*`, A `C`, O `-`)
A_CONFERMA = "pianificazione.conferma"
M_PROPOSTA = pianificazione.M_PROPOSTA
LOCK_TIMEOUT = "5s"
_DIGEST = re.compile(r'^(?:W/)?"?([0-9a-f]{64})"?$')
_IDS = ARRAY(PGUUID(as_uuid=True))


def digest_da_if_match(valore: str | None) -> str:
    """`If-Match: "<digest>"` (SHA-256 in esadecimale). Assente o illeggibile: 428; `*` non ammesso."""
    m = _DIGEST.fullmatch((valore or "").strip())
    if not m:
        raise account.PrecondizioneRichiesta
    return m.group(1)


# --- Errori ----------------------------------------------------------------------------------------------------------


class _Conflitto(account.ErroreAccount):
    status = 409


class PropostaGiaConfermata(_Conflitto):
    voce = ("proposta_gia_confermata", "La proposta e gia stata confermata")


class PropostaSuperata(_Conflitto):
    voce = ("proposta_superata", "La proposta e scaduta o superata")


class OccorrenzaGiaConfermata(_Conflitto):
    voce = ("occorrenza_gia_confermata", "Un'occorrenza selezionata e gia confermata")


class ConflittoConcorrente(_Conflitto):
    voce = ("conflitto_concorrente", "Conflitto con una conferma concorrente: riprovare")


class PropostaNonValida(_Conflitto):
    """409: la rivalidazione sotto lock ha trovato violazioni. `violazioni` = [{occurrence_id, code}]."""

    voce = ("proposta_non_valida", "La proposta non e piu valida")

    def __init__(
        self,
        violazioni: list[validatore.Violazione],
        sedi_: set[uuid.UUID],
        revalidated: bool,
    ) -> None:
        super().__init__("proposta_non_valida", None, sedi_, CH_CONFERMA)
        self.extra_risposta: dict[str, Any] = {
            "violations": [{"occurrence_id": str(v.occorrenza), "code": v.codice} for v in violazioni][:100],
            "revalidated": revalidated,
        }


class ServizioNonDisponibile(account.ErroreAccount):
    """503: database o infrastruttura non raggiungibili (stesso schema `servizio_non_disponibile` delle altre rotte)."""

    status = 503


class _Verifica422(account.RichiestaNonValida):
    def __init__(self, sede: uuid.UUID, campo: str = "patient_verifications") -> None:
        super().__init__(self.voce[0] if self.voce else "", None, {sede}, CH_CONFERMA, campo)


class VerificaPazienteMancante(_Verifica422):
    voce = ("verifica_paziente_mancante", "Manca la verifica col paziente per un'occorrenza")


class VerificaPazienteNegativa(_Verifica422):
    voce = ("verifica_paziente_negativa", "La verifica col paziente non e stata accettata")


class VerificaPazienteFuoriFinestra(_Verifica422):
    voce = ("verifica_paziente_fuori_finestra", "L'istante dichiarato e fuori dalla finestra ammessa")


class OccorrenzaNonPianificabile(_Conflitto):
    voce = ("occorrenza_non_pianificabile", "Un'occorrenza selezionata non e pianificabile")


class SelezioneNonValida(_Verifica422):
    voce = ("selezione_non_valida", "La selezione non corrisponde alla proposta")


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------


class ConfVerifica(BaseModel):
    """Verifica col paziente per UNA occorrenza (D27, DEC-95): canale, esito e istante dichiarato; niente testo."""

    model_config = ConfigDict(extra="forbid")
    occurrence_id: uuid.UUID
    channel: Literal["telefono", "di_persona", "altro"]
    outcome: Literal["accettato", "rifiutato", "non_raggiunto"]
    declared_at: datetime


class ConfVerificaRitardo(BaseModel):
    """Verifica col paziente di UNA visita gia confermata che un'urgenza ritarda: ha sentito il nuovo orario previsto."""

    model_config = ConfigDict(extra="forbid")
    visit_id: uuid.UUID
    channel: Literal["telefono", "di_persona", "altro"]
    outcome: Literal["accettato", "rifiutato", "non_raggiunto"]
    declared_at: datetime


class ConfRichiesta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    selected_occurrence_ids: list[uuid.UUID] = Field(min_length=1, max_length=400)
    patient_verifications: list[ConfVerifica] = Field(max_length=400)
    # solo per una proposta urgente: una per ogni voce di `urgent_impacts`
    affected_visit_verifications: list[ConfVerificaRitardo] = Field(default_factory=list, max_length=20)


class ConfVisita(BaseModel):
    occurrence_id: uuid.UUID
    visit_id: uuid.UUID


class ConfEsito(BaseModel):
    proposal_id: uuid.UUID
    schedule_revision_id: uuid.UUID
    revision_no: int
    revalidated: bool
    visits: list[ConfVisita]
    # la visita e entrata in un giro gia partito: la squadra va avvisata a voce
    route_in_progress: bool = False


class ConfViolazione(BaseModel):
    occurrence_id: uuid.UUID
    code: str


class ConfProblema(BaseModel):
    """Corpo dei 409 della conferma: `violations` solo per `proposta_non_valida`."""

    type: str
    title: str
    status: int
    code: str
    correlation_id: str
    violations: list[ConfViolazione] | None = None
    revalidated: bool | None = None


# --- SQL ---------------------------------------------------------------------------------------------------------

_ORA_DB = text("SELECT clock_timestamp()")
_RICEVUTA = text(
    "SELECT body_hash, proposal_id, committed_schedule_revision_id, revalidated FROM proposal_acceptance "
    "WHERE tenant_id = :t AND account_id = :a AND idempotency_key = :k"
)
_STATO_PROPOSTA = text(
    f"SELECT {pianificazione._STATO} FROM planning_proposal p WHERE p.tenant_id = :t AND p.site_id = :s AND p.id = :i"
)
_PROPOSTA = text(
    "SELECT id, digest, state, expires_at, kind FROM planning_proposal WHERE tenant_id = :t AND site_id = :s AND id = :i "
    "FOR UPDATE"
)
_CAMBI = text(
    "SELECT c.id, c.occurrence_id, c.proposed_start, c.duration_s, c.vehicle_id, c.planned_departure, c.planned_return, "
    "array_remove(ARRAY[c.joined_block_id, c.second_joined_block_id], NULL) "
    "FROM proposal_change c WHERE c.tenant_id = :t AND c.site_id = :s AND c.proposal_id = :p ORDER BY c.occurrence_id"
)
_ASSEGNAZIONI = text(
    "SELECT change_id, occurrence_role_slot_id, operator_id, member_role FROM proposal_change_assignment "
    "WHERE tenant_id = :t AND change_id = ANY(:ids) ORDER BY change_id, occurrence_role_slot_id"
).bindparams(bindparam("ids", type_=_IDS))
_OSSERVATI = text(
    "SELECT service_date, observed_change_counter FROM proposal_scope WHERE tenant_id = :t AND site_id = :s "
    "AND proposal_id = :p"
)
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_SCOPE_RIGA = text(
    "INSERT INTO planning_scope_revision (tenant_id, site_id, service_date) VALUES (:t, :s, :g) "
    "ON CONFLICT (tenant_id, site_id, service_date) DO NOTHING"
)
_CONTATORI = text(
    "SELECT service_date, change_counter FROM planning_scope_revision WHERE tenant_id = :t AND site_id = :s "
    "AND service_date = ANY(:g)"
).bindparams(bindparam("g", type_=ARRAY(Date())))
_INCREMENTA = text(
    "UPDATE planning_scope_revision SET change_counter = change_counter + 1 WHERE tenant_id = :t AND site_id = :s "
    "AND service_date = ANY(:g)"
).bindparams(bindparam("g", type_=ARRAY(Date())))
_REVISIONE = text(
    "INSERT INTO schedule_revision (tenant_id, site_id, cause, source_proposal_id, approved_by) "
    "VALUES (:t, :s, 'conferma', :p, :by) RETURNING id, revision_no"
)
_VISITA = text(
    "INSERT INTO visit (id, tenant_id, site_id, occurrence_id, current_agreement_id, current_schedule_revision_id) "
    "VALUES (:id, :t, :s, :o, :ag, :rv)"
)
_SNAPSHOT = text(
    "INSERT INTO visit_address_snapshot (id, tenant_id, site_id, source_address_id, street, civic, city, postal_code, "
    "coordinates, geocode_quality, contact_name, contact_phone, floor, lift, parking, intercom, access_notes) "
    "SELECT :id, a.tenant_id, :s, a.id, a.street, a.civic, a.city, a.postal_code, a.coordinates, a.geocode_quality, "
    "a.contact_name, a.contact_phone, a.floor, a.lift, a.parking, a.intercom, a.access_notes FROM patient_address a "
    "WHERE a.tenant_id = :t AND a.id = :ind"
)
_VERIFICA_DB = text(
    "INSERT INTO appointment_change_verification (id, tenant_id, site_id, visit_id, channel, outcome, declared_at, "
    "patient_contact_verified_by, urgent_impact_id) VALUES (:id, :t, :s, :v, :ch, 'accettato', :dc, :by, :imp)"
)
_ULTIME_VERIFICHE = text(
    "SELECT visit_id, max(declared_at) FROM appointment_change_verification WHERE tenant_id = :t "
    "AND visit_id = ANY(:ids) GROUP BY visit_id"
).bindparams(bindparam("ids", type_=_IDS))
# da quando qualcuno poteva dire al paziente QUESTO orario: la prima proposta che lo conteneva (una ricerca rifatta puo
# ridare lo stesso). Al minuto: l'hub scrive l'ora della telefonata senza secondi
_ORARIO_NOTO_DA = text(
    "SELECT i.affected_visit_id, date_trunc('minute', min(j.created_at)) FROM urgent_impact i JOIN urgent_impact j "
    "ON j.tenant_id = i.tenant_id AND j.affected_visit_id = i.affected_visit_id AND j.agreed_start = i.agreed_start "
    "AND j.predicted_start = i.predicted_start WHERE i.tenant_id = :t AND i.proposal_id = :p GROUP BY 1"
)
_ACCORDO = text(
    "INSERT INTO visit_agreement_revision (id, tenant_id, site_id, visit_id, revision_no, agreed_start, duration_s, "
    "service_revision_id, address_snapshot_id, patient_verification_id, confirmed_by) "
    "VALUES (:id, :t, :s, :v, 1, :st, :d, :sr, :sn, :ver, :by)"
)
_REV_VISITA = text(
    "INSERT INTO visit_schedule_revision (id, tenant_id, site_id, visit_id, schedule_revision_id, "
    "agreement_revision_id, state, feasibility_at_commit) VALUES (:id, :t, :s, :v, :rev, :ag, 'corrente', 'fattibile')"
)
_PROPOSTA_CONFERMATA = text(
    "UPDATE planning_proposal SET state = 'confermata' WHERE tenant_id = :t AND site_id = :s AND id = :i"
)
_RICEVUTA_SCRIVI = text(
    "INSERT INTO proposal_acceptance (tenant_id, site_id, proposal_id, approver, account_id, idempotency_key, "
    "body_hash, committed_schedule_revision_id, revalidated) VALUES (:t, :s, :p, :by, :by, :k, :h, :rev, :rv)"
)
_VISITE_DI_REVISIONE = text(
    # solo le visite della proposta: nella stessa revisione ci sono anche le vicine del giro, che erano gia confermate
    "SELECT v.occurrence_id, v.id FROM visit v JOIN visit_schedule_revision r ON r.tenant_id = v.tenant_id "
    "AND r.visit_id = v.id WHERE v.tenant_id = :t AND v.site_id = :s AND r.schedule_revision_id = :rev "
    "AND EXISTS (SELECT 1 FROM proposal_change c WHERE c.tenant_id = v.tenant_id AND c.proposal_id = :p "
    "AND c.occurrence_id = v.occurrence_id) ORDER BY v.occurrence_id"
)
# solo un'urgenza entra in un giro gia partito
_IN_GIRO_PARTITO = text(
    "SELECT EXISTS (SELECT 1 FROM planning_proposal p JOIN proposal_change c ON c.tenant_id = p.tenant_id "
    "AND c.proposal_id = p.id WHERE p.tenant_id = :t AND p.site_id = :s AND p.id = :p AND p.kind = 'urgente' "
    "AND c.joined_block_id IS NOT NULL AND c.planned_departure <= :now)"
)
_NUMERO_REV = text(
    "SELECT revision_no FROM schedule_revision WHERE tenant_id = :t AND site_id = :s AND id = :i"
)
_STATO_RICHIESTA = text("SELECT state FROM service_request WHERE tenant_id = :t AND id = :i")
_OUTBOX = text(
    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload, ambito) "
    "VALUES (:t, 'visite_confermate', :agg, CAST(:payload AS jsonb), :ambito)"
)


# Controllo in piu per una proposta `manuale` (W-HUB-009, `modifiche.py`), sotto gli stessi lock e dopo il validatore.
ControlloManuale = Callable[
    [AsyncConnection, validatore.CambioProposto, slot.Risorse, bool],
    Awaitable[Sequence[cambio_mezzo.ManCambioMezzo]],
]


def impronta_corpo(
    sede: uuid.UUID, proposta: uuid.UUID, digest: str, dati: ConfRichiesta, approvazione: str | None = None
) -> str:
    """SHA-256 canonico di sede, proposta, digest atteso, selezione e verifiche (ordinate). `approvazione` = cambi di
    mezzo approvati, solo per una proposta manuale."""
    corpo: dict[str, Any] = {} if approvazione is None else {"mezzo": approvazione}
    corpo |= {
        "s": str(sede),
        "p": str(proposta),
        "d": digest,
        "sel": sorted(str(x) for x in dati.selected_occurrence_ids),
        "ver": sorted(
            (str(v.occurrence_id), v.channel, v.outcome, v.declared_at.astimezone(UTC).isoformat())
            for v in dati.patient_verifications
        ),
    }
    if dati.affected_visit_verifications:
        corpo["rit"] = sorted(
            (str(v.visit_id), v.channel, v.outcome, v.declared_at.astimezone(UTC).isoformat())
            for v in dati.affected_visit_verifications
        )
    return hashlib.sha256(json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


async def registra_cambi_mezzo(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    visita: uuid.UUID,
    veicolo: uuid.UUID,
    cambi: Sequence[cambio_mezzo.ManCambioMezzo],
    by: uuid.UUID,
) -> None:
    """Chi ha approvato quale cambio di mezzo nel turno (BR-VEH-002): un evento dello storico per cambio."""
    for x in cambi:
        await storico.registra(
            conn,
            tenant_id=t,
            site_id=s,
            aggregate_type="visita",
            aggregate_id=visita,
            event_type="visita.cambio_mezzo_approvato",
            actor_account_id=by,
            before={"operatore": str(x.operator_id), "veicolo": str(x.other_vehicle_id)},
            after={"veicolo": str(veicolo)},
        )


C_RITARDI = "affected_visit_verifications"
VERIFICA_PASSATO, VERIFICA_FUTURO = timedelta(hours=72), timedelta(minutes=5)


@dataclass(frozen=True)
class _Ritardo:
    """Una visita ritardata dalla proposta, con la verifica che lo approva."""

    impatto: uuid.UUID
    visita: uuid.UUID
    concordato: datetime
    prima: datetime
    previsto: datetime
    verifica: ConfVerificaRitardo

    @property
    def minuti(self) -> int:
        return math.ceil((self.previsto - self.concordato).total_seconds() / 60)


def _codice_ora(istante: datetime) -> str:
    """Un istante come codice dello storico (solo minuscole, cifre e `-:`)."""
    return istante.astimezone(UTC).strftime("%Y-%m-%dt%H:%M:%Sz")


class ServizioConferma:
    def __init__(self, base: pianificazione.ServizioPianificazione) -> None:
        self.base = base
        self.engine, self.registro, self.orologio = base.engine, base.registro, base.orologio

    @staticmethod
    def _forma(sede: uuid.UUID, dati: ConfRichiesta) -> dict[uuid.UUID, ConfVerifica]:
        """Controlli di forma, fuori dalla transazione: selezione senza duplicati, UNA verifica per occorrenza."""
        sel = dati.selected_occurrence_ids
        if len(set(sel)) != len(sel):
            raise SelezioneNonValida(sede, "selected_occurrence_ids")
        per_occ: dict[uuid.UUID, ConfVerifica] = {}
        for v in dati.patient_verifications:
            if v.occurrence_id in per_occ or v.occurrence_id not in sel or v.declared_at.tzinfo is None:
                raise SelezioneNonValida(sede)
            per_occ[v.occurrence_id] = v
        for o in sel:
            if o not in per_occ:
                raise VerificaPazienteMancante(sede)
        for o in sel:
            if per_occ[o].outcome != "accettato":
                raise VerificaPazienteNegativa(sede)
        ritardate = dati.affected_visit_verifications
        if len({v.visit_id for v in ritardate}) != len(ritardate) or any(
            v.declared_at.tzinfo is None for v in ritardate
        ):
            raise SelezioneNonValida(sede, C_RITARDI)
        return per_occ

    @staticmethod
    async def _impatti(
        conn: AsyncConnection,
        t: uuid.UUID,
        s: uuid.UUID,
        proposta: uuid.UUID,
        dati: ConfRichiesta,
        ora_db: datetime,
    ) -> list[_Ritardo]:
        """Le visite che la proposta ritarda, ognuna con la sua verifica accettata. Sotto i lock di ambito
        dei loro giorni: nessun altro puo ritardarle nel frattempo."""
        righe = (await conn.execute(pianificazione._IMPATTI, {"t": t, "s": s, "ids": [proposta]})).all()
        verifiche = {v.visit_id: v for v in dati.affected_visit_verifications}
        if verifiche.keys() - {r[1] for r in righe}:
            raise SelezioneNonValida(s, C_RITARDI)
        if not righe:
            return []
        ultime = dict(
            (r[0], r[1])
            for r in await conn.execute(_ULTIME_VERIFICHE, {"t": t, "ids": [r[1] for r in righe]})
        )
        noto_da = dict((r[0], r[1]) for r in await conn.execute(_ORARIO_NOTO_DA, {"t": t, "p": proposta}))
        esito: list[_Ritardo] = []
        for _, visita, concordato, prima, previsto, _, impatto in righe:
            v = verifiche.get(visita)
            if v is None:
                raise VerificaPazienteMancante(s, C_RITARDI)
            if v.outcome != "accettato":
                raise VerificaPazienteNegativa(s, C_RITARDI)
            # quella dell'accordo, di un ritardo precedente o di un'altra proposta non parla di questo orario
            if (
                not ora_db - VERIFICA_PASSATO <= v.declared_at <= ora_db + VERIFICA_FUTURO
                or v.declared_at <= ultime[visita]
                or v.declared_at < noto_da[visita]
            ):
                raise VerificaPazienteFuoriFinestra(s, C_RITARDI)
            esito.append(_Ritardo(impatto, visita, concordato, prima, previsto, v))
        return esito

    @staticmethod
    async def _approva_ritardi(
        conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, by: uuid.UUID, ritardate: Sequence[_Ritardo]
    ) -> None:
        """La verifica di ogni visita ritardata e il suo evento nello storico. L'orario nuovo lo scrive il giro."""
        for x in ritardate:
            v = x.verifica
            await conn.execute(
                _VERIFICA_DB,
                {"id": uuid.uuid4(), "t": t, "s": s, "v": x.visita, "ch": v.channel, "dc": v.declared_at, "by": by,
                 "imp": x.impatto},
            )  # fmt: skip
            await storico.registra(
                conn,
                tenant_id=t,
                site_id=s,
                aggregate_type="visita",
                aggregate_id=x.visita,
                event_type="visita.ritardo_approvato",
                actor_account_id=by,
                before={"previsto": _codice_ora(x.prima)},
                after={"previsto": _codice_ora(x.previsto), "ritardo_minuti": str(x.minuti)},
            )

    async def _esito(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, proposta: uuid.UUID, rev: uuid.UUID, rv: bool
    ) -> ConfEsito:
        numero = (await conn.execute(_NUMERO_REV, {"t": t, "s": s, "i": rev})).scalar_one()
        visite = (await conn.execute(_VISITE_DI_REVISIONE, {"t": t, "s": s, "rev": rev, "p": proposta})).all()
        return ConfEsito(
            proposal_id=proposta,
            schedule_revision_id=rev,
            revision_no=int(numero),
            revalidated=rv,
            visits=[ConfVisita(occurrence_id=o, visit_id=v) for o, v in visite],
            route_in_progress=bool(
                (
                    await conn.execute(
                        _IN_GIRO_PARTITO, {"t": t, "s": s, "p": proposta, "now": self.orologio()}
                    )
                ).scalar_one()
            ),
        )

    async def conferma(
        self,
        sede: sedi.SedeAttiva,
        proposta: uuid.UUID,
        digest: str,
        chiave: uuid.UUID,
        dati: ConfRichiesta,
        verifica: pianificazione.Verifica | None = None,
        controllo: ControlloManuale | None = None,
        approvazione: str | None = None,
    ) -> tuple[ConfEsito, bool]:
        """Restituisce (esito, replica). `controllo` SOLO per le proposte manuali: ogni tipo ha la sua rotta e una
        proposta dell'altro tipo e un 404 (nessuna conferma manuale senza i suoi controlli)."""
        s = sede.site_id
        verifiche = self._forma(s, dati)
        h = impronta_corpo(s, proposta, digest, dati, approvazione)

        async def tentativo() -> tuple[ConfEsito, bool]:
            try:
                return await self._transazione(
                    sede, proposta, digest, chiave, dati, verifiche, h, verifica, controllo
                )
            except account.ErroreAccount:
                raise
            except IntegrityError as exc:
                raise self._mappa(exc, s) from exc
            except DBAPIError as exc:
                if getattr(exc.orig, "sqlstate", None) == ambito.STALLO:
                    raise
                raise self._mappa(exc, s) from exc

        async with account.registra_negazioni(self.registro, sede.sessione, A_CONFERMA, pianificazione.TIPO):
            try:
                return await self.base.stime.con_stime(
                    sede.sessione.tenant_id, s, lambda: ambito.ripeti_su_stallo(tentativo)
                )
            except ambito.ConflittoConcorrente as exc:
                raise ConflittoConcorrente("conflitto_concorrente", proposta, {s}, CH_CONFERMA) from exc

    @staticmethod
    def _mappa(exc: DBAPIError, sede: uuid.UUID) -> account.ErroreAccount:
        """Errore del database -> 409 con codice. Mai 500, mai `message_detail` nei log."""
        sqlstate = str(getattr(exc.orig, "sqlstate", "") or "")
        vincolo = str(getattr(getattr(exc.orig, "diag", None), "constraint_name", None) or "")
        osservabilita.log().warning(
            "conferma.errore_database", errore=exc.__class__.__name__, sqlstate=sqlstate, vincolo=vincolo
        )
        if sqlstate == "23505" and vincolo == "visit_una_confermata_key":
            return OccorrenzaGiaConfermata("occorrenza_gia_confermata", None, {sede}, CH_CONFERMA)
        if sqlstate == "23505" and vincolo == "proposal_acceptance_proposta_key":
            return PropostaGiaConfermata("proposta_gia_confermata", None, {sede}, CH_CONFERMA)
        if sqlstate == "23505" and vincolo == "proposal_acceptance_chiave_key":
            return richieste.ChiaveRiutilizzata(richieste.M_CHIAVE, None, {sede}, CH_CONFERMA)
        if sqlstate == "23514" and "istante dichiarato fuori dalla finestra" in str(exc.orig):
            return VerificaPazienteFuoriFinestra(sede)
        if isinstance(exc, OperationalError) and sqlstate not in (ambito.STALLO, "55P03"):
            return ServizioNonDisponibile("servizio_non_disponibile", None, {sede}, CH_CONFERMA)
        return ConflittoConcorrente("conflitto_concorrente", None, {sede}, CH_CONFERMA)

    async def _transazione(
        self,
        sede: sedi.SedeAttiva,
        proposta: uuid.UUID,
        digest: str,
        chiave: uuid.UUID,
        dati: ConfRichiesta,
        verifiche: dict[uuid.UUID, ConfVerifica],
        h: str,
        verifica: pianificazione.Verifica | None = None,
        controllo: ControlloManuale | None = None,
    ) -> tuple[ConfEsito, bool]:
        t, s = sede.sessione.tenant_id, sede.site_id
        sessione = sede.sessione
        async with contesto.transazione_async(self.engine, sessione) as conn:
            await conn.execute(text(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'"))
            adesso = self.orologio()
            attore = await (verifica(conn) if verifica else sedi.verifica_in(conn, sede, adesso))
            if not permessi.consentito(attore, CH_CONFERMA, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_CONFERMA)
            replica = await self._replica(conn, attore, s, chiave, h)
            if replica is not None:
                return replica, True
            ora_db = (
                await conn.execute(_ORA_DB)
            ).scalar_one()  # dopo la replica: un retry legittimo la riceve
            for v in verifiche.values():
                if not ora_db - VERIFICA_PASSATO <= v.declared_at <= ora_db + VERIFICA_FUTURO:
                    raise VerificaPazienteFuoriFinestra(s)
            riga = (await conn.execute(_PROPOSTA, {"t": t, "s": s, "i": proposta})).one_or_none()
            if riga is None or (riga[4] == "manuale") != (
                controllo is not None
            ):  # altra sede, altra azienda, altro tipo
                raise account.NonTrovato(M_PROPOSTA, None, {s}, CH_CONFERMA)
            replica = await self._replica(conn, attore, s, chiave, h)  # due invii con la stessa chiave: qui
            if replica is not None:
                return replica, True
            if riga[1] != digest:
                raise account.VersioneDiversa("digest_diverso", proposta, {s}, CH_CONFERMA)
            if riga[2] == "confermata":
                raise PropostaGiaConfermata("proposta_gia_confermata", proposta, {s}, CH_CONFERMA)
            if riga[2] != "disponibile" or riga[3] < adesso:
                raise PropostaSuperata("proposta_superata", proposta, {s}, CH_CONFERMA)
            # stesso predicato della lettura (`pianificazione._STATO`): un'occorrenza della proposta non piu da
            # pianificare la rende superata (DoR §7.4)
            if (
                await conn.execute(_STATO_PROPOSTA, {"t": t, "s": s, "i": proposta, "now": adesso})
            ).scalar_one() != "disponibile":
                raise PropostaSuperata("proposta_superata", proposta, {s}, CH_CONFERMA)
            cambi = (await conn.execute(_CAMBI, {"t": t, "s": s, "p": proposta})).all()
            per_occ = {c[1]: c for c in cambi}
            sel = dati.selected_occurrence_ids
            if any(o not in per_occ for o in sel):
                raise SelezioneNonValida(s, "selected_occurrence_ids")
            ass: dict[uuid.UUID, list[pianificazione.PianAssegnazione]] = {}
            for cid, slot_id, op, ruolo in await conn.execute(
                _ASSEGNAZIONI, {"t": t, "ids": [per_occ[o][0] for o in sel]}
            ):
                ass.setdefault(cid, []).append(
                    pianificazione.PianAssegnazione(
                        occurrence_role_slot_id=slot_id, operator_id=op, member_role=ruolo
                    )
                )
            osservati = {
                r[0]: int(r[1]) for r in await conn.execute(_OSSERVATI, {"t": t, "s": s, "p": proposta})
            }
            fuso = str((await conn.execute(_FUSO, {"t": t, "s": s})).scalar_one())
            giorni = set(osservati)
            for o in sel:
                giorni.update(ambito.giorni_toccati(per_occ[o][5], per_occ[o][6], fuso))
            await ambito.blocca(conn, ambito.chiavi_ambito(t, [(s, g) for g in giorni]))
            for g in sorted(giorni):
                await conn.execute(_SCOPE_RIGA, {"t": t, "s": s, "g": g})
            ora = {
                r[0]: int(r[1]) for r in await conn.execute(_CONTATORI, {"t": t, "s": s, "g": sorted(giorni)})
            }
            revalidated = any(ora.get(g) != n for g, n in osservati.items())
            occ = await caricamento.carica_occorrenze(conn, t, s, list(sel), blocca=True)
            if len(occ) != len(sel):
                raise account.NonTrovato(M_PROPOSTA, None, {s}, CH_CONFERMA)
            for o in sel:
                if occ[o].stato == "confermata":
                    raise OccorrenzaGiaConfermata("occorrenza_gia_confermata", o, {s}, CH_CONFERMA)
                if occ[o].stato not in pianificazione.PENDENTI:
                    raise OccorrenzaNonPianificabile("occorrenza_non_pianificabile", o, {s}, CH_CONFERMA)
                if occ[o].stato_richiesta not in pianificazione.RICHIESTA_APERTA:
                    raise PropostaSuperata("proposta_superata", proposta, {s}, CH_CONFERMA)
            ordinati = sorted(sel, key=lambda o: (occ[o].occorrenza.giorno, per_occ[o][2], o))
            # tutta la proposta, per sapere quali visite stanno nello stesso giro; si confermano solo quelle scelte
            completa = pianificazione.stesso_giro(
                [
                    pianificazione.PianCambio(
                        occurrence_id=c[1],
                        proposed_start=c[2],
                        proposed_end=c[2] + timedelta(seconds=c[3]),
                        duration_s=c[3],
                        vehicle_id=c[4],
                        planned_departure=c[5],
                        planned_return=c[6],
                        assignments=ass.get(c[0], []),
                        joined_block_ids=c[7],
                    )
                    for c in cambi
                ]
            )
            pcambi = {c.occurrence_id: c for c in completa if c.occurrence_id in set(sel)}
            if any(not any(a.member_role == "conducente" for a in c.assignments) for c in pcambi.values()):
                raise SelezioneNonValida(s, "selected_occurrence_ids")
            risorse = await caricamento.carica_risorse(
                conn,
                t,
                s,
                min(c.planned_departure for c in pcambi.values()),
                max(c.planned_return for c in pcambi.values()),
                blocca=True,
            )
            ritardate = await self._impatti(conn, t, s, proposta, dati, ora_db)
            proposti = pianificazione.cambi_scelti(
                occ, [pcambi[o] for o in ordinati], risorse, {x.visita: x.previsto for x in ritardate}
            )
            violazioni = validatore.verifica(proposti, risorse, adesso)
            viaggi.esigi_completi()
            if violazioni:
                raise PropostaNonValida(violazioni, {s}, revalidated)
            cambi_mezzo: dict[uuid.UUID, Sequence[cambio_mezzo.ManCambioMezzo]] = {}
            for x in proposti:
                if controllo is not None:
                    cambi_mezzo[x.occorrenza.id] = await controllo(conn, x, risorse, revalidated)
                    continue
                # una proposta automatica non porta approvazioni: il cambio di mezzo si approva assegnando a mano
                altre = await cambio_mezzo.uscite_del_turno(conn, t, s, x, x.blocchi)
                altre += cambio_mezzo.uscite_proposte(x, proposti)
                cambio_mezzo.esigi_approvazione(
                    cambio_mezzo.cambi_di_mezzo(x, s, altre), x, s, (), CH_CONFERMA
                )
            # --- scritture ---------------------------------------------------------------------------
            by = attore.account_id
            rev, numero = (await conn.execute(_REVISIONE, {"t": t, "s": s, "p": proposta, "by": by})).one()
            contesto_giri = percorso.Contesto(t, s, by, rev, int(numero))
            visite: list[tuple[uuid.UUID, uuid.UUID]] = []
            # visite del giro gia confermate: hanno un giro nuovo, la loro fattibilita si rivaluta (DEC-119)
            da_verificare = sorted({f.visita for x in proposti for f in x.vicine if f.visita is not None})
            await percorso.blocca_visite(conn, t, da_verificare)
            await self._approva_ritardi(conn, t, s, by, ritardate)
            sospesi = await rivalutazione.sospesi_bloccati(
                conn, t, {a.operator_id for c in pcambi.values() for a in c.assignments}
            )
            da_scrivere: dict[uuid.UUID, percorso.VisitaNuova] = {}
            for x in proposti:
                o = x.occorrenza.id
                c, d = pcambi[o], occ[o]
                visita, accordo, snap, ver, rv_id = (uuid.uuid4() for _ in range(5))
                await conn.execute(
                    _VISITA, {"id": visita, "t": t, "s": s, "o": o, "ag": accordo, "rv": rv_id}
                )
                if d.indirizzo is None:  # garantito dal validatore (domicilio con coordinate)
                    raise SelezioneNonValida(s)
                await conn.execute(_SNAPSHOT, {"id": snap, "t": t, "s": s, "ind": d.indirizzo})
                v = verifiche[o]
                await conn.execute(
                    _VERIFICA_DB,
                    {
                        "id": ver,
                        "t": t,
                        "s": s,
                        "v": visita,
                        "ch": v.channel,
                        "dc": v.declared_at,
                        "by": by,
                        "imp": None,
                    },
                )
                await conn.execute(
                    _ACCORDO,
                    {
                        "id": accordo,
                        "t": t,
                        "s": s,
                        "v": visita,
                        "st": c.proposed_start,
                        "d": c.duration_s,
                        "sr": d.revisione_prestazione,
                        "sn": snap,
                        "ver": ver,
                        "by": by,
                    },
                )
                await conn.execute(
                    _REV_VISITA, {"id": rv_id, "t": t, "s": s, "v": visita, "rev": rev, "ag": accordo}
                )
                da_scrivere[o] = percorso.VisitaNuova(o, visita, rv_id, pianificazione.posti_assegnati(c))
                visite.append((o, visita))
            # un giro per volta, anche quando porta piu visite nuove
            for x in proposti:
                insieme = [x.occorrenza.id, *(f.occorrenza for f in x.compagne)]
                if any(o not in da_scrivere for o in insieme):
                    continue  # gia scritto con un'altra visita dello stesso giro
                scritte = [da_scrivere.pop(o) for o in insieme]
                nuove = await percorso.scrivi_giro(
                    conn,
                    contesto_giri,
                    validatore.percorso(x, risorse.sede),
                    x.veicolo,
                    [op for _, op in x.assegnati],
                    x.conducente,
                    scritte,
                )
                o = x.occorrenza.id
                try:
                    vecchie = await percorso.occupazioni_dei_blocchi(conn, t, x.blocchi)
                    await occupazioni.conferma(conn, t, by, nuove, vecchie)
                except occupazioni.NonConfermabile as exc:
                    raise PropostaNonValida([validatore.Violazione(o, exc.codice)], {s}, revalidated) from exc
                except occupazioni.OccupazioneNonAttiva as exc:
                    raise PropostaSuperata("proposta_superata", proposta, {s}, CH_CONFERMA) from exc
                except occupazioni.RisorsaNonValida as exc:
                    raise PropostaNonValida(
                        [validatore.Violazione(o, "fuori_turno")], {s}, revalidated
                    ) from exc
                for n in scritte:
                    if any(op in sospesi for _, op in n.posti):
                        da_verificare.append(n.visita)  # confermata, ma mai dichiarata fattibile (DEC-103)
                    else:
                        await rivalutazione.segna_fattibile(conn, t, s, n.visita, n.revisione)
            await conn.execute(_INCREMENTA, {"t": t, "s": s, "g": sorted(giorni)})
            await conn.execute(_PROPOSTA_CONFERMATA, {"t": t, "s": s, "i": proposta})
            await conn.execute(
                _RICEVUTA_SCRIVI,
                {"t": t, "s": s, "p": proposta, "by": by, "k": chiave, "h": h, "rev": rev, "rv": revalidated},
            )
            # storico, audit, outbox: soli codici e UUID
            for o, vid in visite:
                await registra_cambi_mezzo(conn, t, s, vid, pcambi[o].vehicle_id, cambi_mezzo.get(o, ()), by)
                await storico.registra(
                    conn,
                    tenant_id=t,
                    site_id=s,
                    aggregate_type="visita",
                    aggregate_id=vid,
                    event_type="visita.confermata",
                    actor_account_id=by,
                    after={"stato": "confermata"},
                )
            await rivalutazione.chiudi_scadenze(conn, t, s, [o for o, _ in visite])
            if da_verificare:
                await rivalutazione.applica(conn, t, s, sorted(da_verificare), "conferma", rev, by)
            for r in sorted({occ[o].richiesta for o in sel}, key=lambda u: u.int):
                nuovo = (await conn.execute(_STATO_RICHIESTA, {"t": t, "i": r})).scalar_one()
                await richieste.registra_evento(
                    conn, attore, s, r, "visite_confermate", after={"stato": str(nuovo)}
                )
            evento = account.evento_audit(
                attore,
                A_CONFERMA,
                "consentito",
                proposta,
                [s],
                "",
                oggetto=CH_CONFERMA,
                tipo=pianificazione.TIPO,
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            await conn.execute(
                _OUTBOX,
                {
                    "t": t,
                    "agg": rev,
                    "payload": json.dumps({"versione": int(numero), "visite": len(visite)}),
                    "ambito": f"site:{s}",
                },
            )
            esito = ConfEsito(
                proposal_id=proposta,
                schedule_revision_id=rev,
                revision_no=int(numero),
                revalidated=revalidated,
                visits=[ConfVisita(occurrence_id=o, visit_id=v) for o, v in sorted(visite)],
                route_in_progress=riga[4] == "urgente"
                and any(pianificazione.giro_partito(c, self.orologio()) for c in pcambi.values()),
            )
        return esito, False

    async def _replica(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, chiave: uuid.UUID, h: str
    ) -> ConfEsito | None:
        r = (
            await conn.execute(_RICEVUTA, {"t": attore.tenant_id, "a": attore.account_id, "k": chiave})
        ).one_or_none()
        if r is None:
            return None
        if r[0] != h:
            raise richieste.ChiaveRiutilizzata(richieste.M_CHIAVE, None, {sede}, CH_CONFERMA)
        return await self._esito(conn, attore.tenant_id, sede, r[1], r[2], bool(r[3]))
