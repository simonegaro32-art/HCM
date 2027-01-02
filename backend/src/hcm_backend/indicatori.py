"""Registro degli indicatori statistici e loro calcolo dai conteggi (W-REP-002; REQ-REP-002, REQ-REP-008; HCM-11 §2, §4, §5;
STAT-003...007, STAT-017...019; DEC-192, DEC-193; DoR M10 §4) e su operatori, mezzi e viaggi (W-REP-003, W-REP-004; HCM-11 §6, §7;
STAT-008...010; DEC-195...197; DoR M10 §5) e su costi, ricavi e margini stimati (W-REP-005; HCM-11 §8; STAT-011; DEC-198...200;
DoR M10 §6); differenze fra due periodi (W-REP-006; HCM-11 §9 STAT-014; DEC-203; DoR M10 §7).

Parte pura: nessun accesso al database. `statistiche.py` conta i fatti e passa qui i numeri; qui si divide, si
dice quanto e completo il dato e non si arrotonda. Regole:
- zero e un valore contato; «non si puo dire» e `value = None` con il motivo, mai zero (STAT-004);
- ogni rapporto porta numeratore e denominatore: il totale di piu sedi si calcola sull'unione, mai come media (STAT-006);
- previsto ed effettivo sono misure distinte: cio che il programma non rileva e «non misurato», mai dedotto dal piano (STAT-005);
- nessun indicatore per singolo operatore, nessun obiettivo, nessuna soglia, nessuna formula dell'utente (REQ-REP-008).
"""

# ruff: noqa: E501 (testi delle definizioni)
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel

VERSIONE = "1.3.0"

Misura = Literal[
    "count", "satisfied", "rate", "mean", "total", "planned", "actual", "buffer", "planned_rate", "actual_rate",
    "difference", "people", "vehicles", "completed", "unproductive", "open", "unattributed",
]  # fmt: skip
Unita = Literal[
    "richieste",
    "prestazioni",
    "visite",
    "percento",
    "minuti",
    "ore",
    "ore_persona",
    "ore_mezzo",
    "km",
    "rientri",
    "persone",
    "mezzi",
    "euro",
    "euro_visita",
]
# `periodo`: intervalli tagliati ai confini, non fatti attribuiti a un giorno
Coorte = Literal["ingresso", "domanda", "appuntamento", "periodo"]
Gruppo = Literal[
    "domanda",
    "esiti",
    "puntualita",
    "durata",
    "attesa",
    "urgenze",
    "continuita",
    "operatori",
    "mezzi",
    "viaggi",
    "costi",
    "margini",
]
Filtro = Literal["service_id", "priority", "kind"]
StatoQualita = Literal["complete", "partial", "unavailable", "not_applicable"]
MotivoQualita = Literal[
    "zero_denominator", "insufficient_coverage", "pending_outcome", "filter_not_supported",
    "missing_data", "not_measured", "missing_rate",
]  # fmt: skip

TUTTI: tuple[Filtro, ...] = ("service_id", "priority", "kind")
# fra le sole ordinarie non ci sono urgenze; con il filtro «urgente» il numero resta quello
SENZA_PRIORITA: tuple[Filtro, ...] = ("service_id", "kind")


class RepDefinizione(BaseModel):
    """Una voce del registro: che cosa si misura e come, uguale per schermo ed esportazioni."""

    metric_key: str
    version: str
    group: Gruppo
    label: str
    definition: str
    cohort: Coorte
    # `estimated`: quantita del piano confermato per le tariffe inserite (STAT-005, STAT-011)
    basis: Literal["actual", "planned", "estimated"]
    filters: list[Filtro]
    # falso per gli elenchi e per cio che il programma non puo dare in nessun periodo: niente confronti e niente andamento
    comparable: bool
    # le misure che hanno un senso anche prima che i fatti avvengano: in un periodo futuro le altre sono zero solo perche e presto
    forward_measures: list[Misura]


class RepQualita(BaseModel):
    """`valid_count` su `expected_count`: quanti fatti si sono potuti usare fra quelli che servivano."""

    status: StatoQualita
    reason: MotivoQualita | None = None
    valid_count: int | None = None
    expected_count: int | None = None


class RepMisura(BaseModel):
    """`numerator` nella stessa unita di `value`, tranne che per le percentuali (conteggio). Nessun arrotondamento."""

    metric_key: str
    measure: Misura
    unit: Unita
    value: float | None
    numerator: float | None
    denominator: float | None
    quality: RepQualita


class RepDifferenza(BaseModel):
    """Il periodo scelto meno l'altro, nella stessa unita; per le percentuali sono punti percentuali. `relative`: quanto vale sull'altro
    periodo, in percento. Nulli = non si confrontano, e `reason` dice perche. Nessun giudizio: non dice se e meglio o peggio."""

    metric_key: str
    measure: Misura
    absolute: float | None
    relative: float | None
    reason: Literal["missing_value", "partial_total", "period_not_finished"] | None


Nascosto = Literal["available_hours", "saturation", "planned_service_hours", "actual_service_hours"]


class RepQualifica(BaseModel):
    """KPI-RIS-07 e KPI-RIS-08 per una qualifica. Chi ha piu qualifiche compare in ognuna: le righe non si sommano.
    `hidden`: i valori lasciati vuoti perche dietro c'e una persona sola, o perche dal totale si ricaverebbe quello di una persona
    sola (REQ-REP-008, HCM-11 §9)."""

    name: str
    people: int
    available_hours: float | None
    saturation: float | None
    planned_service_hours: float | None
    actual_service_hours: float | None
    actual_quality: RepQualita
    hidden: list[Nascosto]


