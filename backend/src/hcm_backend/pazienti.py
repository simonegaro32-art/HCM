"""Anagrafica minima del paziente e domicilio operativo (W-REQ-001, W-REQ-007, W-HUB-029; REQ-REQ-001,
REQ-REQ-007, REQ-HUB-029; CA-REQ-001-01, CA-REQ-007-01, CA-HUB-029-01; TV-REQ-001, TV-REQ-007, TV-HUB-029;
HCM-04 PER-021; HCM-07 §6 DAT-009 e migrazione 0044; HCM-08 API-010; DEC-88, DEC-89, DEC-90).

Rotte `S` (`/tenants/{t}/sites/{s}/patients...`, `.../addresses/geocode`): passano dalla guardia di sede
(ambito 404 uniforme, contesto 409, Operatore 403 PRIMA di leggere qualunque riga: l'Operatore non legge
l'anagrafica, vede solo i dati operativi della visita assegnata, ondata 3) e il gestore RILEGGE ambito e
contesto nella PROPRIA transazione (`sedi.verifica_in`).

Regole:
- Permesso: `operativo.paziente.anagrafica` (PER-021: D `A*`, A `S`, O `P`) sulla sede del percorso, deny per
  sede compreso, per ogni rotta in lettura e in scrittura.
- Visibilita (DEC-89): un paziente e dell'azienda (RLS) ed e visibile in una sede SOLO con un accesso attivo
  in `patient_site_access` (nasce con la creazione; le richieste e i trasferimenti lo concedono nelle ondate
  seguenti). La ricerca lavora solo nella sede corrente. Un paziente di un'altra sede o di un'altra azienda e
  per l'attore come uno inesistente: 404 uniforme (`paziente_non_disponibile`).
- Dati (DEC-90): nome, cognome, UN telefono e il domicilio con i campi di HCM-07:105; note d'accesso in testo
  libero breve (al piu 500 caratteri, PROVVISORIO) che NON deve contenere dati clinici. Niente codice
  fiscale, data di nascita ne email. Nessuno stato attivo/inattivo (REQ-HUB-029).
- Omonimi: un paziente con lo stesso nome e cognome (senza distinzione di maiuscole) VISIBILE nella stessa
  sede e un AVVISO non bloccante (`homonym_ids`), mai un'unione ne un UNIQUE (DAT-009, HCM-07:116).
- Domicilio versionato (REQ-REQ-007): un domicilio diverso dal corrente chiude il corrente e ne crea uno nuovo
  (`patient_address`); la riga storica non si riscrive. `GET .../addresses` ne da lo storico. Coordinate come
  `{east, north}` (gradi decimali) con la qualita `geocode_quality` dichiarata: `manuale` se inserite a mano.
- Geocodifica FINTA (DEC-88): `POST S/addresses/geocode` restituisce candidati SINTETICI deterministici
  (stesso indirizzo, stessi candidati) calcolati in locale, con `provider: "finto"`; nessuna rete,
  nessun servizio a consumo, nessun dato scritto. Le coordinate sono
  artificiali (in una zona che non corrisponde ai luoghi).
- Scritture: `If-Match` = `version` del paziente (diversa 412, assente 428); riga bloccata con `FOR UPDATE`;
  nessuna modifica effettiva = nessuna scrittura, nessun evento, nessun incremento di versione.
- Ricerca: `GET S/patients?q=` cerca nella sede corrente per nome, cognome o telefono. L'applicazione non
  scrive mai la query string nel log di accesso (il middleware registra la rotta modello, uvicorn senza
  access log): la prova L12 lo verifica; un proxy davanti all'applicazione NON deve registrare i parametri
  delle rotte `patients` (residuo di infrastruttura, HCM-10).

Dati personali: nome, cognome, telefono, domicilio e note compaiono SOLO nelle risposte delle rotte e nelle
tabelle `patient*`. Mai in audit (codici fissi, UUID, chiave di permesso), `patient_event` e storico
operativo (codici e UUID), log, outbox o messaggi d'errore.
"""

# ruff: noqa: S608 (SQL composto solo da frammenti costanti; ogni valore e un parametro)
from __future__ import annotations

import hashlib
import re
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, permessi, sedi, storico
from hcm_backend.realtime import Sessione

