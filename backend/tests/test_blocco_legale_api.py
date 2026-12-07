"""Blocco legale di conservazione, rotte della Direzione (W-HIS-003; REQ-HIS-003, CA-HIS-003-01; DEC-49).

Ruolo applicativo reale (non proprietario, RLS forzata) per le rotte; il job di conservazione con il ruolo
`hcm_retention`. Regole di conservazione FINTE (TBD-13), aziende e account sintetici. Ogni prova negativa ha
il suo controllo positivo. Copre: il criterio CA-HIS-003-01 end to end (la scadenza avvia il trattamento, il
blocco impedisce la cancellazione, il blocco rilasciato non blocca piu), la matrice dei ruoli (A anche con
delega GDPR e O: 403), il mandato parziale, l'isolamento fra aziende, la validazione del corpo, il
rilascio una volta sola, l'audit senza dati personali e i privilegi del database.
"""

from __future__ import annotations

import re
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from sqlalchemy import Engine, create_engine

from hcm_backend import blocco_legale, conservazione, identita, permessi
from hcm_backend.db import sync_url
from tests import conservazione_ambiente as amb
from tests.account_ambiente import Azienda, Env, righe
from tests.conservazione_ambiente import RECENTE, SCADUTO
from tests.test_migrazione_0017 import come

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
STORICO = "operational_history_event"
CREA, RILASCIA, ELENCA = blocco_legale.A_CREA, blocco_legale.A_RILASCIA, blocco_legale.A_ELENCO


@pytest.fixture(scope="module", autouse=True)
def _pulizia_finale(env: Env) -> Iterator[None]:
    yield
    amb.svuota_conservazione_di_prova(env.owner)  # il downgrade di 0021 rifiuta regole e blocchi (prova)


@pytest.fixture(autouse=True)
def _vuota(env: Env) -> None:
    env.audit.eventi.clear()


@pytest.fixture(scope="module")
def motore(env: Env, retention_dsn: str) -> Iterator[Engine]:
    engine = create_engine(sync_url(retention_dsn), hide_parameters=True)
    yield engine
    engine.dispose()


def url(az: Azienda | uuid.UUID, *parti: Any) -> str:
    tenant = az.id if isinstance(az, Azienda) else az
    return "/".join([f"/api/v1/tenants/{tenant}/retention/legal-holds", *map(str, parti)]).rstrip("/")


def corpo(
    rif: uuid.UUID, categoria: str = "storico_operativo", motivo: str = "contenzioso"
) -> dict[str, str]:
    return {"category": categoria, "aggregate_ref": str(rif), "reason_code": motivo}


def metti(env: Env, az: Azienda, h: dict[str, str], rif: uuid.UUID, **k: str) -> dict[str, Any]:
    r = env.client.post(url(az), headers=h, json=corpo(rif, **k))
    assert r.status_code == 201, r.text
    out: dict[str, Any] = r.json()
    return out


def codici(env: Env) -> list[tuple[str, str]]:
    return [(e.action_code, e.outcome) for e in env.audit.eventi]


def conta(env: Env, az: Azienda) -> int:
    return int(righe(env.owner, az, "SELECT count(*) FROM legal_hold")[0][0])


def delega_gdpr(env: Env, az: Azienda, a: uuid.UUID, d: uuid.UUID) -> None:
    with come(env.owner, az.id) as c:
        c.execute(
            "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by) "
            "VALUES (%s, %s, 'gdpr', %s, %s)",
            (az.id, a, az.s1, d),
        )


# --- Percorso completo e criterio CA-HIS-003-01 -------------------------------------------------------


