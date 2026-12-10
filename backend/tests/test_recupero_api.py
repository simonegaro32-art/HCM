"""Recupero dell'accesso end to end (W-SEC-005; REQ-SEC-005, CA-SEC-005-01, TV-SEC-005; DEC-38; HCM-04 SV-11).

API vera, ruolo applicativo reale, posta finta (DEC-27): il token si legge solo dal messaggio finto.
Criteri di TV-SEC-005 (HCM-14:480): link usato una volta e il secondo uso rifiutato; il recupero non
riattiva un account sospeso; con TOTP attivo il recupero via email non salta il secondo fattore; reset fuori
ambito negato. Ogni prova negativa ha il suo controllo positivo. Solo dati sintetici.
"""

# ruff: noqa: F811

from __future__ import annotations

import base64
import uuid
from typing import Any

import pytest

from hcm_backend import identita, totp
from tests.account_ambiente import Azienda
from tests.auth_ambiente import PWD, PWD_2, utente
from tests.recupero_ambiente import (  # noqa: F401  (le fixture si importano per nome)
    VERIFICA_COMPLETE,
    VERIFICA_START,
    WEB,
    Rec,
    az,
    con_email,
    email_nuova,
    eventi,
    pulito,
    rec,
    scrivi,
    totp_diretto,
)

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
NUOVA = "Faro-Lontano-Brezza-73"  # password robusta di prova


def _codice(az: Azienda) -> str:
    return az.id.hex  # il codice azienda sintetico coincide con l'id esadecimale (account_ambiente)


def _segreto(config: dict[str, str]) -> bytes:
    s = config["secret"]
    return base64.b32decode(s + "=" * (-len(s) % 8))


def _attiva_totp(rec: Rec, az: Azienda, nome: str) -> bytes:
    """TOTP attivato con le API vere (setup + activate); restituisce il segreto per generare i codici."""
    corpo = rec.sessione(az, nome)
    h = rec.bearer(corpo)
    r = rec.client.post("/api/v1/me/totp/setup", headers=h)
    assert r.status_code == 200, r.text
    segreto = _segreto(r.json())
    rec.banco.avanza(seconds=30)
    r = rec.client.post(
        "/api/v1/me/totp/activate",
        headers=h,
        json={"current_password": PWD, "code": totp.codice(segreto, rec.banco.orologio())},
    )
    assert r.status_code == 200, r.text
    rec.banco.avanza(seconds=30)  # il prossimo codice e di un'altra finestra (niente riuso)
    return segreto


def _ticket_valido(rec: Rec, corpo: dict[str, Any]) -> bool:
    stato: int = rec.client.get("/api/v1/me", headers=rec.bearer(corpo)).status_code
    return stato != 401


# =============================== link monouso (CA-SEC-005-01, primo criterio) ===============================


