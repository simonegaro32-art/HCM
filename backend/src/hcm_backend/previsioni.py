"""Orari previsti di un giro (W-OPS-001/002/003, W-STA-013, W-SCH-001/002; BR-EXE-003, MAT-013, MAT-017; DEC-138, DEC-153; DoR M08 §6).

Si ricalcola tutto il giro dai FATTI registrati sul posto, non dall'ultimo evento: le registrazioni senza rete arrivano tardi e
anche fuori ordine. Una visita chiusa ha i suoi orari veri; quella aperta finisce quanto dura, oppure quando l'ufficio ha detto; le
altre cominciano al loro orario oppure appena la squadra arriva. MAI prima del loro orario: finire presto non anticipa nessuno
(REQ-OPS-003). L'orario concordato non si tocca.

Ogni visita non ancora chiusa finisce in uno di tre stati:

- `assorbito`: comincia comunque all'orario previsto dal giro;
- `orario_mancato`: comincia almeno un minuto dopo. La visita diventa «da verificare», con un conflitto aperto;
- `rischio_turno`: finendola, la squadra rientrerebbe oltre il turno o oltre il proprio impegno successivo, o il mezzo oltre il
  suo. La visita diventa «non fattibile».

`dai_fatti` e pura. `aggiorna` scrive, nella transazione di chi chiama.
"""

# ruff: noqa: E501 (testo lungo)
from __future__ import annotations

import json
import uuid
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Literal

from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.asyncio import AsyncConnection

from hcm_backend import (
    caricamento,
    esecuzione,
    giri,
    jobs,
    osservabilita,
    parametri,
    rivalutazione,
    slot,
    viaggi,
)

ESITI: tuple[str, ...] = ("assorbito", "orario_mancato", "rischio_turno")  # dal meno grave
EsitoRitardo = Literal["assorbito", "orario_mancato", "rischio_turno"]
PARAMETRO = "delay_tolerance_minutes"
RITARDO_MINIMO = timedelta(minutes=1)
_IDS = ARRAY(PGUUID(as_uuid=True))
TIPO_JOB = "pianificazione.previsioni"
TENTATIVI = 60  # con l'attesa crescente dei job: subito, poi ogni mezzo minuto, per circa mezz'ora
_ACCODA = text(
    "INSERT INTO tec_job (id, tenant_id, tipo, priorita, chiave_dedup, parametri, max_tentativi, tenant_access_revision) "
    "VALUES (:id, :t, :tipo, :p, :k, CAST(:par AS jsonb), :m, (SELECT access_revision FROM tenant WHERE id = :t))"
)


# --- Regola pura -----------------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Previsto:
    visita: uuid.UUID
    revisione: uuid.UUID
    inizio: datetime
    fine: datetime
    stato: EsitoRitardo
    ritardo: timedelta  # sull'orario previsto dal giro
    rientro_sede: bool = False  # prima di questa visita c'e il tempo di passare dalla sede (MAT-013)
    chiusa: bool = False  # orari veri, non una previsione
    cominciata: bool = False  # la squadra e gia li: nessuno scenario la puo spostare


@dataclass(frozen=True)
class Fatto:
    """Cio che la squadra ha registrato di una visita."""

    stato: str
    arrivata: datetime | None
    iniziata: datetime | None
    chiusa: datetime | None

    @property
    def sul_posto(self) -> bool:
        return self.arrivata is not None


@dataclass(frozen=True)
class Parola:
    """Quando l'ufficio ha detto che una visita comincia e finisce."""

    inizio: datetime
    fine: datetime


def _limite(risorse: slot.Risorse, g: giri.GiroAttivo) -> datetime | None:
    """Entro quando squadra e mezzo devono essere in sede: la fine dei turni e il primo impegno dopo il giro. None: non si sa."""
    limiti: list[datetime] = []
    for o in risorse.operatori:
        if o.id not in g.equipaggio:
            continue
        limiti += [max(x.fine for x in lavoro)] if (lavoro := [x for x in o.segmenti if x.tipo == "lavoro" and x.inizio < g.rientro]) else []  # fmt: skip
        limiti += [a for a, _ in o.occupazioni if a >= g.rientro]
    for m in risorse.mezzi:
        if m.id == g.veicolo:
            limiti += [a for a, _ in m.dati.occupazioni if a >= g.rientro]
    return min(limiti, default=None)