def test_crea_elenca_e_rilascia_con_audit_di_soli_codici(env: Env) -> None:
    az = env.azienda()
    d, h = env.utente(az, D, [az.s1, az.s2])
    rif = uuid.uuid4()
    nuovo = metti(env, az, h, rif)
    assert nuovo["state"] == "attivo" and nuovo["authorized_by"] == str(d)
    assert (nuovo["category"], nuovo["aggregate_ref"], nuovo["reason_code"]) == (
        "storico_operativo",
        str(rif),
        "contenzioso",
    )
    assert nuovo["lifted_at"] is None and nuovo["lifted_by"] is None
    elenco = env.client.get(url(az), headers=h)
    assert elenco.status_code == 200 and [x["id"] for x in elenco.json()["items"]] == [nuovo["id"]]
    assert env.client.get(url(az), headers=h, params={"state": "rilasciato"}).json()["items"] == []
    r = env.client.post(url(az, nuovo["id"], "release"), headers=h)
    assert r.status_code == 200, r.text
    assert r.json()["state"] == "rilasciato" and r.json()["lifted_by"] == str(d)
    assert [x["state"] for x in env.client.get(url(az), headers=h).json()["items"]] == ["rilasciato"]
    assert env.client.get(url(az), headers=h, params={"state": "attivo"}).json()["items"] == []
    consultazioni = [c for c in codici(env) if c == (ELENCA, "consentito")]
    assert len(consultazioni) == 4  # ogni elenco riuscito e registrato (L5); qui si guardano le scritture
    assert [c for c in codici(env) if c != (ELENCA, "consentito")] == [
        (CREA, "consentito"),
        (RILASCIA, "consentito"),
    ]
    # audit: solo codici e UUID, mai il riferimento ne dati personali
    for e in (e for e in env.audit.eventi if e.action_code != ELENCA):
        assert e.actor_ref == d and e.target_ref == uuid.UUID(nuovo["id"]) and e.target_type == "legal_hold"
        assert re.fullmatch(r"storico_operativo:contenzioso", e.object_code)
        assert str(rif) not in repr(e)
    nel_db = righe(
        env.owner,
        az,
        "SELECT action_code, object_code, target_ref FROM security_audit_event WHERE action_code LIKE %s",
        "conservazione.blocco_legale.%",
    )
    assert sorted(r[0] for r in nel_db if r[0] != ELENCA) == [CREA, RILASCIA]
    assert sum(1 for r in nel_db if r[0] == ELENCA) == 4  # consultazioni: solo codice, nessun bersaglio
    assert all(
        r[1] == "storico_operativo:contenzioso" and r[2] == uuid.UUID(nuovo["id"])
        for r in nel_db
        if r[0] != ELENCA
    )
    assert all(r[1] == "elenco" and r[2] is None for r in nel_db if r[0] == ELENCA)


def test_ca_his_003_01_il_blocco_impedisce_la_cancellazione_e_il_rilascio_la_riabilita(
    env: Env, motore: Engine
) -> None:
    az = env.azienda()
    d, h = env.utente(az, D, [az.s1, az.s2])
    amb.regola(env.owner, az.id, "storico_operativo", "cancella")  # regola FINTA: 30 giorni
    bloccato, libero = uuid.uuid4(), uuid.uuid4()
    e_bloccato = amb.storico(env.owner, az.id, az.s1, d, SCADUTO, aggregato=bloccato)
    e_libero = amb.storico(env.owner, az.id, az.s1, d, SCADUTO, aggregato=libero)
    e_recente = amb.storico(env.owner, az.id, az.s1, d, RECENTE, aggregato=uuid.uuid4())
    hold = metti(env, az, h, bloccato)
    # la scadenza avvia il trattamento, il blocco impedisce la cancellazione non consentita
    conservazione.applica(motore, az.id)
    assert amb.esistono(env.dsn, az.id, STORICO, [e_bloccato, e_libero, e_recente]) == {e_bloccato, e_recente}
    # rilasciato: non blocca piu, la cancellazione prosegue
    assert env.client.post(url(az, hold["id"], "release"), headers=h).status_code == 200
    conservazione.applica(motore, az.id)
    assert amb.esistono(env.dsn, az.id, STORICO, [e_bloccato, e_libero, e_recente]) == {e_recente}
    # il blocco rilasciato resta come storia e se ne puo imporre uno nuovo sullo stesso riferimento
    assert conta(env, az) == 1
    assert env.client.post(url(az), headers=h, json=corpo(bloccato)).status_code == 201