CH_PAZIENTE = "operativo.paziente.anagrafica"  # PER-021 (D `A*`, A `S`, O `P`)
A_ELENCO = "pazienti.elenco"
A_CREA = "pazienti.crea"
A_DETTAGLIO = "pazienti.dettaglio"
A_MODIFICA = "pazienti.modifica"
A_INDIRIZZI = "pazienti.indirizzi"
A_GEOCODIFICA = "pazienti.geocodifica"
TIPO = "patient"
TIPO_STORICO = "paziente"

M_NON_TROVATO = "paziente_non_disponibile"
M_STATO = "stato_cambiato"
M_RICERCA = "ricerca_non_valida"

LIMITE_PAGINA = 100
OMONIMI_MASSIMI = 20
LUNGHEZZA_NOTE = 500  # DEC-90, PROVVISORIO
Qualita = Literal["manuale", "alta", "media", "bassa"]  # come il CHECK della migrazione 0044
AzionePaziente = Literal["creato", "anagrafica_modificata", "domicilio_registrato"]
_SPAZI = re.compile(r"\s+")
_TELEFONO = re.compile(r"^\+?[0-9][0-9 ./()-]{2,28}$")
_CAP = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 -]{1,9}$")


def _pulisci(valore: str) -> str:
    return _SPAZI.sub(" ", valore).strip()


def _testo(valore: str | None) -> str | None:
    return None if valore is None else _pulisci(valore)


def _telefono(valore: str | None) -> str | None:
    if valore is None:
        return None
    pulito = _pulisci(valore)
    if not _TELEFONO.fullmatch(pulito):
        raise ValueError("telefono non valido")
    return pulito


# --- Contratti ---------------------------------------------------------------------------------------


class Coordinate(BaseModel):
    """Gradi decimali: `east` (-180..180) e `north` (-90..90)."""

    model_config = ConfigDict(extra="forbid")

    east: float = Field(ge=-180, le=180, allow_inf_nan=False)
    north: float = Field(ge=-90, le=90, allow_inf_nan=False)


class Domicilio(BaseModel):
    """Domicilio operativo (HCM-07:105). Le note d'accesso NON devono contenere dati clinici (DEC-90)."""

    model_config = ConfigDict(extra="forbid")

    street: str = Field(min_length=1, max_length=120)
    civic: str = Field(min_length=1, max_length=20)
    city: str = Field(min_length=1, max_length=80)
    postal_code: str | None = Field(default=None, min_length=2, max_length=10)
    coordinates: Coordinate | None = None
    geocode_quality: Qualita | None = None
    contact_name: str | None = Field(default=None, min_length=1, max_length=100)
    contact_phone: str | None = Field(default=None, min_length=3, max_length=30)
    floor: str | None = Field(default=None, min_length=1, max_length=20)
    lift: bool | None = None
    parking: str | None = Field(default=None, min_length=1, max_length=100)
    intercom: str | None = Field(default=None, min_length=1, max_length=50)
    access_notes: str | None = Field(
        default=None,
        min_length=1,
        max_length=LUNGHEZZA_NOTE,
        description="Note d'accesso brevi (al piu 500 caratteri). Niente dati clinici.",
    )

    @field_validator("street", "civic", "city", "contact_name", "floor", "parking", "intercom")
    @classmethod
    def _pulito(cls, v: str | None) -> str | None:
        pulito = _testo(v)
        if pulito == "":
            raise ValueError("valore vuoto")
        return pulito

    @field_validator("postal_code")
    @classmethod
    def _cap(cls, v: str | None) -> str | None:
        pulito = _testo(v)
        if pulito is not None and not _CAP.fullmatch(pulito):
            raise ValueError("codice postale non valido")
        return pulito

    @field_validator("contact_phone")
    @classmethod
    def _telefono_referente(cls, v: str | None) -> str | None:
        return _telefono(v)

    @field_validator("access_notes")
    @classmethod
    def _note(cls, v: str | None) -> str | None:
        if v is not None and not v.strip():
            raise ValueError("valore vuoto")
        return v

    @model_validator(mode="after")
    def _qualita(self) -> Domicilio:
        # coordinate e qualita vanno insieme (HCM-07: «coordinate e indirizzo coerenti»); a mano = `manuale`
        if self.coordinates is None and self.geocode_quality is not None:
            raise ValueError("qualita senza coordinate")
        if self.coordinates is not None and self.geocode_quality is None:
            self.geocode_quality = "manuale"
        return self


