"""Modifica assistita di una visita e assegnazione manuale via API (W-HUB-009, W-HUB-003, W-REQ-009, W-HUB-005, W-HUB-030;
CA-HUB-009-01, CA-HUB-003-01, CA-REQ-009-01, CA-HUB-005-01, CA-HUB-030-01, CA-VEH-004-01; TV-HUB-003/005/009/030, TV-REQ-009,
INT-03, INT-16, L12; DEC-105; DoR M06 §9.6). Sessioni reali, ruolo applicativo reale, RLS FORCE, orologio finto del server
(2030-01-07). Dati SINTETICI."""

# ruff: noqa: E501, S608 (righe lunghe nei test; nomi di tabella fissi)
from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate, modifiche, storico
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests import conservazione_ambiente as cons
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import inserisci_voce, svuota_cataloghi_di_prova
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, O, svuota_parametri_di_prova
from tests.pazienti_ambiente import SENTINELLE, svuota_pazienti_di_prova
from tests.pian_ambiente import (
    CASA_XY,
    GIORNO,
    cerca,
    chiave,
    collega_operatore,
    conferma,
    conta,
    mondo,
    richiesta_pianificabile,
    se,
    turno,
    verifica,
)
from tests.richieste_ambiente import svuota_richieste_di_prova
from tests.test_conflitti_api import aperti, blocca_mezzo, cambia_turno, leggi, rimedi, visita
from tests.veicoli_ambiente import svuota_veicoli_di_prova

pytestmark = pytest.mark.db
SCRITTURE = (
    "visit",
    "visit_agreement_revision",
    "visit_schedule_revision",
    "visit_role_assignment",
    "visit_address_snapshot",
    "appointment_change_verification",
    "schedule_revision",
    "route_block",
    "route_stop",
    "route_leg",
    "operator_commitment",
    "vehicle_commitment",
    "proposal_acceptance",
    "operational_history_event",
)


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


# --- Aiuti -----------------------------------------------------------------------------------------------------------


def chiedi(amb: Amb, m: SimpleNamespace, h: dict[str, str] | None = None, **corpo: Any) -> Any:
    return amb.client.post(amb.s(m.az, m.sede, "planning", "manual-previews"), headers=h or m.h, json=corpo)


def anteprima(amb: Amb, m: SimpleNamespace, **corpo: Any) -> dict[str, Any]:
    r = chiedi(amb, m, **corpo)
    assert r.status_code == 200, r.text
    return dict(r.json())


def applica(
    amb: Amb,
    m: SimpleNamespace,
    p: dict[str, Any],
    *,
    motivo: str | None = "esigenza_operativa",
    verificata: bool | dict[str, Any] = False,
    mezzi: list[dict[str, Any]] | None = None,
    key: dict[str, str] | None = None,
    digest: str | None = None,
    h: dict[str, str] | None = None,
) -> Any:
    v = verifica(p["occurrence_id"]) if verificata is True else (verificata or None)
    return amb.client.post(
        amb.s(m.az, m.sede, "planning", "manual-previews", p["id"], "confirm"),
        headers={**(h or m.h), **(key or chiave()), **se(digest or p["digest"])},
        json={"reason_code": motivo, "patient_verification": v, "approved_vehicle_changes": mezzi or []},
    )


def posti(cambio: dict[str, Any], *operatori: Any) -> list[dict[str, str]]:
    """Le assegnazioni del cambio con altri operatori, posto per posto."""
    return [{**a, "operator_id": str(o)} for a, o in zip(cambio["assignments"], operatori, strict=True)]


def altro_operatore(m: SimpleNamespace, v: SimpleNamespace) -> str:
    return next(str(o) for o in m.ops if str(o) not in v.ops)


def attivi(amb: Amb, m: SimpleNamespace) -> tuple[list[str], list[str]]:
    """(operatori, mezzi) con un'occupazione attiva."""
    return (
        sorted(
            str(r[0]) for r in amb.righe(m.az, "SELECT operator_id FROM operator_commitment WHERE active")
        ),
        sorted(str(r[0]) for r in amb.righe(m.az, "SELECT vehicle_id FROM vehicle_commitment WHERE active")),
    )


def sposta(iso: str, minuti: int) -> str:
    return (datetime.fromisoformat(iso) + timedelta(minutes=minuti)).isoformat()


def nuovo_domicilio(amb: Amb, m: SimpleNamespace, via: str, xy: tuple[float, float] | None) -> uuid.UUID:
    """Il paziente cambia casa: chiude l'indirizzo corrente e ne apre un altro (come fa l'anagrafica)."""
    x, y = xy if xy else (None, None)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        c.execute(
            "UPDATE patient_address SET superseded_at = clock_timestamp() WHERE patient_id = %s AND superseded_at IS NULL",
            (m.paz,),
        )
        r: Any = c.execute(
            "INSERT INTO patient_address (tenant_id, patient_id, street, civic, city, coordinates, geocode_quality, created_by) "
            "VALUES (%s, %s, %s, '9', 'Cittanuova', CASE WHEN %s::float8 IS NULL THEN NULL ELSE point(%s::float8, %s::float8) END, "
            "CASE WHEN %s::float8 IS NULL THEN NULL ELSE 'alta' END, %s) RETURNING id",
            (m.az.id, m.paz, via, x, x, y, x, m.d),
        ).fetchone()
    return uuid.UUID(str(r[0]))


# --- W-HUB-009: operatore compatibile o no --------------------------------------------------------------------------


def test_motivi_uguali_nel_contratto_e_nella_migrazione() -> None:
    from importlib import import_module

    m0050 = import_module("hcm_backend.migrations.versions.0050_modifiche_assistite")
    assert modifiche.MOTIVI == m0050.MOTIVI


