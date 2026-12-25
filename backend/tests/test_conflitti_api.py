"""Fattibilita corrente e conflitti operativi via API (W-VIS-001, W-VIS-002, W-VIS-003; W-STA-014, W-STA-006, W-VEH-008;
CA-VIS-001-01, CA-VIS-002-01, CA-VIS-003-01, CA-STA-014-01, CA-STA-006-01, CA-VEH-008-01, CA-LIF-003-01; TV-VIS-001/002/003,
INT-02, INT-16, SC-03-10, SC-03-25, SV-12, L12; DEC-100, DEC-102; DoR M06 §8.6). Sessioni reali, ruolo applicativo reale, RLS
FORCE, orologio finto del server (2030-01-07). Dati SINTETICI.

La prova centrale e l'IMPRONTA: dopo ogni evento la visita, l'accordo, le assegnazioni, il blocco e le occupazioni
sono identici a prima, byte per byte; cambiano solo la fattibilita corrente e i conflitti."""

# ruff: noqa: E501, S608 (righe lunghe nei test; nomi di tabella fissi)
from __future__ import annotations

import json
import uuid
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import conflitti, fattibilita_corrente, migrate, rivalutazione
from hcm_backend.config import Settings
from hcm_backend.conflitti_operativi import Causa
from hcm_backend.main import create_app
from tests import conservazione_ambiente as cons
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova
from tests.pazienti_ambiente import SENTINELLE, svuota_pazienti_di_prova
from tests.pian_ambiente import (
    GIORNO,
    cerca,
    collega_operatore,
    conferma,
    fermo_veicolo,
    mondo,
    richiesta_pianificabile,
    turno,
)
from tests.richieste_ambiente import riga, svuota_richieste_di_prova
from tests.test_turni_import_api import carica, file
from tests.test_turni_import_api import conferma as conferma_import
from tests.veicoli_ambiente import svuota_veicoli_di_prova

pytestmark = pytest.mark.db
SFORAMENTI = "operator_operational_event"
IMPRONTA = (
    "visit",
    "visit_agreement_revision",
    "visit_schedule_revision",
    "visit_role_assignment",
    "route_block",
    "route_block_member",
    "operator_commitment",
    "vehicle_commitment",
    "schedule_revision",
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


# --- Aiuti ------------------------------------------------------------------------------------------------------------


def impronta(amb: Amb, az: Azienda) -> list[list[tuple[Any, ...]]]:
    return [
        amb.righe(az, f"SELECT to_jsonb(x)::text FROM {t} x ORDER BY to_jsonb(x)::text") for t in IMPRONTA
    ]


def visita(amb: Amb, m: SimpleNamespace) -> SimpleNamespace:
    """Una visita confermata: id, operatori assegnati, mezzo, occorrenza."""
    _, occ = richiesta_pianificabile(amb, m)
    r = cerca(amb, m, occurrence_id=occ[0]["id"])
    p = r.json()["proposals"][0]
    c = conferma(amb, m, p)
    assert c.status_code == 200, c.text
    ch = p["changes"][0]
    return SimpleNamespace(
        id=c.json()["visits"][0]["visit_id"],
        occ=occ[0]["id"],
        ops=[a["operator_id"] for a in ch["assignments"]],
        veicolo=ch["vehicle_id"],
        cambio=ch,
    )


def leggi(amb: Amb, m: SimpleNamespace, v: SimpleNamespace) -> dict[str, Any]:
    r = amb.client.get(amb.s(m.az, m.sede, "visits", v.id), headers=m.h)
    assert r.status_code == 200, r.text
    return dict(r.json())


def aperti(amb: Amb, m: SimpleNamespace, **filtri: Any) -> list[dict[str, Any]]:
    r = amb.client.get(amb.s(m.az, m.sede, "planning", "conflicts"), headers=m.h, params=filtri)
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


def rimedi(amb: Amb, m: SimpleNamespace, c: dict[str, Any]) -> dict[str, Any]:
    r = amb.client.post(amb.s(m.az, m.sede, "planning", "conflicts", c["id"], "search-remedies"), headers=m.h)
    assert r.status_code == 200, r.text
    return dict(r.json())


def verifica_c(amb: Amb, m: SimpleNamespace, c: dict[str, Any], versione: int | None = None) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "planning", "conflicts", c["id"], "verify"),
        headers={**m.h, "If-Match": f'"{c["version"] if versione is None else versione}"'},
    )


def blocca_mezzo(amb: Amb, m: SimpleNamespace, veicolo: str, da: str = "00:00", a: str = "23:00") -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "vehicles", veicolo, "unavailability"),
        headers=m.h,
        json={
            "starts_at": f"{GIORNO}T{da}:00+02:00",
            "ends_at": f"{GIORNO}T{a}:00+02:00",
            "reason_code": "manutenzione",
        },
    )


def cambia_turno(amb: Amb, m: SimpleNamespace, operatore: str, *segmenti: tuple[str, str]) -> Any:
    [(turno_id,)] = amb.righe(
        m.az,
        "SELECT id FROM shift_revision WHERE operator_id = %s AND service_date = %s AND superseded_at IS NULL",
        operatore,
        GIORNO,
    )
    return amb.client.patch(
        amb.s(m.az, m.sede, "shifts", turno_id),
        headers=m.h,
        json={"segments": [{"kind": "lavoro", "start": da, "end": a} for da, a in segmenti]},
    )


def revisione(amb: Amb, az: Azienda, sede: uuid.UUID) -> int:
    r = amb.righe(az, "SELECT revision FROM planning_review_request WHERE site_id = %s", sede)
    return int(r[0][0]) if r else 0


# --- W-VIS-001 / W-STA-014: import, turno manuale, sospensione --------------------------------------------------------


def test_elenco_chiuso_delle_cause_uguale_nel_contratto_e_nelle_regole() -> None:
    from typing import get_args

    assert set(get_args(Causa)) == set(conflitti.CAUSE)
    assert set(conflitti.CAUSA_DA_ORIGINE) == set(rivalutazione.PERTINENTI)
    assert all(ms <= set(fattibilita_corrente.MOTIVI) for ms in rivalutazione.PERTINENTI.values())


