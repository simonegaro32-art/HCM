"""Cancellazione lecita dell'account: anonimizzazione e limitazione (W-HIS-002; REQ-HIS-002, CA-HIS-002-01).

Ruolo applicativo reale (non proprietario, RLS forzata) per le rotte; il proprietario solo per le fixture e
per le letture di verifica. Aziende e account sintetici, valori personali casuali. Ogni prova negativa ha
il suo controllo positivo. Copre: il criterio CA (richiesta lecita e autorizzata applicata; tentativo
ordinario o record sotto blocco negati), la matrice dei ruoli, l'isolamento fra aziende, l'idempotenza, il
blocco legale, l'auto-gestione, la limitazione, il controllo di versione, l'audit senza dati personali e la
scansione dei residui in OGNI colonna di testo.
"""

from __future__ import annotations

import asyncio
import hashlib
import re
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
import structlog
from sqlalchemy import create_engine

from hcm_backend import cancellazione_account as ca
from hcm_backend import conservazione, db, identita, realtime
from hcm_backend.account import ServizioAccount
from hcm_backend.audit import RegistroAuditDb
from hcm_backend.autenticazione import CredenzialiNonValide
from hcm_backend.db import sync_url
from tests import conservazione_ambiente as amb
from tests import privacy_ambiente as pa
from tests.account_ambiente import Azienda, Env, riga, righe
from tests.auth_ambiente import ORIGINE, PWD, Banco, esegui, utente
from tests.test_migrazione_0017 import come

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741
ANONIMIZZA, LIMITA = ca.A_ANONIMIZZA, ca.A_LIMITA
MOTIVO = {"reason_code": "richiesta_interessato"}
FORMA_ANONIMA = re.compile(r"anon-[0-9a-f]{32}")


@pytest.fixture(scope="module", autouse=True)
def _pulizia_finale(env: Env) -> Iterator[None]:
    yield
    amb.svuota_conservazione_di_prova(env.owner)
    pa.svuota_privacy_di_prova(env.owner)


@pytest.fixture(autouse=True)
def _vuota(env: Env) -> None:
    env.audit.eventi.clear()


@pytest.fixture(scope="module")
def completa(retention_dsn: str) -> Iterator[Any]:
    """Il passo asincrono di `hcm_retention` (DEC-48) per un'azienda: torna gli account completati."""
    engine = create_engine(sync_url(retention_dsn), hide_parameters=True)

    def esegui_passo(az: Azienda) -> int:
        return conservazione.completa_anonimizzazioni(engine, az.id)

    yield esegui_passo
    engine.dispose()


def vai(env: Env, az: Azienda | uuid.UUID, h: dict[str, str], bersaglio: uuid.UUID, azione: str = "anonymize",
        corpo: Any = MOTIVO, se: dict[str, str] | None = None) -> Any:  # fmt: skip
    """POST sulla rotta; `If-Match` corrente se non indicato."""
    if se is None:
        se = env.se(az, bersaglio) if isinstance(az, Azienda) else {}
    return env.client.post(env.url(az, bersaglio, azione), headers={**h, **se}, json=corpo)


def stato(env: Env, az: Azienda, account_id: uuid.UUID) -> tuple[Any, ...]:
    r = riga(
        env.owner,
        az,
        "SELECT username_normalized, display_name, verified_email, status, privacy_state, version "
        "FROM account WHERE id = %s",
        account_id,
    )
    assert r is not None
    return r


def conteggio(env: Env, az: Azienda, sql: str, *args: Any) -> int:
    r = riga(env.owner, az, sql, *args)
    assert r is not None
    return int(r[0])


def codici(env: Env, azione: str | None = None) -> list[tuple[str, str, str]]:
    return [
        (e.action_code, e.outcome, e.reason_code)
        for e in env.audit.eventi
        if azione is None or e.action_code == azione
    ]


def mondo(env: Env) -> tuple[Azienda, uuid.UUID, dict[str, str], uuid.UUID, pa.Dati]:
    """Azienda con una Direzione (S1+S2) e un operatore con dati personali e righe collegate."""
    az = env.azienda()
    d, h = env.utente(az, D, [az.s1, az.s2])
    o, _ = env.utente(az, O, [az.s1])
    return az, d, h, o, pa.popola(env.owner, az, o)


