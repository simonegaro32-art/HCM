"""Idoneita per qualifica e copertura dei posti (W-STA-001; REQ-STA-001, CA-STA-001-01, TV-STA-001, GX-
STA-001).

Funzioni pure, senza database: sempre eseguite. Oracolo di L02-L03: due qualifiche allo stesso operatore lo
rendono proponibile per le prestazioni idonee e lo escludono per una qualifica mancante; un operatore non
copre due posti simultanei (GX-STA-001); l'assegnazione trova la copertura completa ogni volta che esiste
(confronto con la ricerca esaustiva su istanze casuali con seme fisso). Dati sintetici: solo UUID."""

from __future__ import annotations

import itertools
import random
import uuid
from datetime import date

from hcm_backend.idoneita import (
    ProfiloOperatore,
    QualificaOperatore,
    RuoloRichiesto,
    copertura,
    idoneo_alla_prestazione,
    posti,
    qualifiche_attive,
    ruoli_coperti,
)

G = date(2030, 1, 7)
Q1, Q2, Q3 = (uuid.UUID(int=n) for n in (1, 2, 3))


def op(n: int, *qualifiche: uuid.UUID, attivo: bool = True) -> ProfiloOperatore:
    return ProfiloOperatore(
        uuid.UUID(int=1000 + n), attivo, tuple(QualificaOperatore(q, date(2030, 1, 1)) for q in qualifiche)
    )


def test_la_qualifica_vale_da_valid_from_incluso_a_valid_to_escluso() -> None:
    p = ProfiloOperatore(
        uuid.uuid4(),
        True,
        (
            QualificaOperatore(Q1, date(2030, 1, 7), date(2030, 2, 1)),
            QualificaOperatore(Q2, date(2030, 1, 8)),
        ),
    )
    assert qualifiche_attive(p, date(2030, 1, 6)) == frozenset()  # prima dell'inizio
    assert qualifiche_attive(p, date(2030, 1, 7)) == {Q1}  # inizio incluso
    assert qualifiche_attive(p, date(2030, 1, 8)) == {Q1, Q2}
    assert qualifiche_attive(p, date(2030, 1, 31)) == {Q1, Q2}
    assert qualifiche_attive(p, date(2030, 2, 1)) == {Q2}  # fine ESCLUSA: dal 1 febbraio non piu


def test_un_operatore_non_attivo_non_ha_qualifiche_attive_e_non_e_proponibile() -> None:
    p = op(1, Q1, Q2, attivo=False)
    assert qualifiche_attive(p, G) == frozenset()
    assert not idoneo_alla_prestazione(p, [RuoloRichiesto(Q1, 1)], G)
    assert not idoneo_alla_prestazione(p, [], G)


def test_ca_sta_001_01_due_qualifiche_proponibile_per_le_idonee_escluso_per_la_mancante() -> None:
    """TV-STA-001: due qualifiche allo stesso operatore; proposto per le prestazioni idonee, escluso per la
    qualifica mancante."""
    p = op(1, Q1, Q2)
    assert idoneo_alla_prestazione(p, [RuoloRichiesto(Q1, 1)], G)  # prestazione che richiede la prima
    assert idoneo_alla_prestazione(p, [RuoloRichiesto(Q2, 1)], G)  # ... e quella che richiede la seconda
    assert not idoneo_alla_prestazione(p, [RuoloRichiesto(Q3, 1)], G)  # qualifica mancante: escluso
    assert ruoli_coperti(p, [RuoloRichiesto(Q1, 1), RuoloRichiesto(Q3, 1)], G) == {Q1}
    # una qualifica non ne implica un'altra: nessuna gerarchia, nessun livello
    assert not idoneo_alla_prestazione(op(2, Q1), [RuoloRichiesto(Q2, 1)], G)
    # prestazione senza requisiti di qualifica: nessun vincolo (ma solo operatori attivi)
    assert idoneo_alla_prestazione(op(3), [], G)
    assert idoneo_alla_prestazione(op(3), [RuoloRichiesto(Q1, 0)], G)


