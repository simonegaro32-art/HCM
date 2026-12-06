"""Audit di ogni negazione sulle rotte degli account (W-SEC-001, minori m3 e m4).

Ogni negazione (401 attore non attivo o con revisione diversa, 404, 409, 412) produce un evento `negato` con
un codice motivo fisso, `tenant_ref` dall'identita e nessun dato personale. Le negazioni sono registrate fuori
dalla transazione annullata. Ruolo applicativo reale, aziende e account sintetici.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import text

from hcm_backend import account, identita
from tests.account_ambiente import Env, inserisci, riga, senza_correlazione

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741


@pytest.fixture(autouse=True)
def pulizia(env: Env) -> None:
    env.audit.eventi.clear()


def ultimo(env: Env) -> Any:
    assert env.audit.eventi, "nessun evento di audit"
    return env.audit.eventi[-1]


def test_m3_401_attore_non_attivo_o_con_revisione_diversa_audit_non_verificato(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    sospeso, hs = env.utente(az, O)
    assert env.client.get(env.url(az), headers=hs).status_code == 403, "positivo: ticket valido (ruolo O)"
    env.audit.eventi.clear()
    r = env.client.post(
        env.url(az, sospeso, "suspend"), headers={**hd, **env.se(az, sospeso)}, json={"reason_code": "prova"}
    )
    assert r.status_code == 200
    env.audit.eventi.clear()
    assert env.client.get(env.url(az), headers=hs).status_code == 401  # account sospeso
    e = ultimo(env)
    assert (e.outcome, e.reason_code, e.actor_ref, e.tenant_ref) == (
        "negato",
        "sessione_non_valida",
        sospeso,
        az.id,
    )
    assert e.attore_verificato is False and e.action_code == "account.list"
    # Revisione diversa: l'account e di nuovo attivo ma il vecchio ticket non vale piu.
    r = env.client.post(env.url(az, sospeso, "reactivate"), headers={**hd, **env.se(az, sospeso)})
    assert r.status_code == 200
    env.audit.eventi.clear()
    assert env.client.get(env.url(az, uuid.uuid4()), headers=hs).status_code == 401
    e = ultimo(env)
    assert (e.reason_code, e.attore_verificato, e.action_code) == (
        "sessione_non_valida",
        False,
        "account.read",
    )
    # Gli eventi verificati hanno attore_verificato True.
    env.audit.eventi.clear()
    assert env.client.get(env.url(az), headers=hd).status_code == 200
    assert ultimo(env).attore_verificato is True


def test_m3_412_409_e_transizioni_non_ammesse_hanno_il_loro_motivo(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    # 412: versione diversa.
    r = env.client.patch(
        env.url(az, operatore), headers={**hd, "If-Match": '"99"'}, json={"display_name": "Nuovo"}
    )
    assert r.status_code == 412
    e = ultimo(env)
    assert (e.outcome, e.reason_code, e.target_ref, e.action_code) == (
        "negato",
        "versione_diversa",
        operatore,
        "account.update",
    )
    r = env.client.post(
        env.url(az, operatore, "suspend"), headers={**hd, "If-Match": '"99"'}, json={"reason_code": "prova"}
    )
    assert r.status_code == 412 and ultimo(env).reason_code == "versione_diversa"
    assert ultimo(env).action_code == "account.suspend"
    # 409: auto-sospensione.
    r = env.client.post(
        env.url(az, direttore, "suspend"),
        headers={**hd, **env.se(az, direttore)},
        json={"reason_code": "prova"},
    )
    assert r.status_code == 409 and ultimo(env).reason_code == "auto_riduzione"
    assert ultimo(env).target_ref == direttore
    # 409: disattivato e terminale (modifica e riattivazione).
    r = env.client.post(
        env.url(az, operatore, "deactivate"),
        headers={**hd, **env.se(az, operatore)},
        json={"reason_code": "prova"},
    )
    assert r.status_code == 200
    env.audit.eventi.clear()
    r = env.client.patch(
        env.url(az, operatore), headers={**hd, **env.se(az, operatore)}, json={"display_name": "Dopo"}
    )
    assert r.status_code == 409 and ultimo(env).reason_code == "transizione_non_valida"
    r = env.client.post(env.url(az, operatore, "reactivate"), headers={**hd, **env.se(az, operatore)})
    assert r.status_code == 409 and ultimo(env).reason_code == "transizione_non_valida"
    assert env.stato(az, operatore)[0] == "disattivato", "nessun effetto"


def test_m3_username_duplicato_409_audit_senza_rifletterlo(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    corpo = {"username": "duplicato.sintetico", "display_name": "N", "role_code": O, "site_ids": [str(az.s1)]}
    assert env.client.post(env.url(az), headers=hd, json=corpo).status_code == 201
    env.audit.eventi.clear()
    r = env.client.post(env.url(az), headers=hd, json=corpo)
    assert r.status_code == 409
    e = ultimo(env)
    assert (e.outcome, e.reason_code, e.action_code) == ("negato", "username_duplicato", "account.create")
    assert "duplicato.sintetico" not in repr(env.audit.eventi) and "duplicato.sintetico" not in r.text


def test_m3_ultimo_direzione_audit(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    """L'ultimo D e raggiungibile solo in gara (un attore D attivo e sempre nell'elenco): si simula
    restringendo il blocco ai soli D il cui username inizia per `bersaglio`."""
    az = env.azienda()
    _, hd = env.utente(az, D)
    bersaglio = inserisci(env.owner, az, D, [az.s1], username=f"bersaglio-{uuid.uuid4().hex[:8]}")
    monkeypatch.setattr(
        account,
        "_BLOCCA_DIREZIONI",
        text(
            "SELECT id FROM account WHERE tenant_id = :t AND role_code = 'direzione' AND status = 'attivo' "
            "AND username_normalized LIKE 'bersaglio-%' ORDER BY id FOR NO KEY UPDATE"
        ),
    )
    r = env.client.post(
        env.url(az, bersaglio, "suspend"),
        headers={**hd, **env.se(az, bersaglio)},
        json={"reason_code": "prova"},
    )
    assert r.status_code == 409
    assert ultimo(env).reason_code == "ultimo_direzione" and ultimo(env).target_ref == bersaglio
    assert riga(env.owner, az, "SELECT status FROM account WHERE id = %s", bersaglio) == ("attivo",)


def test_m3_la_negazione_si_registra_dopo_l_annullamento_della_transazione(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """L'evento esce quando la transazione e gia chiusa (rollback): un sink su DB non lo perderebbe."""
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    pool = env.client.app.state.engine.sync_engine.pool  # type: ignore[attr-defined]
    in_uso: list[int] = []
    originale = env.audit.registra

    async def spia(evento: Any, conn: Any = None) -> None:
        in_uso.append(pool.checkedout())
        assert conn is None, "la negazione non usa la transazione annullata"
        await originale(evento, conn)

    monkeypatch.setattr(env.audit, "registra", spia)
    r = env.client.patch(
        env.url(az, operatore), headers={**hd, "If-Match": '"99"'}, json={"display_name": "x"}
    )
    assert r.status_code == 412
    assert in_uso == [0], "l'evento negato e registrato con la connessione gia restituita (rollback fatto)"
    # W-SEC-009: e sul database davvero, scritto da una transazione nuova dopo il rollback
    assert riga(
        env.owner,
        az,
        "SELECT outcome, reason_code FROM security_audit_event WHERE action_code = 'account.update'",
    ) == ("negato", "versione_diversa")