class RepPrestazione(BaseModel):
    """KPI-ECO-09 e KPI-ECO-11 per una prestazione. I totali sono sulle sole visite che li hanno: `*_count` dice quante, su `completed` o
    `unproductive`. Il margine confronta costo e ricavo delle stesse visite."""

    name: str
    completed: int
    cost: float | None
    mean_cost: float | None
    cost_count: int
    revenue: float | None
    revenue_count: int
    margin: float | None
    margin_rate: float | None
    margin_count: int
    unproductive: int
    unproductive_cost: float | None
    unproductive_count: int


class RepTariffaMancante(BaseModel):
    """Una tariffa da inserire per completare i numeri. `name` nullo: il costo al chilometro, o il costo orario di una persona che nel
    giro non copre nessun posto."""

    kind: Literal["orario_qualifica", "orario_operatore", "chilometro", "ricavo_prestazione"]
    name: str | None


@dataclass(frozen=True)
class Voce:
    gruppo: Gruppo
    nome: str
    definizione: str
    coorte: Coorte
    base: Literal["actual", "planned", "estimated"] = "actual"
    filtri: tuple[Filtro, ...] = TUTTI


REGISTRO: dict[str, Voce] = {
    "KPI-VIS-01": Voce("domanda", "Richieste ricevute", "Richieste registrate nel periodo, bozze escluse. Una richiesta con più prestazioni vale uno. Una richiesta trasferita conta nella sede che l'ha ricevuta.", "ingresso"),
    "KPI-VIS-02": Voce("domanda", "Prestazioni richieste", "Prestazioni da fare nel periodo, secondo la data richiesta. Comprende quelle ancora da pianificare e quelle poi annullate. Il recupero di una visita non eseguita non è una prestazione in più. Se una ricorrenza viene terminata le date tolte restano contate; se viene modificata contano quelle nuove.", "domanda"),
    "KPI-VIS-11": Voce("domanda", "Prestazioni con una visita confermata", "Prestazioni richieste con almeno una visita confermata, diviso tutte le prestazioni richieste. Una visita annullata e non sostituita non conta.", "domanda", "planned"),
    "KPI-VIS-10": Voce("domanda", "Prestazioni completate", "Prestazioni richieste con almeno una visita completata, diviso tutte le prestazioni richieste, comprese quelle ancora aperte.", "domanda"),
    "KPI-VIS-03": Voce("esiti", "Visite confermate", "Visite con un appuntamento concordato nel periodo, qualunque sia stato l'esito.", "appuntamento", "planned"),
    "KPI-VIS-04": Voce("esiti", "Visite completate", "Una visita riaperta non è completata finché non si chiude di nuovo.", "appuntamento"),
    "KPI-VIS-05": Voce("esiti", "Visite annullate", "Visite confermate e poi annullate dall'ufficio.", "appuntamento"),
    "KPI-VIS-06": Voce("esiti", "Visite interrotte", "Visite cominciate e non portate a termine.", "appuntamento"),
    "KPI-VIS-07": Voce("esiti", "Visite non eseguite", "Visite mai cominciate, chiuse con un motivo.", "appuntamento"),
    "KPI-VIS-08": Voce("esiti", "Visite ancora aperte", "Visite da fare o in corso: non hanno ancora un esito.", "appuntamento"),
    "KPI-VIS-09": Voce("esiti", "Completate fra quelle chiuse", "Visite completate, diviso le visite con un esito: completate, annullate, interrotte e non eseguite.", "appuntamento"),
    "KPI-VIS-12": Voce("puntualita", "Inizi puntuali", "Visite cominciate entro l'orario concordato, diviso le visite cominciate. Chi comincia prima conta come puntuale e compare anche fra gli anticipi.", "appuntamento"),
    "KPI-VIS-13": Voce("puntualita", "Ritardo medio all'inizio", "Minuti di ritardo sull'orario concordato, in media su tutte le visite cominciate: quelle puntuali valgono zero.", "appuntamento"),
    "KPI-VIS-14": Voce("puntualita", "Visite cominciate in ritardo", "Visite cominciate dopo l'orario concordato, anche di poco.", "appuntamento"),
    "KPI-VIS-15": Voce("puntualita", "Visite cominciate in anticipo", "Visite cominciate prima dell'orario concordato, e minuti di anticipo in media su tutte le visite cominciate.", "appuntamento"),
    "KPI-VIS-16": Voce("durata", "Durata media", "Dall'inizio alla fine registrati, sulle visite completate.", "appuntamento"),
    "KPI-VIS-17": Voce("durata", "Differenza dalla durata concordata", "Durata vera meno durata concordata, in media sulle visite completate. Col segno meno sono durate meno del previsto.", "appuntamento"),
    "KPI-VIS-18": Voce("attesa", "Attesa dalla richiesta alla visita", "Dalla registrazione della richiesta all'inizio della visita completata. Per le prestazioni ricorrenti comprende l'attesa già prevista dal calendario: non è un ritardo.", "domanda"),
    "KPI-VIS-20": Voce("urgenze", "Urgenze richieste e completate", "Prestazioni da fare nel periodo che in quel giorno avevano priorità urgente, e quante hanno una visita completata. Non sono i messaggi urgenti.", "domanda", filtri=SENZA_PRIORITA),
    "KPI-VIS-21": Voce("urgenze", "Tempo di risposta alle urgenze", "Dalla registrazione della richiesta all'inizio della visita, sulle sole urgenze completate.", "domanda", filtri=SENZA_PRIORITA),
    "KPI-VIS-22": Voce("continuita", "Stesso operatore della volta prima", "Nelle prestazioni ricorrenti, visite completate dallo stesso operatore della visita completata precedente. Si confrontano solo le visite con un operatore: con più operatori non si sa con certezza chi ha fatto che cosa.", "appuntamento"),
    "KPI-RIS-01": Voce("operatori", "Operatori disponibili", "Persone con almeno un po' di tempo lavorabile nel periodo. Chi lavora in due sedi vale uno.", "periodo", "planned", ()),
    "KPI-RIS-02": Voce("operatori", "Ore lavorabili", "Ore di turno, senza pause, assenze, periodi in un'altra sede e periodi da non attivo.", "periodo", "planned", ()),
    "KPI-RIS-03": Voce("operatori", "Ore impegnate", "Tempo nei giri confermati, dalla partenza al rientro: viaggi, attese e visite. Comprende anche quello fuori dalle ore lavorabili.", "periodo", "planned", ()),
    "KPI-RIS-04": Voce("operatori", "Ore lavorabili rimaste", "Ore lavorabili meno quelle impegnate al loro interno. Non dicono quante visite ci starebbero: contano anche i buchi troppo brevi, i viaggi e le qualifiche.", "periodo", "planned", ()),
    "KPI-RIS-05": Voce("operatori", "Uso delle ore lavorabili", "Ore impegnate dentro quelle lavorabili, diviso le ore lavorabili.", "periodo", "planned", ()),
    "KPI-RIS-06": Voce("operatori", "Ore impegnate effettive", "Il programma registra l'inizio e la fine delle visite, non quelli dei viaggi e delle attese.", "periodo", filtri=()),
    "KPI-RIS-07": Voce("operatori", "Ore di visita", "Ore passate in visita, contate per persona: due operatori per mezz'ora fanno un'ora. Quelle svolte si conoscono solo per le visite chiuse con un operatore: con più operatori non si sa con certezza chi ha lavorato e quanto.", "periodo", filtri=()),
    "KPI-RIS-09": Voce("mezzi", "Mezzi disponibili", "Per ogni mezzo servono gli orari in cui si può usare, e il programma non li ha ancora.", "periodo", "planned", ()),
    "KPI-RIS-10": Voce("mezzi", "Ore disponibili dei mezzi", "Per ogni mezzo servono gli orari in cui si può usare, e il programma non li ha ancora.", "periodo", "planned", ()),
    "KPI-RIS-11": Voce("mezzi", "Uso dei mezzi", "Tempo nei giri confermati, dalla partenza al rientro. Non cambia con il numero di persone a bordo.", "periodo", "planned", ()),
    "KPI-RIS-12": Voce("mezzi", "Uso delle ore disponibili dei mezzi", "Servono gli orari in cui ogni mezzo si può usare, e il programma non li ha ancora.", "periodo", "planned", ()),
    "KPI-RIS-13": Voce("operatori", "Impegni fuori disponibilità", "Ore di giri confermati che cadono fuori dalle ore lavorabili, o mentre il mezzo risulta fermo. Di solito nascono da un'assenza, un turno o un fermo registrati dopo la conferma: sono situazioni da sistemare, non un giudizio sulle persone.", "periodo", "planned", ()),
    "KPI-LOG-01": Voce("viaggi", "Chilometri", "Somma delle tratte dei giri confermati, rientri compresi, contate una volta per mezzo. Per ora sono stime in linea d'aria: quelli di strada arriveranno con un servizio di mappe. I giri confermati prima che il programma li salvasse non li hanno.", "periodo", "planned", ()),
    "KPI-LOG-02": Voce("viaggi", "Tempo di viaggio dei mezzi", "Tempo di strada stimato alla conferma del giro. Il margine di sicurezza aggiunto a ogni tratta si conta a parte.", "periodo", "planned", ()),
    "KPI-LOG-03": Voce("viaggi", "Tempo di viaggio delle persone", "Come sopra, contato per ogni persona a bordo.", "periodo", "planned", ()),
    "KPI-LOG-04": Voce("viaggi", "Attese durante i giri", "Tempo fra l'arrivo e l'inizio della visita, per ogni persona. Non comprende pause, margini e tempo fra un giro e l'altro.", "periodo", "planned", ()),
    "KPI-LOG-05": Voce("viaggi", "Rientri in sede", "Giri confermati che finiscono nel periodo: ogni giro finisce in sede.", "periodo", "planned", ()),
    "KPI-LOG-06": Voce("viaggi", "Viaggio rispetto alle visite", "Ore di viaggio delle persone diviso ore di visita delle stesse persone. Può superare il 100%.", "periodo", "planned", ()),
    "KPI-LOG-07": Voce("viaggi", "Differenza di chilometri fra previsto ed effettivo", "Servono i chilometri effettivi.", "periodo", filtri=()),
    "KPI-LOG-08": Voce("viaggi", "Differenza di tempo di viaggio fra previsto ed effettivo", "Servono i tempi di viaggio effettivi.", "periodo", filtri=()),
    "KPI-LOG-09": Voce("viaggi", "Differenza di attesa fra previsto ed effettivo", "Servono le attese effettive.", "periodo", filtri=()),
    "KPI-ECO-07": Voce("costi", "Costo diretto stimato", "Personale e chilometri dei giri confermati, con le tariffe valide in quei giorni. È una stima: non sono paghe, fatture o contabilità, e non comprende i costi fissi.", "periodo", "estimated", ()),
    "KPI-ECO-01": Voce("costi", "Costo del personale", "Ore di visita, di viaggio e di attesa per il costo orario della persona o, se non c'è, della qualifica. Pause escluse.", "periodo", "estimated", ()),
    "KPI-ECO-02": Voce("costi", "Costo delle visite", "Ore previste in visita, contate per persona.", "periodo", "estimated", ()),
    "KPI-ECO-03": Voce("costi", "Costo del viaggio delle persone", "Ore di viaggio di ogni persona a bordo. Il margine di sicurezza sui viaggi non è nel costo: si mostra a parte.", "periodo", "estimated", ()),
    "KPI-ECO-04": Voce("costi", "Costo delle attese", "Tempo fra l'arrivo e l'inizio della visita, per ogni persona.", "periodo", "estimated", ()),
    "KPI-ECO-05": Voce("costi", "Costo dei chilometri", "Chilometri previsti per il costo al chilometro, una volta per mezzo. Per ora i chilometri sono stime in linea d'aria.", "periodo", "estimated", ()),
    "KPI-ECO-06": Voce("costi", "Costo logistico", "Viaggio delle persone, attese e chilometri insieme.", "periodo", "estimated", ()),
    "KPI-ECO-13": Voce("costi", "Dove va il costo", "Il costo diretto stimato diviso fra le visite completate, quelle annullate, interrotte o non eseguite, e quelle senza un esito. Ciò che non appartiene a nessuna visita resta a parte.", "periodo", "estimated", ()),
    "KPI-ECO-08": Voce("margini", "Costo medio di una visita completata", "Personale e chilometri che toccano alla visita. Viaggi e attese di un giro si dividono fra le sue visite in proporzione alla durata. Non comprende il costo delle visite non completate. Per ora i chilometri sono stime in linea d'aria.", "appuntamento", "estimated"),
    "KPI-LOG-10": Voce("margini", "Costo logistico medio di una visita completata", "Solo viaggio, attese e chilometri che toccano alla visita. Per ora i chilometri sono stime in linea d'aria.", "appuntamento", "estimated"),
    "KPI-ECO-10": Voce("margini", "Ricavo stimato", "Visite completate per il ricavo unitario della prestazione, valido il giorno in cui sono cominciate. Non è una fattura.", "appuntamento", "estimated"),
    "KPI-ECO-11": Voce("margini", "Margine diretto stimato", "Ricavo meno costo delle stesse visite completate. Le visite senza ricavo o senza costo restano fuori da tutti e due.", "appuntamento", "estimated"),
    "KPI-ECO-12": Voce("margini", "Margine in percentuale", "Margine diviso il ricavo delle stesse visite.", "appuntamento", "estimated"),
}  # fmt: skip
# KPI-VIS-19 (motivi) e un elenco, non un numero: esce a parte in ogni risposta che lo chiede.
MOTIVI = "KPI-VIS-19"
REGISTRO_MOTIVI = Voce("esiti", "Motivi", "Perché le visite sono state annullate, interrotte o non eseguite, e quanta parte di quell'esito vale ciascun motivo.", "appuntamento")  # fmt: skip

