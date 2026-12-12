"""Sede principale e trasferimenti (W-STA-002; REQ-STA-002, CA-STA-002-01, TV-STA-002, SC-03-03, BR-ORG-003, SV-05,
INT-09, L12).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE, orologio finto del server
(2030-01-07 08:00 UTC = 09:00 a Roma). Provati: trasferimento diretto e a richiesta (persona e figura) con
accettazione, rifiuto, ritiro, scadenza e inizio passato; l'operatore trasferito non e disponibile
all'origine e lo e alla destinazione (e viceversa dopo la fine, senza job); un operatore qualificato in
un'altra sede e non trasferito non e utilizzabile (SC-03-03); sovrapposizione 409; interaziendale rifiutato;
SV-05 su REST (`GET /me`), WebSocket (timer di confine, eventi per sede) e titolo offline (INT-09: titolo
della sede di origine revocato `scope` al reconnect, nessun titolo oltre il confine, ritorno senza job);
permessi e deny, 404 e 412 uniformi, accettazioni concorrenti, candidati con soli campi ammessi, nomi assenti
da audit, outbox, log ed errori (L12). Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di SQL e commenti nei test)

from __future__ import annotations

import concurrent.futures
import json
import logging
import time
import uuid
from collections.abc import Callable, Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import idoneita, migrate, sedi, trasferimenti
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import T0, Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, Banco, utente
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import COGNOME, NOME, PERMESSO_OPERATORI, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova

pytestmark = pytest.mark.db
ORIGINE_WEB = "https://hub.prova"
HANDSHAKE = "/api/v1/me/sync/handshake"
UA_ANDROID = "HCM-Android/1.0 (Linux; Android 14; Pixel 8) okhttp/4.12"
ORA = timedelta(hours=1)
GIORNO = timedelta(days=1)


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(
            database_url=app_dsn,
            environment="test",
            ticket_chiave=CHIAVE_TICKET,
            totp_chiave=CHIAVE_TOTP,
            origini_ws=(ORIGINE_WEB,),
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client)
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


def tra(**durata: float) -> datetime:
    return T0 + timedelta(**durata)


def iso(momento: datetime) -> str:
    return momento.astimezone(UTC).isoformat()


def periodo(da: datetime, a: datetime) -> dict[str, str]:
    return {"starts_at": iso(da), "ends_at": iso(a)}


def dir_su(amb: Amb, az: Azienda, sede: uuid.UUID) -> dict[str, str]:
    """Una Direzione con mandato su tutta l'azienda e `sede` come contesto (un account nuovo a ogni chiamata)."""
    _, h = amb.utente(az, D, [az.s1, az.s2])
    return amb.sede(h, sede)


