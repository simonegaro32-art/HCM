"""Operatori e qualifiche multiple (W-STA-001; REQ-STA-001, CA-STA-001-01, TV-STA-001, INT-16, L12).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE. Provati: TV-STA-001 (due qualifiche
allo stesso operatore; proposto per le prestazioni idonee, escluso per la qualifica mancante, anche alla
data e dopo la chiusura di una associazione), qualifica disattivata non assegnabile (le gia assegnate
restano e le dipendenze dei cataloghi le contano), `If-Match` e idempotenza, codice immutabile e unico senza
distinzione di maiuscole (409 uniforme), omonimi segnalati e mai uniti, account creato o collegato nella
STESSA transazione (password temporanea una volta sola, rollback completo), INT-16 con due aziende e due
sedi (Direzione, Amministrativo, Amministrativo con deny, Operatore negato, 404 uniforme fuori ambito), nomi
assenti da log, audit, eventi, outbox e messaggi d'errore. Dati sintetici."""

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from hcm_backend import migrate, operatori
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco, utente
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import COGNOME, NOME, PERMESSO_OPERATORI, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova

pytestmark = pytest.mark.db
GIORNO = "2030-01-07"  # data dell'orologio di prova (08:00 UTC = 09:00 a Roma)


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


def direzione(amb: Amb, az: Azienda, sede: uuid.UUID | None = None) -> tuple[uuid.UUID, dict[str, str]]:
    """Direzione con mandato su tutta l'azienda; `sede` imposta il contesto di sede."""
    d, h = amb.utente(az, D, [az.s1, az.s2])
    if sede is not None:
        amb.sede(h, sede)
    return d, h


