"""Registro di sicurezza, alert e rotte di lettura (W-SEC-009; REQ-SEC-009, CA-SEC-009-01; SEC-POL-020/021).

Ruolo applicativo reale (non proprietario, RLS forzata), aziende e account sintetici. Ogni prova negativa
ha il suo controllo positivo. Copre: il criterio CA-SEC-009-01 end to end (accesso cross-tenant e cambio
permesso -> evento protetto e alert; D lo vede, A e O no), la matrice di lettura (TST-019) con mandato
pieno e parziale,
filtri e paginazione, soglie e raggruppamento degli alert, risoluzione, atomicita dell'audit di successo e
negazione che non cambia la risposta. Dati sintetici.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
import structlog

from hcm_backend import audit, db, identita, metriche, permessi
from tests.account_ambiente import Azienda, Env, riga, righe, senza_correlazione

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
SEGNAPOSTO = uuid.UUID("00000000-0000-0000-0000-00000000fa11")


@pytest.fixture(autouse=True)
def pulizia(env: Env) -> None:
    env.audit.eventi.clear()


# --- Aiuti ---------------------------------------------------------------------------------------


def periodo() -> dict[str, str]:
    adesso = datetime.now(UTC)
    return {
        "from": (adesso - timedelta(hours=1)).isoformat(),
        "to": (adesso + timedelta(hours=1)).isoformat(),
    }


def url_audit(az: Azienda | uuid.UUID) -> str:
    tenant = az.id if isinstance(az, Azienda) else az
    return f"/api/v1/tenants/{tenant}/security/audit"


def url_avvisi(az: Azienda | uuid.UUID, *parti: Any) -> str:
    tenant = az.id if isinstance(az, Azienda) else az
    return "/".join([f"/api/v1/tenants/{tenant}/security/alerts", *map(str, parti)]).rstrip("/")


def audit_di(env: Env, az: Azienda, h: dict[str, str], **filtri: Any) -> Any:
    return env.client.get(url_audit(az), headers=h, params={**periodo(), **filtri})


def avvisi_di(env: Env, az: Azienda, h: dict[str, str], **filtri: Any) -> list[dict[str, Any]]:
    r = env.client.get(url_avvisi(az), headers=h, params=filtri)
    assert r.status_code == 200, r.text
    items: list[dict[str, Any]] = r.json()["items"]
    return items


def scrivi(env: Env, evento: audit.EventoAudit) -> None:
    """Scrive un evento col registro vero (ruolo applicativo), senza passare dalle rotte."""

    async def go() -> None:
        engine = db.make_engine(env.dsn)
        try:
            await audit.RegistroAuditDb(engine).registra(evento)
        finally:
            await engine.dispose()

    asyncio.run(go())


def evento(
    tenant: uuid.UUID,
    attore: uuid.UUID | None,
    azione: str = "account.read",
    esito: audit.Esito = "negato",
    motivo: str = "permesso_negato",
    **extra: Any,
) -> audit.EventoAudit:
    return audit.EventoAudit(
        action_code=azione,
        actor_ref=attore,
        tenant_ref=tenant,
        target_ref=extra.pop("target_ref", None),
        scope_site_id=extra.pop("scope_site_id", None),
        outcome=esito,
        correlation_id=uuid.uuid4().hex,
        reason_code=motivo if esito == "negato" else "",
        **extra,
    )


def semina_vecchi(env: Env, az: Azienda, n: int, attore: uuid.UUID, azione: str, minuti_fa: int) -> None:
    """Eventi di prima della finestra, scritti dal migrator (il runtime non puo fornire l'ora)."""
    with psycopg.connect(env.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        for _ in range(n):
            c.execute(
                "INSERT INTO security_audit_event (tenant_id, occurred_at, actor_kind, actor_ref, "
                "attore_verificato, action_code, outcome, reason_code, target_type, target_ref, "
                "subject_account_ref, correlation_id) "
                "VALUES (%s, now() - make_interval(mins => %s), 'account', %s, %s, %s, 'negato', "
                "'password_errata', 'account', %s, %s, %s)",
                (az.id, minuti_fa, attore, azione != "auth.login", azione, attore, attore, uuid.uuid4().hex),
            )


def conta_avvisi(env: Env, az: Azienda, regola: str) -> list[tuple[Any, ...]]:
    return righe(
        env.owner,
        az,
        "SELECT occurrences, state, subject_ref FROM security_alert "
        "WHERE rule_code = %s ORDER BY detected_at",
        regola,
    )


def sostituisci_eccezioni(
    env: Env, az: Azienda, h: dict[str, str], bersaglio: uuid.UUID, voci: list[dict[str, Any]]
) -> Any:
    return env.client.put(
        env.url(az, bersaglio, "permission-exceptions"),
        headers={**h, **env.se(az, bersaglio)},
        json={"exceptions": voci},
    )


def deny(chiave: str, sede: uuid.UUID) -> dict[str, Any]:
    return {"permission_key": chiave, "site_id": str(sede), "effect": "deny"}


# ===== CA-SEC-009-01 end to end ======================================================================


def test_ca_sec_009_01_cross_tenant_e_cambio_permesso_evento_protetto_e_alert_alla_direzione(
    env: Env,
) -> None:
    az, altra = env.azienda(), env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    amministrativo, _ = env.utente(az, A, [az.s1])
    operatore, ho = env.utente(az, O, [az.s1])
    delegato, hg = env.utente(az, A, [az.s1])
    _, hd_altra = env.utente(altra, D, [altra.s1, altra.s2])
    # delega GDPR: non da accesso all'audit (PER-060 non delegabile)
    r = env.client.put(
        env.url(az, delegato, "delegations"),
        headers={**hd, **env.se(az, delegato)},
        json={"delegations": [{"kind": "gdpr", "site_id": str(az.s1)}]},
    )
    assert r.status_code == 200, r.text

    # 1. accesso cross-tenant: stesso ticket, percorso dell'altra azienda
    assert env.client.get(env.url(altra), headers=hd).status_code == 404
    # 2. cambio di un permesso individuale
    r = sostituisci_eccezioni(env, az, hd, amministrativo, [deny("operativo.paziente.anagrafica", az.s1)])
    assert r.status_code == 200, r.text

    # la Direzione vede l'evento protetto
    r = audit_di(env, az, hd)
    assert r.status_code == 200, r.text
    voci = {(e["action_code"], e["outcome"], e["reason_code"]): e for e in r.json()["items"]}
    cross = voci[("account.list", "negato", "tenant_diverso")]
    assert cross["actor_ref"] == str(direttore) and cross["actor_kind"] == "account"
    assert cross["scope_site_id"] is None and cross["target_ref"] is None
    cambio = [e for e in r.json()["items"] if e["action_code"] == "permessi.eccezione.concessa"]
    assert len(cambio) == 1 and cambio[0]["target_ref"] == str(amministrativo)
    assert cambio[0]["target_type"] == "account" and cambio[0]["subject_account_ref"] == str(amministrativo)
    assert cambio[0]["object_code"] == "operativo.paziente.anagrafica:deny"
    # ...e la riga sta davvero nel registro dell'azienda dell'identita, mai in quella del percorso
    assert riga(
        env.owner, az, "SELECT count(*) FROM security_audit_event WHERE reason_code = 'tenant_diverso'"
    ) == (1,)
    assert riga(env.owner, altra, "SELECT count(*) FROM security_audit_event") == (0,)

    # ...e l'alert alla Direzione (cross-tenant e cambio permesso)
    elenco_avvisi = avvisi_di(env, az, hd)
    per_regola = {a["rule_code"]: a for a in elenco_avvisi}
    assert {"tenant_diverso", "permessi_modificati"} <= set(per_regola)
    assert per_regola["tenant_diverso"]["severity"] == "alta"
    assert per_regola["tenant_diverso"]["subject_ref"] == str(direttore)
    assert str(amministrativo) in {
        a["subject_ref"] for a in elenco_avvisi if a["rule_code"] == "permessi_modificati"
    }
    assert all(a["state"] == "aperto" and a["occurrences"] == 1 for a in elenco_avvisi)
    assert per_regola["tenant_diverso"]["event_ref"] == cross["id"]

    # l'altra azienda non vede nulla di tutto questo
    assert audit_di(env, altra, hd_altra).json()["items"] == []
    assert avvisi_di(env, altra, hd_altra) == []

    # A, O e un A con delega GDPR: 403 `ruolo_non_consentito`, con audit della negazione (INT-11, SV-06)
    env.audit.eventi.clear()
    # (le sessioni di `amministrativo` sono chiuse dal cambio di permesso: se ne usa un altro, stesso ruolo)
    altro_a, h_altro_a = env.utente(az, A, [az.s1])
    sospetti = {altro_a: h_altro_a, operatore: ho, delegato: hg}
    for chi, h in sospetti.items():
        for r in (
            audit_di(env, az, h),
            env.client.get(url_avvisi(az), headers=h, params={}),
            env.client.post(
                url_avvisi(az, uuid.uuid4(), "resolve"), headers=h, json={"resolution_code": "falso_positivo"}
            ),
        ):
            assert r.status_code == 403, (chi, r.text)
            assert r.headers["content-type"] == "application/problem+json"
            assert r.json()["code"] == "non_consentito"
    negati = [e for e in env.audit.eventi if e.reason_code == "ruolo_non_consentito"]
    assert len(negati) == 9 and {e.actor_ref for e in negati} == set(sospetti)
    assert {e.action_code for e in negati} == {"audit.consultazione", "audit.alert_risolvi"}
    assert all(e.outcome == "negato" and e.tenant_ref == az.id for e in negati)
    # nessun A o O ha letto qualcosa: nessun evento di consultazione riuscita
    assert not [e for e in env.audit.eventi if e.outcome == "consentito"]
    assert riga(
        env.owner, az, "SELECT count(*) FROM security_audit_event WHERE reason_code = 'ruolo_non_consentito'"
    ) == (9,)

    # nessun username, nome o testo libero nelle risposte della Direzione
    nomi = [r[0] for r in righe(env.owner, az, "SELECT username_normalized FROM account")]
    corpo = audit_di(env, az, hd).text + env.client.get(url_avvisi(az), headers=hd).text
    assert nomi and not any(n in corpo for n in nomi) and "Nome sintetico" not in corpo
    # controllo positivo: la Direzione ha consultato (evento di consultazione registrato nella transazione)
    consultazioni = riga(
        env.owner,
        az,
        "SELECT count(*) FROM security_audit_event WHERE action_code = 'audit.consultazione' "
        "AND outcome = 'consentito' AND actor_ref = %s",
        direttore,
    )
    assert consultazioni is not None and consultazioni[0] >= 3


def test_tenant_diverso_nella_rotta_di_sicurezza_404_uniforme(env: Env) -> None:
    az, altra = env.azienda(), env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    r = env.client.get(url_audit(altra), headers=hd, params=periodo())
    e = env.client.get(url_audit(uuid.uuid4()), headers=hd, params=periodo())
    assert r.status_code == e.status_code == 404
    assert senza_correlazione(r.json()) == senza_correlazione(e.json())
    r2 = env.client.get(url_avvisi(altra), headers=hd)
    r3 = env.client.post(
        url_avvisi(altra, uuid.uuid4(), "resolve"), headers=hd, json={"resolution_code": "falso_positivo"}
    )
    assert r2.status_code == r3.status_code == 404
    assert audit_di(env, az, hd).status_code == 200  # positivo
    assert env.client.get(url_audit(az), headers={}, params=periodo()).status_code == 401


# ===== matrice di lettura (TST-019) ================================================================


def test_matrice_mandato_pieno_e_parziale_per_sede(env: Env) -> None:
    az = env.azienda()
    _pieno, hp = env.utente(az, D, [az.s1, az.s2])
    parziale, hq = env.utente(az, D, [az.s1])
    x, _ = env.utente(az, O, [az.s1])
    y, _ = env.utente(az, O, [az.s2])
    for bersaglio in (x, y):
        assert env.client.get(env.url(az, bersaglio), headers=hp).status_code == 200
    assert env.client.get(env.url(uuid.uuid4()), headers=hp).status_code == 404  # senza sede (tenant_diverso)

    completo = audit_di(env, az, hp, limit=100).json()["items"]
    sedi_viste = {e["scope_site_id"] for e in completo}
    assert {str(az.s1), str(az.s2), None} <= sedi_viste, "il mandato pieno vede tutto, anche senza sede"
    pz = audit_di(env, az, hq, limit=100)
    assert pz.status_code == 200
    proprie = pz.json()["items"]
    assert proprie and all(e["scope_site_id"] == str(az.s1) for e in proprie), "solo la propria sede"
    assert any(e["target_ref"] == str(x) for e in proprie)
    assert not any(e["target_ref"] == str(y) for e in proprie), "la sede s2 non si vede"
    altra_sede = audit_di(env, az, hq, scope_site_id=str(az.s2))
    assert altra_sede.status_code == 200 and altra_sede.json()["items"] == [], "il filtro non rivela nulla"
    assert audit_di(env, az, hq, outcome="negato").json()["items"] == [], "niente eventi senza sede"
    # avvisi: il tenant_diverso (senza sede) lo vede solo il mandato pieno
    aperti_pieno = avvisi_di(env, az, hp)
    assert "tenant_diverso" in {a["rule_code"] for a in aperti_pieno}
    assert avvisi_di(env, az, hq) == []
    avviso = next(a for a in aperti_pieno if a["rule_code"] == "tenant_diverso")
    r = env.client.post(
        url_avvisi(az, avviso["id"], "resolve"), headers=hq, json={"resolution_code": "falso_positivo"}
    )
    assert r.status_code == 404, "fuori dall'ambito: 404 uniforme"
    assert avvisi_di(env, az, hp, state="aperto")[0]["id"] == avviso["id"], "non e stato toccato"
    assert parziale  # (l'attore parziale esiste ed e D: il 404 non e un 403)


def test_filtri_ricerca_puntuale_per_attore_e_meta_audit(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    altro, ha = env.utente(az, A, [az.s1])
    x, _ = env.utente(az, O, [az.s1])
    env.client.get(env.url(az, x), headers=hd)
    env.client.get(env.url(az, x), headers=ha)
    letture = audit_di(env, az, hd, action_code="account.read", outcome="consentito").json()["items"]
    assert {e["actor_ref"] for e in letture} == {str(direttore), str(altro)}
    assert all(e["action_code"] == "account.read" and e["outcome"] == "consentito" for e in letture)
    per_bersaglio = audit_di(env, az, hd, target_type="account", target_ref=str(x)).json()["items"]
    assert per_bersaglio and all(e["target_ref"] == str(x) for e in per_bersaglio)
    per_attore = audit_di(env, az, hd, actor_ref=str(altro)).json()["items"]
    assert per_attore and all(e["actor_ref"] == str(altro) for e in per_attore)
    # D4: la ricerca per attore e un evento a se, mai un aggregato: si registra come tale
    assert riga(
        env.owner,
        az,
        "SELECT count(*) FROM security_audit_event WHERE action_code = 'audit.consultazione' "
        "AND object_code = 'eventi_per_attore' AND actor_ref = %s",
        direttore,
    ) == (1,)
    assert audit_di(env, az, hd, action_code="auth.login").json()["items"] == [], (
        "positivo: filtro che esclude"
    )


@pytest.mark.parametrize(
    "filtri",
    [
        {"from": None},
        {"to": None},
        {"from": "ieri"},
        {"to": "2000-01-01T00:00:00Z"},  # prima di `from`
        {"from": "2020-01-01T00:00:00Z", "to": "2020-03-01T00:00:00Z"},  # oltre 31 giorni
        {"from": "2026-01-01T00:00:00", "to": "2026-01-02T00:00:00"},  # senza fuso
        {"action_code": "Maiuscole E Spazi"},
        {"outcome": "forse"},
        {"scope_site_id": "non-un-uuid"},
        {"target_ref": "non-un-uuid", "target_type": "account"},
        {"target_ref": str(uuid.uuid4())},  # senza target_type
        {"target_type": "account"},  # senza target_ref
        {"target_type": "Tipo Libero"},
        {"actor_ref": "x"},
        {"cursor": "abc"},
        {"cursor": "1-" + "g" * 32},
        {"limit": "0"},
        {"limit": "101"},
        {"limit": "molti"},
    ],
)
def test_filtri_malformati_422_problem_json_senza_riflettere_il_valore(
    env: Env, filtri: dict[str, Any]
) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    parametri = {**periodo(), **filtri}
    parametri = {k: v for k, v in parametri.items() if v is not None}
    r = env.client.get(url_audit(az), headers=hd, params=parametri)
    assert r.status_code == 422, r.text
    assert r.headers["content-type"] == "application/problem+json"
    assert r.json()["code"] == "richiesta_non_valida"
    for valore in ("Maiuscole", "non-un-uuid", "Tipo Libero", "molti", "ieri"):
        assert valore not in r.text
    assert audit_di(env, az, hd).status_code == 200  # positivo


def test_paginazione_a_chiave_limite_e_ordine(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    for _ in range(7):
        scrivi(env, evento(az.id, direttore, "account.read", "consentito", scope_site_id=az.s1))
    tutti = audit_di(env, az, hd, limit=100, action_code="account.read").json()
    assert len(tutti["items"]) == 7 and tutti["next_cursor"] is None
    ids: list[str] = []
    cursore = None
    pagine = 0
    while True:
        extra: dict[str, Any] = {"limit": 3, "action_code": "account.read"}
        if cursore:
            extra["cursor"] = cursore
        pagina = audit_di(env, az, hd, **extra).json()
        assert len(pagina["items"]) <= 3
        ids += [e["id"] for e in pagina["items"]]
        pagine += 1
        cursore = pagina["next_cursor"]
        if cursore is None:
            break
    assert pagine == 3 and ids == [e["id"] for e in tutti["items"]], "stesso ordine, nessun duplicato"
    orari = [e["occurred_at"] for e in tutti["items"]]
    assert orari == sorted(orari, reverse=True)
    assert len(set(ids)) == 7
    # il limite massimo e 100 (oltre: 422, provato sopra); una pagina piena non produce un cursore inutile
    esatta = audit_di(env, az, hd, limit=7, action_code="account.read").json()
    assert len(esatta["items"]) == 7 and esatta["next_cursor"] is None


# ===== alert =========================================================================================


def test_soglia_accessi_negati_nove_no_dieci_si_e_raggruppamento(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    attore, _ = env.utente(az, A, [az.s1])
    for _ in range(9):
        scrivi(env, evento(az.id, attore))
    assert conta_avvisi(env, az, "accessi_negati_ripetuti") == [], "9 accessi negati: nessun alert"
    scrivi(env, evento(az.id, attore))
    assert conta_avvisi(env, az, "accessi_negati_ripetuti") == [(1, "aperto", attore)], "10: alert"
    scrivi(env, evento(az.id, attore))
    scrivi(env, evento(az.id, attore))
    assert conta_avvisi(env, az, "accessi_negati_ripetuti") == [(3, "aperto", attore)], "raggruppati"
    # un altro attore e un altro gruppo; una negazione di un attore NON verificato non conta
    ignoto, _ = env.utente(az, O, [az.s1])
    for _ in range(12):
        scrivi(env, evento(az.id, ignoto, attore_verificato=False))
    assert [r for r in conta_avvisi(env, az, "accessi_negati_ripetuti") if r[2] == ignoto] == []
    assert len(avvisi_di(env, az, hd)) >= 1 and direttore


def test_la_finestra_di_15_minuti_non_conta_gli_eventi_vecchi(env: Env) -> None:
    az = env.azienda()
    attore, _ = env.utente(az, A, [az.s1])
    semina_vecchi(env, az, 9, attore, "account.read", minuti_fa=20)
    scrivi(env, evento(az.id, attore))
    assert conta_avvisi(env, az, "accessi_negati_ripetuti") == [], "9 vecchi + 1 nuovo: fuori finestra"
    for _ in range(8):
        scrivi(env, evento(az.id, attore))
    assert conta_avvisi(env, az, "accessi_negati_ripetuti") == [], "9 recenti: ancora no"
    scrivi(env, evento(az.id, attore))
    assert len(conta_avvisi(env, az, "accessi_negati_ripetuti")) == 1, "10 recenti: si"


def test_soglia_login_falliti_nove_no_dieci_si_per_account(env: Env) -> None:
    az = env.azienda()
    bersaglio, _ = env.utente(az, O, [az.s1])
    altro, _ = env.utente(az, O, [az.s1])

    def fallito(account_id: uuid.UUID) -> audit.EventoAudit:
        return evento(
            az.id, account_id, "auth.login", motivo="password_errata", target_ref=account_id,
            attore_verificato=False,
        )  # fmt: skip

    for _ in range(9):
        scrivi(env, fallito(bersaglio))
    assert conta_avvisi(env, az, "login_falliti_ripetuti") == [], "9 falliti: nessun alert"
    scrivi(env, fallito(altro))
    assert conta_avvisi(env, az, "login_falliti_ripetuti") == [], "un altro account non somma"
    scrivi(env, fallito(bersaglio))
    assert conta_avvisi(env, az, "login_falliti_ripetuti") == [(1, "aperto", bersaglio)]
    scrivi(env, fallito(bersaglio))
    assert conta_avvisi(env, az, "login_falliti_ripetuti") == [(2, "aperto", bersaglio)]
    # un login riuscito non e un fallimento
    migliore, _ = env.utente(az, O, [az.s1])
    for _ in range(25):
        scrivi(env, evento(az.id, migliore, "auth.login", "consentito", target_ref=migliore))
    assert [r for r in conta_avvisi(env, az, "login_falliti_ripetuti") if r[2] == migliore] == []
    # fuori finestra
    vecchio, _ = env.utente(az, O, [az.s1])
    semina_vecchi(env, az, 9, vecchio, "auth.login", minuti_fa=40)
    scrivi(env, fallito(vecchio))
    assert [r for r in conta_avvisi(env, az, "login_falliti_ripetuti") if r[2] == vecchio] == []


def test_negazioni_critiche_e_cambi_di_permessi_si_raggruppano(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    amministrativo, _ = env.utente(az, A, [az.s1])
    # auto_escalation al primo
    r = sostituisci_eccezioni(env, az, hd, direttore, [])
    assert r.status_code == 403 and conta_avvisi(env, az, "negazione_critica") == [(1, "aperto", direttore)]
    # non delegabile (stesso attore, stessa ora): stesso gruppo
    r = sostituisci_eccezioni(env, az, hd, amministrativo, [deny("audit_sicurezza.consultare", az.s1)])
    assert r.status_code == 403 and r.json()["code"] == "non_consentito"
    assert conta_avvisi(env, az, "negazione_critica") == [(2, "aperto", direttore)]
    # deny non ammesso (422) conta come negazione critica
    r = sostituisci_eccezioni(env, az, hd, amministrativo, [deny("operativo.esecuzione.confermare", az.s1)])
    assert r.status_code == 422
    assert conta_avvisi(env, az, "negazione_critica") == [(3, "aperto", direttore)]
    # un cambio riuscito: informativo, raggruppato per bersaglio e ora
    assert permessi.CATALOGO["operativo.paziente.anagrafica"]
    r = sostituisci_eccezioni(env, az, hd, amministrativo, [deny("operativo.paziente.anagrafica", az.s1)])
    assert r.status_code == 200
    r = sostituisci_eccezioni(env, az, hd, amministrativo, [])
    assert r.status_code == 200
    assert conta_avvisi(env, az, "permessi_modificati") == [(2, "aperto", amministrativo)]
    avviso = next(a for a in avvisi_di(env, az, hd) if a["rule_code"] == "permessi_modificati")
    assert avviso["severity"] == "informativa" and avviso["occurrences"] == 2


def test_risoluzione_una_volta_sola_non_riapre_e_non_sblocca_la_limitazione(env: Env) -> None:
    az, altra = env.azienda(), env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    _, hd_altra = env.utente(altra, D, [altra.s1, altra.s2])
    _, ha = env.utente(az, A, [az.s1])
    env.client.get(env.url(altra), headers=hd)  # tenant_diverso
    avviso = avvisi_di(env, az, hd)[0]
    assert avviso["state"] == "aperto" and avviso["resolution_code"] is None
    # un blocco tecnico (limitazione dei tentativi) attivo prima della risoluzione
    with psycopg.connect(env.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO auth_throttle (tenant_id, kind, key_digest, failures, window_start, blocked_until, "
            "updated_at) VALUES (%s, 'account', %s, 9, now(), now() + interval '1 hour', now())",
            (az.id, uuid.uuid4().bytes * 2),
        )
    blocco = "SELECT failures, blocked_until FROM auth_throttle WHERE kind = 'account'"
    prima = riga(env.owner, az, blocco)
    corpo = {"resolution_code": "misura_adottata"}
    # codice libero o campo in piu: 422; altra azienda e A: no; id sconosciuto: 404
    assert env.client.post(url_avvisi(az, avviso["id"], "resolve"), headers=hd, json={}).status_code == 422
    libero = {"resolution_code": "ho controllato io"}
    r = env.client.post(url_avvisi(az, avviso["id"], "resolve"), headers=hd, json=libero)
    assert r.status_code == 422 and "controllato" not in r.text
    extra = {**corpo, "note": "x"}
    assert env.client.post(url_avvisi(az, avviso["id"], "resolve"), headers=hd, json=extra).status_code == 422
    assert env.client.post(url_avvisi(az, avviso["id"], "resolve"), headers=ha, json=corpo).status_code == 403
    r = env.client.post(url_avvisi(az, avviso["id"], "resolve"), headers=hd_altra, json=corpo)
    assert r.status_code == 404, "un D di un'altra azienda non risolve (tenant del percorso diverso)"
    assert env.client.post(url_avvisi(az, uuid.uuid4(), "resolve"), headers=hd, json=corpo).status_code == 404
    assert avvisi_di(env, az, hd)[0]["state"] == "aperto", "nessun effetto dei rifiuti"
    # risoluzione riuscita
    r = env.client.post(url_avvisi(az, avviso["id"], "resolve"), headers=hd, json=corpo)
    assert r.status_code == 200, r.text
    ris = r.json()
    assert (ris["state"], ris["resolution_code"], ris["resolved_by"]) == (
        "risolto",
        "misura_adottata",
        str(direttore),
    )
    assert ris["resolved_at"] is not None and ris["occurrences"] == avviso["occurrences"]
    # seconda risoluzione: 409, mai sovrascritta
    r2 = env.client.post(
        url_avvisi(az, avviso["id"], "resolve"), headers=hd, json={"resolution_code": "falso_positivo"}
    )
    assert r2.status_code == 409 and r2.json()["code"] == "transizione_non_valida"
    assert avvisi_di(env, az, hd, state="risolto")[0]["resolution_code"] == "misura_adottata"
    assert avvisi_di(env, az, hd, state="aperto") == []
    # audit della risoluzione (riuscita e negata): il bersaglio e l'avviso
    ok = riga(
        env.owner,
        az,
        "SELECT target_type, target_ref, object_code, actor_ref FROM security_audit_event "
        "WHERE action_code = 'audit.alert_risolvi' AND outcome = 'consentito'",
    )
    assert ok == ("alert", uuid.UUID(avviso["id"]), "misura_adottata", direttore)
    no = riga(
        env.owner,
        az,
        "SELECT target_type, reason_code FROM security_audit_event "
        "WHERE action_code = 'audit.alert_risolvi' AND reason_code = 'avviso_gia_risolto'",
    )
    assert no == ("alert", "avviso_gia_risolto")
    # il blocco tecnico e intatto
    assert riga(env.owner, az, blocco) == prima and prima is not None and prima[0] == 9
    # un nuovo evento dello stesso gruppo (stessa ora) NON riapre il risolto e NON e silenziato: apre un
    # avviso nuovo (indice unico parziale sugli aperti), con le proprie occorrenze
    env.client.get(env.url(altra), headers=hd)
    env.client.get(env.url(altra), headers=hd)
    gruppo = [a for a in avvisi_di(env, az, hd) if a["rule_code"] == "tenant_diverso"]
    stati = sorted((a["state"], a["occurrences"]) for a in gruppo)
    assert stati == [("aperto", 2), ("risolto", 1)], stati


def test_risolvere_un_avviso_fuori_ambito_o_ignoto_e_404_con_audit(env: Env) -> None:
    """Il 404 uniforme (id ignoto o fuori dall'ambito della D parziale) lascia una riga di audit: prima non
    ne lasciava, perche l'errore non portava un motivo."""
    az = env.azienda()
    _, pieno = env.utente(az, D, [az.s1, az.s2])
    parziale, hq = env.utente(az, D, [az.s1])
    x, _ = env.utente(az, O, [az.s1])
    scrivi(env, evento(az.id, x, motivo="auto_escalation", scope_site_id=az.s2))  # alert alta, sede s2
    fuori = next(a for a in avvisi_di(env, az, pieno) if a["rule_code"] == "negazione_critica")
    assert avvisi_di(env, az, hq) == [], "la D parziale non vede l'avviso della sede s2"
    corpo = {"resolution_code": "falso_positivo"}
    ignoto = uuid.uuid4()
    for bersaglio in (uuid.UUID(fuori["id"]), ignoto):
        r = env.client.post(url_avvisi(az, bersaglio, "resolve"), headers=hq, json=corpo)
        assert r.status_code == 404, r.text
    righe_audit = righe(
        env.owner,
        az,
        "SELECT target_type, target_ref, actor_ref FROM security_audit_event "
        "WHERE action_code = 'audit.alert_risolvi' AND reason_code = 'avviso_non_disponibile' "
        "ORDER BY target_ref",
    )
    assert sorted(righe_audit) == sorted(
        [("alert", uuid.UUID(fuori["id"]), parziale), ("alert", ignoto, parziale)]
    )
    # controllo positivo: la D piena la risolve e l'avviso della sede non e stato toccato dai 404
    assert avvisi_di(env, az, pieno)[0]["state"] == "aperto"
    assert (
        env.client.post(url_avvisi(az, fuori["id"], "resolve"), headers=pieno, json=corpo).status_code == 200
    )


def test_a_e_o_con_query_o_corpo_malformati_ricevono_403_con_audit_e_la_d_il_422(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    a, ha = env.utente(az, A, [az.s1])
    o, ho = env.utente(az, O, [az.s1])
    malformate = [
        {},  # periodo mancante
        {"from": "ieri", "to": "domani"},
        {**periodo(), "outcome": "forse"},
        {**periodo(), "limit": "molti"},
        {**periodo(), "actor_ref": "non-un-uuid"},
        {**periodo(), "cursor": "xx"},
    ]
    for chi, h in ((a, ha), (o, ho)):
        for q in malformate:
            r = env.client.get(url_audit(az), headers=h, params=q)
            assert r.status_code == 403, (q, r.text)
            assert "ieri" not in r.text and "forse" not in r.text
        r = env.client.get(url_avvisi(az), headers=h, params={"state": "forse", "limit": "0"})
        assert r.status_code == 403
        r = env.client.post(url_avvisi(az, uuid.uuid4(), "resolve"), headers=h, json={"x": 1})
        assert r.status_code == 403
        nega = righe(
            env.owner,
            az,
            "SELECT action_code, reason_code FROM security_audit_event WHERE actor_ref = %s "
            "AND outcome = 'negato' ORDER BY action_code",
            chi,
        )
        assert len(nega) == len(malformate) + 2, "una negazione registrata per ogni richiesta"
        assert {r_[1] for r_ in nega} == {"ruolo_non_consentito"}
    # positivo: la Direzione con la stessa query malformata riceve il 422 (e la consultazione valida il 200)
    for q in malformate:
        assert env.client.get(url_audit(az), headers=hd, params=q).status_code == 422, q
    assert env.client.get(url_audit(az), headers=hd, params=periodo()).status_code == 200


def test_corpo_non_json_sulla_risoluzione_e_422_anche_per_a_e_o_residuo_dichiarato(env: Env) -> None:
    """Un corpo che non e JSON (`{`) e rifiutato da FastAPI PRIMA delle dipendenze: A e O ricevono 422 senza
    audit, non 403. Residuo dichiarato (rimedio: leggere il corpo grezzo e validarlo nel servizio, ma si
    perderebbe lo schema del corpo nel contratto OpenAPI). Nessuna riga e nessun dato letto."""
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    a, ha = env.utente(az, A, [az.s1])
    intestazioni = {"Content-Type": "application/json"}
    for h in (ha, hd):
        r = env.client.post(
            url_avvisi(az, uuid.uuid4(), "resolve"), headers={**h, **intestazioni}, content="{"
        )
        assert r.status_code == 422, r.text
        assert r.json()["code"] == "richiesta_non_valida"
    assert riga(env.owner, az, "SELECT count(*) FROM security_audit_event WHERE actor_ref = %s", a) == (0,), (
        "nessun audit per il corpo non JSON di A (residuo)"
    )
    # controllo positivo: con un corpo JSON valido A riceve il 403 e l'audit
    r = env.client.post(
        url_avvisi(az, uuid.uuid4(), "resolve"), headers=ha, json={"resolution_code": "falso_positivo"}
    )
    assert r.status_code == 403


def test_la_ricerca_per_attore_registra_l_account_cercato_come_bersaglio(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    cercato, _ = env.utente(az, O, [az.s1])
    assert audit_di(env, az, hd, actor_ref=str(cercato)).status_code == 200
    assert audit_di(env, az, hd).status_code == 200
    sql = (
        "SELECT object_code, target_type, target_ref FROM security_audit_event "
        "WHERE action_code = 'audit.consultazione' AND actor_ref = %s ORDER BY object_code"
    )
    assert righe(env.owner, az, sql, direttore) == [
        ("eventi", None, None),
        ("eventi_per_attore", "account", cercato),
    ]


def test_tenant_diverso_non_dichiara_l_attore_verificato(env: Env) -> None:
    az, altra = env.azienda(), env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    assert env.client.get(env.url(altra), headers=hd).status_code == 404
    voci = [e for e in audit_di(env, az, hd).json()["items"] if e["reason_code"] == "tenant_diverso"]
    assert len(voci) == 1 and voci[0]["attore_verificato"] is False


# ===== eventi non attribuibili e atomicita ============================================================


def test_gli_eventi_del_segnaposto_non_si_leggono_da_nessuna_direzione(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    scrivi(
        env, evento(SEGNAPOSTO, None, "auth.login", motivo="azienda_non_disponibile", attore_verificato=False)
    )
    scrivi(env, evento(az.id, None, "auth.login", motivo="utente_sconosciuto", attore_verificato=False))
    with psycopg.connect(env.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(SEGNAPOSTO),))
        assert c.execute("SELECT count(*) FROM security_audit_event").fetchone() == (1,)
    voci = audit_di(env, az, hd, action_code="auth.login").json()["items"]
    assert [e["reason_code"] for e in voci] == ["utente_sconosciuto"], "il segnaposto non si vede"
    assert all(e["actor_kind"] == "anonimo" and e["actor_ref"] is None for e in voci)


def test_guasto_dell_audit_di_successo_annulla_il_fatto(env: Env, monkeypatch: pytest.MonkeyPatch) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    corpo = {
        "username": f"nuovo-{uuid.uuid4().hex[:8]}",
        "display_name": "N",
        "role_code": O,
        "site_ids": [str(az.s1)],
    }
    originale = audit.RegistroAuditDb._scrivi

    async def guasto(self: audit.RegistroAuditDb, conn: Any, evento: audit.EventoAudit) -> None:
        if evento.outcome == "consentito":
            raise RuntimeError("guasto dell'INSERT di audit")
        await originale(self, conn, evento)

    conta = "SELECT (SELECT count(*) FROM account), (SELECT count(*) FROM account_status_event)"
    prima = riga(env.owner, az, conta)
    monkeypatch.setattr(audit.RegistroAuditDb, "_scrivi", guasto)
    r = env.client.post(env.url(az), headers=hd, json=corpo)
    assert r.status_code == 500 and r.json()["code"] == "errore_interno"
    assert riga(env.owner, az, conta) == prima, "il fatto non e committato senza la sua prova"
    assert riga(
        env.owner, az, "SELECT count(*) FROM security_audit_event WHERE action_code = 'account.create'"
    ) == (0,)
    monkeypatch.undo()
    assert env.client.post(env.url(az), headers=hd, json=corpo).status_code == 201, "positivo: senza guasto"
    assert riga(
        env.owner, az, "SELECT count(*) FROM security_audit_event WHERE action_code = 'account.create'"
    ) == (1,)


def test_guasto_dell_audit_di_negazione_non_cambia_la_risposta(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    az, altra = env.azienda(), env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    _, ho = env.utente(az, O, [az.s1])

    async def guasto(self: audit.RegistroAuditDb, conn: Any, evento: audit.EventoAudit) -> None:
        raise RuntimeError("testo-segreto-del-guasto")

    prima = metriche.AUDIT_SCRITTURA_FALLITA._value.get()
    monkeypatch.setattr(audit.RegistroAuditDb, "_scrivi", guasto)
    with structlog.testing.capture_logs() as log:
        negata = env.client.get(env.url(az), headers=ho)  # 403 ruolo_non_consentito
        mismatch = env.client.get(env.url(altra), headers=hd)  # 404 tenant_diverso
    assert negata.status_code == 403 and mismatch.status_code == 404, "la risposta resta la negazione"
    assert negata.headers["content-type"] == "application/problem+json"
    assert metriche.AUDIT_SCRITTURA_FALLITA._value.get() == prima + 2
    guasti = [e for e in log if e["event"] == "audit.scrittura_fallita"]
    assert len(guasti) == 2 and all(e["errore"] == "RuntimeError" for e in guasti)
    assert "testo-segreto-del-guasto" not in repr(log), "solo il nome della classe"
    assert set().union(*(set(e) for e in guasti)) <= {
        "event",
        "errore",
        "log_level",
        "correlation_id",
        "servizio",
    }
    monkeypatch.undo()
    assert riga(env.owner, az, "SELECT count(*) FROM security_audit_event") == (0,)
    assert env.client.get(env.url(az), headers=ho).status_code == 403  # positivo: ora si registra
    assert riga(env.owner, az, "SELECT count(*) FROM security_audit_event") == (1,)


def test_senza_database_l_audit_si_conta_senza_riferimenti() -> None:
    prima = metriche.AUDIT_NON_REGISTRATO._value.get()
    registro = audit.RegistroSenzaDatabase()
    asyncio.run(registro.registra(evento(uuid.uuid4(), uuid.uuid4())))
    assert metriche.AUDIT_NON_REGISTRATO._value.get() == prima + 1
