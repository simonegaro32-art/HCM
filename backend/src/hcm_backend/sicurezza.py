"""Consultazione del registro di sicurezza e degli alert, solo Direzione (W-SEC-009).

REQ-SEC-009, CA-SEC-009-01; HCM-04 PER-060 (`audit_sicurezza.consultare`: solo D, non delegabile), SEC-POL-020
e 312 (nessuna sorveglianza del personale); HCM-08 API-024 (`GET T/security/audit`, `GET T/security/alerts`,
`POST T/security/alerts/{id}/resolve`); HCM-14 TV-SEC-009.

Regole:
- Solo la Direzione. A e O (anche un A con delega GDPR: le deleghe non toccano questa chiave) ricevono 403
  `ruolo_non_consentito` PRIMA di leggere qualsiasi riga, e la negazione si registra (INT-11, SV-06).
- Ambito (VALORE PROVVISORIO D3): una Direzione che copre TUTTE le sedi dell'azienda vede tutto; con un
  mandato parziale vede solo gli eventi e gli avvisi con `scope_site_id` in una sua sede, mai quelli
  senza sede (per esempio i tentativi cross-tenant).
- Periodo obbligatorio, al massimo 31 giorni (VALORE PROVVISORIO); filtri per azione, esito, sede,
  bersaglio e attore (VALORE PROVVISORIO D4: ricerca puntuale, nessun aggregato ne classifica per
  persona, ogni consultazione si registra, con `object_code = eventi_per_attore` se si filtra per
  attore). Paginazione a chiave, al massimo 100 per pagina. Solo codici e UUID: nessun username, nome
  o testo libero.
- Ogni consultazione genera l'evento `audit.consultazione` NELLA transazione della lettura.
- Risoluzione di un avviso: solo D, con un codice fisso; avviene una volta sola (la seconda: 409) e NON
  toglie alcun blocco tecnico (limitazione dei tentativi): sono cose separate.
- Il tenant del percorso non arriva qui: lo confronta `sessione_tenant` con l'identita (DEC-31).
"""

# ruff: noqa: S608 (SQL composto solo da frammenti costanti; ogni valore e un parametro)
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import contesto, identita, permessi
from hcm_backend.account import (
    NonAutenticato,
    NonConsentito,
    NonTrovato,
    RichiestaNonValida,
    ServizioAccount,
    TransizioneNonValida,
    evento_audit,
    registra_negazioni,
)
from hcm_backend.identita import DIREZIONE, Attore
from hcm_backend.realtime import Sessione

CH_AUDIT = "audit_sicurezza.consultare"  # PER-060
A_CONSULTAZIONE = "audit.consultazione"
A_RISOLVI = "audit.alert_risolvi"
LIMITE_PAGINA = 100
PERIODO_MASSIMO = timedelta(days=31)  # valore provvisorio
RISOLUZIONI = ("verificato_nessuna_azione", "misura_adottata", "falso_positivo")  # valori provvisori
CODICE = r"^[a-z][a-z0-9_.]{2,63}$"
TIPO = r"^[a-z][a-z_]{2,39}$"
CURSORE = r"^\d{1,19}-[0-9a-f]{32}$"
_EPOCA = datetime(1970, 1, 1, tzinfo=UTC)

_COLONNE_EVENTO = (
    "id, occurred_at, actor_kind, actor_ref, attore_verificato, action_code, outcome, reason_code, "
    "object_code, target_type, target_ref, subject_account_ref, scope_site_id, correlation_id, client_kind"
)
_COLONNE_AVVISO = (
    "id, rule_code, severity, state, detected_at, last_seen_at, occurrences, subject_ref, scope_site_id, "
    "event_ref, resolved_at, resolved_by, resolution_code"
)


class EventoAuditPubblico(BaseModel):
    """Un evento del registro: solo codici e riferimenti opachi."""

    id: uuid.UUID
    occurred_at: datetime
    actor_kind: Literal["account", "anonimo", "sistema", "piattaforma"]
    actor_ref: uuid.UUID | None
    attore_verificato: bool
    action_code: str
    outcome: Literal["consentito", "negato"]
    reason_code: str | None
    object_code: str | None
    target_type: str | None
    target_ref: uuid.UUID | None
    subject_account_ref: uuid.UUID | None
    scope_site_id: uuid.UUID | None
    correlation_id: str
    client_kind: Literal["web", "android"] | None


class PaginaEventiAudit(BaseModel):
    items: list[EventoAuditPubblico]
    next_cursor: str | None


class AvvisoPubblico(BaseModel):
    id: uuid.UUID
    rule_code: str
    severity: Literal["informativa", "media", "alta"]
    state: Literal["aperto", "risolto"]
    detected_at: datetime
    last_seen_at: datetime
    occurrences: int
    subject_ref: uuid.UUID | None
    scope_site_id: uuid.UUID | None
    event_ref: uuid.UUID
    resolved_at: datetime | None
    resolved_by: uuid.UUID | None
    resolution_code: str | None