# KPI-RIS-08 (saturazione) ha un valore per ogni qualifica: esce in un elenco a parte, insieme alle ore di visita di KPI-RIS-07.
QUALIFICHE = "KPI-RIS-08"
REGISTRO_QUALIFICHE = Voce("operatori", "Per qualifica", "Ore lavorabili di chi ha la qualifica e quanta parte è impegnata in posti di quella qualifica; viaggi e attese si dividono in proporzione alla durata delle visite. Chi ha più qualifiche compare in ognuna: le righe non si sommano.", "periodo", "planned", ())  # fmt: skip

# KPI-ECO-09 ha un valore per ogni prestazione: esce in un elenco a parte
PRESTAZIONI = "KPI-ECO-09"
REGISTRO_PRESTAZIONI = Voce("margini", "Per prestazione", "Costo, ricavo e margine delle visite completate di ogni prestazione. Il costo delle visite interrotte o non eseguite sta in una colonna sua e non entra nel margine. Se una visita è annullata a mezzo già partito, il costo di quel giro non si conosce: il giro risulta fra i dati mancanti.", "appuntamento", "estimated")  # fmt: skip

ELENCHI = {MOTIVI: REGISTRO_MOTIVI, QUALIFICHE: REGISTRO_QUALIFICHE, PRESTAZIONI: REGISTRO_PRESTAZIONI}
# quali indicatori chiedono la lettura su costi e ricavi, e quali quella su operatori, mezzi e viaggi
ECONOMIA = frozenset(k for k in (*REGISTRO, *ELENCHI) if k.startswith("KPI-ECO") or k == "KPI-LOG-10")
RISORSE = frozenset(k for k in (*REGISTRO, *ELENCHI) if not k.startswith("KPI-VIS")) - ECONOMIA
# senza un valore in nessun periodo: nessuna misura per strada (TBD-STAT-03), nessun orario dei mezzi (TBD-STAT-04)
SENZA_VALORE = frozenset(
    f"KPI-{k}" for k in ("RIS-06", "RIS-09", "RIS-10", "RIS-12", "LOG-07", "LOG-08", "LOG-09")
)
CONFRONTABILI = frozenset(REGISTRO) - SENZA_VALORE
# cio che si sa gia di un periodo futuro: la domanda, il piano confermato e il suo costo; mai esiti, ricavi e margini
PREVISTE: dict[str, frozenset[Misura]] = {
    "KPI-VIS-02": frozenset({"count"}), "KPI-VIS-03": frozenset({"count"}), "KPI-VIS-08": frozenset({"count"}),
    "KPI-VIS-11": frozenset({"rate"}), "KPI-VIS-20": frozenset({"count"}), "KPI-RIS-01": frozenset({"count"}),
    "KPI-RIS-02": frozenset({"total"}), "KPI-RIS-03": frozenset({"planned"}), "KPI-RIS-04": frozenset({"planned"}),
    "KPI-RIS-05": frozenset({"planned_rate"}), "KPI-RIS-07": frozenset({"planned"}), "KPI-RIS-11": frozenset({"count", "planned"}),
    "KPI-RIS-13": frozenset({"people", "vehicles"}),
    "KPI-LOG-01": frozenset({"planned"}), "KPI-LOG-02": frozenset({"planned", "buffer"}), "KPI-LOG-03": frozenset({"planned"}),
    "KPI-LOG-04": frozenset({"planned"}), "KPI-LOG-05": frozenset({"planned"}), "KPI-LOG-06": frozenset({"planned_rate"}),
    "KPI-ECO-01": frozenset({"total"}), "KPI-ECO-02": frozenset({"total"}), "KPI-ECO-03": frozenset({"total", "buffer"}),
    "KPI-ECO-04": frozenset({"total"}), "KPI-ECO-05": frozenset({"total"}), "KPI-ECO-06": frozenset({"total"}),
    "KPI-ECO-07": frozenset({"total"}), "KPI-ECO-13": frozenset({"open", "unattributed"}),
}  # fmt: skip