def test_gx_sta_001_un_operatore_non_copre_due_posti_simultanei() -> None:
    """Due qualifiche del medesimo operatore richieste nello stesso intervallo come due professionisti
    distinti: non lo si duplica per soddisfare due posti."""
    doppia = [RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1)]
    solo = op(1, Q1, Q2)
    esito = copertura(doppia, [solo], G)
    assert not esito.completa
    assert len(esito.assegnati) == 1 and len(esito.scoperti) == 1  # un posto coperto, uno scoperto
    # col secondo professionista la copertura e completa, con DUE operatori distinti
    esito = copertura(doppia, [solo, op(2, Q2)], G)
    assert esito.completa
    assert len(set(esito.assegnati.values())) == 2
    # lo stesso ruolo richiesto due volte vale due posti: uno solo non basta
    due = [RuoloRichiesto(Q1, 2)]
    assert not copertura(due, [op(1, Q1)], G).completa
    assert copertura(due, [op(1, Q1), op(2, Q1)], G).completa
    # un operatore ripetuto nell'elenco conta una volta
    assert not copertura(due, [op(1, Q1), op(1, Q1)], G).completa
    # ruoli ripetuti per la stessa qualifica si sommano
    assert len(posti([RuoloRichiesto(Q1, 1), RuoloRichiesto(Q1, 2), RuoloRichiesto(Q2, 0)])) == 3


def test_la_copertura_trova_la_soluzione_anche_quando_l_assegnazione_avida_fallirebbe() -> None:
    # A ha Q1 e Q2, B solo Q1: se A prendesse Q1, B non coprirebbe Q2: l'accoppiamento le riassegna.
    esito = copertura([RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1)], [op(1, Q1, Q2), op(2, Q1)], G)
    assert esito.completa
    per_qualifica = {p.qualification_id: o for p, o in esito.assegnati.items()}
    assert per_qualifica[Q2] == op(1).operator_id and per_qualifica[Q1] == op(2).operator_id


def test_la_copertura_considera_il_giorno_lo_stato_e_la_qualifica_scaduta() -> None:
    scaduta = ProfiloOperatore(
        uuid.uuid4(), True, (QualificaOperatore(Q1, date(2030, 1, 1), date(2030, 1, 7)),)
    )
    assert not copertura([RuoloRichiesto(Q1, 1)], [scaduta], G).completa  # scaduta proprio il giorno G
    assert copertura([RuoloRichiesto(Q1, 1)], [scaduta], date(2030, 1, 6)).completa
    assert not copertura([RuoloRichiesto(Q1, 1)], [op(1, Q1, attivo=False)], G).completa
    assert copertura([], [], G).completa  # niente da coprire


def test_la_copertura_e_deterministica_e_non_dipende_dall_ordine_dell_elenco() -> None:
    operatori = [op(n, *q) for n, q in enumerate([(Q1, Q2), (Q1,), (Q2, Q3), (Q3,)], start=1)]
    requisiti = [RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1), RuoloRichiesto(Q3, 1)]
    attesa = copertura(requisiti, operatori, G)
    assert attesa.completa
    for permutazione in itertools.permutations(operatori):
        assert copertura(requisiti, list(permutazione), G) == attesa


def _esaustiva(requisiti: list[RuoloRichiesto], operatori: list[ProfiloOperatore], giorno: date) -> int:
    """Massimo numero di posti coperti, per ricerca esaustiva (oracolo indipendente dall'accoppiamento)."""
    elenco = posti(requisiti)
    possedute = [qualifiche_attive(o, giorno) for o in operatori]
    migliore = 0

    def cerca(i: int, usati: frozenset[int], coperti: int) -> None:
        nonlocal migliore
        migliore = max(migliore, coperti)
        if i == len(elenco):
            return
        cerca(i + 1, usati, coperti)  # posto lasciato scoperto
        for k, q in enumerate(possedute):
            if k not in usati and elenco[i].qualification_id in q:
                cerca(i + 1, usati | {k}, coperti + 1)

    cerca(0, frozenset(), 0)
    return migliore


