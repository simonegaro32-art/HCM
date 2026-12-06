"""Permessi individuali e deleghe via API (W-SEC-001; REQ-SEC-001, CA-SEC-001-01, TV-SEC-001; HCM-04 3.2-3.6).

Ruolo applicativo reale (non proprietario, RLS forzata), aziende e account sintetici, autenticatore di prova
solo in `tests/`. Ogni prova negativa ha il suo controllo positivo. Copre: lettura, sostituzione di eccezioni
e deleghe, escalation negate (A, se stessi, D, non delegabili, allow, sedi), revoca effettiva (ticket, REST,
WebSocket, recupero eventi), regola della sede tolta, gare, audit e matrice TST-019.
"""

from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from typing import Any

import psycopg
import pytest

from hcm_backend import account, contesto, db, identita, permessi, realtime
from hcm_backend.identita import Attore
from hcm_backend.permessi_servizio import ServizioPermessi
from tests.account_ambiente import Azienda, Env, riga, righe, senza_correlazione

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
CH = permessi.CH_ORDINARI


@pytest.fixture(autouse=True)
def pulizia(env: Env) -> None:
    env.audit.eventi.clear()


def vista(env: Env, az: Azienda, h: dict[str, str], bersaglio: uuid.UUID) -> Any:
    return env.client.get(env.url(az, bersaglio, "permissions"), headers=h)


def sostituisci(
    env: Env,
    az: Azienda | uuid.UUID,
    h: dict[str, str],
    bersaglio: uuid.UUID,
    cosa: str,
    voci: list[dict[str, Any]],
    versione: int | str | None = None,
) -> Any:
    """PUT dell'insieme completo. `versione` None = quella attuale; "" = senza If-Match."""
    percorso = "permission-exceptions" if cosa == "eccezioni" else "delegations"
    chiave = "exceptions" if cosa == "eccezioni" else "delegations"
    intestazioni = dict(h)
    if versione != "":
        if versione is None:
            assert isinstance(az, Azienda)
            versione = env.versione(az, bersaglio)
        intestazioni["If-Match"] = f'"{versione}"'
    return env.client.put(env.url(az, bersaglio, percorso), headers=intestazioni, json={chiave: voci})


def deny(chiave: str, sede: uuid.UUID | None) -> dict[str, Any]:
    return {"permission_key": chiave, "site_id": str(sede) if sede else None, "effect": "deny"}


def delega(tipo: str, sede: uuid.UUID) -> dict[str, Any]:
    return {"kind": tipo, "site_id": str(sede)}


def stato_db(env: Env, az: Azienda, sql: str, *args: Any) -> list[tuple[Any, ...]]:
    return righe(env.owner, az, sql, *args)


def attive(env: Env, az: Azienda, tabella: str, account: uuid.UUID) -> int:
    r = riga(
        env.owner,
        az,
        f"SELECT count(*) FROM {tabella} WHERE account_id = %s AND revoked_at IS NULL",  # noqa: S608
        account,
    )
    assert r is not None
    return int(r[0])


def attore_db(env: Env, az: Azienda, account_id: uuid.UUID) -> Attore | None:
    """Attore come lo ricarica il server (ruolo applicativo, RLS), con la revisione corrente."""
    revisione = riga(env.owner, az, "SELECT auth_revision FROM account WHERE id = %s", account_id)
    assert revisione is not None
    sessione = realtime.Sessione(uuid.uuid4().hex, az.id, account_id, int(revisione[0]), da_ticket=False)

    async def carica() -> Attore | None:
        engine = db.make_engine(env.dsn)
        try:
            async with contesto.transazione_async(engine, sessione) as conn:
                return await identita.carica_attore(conn, sessione)
        finally:
            await engine.dispose()

    return asyncio.run(carica())


# ===== lettura =====


def test_lettura_solo_direzione_con_baseline_etag_e_audit(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    operatore, _ = env.utente(az, O, [az.s1, az.s2])
    r = vista(env, az, hd, operatore)
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["account_id"] == str(operatore) and corpo["role_code"] == O
    assert r.headers["etag"] == f'"{corpo["version"]}"' and r.headers["cache-control"] == "no-store"
    chiavi = {v["permission_key"]: v for v in corpo["baseline"]}
    assert set(chiavi) == set(permessi.CATALOGO)
    assert chiavi["operativo.esecuzione.confermare"]["value"] == "P"
    assert chiavi[CH]["value"] == "-" and chiavi["configurazione.parametri"]["delegable"] is True
    assert chiavi["statistiche.consultare"]["delegable"] is False
    assert chiavi[CH]["per"] == ["PER-005", "PER-006", "PER-007"]
    assert sorted(chiavi[CH]["site_ids"]) == sorted([str(az.s1), str(az.s2)])
    assert corpo["exceptions"] == [] and corpo["delegations"] == []
    e = env.audit.eventi[-1]
    assert (e.action_code, e.outcome, e.target_ref, e.tenant_ref) == (
        "permessi.lettura",
        "consentito",
        operatore,
        az.id,
    )


def test_lettura_negata_a_a_e_o_prima_di_leggere_il_bersaglio(env: Env) -> None:
    az = env.azienda()
    operatore, _ = env.utente(az, O)
    for ruolo in (A, O):
        chi, h = env.utente(az, ruolo)
        for bersaglio in (
            operatore,
            uuid.uuid4(),
        ):  # esistente o no: stessa risposta, nessun accesso al bersaglio
            r = vista(env, az, h, bersaglio)
            assert r.status_code == 403 and r.json()["code"] == "non_consentito"
            e = env.audit.eventi[-1]
            assert (e.reason_code, e.outcome, e.actor_ref, e.action_code) == (
                "ruolo_non_consentito",
                "negato",
                chi,
                "permessi.lettura",
            )
    _, hd = env.utente(az, D)
    assert vista(env, az, hd, operatore).status_code == 200, "positivo"
    assert vista(env, az, hd, uuid.uuid4()).status_code == 404


def test_lettura_mostra_solo_le_sedi_del_direttore_e_404_se_nessuna_in_comune(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1])
    multi, _ = env.utente(az, A, [az.s1, az.s2])
    lontano, _ = env.utente(az, A, [az.s2])
    _, hd2 = env.utente(az, D, [az.s1, az.s2])
    assert sostituisci(env, az, hd2, multi, "deleghe", [delega("gdpr", az.s2)]).status_code == 200
    r = vista(env, az, hd, multi)
    assert r.status_code == 200
    assert r.json()["delegations"] == [], "la delega sulla sede S2 non e nell'ambito di questo D"
    assert all(v["site_ids"] == [str(az.s1)] for v in r.json()["baseline"])
    assert vista(env, az, hd2, multi).json()["delegations"][0]["site_id"] == str(az.s2), "positivo"
    ignoto = vista(env, az, hd, uuid.uuid4())
    fuori = vista(env, az, hd, lontano)
    assert (ignoto.status_code, fuori.status_code) == (404, 404)
    assert senza_correlazione(ignoto.json()) == senza_correlazione(fuori.json())
    assert env.audit.eventi[-1].reason_code == "bersaglio_fuori_ambito"