def qualifica(amb: Amb, az: Azienda, h: dict[str, str], codice: str) -> str:
    r = amb.client.post(amb.t(az, "qualifications"), headers=h, json={"code": codice, "label": f"Q {codice}"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def prestazione(amb: Amb, az: Azienda, h: dict[str, str], codice: str, q: str) -> str:
    blocco = {"duration_s": 1800, "roles": [{"qualification_id": q, "count": 1}], "equipment": []}
    r = amb.client.post(
        amb.t(az, "services"), headers=h, json={"code": codice, "name": f"P {codice}", "revision": blocco}
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def operatore(
    amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, codice: str, *q: str, **extra: Any
) -> str:
    corpo = {"code": codice, "first_name": extra.pop("nome", "Nome"), "last_name": "Cognome", **extra}
    r = amb.client.post(amb.s(az, sede, "operators"), headers=h, json=corpo)
    assert r.status_code == 201, r.text
    op = str(r.json()["operator"]["id"])
    if q:
        r = amb.client.put(
            amb.s(az, sede, "operators", op, "qualifications"),
            headers={**h, **se(1)},
            json={"qualification_ids": list(q)},
        )
        assert r.status_code == 200, r.text
    return op


def con_account(
    amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, codice: str, *q: str
) -> tuple[str, uuid.UUID, str]:
    """Operatore della sede con un account Operatore (ambito = la sede) gia collegato: (id, account, username)."""
    op = operatore(amb, az, h, sede, codice, *q)
    conto, nome = utente(amb.owner, az, ruolo=O, sedi=[sede])
    versione = amb.client.get(amb.s(az, sede, "operators", op), headers=h).json()["version"]
    r = amb.client.post(
        amb.s(az, sede, "operators", op, "account"),
        headers={**h, **se(versione)},
        json={"account_id": str(conto)},
    )
    assert r.status_code == 200, r.text
    return op, conto, nome


def assegna(
    amb: Amb,
    az: Azienda,
    h: dict[str, str],
    sede: uuid.UUID,
    op: str,
    dest: uuid.UUID,
    da: datetime,
    a: datetime,
) -> Any:
    return amb.client.post(
        amb.s(az, sede, "operators", op, "site-assignments"),
        headers=h,
        json={"destination_site_id": str(dest), **periodo(da, a)},
    )


def termina(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, op: str, ass: str, v: int) -> Any:
    return amb.client.post(
        amb.s(az, sede, "operators", op, "site-assignments", ass, "end"), headers={**h, **se(v)}
    )


def richiedi(
    amb: Amb, az: Azienda, h: dict[str, str], dest: uuid.UUID, origine: uuid.UUID, da: datetime, a: datetime,
    **chi: str,
) -> Any:  # fmt: skip
    return amb.client.post(
        amb.s(az, dest, "transfer-requests"),
        headers=h,
        json={"origin_site_id": str(origine), **periodo(da, a), **chi},
    )


def decidi(
    amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, rid: str, azione: str, v: int, **corpo: str
) -> Any:
    return amb.client.post(
        amb.s(az, sede, "transfer-requests", rid, azione), headers={**h, **se(v)}, json=corpo or None
    )


def idonei(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, **filtri: str) -> set[str]:
    r = amb.client.get(amb.s(az, sede, "operators"), headers=h, params=filtri)
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()["items"]}


def sedi_operatore(amb: Amb, az: Azienda, nome: str) -> list[str]:
    """`GET /me` con un accesso NUOVO (il ticket vive 15 minuti): l'ambito effettivo dell'Operatore."""
    r = amb.client.get("/api/v1/me", headers=amb.accesso(az, nome))
    assert r.status_code == 200, r.text
    return sorted(r.json()["site_ids"])


def conteggio(amb: Amb, az: Azienda) -> dict[str, int]:
    return {
        t: int(amb.righe(az, f"SELECT count(*) FROM {t}")[0][0])  # noqa: S608
        for t in ("operator_site_assignment", "operator_transfer_request", "tec_outbox")
    }


# --- TV-STA-002 / CA-STA-002-01 / SC-03-03 / BR-ORG-003 -----


def test_tv_sta_002_trasferito_non_disponibile_all_origine_disponibile_alla_destinazione_e_ritorno(
    amb: Amb, az: Azienda
) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    inf = qualifica(amb, az, h1, "INF")
    p = prestazione(amb, az, h1, "P1", inf)
    x, conto, nome = con_account(amb, az, h1, az.s1, "M001", inf)
    # SC-03-03: qualificato in un'altra sede e NON trasferito: non utilizzabile, nessun automatismo multisede
    assert idonei(amb, az, h1, az.s1, service_id=p) == {x}
    assert idonei(amb, az, h2, az.s2, service_id=p) == set()
    assert idonei(amb, az, h2, az.s2) == set()
    assert amb.client.get(amb.s(az, az.s2, "operators", x), headers=h2).status_code == 404
    assert sedi_operatore(amb, az, nome) == [str(az.s1)]
    # trasferimento diretto dall'origine, a partire da un'ora, per due giorni
    r = assegna(amb, az, h1, az.s1, x, az.s2, tra(hours=1), tra(days=2))
    assert r.status_code == 201, r.text
    ass = r.json()
    assert r.headers["etag"] == '"1"' and ass["state"] == "programmata" and ass["version"] == 1
    assert (ass["origin_site_id"], ass["destination_site_id"]) == (str(az.s1), str(az.s2))
    # prima dell'inizio: ancora all'origine
    assert idonei(amb, az, h1, az.s1, service_id=p) == {x}
    assert sedi_operatore(amb, az, nome) == [str(az.s1)]
    # durante: non disponibile all'origine (CA-STA-002-01), disponibile alla destinazione, ambito = destinazione
    amb.banco.avanza(hours=2)
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    assert idonei(amb, az, h1, az.s1, service_id=p) == set()
    assert idonei(amb, az, h2, az.s2, service_id=p) == {x}
    assert sedi_operatore(amb, az, nome) == [str(az.s2)]
    # l'elenco senza idoneita: l'origine lo vede marcato `out`, la destinazione `in` (sede effettiva s2)
    voce_o = next(v for v in amb.client.get(amb.s(az, az.s1, "operators"), headers=h1).json()["items"])
    voce_d = next(v for v in amb.client.get(amb.s(az, az.s2, "operators"), headers=h2).json()["items"])
    assert (voce_o["transfer"], voce_o["effective_site_id"]) == ("out", str(az.s2))
    assert (voce_d["transfer"], voce_d["effective_site_id"]) == ("in", str(az.s2))
    assert voce_d["account_id"] is None and voce_o["account_id"] == str(
        conto
    )  # il conto non esce dall'origine
    # un altro giorno: il giorno 8 (00:00 locale) e dentro il periodo, il giorno 12 e dopo la fine
    assert idonei(amb, az, h2, az.s2, service_id=p, on="2030-01-08") == {x}
    assert idonei(amb, az, h1, az.s1, service_id=p, on="2030-01-08") == set()
    assert idonei(amb, az, h1, az.s1, service_id=p, on="2030-01-12") == {x}
    assert idonei(amb, az, h2, az.s2, service_id=p, on="2030-01-12") == set()
    # la destinazione legge il dettaglio in SOLA LETTURA (niente eventi ne account); non scrive
    r = amb.client.get(amb.s(az, az.s2, "operators", x), headers=h2)
    assert r.status_code == 200 and r.json()["events"] == [] and r.json()["account_id"] is None
    v = r.json()["version"]
    assert amb.client.get(amb.s(az, az.s1, "operators", x), headers=h1).json()["events"] != []
    chiamate: tuple[Callable[[], Any], ...] = (
        lambda: amb.client.patch(
            amb.s(az, az.s2, "operators", x), headers={**h2, **se(v)}, json={"first_name": "Altro"}
        ),
        lambda: amb.client.put(
            amb.s(az, az.s2, "operators", x, "qualifications"),
            headers={**h2, **se(v)},
            json={"qualification_ids": []},
        ),
        lambda: amb.client.post(
            amb.s(az, az.s2, "operators", x, "account"),
            headers={**h2, **se(v)},
            json={"account_id": str(conto)},
        ),
    )
    for chiama in chiamate:
        assert chiama().status_code == 404
    # ritorno AUTOMATICO alla sede principale dopo la fine: nessun job, nessuna revisione di autenticazione
    revisione = amb.righe(az, "SELECT auth_revision FROM account WHERE id = %s", conto)
    amb.banco.avanza(days=3)
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    assert sedi_operatore(amb, az, nome) == [str(az.s1)]
    assert idonei(amb, az, h1, az.s1, service_id=p) == {x}
    assert idonei(amb, az, h2, az.s2, service_id=p) == set()
    assert amb.client.get(amb.s(az, az.s2, "operators", x), headers=h2).status_code == 404
    assert amb.righe(az, "SELECT auth_revision FROM account WHERE id = %s", conto) == revisione
    assert amb.righe(az, "SELECT count(*) FROM tec_job")[0][0] == 0
    # lo storico delle assegnazioni resta e lo legge l'ORIGINE (sede principale): conclusa
    r = amb.client.get(amb.s(az, az.s1, "operators", x, "site-assignments"), headers=h1)
    assert [(i["id"], i["state"]) for i in r.json()["items"]] == [(ass["id"], "conclusa")]
    # la DESTINAZIONE, dopo la fine, non vede piu ne l'operatore ne lo storico: 404 uniforme (come inesistente)
    assert amb.client.get(amb.s(az, az.s2, "operators", x, "site-assignments"), headers=h2).status_code == 404
    assert amb.client.get(amb.s(az, az.s2, "operators", x), headers=h2).status_code == 404


def test_sovrapposizione_409_e_periodi_adiacenti_ammessi_bt_org_003(amb: Amb, az: Azienda) -> None:
    h1 = dir_su(amb, az, az.s1)
    x = operatore(amb, az, h1, az.s1, "M001")
    assert assegna(amb, az, h1, az.s1, x, az.s2, tra(days=1), tra(days=3)).status_code == 201
    prima = conteggio(amb, az)
    for da, a in ((tra(days=2), tra(days=4)), (tra(days=1), tra(days=3)), (tra(hours=12), tra(days=2))):
        r = assegna(amb, az, h1, az.s1, x, az.s2, da, a)
        assert r.status_code == 409 and r.json()["code"] == "periodo_sovrapposto", (da, a)
    assert conteggio(amb, az) == prima
    # estremo finale ESCLUSO: l'assegnazione che inizia quando l'altra finisce e ammessa
    assert assegna(amb, az, h1, az.s1, x, az.s2, tra(days=3), tra(days=4)).status_code == 201
    # un altro operatore non e toccato
    y = operatore(amb, az, h1, az.s1, "M002")
    assert assegna(amb, az, h1, az.s1, y, az.s2, tra(days=1), tra(days=3)).status_code == 201
    negati = {e[2] for e in amb.eventi(az, "trasferimenti.") if e[1] == "negato"}
    assert negati == {"periodo_sovrapposto"}


def test_diretto_negativi_senza_effetti_e_interaziendale_rifiutato(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    d, h1 = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h1, az.s1)
    x = operatore(amb, az, h1, az.s1, "M001")
    inattivo = operatore(amb, az, h1, az.s1, "M002")
    v = amb.client.get(amb.s(az, az.s1, "operators", inattivo), headers=h1).json()["version"]
    r = amb.client.patch(
        amb.s(az, az.s1, "operators", inattivo),
        headers={**h1, **se(v)},
        json={"status": "non_attivo", "reason_code": "altro"},
    )
    assert r.status_code == 200
    prima = conteggio(amb, az)
    # sede di destinazione di un'altra azienda: rifiutata in API (403 uniforme come per una sede inesistente)
    for dest in (altra.s1, uuid.uuid4()):
        r = assegna(amb, az, h1, az.s1, x, dest, tra(days=1), tra(days=2))
        assert r.status_code == 403, r.text
    # stessa sede, fine passata o prima dell'inizio, operatore non attivo, operatore di un'altra sede o azienda
    assert assegna(amb, az, h1, az.s1, x, az.s1, tra(days=1), tra(days=2)).status_code == 422
    assert assegna(amb, az, h1, az.s1, x, az.s2, tra(days=-2), tra(days=-1)).status_code == 422
    assert assegna(amb, az, h1, az.s1, x, az.s2, tra(days=2), tra(days=1)).status_code == 422
    r = assegna(amb, az, h1, az.s1, inattivo, az.s2, tra(days=1), tra(days=2))
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "operator_id", "code": "operatore_non_idoneo"}
    ]
    for corpo in (
        {"destination_site_id": str(az.s2), "starts_at": iso(tra(days=1))},  # fine obbligatoria
        {
            "destination_site_id": str(az.s2),
            "starts_at": "2030-01-08T10:00:00",
            "ends_at": "2030-01-09T10:00:00",
        },
        {"destination_site_id": str(az.s2), **periodo(tra(days=1), tra(days=2)), "kind": "definitivo"},
    ):
        r = amb.client.post(amb.s(az, az.s1, "operators", x, "site-assignments"), headers=h1, json=corpo)
        assert r.status_code == 422, corpo
    h2 = dir_su(amb, az, az.s2)
    assert (
        assegna(amb, az, h2, az.s2, x, az.s1, tra(days=1), tra(days=2)).status_code == 404
    )  # non della sede
    assert assegna(amb, az, h1, az.s1, str(uuid.uuid4()), az.s2, tra(days=1), tra(days=2)).status_code == 404
    assert conteggio(amb, az) == prima
    # l'operatore di un'altra azienda e come inesistente (404 sul percorso della propria azienda)
    _, hb = amb.utente(altra, D, [altra.s1, altra.s2])
    amb.sede(hb, altra.s1)
    xb = operatore(amb, altra, hb, altra.s1, "M001")
    assert assegna(amb, az, h1, az.s1, xb, az.s2, tra(days=1), tra(days=2)).status_code == 404
    assert amb.righe(altra, "SELECT count(*) FROM operator_site_assignment")[0][0] == 0
    # positivo di controllo: il trasferimento valido funziona
    assert assegna(amb, az, h1, az.s1, x, az.s2, tra(days=1), tra(days=2)).status_code == 201
    assert d


def test_diretto_richiede_per_029_su_entrambe_le_sedi_403_senza_effetti(amb: Amb, az: Azienda) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, az.s1)
    x = operatore(amb, az, hd, az.s1, "M001")
    _, solo_s1 = amb.utente(az, A, [az.s1])  # scope solo s1: la destinazione e fuori dall'ambito
    amb.sede(solo_s1, az.s1)
    a_due, due_sedi = amb.utente(az, A, [az.s1, az.s2])
    amb.sede(due_sedi, az.s1)
    amb.nega(az, a_due, d, PERMESSO_OPERATORI, az.s2)  # deny SOLO sulla destinazione
    a_origine, deny_origine = amb.utente(az, A, [az.s1, az.s2])
    amb.nega(az, a_origine, d, PERMESSO_OPERATORI, az.s1)  # deny sull'origine
    amb.sede(deny_origine, az.s1)
    _, ho = amb.utente(az, O, [az.s1])
    prima = conteggio(amb, az)
    for h in (solo_s1, due_sedi, deny_origine, ho):
        assert assegna(amb, az, h, az.s1, x, az.s2, tra(days=1), tra(days=2)).status_code == 403
    assert conteggio(amb, az) == prima
    assert ("negato", "permesso_negato") in {
        (e[1], e[2]) for e in amb.eventi(az, "trasferimenti.assegnazione_crea")
    }
    # positivo di controllo: un Amministrativo con entrambe le sedi consentite trasferisce
    _, ok = amb.utente(az, A, [az.s1, az.s2])
    amb.sede(ok, az.s1)
    assert assegna(amb, az, ok, az.s1, x, az.s2, tra(days=1), tra(days=2)).status_code == 201


# --- richieste: persona, figura, accettazione, rifiuto, ritiro, scadenza -----


