"""Storico operativo di sede, separato dall'audit di sicurezza (W-LIF-008; REQ-LIF-008, CA-LIF-008-01).

HCM-04 PER-028 (`operativo.calendario.consultare`: D con A*, A con S, O mai lo storico centralizzato) contro
PER-060 (audit di sicurezza: solo D); HCM-07 `operational_history_event` e DAT-017 (storico e modifica nella
stessa transazione); HCM-08 `GET S/operational-history` (filtri sede, periodo, attore, risorsa, tipo; non e
l'audit di sicurezza); HCM-14 TV-LIF-008.

Immutabilita e rettifica (W-HIS-001; REQ-HIS-001, CA-HIS-001-01; BR-HIS-001, PER-027, PER-064): lo storico non
si modifica ne si cancella (privilegi e trigger della migrazione 0015, proprietario compreso, e nessuna
rotta di modifica). Un errore si corregge con un NUOVO evento `rettifica` che punta all'originale
(`corrects_event_id`), che resta identico. VALORI PROVVISORI (restrittivi, da confermare dal titolare):
- solo gli eventi di una `visita` di tipo `EVENTI_RETTIFICABILI` (orari effettivi, visita completata: PER-027)
  si rettificano (gli altri eventi, e quelli di `account_permessi`, sono fatti di sistema: 409);
- before/after della rettifica ammettono solo le chiavi gia presenti nell'evento originale (422 altrimenti);
- una sola rettifica per evento, mai una rettifica di una rettifica;
- chiave `operativo.visita.rettificare` (PER-027) sulla sede dell'evento (D con A*, A con C; O mai);
- motivo obbligatorio; evento di un'altra azienda o di una sede fuori ambito: 404 uniforme;
- rettifica e negazioni si registrano nell'audit di sicurezza.

Regole:
- Scrittura (`registra`): solo dentro la transazione della modifica, con azienda e attore dell'identita (mai
  dal percorso o dall'input). Solo codici e UUID nel `before_after_minimal`: mai nomi, username, testo
  libero, dati di salute (lo verifica la funzione e la forma minima il CHECK della migrazione 0014).
- Lettura: D e A sulle sole sedi in cui la chiave PER-028 e consentita (ambito e `deny` per sede compresi);
  O riceve 403 `ruolo_non_consentito` PRIMA di leggere una riga, anche con parametri malformati (dipendenza
  della rotta), e la negazione si registra nell'audit di sicurezza (INT-11). Mai eventi di sedi fuori ambito
  ne di un'altra azienda: un filtro su una sede non coperta restituisce una pagina vuota, senza rivelare
  nulla.
- Periodo obbligatorio, al massimo 31 giorni (VALORE PROVVISORIO, come l'audit); paginazione a chiave, al
  massimo 100 per pagina (VALORE PROVVISORIO).
- Il filtro per attore e una ricerca puntuale (come D4 in W-SEC-009): si registra come consultazione
  nell'audit di sicurezza; le altre letture non generano eventi.
"""

# ruff: noqa: S608 (SQL composto solo da frammenti costanti; ogni valore e un parametro)
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime
from typing import Any, Literal, get_args

from pydantic import BaseModel, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import contesto, identita, osservabilita, permessi
from hcm_backend.account import (
    ConflittoRisorsa,
    NonAutenticato,
    NonConsentito,
    NonTrovato,
    RichiestaNonValida,
    ServizioAccount,
    evento_audit,
    registra_negazioni,
)
from hcm_backend.identita import OPERATORE, Attore
from hcm_backend.realtime import Sessione
from hcm_backend.sicurezza import (
    CURSORE,
    LIMITE_PAGINA,
    PERIODO_MASSIMO,
    codifica_cursore,
    decodifica_cursore,
)

