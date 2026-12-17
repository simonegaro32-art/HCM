"""Checklist giornaliera delle attrezzature via API e regola pura (W-REQ-005; REQ-REQ-005, CA-REQ-005-01,
TV-REQ-005, HCM-03 BR-EQP-002/003, SC-03-27 per la parte manuale, HCM-07 DBT-23, DEC-85, INT-16).

Sessioni reali, ruolo applicativo reale, RLS FORCE. Provati: CA-REQ-005-01 (checklist assegnata a una sede ed
extra a un operatore: destinatari corretti, spunta dall'app, mancanza segnalata negli esiti della sede), voce
unica per tipo con piu origini (DBT-23), spunta preservata quando le fonti cambiano (BR-EQP-002), idempotenza
della spunta, revisione vista dal telefono, finestre dei giorni, tipo disattivato, extra doppio, operatore di
un'altra sede (404 uniforme), checklist altrui (404), Direzione sulle rotte dell'app (403), deny di PER-031
(403), altra azienda (404), audit senza nomi, storico non cancellabile. Dati sintetici."""

from __future__ import annotations

import uuid
import zoneinfo
from collections.abc import Iterator
from datetime import UTC, date, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate
from hcm_backend.checklist import Fonti, StatoVoce, componi, fonti_da
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import COGNOME, NOME, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, O, svuota_parametri_di_prova
from tests.test_operatori_api import direzione, operatore, se

PERMESSO = "operativo.risorse.gestire"


# --- regola pura ---------------------------------------------------------------------------------------


def test_regola_una_voce_per_tipo_con_tutte_le_origini_e_spunta_preservata() -> None:
    t1, t2, t3, vecchio = (uuid.UUID(int=i) for i in (1, 2, 3, 4))
    extra = uuid.UUID(int=99)
    fonti = fonti_da([t1, t2], [t1], [(extra, t3), (extra, t1)])
    assert fonti.origini[t1] == frozenset({"standard_operatore", "standard_sede", "manuale"})
    assert fonti.extra == {t3: extra, t1: extra}
    item = uuid.UUID(int=50)
    adesso = datetime(2030, 1, 1, tzinfo=UTC)
    stati = {
        t1: StatoVoce(item, "non_disponibile", adesso, 2),
        vecchio: StatoVoce(uuid.UUID(int=51), "disponibile", adesso, 3),
    }
    voci = componi(fonti, stati)
    assert [v.tipo for v in voci] == [t1, t2, t3]  # un tipo solo una volta; il tipo senza origini sparisce
    assert voci[0].origini == ("standard_operatore", "standard_sede", "manuale")
    assert (voci[0].stato, voci[0].item_id, voci[0].revisione) == (
        "non_disponibile",
        item,
        2,
    )  # spunta preservata
    assert (voci[1].stato, voci[1].item_id, voci[1].revisione) == ("non_controllato", None, 1)
    assert componi(Fonti({}), stati) == []
    # storico (esiti in sede): la voce gia spuntata resta, senza origini; quella mai controllata no
    storiche = componi(
        Fonti({}), stati | {t2: StatoVoce(uuid.UUID(int=52), "non_controllato", None, 1)}, storico=True
    )
    assert [(v.tipo, v.origini, v.stato) for v in storiche] == [
        (t1, (), "non_disponibile"),
        (vecchio, (), "disponibile"),
    ]


# --- API ------------------------------------------------------------------------------------------------


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    banco.orologio.ora = datetime.now(UTC).replace(
        microsecond=0
    )  # l'orologio vero: i giorni sono quelli della sede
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


def oggi(amb: Amb, az: Azienda, sede: uuid.UUID) -> date:
    fuso = amb.righe(az, "SELECT timezone FROM site WHERE id = %s", sede)[0][0]
    return datetime.now(UTC).astimezone(zoneinfo.ZoneInfo(str(fuso))).date()