def test_richiesta_per_persona_accettata_crea_l_assegnazione_nella_stessa_transazione(
    amb: Amb, az: Azienda
) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    x, _, nome = con_account(amb, az, h1, az.s1, "M001")
    r = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=x)
    assert r.status_code == 201, r.text
    rich = r.json()
    assert r.headers["etag"] == '"1"' and rich["state"] == "in_attesa" and rich["operator_id"] == x
    assert rich["qualification_id"] is None and rich["assignment_id"] is None
    # in arrivo all'origine, in uscita dalla destinazione; mai nella sede estranea
    assert [
        i["id"]
        for i in amb.client.get(
            amb.s(az, az.s1, "transfer-requests"), headers=h1, params={"direction": "in"}
        ).json()["items"]
    ] == [rich["id"]]
    assert (
        amb.client.get(amb.s(az, az.s1, "transfer-requests"), headers=h1, params={"direction": "out"}).json()[
            "items"
        ]
        == []
    )
    assert [
        i["id"]
        for i in amb.client.get(
            amb.s(az, az.s2, "transfer-requests"), headers=h2, params={"direction": "out"}
        ).json()["items"]
    ] == [rich["id"]]
    # la destinazione non accetta (non decide su se stessa): 404 uniforme; l'origine non ritira
    assert decidi(amb, az, h2, az.s2, rich["id"], "accept", 1).status_code == 404
    assert decidi(amb, az, h2, az.s2, rich["id"], "reject", 1).status_code == 404
    assert decidi(amb, az, h1, az.s1, rich["id"], "withdraw", 1).status_code == 404
    # If-Match: assente 428, diversa 412; nessun effetto
    url = amb.s(az, az.s1, "transfer-requests", rich["id"], "accept")
    assert amb.client.post(url, headers=h1).status_code == 428
    assert decidi(amb, az, h1, az.s1, rich["id"], "accept", 7).status_code == 412
    assert amb.righe(az, "SELECT count(*) FROM operator_site_assignment")[0][0] == 0
    # la richiesta di persona non ammette `operator_id` nel corpo
    assert decidi(amb, az, h1, az.s1, rich["id"], "accept", 1, operator_id=x).status_code == 422
    r = decidi(amb, az, h1, az.s1, rich["id"], "accept", 1)
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert r.headers["etag"] == '"2"' and corpo["request"]["state"] == "accettata"
    assert corpo["request"]["assignment_id"] == corpo["assignment"]["id"]
    assert corpo["assignment"]["request_id"] == rich["id"] and corpo["assignment"]["operator_id"] == x
    assert corpo["assignment"]["state"] == "programmata"
    # stato finale: 409 transizione_non_valida (con la versione giusta) per ogni decisione
    for azione in ("accept", "reject"):
        r = decidi(amb, az, h1, az.s1, rich["id"], azione, 2)
        assert r.status_code == 409 and r.json()["code"] == "transizione_non_valida"
    assert decidi(amb, az, h2, az.s2, rich["id"], "withdraw", 2).status_code == 409
    assert amb.righe(az, "SELECT count(*) FROM operator_site_assignment")[0][0] == 1
    # effetto: durante l'assegnazione l'Operatore e alla destinazione
    amb.banco.avanza(days=1, hours=1)
    assert sedi_operatore(amb, az, nome) == [str(az.s2)]
    # outbox su origine e destinazione con soli id e versione
    righe = amb.righe(az, "SELECT tipo, ambito, payload::text FROM tec_outbox ORDER BY id")
    assert {(t, a) for t, a, _ in righe if t == "trasferimento_richiesta_accettata"} == {
        ("trasferimento_richiesta_accettata", f"site:{az.s1}"),
        ("trasferimento_richiesta_accettata", f"site:{az.s2}"),
    }
    assert all(set(json.loads(p)) == {"versione"} for _, _, p in righe)


def test_rifiuto_e_ritiro_senza_motivo_stati_finali_e_scadenza_calcolata(amb: Amb, az: Azienda) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    x, y, z = (operatore(amb, az, h1, az.s1, c) for c in ("M001", "M002", "M003"))
    rifiutata = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=x).json()
    ritirata = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=y).json()
    breve = richiedi(amb, az, h2, az.s2, az.s1, tra(minutes=1), tra(minutes=10), operator_id=z).json()
    r = decidi(amb, az, h1, az.s1, rifiutata["id"], "reject", 1)
    assert r.status_code == 200 and r.json()["state"] == "rifiutata" and r.json()["version"] == 2
    assert r.json()["decided_by"] is not None and r.json()["assignment_id"] is None
    # la destinazione ritira la propria; l'origine non puo
    r = decidi(amb, az, h2, az.s2, ritirata["id"], "withdraw", 1)
    assert r.status_code == 200 and r.json()["state"] == "ritirata"
    for rich, azione, sede, h in (
        (rifiutata, "accept", az.s1, h1),
        (ritirata, "accept", az.s1, h1),
        (ritirata, "reject", az.s1, h1),
        (rifiutata, "withdraw", az.s2, h2),
    ):
        r = decidi(amb, az, h, sede, rich["id"], azione, 2)
        assert r.status_code == 409 and r.json()["code"] == "transizione_non_valida", (rich["id"], azione)
    # nessuna assegnazione dai rifiuti e dai ritiri
    assert amb.righe(az, "SELECT count(*) FROM operator_site_assignment")[0][0] == 0
    # scaduta: calcolata dal periodo, mai scritta; ogni decisione e 409 `richiesta_scaduta`
    amb.banco.avanza(minutes=11)
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    for azione, sede, h in (("accept", az.s1, h1), ("reject", az.s1, h1), ("withdraw", az.s2, h2)):
        r = decidi(amb, az, h, sede, breve["id"], azione, 1)
        assert r.status_code == 409 and r.json()["code"] == "richiesta_scaduta", azione
    assert amb.righe(
        az, "SELECT state FROM operator_transfer_request WHERE id = %s", uuid.UUID(breve["id"])
    ) == [("in_attesa",)]
    elenco = amb.client.get(amb.s(az, az.s1, "transfer-requests"), headers=h1).json()["items"]
    assert {i["id"]: i["state"] for i in elenco} == {
        rifiutata["id"]: "rifiutata",
        ritirata["id"]: "ritirata",
        breve["id"]: "scaduta",
    }
    solo = amb.client.get(amb.s(az, az.s1, "transfer-requests"), headers=h1, params={"state": "scaduta"})
    assert [i["id"] for i in solo.json()["items"]] == [breve["id"]]
    assert (
        amb.client.get(
            amb.s(az, az.s1, "transfer-requests"), headers=h1, params={"state": "in_attesa"}
        ).json()["items"]
        == []
    )
    assert (
        amb.client.get(amb.s(az, az.s1, "transfer-requests"), headers=h1, params={"state": "boh"}).status_code
        == 422
    )


def test_inizio_passato_l_assegnazione_parte_dall_accettazione_con_audit(amb: Amb, az: Azienda) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    x = operatore(amb, az, h1, az.s1, "M001")
    rich = richiedi(amb, az, h2, az.s2, az.s1, tra(days=-1), tra(days=2), operator_id=x).json()
    amb.banco.avanza(hours=3)
    h1 = dir_su(amb, az, az.s1)
    r = decidi(amb, az, h1, az.s1, rich["id"], "accept", 1)
    assert r.status_code == 200, r.text
    ass = r.json()["assignment"]
    assert datetime.fromisoformat(ass["starts_at"]) == tra(hours=3) and ass["state"] == "in_corso"
    assert datetime.fromisoformat(r.json()["request"]["starts_at"]) == tra(
        days=-1
    )  # la richiesta resta com'era
    ev = [e for e in amb.eventi(az, "trasferimenti.richiesta_accetta") if e[1] == "consentito"]
    assert [e[2] for e in ev] == ["inizio_dall_accettazione"]
    # il diretto con inizio passato: stessa regola
    y = operatore(amb, az, h1, az.s1, "M002")
    r = assegna(amb, az, h1, az.s1, y, az.s2, tra(days=-1), tra(days=2))
    assert r.status_code == 201 and datetime.fromisoformat(r.json()["starts_at"]) == tra(hours=3)
    ev = [e for e in amb.eventi(az, "trasferimenti.assegnazione_crea") if e[1] == "consentito"]
    assert [e[2] for e in ev] == ["inizio_da_adesso"]  # motivo distinto dall'accettazione


def test_richiesta_per_figura_l_origine_sceglie_un_operatore_idoneo_per_tutto_il_periodo(
    amb: Amb, az: Azienda
) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    inf, oss = qualifica(amb, az, h1, "INF"), qualifica(amb, az, h1, "OSS")
    ok = operatore(amb, az, h1, az.s1, "M001", inf)
    senza = operatore(amb, az, h1, az.s1, "M002", oss)
    a_termine = operatore(amb, az, h1, az.s1, "M003", inf)
    altra_sede = operatore(amb, az, h2, az.s2, "M004", inf)
    non_attivo = operatore(amb, az, h1, az.s1, "M005", inf)
    v = amb.client.get(amb.s(az, az.s1, "operators", non_attivo), headers=h1).json()["version"]
    assert (
        amb.client.patch(
            amb.s(az, az.s1, "operators", non_attivo),
            headers={**h1, **se(v)},
            json={"status": "non_attivo", "reason_code": "altro"},
        ).status_code
        == 200
    )
    # la qualifica di `a_termine` si chiude il 2030-01-10 (estremo finale escluso): copre fino al giorno 9
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE operator_qualification SET valid_to = '2030-01-10', closed_by = created_by WHERE operator_id = %s",
            (a_termine,),
        )
    lungo = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=5), qualification_id=inf).json()
    assert lungo["operator_id"] is None and lungo["qualification_id"] == inf
    prima = conteggio(amb, az)
    # senza `operator_id` (figura), con un operatore senza la qualifica, non attivo, di un'altra sede,
    # inesistente o con la qualifica che finisce prima della fine del periodo: 422 uguale, nessun effetto
    for corpo in (
        {},
        {"operator_id": senza},
        {"operator_id": non_attivo},
        {"operator_id": altra_sede},
        {"operator_id": str(uuid.uuid4())},
        {"operator_id": a_termine},
    ):
        r = decidi(amb, az, h1, az.s1, lungo["id"], "accept", 1, **corpo)
        assert r.status_code == 422, (corpo, r.text)
        assert r.json()["field_errors"] == [{"field": "operator_id", "code": "operatore_non_idoneo"}]
    assert conteggio(amb, az) == prima
    assert amb.righe(
        az, "SELECT state FROM operator_transfer_request WHERE id = %s", uuid.UUID(lungo["id"])
    ) == [("in_attesa",)]
    # un periodo piu corto, interamente coperto, e accettato per `a_termine`
    corto = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), qualification_id=inf).json()
    r = decidi(amb, az, h1, az.s1, corto["id"], "accept", 1, operator_id=a_termine)
    assert r.status_code == 200, r.text
    assert r.json()["assignment"]["operator_id"] == a_termine and r.json()["request"]["operator_id"] is None
    # la richiesta lunga e accettata per un altro operatore, libero e coperto per tutto il periodo
    r = decidi(amb, az, h1, az.s1, lungo["id"], "accept", 1, operator_id=ok)
    assert r.status_code == 200, r.text
    # la qualifica deve esistere ed essere attiva: inesistente, di un'altra azienda o disattivata -> 422
    r = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), qualification_id=str(uuid.uuid4()))
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "qualifica_non_disponibile"


