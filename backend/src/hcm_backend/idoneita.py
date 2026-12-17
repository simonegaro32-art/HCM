"""Idoneita degli operatori per qualifica (W-STA-001; REQ-STA-001, CA-STA-001-01, GX-STA-001; BR-RES-001).

Funzioni PURE, senza database, orologio ne rete: ricevono dati gia letti e li confrontano con i requisiti di
una revisione di prestazione (`service_role_requirement`: qualifica e numero di professionisti). Sono
l'oracolo delle prove e la base della proposta di M06; non scrivono nulla e non conoscono nomi di persone
(solo UUID).

Regole:
- Una qualifica e ATTIVA a un giorno `g` se `valid_from <= g` e (`valid_to` assente o `g < valid_to`):
  l'estremo finale e ESCLUSO, come gli intervalli del dominio (DAT-004). Una qualifica disattivata nel
  catalogo non toglie retroattivamente le associazioni gia fatte (CA-CFG-007): si impedisce solo la NUOVA
  assegnazione.
- Idoneita a un RUOLO: l'operatore e attivo e ha, al giorno, la qualifica richiesta dal ruolo. Nessuna
  matrice di abilita, livello o gerarchia fra qualifiche (REQ-STA-001): una qualifica non ne implica
  un'altra.
- Idoneita alla PRESTAZIONE: l'operatore puo occupare almeno un ruolo richiesto.
- Dotazioni (W-VEH-006, DEC-76; BR-EQP-001/003): una dotazione standard mancante rispetto ai requisiti della
  prestazione e una SEGNALAZIONE (`dotazioni_mancanti`), mai un'esclusione: non entra in
  `idoneo_alla_prestazione` ne in `copertura`. Nessuna quantita, serie o magazzino (BR-ORG-007).
- Copertura (GX-STA-001): un ruolo con `count` = n vale n POSTI distinti; ogni posto richiede un
  professionista DIVERSO e un operatore occupa AL PIU UN posto fra quelli richiesti nello stesso intervallo,
  anche se ha piu qualifiche: non si duplica per soddisfare due posti simultanei. L'assegnazione e un
  accoppiamento massimo (cammini aumentanti): trova la copertura completa ogni volta che esiste (nessun esito
  peggiore di un'assegnazione avida) ed e deterministica (operatori e posti in ordine di UUID).
- Conferma (W-STA-011; REQ-STA-011, CA-STA-011-01, DEC-82): una squadra si conferma solo se copre TUTTI i
  posti con professionisti distinti e idonei: ogni assegnato occupa un posto (nessuno senza la
  qualifica richiesta, nessuno in piu del numero richiesto). Non esiste alcun parametro di deroga: la conferma
  manuale passa dalla stessa regola (codice D14 `qualifica_mancante`). La sostituzione di un operatore e una
  nuova conferma della squadra risultante.
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal


@dataclass(frozen=True)
class QualificaOperatore:
    """Una associazione operatore-qualifica con il suo intervallo `[valid_from, valid_to)`."""

    qualification_id: uuid.UUID
    valid_from: date
    valid_to: date | None = None

    def attiva(self, giorno: date) -> bool:
        return self.valid_from <= giorno and (self.valid_to is None or giorno < self.valid_to)


@dataclass(frozen=True)
class DotazioneOperatore:
    """Una dotazione standard operatore-tipo con il suo intervallo `[valid_from, valid_to)`."""

    equipment_type_id: uuid.UUID
    valid_from: date
    valid_to: date | None = None

    def attiva(self, giorno: date) -> bool:
        return self.valid_from <= giorno and (self.valid_to is None or giorno < self.valid_to)


@dataclass(frozen=True)
class ProfiloOperatore:
    """Quanto serve a giudicare l'idoneita: identificativo, stato e associazioni. Mai nome ne codice."""

    operator_id: uuid.UUID
    attivo: bool
    qualifiche: tuple[QualificaOperatore, ...] = ()


