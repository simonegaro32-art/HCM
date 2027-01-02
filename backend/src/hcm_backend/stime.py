"""Stime di viaggio dal servizio esterno: richiesta, riuso fino alla scadenza, servizio fermo (W-OPT-013, W-OPT-016;
REQ-OPT-013/016; CA-OPT-013-01, CA-OPT-016-01; HCM-08 API-025, API-026; DEC-122...124; DoR M07 §5).

`Stime.con_stime(lavoro)` esegue un calcolo che usa i tempi di viaggio. Il primo giro segna le tratte che mancano
(`viaggi.raccolta`), si chiedono al servizio FUORI da ogni transazione, si salvano con la loro scadenza e si ricomincia,
finche non manca piu nulla. Con le stime gia presenti il calcolo gira una volta sola. Si chiedono solo tratte che servono
a risorse gia filtrate, una volta sola per lavoro, a gruppi e fino a un massimo.

Se il servizio non risponde l'ultimo giro usa solo cio che e ancora valido: dove manca una stima l'esito e
`dati_non_disponibili`, quindi nessuna nuova conferma; le visite confermate restano come sono. Nessun tempo inventato e
nessun secondo fornitore. Si riprova alla richiesta successiva dell'utente e a ogni riesame periodico della sede.

Al servizio vanno solo due punti e un'ora di partenza (`viaggi.Tratta`): nessun nome, indirizzo o identificativo. Nei log
solo conteggi.
"""

# ruff: noqa: E501 (testo lungo; SQL)
from __future__ import annotations

import hashlib
import math
import time
import uuid
from collections.abc import Awaitable, Callable, Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import lru_cache
from typing import Any

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, ambito, contesto, osservabilita, viaggi
from hcm_backend.giri import GiroAttivo
from hcm_backend.integrazioni import Adattatore, ErroreProvider, Politica, ProviderNonDisponibile
from hcm_backend.viaggi import ChiaveStima, Estremi, Punto, TempiNoti, Tratta

SERVIZIO = "routes"
# PROVVISORI (TBD-25, DEC-123): da rivedere con i termini del fornitore vero
VALIDITA_ORE = 24
REGOLA_RIUSO = "finta-1"
METRI_MASSIMI = 50_000_000  # piu del giro della Terra: oltre e un errore del servizio, e non entrerebbe nemmeno nel database
POLITICA = Politica(timeout=3.0, tentativi=2)  # chi cerca aspetta la risposta: pochi secondi, non di piu
ATTESA_MASSIMA_S = 20.0  # per un solo lavoro, dalla prima richiesta: oltre non si chiede altro
GIRI_MASSIMI = 6
TRATTE_PER_CHIAMATA = 100
TRATTE_MASSIME = 6000  # per un solo lavoro; oltre, le altre restano senza stima e l'esito lo dice
MARGINE_PERIODO = timedelta(hours=3)  # tratte che cominciano prima o finiscono dopo il periodo letto
_IDS = ARRAY(PGUUID(as_uuid=True))

_VALIDE = text(
    "SELECT origin_ref, destination_ref, departure_at, nominal_duration_s FROM travel_estimate "
    "WHERE tenant_id = :t AND site_id = :s AND departure_at BETWEEN :da AND :a AND valid_until > clock_timestamp() "
    "AND source = :fonte AND reuse_policy_version = :regola"
)
_SALVA = text(
    "INSERT INTO travel_estimate (tenant_id, site_id, origin_ref, destination_ref, departure_at, nominal_duration_s, "
    "distance_m, source, reuse_policy_version, valid_until) VALUES (:t, :s, :da, :a, :p, :sec, :m, :fonte, :regola, "
    "clock_timestamp() + make_interval(hours => :ore)) "
    "ON CONFLICT (tenant_id, site_id, origin_ref, destination_ref, departure_at) DO UPDATE SET "
    "nominal_duration_s = EXCLUDED.nominal_duration_s, distance_m = EXCLUDED.distance_m, source = EXCLUDED.source, "
    "reuse_policy_version = EXCLUDED.reuse_policy_version, valid_until = EXCLUDED.valid_until"
)
_SCADUTE = text(
    "DELETE FROM travel_estimate e USING (SELECT ctid FROM travel_estimate WHERE tenant_id = :t "
    "AND valid_until <= clock_timestamp() FOR UPDATE SKIP LOCKED) x WHERE e.tenant_id = :t AND e.ctid = x.ctid"
)
# i minuti con cui ogni giro e stato confermato, dalla partenza al rientro
_TRATTE_GIRI = text(
    "SELECT l.route_block_id, l.nominal_travel_s, b.anchor_coordinates[0], b.anchor_coordinates[1] FROM route_leg l "
    "JOIN route_block b ON b.tenant_id = l.tenant_id AND b.id = l.route_block_id "
    "JOIN route_stop f ON f.tenant_id = l.tenant_id AND f.id = l.from_stop_id "
    "WHERE l.tenant_id = :t AND l.route_block_id = ANY(:ids) ORDER BY l.route_block_id, f.stop_order"
).bindparams(bindparam("ids", type_=_IDS))


