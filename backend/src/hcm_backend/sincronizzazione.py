"""Invio delle registrazioni fatte senza rete e loro controllo in ufficio (W-OPS-007, W-ARC-009, W-APP-010; CA-OPS-007-01,
CA-ARC-009-01, CA-APP-010-01; PER-027, PER-028, PER-034, PER-035; HCM-08 API-018, `M/sync/commands`; DEC-148…152; DoR M08 §5).

- `POST M/sync/commands`: al piu 50 comandi nell'ordine in cui sono stati fatti. Ognuno ha la sua transazione e il suo esito: uno
  respinto non ferma gli altri. Solo un Operatore, dal telefono che ha gia fatto l'handshake: prima si ricontrolla l'accesso,
  poi si invia.
- Esiti: `applied` registrato; `duplicate` gia registrato, da questo telefono o da un collega; `conflict` non applicato, ma
  conservato per l'ufficio (`sync_conflict`): la visita non cambia da sola; `rejected` non valido, non si ripete; `retryable` errore
  passeggero; `dependency_pending` aspetta un comando precedente rimasto indietro, o un allegato non ancora pronto.
- Le regole sono quelle di `agenda.py` e `checklist.py`, valutate all'istante in cui la cosa e avvenuta. Quell'istante e l'ora del
  server stimata dal telefono: mai nel futuro, mai prima dell'azione precedente.
- Il server ricontrolla che allora il telefono avesse un titolo offline valido per quella sede (24 ore; due ore in piu solo per
  chiudere una visita gia aperta: DEC-28, DEC-41) e che account, azienda, accesso e dispositivo non fossero gia revocati (DEC-42).
- `to_review`: rimaste sul telefono quando e stato revocato o cancellato, arrivano dopo un nuovo accesso. Mai applicate da sole
  (DEC-30, DEC-44): vanno all'ufficio; di una spunta della checklist si dice solo che non vale.
- Imprevisti e fine turno anticipata (`segnalazioni.py`), correzioni dell'indirizzo (`correzioni_domicilio.py`): informazioni per
  l'ufficio, ognuna indipendente dalle altre.
- Messaggi all'ufficio (`messaggi.py`): si pubblicano solo se chi scrive puo farlo adesso, qualunque sia l'ora in cui li ha scritti;
  quelli rimasti su un telefono revocato non partono da soli.
- `GET S/sync-conflicts` (PER-028) e `POST S/sync-conflicts/{id}/review` (PER-027): l'ufficio vede le registrazioni da controllare e
  dice, una volta sola, se erano valide. Gli orari veri si correggono con le rettifiche (ondata 4).
"""

# ruff: noqa: E501 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any, Literal, get_args

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, ValidationError
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    agenda,
    checklist,
    correzioni_domicilio,
    esecuzione,
    file_comunicazioni,
    identita,
    messaggi,
    permessi,
    sedi,
    segnalazioni,
    visite,
)
from hcm_backend.realtime import Sessione

log = logging.getLogger(__name__)

A_INVIO = "sync.comandi"
A_CONFLITTO = "sync.da_controllare"
A_ELENCO = "sync.conflitti_elenco"
A_CONTROLLA = "sync.conflitto_controllato"
TIPO = "sync_conflict"
CH_RETTIFICA = "operativo.visita.rettificare"  # PER-027
COMANDI_MASSIMI = 50
LIMITE_PAGINA = 100
# VALORI PROVVISORI
TOLLERANZA_FUTURO = timedelta(minutes=5)  # stima dell'ora del server fatta dal telefono
TOLLERANZA_ORDINE = timedelta(minutes=2)  # due registrazioni della stessa persona
STESSA_AZIONE = timedelta(minutes=15)  # due colleghi della squadra sulla stessa visita
PASSATO_MASSIMO = timedelta(days=365)  # piu indietro e un orologio guasto
CHIUSURA_OLTRE_TITOLO = timedelta(hours=2)  # DEC-41

M_HANDSHAKE = "handshake_richiesto"
M_NON_VALIDO = "comando_non_valido"
M_TIPO = "tipo_non_supportato"
M_NON_ASSEGNATA = "non_assegnata"
M_ORA = "ora_non_valida"
M_TITOLO = "titolo_non_valido"
M_REVOCATO = "telefono_revocato"
M_GIA = "gia_registrata"
M_SUPERATA = "spunta_superata"
M_CONFLITTO = "registrazione_non_disponibile"
M_CONTROLLATA = "registrazione_gia_controllata"

