"""Anagrafica e calendario dei veicoli (W-VEH-002; REQ-VEH-002, CA-VEH-002-01, TV-VEH-002, GX-VEH-002, BR-VEH-001,
INT-16, L12).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE, orologio finto del server
(2030-01-07 08:00 UTC). Provati: TV-VEH-002 (creare un veicolo e bloccarlo per manutenzione: escluso nelle fasce
bloccate, disponibile in quelle libere, anche agli estremi semiaperti; la regola SQL coincide con l'oracolo
puro `veicoli.disponibile`), veicolo non attivo mai disponibile, targa normalizzata e unica nell'azienda
(409 con codice fisso), codice unico senza maiuscole e immutabile, `If-Match` e idempotenza, ciclo di vita
delle indisponibilita (inizio passato = adesso, senza fine nota, fine anticipata, annullamento, accorciamento,
409 e 422), storico degli eventi, INT-16 con due aziende e due sedi (Direzione, Amministrativo, Amministrativo
con deny, Operatore negato, 404 uniforme fuori sede e fuori azienda), codice e targa assenti da log, audit,
eventi, outbox e messaggi d'errore. Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di SQL e commenti nei test)

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate, sedi, veicoli
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import T0, Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova
from tests.veicoli_ambiente import CODICE, PERMESSO_RISORSE, TARGA, svuota_veicoli_di_prova

pytestmark = pytest.mark.db
ORA = timedelta(hours=1)
GIORNO = timedelta(days=1)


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
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


@pytest.fixture
def altra(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


def se(v: int) -> dict[str, str]:
    return {"If-Match": f'"{v}"'}


def iso(momento: datetime) -> str:
    return momento.astimezone(UTC).isoformat()


def finestra(da: datetime, a: datetime) -> dict[str, str]:
    return {"from": iso(da), "to": iso(a)}


def direzione(amb: Amb, az: Azienda, sede: uuid.UUID) -> tuple[uuid.UUID, dict[str, str]]:
    d, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, sede)
    return d, h


def crea(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, codice: str, targa: str) -> Any:
    return amb.client.post(amb.s(az, sede, "vehicles"), headers=h, json={"code": codice, "plate": targa})


def veicolo(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, codice: str, targa: str) -> str:
    r = crea(amb, az, h, sede, codice, targa)
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def blocca(
    amb: Amb,
    az: Azienda,
    h: dict[str, str],
    sede: uuid.UUID,
    v: str,
    motivo: str = "manutenzione",
    **periodo: Any,
) -> Any:
    corpo: dict[str, Any] = {"reason_code": motivo}
    corpo.update({k: iso(x) for k, x in periodo.items()})
    return amb.client.post(amb.s(az, sede, "vehicles", v, "unavailability"), headers=h, json=corpo)


def termina(
    amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, v: str, b: str, fine: datetime | None = None
) -> Any:
    corpo = {} if fine is None else {"ends_at": iso(fine)}
    return amb.client.post(amb.s(az, sede, "vehicles", v, "unavailability", b, "end"), headers=h, json=corpo)


def elenco(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, **query: Any) -> Any:
    return amb.client.get(amb.s(az, sede, "vehicles"), headers=h, params=query)


def disponibili(amb: Amb, az: Azienda, h: dict[str, str], da: datetime, a: datetime) -> dict[str, bool]:
    r = elenco(amb, az, h, az.s1, **finestra(da, a))
    assert r.status_code == 200, r.text
    return {x["id"]: x["available"] for x in r.json()["items"]}


# --- TV-VEH-002 / CA-VEH-002-01 ----------------------------------------------------------------------


def test_tv_veh_002_veicolo_escluso_nelle_fasce_bloccate_e_disponibile_in_quelle_libere(
    amb: Amb, az: Azienda
) -> None:
    _, h = direzione(amb, az, az.s1)
    v = veicolo(amb, az, h, az.s1, "V1", "AB123CD")
    libero = veicolo(amb, az, h, az.s1, "V2", "EF456GH")
    inizio, fine = T0 + GIORNO, T0 + 2 * GIORNO
    r = blocca(amb, az, h, az.s1, v, starts_at=inizio, ends_at=fine)
    assert r.status_code == 201, r.text
    assert r.json()["state"] == "programmata" and r.json()["reason_code"] == "manutenzione"
    # fasce bloccate: dentro, a cavallo dell'inizio e della fine, contenente
    for da, a in (
        (inizio + ORA, inizio + 2 * ORA),
        (inizio - ORA, inizio + ORA),
        (fine - ORA, fine + ORA),
        (inizio - GIORNO, fine + GIORNO),
    ):
        assert disponibili(amb, az, h, da, a) == {v: False, libero: True}, (da, a)
    # fasce libere: prima, dopo, adiacenti agli estremi semiaperti [inizio, fine)
    for da, a in ((T0, inizio), (fine, fine + ORA), (T0, T0 + ORA)):
        assert disponibili(amb, az, h, da, a) == {v: True, libero: True}, (da, a)
    # la regola SQL coincide con l'oracolo puro per ogni finestra
    for da, a in (
        (inizio + ORA, inizio + 2 * ORA),
        (T0, inizio),
        (fine, fine + ORA),
        (fine - ORA, fine + ORA),
    ):
        assert disponibili(amb, az, h, da, a)[v] == veicoli.disponibile("attivo", [(inizio, fine)], da, a)
    # il calendario della finestra riporta il blocco; il filtro `available` esclude o include
    r = elenco(amb, az, h, az.s1, available="true", **finestra(inizio, fine))
    assert [x["id"] for x in r.json()["items"]] == [libero]
    r = elenco(amb, az, h, az.s1, available="false", **finestra(inizio, fine))
    corpo = r.json()["items"]
    assert [x["id"] for x in corpo] == [v]
    assert [datetime.fromisoformat(b["starts_at"]) for b in corpo[0]["unavailability"]] == [inizio]
    # adesso il veicolo e disponibile; quando l'orologio entra nella fascia non lo e piu (nessun job)
    assert {x["id"]: x["available_now"] for x in elenco(amb, az, h, az.s1).json()["items"]} == {
        v: True,
        libero: True,
    }
    amb.banco.avanza(days=1, hours=1)
    _, h = direzione(
        amb, az, az.s1
    )  # il ticket dura 15 minuti: nuovo accesso dopo lo spostamento dell'orologio
    assert {x["id"]: x["available_now"] for x in elenco(amb, az, h, az.s1).json()["items"]} == {
        v: False,
        libero: True,
    }
    amb.banco.avanza(days=1)
    _, h = direzione(amb, az, az.s1)
    assert {x["id"]: x["available_now"] for x in elenco(amb, az, h, az.s1).json()["items"]} == {
        v: True,
        libero: True,
    }


def test_oracolo_disponibile_puro() -> None:
    a, b = T0, T0 + ORA
    assert veicoli.disponibile("attivo", [], a, b)
    assert not veicoli.disponibile("non_attivo", [], a, b)
    assert not veicoli.disponibile("attivo", [(a - ORA, None)], a, b)  # senza fine nota
    assert veicoli.disponibile("attivo", [(b, None)], a, b)  # adiacente dopo
    assert veicoli.disponibile("attivo", [(a - ORA, a)], a, b)  # adiacente prima
    assert not veicoli.disponibile("attivo", [(a + timedelta(minutes=59), b + ORA)], a, b)
    with pytest.raises(ValueError):
        veicoli.disponibile("attivo", [], b, a)


def test_veicolo_non_attivo_mai_disponibile_e_storico_degli_eventi(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    v = veicolo(amb, az, h, az.s1, "V1", "AB123CD")
    url = amb.s(az, az.s1, "vehicles", v)
    r = amb.client.patch(url, headers={**h, **se(1)}, json={"status": "non_attivo"})
    assert r.status_code == 200 and r.headers["ETag"] == '"2"'
    assert r.json()["available_now"] is False
    assert disponibili(amb, az, h, T0 + GIORNO, T0 + 2 * GIORNO) == {v: False}
    assert [x["id"] for x in elenco(amb, az, h, az.s1, status="attivo").json()["items"]] == []
    r = amb.client.patch(url, headers={**h, **se(2)}, json={"status": "attivo"})
    assert r.json()["available_now"] is True
    eventi = [(e["action"], e["status_after"]) for e in r.json()["events"]]
    assert eventi == [("creato", "attivo"), ("stato_cambiato", "non_attivo"), ("stato_cambiato", "attivo")]


def test_targa_normalizzata_unica_codice_immutabile_e_if_match(amb: Amb, az: Azienda) -> None:
    _, h1 = direzione(amb, az, az.s1)
    _, h2 = direzione(amb, az, az.s2)
    r = crea(amb, az, h1, az.s1, "V1", " ab 123-cd ")
    assert r.status_code == 201 and r.json()["plate"] == "AB123CD" and r.headers["ETag"] == '"1"'
    assert r.headers["Location"].endswith(f"/vehicles/{r.json()['id']}")
    v = r.json()["id"]
    r = crea(amb, az, h2, az.s2, "V2", "AB.123.CD")  # stessa targa in un'altra sede dell'azienda
    assert r.status_code == 409 and r.json()["code"] == "targa_esistente" and "AB123CD" not in r.text
    r = crea(amb, az, h2, az.s2, "v1", "ZZ999ZZ")  # stesso codice con maiuscole diverse
    assert r.status_code == 409 and r.json()["code"] == "codice_veicolo_esistente"
    for targa in ("A", "AB-12345678901", "AB/123", "àè123"):
        r = crea(amb, az, h1, az.s1, "VX", targa)
        assert r.status_code == 422 and targa not in r.text, targa
    url = amb.s(az, az.s1, "vehicles", v)
    assert amb.client.patch(url, headers={**h1, **se(1)}, json={"code": "V9"}).status_code == 422
    assert amb.client.patch(url, headers={**h1, **se(1)}, json={}).status_code == 422
    assert amb.client.patch(url, headers=h1, json={"plate": "EF456GH"}).status_code == 428
    assert amb.client.patch(url, headers={**h1, **se(5)}, json={"plate": "EF456GH"}).status_code == 412
    r = amb.client.patch(
        url, headers={**h1, **se(1)}, json={"plate": "ab123cd"}
    )  # nessuna modifica effettiva
    assert r.status_code == 200 and r.json()["version"] == 1 and len(r.json()["events"]) == 1
    r = amb.client.patch(url, headers={**h1, **se(1)}, json={"plate": "ef 456 gh"})
    assert r.status_code == 200 and r.json()["plate"] == "EF456GH" and r.json()["version"] == 2
    assert [e["action"] for e in r.json()["events"]] == ["creato", "targa_modificata"]
    veicolo(amb, az, h2, az.s2, "V3", "AB123CD")  # la targa vecchia si libera
    r = amb.client.patch(url, headers={**h1, **se(2)}, json={"plate": "AB123CD"})
    assert r.status_code == 409 and r.json()["code"] == "targa_esistente"
    assert amb.client.get(url, headers=h1).json()["version"] == 2  # nulla e cambiato


def test_targa_facoltativa_unica_solo_se_presente_e_rimovibile(amb: Amb, az: Azienda) -> None:
    """Scelta D7 del titolare (2026-12-12): targa facoltativa; se presente normalizzata e unica nell'azienda."""
    _, h = direzione(amb, az, az.s1)
    r = amb.client.post(amb.s(az, az.s1, "vehicles"), headers=h, json={"code": "V1"})
    assert r.status_code == 201 and r.json()["plate"] is None
    v = r.json()["id"]
    r = amb.client.post(amb.s(az, az.s1, "vehicles"), headers=h, json={"code": "V2", "plate": None})
    assert r.status_code == 201 and r.json()["plate"] is None  # piu veicoli senza targa: ammessi
    url = amb.s(az, az.s1, "vehicles", v)
    r = amb.client.patch(url, headers={**h, **se(1)}, json={"plate": "ab123cd"})
    assert r.status_code == 200 and r.json()["plate"] == "AB123CD" and r.json()["version"] == 2
    r = amb.client.patch(url, headers={**h, **se(2)}, json={"plate": None})  # tolta
    assert r.status_code == 200 and r.json()["plate"] is None and r.json()["version"] == 3
    assert [e["action"] for e in r.json()["events"]] == ["creato", "targa_modificata", "targa_modificata"]
    r = amb.client.patch(
        url, headers={**h, **se(3)}, json={"plate": None}
    )  # gia senza targa: nessuna scrittura
    assert r.status_code == 200 and r.json()["version"] == 3
    assert (
        amb.client.post(amb.s(az, az.s1, "vehicles"), headers=h, json={"plate": "AB123CD"}).status_code == 422
    )