# --- Percorso completo e criterio CA-HIS-002-01 -------------------------------------------------------


def test_anonimizza_applica_dec50_e_non_lascia_residui(
    env: Env, capsys: pytest.CaptureFixture[str], completa: Any
) -> None:
    az, d, h, o, dati = mondo(env)
    prima = stato(env, az, o)
    assert (prima[0], prima[1], prima[2]) == (dati.username, dati.nome, dati.email)  # controllo positivo
    assert pa.residui(env.owner, [dati.username, dati.nome, dati.email, dati.nota, dati.etichetta])
    with structlog.testing.capture_logs() as log:
        r = vai(env, az, h, o)
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo == {
        "account_id": str(o),
        "privacy_state": "anonimizzato",
        "status": "disattivato",
        "version": prima[5] + 1,
        "applied": True,
    }
    assert r.headers["ETag"] == f'"{prima[5] + 1}"'
    # DEC-50: irreversibile, nessun hash ne pseudonimo stabile; resta solo l'id opaco
    dopo = stato(env, az, o)
    assert FORMA_ANONIMA.fullmatch(dopo[0]) and dopo[1] == "Account anonimizzato"
    assert dopo[2] == dati.email  # l'email la azzera hcm_retention (il runtime non scrive quelle colonne)
    assert dopo[3:5] == ("disattivato", "anonimizzato")
    assert not any(v in dopo[0] for v in (dati.username, dati.nome))
    # parte sincrona: dati personali, etichette e sessioni gia a posto; restano SOLO le righe che cancella
    # `hcm_retention` (credenziali, secondo fattore, sfide, note), inutilizzabili perche l'account e disattivo
    assert pa.residui(env.owner, [dati.username, dati.nome, dati.etichetta]) == []
    assert {(t, c) for t, c, _ in pa.residui(env.owner, [dati.email])} == {
        ("auth_challenge", "pending_email"),
        ("account", "verified_email"),
    }
    assert {(t, c) for t, c, _ in pa.residui(env.owner, [dati.nota])} == {
        ("account_status_event", "reason_note")
    }
    for tabella in ("credential", "totp_credential", "auth_challenge"):
        assert conteggio(env, az, f"SELECT count(*) FROM {tabella} WHERE account_id = %s", o) == 1  # noqa: S608
    assert completa(az) == 1  # il passo asincrono di hcm_retention
    assert completa(az) == 0  # idempotente
    assert stato(env, az, o)[2] is None  # email azzerata
    for tabella in ("credential", "totp_credential", "auth_challenge"):
        assert conteggio(env, az, f"SELECT count(*) FROM {tabella} WHERE account_id = %s", o) == 0  # noqa: S608
    assert (
        conteggio(env, az, "SELECT count(*) FROM session WHERE account_id = %s AND revoked_at IS NULL", o)
        == 0
    )
    assert (
        conteggio(
            env, az, "SELECT count(*) FROM session WHERE account_id = %s AND device_label IS NOT NULL", o
        )
        == 0
    )
    assert riga(env.owner, az, "SELECT revoked_reason FROM session WHERE id = %s", dati.sessioni[0]) == (
        "admin",
    )
    assert riga(env.owner, az, "SELECT revoked_reason FROM device WHERE id = %s", dati.dispositivo) == (
        "account",
    )
    assert riga(env.owner, az, "SELECT revoked_reason FROM offline_grant WHERE id = %s", dati.titolo) == (
        "account",
    )
    assert riga(
        env.owner, az, "SELECT reason_note FROM account_status_event WHERE reason_code = 'verifica_dati'"
    ) == (None,)
    assert (
        conteggio(
            env, az, "SELECT count(*) FROM security_audit_event WHERE action_code = 'retention.applicata'"
        )
        == 1
    )
    # marcatore: solo id opaco, azione e istante
    assert righe(env.owner, az, "SELECT subject_ref, action FROM deletion_reconciliation_marker") == [
        (o, "anonimizza")
    ]
    # evento di stato e audit: solo codici e UUID, il motivo del trattamento
    assert riga(
        env.owner, az, "SELECT from_status, to_status, reason_code, reason_note, actor_account_id "
        "FROM account_status_event WHERE reason_code = 'richiesta_interessato'",
    ) == ("attivo", "disattivato", "richiesta_interessato", None, d)  # fmt: skip
    assert codici(env, ANONIMIZZA) == [(ANONIMIZZA, "consentito", "richiesta_interessato")]
    e = next(e for e in env.audit.eventi if e.action_code == ANONIMIZZA)
    assert (e.actor_ref, e.target_ref, e.target_type, e.object_code) == (
        d,
        o,
        "account",
        "gdpr.cancellazione",
    )
    # nessun dato personale in nessuna colonna di testo di nessuna tabella, ne in audit, ne nei log
    assert pa.residui(env.owner, dati.valori) == []
    fuori = capsys.readouterr()
    for v in dati.valori:
        for traccia in (repr(log), repr(env.audit.eventi), fuori.out, fuori.err, r.text):
            assert v not in traccia