def test_il_blocco_vale_anche_per_un_account_nel_registro_di_sicurezza(env: Env, motore: Engine) -> None:
    az = env.azienda()
    _, h = env.utente(az, D, [az.s1, az.s2])
    soggetto = uuid.uuid4()
    amb.regola(env.owner, az.id, "audit_sicurezza", "cancella")
    e_bloccato = amb.audit(env.owner, az.id, SCADUTO, bersaglio=soggetto)
    e_libero = amb.audit(env.owner, az.id, SCADUTO, bersaglio=uuid.uuid4())
    metti(env, az, h, soggetto, categoria="audit_sicurezza", motivo="richiesta_autorita")
    conservazione.applica(motore, az.id)
    assert amb.esistono(env.dsn, az.id, "security_audit_event", [e_bloccato, e_libero]) == {e_bloccato}


# --- Ruoli: A (anche con delega GDPR) e O mai ---------------------------------------------------------


@pytest.mark.parametrize(("ruolo", "con_delega"), [(A, False), (A, True), (O, False)])
def test_a_e_o_ricevono_403_su_ogni_rotta_e_non_cambia_nulla(env: Env, ruolo: str, con_delega: bool) -> None:
    az = env.azienda()
    d, hd = env.utente(az, D, [az.s1, az.s2])
    esistente = metti(env, az, hd, uuid.uuid4())
    x, h = env.utente(az, ruolo, [az.s1])
    if con_delega:
        delega_gdpr(env, az, x, d)
        h = env.intestazioni(az, x)
    env.audit.eventi.clear()
    prima = conta(env, az)
    for r in (
        env.client.post(url(az), headers=h, json=corpo(uuid.uuid4())),
        env.client.get(url(az), headers=h),
        env.client.post(url(az, esistente["id"], "release"), headers=h),
    ):
        assert r.status_code == 403, r.text
        assert esistente["id"] not in r.text
    assert conta(env, az) == prima
    assert righe(env.owner, az, "SELECT count(*) FROM legal_hold WHERE lifted_at IS NOT NULL") == [(0,)]
    assert {c for c in codici(env)} == {(CREA, "negato"), (ELENCA, "negato"), (RILASCIA, "negato")}
    # un corpo malformato resta un 422 (nessuna dipendenza di ruolo di rotta, DEC-31): nessun effetto
    assert env.client.post(url(az), headers=h, json={"category": "x"}).status_code == 422
    assert conta(env, az) == prima
    # controllo positivo: la Direzione sulle stesse rotte
    assert env.client.get(url(az), headers=hd).status_code == 200


def test_la_chiave_non_si_concede_ne_si_nega(env: Env) -> None:
    ch = permessi.CH_BLOCCO_LEGALE
    assert ch in permessi.CATALOGO and ch in permessi.NON_DELEGABILI
    assert ch not in permessi.ALLOW_AMMESSI and ch not in {
        c for v in permessi.DELEGA_COPRE.values() for c in v
    }
    assert permessi.ha_base(D, ch) and not permessi.ha_base(A, ch) and not permessi.ha_base(O, ch)
    assert not permessi.deny_ammesso(D, ch), "la Direzione non si toglie il blocco con un deny"
    az = env.azienda()
    d, hd = env.utente(az, D, [az.s1, az.s2])
    a, _ = env.utente(az, A, [az.s1])
    d2, _ = env.utente(az, D, [az.s1])
    for bersaglio, effetto in ((a, "allow"), (d2, "deny"), (a, "deny")):
        r = env.client.put(
            env.url(az, bersaglio, "permission-exceptions"),
            headers={**hd, **env.se(az, bersaglio)},
            json={"exceptions": [{"permission_key": ch, "site_id": str(az.s1), "effect": effetto}]},
        )
        assert r.status_code in (403, 422), (effetto, r.text)
    assert righe(
        env.owner, az, "SELECT count(*) FROM permission_exception WHERE permission_key = %s", ch
    ) == [(0,)]
    h_a = env.intestazioni(az, a)
    assert env.client.post(url(az), headers=h_a, json=corpo(uuid.uuid4())).status_code == 403
    assert d  # la Direzione resta quella del positivo sopra