def definizioni() -> list[RepDefinizione]:
    return [
        RepDefinizione(
            metric_key=chiave, version=VERSIONE, group=v.gruppo, label=v.nome, definition=v.definizione, cohort=v.coorte,
            basis=v.base, filters=list(v.filtri), comparable=chiave in CONFRONTABILI,
            forward_measures=sorted(PREVISTE.get(chiave, ())),
        )
        for chiave, v in {**REGISTRO, **ELENCHI}.items()
    ]  # fmt: skip


def conteggio(chiave: str, n: int, unita: Unita, misura: Misura = "count") -> RepMisura:
    """Un conteggio su una fonte completa: zero e zero."""
    return RepMisura(
        metric_key=chiave, measure=misura, unit=unita, value=float(n), numerator=float(n), denominator=None,
        quality=RepQualita(status="complete", valid_count=n, expected_count=n),
    )  # fmt: skip


def rapporto(
    chiave: str, misura: Misura, unita: Unita, numeratore: float, denominatore: int, attesi: int | None = None,
    manca: MotivoQualita = "insufficient_coverage",
) -> RepMisura:  # fmt: skip
    """`numeratore / denominatore` (per 100 se in percento). `attesi`: quanti fatti servivano, se non tutti si sono potuti usare."""
    attesi = denominatore if attesi is None else attesi
    if attesi == 0:
        q = RepQualita(status="not_applicable", reason="zero_denominator", valid_count=0, expected_count=0)
    elif denominatore == 0:
        q = RepQualita(status="unavailable", reason=manca, valid_count=0, expected_count=attesi)
    else:
        parziale = denominatore < attesi
        q = RepQualita(
            status="partial" if parziale else "complete",
            reason=manca if parziale else None,
            valid_count=denominatore,
            expected_count=attesi,
        )
    valore = None if denominatore == 0 else numeratore / denominatore * (100 if unita == "percento" else 1)
    return RepMisura(
        metric_key=chiave, measure=misura, unit=unita, value=valore,
        numerator=None if denominatore == 0 else float(numeratore), denominator=denominatore, quality=q,
    )  # fmt: skip


