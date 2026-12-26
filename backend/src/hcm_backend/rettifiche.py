"""Rettifica degli orari veri e riapertura di una visita completata (W-HUB-021, W-HUB-022, W-SCH-003; REQ-HUB-021, REQ-HUB-022,
REQ-SCH-003; CA-HUB-021-01, CA-HUB-022-01, CA-SCH-003-01; PER-027; HCM-08 `S/visits/{id}/actual-time-corrections`,
`S/visits/{id}/reopen`; DEC-157, DEC-158; DoR M08 §7).

- Solo una visita COMPLETATA, da parte dell'ufficio, con un motivo. Chi conferma dice quale revisione degli orari aveva davanti: se
  intanto e cambiata, 409 e si rilegge; per questo ripetere l'invio non corregge due volte.
- Rettifica: arrivo, inizio e fine in ordine, mai nel futuro, entro 12 ore dal giro. L'anteprima mostra durata e ritardo prima e dopo,
  e le altre visite della squadra che si sovrappongono: sono un avviso, perche anche gli altri orari possono essere sbagliati.
- Riapertura: finche non sono passate 12 ore dal rientro previsto, se la squadra non e gia andata oltre e nessuna persona o mezzo e
  diventato indisponibile. Arrivo e inizio restano; la fine di prima non vale piu e resta nello storico. La visita si conta una
  volta sola, quando la squadra la chiude di nuovo. Una fine registrata prima della riapertura non la richiude.
- Il database conserva gli eventi e la revisione di prima (0062). Nessun giro passato si ripianifica: si ricalcolano solo gli orari
  previsti di quello in corso, con lo stesso job delle registrazioni.

La nota e testo libero: vive solo nella sua tabella, mai in storico, audit, outbox o log (L12).
"""

# ruff: noqa: E501, S608 (testo lungo; SQL composto solo da frammenti costanti)
from __future__ import annotations

import json
import unicodedata
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal, get_args

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    account,
    agenda,
    annullamenti,
    conferma,
    esecuzione,
    identita,
    percorso,
    permessi,
    previsioni_job,
    rivalutazione,
    sedi,
    storico,
    viaggi,
    visite,
)
from hcm_backend.pianificazione import Verifica
from hcm_backend.turni import _BLOCCA

CH_RETTIFICA = "operativo.visita.rettificare"  # PER-027
A_ANTEPRIMA = "visite.orari_anteprima"
A_RETTIFICA = "visite.orari_rettifica"
A_RIAPRI = "visite.riapri"
EVENTO_RETTIFICA = "visita.orari_rettificati"
EVENTO_RIAPERTA = "visita.riaperta"
LIMITE = esecuzione.SCADENZA_APERTURA
RetMotivo = Literal["orario_sbagliato", "registrata_tardi", "segnalata_da_operatore", "altro"]
RiaMotivo = Literal["chiusa_per_errore", "visita_non_finita", "altro"]
MOTIVI_RETTIFICA: tuple[str, ...] = get_args(RetMotivo)  # PROVVISORI; copie congelate nella migrazione 0062
MOTIVI_RIAPERTURA: tuple[str, ...] = get_args(RiaMotivo)
# una persona o un mezzo che adesso non c'e: la visita non puo tornare in corso con loro
NON_DISPONIBILI = frozenset(
    {"assenza_dopo_conferma", "fermo_dopo_conferma", "trasferimento_dopo_conferma", "professionista_assente", "veicolo_indisponibile"}
)  # fmt: skip

M_NON_COMPLETATA = "visita_non_completata"
M_CAMBIATA = "esecuzione_cambiata"
M_ORDINE = "orari_fuori_ordine"
M_FUTURO = "orario_futuro"
M_LONTANO = "orario_lontano_dal_giro"
M_UGUALI = "orari_uguali"
M_SCADUTA = "riapertura_scaduta"
M_OLTRE = "squadra_gia_oltre"
M_RISORSE = "risorse_non_disponibili"


class VisitaNonCompletata(account.ConflittoRisorsa):
    voce = (M_NON_COMPLETATA, "Si puo fare solo su una visita completata")


class EsecuzioneCambiata(account.ConflittoRisorsa):
    voce = (M_CAMBIATA, "Gli orari della visita sono cambiati: rileggerli prima di confermare")


class RiaperturaScaduta(account.ConflittoRisorsa):
    voce = (M_SCADUTA, "Il giro e finito da troppo tempo: si possono solo correggere gli orari")


class SquadraGiaOltre(account.ConflittoRisorsa):
    voce = (M_OLTRE, "La squadra e gia passata a un'altra visita")


