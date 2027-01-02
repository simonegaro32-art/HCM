"""Parametri di azienda e sede (W-CFG-002; REQ-CFG-002, CA-CFG-002-01; HCM-08 API-007; HCM-07 DAT-007).

Il valore EFFICACE di un parametro per una sede e, in ordine: l'override della sede (ultima revisione non di
reset), il valore aziendale (ultima revisione con `site_id` NULL), il valore INIZIALE codificato qui. Il reset
di una sede toglie l'override (nuova revisione di reset, lo storico resta); non scrive il valore aziendale.

Definizioni (HCM-07 r.68 «allowlist codificata»): chiave, tipo, unita, limiti, valore iniziale e versione sono
nel codice, non in una tabella. Solo i parametri di REQ-CFG-002: nessun parametro per singolo operatore,
nessun vincolo duro o di sicurezza. «Massimo urgente» (`urgent_max_delay_minutes`, W-URG-001, DEC-129): di
quanto un'urgenza puo ritardare una visita gia confermata. Il massimo ammesso, 60 minuti, e nel codice:
nessuna azienda lo supera (TBD-01 resta aperto sul valore).

VALORI INIZIALI (TBD-18, D8 b) confermata dal titolare: DEC-63; da calibrare in M06): valori iniziali e
limiti ammessi qui sotto NON sono valori consolidati della baseline (HCM-03 14.1 li rimanda a TBD-18; solo il
controllo D-1 alle 16:00 e consolidato). Sono modificabili solo cambiando questo modulo (e la versione della
definizione). Nessun valore e normativo.

Autorizzazioni (D9 c), deroga alla colonna «D/Dg» di HCM-08 r.96,102, DEC-64):
- `PUT T/parameters/{key}` e `POST T/sites`: SOLO la Direzione, e solo se la chiave di permesso e consentita
  su TUTTE le sedi dell'azienda (non solo le sue): un valore aziendale cambia il valore efficace di sedi
  che il mandato parziale non copre. L'Amministrativo, con o senza delega, e l'Operatore: 403.
- `PUT/DELETE S/parameters/{key}` (override e reset di una sede) e `PATCH S`: la Direzione e
  l'Amministrativo con la delega di configurazione SU QUELLA SEDE (`permessi.consentito`: deny, ambito,
  deleghe).
- `GET T/parameters`: la Direzione con la chiave consentita su almeno una sede; `GET S/parameters`: come le
  scritture di sede.

Margine di viaggio: il massimo EFFICACE non scende mai sotto il minimo EFFICACE. Il controllo si fa sul valore
RISULTANTE (ovvero sulla combinazione di valore aziendale e override di ciascuna sede) per ogni
scrittura, reset compreso. Una modifica del valore aziendale che renderebbe incoerente un override di
sede GIA esistente e RIFIUTATA (422, codice fisso `margine_viaggio_incoerente`): non si modificano ne
si cancellano in silenzio gli override altrui; chi vuole quel valore aziendale prima sistema (o
resetta) l'override della sede.

Scritture: in una transazione, con un lock consultivo per azienda (`pg_advisory_xact_lock`: i controlli di
coerenza fra chiavi diverse leggono lo stato e non reggerebbero la concorrenza) e `If-Match` = numero della
revisione corrente dello stesso (chiave, ambito), 0 se non ce n'e ancora (valore iniziale o ereditato):
diverso = 412, assente = 428. UNIQUE (azienda, chiave, sede, revisione) e il trigger di continuita sono
la seconda barriera. Nessuna simulazione preventiva: la modifica valida si salva e basta; nessuna visita
confermata viene toccata (nessuna visita esiste ancora; il controllo ordinario del piano e di M06, SC-03-25).

Audit con codici fissi, in transazione col fatto (`parametri.*`): bersaglio = la revisione scritta, mai il
valore ne l'identita di persone; `object_code` e la chiave di permesso. Negazioni con motivo fisso.
"""

from __future__ import annotations

import json
import re
import uuid
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr, StringConstraints
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, permessi
from hcm_backend.realtime import Sessione