def test_hub_009_operatore_non_qualificato_negato_e_compatibile_confermato(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    senza = inserisci_operatore(amb.owner, az.id, m.sede, "OPSENZA")  # turno ma nessuna qualifica
    turno(amb.owner, az, m.sede, senza, m.d)
    prima, foto = leggi(amb, m, v), conta(amb, az, *SCRITTURE)
    proposte = conta(amb, az, "planning_proposal")
    p = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, senza))
    assert p["feasible"] is False and "qualifica_mancante" in p["violations"]
    assert (p["id"], p["digest"], p["expires_at"]) == (
        None,
        None,
        None,
    )  # nulla da confermare: nessuna deroga
    altra = altro_operatore(m, v)
    assert altra in [a["change"]["assignments"][0]["operator_id"] for a in p["alternatives"]]
    assert p["alternatives"] and len(p["alternatives"]) <= 3
    assert str(senza) not in p["compatible_operators"][0]["operator_ids"]
    assert conta(amb, az, "planning_proposal") == proposte  # e nulla di salvato

    ok = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altra))
    assert ok["feasible"] is True and ok["changed_fields"] == ["operators"]
    assert ok["patient_verification_required"] is False
    assert ok["current"]["assignments"][0]["operator_id"] == v.ops[0]
    assert ok["proposed"]["assignments"][0]["operator_id"] == altra
    assert conta(amb, az, *SCRITTURE) == foto  # l'anteprima non applica nulla
    assert leggi(amb, m, v) == prima

    r = applica(amb, m, ok)
    assert r.status_code == 200, r.text
    d = leggi(amb, m, v)
    assert [a["operator_id"] for a in d["assignments"]] == [altra]
    assert (d["agreed_start"], d["duration_s"], d["address"]) == (
        prima["agreed_start"],
        prima["duration_s"],
        prima["address"],
    )
    assert [(x["state"], x["cause"], x["reason_code"]) for x in d["revisions"]] == [
        ("superata", "conferma", None),
        ("corrente", "modifica", "esigenza_operativa"),
    ]
    assert attivi(amb, m) == ([altra], [str(m.veicolo)])  # la risorsa lasciata e libera, la nuova occupata
    # stesso accordo: nessuna nuova verifica, nessun nuovo snapshot
    assert conta(amb, az, "visit_agreement_revision", "visit_address_snapshot") == [1, 1]
    [(prima_dopo, motivo)] = amb.righe(
        az,
        "SELECT before_after_minimal, reason_code FROM operational_history_event WHERE event_type = 'visita.operatori_cambiati'",
    )
    assert motivo == "esigenza_operativa"
    assert prima_dopo == {
        "before": {"conducente": v.ops[0], "operatore_1": v.ops[0]},
        "after": {"conducente": altra, "operatore_1": altra},
    }
    assert [r[0] for r in amb.righe(az, "SELECT tipo FROM tec_outbox ORDER BY id")].count(
        "visita_modificata"
    ) == 1


def test_hub_009_nessun_campo_di_deroga_e_corpi_non_validi(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    base = {"visit_id": v.id}
    for corpo in (
        {},
        {"visit_id": v.id, "occurrence_id": v.occ},
        {**base, "override": True},
        {**base, "force": True},
        {**base, "duration_s": 0},
        {**base, "duration_s": 86401},
        {**base, "start": "2030-06-03T10:00:00"},  # senza fuso
        {**base, "assignments": []},
        {**base, "assignments": [{**v.cambio["assignments"][0], "member_role": "passeggero"}]},
        {**base, "assignments": v.cambio["assignments"] * 2},
        {**base, "assignments": [{**v.cambio["assignments"][0], "occurrence_role_slot_id": str(uuid.uuid4())}]},
        {"occurrence_id": v.occ},
        {"occurrence_id": v.occ, "start": v.cambio["proposed_start"], "vehicle_id": v.veicolo,
         "assignments": v.cambio["assignments"], "duration_s": 1800},
    ):  # fmt: skip
        r = chiedi(amb, m, **corpo)
        assert r.status_code == 422, (corpo, r.text)
    # occorrenza gia confermata: si modifica la visita, non si riassegna l'occorrenza
    r = chiedi(
        amb, m, occurrence_id=v.occ, start=v.cambio["proposed_start"], vehicle_id=v.veicolo,
        assignments=v.cambio["assignments"],
    )  # fmt: skip
    assert r.status_code == 409 and r.json()["code"] == "occorrenza_non_pianificabile", r.text


# --- W-HUB-005: nessuna modifica massiva -----------------------------------------------------------------------------


def test_hub_005_nessun_comando_massivo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    for corpo in (
        {"visit_ids": [v.id]},
        {"visit_id": [v.id, v.id]},
        {"visit_id": v.id, "visits": [v.id]},
        [{"visit_id": v.id}, {"visit_id": v.id}],
    ):
        r = amb.client.post(amb.s(az, m.sede, "planning", "manual-previews"), headers=m.h, json=corpo)
        assert r.status_code == 422, (corpo, r.text)
    spec = amb.client.app.openapi()  # type: ignore[attr-defined]
    ingressi = spec["components"]["schemas"]["ManAnteprimaIn"]["properties"]
    assert all("array" not in json.dumps(ingressi[k]) for k in ("visit_id", "occurrence_id"))
    rotte = [p for p in spec["paths"] if any(x in p for x in ("bulk", "batch", "massiv"))]
    assert rotte == []


# --- W-HUB-003: prima gli impatti, poi la conferma -------------------------------------------------------------------


def test_hub_003_mezzo_occupato_dopo_l_anteprima_rifiuta_senza_scritture(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2)
    v = visita(amb, m)
    [(altro,)] = amb.righe(az, "SELECT id FROM vehicle WHERE id <> %s", v.veicolo)
    p = anteprima(amb, m, visit_id=v.id, vehicle_id=str(altro))
    assert p["feasible"] and p["changed_fields"] == ["vehicle"]
    assert blocca_mezzo(amb, m, str(altro)).status_code == 201
    foto = conta(amb, az, *SCRITTURE)
    r = applica(amb, m, p)
    assert r.status_code == 409 and r.json()["code"] == "proposta_non_valida", r.text
    assert [x["codice"] if "codice" in x else x["code"] for x in r.json()["violations"]] == [
        "veicolo_indisponibile"
    ]
    assert conta(amb, az, *SCRITTURE) == foto and attivi(amb, m) == ([v.ops[0]], [v.veicolo])


def test_hub_003_inizio_cambiato_serve_la_verifica_e_nasce_un_nuovo_accordo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    d0 = leggi(amb, m, v)
    nuovo = sposta(v.cambio["proposed_start"], 30)
    p = anteprima(amb, m, visit_id=v.id, start=nuovo)
    assert p["feasible"] and p["changed_fields"] == ["start"] and p["patient_verification_required"]
    foto = conta(amb, az, *SCRITTURE)
    n = applica(amb, m, p)
    assert (n.status_code, n.json()["code"]) == (422, "verifica_paziente_mancante"), n.text
    n = applica(amb, m, p, motivo=None, verificata=True)
    assert (n.status_code, n.json()["code"]) == (422, "motivo_mancante"), n.text
    rifiutata = applica(amb, m, p, verificata=verifica(v.occ, outcome="rifiutato"))
    assert rifiutata.status_code == 422, rifiutata.text
    vecchia = applica(
        amb, m, p, verificata=verifica(v.occ, declared_at=(datetime.now(UTC) - timedelta(days=5)).isoformat())
    )
    assert vecchia.status_code == 422, vecchia.text
    assert applica(amb, m, p, verificata=verifica(uuid.uuid4())).status_code == 422
    # la telefonata dell'accordo di prima non vale per il nuovo orario
    [(precedente,)] = amb.righe(az, "SELECT declared_at FROM appointment_change_verification")
    stessa = applica(amb, m, p, verificata=verifica(v.occ, declared_at=precedente.isoformat()))
    assert stessa.status_code == 422 and "verifica_paziente_fuori_finestra" in stessa.text, stessa.text
    assert conta(amb, az, *SCRITTURE) == foto
    r = applica(amb, m, p, motivo="richiesta_paziente", verificata=True)
    assert r.status_code == 200, r.text
    d = leggi(amb, m, v)
    assert datetime.fromisoformat(d["agreed_start"]) == datetime.fromisoformat(nuovo)
    assert d["address"] == d0["address"]  # stesso domicilio, copiato
    accordi = amb.righe(
        az,
        "SELECT revision_no, agreed_start, patient_verification_id FROM visit_agreement_revision ORDER BY revision_no",
    )
    assert [a[0] for a in accordi] == [1, 2] and accordi[0][2] != accordi[1][2]
    assert accordi[0][1] == datetime.fromisoformat(d0["agreed_start"])  # l'accordo vecchio resta com'era
    assert conta(amb, az, "operator_commitment", "vehicle_commitment") == [2, 2]
    assert attivi(amb, m) == ([v.ops[0]], [v.veicolo])
    # verifica col paziente quando l'accordo NON cambia: rifiutata, non registrata a vuoto
    q = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altro_operatore(m, v)))
    assert applica(amb, m, q, verificata=True).status_code == 422