Esito = Literal["applied", "duplicate", "conflict", "rejected", "retryable", "dependency_pending"]
Codice = Literal[
    "visita_cambiata", "azione_non_ammessa", "giro_non_partito", "registrazione_scaduta", "altra_visita_aperta", "non_assegnata",
    "ora_non_valida", "titolo_non_valido", "telefono_revocato", "assegnazione_non_eseguibile",
]  # fmt: skip
CODICI_CONFLITTO = frozenset(get_args(Codice))
AZIONI: dict[str, esecuzione.Azione] = {
    "visit.arrival_confirmed": "arrivo",
    "visit.started": "inizio",
    "visit.completed": "fine",
    "visit.interrupted": "interruzione",
    "visit.not_performed": "non_eseguita",
}
T_SPUNTA = "checklist.item_checked"


class HandshakeRichiesto(account.ConflittoRisorsa):
    voce = (M_HANDSHAKE, "Prima di inviare serve il controllo dell'accesso da questo telefono")


class GuastoPasseggero(Exception):
    """Il comando non e stato applicato per un guasto nostro: va ripetuto, mai rifiutato."""


class GiaControllata(account.ConflittoRisorsa):
    voce = (M_CONTROLLATA, "La registrazione e gia stata controllata")


class _DaControllare(Exception):
    """Fatto avvenuto sul posto che il server non puo applicare: si conserva, con il suo codice."""

    def __init__(self, codice: str) -> None:
        super().__init__(codice)
        self.codice = codice


# --- Modelli ---------------------------------------------------------------------------------------------------------


class SincComando(BaseModel):
    """Un comando dell'app. Il tipo e il contenuto si controllano uno per uno: un tipo che questo server non conosce e
    `rejected`, non un rifiuto di tutto l'invio."""

    model_config = ConfigDict(extra="forbid")

    client_event_id: uuid.UUID = Field(description="Id generato dall'app: rende l'invio idempotente")
    schema_version: int = Field(ge=1)
    type: str = Field(
        max_length=60,
        description="`visit.…`, `checklist.item_checked`, `incident.reported`, `shift.ended_early`, `address.correction_proposed` o `chat.message_sent`",
    )
    target_id: uuid.UUID = Field(
        description="La visita o la checklist; per una segnalazione il suo stesso id; per un messaggio la sede o la persona"
    )
    observed_version: int | None = Field(
        default=None, ge=1, description="Versione della visita che l'operatore vedeva"
    )
    agreement_revision: int | None = Field(
        default=None, ge=1, description="Accordo col paziente che l'operatore vedeva"
    )
    occurred_at: AwareDatetime = Field(description="Quando e avvenuto: ora del server stimata dal telefono")
    payload: dict[str, str | None] = Field(default_factory=dict, max_length=8)
    to_review: bool = Field(
        default=False, description="Rimasto sul telefono a una revoca o cancellazione: decide l'ufficio"
    )


class SincInvio(BaseModel):
    model_config = ConfigDict(extra="forbid")

    commands: list[SincComando] = Field(min_length=1, max_length=COMANDI_MASSIMI)


class SincEsito(BaseModel):
    client_event_id: uuid.UUID
    outcome: Esito
    code: str | None
    conflict_id: uuid.UUID | None
    received_at: datetime


class SincRisposta(BaseModel):
    """Un esito per comando, nello stesso ordine."""

    results: list[SincEsito]