def test_periodo_coperto_confini_delle_associazioni_con_l_oracolo_di_idoneita() -> None:
    q, altra = uuid.uuid4(), uuid.uuid4()
    roma = ZoneInfo("Europe/Rome")

    def profilo(
        *assoc: tuple[uuid.UUID, date, date | None], attivo: bool = True
    ) -> idoneita.ProfiloOperatore:
        return idoneita.ProfiloOperatore(
            uuid.uuid4(), attivo, tuple(idoneita.QualificaOperatore(a, da, a_) for a, da, a_ in assoc)
        )

    inizio, fine = datetime(2030, 1, 8, 8, tzinfo=UTC), datetime(2030, 1, 10, 8, tzinfo=UTC)
    aperta = profilo((q, date(2030, 1, 1), None))
    assert trasferimenti.periodo_coperto(aperta, q, inizio, fine, roma)
    assert not trasferimenti.periodo_coperto(aperta, altra, inizio, fine, roma)
    # chiusa il 10 (estremo escluso): copre fino al giorno 9. Un periodo che arriva alle 08:00 locali del 10 no;
    # uno che finisce a mezzanotte locale del 10 (23:00 UTC del 9, estremo escluso) si
    chiusa = profilo((q, date(2030, 1, 1), date(2030, 1, 10)))
    assert not trasferimenti.periodo_coperto(chiusa, q, inizio, datetime(2030, 1, 10, 7, tzinfo=UTC), roma)
    assert not trasferimenti.periodo_coperto(chiusa, q, inizio, fine, roma)
    assert trasferimenti.periodo_coperto(chiusa, q, inizio, datetime(2030, 1, 9, 23, tzinfo=UTC), roma)
    # due associazioni contigue coprono il periodo, con un buco no
    contigue = profilo((q, date(2030, 1, 1), date(2030, 1, 9)), (q, date(2030, 1, 9), None))
    assert trasferimenti.periodo_coperto(contigue, q, inizio, fine, roma)
    buco = profilo((q, date(2030, 1, 1), date(2030, 1, 9)), (q, date(2030, 1, 10), None))
    assert not trasferimenti.periodo_coperto(buco, q, inizio, fine, roma)
    # parte dopo l'inizio dell'associazione: il primo giorno non e coperto
    tardi = profilo((q, date(2030, 1, 9), None))
    assert not trasferimenti.periodo_coperto(tardi, q, inizio, fine, roma)
    # coerente con l'oracolo giorno per giorno
    for giorno in (date(2030, 1, 8), date(2030, 1, 9), date(2030, 1, 10)):
        assert (q in idoneita.qualifiche_attive(buco, giorno)) == (giorno != date(2030, 1, 9))


# --- chiusura anticipata e annullamento (scelta A: l'origine O la destinazione) -----


def test_annullamento_prima_dell_inizio_e_fine_anticipata_dopo_dall_origine_o_dalla_destinazione(
    amb: Amb, az: Azienda
) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    x, _, nome = con_account(amb, az, h1, az.s1, "M001")
    y = operatore(amb, az, h1, az.s1, "M002")
    prima = assegna(amb, az, h1, az.s1, x, az.s2, tra(days=1), tra(days=3)).json()
    # a) PRIMA dell'inizio: annullata dalla destinazione; libera il periodo (l'esclusione vale per le non annullate)
    r = termina(amb, az, h2, az.s2, x, prima["id"], 1)
    assert r.status_code == 200 and r.json()["state"] == "annullata" and r.json()["version"] == 2
    assert r.json()["cancelled_at"] is not None and r.json()["ended_early"] is False
    assert termina(amb, az, h1, az.s1, x, prima["id"], 2).status_code == 409  # gia annullata
    assert assegna(amb, az, h1, az.s1, x, az.s2, tra(days=1), tra(days=3)).status_code == 201
    # b) DOPO l'inizio: fine anticipata a adesso, dall'origine; il ritorno e immediato
    amb.banco.avanza(days=1, hours=2)
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    corrente = next(
        i
        for i in amb.client.get(amb.s(az, az.s1, "operators", x, "site-assignments"), headers=h1).json()[
            "items"
        ]
        if i["state"] == "in_corso"
    )
    assert sedi_operatore(amb, az, nome) == [str(az.s2)]
    assert termina(amb, az, h1, az.s1, x, corrente["id"], 9).status_code == 412  # versione diversa
    assert (
        amb.client.post(
            amb.s(az, az.s1, "operators", x, "site-assignments", corrente["id"], "end"), headers=h1
        ).status_code
        == 428
    )
    r = termina(amb, az, h1, az.s1, x, corrente["id"], 1)
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "conclusa" and r.json()["ended_early"] is True
    assert datetime.fromisoformat(r.json()["ends_at"]) == tra(days=1, hours=2)
    assert sedi_operatore(amb, az, nome) == [str(az.s1)]
    p = amb.righe(
        az,
        "SELECT lower(period), upper(period), ended_early_at FROM operator_site_assignment WHERE id = %s",
        uuid.UUID(corrente["id"]),
    )
    assert p[0][1] == tra(days=1, hours=2) == p[0][2] and p[0][0] == tra(days=1)
    assert termina(amb, az, h1, az.s1, x, corrente["id"], 2).status_code == 409  # gia terminata
    # il periodo liberato si puo riassegnare a partire da adesso
    assert assegna(amb, az, h1, az.s1, x, az.s2, tra(days=1, hours=2), tra(days=2)).status_code == 201
    # c) conclusa da sola: nessuna fine anticipata possibile
    amb.banco.avanza(days=2)
    h1 = dir_su(amb, az, az.s1)
    ultima = max(
        amb.client.get(amb.s(az, az.s1, "operators", x, "site-assignments"), headers=h1).json()["items"],
        key=lambda i: i["starts_at"],
    )
    assert ultima["state"] == "conclusa"
    assert termina(amb, az, h1, az.s1, x, ultima["id"], 1).status_code == 409
    # percorsi che non c'entrano: un altro operatore, una sede estranea o un'altra azienda -> 404 uniforme
    assert termina(amb, az, h1, az.s1, y, ultima["id"], 1).status_code == 404
    assert termina(amb, az, h1, az.s1, x, str(uuid.uuid4()), 1).status_code == 404


