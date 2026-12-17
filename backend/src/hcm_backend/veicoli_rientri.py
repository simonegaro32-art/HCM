"""Rientro del mezzo in sede (W-VEH-007; REQ-VEH-007, CA-VEH-007-01, BR-VEH-004; HCM-07 §8 e DAT-011;
DEC-63 `vehicle_preparation_minutes`; DEC-75).

DEC-75 (scelta D8 del titolare): il rientro ordinario segue l'agenda dell'Operatore e i rientri non previsti
hanno un pulsante nell'app (M08); in entrambi i casi il rientro REALE nasce da un'azione di una persona, mai
dal solo orario stimato. Fino all'app, e poi come riserva, lo registra l'Amministrativo dall'hub: e quello
che fanno queste rotte (`source = 'hub'`).

Rotte `S` (guardia di sede, rilettura con `sedi.verifica_in` nella propria transazione), permesso
`operativo.risorse.gestire` (PER-031) come il resto dei veicoli:

- `POST S/vehicles/{id}/returns`: registra un rientro. `returned_at` assente = adesso; nel futuro (oltre la
  tolleranza di 5 minuti) o piu vecchio di 24 ore = 422 (`rientro_non_valido`): una registrazione tardiva
  della stessa giornata e ammessa, una riscrittura del passato no. `preparation_minutes` assente = valore
  EFFICACE del parametro della sede (DEC-63, iniziale 0; 0-60). Con una preparazione che finisce dopo adesso
  nasce, nella stessa transazione, un'indisponibilita `preparazione` con origine `rientro`
  `[max(rientro, adesso), rientro + preparazione)`: il mezzo resta indisponibile fino alla sua fine
  (CA-VEH-007-01), con le stesse regole delle altre (calendario, fine anticipata, annullamento). Senza
  preparazione, o se e gia trascorsa, nessun blocco: il mezzo e subito riutilizzabile. Nessun `If-Match`: il
  fatto reale non aspetta (come le indisponibilita). Un veicolo non attivo puo comunque rientrare.
- `GET S/vehicles/{id}/returns`: gli ultimi rientri (al piu 50), dall'ultimo registrato.

`rientro_reale` e la regola PURA che l'assegnazione dei mezzi (W-VEH-001) usera per «evitare l'utilizzo
prima del rientro»: dopo un'uscita il mezzo torna libero solo al primo rientro registrato; senza rientro e
ancora fuori (None), qualunque sia l'orario stimato.

Dati: soli istanti, codici e UUID; codice e targa del veicolo mai in audit, eventi, log o errori.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, identita, parametri
from hcm_backend.veicoli import (
    _BLOCCHI_COLONNE,
    _BLOCCO_PER_ID,
    CH_RISORSE,
    INIZIO_DA_ADESSO,
    M_STATO,
    Indisponibilita,
    ServizioVeicoli,
    _blocco,
    _vincolo,
)

A_RIENTRO_ELENCO = "veicoli.rientro_elenco"
A_RIENTRO_REGISTRA = "veicoli.rientro_registra"
M_RIENTRO = "rientro_non_valido"
PARAMETRO_PREPARAZIONE = "vehicle_preparation_minutes"
TOLLERANZA_FUTURO = timedelta(minutes=5)  # scarto fra gli orologi di chi registra e del server
RITARDO_MASSIMO = timedelta(hours=24)  # registrazione tardiva ammessa, non oltre
RIENTRI_MASSIMI = 50


def rientro_reale(uscita: datetime, rientri: Iterable[datetime]) -> datetime | None:
    """Il primo rientro registrato a partire dall'uscita; None = il mezzo e ancora fuori (mai dedotto da una
    stima, BR-VEH-004)."""
    dopo = [r for r in rientri if r >= uscita]
    return min(dopo) if dopo else None


class NuovoRientro(BaseModel):
    """Corpo (facoltativo) di `POST S/vehicles/{id}/returns`."""

    model_config = ConfigDict(extra="forbid")

    returned_at: AwareDatetime | None = None
    preparation_minutes: int | None = Field(default=None, ge=0, le=60)


class Rientro(BaseModel):
    id: uuid.UUID
    vehicle_id: uuid.UUID
    returned_at: datetime
    recorded_at: datetime
    source: Literal["hub"]
    recorded_by: uuid.UUID
    preparation_minutes: int
    # Periodo di preparazione nato col rientro (None: mezzo subito riutilizzabile)
    preparation: Indisponibilita | None = None


class ElencoRientri(BaseModel):
    items: list[Rientro]


_RIENTRO_CREA = text(
    "INSERT INTO vehicle_operational_event (tenant_id, vehicle_id, type, occurred_at, source, recorded_by, "
    "preparation_minutes, preparation_unavailability_id) "
    "VALUES (:t, :v, 'rientro', :quando, 'hub', :by, :minuti, :blocco) "
    "RETURNING id, recorded_at"
)
_PREPARAZIONE_CREA = text(
    "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, source, created_by) "
    "VALUES (:t, :v, tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)'), 'preparazione', "
    "'rientro', :by) RETURNING id"
)
_RIENTRI = text(
    "SELECT e.id, e.vehicle_id, e.occurred_at, e.recorded_at, e.source, e.recorded_by, "  # noqa: S608
    f"e.preparation_unavailability_id, e.preparation_minutes, {_BLOCCHI_COLONNE} "
    "FROM vehicle_operational_event e LEFT JOIN vehicle_unavailability u ON u.tenant_id = e.tenant_id "
    "AND u.vehicle_id = e.vehicle_id AND u.id = e.preparation_unavailability_id "
    "WHERE e.tenant_id = :t AND e.vehicle_id = :v AND e.type = 'rientro' "
    "ORDER BY e.recorded_at DESC, e.id DESC LIMIT :n"
)
_ISTANTI = "vehicle_operational_event_istanti"


class ServizioRientri(ServizioVeicoli):
    """Stessa transazione, audit e controllo di permesso dei veicoli (`ServizioVeicoli`)."""

    async def elenco_rientri(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, veicolo: uuid.UUID
    ) -> ElencoRientri:
        self._consentito(attore, sede)
        await self._riga(conn, attore, sede, veicolo, False)
        adesso = self.orologio()
        righe = (
            await conn.execute(_RIENTRI, {"t": attore.tenant_id, "v": veicolo, "n": RIENTRI_MASSIMI})
        ).all()
        return ElencoRientri(
            items=[self._rientro(r, None if r[6] is None else _blocco(r[8:], adesso)) for r in righe]
        )

    @staticmethod
    def _rientro(riga: Any, preparazione: Indisponibilita | None) -> Rientro:
        return Rientro(
            id=riga[0],
            vehicle_id=riga[1],
            returned_at=riga[2],
            recorded_at=riga[3],
            source=riga[4],
            recorded_by=riga[5],
            preparation_minutes=int(riga[7]),
            preparation=preparazione,
        )

    async def registra_rientro(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        veicolo: uuid.UUID,
        dati: NuovoRientro,
    ) -> Rientro:
        self._consentito(attore, sede)
        adesso = self.orologio()
        await self._riga(conn, attore, sede, veicolo, True)  # serializza con modifiche e altri blocchi
        quando = dati.returned_at or adesso
        if quando > adesso + TOLLERANZA_FUTURO or quando < adesso - RITARDO_MASSIMO:
            raise account.RichiestaNonValida(M_RIENTRO, veicolo, {sede}, CH_RISORSE, "returned_at")
        minuti = dati.preparation_minutes
        if minuti is None:
            minuti = int(await parametri.valore_di_sede(conn, attore.tenant_id, sede, PARAMETRO_PREPARAZIONE))
        fine = quando + timedelta(minutes=minuti)
        blocco: uuid.UUID | None = None
        try:
            async with conn.begin_nested():
                if minuti > 0 and fine > adesso:
                    blocco = (
                        await conn.execute(
                            _PREPARAZIONE_CREA,
                            {
                                "t": attore.tenant_id,
                                "v": veicolo,
                                "da": max(quando, adesso),
                                "a": fine,
                                "by": attore.account_id,
                            },
                        )
                    ).scalar_one()
                nuovo = (
                    await conn.execute(
                        _RIENTRO_CREA,
                        {
                            "t": attore.tenant_id,
                            "v": veicolo,
                            "quando": quando,
                            "by": attore.account_id,
                            "minuti": minuti,
                            "blocco": blocco,
                        },
                    )
                ).one()
        except IntegrityError as exc:  # istanti rifiutati dal DB (orologi divergenti): mai un 500
            if _vincolo(exc)[1] == _ISTANTI:  # rientro fuori finestra per l'orologio del database
                raise account.RichiestaNonValida(
                    M_RIENTRO, veicolo, {sede}, CH_RISORSE, "returned_at"
                ) from exc
            raise account.TransizioneNonValida(M_STATO, veicolo, {sede}, CH_RISORSE) from exc
        preparazione: Indisponibilita | None = None
        await self._scrivi_evento(conn, attore, veicolo, "rientro_registrato", blocco=blocco)
        if blocco is not None:
            await self._scrivi_evento(conn, attore, veicolo, "indisponibilita_registrata", blocco=blocco)
            riga = (
                await conn.execute(_BLOCCO_PER_ID, {"t": attore.tenant_id, "v": veicolo, "i": blocco})
            ).one()
            preparazione = _blocco(riga, adesso)
        # preparazione ritagliata ad adesso (rientro registrato in ritardo): motivo in audit, come i fermi
        motivo = INIZIO_DA_ADESSO if blocco is not None and quando < adesso else ""
        await self._audit(conn, attore, A_RIENTRO_REGISTRA, veicolo, sede, motivo)
        return Rientro(
            id=nuovo[0],
            vehicle_id=veicolo,
            returned_at=quando,
            recorded_at=nuovo[1],
            source="hub",
            recorded_by=attore.account_id,
            preparation_minutes=minuti,
            preparation=preparazione,
        )
