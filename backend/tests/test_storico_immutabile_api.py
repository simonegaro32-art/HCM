"""Immutabilita operativa e rettifica dello storico (W-HIS-001; REQ-HIS-001, CA-HIS-001-01; BR-HIS-001).

Ruolo applicativo reale (non proprietario, RLS forzata), aziende e account sintetici. CA-HIS-001-01: il
tentativo di modificare direttamente lo storico e negato; la rettifica consentita produce un NUOVO evento e
lascia l'originale identico. Ogni prova negativa ha il suo controllo positivo. Gli eventi di una visita sono
sintetici (la visita reale arriva con M06), scritti dal migrator.
"""

from __future__ import annotations

import json
import uuid
from typing import Any

import psycopg
import pytest

from hcm_backend import identita
from tests.account_ambiente import Azienda, Env, riga, righe, senza_correlazione
from tests.test_storico_api import (
    audit_di,
    conta,
    eccezioni,
    storico_di,
    url_storico,
)
from tests.test_storico_api import (
    semina_visita as _semina,
)

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
CH = "operativo.visita.rettificare"
MOTIVO = "errore_di_registrazione"
RETTIFICABILE = "visita.orari_effettivi"  # PER-027: elenco chiuso (storico.EVENTI_RETTIFICABILI)
CORPO: dict[str, Any] = {"reason_code": MOTIVO, "before": {"slot": "s2"}, "after": {"slot": "s1"}}


def semina_visita(
    env: Env, az: Azienda, sede: uuid.UUID, attore: uuid.UUID, n: int = 1, evento: str = RETTIFICABILE
) -> list[uuid.UUID]:
    return _semina(env, az, sede, attore, n, evento)


@pytest.fixture(autouse=True)
def pulizia(env: Env) -> None:
    env.audit.eventi.clear()


def url_rettifica(az: Azienda | uuid.UUID, evento: uuid.UUID) -> str:
    return f"{url_storico(az)}/{evento}/corrections"


def rettifica(
    env: Env, az: Azienda | uuid.UUID, h: dict[str, str], evento: uuid.UUID, corpo: Any = None
) -> Any:
    return env.client.post(url_rettifica(az, evento), headers=h, json=CORPO if corpo is None else corpo)


def stato_evento(env: Env, az: Azienda, evento: uuid.UUID) -> tuple[Any, ...]:
    r = riga(
        env.owner,
        az,
        "SELECT id, occurred_at, site_id, aggregate_type, aggregate_id, event_type, before_after_minimal, "
        "reason_code, actor_account_id, correlation_id, corrects_event_id "
        "FROM operational_history_event WHERE id = %s",
        evento,
    )
    assert r is not None
    return r


