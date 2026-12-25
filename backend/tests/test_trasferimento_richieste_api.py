"""Trasferimento di una richiesta a un'altra sede via API (W-HUB-032; CA-HUB-032-01; GX-HUB-032; DEC-108; DoR M06 §10).
Ruolo applicativo reale, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from importlib import import_module
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest

from hcm_backend import trasferimento_richieste as trs
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, O
from tests.pazienti_ambiente import SENTINELLE
from tests.pian_ambiente import (
    GIORNO,
    cerca,
    chiave,
    conferma,
    conta,
    mondo,
    qualifica,
    richiesta_pianificabile,
    se,
)
from tests.richieste_ambiente import corpo, riga
from tests.test_modifiche_api import attivi
from tests.variazioni_ambiente import (
    LUN2,
    MATTINA,
    amb,  # noqa: F401
    annulla_occ,
    anteprima,
    az,  # noqa: F401
    conferma_occ,
    dettaglio,
    serie,
)

pytestmark = pytest.mark.db


def trasferisci(
    amb: Amb, m: SimpleNamespace, rid: str, a: Any, versione: int = 2, motivo: str = "competenza_territoriale", h: Any = None
) -> Any:  # fmt: skip
    return amb.client.post(
        amb.s(m.az, m.sede, "requests", rid, "transfer"),
        headers={**(h or m.h), **se(str(versione))},
        json={"to_site_id": str(a), "reason_code": motivo},
    )


def prendi(amb: Amb, m: SimpleNamespace, tid: str, h: Any = None) -> Any:
    return amb.client.post(amb.s(m.az, m.sede, "request-transfers", tid, "claim"), headers=h or m.h)


def elenco(amb: Amb, m: SimpleNamespace, h: Any = None, **q: Any) -> Any:
    return amb.client.get(amb.s(m.az, m.sede, "request-transfers"), headers=h or m.h, params=q)


def destinazione(amb: Amb, m: SimpleNamespace) -> SimpleNamespace:
    """L'altra sede della stessa azienda, con un operatore e un mezzo capaci della stessa prestazione."""
    b = mondo(amb, m.az, sede=m.az.s2)
    for o in b.ops:
        qualifica(amb.owner, m.az, o, m.q, m.d)
    b.svc, b.paz = m.svc, m.paz
    return b


def accessi(amb: Amb, az: Azienda, paz: Any) -> dict[Any, list[tuple[str, bool]]]:
    esito: dict[Any, list[tuple[str, bool]]] = {}
    for s, base, viva in amb.righe(
        az,
        "SELECT site_id, access_basis, revoked_at IS NULL FROM patient_site_access WHERE patient_id = %s ORDER BY granted_at",
        paz,
    ):
        esito.setdefault(s, []).append((base, viva))
    return esito


def test_motivi_uguali_alla_migrazione() -> None:
    m0051 = import_module("hcm_backend.migrations.versions.0051_annullamenti_serie_trasferimenti")
    assert trs.MOTIVI == m0051.MOTIVI_TRASFERIMENTO


def test_ca_hub_032_trasferita_presa_in_carico_e_pianificata_dall_altra_sede(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    b = destinazione(amb, m)
    rid, occ = richiesta_pianificabile(amb, m)
    altra, _ = richiesta_pianificabile(amb, m)
    vecchia = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]
    r = trasferisci(amb, m, rid, b.sede)
    assert r.status_code == 200, r.text
    t = r.json()
    assert (t["state"], t["from_site_id"], t["to_site_id"], t["claimed_at"]) == (
        "in_attesa",
        str(m.sede),
        str(b.sede),
        None,
    )
    # la sede di partenza non la vede e non la usa piu; quella di arrivo la vede ma non la pianifica ancora
    assert amb.client.get(amb.s(az, m.sede, "requests", rid), headers=m.h).status_code == 404
    assert cerca(amb, m, occurrence_id=occ[0]["id"]).status_code == 404
    assert conferma(amb, m, vecchia).status_code in (404, 409)
    d = dettaglio(amb, b, rid)
    assert d["pending_transfer_id"] == t["id"]
    n = cerca(amb, b, occurrence_id=occ[0]["id"])
    assert n.status_code == 409 and n.json()["code"] == "occorrenza_non_pianificabile", n.text
    n = annulla_occ(amb, b, rid, occ[0]["id"])
    assert n.status_code == 409 and n.json()["code"] == "trasferimento_in_attesa"
    n = amb.client.patch(
        amb.s(az, b.sede, "requests", rid),
        headers={**b.h, **se(str(d["version"]))},
        json={"priority": "urgente"},
    )
    assert n.status_code == 409 and n.json()["code"] == "trasferimento_in_attesa"
    # elenchi delle due sedi: priorita e scadenza solo a chi la riceve
    arrivi, partenze = elenco(amb, b, direction="in").json(), elenco(amb, m, direction="out").json()
    assert [x["id"] for x in arrivi["items"]] == [x["id"] for x in partenze["items"]] == [t["id"]]
    assert arrivi["items"][0]["priority"] == "ordinaria" and partenze["items"][0]["priority"] is None
    assert elenco(amb, m, direction="in").json()["items"] == []
    # presa in carico: una volta, solo dalla destinazione; poi si pianifica davvero
    assert prendi(amb, m, t["id"]).status_code == 404
    r = prendi(amb, b, t["id"])
    assert r.status_code == 200 and r.json()["state"] == "presa_in_carico" and r.json()["claimed_at"]
    n = prendi(amb, b, t["id"])
    assert n.status_code == 409 and n.json()["code"] == "trasferimento_gia_preso"
    v = conferma_occ(amb, b, occ[0]["id"])
    assert v.ops[0] in [str(o) for o in b.ops]
    assert amb.righe(az, "SELECT site_id FROM visit WHERE id = %s", v.id) == [(b.sede,)]
    # nessun paziente o indirizzo negli eventi e negli elenchi; il resto della sede di partenza non cambia
    testo = str(arrivi) + str(partenze) + str(amb.righe(az, "SELECT * FROM request_event")) + str(amb.righe(az, "SELECT payload FROM tec_outbox")) + str(amb.righe(az, "SELECT before_after_minimal FROM operational_history_event"))  # fmt: skip
    assert not any(s in testo for s in SENTINELLE)
    assert dettaglio(amb, m, altra)["state"] == "da_pianificare"
    eventi = amb.righe(az, "SELECT site_id, action FROM request_event WHERE request_id = %s AND action IN ('trasferita', 'presa_in_carico')", rid)  # fmt: skip
    assert sorted((str(s), a) for s, a in eventi) == sorted(
        [(str(m.sede), "trasferita"), (str(b.sede), "presa_in_carico")]
    )


