"""Sorgente SIMULATA della posizione dei mezzi e controllo di ogni minuto (W-OPS-009, W-OPS-010, W-VEH-009; DEC-165, DEC-166).

- Nessun mezzo vero: `posizione` mette ogni mezzo dove dovrebbe trovarsi secondo il suo giro e gli orari previsti, in linea retta fra
  una tappa e l'altra. Serve alla demo e alle prove; il GPS vero aspetta TBD-13 e SV-27.
- Emette solo con `HCM_MEZZI_SIMULATI=1` e in un ambiente di prova detto per nome: altrove il programmatore continua senza posizioni.
- Il controllo (`programma`) gira sempre, anche senza sorgente: i rientri in ritardo non dipendono dalle posizioni.
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import os
import traceback
import uuid
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import contesto, mezzi_in_giro, osservabilita, parametri, previsioni
from hcm_backend.orari_reali import FINE_VISITA
from hcm_backend.viaggi import Punto

SOGGETTO_JOB = "mezzo."
AMBIENTI_AMMESSI = frozenset({"dev", "demo", "ci"})
_TAPPE = text(
    "SELECT f.route_block_id, (COALESCE(n.coordinates, CASE WHEN f.kind = 'sede' THEN s.coordinates END))[0], "
    "(COALESCE(n.coordinates, CASE WHEN f.kind = 'sede' THEN s.coordinates END))[1], "
    f"COALESCE((SELECT max(l.nominal_travel_s) FROM route_leg l WHERE l.tenant_id = f.tenant_id AND l.route_block_id = f.route_block_id AND l.to_stop_id = f.id), 0), {FINE_VISITA} "
    "FROM route_stop f JOIN site s ON s.tenant_id = f.tenant_id AND s.id = f.site_id "
    "LEFT JOIN visit_schedule_revision r ON r.tenant_id = f.tenant_id AND r.id = f.visit_schedule_revision_id "
    "LEFT JOIN visit_agreement_revision g ON g.tenant_id = r.tenant_id AND g.id = r.agreement_revision_id "
    "LEFT JOIN visit_address_snapshot n ON n.tenant_id = g.tenant_id AND n.id = g.address_snapshot_id "
    "WHERE f.tenant_id = :t AND f.route_block_id = ANY(:ids) ORDER BY f.route_block_id, f.stop_order"
).bindparams(bindparam("ids", type_=ARRAY(PGUUID(as_uuid=True))))


@dataclass(frozen=True)
class Tappa:
    """`viaggio`: da quella prima. `fine`: quando si riparte; nullo dove il giro finisce o comincia."""

    punto: Punto
    viaggio: timedelta
    fine: datetime | None


def posizione(partenza: datetime, tappe: Sequence[Tappa], ora: datetime) -> Punto:
    """Dove sarebbe il mezzo a `ora`: in viaggio fra due tappe, oppure fermo a una."""
    qui, da = tappe[0].punto, partenza
    for x in tappe[1:]:
        arrivo = da + x.viaggio
        if ora < arrivo:
            quota = max(0.0, (ora - da) / x.viaggio)
            return Punto(qui.x + (x.punto.x - qui.x) * quota, qui.y + (x.punto.y - qui.y) * quota)
        qui, da = x.punto, max(arrivo, x.fine or arrivo)
        if ora < da:
            break
    return qui


def attivo() -> bool:
    if os.environ.get("HCM_MEZZI_SIMULATI") != "1":
        return False
    if os.environ.get("HCM_ENVIRONMENT") not in AMBIENTI_AMMESSI:
        osservabilita.log().error("mezzi.simulatore_rifiutato")
        return False
    return True


async def emetti(conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, ora: datetime) -> int:
    """Un dato per ogni mezzo della sede con un giro in corso. Una tappa senza coordinate non si inventa: quel mezzo tace."""
    giri = mezzi_in_giro.in_corso(await mezzi_in_giro.fuori(conn, t, s, ora))
    if not giri:
        return 0
    soglia = int(await parametri.valore_di_sede(conn, t, s, mezzi_in_giro.SOGLIA_SEGNALE))
    tappe: dict[uuid.UUID, list[Tappa]] = defaultdict(list)
    senza: set[uuid.UUID] = set()
    for b, x, y, viaggio, fine in await conn.execute(_TAPPE, {"t": t, "ids": [r[0] for r in giri.values()]}):
        if x is None:
            senza.add(b)
        else:
            tappe[b].append(Tappa(Punto(float(x), float(y)), timedelta(seconds=viaggio), fine))
    emessi = 0
    for mezzo, r in giri.items():
        if tappe[r[0]] and r[0] not in senza:
            punto = posizione(r[2], tappe[r[0]], ora)
            emessi += await mezzi_in_giro.ricevi(conn, t, mezzo, punto, ora, ora, soglia)
    return emessi


def _fallito(evento: str, s: uuid.UUID, exc: Exception) -> None:
    """Tipo, codice del database e punto del codice; mai il messaggio, che puo contenere valori."""
    dove = traceback.extract_tb(exc.__traceback__)[-1:]
    osservabilita.log().error(
        evento, sede=str(s), errore=exc.__class__.__name__, sqlstate=getattr(getattr(exc, "orig", None), "sqlstate", None),
        punto=f"{os.path.basename(dove[0].filename)}:{dove[0].lineno}" if dove else None,
    )  # fmt: skip


async def programma(engine: AsyncEngine, t: uuid.UUID, ora: datetime) -> list[uuid.UUID]:
    """Ogni minuto, sede per sede. Restituisce i job da pubblicare: le alternative per le uscite che un ritardo impedisce."""
    async with contesto.transazione_async(engine, t) as conn:
        sedi = (await conn.execute(mezzi_in_giro.SEDI, {"t": t, "ora": ora})).scalars().all()
    lavori: list[uuid.UUID] = []
    simula = attivo()
    for s in sedi:
        if simula:  # a parte: una posizione che manca non ferma il controllo dei rientri
            try:
                async with contesto.transazione_async(engine, t) as conn:
                    await emetti(conn, t, s, ora)
            except Exception as exc:
                _fallito("mezzi.simulatore_fallito", s, exc)
        nuovi: list[uuid.UUID] = []
        try:
            async with contesto.transazione_async(engine, t) as conn:
                for blocco in await mezzi_in_giro.controlla(conn, t, s, ora):
                    lavoro = uuid.uuid4()
                    await previsioni.accoda(conn, t, s, lavoro, f"{SOGGETTO_JOB}{blocco}.{lavoro}")
                    nuovi.append(lavoro)
        except Exception as exc:  # le altre sedi non aspettano; questa si riprova fra un minuto
            _fallito("mezzi.controllo_fallito", s, exc)
            continue
        lavori += nuovi
    return lavori