def tipo(amb: Amb, az: Azienda, h: dict[str, str], codice: str) -> str:
    r = amb.client.post(
        amb.t(az, "equipment-types"), headers=h, json={"code": codice, "label": f"Tipo {codice}"}
    )
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def operatore_app(
    amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, codice: str
) -> tuple[str, dict[str, str]]:
    """Operatore della sede con un account Operatore collegato e una sessione dell'app."""
    account_id, ho = amb.utente(az, O, [sede])
    op = operatore(amb, az, h, sede, codice, first_name=NOME, last_name=COGNOME, account_id=str(account_id))
    return op, ho


def standard(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, *tipi: str) -> Any:
    return amb.client.put(
        amb.s(az, sede, "checklists", "standard"), headers=h, json={"equipment_type_ids": tipi}
    )


def extra(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, op: str, t: str, giorno: date) -> Any:
    corpo = {"operator_id": op, "equipment_type_id": t, "service_date": giorno.isoformat()}
    return amb.client.post(amb.s(az, sede, "checklists", "extras"), headers=h, json=corpo)


def mia(amb: Amb, ho: dict[str, str], **param: str) -> Any:
    return amb.client.get("/api/v1/me/checklists/daily", headers=ho, params=param)


def voci_mie(amb: Amb, ho: dict[str, str]) -> dict[str, dict[str, Any]]:
    r = mia(amb, ho)
    assert r.status_code == 200, r.text
    elenco = r.json()["checklists"]
    assert len(elenco) <= 1
    return {
        v["equipment_type_id"]: v | {"checklist_id": c["checklist_id"]} for c in elenco for v in c["items"]
    }


def spunta(
    amb: Amb,
    ho: dict[str, str],
    voce: dict[str, Any],
    stato: str,
    cid: str | None = None,
    rev: int | None = None,
) -> Any:
    corpo = {
        "item_id": voce["item_id"],
        "status": stato,
        "item_revision": voce["revision"] if rev is None else rev,
        "client_event_id": cid or str(uuid.uuid4()),
    }
    return amb.client.post(f"/api/v1/me/checklists/{voce['checklist_id']}/events", headers=ho, json=corpo)


def esiti(amb: Amb, az: Azienda, h: dict[str, str], sede: uuid.UUID, **param: str) -> dict[str, Any]:
    r = amb.client.get(amb.s(az, sede, "checklists"), headers=h, params=param)
    assert r.status_code == 200, r.text
    return dict(r.json())


