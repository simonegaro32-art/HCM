"""L12 (nessun DB): le chiavi dei dati del paziente non arrivano mai ai backend tecnici (DoR M06 §1.2 punto 4,
DEC-90; ARC-DES-029). Controllo positivo: le chiavi neutre passano; negativo: ognuna delle chiavi del modello
dei pazienti e della ricerca, in qualunque maiuscola, e rimossa."""

from __future__ import annotations

import pytest

from hcm_backend import osservabilita

CHIAVI_PAZIENTE = (
    "first_name", "last_name", "phone", "street", "civic", "city", "postal_code", "contact_name",
    "contact_phone", "access_notes", "intercom", "floor", "parking", "coordinates", "geocode_quality",
    "address", "q", "query", "search", "east", "north",
)  # fmt: skip


@pytest.mark.parametrize("chiave", CHIAVI_PAZIENTE)
def test_chiavi_dei_dati_del_paziente_sono_rimosse(chiave: str) -> None:
    for variante in (chiave, chiave.upper(), chiave.capitalize()):
        evento = osservabilita.minimizza(
            None, "info", {variante: "Valore Inventato", "rotta": "/x", "stato": 200}
        )
        assert evento[variante] == osservabilita.RIMOSSO
        assert evento["rotta"] == "/x" and evento["stato"] == 200  # controllo positivo: le altre restano


def test_le_chiavi_del_paziente_sono_nell_elenco_vietato() -> None:
    assert set(CHIAVI_PAZIENTE) <= osservabilita.CHIAVI_VIETATE
