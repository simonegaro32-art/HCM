# ruff: noqa: E501 (testo lungo)
"""Validatore indipendente delle proposte di pianificazione (W-HUB-006, W-HUB-011; MAT-027; HCM-06 «il validatore
verifica copertura di tutti i posti, tutte le tratte, sincronizzazione, rientro, qualifiche, dotazioni e stabilita del
mezzo»; DEC-98 p.4-5; DoR M06 §7.3).

Regola PURA, senza database, orologio ne rete. NON si fida del generatore: della proposta prende solo CIO CHE SI
DECIDE (occorrenza, istante di inizio, mezzo, chi occupa quale posto, conducente, blocco) e RICOSTRUISCE da capo, con le
regole pure esistenti, ogni elemento: griglia e finestra (`slot.orari_griglia`), viaggi (`SedeDati.tempi`),
margini (`fattibilita.Margine`), turno e sovrapposizioni dell'operatore (`fattibilita.verifica_entro_turno`), squadra
(`idoneita.verifica_conferma`), conducente (`idoneita.puo_guidare`), mezzo (`assegnazione_veicoli.libero`), blocchi
(`equipaggi.verifica_blocchi`) e visita congiunta (`equipaggi.verifica_visita_congiunta`). Una proposta falsificata
(blocco diverso dal ricalcolo, posto scoperto, operatore fuori turno, mezzo gia occupato, due cambi che si
sovrappongono, un giro in cui una tratta non arriva in orario o che nel frattempo e cambiato, due visite nuove dello
stesso giro che non lo raccontano uguale) produce una violazione per occorrenza con un CODICE fisso; la conferma rifiuta tutto se ce n'e una.

Codici: quelli di D14 (`fattibilita.CODICI`), `guida_mancante`, `dati_non_disponibili` (DEC-98 p.9) e, provvisori come
gli altri, `fuori_finestra` (istante fuori dalla griglia, dalla finestra o nel passato) e `blocco_incoerente` (partenza
o rientro diversi dal ricalcolo); piu i codici di visita congiunta di DEC-84. Solo UUID e codici: nessun dato personale.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from hcm_backend import giri, viaggi
from hcm_backend.assegnazione_veicoli import Uso, libero
from hcm_backend.equipaggi import (
    Blocco,
    Presenza,
    VisitaCongiunta,
    verifica_blocchi,
    verifica_visita_congiunta,
)
from hcm_backend.fattibilita import SENZA_MARGINE, verifica_entro_turno
from hcm_backend.idoneita import Posto, posti, puo_guidare, qualifiche_attive, verifica_conferma
from hcm_backend.slot import (
    Occorrenza,
    OperatoreDati,
    Risorse,
    SedeDati,
    Slot,
    orari_griglia,
    senza_giri,
    visita_del_percorso,
)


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
    # visita dentro un giro (DEC-119): le altre visite del giro; `blocchi` = i giri confermati che il giro nuovo
    # sostituisce (vuoto per una visita gia confermata, che si valuta com'e)
    vicine: tuple[giri.Fermata, ...] = ()
    blocchi: tuple[uuid.UUID, ...] = ()
    # le altre visite NUOVE della stessa proposta nello stesso giro (DEC-128): hanno un cambio proprio, che deve dire lo
    # stesso giro
    compagne: tuple[giri.Fermata, ...] = ()
    # il giro proposto non si puo piu fare com'era perche mancano visite non scelte (`pianificazione.cambi_scelti`)
    giro_da_rifare: bool = False

    @property
    def fermata(self) -> giri.Fermata:
        return giri.Fermata(
            self.occorrenza.id, self.inizio, self.occorrenza.durata_s, self.occorrenza.domicilio
        )

    @classmethod
    def da_slot(cls, occorrenza: Occorrenza, s: Slot) -> CambioProposto:
        return cls(
            occorrenza,
            s.inizio,
            s.veicolo,
            s.assegnati,
            s.conducente,
            s.partenza,
            s.rientro,
            s.vicine,
            s.blocchi,
            s.compagne,
        )


@dataclass(frozen=True)
class Violazione:
    occorrenza: uuid.UUID
    codice: str


def percorso(c: CambioProposto, sede: SedeDati) -> giri.Percorso:
    """Il giro della visita ricalcolato da capo; `DatiNonDisponibili` senza coordinate."""
    return giri.calcola([c.fermata, *c.vicine, *c.compagne], sede)


def blocco(occ: Occorrenza, inizio: datetime, sede: SedeDati) -> tuple[datetime, datetime]:
    """Partenza e rientro dell'uscita sua di una visita che comincia a `inizio` (modifica assistita)."""
    p = giri.calcola([giri.Fermata(occ.id, inizio, occ.durata_s, occ.domicilio)], sede)
    return p.partenza, p.rientro


