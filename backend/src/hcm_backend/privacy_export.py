"""Esportazione dei dati di un account, strumenti GDPR delegabili (W-SEC-011; REQ-SEC-011, CA-SEC-011-01).

HCM-04 PER-061 (chiave `gdpr.ricerca_export`: Direzione, o Amministrativo con delega per sede), SEC-POL-019
(un'eccezione privacy non da accesso all'audit di sicurezza; niente dati di terzi all'amministrativo
delegato), HCM-08 API-024 (`POST T/privacy/exports`: export dei dati autorizzati, scopo verificato,
minimizzazione), DEC-51 (il delegato non agisce sul proprio account ne su account della Direzione).

Regole:
- Ruolo, delega, sede e bersaglio come `cancellazione_account.autorizza` (stessa funzione dell'anteprima e
  della conferma): O = 403 `ruolo_non_consentito`; A senza delega = 403 `permesso_negato`; mai sul proprio
  account (403 `auto_gestione`, anche per la Direzione: PROVVISORIO) ne su account della Direzione per
  l'A (403 `direzione_non_delegabile`); sede senza delega o fuori mandato 403; nessuna sede in comune con
  l'attore o altra azienda = 404 uniforme (DEC-31).
- Scopo: codice da elenco chiuso (`purpose_code`, come i motivi del trattamento: PROVVISORIO), obbligatorio.
- Il risultato e il corpo della risposta: mai salvato (nessuna tabella, nessun file, nessuna cache),
  `Cache-Control: no-store`. Dopo la risposta non c'e nulla da riaprire: una delega revocata non da accesso a
  risultati precedenti.
- Contenuto in M03 (PROVVISORIO): dati dell'account (id, username, nome, email verificata, ruolo, stato,
  stato privacy, date, versione), sedi attive (id, codice, nome) ed eventi di stato (stati, codice del
  motivo, data). Dalla versione 2 (M10) dice anche quante comunicazioni ha scritto la persona e in che periodo, divise
  fra canale di sede, messaggi individuali, annunci pubblicati e aperti e file mandati: mai i testi, i titoli o i nomi
  dei file, che parlano di altri (DEC-211). NON include: la nota libera del motivo (puo contenere dati di terzi), l'autore dell'evento
  (un terzo), altri account, credenziali, sessioni, dispositivi, ne l'audit di sicurezza (SEC-POL-019).
- Audit nella STESSA transazione, azione `privacy.export.account` (inizia con `avvisi.PREFISSO_EXPORT`: la
  regola `export_anomalo` di W-SEC-012 scatta davvero), solo codici e UUID: mai un dato dell'export.
- R2b (W-SEC-012): lock consultivo per attore (`pg_advisory_xact_lock`, come `integrity`) PRIMA della
  valutazione e fino al commit: due esportazioni concorrenti dello stesso attore non contano a vuoto.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text

from hcm_backend import avvisi, contesto, identita
from hcm_backend.account import NonAutenticato, evento_audit, registra_negazioni
from hcm_backend.cancellazione_account import (
    CH_ESPORTAZIONE,
    TIPO_BERSAGLIO,
    Motivo,
    ServizioCancellazioneAccount,
)
from hcm_backend.realtime import Sessione

A_EXPORT = f"{avvisi.PREFISSO_EXPORT}.account"
VERSIONE_FORMATO = "2"
_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_ACCOUNT = text(
    "SELECT a.id, a.username_normalized, a.display_name, a.verified_email, a.role_code, a.status, "
    "a.privacy_state, a.version, a.created_at, a.updated_at FROM account a "
    "WHERE a.tenant_id = :t AND a.id = :id"
)
_SEDI = text(
    "SELECT s.id, s.code, s.name FROM account_site_scope m JOIN site s "
    "ON s.tenant_id = m.tenant_id AND s.id = m.site_id "
    "WHERE m.tenant_id = :t AND m.account_id = :id AND m.revoked_at IS NULL ORDER BY s.id"
)
_EVENTI = text(
    "SELECT e.from_status, e.to_status, e.reason_code, e.recorded_at FROM account_status_event e "
    "WHERE e.tenant_id = :t AND e.account_id = :id ORDER BY e.recorded_at, e.id"
)
_COMUNICAZIONI = text(
    "SELECT x.tipo, count(*), min(x.quando), max(x.quando) FROM ("
    "SELECT CASE c.kind WHEN 'sede' THEN 'messaggi_canale_sede' ELSE 'messaggi_individuali' END AS tipo, m.sent_at AS quando "
    "FROM chat_message m JOIN conversation c ON c.tenant_id = m.tenant_id AND c.id = m.conversation_id "
    "WHERE m.tenant_id = :t AND m.author_account_id = :id "
    "UNION ALL SELECT 'annunci_pubblicati', n.published_at FROM announcement n WHERE n.tenant_id = :t AND n.author_account_id = :id "
    "UNION ALL SELECT 'annunci_aperti', v.first_opened_at FROM announcement_view v WHERE v.tenant_id = :t AND v.account_id = :id "
    "UNION ALL SELECT 'file_mandati', f.created_at FROM communication_file f JOIN communication_attachment k "
    "ON k.tenant_id = f.tenant_id AND k.file_id = f.id WHERE f.tenant_id = :t AND f.author_account_id = :id) x "
    "GROUP BY x.tipo ORDER BY x.tipo"
)


class RichiestaEsportazione(BaseModel):
    """Corpo di `POST .../privacy/exports`: l'account interessato e lo scopo (elenco chiuso)."""

    model_config = ConfigDict(extra="forbid")

    account_id: uuid.UUID
    purpose_code: Motivo