def _vera(f: giri.Fermata, inizio: datetime, fine: datetime) -> giri.Fermata:
    return giri.Fermata(f.occorrenza, inizio, int((fine - inizio).total_seconds()), f.domicilio)


def _stato(f: giri.Fermata, ora: giri.Fermata, limite: datetime | None, sede: slot.SedeDati) -> EsitoRitardo:
    if ora.fine > f.fine and limite is not None and giri.calcola([ora], sede).rientro > limite:
        return "rischio_turno"
    return "orario_mancato" if ora.inizio - f.inizio >= RITARDO_MINIMO else "assorbito"


def _ultima_sul_posto(
    fermate: Sequence[giri.Fermata], fatti: Mapping[uuid.UUID | None, Fatto]
) -> tuple[int, datetime] | None:
    """Dove sta la squadra: l'indice dell'ultima visita in cui e ARRIVATA e da quando non e piu occupata li (`max`: ancora
    aperta). Una visita rimasta aperta per errore non conta piu, se dopo sono arrivati da un'altra.
    Una «non eseguita» senza arrivo conta solo se e proprio la visita successiva: piu avanti e una telefonata."""
    presenti = [(x.arrivata, i, x.chiusa or datetime.max.replace(tzinfo=f.inizio.tzinfo)) for i, f in enumerate(fermate) if (x := fatti.get(f.visita)) and x.arrivata is not None]  # fmt: skip
    _, n, fino = max(presenti, default=(None, -1, None))
    for i in range(n + 1, len(fermate)):
        x = fatti.get(fermate[i].visita)
        if x is None or x.sul_posto or x.chiusa is None or (fino is not None and x.chiusa < fino):
            break
        n, fino = i, x.chiusa
    return (n, fino) if fino is not None else None


def dai_fatti(
    g: giri.GiroAttivo,
    fatti: Mapping[uuid.UUID | None, Fatto],
    parole: Mapping[uuid.UUID | None, Parola],
    risorse: slot.Risorse,
    da: uuid.UUID | None = None,
) -> list[Previsto]:
    """Gli orari del giro. `risorse` senza le occupazioni del giro stesso. Con `da` si parte da quella visita, che comincia
    esattamente quando dice l'ufficio (se non e gia cominciata). Le visite saltate, mai registrate e ormai alle spalle, non
    hanno una previsione."""
    sede, limite = risorse.sede, _limite(risorse, g)
    primo = next((i for i, f in enumerate(g.fermate) if f.visita == da), 0) if da is not None else 0
    qui = _ultima_sul_posto(g.fermate, fatti)
    esito: list[Previsto] = []
    prima: giri.Fermata | None = None  # l'ultima visita da cui la squadra riparte, agli orari veri
    if qui is not None and qui[0] < primo:
        qui = None  # parla l'ufficio: conta quello che ha detto
    for i, f in enumerate(g.fermate):
        assert f.visita is not None and f.revisione is not None  # noqa: S101 (fermate di un giro confermato)
        x, p = fatti.get(f.visita), parole.get(f.visita)
        durata = p.fine - p.inizio if p is not None else timedelta(seconds=f.durata_s)
        if i < primo:
            continue
        if x is not None and x.chiusa is not None:
            if x.sul_posto or (qui is not None and i <= qui[0]):
                ora = _vera(f, x.iniziata or x.arrivata or x.chiusa, x.chiusa)
                esito.append(Previsto(f.visita, f.revisione, ora.inizio, ora.fine, "assorbito", timedelta(0), chiusa=True))  # fmt: skip
                if qui is not None and i == qui[0]:
                    prima = ora
            continue
        rientro = False
        if x is not None and x.iniziata is not None:
            ora = _vera(f, x.iniziata, max(x.iniziata + durata, x.iniziata))
        elif x is not None and x.arrivata is not None:
            inizio = max(x.arrivata, f.inizio, p.inizio if p is not None else f.inizio)
            ora = _vera(f, inizio, inizio + durata)
        elif qui is not None and i < qui[0] and f.visita != da:
            continue  # la squadra e gia andata oltre
        else:
            inizio = max(f.inizio, p.inizio) if p is not None else f.inizio
            if (
                g.prossima_dal is not None and f.visita != da
            ):  # prima tornano dalla visita annullata per strada
                inizio = max(inizio, g.prossima_dal)
            if prima is not None:
                inizio = max(inizio, giri.arrivo_a(prima, f, sede))
                rientro = giri.passa_dalla_sede(prima, _vera(f, inizio, inizio + durata), sede)
            ora = _vera(f, inizio, inizio + durata)
        # aperta e superata da un'altra (dimenticata): la squadra non riparte da li
        if qui is None or i >= qui[0]:
            prima = ora
        esito.append(Previsto(f.visita, f.revisione, ora.inizio, ora.fine, _stato(f, ora, limite, sede), ora.inizio - f.inizio, rientro, cominciata=x is not None and x.sul_posto))  # fmt: skip
    return esito


