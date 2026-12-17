"""Continuita operatore-paziente, regola pura di confronto (W-STA-008; REQ-STA-008, CA-STA-008-01, TV-STA-008;
BR-REC-002, BR-OPT-003, SC-03-09, MAT-015/016, MT-21, MT-22; D17). Dati sintetici."""

from __future__ import annotations

import uuid

import pytest

from hcm_backend.continuita import Soluzione, continuita, migliore_generale, migliore_ricorrenza

A, B, C = uuid.UUID(int=1), uuid.UUID(int=2), uuid.UUID(int=3)
O1, O2 = uuid.UUID(int=11), uuid.UUID(int=12)
X1, X2, X3 = uuid.UUID(int=21), uuid.UUID(int=22), uuid.UUID(int=23)


def sol(
    i: uuid.UUID, *, valida: bool = True, u: int = 0, n: int = 10, costo: int = 100, c: int = 0
) -> Soluzione:
    return Soluzione(i, valida, u, n, costo, c)


def test_ca_generale_continuita_solo_a_parita_dei_criteri_precedenti() -> None:
    assert migliore_generale([sol(A, c=1), sol(B, c=5)]) == sol(B, c=5)  # equivalenti: vince la continuita
    assert migliore_generale([sol(A, costo=99, c=0), sol(B, costo=100, c=9)]) == sol(A, costo=99, c=0)
    assert migliore_generale([sol(A, n=11), sol(B, n=10, c=9)]) == sol(A, n=11)
    assert migliore_generale([sol(A, u=1, n=9), sol(B, u=0, n=10, c=9)]) == sol(A, u=1, n=9)
    assert migliore_generale([sol(A, valida=False, c=9), sol(B)]) == sol(B)
    assert migliore_generale([sol(A, valida=False)]) is None
    assert migliore_generale([sol(B), sol(A)]) == sol(A)  # spareggio deterministico per id


def test_ca_ricorrenza_entro_tolleranza_vince_la_continuita_mt_21() -> None:
    scelta = migliore_ricorrenza(
        [sol(A, costo=100, c=1), sol(B, costo=108, c=4), sol(C, costo=120, c=9)], epsilon=10
    )
    assert scelta == sol(B, costo=108, c=4)  # C oltre L* + epsilon
    assert migliore_ricorrenza([sol(A, costo=100, c=1), sol(B, costo=108, c=4)], epsilon=0) == sol(
        A, costo=100, c=1
    )
    # a pari continuita entro tolleranza: la meno costosa
    assert migliore_ricorrenza([sol(A, costo=105, c=4), sol(B, costo=101, c=4)], epsilon=10) == sol(
        B, costo=101, c=4
    )


def test_ca_ricorrenza_non_riduce_copertura_ne_validita_mt_22() -> None:
    assert migliore_ricorrenza([sol(A, n=10, c=0), sol(B, n=9, costo=90, c=9)], epsilon=1000) == sol(
        A, n=10, c=0
    )
    assert migliore_ricorrenza([sol(A, u=2, c=0), sol(B, u=1, n=11, c=9)], epsilon=1000) == sol(A, u=2, c=0)
    assert migliore_ricorrenza([sol(A, c=0), sol(B, valida=False, c=9)], epsilon=1000) == sol(A, c=0)
    assert migliore_ricorrenza([], epsilon=5) is None


def test_tolleranza_obbligatoria_e_non_negativa() -> None:
    with pytest.raises(TypeError):
        migliore_ricorrenza([sol(A)])  # type: ignore[call-arg]
    with pytest.raises(ValueError, match="negativa"):
        migliore_ricorrenza([sol(A)], epsilon=-1)
    with pytest.raises(ValueError, match="negativi"):
        sol(A, costo=-1)


def test_metrica_conta_solo_l_operatore_di_riferimento() -> None:
    riferimento = {X1: O1, X2: O1, X3: O2}
    assert continuita({X1: O1, X2: O2, X3: O2}, riferimento) == 2
    assert continuita({X1: O2}, riferimento) == 0
    assert continuita({uuid.UUID(int=99): O1}, riferimento) == 0  # occorrenza senza riferimento