def _basi_valide(c: CambioProposto, r: Risorse, adesso: datetime) -> bool:
    """I giri da sostituire esistono ancora, non sono partiti, hanno lo stesso mezzo e la stessa squadra e contengono
    esattamente le visite `vicine`: un giro cambiato nel frattempo ha un altro identificativo."""
    basi = [g for g in r.giri if g.id in c.blocchi]
    return (
        len(basi) == len(set(c.blocchi)) == len(c.blocchi)
        and all(
            g.partenza > adesso
            and g.veicolo == c.veicolo
            and g.conducente == c.conducente
            and g.equipaggio == {o for _, o in c.assegnati}
            for g in basi
        )
        and giri.ordina(f for g in basi for f in g.fermate) == giri.ordina(c.vicine)
    )


def _codici_cambio(c: CambioProposto, r: Risorse, adesso: datetime) -> list[str]:
    occ, sede = c.occorrenza, r.sede
    if c.inizio < adesso or c.inizio not in orari_griglia(
        occ.inizio_finestra, occ.fine_finestra, occ.durata_s, occ.modalita, sede.fuso
    ):
        return ["fuori_finestra"]
    fine = c.inizio + timedelta(seconds=occ.durata_s)
    try:
        p = percorso(c, sede)
    except viaggi.DatiNonDisponibili:
        return ["dati_non_disponibili"]
    visita, partenza, rientro = visita_del_percorso(p), p.partenza, p.rientro
    codici: list[str] = []
    if partenza < adesso:  # la stessa regola di `slot.cerca`: il mezzo dovrebbe essere gia partito
        codici.append("fuori_finestra")
    if (c.partenza, c.rientro) != (partenza, rientro) or not p.in_orario or c.giro_da_rifare:
        codici.append("blocco_incoerente")
    if c.blocchi:
        if not _basi_valide(c, r, adesso):
            codici.append("blocco_incoerente")
        r = senza_giri(r, c.blocchi)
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


def _giri_nuovi(cambi: Sequence[CambioProposto]) -> tuple[list[tuple[CambioProposto, ...]], set[uuid.UUID]]:
    """I cambi raccolti per giro, e le occorrenze il cui giro non e raccontato allo stesso modo da tutte le sue visite."""
    per_id = {c.occorrenza.id: c for c in cambi}
    gruppi: dict[frozenset[uuid.UUID], tuple[CambioProposto, ...]] = {}
    incoerenti: set[uuid.UUID] = set()
    for c in cambi:
        insieme = frozenset({c.occorrenza.id, *(f.occorrenza for f in c.compagne)})
        membri = tuple(per_id[i] for i in sorted(insieme, key=lambda u: u.int) if i in per_id)
        dette = giri.ordina([c.fermata, *c.compagne])
        if len(membri) != len(insieme) or any(
            giri.ordina([x.fermata, *x.compagne]) != dette
            or (x.veicolo, x.conducente, x.partenza, x.rientro)
            != (c.veicolo, c.conducente, c.partenza, c.rientro)
            or {o for _, o in x.assegnati} != {o for _, o in c.assegnati}
            or (set(x.blocchi), giri.ordina(x.vicine)) != (set(c.blocchi), giri.ordina(c.vicine))
            for x in membri
        ):
            incoerenti.add(c.occorrenza.id)
            gruppi[frozenset({c.occorrenza.id})] = (c,)
        else:
            gruppi[insieme] = membri
    return list(gruppi.values()), incoerenti


def verifica(cambi: Sequence[CambioProposto], risorse: Risorse, adesso: datetime) -> list[Violazione]:
    """Violazioni (una per occorrenza e codice, in ordine stabile); vuoto = proposta valida."""
    if len({c.occorrenza.id for c in cambi}) != len(cambi):
        raise ValueError("occorrenze duplicate nella proposta")
    esito: list[Violazione] = []
    for c in sorted(cambi, key=lambda c: (c.occorrenza.giorno, c.inizio, c.occorrenza.id)):
        esito.extend(Violazione(c.occorrenza.id, k) for k in _codici_cambio(c, risorse, adesso))
    # fra i giri della stessa proposta: stesso mezzo o stesso operatore in blocchi che si sovrappongono
    gruppi, incoerenti = _giri_nuovi(cambi)
    esito.extend(Violazione(o, "blocco_incoerente") for o in sorted(incoerenti, key=lambda u: u.int))
    membri = {g[0].occorrenza.id: [c.occorrenza.id for c in g] for g in gruppi}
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
        for c, *_ in gruppi
        if c.partenza < c.rientro
    ]
    for vb in verifica_blocchi(blocchi):
        if vb.codice == "sovrapposizione":
            esito.extend(Violazione(o, "sovrapposizione") for b in vb.blocchi for o in membri[b])
    visti: set[tuple[uuid.UUID, str]] = set()
    unico: list[Violazione] = []
    for v in esito:
        if (v.occorrenza, v.codice) not in visti:
            visti.add((v.occorrenza, v.codice))
            unico.append(v)
    return unico