CH_PARAMETRI = "configurazione.parametri"  # PER-053 (D `S`, A `Dg`, O `-`)
A_ELENCO_AZIENDA = "parametri.azienda_elenco"
A_IMPOSTA_AZIENDA = "parametri.azienda_imposta"
A_ELENCO_SEDE = "parametri.sede_elenco"
A_IMPOSTA_SEDE = "parametri.sede_imposta"
A_RESET_SEDE = "parametri.sede_reset"
STORICO_RECENTE = 10  # revisioni recenti restituite per parametro
MARGINE_INCOERENTE = "margine_viaggio_incoerente"
CONFERMA_RICHIESTA = (
    "conferma_richiesta"  # W-CFG-004: valore ammesso ma fuori dal consigliato, senza conferma
)

_ORARIO = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])")

Tipo = Literal["boolean", "integer", "time"]
Origine = Literal["initial", "company", "site"]
Valore = bool | int | str


def _minuti_orario(valore: str) -> int:
    m = _ORARIO.fullmatch(valore)
    if m is None:
        raise ValueError("formato_orario_non_valido")
    return int(m.group(1)) * 60 + int(m.group(2))


def _numero(d: Definizione, valore: object) -> int:
    """Valore confrontabile: intero, oppure minuti dalla mezzanotte per gli orari."""
    return _minuti_orario(str(valore)) if d.tipo == "time" else int(str(valore))


@dataclass(frozen=True)
class Definizione:
    """Definizione tecnica di un parametro (allowlist codificata). Ambito: azienda e sede."""

    chiave: str
    tipo: Tipo
    unita: str | None
    iniziale: Valore
    minimo: int | str | None = None  # intero (unita della definizione) oppure "HH:MM"
    massimo: int | str | None = None
    # Intervallo CONSIGLIATO (W-CFG-004, provvisorio come i limiti: TBD-18): dentro l'ammesso; fuori da qui un
    # valore ammesso si salva solo con conferma esplicita. Assente per i booleani.
    consigliato_minimo: int | str | None = None
    consigliato_massimo: int | str | None = None
    versione: int = 1

    def __post_init__(self) -> None:
        self.valida(self.iniziale)  # invariante dell'import: il valore iniziale rispetta la definizione
        if self.tipo == "boolean":
            if self.consigliato_minimo is not None or self.consigliato_massimo is not None:
                raise RuntimeError(f"intervallo consigliato non ammesso per {self.chiave}")
            return
        if self.consigliato_minimo is None or self.consigliato_massimo is None:
            raise RuntimeError(f"intervallo consigliato mancante per {self.chiave}")
        # invarianti dell'import: consigliato dentro l'ammesso, valore iniziale dentro il consigliato
        for estremo in (self.consigliato_minimo, self.consigliato_massimo):
            self.valida(estremo)
        if _numero(self, self.consigliato_minimo) > _numero(self, self.consigliato_massimo):
            raise RuntimeError(f"intervallo consigliato invertito per {self.chiave}")
        if self.fuori_consigliato(self.iniziale):
            raise RuntimeError(f"valore iniziale fuori dal consigliato per {self.chiave}")

    def fuori_consigliato(self, valore: Valore) -> bool:
        """True se il valore (gia valido) e fuori dall'intervallo consigliato. Booleani: mai."""
        if self.tipo == "boolean":
            return False
        n = _numero(self, valore)
        return not (_numero(self, self.consigliato_minimo) <= n <= _numero(self, self.consigliato_massimo))

    def valida(self, valore: object) -> Valore:
        """Valore normalizzato o `ValueError(codice fisso)`: mai il valore ricevuto nel messaggio."""
        if self.tipo == "boolean":
            if type(valore) is not bool:
                raise ValueError("tipo_errato")
            return valore
        if self.tipo == "integer":
            if type(valore) is not int:  # bool escluso (e un int in Python)
                raise ValueError("tipo_errato")
            if not (int(str(self.minimo)) <= valore <= int(str(self.massimo))):
                raise ValueError("fuori_limiti")
            return valore
        if not isinstance(valore, str):
            raise ValueError("tipo_errato")
        minuti = _minuti_orario(valore)
        if not (_minuti_orario(str(self.minimo)) <= minuti <= _minuti_orario(str(self.massimo))):
            raise ValueError("fuori_limiti")
        return valore


