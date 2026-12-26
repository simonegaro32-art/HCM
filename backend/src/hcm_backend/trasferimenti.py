"""Sede principale e trasferimenti a richiesta e risposta (W-STA-002; REQ-STA-002, CA-STA-002-01, TV-STA-002).

HCM-07 DAT-010 (`operator_site_assignment`), HCM-03 BR-ORG-003 (una sola sede operativa corrente) e SC-03-03,
HCM-04 SV-05, HCM-02 INT-09, HCM-08 API-008 (`site-assignments`); PER-029 `operativo.operatori.gestire`
(D `A*`, A `S`, O `-`). DEC-72 (trasferimento a richiesta e risposta); scelte provvisorie A, B, C della
scheda al titolare del 2026-12-12 (`docs/m05/pacchetti/W-STA-002.md`), da confermare.

Modello: la sede principale e `operator.main_site_id` (immutabile, fallback). Un'assegnazione TEMPORANEA
(`[inizio, fine)`, fine obbligatoria, nessuna durata massima: scelta B) sposta la sede EFFETTIVA nella sede di
destinazione dello stesso tenant; un operatore ha una sola sede operativa in ogni istante (EXCLUDE sul
database, 23P01 -> 409 `periodo_sovrapposto`). Un trasferimento interaziendale e impossibile per costruzione
(FK composte) e rifiutato in API.

Due vie per creare un'assegnazione, entrambe nella stessa transazione e con advisory lock per (azienda,
sede) sulle due sedi in ordine stabile:
- DIRETTA (`POST S/operators/{id}/site-assignments`, S = origine): serve PER-029 su ENTRAMBE le sedi,
  altrimenti 403 senza effetti.
- A RICHIESTA (`POST S/transfer-requests`, S = destinazione): la destinazione chiede un operatore preciso
  (`operator_id`, della sede di origine) oppure una FIGURA (`qualification_id`: l'origine sceglie l'operatore
  all'accettazione). L'origine (S = origine, PER-029 sull'origine) accetta o rifiuta; la destinazione ritira.
  Stati `in_attesa`, `accettata`, `rifiutata`, `ritirata`; `scaduta` e CALCOLATO in lettura (fine del periodo
  passata). Da uno stato finale 409 `transizione_non_valida`; richiesta scaduta 409 `richiesta_scaduta`.
  Nessun testo libero e nessun motivo di rifiuto (scelta C). L'accettazione crea l'assegnazione NELLA STESSA
  transazione; se l'inizio e gia passato l'assegnazione parte dall'accettazione (audit
  `inizio_dall_accettazione`; nella via diretta `inizio_da_adesso`). Per figura la qualifica deve essere
  ancora attiva nel catalogo (422 `qualifica_non_disponibile`) e l'operatore scelto attivo, della sede di
  origine e con la qualifica attiva per tutto il periodo (`idoneita.qualifiche_attive` ai confini);
  altrimenti 422 `operatore_non_idoneo`, senza effetti.
- Chiusura anticipata o annullamento (`POST .../site-assignments/{id}/end`, If-Match): chi gestisce l'origine
  O la destinazione (scelta A). Prima dell'inizio l'assegnazione si ANNULLA; dopo, la fine si anticipa a
  adesso (mai sotto `now()`, trigger); un'assegnazione terminata, annullata o conclusa non si tocca (409).

Letture: i candidati (`GET S/transfer-candidates?origin_site_id=`, S = destinazione) espongono SOLO id,
codice, nome, cognome e qualifiche ATTIVE (al giorno locale della sede di destinazione, catalogo attivo)
degli operatori ATTIVI della sede di origine: l'esposizione fra
sedi della stessa azienda e voluta da DEC-72 e non va oltre questi campi. Ogni lettura e scrittura e
consentita solo con PER-029 sulla sede del percorso (deny per sede compresi); una risorsa non della sede e
come inesistente (404 uniforme).

Effetti: audit con soli codici e UUID (mai nomi), outbox `trasferimento_*` su `site:<origine>` e
`site:<destinazione>` con soli id e versione, e l'elenco degli account Operatore dell'operatore: il
chiamante (`main`) rivaluta i loro WebSocket dopo il commit (`rivaluta_ws`, W-STA-002 p. 8). L'ambito
dell'account Operatore e derivato dal tempo (`identita.ambito_operatore`): nessun job, nessuna revisione.
"""

from __future__ import annotations

import json
import uuid
import zoneinfo
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, idoneita, permessi, rivalutazione, sedi
from hcm_backend.operatori import CH_OPERATORI
from hcm_backend.realtime import Sessione

A_ASSEGNAZIONI_ELENCO = "trasferimenti.assegnazioni_elenco"
A_ASSEGNAZIONE_CREA = "trasferimenti.assegnazione_crea"
A_ASSEGNAZIONE_TERMINA = "trasferimenti.assegnazione_termina"
A_RICHIESTE_ELENCO = "trasferimenti.richieste_elenco"
A_RICHIESTA_CREA = "trasferimenti.richiesta_crea"
A_RICHIESTA_ACCETTA = "trasferimenti.richiesta_accetta"
A_RICHIESTA_RIFIUTA = "trasferimenti.richiesta_rifiuta"
A_RICHIESTA_RITIRA = "trasferimenti.richiesta_ritira"
A_CANDIDATI_ELENCO = "trasferimenti.candidati_elenco"
TIPO = "operator_transfer"

