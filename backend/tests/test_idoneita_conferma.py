"""TV-STA-011 (parte di dominio, W-STA-011; REQ-STA-011, CA-STA-011-01, BR-RES-001, DEC-82).

La conferma di una squadra, anche manuale, e impedita se un operatore non ha la qualifica richiesta. Prove
pure: la conferma vera delle visite arriva in M06. Dati sintetici: solo UUID."""

from __future__ import annotations

import inspect
import uuid
from datetime import date

from hcm_backend.idoneita import (
    Posto,
    ProfiloOperatore,
    QualificaOperatore,
    RuoloRichiesto,
    verifica_conferma,
    verifica_sostituzione,
)

G = date(2030, 1, 7)
INF, OSS = uuid.UUID(int=1), uuid.UUID(int=2)


def op(n: int, *qualifiche: uuid.UUID, attivo: bool = True, fino: date | None = None) -> ProfiloOperatore:
    return ProfiloOperatore(
        uuid.UUID(int=1000 + n),
        attivo,
        tuple(QualificaOperatore(q, date(2030, 1, 1), fino) for q in qualifiche),
    )


REQUISITI = [RuoloRichiesto(INF, 1), RuoloRichiesto(OSS, 1)]


def test_ca_sta_011_sostituto_senza_qualifica_conferma_impedita_anche_manuale() -> None:
    infermiere, oss, senza = op(1, INF), op(2, OSS), op(3, OSS)
    assert verifica_conferma(REQUISITI, [infermiere, oss], G).ammessa
    # sostituire l'infermiere con un OSS: il posto INF resta scoperto e l'OSS in piu non e idoneo ad altro
    esito = verifica_sostituzione(REQUISITI, [infermiere, oss], infermiere.operator_id, senza, G)
    assert not esito.ammessa and esito.codice == "qualifica_mancante"
    assert esito.scoperti == (Posto(INF, 0),)
    # sostituto con la qualifica: ammessa
    assert verifica_sostituzione(
        REQUISITI, [infermiere, oss], infermiere.operator_id, op(4, INF, OSS), G
    ).ammessa
    # nessuna deroga possibile: la regola non ha parametri per forzare la conferma
    assert list(inspect.signature(verifica_conferma).parameters) == ["requisiti", "assegnati", "giorno"]


def test_non_idoneo_qualifica_scaduta_operatore_non_attivo_e_numero() -> None:
    infermiere, oss = op(1, INF), op(2, OSS)
    estraneo = op(5)  # nessuna qualifica richiesta
    esito = verifica_conferma(REQUISITI, [infermiere, oss, estraneo], G)
    assert (esito.ammessa, esito.codice, esito.non_idonei) == (
        False,
        "qualifica_mancante",
        (estraneo.operator_id,),
    )
    scaduta = op(6, INF, fino=G)  # valid_to escluso: il giorno G non ha piu la qualifica
    assert verifica_conferma(REQUISITI, [scaduta, oss], G).codice == "qualifica_mancante"
    assert verifica_conferma(REQUISITI, [op(7, INF, attivo=False), oss], G).codice == "qualifica_mancante"
    # un idoneo in piu del numero richiesto: non e una squadra coerente con la prestazione
    esito = verifica_conferma(REQUISITI, [infermiere, oss, op(8, OSS)], G)
    assert (esito.ammessa, esito.codice, esito.in_eccesso) == (
        False,
        "numero_non_coerente",
        (op(8).operator_id,),
    )
    # stesso operatore indicato due volte: conta una volta sola
    assert verifica_conferma(REQUISITI, [infermiere, infermiere, oss], G).ammessa


def test_multiqualificato_non_copre_due_posti_simultanei() -> None:
    doppio = op(9, INF, OSS)
    esito = verifica_conferma(REQUISITI, [doppio], G)
    assert not esito.ammessa and esito.codice == "qualifica_mancante" and len(esito.scoperti) == 1
    assert verifica_conferma([RuoloRichiesto(INF, 2)], [op(1, INF), doppio], G).ammessa
    # prestazione senza requisiti di qualifica: nessun vincolo di qualifica, solo operatori attivi
    assert verifica_conferma([], [op(1)], G).ammessa
    assert verifica_conferma([RuoloRichiesto(INF, 0)], [op(2, OSS)], G).ammessa
    esito = verifica_conferma([], [op(1), op(3, attivo=False)], G)
    assert (esito.codice, esito.non_idonei) == ("qualifica_mancante", (op(3).operator_id,))
