"""REQ-LIF-007 / CA-LIF-007-01 (TV-LIF-007, HCM-04 SV-04): ruoli e autorizzazioni, prova di accettazione.

CA: "Tentare accesso o modifica fuori sede/azienda e delega di statistiche: negati; verificare un'eccezione
consentita e la sua revoca." Per DEC-32 in v1 non esistono eccezioni `allow`: l'"eccezione consentita" e un
`deny` concesso dalla Direzione, oppure una delega `gdpr`/`configurazione` per sede. Un test per ogni frase.

Quasi solo verifica di W-SEC-002 (account) e W-SEC-001 (permessi): stesso ruolo applicativo reale (non
proprietario, RLS forzata), stesse aziende e account sintetici, nessun dato personale. Ogni prova negativa
ha il suo controllo positivo. Limite noto: la delega non ha ancora rotte che la consumino (gdpr e
configurazione arrivano da M04/M10): l'effetto si verifica con `permessi.consentito` sull'attore ricaricato
dal database, come fanno le rotte.
"""

from __future__ import annotations

import uuid
from typing import Any

import psycopg
import pytest

from hcm_backend import identita, permessi
from tests.account_ambiente import Azienda, Env, senza_correlazione
from tests.test_permessi_api import (
    CH,
    attive,
    attore_db,
    delega,
    deny,
    sostituisci,
    stato_db,
)

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741

# PER-057..060: statistiche (consultare, costi, esportare) e audit di sicurezza, mai delegabili.
_PER_STATISTICHE = frozenset({"PER-057", "PER-058", "PER-059", "PER-060"})
CHIAVI_STATISTICHE = sorted(c for c, v in permessi.CATALOGO.items() if _PER_STATISTICHE & set(v.per))
# Chiave di prova per ogni tipo di delega (una per tipo, fra quelle che il tipo copre).
CHIAVE_DELEGA = {"gdpr": "gdpr.cancellazione", "configurazione": "configurazione.parametri"}


@pytest.fixture(autouse=True)
def pulizia(env: Env) -> None:
    env.audit.eventi.clear()


def _ultimo(env: Env) -> Any:
    assert env.audit.eventi, "nessun evento di audit"
    return env.audit.eventi[-1]


def _mutazioni(
    env: Env, az: Azienda | uuid.UUID, h: dict[str, str], bersaglio: uuid.UUID, versione: int
) -> list[Any]:
    """PATCH, sospensione, riattivazione e disattivazione del bersaglio, con If-Match."""
    se = {**h, "If-Match": f'"{versione}"'}
    corpo = {"reason_code": "prova"}
    return [
        env.client.patch(env.url(az, bersaglio), headers=se, json={"display_name": "intruso"}),
        env.client.post(env.url(az, bersaglio, "suspend"), headers=se, json=corpo),
        env.client.post(env.url(az, bersaglio, "reactivate"), headers=se),
        env.client.post(env.url(az, bersaglio, "deactivate"), headers=se, json=corpo),
    ]


# ===== frase 1: "accesso o modifica fuori sede" =====


@pytest.mark.parametrize("attore", [A, D])
def test_ca_lif_007_01_accesso_e_modifica_fuori_sede_404_uniforme(env: Env, attore: str) -> None:
    """Attore con mandato limitato a S1: l'account di S2 non esiste (404 uguale a un id ignoto)."""
    az = env.azienda()
    _, h = env.utente(az, attore, [az.s1])  # D con mandato limitato, oppure A
    lontano, _ = env.utente(az, O, [az.s2])
    vicino, _ = env.utente(az, O, [az.s1])
    assert env.client.get(env.url(az, vicino), headers=h).status_code == 200, "positivo: la propria sede"
    ignoto = env.client.get(env.url(az, uuid.uuid4()), headers=h)
    assert ignoto.status_code == 404
    prima = env.stato(az, lontano)
    env.audit.eventi.clear()
    risposte = [
        env.client.get(env.url(az, lontano), headers=h),
        *_mutazioni(env, az, h, lontano, prima[1]),
    ]
    for r in risposte:
        assert r.status_code == 404, r.text
        assert senza_correlazione(r.json()) == senza_correlazione(ignoto.json()), "uniforme, nessun dato"
        assert str(lontano) not in r.text and "Nome sintetico" not in r.text
    assert env.stato(az, lontano) == prima, "nessun effetto"
    assert len(env.audit.eventi) == len(risposte)
    assert all(
        (e.outcome, e.reason_code, e.tenant_ref) == ("negato", "bersaglio_fuori_ambito", az.id)
        for e in env.audit.eventi
    )
    # Anche l'elenco non lo mostra, e il filtro per la sede fuori mandato non rivela nulla.
    ids = {i["id"] for i in env.client.get(env.url(az), headers=h).json()["items"]}
    assert str(lontano) not in ids and str(vicino) in ids
    assert env.client.get(env.url(az), headers=h, params={"site_id": str(az.s2)}).json()["items"] == []


