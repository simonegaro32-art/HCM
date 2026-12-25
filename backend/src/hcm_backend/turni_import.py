"""Turni da Excel: modello, anteprima e conferma (W-STA-003, W-STA-015; REQ-STA-003, CA-STA-003-01,
REQ-STA-015, CA-STA-015-01; HCM-08:135-138 `S/shift-imports`, HCM-09 UI-RES-05; DEC-78).

Permesso: PER-030 `operativo.turni.importare` sulla sede del percorso (come i turni manuali).

Flusso (DEC-78):
1. `GET S/shift-imports/template`: il modello standard `.xlsx` (una riga per segmento: codice operatore,
   data, inizio, fine, tipo `lavoro`/`pausa`; ore locali della sede; 24:00 o 00:00 come fine = mezzanotte).
2. `POST S/shift-imports?coverage_start&coverage_end` con il file grezzo (al piu 2 MB e 5.000 righe): il file
   si legge NELLA RICHIESTA, in memoria, e NON si conserva (solo l'impronta SHA-256); nasce un lotto
   `anteprima` con le righe minime (operatore risolto, giorno, tipo, ore, errori). Il perimetro e la sede
   del percorso e il periodo dichiarato (al piu 62 giorni, da oggi): TUTTO cio che c'e nel perimetro si
   sostituisce (D10): chi ha turni nel perimetro e non compare nel file li perde (avviso in anteprima,
   revisione vuota alla conferma); nessun turno inventato. Un'anteprima nuova della stessa sede supera le
   precedenti aperte.
3. `GET S/shift-imports/{id}`: stato, errori (righe e codici), variazioni previste (nuovo, sostituito,
   tolto) e `stale` se nel frattempo i turni del perimetro sono cambiati.
4. `POST S/shift-imports/{id}/confirm` con `base` (l'impronta mostrata in anteprima) e `accept_removals`:
   sotto il lock della sede (DAT-020, lo stesso di turni manuali e trasferimenti) si ricalcola TUTTO dalle
   righe salvate e dallo stato attuale; se l'impronta delle revisioni correnti del perimetro e cambiata, o
   una riga ora non e piu valida, 409 `anteprima_superata` (HCM-08:129: un'anteprima vecchia non
   sovrascrive). Errori presenti: 422 `import_con_errori`. Turni tolti senza `accept_removals`: 422
   `rimozioni_da_accettare`. Poi, in una transazione: lotto `confermato`, nuove revisioni `import` (che
   prevalgono su import precedenti e modifiche manuali, con lo storico: REQ-STA-015), righe di anteprima
   cancellate. Fuori dal perimetro (altre sedi, altri giorni) nulla cambia. Conferma ripetuta: stesso esito.

Una riga con errore blocca la conferma (validazione bloccante, REQ-CFG-008). Codici di riga:
`codice_mancante`, `operatore_sconosciuto` (inesistente, di un'altra azienda o non della sede in quel giorno:
stessa risposta), `operatore_non_attivo`, `data_non_valida`, `fuori_periodo`, `ora_non_valida`,
`ora_inesistente`, `tipo_non_valido`, `formula_non_ammessa`, `troppi_segmenti`, `sede_non_effettiva` e quelli
di `turni.normalizza` (`fine_prima_inizio`, `lavori_sovrapposti`, `pause_sovrapposte`, `pausa_fuori_lavoro`,
`pausa_al_bordo`).

Audit (codici e UUID, mai nomi o contenuto del file): `turni.import_anteprima`, `turni.import_conferma`.
"""

from __future__ import annotations

import hashlib
import re
import uuid
import zoneinfo
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import account, contesto, identita, rivalutazione, sedi, xlsx
from hcm_backend.turni import (
    CH_TURNI,
    FINESTRA_MASSIMA,
    GIORNI_AVANTI,
    M_FINESTRA,
    M_GIORNO,
    SEGMENTI_MASSIMI,
    SegmentiNonValidi,
    Segmento,
    ServizioTurni,
    Tipo,
    confini_giorno,
    intervalli_effettivi,
    istante_locale,
    normalizza,
)

A_ANTEPRIMA = "turni.import_anteprima"
A_CONFERMA = "turni.import_conferma"
A_LETTURA = "turni.import_lettura"
A_MODELLO = "turni.import_modello"
TIPO_LOTTO = "shift_import_batch"

MAX_BYTE = 2 * 1024 * 1024  # D9, provvisorio
MAX_RIGHE = 5000  # D9, provvisorio (righe di dati)
DURATA_ANTEPRIMA = timedelta(hours=24)
MAX_ERRORI_MOSTRATI = 200