# --- Isolamento fra aziende (DEC-31) ------------------------------------------------------------------


def test_altra_azienda_404_uniforme_e_nessun_effetto(env: Env) -> None:
    az1, az2 = env.azienda(), env.azienda()
    _, h1 = env.utente(az1, D, [az1.s1, az1.s2])
    _, h2 = env.utente(az2, D, [az2.s1, az2.s2])
    altrui = metti(env, az2, h2, uuid.uuid4())
    rif = uuid.uuid4()
    assert env.client.post(url(az2), headers=h1, json=corpo(rif)).status_code == 404
    assert env.client.get(url(az2), headers=h1).status_code == 404
    assert env.client.post(url(az2, altrui["id"], "release"), headers=h1).status_code == 404
    # il blocco di un'altra azienda sul percorso della propria: stesso 404 di un id inesistente
    r1 = env.client.post(url(az1, altrui["id"], "release"), headers=h1)
    r2 = env.client.post(url(az1, uuid.uuid4(), "release"), headers=h1)
    assert r1.status_code == r2.status_code == 404 and r1.json() == r2.json() | {
        k: v for k, v in r1.json().items() if k in ("correlation_id", "instance")
    }
    assert conta(env, az2) == 1 and righe(
        env.owner, az2, "SELECT count(*) FROM legal_hold WHERE lifted_at IS NULL"
    ) == [(1,)]
    assert env.client.get(url(az1), headers=h1).json()["items"] == []  # positivo: il proprio elenco e vuoto
    assert env.client.get(url(az2), headers=h2).json()["items"][0]["id"] == altrui["id"]


# --- Mandato parziale (REGOLA PROVVISORIA sulle sedi) ----------------------------------------------------


def test_direzione_con_mandato_parziale_solo_su_oggetti_delle_proprie_sedi(env: Env) -> None:
    az = env.azienda()
    pieno, hp = env.utente(az, D, [az.s1, az.s2])
    parz, hq = env.utente(az, D, [az.s1])
    agg1, agg2, misto, ignoto = (uuid.uuid4() for _ in range(4))
    amb.storico(env.owner, az.id, az.s1, pieno, RECENTE, aggregato=agg1)
    amb.storico(env.owner, az.id, az.s2, pieno, RECENTE, aggregato=agg2)
    amb.storico(env.owner, az.id, az.s1, pieno, RECENTE, aggregato=misto)
    amb.storico(env.owner, az.id, az.s2, pieno, RECENTE, aggregato=misto)
    ok = metti(env, az, hq, agg1)  # positivo: oggetto della propria sede
    for fuori in (agg2, misto, ignoto):  # sede altrui, sedi miste, oggetto senza sede: 403 coerente
        r = env.client.post(url(az), headers=hq, json=corpo(fuori))
        assert r.status_code == 403, r.text
    assert conta(env, az) == 1
    assert (CREA, "negato") in codici(env)
    # l'account con sede S2 e fuori mandato, quello con sede S1 no
    s2_acc, _ = env.utente(az, O, [az.s2])
    s1_acc, _ = env.utente(az, O, [az.s1])
    amb.audit(env.owner, az.id, RECENTE, bersaglio=s2_acc, sede=az.s2)  # righe di audit: le sedi del blocco
    amb.audit(env.owner, az.id, RECENTE, bersaglio=s1_acc, sede=az.s1)
    assert env.client.post(url(az), headers=hq, json=corpo(s2_acc, "audit_sicurezza")).status_code == 403
    assert env.client.post(url(az), headers=hq, json=corpo(s1_acc, "audit_sicurezza")).status_code == 201
    # la Direzione piena puo tutto, anche un oggetto senza sede
    blocco_s2 = metti(env, az, hp, agg2)
    senza_sede = metti(env, az, hp, ignoto)
    visti = {x["id"] for x in env.client.get(url(az), headers=hq).json()["items"]}
    assert ok["id"] in visti and blocco_s2["id"] not in visti and senza_sede["id"] not in visti
    assert len(env.client.get(url(az), headers=hp).json()["items"]) == 4
    # rilasciare fuori mandato: 404 uniforme, il blocco resta; il proprio si toglie
    for blocco in (blocco_s2, senza_sede):
        assert env.client.post(url(az, blocco["id"], "release"), headers=hq).status_code == 404
    assert righe(env.owner, az, "SELECT count(*) FROM legal_hold WHERE lifted_at IS NOT NULL") == [(0,)]
    assert env.client.post(url(az, ok["id"], "release"), headers=hq).status_code == 200
    assert parz


