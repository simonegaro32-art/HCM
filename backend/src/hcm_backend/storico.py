"""Storico operativo di sede, separato dall'audit di sicurezza (W-LIF-008; REQ-LIF-008, CA-LIF-008-01).

HCM-04 PER-028 (`operativo.calendario.consultare`: D con A*, A con S, O mai lo storico centralizzato) contro
PER-060 (audit di sicurezza: solo D); HCM-07 `operational_history_event` e DAT-017 (storico e modifica nella
stessa transazione); HCM-08 `GET S/operational-history` (filtri sede, periodo, attore, risorsa, tipo; non e
l'audit di sicurezza); HCM-14 TV-LIF-008.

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
from typing import Any, Literal

from pydantic import BaseModel
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import contesto, identita, osservabilita, permessi
from hcm_backend.account import (
    NonAutenticato,
    NonConsentito,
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
A_CONSULTAZIONE = "storico.consultazione"
TIPI_AGGREGATO = ("account_permessi", "visita")  # elenco chiuso, come il CHECK di 0014
CODICE = r"^[a-z][a-z0-9_.]{2,63}$"
_VALORE = re.compile(r"^[a-z0-9][a-z0-9_.:-]{0,99}$")
_CHIAVE = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
_CODICE = re.compile(CODICE)

_INSERISCI = text(
    "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, event_type, "
    "before_after_minimal, reason_code, actor_account_id, correlation_id) "
    "VALUES (:t, :sede, :tipo, :aggregato, :evento, CAST(:ba AS jsonb), :motivo, :attore, :cid) "
    "RETURNING id"
)
_COLONNE = (
    "id, occurred_at, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, reason_code, "
    "actor_account_id, correlation_id"
)


class BeforeAfterMinimo(BaseModel):
    """Stato prima e dopo, minimo: solo codici e id, mai dati personali."""

    before: dict[str, str] | None = None
    after: dict[str, str] | None = None


class EventoStoricoPubblico(BaseModel):
    id: uuid.UUID
    occurred_at: datetime
    site_id: uuid.UUID
    aggregate_type: Literal["account_permessi", "visita"]
    aggregate_id: uuid.UUID
    event_type: str
    before_after_minimal: BeforeAfterMinimo
    reason_code: str | None
    actor_account_id: uuid.UUID
    correlation_id: str


class PaginaStorico(BaseModel):
    items: list[EventoStoricoPubblico]
    next_cursor: str | None


def _verifica_stato(stato: dict[str, str] | None) -> None:
    for chiave, valore in (stato or {}).items():
        if not _CHIAVE.fullmatch(chiave) or not _VALORE.fullmatch(valore):
            raise ValueError("storico: before/after ammette solo codici e id (nessun testo libero)")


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
