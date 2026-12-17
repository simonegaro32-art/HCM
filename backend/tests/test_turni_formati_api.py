"""Formati Excel propri via API (W-CFG-008; REQ-CFG-008, CA-CFG-008-01, HCM-08 r.133-134, D13 = DEC-67,
DEC-79).

Sessioni reali, ruolo applicativo reale, RLS FORCE, orologio finto (2030-01-07 = lunedi). Provati:
CA-CFG-008-01 (due formati diversi, `righe` e `calendario`, mappati e riusati; un import con errore bloccato
con riga e colonna del foglio; un import valido confermato con il formato e la versione registrati sul lotto);
nuova versione alla modifica della definizione (i lotti restano sulla versione usata); formato disattivato non
usabile; nome unico; If-Match; DEC-67 (Amministrativo con delega su tutte le sedi scrive, parziale no,
Operatore 403); isolamento tra aziende; audit senza nomi. Dati sintetici."""

from __future__ import annotations

import uuid
from collections.abc import Iterator, Sequence
from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate, xlsx
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import COGNOME, NOME, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova
from tests.xlsx_ambiente import Cella, costruisci

pytestmark = pytest.mark.db
LUN = date(2030, 1, 7)
RIGHE = {
    "layout": "righe",
    "first_data_row": 3,
    "operator_code": "B",
    "date": "A",
    "start": "C",
    "end": "D",
    "kind": "E",
    "work_values": ["L"],
    "break_values": ["P"],
}
CALENDARIO = {
    "layout": "calendario",
    "operator_code": "A",
    "date_row": 1,
    "first_day_column": "B",
    "last_day_column": "H",
    "first_data_row": 2,
}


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


def direzione(amb: Amb, az: Azienda) -> tuple[uuid.UUID, dict[str, str]]:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, az.s1)
    return d, hd


def operatore(amb: Amb, az: Azienda, hd: dict[str, str], codice: str) -> str:
    corpo = {"code": codice, "first_name": NOME, "last_name": COGNOME}
    r = amb.client.post(amb.s(az, az.s1, "operators"), headers=hd, json=corpo)
    assert r.status_code == 201, r.text
    return str(r.json()["operator"]["id"])


def crea(amb: Amb, az: Azienda, h: dict[str, str], nome: str, definizione: dict[str, Any]) -> Any:
    return amb.client.post(
        amb.t(az, "shift-import-mappings"), headers=h, json={"name": nome, "definition": definizione}
    )


def modifica(amb: Amb, az: Azienda, h: dict[str, str], f: dict[str, Any], **corpo: Any) -> Any:
    return amb.client.patch(
        amb.t(az, "shift-import-mappings", f["id"]),
        headers={**h, "If-Match": f'"{f["revision"]}"'},
        json=corpo,
    )


def carica(amb: Amb, az: Azienda, h: dict[str, str], dati: bytes, formato: dict[str, Any] | None) -> Any:
    params = {"coverage_start": LUN.isoformat(), "coverage_end": date(2030, 1, 13).isoformat()}
    if formato is not None:
        params["mapping_id"], params["mapping_version"] = formato["id"], str(formato["version"])
    return amb.client.post(
        amb.s(az, az.s1, "shift-imports"),
        headers={**h, "Content-Type": xlsx.TIPO_XLSX},
        params=params,
        content=dati,
    )


def conferma(amb: Amb, az: Azienda, h: dict[str, str], imp: dict[str, Any]) -> Any:
    return amb.client.post(
        amb.s(az, az.s1, "shift-imports", imp["id"], "confirm"),
        headers=h,
        json={"base": imp["base"], "accept_removals": False},
    )


def piano(amb: Amb, az: Azienda, h: dict[str, str]) -> dict[tuple[str, str], list[tuple[str, str, str]]]:
    r = amb.client.get(
        amb.s(az, az.s1, "shifts"), headers=h, params={"from": "2030-01-07", "to": "2030-01-13"}
    )
    assert r.status_code == 200, r.text
    return {
        (t["operator_id"], t["service_date"]): [
            (s["kind"], s["local_start"], s["local_end"]) for s in t["segments"]
        ]
        for t in r.json()["items"]
        if t["segments"]  # giorno rimosso dall'import: revisione senza segmenti
    }


def file_righe(*righe: Sequence[Cella]) -> bytes:
    # titolo e intestazione propri dell'azienda; i dati partono dalla riga 3
    return costruisci([["Piano turni azienda"], ["Giorno", "Matricola", "Dalle", "Alle", "T"], *righe])