def test_hub_003_occorrenza_da_pianificare_assegnata_a_mano(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    _, occ = richiesta_pianificabile(amb, m)
    o = occ[0]["id"]
    c = cerca(amb, m, occurrence_id=o).json()["proposals"][0]["changes"][0]
    corpo = {
        "occurrence_id": o,
        "start": sposta(c["proposed_start"], 60),
        "vehicle_id": c["vehicle_id"],
        "assignments": posti(c, m.ops[1]),
    }
    p = anteprima(amb, m, **corpo)
    assert p["feasible"] and p["visit_id"] is None and p["current"] is None
    assert p["patient_verification_required"] is True
    # la rotta delle proposte automatiche non la vede e non la conferma (salterebbe i controlli manuali)
    assert amb.client.get(amb.s(az, m.sede, "planning", "proposals", p["id"]), headers=m.h).status_code == 404
    elenco = amb.client.get(amb.s(az, m.sede, "planning", "proposals"), headers=m.h).json()["items"]
    assert p["id"] not in [x["id"] for x in elenco]
    assert conferma(amb, m, {"id": p["id"], "digest": p["digest"], "changes": []}, [o]).status_code == 404
    assert applica(amb, m, p, verificata=True).status_code == 422  # un motivo di modifica qui non esiste
    assert applica(amb, m, p, motivo=None).status_code == 422  # serve la verifica
    k = chiave()
    v = verifica(o)
    r = applica(amb, m, p, motivo=None, verificata=v, key=k)
    assert r.status_code == 200, r.text
    d = amb.client.get(amb.s(az, m.sede, "visits", r.json()["visit_id"]), headers=m.h).json()
    assert [a["operator_id"] for a in d["assignments"]] == [str(m.ops[1])]
    assert datetime.fromisoformat(d["agreed_start"]) == datetime.fromisoformat(corpo["start"])
    replica = applica(amb, m, p, motivo=None, verificata=v, key=k)
    assert replica.headers["Idempotent-Replayed"] == "true" and replica.json() == r.json()
    # e viceversa: una proposta automatica non passa dalla conferma manuale
    _, altre = richiesta_pianificabile(amb, m)
    auto = cerca(amb, m, occurrence_id=altre[0]["id"]).json()["proposals"][0]
    n = applica(amb, m, {**auto, "occurrence_id": altre[0]["id"]}, motivo=None, verificata=True)
    assert n.status_code == 404, n.text


def test_operatore_sospeso_e_una_violazione_anche_alla_conferma(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=3)
    v = visita(amb, m)
    altra = altro_operatore(m, v)
    conto, _ = amb.utente(az, O, [m.sede])
    collega_operatore(amb, az, conto, uuid.UUID(altra))
    p = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altra))
    assert p["feasible"]
    [(ver,)] = amb.righe(az, "SELECT version FROM account WHERE id = %s", conto)
    s = amb.client.post(
        amb.t(az, "accounts", conto, "suspend"),
        headers={**m.h, "If-Match": f'"{ver}"'},
        json={"reason_code": "sicurezza"},
    )
    assert s.status_code == 200, s.text
    r = applica(amb, m, p)
    assert r.status_code == 409 and "account_sospeso" in r.text, r.text
    dopo = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altra))
    assert dopo["violations"] == ["account_sospeso"] and dopo["id"] is None
    assert altra not in dopo["compatible_operators"][0]["operator_ids"]
    assert attivi(amb, m)[0] == [v.ops[0]]


