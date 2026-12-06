"""Storico operativo separato dall'audit di sicurezza (W-LIF-008; REQ-LIF-008, CA-LIF-008-01; TV-LIF-008).

Ruolo applicativo reale (non proprietario, RLS forzata), aziende e account sintetici. Ogni prova negativa
ha il suo controllo positivo. CA-LIF-008-01: la revoca di un permesso produce eventi DISTINTI (un evento di
sicurezza e un evento operativo per sede) e gli accessi seguono i ruoli (D e A sulle proprie sedi, O mai).
Il "cambio visita" reale arriva con M06: qui l'evento di una visita e sintetico, scritto dal migrator.
"""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import identita, storico
from tests.account_ambiente import Azienda, Env, riga, righe, senza_correlazione

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
CHIAVE = "operativo.paziente.anagrafica"


@pytest.fixture(autouse=True)
def pulizia(env: Env) -> None:
    env.audit.eventi.clear()


def periodo() -> dict[str, str]:
    adesso = datetime.now(UTC)
    return {
        "from": (adesso - timedelta(hours=1)).isoformat(),
        "to": (adesso + timedelta(hours=1)).isoformat(),
    }


def url_storico(az: Azienda | uuid.UUID) -> str:
    tenant = az.id if isinstance(az, Azienda) else az
    return f"/api/v1/tenants/{tenant}/operational-history"


def storico_di(env: Env, az: Azienda | uuid.UUID, h: dict[str, str], **filtri: Any) -> Any:
    return env.client.get(url_storico(az), headers=h, params={**periodo(), **filtri})


def audit_di(env: Env, az: Azienda, h: dict[str, str], **filtri: Any) -> Any:
    return env.client.get(
        f"/api/v1/tenants/{az.id}/security/audit", headers=h, params={**periodo(), **filtri}
    )


def eccezioni(
    env: Env, az: Azienda, h: dict[str, str], bersaglio: uuid.UUID, voci: list[dict[str, Any]]
) -> Any:
    return env.client.put(
        env.url(az, bersaglio, "permission-exceptions"),
        headers={**h, **env.se(az, bersaglio)},
        json={"exceptions": voci},
    )


def deny_globale(chiave: str = CHIAVE) -> dict[str, Any]:
    return {"permission_key": chiave, "site_id": None, "effect": "deny"}