def _non_per_questo_filtro(m: RepMisura) -> RepMisura:
    """Il filtro non ha senso per questo indicatore: niente numero, invece di uno che sembra rispondere alla domanda."""
    return m.model_copy(
        update={
            "value": None, "numerator": None, "denominator": None,
            "quality": RepQualita(status="not_applicable", reason="filter_not_supported"),
        }
    )  # fmt: skip


def calcola(c: Mapping[str, int | float], filtri: frozenset[Filtro]) -> list[RepMisura]:
    """Tutti gli indicatori sulle visite. `c`: conteggi e somme in secondi di `statistiche.py`, gia sull'unione delle sedi."""
    n = {k: int(v) for k, v in c.items() if not k.startswith("s_")}
    minuti = {k: float(v) / 60 for k, v in c.items() if k.startswith("s_")}
    chiuse = n["completate"] + n["annullate"] + n["interrotte"] + n["non_eseguite"]
    iniziate, aperte = n["iniziate"], n["visite"] - chiuse
    # quante dovevano essere note: una visita senza esito puo ancora cominciare o finire; annullate e non eseguite no
    attese, da_finire = iniziate + n["da_cominciare"], n["completate"] + aperte
    misure = [
        conteggio("KPI-VIS-01", n["richieste"], "richieste"),
        conteggio("KPI-VIS-02", n["domanda"], "prestazioni"),
        rapporto("KPI-VIS-11", "rate", "percento", n["coperte"], n["domanda"]),
        rapporto("KPI-VIS-10", "rate", "percento", n["soddisfatte"], n["domanda"]),
        conteggio("KPI-VIS-03", n["visite"], "visite"),
        conteggio("KPI-VIS-04", n["completate"], "visite"),
        conteggio("KPI-VIS-05", n["annullate"], "visite"),
        conteggio("KPI-VIS-06", n["interrotte"], "visite"),
        conteggio("KPI-VIS-07", n["non_eseguite"], "visite"),
        conteggio("KPI-VIS-08", aperte, "visite"),
        rapporto("KPI-VIS-09", "rate", "percento", n["completate"], chiuse, n["visite"], "pending_outcome"),
        rapporto("KPI-VIS-12", "rate", "percento", iniziate - n["in_ritardo"], iniziate, attese, "pending_outcome"),
        rapporto("KPI-VIS-13", "mean", "minuti", minuti["s_ritardo"], iniziate, attese, "pending_outcome"),
        conteggio("KPI-VIS-14", n["in_ritardo"], "visite"),
        rapporto("KPI-VIS-14", "rate", "percento", n["in_ritardo"], iniziate, attese, "pending_outcome"),
        conteggio("KPI-VIS-15", n["in_anticipo"], "visite"),
        rapporto("KPI-VIS-15", "mean", "minuti", minuti["s_anticipo"], iniziate, attese, "pending_outcome"),
        rapporto("KPI-VIS-16", "mean", "minuti", minuti["s_durata"], n["completate"], da_finire, "pending_outcome"),
        rapporto("KPI-VIS-17", "mean", "minuti", minuti["s_durata"] - minuti["s_concordata"], n["completate"], da_finire, "pending_outcome"),
        rapporto("KPI-VIS-18", "mean", "ore", minuti["s_attesa"] / 60, n["soddisfatte"]),
        conteggio("KPI-VIS-20", n["urgenti"], "prestazioni"),
        conteggio("KPI-VIS-20", n["urgenti_soddisfatte"], "prestazioni", "satisfied"),
        rapporto("KPI-VIS-20", "rate", "percento", n["urgenti_soddisfatte"], n["urgenti"]),
        rapporto("KPI-VIS-21", "mean", "minuti", minuti["s_attesa_urgenti"], n["urgenti_soddisfatte"]),
        rapporto("KPI-VIS-22", "rate", "percento", n["stesso_operatore"], n["confrontabili"], n["coppie"]),
    ]  # fmt: skip
    return [m if filtri <= set(REGISTRO[m.metric_key].filtri) else _non_per_questo_filtro(m) for m in misure]