def test_vis_001_import_incompatibile_non_annulla_la_confermata_e_la_segnala(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    prima = impronta(amb, az)
    d0 = leggi(amb, m, v)
    assert (d0["feasibility_state"], d0["feasibility_reasons"], d0["open_conflicts"]) == ("fattibile", [], 0)
    assert aperti(amb, m) == []
    [(codice,)] = amb.righe(az, "SELECT code FROM operator WHERE id = %s", v.ops[0])
    g = date.fromisoformat(GIORNO)
    imp = carica(amb, az, m.h, m.sede, file([codice, GIORNO, "17:30", "18:00", "lavoro"]), g, g)
    assert imp.status_code in (200, 201), imp.text
    r = conferma_import(amb, az, m.h, m.sede, imp.json(), rimozioni=True)
    assert r.status_code == 200 and r.json()["status"] == "confermato", r.text  # il turno reale si registra
    assert impronta(amb, az) == prima  # nessuna colonna di visita, accordo, squadra, blocco o occupazione
    d = leggi(amb, m, v)
    assert (d["confirmation_state"], d["feasibility_state"]) == ("confermata", "non_fattibile")
    assert d["feasibility_reasons"] == ["fuori_turno"] and d["open_conflicts"] == 1
    assert d["version"] == d0["version"]
    [c] = aperti(amb, m)
    assert (c["cause_code"], c["reason_codes"], c["source_kind"]) == (
        "turno_cambiato",
        ["fuori_turno"],
        "import_turni",
    )
    assert (c["visit_id"], c["operator_id"], c["vehicle_id"]) == (v.id, v.ops[0], None)
    assert c["occurrences"] == 1 and c["feasibility_state"] == "non_fattibile"
    # storico della visita, outbox e contatore di riesame: solo codici
    assert amb.righe(
        az,
        "SELECT before_after_minimal FROM operational_history_event WHERE event_type = 'visita.fattibilita_cambiata'",
    ) == [
        (
            {
                "before": {"fattibilita": "fattibile"},
                "after": {"fattibilita": "non_fattibile", "origine": "import_turni"},
            },
        )
    ]
    tipi = [r[0] for r in amb.righe(az, "SELECT tipo FROM tec_outbox ORDER BY id")]
    assert tipi.count("visit.feasibility_changed") == 1 and tipi.count("planning.conflict_changed") == 1
    assert revisione(amb, az, m.sede) == 1
    # proposta di rimedio: la seconda operatrice idonea; nessuna scrittura
    foto = amb.righe(az, "SELECT count(*) FROM planning_proposal")
    j = rimedi(amb, m, c)
    # il turno importato toglie il turno all'altra operatrice: nessun sostituto, solo la motivazione
    assert j["remedies"] == [] and j["reason_codes"] == ["fuori_turno"]
    assert amb.righe(az, "SELECT count(*) FROM planning_proposal") == foto


def test_vis_001_turno_manuale_ridotto_e_ripristinato(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    prima = impronta(amb, az)
    assert cambia_turno(amb, m, v.ops[0], ("17:30", "18:00")).status_code == 200
    assert impronta(amb, az) == prima
    [c] = aperti(amb, m)
    assert (c["cause_code"], c["source_kind"]) == ("turno_cambiato", "turno_manuale")
    j = rimedi(amb, m, c)
    altra = next(str(o) for o in m.ops if str(o) != v.ops[0])
    assert [(r["kind"], r["change"]["assignments"][0]["operator_id"]) for r in j["remedies"]] == [
        ("operatore", altra)
    ]
    # ancora non fattibile: non si verifica
    n = verifica_c(amb, m, c)
    assert n.status_code == 409 and n.json()["code"] == "conflitto_non_risolto"
    # un secondo evento uguale incrementa lo stesso conflitto
    assert cambia_turno(amb, m, v.ops[0], ("17:00", "18:00")).status_code == 200
    [c2] = aperti(amb, m)
    assert (c2["id"], c2["occurrences"]) == (c["id"], 2)
    # turno ripristinato: di nuovo fattibile e conflitto risolto dalla rivalutazione
    assert cambia_turno(amb, m, v.ops[0], ("08:00", "18:00")).status_code == 200
    d = leggi(amb, m, v)
    assert (d["feasibility_state"], d["feasibility_reasons"], d["open_conflicts"]) == ("fattibile", [], 0)
    assert aperti(amb, m) == []
    [chiuso] = aperti(amb, m, state="risolto")
    assert (chiuso["id"], chiuso["resolution_code"], chiuso["resolved_by"]) == (
        c["id"],
        "rivalutazione",
        None,
    )
    assert impronta(amb, az) == prima
    assert revisione(amb, az, m.sede) == 3
    # segmenti identici: nessuna revisione, nessun evento
    assert cambia_turno(amb, m, v.ops[0], ("08:00", "18:00")).status_code == 200
    assert revisione(amb, az, m.sede) == 3


def test_vis_001_il_turno_di_un_operatore_non_accusa_il_collega(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, posti=2, operatori=2)
    v = visita(amb, m)
    primo, secondo = v.ops
    assert cambia_turno(amb, m, primo, ("17:30", "18:00")).status_code == 200
    # il secondo cambia turno ma copre ancora la visita: nessun conflitto a suo nome e nessun incremento
    assert cambia_turno(amb, m, secondo, ("07:00", "18:00")).status_code == 200
    [c] = aperti(amb, m)
    assert (c["operator_id"], c["occurrences"]) == (primo, 1)
    assert cambia_turno(amb, m, secondo, ("17:30", "18:00")).status_code == 200
    assert {x["operator_id"] for x in aperti(amb, m)} == {primo, secondo}


def test_sc_03_25_parametro_cambiato_visita_invariata_e_da_verificare_al_primo_evento(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    prima = impronta(amb, az)
    p = amb.client.put(
        amb.s(az, m.sede, "parameters", "vehicle_preparation_minutes"),
        headers={**m.h, "If-Match": '"0"'},
        json={"value": 25, "confirm_outside_recommended": True},
    )
    assert p.status_code == 200, p.text
    assert impronta(amb, az) == prima
    assert cambia_turno(amb, m, v.ops[0], ("07:00", "18:00")).status_code == 200
    d = leggi(amb, m, v)
    assert (d["feasibility_state"], d["feasibility_reasons"]) == ("da_verificare", ["blocco_incoerente"])
    [conf] = aperti(amb, m)
    assert conf["cause_code"] == "blocco_incoerente"  # non si accusa il turno
    # un altro evento non pertinente non riapre e non incrementa
    assert cambia_turno(amb, m, v.ops[0], ("08:00", "18:00")).status_code == 200
    [conf2] = aperti(amb, m)
    assert (conf2["id"], conf2["occurrences"]) == (conf["id"], 1)
    # `da_verificare`: la verifica amministrativa e ammessa e non cambia la visita
    ok = verifica_c(amb, m, conf2)
    assert ok.status_code == 200, ok.text
    assert (ok.json()["state"], ok.json()["resolved_by"]) == ("verificato", str(m.d))
    assert aperti(amb, m) == [] and impronta(amb, az) == prima


def test_sv_12_sospensione_rende_da_verificare_e_la_riattivazione_risolve(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    prima = impronta(amb, az)
    conto, _ = amb.utente(az, O, [m.sede])
    collega_operatore(amb, az, conto, uuid.UUID(v.ops[0]))

    def stato(azione: str, corpo: dict[str, Any] | None) -> Any:
        [(ver,)] = amb.righe(az, "SELECT version FROM account WHERE id = %s", conto)
        return amb.client.post(
            amb.t(az, "accounts", conto, azione), headers={**m.h, "If-Match": f'"{ver}"'}, json=corpo
        )

    r = stato("suspend", {"reason_code": "sicurezza"})
    assert r.status_code == 200, r.text
    assert r.json()["impatti"] == [{"tipo": "visita_da_verificare", "riferimento_id": v.id}]
    d = leggi(amb, m, v)
    assert (d["confirmation_state"], d["feasibility_state"], d["feasibility_reasons"]) == (
        "confermata",
        "da_verificare",
        ["account_sospeso"],
    )
    [c] = aperti(amb, m)
    assert (c["cause_code"], c["operator_id"]) == ("account_sospeso", v.ops[0])
    # il rimedio e il sostituto, mai l'operatore sospeso
    assert v.ops[0] not in json.dumps(rimedi(amb, m, c)["remedies"])
    r = stato("reactivate", None)
    assert r.status_code == 200 and r.json()["impatti"] == [], r.text
    assert leggi(amb, m, v)["feasibility_state"] == "fattibile" and aperti(amb, m) == []
    assert impronta(amb, az) == prima


# --- W-VIS-002 / W-VEH-008: mezzo -----------------------------------------------------------------------------------


def test_vis_002_mezzo_fermo_dopo_la_conferma_alternative_e_ritorno(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=5)
    v = visita(amb, m)
    prima = impronta(amb, az)
    r = blocca_mezzo(amb, m, v.veicolo)
    assert r.status_code == 201, r.text
    assert impronta(amb, az) == prima  # nessuna cancellazione, nessun cambio di mezzo
    d = leggi(amb, m, v)
    assert (d["confirmation_state"], d["feasibility_state"], d["feasibility_reasons"]) == (
        "confermata",
        "non_fattibile",
        ["veicolo_indisponibile"],
    )
    [c] = aperti(amb, m)
    assert (c["cause_code"], c["vehicle_id"], c["operator_id"]) == ("fermo_dopo_conferma", v.veicolo, None)
    j = rimedi(amb, m, c)
    mezzi = [x["change"]["vehicle_id"] for x in j["remedies"]]
    assert len(mezzi) == 3 and v.veicolo not in mezzi  # al piu tre, verificati
    assert {x["kind"] for x in j["remedies"]} == {"veicolo"}
    # fermo annullato (non e ancora iniziato): fattibile, conflitto risolto
    fine = amb.client.post(
        amb.s(az, m.sede, "vehicles", v.veicolo, "unavailability", r.json()["id"], "end"),
        headers=m.h,
        json={},
    )
    assert fine.status_code == 200, fine.text
    assert leggi(amb, m, v)["feasibility_state"] == "fattibile" and aperti(amb, m) == []
    assert impronta(amb, az) == prima


def test_lif_003_due_alternative_fattibili_se_ne_mostrano_due(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=4)
    v = visita(amb, m)
    altri = [r[0] for r in amb.righe(az, "SELECT id FROM vehicle WHERE id <> %s ORDER BY code", v.veicolo)]
    fermo_veicolo(amb.owner, az, altri[0], m.d)
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201
    [c] = aperti(amb, m)
    assert [x["change"]["vehicle_id"] for x in rimedi(amb, m, c)["remedies"]] == [str(x) for x in altri[1:]]


def test_vis_002_mezzo_non_attivo_e_fermo_che_non_tocca_la_visita(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    assert blocca_mezzo(amb, m, v.veicolo, "22:00", "23:00").status_code == 201  # dopo il rientro
    assert leggi(amb, m, v)["feasibility_state"] == "fattibile" and aperti(amb, m) == []
    r = amb.client.get(amb.s(az, m.sede, "vehicles", v.veicolo), headers=m.h)
    p = amb.client.patch(
        amb.s(az, m.sede, "vehicles", v.veicolo),
        headers={**m.h, "If-Match": r.headers["ETag"]},
        json={"status": "non_attivo"},
    )
    assert p.status_code == 200, p.text
    [c] = aperti(amb, m)
    assert (c["cause_code"], c["source_kind"]) == ("veicolo_indisponibile", "stato_veicolo")
    assert leggi(amb, m, v)["feasibility_state"] == "non_fattibile"
    # nessun altro mezzo: motivazione senza rimedi forzati
    assert rimedi(amb, m, c)["remedies"] == []


def test_vis_002_trasferimento_dopo_la_conferma(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    prima = impronta(amb, az)
    r = amb.client.post(
        amb.s(az, m.sede, "operators", v.ops[0], "site-assignments"),
        headers=m.h,
        json={
            "destination_site_id": str(az.s2),
            "starts_at": f"{GIORNO}T00:00:00+02:00",
            "ends_at": f"{GIORNO}T23:59:00+02:00",
        },
    )
    assert r.status_code == 201, r.text
    assert impronta(amb, az) == prima
    d = leggi(amb, m, v)
    assert (d["feasibility_state"], d["feasibility_reasons"]) == (
        "non_fattibile",
        ["trasferimento_dopo_conferma"],
    )
    [c] = aperti(amb, m)
    assert (c["cause_code"], c["operator_id"]) == ("trasferimento_dopo_conferma", v.ops[0])
    assert v.ops[0] not in json.dumps(rimedi(amb, m, c)["remedies"])
    assert (revisione(amb, az, az.s1), revisione(amb, az, az.s2)) == (1, 1)  # entrambe le sedi
    ass = r.json()
    e = amb.client.post(
        amb.s(az, m.sede, "operators", v.ops[0], "site-assignments", ass["id"], "end"),
        headers={**m.h, "If-Match": f'"{ass["version"]}"'},
    )
    assert e.status_code == 200, e.text
    assert leggi(amb, m, v)["feasibility_state"] == "fattibile" and aperti(amb, m) == []


def test_sta_006_sforamento_registrato_e_segnalato_anche_senza_visite_future(amb: Amb, az: Azienda) -> None:
    amb.banco.orologio.ora = datetime.now(UTC)  # il database accetta solo sforamenti recenti (orologio reale)
    m = mondo(amb, az)
    op = str(m.ops[0])
    adesso = datetime.now(UTC)
    ieri = date.fromordinal(adesso.date().toordinal() - 1)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        t: Any = c.execute(
            "INSERT INTO shift_revision (tenant_id, site_id, operator_id, service_date, revision_no, source_kind, created_by) "
            "VALUES (%s, %s, %s, %s, 1, 'manuale', %s) RETURNING id",
            (az.id, m.sede, op, ieri, m.d),
        ).fetchone()
        c.execute(
            "INSERT INTO shift_segment (tenant_id, shift_revision_id, period, kind) VALUES (%s, %s, tstzrange(%s, %s, '[)'), 'lavoro')",
            (az.id, t[0], f"{ieri} 06:00+00", f"{ieri} 10:00+00"),
        )
    r = amb.client.post(
        amb.s(az, m.sede, "operators", op, "overruns"),
        headers=m.h,
        json={
            "service_date": ieri.isoformat(),
            "ended_at": f"{ieri}T10:40:00Z",
            "reason": "traffico",
            "client_event_id": str(uuid.uuid4()),
        },
    )
    assert r.status_code == 201, r.text
    [c1] = aperti(amb, m)
    assert (c1["cause_code"], c1["operator_id"], c1["visit_id"]) == ("oltre_turno", op, None)
    assert c1["feasibility_state"] is None and rimedi(amb, m, c1)["remedies"] == []
    ok = verifica_c(amb, m, c1)  # nessuna visita da rendere fattibile: lo chiude chi lo esamina
    assert ok.status_code == 200 and ok.json()["resolution_code"] == "verifica_amministrativa", ok.text


# --- W-VIS-003: conferma bloccata, evento reale registrato -------------------------------------------------------------


def test_vis_003_conferma_incompatibile_bloccata_evento_reale_registrato_e_segnalato(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    _, occ = richiesta_pianificabile(amb, m)
    p = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201  # il fatto reale: registrato e segnalato
    assert len(aperti(amb, m)) == 1
    r = conferma(amb, m, p)  # la nuova conferma incompatibile: bloccata
    assert r.status_code == 409 and r.json()["code"] == "proposta_non_valida", r.text
    assert "veicolo_indisponibile" in {x["code"] for x in r.json()["violations"]}
    assert amb.righe(az, "SELECT count(*) FROM visit") == [(1,)]
    assert leggi(amb, m, v)["confirmation_state"] == "confermata"


# --- Errori, concorrenza ------------------------------------------------------------------------------------------------


def test_rivalutazione_fallita_503_e_nulla_registrato(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)

    async def rotta(*_: Any, **__: Any) -> Any:
        raise RuntimeError("guasto con un DETTAGLIO")

    turni_prima = amb.righe(az, "SELECT count(*) FROM shift_revision")
    with monkeypatch.context() as mp:
        mp.setattr(rivalutazione, "valuta_visite", rotta)
        for esito in (
            blocca_mezzo(amb, m, v.veicolo),
            cambia_turno(amb, m, v.ops[0], ("17:30", "18:00")),
        ):
            assert esito.status_code == 503 and esito.json()["code"] == "servizio_non_disponibile"
            assert "DETTAGLIO" not in esito.text
    assert amb.righe(az, "SELECT count(*) FROM shift_revision") == turni_prima
    assert amb.righe(az, "SELECT count(*) FROM vehicle_unavailability") == [(0,)]
    assert aperti(amb, m) == [] and revisione(amb, az, m.sede) == 0
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201  # controllo positivo


def test_eventi_concorrenti_sulla_stessa_visita_nessun_motivo_perso(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    for _ in range(5):
        lavori: list[Callable[[], Any]] = [
            lambda: cambia_turno(amb, m, v.ops[0], ("17:30", "18:00")),
            lambda: blocca_mezzo(amb, m, v.veicolo),
        ]
        with ThreadPoolExecutor(2) as pool:
            a, b = [f.result() for f in [pool.submit(x) for x in lavori]]
        assert (a.status_code, b.status_code) == (200, 201), (a.text, b.text)
        d = leggi(amb, m, v)
        assert set(d["feasibility_reasons"]) == {"fuori_turno", "veicolo_indisponibile"}
        assert {c["cause_code"] for c in aperti(amb, m)} == {"turno_cambiato", "fermo_dopo_conferma"}
        assert cambia_turno(amb, m, v.ops[0], ("08:00", "18:00")).status_code == 200
        f = amb.client.post(
            amb.s(az, m.sede, "vehicles", v.veicolo, "unavailability", b.json()["id"], "end"),
            headers=m.h,
            json={},
        )
        assert f.status_code == 200, f.text
        assert aperti(amb, m) == []


# --- Rotte: permessi, isolamento, contratto, dati personali ----------------------------------------------------------


def test_int_16_conflitti_due_aziende_due_sedi_e_permessi(amb: Amb, az: Azienda) -> None:
    altra = azienda_nuova(amb.owner)
    m, m2, mb = mondo(amb, az), mondo(amb, az, sede=az.s2), mondo(amb, altra)
    v = visita(amb, m)
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201
    [c] = aperti(amb, m)
    for chi in (m2, mb):
        assert aperti(amb, chi, state="tutti") == []
        assert aperti(amb, chi, visit_id=v.id) == [] and aperti(amb, chi, cursor=c["id"]) == []
        for azione in ("search-remedies", "verify"):
            r = amb.client.post(
                amb.s(chi.az, chi.sede, "planning", "conflicts", c["id"], azione),
                headers={**chi.h, "If-Match": '"1"'},
            )
            assert r.status_code == 404 and r.json()["code"] == "risorsa_non_disponibile", r.text
    # l'evento in una sede non tocca il contatore delle altre
    assert (revisione(amb, az, az.s1), revisione(amb, az, az.s2), revisione(amb, altra, mb.sede)) == (1, 0, 0)
    # Operatore: 403 prima di leggere, anche con un id inesistente
    _, ho = amb.utente(az, O, [m.sede])
    base = amb.s(az, m.sede, "planning", "conflicts")
    assert amb.client.get(base, headers=ho).status_code == 403
    for i in (c["id"], uuid.uuid4()):
        assert amb.client.post(f"{base}/{i}/search-remedies", headers=ho).status_code == 403
        assert amb.client.post(f"{base}/{i}/verify", headers={**ho, "If-Match": '"1"'}).status_code == 403
    # Amministrativo con diniego per chiave: 403 sulla sola azione negata
    a, ha = amb.utente(az, A, [m.sede])
    amb.sede(ha, m.sede)
    assert amb.client.get(base, headers=ha).status_code == 200
    amb.nega(az, a, m.d, "operativo.piano.confermare", m.sede)
    r = amb.client.post(f"{base}/{c['id']}/verify", headers={**ha, "If-Match": '"1"'})
    assert r.status_code == 403, r.text
    assert aperti(amb, m)[0]["state"] == "aperto"


def test_verifica_precondizioni_e_conflitto_chiuso(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201
    [c] = aperti(amb, m)
    senza = amb.client.post(amb.s(az, m.sede, "planning", "conflicts", c["id"], "verify"), headers=m.h)
    assert senza.status_code == 428
    assert verifica_c(amb, m, c, c["version"] + 7).status_code == 412
    assert verifica_c(amb, m, c).status_code == 409
    with psycopg.connect(amb.owner) as conn:  # il mezzo torna disponibile senza che un evento lo dica
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        conn.execute(
            "UPDATE vehicle_unavailability SET cancelled_at = clock_timestamp(), cancelled_by = %s", (m.d,)
        )
    ok = verifica_c(amb, m, c)
    assert ok.status_code == 200, ok.text
    assert ok.headers["ETag"] == f'"{c["version"] + 1}"'
    ripetuta = verifica_c(amb, m, ok.json())
    assert ripetuta.status_code == 409 and ripetuta.json()["code"] == "conflitto_chiuso"
    r = amb.client.post(amb.s(az, m.sede, "planning", "conflicts", c["id"], "search-remedies"), headers=m.h)
    assert r.status_code == 409 and r.json()["code"] == "conflitto_chiuso"
    assert [e for e in amb.eventi(az, "conflitti.") if "consentito" in map(str, e)]


def test_elenco_pagine_e_filtri(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, veicoli=1, posti=2, operatori=2)
    v = visita(amb, m)
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201
    for o in v.ops:
        assert cambia_turno(amb, m, o, ("17:30", "18:00")).status_code == 200
    base = amb.s(az, m.sede, "planning", "conflicts")
    visti: list[str] = []
    cursore: str | None = None
    for _ in range(5):
        r = amb.client.get(
            base, headers=m.h, params={"limit": 1, **({"cursor": cursore} if cursore else {})}
        ).json()
        assert r["open_count"] == 3
        visti += [x["id"] for x in r["items"]]
        cursore = r["next_cursor"]
        if cursore is None:
            break
    assert len(visti) == 3 == len(set(visti))
    assert len(aperti(amb, m, cause="turno_cambiato")) == 2 and aperti(amb, m, state="verificato") == []
    assert len(aperti(amb, m, visit_id=v.id)) == 3 and aperti(amb, m, visit_id=str(uuid.uuid4())) == []
    assert amb.client.get(base, headers=m.h, params={"cause": "inventata"}).status_code == 422


def test_l12_nessun_dato_personale_in_conflitti_outbox_storico(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201
    [c] = aperti(amb, m)
    testo = json.dumps([aperti(amb, m), rimedi(amb, m, c)])
    for t in ("operational_conflict", "visit_feasibility_current", "tec_outbox", "operational_history_event"):
        testo += str(amb.righe(az, f"SELECT to_jsonb(x)::text FROM {t} x"))
    assert not [s for s in SENTINELLE if s in testo]


def test_visita_conclusa_o_di_altro_giorno_non_si_tocca(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    turno(amb.owner, az, m.sede, uuid.UUID(v.ops[0]), m.d, "2030-06-05")
    [(t,)] = amb.righe(az, "SELECT id FROM shift_revision WHERE service_date = '2030-06-05'")
    r = amb.client.patch(
        amb.s(az, m.sede, "shifts", t),
        headers=m.h,
        json={"segments": [{"kind": "lavoro", "start": "10:00", "end": "11:00"}]},
    )
    assert r.status_code == 200, r.text
    assert aperti(amb, m) == [] and leggi(amb, m, v)["feasibility_state"] == "fattibile"
    assert revisione(amb, az, m.sede) == 1  # la variazione conta comunque per il riesame delle pendenti


# --- Rilievi della revisione DEC-26 ------------------------------------------------------------------------------------


def preparazione(amb: Amb, m: SimpleNamespace, minuti: int, versione: int) -> None:
    p = amb.client.put(
        amb.s(m.az, m.sede, "parameters", "vehicle_preparation_minutes"),
        headers={**m.h, "If-Match": f'"{versione}"'},
        json={"value": minuti, "confirm_outside_recommended": True},
    )
    assert p.status_code == 200, p.text


def senza_trigger(conn: psycopg.Connection[Any], tabella: str, sql: str, *valori: Any) -> None:
    """Prepara nel database di prova un fatto che nessuna rotta puo piu creare (i vincoli della tabella restano)."""
    conn.execute(f"ALTER TABLE {tabella} DISABLE TRIGGER USER")
    conn.execute(sql, *valori)
    conn.execute("SET CONSTRAINTS ALL IMMEDIATE")
    conn.execute(f"ALTER TABLE {tabella} ENABLE TRIGGER USER")


def occupato(amb: Amb, v: SimpleNamespace, az: Azienda) -> tuple[datetime, datetime]:
    [(da, a)] = amb.righe(az, "SELECT lower(occupied_range), upper(occupied_range) FROM vehicle_commitment")
    return da, a


def ferma(amb: Amb, m: SimpleNamespace, veicolo: str, da: datetime, a: datetime | None) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "vehicles", veicolo, "unavailability"),
        headers=m.h,
        json={
            "starts_at": da.isoformat(),
            "ends_at": a.isoformat() if a else None,
            "reason_code": "manutenzione",
        },
    )


def termina_fermo(amb: Amb, m: SimpleNamespace, veicolo: str, fermo: str) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "vehicles", veicolo, "unavailability", fermo, "end"), headers=m.h, json={}
    )


def cambia_stato_account(
    amb: Amb, m: SimpleNamespace, conto: uuid.UUID, azione: str, h: dict[str, str] | None = None
) -> Any:
    [(ver,)] = amb.righe(m.az, "SELECT version FROM account WHERE id = %s", conto)
    return amb.client.post(
        amb.t(m.az, "accounts", conto, azione),
        headers={**(h or m.h), "If-Match": f'"{ver}"'},
        json={"reason_code": "sicurezza"} if azione == "suspend" else None,
    )


def trasferisci(amb: Amb, m: SimpleNamespace, operatore: str, destinazione: uuid.UUID) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "operators", operatore, "site-assignments"),
        headers=m.h,
        json={
            "destination_site_id": str(destinazione),
            "starts_at": f"{GIORNO}T00:00:00+02:00",
            "ends_at": f"{GIORNO}T23:59:00+02:00",
        },
    )


@pytest.mark.parametrize("coordinate_perse", [False, True])
def test_fermo_sulla_parte_esterna_del_blocco_confermato_con_parametro_ridotto(
    amb: Amb, az: Azienda, coordinate_perse: bool
) -> None:
    """Il blocco confermato e piu largo di quello che si calcolerebbe oggi: un fermo che tocca solo la parte in piu
    impegna davvero il mezzo, quindi la visita non e fattibile; vale anche se la sede perde le coordinate."""
    m = mondo(amb, az)
    preparazione(amb, m, 25, 0)
    v = visita(amb, m)
    da, a = occupato(amb, v, az)
    preparazione(amb, m, 0, 1)
    if coordinate_perse:
        with psycopg.connect(amb.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute(
                "UPDATE site SET coordinates = NULL, coordinates_quality = NULL WHERE id = %s", (m.sede,)
            )
    r = ferma(amb, m, v.veicolo, a - timedelta(minutes=5), a + timedelta(hours=1))
    assert r.status_code == 201, r.text
    d = leggi(amb, m, v)
    assert d["feasibility_state"] == "non_fattibile"
    assert "veicolo_indisponibile" in d["feasibility_reasons"]
    assert "fermo_dopo_conferma" in {c["cause_code"] for c in aperti(amb, m)}
    # adiacente al blocco (intervalli semiaperti): il mezzo e libero
    assert termina_fermo(amb, m, v.veicolo, r.json()["id"]).status_code == 200
    assert ferma(amb, m, v.veicolo, a, a + timedelta(hours=1)).status_code == 201
    assert ferma(amb, m, v.veicolo, da - timedelta(hours=1), da).status_code == 201
    assert "veicolo_indisponibile" not in leggi(amb, m, v)["feasibility_reasons"]


def test_fermo_senza_fine_tocca_la_visita_futura(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    r = ferma(amb, m, v.veicolo, datetime(2030, 5, 1, 8, tzinfo=UTC), None)
    assert r.status_code == 201, r.text
    assert leggi(amb, m, v)["feasibility_reasons"] == ["veicolo_indisponibile"]


def test_fine_di_un_fermo_con_un_altro_impedimento_non_incrementa(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    r = blocca_mezzo(amb, m, v.veicolo)
    x = amb.client.get(amb.s(az, m.sede, "vehicles", v.veicolo), headers=m.h)
    p = amb.client.patch(
        amb.s(az, m.sede, "vehicles", v.veicolo),
        headers={**m.h, "If-Match": x.headers["ETag"]},
        json={"status": "non_attivo"},
    )
    assert p.status_code == 200, p.text
    prima = {(c["id"], c["cause_code"], c["occurrences"]) for c in aperti(amb, m)}
    assert {c[1] for c in prima} == {"fermo_dopo_conferma", "veicolo_indisponibile"}
    assert termina_fermo(amb, m, v.veicolo, r.json()["id"]).status_code == 200
    # il mezzo resta non attivo: la fine del fermo non e una nuova causa (DEC-103)
    assert leggi(amb, m, v)["feasibility_state"] == "non_fattibile"
    assert {(c["id"], c["cause_code"], c["occurrences"]) for c in aperti(amb, m)} == prima


def test_operatore_sospeso_non_si_propone_e_se_confermato_e_da_verificare(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az, operatori=1)
    _, occ = richiesta_pianificabile(amb, m)
    p = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]
    conto, _ = amb.utente(az, O, [m.sede])
    collega_operatore(amb, az, conto, m.ops[0])
    assert cambia_stato_account(amb, m, conto, "suspend").status_code == 200
    assert revisione(amb, az, m.sede) == 1  # anche senza visite: le pendenti vanno riesaminate
    assert cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"] == []
    r = conferma(amb, m, p)  # proposta calcolata prima della sospensione
    assert r.status_code == 200, r.text
    v = SimpleNamespace(id=r.json()["visits"][0]["visit_id"])
    d = leggi(amb, m, v)
    assert (d["confirmation_state"], d["feasibility_state"], d["feasibility_reasons"]) == (
        "confermata",
        "da_verificare",
        ["account_sospeso"],
    )
    [c] = aperti(amb, m)
    assert (c["cause_code"], c["source_kind"], c["operator_id"]) == (
        "account_sospeso",
        "conferma",
        str(m.ops[0]),
    )


def test_conferma_e_sospensione_concorrenti_mai_fattibile_con_operatore_sospeso(
    amb: Amb, az: Azienda
) -> None:
    giorni = tuple(f"2030-06-0{g}" for g in range(3, 8))
    m = mondo(amb, az, operatori=1, giorni=giorni)
    conto, _ = amb.utente(az, O, [m.sede])
    collega_operatore(amb, az, conto, m.ops[0])
    for giro, g in enumerate(giorni):  # ogni giro una visita nuova: le precedenti restano confermate
        _, occ = richiesta_pianificabile(amb, m, riga(m.svc, requested_date=g))
        p = cerca(amb, m, occurrence_id=occ[0]["id"]).json()["proposals"][0]
        with ThreadPoolExecutor(2) as pool:
            f1 = pool.submit(lambda p=p: conferma(amb, m, p))
            f2 = pool.submit(lambda: cambia_stato_account(amb, m, conto, "suspend"))
            a, b = f1.result(), f2.result()
        assert (a.status_code, b.status_code) == (200, 200), (a.text, b.text)
        stati = amb.righe(az, "SELECT evaluation_state, reason_codes FROM visit_feasibility_current")
        assert len(stati) == giro + 1
        assert all(s == "da_verificare" and list(r) == ["account_sospeso"] for s, r in stati), stati
        assert cambia_stato_account(amb, m, conto, "reactivate").status_code == 200
        assert aperti(amb, m) == []


def test_sospensione_con_impatti_solo_nelle_sedi_di_chi_la_fa(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    conto, _ = amb.utente(az, O, [az.s2])
    collega_operatore(amb, az, conto, uuid.UUID(v.ops[0]))
    _, altro = amb.utente(az, D, [az.s2])  # non vede la sede della visita
    r = cambia_stato_account(amb, m, conto, "suspend", altro)
    assert r.status_code == 200, r.text
    assert r.json()["impatti"] == [] and v.id not in r.text
    assert leggi(amb, m, v)["feasibility_reasons"] == ["account_sospeso"]  # la visita si aggiorna comunque


def test_visita_conclusa_il_conflitto_si_chiude_con_la_verifica(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201
    [c] = aperti(amb, m)
    assert verifica_c(amb, m, c).status_code == 409  # ancora in programma
    amb.banco.orologio.ora = datetime(2030, 6, 4, 8, tzinfo=UTC)
    _, m.h = amb.utente(az, D, [m.sede])
    amb.sede(m.h, m.sede)
    ok = verifica_c(amb, m, c)
    assert ok.status_code == 200, ok.text
    assert (ok.json()["state"], leggi(amb, m, v)["feasibility_state"]) == ("verificato", "non_fattibile")


def test_verifica_aggiorna_la_fattibilita_registrata(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201
    [c] = aperti(amb, m)
    with psycopg.connect(amb.owner) as conn:  # il mezzo torna disponibile senza che un evento lo dica
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        conn.execute(
            "UPDATE vehicle_unavailability SET cancelled_at = clock_timestamp(), cancelled_by = %s", (m.d,)
        )
    ok = verifica_c(amb, m, c)
    assert ok.status_code == 200 and ok.json()["feasibility_state"] == "fattibile", ok.text
    d = leggi(amb, m, v)
    assert (d["feasibility_state"], d["feasibility_reasons"], d["open_conflicts"]) == ("fattibile", [], 0)


def test_motivo_generico_su_due_operatori_due_conflitti(amb: Amb, az: Azienda) -> None:
    """Un evento sul mezzo scopre che entrambi gli operatori sono sospesi: un conflitto per ciascuno, oltre a quello
    del mezzo."""
    m = mondo(amb, az, posti=2, operatori=2)
    v = visita(amb, m)
    for o in v.ops:
        conto, _ = amb.utente(az, O, [m.sede])
        collega_operatore(amb, az, conto, uuid.UUID(o))
    with psycopg.connect(amb.owner) as conn:
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        senza_trigger(conn, "account", "UPDATE account SET status = 'sospeso' WHERE operator_id IS NOT NULL")
    assert blocca_mezzo(amb, m, v.veicolo).status_code == 201
    assert {(c["cause_code"], c["operator_id"]) for c in aperti(amb, m)} == {
        ("fermo_dopo_conferma", None),
        ("account_sospeso", v.ops[0]),
        ("account_sospeso", v.ops[1]),
    }


def test_trasferimento_visita_nella_destinazione_e_fine_anticipata(amb: Amb, az: Azienda) -> None:
    """Operatore trasferito e confermato nella sede di destinazione: la fine anticipata del trasferimento apre il conflitto
    la, non nella sede di origine."""
    m = mondo(amb, az, operatori=1)
    dest = mondo(amb, az, sede=az.s2, operatori=0)
    op = m.ops[0]
    with psycopg.connect(amb.owner) as conn:
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        conn.execute(
            "INSERT INTO operator_qualification (tenant_id, operator_id, qualification_id, valid_from, created_by) "
            "VALUES (%s, %s, %s, '2030-01-01', %s)",
            (az.id, op, dest.q, m.d),
        )
        senza_trigger(conn, "shift_revision", "UPDATE shift_revision SET superseded_at = clock_timestamp()")
    ass = trasferisci(amb, m, str(op), az.s2)
    assert ass.status_code == 201, ass.text
    turno(amb.owner, az, az.s2, op, m.d)
    v = visita(amb, dest)
    assert leggi(amb, dest, v)["feasibility_state"] == "fattibile"
    e = amb.client.post(
        amb.s(az, m.sede, "operators", str(op), "site-assignments", ass.json()["id"], "end"),
        headers={**m.h, "If-Match": f'"{ass.json()["version"]}"'},
    )
    assert e.status_code == 200, e.text
    d = leggi(amb, dest, v)
    assert d["feasibility_state"] == "non_fattibile"
    assert "trasferimento_dopo_conferma" in d["feasibility_reasons"]
    assert "trasferimento_dopo_conferma" in {c["cause_code"] for c in aperti(amb, dest)}
    assert aperti(amb, m) == []


def test_trasferimento_e_sospensione_concorrenti_nessun_motivo_perso(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    conto, _ = amb.utente(az, O, [m.sede])
    collega_operatore(amb, az, conto, uuid.UUID(v.ops[0]))
    for _ in range(5):
        with ThreadPoolExecutor(2) as pool:
            f1 = pool.submit(lambda: trasferisci(amb, m, v.ops[0], az.s2))
            f2 = pool.submit(lambda: cambia_stato_account(amb, m, conto, "suspend"))
            a, b = f1.result(), f2.result()
        assert (a.status_code, b.status_code) == (201, 200), (a.text, b.text)
        assert set(leggi(amb, m, v)["feasibility_reasons"]) == {
            "trasferimento_dopo_conferma",
            "account_sospeso",
        }
        assert cambia_stato_account(amb, m, conto, "reactivate").status_code == 200
        e = amb.client.post(
            amb.s(az, m.sede, "operators", v.ops[0], "site-assignments", a.json()["id"], "end"),
            headers={**m.h, "If-Match": f'"{a.json()["version"]}"'},
        )
        assert e.status_code == 200, e.text
        assert aperti(amb, m) == [] and leggi(amb, m, v)["feasibility_state"] == "fattibile"


def test_evento_e_verifica_concorrenti_il_nuovo_impedimento_resta_segnalato(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    preparazione(amb, m, 25, 0)
    assert cambia_turno(amb, m, v.ops[0], ("07:00", "18:00")).status_code == 200
    [c] = aperti(amb, m)
    assert c["cause_code"] == "blocco_incoerente"
    with ThreadPoolExecutor(2) as pool:
        f1 = pool.submit(lambda: verifica_c(amb, m, c))
        f2 = pool.submit(lambda: blocca_mezzo(amb, m, v.veicolo))
        a, b = f1.result(), f2.result()
    assert b.status_code == 201, b.text
    assert a.status_code in (200, 409, 412), a.text
    assert leggi(amb, m, v)["feasibility_state"] == "non_fattibile"
    assert "fermo_dopo_conferma" in {x["cause_code"] for x in aperti(amb, m)}


def test_sforamento_su_una_visita_confermata(amb: Amb, az: Azienda) -> None:
    """Il fatto reale (operatore ancora impegnato oltre il turno) emerge fra i motivi della visita che tocca."""
    m = mondo(amb, az)
    v = visita(amb, m)
    da, _ = occupato(amb, v, az)
    with psycopg.connect(amb.owner) as conn:
        # il database accetta solo sforamenti recenti: qui si salta il trigger, non i vincoli della tabella
        conn.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        senza_trigger(
            conn,
            SFORAMENTI,
            f"INSERT INTO {SFORAMENTI} (tenant_id, site_id, operator_id, type, service_date, occurred_at, reported_at, "
            "source, recorded_by, structured_reason, client_event_id, shift_revision_id, planned_end, overrun_minutes, "
            "conflict) SELECT tenant_id, site_id, operator_id, 'sforamento', service_date, %(a)s, %(a)s, 'hub', %(d)s, "
            "'traffico', gen_random_uuid(), id, %(da)s, 10, 'oltre_turno' FROM shift_revision WHERE operator_id = %(o)s",
            {"a": da + timedelta(minutes=5), "da": da - timedelta(minutes=5), "d": m.d, "o": v.ops[0]},
        )
    assert cambia_turno(amb, m, v.ops[0], ("07:00", "18:00")).status_code == 200
    assert "oltre_turno" in leggi(amb, m, v)["feasibility_reasons"]
    assert ("oltre_turno", v.ops[0]) in {(c["cause_code"], c["operator_id"]) for c in aperti(amb, m)}


def test_import_e_altri_eventi_503_senza_scritture(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    conto, _ = amb.utente(az, O, [m.sede])
    collega_operatore(amb, az, conto, uuid.UUID(v.ops[0]))
    [(codice,)] = amb.righe(az, "SELECT code FROM operator WHERE id = %s", v.ops[0])
    g = date.fromisoformat(GIORNO)
    imp = carica(amb, az, m.h, m.sede, file([codice, GIORNO, "17:30", "18:00", "lavoro"]), g, g)
    tabelle = (
        "shift_revision",
        "operator_site_assignment",
        "operational_conflict",
        "planning_review_request",
    )
    prima = [amb.righe(az, f"SELECT count(*) FROM {t}") for t in tabelle]

    async def rotta(*_: Any, **__: Any) -> Any:
        raise RuntimeError("guasto con un DETTAGLIO")

    with monkeypatch.context() as mp:
        mp.setattr(rivalutazione, "valuta_visite", rotta)
        for esito in (
            conferma_import(amb, az, m.h, m.sede, imp.json(), rimozioni=True),
            trasferisci(amb, m, v.ops[0], az.s2),
            cambia_stato_account(amb, m, conto, "suspend"),
        ):
            assert esito.status_code == 503 and "DETTAGLIO" not in esito.text, esito.text
    assert [amb.righe(az, f"SELECT count(*) FROM {t}") for t in tabelle] == prima
    assert amb.righe(az, "SELECT status FROM account WHERE id = %s", conto) == [("attivo",)]


def test_import_con_un_rimedio_vero(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    v = visita(amb, m)
    codici = {str(i): c for i, c in amb.righe(az, "SELECT id, code FROM operator")}
    altra = next(str(o) for o in m.ops if str(o) != v.ops[0])
    g = date.fromisoformat(GIORNO)
    dati = file(
        [codici[v.ops[0]], GIORNO, "17:30", "18:00", "lavoro"],
        [codici[altra], GIORNO, "08:00", "17:00", "lavoro"],
    )
    imp = carica(amb, az, m.h, m.sede, dati, g, g)
    assert conferma_import(amb, az, m.h, m.sede, imp.json(), rimozioni=True).status_code == 200
    [c] = aperti(amb, m)
    [r] = rimedi(amb, m, c)["remedies"]
    assert (r["kind"], r["change"]["assignments"][0]["operator_id"]) == ("operatore", altra)