def test_accesso_al_paziente_segue_la_richiesta_senza_togliere_quello_proprio(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    b = destinazione(amb, m)
    rid, _ = richiesta_pianificabile(amb, m)
    assert trasferisci(amb, m, rid, b.sede).status_code == 200
    a = accessi(amb, az, m.paz)
    assert a[m.sede] == [("creazione", True)]  # il paziente e della sede che lo ha creato: resta
    assert a[b.sede] == [("trasferimento", True)]
    # un ritorno alla prima sede: la seconda perde l'accesso avuto solo dal trasferimento
    [(tid,)] = amb.righe(az, "SELECT id FROM request_transfer")
    assert prendi(amb, b, str(tid)).status_code == 200
    r = trasferisci(amb, b, rid, m.sede, dettaglio(amb, b, rid)["version"], "errore_di_sede")
    assert r.status_code == 200, r.text
    assert accessi(amb, az, m.paz)[b.sede] == [("trasferimento", False)]
    assert amb.client.get(amb.s(az, b.sede, "patients", str(m.paz)), headers=b.h).status_code == 404
    assert conta(amb, az, "request_transfer") == [2]


def test_serie_trasferita_con_le_sue_ricorrenze(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    b = destinazione(amb, m)
    rid, ric, occ = serie(amb, m)
    assert annulla_occ(amb, m, rid, occ[0]["id"]).status_code == 200
    futuro = {"future": {"from_date": LUN2, "weekdays": [2], "window": MATTINA, "occurrence_count": 2}}
    t = trasferisci(amb, m, rid, b.sede, dettaglio(amb, m, rid)["version"]).json()
    assert anteprima(amb, m, ric, **futuro).status_code == 404
    n = anteprima(amb, b, ric, **futuro)
    assert n.status_code == 409 and n.json()["code"] == "trasferimento_in_attesa"
    assert prendi(amb, b, t["id"]).status_code == 200
    assert anteprima(amb, b, ric, **futuro).status_code == 200


def test_non_trasferibile_con_visite_confermate_o_annullata(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, _, occ = serie(amb, m)
    conferma_occ(amb, m, occ[0]["id"])
    v = dettaglio(amb, m, rid)["version"]
    r = trasferisci(amb, m, rid, az.s2, v)
    assert r.status_code == 409 and r.json()["code"] == "richiesta_non_trasferibile"
    una, o = richiesta_pianificabile(amb, m)
    assert annulla_occ(amb, m, una, o[0]["id"]).status_code == 200
    r = trasferisci(amb, m, una, az.s2, dettaglio(amb, m, una)["version"])
    assert r.status_code == 409 and r.json()["code"] == "richiesta_non_trasferibile"
    assert conta(amb, az, "request_transfer") == [0]


def test_bozza_trasferita_si_completa_dopo_la_presa_in_carico(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    b = destinazione(amb, m)
    r = amb.client.post(amb.s(az, m.sede, "requests"), headers={**m.h, **chiave()}, json=corpo(m.paz, riga(m.svc, requested_date=GIORNO)))  # fmt: skip
    rid = r.json()["id"]
    t = trasferisci(amb, m, rid, b.sede, 1)
    assert t.status_code == 200, t.text
    pronta = {"state": "da_pianificare"}

    def completa() -> Any:
        v = dettaglio(amb, b, rid)["version"]
        return amb.client.patch(
            amb.s(az, b.sede, "requests", rid), headers={**b.h, **se(str(v))}, json=pronta
        )

    assert completa().status_code == 409
    assert prendi(amb, b, t.json()["id"]).status_code == 200
    assert completa().status_code == 200


def test_rifiuti_versione_sede_e_motivo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, _ = richiesta_pianificabile(amb, m)
    assert trasferisci(amb, m, rid, az.s2, 9).status_code == 412
    assert trasferisci(amb, m, rid, m.sede).status_code == 422
    assert trasferisci(amb, m, rid, az.s2, motivo="boh").status_code == 422
    assert trasferisci(amb, m, rid, uuid.uuid4()).status_code == 404
    fuori = azienda_nuova(amb.owner)
    assert trasferisci(amb, m, rid, fuori.s1).status_code == 404
    url = amb.s(az, m.sede, "requests", rid, "transfer")
    assert (
        amb.client.post(url, headers=m.h, json={"to_site_id": str(az.s2), "reason_code": "altro"}).status_code
        == 428
    )
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE site SET timezone = 'Europe/London' WHERE id = %s", (az.s2,))
    assert trasferisci(amb, m, rid, az.s2).status_code == 422
    assert conta(amb, az, "request_transfer") == [0]
    assert elenco(amb, m, direction="boh").status_code == 422


def test_permessi_un_amministrativo_della_sola_sede_di_partenza(amb: Amb, az: Azienda) -> None:
    """Chi trasferisce non deve operare nella destinazione; chi prende in carico si (PER-038 e PER-022)."""
    m = mondo(amb, az)
    mondo(amb, az, sede=az.s2)
    rid, _ = richiesta_pianificabile(amb, m)
    _, ho = amb.utente(az, O, [m.sede])
    assert trasferisci(amb, m, rid, az.s2, h=ho).status_code == 403
    assert elenco(amb, m, h=ho, direction="in").status_code == 403
    vietato, hv = amb.utente(az, A, [m.sede])
    amb.sede(hv, m.sede)
    amb.nega(az, vietato, m.d, trs.CH_TRASFERISCI, m.sede)
    assert trasferisci(amb, m, rid, az.s2, h=hv).status_code == 403
    _, ha = amb.utente(az, A, [m.sede])
    amb.sede(ha, m.sede)
    r = trasferisci(amb, m, rid, az.s2, h=ha)
    assert r.status_code == 200, r.text
    dest = SimpleNamespace(az=az, sede=az.s2, h=ha)
    assert prendi(amb, dest, r.json()["id"]).status_code in (403, 404)  # senza la sede di arrivo no
    _, hb = amb.utente(az, A, [az.s2])
    amb.sede(hb, az.s2)
    assert prendi(amb, dest, r.json()["id"], h=hb).status_code == 200


def test_elenco_a_pagine_e_per_stato(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    b = destinazione(amb, m)
    ids = []
    for _ in range(3):
        rid, _ = richiesta_pianificabile(amb, m)
        ids.append(trasferisci(amb, m, rid, b.sede).json()["id"])
    p1 = elenco(amb, b, direction="in", limit=2).json()
    p2 = elenco(amb, b, direction="in", limit=2, cursor=p1["next_cursor"]).json()
    assert [x["id"] for x in p1["items"] + p2["items"]] == ids[::-1] and p2["next_cursor"] is None
    assert prendi(amb, b, ids[1]).status_code == 200
    assert [x["id"] for x in elenco(amb, b, direction="in", state="in_attesa").json()["items"]] == [
        ids[2],
        ids[0],
    ]
    assert [x["id"] for x in elenco(amb, m, direction="out", state="presa_in_carico").json()["items"]] == [
        ids[1]
    ]


def test_trasferimento_e_conferma_insieme_uno_solo_vince(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, occ = richiesta_pianificabile(amb, m)
    p = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]
    v = dettaglio(amb, m, rid)["version"]
    with ThreadPoolExecutor(2) as ex:
        t, c = ex.submit(trasferisci, amb, m, rid, az.s2, v), ex.submit(conferma, amb, m, p)
        rt, rc = t.result(), c.result()
    assert (rt.status_code == 200) != (rc.status_code == 200), (rt.text, rc.text)
    assert rt.status_code in (200, 409, 412) and rc.status_code in (200, 404, 409)
    assert (attivi(amb, m)[1] == []) is (rt.status_code == 200)


def test_due_prese_in_carico_insieme_una_sola(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    b = destinazione(amb, m)
    rid, _ = richiesta_pianificabile(amb, m)
    tid = trasferisci(amb, m, rid, b.sede).json()["id"]
    with ThreadPoolExecutor(2) as ex:
        assert sorted(r.status_code for r in ex.map(lambda _: prendi(amb, b, tid), range(2))) == [200, 409]