def test_il_vecchio_username_non_accede_piu_e_si_puo_riusare(env: Env, owner_dsn: str, app_dsn: str) -> None:
    az = env.azienda()
    _, h = env.utente(az, D, [az.s1, az.s2])
    bersaglio, nome = utente(owner_dsn, az, ruolo=O)
    altro, nome_altro = utente(owner_dsn, az, ruolo=O)
    banco = Banco(owner_dsn, app_dsn)

    def accedi(n: str) -> Any:
        async def scenario(engine: Any) -> Any:
            return await banco.servizio(engine).autentica(az.id, n, PWD, ORIGINE)

        return esegui(app_dsn, scenario)

    assert type(accedi(nome)).__name__ == "EsitoAccesso"  # positivo: prima accede
    assert vai(env, az, h, bersaglio).status_code == 200
    # il passo asincrono NON e ancora girato: la credenziale c'e ancora, ma e inutilizzabile (account
    # disattivato, auth_revision aumentata, username e email gia sostituiti)
    assert conteggio(env, az, "SELECT count(*) FROM credential WHERE account_id = %s", bersaglio) == 1
    assert conteggio(env, az, "SELECT auth_revision FROM account WHERE id = %s", bersaglio) >= 2
    anonimo = riga(env.owner, az, "SELECT username_normalized FROM account WHERE id = %s", bersaglio)
    assert anonimo is not None
    with pytest.raises(CredenzialiNonValide):
        accedi(nome)
    with pytest.raises(CredenzialiNonValide):  # anche con il nuovo username anonimo e la vecchia password
        accedi(anonimo[0])
    assert conteggio(env, az, "SELECT count(*) FROM credential WHERE account_id = %s", bersaglio) == 1
    assert type(accedi(nome_altro)).__name__ == "EsitoAccesso"  # un altro account non e toccato
    assert stato(env, az, altro)[4] == "normale"
    # PROVVISORIO: il vecchio username non e riservato (DEC-50: nessuna traccia, nemmeno un hash)
    nuovo = env.client.post(
        env.url(az),
        headers=h,
        json={"username": nome, "display_name": "Altra persona", "role_code": O, "site_ids": [str(az.s1)]},
    )
    assert nuovo.status_code == 201 and nuovo.json()["account"]["id"] != str(bersaglio)


def test_anonimizza_e_idempotente_senza_nuova_scrittura_ne_nuovo_audit(env: Env, completa: Any) -> None:
    az, _, h, o, dati = mondo(env)
    se = env.se(az, o)
    assert vai(env, az, h, o, se=se).status_code == 200
    primo = stato(env, az, o)
    n_audit = len(env.audit.eventi)
    for intestazione in (se, {"If-Match": '"9999"'}):  # anche con una versione ormai vecchia
        r = vai(env, az, h, o, se=intestazione)
        assert r.status_code == 200 and r.json()["applied"] is False
        assert r.json()["privacy_state"] == "anonimizzato" and r.json()["version"] == primo[5]
    assert stato(env, az, o) == primo
    assert [c for c in codici(env) if c[0] == ANONIMIZZA] == [
        (ANONIMIZZA, "consentito", "richiesta_interessato")
    ]
    assert len(env.audit.eventi) == n_audit + 0 or all(
        e.action_code != ANONIMIZZA for e in env.audit.eventi[n_audit:]
    )
    assert conteggio(env, az, "SELECT count(*) FROM deletion_reconciliation_marker") == 1
    assert (
        conteggio(
            env, az, "SELECT count(*) FROM account_status_event WHERE reason_code = 'richiesta_interessato'"
        )
        == 1
    )
    completa(az)
    assert pa.residui(env.owner, dati.valori) == []


