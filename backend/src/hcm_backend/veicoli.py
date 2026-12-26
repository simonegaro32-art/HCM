"""Anagrafica e calendario dei veicoli (W-VEH-002; REQ-VEH-002, CA-VEH-002-01, TV-VEH-002, BR-VEH-001;
HCM-08 r.122-124).

HCM-07 §8 (`vehicle`, `vehicle_unavailability`), migrazione 0033; PER-031 `operativo.risorse.gestire`
(D `A*`, A `S`, O `-`). Scelta D7 del titolare (scheda del 2026-12-12): targa FACOLTATIVA, se presente
normalizzata e unica nell'azienda; motivi di indisponibilita provvisori manutenzione, guasto, preparazione,
altro (DoR M05 §4.2, da confermare in blocco).

Rotte `S` (`/tenants/{t}/sites/{s}/vehicles...`): passano dalla guardia di sede (ambito 404 uniforme,
contesto 409, Operatore 403) e il gestore RILEGGE ambito e contesto nella PROPRIA transazione
(`sedi.verifica_in`).

Regole:
- Un veicolo appartiene alla sede con cui nasce, per sempre (HCM-07:140, «sede non intercambiabile»): la
  vede e la gestisce SOLO quella sede. Un veicolo di un'altra sede o di un'altra azienda e per l'attore come
  uno inesistente: 404 uniforme (`veicolo_non_disponibile`).
- Permesso: `operativo.risorse.gestire` sulla sede del percorso (deny per sede compresi) per ogni rotta, in
  lettura e in scrittura.
- CODICE: obbligatorio, scelto dall'azienda, unico per azienda senza distinzione di maiuscole, IMMUTABILE.
  TARGA: facoltativa; se presente normalizzata (maiuscole, senza spazi, trattini e punti; 2-10 lettere o
  cifre) e unica per azienda; correggibile o rimovibile (`null`) con `PATCH`. Duplicati: 409 con un codice
  fisso, mai il valore in risposta.
- Stato `attivo` o `non_attivo`: un veicolo non attivo non e mai disponibile (non cancella nulla).
- Indisponibilita (UI-RES-07): periodo `[inizio, fine)` con motivo dall'elenco chiuso; la fine e facoltativa
  (guasto senza fine nota). L'inizio nel passato parte da adesso (nessuna indisponibilita retroattiva, come
  il trasferimento diretto). Si registra SUBITO, senza `If-Match` e qualunque cosa sia gia pianificata
  (HCM-09 UI-RES-07: il fatto reale non si blocca; impatti e scenari sulle visite: M06, W-VEH-008).
  `POST .../unavailability/{uid}/end`: prima dell'inizio ANNULLA (o accorcia se si indica una fine dopo
  l'inizio), dopo l'inizio chiude in anticipo (adesso o alla fine indicata, mai nel passato).
- Guasto con mezzo IMMOBILIZZATO (W-VEH-005, DEC-137): vale da adesso; se il mezzo era in giro si dice quando la squadra
  torna in sede, e fino ad allora la squadra risulta assente (`recupero_mezzo`). Le visite rimaste diventano non fattibili,
  e gli scenari non riusano ne il mezzo ne la squadra prima del rientro.
- Disponibilita (CA-VEH-002-01): `disponibile` e l'ORACOLO puro (attivo e nessuna indisponibilita non
  annullata che si sovrapponga all'intervallo); `GET S/vehicles?from=&to=&available=` ne applica la stessa
  regola IN SQL. L'assegnazione automatica ai turni e alle visite (W-VEH-001) usera lo stesso predicato.
- Scritture dell'anagrafica: `If-Match` = `version` del veicolo (diversa 412, assente 428); riga bloccata con
  `FOR UPDATE`; nessuna modifica effettiva = nessuna scrittura, nessun evento, nessun incremento di versione.

Dati: codice e targa compaiono SOLO nelle risposte della rotta e nella tabella `vehicle`. Mai in audit (codici
fissi, UUID, chiave di permesso), `vehicle_event` (codici e UUID), log, outbox o messaggi d'errore.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import re
import uuid
from collections.abc import AsyncIterator, Iterable
from contextlib import asynccontextmanager
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, permessi, sedi
from hcm_backend.cataloghi import CODICE
from hcm_backend.orari_reali import RIENTRO_GIRO
from hcm_backend.realtime import Sessione

CH_RISORSE = "operativo.risorse.gestire"  # PER-031 (D `A*`, A `S`, O `-`)
A_ELENCO = "veicoli.elenco"
A_DETTAGLIO = "veicoli.dettaglio"
A_CREA = "veicoli.crea"
A_MODIFICA = "veicoli.modifica"
A_INDISPONIBILITA_ELENCO = "veicoli.indisponibilita_elenco"
A_INDISPONIBILITA_CREA = "veicoli.indisponibilita_crea"
A_INDISPONIBILITA_TERMINA = "veicoli.indisponibilita_termina"
TIPO = "vehicle"

M_NON_TROVATO = "veicolo_non_disponibile"
M_CODICE_ESISTENTE = "codice_veicolo_esistente"
M_TARGA_ESISTENTE = "targa_esistente"
M_INDISPONIBILITA = "indisponibilita_non_disponibile"
M_PERIODO = "periodo_non_valido"
M_FINESTRA = "finestra_non_valida"
M_RIENTRO_SQUADRA = "rientro_squadra_non_valido"
M_STATO = "stato_cambiato"
INIZIO_DA_ADESSO = "inizio_da_adesso"  # motivo di audit: inizio passato, l'indisponibilita parte da adesso

LIMITE_PAGINA = 100
EVENTI_MASSIMI = 200
FINESTRA_MASSIMA = timedelta(days=62)  # calendario: al piu due mesi per richiesta (limite di sanita)
FINESTRA_PREDEFINITA = (
    timedelta(days=30),
    timedelta(days=90),
)  # elenco delle indisponibilita: -30 / +90 giorni
TARGA = re.compile(r"^[A-Z0-9]{2,10}$")
_SEPARATORI = re.compile(r"[\s.\-]+")
Stato = Literal["attivo", "non_attivo"]
# Elenco CHIUSO e PROVVISORIO dei motivi (D7, stile API-TBD-01): da CONFERMARE dal titolare. Nessun testo
# libero; lo impone anche il CHECK della migrazione 0033.
Motivo = Literal["manutenzione", "guasto", "preparazione", "altro"]
StatoIndisponibilita = Literal["programmata", "in_corso", "conclusa", "annullata"]
AzioneEvento = Literal[
    "creato",
    "targa_modificata",
    "stato_cambiato",
    "indisponibilita_registrata",
    "indisponibilita_terminata",
    "indisponibilita_annullata",
    "rientro_registrato",  # W-VEH-007 (0034): con il blocco di preparazione, se c'e
]


class CodiceEsistente(account.ConflittoRisorsa):
    voce = (M_CODICE_ESISTENTE, "Codice del veicolo gia in uso")


class TargaEsistente(account.ConflittoRisorsa):
    voce = (M_TARGA_ESISTENTE, "Targa gia registrata")


def normalizza_targa(valore: str) -> str:
    """Maiuscole, senza spazi, punti e trattini. Solleva ValueError se il risultato non e una targa ammessa
    (2-10 lettere o cifre): il messaggio non contiene mai il valore ricevuto."""
    targa = _SEPARATORI.sub("", valore).upper()
    if not TARGA.fullmatch(targa):
        raise ValueError("targa non valida")
    return targa


# --- Oracolo della disponibilita (CA-VEH-002-01, BR-VEH-001) -------------------------------------------


def disponibile(
    stato: str, blocchi: Iterable[tuple[datetime, datetime | None]], inizio: datetime, fine: datetime
) -> bool:
    """Vero se il veicolo e attivo e nessun blocco NON ANNULLATO `[da, a)` (a None = senza fine) si
    sovrappone all'intervallo semiaperto `[inizio, fine)`. I blocchi annullati non vanno passati."""
    if not inizio < fine:
        raise ValueError("intervallo vuoto")
    if stato != "attivo":
        return False
    return all(not (da < fine and (a is None or inizio < a)) for da, a in blocchi)


