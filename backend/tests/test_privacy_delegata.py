"""Strumenti GDPR delegabili: esportazione, anteprima e conferma (W-SEC-011; REQ-SEC-011, CA-SEC-011-01).

Ruolo applicativo reale (non proprietario, RLS forzata); il proprietario solo per fixture e letture di
verifica. Aziende e account sintetici, valori personali casuali. Ogni prova negativa ha il suo controllo
positivo. Copre: il criterio CA (delegare, eseguire un'operazione lecita in sede e verificare l'audit; dati
fuori sede, cancellazione in blocco legale e uso dopo la revoca negati), DEC-51, l'alert `export_anomalo`
reale con la concorrenza (R2b), l'anteprima monouso legata all'attore con scadenza, il ricontrollo alla
conferma, l'isolamento fra aziende, nessun accesso all'audit di sicurezza (SEC-POL-019) e nessun dato
personale in audit e log.
"""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from typing import Any

import pytest
import structlog

from hcm_backend import avvisi, identita, privacy_export
from hcm_backend import cancellazione_account as ca
from tests import conservazione_ambiente as amb
from tests import privacy_ambiente as pa
from tests.account_ambiente import T0, Azienda, Env, riga, righe
from tests.test_migrazione_0017 import come

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
EXPORT, ANTEPRIMA, CONFERMA = privacy_export.A_EXPORT, ca.A_ANTEPRIMA, ca.A_CONFERMA
ANONIMIZZA, LIMITA = ca.A_ANONIMIZZA, ca.A_LIMITA
MOTIVO = "richiesta_interessato"


@pytest.fixture(scope="module", autouse=True)
def _pulizia_finale(env: Env) -> Iterator[None]:
    yield
    amb.svuota_conservazione_di_prova(env.owner)
    pa.svuota_privacy_di_prova(env.owner)  # toglie anche le anteprime (il downgrade le rifiuta)


@pytest.fixture(autouse=True)
def _vuota(env: Env) -> Iterator[None]:
    env.audit.eventi.clear()
    env.orologio.ora = T0
    yield
    env.orologio.ora = T0


def delega(env: Env, az: Azienda, a: uuid.UUID, d: uuid.UUID, *sedi: uuid.UUID) -> None:
    with come(env.owner, az.id) as c:
        for s in sedi or (az.s1,):
            c.execute(
                "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by) "
                "VALUES (%s, %s, 'gdpr', %s, %s)",
                (az.id, a, s, d),
            )


def revoca_delega(env: Env, az: Azienda, a: uuid.UUID, d: uuid.UUID) -> None:
    with come(env.owner, az.id) as c:
        c.execute(
            "UPDATE delegation SET revoked_at = now(), revoked_by = %s WHERE account_id = %s "
            "AND revoked_at IS NULL",
            (d, a),
        )


def mondo(
    env: Env,
) -> tuple[Azienda, uuid.UUID, dict[str, str], uuid.UUID, dict[str, str], uuid.UUID, pa.Dati]:
    """Azienda con Direzione (S1+S2), Amministrativo con delega gdpr su S1 (ambito S1+S2) e un operatore su
    S1 con dati personali e righe collegate."""
    az = env.azienda()
    d, hd = env.utente(az, D, [az.s1, az.s2])
    a, ha = env.utente(az, A, [az.s1, az.s2])
    delega(env, az, a, d)
    o, _ = env.utente(az, O, [az.s1])
    return az, d, hd, a, ha, o, pa.popola(env.owner, az, o)


def url(az: Azienda | uuid.UUID, *parti: Any) -> str:
    tenant = az.id if isinstance(az, Azienda) else az
    return "/".join([f"/api/v1/tenants/{tenant}/privacy", *map(str, parti)])


def esporta(env: Env, az: Azienda | uuid.UUID, h: dict[str, str], bersaglio: Any, scopo: str = MOTIVO) -> Any:
    return env.client.post(
        url(az, "exports"), headers=h, json={"account_id": str(bersaglio), "purpose_code": scopo}
    )


def anteprima(
    env: Env, az: Azienda | uuid.UUID, h: dict[str, str], bersaglio: Any, azione: str = "anonimizza"
) -> Any:
    return env.client.post(
        url(az, "actions", "preview"),
        headers=h,
        json={"account_id": str(bersaglio), "action": azione, "reason_code": MOTIVO},
    )