# --- Valori iniziali e limiti: iniziali (TBD-18, DEC-63): da calibrare in M06 ----------------------
_DEFINIZIONI = (
    Definizione("travel_buffer_enabled", "boolean", None, True),
    Definizione("travel_buffer_percent", "integer", "percent", 10, 0, 50, 5, 20),
    Definizione("travel_buffer_min_minutes", "integer", "minutes", 5, 0, 30, 0, 10),
    Definizione("travel_buffer_max_minutes", "integer", "minutes", 20, 0, 60, 10, 30),
    Definizione("intermediate_return_threshold_minutes", "integer", "minutes", 60, 15, 240, 30, 120),
    Definizione("delay_tolerance_minutes", "integer", "minutes", 15, 5, 60, 10, 30),
    # Quanto un'urgenza puo far ritardare le visite dopo di lei (DEC-129): PROVVISORIO, il valore e di TBD-01.
    Definizione("urgent_max_delay_minutes", "integer", "minutes", 30, 5, 60, 15, 45),
    Definizione("gps_stale_minutes", "integer", "minutes", 10, 2, 60, 5, 15),
    # Il solo orario consolidato (HCM-03 14.1: «ore 16 come riferimento»); i limiti sono provvisori.
    Definizione("plan_check_d1_time", "time", "time_of_day", "16:00", "12:00", "20:00", "14:00", "18:00"),
    Definizione(
        "plan_check_prestart_time", "time", "time_of_day", "07:00", "05:00", "10:00", "06:00", "08:00"
    ),
    Definizione("vehicle_preparation_minutes", "integer", "minutes", 0, 0, 60, 0, 15),
    Definizione("pending_review_minutes", "integer", "minutes", 30, 5, 240, 15, 60),
)
DEFINIZIONI: dict[str, Definizione] = {d.chiave: d for d in _DEFINIZIONI}
if len(DEFINIZIONI) != len(_DEFINIZIONI):  # invariante dell'import
    raise RuntimeError("chiavi duplicate nelle definizioni dei parametri")
CH_MARGINE_MIN = "travel_buffer_min_minutes"
CH_MARGINE_MAX = "travel_buffer_max_minutes"


# --- Modelli di ingresso e uscita -----------------------------------------------------------------


class ImpostaParametro(BaseModel):
    """Corpo di `PUT`: il solo valore (tipo e limiti si validano contro la definizione della chiave)."""

    model_config = ConfigDict(extra="forbid")

    value: StrictBool | StrictInt | Annotated[StrictStr, StringConstraints(max_length=16)]
    # W-CFG-004: conferma esplicita per un valore ammesso ma fuori dall'intervallo consigliato (provvisorio)
    confirm_outside_recommended: StrictBool = False


class DefinizionePubblica(BaseModel):
    key: str
    datatype: Tipo
    unit: str | None
    minimum: int | str | None
    maximum: int | str | None
    recommended_minimum: int | str | None  # W-CFG-004: provvisorio (TBD-18); None per i booleani
    recommended_maximum: int | str | None
    initial_value: bool | int | str
    definition_version: int
    provisional: bool  # TBD-18: i valori iniziali e i limiti sono provvisori finche non confermati


class RevisionePubblica(BaseModel):
    revision_no: int
    value: bool | int | str | None  # None = reset all'ereditato (solo sede)
    reset_to_inherited: bool
    created_at: datetime
    actor_account_id: uuid.UUID


class ParametroAzienda(BaseModel):
    definition: DefinizionePubblica
    value: bool | int | str
    origin: Literal["initial", "company"]
    revision_no: int  # 0 = nessuna revisione aziendale (vale il valore iniziale)
    outside_recommended: bool  # W-CFG-004: il valore corrente e fuori dal consigliato (confermato)
    history: list[RevisionePubblica]


class ElencoParametriAzienda(BaseModel):
    items: list[ParametroAzienda]


class ParametroSede(BaseModel):
    definition: DefinizionePubblica
    value: bool | int | str
    origin: Origine
    inherited_value: bool | int | str  # il valore dopo un reset (aziendale o iniziale)
    inherited_origin: Literal["initial", "company"]
    inherited_revision_no: int
    site_revision_no: int  # 0 = nessuna revisione di sede
    outside_recommended: bool  # W-CFG-004: il valore efficace e fuori dal consigliato (confermato)
    history: list[RevisionePubblica]  # revisioni recenti della sola sede


