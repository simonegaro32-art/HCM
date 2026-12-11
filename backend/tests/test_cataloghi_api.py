"""Cataloghi di qualifiche, tipi di dotazione e prestazioni (W-CFG-007; REQ-CFG-007, CA-CFG-007-01,
TV-CFG-007).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE. Provati: TV-CFG-007 (rinomina e
disattivazione di una qualifica in uso: ID e storico invariati, dipendenze visibili, nuova revisione con
qualifica disattivata rifiutata, riattivazione), permessi DEC-67 (Operatore, Amministrativo
con e senza
delega, Direzione con mandato parziale, deny), separazione fra aziende, `If-Match`, validazione, audit con
codici fissi, concorrenza, contratto OpenAPI. Dati sintetici.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hcm_backend import account, cataloghi, db, migrate, realtime
from hcm_backend.audit import RegistroAuditDb
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import PERMESSO_CATALOGHI, svuota_cataloghi_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova

pytestmark = pytest.mark.db
CONTRATTO = Path(__file__).resolve().parents[1] / "openapi.json"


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


def rev(
    durata: int = 1800, ruoli: list[Any] | None = None, dotazioni: list[Any] | None = None
) -> dict[str, Any]:
    return {"duration_s": durata, "roles": ruoli or [], "equipment": dotazioni or []}


def crea(
    amb: Amb, az: Azienda, h: dict[str, str], percorso: str, codice: str, etichetta: str = "Etichetta"
) -> Any:
    campo = "name" if percorso == "services" else "label"
    corpo: dict[str, Any] = {"code": codice, campo: etichetta}
    if percorso == "services":
        corpo["revision"] = rev()
    return amb.client.post(amb.t(az, percorso), headers=h, json=corpo)


def crea_prestazione(
    amb: Amb, az: Azienda, h: dict[str, str], codice: str, blocco: dict[str, Any], nome: str = "Prestazione"
) -> Any:
    return amb.client.post(
        amb.t(az, "services"), headers=h, json={"code": codice, "name": nome, "revision": blocco}
    )


def ruolo(q: str, n: int = 1) -> dict[str, Any]:
    return {"qualification_id": q, "count": n}


def eventi(amb: Amb, az: Azienda, oggetto: str) -> list[str]:
    return [
        r[0]
        for r in amb.righe(
            az,
            "SELECT action FROM catalog_event WHERE object_id = %s ORDER BY created_at, id",
            uuid.UUID(oggetto),
        )
    ]


def righe_catalogo(amb: Amb, az: Azienda) -> dict[str, int]:
    return {
        t: int(amb.righe(az, f"SELECT count(*) FROM {t}")[0][0])  # noqa: S608
        for t in (
            "qualification",
            "equipment_type",
            "service_catalog",
            "service_revision",
            "service_role_requirement",
            "service_equipment_requirement",
            "catalog_event",
        )
    }


# --- TV-CFG-007 / CA-CFG-007-01 ------------------------------------------------------------------------


def test_tv_cfg_007_rinomina_e_disattivazione_di_una_qualifica_in_uso(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    r = crea(amb, az, h, "qualifications", "INF", "Infermiere")
    assert r.status_code == 201 and r.headers["etag"] == '"1"'
    q = r.json()
    assert q["version"] == 1 and q["active"] is True and q["used_by"] == [] and q["label"] == "Infermiere"
    e = crea(amb, az, h, "equipment-types", "LET", "Letto").json()
    # prestazione che richiede la qualifica (2 operatori) e il letto per quel ruolo
    r = crea_prestazione(
        amb,
        az,
        h,
        "MED",
        rev(1800, [ruolo(q["id"], 2)], [{"equipment_type_id": e["id"], "role_qualification_id": q["id"]}]),
    )
    assert r.status_code == 201, r.text
    s = r.json()
    rev1 = s["current_revision"]
    assert (
        rev1["revision_no"] == 1 and rev1["duration_s"] == 1800 and s["version"] == 2
    )  # creazione + revisione
    assert rev1["roles"] == [{"qualification_id": q["id"], "code": "INF", "label": "Infermiere", "count": 2}]
    assert rev1["equipment"][0]["role_qualification_id"] == q["id"]
    # dipendenze visibili dall'elenco
    voce = next(
        x
        for x in amb.client.get(amb.t(az, "qualifications"), headers=h).json()["items"]
        if x["id"] == q["id"]
    )
    assert [x["code"] for x in voce["used_by"]] == ["MED"]
    # rinomina in uso: ID e storico invariati, dipendenze nella risposta
    r = amb.client.patch(
        amb.t(az, "qualifications", q["id"]),
        headers={**h, **se(1)},
        json={"label": "Infermiere professionale"},
    )
    assert r.status_code == 200 and r.headers["etag"] == '"2"'
    assert (
        r.json()["id"] == q["id"]
        and r.json()["label"] == "Infermiere professionale"
        and r.json()["code"] == "INF"
    )
    assert [x["code"] for x in r.json()["used_by"]] == ["MED"]
    # disattivazione in uso: ammessa, la risposta riporta le dipendenze
    r = amb.client.patch(amb.t(az, "qualifications", q["id"]), headers={**h, **se(2)}, json={"active": False})
    assert r.status_code == 200 and r.json()["active"] is False and r.json()["version"] == 3
    assert [(x["code"], x["active"]) for x in r.json()["used_by"]] == [("MED", True)]
    # la revisione vecchia non cambia (nessuna modifica retroattiva)
    d1 = amb.client.get(amb.t(az, "services", s["id"]), headers=h).json()
    assert (
        d1["revisions"][0]["roles"][0]["qualification_id"] == q["id"]
        and d1["current_revision"]["id"] == rev1["id"]
    )
    # nuova revisione con la qualifica disattivata: rifiutata, nessun effetto
    prima = righe_catalogo(amb, az)
    r = amb.client.patch(
        amb.t(az, "services", s["id"]), headers={**h, **se(2)}, json={"revision": rev(900, [ruolo(q["id"])])}
    )
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "revision.roles", "code": "qualifica_non_disponibile"}
    ]
    assert righe_catalogo(amb, az) == prima
    # una nuova prestazione con la qualifica disattivata: rifiutata
    r = crea_prestazione(amb, az, h, "ALTRA", rev(600, [ruolo(q["id"])]))
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "qualifica_non_disponibile"
    assert righe_catalogo(amb, az) == prima
    # riattivazione: di nuovo utilizzabile
    r = amb.client.patch(amb.t(az, "qualifications", q["id"]), headers={**h, **se(3)}, json={"active": True})
    assert r.status_code == 200 and r.json()["active"] is True and r.json()["version"] == 4
    r = amb.client.patch(
        amb.t(az, "services", s["id"]), headers={**h, **se(2)}, json={"revision": rev(900, [ruolo(q["id"])])}
    )
    assert r.status_code == 200, r.text
    nuova = r.json()
    assert nuova["current_revision"]["revision_no"] == 2 and nuova["current_revision"]["duration_s"] == 900
    assert [x["revision_no"] for x in nuova["revisions"]] == [1, 2] and nuova["version"] == 3
    assert (
        nuova["revisions"][0]["duration_s"] == 1800 and nuova["revisions"][0]["id"] == rev1["id"]
    )  # invariata
    # storico: eventi del registro di sola aggiunta
    assert eventi(amb, az, q["id"]) == ["creato", "rinominato", "disattivato", "riattivato"]
    assert eventi(amb, az, s["id"]) == ["creato", "nuova_revisione", "nuova_revisione"]
    dq = amb.client.get(amb.t(az, "qualifications", q["id"]), headers=h)
    assert dq.status_code == 200 and dq.headers["etag"] == '"4"'
    assert [x["action"] for x in dq.json()["events"]] == ["creato", "rinominato", "disattivato", "riattivato"]
    assert [x["action"] for x in nuova["events"]] == ["creato", "nuova_revisione", "nuova_revisione"]
    # storico dei nomi (CA-CFG-007-01): il vecchio nome resta leggibile nel dettaglio
    assert [(x["label_before"], x["label_after"]) for x in dq.json()["events"]] == [
        (None, "Infermiere"),
        ("Infermiere", "Infermiere professionale"),
        (None, None),
        (None, None),
    ]
    assert amb.righe(
        az,
        "SELECT label_before, label_after FROM catalog_event WHERE object_id = %s AND action = 'rinominato'",
        uuid.UUID(q["id"]),
    ) == [("Infermiere", "Infermiere professionale")]
    assert (nuova["events"][0]["label_before"], nuova["events"][0]["label_after"]) == (None, "Prestazione")


def test_le_dipendenze_sono_solo_quelle_della_revisione_corrente(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    q1 = crea(amb, az, h, "qualifications", "Q1").json()
    q2 = crea(amb, az, h, "qualifications", "Q2").json()
    e1 = crea(amb, az, h, "equipment-types", "E1").json()
    s = crea_prestazione(
        amb, az, h, "P1", rev(60, [ruolo(q1["id"])], [{"equipment_type_id": e1["id"]}])
    ).json()
    assert [
        x["code"]
        for x in amb.client.get(amb.t(az, "equipment-types"), headers=h).json()["items"][0]["used_by"]
    ] == ["P1"]
    # la revisione 2 non usa piu Q1 ne E1: le dipendenze passano a Q2
    r = amb.client.patch(
        amb.t(az, "services", s["id"]), headers={**h, **se(2)}, json={"revision": rev(60, [ruolo(q2["id"])])}
    )
    assert r.status_code == 200
    voci = {x["code"]: x for x in amb.client.get(amb.t(az, "qualifications"), headers=h).json()["items"]}
    assert voci["Q1"]["used_by"] == [] and [x["code"] for x in voci["Q2"]["used_by"]] == ["P1"]
    assert amb.client.get(amb.t(az, "equipment-types"), headers=h).json()["items"][0]["used_by"] == []
    # disattivare Q1 (non piu in uso) e un tipo di dotazione in uso dalla corrente: la risposta
    # riporta le dipendenze
    r = amb.client.patch(
        amb.t(az, "qualifications", q2["id"]), headers={**h, **se(1)}, json={"active": False}
    )
    assert r.status_code == 200 and [x["code"] for x in r.json()["used_by"]] == ["P1"]


def test_dotazione_disattivata_o_ruolo_fuori_revisione_o_doppioni_rifiutati(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    q1 = crea(amb, az, h, "qualifications", "Q1").json()["id"]
    q2 = crea(amb, az, h, "qualifications", "Q2").json()["id"]
    e1 = crea(amb, az, h, "equipment-types", "E1").json()
    assert (
        amb.client.patch(
            amb.t(az, "equipment-types", e1["id"]), headers={**h, **se(1)}, json={"active": False}
        ).status_code
        == 200
    )
    casi = (
        (
            rev(60, [], [{"equipment_type_id": e1["id"]}]),
            "revision.equipment",
            "tipo_dotazione_non_disponibile",
        ),
        (rev(60, [ruolo(str(uuid.uuid4()))]), "revision.roles", "qualifica_non_disponibile"),  # inesistente
        (rev(60, [ruolo(q1), ruolo(q1, 2)]), "revision.roles", "ruolo_duplicato"),
        (
            rev(60, [ruolo(q1)], [{"equipment_type_id": str(uuid.uuid4()), "role_qualification_id": q2}]),
            "revision.equipment",
            "ruolo_dotazione_non_in_revisione",
        ),
    )
    for blocco, campo, codice in casi:
        r = crea_prestazione(amb, az, h, "P1", blocco)
        assert r.status_code == 422 and r.json()["field_errors"] == [{"field": campo, "code": codice}], blocco
    assert righe_catalogo(amb, az)["service_catalog"] == 0
    e2 = crea(amb, az, h, "equipment-types", "E2").json()["id"]
    doppia = rev(60, [ruolo(q1)], [{"equipment_type_id": e2}, {"equipment_type_id": e2}])
    r = crea_prestazione(amb, az, h, "P1", doppia)
    assert r.json()["field_errors"] == [{"field": "revision.equipment", "code": "dotazione_duplicata"}]
    # positivo: la stessa dotazione comune e per ruolo sono due requisiti diversi
    ok = rev(
        60, [ruolo(q1)], [{"equipment_type_id": e2}, {"equipment_type_id": e2, "role_qualification_id": q1}]
    )
    assert crea_prestazione(amb, az, h, "P1", ok).status_code == 201


def test_qualifica_di_un_altra_azienda_e_inutilizzabile_con_lo_stesso_codice_di_errore(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    _, hb = amb.utente(altra, D, [altra.s1, altra.s2])
    qb = crea(amb, altra, hb, "qualifications", "INF").json()
    r = crea_prestazione(amb, az, h, "P1", rev(60, [ruolo(qb["id"])]))
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "qualifica_non_disponibile"
    # lo stesso codice si puo usare in due aziende; nessuna lettura o modifica incrociata
    qa = crea(amb, az, h, "qualifications", "INF")
    assert qa.status_code == 201
    assert [x["id"] for x in amb.client.get(amb.t(az, "qualifications"), headers=h).json()["items"]] == [
        qa.json()["id"]
    ]
    for r in (
        amb.client.get(amb.t(az, "qualifications", qb["id"]), headers=h),
        amb.client.patch(
            amb.t(az, "qualifications", qb["id"]), headers={**h, **se(1)}, json={"active": False}
        ),
        amb.client.get(amb.t(altra, "qualifications"), headers=h),  # percorso di un'altra azienda
        amb.client.post(amb.t(altra, "qualifications"), headers=h, json={"code": "X", "label": "X"}),
        amb.client.get(amb.t(altra, "services"), headers=h),
    ):
        assert r.status_code == 404, r.request.url
    assert amb.righe(altra, "SELECT label, active, version FROM qualification") == [("Etichetta", True, 1)]


# --- permessi D9 c) / DEC-64 -----------------------------------------------------------------------------


def percorsi_scrittura(
    amb: Amb, az: Azienda, q: str, e: str, s: str
) -> list[tuple[str, str, dict[str, Any], int | None]]:
    return [
        ("post", amb.t(az, "qualifications"), {"code": "N1", "label": "N"}, None),
        ("patch", amb.t(az, "qualifications", q), {"active": False}, 1),
        ("post", amb.t(az, "equipment-types"), {"code": "N1", "label": "N"}, None),
        ("patch", amb.t(az, "equipment-types", e), {"active": False}, 1),
        ("post", amb.t(az, "services"), {"code": "N1", "name": "N", "revision": rev()}, None),
        ("patch", amb.t(az, "services", s), {"name": "Altro"}, 2),
    ]


def percorsi_lettura(amb: Amb, az: Azienda, q: str, e: str, s: str) -> list[str]:
    return [
        amb.t(az, "qualifications"),
        amb.t(az, "qualifications", q),
        amb.t(az, "equipment-types"),
        amb.t(az, "equipment-types", e),
        amb.t(az, "services"),
        amb.t(az, "services", s),
    ]


def semina(amb: Amb, az: Azienda) -> tuple[str, str, str]:
    _, hd = amb.utente(az, D, [az.s1, az.s2])
    q = crea(amb, az, hd, "qualifications", "Q1").json()["id"]
    e = crea(amb, az, hd, "equipment-types", "E1").json()["id"]
    s = crea_prestazione(amb, az, hd, "P1", rev(60, [ruolo(q)])).json()["id"]
    return q, e, s


def scrivi(amb: Amb, h: dict[str, str], voci: list[tuple[str, str, dict[str, Any], int | None]]) -> list[int]:
    return [
        amb.client.request(m.upper(), p, headers={**h, **({} if v is None else se(v))}, json=c).status_code
        for m, p, c, v in voci
    ]


def test_operatore_sempre_403_su_tutte_le_rotte(amb: Amb, az: Azienda) -> None:
    q, e, s = semina(amb, az)
    prima = righe_catalogo(amb, az)
    _, h = amb.utente(az, O, [az.s1])
    for p in percorsi_lettura(amb, az, q, e, s):
        r = amb.client.get(p, headers=h)
        assert r.status_code == 403 and r.json()["code"] == "non_consentito", p
    assert scrivi(amb, h, percorsi_scrittura(amb, az, q, e, s)) == [403] * 6
    assert righe_catalogo(amb, az) == prima
    negati = [x for x in amb.eventi(az, "cataloghi.") if x[1] == "negato"]
    assert len(negati) == 12 and {x[2] for x in negati} == {"ruolo_non_consentito"}
    assert {x[6] for x in negati} == {PERMESSO_CATALOGHI}


def test_amministrativo_scrive_solo_con_la_delega_di_configurazione_su_tutte_le_sedi(
    amb: Amb, az: Azienda
) -> None:
    """DEC-67: l'Amministrativo legge con l'ambito su almeno una sede; scrive solo con la delega di
    configurazione su TUTTE le sedi dell'azienda (ambito o delega parziale: 403, nessuna scrittura)."""
    q, e, s = semina(amb, az)
    prima = righe_catalogo(amb, az)
    d, _ = amb.utente(az, D, [az.s1, az.s2])
    a1, h1 = amb.utente(az, A, [az.s1])  # una sola sede: basta l'ambito su almeno una per leggere
    for p in percorsi_lettura(amb, az, q, e, s):
        assert amb.client.get(p, headers=h1).status_code == 200, p
    assert scrivi(amb, h1, percorsi_scrittura(amb, az, q, e, s)) == [403] * 6
    amb.delega(az, a1, d, az.s1)  # delega su tutte le SUE sedi, ma l'ambito non copre l'azienda
    assert scrivi(amb, h1, percorsi_scrittura(amb, az, q, e, s)) == [403] * 6
    a2, h2 = amb.utente(az, A, [az.s1, az.s2])
    amb.delega(az, a2, d, az.s1)  # delega parziale
    assert scrivi(amb, h2, percorsi_scrittura(amb, az, q, e, s)) == [403] * 6
    assert righe_catalogo(amb, az) == prima
    negati = [x for x in amb.eventi(az, "cataloghi.") if x[1] == "negato"]
    assert len(negati) == 18 and {x[2] for x in negati} == {"permesso_negato"}
    amb.delega(az, a2, d, az.s2)  # ora delega su tutte le sedi: scrive
    esiti = scrivi(amb, h2, percorsi_scrittura(amb, az, q, e, s))
    assert all(200 <= c < 300 for c in esiti), esiti
    assert righe_catalogo(amb, az) != prima