class RisorseNonDisponibili(account.ConflittoRisorsa):
    voce = (M_RISORSE, "Una persona o il mezzo della visita non e piu disponibile")


# --- Modelli ---------------------------------------------------------------------------------------------------------


class RetOrari(BaseModel):
    """`observed_revision`: `execution.revision` che si aveva davanti."""

    model_config = ConfigDict(extra="forbid")

    arrived_at: AwareDatetime
    started_at: AwareDatetime
    ended_at: AwareDatetime
    observed_revision: int = Field(ge=1)


def _pulita(v: str | None) -> str | None:
    pulita = " ".join(v.split()) if v else ""
    if any(unicodedata.category(c) in ("Cc", "Cs") for c in pulita):
        raise ValueError("nota non ammessa")
    return pulita or None


class RetRettifica(RetOrari):
    """`note` obbligatoria con il motivo `altro`."""

    reason_code: RetMotivo
    note: str | None = Field(default=None, max_length=esecuzione.NOTA_MASSIMA)

    _nota = field_validator("note")(_pulita)


class RiaRiapertura(BaseModel):
    """`note` obbligatoria con il motivo `altro`."""

    model_config = ConfigDict(extra="forbid")

    observed_revision: int = Field(ge=1)
    reason_code: RiaMotivo
    note: str | None = Field(default=None, max_length=esecuzione.NOTA_MASSIMA)

    _nota = field_validator("note")(_pulita)


class RetMisure(BaseModel):
    """`start_delay_min`: minuti dall'orario concordato all'inizio vero; negativi se e cominciata prima."""

    times: esecuzione.VisOrari
    duration_s: int
    start_delay_min: int


class RetSovrapposta(BaseModel):
    """Un'altra visita di qualcuno della squadra, negli stessi minuti. `ended_at` nullo: ancora aperta."""

    visit_id: uuid.UUID
    service_name: str
    arrived_at: datetime
    ended_at: datetime | None


class RetAnteprima(BaseModel):
    before: RetMisure
    after: RetMisure
    overlaps: list[RetSovrapposta]


class RetEsito(BaseModel):
    visit_id: uuid.UUID
    execution_state: Literal["completata", "in_corso"]
    execution_revision: int


# --- SQL -------------------------------------------------------------------------------------------------------------

_VISITA = text(
    "SELECT v.lifecycle_state, g.agreed_start, y.state, y.execution_revision, y.arrived_at, y.started_at, y.ended_at, y.last_event_id, "
    "min(b.planned_departure), max(b.planned_return), array_agg(DISTINCT a.operator_id) FROM visit v "
    "JOIN visit_agreement_revision g ON g.tenant_id = v.tenant_id AND g.id = v.current_agreement_id "
    "JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "JOIN route_block b ON b.tenant_id = a.tenant_id AND b.id = a.route_block_id "
    "LEFT JOIN visit_execution y ON y.tenant_id = v.tenant_id AND y.visit_id = v.id AND y.active "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = :v GROUP BY v.id, g.id, y.id"
)
_ALTRE = (
    "FROM visit_execution y JOIN visit v ON v.tenant_id = y.tenant_id AND v.id = y.visit_id "
    "WHERE y.tenant_id = :t AND y.active AND y.visit_id <> :v AND EXISTS (SELECT 1 "
    "FROM visit_role_assignment a WHERE a.tenant_id = v.tenant_id AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "AND a.operator_id = ANY(:ops)) "
)
_SOVRAPPOSTE = text(
    "SELECT y.visit_id, (SELECT c.name FROM occurrence o JOIN request_line l ON l.tenant_id = o.tenant_id AND l.id = o.request_line_id "
    "JOIN service_catalog c ON c.tenant_id = l.tenant_id AND c.id = l.service_id WHERE o.tenant_id = v.tenant_id AND o.id = v.occurrence_id), "
    f"y.arrived_at, y.closed_at {_ALTRE} AND v.site_id = :s AND y.arrived_at < :fine AND COALESCE(y.closed_at, :ora) > :arrivo "
    "ORDER BY y.arrived_at, y.visit_id LIMIT 20"
)
# Una visita aperta e dimenticata da tempo non conta, come in `agenda._ALTRA_APERTA`. Una «non eseguita» senza arrivo conta solo se e
# la visita subito dopo nello stesso giro. Si confronta con l'inizio: una fine corretta puo cadere dopo l'arrivo da
# un altro. Piu avanti e una telefonata, come in `previsioni._ultima_sul_posto`.
_GIA_OLTRE = text(
    f"SELECT EXISTS (SELECT 1 {_ALTRE} AND CASE WHEN y.closed_at IS NULL THEN y.arrived_at > :soglia "
    "WHEN y.arrived_at IS NOT NULL THEN y.arrived_at >= :inizio ELSE y.closed_at >= :inizio AND v.id = ("
    "SELECT v2.id FROM visit_role_assignment a1 JOIN visit v1 ON v1.tenant_id = a1.tenant_id AND v1.id = :v "
    "AND a1.visit_schedule_revision_id = v1.current_schedule_revision_id "
    "JOIN visit_agreement_revision g1 ON g1.tenant_id = v1.tenant_id AND g1.id = v1.current_agreement_id "
    "JOIN visit_role_assignment a2 ON a2.tenant_id = a1.tenant_id AND a2.route_block_id = a1.route_block_id "
    "JOIN visit v2 ON v2.tenant_id = a2.tenant_id AND v2.current_schedule_revision_id = a2.visit_schedule_revision_id "
    "AND v2.lifecycle_state = 'confermata' "
    "JOIN visit_agreement_revision g2 ON g2.tenant_id = v2.tenant_id AND g2.id = v2.current_agreement_id "
    "WHERE a1.tenant_id = :t AND g2.agreed_start > g1.agreed_start ORDER BY g2.agreed_start, v2.id LIMIT 1) END)"
)
_RETTIFICA = text(
    "INSERT INTO visit_execution_correction (tenant_id, site_id, visit_id, observed_revision, arrived_at, started_at, ended_at, "
    "reason_code, note, actor_account_id, corrected_at) VALUES (:t, :s, :v, :rev, :arrivo, :inizio, :fine, :motivo, :nota, :by, :ora)"
)
_RIAPRI = text(
    "INSERT INTO visit_reopen_event (tenant_id, site_id, visit_id, observed_revision, invalidated_end_event_id, reason_code, note, "
    "actor_account_id, reopened_at) VALUES (:t, :s, :v, :rev, :fine, :motivo, :nota, :by, :ora)"
)


