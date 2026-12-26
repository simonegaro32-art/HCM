"""Turni spezzati e pause, revisioni manuali (W-STA-005; REQ-STA-005, CA-STA-005-01, TV-STA-005, GX-STA-005,
BR-RES-002; HCM-08 r.131-132 `S/shifts`).

HCM-07 DAT-010 (`shift_revision`, `shift_segment`), DAT-004, migrazione 0036; PER-030
`operativo.turni.importare` («Importare turni e modificarli», D `A*`, A `S`, O `-`).

Rotte `S` (`/tenants/{t}/sites/{s}/shifts...`): guardia di sede (ambito 404 uniforme, contesto 409, Operatore
403) e il gestore RILEGGE ambito e contesto nella PROPRIA transazione (`sedi.verifica_in`).

Modello:
- Un turno e il piano di UN operatore in UN giorno di servizio (data LOCALE della sede) in UNA sede. Gli orari
  arrivano come ore locali `HH:MM` della sede (fine `24:00` = mezzanotte successiva; nessun turno a cavallo
  della mezzanotte in M05) e si salvano come `timestamptz` semiaperti `[inizio, fine)` (DAT-004). Un'ora che
  non esiste per il passaggio all'ora legale e rifiutata (`ora_inesistente`); un'ora ripetuta al ritorno
  all'ora solare vale la PRIMA occorrenza.
- Segmenti in ingresso: `lavoro` (anche piu d'uno: turno spezzato o mezza giornata) e `pausa` (BR-RES-002:
  pause dall'Excel o aggiunte a mano, MAI posizionate dal sistema). I lavori non si sovrappongono (adiacenti
  = un unico intervallo); ogni pausa sta STRETTAMENTE dentro un intervallo di lavoro (una pausa al bordo
  sarebbe un orario diverso, una pausa nella lacuna fra due intervalli non e una pausa). La normalizzazione
  toglie le pause dal lavoro: si salvano segmenti `lavoro` e `pausa` non sovrapposti.
- Revisioni: `POST S/shifts` crea la PRIMA revisione di operatore, giorno e sede (ce n'e gia una: 409
  `turno_esistente`); `PATCH S/shifts/{id}` crea una NUOVA revisione che sostituisce `{id}`, solo se `{id}` e
  ancora la corrente (altrimenti 409 `revisione_superata`: concorrenza ottimistica, nessuna scrittura persa).
  Segmenti identici alla corrente = nessuna scrittura. Una revisione senza segmenti e un giorno esplicitamente
  senza turno. Nessuna revisione si cancella: lo storico si legge con `include_superseded`.
- Nessun turno inferito (CA-STA-005-01): un giorno senza revisione non ha turno; nessun orario standard.
- Solo giorni da OGGI (giorno locale della sede) a `GIORNI_AVANTI` in avanti: il passato non si riscrive.
- Sede effettiva (HCM-07 DAT-010, W-STA-002): ogni segmento deve cadere dove l'operatore lavora per la
  sede del percorso (sede principale fuori dai trasferimenti, destinazione durante un trasferimento);
  altrimenti 409 `sede_non_effettiva`. Un operatore che nel giorno non lavora mai per la sede e come
  inesistente (404 uniforme `operatore_non_disponibile`). Operatore non attivo: 422 `operatore_non_attivo`.
- Concorrenza (DAT-020): lock consultivo per (azienda, sede), lo STESSO dei trasferimenti (e dell'import di
  W-STA-003), poi l'operatore `FOR SHARE`.

Oracolo (CA-STA-005-01, GX-STA-005): `attivita_ammessa` e vera solo se l'attivita sta per intero in UN
segmento di lavoro: una visita che attraversa una pausa o la lacuna di un turno spezzato, o che termina
nella pausa o oltre la fine del turno, e esclusa. Lo usera la fattibilita entro il turno (W-STA-016) e il
motore (M06).

Dati: audit con soli codici e UUID (mai nomi), nessun dato personale nei messaggi d'errore.
"""

from __future__ import annotations

