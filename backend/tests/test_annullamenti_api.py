"""Annullamento di una visita o di un'occorrenza via API (W-HUB-008, W-REQ-009; CA-HUB-008-01, CA-REQ-009-01; SC-03-16,
TV-HUB-008, TV-REQ-009, INT-16; DEC-106; DoR M06 §10). Sessioni reali, ruolo applicativo, RLS FORCE. Dati SINTETICI."""

# ruff: noqa: E501, F811 (righe lunghe nei test; fixture importate; nomi di tabella fissi)
from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from importlib import import_module

import pytest
from sqlalchemy import create_engine

from hcm_backend import annullamenti, conservazione
from hcm_backend.db import sync_url
from tests import conservazione_ambiente as cons
from tests.account_ambiente import Azienda, azienda_nuova
from tests.parametri_ambiente import A, Amb, O
from tests.pian_ambiente import GIORNO, cerca, conferma, conta, mondo, se
from tests.test_conflitti_api import aperti, blocca_mezzo, leggi, visita
from tests.test_modifiche_api import attivi, chiedi
from tests.variazioni_ambiente import (
    LUN,
    amb,  # noqa: F401
    annulla_occ,
    annulla_visita,
    az,  # noqa: F401
    conferma_occ,
    date_vive,
    dettaglio,
    occorrenze,
    outbox,
    serie,
)

pytestmark = pytest.mark.db
PIANO = ("planning_proposal", "optimization_run", "planning_review_request", "tec_job")


def test_motivi_uguali_nel_contratto_e_nella_migrazione() -> None:
    m0051 = import_module("hcm_backend.migrations.versions.0051_annullamenti_serie_trasferimenti")
    assert annullamenti.MOTIVI == m0051.MOTIVI and annullamenti.MOTIVO_MODIFICA == m0051.MOTIVO_MODIFICA


def test_ca_hub_008_annullata_risorse_libere_motivo_e_nessuna_proposta(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, giorni=("2030-06-03", "2030-06-05"))
    rid, ric, occ = serie(amb, m)
    v = conferma_occ(amb, m, occ[0]["id"])
    altra = conferma_occ(amb, m, occ[1]["id"])
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201  # un conflitto aperto da chiudere
    assert len(aperti(amb, m)) == 1
    foto = conta(amb, az, *PIANO)
    prima = leggi(amb, m, altra)
    r = annulla_visita(amb, m, v.id)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "occurrence_id": v.occ, "visit_id": v.id, "request_id": rid, "state": "annullata",
        "reason_code": "richiesta_paziente", "request_state": "parzialmente_pianificata",
    }  # fmt: skip
    # risorse libere, quelle dell'altra visita no; nessuna proposta, ricerca o riesame (CA-HUB-008-01)
    assert attivi(amb, m) == (altra.ops, [altra.veicolo])
    assert conta(amb, az, *PIANO) == foto
    assert aperti(amb, m) == []
    assert [c["resolution_code"] for c in aperti(amb, m, state="tutti")] == ["annullamento"]
    assert leggi(amb, m, altra) == prima
    d = leggi(amb, m, v)
    assert d["confirmation_state"] == "annullata" and d["version"] == 2
    assert d["cancellation"]["reason_code"] == "richiesta_paziente"
    assert d["cancellation"]["cancelled_by"] == str(m.d) and d["cancellation"]["scope"] == "singola"
    o = {x["id"]: x for x in occorrenze(amb, m, rid)}
    assert [x["planning_state"] for x in o.values()] == [
        "annullata", "confermata", "da_pianificare", "da_pianificare",
    ]  # fmt: skip
    assert o[v.occ]["visit"] is None and o[v.occ]["cancellation"]["visit_id"] == v.id
    assert o[v.occ]["pending_reasons"] == [] and o[v.occ]["deadline_at"] is None
    regola = dettaglio(amb, m, rid)["lines"][0]
    assert regola["recurrence"]["id"] == ric and regola["recurrence"]["ended_from"] is None
    assert regola["occurrences"] == 3
    [(prima_dopo, motivo)] = amb.righe(
        az,
        "SELECT before_after_minimal, reason_code FROM operational_history_event WHERE event_type = 'visita.annullata'",
    )
    assert motivo == "richiesta_paziente" and prima_dopo["after"] == {
        "stato": "annullata",
        "ampiezza": "singola",
    }
    assert outbox(amb, m).count("visita_annullata") == 1
    assert ("visite.annulla", "consentito") in [(e[0], e[1]) for e in amb.eventi(az, "visite.annulla")]
    # il posto liberato si puo usare davvero, e l'occorrenza annullata non si pianifica piu
    n = cerca(amb, m, occurrence_id=v.occ)
    assert n.status_code == 409 and n.json()["code"] == "occorrenza_non_pianificabile"
    n = chiedi(amb, m, visit_id=v.id, start=v.cambio["proposed_start"])
    assert n.status_code == 409 and n.json()["code"] == "visita_non_modificabile"