class CreaPaziente(BaseModel):
    """Anagrafica minima (REQ-REQ-001): nessun dato clinico, codice fiscale, data di nascita o email."""

    model_config = ConfigDict(extra="forbid")

    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=3, max_length=30)
    address: Domicilio | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _nome(cls, v: str) -> str:
        pulito = _pulisci(v)
        if not pulito:
            raise ValueError("valore vuoto")
        return pulito

    @field_validator("phone")
    @classmethod
    def _tel(cls, v: str) -> str:
        return str(_telefono(v))


class ModificaPaziente(BaseModel):
    """`PATCH`: nome, cognome, telefono e/o un domicilio NUOVO (una nuova versione, la vecchia resta)."""

    model_config = ConfigDict(extra="forbid")

    first_name: str | None = Field(default=None, min_length=1, max_length=100)
    last_name: str | None = Field(default=None, min_length=1, max_length=100)
    phone: str | None = Field(default=None, min_length=3, max_length=30)
    address: Domicilio | None = None

    @field_validator("first_name", "last_name")
    @classmethod
    def _nome(cls, v: str | None) -> str | None:
        if v is None:
            return None
        pulito = _pulisci(v)
        if not pulito:
            raise ValueError("valore vuoto")
        return pulito

    @field_validator("phone")
    @classmethod
    def _tel(cls, v: str | None) -> str | None:
        return _telefono(v)

    @model_validator(mode="after")
    def _almeno_uno(self) -> ModificaPaziente:
        if not self.model_fields_set:
            raise ValueError("nessun campo da modificare")
        for campo in self.model_fields_set:
            if getattr(self, campo) is None:  # nessun campo si toglie: il domicilio si sostituisce
                raise ValueError("valore nullo non ammesso")
        return self


class RichiestaGeocodifica(BaseModel):
    model_config = ConfigDict(extra="forbid")

    street: str = Field(min_length=1, max_length=120)
    civic: str = Field(min_length=1, max_length=20)
    city: str = Field(min_length=1, max_length=80)
    postal_code: str | None = Field(default=None, min_length=2, max_length=10)

    @field_validator("street", "civic", "city", "postal_code")
    @classmethod
    def _pulito(cls, v: str | None) -> str | None:
        pulito = _testo(v)
        if pulito == "":
            raise ValueError("valore vuoto")
        return pulito


class CandidatoGeocodifica(BaseModel):
    street: str
    civic: str
    city: str
    postal_code: str | None
    coordinates: Coordinate
    geocode_quality: Qualita


class EsitoGeocodifica(BaseModel):
    """Candidati SINTETICI (DEC-88): `provider` e sempre `finto`, `synthetic` sempre vero."""

    provider: Literal["finto"] = "finto"
    synthetic: Literal[True] = True
    candidates: list[CandidatoGeocodifica]


class Indirizzo(BaseModel):
    id: uuid.UUID
    street: str
    civic: str
    city: str
    postal_code: str | None
    coordinates: Coordinate | None
    geocode_quality: Qualita | None
    contact_name: str | None
    contact_phone: str | None
    floor: str | None
    lift: bool | None
    parking: str | None
    intercom: str | None
    access_notes: str | None
    effective_from: datetime
    superseded_at: datetime | None
    current: bool
    created_by: uuid.UUID


class PazienteRiga(BaseModel):
    id: uuid.UUID
    first_name: str
    last_name: str
    phone: str
    version: int


class PazienteDettaglio(PazienteRiga):
    created_at: datetime
    address: Indirizzo | None
    homonym_ids: list[uuid.UUID]  # AVVISO non bloccante: omonimi visibili in questa sede, mai uniti


class ElencoPazienti(BaseModel):
    items: list[PazienteRiga]
    next_cursor: uuid.UUID | None
    as_of: datetime


class ElencoIndirizzi(BaseModel):
    items: list[Indirizzo]


# --- Geocodifica finta (DEC-88) ----------------------------------------------------------------------

# Zona ARTIFICIALE: nessun luogo reale. Stesso indirizzo, stessi candidati.
_BASE_EAST, _BASE_NORTH, _AMPIEZZA = 100.0, 10.0, 1.0