@dataclass(frozen=True)
class RuoloRichiesto:
    """Un requisito di prestazione: la qualifica e quanti professionisti distinti servono."""

    qualification_id: uuid.UUID
    count: int


@dataclass(frozen=True)
class Posto:
    """Un posto da coprire: la qualifica e l'indice (da 0) fra i `count` posti dello stesso ruolo."""

    qualification_id: uuid.UUID
    indice: int


@dataclass(frozen=True)
class EsitoCopertura:
    """Esito dell'accoppiamento: chi occupa quale posto e quali posti restano scoperti."""

    assegnati: Mapping[Posto, uuid.UUID]
    scoperti: tuple[Posto, ...]

    @property
    def completa(self) -> bool:
        return not self.scoperti


def qualifiche_attive(profilo: ProfiloOperatore, giorno: date) -> frozenset[uuid.UUID]:
    """Qualifiche possedute al giorno; vuoto se l'operatore non e attivo (non e proponibile)."""
    if not profilo.attivo:
        return frozenset()
    return frozenset(q.qualification_id for q in profilo.qualifiche if q.attiva(giorno))


def ruoli_coperti(
    profilo: ProfiloOperatore, requisiti: Iterable[RuoloRichiesto], giorno: date
) -> frozenset[uuid.UUID]:
    """Qualifiche richieste che l'operatore puo coprire al giorno (ruoli per cui e idoneo)."""
    possedute = qualifiche_attive(profilo, giorno)
    return frozenset(r.qualification_id for r in requisiti if r.count > 0 and r.qualification_id in possedute)


def idoneo_alla_prestazione(
    profilo: ProfiloOperatore, requisiti: Iterable[RuoloRichiesto], giorno: date
) -> bool:
    """Proponibile per la prestazione: copre almeno un ruolo richiesto. Una prestazione senza requisiti di
    qualifica non esclude nessuno degli operatori attivi (nessun requisito = nessun vincolo di qualifica)."""
    elenco = tuple(requisiti)
    if not profilo.attivo:
        return False
    if not any(r.count > 0 for r in elenco):
        return True
    return bool(ruoli_coperti(profilo, elenco, giorno))


def dotazioni_mancanti(
    richieste: Iterable[uuid.UUID], possedute: Iterable[DotazioneOperatore], giorno: date
) -> tuple[uuid.UUID, ...]:
    """Tipi di dotazione richiesti dalla prestazione che l'operatore NON possiede al giorno (associazione
    aperta: `valid_from <= giorno < valid_to`). Senza doppioni, in ordine di UUID. Solo segnalazione: non
    cambia l'idoneita ne la copertura (BR-EQP-003: decide l'Amministrativo)."""
    avute = {d.equipment_type_id for d in possedute if d.attiva(giorno)}
    return tuple(sorted(set(richieste) - avute, key=lambda u: u.int))


def puo_guidare(profilo: ProfiloOperatore, autorizzato_alla_guida: bool) -> bool:
    """Oracolo unico del conducente (W-STA-007; REQ-STA-007, CA-STA-007-01, BR-RES-005).

    L'operatore e ATTIVO e autorizzato alla guida dall'azienda (`operator.driving_eligible`, vero per
    default). Nessun altro criterio: nessuna preferenza, patente, scadenza, qualifica o sede.
    Indipendente dall'idoneita alla prestazione."""
    return profilo.attivo and autorizzato_alla_guida


def posti(requisiti: Iterable[RuoloRichiesto]) -> tuple[Posto, ...]:
    """Posti distinti richiesti, in ordine stabile (qualifica, indice). Ruoli ripetuti per la stessa qualifica
    si sommano: la prestazione richiede quel numero complessivo di professionisti."""
    totali: dict[uuid.UUID, int] = {}
    for r in requisiti:
        if r.count > 0:
            totali[r.qualification_id] = totali.get(r.qualification_id, 0) + r.count
    return tuple(Posto(q, i) for q in sorted(totali, key=lambda u: u.int) for i in range(totali[q]))