@dataclass(frozen=True)
class _Completata:
    concordato: datetime
    revisione: int
    orari: esecuzione.VisOrari
    fine: datetime
    evento_fine: uuid.UUID
    partenza: datetime
    rientro: datetime
    squadra: Sequence[uuid.UUID]


def _misure(orari: esecuzione.VisOrari, fine: datetime, concordato: datetime) -> RetMisure:
    return RetMisure(
        times=orari,
        duration_s=int((fine - orari.started_at).total_seconds()),
        start_delay_min=round((orari.started_at - concordato).total_seconds() / 60),
    )


def _ora(istante: datetime) -> str:
    return istante.astimezone(UTC).strftime("%Y-%m-%dt%H:%M:%Sz")


class ServizioRettifiche:
    def __init__(
        self, servizio: conferma.ServizioConferma, pubblica: Callable[[uuid.UUID, Sequence[uuid.UUID]], None]
    ) -> None:
        """`pubblica`: manda al worker il ricalcolo degli orari previsti, a transazione conclusa."""
        self.servizio, self._pubblica = servizio, pubblica

    @staticmethod
    async def _leggi(
        conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, visita: uuid.UUID, osservata: int
    ) -> _Completata:
        r = (await conn.execute(_VISITA, {"t": t, "s": s, "v": visita})).one_or_none()
        if r is None:  # altra sede, altra azienda o inesistente: la stessa risposta
            raise account.NonTrovato(visite.M_NON_TROVATA, None, {s}, CH_RETTIFICA)
        if r[0] != "confermata" or r[2] is None:
            raise VisitaNonCompletata(M_NON_COMPLETATA, visita, {s}, CH_RETTIFICA)
        if r[3] != osservata:  # prima dello stato: un altro l'ha corretta, riaperta o richiusa
            raise EsecuzioneCambiata(M_CAMBIATA, visita, {s}, CH_RETTIFICA)
        if r[2] != "completata":
            raise VisitaNonCompletata(M_NON_COMPLETATA, visita, {s}, CH_RETTIFICA)
        orari = esecuzione.VisOrari(arrived_at=r[4], started_at=r[5], ended_at=r[6])
        return _Completata(r[1], r[3], orari, r[6], r[7], r[8], r[9], r[10])

    async def _blocca(
        self, conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, visita: uuid.UUID, osservata: int
    ) -> _Completata:
        """In fila con le registrazioni: prima chi condivide un operatore, poi la visita. E rilegge."""
        x = await self._leggi(conn, t, s, visita, osservata)
        for o in sorted(x.squadra, key=str):
            await conn.execute(_BLOCCA, {"chiave": f"esecuzione:{t}:{o}"})
        await percorso.blocca_visite(conn, t, [visita])
        return await self._leggi(conn, t, s, visita, osservata)

    @staticmethod
    def _valida(x: _Completata, dati: RetOrari, visita: uuid.UUID, s: uuid.UUID, adesso: datetime) -> None:
        def no(codice: str, campo: str) -> account.RichiestaNonValida:
            return account.RichiestaNonValida(codice, visita, {s}, CH_RETTIFICA, campo)

        if dati.started_at < dati.arrived_at:
            raise no(M_ORDINE, "started_at")
        if dati.ended_at < dati.started_at:
            raise no(M_ORDINE, "ended_at")
        if dati.ended_at > adesso:
            raise no(M_FUTURO, "ended_at")
        if dati.arrived_at < x.partenza - LIMITE:
            raise no(M_LONTANO, "arrived_at")
        if dati.ended_at > x.rientro + LIMITE:
            raise no(M_LONTANO, "ended_at")
        if (dati.arrived_at, dati.started_at, dati.ended_at) == (
            x.orari.arrived_at,
            x.orari.started_at,
            x.orari.ended_at,
        ):
            raise no(M_UGUALI, "ended_at")

    @staticmethod
    def _nota(motivo: str, nota: str | None, visita: uuid.UUID, s: uuid.UUID) -> None:
        if motivo == "altro" and nota is None:
            raise account.RichiestaNonValida(agenda.M_NOTA, visita, {s}, CH_RETTIFICA, "note")

    async def anteprima(
        self, sede: sedi.SedeAttiva, visita: uuid.UUID, dati: RetOrari, verifica: Verifica
    ) -> RetAnteprima:
        """Che cosa cambierebbe. Non scrive niente."""
        s = sede.site_id

        async def corpo(conn: AsyncConnection, attore: identita.Attore, adesso: datetime) -> RetAnteprima:
            t = attore.tenant_id
            if not permessi.consentito(attore, visite.CH_CALENDARIO, s):  # la risposta dice altre visite
                raise account.NonConsentito("permesso_negato", None, {s}, visite.CH_CALENDARIO)
            x = await self._leggi(conn, t, s, visita, dati.observed_revision)
            self._valida(x, dati, visita, s, adesso)
            nuovi = esecuzione.VisOrari(
                arrived_at=dati.arrived_at, started_at=dati.started_at, ended_at=dati.ended_at
            )
            periodo = {"arrivo": dati.arrived_at, "fine": dati.ended_at, "ora": adesso}
            righe = await conn.execute(_SOVRAPPOSTE, {"t": t, "s": s, "v": visita, "ops": list(x.squadra), **periodo})  # fmt: skip
            return RetAnteprima(
                before=_misure(x.orari, x.fine, x.concordato),
                after=_misure(nuovi, dati.ended_at, x.concordato),
                overlaps=[
                    RetSovrapposta(visit_id=r[0], service_name=r[1], arrived_at=r[2], ended_at=r[3])
                    for r in righe
                ],
            )

        return await annullamenti.in_transazione(
            self.servizio, sede, A_ANTEPRIMA, visite.TIPO, CH_RETTIFICA, visita, verifica, corpo
        )

    async def rettifica(
        self, sede: sedi.SedeAttiva, visita: uuid.UUID, dati: RetRettifica, verifica: Verifica
    ) -> RetEsito:
        s = sede.site_id
        self._nota(dati.reason_code, dati.note, visita, s)

        async def corpo(
            conn: AsyncConnection, attore: identita.Attore, adesso: datetime
        ) -> tuple[RetEsito, uuid.UUID | None]:
            t = attore.tenant_id
            x = await self._blocca(conn, t, s, visita, dati.observed_revision)
            self._valida(x, dati, visita, s, adesso)
            await conn.execute(
                _RETTIFICA,
                {"t": t, "s": s, "v": visita, "rev": x.revisione, "arrivo": dati.arrived_at, "inizio": dati.started_at,
                 "fine": dati.ended_at, "motivo": dati.reason_code, "nota": dati.note, "by": attore.account_id, "ora": adesso},
            )  # fmt: skip
            prima = {
                "arrivo": _ora(x.orari.arrived_at),
                "inizio": _ora(x.orari.started_at),
                "fine": _ora(x.fine),
            }
            dopo = {
                "arrivo": _ora(dati.arrived_at),
                "inizio": _ora(dati.started_at),
                "fine": _ora(dati.ended_at),
            }
            lavoro = await self._traccia(conn, attore, s, visita, x, adesso, EVENTO_RETTIFICA, dati.reason_code, "completata", prima, dopo)  # fmt: skip
            return RetEsito(
                visit_id=visita, execution_state="completata", execution_revision=x.revisione + 1
            ), lavoro

        return await self._concludi(sede, A_RETTIFICA, visita, verifica, corpo)

    async def riapri(
        self, sede: sedi.SedeAttiva, visita: uuid.UUID, dati: RiaRiapertura, verifica: Verifica
    ) -> RetEsito:
        s = sede.site_id
        self._nota(dati.reason_code, dati.note, visita, s)

        async def corpo(
            conn: AsyncConnection, attore: identita.Attore, adesso: datetime
        ) -> tuple[RetEsito, uuid.UUID | None]:
            t = attore.tenant_id
            x = await self._blocca(conn, t, s, visita, dati.observed_revision)
            if adesso > x.rientro + LIMITE:
                raise RiaperturaScaduta(M_SCADUTA, visita, {s}, CH_RETTIFICA)
            valori = {
                "t": t,
                "v": visita,
                "ops": list(x.squadra),
                "soglia": adesso - LIMITE,
                "inizio": x.orari.started_at,
            }
            if (await conn.execute(_GIA_OLTRE, valori)).scalar_one():
                raise SquadraGiaOltre(M_OLTRE, visita, {s}, CH_RETTIFICA)
            valutata = (await rivalutazione.valuta_visite(conn, t, s, [visita]))[0][visita]
            viaggi.esigi_completi()
            if NON_DISPONIBILI.intersection(valutata.valutazione.motivi):
                raise RisorseNonDisponibili(M_RISORSE, visita, {s}, CH_RETTIFICA)
            await conn.execute(
                _RIAPRI,
                {"t": t, "s": s, "v": visita, "rev": x.revisione, "fine": x.evento_fine, "motivo": dati.reason_code,
                 "nota": dati.note, "by": attore.account_id, "ora": max(adesso, x.fine)},
            )  # fmt: skip
            prima = {"stato": "completata", "fine": _ora(x.fine)}
            lavoro = await self._traccia(conn, attore, s, visita, x, adesso, EVENTO_RIAPERTA, dati.reason_code, "in_corso", prima, {"stato": "in_corso"})  # fmt: skip
            return RetEsito(
                visit_id=visita, execution_state="in_corso", execution_revision=x.revisione + 1
            ), lavoro

        return await self._concludi(sede, A_RIAPRI, visita, verifica, corpo)

    async def _concludi(
        self,
        sede: sedi.SedeAttiva,
        azione: str,
        visita: uuid.UUID,
        verifica: Verifica,
        corpo: annullamenti.Corpo[tuple[RetEsito, uuid.UUID | None]],
    ) -> RetEsito:
        esito, lavoro = await annullamenti.in_transazione(
            self.servizio, sede, azione, visite.TIPO, CH_RETTIFICA, visita, verifica, corpo
        )
        if lavoro is not None:
            self._pubblica(sede.sessione.tenant_id, [lavoro])
        return esito

    @staticmethod
    async def _traccia(
        conn: AsyncConnection,
        attore: identita.Attore,
        s: uuid.UUID,
        visita: uuid.UUID,
        x: _Completata,
        adesso: datetime,
        evento: str,
        motivo: str,
        stato: str,
        prima: dict[str, str],
        dopo: dict[str, str],
    ) -> uuid.UUID | None:
        """Storico e avviso all'hub; il ricalcolo solo se il giro puo essere ancora in corso."""
        t = attore.tenant_id
        await storico.registra(
            conn,
            tenant_id=t,
            site_id=s,
            aggregate_type="visita",
            aggregate_id=visita,
            event_type=evento,
            actor_account_id=attore.account_id,
            before=prima,
            after={**dopo, "revisione": str(x.revisione + 1)},
            reason_code=motivo,
        )
        await conn.execute(
            agenda._OUTBOX,
            {"t": t, "tipo": agenda.OUTBOX, "agg": visita, "ambito": f"site:{s}",
             "payload": json.dumps({"visit_id": str(visita), "execution_state": stato})},
        )  # fmt: skip
        if adesso > x.rientro + LIMITE:
            return None
        return await previsioni_job.accoda_rettifica(conn, t, s, visita)