def geocodifica_finta(dati: RichiestaGeocodifica) -> EsitoGeocodifica:
    """Tre candidati sintetici con qualita dichiarata, calcolati dall'impronta dell'indirizzo normalizzato.
    Pura: nessuna rete, nessuna scrittura."""
    chiave = "|".join(
        (dati.street.lower(), dati.civic.lower(), dati.city.lower(), (dati.postal_code or "").lower())
    )
    impronta = hashlib.sha256(chiave.encode()).digest()
    est = _BASE_EAST + int.from_bytes(impronta[0:4], "big") / 2**32 * _AMPIEZZA
    nord = _BASE_NORTH + int.from_bytes(impronta[4:8], "big") / 2**32 * _AMPIEZZA
    scarti = ((0.0, "alta"), (0.0004, "media"), (0.004, "bassa"))
    candidati = []
    for scarto, qualita in scarti:
        candidati.append(
            CandidatoGeocodifica(
                street=dati.street,
                civic=dati.civic,
                city=dati.city,
                postal_code=dati.postal_code,
                coordinates=Coordinate(east=round(est + scarto, 6), north=round(nord - scarto, 6)),
                geocode_quality=qualita,  # type: ignore[arg-type]
            )
        )
    return EsitoGeocodifica(candidates=candidati)


# --- Accesso ai dati ---------------------------------------------------------------------------------

_ACCESSO = (
    "JOIN patient_site_access a ON a.tenant_id = p.tenant_id AND a.patient_id = p.id "
    "AND a.site_id = :s AND a.revoked_at IS NULL"
)
_COLONNE = "p.id, p.first_name, p.last_name, p.phone, p.version, p.created_at"
_PER_ID = text(f"SELECT {_COLONNE} FROM patient p {_ACCESSO} WHERE p.tenant_id = :t AND p.id = :i")
_PER_ID_BLOCCO = text(
    f"SELECT {_COLONNE} FROM patient p {_ACCESSO} WHERE p.tenant_id = :t AND p.id = :i FOR UPDATE OF p"
)
_ELENCO = text(
    f"SELECT {_COLONNE} FROM patient p {_ACCESSO} WHERE p.tenant_id = :t "
    "AND (CAST(:cursore AS uuid) IS NULL OR (lower(p.last_name), lower(p.first_name), p.id) > "
    "(SELECT lower(c.last_name), lower(c.first_name), c.id FROM patient c "
    "JOIN patient_site_access ca ON ca.tenant_id = c.tenant_id AND ca.patient_id = c.id "
    "AND ca.site_id = :s AND ca.revoked_at IS NULL "
    "WHERE c.tenant_id = :t AND c.id = CAST(:cursore AS uuid))) "
    "{filtri} ORDER BY lower(p.last_name), lower(p.first_name), p.id LIMIT :limite"
)
_OMONIMI = text(
    f"SELECT p.id FROM patient p {_ACCESSO} WHERE p.tenant_id = :t AND p.id <> :i "
    "AND lower(p.first_name) = lower(:nome) AND lower(p.last_name) = lower(:cognome) "
    "ORDER BY p.id LIMIT :limite"
)
_COLONNE_INDIRIZZO = (
    "d.id, d.street, d.civic, d.city, d.postal_code, d.coordinates[0], d.coordinates[1], "
    "d.geocode_quality, d.contact_name, d.contact_phone, d.floor, d.lift, d.parking, d.intercom, "
    "d.access_notes, d.effective_from, d.superseded_at, d.created_by"
)
_INDIRIZZO_CORRENTE = text(
    f"SELECT {_COLONNE_INDIRIZZO} FROM patient_address d "
    "WHERE d.tenant_id = :t AND d.patient_id = :p AND d.superseded_at IS NULL"
)
_INDIRIZZI = text(
    f"SELECT {_COLONNE_INDIRIZZO} FROM patient_address d WHERE d.tenant_id = :t AND d.patient_id = :p "
    "ORDER BY d.effective_from DESC, d.id DESC LIMIT 200"
)
_CREA = text(
    "INSERT INTO patient (tenant_id, first_name, last_name, phone, created_by) "
    "VALUES (:t, :nome, :cognome, :tel, :by) RETURNING id"
)
_ACCESSO_CREA = text(
    "INSERT INTO patient_site_access (tenant_id, patient_id, site_id, access_basis, granted_by) "
    "VALUES (:t, :p, :s, 'creazione', :by)"
)
_AGGIORNA = text(
    "UPDATE patient SET first_name = :nome, last_name = :cognome, phone = :tel "
    "WHERE tenant_id = :t AND id = :i"
)
_CHIUDI_INDIRIZZO = text(
    "UPDATE patient_address SET superseded_at = clock_timestamp() "
    "WHERE tenant_id = :t AND patient_id = :p AND superseded_at IS NULL"
)
_NUOVO_INDIRIZZO = text(
    "INSERT INTO patient_address (tenant_id, patient_id, street, civic, city, postal_code, coordinates, "
    "geocode_quality, contact_name, contact_phone, floor, lift, parking, intercom, access_notes, created_by) "
    "VALUES (:t, :p, :street, :civic, :city, :cap, CAST(:coordinate AS point), :qualita, :referente, "
    ":tel_referente, :piano, :ascensore, :parcheggio, :citofono, :note, :by) RETURNING id"
)
_EVENTO = text(
    "INSERT INTO patient_event (tenant_id, patient_id, site_id, action, actor_account_id, address_id) "
    "VALUES (:t, :p, :s, :azione, :a, :indirizzo)"
)


