"""Quarta origine della checklist: la dotazione delle visite confermate del giorno (SC-03-27, DEC-109; DoR M06 §10).
Ruolo applicativo reale, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

from datetime import UTC, datetime
from types import SimpleNamespace
from typing import Any

import pytest

from tests.account_ambiente import Azienda
from tests.cataloghi_ambiente import inserisci_voce
from tests.parametri_ambiente import Amb, D, O
from tests.pian_ambiente import GIORNO, collega_operatore, mondo, richiesta_pianificabile
from tests.richieste_ambiente import riga
from tests.test_checklist_api import mia, spunta
from tests.test_conflitti_api import leggi
from tests.variazioni_ambiente import amb, annulla_visita, az, conferma_occ  # noqa: F401

pytestmark = pytest.mark.db


@pytest.fixture
def scena(amb: Amb, az: Azienda) -> SimpleNamespace:
    """Un solo operatore, due visite del 3 giugno: la prima con KIT e LETTINO, la seconda col solo KIT."""
    m = mondo(amb, az, operatori=1)
    m.kit, m.lett = (str(inserisci_voce(amb.owner, az.id, "equipment_type", c)) for c in ("KIT", "LET"))
    m.visite = []
    for tipi in ((m.kit, m.lett), (m.kit,)):
        _, occ = richiesta_pianificabile(
            amb,
            m,
            riga(m.svc, requested_date=GIORNO, extra_equipment=[{"equipment_type_id": t} for t in tipi]),
        )
        m.visite.append(conferma_occ(amb, m, occ[0]["id"]))
    m.account, _ = amb.utente(az, O, [m.sede])
    collega_operatore(amb, az, m.account, m.ops[0])
    # la mattina delle visite, prima della prima partenza
    amb.banco.orologio.ora = datetime(2030, 6, 3, 3, 0, tzinfo=UTC)
    [(nome,)] = amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", m.account)
    m.ho = amb.accesso(az, nome)
    _, m.h = amb.utente(az, D, [m.sede])
    amb.sede(m.h, m.sede)
    return m


def voci(amb: Amb, h: dict[str, str]) -> dict[str, Any]:
    r = mia(amb, h)
    assert r.status_code == 200, r.text
    return {v["equipment_type_id"]: v | {"checklist_id": c["checklist_id"]} for c in r.json()["checklists"] for v in c["items"]}  # fmt: skip


def origini(amb: Amb, m: SimpleNamespace) -> list[tuple[str, bool]]:
    return [
        (str(o), viva)
        for o, viva in amb.righe(
            m.az,
            "SELECT occurrence_id, removed_at IS NULL FROM checklist_item_origin WHERE origin_kind = 'visita'",
        )
    ]


def test_sc_03_27_una_voce_per_tipo_e_l_annullamento_la_toglie_o_la_lascia(
    amb: Amb, scena: SimpleNamespace
) -> None:
    m = scena
    prima, seconda = m.visite
    v = voci(amb, m.ho)
    assert set(v) == {m.kit, m.lett}
    assert v[m.kit]["origins"] == v[m.lett]["origins"] == ["visita"]
    assert sorted(origini(amb, m)) == sorted([(prima.occ, True), (prima.occ, True), (seconda.occ, True)])
    # la spunta gia fatta resta quando se ne va una sola delle due visite
    r = spunta(amb, m.ho, v[m.kit], "disponibile")
    assert r.status_code == 200, r.text
    # la seconda visita e entrata nel giro della prima: la versione di quella prima e cambiata
    assert annulla_visita(amb, m, prima.id, leggi(amb, m, prima)["version"]).status_code == 200
    v = voci(amb, m.ho)
    assert set(v) == {m.kit} and v[m.kit]["status"] == "disponibile" and v[m.kit]["origins"] == ["visita"]
    assert sorted(origini(amb, m)) == sorted([(prima.occ, False), (prima.occ, False), (seconda.occ, True)])
    # senza piu visite non resta alcuna voce; la cronologia si
    assert annulla_visita(amb, m, seconda.id, leggi(amb, m, seconda)["version"]).status_code == 200
    assert voci(amb, m.ho) == {}
    assert [viva for _, viva in origini(amb, m)] == [False] * 3


def test_l_hub_vede_la_dotazione_delle_visite_e_mai_il_paziente(amb: Amb, scena: SimpleNamespace) -> None:
    r = amb.client.get(
        amb.s(scena.az, scena.sede, "checklists"), headers=scena.h, params={"service_date": GIORNO}
    )
    assert r.status_code == 200, r.text
    assert scena.kit in r.text and "visita" in r.text
    assert str(scena.paz) not in r.text and scena.visite[0].id not in r.text


def test_altro_giorno_e_altro_operatore_non_hanno_la_voce(amb: Amb, scena: SimpleNamespace) -> None:
    r = mia(amb, scena.ho, service_date="2030-06-04")
    assert r.status_code == 200 and all(not c["items"] for c in r.json()["checklists"]), r.text
    altro = mondo(amb, scena.az, operatori=1)
    account, _ = amb.utente(scena.az, O, [altro.sede])
    collega_operatore(amb, scena.az, account, altro.ops[0])
    [(nome,)] = amb.righe(scena.az, "SELECT username_normalized FROM account WHERE id = %s", account)
    assert voci(amb, amb.accesso(scena.az, nome)) == {}