CH_STORICO = "operativo.calendario.consultare"  # PER-028
CH_RETTIFICA = "operativo.visita.rettificare"  # PER-027
CH_RICHIESTE = "operativo.richieste.creare"  # PER-022 (eventi `richiesta`, DEC-93)
A_CONSULTAZIONE = "storico.consultazione"
A_RETTIFICA = "storico.rettifica"
TipoAggregato = Literal[
    "account_permessi", "visita", "paziente", "richiesta"
]  # come il CHECK (0014, 0044, 0046)
TIPI_AGGREGATO: tuple[str, ...] = get_args(TipoAggregato)
TIPO_RETTIFICA = "rettifica"
AGGREGATI_RETTIFICABILI = ("visita",)
# VALORI PROVVISORI (PER-027: orari effettivi, riapertura di una visita completata); gemella in 0015
EVENTI_RETTIFICABILI = ("visita.orari_effettivi", "visita.completata")
VINCOLO_UNA_RETTIFICA = "operational_history_event_una_rettifica"
VINCOLO_RETTIFICA_DI_RETTIFICA = "storico_rettifica_di_rettifica"
VINCOLO_NON_RETTIFICABILE = "storico_evento_non_rettificabile"
CODICE = r"^[a-z][a-z0-9_.]{2,63}$"
_VALORE = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,99}$")
_CHIAVE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_CODICE = re.compile(CODICE)

_INSERISCI = text(
    "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, event_type, "
    "before_after_minimal, reason_code, actor_account_id, correlation_id, corrects_event_id) "
    "VALUES (:t, :sede, :tipo, :aggregato, :evento, CAST(:ba AS jsonb), :motivo, :attore, :cid, :corregge) "
    "RETURNING id"
)
_COLONNE = (
    "id, occurred_at, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, reason_code, "
    "actor_account_id, correlation_id, corrects_event_id"
)


class BeforeAfterMinimo(BaseModel):
    """Stato prima e dopo, minimo: solo codici e id, mai dati personali."""

    before: dict[str, str] | None = None
    after: dict[str, str] | None = None


class EventoStoricoPubblico(BaseModel):
    id: uuid.UUID
    occurred_at: datetime
    site_id: uuid.UUID
    aggregate_type: TipoAggregato
    aggregate_id: uuid.UUID
    event_type: str
    before_after_minimal: BeforeAfterMinimo
    reason_code: str | None
    actor_account_id: uuid.UUID
    correlation_id: str
    corrects_event_id: uuid.UUID | None


class PaginaStorico(BaseModel):
    items: list[EventoStoricoPubblico]
    next_cursor: str | None


class RichiestaRettifica(BaseModel):
    """Corpo di una rettifica: codice motivo e stato minimo prima/dopo (codici e id, mai testo libero)."""

    reason_code: str
    before: dict[str, str] | None = None
    after: dict[str, str] | None = None

    @field_validator("reason_code")
    @classmethod
    def _motivo(cls, valore: str) -> str:
        if not re.fullmatch(r"^[a-z][a-z0-9_]{2,63}$", valore):
            raise ValueError("codice motivo non valido")
        return valore

    @field_validator("before", "after")
    @classmethod
    def _stato(cls, valore: dict[str, str] | None) -> dict[str, str] | None:
        _verifica_stato(valore)
        return valore

    @model_validator(mode="after")
    def _almeno_uno(self) -> RichiestaRettifica:
        if not self.before and not self.after:  # anche {} vuoto: occuperebbe l'unica rettifica ammessa
            raise ValueError("serve almeno uno fra before e after, non vuoto")
        return self


def _verifica_stato(stato: dict[str, str] | None) -> None:
    for chiave, valore in (stato or {}).items():
        if not _CHIAVE.fullmatch(chiave) or not _VALORE.fullmatch(valore):
            raise ValueError("storico: before/after ammette solo codici e id (nessun testo libero)")


LIMITE_BEFORE_AFTER = 512  # come il CHECK `operational_history_event_forma_minima` di 0014 (byte del testo)