def semina_visita(
    env: Env, az: Azienda, sede: uuid.UUID, attore: uuid.UUID, n: int = 1, evento: str = "visita.spostata"
) -> list[uuid.UUID]:
    """Evento operativo sintetico di una visita, scritto dal migrator (il cambio visita reale e M06)."""
    ids: list[uuid.UUID] = []
    with psycopg.connect(env.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        for _ in range(n):
            r = c.execute(
                "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, "
                "event_type, before_after_minimal, actor_account_id, correlation_id) "
                "VALUES (%s, %s, 'visita', %s, %s, %s::jsonb, %s, %s) RETURNING id",
                (
                    az.id,
                    sede,
                    uuid.uuid4(),
                    evento,
                    json.dumps({"before": {"slot": "s1"}, "after": {"slot": "s2"}}),
                    attore,
                    uuid.uuid4().hex,
                ),
            ).fetchone()
            assert r is not None
            ids.append(r[0])
    return ids


def conta(env: Env, az: Azienda, tabella: str, where: str = "true", *args: Any) -> int:
    r = riga(env.owner, az, f"SELECT count(*) FROM {tabella} WHERE {where}", *args)  # noqa: S608
    assert r is not None
    return int(r[0])


# ===== CA-LIF-008-01 ===============================================================================


def test_ca_lif_008_01_revoca_permessi_eventi_distinti_e_accessi_conformi_ai_ruoli(env: Env) -> None:
    az, altra = env.azienda(), env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    _, ha1 = env.utente(az, A, [az.s1])
    _, ha2 = env.utente(az, A, [az.s2])
    _, ho = env.utente(az, O, [az.s1])
    bersaglio, _ = env.utente(az, A, [az.s1, az.s2])
    _, hd_altra = env.utente(altra, D, [altra.s1, altra.s2])

    # concessione di un deny (riduce) e poi revoca (sostituzione con l'insieme vuoto)
    assert eccezioni(env, az, hd, bersaglio, [deny_globale()]).status_code == 200
    assert eccezioni(env, az, hd, bersaglio, []).status_code == 200

    # audit di sicurezza: UN evento per fatto; storico: UN evento per sede interessata (due), distinti
    audit_ev = {e["action_code"]: e for e in audit_di(env, az, hd).json()["items"]}
    assert audit_ev["permessi.eccezione.concessa"]["target_ref"] == str(bersaglio)
    assert audit_ev["permessi.eccezione.revocata"]["target_ref"] == str(bersaglio)
    assert conta(env, az, "security_audit_event", "action_code = 'permessi.eccezione.revocata'") == 1
    assert conta(env, az, "operational_history_event", "event_type = 'account.permessi_modificati'") == 4

    r = storico_di(env, az, hd, aggregate_type="account_permessi", aggregate_id=str(bersaglio))
    assert r.status_code == 200, r.text
    voci = r.json()["items"]
    assert len(voci) == 4 and {v["site_id"] for v in voci} == {str(az.s1), str(az.s2)}
    assert {v["event_type"] for v in voci} == {"account.permessi_modificati"}
    esiti = sorted(v["before_after_minimal"]["after"]["esito"] for v in voci)
    assert esiti == ["ampliati", "ampliati", "ridotti", "ridotti"]
    for v in voci:
        assert v["aggregate_id"] == str(bersaglio) and v["actor_account_id"] == str(direttore)
        assert v["before_after_minimal"]["before"] is None
    # Contenuti separati (L7): lo storico non ripete chiave, effetto o codici dell'audit di sicurezza.
    testo_storico = r.text
    assert CHIAVE not in testo_storico and "deny" not in testo_storico
    assert "permessi.eccezione" not in testo_storico
    assert not conta(env, az, "security_audit_event", "action_code ~ '^visita[.]'")

    # D: due sedi; A di s1: solo la sua; A di s2: solo la sua; filtro su una sede non coperta: vuoto
    assert {v["site_id"] for v in storico_di(env, az, hd, limit=100).json()["items"]} == {
        str(az.s1),
        str(az.s2),
    }
    assert {v["site_id"] for v in storico_di(env, az, ha1, limit=100).json()["items"]} == {str(az.s1)}
    assert {v["site_id"] for v in storico_di(env, az, ha2, limit=100).json()["items"]} == {str(az.s2)}
    fuori = storico_di(env, az, ha1, site_id=str(az.s2))
    assert fuori.status_code == 200 and fuori.json()["items"] == []

    # A non legge l'audit di sicurezza (PER-060); O non legge ne lo storico ne l'audit
    for h in (ha1, ha2, ho):
        r = audit_di(env, az, h)
        assert r.status_code == 403 and r.json()["code"] == "non_consentito"
    env.audit.eventi.clear()
    r = storico_di(env, az, ho)
    assert r.status_code == 403 and r.headers["content-type"] == "application/problem+json"
    r_malformata = env.client.get(url_storico(az), headers=ho, params={"from": "ieri", "limit": "0"})
    assert r_malformata.status_code == 403, "il ruolo si controlla prima della validazione (nessun 422)"
    negati = [e for e in env.audit.eventi if e.action_code == "storico.consultazione"]
    assert len(negati) == 2 and all(
        e.outcome == "negato" and e.reason_code == "ruolo_non_consentito" for e in negati
    )
    assert not [e for e in env.audit.eventi if e.outcome == "consentito"], "l'operatore non ha letto nulla"

    # l'altra azienda: nessun evento, 404 uniforme sul percorso (identita di un'altra azienda)
    assert storico_di(env, altra, hd_altra).json()["items"] == []
    r = storico_di(env, altra, hd)
    e = storico_di(env, uuid.uuid4(), hd)
    assert r.status_code == e.status_code == 404
    assert senza_correlazione(r.json()) == senza_correlazione(e.json())
    assert storico_di(env, az, {}).status_code == 401

    # solo codici e id: nessuno username ne nome nelle risposte
    nomi = [x[0] for x in righe(env.owner, az, "SELECT username_normalized FROM account")]
    corpo = storico_di(env, az, hd, limit=100).text
    assert nomi and not any(n in corpo for n in nomi) and "Nome sintetico" not in corpo


def test_evento_di_visita_sintetico_solo_nello_storico_e_per_sede(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    _, ha1 = env.utente(az, A, [az.s1])
    _, ho = env.utente(az, O, [az.s1])
    (v1,) = semina_visita(env, az, az.s1, direttore)
    (v2,) = semina_visita(env, az, az.s2, direttore)

    vista_a = storico_di(env, az, ha1, aggregate_type="visita").json()["items"]
    assert [v["id"] for v in vista_a] == [str(v1)], "A di s1 vede la visita di s1, non quella di s2"
    assert vista_a[0]["before_after_minimal"] == {"before": {"slot": "s1"}, "after": {"slot": "s2"}}
    assert {v["id"] for v in storico_di(env, az, hd, aggregate_type="visita").json()["items"]} == {
        str(v1),
        str(v2),
    }
    assert storico_di(env, az, ho, aggregate_type="visita").status_code == 403
    # l'evento di visita non e nel registro di sicurezza
    assert str(v1) not in audit_di(env, az, hd, limit=100).text
    assert conta(env, az, "security_audit_event", "action_code ~ '^visita[.]'") == 0


def test_deny_sulla_chiave_dello_storico_e_rispettato_per_sede(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    lettore, h_prima = env.utente(az, A, [az.s1, az.s2])
    assert storico_di(env, az, h_prima).status_code == 200  # positivo
    voce = {"permission_key": "operativo.calendario.consultare", "site_id": str(az.s1), "effect": "deny"}
    assert eccezioni(env, az, hd, lettore, [voce]).status_code == 200
    h_dopo = env.intestazioni(az, lettore)  # le sessioni precedenti sono chiuse dalla riduzione
    vuota = storico_di(env, az, h_dopo, site_id=str(az.s1))
    assert vuota.status_code == 200 and vuota.json()["items"] == []
    sedi = {v["site_id"] for v in storico_di(env, az, h_dopo, limit=100).json()["items"]}
    assert str(az.s1) not in sedi
    # deny su tutte le sedi: 403 `permesso_negato`
    assert (
        eccezioni(env, az, hd, lettore, [deny_globale("operativo.calendario.consultare")]).status_code == 200
    )
    h_tutto = env.intestazioni(az, lettore)
    r = storico_di(env, az, h_tutto)
    assert r.status_code == 403 and r.json()["code"] == "non_consentito"


def test_atomicita_se_lo_storico_non_si_scrive_la_modifica_non_si_committa(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    bersaglio, _ = env.utente(az, A, [az.s1])

    async def guasto(*args: Any, **kwargs: Any) -> uuid.UUID:
        raise RuntimeError("scrittura dello storico non riuscita")

    versione = env.versione(az, bersaglio)
    voce = {"permission_key": CHIAVE, "site_id": str(az.s1), "effect": "deny"}
    monkeypatch.setattr(storico, "registra", guasto)
    assert eccezioni(env, az, hd, bersaglio, [voce]).status_code == 500, "nessuna risposta di successo"
    monkeypatch.undo()
    assert env.versione(az, bersaglio) == versione, "la modifica e annullata"
    assert conta(env, az, "permission_exception", "account_id = %s", bersaglio) == 0
    assert conta(env, az, "security_audit_event", "action_code = 'permessi.eccezione.concessa'") == 0
    assert conta(env, az, "operational_history_event") == 0
    assert eccezioni(env, az, hd, bersaglio, [voce]).status_code == 200  # positivo: senza guasto riesce
    assert conta(env, az, "operational_history_event") == 1


def test_deleghe_scrivono_lo_storico_della_sede(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    delegato, _ = env.utente(az, A, [az.s1])
    r = env.client.put(
        env.url(az, delegato, "delegations"),
        headers={**hd, **env.se(az, delegato)},
        json={"delegations": [{"kind": "gdpr", "site_id": str(az.s1)}]},
    )
    assert r.status_code == 200, r.text
    voci = storico_di(env, az, hd, aggregate_id=str(delegato)).json()["items"]
    assert len(voci) == 1 and voci[0]["site_id"] == str(az.s1)
    assert voci[0]["event_type"] == "account.permessi_modificati"
    assert voci[0]["before_after_minimal"] == {"before": None, "after": {"esito": "ampliati"}}
    assert "gdpr" not in storico_di(env, az, hd, aggregate_id=str(delegato)).text, "il tipo resta nell'audit"


def test_eccezione_su_sede_fuori_ambito_negata_senza_storico(env: Env) -> None:
    """Un D della sola sede 1 non tocca un account anche della sede 2 (ambito insufficiente): nessun evento in
    nessuna delle due sedi. Lo storico usa comunque solo le sedi coperte dall'attore (in profondita)."""
    az = env.azienda()
    _, hd1 = env.utente(az, D, [az.s1])
    _, hd = env.utente(az, D, [az.s1, az.s2])
    bersaglio, _ = env.utente(az, A, [az.s1, az.s2])
    assert eccezioni(env, az, hd1, bersaglio, [deny_globale()]).status_code == 403
    assert storico_di(env, az, hd, aggregate_id=str(bersaglio)).json()["items"] == []


# ===== lettura: filtri, paginazione, validazione ===================================================


def test_paginazione_a_chiave_senza_duplicati_e_filtri(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    altro, _ = env.utente(az, D, [az.s1])
    semina_visita(env, az, az.s1, direttore, 5)
    semina_visita(env, az, az.s1, altro, 1)
    visti: list[str] = []
    cursore: str | None = None
    for _ in range(10):
        extra = {"cursor": cursore} if cursore else {}
        r = storico_di(env, az, hd, limit=2, **extra)
        assert r.status_code == 200, r.text
        visti += [v["id"] for v in r.json()["items"]]
        cursore = r.json()["next_cursor"]
        if cursore is None:
            break
    assert len(visti) == 6 and len(set(visti)) == 6
    per_attore = storico_di(env, az, hd, actor_ref=str(altro), limit=100).json()["items"]
    assert len(per_attore) == 1 and per_attore[0]["actor_account_id"] == str(altro)
    assert storico_di(env, az, hd, event_type="visita.annullata").json()["items"] == []  # filtro che esclude
    # la ricerca per attore e una consultazione registrata nell'audit di sicurezza; le altre letture no
    assert (
        conta(
            env,
            az,
            "security_audit_event",
            "action_code = 'storico.consultazione' AND object_code = 'eventi_per_attore'",
        )
        == 1
    )


@pytest.mark.parametrize(
    "filtri",
    [
        {"from": None},
        {"to": None},
        {"from": "ieri"},
        {"to": "2000-01-01T00:00:00Z"},
        {"from": "2020-01-01T00:00:00Z", "to": "2020-03-01T00:00:00Z"},
        {"from": "2026-01-01T00:00:00", "to": "2026-01-02T00:00:00"},
        {"aggregate_type": "altro"},
        {"event_type": "Maiuscole E Spazi"},
        {"cursor": "non-un-cursore"},
        {"limit": "0"},
        {"limit": "101"},
        {"site_id": "non-un-uuid"},
    ],
)
def test_parametri_non_validi_422_per_la_direzione(env: Env, filtri: dict[str, Any]) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1])
    assert storico_di(env, az, hd).status_code == 200  # positivo
    parametri = {**periodo(), **filtri}
    r = env.client.get(
        url_storico(az), headers=hd, params={k: v for k, v in parametri.items() if v is not None}
    )
    assert r.status_code == 422, r.text


def test_sede_tolta_revoca_le_deleghe_e_scrive_lo_storico(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    delegato, _ = env.utente(az, A, [az.s1, az.s2])
    r = env.client.put(
        env.url(az, delegato, "delegations"),
        headers={**hd, **env.se(az, delegato)},
        json={"delegations": [{"kind": "gdpr", "site_id": str(az.s2)}]},
    )
    assert r.status_code == 200, r.text
    r = env.client.patch(
        env.url(az, delegato), headers={**hd, **env.se(az, delegato)}, json={"site_ids": [str(az.s1)]}
    )
    assert r.status_code == 200, r.text
    voci = storico_di(env, az, hd, aggregate_id=str(delegato)).json()["items"]
    esiti = sorted((v["before_after_minimal"]["after"]["esito"], v["reason_code"]) for v in voci)
    assert esiti == [("ampliati", None), ("ridotti", "sede_rimossa")]
    assert {v["site_id"] for v in voci} == {str(az.s2)}