@lru_cache(maxsize=20_000)
def impronta(tenant: uuid.UUID, p: Punto) -> str:
    """Riferimento di un punto: uguale solo per lo stesso punto della stessa azienda."""
    return hashlib.sha256(f"{tenant}|{p.x!r}|{p.y!r}".encode()).hexdigest()


def chiave(tenant: uuid.UUID, t: Tratta) -> ChiaveStima:
    return impronta(tenant, t.da), impronta(tenant, t.a), t.partenza


async def _dei_giri(
    conn: AsyncConnection, tenant: uuid.UUID, sede: Punto | None, giri: Collection[GiroAttivo]
) -> dict[tuple[Punto, Punto, Estremi, datetime], int]:
    """I minuti confermati di ogni tratta, legati alle visite agli estremi, ai loro domicili e ai loro orari. Da e verso
    la sede valgono solo se la sede e ancora dov'era."""
    if not giri:
        return {}
    minuti: dict[uuid.UUID, list[int]] = {}
    ancora: dict[uuid.UUID, Punto | None] = {}
    for b, secondi, x, y in await conn.execute(_TRATTE_GIRI, {"t": tenant, "ids": [g.id for g in giri]}):
        minuti.setdefault(b, []).append(math.ceil(secondi / 60))
        ancora[b] = Punto(float(x), float(y)) if x is not None else None
    esito: dict[tuple[Punto, Punto, Estremi, datetime], int] = {}
    for g in giri:
        tratte = minuti.get(g.id, [])
        if len(tratte) != len(g.fermate) + 1:  # giro ricomposto senza stime: le tratte non sono scritte
            continue
        base = sede if sede is not None and ancora[g.id] == sede else None
        tappe = [(base, None), *((f.domicilio, f.occorrenza) for f in g.fermate), (base, None)]
        # la prima tratta si conosce dall'arrivo, le altre dalla partenza (come `giri.calcola`)
        istanti = [g.fermate[0].inizio, *(f.fine for f in g.fermate)]
        for n, m in enumerate(tratte):
            (da, prima), (a, dopo) = tappe[n], tappe[n + 1]
            if da is not None and a is not None:
                esito[(da, a, (prima, dopo), istanti[n])] = m
    return esito


async def leggi(
    conn: AsyncConnection,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    fuso: str,
    coordinate: Punto | None,
    da: datetime,
    a: datetime,
    giri: Collection[GiroAttivo] = (),
) -> TempiNoti:
    """I tempi noti per il periodo `[da, a)`: stime non scadute e minuti dei `giri` confermati."""
    righe = await conn.execute(
        _VALIDE,
        {
            "t": tenant,
            "s": sede,
            "da": da - MARGINE_PERIODO,
            "a": a + MARGINE_PERIODO,
            "fonte": viaggi.NOME_PROVIDER,
            "regola": REGOLA_RIUSO,
        },
    )
    return TempiNoti(
        fuso,
        lambda t: chiave(tenant, t),
        {(o, d, p): math.ceil(s / 60) for o, d, p, s in righe},
        await _dei_giri(conn, tenant, coordinate, giri),
    )


@lru_cache(maxsize=1)
def adattatore_predefinito() -> Adattatore:
    """Uno per processo: l'interruttore dopo troppi errori vale per tutte le richieste di quel
    processo (DEC-217). Solo il fornitore finto (DEC-88)."""
    return Adattatore(SERVIZIO, viaggi.MatriceFinta(), POLITICA)


@dataclass(frozen=True)
class _Stima:
    tratta: Tratta
    secondi: int
    metri: int | None