@pytest.mark.parametrize("attore", [A, D])
def test_ca_lif_007_01_modifica_di_account_multisede_coperto_in_parte_403(env: Env, attore: str) -> None:
    """Con una sola sede in comune l'account si vede (solo la sede propria) ma non si modifica: 403."""
    az = env.azienda()
    _, h = env.utente(az, attore, [az.s1])
    multi, _ = env.utente(az, O, [az.s1, az.s2])
    prima = env.stato(az, multi)
    vista = env.client.get(env.url(az, multi), headers=h)
    assert vista.status_code == 200 and vista.json()["site_ids"] == [str(az.s1)], (
        "la sede fuori mandato non esce"
    )
    for r in _mutazioni(env, az, h, multi, prima[1]):
        assert r.status_code == 403 and r.json()["code"] == "non_consentito", r.text
        assert str(az.s2) not in r.text and "Nome sintetico" not in r.text
    assert env.stato(az, multi) == prima
    assert _ultimo(env).outcome == "negato"
    _, pieno = env.utente(az, D, [az.s1, az.s2])
    ok = env.client.patch(
        env.url(az, multi), headers={**pieno, **env.se(az, multi)}, json={"display_name": "x"}
    )
    assert ok.status_code == 200, "positivo: la Direzione che copre entrambe le sedi"


def test_ca_lif_007_01_ruolo_senza_potere_di_gestione_403(env: Env) -> None:
    """Un O non gestisce nessuno: 403 su ogni rotta, anche per la propria sede, e nessun effetto."""
    az = env.azienda()
    _, ho = env.utente(az, O)
    vicino, _ = env.utente(az, O)
    prima = env.stato(az, vicino)
    risposte = [
        env.client.get(env.url(az), headers=ho),
        env.crea(az, ho, O, [az.s1]),
        *_mutazioni(env, az, ho, vicino, prima[1]),
    ]
    assert [r.status_code for r in risposte] == [403] * len(risposte)
    assert env.stato(az, vicino) == prima


# ===== frase 1: "accesso o modifica fuori azienda" =====


@pytest.mark.parametrize("attore", [A, D])
def test_ca_lif_007_01_accesso_e_modifica_con_altro_tenant_nel_percorso_404_uniforme(
    env: Env, attore: str
) -> None:
    alfa, beta = env.azienda(), env.azienda()
    _, h = env.utente(alfa, attore)
    bersaglio, _ = env.utente(beta, A)
    conta = "SELECT count(*) FROM account"
    prima = (env.stato(beta, bersaglio), stato_db(env, beta, conta))
    versione = prima[0][1]
    se = {**h, "If-Match": f'"{versione}"'}
    risposte = [
        env.client.get(env.url(beta), headers=h),
        env.crea(beta, h, O, [beta.s1]),
        env.client.get(env.url(beta, bersaglio), headers=h),
        *_mutazioni(env, beta, h, bersaglio, versione),
        env.client.get(env.url(beta, bersaglio, "permissions"), headers=h),
        env.client.put(
            env.url(beta, bersaglio, "permission-exceptions"),
            headers=se,
            json={"exceptions": [deny(CH, beta.s1)]},
        ),
        env.client.put(
            env.url(beta, bersaglio, "delegations"),
            headers=se,
            json={"delegations": [delega("gdpr", beta.s1)]},
        ),
    ]
    for r in risposte:
        assert r.status_code == 404 and r.json()["code"] == "risorsa_non_disponibile", r.text
        assert senza_correlazione(r.json()) == senza_correlazione(risposte[0].json()), "stessa risposta"
        assert str(beta.id) not in r.text and str(bersaglio) not in r.text, "nessun dato dell'altra azienda"
    assert (env.stato(beta, bersaglio), stato_db(env, beta, conta)) == prima
    assert attive(env, beta, "permission_exception", bersaglio) == 0
    assert attive(env, beta, "delegation", bersaglio) == 0
    assert all(e.outcome == "negato" and e.reason_code == "tenant_diverso" for e in env.audit.eventi)
    assert {e.tenant_ref for e in env.audit.eventi} == {alfa.id}, "audit nell'azienda dell'attore"
    # Positivo: con il proprio tenant l'elenco funziona; l'account dell'altra azienda resta invisibile.
    assert env.client.get(env.url(alfa), headers=h).status_code == 200
    assert env.client.get(env.url(alfa, bersaglio), headers=h).status_code == 404


