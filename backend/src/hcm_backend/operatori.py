"""Operatori e qualifiche multiple (W-STA-001; REQ-STA-001, CA-STA-001-01, TV-STA-001; HCM-08 API-008).

HCM-07 DAT-010 (`operator`, `operator_qualification`) e HCM-07:81 (`account.operator_id`); PER-029
`operativo.operatori.gestire` (D `A*`, A `S`, O `-`). Scelte provvisorie D1, D2, D5, D6 della DoR di M05
(`docs/m05/01_DoR_M05.md` §4.1), da confermare dal titolare.

Rotte `S` (`/tenants/{t}/sites/{s}/operators...`): passano dalla guardia di sede (ambito 404 uniforme,
contesto 409, Operatore 403) e il gestore RILEGGE ambito e contesto nella PROPRIA transazione
(`sedi.verifica_in`).

Regole:
- Un operatore appartiene alla sede PRINCIPALE con cui nasce (immutabile): fino a W-STA-002 e visibile e
  gestibile solo nella sede principale. Un operatore di un'altra sede o di un'altra azienda e per l'attore
  come uno inesistente: 404 uniforme (`operatore_non_disponibile`), mai un 403 che lo riveli.
- Permesso: `operativo.operatori.gestire` sulla sede del percorso (deny per sede compresi) per ogni rotta, in
  lettura e in scrittura. Direzione e Amministrativo dell'ambito; l'Operatore non entra (403 dalla guardia).
- CODICE (D2): obbligatorio, scelto dall'azienda, unico per azienda senza distinzione di maiuscole,
  IMMUTABILE (campo `code` in PATCH = 422). Duplicato: 409 uniforme, mai col codice o col nome in risposta.
  Nessuna scelta automatica fra omonimi: due persone con lo stesso nome sono due operatori; la creazione
  SEGNALA gli omonimi della stessa sede (`homonym_operator_ids`, solo UUID) e non li unisce mai.
- Account (D1): l'operatore puo non avere account. Alla creazione si collega un account Operatore ESISTENTE
  dell'azienda (non disattivato, non gia collegato, con ambito dell'attore) oppure se ne CREA uno nella
  STESSA transazione con `ServizioAccount.crea_in` (stesse regole, stesso audit, password temporanea DEC-53
  mostrata una sola volta). Il collegamento si fa solo alla creazione e non si cambia (trigger). Creare
  l'account richiede anche la gestione degli account ordinari (`account.ordinari.gestire`).
- Stato: `attivo` o `non_attivo` con motivo (codice fisso). `non_attivo` non cancella nulla ne cambia le
  visite (M06); l'operatore non attivo non e proponibile. Abilitazione alla guida (D6): vera per default, la
  modifica resta nello storico.
- Qualifiche: `PUT .../qualifications` SOSTITUISCE l'insieme (idempotente). Le associazioni tolte si CHIUDONO
  (`valid_to` = oggi della sede, escluso), mai si cancellano: lo storico resta. Una qualifica DISATTIVATA non
  si assegna (422 `qualifica_non_disponibile`, stesso codice per inesistente, disattivata e di un'altra
  azienda); quelle gia assegnate restano finche non si tolgono (CA-CFG-007). Il database lo impone con un
  trigger.
- Scritture: `If-Match` = `version` dell'operatore (diversa 412, assente 428); riga bloccata con
  `FOR UPDATE`; nessuna modifica effettiva = nessuna scrittura, nessun evento, nessun incremento di versione.
- Idoneita: la funzione pura `idoneita` e l'oracolo; `GET .../operators?service_id=` la applica alla
  revisione CORRENTE della prestazione (operatore attivo che copre almeno un ruolo richiesto alla data `on`).

Dati personali: nome e cognome compaiono SOLO nelle risposte della rotta e nella tabella `operator`. Mai in
audit (codici fissi, UUID, chiave di permesso), `operator_event` (codici e UUID), log, outbox o messaggi
d'errore (risposte senza input riflesso).
"""

from __future__ import annotations

import uuid
import zoneinfo
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, idoneita, permessi, sedi
from hcm_backend.account import AccountPubblico
from hcm_backend.cataloghi import CODICE, testo_pulito
from hcm_backend.realtime import Sessione

