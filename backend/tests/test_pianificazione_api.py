"""Pianificazione via API (W-HUB-006, W-HUB-028, W-HUB-027, W-LIF-002, W-HUB-011, W-VIS-003, W-LIF-001; PER-023, PER-024;
TV/GX-HUB-006, SC-03-08, SC-03-11, INT-16, L12; DEC-94..98; DoR M06 §7.6). Sessioni reali, ruolo applicativo reale, RLS FORCE,
orologio finto del server (2030-01-07). Dati SINTETICI. Ogni prova negativa ha il suo controllo positivo."""

# ruff: noqa: E501 (righe lunghe di SQL e commenti nei test)
from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from functools import partial
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests import conservazione_ambiente as cons
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova
from tests.pazienti_ambiente import SENTINELLE, VIA, svuota_pazienti_di_prova
from tests.pian_ambiente import (
    GIORNO,
    cerca,
    chiave,
    collega_operatore,
    conferma,
    conta,
    fermo_veicolo,
    mondo,
    richiesta_pianificabile,
    se,
    sede_con_turni,
    turno,
    verifica,
)
from tests.richieste_ambiente import riga, svuota_richieste_di_prova
from tests.veicoli_ambiente import svuota_veicoli_di_prova

pytestmark = pytest.mark.db


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(
            database_url=app_dsn, environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client)
    svuota_richieste_di_prova(owner_dsn)
    svuota_pazienti_di_prova(owner_dsn)
    cons.svuota_conservazione_di_prova(owner_dsn)
    svuota_operatori_di_prova(owner_dsn)
    svuota_veicoli_di_prova(owner_dsn)
    svuota_cataloghi_di_prova(owner_dsn)
    svuota_parametri_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


VISITA = ("visit", "visit_agreement_revision", "appointment_change_verification", "visit_address_snapshot")
SCRITTURE = (
    *VISITA,
    "schedule_revision",
    "route_block",
    "route_block_member",
    "route_stop",
    "route_leg",
    "visit_role_assignment",
    "visit_schedule_revision",
    "operator_commitment",
    "vehicle_commitment",
    "proposal_acceptance",
)
FERIALI = (
    "2030-06-03",
    "2030-06-04",
    "2030-06-05",
    "2030-06-06",
    "2030-06-07",
    "2030-06-10",
    "2030-06-11",
    "2030-06-12",
    "2030-06-13",
    "2030-06-14",
)


def prima_proposta(amb: Amb, m: Any, occ: dict[str, Any]) -> dict[str, Any]:
    r = cerca(amb, m, occurrence_id=occ["id"])
    assert r.status_code == 200, r.text
    assert r.json()["proposals"], r.text
    return dict(r.json()["proposals"][0])


def in_parallelo_con_barriera(amb: Amb, az: Azienda, m: Any, giorno: str, lavori: list[Any]) -> list[Any]:
    """Lancia i lavori in thread mentre una connessione owner tiene il lock di ambito del giorno; li rilascia solo
    quando in `pg_locks` almeno due sessioni distinte sono in attesa: i due tentativi sono davvero in gara."""
    import datetime as _dt
    import time

    from hcm_backend import ambito

    k = ambito.chiave(az.id, m.sede, _dt.date.fromisoformat(giorno))
    with psycopg.connect(amb.owner, autocommit=True) as tenuto:
        tenuto.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (k,))
        try:
            with ThreadPoolExecutor(max_workers=len(lavori)) as pool:
                futuri = [pool.submit(lavoro) for lavoro in lavori]
                limite = time.monotonic() + 4  # sotto il lock_timeout di 5 s della conferma
                while time.monotonic() < limite:
                    in_attesa = tenuto.execute(
                        "SELECT count(DISTINCT pid) FROM pg_locks WHERE NOT granted"
                    ).fetchone()
                    if in_attesa is not None and in_attesa[0] >= len(lavori):
                        break
                    time.sleep(0.02)
                else:
                    raise AssertionError("i due tentativi non sono entrambi in attesa")
                tenuto.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (k,))
                return [f.result() for f in futuri]
        finally:
            tenuto.execute("SELECT pg_advisory_unlock_all()")


def P(amb: Amb, m: Any, *parti: Any) -> str:
    return amb.s(m.az, m.sede, "planning", *parti)


# --- TV/GX-HUB-006: senza risorse nessuna visita, con risorse visita completa -----------------------------------


def test_hub_006_senza_risorse_nessuna_visita_e_la_ricerca_non_cambia_gli_stati(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az, operatori=0)
    sede_con_turni(amb, m)
    _rid, occ = richiesta_pianificabile(amb, m)
    r = cerca(amb, m, occurrence_id=occ[0]["id"])
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["result_class"] == "SEARCH_EXHAUSTED_SUBDOMAIN" and j["proposals"] == []
    assert "qualifica_mancante" in j["diagnostic_codes"]
    assert conta(amb, az, *SCRITTURE) == [0] * len(SCRITTURE)
    assert amb.righe(az, "SELECT planning_state FROM occurrence") == [("da_pianificare",)]
    assert amb.righe(az, "SELECT state FROM service_request") == [("da_pianificare",)]
    # una proposta inesistente non si conferma: 404, nessuna scrittura
    falsa = {"id": str(uuid.uuid4()), "digest": "0" * 64, "changes": [{"occurrence_id": occ[0]["id"]}]}
    assert conferma(amb, m, falsa).status_code == 404
    assert conta(amb, az, *SCRITTURE) == [0] * len(SCRITTURE)