def qualifica(amb: Amb, az: Azienda, h: dict[str, str], codice: str) -> str:
    r = amb.client.post(amb.t(az, "qualifications"), headers=h, json={"code": codice, "label": f"Q {codice}"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def prestazione(amb: Amb, az: Azienda, h: dict[str, str], codice: str, *ruoli: tuple[str, int]) -> str:
    blocco = {
        "duration_s": 1800,
        "roles": [{"qualification_id": q, "count": n} for q, n in ruoli],
        "equipment": [],
    }
    r = amb.client.post(
        amb.t(az, "services"), headers=h, json={"code": codice, "name": f"P {codice}", "revision": blocco}
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def crea_op(
    amb: Amb,
    az: Azienda,
    h: dict[str, str],
    sede: uuid.UUID,
    codice: str,
    nome: str = "Nome",
    cognome: str = "Cognome",
    **extra: Any,
) -> Any:
    return amb.client.post(
        amb.s(az, sede, "operators"),
        headers=h,
        json={"code": codice, "first_name": nome, "last_name": cognome, **extra},
    )


def operatore(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, codice: str, **extra: Any) -> str:
    r = crea_op(amb, az, h, sede, codice, **extra)
    assert r.status_code == 201, r.text
    return str(r.json()["operator"]["id"])


def qualifiche(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, op: str, v: int, *q: str) -> Any:
    return amb.client.put(
        amb.s(az, sede, "operators", op, "qualifications"),
        headers={**h, **se(v)},
        json={"qualification_ids": q},
    )


def idonei(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, **filtri: str) -> set[str]:
    r = amb.client.get(amb.s(az, sede, "operators"), headers=h, params=filtri)
    assert r.status_code == 200, r.text
    return {x["id"] for x in r.json()["items"]}


def conteggio(amb: Amb, az: Azienda) -> dict[str, int]:
    return {
        t: int(amb.righe(az, f"SELECT count(*) FROM {t}")[0][0])  # noqa: S608
        for t in ("operator", "operator_qualification", "operator_event", "account")
    }


# --- TV-STA-001 / CA-STA-001-01 -----


def test_tv_sta_001_due_qualifiche_proposto_per_le_idonee_escluso_per_la_mancante(
    amb: Amb, az: Azienda
) -> None:
    _, h = direzione(amb, az, az.s1)
    inf, fis, oss = (qualifica(amb, az, h, c) for c in ("INF", "FIS", "OSS"))
    p_inf, p_fis, p_oss = (
        prestazione(amb, az, h, c, (q, 1)) for c, q in (("P1", inf), ("P2", fis), ("P3", oss))
    )
    p_due = prestazione(amb, az, h, "P12", (inf, 1), (fis, 1))  # due professionisti distinti
    x, y = operatore(amb, az, h, az.s1, "M001"), operatore(amb, az, h, az.s1, "M002")
    # nessuna qualifica: non proponibile per le prestazioni che ne richiedono una
    assert idonei(amb, az, h, az.s1, service_id=p_inf) == set()
    r = qualifiche(amb, az, h, az.s1, x, 1, inf, fis)  # DUE qualifiche allo stesso operatore
    assert r.status_code == 200 and r.headers["etag"] == '"2"', r.text
    assert {q["code"] for q in r.json()["qualifications"]} == {"INF", "FIS"}
    assert qualifiche(amb, az, h, az.s1, y, 1, inf).status_code == 200
    # proposto per le prestazioni idonee ...
    assert idonei(amb, az, h, az.s1, service_id=p_inf) == {x, y}
    assert idonei(amb, az, h, az.s1, service_id=p_fis) == {x}
    assert idonei(amb, az, h, az.s1, service_id=p_due) == {x, y}  # ciascuno copre un posto
    # ... ed escluso per la qualifica mancante
    assert idonei(amb, az, h, az.s1, service_id=p_oss) == set()
    assert idonei(amb, az, h, az.s1, qualification_id=fis) == {x}
    # alla data: prima dell'inizio dell'associazione non e idoneo, dal giorno di inizio si
    assert idonei(amb, az, h, az.s1, service_id=p_fis, on="2030-01-06") == set()
    assert idonei(amb, az, h, az.s1, service_id=p_fis, on=GIORNO) == {x}
    # un operatore non attivo non e proponibile
    r = amb.client.get(amb.s(az, az.s1, "operators", y), headers=h)
    r = amb.client.patch(
        amb.s(az, az.s1, "operators", y),
        headers={**h, **se(r.json()["version"])},
        json={"status": "non_attivo", "reason_code": "sospensione_temporanea"},
    )
    assert r.status_code == 200, r.text
    assert idonei(amb, az, h, az.s1, service_id=p_inf) == {x}
    assert idonei(amb, az, h, az.s1, status="non_attivo") == {y}
    # si toglie una qualifica: l'associazione si CHIUDE (storico), la prestazione non lo propone piu
    assert qualifiche(amb, az, h, az.s1, x, 2, inf).status_code == 200
    assert idonei(amb, az, h, az.s1, service_id=p_fis) == set()
    assert idonei(amb, az, h, az.s1, service_id=p_inf) == {x}
    storico = amb.righe(
        az,
        "SELECT q.code, o.valid_from, o.valid_to IS NOT NULL FROM operator_qualification o "
        "JOIN qualification q ON q.id = o.qualification_id WHERE o.operator_id = %s ORDER BY q.code",
        uuid.UUID(x),
    )
    assert [(c, bool(chiusa)) for c, _, chiusa in storico] == [("FIS", True), ("INF", False)]
    # prima della chiusura (stesso giorno: [da, a) vuoto) nessuna eccezione: nessuna cancellazione
    assert len(storico) == 2


def test_la_qualifica_chiusa_vale_ancora_nei_giorni_precedenti_la_chiusura(amb: Amb, az: Azienda) -> None:
    _, nome = utente(amb.owner, az, ruolo=D, sedi=[az.s1, az.s2])
    h = amb.sede(amb.accesso(az, nome), az.s1)
    inf = qualifica(amb, az, h, "INF")
    p = prestazione(amb, az, h, "P1", (inf, 1))
    x = operatore(amb, az, h, az.s1, "M001")
    assert qualifiche(amb, az, h, az.s1, x, 1, inf).status_code == 200  # dal 2030-01-07
    amb.banco.avanza(hours=24)  # 2030-01-08, 09:00 a Roma: nuova sessione (il ticket e breve)
    h = amb.sede(amb.accesso(az, nome), az.s1)
    assert qualifiche(amb, az, h, az.s1, x, 2).status_code == 200  # insieme vuoto: chiude l'associazione
    assert idonei(amb, az, h, az.s1, service_id=p, on="2030-01-07") == {x}  # ancora valida il giorno prima
    assert idonei(amb, az, h, az.s1, service_id=p, on="2030-01-08") == set()  # chiusura: estremo escluso
    assert idonei(amb, az, h, az.s1, service_id=p, on="2030-01-06") == set()
    # riassegnata dopo la chiusura: una nuova associazione, la vecchia resta nello storico
    assert qualifiche(amb, az, h, az.s1, x, 3, inf).status_code == 200
    assert amb.righe(az, "SELECT count(*) FROM operator_qualification")[0][0] == 2
    assert idonei(amb, az, h, az.s1, service_id=p, on="2030-01-08") == {x}  # la nuova vale dal giorno 8


def test_chiusura_prima_dell_apertura_e_un_conflitto_di_stato_409_non_un_422(amb: Amb, az: Azienda) -> None:
    """Il CHECK `operator_qualification_intervallo` (fuso della sede cambiato dopo l'apertura) e un
    conflitto di stato (409), distinto dal trigger della qualifica non attiva (422)."""
    _, h = direzione(amb, az, az.s1)
    inf = qualifica(amb, az, h, "INF")
    x = operatore(amb, az, h, az.s1, "M001")

    def fuso(nome: str) -> None:
        with psycopg.connect(amb.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute("UPDATE site SET timezone = %s WHERE id = %s", (nome, az.s1))

    fuso("Pacific/Kiritimati")  # UTC+14: a quell'ora il giorno locale e quello dell'orologio
    assert qualifiche(amb, az, h, az.s1, x, 1, inf).status_code == 200
    prima = conteggio(amb, az)
    fuso("Pacific/Pago_Pago")  # UTC-11: il giorno locale e il precedente, prima di `valid_from`
    r = qualifiche(amb, az, h, az.s1, x, 2)  # chiusura con valid_to < valid_from
    assert r.status_code == 409, r.text
    assert conteggio(amb, az) == prima
    assert amb.righe(az, "SELECT count(*) FROM operator_qualification WHERE valid_to IS NOT NULL")[0][0] == 0


# --- qualifica disattivata (CA-CFG-007) e dipendenze dei cataloghi -----


def test_qualifica_disattivata_non_si_assegna_le_gia_assegnate_restano_e_i_cataloghi_le_contano(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, h = direzione(amb, az, az.s1)
    _, hb = direzione(amb, altra, altra.s1)
    inf, fis = qualifica(amb, az, h, "INF"), qualifica(amb, az, h, "FIS")
    estranea = qualifica(amb, altra, hb, "INF")
    x, y = operatore(amb, az, h, az.s1, "M001"), operatore(amb, az, h, az.s1, "M002")
    assert qualifiche(amb, az, h, az.s1, x, 1, inf).status_code == 200
    assert qualifiche(amb, az, h, az.s1, y, 1, inf).status_code == 200
    voce = {v["code"]: v for v in amb.client.get(amb.t(az, "qualifications"), headers=h).json()["items"]}
    assert voce["INF"]["used_by_operators"] == 2 and voce["FIS"]["used_by_operators"] == 0
    # disattivare una qualifica in uso e ammesso: la risposta riporta le dipendenze (anche gli operatori)
    r = amb.client.patch(amb.t(az, "qualifications", inf), headers={**h, **se(1)}, json={"active": False})
    assert r.status_code == 200 and r.json()["used_by_operators"] == 2
    dettaglio = amb.client.get(amb.t(az, "qualifications", inf), headers=h).json()
    assert dettaglio["used_by_operators"] == 2
    assert amb.client.get(amb.t(az, "equipment-types"), headers=h).json()["items"] == []
    # disattivata: nessuna NUOVA associazione, stesso errore di inesistente e di un'altra azienda
    z = operatore(amb, az, h, az.s1, "M003")
    prima = conteggio(amb, az)
    for sbagliata in (inf, str(uuid.uuid4()), estranea):
        r = qualifiche(amb, az, h, az.s1, z, 1, sbagliata)
        assert r.status_code == 422 and r.json()["field_errors"] == [
            {"field": "qualification_ids", "code": "qualifica_non_disponibile"}
        ], sbagliata
    assert conteggio(amb, az) == prima  # nessun effetto, nemmeno sulla versione
    assert amb.righe(az, "SELECT version FROM operator WHERE id = %s", uuid.UUID(z)) == [(1,)]
    # le associazioni gia fatte restano; mantenerle in un nuovo PUT non e una nuova assegnazione
    assert qualifiche(amb, az, h, az.s1, x, 2, inf, fis).status_code == 200  # INF resta, FIS e nuova
    assert idonei(amb, az, h, az.s1, qualification_id=inf) == {x, y}
    # si puo togliere; poi non si riassegna finche e disattivata
    assert qualifiche(amb, az, h, az.s1, x, 3, fis).status_code == 200
    assert qualifiche(amb, az, h, az.s1, x, 4, fis, inf).status_code == 422
    # la riattivazione la rende di nuovo assegnabile
    assert (
        amb.client.patch(
            amb.t(az, "qualifications", inf), headers={**h, **se(2)}, json={"active": True}
        ).status_code
        == 200
    )
    assert qualifiche(amb, az, h, az.s1, x, 4, fis, inf).status_code == 200


# --- If-Match, idempotenza, modifica -----


def test_if_match_e_idempotenza_nessuna_modifica_effettiva_nessuna_scrittura(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    inf = qualifica(amb, az, h, "INF")
    x = operatore(amb, az, h, az.s1, "M001")
    url = amb.s(az, az.s1, "operators", x)
    assert amb.client.get(url, headers=h).headers["etag"] == '"1"'
    # assente: 428; sbagliata: 412; entrambe senza effetti
    assert amb.client.patch(url, headers=h, json={"driving_eligible": False}).status_code == 428
    assert (
        amb.client.put(url + "/qualifications", headers=h, json={"qualification_ids": [inf]}).status_code
        == 428
    )
    assert amb.client.patch(url, headers={**h, **se(7)}, json={"driving_eligible": False}).status_code == 412
    assert qualifiche(amb, az, h, az.s1, x, 7, inf).status_code == 412
    assert amb.righe(az, "SELECT version, driving_eligible FROM operator")[0] == (1, True)
    assert amb.righe(az, "SELECT count(*) FROM operator_event WHERE action <> 'creato'")[0][0] == 0
    # una modifica: la versione avanza e ogni cambio ha il suo evento
    r = amb.client.patch(url, headers={**h, **se(1)}, json={"driving_eligible": False})
    assert r.status_code == 200 and r.headers["etag"] == '"2"' and r.json()["driving_eligible"] is False
    # stessi valori: nessuna scrittura, nessun evento, nessun incremento
    r = amb.client.patch(url, headers={**h, **se(2)}, json={"driving_eligible": False})
    assert r.status_code == 200 and r.json()["version"] == 2
    assert qualifiche(amb, az, h, az.s1, x, 2, inf).json()["version"] == 3
    r = qualifiche(amb, az, h, az.s1, x, 3, inf)  # stesso insieme
    assert r.status_code == 200 and r.json()["version"] == 3 and r.headers["etag"] == '"3"'
    eventi = amb.righe(az, "SELECT action FROM operator_event ORDER BY created_at, id")
    assert [e[0] for e in eventi] == ["creato", "guida_modificata", "qualifiche_aggiornate"]
    # la precondizione vecchia non passa piu
    assert amb.client.patch(url, headers={**h, **se(2)}, json={"first_name": "Altro"}).status_code == 412


def test_anagrafica_stato_guida_e_codice_immutabile(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    x = operatore(amb, az, h, az.s1, "M001", driving_eligible=True)
    url = amb.s(az, az.s1, "operators", x)
    # il codice e la sede principale non si cambiano; nessun campo = 422; motivo solo con non_attivo
    for corpo in (
        {"code": "ALTRO"},
        {"main_site_id": str(az.s2)},
        {},
        {"status": "non_attivo"},
        {"status": "attivo", "reason_code": "altro"},
        {"reason_code": "altro"},
        {"status": "sospeso"},
        {"first_name": "  "},
        {"status": "non_attivo", "reason_code": "Testo libero con spazi"},
        {"status": "non_attivo", "reason_code": "ferie"},  # ben formato ma fuori dall'elenco chiuso
        {"status": "non_attivo", "reason_code": "ferie_lunghe"},
    ):
        assert amb.client.patch(url, headers={**h, **se(1)}, json=corpo).status_code == 422, corpo
    assert amb.righe(az, "SELECT code, version FROM operator")[0] == ("M001", 1)
    r = amb.client.patch(
        url,
        headers={**h, **se(1)},
        json={"first_name": "Nuovo", "last_name": "Cognome nuovo", "driving_eligible": False},
    )
    assert r.status_code == 200
    assert (r.json()["first_name"], r.json()["last_name"], r.json()["driving_eligible"]) == (
        "Nuovo",
        "Cognome nuovo",
        False,
    )
    r = amb.client.patch(
        url, headers={**h, **se(2)}, json={"status": "non_attivo", "reason_code": "sospensione_temporanea"}
    )
    assert r.json()["status"] == "non_attivo" and r.json()["status_reason_code"] == "sospensione_temporanea"
    # non terminale: si riattiva, il motivo sparisce, lo storico resta
    r = amb.client.patch(url, headers={**h, **se(3)}, json={"status": "attivo"})
    assert r.status_code == 200 and r.json()["status"] == "attivo" and r.json()["status_reason_code"] is None
    azioni = [(e["action"], e["status_after"], e["reason_code"]) for e in r.json()["events"]]
    assert azioni == [
        ("creato", "attivo", None),
        ("anagrafica_modificata", None, None),
        ("guida_modificata", None, None),
        ("stato_cambiato", "non_attivo", "sospensione_temporanea"),
        ("stato_cambiato", "attivo", None),
    ]
    # il DB tiene il codice anche se qualcuno ci provasse
    assert amb.righe(az, "SELECT code FROM operator")[0] == ("M001",)


def test_codice_duplicato_409_senza_maiuscole_omonimi_segnalati_e_mai_uniti(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, h = direzione(amb, az, az.s1)
    _, hb = direzione(amb, altra, altra.s1)
    r = crea_op(amb, az, h, az.s1, "Mat-001", NOME, COGNOME)
    assert r.status_code == 201 and r.headers["etag"] == '"1"'
    primo = r.json()["operator"]
    assert r.json()["homonym_operator_ids"] == [] and r.json()["account"] is None
    assert r.json()["password_temporanea"] is None and primo["driving_eligible"] is True
    assert r.headers["location"].endswith(f"/operators/{primo['id']}")
    prima = conteggio(amb, az)
    for codice in ("Mat-001", "MAT-001", "mat-001"):  # anche con maiuscole diverse
        r = crea_op(amb, az, h, az.s1, codice, "Altro", "Nome")
        assert r.status_code == 409, codice
        assert NOME not in r.text and codice not in r.text  # risposta uniforme: niente codice ne nomi
    assert conteggio(amb, az) == prima
    # un'altra azienda puo usare lo stesso codice
    assert crea_op(amb, altra, hb, altra.s1, "MAT-001").status_code == 201
    # omonimi: due persone con lo stesso nome sono DUE operatori; la creazione li segnala, non li unisce
    r = crea_op(amb, az, h, az.s1, "Mat-002", NOME.upper(), COGNOME.lower())
    assert r.status_code == 201
    assert r.json()["homonym_operator_ids"] == [primo["id"]]
    assert r.json()["operator"]["id"] != primo["id"]
    assert amb.righe(az, "SELECT count(*) FROM operator")[0][0] == 2
    # gli omonimi di un'altra sede non si rivelano: nessun id, nemmeno segnalato
    amb.sede(h, az.s2)
    r = crea_op(amb, az, h, az.s2, "Mat-003", NOME, COGNOME)
    assert r.status_code == 201 and r.json()["homonym_operator_ids"] == []
    # codice fuori forma e campi ignoti: 422
    for corpo in (
        {"code": "", "first_name": "A", "last_name": "B"},
        {"code": "a b", "first_name": "A", "last_name": "B"},
        {"code": "ok", "first_name": "", "last_name": "B"},
        {"code": "ok", "first_name": "A", "last_name": "B", "main_site_id": str(az.s2)},
        {
            "code": "ok",
            "first_name": "A",
            "last_name": "B",
            "account_id": str(uuid.uuid4()),
            "new_account": {"username": "abc"},
        },
    ):
        assert amb.client.post(amb.s(az, az.s2, "operators"), headers=h, json=corpo).status_code == 422, corpo


# --- account: creato o collegato nella stessa transazione (D1) -----


def test_account_creato_nella_stessa_transazione_con_password_temporanea_una_volta(
    amb: Amb, az: Azienda
) -> None:
    _, h = direzione(amb, az, az.s1)
    r = crea_op(amb, az, h, az.s1, "M001", new_account={"username": "Operatore.Uno"})
    assert r.status_code == 201, r.text
    corpo = r.json()
    assert corpo["account"]["role_code"] == "operatore" and corpo["account"]["site_ids"] == [str(az.s1)]
    assert corpo["account"]["username"] == "operatore.uno" and corpo["account"]["status"] == "in_attesa"
    assert len(corpo["password_temporanea"]) == 8 and corpo["temp_expires_at"]
    assert corpo["operator"]["account_id"] == corpo["account"]["id"]
    # collegato nel database, una sola volta e per sempre
    riga = amb.righe(
        az, "SELECT operator_id, role_code FROM account WHERE id = %s", uuid.UUID(corpo["account"]["id"])
    )
    assert riga == [(uuid.UUID(corpo["operator"]["id"]), "operatore")]
    # la password non si rilegge: ne dal dettaglio ne dall'elenco, ne dall'account
    for url in (amb.s(az, az.s1, "operators", corpo["operator"]["id"]), amb.s(az, az.s1, "operators")):
        assert corpo["password_temporanea"] not in amb.client.get(url, headers=h).text
    assert corpo["password_temporanea"] not in amb.client.get(amb.t(az, "accounts"), headers=h).text
    detail = amb.client.get(amb.s(az, az.s1, "operators", corpo["operator"]["id"]), headers=h).json()
    assert detail["account_id"] == corpo["account"]["id"]
    assert [e["action"] for e in detail["events"]] == ["creato", "account_collegato"]
    # audit: creazione dell'account (come POST T/accounts) e collegamento, nella stessa transazione
    codici = {e[0] for e in amb.eventi(az, "")}
    assert {"account.create", "operatori.crea", "operatori.account_collega"} <= codici
    # nessun account duplicato: lo username e unico; l'operazione fallita non lascia nulla (rollback completo)
    prima = conteggio(amb, az)
    r = crea_op(amb, az, h, az.s1, "M002", new_account={"username": "operatore.uno"})
    assert r.status_code == 409
    assert conteggio(amb, az) == prima
    assert amb.righe(az, "SELECT count(*) FROM operator WHERE code = 'M002'")[0][0] == 0
    # un Amministrativo con deny sugli account ordinari gestisce operatori ma non ne crea l'account
    d, _ = amb.utente(az, D, [az.s1, az.s2])
    a, ha = amb.utente(az, A, [az.s1])
    amb.nega(az, a, d, "account.ordinari.gestire", None)
    amb.sede(ha, az.s1)
    prima = conteggio(amb, az)
    r = crea_op(amb, az, ha, az.s1, "M003", new_account={"username": "terzo.operatore"})
    assert r.status_code == 403
    assert conteggio(amb, az) == prima  # nemmeno l'operatore e rimasto
    # senza account la creazione riesce (PER-029): il deny riguarda solo gli account
    assert crea_op(amb, az, ha, az.s1, "M003").status_code == 201


def test_collegamento_di_un_account_operatore_esistente_della_stessa_azienda(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, h = amb.utente(az, A, [az.s1])  # Amministrativo della sola sede 1
    amb.sede(h, az.s1)
    o1, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1])
    o2, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1])
    fuori_ambito, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s2])
    amministrativo, _ = utente(amb.owner, az, ruolo=A, sedi=[az.s1])
    direttore, _ = utente(amb.owner, az, ruolo=D, sedi=[az.s1])
    estraneo, _ = utente(amb.owner, altra, ruolo=O, sedi=[altra.s1])
    disattivo, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1], stato="disattivato")
    prima = conteggio(amb, az)
    # account inesistente, di un'altra azienda o fuori dall'ambito: lo stesso 404, nessun effetto
    for ignoto in (uuid.uuid4(), estraneo, fuori_ambito, direttore):  # (un D non e gestibile da un A: 404)
        r = crea_op(amb, az, h, az.s1, "M001", account_id=str(ignoto))
        assert r.status_code == 404, ignoto
        assert str(ignoto) not in r.text
    # ruolo diverso da operatore o account disattivato: non collegabile (422), mai un collegamento forzato
    for non_collegabile in (amministrativo, disattivo):
        r = crea_op(amb, az, h, az.s1, "M001", account_id=str(non_collegabile))
        assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "account_non_collegabile"
    assert conteggio(amb, az) == prima  # nessun operatore rimasto
    # positivo
    r = crea_op(amb, az, h, az.s1, "M001", account_id=str(o1))
    assert r.status_code == 201 and r.json()["operator"]["account_id"] == str(o1)
    assert r.json()["account"] is None and r.json()["password_temporanea"] is None
    assert amb.righe(az, "SELECT operator_id FROM account WHERE id = %s", o1)[0][0] == uuid.UUID(
        r.json()["operator"]["id"]
    )
    # lo stesso account non si collega a un altro operatore: 409, e l'operatore non nasce
    prima = conteggio(amb, az)
    r = crea_op(amb, az, h, az.s1, "M002", account_id=str(o1))
    assert r.status_code == 409
    assert conteggio(amb, az) == prima
    assert crea_op(amb, az, h, az.s1, "M002", account_id=str(o2)).status_code == 201


def collega(
    amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, op: str, versione: int, **corpo: Any
) -> Any:
    return amb.client.post(
        amb.s(az, sede, "operators", op, "account"), headers={**h, **se(versione)}, json=corpo
    )


def senza_account_collegati(amb: Amb, az: Azienda) -> int:
    return int(amb.righe(az, "SELECT count(*) FROM account WHERE operator_id IS NOT NULL")[0][0])


def test_si_collega_solo_un_account_con_ambito_esattamente_la_sede_dell_operatore(
    amb: Amb, az: Azienda
) -> None:
    _, h = direzione(amb, az, az.s1)  # D con mandato su s1 e s2: l'ambito dell'attore non basta
    solo_s2, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s2])
    s1_e_s2, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1, az.s2])
    x = operatore(amb, az, h, az.s1, "M001")
    prima = conteggio(amb, az)
    for conto in (solo_s2, s1_e_s2):
        for r in (
            crea_op(amb, az, h, az.s1, "M002", account_id=str(conto)),
            collega(amb, az, h, az.s1, x, 1, account_id=str(conto)),
        ):
            assert r.status_code == 422, r.text
            assert r.json()["field_errors"][0]["code"] == "account_non_collegabile"
    assert conteggio(amb, az) == prima  # nessun operatore, evento o collegamento
    assert senza_account_collegati(amb, az) == 0
    # un account della sola sede dell'operatore si collega
    o1, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1])
    assert collega(amb, az, h, az.s1, x, 1, account_id=str(o1)).status_code == 200