import dataclasses
import uuid
import zoneinfo
from collections.abc import AsyncIterator, Iterable, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from hcm_backend import account, audit, contesto, identita, permessi, sedi
from hcm_backend.realtime import Sessione

CH_TURNI = "operativo.turni.importare"  # PER-030 «Importare turni e modificarli» (D `A*`, A `S`, O `-`)
A_ELENCO = "turni.elenco"
A_CREA = "turni.crea"
A_MODIFICA = "turni.modifica"
TIPO = "shift_revision"

M_TURNO_NON_TROVATO = "turno_non_disponibile"
M_OPERATORE_NON_TROVATO = "operatore_non_disponibile"
M_TURNO_ESISTENTE = "turno_esistente"
M_REVISIONE_SUPERATA = "revisione_superata"
M_SEDE_NON_EFFETTIVA = "sede_non_effettiva"
M_OPERATORE_NON_ATTIVO = "operatore_non_attivo"
M_GIORNO = "giorno_non_ammesso"
M_FINESTRA = "finestra_non_valida"
M_STATO = "stato_cambiato"

SEGMENTI_MASSIMI = 12
GIORNI_AVANTI = 400  # orizzonte delle revisioni manuali (limite di sanita: oltre un anno di piano)
FINESTRA_MASSIMA = 62  # giorni per richiesta di elenco
ORA = r"^(?:[01]\d|2[0-3]):[0-5]\d$"
ORA_FINE = r"^(?:(?:[01]\d|2[0-3]):[0-5]\d|24:00)$"
Tipo = Literal["lavoro", "pausa"]
Origine = Literal["manuale", "import"]


class TurnoEsistente(account.ConflittoRisorsa):
    voce = (M_TURNO_ESISTENTE, "Esiste gia un turno per l'operatore in quel giorno: modificare la revisione")


class RevisioneSuperata(account.ConflittoRisorsa):
    voce = (M_REVISIONE_SUPERATA, "Il turno e stato modificato nel frattempo: ricaricare")


class SedeNonEffettiva(account.ConflittoRisorsa):
    voce = (M_SEDE_NON_EFFETTIVA, "In quegli orari l'operatore non lavora per questa sede")


# --- Regole pure ---------------------------------------------------------------------------------------


class SegmentiNonValidi(ValueError):
    """Errore di normalizzazione: codice fisso e indice del segmento in ingresso (mai i valori)."""

    def __init__(self, codice: str, indice: int) -> None:
        super().__init__(codice)
        self.codice, self.indice = codice, indice


@dataclass(frozen=True, order=True)
class Segmento:
    inizio: datetime
    fine: datetime
    tipo: Tipo


def istante_locale(giorno: date, ora: str, fuso: zoneinfo.ZoneInfo) -> datetime:
    """`HH:MM` locale del giorno nel fuso della sede -> istante UTC. `24:00` = mezzanotte del giorno dopo.
    Un'ora che non esiste (passaggio all'ora legale) solleva `ValueError('ora_inesistente')`; un'ora ripetuta
    (ritorno all'ora solare) vale la prima occorrenza (`fold=0`)."""
    if ora == "24:00":
        giorno, ora = giorno + timedelta(days=1), "00:00"
    ore, minuti = (int(x) for x in ora.split(":"))
    ingenuo = datetime.combine(giorno, time(ore, minuti))
    locale = ingenuo.replace(tzinfo=fuso, fold=0)
    utc = locale.astimezone(UTC)
    if utc.astimezone(fuso).replace(tzinfo=None) != ingenuo:
        raise ValueError("ora_inesistente")
    return utc


