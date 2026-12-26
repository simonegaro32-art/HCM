"""Recupero in giornata di una visita non eseguita (W-OPS-005; CA-OPS-005-01; BR-EXE-005; PER-022; DEC-156; DoR M08 §6). Sessioni
reali, ruolo applicativo, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from typing import Any

import pytest

from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb
from tests.pian_ambiente import GIORNO, cerca, conferma, conta, mondo
from tests.test_agenda_api import codice, ok, persona, quando, registra
from tests.test_conflitti_api import impronta, leggi
from tests.test_giri_api import alle, fissa, istante, tre
from tests.variazioni_ambiente import amb, annulla_occ, az, dettaglio, occorrenze  # noqa: F401

pytestmark = pytest.mark.db


def recupera(amb: Amb, m: SimpleNamespace, v: str, h: dict[str, str] | None = None) -> Any:
    return amb.client.post(amb.s(m.az, m.sede, "visits", v, "recovery"), headers=h or m.h)


def saltata(amb: Amb, az: Azienda, ora: str = "09:05") -> tuple[SimpleNamespace, SimpleNamespace, SimpleNamespace]:  # fmt: skip
    """Il paziente non c'e: visita chiusa come non eseguita."""
    m = mondo(amb, az, veicoli=2, operatori=2)
    v = fissa(amb, m, "09:00")
    p = persona(amb, m, v.ops[0])
    quando(amb, m, ora, p)
    ok(registra(amb, p, v.id, "non_eseguita", reason="paziente_assente"))
    return m, v, p


def test_ca_ops_005_il_recupero_si_chiede_si_cerca_e_si_conferma_a_mano(amb: Amb, az: Azienda) -> None:
    m, v, _ = saltata(amb, az)
    prima = impronta(amb, az)
    d = leggi(amb, m, v)
    assert d["recoverable"] is True and d["recovery"] is None  # nasce solo se qualcuno lo chiede
    x = ok(recupera(amb, m, v.id))
    assert x["created"] is True and x["request_id"] == d["request_id"]
    assert impronta(amb, az) == prima  # nessuna visita nuova, nessuna prenotazione
    righe = occorrenze(amb, m, x["request_id"])
    [nuova] = [o for o in righe if o["id"] == x["occurrence_id"]]
    assert (nuova["intended_date"], nuova["planning_state"]) == (GIORNO, "da_pianificare")
    assert istante(nuova["window_start"]) == istante(alle("09:06"))
    assert istante(nuova["window_end"]) == istante("2030-06-04T00:00:00+02:00")
    assert len(nuova["role_slots"]) == 1
    assert dettaglio(amb, m, x["request_id"])["state"] == "parzialmente_pianificata"
    # chiesto di nuovo, anche in due insieme: lo stesso
    with ThreadPoolExecutor(2) as pool:
        for y in pool.map(lambda _: ok(recupera(amb, m, v.id)), range(2)):
            assert (y["occurrence_id"], y["created"]) == (x["occurrence_id"], False)
    # ricerca e conferma ordinarie, con la verifica del paziente
    ric = cerca(amb, m, occurrence_id=x["occurrence_id"])
    [s, *_] = ok(ric)["proposals"]
    assert istante(s["changes"][0]["proposed_start"]) > istante(alle("09:05"))
    c = conferma(amb, m, s)
    assert c.status_code == 200, c.text
    nuova_visita = c.json()["visits"][0]["visit_id"]
    d = leggi(amb, m, v)
    assert d["recovery"] == {"occurrence_id": x["occurrence_id"], "planning_state": "confermata", "visit_id": nuova_visita}  # fmt: skip
    assert (d["execution_state"], d["recoverable"]) == ("non_eseguita", False)
    assert leggi(amb, m, SimpleNamespace(id=nuova_visita))["recovers_visit_id"] == v.id


def test_tolto_il_recupero_se_ne_puo_chiedere_un_altro(amb: Amb, az: Azienda) -> None:
    m, v, _ = saltata(amb, az)
    x = ok(recupera(amb, m, v.id))
    ok(annulla_occ(amb, m, x["request_id"], x["occurrence_id"]))
    assert leggi(amb, m, v)["recoverable"] is True
    y = ok(recupera(amb, m, v.id))
    assert y["created"] is True and y["occurrence_id"] != x["occurrence_id"]


def test_chiesto_in_due_insieme_nasce_una_volta_sola(amb: Amb, az: Azienda) -> None:
    m, v, _ = saltata(amb, az)
    with ThreadPoolExecutor(2) as pool:
        x, y = pool.map(lambda _: ok(recupera(amb, m, v.id)), range(2))
    assert x["occurrence_id"] == y["occurrence_id"] and {x["created"], y["created"]} == {True, False}
    assert conta(amb, az, "occurrence") == [2]


def test_solo_una_visita_non_eseguita_e_solo_nello_stesso_giorno(amb: Amb, az: Azienda) -> None:
    m, (a, b, _) = tre(amb, az)
    p = persona(amb, m, a.ops[0])
    quando(amb, m, "09:00", p)
    assert codice(recupera(amb, m, a.id)) == "visita_non_recuperabile"
    ok(registra(amb, p, a.id, "arrivo"))
    ok(registra(amb, p, a.id, "inizio"))
    ok(registra(amb, p, a.id, "interruzione", reason="ambiente"))
    assert codice(recupera(amb, m, a.id)) == "visita_non_recuperabile"
    ok(registra(amb, p, b.id, "non_eseguita", reason="paziente_rifiuta"))
    amb.banco.orologio.ora = istante("2030-06-03T23:45:00+02:00")
    rientra(amb, m)
    assert codice(recupera(amb, m, b.id)) == "recupero_troppo_tardi"
    amb.banco.orologio.ora = istante("2030-06-04T08:00:00+02:00")
    rientra(amb, m)
    assert codice(recupera(amb, m, b.id)) == "visita_non_recuperabile"
    assert leggi(amb, m, b)["recoverable"] is False
    assert conta(amb, az, "occurrence") == [3]


def rientra(amb: Amb, m: SimpleNamespace) -> None:
    nome = amb.righe(m.az, "SELECT username_normalized FROM account WHERE id = %s", m.d)[0][0]
    m.h = amb.sede(amb.accesso(m.az, nome), m.sede)


def test_permessi_e_isolamento(amb: Amb, az: Azienda) -> None:
    m, v, p = saltata(amb, az)
    assert recupera(amb, m, v.id, p.h).status_code == 403
    conto, h = amb.utente(az, A, [m.sede])
    amb.sede(h, m.sede)
    amb.nega(az, conto, m.d, "operativo.richieste.creare", m.sede)
    assert recupera(amb, m, v.id, h).status_code == 403
    assert conta(amb, az, "occurrence") == [1]
    altra = azienda_nuova(amb.owner)
    for chi in (mondo(amb, az, sede=az.s2), mondo(amb, altra)):
        assert recupera(amb, chi, v.id).status_code == 404
    assert recupera(amb, m, str(uuid.uuid4())).status_code == 404
    assert conta(amb, az, "occurrence") == [1]