def test_ciclo_di_vita_delle_indisponibilita(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    v = veicolo(amb, az, h, az.s1, "V1", "AB123CD")
    # inizio passato: parte da adesso (audit con motivo), senza fine nota: indisponibile adesso
    r = blocca(amb, az, h, az.s1, v, "guasto", starts_at=T0 - GIORNO)
    assert r.status_code == 201, r.text
    guasto = r.json()
    assert guasto["state"] == "in_corso" and guasto["ends_at"] is None
    assert datetime.fromisoformat(guasto["starts_at"]) == T0
    assert ("veicoli.indisponibilita_crea", "consentito", "inizio_da_adesso") in {
        e[:3] for e in amb.eventi(az, "veicoli.")
    }
    assert elenco(amb, az, h, az.s1).json()["items"][0]["available_now"] is False
    assert disponibili(amb, az, h, T0 + 30 * GIORNO, T0 + 31 * GIORNO) == {v: False}  # senza fine: sempre
    # fine nel passato o non anticipata: 422; chiusura adesso dopo un'ora: conclusa e di nuovo disponibile
    amb.banco.avanza(hours=1)
    _, h = direzione(amb, az, az.s1)  # nuovo ticket dopo lo spostamento dell'orologio
    assert termina(amb, az, h, az.s1, v, guasto["id"], T0).status_code == 422
    r = termina(amb, az, h, az.s1, v, guasto["id"])
    assert r.status_code == 200 and r.json()["state"] == "conclusa" and r.json()["ended_early"] is True
    assert datetime.fromisoformat(r.json()["ends_at"]) == T0 + ORA
    assert termina(amb, az, h, az.s1, v, guasto["id"]).status_code == 409  # gia terminata
    assert elenco(amb, az, h, az.s1).json()["items"][0]["available_now"] is True
    # futura: senza fine indicata si ANNULLA; con una fine dopo l'inizio si accorcia
    futura = blocca(amb, az, h, az.s1, v, starts_at=T0 + GIORNO, ends_at=T0 + 3 * GIORNO).json()
    r = termina(amb, az, h, az.s1, v, futura["id"], T0 + 2 * GIORNO)
    assert r.status_code == 200 and r.json()["state"] == "programmata" and r.json()["ended_early"] is True
    assert datetime.fromisoformat(r.json()["ends_at"]) == T0 + 2 * GIORNO
    r = termina(amb, az, h, az.s1, v, futura["id"], T0 + 36 * ORA)  # si puo accorciare ancora
    assert r.status_code == 200 and datetime.fromisoformat(r.json()["ends_at"]) == T0 + 36 * ORA
    assert termina(amb, az, h, az.s1, v, futura["id"], T0 + 2 * GIORNO).status_code == 422  # mai allungare
    seconda = blocca(
        amb, az, h, az.s1, v, "preparazione", starts_at=T0 + 5 * GIORNO, ends_at=T0 + 6 * GIORNO
    ).json()
    assert termina(amb, az, h, az.s1, v, seconda["id"], T0 + 7 * GIORNO).status_code == 422  # oltre la fine
    assert termina(amb, az, h, az.s1, v, seconda["id"], T0 + 132 * ORA).status_code == 200  # accorciata...
    r = termina(amb, az, h, az.s1, v, seconda["id"])  # ...e poi annullata, prima dell'inizio
    assert r.status_code == 200 and r.json()["state"] == "annullata"
    assert disponibili(amb, az, h, T0 + 5 * GIORNO, T0 + 6 * GIORNO) == {v: True}
    assert termina(amb, az, h, az.s1, v, seconda["id"]).status_code == 409
    # fine non dopo l'inizio, motivo fuori elenco, campi ignoti: 422
    assert blocca(amb, az, h, az.s1, v, starts_at=T0 + GIORNO, ends_at=T0 + GIORNO).status_code == 422
    assert blocca(amb, az, h, az.s1, v, ends_at=T0).status_code == 422  # da adesso a un istante passato
    assert blocca(amb, az, h, az.s1, v, "incidente").status_code == 422
    assert (
        amb.client.post(
            amb.s(az, az.s1, "vehicles", v, "unavailability"),
            headers=h,
            json={"reason_code": "altro", "note": "x"},
        ).status_code
        == 422
    )
    # elenco del veicolo: anche le annullate, in ordine di inizio; dettaglio: solo correnti e future non annullate
    r = amb.client.get(amb.s(az, az.s1, "vehicles", v, "unavailability"), headers=h)
    assert [b["state"] for b in r.json()["items"]] == ["conclusa", "programmata", "annullata"]
    dettaglio = amb.client.get(amb.s(az, az.s1, "vehicles", v), headers=h).json()
    assert [b["id"] for b in dettaglio["unavailability"]] == [futura["id"]]
    assert [e["action"] for e in dettaglio["events"]] == [
        "creato", "indisponibilita_registrata", "indisponibilita_terminata", "indisponibilita_registrata",
        "indisponibilita_terminata", "indisponibilita_terminata", "indisponibilita_registrata",
        "indisponibilita_terminata", "indisponibilita_annullata",
    ]  # fmt: skip
    assert dettaglio["version"] == 1  # le indisponibilita non toccano la versione dell'anagrafica
    # finestre non valide: 422
    for query in (
        {"from": iso(T0)},
        finestra(T0 + GIORNO, T0),
        finestra(T0, T0 + 63 * GIORNO),
        {"available": "true"},
        {"from": "2030-01-07T08:00:00", "to": "2030-01-08T08:00:00"},  # senza fuso
    ):
        assert elenco(amb, az, h, az.s1, **query).status_code == 422, query
    # blocco di un altro veicolo: 404
    altro = veicolo(amb, az, h, az.s1, "V2", "EF456GH")
    assert termina(amb, az, h, az.s1, altro, futura["id"]).status_code == 404


def test_mezzo_immobilizzato_solo_guasto_adesso_e_senza_squadra_nessun_rientro(amb: Amb, az: Azienda) -> None:
    """W-VEH-005: le regole del corpo; con la squadra in giro vedi `test_scenari_api.py`."""
    _, h = direzione(amb, az, az.s1)
    v = veicolo(amb, az, h, az.s1, "V1", "AB123CD")

    def fermo(**x: Any) -> Any:
        return amb.client.post(amb.s(az, az.s1, "vehicles", v, "unavailability"), headers=h, json=x)

    assert fermo(reason_code="manutenzione", immobilized=True).status_code == 422
    assert fermo(reason_code="guasto", crew_return_at=iso(T0 + ORA)).status_code == 422
    r = fermo(reason_code="guasto", immobilized=True, starts_at=iso(T0 + ORA))
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "periodo_non_valido"
    r = fermo(reason_code="guasto", immobilized=True, crew_return_at=iso(T0))
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "rientro_squadra_non_valido"
    r = fermo(reason_code="guasto", immobilized=True)  # nessuno era in giro: basta il fermo
    assert r.status_code == 201 and r.json()["immobilized"] is True and r.json()["crew_return_at"] is None


def test_int_16_due_aziende_due_sedi_amministrativo_deny_operatore_404_uniforme(
    amb: Amb, az: Azienda, altra: Azienda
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
    v1 = veicolo(amb, az, ha, az.s1, "V1", "AB123CD")  # l'Amministrativo della sede crea
    v2 = veicolo(amb, az, hd2, az.s2, "V2", "EF456GH")
    v_altra = veicolo(amb, altra, h_altra, altra.s1, "V1", "AB123CD")  # stessa targa, altra azienda: ammessa
    assert [x["id"] for x in elenco(amb, az, ha, az.s1).json()["items"]] == [v1]  # solo la propria sede
    b1 = blocca(amb, az, ha, az.s1, v1, starts_at=T0 + GIORNO).json()["id"]
    b2 = blocca(amb, az, hd2, az.s2, v2, starts_at=T0 + GIORNO).json()["id"]
    b_altra = blocca(amb, altra, h_altra, altra.s1, v_altra, starts_at=T0 + GIORNO).json()["id"]
    # veicolo di un'altra sede o di un'altra azienda dal percorso della propria sede: 404 uniforme
    attesi = []
    for estraneo, blocco in ((v2, b2), (v_altra, b_altra), (str(uuid.uuid4()), b1)):
        for r in (
            amb.client.get(amb.s(az, az.s1, "vehicles", estraneo), headers=hd),
            amb.client.patch(
                amb.s(az, az.s1, "vehicles", estraneo), headers={**hd, **se(1)}, json={"status": "non_attivo"}
            ),
            blocca(amb, az, hd, az.s1, estraneo),
            amb.client.get(amb.s(az, az.s1, "vehicles", estraneo, "unavailability"), headers=hd),
            termina(amb, az, hd, az.s1, estraneo, blocco),
        ):
            attesi.append((r.status_code, r.json()["code"]))
    assert set(attesi) == {(404, attesi[0][1])}
    # veicolo proprio con il blocco di un veicolo di un'altra sede o azienda: 404, il blocco non cambia
    for blocco in (b2, b_altra):
        assert termina(amb, az, hd, az.s1, v1, blocco).status_code == 404
    assert (
        amb.client.get(amb.s(az, az.s2, "vehicles", v2), headers=hd2).json()["unavailability"][0]["state"]
        == "programmata"
    )
    # sede fuori ambito dell'Amministrativo: 404 dalla guardia; deny sulla sede e Operatore: 403
    assert elenco(amb, az, ha, az.s2).status_code in (404, 409)
    url = amb.s(az, az.s1, "vehicles", v1)
    prima = len(amb.eventi(az, "veicoli."))
    for h in (ha_deny, ho):  # tutte e 7 le rotte
        for r in (
            elenco(amb, az, h, az.s1),
            crea(amb, az, h, az.s1, "VX", "XX111XX"),
            amb.client.get(url, headers=h),
            amb.client.patch(url, headers={**h, **se(1)}, json={"status": "non_attivo"}),
            amb.client.get(url + "/unavailability", headers=h),
            blocca(amb, az, h, az.s1, v1),
            termina(amb, az, h, az.s1, v1, b1),
        ):
            assert r.status_code == 403, r.text
    # ogni negazione ha il suo audit: quelle dell'Amministrativo con deny dal servizio (`permesso_negato`),
    # quelle dell'Operatore dalla guardia di sede (ruolo fuori dall'hub), con l'operazione della rotta
    negati = [e for e in amb.eventi(az, "veicoli.")[prima:] if e[1] == "negato"]
    assert len(negati) == 7 and {e[2] for e in negati} == {"permesso_negato"}, negati
    guardia = [
        e for e in amb.eventi(az, sedi.A_PREFISSO_GUARDIA + "veicoli_") if e[2] == "ruolo_non_consentito"
    ]
    assert len(guardia) == 7 and {e[1] for e in guardia} == {"negato"}, guardia
    assert {e[0] for e in negati} == {
        "veicoli.elenco", "veicoli.crea", "veicoli.dettaglio", "veicoli.modifica", "veicoli.indisponibilita_elenco",
        "veicoli.indisponibilita_crea", "veicoli.indisponibilita_termina",
    }  # fmt: skip
    assert amb.client.get(url, headers=hd).json()["status"] == "attivo"  # nulla e cambiato
    assert {r[0] for r in amb.righe(az, "SELECT code FROM vehicle")} == {"V1", "V2"}
    # nessun veicolo di `az` nell'altra azienda e viceversa
    assert [x["id"] for x in elenco(amb, altra, h_altra, altra.s1).json()["items"]] == [v_altra]


def test_rifiuto_del_trigger_con_orologi_divergenti_e_409_mai_500(amb: Amb, az: Azienda) -> None:
    """Orologio dell'applicazione indietro di un'ora rispetto al database: l'inizio "adesso" dell'app e passato
    per il trigger (tolleranza 5 minuti), che rifiuta; la rotta risponde 409 `stato_cambiato`, nessuna riga."""
    amb.banco.orologio.ora = datetime.now(UTC) - ORA
    _, h = direzione(amb, az, az.s1)
    v = veicolo(amb, az, h, az.s1, "V1", "AB123CD")
    r = blocca(amb, az, h, az.s1, v, "guasto")
    assert r.status_code == 409, r.text
    assert amb.righe(az, "SELECT count(*) FROM vehicle_unavailability") == [(0,)]
    assert [e[0] for e in amb.eventi(az, "veicoli.indisponibilita_crea")] == ["veicoli.indisponibilita_crea"]


def test_codice_e_targa_assenti_da_log_audit_eventi_outbox_e_messaggi_d_errore(
    amb: Amb, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    _, h = direzione(amb, az, az.s1)
    r = crea(amb, az, h, az.s1, CODICE, TARGA)
    assert r.status_code == 201 and TARGA in r.text  # la risposta della rotta, e solo quella, li riporta
    v = r.json()["id"]
    url = amb.s(az, az.s1, "vehicles", v)
    risposte = [
        crea(amb, az, h, az.s1, CODICE, "XX111XX"),  # 409 codice
        crea(amb, az, h, az.s1, "ALTRO", TARGA),  # 409 targa
        crea(amb, az, h, az.s1, CODICE + "!", TARGA + "/"),  # 422
        amb.client.patch(url, headers={**h, **se(9)}, json={"plate": TARGA}),  # 412
        amb.client.patch(url, headers={**h, **se(1)}, json={"plate": TARGA + "##"}),  # 422
    ]
    assert [r.status_code for r in risposte] == [409, 409, 422, 412, 422]
    for r in risposte:
        assert TARGA.lower() not in r.text.lower() and CODICE.lower() not in r.text.lower(), r.text
    assert blocca(amb, az, h, az.s1, v, starts_at=T0 + GIORNO).status_code == 201
    assert amb.client.patch(url, headers={**h, **se(1)}, json={"status": "non_attivo"}).status_code == 200
    for tabella in ("security_audit_event", "vehicle_event", "vehicle_unavailability"):
        tutto = json.dumps(amb.righe(az, f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
        assert TARGA.lower() not in tutto.lower() and CODICE.lower() not in tutto.lower(), tabella
    with psycopg.connect(amb.owner) as c:
        for tabella in ("tec_outbox", "tec_job"):
            tutto = " ".join(str(r[0]) for r in c.execute(f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
            assert TARGA.lower() not in tutto.lower() and CODICE.lower() not in tutto.lower(), tabella
    azioni = {e[0] for e in amb.eventi(az, "veicoli.")}
    assert azioni >= {"veicoli.crea", "veicoli.modifica", "veicoli.indisponibilita_crea"}
    assert all(
        e[5] == "vehicle" and e[6] == PERMESSO_RISORSE
        for e in amb.eventi(az, "veicoli.")
        if e[1] == "consentito"
    )
    fuori = capfd.readouterr()
    tracce = (caplog.text + fuori.out + fuori.err).lower()
    assert TARGA.lower() not in tracce and CODICE.lower() not in tracce
    assert amb.righe(az, "SELECT code, plate_normalized FROM vehicle") == [(CODICE, TARGA)]
