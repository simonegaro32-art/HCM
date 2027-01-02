"""Pagina delle statistiche come la vuole ognuno: gruppi da vedere, ordine e viste salvate (W-REP-001, W-REP-006; REQ-REP-001, REQ-REP-006;
HCM-07 `dashboard_preference`; HCM-08 API-015 `T/reporting/dashboard-preference`; DEC-204; DoR M10 §7).

- Solo la Direzione, e solo la propria: una riga per account, senza sede. Nessuna condivisione.
- Una vista ricorda le SCELTE (periodo, sedi, filtri, confronto), mai i numeri: chi la apre ricalcola, con i permessi di quel momento.
- Periodi relativi («mese scorso») oppure date fisse. Una sede o una prestazione salvata che poi non e piu disponibile resta nella vista:
  lo decide il calcolo, che rilegge il mandato. Qui gli id non si controllano e non si dice se esistono.
- Disporre la pagina non cambia le definizioni: solo elenchi chiusi, nessuna formula, soglia o obiettivo (REQ-REP-008, STAT-018).
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import json
import uuid
from datetime import date
from typing import Annotated, Any, Literal, get_args

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, contesto, indicatori, osservabilita, statistiche
from hcm_backend.realtime import Sessione

A_DISPOSIZIONE = "statistiche.disposizione"
# VALORE PROVVISORIO (DEC-204)
VISTE_MASSIME = 10

# i gruppi di indicatori, e i motivi che nella pagina sono una tabella a parte
RepPannelloNome = indicatori.Gruppo | Literal["motivi"]
PANNELLI: tuple[str, ...] = (*get_args(indicatori.Gruppo), "motivi")


class _Chiuso(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RepPannello(_Chiuso):
    panel: RepPannelloNome
    visible: bool = True


class RepVista(_Chiuso):
    """Le scelte della pagina con un nome. Le date, con la fine esclusa, ci sono solo se il periodo e `date`."""

    label: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]
    # la vista con cui si apre la pagina; al massimo una
    is_default: bool = False
    period: Literal["mese_scorso", "questo_mese", "ultimi_7", "date"]
    period_start: statistiche.Giorno | None = None
    period_end: statistiche.Giorno | None = None
    show: Literal["numeri", "periodo", "sedi", "andamento"]
    compare: Literal["precedente", "anno_prima", "date"] | None = None
    compare_start: statistiche.Giorno | None = None
    compare_end: statistiche.Giorno | None = None
    step: statistiche.Passo | None = None
    metric: str | None = None
    # nullo = tutte le sedi del mandato, anche quelle che arriveranno
    site_ids: Annotated[list[uuid.UUID], Field(min_length=1, max_length=statistiche.SEDI_MASSIME)] | None = (
        None
    )
    filters: statistiche.RepFiltri = statistiche.RepFiltri()

    @field_validator("label")
    @classmethod
    def _nome(cls, v: str) -> str:
        if any(not c.isprintable() for c in v):
            raise ValueError("caratteri non ammessi")
        return v

    @model_validator(mode="after")
    def _coerente(self) -> RepVista:
        _date(self.period == "date", self.period_start, self.period_end)
        _date(self.compare == "date", self.compare_start, self.compare_end)
        if (self.show == "periodo") != (self.compare is not None):
            raise ValueError("compare serve solo per confrontare due periodi")
        if (self.show == "andamento") != (self.step is not None and self.metric is not None) or (
            (self.step is None) != (self.metric is None)
        ):
            raise ValueError("step e metric servono insieme, solo per l'andamento")
        if self.metric is not None and self.metric not in indicatori.CONFRONTABILI:
            raise ValueError("indicatore non confrontabile")
        return self


def _date(servono: bool, da: date | None, a: date | None) -> None:
    if servono != (da is not None) or servono != (a is not None):
        raise ValueError("le date servono solo con un periodo scelto a mano")
    if da is not None and a is not None and not da < a:
        raise ValueError("la fine viene prima dell'inizio")


class RepDisposizione(_Chiuso):
    """Tutti i pannelli, ciascuno una volta, nell'ordine scelto, e le viste. Il salvataggio sostituisce tutto."""

    panels: list[RepPannello] = Field(max_length=len(PANNELLI))
    views: list[RepVista] = Field(max_length=VISTE_MASSIME)

    @field_validator("panels")
    @classmethod
    def _tutti(cls, v: list[RepPannello]) -> list[RepPannello]:
        if sorted(p.panel for p in v) != sorted(PANNELLI):
            raise ValueError("servono tutti i pannelli, una volta ciascuno")
        return v

    @field_validator("views")
    @classmethod
    def _distinte(cls, v: list[RepVista]) -> list[RepVista]:
        if len({x.label.casefold() for x in v}) != len(v):
            raise ValueError("due viste con lo stesso nome")
        if sum(x.is_default for x in v) > 1:
            raise ValueError("una sola vista predefinita")
        return v