def file_calendario(*righe: Sequence[Cella]) -> bytes:
    giorni = [date(2030, 1, 7 + i).isoformat() for i in range(7)]
    return costruisci([["Operatore", *giorni], *righe])


def test_ca_cfg_008_due_formati_mappati_riusati_errore_bloccato_e_valido_confermato(
    amb: Amb, az: Azienda
) -> None:
    _, hd = direzione(amb, az)
    o1, o2 = operatore(amb, az, hd, "M01"), operatore(amb, az, hd, "M02")
    r1 = crea(amb, az, hd, "Cooperativa righe", RIGHE)
    r2 = crea(amb, az, hd, "Calendario mensile", CALENDARIO)
    assert r1.status_code == 201 and r2.status_code == 201, (r1.text, r2.text)
    f1, f2 = r1.json(), r2.json()
    assert (f1["version"], f1["layout"], f1["active"]) == (1, "righe", True)
    assert r1.headers["etag"] == '"1"'
    elenco = amb.client.get(amb.t(az, "shift-import-mappings"), headers=hd).json()["items"]
    assert [x["name"] for x in elenco] == ["Calendario mensile", "Cooperativa righe"]

    # 1) formato righe con un errore: ora non valida alla riga 4, colonna C -> anteprima bloccata
    con_errore = file_righe(
        ["2030-01-07", "M01", "08:00", "12:00", "L"], ["2030-01-08", "M01", "8 e mezza", "12:00", "L"]
    )
    r = carica(amb, az, hd, con_errore, f1)
    assert r.status_code == 201, r.text
    imp = r.json()
    assert (imp["mapping_id"], imp["mapping_version"]) == (f1["id"], 1)
    assert [(e["row"], e["code"]) for e in imp["errors"]] == [(4, "ora_non_valida")]
    assert conferma(amb, az, hd, imp).status_code == 422
    assert piano(amb, az, hd) == {}

    # 2) stesso formato riusato con un file valido (spezzato con pausa): confermato
    valido = file_righe(
        ["2030-01-07", "M01", "08:00", "13:00", "L"],
        ["2030-01-07", "M01", "10:00", "10:30", "P"],
        ["2030-01-08", "M02", "14:00", "20:00", None],
    )
    imp = carica(amb, az, hd, valido, f1).json()
    assert imp["errors"] == [] and imp["mapping_id"] == f1["id"]
    assert conferma(amb, az, hd, imp).status_code == 200
    atteso = {
        (o1, "2030-01-07"): [
            ("lavoro", "08:00", "10:00"),
            ("pausa", "10:00", "10:30"),
            ("lavoro", "10:30", "13:00"),
        ],
        (o2, "2030-01-08"): [("lavoro", "14:00", "20:00")],
    }
    assert piano(amb, az, hd) == atteso

    # 3) formato calendario: errore nella cella D3 (testo non riconosciuto) con riga e colonna del foglio
    cal_errore = file_calendario(
        ["M01", "08:00-14:00", None, "R"], ["M02", None, "boh", "07:00-13:00 / 15:00-18:00"]
    )
    imp = carica(amb, az, hd, cal_errore, f2).json()
    assert [(e["row"], e["column"], e["code"]) for e in imp["errors"]] == [(3, "C", "ora_non_valida")]
    assert conferma(amb, az, hd, imp).status_code == 422

    # 4) calendario riusato e valido: prevale sui turni del periodo (il file sostituisce il piano)
    cal = file_calendario(
        ["M01", "08:00-14:00 (10:00-10:20)", None, "R"], ["M02", None, "riposo", "07:00-13:00 / 15:00-18:00"]
    )
    imp = carica(amb, az, hd, cal, f2).json()
    assert imp["errors"] == [] and (imp["mapping_id"], imp["mapping_version"]) == (f2["id"], 1)
    r = conferma(amb, az, hd, {**imp})
    assert r.status_code == 422  # rimozioni (turno di M02 dell'8) da accettare esplicitamente
    r = amb.client.post(
        amb.s(az, az.s1, "shift-imports", imp["id"], "confirm"),
        headers=hd,
        json={"base": imp["base"], "accept_removals": True},
    )
    assert r.status_code == 200, r.text
    assert piano(amb, az, hd) == {
        (o1, "2030-01-07"): [
            ("lavoro", "08:00", "10:00"),
            ("pausa", "10:00", "10:20"),
            ("lavoro", "10:20", "14:00"),
        ],
        (o2, "2030-01-09"): [("lavoro", "07:00", "13:00"), ("lavoro", "15:00", "18:00")],
    }
    lotti = amb.righe(
        az, "SELECT status, mapping_id::text, mapping_version FROM shift_import_batch ORDER BY created_at"
    )
    assert [x for x in lotti if x[0] == "confermato"] == [
        ("confermato", f1["id"], 1),
        ("confermato", f2["id"], 1),
    ]