def test_ca_his_001_01_rettifica_consentita_nuovo_evento_originale_intatto(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    (originale,) = semina_visita(env, az, az.s1, direttore)
    prima = stato_evento(env, az, originale)

    r = rettifica(env, az, hd, originale)
    assert r.status_code == 201, r.text
    nuovo = r.json()
    assert nuovo["id"] != str(originale) and nuovo["corrects_event_id"] == str(originale)
    assert nuovo["event_type"] == "rettifica" and nuovo["reason_code"] == MOTIVO
    assert nuovo["site_id"] == str(az.s1) and nuovo["aggregate_type"] == "visita"
    assert nuovo["aggregate_id"] == str(prima[4]) and nuovo["actor_account_id"] == str(direttore)
    assert nuovo["before_after_minimal"] == {"before": {"slot": "s2"}, "after": {"slot": "s1"}}

    # l'originale e identico, campo per campo; le righe sono due, nessuna nascosta o sostituita
    assert stato_evento(env, az, originale) == prima
    assert conta(env, az, "operational_history_event", "aggregate_id = %s", prima[4]) == 2
    voci = storico_di(env, az, hd, aggregate_id=str(prima[4])).json()["items"]
    assert {v["id"]: v["corrects_event_id"] for v in voci} == {
        str(originale): None,
        nuovo["id"]: str(originale),
    }

    # audit di sicurezza: la rettifica e registrata con esito consentito sulla sede dell'evento
    eventi = [e for e in env.audit.eventi if e.action_code == "storico.rettifica"]
    assert len(eventi) == 1 and eventi[0].outcome == "consentito"
    assert str(eventi[0].target_ref) == nuovo["id"] and eventi[0].scope_site_id == az.s1


def test_ca_his_001_01_modifica_diretta_negata_runtime_proprietario_e_api(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1])
    (ev,) = semina_visita(env, az, az.s1, direttore)
    prima = stato_evento(env, az, ev)
    istruzioni = (
        "UPDATE operational_history_event SET event_type = 'visita.altro'",
        "UPDATE operational_history_event SET before_after_minimal = '{}'",
        "DELETE FROM operational_history_event",
        "TRUNCATE operational_history_event",
    )
    for sql in istruzioni:  # runtime: nessun privilegio
        with psycopg.connect(env.dsn) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute(sql)
    for sql in istruzioni:  # proprietario: bloccato dai trigger
        with psycopg.connect(env.owner) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute(sql)
    assert stato_evento(env, az, ev) == prima

    # API: nessuna rotta modifica o cancella un evento (e la lettura, positiva, funziona)
    assert storico_di(env, az, hd).status_code == 200
    for metodo in ("put", "patch", "delete"):
        for percorso in (f"{url_storico(az)}/{ev}", url_rettifica(az, ev)):
            r = getattr(env.client, metodo)(percorso, headers=hd)
            assert r.status_code in (404, 405), (metodo, percorso)
    assert stato_evento(env, az, ev) == prima