# --- Negativi: ruoli, azienda, auto-gestione -------------------------------------------------------


def test_operatore_e_amministrativo_non_cancellano_nulla(env: Env) -> None:
    az, d, h, o, dati = mondo(env)
    bersaglio, _ = env.utente(az, O, [az.s1])
    a, ha = env.utente(az, A, [az.s1, az.s2])
    o2, ho = env.utente(az, O, [az.s1])
    with come(env.owner, az.id) as c:  # anche con delega GDPR: la delega arriva con W-SEC-011
        c.execute(
            "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by) "
            "VALUES (%s, %s, 'gdpr', %s, %s)",
            (az.id, a, az.s1, d),
        )
    prima = stato(env, az, bersaglio), stato(env, az, o)
    for chi, intest in ((o2, ho), (a, ha)):
        for azione in ("anonymize", "restrict"):
            for obiettivo in (
                bersaglio,
                o,
                d,
            ):  # anche la Direzione: 403, non un 404 che ne riveli l'esistenza
                r = vai(env, az, intest, obiettivo, azione)
                assert r.status_code == 403, (chi, azione, obiettivo, r.text)
    assert (stato(env, az, bersaglio), stato(env, az, o)) == prima
    assert conteggio(env, az, "SELECT count(*) FROM deletion_reconciliation_marker") == 0
    assert stato(env, az, d)[4] == "normale"
    negati = [(a_, e_, m) for a_, e_, m in codici(env) if a_ in (ANONIMIZZA, LIMITA)]
    assert len(negati) == 12 and {(e, m) for _, e, m in negati} == {("negato", "ruolo_non_consentito")}
    # controllo positivo: la Direzione, sullo stesso bersaglio, lo fa
    assert vai(env, az, h, bersaglio).status_code == 200
    assert pa.residui(env.owner, dati.valori)  # l'altro bersaglio (o) non e stato toccato


def test_altra_azienda_e_404_uniforme_e_non_tocca_nulla(env: Env) -> None:
    az1, az2 = env.azienda(), env.azienda()
    _, h1 = env.utente(az1, D, [az1.s1, az1.s2])
    d2, h2 = env.utente(az2, D, [az2.s1, az2.s2])
    o1, _ = env.utente(az1, O, [az1.s1])
    prima = stato(env, az1, o1)
    se = {"If-Match": '"1"'}
    for azione in ("anonymize", "restrict"):
        # la Direzione dell'azienda 2 sul percorso dell'azienda 1, e sul proprio percorso con un id altrui
        incrociata = vai(env, az1.id, h2, o1, azione, se=se)
        altrui = vai(env, az2, h2, o1, azione, se=se)
        assert incrociata.status_code == altrui.status_code == 404
        assert incrociata.json()["code"] == altrui.json()["code"] == "risorsa_non_disponibile"
    assert stato(env, az1, o1) == prima
    assert conteggio(env, az1, "SELECT count(*) FROM deletion_reconciliation_marker") == 0
    assert stato(env, az2, d2)[4] == "normale"
    assert vai(env, az1, h1, o1).status_code == 200  # positivo


def test_mai_sul_proprio_account_e_la_direzione_puo_su_un_altra_direzione(env: Env) -> None:
    az = env.azienda()
    d1, h1 = env.utente(az, D, [az.s1, az.s2])
    d2, _ = env.utente(az, D, [az.s1, az.s2])
    prima = stato(env, az, d1)
    for azione in ("anonymize", "restrict"):
        r = vai(env, az, h1, d1, azione)
        assert r.status_code == 403
    assert stato(env, az, d1) == prima and stato(env, az, d1)[4] == "normale"
    assert [(c[1], c[2]) for c in codici(env) if c[0] in (ANONIMIZZA, LIMITA)] == [
        ("negato", "auto_gestione")
    ] * 2
    # PROVVISORIO: un'altra Direzione si puo anonimizzare (resta almeno la Direzione che agisce)
    r = vai(env, az, h1, d2)
    assert r.status_code == 200 and r.json()["privacy_state"] == "anonimizzato"
    assert stato(env, az, d1) == prima  # la Direzione che ha agito non e toccata