def _indirizzo(r: Any) -> Indirizzo:
    return Indirizzo(
        id=r[0],
        street=r[1],
        civic=r[2],
        city=r[3],
        postal_code=r[4],
        coordinates=None if r[5] is None else Coordinate(east=r[5], north=r[6]),
        geocode_quality=r[7],
        contact_name=r[8],
        contact_phone=r[9],
        floor=r[10],
        lift=r[11],
        parking=r[12],
        intercom=r[13],
        access_notes=r[14],
        effective_from=r[15],
        superseded_at=r[16],
        current=r[16] is None,
        created_by=r[17],
    )


def _parametri_indirizzo(d: Domicilio) -> dict[str, Any]:
    return {
        "street": d.street,
        "civic": d.civic,
        "city": d.city,
        "cap": d.postal_code,
        "coordinate": None if d.coordinates is None else f"({d.coordinates.east!r},{d.coordinates.north!r})",
        "qualita": d.geocode_quality,
        "referente": d.contact_name,
        "tel_referente": d.contact_phone,
        "piano": d.floor,
        "ascensore": d.lift,
        "parcheggio": d.parking,
        "citofono": d.intercom,
        "note": d.access_notes,
    }


def _stesso_domicilio(corrente: Indirizzo, nuovo: Domicilio) -> bool:
    attuale = Domicilio(**corrente.model_dump(include=set(Domicilio.model_fields)))
    return attuale.model_dump() == nuovo.model_dump()


def _like(token: str) -> str:
    """Il token come sottostringa per ILIKE, con i caratteri speciali neutralizzati."""
    return "%" + token.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


# --- Servizio ----------------------------------------------------------------------------------------