# --- Modelli di ingresso -----------------------------------------------------------------------------


class CreaVeicolo(BaseModel):
    """Corpo di `POST S/vehicles`: la sede e quella del percorso (immutabile)."""

    model_config = ConfigDict(extra="forbid")

    code: str = Field(min_length=1, max_length=32, pattern=CODICE)
    plate: str | None = Field(default=None, min_length=2, max_length=20)

    @field_validator("plate")
    @classmethod
    def _targa(cls, v: str | None) -> str | None:
        return None if v is None else normalizza_targa(v)


class ModificaVeicolo(BaseModel):
    """Corpo di `PATCH S/vehicles/{id}`: targa (`null` la toglie) e/o stato. Codice e sede non cambiano
    (campo ignoto: 422)."""

    model_config = ConfigDict(extra="forbid")

    plate: str | None = Field(default=None, min_length=2, max_length=20)
    status: Stato | None = None

    @field_validator("plate")
    @classmethod
    def _targa(cls, v: str | None) -> str | None:
        return None if v is None else normalizza_targa(v)

    @model_validator(mode="after")
    def _almeno_uno(self) -> ModificaVeicolo:
        if "plate" not in self.model_fields_set and self.status is None:
            raise ValueError("nessun campo da modificare")
        return self


class NuovaIndisponibilita(BaseModel):
    """Corpo di `POST S/vehicles/{id}/unavailability`. `starts_at` assente o passato = da adesso; `ends_at`
    assente = senza fine nota (si chiude poi con `end`)."""

    model_config = ConfigDict(extra="forbid")

    reason_code: Motivo
    starts_at: AwareDatetime | None = None
    ends_at: AwareDatetime | None = None
    immobilized: bool = Field(
        default=False, description="Il mezzo guasto e fermo sul posto: non torna in sede da solo"
    )
    crew_return_at: AwareDatetime | None = Field(
        default=None,
        description="Quando la squadra sara di nuovo in sede. Obbligatorio se il mezzo immobilizzato era in giro",
    )

    @model_validator(mode="after")
    def _ordine(self) -> NuovaIndisponibilita:
        if self.starts_at is not None and self.ends_at is not None and not self.starts_at < self.ends_at:
            raise ValueError("inizio dopo la fine")
        if self.immobilized and self.reason_code != "guasto":
            raise ValueError("solo un mezzo guasto puo essere immobilizzato")
        if self.crew_return_at is not None and not self.immobilized:
            raise ValueError("il rientro della squadra riguarda solo un mezzo immobilizzato")
        return self