class DatiAccountEsportati(BaseModel):
    id: uuid.UUID
    username: str
    display_name: str
    email: str | None
    role_code: str
    status: str
    privacy_state: str
    version: int
    created_at: datetime
    updated_at: datetime


class SedeEsportata(BaseModel):
    id: uuid.UUID
    code: str
    name: str


class EventoStatoEsportato(BaseModel):
    from_status: str | None
    to_status: str
    reason_code: str
    recorded_at: datetime


class ComunicazioniEsportate(BaseModel):
    """Quante e in che periodo: nessun testo, perche dentro puo esserci chiunque (DEC-211)."""

    kind: Literal[
        "messaggi_canale_sede", "messaggi_individuali", "annunci_pubblicati", "annunci_aperti", "file_mandati"
    ]
    count: int
    first_at: datetime
    last_at: datetime


class EsportazioneAccount(BaseModel):
    """L'export: restituito direttamente, mai salvato. Solo i dati dell'interessato (nessun terzo)."""

    format_version: str
    generated_at: datetime
    purpose_code: Motivo
    account: DatiAccountEsportati
    sites: list[SedeEsportata]
    status_events: list[EventoStatoEsportato]
    communications: list[ComunicazioniEsportate]


class ServizioEsportazione:
    def __init__(self, canc: ServizioCancellazioneAccount) -> None:
        self.canc = canc
        self.engine = canc.engine
        self.registro = canc.registro
        self.orologio = canc.orologio

    async def esporta(self, sessione: Sessione, dati: RichiestaEsportazione) -> EsportazioneAccount:
        adesso = self.orologio()
        async with (
            registra_negazioni(self.registro, sessione, A_EXPORT, tipo_target=TIPO_BERSAGLIO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await identita.carica_attore(conn, sessione, adesso)
            if attore is None:
                raise NonAutenticato("sessione_non_valida")
            # R2b: in fila per attore PRIMA di autorizzare, contare e scrivere; si rilascia al commit.
            await conn.execute(_LOCK, {"chiave": f"privacy_export:{attore.tenant_id}:{attore.account_id}"})
            attore = await self._riletto(conn, sessione, attore, adesso)
            attore, b, visibili, _ = await self.canc.autorizza(
                conn,
                sessione,
                attore,
                dati.account_id,
                CH_ESPORTAZIONE,
                adesso,
                delegato=True,
                scrittura=False,
            )
            esportazione = await self._leggi(conn, attore.tenant_id, b.id, dati.purpose_code, adesso)
            evento = evento_audit(
                attore,
                A_EXPORT,
                "consentito",
                b.id,
                visibili,
                dati.purpose_code,
                oggetto=CH_ESPORTAZIONE,
                tipo=TIPO_BERSAGLIO,
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            return esportazione

    @staticmethod
    async def _riletto(
        conn: Any, sessione: Sessione, attore: identita.Attore, adesso: datetime
    ) -> identita.Attore:
        """Dopo il lock l'attore si rilegge: una delega o un ruolo cambiati nell'attesa valgono subito."""
        riletto = await identita.carica_attore(conn, sessione, adesso)
        if riletto is None:
            raise NonAutenticato("sessione_non_valida")
        return riletto

    @staticmethod
    async def _leggi(
        conn: Any, tenant_id: uuid.UUID, account_id: uuid.UUID, scopo: Motivo, adesso: datetime
    ) -> EsportazioneAccount:
        p = {"t": tenant_id, "id": account_id}
        a = (await conn.execute(_ACCOUNT, p)).one()
        sedi = [SedeEsportata(id=r[0], code=r[1], name=r[2]) for r in await conn.execute(_SEDI, p)]
        eventi = [
            EventoStatoEsportato(from_status=r[0], to_status=r[1], reason_code=r[2], recorded_at=r[3])
            for r in await conn.execute(_EVENTI, p)
        ]
        return EsportazioneAccount(
            format_version=VERSIONE_FORMATO,
            generated_at=adesso,
            purpose_code=scopo,
            account=DatiAccountEsportati(
                id=a[0],
                username=a[1],
                display_name=a[2],
                email=a[3],
                role_code=a[4],
                status=a[5],
                privacy_state=a[6],
                version=a[7],
                created_at=a[8],
                updated_at=a[9],
            ),
            sites=sedi,
            status_events=eventi,
            communications=[
                ComunicazioniEsportate(kind=r[0], count=r[1], first_at=r[2], last_at=r[3])
                for r in await conn.execute(_COMUNICAZIONI, p)
            ],
        )