# --- operatori, mezzi e viaggi ---


_SECONDI = (
    "s_disponibili", "s_impegnate", "s_impegnate_dentro", "s_servizio", "s_servizio_con_tempi", "s_svolto", "s_mezzi",
    "s_mezzi_fermi", "s_viaggio", "s_margine", "s_viaggio_persone", "s_attesa_persone",
)  # fmt: skip


def _qualita(validi: int, attesi: int, manca: MotivoQualita) -> RepQualita:
    """Quanti dei fatti che servivano si conoscono. Nessun fatto atteso = si sa tutto: il totale e zero."""
    stato: StatoQualita = "complete" if validi >= attesi else "partial" if validi else "unavailable"
    return RepQualita(
        status=stato, reason=None if stato == "complete" else manca, valid_count=validi, expected_count=attesi
    )


def somma(chiave: str, misura: Misura, unita: Unita, valore: float, q: RepQualita) -> RepMisura:
    """Un totale; se parziale e la somma di cio che si conosce, e la qualita dice quanto manca (STAT-004)."""
    v = None if q.status == "unavailable" else float(valore)
    return RepMisura(
        metric_key=chiave, measure=misura, unit=unita, value=v, numerator=v, denominator=None, quality=q
    )


def assente(chiave: str, misura: Misura, unita: Unita, motivo: MotivoQualita) -> RepMisura:
    return RepMisura(
        metric_key=chiave, measure=misura, unit=unita, value=None, numerator=None, denominator=None,
        quality=RepQualita(status="unavailable", reason=motivo),
    )  # fmt: skip


def _quota(chiave: str, misura: Misura, parte: float, tutto: float, q: RepQualita) -> RepMisura:
    """Ore su ore o euro su euro, in percento."""
    if q.status != "unavailable" and tutto == 0:
        q = q.model_copy(update={"status": "not_applicable", "reason": "zero_denominator"})
    vale = q.status in ("complete", "partial")
    return RepMisura(
        metric_key=chiave, measure=misura, unit="percento", value=100 * parte / tutto if vale else None,
        numerator=parte if vale else None, denominator=None if q.status == "unavailable" else tutto, quality=q,
    )  # fmt: skip