def test_hub_006_con_risorse_visita_completa_con_tutte_le_scritture(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, posti=2, operatori=3)
    _rid, occ = richiesta_pianificabile(amb, m)
    r = cerca(amb, m, occurrence_id=occ[0]["id"])
    assert r.status_code == 200 and r.json()["result_class"] == "FEASIBLE", r.text
    p = r.json()["proposals"][0]
    assert len(p["changes"][0]["assignments"]) == 2
    assert [a["member_role"] for a in p["changes"][0]["assignments"]].count("conducente") == 1
    assert "metric_l" not in json.dumps(r.json()) and "cost" not in json.dumps(r.json()).lower()
    antes = conta(amb, az, "operator_commitment")
    c = conferma(amb, m, p)
    assert c.status_code == 200, c.text
    j = c.json()
    assert j["revalidated"] is False and j["revision_no"] == 1 and len(j["visits"]) == 1
    assert conta(amb, az, "visit", "visit_agreement_revision", "appointment_change_verification") == [1, 1, 1]
    assert conta(amb, az, "route_block", "route_block_member", "route_stop", "route_leg") == [1, 2, 3, 2]
    assert conta(amb, az, "visit_role_assignment", "visit_schedule_revision", "schedule_revision") == [
        2,
        1,
        1,
    ]
    assert antes == [0] and conta(amb, az, "operator_commitment", "vehicle_commitment") == [2, 1]
    assert amb.righe(az, "SELECT planning_state FROM occurrence") == [("confermata",)]
    assert amb.righe(az, "SELECT state FROM service_request") == [("pianificata",)]
    assert amb.righe(az, "SELECT state FROM planning_proposal WHERE id = %s", p["id"]) == [("confermata",)]
    snap = amb.righe(az, "SELECT source_address_id, street FROM visit_address_snapshot")
    assert snap == [(m.ind, VIA)]
    assert amb.righe(
        az, "SELECT service_date, change_counter FROM planning_scope_revision WHERE change_counter > 1"
    ) == [(__import__("datetime").date.fromisoformat(GIORNO), 2)]
    assert amb.righe(az, "SELECT count(*) FROM proposal_acceptance WHERE revalidated") == [(0,)]
    assert amb.righe(az, "SELECT count(*) FROM tec_outbox WHERE tipo = 'visite_confermate'") == [(1,)]
    assert amb.righe(
        az,
        "SELECT count(*) FROM operational_history_event WHERE aggregate_type = 'visita' AND event_type = 'visita.confermata'",
    ) == [(1,)]
    assert {e[0] for e in amb.eventi(az, "pianificazione.") if e[1] == "consentito"} >= {
        "pianificazione.ricerca_slot",
        "pianificazione.conferma",
    }
    # la visita si legge: calendario, dettaglio (stati distinti), proposta ora confermata
    vid = j["visits"][0]["visit_id"]
    d = amb.client.get(amb.s(az, m.sede, "visits", vid), headers=m.h)
    assert d.status_code == 200 and d.headers["ETag"] == '"1"', d.text
    dj = d.json()
    assert (dj["execution_state"], dj["assignment_execution_state"], dj["delivery_state"]) == (
        "da_eseguire",  # lo stato vero arriva dall'app (DEC-145)
        "eseguibile",  # nessuno da avvisare (DEC-159)
        "non_applicabile",
    )
    assert dj["confirmation_state"] == "confermata" and dj["feasibility_state"] == "fattibile"
    assert dj["verification"]["outcome"] == "accettato" and dj["address"]["street"] == VIA
    g = amb.client.get(P(amb, m, "proposals", p["id"]), headers=m.h)
    assert g.status_code == 200 and g.json()["state"] == "confermata"