def test_operatore_trasferito_altrove_e_una_violazione(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    altra = altro_operatore(m, v)
    p = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altra))
    r = amb.client.post(
        amb.s(az, m.sede, "operators", altra, "site-assignments"),
        headers=m.h,
        json={
            "destination_site_id": str(az.s2),
            "starts_at": f"{GIORNO}T00:00:00+02:00",
            "ends_at": f"{GIORNO}T23:59:00+02:00",
        },
    )
    assert r.status_code == 201, r.text
    n = applica(amb, m, p)
    assert n.status_code == 409 and n.json()["code"] == "proposta_non_valida", n.text
    dopo = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altra))
    assert dopo["feasible"] is False and "trasferimento_dopo_conferma" in dopo["violations"]


def test_modifica_e_fermo_del_mezzo_concorrenti_mai_fattibile_col_mezzo_fermo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2)
    v = visita(amb, m)
    [(altro,)] = amb.righe(az, "SELECT id FROM vehicle WHERE id <> %s", v.veicolo)
    p = anteprima(amb, m, visit_id=v.id, vehicle_id=str(altro))
    with ThreadPoolExecutor(2) as ex:
        a, b = ex.submit(applica, amb, m, p), ex.submit(blocca_mezzo, amb, m, str(altro))
        r, f = a.result(), b.result()
    assert f.status_code == 201 and r.status_code in (200, 409), (r.text, f.text)
    d = leggi(amb, m, v)
    if r.status_code == 200:  # prima la modifica: il fermo la segnala
        assert d["feasibility_state"] == "non_fattibile" and d["open_conflicts"] == 1
    else:
        assert d["feasibility_state"] == "fattibile" and attivi(amb, m)[1] == [v.veicolo]