CH_OPERATORI = "operativo.operatori.gestire"  # PER-029 (D `A*`, A `S`, O `-`)
A_ELENCO = "operatori.elenco"
A_DETTAGLIO = "operatori.dettaglio"
A_CREA = "operatori.crea"
A_MODIFICA = "operatori.modifica"
A_QUALIFICHE = "operatori.qualifiche_sostituisci"
A_ACCOUNT_COLLEGA = "operatori.account_collega"
TIPO = "operator"

M_NON_TROVATO = "operatore_non_disponibile"
M_CODICE_ESISTENTE = "codice_operatore_esistente"
M_ACCOUNT_NON_TROVATO = "account_non_disponibile"
M_ACCOUNT_NON_COLLEGABILE = "account_non_collegabile"
M_ACCOUNT_GIA_COLLEGATO = "account_gia_collegato"
M_QUALIFICA = "qualifica_non_disponibile"  # stesso codice dei cataloghi
M_PRESTAZIONE = "prestazione_non_disponibile"

LIMITE_PAGINA = 100
LOTTO = 100  # righe lette per volta quando si filtra per idoneita
MAX_QUALIFICHE = 50
EVENTI_MASSIMI = 200
_CODICE_MOTIVO = r"^[a-z][a-z_]{2,39}$"
_UUIDS = ARRAY(UUID(as_uuid=True))
Stato = Literal["attivo", "non_attivo"]

# --- Modelli di ingresso -----------------------------------------------------------------------------


class NuovoAccountOperatore(BaseModel):
    """Account Operatore da creare nella stessa operazione: ambito = la sede principale dell'operatore."""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(max_length=128)
    display_name: str | None = Field(default=None, min_length=1, max_length=120)


class CreaOperatore(BaseModel):
    """Corpo di `POST S/operators`. `account_id` (collega) e `new_account` (crea) si escludono a vicenda;
    nessuno dei due = operatore senza account (D1 a)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=32, pattern=CODICE)
    first_name: str = Field(min_length=1, max_length=120)
    last_name: str = Field(min_length=1, max_length=120)
    driving_eligible: bool = True
    account_id: uuid.UUID | None = None
    new_account: NuovoAccountOperatore | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _nome(cls, v: str) -> str:
        return testo_pulito(v)

    @model_validator(mode="after")
    def _un_solo_account(self) -> CreaOperatore:
        if self.account_id is not None and self.new_account is not None:
            raise ValueError("account esistente o nuovo, non entrambi")
        return self


class ModificaOperatore(BaseModel):
    """Corpo di `PATCH S/operators/{id}`: nome, cognome, guida e/o stato. Il codice e la sede principale non
    cambiano (campo ignoto: 422). Il motivo serve (e solo) per `non_attivo`. Almeno un campo."""

    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, min_length=1, max_length=120)
    last_name: str | None = Field(default=None, min_length=1, max_length=120)
    driving_eligible: bool | None = None
    status: Stato | None = None
    reason_code: Annotated[str, Field(pattern=_CODICE_MOTIVO)] | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _nome(cls, v: str | None) -> str | None:
        return None if v is None else testo_pulito(v)

    @model_validator(mode="after")
    def _coerente(self) -> ModificaOperatore:
        if not self.model_fields_set or all(
            getattr(self, c) is None
            for c in ("first_name", "last_name", "driving_eligible", "status", "reason_code")
        ):
            raise ValueError("nessun campo da modificare")
        if self.status == "non_attivo" and self.reason_code is None:
            raise ValueError("motivo obbligatorio")
        if self.status != "non_attivo" and self.reason_code is not None:
            raise ValueError("motivo ammesso solo per non_attivo")
        return self


class SostituisciQualifiche(BaseModel):
    """Corpo di `PUT S/operators/{id}/qualifications`: l'insieme COMPLETO delle qualifiche (anche vuoto)."""

    model_config = ConfigDict(extra="forbid")

    qualification_ids: list[uuid.UUID] = Field(max_length=MAX_QUALIFICHE)

    @field_validator("qualification_ids")
    @classmethod
    def _senza_doppioni(cls, v: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(v)) != len(v):
            raise ValueError("qualifica ripetuta")
        return v


# --- Modelli di uscita -------------------------------------------------------------------------------


class QualificaAssegnata(BaseModel):
    qualification_id: uuid.UUID
    code: str
    label: str
    valid_from: date


