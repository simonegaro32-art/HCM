"""Dotazioni mancanti, funzione pura (W-VEH-006; REQ-VEH-006, CA-VEH-006-01, TV-VEH-006; DEC-76).

Senza database: sempre eseguita. Oracolo della segnalazione: una dotazione non posseduta si segnala, non
esclude (nessun effetto su idoneita e copertura). Dati sintetici: solo UUID."""

from __future__ import annotations

import uuid
from datetime import date

from hcm_backend.idoneita import (
    DotazioneOperatore,
    ProfiloOperatore,
    QualificaOperatore,
    RuoloRichiesto,
    copertura,
    dotazioni_mancanti,
    idoneo_alla_prestazione,
)

G = date(2030, 1, 7)
Q = uuid.UUID(int=1)
T1, T2, T3 = (uuid.UUID(int=n) for n in (11, 12, 13))


def test_nessuna_richiesta_nessuna_mancanza() -> None:
    assert dotazioni_mancanti([], [], G) == ()
    assert dotazioni_mancanti([], [DotazioneOperatore(T1, G)], G) == ()


def test_senza_dotazioni_mancano_tutte_le_richieste_senza_doppioni_in_ordine_di_uuid() -> None:
    assert dotazioni_mancanti([T3, T1, T3, T2], [], G) == (T1, T2, T3)


def test_il_posseduto_non_manca_e_le_altre_si() -> None:
    assert dotazioni_mancanti([T1, T2], [DotazioneOperatore(T1, G)], G) == (T2,)
    assert dotazioni_mancanti([T1], [DotazioneOperatore(T1, G), DotazioneOperatore(T2, G)], G) == ()


def test_intervallo_inizio_incluso_fine_esclusa() -> None:
    d = DotazioneOperatore(T1, date(2030, 1, 7), date(2030, 1, 10))
    assert dotazioni_mancanti([T1], [d], date(2030, 1, 6)) == (T1,)  # prima dell'inizio
    assert dotazioni_mancanti([T1], [d], date(2030, 1, 7)) == ()  # inizio incluso
    assert dotazioni_mancanti([T1], [d], date(2030, 1, 9)) == ()
    assert dotazioni_mancanti([T1], [d], date(2030, 1, 10)) == (T1,)  # fine esclusa
    assert dotazioni_mancanti([T1], [DotazioneOperatore(T1, G, G)], G) == (T1,)  # intervallo vuoto


def test_piu_associazioni_dello_stesso_tipo_basta_una_attiva() -> None:
    storico = [DotazioneOperatore(T1, date(2030, 1, 1), date(2030, 1, 5)), DotazioneOperatore(T1, G)]
    assert dotazioni_mancanti([T1], storico, G) == ()
    assert dotazioni_mancanti([T1], storico, date(2030, 1, 5)) == (T1,)


def test_la_mancanza_e_solo_una_segnalazione_idoneita_e_copertura_non_cambiano() -> None:
    profilo = ProfiloOperatore(uuid.UUID(int=99), True, (QualificaOperatore(Q, G),))
    requisiti = [RuoloRichiesto(Q, 1)]
    prima = (idoneo_alla_prestazione(profilo, requisiti, G), copertura(requisiti, [profilo], G).completa)
    assert dotazioni_mancanti([T1], [], G) == (T1,)  # manca la dotazione ...
    assert prima == (True, True)  # ... e l'operatore resta idoneo e copre il posto
    assert (
        idoneo_alla_prestazione(profilo, requisiti, G),
        copertura(requisiti, [profilo], G).completa,
    ) == prima