def test_per_024_negato_con_per_023_concesso(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    a, h = amb.utente(az, A, [m.sede])
    amb.sede(h, m.sede)
    amb.nega(az, a, m.d, modifiche.CH_CONFERMA, sede=m.sede)
    p = chiedi(amb, m, h, visit_id=v.id, assignments=posti(v.cambio, altro_operatore(m, v)))
    assert p.status_code == 200, p.text
    assert applica(amb, m, p.json(), h=h).status_code == 403
    assert applica(amb, m, p.json()).status_code == 200


# --- W-REQ-009: durata ------------------------------------------------------------------------------------------------


def test_req_009_durata_piu_lunga_prima_gli_impatti_poi_la_conferma(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    # il turno dell'operatore finisce poco dopo: la durata nuova non ci sta
    fine = datetime.fromisoformat(v.cambio["planned_return"]) + timedelta(hours=2, minutes=5)
    assert (
        cambia_turno(
            amb, m, v.ops[0], ("08:00", (fine.astimezone(UTC) + timedelta(hours=2)).strftime("%H:%M"))
        ).status_code
        == 200
    )
    prima = leggi(amb, m, v)
    # la prestazione finirebbe 2 minuti prima della fine del turno: e il rientro in sede che non ci sta
    durata = int((fine - datetime.fromisoformat(v.cambio["proposed_start"])).total_seconds()) - 120
    lunga = anteprima(amb, m, visit_id=v.id, duration_s=durata)
    assert lunga["feasible"] is False and lunga["violations"] == ["rientro_oltre_turno"]
    assert lunga["proposed"]["duration_s"] == durata and lunga["id"] is None
    assert leggi(amb, m, v) == prima
    p = anteprima(amb, m, visit_id=v.id, duration_s=2700)
    assert p["feasible"] and p["changed_fields"] == ["duration"] and p["patient_verification_required"]
    assert datetime.fromisoformat(p["proposed"]["planned_return"]) == datetime.fromisoformat(
        v.cambio["planned_return"]
    ) + timedelta(minutes=15)
    r = applica(amb, m, p, motivo="richiesta_paziente", verificata=True)
    assert r.status_code == 200, r.text
    d = leggi(amb, m, v)
    assert d["duration_s"] == 2700 and d["feasibility_state"] == "fattibile"
    # CA-HUB-012-01: lo storico dice la durata di prima, quella nuova e il motivo
    [(prima_dopo, motivo)] = amb.righe(
        az,
        "SELECT before_after_minimal, reason_code FROM operational_history_event WHERE event_type = 'visita.modificata'",
    )
    assert motivo == "richiesta_paziente"
    assert (prima_dopo["before"]["durata_s"], prima_dopo["after"]["durata_s"]) == ("1800", "2700")
    [(occupata,)] = amb.righe(az, "SELECT upper(occupied_range) FROM vehicle_commitment WHERE active")
    assert occupata == datetime.fromisoformat(p["proposed"]["planned_return"])
    # la durata autorizzata della richiesta non cambia: e l'accordo di QUESTA visita
    assert amb.righe(az, "SELECT authorized_duration_s FROM request_line") == [(1800,)]


# --- W-HUB-030: domicilio --------------------------------------------------------------------------------------------


def test_hub_030_domicilio_cambiato_visita_invariata_poi_aggiornata_una_alla_volta(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    d0 = leggi(amb, m, v)
    assert d0["address_changed"] is False
    nulla = anteprima(amb, m, visit_id=v.id, use_current_address=True)  # stesso domicilio: nulla da cambiare
    assert nulla["changed_fields"] == [] and nulla["id"] is None and nulla["feasible"]
    vecchio = nuovo_domicilio(amb, m, "Via Nuova Inventata", (CASA_XY[0] + 0.05, CASA_XY[1]))
    d = leggi(amb, m, v)
    assert d["address_changed"] is True
    [vo] = [
        o["visit"]
        for o in amb.client.get(
            amb.s(az, m.sede, "requests", d["request_id"], "occurrences"), headers=m.h
        ).json()["items"]
    ]
    assert vo["address_changed"] is True and vo["visit_id"] == v.id
    assert anteprima(amb, m, visit_id=v.id)["address_changed"] is True
    assert {**d, "address_changed": False} == d0  # visita, accordo e indirizzo restano quelli confermati
    # una modifica che non chiede il domicilio nuovo parte dall'accordo
    fermo = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altro_operatore(m, v)))
    assert fermo["changed_fields"] == ["operators"]
    p = anteprima(amb, m, visit_id=v.id, use_current_address=True)
    assert p["changed_fields"] == ["address"] and p["patient_verification_required"] and p["feasible"]
    assert p["proposed"]["planned_departure"] < p["current"]["planned_departure"]  # viaggio piu lungo
    # il domicilio cambia ancora fra anteprima e conferma: l'anteprima e superata
    nuovo_domicilio(amb, m, "Via Ancora Diversa", (CASA_XY[0] + 0.04, CASA_XY[1]))
    r = applica(amb, m, p, verificata=True)
    assert (r.status_code, r.json()["code"]) == (409, "proposta_superata"), r.text
    p = anteprima(amb, m, visit_id=v.id, use_current_address=True)
    r = applica(amb, m, p, motivo="correzione_dati", verificata=True)
    assert r.status_code == 200, r.text
    d = leggi(amb, m, v)
    assert d["address_changed"] is False and "Via Ancora Diversa" in json.dumps(d["address"])
    vie = [
        x[0]
        for x in amb.righe(
            az,
            "SELECT n.street FROM visit_address_snapshot n JOIN visit_agreement_revision g ON g.address_snapshot_id = n.id ORDER BY g.revision_no",
        )
    ]
    assert len(vie) == 2 and vie[1] == "Via Ancora Diversa" and vie[0] != vie[1]  # lo storico resta
    assert vecchio


def test_hub_030_domicilio_mancante_non_si_usa_quello_vecchio(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE patient_address SET superseded_at = clock_timestamp() WHERE superseded_at IS NULL")
    p = anteprima(amb, m, visit_id=v.id, use_current_address=True)
    assert (p["violations"], p["proposed"], p["id"]) == (["dati_non_disponibili"], None, None)


def test_storico_di_una_modifica_completa_entro_i_limiti(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, posti=3, operatori=6, veicoli=2)
    v = visita(amb, m)
    nuovo_domicilio(amb, m, "Via Nuova Inventata", (CASA_XY[0] + 0.02, CASA_XY[1]))
    [(altro,)] = amb.righe(az, "SELECT id FROM vehicle WHERE id <> %s", v.veicolo)
    entrano = [o for o in m.ops if str(o) not in v.ops]
    p = anteprima(
        amb, m, visit_id=v.id, start=sposta(v.cambio["proposed_start"], 30), duration_s=2700,
        vehicle_id=str(altro), assignments=posti(v.cambio, *entrano), use_current_address=True,
    )  # fmt: skip
    assert p["changed_fields"] == ["start", "duration", "vehicle", "operators", "address"], p
    r = applica(amb, m, p, motivo="indisponibilita_risorsa", verificata=True)
    assert r.status_code == 200, r.text


def test_hub_030_domicilio_nuovo_senza_coordinate_nessuna_uscita_inventata(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    nuovo_domicilio(amb, m, "Via Senza Punto", None)
    p = anteprima(amb, m, visit_id=v.id, use_current_address=True)
    assert (p["feasible"], p["violations"], p["proposed"]) == (False, ["dati_non_disponibili"], None)
    assert p["changed_fields"] == ["address"] and p["id"] is None


# --- W-VEH-004 e W-VEH-006: cambio di mezzo nel turno, attrezzature ---------------------------------------------------


def test_veh_004_cambio_di_mezzo_nel_turno_solo_con_approvazione(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=1)
    v1 = visita(amb, m)
    _, occ = richiesta_pianificabile(amb, m)
    c = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]["changes"][0]
    assert c["assignments"][0]["operator_id"] == v1.ops[0]
    altro = next(str(r[0]) for r in amb.righe(az, "SELECT id FROM vehicle") if str(r[0]) != v1.veicolo)
    corpo = {
        "occurrence_id": occ[0]["id"],
        "start": sposta(v1.cambio["proposed_start"], 120),  # un'uscita sua, dopo il rientro della prima
        "vehicle_id": altro,
        "assignments": c["assignments"],
    }
    p = anteprima(amb, m, **corpo)
    assert p["feasible"], p
    [k] = p["vehicle_changes"]
    assert (k["operator_id"], k["other_vehicle_id"]) == (v1.ops[0], v1.veicolo)
    foto = conta(amb, az, *SCRITTURE)
    n = applica(amb, m, p, motivo=None, verificata=True)
    assert (n.status_code, n.json()["code"]) == (409, "cambio_mezzo_da_approvare"), n.text
    assert conta(amb, az, *SCRITTURE) == foto
    # approvato un cambio diverso da quello che il server vede adesso: non vale come si in bianco
    sbagliato = [{"operator_id": k["operator_id"], "other_vehicle_id": altro}]
    n = applica(amb, m, p, motivo=None, verificata=True, mezzi=sbagliato)
    assert (n.status_code, n.json()["code"]) == (409, "cambio_mezzo_da_approvare"), n.text
    assert conta(amb, az, *SCRITTURE) == foto
    visto = [{"operator_id": k["operator_id"], "other_vehicle_id": k["other_vehicle_id"]}]
    r = applica(amb, m, p, motivo=None, verificata=True, mezzi=visto)
    assert r.status_code == 200, r.text
    # chi ha approvato cosa resta nello storico
    [(attore, dati)] = amb.righe(
        az,
        "SELECT actor_account_id, before_after_minimal FROM operational_history_event WHERE event_type = 'visita.cambio_mezzo_approvato'",
    )
    assert attore == m.d and dati == {
        "before": {"operatore": v1.ops[0], "veicolo": v1.veicolo},
        "after": {"veicolo": altro},
    }
    # tornare allo stesso mezzo: nessun cambio da approvare
    q = anteprima(amb, m, visit_id=r.json()["visit_id"], vehicle_id=v1.veicolo)
    assert q["feasible"] and q["vehicle_changes"] == []
    assert applica(amb, m, q).status_code == 200


def test_veh_004_la_conferma_di_una_proposta_automatica_non_aggira_l_approvazione(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az, veicoli=2, operatori=1)
    [primo, secondo] = [str(r[0]) for r in amb.righe(az, "SELECT id FROM vehicle ORDER BY code")]
    v = visita(amb, m)
    assert v.veicolo == primo
    p = anteprima(amb, m, visit_id=v.id, vehicle_id=secondo)
    assert applica(amb, m, p).status_code == 200
    # vicino alla prima visita la ricerca allunga il suo giro, con il mezzo di quel giro; a un'altra ora propone il primo
    # mezzo libero, che per quell'operatore sarebbe un cambio nel turno
    _, occ = richiesta_pianificabile(amb, m)
    r = cerca(amb, m, occurrence_id=occ[0]["id"]).json()
    proposte = amb.client.get(
        amb.s(az, m.sede, "planning", "slot-searches", r["id"]), headers=m.h, params={"limit": 50}
    ).json()["proposals"]
    assert proposte[0]["changes"][0]["vehicle_id"] == secondo and proposte[0]["changes"][0]["other_stops"]
    auto = next(p for p in proposte if not p["changes"][0]["other_stops"])
    assert auto["changes"][0]["vehicle_id"] == primo
    foto = conta(amb, az, *SCRITTURE)
    n = conferma(amb, m, auto)
    assert (n.status_code, n.json()["code"]) == (409, "cambio_mezzo_da_approvare"), n.text
    assert conta(amb, az, *SCRITTURE) == foto


def test_veh_004_modificando_una_visita_la_sua_vecchia_uscita_non_conta(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=2, operatori=1)
    v = visita(amb, m)
    altro = next(str(r[0]) for r in amb.righe(az, "SELECT id FROM vehicle") if str(r[0]) != v.veicolo)
    p = anteprima(amb, m, visit_id=v.id, vehicle_id=altro)
    assert p["feasible"] and p["vehicle_changes"] == []
    assert applica(amb, m, p).status_code == 200


def test_veh_006_attrezzatura_mancante_segnalata_e_mai_bloccante(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    tipo = inserisci_voce(amb.owner, az.id, "equipment_type", "ATT1")
    v = visita(amb, m)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO occurrence_equipment_requirement (tenant_id, occurrence_id, equipment_type_id, origin) VALUES (%s, %s, %s, 'catalogo')",
            (az.id, v.occ, tipo),
        )
    p = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altro_operatore(m, v)))
    assert p["missing_equipment"] == [str(tipo)] and p["feasible"] and p["violations"] == []
    assert applica(amb, m, p).status_code == 200