@pytest.mark.db
def test_ca_req_005_sede_ed_extra_destinatari_spunta_in_app_e_mancanza_segnalata(
    amb: Amb, az: Azienda
) -> None:
    d, h = direzione(amb, az, az.s1)
    t_borsa, t_guanti, t_bombola, t_altro = (
        tipo(amb, az, h, c) for c in ("BORSA", "GUANTI", "BOMBOLA", "ALTRO")
    )
    uno, h_uno = operatore_app(amb, az, h, az.s1, "C001")
    due, h_due = operatore_app(amb, az, h, az.s1, "C002")
    _, h2 = direzione(amb, az, az.s2)
    fuori, h_fuori = operatore_app(amb, az, h2, az.s2, "C003")
    # dotazione standard propria di `uno`: guanti e borsa (la borsa e anche nella checklist della sede)
    r = amb.client.put(
        amb.s(az, az.s1, "operators", uno, "equipment"),
        headers={**h, **se(1)},
        json={"equipment_type_ids": [t_guanti, t_borsa]},
    )
    assert r.status_code == 200, r.text
    # checklist della sede 1: la borsa per tutto il personale
    r = standard(amb, az, h, az.s1, t_borsa)
    assert r.status_code == 200, r.text
    assert [(x["equipment_type_id"], x["since"]) for x in r.json()["items"]] == [
        (t_borsa, oggi(amb, az, az.s1).isoformat())
    ]
    # extra di oggi al solo `uno`: la bombola
    g = oggi(amb, az, az.s1)
    r = extra(amb, az, h, az.s1, uno, t_bombola, g)
    assert r.status_code == 201, r.text
    ex = r.json()["id"]

    # destinatari corretti
    mie = voci_mie(amb, h_uno)
    assert set(mie) == {t_borsa, t_guanti, t_bombola}
    assert mie[t_borsa]["origins"] == ["standard_operatore", "standard_sede"]  # una sola voce (DBT-23)
    assert mie[t_bombola]["origins"] == ["manuale"]
    assert {v["status"] for v in mie.values()} == {"non_controllato"}
    assert {v["label"] for v in mie.values()} == {"Tipo BORSA", "Tipo GUANTI", "Tipo BOMBOLA"}
    assert set(voci_mie(amb, h_due)) == {t_borsa}  # solo la checklist della sede
    assert voci_mie(amb, h_fuori) == {}  # altra sede: niente
    assert t_altro not in mie

    # spunta in app: borsa disponibile, bombola mancante
    r = spunta(amb, h_uno, mie[t_borsa], "disponibile")
    assert r.status_code == 200, r.text
    assert (r.json()["item"]["status"], r.json()["item"]["revision"], r.json()["shortage"]) == (
        "disponibile",
        2,
        False,
    )
    r = spunta(amb, h_uno, mie[t_bombola], "non_disponibile")
    assert r.status_code == 200 and r.json()["shortage"] is True

    # mancanza segnalata all'Amministrativo negli esiti della sede (nessun annullamento automatico)
    e = esiti(amb, az, h, az.s1)
    per_op = {o["operator_id"]: o for o in e["operators"]}
    assert set(per_op) == {uno, due}  # l'operatore dell'altra sede non c'e
    assert e["shortages"] == 1 and per_op[uno]["shortages"] == 1 and per_op[due]["shortages"] == 0
    stati = {v["equipment_type_id"]: (v["status"], v["origins"], v["extra_id"]) for v in per_op[uno]["items"]}
    assert stati == {
        t_borsa: ("disponibile", ["standard_operatore", "standard_sede"], None),
        t_guanti: ("non_controllato", ["standard_operatore"], None),
        t_bombola: ("non_disponibile", ["manuale"], ex),
    }
    assert per_op[due]["checklist_id"] is not None  # l'app di `due` l'ha aperta
    assert [v["status"] for v in per_op[due]["items"]] == ["non_controllato"]

    # l'extra si toglie: la voce sparisce dall'app; torna con la stessa spunta (BR-EQP-002)
    assert amb.client.delete(amb.s(az, az.s1, "checklists", "extras", ex), headers=h).status_code == 204
    assert amb.client.delete(amb.s(az, az.s1, "checklists", "extras", ex), headers=h).status_code == 404
    assert t_bombola not in voci_mie(amb, h_uno)
    # in sede la mancanza gia dichiarata resta visibile, senza origini (BR-EQP-003)
    e = esiti(amb, az, h, az.s1)
    rimasta = [v for o in e["operators"] for v in o["items"] if v["equipment_type_id"] == t_bombola]
    assert e["shortages"] == 1 and [(v["status"], v["origins"], v["extra_id"]) for v in rimasta] == [
        ("non_disponibile", [], None)
    ]
    assert extra(amb, az, h, az.s1, uno, t_bombola, g).status_code == 201
    mie = voci_mie(amb, h_uno)
    assert (mie[t_bombola]["status"], mie[t_bombola]["revision"]) == ("non_disponibile", 2)
    # la sede toglie la borsa dalla checklist: resta come dotazione propria di `uno`, sparisce per `due`
    assert standard(amb, az, h, az.s1).json()["items"] == []
    assert voci_mie(amb, h_uno)[t_borsa]["origins"] == ["standard_operatore"]
    assert voci_mie(amb, h_uno)[t_borsa]["status"] == "disponibile"
    assert voci_mie(amb, h_due) == {}

    # storico: righe chiuse, mai cancellate; eventi della spunta; nessun nome nell'audit
    assert amb.righe(az, "SELECT count(*) FROM site_checklist_standard WHERE valid_to IS NOT NULL")[0][0] == 1
    assert amb.righe(az, "SELECT count(*) FROM checklist_extra WHERE removed_at IS NOT NULL")[0][0] == 1
    assert amb.righe(az, "SELECT count(*) FROM checklist_event")[0][0] == 2
    assert amb.righe(az, "SELECT count(*) FROM checklist_item_origin WHERE removed_at IS NOT NULL")[0][0] >= 3
    eventi = amb.eventi(az, "checklist.")
    consentiti = {x[0] for x in eventi if x[1] == "consentito"}
    assert {
        "checklist.standard_sostituita",
        "checklist.extra_aggiunto",
        "checklist.extra_rimosso",
        "checklist.spunta",
        "checklist.giorno_lettura",
    } <= consentiti
    testo = repr(amb.righe(az, "SELECT * FROM security_audit_event"))
    assert NOME not in testo and COGNOME not in testo
    assert d is not None and fuori is not None


