"""Correzioni della revisione indipendente di W-SEC-002 (B1, I1, I3-I6, M3-M7).

Stesso ambiente di `test_account_api.py` (ruolo applicativo reale, aziende e autenticatore di prova).
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest
import structlog

from hcm_backend import account, db, identita, realtime
from hcm_backend.audit import RegistroAuditDb
from tests.account_ambiente import Azienda, Env, riga, senza_correlazione

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741


@pytest.fixture(autouse=True)
def pulizia(env: Env) -> None:
    env.audit.eventi.clear()
    env.impatti.risultato, env.impatti.errore = [], None
    env.impatti.chiamate.clear()


SEGRETI = ("segreto-user-xyz", "Nome Riservato Sintetico", "Nome Riservato Due", "nota riservata sintetica")


@contextmanager
def guasto(env: Env, az: Azienda, tabella: str, evento: str) -> Iterator[None]:
    """Un trigger che fa fallire la scrittura per la sola azienda indicata (errore DB imprevisto)."""
    nome = f"prova_guasto_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(env.owner, autocommit=True) as c:
        c.execute(
            f"CREATE FUNCTION {nome}() RETURNS trigger LANGUAGE plpgsql AS "
            "$$ BEGIN RAISE EXCEPTION 'guasto sintetico'; END $$"
        )
        c.execute(
            f"CREATE TRIGGER {nome} BEFORE {evento} ON {tabella} FOR EACH ROW "
            f"WHEN (NEW.tenant_id = '{az.id}') EXECUTE FUNCTION {nome}()"
        )
    try:
        yield
    finally:
        with psycopg.connect(env.owner, autocommit=True) as c:
            c.execute(f"DROP TRIGGER {nome} ON {tabella}")
            c.execute(f"DROP FUNCTION {nome}()")


def test_b1_errore_db_imprevisto_non_scrive_valori_nei_log(
    env: Env, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    corpo = {
        "username": SEGRETI[0],
        "display_name": SEGRETI[1],
        "role_code": O,
        "site_ids": [str(az.s1)],
    }
    prove = [
        ("POST", env.url(az), {}, corpo, "credential", "INSERT"),
        (
            "PATCH",
            env.url(az, operatore),
            env.se(az, operatore),
            {"display_name": SEGRETI[2]},
            "account",
            "UPDATE",
        ),
        (
            "POST",
            env.url(az, operatore, "suspend"),
            env.se(az, operatore),
            {"reason_code": "prova", "reason_note": SEGRETI[3]},
            "account",
            "UPDATE",
        ),
    ]
    with structlog.testing.capture_logs() as log:
        for metodo, url, extra, json, tabella, evento in prove:
            with guasto(env, az, tabella, evento):
                r = env.client.request(metodo, url, headers={**hd, **extra}, json=json)
            assert r.status_code == 500, (metodo, r.text)
            assert r.headers["content-type"] == "application/problem+json"
            assert r.headers["cache-control"] == "no-store"
            assert r.json()["code"] == "errore_interno" and r.json()["correlation_id"]
            assert r.headers["x-correlation-id"] == r.json()["correlation_id"]
            assert set(r.json()) == {"type", "title", "status", "code", "correlation_id"}
    fuori = capfd.readouterr()
    tracce = [caplog.text, fuori.out, fuori.err, repr(log)]
    for segreto in (*SEGRETI, "$argon2"):
        for traccia in tracce:
            assert segreto not in traccia, segreto
    assert any(e.get("event") == "api.errore_interno" and e.get("errore") for e in log), "solo la classe"
    assert env.stato(az, operatore)[0] == "attivo", "nulla e rimasto a meta"
    # Positivo: tolto il guasto, la stessa creazione riesce.
    assert env.client.post(env.url(az), headers=hd, json=corpo).status_code == 201


def test_b1_i_parametri_sql_sono_nascosti_dal_motore(env: Env) -> None:
    assert db.make_engine(env.dsn).sync_engine.hide_parameters is True


# --- I1: nessun deadlock fra lock di riga e FOR KEY SHARE delle FK ---------------------------------


def servizio(env: Env) -> tuple[Any, account.ServizioAccount]:
    engine = db.make_engine(env.dsn)
    return engine, account.ServizioAccount(engine, RegistroAuditDb(engine))


async def esito(coro: Any) -> str:
    try:
        await coro
    except account.ErroreAccount as exc:
        return exc.__class__.__name__
    return "ok"


def test_i1_patch_e_sospensione_concorrenti_sullo_stesso_bersaglio(env: Env) -> None:
    async def prova(az: Azienda, d1: uuid.UUID, d2: uuid.UUID, bersaglio: uuid.UUID) -> list[str]:
        engine, srv = servizio(env)
        v = env.versione(az, bersaglio)
        s1 = realtime.Sessione(uuid.uuid4().hex, az.id, d1, 1, da_ticket=False)
        s2 = realtime.Sessione(uuid.uuid4().hex, az.id, d2, 1, da_ticket=False)
        try:
            return list(
                await asyncio.wait_for(
                    asyncio.gather(
                        esito(srv.modifica(s1, bersaglio, account.ModificaAccount(display_name="x"), v)),
                        esito(
                            srv.cambia_stato(
                                s2,
                                bersaglio,
                                account.Azione.SOSPENDI,
                                v,
                                account.MotivoStato(reason_code="prova"),
                            )
                        ),
                    ),
                    30,
                )
            )
        finally:
            await engine.dispose()

    for _ in range(5):
        az = env.azienda()
        d1, _ = env.utente(az, D)
        d2, _ = env.utente(az, D)
        bersaglio, _ = env.utente(az, O)
        esiti = asyncio.run(prova(az, d1, d2, bersaglio))
        assert sorted(esiti) == ["VersioneDiversa", "ok"], esiti  # una vince, nessun deadlock


def test_i1_creazione_di_un_direzione_durante_una_sospensione(env: Env) -> None:
    async def prova(az: Azienda, d1: uuid.UUID, d2: uuid.UUID) -> list[str]:
        engine, srv = servizio(env)
        s1 = realtime.Sessione(uuid.uuid4().hex, az.id, d1, 1, da_ticket=False)
        s2 = realtime.Sessione(uuid.uuid4().hex, az.id, d2, 1, da_ticket=False)
        nuovo = account.CreaAccount(
            username=f"nuovo-{uuid.uuid4().hex[:8]}",
            display_name="Nome",
            role_code="direzione",
            site_ids=[az.s1],
        )
        try:
            return list(
                await asyncio.wait_for(
                    asyncio.gather(
                        esito(srv.crea(s1, nuovo)),  # created_by = d1: FOR KEY SHARE sulla riga di d1
                        esito(
                            srv.cambia_stato(
                                s2,
                                d1,
                                account.Azione.SOSPENDI,
                                env.versione(az, d1),
                                account.MotivoStato(reason_code="prova"),
                            )
                        ),
                    ),
                    30,
                )
            )
        finally:
            await engine.dispose()

    for _ in range(5):
        az = env.azienda()
        d1, _ = env.utente(az, D)
        d2, _ = env.utente(az, D)
        esiti = asyncio.run(prova(az, d1, d2))
        assert "ok" in esiti and set(esiti) <= {"ok", "NonAutenticato"}, esiti
        attivi = riga(
            env.owner, az, "SELECT count(*) FROM account WHERE role_code = 'direzione' AND status = 'attivo'"
        )
        assert attivi is not None and attivi[0] >= 1


# --- I3, I4: elenco = account gestibili, filtro per sede dentro l'ambito ---------------------------


def test_i3_filtro_per_sede_fuori_ambito_pagina_vuota(env: Env) -> None:
    az = env.azienda()
    _, ha = env.utente(az, A)  # S1
    env.utente(az, O, [az.s2])
    env.utente(az, O, [az.s1])
    vuoto = env.client.get(env.url(az), headers=ha, params={"site_id": str(az.s2)})
    sconosciuta = env.client.get(env.url(az), headers=ha, params={"site_id": str(uuid.uuid4())})
    assert vuoto.status_code == 200 and vuoto.json()["items"] == [] and vuoto.json()["next_cursor"] is None
    assert vuoto.json()["items"] == sconosciuta.json()["items"], "indistinguibile da una sede senza account"
    dentro = env.client.get(env.url(az), headers=ha, params={"site_id": str(az.s1)}).json()["items"]
    assert len(dentro) == 2, "positivo: la propria sede si filtra"


def test_i4_l_elenco_mostra_solo_gli_account_gestibili(env: Env) -> None:
    az = env.azienda()
    _, ha = env.utente(az, A, [az.s1])
    _, hd = env.utente(az, D, [az.s1, az.s2])
    direttore, _ = env.utente(az, D, [az.s1])
    ordinario, _ = env.utente(az, O, [az.s1])
    multisede, _ = env.utente(az, A, [az.s1, az.s2])
    ruoli_a = {i["id"]: i["role_code"] for i in env.client.get(env.url(az), headers=ha).json()["items"]}
    assert str(direttore) not in ruoli_a and set(ruoli_a.values()) <= {A, O}, "A non vede i D"
    assert str(ordinario) in ruoli_a
    assert str(multisede) in ruoli_a, "parzialmente coperto: visibile..."
    r = env.client.patch(
        env.url(az, multisede), headers={**ha, **env.se(az, multisede)}, json={"display_name": "x"}
    )
    assert r.status_code == 403, "...ma non gestibile"
    ruoli_d = {i["role_code"] for i in env.client.get(env.url(az), headers=hd).json()["items"]}
    assert D in ruoli_d, "positivo: D vede i D"


# --- I5: audit delle negazioni con codice motivo -------------------------------------------------


def test_i5_audit_negato_tenant_diverso_e_bersaglio_fuori_ambito(env: Env) -> None:
    alfa, beta = env.azienda(), env.azienda()
    attore, ha = env.utente(alfa, A)
    lontano, _ = env.utente(alfa, O, [alfa.s2])
    env.audit.eventi.clear()
    assert env.client.get(env.url(beta), headers=ha).status_code == 404
    e = env.audit.eventi[-1]
    assert (e.outcome, e.reason_code, e.target_ref, e.actor_ref) == ("negato", "tenant_diverso", None, attore)
    assert e.action_code == "account.list"
    assert env.client.get(env.url(alfa, lontano), headers=ha).status_code == 404
    e = env.audit.eventi[-1]
    assert (e.outcome, e.reason_code, e.target_ref) == ("negato", "bersaglio_fuori_ambito", lontano)
    assert e.action_code == "account.read"
    # Un id inesistente non produce audit (indistinguibile da un'altra azienda): nessun evento in piu.
    n = len(env.audit.eventi)
    assert env.client.get(env.url(alfa, uuid.uuid4()), headers=ha).status_code == 404
    assert len(env.audit.eventi) == n
    # Codici fissi per le altre negazioni.
    direttore, _ = env.utente(alfa, D)
    r = env.client.post(
        env.url(alfa, direttore, "suspend"),
        headers={**ha, **env.se(alfa, direttore)},
        json={"reason_code": "prova"},
    )
    # Minore m4 (piu restrittivo): un D non e gestibile da A, quindi per lui non esiste (404, non 403).
    assert r.status_code == 404
    assert env.audit.eventi[-1].reason_code == "bersaglio_non_gestibile"
    multi, _ = env.utente(alfa, O, [alfa.s1, alfa.s2])
    env.client.post(
        env.url(alfa, multi, "suspend"), headers={**ha, **env.se(alfa, multi)}, json={"reason_code": "prova"}
    )
    assert env.audit.eventi[-1].reason_code == "ambito_insufficiente"
    env.client.post(env.url(alfa, attore, "reactivate"), headers={**ha, **env.se(alfa, attore)})
    assert env.audit.eventi[-1].reason_code == "auto_escalation"


# --- I6: un O non prende lock -----------------------------------------------------------------


def test_i6_un_operatore_non_prende_lock_sulle_righe_direzione(env: Env) -> None:
    az = env.azienda()
    d1, _ = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    bersaglio, _ = env.utente(az, O)

    async def prova(attore: uuid.UUID, tempo: float) -> str:
        engine, srv = servizio(env)
        sessione = realtime.Sessione(uuid.uuid4().hex, az.id, attore, 1, da_ticket=False)
        try:
            return await asyncio.wait_for(
                esito(
                    srv.cambia_stato(
                        sessione,
                        bersaglio,
                        account.Azione.SOSPENDI,
                        1,
                        account.MotivoStato(reason_code="prova"),
                    )
                ),
                tempo,
            )
        finally:
            await engine.dispose()

    with psycopg.connect(env.owner) as tiene:  # un'altra transazione tiene il lock sulle righe D
        tiene.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        tiene.execute("SELECT id FROM account WHERE role_code = 'direzione' FOR UPDATE")
        assert asyncio.run(prova(operatore, 5)) == "NonConsentito", "l'operatore e respinto senza attendere"
        with pytest.raises(TimeoutError):  # controllo positivo: un D attende il lock
            asyncio.run(prova(d1, 1.5))


# --- M3, M4, M6, M7 ---------------------------------------------------------------------------


def test_m3_contratto_openapi(env: Env) -> None:
    spec = env.client.get("/openapi.json").json()
    patch = spec["paths"]["/api/v1/tenants/{tenant_id}/accounts/{account_id}"]["patch"]
    for operazione in (
        patch,
        spec["paths"]["/api/v1/tenants/{tenant_id}/accounts/{account_id}/suspend"]["post"],
        spec["paths"]["/api/v1/tenants/{tenant_id}/accounts/{account_id}/reactivate"]["post"],
        spec["paths"]["/api/v1/tenants/{tenant_id}/accounts/{account_id}/deactivate"]["post"],
    ):
        if_match = next(p for p in operazione["parameters"] if p["name"] == "if-match")
        assert if_match["required"] is True
        assert "503" in operazione["responses"] and "428" in operazione["responses"]
        assert "ETag" in operazione["responses"]["200"]["headers"]
    crea = spec["paths"]["/api/v1/tenants/{tenant_id}/accounts"]["post"]["responses"]["201"]
    assert set(crea["headers"]) == {"ETag", "Location"}
    assert "role_code" not in spec["components"]["schemas"]["ModificaAccount"]["properties"]
    assert "ETag" not in spec["paths"]["/api/v1/tenants/{tenant_id}/accounts"]["get"]["responses"]["200"].get(
        "headers", {}
    )


def test_m3_role_code_resta_un_403_esplicito_e_i_campi_ignoti_422(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    r = env.client.patch(
        env.url(az, operatore), headers={**hd, **env.se(az, operatore)}, json={"role_code": D}
    )
    assert r.status_code == 403
    r = env.client.patch(env.url(az, operatore), headers={**hd, **env.se(az, operatore)}, json={"ruolo": D})
    assert r.status_code == 422


def test_m4_account_disattivato_non_si_modifica(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    d = env.client.post(
        env.url(az, operatore, "deactivate"),
        headers={**hd, **env.se(az, operatore)},
        json={"reason_code": "prova"},
    )
    assert d.status_code == 200
    p = env.client.patch(
        env.url(az, operatore), headers={**hd, **env.se(az, operatore)}, json={"display_name": "x"}
    )
    assert p.status_code == 409 and p.json()["code"] == "transizione_non_valida"
    assert env.stato(az, operatore)[3] == "Nome sintetico"


@pytest.mark.parametrize("nota", ["riga\nsuccessiva", "tab\tcarattere", "nul\u0000"])
def test_m6_nota_del_motivo_senza_caratteri_di_controllo(env: Env, nota: str) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    r = env.client.post(
        env.url(az, operatore, "suspend"),
        headers={**hd, **env.se(az, operatore)},
        json={"reason_code": "prova", "reason_note": nota},
    )
    assert r.status_code == 422
    ok = env.client.post(
        env.url(az, operatore, "suspend"),
        headers={**hd, **env.se(az, operatore)},
        json={"reason_code": "prova", "reason_note": "nota semplice"},
    )
    assert ok.status_code == 200


def test_m7_la_revoca_dei_websocket_non_fa_fallire_la_risposta(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)

    async def rotta(*_: Any, **__: Any) -> int:
        raise RuntimeError("guasto sintetico")

    monkeypatch.setattr(env.client.app.state.hub, "revoca_account", rotta)  # type: ignore[attr-defined]
    with structlog.testing.capture_logs() as log:
        r = env.client.post(
            env.url(az, operatore, "suspend"),
            headers={**hd, **env.se(az, operatore)},
            json={"reason_code": "prova"},
        )
    assert r.status_code == 200 and env.stato(az, operatore)[0] == "sospeso"
    assert any(
        e.get("event") == "account.revoca_ws_fallita" and e.get("errore") == "RuntimeError" for e in log
    )
    assert "guasto sintetico" not in repr(log)
    assert senza_correlazione(r.json())["account"]["status"] == "sospeso"