# errori di file e di richiesta (422, campo `file` o `coverage_end`)
E_INTESTAZIONE = "intestazione_mancante"
E_VUOTO = "file_vuoto"
# conflitti e conferma
M_LOTTO_NON_TROVATO = "importazione_non_disponibile"
M_SUPERATA = "anteprima_superata"
M_SCADUTA = "anteprima_scaduta"
M_CON_ERRORI = "import_con_errori"
M_RIMOZIONI = "rimozioni_da_accettare"

R_CODICE = "codice_mancante"
R_SCONOSCIUTO = "operatore_sconosciuto"
R_NON_ATTIVO = "operatore_non_attivo"
R_DATA = "data_non_valida"
R_FUORI = "fuori_periodo"
R_ORA = "ora_non_valida"
R_TIPO = "tipo_non_valido"
R_FORMULA = "formula_non_ammessa"
R_TROPPI = "troppi_segmenti"
R_SEDE = "sede_non_effettiva"

NOME_MODELLO = "modello-turni.xlsx"
INTESTAZIONI_MODELLO = ("Codice operatore", "Data", "Inizio", "Fine", "Tipo")
_ESEMPIO = (
    ("OP001", "2027-01-11", "08:00", "13:00", "lavoro"),
    ("OP001", "2027-01-11", "10:30", "10:45", "pausa"),
    ("OP001", "2027-01-11", "15:00", "19:00", "lavoro"),
)
_SINONIMI: dict[str, tuple[str, ...]] = {
    "codice": ("codice operatore", "codice", "operatore", "matricola"),
    "data": ("data", "giorno"),
    "inizio": ("inizio", "ora inizio", "dalle"),
    "fine": ("fine", "ora fine", "alle"),
    "tipo": ("tipo",),
}
_ORA_TESTO = re.compile(r"^([0-9]{1,2})[:.]([0-9]{2})(?:[:.]00)?$")
_DATA_ISO = re.compile(r"^([0-9]{4})-([0-9]{1,2})-([0-9]{1,2})$")
_DATA_IT = re.compile(r"^([0-9]{1,2})[/.-]([0-9]{1,2})[/.-]([0-9]{4})$")

Azione = Literal["nuovo", "sostituito", "tolto"]
Stato = Literal["anteprima", "confermato", "superato"]


class AnteprimaSuperata(account.ConflittoRisorsa):
    voce = (M_SUPERATA, "I turni della sede sono cambiati dopo l'anteprima: caricare di nuovo il file")


class AnteprimaScaduta(account.ConflittoRisorsa):
    voce = (M_SCADUTA, "L'anteprima e scaduta: caricare di nuovo il file")


# --- Lettura del file (pura) ---------------------------------------------------------------------------


@dataclass
class RigaFile:
    """Una riga di dati del file, gia convertita. `codice` resta solo in memoria (mai salvato)."""

    numero: int
    codice: str | None
    giorno: date | None
    tipo: Tipo | None
    inizio: str | None
    fine: str | None
    errori: list[str] = field(default_factory=list)
    operatore: uuid.UUID | None = None
    riga: int = 0  # riga del foglio, per i messaggi (formato standard: = numero)
    colonna: str | None = None  # colonna del foglio (formato a calendario)


def _norm(v: xlsx.Valore) -> str:
    return " ".join(str(v).replace("_", " ").lower().split()) if isinstance(v, str) else ""


def _colonne(intestazione: Sequence[xlsx.Valore]) -> dict[str, int] | None:
    trovate: dict[str, int] = {}
    for i, v in enumerate(intestazione):
        testo = _norm(v)
        for campo, sinonimi in _SINONIMI.items():
            if testo in sinonimi and campo not in trovate:
                trovate[campo] = i
    obbligatori = ("codice", "data", "inizio", "fine")
    return trovate if all(c in trovate for c in obbligatori) else None


def converti_data(v: xlsx.Valore, data1904: bool) -> date | None:
    """Data da numero seriale Excel (intero) o da testo `AAAA-MM-GG` / `GG/MM/AAAA`."""
    try:
        if isinstance(v, float) and not isinstance(v, bool):
            if v != int(v) or not 1 <= v <= 2958465:
                return None
            base = date(1904, 1, 1) if data1904 else date(1899, 12, 30)
            return base + timedelta(days=int(v))
        if isinstance(v, str):
            if m := _DATA_ISO.match(v):
                return date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if m := _DATA_IT.match(v):
                return date(int(m.group(3)), int(m.group(2)), int(m.group(1)))
    except (ValueError, OverflowError):
        return None
    return None