def regola(
    g: giri.GiroAttivo, visita: uuid.UUID, inizio: datetime, fine: datetime, risorse: slot.Risorse
) -> list[Previsto]:
    """Gli orari previsti della visita segnalata dall'ufficio e di quelle dopo, senza registrazioni."""
    return dai_fatti(g, {}, {visita: Parola(inizio, fine)}, risorse, visita)


def peggiore(previsti: Collection[Previsto]) -> EsitoRitardo:
    return max((p.stato for p in previsti), key=ESITI.index, default="assorbito")


def _supera(stato: str, ritardo: timedelta, tolleranza_min: int) -> bool:
    return stato == "rischio_turno" or ritardo > timedelta(minutes=tolleranza_min)


def serve_uno_scenario(previsti: Collection[Previsto], tolleranza_min: int) -> bool:
    """Solo se il ritardo tocca un turno, un altro impegno o un paziente oltre la tolleranza della sede, in una visita che si
    puo ancora spostare."""
    return any(not p.cominciata and _supera(p.stato, p.ritardo, tolleranza_min) for p in previsti)


# --- SQL -------------------------------------------------------------------------------------------------------------

BLOCCO = text(
    "SELECT DISTINCT a.route_block_id FROM visit v JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id "
    "AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = :v AND v.lifecycle_state = 'confermata'"
)
_BLOCCHI = text(
    "SELECT DISTINCT a.route_block_id FROM visit v JOIN visit_role_assignment a ON a.tenant_id = v.tenant_id "
    "AND a.visit_schedule_revision_id = v.current_schedule_revision_id "
    "WHERE v.tenant_id = :t AND v.site_id = :s AND v.id = ANY(:ids) AND v.lifecycle_state = 'confermata'"
).bindparams(bindparam("ids", type_=_IDS))
_FATTI = text(
    "SELECT visit_id, state, arrived_at, started_at, closed_at FROM visit_execution "
    "WHERE tenant_id = :t AND active AND visit_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_NOTI = text(
    "SELECT visit_id, schedule_revision_id, expected_start, expected_end, state, intermediate_return FROM visit_eta "
    "WHERE tenant_id = :t AND visit_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
# le parole dell'ufficio su una visita valgono finche la visita resta com'era o l'ufficio non ne parla di nuovo
_PAROLE = text(
    "SELECT p.visit_id, p.expected_start, p.expected_end, p.id FROM visit_eta e JOIN visit v ON v.tenant_id = e.tenant_id "
    "AND v.id = e.visit_id AND v.current_schedule_revision_id = e.schedule_revision_id "
    "JOIN visit_delay_report p ON p.tenant_id = e.tenant_id AND p.id = e.report_id AND p.visit_id = e.visit_id "
    "WHERE e.tenant_id = :t AND e.visit_id = ANY(:ids)"
).bindparams(bindparam("ids", type_=_IDS))
_SCRIVI = text(
    "INSERT INTO visit_eta (tenant_id, site_id, visit_id, schedule_revision_id, expected_start, expected_end, state, report_id, "
    "intermediate_return) VALUES (:t, :s, :v, :rev, :da, :a, :stato, :rep, :rientro) ON CONFLICT (tenant_id, visit_id) DO UPDATE SET "
    "schedule_revision_id = EXCLUDED.schedule_revision_id, expected_start = EXCLUDED.expected_start, "
    "expected_end = EXCLUDED.expected_end, state = EXCLUDED.state, report_id = EXCLUDED.report_id, "
    "intermediate_return = EXCLUDED.intermediate_return"
)


@dataclass
class Aggiornati:
    """`da_sistemare`: le visite in ritardo, solo se una ha superato ADESSO la tolleranza o mette a rischio un turno. `oltre`: lo
    stesso, anche se la tolleranza era gia superata. `non_calcolati`: giri senza una stima di viaggio, da rifare. `per_job`: una
    visita per ogni giro che chiede scenari o un nuovo calcolo."""

    previsti: list[Previsto] = field(default_factory=list)
    cambiati: int = 0
    da_sistemare: list[uuid.UUID] = field(default_factory=list)
    oltre: list[uuid.UUID] = field(default_factory=list)
    non_calcolati: int = 0
    per_job: list[uuid.UUID] = field(default_factory=list)


async def fatti_di(
    conn: AsyncConnection, t: uuid.UUID, visite: Collection[uuid.UUID | None]
) -> dict[uuid.UUID | None, Fatto]:
    righe = await conn.execute(_FATTI, {"t": t, "ids": [v for v in visite if v is not None]})
    return {r[0]: Fatto(str(r[1]), r[2], r[3], r[4]) for r in righe}


async def parole_di(
    conn: AsyncConnection, t: uuid.UUID, visite: Collection[uuid.UUID]
) -> tuple[dict[uuid.UUID | None, Parola], dict[uuid.UUID, uuid.UUID]]:
    """Che cosa ha detto l'ufficio di ogni visita, e in quale segnalazione."""
    righe = (await conn.execute(_PAROLE, {"t": t, "ids": list(visite)})).all()
    return {r[0]: Parola(r[1], r[2]) for r in righe}, {r[0]: r[3] for r in righe}


async def cominciata(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, visita: uuid.UUID, adesso: datetime
) -> bool:
    """La visita e gia cominciata, per una registrazione o per l'ora prevista: non si annulla e non si modifica (DEC-154)."""
    blocco = (await conn.execute(BLOCCO, {"t": t, "s": s, "v": visita})).scalar_one_or_none()
    trovati = await caricamento.carica_giri(conn, t, s, ids=[blocco]) if blocco is not None else ()
    f = next((f for g in trovati for f in g.fermate if f.visita == visita), None)
    return f is None or f.cominciata(adesso)


async def novita(
    conn: AsyncConnection, t: uuid.UUID, g: giri.GiroAttivo, previsti: Sequence[Previsto], tolleranza: int
) -> tuple[list[Previsto], bool]:
    """Quali orari cambiano rispetto a quelli noti, e se una visita supera la soglia per la prima volta. Finche nessuno dice
    niente vale l'orario del giro: ripeterlo non e una novita."""
    noti = {f.visita: (f.revisione, f.inizio, f.fine, "assorbito", False) for f in g.fermate}
    for r in await conn.execute(_NOTI, {"t": t, "ids": [p.visita for p in previsti]}):
        if r[1] == noti[r[0]][0]:
            noti[r[0]] = (r[1], r[2], r[3], str(r[4]), bool(r[5]))
    da_giro = {f.visita: f.inizio for f in g.fermate}
    nuovi = [
        p for p in previsti if noti[p.visita] != (p.revisione, p.inizio, p.fine, p.stato, p.rientro_sede)
    ]
    prima_volta = any(
        not (p.chiusa or p.cominciata)
        and _supera(p.stato, p.ritardo, tolleranza)
        and not _supera(noti[p.visita][3], noti[p.visita][1] - da_giro[p.visita], tolleranza)
        for p in nuovi
    )
    return nuovi, prima_volta


async def scrivi(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    nuovi: Collection[Previsto],
    segnalazioni: Mapping[uuid.UUID, uuid.UUID],
) -> None:
    """`segnalazioni`: la segnalazione dell'ufficio da cui viene l'orario; senza, viene dalle registrazioni."""
    for p in nuovi:
        await conn.execute(
            _SCRIVI,
            {"t": t, "s": s, "v": p.visita, "rev": p.revisione, "da": p.inizio, "a": p.fine, "stato": p.stato,
             "rep": segnalazioni.get(p.visita), "rientro": p.rientro_sede},
        )  # fmt: skip


async def chiudi_conclusi(
    conn: AsyncConnection, t: uuid.UUID, s: uuid.UUID, visite: Collection[uuid.UUID]
) -> None:
    """Una visita conclusa sul posto non ha piu niente da ricontrollare: i suoi conflitti aperti si chiudono (DEC-153 p.8)."""
    if visite:
        aperti = await conn.execute(rivalutazione._APERTI, {"t": t, "s": s, "ids": sorted(visite, key=str)})
        await rivalutazione.risolvi_conflitti(conn, t, s, [r[0] for r in aperti], "rivalutazione")


async def aggiorna(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    visite: Collection[uuid.UUID],
    adesso: datetime,
    autore: uuid.UUID | None,
) -> Aggiornati:
    """Ricalcola i giri gia partiti di `visite`, con ambiti e visite gia bloccati dal chiamante."""
    totale = Aggiornati()
    blocchi = (await conn.execute(_BLOCCHI, {"t": t, "s": s, "ids": list(visite)})).scalars().all()
    trovati = await caricamento.carica_giri(conn, t, s, ids=list(blocchi)) if blocchi else ()
    tolleranza = int(await parametri.valore_di_sede(conn, t, s, PARAMETRO))
    for g in trovati:
        ids = [f.visita for f in g.fermate if f.visita is not None]
        fatti = await fatti_di(conn, t, ids)
        if g.partenza > adesso and not fatti:
            continue
        chiuse = {v for v, x in fatti.items() if v is not None and x.stato in esecuzione.CHIUSE}
        await chiudi_conclusi(conn, t, s, chiuse)
        parole, segnalazioni = await parole_di(conn, t, ids)
        risorse = await caricamento.carica_risorse(
            conn, t, s, g.partenza - timedelta(days=1), g.rientro + timedelta(days=1)
        )
        try:
            previsti = dai_fatti(g, fatti, parole, slot.senza_giri(risorse, {g.id}, ritardi=True))
        except viaggi.DatiNonDisponibili:
            viaggi.esigi_completi()  # prima si chiedono le stime che mancano
            if risorse.sede.coordinate is None or any(f.domicilio is None for f in g.fermate):
                # la strada non si conosce: resta «da verificare» per quel motivo, nessun orario inventato
                osservabilita.log().warning("previsioni.senza_coordinate", giro=str(g.id))
            else:  # il servizio delle stime non risponde: si rifa
                osservabilita.log().warning("previsioni.senza_stime", giro=str(g.id))
                totale.non_calcolati += 1
                totale.per_job.append(ids[0])
            continue
        viaggi.esigi_completi()
        # una visita chiusa al telefono, o saltata, non ha una previsione: un ritardo calcolato prima non deve restare
        detti = {p.visita for p in previsti}
        for f in g.fermate:
            if f.visita is not None and f.revisione is not None and f.visita not in detti:
                previsti.append(Previsto(f.visita, f.revisione, f.inizio, f.fine, "assorbito", timedelta(0), chiusa=f.visita in chiuse))  # fmt: skip
        nuovi, prima_volta = await novita(conn, t, g, previsti, tolleranza)
        totale.previsti += previsti
        totale.cambiati += len(nuovi)
        in_ritardo = [p.visita for p in previsti if not (p.chiusa or p.cominciata) and p.stato != "assorbito"]
        if serve_uno_scenario(previsti, tolleranza):
            totale.oltre += in_ritardo
        if not nuovi:
            continue
        await scrivi(conn, t, s, nuovi, segnalazioni)
        aperte = sorted((p.visita for p in previsti if not p.chiusa), key=str)
        await rivalutazione.applica(conn, t, s, aperte, "ritardo", None, autore)
        if prima_volta:
            totale.da_sistemare += in_ritardo
            totale.per_job += in_ritardo[:1]
    return totale


async def accoda(
    conn: AsyncConnection, t: uuid.UUID, sede: uuid.UUID, lavoro: uuid.UUID, soggetto: str
) -> None:
    """Il job `pianificazione.previsioni`, nella transazione di chi chiama. Se nessuno lo pubblica lo fa il tick."""
    await conn.execute(
        _ACCODA,
        {"id": lavoro, "t": t, "tipo": TIPO_JOB, "p": int(jobs.Priorita.P2), "k": f"previsioni:{sede}:{soggetto}",
         "par": json.dumps({"sede": str(sede)}), "m": TENTATIVI},
    )  # fmt: skip


async def aggiorna_e_accoda(
    conn: AsyncConnection,
    t: uuid.UUID,
    s: uuid.UUID,
    visite: Collection[uuid.UUID],
    adesso: datetime,
    autore: uuid.UUID,
) -> None:
    """Dopo una modifica o un annullamento: gli orari subito; la ricerca di scenari, o il calcolo che ora non riesce, a un job."""
    x = await aggiorna(conn, t, s, visite, adesso, autore)
    for visita in x.per_job:
        lavoro = uuid.uuid4()
        await accoda(conn, t, s, lavoro, f"visita.{visita}.{lavoro}")
