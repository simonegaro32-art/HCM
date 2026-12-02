"""Adattatori: guasti localizzati, allarme costi senza cutoff (CA-ARC-016-01; ARCH-VAL-017).

Solo provider finti: nessuna chiamata di rete, nessuna chiave.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from prometheus_client import REGISTRY

from hcm_backend import integrazioni as ig


class ProviderFinto:
    def __init__(self, nome: str, comportamento: str = "ok") -> None:
        self.nome, self.comportamento, self.chiamate = nome, comportamento, 0

    async def esegui(self, operazione: str, dati: dict[str, Any]) -> dict[str, Any]:
        self.chiamate += 1
        if self.comportamento == "giu":
            raise ig.ErroreTransitorioProvider("503 sintetico")
        if self.comportamento == "lento":
            await asyncio.sleep(1)
        if self.comportamento == "invalido":
            raise ig.ErroreProvider("richiesta non valida")
        return {"minuti": 12, "inviato": True}


class Orologio:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


async def senza_attesa(_: float) -> None:
    return None


def adattatore(
    servizio: str, provider: ProviderFinto, orologio: Orologio | None = None, **pol: Any
) -> ig.Adattatore:
    politica = ig.Politica(**{"timeout": 0.2, "tentativi": 3, "soglia_circuito": 3, **pol})
    return ig.Adattatore(servizio, provider, politica, orologio=orologio, attesa=senza_attesa)


def metrica(nome: str, **labels: str) -> float:
    return REGISTRY.get_sample_value(nome, labels) or 0.0


def test_routes_outage_degrades_only_eta_not_email() -> None:
    routes = adattatore("prova_routes", ProviderFinto("routes-finto", "giu"))
    email = adattatore("prova_email", ProviderFinto("email-finto"))
    stima = asyncio.run(ig.stima_percorrenza(routes, "A", "B"))
    assert stima is None, "routes giù: la funzione ETA si degrada"
    assert metrica("hcm_provider_disponibile", servizio="prova_routes") == 0
    assert asyncio.run(email.chiama("invia", {"modello": "promemoria"}))["inviato"] is True
    assert metrica("hcm_provider_disponibile", servizio="prova_email") == 1
    with pytest.raises(ig.DatiInsufficienti):
        ig.stima_valida(stima, ora=0)


def test_open_circuit_stops_calls_then_half_open_retries() -> None:
    orologio, provider = Orologio(), ProviderFinto("routes-finto", "giu")
    routes = adattatore("prova_circuito", provider, orologio, riapertura_circuito=30)
    with pytest.raises(ig.ProviderNonDisponibile):
        asyncio.run(routes.chiama("stima", {}))
    assert provider.chiamate == 3  # retry limitato
    with pytest.raises(ig.ProviderNonDisponibile):
        asyncio.run(routes.chiama("stima", {}))
    assert provider.chiamate == 3, "circuito aperto: nessuna chiamata al provider"
    assert metrica("hcm_provider_chiamate_total", servizio="prova_circuito", esito="circuito_aperto") == 1
    orologio.t = 31
    provider.comportamento = "ok"
    assert asyncio.run(routes.chiama("stima", {}))["minuti"] == 12
    assert metrica("hcm_provider_disponibile", servizio="prova_circuito") == 1


def test_timeout_is_transient_and_bounded() -> None:
    provider = ProviderFinto("lento", "lento")
    with pytest.raises(ig.ProviderNonDisponibile):
        asyncio.run(adattatore("prova_timeout", provider, tentativi=2).chiama("stima", {}))
    assert provider.chiamate == 2
    assert metrica("hcm_provider_chiamate_total", servizio="prova_timeout", esito="timeout") == 2


def test_permanent_error_not_retried() -> None:
    provider = ProviderFinto("invalido", "invalido")
    with pytest.raises(ig.ErroreProvider):
        asyncio.run(adattatore("prova_permanente", provider).chiama("stima", {}))
    assert provider.chiamate == 1


def test_cost_increase_is_measured_but_never_cuts_calls() -> None:
    """Nessun cutoff economico: anche con costi 100 volte maggiori le chiamate continuano."""
    provider = ProviderFinto("geocoding-finto")
    geo = adattatore("prova_costi", provider, unita_costo_per_chiamata=5)
    for _ in range(200):
        asyncio.run(geo.chiama("geocodifica", {"rif": "sintetico"}))
    assert provider.chiamate == 200
    assert metrica("hcm_provider_unita_costo_total", servizio="prova_costi") == 1000


def test_one_provider_per_service_no_automatic_switch() -> None:
    routes = adattatore("prova_unico", ProviderFinto("routes-finto", "giu"))
    with pytest.raises(ig.ProviderNonDisponibile):
        asyncio.run(routes.chiama("stima", {}))
    assert routes.provider.nome == "routes-finto"


def test_fresh_estimate_required_for_confirmation() -> None:
    assert ig.stima_valida(ig.Stima(10, calcolata_il=100), ora=200).minuti == 10
    with pytest.raises(ig.DatiInsufficienti):
        ig.stima_valida(ig.Stima(10, calcolata_il=100), ora=100 + 901)