def test_la_fine_anticipata_dalla_destinazione_e_i_negativi_di_permesso(amb: Amb, az: Azienda) -> None:
    d, h1 = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h1, az.s1)
    h2 = dir_su(amb, az, az.s2)
    x = operatore(amb, az, h1, az.s1, "M001")
    ass = assegna(amb, az, h1, az.s1, x, az.s2, tra(hours=1), tra(days=2)).json()
    amb.banco.avanza(hours=2)
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    a_s2, deny = amb.utente(az, A, [az.s2])
    amb.nega(az, a_s2, d, PERMESSO_OPERATORI, az.s2)
    amb.sede(deny, az.s2)
    _, ho = amb.utente(az, O, [az.s1])
    _, solo_s1 = amb.utente(az, A, [az.s1])
    amb.sede(solo_s1, az.s1)
    for h, sede in ((deny, az.s2), (ho, az.s1)):
        assert termina(amb, az, h, sede, x, ass["id"], 1).status_code == 403
    # una sede che non e ne origine ne destinazione non la vede: 404 uniforme (qui una terza sede)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        terza = uuid.uuid4()
        c.execute(
            "INSERT INTO site (id, tenant_id, code, name) VALUES (%s, %s, 'S3', 'Terza')", (terza, az.id)
        )
        c.execute(
            "INSERT INTO account_site_scope (tenant_id, account_id, site_id, granted_by) VALUES (%s, %s, %s, %s)",
            (az.id, d, terza, d),
        )
    h3 = amb.sede(
        amb.accesso(az, amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", d)[0][0]),
        terza,
    )
    assert termina(amb, az, h3, terza, x, ass["id"], 1).status_code == 404
    assert amb.client.get(amb.s(az, terza, "operators", x, "site-assignments"), headers=h3).status_code == 404
    assert amb.righe(az, "SELECT ended_early_at IS NULL FROM operator_site_assignment")[0][0] is True
    # positivo di controllo: la destinazione chiude
    r = termina(amb, az, h2, az.s2, x, ass["id"], 1)
    assert r.status_code == 200 and r.json()["ended_early"] is True
    negati = {e[2] for e in amb.eventi(az, "trasferimenti.assegnazione_termina") if e[1] == "negato"}
    assert {"permesso_negato", "assegnazione_non_disponibile"} <= negati
    guardia = amb.eventi(az, f"{sedi.A_PREFISSO_GUARDIA}trasferimenti_assegnazione_termina")
    assert ("negato", "ruolo_non_consentito") in {(e[1], e[2]) for e in guardia}  # l'Operatore, dalla guardia


# --- permessi, 404 uniformi, altre aziende -----


def test_operatore_e_deny_negati_su_ogni_rotta_e_altre_aziende_come_inesistenti(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, az.s1)
    h2 = dir_su(amb, az, az.s2)
    x = operatore(amb, az, hd, az.s1, "M001")
    ass = assegna(amb, az, hd, az.s1, x, az.s2, tra(days=1), tra(days=2)).json()
    rich = richiedi(
        amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=operatore(amb, az, hd, az.s1, "M002")
    ).json()
    a_deny, h_deny = amb.utente(az, A, [az.s1, az.s2])
    amb.nega(az, a_deny, d, PERMESSO_OPERATORI, None)  # deny su tutte le sedi
    amb.sede(h_deny, az.s1)
    _, h_o = amb.utente(az, O, [az.s1])
    _, h_altra = amb.utente(altra, D, [altra.s1, altra.s2])
    amb.sede(h_altra, altra.s1)

    def rotte(h: dict[str, str], sede: uuid.UUID) -> list[Any]:
        base = amb.s(az, sede, "")
        return (
            [
                amb.client.get(amb.s(az, sede, "operators", x, "site-assignments"), headers=h),
                assegna(amb, az, h, sede, x, az.s2, tra(days=5), tra(days=6)),
                termina(amb, az, h, sede, x, ass["id"], 1),
                amb.client.get(amb.s(az, sede, "transfer-requests"), headers=h),
                richiedi(amb, az, h, sede, az.s2, tra(days=5), tra(days=6), operator_id=x),
                decidi(amb, az, h, sede, rich["id"], "accept", 1),
                decidi(amb, az, h, sede, rich["id"], "reject", 1),
                decidi(amb, az, h, sede, rich["id"], "withdraw", 1),
                amb.client.get(
                    amb.s(az, sede, "transfer-candidates"), headers=h, params={"origin_site_id": str(az.s2)}
                ),
            ]
            if base
            else []
        )

    prima = conteggio(amb, az)
    for h in (h_deny, h_o):
        assert [r.status_code for r in rotte(h, az.s1)] == [403] * 9
    assert conteggio(amb, az) == prima
    # un'altra azienda: il percorso con il tenant sbagliato e 404 uniforme, la sua sessione non tocca nulla
    for r in (
        amb.client.get(amb.s(az, az.s1, "transfer-requests"), headers=h_altra),
        amb.client.get(amb.s(az, az.s1, "operators", x, "site-assignments"), headers=h_altra),
        assegna(amb, az, h_altra, az.s1, x, az.s2, tra(days=5), tra(days=6)),
        decidi(amb, az, h_altra, az.s1, rich["id"], "accept", 1),
    ):
        assert r.status_code == 404
    assert conteggio(amb, az) == prima
    # sede e risorse dell'altra azienda nel corpo/percorso: 404 o 403, mai un effetto ne un 500
    xb = operatore(amb, altra, h_altra, altra.s1, "M001")
    r = richiedi(
        amb, az, h2, az.s2, altra.s1, tra(days=5), tra(days=6), operator_id=x
    )  # origine di un'altra azienda
    assert r.status_code == 404
    r = richiedi(amb, az, h2, az.s2, az.s1, tra(days=5), tra(days=6), operator_id=xb)  # operatore altrui
    assert r.status_code == 404
    r = richiedi(amb, az, h2, az.s2, az.s2, tra(days=5), tra(days=6), operator_id=x)  # origine = destinazione
    assert r.status_code == 422
    assert r.json()["field_errors"][0]["field"] == "origin_site_id"
    r = amb.client.get(
        amb.s(az, az.s2, "transfer-candidates"), headers=h2, params={"origin_site_id": str(altra.s1)}
    )
    assert r.status_code == 404
    # `persona o figura`: entrambi o nessuno -> 422
    for chi in ({}, {"operator_id": x, "qualification_id": str(uuid.uuid4())}):
        assert richiedi(amb, az, h2, az.s2, az.s1, tra(days=5), tra(days=6), **chi).status_code == 422
    # positivi di controllo: la Direzione dell'azienda giusta legge e il conteggio e rimasto lo stesso
    assert amb.client.get(amb.s(az, az.s2, "transfer-requests"), headers=h2).status_code == 200
    assert conteggio(amb, az) == prima


def test_candidati_con_soli_campi_ammessi_dall_origine_attivi_e_filtrabili(amb: Amb, az: Azienda) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, az.s1)
    h2 = dir_su(amb, az, az.s2)
    inf, oss = qualifica(amb, az, hd, "INF"), qualifica(amb, az, hd, "OSS")
    x, y = (
        operatore(amb, az, hd, az.s1, "M001", inf, oss, nome=NOME),
        operatore(amb, az, hd, az.s1, "M002", oss),
    )
    z = operatore(amb, az, hd, az.s1, "M003", inf)
    v = amb.client.get(amb.s(az, az.s1, "operators", z), headers=hd).json()["version"]
    assert (
        amb.client.patch(
            amb.s(az, az.s1, "operators", z),
            headers={**hd, **se(v)},
            json={"status": "non_attivo", "reason_code": "altro"},
        ).status_code
        == 200
    )
    operatore(amb, az, h2, az.s2, "M004", inf)  # della sede di destinazione: non e un candidato
    url = amb.s(az, az.s2, "transfer-candidates")
    r = amb.client.get(url, headers=h2, params={"origin_site_id": str(az.s1)})
    assert r.status_code == 200, r.text
    elenco = r.json()["items"]
    assert {c["id"] for c in elenco} == {x, y}  # attivi della sola sede di origine
    for c in elenco:  # SOLI campi ammessi da DEC-72: niente stato, sede, account, guida, versione
        assert set(c) == {"id", "code", "first_name", "last_name", "qualifications"}
        assert all(set(q) == {"qualification_id", "code", "label"} for q in c["qualifications"])
    primo = next(c for c in elenco if c["id"] == x)
    assert (primo["code"], primo["first_name"]) == ("M001", NOME)
    assert {q["code"] for q in primo["qualifications"]} == {"INF", "OSS"}
    assert set(r.json()) == {"items", "next_cursor", "as_of"}
    r = amb.client.get(url, headers=h2, params={"origin_site_id": str(az.s1), "qualification_id": inf})
    assert [c["id"] for c in r.json()["items"]] == [x]
    r = amb.client.get(url, headers=h2, params={"origin_site_id": str(az.s1), "limit": 1})
    assert len(r.json()["items"]) == 1 and r.json()["next_cursor"] is not None
    assert amb.client.get(url, headers=h2, params={"origin_site_id": str(az.s2)}).status_code == 422
    assert amb.client.get(url, headers=h2, params={"origin_site_id": str(uuid.uuid4())}).status_code == 404
    assert amb.client.get(url, headers=h2).status_code == 422  # origin_site_id obbligatorio
    # un Amministrativo della sola destinazione con PER-029 li vede (DEC-72); con deny no; l'audit non ha nomi
    _, ha = amb.utente(az, A, [az.s2])
    amb.sede(ha, az.s2)
    assert amb.client.get(url, headers=ha, params={"origin_site_id": str(az.s1)}).status_code == 200
    a_deny, h_deny = amb.utente(az, A, [az.s2])
    amb.nega(az, a_deny, d, PERMESSO_OPERATORI, az.s2)
    amb.sede(h_deny, az.s2)
    assert amb.client.get(url, headers=h_deny, params={"origin_site_id": str(az.s1)}).status_code == 403
    ev = amb.eventi(az, "trasferimenti.candidati_elenco")
    assert {e[1] for e in ev} == {"consentito", "negato"} and ("negato", "permesso_negato") in {
        (e[1], e[2]) for e in ev
    }
    assert (
        NOME.lower()
        not in json.dumps(amb.righe(az, "SELECT row_to_json(t)::text FROM security_audit_event t")).lower()
    )


# --- concorrenza (advisory lock + vincolo di esclusione) -----


def in_parallelo(*chiamate: Callable[[], Any]) -> list[Any]:
    with concurrent.futures.ThreadPoolExecutor(len(chiamate)) as pool:
        return [f.result(timeout=60) for f in [pool.submit(c) for c in chiamate]]


def test_accettazioni_concorrenti_della_stessa_richiesta_una_sola_assegnazione(amb: Amb, az: Azienda) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    x = operatore(amb, az, h1, az.s1, "M001")
    rich = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=x).json()
    h1b = dir_su(amb, az, az.s1)
    esiti = in_parallelo(
        lambda: decidi(amb, az, h1, az.s1, rich["id"], "accept", 1),
        lambda: decidi(amb, az, h1b, az.s1, rich["id"], "accept", 1),
    )
    codici = sorted(r.status_code for r in esiti)
    assert codici[0] == 200 and codici[1] in (409, 412), codici  # il perdente trova la versione avanzata
    assert amb.righe(az, "SELECT count(*) FROM operator_site_assignment")[0][0] == 1
    assert amb.righe(az, "SELECT state, version FROM operator_transfer_request")[0] == ("accettata", 2)
    # accettare e rifiutare insieme: una sola decisione vince
    altra_rich = richiedi(amb, az, h2, az.s2, az.s1, tra(days=5), tra(days=6), operator_id=x).json()
    esiti = in_parallelo(
        lambda: decidi(amb, az, h1, az.s1, altra_rich["id"], "accept", 1),
        lambda: decidi(amb, az, h1b, az.s1, altra_rich["id"], "reject", 1),
    )
    assert sorted(r.status_code for r in esiti)[0] == 200 and sorted(r.status_code for r in esiti)[1] in (
        409,
        412,
    )
    stato = amb.righe(
        az, "SELECT state FROM operator_transfer_request WHERE id = %s", uuid.UUID(altra_rich["id"])
    )[0][0]
    assert stato in ("accettata", "rifiutata")
    assert amb.righe(az, "SELECT count(*) FROM operator_site_assignment")[0][0] == (
        2 if stato == "accettata" else 1
    )