# ===== frase 2: "delega di statistiche" =====


def test_ca_lif_007_01_chiavi_statistiche_per_057_060_non_delegabili_nel_catalogo() -> None:
    assert CHIAVI_STATISTICHE == [
        "audit_sicurezza.consultare",
        "statistiche.consultare",
        "statistiche.costi.configurare",
        "statistiche.esportare",
    ]
    assert set(CHIAVI_STATISTICHE) <= permessi.NON_DELEGABILI
    # Nessun tipo di delega copre una chiave non delegabile (nemmeno per errore di catalogo).
    for tipo, coperte in permessi.DELEGA_COPRE.items():
        assert coperte and not coperte & permessi.NON_DELEGABILI, tipo


@pytest.mark.parametrize("effetto", ["deny", "allow"])
@pytest.mark.parametrize("chiave", CHIAVI_STATISTICHE)
def test_ca_lif_007_01_eccezione_su_statistiche_e_audit_403_non_delegabile(
    env: Env, chiave: str, effetto: str
) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    amm, _ = env.utente(az, A)
    prima = env.stato(az, amm)
    # `allow` esiste solo per sede (senza sede e un 422 di validazione); `deny` anche per tutta l'azienda.
    for sede in (az.s1, None) if effetto == "deny" else (az.s1,):
        voce = {"permission_key": chiave, "site_id": str(sede) if sede else None, "effect": effetto}
        r = sostituisci(env, az, hd, amm, "eccezioni", [voce])
        assert r.status_code == 403 and r.json()["code"] == "non_consentito", (chiave, effetto, r.text)
        assert chiave not in r.text, "il valore non si riflette"
        e = _ultimo(env)
        assert (e.outcome, e.reason_code, e.object_code, e.target_ref) == (
            "negato",
            "non_delegabile",
            chiave,
            amm,
        )
    assert attive(env, az, "permission_exception", amm) == 0 and env.stato(az, amm) == prima
    # Positivo: sulla stessa rotta e per lo stesso A una chiave delegabile passa.
    assert sostituisci(env, az, hd, amm, "eccezioni", [deny(CH, az.s1)]).status_code == 200


@pytest.mark.parametrize("tipo", sorted(permessi.DELEGA_COPRE))
def test_ca_lif_007_01_nessun_tipo_di_delega_da_accesso_alle_statistiche(env: Env, tipo: str) -> None:
    """Per ogni tipo di delega: concessa su S1, l'A ha le chiavi del tipo ma mai statistiche e audit."""
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    assert sostituisci(env, az, hd, amm, "deleghe", [delega(tipo, az.s1)]).status_code == 200
    a = attore_db(env, az, amm)
    assert a is not None and permessi.consentito(a, CHIAVE_DELEGA[tipo], az.s1), "positivo: la delega vale"
    for chiave in CHIAVI_STATISTICHE:
        assert not permessi.consentito(a, chiave, az.s1) and not permessi.consentito(a, chiave, az.s2), chiave
    # Il tipo di delega "statistiche" o "audit_sicurezza" non esiste: 422 senza riflettere il valore.
    for kind in ("statistiche", "audit_sicurezza"):
        r = env.client.put(
            env.url(az, amm, "delegations"),
            headers={**hd, **env.se(az, amm)},
            json={"delegations": [{"kind": kind, "site_id": str(az.s1)}]},
        )
        assert r.status_code == 422 and kind not in r.text, (kind, r.text)
    assert attive(env, az, "delegation", amm) == 1, "resta solo la delega concessa"
    # Ne con un'eccezione sulla stessa chiave si aggira: 403 non_delegabile.
    voce = {"permission_key": CHIAVI_STATISTICHE[0], "site_id": str(az.s1), "effect": "allow"}
    assert sostituisci(env, az, hd, amm, "eccezioni", [voce]).status_code == 403