# --- Rimedi dell'ondata 4 applicati ----------------------------------------------------------------------------------


def test_rimedio_applicato_chiude_il_conflitto(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=3)
    v = visita(amb, m)
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201
    [c] = aperti(amb, m)
    rim = rimedi(amb, m, c)["remedies"][0]["change"]
    p = anteprima(
        amb, m, visit_id=v.id, start=rim["proposed_start"], vehicle_id=rim["vehicle_id"],
        assignments=rim["assignments"],
    )  # fmt: skip
    assert p["feasible"] and p["changed_fields"] == ["vehicle"] and not p["patient_verification_required"]
    r = applica(amb, m, p, motivo="indisponibilita_risorsa")
    assert r.status_code == 200, r.text
    assert aperti(amb, m) == []
    [chiuso] = aperti(amb, m, state="risolto")
    assert (chiuso["id"], chiuso["resolution_code"]) == (c["id"], "rivalutazione")
    d = leggi(amb, m, v)
    assert (d["feasibility_state"], d["open_conflicts"]) == ("fattibile", 0)
    assert attivi(amb, m)[1] == [rim["vehicle_id"]]


def test_solo_viaggio_ricalcolato_dopo_un_cambio_di_parametri(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    assert anteprima(amb, m, visit_id=v.id)["changed_fields"] == []
    p = amb.client.put(
        amb.s(az, m.sede, "parameters", "vehicle_preparation_minutes"),
        headers={**m.h, "If-Match": '"0"'},
        json={"value": 10, "confirm_outside_recommended": True},
    )
    assert p.status_code == 200, p.text
    x = anteprima(amb, m, visit_id=v.id)
    if not x["feasible"]:  # la partenza anticipata esce dal turno: si sposta l'inizio
        pytest.fail(f"scenario non valido: {x['violations']}")
    assert x["changed_fields"] == ["travel"] and not x["patient_verification_required"]
    assert applica(amb, m, x).status_code == 200
    assert leggi(amb, m, v)["feasibility_state"] == "fattibile"


# --- Versioni, idempotenza, concorrenza --------------------------------------------------------------------------------


def test_base_superata_digest_scadenza_e_replica(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=3, operatori=3)
    v = visita(amb, m)
    altri = [str(r[0]) for r in amb.righe(az, "SELECT id FROM vehicle") if str(r[0]) != v.veicolo]
    a = anteprima(amb, m, visit_id=v.id, vehicle_id=altri[0])
    b = anteprima(amb, m, visit_id=v.id, vehicle_id=altri[1])
    assert applica(amb, m, a, digest="b" * 64).status_code == 412
    senza_chiave = amb.client.post(
        amb.s(az, m.sede, "planning", "manual-previews", a["id"], "confirm"),
        headers={**m.h, **se(a["digest"])},
        json={"reason_code": "altro"},
    )
    assert senza_chiave.status_code == 428
    k = chiave()
    r = applica(amb, m, a, key=k)
    assert r.status_code == 200, r.text
    foto = conta(amb, az, *SCRITTURE)
    replica = applica(amb, m, a, key=k)
    assert replica.status_code == 200 and replica.json() == r.json()
    assert replica.headers["Idempotent-Replayed"] == "true"
    altro_corpo = applica(amb, m, a, key=k, motivo="altro")
    assert (altro_corpo.status_code, altro_corpo.json()["code"]) == (409, "chiave_riutilizzata")
    due = applica(amb, m, a)
    assert (due.status_code, due.json()["code"]) == (409, "proposta_gia_confermata")
    superata = applica(amb, m, b)  # partiva dalla revisione di prima
    assert (superata.status_code, superata.json()["code"]) == (409, "proposta_superata")
    assert conta(amb, az, *SCRITTURE) == foto
    c = anteprima(amb, m, visit_id=v.id, vehicle_id=altri[1])
    amb.banco.orologio.ora += timedelta(minutes=16)
    _, h = amb.utente(az, A, [m.sede])  # la sessione di prima e scaduta anche lei
    amb.sede(h, m.sede)
    tardi = applica(amb, m, c, h=h)
    assert (tardi.status_code, tardi.json()["code"]) == (409, "proposta_superata")
    assert attivi(amb, m)[1] == [altri[0]]


def test_modifiche_concorrenti_della_stessa_visita_una_sola_vince(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=3)
    v = visita(amb, m)
    altri = [str(r[0]) for r in amb.righe(az, "SELECT id FROM vehicle") if str(r[0]) != v.veicolo]
    for _ in range(4):
        [(mezzo,)] = amb.righe(az, "SELECT vehicle_id FROM vehicle_commitment WHERE active")
        liberi = [x for x in (*altri, v.veicolo) if x != str(mezzo)]
        coppie = [anteprima(amb, m, visit_id=v.id, vehicle_id=x) for x in liberi]
        with ThreadPoolExecutor(2) as ex:
            esiti = list(ex.map(lambda p: applica(amb, m, p), coppie))
        assert sorted(e.status_code for e in esiti) == [200, 409], [e.text for e in esiti]
        assert len(attivi(amb, m)[1]) == 1
    assert conta(amb, az, "visit_schedule_revision") == [5]


def test_due_visite_vogliono_lo_stesso_mezzo_una_sola_lo_prende(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=3, operatori=2)
    v1 = visita(amb, m)
    _, occ = richiesta_pianificabile(amb, m)
    mezzi = [str(r[0]) for r in amb.righe(az, "SELECT id FROM vehicle ORDER BY code")]
    secondo = next(x for x in mezzi if x != v1.veicolo)
    [(posto,)] = amb.righe(az, "SELECT id FROM occurrence_role_slot WHERE occurrence_id = %s", occ[0]["id"])
    p = anteprima(
        amb, m, occurrence_id=occ[0]["id"], start=v1.cambio["proposed_start"], vehicle_id=secondo,
        assignments=[{"occurrence_role_slot_id": str(posto), "operator_id": altro_operatore(m, v1), "member_role": "conducente"}],
    )  # fmt: skip
    assert p["feasible"], p["violations"]
    r = applica(amb, m, p, motivo=None, verificata=True)
    assert r.status_code == 200, r.text
    terzo = next(x for x in mezzi if x not in (v1.veicolo, secondo))
    a = anteprima(amb, m, visit_id=v1.id, vehicle_id=terzo)
    b = anteprima(amb, m, visit_id=r.json()["visit_id"], vehicle_id=terzo)
    assert a["feasible"] and b["feasible"]
    with ThreadPoolExecutor(2) as ex:
        esiti = list(ex.map(lambda x: applica(amb, m, x), (a, b)))
    assert sorted(e.status_code for e in esiti) == [200, 409], [e.text for e in esiti]
    assert attivi(amb, m)[1].count(terzo) == 1 and len(attivi(amb, m)[1]) == 2


def test_errore_dopo_le_scritture_annulla_tutto(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    p = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, altro_operatore(m, v)))
    prima, foto = leggi(amb, m, v), conta(amb, az, *SCRITTURE)

    async def guasto(*_a: Any, **_k: Any) -> None:
        raise psycopg.OperationalError("simulato")

    monkeypatch.setattr(storico, "registra", guasto)
    assert applica(amb, m, p).status_code >= 500
    monkeypatch.undo()
    assert conta(amb, az, *SCRITTURE) == foto and leggi(amb, m, v) == prima
    assert applica(amb, m, p).status_code == 200


