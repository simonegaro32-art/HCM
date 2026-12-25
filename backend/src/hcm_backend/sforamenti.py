"""Sforamenti reali dei turni (W-STA-006; REQ-STA-006, CA-STA-006-01, BR-RES-003/004, BR-URG-004; HCM-07
DAT-010 `operator_operational_event`, migrazione 0040; DEC-81).

CA-STA-006-01 ha due parti:
- «Rifiutare una nuova visita che termina dopo il turno includendo ritorno»: e il validatore puro di
  W-STA-016 (`fattibilita.verifica_entro_turno`, codice `rientro_oltre_turno`), senza alcuna deroga: lo
  straordinario non si pianifica mai. Le visite arrivano in M06.
- «Registrare uno sforamento reale mantenendo i tempi effettivi e segnalando il conflitto»: queste rotte.

D15 / DEC-81: in M05 lo sforamento lo registra l'Amministrativo (o la Direzione) dall'hub; l'Operatore lo
segnalera dall'app in M08 (`M/operational-events`). Rotte `S` (guardia di sede, rilettura con
`sedi.verifica_in` nella propria transazione), permesso `operativo.operatori.gestire` (PER-029, «disponibilita
e turni» degli operatori):

- `POST S/operators/{id}/overruns`: registra che il lavoro dell'operatore e finito DAVVERO a `ended_at` nel
  giorno di servizio `service_date` (data locale della sede: oggi o fino a 3 giorni fa). `ended_at` non nel
  futuro (tolleranza 5 minuti), non piu vecchio di 72 ore (valore provvisorio) e dentro il giorno di servizio
  (da mezzanotte a 36 ore dopo: un lavoro iniziato la sera puo finire dopo mezzanotte). Il fatto si registra
  SEMPRE cosi com'e: nessun `If-Match`, nessuna correzione dei tempi, nessuna modifica di turni o visite
  (BR-RES-004: mai annullamenti automatici ne alterazione dei dati reali). Il CONFLITTO si calcola sul turno
  in vigore nella sede e si fotografa nella riga (`sforamento`, regola pura): `oltre_turno` con la fine
  prevista del segmento di lavoro superato e i minuti di sforamento; `nessun_turno` se quel giorno
  l'operatore non ha turno nella sede. Un fine lavoro che cade DENTRO un segmento di lavoro (422
  `entro_il_turno`) o prima dell'inizio del turno (422 `prima_del_turno`) non e uno sforamento. Un fine
  lavoro mentre l'operatore lavorava per un'altra sede (trasferimento nel giorno) non si attribuisce a
  questa sede: 422 `fuori_dalla_sede`. Motivo da elenco chiuso
  provvisorio, nessuna nota libera (nessun dato clinico). `client_event_id` rende idempotente l'invio:
  lo stesso id con gli stessi dati restituisce il fatto gia registrato, con dati diversi 409
  `evento_duplicato`.
- `GET S/operators/{id}/overruns`: gli ultimi sforamenti registrati nella sede (al piu 50).

L'operatore deve lavorare per la sede nel giorno di servizio (sede principale fuori dai trasferimenti,
destinazione durante un trasferimento, W-STA-002); altrimenti 404 uniforme `operatore_non_disponibile`.
Un operatore oggi non attivo puo comunque avere uno sforamento di ieri.

Limiti dichiarati (DEC-81): nessuna rettifica in M05 (registro di sola aggiunta; rettifica per aggiunta con
l'app in M08); deduplica solo per `client_event_id` (due registrazioni dello stesso fine lavoro da due
schede restano due fatti: deduplica e priorita dei conflitti restano a TBD-05). L'elenco mostra alla sede
di destinazione anche gli sforamenti di trasferimenti passati.

Avvisi: l'anomalia e la riga stessa (con `conflict`), mostrata nell'hub. Avvisi operativi in tempo reale e
proposte di rimedio arrivano con le visite (M06) e l'app (M08).

Dati: audit con soli codici e UUID; nessun nome di operatore in audit, eventi, log o errori.
"""

from __future__ import annotations

import math
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, identita, permessi, rivalutazione
from hcm_backend.turni import (
    _ASSEGNAZIONI,
    _BLOCCA,
    Segmento,
    ServizioTurni,
    confini_giorno,
    intervalli_effettivi,
)

