"""Formati Excel propri dell'azienda per l'import dei turni (W-CFG-008; REQ-CFG-008, CA-CFG-008-01,
HCM-08:133-136 `T/shift-import-mappings`, HCM-09 UI-CFG-05, PER-055; DEC-79).

Un formato dice DOVE stanno i dati nel foglio, senza parser «universale» (REQ-CFG-008): due strutture
ammesse.
- `righe`: una riga per segmento; colonne (lettere) di codice operatore, data, inizio, fine e, facoltativa,
  tipo; valori del tipo che valgono `pausa` e `lavoro` (vuoto = lavoro); prima riga di dati.
- `calendario`: una riga per operatore e una colonna per giorno; riga delle date, prima e ultima colonna dei
  giorni (al piu 62), prima riga di dati; ogni cella contiene intervalli `HH:MM-HH:MM` separati da `/`, `;`
  o `,` e le pause tra parentesi `(HH:MM-HH:MM)`; valori come `R` o `riposo` = nessun turno.
Le righe lette diventano le stesse righe del modello standard: validazione, anteprima, conferma e
prevalenza sono quelle di W-STA-003 (`turni_import`).

Permessi (D13 = DEC-67): leggere i formati = Direzione o Amministrativo (servono a importare con PER-030);
crearli e modificarli = Direzione, o Amministrativo con la delega di configurazione, con
`configurazione.mapping_excel` (PER-055) su TUTTE le sedi. Ogni modifica della definizione crea una nuova
versione (le precedenti restano: un lotto ricorda la versione usata); `If-Match` = `revision`
(cresce a ogni modifica, anche del solo nome). Nessuna
cancellazione: un formato non piu usato si disattiva.

Audit (codici e UUID): `formati_excel.elenco` (solo negazioni), `formati_excel.crea`,
`formati_excel.modifica`.
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import date, datetime
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, TypeAdapter, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, permessi, sedi, xlsx
from hcm_backend.cataloghi import scrittura_azienda_consentita
from hcm_backend.realtime import Sessione
from hcm_backend.turni import CH_TURNI
from hcm_backend.turni_import import (
    A_ANTEPRIMA,
    MAX_RIGHE,
    R_CODICE,
    R_DATA,
    R_FORMULA,
    R_ORA,
    R_TIPO,
    TIPO_LOTTO,
    RigaFile,
    converti_codice,
    converti_data,
    converti_ora,
)

CH_FORMATI = "configurazione.mapping_excel"  # PER-055
A_ELENCO = "formati_excel.elenco"
A_CREA = "formati_excel.crea"
A_MODIFICA = "formati_excel.modifica"
TIPO = "shift_import_mapping"
M_NON_DISPONIBILE = "formato_non_disponibile"
M_ESISTENTE = "formato_esistente"
M_CAMBIATO = "formato_cambiato"
MAX_CELLA = 120  # caratteri di una cella del calendario: oltre e un errore (niente regex su testi enormi)
MAX_GIORNI = 62

Colonna = Annotated[str, StringConstraints(pattern=r"^[A-Z]{1,3}$")]
Valore = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
_INTERVALLO = re.compile(r"(\()?\s*([0-9]{1,2}[:.][0-9]{2})\s*[-\u2013]\s*([0-9]{1,2}[:.][0-9]{2})\s*(\))?")
_RESTO = re.compile(r"^[\s;,/|+]*$")  # tra un intervallo e l'altro solo separatori


class FormatoEsistente(account.ConflittoRisorsa):
    voce = (M_ESISTENTE, "Esiste gia un formato con questo nome")


class FormatoCambiato(account.ConflittoRisorsa):
    voce = (M_CAMBIATO, "Il formato e cambiato dopo la scelta: ricarica e riprova")


def _colonne_leggibili(*colonne: str | None) -> None:
    """Si leggono solo le prime `xlsx.MAX_COLONNE` colonne: oltre, i dati andrebbero persi in silenzio."""
    if any(c is not None and xlsx.indice_colonna(c) >= xlsx.MAX_COLONNE for c in colonne):
        raise ValueError("colonna_oltre_il_limite")


class FormatoRighe(BaseModel):
    """Una riga per segmento (lettere delle colonne)."""

    model_config = ConfigDict(extra="forbid")

    layout: Literal["righe"]
    first_data_row: int = Field(ge=1, le=50)
    operator_code: Colonna
    date: Colonna
    start: Colonna
    end: Colonna
    kind: Colonna | None = None
    work_values: list[Valore] = Field(default_factory=lambda: ["lavoro"], max_length=10)
    break_values: list[Valore] = Field(default_factory=lambda: ["pausa"], max_length=10)

    @model_validator(mode="after")
    def _coerente(self) -> FormatoRighe:
        colonne = [self.operator_code, self.date, self.start, self.end] + ([self.kind] if self.kind else [])
        _colonne_leggibili(*colonne)
        if len(set(colonne)) != len(colonne):
            raise ValueError("colonne_ripetute")
        lavoro = {v.lower() for v in self.work_values}
        if lavoro & {v.lower() for v in self.break_values}:
            raise ValueError("valori_tipo_ambigui")
        return self


class FormatoCalendario(BaseModel):
    """Una riga per operatore, una colonna per giorno."""

    model_config = ConfigDict(extra="forbid")

    layout: Literal["calendario"]
    operator_code: Colonna
    date_row: int = Field(ge=1, le=50)
    first_day_column: Colonna
    last_day_column: Colonna
    first_data_row: int = Field(ge=2, le=60)
    empty_values: list[Valore] = Field(default_factory=lambda: ["R", "riposo"], max_length=10)

    @model_validator(mode="after")
    def _coerente(self) -> FormatoCalendario:
        _colonne_leggibili(self.operator_code, self.first_day_column, self.last_day_column)
        da, a = xlsx.indice_colonna(self.first_day_column), xlsx.indice_colonna(self.last_day_column)
        if a < da or a - da >= MAX_GIORNI:
            raise ValueError("colonne_giorni_non_valide")
        if da <= xlsx.indice_colonna(self.operator_code) <= a:
            raise ValueError("colonne_ripetute")
        if self.first_data_row <= self.date_row:
            raise ValueError("righe_non_valide")
        return self


Definizione = Annotated[FormatoRighe | FormatoCalendario, Field(discriminator="layout")]
_DEFINIZIONE: TypeAdapter[FormatoRighe | FormatoCalendario] = TypeAdapter(Definizione)


# --- Lettura del file con un formato (pura) -------------------------------------------------------------


def _cella(riga: xlsx.Riga, colonna: str) -> xlsx.Valore:
    i = xlsx.indice_colonna(colonna)
    return riga.celle[i] if i < len(riga.celle) else None


def _leggi_righe(foglio: xlsx.Foglio, f: FormatoRighe) -> list[RigaFile]:
    lavoro = {v.lower() for v in f.work_values}
    pausa = {v.lower() for v in f.break_values}
    esito: list[RigaFile] = []
    for riga in foglio.righe:
        if riga.numero < f.first_data_row:
            continue
        valori = [_cella(riga, c) for c in (f.operator_code, f.date, f.start, f.end)]
        tipo_grezzo = _cella(riga, f.kind) if f.kind else None
        if any(v is xlsx.FORMULA for v in [*valori, tipo_grezzo]):
            esito.append(RigaFile(riga.numero, None, None, None, None, None, [R_FORMULA], riga=riga.numero))
            continue
        if all(v is None or v == "" for v in valori):
            continue  # riga di altro contenuto (note, totali): ignorata
        codice = converti_codice(valori[0])
        giorno = converti_data(valori[1], foglio.data1904)
        inizio, fine = converti_ora(valori[2], fine=False), converti_ora(valori[3], fine=True)
        testo = tipo_grezzo.strip().lower() if isinstance(tipo_grezzo, str) else tipo_grezzo
        tipo: Literal["lavoro", "pausa"] | None
        if testo is None or testo == "" or testo in lavoro:
            tipo = "lavoro"
        elif testo in pausa:
            tipo = "pausa"
        else:
            tipo = None
        errori = [
            e
            for e, male in (
                (R_CODICE, codice is None),
                (R_DATA, giorno is None),
                (R_ORA, inizio is None or fine is None),
                (R_TIPO, tipo is None),
            )
            if male
        ]
        esito.append(RigaFile(riga.numero, codice, giorno, tipo, inizio, fine, errori, riga=riga.numero))
    return esito


def _leggi_calendario(foglio: xlsx.Foglio, f: FormatoCalendario) -> list[RigaFile]:
    da, a = xlsx.indice_colonna(f.first_day_column), xlsx.indice_colonna(f.last_day_column)
    vuoti = {v.lower() for v in f.empty_values}
    esito: list[RigaFile] = []

    def aggiungi(r: RigaFile) -> None:
        if len(esito) >= MAX_RIGHE:
            raise xlsx.XlsxNonValido(xlsx.E_TROPPE_RIGHE)
        r.numero = len(esito) + 1
        esito.append(r)

    riga_date = next((r for r in foglio.righe if r.numero == f.date_row), None)
    giorni: dict[int, date] = {}
    for i in range(da, a + 1):
        valore = riga_date.celle[i] if riga_date is not None and i < len(riga_date.celle) else None
        if valore is None or valore == "":
            continue  # colonna senza data: ignorata
        giorno = None if valore is xlsx.FORMULA else converti_data(valore, foglio.data1904)
        if giorno is None:
            aggiungi(
                RigaFile(
                    0, None, None, None, None, None, [R_DATA], riga=f.date_row, colonna=xlsx.nome_colonna(i)
                )
            )
        else:
            giorni[i] = giorno
    for riga in foglio.righe:
        if riga.numero < f.first_data_row:
            continue
        grezzo = _cella(riga, f.operator_code)
        codice = None if grezzo is xlsx.FORMULA else converti_codice(grezzo)
        celle = [(i, riga.celle[i]) for i in giorni if i < len(riga.celle)]
        piene = [(i, v) for i, v in celle if v is not None and v != ""]
        if not piene and codice is None:
            continue
        if codice is None:
            errore = R_FORMULA if grezzo is xlsx.FORMULA else R_CODICE
            aggiungi(
                RigaFile(0, None, None, None, None, None, [errore], riga=riga.numero, colonna=f.operator_code)
            )
            continue
        for i, v in piene:
            colonna = xlsx.nome_colonna(i)
            if v is xlsx.FORMULA:
                aggiungi(
                    RigaFile(
                        0, codice, giorni[i], None, None, None, [R_FORMULA], riga=riga.numero, colonna=colonna
                    )
                )
                continue
            if not isinstance(v, str):
                aggiungi(
                    RigaFile(
                        0, codice, giorni[i], None, None, None, [R_ORA], riga=riga.numero, colonna=colonna
                    )
                )
                continue
            if len(v) > MAX_CELLA:
                aggiungi(
                    RigaFile(
                        0, codice, giorni[i], None, None, None, [R_ORA], riga=riga.numero, colonna=colonna
                    )
                )
                continue
            if v.strip().lower() in vuoti:
                continue  # riposo: nessun turno quel giorno
            trovati = list(_INTERVALLO.finditer(v))
            if not trovati or not _RESTO.match(_INTERVALLO.sub(" ", v)):
                aggiungi(
                    RigaFile(
                        0, codice, giorni[i], None, None, None, [R_ORA], riga=riga.numero, colonna=colonna
                    )
                )
                continue
            for m in trovati:
                inizio, fine = converti_ora(m.group(2), fine=False), converti_ora(m.group(3), fine=True)
                coerente = bool(m.group(1)) == bool(m.group(4))
                tipo: Literal["lavoro", "pausa"] = "pausa" if m.group(1) else "lavoro"
                errori = [] if coerente and inizio and fine else [R_ORA]
                aggiungi(
                    RigaFile(
                        0, codice, giorni[i], tipo, inizio, fine, errori, riga=riga.numero, colonna=colonna
                    )
                )
    return esito


def leggi_con_formato(dati: bytes, definizione: FormatoRighe | FormatoCalendario) -> list[RigaFile]:
    """Righe convertite con il formato; solleva `xlsx.XlsxNonValido` per i difetti del file."""
    foglio = xlsx.leggi(dati, MAX_RIGHE + 60)
    righe = (
        _leggi_righe(foglio, definizione)
        if isinstance(definizione, FormatoRighe)
        else _leggi_calendario(foglio, definizione)
    )
    if not righe:
        raise xlsx.XlsxNonValido("file_vuoto")
    if len(righe) > MAX_RIGHE:
        raise xlsx.XlsxNonValido(xlsx.E_TROPPE_RIGHE)
    return righe


# --- Modelli API -----------------------------------------------------------------------------------------

Nome = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=80)]


class NuovoFormato(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Nome
    definition: Definizione


class ModificaFormato(BaseModel):
    """Almeno un campo. Una definizione diversa crea una nuova versione."""

    model_config = ConfigDict(extra="forbid")

    name: Nome | None = None
    active: bool | None = None
    definition: Definizione | None = None

    @model_validator(mode="after")
    def _qualcosa(self) -> ModificaFormato:
        if self.name is None and self.active is None and self.definition is None:
            raise ValueError("nessuna_modifica")
        return self


class Formato(BaseModel):
    id: uuid.UUID
    name: str
    active: bool
    version: int = Field(description="Versione della definizione (cresce quando cambia la struttura)")
    revision: int = Field(description="Conta ogni modifica del formato: e l'ETag e il valore di If-Match")
    layout: Literal["righe", "calendario"]
    definition: Definizione
    created_at: datetime
    updated_at: datetime


class ElencoFormati(BaseModel):
    items: list[Formato]


# --- Servizio --------------------------------------------------------------------------------------------

_COLONNE = (
    "m.id, m.name, m.active, m.current_version, v.layout, v.definition, m.created_at, m.updated_at, "
    "m.revision"
)
_DA = (
    "FROM shift_import_mapping m JOIN shift_import_mapping_version v "
    "ON v.tenant_id = m.tenant_id AND v.mapping_id = m.id AND v.version = m.current_version "
)
_ELENCO = text(f"SELECT {_COLONNE} {_DA} WHERE m.tenant_id = :t ORDER BY lower(m.name)")
_UNO = text(f"SELECT {_COLONNE} {_DA} WHERE m.tenant_id = :t AND m.id = :i")
# Blocca solo il formato (poi si rilegge con la JOIN: niente versione vecchia dopo l'attesa del lock).
_BLOCCA = text("SELECT id FROM shift_import_mapping WHERE tenant_id = :t AND id = :i FOR UPDATE")
_CONDIVIDI = text("SELECT id FROM shift_import_mapping WHERE tenant_id = :t AND id = :i FOR SHARE")
_CREA = text(
    "INSERT INTO shift_import_mapping (tenant_id, name, created_by) VALUES (:t, :n, :by) RETURNING id"
)
_VERSIONE = text(
    "INSERT INTO shift_import_mapping_version (tenant_id, mapping_id, version, layout, definition, "
    "created_by) VALUES (:t, :i, :v, :l, CAST(:d AS jsonb), :by)"
)
_AGGIORNA = text(
    "UPDATE shift_import_mapping SET name = :n, active = :a, current_version = :v WHERE tenant_id = :t "
    "AND id = :i"
)


def _formato(r: Any) -> Formato:
    return Formato(
        id=r[0],
        name=str(r[1]),
        active=bool(r[2]),
        version=int(r[3]),
        layout=r[4],
        definition=_DEFINIZIONE.validate_python(r[5]),
        created_at=r[6],
        updated_at=r[7],
        revision=int(r[8]),
    )


def _json(d: FormatoRighe | FormatoCalendario) -> str:
    return json.dumps(d.model_dump(mode="json"), sort_keys=True)


class ServizioFormati:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    async def _attore(self, conn: AsyncConnection, sessione: Sessione) -> identita.Attore:
        attore = await identita.carica_attore(conn, sessione, self.orologio())
        if attore is None:
            raise account.NonAutenticato("sessione_non_valida")
        return attore

    @staticmethod
    def _lettura(attore: identita.Attore) -> None:
        if attore.ruolo not in (identita.DIREZIONE, identita.AMMINISTRATIVO):
            raise account.NonConsentito("ruolo_non_consentito", None, None, CH_FORMATI)

    async def _audit(self, conn: AsyncConnection, attore: identita.Attore, codice: str, i: uuid.UUID) -> None:
        evento = account.evento_audit(attore, codice, "consentito", i, [], oggetto=CH_FORMATI, tipo=TIPO)
        if evento is not None:
            await self.registro.registra(evento, conn)

    async def elenco(self, sessione: Sessione) -> ElencoFormati:
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            self._lettura(attore)
            righe = (await conn.execute(_ELENCO, {"t": attore.tenant_id})).all()
        return ElencoFormati(items=[_formato(r) for r in righe])

    async def crea(self, sessione: Sessione, dati: NuovoFormato) -> Formato:
        async with (
            account.registra_negazioni(self.registro, sessione, A_CREA, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            scrittura_azienda_consentita(attore, CH_FORMATI)
            try:
                async with conn.begin_nested():
                    nuovo = (
                        await conn.execute(
                            _CREA, {"t": attore.tenant_id, "n": dati.name, "by": attore.account_id}
                        )
                    ).scalar_one()
            except IntegrityError as exc:
                if getattr(exc.orig, "sqlstate", None) != "23505":
                    raise
                raise FormatoEsistente(M_ESISTENTE, None, None, CH_FORMATI) from exc
            await conn.execute(
                _VERSIONE,
                {
                    "t": attore.tenant_id,
                    "i": nuovo,
                    "v": 1,
                    "l": dati.definition.layout,
                    "d": _json(dati.definition),
                    "by": attore.account_id,
                },
            )
            await self._audit(conn, attore, A_CREA, nuovo)
            return _formato((await conn.execute(_UNO, {"t": attore.tenant_id, "i": nuovo})).one())

    async def modifica(
        self, sessione: Sessione, formato: uuid.UUID, revisione: int, dati: ModificaFormato
    ) -> Formato:
        """`revisione` = If-Match (ETag `revision`): ogni modifica, anche solo del nome, la fa crescere."""
        async with (
            account.registra_negazioni(self.registro, sessione, A_MODIFICA, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await self._attore(conn, sessione)
            scrittura_azienda_consentita(attore, CH_FORMATI)
            if (await conn.execute(_BLOCCA, {"t": attore.tenant_id, "i": formato})).one_or_none() is None:
                raise account.NonTrovato(M_NON_DISPONIBILE, None, None, CH_FORMATI)
            attuale = _formato((await conn.execute(_UNO, {"t": attore.tenant_id, "i": formato})).one())
            if attuale.revision != revisione:
                raise account.VersioneDiversa("versione_diversa", formato, None, CH_FORMATI)
            nuova = attuale.version
            if dati.definition is not None and _json(dati.definition) != _json(attuale.definition):
                nuova += 1
                await conn.execute(
                    _VERSIONE,
                    {
                        "t": attore.tenant_id,
                        "i": formato,
                        "v": nuova,
                        "l": dati.definition.layout,
                        "d": _json(dati.definition),
                        "by": attore.account_id,
                    },
                )
            try:
                async with conn.begin_nested():
                    await conn.execute(
                        _AGGIORNA,
                        {
                            "t": attore.tenant_id,
                            "i": formato,
                            "n": dati.name if dati.name is not None else attuale.name,
                            "a": dati.active if dati.active is not None else attuale.active,
                            "v": nuova,
                        },
                    )
            except IntegrityError as exc:
                if getattr(exc.orig, "sqlstate", None) != "23505":
                    raise
                raise FormatoEsistente(M_ESISTENTE, formato, None, CH_FORMATI) from exc
            await self._audit(conn, attore, A_MODIFICA, formato)
            return _formato((await conn.execute(_UNO, {"t": attore.tenant_id, "i": formato})).one())

    @staticmethod
    async def per_import(
        conn: AsyncConnection, attore: identita.Attore, formato: uuid.UUID, versione: int, sede: uuid.UUID
    ) -> FormatoRighe | FormatoCalendario:
        """Definizione di un formato ATTIVO dell'azienda alla versione scelta dall'utente (HCM-08:134).
        Formato inesistente, di un'altra azienda o disattivato: 422 uniforme; versione non piu corrente: 409
        `formato_cambiato`. Nella transazione dell'anteprima il formato resta bloccato in condivisione fino al
        commit, cosi non cambia ne si disattiva mentre si salva il lotto."""
        if (await conn.execute(_CONDIVIDI, {"t": attore.tenant_id, "i": formato})).one_or_none() is None:
            raise account.RichiestaNonValida(M_NON_DISPONIBILE, None, {sede}, CH_FORMATI, "mapping_id")
        f = _formato((await conn.execute(_UNO, {"t": attore.tenant_id, "i": formato})).one())
        if not f.active:
            raise account.RichiestaNonValida(M_NON_DISPONIBILE, None, {sede}, CH_FORMATI, "mapping_id")
        if f.version != versione:
            raise FormatoCambiato(M_CAMBIATO, formato, {sede}, CH_FORMATI)
        return f.definition

    async def per_caricamento(
        self, sede: sedi.SedeAttiva, formato: uuid.UUID, versione: int
    ) -> FormatoRighe | FormatoCalendario:
        """Prima di leggere il file (fuori dalla transazione di scrittura): PER-030 sulla sede, poi il formato
        attivo. Le negazioni hanno l'audit dell'anteprima."""
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_ANTEPRIMA, TIPO_LOTTO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            if not permessi.consentito(attore, CH_TURNI, sede.site_id):
                raise account.NonConsentito("permesso_negato", None, {sede.site_id}, CH_TURNI)
            return await self.per_import(conn, attore, formato, versione, sede.site_id)