def copertura(
    requisiti: Sequence[RuoloRichiesto], operatori: Iterable[ProfiloOperatore], giorno: date
) -> EsitoCopertura:
    """Accoppiamento massimo fra posti e operatori (GX-STA-001): un operatore occupa al piu un posto."""
    elenco_posti = posti(requisiti)
    candidati = sorted(
        {o.operator_id: o for o in operatori if o.attivo}.values(), key=lambda o: o.operator_id.int
    )
    possedute = {o.operator_id: qualifiche_attive(o, giorno) for o in candidati}
    adatti: dict[Posto, list[uuid.UUID]] = {
        p: [o.operator_id for o in candidati if p.qualification_id in possedute[o.operator_id]]
        for p in elenco_posti
    }
    occupato: dict[uuid.UUID, Posto] = {}  # operatore -> posto

    def assegna(posto: Posto, visti: set[uuid.UUID]) -> bool:
        for operatore in adatti[posto]:
            if operatore in visti:
                continue
            visti.add(operatore)
            if operatore not in occupato or assegna(occupato[operatore], visti):
                occupato[operatore] = posto
                return True
        return False

    scoperti = tuple(p for p in elenco_posti if not assegna(p, set()))
    per_posto = {p: o for o, p in occupato.items()}
    return EsitoCopertura(
        assegnati={p: per_posto[p] for p in elenco_posti if p in per_posto}, scoperti=scoperti
    )


@dataclass(frozen=True)
class EsitoConferma:
    """Esito della verifica di una squadra da confermare (CA-STA-011-01)."""

    scoperti: tuple[Posto, ...]
    non_idonei: tuple[uuid.UUID, ...]  # assegnati che non possono coprire alcun posto richiesto
    in_eccesso: tuple[uuid.UUID, ...]  # idonei ma oltre il numero richiesto

    @property
    def ammessa(self) -> bool:
        return not (self.scoperti or self.non_idonei or self.in_eccesso)

    @property
    def codice(self) -> Literal["qualifica_mancante", "numero_non_coerente"] | None:
        if self.scoperti or self.non_idonei:
            return "qualifica_mancante"
        return "numero_non_coerente" if self.in_eccesso else None


def verifica_conferma(
    requisiti: Sequence[RuoloRichiesto], assegnati: Iterable[ProfiloOperatore], giorno: date
) -> EsitoConferma:
    """Una squadra si conferma solo se l'accoppiamento massimo occupa tutti i posti e tutti gli assegnati.
    Nessuna deroga (non c'e parametro per forzare): vale per la proposta come per la conferma manuale."""
    squadra = list({o.operator_id: o for o in assegnati}.values())
    if not posti(requisiti):  # nessun requisito di qualifica: basta che gli assegnati siano attivi
        spenti = sorted((o.operator_id for o in squadra if not o.attivo), key=lambda u: u.int)
        return EsitoConferma((), tuple(spenti), ())
    esito = copertura(requisiti, squadra, giorno)
    occupanti = set(esito.assegnati.values())
    fuori = sorted((o for o in squadra if o.operator_id not in occupanti), key=lambda o: o.operator_id.int)
    non_idonei = tuple(o.operator_id for o in fuori if not ruoli_coperti(o, requisiti, giorno))
    in_eccesso = tuple(o.operator_id for o in fuori if ruoli_coperti(o, requisiti, giorno))
    return EsitoConferma(esito.scoperti, non_idonei, in_eccesso)


def verifica_sostituzione(
    requisiti: Sequence[RuoloRichiesto],
    assegnati: Iterable[ProfiloOperatore],
    uscente: uuid.UUID,
    entrante: ProfiloOperatore,
    giorno: date,
) -> EsitoConferma:
    """Sostituire `uscente` con `entrante` e una nuova conferma della squadra risultante (CA-STA-011-01)."""
    squadra = [o for o in assegnati if o.operator_id != uscente]
    return verifica_conferma(requisiti, [*squadra, entrante], giorno)
