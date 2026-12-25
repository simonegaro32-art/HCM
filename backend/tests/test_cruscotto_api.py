"""Quadro operativo, ricerca globale, righe del calendario e storia della visita (W-HUB-001, W-HUB-002, W-HUB-012, W-HUB-014;
CA-HUB-001-01, CA-HUB-002-01, CA-HUB-012-01, CA-HUB-014-01; TV-HUB-001/002/012/014; DEC-111, DEC-112, DEC-115, DEC-116).
Dati SINTETICI; orologio finto 2030-01-07."""

# ruff: noqa: E501, F401, F811 (righe lunghe; fixture riusate)
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import pytest

from tests.account_ambiente import Azienda, azienda_nuova
from tests.operatori_ambiente import inserisci_operatore
from tests.parametri_ambiente import A, Amb, D
from tests.pazienti_ambiente import COGNOME, NOME, PERMESSO_PAZIENTE, TELEFONO, inserisci_paziente
from tests.pian_ambiente import GIORNO, fermo_veicolo, mondo, richiesta_pianificabile
from tests.variazioni_ambiente import amb, annulla_visita, az, conferma_occ
from tests.veicoli_ambiente import inserisci_veicolo

pytestmark = pytest.mark.db


def url(amb: Amb, m: SimpleNamespace, *parti: Any) -> str:
    return amb.s(m.az, m.sede, *parti)


def cerca_testo(amb: Amb, m: SimpleNamespace, q: str, h: Any = None, **p: Any) -> Any:
    return amb.client.get(url(amb, m, "search"), headers=h or m.h, params={"q": q, **p})


def visita(amb: Amb, az: Azienda) -> tuple[SimpleNamespace, SimpleNamespace]:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m, priority="urgente")
    return m, conferma_occ(amb, m, occ[0]["id"])


def senza_pazienti(amb: Amb, az: Azienda, m: SimpleNamespace) -> dict[str, str]:
    a, h = amb.utente(az, A, [m.sede])
    amb.nega(az, a, m.d, PERMESSO_PAZIENTE, m.sede)
    return amb.sede(h, m.sede)


# --- calendario e tabella: la stessa riga, con i nomi (DEC-111) ---


def test_le_righe_delle_visite_portano_i_nomi_secondo_il_permesso(amb: Amb, az: Azienda) -> None:
    m, v = visita(amb, az)
    p = {"from": GIORNO, "to": GIORNO}
    r = amb.client.get(url(amb, m, "visits"), headers=m.h, params=p).json()["items"][0]
    assert r["patient_name"] == f"{COGNOME} {NOME}" and r["service_name"] and r["priority"] == "urgente"
    assert r["vehicle"]["id"] == v.veicolo and r["vehicle"]["code"].startswith("MZ0")
    assert [o["id"] for o in r["operators"]] == r["operator_ids"] == v.ops and all(
        o["name"] for o in r["operators"]
    )
    d = amb.client.get(url(amb, m, "visits", v.id), headers=m.h).json()
    assert {k: d[k] for k in r} == r, "elenco e dettaglio dicono la stessa cosa"
    t = amb.client.get(url(amb, m, "visits"), headers=senza_pazienti(amb, az, m), params=p)
    assert t.json()["items"][0]["patient_name"] is None and COGNOME not in t.text
    # annullata: resta nella tabella, con mezzo e squadra che aveva
    assert annulla_visita(amb, m, v.id).status_code == 200
    x = amb.client.get(url(amb, m, "visits"), headers=m.h, params=p).json()["items"][0]
    assert x["confirmation_state"] == "annullata" and x["service_name"] == r["service_name"]


# --- pagina iniziale ---


def test_quadro_di_oggi(amb: Amb, az: Azienda) -> None:
    m, v = visita(amb, az)
    _, altre = richiesta_pianificabile(amb, m)
    vuoto = amb.client.get(url(amb, m, "dashboard"), headers=m.h).json()
    assert (vuoto["day"], vuoto["visits"]["total"], vuoto["operators"]) == ("2030-01-07", 0, [])
    assert (
        vuoto["to_schedule"]["total"] == 1
        and vuoto["to_schedule"]["items"][0]["occurrence_id"] == altre[0]["id"]
    )
    assert vuoto["to_schedule"]["items"][0]["deadline_state"] == "nei_termini"
    amb.banco.orologio.ora = datetime(2030, 6, 3, 7, 0, tzinfo=UTC)
    _, h = amb.utente(az, D, [m.sede])  # la sessione di prima e scaduta: cinque mesi dopo
    amb.sede(h, m.sede)
    fermo_veicolo(amb.owner, az, m.veicolo, m.d)
    r = amb.client.get(url(amb, m, "dashboard"), headers=h)
    assert r.status_code == 200, r.text
    q = r.json()
    assert q["day"] == GIORNO and q["visits"]["total"] == 1
    assert {o["id"] for o in q["operators"]} == {str(o) for o in m.ops}
    assert q["operators"][0]["shift_start"].startswith("2030-06-03T06:00")
    assert [(x["id"], x["unavailable"]) for x in q["vehicles"]] == [(str(m.veicolo), True)]
    assert v.id not in str(q["to_schedule"]), "una visita confermata non e da pianificare"
    # BR-REP-003: niente statistiche o confronti
    for parola in ("average", "percent", "ranking", "score", "trend"):
        assert parola not in r.text