class Stime:
    def __init__(self, engine: AsyncEngine, adattatore: Adattatore | None = None) -> None:
        self.engine, self.adattatore = engine, adattatore or adattatore_predefinito()

    async def con_stime[T](self, tenant: uuid.UUID, sede: uuid.UUID, lavoro: Callable[[], Awaitable[T]]) -> T:
        """Esegue `lavoro` con tutte le stime che gli servono. `lavoro` apre e chiude da se le proprie transazioni e
        chiama `viaggi.esigi_completi()` prima di ogni scrittura definitiva e prima di restituire: un esito calcolato con
        tratte mancanti si butta e si ricomincia."""
        chieste: set[Tratta] = set()
        scadenza: float | None = None
        for _ in range(GIRI_MASSIMI):
            with viaggi.raccolta() as r:
                try:
                    esito = await lavoro()
                except viaggi.StimeMancanti:
                    pass
                except account.ErroreAccount:
                    if not r.mancanti:
                        raise
                    # un rifiuto calcolato con tratte mancanti (per esempio un orario diverso) puo non essere vero
                else:
                    if r.mancanti:
                        raise RuntimeError("esito calcolato con stime di viaggio mancanti")
                    return esito
                nuove = sorted(r.mancanti - chieste)[: TRATTE_MASSIME - len(chieste)]
            if not nuove:
                break
            chieste.update(nuove)
            if scadenza is None:
                scadenza = time.monotonic() + ATTESA_MASSIMA_S
            if not await self._chiedi(tenant, sede, r.fuso, nuove, scadenza):
                break
        osservabilita.log().warning("viaggi.stime_mancanti", chieste=len(chieste))
        return await lavoro()

    async def _chiedi(
        self, tenant: uuid.UUID, sede: uuid.UUID, fuso: str, tratte: Sequence[Tratta], scadenza: float
    ) -> bool:
        """Chiede e salva. False se il servizio non e utilizzabile o il tempo e finito: cio che e arrivato prima resta
        salvato."""
        for i in range(0, len(tratte), TRATTE_PER_CHIAMATA):
            if time.monotonic() >= scadenza:
                return False
            gruppo = tratte[i : i + TRATTE_PER_CHIAMATA]
            corpo = {
                "fuso": fuso,
                "tratte": [
                    {"da": [t.da.x, t.da.y], "a": [t.a.x, t.a.y], "partenza": t.partenza.isoformat()}
                    for t in gruppo
                ],
            }
            try:
                risposta = await self.adattatore.chiama("stime", corpo, unita=len(gruppo))
            except (ProviderNonDisponibile, ErroreProvider):
                return False
            await self._salva(tenant, sede, _valide(gruppo, risposta))
        return True

    async def _salva(self, tenant: uuid.UUID, sede: uuid.UUID, stime: Sequence[_Stima]) -> None:
        righe = [
            {
                "t": tenant,
                "s": sede,
                "da": impronta(tenant, x.tratta.da),
                "a": impronta(tenant, x.tratta.a),
                "p": x.tratta.partenza,
                "sec": x.secondi,
                "m": x.metri,
                "fonte": viaggi.NOME_PROVIDER,
                "regola": REGOLA_RIUSO,
                "ore": VALIDITA_ORE,
            }
            for x in stime
        ]
        if not righe:
            return
        righe.sort(key=lambda r: (r["da"], r["a"], r["p"]))  # stesso ordine per tutti: niente stallo

        async def scrivi() -> None:
            async with contesto.transazione_async(self.engine, tenant) as conn:
                await conn.execute(_SCADUTE, {"t": tenant})
                await conn.execute(_SALVA, righe)

        await ambito.ripeti_su_stallo(scrivi)


def _valide(tratte: Sequence[Tratta], risposta: dict[str, Any]) -> list[_Stima]:
    """Le stime utilizzabili di una risposta. Una tratta senza durata positiva resta senza stima; una risposta di
    lunghezza diversa non si sa a quali tratte appartenga e si scarta tutta."""
    voci = risposta.get("tratte")
    if not isinstance(voci, list) or len(voci) != len(tratte):
        osservabilita.log().warning("viaggi.risposta_non_valida", attese=len(tratte))
        return []
    esito = []
    for t, v in zip(tratte, voci, strict=True):
        secondi, metri = (v.get("secondi"), v.get("metri")) if isinstance(v, dict) else (None, None)
        if isinstance(secondi, int) and 0 < secondi <= 86_400:
            esito.append(
                _Stima(t, secondi, metri if isinstance(metri, int) and 0 <= metri <= METRI_MASSIMI else None)
            )
    return esito


__all__ = ["Stime", "adattatore_predefinito", "chiave", "impronta", "leggi"]