def converti_ora(v: xlsx.Valore, fine: bool) -> str | None:
    """`HH:MM` da frazione di giorno Excel o da testo `H:MM`/`HH.MM`. Per la fine `24:00` e `00:00` valgono
    mezzanotte a fine giornata (i turni notturni non sono ammessi: arrivano con M06)."""
    minuti: int | None = None
    if isinstance(v, float) and not isinstance(v, bool):
        if 0 <= v <= 1:
            minuti = round(v * 1440)
    elif isinstance(v, str) and (m := _ORA_TESTO.match(v)):
        ore, mm = int(m.group(1)), int(m.group(2))
        if mm < 60 and (ore < 24 or (ore == 24 and mm == 0)):
            minuti = ore * 60 + mm
    if minuti is None:
        return None
    if fine and minuti in (0, 1440):
        return "24:00"
    if minuti >= 1440:
        return None
    return f"{minuti // 60:02d}:{minuti % 60:02d}"


def converti_tipo(v: xlsx.Valore) -> Tipo | None:
    if v is None or v == "":
        return "lavoro"
    testo = _norm(v)
    if testo == "lavoro":
        return "lavoro"
    if testo == "pausa":
        return "pausa"
    return None


def converti_codice(v: xlsx.Valore) -> str | None:
    if isinstance(v, float) and not isinstance(v, bool) and v == int(v) and v >= 0:
        return str(int(v))
    if isinstance(v, str) and v:
        return v
    return None


def leggi_file(dati: bytes) -> list[RigaFile]:
    """Righe del modello standard: prima riga non vuota = intestazione (nomi delle colonne, in qualsiasi
    ordine), poi una riga per segmento. Solleva `xlsx.XlsxNonValido` per i difetti del file."""
    foglio = xlsx.leggi(dati, MAX_RIGHE + 1)
    if not foglio.righe:
        raise xlsx.XlsxNonValido(E_VUOTO)
    colonne = _colonne(foglio.righe[0].celle)
    if colonne is None:
        raise xlsx.XlsxNonValido(E_INTESTAZIONE)
    if len(foglio.righe) == 1:
        raise xlsx.XlsxNonValido(E_VUOTO)

    def cella(riga: xlsx.Riga, campo: str) -> xlsx.Valore:
        i = colonne.get(campo)
        return riga.celle[i] if i is not None and i < len(riga.celle) else None

    esito: list[RigaFile] = []
    for riga in foglio.righe[1:]:
        valori = {c: cella(riga, c) for c in _SINONIMI}
        errori: list[str] = []
        if any(v is xlsx.FORMULA for v in valori.values()):
            esito.append(RigaFile(riga.numero, None, None, None, None, None, [R_FORMULA], riga=riga.numero))
            continue
        codice = converti_codice(valori["codice"])
        giorno = converti_data(valori["data"], foglio.data1904)
        tipo = converti_tipo(valori["tipo"])
        inizio = converti_ora(valori["inizio"], fine=False)
        fine = converti_ora(valori["fine"], fine=True)
        if codice is None:
            errori.append(R_CODICE)
        if giorno is None:
            errori.append(R_DATA)
        if inizio is None or fine is None:
            errori.append(R_ORA)
        if tipo is None:
            errori.append(R_TIPO)
        esito.append(RigaFile(riga.numero, codice, giorno, tipo, inizio, fine, errori, riga=riga.numero))
    return esito


@dataclass(frozen=True)
class Letto:
    """Esito della lettura del file: righe convertite oppure il codice del rifiuto del file."""

    impronta: str
    righe: list[RigaFile] | str
    formato: tuple[uuid.UUID, int] | None = None  # formato proprio usato (W-CFG-008): id e versione


def analizza(
    dati: bytes | None,
    lettore: Callable[[bytes], list[RigaFile]] = leggi_file,
    formato: tuple[uuid.UUID, int] | None = None,
) -> Letto:
    """Lettura pura (nessun I/O): si chiama in un thread prima della transazione. `None` = corpo oltre il
    limite. `lettore` = modello standard o un formato proprio (`turni_formati.leggi_con_formato`)."""
    if dati is None:
        return Letto("", xlsx.E_TROPPO_GRANDE, formato)
    impronta = hashlib.sha256(dati).hexdigest()
    try:
        return Letto(impronta, lettore(dati), formato)
    except xlsx.XlsxNonValido as exc:
        return Letto(impronta, exc.codice, formato)


def modello() -> bytes:
    return xlsx.scrivi("Turni", [INTESTAZIONI_MODELLO, *_ESEMPIO])


# --- Piano (puro) ----------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Corrente:
    id: uuid.UUID
    revision_no: int
    segmenti: tuple[Segmento, ...]