def calcola_risorse(c: Mapping[str, Any] | None) -> list[RepMisura]:
    """`c`: conteggi e somme in secondi di `statistiche_risorse.py`; None = c'e un filtro sulle visite, che qui non ha senso."""
    n: Mapping[str, Any] = defaultdict(int) if c is None else c
    ore = {k: float(n[k]) / 3600 for k in _SECONDI}
    tutto = RepQualita(status="complete")
    giri = _qualita(int(n["giri_con_tempi"]), int(n["giri"]), "missing_data")
    tratte = _qualita(
        int(n["tratte_con_metri"]), int(n["tratte"]) + int(n["tratte_mancanti"]), "missing_data"
    )
    svolte = _qualita(
        int(n["visite_note"]),
        int(n["visite_servizio"]),
        "insufficient_coverage" if n["visite_in_piu"] else "pending_outcome",
    )
    misure = [
        somma("KPI-RIS-01", "count", "persone", n["operatori"], tutto),
        somma("KPI-RIS-02", "total", "ore_persona", ore["s_disponibili"], tutto),
        somma("KPI-RIS-03", "planned", "ore_persona", ore["s_impegnate"], tutto),
        somma("KPI-RIS-04", "planned", "ore_persona", ore["s_disponibili"] - ore["s_impegnate_dentro"], tutto),
        _quota("KPI-RIS-05", "planned_rate", ore["s_impegnate_dentro"], ore["s_disponibili"], tutto),
        somma("KPI-RIS-13", "people", "ore_persona", ore["s_impegnate"] - ore["s_impegnate_dentro"], tutto),
        somma("KPI-RIS-07", "planned", "ore_persona", ore["s_servizio"], tutto),
        somma("KPI-RIS-07", "actual", "ore_persona", ore["s_svolto"], svolte),
        assente("KPI-RIS-06", "actual", "ore_persona", "not_measured"),
        assente("KPI-RIS-06", "actual_rate", "percento", "not_measured"),
        somma("KPI-RIS-11", "count", "mezzi", n["mezzi_usati"], tutto),
        somma("KPI-RIS-11", "planned", "ore_mezzo", ore["s_mezzi"], tutto),
        somma("KPI-RIS-13", "vehicles", "ore_mezzo", ore["s_mezzi_fermi"], tutto),
        # senza gli orari di servizio di un mezzo non si sa quanto poteva lavorare (TBD-STAT-04): niente 24 ore inventate
        assente("KPI-RIS-09", "count", "mezzi", "missing_data"),
        assente("KPI-RIS-10", "total", "ore_mezzo", "missing_data"),
        assente("KPI-RIS-11", "difference", "ore_mezzo", "missing_data"),
        assente("KPI-RIS-12", "planned_rate", "percento", "missing_data"),
        assente("KPI-RIS-12", "actual_rate", "percento", "not_measured"),
        somma("KPI-LOG-01", "planned", "km", float(n["metri"]) / 1000, tratte),
        somma("KPI-LOG-02", "planned", "ore_mezzo", ore["s_viaggio"], giri),
        somma("KPI-LOG-02", "buffer", "ore_mezzo", ore["s_margine"], giri),
        somma("KPI-LOG-03", "planned", "ore_persona", ore["s_viaggio_persone"], giri),
        somma("KPI-LOG-04", "planned", "ore_persona", ore["s_attesa_persone"], giri),
        somma("KPI-LOG-05", "planned", "rientri", n["rientri"], tutto),
        _quota("KPI-LOG-06", "planned_rate", ore["s_viaggio_persone"], ore["s_servizio_con_tempi"], giri),
        # nessuna misura di strada: il telefono non segue le persone e i mezzi non hanno un localizzatore (STAT-008, TBD-STAT-03)
        assente("KPI-LOG-01", "actual", "km", "not_measured"),
        assente("KPI-LOG-02", "actual", "ore_mezzo", "not_measured"),
        assente("KPI-LOG-03", "actual", "ore_persona", "not_measured"),
        assente("KPI-LOG-04", "actual", "ore_persona", "not_measured"),
        assente("KPI-LOG-05", "actual", "rientri", "not_measured"),
        assente("KPI-LOG-06", "actual_rate", "percento", "not_measured"),
        assente("KPI-LOG-07", "difference", "km", "not_measured"),
        assente("KPI-LOG-08", "difference", "ore_mezzo", "not_measured"),
        assente("KPI-LOG-09", "difference", "ore_persona", "not_measured"),
    ]  # fmt: skip
    return [_non_per_questo_filtro(m) for m in misure] if c is None else misure


def qualifiche(righe: Sequence[Sequence[Any]]) -> list[RepQualifica]:
    """Righe di `statistiche_risorse.py`: nome, persone, secondi disponibili, impegnati, di visita previsti e svolti, visite note, attese e con piu
    operatori, e quante persone ci sono dietro ognuno dei quattro numeri."""
    esito = []
    for nome, persone, disponibili, impegnate, previsto, svolto, (note, attese, in_piu), dietro in righe:
        lavorabili, occupate, previste, svolte = dietro
        sole: list[Nascosto] = []
        if lavorabili == 1:
            sole.append("available_hours")
        if 1 in (lavorabili, occupate):
            sole.append("saturation")
        if previste == 1:
            sole.append("planned_service_hours")
        if svolte == 1:
            sole.append("actual_service_hours")
        qualita = _qualita(note, attese, "insufficient_coverage" if in_piu else "pending_outcome")
        valori: dict[Nascosto, float | None] = {
            "available_hours": disponibili / 3600,
            "saturation": 100 * impegnate / disponibili if disponibili else None,
            "planned_service_hours": previsto / 3600,
            "actual_service_hours": None if qualita.status == "unavailable" else svolto / 3600,
        }
        esito.append(
            RepQualifica(
                name=nome,
                people=persone,
                **{k: None if k in sole else v for k, v in valori.items()},
                actual_quality=qualita,
                hidden=sole,
            )
        )
    _copri(esito)
    return esito


def _copri(righe: list[RepQualifica]) -> None:
    """Con una sola cella nascosta in una colonna, il totale meno le altre la direbbe: si nasconde anche la piu piccola fra le altre."""
    campi: tuple[Nascosto, ...] = (
        "available_hours",
        "saturation",
        "planned_service_hours",
        "actual_service_hours",
    )
    for campo in campi:
        altre = [r for r in righe if campo not in r.hidden and getattr(r, campo)]
        if altre and sum(campo in r.hidden for r in righe) == 1:
            scelta = min(altre, key=lambda r: float(getattr(r, campo)))
            setattr(scelta, campo, None)
            scelta.hidden.append(campo)


# --- costi, ricavi e margini ---


def _manca(senza_tariffa: int, mancanti: int) -> MotivoQualita:
    """Una tariffa, se basta a spiegare tutto cio che manca. Altrimenti di qualche giro non si conoscono tempi o chilometri; le tariffe che
    mancano escono comunque per nome in `missing_rates`."""
    return "missing_rate" if senza_tariffa >= mancanti else "missing_data"


