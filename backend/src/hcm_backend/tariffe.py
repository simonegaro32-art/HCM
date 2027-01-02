"""Tariffe per stimare costi e ricavi (W-REP-005; REQ-REP-005, CA-REP-005-01; HCM-04 PER-058; HCM-08 API-015 `T/reporting/rates`;
HCM-09 UI-REP-05; HCM-11 §8.1; DEC-198; DoR M10 §6).

- Quattro voci: costo orario di una qualifica, costo orario di una persona (prevale su quello della qualifica), costo al chilometro,
  ricavo di una prestazione. Nessun valore iniziale: finche la Direzione non scrive una tariffa, il costo non si calcola.
- Una tariffa vale da una data fino alla successiva della stessa voce. Cambiare tariffa da oggi non tocca i numeri di prima.
- `value` nullo: da quel giorno nessuna tariffa. Zero e una tariffa vera, diversa da «manca».
- Il passato si corregge solo dicendo perche (`correction_reason`): la riga vecchia resta, segnata come superata.
- Solo la Direzione con la chiave su TUTTE le sedi, in lettura e in scrittura: una tariffa vale per tutta l'azienda e quella di una
  persona e un dato riservato (come DEC-64 per i parametri aziendali). Mai per delega.
- `replaces`: chi sostituisce una tariffa dice quale ha visto. Se nel frattempo e cambiata, 409 e niente si scrive. Puo essere anche una
  tariffa con un'altra data: cosi si sposta una data sbagliata senza lasciare in vigore quella vecchia.
- Audit con codici fissi: bersaglio la riga scritta, mai il valore.
"""

# ruff: noqa: E501 (SQL)
from __future__ import annotations

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, cataloghi, contesto, identita, parametri
from hcm_backend.realtime import Sessione

CH_TARIFFE = "statistiche.costi.configurare"  # PER-058
A_ELENCO = "tariffe.elenco"
A_IMPOSTA = "tariffe.imposta"
M_VOCE = "voce_non_disponibile"
M_CAMBIATA = "tariffa_cambiata"
M_MOTIVO = "motivo_richiesto"
TIPO = "economic_rate_revision"

Voce = Literal["orario_qualifica", "orario_operatore", "chilometro", "ricavo_prestazione"]
Motivo = Literal["valore_sbagliato", "data_sbagliata", "tariffa_mancante", "altro"]
UNITA: dict[str, str] = {"orario_qualifica": "ora", "orario_operatore": "ora", "chilometro": "km", "ricavo_prestazione": "visita"}  # fmt: skip
# solo nomi fissi: colonna della riga, e dove sta la voce
_COLONNA = {"orario_qualifica": "qualification_id", "orario_operatore": "operator_id", "ricavo_prestazione": "service_id"}  # fmt: skip


class TarNuova(BaseModel):
    """Una tariffa da una data in poi. `target_id`: la qualifica, la persona o la prestazione; nullo per il chilometro."""

    model_config = ConfigDict(extra="forbid")

    kind: Voce
    target_id: uuid.UUID | None = None
    value: Annotated[Decimal, Field(ge=0, le=100_000, max_digits=10, decimal_places=4)] | None
    effective_from: Annotated[date, Field(ge=date(2000, 1, 1), le=date(2200, 1, 1))]
    replaces: uuid.UUID | None = None
    correction_reason: Motivo | None = None


class TarRevisione(BaseModel):
    id: uuid.UUID
    value: Decimal | None
    effective_from: date
    correction_reason: Motivo | None
    created_at: datetime
    superseded_at: datetime | None


class TarVoce(BaseModel):
    """Le tariffe di una voce, dalla data piu recente; quelle superate restano in elenco."""

    kind: Voce
    target_id: uuid.UUID | None
    name: str | None
    active: bool
    revisions: list[TarRevisione]


class TarElenco(BaseModel):
    """`today`: il giorno prima del quale cambiare una tariffa corregge il passato."""

    today: date
    currency: Literal["EUR"] = "EUR"
    items: list[TarVoce]


_FUSI = text("SELECT DISTINCT timezone FROM site WHERE tenant_id = :t")
# anche chi non e piu attivo: le visite gia fatte hanno bisogno della sua tariffa
_VOCI = text(
    """
SELECT v.kind, v.id, v.name, v.active, COALESCE(r.righe, '[]') AS righe
FROM (
    SELECT 1 AS ordine, 'orario_qualifica' AS kind, id, label AS name, active FROM qualification WHERE tenant_id = :t
    UNION ALL SELECT 2, 'chilometro', NULL, NULL, true
    UNION ALL SELECT 3, 'ricavo_prestazione', id, name, active FROM service_catalog WHERE tenant_id = :t
    UNION ALL SELECT 4, 'orario_operatore', id, last_name || ' ' || first_name || ' (' || code || ')', status = 'attivo' FROM operator WHERE tenant_id = :t
) v
LEFT JOIN LATERAL (
    SELECT jsonb_agg(jsonb_build_object('id', x.id, 'value', CAST(x.value AS text), 'effective_from', x.effective_from, 'correction_reason', x.correction_reason,
        'created_at', x.created_at, 'superseded_at', x.superseded_at) ORDER BY x.effective_from DESC, x.created_at DESC, x.id) AS righe
    FROM economic_rate_revision x
    WHERE x.tenant_id = :t AND x.rate_kind = v.kind AND COALESCE(x.qualification_id, x.operator_id, x.service_id) IS NOT DISTINCT FROM v.id
) r ON true
WHERE CAST(:kind AS text) IS NULL OR (v.kind = :kind AND v.id IS NOT DISTINCT FROM CAST(:voce AS uuid))
ORDER BY v.ordine, lower(v.name), v.id
"""
)
_IN_VIGORE = text(
    "SELECT id, effective_from FROM economic_rate_revision WHERE tenant_id = :t AND rate_kind = :kind AND superseded_at IS NULL "
    "AND COALESCE(qualification_id, operator_id, service_id) IS NOT DISTINCT FROM CAST(:voce AS uuid) AND (effective_from = :dal OR id = CAST(:vista AS uuid))"
)
_SUPERA = text(
    "UPDATE economic_rate_revision SET superseded_at = clock_timestamp(), superseded_by = :chi WHERE tenant_id = :t AND id = :i"
)
_SCRIVI = text(
    "INSERT INTO economic_rate_revision (tenant_id, rate_kind, qualification_id, operator_id, service_id, unit, value, effective_from, correction_reason, created_by) "
    "VALUES (:t, :kind, :qualification_id, :operator_id, :service_id, :unita, :euro, :dal, :motivo, :chi) RETURNING id"
)


