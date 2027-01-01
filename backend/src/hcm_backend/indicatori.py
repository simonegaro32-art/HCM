"""Registro degli indicatori statistici e loro calcolo dai conteggi (W-REP-002; REQ-REP-002, REQ-REP-008; HCM-11 §2, §4, §5;
STAT-003...007, STAT-017...019; DEC-192, DEC-193; DoR M10 §4).

Parte pura: nessun accesso al database. `statistiche.py` conta i fatti con una sola lettura e passa qui i numeri; qui si divide, si
dice quanto e completo il dato e non si arrotonda. Regole:
- zero e un valore contato; «non si puo dire» e `value = None` con il motivo, mai zero (STAT-004);
- ogni rapporto porta numeratore e denominatore: il totale di piu sedi si calcola sull'unione, mai come media (STAT-006);
- nessun indicatore per singolo operatore, nessun obiettivo, nessuna soglia, nessuna formula dell'utente (REQ-REP-008).
"""

# ruff: noqa: E501 (testi delle definizioni)
from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel

VERSIONE = "1.0.0"

Misura = Literal["count", "satisfied", "rate", "mean"]
Unita = Literal["richieste", "prestazioni", "visite", "percento", "minuti", "ore"]
Coorte = Literal["ingresso", "domanda", "appuntamento"]
Gruppo = Literal["domanda", "esiti", "puntualita", "durata", "attesa", "urgenze", "continuita"]
Filtro = Literal["service_id", "priority", "kind"]
StatoQualita = Literal["complete", "partial", "unavailable", "not_applicable"]
MotivoQualita = Literal[
    "zero_denominator", "insufficient_coverage", "pending_outcome", "filter_not_supported"
]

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
    basis: Literal["actual", "planned"]
    filters: list[Filtro]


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
    denominator: int | None
    quality: RepQualita


@dataclass(frozen=True)
class Voce:
    gruppo: Gruppo
    nome: str
    definizione: str
    coorte: Coorte
    base: Literal["actual", "planned"] = "actual"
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
}  # fmt: skip
# KPI-VIS-19 (motivi) e un elenco, non un numero: esce a parte in ogni risposta che lo chiede.
MOTIVI = "KPI-VIS-19"
REGISTRO_MOTIVI = Voce("esiti", "Motivi", "Perché le visite sono state annullate, interrotte o non eseguite, e quanta parte di quell'esito vale ciascun motivo.", "appuntamento")  # fmt: skip


def definizioni() -> list[RepDefinizione]:
    return [
        RepDefinizione(
            metric_key=chiave, version=VERSIONE, group=v.gruppo, label=v.nome, definition=v.definizione, cohort=v.coorte,
            basis=v.base, filters=list(v.filtri),
        )
        for chiave, v in {**REGISTRO, MOTIVI: REGISTRO_MOTIVI}.items()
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