def test_mandato_parziale(env: Env) -> None:
    az = env.azienda()
    _, hp = env.utente(az, D, [az.s1])  # Direzione con la sola sede 1
    dp, _ = env.utente(az, D, [az.s1])
    ambito_largo, _ = env.utente(az, O, [az.s1, az.s2])
    nella, _ = env.utente(az, O, [az.s1])
    fuori, _ = env.utente(az, O, [az.s2])
    assert vai(env, az, hp, ambito_largo).status_code == 403  # l'account sta solo in parte nel mandato
    assert vai(env, az, hp, fuori).status_code == 404  # fuori mandato: per lei non esiste
    assert stato(env, az, ambito_largo)[4] == stato(env, az, fuori)[4] == "normale"
    assert [c[2] for c in codici(env, ANONIMIZZA)] == ["ambito_insufficiente", "bersaglio_fuori_ambito"]
    for fuori_mandato in (ambito_largo, fuori):  # nessun marcatore, nessuna credenziale toccata
        assert conteggio(env, az, "SELECT count(*) FROM credential WHERE account_id = %s", fuori_mandato) == 1
    assert conteggio(env, az, "SELECT count(*) FROM deletion_reconciliation_marker") == 0
    assert vai(env, az, hp, nella).status_code == 200  # positivo
    assert (
        stato(env, az, dp)[4] == "normale"
    )  # (un deny non si puo dare a una Direzione: 'bersaglio non ammesso')


# --- Blocco legale ----------------------------------------------------------------------------------------


@pytest.mark.parametrize("categoria", ["storico_operativo", "audit_sicurezza"])
def test_con_un_blocco_legale_attivo_l_anonimizzazione_e_negata_poi_si_puo(
    env: Env, categoria: str, completa: Any
) -> None:
    az, _, h, o, dati = mondo(env)
    _, h2 = env.utente(az, D, [az.s1, az.s2])
    blocco = env.client.post(
        f"/api/v1/tenants/{az.id}/retention/legal-holds",
        headers=h2,
        json={"category": categoria, "aggregate_ref": str(o), "reason_code": "contenzioso"},
    )
    assert blocco.status_code == 201, blocco.text
    prima = stato(env, az, o)
    r = vai(env, az, h, o)
    assert r.status_code == 409  # PROVVISORIO: 409 (stato del dato), non 403
    assert stato(env, az, o) == prima
    assert conteggio(env, az, "SELECT count(*) FROM deletion_reconciliation_marker") == 0
    assert conteggio(env, az, "SELECT count(*) FROM credential WHERE account_id = %s", o) == 1
    assert codici(env, ANONIMIZZA) == [(ANONIMIZZA, "negato", "blocco_legale_attivo")]
    assert pa.residui(env.owner, [dati.username])  # il dato c'e ancora
    # la limitazione non cancella nulla: ammessa anche sotto blocco
    assert vai(env, az, h, o, "restrict").status_code == 200
    # un blocco rilasciato non blocca piu: positivo
    rilascio = env.client.post(
        f"/api/v1/tenants/{az.id}/retention/legal-holds/{blocco.json()['id']}/release", headers=h2
    )
    assert rilascio.status_code == 200
    ok = vai(env, az, h, o)
    assert ok.status_code == 200 and ok.json()["applied"] is True
    completa(az)
    assert pa.residui(env.owner, dati.valori) == []


def test_un_blocco_di_un_altro_account_o_di_un_altra_azienda_non_blocca(env: Env) -> None:
    az, _, h, o, _ = mondo(env)
    az2 = env.azienda()
    d2, _ = env.utente(az2, D, [az2.s1])
    estraneo, _ = env.utente(az, O, [az.s1])
    amb.blocco(env.owner, az.id, "storico_operativo", estraneo, env.utente(az, D, [az.s1])[0])
    amb.blocco(env.owner, az2.id, "storico_operativo", o, d2)  # stesso id, altra azienda
    assert vai(env, az, h, o).status_code == 200


# --- Limitazione ------------------------------------------------------------------------------------------