class ServizioTariffe:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    async def _direzione(self, conn: AsyncConnection, sessione: Sessione) -> identita.Attore:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        cataloghi.scrittura_azienda_consentita(attore, CH_TARIFFE)
        return attore

    async def verifica(self, sessione: Sessione) -> None:
        """Dipendenza della scrittura: chi non puo riceve 403 registrato anche con un corpo malformato."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_IMPOSTA, "azienda"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await self._direzione(conn, sessione)

    async def _oggi(self, conn: AsyncConnection, tenant: uuid.UUID) -> date:
        """Il giorno di oggi nelle sedi; se sono in giorni diversi, il piu avanti: un giorno gia finito in una sede e passato."""
        ora = self.orologio()
        fusi = (await conn.execute(_FUSI, {"t": tenant})).scalars()
        return max(ora.astimezone(ZoneInfo(f)).date() for f in fusi)

    @staticmethod
    async def _voci(
        conn: AsyncConnection, tenant: uuid.UUID, kind: str | None = None, voce: uuid.UUID | None = None
    ) -> list[TarVoce]:
        righe = await conn.execute(_VOCI, {"t": tenant, "kind": kind, "voce": voce})
        return [
            TarVoce(kind=k, target_id=i, name=n, active=a, revisions=[TarRevisione(**x) for x in rev])
            for k, i, n, a, rev in righe
        ]

    async def elenco(self, sessione: Sessione) -> TarElenco:
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO, "azienda"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._direzione(conn, sessione)
            return TarElenco(
                today=await self._oggi(conn, attore.tenant_id), items=await self._voci(conn, attore.tenant_id)
            )

    async def imposta(self, sessione: Sessione, d: TarNuova) -> TarVoce:
        async with (
            account.registra_negazioni(self.registro, sessione, A_IMPOSTA, "azienda"),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await parametri.blocca_azienda(conn, sessione.tenant_id)  # una scrittura alla volta; sedi attuali
            attore = await self._direzione(conn, sessione)
            t = attore.tenant_id
            if (d.target_id is None) != (d.kind == "chilometro"):
                raise account.RichiestaNonValida("voce_non_valida", oggetto=CH_TARIFFE, campo="target_id")
            if not await self._esiste(conn, t, d):
                raise account.NonTrovato(M_VOCE, None, None, CH_TARIFFE)
            oggi = await self._oggi(conn, t)
            chiave = {
                "t": t,
                "kind": d.kind,
                "voce": d.target_id,
                "dal": d.effective_from,
                "vista": d.replaces,
            }
            # quella con la stessa data e quella da sostituire devono essere la stessa, oppure la data nuova e libera
            toccate = {r.id: r.effective_from for r in await conn.execute(_IN_VIGORE, chiave)}
            if set(toccate) != ({d.replaces} if d.replaces else set()):
                raise account.ConflittoRisorsa(M_CAMBIATA, None, None, CH_TARIFFE)
            passato = min(d.effective_from, *toccate.values(), oggi) < oggi
            if passato and d.correction_reason is None:
                raise account.RichiestaNonValida(M_MOTIVO, oggetto=CH_TARIFFE, campo="correction_reason")
            for vista in toccate:
                await conn.execute(_SUPERA, {"t": t, "i": vista, "chi": attore.account_id})
            colonne = dict.fromkeys(_COLONNA.values()) | (
                {_COLONNA[d.kind]: d.target_id} if d.target_id else {}
            )
            valori = {
                "t": t, "kind": d.kind, "unita": UNITA[d.kind], "euro": d.value, "dal": d.effective_from, "chi": attore.account_id,
                # una data da oggi in poi non corregge niente: il motivo non si salva
                "motivo": d.correction_reason if passato else None, **colonne,
            }  # fmt: skip
            nuova = (await conn.execute(_SCRIVI, valori)).scalar_one()
            evento = account.evento_audit(
                attore, A_IMPOSTA, "consentito", nuova, set(), oggetto=CH_TARIFFE, tipo=TIPO
            )
            if evento is not None:
                await self.registro.registra(evento, conn)
            return (await self._voci(conn, t, d.kind, d.target_id))[0]

    @staticmethod
    async def _esiste(conn: AsyncConnection, tenant: uuid.UUID, d: TarNuova) -> bool:
        if d.kind == "chilometro":
            return True
        tabella = {"orario_qualifica": "qualification", "orario_operatore": "operator", "ricavo_prestazione": "service_catalog"}[d.kind]  # fmt: skip
        cerca = text(f"SELECT 1 FROM {tabella} WHERE tenant_id = :t AND id = :i")  # noqa: S608 (nome fisso)
        return (await conn.execute(cerca, {"t": tenant, "i": d.target_id})).first() is not None