def test_audit_sicurezza_le_sedi_sono_quelle_delle_righe_di_audit_non_dell_account(env: Env) -> None:
    az = env.azienda()
    _, hp = env.utente(az, D, [az.s1, az.s2])
    _, hq = env.utente(az, D, [az.s1])
    # account con sede attiva S1 ma righe di audit anche in S2, o senza sede, o nessuna riga
    misto, senza, nessuna, pulito = (env.utente(az, O, [az.s1])[0] for _ in range(4))
    amb.audit(env.owner, az.id, RECENTE, bersaglio=misto, sede=az.s1)
    amb.audit(env.owner, az.id, RECENTE, attore=misto, sede=az.s2)
    amb.audit(env.owner, az.id, RECENTE, bersaglio=senza, sede=az.s1)
    amb.audit(env.owner, az.id, RECENTE, bersaglio=senza, senza_sede=True)
    amb.audit(env.owner, az.id, RECENTE, bersaglio=pulito, sede=az.s1)
    amb.audit(env.owner, az.id, RECENTE, attore=pulito, sede=az.s1)
    for fuori in (misto, senza, nessuna):  # negativi: D parziale non impone
        r = env.client.post(url(az), headers=hq, json=corpo(fuori, "audit_sicurezza"))
        assert r.status_code == 403, r.text
    assert conta(env, az) == 0 and (CREA, "negato") in codici(env)
    pos = env.client.post(url(az), headers=hq, json=corpo(pulito, "audit_sicurezza"))
    assert pos.status_code == 201, pos.text  # positivo: tutte le righe nel mandato
    # la D piena impone su tutti; la D parziale non rilascia quelli fuori mandato (404 uniforme)
    blocchi = [metti(env, az, hp, x, categoria="audit_sicurezza") for x in (misto, senza, nessuna)]
    for b in blocchi:
        assert env.client.post(url(az, b["id"], "release"), headers=hq).status_code == 404
    assert righe(env.owner, az, "SELECT count(*) FROM legal_hold WHERE lifted_at IS NOT NULL") == [(0,)]
    assert env.client.post(url(az, pos.json()["id"], "release"), headers=hq).status_code == 200
    for b in blocchi:  # positivo: la D piena rilascia
        assert env.client.post(url(az, b["id"], "release"), headers=hp).status_code == 200


@pytest.mark.parametrize("categoria", ["audit_sicurezza", "storico_operativo"])
def test_nessuna_direzione_agisce_sul_proprio_account(env: Env, categoria: str) -> None:
    az = env.azienda()
    pieno, hp = env.utente(az, D, [az.s1, az.s2])
    parz, hq = env.utente(az, D, [az.s1])
    altro, _ = env.utente(az, O, [az.s1])
    amb.audit(env.owner, az.id, RECENTE, bersaglio=parz, sede=az.s1)
    amb.audit(env.owner, az.id, RECENTE, bersaglio=altro, sede=az.s1)
    for chi, h in ((pieno, hp), (parz, hq)):
        env.audit.eventi.clear()
        r = env.client.post(url(az), headers=h, json=corpo(chi, categoria))
        assert r.status_code == 403, r.text
        assert codici(env) == [(CREA, "negato")] and env.audit.eventi[0].actor_ref == chi
    assert conta(env, az) == 0
    # rilascio: i blocchi sui loro account, imposti da un'altra D piena, non li tolgono gli interessati
    _, hp2 = env.utente(az, D, [az.s1, az.s2])
    sul_pieno = metti(env, az, hp2, pieno, categoria=categoria)
    sul_parz = metti(env, az, hp2, parz, categoria=categoria)
    for blocco, h in ((sul_pieno, hp), (sul_parz, hq)):
        env.audit.eventi.clear()
        assert env.client.post(url(az, blocco["id"], "release"), headers=h).status_code == 403
        assert codici(env) == [(RILASCIA, "negato")]
    assert righe(env.owner, az, "SELECT count(*) FROM legal_hold WHERE lifted_at IS NOT NULL") == [(0,)]
    # positivo: la D piena agisce su un altro account; un'altra D toglie i blocchi sugli account interessati
    ok = metti(env, az, hp, altro, categoria=categoria)
    assert env.client.post(url(az, ok["id"], "release"), headers=hp).status_code == 200
    for blocco in (sul_pieno, sul_parz):
        assert env.client.post(url(az, blocco["id"], "release"), headers=hp2).status_code == 200