class FineIndisponibilita(BaseModel):
    """Corpo (facoltativo) di `POST S/vehicles/{id}/unavailability/{uid}/end`: `ends_at` assente = adesso."""

    model_config = ConfigDict(extra="forbid")

    ends_at: AwareDatetime | None = None


# --- Modelli di uscita -------------------------------------------------------------------------------


class Indisponibilita(BaseModel):
    id: uuid.UUID
    vehicle_id: uuid.UUID
    reason_code: Motivo
    source: Literal["manuale", "rientro"]  # `rientro`: preparazione nata col rientro (W-VEH-007)
    starts_at: datetime
    ends_at: datetime | None
    state: StatoIndisponibilita
    ended_early: bool
    immobilized: bool = Field(description="Mezzo guasto fermo sul posto (W-VEH-005)")
    crew_return_at: datetime | None
    created_by: uuid.UUID
    created_at: datetime


class VeicoloPubblico(BaseModel):
    id: uuid.UUID
    code: str
    plate: str | None
    site_id: uuid.UUID
    status: Stato
    version: int
    available_now: bool
    # solo con una finestra (`from`/`to`): disponibilita nell'intera finestra e blocchi che la toccano
    available: bool | None = None
    unavailability: list[Indisponibilita] = []


class EventoVeicolo(BaseModel):
    """Solo codici e UUID: nessun codice o targa del veicolo."""

    action: AzioneEvento
    actor_account_id: uuid.UUID
    created_at: datetime
    status_after: Stato | None = None
    unavailability_id: uuid.UUID | None = None


class VeicoloDettaglio(VeicoloPubblico):
    """Dettaglio: `unavailability` = blocchi in corso o futuri (non annullati), piu gli eventi."""

    events: list[EventoVeicolo]


class ElencoVeicoli(BaseModel):
    items: list[VeicoloPubblico]
    next_cursor: uuid.UUID | None
    as_of: datetime


class ElencoIndisponibilita(BaseModel):
    items: list[Indisponibilita]
    window_from: datetime
    window_to: datetime


# --- Accesso ai dati ---------------------------------------------------------------------------------