M_OPERATORE = "operatore_non_disponibile"
M_SEDE = "sede_non_disponibile"
M_RICHIESTA = "richiesta_non_disponibile"
M_ASSEGNAZIONE = "assegnazione_non_disponibile"
M_NON_IDONEO = "operatore_non_idoneo"
M_QUALIFICA = "qualifica_non_disponibile"
M_PERIODO = "periodo_non_valido"
M_SEDE_NON_VALIDA = "sede_non_valida"
M_PERIODO_SOVRAPPOSTO = "periodo_sovrapposto"
M_RICHIESTA_SCADUTA = "richiesta_scaduta"
M_STATO = "stato_cambiato"
INIZIO_ACCETTAZIONE = "inizio_dall_accettazione"
INIZIO_DA_ADESSO = "inizio_da_adesso"  # trasferimento DIRETTO con inizio passato: parte da adesso

LIMITE_PAGINA = 100
StatoRichiesta = Literal["in_attesa", "accettata", "rifiutata", "ritirata", "scaduta"]
StatoAssegnazione = Literal["programmata", "in_corso", "conclusa", "annullata"]
Direzione = Literal["in", "out"]


class PeriodoSovrapposto(account.ConflittoRisorsa):
    """409: l'operatore ha gia un'assegnazione che si sovrappone al periodo (BR-ORG-003, SQLSTATE 23P01)."""

    voce = (M_PERIODO_SOVRAPPOSTO, "Periodo sovrapposto a un altro trasferimento")


class RichiestaScaduta(account.ConflittoRisorsa):
    """409: la richiesta e ancora in attesa ma il suo periodo e finito."""

    voce = (M_RICHIESTA_SCADUTA, "Richiesta di trasferimento scaduta")


# --- Modelli di ingresso -----------------------------------------------------------------------------


class _Periodo(BaseModel):
    model_config = ConfigDict(extra="forbid")

    starts_at: AwareDatetime
    ends_at: AwareDatetime

    @model_validator(mode="after")
    def _ordine(self) -> _Periodo:
        if not self.starts_at < self.ends_at:
            raise ValueError("inizio dopo la fine")
        return self


class NuovaAssegnazione(_Periodo):
    """Corpo di `POST S/operators/{id}/site-assignments`: S e l'origine; la fine e obbligatoria."""

    destination_site_id: uuid.UUID


class NuovaRichiesta(_Periodo):
    """Corpo di `POST S/transfer-requests`: S e la destinazione. ESATTAMENTE uno fra `operator_id` (persona
    della sede di origine) e `qualification_id` (figura: l'origine sceglie l'operatore)."""

    origin_site_id: uuid.UUID
    operator_id: uuid.UUID | None = None
    qualification_id: uuid.UUID | None = None

    @model_validator(mode="after")
    def _persona_o_figura(self) -> NuovaRichiesta:
        if (self.operator_id is None) == (self.qualification_id is None):
            raise ValueError("persona o figura: uno solo")
        return self


class AccettaRichiesta(BaseModel):
    """Corpo di `POST S/transfer-requests/{id}/accept`: `operator_id` serve (e solo) per una richiesta di
    FIGURA; per una richiesta di persona e vietato."""

    model_config = ConfigDict(extra="forbid")

    operator_id: uuid.UUID | None = None


# --- Modelli di uscita -------------------------------------------------------------------------------


class AssegnazionePubblica(BaseModel):
    id: uuid.UUID
    operator_id: uuid.UUID
    origin_site_id: uuid.UUID
    destination_site_id: uuid.UUID
    starts_at: datetime
    ends_at: datetime
    state: StatoAssegnazione
    ended_early: bool
    request_id: uuid.UUID | None
    approved_by: uuid.UUID
    approved_at: datetime
    ended_early_at: datetime | None
    cancelled_at: datetime | None
    version: int


class ElencoAssegnazioni(BaseModel):
    items: list[AssegnazionePubblica]
    as_of: datetime


class RichiestaPubblica(BaseModel):
    id: uuid.UUID
    origin_site_id: uuid.UUID
    destination_site_id: uuid.UUID
    operator_id: uuid.UUID | None
    qualification_id: uuid.UUID | None
    starts_at: datetime
    ends_at: datetime
    state: StatoRichiesta
    requested_by: uuid.UUID
    requested_at: datetime
    decided_by: uuid.UUID | None
    decided_at: datetime | None
    assignment_id: uuid.UUID | None
    version: int


class ElencoRichieste(BaseModel):
    items: list[RichiestaPubblica]
    next_cursor: uuid.UUID | None
    as_of: datetime


class EsitoAccettazione(BaseModel):
    request: RichiestaPubblica
    assignment: AssegnazionePubblica


class QualificaCandidato(BaseModel):
    qualification_id: uuid.UUID
    code: str
    label: str


class Candidato(BaseModel):
    """SOLI campi ammessi da DEC-72: id, codice, nome, cognome e qualifiche. Niente stato, sede, account."""

    id: uuid.UUID
    code: str
    first_name: str
    last_name: str
    qualifications: list[QualificaCandidato]


class ElencoCandidati(BaseModel):
    items: list[Candidato]
    next_cursor: uuid.UUID | None
    as_of: datetime


@dataclass(frozen=True)
class Effetti:
    """Esito di una scrittura e account Operatore da rivalutare (WebSocket) dopo il commit."""

    account_ids: tuple[uuid.UUID, ...]


# --- Accesso ai dati ---------------------------------------------------------------------------------

