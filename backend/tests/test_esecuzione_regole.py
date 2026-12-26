"""Regole pure dell'esecuzione di una visita (W-OPS-005, W-HUB-023, REQ-APP-002; DEC-145, DEC-146).
Dati SINTETICI."""

from __future__ import annotations

import importlib
from datetime import UTC, datetime, timedelta
from typing import get_args

import pytest
from pydantic import ValidationError

from hcm_backend import agenda, esecuzione, storico

P = datetime(2030, 6, 3, 8, tzinfo=UTC)
R = P + timedelta(hours=2)


def test_elenchi_del_codice_uguali_alla_migrazione() -> None:
    m = importlib.import_module("hcm_backend.migrations.versions.0059_esecuzione_visite")
    assert m.EVENTI == esecuzione.AZIONI == get_args(esecuzione.Azione)
    assert ("non_applicabile", "da_eseguire", *m.STATI) == get_args(esecuzione.StatoEsecuzione)
    assert set(m.STATI) == {*esecuzione.APERTE, *esecuzione.CHIUSE}
    assert m.MOTIVI_NON_ESEGUITA == esecuzione.MOTIVI_NON_ESEGUITA
    assert m.MOTIVI_INTERROTTA == esecuzione.MOTIVI_INTERROTTA
    assert set(get_args(esecuzione.MotivoEsecuzione)) == {*m.MOTIVI_NON_ESEGUITA, *m.MOTIVI_INTERROTTA}
    assert m.NOTA_MASSIMA == esecuzione.NOTA_MASSIMA
    assert set(esecuzione.EVENTI_STORICO) == set(m.EVENTI)
    assert esecuzione.EVENTI_STORICO["fine"] in storico.EVENTI_RETTIFICABILI


@pytest.mark.parametrize(
    ("stato", "azioni"),
    [
        ("da_eseguire", ["arrivo", "non_eseguita"]),
        ("arrivata", ["inizio", "non_eseguita"]),
        ("in_corso", ["fine", "interruzione"]),
        ("completata", []),
        ("interrotta", []),
        ("non_eseguita", []),
    ],
)
def test_ca_app_002_ordine_delle_azioni(stato: str, azioni: list[str]) -> None:
    assert esecuzione.azioni_ammesse(stato, P, P, R) == azioni
    assert esecuzione.azioni_ammesse(stato, P - timedelta(seconds=1), P, R) == []


def test_una_visita_aperta_si_chiude_anche_tardi_una_mai_aperta_no() -> None:
    tardi = R + esecuzione.SCADENZA_APERTURA
    assert esecuzione.azioni_ammesse("da_eseguire", tardi, P, R) == ["arrivo", "non_eseguita"]
    dopo = tardi + timedelta(seconds=1)
    assert esecuzione.azioni_ammesse("da_eseguire", dopo, P, R) == []
    assert esecuzione.azioni_ammesse("arrivata", dopo, P, R) == ["inizio", "non_eseguita"]
    assert esecuzione.azioni_ammesse("in_corso", dopo, P, R) == ["fine", "interruzione"]


def test_la_nota_si_ripulisce_e_non_porta_caratteri_di_controllo() -> None:
    base = {
        "action": "non_eseguita",
        "observed_version": 1,
        "client_event_id": "5b1f4a52-7a0e-4f0c-9b8b-0d2a51c0a001",
    }
    assert agenda.AgeEvento.model_validate({**base, "note": "  due \n righe "}).note == "due righe"
    assert agenda.AgeEvento.model_validate({**base, "note": "   "}).note is None
    for nota in ("a\x00b", "x" * 301):
        with pytest.raises(ValidationError):
            agenda.AgeEvento.model_validate({**base, "note": nota})
