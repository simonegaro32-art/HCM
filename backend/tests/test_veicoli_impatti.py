"""TV-VEH-008 (parte di dominio, W-VEH-008): impatti di un'indisponibilita manuale su un veicolo gia
prenotato. Prove pure: gli impegni reali (occupazioni W-VEH-001, visite M06) arrivano dopo; la
registrazione immediata dell'indisponibilita e provata in `test_veicoli_api.py` (W-VEH-002)."""

from __future__ import annotations

import uuid
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from hcm_backend.veicoli_impatti import (
    MASSIMO_ALTERNATIVE,
    Impegno,
    StatoVeicolo,
    impegni_in_conflitto,
    veicoli_alternativi,
)

ORA = timedelta(hours=1)
T0 = datetime(2026, 12, 14, 8, 0, tzinfo=UTC)


def uid(n: int) -> uuid.UUID:
    return uuid.UUID(int=n)


def impegno(n: int, da_ore: int, a_ore: int, confermato: bool = True) -> Impegno:
    return Impegno(uid(n), T0 + da_ore * ORA, T0 + a_ore * ORA, confermato)


def test_blocco_su_veicolo_prenotato_rende_evidente_il_conflitto_senza_toccare_gli_impegni() -> None:
    impegni = [impegno(3, 6, 7), impegno(1, 1, 2), impegno(2, 3, 4, confermato=False)]
    copia = list(impegni)
    libero = StatoVeicolo("M1", "attivo")
    assert impegni_in_conflitto(libero, impegni) == []

    # guasto dalle 10:30 alle 12:00: tocca solo l'impegno 11-12 (uid 2)
    guasto = replace(libero, blocchi=((T0 + 2.5 * ORA, T0 + 4 * ORA),))
    assert [i.id for i in impegni_in_conflitto(guasto, impegni)] == [uid(2)]

    # senza fine nota: tutto cio che finisce dopo l'inizio, ordinato per inizio
    senza_fine = replace(libero, blocchi=((T0 + 1.5 * ORA, None),))
    assert [i.id for i in impegni_in_conflitto(senza_fine, impegni)] == [uid(1), uid(2), uid(3)]

    # nessuna modifica silente: stessi oggetti, stesso ordine, conferme intatte
    assert impegni == copia
    assert all(i.confermato for i in impegni if i.id != uid(2))


def test_adiacenza_non_e_conflitto_e_veicolo_non_attivo_li_blocca_tutti() -> None:
    impegni = [impegno(1, 0, 1), impegno(2, 2, 3)]
    adiacente = StatoVeicolo("M1", "attivo", ((T0 + ORA, T0 + 2 * ORA),))
    assert impegni_in_conflitto(adiacente, impegni) == []
    spento = StatoVeicolo("M1", "non_attivo")
    assert [i.id for i in impegni_in_conflitto(spento, impegni)] == [uid(1), uid(2)]


def test_alternative_al_massimo_tre_disponibili_per_tutto_l_intervallo_in_ordine_stabile() -> None:
    bloccato = uid(100)
    da_proporre = impegno(1, 1, 3)
    candidati = {
        bloccato: StatoVeicolo("A0", "attivo", ((T0, None),)),
        uid(101): StatoVeicolo("d4", "attivo"),
        uid(102): StatoVeicolo("B2", "attivo"),
        uid(103): StatoVeicolo("c3", "attivo", ((T0 + 3 * ORA, None),)),  # adiacente: va bene
        uid(104): StatoVeicolo("a1", "attivo", ((T0 + 2 * ORA, T0 + 4 * ORA),)),  # parziale: no
        uid(105): StatoVeicolo("A1", "non_attivo"),
        uid(106): StatoVeicolo("e5", "attivo"),
    }
    assert MASSIMO_ALTERNATIVE == 3
    assert veicoli_alternativi(da_proporre, candidati, bloccato) == [uid(102), uid(103), uid(101)]
    assert veicoli_alternativi(da_proporre, {bloccato: candidati[bloccato]}, bloccato) == []


def test_impegno_vuoto_rifiutato() -> None:
    with pytest.raises(ValueError):
        Impegno(uid(1), T0, T0)