def conferma(env: Env, az: Azienda | uuid.UUID, h: dict[str, str], anteprima_id: Any) -> Any:
    return env.client.post(url(az, "actions", anteprima_id, "confirm"), headers=h)


def stato(env: Env, az: Azienda, account_id: uuid.UUID) -> tuple[Any, ...]:
    r = riga(
        env.owner,
        az,
        "SELECT username_normalized, display_name, status, privacy_state, version FROM account WHERE id = %s",
        account_id,
    )
    assert r is not None
    return r


def codici(env: Env, *azioni: str) -> list[tuple[str, str, str]]:
    return [
        (e.action_code, e.outcome, e.reason_code)
        for e in env.audit.eventi
        if not azioni or e.action_code in azioni
    ]


def anteprime(env: Env, az: Azienda) -> list[tuple[Any, ...]]:
    return righe(
        env.owner,
        az,
        "SELECT actor_id, target_id, action, consumed_at IS NOT NULL FROM privacy_action_preview",
    )


# --- Esportazione ------------------------------------------------------------------------------------------


def test_la_direzione_esporta_i_dati_dell_account_senza_salvarli_e_con_audit(env: Env) -> None:
    az, d, hd, _, _, o, dati = mondo(env)
    # un evento di stato con autore e nota di un TERZO (la Direzione): non deve uscire
    with come(env.owner, az.id) as c:
        c.execute(
            "INSERT INTO account_status_event (tenant_id, account_id, from_status, to_status, reason_code, "
            "reason_note, actor_account_id, recorded_at, correlation_id) VALUES "
            "(%s, %s, 'attivo', 'sospeso', 'verifica_dati', 'nota su un terzo xyz987', %s, %s, "
            "'corr-terzo-0001')",
            (az.id, o, d, T0),
        )
    altro, _ = env.utente(az, O, [az.s1])
    r = esporta(env, az, hd, o)
    assert r.status_code == 200, r.text
    assert r.headers["Cache-Control"] == "no-store" and r.headers["Pragma"] == "no-cache"
    corpo = r.json()
    assert corpo["format_version"] == "1" and corpo["purpose_code"] == MOTIVO
    assert corpo["account"]["id"] == str(o)
    assert (corpo["account"]["username"], corpo["account"]["display_name"], corpo["account"]["email"]) == (
        dati.username,
        dati.nome,
        dati.email,
    )
    assert [s["id"] for s in corpo["sites"]] == [str(az.s1)]
    assert {e["reason_code"] for e in corpo["status_events"]} == {"verifica_dati"}
    testo = r.text
    # nessun dato di terzi: la nota libera, l'autore dell'evento (la Direzione), altri account
    for terzo in ("nota su un terzo xyz987", dati.nota, str(d), str(altro), str(az.s2)):
        assert terzo not in testo
    # mai salvato: nessuna riga nuova in nessuna colonna di testo con i valori esportati, a parte l'account
    assert {t for t, _, _ in pa.residui(env.owner, [dati.email])} == {"account", "auth_challenge"}
    assert codici(env, EXPORT) == [(EXPORT, "consentito", MOTIVO)]
    e = next(e for e in env.audit.eventi if e.action_code == EXPORT)
    assert e.action_code.startswith(avvisi.PREFISSO_EXPORT)
    assert (e.actor_ref, e.target_ref, e.target_type, e.object_code) == (
        d,
        o,
        "account",
        "gdpr.ricerca_export",
    )
    assert (e.scope_site_id, e.attore_verificato) == (az.s1, True)


def test_l_amministrativo_delegato_esporta_in_sede_e_non_oltre(env: Env) -> None:
    az, d, hd, _a, ha, o, dati = mondo(env)
    r = esporta(env, az, ha, o)  # positivo: sede delegata (S1)
    assert r.status_code == 200 and r.json()["account"]["username"] == dati.username
    assert r.headers["Cache-Control"] == "no-store"
    o2, _ = env.utente(az, O, [az.s2])  # S2: nell'ambito dell'A ma senza delega
    o12, _ = env.utente(az, O, [az.s1, az.s2])  # una sede delegata e una no: nessun accesso parziale
    a_solo_s1, ha1 = env.utente(az, A, [az.s1])
    delega(env, az, a_solo_s1, d)
    for bersaglio in (o2, o12):
        assert esporta(env, az, ha, bersaglio).status_code == 403
    assert (
        esporta(env, az, ha1, o2).status_code == 404
    )  # nessuna sede in comune: non esiste (come la Direzione)
    assert esporta(env, az, ha1, o12).status_code == 403  # ambito insufficiente
    assert esporta(env, az, hd, o2).status_code == 200  # la Direzione si
    negati = {(m) for _, esito, m in codici(env, EXPORT) if esito == "negato"}
    assert negati == {"permesso_negato", "ambito_insufficiente", "bersaglio_fuori_ambito"}
    # nessun dato fuori sede e uscito: il corpo del rifiuto non ha dati dell'account
    rifiuto = esporta(env, az, ha, o2)
    assert rifiuto.status_code == 403 and "account" not in rifiuto.json()