def test_azione_account_collega_o_crea_solo_se_manca_un_account_non_disattivato(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    d, h = direzione(amb, az, az.s1)
    _, hd2 = direzione(amb, az)
    amb.sede(hd2, az.s2)
    x = operatore(amb, az, h, az.s1, "M001")
    y_s2 = operatore(amb, az, hd2, az.s2, "M002")
    o1, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1])
    o2, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1])
    estraneo, _ = utente(amb.owner, altra, ruolo=O, sedi=[altra.s1])
    url = amb.s(az, az.s1, "operators", x, "account")
    prima = conteggio(amb, az)
    # precondizione assente 428, diversa 412; corpo senza o con entrambi gli account 422
    assert amb.client.post(url, headers=h, json={"account_id": str(o1)}).status_code == 428
    assert collega(amb, az, h, az.s1, x, 9, account_id=str(o1)).status_code == 412
    non_validi: list[dict[str, Any]] = [
        {},
        {"account_id": str(o1), "new_account": {"username": "doppio.uno"}},
        {"altro": 1},
    ]
    for corpo in non_validi:
        assert collega(amb, az, h, az.s1, x, 1, **corpo).status_code == 422, corpo
    # account inesistente o di un'altra azienda: lo stesso 404; operatore di un'altra sede: 404 uniforme
    for ignoto in (uuid.uuid4(), estraneo):
        r = collega(amb, az, h, az.s1, x, 1, account_id=str(ignoto))
        assert r.status_code == 404 and str(ignoto) not in r.text
    assert collega(amb, az, h, az.s1, y_s2, 1, account_id=str(o1)).status_code == 404
    assert collega(amb, az, h, az.s1, str(uuid.uuid4()), 1, account_id=str(o1)).status_code == 404
    assert conteggio(amb, az) == prima
    # collega un account esistente: versione avanzata, evento e audit, nessuna password
    r = collega(amb, az, h, az.s1, x, 1, account_id=str(o1))
    assert r.status_code == 200 and r.headers["etag"] == '"2"', r.text
    assert r.json()["operator"]["account_id"] == str(o1) and r.json()["operator"]["version"] == 2
    assert r.json()["account"] is None and r.json()["password_temporanea"] is None
    # operatore con un account non disattivato: 409 (esistente o nuovo), nessun effetto
    prima = conteggio(amb, az)
    for corpo in ({"account_id": str(o2)}, {"new_account": {"username": "secondo.account"}}):
        r = collega(amb, az, h, az.s1, x, 2, **corpo)
        assert r.status_code == 409, r.text
        assert senza_account_collegati(amb, az) == 1
    assert conteggio(amb, az) == prima
    # dopo la disattivazione dell'account il nuovo collegamento e ammesso (esistente o nuovo)
    versione_account = amb.client.get(amb.t(az, "accounts", o1), headers=h).json()["version"]
    r = amb.client.post(
        amb.t(az, "accounts", o1, "deactivate"),
        headers={**h, **se(versione_account)},
        json={"reason_code": "prova"},
    )
    assert r.status_code == 200, r.text
    dettaglio = amb.client.get(amb.s(az, az.s1, "operators", x), headers=h).json()
    assert dettaglio["account_id"] is None  # l'account disattivato non conta
    r = collega(amb, az, h, az.s1, x, dettaglio["version"], account_id=str(o2))
    assert r.status_code == 200 and r.json()["operator"]["account_id"] == str(o2), r.text
    # ... e di nuovo, dopo averlo disattivato, con un account CREATO (password temporanea una sola volta)
    versione_account = amb.client.get(amb.t(az, "accounts", o2), headers=h).json()["version"]
    assert (
        amb.client.post(
            amb.t(az, "accounts", o2, "deactivate"),
            headers={**h, **se(versione_account)},
            json={"reason_code": "prova"},
        ).status_code
        == 200
    )
    v = amb.client.get(amb.s(az, az.s1, "operators", x), headers=h).json()["version"]
    r = collega(amb, az, h, az.s1, x, v, new_account={"username": "Nuovo.Operatore"})
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["account"]["role_code"] == "operatore" and corpo["account"]["site_ids"] == [str(az.s1)]
    assert len(corpo["password_temporanea"]) == 8 and corpo["temp_expires_at"]
    assert corpo["operator"]["account_id"] == corpo["account"]["id"]
    assert amb.righe(
        az, "SELECT operator_id FROM account WHERE id = %s", uuid.UUID(corpo["account"]["id"])
    ) == [(uuid.UUID(x),)]
    for url_lettura in (amb.s(az, az.s1, "operators", x), amb.s(az, az.s1, "operators")):
        assert corpo["password_temporanea"] not in amb.client.get(url_lettura, headers=h).text
    # tre account sono stati legati allo stesso operatore, uno solo non disattivato
    assert amb.righe(
        az,
        "SELECT count(*), count(*) FILTER (WHERE status <> 'disattivato') FROM account "
        "WHERE operator_id = %s",
        uuid.UUID(x),
    ) == [(3, 1)]
    eventi = amb.client.get(amb.s(az, az.s1, "operators", x), headers=h).json()["events"]
    assert [e["action"] for e in eventi] == ["creato"] + ["account_collegato"] * 3
    assert {e[0] for e in amb.eventi(az, "")} >= {"operatori.account_collega", "account.create"}
    assert d  # la Direzione e l'attore