_PERIODO = "tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)')"
_BLOCCA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_SEDE = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
# NO KEY: chi intanto scrive un avviso per l'operatore non aspetta, e non ci si blocca a vicenda (0063)
_OPERATORE = text(
    "SELECT id, main_site_id, status FROM operator WHERE tenant_id = :t AND id = :o FOR NO KEY UPDATE"
)
_OPERATORE_VISIBILE = text(
    "SELECT o.id FROM operator o WHERE o.tenant_id = :t AND o.id = :o AND (o.main_site_id = :s "
    "OR EXISTS (SELECT 1 FROM operator_site_assignment a WHERE a.tenant_id = o.tenant_id "
    "AND a.operator_id = o.id AND a.destination_site_id = :s AND a.cancelled_at IS NULL "
    "AND upper(a.period) > CAST(:ora AS timestamptz)))"
)
_QUALIFICA_ATTIVA = text("SELECT 1 FROM qualification WHERE tenant_id = :t AND id = :q AND active")
_ASSOCIAZIONI = text(
    "SELECT valid_from, valid_to FROM operator_qualification "
    "WHERE tenant_id = :t AND operator_id = :o AND qualification_id = :q"
)
_ACCOUNT_OPERATORE = text(
    "SELECT id FROM account WHERE tenant_id = :t AND operator_id = :o AND status <> 'disattivato' ORDER BY id"
)
_COL_ASS = (
    "a.id, a.operator_id, a.origin_site_id, a.destination_site_id, lower(a.period), upper(a.period), "
    "a.request_id, a.approved_by, a.approved_at, a.ended_early_at, a.cancelled_at, a.version"
)
_ASS_PER_ID = text(
    f"SELECT {_COL_ASS} FROM operator_site_assignment a WHERE a.tenant_id = :t AND a.id = :i"  # noqa: S608
)
_ASS_BLOCCO = text(
    f"SELECT {_COL_ASS} FROM operator_site_assignment a "  # noqa: S608
    "WHERE a.tenant_id = :t AND a.id = :i FOR UPDATE OF a"
)
_ASS_ELENCO = text(
    f"SELECT {_COL_ASS} FROM operator_site_assignment a "  # noqa: S608
    "WHERE a.tenant_id = :t AND a.operator_id = :o AND (a.origin_site_id = :s OR a.destination_site_id = :s) "
    "ORDER BY lower(a.period), a.id"
)
_ASS_CREA = text(
    "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, "  # noqa: S608
    f"period, request_id, approved_by) VALUES (:t, :o, :origine, :destinazione, {_PERIODO}, :req, :by) "
    "RETURNING id"
)
_ASS_ANNULLA = text(
    "UPDATE operator_site_assignment SET cancelled_at = :now, cancelled_by = :by "
    "WHERE tenant_id = :t AND id = :i"
)
_ASS_ANTICIPA = text(
    "UPDATE operator_site_assignment SET period = tstzrange(lower(period), GREATEST(:now, now()), '[)'), "
    "ended_early_at = :now, ended_early_by = :by WHERE tenant_id = :t AND id = :i"
)
_COL_RICH = (
    "r.id, r.destination_site_id, r.origin_site_id, r.operator_id, r.qualification_id, lower(r.period), "
    "upper(r.period), r.state, r.requested_by, r.requested_at, r.decided_by, r.decided_at, r.assignment_id, "
    "r.version"
)
_RICH_PER_ID = text(
    f"SELECT {_COL_RICH} FROM operator_transfer_request r WHERE r.tenant_id = :t AND r.id = :i"  # noqa: S608
)
_RICH_BLOCCO = text(
    f"SELECT {_COL_RICH} FROM operator_transfer_request r "  # noqa: S608
    "WHERE r.tenant_id = :t AND r.id = :i FOR UPDATE OF r"
)
_RICH_ELENCO = text(
    f"SELECT {_COL_RICH} FROM operator_transfer_request r WHERE r.tenant_id = :t "  # noqa: S608
    "AND ((CAST(:direzione AS text) = 'in' AND r.origin_site_id = :s) "
    "OR (CAST(:direzione AS text) = 'out' AND r.destination_site_id = :s) "
    "OR (CAST(:direzione AS text) IS NULL AND (r.origin_site_id = :s OR r.destination_site_id = :s))) "
    "AND (CAST(:stato AS text) IS NULL OR CASE WHEN r.state = 'in_attesa' "
    "AND upper(r.period) <= CAST(:ora AS timestamptz) THEN 'scaduta' ELSE r.state END "
    "= CAST(:stato AS text)) "
    "AND (CAST(:cursore AS uuid) IS NULL OR r.id > CAST(:cursore AS uuid)) ORDER BY r.id LIMIT :limite"
)
_RICH_CREA = text(
    "INSERT INTO operator_transfer_request (tenant_id, destination_site_id, origin_site_id, operator_id, "  # noqa: S608
    f"qualification_id, period, requested_by) VALUES (:t, :destinazione, :origine, :o, :q, {_PERIODO}, :by) "
    "RETURNING id"
)
_RICH_DECIDI = text(
    "UPDATE operator_transfer_request SET state = :stato, decided_by = :by, decided_at = :now, "
    "assignment_id = :ass WHERE tenant_id = :t AND id = :i"
)
_CANDIDATI = text(
    "SELECT o.id, o.code, o.first_name, o.last_name FROM operator o "
    "WHERE o.tenant_id = :t AND o.main_site_id = :origine AND o.status = 'attivo' "
    "AND (CAST(:qualifica AS uuid) IS NULL OR EXISTS (SELECT 1 FROM operator_qualification q "
    "WHERE q.tenant_id = o.tenant_id AND q.operator_id = o.id "
    "AND q.qualification_id = CAST(:qualifica AS uuid) AND q.valid_from <= :oggi "
    "AND (q.valid_to IS NULL OR q.valid_to > :oggi) "
    "AND EXISTS (SELECT 1 FROM qualification c WHERE c.tenant_id = q.tenant_id "
    "AND c.id = q.qualification_id AND c.active))) "
    "AND (CAST(:cursore AS uuid) IS NULL OR o.id > CAST(:cursore AS uuid)) ORDER BY o.id LIMIT :limite"
)
_QUALIFICHE_APERTE = text(
    "SELECT oq.operator_id, oq.qualification_id, q.code, q.label FROM operator_qualification oq "
    "JOIN qualification q ON q.tenant_id = oq.tenant_id AND q.id = oq.qualification_id AND q.active "
    "WHERE oq.tenant_id = :t AND oq.operator_id = ANY(:ids) AND oq.valid_from <= :oggi "
    "AND (oq.valid_to IS NULL OR oq.valid_to > :oggi) "
    "ORDER BY lower(q.code), q.id"
).bindparams(bindparam("ids", type_=ARRAY(UUID(as_uuid=True))))
_OUTBOX = text(
    "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload, ambito) "
    "VALUES (:t, :tipo, :agg, CAST(:payload AS jsonb), :ambito)"
)