def test_la_copertura_e_massima_su_istanze_casuali_con_seme_fisso() -> None:
    rng = random.Random(20301)  # noqa: S311 (seme fisso di prova, nessun uso crittografico)
    qualifiche = [Q1, Q2, Q3, uuid.UUID(int=4)]
    for _ in range(300):
        operatori = [
            op(n, *rng.sample(qualifiche, rng.randint(0, 3)), attivo=rng.random() > 0.15)
            for n in range(rng.randint(0, 5))
        ]
        requisiti = [RuoloRichiesto(q, rng.randint(1, 2)) for q in rng.sample(qualifiche, rng.randint(0, 3))]
        esito = copertura(requisiti, operatori, G)
        totale = len(posti(requisiti))
        assert len(esito.assegnati) == _esaustiva(requisiti, operatori, G)
        assert len(esito.assegnati) + len(esito.scoperti) == totale
        assert len(set(esito.assegnati.values())) == len(esito.assegnati)  # nessun operatore su due posti
        for posto, operatore in esito.assegnati.items():  # ogni assegnato ha davvero la qualifica richiesta
            profilo = next(o for o in operatori if o.operator_id == operatore)
            assert posto.qualification_id in qualifiche_attive(profilo, G)


# --- W-STA-007: abilitazione alla guida (REQ-STA-007, CA-STA-007-01, TV-STA-007, GX-STA-007) -----


def test_puo_guidare_solo_se_attivo_e_autorizzato_nessun_altro_criterio() -> None:
    from hcm_backend.idoneita import puo_guidare

    for attivo in (True, False):
        for autorizzato in (True, False):
            assert puo_guidare(op(1, Q1, attivo=attivo), autorizzato) is (attivo and autorizzato)
    # nessuna qualifica, nessuna sede, nessuna prestazione: il conducente non dipende da altro
    assert puo_guidare(op(2), True)
    assert not puo_guidare(op(3, Q1, Q2), False)


def test_la_guida_non_cambia_l_idoneita_alla_prestazione() -> None:
    from hcm_backend.idoneita import puo_guidare

    p = op(1, Q1)
    assert idoneo_alla_prestazione(p, [RuoloRichiesto(Q1, 1)], G)
    assert not puo_guidare(p, False)  # non autorizzato alla guida: resta idoneo alla prestazione
    assert idoneo_alla_prestazione(p, [RuoloRichiesto(Q1, 1)], G)


def test_sta_009_il_profilo_di_idoneita_non_ha_preferenze_ne_zone() -> None:
    """GX-STA-009 / CA-STA-009-01: l'oracolo giudica solo identita, stato e qualifiche; nessun campo di
    preferenza personale o zona preferita puo entrare nella selezione."""
    import dataclasses

    assert [f.name for f in dataclasses.fields(ProfiloOperatore)] == ["operator_id", "attivo", "qualifiche"]
    campi = [f.name for f in dataclasses.fields(QualificaOperatore)]
    assert campi == ["qualification_id", "valid_from", "valid_to"]


def test_sta_009_stesso_profilo_qualifiche_stesso_esito_in_ogni_ordine() -> None:
    """GX-STA-009: operatori con lo stesso profilo di qualifiche hanno lo stesso esito di idoneita e la
    copertura non dipende dall'ordine in cui arrivano (nessun criterio nascosto di preferenza)."""
    gemelli = [op(n, Q1, Q2) for n in range(1, 6)]
    requisiti = [RuoloRichiesto(Q1, 1), RuoloRichiesto(Q2, 1)]
    assert {idoneo_alla_prestazione(o, requisiti, G) for o in gemelli} == {True}
    attesa = copertura(requisiti, gemelli, G)
    for permutazione in itertools.permutations(gemelli):
        assert copertura(requisiti, list(permutazione), G) == attesa