def test_direzione_con_mandato_parziale_o_deny_legge_ma_non_scrive(amb: Amb, az: Azienda) -> None:
    q, e, s = semina(amb, az)
    prima = righe_catalogo(amb, az)
    _, h1 = amb.utente(az, D, [az.s1])  # mandato parziale
    for p in percorsi_lettura(amb, az, q, e, s):
        assert amb.client.get(p, headers=h1).status_code == 200, p
    assert scrivi(amb, h1, percorsi_scrittura(amb, az, q, e, s)) == [403] * 6
    # il deny non si puo assegnare a una Direzione (trigger di 0008: bersaglio ammesso solo A/O): per la
    # Direzione la scrittura dipende dal solo mandato. Un A con deny su UNA sola sede legge ancora
    dd, _ = amb.utente(az, D, [az.s1, az.s2])
    a1, h_a1 = amb.utente(az, A, [az.s1, az.s2])
    amb.nega(az, a1, dd, PERMESSO_CATALOGHI, az.s2)
    assert amb.client.get(amb.t(az, "services"), headers=h_a1).status_code == 200
    assert scrivi(amb, h_a1, percorsi_scrittura(amb, az, q, e, s)) == [403] * 6
    # un A con deny su tutte le sedi non legge
    da, _ = amb.utente(az, D, [az.s1, az.s2])
    aa, ha = amb.utente(az, A, [az.s1])
    amb.nega(az, aa, da, PERMESSO_CATALOGHI, None)
    assert amb.client.get(amb.t(az, "qualifications"), headers=ha).status_code == 403
    assert righe_catalogo(amb, az) == prima
    negati = {x[2] for x in amb.eventi(az, "cataloghi.") if x[1] == "negato"}
    assert negati == {"permesso_negato"}