def _stato_assegnazione(
    inizio: datetime, fine: datetime, annullata: bool, adesso: datetime
) -> StatoAssegnazione:
    if annullata:
        return "annullata"
    if adesso < inizio:
        return "programmata"
    return "in_corso" if adesso < fine else "conclusa"


def _assegnazione(r: Any, adesso: datetime) -> AssegnazionePubblica:
    return AssegnazionePubblica(
        id=r[0],
        operator_id=r[1],
        origin_site_id=r[2],
        destination_site_id=r[3],
        starts_at=r[4],
        ends_at=r[5],
        state=_stato_assegnazione(r[4], r[5], r[10] is not None, adesso),
        ended_early=r[9] is not None,
        request_id=r[6],
        approved_by=r[7],
        approved_at=r[8],
        ended_early_at=r[9],
        cancelled_at=r[10],
        version=int(r[11]),
    )


def _richiesta(r: Any, adesso: datetime) -> RichiestaPubblica:
    stato: StatoRichiesta = "scaduta" if r[7] == "in_attesa" and r[6] <= adesso else r[7]
    return RichiestaPubblica(
        id=r[0],
        destination_site_id=r[1],
        origin_site_id=r[2],
        operator_id=r[3],
        qualification_id=r[4],
        starts_at=r[5],
        ends_at=r[6],
        state=stato,
        requested_by=r[8],
        requested_at=r[9],
        decided_by=r[10],
        decided_at=r[11],
        assignment_id=r[12],
        version=int(r[13]),
    )


def periodo_coperto(
    profilo: idoneita.ProfiloOperatore,
    qualifica: uuid.UUID,
    inizio: datetime,
    fine: datetime,
    fuso: zoneinfo.ZoneInfo,
) -> bool:
    """La qualifica e attiva in OGNI giorno locale del periodo `[inizio, fine)` (estremo finale escluso).

    Riusa `idoneita.qualifiche_attive` (l'oracolo): lo stato cambia solo ai confini delle associazioni
    (`valid_from`, `valid_to`), quindi basta valutarlo nel primo giorno e in ogni confine che cade nel
    periodo; il costo non dipende dalla durata del trasferimento."""
    primo = inizio.astimezone(fuso).date()
    ultimo = (fine - timedelta(microseconds=1)).astimezone(fuso).date()
    giorni: set[date] = {primo}
    for q in profilo.qualifiche:
        for confine in (q.valid_from, q.valid_to):
            if confine is not None and primo < confine <= ultimo:
                giorni.add(confine)
    return all(qualifica in idoneita.qualifiche_attive(profilo, g) for g in giorni)


# --- Servizio ----------------------------------------------------------------------------------------