# --- Visita partita, permessi, isolamento, dati personali ----------------------------------------------------------------


def test_a_giro_partito_un_altro_mezzo_non_ci_arriva_e_a_visita_cominciata_non_si_modifica(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az, veicoli=2)
    v = visita(amb, m)
    partenza = datetime.fromisoformat(v.cambio["planned_departure"]).astimezone(UTC)
    amb.banco.orologio.ora = partenza - timedelta(minutes=5)
    _, h = amb.utente(az, A, [m.sede])
    amb.sede(h, m.sede)
    altro = next(str(r[0]) for r in amb.righe(az, "SELECT id FROM vehicle") if str(r[0]) != v.veicolo)
    p = chiedi(amb, m, h, visit_id=v.id, vehicle_id=altro)
    assert p.status_code == 200 and p.json()["feasible"], p.text
    amb.banco.orologio.ora += timedelta(minutes=6)
    r = applica(amb, m, p.json(), h=h)
    # l'altro mezzo sarebbe dovuto uscire prima, e la squadra e gia in strada con il suo (DEC-154)
    assert (r.status_code, r.json()["code"]) == (409, "proposta_non_valida"), r.text
    assert {x["code"] for x in r.json()["violations"]} == {"fuori_finestra", "sovrapposizione"}
    assert chiedi(amb, m, h, visit_id=v.id, vehicle_id=altro).json()["feasible"] is False
    # all'ora della visita non si modifica piu niente
    amb.banco.orologio.ora = datetime.fromisoformat(v.cambio["proposed_start"]).astimezone(UTC)
    _, h = amb.utente(az, A, [m.sede])
    amb.sede(h, m.sede)
    n = chiedi(amb, m, h, visit_id=v.id, vehicle_id=altro)
    assert (n.status_code, n.json()["code"]) == (409, "visita_non_modificabile"), n.text


