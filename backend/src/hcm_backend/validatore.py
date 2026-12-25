# ruff: noqa: E501 (testo lungo)
"""Validatore indipendente delle proposte di pianificazione (W-HUB-006, W-HUB-011; MAT-027; HCM-06 «il validatore
verifica copertura di tutti i posti, tutte le tratte, sincronizzazione, rientro, qualifiche, dotazioni e stabilita del
mezzo»; DEC-98 p.4-5; DoR M06 §7.3).

Regola PURA, senza database, orologio ne rete. NON si fida del generatore: della proposta prende solo CIO CHE SI
DECIDE (occorrenza, istante di inizio, mezzo, chi occupa quale posto, conducente, blocco) e RICOSTRUISCE da capo, con le
regole pure esistenti, ogni elemento: griglia e finestra (`slot.orari_griglia`), viaggi (`viaggi.minuti`, matrice finta),
margini (`fattibilita.Margine`), turno e sovrapposizioni dell'operatore (`fattibilita.verifica_entro_turno`), squadra
(`idoneita.verifica_conferma`), conducente (`idoneita.puo_guidare`), mezzo (`assegnazione_veicoli.libero`), blocchi
(`equipaggi.verifica_blocchi`) e visita congiunta (`equipaggi.verifica_visita_congiunta`). Una proposta falsificata
(blocco diverso dal ricalcolo, posto scoperto, operatore fuori turno, mezzo gia occupato, due cambi che si
sovrappongono) produce una violazione per occorrenza con un CODICE fisso; la conferma rifiuta tutto se ce n'e una.

Codici: quelli di D14 (`fattibilita.CODICI`), `guida_mancante`, `dati_non_disponibili` (DEC-98 p.9) e, provvisori come
gli altri, `fuori_finestra` (istante fuori dalla griglia, dalla finestra o nel passato) e `blocco_incoerente` (partenza
o rientro diversi dal ricalcolo); piu i codici di visita congiunta di DEC-84. Solo UUID e codici: nessun dato personale.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from hcm_backend import viaggi
from hcm_backend.assegnazione_veicoli import Uso, libero
from hcm_backend.equipaggi import (
    Blocco,
    Presenza,
    VisitaCongiunta,
    verifica_blocchi,
    verifica_visita_congiunta,
)
from hcm_backend.fattibilita import SENZA_MARGINE, Visita, verifica_entro_turno
from hcm_backend.idoneita import Posto, posti, puo_guidare, qualifiche_attive, verifica_conferma
from hcm_backend.slot import Occorrenza, OperatoreDati, Risorse, SedeDati, Slot, orari_griglia


@dataclass(frozen=True)
class CambioProposto:
    """Cio che una proposta decide per UNA occorrenza (nessun costo, nessuna metrica)."""

    occorrenza: Occorrenza
    inizio: datetime
    veicolo: uuid.UUID
    assegnati: tuple[tuple[Posto, uuid.UUID], ...]
    conducente: uuid.UUID
    partenza: datetime
    rientro: datetime

    @classmethod
    def da_slot(cls, occorrenza: Occorrenza, s: Slot) -> CambioProposto:
        return cls(occorrenza, s.inizio, s.veicolo, s.assegnati, s.conducente, s.partenza, s.rientro)


@dataclass(frozen=True)
class Violazione:
    occorrenza: uuid.UUID
    codice: str


def _visita(occ: Occorrenza, inizio: datetime, sede: SedeDati) -> Visita:
    """La visita con viaggi, margini e preparazione ricalcolati; `DatiNonDisponibili` senza coordinate."""
    fine = inizio + timedelta(seconds=occ.durata_s)
    andata = viaggi.minuti(sede.coordinate, occ.domicilio, inizio, sede.fuso)
    ritorno = viaggi.minuti(occ.domicilio, sede.coordinate, fine, sede.fuso)
    return Visita(
        inizio,
        fine,
        andata + sede.margine.minuti(andata) + sede.preparazione_min,
        ritorno + sede.margine.minuti(ritorno),
    )


def blocco(occ: Occorrenza, inizio: datetime, sede: SedeDati) -> tuple[datetime, datetime]:
    """Partenza e rientro del blocco di una visita che comincia a `inizio` (modifica assistita)."""
    v = _visita(occ, inizio, sede)
    return inizio - timedelta(minutes=v.viaggio_andata), v.fine + timedelta(minutes=v.viaggio_ritorno)


def _codici_cambio(c: CambioProposto, r: Risorse, adesso: datetime) -> list[str]:
    occ, sede = c.occorrenza, r.sede
    if c.inizio < adesso or c.inizio not in orari_griglia(
        occ.inizio_finestra, occ.fine_finestra, occ.durata_s, occ.modalita, sede.fuso
    ):
        return ["fuori_finestra"]
    fine = c.inizio + timedelta(seconds=occ.durata_s)
    try:
        visita = _visita(occ, c.inizio, sede)
    except viaggi.DatiNonDisponibili:
        return ["dati_non_disponibili"]
    partenza = c.inizio - timedelta(minutes=visita.viaggio_andata)
    rientro = fine + timedelta(minutes=visita.viaggio_ritorno)
    codici: list[str] = []
    if (c.partenza, c.rientro) != (partenza, rientro):
        codici.append("blocco_incoerente")
    per_id: dict[uuid.UUID, OperatoreDati] = {o.id: o for o in r.operatori}
    scelti = [o for _, o in c.assegnati]
    if len(set(scelti)) != len(scelti) or any(o not in per_id for o in scelti):
        return [*codici, "qualifica_mancante"]
    squadra = [per_id[o] for o in scelti]
    if sorted(p.qualification_id.int * 1000 + p.indice for p, _ in c.assegnati) != sorted(
        p.qualification_id.int * 1000 + p.indice for p in posti(occ.requisiti)
    ):
        codici.append("qualifica_mancante")  # posti non tutti coperti, o coperti due volte
    else:
        ok_posto = all(
            p.qualification_id in qualifiche_attive(per_id[o].profilo, occ.giorno) for p, o in c.assegnati
        )
        conferma = verifica_conferma(occ.requisiti, [o.profilo for o in squadra], occ.giorno)
        if not ok_posto or not conferma.ammessa:
            codici.append("qualifica_mancante")
    for o in squadra:
        if not o.nella_sede or not o.profilo.attivo:
            codici.append("fuori_turno")
            continue
        codice = verifica_entro_turno(o.segmenti, visita, SENZA_MARGINE, o.occupazioni)
        if codice is not None:
            codici.append(codice)
    if c.conducente not in per_id or c.conducente not in scelti:
        codici.append("guida_mancante")
    elif not puo_guidare(per_id[c.conducente].profilo, per_id[c.conducente].autorizzato_guida):
        codici.append("guida_mancante")
    mezzo = next((m for m in r.mezzi if m.id == c.veicolo), None)
    if mezzo is None or not libero(mezzo.dati, Uso(occ.id, sede.id, partenza, rientro)):
        codici.append("veicolo_indisponibile")
    if len(scelti) >= 2:
        blocco = Blocco(occ.id, sede.id, c.veicolo, frozenset(scelti), partenza, rientro, sede.id, sede.id)
        congiunta = VisitaCongiunta(
            occ.id, c.inizio, fine, frozenset(scelti), tuple(Presenza(o, occ.id, c.inizio) for o in scelti)
        )
        codici.extend(verifica_visita_congiunta(congiunta, [blocco]).codici)
    return list(dict.fromkeys(codici))


def codici(c: CambioProposto, r: Risorse, adesso: datetime) -> list[str]:
    """Codici di violazione di UN cambio, senza i controlli fra cambi: la stessa ricostruzione di `verifica`, riusata
    dalla fattibilita corrente e dai rimedi (nessuna logica duplicata)."""
    return _codici_cambio(c, r, adesso)


def verifica(cambi: Sequence[CambioProposto], risorse: Risorse, adesso: datetime) -> list[Violazione]:
    """Violazioni (una per occorrenza e codice, in ordine stabile); vuoto = proposta valida."""
    if len({c.occorrenza.id for c in cambi}) != len(cambi):
        raise ValueError("occorrenze duplicate nella proposta")
    esito: list[Violazione] = []
    for c in sorted(cambi, key=lambda c: (c.occorrenza.giorno, c.inizio, c.occorrenza.id)):
        esito.extend(Violazione(c.occorrenza.id, k) for k in _codici_cambio(c, risorse, adesso))
    # fra i cambi della stessa proposta: stesso mezzo o stesso operatore in blocchi che si sovrappongono
    blocchi = [
        Blocco(
            c.occorrenza.id,
            risorse.sede.id,
            c.veicolo,
            frozenset(o for _, o in c.assegnati) or frozenset({c.conducente}),
            c.partenza,
            c.rientro,
            risorse.sede.id,
            risorse.sede.id,
        )
        for c in cambi
        if c.partenza < c.rientro
    ]
    for vb in verifica_blocchi(blocchi):
        if vb.codice == "sovrapposizione":
            esito.extend(Violazione(b, "sovrapposizione") for b in vb.blocchi)
    visti: set[tuple[uuid.UUID, str]] = set()
    unico: list[Violazione] = []
    for v in esito:
        if (v.occorrenza, v.codice) not in visti:
            visti.add((v.occorrenza, v.codice))
            unico.append(v)
    return unico