def test_richieste_diverse_sovrapposte_accettate_insieme_una_sola_vince_periodo_sovrapposto(
    amb: Amb, az: Azienda
) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    x = operatore(amb, az, h1, az.s1, "M001")
    r1 = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=3), operator_id=x).json()
    r2 = richiedi(amb, az, h2, az.s2, az.s1, tra(days=2), tra(days=4), operator_id=x).json()
    h1b = dir_su(amb, az, az.s1)
    esiti = in_parallelo(
        lambda: decidi(amb, az, h1, az.s1, r1["id"], "accept", 1),
        lambda: decidi(amb, az, h1b, az.s1, r2["id"], "accept", 1),
    )
    assert sorted(r.status_code for r in esiti) == [200, 409]
    assert next(r for r in esiti if r.status_code == 409).json()["code"] == "periodo_sovrapposto"
    assert amb.righe(az, "SELECT count(*) FROM operator_site_assignment")[0][0] == 1
    assert sorted(s for (s,) in amb.righe(az, "SELECT state FROM operator_transfer_request")) == [
        "accettata",
        "in_attesa",
    ]
    # trasferimenti diretti concorrenti sullo stesso periodo
    y = operatore(amb, az, h1, az.s1, "M002")
    esiti = in_parallelo(
        lambda: assegna(amb, az, h1, az.s1, y, az.s2, tra(days=1), tra(days=3)),
        lambda: assegna(amb, az, h1b, az.s1, y, az.s2, tra(days=1), tra(days=3)),
    )
    assert sorted(r.status_code for r in esiti) == [201, 409]
    assert (
        amb.righe(az, "SELECT count(*) FROM operator_site_assignment WHERE operator_id = %s", uuid.UUID(y))[
            0
        ][0]
        == 1
    )


# --- SV-05: WebSocket (timer di confine, eventi per sede) -----


def attendi(condizione: Callable[[], bool], secondi: float = 15.0) -> None:
    fine = time.monotonic() + secondi
    while time.monotonic() < fine:
        if condizione():
            return
        time.sleep(0.05)
    raise AssertionError("condizione non raggiunta in tempo")


def test_sv_05_ws_l_ambito_dell_operatore_si_rivaluta_al_confine_e_le_sedi_ricevono_gli_eventi(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    from hcm_backend import identita

    h1 = dir_su(amb, az, az.s1)
    x, conto, nome = con_account(amb, az, h1, az.s1, "M001")
    ticket = amb.accesso(az, nome)["Authorization"]
    letti: list[tuple[frozenset[uuid.UUID], datetime | None]] = []
    originale = identita.carica_attore_corrente

    async def spia(*args: Any, **kwargs: Any) -> Any:
        attore = await originale(*args, **kwargs)
        if attore is not None and attore.account_id == conto:
            letti.append((attore.site_ids, attore.confine))
        return attore

    monkeypatch.setattr(identita, "carica_attore_corrente", spia)
    timer = amb.client.app.state.timer_confini  # type: ignore[attr-defined]
    intestazioni = {"origin": ORIGINE_WEB, "Authorization": ticket}
    with amb.client.websocket_connect("/api/v1/ws", headers=intestazioni) as ws:
        # l'Operatore non vede mai ambiti `site:` (solo il proprio account), prima e durante il trasferimento
        ws.send_json({"tipo": "subscribe", "ambito": f"site:{az.s1}"})
        assert ws.receive_json() == {"kind": "error", "codice": "sottoscrizione_rifiutata"}
        ws.send_json({"tipo": "subscribe", "ambito": f"account:{conto}"})
        assert ws.receive_json()["kind"] == "subscribed"
        # un trasferimento di un secondo, a partire da 1 s: il WebSocket e aperto PRIMA, dopo l'assegnazione
        r = assegna(amb, az, h1, az.s1, x, az.s2, tra(seconds=1), tra(seconds=2))
        assert r.status_code == 201, r.text
        attendi(lambda: any(sedi_ == {az.s1} and conf is not None for sedi_, conf in letti))
        assert (amb.righe(az, "SELECT count(*) FROM operator_site_assignment")[0][0], len(timer)) == (1, 1)
        # il timer scatta al confine d'inizio (orologio avanzato di 1,5 s: dentro il periodo): ambito = destinazione
        amb.banco.avanza(seconds=1.5)
        attendi(lambda: any(sedi_ == {az.s2} for sedi_, _ in letti))
        # dopo la fine il timer rilegge l'ambito: sede principale e nessun altro confine (nessun timer residuo)
        amb.banco.avanza(seconds=2)
        attendi(lambda: letti[-1][0] == {az.s1} and letti[-1][1] is None and not timer)
        assert len(timer) == 0
        # la connessione e ancora aperta e valida (nessuna revisione avanzata, nessun job)
        ws.send_json({"tipo": "subscribe", "ambito": f"site:{az.s2}"})
        assert ws.receive_json() == {"kind": "error", "codice": "sottoscrizione_rifiutata"}
    assert amb.righe(az, "SELECT count(*) FROM tec_job")[0][0] == 0
    attori = [s for s, _ in letti]
    assert attori[0] == {az.s1} and {az.s2} in attori and attori[-1] == {az.s1}


def test_gli_eventi_trasferimento_arrivano_a_origine_e_destinazione_con_soli_id_e_versione(
    amb: Amb, az: Azienda
) -> None:
    d, h1 = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h1, az.s1)
    h2 = dir_su(amb, az, az.s2)
    _, solo_s1 = amb.utente(az, A, [az.s1])
    x = operatore(amb, az, h1, az.s1, "M001", nome=NOME)
    rich = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=x).json()
    ok = decidi(amb, az, h1, az.s1, rich["id"], "accept", 1).json()
    # recupero REST: stessi eventi su entrambe le sedi, solo id, tipo e versione
    visti: dict[str, list[dict[str, Any]]] = {}
    for sede, h in ((az.s1, h1), (az.s2, h2)):
        r = amb.client.get("/api/v1/eventi", params={"ambito": f"site:{sede}", "dopo": 0}, headers=h)
        assert r.status_code == 200, r.text
        visti[str(sede)] = r.json()["eventi"]
        assert [e["event_type"] for e in visti[str(sede)]] == [
            "trasferimento_richiesta_creata",
            "trasferimento_richiesta_accettata",
            "trasferimento_assegnato",
        ]
        for e in visti[str(sede)]:
            assert set(e) == {
                "kind",
                "event_id",
                "event_type",
                "aggregate_id",
                "aggregate_version",
                "occurred_at",
            }
        assert NOME not in r.text and COGNOME not in r.text
    assert [e["aggregate_id"] for e in visti[str(az.s1)]] == [rich["id"], rich["id"], ok["assignment"]["id"]]
    assert visti[str(az.s1)][1]["aggregate_version"] == 2
    # un Amministrativo di un'altra sede non puo ricevere gli eventi di una sede non sua
    ha = amb.accesso(
        az,
        amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", amb.utente(az, A, [az.s2])[0])[
            0
        ][0],
    )
    assert (
        amb.client.get(
            "/api/v1/eventi", params={"ambito": f"site:{az.s1}", "dopo": 0}, headers=ha
        ).status_code
        == 403
    )
    # e il WebSocket della destinazione ricava gli stessi eventi dalla sottoscrizione con cursore
    with amb.client.websocket_connect(
        "/api/v1/ws", headers={"origin": ORIGINE_WEB, "Authorization": h2["Authorization"]}
    ) as ws:
        ws.send_json({"tipo": "subscribe", "ambito": f"site:{az.s2}", "dopo": 0})
        assert ws.receive_json()["kind"] == "subscribed"
        tipi = [ws.receive_json()["event_type"] for _ in range(3)]
        assert tipi == [
            "trasferimento_richiesta_creata",
            "trasferimento_richiesta_accettata",
            "trasferimento_assegnato",
        ]
    assert d and solo_s1


# --- SV-05 / INT-09: titolo offline -----


