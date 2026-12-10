"""Delega di configurazione end to end (W-CFG-003; REQ-CFG-003, CA-CFG-003-01, TV-CFG-003, SV-08, INT-15).

PostgreSQL vero, ruolo applicativo reale, sessioni persistenti vere (login, ticket HMAC). La delega si concede
con l'API (`PUT .../accounts/{id}/delegations` della Direzione, con `If-Match`), non con INSERT: e il percorso
che usera l'hub. Dati sintetici. Ogni prova negativa ha il suo controllo positivo e verifica l'assenza di
effetti nel database (revisioni dei parametri, sedi, deleghe, eccezioni). DEC-32 (deleghe per sede, niente
allow), DEC-64 (valori aziendali e creazione di sedi solo dalla Direzione).
Valori iniziali e limiti dei parametri: PROVVISORI (TBD-18).
"""

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.parametri_ambiente import PERMESSO, PERMESSO_SEDI, A, Amb, D, svuota_parametri_di_prova

pytestmark = pytest.mark.db
PCT = "travel_buffer_percent"
NUOVA_SEDE = {"code": "N1", "name": "Nuova", "timezone": "Europe/Rome"}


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
            origini_ws=("https://hub.prova",),
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client)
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


def conti(amb: Amb, az: Azienda, account_id: uuid.UUID) -> str:
    return "/".join([f"/api/v1/tenants/{az.id}/accounts", str(account_id)])


def versione(amb: Amb, az: Azienda, h: dict[str, str], account_id: uuid.UUID) -> int:
    """Versione dell'account dall'API (ETag di `permissions`), come la legge l'hub."""
    r = amb.client.get(conti(amb, az, account_id) + "/permissions", headers=h)
    assert r.status_code == 200, r.text
    return int(r.headers["etag"].strip('"'))


def sostituisci(
    amb: Amb, az: Azienda, h: dict[str, str], bersaglio: uuid.UUID, cosa: str, voci: list[dict[str, Any]]
) -> Any:
    """PUT dell'insieme di deleghe o eccezioni con la versione corrente dell'account (letta con la stessa `h`
    se e permesso, altrimenti dal database: le prove di negazione non dipendono dalla lettura)."""
    r = amb.client.get(conti(amb, az, bersaglio) + "/permissions", headers=h)
    if r.status_code == 200:
        v = int(r.headers["etag"].strip('"'))
    else:
        (v,) = amb.righe(az, "SELECT version FROM account WHERE id = %s", bersaglio)[0]
    percorso = "delegations" if cosa == "deleghe" else "permission-exceptions"
    chiave = "delegations" if cosa == "deleghe" else "exceptions"
    return amb.client.put(
        conti(amb, az, bersaglio) + "/" + percorso, headers={**h, **se(v)}, json={chiave: voci}
    )


def delega(tipo: str, sede: uuid.UUID) -> dict[str, Any]:
    return {"kind": tipo, "site_id": str(sede)}


def put_s(amb: Amb, az: Azienda, sede: uuid.UUID, h: dict[str, str], valore: Any, v: int) -> Any:
    return amb.client.put(
        amb.s(az, sede, "parameters", PCT),
        headers={**h, **se(v)},
        json={"value": valore, "confirm_outside_recommended": True},
    )


def del_s(amb: Amb, az: Azienda, sede: uuid.UUID, h: dict[str, str], v: int) -> Any:
    return amb.client.delete(amb.s(az, sede, "parameters", PCT), headers={**h, **se(v)})


def patch_s(amb: Amb, az: Azienda, sede: uuid.UUID, h: dict[str, str], nome: str, v: int) -> Any:
    return amb.client.patch(amb.s(az, sede), headers={**h, **se(v)}, json={"name": nome})


def senza_cid(r: Any) -> dict[str, Any]:
    """Corpo di errore senza `correlation_id` (casuale a ogni richiesta)."""
    return {k: v for k, v in r.json().items() if k != "correlation_id"}


def stato_deleghe(amb: Amb, az: Azienda, account_id: uuid.UUID) -> list[tuple[Any, ...]]:
    return amb.righe(
        az,
        "SELECT kind, site_id, revoked_at IS NOT NULL FROM delegation WHERE account_id = %s ORDER BY id",
        account_id,
    )


def n_eccezioni(amb: Amb, az: Azienda) -> int:
    return len(amb.righe(az, "SELECT id FROM permission_exception"))