_COLONNE = "v.id, v.code, v.plate_normalized, v.site_id, v.status, v.version"
# blocco attivo che contiene l'istante :ora (adesso)
_BLOCCATO_ORA = (
    "EXISTS (SELECT 1 FROM vehicle_unavailability u WHERE u.tenant_id = v.tenant_id AND u.vehicle_id = v.id "
    "AND u.cancelled_at IS NULL AND u.period @> CAST(:ora AS timestamptz))"
)
_PER_ID = text(
    f"SELECT {_COLONNE}, {_BLOCCATO_ORA} FROM vehicle v "  # noqa: S608
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = :i"
)
_PER_ID_BLOCCO = text(
    f"SELECT {_COLONNE}, false FROM vehicle v "  # noqa: S608
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = :i FOR UPDATE OF v"
)
# Disponibilita nella finestra [:da, :a): STESSA regola di `disponibile` (attivo e nessun blocco non annullato
# sovrapposto). Senza finestra la colonna e NULL.
_DISPONIBILE_FINESTRA = (
    "CASE WHEN CAST(:da AS timestamptz) IS NULL THEN NULL ELSE (v.status = 'attivo' AND NOT EXISTS ("
    "SELECT 1 FROM vehicle_unavailability w WHERE w.tenant_id = v.tenant_id AND w.vehicle_id = v.id "
    "AND w.cancelled_at IS NULL "
    "AND w.period && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)'))) END"
)
_ELENCO = text(
    f"SELECT * FROM (SELECT {_COLONNE}, {_BLOCCATO_ORA} AS bloccato, "  # noqa: S608
    f"{_DISPONIBILE_FINESTRA} AS disponibile FROM vehicle v "
    "WHERE v.tenant_id = :t AND v.site_id = :s "
    "AND (CAST(:stato AS text) IS NULL OR v.status = CAST(:stato AS text)) "
    "AND (CAST(:cursore AS uuid) IS NULL OR v.id > CAST(:cursore AS uuid))) x "
    "WHERE (CAST(:filtro AS boolean) IS NULL OR x.disponibile = CAST(:filtro AS boolean)) "
    "ORDER BY x.id LIMIT :limite"
)
_BLOCCHI_COLONNE = (
    "u.id, u.vehicle_id, u.reason_code, u.source, lower(u.period), upper(u.period), "
    "u.ended_early_at IS NOT NULL, u.cancelled_at IS NOT NULL, u.created_by, u.created_at, "
    "u.immobilized, u.crew_return_at"
)
_BLOCCHI_FINESTRA = text(
    f"SELECT {_BLOCCHI_COLONNE} FROM vehicle_unavailability u "  # noqa: S608
    "WHERE u.tenant_id = :t AND u.vehicle_id = ANY(CAST(:ids AS uuid[])) "
    "AND (CAST(:annullati AS boolean) OR u.cancelled_at IS NULL) "
    "AND u.period && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)') "
    "ORDER BY lower(u.period), u.id"
)
_BLOCCHI_FUTURI = text(
    f"SELECT {_BLOCCHI_COLONNE} FROM vehicle_unavailability u "  # noqa: S608
    "WHERE u.tenant_id = :t AND u.vehicle_id = :i AND u.cancelled_at IS NULL "
    "AND (upper_inf(u.period) OR upper(u.period) > CAST(:ora AS timestamptz)) "
    "ORDER BY lower(u.period), u.id LIMIT 200"
)
_BLOCCO_PER_ID = text(
    f"SELECT {_BLOCCHI_COLONNE} FROM vehicle_unavailability u "  # noqa: S608
    "WHERE u.tenant_id = :t AND u.vehicle_id = :v AND u.id = :i"
)
_BLOCCO_CREA = text(
    "INSERT INTO vehicle_unavailability (tenant_id, vehicle_id, period, reason_code, source, created_by, "
    "immobilized, crew_return_at) "
    "VALUES (:t, :v, tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)'), :motivo, "
    "'manuale', :by, :fermo_sul_posto, :rientro) RETURNING id"
)
# chi e in giro col mezzo in questo momento, anche se per un ritardo doveva essere gia rientrato
_SQUADRA_FUORI = text(
    "SELECT DISTINCT m.operator_id FROM vehicle_commitment c "  # noqa: S608 (frammento costante)
    "JOIN route_block b ON b.tenant_id = c.tenant_id AND b.id = c.route_block_id "
    "JOIN route_block_member m ON m.tenant_id = b.tenant_id AND m.route_block_id = b.id "
    "WHERE c.tenant_id = :t AND c.site_id = :s AND c.active AND c.vehicle_id = :v "
    f"AND b.planned_departure <= CAST(:ora AS timestamptz) AND {RIENTRO_GIRO} > CAST(:ora AS timestamptz) "
    "ORDER BY m.operator_id"
)
_BLOCCO_ANNULLA = text(
    "UPDATE vehicle_unavailability SET cancelled_at = :now, cancelled_by = :by "
    "WHERE tenant_id = :t AND id = :i"
)
_BLOCCO_ANTICIPA = text(
    "UPDATE vehicle_unavailability SET period = tstzrange(lower(period), CAST(:fine AS timestamptz), '[)'), "
    "ended_early_at = :now, ended_early_by = :by WHERE tenant_id = :t AND id = :i"
)
_CREA = text(
    "INSERT INTO vehicle (tenant_id, site_id, code, plate_normalized) VALUES (:t, :s, :code, :targa) "
    "RETURNING id"
)
_AGGIORNA = text(
    "UPDATE vehicle SET plate_normalized = :targa, status = :stato WHERE tenant_id = :t AND id = :i"
)
_EVENTO = text(
    "INSERT INTO vehicle_event (tenant_id, vehicle_id, action, actor_account_id, status_after, "
    "unavailability_id) VALUES (:t, :v, :azione, :a, :stato, :blocco)"
)
_EVENTI = text(
    "SELECT action, actor_account_id, created_at, status_after, unavailability_id FROM ("
    "SELECT * FROM vehicle_event WHERE tenant_id = :t AND vehicle_id = :v "
    "ORDER BY created_at DESC, id DESC LIMIT :n) e ORDER BY created_at, id"
)


def _stato_blocco(
    da: datetime, a: datetime | None, annullato: bool, adesso: datetime
) -> StatoIndisponibilita:
    if annullato:
        return "annullata"
    if adesso < da:
        return "programmata"
    if a is None or adesso < a:
        return "in_corso"
    return "conclusa"