def test_limita_blocca_l_accesso_conserva_i_dati_e_non_si_riattiva(env: Env, completa: Any) -> None:
    az, _, h, o, dati = mondo(env)
    se = env.se(az, o)
    r = vai(env, az, h, o, "restrict", se=se)
    assert r.status_code == 200, r.text
    assert r.json()["privacy_state"] == "limitato" and r.json()["status"] == "sospeso" and r.json()["applied"]
    s = stato(env, az, o)
    assert (s[0], s[1], s[2]) == (dati.username, dati.nome, dati.email)  # dati conservati
    assert (
        conteggio(env, az, "SELECT count(*) FROM session WHERE account_id = %s AND revoked_at IS NULL", o)
        == 0
    )
    assert (
        conteggio(
            env, az, "SELECT count(*) FROM offline_grant WHERE account_id = %s AND revoked_at IS NULL", o
        )
        == 0
    )
    assert riga(env.owner, az, "SELECT revoked_at FROM device WHERE id = %s", dati.dispositivo) == (None,)
    assert righe(env.owner, az, "SELECT action FROM deletion_reconciliation_marker") == [("limita",)]
    assert codici(env, LIMITA) == [(LIMITA, "consentito", "richiesta_interessato")]
    # la riattivazione ordinaria e negata: 409, il database la rifiuterebbe comunque (CHECK)
    riattiva = env.client.post(env.url(az, o, "reactivate"), headers={**h, **env.se(az, o)})
    assert riattiva.status_code == 409
    assert stato(env, az, o)[3:5] == ("sospeso", "limitato")
    # idempotente
    ancora = vai(env, az, h, o, "restrict", se=se)
    assert ancora.status_code == 200 and ancora.json()["applied"] is False
    assert conteggio(env, az, "SELECT count(*) FROM deletion_reconciliation_marker") == 1
    # si puo ancora anonimizzare; poi la limitazione e un 409 (gia anonimizzato)
    assert vai(env, az, h, o).status_code == 200
    assert stato(env, az, o)[4] == "anonimizzato"
    assert vai(env, az, h, o, "restrict").status_code == 409
    completa(az)
    assert pa.residui(env.owner, dati.valori) == []


# --- Versione e corpo ------------------------------------------------------------------------------------


def test_if_match_obbligatorio_e_versione_vecchia_rifiutata(env: Env) -> None:
    az, _, h, o, _ = mondo(env)
    prima = stato(env, az, o)
    senza = env.client.post(env.url(az, o, "anonymize"), headers=h, json=MOTIVO)
    assert senza.status_code == 428
    vecchia = vai(env, az, h, o, se={"If-Match": f'"{prima[5] + 5}"'})
    assert vecchia.status_code == 412
    assert stato(env, az, o) == prima
    assert vai(env, az, h, o).status_code == 200  # positivo
    assert codici(env, ANONIMIZZA)[0] == (ANONIMIZZA, "negato", "versione_diversa")


@pytest.mark.parametrize(
    "corpo",
    [
        {},
        {"reason_code": "a_piacere"},
        {"reason_code": "richiesta_interessato", "note": "Mario Rossi"},
        {"reason_code": "richiesta_interessato", "tenant_id": str(uuid.uuid4())},
        {"reason_code": None},
    ],
)
def test_corpo_non_valido_422_senza_effetti_e_senza_riflettere_il_valore(
    env: Env, corpo: dict[str, Any]
) -> None:
    az, _, h, o, _ = mondo(env)
    prima = stato(env, az, o)
    r = vai(env, az, h, o, corpo=corpo)
    assert r.status_code == 422
    assert "Mario Rossi" not in r.text and "a_piacere" not in r.text
    assert stato(env, az, o) == prima
    assert vai(env, az, h, o).status_code == 200  # positivo


def test_id_non_uuid_e_account_inesistente(env: Env) -> None:
    az, _, h, _, _ = mondo(env)
    assert env.client.post(f"{env.url(az)}/non-un-uuid/anonymize", headers=h, json=MOTIVO).status_code in (
        404,
        422,
    )
    assert vai(env, az, h, uuid.uuid4(), se={"If-Match": '"1"'}).status_code == 404


