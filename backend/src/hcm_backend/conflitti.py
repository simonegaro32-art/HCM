# ruff: noqa: E501 (testo lungo)
"""Conflitti operativi (W-VIS-001/002/003; DEC-100 (D29), DEC-102 p.1-2, DEC-101; HCM-07:171, 240; DoR M06 §8.3).

Regole PURE, senza database, orologio ne rete: dalla causa al conflitto, chiave di deduplica, riconciliazione con i
conflitti aperti, chiusura. Un conflitto NON cambia mai la conferma della visita (HCM-07:240) e non si chiude con la
lettura di una notifica: solo con la risoluzione (rivalutazione fattibile, conferma, annullamento) o con la verifica
amministrativa, ammessa solo se la visita non e ancora non fattibile (409 `conflitto_non_risolto`).

Un solo conflitto APERTO per (visita, causa, risorsa): `chiave_dedup` ne e l'unica composizione (indice unico
parziale di 0049); un evento successivo sulla stessa chiave incrementa il contatore. Solo UUID e codici."""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from hcm_backend.fattibilita_corrente import MOTIVI, Valutazione
from hcm_backend.scadenze import CAUSA_DA_STATO

SCADENZE: tuple[str, ...] = tuple(CAUSA_DA_STATO.values())
CAUSE: tuple[str, ...] = (*(m for m in MOTIVI if m != "non_valutata"), *SCADENZE)
# evento -> causa (DEC-100, DEC-102 p.2); il riesame non ha una causa propria: valgono i motivi della valutazione
CAUSA_DA_ORIGINE: dict[str, str] = {
    "import_turni": "turno_cambiato",
    "turno_manuale": "turno_cambiato",
    "fermo_veicolo": "fermo_dopo_conferma",
    "stato_veicolo": "veicolo_indisponibile",
    "trasferimento": "trasferimento_dopo_conferma",
    "sforamento": "oltre_turno",
    "sospensione_account": "account_sospeso",
    "assenza_operatore": "assenza_dopo_conferma",
}
CAUSE_DI_OPERATORE: frozenset[str] = frozenset(
    {
        "fuori_turno", "in_pausa", "rientro_oltre_turno", "qualifica_mancante", "sovrapposizione", "guida_mancante",
        "professionista_assente", "turno_cambiato", "trasferimento_dopo_conferma", "oltre_turno", "account_sospeso",
        "assenza_dopo_conferma", "rischio_turno",
    }
)  # fmt: skip
CAUSE_DI_VEICOLO: frozenset[str] = frozenset({"veicolo_indisponibile", "fermo_dopo_conferma"})
RISOLUZIONI: tuple[str, ...] = ("rivalutazione", "conferma", "annullamento", "verifica_amministrativa")
STATI: tuple[str, ...] = ("aperto", "risolto", "verificato")


@dataclass(frozen=True)
class Riferimenti:
    visita: uuid.UUID | None = None
    occorrenza: uuid.UUID | None = None
    operatore: uuid.UUID | None = None
    veicolo: uuid.UUID | None = None

    def __post_init__(self) -> None:
        if (
            self.visita is None
            and self.occorrenza is None
            and self.operatore is None
            and self.veicolo is None
        ):
            raise ValueError("un conflitto cita almeno una visita, occorrenza, operatore o veicolo")
        if self.visita is not None and self.occorrenza is None:
            raise ValueError("una visita si cita insieme alla sua occorrenza")


@dataclass(frozen=True)
class Rilevato:
    causa: str
    rif: Riferimenti
    motivi: tuple[str, ...]
    origine: str
    chiave: str


@dataclass(frozen=True)
class Aperto:
    id: uuid.UUID
    chiave: str
    visita: uuid.UUID | None


@dataclass(frozen=True)
class Azioni:
    da_aprire: tuple[Rilevato, ...]
    da_incrementare: tuple[tuple[uuid.UUID, Rilevato], ...]