@pytest.mark.db
def test_spunta_idempotente_revisione_e_finestre(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    t = tipo(amb, az, h, "KIT")
    _, ho = operatore_app(amb, az, h, az.s1, "C010")
    assert standard(amb, az, h, az.s1, t).status_code == 200
    voce = voci_mie(amb, ho)[t]
    cid = str(uuid.uuid4())
    r1 = spunta(amb, ho, voce, "disponibile", cid)
    assert r1.status_code == 200, r1.text
    r2 = spunta(amb, ho, voce, "disponibile", cid)  # stesso invio ripetuto (telefono offline)
    assert r2.status_code == 200 and r2.json()["event_id"] == r1.json()["event_id"]
    assert r2.json()["item"]["revision"] == 2
    r3 = spunta(amb, ho, voce, "non_disponibile", cid)  # stesso id, dati diversi
    assert r3.status_code == 409 and r3.json()["code"] == "evento_duplicato"
    r4 = spunta(amb, ho, voce, "non_disponibile")  # revisione vecchia
    assert r4.status_code == 409 and r4.json()["code"] == "voce_cambiata"
    r5 = spunta(amb, ho, voce, "non_disponibile", rev=2)
    assert r5.status_code == 200 and r5.json()["item"]["revision"] == 3
    assert amb.righe(az, "SELECT previous_status, new_status FROM checklist_event ORDER BY occurred_at") == [
        ("non_controllato", "disponibile"),
        ("disponibile", "non_disponibile"),
    ]
    # voce non piu pertinente
    assert standard(amb, az, h, az.s1).status_code == 200
    r6 = spunta(amb, ho, voce, "disponibile", rev=3)
    assert r6.status_code == 409 and r6.json()["code"] == "voce_non_pertinente"
    # finestre dei giorni dell'app: da ieri a 7 giorni avanti
    g = oggi(amb, az, az.s1)
    assert mia(amb, ho, service_date=(g + timedelta(7)).isoformat()).status_code == 200
    assert mia(amb, ho, service_date=(g - timedelta(1)).isoformat()).status_code == 200
    for fuori in (g + timedelta(8), g - timedelta(2)):
        assert mia(amb, ho, service_date=fuori.isoformat()).status_code == 422
    # la spunta di un giorno futuro non e ammessa
    assert standard(amb, az, h, az.s1, t).status_code == 200
    domani = mia(amb, ho, service_date=(g + timedelta(1)).isoformat()).json()["checklists"][0]
    voce_domani = domani["items"][0] | {"checklist_id": domani["checklist_id"]}
    assert spunta(amb, ho, voce_domani, "disponibile").status_code == 422


@pytest.mark.db
def test_extra_e_standard_negativi(amb: Amb, az: Azienda) -> None:
    _, h = direzione(amb, az, az.s1)
    t = tipo(amb, az, h, "SPENTO")
    t_ok = tipo(amb, az, h, "ACCESO")
    op, _ = operatore_app(amb, az, h, az.s1, "C020")
    _, h2 = direzione(amb, az, az.s2)
    altro, _ = operatore_app(amb, az, h2, az.s2, "C021")
    r = amb.client.patch(amb.t(az, "equipment-types", t), headers={**h, **se(1)}, json={"active": False})
    assert r.status_code == 200, r.text
    g = oggi(amb, az, az.s1)
    r = standard(amb, az, h, az.s1, t)
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "equipment_type_ids", "code": "dotazione_non_disponibile"}
    ]
    assert standard(amb, az, h, az.s1, str(uuid.uuid4())).status_code == 422
    assert standard(amb, az, h, az.s1, t_ok, t_ok).status_code == 422  # doppioni
    assert extra(amb, az, h, az.s1, op, t, g).status_code == 422
    assert extra(amb, az, h, az.s1, op, t_ok, g - timedelta(1)).status_code == 422  # passato
    assert extra(amb, az, h, az.s1, op, t_ok, g + timedelta(61)).status_code == 422
    r = extra(amb, az, h, az.s1, altro, t_ok, g)  # operatore di un'altra sede: 404 uniforme
    assert r.status_code == 404
    assert extra(amb, az, h, az.s1, str(uuid.uuid4()), t_ok, g).status_code == 404
    assert extra(amb, az, h, az.s1, op, t_ok, g + timedelta(60)).status_code == 201
    r = extra(amb, az, h, az.s1, op, t_ok, g + timedelta(60))
    assert r.status_code == 409 and r.json()["code"] == "extra_gia_presente"
    # un extra di un giorno passato non si toglie piu (422): il passato resta come e stato
    d, _ = direzione(amb, az)
    with psycopg.connect(amb.banco.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        passato: Any = c.execute(
            "INSERT INTO checklist_extra (tenant_id, site_id, operator_id, service_date, equipment_type_id, "
            "created_by) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (az.id, az.s1, op, g - timedelta(1), t_ok, d),
        ).fetchone()
    r = amb.client.delete(amb.s(az, az.s1, "checklists", "extras", passato[0]), headers=h)
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "extra_id", "code": "giorno_non_ammesso"}
    ]
    # l'extra di un'altra sede non si rimuove da qui
    e2 = extra(amb, az, h2, az.s2, altro, t_ok, g)
    assert e2.status_code == 201, e2.text
    assert (
        amb.client.delete(amb.s(az, az.s1, "checklists", "extras", e2.json()["id"]), headers=h).status_code
        == 404
    )
    # esiti: finestra
    assert (
        amb.client.get(
            amb.s(az, az.s1, "checklists"),
            headers=h,
            params={"service_date": (g - timedelta(31)).isoformat()},
        ).status_code
        == 422
    )