def test_l_elenco_riuscito_e_nel_registro_solo_con_codici(env: Env) -> None:
    az = env.azienda()
    d, h = env.utente(az, D, [az.s1, az.s2])
    metti(env, az, h, uuid.uuid4())
    env.audit.eventi.clear()
    assert env.client.get(url(az), headers=h).status_code == 200
    assert codici(env) == [(blocco_legale.A_ELENCO, "consentito")]
    assert env.audit.eventi[0].actor_ref == d and env.audit.eventi[0].target_ref is None


# --- Un solo blocco attivo, rilascio una volta sola ------------------------------------------------------


def test_secondo_blocco_attivo_e_409_e_secondo_rilascio_e_409_senza_nuovo_audit(env: Env) -> None:
    az = env.azienda()
    _, h = env.utente(az, D, [az.s1, az.s2])
    rif = uuid.uuid4()
    primo = metti(env, az, h, rif)
    assert env.client.post(url(az), headers=h, json=corpo(rif, motivo="indagine_interna")).status_code == 409
    assert conta(env, az) == 1
    assert (
        env.client.post(url(az), headers=h, json=corpo(rif, "audit_sicurezza")).status_code == 201
    )  # altra cat.
    assert env.client.post(url(az, primo["id"], "release"), headers=h).status_code == 200
    env.audit.eventi.clear()
    assert env.client.post(url(az, primo["id"], "release"), headers=h).status_code == 409
    assert codici(env) == [(RILASCIA, "negato")]  # solo la negazione, nessun secondo "rilascia consentito"
    assert righe(
        env.owner,
        az,
        "SELECT count(*) FROM security_audit_event WHERE action_code = %s AND outcome = 'consentito'",
        RILASCIA,
    ) == [(1,)]
    assert env.client.post(url(az, uuid.uuid4(), "release"), headers=h).status_code == 404


# --- Validazione ---------------------------------------------------------------------------------------


def test_corpo_con_campi_extra_o_motivo_fuori_elenco_e_422_senza_effetti(env: Env) -> None:
    az = env.azienda()
    _, h = env.utente(az, D, [az.s1, az.s2])
    rif = str(uuid.uuid4())
    base = {"category": "storico_operativo", "aggregate_ref": rif, "reason_code": "contenzioso"}
    cattivi = [
        {**base, "note": "testo libero"},
        {**base, "authorized_by": str(uuid.uuid4())},
        {**base, "reason_code": "causa di Mario Rossi"},
        {**base, "reason_code": "finta:blocco"},
        {**base, "reason_code": ""},
        {**base, "category": "tutto"},
        {**base, "aggregate_ref": "non-un-uuid"},
        {k: v for k, v in base.items() if k != "reason_code"},
        {},
    ]
    for c in cattivi:
        r = env.client.post(url(az), headers=h, json=c)
        assert r.status_code == 422, (c, r.text)
        assert "Mario" not in r.text
    assert conta(env, az) == 0
    for motivo in blocco_legale.MOTIVI:  # positivo: ogni motivo dell'elenco chiuso
        assert (
            env.client.post(
                url(az), headers=h, json={**base, "aggregate_ref": str(uuid.uuid4()), "reason_code": motivo}
            ).status_code
            == 201
        )
    nuovo = metti(env, az, h, uuid.uuid4())
    assert (
        env.client.post(url(az, nuovo["id"], "release"), headers=h, json={"motivo": "libero"}).status_code
        == 422
    )
    assert env.client.get(url(az), headers=h, params={"state": "boh"}).status_code == 422
    assert env.client.post(url(az, nuovo["id"], "release"), headers=h, json={}).status_code == 200