class ElencoParametriSede(BaseModel):
    items: list[ParametroSede]


def definizione_pubblica(d: Definizione) -> DefinizionePubblica:
    return DefinizionePubblica(
        key=d.chiave,
        datatype=d.tipo,
        unit=d.unita,
        minimum=d.minimo,
        maximum=d.massimo,
        recommended_minimum=d.consigliato_minimo,
        recommended_maximum=d.consigliato_massimo,
        initial_value=d.iniziale,
        definition_version=d.versione,
        provisional=True,
    )


@dataclass(frozen=True)
class Riga:
    """Revisione di un parametro letta dal database."""

    id: uuid.UUID
    chiave: str
    sede: uuid.UUID | None
    numero: int
    valore: Valore | None
    reset: bool
    creata: datetime
    attore: uuid.UUID

    def pubblica(self) -> RevisionePubblica:
        return RevisionePubblica(
            revision_no=self.numero,
            value=self.valore,
            reset_to_inherited=self.reset,
            created_at=self.creata,
            actor_account_id=self.attore,
        )


Correnti = dict[tuple[str, uuid.UUID | None], Riga]  # ultima revisione per (chiave, sede o None)


def valore_aziendale(correnti: Correnti, d: Definizione) -> tuple[Valore, Literal["initial", "company"]]:
    riga = correnti.get((d.chiave, None))
    if riga is None or riga.valore is None:
        return d.iniziale, "initial"
    return riga.valore, "company"


def valore_efficace(correnti: Correnti, d: Definizione, sede: uuid.UUID | None) -> tuple[Valore, Origine]:
    riga = correnti.get((d.chiave, sede)) if sede is not None else None
    if riga is not None and not riga.reset and riga.valore is not None:
        return riga.valore, "site"
    return valore_aziendale(correnti, d)


def verifica_margine(correnti: Correnti, sede: uuid.UUID | None = None) -> None:
    """Il massimo efficace non e mai sotto il minimo efficace. Scrittura aziendale (`sede` None): valore
    aziendale (sedi senza override) e ogni sede con almeno un override. Scrittura di sede: solo quella sede
    e il valore aziendale (le altre sedi non cambiano). `ValueError(MARGINE_INCOERENTE)` se non regge."""
    dmin, dmax = DEFINIZIONI[CH_MARGINE_MIN], DEFINIZIONI[CH_MARGINE_MAX]
    sedi: set[uuid.UUID | None] = (
        {None} | {s for (k, s) in correnti if s is not None} if sede is None else {None, sede}
    )
    for sede in sedi:
        minimo, _ = valore_efficace(correnti, dmin, sede)
        massimo, _ = valore_efficace(correnti, dmax, sede)
        if int(str(massimo)) < int(str(minimo)):
            raise ValueError(MARGINE_INCOERENTE)


def con_scrittura(
    correnti: Correnti,
    chiave: str,
    sede: uuid.UUID | None,
    valore: Valore | None,
    reset: bool,
    nuovo_numero: int,
) -> Correnti:
    """Lo stato risultante se si scrivesse questa revisione (per la coerenza, prima di scrivere)."""
    ipotetica = Riga(
        uuid.UUID(int=0), chiave, sede, nuovo_numero, valore, reset, datetime.min, uuid.UUID(int=0)
    )
    return {**correnti, (chiave, sede): ipotetica}


# --- Accesso ai dati ----------------------------------------------------------------------------------

_BLOCCA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")


async def blocca_azienda(conn: AsyncConnection, tenant: uuid.UUID) -> None:
    """Lock consultivo per azienda, fino a fine transazione: serializza le scritture dei parametri e la
    creazione di sedi (chi copre tutte le sedi e chi non le copre piu). Riprendibile nella stessa
    transazione."""
    await conn.execute(_BLOCCA, {"chiave": f"parametri:{tenant}"})