def chiave_dedup(causa: str, rif: Riferimenti) -> str:
    """Chiave di deduplica (visita, causa, risorsa): solo UUID e codici, mai testo libero."""
    if causa not in CAUSE:
        raise ValueError("causa fuori dall'elenco chiuso")

    def p(x: uuid.UUID | None) -> str:
        return "-" if x is None else str(x)

    return f"c:{causa}|v:{p(rif.visita)}|o:{p(rif.occorrenza)}|p:{p(rif.operatore)}|m:{p(rif.veicolo)}"


def rilevato(causa: str, rif: Riferimenti, origine: str, motivi: Sequence[str] = ()) -> Rilevato:
    if any(m not in MOTIVI for m in motivi):
        raise ValueError("motivo fuori dall'elenco chiuso")
    return Rilevato(causa, rif, tuple(dict.fromkeys(motivi)), origine, chiave_dedup(causa, rif))


def da_valutazione(
    origine: str,
    visita: uuid.UUID,
    occorrenza: uuid.UUID,
    valutazione: Valutazione,
    operatore: uuid.UUID | None = None,
    veicolo: uuid.UUID | None = None,
) -> list[Rilevato]:
    """Conflitti da aprire per una visita NON fattibile (o da verificare per sospensione). Per un evento la causa e
    quella dell'evento; per il riesame ogni motivo e una causa. Fattibile: nessuno. Risorsa: operatore per le cause
    di operatore, veicolo per le cause di veicolo, altrimenti solo la visita."""
    if valutazione.stato == "fattibile":
        return []
    cause = (
        [CAUSA_DA_ORIGINE[origine]]
        if origine in CAUSA_DA_ORIGINE
        else [m for m in valutazione.motivi if m in CAUSE]
    )
    esito: dict[str, Rilevato] = {}
    for c in cause:
        rif = Riferimenti(
            visita,
            occorrenza,
            operatore if c in CAUSE_DI_OPERATORE else None,
            veicolo if c in CAUSE_DI_VEICOLO else None,
        )
        r = rilevato(c, rif, origine, valutazione.motivi)
        esito.setdefault(r.chiave, r)
    return list(esito.values())


def da_scadenza(causa: str, occorrenza: uuid.UUID, origine: str = "scadenza") -> Rilevato:
    """Conflitto di scadenza (DEC-101): solo l'occorrenza, nessuna visita."""
    if causa not in SCADENZE:
        raise ValueError("non e una causa di scadenza")
    return rilevato(causa, Riferimenti(occorrenza=occorrenza), origine)


def riconcilia(rilevati: Iterable[Rilevato], aperti: Iterable[Aperto]) -> Azioni:
    """Chiave gia aperta: si incrementa il contatore del conflitto esistente; altrimenti se ne apre uno. Dentro lo
    stesso lotto una chiave vale una volta sola. Ordine stabile (per chiave)."""
    per_chiave = {a.chiave: a.id for a in aperti}
    visti: dict[str, Rilevato] = {}
    for r in rilevati:
        visti.setdefault(r.chiave, r)
    nuovi = tuple(r for k, r in sorted(visti.items()) if k not in per_chiave)
    esistenti = tuple((per_chiave[k], r) for k, r in sorted(visti.items()) if k in per_chiave)
    return Azioni(nuovi, esistenti)


def da_chiudere(
    aperti: Iterable[Aperto], visita: uuid.UUID, valutazione: Valutazione
) -> tuple[uuid.UUID, ...]:
    """Conflitti della visita da chiudere con `rivalutazione`: tutti, quando la visita torna fattibile. Un conflitto
    di scadenza (senza visita) non si chiude da qui."""
    if valutazione.stato != "fattibile":
        return ()
    return tuple(sorted((a.id for a in aperti if a.visita == visita), key=lambda u: u.int))


def transizione_ammessa(da: str, a: str) -> bool:
    """Solo da `aperto` a `risolto` o `verificato`; un conflitto chiuso non cambia piu."""
    return da == "aperto" and a in ("risolto", "verificato")


def verifica_ammessa(valutazione: Valutazione | None) -> bool:
    """La verifica amministrativa e ammessa solo se la visita non e (piu) non fattibile; senza valutazione, no."""
    return valutazione is not None and valutazione.stato != "non_fattibile"