def test_nuova_versione_disattivazione_nome_unico_e_if_match(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az)
    operatore(amb, az, hd, "M01")
    f = crea(amb, az, hd, "Righe", RIGHE).json()
    assert crea(amb, az, hd, " righe ", RIGHE).status_code == 409  # nome unico senza maiuscole e spazi
    imp = carica(amb, az, hd, file_righe(["2030-01-07", "M01", "08:00", "12:00", "L"]), f).json()
    assert conferma(amb, az, hd, imp).status_code == 200

    # rinomina: stessa versione ma nuova revisione (ETag); If-Match vecchio o mancante
    r = modifica(amb, az, hd, f, name="Righe coop")
    assert r.status_code == 200 and (r.json()["version"], r.json()["revision"]) == (1, 2)
    assert r.headers["etag"] == '"2"'
    # chi aveva letto prima della rinomina non la sovrascrive cambiando la definizione (niente perdita)
    assert (
        modifica(amb, az, hd, f, name="Righe", definition={**RIGHE, "first_data_row": 2}).status_code == 412
    )
    assert (
        amb.client.patch(
            amb.t(az, "shift-import-mappings", f["id"]), headers=hd, json={"active": False}
        ).status_code
        == 428
    )
    # definizione diversa: versione 2, il lotto gia confermato resta sulla versione 1
    r = modifica(amb, az, hd, r.json(), definition={**RIGHE, "first_data_row": 2})
    assert r.status_code == 200 and r.json()["version"] == 2 and r.headers["etag"] == '"3"'
    assert modifica(amb, az, hd, f, active=False).status_code == 412
    v2 = r.json()
    assert amb.righe(az, "SELECT mapping_version FROM shift_import_batch WHERE status = 'confermato'") == [
        (1,)
    ]
    assert amb.righe(az, "SELECT version FROM shift_import_mapping_version ORDER BY version") == [(1,), (2,)]

    # disattivato: non usabile per nuovi import, resta in elenco
    assert modifica(amb, az, hd, v2, active=False).status_code == 200
    r = carica(amb, az, hd, file_righe(["2030-01-08", "M01", "08:00", "12:00", "L"]), v2)
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "formato_non_disponibile"
    r = carica(
        amb,
        az,
        hd,
        file_righe(["2030-01-08", "M01", "08:00", "12:00", "L"]),
        {"id": str(uuid.uuid4()), "version": 1},
    )
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "formato_non_disponibile"
    assert [
        x["active"] for x in amb.client.get(amb.t(az, "shift-import-mappings"), headers=hd).json()["items"]
    ] == [False]
    # definizioni incoerenti: 422
    for male in (
        {**RIGHE, "start": "B"},
        {**RIGHE, "break_values": ["l"]},
        {**CALENDARIO, "last_day_column": "BS"},
        {**CALENDARIO, "first_data_row": 1},
        {**CALENDARIO, "extra": 1},
    ):
        assert crea(amb, az, hd, "Altro", male).status_code == 422, male


def test_dec_67_scrittura_direzione_o_amministrativo_delegato_su_tutte_le_sedi(amb: Amb, az: Azienda) -> None:
    d, hd = direzione(amb, az)
    f = crea(amb, az, hd, "Righe", RIGHE).json()
    a, ha = amb.utente(az, A, [az.s1, az.s2])
    assert amb.client.get(amb.t(az, "shift-import-mappings"), headers=ha).status_code == 200
    assert crea(amb, az, ha, "Da A", CALENDARIO).status_code == 403
    amb.delega(az, a, d, az.s1)  # delega parziale
    assert crea(amb, az, ha, "Da A", CALENDARIO).status_code == 403
    assert modifica(amb, az, ha, f, name="X").status_code == 403
    amb.delega(az, a, d, az.s2)  # delega su tutte le sedi
    assert crea(amb, az, ha, "Da A", CALENDARIO).status_code == 201
    assert modifica(amb, az, ha, f, name="X").status_code == 200
    _, ho = amb.utente(az, O, [az.s1])
    assert amb.client.get(amb.t(az, "shift-import-mappings"), headers=ho).status_code == 403
    _, hd_parziale = amb.utente(az, D, [az.s1])
    assert crea(amb, az, hd_parziale, "Da D", CALENDARIO).status_code == 403
    eventi = amb.eventi(az, "formati_excel.")
    assert {x[0] for x in eventi if x[1] == "consentito"} == {"formati_excel.crea", "formati_excel.modifica"}
    assert all("Righe" not in str(x) and "Da A" not in str(x) for x in eventi)