def test_int_16_due_aziende_due_sedi_e_operatore(amb: Amb, az: Azienda) -> None:
    altra = azienda_nuova(amb.owner)
    a1 = mondo(amb, az, veicoli=2)
    a2, b1 = mondo(amb, az, sede=az.s2), mondo(amb, altra)
    v = visita(amb, a1)
    p = anteprima(amb, a1, visit_id=v.id, assignments=posti(v.cambio, altro_operatore(a1, v)))
    foto = conta(amb, az, *SCRITTURE)
    for chi in (a2, b1):
        assert chiedi(amb, chi, visit_id=v.id).status_code == 404
        n = chiedi(
            amb, chi, occurrence_id=v.occ, start=v.cambio["proposed_start"], vehicle_id=v.veicolo,
            assignments=v.cambio["assignments"],
        )  # fmt: skip
        assert n.status_code == 404, n.text
        assert applica(amb, chi, p).status_code == 404
    # risorse di un'altra sede o azienda in una visita propria: violazione, nessuna informazione in piu
    for estraneo in (a2, b1):
        x = anteprima(amb, a1, visit_id=v.id, assignments=posti(v.cambio, estraneo.ops[0]))
        y = anteprima(amb, a1, visit_id=v.id, assignments=posti(v.cambio, uuid.uuid4()))
        assert x["feasible"] is False and x["violations"] == y["violations"]
        z = anteprima(amb, a1, visit_id=v.id, vehicle_id=str(estraneo.veicolo))
        assert z["feasible"] is False and "veicolo_indisponibile" in z["violations"]
    _, h_op = amb.utente(az, O, [az.s1])
    assert chiedi(amb, a1, h_op, visit_id=v.id).status_code == 403
    assert applica(amb, a1, p, h=h_op).status_code == 403
    assert conta(amb, az, *SCRITTURE) == foto
    _, h_a = amb.utente(az, A, [az.s1])
    amb.sede(h_a, az.s1)
    assert applica(amb, a1, p, h=h_a).status_code == 200


def test_l12_nessun_dato_personale(
    amb: Amb, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    m = mondo(amb, az)
    v = visita(amb, m)
    nuovo_domicilio(amb, m, "Via Nuova Inventata", (CASA_XY[0] + 0.02, CASA_XY[1]))
    p = anteprima(amb, m, visit_id=v.id, use_current_address=True)
    r = applica(amb, m, p, verificata=True)
    assert r.status_code == 200, r.text
    sentinelle = (*SENTINELLE, "Via Nuova Inventata", "Cittanuova")
    for tabella in ("security_audit_event", "operational_history_event", "planning_proposal", "proposal_change",
                    "optimization_run", "schedule_revision", "proposal_acceptance"):  # fmt: skip
        tutto = json.dumps(amb.righe(az, f"SELECT row_to_json(t)::text FROM {tabella} t")).lower()
        assert not [s for s in sentinelle if s.lower() in tutto], tabella
    outbox = json.dumps(amb.righe(az, "SELECT row_to_json(t)::text FROM tec_outbox t")).lower()
    fuori = capfd.readouterr()
    log = "\n".join(x.getMessage() for x in caplog.records if not x.name.startswith(("httpx", "httpcore")))
    tracce = (outbox + json.dumps(p) + r.text + log + fuori.out + fuori.err).lower()
    assert "visita_modificata" in outbox
    assert not [s for s in sentinelle if s.lower() in tracce]


def test_visita_con_due_professionisti_si_cambia_solo_uno(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, posti=2, operatori=3)
    v = visita(amb, m)
    terzo = altro_operatore(m, v)
    doppio = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, v.ops[0], v.ops[0]))
    assert doppio["feasible"] is False and doppio["id"] is None  # la stessa persona due volte
    solo = anteprima(amb, m, visit_id=v.id, assignments=[v.cambio["assignments"][0]
             if v.cambio["assignments"][0]["member_role"] == "conducente" else v.cambio["assignments"][1]])  # fmt: skip
    assert solo["feasible"] is False  # un posto vuoto
    p = anteprima(amb, m, visit_id=v.id, assignments=posti(v.cambio, v.ops[0], terzo))
    assert p["feasible"], p["violations"]
    assert applica(amb, m, p).status_code == 200
    assert attivi(amb, m)[0] == sorted([v.ops[0], terzo])
    [(dati,)] = amb.righe(
        az,
        "SELECT before_after_minimal FROM operational_history_event WHERE event_type = 'visita.operatori_cambiati'",
    )
    assert (dati["before"]["operatore_1"], dati["after"]["operatore_1"]) == (v.ops[1], terzo)


def test_inizio_fuori_dalla_disponibilita_o_lontanissimo(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    for inizio in ("2030-06-03T23:00:00+02:00", "2030-06-04T10:00:00+02:00", "9999-12-31T23:59:59+00:00",
                   "0001-01-01T00:00:00+00:00", "0001-01-01T00:00:00+14:00"):  # fmt: skip
        r = chiedi(amb, m, visit_id=v.id, start=inizio)
        assert r.status_code in (200, 422), r.text
        if r.status_code == 200:
            assert r.json()["violations"] == ["fuori_finestra"] and r.json()["proposed"] is None
