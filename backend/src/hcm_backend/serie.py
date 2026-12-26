"""Modifica e termine di una ricorrenza (W-HUB-007, W-HUB-024; REQ-HUB-007, REQ-HUB-024; CA-HUB-007-01, CA-HUB-024-01;
PER-022, PER-025; HCM-08:160-162; BR-REC-003/004; DEC-107; DoR M06 §10).

- `POST S/recurrences/{id}/preview-change` (PER-022): dice cosa cambierebbe e NON scrive. Uno solo fra: `occurrence` (nuova
  data e finestra di UNA occorrenza in attesa), `future` (giorni, finestra e fine da una data in avanti, almeno domani),
  `termination` (fine della serie da una data, almeno domani).
- `POST S/recurrences/{id}/apply-change` (PER-022) e `/terminate` (PER-025): `If-Match` = `digest` dell'anteprima. Tutto si
  ricalcola sotto lock: se nel frattempo e cambiato qualcosa, 412 e si guarda una nuova anteprima.

Regole:
- Le visite confermate non si toccano con una modifica: restano, sono elencate, e le loro date non si raddoppiano. Una data
  annullata singolarmente non si ricrea. Le occorrenze in attesa uguali restano le stesse; le altre si sostituiscono.
- Il termine annulla anche le visite confermate non ancora partite (elencate nell'anteprima) ed e definitivo.
- Il passato e cio che precede la data scelta non cambiano mai. Durata, prestazione e posti restano quelli della riga.

Solo UUID, codici, date e istanti: nessun dato personale.
"""

# ruff: noqa: E501 (testo lungo; SQL)
from __future__ import annotations

import hashlib
import json
import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    annullamenti,
    conferma,
    identita,
    permessi,
    pianificazione,
    richieste,
    ricorrenze,
    sedi,
)
from hcm_backend.pianificazione import Verifica

CH_RICHIESTE = richieste.CH_RICHIESTE  # PER-022
CH_ANNULLA = annullamenti.CH_ANNULLA  # PER-025
A_ANTEPRIMA = "ricorrenze.anteprima"
A_MODIFICA = "ricorrenze.modifica"
A_TERMINA = "ricorrenze.termina"
TIPO = "recurrence_rule"
M_NON_TROVATA = "ricorrenza_non_disponibile"
M_DATA = "data_non_ammessa"
M_DOPPIA = "data_gia_presente"
M_NESSUNA = "nessuna_variazione"
M_VUOTA = "nessuna_occorrenza"
MOTIVO_SALTATA = Literal["visita_confermata", "gia_annullata", "gia_spostata"]


class RicorrenzaTerminata(account.ConflittoRisorsa):
    voce = ("ricorrenza_terminata", "La ricorrenza e terminata: per ricominciare serve una nuova richiesta")


class RicorrenzaNonModificabile(account.ConflittoRisorsa):
    voce = (
        "ricorrenza_non_modificabile",
        "La richiesta e in bozza o annullata: la ricorrenza non si modifica",
    )


# --- Modelli (nomi unici nel contratto) ------------------------------------------------------------------------


class SerFinestra(BaseModel):
    """Finestra oraria LOCALE della sede, sulla griglia di 15 minuti (`24:00` solo come fine)."""

    model_config = ConfigDict(extra="forbid")

    start: str
    end: str

    def minuti(self) -> tuple[int, int]:
        return richieste._minuti(self.start, fine=False), richieste._minuti(self.end, fine=True)

    @model_validator(mode="after")
    def _valida(self) -> SerFinestra:
        da, a = self.minuti()
        if da >= a:
            raise ValueError("la fine deve seguire l'inizio")
        return self