def normalizza(ingresso: Sequence[tuple[Tipo, datetime, datetime]]) -> list[Segmento]:
    """Segmenti in ingresso (tipo, inizio, fine) -> segmenti salvati: lavori uniti se adiacenti, pause tolte
    dal lavoro; ordinati e non sovrapposti. Solleva `SegmentiNonValidi` con il primo errore."""
    for i, (_, da, a) in enumerate(ingresso):
        if not da < a:
            raise SegmentiNonValidi("fine_prima_inizio", i)
    lavori = sorted((da, a, i) for i, (t, da, a) in enumerate(ingresso) if t == "lavoro")
    pause = sorted((da, a, i) for i, (t, da, a) in enumerate(ingresso) if t == "pausa")
    if pause and not lavori:
        raise SegmentiNonValidi("pausa_fuori_lavoro", pause[0][2])
    uniti: list[list[datetime]] = []
    for da, a, i in lavori:
        if uniti and da < uniti[-1][1]:
            raise SegmentiNonValidi("lavori_sovrapposti", i)
        if uniti and da == uniti[-1][1]:
            uniti[-1][1] = a  # adiacenti: un unico intervallo di lavoro
        else:
            uniti.append([da, a])
    for k in range(1, len(pause)):
        if pause[k][0] < pause[k - 1][1]:
            raise SegmentiNonValidi("pause_sovrapposte", pause[k][2])
    per_lavoro: list[list[tuple[datetime, datetime]]] = [[] for _ in uniti]
    for da, a, i in pause:
        contenitore = next((k for k, (wa, wb) in enumerate(uniti) if wa <= da and a <= wb), None)
        if contenitore is None:
            raise SegmentiNonValidi("pausa_fuori_lavoro", i)
        wa, wb = uniti[contenitore]
        if da == wa or a == wb:
            raise SegmentiNonValidi("pausa_al_bordo", i)
        per_lavoro[contenitore].append((da, a))
    esito: list[Segmento] = []
    for (wa, wb), interne in zip(uniti, per_lavoro, strict=True):
        cursore = wa
        for da, a in interne:  # gia ordinate e non sovrapposte
            if da > cursore:
                esito.append(Segmento(cursore, da, "lavoro"))
            esito.append(Segmento(da, a, "pausa"))
            cursore = a
        esito.append(Segmento(cursore, wb, "lavoro"))
    return esito


def attivita_ammessa(segmenti: Iterable[Segmento], inizio: datetime, fine: datetime) -> bool:
    """Oracolo di CA-STA-005-01 / GX-STA-005: l'attivita `[inizio, fine)` sta per intero in UN segmento di
    lavoro. Esclusa se attraversa una pausa o la lacuna di un turno spezzato, se termina in una pausa o oltre
    il turno; nessun turno = nessuna attivita (mai un turno standard inferito)."""
    if not inizio < fine:
        raise ValueError("intervallo vuoto")
    return any(s.tipo == "lavoro" and s.inizio <= inizio and fine <= s.fine for s in segmenti)


def senza_assenze(
    segmenti: Iterable[Segmento], assenze: Iterable[tuple[datetime, datetime | None]]
) -> tuple[Segmento, ...]:
    """I segmenti del turno senza le parti coperte da un'assenza `[da, a)` (a None = senza fine). Pura."""
    restano = list(segmenti)
    for da, a in assenze:
        nuovi: list[Segmento] = []
        for s in restano:
            if s.fine <= da or (a is not None and a <= s.inizio):
                nuovi.append(s)
                continue
            if s.inizio < da:
                nuovi.append(dataclasses.replace(s, fine=da))
            if a is not None and a < s.fine:
                nuovi.append(dataclasses.replace(s, inizio=a))
        restano = nuovi
    return tuple(sorted(restano, key=lambda s: (s.inizio, s.fine)))


def intervalli_effettivi(
    sede_principale: uuid.UUID,
    assegnazioni: Iterable[tuple[datetime, datetime, uuid.UUID]],
    giorno: tuple[datetime, datetime],
    sede: uuid.UUID,
) -> list[tuple[datetime, datetime]]:
    """Parti del giorno `[da, a)` in cui l'operatore lavora per `sede` (W-STA-002): la destinazione durante
    un'assegnazione non annullata (al piu una per istante: vincolo di esclusione), altrimenti la sede
    principale. Intervalli contigui uniti."""
    inizio, fine = giorno
    pezzi: list[tuple[datetime, datetime, uuid.UUID]] = []
    cursore = inizio
    for da, a, dest in sorted(assegnazioni):
        da, a = max(da, inizio), min(a, fine)
        if not da < a:
            continue
        if cursore < da:
            pezzi.append((cursore, da, sede_principale))
        pezzi.append((da, a, dest))
        cursore = a
    if cursore < fine:
        pezzi.append((cursore, fine, sede_principale))
    esito: list[tuple[datetime, datetime]] = []
    for da, a, s in pezzi:
        if s != sede:
            continue
        if esito and esito[-1][1] == da:
            esito[-1] = (esito[-1][0], a)
        else:
            esito.append((da, a))
    return esito