def test_ca_lif_007_01_delega_di_statistiche_nemmeno_nel_database(env: Env) -> None:
    """Difesa in profondita: il tipo di delega e vincolato anche dal CHECK della tabella."""
    az = env.azienda()
    d, _ = env.utente(az, D)
    amm, _ = env.utente(az, A)
    with psycopg.connect(env.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(
                "INSERT INTO delegation (tenant_id, account_id, kind, site_id, granted_by) "
                "VALUES (%s, %s, 'statistiche', %s, %s)",
                (az.id, amm, az.s1, d),
            )
    assert attive(env, az, "delegation", amm) == 0


# ===== frase 3: "un'eccezione consentita e la sua revoca" =====


def test_ca_lif_007_01_eccezione_deny_concessa_dalla_direzione_e_revocata(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    amm, ha_vecchio = env.utente(az, A)
    operatore, _ = env.utente(az, O)
    assert env.client.get(env.url(az, operatore), headers=ha_vecchio).status_code == 200, "positivo: prima"
    # Concessione: l'A perde la gestione degli account ordinari, il vecchio ticket e subito invalido.
    r = sostituisci(env, az, hd, amm, "eccezioni", [deny(CH, az.s1)])
    assert r.status_code == 200 and r.json()["exceptions"][0]["effect"] == "deny"
    assert env.client.get(env.url(az, operatore), headers=ha_vecchio).status_code == 401
    ticket_deny = env.intestazioni(az, amm)
    corpo = {"reason_code": "prova"}
    se = {**ticket_deny, **env.se(az, operatore)}
    risposte = [
        env.client.get(env.url(az), headers=ticket_deny),
        env.client.get(env.url(az, operatore), headers=ticket_deny),
        env.crea(az, ticket_deny, O, [az.s1]),
        env.client.patch(env.url(az, operatore), headers=se, json={"display_name": "x"}),
        env.client.post(env.url(az, operatore, "suspend"), headers=se, json=corpo),
    ]
    assert [x.status_code for x in risposte] == [403] * 5, [x.text for x in risposte]
    assert env.stato(az, operatore)[0] == "attivo" and _ultimo(env).reason_code == "permesso_negato"
    # Revoca via PUT: il deny e una riduzione, la sua revoca una concessione: stessa revisione, ticket valido.
    revisione = env.stato(az, amm)[2]
    r = sostituisci(env, az, hd, amm, "eccezioni", [])
    assert r.status_code == 200 and r.json()["exceptions"] == []
    assert attive(env, az, "permission_exception", amm) == 0
    assert env.stato(az, amm)[2] == revisione, "revoca di un deny: nessun cambio di revisione"
    assert env.client.get(env.url(az, operatore), headers=ticket_deny).status_code == 200, "ripristinato"
    assert env.client.get(env.url(az, operatore), headers=ha_vecchio).status_code == 401, "vecchio ticket"
    nuovo = env.intestazioni(az, amm)
    assert env.client.get(env.url(az), headers=nuovo).status_code == 200
    assert env.crea(az, nuovo, O, [az.s1]).status_code == 201
    storico = stato_db(env, az, "SELECT count(*) FROM permission_exception WHERE account_id = %s", amm)
    assert storico == [(1,)], "la voce revocata resta nello storico"


@pytest.mark.parametrize("tipo", sorted(permessi.DELEGA_COPRE))
def test_ca_lif_007_01_delega_per_sede_concessa_e_revocata(env: Env, tipo: str) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1, az.s2])
    chiave = CHIAVE_DELEGA[tipo]
    base = attore_db(env, az, amm)
    assert base is not None and not permessi.consentito(base, chiave, az.s1), "senza delega: negato"
    assert sostituisci(env, az, hd, amm, "deleghe", [delega(tipo, az.s1)]).status_code == 200
    a = attore_db(env, az, amm)
    assert a is not None
    assert permessi.consentito(a, chiave, az.s1) is True, "sulla sede delegata"
    assert permessi.consentito(a, chiave, az.s2) is False, "non sull'altra sede"
    altro = next(t for t in permessi.DELEGA_COPRE if t != tipo)
    assert permessi.consentito(a, CHIAVE_DELEGA[altro], az.s1) is False, "non sull'altro tipo di delega"
    vecchio = env.intestazioni(az, amm)
    revisione = env.stato(az, amm)[2]
    assert sostituisci(env, az, hd, amm, "deleghe", []).status_code == 200
    a = attore_db(env, az, amm)
    assert a is not None and permessi.consentito(a, chiave, az.s1) is False, "revocata: negato"
    assert attive(env, az, "delegation", amm) == 0
    assert env.stato(az, amm)[2] == revisione + 1, "la revoca di una delega e una riduzione"
    assert env.client.get(env.url(az), headers=vecchio).status_code == 401, "vecchio ticket"
    assert env.client.get(env.url(az), headers=env.intestazioni(az, amm)).status_code == 200, "nuovo ticket"