_COLONNE = "id, parameter_key, site_id, revision_no, value, reset_to_inherited, created_at, actor_account_id"
_CORRENTI = text(
    f"SELECT DISTINCT ON (parameter_key, site_id) {_COLONNE} FROM parameter_revision "  # noqa: S608
    "WHERE tenant_id = :t ORDER BY parameter_key, site_id, revision_no DESC"
)
_STORICO = text(
    f"SELECT {_COLONNE} FROM (SELECT {_COLONNE}, "  # noqa: S608
    "row_number() OVER (PARTITION BY parameter_key ORDER BY revision_no DESC) AS rn "
    "FROM parameter_revision WHERE tenant_id = :t AND site_id IS NOT DISTINCT FROM CAST(:s AS uuid)) x "
    "WHERE rn <= :n ORDER BY parameter_key, revision_no DESC"
)
_INSERISCI = text(
    "INSERT INTO parameter_revision (tenant_id, site_id, parameter_key, definition_version, value, "
    "reset_to_inherited, revision_no, actor_account_id) "
    "VALUES (:t, CAST(:s AS uuid), :k, :dv, CAST(:v AS jsonb), :reset, :n, :actor) RETURNING id"
)


def _riga(r: Any) -> Riga:
    return Riga(r[0], str(r[1]), r[2], int(r[3]), r[4], bool(r[5]), r[6], r[7])


async def _correnti(conn: AsyncConnection, tenant: uuid.UUID) -> Correnti:
    righe = [_riga(r) for r in await conn.execute(_CORRENTI, {"t": tenant})]
    return {(r.chiave, r.sede): r for r in righe if r.chiave in DEFINIZIONI}


async def valore_di_sede(conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, chiave: str) -> Valore:
    """Valore EFFICACE di un parametro per una sede (override di sede, altrimenti aziendale, altrimenti
    iniziale DEC-63), letto nella transazione del chiamante (W-VEH-007: preparazione del mezzo)."""
    return (await valori_di_sede(conn, tenant, sede, (chiave,)))[chiave]


async def valori_di_sede(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID, chiavi: Iterable[str]
) -> dict[str, Valore]:
    """Come `valore_di_sede`, per piu parametri con una lettura sola."""
    correnti = await _correnti(conn, tenant)
    return {k: valore_efficace(correnti, DEFINIZIONI[k], sede)[0] for k in chiavi}


async def _storico(
    conn: AsyncConnection, tenant: uuid.UUID, sede: uuid.UUID | None
) -> dict[str, list[RevisionePubblica]]:
    esito: dict[str, list[RevisionePubblica]] = {}
    for r in await conn.execute(_STORICO, {"t": tenant, "s": sede, "n": STORICO_RECENTE}):
        riga = _riga(r)
        if riga.chiave in DEFINIZIONI:
            esito.setdefault(riga.chiave, []).append(riga.pubblica())
    return esito


def _vista_azienda(correnti: Correnti, storico: dict[str, list[RevisionePubblica]]) -> list[ParametroAzienda]:
    voci = []
    for d in DEFINIZIONI.values():
        valore, origine = valore_aziendale(correnti, d)
        riga = correnti.get((d.chiave, None))
        voci.append(
            ParametroAzienda(
                definition=definizione_pubblica(d),
                value=valore,
                origin=origine,
                revision_no=0 if riga is None else riga.numero,
                outside_recommended=d.fuori_consigliato(valore),
                history=storico.get(d.chiave, []),
            )
        )
    return voci


def _vista_sede(
    correnti: Correnti, storico: dict[str, list[RevisionePubblica]], sede: uuid.UUID
) -> list[ParametroSede]:
    voci = []
    for d in DEFINIZIONI.values():
        valore, origine = valore_efficace(correnti, d, sede)
        ereditato, origine_ereditata = valore_aziendale(correnti, d)
        riga_azienda = correnti.get((d.chiave, None))
        riga_sede = correnti.get((d.chiave, sede))
        voci.append(
            ParametroSede(
                definition=definizione_pubblica(d),
                value=valore,
                origin=origine,
                inherited_value=ereditato,
                inherited_origin=origine_ereditata,
                inherited_revision_no=0 if riga_azienda is None else riga_azienda.numero,
                site_revision_no=0 if riga_sede is None else riga_sede.numero,
                outside_recommended=d.fuori_consigliato(valore),
                history=storico.get(d.chiave, []),
            )
        )
    return voci