# --- TV-CFG-003 / SV-08 / CA-CFG-003-01: la delega concessa dalla Direzione, usata sulla sede delegata ----


def test_tv_cfg_003_la_direzione_delega_e_l_amministrativo_configura_solo_la_sede_delegata(
    amb: Amb, az: Azienda
) -> None:
    _, hd = amb.utente(az, D, [az.s1, az.s2])
    a, h = amb.utente(az, A, [az.s1, az.s2])
    # prima della delega: nessun accesso, nemmeno in lettura, e nessun effetto
    amb.sede(h, az.s1)
    assert amb.client.get(amb.s(az, az.s1, "parameters"), headers=h).status_code == 403
    assert put_s(amb, az, az.s1, h, 30, 0).status_code == 403
    assert amb.revisioni(az) == []
    # 1. la Direzione concede la delega con If-Match: 200, una sola riga attiva, solo configurazione/sede A
    r = sostituisci(amb, az, hd, a, "deleghe", [delega("configurazione", az.s1)])
    assert r.status_code == 200, r.text
    assert [(x["kind"], x["site_id"]) for x in r.json()["delegations"]] == [("configurazione", str(az.s1))]
    assert stato_deleghe(amb, az, a) == [("configurazione", az.s1, False)]
    # il ticket di una concessione non si revoca (solo version): il contesto di sede resta valido
    # 2. sulla sede A: GET, override (PUT), reset (DELETE) dei parametri, GET S e PATCH S
    r = amb.client.get(amb.s(az, az.s1, "parameters"), headers=h)
    assert r.status_code == 200 and len(r.json()["items"]) > 0
    r = put_s(amb, az, az.s1, h, 30, 0)
    assert r.status_code == 200 and (r.json()["value"], r.json()["origin"]) == (30, "site")
    r = put_s(amb, az, az.s1, h, 35, 1)
    assert r.status_code == 200 and r.json()["site_revision_no"] == 2
    r = del_s(amb, az, az.s1, h, 2)
    assert r.status_code == 200 and r.json()["origin"] == "initial"
    assert amb.client.get(amb.s(az, az.s1), headers=h).status_code == 200
    r = patch_s(amb, az, az.s1, h, "Sede delegata", 1)
    assert r.status_code == 200 and r.json()["name"] == "Sede delegata"
    assert [(x[1], x[2], x[3], x[4]) for x in amb.revisioni(az, PCT)] == [
        (az.s1, 1, 30, False),
        (az.s1, 2, 35, False),
        (az.s1, 3, None, True),
    ]
    # 3. sulla sede B (nell'ambito di A ma NON delegata): 403 in ogni verbo, senza effetti
    amb.sede(h, az.s2)
    assert amb.client.get(amb.s(az, az.s2, "parameters"), headers=h).status_code == 403
    assert put_s(amb, az, az.s2, h, 30, 0).status_code == 403
    assert del_s(amb, az, az.s2, h, 0).status_code == 403
    assert amb.client.get(amb.s(az, az.s2), headers=h).status_code == 403
    assert patch_s(amb, az, az.s2, h, "No", 1).status_code == 403
    assert all(x[1] == az.s1 for x in amb.revisioni(az)) and len(amb.revisioni(az)) == 3
    assert amb.righe(az, "SELECT name FROM site WHERE id = %s", az.s2) == [("Sede omonima",)]
    # il contesto di sede della sessione non cambia i diritti: con il contesto sulla B non si scrive sulla A
    # per errore ne viceversa; con il contesto sulla A il controllo positivo torna a passare
    amb.sede(h, az.s1)
    assert put_s(amb, az, az.s1, h, 40, 3).status_code == 200
    # 4. valori aziendali e sedi nuove: solo la Direzione (DEC-64), anche con la delega
    assert amb.client.get(amb.t(az, "parameters"), headers=h).status_code == 403
    r = amb.client.put(
        amb.t(az, "parameters", PCT),
        headers={**h, **se(0)},
        json={"value": 20, "confirm_outside_recommended": True},
    )
    assert r.status_code == 403
    assert amb.client.post(amb.t(az, "sites"), headers=h, json=NUOVA_SEDE).status_code == 403
    assert not [x for x in amb.revisioni(az) if x[1] is None]
    assert len(amb.righe(az, "SELECT id FROM site")) == 2
    # controllo positivo: la Direzione le fa
    assert amb.client.get(amb.t(az, "parameters"), headers=hd).status_code == 200
    r = amb.client.put(
        amb.t(az, "parameters", PCT),
        headers={**hd, **se(0)},
        json={"value": 20, "confirm_outside_recommended": True},
    )
    assert r.status_code == 200
    assert amb.client.post(amb.t(az, "sites"), headers=hd, json=NUOVA_SEDE).status_code == 201
    # 5. audit: concessione con codici fissi, negazioni con codice e sede, nessun valore
    concessioni = amb.eventi(az, "permessi.delega.concessa")
    assert [(e[1], e[3], e[4], e[6]) for e in concessioni] == [("consentito", az.s1, a, "configurazione")]
    negati = [e for e in amb.eventi(az, "parametri.") if e[1] == "negato"]
    assert negati and {(e[2], e[6]) for e in negati} <= {
        ("permesso_negato", PERMESSO),
        ("ruolo_non_consentito", PERMESSO),
    }
    assert {e[3] for e in negati if e[3] is not None} <= {az.s1, az.s2}
    assert all(e[1] == "negato" for e in amb.eventi(az, "sede.aggiorna") if e[3] == az.s2)