def test_i_divieti_dec_51_e_di_ruolo_valgono_anche_per_l_esportazione(env: Env) -> None:
    az, d, hd, a, ha, o, _ = mondo(env)
    _a_senza, h_senza = env.utente(az, A, [az.s1, az.s2])  # nessuna delega
    _o_attore, h_o = env.utente(az, O, [az.s1])
    d2, _ = env.utente(az, D, [az.s1])
    for chi, h, bersaglio, atteso in (
        ("A senza delega", h_senza, o, "permesso_negato"),
        ("O", h_o, o, "ruolo_non_consentito"),
        ("A sul proprio account", ha, a, "auto_gestione"),
        ("A sulla Direzione", ha, d2, "direzione_non_delegabile"),
        ("D sul proprio account", hd, d, "auto_gestione"),
    ):
        env.audit.eventi.clear()
        r = esporta(env, az, h, bersaglio)
        assert r.status_code == 403, (chi, r.text)
        assert codici(env, EXPORT) == [(EXPORT, "negato", atteso)], chi
    # controllo positivo: gli stessi attori nei casi ammessi
    assert esporta(env, az, ha, o).status_code == 200
    assert esporta(env, az, hd, d2).status_code == 200  # la Direzione esporta anche un'altra Direzione


def test_corpo_non_valido_e_azienda_diversa(env: Env) -> None:
    az, _d, hd, _a, _ha, o, _ = mondo(env)
    altra = env.azienda()
    _d_altra, h_altra = env.utente(altra, D, [altra.s1])
    o_altra, _ = env.utente(altra, O, [altra.s1])
    for corpo in (
        {"account_id": str(o)},  # scopo obbligatorio
        {"account_id": str(o), "purpose_code": "libero"},  # elenco chiuso
        {"account_id": str(o), "purpose_code": MOTIVO, "extra": 1},
        {"account_id": "non-un-uuid", "purpose_code": MOTIVO},
    ):
        assert env.client.post(url(az, "exports"), headers=hd, json=corpo).status_code == 422
    assert esporta(env, az, hd, o).status_code == 200
    assert esporta(env, az, hd, o_altra).status_code == 404  # un account di un'altra azienda non esiste
    assert esporta(env, altra, hd, o).status_code == 404  # azienda del percorso diversa dall'identita
    assert esporta(env, az, h_altra, o).status_code == 404
    assert esporta(env, altra, h_altra, o_altra).status_code == 200


def test_tre_esportazioni_in_un_ora_fanno_scattare_l_alert_reale_e_non_bloccano(env: Env) -> None:
    az, d, hd, a, ha, o, _ = mondo(env)

    def avviso() -> tuple[Any, ...] | None:
        return riga(
            env.owner,
            az,
            "SELECT severity, occurrences, state FROM security_alert WHERE rule_code = 'export_anomalo' "
            "AND subject_ref = %s",
            a,
        )

    for _ in range(2):
        assert esporta(env, az, ha, o).status_code == 200
    assert avviso() is None
    assert (
        esporta(env, az, ha, o).status_code == 200
    )  # la terza: l'avviso arriva davvero (nessuna simulazione)
    assert avviso() == ("media", 1, "aperto")
    assert esporta(env, az, ha, o).status_code == 200  # nessun blocco: la quarta riesce e conta
    assert avviso() == ("media", 2, "aperto")
    assert esporta(env, az, hd, o).status_code == 200  # un altro attore non ha nulla
    assert riga(env.owner, az, "SELECT count(*) FROM security_alert WHERE subject_ref = %s", d) == (0,)
    # l'Amministrativo non vede l'avviso ne l'audit: solo la Direzione (SEC-POL-019)
    assert env.client.get(f"/api/v1/tenants/{az.id}/security/alerts", headers=ha).status_code == 403
    assert env.client.get(f"/api/v1/tenants/{az.id}/security/audit", headers=ha).status_code == 403
    assert env.client.get(f"/api/v1/tenants/{az.id}/security/alerts", headers=hd).status_code == 200