class RepDisposizioneUscita(RepDisposizione):
    version: int  # 0 = mai salvata: e la disposizione di partenza


_MIA = "tenant_id = :t AND account_id = :a AND dashboard_kind = 'statistiche'"
_LOCK = text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))")
_LEGGI = text(f"SELECT layout_spec, version FROM dashboard_preference WHERE {_MIA}")  # noqa: S608
_CREA = text(
    "INSERT INTO dashboard_preference (tenant_id, account_id, dashboard_kind, layout_spec) "
    "VALUES (:t, :a, 'statistiche', CAST(:corpo AS jsonb))"
)
_SALVA = text(f"UPDATE dashboard_preference SET layout_spec = CAST(:corpo AS jsonb) WHERE {_MIA}")  # noqa: S608


def _pannelli(salvati: list[dict[str, Any]]) -> list[RepPannello]:
    """Un pannello nato dopo il salvataggio si aggiunge in fondo, uno che non c'e piu si toglie: la pagina si apre sempre."""
    noti = [RepPannello(**p) for p in salvati if p["panel"] in PANNELLI]
    visti = {p.panel for p in noti}
    return [*noti, *(RepPannello(panel=n) for n in PANNELLI if n not in visti)]  # type: ignore[arg-type]


def _viste(salvate: list[dict[str, Any]]) -> list[RepVista]:
    """Una vista che il registro di oggi non ammette piu (un indicatore tolto) non si puo aprire: si lascia fuori, e le altre restano."""
    buone = []
    for v in salvate:
        try:
            buone.append(RepVista.model_validate(v))
        except ValidationError as exc:
            osservabilita.log().warning(
                "statistiche.vista_non_valida", errori=[e["type"] for e in exc.errors()]
            )
    return buone


class ServizioDisposizione:
    def __init__(self, statistiche_: statistiche.ServizioStatistiche) -> None:
        self.statistiche = statistiche_

    @staticmethod
    async def _leggi(conn: AsyncConnection, p: dict[str, Any]) -> RepDisposizioneUscita:
        r = (await conn.execute(_LEGGI, p)).one_or_none()
        if r is None:
            return RepDisposizioneUscita(panels=_pannelli([]), views=[], version=0)
        return RepDisposizioneUscita(
            panels=_pannelli(r[0]["panels"]), views=_viste(r[0]["views"]), version=r[1]
        )

    async def leggi(self, sessione: Sessione) -> RepDisposizioneUscita:
        s = self.statistiche
        async with (
            account.registra_negazioni(s.registro, sessione, A_DISPOSIZIONE, "azienda"),
            contesto.transazione_async(s.engine, sessione) as conn,
        ):
            attore, _ = await s.direzione(conn, sessione)
            return await self._leggi(conn, {"t": attore.tenant_id, "a": attore.account_id})

    async def salva(self, sessione: Sessione, versione: int, dati: RepDisposizione) -> RepDisposizioneUscita:
        s = self.statistiche
        corpo = json.dumps(dati.model_dump(mode="json"))
        async with (
            account.registra_negazioni(s.registro, sessione, A_DISPOSIZIONE, "azienda"),
            contesto.transazione_async(s.engine, sessione) as conn,
        ):
            attore, _ = await s.direzione(conn, sessione)
            p = {"t": attore.tenant_id, "a": attore.account_id}
            # uno alla volta: due finestre della stessa persona non si sovrascrivono in silenzio
            await conn.execute(_LOCK, {"k": f"statistiche:disposizione:{p['t']}:{p['a']}"})
            if (await self._leggi(conn, p)).version != versione:
                raise account.VersioneDiversa("versione_diversa", None, None, statistiche.CH_STATISTICHE)
            await conn.execute(_CREA if versione == 0 else _SALVA, {**p, "corpo": corpo})
            return await self._leggi(conn, p)
