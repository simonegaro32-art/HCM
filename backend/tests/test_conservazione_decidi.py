"""Decisione di conservazione (W-SEC-008; SEC-POL-016/017): funzione pura, senza database.

Regole FINTE di prova (TBD-13: nessuna durata inventata). Ogni prova negativa ha il suo controllo positivo.
"""

from __future__ import annotations

import importlib
import uuid
from dataclasses import replace
from datetime import timedelta

import pytest

from hcm_backend import conservazione
from hcm_backend.conservazione import Blocco, Record, Regola, decidi
from tests.conservazione_ambiente import GIORNI, ORA, RECENTE, SCADUTO

CAT = "audit_sicurezza"
REGOLA_CANCELLA = Regola(CAT, "cancella", GIORNI, ORA - timedelta(days=1000), 1)
REGOLA_ANONIMIZZA = replace(REGOLA_CANCELLA, action="anonimizza")
RIF = uuid.uuid4()
SCADUTA = Record(CAT, SCADUTO, frozenset({RIF}))
BLOCCO = Blocco(CAT, RIF, ORA - timedelta(days=200))


def test_scaduto_con_regola_si_cancella_ed_e_il_controllo_positivo_dei_negativi() -> None:
    assert decidi(SCADUTA, [REGOLA_CANCELLA], [], ORA) == "cancella"


def test_senza_regola_si_conserva_sempre() -> None:
    assert decidi(SCADUTA, [], [], ORA) == "conserva"
    assert decidi(replace(SCADUTA, creato_il=ORA - timedelta(days=100000)), [], [], ORA) == "conserva"
    altra = replace(REGOLA_CANCELLA, category="storico_operativo")
    assert decidi(SCADUTA, [altra], [], ORA) == "conserva", "la regola di un'altra categoria non vale"


def test_regola_non_ancora_in_vigore_non_vale() -> None:
    futura = replace(REGOLA_CANCELLA, effective_from=ORA + timedelta(days=1))
    assert decidi(SCADUTA, [futura], [], ORA) == "conserva"
    assert decidi(SCADUTA, [futura], [], ORA + timedelta(days=2)) == "cancella"


def test_vale_l_ultima_versione_in_vigore() -> None:
    lunga = replace(REGOLA_CANCELLA, version=2, duration_days=1000)
    assert decidi(SCADUTA, [REGOLA_CANCELLA, lunga], [], ORA) == "conserva"
    futura = replace(lunga, version=3, effective_from=ORA + timedelta(days=1), duration_days=1)
    assert decidi(SCADUTA, [REGOLA_CANCELLA, futura], [], ORA) == "cancella", (
        "la versione futura non vale ancora"
    )


def test_prima_della_scadenza_si_conserva() -> None:
    assert decidi(replace(SCADUTA, creato_il=RECENTE), [REGOLA_CANCELLA], [], ORA) == "conserva"
    limite = ORA - timedelta(days=GIORNI)
    assert decidi(replace(SCADUTA, creato_il=limite + timedelta(seconds=1)), [REGOLA_CANCELLA], [], ORA) == (
        "conserva"
    )
    assert decidi(replace(SCADUTA, creato_il=limite), [REGOLA_CANCELLA], [], ORA) == "cancella"


def test_un_blocco_circoscritto_conserva_solo_il_suo_ambito() -> None:
    assert decidi(SCADUTA, [REGOLA_CANCELLA], [BLOCCO], ORA) == "conserva"
    assert (
        decidi(SCADUTA, [REGOLA_CANCELLA], [replace(BLOCCO, aggregate_ref=uuid.uuid4())], ORA) == "cancella"
    )
    assert (
        decidi(SCADUTA, [REGOLA_CANCELLA], [replace(BLOCCO, category="storico_operativo")], ORA) == "cancella"
    )
    revocato = replace(BLOCCO, lifted_at=ORA - timedelta(days=1))
    assert decidi(SCADUTA, [REGOLA_CANCELLA], [revocato], ORA) == "cancella", "un blocco revocato non vale"
    futuro = replace(BLOCCO, imposed_at=ORA + timedelta(days=1))
    assert decidi(SCADUTA, [REGOLA_CANCELLA], [futuro], ORA) == "cancella"
    assert decidi(SCADUTA, [REGOLA_CANCELLA], [replace(BLOCCO, lifted_at=ORA + timedelta(days=1))], ORA) == (
        "conserva"
    )


def test_un_record_vincolato_si_conserva() -> None:
    assert decidi(replace(SCADUTA, vincolato=True), [REGOLA_CANCELLA], [], ORA) == "conserva"
    assert decidi(replace(SCADUTA, vincolato=True), [REGOLA_ANONIMIZZA], [], ORA) == "conserva"


def test_anonimizzazione_una_sola_volta_e_mai_con_avvisi() -> None:
    assert decidi(SCADUTA, [REGOLA_ANONIMIZZA], [], ORA) == "anonimizza"
    assert decidi(replace(SCADUTA, anonimizzato=True), [REGOLA_ANONIMIZZA], [], ORA) == "conserva"
    assert decidi(replace(SCADUTA, con_avvisi=True), [REGOLA_ANONIMIZZA], [], ORA) == "conserva"
    assert decidi(replace(SCADUTA, con_avvisi=True), [REGOLA_CANCELLA], [], ORA) == "cancella"


def test_decidi_non_ha_effetti_collaterali() -> None:
    regole = [REGOLA_CANCELLA]
    blocchi = [BLOCCO]
    decidi(SCADUTA, regole, blocchi, ORA)
    assert regole == [REGOLA_CANCELLA]
    assert blocchi == [BLOCCO]


def test_le_categorie_del_codice_coincidono_con_il_check_della_migrazione() -> None:
    mig = importlib.import_module("hcm_backend.migrations.versions.0021_conservazione")
    dal_check = tuple(sorted(p.strip().strip("'") for p in mig.CATEGORIE.strip("()").split(",")))
    # la 0044 aggiunge `paziente` (W-HUB-029): il codice = elenco della 0021 piu quella categoria (il CHECK
    # reale dopo la 0044 lo prova `test_migrazione_0044`)
    assert set(dal_check) | {"paziente"} == set(conservazione.CATEGORIE)
    assert set(dal_check) == {"storico_operativo", "audit_sicurezza"}
    assert len(conservazione.CATEGORIE) == 3


def test_un_istante_senza_fuso_e_rifiutato() -> None:
    with pytest.raises(ValueError, match="fuso"):
        conservazione._ora(ORA.replace(tzinfo=None))
    assert conservazione._ora(ORA) == ORA