class SerOccorrenza(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occurrence_id: uuid.UUID
    new_date: date
    window: SerFinestra


class SerFuturo(BaseModel):
    """Regola nuova da `from_date` in avanti, con UNA e una sola tra `end_date` e `occurrence_count`."""

    model_config = ConfigDict(extra="forbid")

    from_date: date
    weekdays: list[int] = Field(min_length=1, max_length=7)
    window: SerFinestra
    end_date: date | None = None
    occurrence_count: int | None = Field(default=None, ge=1, le=ricorrenze.MAX_OCCORRENZE)

    @field_validator("weekdays")
    @classmethod
    def _giorni(cls, v: list[int]) -> list[int]:
        if any(g < 1 or g > 7 for g in v) or len(set(v)) != len(v):
            raise ValueError("giorni non validi")
        return sorted(v)

    @model_validator(mode="after")
    def _fine(self) -> SerFuturo:
        if (self.end_date is None) == (self.occurrence_count is None):
            raise ValueError("serve una e una sola tra data di fine e numero di occorrenze")
        return self


class SerCambio(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occurrence: SerOccorrenza | None = None
    future: SerFuturo | None = None

    @model_validator(mode="after")
    def _uno_solo(self) -> SerCambio:
        if (self.occurrence is None) == (self.future is None):
            raise ValueError("una sola occorrenza oppure la regola da una data in avanti")
        return self


class SerTermineIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_date: date


class SerAnteprimaIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    occurrence: SerOccorrenza | None = None
    future: SerFuturo | None = None
    termination: SerTermineIn | None = None

    @model_validator(mode="after")
    def _uno_solo(self) -> SerAnteprimaIn:
        if sum(x is not None for x in (self.occurrence, self.future, self.termination)) != 1:
            raise ValueError("una sola variazione per volta")
        return self


class SerTermine(BaseModel):
    model_config = ConfigDict(extra="forbid")

    from_date: date
    reason_code: annullamenti.AnnMotivo


class SerVoce(BaseModel):
    """`occurrence_id` nullo: occorrenza che nascerebbe."""

    occurrence_id: uuid.UUID | None
    service_date: date
    window_start: datetime
    window_end: datetime


class SerVisita(BaseModel):
    """Visita confermata dalla data in avanti. `agreed_start` solo con PER-028. `outcome`: `resta` (modifica, o mezzo gia
    dovuto partire) oppure `si_annulla` (termine)."""

    occurrence_id: uuid.UUID
    service_date: date
    agreed_start: datetime | None
    outcome: Literal["resta", "si_annulla"]


class SerSaltata(BaseModel):
    service_date: date
    reason: MOTIVO_SALTATA


class SerAnteprima(BaseModel):
    """Effetti della variazione, calcolati adesso. `digest` = `If-Match` di `apply-change` o `terminate`."""

    recurrence_id: uuid.UUID
    request_id: uuid.UUID
    kind: Literal["occorrenza", "futuro", "termine"]
    digest: str
    from_date: date
    added: list[SerVoce]
    removed: list[SerVoce]
    kept: int = Field(description="Occorrenze in attesa che restano com'erano")
    confirmed_visits: list[SerVisita]
    skipped_dates: list[SerSaltata]
    as_of: datetime


class SerEsito(BaseModel):
    recurrence_id: uuid.UUID
    request_id: uuid.UUID
    request_state: richieste.StatoRichiesta
    added: int
    cancelled: int
    cancelled_visits: int


# --- SQL ---------------------------------------------------------------------------------------------------------

_REGOLA = text(
    "SELECT u.id, l.id, l.request_id, l.service_revision_id, l.authorized_duration_s, l.window_mode, v.id, "
    "(SELECT max(z.revision_no) FROM recurrence_revision z WHERE z.tenant_id = u.tenant_id AND z.rule_id = u.id), "
    "EXISTS (SELECT 1 FROM recurrence_termination w WHERE w.tenant_id = u.tenant_id AND w.rule_id = u.id), r.state, "
    "EXISTS (SELECT 1 FROM request_transfer x WHERE x.tenant_id = r.tenant_id AND x.request_id = r.id AND x.state = 'in_attesa'), "
    "s.timezone FROM recurrence_rule u "
    "JOIN request_line l ON l.tenant_id = u.tenant_id AND l.id = u.request_line_id "
    "JOIN service_request r ON r.tenant_id = l.tenant_id AND r.id = l.request_id "
    "JOIN site s ON s.tenant_id = r.tenant_id AND s.id = r.site_id "
    "JOIN recurrence_revision v ON v.tenant_id = u.tenant_id AND v.id = u.current_revision_id "
    "WHERE u.tenant_id = :t AND r.site_id = :s AND u.id = :u"
)
_OCCORRENZE = text(
    "SELECT o.id, right(o.occurrence_key, 10)::date, o.intended_date, o.window_start, o.window_end, o.planning_state, o.version, "
    "v.id, v.version, g.agreed_start, n.scope FROM occurrence o "
    "LEFT JOIN visit v ON v.tenant_id = o.tenant_id AND v.occurrence_id = o.id AND v.lifecycle_state = 'confermata' "
    "LEFT JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "LEFT JOIN occurrence_cancellation n ON n.tenant_id = o.tenant_id AND n.occurrence_id = o.id "
    # il recupero in giornata di una visita non eseguita non fa parte della regola: lo decide l'ufficio a mano (DEC-156)
    "WHERE o.tenant_id = :t AND o.request_line_id = :l AND o.recovers_visit_id IS NULL ORDER BY o.intended_date, o.id"
)
_TOTALI = text(
    "SELECT count(*), (SELECT count(*) FROM occurrence_role_slot p JOIN occurrence q ON q.tenant_id = p.tenant_id "
    "AND q.id = p.occurrence_id WHERE q.tenant_id = :t AND q.request_id = :r AND q.planning_state <> 'annullata') "
    "FROM occurrence WHERE tenant_id = :t AND request_id = :r AND planning_state <> 'annullata'"
)
_POSTI_RIGA = text(
    "SELECT COALESCE((SELECT sum(rr.count) FROM service_role_requirement rr WHERE rr.tenant_id = :t AND rr.service_revision_id = :v), 0) "
    "+ COALESCE((SELECT sum(e.count) FROM request_line_extra e WHERE e.tenant_id = :t AND e.request_line_id = :l "
    "AND e.extra_kind = 'posto'), 0)"
)
_REVISIONE = text(
    "INSERT INTO recurrence_revision (tenant_id, rule_id, revision_no, weekdays, start_date, end_date, occurrence_count, "
    "window_start_min, window_end_min, created_by) VALUES (:t, :u, :no, CAST(:giorni AS smallint[]), :inizio, :fine, :n, :da, :a, :by) "
    "RETURNING id"
)
_CAMBIO_OCCORRENZA = text(
    "INSERT INTO occurrence_change (tenant_id, site_id, occurrence_id, previous_date, previous_window_start, previous_window_end, "
    "new_date, new_window_start, new_window_end, changed_by) VALUES (:t, :s, :o, :pd, :pa, :pb, :nd, :na, :nb, :by)"
)
_TERMINE = text(
    "INSERT INTO recurrence_termination (tenant_id, rule_id, from_date, reason_code, terminated_by) "
    "VALUES (:t, :u, :g, :m, :by)"
)


# --- Regola pura -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Occ:
    id: uuid.UUID
    chiave: date  # data d'origine, quella della chiave stabile
    giorno: date
    inizio: datetime
    fine: datetime
    stato: str
    versione: int
    visita: uuid.UUID | None = None
    versione_visita: int | None = None
    accordo: datetime | None = None
    ampiezza: str | None = None  # come e stata annullata

    @property
    def in_attesa(self) -> bool:
        return self.stato in pianificazione.PENDENTI


@dataclass(frozen=True)
class Effetti:
    nuove: list[ricorrenze.OccorrenzaPrevista] = field(default_factory=list)
    tolte: list[Occ] = field(default_factory=list)
    uguali: list[Occ] = field(default_factory=list)
    saltate: dict[date, MOTIVO_SALTATA] = field(default_factory=dict)


def differenza(
    correnti: Iterable[Occ], da: date, previste: Sequence[ricorrenze.OccorrenzaPrevista]
) -> Effetti:
    """Cosa cambia passando alle occorrenze `previste` da `da` in avanti. Una data occupata da una visita confermata (la sua
    data o quella d'origine), annullata singolarmente o spostata prima di `da` non si ricrea; un'occorrenza in attesa con
    la stessa data e la stessa finestra resta com'e; le altre in attesa da `da` in avanti si tolgono."""
    correnti = list(correnti)
    saltate: dict[date, MOTIVO_SALTATA] = {}
    for o in correnti:
        date_occ = {o.chiave, o.giorno}
        if o.stato == "confermata":
            saltate.update(dict.fromkeys(date_occ, "visita_confermata"))
        elif o.stato == "annullata" and o.ampiezza == "singola":
            for g in date_occ:
                saltate.setdefault(g, "gia_annullata")
        elif o.in_attesa and o.giorno < da <= o.chiave:
            saltate.setdefault(o.chiave, "gia_spostata")
    per_data = {p.data: p for p in previste}
    uguali: list[Occ] = []
    tolte: list[Occ] = []
    for o in correnti:
        if not o.in_attesa or o.giorno < da:
            continue
        p = per_data.get(o.giorno)
        if p is not None and (p.inizio, p.fine) == (o.inizio, o.fine):
            uguali.append(o)
            del per_data[o.giorno]
        else:
            tolte.append(o)
    return Effetti(
        nuove=[p for p in per_data.values() if p.data not in saltate],
        tolte=tolte,
        uguali=uguali,
        saltate={g: saltate[g] for g in per_data if g in saltate},
    )


# --- Servizio ----------------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class _Regola:
    id: uuid.UUID
    riga: uuid.UUID
    richiesta: uuid.UUID
    revisione_prestazione: uuid.UUID
    durata_s: int
    modo: str
    revisione: uuid.UUID
    ultima: int
    fuso: str


@dataclass(frozen=True)
class _Calcolo:
    regola: _Regola
    genere: Literal["occorrenza", "futuro", "termine"]
    da: date
    effetti: Effetti
    visite: list[tuple[Occ, bool]]  # dalla data in avanti; True = si annulla
    digest: str

    def giorni(self, uscite: Iterable[annullamenti.Uscita]) -> set[date]:
        e = self.effetti
        return (
            {o.giorno for o in e.tolte}
            | {p.data for p in e.nuove}
            | {o.giorno for o, via in self.visite if via}
            | annullamenti.giorni_di(uscite, self.regola.fuso)
        )


class ServizioSerie:
    def __init__(self, servizio: conferma.ServizioConferma) -> None:
        self.servizio = servizio

    # -- lettura e calcolo -------------------------------------------------------------------------

    @staticmethod
    def _rifiuta(
        codice: str, regola: uuid.UUID, s: uuid.UUID, campo: str, permesso: str
    ) -> account.RichiestaNonValida:
        return account.RichiestaNonValida(codice, regola, {s}, permesso, campo)

    async def _regola(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, ricorrenza: uuid.UUID, permesso: str
    ) -> _Regola:
        r = (await conn.execute(_REGOLA, {"t": t, "s": s, "u": ricorrenza})).one_or_none()
        if r is None:  # altra sede, altra azienda o inesistente: la stessa risposta
            raise account.NonTrovato(M_NON_TROVATA, None, {s}, permesso)
        if r[8]:
            raise RicorrenzaTerminata("ricorrenza_terminata", ricorrenza, {s}, permesso)
        if r[10]:
            raise richieste.TrasferimentoInAttesa("trasferimento_in_attesa", r[2], {s}, permesso)
        if r[9] in ("bozza", "annullata"):
            raise RicorrenzaNonModificabile("ricorrenza_non_modificabile", ricorrenza, {s}, permesso)
        return _Regola(r[0], r[1], r[2], r[3], int(r[4]), str(r[5]), r[6], int(r[7]), str(r[11]))

    async def _calcola(
        self,
        conn: AsyncConnection,
        t: uuid.UUID,
        s: uuid.UUID,
        ricorrenza: uuid.UUID,
        dati: SerCambio | SerTermineIn,
        adesso: datetime,
        permesso: str,
    ) -> _Calcolo:
        """Gli effetti sullo stato di adesso, senza scrivere. La stessa funzione serve l'anteprima e, sotto lock, la
        conferma: due risultati diversi hanno due digest diversi."""
        r = await self._regola(conn, t, s, ricorrenza, permesso)
        correnti = [
            Occ(x[0], x[1], x[2], x[3], x[4], str(x[5]), int(x[6]), x[7], x[8], x[9], x[10])
            for x in await conn.execute(_OCCORRENZE, {"t": t, "l": r.riga})
        ]
        oggi = annullamenti.oggi_locale(adesso, r.fuso)
        visite: list[tuple[Occ, bool]] = []
        genere: Literal["occorrenza", "futuro", "termine"]
        if isinstance(dati, SerCambio) and dati.occurrence is not None:
            genere, da = "occorrenza", dati.occurrence.new_date
            effetti = self._una(r, correnti, dati.occurrence, s, oggi, adesso, permesso)
        else:
            if isinstance(dati, SerTermineIn):
                genere, da = "termine", dati.from_date
            else:
                assert dati.future is not None  # noqa: S101 (garantito dal modello)
                genere, da = "futuro", dati.future.from_date
            if not oggi < da <= oggi + timedelta(days=ricorrenze.MAX_GIORNI * 2):
                raise self._rifiuta(M_DATA, ricorrenza, s, "from_date", permesso)
            confermate = [o for o in correnti if o.stato == "confermata" and o.giorno >= da]
            if genere == "termine":
                effetti = Effetti(tolte=[o for o in correnti if o.in_attesa and o.giorno >= da])
                partenze = await annullamenti.uscite(
                    conn, t, s, [o.visita for o in confermate if o.visita is not None]
                )
                visite = [
                    (o, o.visita in partenze and partenze[o.visita].partenza > adesso) for o in confermate
                ]
            else:
                assert isinstance(dati, SerCambio) and dati.future is not None  # noqa: S101
                effetti = await self._futuro(conn, t, s, r, correnti, dati.future, permesso)
                visite = [(o, False) for o in confermate]
        corpo = {
            "genere": genere,
            "dati": dati.model_dump(mode="json"),
            "regola": [str(r.id), str(r.revisione)],
            "nuove": [[p.chiave, p.inizio.isoformat(), p.fine.isoformat()] for p in effetti.nuove],
            "tolte": sorted([str(o.id), o.versione] for o in effetti.tolte),
            "uguali": sorted([str(o.id), o.versione] for o in effetti.uguali),
            "visite": sorted([str(o.visita), o.versione_visita, via] for o, via in visite),
            "saltate": [[g.isoformat(), m] for g, m in effetti.saltate.items()],
        }
        digest = hashlib.sha256(json.dumps(corpo, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
        return _Calcolo(r, genere, da, effetti, visite, digest)

    def _una(
        self,
        r: _Regola,
        correnti: Sequence[Occ],
        dati: SerOccorrenza,
        s: uuid.UUID,
        oggi: date,
        adesso: datetime,
        permesso: str,
    ) -> Effetti:
        o = next((x for x in correnti if x.id == dati.occurrence_id), None)
        if o is None:
            raise account.NonTrovato(annullamenti.M_OCCORRENZA, None, {s}, permesso)
        if o.stato == "confermata":  # una visita confermata si cambia solo con la modifica assistita
            raise conferma.OccorrenzaGiaConfermata("occorrenza_gia_confermata", o.id, {s}, permesso)
        if not o.in_attesa:
            raise annullamenti.OccorrenzaNonAnnullabile("occorrenza_non_annullabile", o.id, {s}, permesso)
        if not oggi <= dati.new_date <= oggi + timedelta(days=ricorrenze.MAX_GIORNI * 2):
            raise self._rifiuta(M_DATA, r.id, s, "new_date", permesso)
        if any(x.giorno == dati.new_date and x.stato != "annullata" and x.id != o.id for x in correnti):
            raise self._rifiuta(M_DOPPIA, r.id, s, "new_date", permesso)
        nuova = self._previste(r, [dati.new_date], dati.window, s, permesso)[0]
        if nuova.fine <= adesso:
            raise self._rifiuta(M_DATA, r.id, s, "window", permesso)
        if (o.giorno, o.inizio, o.fine) == (nuova.data, nuova.inizio, nuova.fine):
            raise self._rifiuta(M_NESSUNA, r.id, s, "occurrence", permesso)
        return Effetti(nuove=[nuova], tolte=[o])

    @staticmethod
    def _previste(
        r: _Regola, giorni: Sequence[date], finestra: SerFinestra, s: uuid.UUID, permesso: str
    ) -> list[ricorrenze.OccorrenzaPrevista]:
        da, a = finestra.minuti()
        try:
            return ricorrenze.occorrenze(
                giorni,
                revisione=r.ultima + 1,
                fuso=r.fuso,
                inizio_min=da,
                fine_min=a,
                durata_s=r.durata_s,
                modo=r.modo,
            )
        except ricorrenze.FinestraRifiutata as exc:
            raise richieste.RichiestaConDate(exc.codice, {s}, exc.date, "window") from exc

    async def _futuro(
        self,
        conn: AsyncConnection,
        t: uuid.UUID,
        s: uuid.UUID,
        r: _Regola,
        correnti: Sequence[Occ],
        dati: SerFuturo,
        permesso: str,
    ) -> Effetti:
        try:
            giorni = ricorrenze.genera_date(
                dati.weekdays, dati.from_date, dati.end_date, dati.occurrence_count
            )
        except ricorrenze.RicorrenzaRifiutata as exc:
            raise self._rifiuta(exc.codice, r.id, s, "future", permesso) from exc
        effetti = differenza(correnti, dati.from_date, self._previste(r, giorni, dati.window, s, permesso))
        if not effetti.nuove and not effetti.tolte:
            raise self._rifiuta(M_NESSUNA, r.id, s, "future", permesso)
        occorrenze, posti = (await conn.execute(_TOTALI, {"t": t, "r": r.richiesta})).one()
        restano = int(occorrenze) - len(effetti.tolte) + len(effetti.nuove)
        if (
            restano == 0
        ):  # una modifica non annulla la richiesta: per quello c'e il termine, con il suo motivo
            raise self._rifiuta(M_VUOTA, r.id, s, "future", permesso)
        per_occ = int(
            (
                await conn.execute(_POSTI_RIGA, {"t": t, "v": r.revisione_prestazione, "l": r.riga})
            ).scalar_one()
        )
        aggiunti = (len(effetti.nuove) - len(effetti.tolte)) * per_occ
        if (
            restano > richieste.LIMITE_OCCORRENZE_RICHIESTA
            or int(posti) + aggiunti > richieste.LIMITE_POSTI_RICHIESTA
        ):
            raise self._rifiuta(richieste.M_OLTRE_LIMITE, r.id, s, "future", permesso)
        return effetti

    # -- anteprima -----------------------------------------------------------------------------------

    async def anteprima(
        self, sede: sedi.SedeAttiva, ricorrenza: uuid.UUID, dati: SerAnteprimaIn, verifica: Verifica
    ) -> SerAnteprima:
        s = sede.site_id
        cambio: SerCambio | SerTermineIn = (
            dati.termination
            if dati.termination is not None
            else SerCambio(occurrence=dati.occurrence, future=dati.future)
        )

        async with self.servizio.base.scrittura(sede.sessione, A_ANTEPRIMA, istantanea=True) as conn:
            adesso = self.servizio.orologio()
            attore = await verifica(conn)
            if not permessi.consentito(attore, CH_RICHIESTE, s):
                raise account.NonConsentito("permesso_negato", None, {s}, CH_RICHIESTE)
            c = await self._calcola(conn, attore.tenant_id, s, ricorrenza, cambio, adesso, CH_RICHIESTE)
        calendario = permessi.consentito(attore, richieste.CH_CALENDARIO, s)
        return SerAnteprima(
            recurrence_id=c.regola.id,
            request_id=c.regola.richiesta,
            kind=c.genere,
            digest=c.digest,
            from_date=c.da,
            added=[
                SerVoce(occurrence_id=None, service_date=p.data, window_start=p.inizio, window_end=p.fine)
                for p in c.effetti.nuove
            ],
            removed=[
                SerVoce(occurrence_id=o.id, service_date=o.giorno, window_start=o.inizio, window_end=o.fine)
                for o in c.effetti.tolte
            ],
            kept=len(c.effetti.uguali),
            confirmed_visits=[
                SerVisita(
                    occurrence_id=o.id,
                    service_date=o.giorno,
                    agreed_start=o.accordo if calendario else None,
                    outcome="si_annulla" if via else "resta",
                )
                for o, via in c.visite
            ],
            skipped_dates=[SerSaltata(service_date=g, reason=m) for g, m in c.effetti.saltate.items()],
            as_of=adesso,
        )

    # -- scritture -----------------------------------------------------------------------------------

    async def _sotto_lock(
        self,
        conn: AsyncConnection,
        t: uuid.UUID,
        s: uuid.UUID,
        ricorrenza: uuid.UUID,
        dati: SerCambio | SerTermineIn,
        digest: str,
        adesso: datetime,
        permesso: str,
    ) -> tuple[_Calcolo, set[date]]:
        """Calcola, blocca i giorni e la richiesta, ricalcola. Il digest deve essere quello visto nell'anteprima, sia
        prima sia dopo il lock: i giorni bloccati sono quindi quelli davvero toccati."""

        async def calcolo() -> _Calcolo:
            c = await self._calcola(conn, t, s, ricorrenza, dati, adesso, permesso)
            if c.digest != digest:
                raise account.VersioneDiversa("digest_diverso", ricorrenza, {s}, permesso)
            return c

        c = await calcolo()
        via = [o.visita for o, si in c.visite if si and o.visita is not None]
        giorni = c.giorni((await annullamenti.uscite(conn, t, s, via)).values())
        await annullamenti.blocca_giorni(conn, t, s, giorni)
        await annullamenti.blocca_richiesta(conn, t, s, c.regola.richiesta, permesso)
        return await calcolo(), giorni

    async def applica(
        self, sede: sedi.SedeAttiva, ricorrenza: uuid.UUID, dati: SerCambio, digest: str, verifica: Verifica
    ) -> SerEsito:
        s = sede.site_id

        async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> SerEsito:
            t, by = attore.tenant_id, attore.account_id
            c, giorni = await self._sotto_lock(conn, t, s, ricorrenza, dati, digest, adesso, CH_RICHIESTE)
            r, e = c.regola, c.effetti
            if dati.occurrence is not None:
                o, n = e.tolte[0], e.nuove[0]
                await conn.execute(
                    _CAMBIO_OCCORRENZA,
                    {"t": t, "s": s, "o": o.id, "pd": o.giorno, "pa": o.inizio, "pb": o.fine, "nd": n.data,
                     "na": n.inizio, "nb": n.fine, "by": by},
                )  # fmt: skip
                await richieste.registra_evento(
                    conn, attore, s, r.richiesta, "occorrenza_modificata",
                    {"occorrenza": str(o.id), "data": o.giorno.isoformat()}, {"data": n.data.isoformat()},
                )  # fmt: skip
            else:
                assert dati.future is not None  # noqa: S101 (garantito dal modello)
                await self._nuova_revisione(conn, attore, s, r, dati.future, e)
            await annullamenti.incrementa_giorni(conn, t, s, giorni)
            una = dati.occurrence is not None
            return await self._esito(conn, t, r, 0 if una else len(e.nuove), 0 if una else len(e.tolte), 0)

        return await annullamenti.in_transazione(
            self.servizio, sede, A_MODIFICA, TIPO, CH_RICHIESTE, ricorrenza, verifica, corpo
        )

    async def _nuova_revisione(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        s: uuid.UUID,
        r: _Regola,
        f: SerFuturo,
        e: Effetti,
    ) -> None:
        t = attore.tenant_id
        da, a = f.window.minuti()
        rev = (
            await conn.execute(
                _REVISIONE,
                {
                    "t": t,
                    "u": r.id,
                    "no": r.ultima + 1,
                    "giorni": "{" + ",".join(str(g) for g in f.weekdays) + "}",
                    "inizio": f.from_date,
                    "fine": f.end_date,
                    "n": f.occurrence_count,
                    "da": da,
                    "a": a,
                    "by": attore.account_id,
                },
            )
        ).scalar_one()
        await conn.execute(richieste._IMPOSTA_REVISIONE, {"t": t, "u": r.id, "v": rev})
        # prima le nuove, poi via le vecchie: la richiesta non resta mai senza occorrenze (`annullata` e definitivo)
        if e.nuove:
            await richieste.inserisci_occorrenze(
                conn, t, s, r.richiesta, r.riga, rev, r.revisione_prestazione, e.nuove
            )
        await annullamenti.applica(
            conn,
            attore,
            s,
            "modifica",
            annullamenti.MOTIVO_MODIFICA,
            [(o.id, None) for o in e.tolte],
            self.servizio.orologio(),
        )
        await richieste.registra_evento(
            conn, attore, s, r.richiesta, "ricorrenza_modificata",
            {"revisione": str(r.ultima)},
            {"revisione": str(r.ultima + 1), "da": f.from_date.isoformat(), "aggiunte": str(len(e.nuove)),
             "sostituite": str(len(e.tolte))},
        )  # fmt: skip

    async def termina(
        self, sede: sedi.SedeAttiva, ricorrenza: uuid.UUID, dati: SerTermine, digest: str, verifica: Verifica
    ) -> SerEsito:
        s = sede.site_id

        async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> SerEsito:
            t = attore.tenant_id
            c, giorni = await self._sotto_lock(
                conn, t, s, ricorrenza, SerTermineIn(from_date=dati.from_date), digest, adesso, CH_ANNULLA
            )
            r = c.regola
            await conn.execute(
                _TERMINE,
                {"t": t, "u": r.id, "g": dati.from_date, "m": dati.reason_code, "by": attore.account_id},
            )
            visite: list[tuple[uuid.UUID, uuid.UUID | None]] = [
                (o.id, o.visita) for o, via in c.visite if via
            ]
            attesa: list[tuple[uuid.UUID, uuid.UUID | None]] = [(o.id, None) for o in c.effetti.tolte]
            await annullamenti.applica(conn, attore, s, "termine", dati.reason_code, visite + attesa, adesso)
            await annullamenti.incrementa_giorni(conn, t, s, giorni)
            await richieste.registra_evento(
                conn, attore, s, r.richiesta, "ricorrenza_terminata", None,
                {"da": dati.from_date.isoformat(), "motivo": dati.reason_code, "occorrenze": str(len(attesa)),
                 "visite": str(len(visite))},
            )  # fmt: skip
            return await self._esito(conn, t, r, 0, len(attesa) + len(visite), len(visite))

        return await annullamenti.in_transazione(
            self.servizio, sede, A_TERMINA, TIPO, CH_ANNULLA, ricorrenza, verifica, corpo
        )

    @staticmethod
    async def _esito(
        conn: AsyncConnection, t: uuid.UUID, r: _Regola, aggiunte: int, annullate: int, visite: int
    ) -> SerEsito:
        return SerEsito(
            recurrence_id=r.id,
            request_id=r.richiesta,
            request_state=await annullamenti.stato_richiesta(conn, t, r.richiesta),
            added=aggiunte,
            cancelled=annullate,
            cancelled_visits=visite,
        )