def _blocco(riga: Any, adesso: datetime) -> Indisponibilita:
    return Indisponibilita(
        id=riga[0],
        vehicle_id=riga[1],
        reason_code=riga[2],
        source=riga[3],
        starts_at=riga[4],
        ends_at=riga[5],
        state=_stato_blocco(riga[4], riga[5], bool(riga[7]), adesso),
        ended_early=bool(riga[6]),
        created_by=riga[8],
        created_at=riga[9],
        immobilized=bool(riga[10]),
        crew_return_at=riga[11],
    )


def _veicolo(riga: Any, blocchi: list[Indisponibilita] | None = None) -> VeicoloPubblico:
    return VeicoloPubblico(
        id=riga[0],
        code=str(riga[1]),
        plate=None if riga[2] is None else str(riga[2]),
        site_id=riga[3],
        status=riga[4],
        version=int(riga[5]),
        available_now=riga[4] == "attivo" and not bool(riga[6]),
        available=None if len(riga) < 8 or riga[7] is None else bool(riga[7]),
        unavailability=blocchi or [],
    )


def _evento(riga: Any) -> EventoVeicolo:
    return EventoVeicolo(
        action=riga[0],
        actor_account_id=riga[1],
        created_at=riga[2],
        status_after=riga[3],
        unavailability_id=riga[4],
    )


def _vincolo(exc: IntegrityError) -> tuple[str | None, str]:
    sqlstate = getattr(exc.orig, "sqlstate", None)
    return sqlstate, str(getattr(getattr(exc.orig, "diag", None), "constraint_name", None) or "")


# --- Servizio ----------------------------------------------------------------------------------------