# ===== eccezioni (deny) e revoca effettiva =====


def test_deny_su_a_riduce_subito_ticket_rotte_e_si_toglie(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    amm, ha = env.utente(az, A)
    operatore, _ = env.utente(az, O)
    assert env.client.get(env.url(az), headers=ha).status_code == 200, "positivo: A gestisce prima"
    prima = env.stato(az, amm)
    r = sostituisci(env, az, hd, amm, "eccezioni", [deny(CH, az.s1)])
    assert r.status_code == 200, r.text
    assert r.headers["etag"] == f'"{prima[1] + 1}"' and r.json()["version"] == prima[1] + 1
    assert r.json()["exceptions"][0]["permission_key"] == CH and r.json()["exceptions"][0]["effect"] == "deny"
    dopo = env.stato(az, amm)
    assert (dopo[1], dopo[2]) == (prima[1] + 1, prima[2] + 1), "riduzione: version e auth_revision +1"
    assert env.client.get(env.url(az), headers=ha).status_code == 401, "il vecchio ticket non vale piu"
    nuovo = env.intestazioni(az, amm)
    # Un A con deny su account.ordinari.gestire riceve 403 su tutte le rotte account.
    corpo = {"reason_code": "prova"}
    richieste = (
        env.client.get(env.url(az), headers=nuovo),
        env.client.get(env.url(az, operatore), headers=nuovo),
        env.crea(az, nuovo, O, [az.s1]),
        env.client.patch(
            env.url(az, operatore), headers={**nuovo, **env.se(az, operatore)}, json={"display_name": "x"}
        ),
        env.client.post(
            env.url(az, operatore, "suspend"), headers={**nuovo, **env.se(az, operatore)}, json=corpo
        ),
        env.client.post(env.url(az, operatore, "reactivate"), headers={**nuovo, **env.se(az, operatore)}),
        env.client.post(
            env.url(az, operatore, "deactivate"), headers={**nuovo, **env.se(az, operatore)}, json=corpo
        ),
    )
    assert [x.status_code for x in richieste] == [403] * 7, [x.text for x in richieste]
    assert env.stato(az, operatore)[0] == "attivo", "nessun effetto"
    assert env.audit.eventi[-1].reason_code == "permesso_negato"
    # D non e toccato dal deny e gestisce ancora (positivo).
    assert env.client.get(env.url(az, operatore), headers=hd).status_code == 200
    # Revoca del deny: concessione, nessun cambio di revisione; il nuovo ticket funziona.
    r = sostituisci(env, az, hd, amm, "eccezioni", [])
    assert r.status_code == 200 and r.json()["exceptions"] == []
    ripreso = env.stato(az, amm)
    assert (ripreso[1], ripreso[2]) == (dopo[1] + 1, dopo[2]), "una concessione non tocca la revisione"
    assert env.client.get(env.url(az), headers=nuovo).status_code == 200, "ritorna la gestione"


def test_deny_per_sede_toglie_solo_quella_sede(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    o1, _ = env.utente(az, O, [az.s1])
    o2, _ = env.utente(az, O, [az.s2])
    assert sostituisci(env, az, hd, amm, "eccezioni", [deny(CH, az.s1)]).status_code == 200
    h = env.intestazioni(az, amm)
    assert env.client.get(env.url(az, o1), headers=h).status_code == 404, "S1 non e piu gestita"
    assert env.client.get(env.url(az, o2), headers=h).status_code == 200, "S2 si"
    elenco = {x["id"] for x in env.client.get(env.url(az), headers=h).json()["items"]}
    assert str(o2) in elenco and str(o1) not in elenco
    assert env.crea(az, h, O, [az.s1]).status_code == 403 and env.crea(az, h, O, [az.s2]).status_code == 201


def test_sostituzione_e_un_diff_idempotente_con_audit_per_voce(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    voci = [deny(CH, az.s1), deny("operativo.slot.consultare", None)]
    r = sostituisci(env, az, hd, amm, "eccezioni", voci)
    assert r.status_code == 200 and len(r.json()["exceptions"]) == 2
    eventi = [
        (e.action_code, e.object_code, e.reason_code, e.target_ref, e.tenant_ref) for e in env.audit.eventi
    ]
    assert sorted(eventi) == sorted(
        [
            ("permessi.eccezione.concessa", f"{CH}:deny", "", amm, az.id),
            ("permessi.eccezione.concessa", "operativo.slot.consultare:deny", "", amm, az.id),
        ]
    )
    versione = env.versione(az, amm)
    env.audit.eventi.clear()
    ripetuta = sostituisci(env, az, hd, amm, "eccezioni", voci)  # idempotente: nessun cambio
    assert ripetuta.status_code == 200 and env.versione(az, amm) == versione and env.audit.eventi == []
    assert ripetuta.headers["etag"] == f'"{versione}"'
    r = sostituisci(env, az, hd, amm, "eccezioni", [deny("operativo.slot.consultare", None)])
    assert [e.action_code for e in env.audit.eventi] == ["permessi.eccezione.revocata"]
    assert env.audit.eventi[0].object_code == f"{CH}:deny" and env.audit.eventi[0].scope_site_id == az.s1
    assert attive(env, az, "permission_exception", amm) == 1 and r.json()["exceptions"][0]["site_id"] is None
    storico = stato_db(env, az, "SELECT count(*) FROM permission_exception WHERE account_id = %s", amm)
    assert storico == [(2,)], "la voce revocata resta nello storico"
    assert "Nome sintetico" not in repr(env.audit.eventi)


def test_deny_su_o_e_ammesso_solo_su_chiavi_di_base(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    ok = sostituisci(env, az, hd, operatore, "eccezioni", [deny("operativo.esecuzione.confermare", az.s1)])
    assert ok.status_code == 200, ok.text
    assert (
        permessi.consentito(
            attore_db(env, az, operatore) or _vuoto(), "operativo.esecuzione.confermare", az.s1
        )
        is False
    )
    for chiave in (
        CH,
        "recupero.proprio",
        "sessioni.proprie",
        "credenziali.proprie",
        "configurazione.parametri",
    ):
        r = sostituisci(env, az, hd, operatore, "eccezioni", [deny(chiave, az.s1)])
        assert r.status_code == 422, (chiave, r.text)
        assert r.json()["field_errors"] == [{"field": "permission_key", "code": "deny_non_ammesso"}]
        assert chiave not in r.text, "il valore non si riflette"
        assert env.audit.eventi[-1].reason_code == "deny_non_ammesso"


def _vuoto() -> Attore:  # attore senza sedi: ogni valutazione e negata
    return Attore(uuid.uuid4(), uuid.uuid4(), O, frozenset())


# ===== escalation negate =====


@pytest.mark.parametrize("cosa", ["eccezioni", "deleghe"])
def test_a_e_o_non_concedono_mai_403_prima_di_leggere_il_bersaglio(env: Env, cosa: str) -> None:
    az = env.azienda()
    bersaglio, _ = env.utente(az, A)
    voci = [deny(CH, az.s1)] if cosa == "eccezioni" else [delega("gdpr", az.s1)]
    for ruolo in (A, O):
        chi, h = env.utente(az, ruolo)
        for obiettivo in (
            bersaglio,
            chi,
            uuid.uuid4(),
        ):  # anche se stessi o un id ignoto: il ruolo viene prima
            r = sostituisci(env, az, h, obiettivo, cosa, voci, versione=1)
            assert r.status_code == 403, (ruolo, r.text)
            assert env.audit.eventi[-1].reason_code == "ruolo_non_consentito"
    assert (
        attive(env, az, "permission_exception", bersaglio) == 0
        and attive(env, az, "delegation", bersaglio) == 0
    )
    _, hd = env.utente(az, D)
    assert sostituisci(env, az, hd, bersaglio, cosa, voci).status_code == 200


def test_la_direzione_non_concede_a_se_stessa_ne_ad_altri_d(env: Env) -> None:
    az = env.azienda()
    d1, h1 = env.utente(az, D)
    d2, _ = env.utente(az, D)
    for cosa, voci in (("eccezioni", [deny(CH, az.s1)]), ("deleghe", [delega("gdpr", az.s1)])):
        r = sostituisci(env, az, h1, d1, cosa, voci)
        assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "auto_escalation"
        r = sostituisci(env, az, h1, d2, cosa, voci)
        assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "bersaglio_non_ammesso"
    assert attive(env, az, "permission_exception", d2) == 0 and attive(env, az, "delegation", d1) == 0


def test_deleghe_solo_ad_a_mai_a_o(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    amm, _ = env.utente(az, A)
    r = sostituisci(env, az, hd, operatore, "deleghe", [delega("configurazione", az.s1)])
    assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "bersaglio_non_ammesso"
    assert attive(env, az, "delegation", operatore) == 0
    assert sostituisci(env, az, hd, amm, "deleghe", [delega("configurazione", az.s1)]).status_code == 200


@pytest.mark.parametrize(
    "chiave",
    sorted(permessi.NON_DELEGABILI),
)
@pytest.mark.parametrize("effetto", ["deny", "allow"])
def test_chiavi_non_delegabili_o_vietate_403_con_qualunque_effetto(
    env: Env, chiave: str, effetto: str
) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    amm, _ = env.utente(az, A)
    voce = {"permission_key": chiave, "site_id": str(az.s1), "effect": effetto}
    r = sostituisci(env, az, hd, amm, "eccezioni", [voce])
    assert r.status_code == 403, (chiave, effetto, r.text)
    e = env.audit.eventi[-1]
    assert (e.reason_code, e.object_code) == ("non_delegabile", chiave)
    assert attive(env, az, "permission_exception", amm) == 0


def test_allow_rifiutato_catalogo_vuoto_e_nessun_effetto_se_inserito_a_mano(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    voce = {"permission_key": "operativo.richieste.creare", "site_id": str(az.s1), "effect": "allow"}
    r = sostituisci(env, az, hd, operatore, "eccezioni", [voce])
    assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "eccezione_non_ammessa"
    assert attive(env, az, "permission_exception", operatore) == 0
    # Un allow scritto direttamente nel database (migrator) non da alcun permesso.
    import psycopg

    with psycopg.connect(env.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO permission_exception (tenant_id, account_id, permission_key, scope_site_id, effect, "
            "granted_by) SELECT %s, %s, 'operativo.richieste.creare', %s, 'allow', id FROM account "
            "WHERE role_code = 'direzione' AND tenant_id = %s",
            (az.id, operatore, az.s1, az.id),
        )
    a = attore_db(env, az, operatore)
    assert a is not None and not permessi.consentito(a, "operativo.richieste.creare", az.s1)
    assert a.eccezioni, "l'allow e caricato ma non ha effetto"


def test_sedi_fuori_mandato_multisede_parziale_e_nessuna_in_comune(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1])
    solo_s1, _ = env.utente(az, A, [az.s1])
    multi, _ = env.utente(az, A, [az.s1, az.s2])
    lontano, _ = env.utente(az, A, [az.s2])
    # sede fuori dal mandato del D (e del bersaglio)
    r = sostituisci(env, az, hd, solo_s1, "eccezioni", [deny(CH, az.s2)])
    assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "ambito_insufficiente"
    r = sostituisci(env, az, hd, solo_s1, "deleghe", [delega("gdpr", az.s2)])
    assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "ambito_insufficiente"
    # bersaglio multisede coperto in parte: nessun potere cross-scope, nemmeno su S1
    for cosa, voci in (("eccezioni", [deny(CH, az.s1)]), ("deleghe", [delega("gdpr", az.s1)])):
        r = sostituisci(env, az, hd, multi, cosa, voci)
        assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "ambito_insufficiente"
        # nessuna sede in comune: 404 uniforme, come un id ignoto
        fuori = sostituisci(env, az, hd, lontano, cosa, voci, versione=1)
        ignoto = sostituisci(env, az, hd, uuid.uuid4(), cosa, voci, versione=1)
        assert (fuori.status_code, ignoto.status_code) == (404, 404)
        assert senza_correlazione(fuori.json()) == senza_correlazione(ignoto.json())
    assert attive(env, az, "permission_exception", multi) == attive(env, az, "delegation", multi) == 0
    _, hd2 = env.utente(az, D, [az.s1, az.s2])
    assert sostituisci(env, az, hd2, multi, "eccezioni", [deny(CH, az.s2)]).status_code == 200, "positivo"


def test_validazione_422_senza_valori_limiti_e_precondizioni(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    amm, _ = env.utente(az, A)
    segreto = "chiave.segreta.da.non.riflettere"
    url = env.url(az, amm, "permission-exceptions")
    se = {**hd, **env.se(az, amm)}
    voce = deny(CH, az.s1)
    cattivi: list[Any] = [
        {"exceptions": [voce, voce]},
        {"exceptions": [deny(segreto, az.s1)]},
        {"exceptions": [{**voce, "permission_key": "NON VALIDA"}]},
        {"exceptions": [voce] * 101},
        {"exceptions": [{**voce, "extra": 1}]},
        {"exceptions": [{**voce, "effect": "allow", "site_id": None}]},
        {"exceptions": [{**voce, "site_id": "non-un-uuid"}]},
        {"exceptions": voce},
        {"altro": []},
        {},
        [],
    ]
    for corpo in cattivi:
        r = env.client.put(url, headers=se, json=corpo)
        assert r.status_code == 422, (corpo, r.status_code)
        assert segreto not in r.text and "non-un-uuid" not in r.text and "NON VALIDA" not in r.text
        assert set(r.json()) == {"type", "title", "status", "code", "correlation_id", "field_errors"}
    d_url = env.url(az, amm, "delegations")
    for corpo in (
        {"delegations": [delega("gdpr", az.s1)] * 2},
        {"delegations": [{"kind": "audit", "site_id": str(az.s1)}]},
        {"delegations": [{"kind": "gdpr"}]},
    ):
        assert env.client.put(d_url, headers=se, json=corpo).status_code == 422
    assert attive(env, az, "permission_exception", amm) == 0
    # If-Match: 428 se manca o illeggibile, 412 se diverso.
    assert sostituisci(env, az, hd, amm, "eccezioni", [voce], versione="").status_code == 428
    r = env.client.put(url, headers={**hd, "If-Match": "*"}, json={"exceptions": [voce]})
    assert r.status_code == 428
    r = sostituisci(env, az, hd, amm, "eccezioni", [voce], versione=99)
    assert r.status_code == 412 and env.audit.eventi[-1].reason_code == "versione_diversa"
    assert attive(env, az, "permission_exception", amm) == 0
    assert sostituisci(env, az, hd, amm, "eccezioni", [voce]).status_code == 200, "positivo"
    assert env.client.put(url, headers=se, json={"exceptions": []}).status_code == 412, (
        "versione ormai vecchia"
    )


def test_bersaglio_disattivato_409_sospeso_ammesso(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    sospeso, _ = env.utente(az, A, stato="sospeso")
    spento, _ = env.utente(az, A, stato="disattivato")
    voci = [deny(CH, az.s1)]
    assert sostituisci(env, az, hd, sospeso, "eccezioni", voci).status_code == 200
    r = sostituisci(env, az, hd, spento, "eccezioni", voci)
    assert r.status_code == 409 and env.audit.eventi[-1].reason_code == "bersaglio_disattivato"
    assert attive(env, az, "permission_exception", spento) == 0
    assert vista(env, az, hd, spento).status_code == 200, "la lettura resta ammessa"


def test_altro_tenant_404_uniforme_e_nessun_effetto(env: Env) -> None:
    alfa, beta = env.azienda(), env.azienda()
    _, h = env.utente(alfa, D)
    bersaglio, _ = env.utente(beta, A)
    prima = (attive(env, beta, "permission_exception", bersaglio), env.stato(beta, bersaglio))
    for r in (
        vista(env, beta, h, bersaglio),
        sostituisci(env, beta, h, bersaglio, "eccezioni", [deny(CH, beta.s1)], versione=1),
        sostituisci(env, beta, h, bersaglio, "deleghe", [delega("gdpr", beta.s1)], versione=1),
        env.client.get(f"/api/v1/tenants/abc/accounts/{bersaglio}/permissions", headers=h),
    ):
        assert r.status_code == 404 and r.json()["code"] == "risorsa_non_disponibile"
    assert (attive(env, beta, "permission_exception", bersaglio), env.stato(beta, bersaglio)) == prima
    assert {e.action_code for e in env.audit.eventi} == {
        "permessi.lettura",
        "permessi.eccezioni.sostituzione",
        "permessi.deleghe.sostituzione",
    }
    assert all(e.tenant_ref == alfa.id and e.reason_code == "tenant_diverso" for e in env.audit.eventi)
    # Con il proprio tenant, un account dell'altra azienda e invisibile (RLS), non vietato.
    assert vista(env, alfa, h, bersaglio).status_code == 404


# ===== deleghe: concessione, effetto, revoca =====


def test_delega_per_sede_effetto_revoca_e_nessuna_estensione(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    cfg, gdpr, stat = "configurazione.parametri", "gdpr.cancellazione", "statistiche.consultare"
    base = attore_db(env, az, amm)
    assert base is not None and not any(permessi.consentito(base, c, az.s1) for c in (cfg, gdpr, stat))
    prima = env.stato(az, amm)
    r = sostituisci(env, az, hd, amm, "deleghe", [delega("configurazione", az.s1)])
    assert r.status_code == 200 and r.json()["delegations"][0]["kind"] == "configurazione"
    dopo = env.stato(az, amm)
    assert (dopo[1], dopo[2]) == (prima[1] + 1, prima[2]), "concessione: version +1, revisione invariata"
    a = attore_db(env, az, amm)
    assert a is not None
    assert permessi.consentito(a, cfg, az.s1) and not permessi.consentito(a, cfg, az.s2)
    assert not permessi.consentito(a, gdpr, az.s1) and not permessi.consentito(a, stat, az.s1)
    assert [e.action_code for e in env.audit.eventi] == ["permessi.delega.concessa"]
    assert (env.audit.eventi[0].object_code, env.audit.eventi[0].scope_site_id) == ("configurazione", az.s1)
    # Revoca: riduzione, vecchi ticket 401, nessun permesso residuo.
    env.audit.eventi.clear()
    vecchio = env.intestazioni(az, amm)
    assert sostituisci(env, az, hd, amm, "deleghe", []).status_code == 200
    assert env.stato(az, amm)[2] == dopo[2] + 1, "revoca di una delega: auth_revision +1"
    assert env.client.get(env.url(az), headers=vecchio).status_code == 401
    a = attore_db(env, az, amm)
    assert a is not None and not permessi.consentito(a, cfg, az.s1)
    assert [e.action_code for e in env.audit.eventi if e.action_code.startswith("permessi.")] == [
        "permessi.delega.revocata"
    ]


# ===== sede tolta, riassegnata =====


def test_sede_tolta_revoca_deleghe_non_riviene_e_il_deny_resta(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    assert (
        sostituisci(
            env, az, hd, amm, "deleghe", [delega("gdpr", az.s1), delega("configurazione", az.s2)]
        ).status_code
        == 200
    )
    assert (
        sostituisci(env, az, hd, amm, "eccezioni", [deny("operativo.slot.consultare", az.s1)]).status_code
        == 200
    )
    env.audit.eventi.clear()
    r = env.client.patch(env.url(az, amm), headers={**hd, **env.se(az, amm)}, json={"site_ids": [str(az.s2)]})
    assert r.status_code == 200
    assert attive(env, az, "delegation", amm) == 1, "la delega su S1 e revocata nella stessa transazione"
    revocate = [e for e in env.audit.eventi if e.action_code == "permessi.delega.revocata"]
    assert (
        len(revocate) == 1
        and revocate[0].reason_code == "sede_rimossa"
        and revocate[0].scope_site_id == az.s1
    )
    # Riassegnare la sede non fa rivivere la delega; il deny (restrizione) non e stato cancellato.
    r = env.client.patch(
        env.url(az, amm), headers={**hd, **env.se(az, amm)}, json={"site_ids": [str(az.s1), str(az.s2)]}
    )
    assert r.status_code == 200
    a = attore_db(env, az, amm)
    assert a is not None
    assert not permessi.consentito(a, "gdpr.cancellazione", az.s1), "la delega non rivive"
    assert permessi.consentito(a, "configurazione.parametri", az.s2), "positivo: l'altra delega resta"
    assert not permessi.consentito(a, "operativo.slot.consultare", az.s1), "il deny resta (piu restrittivo)"
    assert attive(env, az, "permission_exception", amm) == 1


# ===== WebSocket e recupero eventi =====


def evento(az: Azienda, ambito: str, n: int) -> realtime.Evento:
    return realtime.Evento(n, az.id, ambito, "prova.evento", uuid.uuid4(), 1, datetime.now(UTC))


def pubblica(env: Env, ev: realtime.Evento) -> None:
    app = env.client.app
    asyncio.run_coroutine_threadsafe(app.state.hub.consegna(ev), app.state.loop).result(timeout=10)  # type: ignore[attr-defined]


ORIGINE = {"origin": "https://hub.prova"}


def test_ambiti_ws_ed_eventi_secondo_la_grammatica_dei_permessi(env: Env) -> None:
    az, altra = env.azienda(), env.azienda()
    d, hd = env.utente(az, D, [az.s1])
    a, ha = env.utente(az, A, [az.s1])
    o, ho = env.utente(az, O, [az.s1])
    attesi = {
        "tenant": (403, 403, 403),  # D con mandato parziale (solo S1 di due): non osserva l'azienda (m-d)
        f"site:{az.s1}": (200, 200, 403),
        f"site:{az.s2}": (403, 403, 403),
        f"site:{altra.s1}": (403, 403, 403),
        f"account:{d}": (200, 403, 403),
        f"account:{a}": (403, 200, 403),
        f"account:{o}": (403, 403, 200),
        "site:non-un-uuid": (403, 403, 403),
        "*": (403, 403, 403),
    }
    for ambito, per_ruolo in attesi.items():
        for h, atteso in zip((hd, ha, ho), per_ruolo, strict=True):
            r = env.client.get("/api/v1/eventi", params={"ambito": ambito, "dopo": 0}, headers=h)
            assert r.status_code == atteso, (ambito, r.text)
            ticket = h["Authorization"].removeprefix("Bearer ")
            with env.client.websocket_connect(
                "/api/v1/ws", headers={**ORIGINE, "Authorization": f"Bearer {ticket}"}
            ) as ws:
                ws.send_json({"tipo": "subscribe", "ambito": ambito})
                esito = ws.receive_json()
                assert (esito["kind"] == "subscribed") == (atteso == 200), (ambito, esito)


def test_ambito_tenant_solo_al_direttore_con_tutte_le_sedi(env: Env) -> None:
    az = env.azienda()
    _, intero = env.utente(az, D, [az.s1, az.s2])
    _, parziale = env.utente(az, D, [az.s1])
    _, amm = env.utente(az, A, [az.s1, az.s2])
    for h, atteso in ((intero, 200), (parziale, 403), (amm, 403)):
        r = env.client.get("/api/v1/eventi", params={"ambito": "tenant", "dopo": 0}, headers=h)
        assert r.status_code == atteso, r.text
        ticket = h["Authorization"].removeprefix("Bearer ")
        with env.client.websocket_connect(
            "/api/v1/ws", headers={**ORIGINE, "Authorization": f"Bearer {ticket}"}
        ) as ws:
            ws.send_json({"tipo": "subscribe", "ambito": "tenant"})
            assert (ws.receive_json()["kind"] == "subscribed") == (atteso == 200)


def test_revoca_della_sede_chiude_il_websocket_e_il_recupero_e_i_vecchi_ticket(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    amm, ha = env.utente(az, A, [az.s1, az.s2])
    ticket = ha["Authorization"].removeprefix("Bearer ")
    proprio, sede = f"account:{amm}", f"site:{az.s1}"
    with env.client.websocket_connect(
        "/api/v1/ws", headers={**ORIGINE, "Authorization": f"Bearer {ticket}"}
    ) as ws:
        for ambito in (sede, proprio):
            ws.send_json({"tipo": "subscribe", "ambito": ambito})
            assert ws.receive_json() == {"kind": "subscribed", "ambito": ambito}
        pubblica(env, evento(az, sede, 1))
        assert ws.receive_json()["kind"] == "event", "positivo: l'evento arriva finche il permesso c'e"
        r = env.client.patch(
            env.url(az, amm), headers={**hd, **env.se(az, amm)}, json={"site_ids": [str(az.s2)]}
        )
        assert r.status_code == 200
        # la revisione e avanzata: il vecchio ticket non vale piu e la connessione si chiude (I2)
        assert ws.receive_json() == {"kind": "session_revoked"}
    assert env.client.get("/api/v1/eventi", params={"ambito": sede, "dopo": 0}, headers=ha).status_code == 401
    nuovo = env.intestazioni(az, amm)
    assert (
        env.client.get("/api/v1/eventi", params={"ambito": sede, "dopo": 0}, headers=nuovo).status_code == 403
    )
    assert (
        env.client.get(
            "/api/v1/eventi", params={"ambito": f"site:{az.s2}", "dopo": 0}, headers=nuovo
        ).status_code
        == 200
    )
    with pytest.raises(Exception):  # noqa: B017 (vecchio ticket: connessione rifiutata)
        with env.client.websocket_connect(
            "/api/v1/ws", headers={**ORIGINE, "Authorization": f"Bearer {ticket}"}
        ):
            pass


# ===== gare =====


def test_due_put_con_la_stessa_versione_una_sola_riesce(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    amm, _ = env.utente(az, A)
    versione = env.versione(az, amm)
    voci = [
        [deny(CH, az.s1)],
        [deny("operativo.slot.consultare", az.s1)],
        [deny("operativo.viste.salvare", az.s1)],
    ]

    def una(v: list[dict[str, Any]]) -> int:
        return int(sostituisci(env, az, hd, amm, "eccezioni", v, versione=versione).status_code)

    with ThreadPoolExecutor(3) as pool:
        esiti = sorted(pool.map(una, voci))
    assert esiti == [200, 412, 412], esiti
    assert env.versione(az, amm) == versione + 1 and attive(env, az, "permission_exception", amm) == 1


def test_put_contro_sospensione_senza_deadlock(env: Env) -> None:
    for _ in range(5):
        az = env.azienda()
        _, hd = env.utente(az, D)
        _, hd2 = env.utente(az, D)
        amm, _ = env.utente(az, A)
        versione = env.versione(az, amm)

        def put(h: dict[str, str] = hd, az: Azienda = az, amm: uuid.UUID = amm, v: int = versione) -> int:
            return int(sostituisci(env, az, h, amm, "eccezioni", [deny(CH, az.s1)], versione=v).status_code)

        def sospendi(
            h: dict[str, str] = hd2, az: Azienda = az, amm: uuid.UUID = amm, v: int = versione
        ) -> int:
            r = env.client.post(
                env.url(az, amm, "suspend"),
                headers={**h, "If-Match": f'"{v}"'},
                json={"reason_code": "prova"},
            )
            return int(r.status_code)

        with ThreadPoolExecutor(2) as pool:
            f1, f2 = pool.submit(put), pool.submit(sospendi)
            esiti = (f1.result(timeout=30), f2.result(timeout=30))
        assert all(e in (200, 412) for e in esiti) and 200 in esiti, esiti  # mai 500, mai deadlock
        assert env.stato(az, amm)[0] in ("attivo", "sospeso")


# ===== matrice TST-019 =====


def _mondo(env: Env) -> dict[str, tuple[Azienda, uuid.UUID]]:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    d, _ = env.utente(az, D, [az.s1])
    a, _ = env.utente(az, A, [az.s1])
    o, _ = env.utente(az, O, [az.s1])
    delegato, _ = env.utente(az, A, [az.s1])
    ex_delegato, _ = env.utente(az, A, [az.s1])
    sospeso, _ = env.utente(az, A, [az.s1], stato="sospeso")
    spento, _ = env.utente(az, A, [az.s1], stato="disattivato")
    for chi in (delegato, ex_delegato):
        voci = [delega("configurazione", az.s1), delega("gdpr", az.s1)]
        assert sostituisci(env, az, hd, chi, "deleghe", voci).status_code == 200
    assert sostituisci(env, az, hd, ex_delegato, "deleghe", []).status_code == 200
    return {
        "D": (az, d),
        "A": (az, a),
        "O": (az, o),
        "A delegato": (az, delegato),
        "A delegato poi revocato": (az, ex_delegato),
        "sospeso": (az, sospeso),
        "disattivato": (az, spento),
    }


def test_matrice_catalogo_per_ruolo_stato_e_sede(env: Env) -> None:
    mondo = _mondo(env)
    altro = env.azienda()
    az = mondo["D"][0]
    n = 0
    for nome, (azienda, account_id) in mondo.items():
        a = attore_db(env, azienda, account_id)
        if nome in ("sospeso", "disattivato"):
            assert a is None, f"{nome}: nessun attore, ogni valutazione e negata a monte (401)"
            continue
        assert a is not None
        ruolo = {"D": D, "O": O}.get(nome, A)
        con_delega = nome == "A delegato"
        for chiave, p in permessi.CATALOGO.items():
            valore = p.valore(ruolo)
            atteso = valore in (permessi.Valore.S, permessi.Valore.C, permessi.Valore.P) or (
                ruolo == D and valore is permessi.Valore.DIREZIONE_OPERATIVA
            )
            atteso = atteso or (con_delega and chiave in permessi.TIPO_DELEGA_DI_CHIAVE)
            assert permessi.consentito(a, chiave, az.s1) is atteso, (nome, chiave, "propria sede")
            assert permessi.consentito(a, chiave, az.s2) is False, (nome, chiave, "altra sede")
            assert permessi.consentito(a, chiave, altro.s1) is False, (nome, chiave, "altro tenant")
            n += 3
    assert n > 600, "la matrice non e vuota"
    # Controlli positivi espliciti sui delegati (non solo derivati dal catalogo).
    delegato = attore_db(env, az, mondo["A delegato"][1])
    revocato = attore_db(env, az, mondo["A delegato poi revocato"][1])
    assert delegato is not None and revocato is not None
    assert permessi.consentito(delegato, "gdpr.ricerca_export", az.s1)
    assert not permessi.consentito(revocato, "gdpr.ricerca_export", az.s1)
    for chiave in permessi.NON_DELEGABILI:
        assert not permessi.consentito(delegato, chiave, az.s1), chiave
    # Sospeso e disattivato: 401 su REST.
    for nome in ("sospeso", "disattivato"):
        assert env.client.get(env.url(az), headers=env.intestazioni(az, mondo[nome][1])).status_code == 401


# Valori scritti a mano da HCM-04 (colonne D, A, O), indipendenti dal catalogo: C, P, S, A* e Dg (m-h).
ATTESI_A_MANO = [
    # chiave, D, A, A delegato, O
    ("operativo.slot.consultare", True, True, True, False),  # PER-023: D A*, A S, O -
    ("operativo.piano.confermare", True, True, True, False),  # PER-024: D A*, A C
    ("operativo.esecuzione.confermare", False, False, False, True),  # PER-034: solo O (P)
    ("configurazione.parametri", True, False, True, False),  # PER-053: D S, A Dg
    ("statistiche.consultare", True, False, False, False),  # PER-057: D S, non delegabile
    ("gdpr.ricerca_export", True, False, True, False),  # PER-061: D C, A Dg
]


def test_matrice_valori_attesi_scritti_a_mano(env: Env) -> None:
    mondo = _mondo(env)
    az = mondo["D"][0]
    nomi = ("D", "A", "A delegato", "O")
    attori = {n: attore_db(env, az, mondo[n][1]) for n in nomi}
    for chiave, *attesi in ATTESI_A_MANO:
        for nome, atteso in zip(nomi, attesi, strict=True):
            attore = attori[nome]
            assert attore is not None
            assert permessi.consentito(attore, chiave, az.s1) is atteso, (chiave, nome)


# ===== I1: un deny su una sede fuori dal mandato non si tocca =====


def _togli_s2(env: Env, az: Azienda, h: dict[str, str], amm: uuid.UUID) -> None:
    r = env.client.patch(env.url(az, amm), headers={**h, **env.se(az, amm)}, json={"site_ids": [str(az.s1)]})
    assert r.status_code == 200, r.text


def test_deny_su_sede_tolta_non_si_revoca_senza_mandato(env: Env) -> None:
    az = env.azienda()
    _, h1 = env.utente(az, D, [az.s1, az.s2])
    _, h2 = env.utente(az, D, [az.s1])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    assert sostituisci(env, az, h1, amm, "eccezioni", [deny(CH, az.s2)]).status_code == 200
    _togli_s2(env, az, h1, amm)
    assert attive(env, az, "permission_exception", amm) == 1, "il deny sulla sede tolta resta"
    # D2 (solo S1) non lo vede ne lo tocca: PUT [] non revoca nulla e non cambia la versione
    versione = env.versione(az, amm)
    assert vista(env, az, h2, amm).json()["exceptions"] == []
    assert sostituisci(env, az, h2, amm, "eccezioni", []).status_code == 200
    assert attive(env, az, "permission_exception", amm) == 1 and env.versione(az, amm) == versione
    # riassegnata S2, il deny e ancora attivo
    r = env.client.patch(
        env.url(az, amm), headers={**h1, **env.se(az, amm)}, json={"site_ids": [str(az.s1), str(az.s2)]}
    )
    assert r.status_code == 200
    a = attore_db(env, az, amm)
    assert a is not None and not permessi.consentito(a, CH, az.s2), "il deny e ancora attivo"
    assert permessi.consentito(a, CH, az.s1), "positivo: S1 non e toccata"


def test_d1_rinvia_il_corpo_del_get_con_deny_su_sede_tolta_200_senza_cambi(env: Env) -> None:
    az = env.azienda()
    _, h1 = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    assert sostituisci(env, az, h1, amm, "eccezioni", [deny(CH, az.s2)]).status_code == 200
    _togli_s2(env, az, h1, amm)
    corpo = vista(env, az, h1, amm).json()
    assert [e["permission_key"] for e in corpo["exceptions"]] == [CH]
    versione = env.versione(az, amm)
    env.audit.eventi.clear()
    voci = [
        {"permission_key": e["permission_key"], "site_id": e["site_id"], "effect": e["effect"]}
        for e in corpo["exceptions"]
    ]
    r = sostituisci(env, az, h1, amm, "eccezioni", voci)
    assert r.status_code == 200, r.text
    assert env.versione(az, amm) == versione and env.audit.eventi == [], "nessun cambio"


# ===== m-a: il permesso della chiave vale anche con corpo vuoto e per le deleghe che si revocano =====


def _senza(monkeypatch: pytest.MonkeyPatch, chiavi: set[str]) -> None:
    originale = permessi.consentito

    def filtrato(attore: Attore, chiave: str, sede: uuid.UUID | None = None) -> bool:
        return chiave not in chiavi and originale(attore, chiave, sede)

    monkeypatch.setattr(permessi, "consentito", filtrato)


def test_put_vuoto_di_eccezioni_richiede_il_permesso_di_gestirle(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1])
    amm, _ = env.utente(az, A, [az.s1])
    assert sostituisci(env, az, hd, amm, "eccezioni", [deny(CH, az.s1)]).status_code == 200
    _senza(monkeypatch, {permessi.CH_ECCEZIONI})
    r = sostituisci(env, az, hd, amm, "eccezioni", [])
    assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "permesso_negato"
    assert attive(env, az, "permission_exception", amm) == 1, "nessuna revoca"


def test_revoca_di_una_delega_richiede_il_permesso_della_sua_chiave(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1])
    amm, _ = env.utente(az, A, [az.s1])
    assert sostituisci(env, az, hd, amm, "deleghe", [delega("gdpr", az.s1)]).status_code == 200
    _senza(monkeypatch, {permessi.CH_DELEGA["gdpr"]})
    r = sostituisci(env, az, hd, amm, "deleghe", [])
    assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "permesso_negato"
    assert attive(env, az, "delegation", amm) == 1, "nessuna revoca"


# ===== I2: revisione e gara fra controllo e aggiunta dell'ambito =====


def test_dopo_un_deny_la_connessione_con_il_vecchio_ticket_si_chiude(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1])
    amm, ha = env.utente(az, A, [az.s1])
    ticket = ha["Authorization"].removeprefix("Bearer ")
    sede = f"site:{az.s1}"
    with env.client.websocket_connect(
        "/api/v1/ws", headers={**ORIGINE, "Authorization": f"Bearer {ticket}"}
    ) as ws:
        ws.send_json({"tipo": "subscribe", "ambito": sede})
        assert ws.receive_json() == {"kind": "subscribed", "ambito": sede}
        assert sostituisci(env, az, hd, amm, "eccezioni", [deny(CH, az.s1)]).status_code == 200
        assert ws.receive_json() == {"kind": "session_revoked"}
        pubblica(env, evento(az, sede, 1))  # nessun evento arriva piu a questa connessione
    with pytest.raises(Exception):  # noqa: B017 (vecchio ticket: connessione rifiutata)
        with env.client.websocket_connect(
            "/api/v1/ws", headers={**ORIGINE, "Authorization": f"Bearer {ticket}"}
        ):
            pass


def test_gara_riduzione_fra_controllo_e_aggiunta_dell_ambito(env: Env) -> None:
    az = env.azienda()
    amm, ha = env.utente(az, A, [az.s1])
    ticket = ha["Authorization"].removeprefix("Bearer ")
    sede = f"site:{az.s1}"
    originale = env.auth.consentito
    chiamate: list[str] = []

    def con_gancio(sessione: realtime.Sessione, ambito: str) -> bool:
        esito = originale(sessione, ambito)
        chiamate.append(ambito)
        if (
            len(chiamate) == 2
        ):  # il secondo controllo (sotto il lock, prima dell'aggiunta): la revisione avanza
            with psycopg.connect(env.owner) as c:
                c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
                c.execute("UPDATE account SET auth_revision = auth_revision + 1 WHERE id = %s", (amm,))
        return esito

    env.auth.consentito = con_gancio  # type: ignore[method-assign]
    try:
        with env.client.websocket_connect(
            "/api/v1/ws", headers={**ORIGINE, "Authorization": f"Bearer {ticket}"}
        ) as ws:
            ws.send_json({"tipo": "subscribe", "ambito": sede})
            assert ws.receive_json() == {"kind": "error", "codice": "sottoscrizione_rifiutata"}
            pubblica(env, evento(az, sede, 1))
            ws.send_json({"tipo": "subscribe", "ambito": sede})
            assert ws.receive_json() == {"kind": "error", "codice": "sottoscrizione_rifiutata"}
    finally:
        env.auth.consentito = originale  # type: ignore[method-assign]
    assert len(chiamate) >= 2, "il controllo e stato ripetuto sotto il lock"


# ===== m-g: il rifiuto del trigger (concedente non piu D attivo) non e un 500 =====


def test_concedente_sospeso_fra_lettura_e_scrittura_401_e_nessuna_voce(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    az = env.azienda()
    d, hd = env.utente(az, D, [az.s1])
    amm, _ = env.utente(az, A, [az.s1])
    originale = ServizioPermessi._attore_direzione

    async def con_gancio(conn: Any, sessione: realtime.Sessione) -> Attore:
        attore = await originale(conn, sessione)
        with psycopg.connect(env.owner) as c:  # il D viene sospeso dopo la lettura dell'attore
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute("UPDATE account SET status = 'sospeso' WHERE id = %s", (d,))
        return attore

    monkeypatch.setattr(ServizioPermessi, "_attore_direzione", staticmethod(con_gancio))
    for cosa, voci in (("eccezioni", [deny(CH, az.s1)]), ("deleghe", [delega("gdpr", az.s1)])):
        env.audit.eventi.clear()
        r = sostituisci(env, az, hd, amm, cosa, voci)
        assert r.status_code == 401, (cosa, r.text)
        assert r.headers["content-type"].startswith("application/problem+json")
        assert attive(env, az, "permission_exception", amm) == 0 and attive(env, az, "delegation", amm) == 0
        with psycopg.connect(env.owner) as c:  # ripristina per la prova successiva
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute("UPDATE account SET status = 'attivo' WHERE id = %s", (d,))


def test_nuovo_deny_su_sede_tolta_al_bersaglio_403_ma_quello_attivo_si_rinvia(env: Env) -> None:
    az = env.azienda()
    _, h1 = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1])
    r = sostituisci(env, az, h1, amm, "eccezioni", [deny(CH, az.s2)])
    assert r.status_code == 403 and env.audit.eventi[-1].reason_code == "ambito_insufficiente"
    assert attive(env, az, "permission_exception", amm) == 0


def _stato_account(env: Env, az: Azienda, account_id: uuid.UUID, stato: str) -> None:
    with psycopg.connect(env.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE account SET status = %s WHERE id = %s", (stato, account_id))


def test_d_sospeso_durante_un_put_di_sola_revoca_401(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    az = env.azienda()
    d, hd = env.utente(az, D, [az.s1])
    amm, _ = env.utente(az, A, [az.s1])
    assert sostituisci(env, az, hd, amm, "eccezioni", [deny(CH, az.s1)]).status_code == 200
    originale = ServizioPermessi._attore_direzione

    async def con_gancio(conn: Any, sessione: realtime.Sessione) -> Attore:
        attore = await originale(conn, sessione)
        _stato_account(env, az, d, "sospeso")
        return attore

    monkeypatch.setattr(ServizioPermessi, "_attore_direzione", staticmethod(con_gancio))
    r = sostituisci(env, az, hd, amm, "eccezioni", [])  # sola revoca
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json")
    assert attive(env, az, "permission_exception", amm) == 1, "nessuna revoca"


def test_patch_che_toglie_la_sede_con_trigger_che_rifiuta_401_mai_500(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    az = env.azienda()
    d, hd = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    assert sostituisci(env, az, hd, amm, "deleghe", [delega("gdpr", az.s2)]).status_code == 200
    originale = account.ServizioAccount._revoca_per_sede

    async def con_gancio(self: Any, conn: Any, attore: Any, account_id: Any, sedi: Any) -> Any:
        _stato_account(env, az, d, "sospeso")  # il D non e piu attivo quando parte la revoca
        return await originale(self, conn, attore, account_id, sedi)

    monkeypatch.setattr(account.ServizioAccount, "_revoca_per_sede", con_gancio)
    r = env.client.patch(env.url(az, amm), headers={**hd, **env.se(az, amm)}, json={"site_ids": [str(az.s1)]})
    assert r.status_code == 401 and r.headers["content-type"].startswith("application/problem+json"), r.text
    assert attive(env, az, "delegation", amm) == 1, "tutto annullato: nessuna revoca, nessuna sede tolta"
    sql = "SELECT count(*) FROM account_site_scope WHERE account_id = %s AND revoked_at IS NULL"
    assert righe(env.owner, az, sql, amm) == [(2,)]


def test_patch_eventi_di_revoca_allow_con_object_code_come_il_put(env: Env) -> None:
    az = env.azienda()
    d, hd = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    with psycopg.connect(env.owner) as c:  # allow scritto a mano (DEC-32: il PUT lo rifiuta)
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO permission_exception (tenant_id, account_id, permission_key, scope_site_id, effect, "
            "granted_by) VALUES (%s, %s, %s, %s, 'allow', %s)",
            (az.id, amm, CH, az.s2, d),
        )
    env.audit.eventi.clear()
    r = env.client.patch(env.url(az, amm), headers={**hd, **env.se(az, amm)}, json={"site_ids": [str(az.s1)]})
    assert r.status_code == 200, r.text
    revocate = [e for e in env.audit.eventi if e.action_code == "permessi.eccezione.revocata"]
    assert [(e.object_code, e.reason_code) for e in revocate] == [(f"{CH}:allow", "sede_rimossa")]