class PaginaAvvisi(BaseModel):
    items: list[AvvisoPubblico]
    next_cursor: str | None


class RisoluzioneAvviso(BaseModel):
    """Corpo di `POST .../alerts/{id}/resolve`: un codice fisso, mai testo libero."""

    model_config = ConfigDict(extra="forbid")

    resolution_code: Literal["verificato_nessuna_azione", "misura_adottata", "falso_positivo"]


def codifica_cursore(istante: datetime, id_: uuid.UUID) -> str:
    return f"{(istante - _EPOCA) // timedelta(microseconds=1)}-{id_.hex}"


def decodifica_cursore(cursore: str) -> tuple[datetime, uuid.UUID]:
    microsecondi, _, esadecimale = cursore.partition("-")
    try:
        return _EPOCA + timedelta(microseconds=int(microsecondi)), uuid.UUID(hex=esadecimale)
    except (ValueError, OverflowError):
        raise RichiestaNonValida("cursore_non_valido", campo="cursor") from None


class ServizioSicurezza:
    def __init__(self, servizio: ServizioAccount) -> None:
        self.servizio = servizio
        self.engine = servizio.engine
        self.registro = servizio.registro
        self.orologio = servizio.orologio

    async def _direzione(
        self, conn: AsyncConnection, sessione: Sessione
    ) -> tuple[Attore, frozenset[uuid.UUID], bool]:
        """Attore attivo e D riletto dal database. A e O non arrivano mai a leggere una riga. Restituisce le
        sedi su cui D puo consultare e se coprono tutte le sedi dell'azienda."""
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise NonAutenticato("sessione_non_valida")
        if attore.ruolo != DIREZIONE:
            raise NonConsentito("ruolo_non_consentito", oggetto=CH_AUDIT)
        sedi = frozenset(s for s in attore.site_ids if permessi.consentito(attore, CH_AUDIT, s))
        if not sedi:
            raise NonConsentito("permesso_negato", oggetto=CH_AUDIT)
        tutte = attore.sedi_azienda is not None and attore.sedi_azienda <= sedi
        return attore, sedi, tutte

    @staticmethod
    def _ambito(parametri: dict[str, Any], sedi: frozenset[uuid.UUID], tutte: bool) -> list[str]:
        if tutte:
            return []
        parametri["sedi"] = sorted(sedi)
        return ["scope_site_id = ANY(:sedi)"]  # un evento senza sede non e di nessuna sede: non si vede

    async def verifica_direzione(self, sessione: Sessione, azione: str, tipo_target: str = "") -> None:
        """Controllo di ruolo PRIMA della validazione dei parametri (dipendenza della rotta): A e O ricevono
        403 con audit anche con una query o un corpo malformati (nessun 422 che nasconda la negazione)."""
        async with (
            registra_negazioni(self.registro, sessione, azione, tipo_target=tipo_target),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await self._direzione(conn, sessione)

    async def _consultazione(
        self, conn: AsyncConnection, attore: Attore, oggetto: str, cercato: uuid.UUID | None = None
    ) -> None:
        """Meta-audit della consultazione; per la ricerca puntuale su un attore (D4) il bersaglio e l'account
        cercato (`target_type = account`)."""
        evento = evento_audit(
            attore,
            A_CONSULTAZIONE,
            "consentito",
            cercato,
            set(),
            oggetto=oggetto,
            tipo="account" if cercato is not None else "",
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    # -- eventi -----------------------------------------------------------------------------------

    async def eventi(
        self,
        sessione: Sessione,
        da: datetime,
        a: datetime,
        *,
        azione: str | None,
        esito: str | None,
        sede: uuid.UUID | None,
        tipo_bersaglio: str | None,
        bersaglio: uuid.UUID | None,
        attore_ref: uuid.UUID | None,
        cursore: str | None,
        limite: int,
    ) -> PaginaEventiAudit:
        limite = max(1, min(limite, LIMITE_PAGINA))
        async with (
            registra_negazioni(self.registro, sessione, A_CONSULTAZIONE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, sedi, tutte = await self._direzione(conn, sessione)
            if da.tzinfo is None or a.tzinfo is None:
                raise RichiestaNonValida("periodo_senza_fuso", campo="from" if da.tzinfo is None else "to")
            if not da < a:
                raise RichiestaNonValida("periodo_non_valido", campo="to")
            if a - da > PERIODO_MASSIMO:
                raise RichiestaNonValida("periodo_troppo_ampio", campo="to")
            if (bersaglio is None) != (tipo_bersaglio is None):
                raise RichiestaNonValida("bersaglio_incompleto", campo="target_type")
            parametri: dict[str, Any] = {"t": attore.tenant_id, "da": da, "a": a, "limite": limite + 1}
            clausole = ["tenant_id = :t", "occurred_at >= :da", "occurred_at < :a"]
            clausole += self._ambito(parametri, sedi, tutte)
            for nome, colonna, valore in (
                ("azione", "action_code", azione),
                ("esito", "outcome", esito),
                ("sede", "scope_site_id", sede),
                ("tipo", "target_type", tipo_bersaglio),
                ("bersaglio", "target_ref", bersaglio),
                ("attore", "actor_ref", attore_ref),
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
                        f"SELECT {_COLONNE_EVENTO} FROM security_audit_event WHERE {' AND '.join(clausole)} "
                        "ORDER BY occurred_at DESC, id DESC LIMIT :limite"
                    ),
                    parametri,
                )
            ).all()
            await self._consultazione(
                conn, attore, "eventi" if attore_ref is None else "eventi_per_attore", attore_ref
            )
        pagina = righe[:limite]
        return PaginaEventiAudit(
            items=[EventoAuditPubblico(**r._mapping) for r in pagina],
            next_cursor=(
                codifica_cursore(pagina[-1].occurred_at, pagina[-1].id) if len(righe) > limite else None
            ),
        )

    # -- avvisi -----------------------------------------------------------------------------------

    async def avvisi(
        self, sessione: Sessione, stato: str | None, cursore: str | None, limite: int
    ) -> PaginaAvvisi:
        limite = max(1, min(limite, LIMITE_PAGINA))
        async with (
            registra_negazioni(self.registro, sessione, A_CONSULTAZIONE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, sedi, tutte = await self._direzione(conn, sessione)
            parametri: dict[str, Any] = {"t": attore.tenant_id, "limite": limite + 1}
            clausole = ["tenant_id = :t", *self._ambito(parametri, sedi, tutte)]
            if stato is not None:
                clausole.append("state = :stato")
                parametri["stato"] = stato
            if cursore is not None:
                istante, id_ = decodifica_cursore(cursore)
                clausole.append("(detected_at, id) < (:c_ora, :c_id)")
                parametri |= {"c_ora": istante, "c_id": id_}
            righe = (
                await conn.execute(
                    text(
                        f"SELECT {_COLONNE_AVVISO} FROM security_alert WHERE {' AND '.join(clausole)} "
                        "ORDER BY detected_at DESC, id DESC LIMIT :limite"
                    ),
                    parametri,
                )
            ).all()
            await self._consultazione(conn, attore, "avvisi")
        pagina = righe[:limite]
        return PaginaAvvisi(
            items=[AvvisoPubblico(**r._mapping) for r in pagina],
            next_cursor=(
                codifica_cursore(pagina[-1].detected_at, pagina[-1].id) if len(righe) > limite else None
            ),
        )

    async def risolvi(self, sessione: Sessione, avviso_id: uuid.UUID, codice: str) -> AvvisoPubblico:
        """Risolve un avviso aperto, una volta sola. Avviso assente, di un'altra azienda o fuori dall'ambito
        della Direzione: 404 uniforme (non si distingue). Gia risolto: 409. Non tocca i blocchi tecnici."""
        async with (
            registra_negazioni(self.registro, sessione, A_RISOLVI, tipo_target="alert"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore, sedi, tutte = await self._direzione(conn, sessione)
            parametri: dict[str, Any] = {"t": attore.tenant_id, "id": avviso_id}
            clausole = ["tenant_id = :t", "id = :id", *self._ambito(parametri, sedi, tutte)]
            riga = (
                await conn.execute(
                    text(f"SELECT state FROM security_alert WHERE {' AND '.join(clausole)} FOR UPDATE"),
                    parametri,
                )
            ).one_or_none()
            if riga is None:
                # stessa risposta per id assente, altra azienda o fuori ambito; il motivo serve solo all'audit
                raise NonTrovato("avviso_non_disponibile", avviso_id)
            if riga[0] != "aperto":
                raise TransizioneNonValida("avviso_gia_risolto", avviso_id)
            await conn.execute(
                text(
                    "UPDATE security_alert SET state = 'risolto', resolved_at = clock_timestamp(), "
                    "resolved_by = :by, resolution_code = :codice "
                    "WHERE tenant_id = :t AND id = :id AND state = 'aperto'"
                ),
                {"t": attore.tenant_id, "id": avviso_id, "by": attore.account_id, "codice": codice},
            )
            evento = evento_audit(
                attore, A_RISOLVI, "consentito", avviso_id, set(), oggetto=codice, tipo="alert"
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            risolto = (
                await conn.execute(
                    text(f"SELECT {_COLONNE_AVVISO} FROM security_alert WHERE tenant_id = :t AND id = :id"),
                    {"t": attore.tenant_id, "id": avviso_id},
                )
            ).one()
        return AvvisoPubblico(**risolto._mapping)