def _verifica_chiavi_ammesse(
    originale: dict[str, Any], richiesta: RichiestaRettifica, target: uuid.UUID, sede: uuid.UUID
) -> None:
    """Una rettifica puo ripetere solo le chiavi dell'originale (mai chiavi o dati nuovi dal client) e resta
    entro la dimensione massima del database (422, mai un 500 dal CHECK)."""
    ammesse: set[str] = set()
    for lato in ("before", "after"):
        contenuto = originale.get(lato)
        if isinstance(contenuto, dict):
            ammesse |= set(contenuto)
    for lato in ("before", "after"):
        richiesto = getattr(richiesta, lato)
        if richiesto is not None and not set(richiesto) <= ammesse:
            raise RichiestaNonValida("chiave_non_ammessa", target, {sede}, CH_RETTIFICA, campo=lato)
    testo = json.dumps({"after": richiesta.after, "before": richiesta.before}, ensure_ascii=False)
    if len(testo.encode()) > LIMITE_BEFORE_AFTER:
        raise RichiestaNonValida("troppo_grande", target, {sede}, CH_RETTIFICA, campo="before_after")


def _motivo_conflitto(exc: IntegrityError) -> str | None:
    """Conflitto noto dal codice SQLSTATE e dal nome del vincolo; None se sconosciuto."""
    sqlstate = getattr(exc.orig, "sqlstate", None)
    vincolo = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
    if sqlstate == "23505" and vincolo == VINCOLO_UNA_RETTIFICA:
        return "evento_gia_rettificato"
    if sqlstate == "23514" and vincolo == VINCOLO_RETTIFICA_DI_RETTIFICA:
        return "rettifica_non_rettificabile"
    if sqlstate == "23514" and vincolo == VINCOLO_NON_RETTIFICABILE:
        return "evento_non_rettificabile"
    return None


async def registra(
    conn: AsyncConnection,
    *,
    tenant_id: uuid.UUID,
    site_id: uuid.UUID,
    aggregate_type: str,
    aggregate_id: uuid.UUID,
    event_type: str,
    actor_account_id: uuid.UUID,
    before: dict[str, str] | None = None,
    after: dict[str, str] | None = None,
    reason_code: str | None = None,
    corrects_event_id: uuid.UUID | None = None,
) -> uuid.UUID:
    """Scrive un evento operativo NELLA transazione della modifica (DAT-017): se l'INSERT fallisce, la
    transazione si annulla (fail closed). Azienda e attore vengono dall'identita del chiamante."""
    if aggregate_type not in TIPI_AGGREGATO or not _CODICE.fullmatch(event_type):
        raise ValueError("storico: tipo di aggregato o evento non ammessi")
    _verifica_stato(before)
    _verifica_stato(after)
    contenuto = {k: v for k, v in (("before", before), ("after", after)) if v is not None}
    cid = osservabilita.correlazione_corrente() or ""
    nuovo: uuid.UUID = (
        await conn.execute(
            _INSERISCI,
            {
                "t": tenant_id,
                "sede": site_id,
                "tipo": aggregate_type,
                "aggregato": aggregate_id,
                "evento": event_type,
                "ba": json.dumps(contenuto, separators=(",", ":"), sort_keys=True),
                "motivo": reason_code,
                "attore": actor_account_id,
                "corregge": corrects_event_id,
                "cid": cid if osservabilita.id_valido(cid) == cid else osservabilita.nuovo_id(),
            },
        )
    ).scalar_one()
    return nuovo


