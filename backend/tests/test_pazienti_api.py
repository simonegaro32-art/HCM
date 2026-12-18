"""Pazienti e domicilio (W-REQ-001, W-REQ-007, W-HUB-029; REQ-REQ-001, REQ-REQ-007, REQ-HUB-029; CA-REQ-001-01,
CA-REQ-007-01, CA-HUB-029-01; TV-REQ-001, GX-REQ-001, TV-REQ-007, GX-REQ-007, TV-HUB-029, GX-HUB-029; INT-16;
L12; DEC-88, DEC-89, DEC-90).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE, orologio finto del server. Provati:
creazione con i soli dati operativi (nessun campo clinico obbligatorio, campi clinici o anagrafici extra
rifiutati), omonimi segnalati e mai uniti, due aziende con lo stesso nome (GX-REQ-001: solo la propria visibile),
visibilita per sede (DEC-89), domicilio con coordinate e istruzioni, nuova versione senza riscrivere la vecchia
(TV-REQ-007), geocodifica finta deterministica (DEC-88), nessuno stato attivo/inattivo e categoria di
conservazione `paziente` senza regole (TV-HUB-029, GX-HUB-029), INT-16 con due aziende e due sedi (Direzione,
Amministrativo, Amministrativo con deny, Operatore negato, 404 uniforme), nome, telefono e indirizzo assenti da
log, audit, eventi, storico, outbox e messaggi d'errore (L12). La parte dell'operatore assegnato di GX-REQ-007
arriva con la visita (ondata 3). Dati sintetici: nomi e indirizzi inventati, coordinate artificiali."""
# ruff: noqa: E501 (righe lunghe di SQL e commenti nei test)

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine

from hcm_backend import conservazione, migrate, pazienti, sedi
from hcm_backend.config import Settings
from hcm_backend.db import sync_url
from hcm_backend.main import create_app
from tests import conservazione_ambiente as cons
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova
from tests.pazienti_ambiente import (
    CITTA,
    COGNOME,
    NOME,
    NOTE,
    PERMESSO_PAZIENTE,
    SENTINELLE,
    TELEFONO,
    VIA,
    corpo_paziente,
    domicilio,
    svuota_pazienti_di_prova,
)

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
    svuota_pazienti_di_prova(owner_dsn)
    cons.svuota_conservazione_di_prova(owner_dsn)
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


def direzione(amb: Amb, az: Azienda, sede: uuid.UUID) -> tuple[uuid.UUID, dict[str, str]]:
    d, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, sede)
    return d, h


def crea(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, **corpo: Any) -> Any:
    return amb.client.post(amb.s(az, sede, "patients"), headers=h, json=corpo_paziente(**corpo))


def paziente(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, **corpo: Any) -> dict[str, Any]:
    r = crea(amb, az, h, sede, **corpo)
    assert r.status_code == 201, r.text
    return dict(r.json())


def elenco(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, **query: Any) -> Any:
    return amb.client.get(amb.s(az, sede, "patients"), headers=h, params=query)


def ids(r: Any) -> list[str]:
    assert r.status_code == 200, r.text
    return [x["id"] for x in r.json()["items"]]


# --- TV-REQ-001 / GX-REQ-001 / CA-REQ-001-01 ----------------------------------------------------------