def test_senza_ticket_401_e_nessun_effetto(env: Env) -> None:
    az, _, _, o, _ = mondo(env)
    r = env.client.post(env.url(az, o, "anonymize"), headers={"If-Match": '"1"'}, json=MOTIVO)
    assert r.status_code == 401 and stato(env, az, o)[4] == "normale"


def test_i_percorsi_dopo_l_anonimizzazione_non_producono_500(env: Env, completa: Any) -> None:
    az, _, h, o, _ = mondo(env)
    assert vai(env, az, h, o).status_code == 200
    completa(az)
    # modifica del nome, riattivazione, reset: tutti rifiutati con un 4xx, mai un 500, nessuna riga cambia
    prima = stato(env, az, o)
    for r in (
        env.client.patch(
            env.url(az, o), headers={**h, **env.se(az, o)}, json={"display_name": "Mario Rossi"}
        ),
        env.client.post(env.url(az, o, "reactivate"), headers={**h, **env.se(az, o)}),
        env.client.post(env.url(az, o, "reset-password"), headers={**h, **env.se(az, o)}),
        env.client.post(
            env.url(az, o, "reset-totp"),
            headers={**h, **env.se(az, o)},
            json={"reason_code": "dispositivo_perso"},
        ),
    ):
        assert 400 <= r.status_code < 500, r.text
    assert stato(env, az, o) == prima
    assert conteggio(env, az, "SELECT count(*) FROM credential WHERE account_id = %s", o) == 0


# --- Almeno una Direzione attiva resta (gara reciproca), conflitti del database ---------------------------


@pytest.mark.parametrize("azione", ["anonimizza", "limita"])
def test_due_direzioni_che_si_agiscono_a_vicenda_una_sola_passa(
    env: Env, monkeypatch: pytest.MonkeyPatch, azione: str
) -> None:
    """D1 e D2 si anonimizzano (o limitano) a vicenda in parallelo, con una barriera dopo la prima lettura
    dell'attore: entrambe vedono l'altra attiva. Il lock per azienda le mette in fila e la seconda, riletto
    l'attore, e non autenticata. Mai zero Direzioni attive."""
    originale = identita.carica_attore
    richiesta = ca.RichiestaPrivacyAccount(reason_code="richiesta_interessato")

    async def gara(az: Azienda, d1: uuid.UUID, d2: uuid.UUID) -> list[str]:
        engine = db.make_engine(env.dsn)
        barriera = asyncio.Barrier(2)
        visti: set[asyncio.Task[Any] | None] = set()

        async def carica(conn: Any, sessione: Any, adesso: Any) -> Any:
            attore = await originale(conn, sessione, adesso)
            compito = asyncio.current_task()
            if compito not in visti:  # solo la prima lettura di ogni richiesta
                visti.add(compito)
                await asyncio.wait_for(barriera.wait(), 10)
            return attore

        monkeypatch.setattr(identita, "carica_attore", carica)
        servizio = ca.ServizioCancellazioneAccount(ServizioAccount(engine, RegistroAuditDb(engine)))

        async def una(chi: uuid.UUID, bersaglio: uuid.UUID) -> str:
            sessione = realtime.Sessione(uuid.uuid4().hex, az.id, chi, 1, da_ticket=False)
            funzione = servizio.anonimizza if azione == "anonimizza" else servizio.limita
            try:
                await funzione(sessione, bersaglio, richiesta, env.versione(az, bersaglio))
            except Exception as exc:
                return exc.__class__.__name__
            return "ok"

        try:
            return list(await asyncio.gather(una(d1, d2), una(d2, d1)))
        finally:
            await engine.dispose()

    for _ in range(4):
        az = env.azienda()
        d1, _h = env.utente(az, D, [az.s1])
        d2, _h = env.utente(az, D, [az.s1])
        esiti = asyncio.run(gara(az, d1, d2))
        assert sorted(esiti) == ["NonAutenticato", "ok"], esiti
        attive = riga(
            env.owner, az, "SELECT count(*) FROM account WHERE role_code = 'direzione' AND status = 'attivo'"
        )
        assert attive == (1,), "mai zero Direzioni attive"
        assert conteggio(env, az, "SELECT count(*) FROM deletion_reconciliation_marker") == 1
    monkeypatch.undo()
    # positivo: senza gara una Direzione ne anonimizza un'altra e resta quella che agisce
    az = env.azienda()
    _, h1 = env.utente(az, D, [az.s1])
    d2, _h = env.utente(az, D, [az.s1])
    assert vai(env, az, h1, d2, "anonymize" if azione == "anonimizza" else "restrict").status_code == 200