CH_OPERATORI = "operativo.operatori.gestire"  # PER-029 (D `A*`, A `S`, O `-`)
A_ELENCO = "operatori.sforamento_elenco"
A_REGISTRA = "operatori.sforamento_registra"
TIPO = "operator_operational_event"

M_OPERATORE = "operatore_non_disponibile"
M_GIORNO = "giorno_non_ammesso"
M_ISTANTE = "sforamento_non_valido"
M_ENTRO = "entro_il_turno"
M_PRIMA = "prima_del_turno"
M_ALTRA_SEDE = "fuori_dalla_sede"
M_STATO = "stato_cambiato"
M_DUPLICATO = "evento_duplicato"

Motivo = Literal["prestazione_prolungata", "traffico", "imprevisto", "altro"]
Conflitto = Literal["oltre_turno", "nessun_turno"]
GIORNI_INDIETRO = 3
TOLLERANZA_FUTURO = timedelta(minutes=5)
RITARDO_MASSIMO = timedelta(hours=72)  # provvisorio (DEC-81)
DURATA_GIORNO = timedelta(hours=36)  # un lavoro della sera puo finire dopo mezzanotte
ELENCO_MASSIMO = 50


class EventoDuplicato(account.ConflittoRisorsa):
    voce = (M_DUPLICATO, "Lo stesso invio e gia stato registrato con dati diversi")


@dataclass(frozen=True)
class Esito:
    """Conflitto fotografato alla registrazione."""

    conflitto: Conflitto
    fine_prevista: datetime | None = None
    minuti: int | None = None


def sforamento(segmenti: Iterable[Segmento], fine_effettiva: datetime) -> Esito | str:
    """Regola pura: il conflitto di un fine lavoro reale col turno. Non e uno sforamento (codice fisso) un
    fine lavoro dentro un segmento di lavoro (`entro_il_turno`) o prima dell'inizio del turno
    (`prima_del_turno`). Senza segmenti di lavoro (nessun turno o giorno esplicitamente senza turno):
    `nessun_turno`. Altrimenti il segmento di lavoro iniziato per ultimo prima del fine lavoro e quello
    superato, anche se il fine lavoro cade in una pausa o nella lacuna di un turno spezzato (il lavoro e
    continuato oltre la fine prevista di quel segmento): minuti arrotondati per eccesso."""
    lavori = sorted(s for s in segmenti if s.tipo == "lavoro")
    if not lavori:
        return Esito("nessun_turno")
    iniziati = [s for s in lavori if s.inizio < fine_effettiva]
    if not iniziati:
        return M_PRIMA
    if fine_effettiva <= iniziati[-1].fine:
        return M_ENTRO
    superato = iniziati[-1]
    minuti = math.ceil((fine_effettiva - superato.fine).total_seconds() / 60)
    return Esito("oltre_turno", superato.fine, minuti)


class NuovoSforamento(BaseModel):
    model_config = ConfigDict(extra="forbid")

    service_date: date = Field(description="Giorno di servizio (data locale della sede)")
    ended_at: AwareDatetime = Field(description="Istante reale di fine del lavoro")
    reason: Motivo
    client_event_id: uuid.UUID = Field(description="Id generato da chi invia: rende l'invio idempotente")


class Sforamento(BaseModel):
    id: uuid.UUID
    operator_id: uuid.UUID
    site_id: uuid.UUID
    service_date: date
    ended_at: datetime
    reported_at: datetime
    source: Literal["hub"]
    recorded_by: uuid.UUID
    reason: Motivo
    client_event_id: uuid.UUID
    shift_id: uuid.UUID | None = Field(description="Revisione del turno in vigore alla registrazione")
    planned_end: datetime | None = Field(description="Fine prevista del segmento di lavoro superato")
    overrun_minutes: int | None
    conflict: Conflitto


class ElencoSforamenti(BaseModel):
    items: list[Sforamento]