def test_l_amministrativo_non_concede_ne_modifica_deleghe_e_eccezioni_nemmeno_con_la_delega(
    amb: Amb, az: Azienda
) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    a, h = amb.utente(az, A, [az.s1, az.s2])
    terzo, _ = amb.utente(az, A, [az.s1, az.s2])
    assert sostituisci(amb, az, hd, a, "deleghe", [delega("configurazione", az.s1)]).status_code == 200
    prima_a, prima_t = stato_deleghe(amb, az, a), stato_deleghe(amb, az, terzo)
    amb.banco.audit.eventi.clear()
    deny = {"permission_key": PERMESSO, "site_id": str(az.s1), "effect": "deny"}
    for bersaglio in (a, terzo, d):  # a se stesso, a un terzo A, alla Direzione
        for cosa, voci in (
            ("deleghe", [delega("configurazione", az.s2)]),
            ("deleghe", [delega("gdpr", az.s1)]),
            ("deleghe", []),  # anche la sola revoca
            ("eccezioni", [deny]),
            ("eccezioni", []),
        ):
            r = sostituisci(amb, az, h, bersaglio, cosa, voci)
            assert r.status_code == 403 and r.json()["code"] == "non_consentito", (bersaglio, cosa, r.text)
    # lettura delle deleghe altrui: anche negata (solo la Direzione)
    assert amb.client.get(conti(amb, az, terzo) + "/permissions", headers=h).status_code == 403
    assert stato_deleghe(amb, az, a) == prima_a and stato_deleghe(amb, az, terzo) == prima_t
    assert n_eccezioni(amb, az) == 0
    negazioni = [e for e in amb.banco.audit.eventi if e.outcome == "negato"]
    assert negazioni and {e.reason_code for e in negazioni} == {"ruolo_non_consentito"}
    # controllo positivo: la stessa richiesta fatta dalla Direzione riesce
    assert sostituisci(amb, az, hd, terzo, "deleghe", [delega("configurazione", az.s2)]).status_code == 200
    # una delega non e un'eccezione: un deny della Direzione e rifiutato su una chiave che A non ha di base
    r = sostituisci(amb, az, hd, a, "eccezioni", [deny])
    assert r.status_code == 422 and r.json()["code"] == "richiesta_non_valida"
    assert n_eccezioni(amb, az) == 0


def test_la_delega_gdpr_non_da_configurazione_e_viceversa(amb: Amb, az: Azienda) -> None:
    _, hd = amb.utente(az, D, [az.s1, az.s2])
    g, hg = amb.utente(az, A, [az.s1])
    c, hc = amb.utente(az, A, [az.s1])
    assert sostituisci(amb, az, hd, g, "deleghe", [delega("gdpr", az.s1)]).status_code == 200
    amb.sede(hg, az.s1)
    assert amb.client.get(amb.s(az, az.s1, "parameters"), headers=hg).status_code == 403
    assert put_s(amb, az, az.s1, hg, 30, 0).status_code == 403
    assert patch_s(amb, az, az.s1, hg, "No", 1).status_code == 403
    assert amb.revisioni(az) == []
    # controllo positivo: chi ha la delega di configurazione scrive
    assert sostituisci(amb, az, hd, c, "deleghe", [delega("configurazione", az.s1)]).status_code == 200
    amb.sede(hc, az.s1)
    assert put_s(amb, az, az.s1, hc, 30, 0).status_code == 200
    # la delega concessa e solo di configurazione (le rotte GDPR delegate: test_privacy_delegata)
    assert [x[0] for x in stato_deleghe(amb, az, c)] == ["configurazione"]
    # una delega a un Operatore e rifiutata
    o, _ = amb.utente(az, "operatore", [az.s1])
    assert sostituisci(amb, az, hd, o, "deleghe", [delega("configurazione", az.s1)]).status_code == 403
    assert stato_deleghe(amb, az, o) == []