@pytest.mark.parametrize("sqlstate", ["40P01", "40001"])
def test_deadlock_e_conflitto_di_serializzazione_sono_409_non_500(
    env: Env, monkeypatch: pytest.MonkeyPatch, sqlstate: str
) -> None:
    from sqlalchemy.exc import DBAPIError

    class Orig(Exception):
        pass

    Orig.sqlstate = sqlstate  # type: ignore[attr-defined]
    az, _, h, o, _ = mondo(env)

    async def guasto(*_: Any, **__: Any) -> Any:
        raise DBAPIError("istruzione", None, Orig())

    with monkeypatch.context() as m:
        m.setattr(ca.ServizioCancellazioneAccount, "_transazione", guasto)
        r = vai(env, az, h, o)
    assert r.status_code == 409 and r.json()["code"] == "transizione_non_valida"
    assert stato(env, az, o)[4] == "normale"
    assert vai(env, az, h, o).status_code == 200  # positivo: senza il guasto passa


# --- Contatori di tentativi: nessuna chiave lega piu username o email -------------------------------------


def test_le_chiavi_dei_contatori_non_legano_piu_username_ed_email(
    env: Env, owner_dsn: str, app_dsn: str, completa: Any
) -> None:
    from hcm_backend.autenticazione import chiave_username, normalizza_codice
    from hcm_backend.recupero import _chiave_email

    az, d, _, o, dati = mondo(env)
    altro = env.utente(az, O, [az.s1])[0]
    codice = riga(env.owner, az, "SELECT code FROM tenant WHERE id = %s", az.id)
    assert codice is not None
    cod = normalizza_codice(codice[0])
    assert cod is not None
    banco = Banco(owner_dsn, app_dsn)
    estraneo_username = "altro-username-sintetico"

    async def scenario() -> tuple[list[bytes], bytes]:
        engine = db.make_engine(env.dsn)
        try:
            auth = banco.servizio(engine)
            ka = auth.chiave("account", chiave_username(dati.username))
            kr = auth.chiave("recovery_key", f"{cod}/{_chiave_email(dati.email)}")
            kx = auth.chiave("account", chiave_username(estraneo_username))
            with psycopg.connect(owner_dsn) as c:
                c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
                for kind, chiave in (("account", ka), ("recovery_key", kr), ("account", kx)):
                    c.execute(
                        "INSERT INTO auth_throttle (tenant_id, kind, key_digest, failures, window_start, "
                        "updated_at) VALUES (%s, %s, %s, 1, now(), now())",
                        (az.id, kind, chiave),
                    )
            servizio = ca.ServizioCancellazioneAccount(
                ServizioAccount(engine, RegistroAuditDb(engine)), None, auth
            )
            sessione = realtime.Sessione(uuid.uuid4().hex, az.id, d, 1, da_ticket=False)
            await servizio.anonimizza(
                sessione,
                o,
                ca.RichiestaPrivacyAccount(reason_code="richiesta_interessato"),
                env.versione(az, o),
            )
            return [ka, kr], kx
        finally:
            await engine.dispose()

    legate, estranea = asyncio.run(scenario())
    # le chiavi calcolate dai valori vecchi non esistono piu; quella di un altro username e intatta
    assert conteggio(env, az, "SELECT count(*) FROM auth_throttle WHERE key_digest = ANY(%s)", legate) == 0
    assert conteggio(env, az, "SELECT count(*) FROM auth_throttle WHERE key_digest = %s", estranea) == 1
    # le due righe legate restano come contatori ma con chiavi casuali (la riga estranea e la terza)
    assert (
        conteggio(env, az, "SELECT count(*) FROM auth_throttle WHERE kind IN ('account', 'recovery_key')")
        == 3
    )
    # scansione dei residui estesa alle colonne bytea: nessun digest legato ai vecchi valori
    completa(az)
    assert (
        pa.residui(env.owner, dati.valori, digest=[*legate, hashlib.sha256(dati.email.encode()).digest()])
        == []
    )
    assert stato(env, az, altro)[4] == "normale"