class ServizioParametri:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    @asynccontextmanager
    async def scrittura(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        """Transazione di una scrittura di sede: audit di ogni negazione dopo il rollback e contesto RLS
        dell'identita. Il gestore RILEGGE la sede con `sedi.verifica_in` su questa connessione prima di
        scrivere (TOCTOU, W-HUB-016)."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    async def _attore(self, conn: AsyncConnection, sessione: Sessione) -> identita.Attore:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        return attore

    @staticmethod
    def _azienda_consentita(attore: identita.Attore, chiave_permesso: str) -> None:
        """D9 c): solo la Direzione, con la chiave consentita su TUTTE le sedi dell'azienda (non solo le sue).
        L'Amministrativo (anche con delega, che e per sede) e l'Operatore: 403 con motivo fisso."""
        if attore.ruolo != identita.DIREZIONE:
            raise account.NonConsentito("ruolo_non_consentito", None, None, chiave_permesso)
        tutte = attore.sedi_azienda
        if not tutte or not all(permessi.consentito(attore, chiave_permesso, s) for s in tutte):
            raise account.NonConsentito("permesso_negato", None, None, chiave_permesso)

    @staticmethod
    def _sede_consentita(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_PARAMETRI, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_PARAMETRI)

    @staticmethod
    def _definizione(chiave: str, sede: uuid.UUID | None = None) -> Definizione:
        d = DEFINIZIONI.get(chiave)
        if d is None:  # chiave ignota: 404 uniforme, la chiave ricevuta non si riflette ne si registra
            raise account.NonTrovato("parametro_non_disponibile", None, {sede} if sede else None)
        return d

    @staticmethod
    def _conferma(d: Definizione, valore: Valore, confermato: bool, sede: uuid.UUID | None) -> None:
        """Valore ammesso ma fuori dal consigliato: serve la conferma esplicita, imposta dal server."""
        if d.fuori_consigliato(valore) and not confermato:
            raise account.RichiestaNonValida(
                CONFERMA_RICHIESTA,
                None,
                {sede} if sede else None,
                CH_PARAMETRI,
                campo="confirm_outside_recommended",
            )

    @staticmethod
    def _valida(d: Definizione, valore: object, sede: uuid.UUID | None) -> Valore:
        try:
            return d.valida(valore)
        except ValueError as exc:
            raise account.RichiestaNonValida(
                str(exc), None, {sede} if sede else None, CH_PARAMETRI, campo="value"
            ) from None

    # -- letture ------------------------------------------------------------------------------------

    async def elenco_azienda(self, sessione: Sessione) -> ElencoParametriAzienda:
        """`GET T/parameters`: la Direzione con la chiave consentita su almeno una sede."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO_AZIENDA),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if attore.ruolo != identita.DIREZIONE:
                raise account.NonConsentito("ruolo_non_consentito", None, None, CH_PARAMETRI)
            if not permessi.sedi_abilitate(attore, CH_PARAMETRI):
                raise account.NonConsentito("permesso_negato", None, None, CH_PARAMETRI)
            correnti = await _correnti(conn, attore.tenant_id)
            storico = await _storico(conn, attore.tenant_id, None)
        return ElencoParametriAzienda(items=_vista_azienda(correnti, storico))

    async def elenco_sede(self, sessione: Sessione, sede: uuid.UUID) -> ElencoParametriSede:
        """`GET S/parameters`: dopo la guardia di sede; D o A con la delega di configurazione sulla sede."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO_SEDE),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            if attore.ruolo not in (identita.DIREZIONE, identita.AMMINISTRATIVO):
                raise account.NonConsentito("ruolo_non_consentito", None, {sede}, CH_PARAMETRI)
            if sede not in attore.site_ids:
                raise account.NonTrovato("sede_non_disponibile")
            self._sede_consentita(attore, sede)
            correnti = await _correnti(conn, attore.tenant_id)
            storico = await _storico(conn, attore.tenant_id, sede)
        return ElencoParametriSede(items=_vista_sede(correnti, storico, sede))

    # -- scritture ----------------------------------------------------------------------------------

    async def _scrivi(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        d: Definizione,
        sede: uuid.UUID | None,
        valore: Valore | None,
        reset: bool,
        versione: int,
        azione: str,
    ) -> Correnti:
        """Passi comuni (lock, versione, coerenza, scrittura, audit) NELLA transazione del chiamante."""
        await blocca_azienda(conn, attore.tenant_id)
        correnti = await _correnti(conn, attore.tenant_id)
        sedi = {sede} if sede else set()
        attuale = correnti.get((d.chiave, sede))
        numero = 0 if attuale is None else attuale.numero
        if numero != versione:
            raise account.VersioneDiversa("versione_diversa", None, sedi, CH_PARAMETRI)
        if reset and (attuale is None or attuale.reset):
            raise account.ConflittoRisorsa("nessun_override", None, sedi, CH_PARAMETRI)
        risultante = con_scrittura(correnti, d.chiave, sede, valore, reset, numero + 1)
        if d.chiave in (CH_MARGINE_MIN, CH_MARGINE_MAX):
            try:
                verifica_margine(risultante, sede)
            except ValueError as exc:
                raise account.RichiestaNonValida(str(exc), None, sedi, CH_PARAMETRI, campo="value") from None
        try:
            nuovo = (
                await conn.execute(
                    _INSERISCI,
                    {
                        "t": attore.tenant_id,
                        "s": sede,
                        "k": d.chiave,
                        "dv": d.versione,
                        "v": None if valore is None else json.dumps(valore),
                        "reset": reset,
                        "n": numero + 1,
                        "actor": attore.account_id,
                    },
                )
            ).scalar_one()
        except IntegrityError as exc:
            stato = getattr(exc.orig, "sqlstate", None)
            if stato == "23505":  # un'altra scrittura ha preso la stessa revisione: la versione e cambiata
                raise account.VersioneDiversa("versione_diversa", None, sedi, CH_PARAMETRI) from exc
            if stato == "23514":
                raise account.TransizioneNonValida("stato_cambiato", None, sedi, CH_PARAMETRI) from exc
            raise
        evento = account.evento_audit(
            attore,
            azione,
            "consentito",
            nuovo,
            sedi,
            oggetto=CH_PARAMETRI,
            tipo="parameter_revision",
        )
        if evento is not None:
            await self.registro.registra(evento, conn)
        return risultante

    async def imposta_azienda(
        self, sessione: Sessione, chiave: str, valore: object, versione: int, conferma: bool = False
    ) -> ParametroAzienda:
        """`PUT T/parameters/{key}`: solo la Direzione con la chiave su tutte le sedi (D9 c)."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_IMPOSTA_AZIENDA),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            await blocca_azienda(conn, sessione.tenant_id)  # prima di leggere le sedi: la copertura e attuale
            attore = await self._attore(conn, sessione)
            self._azienda_consentita(attore, CH_PARAMETRI)
            d = self._definizione(chiave)
            ok = self._valida(d, valore, None)
            self._conferma(d, ok, conferma, None)
            correnti = await self._scrivi(conn, attore, d, None, ok, False, versione, A_IMPOSTA_AZIENDA)
            storico = await _storico(conn, attore.tenant_id, None)
        return next(v for v in _vista_azienda(correnti, storico) if v.definition.key == chiave)

    async def imposta_sede(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        chiave: str,
        valore: object,
        versione: int,
        conferma: bool = False,
    ) -> ParametroSede:
        """`PUT S/parameters/{key}`. `attore` e quello riletto da `sedi.verifica_in` su QUESTA connessione."""
        self._sede_consentita(attore, sede)
        d = self._definizione(chiave, sede)
        ok = self._valida(d, valore, sede)
        self._conferma(d, ok, conferma, sede)
        correnti = await self._scrivi(conn, attore, d, sede, ok, False, versione, A_IMPOSTA_SEDE)
        storico = await _storico(conn, attore.tenant_id, sede)
        return next(v for v in _vista_sede(correnti, storico, sede) if v.definition.key == chiave)

    async def reset_sede(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, chiave: str, versione: int
    ) -> ParametroSede:
        """`DELETE S/parameters/{key}`: la sede torna al valore ereditato (lo storico resta)."""
        self._sede_consentita(attore, sede)
        d = self._definizione(chiave, sede)
        correnti = await self._scrivi(conn, attore, d, sede, None, True, versione, A_RESET_SEDE)
        storico = await _storico(conn, attore.tenant_id, sede)
        return next(v for v in _vista_sede(correnti, storico, sede) if v.definition.key == chiave)