def test_azione_account_collega_richiede_per_029_e_account_ordinari_deny_403_senza_effetti(
    amb: Amb, az: Azienda
) -> None:
    d, hd = direzione(amb, az, az.s1)
    x = operatore(amb, az, hd, az.s1, "M001")
    o1, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1])
    senza_ordinari, h_no_ord = amb.utente(az, A, [az.s1])
    amb.nega(az, senza_ordinari, d, "account.ordinari.gestire", None)
    amb.sede(h_no_ord, az.s1)
    senza_operatori, h_no_op = amb.utente(az, A, [az.s1])
    amb.nega(az, senza_operatori, d, PERMESSO_OPERATORI, az.s1)
    amb.sede(h_no_op, az.s1)
    _, h_operatore = amb.utente(az, O, [az.s1])
    prima = conteggio(amb, az)
    for h in (h_no_ord, h_no_op, h_operatore):
        for corpo in ({"account_id": str(o1)}, {"new_account": {"username": "negato.uno"}}):
            assert collega(amb, az, h, az.s1, x, 1, **corpo).status_code == 403, corpo
    # in creazione: l'Amministrativo senza account.ordinari.gestire non collega un account ESISTENTE
    # (ne crea un operatore) ma l'operatore senza account gli e consentito (PER-029)
    r = crea_op(amb, az, h_no_ord, az.s1, "M002", account_id=str(o1))
    assert r.status_code == 403
    assert amb.righe(az, "SELECT count(*) FROM operator WHERE code = 'M002'")[0][0] == 0
    assert conteggio(amb, az) == prima and senza_account_collegati(amb, az) == 0
    assert crea_op(amb, az, h_no_ord, az.s1, "M002").status_code == 201
    # il consentito (Amministrativo senza deny) collega
    _, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    assert collega(amb, az, ha, az.s1, x, 1, account_id=str(o1)).status_code == 200
    negati = {(e[1], e[2]) for e in amb.eventi(az, "operatori.account_collega") if e[1] == "negato"}
    assert ("negato", "permesso_negato") in negati