def test_la_revoca_blocca_subito_anche_con_il_contesto_di_sede_gia_impostato(amb: Amb, az: Azienda) -> None:
    _, hd = amb.utente(az, D, [az.s1, az.s2])
    a, h = amb.utente(az, A, [az.s1, az.s2])
    assert sostituisci(amb, az, hd, a, "deleghe", [delega("configurazione", az.s1)]).status_code == 200
    amb.sede(h, az.s1)  # contesto di sede gia impostato sulla sessione di A
    assert put_s(amb, az, az.s1, h, 30, 0).status_code == 200
    assert len(amb.revisioni(az)) == 1
    # la Direzione revoca: l'insieme vuoto
    r = sostituisci(amb, az, hd, a, "deleghe", [])
    assert r.status_code == 200 and r.json()["delegations"] == []
    assert stato_deleghe(amb, az, a) == [("configurazione", az.s1, True)]
    # la richiesta SUCCESSIVA, con lo stesso ticket e lo stesso contesto, e bloccata e non ha effetti
    for r in (
        amb.client.get(amb.s(az, az.s1, "parameters"), headers=h),
        put_s(amb, az, az.s1, h, 40, 1),
        del_s(amb, az, az.s1, h, 1),
        patch_s(amb, az, az.s1, h, "Dopo la revoca", 1),
    ):
        assert r.status_code == 401, r.text
    # un nuovo accesso: la sessione non ha piu la delega (contesto reimpostato: 403, mai 200)
    h2 = amb.accesso(az, amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", a)[0][0])
    amb.sede(h2, az.s1)
    for r in (
        amb.client.get(amb.s(az, az.s1, "parameters"), headers=h2),
        put_s(amb, az, az.s1, h2, 40, 1),
        del_s(amb, az, az.s1, h2, 1),
        patch_s(amb, az, az.s1, h2, "Dopo la revoca", 1),
    ):
        assert r.status_code == 403, r.text
    assert [(x[1], x[3]) for x in amb.revisioni(az)] == [(az.s1, 30)]
    assert amb.righe(az, "SELECT name FROM site WHERE id = %s", az.s1) == [("Sede omonima",)]
    # audit: la revoca ha il suo evento con la sede e il tipo; le negazioni dopo la revoca hanno codice fisso
    revoche = amb.eventi(az, "permessi.delega.revocata")
    assert [(e[1], e[3], e[4], e[6]) for e in revoche] == [("consentito", az.s1, a, "configurazione")]
    negati = [e for e in amb.eventi(az, "parametri.") if e[1] == "negato"]
    assert negati and {(e[2], e[6]) for e in negati} <= {("permesso_negato", PERMESSO)}
    # controllo positivo: concessa di nuovo, A torna a scrivere (con il nuovo ticket)
    assert sostituisci(amb, az, hd, a, "deleghe", [delega("configurazione", az.s1)]).status_code == 200
    assert put_s(amb, az, az.s1, h2, 40, 1).status_code == 200


def test_un_deny_sulla_sede_prevale_sulla_delega_e_la_delega_non_esce_dalla_sede(
    amb: Amb, az: Azienda
) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    a, h = amb.utente(az, A, [az.s1, az.s2])
    assert sostituisci(amb, az, hd, a, "deleghe", [delega("configurazione", az.s1)]).status_code == 200
    assert (
        sostituisci(
            amb, az, hd, a, "deleghe", [delega("configurazione", az.s1), delega("configurazione", az.s2)]
        ).status_code
        == 200
    )
    amb.sede(h, az.s1)
    assert put_s(amb, az, az.s1, h, 30, 0).status_code == 200  # positivo
    # il deny dei parametri sulla sede A (inserito dal provisioning: l'API rifiuta un deny su una chiave che
    # A non ha di base, vedi la prova precedente) prevale sulla delega, subito
    amb.nega(az, a, d, PERMESSO, az.s1)
    # la sessione GIA aperta, con lo stesso contesto: l'attore e riletto a ogni richiesta, il deny vale subito
    assert amb.client.get(amb.s(az, az.s1, "parameters"), headers=h).status_code == 403
    assert put_s(amb, az, az.s1, h, 40, 1).status_code == 403
    assert [(x[1], x[3]) for x in amb.revisioni(az)] == [(az.s1, 30)]
    h = amb.accesso(az, amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", a)[0][0])
    amb.sede(h, az.s1)
    assert amb.client.get(amb.s(az, az.s1, "parameters"), headers=h).status_code == 403
    assert put_s(amb, az, az.s1, h, 40, 1).status_code == 403
    assert del_s(amb, az, az.s1, h, 1).status_code == 403
    assert [(x[1], x[3]) for x in amb.revisioni(az)] == [(az.s1, 30)]
    # il deny e per chiave e per sede: la sede B resta operativa, e la chiave delle sedi sulla A pure
    amb.sede(h, az.s2)
    assert put_s(amb, az, az.s2, h, 12, 0).status_code == 200
    amb.sede(h, az.s1)
    assert patch_s(amb, az, az.s1, h, "Ok", 1).status_code == 200
    negati = [e for e in amb.eventi(az, "parametri.") if e[1] == "negato"]
    assert negati and {(e[2], e[3], e[6]) for e in negati} == {("permesso_negato", az.s1, PERMESSO)}
    # un deny anche sulle sedi, su tutte le sedi: nemmeno la PATCH passa
    amb.nega(az, a, d, PERMESSO_SEDI, None)
    h = amb.accesso(az, amb.righe(az, "SELECT username_normalized FROM account WHERE id = %s", a)[0][0])
    amb.sede(h, az.s2)
    assert patch_s(amb, az, az.s2, h, "No", 1).status_code == 403


def test_altra_azienda_404_uniforme_e_nessun_effetto(amb: Amb, az: Azienda, altra: Azienda) -> None:
    _, hd = amb.utente(az, D, [az.s1, az.s2])
    a, h = amb.utente(az, A, [az.s1, az.s2])
    assert sostituisci(amb, az, hd, a, "deleghe", [delega("configurazione", az.s1)]).status_code == 200
    amb.sede(h, az.s1)
    d2, hd2 = amb.utente(altra, D, [altra.s1, altra.s2])
    prima = stato_deleghe(amb, az, a)
    sconosciuta = uuid.uuid4()

    def richieste(url_t: str, url_s: str, chi: dict[str, str], bersaglio: str) -> list[Any]:
        return [
            amb.client.get(url_s + "/parameters", headers=chi),
            amb.client.put(
                url_s + f"/parameters/{PCT}",
                headers={**chi, **se(0)},
                json={"value": 30, "confirm_outside_recommended": True},
            ),
            amb.client.delete(url_s + f"/parameters/{PCT}", headers={**chi, **se(0)}),
            amb.client.put(
                bersaglio + "/delegations",
                headers={**chi, **se(1)},
                json={"delegations": [delega("configurazione", az.s1)]},
            ),
        ]

    # A (con delega nella sua azienda) e D della propria azienda che puntano all'altra azienda: 404 uniforme,
    # identico a quello di un'azienda inesistente
    for chi in (h, hd):
        da_altra = richieste(
            f"/api/v1/tenants/{altra.id}",
            f"/api/v1/tenants/{altra.id}/sites/{altra.s1}",
            chi,
            conti(amb, altra, d2),
        )
        da_nulla = richieste(
            f"/api/v1/tenants/{sconosciuta}",
            f"/api/v1/tenants/{sconosciuta}/sites/{altra.s1}",
            chi,
            f"/api/v1/tenants/{sconosciuta}/accounts/{d2}",
        )
        assert [r.status_code for r in da_altra] == [404] * 4
        assert [senza_cid(r) for r in da_altra] == [senza_cid(r) for r in da_nulla]
    # la Direzione dell'altra azienda non tocca gli account di questa
    for r in (
        sostituisci(amb, az, hd2, a, "deleghe", [delega("configurazione", az.s2)]),
        sostituisci(amb, az, hd2, a, "deleghe", []),
    ):
        assert r.status_code == 404
    assert stato_deleghe(amb, az, a) == prima
    assert amb.revisioni(altra) == [] and amb.revisioni(az) == []
    assert not amb.righe(altra, "SELECT id FROM delegation")
    # controllo positivo: nella propria azienda la stessa operazione riesce
    assert put_s(amb, az, az.s1, h, 30, 0).status_code == 200