class OperatorePubblico(BaseModel):
    id: uuid.UUID
    code: str
    first_name: str
    last_name: str
    main_site_id: uuid.UUID
    status: Stato
    status_reason_code: str | None
    driving_eligible: bool
    account_id: uuid.UUID | None
    qualifications: list[QualificaAssegnata]
    version: int


class EventoOperatore(BaseModel):
    """Solo codici e UUID: nessun nome."""

    action: Literal[
        "creato",
        "anagrafica_modificata",
        "stato_cambiato",
        "guida_modificata",
        "qualifiche_aggiornate",
        "account_collegato",
    ]
    actor_account_id: uuid.UUID
    created_at: datetime
    status_after: Stato | None = None
    reason_code: str | None = None
    driving_eligible_after: bool | None = None
    linked_account_id: uuid.UUID | None = None
    added_qualification_ids: list[uuid.UUID] = []
    removed_qualification_ids: list[uuid.UUID] = []


class OperatoreDettaglio(OperatorePubblico):
    events: list[EventoOperatore]


class ElencoOperatori(BaseModel):
    items: list[OperatorePubblico]
    next_cursor: uuid.UUID | None
    as_of: datetime


class OperatoreCreato(BaseModel):
    """Esito della creazione. `account` e `password_temporanea` solo se l'account e stato creato qui (la
    password si mostra UNA volta, mai in log o audit); `homonym_operator_ids`: omonimi della sede, mai
    uniti."""

    operator: OperatorePubblico
    homonym_operator_ids: list[uuid.UUID]
    account: AccountPubblico | None = None
    password_temporanea: str | None = None
    temp_expires_at: datetime | None = None


# --- Accesso ai dati ---------------------------------------------------------------------------------