def test_due_esportazioni_concorrenti_al_limite_non_perdono_l_avviso(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R2b: con 1 esportazione gia fatta, due richieste dello stesso attore insieme arrivano a 3. Senza il
    lock per attore entrambe contano 2 (l'altra non e ancora visibile) e l'avviso non nasce mai."""
    az, _d, _hd, a, ha, o, _ = mondo(env)
    assert esporta(env, az, ha, o).status_code == 200
    reale = env.audit.reale
    assert reale is not None
    registra_reale = reale.registra

    class Lento:
        """Allarga la finestra: dopo l'INSERT dell'evento (e il conteggio) tiene aperta la transazione."""

        async def registra(self, evento: Any, conn: Any = None) -> None:
            await registra_reale(evento, conn)
            if evento.action_code.startswith(avvisi.PREFISSO_EXPORT):
                await asyncio.sleep(0.6)

    monkeypatch.setattr(env.audit, "reale", Lento())
    barriera = threading.Barrier(2, timeout=10)

    def uno() -> int:
        barriera.wait()
        return int(esporta(env, az, ha, o).status_code)

    with ThreadPoolExecutor(2) as pool:
        esiti = [f.result(timeout=60) for f in [pool.submit(uno), pool.submit(uno)]]
    assert esiti == [200, 200]
    avvisi_ = righe(
        env.owner,
        az,
        "SELECT occurrences FROM security_alert WHERE rule_code = 'export_anomalo' AND subject_ref = %s",
        a,
    )
    assert avvisi_ == [(1,)]  # una sola volta, e nessun mancato avviso
    assert riga(
        env.owner,
        az,
        "SELECT count(*) FROM security_audit_event WHERE action_code = %s AND actor_ref = %s",
        EXPORT,
        a,
    ) == (3,)


# --- Anteprima e conferma ---------------------------------------------------------------------------------


def test_la_direzione_anteprima_e_conferma_con_la_stessa_funzione_di_dominio(env: Env) -> None:
    az, d, hd, _, _, o, dati = mondo(env)
    prima = stato(env, az, o)
    r = anteprima(env, az, hd, o)
    assert r.status_code == 201, r.text
    p = r.json()
    assert r.headers["Cache-Control"] == "no-store"
    assert (p["account_id"], p["action"], p["reason_code"], p["target_version"]) == (
        str(o),
        "anonimizza",
        MOTIVO,
        prima[4],
    )
    assert p["effects"]["irreversible"] is True and p["effects"]["site_ids"] == [str(az.s1)]
    assert p["effects"]["active_sessions"] == 2 and p["effects"]["active_devices"] == 1
    assert stato(env, az, o) == prima  # nessun effetto in anteprima
    assert righe(env.owner, az, "SELECT count(*) FROM deletion_reconciliation_marker") == [(0,)]
    r = conferma(env, az, hd, p["preview_id"])
    assert r.status_code == 200, r.text
    assert r.json() == {
        "account_id": str(o),
        "privacy_state": "anonimizzato",
        "status": "disattivato",
        "version": prima[4] + 1,
        "applied": True,
    }
    assert stato(env, az, o)[1] == "Account anonimizzato"
    assert pa.residui(env.owner, [dati.username, dati.nome, dati.etichetta]) == []
    assert codici(env, ANTEPRIMA, ANONIMIZZA) == [
        (ANTEPRIMA, "consentito", MOTIVO),
        (ANONIMIZZA, "consentito", MOTIVO),
    ]
    assert anteprime(env, az) == [(d, o, "anonimizza", True)]


def test_l_amministrativo_delegato_limita_e_anonimizza_con_audit_a_suo_nome(env: Env) -> None:
    az, _d, _hd, a, ha, o, dati = mondo(env)
    o2, _ = env.utente(az, O, [az.s1])
    p = anteprima(env, az, ha, o, "limita")
    assert p.status_code == 201, p.text
    assert stato(env, az, o)[3] == "normale"
    r = conferma(env, az, ha, p.json()["preview_id"])
    assert r.status_code == 200 and r.json()["privacy_state"] == "limitato" and r.json()["applied"] is True
    assert stato(env, az, o)[2:4] == ("sospeso", "limitato")
    p2 = anteprima(env, az, ha, o2)
    r2 = conferma(env, az, ha, p2.json()["preview_id"])
    assert r2.status_code == 200 and r2.json()["privacy_state"] == "anonimizzato"
    assert pa.residui(env.owner, [dati.username]) != []  # la limitazione non cancella nulla
    e = [e for e in env.audit.eventi if e.action_code in (LIMITA, ANONIMIZZA) and e.outcome == "consentito"]
    assert [(x.action_code, x.actor_ref, x.target_ref, x.object_code) for x in e] == [
        (LIMITA, a, o, "gdpr.rettifica_limitazione"),
        (ANONIMIZZA, a, o2, "gdpr.cancellazione"),
    ]
    assert all(x.scope_site_id == az.s1 and x.reason_code == MOTIVO for x in e)
    # la Direzione e la sola a leggere l'audit; l'A delegato no, nemmeno dopo aver agito (SEC-POL-019)
    assert env.client.get(f"/api/v1/tenants/{az.id}/security/audit", headers=ha).status_code == 403
    assert env.client.get(f"/api/v1/tenants/{az.id}/security/alerts", headers=ha).status_code == 403


def test_l_anteprima_di_un_account_gia_anonimizzato_e_rifiutata(env: Env) -> None:
    az, _d, hd, _a, ha, o, _ = mondo(env)
    p = anteprima(env, az, ha, o)
    assert conferma(env, az, ha, p.json()["preview_id"]).status_code == 200
    prima = len(anteprime(env, az))
    for h in (ha, hd):  # delegato e Direzione, per entrambe le azioni
        for azione in ("anonimizza", "limita"):
            r = anteprima(env, az, h, o, azione)
            assert r.status_code == 409, (azione, r.text)
            assert codici(env, ANTEPRIMA)[-1] == (ANTEPRIMA, "negato", "gia_anonimizzato")  # codice esplicito
    assert len(anteprime(env, az)) == prima  # nessuna anteprima creata


def test_l_anteprima_e_monouso_la_seconda_conferma_e_409(env: Env) -> None:
    az, _d, _hd, _a, ha, o, _ = mondo(env)
    pid = anteprima(env, az, ha, o, "limita").json()["preview_id"]
    assert conferma(env, az, ha, pid).status_code == 200
    versione = stato(env, az, o)[4]
    env.audit.eventi.clear()
    r = conferma(env, az, ha, pid)
    assert r.status_code == 409
    assert stato(env, az, o)[4] == versione
    assert codici(env) == [(CONFERMA, "negato", "anteprima_consumata")]


def test_conferme_concorrenti_della_stessa_anteprima_una_sola_passa(env: Env) -> None:
    az, _d, _hd, _a, ha, o, _ = mondo(env)
    pid = anteprima(env, az, ha, o).json()["preview_id"]
    barriera = threading.Barrier(2, timeout=10)

    def una() -> int:
        barriera.wait()
        return int(conferma(env, az, ha, pid).status_code)

    with ThreadPoolExecutor(2) as pool:
        esiti = sorted(f.result(timeout=60) for f in [pool.submit(una), pool.submit(una)])
    assert esiti == [200, 409]
    assert riga(
        env.owner, az, "SELECT count(*) FROM security_audit_event WHERE action_code = %s", ANONIMIZZA
    ) == (1,)


def test_l_anteprima_scade_dopo_15_minuti(env: Env) -> None:
    az, _d, _hd, _a, ha, o, _ = mondo(env)
    o2, _ = env.utente(az, O, [az.s1])
    scade = anteprima(env, az, ha, o2, "limita")
    env.orologio.ora = T0 + timedelta(minutes=14, seconds=59)
    assert conferma(env, az, ha, scade.json()["preview_id"]).status_code == 200  # positivo: ancora valida
    env.orologio.ora = T0
    pid = anteprima(env, az, ha, o).json()
    assert pid["expires_at"].startswith("2030-01-07T08:15:00")
    env.orologio.ora = T0 + timedelta(minutes=15)
    prima = stato(env, az, o)
    env.audit.eventi.clear()
    r = conferma(env, az, ha, pid["preview_id"])
    assert r.status_code == 409  # PROVVISORIO: 409 `anteprima_scaduta` (non 410)
    assert stato(env, az, o) == prima
    assert codici(env) == [(CONFERMA, "negato", "anteprima_scaduta")]
    assert (False,) == righe(
        env.owner,
        az,
        "SELECT consumed_at IS NOT NULL FROM privacy_action_preview WHERE id = %s",
        pid["preview_id"],
    )[0]


def test_l_anteprima_e_legata_all_attore_e_all_azienda(env: Env) -> None:
    az, d, hd, a, ha, o, _ = mondo(env)
    a2, ha2 = env.utente(az, A, [az.s1, az.s2])
    delega(env, az, a2, d)
    _d2, hd2 = env.utente(az, D, [az.s1, az.s2])
    pid = anteprima(env, az, ha, o).json()["preview_id"]
    prima = stato(env, az, o)
    for chi, h in (("altro A delegato", ha2), ("Direzione", hd), ("altra Direzione", hd2)):
        env.audit.eventi.clear()
        r = conferma(env, az, h, pid)
        assert r.status_code == 404, (chi, r.text)
        assert codici(env) == [(CONFERMA, "negato", "anteprima_non_trovata")]
    assert stato(env, az, o) == prima and anteprime(env, az) == [(a, o, "anonimizza", False)]
    altra = env.azienda()
    _, h_altra = env.utente(altra, D, [altra.s1])
    assert conferma(env, altra, h_altra, pid).status_code == 404  # un'altra azienda non la vede
    assert conferma(env, az, h_altra, pid).status_code == 404  # identita e percorso discordi
    assert conferma(env, az, ha, pid).status_code == 200  # positivo: solo chi l'ha chiesta


def test_una_delega_revocata_fra_anteprima_e_conferma_non_produce_effetti(env: Env) -> None:
    az, d, _hd, a, ha, o, _dati = mondo(env)
    pid = anteprima(env, az, ha, o).json()["preview_id"]
    prima = stato(env, az, o)
    revoca_delega(env, az, a, d)
    env.audit.eventi.clear()
    r = conferma(env, az, ha, pid)
    assert r.status_code == 403
    assert stato(env, az, o) == prima
    assert righe(env.owner, az, "SELECT count(*) FROM deletion_reconciliation_marker") == [(0,)]
    assert codici(env) == [(CONFERMA, "negato", "permesso_negato")]
    assert anteprime(env, az) == [
        (a, o, "anonimizza", False)
    ]  # non consumata: nessun effetto, nessuna perdita
    assert esporta(env, az, ha, o).status_code == 403  # e nemmeno nuove esportazioni
    assert anteprima(env, az, ha, o).status_code == 403
    # revoca di UNA delega su due sedi: la sede del bersaglio non e piu coperta
    o2, _ = env.utente(az, O, [az.s2])
    delega(env, az, a, d, az.s1, az.s2)
    pid2 = anteprima(env, az, ha, o2).json()["preview_id"]
    with come(env.owner, az.id) as c:
        c.execute(
            "UPDATE delegation SET revoked_at = now(), revoked_by = %s WHERE account_id = %s "
            "AND site_id = %s AND revoked_at IS NULL",
            (d, a, az.s2),
        )
    assert conferma(env, az, ha, pid2).status_code == 403
    assert stato(env, az, o2)[3] == "normale"
    assert conferma(env, az, ha, pid).status_code == 200  # positivo: S1 e ancora delegata e l'anteprima vale


def test_la_delega_revocata_nella_gara_e_fermata_dal_database(
    env: Env, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La delega e valida quando l'applicazione controlla e revocata prima della scrittura: il trigger
    dell'account (seconda barriera) rifiuta; risposta 403, nessun effetto, anteprima non consumata."""
    az, d, _hd, a, ha, o, _ = mondo(env)
    pid = anteprima(env, az, ha, o).json()["preview_id"]
    originale = ca.ServizioCancellazioneAccount._applica_sincrono

    async def dopo_la_revoca(self: Any, conn: Any, *args: Any, **kw: Any) -> Any:
        revoca_delega(env, az, a, d)  # committata da un'altra connessione prima della nostra UPDATE
        return await originale(self, conn, *args, **kw)

    monkeypatch.setattr(ca.ServizioCancellazioneAccount, "_applica_sincrono", dopo_la_revoca)
    prima = stato(env, az, o)
    r = conferma(env, az, ha, pid)
    assert r.status_code == 403, r.text
    assert stato(env, az, o) == prima
    assert anteprime(env, az) == [(a, o, "anonimizza", False)]


def test_i_divieti_valgono_anche_per_anteprima_e_conferma(env: Env) -> None:
    az, d, hd, a, ha, o, _ = mondo(env)
    a_senza, h_senza = env.utente(az, A, [az.s1, az.s2])
    o_att, h_o = env.utente(az, O, [az.s1])
    d2, _ = env.utente(az, D, [az.s1])
    for chi, h, bersaglio, atteso in (
        ("A senza delega", h_senza, o, "permesso_negato"),
        ("O", h_o, o, "ruolo_non_consentito"),
        ("A sul proprio account", ha, a, "auto_gestione"),
        ("A sulla Direzione", ha, d2, "direzione_non_delegabile"),
        ("D sul proprio account", hd, d, "auto_gestione"),
    ):
        for azione in ("anonimizza", "limita"):
            env.audit.eventi.clear()
            assert anteprima(env, az, h, bersaglio, azione).status_code == 403, (chi, azione)
            assert codici(env, ANTEPRIMA) == [(ANTEPRIMA, "negato", atteso)], chi
    assert anteprime(env, az) == []
    # conferma di un'anteprima FALSA o superata (inserita dal proprietario): ricontrollata alla conferma
    scadenza = T0 + timedelta(minutes=10)
    falsi = []
    for attore, bersaglio, atteso in ((a, a, "auto_gestione"), (a, d2, "direzione_non_delegabile"),
                                      (a_senza, o, "permesso_negato")):  # fmt: skip
        falsi.append((_inserisci_anteprima(env, az, attore, bersaglio, scadenza), atteso))
    h_per = {a: ha, a_senza: h_senza}
    for (pid, atteso), attore in zip(falsi, (a, a, a_senza), strict=True):
        env.audit.eventi.clear()
        assert conferma(env, az, h_per[attore], pid).status_code == 403
        assert codici(env, CONFERMA) == [(CONFERMA, "negato", atteso)]
    assert stato(env, az, a)[3] == stato(env, az, d2)[3] == "normale"
    # l'Operatore non confermerebbe nemmeno un'anteprima a suo nome (inserita dal proprietario)
    pid_o = _inserisci_anteprima(env, az, o_att, o, scadenza)
    r = conferma(env, az, h_o, pid_o)
    assert r.status_code == 403 and codici(env, CONFERMA)[-1] == (CONFERMA, "negato", "ruolo_non_consentito")
    assert [e.object_code for e in env.audit.eventi if e.action_code == CONFERMA][-1] == "privacy.azione"
    # controllo positivo: la Direzione su un altro account, e l'A delegato su un operatore
    assert conferma(env, az, hd, anteprima(env, az, hd, o, "limita").json()["preview_id"]).status_code == 200


def _inserisci_anteprima(
    env: Env, az: Azienda, attore: uuid.UUID, bersaglio: uuid.UUID, scade: Any
) -> uuid.UUID:
    pid = uuid.uuid4()
    with come(env.owner, az.id) as c:
        c.execute(
            "INSERT INTO privacy_action_preview (id, tenant_id, actor_id, target_id, action, reason_code, "
            "target_version, created_at, expires_at) VALUES (%s, %s, %s, %s, 'anonimizza', %s, 1, %s, %s)",
            (pid, az.id, attore, bersaglio, MOTIVO, T0, scade),
        )
    return pid


def test_blocco_legale_anteprima_e_conferma(env: Env) -> None:
    az, d, _hd, a, ha, o, _ = mondo(env)
    o2, _ = env.utente(az, O, [az.s1])
    amb.blocco(env.owner, az.id, "audit_sicurezza", o, d)
    prima = stato(env, az, o)
    assert anteprima(env, az, ha, o).status_code == 409
    assert codici(env, ANTEPRIMA) == [(ANTEPRIMA, "negato", "blocco_legale_attivo")]
    assert anteprima(env, az, ha, o, "limita").status_code == 201  # la limitazione non cancella nulla
    # blocco imposto FRA anteprima e conferma: la conferma lo ricontrolla
    pid = anteprima(env, az, ha, o2).json()["preview_id"]
    amb.blocco(env.owner, az.id, "storico_operativo", o2, d)
    env.audit.eventi.clear()
    assert conferma(env, az, ha, pid).status_code == 409
    assert codici(env, CONFERMA) == [(CONFERMA, "negato", "blocco_legale_attivo")]
    assert stato(env, az, o) == prima and stato(env, az, o2)[3] == "normale"
    assert sorted(anteprime(env, az)) == sorted([(a, o, "limita", False), (a, o2, "anonimizza", False)])


def test_la_versione_cambiata_dopo_l_anteprima_blocca_la_conferma(env: Env) -> None:
    az, _d, _hd, _a, ha, o, _ = mondo(env)
    pid = anteprima(env, az, ha, o).json()["preview_id"]
    with come(env.owner, az.id) as c:
        c.execute("UPDATE account SET version = version + 1 WHERE id = %s", (o,))
    prima = stato(env, az, o)
    assert conferma(env, az, ha, pid).status_code == 412
    assert stato(env, az, o) == prima
    assert conferma(env, az, ha, anteprima(env, az, ha, o).json()["preview_id"]).status_code == 200


def test_azienda_diversa_e_corpo_non_valido_per_anteprima(env: Env) -> None:
    az, _d, hd, _a, _ha, o, _ = mondo(env)
    altra = env.azienda()
    _, h_altra = env.utente(altra, D, [altra.s1])
    o_altra, _ = env.utente(altra, O, [altra.s1])
    assert anteprima(env, az, hd, o_altra).status_code == 404
    assert anteprima(env, altra, hd, o).status_code == 404
    assert anteprima(env, az, h_altra, o).status_code == 404
    for corpo in (
        {"account_id": str(o), "action": "cancella", "reason_code": MOTIVO},
        {"account_id": str(o), "action": "limita", "reason_code": "libero"},
        {"account_id": str(o), "action": "limita"},
        {"account_id": str(o), "action": "limita", "reason_code": MOTIVO, "extra": 1},
    ):
        assert env.client.post(url(az, "actions", "preview"), headers=hd, json=corpo).status_code == 422
    assert righe(env.owner, az, "SELECT count(*) FROM privacy_action_preview") == [(0,)]
    assert env.client.post(url(az, "actions", "non-un-uuid", "confirm"), headers=hd).status_code == 422
    assert conferma(env, az, hd, uuid.uuid4()).status_code == 404


def test_le_rotte_della_direzione_restano_riservate_alla_direzione(env: Env) -> None:
    """La delega passa solo da anteprima e conferma: le rotte dirette di W-HIS-002 restano della Direzione."""
    az, _d, _hd, _a, ha, o, _ = mondo(env)
    r = env.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{o}/anonymize",
        headers={**ha, **env.se(az, o)},
        json={"reason_code": MOTIVO},
    )
    assert r.status_code == 403
    assert stato(env, az, o)[3] == "normale"


def test_nessun_dato_personale_in_audit_e_log(env: Env, capsys: pytest.CaptureFixture[str]) -> None:
    az, _d, _hd, a, ha, o, dati = mondo(env)
    o2, _ = env.utente(az, O, [az.s1])
    with structlog.testing.capture_logs() as log:
        assert esporta(env, az, ha, o).status_code == 200
        assert esporta(env, az, ha, a).status_code == 403
        pid = anteprima(env, az, ha, o, "limita").json()["preview_id"]
        assert conferma(env, az, ha, pid).status_code == 200
        assert conferma(env, az, ha, pid).status_code == 409
        pid2 = anteprima(env, az, ha, o2).json()["preview_id"]
        assert conferma(env, az, ha, pid2).status_code == 200
    valori = [dati.username, dati.nome, dati.email, dati.nota, dati.etichetta]
    visti = capsys.readouterr()
    testo = json.dumps([e.__dict__ for e in env.audit.eventi], default=str) + json.dumps(log, default=str)
    testo += visti.out + visti.err
    for v in valori:
        assert v.lower() not in testo.lower()
    for tabella in ("security_audit_event", "privacy_action_preview"):
        for v in valori:
            n = riga(
                env.owner,
                az,
                f"SELECT count(*) FROM {tabella} WHERE {tabella}::text ILIKE %s",  # noqa: S608
                f"%{v}%",
            )
            assert n == (0,), (tabella, v)