_COSTI: tuple[tuple[str, Misura, str], ...] = (
    ("KPI-ECO-07", "total", "totale"), ("KPI-ECO-01", "total", "personale"), ("KPI-ECO-02", "total", "servizio"), ("KPI-ECO-03", "total", "viaggio"),
    ("KPI-ECO-03", "buffer", "margine"), ("KPI-ECO-04", "total", "attesa"), ("KPI-ECO-05", "total", "chilometri"), ("KPI-ECO-06", "total", "logistica"),
)  # fmt: skip
_DESTINAZIONI: tuple[Misura, ...] = ("completed", "unproductive", "open", "unattributed")


def calcola_economia(c: Mapping[str, Any], filtrato: bool) -> list[RepMisura]:
    """`c`: i quattro gruppi di `statistiche_economia.py`. Un giro o una visita con un dato che manca resta fuori dal totale e si conta
    fra i mancanti: mai una tariffa a zero. Il prospetto del periodo non dipende dalle visite scelte, quindi con un filtro non si da."""
    vuoto = (0, 0, 0, 0)
    misure = []
    for chiave, misura, voce in _COSTI:
        noti, giri, senza, euro = c["periodo"].get(voce, vuoto)
        misure.append(somma(chiave, misura, "euro", euro, _qualita(noti, giri, _manca(senza, giri - noti))))
    noti, giri, senza, _ = c["periodo"].get("totale", vuoto)
    q = _qualita(noti, giri, _manca(senza, giri - noti))
    misure += [somma("KPI-ECO-13", d, "euro", c["destinazioni"].get(d, 0), q) for d in _DESTINAZIONI]
    if filtrato:
        misure = [_non_per_questo_filtro(m) for m in misure]
    v = c["visite"]
    n, senza = v["completate"], v["costo_senza_tariffa"]
    ricavi = _qualita(v["con_ricavo"], n, "missing_rate")
    # nel margine manca una tariffa se manca un ricavo o un costo orario
    margini = _qualita(v["con_margine"], n, _manca(v["margine_senza_tariffa"], n - v["con_margine"]))
    margine, ricavo = float(v["ricavo_margine"]) - float(v["costo_margine"]), float(v["ricavo_margine"])
    misure += [
        rapporto("KPI-ECO-08", "mean", "euro_visita", float(v["costo"]), v["con_costo"], n, _manca(senza, n - v["con_costo"])),
        rapporto("KPI-LOG-10", "mean", "euro_visita", float(v["strada"]), v["con_strada"], n, _manca(v["strada_senza_tariffa"], n - v["con_strada"])),
        somma("KPI-ECO-10", "total", "euro", v["ricavo"], ricavi),
        somma("KPI-ECO-11", "total", "euro", margine, margini),
        _quota("KPI-ECO-12", "rate", margine, ricavo, margini),
    ]  # fmt: skip
    return misure


def prestazioni(righe: Sequence[Mapping[str, Any]]) -> list[RepPrestazione]:
    esito = []
    for r in righe:
        margine = float(r["ricavo_margine"]) - float(r["costo_margine"])
        esito.append(
            RepPrestazione(
                name=r["nome"],
                completed=r["completate"],
                cost=float(r["costo"]) if r["con_costo"] else None,
                mean_cost=float(r["costo"]) / r["con_costo"] if r["con_costo"] else None,
                cost_count=r["con_costo"],
                revenue=float(r["ricavo"]) if r["con_ricavo"] else None,
                revenue_count=r["con_ricavo"],
                margin=margine if r["con_margine"] else None,
                margin_rate=100 * margine / float(r["ricavo_margine"]) if r["ricavo_margine"] else None,
                margin_count=r["con_margine"],
                unproductive=r["improduttive"],
                unproductive_cost=float(r["costo_improduttive"]) if r["improduttive_con_costo"] else None,
                unproductive_count=r["improduttive_con_costo"],
            )
        )
    return esito


# --- confronto fra due periodi ---


def differenze(questo: Sequence[RepMisura], altro: Sequence[RepMisura], finiti: bool) -> list[RepDifferenza]:
    """Una riga per misura, nell'ordine di `questo`. I due elenchi vengono dalle stesse domande, quindi hanno le stesse misure.
    Con un periodo non finito non si confronta niente, nemmeno le percentuali: fra le prestazioni richieste ci sono gia quelle dei giorni
    che devono venire, e sembrerebbe un calo (STAT-006). Un totale si confronta solo se e intero in tutti e due i periodi: altrimenti la
    differenza direbbe quanto manca, non quanto e cambiato (STAT-014). Medie e percentuali si confrontano anche parziali: la qualita resta
    accanto al numero."""
    prima = {(m.metric_key, m.measure): m for m in altro}
    esito = []
    for m in questo:
        p = prima[m.metric_key, m.measure]
        totale = m.denominator is None
        perche: Literal["missing_value", "partial_total", "period_not_finished"] | None = None
        if m.value is None or p.value is None:
            perche = "missing_value"
        elif not finiti:
            perche = "period_not_finished"
        elif totale and "partial" in (m.quality.status, p.quality.status):
            perche = "partial_total"
        assoluta = relativa = None
        if perche is None and m.value is not None and p.value is not None:
            assoluta = m.value - p.value
            # su una base nulla o negativa (un margine) la percentuale non vorrebbe dire niente
            relativa = 100 * assoluta / p.value if m.unit != "percento" and p.value > 0 else None
        esito.append(
            RepDifferenza(metric_key=m.metric_key, measure=m.measure, absolute=assoluta, relative=relativa, reason=perche)
        )  # fmt: skip
    return esito
