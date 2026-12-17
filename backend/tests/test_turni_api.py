"""Turni spezzati e pause via API (W-STA-005; REQ-STA-005, CA-STA-005-01, TV-STA-005, GX-STA-005, BR-RES-002,
INT-16).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE, orologio finto del server
(2030-01-07 08:00 UTC = 09:00 a Roma). Provati: TV-STA-005 (due intervalli di lavoro con una pausa, salvati
come segmenti; l'oracolo sui segmenti riletti esclude la visita che attraversa la pausa o la lacuna e quella
che termina oltre il turno; una pausa manuale aggiunta con PATCH crea una nuova revisione e una visita prima
ammessa diventa esclusa), nessun turno inferito (giorno senza revisione = nessun turno), storico delle
revisioni, 409 `turno_esistente` e `revisione_superata`, nessuna nuova revisione con segmenti identici, 422 con
il campo del segmento (pausa fuori dal lavoro, ora inesistente al passaggio all'ora legale), giorno passato,
operatore non attivo, sede effettiva con un trasferimento a meta giornata (409 `sede_non_effettiva`, turno
della destinazione ammesso), INT-16 (altra sede e altra azienda: 404 uniforme; Operatore e Amministrativo con
deny: 403 con audit) e nomi degli operatori assenti dall'audit. Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di SQL e commenti nei test)

from __future__ import annotations

import uuid
import zoneinfo
from collections.abc import Iterator
from datetime import date, datetime
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from hcm_backend.turni import Segmento, attivita_ammessa, istante_locale
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import COGNOME, NOME, inserisci_operatore, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova

pytestmark = pytest.mark.db
ROMA = zoneinfo.ZoneInfo("Europe/Rome")
G = date(2030, 1, 8)  # domani rispetto all'orologio finto
PERMESSO = "operativo.turni.importare"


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


def h(ora: str, giorno: date = G) -> datetime:
    return istante_locale(giorno, ora, ROMA)


def seg(tipo: str, da: str, a: str) -> dict[str, str]:
    return {"kind": tipo, "start": da, "end": a}


def direzione(amb: Amb, az: Azienda, sede: uuid.UUID) -> tuple[uuid.UUID, dict[str, str]]:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, sede)
    return d, hd


def operatore(amb: Amb, az: Azienda, hd: dict[str, str], sede: uuid.UUID, codice: str) -> str:
    corpo = {"code": codice, "first_name": NOME, "last_name": COGNOME}
    r = amb.client.post(amb.s(az, sede, "operators"), headers=hd, json=corpo)
    assert r.status_code == 201, r.text
    return str(r.json()["operator"]["id"])


def crea(
    amb: Amb,
    az: Azienda,
    hd: dict[str, str],
    sede: uuid.UUID,
    op: str,
    *segmenti: dict[str, str],
    giorno: date = G,
) -> Any:
    corpo = {"operator_id": op, "service_date": giorno.isoformat(), "segments": list(segmenti)}
    return amb.client.post(amb.s(az, sede, "shifts"), headers=hd, json=corpo)


def modifica(
    amb: Amb, az: Azienda, hd: dict[str, str], sede: uuid.UUID, rev: str, *segmenti: dict[str, str]
) -> Any:
    return amb.client.patch(amb.s(az, sede, "shifts", rev), headers=hd, json={"segments": list(segmenti)})


def elenco(amb: Amb, az: Azienda, hd: dict[str, str], sede: uuid.UUID, **query: Any) -> Any:
    parametri = {"from": G.isoformat(), "to": G.isoformat(), **query}
    return amb.client.get(amb.s(az, sede, "shifts"), headers=hd, params=parametri)


def segmenti(turno: dict[str, Any]) -> list[Segmento]:
    return [
        Segmento(datetime.fromisoformat(s["starts_at"]), datetime.fromisoformat(s["ends_at"]), s["kind"])
        for s in turno["segments"]
    ]


def test_tv_sta_005_due_intervalli_con_pausa_visita_esclusa_e_pausa_manuale(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az, az.s1)
    op = operatore(amb, az, hd, az.s1, "M001")
    # nessun turno inferito: senza dati nessun turno, nemmeno standard
    r = elenco(amb, az, hd, az.s1)
    assert r.status_code == 200, r.text
    assert r.json()["items"] == [] and r.json()["timezone"] == "Europe/Rome"
    r = crea(
        amb,
        az,
        hd,
        az.s1,
        op,
        seg("lavoro", "08:00", "12:00"),
        seg("pausa", "10:00", "10:15"),
        seg("lavoro", "15:00", "19:00"),
    )
    assert r.status_code == 201, r.text
    t1 = r.json()
    assert (t1["revision_no"], t1["source_kind"], t1["current"], t1["work_minutes"]) == (
        1,
        "manuale",
        True,
        465,
    )
    assert [(s["kind"], s["local_start"], s["local_end"]) for s in t1["segments"]] == [
        ("lavoro", "08:00", "10:00"),
        ("pausa", "10:00", "10:15"),
        ("lavoro", "10:15", "12:00"),
        ("lavoro", "15:00", "19:00"),
    ]
    assert t1["segments"][0]["starts_at"].startswith("2030-01-08T07:00:00")  # UTC: ora locale - 1
    letti = segmenti(elenco(amb, az, hd, az.s1).json()["items"][0])
    assert not attivita_ammessa(letti, h("09:30"), h("10:30"))  # attraversa la pausa
    assert not attivita_ammessa(letti, h("11:30"), h("15:30"))  # attraversa la lacuna del turno spezzato
    assert not attivita_ammessa(letti, h("18:30"), h("19:30"))  # rientro oltre il turno
    assert attivita_ammessa(letti, h("16:00"), h("17:00"))
    # pausa manuale nel secondo intervallo: nuova revisione, la visita delle 16 non e piu ammessa
    r = modifica(
        amb,
        az,
        hd,
        az.s1,
        t1["id"],
        seg("lavoro", "08:00", "12:00"),
        seg("pausa", "10:00", "10:15"),
        seg("lavoro", "15:00", "19:00"),
        seg("pausa", "16:30", "17:00"),
    )
    assert r.status_code == 200, r.text
    t2 = r.json()
    assert (t2["revision_no"], t2["supersedes_id"], t2["current"]) == (2, t1["id"], True)
    assert not attivita_ammessa(segmenti(t2), h("16:00"), h("17:00"))
    # storico: due revisioni, la prima superata; senza storico solo la corrente
    assert [x["id"] for x in elenco(amb, az, hd, az.s1).json()["items"]] == [t2["id"]]
    storico = elenco(amb, az, hd, az.s1, include_superseded="true").json()["items"]
    assert [(x["revision_no"], x["current"]) for x in storico] == [(1, False), (2, True)]
    # modificare la revisione superata: 409 senza scritture; segmenti identici: nessuna nuova revisione
    r = modifica(amb, az, hd, az.s1, t1["id"], seg("lavoro", "08:00", "12:00"))
    assert r.status_code == 409 and r.json()["code"] == "revisione_superata"
    r = modifica(
        amb,
        az,
        hd,
        az.s1,
        t2["id"],
        seg("lavoro", "15:00", "19:00"),
        seg("pausa", "16:30", "17:00"),
        seg("lavoro", "08:00", "12:00"),
        seg("pausa", "10:00", "10:15"),
    )
    assert r.status_code == 200 and r.json()["id"] == t2["id"]
    # giorno senza turno esplicito: revisione vuota
    r = modifica(amb, az, hd, az.s1, t2["id"])
    assert r.status_code == 200 and r.json()["segments"] == [] and r.json()["revision_no"] == 3
    # secondo POST sullo stesso giorno: 409
    r = crea(amb, az, hd, az.s1, op, seg("lavoro", "08:00", "12:00"))
    assert r.status_code == 409 and r.json()["code"] == "turno_esistente"
    assert len(amb.righe(az, "SELECT id FROM shift_revision")) == 3


def test_segmenti_giorno_e_operatore_non_validi(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az, az.s1)
    op = operatore(amb, az, hd, az.s1, "M002")
    r = crea(amb, az, hd, az.s1, op, seg("lavoro", "08:00", "12:00"), seg("pausa", "13:00", "13:30"))
    assert r.status_code == 422
    assert r.json()["field_errors"] == [{"field": "segments.1", "code": "pausa_fuori_lavoro"}]
    # 2030-03-31: alle 02:00 si passa alle 03:00, le 02:30 non esistono; il giorno prima si
    r = crea(amb, az, hd, az.s1, op, seg("lavoro", "02:30", "06:00"), giorno=date(2030, 3, 31))
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "segments.0", "code": "ora_inesistente"}
    ]
    r = crea(amb, az, hd, az.s1, op, seg("lavoro", "01:00", "06:00"), giorno=date(2030, 3, 31))
    assert r.status_code == 201 and r.json()["work_minutes"] == 240  # giorno di 23 ore
    r = crea(amb, az, hd, az.s1, op, seg("lavoro", "02:30", "06:00"), giorno=date(2030, 3, 30))
    assert r.status_code == 201
    r = crea(amb, az, hd, az.s1, op, seg("lavoro", "08:00", "12:00"), giorno=date(2030, 1, 6))
    assert r.status_code == 422 and r.json()["field_errors"][0]["field"] == "service_date"
    r = crea(amb, az, hd, az.s1, op, seg("lavoro", "25:00", "26:00"))
    assert r.status_code == 422  # forma
    fermo = inserisci_operatore(amb.owner, az.id, az.s1, "M003", stato="non_attivo")
    r = crea(amb, az, hd, az.s1, str(fermo), seg("lavoro", "08:00", "12:00"))
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "operatore_non_attivo"
    r = elenco(amb, az, hd, az.s1, to="2030-03-31")
    assert r.status_code == 422  # finestra oltre 62 giorni


def test_sede_effettiva_con_trasferimento_a_meta_giornata(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az, az.s1)
    op = operatore(amb, az, hd, az.s1, "M004")
    r = amb.client.post(
        amb.s(az, az.s1, "operators", op, "site-assignments"),
        headers=hd,
        json={
            "destination_site_id": str(az.s2),
            "starts_at": h("13:00").isoformat(),
            "ends_at": h("13:00", date(2030, 1, 10)).isoformat(),
        },
    )
    assert r.status_code == 201, r.text
    r = crea(amb, az, hd, az.s1, op, seg("lavoro", "08:00", "12:00"), seg("lavoro", "14:00", "18:00"))
    assert r.status_code == 409 and r.json()["code"] == "sede_non_effettiva"
    assert crea(amb, az, hd, az.s1, op, seg("lavoro", "08:00", "12:00")).status_code == 201
    amb.sede(hd, az.s2)
    r = crea(amb, az, hd, az.s2, op, seg("lavoro", "14:00", "18:00"))
    assert r.status_code == 201, r.text  # stesso giorno, turno della destinazione
    r = crea(amb, az, hd, az.s2, op, seg("lavoro", "08:00", "12:00"), giorno=date(2030, 1, 12))
    assert (
        r.status_code == 404 and r.json()["code"] != "sede_non_effettiva"
    )  # mai della destinazione quel giorno
    assert [x["service_date"] for x in elenco(amb, az, hd, az.s2).json()["items"]] == ["2030-01-08"]
    # turno nato prima di un trasferimento che copre tutto il giorno: non si modifica, ma si puo togliere
    amb.sede(hd, az.s1)
    rimasto = crea(amb, az, hd, az.s1, op, seg("lavoro", "08:00", "12:00"), giorno=date(2030, 1, 20)).json()
    r = amb.client.post(
        amb.s(az, az.s1, "operators", op, "site-assignments"),
        headers=hd,
        json={
            "destination_site_id": str(az.s2),
            "starts_at": h("00:00", date(2030, 1, 19)).isoformat(),
            "ends_at": h("00:00", date(2030, 1, 22)).isoformat(),
        },
    )
    assert r.status_code == 201, r.text
    assert modifica(amb, az, hd, az.s1, rimasto["id"], seg("lavoro", "09:00", "12:00")).status_code == 404
    r = modifica(amb, az, hd, az.s1, rimasto["id"])
    assert r.status_code == 200 and r.json()["segments"] == [] and r.json()["revision_no"] == 2


def test_int_16_altra_sede_altra_azienda_ruoli_e_audit_senza_nomi(amb: Amb, az: Azienda) -> None:
    d, hd = direzione(amb, az, az.s1)
    op = operatore(amb, az, hd, az.s1, "M005")
    t = crea(amb, az, hd, az.s1, op, seg("lavoro", "08:00", "12:00")).json()
    # altra sede della stessa azienda: turno e operatore come inesistenti
    amb.sede(hd, az.s2)
    assert modifica(amb, az, hd, az.s2, t["id"], seg("lavoro", "08:00", "11:00")).status_code == 404
    assert crea(amb, az, hd, az.s2, op, seg("lavoro", "08:00", "11:00")).status_code == 404
    assert modifica(amb, az, hd, az.s2, str(uuid.uuid4()), seg("lavoro", "08:00", "11:00")).status_code == 404
    assert elenco(amb, az, hd, az.s2).json()["items"] == []
    # altra azienda
    altra = azienda_nuova(amb.owner)
    _, hx = direzione(amb, altra, altra.s1)
    assert modifica(amb, altra, hx, altra.s1, t["id"], seg("lavoro", "08:00", "11:00")).status_code == 404
    assert crea(amb, altra, hx, altra.s1, op, seg("lavoro", "08:00", "11:00")).status_code == 404
    # Amministrativo della sede: consentito; con deny sulla sede: 403 su tutte le rotte, con audit
    a, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    r = modifica(amb, az, ha, az.s1, t["id"], seg("lavoro", "08:00", "11:00"))
    assert r.status_code == 200, r.text
    t2 = r.json()
    amb.nega(az, a, d, PERMESSO, az.s1)
    assert elenco(amb, az, ha, az.s1).status_code == 403
    assert (
        crea(amb, az, ha, az.s1, op, seg("lavoro", "08:00", "11:00"), giorno=date(2030, 1, 9)).status_code
        == 403
    )
    assert modifica(amb, az, ha, az.s1, t2["id"], seg("lavoro", "08:00", "10:00")).status_code == 403
    # Operatore: 403 (guardia di sede)
    _, ho = amb.utente(az, O, [az.s1])
    assert elenco(amb, az, ho, az.s1).status_code == 403
    negati = [e for e in amb.eventi(az, "turni.") if e[1] == "negato"]
    assert {e[0] for e in negati} >= {"turni.elenco", "turni.crea", "turni.modifica"}
    consentiti = [e for e in amb.eventi(az, "turni.") if e[1] == "consentito"]
    assert [e[0] for e in consentiti] == ["turni.crea", "turni.modifica"]
    assert all(e[5] == "shift_revision" and e[6] == PERMESSO for e in consentiti)
    testo = repr(amb.righe(az, "SELECT * FROM security_audit_event"))
    assert NOME not in testo and COGNOME not in testo