def test_paginazione_a_chiave(env: Env) -> None:
    az = env.azienda()
    _, h = env.utente(az, D, [az.s1, az.s2])
    ids = [metti(env, az, h, uuid.uuid4())["id"] for _ in range(3)]
    p1 = env.client.get(url(az), headers=h, params={"limit": 2}).json()
    assert len(p1["items"]) == 2 and p1["next_cursor"]
    p2 = env.client.get(url(az), headers=h, params={"limit": 2, "cursor": p1["next_cursor"]}).json()
    assert p2["next_cursor"] is None
    assert [x["id"] for x in p1["items"] + p2["items"]] == ids[::-1]
    assert env.client.get(url(az), headers=h, params={"cursor": "zzz"}).status_code == 422


# --- Database: privilegi del ruolo applicativo ----------------------------------------------------------


def test_il_runtime_non_cancella_ne_altera_un_blocco_e_il_database_verifica_il_ruolo(
    env: Env, app_dsn: str, retention_dsn: str
) -> None:
    az = env.azienda()
    d, h = env.utente(az, D, [az.s1, az.s2])
    a, _ = env.utente(az, A, [az.s1])
    hold = uuid.UUID(metti(env, az, h, uuid.uuid4())["id"])
    for sql in (
        "DELETE FROM legal_hold",
        "TRUNCATE legal_hold",
        "UPDATE legal_hold SET category = 'audit_sicurezza'",
        "UPDATE legal_hold SET aggregate_ref = gen_random_uuid()",
        "UPDATE legal_hold SET imposed_at = now()",
        "UPDATE legal_hold SET authorized_by = authorized_by",
    ):
        with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
    for sql in ("DELETE FROM legal_hold", "UPDATE legal_hold SET lifted_at = now(), lifted_by = %s"):
        with come(retention_dsn, az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql, (d,) if "%s" in sql else None)
    # il database rifiuta un blocco imposto o tolto da chi non e Direzione, anche col ruolo applicativo
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation, match="Direzione"):
        c.execute(
            "INSERT INTO legal_hold (tenant_id, category, aggregate_ref, basis_ref, authorized_by) "
            "VALUES (%s, 'storico_operativo', gen_random_uuid(), 'contenzioso', %s)",
            (az.id, a),
        )
    with come(app_dsn, az.id) as c, pytest.raises(psycopg.errors.CheckViolation, match="Direzione"):
        c.execute("UPDATE legal_hold SET lifted_at = now(), lifted_by = %s WHERE id = %s", (a, hold))
    # RLS: nemmeno col ruolo applicativo si scrive o si vede un blocco di un'altra azienda
    altra = env.azienda()
    d2, _ = env.utente(altra, D, [altra.s1])
    with (
        come(app_dsn, az.id) as c,
        pytest.raises((psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation)),
    ):
        c.execute(
            "INSERT INTO legal_hold (tenant_id, category, aggregate_ref, basis_ref, authorized_by) "
            "VALUES (%s, 'storico_operativo', gen_random_uuid(), 'contenzioso', %s)",
            (altra.id, d2),
        )
    with come(app_dsn, altra.id) as c:
        assert c.execute("SELECT count(*) FROM legal_hold WHERE id = %s", (hold,)).fetchone() == (0,)
        assert c.execute("UPDATE legal_hold SET lifted_at = now(), lifted_by = %s", (d2,)).rowcount == 0
    # positivo: il blocco e ancora attivo e della Direzione
    assert righe(env.owner, az, "SELECT lifted_at, authorized_by FROM legal_hold WHERE id = %s", hold) == [
        (None, d)
    ]
