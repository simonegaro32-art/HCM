"""Turni da Excel via API (W-STA-003, W-STA-015; REQ-STA-003, CA-STA-003-01, REQ-STA-015, CA-STA-015-01,
HCM-08:135-138, DEC-78, INT-16).

Sessioni reali, ruolo applicativo reale, RLS FORCE, orologio finto (2030-01-07 08:00 UTC = 09:00 a Roma).
Provati: modello scaricabile; CA-STA-003-01 (import di una settimana e di un mese, modifica manuale di un
turno, nuovi intervalli nel piano, nessun servizio esterno); CA-STA-015-01 (turno modificato a mano, nuovo
Excel sullo stesso periodo: prevale, storico delle revisioni, turno fuori ambito, altra sede e altri giorni,
invariato); chi perde turni (avviso e `accept_removals`); errori bloccanti per riga; anteprima superata da una
modifica manuale o da un'anteprima piu nuova; anteprima scaduta; file rifiutati (non xlsx, macro, troppo
grande); periodo non valido; conferma ripetuta; INT-16 (altra sede e altra azienda 404, deny e Operatore 403)
e audit senza nomi ne contenuto del file; import concorrente (W-STA-014, HCM-15:159): due conferme
simultanee e conferma contro modifica manuale. Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di dati e commenti nei test)

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate, xlsx
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco, utente
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import COGNOME, NOME, inserisci_operatore, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova
from tests.xlsx_ambiente import Cella, costruisci

pytestmark = pytest.mark.db
PERMESSO = "operativo.turni.importare"
INTESTAZIONE = ["Codice operatore", "Data", "Inizio", "Fine", "Tipo"]
LUN = date(2030, 1, 7)  # oggi per l'orologio finto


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


def direzione(amb: Amb, az: Azienda, sede: uuid.UUID) -> tuple[uuid.UUID, dict[str, str]]:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, sede)
    return d, hd


def operatore(amb: Amb, az: Azienda, hd: dict[str, str], sede: uuid.UUID, codice: str) -> str:
    corpo = {"code": codice, "first_name": NOME, "last_name": COGNOME}
    r = amb.client.post(amb.s(az, sede, "operators"), headers=hd, json=corpo)
    assert r.status_code == 201, r.text
    return str(r.json()["operator"]["id"])


def file(*righe: Sequence[Cella]) -> bytes:
    return costruisci([INTESTAZIONE, *righe])


def carica(amb: Amb, az: Azienda, hd: dict[str, str], sede: uuid.UUID, dati: bytes, da: date, a: date) -> Any:
    return amb.client.post(
        amb.s(az, sede, "shift-imports"),
        headers={**hd, "Content-Type": xlsx.TIPO_XLSX},
        params={"coverage_start": da.isoformat(), "coverage_end": a.isoformat()},
        content=dati,
    )


def conferma(
    amb: Amb, az: Azienda, hd: dict[str, str], sede: uuid.UUID, imp: dict[str, Any], rimozioni: bool = False
) -> Any:
    return amb.client.post(
        amb.s(az, sede, "shift-imports", imp["id"], "confirm"),
        headers=hd,
        json={"base": imp["base"], "accept_removals": rimozioni},
    )


def turni(
    amb: Amb, az: Azienda, hd: dict[str, str], sede: uuid.UUID, da: date, a: date, storico: bool = False
) -> list[dict[str, Any]]:
    r = amb.client.get(
        amb.s(az, sede, "shifts"),
        headers=hd,
        params={"from": da.isoformat(), "to": a.isoformat(), "include_superseded": str(storico).lower()},
    )
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


def piano(voci: list[dict[str, Any]]) -> dict[tuple[str, str], list[tuple[str, str, str]]]:
    return {
        (t["operator_id"], t["service_date"]): [
            (s["kind"], s["local_start"], s["local_end"]) for s in t["segments"]
        ]
        for t in voci
    }


def g(giorno: date) -> str:
    return giorno.isoformat()


def test_modello_scaricabile(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az, az.s1)
    r = amb.client.get(amb.s(az, az.s1, "shift-imports", "template"), headers=hd)
    assert r.status_code == 200 and r.headers["content-type"] == xlsx.TIPO_XLSX
    assert 'filename="modello-turni.xlsx"' in r.headers["content-disposition"]
    assert xlsx.leggi(r.content, 10).righe[0].celle == tuple(INTESTAZIONE)


def test_ca_sta_003_settimana_mese_modifica_manuale_e_nuovi_intervalli(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az, az.s1)
    o1 = operatore(amb, az, hd, az.s1, "X001")
    o2 = operatore(amb, az, hd, az.s1, "X002")
    # settimana: turno spezzato con pausa per X001 il martedi, mattina per X002 tutta la settimana
    settimana = [
        ["X001", g(LUN + timedelta(1)), "08:00", "12:00", "lavoro"],
        ["x001", g(LUN + timedelta(1)), "10:00", "10:15", "pausa"],  # codice senza distinzione di maiuscole
        ["X001", g(LUN + timedelta(1)), "15:00", "19:00", "lavoro"],
        *[["X002", g(LUN + timedelta(i)), "07:00", "13:00", ""] for i in range(1, 7)],
    ]
    r = carica(amb, az, hd, az.s1, file(*settimana), LUN, LUN + timedelta(6))
    assert r.status_code == 201, r.text
    imp = r.json()
    assert (imp["status"], imp["row_count"], imp["error_count"], imp["errors"]) == ("anteprima", 9, 0, [])
    assert (imp["new_count"], imp["replaced_count"], imp["removed_count"], imp["stale"]) == (7, 0, 0, False)
    assert {(c["operator_id"], c["service_date"], c["work_minutes_after"]) for c in imp["changes"]} >= {
        (o1, g(LUN + timedelta(1)), 465)
    }
    assert turni(amb, az, hd, az.s1, LUN, LUN + timedelta(6)) == []  # nulla cambia prima della conferma
    letta = amb.client.get(amb.s(az, az.s1, "shift-imports", imp["id"]), headers=hd).json()
    assert letta["changes"] == imp["changes"] and letta["base"] == imp["base"]
    r = conferma(amb, az, hd, az.s1, imp)
    assert r.status_code == 200, r.text
    assert (r.json()["status"], r.json()["new_count"], r.json()["changes"]) == ("confermato", 7, [])
    p = piano(turni(amb, az, hd, az.s1, LUN, LUN + timedelta(6)))
    assert p[(o1, g(LUN + timedelta(1)))] == [
        ("lavoro", "08:00", "10:00"),
        ("pausa", "10:00", "10:15"),
        ("lavoro", "10:15", "12:00"),
        ("lavoro", "15:00", "19:00"),
    ]
    assert len(p) == 7
    voce = turni(amb, az, hd, az.s1, LUN + timedelta(1), LUN + timedelta(1))[0]
    assert voce["source_kind"] == "import" and voce["import_batch_id"] == imp["id"]
    # conferma ripetuta: stesso esito, nessuna nuova revisione
    r = conferma(amb, az, hd, az.s1, imp)
    assert r.status_code == 200 and r.json()["status"] == "confermato"
    assert len(amb.righe(az, "SELECT id FROM shift_revision")) == 7
    # mese (30 giorni dal lunedi successivo): un turno per X001 ogni giorno feriale
    mese_inizio = LUN + timedelta(7)
    giorni = [mese_inizio + timedelta(i) for i in range(30)]
    feriali = [x for x in giorni if x.weekday() < 5]
    r = carica(
        amb,
        az,
        hd,
        az.s1,
        file(*[["X001", g(x), "09:00", "17:00", "lavoro"] for x in feriali]),
        giorni[0],
        giorni[-1],
    )
    assert r.status_code == 201 and r.json()["error_count"] == 0, r.text
    assert conferma(amb, az, hd, az.s1, r.json()).status_code == 200
    assert len(turni(amb, az, hd, az.s1, giorni[0], giorni[-1])) == len(feriali)
    # modifica manuale autorizzata di un turno importato: nuova revisione manuale, nuovi intervalli nel piano
    scelto = turni(amb, az, hd, az.s1, feriali[0], feriali[0])[0]
    r = amb.client.patch(
        amb.s(az, az.s1, "shifts", scelto["id"]),
        headers=hd,
        json={"segments": [{"kind": "lavoro", "start": "10:00", "end": "14:00"}]},
    )
    assert r.status_code == 200 and r.json()["source_kind"] == "manuale" and r.json()["revision_no"] == 2
    assert piano(turni(amb, az, hd, az.s1, feriali[0], feriali[0])) == {
        (o1, g(feriali[0])): [("lavoro", "10:00", "14:00")]
    }
    assert o2


def test_ca_sta_015_ultimo_excel_prevale_con_storico_e_fuori_ambito_invariato(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az, az.s1)
    o1 = operatore(amb, az, hd, az.s1, "Y001")
    o2 = operatore(amb, az, hd, az.s1, "Y002")
    ma, me, gi = LUN + timedelta(1), LUN + timedelta(2), LUN + timedelta(3)
    primo = file(
        ["Y001", g(ma), "08:00", "12:00", ""],
        ["Y002", g(ma), "08:00", "12:00", ""],
        ["Y001", g(gi), "08:00", "12:00", ""],
    )
    imp = carica(amb, az, hd, az.s1, primo, LUN, LUN + timedelta(6)).json()
    assert conferma(amb, az, hd, az.s1, imp).status_code == 200
    # modifica manuale del martedi di Y001 (aggiunge una pausa)
    t = next(x for x in turni(amb, az, hd, az.s1, ma, ma) if x["operator_id"] == o1)
    r = amb.client.patch(
        amb.s(az, az.s1, "shifts", t["id"]),
        headers=hd,
        json={
            "segments": [
                {"kind": "lavoro", "start": "08:00", "end": "12:00"},
                {"kind": "pausa", "start": "10:00", "end": "10:30"},
            ]
        },
    )
    assert r.status_code == 200
    # turno manuale fuori ambito (settimana dopo) e turno di un'altra sede nello stesso periodo
    fuori = amb.client.post(
        amb.s(az, az.s1, "shifts"),
        headers=hd,
        json={
            "operator_id": o1,
            "service_date": g(LUN + timedelta(8)),
            "segments": [{"kind": "lavoro", "start": "08:00", "end": "09:00"}],
        },
    ).json()
    amb.sede(hd, az.s2)
    o3 = operatore(amb, az, hd, az.s2, "Y003")
    altra_sede = amb.client.post(
        amb.s(az, az.s2, "shifts"),
        headers=hd,
        json={
            "operator_id": o3,
            "service_date": g(ma),
            "segments": [{"kind": "lavoro", "start": "08:00", "end": "09:00"}],
        },
    ).json()
    amb.sede(hd, az.s1)
    # secondo Excel sulla stessa settimana: Y001 martedi diverso, Y002 sparisce (perde il turno), giovedi uguale, mercoledi nuovo
    secondo = file(
        ["Y001", g(ma), "13:00", "18:00", ""],
        ["Y001", g(gi), "08:00", "12:00", ""],
        ["Y002", g(me), "08:00", "10:00", ""],
    )
    r = carica(amb, az, hd, az.s1, secondo, LUN, LUN + timedelta(6))
    assert r.status_code == 201, r.text
    imp2 = r.json()
    azioni = {(c["operator_id"], c["service_date"]): c["action"] for c in imp2["changes"]}
    assert azioni == {(o1, g(ma)): "sostituito", (o2, g(ma)): "tolto", (o2, g(me)): "nuovo"}
    assert (imp2["unchanged_count"], imp2["removed_count"]) == (1, 1)
    r = conferma(amb, az, hd, az.s1, imp2)
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "accept_removals", "code": "rimozioni_da_accettare"}
    ]
    r = conferma(amb, az, hd, az.s1, imp2, rimozioni=True)
    assert r.status_code == 200, r.text
    assert (r.json()["new_count"], r.json()["replaced_count"], r.json()["removed_count"]) == (1, 1, 1)
    p = piano(turni(amb, az, hd, az.s1, LUN, LUN + timedelta(6)))
    assert p == {
        (o1, g(ma)): [("lavoro", "13:00", "18:00")],  # l'Excel prevale sulla modifica manuale
        (o2, g(ma)): [],  # chi non compare perde il turno: revisione vuota esplicita
        (o1, g(gi)): [("lavoro", "08:00", "12:00")],
        (o2, g(me)): [("lavoro", "08:00", "10:00")],
    }
    storico = [x for x in turni(amb, az, hd, az.s1, ma, ma, storico=True) if x["operator_id"] == o1]
    assert [(x["revision_no"], x["source_kind"], x["current"]) for x in storico] == [
        (1, "import", False),
        (2, "manuale", False),
        (3, "import", True),
    ]
    giovedi = turni(amb, az, hd, az.s1, gi, gi)[0]
    assert giovedi["import_batch_id"] == imp["id"]  # invariato: nessuna revisione nuova
    # fuori ambito invariato: altro giorno e altra sede
    assert turni(amb, az, hd, az.s1, LUN + timedelta(8), LUN + timedelta(8))[0]["id"] == fuori["id"]
    amb.sede(hd, az.s2)
    assert [x["id"] for x in turni(amb, az, hd, az.s2, ma, ma)] == [altra_sede["id"]]


def test_errori_bloccanti_anteprima_superata_e_scaduta(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az, az.s1)
    o1 = operatore(amb, az, hd, az.s1, "Z001")
    ma = LUN + timedelta(1)
    inserisci_operatore(amb.owner, az.id, az.s1, "Z009", stato="non_attivo")
    altra = azienda_nuova(amb.owner)
    _, hx = direzione(amb, altra, altra.s1)
    operatore(amb, altra, hx, altra.s1, "ESTERNO")
    errato = file(
        ["Z001", g(ma), "08:00", "12:00", "lavoro"],
        ["Z001", g(ma), "13:00", "13:30", "pausa"],  # pausa fuori dal lavoro
        ["NESSUNO", g(ma), "08:00", "12:00", ""],
        ["ESTERNO", g(ma), "08:00", "12:00", ""],  # di un'altra azienda: come inesistente
        ["Z009", g(ma), "08:00", "12:00", ""],
        ["Z001", g(LUN + timedelta(20)), "08:00", "12:00", ""],
        ["Z001", g(ma), "8", "12:00", "riposo"],
    )
    r = carica(amb, az, hd, az.s1, errato, LUN, LUN + timedelta(6))
    assert r.status_code == 201, r.text
    imp = r.json()
    assert imp["error_count"] == 6 and imp["changes"] == []
    assert [(e["row"], e["code"]) for e in imp["errors"]] == [
        (3, "pausa_fuori_lavoro"),
        (4, "operatore_sconosciuto"),
        (5, "operatore_sconosciuto"),
        (6, "operatore_non_attivo"),
        (7, "fuori_periodo"),
        (8, "ora_non_valida"),
        (8, "tipo_non_valido"),
    ]
    r = conferma(amb, az, hd, az.s1, imp)
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "import_con_errori"
    # anteprima valida, poi una modifica manuale nel perimetro: la conferma e rifiutata
    buono = carica(
        amb, az, hd, az.s1, file(["Z001", g(ma), "08:00", "12:00", ""]), LUN, LUN + timedelta(6)
    ).json()
    assert amb.righe(az, "SELECT status FROM shift_import_batch WHERE id = %s", imp["id"]) == [("superato",)]
    assert amb.righe(az, "SELECT count(*) FROM shift_import_row WHERE batch_id = %s", imp["id"]) == [(0,)]
    assert (
        conferma(amb, az, hd, az.s1, imp).json()["code"] == "anteprima_superata"
    )  # superata da quella nuova
    r = amb.client.post(
        amb.s(az, az.s1, "shifts"),
        headers=hd,
        json={
            "operator_id": o1,
            "service_date": g(LUN + timedelta(2)),
            "segments": [{"kind": "lavoro", "start": "08:00", "end": "09:00"}],
        },
    )
    assert r.status_code == 201
    letta = amb.client.get(amb.s(az, az.s1, "shift-imports", buono["id"]), headers=hd).json()
    assert letta["stale"] is True and letta["removed_count"] == 1
    r = conferma(amb, az, hd, az.s1, buono, rimozioni=True)
    assert r.status_code == 409 and r.json()["code"] == "anteprima_superata"
    # base mandata dal client diversa da quella dell'anteprima
    nuovo = carica(
        amb, az, hd, az.s1, file(["Z001", g(ma), "08:00", "12:00", ""]), LUN, LUN + timedelta(6)
    ).json()
    r = amb.client.post(
        amb.s(az, az.s1, "shift-imports", nuovo["id"], "confirm"),
        headers=hd,
        json={"base": "0" * 64, "accept_removals": True},
    )
    assert r.status_code == 409 and r.json()["code"] == "anteprima_superata"
    # anteprima scaduta (oltre 24 ore)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("ALTER TABLE shift_import_batch DISABLE TRIGGER shift_import_batch_invarianti")
        c.execute(
            "UPDATE shift_import_batch SET created_at = created_at - interval '25 hours' WHERE id = %s",
            (nuovo["id"],),
        )
        c.execute("ALTER TABLE shift_import_batch ENABLE TRIGGER shift_import_batch_invarianti")
    r = conferma(amb, az, hd, az.s1, nuovo, rimozioni=True)
    assert r.status_code == 409 and r.json()["code"] == "anteprima_scaduta"


def test_conferma_dopo_la_mezzanotte_non_riscrive_il_passato(amb: Amb, az: Azienda) -> None:
    _, nome = utente(amb.owner, az, ruolo=D, sedi=[az.s1])
    hd = amb.sede(amb.accesso(az, nome), az.s1)
    operatore(amb, az, hd, az.s1, "V001")
    imp = carica(
        amb,
        az,
        hd,
        az.s1,
        file(["V001", g(LUN + timedelta(1)), "08:00", "12:00", ""]),
        LUN,
        LUN + timedelta(6),
    ).json()
    amb.banco.avanza(days=1)  # il periodo dell'anteprima ora inizia ieri
    hd = amb.sede(amb.accesso(az, nome), az.s1)
    r = conferma(amb, az, hd, az.s1, imp)
    assert r.status_code == 409 and r.json()["code"] == "anteprima_scaduta"
    assert amb.righe(az, "SELECT count(*) FROM shift_revision") == [(0,)]


def test_file_e_periodo_non_validi(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az, az.s1)
    settimana = (LUN, LUN + timedelta(6))
    casi = [
        (b"nome;cognome\n", "file_non_xlsx"),
        (costruisci([INTESTAZIONE], macro=True), "file_con_macro"),
        (costruisci([["Nome"], ["x"]]), "intestazione_mancante"),
        (b"PK\x03\x04" + b"x" * (2 * 1024 * 1024), "file_troppo_grande"),
    ]
    for dati, codice in casi:
        r = carica(amb, az, hd, az.s1, dati, *settimana)
        assert r.status_code == 422 and r.json()["field_errors"] == [{"field": "file", "code": codice}], (
            codice,
            r.text,
        )
    r = carica(amb, az, hd, az.s1, file(), LUN - timedelta(1), LUN)
    assert r.status_code == 422 and r.json()["field_errors"][0]["field"] == "coverage_start"
    r = carica(amb, az, hd, az.s1, file(), LUN, LUN + timedelta(62))
    assert r.status_code == 422 and r.json()["field_errors"][0]["field"] == "coverage_end"
    assert amb.righe(az, "SELECT count(*) FROM shift_import_batch") == [(0,)]


def test_int_16_altra_sede_altra_azienda_ruoli_e_audit_senza_nomi(amb: Amb, az: Azienda) -> None:
    d, hd = direzione(amb, az, az.s1)
    operatore(amb, az, hd, az.s1, "W001")
    dati = file(["W001", g(LUN + timedelta(1)), "08:00", "12:00", ""])
    imp = carica(amb, az, hd, az.s1, dati, LUN, LUN + timedelta(6)).json()
    # stessa azienda, altra sede: il lotto non esiste; l'operatore della sede 1 e sconosciuto nella sede 2
    amb.sede(hd, az.s2)
    assert amb.client.get(amb.s(az, az.s2, "shift-imports", imp["id"]), headers=hd).status_code == 404
    assert conferma(amb, az, hd, az.s2, imp).status_code == 404
    fuori = LUN + timedelta(20)
    r = carica(
        amb, az, hd, az.s2,
        file(["W001", g(LUN + timedelta(1)), "08:00", "12:00", ""], ["W001", g(fuori), "08:00", "12:00", ""], ["NESSUNO", g(fuori), "08:00", "12:00", ""]),
        LUN, LUN + timedelta(6),
    )  # fmt: skip
    # l'operatore della sede 1 e un codice inesistente hanno gli stessi esiti: nessun oracolo sui codici
    assert r.status_code == 201 and r.json()["errors"] == [
        {"row": 2, "column": None, "code": "operatore_sconosciuto"},
        {"row": 3, "column": None, "code": "fuori_periodo"},
        {"row": 4, "column": None, "code": "fuori_periodo"},
    ]
    assert amb.righe(
        az,
        "SELECT operator_id FROM shift_import_row WHERE batch_id = %s ORDER BY row_no",
        uuid.UUID(r.json()["id"]),
    ) == [(None,), (None,), (None,)]
    # altra azienda
    altra = azienda_nuova(amb.owner)
    _, hx = direzione(amb, altra, altra.s1)
    assert amb.client.get(amb.s(altra, altra.s1, "shift-imports", imp["id"]), headers=hx).status_code == 404
    assert conferma(amb, altra, hx, altra.s1, imp).status_code == 404
    # Amministrativo della sede: consentito; con deny: 403 su tutte le rotte, con audit
    a, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    assert amb.client.get(amb.s(az, az.s1, "shift-imports", imp["id"]), headers=ha).status_code == 200
    amb.nega(az, a, d, PERMESSO, az.s1)
    assert amb.client.get(amb.s(az, az.s1, "shift-imports", "template"), headers=ha).status_code == 403
    assert carica(amb, az, ha, az.s1, dati, LUN, LUN + timedelta(6)).status_code == 403
    assert amb.client.get(amb.s(az, az.s1, "shift-imports", imp["id"]), headers=ha).status_code == 403
    assert conferma(amb, az, ha, az.s1, imp).status_code == 403
    _, ho = amb.utente(az, O, [az.s1])
    assert amb.client.get(amb.s(az, az.s1, "shift-imports", "template"), headers=ho).status_code == 403
    negati = {e[0] for e in amb.eventi(az, "turni.import") if e[1] == "negato"}
    assert negati >= {
        "turni.import_modello",
        "turni.import_anteprima",
        "turni.import_lettura",
        "turni.import_conferma",
    }
    consentiti = [e for e in amb.eventi(az, "turni.import") if e[1] == "consentito"]
    assert [e[0] for e in consentiti] == ["turni.import_anteprima", "turni.import_anteprima"]
    assert all(e[5] == "shift_import_batch" and e[6] == PERMESSO for e in consentiti)
    testo = repr(amb.righe(az, "SELECT * FROM security_audit_event")) + repr(
        amb.righe(az, "SELECT * FROM shift_import_row")
    )
    assert NOME not in testo and COGNOME not in testo and "W001" not in testo


# --- import concorrente (W-STA-014, HCM-15:159, DAT-020) ------------------------------------------------


def in_parallelo(*chiamate: Callable[[], Any]) -> list[Any]:
    """Richieste HTTP vere lanciate insieme da thread diversi (stesso server, connessioni distinte)."""
    barriera = threading.Barrier(len(chiamate))

    def avvia(f: Callable[[], Any]) -> Any:
        barriera.wait(10)
        return f()

    with ThreadPoolExecutor(len(chiamate)) as ex:
        return list(ex.map(avvia, chiamate))


def test_import_concorrente_stessa_conferma_due_volte_una_sola_scrittura(amb: Amb, az: Azienda) -> None:
    """Due conferme simultanee della stessa anteprima: il lock di sede le serializza, la seconda vede il lotto
    confermato e risponde lo stesso esito; nessuna revisione doppia."""
    _, hd = direzione(amb, az, az.s1)
    o1 = operatore(amb, az, hd, az.s1, "C001")
    ma = LUN + timedelta(1)
    imp = carica(
        amb, az, hd, az.s1, file(["C001", g(ma), "08:00", "12:00", ""]), LUN, LUN + timedelta(6)
    ).json()
    esiti = in_parallelo(lambda: conferma(amb, az, hd, az.s1, imp), lambda: conferma(amb, az, hd, az.s1, imp))
    assert [r.status_code for r in esiti] == [200, 200], [r.text for r in esiti]
    assert {r.json()["status"] for r in esiti} == {"confermato"}
    storico = turni(amb, az, hd, az.s1, ma, ma, storico=True)
    assert [(x["operator_id"], x["revision_no"], x["current"]) for x in storico] == [(o1, 1, True)]


def test_import_concorrente_con_modifica_manuale_vince_uno_solo(amb: Amb, az: Azienda) -> None:
    """Conferma dell'import e modifica manuale dello stesso turno nello stesso istante: vince chi prende per
    primo il lock di sede; l'altra scrittura e rifiutata con 409 (anteprima superata o revisione superata),
    mai due revisioni sullo stesso turno ne un import su un perimetro cambiato (HCM-08:129)."""
    _, hd = direzione(amb, az, az.s1)
    o1 = operatore(amb, az, hd, az.s1, "C101")
    ma = LUN + timedelta(1)
    primo = carica(amb, az, hd, az.s1, file(["C101", g(ma), "08:00", "12:00", ""]), LUN, LUN + timedelta(6))
    assert conferma(amb, az, hd, az.s1, primo.json()).status_code == 200
    corrente = turni(amb, az, hd, az.s1, ma, ma)[0]
    imp = carica(
        amb, az, hd, az.s1, file(["C101", g(ma), "13:00", "18:00", ""]), LUN, LUN + timedelta(6)
    ).json()
    manuale = {"segments": [{"kind": "lavoro", "start": "09:00", "end": "11:00"}]}
    r_imp, r_man = in_parallelo(
        lambda: conferma(amb, az, hd, az.s1, imp),
        lambda: amb.client.patch(amb.s(az, az.s1, "shifts", corrente["id"]), headers=hd, json=manuale),
    )
    codici = (r_imp.status_code, r_man.status_code)
    assert codici in {(200, 409), (409, 200)}, (r_imp.text, r_man.text)
    perdente = r_man if r_imp.status_code == 200 else r_imp
    assert perdente.json()["code"] in {"anteprima_superata", "revisione_superata"}
    atteso = ("13:00", "18:00") if r_imp.status_code == 200 else ("09:00", "11:00")
    storico = turni(amb, az, hd, az.s1, ma, ma, storico=True)
    assert [(x["revision_no"], x["current"]) for x in storico] == [(1, False), (2, True)]
    seg = storico[-1]["segments"]
    assert [(s["local_start"], s["local_end"]) for s in seg] == [atteso] and storico[-1]["operator_id"] == o1