class ServizioVeicoli:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    @asynccontextmanager
    async def scrittura(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        """Transazione di una scrittura: audit di ogni negazione dopo il rollback e contesto RLS.
        Il gestore RILEGGE la sede con `sedi.verifica_in` su questa connessione prima di scrivere (TOCTOU)."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_RISORSE, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_RISORSE)

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        bersaglio: uuid.UUID,
        sede: uuid.UUID,
        motivo: str = "",
    ) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", bersaglio, [sede], motivo, oggetto=CH_RISORSE, tipo=TIPO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    @staticmethod
    async def _scrivi_evento(
        conn: AsyncConnection,
        attore: identita.Attore,
        veicolo: uuid.UUID,
        azione: AzioneEvento,
        *,
        stato: str | None = None,
        blocco: uuid.UUID | None = None,
    ) -> None:
        await conn.execute(
            _EVENTO,
            {
                "t": attore.tenant_id,
                "v": veicolo,
                "azione": azione,
                "a": attore.account_id,
                "stato": stato,
                "blocco": blocco,
            },
        )

    async def _riga(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        veicolo: uuid.UUID,
        blocca: bool,
    ) -> Any:
        riga = (
            await conn.execute(
                _PER_ID_BLOCCO if blocca else _PER_ID,
                {"t": attore.tenant_id, "s": sede, "i": veicolo, "ora": self.orologio()},
            )
        ).one_or_none()
        if riga is None:  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_NON_TROVATO, None, {sede}, CH_RISORSE)
        return riga

    async def _dettaglio(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, veicolo: uuid.UUID
    ) -> VeicoloDettaglio:
        adesso = self.orologio()
        riga = await self._riga(conn, attore, sede, veicolo, False)
        blocchi = [
            _blocco(b, adesso)
            for b in await conn.execute(_BLOCCHI_FUTURI, {"t": attore.tenant_id, "i": veicolo, "ora": adesso})
        ]
        eventi = (
            await conn.execute(_EVENTI, {"t": attore.tenant_id, "v": veicolo, "n": EVENTI_MASSIMI})
        ).all()
        base = _veicolo(riga, blocchi)
        return VeicoloDettaglio(**base.model_dump(), events=[_evento(e) for e in eventi])

    @staticmethod
    def _finestra(
        da: datetime | None, a: datetime | None, sede: uuid.UUID, obbligatoria: bool = False
    ) -> tuple[datetime, datetime] | None:
        """Finestra `[da, a)`: entrambi o nessuno, `da < a`, al piu `FINESTRA_MASSIMA`."""
        if da is None and a is None and not obbligatoria:
            return None
        if da is None or a is None or not da < a or a - da > FINESTRA_MASSIMA:
            raise account.RichiestaNonValida(M_FINESTRA, None, {sede}, CH_RISORSE, "to" if da else "from")
        return da, a

    # -- letture ---------------------------------------------------------------------------------

    async def elenco(
        self,
        sede: sedi.SedeAttiva,
        *,
        stato: str | None,
        da: datetime | None,
        a: datetime | None,
        disponibili: bool | None,
        cursore: uuid.UUID | None,
        limite: int,
    ) -> ElencoVeicoli:
        """`GET S/vehicles`: veicoli della sede. Con la finestra `from`/`to` ogni veicolo riporta la
        disponibilita nell'intera finestra e i blocchi (non annullati) che la toccano: e il calendario della
        sede (UI-RES-06). `available` filtra per disponibilita e richiede la finestra."""
        limite = max(1, min(limite, LIMITE_PAGINA))
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            finestra = self._finestra(da, a, sede.site_id, obbligatoria=disponibili is not None)
            adesso = self.orologio()
            raccolte = (
                await conn.execute(
                    _ELENCO,
                    {
                        "t": attore.tenant_id,
                        "s": sede.site_id,
                        "ora": adesso,
                        "stato": stato,
                        "da": None if finestra is None else finestra[0],
                        "a": None if finestra is None else finestra[1],
                        "filtro": disponibili,
                        "cursore": cursore,
                        "limite": limite + 1,
                    },
                )
            ).all()
            pagina = raccolte[:limite]
            blocchi: dict[uuid.UUID, list[Indisponibilita]] = {}
            if finestra is not None and pagina:
                for b in await conn.execute(
                    _BLOCCHI_FINESTRA,
                    {
                        "t": attore.tenant_id,
                        "ids": [r[0] for r in pagina],
                        "annullati": False,
                        "da": finestra[0],
                        "a": finestra[1],
                    },
                ):
                    blocchi.setdefault(b[1], []).append(_blocco(b, adesso))
        return ElencoVeicoli(
            items=[_veicolo(r, blocchi.get(r[0])) for r in pagina],
            next_cursor=pagina[-1][0] if len(raccolte) > limite else None,
            as_of=adesso,
        )

    async def dettaglio(self, sede: sedi.SedeAttiva, veicolo: uuid.UUID) -> VeicoloDettaglio:
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_DETTAGLIO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            return await self._dettaglio(conn, attore, sede.site_id, veicolo)

    async def elenco_indisponibilita(
        self, sede: sedi.SedeAttiva, veicolo: uuid.UUID, da: datetime | None, a: datetime | None
    ) -> ElencoIndisponibilita:
        """`GET S/vehicles/{id}/unavailability`: blocchi che toccano la finestra (default da 30 giorni fa a 90
        giorni da adesso), ANCHE quelli annullati (storico), in ordine di inizio."""
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_INDISPONIBILITA_ELENCO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            adesso = self.orologio()
            if da is None and a is None:
                inizio, fine = adesso - FINESTRA_PREDEFINITA[0], adesso + FINESTRA_PREDEFINITA[1]
            elif (
                da is None
                or a is None
                or not da < a
                or a - da > FINESTRA_PREDEFINITA[0] + FINESTRA_PREDEFINITA[1]
            ):
                raise account.RichiestaNonValida(M_FINESTRA, None, {sede.site_id}, CH_RISORSE, "to")
            else:
                inizio, fine = da, a
            await self._riga(conn, attore, sede.site_id, veicolo, False)
            righe = await conn.execute(
                _BLOCCHI_FINESTRA,
                {"t": attore.tenant_id, "ids": [veicolo], "annullati": True, "da": inizio, "a": fine},
            )
            return ElencoIndisponibilita(
                items=[_blocco(b, adesso) for b in righe], window_from=inizio, window_to=fine
            )

    # -- scritture (nella transazione del chiamante, dopo `sedi.verifica_in`) ----------------------

    async def crea(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, dati: CreaVeicolo
    ) -> VeicoloDettaglio:
        """`POST S/vehicles`: veicolo attivo della sede del percorso."""
        self._consentito(attore, sede)
        try:
            async with conn.begin_nested():  # il 409 non deve lasciare la transazione in errore
                nuovo = (
                    await conn.execute(
                        _CREA, {"t": attore.tenant_id, "s": sede, "code": dati.code, "targa": dati.plate}
                    )
                ).scalar_one()
        except IntegrityError as exc:
            self._duplicato(exc, None, sede)
            raise
        await self._scrivi_evento(conn, attore, nuovo, "creato", stato="attivo")
        await self._audit(conn, attore, A_CREA, nuovo, sede)
        return await self._dettaglio(conn, attore, sede, nuovo)

    @staticmethod
    def _duplicato(exc: IntegrityError, veicolo: uuid.UUID | None, sede: uuid.UUID) -> None:
        """Codice o targa gia in uso nell'azienda: 409 con codice fisso, mai il valore."""
        sqlstate, vincolo = _vincolo(exc)
        if sqlstate == "23505" and vincolo == "vehicle_tenant_code_lower_key":
            raise CodiceEsistente(M_CODICE_ESISTENTE, veicolo, {sede}, CH_RISORSE) from exc
        if sqlstate == "23505" and vincolo == "vehicle_tenant_plate_key":
            raise TargaEsistente(M_TARGA_ESISTENTE, veicolo, {sede}, CH_RISORSE) from exc
        if sqlstate is not None and sqlstate.startswith("23"):  # altro vincolo violato nel frattempo: mai 500
            raise account.TransizioneNonValida(M_STATO, veicolo, {sede}, CH_RISORSE) from exc

    async def modifica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        veicolo: uuid.UUID,
        dati: ModificaVeicolo,
        versione: int,
    ) -> VeicoloDettaglio:
        """`PATCH S/vehicles/{id}`: targa (anche tolta) e/o stato. `If-Match` = versione."""
        self._consentito(attore, sede)
        attuale = await self._riga(conn, attore, sede, veicolo, True)
        if int(attuale[5]) != versione:
            raise account.VersioneDiversa("versione_diversa", veicolo, {sede}, CH_RISORSE)
        targa = dati.plate if "plate" in dati.model_fields_set else attuale[2]
        stato = attuale[4] if dati.status is None else dati.status
        cambia_targa, cambia_stato = targa != attuale[2], stato != attuale[4]
        if cambia_targa or cambia_stato:
            try:
                async with conn.begin_nested():
                    await conn.execute(
                        _AGGIORNA, {"t": attore.tenant_id, "i": veicolo, "targa": targa, "stato": stato}
                    )
            except IntegrityError as exc:
                self._duplicato(exc, veicolo, sede)
                raise
            if cambia_targa:
                await self._scrivi_evento(conn, attore, veicolo, "targa_modificata")
            if cambia_stato:
                await self._scrivi_evento(conn, attore, veicolo, "stato_cambiato", stato=stato)
            await self._audit(conn, attore, A_MODIFICA, veicolo, sede)
            if cambia_stato:
                await self._rivaluta(
                    conn,
                    attore,
                    sede,
                    "stato_veicolo",
                    veicolo,
                    veicolo,
                    self.orologio(),
                    None,
                    stato == "attivo",
                )
        return await self._dettaglio(conn, attore, sede, veicolo)

    async def _rivaluta(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        origine: str,
        riferimento: uuid.UUID,
        veicolo: uuid.UUID,
        da: datetime,
        a: datetime | None,
        ripristino: bool,
    ) -> None:
        """Fattibilita delle visite confermate che usano il mezzo (W-VIS-002, W-VEH-008), nella stessa
        transazione: nessuna visita si cancella e nessun mezzo si cambia da solo."""
        from hcm_backend import rivalutazione  # ciclo: rivalutazione usa questo modulo

        await rivalutazione.veicolo_cambiato(
            conn, attore, sede, origine, riferimento, self.orologio(), veicolo, da, a, ripristino
        )

    async def _squadra_ferma(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        veicolo: uuid.UUID,
        dati: NuovaIndisponibilita,
        inizio: datetime,
        adesso: datetime,
    ) -> list[uuid.UUID]:
        """W-VEH-005: chi e rimasto sulla strada con un mezzo immobilizzato. Un mezzo si
        immobilizza adesso, non in futuro; se era in giro serve sapere quando la squadra torna in sede."""
        if not dati.immobilized:
            return []
        if inizio > adesso:
            raise account.RichiestaNonValida(M_PERIODO, veicolo, {sede}, CH_RISORSE, "starts_at")
        if dati.crew_return_at is not None and dati.crew_return_at <= adesso:
            raise account.RichiestaNonValida(M_RIENTRO_SQUADRA, veicolo, {sede}, CH_RISORSE, "crew_return_at")
        valori = {"t": attore.tenant_id, "s": sede, "v": veicolo, "ora": adesso}
        squadra = list((await conn.execute(_SQUADRA_FUORI, valori)).scalars())
        # con la squadra fuori serve il rientro; se nessuno era in giro un rientro non avrebbe effetto: lo si dice
        if bool(squadra) != (dati.crew_return_at is not None):
            raise account.RichiestaNonValida(M_RIENTRO_SQUADRA, veicolo, {sede}, CH_RISORSE, "crew_return_at")
        return squadra

    async def _blocca_squadra(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, veicolo: uuid.UUID
    ) -> None:
        """Prima le persone e poi il mezzo, come ogni conferma: nell'ordine opposto si fermerebbero a vicenda."""
        from hcm_backend import assenze  # ciclo: come `rivalutazione`

        valori = {"t": attore.tenant_id, "s": sede, "v": veicolo, "ora": self.orologio()}
        squadra = list((await conn.execute(_SQUADRA_FUORI, valori)).scalars())
        if squadra:
            await assenze.blocca_operatori(conn, attore.tenant_id, squadra)

    async def crea_indisponibilita(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        veicolo: uuid.UUID,
        dati: NuovaIndisponibilita,
    ) -> Indisponibilita:
        """`POST S/vehicles/{id}/unavailability`: registra SUBITO il blocco (nessun `If-Match`: il fatto reale
        non aspetta). Inizio assente o passato = adesso; la fine, se c'e, deve essere futura."""
        self._consentito(attore, sede)
        adesso = self.orologio()
        if dati.immobilized:
            await self._blocca_squadra(conn, attore, sede, veicolo)
        await self._riga(conn, attore, sede, veicolo, True)  # serializza con le modifiche del veicolo
        inizio = adesso if dati.starts_at is None or dati.starts_at < adesso else dati.starts_at
        if dati.ends_at is not None and dati.ends_at <= inizio:
            raise account.RichiestaNonValida(M_PERIODO, veicolo, {sede}, CH_RISORSE, "ends_at")
        squadra = await self._squadra_ferma(conn, attore, sede, veicolo, dati, inizio, adesso)
        try:
            async with conn.begin_nested():
                nuovo = (
                    await conn.execute(
                        _BLOCCO_CREA,
                        {
                            "t": attore.tenant_id,
                            "v": veicolo,
                            "da": inizio,
                            "a": dati.ends_at,
                            "motivo": dati.reason_code,
                            "fermo_sul_posto": dati.immobilized,
                            "rientro": dati.crew_return_at,
                            "by": attore.account_id,
                        },
                    )
                ).scalar_one()
        except (
            IntegrityError
        ) as exc:  # periodo rifiutato dal trigger (orologi divergenti): conflitto di stato
            raise account.TransizioneNonValida(M_STATO, veicolo, {sede}) from exc
        await self._scrivi_evento(conn, attore, veicolo, "indisponibilita_registrata", blocco=nuovo)
        motivo = INIZIO_DA_ADESSO if dati.starts_at is not None and inizio > dati.starts_at else ""
        await self._audit(conn, attore, A_INDISPONIBILITA_CREA, veicolo, sede, motivo)
        await self._rivaluta(conn, attore, sede, "fermo_veicolo", nuovo, veicolo, inizio, dati.ends_at, False)
        if squadra and dati.crew_return_at is not None:
            from hcm_backend import assenze  # ciclo: come `rivalutazione`

            await assenze.registra_recupero(
                conn, attore, sede, squadra, veicolo, nuovo, inizio, dati.crew_return_at, adesso
            )
        riga = (await conn.execute(_BLOCCO_PER_ID, {"t": attore.tenant_id, "v": veicolo, "i": nuovo})).one()
        return _blocco(riga, adesso)

    async def termina_indisponibilita(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        veicolo: uuid.UUID,
        blocco: uuid.UUID,
        dati: FineIndisponibilita,
    ) -> Indisponibilita:
        """`POST S/vehicles/{id}/unavailability/{uid}/end`. Prima dell'inizio: ANNULLA (senza `ends_at`, o con
        una fine non dopo l'inizio) oppure accorcia (fine dopo l'inizio). Dopo l'inizio: chiude adesso o alla
        fine indicata (mai nel passato, sempre prima della fine attuale). Si puo ripetere finche il blocco non
        e concluso o annullato (allora 409)."""
        self._consentito(attore, sede)
        adesso = self.orologio()
        await self._riga(conn, attore, sede, veicolo, True)
        riga = (
            await conn.execute(_BLOCCO_PER_ID, {"t": attore.tenant_id, "v": veicolo, "i": blocco})
        ).one_or_none()
        if riga is None:
            raise account.NonTrovato(M_INDISPONIBILITA, None, {sede}, CH_RISORSE)
        da, a = riga[4], riga[5]
        if bool(riga[7]) or (a is not None and adesso >= a):  # annullato o concluso
            raise account.TransizioneNonValida("transizione_non_valida", veicolo, {sede}, CH_RISORSE)
        fine = dati.ends_at
        if fine is not None and (fine < adesso or (a is not None and fine >= a)):
            raise account.RichiestaNonValida(M_PERIODO, veicolo, {sede}, CH_RISORSE, "ends_at")
        annulla = adesso < da and (fine is None or fine <= da)
        parametri: dict[str, Any] = {
            "t": attore.tenant_id,
            "i": blocco,
            "now": adesso,
            "by": attore.account_id,
        }
        if not annulla:
            parametri["fine"] = max(fine or adesso, da + timedelta(microseconds=1))
        try:
            async with conn.begin_nested():
                await conn.execute(_BLOCCO_ANNULLA if annulla else _BLOCCO_ANTICIPA, parametri)
        except IntegrityError as exc:  # stato cambiato o orologi divergenti: mai un 500
            raise account.TransizioneNonValida(M_STATO, veicolo, {sede}, CH_RISORSE) from exc
        azione: AzioneEvento = "indisponibilita_annullata" if annulla else "indisponibilita_terminata"
        await self._scrivi_evento(conn, attore, veicolo, azione, blocco=blocco)
        await self._audit(conn, attore, A_INDISPONIBILITA_TERMINA, veicolo, sede)
        await self._rivaluta(conn, attore, sede, "fermo_veicolo", blocco, veicolo, da, a, True)
        dopo = (await conn.execute(_BLOCCO_PER_ID, {"t": attore.tenant_id, "v": veicolo, "i": blocco})).one()
        return _blocco(dopo, adesso)