def test_avvisi_sempre_presenti_e_uguali_a_quelli_dei_conflitti(amb: Amb, az: Azienda) -> None:
    m, v = visita(amb, az)
    r = amb.client.post(
        url(amb, m, "vehicles", m.veicolo, "unavailability"),
        headers=m.h,
        json={
            "starts_at": f"{GIORNO}T00:00:00+02:00",
            "ends_at": f"{GIORNO}T23:00:00+02:00",
            "reason_code": "manutenzione",
        },
    )
    assert r.status_code == 201, r.text
    aperti = amb.client.get(url(amb, m, "planning", "conflicts"), headers=m.h).json()["items"]
    q = amb.client.get(url(amb, m, "dashboard"), headers=m.h).json()
    assert q["alerts_total"] == len(aperti) and {a["id"] for a in q["alerts"]} == {c["id"] for c in aperti}
    assert aperti
    assert q["alerts"][0]["visit_id"] == v.id and q["alerts"][0]["agreed_start"]


def test_quadro_senza_i_permessi_di_un_riquadro(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    a, h = amb.utente(az, A, [m.sede])
    for chiave in ("operativo.operatori.gestire", "operativo.risorse.gestire", "operativo.richieste.creare"):
        amb.nega(az, a, m.d, chiave, m.sede)
    amb.sede(h, m.sede)
    q = amb.client.get(url(amb, m, "dashboard"), headers=h).json()
    assert (q["operators"], q["vehicles"], q["to_schedule"]) == (None, None, None) and "alerts" in q


# --- ricerca (CA-HUB-014-01) ---


def test_ricerca_parziale_raggruppata_e_senza_maiuscole(amb: Amb, az: Azienda) -> None:
    m, v = visita(amb, az)
    r = cerca_testo(amb, m, COGNOME[1:6].upper())
    assert r.status_code == 200, r.text
    q = r.json()
    assert [p["id"] for p in q["patients"]["items"]] == [str(m.paz)]
    assert [x["id"] for x in q["visits"]["items"]] == [v.id] and q["visits"]["items"][0][
        "patient_name"
    ] == f"{COGNOME} {NOME}"
    assert q["operators"]["items"] == q["vehicles"]["items"] == []
    # due parole, in qualunque ordine
    assert len(cerca_testo(amb, m, f"{NOME[:4]} {COGNOME[:5]}").json()["patients"]["items"]) == 1
    assert cerca_testo(amb, m, f"{NOME[:4]} inesistente").json()["patients"]["items"] == []
    assert [x["id"] for x in cerca_testo(amb, m, "zp0").json()["vehicles"]["items"]] == [str(m.veicolo)]
    assert {x["id"] for x in cerca_testo(amb, m, "OP").json()["operators"]["items"]} >= {
        str(o) for o in m.ops
    }


def test_ricerca_solo_nella_sede_e_nell_azienda(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    altra = azienda_nuova(amb.owner)
    da, _ = amb.utente(altra, D, [altra.s1])
    for azienda, sede, chi in ((az, az.s2, m.d), (altra, altra.s1, da)):
        inserisci_paziente(amb.owner, azienda.id, sede, chi, "Altrove", COGNOME)
        inserisci_operatore(amb.owner, azienda.id, sede, f"OPX{sede.hex[:4]}")
        inserisci_veicolo(amb.owner, azienda.id, sede, f"MZX{sede.hex[:4]}", f"ZPX{sede.hex[:4].upper()}")
    assert [p["id"] for p in cerca_testo(amb, m, COGNOME).json()["patients"]["items"]] == [str(m.paz)]
    assert cerca_testo(amb, m, "OPX").json()["operators"]["items"] == []
    assert cerca_testo(amb, m, "MZX").json()["vehicles"]["items"] == []


def test_ricerca_senza_permessi_non_rivela_nulla(amb: Amb, az: Azienda) -> None:
    m, v = visita(amb, az)
    h = senza_pazienti(amb, az, m)
    q = cerca_testo(amb, m, COGNOME, h).json()
    assert q["patients"] is None and q["visits"]["items"] == [], (
        "una visita non si trova per nome del paziente"
    )
    nome = amb.client.get(url(amb, m, "visits", v.id), headers=m.h).json()["service_name"]
    per_nome = cerca_testo(amb, m, nome, h).json()["visits"]["items"]
    assert [(x["id"], x["patient_name"]) for x in per_nome] == [(v.id, None)]
    a, h2 = amb.utente(az, A, [m.sede])
    amb.nega(az, a, m.d, "operativo.ricerca.esportare", m.sede)
    amb.sede(h2, m.sede)
    assert cerca_testo(amb, m, COGNOME, h2).status_code == 403


def test_ricerca_limiti_e_caratteri_speciali(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    for i in range(3):
        inserisci_paziente(amb.owner, az.id, m.sede, m.d, f"Prova{i}", "Limitelli")
    q = cerca_testo(amb, m, "limitelli", limit=2).json()["patients"]
    assert len(q["items"]) == 2 and q["has_more"] is True
    assert cerca_testo(amb, m, "limitelli", limit=3).json()["patients"]["has_more"] is False
    for jolly in ("%%", "__", "\\\\", "' OR 1=1 --"):
        assert cerca_testo(amb, m, jolly).json()["patients"]["items"] == [], jolly
    for male in ("", "a", "  a  ", "a b c d e f g", "x" * 81):
        r = cerca_testo(amb, m, male)
        assert r.status_code == 422, male
    assert cerca_testo(amb, m, "qualcosa", limit=51).status_code == 422
    assert TELEFONO not in cerca_testo(amb, m, "MZ0").text


# --- storico (CA-HUB-012-01) ---


def test_storia_della_visita_in_ordine_con_i_nomi(amb: Amb, az: Azienda) -> None:
    m, v = visita(amb, az)
    assert annulla_visita(amb, m, v.id).status_code == 200
    r = amb.client.get(url(amb, m, "visits", v.id, "history"), headers=m.h)
    assert r.status_code == 200, r.text
    s = r.json()
    assert [e["event_type"] for e in s["items"]] == ["visita.annullata", "visita.confermata"]
    assert (
        s["items"][0]["before_after_minimal"]["after"]["stato"] == "annullata"
        and s["items"][0]["reason_code"]
    )
    assert s["labels"][str(m.d)] and s["labels"][v.id].startswith(f"{COGNOME} {NOME}, ")
    senza = amb.client.get(url(amb, m, "visits", v.id, "history"), headers=senza_pazienti(amb, az, m))
    assert senza.status_code == 200 and COGNOME not in senza.text and senza.json()["labels"][v.id]
    # pagina per pagina
    p1 = amb.client.get(url(amb, m, "visits", v.id, "history"), headers=m.h, params={"limit": 1}).json()
    p2 = amb.client.get(
        url(amb, m, "visits", v.id, "history"), headers=m.h, params={"limit": 1, "cursor": p1["next_cursor"]}
    ).json()
    assert [p1["items"][0]["id"], p2["items"][0]["id"]] == [e["id"] for e in s["items"]] and p2[
        "next_cursor"
    ] is None
    # nessuna rotta la modifica
    for metodo in ("put", "patch", "delete", "post"):
        assert (
            getattr(amb.client, metodo)(url(amb, m, "visits", v.id, "history"), headers=m.h).status_code
            == 405
        )
    assert amb.client.get(url(amb, m, "visits", uuid.uuid4(), "history"), headers=m.h).status_code == 404
    amb.sede(m.h, az.s2)
    assert amb.client.get(amb.s(az, az.s2, "visits", v.id, "history"), headers=m.h).status_code == 404


def test_storico_filtrato_per_paziente_operatore_e_veicolo(amb: Amb, az: Azienda) -> None:
    m, v = visita(amb, az)
    libero = next(str(o) for o in m.ops if str(o) not in v.ops)
    base = f"/api/v1/tenants/{az.id}/operational-history"

    def storico(h: Any = None, **p: Any) -> Any:
        # gli eventi portano l'istante del database, non quello dell'orologio finto
        vero = datetime.now(UTC)
        r = amb.client.get(
            base,
            headers=h or m.h,
            params={
                "from": (vero - timedelta(days=1)).isoformat(),
                "to": (vero + timedelta(days=1)).isoformat(),
                "labels": True,
                **p,
            },
        )
        assert r.status_code == 200, r.text
        return r.json()

    tutti = storico()
    assert any(e["aggregate_id"] == v.id for e in tutti["items"]) and tutti["labels"][v.id]
    for filtro in ({"operator_id": v.ops[0]}, {"vehicle_id": v.veicolo}):
        assert {e["aggregate_id"] for e in storico(**filtro)["items"]} == {v.id}
    assert storico(operator_id=libero)["items"] == [] and storico(vehicle_id=str(uuid.uuid4()))["items"] == []
    del_paziente = storico(patient_id=str(m.paz))["items"]
    assert {"visita", "richiesta"} <= {e["aggregate_type"] for e in del_paziente}
    h = senza_pazienti(amb, az, m)
    assert storico(h, patient_id=str(m.paz))["items"] == [], (
        "senza PER-021 il filtro per paziente non rivela nulla"
    )
    assert COGNOME not in str(storico(h))
    # ogni filtro su una persona lascia traccia col solo id (come il filtro per autore)
    tracce = repr(amb.banco.audit.eventi)
    assert "eventi_per_operator" in tracce and "eventi_per_patient" in tracce and COGNOME not in tracce
    # chi lavora in un'altra sede non trova nulla con gli stessi filtri
    _, altrove = amb.utente(az, A, [az.s2])
    amb.sede(altrove, az.s2)
    for filtro in ({"operator_id": v.ops[0]}, {"vehicle_id": v.veicolo}, {"patient_id": str(m.paz)}):
        assert [e for e in storico(altrove, **filtro)["items"] if e["aggregate_id"] == v.id] == []