def test_isolamento_tra_aziende(amb: Amb, az: Azienda) -> None:
    _, hd = direzione(amb, az)
    f = crea(amb, az, hd, "Righe", RIGHE).json()
    altra = azienda_nuova(amb.owner)
    _, hx = amb.utente(altra, D, [altra.s1, altra.s2])
    amb.sede(hx, altra.s1)
    assert amb.client.get(amb.t(altra, "shift-import-mappings"), headers=hx).json()["items"] == []
    assert (
        amb.client.patch(
            amb.t(altra, "shift-import-mappings", f["id"]),
            headers={**hx, "If-Match": '"1"'},
            json={"name": "Y"},
        ).status_code
        == 404
    )
    # usare il formato di un'altra azienda per un import: 422 uniforme
    r = amb.client.post(
        amb.s(altra, altra.s1, "shift-imports"),
        headers={**hx, "Content-Type": xlsx.TIPO_XLSX},
        params={
            "coverage_start": "2030-01-07",
            "coverage_end": "2030-01-13",
            "mapping_id": f["id"],
            "mapping_version": 1,
        },
        content=file_righe(["2030-01-07", "M01", "08:00", "12:00", "L"]),
    )
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "formato_non_disponibile"
    # la Direzione dell'azienda non vede i formati dell'altra nemmeno con il percorso dell'altra
    assert amb.client.get(amb.t(az, "shift-import-mappings"), headers=hx).status_code in (403, 404)


def test_versione_vista_permessi_del_caricamento_colonne_e_celle_lunghe(amb: Amb, az: Azienda) -> None:
    d, hd = direzione(amb, az)
    operatore(amb, az, hd, "M01")
    f = crea(amb, az, hd, "Mensile", CALENDARIO).json()
    dati = file_calendario(["M01", "08:00-12:00"])
    # versione cambiata dopo che l'utente l'ha vista: 409, nessun lotto
    nuovo = modifica(amb, az, hd, f, definition={**CALENDARIO, "last_day_column": "G"}).json()
    r = carica(amb, az, hd, dati, f)
    assert r.status_code == 409 and r.json()["code"] == "formato_cambiato"
    assert carica(amb, az, hd, dati, nuovo).status_code == 201
    # mapping_id senza versione (o viceversa): 422
    for params in ({"mapping_id": f["id"]}, {"mapping_version": "1"}):
        r = amb.client.post(
            amb.s(az, az.s1, "shift-imports"),
            headers={**hd, "Content-Type": xlsx.TIPO_XLSX},
            params={"coverage_start": "2030-01-07", "coverage_end": "2030-01-13", **params},
            content=dati,
        )
        assert r.status_code == 422, params
    # chi non ha PER-030 sulla sede (Operatore; Amministrativo con deny) non usa i formati: 403 con audit
    _, ho = amb.utente(az, O, [az.s1])
    assert carica(amb, az, ho, dati, nuovo).status_code == 403
    a, ha = amb.utente(az, A, [az.s1])
    amb.nega(az, a, d, "operativo.turni.importare", az.s1)
    amb.sede(ha, az.s1)
    assert carica(amb, az, ha, dati, nuovo).status_code == 403
    negati = [x for x in amb.eventi(az, "turni.import_anteprima") if x[1] == "negato"]
    assert len(negati) >= 2
    # colonne oltre quelle che il lettore legge (BL): rifiutate, mai giorni persi in silenzio
    for male in (
        {**CALENDARIO, "first_day_column": "BH", "last_day_column": "BM"},
        {**RIGHE, "kind": "BM"},
    ):
        assert crea(amb, az, hd, "Largo", male).status_code == 422, male
    # cella lunghissima (spazi): errore della cella, nessun calcolo lungo
    lunga = "1" + " " * 20_000 + "x"  # senza il limite: minuti di regex (quadratica)
    r = carica(amb, az, hd, file_calendario(["M01", lunga]), nuovo)
    assert r.status_code == 201, r.text
    imp = r.json()
    assert [(e["row"], e["column"], e["code"]) for e in imp["errors"]] == [(2, "B", "ora_non_valida")]
