"""Onboarding guidato dell'azienda (W-CFG-010; REQ-CFG-010, CA-CFG-010-01, TV-CFG-010, INT-16).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE. Provati: TV-CFG-010 (interrompere e
riprendere da una sessione nuova; avvio impedito con i minimi di DEC-69 mancanti, senza scritture; completare
e passare all'interfaccia ordinaria: dopo il completamento il wizard non accetta piu scritture), minimi
ricalcolati (una qualifica o una prestazione disattivata torna a mancare), permessi positivi e negativi
(DEC-70: D o A delegato su tutte le sedi; conferma dei parametri solo D), `If-Match`, corpo rigido, audit con
codici fissi, due aziende isolate (INT-16), contratto OpenAPI. Dati sintetici.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import account, identita, migrate, onboarding, permessi
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.onboarding_ambiente import svuota_onboarding_di_prova
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova
from tests.veicoli_ambiente import inserisci_veicolo, svuota_veicoli_di_prova

pytestmark = pytest.mark.db
CONTRATTO = Path(__file__).resolve().parents[1] / "openapi.json"
TUTTI = [
    "sedi_mancanti",
    "qualifica_mancante",
    "operatore_mancante",
    "veicolo_mancante",
    "prestazione_mancante",
    "parametri_non_confermati",
]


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
    svuota_onboarding_di_prova(owner_dsn)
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


def leggi(amb: Amb, az: Azienda, h: dict[str, str]) -> Any:
    return amb.client.get(amb.t(az, "onboarding"), headers=h)


def passo(amb: Amb, az: Azienda, h: dict[str, str], chiave: Any, v: int) -> Any:
    return amb.client.put(
        amb.t(az, "onboarding", "progress"), headers={**h, **se(v)}, json={"current_step": chiave}
    )


def conferma(amb: Amb, az: Azienda, h: dict[str, str], v: int) -> Any:
    return amb.client.post(amb.t(az, "onboarding", "parameters", "confirm"), headers={**h, **se(v)})


def completa(amb: Amb, az: Azienda, h: dict[str, str], v: int) -> Any:
    return amb.client.post(amb.t(az, "onboarding", "complete"), headers={**h, **se(v)})


def qualifica(amb: Amb, az: Azienda, h: dict[str, str], codice: str = "INF") -> str:
    r = amb.client.post(amb.t(az, "qualifications"), headers=h, json={"code": codice, "label": "Infermiere"})
    assert r.status_code == 201, r.text
    return str(r.json()["id"])


def prestazione(amb: Amb, az: Azienda, h: dict[str, str], q: str, codice: str = "MED") -> dict[str, Any]:
    corpo = {
        "code": codice,
        "name": "Medicazione",
        "revision": {"duration_s": 1800, "roles": [{"qualification_id": q, "count": 1}]},
    }
    r = amb.client.post(amb.t(az, "services"), headers=h, json=corpo)
    assert r.status_code == 201, r.text
    return dict(r.json())


def risorse(amb: Amb, az: Azienda, q: str, autore: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    """Minimi delle risorse (D19, DEC-86): un operatore attivo con la qualifica `q` e un veicolo attivo,
    inseriti dal proprietario (le rotte di operatori e veicoli hanno le loro prove)."""
    op = inserisci_operatore(amb.owner, az.id, az.s1, "ONB1")
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO operator_qualification "
            "(tenant_id, operator_id, qualification_id, valid_from, created_by) "
            "VALUES (%s, %s, %s, current_date, %s)",
            (az.id, op, q, autore),
        )
    return op, inserisci_veicolo(amb.owner, az.id, az.s1, "ONBV1", "ON001ON")


def righe(amb: Amb, az: Azienda) -> list[tuple[Any, ...]]:
    return amb.righe(
        az,
        "SELECT current_step, parameters_confirmed_by, completed_by, version FROM onboarding_progress",
    )


def azioni(amb: Amb, az: Azienda) -> list[tuple[str, str, str]]:
    """(azione, esito, motivo) degli eventi `onboarding.*`."""
    return [(x[0], x[1], x[2]) for x in amb.eventi(az, "onboarding.")]


# --- TV-CFG-010 / CA-CFG-010-01 ------------------------------------------------------------------------


def test_tv_cfg_010_interrompere_riprendere_avvio_impedito_completare(amb: Amb, az: Azienda) -> None:
    d, h = amb.utente(az, D, [az.s1, az.s2])
    r = leggi(amb, az, h)
    assert r.status_code == 200 and r.headers["etag"] == '"0"'
    stato = r.json()
    assert [(p["key"], p["available"], p["required"]) for p in stato["steps"]] == [
        ("azienda", True, False),
        ("sedi", True, True),
        ("qualifiche", True, True),
        ("operatori", True, True),
        ("veicoli", True, True),
        ("prestazioni", True, True),
        ("turni", True, False),
        ("parametri", True, True),
        ("verifica", True, False),
    ]
    assert stato["current_step"] == "azienda" and stato["version"] == 0
    assert stato["missing"] == TUTTI[1:]  # la sede c'e (DEC-58)
    assert (stato["can_complete"], stato["completed"], stato["parameters_confirmed"]) == (False, False, False)
    assert stato["can_confirm_parameters"] is True
    assert righe(amb, az) == []  # la lettura non scrive

    # avvio impedito: nessuna scrittura, negazione con motivo fisso
    assert completa(amb, az, h, 0).status_code == 409
    assert righe(amb, az) == []

    # interrompere: si salva il passo e si chiude la sessione
    r = passo(amb, az, h, "qualifiche", 0)
    assert r.status_code == 200 and r.headers["etag"] == '"1"' and r.json()["current_step"] == "qualifiche"
    assert passo(amb, az, h, "qualifiche", 1).headers["etag"] == '"1"'  # nessuna modifica effettiva
    assert amb.client.post("/api/v1/auth/logout", headers=h).status_code in (200, 204)

    # riprendere da una sessione nuova (un'altra Direzione: lo stato e dell'azienda, non della persona)
    d, h = amb.utente(az, D, [az.s1, az.s2])
    stato = leggi(amb, az, h).json()
    assert stato["current_step"] == "qualifiche" and stato["version"] == 1

    q = qualifica(amb, az, h)
    assert leggi(amb, az, h).json()["missing"] == TUTTI[2:]
    risorse(amb, az, q, d)
    assert leggi(amb, az, h).json()["missing"] == ["prestazione_mancante", "parametri_non_confermati"]
    prestazione(amb, az, h, q)
    assert leggi(amb, az, h).json()["missing"] == ["parametri_non_confermati"]
    assert completa(amb, az, h, 1).status_code == 409  # mancano ancora i parametri

    r = conferma(amb, az, h, 1)
    assert r.status_code == 200 and r.headers["etag"] == '"2"'
    stato = r.json()
    assert stato["parameters_confirmed"] is True and stato["parameters_confirmed_at"] is not None
    assert (stato["missing"], stato["can_complete"], stato["can_confirm_parameters"]) == ([], True, False)
    assert conferma(amb, az, h, 2).headers["etag"] == '"2"'  # gia confermati: nessun effetto

    assert completa(amb, az, h, 1).status_code == 412  # versione vecchia
    r = completa(amb, az, h, 2)
    assert r.status_code == 200 and r.headers["etag"] == '"3"'
    stato = r.json()
    assert stato["completed"] is True and stato["completed_at"] is not None
    assert (stato["can_complete"], stato["missing"]) == (False, [])
    assert righe(amb, az) == [("qualifiche", d, d, 3)]

    # interfaccia ordinaria: il wizard non accetta piu scritture, il completamento resta
    assert passo(amb, az, h, "sedi", 3).status_code == 409
    assert conferma(amb, az, h, 3).status_code == 409
    assert completa(amb, az, h, 3).headers["etag"] == '"3"'  # idempotente, nessuna scrittura
    assert completa(amb, az, h, 0).status_code == 200  # gia completato: la versione non conta
    assert righe(amb, az) == [("qualifiche", d, d, 3)]

    eventi = azioni(amb, az)
    consentiti = [x[0] for x in eventi if x[1] == "consentito"]
    assert consentiti == ["onboarding.passo", "onboarding.parametri_conferma", "onboarding.completamento"]
    negati = [(x[0], x[2]) for x in eventi if x[1] == "negato"]
    assert negati == [
        ("onboarding.completamento", "prerequisiti_mancanti"),
        ("onboarding.completamento", "prerequisiti_mancanti"),
        ("onboarding.completamento", "versione_diversa"),
        ("onboarding.passo", "onboarding_completato"),
        ("onboarding.parametri_conferma", "onboarding_completato"),
    ]
    oggetti = {x[6] for x in amb.eventi(az, "onboarding.") if x[1] == "consentito"}
    assert oggetti == {"configurazione.azienda_sedi", "configurazione.parametri"}


def test_i_minimi_si_ricalcolano_una_prestazione_o_qualifica_disattivata_torna_a_mancare(
    amb: Amb, az: Azienda
) -> None:
    d, h = amb.utente(az, D, [az.s1, az.s2])
    q = qualifica(amb, az, h)
    op, veicolo = risorse(amb, az, q, d)
    p = prestazione(amb, az, h, q)
    assert conferma(amb, az, h, 0).status_code == 200
    assert leggi(amb, az, h).json()["can_complete"] is True
    r = amb.client.patch(
        amb.t(az, "services", p["id"]), headers={**h, **se(p["version"])}, json={"active": False}
    )
    assert r.status_code == 200, r.text
    assert leggi(amb, az, h).json()["missing"] == ["prestazione_mancante"]
    assert completa(amb, az, h, 1).status_code == 409
    r = amb.client.patch(amb.t(az, "qualifications", q), headers={**h, **se(1)}, json={"active": False})
    assert r.status_code == 200, r.text
    # la qualifica disattivata resta associata all'operatore (lo storico non cambia): manca solo il catalogo
    assert leggi(amb, az, h).json()["missing"] == ["qualifica_mancante", "prestazione_mancante"]
    # D19: un operatore non attivo o un veicolo non attivo non contano piu
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE operator SET status = 'non_attivo', status_reason_code = 'altro' WHERE id = %s", (op,)
        )
        c.execute("UPDATE vehicle SET status = 'non_attivo' WHERE id = %s", (veicolo,))
    assert leggi(amb, az, h).json()["missing"] == TUTTI[1:5]
    assert righe(amb, az)[0][2] is None  # mai completato


# --- permessi (DEC-70) ---------------------------------------------------------------------------------


def scrive(amb: Amb, az: Azienda, h: dict[str, str], v: int = 0) -> list[int]:
    return [
        leggi(amb, az, h).status_code,
        passo(amb, az, h, "sedi", v).status_code,
        conferma(amb, az, h, v).status_code,
        completa(amb, az, h, v).status_code,
    ]


def test_operatore_amministrativo_senza_delega_e_mandato_parziale_non_accedono(amb: Amb, az: Azienda) -> None:
    d, _ = amb.utente(az, D, [az.s1, az.s2])
    _, ho = amb.utente(az, O, [az.s1, az.s2])
    assert scrive(amb, az, ho) == [403] * 4
    a1, ha1 = amb.utente(az, A, [az.s1, az.s2])
    assert scrive(amb, az, ha1) == [403] * 4  # senza delega
    amb.delega(az, a1, d, az.s1)
    assert scrive(amb, az, ha1) == [403] * 4  # delega parziale
    _, hd = amb.utente(az, D, [az.s1])
    assert scrive(amb, az, hd) == [403] * 4  # mandato parziale
    assert righe(amb, az) == []
    negati = [x for x in azioni(amb, az) if x[1] == "negato"]
    assert len(negati) == 16
    assert {x[2] for x in negati} == {"ruolo_non_consentito", "permesso_negato"}


def test_amministrativo_delegato_ovunque_salva_e_completa_ma_non_conferma_i_parametri(
    amb: Amb, az: Azienda
) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    a, ha = amb.utente(az, A, [az.s1, az.s2])
    amb.delega(az, a, d, az.s1)
    amb.delega(az, a, d, az.s2)
    stato = leggi(amb, az, ha).json()
    assert stato["can_confirm_parameters"] is False
    assert passo(amb, az, ha, "prestazioni", 0).status_code == 200
    q = qualifica(amb, az, ha)  # DEC-67: l'A delegato ovunque scrive i cataloghi
    risorse(amb, az, q, d)
    prestazione(amb, az, ha, q)
    assert conferma(amb, az, ha, 1).status_code == 403
    assert completa(amb, az, ha, 1).status_code == 409  # parametri non confermati
    assert conferma(amb, az, hd, 1).status_code == 200  # la Direzione conferma
    assert completa(amb, az, ha, 2).status_code == 200  # l'A delegato completa
    assert righe(amb, az) == [("prestazioni", d, a, 3)]
    assert ("onboarding.parametri_conferma", "negato", "ruolo_non_consentito") in azioni(amb, az)


def test_amministrativo_delegato_con_deny_su_una_sede_non_accede(amb: Amb, az: Azienda) -> None:
    d, _ = amb.utente(az, D, [az.s1, az.s2])
    a, h = amb.utente(az, A, [az.s1, az.s2])
    amb.delega(az, a, d, az.s1)
    amb.delega(az, a, d, az.s2)
    assert leggi(amb, az, h).status_code == 200  # controllo positivo
    amb.nega(az, a, d, "configurazione.azienda_sedi", az.s2)
    assert scrive(amb, az, h) == [403] * 4
    assert righe(amb, az) == []


def test_senza_ticket_401(amb: Amb, az: Azienda) -> None:
    assert amb.client.get(amb.t(az, "onboarding")).status_code == 401
    p = amb.t(az, "onboarding", "progress")
    assert amb.client.put(p, json={"current_step": "sedi"}).status_code == 401
    assert amb.client.post(amb.t(az, "onboarding", "parameters", "confirm")).status_code == 401
    assert amb.client.post(amb.t(az, "onboarding", "complete")).status_code == 401


def test_if_match_obbligatorio_e_corpo_rigido(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    p = amb.t(az, "onboarding", "progress")
    assert amb.client.put(p, headers=h, json={"current_step": "sedi"}).status_code == 428
    assert amb.client.post(amb.t(az, "onboarding", "parameters", "confirm"), headers=h).status_code == 428
    assert amb.client.post(amb.t(az, "onboarding", "complete"), headers=h).status_code == 428
    for corpo in (
        {"current_step": "inesistente"},
        {"current_step": "sedi", "completed": True},
        {},
    ):
        assert amb.client.put(p, headers={**h, **se(0)}, json=corpo).status_code == 422, corpo
    assert passo(amb, az, h, "sedi", 5).status_code == 412
    assert righe(amb, az) == []


# --- INT-16: due aziende isolate ----------------------------------------------------------------------


def test_int_16_due_aziende_onboarding_indipendenti_e_isolati(amb: Amb, az: Azienda, altra: Azienda) -> None:
    da, ha = amb.utente(az, D, [az.s1, az.s2])
    _, hb = amb.utente(altra, D, [altra.s1, altra.s2])
    q = qualifica(amb, az, ha)
    risorse(amb, az, q, da)
    prestazione(amb, az, ha, q)
    assert conferma(amb, az, ha, 0).status_code == 200
    assert completa(amb, az, ha, 1).status_code == 200
    # l'altra azienda non vede ne tocca l'onboarding della prima: 404 uniforme
    assert leggi(amb, az, hb).status_code == 404
    assert passo(amb, az, hb, "sedi", 2).status_code == 404
    assert conferma(amb, az, hb, 2).status_code == 404
    assert completa(amb, az, hb, 2).status_code == 404
    # nemmeno l'Amministrativo delegato ovunque o l'Operatore dell'altra azienda
    db, _ = amb.utente(altra, D, [altra.s1, altra.s2])
    ab, hab = amb.utente(altra, A, [altra.s1, altra.s2])
    amb.delega(altra, ab, db, altra.s1)
    amb.delega(altra, ab, db, altra.s2)
    _, hob = amb.utente(altra, O, [altra.s1])
    for h in (hab, hob):
        assert leggi(amb, az, h).status_code == 404
        assert passo(amb, az, h, "sedi", 2).status_code == 404
        assert completa(amb, az, h, 2).status_code == 404
    # e il proprio e indipendente: i cataloghi della prima non contano
    stato = leggi(amb, altra, hb).json()
    assert (stato["completed"], stato["version"]) == (False, 0)
    assert stato["missing"] == TUTTI[1:]
    assert righe(amb, altra) == []
    assert righe(amb, az) == [("parametri", da, da, 2)]


def test_due_completamenti_in_parallelo_uno_solo_scrive(amb: Amb, az: Azienda) -> None:
    d1, h1 = amb.utente(az, D, [az.s1, az.s2])
    _, h2 = amb.utente(az, D, [az.s1, az.s2])
    q = qualifica(amb, az, h1)
    risorse(amb, az, q, d1)
    prestazione(amb, az, h1, q)
    assert conferma(amb, az, h1, 0).status_code == 200
    with ThreadPoolExecutor(max_workers=2) as pool:
        esiti = list(pool.map(lambda h: completa(amb, az, h, 1), (h1, h2)))
    assert sorted(r.status_code for r in esiti) == [200, 200]  # il secondo trova gia completato
    assert {r.headers["etag"] for r in esiti} == {'"2"'}
    completati = [x for x in azioni(amb, az) if x[0] == "onboarding.completamento" and x[1] == "consentito"]
    assert len(completati) == 1
    assert righe(amb, az)[0][3] == 2


# --- contratto e regole senza database ------------------------------------------------------------------


def test_contratto_openapi_dichiara_rotte_if_match_etag_ed_errori() -> None:
    spec = json.loads(CONTRATTO.read_text(encoding="utf-8"))
    base = "/api/v1/tenants/{tenant_id}/onboarding"
    rotte = {(p, m) for p, v in spec["paths"].items() if "/onboarding" in p for m in v}
    assert rotte == {
        (base, "get"),
        (base + "/progress", "put"),
        (base + "/parameters/confirm", "post"),
        (base + "/complete", "post"),
    }
    assert "ETag" in spec["paths"][base]["get"]["responses"]["200"]["headers"]
    for percorso, metodo in rotte - {(base, "get")}:
        op = spec["paths"][percorso][metodo]
        ifm = next(p for p in op["parameters"] if p["name"] == "if-match")
        assert ifm["required"] is True
        assert "ETag" in op["responses"]["200"]["headers"]
        for codice in ("401", "403", "404", "409", "412", "422", "428"):
            assert codice in op["responses"], codice
    passi = spec["components"]["schemas"]["SalvaPasso"]["properties"]["current_step"]["enum"]
    assert passi == list(onboarding.ORDINE)  # da M05 tutti i passi sono disponibili (DEC-86)


def _attore(ruolo: str, sedi: set[uuid.UUID], azienda: set[uuid.UUID], deleghe: bool = False) -> Any:
    return identita.Attore(
        account_id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        ruolo=ruolo,
        site_ids=frozenset(sedi),
        deleghe=frozenset(identita.DelegaAttiva("configurazione", s) for s in sedi)
        if deleghe
        else frozenset(),
        sedi_azienda=frozenset(azienda),
    )


def test_regola_di_accesso_e_di_conferma_senza_database() -> None:
    s1, s2 = uuid.uuid4(), uuid.uuid4()
    ok = onboarding.ServizioOnboarding._consentito
    ok(_attore(D, {s1, s2}, {s1, s2}))
    ok(_attore(A, {s1, s2}, {s1, s2}, deleghe=True))
    for attore in (
        _attore(D, {s1}, {s1, s2}),
        _attore(A, {s1, s2}, {s1, s2}),
        _attore(A, {s1}, {s1, s2}, deleghe=True),
        _attore(O, {s1, s2}, {s1, s2}),
        _attore(D, set(), set()),
    ):
        with pytest.raises(account.NonConsentito):
            ok(attore)
    assert onboarding._puo_confermare(_attore(D, {s1, s2}, {s1, s2})) is True
    assert onboarding._puo_confermare(_attore(A, {s1, s2}, {s1, s2}, deleghe=True)) is False
    assert onboarding._puo_confermare(_attore(D, {s1}, {s1, s2})) is False
    assert onboarding._puo_confermare(_attore(D, set(), set())) is False
    # un deny sui parametri in una sede toglie la conferma (sul DB il deny a una Direzione non e ammesso dal
    # trigger di permission_exception: la prova e qui, sulla regola)
    con_deny = identita.Attore(
        account_id=uuid.uuid4(), tenant_id=uuid.uuid4(), ruolo=D, site_ids=frozenset({s1, s2}),
        eccezioni=frozenset({identita.EccezioneAttiva("configurazione.parametri", s2, permessi.DENY)}),
        sedi_azienda=frozenset({s1, s2}),
    )  # fmt: skip
    assert onboarding._puo_confermare(con_deny) is False


def test_ordine_dei_passi_e_minimi_coerenti() -> None:
    assert set(onboarding.PASSI_M04) | set(onboarding.PASSI_M05) == set(onboarding.ORDINE)
    assert set(onboarding._REQUISITO_DI_PASSO) <= set(onboarding.ORDINE)
    assert sorted(onboarding._REQUISITO_DI_PASSO.values()) == sorted(TUTTI)