class ServizioPazienti:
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
        if not permessi.consentito(attore, CH_PAZIENTE, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_PAZIENTE)

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        bersaglio: uuid.UUID | None,
        sede: uuid.UUID,
    ) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", bersaglio, [sede], "", oggetto=CH_PAZIENTE, tipo=TIPO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    @staticmethod
    async def _scrivi_evento(
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        paziente: uuid.UUID,
        azione: AzionePaziente,
        indirizzo: uuid.UUID | None = None,
    ) -> None:
        """`patient_event` e storico operativo nella stessa transazione: solo codici e UUID."""
        await conn.execute(
            _EVENTO,
            {
                "t": attore.tenant_id,
                "p": paziente,
                "s": sede,
                "azione": azione,
                "a": attore.account_id,
                "indirizzo": indirizzo,
            },
        )
        await storico.registra(
            conn,
            tenant_id=attore.tenant_id,
            site_id=sede,
            aggregate_type=TIPO_STORICO,
            aggregate_id=paziente,
            event_type=f"paziente.{azione}",
            actor_account_id=attore.account_id,
        )

    async def _riga(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        paziente: uuid.UUID,
        blocca: bool,
    ) -> Any:
        riga = (
            await conn.execute(
                _PER_ID_BLOCCO if blocca else _PER_ID, {"t": attore.tenant_id, "s": sede, "i": paziente}
            )
        ).one_or_none()
        if riga is None:  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_NON_TROVATO, None, {sede}, CH_PAZIENTE)
        return riga

    async def _dettaglio(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, paziente: uuid.UUID
    ) -> PazienteDettaglio:
        riga = await self._riga(conn, attore, sede, paziente, False)
        corrente = (
            await conn.execute(_INDIRIZZO_CORRENTE, {"t": attore.tenant_id, "p": paziente})
        ).one_or_none()
        omonimi = (
            await conn.execute(
                _OMONIMI,
                {
                    "t": attore.tenant_id,
                    "s": sede,
                    "i": paziente,
                    "nome": riga[1],
                    "cognome": riga[2],
                    "limite": OMONIMI_MASSIMI,
                },
            )
        ).all()
        return PazienteDettaglio(
            id=riga[0],
            first_name=riga[1],
            last_name=riga[2],
            phone=riga[3],
            version=riga[4],
            created_at=riga[5],
            address=None if corrente is None else _indirizzo(corrente),
            homonym_ids=[o[0] for o in omonimi],
        )

    # -- letture ---------------------------------------------------------------------------------

    async def elenco(
        self, sede: sedi.SedeAttiva, *, q: str | None, cursore: uuid.UUID | None, limite: int
    ) -> ElencoPazienti:
        """`GET S/patients`: pazienti VISIBILI nella sede corrente (mai le altre sedi), ordinati per cognome e
        nome. `q`: ogni parola deve comparire nel nome, nel cognome o nel telefono (al piu 5 parole)."""
        limite = max(1, min(limite, LIMITE_PAGINA))
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            parole = [] if q is None else q.split()
            if len(parole) > 5 or (q is not None and not parole):
                raise account.RichiestaNonValida(M_RICERCA, None, {sede.site_id}, CH_PAZIENTE, "q")
            parametri: dict[str, Any] = {
                "t": attore.tenant_id,
                "s": sede.site_id,
                "cursore": cursore,
                "limite": limite + 1,
            }
            filtri = ""
            for i, parola in enumerate(parole):
                parametri[f"q{i}"] = _like(parola)
                filtri += (
                    f" AND (p.first_name ILIKE :q{i} ESCAPE '\\' OR p.last_name ILIKE :q{i} ESCAPE '\\' "
                    f"OR p.phone ILIKE :q{i} ESCAPE '\\')"
                )
            righe = (await conn.execute(text(_ELENCO.text.replace("{filtri}", filtri)), parametri)).all()
            adesso = self.orologio()
        pagina = righe[:limite]
        return ElencoPazienti(
            items=[
                PazienteRiga(id=r[0], first_name=r[1], last_name=r[2], phone=r[3], version=r[4])
                for r in pagina
            ],
            next_cursor=pagina[-1][0] if len(righe) > limite else None,
            as_of=adesso,
        )

    async def dettaglio(self, sede: sedi.SedeAttiva, paziente: uuid.UUID) -> PazienteDettaglio:
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_DETTAGLIO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            return await self._dettaglio(conn, attore, sede.site_id, paziente)

    async def indirizzi(self, sede: sedi.SedeAttiva, paziente: uuid.UUID) -> ElencoIndirizzi:
        """`GET S/patients/{id}/addresses`: storico dei domicili, dal piu recente (il corrente e il primo)."""
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_INDIRIZZI, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            await self._riga(conn, attore, sede.site_id, paziente, False)
            righe = (await conn.execute(_INDIRIZZI, {"t": attore.tenant_id, "p": paziente})).all()
            return ElencoIndirizzi(items=[_indirizzo(r) for r in righe])

    def geocodifica(
        self, attore: identita.Attore, sede: uuid.UUID, dati: RichiestaGeocodifica
    ) -> EsitoGeocodifica:
        """`POST S/addresses/geocode`: candidati sintetici (DEC-88). Non legge ne scrive pazienti; il
        gestore ha gia riletto ambito e contesto con `sedi.verifica_in` nella propria transazione."""
        self._consentito(attore, sede)
        return geocodifica_finta(dati)

    # -- scritture (nella transazione del chiamante, dopo `sedi.verifica_in`) ----------------------

    async def _inserisci_indirizzo(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        paziente: uuid.UUID,
        dati: Domicilio,
    ) -> None:
        nuovo = (
            await conn.execute(
                _NUOVO_INDIRIZZO,
                {
                    "t": attore.tenant_id,
                    "p": paziente,
                    "by": attore.account_id,
                    **_parametri_indirizzo(dati),
                },
            )
        ).scalar_one()
        await self._scrivi_evento(conn, attore, sede, paziente, "domicilio_registrato", nuovo)

    async def crea(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, dati: CreaPaziente
    ) -> PazienteDettaglio:
        """`POST S/patients`: paziente con accesso `creazione` alla sede del percorso e, se indicato, il primo
        domicilio. Gli omonimi visibili nella sede sono un avviso nella risposta, mai un rifiuto."""
        self._consentito(attore, sede)
        try:
            async with conn.begin_nested():  # un vincolo violato non lascia la transazione in errore
                nuovo = (
                    await conn.execute(
                        _CREA,
                        {
                            "t": attore.tenant_id,
                            "nome": dati.first_name,
                            "cognome": dati.last_name,
                            "tel": dati.phone,
                            "by": attore.account_id,
                        },
                    )
                ).scalar_one()
                await conn.execute(
                    _ACCESSO_CREA,
                    {"t": attore.tenant_id, "p": nuovo, "s": sede, "by": attore.account_id},
                )
                await self._scrivi_evento(conn, attore, sede, nuovo, "creato")
                if dati.address is not None:
                    await self._inserisci_indirizzo(conn, attore, sede, nuovo, dati.address)
        except IntegrityError as exc:
            raise account.TransizioneNonValida(M_STATO, None, {sede}, CH_PAZIENTE) from exc
        await self._audit(conn, attore, A_CREA, nuovo, sede)
        return await self._dettaglio(conn, attore, sede, nuovo)

    async def modifica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        paziente: uuid.UUID,
        dati: ModificaPaziente,
        versione: int,
    ) -> PazienteDettaglio:
        """`PATCH S/patients/{id}`: anagrafica e/o un domicilio nuovo. `If-Match` = versione. Un domicilio
        identico al corrente non scrive nulla; uno diverso chiude il corrente e ne crea uno nuovo."""
        self._consentito(attore, sede)
        attuale = await self._riga(conn, attore, sede, paziente, True)
        if int(attuale[4]) != versione:
            raise account.VersioneDiversa("versione_diversa", paziente, {sede}, CH_PAZIENTE)
        nome = attuale[1] if dati.first_name is None else dati.first_name
        cognome = attuale[2] if dati.last_name is None else dati.last_name
        telefono = attuale[3] if dati.phone is None else dati.phone
        anagrafica = (nome, cognome, telefono) != (attuale[1], attuale[2], attuale[3])
        corrente = (
            await conn.execute(_INDIRIZZO_CORRENTE, {"t": attore.tenant_id, "p": paziente})
        ).one_or_none()
        nuovo_domicilio = dati.address is not None and (
            corrente is None or not _stesso_domicilio(_indirizzo(corrente), dati.address)
        )
        if not anagrafica and not nuovo_domicilio:
            return await self._dettaglio(conn, attore, sede, paziente)
        try:
            async with conn.begin_nested():
                # anche con il solo domicilio nuovo la versione del paziente avanza (stessi valori: il trigger
                # incrementa), cosi l'`If-Match` dei concorrenti fallisce
                await conn.execute(
                    _AGGIORNA,
                    {"t": attore.tenant_id, "i": paziente, "nome": nome, "cognome": cognome, "tel": telefono},
                )
                if anagrafica:
                    await self._scrivi_evento(conn, attore, sede, paziente, "anagrafica_modificata")
                if nuovo_domicilio and dati.address is not None:
                    if corrente is not None:
                        await conn.execute(_CHIUDI_INDIRIZZO, {"t": attore.tenant_id, "p": paziente})
                    await self._inserisci_indirizzo(conn, attore, sede, paziente, dati.address)
        except IntegrityError as exc:
            raise account.TransizioneNonValida(M_STATO, paziente, {sede}, CH_PAZIENTE) from exc
        await self._audit(conn, attore, A_MODIFICA, paziente, sede)
        return await self._dettaglio(conn, attore, sede, paziente)