class ServizioTrasferimenti:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    @asynccontextmanager
    async def scrittura(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        """Transazione di una scrittura: audit di ogni negazione dopo il rollback e contesto RLS. Il gestore
        RILEGGE la sede con `sedi.verifica_in` su questa connessione prima di scrivere (TOCTOU)."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    @asynccontextmanager
    async def lettura(
        self, sede: sedi.SedeAttiva, azione: str
    ) -> AsyncIterator[tuple[AsyncConnection, identita.Attore]]:
        """Transazione di una lettura: guardia di sede riletta nella transazione e PER-029 sulla sede."""
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            yield conn, attore

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID, *altre: uuid.UUID) -> None:
        """PER-029 su OGNI sede indicata (deny per sede compresi), altrimenti 403 senza effetti."""
        tutte = {sede, *altre}
        if not all(permessi.consentito(attore, CH_OPERATORI, s) for s in tutte):
            raise account.NonConsentito("permesso_negato", None, tutte, CH_OPERATORI)

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        bersaglio: uuid.UUID | None,
        sede: uuid.UUID,
        motivo: str = "",
    ) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", bersaglio, [sede], motivo, oggetto=CH_OPERATORI, tipo=TIPO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    @staticmethod
    async def _blocca(conn: AsyncConnection, attore: identita.Attore, *sedi_: uuid.UUID) -> None:
        """Advisory lock per (azienda, sede) sulle sedi indicate, in ordine stabile (nessun deadlock)."""
        for s in sorted({str(x) for x in sedi_}):
            await conn.execute(_BLOCCA, {"chiave": f"trasferimenti:{attore.tenant_id}:{s}"})

    @staticmethod
    async def _evento(
        conn: AsyncConnection,
        attore: identita.Attore,
        tipo: str,
        aggregato: uuid.UUID,
        versione: int,
        *sedi_: uuid.UUID,
    ) -> None:
        """Outbox `trasferimento_*` su ciascuna sede: SOLI id e versione, mai nomi."""
        for s in sorted({str(x) for x in sedi_}):
            await conn.execute(
                _OUTBOX,
                {
                    "t": attore.tenant_id,
                    "tipo": tipo,
                    "agg": aggregato,
                    "payload": json.dumps({"versione": versione}),
                    "ambito": f"site:{s}",
                },
            )

    @staticmethod
    async def _account(conn: AsyncConnection, attore: identita.Attore, operatore: uuid.UUID) -> Effetti:
        righe = await conn.execute(_ACCOUNT_OPERATORE, {"t": attore.tenant_id, "o": operatore})
        return Effetti(tuple(r[0] for r in righe))

    @staticmethod
    async def _fuso(conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID) -> zoneinfo.ZoneInfo:
        riga = (await conn.execute(_SEDE, {"t": attore.tenant_id, "s": sede})).scalar_one_or_none()
        if riga is None:  # inesistente o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_SEDE, None, {sede}, CH_OPERATORI)
        return zoneinfo.ZoneInfo(str(riga))

    @staticmethod
    def _periodo_futuro(adesso: datetime, fine: datetime, sede: uuid.UUID) -> None:
        if fine <= adesso:
            raise account.RichiestaNonValida(M_PERIODO, None, {sede}, CH_OPERATORI, "ends_at")

    @staticmethod
    def _mappa(exc: IntegrityError, bersaglio: uuid.UUID | None, sede: uuid.UUID) -> account.ErroreAccount:
        """Mai un 500: sovrapposizione 23P01 -> 409 `periodo_sovrapposto`; vincoli violati nel frattempo
        (23503, 23514) -> 409 `stato_cambiato`, tranne il periodo non valido (422)."""
        sqlstate = getattr(exc.orig, "sqlstate", None)
        vincolo = str(getattr(getattr(exc.orig, "diag", None), "constraint_name", None) or "")
        if sqlstate == "23P01":
            return PeriodoSovrapposto(M_PERIODO_SOVRAPPOSTO, bersaglio, {sede}, CH_OPERATORI)
        if sqlstate == "23514" and vincolo.endswith("_periodo"):
            return account.RichiestaNonValida(M_PERIODO, bersaglio, {sede}, CH_OPERATORI, "ends_at")
        if sqlstate in ("23503", "23514"):
            return account.TransizioneNonValida(M_STATO, bersaglio, {sede})
        raise exc

    # -- letture ---------------------------------------------------------------------------------

    async def elenco_assegnazioni(self, sede: sedi.SedeAttiva, operatore: uuid.UUID) -> ElencoAssegnazioni:
        """`GET S/operators/{id}/site-assignments`: le assegnazioni dell'operatore che toccano la sede S.
        L'operatore deve essere della sede (principale) o ricevuto da essa (corrente o futuro)."""
        async with self.lettura(sede, A_ASSEGNAZIONI_ELENCO) as (conn, attore):
            adesso = self.orologio()
            visibile = await conn.execute(
                _OPERATORE_VISIBILE, {"t": attore.tenant_id, "o": operatore, "s": sede.site_id, "ora": adesso}
            )
            if visibile.first() is None:  # inesistente, di un'altra sede o azienda: lo stesso 404
                raise account.NonTrovato(M_OPERATORE, None, {sede.site_id}, CH_OPERATORI)
            righe = (
                await conn.execute(_ASS_ELENCO, {"t": attore.tenant_id, "o": operatore, "s": sede.site_id})
            ).all()
        return ElencoAssegnazioni(items=[_assegnazione(r, adesso) for r in righe], as_of=adesso)

    async def elenco_richieste(
        self,
        sede: sedi.SedeAttiva,
        *,
        direzione: Direzione | None,
        stato: StatoRichiesta | None,
        cursore: uuid.UUID | None,
        limite: int,
    ) -> ElencoRichieste:
        """`GET S/transfer-requests`: `in` = richieste ALLA sede (S e l'origine, da decidere), `out` =
        richieste DELLA sede (S e la destinazione); senza `direction` entrambe. `scaduta` e calcolato."""
        limite = max(1, min(limite, LIMITE_PAGINA))
        async with self.lettura(sede, A_RICHIESTE_ELENCO) as (conn, attore):
            adesso = self.orologio()
            righe = (
                await conn.execute(
                    _RICH_ELENCO,
                    {
                        "t": attore.tenant_id,
                        "s": sede.site_id,
                        "direzione": direzione,
                        "stato": stato,
                        "ora": adesso,
                        "cursore": cursore,
                        "limite": limite + 1,
                    },
                )
            ).all()
        pagina = righe[:limite]
        return ElencoRichieste(
            items=[_richiesta(r, adesso) for r in pagina],
            next_cursor=pagina[-1][0] if len(righe) > limite else None,
            as_of=adesso,
        )

    async def candidati(
        self,
        sede: sedi.SedeAttiva,
        origine: uuid.UUID,
        *,
        qualifica: uuid.UUID | None,
        cursore: uuid.UUID | None,
        limite: int,
    ) -> ElencoCandidati:
        """`GET S/transfer-candidates?origin_site_id=` (S = destinazione): gli operatori ATTIVI della sede di
        origine, con SOLI id, codice, nome, cognome e qualifiche aperte (esposizione voluta da DEC-72)."""
        limite = max(1, min(limite, LIMITE_PAGINA))
        async with self.lettura(sede, A_CANDIDATI_ELENCO) as (conn, attore):
            if origine == sede.site_id:
                raise account.RichiestaNonValida(
                    M_SEDE_NON_VALIDA, None, {sede.site_id}, CH_OPERATORI, "origin_site_id"
                )
            await self._fuso(conn, attore, origine)  # inesistente o di un'altra azienda: 404 uniforme
            # qualifiche ATTIVE al giorno locale della sede di DESTINAZIONE (stessa semantica di
            # `idoneita.qualifiche_attive`: valid_from <= oggi < valid_to, qualifica di catalogo attiva)
            fuso = await self._fuso(conn, attore, sede.site_id)
            oggi = self.orologio().astimezone(fuso).date()
            righe = (
                await conn.execute(
                    _CANDIDATI,
                    {
                        "t": attore.tenant_id,
                        "origine": origine,
                        "qualifica": qualifica,
                        "oggi": oggi,
                        "cursore": cursore,
                        "limite": limite + 1,
                    },
                )
            ).all()
            pagina = righe[:limite]
            qualifiche: dict[uuid.UUID, list[QualificaCandidato]] = {}
            if pagina:
                for q in await conn.execute(
                    _QUALIFICHE_APERTE, {"t": attore.tenant_id, "ids": [r[0] for r in pagina], "oggi": oggi}
                ):
                    qualifiche.setdefault(q[0], []).append(
                        QualificaCandidato(qualification_id=q[1], code=str(q[2]), label=str(q[3]))
                    )
            await self._audit(conn, attore, A_CANDIDATI_ELENCO, None, sede.site_id)
            adesso = self.orologio()
        return ElencoCandidati(
            items=[
                Candidato(
                    id=r[0],
                    code=str(r[1]),
                    first_name=str(r[2]),
                    last_name=str(r[3]),
                    qualifications=qualifiche.get(r[0], []),
                )
                for r in pagina
            ],
            next_cursor=pagina[-1][0] if len(righe) > limite else None,
            as_of=adesso,
        )

    # -- scritture (nella transazione del chiamante, dopo `sedi.verifica_in`) ----------------------

    async def _operatore_idoneo(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        origine: uuid.UUID,
        operatore: uuid.UUID,
    ) -> None:
        """L'operatore (riga bloccata) e della sede di ORIGINE ed e attivo: altrimenti 422
        `operatore_non_idoneo` (stesso codice per inesistente, di un'altra sede o azienda e non attivo)."""
        riga = (await conn.execute(_OPERATORE, {"t": attore.tenant_id, "o": operatore})).one_or_none()
        if riga is None or riga[1] != origine or riga[2] != "attivo":
            raise account.RichiestaNonValida(M_NON_IDONEO, operatore, {sede}, CH_OPERATORI, "operator_id")

    async def assegna(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        dati: NuovaAssegnazione,
    ) -> tuple[AssegnazionePubblica, Effetti]:
        """`POST S/operators/{id}/site-assignments` (S = origine): assegnazione DIRETTA. Serve PER-029 su
        ENTRAMBE le sedi (403 senza effetti), una destinazione della stessa azienda e un periodo sensato."""
        destinazione = dati.destination_site_id
        self._consentito(attore, sede, destinazione)  # prima di ogni lettura: nessun effetto senza permesso
        if destinazione == sede:
            raise account.RichiestaNonValida(
                M_SEDE_NON_VALIDA, None, {sede}, CH_OPERATORI, "destination_site_id"
            )
        adesso = self.orologio()
        self._periodo_futuro(adesso, dati.ends_at, sede)
        await self._fuso(conn, attore, destinazione)
        await self._blocca(conn, attore, sede, destinazione)
        # l'operatore e della sede principale S (altrimenti e come inesistente), attivo
        riga = (await conn.execute(_OPERATORE, {"t": attore.tenant_id, "o": operatore})).one_or_none()
        if riga is None or riga[1] != sede:
            raise account.NonTrovato(M_OPERATORE, None, {sede}, CH_OPERATORI)
        if riga[2] != "attivo":
            raise account.RichiestaNonValida(M_NON_IDONEO, operatore, {sede}, CH_OPERATORI, "operator_id")
        inizio = max(dati.starts_at, adesso)
        try:
            nuova = (
                await conn.execute(
                    _ASS_CREA,
                    {
                        "t": attore.tenant_id,
                        "o": operatore,
                        "origine": sede,
                        "destinazione": destinazione,
                        "da": inizio,
                        "a": dati.ends_at,
                        "req": None,
                        "by": attore.account_id,
                    },
                )
            ).scalar_one()
        except IntegrityError as exc:
            raise self._mappa(exc, operatore, sede) from exc
        riga_ass = (await conn.execute(_ASS_PER_ID, {"t": attore.tenant_id, "i": nuova})).one()
        motivo = INIZIO_DA_ADESSO if inizio > dati.starts_at else ""
        await self._audit(conn, attore, A_ASSEGNAZIONE_CREA, nuova, sede, motivo)
        await self._evento(
            conn, attore, "trasferimento_assegnato", nuova, int(riga_ass[11]), sede, destinazione
        )
        await rivalutazione.trasferimento_cambiato(
            conn, attore, sede, (sede, destinazione), nuova, adesso, operatore, inizio, dati.ends_at
        )
        return _assegnazione(riga_ass, adesso), await self._account(conn, attore, operatore)

    async def termina(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        assegnazione: uuid.UUID,
        versione: int,
    ) -> tuple[AssegnazionePubblica, Effetti]:
        """`POST S/operators/{id}/site-assignments/{aid}/end`: chiude in anticipo (dopo l'inizio) o ANNULLA
        (prima dell'inizio). S e l'origine O la destinazione (scelta A). `If-Match` = versione."""
        self._consentito(attore, sede)
        adesso = self.orologio()
        letta = (await conn.execute(_ASS_PER_ID, {"t": attore.tenant_id, "i": assegnazione})).one_or_none()
        if letta is None or letta[1] != operatore or sede not in (letta[2], letta[3]):
            raise account.NonTrovato(M_ASSEGNAZIONE, None, {sede}, CH_OPERATORI)
        await self._blocca(conn, attore, letta[2], letta[3])
        riga = (await conn.execute(_ASS_BLOCCO, {"t": attore.tenant_id, "i": assegnazione})).one()
        if int(riga[11]) != versione:
            raise account.VersioneDiversa("versione_diversa", assegnazione, {sede}, CH_OPERATORI)
        if (
            riga[9] is not None or riga[10] is not None or adesso >= riga[5]
        ):  # terminata, annullata o conclusa
            raise account.TransizioneNonValida("transizione_non_valida", assegnazione, {sede})
        parametri = {"t": attore.tenant_id, "i": assegnazione, "now": adesso, "by": attore.account_id}
        annulla = adesso <= riga[4]
        try:
            await conn.execute(_ASS_ANNULLA if annulla else _ASS_ANTICIPA, parametri)
        except IntegrityError as exc:
            raise self._mappa(exc, assegnazione, sede) from exc
        dopo = (await conn.execute(_ASS_PER_ID, {"t": attore.tenant_id, "i": assegnazione})).one()
        await self._audit(
            conn, attore, A_ASSEGNAZIONE_TERMINA, assegnazione, sede, "annullata" if annulla else ""
        )
        await self._evento(
            conn,
            attore,
            "trasferimento_annullato" if annulla else "trasferimento_terminato",
            assegnazione,
            int(dopo[11]),
            letta[2],
            letta[3],
        )
        await rivalutazione.trasferimento_cambiato(
            conn,
            attore,
            sede,
            (letta[2], letta[3]),
            assegnazione,
            adesso,
            operatore,
            riga[4],
            riga[5],
            letta[2],
        )
        return _assegnazione(dopo, adesso), await self._account(conn, attore, operatore)

    async def crea_richiesta(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, dati: NuovaRichiesta
    ) -> RichiestaPubblica:
        """`POST S/transfer-requests` (S = destinazione): per persona o per figura. L'origine e un'altra sede
        della stessa azienda (404 uniforme se inesistente o di un'altra azienda)."""
        self._consentito(attore, sede)
        origine = dati.origin_site_id
        if origine == sede:
            raise account.RichiestaNonValida(M_SEDE_NON_VALIDA, None, {sede}, CH_OPERATORI, "origin_site_id")
        adesso = self.orologio()
        self._periodo_futuro(adesso, dati.ends_at, sede)
        await self._fuso(conn, attore, origine)
        await self._blocca(conn, attore, sede, origine)
        if dati.operator_id is not None:
            riga = (
                await conn.execute(_OPERATORE, {"t": attore.tenant_id, "o": dati.operator_id})
            ).one_or_none()
            # inesistente, non della sede di origine o NON ATTIVO: la stessa risposta (404), cosi lo stato
            # dell'operatore di un'altra sede non si deduce dall'esito
            if riga is None or riga[1] != origine or riga[2] != "attivo":
                raise account.NonTrovato(M_OPERATORE, None, {sede}, CH_OPERATORI)
        elif (
            await conn.execute(_QUALIFICA_ATTIVA, {"t": attore.tenant_id, "q": dati.qualification_id})
        ).first() is None:  # inesistente, disattivata o di un'altra azienda: lo stesso 422
            raise account.RichiestaNonValida(M_QUALIFICA, None, {sede}, CH_OPERATORI, "qualification_id")
        try:
            nuova = (
                await conn.execute(
                    _RICH_CREA,
                    {
                        "t": attore.tenant_id,
                        "destinazione": sede,
                        "origine": origine,
                        "o": dati.operator_id,
                        "q": dati.qualification_id,
                        "da": dati.starts_at,
                        "a": dati.ends_at,
                        "by": attore.account_id,
                    },
                )
            ).scalar_one()
        except IntegrityError as exc:
            raise self._mappa(exc, None, sede) from exc
        riga_r = (await conn.execute(_RICH_PER_ID, {"t": attore.tenant_id, "i": nuova})).one()
        await self._audit(conn, attore, A_RICHIESTA_CREA, nuova, sede)
        await self._evento(
            conn, attore, "trasferimento_richiesta_creata", nuova, int(riga_r[13]), sede, origine
        )
        return _richiesta(riga_r, adesso)

    async def _richiesta_bloccata(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        richiesta: uuid.UUID,
        *,
        come: Literal["origine", "destinazione"],
        versione: int,
    ) -> Any:
        """Richiesta della sede (come origine o come destinazione), bloccata dopo i lock di sede. Versione
        (412), stato finale (409 `transizione_non_valida`) e scadenza (409 `richiesta_scaduta`)."""
        letta = (await conn.execute(_RICH_PER_ID, {"t": attore.tenant_id, "i": richiesta})).one_or_none()
        sede_richiesta = None if letta is None else (letta[2] if come == "origine" else letta[1])
        if letta is None or sede_richiesta != sede:  # inesistente o non di questa sede: lo stesso 404
            raise account.NonTrovato(M_RICHIESTA, None, {sede}, CH_OPERATORI)
        await self._blocca(conn, attore, letta[1], letta[2])
        riga = (await conn.execute(_RICH_BLOCCO, {"t": attore.tenant_id, "i": richiesta})).one()
        if int(riga[13]) != versione:
            raise account.VersioneDiversa("versione_diversa", richiesta, {sede}, CH_OPERATORI)
        if riga[7] != "in_attesa":
            raise account.TransizioneNonValida("transizione_non_valida", richiesta, {sede})
        if riga[6] <= self.orologio():
            raise RichiestaScaduta(M_RICHIESTA_SCADUTA, richiesta, {sede}, CH_OPERATORI)
        return riga

    async def _chiudi_richiesta(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        riga: Any,
        stato: str,
        assegnazione: uuid.UUID | None,
        adesso: datetime,
        sede: uuid.UUID,
    ) -> Any:
        try:
            await conn.execute(
                _RICH_DECIDI,
                {
                    "t": attore.tenant_id,
                    "i": riga[0],
                    "stato": stato,
                    "by": attore.account_id,
                    "now": adesso,
                    "ass": assegnazione,
                },
            )
        except IntegrityError as exc:
            raise self._mappa(exc, riga[0], sede) from exc
        return (await conn.execute(_RICH_PER_ID, {"t": attore.tenant_id, "i": riga[0]})).one()

    async def accetta(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        richiesta: uuid.UUID,
        dati: AccettaRichiesta,
        versione: int,
    ) -> tuple[EsitoAccettazione, Effetti]:
        """`POST S/transfer-requests/{id}/accept` (S = origine). Per figura sceglie `operator_id`. Crea
        l'assegnazione nella stessa transazione; sovrapposizione 409, operatore non idoneo 422."""
        self._consentito(attore, sede)
        adesso = self.orologio()
        riga = await self._richiesta_bloccata(
            conn, attore, sede, richiesta, come="origine", versione=versione
        )
        if riga[3] is not None:  # persona: l'operatore e quello della richiesta
            if dati.operator_id is not None:
                raise account.RichiestaNonValida(M_NON_IDONEO, richiesta, {sede}, CH_OPERATORI, "operator_id")
            operatore = riga[3]
        elif dati.operator_id is None:  # figura: l'origine sceglie
            raise account.RichiestaNonValida(M_NON_IDONEO, richiesta, {sede}, CH_OPERATORI, "operator_id")
        else:
            operatore = dati.operator_id
        await self._operatore_idoneo(conn, attore, sede, riga[2], operatore)
        inizio = max(riga[5], adesso)
        if riga[4] is not None:  # figura: la qualifica deve valere per tutto il periodo
            if (  # e deve essere ancora attiva nel catalogo (puo essere stata disattivata dopo la richiesta)
                await conn.execute(_QUALIFICA_ATTIVA, {"t": attore.tenant_id, "q": riga[4]})
            ).first() is None:
                raise account.RichiestaNonValida(
                    M_QUALIFICA, richiesta, {sede}, CH_OPERATORI, "qualification_id"
                )
            fuso = await self._fuso(conn, attore, riga[2])
            associazioni = (
                await conn.execute(_ASSOCIAZIONI, {"t": attore.tenant_id, "o": operatore, "q": riga[4]})
            ).all()
            profilo = idoneita.ProfiloOperatore(
                operatore,
                True,
                tuple(idoneita.QualificaOperatore(riga[4], a[0], a[1]) for a in associazioni),
            )
            if not periodo_coperto(profilo, riga[4], inizio, riga[6], fuso):
                raise account.RichiestaNonValida(M_NON_IDONEO, operatore, {sede}, CH_OPERATORI, "operator_id")
        try:
            nuova = (
                await conn.execute(
                    _ASS_CREA,
                    {
                        "t": attore.tenant_id,
                        "o": operatore,
                        "origine": riga[2],
                        "destinazione": riga[1],
                        "da": inizio,
                        "a": riga[6],
                        "req": richiesta,
                        "by": attore.account_id,
                    },
                )
            ).scalar_one()
        except IntegrityError as exc:
            raise self._mappa(exc, richiesta, sede) from exc
        dopo = await self._chiudi_richiesta(conn, attore, riga, "accettata", nuova, adesso, sede)
        riga_ass = (await conn.execute(_ASS_PER_ID, {"t": attore.tenant_id, "i": nuova})).one()
        await self._audit(
            conn,
            attore,
            A_RICHIESTA_ACCETTA,
            richiesta,
            sede,
            INIZIO_ACCETTAZIONE if inizio > riga[5] else "",
        )
        await self._evento(
            conn, attore, "trasferimento_richiesta_accettata", richiesta, int(dopo[13]), riga[1], riga[2]
        )
        await self._evento(
            conn, attore, "trasferimento_assegnato", nuova, int(riga_ass[11]), riga[1], riga[2]
        )
        await rivalutazione.trasferimento_cambiato(
            conn, attore, sede, (riga[1], riga[2]), nuova, adesso, operatore, inizio, riga[6]
        )
        esito = EsitoAccettazione(
            request=_richiesta(dopo, adesso), assignment=_assegnazione(riga_ass, adesso)
        )
        return esito, await self._account(conn, attore, operatore)

    async def rifiuta(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        richiesta: uuid.UUID,
        versione: int,
    ) -> RichiestaPubblica:
        """`POST S/transfer-requests/{id}/reject` (S = origine): nessun motivo (scelta C)."""
        self._consentito(attore, sede)
        adesso = self.orologio()
        riga = await self._richiesta_bloccata(
            conn, attore, sede, richiesta, come="origine", versione=versione
        )
        dopo = await self._chiudi_richiesta(conn, attore, riga, "rifiutata", None, adesso, sede)
        await self._audit(conn, attore, A_RICHIESTA_RIFIUTA, richiesta, sede)
        await self._evento(
            conn, attore, "trasferimento_richiesta_rifiutata", richiesta, int(dopo[13]), riga[1], riga[2]
        )
        return _richiesta(dopo, adesso)

    async def ritira(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        richiesta: uuid.UUID,
        versione: int,
    ) -> RichiestaPubblica:
        """`POST S/transfer-requests/{id}/withdraw` (S = destinazione)."""
        self._consentito(attore, sede)
        adesso = self.orologio()
        riga = await self._richiesta_bloccata(
            conn, attore, sede, richiesta, come="destinazione", versione=versione
        )
        dopo = await self._chiudi_richiesta(conn, attore, riga, "ritirata", None, adesso, sede)
        await self._audit(conn, attore, A_RICHIESTA_RITIRA, richiesta, sede)
        await self._evento(
            conn, attore, "trasferimento_richiesta_ritirata", richiesta, int(dopo[13]), riga[1], riga[2]
        )
        return _richiesta(dopo, adesso)
