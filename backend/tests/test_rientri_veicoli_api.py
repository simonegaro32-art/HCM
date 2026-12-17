"""Rientro del mezzo in sede (W-VEH-007; REQ-VEH-007, CA-VEH-007-01, TV-VEH-007, BR-VEH-004, DEC-63,
DEC-75, INT-16, L12).

Sessioni reali, ruolo applicativo reale, RLS FORCE, orologio finto del server (2030-01-07 08:00 UTC).
Provati: TV-VEH-007 (rientro senza blocco: il mezzo e subito riutilizzabile; con un intervallo di
preparazione resta indisponibile fino alla sua fine e poi torna libero), preparazione dal parametro della
sede (DEC-63, iniziale 0) o indicata, rientro tardivo con preparazione gia trascorsa o ritagliata, rientro
nel futuro o oltre 24 ore rifiutato, storico di sola aggiunta, regola pura `rientro_reale` (mai dedotto da
una stima), INT-16 (404 uniforme fuori sede e fuori azienda, deny e Operatore 403 con audit), codice e targa
assenti da audit ed errori. Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di SQL e commenti nei test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate, sedi, veicoli_rientri
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import T0, Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova
from tests.veicoli_ambiente import CODICE, PERMESSO_RISORSE, TARGA, svuota_veicoli_di_prova

pytestmark = pytest.mark.db
MINUTO = timedelta(minutes=1)
ORA = timedelta(hours=1)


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
    svuota_veicoli_di_prova(owner_dsn)
    svuota_operatori_di_prova(owner_dsn)
    svuota_cataloghi_di_prova(owner_dsn)
    svuota_parametri_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def t0(amb: Amb) -> datetime:
    """Orologio dell'applicazione allineato a quello del database (a differenza delle altre prove, ferme al
    2030): i vincoli temporali della 0034 (rientro mai nel futuro, mai oltre 24 ore) si esercitano via API."""
    adesso = datetime.now(UTC).replace(microsecond=0)
    amb.banco.orologio.ora = adesso
    return adesso


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


@pytest.fixture
def altra(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


def iso(momento: datetime) -> str:
    return momento.astimezone(UTC).isoformat()


def direzione(amb: Amb, az: Azienda, sede: uuid.UUID) -> tuple[uuid.UUID, dict[str, str]]:
    d, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, sede)
    return d, h


def veicolo(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, codice: str, targa: str | None) -> str:
    r = amb.client.post(amb.s(az, sede, "vehicles"), headers=h, json={"code": codice, "plate": targa})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def rientra(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, v: str, **corpo: Any) -> Any:
    dati = {k: iso(x) if isinstance(x, datetime) else x for k, x in corpo.items()}
    return amb.client.post(amb.s(az, sede, "vehicles", v, "returns"), headers=h, json=dati)


def disponibile(amb: Amb, az: Azienda, h: dict[str, str], v: str, da: datetime, a: datetime) -> bool:
    r = amb.client.get(amb.s(az, az.s1, "vehicles"), headers=h, params={"from": iso(da), "to": iso(a)})
    assert r.status_code == 200, r.text
    return bool(next(x for x in r.json()["items"] if x["id"] == v)["available"])


# --- TV-VEH-007 / CA-VEH-007-01 ----------------------------------------------------------------------


def test_tv_veh_007_rientro_senza_blocco_riuso_subito_con_preparazione_indisponibile_fino_alla_fine(
    amb: Amb, az: Azienda, t0: datetime
) -> None:
    _, h = direzione(amb, az, az.s1)
    v = veicolo(amb, az, h, az.s1, "V1", "AB123CD")
    # 1. rientro senza preparazione (parametro iniziale DEC-63 = 0): nessun blocco, subito riutilizzabile
    r = rientra(amb, az, h, az.s1, v)
    assert r.status_code == 201, r.text
    corpo = r.json()
    assert corpo["preparation"] is None and corpo["preparation_minutes"] == 0 and corpo["source"] == "hub"
    assert datetime.fromisoformat(corpo["returned_at"]) == t0
    assert disponibile(amb, az, h, v, t0, t0 + ORA)
    # 2. rientro con preparazione di 30 minuti: indisponibile fino alla fine, poi di nuovo libero
    r = rientra(amb, az, h, az.s1, v, preparation_minutes=30)
    assert r.status_code == 201, r.text
    prep = r.json()["preparation"]
    assert (prep["reason_code"], prep["source"], prep["state"]) == ("preparazione", "rientro", "in_corso")
    assert datetime.fromisoformat(prep["starts_at"]) == t0
    assert datetime.fromisoformat(prep["ends_at"]) == t0 + 30 * MINUTO
    assert not disponibile(amb, az, h, v, t0, t0 + MINUTO)
    assert not disponibile(amb, az, h, v, t0 + 29 * MINUTO, t0 + 30 * MINUTO)
    assert disponibile(amb, az, h, v, t0 + 30 * MINUTO, t0 + ORA)  # estremo semiaperto
    dettaglio = amb.client.get(amb.s(az, az.s1, "vehicles", v), headers=h).json()
    assert dettaglio["available_now"] is False
    assert [e["action"] for e in dettaglio["events"]] == [
        "creato",
        "rientro_registrato",
        "rientro_registrato",
        "indisponibilita_registrata",
    ]
    assert dettaglio["events"][2]["unavailability_id"] == prep["id"]
    # la preparazione e un blocco come gli altri: si chiude in anticipo e il mezzo torna libero
    fine = amb.client.post(
        amb.s(az, az.s1, "vehicles", v, "unavailability", prep["id"], "end"),
        headers=h,
        json={"ends_at": iso(t0 + MINUTO)},
    )
    assert fine.status_code == 200, fine.text
    assert disponibile(amb, az, h, v, t0 + MINUTO, t0 + ORA)  # chiusa in anticipo: libera dalla nuova fine
    # 3. storico: dal piu recente, con la preparazione
    elenco = amb.client.get(amb.s(az, az.s1, "vehicles", v, "returns"), headers=h)
    assert elenco.status_code == 200, elenco.text
    voci = elenco.json()["items"]
    assert [x["preparation_minutes"] for x in voci] == [30, 0]
    assert voci[0]["preparation"]["ended_early"] is True and voci[1]["preparation"] is None


def test_preparazione_dal_parametro_della_sede_e_rientro_tardivo(amb: Amb, az: Azienda, t0: datetime) -> None:
    _, h = direzione(amb, az, az.s1)
    v = veicolo(amb, az, h, az.s1, "V1", None)
    r = amb.client.put(
        amb.s(az, az.s1, "parameters", veicoli_rientri.PARAMETRO_PREPARAZIONE),
        headers={**h, "If-Match": '"0"'},
        json={"value": 10, "confirm_outside_recommended": True},
    )
    assert r.status_code == 200, r.text
    # senza preparation_minutes vale il parametro della sede (10)
    r = rientra(amb, az, h, az.s1, v)
    assert r.status_code == 201, r.text
    assert r.json()["preparation_minutes"] == 10
    assert datetime.fromisoformat(r.json()["preparation"]["ends_at"]) == t0 + 10 * MINUTO
    # rientro registrato in ritardo: la preparazione e ritagliata ad adesso (nessun blocco retroattivo)
    r = rientra(amb, az, h, az.s1, v, returned_at=t0 - 4 * MINUTO)
    prep = r.json()["preparation"]
    assert datetime.fromisoformat(prep["starts_at"]) == t0
    assert datetime.fromisoformat(prep["ends_at"]) == t0 + 6 * MINUTO
    # preparazione gia trascorsa: nessun blocco, il mezzo e libero
    r = rientra(amb, az, h, az.s1, v, returned_at=t0 - 2 * ORA)
    assert r.status_code == 201, r.text
    assert r.json()["preparation"] is None and r.json()["preparation_minutes"] == 10
    # la preparazione indicata prevale sul parametro (anche 0)
    r = rientra(amb, az, h, az.s1, v, preparation_minutes=0)
    assert r.json()["preparation"] is None and r.json()["preparation_minutes"] == 0
    # l'altra sede non ha override: vale il valore iniziale 0
    _, h2 = direzione(amb, az, az.s2)
    v2 = veicolo(amb, az, h2, az.s2, "V2", None)
    assert rientra(amb, az, h2, az.s2, v2).json()["preparation_minutes"] == 0


def test_rientro_nel_futuro_o_troppo_vecchio_rifiutato_e_storico_di_sola_aggiunta(
    amb: Amb, az: Azienda, t0: datetime, owner_dsn: str
) -> None:
    _, h = direzione(amb, az, az.s1)
    v = veicolo(amb, az, h, az.s1, CODICE, TARGA)
    for quando in (t0 + 6 * MINUTO, t0 - 24 * ORA - MINUTO):
        r = rientra(amb, az, h, az.s1, v, returned_at=quando)
        assert r.status_code == 422, r.text
        assert r.json()["field_errors"] == [{"field": "returned_at", "code": veicoli_rientri.M_RIENTRO}]
    for corpo in ({"preparation_minutes": 61}, {"preparation_minutes": -1}, {"altro": 1}):
        assert (
            amb.client.post(amb.s(az, az.s1, "vehicles", v, "returns"), headers=h, json=corpo).status_code
            == 422
        )
    assert rientra(amb, az, h, az.s1, v, returned_at=t0 + 4 * MINUTO).status_code == 201  # tolleranza
    assert rientra(amb, az, h, az.s1, v, returned_at=t0 - 23 * ORA).status_code == 201
    # nessuna stima: nessuna colonna di ETA; registro di sola aggiunta anche per il proprietario
    with psycopg.connect(owner_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        colonne = {
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = 'vehicle_operational_event'"
            )
        }
        assert not any("eta" in x.split("_") or "estimat" in x for x in colonne), colonne
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute("UPDATE vehicle_operational_event SET source = 'hub'")
    with psycopg.connect(owner_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute("DELETE FROM vehicle_operational_event")
    # codice e targa mai in audit o errori
    testo = repr(amb.eventi(az, "veicoli.")) + repr(
        [
            amb.client.post(
                amb.s(az, az.s1, "vehicles", v, "returns"), headers=h, json={"returned_at": iso(t0 + ORA)}
            ).text
        ]
    )
    assert CODICE not in testo and TARGA not in testo


def test_veicolo_non_attivo_rientra_doppio_invio_e_orologi_divergenti(
    amb: Amb, az: Azienda, t0: datetime
) -> None:
    _, h = direzione(amb, az, az.s1)
    v = veicolo(amb, az, h, az.s1, "V1", None)
    r = amb.client.patch(
        amb.s(az, az.s1, "vehicles", v), headers={**h, "If-Match": '"1"'}, json={"status": "non_attivo"}
    )
    assert r.status_code == 200, r.text
    # un veicolo non attivo puo comunque rientrare (e un fatto)
    assert rientra(amb, az, h, az.s1, v).status_code == 201
    # due invii di fila: due rientri (nessuna idempotenza in W-VEH-007; rettifica decisa con W-VEH-001)
    assert rientra(amb, az, h, az.s1, v).status_code == 201
    assert len(amb.client.get(amb.s(az, az.s1, "vehicles", v, "returns"), headers=h).json()["items"]) == 2
    # orologio dell'applicazione 10 minuti AVANTI al database: il rientro «adesso» per il DB e nel futuro
    amb.banco.orologio.ora = t0 + 10 * MINUTO
    _, h = direzione(amb, az, az.s1)  # nuovo accesso con l'orologio spostato
    r = rientra(amb, az, h, az.s1, v)
    assert r.status_code == 422, r.text
    assert r.json()["field_errors"] == [{"field": "returned_at", "code": veicoli_rientri.M_RIENTRO}]
    # orologio 10 minuti INDIETRO: la preparazione partirebbe nel passato per il DB, il trigger la rifiuta: 409
    amb.banco.orologio.ora = t0 - 10 * MINUTO
    _, h = direzione(amb, az, az.s1)
    r = rientra(amb, az, h, az.s1, v, preparation_minutes=30)
    assert r.status_code == 409, r.text
    assert len(amb.righe(az, "SELECT id FROM vehicle_operational_event")) == 2  # nulla di parziale


def test_rientro_reale_mai_dedotto_da_una_stima() -> None:
    uscita = T0
    assert veicoli_rientri.rientro_reale(uscita, []) is None  # ancora fuori, qualunque sia l'orario stimato
    assert veicoli_rientri.rientro_reale(uscita, [T0 - ORA]) is None  # rientro precedente all'uscita
    assert veicoli_rientri.rientro_reale(uscita, [T0 + 3 * ORA, T0 + ORA, T0 - ORA]) == T0 + ORA
    assert veicoli_rientri.rientro_reale(uscita, [T0]) == T0


def test_int_16_rientri_404_uniforme_deny_e_operatore_403(
    amb: Amb, az: Azienda, t0: datetime, altra: Azienda
) -> None:
    d, hd = direzione(amb, az, az.s1)
    _, hd2 = direzione(amb, az, az.s2)
    _, h_altra = direzione(amb, altra, altra.s1)
    _, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    a_deny, ha_deny = amb.utente(az, A, [az.s1])
    amb.nega(az, a_deny, d, PERMESSO_RISORSE, az.s1)
    amb.sede(ha_deny, az.s1)
    _, ho = amb.utente(az, O, [az.s1])
    v1 = veicolo(amb, az, hd, az.s1, "V1", None)
    v2 = veicolo(amb, az, hd2, az.s2, "V2", None)
    v_altra = veicolo(amb, altra, h_altra, altra.s1, "V1", None)
    # l'Amministrativo della sede registra il rientro (DEC-75: dall'hub fino all'app)
    assert rientra(amb, az, ha, az.s1, v1).status_code == 201
    attesi = set()
    for estraneo in (v2, v_altra, str(uuid.uuid4())):
        for r in (
            rientra(amb, az, hd, az.s1, estraneo),
            amb.client.get(amb.s(az, az.s1, "vehicles", estraneo, "returns"), headers=hd),
        ):
            attesi.add((r.status_code, r.json()["code"]))
    assert len(attesi) == 1 and next(iter(attesi))[0] == 404, attesi
    prima = len(amb.eventi(az, "veicoli.rientro"))
    for h in (ha_deny, ho):
        for r in (
            rientra(amb, az, h, az.s1, v1),
            amb.client.get(amb.s(az, az.s1, "vehicles", v1, "returns"), headers=h),
        ):
            assert r.status_code == 403, r.text
    negati = [e for e in amb.eventi(az, "veicoli.rientro")[prima:] if e[1] == "negato"]
    assert {e[0] for e in negati} == {"veicoli.rientro_registra", "veicoli.rientro_elenco"}
    assert {e[2] for e in negati} == {"permesso_negato"}
    guardia = [
        e
        for e in amb.eventi(az, sedi.A_PREFISSO_GUARDIA + "veicoli_rientro")
        if e[2] == "ruolo_non_consentito"
    ]
    assert len(guardia) == 2, guardia
    # un solo rientro registrato, nessuno nell'altra azienda
    assert len(amb.righe(az, "SELECT id FROM vehicle_operational_event")) == 1
    assert len(amb.righe(altra, "SELECT id FROM vehicle_operational_event")) == 0