def test_direzione_con_mandato_pieno_scrive_controllo_positivo(amb: Amb, az: Azienda) -> None:
    q, e, s = semina(amb, az)
    _, h = amb.utente(az, D, [az.s1, az.s2])
    esiti = scrivi(amb, h, percorsi_scrittura(amb, az, q, e, s))
    assert esiti == [201, 200, 201, 200, 201, 200]


def test_senza_ticket_401(amb: Amb, az: Azienda) -> None:
    assert amb.client.get(amb.t(az, "qualifications")).status_code == 401
    assert amb.client.post(amb.t(az, "services"), json={}).status_code == 401


# --- If-Match, conflitti, validazione ----------------------------------------------------------------


def test_if_match_assente_428_vecchio_412_e_nessuna_scrittura(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    q = crea(amb, az, h, "qualifications", "Q1").json()
    p = amb.t(az, "qualifications", q["id"])
    assert amb.client.patch(p, headers=h, json={"active": False}).status_code == 428
    assert amb.client.patch(p, headers={**h, "If-Match": "*"}, json={"active": False}).status_code == 428
    assert amb.client.patch(p, headers={**h, **se(2)}, json={"active": False}).status_code == 412
    assert amb.client.patch(p, headers={**h, **se(1)}, json={"label": "Nuova"}).status_code == 200
    assert (
        amb.client.patch(p, headers={**h, **se(1)}, json={"active": False}).status_code == 412
    )  # versione vecchia
    assert amb.righe(az, "SELECT label, active, version FROM qualification") == [("Nuova", True, 2)]
    s = crea_prestazione(amb, az, h, "P1", rev()).json()
    ps = amb.t(az, "services", s["id"])
    assert amb.client.patch(ps, headers=h, json={"name": "X"}).status_code == 428
    assert amb.client.patch(ps, headers={**h, **se(1)}, json={"name": "X"}).status_code == 412
    assert amb.client.patch(ps, headers={**h, **se(2)}, json={"revision": rev(30)}).status_code == 200
    assert amb.client.patch(ps, headers={**h, **se(2)}, json={"revision": rev(40)}).status_code == 412
    assert righe_catalogo(amb, az)["service_revision"] == 2
    assert [x[0] for x in amb.eventi(az, "cataloghi.") if x[1] == "negato"] == [
        "cataloghi.qualifica_modifica"
    ] * 2 + ["cataloghi.prestazione_modifica"] * 2
    # 404 per un id inesistente, prima del controllo di versione
    assert (
        amb.client.patch(
            amb.t(az, "services", uuid.uuid4()), headers={**h, **se(1)}, json={"name": "X"}
        ).status_code
        == 404
    )


def test_nessuna_modifica_effettiva_non_scrive_ne_incrementa_la_versione(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    q = crea(amb, az, h, "qualifications", "Q1", "Uguale").json()
    r = amb.client.patch(
        amb.t(az, "qualifications", q["id"]), headers={**h, **se(1)}, json={"label": "Uguale", "active": True}
    )
    assert r.status_code == 200 and r.json()["version"] == 1
    assert eventi(amb, az, q["id"]) == ["creato"]
    s = crea_prestazione(amb, az, h, "P1", rev(), "Nome").json()
    r = amb.client.patch(
        amb.t(az, "services", s["id"]), headers={**h, **se(2)}, json={"name": "Nome", "active": True}
    )
    assert r.status_code == 200 and r.json()["version"] == 2 and len(r.json()["revisions"]) == 1
    # nome e stato senza revisione: nessuna nuova revisione
    r = amb.client.patch(
        amb.t(az, "services", s["id"]), headers={**h, **se(2)}, json={"name": "Altro", "active": False}
    )
    assert r.status_code == 200 and r.json()["version"] == 3 and len(r.json()["revisions"]) == 1
    assert eventi(amb, az, s["id"]) == ["creato", "nuova_revisione", "rinominato", "disattivato"]
    ev = amb.client.get(amb.t(az, "services", s["id"]), headers=h).json()["events"]
    assert [(x["label_before"], x["label_after"]) for x in ev] == [
        (None, "Nome"),
        (None, None),
        ("Nome", "Altro"),
        (None, None),
    ]


def test_codice_duplicato_409_anche_con_maiuscole_diverse_e_codice_immutabile(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    for percorso in ("qualifications", "equipment-types", "services"):
        assert crea(amb, az, h, percorso, "Nord-1").status_code == 201
        for codice in ("Nord-1", "NORD-1", "nord-1"):
            assert crea(amb, az, h, percorso, codice).status_code == 409, (percorso, codice)
    assert righe_catalogo(amb, az)["qualification"] == 1 and righe_catalogo(amb, az)["service_catalog"] == 1
    q = amb.righe(az, "SELECT id FROM qualification")[0][0]
    r = amb.client.patch(amb.t(az, "qualifications", q), headers={**h, **se(1)}, json={"code": "ALTRO"})
    assert r.status_code == 422
    assert amb.righe(az, "SELECT code FROM qualification") == [("Nord-1",)]


@pytest.mark.parametrize(
    "corpo",
    [
        {"code": "", "label": "x"},
        {"code": "-a", "label": "x"},
        {"code": "a b", "label": "x"},
        {"code": "a" * 33, "label": "x"},
        {"code": "ok", "label": ""},
        {"code": "ok", "label": "   "},
        {"code": "ok", "label": "x" * 121},
        {"code": "ok", "label": "a\u0000b"},
        {"code": "ok", "label": "a\nb"},
        {"code": "ok", "label": "a" + chr(0x200B) + "b"},  # carattere di formato (categoria Cf)
        {"code": "ok"},
        {"label": "x"},
        {"code": "ok", "label": "x", "active": False},
        {"code": "ok", "label": 5},
        {"code": "ok", "label": "x", "tenant_id": str(uuid.uuid4())},
    ],
)
def test_corpo_non_valido_422_senza_scritture(amb: Amb, az: Azienda, corpo: dict[str, Any]) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    for percorso in ("qualifications", "equipment-types"):
        assert amb.client.post(amb.t(az, percorso), headers=h, json=corpo).status_code == 422
    assert righe_catalogo(amb, az) == dict.fromkeys(righe_catalogo(amb, az), 0)


def test_nfkc_che_allunga_oltre_120_caratteri_422_senza_scritture(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    lungo = "\u3392" * 120  # 120 caratteri prima, 360 dopo la normalizzazione NFKC ("MHz")
    for percorso in ("qualifications", "equipment-types"):
        assert (
            amb.client.post(amb.t(az, percorso), headers=h, json={"code": "X1", "label": lungo}).status_code
            == 422
        )
    assert crea_prestazione(amb, az, h, "X1", rev(), lungo).status_code == 422
    assert righe_catalogo(amb, az) == dict.fromkeys(righe_catalogo(amb, az), 0)
    # PATCH: stesso rifiuto, nessuna scrittura (versione ed eventi invariati)
    creati = {p: crea(amb, az, h, p, "C1").json() for p in ("qualifications", "equipment-types", "services")}
    prima = righe_catalogo(amb, az)
    for percorso, voce in creati.items():
        campo = "name" if percorso == "services" else "label"
        r = amb.client.patch(
            amb.t(az, percorso, voce["id"]), headers={**h, **se(voce["version"])}, json={campo: lungo}
        )
        assert r.status_code == 422, percorso
    assert righe_catalogo(amb, az) == prima
    assert (
        amb.client.post(  # 120 caratteri che restano 120 dopo NFKC: ammessi (controllo positivo)
            amb.t(az, "qualifications"), headers=h, json={"code": "OK1", "label": "x" * 120}
        ).status_code
        == 201
    )


def test_etichetta_normalizzata_nfkc_e_patch_con_corpo_non_valido(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    r = amb.client.post(
        amb.t(az, "qualifications"), headers=h, json={"code": "Q1", "label": "  " + chr(0xFF2E) + "ivello  "}
    )
    assert r.status_code == 201 and r.json()["label"] == "Nivello"
    p = amb.t(az, "qualifications", r.json()["id"])
    for corpo in (
        {},
        {"label": ""},
        {"active": "no"},
        {"active": None},
        {"label": None},
        {"code": "X"},
        {"label": "a\tb"},
    ):
        assert amb.client.patch(p, headers={**h, **se(1)}, json=corpo).status_code == 422, corpo
    assert amb.righe(az, "SELECT version FROM qualification") == [(1,)]
    blocchi: list[dict[str, Any]] = [
        rev(0),
        rev(86_401),
        rev(60, [ruolo(str(uuid.uuid4()), 0)]),
        rev(60, [ruolo(str(uuid.uuid4()), 21)]),
        {"duration_s": 60, "roles": [], "equipment": [], "extra": 1},
        {"roles": []},
    ]
    for blocco in blocchi:
        assert crea_prestazione(amb, az, h, "P1", blocco).status_code == 422, blocco
    assert crea_prestazione(amb, az, h, "P1", rev(86_400)).status_code == 201
    s = amb.righe(az, "SELECT id FROM service_catalog")[0][0]
    assert amb.client.patch(amb.t(az, "services", s), headers={**h, **se(2)}, json={}).status_code == 422
    assert (
        amb.client.post(amb.t(az, "services"), headers=h, json={"code": "P2", "name": "x"}).status_code == 422
    )  # revisione obbligatoria


def test_concorrenza_stessa_versione_una_sola_vince_e_lo_stesso_codice_un_solo_creato(
    owner_dsn: str, app_dsn: str, amb: Amb, az: Azienda
) -> None:
    d, _ = amb.utente(az, D, [az.s1, az.s2])

    async def prova() -> tuple[list[str], list[str]]:
        engine = db.make_engine(app_dsn)
        srv = cataloghi.ServizioCataloghi(engine, RegistroAuditDb(engine), lambda: amb.banco.orologio())
        sess = realtime.Sessione(uuid.uuid4().hex, az.id, d, 1, da_ticket=False)
        try:

            async def crea_una(n: int) -> str:
                try:
                    await srv.crea_voce(
                        sess,
                        cataloghi.QUALIFICHE,
                        cataloghi.TIPO_QUALIFICA,
                        cataloghi.CreaVoce(code="DUP", label=f"Voce {n}"),
                        cataloghi.A_QUALIFICA_CREA,
                    )
                except account.ErroreAccount as exc:
                    return exc.__class__.__name__
                return "ok"

            creati = list(await asyncio.wait_for(asyncio.gather(*(crea_una(n) for n in range(4))), 30))
            q = amb.righe(az, "SELECT id FROM qualification")[0][0]

            async def modifica(n: int) -> str:
                try:
                    await srv.modifica_voce(
                        sess,
                        cataloghi.QUALIFICHE,
                        cataloghi.TIPO_QUALIFICA,
                        q,
                        cataloghi.ModificaVoce(label=f"Nuova {n}"),
                        1,
                        cataloghi.A_QUALIFICA_MODIFICA,
                    )
                except account.ErroreAccount as exc:
                    return exc.__class__.__name__
                return "ok"

            modificati = list(await asyncio.wait_for(asyncio.gather(*(modifica(n) for n in range(4))), 30))
            return creati, modificati
        finally:
            await engine.dispose()

    creati, modificati = asyncio.run(prova())
    assert sorted(creati) == ["ConflittoRisorsa"] * 3 + ["ok"], creati
    assert sorted(modificati) == ["VersioneDiversa"] * 3 + ["ok"], modificati
    assert amb.righe(az, "SELECT version FROM qualification") == [(2,)]


# --- audit -------------------------------------------------------------------------------------------


def test_audit_con_codici_fissi_bersaglio_e_nessuna_etichetta(amb: Amb, az: Azienda) -> None:
    d, h = amb.utente(az, D, [az.s1, az.s2])
    q = crea(amb, az, h, "qualifications", "Q1", "Etichetta riservata XYZ").json()
    e = crea(amb, az, h, "equipment-types", "E1", "Dotazione riservata XYZ").json()
    s = crea_prestazione(amb, az, h, "P1", rev(60, [ruolo(q["id"])]), "Nome riservato XYZ").json()
    amb.client.patch(amb.t(az, "qualifications", q["id"]), headers={**h, **se(1)}, json={"active": False})
    amb.client.patch(amb.t(az, "equipment-types", e["id"]), headers={**h, **se(1)}, json={"label": "Altra"})
    amb.client.patch(amb.t(az, "services", s["id"]), headers={**h, **se(2)}, json={"revision": rev(30)})
    amb.client.get(amb.t(az, "services"), headers=h)  # una lettura consentita non genera audit
    ev = amb.eventi(az, "cataloghi.")
    assert [(x[0], x[1], x[2] or "", x[5], x[6]) for x in ev] == [
        ("cataloghi.qualifica_crea", "consentito", "", "qualification", PERMESSO_CATALOGHI),
        ("cataloghi.dotazione_crea", "consentito", "", "equipment_type", PERMESSO_CATALOGHI),
        ("cataloghi.prestazione_crea", "consentito", "", "service", PERMESSO_CATALOGHI),
        ("cataloghi.qualifica_modifica", "consentito", "", "qualification", PERMESSO_CATALOGHI),
        ("cataloghi.dotazione_modifica", "consentito", "", "equipment_type", PERMESSO_CATALOGHI),
        ("cataloghi.prestazione_modifica", "consentito", "", "service", PERMESSO_CATALOGHI),
    ]
    assert [str(x[4]) for x in ev] == [q["id"], e["id"], s["id"], q["id"], e["id"], s["id"]]
    testo = json.dumps(amb.righe(az, "SELECT to_jsonb(t) FROM security_audit_event t"), default=str)
    assert "XYZ" not in testo
    assert d is not None


# --- contratto ---------------------------------------------------------------------------------------


def test_contratto_openapi_dichiara_le_rotte_if_match_etag_e_errori() -> None:
    spec = json.loads(CONTRATTO.read_text(encoding="utf-8"))
    base = "/api/v1/tenants/{tenant_id}/"
    for voce, ident in (
        ("qualifications", "qualification_id"),
        ("equipment-types", "equipment_type_id"),
        ("services", "service_id"),
    ):
        elenco, dettaglio = spec["paths"][base + voce], spec["paths"][base + voce + "/{" + ident + "}"]
        assert set(elenco) == {"get", "post"} and set(dettaglio) == {"get", "patch"}
        assert "ETag" in elenco["post"]["responses"]["201"]["headers"]
        assert "ETag" in dettaglio["get"]["responses"]["200"]["headers"]
        assert "ETag" in dettaglio["patch"]["responses"]["200"]["headers"]
        assert "headers" not in elenco["get"]["responses"]["200"]
        ifm = next(p for p in dettaglio["patch"]["parameters"] if p["name"] == "if-match")
        assert ifm["required"] is True
        for codice in ("401", "403", "404", "409", "412", "422", "428"):
            assert codice in dettaglio["patch"]["responses"], (voce, codice)
        for codice in ("401", "403", "409", "422"):
            assert codice in elenco["post"]["responses"], (voce, codice)
        assert not any(m in elenco or m in dettaglio for m in ("put", "delete"))  # nessuna cancellazione


# --- regola di scrittura e lettura senza database (il deny non si assegna a una Direzione nel database) ----


def _attore(ruolo: str, sedi: set[uuid.UUID], azienda: set[uuid.UUID], deny: list[uuid.UUID | None]) -> Any:
    from hcm_backend import identita, permessi

    return identita.Attore(
        account_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        ruolo=ruolo,
        site_ids=frozenset(sedi),
        eccezioni=frozenset(
            identita.EccezioneAttiva(PERMESSO_CATALOGHI, sede, permessi.DENY) for sede in deny
        ),
        sedi_azienda=frozenset(azienda),
    )


def test_regola_di_scrittura_direzione_su_tutte_le_sedi_il_deny_prevale() -> None:
    s1, s2 = uuid.uuid4(), uuid.uuid4()
    ok = cataloghi.ServizioCataloghi._scrittura_consentita
    ok(_attore(D, {s1, s2}, {s1, s2}, []))  # positivo: mandato pieno
    for attore in (
        _attore(D, {s1}, {s1, s2}, []),  # mandato parziale
        _attore(D, {s1, s2}, {s1, s2}, [s2]),  # deny su una sede
        _attore(D, {s1, s2}, {s1, s2}, [None]),  # deny su tutte
        _attore(D, set(), set(), []),  # azienda senza sedi: fail closed
        _attore(A, {s1, s2}, {s1, s2}, []),
        _attore(O, {s1, s2}, {s1, s2}, []),
    ):
        with pytest.raises(account.NonConsentito):
            ok(attore)
    lettura = cataloghi.ServizioCataloghi._lettura_consentita
    lettura(_attore(D, {s1}, {s1, s2}, []))
    lettura(_attore(A, {s1}, {s1, s2}, []))
    lettura(_attore(D, {s1, s2}, {s1, s2}, [s2]))  # il deny su una sola sede non toglie la lettura
    for attore in (
        _attore(D, {s1, s2}, {s1, s2}, [None]),
        _attore(A, {s1}, {s1, s2}, [s1]),
        _attore(A, set(), {s1, s2}, []),  # nessun ambito
        _attore(O, {s1}, {s1, s2}, []),
    ):
        with pytest.raises(account.NonConsentito):
            lettura(attore)