_COLONNE = (
    "o.id, o.code, o.first_name, o.last_name, o.main_site_id, o.status, o.status_reason_code, "
    "o.driving_eligible, o.version, "
    "(SELECT a.id FROM account a WHERE a.tenant_id = o.tenant_id AND a.operator_id = o.id "
    "AND a.status <> 'disattivato') AS account_id"
)
_PER_ID = text(
    f"SELECT {_COLONNE} FROM operator o "  # noqa: S608
    "WHERE o.tenant_id = :t AND o.main_site_id = :s AND o.id = :i"
)
_PER_ID_BLOCCO = text(
    f"SELECT {_COLONNE} FROM operator o "  # noqa: S608
    "WHERE o.tenant_id = :t AND o.main_site_id = :s AND o.id = :i FOR UPDATE OF o"
)
_ELENCO = text(
    f"SELECT {_COLONNE} FROM operator o "  # noqa: S608
    "WHERE o.tenant_id = :t AND o.main_site_id = :s "
    "AND (CAST(:stato AS text) IS NULL OR o.status = CAST(:stato AS text)) "
    "AND (CAST(:qualifica AS uuid) IS NULL OR EXISTS (SELECT 1 FROM operator_qualification q "
    "WHERE q.tenant_id = o.tenant_id AND q.operator_id = o.id "
    "AND q.qualification_id = CAST(:qualifica AS uuid) AND q.valid_to IS NULL)) "
    "AND (CAST(:cursore AS uuid) IS NULL OR o.id > CAST(:cursore AS uuid)) ORDER BY o.id LIMIT :limite"
)
_SEDE = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_APERTE = text(
    "SELECT oq.operator_id, oq.qualification_id, q.code, q.label, oq.valid_from "
    "FROM operator_qualification oq JOIN qualification q "
    "ON q.tenant_id = oq.tenant_id AND q.id = oq.qualification_id "
    "WHERE oq.tenant_id = :t AND oq.operator_id = ANY(:ids) AND oq.valid_to IS NULL "
    "ORDER BY lower(q.code), q.id"
).bindparams(bindparam("ids", type_=_UUIDS))
_TUTTE = text(
    "SELECT operator_id, qualification_id, valid_from, valid_to FROM operator_qualification "
    "WHERE tenant_id = :t AND operator_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_UUIDS))
_ATTIVE = text(
    "SELECT id FROM qualification WHERE tenant_id = :t AND id = ANY(:ids) AND active ORDER BY id FOR SHARE"
).bindparams(bindparam("ids", type_=_UUIDS))
_REQUISITI = text(
    "SELECT r.qualification_id, r.count FROM service_catalog s "
    "JOIN service_role_requirement r ON r.tenant_id = s.tenant_id "
    "AND r.service_revision_id = s.current_revision_id "
    "WHERE s.tenant_id = :t AND s.id = :sid"
)
_PRESTAZIONE = text("SELECT 1 FROM service_catalog WHERE tenant_id = :t AND id = :sid")
_OMONIMI = text(
    "SELECT id FROM operator WHERE tenant_id = :t AND main_site_id = :s "
    "AND lower(first_name) = lower(:f) AND lower(last_name) = lower(:l) ORDER BY id"
)
_CREA = text(
    "INSERT INTO operator (tenant_id, code, first_name, last_name, main_site_id, driving_eligible) "
    "VALUES (:t, :code, :f, :l, :s, :guida) RETURNING id"
)
_AGGIORNA = text(
    "UPDATE operator SET first_name = :f, last_name = :l, status = :stato, status_reason_code = :motivo, "
    "driving_eligible = :guida WHERE tenant_id = :t AND id = :i"
)
_APRI = text(
    "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, valid_from, created_by) "
    "VALUES (:t, :o, :q, :da, :a)"
)
_CHIUDI = text(
    "UPDATE operator_qualification SET valid_to = :a_data, closed_by = :a WHERE tenant_id = :t "
    "AND operator_id = :o AND qualification_id = ANY(:ids) AND valid_to IS NULL"
).bindparams(bindparam("ids", type_=_UUIDS))
_EVENTO = text(
    "INSERT INTO operator_event (tenant_id, operator_id, action, actor_account_id, status_after, "
    "reason_code, driving_eligible_after, linked_account_id, added_qualification_ids, "
    "removed_qualification_ids) "
    "VALUES (:t, :o, :azione, :a, :stato, :motivo, :guida, :account, :aggiunte, :tolte)"
).bindparams(bindparam("aggiunte", type_=_UUIDS), bindparam("tolte", type_=_UUIDS))
_EVENTI = text(
    "SELECT action, actor_account_id, created_at, status_after, reason_code, driving_eligible_after, "
    "linked_account_id, added_qualification_ids, removed_qualification_ids FROM ("
    "SELECT * FROM operator_event WHERE tenant_id = :t AND operator_id = :o "
    "ORDER BY created_at DESC, id DESC LIMIT :n) e ORDER BY created_at, id"
)
_ACCOUNT = text(
    "SELECT a.role_code, a.status, a.operator_id, "
    "COALESCE((SELECT array_agg(s.site_id ORDER BY s.site_id) FROM account_site_scope s "
    "WHERE s.tenant_id = a.tenant_id AND s.account_id = a.id AND s.revoked_at IS NULL), '{}') "
    "FROM account a WHERE a.tenant_id = :t AND a.id = :a FOR NO KEY UPDATE OF a"
)
_COLLEGA = text(
    "UPDATE account SET operator_id = :o, version = version + 1, updated_at = :now, updated_by = :actor "
    "WHERE tenant_id = :t AND id = :a"
)


def _operatore(riga: Any, qualifiche: list[QualificaAssegnata]) -> OperatorePubblico:
    return OperatorePubblico(
        id=riga[0],
        code=str(riga[1]),
        first_name=str(riga[2]),
        last_name=str(riga[3]),
        main_site_id=riga[4],
        status=riga[5],
        status_reason_code=riga[6],
        driving_eligible=bool(riga[7]),
        version=int(riga[8]),
        account_id=riga[9],
        qualifications=qualifiche,
    )


def _evento(riga: Any) -> EventoOperatore:
    return EventoOperatore(
        action=riga[0],
        actor_account_id=riga[1],
        created_at=riga[2],
        status_after=riga[3],
        reason_code=riga[4],
        driving_eligible_after=riga[5],
        linked_account_id=riga[6],
        added_qualification_ids=list(riga[7] or []),
        removed_qualification_ids=list(riga[8] or []),
    )


async def _aperte(
    conn: AsyncConnection, tenant: uuid.UUID, ids: list[uuid.UUID]
) -> dict[uuid.UUID, list[QualificaAssegnata]]:
    trovate: dict[uuid.UUID, list[QualificaAssegnata]] = {}
    if not ids:
        return trovate
    for r in await conn.execute(_APERTE, {"t": tenant, "ids": ids}):
        trovate.setdefault(r[0], []).append(
            QualificaAssegnata(qualification_id=r[1], code=str(r[2]), label=str(r[3]), valid_from=r[4])
        )
    return trovate


async def _profili(
    conn: AsyncConnection, tenant: uuid.UUID, righe: list[Any]
) -> dict[uuid.UUID, idoneita.ProfiloOperatore]:
    """Profili per la funzione pura: stato e TUTTE le associazioni (anche chiuse), per una data."""
    per_operatore: dict[uuid.UUID, list[idoneita.QualificaOperatore]] = {}
    if righe:
        for r in await conn.execute(_TUTTE, {"t": tenant, "ids": [x[0] for x in righe]}):
            per_operatore.setdefault(r[0], []).append(idoneita.QualificaOperatore(r[1], r[2], r[3]))
    return {
        x[0]: idoneita.ProfiloOperatore(x[0], x[5] == "attivo", tuple(per_operatore.get(x[0], ())))
        for x in righe
    }


# --- Servizio ----------------------------------------------------------------------------------------


class ServizioOperatori:
    def __init__(
        self,
        engine: AsyncEngine,
        registro: audit.RegistroAudit,
        orologio: account.Orologio,
        servizio_account: account.ServizioAccount,
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio
        self.account = servizio_account

    @asynccontextmanager
    async def scrittura(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        """Transazione di una scrittura: audit di ogni negazione dopo il rollback e contesto RLS.
        Il gestore RILEGGE la sede con `sedi.verifica_in` su questa connessione prima di scrivere (TOCTOU)."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_OPERATORI, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_OPERATORI)

    async def _oggi(self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID) -> date:
        """Il giorno di oggi nel fuso della sede (le qualifiche valgono per giorni locali)."""
        fuso = (await conn.execute(_SEDE, {"t": attore.tenant_id, "s": sede})).scalar_one_or_none()
        if fuso is None:
            raise account.NonTrovato("sede_non_disponibile")
        return self.orologio().astimezone(zoneinfo.ZoneInfo(str(fuso))).date()

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        operatore: uuid.UUID,
        sede: uuid.UUID,
        soggetto: uuid.UUID | None = None,
    ) -> None:
        evento = account.evento_audit(
            attore,
            codice,
            "consentito",
            operatore,
            [sede],
            oggetto=CH_OPERATORI,
            tipo=TIPO,
            soggetto=soggetto,
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    @staticmethod
    async def _scrivi_evento(
        conn: AsyncConnection,
        attore: identita.Attore,
        operatore: uuid.UUID,
        azione: str,
        *,
        stato: str | None = None,
        motivo: str | None = None,
        guida: bool | None = None,
        collegato: uuid.UUID | None = None,
        aggiunte: list[uuid.UUID] | None = None,
        tolte: list[uuid.UUID] | None = None,
    ) -> None:
        await conn.execute(
            _EVENTO,
            {
                "t": attore.tenant_id,
                "o": operatore,
                "azione": azione,
                "a": attore.account_id,
                "stato": stato,
                "motivo": motivo,
                "guida": guida,
                "account": collegato,
                "aggiunte": aggiunte or [],
                "tolte": tolte or [],
            },
        )

    @staticmethod
    async def _riga(
        conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, operatore: uuid.UUID, blocca: bool
    ) -> Any:
        riga = (
            await conn.execute(
                _PER_ID_BLOCCO if blocca else _PER_ID,
                {"t": attore.tenant_id, "s": sede, "i": operatore},
            )
        ).one_or_none()
        if riga is None:  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_NON_TROVATO, None, {sede}, CH_OPERATORI)
        return riga

    # -- letture ---------------------------------------------------------------------------------

    async def elenco(
        self,
        sede: sedi.SedeAttiva,
        *,
        stato: str | None,
        qualifica: uuid.UUID | None,
        prestazione: uuid.UUID | None,
        giorno: date | None,
        cursore: uuid.UUID | None,
        limite: int,
    ) -> ElencoOperatori:
        """`GET S/operators`: operatori della sede, con filtri di stato, qualifica (associazione aperta) e
        idoneita a una prestazione (revisione corrente) a un giorno. Ordine per id; `next_cursor` opaco."""
        limite = max(1, min(limite, LIMITE_PAGINA))
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            requisiti: list[idoneita.RuoloRichiesto] | None = None
            data = giorno
            if prestazione is not None:
                if (
                    await conn.execute(_PRESTAZIONE, {"t": attore.tenant_id, "sid": prestazione})
                ).first() is None:
                    raise account.NonTrovato(M_PRESTAZIONE, None, {sede.site_id}, CH_OPERATORI)
                requisiti = [
                    idoneita.RuoloRichiesto(r[0], int(r[1]))
                    for r in await conn.execute(_REQUISITI, {"t": attore.tenant_id, "sid": prestazione})
                ]
                data = data or await self._oggi(conn, attore, sede.site_id)
            raccolte: list[Any] = []
            corrente = cursore
            while len(raccolte) <= limite:
                letti = (
                    await conn.execute(
                        _ELENCO,
                        {
                            "t": attore.tenant_id,
                            "s": sede.site_id,
                            "stato": stato,
                            "qualifica": qualifica,
                            "cursore": corrente,
                            "limite": LOTTO,
                        },
                    )
                ).all()
                if requisiti is not None and data is not None:
                    profili = await _profili(conn, attore.tenant_id, list(letti))
                    raccolte.extend(
                        r for r in letti if idoneita.idoneo_alla_prestazione(profili[r[0]], requisiti, data)
                    )
                else:
                    raccolte.extend(letti)
                if len(letti) < LOTTO:
                    break
                corrente = letti[-1][0]
            pagina = raccolte[:limite]
            qualifiche = await _aperte(conn, attore.tenant_id, [r[0] for r in pagina])
            adesso = self.orologio()
        return ElencoOperatori(
            items=[_operatore(r, qualifiche.get(r[0], [])) for r in pagina],
            next_cursor=pagina[-1][0] if len(raccolte) > limite else None,
            as_of=adesso,
        )

    async def dettaglio(self, sede: sedi.SedeAttiva, operatore: uuid.UUID) -> OperatoreDettaglio:
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_DETTAGLIO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            riga = await self._riga(conn, attore, sede.site_id, operatore, False)
            qualifiche = await _aperte(conn, attore.tenant_id, [operatore])
            eventi = (
                await conn.execute(_EVENTI, {"t": attore.tenant_id, "o": operatore, "n": EVENTI_MASSIMI})
            ).all()
        base = _operatore(riga, qualifiche.get(operatore, []))
        return OperatoreDettaglio(**base.model_dump(), events=[_evento(e) for e in eventi])

    # -- scritture (nella transazione del chiamante, dopo `sedi.verifica_in`) ----------------------

    async def crea(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, dati: CreaOperatore
    ) -> OperatoreCreato:
        """`POST S/operators`: operatore e, se richiesto, collegamento o creazione dell'account NELLA STESSA
        transazione: se una parte fallisce non resta nulla."""
        self._consentito(attore, sede)
        omonimi = [
            r[0]
            for r in await conn.execute(
                _OMONIMI, {"t": attore.tenant_id, "s": sede, "f": dati.first_name, "l": dati.last_name}
            )
        ]
        try:
            nuovo = (
                await conn.execute(
                    _CREA,
                    {
                        "t": attore.tenant_id,
                        "code": dati.code,
                        "f": dati.first_name,
                        "l": dati.last_name,
                        "s": sede,
                        "guida": dati.driving_eligible,
                    },
                )
            ).scalar_one()
        except IntegrityError as exc:
            if (
                getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                == "operator_tenant_code_lower_key"
            ):  # 409 uniforme: mai il codice o il nome nella risposta
                raise account.ConflittoRisorsa(M_CODICE_ESISTENTE, None, {sede}, CH_OPERATORI) from exc
            raise
        await self._scrivi_evento(conn, attore, nuovo, "creato", stato="attivo", guida=dati.driving_eligible)
        await self._audit(conn, attore, A_CREA, nuovo, sede)
        creato: account.CreazioneAccount | None = None
        collegato: uuid.UUID | None = None
        if dati.new_account is not None:
            nome = dati.new_account.display_name or f"{dati.first_name} {dati.last_name}"[:120]
            richiesta = account.CreaAccount(
                username=dati.new_account.username,
                display_name=nome,
                role_code="operatore",
                site_ids=[sede],
            )
            creato = await self.account.crea_in(
                conn, self.account.limita_gestione(attore), richiesta, operator_id=nuovo
            )
            collegato = creato.account.id
        elif dati.account_id is not None:
            await self._collega(conn, attore, sede, nuovo, dati.account_id)
            collegato = dati.account_id
        if collegato is not None:
            await self._scrivi_evento(conn, attore, nuovo, "account_collegato", collegato=collegato)
            await self._audit(conn, attore, A_ACCOUNT_COLLEGA, nuovo, sede, collegato)
        riga = await self._riga(conn, attore, sede, nuovo, False)
        return OperatoreCreato(
            operator=_operatore(riga, []),
            homonym_operator_ids=omonimi,
            account=None if creato is None else creato.account,
            password_temporanea=None if creato is None else creato.password_temporanea,
            temp_expires_at=None if creato is None else creato.temp_expires_at,
        )

    async def _collega(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        conto: uuid.UUID,
    ) -> None:
        """Collega un account Operatore ESISTENTE della stessa azienda (RLS e FK composta) all'operatore."""
        riga = (await conn.execute(_ACCOUNT, {"t": attore.tenant_id, "a": conto})).one_or_none()
        sedi_conto = frozenset(riga[3]) if riga is not None else frozenset[uuid.UUID]()
        if riga is None or not sedi_conto & attore.site_ids:
            # inesistente, di un'altra azienda o fuori dall'ambito dell'attore: la stessa risposta
            raise account.NonTrovato(M_ACCOUNT_NON_TROVATO, None, {sede}, CH_OPERATORI)
        if riga[0] == identita.DIREZIONE and attore.ruolo != identita.DIREZIONE:
            raise account.NonTrovato(M_ACCOUNT_NON_TROVATO, None, {sede}, CH_OPERATORI)  # non gestibile
        if not account.autorizza(
            attore.ruolo,
            account.Azione.MODIFICA,
            str(riga[0]),
            scope_attore=attore.site_ids,
            scope_bersaglio=sedi_conto,
        ) or not all(permessi.consentito(attore, permessi.CH_ORDINARI, s) for s in sedi_conto):
            raise account.NonConsentito("ambito_insufficiente", conto, {sede}, CH_OPERATORI)
        if riga[0] != identita.OPERATORE or riga[1] == "disattivato":
            raise account.RichiestaNonValida(
                M_ACCOUNT_NON_COLLEGABILE, conto, {sede}, CH_OPERATORI, "account_id"
            )
        if riga[2] is not None:
            raise account.ConflittoRisorsa(M_ACCOUNT_GIA_COLLEGATO, conto, {sede}, CH_OPERATORI)
        try:
            await conn.execute(
                _COLLEGA,
                {
                    "o": operatore,
                    "now": self.orologio(),
                    "actor": attore.account_id,
                    "t": attore.tenant_id,
                    "a": conto,
                },
            )
        except IntegrityError as exc:
            if getattr(exc.orig, "sqlstate", None) == "23505":
                raise account.ConflittoRisorsa(M_ACCOUNT_GIA_COLLEGATO, conto, {sede}, CH_OPERATORI) from exc
            raise

    async def modifica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        dati: ModificaOperatore,
        versione: int,
    ) -> OperatoreDettaglio:
        """`PATCH S/operators/{id}`: nome, cognome, guida, stato (con motivo). `If-Match` = versione."""
        self._consentito(attore, sede)
        attuale = await self._riga(conn, attore, sede, operatore, True)
        if int(attuale[8]) != versione:
            raise account.VersioneDiversa("versione_diversa", operatore, {sede}, CH_OPERATORI)
        nome = attuale[2] if dati.first_name is None else dati.first_name
        cognome = attuale[3] if dati.last_name is None else dati.last_name
        guida = bool(attuale[7]) if dati.driving_eligible is None else dati.driving_eligible
        if dati.status is None:
            stato, motivo = attuale[5], attuale[6]
        else:
            stato, motivo = dati.status, dati.reason_code  # il modello impone il motivo solo con non_attivo
        anagrafica = (nome, cognome) != (attuale[2], attuale[3])
        cambia_stato = (stato, motivo) != (attuale[5], attuale[6])
        cambia_guida = guida != bool(attuale[7])
        if anagrafica or cambia_stato or cambia_guida:
            await conn.execute(
                _AGGIORNA,
                {
                    "t": attore.tenant_id,
                    "i": operatore,
                    "f": nome,
                    "l": cognome,
                    "stato": stato,
                    "motivo": motivo,
                    "guida": guida,
                },
            )
            if anagrafica:
                await self._scrivi_evento(conn, attore, operatore, "anagrafica_modificata")
            if cambia_stato:
                await self._scrivi_evento(
                    conn, attore, operatore, "stato_cambiato", stato=stato, motivo=motivo
                )
            if cambia_guida:
                await self._scrivi_evento(conn, attore, operatore, "guida_modificata", guida=guida)
            await self._audit(conn, attore, A_MODIFICA, operatore, sede)
        riga = await self._riga(conn, attore, sede, operatore, False)
        qualifiche = await _aperte(conn, attore.tenant_id, [operatore])
        eventi = (
            await conn.execute(_EVENTI, {"t": attore.tenant_id, "o": operatore, "n": EVENTI_MASSIMI})
        ).all()
        base = _operatore(riga, qualifiche.get(operatore, []))
        return OperatoreDettaglio(**base.model_dump(), events=[_evento(e) for e in eventi])

    async def sostituisci_qualifiche(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        dati: SostituisciQualifiche,
        versione: int,
    ) -> OperatorePubblico:
        """`PUT S/operators/{id}/qualifications`: sostituisce l'insieme. Le tolte si chiudono (storico), le
        nuove si aprono se ATTIVE nel catalogo (422 altrimenti). `If-Match` = versione dell'operatore."""
        self._consentito(attore, sede)
        attuale = await self._riga(conn, attore, sede, operatore, True)
        if int(attuale[8]) != versione:
            raise account.VersioneDiversa("versione_diversa", operatore, {sede}, CH_OPERATORI)
        voluto = set(dati.qualification_ids)
        aperte = await _aperte(conn, attore.tenant_id, [operatore])
        correnti = {q.qualification_id for q in aperte.get(operatore, [])}
        da_aprire = sorted(voluto - correnti, key=lambda u: u.int)
        da_chiudere = sorted(correnti - voluto, key=lambda u: u.int)
        if da_aprire or da_chiudere:
            oggi = await self._oggi(conn, attore, sede)
            if da_aprire:
                attive = {
                    r[0] for r in await conn.execute(_ATTIVE, {"t": attore.tenant_id, "ids": da_aprire})
                }
                if attive != set(da_aprire):  # inesistente, disattivata o di un'altra azienda: stesso 422
                    raise account.RichiestaNonValida(
                        M_QUALIFICA, operatore, {sede}, CH_OPERATORI, "qualification_ids"
                    )
            try:
                if da_chiudere:
                    await conn.execute(
                        _CHIUDI,
                        {
                            "t": attore.tenant_id,
                            "o": operatore,
                            "ids": da_chiudere,
                            "a_data": oggi,
                            "a": attore.account_id,
                        },
                    )
                for q in da_aprire:
                    await conn.execute(
                        _APRI,
                        {"t": attore.tenant_id, "o": operatore, "q": q, "da": oggi, "a": attore.account_id},
                    )
            except IntegrityError as exc:
                sqlstate = getattr(exc.orig, "sqlstate", None)
                if sqlstate == "23514":  # seconda barriera: qualifica disattivata nel frattempo
                    raise account.RichiestaNonValida(
                        M_QUALIFICA, operatore, {sede}, CH_OPERATORI, "qualification_ids"
                    ) from exc
                if sqlstate == "23P01":  # intervalli sovrapposti (orologio o fuso cambiati)
                    raise account.TransizioneNonValida("stato_cambiato", operatore, {sede}) from exc
                raise
            # la versione dell'operatore avanza (If-Match e trigger): un UPDATE senza cambio di valori
            await conn.execute(
                text("UPDATE operator SET first_name = first_name WHERE tenant_id = :t AND id = :i"),
                {"t": attore.tenant_id, "i": operatore},
            )
            await self._scrivi_evento(
                conn, attore, operatore, "qualifiche_aggiornate", aggiunte=da_aprire, tolte=da_chiudere
            )
            await self._audit(conn, attore, A_QUALIFICHE, operatore, sede)
        riga = await self._riga(conn, attore, sede, operatore, False)
        qualifiche = await _aperte(conn, attore.tenant_id, [operatore])
        return _operatore(riga, qualifiche.get(operatore, []))
