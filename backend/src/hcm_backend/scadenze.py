# ruff: noqa: E501 (testo lungo)
"""Scadenze operative delle occorrenze (W-LIF-005; CA-LIF-005-01; DEC-101 (D30); DoR M06 §8.3).

Regola PURA, senza database, orologio ne rete (l'istante `adesso` e iniettato). La scadenza di un'occorrenza e la
PRIMA tra la fine della sua finestra e la `deadline` della richiesta (se c'e). «A rischio» da 24 ore prima
(PROVVISORIO), «scaduta» dalla scadenza compresa. Solo segnalazione all'Amministrativo: nessuna conferma o modifica
automatica. Si valuta solo per le occorrenze NON confermate (chi chiama non passa le confermate)."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Literal

PREAVVISO = timedelta(hours=24)  # PROVVISORIO (DEC-101)
StatoScadenza = Literal["nei_termini", "a_rischio", "scaduta"]
CAUSA_DA_STATO: dict[str, str] = {"a_rischio": "scadenza_a_rischio", "scaduta": "scadenza_superata"}


def _con_fuso(istante: datetime) -> datetime:
    if istante.tzinfo is None:
        raise ValueError("istante senza fuso")
    return istante


def scadenza(fine_finestra: datetime, deadline: datetime | None) -> datetime:
    """La prima tra la fine della finestra e la `deadline` della richiesta."""
    fine = _con_fuso(fine_finestra)
    return fine if deadline is None else min(fine, _con_fuso(deadline))


def stato(scadenza_: datetime, adesso: datetime, preavviso: timedelta = PREAVVISO) -> StatoScadenza:
    """`scaduta` da `scadenza_` compresa; `a_rischio` da `scadenza_ - preavviso` compreso; altrimenti `nei_termini`."""
    if preavviso < timedelta(0):
        raise ValueError("preavviso negativo")
    ora = _con_fuso(adesso)
    if ora >= _con_fuso(scadenza_):
        return "scaduta"
    if ora >= scadenza_ - preavviso:
        return "a_rischio"
    return "nei_termini"


def causa(stato_: StatoScadenza) -> str | None:
    """Causa del conflitto di scadenza (DEC-101), None se nei termini."""
    return CAUSA_DA_STATO.get(stato_)