@dataclass
class Piano:
    """Esito della validazione di un perimetro: errori per riga e, se non ce ne sono, le scritture."""

    errori: dict[int, list[str]]
    nuovi: dict[tuple[uuid.UUID, date], list[Segmento]]
    correnti: dict[tuple[uuid.UUID, date], Corrente]
    posizioni: dict[int, tuple[int, str | None]] = field(default_factory=dict)  # numero -> riga, colonna

    def variazioni(self) -> list[tuple[uuid.UUID, date, Azione, Corrente | None, list[Segmento]]]:
        esito: list[tuple[uuid.UUID, date, Azione, Corrente | None, list[Segmento]]] = []
        for chiave in sorted(set(self.nuovi) | set(self.correnti), key=lambda k: (k[1], str(k[0]))):
            dopo = self.nuovi.get(chiave, [])
            prima = self.correnti.get(chiave)
            if prima is None:
                if dopo:
                    esito.append((*chiave, "nuovo", None, dopo))
            elif list(prima.segmenti) != dopo:
                esito.append((*chiave, "tolto" if not dopo else "sostituito", prima, dopo))
        return esito

    def invariati(self) -> int:
        return sum(1 for k, c in self.correnti.items() if list(c.segmenti) == self.nuovi.get(k, []))


def minuti_lavoro(segmenti: Iterable[Segmento]) -> int:
    return sum(int((s.fine - s.inizio).total_seconds() // 60) for s in segmenti if s.tipo == "lavoro")


def valida_gruppo(
    righe: Sequence[RigaFile],
    giorno: date,
    fuso: zoneinfo.ZoneInfo,
    effettivi: Sequence[tuple[datetime, datetime]],
) -> tuple[list[Segmento] | None, dict[int, str]]:
    """Righe valide di UN operatore in UN giorno -> segmenti normalizzati, oppure errori per numero di riga.
    Ogni riga di lavoro deve stare per intero in una parte del giorno in cui l'operatore lavora per la
    sede."""
    if len(righe) > SEGMENTI_MASSIMI:
        return None, {r.numero: R_TROPPI for r in righe}
    errori: dict[int, str] = {}
    grezzi: list[tuple[Tipo, datetime, datetime]] = []
    for r in righe:
        assert r.tipo is not None and r.inizio is not None and r.fine is not None  # noqa: S101
        try:
            da, a = istante_locale(giorno, r.inizio, fuso), istante_locale(giorno, r.fine, fuso)
        except ValueError as exc:
            errori[r.numero] = str(exc)
            continue
        grezzi.append((r.tipo, da, a))
        if r.tipo == "lavoro" and da < a and not any(x <= da and a <= y for x, y in effettivi):
            errori[r.numero] = R_SEDE
    if errori:
        return None, errori
    try:
        return normalizza(grezzi), {}
    except SegmentiNonValidi as exc:
        return None, {righe[exc.indice].numero: exc.codice}


# --- Modelli API -----------------------------------------------------------------------------------------


class ErroreRiga(BaseModel):
    row: int = Field(description="Numero di riga del foglio (1 = prima riga)")
    column: str | None = Field(default=None, description="Colonna del foglio (formato a calendario)")
    code: str


class Variazione(BaseModel):
    operator_id: uuid.UUID
    service_date: date
    action: Azione
    work_minutes_before: int
    work_minutes_after: int


class Importazione(BaseModel):
    id: uuid.UUID
    site_id: uuid.UUID
    status: Stato
    coverage_start: date
    coverage_end: date
    timezone: str
    created_at: datetime
    expires_at: datetime
    confirmed_at: datetime | None
    row_count: int
    error_count: int
    mapping_id: uuid.UUID | None = Field(description="Formato proprio usato (null = modello standard)")
    mapping_version: int | None
    base: str = Field(
        description="Impronta dei turni del perimetro all'anteprima: da rimandare alla conferma"
    )
    stale: bool = Field(description="Vero se i turni del perimetro sono cambiati dopo l'anteprima")
    errors: list[ErroreRiga]
    errors_truncated: bool
    changes: list[Variazione]
    new_count: int
    replaced_count: int
    removed_count: int
    unchanged_count: int


class ConfermaImport(BaseModel):
    model_config = ConfigDict(extra="forbid")

    base: str = Field(pattern=r"^[0-9a-f]{64}$")
    accept_removals: bool = False


# --- Accesso ai dati -------------------------------------------------------------------------------------

_BLOCCA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_PER_CODICE = text(
    "SELECT id, lower(code), main_site_id, status FROM operator "
    "WHERE tenant_id = :t AND lower(code) = ANY(CAST(:codici AS text[])) FOR SHARE"
)
_PER_ID = text(
    "SELECT id, main_site_id, status FROM operator WHERE tenant_id = :t AND id = ANY(CAST(:ids AS uuid[])) "
    "FOR SHARE"
)
_ASSEGNAZIONI = text(
    "SELECT operator_id, lower(period), upper(period), destination_site_id FROM operator_site_assignment "
    "WHERE tenant_id = :t AND operator_id = ANY(CAST(:ids AS uuid[])) AND cancelled_at IS NULL "
    "AND period && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)')"
)
_CORRENTI = text(
    "SELECT r.id, r.operator_id, r.service_date, r.revision_no, s.kind, lower(s.period), upper(s.period) "
    "FROM shift_revision r LEFT JOIN shift_segment s "
    "ON s.tenant_id = r.tenant_id AND s.shift_revision_id = r.id "
    "WHERE r.tenant_id = :t AND r.site_id = :s AND r.service_date BETWEEN :da AND :a "
    "AND r.superseded_at IS NULL ORDER BY r.id, lower(s.period)"
)
_LOTTO_COLONNE = (
    "id, site_id, status, coverage_start, coverage_end, created_at, confirmed_at, row_count, error_count, "
    "base_digest, mapping_id, mapping_version"
)
_LOTTO = text(
    f"SELECT {_LOTTO_COLONNE} FROM shift_import_batch WHERE tenant_id = :t AND site_id = :s AND id = :i"  # noqa: S608
)
_LOTTO_BLOCCO = text(
    f"SELECT {_LOTTO_COLONNE} FROM shift_import_batch WHERE tenant_id = :t AND site_id = :s AND id = :i "  # noqa: S608
    "FOR UPDATE"
)
_RIGHE = text(
    "SELECT row_no, operator_id, service_date, kind, start_local, end_local, error_codes, sheet_row, "
    "sheet_col "
    "FROM shift_import_row WHERE tenant_id = :t AND batch_id = :i ORDER BY row_no"
)
_APERTE = text(
    "SELECT id FROM shift_import_batch WHERE tenant_id = :t AND site_id = :s AND status = 'anteprima' "
    "FOR UPDATE"
)
_SUPERA_LOTTO = text("UPDATE shift_import_batch SET status = 'superato' WHERE tenant_id = :t AND id = :i")
_CONFERMA_LOTTO = text(
    "UPDATE shift_import_batch SET status = 'confermato', confirmed_by = :by, confirmed_at = now() "
    "WHERE tenant_id = :t AND id = :i"
)
_TOGLI_RIGHE = text("DELETE FROM shift_import_row WHERE tenant_id = :t AND batch_id = :i")
_NUOVO_LOTTO = text(
    "INSERT INTO shift_import_batch (tenant_id, site_id, coverage_start, coverage_end, content_digest, "
    "base_digest, row_count, error_count, created_by, mapping_id, mapping_version) VALUES (:t, :s, :da, :a, "
    ":impronta, :base, :righe, :errori, :by, :formato, :versione) RETURNING id"
)
_NUOVA_RIGA = text(
    "INSERT INTO shift_import_row (tenant_id, batch_id, row_no, operator_id, service_date, kind, "
    "start_local, end_local, error_codes, sheet_row, sheet_col) "
    "VALUES (:t, :i, :n, :o, :g, :tipo, :da, :a, CAST(:errori AS text[]), :riga, :colonna)"
)
_ESITO_CONFERMA = text(
    "SELECT r.revision_no, r.operator_id, r.service_date, "
    "(SELECT count(*) FROM shift_segment s WHERE s.tenant_id = r.tenant_id AND s.shift_revision_id = r.id) "
    "FROM shift_revision r WHERE r.tenant_id = :t AND r.import_batch_id = :i"
)


def _impronta_base(correnti: dict[tuple[uuid.UUID, date], Corrente]) -> str:
    return hashlib.sha256(",".join(sorted(str(c.id) for c in correnti.values())).encode()).hexdigest()


class ServizioImportTurni:
    def __init__(self, turni: ServizioTurni) -> None:
        self.turni = turni
        self.engine, self.registro, self.orologio = turni.engine, turni.registro, turni.orologio

    async def _audit(
        self, conn: AsyncConnection, attore: identita.Attore, codice: str, lotto: uuid.UUID, sede: uuid.UUID
    ) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", lotto, [sede], oggetto=CH_TURNI, tipo=TIPO_LOTTO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    # -- piano: validazione di righe gia risolte contro lo stato attuale ---------------------------------

    async def _correnti(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, da: date, a: date
    ) -> dict[tuple[uuid.UUID, date], Corrente]:
        grezze: dict[uuid.UUID, tuple[uuid.UUID, date, int, list[Segmento]]] = {}
        for r in await conn.execute(_CORRENTI, {"t": attore.tenant_id, "s": sede, "da": da, "a": a}):
            voce = grezze.setdefault(r[0], (r[1], r[2], int(r[3]), []))
            if r[4] is not None:
                voce[3].append(Segmento(r[5], r[6], r[4]))
        return {(o, g): Corrente(i, n, tuple(segs)) for i, (o, g, n, segs) in grezze.items()}

    async def _piano(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        fuso: zoneinfo.ZoneInfo,
        da: date,
        a: date,
        righe: list[RigaFile],
    ) -> Piano:
        """Valida righe con `operatore` gia risolto (o con errori di lettura) contro operatori, assegnazioni
        e turni correnti di adesso. Nessuna scrittura."""
        errori: dict[int, list[str]] = {r.numero: list(r.errori) for r in righe if r.errori}
        ids = sorted({r.operatore for r in righe if r.operatore is not None and not r.errori}, key=str)
        operatori: dict[uuid.UUID, tuple[uuid.UUID, str]] = {}
        assegnazioni: dict[uuid.UUID, list[tuple[datetime, datetime, uuid.UUID]]] = defaultdict(list)
        if ids:
            for x in await conn.execute(_PER_ID, {"t": attore.tenant_id, "ids": ids}):
                operatori[x[0]] = (x[1], x[2])
            inizio, fine = confini_giorno(da, fuso)[0], confini_giorno(a, fuso)[1]
            for x in await conn.execute(
                _ASSEGNAZIONI, {"t": attore.tenant_id, "ids": ids, "da": inizio, "a": fine}
            ):
                assegnazioni[x[0]].append((x[1], x[2], x[3]))
        gruppi: dict[tuple[uuid.UUID, date], list[RigaFile]] = defaultdict(list)
        effettivi: dict[tuple[uuid.UUID, date], list[tuple[datetime, datetime]]] = {}
        for r in righe:
            if r.errori or r.operatore is None or r.giorno is None:
                continue
            if not da <= r.giorno <= a:
                errori[r.numero] = [R_FUORI]
                continue
            op = operatori.get(r.operatore)
            chiave = (r.operatore, r.giorno)
            if op is not None and chiave not in effettivi:
                effettivi[chiave] = intervalli_effettivi(
                    op[0], assegnazioni[r.operatore], confini_giorno(r.giorno, fuso), sede
                )
            if op is None or not effettivi.get(chiave):
                errori[r.numero] = [R_SCONOSCIUTO]
            elif op[1] != "attivo":
                errori[r.numero] = [R_NON_ATTIVO]
            else:
                gruppi[chiave].append(r)
        nuovi: dict[tuple[uuid.UUID, date], list[Segmento]] = {}
        for chiave, membri in gruppi.items():
            segmenti, errati = valida_gruppo(membri, chiave[1], fuso, effettivi[chiave])
            for numero, codice in errati.items():
                errori[numero] = [codice]
            if segmenti is not None:
                nuovi[chiave] = segmenti
        correnti = await self._correnti(conn, attore, sede, da, a)
        return Piano(errori, nuovi, correnti, {r.numero: (r.riga or r.numero, r.colonna) for r in righe})

    # -- periodo e lettura ---------------------------------------------------------------------------------

    def _periodo(self, sede: uuid.UUID, fuso: zoneinfo.ZoneInfo, da: date, a: date) -> None:
        oggi = self.orologio().astimezone(fuso).date()
        if a < da or (a - da).days >= FINESTRA_MASSIMA:
            raise account.RichiestaNonValida(M_FINESTRA, None, {sede}, CH_TURNI, "coverage_end")
        if not oggi <= da or a > oggi + timedelta(days=GIORNI_AVANTI):
            raise account.RichiestaNonValida(M_GIORNO, None, {sede}, CH_TURNI, "coverage_start")

    async def _risposta(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        lotto: Any,
        fuso: zoneinfo.ZoneInfo,
        piano: Piano | None,
    ) -> Importazione:
        errori: list[ErroreRiga] = []
        variazioni: list[Variazione] = []
        conteggi = {"nuovo": 0, "sostituito": 0, "tolto": 0}
        invariati = 0
        stale = False
        if piano is not None:
            posizioni = piano.posizioni

            def chiave(n: int) -> tuple[int, str, int]:
                riga, colonna = posizioni.get(n, (n, None))
                return (riga, colonna or "", n)

            for numero in sorted(piano.errori, key=chiave):
                riga, colonna = posizioni.get(numero, (numero, None))
                errori.extend(ErroreRiga(row=riga, column=colonna, code=c) for c in piano.errori[numero])
            if not piano.errori:
                for operatore, giorno, azione, prima, dopo in piano.variazioni():
                    conteggi[azione] += 1
                    variazioni.append(
                        Variazione(
                            operator_id=operatore,
                            service_date=giorno,
                            action=azione,
                            work_minutes_before=minuti_lavoro(prima.segmenti) if prima else 0,
                            work_minutes_after=minuti_lavoro(dopo),
                        )
                    )
                invariati = piano.invariati()
            stale = _impronta_base(piano.correnti) != lotto[9]
        elif lotto[2] == "confermato":
            for numero, _operatore, _giorno, n_segmenti in await conn.execute(
                _ESITO_CONFERMA, {"t": attore.tenant_id, "i": lotto[0]}
            ):
                conteggi["nuovo" if numero == 1 else "tolto" if n_segmenti == 0 else "sostituito"] += 1
        return Importazione(
            id=lotto[0],
            site_id=lotto[1],
            status=lotto[2],
            coverage_start=lotto[3],
            coverage_end=lotto[4],
            timezone=str(fuso),
            created_at=lotto[5],
            expires_at=lotto[5] + DURATA_ANTEPRIMA,
            confirmed_at=lotto[6],
            row_count=lotto[7],
            error_count=lotto[8],
            mapping_id=lotto[10],
            mapping_version=lotto[11],
            base=lotto[9],
            stale=stale,
            errors=errori[:MAX_ERRORI_MOSTRATI],
            errors_truncated=len(errori) > MAX_ERRORI_MOSTRATI,
            changes=variazioni,
            new_count=conteggi["nuovo"],
            replaced_count=conteggi["sostituito"],
            removed_count=conteggi["tolto"],
            unchanged_count=invariati,
        )

    async def _righe_salvate(
        self, conn: AsyncConnection, attore: identita.Attore, lotto: uuid.UUID
    ) -> list[RigaFile]:
        return [
            RigaFile(r[0], None, r[2], r[3], r[4], r[5], list(r[6]), r[1], r[7] or r[0], r[8])
            for r in await conn.execute(_RIGHE, {"t": attore.tenant_id, "i": lotto})
        ]

    async def modello(self, sede: sedi.SedeAttiva) -> bytes:
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_MODELLO, TIPO_LOTTO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self.turni._consentito(attore, sede.site_id)
        return modello()

    async def leggi(self, sede: sedi.SedeAttiva, lotto_id: uuid.UUID) -> Importazione:
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_LETTURA, TIPO_LOTTO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self.turni._consentito(attore, sede.site_id)
            lotto = (
                await conn.execute(_LOTTO, {"t": attore.tenant_id, "s": sede.site_id, "i": lotto_id})
            ).one_or_none()
            if lotto is None:
                raise account.NonTrovato(M_LOTTO_NON_TROVATO, None, {sede.site_id}, CH_TURNI)
            fuso = await self.turni._fuso(conn, attore, sede.site_id)
            piano = None
            if lotto[2] == "anteprima":
                righe = await self._righe_salvate(conn, attore, lotto_id)
                piano = await self._piano(conn, attore, sede.site_id, fuso, lotto[3], lotto[4], righe)
            return await self._risposta(conn, attore, lotto, fuso, piano)

    # -- scritture (nella transazione del chiamante, dopo `sedi.verifica_in`) -----------------------------

    async def anteprima(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        da: date,
        a: date,
        letto: Letto,
    ) -> Importazione:
        """`letto` = esito di `analizza`, fatto PRIMA della transazione e fuori dal lock (in un thread): qui
        prima il permesso, poi il periodo e i rifiuti del file, poi il lock di sede."""
        self.turni._consentito(attore, sede)
        fuso = await self.turni._fuso(conn, attore, sede)
        self._periodo(sede, fuso, da, a)
        if isinstance(letto.righe, str):
            raise account.RichiestaNonValida(letto.righe, None, {sede}, CH_TURNI, "file")
        righe = letto.righe
        await conn.execute(_BLOCCA, {"chiave": f"trasferimenti:{attore.tenant_id}:{sede}"})
        for r in righe:
            # fuori periodo PRIMA di cercare il codice: l'esito di una riga non dipende dall'esistenza di un
            # operatore di un'altra sede (nessun oracolo sui codici, HCM-08:137)
            if not r.errori and r.giorno is not None and not da <= r.giorno <= a:
                r.errori.append(R_FUORI)
        codici = sorted({r.codice.lower() for r in righe if r.codice and not r.errori})
        per_codice: dict[str, uuid.UUID] = {}
        if codici:
            for x in await conn.execute(_PER_CODICE, {"t": attore.tenant_id, "codici": codici}):
                per_codice[x[1]] = x[0]
        for r in righe:
            if r.errori or r.codice is None:
                continue
            r.operatore = per_codice.get(r.codice.lower())
            if r.operatore is None:
                r.errori.append(R_SCONOSCIUTO)
        piano = await self._piano(conn, attore, sede, fuso, da, a, righe)
        for aperta in (await conn.execute(_APERTE, {"t": attore.tenant_id, "s": sede})).scalars().all():
            await conn.execute(_SUPERA_LOTTO, {"t": attore.tenant_id, "i": aperta})
            await conn.execute(_TOGLI_RIGHE, {"t": attore.tenant_id, "i": aperta})
        lotto_id = (
            await conn.execute(
                _NUOVO_LOTTO,
                {
                    "t": attore.tenant_id,
                    "s": sede,
                    "da": da,
                    "a": a,
                    "impronta": letto.impronta,
                    "base": _impronta_base(piano.correnti),
                    "righe": len(righe),
                    "errori": len(piano.errori),
                    "by": attore.account_id,
                    "formato": letto.formato[0] if letto.formato else None,
                    "versione": letto.formato[1] if letto.formato else None,
                },
            )
        ).scalar_one()
        valori = []
        for r in righe:
            errati = piano.errori.get(r.numero, [])
            valori.append(
                {
                    "t": attore.tenant_id,
                    "i": lotto_id,
                    "n": r.numero,
                    # operatore non risolto in questa sede: non resta legato al lotto (nessun legame fra sedi)
                    "o": None if R_SCONOSCIUTO in errati else r.operatore,
                    "g": r.giorno,
                    "tipo": r.tipo,
                    "da": r.inizio,
                    "a": r.fine,
                    "errori": errati,
                    "riga": r.riga or r.numero,
                    "colonna": r.colonna,
                }
            )
        if valori:
            await conn.execute(_NUOVA_RIGA, valori)  # in blocco (executemany)
        await self._audit(conn, attore, A_ANTEPRIMA, lotto_id, sede)
        lotto = (await conn.execute(_LOTTO, {"t": attore.tenant_id, "s": sede, "i": lotto_id})).one()
        return await self._risposta(conn, attore, lotto, fuso, piano)

    async def conferma(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        lotto_id: uuid.UUID,
        dati: ConfermaImport,
    ) -> Importazione:
        self.turni._consentito(attore, sede)
        await conn.execute(_BLOCCA, {"chiave": f"trasferimenti:{attore.tenant_id}:{sede}"})
        fuso = await self.turni._fuso(conn, attore, sede)
        lotto = (
            await conn.execute(_LOTTO_BLOCCO, {"t": attore.tenant_id, "s": sede, "i": lotto_id})
        ).one_or_none()
        if lotto is None:
            raise account.NonTrovato(M_LOTTO_NON_TROVATO, None, {sede}, CH_TURNI)
        if lotto[2] == "confermato":
            return await self._risposta(conn, attore, lotto, fuso, None)  # conferma ripetuta: stesso esito
        if lotto[2] == "superato" or dati.base != lotto[9]:
            raise AnteprimaSuperata(M_SUPERATA, lotto_id, {sede}, CH_TURNI)
        if (
            lotto[3] < self.orologio().astimezone(fuso).date()
        ):  # il periodo e iniziato: il passato non si riscrive
            raise AnteprimaScaduta(M_SCADUTA, lotto_id, {sede}, CH_TURNI)
        scaduta = (
            await conn.execute(text("SELECT now() > :scade"), {"scade": lotto[5] + DURATA_ANTEPRIMA})
        ).scalar_one()  # orologio del database, lo stesso di `created_at`
        if scaduta:
            raise AnteprimaScaduta(M_SCADUTA, lotto_id, {sede}, CH_TURNI)
        if lotto[8] > 0:
            raise account.RichiestaNonValida(M_CON_ERRORI, lotto_id, {sede}, CH_TURNI, "errors")
        righe = await self._righe_salvate(conn, attore, lotto_id)
        piano = await self._piano(conn, attore, sede, fuso, lotto[3], lotto[4], righe)
        if piano.errori or _impronta_base(piano.correnti) != lotto[9]:
            raise AnteprimaSuperata(M_SUPERATA, lotto_id, {sede}, CH_TURNI)
        variazioni = piano.variazioni()
        if any(v[2] == "tolto" for v in variazioni) and not dati.accept_removals:
            raise account.RichiestaNonValida(M_RIMOZIONI, lotto_id, {sede}, CH_TURNI, "accept_removals")
        await conn.execute(_CONFERMA_LOTTO, {"t": attore.tenant_id, "i": lotto_id, "by": attore.account_id})
        for operatore, giorno, _azione, prima, dopo in variazioni:
            await self.turni._scrivi(
                conn,
                attore,
                sede,
                operatore,
                giorno,
                1 if prima is None else prima.revision_no + 1,
                None if prima is None else prima.id,
                dopo,
                lotto=lotto_id,
            )
        await conn.execute(_TOGLI_RIGHE, {"t": attore.tenant_id, "i": lotto_id})
        await self._audit(conn, attore, A_CONFERMA, lotto_id, sede)
        # il turno reale si registra sempre; le visite incompatibili restano confermate, segnalate (W-VIS-001)
        await rivalutazione.turni_cambiati(
            conn,
            attore,
            sede,
            "import_turni",
            lotto_id,
            self.orologio(),
            fuso,
            [(v[0], v[1]) for v in variazioni],
        )
        lotto = (await conn.execute(_LOTTO, {"t": attore.tenant_id, "s": sede, "i": lotto_id})).one()
        return await self._risposta(conn, attore, lotto, fuso, None)
