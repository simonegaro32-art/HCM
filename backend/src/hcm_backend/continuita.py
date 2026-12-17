"""Continuita operatore-paziente come preferenza non vincolante (W-STA-008; REQ-STA-008, CA-STA-008-01,
TV-STA-008; HCM-03 BR-REC-002, BR-OPT-003, SC-03-09; HCM-06 MAT-015, MAT-016, MT-21, MT-22; CON-04; D17 e
DEC-84).

Regole PURE di CONFRONTO, senza database, orologio ne rete (D17: in M05 solo la regola con le prove; l'uso nel
motore e di M06, TBD-06). Solo UUID e numeri; nessun nome.

Ordine lessicografico esplicito (MAT-015; nessun peso scalare che possa invertire la precedenza): solo
soluzioni VALIDE (nessuna violazione dura), poi piu visite urgenti coperte (U), poi piu visite coperte (N),
poi minor costo (L), poi maggiore continuita (C), poi id per un esito deterministico.

- Confronto GENERALE (`migliore_generale`): la continuita decide solo tra soluzioni equivalenti nei criteri
  precedenti (stessi U, N e L): CA-STA-008-01, prima parte.
- RICORRENZE (`migliore_ricorrenza`, CON-04, MAT-016): fra le soluzioni valide con i migliori U e N, sia L*
  il costo minimo; sono ammesse quelle con L <= L* + epsilon; fra queste vince la maggiore continuita, poi il
  minor costo. La continuita non compra copertura (MT-22: un programma piu continuo che copre una visita in
  meno non prevale) ne validita. `epsilon` e OBBLIGATORIO e senza valore predefinito: la tolleranza economica
  e TBD (CON-04, HCM-06 §7) e non si inventa; il chiamante la passa dai parametri quando sara decisa.
- Metrica (`continuita`, candidata di MAT-016): numero di occorrenze assegnate all'operatore di riferimento
  della stessa occorrenza. Conta solo l'OPERATORE: la sola ripetizione del mezzo o dell'orario non e
  continuita. Scelta del riferimento e normalizzazione multiprofessionale restano TBD (MAT-016).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterable, Mapping
from dataclasses import dataclass


@dataclass(frozen=True)
class Soluzione:
    """Una soluzione candidata gia valutata dal validatore: `valida` = nessuna violazione dura."""

    id: uuid.UUID
    valida: bool
    urgenti: int  # U: visite urgenti coperte
    coperte: int  # N: visite coperte
    costo: int  # L: costo logistico in unita intere (nessun float: confronto esatto)
    continuita: int  # C: metrica di continuita

    def __post_init__(self) -> None:
        if min(self.urgenti, self.coperte, self.costo, self.continuita) < 0:
            raise ValueError("valori negativi")


def _chiave_generale(s: Soluzione) -> tuple[int, int, int, int, uuid.UUID]:
    return (-s.urgenti, -s.coperte, s.costo, -s.continuita, s.id)


def migliore_generale(soluzioni: Iterable[Soluzione]) -> Soluzione | None:
    """La migliore secondo U, N, L e poi C; None se nessuna e valida."""
    valide = [s for s in soluzioni if s.valida]
    return min(valide, key=_chiave_generale) if valide else None


def migliore_ricorrenza(soluzioni: Iterable[Soluzione], epsilon: int) -> Soluzione | None:
    """CON-04: a pari U e N, la piu continua entro L* + epsilon, poi la meno costosa (o None)."""
    if epsilon < 0:
        raise ValueError("tolleranza negativa")
    valide = [s for s in soluzioni if s.valida]
    if not valide:
        return None
    u = max(s.urgenti for s in valide)
    n = max(s.coperte for s in valide if s.urgenti == u)
    pari = [s for s in valide if s.urgenti == u and s.coperte == n]
    soglia = min(s.costo for s in pari) + epsilon
    return min((s for s in pari if s.costo <= soglia), key=lambda s: (-s.continuita, s.costo, s.id))


def continuita(
    assegnazioni: Mapping[uuid.UUID, uuid.UUID], riferimento: Mapping[uuid.UUID, uuid.UUID]
) -> int:
    """Occorrenze (id -> operatore) assegnate all'operatore di riferimento della stessa occorrenza."""
    return sum(1 for occ, op in assegnazioni.items() if riferimento.get(occ) == op)