def test_collegamenti_concorrenti_sono_409_mai_500_simulati_in_modo_deterministico(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Le letture sotto blocco impediscono la corsa; le sue barriere (indice unico, trigger) sono simulate
    facendo credere alla lettura che l'altra transazione non abbia ancora collegato."""
    _, h = direzione(amb, az, az.s1)
    x, y = operatore(amb, az, h, az.s1, "M001"), operatore(amb, az, h, az.s1, "M002")
    o1, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1])
    o2, _ = utente(amb.owner, az, ruolo=O, sedi=[az.s1])
    assert collega(amb, az, h, az.s1, x, 1, account_id=str(o1)).status_code == 200
    prima = conteggio(amb, az)
    # a) l'operatore ha gia un account ma la lettura non lo vede: l'indice unico (23505) risponde 409
    monkeypatch.setattr(
        operatori,
        "_PER_ID_BLOCCO",
        text(operatori._PER_ID_BLOCCO.text.replace("a.status <> 'disattivato'", "false")),
    )
    r = collega(amb, az, h, az.s1, x, 2, account_id=str(o2))
    assert r.status_code == 409, r.text
    assert conteggio(amb, az) == prima
    assert ("negato", "operatore_con_account") in {
        (e[1], e[2]) for e in amb.eventi(az, "operatori.account_collega")
    }
    monkeypatch.undo()
    # b) l'account e gia collegato ma la lettura non lo vede: il trigger (23514) risponde 409
    letta_cieca = operatori._ACCOUNT.text.replace("a.operator_id,", "NULL::uuid,")
    assert letta_cieca != operatori._ACCOUNT.text
    monkeypatch.setattr(operatori, "_ACCOUNT", text(letta_cieca))
    r = collega(amb, az, h, az.s1, y, 1, account_id=str(o1))
    assert r.status_code == 409, r.text
    r = crea_op(amb, az, h, az.s1, "M003", account_id=str(o1))
    assert r.status_code == 409, r.text
    assert conteggio(amb, az) == prima
    assert senza_account_collegati(amb, az) == 1
    assert ("negato", "account_gia_collegato") in {
        (e[1], e[2]) for e in amb.eventi(az, "operatori.account_collega")
    }