def test_int_09_titolo_offline_della_sede_di_origine_revocato_al_reconnect_nessun_titolo_oltre_il_confine(
    amb: Amb, az: Azienda
) -> None:
    h1 = dir_su(amb, az, az.s1)
    x, conto, nome = con_account(amb, az, h1, az.s1, "M001")
    telefono_a, telefono_b = uuid.uuid4(), uuid.uuid4()

    def handshake(istanza: uuid.UUID, titolo: str | None = None) -> dict[str, Any]:
        r = amb.client.post(
            "/api/v1/auth/login",
            headers={"User-Agent": UA_ANDROID},
            json={"company_code": az.id.hex, "username": nome, "password": PWD},
        )
        assert r.status_code == 200, r.text
        corpo: dict[str, Any] = {"app_instance_id": str(istanza)}
        if titolo is not None:
            corpo["grant_id"] = titolo
        r = amb.client.post(HANDSHAKE, headers={"Authorization": f"Bearer {r.json()['ticket']}"}, json=corpo)
        assert r.status_code == 200, r.text
        esito: dict[str, Any] = r.json()
        return esito

    # il telefono A prende il suo titolo PRIMA del trasferimento: vale 24 ore, anche offline
    iniziale = handshake(telefono_a)
    assert [g["site_id"] for g in iniziale["grants"]] == [str(az.s1)]
    assert datetime.fromisoformat(iniziale["grants"][0]["expires_at"]) == tra() + titolo_offline_validita()
    titolo_a = iniziale["grants"][0]["id"]
    # il trasferimento viene deciso (dalle 2 alle 10): un titolo NUOVO non vale oltre il confine d'inizio
    assert assegna(amb, az, h1, az.s1, x, az.s2, tra(hours=2), tra(hours=10)).status_code == 201
    amb.banco.avanza(hours=1)
    prima = handshake(telefono_b)
    assert [g["site_id"] for g in prima["grants"]] == [str(az.s1)]
    assert datetime.fromisoformat(prima["grants"][0]["expires_at"]) == tra(hours=2)  # non 24 ore
    # durante: l'ambito e la destinazione; il titolo d'origine ancora attivo del telefono A e REVOCATO al
    # reconnect con motivo `scope` (INT-09) e il nuovo titolo e della destinazione, fino alla fine del periodo
    amb.banco.avanza(hours=2)
    durante = handshake(telefono_a, titolo_a)
    assert durante["presented_grant_status"] == "revocato"
    assert [g["site_id"] for g in durante["grants"]] == [str(az.s2)]
    assert datetime.fromisoformat(durante["grants"][0]["expires_at"]) == tra(hours=10)
    assert amb.righe(az, "SELECT revoked_reason FROM offline_grant WHERE id = %s", uuid.UUID(titolo_a)) == [
        ("scope",)
    ]
    assert amb.righe(
        az, "SELECT outcome, reason_code FROM security_audit_event WHERE action_code = 'offline.grant_revoke'"
    ) == [("consentito", "scope")]
    # dopo la fine, SENZA job: l'ambito torna da solo alla sede principale; il titolo della destinazione e
    # scaduto e fuori ambito (revocato: la revoca prevale, la riga scaduta non si tocca); nuovo titolo solo all'origine
    amb.banco.avanza(hours=8)
    dopo = handshake(telefono_a, durante["grants"][0]["id"])
    assert dopo["presented_grant_status"] == "revocato"
    assert [g["site_id"] for g in dopo["grants"]] == [str(az.s1)]
    assert (
        datetime.fromisoformat(dopo["grants"][0]["expires_at"]) == tra(hours=11) + titolo_offline_validita()
    )
    assert amb.righe(az, "SELECT count(*) FROM tec_job")[0][0] == 0
    assert amb.righe(
        az,
        "SELECT revoked_at IS NULL FROM offline_grant WHERE id = %s",
        uuid.UUID(durante["grants"][0]["id"]),
    ) == [(True,)]
    assert conto


def titolo_offline_validita() -> timedelta:
    from hcm_backend import titolo_offline

    return titolo_offline.VALIDITA


# --- ambito dell'account collegato: non si cambia a mano (residuo di W-STA-001) -----


def test_account_collegato_a_un_operatore_non_cambia_ambito_422_con_audit_e_senza_effetti(
    amb: Amb, az: Azienda
) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, az.s1)
    x, conto, nome = con_account(amb, az, hd, az.s1, "M001")
    libero, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1])  # un Operatore NON collegato resta modificabile
    url = amb.t(az, "accounts", conto)
    v = amb.client.get(url, headers=hd).json()["version"]
    rev = amb.righe(az, "SELECT auth_revision, version FROM account WHERE id = %s", conto)
    for sedi_nuove in ([str(az.s1), str(az.s2)], [str(az.s2)]):
        r = amb.client.patch(url, headers={**hd, **se(v)}, json={"site_ids": sedi_nuove})
        assert r.status_code == 422, r.text
        assert r.json()["field_errors"] == [{"field": "site_ids", "code": "ambito_gestito_da_operatore"}]
    assert amb.righe(az, "SELECT auth_revision, version FROM account WHERE id = %s", conto) == rev
    assert amb.righe(
        az, "SELECT site_id FROM account_site_scope WHERE account_id = %s AND revoked_at IS NULL", conto
    ) == [(az.s1,)]
    assert ("negato", "ambito_gestito_da_operatore") in {
        (e[1], e[2]) for e in amb.eventi(az, "account.update")
    }
    # positivi di controllo: lo stesso ambito (nessun cambio) e il nome si modificano; l'Operatore non collegato cambia ambito
    assert (
        amb.client.patch(
            url, headers={**hd, **se(v)}, json={"site_ids": [str(az.s1)], "display_name": "Altro nome"}
        ).status_code
        == 200
    )
    url_libero = amb.t(az, "accounts", libero)
    vl = amb.client.get(url_libero, headers=hd).json()["version"]
    assert (
        amb.client.patch(
            url_libero, headers={**hd, **se(vl)}, json={"site_ids": [str(az.s1), str(az.s2)]}
        ).status_code
        == 200
    )
    assert x and nome and d


# --- L12: i nomi non compaiono da nessuna parte tranne la risposta delle letture ammesse -----


