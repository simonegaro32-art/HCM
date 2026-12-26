"""Assenze degli operatori (W-STA-004; REQ-STA-004, CA-STA-004-01, BR-ORG-005/006; HCM-07 `operator_unavailability`,
migrazione 0058; HCM-08 `S/operators/{id}/unavailability`; DEC-136; DoR M07 §9).

Un'assenza dice QUANDO un operatore non puo lavorare, mai perche in termini di salute: i motivi sono un elenco chiuso
(`assenza_programmata`, `assenza_imprevista`, `recupero_mezzo`, `altro`) e non esiste testo libero. Segue le regole dei
fermi dei mezzi: si registra SUBITO, l'inizio passato parte da adesso, la fine e facoltativa, prima dell'inizio si annulla e
dopo l'inizio si chiude in anticipo.

L'assenza vale per la PERSONA, quindi in ogni sede: la registra una sede in cui lavora (sede principale o destinazione di
un trasferimento), le visite confermate toccate si rivalutano in tutte le sedi. Nessuna visita cambia da sola: diventa «non
fattibile» con un conflitto, e gli scenari (`scenari_servizio.py`) si applicano solo dopo la conferma di una persona. La
risposta elenca le sole visite della sede di chi registra.

Il turno resta com'e: chi pianifica legge i turni meno le assenze (`turni.senza_assenze`), con la riga dell'operatore bloccata, cosi una
conferma concorrente aspetta e vede l'assenza.

`fine_turno_anticipata` (W-STA-012) nasce solo dal telefono dell'operatore (`segnalazioni.py`) e finisce con il suo turno.
`end` senza orario la annulla, anche se e gia cominciata: era uno sbaglio e l'operatore non ha mai smesso.

`recupero_mezzo` nasce solo da un mezzo immobilizzato (W-VEH-005): la squadra del giro in corso non lavora finche non e
rientrata.

Permesso `operativo.operatori.gestire` (PER-029). Audit con soli codici e UUID.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import uuid
from collections.abc import Collection, Sequence
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, identita, permessi, rivalutazione
from hcm_backend.sforamenti import _VISIBILE, CH_OPERATORI, M_OPERATORE
from hcm_backend.turni import ServizioTurni

A_ELENCO = "operatori.assenza_elenco"
A_CREA = "operatori.assenza_crea"
A_TERMINA = "operatori.assenza_termina"
TIPO = "operator_unavailability"

M_PERIODO = "periodo_non_valido"
M_ASSENZA = "assenza_non_disponibile"
M_STATO = "stato_cambiato"
MOTIVI: tuple[str, ...] = (
    "assenza_programmata",
    "assenza_imprevista",
    "recupero_mezzo",
    "altro",
    "fine_turno_anticipata",
)
MotivoAssenza = Literal[
    "assenza_programmata", "assenza_imprevista", "recupero_mezzo", "altro", "fine_turno_anticipata"
]
MotivoRegistrabile = Literal["assenza_programmata", "assenza_imprevista", "altro"]
StatoAssenza = Literal["programmata", "in_corso", "conclusa", "annullata"]
ELENCO_MASSIMO = 100
GIORNI_INDIETRO = timedelta(days=30)


class NuovaAssenza(BaseModel):
    """Corpo di `POST S/operators/{id}/unavailability`. `starts_at` assente o passato = da adesso; `ends_at` assente =
    senza fine nota (si chiude poi con `end`)."""

    model_config = ConfigDict(extra="forbid")

    reason_code: MotivoRegistrabile
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None

    @model_validator(mode="after")
    def _ordine(self) -> NuovaAssenza:
        if self.starts_at is not None and self.ends_at is not None and not self.starts_at < self.ends_at:
            raise ValueError("inizio dopo la fine")
        return self


class FineAssenza(BaseModel):
    """Corpo (facoltativo) di `POST .../unavailability/{uid}/end`: `ends_at` assente = adesso."""

    model_config = ConfigDict(extra="forbid")

    ends_at: AwareDatetime | None = None


class Assenza(BaseModel):
    id: uuid.UUID
    operator_id: uuid.UUID
    reason_code: MotivoAssenza
    starts_at: datetime
    ends_at: datetime | None
    state: StatoAssenza
    ended_early: bool
    created_by: uuid.UUID
    created_at: datetime


class AssenzaRegistrata(Assenza):
    affected_visit_ids: list[uuid.UUID] = Field(
        description="Visite confermate della sede che adesso non sono piu fattibili: nessuna e stata modificata"
    )


class ElencoAssenze(BaseModel):
    items: list[Assenza]


_COLONNE = (
    "u.id, u.operator_id, u.reason_code, lower(u.period), upper(u.period), u.ended_early_at IS NOT NULL, "
    "u.cancelled_at IS NOT NULL, u.created_by, u.created_at"
)
_ELENCO = text(
    f"SELECT {_COLONNE} FROM operator_unavailability u WHERE u.tenant_id = :t AND u.operator_id = :o "  # noqa: S608
    "AND (upper_inf(u.period) OR upper(u.period) > :da) ORDER BY lower(u.period) DESC, u.id LIMIT :n"
)
_PER_ID = text(
    f"SELECT {_COLONNE} FROM operator_unavailability u "  # noqa: S608
    "WHERE u.tenant_id = :t AND u.operator_id = :o AND u.id = :i"
)
# prima la riga dell'operatore, come sospensioni, trasferimenti e conferme (che la leggono `FOR SHARE`)
_BLOCCA_OPERATORI = text(
    "SELECT id FROM operator WHERE tenant_id = :t AND id = ANY(:ids) ORDER BY id FOR NO KEY UPDATE"
).bindparams(bindparam("ids", type_=ARRAY(PGUUID(as_uuid=True))))
_CREA = text(
    "INSERT INTO operator_unavailability (id, tenant_id, site_id, operator_id, period, reason_code, vehicle_id, "
    "vehicle_unavailability_id, created_by) VALUES (:id, :t, :s, :o, "
    "tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)'), :motivo, :mezzo, :fermo, :by)"
)
# gia registrata: stesso motivo, stessa fine, e l'inizio nuovo ci cade dentro
_UGUALE = text(
    "SELECT id FROM operator_unavailability WHERE tenant_id = :t AND operator_id = :o AND cancelled_at IS NULL "
    "AND reason_code = :motivo AND vehicle_unavailability_id IS NULL "
    "AND upper(period) IS NOT DISTINCT FROM CAST(:a AS timestamptz) AND period @> CAST(:da AS timestamptz) "
    "ORDER BY created_at, id LIMIT 1"
)
_ANNULLA = text(
    "UPDATE operator_unavailability SET cancelled_at = :now, cancelled_by = :by WHERE tenant_id = :t AND id = :i"
)
_ANTICIPA = text(
    "UPDATE operator_unavailability SET period = tstzrange(lower(period), CAST(:fine AS timestamptz), '[)'), "
    "ended_early_at = :now, ended_early_by = :by WHERE tenant_id = :t AND id = :i"
)


def _stato(da: datetime, a: datetime | None, annullata: bool, adesso: datetime) -> StatoAssenza:
    if annullata:
        return "annullata"
    if adesso < da:
        return "programmata"
    return "in_corso" if a is None or adesso < a else "conclusa"


def _pubblica(r: Any, adesso: datetime) -> Assenza:
    return Assenza(
        id=r[0],
        operator_id=r[1],
        reason_code=r[2],
        starts_at=r[3],
        ends_at=r[4],
        state=_stato(r[3], r[4], bool(r[6]), adesso),
        ended_early=bool(r[5]),
        created_by=r[7],
        created_at=r[8],
    )


async def blocca_operatori(
    conn: AsyncConnection, tenant: uuid.UUID, operatori: Collection[uuid.UUID]
) -> None:
    await conn.execute(_BLOCCA_OPERATORI, {"t": tenant, "ids": sorted(operatori, key=lambda u: u.int)})


async def registra_recupero(
    conn: AsyncConnection,
    attore: identita.Attore,
    sede: uuid.UUID,
    operatori: Sequence[uuid.UUID],
    veicolo: uuid.UUID,
    fermo: uuid.UUID,
    da: datetime,
    a: datetime,
    adesso: datetime,
) -> None:
    """W-VEH-005: la squadra di un mezzo immobilizzato non lavora finche non e rientrata. Le righe degli operatori sono gia
    bloccate dal chiamante."""
    for o in sorted(operatori, key=lambda u: u.int):
        nuova = uuid.uuid4()
        await conn.execute(
            _CREA,
            {"id": nuova, "t": attore.tenant_id, "s": sede, "o": o, "da": da, "a": a, "motivo": "recupero_mezzo",
             "mezzo": veicolo, "fermo": fermo, "by": attore.account_id},
        )  # fmt: skip
        await rivalutazione.assenza_cambiata(conn, attore, sede, nuova, adesso, o, da, a, False)


class ServizioAssenze:
    """Nella transazione del chiamante, dopo `sedi.verifica_in`."""

    def __init__(self, turni: ServizioTurni) -> None:
        self.scrittura = turni.scrittura
        self.registro, self.orologio = turni.registro, turni.orologio

    async def _operatore(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, operatore: uuid.UUID
    ) -> None:
        if not permessi.consentito(attore, CH_OPERATORI, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_OPERATORI)
        visibile = await conn.execute(_VISIBILE, {"t": attore.tenant_id, "o": operatore, "s": sede})
        if (
            visibile.first() is None
        ):  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_OPERATORE, None, {sede}, CH_OPERATORI)

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        assenza: uuid.UUID,
        sede: uuid.UUID,
    ) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", assenza, [sede], oggetto=CH_OPERATORI, tipo=TIPO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    async def _riga(
        self, conn: AsyncConnection, attore: identita.Attore, operatore: uuid.UUID, assenza: uuid.UUID
    ) -> Any:
        valori = {"t": attore.tenant_id, "o": operatore, "i": assenza}
        return (await conn.execute(_PER_ID, valori)).one_or_none()

    async def elenco(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, operatore: uuid.UUID
    ) -> ElencoAssenze:
        await self._operatore(conn, attore, sede, operatore)
        adesso = self.orologio()
        valori = {"t": attore.tenant_id, "o": operatore, "da": adesso - GIORNI_INDIETRO, "n": ELENCO_MASSIMO}
        return ElencoAssenze(items=[_pubblica(r, adesso) for r in await conn.execute(_ELENCO, valori)])

    async def crea(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        dati: NuovaAssenza,
    ) -> AssenzaRegistrata:
        await self._operatore(conn, attore, sede, operatore)
        await blocca_operatori(conn, attore.tenant_id, [operatore])
        adesso = self.orologio()
        inizio = adesso if dati.starts_at is None or dati.starts_at < adesso else dati.starts_at
        if dati.ends_at is not None and dati.ends_at <= inizio:
            raise account.RichiestaNonValida(M_PERIODO, operatore, {sede}, CH_OPERATORI, "ends_at")
        gia = (
            await conn.execute(
                _UGUALE,
                {
                    "t": attore.tenant_id,
                    "o": operatore,
                    "da": inizio,
                    "a": dati.ends_at,
                    "motivo": dati.reason_code,
                },
            )
        ).scalar_one_or_none()
        if gia is not None:  # lo stesso invio due volte: una sola assenza, e la stessa risposta
            colpite = await rivalutazione.assenza_cambiata(
                conn, attore, sede, gia, adesso, operatore, inizio, dati.ends_at, False
            )
            riga = await self._riga(conn, attore, operatore, gia)
            return AssenzaRegistrata(**_pubblica(riga, adesso).model_dump(), affected_visit_ids=colpite)
        nuova = uuid.uuid4()
        try:
            async with conn.begin_nested():
                await conn.execute(
                    _CREA,
                    {"id": nuova, "t": attore.tenant_id, "s": sede, "o": operatore, "da": inizio, "a": dati.ends_at,
                     "motivo": dati.reason_code, "mezzo": None, "fermo": None, "by": attore.account_id},
                )  # fmt: skip
        except (
            IntegrityError
        ) as exc:  # periodo rifiutato dal trigger (orologi divergenti): conflitto di stato
            raise account.TransizioneNonValida(M_STATO, operatore, {sede}, CH_OPERATORI) from exc
        await self._audit(conn, attore, A_CREA, nuova, sede)
        colpite = await rivalutazione.assenza_cambiata(
            conn, attore, sede, nuova, adesso, operatore, inizio, dati.ends_at, False
        )
        riga = await self._riga(conn, attore, operatore, nuova)
        return AssenzaRegistrata(**_pubblica(riga, adesso).model_dump(), affected_visit_ids=colpite)

    async def termina(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        assenza: uuid.UUID,
        dati: FineAssenza,
    ) -> AssenzaRegistrata:
        """Prima dell'inizio annulla (o accorcia, con una fine dopo l'inizio); dopo l'inizio chiude adesso o alla fine
        indicata: mai nel passato e sempre prima della fine attuale."""
        await self._operatore(conn, attore, sede, operatore)
        await blocca_operatori(conn, attore.tenant_id, [operatore])
        adesso = self.orologio()
        riga = await self._riga(conn, attore, operatore, assenza)
        if riga is None:
            raise account.NonTrovato(M_ASSENZA, None, {sede}, CH_OPERATORI)
        da, a = riga[3], riga[4]
        if bool(riga[6]) or (a is not None and adesso >= a):  # annullata o conclusa
            raise account.TransizioneNonValida("transizione_non_valida", operatore, {sede}, CH_OPERATORI)
        fine = dati.ends_at
        if fine is not None and (fine < adesso or (a is not None and fine >= a)):
            raise account.RichiestaNonValida(M_PERIODO, operatore, {sede}, CH_OPERATORI, "ends_at")
        # una fine turno chiusa senza dire quando era uno sbaglio: l'operatore non ha mai smesso
        sbaglio = riga[2] == "fine_turno_anticipata" and fine is None
        annulla = sbaglio or (adesso < da and (fine is None or fine <= da))
        valori: dict[str, Any] = {
            "t": attore.tenant_id,
            "i": assenza,
            "now": adesso,
            "by": attore.account_id,
        }
        if not annulla:
            valori["fine"] = max(fine or adesso, da + timedelta(microseconds=1))
        try:
            async with conn.begin_nested():
                await conn.execute(_ANNULLA if annulla else _ANTICIPA, valori)
        except IntegrityError as exc:  # stato cambiato o orologi divergenti: mai un 500
            raise account.TransizioneNonValida(M_STATO, operatore, {sede}, CH_OPERATORI) from exc
        await self._audit(conn, attore, A_TERMINA, assenza, sede)
        colpite = await rivalutazione.assenza_cambiata(
            conn, attore, sede, assenza, adesso, operatore, da, a, True
        )
        dopo = await self._riga(conn, attore, operatore, assenza)
        return AssenzaRegistrata(**_pubblica(dopo, adesso).model_dump(), affected_visit_ids=colpite)