def test_hub_006_proposta_falsificata_rifiutata_senza_scritture(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    with psycopg.connect(
        amb.owner
    ) as c:  # il proprietario sospende i trigger di sola aggiunta: falsifica il blocco
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        for t in ("proposal_change", "planning_proposal"):
            c.execute(f"ALTER TABLE {t} DISABLE TRIGGER USER")
        c.execute(
            "UPDATE proposal_change SET planned_return = planned_return + interval '7 minutes' WHERE proposal_id = %s",
            (p["id"],),
        )
        c.execute("UPDATE planning_proposal SET digest = %s WHERE id = %s", ("f" * 64, p["id"]))
        for t in ("proposal_change", "planning_proposal"):
            c.execute(f"ALTER TABLE {t} ENABLE TRIGGER USER")
    r = conferma(amb, m, {**p, "digest": "f" * 64})
    assert r.status_code == 409 and r.json()["code"] == "proposta_non_valida", r.text
    assert {"occurrence_id": occ[0]["id"], "code": "blocco_incoerente"} in r.json()["violations"]
    assert conta(amb, az, *SCRITTURE) == [0] * len(SCRITTURE)
    assert amb.righe(az, "SELECT planning_state FROM occurrence") == [("da_pianificare",)]


def test_hub_006_risorsa_occupata_dopo_la_ricerca_rifiuta_tutto_senza_scritture(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    fermo_veicolo(amb.owner, az, m.veicolo, m.d)
    r = conferma(amb, m, p)
    assert r.status_code == 409 and r.json()["code"] == "proposta_non_valida"
    assert r.json()["violations"] == [{"occurrence_id": occ[0]["id"], "code": "veicolo_indisponibile"}]
    assert conta(amb, az, *SCRITTURE) == [0] * len(SCRITTURE)
    assert amb.righe(az, "SELECT state FROM planning_proposal") != [("confermata",)]


# --- precondizioni, verifica col paziente, idempotenza -----------------------------------------------------------


def test_precondizioni_428_412_e_verifica_col_paziente_422(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    o = occ[0]["id"]
    url = P(amb, m, "proposals", p["id"], "confirm")
    corpo = {"selected_occurrence_ids": [o], "patient_verifications": [verifica(o)]}
    assert (
        amb.client.post(url, headers={**m.h, **se(p["digest"])}, json=corpo).status_code == 428
    )  # niente chiave
    assert amb.client.post(url, headers={**m.h, **chiave()}, json=corpo).status_code == 428  # niente If-Match
    assert amb.client.post(url, headers={**m.h, **chiave(), "If-Match": "*"}, json=corpo).status_code == 428
    assert conferma(amb, m, p, digest="a" * 64).status_code == 412
    casi = {
        "verifica_paziente_mancante": [],
        "verifica_paziente_negativa": [verifica(o, outcome="rifiutato")],
        "verifica_paziente_fuori_finestra": [
            verifica(
                o,
                declared_at=(
                    __import__("datetime").datetime.now(__import__("datetime").UTC) + timedelta(minutes=10)
                ).isoformat(),
            )
        ],
        "selezione_non_valida": [verifica(o), verifica(uuid.uuid4())],
    }
    for codice, ver in casi.items():
        r = conferma(amb, m, p, verifiche=ver)
        assert r.status_code == 422 and r.json()["code"] == codice, (codice, r.text)
    passato = (
        __import__("datetime").datetime.now(__import__("datetime").UTC) - timedelta(hours=73)
    ).isoformat()
    assert (
        conferma(amb, m, p, verifiche=[verifica(o, declared_at=passato)]).json()["code"]
        == "verifica_paziente_fuori_finestra"
    )
    assert conferma(amb, m, p, occ=[o, o]).status_code == 422
    assert conferma(amb, m, p, occ=[str(uuid.uuid4())], verifiche=[]).status_code in (404, 422)
    assert conta(amb, az, *SCRITTURE) == [0] * len(SCRITTURE)
    # controllo positivo: al limite delle finestre ammesse la conferma passa
    ok = (__import__("datetime").datetime.now(__import__("datetime").UTC) - timedelta(hours=71)).isoformat()
    assert conferma(amb, m, p, verifiche=[verifica(o, declared_at=ok)]).status_code == 200


def test_hub_028_accordo_immutabile_e_mai_senza_verifica(amb: Amb, az: Azienda, app_dsn: str) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    c = conferma(amb, m, prima_proposta(amb, m, occ[0]))
    assert c.status_code == 200, c.text
    with psycopg.connect(app_dsn) as conn:
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.Error):
            conn.execute("UPDATE visit_agreement_revision SET duration_s = 60")
        conn.rollback()
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.Error):
            conn.execute("UPDATE visit_agreement_revision SET patient_verification_id = NULL")
        conn.rollback()
    assert amb.righe(az, "SELECT duration_s, agreed_start IS NOT NULL FROM visit_agreement_revision") == [
        (1800, True)
    ]


def test_idempotenza_replica_chiave_riutilizzata_e_proposta_gia_confermata(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    k = chiave()
    ver = [verifica(occ[0]["id"])]
    primo = conferma(amb, m, p, key=k, verifiche=ver)
    assert primo.status_code == 200 and "Idempotent-Replayed" not in primo.headers
    effetti = conta(amb, az, *SCRITTURE)
    replica = conferma(amb, m, p, key=k, verifiche=ver)
    assert replica.status_code == 200 and replica.headers["Idempotent-Replayed"] == "true"
    assert replica.json() == primo.json() and conta(amb, az, *SCRITTURE) == effetti
    diverso = conferma(amb, m, p, key=k, verifiche=[verifica(occ[0]["id"], channel="di_persona")])
    assert diverso.status_code == 409 and diverso.json()["code"] == "chiave_riutilizzata"
    nuova = conferma(amb, m, p)
    assert nuova.status_code == 409 and nuova.json()["code"] == "proposta_gia_confermata"
    # un altro account con la stessa chiave non vede la ricevuta altrui
    _, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    altro = conferma(amb, m, p, key=k, h=ha, verifiche=ver)
    assert altro.status_code == 409 and altro.json()["code"] == "proposta_gia_confermata"
    assert conta(amb, az, *SCRITTURE) == effetti


def test_stessa_chiave_in_parallelo_una_sola_visita(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    k = chiave()
    ver = [verifica(occ[0]["id"])]
    esiti = in_parallelo_con_barriera(
        amb, az, m, GIORNO, [partial(conferma, amb, m, p, key=k, verifiche=ver) for _ in range(2)]
    )
    assert [r.status_code for r in esiti] == [200, 200], [r.text for r in esiti]
    assert sorted("Idempotent-Replayed" in r.headers for r in esiti) == [False, True]
    assert conta(amb, az, "visit", "proposal_acceptance") == [1, 1]


def test_proposta_scaduta_dopo_quindici_minuti_e_superata_da_altra_conferma(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    r = cerca(amb, m, occurrence_id=occ[0]["id"]).json()
    p1, p2 = r["proposals"][0], r["proposals"][1]
    assert conferma(amb, m, p1).status_code == 200
    g = amb.client.get(P(amb, m, "proposals", p2["id"]), headers=m.h)
    assert g.json()["state"] == "superata"  # l'occorrenza non e piu da pianificare (stato derivato)
    d = conferma(amb, m, p2)
    assert d.status_code == 409 and d.json()["code"] == "proposta_superata"
    # scadenza: altra occorrenza, la proposta oltre i 15 minuti non si conferma
    _, occ2 = richiesta_pianificabile(amb, m, riga(m.svc, requested_date="2030-06-04"))
    turno(amb.owner, az, m.sede, m.ops[0], m.d, "2030-06-04")
    pp = prima_proposta(amb, m, occ2[0])
    amb.banco.avanza(minutes=16)
    amb.accesso  # noqa: B018
    h2 = amb.accesso(az, amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", m.d)[0][0])
    amb.sede(h2, m.sede)
    e = conferma(amb, m, pp, h=h2)
    assert e.status_code == 409 and e.json()["code"] == "proposta_superata", e.text
    assert amb.client.get(P(amb, m, "proposals", pp["id"]), headers=h2).json()["state"] == "superata"


# --- W-LIF-002: SC-03-08 (due confermate e una pendente; retry senza effetti; nuova ricerca solo per la pendente) ---


def test_lif_002_sc_03_08_conferma_parziale_della_serie(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, giorni=("2030-06-03", "2030-06-10", "2030-06-17"))
    rich = riga(
        m.svc,
        requested_date=None,
        recurrence={"weekdays": [1], "start_date": "2030-06-03", "occurrence_count": 3},
    )
    rid, occ = richiesta_pianificabile(amb, m, rich)
    assert len(occ) == 3
    r = cerca(amb, m, request_id=rid)
    assert r.status_code == 200 and r.json()["kind"] == "serie", r.text
    p = r.json()["proposals"][0]
    assert len(p["changes"]) == 3 and r.json()["uncovered"] == []
    scelte = sorted(c["occurrence_id"] for c in p["changes"])[:2]
    k = chiave()
    ver = [verifica(o) for o in scelte]
    c = conferma(amb, m, p, scelte, key=k, verifiche=ver)
    assert c.status_code == 200 and len(c.json()["visits"]) == 2, c.text
    assert amb.righe(az, "SELECT state FROM service_request") == [("parzialmente_pianificata",)]
    assert amb.righe(
        az,
        "SELECT count(*) FILTER (WHERE planning_state = 'confermata'), count(*) FILTER (WHERE planning_state = 'da_pianificare') FROM occurrence",
    ) == [(2, 1)]
    effetti = conta(amb, az, *SCRITTURE)
    again = conferma(amb, m, p, scelte, key=k, verifiche=ver)  # retry: nessun effetto
    assert (
        again.status_code == 200
        and again.headers["Idempotent-Replayed"] == "true"
        and conta(amb, az, *SCRITTURE) == effetti
    )
    nuova = cerca(amb, m, request_id=rid).json()  # solo la pendente
    assert len(nuova["proposals"][0]["changes"]) == 1
    pendente = nuova["proposals"][0]["changes"][0]["occurrence_id"]
    assert pendente not in scelte
    assert conferma(amb, m, nuova["proposals"][0]).status_code == 200
    assert amb.righe(az, "SELECT state FROM service_request") == [("pianificata",)]
    assert conta(amb, az, "visit") == [3]


# --- W-HUB-011: SC-03-11 (un 200 e un 409, mai doppia occupazione; contatore cambiato ma valida; 10 ripetizioni) -----


def test_hub_011_sc_03_11_dieci_ripetizioni_un_200_e_un_409_mai_500(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=2, giorni=FERIALI)
    for giorno in FERIALI:
        pr = []
        for _ in range(2):
            _, occ = richiesta_pianificabile(amb, m, riga(m.svc, requested_date=giorno))
            pr.append(prima_proposta(amb, m, occ[0]))
        assert (pr[0]["changes"][0]["proposed_start"], pr[0]["changes"][0]["vehicle_id"]) == (
            pr[1]["changes"][0]["proposed_start"],
            pr[1]["changes"][0]["vehicle_id"],
        )
        esiti = in_parallelo_con_barriera(amb, az, m, giorno, [partial(conferma, amb, m, p) for p in pr])
        assert sorted(r.status_code for r in esiti) == [200, 409], [r.text for r in esiti]
        perso = next(r for r in esiti if r.status_code == 409).json()
        assert perso["code"] == "proposta_non_valida" and perso["violations"], perso
    assert conta(amb, az, "visit", "vehicle_commitment", "operator_commitment") == [10, 10, 10]
    # mai due occupazioni attive sovrapposte sullo stesso mezzo
    assert amb.righe(
        az,
        "SELECT count(*) FROM vehicle_commitment a JOIN vehicle_commitment b ON a.vehicle_id = b.vehicle_id AND a.id < b.id AND a.active AND b.active AND a.occupied_range && b.occupied_range",
    ) == [(0,)]


def test_hub_011_contatore_cambiato_ma_proposta_valida_200_revalidated(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ_x = richiesta_pianificabile(amb, m)
    _, occ_y = richiesta_pianificabile(
        amb,
        m,
        riga(m.svc, requested_date=GIORNO, window={"start": "14:00", "end": "16:00", "mode": "inizio"}),
    )
    px, py = prima_proposta(amb, m, occ_x[0]), prima_proposta(amb, m, occ_y[0])
    cy = conferma(amb, m, py)
    assert cy.status_code == 200 and cy.json()["revalidated"] is False
    cx = conferma(
        amb, m, px
    )  # lo stesso giorno e cambiato (contatore), ma le risorse del mattino sono libere
    assert cx.status_code == 200 and cx.json()["revalidated"] is True, cx.text
    assert amb.righe(az, "SELECT count(*) FROM proposal_acceptance WHERE revalidated") == [(1,)]
    assert amb.righe(az, "SELECT max(change_counter) FROM planning_scope_revision") == [(3,)]


def test_hub_011_lock_timeout_55p03_diventa_409_conflitto_concorrente(amb: Amb, az: Azienda) -> None:
    from hcm_backend import ambito

    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    k = ambito.chiave(az.id, m.sede, __import__("datetime").date.fromisoformat(GIORNO))
    with psycopg.connect(amb.owner, autocommit=True) as tenuto:
        tenuto.execute("SELECT pg_advisory_lock(hashtextextended(%s, 0))", (k,))
        r = conferma(amb, m, p)
        tenuto.execute("SELECT pg_advisory_unlock(hashtextextended(%s, 0))", (k,))
    assert r.status_code == 409 and r.json()["code"] == "conflitto_concorrente", r.text
    assert conta(amb, az, *SCRITTURE) == [0] * len(SCRITTURE)
    assert conferma(amb, m, p).status_code == 200  # controllo positivo: rilasciato il lock, la conferma passa


# --- W-HUB-027: festivo con turno e mezzo: slot; senza turno: nessuno; nessun calendario festivo -------------------


def test_hub_027_festivo_con_turno_ha_slot_senza_turno_nessuno(amb: Amb, az: Azienda) -> None:
    festivo = "2030-08-15"  # Ferragosto
    m = mondo(amb, az, giorni=(festivo,))
    _, con = richiesta_pianificabile(amb, m, riga(m.svc, requested_date=festivo))
    assert cerca(amb, m, occurrence_id=con[0]["id"]).json()["result_class"] == "FEASIBLE"
    sede_con_turni(amb, m, "2030-08-16")  # la sede lavora, ma nessuno che possa fare la visita
    _, senza = richiesta_pianificabile(amb, m, riga(m.svc, requested_date="2030-08-16"))
    r = cerca(amb, m, occurrence_id=senza[0]["id"]).json()
    assert r["result_class"] == "SEARCH_EXHAUSTED_SUBDOMAIN" and r["proposals"] == []
    assert "fuori_turno" in r["diagnostic_codes"]
    assert not amb.righe(
        az, "SELECT 1 FROM information_schema.tables WHERE table_name ~ 'holiday|festiv|calendar'"
    )


# --- W-VIS-003: conferma incompatibile bloccata; `impatti_import` elenca la visita con la conferma invariata ---------


def test_vis_003_import_dopo_la_conferma_elenca_l_impatto_senza_toccare_la_conferma(
    amb: Amb, az: Azienda
) -> None:
    from datetime import UTC, date, datetime

    from hcm_backend.fattibilita import ImpegnoOperatore, Visita, impatti_import
    from hcm_backend.turni import Segmento

    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    c = conferma(amb, m, prima_proposta(amb, m, occ[0]))
    assert c.status_code == 200
    riga_v = amb.righe(
        az,
        "SELECT a.occurrence_id, a.operator_id, g.agreed_start, g.duration_s, b.planned_departure, b.planned_return FROM visit_role_assignment a JOIN visit_agreement_revision g ON g.visit_id = a.visit_id JOIN route_block b ON b.id = a.route_block_id",
    )[0]
    inizio = riga_v[2]
    fine = inizio + timedelta(seconds=riga_v[3])
    imp = ImpegnoOperatore(
        c.json()["visits"][0]["visit_id"] and uuid.UUID(c.json()["visits"][0]["visit_id"]),
        riga_v[1],
        date.fromisoformat(GIORNO),
        Visita(
            inizio,
            fine,
            int((inizio - riga_v[4]).total_seconds() // 60),
            int((riga_v[5] - fine).total_seconds() // 60),
        ),
        True,
    )
    nuovo_turno = {
        (riga_v[1], date.fromisoformat(GIORNO)): [
            Segmento(
                datetime(2030, 6, 3, 14, 0, tzinfo=UTC), datetime(2030, 6, 3, 16, 0, tzinfo=UTC), "lavoro"
            )
        ]
    }
    impatti = impatti_import(nuovo_turno, [imp])
    assert [(i.codice, i.confermato) for i in impatti] == [("fuori_turno", True)]
    assert amb.righe(az, "SELECT lifecycle_state FROM visit") == [
        ("confermata",)
    ]  # la conferma resta invariata


# --- W-LIF-001: bozza -> da_pianificare -> proposta -> conferma parziale; transizioni incoerenti rifiutate ----------


def test_lif_001_flusso_degli_stati_e_proposta_mai_trattata_come_conferma(
    amb: Amb, az: Azienda, app_dsn: str
) -> None:
    m = mondo(amb, az, giorni=("2030-06-03", "2030-06-10"))
    r = amb.client.post(
        amb.s(az, m.sede, "requests"),
        headers={**m.h, **chiave()},
        json={
            "patient_id": str(m.paz),
            "lines": [
                riga(
                    m.svc,
                    requested_date=None,
                    recurrence={"weekdays": [1], "start_date": "2030-06-03", "occurrence_count": 2},
                )
            ],
        },
    )
    assert r.status_code == 201 and amb.righe(az, "SELECT state FROM service_request") == [("bozza",)]
    amb.client.patch(
        amb.s(az, m.sede, "requests", r.json()["id"]),
        headers={**m.h, "If-Match": '"1"'},
        json={"state": "da_pianificare"},
    )
    assert amb.righe(az, "SELECT state FROM service_request") == [("da_pianificare",)]
    prop = cerca(amb, m, request_id=r.json()["id"]).json()["proposals"][0]
    # la proposta non e una conferma: nessuna visita, nessuna occupazione, stati invariati
    assert conta(amb, az, "visit", "operator_commitment", "vehicle_commitment") == [0, 0, 0]
    assert amb.righe(az, "SELECT state FROM service_request") == [("da_pianificare",)]
    uno = sorted(c["occurrence_id"] for c in prop["changes"])[:1]
    assert conferma(amb, m, prop, uno).status_code == 200
    assert amb.righe(az, "SELECT state FROM service_request") == [("parzialmente_pianificata",)]
    # transizioni incoerenti rifiutate dal database anche col ruolo applicativo
    with psycopg.connect(app_dsn) as c:
        for sql in (
            "UPDATE service_request SET state = 'pianificata'",
            "UPDATE service_request SET state = 'bozza'",
            "UPDATE occurrence SET planning_state = 'confermata'",
        ):
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            with pytest.raises(psycopg.errors.Error):
                c.execute(sql)
            c.rollback()
    assert amb.righe(az, "SELECT state FROM service_request") == [("parzialmente_pianificata",)]


# --- dati mancanti, permessi, ruoli ------------------------------------------------------------------------------


def test_dati_non_disponibili_senza_coordinate_di_sede_o_di_domicilio_mai_viaggio_a_zero(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az, coordinate=False)  # sede e domicilio senza coordinate
    _, occ = richiesta_pianificabile(amb, m)
    r = cerca(amb, m, occurrence_id=occ[0]["id"]).json()
    assert r["result_class"] == "DATA_UNAVAILABLE" and r["proposals"] == []
    assert "dati_non_disponibili" in r["diagnostic_codes"]


def test_permessi_operatore_403_deny_e_amministrativo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    _, ho = amb.utente(az, O, [az.s1])
    for metodo, url, corpo in (
        ("post", P(amb, m, "slot-searches"), {"occurrence_id": occ[0]["id"]}),
        ("get", P(amb, m, "slot-searches", uuid.uuid4()), None),
        ("get", P(amb, m, "proposals"), None),
        ("get", P(amb, m, "proposals", p["id"]), None),
        (
            "post",
            P(amb, m, "proposals", p["id"], "confirm"),
            {"selected_occurrence_ids": [occ[0]["id"]], "patient_verifications": []},
        ),
        ("get", amb.s(az, m.sede, "visits"), None),
        ("get", amb.s(az, m.sede, "visits", uuid.uuid4()), None),
    ):
        r = getattr(amb.client, metodo)(
            url,
            headers={**ho, **chiave(), **se(p["digest"])},
            **({"json": corpo} if corpo else {}),
            **({"params": {"from": GIORNO, "to": GIORNO}} if url.endswith("/visits") else {}),
        )
        assert r.status_code in (403, 404), (url, r.status_code)
        assert r.status_code == 403, (url, r.text)
    assert conta(amb, az, *SCRITTURE) == [0] * len(SCRITTURE)
    # A puo cercare e confermare (PER-023 S, PER-024 C); i deny per sede prevalgono
    a, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    assert cerca(amb, m, occurrence_id=occ[0]["id"]).status_code == 200
    amb.nega(az, a, m.d, "operativo.piano.confermare", az.s1)
    assert conferma(amb, m, p, h=ha).status_code == 403
    amb.nega(az, a, m.d, "operativo.slot.consultare", az.s1)
    assert (
        amb.client.post(
            P(amb, m, "slot-searches"), headers=ha, json={"occurrence_id": occ[0]["id"]}
        ).status_code
        == 403
    )
    assert amb.client.get(P(amb, m, "proposals"), headers=ha).status_code == 403
    assert conta(amb, az, *SCRITTURE) == [0] * len(SCRITTURE)
    assert conferma(amb, m, p).status_code == 200  # D senza deny: positivo


def test_letture_proposte_etag_digest_costo_non_esposto_e_continuazione(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    r = cerca(amb, m, occurrence_id=occ[0]["id"]).json()
    assert len(r["proposals"]) == 5 and r["next_cursor"] == 5
    seguito = amb.client.get(
        P(amb, m, "slot-searches", r["id"]), headers=m.h, params={"cursor": 5, "limit": 5}
    ).json()
    assert [p["rank"] for p in seguito["proposals"]] == [6, 7, 8, 9, 10]
    assert {p["id"] for p in seguito["proposals"]}.isdisjoint({p["id"] for p in r["proposals"]})
    g = amb.client.get(P(amb, m, "proposals", r["proposals"][0]["id"]), headers=m.h)
    assert (
        g.headers["ETag"] == f'"{r["proposals"][0]["digest"]}"'
        and "metric" not in g.text
        and "cost" not in g.text.lower()
    )
    elenco = amb.client.get(
        P(amb, m, "proposals"), headers=m.h, params={"occurrence_id": occ[0]["id"], "limit": 7}
    ).json()
    assert (
        len(elenco["items"]) == 7 and elenco["next_cursor"] is not None and "metric" not in json.dumps(elenco)
    )
    assert (
        amb.client.get(
            P(amb, m, "proposals"), headers=m.h, params={"occurrence_id": str(uuid.uuid4())}
        ).json()["items"]
        == []
    )
    # costo non esposto ma persistito per l'ordinamento: i primi slot costano meno o quanto i successivi
    costi = [x[0] for x in amb.righe(az, "SELECT metric_l FROM planning_proposal ORDER BY rank")]
    assert costi == sorted(costi)
    alt = cerca(amb, m, occurrence_id=occ[0]["id"], include_alternative_dates=True).json()[
        "alternative_dates"
    ]
    assert alt == []  # nessun turno nei giorni seguenti


def test_ricerca_corpo_non_valido_e_occorrenza_non_pianificabile(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    assert cerca(amb, m).status_code == 422
    assert cerca(amb, m, occurrence_id=occ[0]["id"], request_id=str(uuid.uuid4())).status_code == 422
    assert cerca(amb, m, occurrence_id=occ[0]["id"], site_id=str(az.s2)).status_code == 422
    assert cerca(amb, m, occurrence_id=str(uuid.uuid4())).status_code == 404
    assert conferma(amb, m, prima_proposta(amb, m, occ[0])).status_code == 200
    r = cerca(amb, m, occurrence_id=occ[0]["id"])
    assert r.status_code == 409 and r.json()["code"] == "occorrenza_non_pianificabile"


# --- visite: calendario, dettaglio, agenda dell'operatore (M) ------------------------------------------------------


def test_visite_calendario_finestra_31_giorni_dettaglio_e_agenda_operatore(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, posti=2, operatori=3)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    c = conferma(amb, m, p)
    vid = c.json()["visits"][0]["visit_id"]
    url = amb.s(az, m.sede, "visits")
    ok = amb.client.get(url, headers=m.h, params={"from": GIORNO, "to": "2030-07-03"})  # 31 giorni
    assert ok.status_code == 200 and [v["id"] for v in ok.json()["items"]] == [vid]
    assert (
        amb.client.get(url, headers=m.h, params={"from": GIORNO, "to": "2030-07-04"}).status_code == 422
    )  # 32 giorni
    assert (
        amb.client.get(url, headers=m.h, params={"from": "2030-06-04", "to": "2030-06-10"}).json()["items"]
        == []
    )
    assert (
        amb.client.get(url, headers=m.h, params={"from": GIORNO, "to": GIORNO, "limit": 101}).status_code
        == 422
    )
    assert amb.client.get(url, headers=m.h, params={"from": GIORNO}).status_code == 422
    riga_v = ok.json()["items"][0]
    assert riga_v["feasibility_state"] == "fattibile" and len(riga_v["operator_ids"]) == 2
    # agenda dell'operatore: solo l'assegnato nella revisione corrente
    assegnati = [a["operator_id"] for a in p["changes"][0]["assignments"]]
    fuori = [str(o) for o in m.ops if str(o) not in assegnati]
    ac, h_ass = amb.utente(az, O, [az.s1])
    collega_operatore(amb, az, ac, uuid.UUID(assegnati[0]))
    bc, h_non = amb.utente(az, O, [az.s1])
    collega_operatore(amb, az, bc, uuid.UUID(fuori[0]))
    mio = amb.client.get(f"/api/v1/me/visits/{vid}", headers=h_ass)
    assert mio.status_code == 200, mio.text
    mj = mio.json()
    assert mj["address"]["street"] == VIA and len(mj["team"]) == 2 and mj["execution_state"] == "da_eseguire"
    assert not (
        {"internal_notes", "notes", "patient_display", "first_name", "last_name", "buffer_s", "margin"}
        & set(mj)
    )
    assert (
        amb.client.get(f"/api/v1/me/visits/{vid}", headers=h_non).status_code == 404
    )  # collega non assegnato
    assert amb.client.get(f"/api/v1/me/visits/{uuid.uuid4()}", headers=h_ass).status_code == 404
    assert amb.client.get(f"/api/v1/me/visits/{vid}", headers=m.h).status_code == 403  # D non e un operatore
    amb.nega(az, ac, m.d, "operativo.agenda_visita.consultare", az.s1)
    assert amb.client.get(f"/api/v1/me/visits/{vid}", headers=h_ass).status_code == 404


# --- PATCH T/sites: coordinate e qualita (DEC-98 p.2) -------------------------------------------------------------


def test_patch_sede_coordinate_e_qualita(amb: Amb, az: Azienda) -> None:
    _d, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, az.s1)
    g = amb.client.get(amb.s(az, az.s1), headers=h)
    assert "coordinates" not in g.json()
    et = g.headers["ETag"]
    r = amb.client.patch(
        amb.s(az, az.s1),
        headers={**h, "If-Match": et},
        json={"coordinates": {"x": 11.5, "y": 43.25, "quality": "alta"}},
    )
    assert r.status_code == 200 and r.json()["coordinates"] == {"x": 11.5, "y": 43.25, "quality": "alta"}
    assert amb.client.get(amb.s(az, az.s1), headers=h).json()["coordinates"] == {
        "x": 11.5,
        "y": 43.25,
        "quality": "alta",
    }
    assert (
        amb.client.patch(amb.s(az, az.s1), headers={**h, "If-Match": et}, json={"name": "Nuova"}).status_code
        == 412
    )
    et2 = r.headers["ETag"]
    for corpo in (
        {"coordinates": {"x": 181, "y": 0, "quality": "alta"}},
        {"coordinates": {"x": 0, "y": -91, "quality": "alta"}},
        {"coordinates": {"x": 0, "y": 0, "quality": "perfetta"}},
        {"coordinates": {"x": 0, "y": 0}},
        {"coordinates": {"latitude": 1, "longitude": 1, "quality": "alta"}},
    ):
        assert (
            amb.client.patch(amb.s(az, az.s1), headers={**h, "If-Match": et2}, json=corpo).status_code == 422
        ), corpo
    # le altre modifiche non toccano le coordinate; null le toglie
    r2 = amb.client.patch(amb.s(az, az.s1), headers={**h, "If-Match": et2}, json={"name": "Nuova"})
    assert r2.status_code == 200 and r2.json()["coordinates"]["x"] == 11.5
    r3 = amb.client.patch(
        amb.s(az, az.s1), headers={**h, "If-Match": r2.headers["ETag"]}, json={"coordinates": None}
    )
    assert r3.status_code == 200 and "coordinates" not in r3.json()
    # Amministrativo senza delega: 403; sede di un'altra sede dell'azienda non e la corrente: 409/404
    _, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    assert (
        amb.client.patch(
            amb.s(az, az.s1),
            headers={**ha, "If-Match": r3.headers["ETag"]},
            json={"coordinates": {"x": 1, "y": 1, "quality": "alta"}},
        ).status_code
        == 403
    )


# --- INT-16: due aziende, due sedi ----------------------------------------------------------------------------------


def test_int_16_due_aziende_due_sedi_su_tutte_le_rotte_nuove(amb: Amb, az: Azienda) -> None:
    altra = azienda_nuova(amb.owner)
    a1 = mondo(amb, az)
    a2 = mondo(amb, az, sede=az.s2)
    b1 = mondo(amb, altra)
    _, occ_a1 = richiesta_pianificabile(amb, a1)
    p_a1 = prima_proposta(amb, a1, occ_a1[0])
    run_a1 = cerca(amb, a1, occurrence_id=occ_a1[0]["id"]).json()["id"]
    c = conferma(amb, a1, p_a1)
    assert c.status_code == 200
    vid = c.json()["visits"][0]["visit_id"]
    prima = conta(amb, az, *SCRITTURE)
    for chi in (a2, b1):  # stessa azienda altra sede, altra azienda
        az_, sede_, h = chi.az, chi.sede, chi.h
        u = partial(amb.s, az_, sede_)
        assert amb.client.get(u("planning", "proposals", p_a1["id"]), headers=h).status_code == 404
        assert amb.client.get(u("planning", "slot-searches", run_a1), headers=h).status_code == 404
        assert amb.client.get(u("visits", vid), headers=h).status_code == 404
        assert cerca(amb, chi, occurrence_id=occ_a1[0]["id"]).status_code == 404
        assert (
            amb.client.post(
                u("planning", "slot-searches"), headers=h, json={"request_id": str(uuid.uuid4())}
            ).status_code
            == 404
        )
        cf = amb.client.post(
            u("planning", "proposals", p_a1["id"], "confirm"),
            headers={**h, **chiave(), **se(p_a1["digest"])},
            json={
                "selected_occurrence_ids": [occ_a1[0]["id"]],
                "patient_verifications": [verifica(occ_a1[0]["id"])],
            },
        )
        assert cf.status_code == 404, cf.text
        assert amb.client.get(u("planning", "proposals"), headers=h).json()["items"] == []
        assert (
            amb.client.get(u("visits"), headers=h, params={"from": GIORNO, "to": GIORNO}).json()["items"]
            == []
        )
    assert conta(amb, az, *SCRITTURE) == prima
    # agenda dell'operatore (`/me/visits/{id}`): un operatore di un'altra sede o di un'altra azienda non vede la visita
    assegnato = uuid.UUID(p_a1["changes"][0]["assignments"][0]["operator_id"])
    for dove, chi_, sedi_ in ((az, a2, [az.s2]), (altra, b1, [altra.s1])):
        conto, h_op = amb.utente(dove, O, sedi_)
        collega_operatore(amb, dove, conto, chi_.ops[0])
        assert amb.client.get(f"/api/v1/me/visits/{vid}", headers=h_op).status_code == 404
    conto_ok, h_ok = amb.utente(az, O, [az.s1])  # controllo positivo: l'operatore assegnato la vede
    collega_operatore(amb, az, conto_ok, assegnato)
    assert amb.client.get(f"/api/v1/me/visits/{vid}", headers=h_ok).status_code == 200
    # il percorso dell'azienda sbagliata con il ticket dell'altra: negato in modo uniforme
    r = amb.client.get(amb.s(az, az.s1, "planning", "proposals"), headers=b1.h)
    assert r.status_code in (401, 403, 404)
    # controllo positivo: il proprietario le vede
    assert len(amb.client.get(P(amb, a1, "proposals"), headers=a1.h).json()["items"]) >= 1
    assert (
        len(
            amb.client.get(
                amb.s(az, az.s1, "visits"), headers=a1.h, params={"from": GIORNO, "to": GIORNO}
            ).json()["items"]
        )
        == 1
    )
    # PATCH coordinate della sede altrui: non e la sede attiva / non e dell'azienda
    g = amb.client.get(amb.s(az, az.s1), headers=a1.h)
    p = amb.client.patch(
        amb.s(altra, altra.s1), headers={**a1.h, "If-Match": g.headers["ETag"]}, json={"coordinates": None}
    )
    assert p.status_code in (401, 403, 404)


# --- L12: nessun dato personale in log, storico, audit, outbox, proposte ed errori ---------------------------------------


def test_l12_nessun_dato_personale_in_log_storico_audit_outbox_proposte_ed_errori(
    amb: Amb, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    risposte = [cerca(amb, m, occurrence_id=occ[0]["id"])]
    p = risposte[0].json()["proposals"][0]
    risposte += [
        conferma(amb, m, p, verifiche=[]),  # 422
        conferma(amb, m, p, digest="b" * 64),  # 412
        conferma(amb, m, {**p, "id": str(uuid.uuid4())}),  # 404
        amb.client.post(
            P(amb, m, "proposals", p["id"], "confirm"),
            headers={**m.h, **se(p["digest"])},
            json={"selected_occurrence_ids": [occ[0]["id"]], "patient_verifications": []},
        ),  # 428
    ]
    fermo_veicolo(amb.owner, az, m.veicolo, m.d)
    risposte.append(conferma(amb, m, p))  # 409 con violazioni
    assert [r.status_code for r in risposte] == [200, 422, 412, 404, 428, 409]
    for x in risposte[1:]:
        for s in SENTINELLE:
            assert s.lower() not in x.text.lower(), (s, x.text)
    # fine del fermo: con una nuova ricerca su altro giorno la conferma riesce e scrive tutto
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("ALTER TABLE vehicle_unavailability DISABLE TRIGGER USER")
        c.execute("DELETE FROM vehicle_unavailability")
        c.execute("ALTER TABLE vehicle_unavailability ENABLE TRIGGER USER")
    assert conferma(amb, m, p).status_code == 200
    for tabella in (
        "security_audit_event",
        "request_event",
        "operational_history_event",
        "optimization_run",
        "planning_proposal",
        "proposal_change",
        "proposal_change_assignment",
        "proposal_scope",
        "proposal_acceptance",
        "schedule_revision",
        "planning_scope_revision",
        "route_block",
        "route_stop",
        "route_leg",
        "visit",
        "visit_agreement_revision",
        "appointment_change_verification",
    ):
        tutto = json.dumps(amb.righe(az, f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
        for s in (*SENTINELLE, "Fittizi"):
            assert s.lower() not in tutto.lower(), (tabella, s)
    with psycopg.connect(amb.owner) as c:
        tutto = " ".join(str(x[0]) for x in c.execute("SELECT row_to_json(t)::text FROM tec_outbox t"))
        for s in SENTINELLE:
            assert s.lower() not in tutto.lower(), s
    fuori = capfd.readouterr()
    server = "\n".join(x.getMessage() for x in caplog.records if not x.name.startswith(("httpx", "httpcore")))
    tracce = (server + fuori.out + fuori.err).lower()
    assert "api.richiesta" in tracce and "planning" in tracce  # controllo positivo: il log di accesso c'e
    for s in SENTINELLE:
        assert s.lower() not in tracce, s
    # controllo positivo: i dati personali ci sono, nello snapshot del domicilio e nella risposta autorizzata
    assert VIA in json.dumps(amb.righe(az, "SELECT street FROM visit_address_snapshot"))


# --- Lettura delle visite: PER-028 e PER-021 -------------------------------------------------------------------------


def test_visite_deny_per_028_e_indirizzo_assente_senza_per_021(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    vid = conferma(amb, m, prima_proposta(amb, m, occ[0])).json()["visits"][0]["visit_id"]
    a, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    elenco, dettaglio = amb.s(az, m.sede, "visits"), amb.s(az, m.sede, "visits", vid)
    par = {"from": GIORNO, "to": GIORNO}
    assert amb.client.get(elenco, headers=ha, params=par).status_code == 200  # positivo prima dei deny
    pieno = amb.client.get(dettaglio, headers=ha)
    assert pieno.status_code == 200 and pieno.json()["address"]["street"] == VIA
    amb.nega(az, a, m.d, "operativo.paziente.anagrafica", az.s1)  # PER-021
    senza = amb.client.get(dettaglio, headers=ha)
    assert senza.status_code == 200 and not senza.json().get("address")
    assert VIA.lower() not in senza.text.lower()
    amb.nega(az, a, m.d, "operativo.calendario.consultare", az.s1)  # PER-028
    assert amb.client.get(elenco, headers=ha, params=par).status_code == 403
    assert amb.client.get(dettaglio, headers=ha).status_code == 403
    assert amb.client.get(dettaglio, headers=m.h).status_code == 200  # D senza deny: positivo


# --- Errori del database nella conferma: mai 500 ---------------------------------------------------------------------


class _Diag:
    def __init__(self, vincolo: str | None) -> None:
        self.constraint_name = vincolo


class _Orig(Exception):
    def __init__(self, sqlstate: str, vincolo: str | None = None, msg: str = "x") -> None:
        super().__init__(msg)
        self.sqlstate = sqlstate
        self.diag = _Diag(vincolo)


@pytest.mark.parametrize(
    ("eccezione", "stato", "codice"),
    [
        (
            ("integrity", _Orig("23505", "visit_una_confermata_key")),
            409,
            "occorrenza_gia_confermata",
        ),
        (("integrity", _Orig("23505", "proposal_acceptance_chiave_key")), 409, "chiave_riutilizzata"),
        (("integrity", _Orig("23505", "proposal_acceptance_proposta_key")), 409, "proposta_gia_confermata"),
        (
            (
                "integrity",
                _Orig(
                    "23514", None, "appointment_change_verification: istante dichiarato fuori dalla finestra"
                ),
            ),
            422,
            "verifica_paziente_fuori_finestra",
        ),
        (("operational", _Orig("08006")), 503, "servizio_non_disponibile"),
        (("operational", _Orig("55P03")), 409, "conflitto_concorrente"),
        (("integrity", _Orig("23P01", "altro")), 409, "conflitto_concorrente"),
    ],
)
def test_conferma_errori_del_database_simulati_mai_500(
    amb: Amb,
    az: Azienda,
    monkeypatch: pytest.MonkeyPatch,
    eccezione: tuple[str, _Orig],
    stato: int,
    codice: str,
) -> None:
    from sqlalchemy.exc import IntegrityError, OperationalError

    from hcm_backend import conferma as mod

    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    tipo, orig = eccezione

    async def rotto(*_a: Any, **_k: Any) -> Any:
        raise (IntegrityError if tipo == "integrity" else OperationalError)("INSERT", {}, orig)

    with monkeypatch.context() as mp:
        mp.setattr(mod.ServizioConferma, "_transazione", rotto)
        r = conferma(amb, m, p)
    assert r.status_code == stato and r.json()["code"] == codice, r.text
    assert conta(amb, az, *SCRITTURE) == [0] * len(SCRITTURE)
    assert conferma(amb, m, p).status_code == 200  # positivo: senza guasto la conferma passa


def test_conferma_conflitto_di_esclusione_operatore_o_mezzo_impegnato_altrove_409(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Il validatore non vede la sovrapposizione (simulato): la esclusione del database la ferma comunque."""
    from hcm_backend import validatore

    m = mondo(amb, az, operatori=2, giorni=FERIALI)
    pr = []
    for _ in range(2):
        _, occ = richiesta_pianificabile(amb, m)
        pr.append(prima_proposta(amb, m, occ[0]))
    assert conferma(amb, m, pr[0]).status_code == 200
    dopo = conta(amb, az, *SCRITTURE)
    monkeypatch.setattr(validatore, "verifica", lambda *_a, **_k: [])
    r = conferma(amb, m, pr[1])
    assert r.status_code == 409 and r.json()["code"] == "proposta_non_valida", r.text
    assert r.json()["violations"] and conta(amb, az, *SCRITTURE) == dopo


def test_retry_legittimo_riceve_la_replica_anche_se_la_finestra_nel_frattempo_e_scaduta(
    amb: Amb, az: Azienda
) -> None:
    import datetime as _dt
    import time

    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    p = prima_proposta(amb, m, occ[0])
    k = chiave()
    limite = (_dt.datetime.now(_dt.UTC) - timedelta(hours=71, minutes=59, seconds=58)).isoformat()
    ver = [verifica(occ[0]["id"], declared_at=limite)]
    primo = conferma(amb, m, p, key=k, verifiche=ver)
    assert primo.status_code == 200, primo.text
    time.sleep(3)  # ora l'istante dichiarato e oltre le 72 ore nel passato
    replica = conferma(amb, m, p, key=k, verifiche=ver)
    assert replica.status_code == 200 and replica.headers["Idempotent-Replayed"] == "true"
    # controllo negativo: con un'altra chiave la finestra si applica
    nuovo = conferma(amb, m, p, verifiche=ver)
    assert nuovo.status_code == 422 and nuovo.json()["code"] == "verifica_paziente_fuori_finestra"


def test_il_viaggio_fuori_dalla_finestra_usa_turno_e_impegni_veri(amb: Amb, az: Azienda) -> None:
    """Il blocco comincia prima della finestra del paziente: il turno la copre (slot trovato) e un fermo che finisce
    proprio all'inizio della finestra occupa il mezzo durante il viaggio (nessuno slot)."""
    m = mondo(amb, az)
    stretta = riga(m.svc, window={"start": "09:00", "end": "09:15", "mode": "inizio"})
    _, [occ] = richiesta_pianificabile(amb, m, stretta)
    r = cerca(amb, m, occurrence_id=occ["id"]).json()
    assert r["result_class"] == "FEASIBLE" and r["proposals"], r
    assert r["proposals"][0]["changes"][0]["planned_departure"] < occ["window_start"]
    fermo_veicolo(amb.owner, az, m.veicolo, m.d, f"{GIORNO} 08:00+02", f"{GIORNO} 09:00+02")
    r = cerca(amb, m, occurrence_id=occ["id"]).json()
    assert (r["result_class"], r["proposals"]) == ("SEARCH_EXHAUSTED_SUBDOMAIN", [])
    assert "veicolo_indisponibile" in r["diagnostic_codes"]