def _richiesta(env: Env, az: Any, operazione: str, bersaglio: uuid.UUID, h: dict[str, str]) -> Any:
    se = {**h, "If-Match": '"1"'}  # la versione e irrilevante: l'esito arriva prima del confronto (404)
    corpo = {"reason_code": "prova"}
    return {
        "read": lambda: env.client.get(env.url(az, bersaglio), headers=se),
        "update": lambda: env.client.patch(env.url(az, bersaglio), headers=se, json={"display_name": "x"}),
        "suspend": lambda: env.client.post(env.url(az, bersaglio, "suspend"), headers=se, json=corpo),
        "deactivate": lambda: env.client.post(env.url(az, bersaglio, "deactivate"), headers=se, json=corpo),
        "reactivate": lambda: env.client.post(env.url(az, bersaglio, "reactivate"), headers=se),
    }[operazione]()


@pytest.mark.parametrize("operazione", ["read", "update", "suspend", "deactivate", "reactivate"])
def test_m4_bersaglio_non_gestibile_404_uniforme_per_lettura_e_mutazioni(env: Env, operazione: str) -> None:
    az = env.azienda()
    _, ha = env.utente(az, A)
    direttore, _ = env.utente(az, D)
    sul_direttore = _richiesta(env, az, operazione, direttore, ha)
    ignoto = _richiesta(env, az, operazione, uuid.uuid4(), ha)
    assert (sul_direttore.status_code, ignoto.status_code) == (404, 404)
    assert senza_correlazione(sul_direttore.json()) == senza_correlazione(ignoto.json())
    negato = [e for e in env.audit.eventi if e.reason_code == "bersaglio_non_gestibile"]
    assert len(negato) == 1 and negato[0].target_ref == direttore
    assert env.stato(az, direttore)[0] == "attivo"