class _Azione(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reason: esecuzione.MotivoEsecuzione | None = None
    note: str | None = None


class _Spunta(BaseModel):
    model_config = ConfigDict(extra="forbid")
    item_id: uuid.UUID
    status: checklist.Spunta


class SincConflitto(BaseModel):
    """Registrazione dal telefono da controllare. `execution_state`: com'e la visita adesso."""

    id: uuid.UUID
    visit_id: uuid.UUID
    agreed_start: datetime
    service_name: str
    operator_id: uuid.UUID
    operator_name: str
    action: esecuzione.Azione
    reason_code: esecuzione.MotivoEsecuzione | None
    note: str | None
    occurred_at: datetime
    received_at: datetime
    code: Codice
    execution_state: esecuzione.StatoEsecuzione
    state: Literal["aperto", "controllato"]
    resolution: Literal["valida", "non_valida"] | None
    resolved_at: datetime | None


class SincConflitti(BaseModel):
    """Al piu 100 righe, dalla piu recente; `open_count`: quante restano da controllare nella sede."""

    items: list[SincConflitto]
    open_count: int
    as_of: datetime


class SincControllo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    resolution: Literal["valida", "non_valida"]


# --- SQL -------------------------------------------------------------------------------------------------------------

_DISPOSITIVO = text(
    "SELECT s.device_id FROM session s JOIN device d ON d.tenant_id = s.tenant_id AND d.id = s.device_id AND d.revoked_at IS NULL "
    "WHERE s.tenant_id = :t AND s.id = :s AND s.account_id = :a AND s.client_kind = 'android'"
)
# Allora il telefono poteva lavorare senza rete per quella sede? Un titolo sostituito da uno nuovo, o chiuso con la sessione,
# valeva comunque: qui contano scadenza, dispositivo, account e azienda.
_COPERTO = text(
    "SELECT EXISTS (SELECT 1 FROM offline_grant g JOIN device d ON d.tenant_id = g.tenant_id AND d.id = g.device_id "
    "JOIN session s ON s.tenant_id = g.tenant_id AND s.id = g.session_id JOIN tenant z ON z.id = g.tenant_id "
    "WHERE g.tenant_id = :t AND g.account_id = :a AND g.scope_site_id = :s "
    "AND d.app_instance_id = (SELECT x.app_instance_id FROM device x WHERE x.tenant_id = :t AND x.id = :d) "
    "AND g.issued_at <= :emesso AND g.expires_at >= :scade AND (d.revoked_at IS NULL OR d.revoked_at >= :ora) "
    "AND (s.tenant_access_revision <> z.access_revision) IS NOT TRUE "
    # accesso chiuso dall'ufficio dopo questo titolo: da li in poi il titolo non vale piu, anche se il telefono non lo sapeva
    "AND NOT EXISTS (SELECT 1 FROM session q WHERE q.tenant_id = g.tenant_id AND q.account_id = g.account_id "
    "AND q.device_id = g.device_id AND q.revoked_reason = 'admin' AND q.revoked_at >= g.issued_at AND q.revoked_at < :ora)) "
    "AND COALESCE((SELECT e.to_status FROM account_status_event e WHERE e.tenant_id = :t AND e.account_id = :a "
    "AND e.recorded_at <= :ora ORDER BY e.recorded_at DESC, e.id LIMIT 1), 'attivo') = 'attivo'"
)
_VISITA = text(
    "SELECT v.site_id, COALESCE((SELECT y.state FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id "
    "AND y.active), 'da_eseguire'), (SELECT GREATEST(y.arrived_at, y.started_at) FROM visit_execution y "
    "WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active), "
    "EXISTS (SELECT 1 FROM visit_schedule_revision r JOIN visit_role_assignment a ON a.tenant_id = r.tenant_id "
    "AND a.visit_schedule_revision_id = r.id WHERE r.tenant_id = v.tenant_id AND r.visit_id = v.id AND a.operator_id = :op), "
    "(SELECT x.actor_account_id FROM visit_execution_event x WHERE x.tenant_id = v.tenant_id AND x.visit_id = v.id "
    "ORDER BY x.occurred_at DESC, x.created_at DESC LIMIT 1) "
    "FROM visit v WHERE v.tenant_id = :t AND v.id = :v"
)
# anche se intanto e stato disattivato: cio che ha fatto prima non si perde
_SUO_OPERATORE = text("SELECT operator_id FROM account WHERE tenant_id = :t AND id = :a")
# una fine tolta dalla riapertura non conta: quella del collega, anche se di prima, l'ufficio la deve vedere (DEC-158)
_STESSA_AZIONE = text(
    "SELECT EXISTS (SELECT 1 FROM visit_execution_event x WHERE x.tenant_id = :t AND x.visit_id = :v AND x.event_type = :tipo "
    "AND x.actor_account_id <> :a AND x.reason_code IS NOT DISTINCT FROM CAST(:motivo AS text) AND x.occurred_at BETWEEN :da AND :fino "
    "AND NOT EXISTS (SELECT 1 FROM visit_reopen_event u WHERE u.tenant_id = x.tenant_id AND u.invalidated_end_event_id = x.id))"
)
_CONFLITTO_PER_CLIENTE = text(
    "SELECT id, visit_id, event_type, actor_account_id, reason_code, note, conflict_code FROM sync_conflict "
    "WHERE tenant_id = :t AND client_event_id = :cid"
)
_CONFLITTO_CREA = text(
    "INSERT INTO sync_conflict (id, tenant_id, site_id, visit_id, operator_id, actor_account_id, device_id, client_event_id, "
    "event_type, reason_code, note, occurred_at, received_at, conflict_code) VALUES (:id, :t, :s, :v, :op, :a, :d, :cid, :tipo, "
    ":motivo, :nota, :ora, :ricevuta, :codice) ON CONFLICT (tenant_id, client_event_id) DO NOTHING RETURNING id"
)
_ELENCO_BASE = (
    "SELECT k.id, k.visit_id, g.agreed_start, c.name, k.operator_id, w.last_name || ' ' || w.first_name, k.event_type, k.reason_code, "
    "k.note, k.occurred_at, k.received_at, k.conflict_code, CASE WHEN v.lifecycle_state <> 'confermata' THEN 'non_applicabile' "
    "ELSE COALESCE((SELECT y.state FROM visit_execution y WHERE y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active), 'da_eseguire') END, "
    "k.state, k.resolution, k.resolved_at FROM sync_conflict k "
    "JOIN visit v ON v.tenant_id = k.tenant_id AND v.id = k.visit_id "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.visit_id = v.id AND g.id = v.current_agreement_id "
    "JOIN occurrence o ON o.tenant_id = v.tenant_id AND o.id = v.occurrence_id "
    "JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id "
    "JOIN service_catalog c ON c.tenant_id = l.tenant_id AND c.id = l.service_id "
    "JOIN operator w ON w.tenant_id = k.tenant_id AND w.id = k.operator_id "
    "WHERE k.tenant_id = :t AND k.site_id = :s "
)
_ELENCO = text(
    _ELENCO_BASE + "AND k.state = :stato ORDER BY k.received_at DESC, k.occurred_at DESC, k.id LIMIT :lim"
)
_PER_ID = text(_ELENCO_BASE + "AND k.id = :i")
_BLOCCA_CONFLITTO = text(
    "SELECT state FROM sync_conflict WHERE tenant_id = :t AND site_id = :s AND id = :i FOR UPDATE"
)
_CONTROLLA = text(
    "UPDATE sync_conflict SET state = 'controllato', resolution = :esito, resolved_at = :ora, resolved_by = :a "
    "WHERE tenant_id = :t AND id = :i"
)
APERTI = text("SELECT count(*) FROM sync_conflict WHERE tenant_id = :t AND site_id = :s AND state = 'aperto'")


def _stato_sql(exc: DBAPIError) -> str:
    return str(getattr(exc.orig, "sqlstate", None) or type(exc).__name__)


def _pubblica(r: Any) -> SincConflitto:
    return SincConflitto(
        id=r[0], visit_id=r[1], agreed_start=r[2], service_name=r[3], operator_id=r[4], operator_name=r[5], action=r[6],
        reason_code=r[7], note=r[8], occurred_at=r[9], received_at=r[10], code=r[11], execution_state=r[12], state=r[13],
        resolution=r[14], resolved_at=r[15],
    )  # fmt: skip


class ServizioSincronizzazione:
    def __init__(self, servizio: agenda.ServizioAgenda, checklist_: checklist.ServizioChecklist) -> None:
        self.agenda, self.checklist = servizio, checklist_
        self.visite = servizio.visite
        self.registro, self.orologio = servizio.registro, servizio.orologio

    # --- app -------------------------------------------------------------------------------------------------------

    async def invia(self, sessione: Sessione, invio: SincInvio) -> SincRisposta:
        async with self.visite.scrittura(sessione, A_INVIO) as conn:
            attore, _ = await self.visite.operatore_m(conn, sessione, esecuzione.CH_ESECUZIONE)
            valori = {"t": attore.tenant_id, "s": identita.id_sessione(sessione), "a": attore.account_id}
            dispositivo = (await conn.execute(_DISPOSITIVO, valori)).scalar_one_or_none()
            if dispositivo is None:
                raise HandshakeRichiesto(M_HANDSHAKE, None, attore.site_ids, esecuzione.CH_ESECUZIONE)
        esiti: list[SincEsito] = []
        eventi: list[uuid.UUID] = []  # job da pubblicare a invio finito
        ferme: set[object] = set()  # cio che aspetta un comando precedente
        for c in invio.commands:
            # le visite di un operatore vanno in ordine fra loro: non si arriva alla seconda prima di aver chiuso la prima
            # una correzione dell'indirizzo cita la visita ma non aspetta le sue registrazioni
            correzione = c.type == correzioni_domicilio.T_CORREZIONE
            fila: object = (
                "visite" if c.type in AZIONI else (c.type, c.target_id) if correzione else c.target_id
            )
            ricevuta = self.orologio()
            if fila in ferme:
                esiti.append(self._esito(c, "dependency_pending", ricevuta))
                continue
            if c.occurred_at < ricevuta - PASSATO_MASSIMO:
                esiti.append(self._esito(c, "rejected", ricevuta, M_ORA))
                continue
            try:
                esiti.append(await self._uno(sessione, dispositivo, c, ricevuta, eventi))
            except account.ErroreAccount:
                raise  # sessione chiusa: vale per tutto l'invio
            except DBAPIError as exc:
                # mai in silenzio; niente testo dell'errore: puo contenere la nota
                log.error(
                    "sync_comando_non_riuscito tipo=%s comando=%s stato=%s",
                    c.type[:60],
                    c.client_event_id,
                    _stato_sql(exc),
                )
                if _stato_sql(exc).startswith(
                    "22"
                ):  # dato che il database non sa leggere: riprovare non serve
                    esiti.append(self._esito(c, "rejected", ricevuta, M_NON_VALIDO))
                    continue
                ferme.add(fila)
                esiti.append(self._esito(c, "retryable", ricevuta))
            except Exception as exc:
                # un difetto su un comando non deve far fallire gli altri dell'invio; si vede nel log, senza il contenuto
                log.error(
                    "sync_comando_difetto tipo=%s comando=%s errore=%s",
                    c.type[:60],
                    c.client_event_id,
                    type(exc).__name__,
                )
                ferme.add(fila)
                esiti.append(self._esito(c, "retryable", ricevuta))
        self.agenda.ricalcola(attore.tenant_id, eventi)
        return SincRisposta(results=esiti)

    @staticmethod
    def _esito(
        c: SincComando,
        esito: Esito,
        ricevuta: datetime,
        codice: str | None = None,
        conflitto: uuid.UUID | None = None,
    ) -> SincEsito:
        return SincEsito(
            client_event_id=c.client_event_id,
            outcome=esito,
            code=codice,
            conflict_id=conflitto,
            received_at=ricevuta,
        )

    async def _uno(
        self,
        sessione: Sessione,
        dispositivo: uuid.UUID,
        c: SincComando,
        ricevuta: datetime,
        eventi: list[uuid.UUID],
    ) -> SincEsito:
        if c.schema_version != 1 or (
            c.type not in (T_SPUNTA, correzioni_domicilio.T_CORREZIONE, messaggi.T_MESSAGGIO)
            and c.type not in AZIONI
            and c.type not in segnalazioni.TIPI
        ):
            return self._esito(c, "rejected", ricevuta, M_TIPO)
        try:
            if c.type == T_SPUNTA:
                return await self._spunta(
                    sessione, dispositivo, c, _Spunta.model_validate(c.payload), ricevuta
                )
            if c.type in segnalazioni.TIPI:
                return await self._segnalazione(sessione, dispositivo, c, ricevuta, eventi)
            if c.type == correzioni_domicilio.T_CORREZIONE:
                return await self._correzione(sessione, dispositivo, c, ricevuta)
            if c.type == messaggi.T_MESSAGGIO:
                return await self._messaggio(sessione, dispositivo, c, ricevuta)
            contenuto = _Azione.model_validate(c.payload)
            dati = agenda.AgeEvento(
                action=AZIONI[c.type], observed_version=c.observed_version or 1, client_event_id=c.client_event_id,
                reason=contenuto.reason, note=contenuto.note,
            )  # fmt: skip
            self.agenda._motivo(dati, c.target_id, None)
        except ValidationError:
            return self._esito(c, "rejected", ricevuta, M_NON_VALIDO)
        except IntegrityError as exc:
            log.error(
                "sync_spunta_rifiutata_dal_database comando=%s stato=%s", c.client_event_id, _stato_sql(exc)
            )
            return self._esito(c, "rejected", ricevuta, M_NON_VALIDO)
        except account.NonAutenticato:
            raise  # sessione chiusa nel frattempo: tutto l'invio si ripete dopo l'accesso
        except file_comunicazioni.AllegatoNonPronto:
            # il telefono carica o ricontrolla i file e lo rimanda; gli altri comandi non lo aspettano
            return self._esito(c, "dependency_pending", ricevuta, file_comunicazioni.M_NON_PRONTO)
        except account.ErroreAccount as exc:
            if exc.status >= 500:  # guasto passeggero, nulla e stato registrato: il telefono riprova
                raise GuastoPasseggero(exc.motivo) from exc
            return self._esito(c, "rejected", ricevuta, exc.motivo or M_NON_VALIDO)
        esito, evento = await self._visita(sessione, dispositivo, c, dati, ricevuta)
        if evento is not None:
            eventi.append(evento)
        return esito

    async def _coperta(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        dispositivo: uuid.UUID,
        ora: datetime,
        oltre: timedelta,
    ) -> bool:
        valori = {
            "t": attore.tenant_id, "a": attore.account_id, "s": sede, "d": dispositivo, "ora": ora,
            "emesso": ora + TOLLERANZA_FUTURO, "scade": ora - oltre,
        }  # fmt: skip
        return bool((await conn.execute(_COPERTO, valori)).scalar_one())

    async def _spunta(
        self, sessione: Sessione, dispositivo: uuid.UUID, c: SincComando, s: _Spunta, ricevuta: datetime
    ) -> SincEsito:
        if c.occurred_at > ricevuta + TOLLERANZA_FUTURO:
            return self._esito(c, "rejected", ricevuta, M_ORA)
        ora = min(c.occurred_at.astimezone(UTC), ricevuta)
        async with self.checklist.scrittura(sessione, checklist.A_SPUNTA) as conn:

            async def coperta(attore: identita.Attore, sede: uuid.UUID) -> None:
                if c.to_review:  # dopo il controllo dei doppioni: una gia arrivata si riconosce
                    raise account.ConflittoRisorsa(M_REVOCATO, None, {sede}, checklist.CH_CHECKLIST)
                if not await self._coperta(conn, attore, sede, dispositivo, ora, timedelta(0)):
                    raise account.ConflittoRisorsa(M_TITOLO, None, {sede}, checklist.CH_CHECKLIST)

            fatto = await self.checklist.spunta_senza_rete(
                conn, sessione, c.target_id, s.item_id, s.status, c.client_event_id, (ora, ricevuta), coperta
            )
        if fatto == "applicata":
            return self._esito(c, "applied", ricevuta)
        return self._esito(c, "duplicate", ricevuta, M_SUPERATA if fatto == "superata" else None)

    async def _segnalazione(
        self,
        sessione: Sessione,
        dispositivo: uuid.UUID,
        c: SincComando,
        ricevuta: datetime,
        eventi: list[uuid.UUID],
    ) -> SincEsito:
        modello = segnalazioni.Imprevisto if c.type == segnalazioni.T_IMPREVISTO else segnalazioni.FineTurno
        dati = modello.model_validate(c.payload)
        async with self.visite.scrittura(sessione, A_INVIO) as conn:
            attore, suo = await self._chi_segnala(conn, sessione)
            esito, lavoro = await segnalazioni.registra(
                conn, self.visite, attore, suo, dispositivo, c.client_event_id, dati, c.occurred_at, ricevuta, c.to_review
            )  # fmt: skip
        if lavoro is not None:
            eventi.append(lavoro)
        return self._esito(c, esito, ricevuta)

    async def _correzione(
        self, sessione: Sessione, dispositivo: uuid.UUID, c: SincComando, ricevuta: datetime
    ) -> SincEsito:
        dati = correzioni_domicilio.Correzione.model_validate(c.payload)
        async with self.visite.scrittura(sessione, A_INVIO) as conn:
            attore, suo = await self._chi_segnala(conn, sessione)
            esito = await correzioni_domicilio.registra(
                conn, self.visite, attore, suo, dispositivo, c.client_event_id, c.target_id, dati, c.occurred_at, ricevuta
            )  # fmt: skip
        return self._esito(c, esito, ricevuta)

    async def _messaggio(
        self, sessione: Sessione, dispositivo: uuid.UUID, c: SincComando, ricevuta: datetime
    ) -> SincEsito:
        dati = messaggi.Messaggio.model_validate(c.payload)
        if c.occurred_at > ricevuta + TOLLERANZA_FUTURO:
            return self._esito(c, "rejected", ricevuta, M_ORA)
        async with self.visite.scrittura(sessione, A_INVIO) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione, messaggi.CH_CANALE)
            if op is None:
                raise account.NonConsentito("permesso_negato", None, attore.site_ids, messaggi.CH_CANALE)
            esito = await messaggi.ricevi(
                conn, attore, op, dispositivo, c.client_event_id, c.target_id, dati, c.occurred_at, ricevuta,
                M_REVOCATO if c.to_review else None,
            )  # fmt: skip
        return self._esito(c, esito, ricevuta)

    async def _chi_segnala(
        self, conn: AsyncConnection, sessione: Sessione
    ) -> tuple[identita.Attore, uuid.UUID]:
        attore, _ = await self.visite.operatore_m(conn, sessione, segnalazioni.CH_SEGNALA)
        suo = (
            await conn.execute(_SUO_OPERATORE, {"t": attore.tenant_id, "a": attore.account_id})
        ).scalar_one()
        if suo is None:
            raise account.NonConsentito("permesso_negato", None, attore.site_ids, segnalazioni.CH_SEGNALA)
        return attore, suo

    async def _visita(
        self,
        sessione: Sessione,
        dispositivo: uuid.UUID,
        c: SincComando,
        dati: agenda.AgeEvento,
        ricevuta: datetime,
    ) -> tuple[SincEsito, uuid.UUID | None]:
        """L'esito e, se e nata una registrazione, il suo evento."""
        v = c.target_id
        async with self.visite.scrittura(sessione, A_INVIO) as conn:
            attore, op = await self.visite.operatore_m(conn, sessione, esecuzione.CH_ESECUZIONE)
            t = attore.tenant_id
            firma = (v, dati.action, attore.account_id, dati.reason, dati.note)
            chiave = {"t": t, "cid": c.client_event_id}
            gia = (await conn.execute(agenda._PER_CLIENTE, chiave)).one_or_none()
            if gia is not None:
                uguale = tuple(gia)[1:] == firma
                codice = None if uguale else agenda.M_DUPLICATO
                return self._esito(c, "duplicate" if uguale else "rejected", ricevuta, codice), None
            sospesa = (await conn.execute(_CONFLITTO_PER_CLIENTE, chiave)).one_or_none()
            if sospesa is not None:
                if tuple(sospesa)[1:6] != firma:
                    return self._esito(c, "rejected", ricevuta, agenda.M_DUPLICATO), None
                return self._esito(c, "conflict", ricevuta, sospesa[6], sospesa[0]), None
            suo = op or (await conn.execute(_SUO_OPERATORE, {"t": t, "a": attore.account_id})).scalar_one()
            riga = (await conn.execute(_VISITA, {"t": t, "v": v, "op": suo})).one_or_none()
            if riga is None or suo is None or not riga[3]:  # mai stata sua, di un'altra azienda o inesistente
                await self._traccia(conn, attore, v, None, visite.M_NON_TROVATA)
                return self._esito(c, "rejected", ricevuta, visite.M_NON_TROVATA), None
            sede = riga[0]
            try:
                # un conflitto annulla solo cio che il comando aveva scritto: la riga da controllare resta in questa transazione
                async with conn.begin_nested():
                    if c.to_review:
                        raise _DaControllare(M_REVOCATO)
                    accaduto = await self._accaduto(conn, attore, sede, dispositivo, c, ricevuta)
                    evento, ripetuta = await self.agenda.applica(conn, attore, op, v, dati, accaduto)
                return self._esito(
                    c, "duplicate" if ripetuta else "applied", ricevuta
                ), None if ripetuta else evento
            except _DaControllare as exc:
                codice = exc.codice
            except account.NonAutenticato:
                raise
            except IntegrityError as exc:
                # una regola del database che il controllo qui sopra non aveva visto: il fatto si conserva, non si ripete all'infinito
                log.error(
                    "sync_registrazione_rifiutata_dal_database comando=%s stato=%s",
                    c.client_event_id,
                    _stato_sql(exc),
                )
                codice = agenda.M_CAMBIATA
            except account.ErroreAccount as exc:
                # era sua: tolta dal giro, passata ad altri o a un'altra sede
                codice = (
                    M_NON_ASSEGNATA if exc.motivo in (visite.M_NON_TROVATA, "permesso_negato") else exc.motivo
                )
            if codice not in CODICI_CONFLITTO:
                await self._traccia(conn, attore, v, sede, codice)
                return self._esito(c, "rejected", ricevuta, codice), None
            if codice == agenda.M_NON_AMMESSA and await self._gia_registrata(
                conn, attore, v, dati, c.occurred_at
            ):
                return self._esito(c, "duplicate", ricevuta, M_GIA), None
            nuovo = {
                "id": uuid.uuid4(), "t": t, "s": sede, "v": v, "op": suo, "a": attore.account_id, "d": dispositivo,
                "cid": c.client_event_id, "tipo": dati.action, "motivo": dati.reason, "nota": dati.note,
                "ora": c.occurred_at, "ricevuta": ricevuta, "codice": codice,
            }  # fmt: skip
            creato = (await conn.execute(_CONFLITTO_CREA, nuovo)).scalar_one_or_none()
            if creato is None:  # lo stesso invio, in parallelo
                sospesa = (await conn.execute(_CONFLITTO_PER_CLIENTE, chiave)).one()
                if tuple(sospesa)[1:6] != firma:
                    return self._esito(c, "rejected", ricevuta, agenda.M_DUPLICATO), None
                return self._esito(c, "conflict", ricevuta, sospesa[6], sospesa[0]), None
            await self._traccia(conn, attore, v, sede, codice)
            return self._esito(c, "conflict", ricevuta, codice, creato), None

    async def _accaduto(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        dispositivo: uuid.UUID,
        c: SincComando,
        ricevuta: datetime,
    ) -> agenda.Accaduto:
        """L'istante riportato all'ora del server, se e credibile e il telefono allora poteva lavorare senza rete."""
        if c.occurred_at > ricevuta + TOLLERANZA_FUTURO:
            raise _DaControllare(M_ORA)
        ora = min(c.occurred_at.astimezone(UTC), ricevuta)
        _, stato, ultima, _, autore = (
            await conn.execute(_VISITA, {"t": attore.tenant_id, "v": c.target_id, "op": None})
        ).one()
        oltre = CHIUSURA_OLTRE_TITOLO if stato in esecuzione.APERTE else timedelta(0)
        if not await self._coperta(conn, attore, sede, dispositivo, ora, oltre):
            raise _DaControllare(M_TITOLO)
        possibile = (stato, AZIONI[c.type]) in esecuzione.TRANSIZIONI
        # un collega ha registrato il passo prima un po' piu tardi: e la stessa squadra, l'ora si allinea alla sua (`applica`)
        tolleranza = TOLLERANZA_ORDINE if autore == attore.account_id else STESSA_AZIONE
        if possibile and ultima is not None and ora < ultima - tolleranza:
            raise _DaControllare(M_ORA)
        return agenda.Accaduto(ora, dispositivo, c.agreement_revision)

    @staticmethod
    async def _gia_registrata(
        conn: AsyncConnection,
        attore: identita.Attore,
        visita: uuid.UUID,
        dati: agenda.AgeEvento,
        ora: datetime,
    ) -> bool:
        """Un collega della squadra ha gia registrato la stessa cosa, piu o meno alla stessa ora."""
        valori = {
            "t": attore.tenant_id, "v": visita, "tipo": dati.action, "a": attore.account_id, "motivo": dati.reason,
            "da": ora - STESSA_AZIONE, "fino": ora + STESSA_AZIONE,
        }  # fmt: skip
        return bool((await conn.execute(_STESSA_AZIONE, valori)).scalar_one())

    async def _traccia(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        visita: uuid.UUID,
        sede: uuid.UUID | None,
        codice: str,
    ) -> None:
        evento = account.evento_audit(
            attore,
            A_CONFLITTO,
            "negato",
            visita,
            [sede] if sede else [],
            codice,
            oggetto=esecuzione.CH_ESECUZIONE,
            tipo="visita",
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    # --- hub -------------------------------------------------------------------------------------------------------

    async def elenco(self, sede: sedi.SedeAttiva, stato: Literal["aperto", "controllato"]) -> SincConflitti:
        async with self.visite.scrittura(sede.sessione, A_ELENCO) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await sedi.verifica_in(conn, sede, ora)
            if not permessi.consentito(attore, visite.CH_CALENDARIO, s):
                raise account.NonConsentito("permesso_negato", None, {s}, visite.CH_CALENDARIO)
            p = {"t": attore.tenant_id, "s": s}
            righe = (await conn.execute(_ELENCO, {**p, "stato": stato, "lim": LIMITE_PAGINA})).all()
            aperti = (await conn.execute(APERTI, p)).scalar_one()
            return SincConflitti(items=[_pubblica(r) for r in righe], open_count=aperti, as_of=ora)

    async def controlla(
        self,
        sede: sedi.SedeAttiva,
        conflitto: uuid.UUID,
        dati: SincControllo,
        verifica: Callable[[AsyncConnection], Awaitable[identita.Attore]],
    ) -> SincConflitto:
        async with self.visite.scrittura(sede.sessione, A_CONTROLLA) as conn:
            ora, s = self.orologio(), sede.site_id
            attore = await verifica(conn)  # TOCTOU
            # la risposta contiene la registrazione, nota compresa: serve anche il permesso di vederla
            for ch in (visite.CH_CALENDARIO, CH_RETTIFICA):
                if not permessi.consentito(attore, ch, s):
                    raise account.NonConsentito("permesso_negato", conflitto, {s}, ch)
            p = {"t": attore.tenant_id, "s": s, "i": conflitto}
            stato = (await conn.execute(_BLOCCA_CONFLITTO, p)).scalar_one_or_none()
            if stato is None:
                raise account.NonTrovato(M_CONFLITTO, None, {s}, CH_RETTIFICA)
            if stato != "aperto":
                raise GiaControllata(M_CONTROLLATA, conflitto, {s}, CH_RETTIFICA)
            await conn.execute(
                _CONTROLLA,
                {
                    "t": attore.tenant_id,
                    "i": conflitto,
                    "esito": dati.resolution,
                    "ora": ora,
                    "a": attore.account_id,
                },
            )
            evento = account.evento_audit(
                attore,
                A_CONTROLLA,
                "consentito",
                conflitto,
                [s],
                dati.resolution,
                oggetto=CH_RETTIFICA,
                tipo=TIPO,
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            return _pubblica((await conn.execute(_PER_ID, p)).one())