def test_link_monouso_cambia_password_revoca_sessioni_e_non_apre_sessione(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    account_id, nome, email = rec.utente_con_email(az)
    vecchia = rec.sessione(az, nome)
    prima = rec.stato_account(az, account_id)

    r = rec.avvia(_codice(az), email)
    assert r.status_code == 202 and r.json() == {"status": "accepted"}
    token = rec.token(email)

    r = rec.completa(token, NUOVA)
    assert r.status_code == 200 and r.json() == {"status": "password_changed"}
    assert set(r.json()) == {"status"} and "ticket" not in r.text, "il recupero non apre una sessione"
    assert "set-cookie" not in {k.lower() for k in r.headers}

    dopo = rec.stato_account(az, account_id)
    assert dopo[0] == "attivo" and dopo[2] == prima[2] + 1, "auth_revision avanza"
    assert not _ticket_valido(rec, vecchia), "le sessioni precedenti cadono"
    assert rec.login(az, nome, PWD).status_code == 401, "la vecchia password non vale piu"
    assert rec.login(az, nome, NUOVA).status_code == 200

    # Secondo uso dello stesso link: rifiutato, nulla cambia.
    r = rec.completa(token, PWD_2)
    assert r.status_code == 401
    assert rec.login(az, nome, PWD_2).status_code == 401 and rec.login(az, nome, NUOVA).status_code == 200
    consumate = [s for s in rec.sfide(az, account_id, "recovery") if s[0] is not None]
    assert len(consumate) == 1

    esiti = [(e[0], e[1]) for e in eventi(rec.owner, az, "auth.recovery_complete")]
    assert ("consentito", None) in esiti and ("negato", "token_non_valido") in esiti


def test_nuova_richiesta_annulla_il_link_precedente_e_il_link_scade(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    _, nome, email = rec.utente_con_email(az)
    assert rec.avvia(_codice(az), email).status_code == 202
    primo = rec.token(email)
    assert rec.avvia(_codice(az), email).status_code == 202
    secondo = rec.token(email)
    assert primo != secondo
    assert rec.completa(primo, NUOVA).status_code == 401, "il link precedente e annullato"

    rec.banco.avanza(minutes=31)
    assert rec.completa(secondo, NUOVA).status_code == 401, "dopo 30 minuti il link scade"
    assert rec.login(az, nome, PWD).status_code == 200, "password invariata"

    assert rec.avvia(_codice(az), email).status_code == 202
    assert rec.completa(rec.token(email), NUOVA).status_code == 200, "controllo positivo"


def test_token_alterato_o_di_altra_azienda_401_uniforme(pulito: Rec) -> None:
    rec = pulito
    alfa, beta = rec.azienda(), rec.azienda()
    _, nome_a, email_a = rec.utente_con_email(alfa)
    _, nome_b, _ = rec.utente_con_email(beta)
    assert rec.avvia(_codice(alfa), email_a).status_code == 202
    token = rec.token(email_a)
    alterato = token[:-2] + ("AA" if token[-2:] != "AA" else "BB")
    r1 = rec.completa(alterato, NUOVA)
    r2 = rec.completa("x" * 86, NUOVA)
    assert r1.status_code == r2.status_code == 401
    assert r1.json()["code"] == r2.json()["code"]
    assert rec.login(alfa, nome_a, PWD).status_code == 200 and rec.login(beta, nome_b, PWD).status_code == 200
    assert rec.completa(token, NUOVA).status_code == 200, "il link intatto resta valido"


# =============================== risposta uniforme dell'avvio ===============================================


def test_avvio_sempre_202_uguale_e_email_solo_agli_idonei(pulito: Rec) -> None:
    rec = pulito
    alfa, beta = rec.azienda(), rec.azienda()
    _, _, email = rec.utente_con_email(alfa)
    sospeso_id, _ = utente(rec.owner, alfa, stato="sospeso")
    email_sospeso = con_email(rec.owner, alfa, sospeso_id)
    _, nome_senza = utente(rec.owner, alfa)  # nessuna email verificata

    casi = [
        (_codice(alfa), email),  # idoneo
        (_codice(alfa), email_nuova("ignota")),  # email sconosciuta
        (_codice(beta), email),  # email di un'altra azienda
        ("codice-inesistente", email),  # azienda ignota
        (_codice(alfa), email_sospeso),  # account sospeso
        (_codice(alfa), f"{nome_senza}@esempio.test"),  # account senza email verificata
    ]
    risposte = [rec.avvia(c, e) for c, e in casi]
    assert {r.status_code for r in risposte} == {202}
    assert {r.text for r in risposte} == {'{"status":"accepted"}'}
    assert len(rec.messaggi(email, "recupero")) == 1, "solo l'idoneo riceve il link"
    assert rec.messaggi(email_sospeso) == []
    assert len(rec.finta.per_destinatario(email)) == 1

    # Maiuscole e spazi nel codice e nell'email non cambiano l'esito.
    assert rec.avvia(f"  {_codice(alfa).upper()} ", f" {email.upper()} ").status_code == 202
    assert len(rec.messaggi(email, "recupero")) == 2

    # DEC-52: nessun tetto di invii per account (prima erano 3 l'ora); il quarto invio parte.
    assert rec.avvia(_codice(alfa), email).status_code == 202
    assert rec.avvia(_codice(alfa), email).status_code == 202
    assert len(rec.messaggi(email, "recupero")) == 4


def test_nessuna_email_ne_token_in_audit(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    _, _, email = rec.utente_con_email(az)
    rec.avvia(_codice(az), email)
    token = rec.token(email)
    rec.completa(token, NUOVA)
    rec.completa(token, NUOVA)
    testo = repr(rec.banco.audit.eventi) + repr(
        eventi(rec.owner, az, "auth.recovery_start") + eventi(rec.owner, az, "auth.recovery_complete")
    )
    assert email not in testo and token not in testo and NUOVA not in testo
    assert eventi(rec.owner, az, "auth.recovery_start"), "l'avvio e comunque registrato"


# =============================== account sospeso (secondo criterio) =======================================


def test_recupero_non_riattiva_un_sospeso(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    account_id, nome, email = rec.utente_con_email(az)
    assert rec.avvia(_codice(az), email).status_code == 202
    token = rec.token(email)
    # Sospeso dopo l'emissione del link: il link cade, lo stato resta sospeso, la password non cambia.
    scrivi(
        rec.owner,
        az,
        "UPDATE account SET status = 'sospeso', auth_revision = auth_revision + 1 WHERE id = %s",
        account_id,
    )
    assert rec.completa(token, NUOVA).status_code == 401
    assert rec.stato_account(az, account_id)[0] == "sospeso"
    # Una nuova richiesta da sospeso: 202 uniforme ma nessun messaggio.
    rec.finta.svuota()
    assert rec.avvia(_codice(az), email).status_code == 202
    assert rec.messaggi(email) == []
    # Riattivato dalla Direzione (fuori dal recupero): di nuovo idoneo; il recupero non tocca lo stato.
    scrivi(rec.owner, az, "UPDATE account SET status = 'attivo' WHERE id = %s", account_id)
    assert rec.avvia(_codice(az), email).status_code == 202
    assert rec.completa(rec.token(email), NUOVA).status_code == 200
    assert rec.stato_account(az, account_id)[0] == "attivo"
    assert rec.login(az, nome, NUOVA).status_code == 200


# =============================== secondo fattore (terzo criterio) ==========================================


def test_con_totp_attivo_il_recupero_chiede_il_codice(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    account_id, nome, email = rec.utente_con_email(az)
    segreto = _attiva_totp(rec, az, nome)
    assert rec.avvia(_codice(az), email).status_code == 202
    token = rec.token(email)

    r = rec.completa(token, NUOVA)
    assert r.status_code == 422
    assert r.json()["field_errors"] == [{"field": "totp_code", "code": "totp_richiesto"}]
    r = rec.completa(token, NUOVA, "000000")
    assert r.status_code == 401, "codice errato"
    assert rec.login(az, nome, NUOVA).status_code == 401, "password non cambiata senza secondo fattore"

    r = rec.completa(token, NUOVA, totp.codice(segreto, rec.banco.orologio()))
    assert r.status_code == 200, r.text
    # Il TOTP resta attivo: il login con la nuova password chiede ancora il secondo fattore.
    r = rec.login(az, nome, NUOVA)
    assert r.status_code == 200 and r.json()["status"] != "authenticated"
    assert rec.sfide(az, account_id, "recovery")[-1][1] >= 1, "il codice errato e contato"


def test_troppi_codici_errati_bruciano_il_link(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    _, nome, email = rec.utente_con_email(az)
    segreto = _attiva_totp(rec, az, nome)
    rec.avvia(_codice(az), email)
    token = rec.token(email)
    codici = [rec.completa(token, NUOVA, "000000").status_code for _ in range(6)]
    assert all(c in (401, 429) for c in codici), codici
    rec.banco.avanza(minutes=20)  # oltre l'eventuale attesa della limitazione, prima della scadenza
    r = rec.completa(token, NUOVA, totp.codice(segreto, rec.banco.orologio()))
    assert r.status_code == 401, "dopo i tentativi massimi il link non vale piu"


# =============================== reset del TOTP da parte di D/A (quarto criterio: ambito) =================


def _reset_totp(rec: Rec, az: Azienda, attore: dict[str, Any], bersaglio: uuid.UUID) -> Any:
    versione = rec.stato_account(az, bersaglio)[1]
    return rec.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{bersaglio}/reset-totp",
        headers={**rec.bearer(attore), "If-Match": f'"{versione}"'},
        json={"reason_code": "secondo_fattore_perso", "identity_verified": True},
    )


def test_reset_totp_fuori_ambito_negato_e_in_ambito_consentito(pulito: Rec) -> None:
    rec = pulito
    alfa, beta = rec.azienda(), rec.azienda()
    _, nome_d = utente(rec.owner, alfa, ruolo=D, sedi=[alfa.s1, alfa.s2])
    _, nome_a = utente(rec.owner, alfa, ruolo=A, sedi=[alfa.s1])
    _, nome_o = utente(rec.owner, alfa, ruolo=O, sedi=[alfa.s1])
    d, amm, op = rec.sessione(alfa, nome_d), rec.sessione(alfa, nome_a), rec.sessione(alfa, nome_o)

    in_s2, _, email_s2 = rec.utente_con_email(alfa, sedi=[alfa.s2])
    in_s1, _, email_s1 = rec.utente_con_email(alfa, sedi=[alfa.s1])
    estraneo, _ = utente(rec.owner, beta)
    for bersaglio in (in_s1, in_s2):
        totp_diretto(rec.app_dsn, alfa, bersaglio)
    totp_diretto(rec.app_dsn, beta, estraneo)

    # Fuori ambito: A su un account di un'altra sede, un operatore, la Direzione su un'altra azienda.
    assert _reset_totp(rec, alfa, amm, in_s2).status_code == 404, "fuori ambito: 404 uniforme"
    assert _reset_totp(rec, alfa, op, in_s1).status_code == 403
    r = rec.client.post(
        f"/api/v1/tenants/{beta.id}/accounts/{estraneo}/reset-totp",
        headers={**rec.bearer(d), "If-Match": '"1"'},
        json={"reason_code": "secondo_fattore_perso", "identity_verified": True},
    )
    assert r.status_code == 404
    # Se stessi: mai.
    me = utente(rec.owner, alfa, ruolo=D)
    sess_me = rec.sessione(alfa, me[1])
    totp_diretto(rec.app_dsn, alfa, me[0])
    assert _reset_totp(rec, alfa, sess_me, me[0]).status_code == 403
    # Senza dichiarazione d'identita: 422.
    r = rec.client.post(
        f"/api/v1/tenants/{alfa.id}/accounts/{in_s1}/reset-totp",
        headers={**rec.bearer(amm), "If-Match": f'"{rec.stato_account(alfa, in_s1)[1]}"'},
        json={"reason_code": "secondo_fattore_perso"},
    )
    assert r.status_code == 422
    assert rec.messaggi(email_s1) == [] and rec.messaggi(email_s2) == []

    # In ambito: A sulla sua sede, D su tutte. L'account resta nel suo stato, la revisione avanza e
    # all'email verificata arriva un avviso (senza link).
    prima = rec.stato_account(alfa, in_s1)
    r = _reset_totp(rec, alfa, amm, in_s1)
    assert r.status_code == 200, r.text
    dopo = rec.stato_account(alfa, in_s1)
    assert dopo[0] == prima[0] and dopo[2] == prima[2] + 1
    assert len(rec.finta.per_destinatario(email_s1)) == 1
    assert "#t=" not in rec.finta.per_destinatario(email_s1)[0].corpo
    assert _reset_totp(rec, alfa, amm, in_s1).status_code == 409, "gia senza TOTP"
    assert _reset_totp(rec, alfa, d, in_s2).status_code == 200

    esiti = [(e[0], e[1]) for e in eventi(rec.owner, alfa, "account.reset_totp")]
    assert esiti.count(("consentito", "secondo_fattore_perso")) == 2
    assert any(e[0] == "negato" for e in esiti)


def test_reset_totp_di_un_sospeso_lo_lascia_sospeso(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    _, nome_d = utente(rec.owner, az, ruolo=D, sedi=[az.s1, az.s2])
    d = rec.sessione(az, nome_d)
    sospeso, _ = utente(rec.owner, az, stato="sospeso")
    totp_diretto(rec.app_dsn, az, sospeso)
    assert _reset_totp(rec, az, d, sospeso).status_code == 200
    assert rec.stato_account(az, sospeso)[0] == "sospeso"
    disattivato, _ = utente(rec.owner, az, stato="disattivato")
    assert _reset_totp(rec, az, d, disattivato).status_code == 409


# =============================== verifica dell'email ======================================================


def test_verifica_email_poi_recupero_con_quell_indirizzo(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    account_id, nome = utente(rec.owner, az)
    sess = rec.sessione(az, nome)
    email = email_nuova("verifica")
    r = rec.client.post(
        VERIFICA_START, headers=rec.bearer(sess), json={"email": email, "current_password": PWD + "-errata"}
    )
    assert r.status_code == 403, "serve la password corrente"
    assert rec.finta.per_destinatario(email) == []
    r = rec.client.post(
        VERIFICA_START, headers=rec.bearer(sess), json={"email": email, "current_password": PWD}
    )
    assert r.status_code == 202
    assert rec.stato_account(az, account_id)[3] is None, "l'email conta solo dopo il link"
    assert rec.avvia(_codice(az), email).status_code == 202
    assert rec.messaggi(email, "recupero") == [], "non ancora verificata: nessun link di recupero"

    token = rec.token(email, "verifica")
    r = rec.client.post(VERIFICA_COMPLETE, json={"token": token})
    assert r.status_code == 200 and r.json() == {"status": "verified"}
    assert rec.stato_account(az, account_id)[3] == email
    assert rec.client.post(VERIFICA_COMPLETE, json={"token": token}).status_code == 401, "monouso"
    assert _ticket_valido(rec, sess), "la verifica non chiude le sessioni"

    assert rec.avvia(_codice(az), email).status_code == 202
    assert rec.completa(rec.token(email), NUOVA).status_code == 200


def test_client_web_con_origine_estranea_rifiutato(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    _, _, email = rec.utente_con_email(az)
    corpo = {"company_code": _codice(az), "email": email}
    r = rec.web.post("/api/v1/auth/recovery/start", json=corpo, headers={**WEB, "Origin": "https://altro"})
    assert r.status_code == 403 and rec.messaggi(email) == []
    r = rec.web.post("/api/v1/auth/recovery/start", json=corpo, headers=WEB)
    assert r.status_code == 202 and len(rec.messaggi(email)) == 1


# =============================== prove aggiunte dopo la revisione indipendente ============================


def _eccezioni(rec: Rec, az: Azienda, d: dict[str, Any], bersaglio: uuid.UUID, voci: list[Any]) -> None:
    versione = rec.stato_account(az, bersaglio)[1]
    r = rec.client.put(
        f"/api/v1/tenants/{az.id}/accounts/{bersaglio}/permission-exceptions",
        headers={**rec.bearer(d), "If-Match": f'"{versione}"'},
        json={"exceptions": voci},
    )
    assert r.status_code == 200, r.text


def _deny(chiave: str, sede: uuid.UUID | None) -> dict[str, Any]:
    return {"permission_key": chiave, "site_id": str(sede) if sede else None, "effect": "deny"}


def test_reset_totp_limiti_di_ruolo_azienda_e_deny(pulito: Rec) -> None:
    rec = pulito
    alfa, beta = rec.azienda(), rec.azienda()
    sedi = [alfa.s1, alfa.s2]
    _, nome_d = utente(rec.owner, alfa, ruolo=D, sedi=sedi)
    d = rec.sessione(alfa, nome_d)
    amm_id, nome_a = utente(rec.owner, alfa, ruolo=A, sedi=[alfa.s1])
    altra_d, _ = utente(rec.owner, alfa, ruolo=D, sedi=sedi)
    op, _ = utente(rec.owner, alfa, sedi=[alfa.s1])
    estraneo, _ = utente(rec.owner, beta)
    for b in (altra_d, op):
        totp_diretto(rec.app_dsn, alfa, b)
    totp_diretto(rec.app_dsn, beta, estraneo)

    # A -> D: per A la Direzione non e gestibile (404 uniforme, come il reset della password).
    assert _reset_totp(rec, alfa, rec.sessione(alfa, nome_a), altra_d).status_code == 404
    # Account di un'altra azienda sotto il proprio percorso: 404, nessun effetto.
    r = rec.client.post(
        f"/api/v1/tenants/{alfa.id}/accounts/{estraneo}/reset-totp",
        headers={**rec.bearer(d), "If-Match": '"1"'},
        json={"reason_code": "secondo_fattore_perso", "identity_verified": True},
    )
    assert r.status_code == 404
    # A con deny su `secondo_fattore.reset`: 403, poi senza deny consentito.
    _eccezioni(rec, alfa, d, amm_id, [_deny("secondo_fattore.reset", alfa.s1)])
    assert _reset_totp(rec, alfa, rec.sessione(alfa, nome_a), op).status_code == 403
    _eccezioni(rec, alfa, d, amm_id, [])
    assert _reset_totp(rec, alfa, rec.sessione(alfa, nome_a), op).status_code == 200
    # A con deny sulla gestione degli account ordinari: niente reset del TOTP (come la password). Un deny
    # su una Direzione non e ammesso dal database (DEC-32), quindi il caso D -> D con deny non esiste.
    _eccezioni(rec, alfa, d, amm_id, [_deny("account.ordinari.gestire", alfa.s1)])
    totp_diretto(rec.app_dsn, alfa, op2 := utente(rec.owner, alfa, sedi=[alfa.s1])[0])
    assert _reset_totp(rec, alfa, rec.sessione(alfa, nome_a), op2).status_code == 403
    _eccezioni(rec, alfa, d, amm_id, [])
    assert _reset_totp(rec, alfa, rec.sessione(alfa, nome_a), op2).status_code == 200, "controllo positivo"
    assert _reset_totp(rec, alfa, d, altra_d).status_code == 200, "D su un'altra Direzione"


def test_link_monouso_in_concorrenza(pulito: Rec, az: Azienda) -> None:
    from concurrent.futures import ThreadPoolExecutor

    rec = pulito
    account_id, nome, email = rec.utente_con_email(az)
    rec.avvia(_codice(az), email)
    token = rec.token(email)
    with ThreadPoolExecutor(max_workers=4) as pool:
        esiti = sorted(pool.map(lambda pw: rec.completa(token, pw).status_code, [NUOVA, PWD_2] * 2))
    assert esiti == [200, 401, 401, 401], esiti
    assert len([s for s in rec.sfide(az, account_id, "recovery") if s[0] is not None]) == 1
    riusciti = [rec.login(az, nome, pw).status_code for pw in (NUOVA, PWD_2)]
    assert sorted(riusciti) == [200, 401], "vale una sola delle due password"


def test_verifica_email_in_concorrenza_e_dopo_cambio_password(pulito: Rec, az: Azienda) -> None:
    from concurrent.futures import ThreadPoolExecutor

    rec = pulito
    _, nome = utente(rec.owner, az)
    sess = rec.sessione(az, nome)
    email = email_nuova("conc")
    r = rec.client.post(
        VERIFICA_START, headers=rec.bearer(sess), json={"email": email, "current_password": PWD}
    )
    assert r.status_code == 202
    token = rec.token(email, "verifica")
    with ThreadPoolExecutor(max_workers=3) as pool:
        esiti = sorted(
            pool.map(
                lambda _: rec.client.post(VERIFICA_COMPLETE, json={"token": token}).status_code, range(3)
            )
        )
    assert esiti == [200, 401, 401], esiti

    # Link di verifica emesso, poi cambio password: il link cade.
    altro, nome2 = utente(rec.owner, az)
    sess2 = rec.sessione(az, nome2)
    email2 = email_nuova("dopo")
    rec.client.post(
        VERIFICA_START, headers=rec.bearer(sess2), json={"email": email2, "current_password": PWD}
    )
    token2 = rec.token(email2, "verifica")
    r = rec.client.post(
        "/api/v1/me/password/change",
        headers=rec.bearer(sess2),
        json={"current_password": PWD, "new_password": NUOVA},
    )
    assert r.status_code == 200, r.text
    assert rec.client.post(VERIFICA_COMPLETE, json={"token": token2}).status_code == 401
    assert rec.stato_account(az, altro)[3] is None


def test_sospensione_con_l_api_vera_e_barriera_di_stato(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    _, nome_d = utente(rec.owner, az, ruolo=D, sedi=[az.s1, az.s2])
    d = rec.sessione(az, nome_d)
    account_id, _, email = rec.utente_con_email(az)
    rec.avvia(_codice(az), email)
    token = rec.token(email)
    r = rec.client.post(
        f"/api/v1/tenants/{az.id}/accounts/{account_id}/suspend",
        headers={**rec.bearer(d), "If-Match": f'"{rec.stato_account(az, account_id)[1]}"'},
        json={"reason_code": "verifica_interna"},
    )
    assert r.status_code == 200, r.text
    assert rec.completa(token, NUOVA).status_code == 401
    assert rec.stato_account(az, account_id)[0] == "sospeso"

    # Seconda barriera: solo lo stato cambia (revisione invariata), il link cade comunque.
    altro, _, email2 = rec.utente_con_email(az)
    rec.avvia(_codice(az), email2)
    token2 = rec.token(email2)
    scrivi(rec.owner, az, "UPDATE account SET status = 'sospeso' WHERE id = %s", altro)
    assert rec.completa(token2, NUOVA).status_code == 401
    assert rec.stato_account(az, altro)[0] == "sospeso"


_PER_RICHIESTA = {"x-correlation-id", "date", "content-length"}


def test_avvio_uniforme_anche_nelle_intestazioni_e_nel_429(pulito: Rec) -> None:
    """DEC-38: stesso stato, corpo e intestazioni; la limitazione scatta allo stesso tentativo con lo stesso
    Retry-After per ogni ramo (idoneo, email ignota, azienda ignota, disattivata, account sospeso)."""
    rec = pulito

    def caso(tipo: str) -> tuple[str, str]:
        az = rec.azienda()
        if tipo == "idoneo":
            return _codice(az), rec.utente_con_email(az)[2]
        if tipo == "sospeso":
            sid, _ = utente(rec.owner, az, stato="sospeso")
            return _codice(az), con_email(rec.owner, az, sid)
        if tipo == "disattivata":
            scrivi(rec.owner, az, "UPDATE tenant SET status = 'disattivato' WHERE id = %s", az.id)
            return _codice(az), email_nuova()
        if tipo == "azienda_ignota":
            return f"ignota{uuid.uuid4().hex[:12]}", email_nuova()
        return _codice(az), email_nuova("ignota")

    intestazioni, limiti = set(), set()
    for tipo in ("idoneo", "email_ignota", "azienda_ignota", "disattivata", "sospeso"):
        codice, email = caso(tipo)
        primo = rec.avvia(codice, email)
        intestazioni.add(
            tuple(sorted((k.lower(), v) for k, v in primo.headers.items() if k.lower() not in _PER_RICHIESTA))
        )
        for n in range(2, 40):
            r = rec.avvia(codice, email)
            if r.status_code == 429:
                limiti.add((tipo != "", n, r.headers.get("retry-after"), r.text.count("429") > 0))
                break
            assert r.status_code == 202
        else:
            pytest.fail(f"nessuna limitazione per {tipo}")
    assert len(intestazioni) == 1, intestazioni
    assert len(limiti) == 1, limiti


def test_email_malformata_nella_verifica_non_consuma_tentativi_di_accesso(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    _, nome = utente(rec.owner, az)
    sess = rec.sessione(az, nome)
    for _ in range(8):
        r = rec.client.post(
            VERIFICA_START, headers=rec.bearer(sess), json={"email": "non-una-email", "current_password": PWD}
        )
        assert r.status_code == 422
    assert rec.login(az, nome).status_code == 200, "il login non e rallentato"


def test_guasto_inatteso_dell_adattatore_segna_la_consegna_fallita(
    pulito: Rec, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    rec = pulito
    account_id, _, email = rec.utente_con_email(az)

    async def guasto(_: Any) -> Any:
        raise RuntimeError("guasto sintetico")

    monkeypatch.setattr(rec.posta, "invia", guasto)
    assert rec.avvia(_codice(az), email).status_code == 202
    assert [s[2] for s in rec.sfide(az, account_id, "recovery")] == ["fallito"]


# =============================== GET /me: stato di TOTP ed email (W-CFG-003) ==============================


def test_me_dice_se_totp_ed_email_di_recupero_sono_attivi_senza_altri_dati(pulito: Rec, az: Azienda) -> None:
    rec = pulito
    _, nome = utente(rec.owner, az)
    sess = rec.sessione(az, nome)
    h = rec.bearer(sess)

    def profilo(intestazioni: dict[str, str]) -> dict[str, Any]:
        r = rec.client.get("/api/v1/me", headers=intestazioni)
        assert r.status_code == 200, r.text
        corpo: dict[str, Any] = r.json()
        # insieme esatto dei campi: i due booleani sono gli unici aggiunti (nessun indirizzo, nessun segreto)
        assert set(corpo) == {
            "account_id",
            "role",
            "display_name",
            "site_ids",
            "session_id",
            "tenant_id",
            "tenant_name",
            "sites",
            "context_site_id",
            "totp_active",
            "recovery_email_verified",
        }
        return corpo

    p = profilo(h)
    assert (p["totp_active"], p["recovery_email_verified"]) == (False, False)

    # TOTP: preparato ma non attivato = ancora falso; attivato = vero (il ticket vecchio e revocato)
    r = rec.client.post("/api/v1/me/totp/setup", headers=h)
    assert r.status_code == 200
    segreto = _segreto(r.json())
    assert profilo(h)["totp_active"] is False, "il segreto preparato non e un TOTP attivo"
    rec.banco.avanza(seconds=30)
    r = rec.client.post(
        "/api/v1/me/totp/activate",
        headers=h,
        json={"current_password": PWD, "code": totp.codice(segreto, rec.banco.orologio())},
    )
    assert r.status_code == 200, r.text
    h2 = {"Authorization": f"Bearer {r.json()['ticket']}"}
    p = profilo(h2)
    assert (p["totp_active"], p["recovery_email_verified"]) == (True, False)

    # email: richiesta non ancora confermata = falso; dopo il link = vero, senza mai mostrare l'indirizzo
    email = email_nuova("profilo")
    r = rec.client.post(VERIFICA_START, headers=h2, json={"email": email, "current_password": PWD})
    assert r.status_code == 202
    assert profilo(h2)["recovery_email_verified"] is False
    token = rec.token(email, "verifica")
    assert rec.client.post(VERIFICA_COMPLETE, json={"token": token}).status_code == 200
    r = rec.client.get("/api/v1/me", headers=h2)
    assert r.status_code == 200
    visibile = {k: v for k, v in r.json().items() if k != "correlation_id"}
    assert (visibile["totp_active"], visibile["recovery_email_verified"]) == (True, True)
    assert email not in str(visibile) and email.split("@")[0] not in str(visibile)

    # disattivazione del TOTP: torna falso (password corrente e un codice di una finestra nuova)
    rec.banco.avanza(seconds=30)
    r = rec.client.post(
        "/api/v1/me/totp/disable",
        headers=h2,
        json={"current_password": PWD, "code": totp.codice(segreto, rec.banco.orologio())},
    )
    assert r.status_code == 200, r.text
    p = profilo({"Authorization": f"Bearer {r.json()['ticket']}"})
    assert (p["totp_active"], p["recovery_email_verified"]) == (False, True)
