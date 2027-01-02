"""Tariffe della Direzione, via API (W-REP-005; CA-REP-005-01; PER-058; HCM-09 UI-REP-05; HCM-11 §8.1, ST-T22, ST-T26; DEC-198).
Dati e tariffe SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

from hcm_backend import tariffe
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, D, O
from tests.pian_ambiente import mondo
from tests.risorse_ambiente import Risorse, semina_risorse
from tests.statistiche_ambiente import _superutente
from tests.test_statistiche_economia_api import G, circa, e04, leggi
from tests.variazioni_ambiente import amb, az  # noqa: F401

pytestmark = pytest.mark.db


@pytest.fixture
def m(amb: Amb, az: Azienda) -> SimpleNamespace:
    return mondo(amb, az, giorni=())


def elenco(amb: Amb, m: Any) -> dict[str, Any]:
    r = amb.client.get(amb.t(m.az, "reporting", "rates"), headers=m.h)
    assert r.status_code == 200, r.text
    dati: dict[str, Any] = r.json()
    return dati


def metti(amb: Amb, m: Any, kind: str, chi: Any, euro: str | None, dal: date | str, h: Any = None, **x: Any) -> Any:  # fmt: skip
    corpo = {"kind": kind, "target_id": None if chi is None else str(chi), "value": euro, "effective_from": str(dal), **x}  # fmt: skip
    return amb.client.post(amb.t(m.az, "reporting", "rates"), headers=h or m.h, json=corpo)


def test_ca_rep_005_si_configura_e_si_calcola(amb: Amb, m: SimpleNamespace) -> None:
    """Dalla prima tariffa al margine, tutto dalle rotte; poi una tariffa nuova non riscrive il passato e una correzione si."""
    ids = semina_risorse(amb.owner, m, Risorse(giri=[e04()]))
    prima = elenco(amb, m)
    oggi = date.fromisoformat(prima["today"])
    assert not any(v["revisions"] for v in prima["items"]), "nessun valore iniziale"
    assert {v["kind"] for v in prima["items"]} == {"orario_qualifica", "chilometro", "ricavo_prestazione", "orario_operatore"}  # fmt: skip
    dal = G - timedelta(days=30)
    senza = metti(amb, m, "chilometro", None, "0.40", dal)
    assert senza.status_code == 422 and tariffe.M_MOTIVO in senza.text
    perche = {"correction_reason": "tariffa_mancante"}
    for kind, chi, euro in (
        ("chilometro", None, "0.40"), ("orario_qualifica", ids["oss"], "20"), ("ricavo_prestazione", ids["v1"], "25"), ("ricavo_prestazione", ids["v2"], "45"),
    ):  # fmt: skip
        r = metti(amb, m, kind, chi, euro, dal, **perche)
        assert r.status_code == 201, r.text
    n = leggi(amb, m)
    assert n["ECO-07 total"] == circa(49.8) and n["ECO-11 total"] == circa(20.2)
    # da oggi 24 euro: ottobre resta com'era
    r = metti(amb, m, "orario_qualifica", ids["oss"], "24", oggi)
    assert r.status_code == 201 and [x["effective_from"] for x in r.json()["revisions"]] == [
        str(oggi),
        str(dal),
    ]
    assert r.json()["revisions"][0]["correction_reason"] is None and leggi(amb, m)["ECO-07 total"] == circa(49.8)  # fmt: skip
    vecchia = r.json()["revisions"][1]
    r = metti(amb, m, "orario_qualifica", ids["oss"], "24.5", dal, replaces=vecchia["id"], correction_reason="valore_sbagliato")  # fmt: skip
    assert r.status_code == 201, r.text
    del_giorno = [x for x in r.json()["revisions"] if x["effective_from"] == str(dal)]
    assert [(float(x["value"]), x["superseded_at"] is None, x["correction_reason"]) for x in del_giorno] == [(24.5, True, "valore_sbagliato"), (20, False, "tariffa_mancante")]  # fmt: skip
    assert leggi(amb, m)["ECO-01 total"] == circa(24.5 * 2.25)
    righe = amb.righe(m.az, "SELECT action_code, outcome, target_type, object_code FROM security_audit_event WHERE action_code = 'tariffe.imposta' AND outcome = 'consentito'")  # fmt: skip
    assert len(righe) == 6 and set(righe) == {("tariffe.imposta", "consentito", tariffe.TIPO, tariffe.CH_TARIFFE)}  # fmt: skip


def test_chi_ha_visto_una_tariffa_vecchia_non_sovrascrive(amb: Amb, m: SimpleNamespace) -> None:
    oggi = date.fromisoformat(elenco(amb, m)["today"])
    r = metti(amb, m, "chilometro", None, "0.5", oggi)
    prima = r.json()["revisions"][0]["id"]
    assert metti(amb, m, "chilometro", None, "0.6", oggi).status_code == 409, "c'e gia e non l'ha detta"
    assert metti(amb, m, "chilometro", None, "0.6", oggi, replaces=prima).status_code == 201
    assert metti(amb, m, "chilometro", None, "0.7", oggi, replaces=prima).status_code == 409
    domani = oggi + timedelta(days=1)
    assert metti(amb, m, "chilometro", None, "0.7", domani, replaces=prima).status_code == 409
    with ThreadPoolExecutor(4) as insieme:
        stati = [f.result().status_code for f in [insieme.submit(metti, amb, m, "chilometro", None, str(k), domani) for k in range(1, 5)]]  # fmt: skip
    assert sorted(stati) == [201, 409, 409, 409]
    (km,) = [v for v in elenco(amb, m)["items"] if v["kind"] == "chilometro"]
    assert [x["superseded_at"] is None for x in km["revisions"]] == [True, True, False]


def test_una_data_sbagliata_si_sposta(amb: Amb, m: SimpleNamespace) -> None:
    """La tariffa scritta con la data sbagliata non resta in vigore nei giorni fra le due date."""
    oggi = date.fromisoformat(elenco(amb, m)["today"])
    giorni = [oggi + timedelta(days=k) for k in (-20, -10, -3, 5, 9)]
    perche = {"correction_reason": "data_sbagliata"}
    assert metti(amb, m, "chilometro", None, "0.20", giorni[0], **perche).status_code == 201
    sbagliata = metti(amb, m, "chilometro", None, "0.24", giorni[1], **perche).json()["revisions"][0]["id"]
    # la data vecchia e passata: serve il motivo anche se quella nuova e futura
    r = metti(amb, m, "chilometro", None, "0.24", giorni[3], replaces=sbagliata)
    assert r.status_code == 422 and tariffe.M_MOTIVO in r.text
    assert metti(amb, m, "chilometro", None, "0.24", giorni[0], replaces=sbagliata, **perche).status_code == 409, "data occupata"  # fmt: skip
    assert metti(amb, m, "orario_qualifica", m.q, "0.24", giorni[2], replaces=sbagliata, **perche).status_code == 409, "di un'altra voce"  # fmt: skip

    def vigenti(r: Any) -> list[tuple[str, float]]:
        assert r.status_code == 201, r.text
        return [
            (x["effective_from"], float(x["value"]))
            for x in r.json()["revisions"]
            if x["superseded_at"] is None
        ]

    r = metti(amb, m, "chilometro", None, "0.24", giorni[2], replaces=sbagliata, **perche)
    assert vigenti(r) == [(str(giorni[2]), 0.24), (str(giorni[0]), 0.2)] and len(r.json()["revisions"]) == 3
    # una data futura si sposta senza motivo
    futura = metti(amb, m, "chilometro", None, "0.3", giorni[3]).json()["revisions"][0]["id"]
    assert vigenti(metti(amb, m, "chilometro", None, "0.3", giorni[4], replaces=futura))[0] == (str(giorni[4]), 0.3)  # fmt: skip


def test_una_voce_non_piu_attiva_resta_in_elenco(amb: Amb, m: SimpleNamespace) -> None:
    """Le sue visite gia fatte chiedono una tariffa: senza la voce non si potrebbe scrivere."""
    with psycopg.connect(_superutente(amb.owner)) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        c.execute("UPDATE service_catalog SET active = false WHERE tenant_id = %s AND id = %s", (m.az.id, m.svc))  # fmt: skip
    (v,) = [x for x in elenco(amb, m)["items"] if x["target_id"] == str(m.svc)]
    assert (v["active"], v["revisions"]) == (False, [])
    assert metti(amb, m, "ricavo_prestazione", m.svc, "30", elenco(amb, m)["today"]).status_code == 201


def test_valori_e_voci_non_validi(amb: Amb, m: SimpleNamespace) -> None:
    oggi = elenco(amb, m)["today"]
    altra = azienda_nuova(amb.owner)
    _, h = amb.utente(altra, D, [altra.s1, altra.s2])
    estranea = mondo(amb, altra, giorni=())
    for kind, chi, euro, atteso in (
        ("orario_qualifica", m.q, "-1", 422), ("orario_qualifica", m.q, "100001", 422), ("orario_qualifica", m.q, "1.23456", 422), ("orario_qualifica", m.q, "NaN", 422),
        ("orario_qualifica", None, "1", 422), ("chilometro", m.q, "1", 422), ("stipendio", m.q, "1", 422),
        ("orario_qualifica", m.svc, "1", 404), ("orario_operatore", uuid.uuid4(), "1", 404), ("ricavo_prestazione", estranea.svc, "1", 404),
        ("orario_operatore", estranea.ops[0], "1", 404), ("orario_operatore", m.ops[0], "0", 201), ("ricavo_prestazione", m.svc, None, 201),
    ):  # fmt: skip
        assert metti(amb, m, kind, chi, euro, oggi).status_code == atteso, (kind, euro)
    assert metti(amb, m, "chilometro", None, "1", "1999-01-01").status_code == 422
    assert metti(amb, m, "chilometro", None, "1", oggi, tenant_id=str(altra.id)).status_code == 422
    assert not any(v["revisions"] for v in elenco(amb, SimpleNamespace(az=altra, h=h))["items"])
    assert amb.client.get(amb.t(m.az, "reporting", "rates"), headers=h).status_code == 404


def test_solo_la_direzione_di_tutte_le_sedi_mai_per_delega(amb: Amb, m: SimpleNamespace) -> None:
    """PER-058: la tariffa di una persona non la legge chi non puo, nemmeno una Direzione con una parte delle sedi."""
    assert metti(amb, m, "orario_operatore", m.ops[0], "31.4159", elenco(amb, m)["today"]).status_code == 201
    a, ha = amb.utente(m.az, A, [m.az.s1, m.az.s2])
    amb.delega(m.az, a, m.d, m.az.s1)
    _, ho = amb.utente(m.az, O, [m.az.s1])
    _, parziale = amb.utente(m.az, D, [m.az.s1])
    for h in (ha, ho, parziale):
        r = amb.client.get(amb.t(m.az, "reporting", "rates"), headers=h)
        assert r.status_code == 403 and "31.4159" not in r.text
        for corpo in ({}, {"kind": "chilometro", "value": "1", "effective_from": "2026-01-01"}):
            r = amb.client.post(amb.t(m.az, "reporting", "rates"), headers=h, json=corpo)
            assert r.status_code == 403
    negati = amb.righe(m.az, "SELECT action_code FROM security_audit_event WHERE action_code LIKE 'tariffe.%%' AND outcome = 'negato'")  # fmt: skip
    assert len(negati) == 9
    assert amb.client.get(amb.t(m.az, "reporting", "rates")).status_code == 401