def test_rettifica_negata_a_operatore_e_ad_amministrativo_senza_la_chiave(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    amministrativo, ha = env.utente(az, A, [az.s1])
    _, ho = env.utente(az, O, [az.s1])
    (ev,) = semina_visita(env, az, az.s1, direttore)

    for corpo in (None, {"reason_code": "Testo Libero"}):  # il ruolo si controlla prima del corpo
        r = rettifica(env, az, ho, ev, corpo)
        assert r.status_code == 403 and r.json()["code"] == "non_consentito"
    negati = [e for e in env.audit.eventi if e.action_code == "storico.rettifica"]
    assert len(negati) == 2 and all(e.reason_code == "ruolo_non_consentito" for e in negati)
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 0

    # positivo: A sulla sede dell'evento con la chiave puo rettificare
    ok = rettifica(env, az, ha, ev)
    assert ok.status_code == 201, ok.text

    # A con deny sulla chiave: negato (404 uniforme come sede non consentita, H4), nessun nuovo evento
    (altro,) = semina_visita(env, az, az.s1, direttore)
    deny = {"permission_key": CH, "site_id": None, "effect": "deny"}
    assert eccezioni(env, az, hd, amministrativo, [deny]).status_code == 200
    ha2 = env.intestazioni(az, amministrativo)
    r = rettifica(env, az, ha2, altro)
    assert r.status_code == 404
    assert conta(env, az, "operational_history_event", "corrects_event_id = %s", altro) == 0


def test_rettifica_fuori_sede_o_con_deny_per_sede_404_uniforme(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    amministrativo, ha1 = env.utente(az, A, [az.s1])
    (su_s2,) = semina_visita(env, az, az.s2, direttore)
    (su_s1,) = semina_visita(env, az, az.s1, direttore)
    inesistente = uuid.uuid4()

    fuori = rettifica(env, az, ha1, su_s2)
    assente = rettifica(env, az, ha1, inesistente)
    assert fuori.status_code == assente.status_code == 404
    assert senza_correlazione(fuori.json()) == senza_correlazione(assente.json())
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 0
    motivi = {e.reason_code for e in env.audit.eventi if e.action_code == "storico.rettifica"}
    assert motivi == {"sede_non_consentita", "evento_non_trovato"}

    deny = {"permission_key": CH, "site_id": str(az.s1), "effect": "deny"}
    assert eccezioni(env, az, hd, amministrativo, [deny]).status_code == 200
    ha_deny = env.intestazioni(az, amministrativo)
    assert rettifica(env, az, ha_deny, su_s1).status_code == 404
    assert rettifica(env, az, hd, su_s1).status_code == 201  # positivo: D copre la sede


def test_rettifica_di_altra_azienda_negata_senza_rivelare_nulla(env: Env) -> None:
    az, altra = env.azienda(), env.azienda()
    direttore, hd = env.utente(az, D, [az.s1])
    _, hd_altra = env.utente(altra, D, [altra.s1])
    (ev,) = semina_visita(env, az, az.s1, direttore)

    r = rettifica(env, az, hd_altra, ev)  # percorso dell'azienda sbagliata
    inesistente = rettifica(env, uuid.uuid4(), hd_altra, ev)
    assert r.status_code == inesistente.status_code == 404
    assert senza_correlazione(r.json()) == senza_correlazione(inesistente.json())
    r2 = rettifica(env, altra, hd_altra, ev)  # percorso giusto, evento di un'altra azienda
    assert r2.status_code == 404
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 0
    assert conta(env, altra, "operational_history_event") == 0
    assert rettifica(env, az, hd, ev).status_code == 201  # positivo


def test_eventi_di_sistema_rettifica_di_rettifica_e_doppio_invio_409(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    bersaglio, _ = env.utente(az, A, [az.s1])
    voce = {"permission_key": "operativo.paziente.anagrafica", "site_id": str(az.s1), "effect": "deny"}
    assert eccezioni(env, az, hd, bersaglio, [voce]).status_code == 200
    (permessi_ev,) = [
        r[0]
        for r in righe(
            env.owner, az, "SELECT id FROM operational_history_event WHERE aggregate_type <> 'visita'"
        )
    ]
    r = rettifica(env, az, hd, permessi_ev)
    assert r.status_code == 409  # fatto di sistema: non si rettifica

    (ev,) = semina_visita(env, az, az.s1, direttore)
    prima = rettifica(env, az, hd, ev)
    assert prima.status_code == 201
    doppio = rettifica(env, az, hd, ev)  # una sola rettifica per evento
    assert doppio.status_code == 409
    sulla_rettifica = rettifica(
        env, az, hd, uuid.UUID(prima.json()["id"])
    )  # mai una rettifica di una rettifica
    assert sulla_rettifica.status_code == 409
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 1
    assert conta(env, az, "operational_history_event", "aggregate_type <> 'visita'") == 1


@pytest.mark.parametrize(
    "corpo",
    [
        {"before": {"slot": "s2"}},  # senza motivo
        {"reason_code": "Testo libero con spazi"},  # motivo non e un codice; nessuno stato
        {"reason_code": MOTIVO},  # nessuno fra before e after
        {"reason_code": MOTIVO, "after": {"nome": "Mario Rossi"}},  # testo libero nel valore
        {"reason_code": MOTIVO, "after": {"slot": {"annidato": "x"}}},  # non piatto
        {"reason_code": MOTIVO, "after": {"nome": "s1"}},  # chiave non presente nell'originale
        {"reason_code": MOTIVO, "before": {"slot": "s1", "extra": "s2"}},  # una chiave in piu
        {
            "reason_code": MOTIVO,
            "after": {"slot": "s1"},
            "tenant_id": str(uuid.uuid4()),
        },  # campo extra: ignorato
    ],
)
def test_corpo_della_rettifica_validato_nessun_evento_se_non_valido(env: Env, corpo: dict[str, Any]) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1])
    (ev,) = semina_visita(env, az, az.s1, direttore)
    r = rettifica(env, az, hd, ev, corpo)
    if "tenant_id" in corpo:  # l'azienda non si legge mai dal corpo: l'evento nasce nell'azienda dell'attore
        assert r.status_code == 201
        assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 1
        return
    assert r.status_code == 422
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 0


def test_la_lettura_mostra_la_rettifica_senza_nascondere_l_originale(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1])
    (ev,) = semina_visita(env, az, az.s1, direttore)
    assert [
        v["corrects_event_id"] for v in storico_di(env, az, hd, aggregate_type="visita").json()["items"]
    ] == [None]
    assert rettifica(env, az, hd, ev).status_code == 201
    voci = storico_di(env, az, hd, aggregate_type="visita", limit=100).json()["items"]
    assert len(voci) == 2 and {v["corrects_event_id"] for v in voci} == {None, str(ev)}
    assert storico_di(env, az, hd, event_type="rettifica").json()["items"][0]["corrects_event_id"] == str(ev)
    assert audit_di(env, az, hd).status_code == 200  # l'audit di sicurezza e separato e resta leggibile