def test_tv_req_001_creare_un_paziente_con_i_soli_dati_operativi(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    r = crea(amb, az, h, az.s1)  # nessun dato clinico, nessun domicilio: basta l'anagrafica minima
    assert r.status_code == 201, r.text
    p = r.json()
    assert (p["first_name"], p["last_name"], p["phone"], p["version"]) == (NOME, COGNOME, TELEFONO, 1)
    assert p["address"] is None and p["homonym_ids"] == []
    assert r.headers["ETag"] == '"1"'
    assert r.headers["Location"].endswith(f"/sites/{az.s1}/patients/{p['id']}")
    d = amb.client.get(amb.s(az, az.s1, "patients", p["id"]), headers=h)
    assert d.status_code == 200 and d.json() == p
    # il contratto non ha campi clinici ne dati fuori da DEC-90, e nessuno stato (REQ-HUB-029)
    for extra in ("diagnosis", "therapy", "fiscal_code", "birth_date", "email", "status", "active", "notes"):
        r = crea(amb, az, h, az.s1, **{extra: "x"})
        assert r.status_code == 422, extra
    for campo in ("first_name", "last_name", "phone"):  # obbligatori; controllo positivo sopra
        corpo = corpo_paziente()
        del corpo[campo]
        assert amb.client.post(amb.s(az, az.s1, "patients"), headers=h, json=corpo).status_code == 422
    for cattivo in ({"phone": "abc"}, {"first_name": "   "}, {"last_name": "x" * 101}):
        assert crea(amb, az, h, az.s1, **cattivo).status_code == 422


def test_gx_req_001_omonimi_in_due_aziende_solo_la_propria_e_visibile(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, ha = direzione(amb, az, az.s1)
    _, hb = direzione(amb, altra, altra.s1)
    pa = paziente(amb, az, ha, az.s1)
    pb = paziente(amb, altra, hb, altra.s1)
    assert pa["id"] != pb["id"] and pb["homonym_ids"] == []  # l'altra azienda non vede l'omonimo
    assert ids(elenco(amb, az, ha, az.s1, q=COGNOME)) == [pa["id"]]
    assert ids(elenco(amb, altra, hb, altra.s1, q=COGNOME)) == [pb["id"]]
    # l'id dell'altra azienda sul proprio percorso e un id inesistente: 404 uniforme
    ignoto = amb.client.get(amb.s(az, az.s1, "patients", uuid.uuid4()), headers=ha)
    estraneo = amb.client.get(amb.s(az, az.s1, "patients", pb["id"]), headers=ha)

    def senza_cid(r: Any) -> dict[str, Any]:
        return {k: v for k, v in r.json().items() if k != "correlation_id"}

    assert ignoto.status_code == estraneo.status_code == 404 and senza_cid(ignoto) == senza_cid(estraneo)
    # e un percorso dell'altra azienda con la propria sessione non legge nulla
    assert amb.client.get(amb.s(altra, altra.s1, "patients", pb["id"]), headers=ha).status_code in (
        401,
        403,
        404,
    )


def test_omonimi_della_stessa_sede_sono_un_avviso_mai_un_rifiuto_ne_un_unione(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    primo = paziente(amb, az, h, az.s1)
    secondo = paziente(
        amb, az, h, az.s1, first_name=NOME.upper(), phone="055 0100999"
    )  # stesso nome, altro telefono
    assert secondo["id"] != primo["id"] and secondo["homonym_ids"] == [primo["id"]]
    dettaglio = amb.client.get(amb.s(az, az.s1, "patients", primo["id"]), headers=h).json()
    assert dettaglio["homonym_ids"] == [secondo["id"]]  # l'avviso e reciproco; nessuna fusione
    assert len(ids(elenco(amb, az, h, az.s1, q=COGNOME))) == 2
    assert amb.righe(az, "SELECT count(*) FROM patient") == [(2,)]


def test_un_omonimo_di_un_altra_sede_non_compare_nell_avviso(amb: Amb, az: Azienda) -> None:
    _, h1 = direzione(amb, az, az.s1)
    _, h2 = direzione(amb, az, az.s2)
    in_s2 = paziente(amb, az, h2, az.s2)
    in_s1 = paziente(amb, az, h1, az.s1)
    assert in_s1["homonym_ids"] == [], "l'omonimo della sede 2 non si rivela alla sede 1"
    assert in_s2["id"] not in amb.client.get(amb.s(az, az.s1, "patients", in_s1["id"]), headers=h1).text
    # controllo positivo: nella stessa sede l'omonimo compare
    altro_s1 = paziente(amb, az, h1, az.s1, phone="055 0100777")
    assert altro_s1["homonym_ids"] == [in_s1["id"]]


def test_ricerca_solo_nella_sede_corrente_paginata_e_senza_caratteri_speciali(amb: Amb, az: Azienda) -> None:
    _, h1 = direzione(amb, az, az.s1)
    _, h2 = direzione(amb, az, az.s2)
    nomi = [("Ada", "Alfieri"), ("Bea", "Bianchi"), ("Cleo", "Bianchi")]
    creati = [paziente(amb, az, h1, az.s1, first_name=n, last_name=c) for n, c in nomi]
    in_s2 = paziente(amb, az, h2, az.s2, first_name="Dino", last_name="Bianchi")
    # si ordina PRIMA di tutti i pazienti della sede 1: un cursore che lo usasse ripartirebbe dall'inizio
    prima_in_s2 = paziente(amb, az, h2, az.s2, first_name="Aaron", last_name="Abate")
    # DEC-89: la sede 2 non vede i pazienti della sede 1 e viceversa, anche se la stessa Direzione ha entrambe
    assert ids(elenco(amb, az, h1, az.s1)) == [c["id"] for c in creati]  # ordinati per cognome e nome
    assert ids(elenco(amb, az, h2, az.s2)) == [prima_in_s2["id"], in_s2["id"]]
    assert ids(elenco(amb, az, h1, az.s1, q="bianchi")) == [creati[1]["id"], creati[2]["id"]]
    assert ids(elenco(amb, az, h1, az.s1, q="bea bianchi")) == [creati[1]["id"]]  # ogni parola deve comparire
    assert (
        len(ids(elenco(amb, az, h1, az.s1, q=TELEFONO[-7:]))) == 3
    )  # il telefono si cerca (controllo positivo)
    assert ids(elenco(amb, az, h1, az.s1, q="0100123")) == []  # nessun telefono cosi
    assert ids(elenco(amb, az, h1, az.s1, q="%")) == []  # il carattere speciale non e un jolly
    assert ids(elenco(amb, az, h1, az.s1, q="_")) == []
    assert ids(elenco(amb, az, h1, az.s1, q="Dino")) == []  # un paziente dell'altra sede non si trova
    assert amb.client.get(amb.s(az, az.s1, "patients", in_s2["id"]), headers=h1).status_code == 404
    assert amb.client.get(amb.s(az, az.s2, "patients", in_s2["id"]), headers=h2).status_code == 200
    # paginazione: pagine da 2, cursore = id dell'ultimo, nessun duplicato e nessun salto
    p1 = elenco(amb, az, h1, az.s1, limit=2).json()
    assert [x["id"] for x in p1["items"]] == [creati[0]["id"], creati[1]["id"]] and p1[
        "next_cursor"
    ] == creati[1]["id"]
    p2 = elenco(amb, az, h1, az.s1, limit=2, cursor=p1["next_cursor"]).json()
    assert [x["id"] for x in p2["items"]] == [creati[2]["id"]] and p2["next_cursor"] is None
    # un cursore che non e un paziente visibile non rivela nulla: pagina vuota
    assert ids(elenco(amb, az, h1, az.s1, cursor=in_s2["id"])) == []
    assert ids(elenco(amb, az, h1, az.s1, cursor=prima_in_s2["id"])) == [], (
        "nessuna posizione da un'altra sede"
    )
    # controllo positivo: lo stesso cursore vale nella sua sede
    assert ids(elenco(amb, az, h2, az.s2, cursor=prima_in_s2["id"])) == [in_s2["id"]]
    for cattivo in ({"q": " "}, {"q": "a b c d e f"}, {"limit": 0}, {"cursor": "x"}):
        assert elenco(amb, az, h1, az.s1, **cattivo).status_code == 422, cattivo


def test_modifica_con_if_match_412_428_e_nessun_effetto_se_uguale(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    p = paziente(amb, az, h, az.s1)
    url = amb.s(az, az.s1, "patients", p["id"])
    assert amb.client.patch(url, headers=h, json={"first_name": "Bea"}).status_code == 428
    assert amb.client.patch(url, headers={**h, **se(7)}, json={"first_name": "Bea"}).status_code == 412
    assert amb.client.patch(url, headers={**h, **se(1)}, json={}).status_code == 422
    assert amb.client.patch(url, headers={**h, **se(1)}, json={"phone": None}).status_code == 422
    assert amb.client.patch(url, headers={**h, **se(1)}, json={"status": "inattivo"}).status_code == 422
    n_eventi = amb.righe(az, "SELECT count(*) FROM patient_event")
    r = amb.client.patch(url, headers={**h, **se(1)}, json={"first_name": NOME, "phone": TELEFONO})
    assert r.status_code == 200 and r.json()["version"] == 1  # stessi valori: nessuna scrittura
    assert amb.righe(az, "SELECT count(*) FROM patient_event") == n_eventi
    r = amb.client.patch(url, headers={**h, **se(1)}, json={"first_name": "Bea", "phone": "055 0100555"})
    assert r.status_code == 200 and r.json()["version"] == 2 and r.headers["ETag"] == '"2"'
    assert r.json()["first_name"] == "Bea" and r.json()["last_name"] == COGNOME
    assert (
        amb.client.patch(url, headers={**h, **se(1)}, json={"first_name": "Zoe"}).status_code == 412
    )  # obsoleta
    assert [e[0] for e in amb.righe(az, "SELECT action FROM patient_event ORDER BY created_at, id")] == [
        "creato",
        "anagrafica_modificata",
    ]


# --- TV-REQ-007 / GX-REQ-007 / CA-REQ-007-01 ---------------------------------------------------------


def test_tv_req_007_domicilio_con_coordinate_e_istruzioni_nuova_versione_senza_riscrivere(
    amb: Amb, az: Azienda
) -> None:
    _, h = direzione(amb, az, az.s1)
    p = paziente(amb, az, h, az.s1, address=domicilio())
    primo = p["address"]
    assert primo["current"] is True and primo["superseded_at"] is None
    assert primo["coordinates"] == {"east": 100.25, "north": 10.75} and primo["geocode_quality"] == "manuale"
    assert primo["access_notes"] == NOTE and primo["lift"] is False and primo["floor"] == "2"
    url = amb.s(az, az.s1, "patients", p["id"])
    # cambiare pin e note d'accesso: nuova versione del domicilio, la vecchia resta com'era
    nuovo = domicilio(
        coordinates={"east": 100.5, "north": 10.5}, access_notes="Portone laterale, rampa a destra"
    )
    r = amb.client.patch(url, headers={**h, **se(1)}, json={"address": nuovo})
    assert r.status_code == 200, r.text
    corrente = r.json()["address"]
    assert r.json()["version"] == 2 and corrente["id"] != primo["id"] and corrente["current"] is True
    assert (
        corrente["coordinates"] == {"east": 100.5, "north": 10.5}
        and "Portone laterale" in corrente["access_notes"]
    )
    storico = amb.client.get(url + "/addresses", headers=h).json()["items"]
    assert [x["id"] for x in storico] == [corrente["id"], primo["id"]]  # dal piu recente
    vecchio = storico[1]
    assert vecchio["current"] is False and vecchio["superseded_at"] is not None
    assert {k: vecchio[k] for k in ("street", "coordinates", "access_notes", "lift", "floor")} == {
        k: primo[k] for k in ("street", "coordinates", "access_notes", "lift", "floor")
    }  # la riga storica e identica a com'era
    assert (
        vecchio["effective_from"] == primo["effective_from"]
        and vecchio["superseded_at"] <= corrente["effective_from"]
    )
    # un domicilio identico al corrente non crea una versione ne un evento
    n = amb.righe(az, "SELECT count(*) FROM patient_address")
    r = amb.client.patch(url, headers={**h, **se(2)}, json={"address": nuovo})
    assert r.status_code == 200 and r.json()["version"] == 2
    assert amb.righe(az, "SELECT count(*) FROM patient_address") == n
    # un solo corrente nel database, due righe in tutto
    assert amb.righe(
        az, "SELECT count(*) FILTER (WHERE superseded_at IS NULL), count(*) FROM patient_address"
    ) == [(1, 2)]
    # paziente senza domicilio: il primo si registra con il PATCH
    q = paziente(amb, az, h, az.s1, first_name="Dora")
    assert amb.client.get(amb.s(az, az.s1, "patients", q["id"], "addresses"), headers=h).json() == {
        "items": []
    }
    r = amb.client.patch(
        amb.s(az, az.s1, "patients", q["id"]), headers={**h, **se(1)}, json={"address": domicilio()}
    )
    assert r.status_code == 200 and r.json()["address"]["current"] is True


def test_due_domicili_in_parallelo_un_solo_corrente_412_e_mai_500(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    for iniziale in (None, domicilio()):  # primo domicilio (nessun corrente) e sostituzione di uno esistente
        p = paziente(amb, az, h, az.s1, **({"address": iniziale} if iniziale else {}))
        url = amb.s(az, az.s1, "patients", p["id"])
        corpi = [
            domicilio(street="Via Prima Inventata", coordinates={"east": 100.1, "north": 10.1}),
            domicilio(street="Via Seconda Inventata", coordinates={"east": 100.2, "north": 10.2}),
        ]
        with ThreadPoolExecutor(max_workers=2) as pool:
            esiti = list(
                pool.map(
                    lambda c, u=url: amb.client.patch(u, headers={**h, **se(1)}, json={"address": c}), corpi
                )
            )
        assert sorted(r.status_code for r in esiti) == [200, 412], [r.text for r in esiti]
        vincente = next(r for r in esiti if r.status_code == 200).json()["address"]["street"]
        righe = amb.righe(
            az,
            "SELECT street FROM patient_address WHERE patient_id = %s AND superseded_at IS NULL",
            p["id"],
        )
        assert righe == [(vincente,)], "un solo domicilio corrente, quello del vincitore"
        totale = amb.righe(az, "SELECT count(*) FROM patient_address WHERE patient_id = %s", p["id"])
        assert totale == [(2 if iniziale else 1,)]
        # controllo positivo: con la versione nuova il secondo domicilio passa
        r = amb.client.patch(url, headers={**h, **se(2)}, json={"address": corpi[1]})
        assert r.status_code == 200 and r.json()["address"]["street"] == "Via Seconda Inventata"


def test_domicilio_non_valido_coordinate_qualita_e_note_lunghe(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    cattivi = [
        domicilio(access_notes="x" * 501),
        domicilio(access_notes="   "),
        domicilio(coordinates={"east": 181, "north": 10}),
        domicilio(coordinates={"east": 10, "north": -91}),
        domicilio(coordinates={"east": 10, "north": 10, "elevation": 3}),
        domicilio(coordinates=None, geocode_quality="alta"),
        domicilio(geocode_quality="ottima"),
        domicilio(street=""),
        domicilio(postal_code="!"),
        domicilio(contact_phone="ciao"),
        domicilio(latitude=1.0),
    ]
    for d in cattivi:
        assert crea(amb, az, h, az.s1, address=d).status_code == 422, d
    ok = [
        domicilio(access_notes="y" * 500),  # il limite esatto (DEC-90)
        domicilio(coordinates={"east": 180, "north": -90}, geocode_quality="media"),
        {"street": "Via Minima", "civic": "1", "city": "Cittanova"},  # solo i campi obbligatori
    ]
    for d in ok:
        r = crea(amb, az, h, az.s1, address=d, phone="055 0100" + str(len(d)))
        assert r.status_code == 201, (d, r.text)
    senza_coordinate = ok[2]
    r = crea(amb, az, h, az.s1, address=senza_coordinate)
    assert r.json()["address"]["coordinates"] is None and r.json()["address"]["geocode_quality"] is None


def test_geocodifica_finta_deterministica_sintetica_e_senza_scritture(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    url = amb.s(az, az.s1, "addresses", "geocode")
    corpo = {"street": VIA, "civic": "7", "city": CITTA}
    r1 = amb.client.post(url, headers=h, json=corpo)
    r2 = amb.client.post(url, headers=h, json=corpo)
    assert r1.status_code == 200, r1.text
    assert r1.json() == r2.json()  # stesso indirizzo, stessi candidati
    e = r1.json()
    assert e["provider"] == "finto" and e["synthetic"] is True
    assert [c["geocode_quality"] for c in e["candidates"]] == ["alta", "media", "bassa"]
    for c in e["candidates"]:
        assert (c["street"], c["city"]) == (VIA, CITTA)
        assert (
            100.0 <= c["coordinates"]["east"] <= 101.1 and 9.9 <= c["coordinates"]["north"] <= 11.0
        )  # zona artificiale
    altro = amb.client.post(url, headers=h, json={**corpo, "civic": "8"}).json()
    assert altro["candidates"][0]["coordinates"] != e["candidates"][0]["coordinates"]
    # un candidato scelto si salva cosi com'e, con la qualita dichiarata
    scelto = e["candidates"][1]
    r = crea(
        amb,
        az,
        h,
        az.s1,
        address=domicilio(coordinates=scelto["coordinates"], geocode_quality=scelto["geocode_quality"]),
    )
    assert r.json()["address"]["geocode_quality"] == "media"
    assert r.json()["address"]["coordinates"] == scelto["coordinates"]
    assert amb.righe(az, "SELECT count(*) FROM patient") == [(1,)]  # la geocodifica non ha scritto nulla
    assert amb.client.post(url, headers=h, json={**corpo, "city": ""}).status_code == 422
    assert amb.client.post(url, headers=h, json={**corpo, "provider": "google"}).status_code == 422


# --- TV-HUB-029 / GX-HUB-029 / CA-HUB-029-01 ---------------------------------------------------------


def test_tv_hub_029_nessuno_stato_attivo_inattivo_e_categoria_di_conservazione(
    amb: Amb, az: Azienda, retention_dsn: str
) -> None:
    _, h = direzione(amb, az, az.s1)
    p = paziente(amb, az, h, az.s1, address=domicilio())
    # nessuno stato, archivio o flag nel contratto, nelle risposte, nel modello
    campi = set(p) | set(p["address"]) | set(elenco(amb, az, h, az.s1).json()["items"][0])
    assert not {
        c for c in campi if c in {"status", "state", "active", "archived", "is_active", "deleted", "enabled"}
    }
    assert pazienti.CreaPaziente.model_fields.keys() == {"first_name", "last_name", "phone", "address"}
    colonne = {
        r[0]
        for r in amb.righe(
            az,
            "SELECT column_name FROM information_schema.columns WHERE table_name IN ('patient', 'patient_address', 'patient_site_access', 'patient_event')",
        )
    }
    assert not colonne & {"status", "state", "active", "archived", "is_active", "deleted", "enabled"} - {
        "revoked_at"
    }
    # la conservazione conosce la categoria `paziente`; senza regola si conserva sempre
    assert "paziente" in conservazione.CATEGORIE
    motore = create_engine(sync_url(retention_dsn), hide_parameters=True)
    try:
        esito = conservazione.applica(motore, az.id, cons.ORA)
        assert esito.per_categoria["paziente"].cancellati == 0
        assert amb.righe(az, "SELECT count(*) FROM patient") == [(1,)]
        # GX-HUB-029: anche con una regola FINTA scaduta e con un blocco `paziente` il paziente non si tocca
        # e l'anagrafica operativa resta consultabile (la cancellazione dei pazienti e dell'ondata 7)
        d, _ = amb.utente(az, D, [az.s1])
        cons.regola(amb.owner, az.id, "paziente", "cancella", giorni=1)
        cons.blocco(
            amb.owner, az.id, "paziente", uuid.UUID(p["id"]), d
        )  # il blocco della categoria e accettato
        esito = conservazione.applica(motore, az.id, cons.ORA)
        assert esito.per_categoria["paziente"].cancellati == 0
    finally:
        motore.dispose()
    assert amb.righe(az, "SELECT count(*) FROM patient") == [(1,)]
    assert amb.client.get(amb.s(az, az.s1, "patients", p["id"]), headers=h).status_code == 200
    # il ruolo di conservazione non ha alcun privilegio sulle tabelle dei pazienti (nessuna via laterale)
    with psycopg.connect(retention_dsn) as c:
        for tabella in ("patient", "patient_address", "patient_site_access", "patient_event"):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(f"SELECT count(*) FROM {tabella}")  # noqa: S608
            c.rollback()


# --- INT-16: due aziende, due sedi ---------------------------------------------------------------------


def test_int_16_due_aziende_due_sedi_amministrativo_deny_operatore_404_uniforme(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    d, hd = direzione(amb, az, az.s1)
    _, hd2 = direzione(amb, az, az.s2)
    _, h_altra = direzione(amb, altra, altra.s1)
    _, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    a_deny, ha_deny = amb.utente(az, A, [az.s1])
    amb.nega(az, a_deny, d, PERMESSO_PAZIENTE, az.s1)
    amb.sede(ha_deny, az.s1)
    _, ho = amb.utente(az, O, [az.s1])
    p1 = paziente(amb, az, ha, az.s1)["id"]  # l'Amministrativo della sede crea
    p2 = paziente(amb, az, hd2, az.s2, first_name="Dino")["id"]
    p_altra = paziente(amb, altra, h_altra, altra.s1)["id"]
    assert ids(elenco(amb, az, ha, az.s1)) == [p1]  # solo la propria sede
    # paziente di un'altra sede o di un'altra azienda dal percorso della propria sede: 404 uniforme
    attesi = []
    for estraneo in (p2, p_altra, str(uuid.uuid4())):
        url = amb.s(az, az.s1, "patients", estraneo)
        for r in (
            amb.client.get(url, headers=hd),
            amb.client.patch(url, headers={**hd, **se(1)}, json={"first_name": "Zoe"}),
            amb.client.get(url + "/addresses", headers=hd),
        ):
            attesi.append((r.status_code, r.json()["code"]))
    assert set(attesi) == {(404, attesi[0][1])}
    assert (
        amb.client.get(amb.s(az, az.s2, "patients", p2), headers=hd2).json()["first_name"] == "Dino"
    )  # controllo positivo
    # sede fuori ambito dell'Amministrativo: 404/409 dalla guardia; deny sulla sede e Operatore: 403
    assert elenco(amb, az, ha, az.s2).status_code in (404, 409)
    url = amb.s(az, az.s1, "patients", p1)
    prima = len(amb.eventi(az, "pazienti."))
    geocodifica = amb.s(az, az.s1, "addresses", "geocode")
    for h in (ha_deny, ho):  # tutte e 6 le rotte
        for r in (
            elenco(amb, az, h, az.s1),
            crea(amb, az, h, az.s1),
            amb.client.get(url, headers=h),
            amb.client.patch(url, headers={**h, **se(1)}, json={"first_name": "Zoe"}),
            amb.client.get(url + "/addresses", headers=h),
            amb.client.post(geocodifica, headers=h, json={"street": VIA, "civic": "1", "city": CITTA}),
        ):
            assert r.status_code == 403, r.text
    negati = [e for e in amb.eventi(az, "pazienti.")[prima:] if e[1] == "negato"]
    assert len(negati) == 6 and {e[2] for e in negati} == {"permesso_negato"}, negati
    guardia = [
        e for e in amb.eventi(az, sedi.A_PREFISSO_GUARDIA + "pazienti_") if e[2] == "ruolo_non_consentito"
    ]
    assert len(guardia) == 6 and {e[1] for e in guardia} == {"negato"}, guardia
    assert {e[0] for e in negati} == {
        "pazienti.elenco", "pazienti.crea", "pazienti.dettaglio", "pazienti.modifica", "pazienti.indirizzi",
        "pazienti.geocodifica",
    }  # fmt: skip
    assert amb.client.get(url, headers=hd).json()["first_name"] == NOME  # nulla e cambiato
    assert {r[0] for r in amb.righe(az, "SELECT first_name FROM patient")} == {NOME, "Dino"}
    # nessun paziente di `az` nell'altra azienda e viceversa
    assert ids(elenco(amb, altra, h_altra, altra.s1)) == [p_altra]
    # controllo positivo dell'Amministrativo autorizzato: scrive e legge sulla propria sede
    assert (
        amb.client.patch(url, headers={**ha, **se(1)}, json={"first_name": "Zoe"}).json()["first_name"]
        == "Zoe"
    )


def test_un_accesso_revocato_nasconde_il_paziente_alla_sede(amb: Amb, az: Azienda) -> None:
    d, h = direzione(amb, az, az.s1)
    p = paziente(amb, az, h, az.s1)
    url = amb.s(az, az.s1, "patients", p["id"])
    assert amb.client.get(url, headers=h).status_code == 200
    with psycopg.connect(
        amb.owner
    ) as c:  # la revoca la fanno le ondate successive (trasferimento): qui il proprietario
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE patient_site_access SET revoked_by = %s WHERE patient_id = %s", (d, p["id"]))
    for r in (
        amb.client.get(url, headers=h),
        amb.client.get(url + "/addresses", headers=h),
        amb.client.patch(url, headers={**h, **se(1)}, json={"first_name": "Zoe"}),
    ):
        assert r.status_code == 404
    assert ids(elenco(amb, az, h, az.s1)) == []


# --- Eventi, storico operativo e L12 -----------------------------------------------------------------


def test_eventi_e_storico_operativo_solo_con_codici_e_uuid(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    p = paziente(amb, az, h, az.s1, address=domicilio())
    url = amb.s(az, az.s1, "patients", p["id"])
    assert (
        amb.client.patch(
            url, headers={**h, **se(1)}, json={"last_name": "Nuovo", "address": domicilio(city="Altra")}
        ).status_code
        == 200
    )
    eventi = amb.righe(
        az, "SELECT action, site_id, address_id IS NOT NULL FROM patient_event ORDER BY created_at, id"
    )
    assert eventi == [
        ("creato", az.s1, False),
        ("domicilio_registrato", az.s1, True),
        ("anagrafica_modificata", az.s1, False),
        ("domicilio_registrato", az.s1, True),
    ]
    storico = amb.righe(
        az,
        "SELECT aggregate_type, aggregate_id, event_type, before_after_minimal, site_id FROM operational_history_event WHERE aggregate_type = 'paziente' ORDER BY occurred_at, id",
    )
    assert [s[2] for s in storico] == [
        "paziente.creato",
        "paziente.domicilio_registrato",
        "paziente.anagrafica_modificata",
        "paziente.domicilio_registrato",
    ]
    assert all((s[0], str(s[1]), s[3], s[4]) == ("paziente", p["id"], {}, az.s1) for s in storico)
    audit = [e for e in amb.eventi(az, "pazienti.") if e[1] == "consentito"]
    assert [e[0] for e in audit] == ["pazienti.crea", "pazienti.modifica"]
    assert all(e[5] == "patient" and e[6] == PERMESSO_PAZIENTE and e[3] == az.s1 for e in audit)


def test_nome_telefono_e_indirizzo_assenti_da_log_audit_eventi_storico_outbox_ed_errori(
    amb: Amb, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    _, h = direzione(amb, az, az.s1)
    r = crea(amb, az, h, az.s1, address=domicilio())
    assert (
        r.status_code == 201 and COGNOME in r.text and VIA in r.text
    )  # la risposta della rotta, e solo quella
    p = r.json()
    url = amb.s(az, az.s1, "patients", p["id"])
    risposte = [
        crea(amb, az, h, az.s1, phone="ciao" + TELEFONO),  # 422
        crea(amb, az, h, az.s1, address=domicilio(access_notes="x" * 600 + COGNOME)),  # 422
        crea(amb, az, h, az.s1, first_name=NOME, diagnosis=COGNOME),  # 422 campo clinico
        amb.client.patch(url, headers={**h, **se(9)}, json={"last_name": COGNOME + "x"}),  # 412
        amb.client.patch(url, headers=h, json={"last_name": COGNOME + "x"}),  # 428
        amb.client.get(amb.s(az, az.s1, "patients", uuid.uuid4()), headers=h),  # 404
        elenco(amb, az, h, az.s1, q=COGNOME + " " + NOME),  # ricerca: la query string non va nel log
        amb.client.post(
            amb.s(az, az.s1, "addresses", "geocode"),
            headers=h,
            json={"street": VIA, "civic": "1", "city": CITTA},
        ),
    ]
    assert [x.status_code for x in risposte] == [422, 422, 422, 412, 428, 404, 200, 200]
    for x in risposte[:6]:  # gli errori non riportano i valori ricevuti
        for s in SENTINELLE:
            assert s.lower() not in x.text.lower(), (s, x.text)
    assert (
        amb.client.patch(
            url, headers={**h, **se(1)}, json={"address": domicilio(street="Via Seconda Inventata")}
        ).status_code
        == 200
    )
    for tabella in ("security_audit_event", "patient_event", "operational_history_event", "security_alert"):
        tutto = json.dumps(amb.righe(az, f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
        for s in (*SENTINELLE, "Via Seconda Inventata"):
            assert s.lower() not in tutto.lower(), (tabella, s)
    with psycopg.connect(amb.owner) as c:
        for tabella in ("tec_outbox", "tec_job"):
            tutto = " ".join(str(r[0]) for r in c.execute(f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
            for s in SENTINELLE:
                assert s.lower() not in tutto.lower(), (tabella, s)
    fuori = capfd.readouterr()
    # il log del CLIENT di prova (httpx) scrive gli URL che il test stesso richiede: non e il log del server
    server = "\n".join(r.getMessage() for r in caplog.records if not r.name.startswith(("httpx", "httpcore")))
    tracce = (server + fuori.out + fuori.err).lower()
    assert "api.richiesta" in tracce and "patients" in tracce  # controllo positivo: il log di accesso c'e
    for s in (*SENTINELLE, "via seconda inventata"):
        assert s.lower() not in tracce, s
    # controllo positivo: i dati ci sono, nelle tabelle dei pazienti
    assert amb.righe(az, "SELECT first_name, last_name, phone FROM patient") == [(NOME, COGNOME, TELEFONO)]
    assert {e[0] for e in amb.eventi(az, "pazienti.") if e[1] == "consentito"} >= {
        "pazienti.crea",
        "pazienti.modifica",
    }