_COLONNE = (
    "id, operator_id, site_id, service_date, occurred_at, reported_at, source, recorded_by, "
    "structured_reason, client_event_id, shift_revision_id, planned_end, overrun_minutes, conflict"
)
_CREA = text(
    "INSERT INTO operator_operational_event (tenant_id, site_id, operator_id, type, service_date, "  # noqa: S608
    "occurred_at, source, recorded_by, structured_reason, client_event_id, shift_revision_id, planned_end, "
    "overrun_minutes, conflict) VALUES (:t, :s, :o, 'sforamento', :g, :quando, 'hub', :by, :motivo, :cid, "
    f":turno, :prevista, :minuti, :conflitto) RETURNING {_COLONNE}"
)
_PER_CLIENTE = text(
    f"SELECT {_COLONNE} FROM operator_operational_event WHERE tenant_id = :t AND client_event_id = :cid"  # noqa: S608
)
_ELENCO = text(
    f"SELECT {_COLONNE} FROM operator_operational_event "  # noqa: S608
    "WHERE tenant_id = :t AND site_id = :s AND operator_id = :o AND type = 'sforamento' "
    "ORDER BY occurred_at DESC, id DESC LIMIT :n"
)
_OPERATORE = text("SELECT main_site_id FROM operator WHERE tenant_id = :t AND id = :o")
_VISIBILE = text(
    "SELECT 1 FROM operator o WHERE o.tenant_id = :t AND o.id = :o AND (o.main_site_id = :s OR EXISTS ("
    "SELECT 1 FROM operator_site_assignment a WHERE a.tenant_id = o.tenant_id AND a.operator_id = o.id "
    "AND a.destination_site_id = :s AND a.cancelled_at IS NULL))"
)
_TURNO = text(
    "SELECT r.id, s.kind, lower(s.period), upper(s.period) FROM shift_revision r "
    "LEFT JOIN shift_segment s ON s.tenant_id = r.tenant_id AND s.shift_revision_id = r.id "
    "WHERE r.tenant_id = :t AND r.operator_id = :o AND r.service_date = :g AND r.site_id = :s "
    "AND r.superseded_at IS NULL"
)
_ISTANTI = "operator_operational_event_istanti"


def _pubblico(r: Any) -> Sforamento:
    return Sforamento(
        id=r[0],
        operator_id=r[1],
        site_id=r[2],
        service_date=r[3],
        ended_at=r[4],
        reported_at=r[5],
        source=r[6],
        recorded_by=r[7],
        reason=r[8],
        client_event_id=r[9],
        shift_id=r[10],
        planned_end=r[11],
        overrun_minutes=r[12],
        conflict=r[13],
    )