def test_evento_di_visita_di_altro_tipo_non_si_rettifica_409(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1])
    (spostata,) = semina_visita(env, az, az.s1, direttore, evento="visita.spostata")
    r = rettifica(env, az, hd, spostata)
    assert r.status_code == 409
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 0
    for tipo in ("visita.orari_effettivi", "visita.completata"):  # positivi
        (ok,) = semina_visita(env, az, az.s1, direttore, evento=tipo)
        assert rettifica(env, az, hd, ok).status_code == 201
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 2


def test_chiavi_della_rettifica_solo_quelle_dell_originale(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1])
    (ev,) = semina_visita(env, az, az.s1, direttore)
    r = rettifica(env, az, hd, ev, {"reason_code": MOTIVO, "after": {"nome": "s1"}})
    assert r.status_code == 422
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 0
    ok = rettifica(env, az, hd, ev, {"reason_code": MOTIVO, "after": {"slot": "s3"}})  # positivo
    assert ok.status_code == 201


def test_json_malformato_riceve_422_prima_del_controllo_di_ruolo(env: Env) -> None:
    """Limite noto (come W-SEC-009): il parsing del JSON precede la dipendenza di ruolo."""
    az = env.azienda()
    direttore, _ = env.utente(az, D, [az.s1])
    _, ho = env.utente(az, O, [az.s1])
    (ev,) = semina_visita(env, az, az.s1, direttore)
    r = env.client.post(
        url_rettifica(az, ev), headers={**ho, "content-type": "application/json"}, content="{non json"
    )
    assert r.status_code == 422
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 0


def test_rettifica_vuota_rifiutata_non_occupa_l_unica_rettifica(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1])
    (ev,) = semina_visita(env, az, az.s1, direttore)
    for corpo in ({"reason_code": MOTIVO, "before": {}}, {"reason_code": MOTIVO, "before": {}, "after": {}}):
        assert rettifica(env, az, hd, ev, corpo).status_code == 422
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 0
    assert rettifica(env, az, hd, ev).status_code == 201, "la rettifica vera resta possibile"


def test_rettifica_troppo_grande_422_e_mai_500(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1])
    chiavi = ("inizio", "fine", "slot", "esito")
    with psycopg.connect(env.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        riga_ev = c.execute(
            "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, "
            "event_type, before_after_minimal, actor_account_id, correlation_id) "
            "VALUES (%s, %s, 'visita', %s, %s, %s::jsonb, %s, %s) RETURNING id",
            (
                az.id,
                az.s1,
                uuid.uuid4(),
                RETTIFICABILE,
                json.dumps({"before": dict.fromkeys(chiavi, "x"), "after": None}),
                direttore,
                uuid.uuid4().hex,
            ),
        ).fetchone()
    assert riga_ev is not None
    ev = riga_ev[0]
    lungo = "v" * 100
    corpo = {
        "reason_code": MOTIVO,
        "before": dict.fromkeys(chiavi, lungo),
        "after": dict.fromkeys(chiavi, lungo),
    }
    r = rettifica(env, az, hd, ev, corpo)
    assert r.status_code == 422, r.text
    assert any(e.reason_code == "troppo_grande" and e.target_ref == ev for e in env.audit.eventi)
    assert conta(env, az, "operational_history_event", "event_type = 'rettifica'") == 0