class ServizioStorico:
    def __init__(self, servizio: ServizioAccount) -> None:
        self.servizio = servizio
        self.engine = servizio.engine
        self.registro = servizio.registro
        self.orologio = servizio.orologio

    async def _sedi(self, conn: AsyncConnection, sessione: Sessione) -> tuple[Attore, frozenset[uuid.UUID]]:
        """Attore attivo riletto dal database e sedi su cui puo consultare lo storico. O non arriva mai a
        leggere una riga; una sede con `deny` non conta."""
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise NonAutenticato("sessione_non_valida")
        if attore.ruolo == OPERATORE or not permessi.ha_base(attore.ruolo, CH_STORICO):
            raise NonConsentito("ruolo_non_consentito", oggetto=CH_STORICO)
        sedi = frozenset(s for s in attore.site_ids if permessi.consentito(attore, CH_STORICO, s))
        if not sedi:
            raise NonConsentito("permesso_negato", oggetto=CH_STORICO)
        return attore, sedi

    async def verifica_ruolo(self, sessione: Sessione) -> None:
        """Controllo di ruolo PRIMA della validazione dei parametri (dipendenza della rotta)."""
        async with (
            registra_negazioni(self.registro, sessione, A_CONSULTAZIONE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await self._sedi(conn, sessione)

    async def verifica_ruolo_rettifica(self, sessione: Sessione) -> None:
        """Controllo di ruolo PRIMA della validazione del corpo (dipendenza della rotta): O riceve 403."""
        async with (
            registra_negazioni(self.registro, sessione, A_RETTIFICA, "evento_storico"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await self._attore_rettifica(conn, sessione)

    async def _attore_rettifica(self, conn: AsyncConnection, sessione: Sessione) -> Attore:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise NonAutenticato("sessione_non_valida")
        if not permessi.ha_base(attore.ruolo, CH_RETTIFICA):
            raise NonConsentito("ruolo_non_consentito", oggetto=CH_RETTIFICA)
        return attore

    async def rettifica(
        self, sessione: Sessione, event_id: uuid.UUID, richiesta: RichiestaRettifica
    ) -> EventoStoricoPubblico:
        """Rettifica: scrive un NUOVO evento che punta all'originale (che non cambia), nella stessa
        transazione dell'audit di sicurezza. Mai la riscrittura dello storico (BR-HIS-001)."""
        async with (
            registra_negazioni(self.registro, sessione, A_RETTIFICA, "evento_storico"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore_rettifica(conn, sessione)
            originale = (
                await conn.execute(
                    text(
                        "SELECT site_id, aggregate_type, aggregate_id, event_type, corrects_event_id, "
                        "before_after_minimal "
                        "FROM operational_history_event WHERE tenant_id = :t AND id = :id"
                    ),
                    {"t": attore.tenant_id, "id": event_id},
                )
            ).first()
            # altra azienda (la RLS non la mostra), sede fuori ambito o con deny: 404 uniforme
            if originale is None:
                raise NonTrovato("evento_non_trovato", target=event_id, oggetto=CH_RETTIFICA)
            if not permessi.consentito(attore, CH_RETTIFICA, originale.site_id):
                raise NonTrovato(
                    "sede_non_consentita", target=event_id, sedi={originale.site_id}, oggetto=CH_RETTIFICA
                )
            sedi = {originale.site_id}
            if originale.corrects_event_id:
                raise ConflittoRisorsa("rettifica_non_rettificabile", target=event_id, sedi=sedi)
            if (
                originale.aggregate_type not in AGGREGATI_RETTIFICABILI
                or originale.event_type not in EVENTI_RETTIFICABILI
            ):
                raise ConflittoRisorsa("evento_non_rettificabile", target=event_id, sedi=sedi)
            _verifica_chiavi_ammesse(originale.before_after_minimal, richiesta, event_id, originale.site_id)
            try:
                async with conn.begin_nested():
                    nuovo = await registra(
                        conn,
                        tenant_id=attore.tenant_id,
                        site_id=originale.site_id,
                        aggregate_type=originale.aggregate_type,
                        aggregate_id=originale.aggregate_id,
                        event_type=TIPO_RETTIFICA,
                        actor_account_id=attore.account_id,
                        before=richiesta.before,
                        after=richiesta.after,
                        reason_code=richiesta.reason_code,
                        corrects_event_id=event_id,
                    )
            except IntegrityError as exc:
                motivo = _motivo_conflitto(exc)
                if motivo is None:
                    raise  # altro vincolo: non e un conflitto noto, non si maschera
                raise ConflittoRisorsa(motivo, target=event_id, sedi=sedi) from exc
            consentita = evento_audit(
                attore,
                A_RETTIFICA,
                "consentito",
                nuovo,
                sedi,
                oggetto=CH_RETTIFICA,
                tipo="evento_storico",
            )
            if consentita is not None:
                await self.registro.registra(consentita, conn)
            riga = (
                await conn.execute(
                    text(f"SELECT {_COLONNE} FROM operational_history_event WHERE id = :id"), {"id": nuovo}
                )
            ).one()
        return EventoStoricoPubblico(**riga._mapping)

    async def elenco(
        self,
        sessione: Sessione,
        da: datetime,
        a: datetime,
        *,
        sede: uuid.UUID | None,
        tipo_aggregato: str | None,
        aggregato: uuid.UUID | None,
        tipo_evento: str | None,
        attore_ref: uuid.UUID | None,
        cursore: str | None,
        limite: int,
    ) -> PaginaStorico:
        limite = max(1, min(limite, LIMITE_PAGINA))
        async with (
            registra_negazioni(self.registro, sessione, A_CONSULTAZIONE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, sedi = await self._sedi(conn, sessione)
            if da.tzinfo is None or a.tzinfo is None:
                raise RichiestaNonValida("periodo_senza_fuso", campo="from" if da.tzinfo is None else "to")
            if not da < a:
                raise RichiestaNonValida("periodo_non_valido", campo="to")
            if a - da > PERIODO_MASSIMO:
                raise RichiestaNonValida("periodo_troppo_ampio", campo="to")
            parametri: dict[str, Any] = {
                "t": attore.tenant_id,
                "da": da,
                "a": a,
                "sedi": sorted(sedi),
                "limite": limite + 1,
            }
            clausole = ["tenant_id = :t", "occurred_at >= :da", "occurred_at < :a", "site_id = ANY(:sedi)"]
            # gli eventi di una richiesta, oltre a PER-028, richiedono PER-022 sulla stessa sede (DEC-93 p.4)
            con_richieste = (s for s in sedi if permessi.consentito(attore, CH_RICHIESTE, s))
            parametri["sedi_richieste"] = sorted(con_richieste)
            clausole.append("(aggregate_type <> 'richiesta' OR site_id = ANY(:sedi_richieste))")
            for nome, colonna, valore in (
                ("sede", "site_id", sede),
                ("tipo", "aggregate_type", tipo_aggregato),
                ("aggregato", "aggregate_id", aggregato),
                ("evento", "event_type", tipo_evento),
                ("attore", "actor_account_id", attore_ref),
            ):
                if valore is not None:
                    clausole.append(f"{colonna} = :{nome}")
                    parametri[nome] = valore
            if cursore is not None:
                istante, id_ = decodifica_cursore(cursore)
                clausole.append("(occurred_at, id) < (:c_ora, :c_id)")
                parametri |= {"c_ora": istante, "c_id": id_}
            righe = (
                await conn.execute(
                    text(
                        f"SELECT {_COLONNE} FROM operational_history_event WHERE {' AND '.join(clausole)} "
                        "ORDER BY occurred_at DESC, id DESC LIMIT :limite"
                    ),
                    parametri,
                )
            ).all()
            if attore_ref is not None:  # ricerca puntuale su una persona: si registra come tale
                consultazione = evento_audit(
                    attore,
                    A_CONSULTAZIONE,
                    "consentito",
                    attore_ref,
                    set(),
                    oggetto="eventi_per_attore",
                    tipo="account",
                )
                if consultazione is not None:
                    await self.registro.registra(consultazione, conn)
        pagina = righe[:limite]
        return PaginaStorico(
            items=[EventoStoricoPubblico(**r._mapping) for r in pagina],
            next_cursor=(
                codifica_cursore(pagina[-1].occurred_at, pagina[-1].id) if len(righe) > limite else None
            ),
        )


__all__ = ["CURSORE", "LIMITE_PAGINA", "PERIODO_MASSIMO", "ServizioStorico", "registra"]