class ServizioSforamenti:
    """Stessa transazione e stesso lock di sede dei turni (`ServizioTurni`)."""

    def __init__(self, turni: ServizioTurni) -> None:
        self.turni = turni
        self.scrittura = turni.scrittura
        self.registro, self.orologio = turni.registro, turni.orologio

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_OPERATORI, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_OPERATORI)

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        bersaglio: uuid.UUID,
        sede: uuid.UUID,
    ) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", bersaglio, [sede], oggetto=CH_OPERATORI, tipo=TIPO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    async def elenco(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, operatore: uuid.UUID
    ) -> ElencoSforamenti:
        self._consentito(attore, sede)
        visibile = (await conn.execute(_VISIBILE, {"t": attore.tenant_id, "o": operatore, "s": sede})).first()
        if visibile is None:  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_OPERATORE, None, {sede}, CH_OPERATORI)
        righe = await conn.execute(
            _ELENCO, {"t": attore.tenant_id, "s": sede, "o": operatore, "n": ELENCO_MASSIMO}
        )
        return ElencoSforamenti(items=[_pubblico(r) for r in righe])

    async def registra(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        dati: NuovoSforamento,
    ) -> Sforamento:
        self._consentito(attore, sede)
        # stesso lock di turni, import e trasferimenti: il turno letto e quello in vigore
        await conn.execute(_BLOCCA, {"chiave": f"trasferimenti:{attore.tenant_id}:{sede}"})
        # stesso invio gia registrato: stesso esito, anche oltre le finestre (app offline, M08)
        gia = (await conn.execute(_PER_CLIENTE, {"t": attore.tenant_id, "cid": dati.client_event_id})).first()
        if gia is not None:
            return self._ripetuto(gia, sede, operatore, dati)
        fuso = await self.turni._fuso(conn, attore, sede)
        adesso = self.orologio()
        oggi = adesso.astimezone(fuso).date()
        giorno = dati.service_date
        if not oggi - timedelta(days=GIORNI_INDIETRO) <= giorno <= oggi:
            raise account.RichiestaNonValida(M_GIORNO, None, {sede}, CH_OPERATORI, "service_date")
        confini = confini_giorno(giorno, fuso)
        # tutto l'arco in cui puo finire il lavoro del giorno di servizio (anche dopo mezzanotte)
        arco = (confini[0], confini[0] + DURATA_GIORNO)
        op = (await conn.execute(_OPERATORE, {"t": attore.tenant_id, "o": operatore})).one_or_none()
        effettivi: list[tuple[datetime, datetime]] = []
        if op is not None:
            assegnazioni = [
                (r[0], r[1], r[2])
                for r in await conn.execute(
                    _ASSEGNAZIONI, {"t": attore.tenant_id, "o": operatore, "da": arco[0], "a": arco[1]}
                )
            ]
            effettivi = intervalli_effettivi(op[0], assegnazioni, arco, sede)
        if not effettivi:  # inesistente, altra azienda o mai di questa sede nel giorno
            raise account.NonTrovato(M_OPERATORE, None, {sede}, CH_OPERATORI)
        quando = dati.ended_at
        if (
            quando > adesso + TOLLERANZA_FUTURO
            or quando < adesso - RITARDO_MASSIMO
            or not arco[0] < quando <= arco[1]
        ):
            raise account.RichiestaNonValida(M_ISTANTE, None, {sede}, CH_OPERATORI, "ended_at")
        if not any(da < quando <= a for da, a in effettivi):  # finito mentre lavorava per un'altra sede
            raise account.RichiestaNonValida(M_ALTRA_SEDE, None, {sede}, CH_OPERATORI, "ended_at")
        turno: uuid.UUID | None = None
        segmenti: list[Segmento] = []
        for r in await conn.execute(_TURNO, {"t": attore.tenant_id, "o": operatore, "g": giorno, "s": sede}):
            turno = r[0]
            if r[1] is not None:
                segmenti.append(Segmento(r[2], r[3], r[1]))
        esito = sforamento(segmenti, quando)
        if isinstance(esito, str):  # entro il turno o prima del suo inizio: non e uno sforamento
            raise account.RichiestaNonValida(esito, operatore, {sede}, CH_OPERATORI, "ended_at")
        try:
            async with conn.begin_nested():
                riga = (
                    await conn.execute(
                        _CREA,
                        {
                            "t": attore.tenant_id,
                            "s": sede,
                            "o": operatore,
                            "g": giorno,
                            "quando": quando,
                            "by": attore.account_id,
                            "motivo": dati.reason,
                            "cid": dati.client_event_id,
                            "turno": turno,
                            "prevista": esito.fine_prevista,
                            "minuti": esito.minuti,
                            "conflitto": esito.conflitto,
                        },
                    )
                ).one()
        except IntegrityError as exc:
            vincolo = str(getattr(getattr(exc.orig, "diag", None), "constraint_name", None) or "")
            if vincolo == _ISTANTI:  # fuori finestra per l'orologio del database: mai un 500
                raise account.RichiestaNonValida(
                    M_ISTANTE, operatore, {sede}, CH_OPERATORI, "ended_at"
                ) from exc
            gia = (
                await conn.execute(_PER_CLIENTE, {"t": attore.tenant_id, "cid": dati.client_event_id})
            ).first()
            if gia is None:  # stato cambiato fra lettura e scrittura: mai un 500 ne dettagli SQL
                raise account.TransizioneNonValida(M_STATO, None, {sede}, CH_OPERATORI) from exc
            return self._ripetuto(gia, sede, operatore, dati)  # stesso invio in parallelo
        await self._audit(conn, attore, A_REGISTRA, riga[0], sede)
        # il conflitto si segnala anche se nessuna visita futura e toccata (CA-STA-006-01)
        await rivalutazione.sforamento_registrato(
            conn, attore, sede, riga[0], adesso, operatore, esito.fine_prevista or confini[0], quando
        )
        return _pubblico(riga)

    @staticmethod
    def _ripetuto(riga: Any, sede: uuid.UUID, operatore: uuid.UUID, dati: NuovoSforamento) -> Sforamento:
        """Stesso `client_event_id`: stesso fatto = lo stesso esito; dati diversi = 409."""
        esistente = _pubblico(riga)
        uguale = (
            esistente.site_id == sede
            and esistente.operator_id == operatore
            and esistente.service_date == dati.service_date
            and esistente.ended_at == dati.ended_at
            and esistente.reason == dati.reason
        )
        if not uguale:
            raise EventoDuplicato(M_DUPLICATO, None, {sede}, CH_OPERATORI)
        return esistente