# --- INT-16: due aziende, due sedi -----


def test_int_16_due_aziende_due_sedi_direzione_amministrativo_deny_operatore(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    d, hd = direzione(amb, az, az.s1)
    _, hd2 = direzione(amb, az)  # per la sede 2
    amb.sede(hd2, az.s2)
    _, h_altra = direzione(amb, altra, altra.s1)
    _, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    a_deny, ha_deny = amb.utente(az, A, [az.s1])
    amb.nega(az, a_deny, d, PERMESSO_OPERATORI, az.s1)
    amb.sede(ha_deny, az.s1)
    _, ho = amb.utente(az, O, [az.s1])
    inf = qualifica(amb, az, hd, "INF")
    inf_altra = qualifica(amb, altra, h_altra, "INF")
    op1 = operatore(amb, az, hd, az.s1, "M001")
    op2 = operatore(amb, az, hd2, az.s2, "M001-S2")
    op_altra = operatore(amb, altra, h_altra, altra.s1, "M001")  # stesso codice, altra azienda

    def chiama(h: dict[str, str], sede: uuid.UUID, op: str, tenant: Azienda | None = None) -> dict[str, int]:
        t = tenant or az
        url = amb.s(t, sede, "operators")

        def versione() -> int:  # la precondizione giusta, se l'attore puo leggere; altrimenti una qualunque
            r = amb.client.get(f"{url}/{op}", headers=h)
            return int(r.json()["version"]) if r.status_code == 200 else 1

        return {
            "elenco": amb.client.get(url, headers=h).status_code,
            "crea": crea_op(amb, t, h, sede, f"N-{uuid.uuid4().hex[:8]}").status_code,
            "dettaglio": amb.client.get(f"{url}/{op}", headers=h).status_code,
            "modifica": amb.client.patch(
                f"{url}/{op}", headers={**h, **se(versione())}, json={"driving_eligible": False}
            ).status_code,
            "qualifiche": amb.client.put(
                f"{url}/{op}/qualifications", headers={**h, **se(versione())}, json={"qualification_ids": []}
            ).status_code,
        }

    # Direzione con mandato su tutta l'azienda: tutto sulla propria sede attiva
    ok = chiama(hd, az.s1, op1)
    assert ok == {"elenco": 200, "crea": 201, "dettaglio": 200, "modifica": 200, "qualifiche": 200}
    # Amministrativo con ambito sulla sede: stessa cosa (PER-029 = S)
    assert chiama(ha, az.s1, op1)["crea"] == 201 and chiama(ha, az.s1, op1)["elenco"] == 200
    # Amministrativo con deny sulla chiave di quella sede: 403 su ogni rotta, nessun effetto
    n = conteggio(amb, az)
    assert set(chiama(ha_deny, az.s1, op1).values()) == {403}
    assert conteggio(amb, az) == n
    # Operatore: negato su ogni rotta (non e un utente dell'hub)
    assert set(chiama(ho, az.s1, op1).values()) == {403}
    assert conteggio(amb, az) == n
    # sede fuori dall'ambito dell'Amministrativo: 404 uniforme (anche per un operatore esistente)
    assert set(chiama(ha, az.s2, op2).values()) == {404}
    # sede del percorso diversa dal contesto della sessione: 409
    assert set(chiama(hd, az.s2, op2).values()) == {409}
    # un operatore di un'ALTRA sede, raggiunto dal percorso della sede attiva: 404 uniforme
    for verbo, r in (
        ("dettaglio", amb.client.get(amb.s(az, az.s1, "operators", op2), headers=hd)),
        (
            "modifica",
            amb.client.patch(
                amb.s(az, az.s1, "operators", op2), headers={**hd, **se(1)}, json={"driving_eligible": False}
            ),
        ),
        ("qualifiche", qualifiche(amb, az, hd, az.s1, op2, 1, inf)),
    ):
        assert r.status_code == 404, verbo
        assert (
            r.json()["code"]
            == amb.client.get(amb.s(az, az.s1, "operators", str(uuid.uuid4())), headers=hd).json()["code"]
        )
    # tra aziende: operatore, sede e qualifica di un'altra azienda non esistono per l'attore
    assert amb.client.get(amb.s(az, az.s1, "operators", op_altra), headers=hd).status_code == 404
    assert (
        amb.client.get(amb.s(altra, altra.s1, "operators", op1), headers=hd).status_code == 404
    )  # percorso altra azienda
    assert set(chiama(hd, az.s1, op_altra, altra).values()) == {404}
    assert (
        qualifiche(amb, az, hd, az.s1, op1, 99, inf_altra).status_code == 412
    )  # la versione si controlla prima
    r = amb.client.get(amb.s(az, az.s1, "operators", op1), headers=hd)
    r = qualifiche(amb, az, hd, az.s1, op1, r.json()["version"], inf_altra)
    assert r.status_code == 422  # la qualifica di un'altra azienda e come una inesistente
    # l'elenco di ciascuna sede ha solo i suoi operatori, mai quelli dell'altra azienda
    elenco_s1 = {x["code"] for x in amb.client.get(amb.s(az, az.s1, "operators"), headers=hd).json()["items"]}
    assert "M001-S2" not in elenco_s1 and "M001" in elenco_s1
    elenco_s2 = {
        x["code"] for x in amb.client.get(amb.s(az, az.s2, "operators"), headers=hd2).json()["items"]
    }
    assert elenco_s2 == {"M001-S2"}
    assert {
        x["code"]
        for x in amb.client.get(amb.s(altra, altra.s1, "operators"), headers=h_altra).json()["items"]
    } == {"M001"}
    # audit: negazioni con motivi fissi, mai nomi
    negati = {(e[1], e[2]) for e in amb.eventi(az, "operatori.") if e[1] == "negato"}
    assert ("negato", "permesso_negato") in negati
    assert {e[2] for e in amb.eventi(az, "operatori.") if e[1] == "negato"} <= {
        "permesso_negato",
        "ruolo_non_consentito",
        "operatore_non_disponibile",
        "versione_diversa",
        "qualifica_non_disponibile",
        "tenant_diverso",
    }
    assert amb.righe(altra, "SELECT count(*) FROM operator")[0][0] == 1  # l'altra azienda non e stata toccata
    assert amb.righe(altra, "SELECT driving_eligible FROM operator")[0][0] is True


def test_elenco_con_filtri_e_paginazione(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    inf = qualifica(amb, az, h, "INF")
    p = prestazione(amb, az, h, "P1", (inf, 1))
    ids = [operatore(amb, az, h, az.s1, f"M{n:03d}") for n in range(5)]
    for i in ids[:3]:
        assert qualifiche(amb, az, h, az.s1, i, 1, inf).status_code == 200
    visti: list[str] = []
    cursore: str | None = None
    for _ in range(5):
        params: dict[str, Any] = {"limit": 2, "service_id": p}
        if cursore:
            params["cursor"] = cursore
        r = amb.client.get(amb.s(az, az.s1, "operators"), headers=h, params=params)
        assert r.status_code == 200
        visti += [x["id"] for x in r.json()["items"]]
        cursore = r.json()["next_cursor"]
        if cursore is None:
            break
    assert sorted(visti) == sorted(ids[:3]) and len(visti) == 3 and visti == sorted(visti)
    r = amb.client.get(amb.s(az, az.s1, "operators"), headers=h, params={"service_id": str(uuid.uuid4())})
    assert r.status_code == 404
    # una prestazione DISATTIVATA non si propone (scelta provvisoria): come inesistente, 404 uniforme
    ignota = r.json()["code"]
    r = amb.client.patch(amb.t(az, "services", p), headers={**h, **se(2)}, json={"active": False})
    assert r.status_code == 200, r.text
    r = amb.client.get(amb.s(az, az.s1, "operators"), headers=h, params={"service_id": p})
    assert r.status_code == 404 and r.json()["code"] == ignota
    r = amb.client.get(amb.s(az, az.s1, "operators"), headers=h, params={"limit": 0})
    assert r.status_code == 422
    assert len(idonei(amb, az, h, az.s1)) == 5


# --- L12: i nomi non compaiono da nessuna parte tranne la risposta della rotta -----


def test_nomi_degli_operatori_assenti_da_log_audit_eventi_outbox_e_messaggi_d_errore(
    amb: Amb, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    _, h = direzione(amb, az, az.s1)
    inf = qualifica(amb, az, h, "INF")
    risposte: list[Any] = []
    r = crea_op(amb, az, h, az.s1, "M001", NOME, COGNOME, new_account={"username": "nome.sintetico"})
    assert r.status_code == 201 and NOME in r.text  # la risposta della rotta, e solo quella, li riporta
    x = r.json()["operator"]["id"]
    url = amb.s(az, az.s1, "operators", x)
    risposte += [
        crea_op(amb, az, h, az.s1, "M001", NOME, COGNOME),  # 409
        crea_op(amb, az, h, az.s1, "M002", NOME, COGNOME, account_id=str(uuid.uuid4())),  # 404
        crea_op(amb, az, h, az.s1, "M003", NOME, COGNOME, extra="x"),  # 422
        amb.client.patch(url, headers={**h, **se(9)}, json={"first_name": NOME + "x"}),  # 412
        amb.client.patch(url, headers=h, json={"last_name": COGNOME + "x"}),  # 428
        amb.client.patch(url, headers={**h, **se(1)}, json={"first_name": ""}),  # 422
        amb.client.get(amb.s(az, az.s1, "operators", str(uuid.uuid4())), headers=h),  # 404
        qualifiche(amb, az, h, az.s1, x, 1, str(uuid.uuid4())),  # 422
    ]
    assert [r.status_code for r in risposte] == [409, 404, 422, 412, 428, 422, 404, 422]
    for r in risposte:
        assert NOME.lower() not in r.text.lower() and COGNOME.lower() not in r.text.lower(), r.text
    assert qualifiche(amb, az, h, az.s1, x, 1, inf).status_code == 200
    r = amb.client.patch(url, headers={**h, **se(2)}, json={"status": "non_attivo", "reason_code": "altro"})
    assert r.status_code == 200 and COGNOME in r.text
    amb.client.get(url, headers=h)
    amb.client.get(amb.s(az, az.s1, "operators"), headers=h)
    # audit, eventi degli operatori, eventi di stato degli account, outbox, job: nessun nome
    for tabella in ("security_audit_event", "operator_event", "account_status_event", "catalog_event"):
        tutto = json.dumps(amb.righe(az, f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
        assert NOME.lower() not in tutto.lower() and COGNOME.lower() not in tutto.lower(), tabella
    with psycopg.connect(amb.owner) as c:  # outbox e job tecnici non sono per azienda: tutte le righe
        for tabella in ("tec_outbox", "tec_job"):
            tutto = " ".join(str(r[0]) for r in c.execute(f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
            assert NOME.lower() not in tutto.lower() and COGNOME.lower() not in tutto.lower(), tabella
    # il registro di audit ha eventi (e quindi la prova non e vuota) con soli codici e UUID
    assert {e[0] for e in amb.eventi(az, "operatori.")} >= {"operatori.crea", "operatori.modifica"}
    # log dell'applicazione (record, stdout, stderr)
    fuori = capfd.readouterr()
    tracce = (caplog.text + fuori.out + fuori.err).lower()
    assert NOME.lower() not in tracce and COGNOME.lower() not in tracce
    # il database conserva i nomi solo in `operator` (e il nome visualizzato dell'account creato)
    assert amb.righe(az, "SELECT first_name, last_name FROM operator")[0] == (NOME, COGNOME)


# --- W-STA-007: abilitazione alla guida (REQ-STA-007, CA-STA-007-01, TV-STA-007, GX-STA-007) -----


def test_tv_sta_007_guida_non_filtra_l_idoneita_e_il_non_autorizzato_non_e_conducente(
    amb: Amb, az: Azienda
) -> None:
    _, h = direzione(amb, az, az.s1)
    inf = qualifica(amb, az, h, "INF")
    p = prestazione(amb, az, h, "P1", (inf, 1))
    guida = operatore(amb, az, h, az.s1, "G1")  # default: abilitato
    no_guida = operatore(amb, az, h, az.s1, "G2", driving_eligible=False)
    for i in (guida, no_guida):
        assert qualifiche(amb, az, h, az.s1, i, 1, inf).status_code == 200
    # GX-STA-007: l'elenco degli idonei alla prestazione e identico, con o senza abilitazione alla guida
    assert idonei(amb, az, h, az.s1, service_id=p) == {guida, no_guida}
    # mai conducente: il filtro lo esclude, per vero e per falso sono complementari
    assert idonei(amb, az, h, az.s1, driving_eligible="true") == {guida}
    assert idonei(amb, az, h, az.s1, driving_eligible="false") == {no_guida}
    assert idonei(amb, az, h, az.s1, service_id=p, driving_eligible="true") == {guida}
    assert idonei(amb, az, h, az.s1) == {guida, no_guida}
    # un operatore non attivo non e conducente neanche se autorizzato
    r = amb.client.patch(
        amb.s(az, az.s1, "operators", guida),
        headers={**h, **se(2)},
        json={"status": "non_attivo", "reason_code": "sospensione_temporanea"},
    )
    assert r.status_code == 200, r.text
    assert idonei(amb, az, h, az.s1, driving_eligible="true") == set()
    # il cambio ha storico (D6); riabilitare riporta il conducente
    url = amb.s(az, az.s1, "operators", no_guida)
    r = amb.client.patch(url, headers={**h, **se(2)}, json={"driving_eligible": True})
    assert r.status_code == 200, r.text
    assert r.json()["events"][0]["action"] == "creato"
    assert r.json()["events"][-1]["action"] == "guida_modificata"
    assert r.json()["events"][-1]["driving_eligible_after"] is True
    assert idonei(amb, az, h, az.s1, driving_eligible="true") == {no_guida}
    r = amb.client.patch(url, headers={**h, **se(3)}, json={"driving_eligible": False})
    assert r.json()["events"][-1]["driving_eligible_after"] is False
    assert idonei(amb, az, h, az.s1, driving_eligible="true") == set()
    assert (
        amb.client.get(amb.s(az, az.s1, "operators"), headers=h, params={"driving_eligible": "x"}).status_code
        == 422
    )


def test_sta_007_nessuna_preferenza_di_guida_nello_schema_ne_nell_openapi(amb: Amb, az: Azienda) -> None:
    parole = ("prefer", "favorit", "driver_pref", "conducente_pref")
    colonne = [
        r[0]
        for r in amb.righe(
            az,
            "SELECT column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name IN ('operator', 'operator_event')",
        )
    ]
    assert "driving_eligible" in colonne and colonne
    assert not [c for c in colonne if any(w in c.lower() for w in parole)], colonne
    spec = amb.client.get("/openapi.json").json()
    trovati: list[str] = []
    for percorso, ops in spec["paths"].items():
        if "/operators" not in percorso:
            continue
        for operazione in ops.values():
            trovati += [q["name"] for q in operazione.get("parameters", [])]
    assert "driving_eligible" in trovati and "service_id" in trovati
    assert not [n for n in trovati if any(w in n.lower() for w in parole)], trovati
    schemi = json.dumps(spec["components"]["schemas"]).lower()
    nomi = {k.lower() for k in spec["components"]["schemas"]}
    assert not [n for n in nomi if "prefer" in n or "favorit" in n]
    assert '"prefer' not in schemi and "preferenza" not in schemi and "preferred" not in schemi


def test_sta_009_nessuna_preferenza_ne_zona_nello_schema_ne_nell_openapi(amb: Amb, az: Azienda) -> None:
    """CA-STA-009-01 / GX-STA-009: la ricerca di un operatore non puo dipendere da preferenze personali o
    zone preferite, perche nessuna tabella delle risorse e nessuna rotta degli operatori le modella."""
    parole = ("prefer", "favorit", "zona", "zone", "territor", "area_pref", "gradiment", "wish", "desider")
    tabelle = (
        "operator",
        "operator_qualification",
        "operator_event",
        "operator_site_assignment",
        "operator_transfer_request",
    )
    colonne = [
        f"{r[0]}.{r[1]}"
        for r in amb.righe(
            az,
            "SELECT table_name, column_name FROM information_schema.columns "
            "WHERE table_schema = 'public' AND table_name = ANY(%s)",
            list(tabelle),
        )
    ]
    assert {c.split(".")[0] for c in colonne} == set(tabelle), colonne
    assert not [c for c in colonne if any(w in c.lower() for w in parole)], colonne
    spec = amb.client.get("/openapi.json").json()
    parametri: list[str] = []
    for percorso, ops in spec["paths"].items():
        if not any(k in percorso for k in ("/operators", "/transfer-requests", "/transfer-candidates")):
            continue
        for operazione in ops.values():
            parametri += [q["name"] for q in operazione.get("parameters", [])]
    assert "service_id" in parametri
    assert not [n for n in parametri if any(w in n.lower() for w in parole)], parametri
    for nome, schema in spec["components"]["schemas"].items():
        if any(k in nome.lower() for k in ("operat", "transfer", "assignment", "candidat")):
            campi = list(schema.get("properties", {}))
            assert not [c for c in campi if any(w in c.lower() for w in parole)], (nome, campi)