# --- Modelli -----------------------------------------------------------------------------------------


class SegmentoIngresso(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Tipo
    start: str = Field(pattern=ORA, description="Ora locale della sede, HH:MM")
    end: str = Field(pattern=ORA_FINE, description="Ora locale della sede, HH:MM (24:00 = mezzanotte)")


class NuovoTurno(BaseModel):
    """Corpo di `POST S/shifts`: prima revisione (manuale) di operatore e giorno nella sede del percorso."""

    model_config = ConfigDict(extra="forbid")

    operator_id: uuid.UUID
    service_date: date
    segments: list[SegmentoIngresso] = Field(max_length=SEGMENTI_MASSIMI)


class ModificaTurno(BaseModel):
    """Corpo di `PATCH S/shifts/{id}`: i segmenti della NUOVA revisione (sostituiscono tutti i precedenti;
    lista vuota = giorno senza turno). Pausa manuale = un segmento `pausa` in piu."""

    model_config = ConfigDict(extra="forbid")

    segments: list[SegmentoIngresso] = Field(max_length=SEGMENTI_MASSIMI)


class SegmentoPubblico(BaseModel):
    kind: Tipo
    starts_at: datetime
    ends_at: datetime
    local_start: str
    local_end: str


class Turno(BaseModel):
    id: uuid.UUID
    operator_id: uuid.UUID
    site_id: uuid.UUID
    service_date: date
    revision_no: int
    source_kind: Origine
    import_batch_id: uuid.UUID | None
    supersedes_id: uuid.UUID | None
    created_by: uuid.UUID
    created_at: datetime
    superseded_at: datetime | None
    current: bool
    work_minutes: int
    segments: list[SegmentoPubblico]


class ElencoTurni(BaseModel):
    items: list[Turno]
    window_from: date
    window_to: date
    timezone: str


# --- Accesso ai dati ---------------------------------------------------------------------------------

_VINCOLI_CONCORRENZA = frozenset(
    {"shift_revision_corrente_key", "shift_revision_numero_key", "shift_revision_supersedes_key"}
)
_BLOCCA = text("SELECT pg_advisory_xact_lock(hashtextextended(:chiave, 0))")
_FUSO = text("SELECT timezone FROM site WHERE tenant_id = :t AND id = :s")
_OPERATORE = text("SELECT main_site_id, status FROM operator WHERE tenant_id = :t AND id = :o FOR SHARE")
_ASSEGNAZIONI = text(
    "SELECT lower(period), upper(period), destination_site_id FROM operator_site_assignment "
    "WHERE tenant_id = :t AND operator_id = :o AND cancelled_at IS NULL "
    "AND period && tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)')"
)
_COLONNE = (
    "r.id, r.operator_id, r.site_id, r.service_date, r.revision_no, r.source_kind, r.import_batch_id, "
    "r.supersedes_id, r.created_by, r.created_at, r.superseded_at"
)
_PER_ID = text(
    f"SELECT {_COLONNE} FROM shift_revision r WHERE r.tenant_id = :t AND r.site_id = :s AND r.id = :i"  # noqa: S608
)
_PER_ID_BLOCCO = text(
    f"SELECT {_COLONNE} FROM shift_revision r WHERE r.tenant_id = :t AND r.site_id = :s AND r.id = :i "  # noqa: S608
    "FOR UPDATE"
)
_CORRENTE = text(
    "SELECT id FROM shift_revision WHERE tenant_id = :t AND operator_id = :o AND service_date = :g "
    "AND site_id = :s AND superseded_at IS NULL"
)
_ELENCO = text(
    f"SELECT {_COLONNE} FROM shift_revision r WHERE r.tenant_id = :t AND r.site_id = :s "  # noqa: S608
    "AND r.service_date BETWEEN :da AND :a "
    "AND (CAST(:o AS uuid) IS NULL OR r.operator_id = CAST(:o AS uuid)) "
    "AND (CAST(:storico AS boolean) OR r.superseded_at IS NULL) "
    "ORDER BY r.service_date, r.operator_id, r.revision_no"
)
_SEGMENTI = text(
    "SELECT shift_revision_id, kind, lower(period), upper(period) FROM shift_segment "
    "WHERE tenant_id = :t AND shift_revision_id = ANY(CAST(:ids AS uuid[])) ORDER BY lower(period)"
)
_SUPERA = text("UPDATE shift_revision SET superseded_at = now() WHERE tenant_id = :t AND id = :i")
_CREA = text(
    "INSERT INTO shift_revision (tenant_id, site_id, operator_id, service_date, revision_no, source_kind, "
    "import_batch_id, supersedes_id, created_by) "
    "VALUES (:t, :s, :o, :g, :n, :origine, :lotto, :prec, :by) RETURNING id"
)
_SEGMENTO = text(
    "INSERT INTO shift_segment (tenant_id, shift_revision_id, period, kind) "
    "VALUES (:t, :r, tstzrange(CAST(:da AS timestamptz), CAST(:a AS timestamptz), '[)'), :tipo)"
)


def _ora_locale(istante: datetime, giorno: date, fuso: zoneinfo.ZoneInfo) -> str:
    locale = istante.astimezone(fuso)
    if locale.date() > giorno and locale.time() == time.min:
        return "24:00"
    return locale.strftime("%H:%M")


def _turno(riga: Any, segmenti: list[Segmento], fuso: zoneinfo.ZoneInfo) -> Turno:
    giorno: date = riga[3]
    return Turno(
        id=riga[0],
        operator_id=riga[1],
        site_id=riga[2],
        service_date=giorno,
        revision_no=int(riga[4]),
        source_kind=riga[5],
        import_batch_id=riga[6],
        supersedes_id=riga[7],
        created_by=riga[8],
        created_at=riga[9],
        superseded_at=riga[10],
        current=riga[10] is None,
        work_minutes=sum(
            int((s.fine - s.inizio).total_seconds()) // 60 for s in segmenti if s.tipo == "lavoro"
        ),
        segments=[
            SegmentoPubblico(
                kind=s.tipo,
                starts_at=s.inizio,
                ends_at=s.fine,
                local_start=_ora_locale(s.inizio, giorno, fuso),
                local_end=_ora_locale(s.fine, giorno, fuso),
            )
            for s in segmenti
        ],
    )


def _inizio_giorno(giorno: date, fuso: zoneinfo.ZoneInfo) -> datetime:
    # Senza controllo di esistenza: nei fusi che cambiano ora a mezzanotte (la mezzanotte non esiste) `fold=0`
    # usa lo scarto di prima del cambio, cioe proprio l'istante del cambio = il primo istante del giorno.
    return datetime.combine(giorno, time.min).replace(tzinfo=fuso, fold=0).astimezone(UTC)


def confini_giorno(giorno: date, fuso: zoneinfo.ZoneInfo) -> tuple[datetime, datetime]:
    """Primo istante locale del giorno e del giorno dopo, in UTC (giorni di 23 o 25 ore compresi, anche
    nei fusi in cui la mezzanotte non esiste)."""
    return _inizio_giorno(giorno, fuso), _inizio_giorno(giorno + timedelta(days=1), fuso)


# --- Servizio ----------------------------------------------------------------------------------------


class ServizioTurni:
    def __init__(
        self, engine: AsyncEngine, registro: audit.RegistroAudit, orologio: account.Orologio
    ) -> None:
        self.engine, self.registro, self.orologio = engine, registro, orologio

    @asynccontextmanager
    async def scrittura(self, sessione: Sessione, azione: str) -> AsyncIterator[AsyncConnection]:
        """Transazione di una scrittura: audit di ogni negazione dopo il rollback e contesto RLS. Il gestore
        RILEGGE la sede con `sedi.verifica_in` su questa connessione prima di scrivere (TOCTOU)."""
        async with (
            account.registra_negazioni(self.registro, sessione, azione, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            yield conn

    @staticmethod
    def _consentito(attore: identita.Attore, sede: uuid.UUID) -> None:
        if not permessi.consentito(attore, CH_TURNI, sede):
            raise account.NonConsentito("permesso_negato", None, {sede}, CH_TURNI)

    async def _audit(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        codice: str,
        bersaglio: uuid.UUID,
        sede: uuid.UUID,
    ) -> None:
        evento = account.evento_audit(
            attore, codice, "consentito", bersaglio, [sede], oggetto=CH_TURNI, tipo=TIPO
        )
        if evento is not None:
            await self.registro.registra(evento, conn)

    @staticmethod
    async def _fuso(conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID) -> zoneinfo.ZoneInfo:
        riga = (await conn.execute(_FUSO, {"t": attore.tenant_id, "s": sede})).scalar_one()
        return zoneinfo.ZoneInfo(str(riga))

    @staticmethod
    async def _segmenti(
        conn: AsyncConnection, attore: identita.Attore, ids: list[uuid.UUID]
    ) -> dict[uuid.UUID, list[Segmento]]:
        esito: dict[uuid.UUID, list[Segmento]] = {i: [] for i in ids}
        if ids:
            for r in await conn.execute(_SEGMENTI, {"t": attore.tenant_id, "ids": ids}):
                esito[r[0]].append(Segmento(r[2], r[3], r[1]))
        return esito

    async def _leggi(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        revisione: uuid.UUID,
        fuso: zoneinfo.ZoneInfo,
    ) -> Turno:
        riga = (await conn.execute(_PER_ID, {"t": attore.tenant_id, "s": sede, "i": revisione})).one()
        segmenti = await self._segmenti(conn, attore, [revisione])
        return _turno(riga, segmenti[revisione], fuso)

    # -- lettura ---------------------------------------------------------------------------------

    async def elenco(
        self,
        sede: sedi.SedeAttiva,
        *,
        da: date,
        a: date,
        operatore: uuid.UUID | None,
        storico: bool,
    ) -> ElencoTurni:
        """`GET S/shifts`: revisioni CORRENTI della sede nei giorni `[from, to]` (estremi compresi, al piu
        `FINESTRA_MASSIMA` giorni), con segmenti e pause; `include_superseded` aggiunge lo storico."""
        sessione = sede.sessione
        async with (
            account.registra_negazioni(self.registro, sessione, A_ELENCO, TIPO),
            contesto.transazione_async(self.engine, sessione) as conn,
        ):
            attore = await sedi.verifica_in(conn, sede, self.orologio())
            self._consentito(attore, sede.site_id)
            if a < da or (a - da).days >= FINESTRA_MASSIMA:
                raise account.RichiestaNonValida(M_FINESTRA, None, {sede.site_id}, CH_TURNI, "to")
            fuso = await self._fuso(conn, attore, sede.site_id)
            righe = (
                await conn.execute(
                    _ELENCO,
                    {
                        "t": attore.tenant_id,
                        "s": sede.site_id,
                        "da": da,
                        "a": a,
                        "o": operatore,
                        "storico": storico,
                    },
                )
            ).all()
            segmenti = await self._segmenti(conn, attore, [r[0] for r in righe])
        return ElencoTurni(
            items=[_turno(r, segmenti[r[0]], fuso) for r in righe],
            window_from=da,
            window_to=a,
            timezone=str(fuso),
        )

    # -- scritture (nella transazione del chiamante, dopo `sedi.verifica_in`) ----------------------

    async def _prepara(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        giorno: date,
        ingresso: list[SegmentoIngresso],
        svuota: bool = False,
    ) -> tuple[zoneinfo.ZoneInfo, list[Segmento]]:
        """Lock di sede, giorno ammesso, operatore della sede nel giorno, segmenti normalizzati e tutti nella
        sede effettiva. Nessuna scrittura. `svuota` (PATCH di una revisione esistente verso «nessun turno»):
        salta i controlli dell'operatore e della sede effettiva, cosi un turno rimasto in una sede dove
        l'operatore non lavora piu (trasferimento o disattivazione arrivati dopo) si puo sempre togliere."""
        await conn.execute(_BLOCCA, {"chiave": f"trasferimenti:{attore.tenant_id}:{sede}"})
        fuso = await self._fuso(conn, attore, sede)
        oggi = self.orologio().astimezone(fuso).date()
        if not oggi <= giorno <= oggi + timedelta(days=GIORNI_AVANTI):
            raise account.RichiestaNonValida(M_GIORNO, None, {sede}, CH_TURNI, "service_date")
        if svuota:
            return fuso, []
        op = (await conn.execute(_OPERATORE, {"t": attore.tenant_id, "o": operatore})).one_or_none()
        confini = confini_giorno(giorno, fuso)
        effettivi: list[tuple[datetime, datetime]] = []
        if op is not None:
            assegnazioni = [
                (r[0], r[1], r[2])
                for r in await conn.execute(
                    _ASSEGNAZIONI, {"t": attore.tenant_id, "o": operatore, "da": confini[0], "a": confini[1]}
                )
            ]
            effettivi = intervalli_effettivi(op[0], assegnazioni, confini, sede)
        if op is None or not effettivi:  # inesistente, altra azienda o mai di questa sede nel giorno
            raise account.NonTrovato(M_OPERATORE_NON_TROVATO, None, {sede}, CH_TURNI)
        if op[1] != "attivo":
            raise account.RichiestaNonValida(
                M_OPERATORE_NON_ATTIVO, operatore, {sede}, CH_TURNI, "operator_id"
            )
        grezzi: list[tuple[Tipo, datetime, datetime]] = []
        for i, s in enumerate(ingresso):
            try:
                grezzi.append(
                    (s.kind, istante_locale(giorno, s.start, fuso), istante_locale(giorno, s.end, fuso))
                )
            except ValueError as exc:
                raise account.RichiestaNonValida(str(exc), None, {sede}, CH_TURNI, f"segments.{i}") from exc
        try:
            segmenti = normalizza(grezzi)
        except SegmentiNonValidi as exc:
            raise account.RichiestaNonValida(
                exc.codice, None, {sede}, CH_TURNI, f"segments.{exc.indice}"
            ) from exc
        for seg in segmenti:
            if not any(da <= seg.inizio and seg.fine <= a for da, a in effettivi):
                raise SedeNonEffettiva(M_SEDE_NON_EFFETTIVA, operatore, {sede}, CH_TURNI)
        return fuso, segmenti

    async def _scrivi(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        operatore: uuid.UUID,
        giorno: date,
        numero: int,
        precedente: uuid.UUID | None,
        segmenti: list[Segmento],
        lotto: uuid.UUID | None = None,
    ) -> uuid.UUID:
        """Nuova revisione (e chiusura della precedente). `lotto` = import confermato (W-STA-003): origine
        `import`; altrimenti `manuale`."""
        try:
            async with conn.begin_nested():  # un 409 non deve lasciare la transazione in errore
                if precedente is not None:
                    await conn.execute(_SUPERA, {"t": attore.tenant_id, "i": precedente})
                nuova = (
                    await conn.execute(
                        _CREA,
                        {
                            "t": attore.tenant_id,
                            "s": sede,
                            "o": operatore,
                            "g": giorno,
                            "n": numero,
                            "prec": precedente,
                            "by": attore.account_id,
                            "origine": "manuale" if lotto is None else "import",
                            "lotto": lotto,
                        },
                    )
                ).scalar_one()
                for s in segmenti:
                    await conn.execute(
                        _SEGMENTO,
                        {"t": attore.tenant_id, "r": nuova, "da": s.inizio, "a": s.fine, "tipo": s.tipo},
                    )
        except IntegrityError as exc:
            # solo i vincoli di una revisione concorrente diventano 409; gli altri (segmenti, trigger) sono un
            # difetto e devono emergere
            vincolo = str(getattr(getattr(exc.orig, "diag", None), "constraint_name", None) or "")
            if getattr(exc.orig, "sqlstate", None) != "23505" or vincolo not in _VINCOLI_CONCORRENZA:
                raise
            if precedente is None:
                raise TurnoEsistente(M_TURNO_ESISTENTE, operatore, {sede}, CH_TURNI) from exc
            raise RevisioneSuperata(M_REVISIONE_SUPERATA, operatore, {sede}, CH_TURNI) from exc
        return uuid.UUID(str(nuova))

    async def _rivaluta(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        revisione: uuid.UUID,
        fuso: zoneinfo.ZoneInfo,
        operatore: uuid.UUID,
        giorno: date,
    ) -> None:
        """Fattibilita delle visite confermate toccate dal turno (W-VIS-001), nella stessa transazione."""
        from hcm_backend import rivalutazione  # ciclo: rivalutazione usa questo modulo

        await rivalutazione.turni_cambiati(
            conn, attore, sede, "turno_manuale", revisione, self.orologio(), fuso, [(operatore, giorno)]
        )

    async def crea(
        self, conn: AsyncConnection, attore: identita.Attore, sede: uuid.UUID, dati: NuovoTurno
    ) -> Turno:
        """`POST S/shifts`: prima revisione di operatore e giorno nella sede (409 `turno_esistente`
        se c'e)."""
        self._consentito(attore, sede)
        fuso, segmenti = await self._prepara(
            conn, attore, sede, dati.operator_id, dati.service_date, dati.segments
        )
        corrente = (
            await conn.execute(
                _CORRENTE, {"t": attore.tenant_id, "o": dati.operator_id, "g": dati.service_date, "s": sede}
            )
        ).scalar_one_or_none()
        if corrente is not None:
            raise TurnoEsistente(M_TURNO_ESISTENTE, dati.operator_id, {sede}, CH_TURNI)
        nuova = await self._scrivi(conn, attore, sede, dati.operator_id, dati.service_date, 1, None, segmenti)
        await self._audit(conn, attore, A_CREA, nuova, sede)
        await self._rivaluta(conn, attore, sede, nuova, fuso, dati.operator_id, dati.service_date)
        return await self._leggi(conn, attore, sede, nuova, fuso)

    async def modifica(
        self,
        conn: AsyncConnection,
        attore: identita.Attore,
        sede: uuid.UUID,
        revisione: uuid.UUID,
        dati: ModificaTurno,
    ) -> Turno:
        """`PATCH S/shifts/{id}`: nuova revisione che sostituisce `{id}` (deve essere la corrente: altrimenti
        409 `revisione_superata`). Segmenti identici = nessuna scrittura, si restituisce la corrente."""
        self._consentito(attore, sede)
        attuale = (
            await conn.execute(_PER_ID, {"t": attore.tenant_id, "s": sede, "i": revisione})
        ).one_or_none()
        if attuale is None:  # inesistente, di un'altra sede o di un'altra azienda: la stessa risposta
            raise account.NonTrovato(M_TURNO_NON_TROVATO, None, {sede}, CH_TURNI)
        fuso, segmenti = await self._prepara(
            conn, attore, sede, attuale[1], attuale[3], dati.segments, svuota=not dati.segments
        )
        attuale = (
            await conn.execute(_PER_ID_BLOCCO, {"t": attore.tenant_id, "s": sede, "i": revisione})
        ).one()  # riletta sotto lock
        if attuale[10] is not None:
            raise RevisioneSuperata(M_REVISIONE_SUPERATA, attuale[1], {sede}, CH_TURNI)
        precedenti = (await self._segmenti(conn, attore, [revisione]))[revisione]
        if precedenti == segmenti:
            return _turno(attuale, precedenti, fuso)  # nessuna modifica effettiva
        nuova = await self._scrivi(
            conn, attore, sede, attuale[1], attuale[3], int(attuale[4]) + 1, revisione, segmenti
        )
        await self._audit(conn, attore, A_MODIFICA, nuova, sede)
        await self._rivaluta(conn, attore, sede, nuova, fuso, attuale[1], attuale[3])
        return await self._leggi(conn, attore, sede, nuova, fuso)