def test_ripetuta_versione_diversa_motivo_e_corpo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    url = amb.s(az, m.sede, "visits", v.id, "cancel")
    assert amb.client.post(url, headers=m.h, json={"reason_code": "altro"}).status_code == 428
    for corpo in ({}, {"reason_code": "boh"}, {"reason_code": "ricorrenza_modificata"}, {"reason_code": "altro", "note": "x"}):  # fmt: skip
        assert amb.client.post(url, headers={**m.h, **se("1")}, json=corpo).status_code == 422, corpo
    assert annulla_visita(amb, m, v.id, versione=9).status_code == 412
    assert conta(amb, az, "occurrence_cancellation") == [0] and attivi(amb, m)[1] == [v.veicolo]
    assert annulla_visita(amb, m, v.id).status_code == 200
    r = annulla_visita(amb, m, v.id, versione=2)
    assert r.status_code == 409 and r.json()["code"] == "visita_non_modificabile"
    assert conta(amb, az, "occurrence_cancellation") == [1]


def test_gia_partita_non_si_annulla(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    amb.banco.orologio.ora = datetime.fromisoformat(v.cambio["planned_departure"]) + timedelta(seconds=1)
    m.h = amb.sede(amb.accesso(az, amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", m.d)[0][0]), m.sede)  # fmt: skip
    r = annulla_visita(amb, m, v.id)
    assert r.status_code == 409 and r.json()["code"] == "visita_non_modificabile", r.text
    assert leggi(amb, m, v)["confirmation_state"] == "confermata"


def test_occorrenza_in_attesa_annullata_e_richiesta_annullata_per_ultima(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, _, occ = serie(amb, m, fine="2030-06-05")
    p = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]
    assert annulla_occ(amb, m, rid, occ[0]["id"], versione=3).status_code == 412
    r = annulla_occ(amb, m, rid, occ[0]["id"], occ[0]["version"])
    assert (
        r.status_code == 200
        and r.json()["request_state"] == "da_pianificare"
        and r.json()["visit_id"] is None
    )
    assert date_vive(amb, m, rid) == ["2030-06-05"]
    # la proposta calcolata prima non crea piu la visita
    c = conferma(amb, m, p)
    assert c.status_code == 409, c.text
    assert (
        amb.client.get(amb.s(az, m.sede, "planning", "proposals", p["id"]), headers=m.h).json()["state"]
        == "superata"
    )
    n = annulla_occ(amb, m, rid, occ[0]["id"], 2)
    assert n.status_code == 409 and n.json()["code"] == "occorrenza_non_annullabile"
    r = annulla_occ(amb, m, rid, occ[1]["id"])
    assert r.json()["request_state"] == "annullata"
    assert dettaglio(amb, m, rid)["state"] == "annullata"
    elenco = amb.client.get(amb.s(az, m.sede, "requests"), headers=m.h, params={"state": "annullata"})
    assert [x["id"] for x in elenco.json()["items"]] == [rid]
    assert "visita_annullata" not in outbox(amb, m)


def test_confermata_si_annulla_come_visita(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, _, occ = serie(amb, m)
    conferma_occ(amb, m, occ[0]["id"])
    r = annulla_occ(amb, m, rid, occ[0]["id"], 2)
    assert r.status_code == 409 and r.json()["code"] == "occorrenza_gia_confermata"


def test_duplicati_ignorano_le_annullate(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, _, occ = serie(amb, m)
    altra, _, _ = serie(amb, m)

    def doppie() -> list[str]:
        r = amb.client.post(amb.s(az, m.sede, "requests", altra, "duplicate-check"), headers=m.h)
        return [d["date"] for d in r.json()["duplicates"]]

    assert LUN in doppie()
    assert annulla_occ(amb, m, rid, occ[0]["id"]).status_code == 200
    assert LUN not in doppie() and len(doppie()) == 3


def test_permessi_sede_e_azienda(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rid, _, occ = serie(amb, m)
    v = conferma_occ(amb, m, occ[0]["id"])
    _, ho = amb.utente(az, O, [m.sede])
    assert annulla_visita(amb, m, v.id, h=ho).status_code == 403
    assert annulla_occ(amb, m, rid, occ[1]["id"], h=ho).status_code == 403
    a, ha = amb.utente(az, A, [m.sede])
    amb.sede(ha, m.sede)
    amb.nega(az, a, m.d, annullamenti.CH_ANNULLA, m.sede)  # PER-025 tolto, PER-022 e PER-024 restano
    assert annulla_visita(amb, m, v.id, h=ha).status_code == 403
    assert annulla_occ(amb, m, rid, occ[1]["id"], h=ha).status_code == 403
    # altra sede e altra azienda: 404 uniforme, nessun effetto
    altra_sede = mondo(amb, az, sede=az.s2)
    for r in (
        annulla_visita(amb, altra_sede, v.id),
        annulla_occ(amb, altra_sede, rid, occ[1]["id"]),
        annulla_visita(amb, altra_sede, str(uuid.uuid4())),
    ):
        assert r.status_code == 404, r.text
    amb.sede(m.h, m.sede)
    fuori = azienda_nuova(amb.owner)
    estraneo = mondo(amb, fuori)
    assert annulla_visita(amb, estraneo, v.id).status_code == 404
    assert annulla_visita(amb, estraneo, v.id, h=m.h).status_code in (403, 404)
    assert conta(amb, az, "occurrence_cancellation") == [0]


def test_annullamento_e_conferma_insieme_mai_una_visita_su_un_occorrenza_annullata(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    rid, _, occ = serie(amb, m)
    for x in occ[:1]:
        p = cerca(amb, m, occurrence_id=x["id"]).json()["proposals"][0]
        with ThreadPoolExecutor(2) as ex:
            a, c = ex.submit(annulla_occ, amb, m, rid, x["id"]), ex.submit(conferma, amb, m, p)
            ra, rc = a.result(), c.result()
        assert sorted((ra.status_code, rc.status_code)) == [200, 409], (ra.text, rc.text)
        stato = occorrenze(amb, m, rid)[0]["planning_state"]
        assert stato == ("annullata" if ra.status_code == 200 else "confermata")
        assert (attivi(amb, m)[1] == []) is (ra.status_code == 200)


def test_annullamento_e_fermo_del_mezzo_insieme_nessun_conflitto_resta_aperto(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.submit(annulla_visita, amb, m, v.id), ex.submit(blocca_mezzo, amb, m, v.veicolo)
        ra, rb = a.result(), b.result()
    assert (ra.status_code, rb.status_code) == (200, 201), (ra.text, rb.text)
    assert aperti(amb, m) == [] and attivi(amb, m) == ([], [])


def test_due_annullamenti_insieme_un_solo_effetto(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    with ThreadPoolExecutor(2) as ex:
        esiti = sorted(r.status_code for r in ex.map(lambda _: annulla_visita(amb, m, v.id), range(2)))
    assert esiti == [200, 409]
    assert conta(amb, az, "occurrence_cancellation") == [1] and outbox(amb, m).count("visita_annullata") == 1
    assert GIORNO == LUN


def test_ca_hub_029_paziente_con_visite_la_conservazione_non_lo_tocca(
    amb: Amb, az: Azienda, retention_dsn: str
) -> None:
    """W-HUB-029, DEC-117: con una regola FINTA scaduta il paziente che ha visite (una confermata, una annullata) resta,
    con visite e storia. Nessuna durata vera e nessuna cancellazione finche TBD-13 e aperto."""
    m = mondo(amb, az, giorni=("2030-06-03", "2030-06-05"))
    _, _, occ = serie(amb, m)
    v, altra = conferma_occ(amb, m, occ[0]["id"]), conferma_occ(amb, m, occ[1]["id"])
    assert annulla_visita(amb, m, v.id).status_code == 200
    tabelle = ("patient", "patient_address", "patient_event", "visit", "service_request")
    foto = conta(amb, az, *tabelle)
    cons.regola(amb.owner, az.id, "paziente", "cancella", giorni=1)
    motore = create_engine(sync_url(retention_dsn), hide_parameters=True)
    try:
        esito = conservazione.applica(motore, az.id, cons.ORA + timedelta(days=3650))
    finally:
        motore.dispose()
    assert (esito.per_categoria["paziente"].cancellati, esito.per_categoria["paziente"].anonimizzati) == (
        0,
        0,
    )
    assert conta(amb, az, *tabelle) == foto
    assert leggi(amb, m, altra)["confirmation_state"] == "confermata"