def test_nomi_assenti_da_audit_outbox_eventi_log_ed_errori_dei_trasferimenti(
    amb: Amb, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    inf = qualifica(amb, az, h1, "INF")
    x = operatore(amb, az, h1, az.s1, "M001", inf, nome=NOME)
    y = operatore(amb, az, h1, az.s1, "M002", inf, nome=NOME + "2")
    risposte = [
        richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=x),
        richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), qualification_id=inf),
        richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=str(uuid.uuid4())),  # 404
        richiedi(amb, az, h2, az.s2, az.s2, tra(days=1), tra(days=2), operator_id=x),  # 422
        assegna(amb, az, h1, az.s1, y, az.s2, tra(days=3), tra(days=4)),
        assegna(amb, az, h1, az.s1, y, az.s2, tra(days=3), tra(days=4)),  # 409
        amb.client.get(
            amb.s(az, az.s2, "transfer-candidates"), headers=h2, params={"origin_site_id": str(az.s1)}
        ),
    ]
    assert [r.status_code for r in risposte] == [201, 201, 404, 422, 201, 409, 200]
    candidati = risposte[-1].text
    assert NOME in candidati  # la lettura dei candidati li riporta per DEC-72, e solo essa
    ids = [risposte[0].json()["id"], risposte[1].json()["id"]]
    codici: list[Any] = [
        decidi(amb, az, h1, az.s1, ids[0], "accept", 1),
        decidi(amb, az, h1, az.s1, ids[0], "accept", 1),  # 412
        decidi(amb, az, h1, az.s1, ids[1], "accept", 1, operator_id=str(uuid.uuid4())),  # 422
        decidi(amb, az, h1, az.s1, ids[1], "reject", 1),
    ]
    assert [r.status_code for r in codici] == [200, 412, 422, 200]
    for r in [*risposte[:-1], *codici]:
        assert NOME.lower() not in r.text.lower() and COGNOME.lower() not in r.text.lower(), r.text
    for tabella in (
        "security_audit_event",
        "operator_event",
        "operator_site_assignment",
        "operator_transfer_request",
    ):
        tutto = json.dumps(amb.righe(az, f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
        assert NOME.lower() not in tutto.lower() and COGNOME.lower() not in tutto.lower(), tabella
    with psycopg.connect(amb.owner) as c:  # outbox e job tecnici non sono per azienda: tutte le righe
        for tabella in ("tec_outbox", "tec_job"):
            tutto = " ".join(str(r[0]) for r in c.execute(f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
            assert NOME.lower() not in tutto.lower() and COGNOME.lower() not in tutto.lower(), tabella
    azioni = {e[0] for e in amb.eventi(az, "trasferimenti.")}
    assert azioni >= {
        "trasferimenti.richiesta_crea",
        "trasferimenti.richiesta_accetta",
        "trasferimenti.richiesta_rifiuta",
        "trasferimenti.assegnazione_crea",
        "trasferimenti.candidati_elenco",
    }
    fuori = capfd.readouterr()
    tracce = (caplog.text + fuori.out + fuori.err).lower()
    assert NOME.lower() not in tracce and COGNOME.lower() not in tracce


# --- correzioni della revisione DEC-26 (W-STA-002, parte server) -----


def come_proprietario(amb: Amb, az: Azienda, sql: str, *args: Any) -> None:
    """Prepara o altera i dati come PROPRIETARIO (solo per i test: il runtime non ha questi privilegi)."""
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(sql, args)


def test_ambito_vuoto_se_la_sede_principale_non_e_piu_nell_ambito_dell_account_fail_closed(
    amb: Amb, az: Azienda
) -> None:
    """`identita.ambito_operatore`: la sede principale non e piu fra le sedi dell'account (revoca di
    `account_site_scope` come proprietario) -> ambito VUOTO, durante e fuori da un'assegnazione; nessun titolo
    offline nuovo; il titolo esistente e revocato con motivo `scope` (INT-09)."""
    h1 = dir_su(amb, az, az.s1)
    x, conto, nome = con_account(amb, az, h1, az.s1, "M001")
    assert assegna(amb, az, h1, az.s1, x, az.s2, tra(hours=2), tra(hours=10)).status_code == 201
    telefono = uuid.uuid4()

    def handshake(titolo: str | None = None) -> dict[str, Any]:
        r = amb.client.post(
            "/api/v1/auth/login",
            headers={"User-Agent": UA_ANDROID},
            json={"company_code": az.id.hex, "username": nome, "password": PWD},
        )
        assert r.status_code == 200, r.text
        corpo: dict[str, Any] = {"app_instance_id": str(telefono)}
        if titolo is not None:
            corpo["grant_id"] = titolo
        r = amb.client.post(HANDSHAKE, headers={"Authorization": f"Bearer {r.json()['ticket']}"}, json=corpo)
        assert r.status_code == 200, r.text
        esito: dict[str, Any] = r.json()
        return esito

    # controllo positivo: con l'ambito intatto l'Operatore ha la sede principale e un titolo
    iniziale = handshake()
    assert [g["site_id"] for g in iniziale["grants"]] == [str(az.s1)]
    assert sedi_operatore(amb, az, nome) == [str(az.s1)]
    titolo = iniziale["grants"][0]["id"]
    # la sede principale esce dall'ambito dell'account (revoca come proprietario, nessun passaggio dall'API)
    come_proprietario(
        amb,
        az,
        "UPDATE account_site_scope SET revoked_at = now(), revoked_by = granted_by "
        "WHERE account_id = %s AND site_id = %s",
        conto,
        az.s1,
    )
    # fuori dall'assegnazione (prima dell'inizio): ambito vuoto, nessun titolo, quello esistente revocato
    assert sedi_operatore(amb, az, nome) == []
    prima = handshake(titolo)
    assert prima["grants"] == [] and prima["presented_grant_status"] == "revocato"
    assert amb.righe(az, "SELECT revoked_reason FROM offline_grant WHERE id = %s", uuid.UUID(titolo)) == [
        ("scope",)
    ]
    # durante l'assegnazione: la destinazione NON si apre da sola (l'ambito non si sposta da qui)
    amb.banco.avanza(hours=3)
    assert sedi_operatore(amb, az, nome) == []
    assert handshake()["grants"] == []
    # dopo la fine: ancora vuoto
    amb.banco.avanza(hours=8)
    assert sedi_operatore(amb, az, nome) == []
    assert handshake()["grants"] == []


def test_candidati_espongono_solo_qualifiche_attive_al_giorno_della_destinazione(
    amb: Amb, az: Azienda
) -> None:
    """Filtro `qualification_id` e qualifiche mostrate: associazione futura, scaduta e qualifica di catalogo
    disattivata NON contano (oracolo `idoneita`: valid_from <= oggi < valid_to, catalogo attivo)."""
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    inf, fut, scad, off = (qualifica(amb, az, h1, c) for c in ("INF", "FUT", "SCA", "OFF"))
    pieno = operatore(amb, az, h1, az.s1, "M001", inf, fut, scad, off)
    solo_inf = operatore(amb, az, h1, az.s1, "M002", inf)
    solo_off = operatore(amb, az, h1, az.s1, "M003", off)
    # associazione futura (dal 2030-01-20) e scaduta (fino al 2030-01-07 ESCLUSO): oggi (locale) e il 2030-01-07
    with psycopg.connect(
        amb.owner
    ) as c:  # SOLO preparazione dei dati: il trigger vieta di spostare `valid_from`
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("ALTER TABLE operator_qualification DISABLE TRIGGER operator_qualification_invarianti")
        c.execute(
            "UPDATE operator_qualification SET valid_from = '2030-01-20' WHERE qualification_id = %s", (fut,)
        )
        c.execute(
            "UPDATE operator_qualification SET valid_from = '2030-01-01', valid_to = '2030-01-07', "
            "closed_by = created_by WHERE qualification_id = %s",
            (scad,),
        )
        c.execute("ALTER TABLE operator_qualification ENABLE TRIGGER operator_qualification_invarianti")
    come_proprietario(amb, az, "UPDATE qualification SET active = false WHERE id = %s", off)
    url = amb.s(az, az.s2, "transfer-candidates")
    base = {"origin_site_id": str(az.s1)}
    r = amb.client.get(url, headers=h2, params=base)
    assert r.status_code == 200, r.text
    per_id = {c["id"]: {q["code"] for q in c["qualifications"]} for c in r.json()["items"]}
    assert per_id == {pieno: {"INF"}, solo_inf: {"INF"}, solo_off: set()}
    for escluso in (fut, scad, off):  # nessun candidato per una qualifica non attiva oggi
        r = amb.client.get(url, headers=h2, params={**base, "qualification_id": escluso})
        assert r.status_code == 200 and r.json()["items"] == [], escluso
    r = amb.client.get(url, headers=h2, params={**base, "qualification_id": inf})
    assert {c["id"] for c in r.json()["items"]} == {pieno, solo_inf}  # positivo di controllo
    # il giorno cambia: dal 2030-01-20 l'associazione futura e attiva
    amb.banco.avanza(days=13)
    h2 = dir_su(amb, az, az.s2)
    r = amb.client.get(url, headers=h2, params={**base, "qualification_id": fut})
    assert [c["id"] for c in r.json()["items"]] == [pieno]


def test_richiesta_per_persona_operatore_non_attivo_stessa_risposta_di_inesistente_e_altra_sede(
    amb: Amb, az: Azienda
) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    inattivo = operatore(amb, az, h1, az.s1, "M001")
    altra_sede = operatore(amb, az, h2, az.s2, "M002")
    attivo = operatore(amb, az, h1, az.s1, "M003")
    v = amb.client.get(amb.s(az, az.s1, "operators", inattivo), headers=h1).json()["version"]
    assert (
        amb.client.patch(
            amb.s(az, az.s1, "operators", inattivo),
            headers={**h1, **se(v)},
            json={"status": "non_attivo", "reason_code": "altro"},
        ).status_code
        == 200
    )
    prima = conteggio(amb, az)
    risposte = [
        richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=o)
        for o in (inattivo, altra_sede, str(uuid.uuid4()))
    ]
    for r in risposte:
        assert r.status_code == 404 and r.json()["code"] == "risorsa_non_disponibile", r.text  # 404 uniforme
    # stessa risposta (a meno dell'identificativo di correlazione): lo stato non si deduce dall'esito
    corpi = [{k: v for k, v in r.json().items() if k != "correlation_id"} for r in risposte]
    assert corpi[0] == corpi[1] == corpi[2]
    assert conteggio(amb, az) == prima
    assert (
        richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), operator_id=attivo).status_code == 201
    )  # positivo di controllo


def test_accettazione_per_figura_ricontrolla_che_la_qualifica_sia_ancora_attiva(
    amb: Amb, az: Azienda
) -> None:
    h1, h2 = dir_su(amb, az, az.s1), dir_su(amb, az, az.s2)
    inf = qualifica(amb, az, h1, "INF")
    x = operatore(amb, az, h1, az.s1, "M001", inf)
    chiesta = richiedi(amb, az, h2, az.s2, az.s1, tra(days=1), tra(days=2), qualification_id=inf).json()
    come_proprietario(
        amb, az, "UPDATE qualification SET active = false WHERE id = %s", inf
    )  # dopo la richiesta
    prima = conteggio(amb, az)
    r = decidi(amb, az, h1, az.s1, chiesta["id"], "accept", 1, operator_id=x)
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "qualification_id", "code": "qualifica_non_disponibile"}
    ], r.text
    assert conteggio(amb, az) == prima
    assert amb.righe(
        az, "SELECT state FROM operator_transfer_request WHERE id = %s", uuid.UUID(chiesta["id"])
    ) == [("in_attesa",)]
    # positivo di controllo: riattivata la qualifica, la stessa richiesta si accetta
    come_proprietario(amb, az, "UPDATE qualification SET active = true WHERE id = %s", inf)
    assert decidi(amb, az, h1, az.s1, chiesta["id"], "accept", 1, operator_id=x).status_code == 200


def test_corsa_inizio_nel_passato_per_il_database_diventa_409_stato_cambiato_mai_500(
    amb: Amb, az: Azienda
) -> None:
    """L'orologio dell'applicazione dice `adesso <= inizio` ma `now()` del database e oltre: il trigger rifiuta
    (23514) e l'API risponde 409, senza effetti. L'orologio finto e portato a 10 minuti prima
    dell'orologio reale del DB (oltre la tolleranza di 5 minuti)."""
    amb.banco.orologio.ora = datetime.now(UTC) - timedelta(minutes=10)
    h1 = dir_su(amb, az, az.s1)
    x = operatore(amb, az, h1, az.s1, "M001")
    prima = conteggio(amb, az)
    adesso = amb.banco.orologio.ora
    r = assegna(amb, az, h1, az.s1, x, az.s2, adesso + timedelta(minutes=1), adesso + timedelta(days=1))
    assert r.status_code == 409 and r.json()["code"] == "transizione_non_valida", (
        r.text
    )  # `stato_cambiato` e il motivo interno
    assert conteggio(amb, az) == prima


def _errore_db(sqlstate: str, vincolo: str | None = None) -> Any:
    from sqlalchemy.exc import IntegrityError

    class Diag:
        constraint_name = vincolo

    class Orig(Exception):
        diag = Diag()

    Orig.sqlstate = sqlstate  # type: ignore[attr-defined]
    return IntegrityError("INSERT", {}, Orig())


def test_mappa_errori_del_database_nessun_500() -> None:
    from hcm_backend import account

    sede = uuid.uuid4()
    mappa = trasferimenti.ServizioTrasferimenti._mappa
    # il trigger (23514 senza vincolo) e le FK (23503) -> 409 stato_cambiato
    for codice in ("23514", "23503"):
        assert isinstance(mappa(_errore_db(codice), None, sede), account.TransizioneNonValida)
    assert isinstance(mappa(_errore_db("23P01"), None, sede), trasferimenti.PeriodoSovrapposto)
    assert isinstance(
        mappa(_errore_db("23514", "operator_site_assignment_periodo"), None, sede), account.RichiestaNonValida
    )
    with pytest.raises(type(_errore_db("23514"))):  # tutto il resto resta un errore (non si maschera)
        mappa(_errore_db("23505"), None, sede)