@pytest.mark.db
def test_permessi_ruoli_checklist_altrui_e_altra_azienda(amb: Amb, az: Azienda, altra: Azienda) -> None:
    d, h = direzione(amb, az, az.s1)
    t = tipo(amb, az, h, "PERM")
    op, ho = operatore_app(amb, az, h, az.s1, "C030")
    _, ho2 = operatore_app(amb, az, h, az.s1, "C031")
    assert standard(amb, az, h, az.s1, t).status_code == 200
    voce = voci_mie(amb, ho)[t]
    # la checklist di un collega non si spunta: 404 uniforme
    assert spunta(amb, ho2, voce, "disponibile").status_code == 404
    # la Direzione non ha una checklist personale e non spunta; l'Operatore non usa le rotte dell'hub
    r = mia(amb, h)
    assert r.status_code == 200 and r.json()["checklists"] == []  # nessuna checklist personale
    assert spunta(amb, h, voce, "disponibile").status_code == 403
    assert amb.client.get(amb.s(az, az.s1, "checklists"), headers=ho).status_code in (403, 409)
    # Amministrativo della sede: consentito; con deny di PER-031: 403
    a, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    assert amb.client.get(amb.s(az, az.s1, "checklists"), headers=ha).status_code == 200
    amb.nega(az, a, d, PERMESSO, az.s1)
    for r in (
        amb.client.get(amb.s(az, az.s1, "checklists"), headers=ha),
        amb.client.get(amb.s(az, az.s1, "checklists", "standard"), headers=ha),
        standard(amb, az, ha, az.s1, t),
        extra(amb, az, ha, az.s1, op, t, oggi(amb, az, az.s1)),
    ):
        assert r.status_code == 403
    # altra azienda: nulla e visibile
    _, hb = direzione(amb, altra, altra.s1)
    assert amb.client.get(amb.s(az, az.s1, "checklists"), headers=hb).status_code == 404
    _, hob = operatore_app(amb, altra, hb, altra.s1, "C032")
    assert spunta(amb, hob, voce, "disponibile").status_code == 404
    # storico non cancellabile nemmeno dal proprietario
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute("DELETE FROM daily_checklist_item")