def test_ca_lif_007_01_solo_la_direzione_concede_e_revoca_eccezioni_e_deleghe(env: Env) -> None:
    """Chi non e Direzione non puo concedere ne revocare: 403 prima di leggere il bersaglio."""
    az = env.azienda()
    _, hd = env.utente(az, D)
    amm, _ = env.utente(az, A)
    assert sostituisci(env, az, hd, amm, "eccezioni", [deny(CH, az.s1)]).status_code == 200
    assert sostituisci(env, az, hd, amm, "deleghe", [delega("gdpr", az.s1)]).status_code == 200
    for ruolo in (A, O):
        _, h = env.utente(az, ruolo)
        for cosa, voci in (("eccezioni", []), ("deleghe", []), ("eccezioni", [deny(CH, az.s1)])):
            r = sostituisci(env, az, h, amm, cosa, voci, versione=1)
            assert r.status_code == 403 and _ultimo(env).reason_code == "ruolo_non_consentito"
    assert attive(env, az, "permission_exception", amm) == 1, "nessuna revoca"
    assert attive(env, az, "delegation", amm) == 1, "nessuna revoca"


# ===== audit: concessione, revoca e negazioni =====


def test_ca_lif_007_01_audit_di_concessione_revoca_e_negazioni_senza_dati_personali(env: Env) -> None:
    az = env.azienda()
    d, hd = env.utente(az, D, [az.s1, az.s2])
    amm, _ = env.utente(az, A, [az.s1])
    lontano, _ = env.utente(az, O, [az.s2])
    altra = env.azienda()
    # Concessione e revoca.
    assert sostituisci(env, az, hd, amm, "eccezioni", [deny(CH, az.s1)]).status_code == 200
    assert sostituisci(env, az, hd, amm, "eccezioni", []).status_code == 200
    assert sostituisci(env, az, hd, amm, "deleghe", [delega("gdpr", az.s1)]).status_code == 200
    assert sostituisci(env, az, hd, amm, "deleghe", []).status_code == 200
    esiti = [(e.action_code, e.outcome, e.object_code, e.scope_site_id) for e in env.audit.eventi]
    assert esiti == [
        ("permessi.eccezione.concessa", "consentito", f"{CH}:deny", az.s1),
        ("permessi.eccezione.revocata", "consentito", f"{CH}:deny", az.s1),
        ("permessi.delega.concessa", "consentito", "gdpr", az.s1),
        ("permessi.delega.revocata", "consentito", "gdpr", az.s1),
    ]
    assert all(e.actor_ref == d and e.target_ref == amm and e.tenant_ref == az.id for e in env.audit.eventi)
    # Negazioni: una per ogni frase della CA, ciascuna con il suo codice.
    env.audit.eventi.clear()
    _, ha = env.utente(az, A, [az.s1])
    assert env.client.get(env.url(az, lontano), headers=ha).status_code == 404  # fuori sede
    _, hd1 = env.utente(az, D, [az.s1])
    multi, _ = env.utente(az, A, [az.s1, az.s2])
    assert (
        sostituisci(env, az, hd1, multi, "eccezioni", [deny(CH, az.s1)]).status_code == 403
    )  # mandato parziale
    assert env.client.get(env.url(altra, lontano), headers=ha).status_code == 404  # fuori azienda
    stat = {"permission_key": "statistiche.consultare", "site_id": str(az.s1), "effect": "deny"}
    assert sostituisci(env, az, hd, amm, "eccezioni", [stat]).status_code == 403  # statistiche
    assert sostituisci(env, az, ha, amm, "eccezioni", [], versione=1).status_code == 403  # non Direzione
    codici = [(e.outcome, e.reason_code) for e in env.audit.eventi]
    assert codici == [
        ("negato", "bersaglio_fuori_ambito"),
        ("negato", "ambito_insufficiente"),
        ("negato", "tenant_diverso"),
        ("negato", "non_delegabile"),
        ("negato", "ruolo_non_consentito"),
    ]
    # Nessun dato personale: solo codici e riferimenti; ne il nome ne lo username compaiono mai.
    testo = repr(env.audit.eventi)
    assert "Nome sintetico" not in testo and "intruso" not in testo
    nomi = [r[0] for r in stato_db(env, az, "SELECT username_normalized FROM account")]
    assert nomi and not any(n in testo for n in nomi)
