"""API degli account (W-SEC-002; REQ-SEC-002, CA-SEC-002-01, TV-SEC-002; HCM-04 SV-02/03/09/12;
HCM-08 API-T05/T07; HCM-14 ST-01/02/03).

Ruolo applicativo reale (non proprietario, RLS forzata), aziende e account sintetici, autenticatore di prova
solo in `tests/`. Ogni test usa aziende nuove: nessun effetto fra test. Ogni prova negativa ha il suo
controllo positivo.
"""

from __future__ import annotations

import asyncio
import uuid
from collections.abc import Iterator
from datetime import timedelta
from typing import Any

import pytest
import structlog
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from hcm_backend import account, db, identita, migrate, realtime
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import (
    HASH_SINTETICO,
    T0,
    AutenticatoreProva,
    Azienda,
    CatturaAudit,
    ImpattiFinti,
    Orologio,
    azienda_nuova,
    inserisci,
    riga,
    righe,
    senza_correlazione,
)

pytestmark = pytest.mark.db
D, A, O = identita.DIREZIONE, identita.AMMINISTRATIVO, identita.OPERATORE  # noqa: E741


class Env:
    def __init__(self, owner: str, dsn: str, client: TestClient) -> None:
        self.owner, self.dsn, self.client = owner, dsn, client
        self.auth, self.audit, self.impatti, self.orologio = (
            AutenticatoreProva(),
            CatturaAudit(),
            ImpattiFinti(),
            Orologio(),
        )

    def azienda(self) -> Azienda:
        return azienda_nuova(self.owner)

    def utente(
        self, az: Azienda, ruolo: str, sedi: list[uuid.UUID] | None = None, stato: str = "attivo"
    ) -> tuple[uuid.UUID, dict[str, str]]:
        """Account sintetico attivo (ambito S1 se non indicato) e le sue intestazioni di accesso."""
        sedi = sedi if sedi is not None else [az.s1]
        account_id = inserisci(self.owner, az, ruolo, sedi, stato)
        return account_id, self.intestazioni(az, account_id)

    def intestazioni(self, az: Azienda, account_id: uuid.UUID | None, **extra: str) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.auth.emetti(az.id, account_id)}", **extra}

    def url(self, az: Azienda | uuid.UUID, *parti: Any) -> str:
        tenant = az.id if isinstance(az, Azienda) else az
        return "/".join([f"/api/v1/tenants/{tenant}/accounts", *map(str, parti)]).rstrip("/")

    def versione(self, az: Azienda, account_id: uuid.UUID) -> int:
        r = riga(self.owner, az, "SELECT version FROM account WHERE id = %s", account_id)
        assert r is not None
        return int(r[0])

    def stato(self, az: Azienda, account_id: uuid.UUID) -> tuple[Any, ...]:
        r = riga(
            self.owner,
            az,
            "SELECT status, version, auth_revision, display_name FROM account WHERE id = %s",
            account_id,
        )
        assert r is not None
        return r

    def crea(
        self,
        az: Azienda | uuid.UUID,
        h: dict[str, str],
        ruolo: str,
        sedi: list[uuid.UUID],
        nome: str | None = None,
    ) -> Any:
        return self.client.post(
            self.url(az),
            headers=h,
            json={
                "username": f"nuovo-{uuid.uuid4().hex[:10]}",
                "display_name": nome or "Nome sintetico",
                "role_code": ruolo,
                "site_ids": [str(s) for s in sedi],
            },
        )

    def se(self, az: Azienda, account_id: uuid.UUID) -> dict[str, str]:
        return {"If-Match": f'"{self.versione(az, account_id)}"'}


@pytest.fixture(scope="module")
def env(owner_dsn: str, app_dsn: str) -> Iterator[Env]:
    migrate.run(owner_dsn, "upgrade", "head")
    holder: dict[str, Env] = {}

    class Ponte:
        """Inoltra a Env, creato dopo l'app (servono auth, audit e impatti gia legati all'app)."""

        def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
            return holder["e"].auth.verifica_ticket(ticket)

        def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
            return holder["e"].auth.consentito(sessione, ambito)

        def registra(self, evento: Any) -> None:
            holder["e"].audit.registra(evento)

        async def analizza(
            self, conn: Any, tenant_id: uuid.UUID, account_id: uuid.UUID
        ) -> list[account.Impatto]:
            return await holder["e"].impatti.analizza(conn, tenant_id, account_id)

        def __call__(self) -> Any:
            return holder["e"].orologio()

    ponte = Ponte()
    app = create_app(
        Settings(database_url=app_dsn, environment="test", origini_ws=("https://hub.prova",)),
        autorizzazione=ponte,
        registro_audit=ponte,
        impatti=ponte,
        orologio=ponte,
    )
    with TestClient(app) as client:
        holder["e"] = Env(owner_dsn, app_dsn, client)
        yield holder["e"]
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def pulizia(env: Env) -> None:
    env.audit.eventi.clear()
    env.impatti.risultato, env.impatti.errore = [], None
    env.impatti.chiamate.clear()
    env.orologio.ora = T0


def conta_account(env: Env, az: Azienda) -> int:
    r = riga(env.owner, az, "SELECT count(*) FROM account")
    assert r is not None
    return int(r[0])


# =============================== matrice D/A/O x D/A/O x stessa sede/altra sede/altro tenant ==========


@pytest.mark.parametrize("sede", ["stessa", "altra"])
@pytest.mark.parametrize("bersaglio", [D, A, O])
@pytest.mark.parametrize("attore", [D, A, O])
def test_matrice_creazione(env: Env, attore: str, bersaglio: str, sede: str) -> None:
    az = env.azienda()
    _, h = env.utente(az, attore)  # ambito: sola sede S1
    prima = conta_account(env, az)
    r = env.crea(az, h, bersaglio, [az.s1 if sede == "stessa" else az.s2])
    consentito = sede == "stessa" and (attore == D or (attore == A and bersaglio != D))
    if consentito:
        assert r.status_code == 201, r.text
        assert conta_account(env, az) == prima + 1
        assert r.json()["account"]["status"] == "in_attesa"
        assert r.json()["account"]["role_code"] == bersaglio
    else:
        assert r.status_code == 403, r.text
        assert r.json()["code"] == "non_consentito"
        assert conta_account(env, az) == prima, "nessun effetto"
        assert env.audit.eventi[-1].outcome == "negato", "la negazione e registrata"


@pytest.mark.parametrize("attore", [D, A, O])
def test_altro_tenant_percorso_diverso_dall_identita_404_uniforme(env: Env, attore: str) -> None:
    alfa, beta = env.azienda(), env.azienda()
    _, h = env.utente(alfa, attore)
    bersaglio, _ = env.utente(beta, O)
    stato_prima = env.stato(beta, bersaglio)
    ignoto = uuid.uuid4()
    inesistente = env.client.get(env.url(alfa, ignoto), headers=h)
    assert inesistente.status_code == 404 or attore == O
    richieste = [
        ("GET", env.url(beta), None),
        (
            "POST",
            env.url(beta),
            {"username": "abc", "display_name": "x", "role_code": O, "site_ids": [str(beta.s1)]},
        ),
        ("GET", env.url(beta, bersaglio), None),
        ("PATCH", env.url(beta, bersaglio), {"display_name": "intruso"}),
        ("POST", env.url(beta, bersaglio, "suspend"), {"reason_code": "prova"}),
        ("POST", env.url(beta, bersaglio, "deactivate"), {"reason_code": "prova"}),
        ("POST", env.url(beta, bersaglio, "reactivate"), None),
    ]
    corpi = []
    for metodo, url, corpo in richieste:
        r = env.client.request(metodo, url, headers={**h, "If-Match": '"1"'}, json=corpo)
        assert r.status_code == 404, (metodo, url, r.text)
        assert r.headers["content-type"] == "application/problem+json"
        corpi.append(senza_correlazione(r.json()))
    assert all(c == corpi[0] for c in corpi), "stessa risposta per ogni rotta"
    assert corpi[0]["code"] == "risorsa_non_disponibile"
    assert env.stato(beta, bersaglio) == stato_prima, "nessun effetto sull'altra azienda"
    # Con il proprio tenant nel percorso, un id dell'altra azienda e invisibile (RLS), non vietato.
    if attore != O:
        r = env.client.get(env.url(alfa, bersaglio), headers=h)
        assert r.status_code == 404 and senza_correlazione(r.json()) == corpi[0]


# =============================== SV-02, SV-03, SV-09: creazione e modifica ============================


def test_sv02_amministrativo_crea_e_modifica_operatore_e_amministrativo_nella_propria_sede(env: Env) -> None:
    az = env.azienda()
    _, h = env.utente(az, A)
    for ruolo in (O, A):
        r = env.crea(az, h, ruolo, [az.s1], nome="Prima")
        assert r.status_code == 201, r.text
        creato = r.json()["account"]
        assert r.headers["etag"] == '"1"' and creato["version"] == 1
        assert r.headers["location"].endswith(f"/accounts/{creato['id']}")
        p = env.client.patch(
            env.url(az, creato["id"]),
            headers={**h, "If-Match": r.headers["etag"]},
            json={"display_name": "Dopo"},
        )
        assert p.status_code == 200, p.text
        assert p.json()["display_name"] == "Dopo" and p.json()["version"] == 2 and p.headers["etag"] == '"2"'
        assert env.stato(az, uuid.UUID(creato["id"]))[3] == "Dopo"


def test_sv03_amministrativo_non_crea_direzione_ne_cambia_ruolo(env: Env) -> None:
    az = env.azienda()
    _, h = env.utente(az, A)
    r = env.crea(az, h, D, [az.s1])
    assert r.status_code == 403
    assert env.audit.eventi[-1].action_code == "account.create" and env.audit.eventi[-1].outcome == "negato"
    operatore, _ = env.utente(az, O)
    for hh in (h, env.utente(az, D)[1]):
        p = env.client.patch(
            env.url(az, operatore), headers={**hh, **env.se(az, operatore)}, json={"role_code": D}
        )
        assert p.status_code == 403, "il ruolo non cambia mai, nemmeno per D"
    assert env.stato(az, operatore)[0] == "attivo"
    r = riga(env.owner, az, "SELECT role_code FROM account WHERE id = %s", operatore)
    assert r == (O,)
    # Campi sconosciuti: 422, non ignorati in silenzio.
    for corpo in ({"status": "attivo"}, {"display_name": "x", "auth_revision": 9}, {}):
        p = env.client.patch(env.url(az, operatore), headers={**h, **env.se(az, operatore)}, json=corpo)
        assert p.status_code == 422, corpo


def test_sv09_creazione_con_password_temporanea(env: Env, capsys: pytest.CaptureFixture[str]) -> None:
    az = env.azienda()
    attore, h = env.utente(az, D)
    env.orologio.ora = T0
    with structlog.testing.capture_logs() as log:
        r = env.crea(az, h, O, [az.s1])
        elenco = env.client.get(env.url(az), headers=h)
    assert r.status_code == 201
    corpo = r.json()
    password = corpo["password_temporanea"]
    assert len(password) >= 16 and not set(password) & set("IlO01")
    assert corpo["temp_expires_at"].startswith("2030-01-10T08:00:00"), "72 ore (TBD-22 provvisorio)"
    assert r.headers["cache-control"] == "no-store"
    nuovo = uuid.UUID(corpo["account"]["id"])
    cred = riga(
        env.owner,
        az,
        "SELECT password_hash, must_change, temp_expires_at, algorithm_params "
        "FROM credential WHERE account_id = %s",
        nuovo,
    )
    assert cred is not None
    hash_salvato, da_cambiare, scade, parametri = cred
    assert hash_salvato.startswith("$argon2id$") and password not in hash_salvato
    assert da_cambiare is True and scade == T0 + timedelta(hours=72) and parametri.startswith("argon2id;")
    assert env.stato(az, nuovo)[0] == "in_attesa", "attivo solo al primo cambio password (W-SEC-003)"
    # Scadenza provata sui dati salvati: 72 h esatte valida, 72 h + 1 s no.
    stato = account.StatoCredenziale(da_cambiare, scade)
    assert account.credenziale_utilizzabile(stato, T0 + timedelta(hours=72))
    assert not account.credenziale_utilizzabile(stato, T0 + timedelta(hours=72, seconds=1))
    # Mai la password o l'hash: log, audit, storico, risposte successive, uscita standard.
    segreti = (password, hash_salvato)
    fuori = capsys.readouterr()
    tracce = [repr(log), repr(env.audit.eventi), fuori.out, fuori.err, elenco.text]
    tracce.append(repr(righe(env.owner, az, "SELECT * FROM account_status_event")))
    tracce.append(repr(riga(env.owner, az, "SELECT * FROM account WHERE id = %s", nuovo)))
    for segreto in segreti:
        for traccia in tracce:
            assert segreto not in traccia
    assert "password" not in elenco.text and "hash" not in elenco.text and "credential" not in elenco.text
    assert any(e.action_code == "account.create" and e.outcome == "consentito" for e in env.audit.eventi)
    assert attore in {e.actor_ref for e in env.audit.eventi}


def test_username_duplicato_409_senza_rifletterlo_e_per_azienda(env: Env) -> None:
    alfa, beta = env.azienda(), env.azienda()
    _, ha = env.utente(alfa, D)
    _, hb = env.utente(beta, D)
    corpo = {"username": "Mario.Rossi", "display_name": "x", "role_code": O, "site_ids": [str(alfa.s1)]}
    assert env.client.post(env.url(alfa), headers=ha, json=corpo).status_code == 201
    duplicato = env.client.post(
        env.url(alfa), headers=ha, json={**corpo, "username": "\uff2d\uff21\uff32\uff29\uff2f.rossi"}
    )
    assert duplicato.status_code == 409 and duplicato.json()["code"] == "conflitto_risorsa"
    assert "mario" not in duplicato.text.lower()
    assert riga(
        env.owner, alfa, "SELECT count(*) FROM account WHERE username_normalized = 'mario.rossi'"
    ) == (1,)
    altra = env.client.post(env.url(beta), headers=hb, json={**corpo, "site_ids": [str(beta.s1)]})
    assert altra.status_code == 201, "lo username e univoco per azienda"
    brutto = env.client.post(env.url(alfa), headers=ha, json={**corpo, "username": "con spazio"})
    assert brutto.status_code == 422


# =============================== ST-02, API-T05: sede diversa, modifica globale fuori scope ===========


def test_st02_sede_diversa_account_assente_e_404_uniforme(env: Env) -> None:
    az = env.azienda()
    _, h = env.utente(az, A)  # ambito S1
    lontano, _ = env.utente(az, O, [az.s2])
    vicino, _ = env.utente(az, O, [az.s1])
    elenco = env.client.get(env.url(az), headers=h).json()["items"]
    ids = {i["id"] for i in elenco}
    assert str(vicino) in ids and str(lontano) not in ids, "positivo: la propria sede si vede"
    assert env.client.get(env.url(az, vicino), headers=h).status_code == 200
    assert env.client.get(env.url(az, lontano), headers=h).status_code == 404
    ignoto = env.client.get(env.url(az, uuid.uuid4()), headers=h)
    prima = env.stato(az, lontano)
    azioni = [
        env.client.patch(env.url(az, lontano), headers={**h, "If-Match": '"1"'}, json={"display_name": "x"}),
        env.client.post(
            env.url(az, lontano, "suspend"), headers={**h, "If-Match": '"1"'}, json={"reason_code": "prova"}
        ),
        env.client.post(env.url(az, lontano, "reactivate"), headers={**h, "If-Match": '"1"'}),
        env.client.post(
            env.url(az, lontano, "deactivate"),
            headers={**h, "If-Match": '"1"'},
            json={"reason_code": "prova"},
        ),
    ]
    for r in azioni:
        assert r.status_code == 404 and senza_correlazione(r.json()) == senza_correlazione(ignoto.json())
    assert env.stato(az, lontano) == prima
    # Filtro per sede fuori ambito: nessun risultato, non un errore.
    assert env.client.get(env.url(az), headers=h, params={"site_id": str(az.s2)}).json()["items"] == []


def test_api_t05_amministrativo_non_modifica_globalmente_un_account_multisede(env: Env) -> None:
    az = env.azienda()
    _, ha = env.utente(az, A)  # S1
    _, hd = env.utente(az, D, [az.s1, az.s2])
    multi, _ = env.utente(az, O, [az.s1, az.s2])
    prima = env.stato(az, multi)
    vista = env.client.get(env.url(az, multi), headers=ha).json()
    assert vista["site_ids"] == [str(az.s1)], "le sedi fuori ambito non si rivelano"
    versione = {"If-Match": f'"{prima[1]}"'}
    for r in (
        env.client.patch(env.url(az, multi), headers={**ha, **versione}, json={"display_name": "globale"}),
        env.client.patch(env.url(az, multi), headers={**ha, **versione}, json={"site_ids": [str(az.s1)]}),
        env.client.post(
            env.url(az, multi, "suspend"), headers={**ha, **versione}, json={"reason_code": "prova"}
        ),
        env.client.post(
            env.url(az, multi, "deactivate"), headers={**ha, **versione}, json={"reason_code": "prova"}
        ),
    ):
        assert r.status_code == 403, r.text
        assert "display_name" not in r.text and str(az.s2) not in r.text, "nessuna fuga"
    assert env.stato(az, multi) == prima, "nessun cambiamento"
    # Positivo: D copre entrambe le sedi.
    ok = env.client.patch(env.url(az, multi), headers={**hd, **versione}, json={"display_name": "globale"})
    assert ok.status_code == 200 and ok.json()["site_ids"] == sorted([str(az.s1), str(az.s2)])


def test_ambiti_assegnati_dentro_quelli_dell_attore_e_modifica_degli_ambiti(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    _, ha = env.utente(az, A, [az.s1])
    operatore, _ = env.utente(az, O, [az.s1])
    fuori = env.client.patch(
        env.url(az, operatore), headers={**ha, **env.se(az, operatore)}, json={"site_ids": [str(az.s2)]}
    )
    assert fuori.status_code == 403, "A non assegna sedi che non ha"
    dentro = env.client.patch(
        env.url(az, operatore),
        headers={**hd, **env.se(az, operatore)},
        json={"site_ids": [str(az.s1), str(az.s2)]},
    )
    assert dentro.status_code == 200 and len(dentro.json()["site_ids"]) == 2
    assert riga(env.owner, az, "SELECT auth_revision FROM account WHERE id = %s", operatore) == (2,)
    ridotto = env.client.patch(
        env.url(az, operatore), headers={**hd, **env.se(az, operatore)}, json={"site_ids": [str(az.s2)]}
    )
    assert ridotto.json()["site_ids"] == [str(az.s2)]
    # La revoca conserva lo storico: la riga di S1 resta con revoked_at.
    storico = righe(
        env.owner,
        az,
        "SELECT site_id, revoked_at IS NOT NULL FROM account_site_scope "
        "WHERE account_id = %s ORDER BY granted_at",
        operatore,
    )
    assert {(s, rev) for s, rev in storico} >= {(az.s1, True), (az.s2, False)}
    assert (
        env.client.patch(
            env.url(az, operatore), headers={**hd, **env.se(az, operatore)}, json={"site_ids": []}
        ).status_code
        == 422
    )
    r = env.crea(az, ha, O, [az.s1, az.s2])
    assert r.status_code == 403, "creare con una sede non propria e negato"


# =============================== auto-escalation e ultimo D ===========================================


def test_nessuna_auto_escalation(env: Env) -> None:
    az = env.azienda()
    admin, ha = env.utente(az, A)
    direttore, hd = env.utente(az, D, [az.s1, az.s2])
    for chi, h, sedi in ((admin, ha, [az.s1, az.s2]), (direttore, hd, [az.s1])):
        r = env.client.patch(
            env.url(az, chi), headers={**h, **env.se(az, chi)}, json={"site_ids": [str(s) for s in sedi]}
        )
        assert r.status_code == 403, "nessuno modifica il proprio ambito"
        r = env.client.patch(env.url(az, chi), headers={**h, **env.se(az, chi)}, json={"role_code": D})
        assert r.status_code == 403, "nessuno modifica il proprio ruolo"
        for azione in ("suspend", "deactivate"):
            r = env.client.post(
                env.url(az, chi, azione), headers={**h, **env.se(az, chi)}, json={"reason_code": "prova"}
            )
            assert r.status_code == 409 and r.json()["code"] == "transizione_non_valida"
        r = env.client.post(env.url(az, chi, "reactivate"), headers={**h, **env.se(az, chi)})
        assert r.status_code == 403
        assert env.stato(az, chi)[0] == "attivo"
    # Positivo: il proprio nome si puo cambiare.
    ok = env.client.patch(
        env.url(az, admin), headers={**ha, **env.se(az, admin)}, json={"display_name": "Nuovo nome"}
    )
    assert ok.status_code == 200


def test_ultimo_direzione_gara_tra_due_sospensioni_incrociate(env: Env) -> None:
    """TST-008: due D si sospendono a vicenda in parallelo: ne resta sempre uno attivo."""
    from hcm_backend.audit import RegistroAuditLog

    async def gara(az: Azienda, d1: uuid.UUID, d2: uuid.UUID) -> tuple[str, str]:
        engine = db.make_engine(env.dsn)
        servizio = account.ServizioAccount(engine, RegistroAuditLog())
        motivo = account.MotivoStato(reason_code="prova")

        async def una(chi: uuid.UUID, chi_sospende: uuid.UUID) -> str:
            sessione = realtime.Sessione(uuid.uuid4().hex, az.id, chi)
            try:
                await servizio.cambia_stato(
                    sessione, chi_sospende, account.Azione.SOSPENDI, env.versione(az, chi_sospende), motivo
                )
            except account.ErroreAccount as exc:
                return exc.__class__.__name__
            return "ok"

        try:
            return await asyncio.gather(una(d1, d2), una(d2, d1))
        finally:
            await engine.dispose()

    for _ in range(6):
        az = env.azienda()
        d1, _ = env.utente(az, D)
        d2, _ = env.utente(az, D)
        esiti = asyncio.run(gara(az, d1, d2))
        assert sorted(esiti) == ["NonAutenticato", "ok"] or sorted(esiti) == ["TransizioneNonValida", "ok"], (
            esiti
        )
        attivi = riga(
            env.owner, az, "SELECT count(*) FROM account WHERE role_code = 'direzione' AND status = 'attivo'"
        )
        assert attivi == (1,), "mai zero D attivi"


def test_a_non_gestisce_i_direzione(env: Env) -> None:
    az = env.azienda()
    _, ha = env.utente(az, A)
    direttore, _ = env.utente(az, D)
    prima = env.stato(az, direttore)
    for url, corpo in (
        (env.url(az, direttore), None),
        (env.url(az, direttore, "suspend"), {"reason_code": "prova"}),
        (env.url(az, direttore, "deactivate"), {"reason_code": "prova"}),
        (env.url(az, direttore, "reactivate"), None),
    ):
        r = env.client.request(
            "PATCH" if url.endswith(str(direttore)) else "POST",
            url,
            headers={**ha, **env.se(az, direttore)},
            json=corpo or {"display_name": "x"},
        )
        assert r.status_code == 403
    assert env.stato(az, direttore) == prima


# =============================== transizioni, versione, precondizioni ================================


def test_ciclo_di_vita_sospensione_riattivazione_disattivazione(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    s = env.client.post(
        env.url(az, operatore, "suspend"),
        headers={**hd, **env.se(az, operatore)},
        json={"reason_code": "controllo", "reason_note": "nota sintetica"},
    )
    assert s.status_code == 200, s.text
    assert s.json()["account"]["status"] == "sospeso" and s.json()["impatti"] == []
    assert s.headers["etag"] == '"2"'
    assert env.stato(az, operatore)[:3] == ("sospeso", 2, 2), (
        "stato, versione e auth_revision nella stessa transazione"
    )
    eventi = righe(
        env.owner,
        az,
        "SELECT from_status, to_status, reason_code, reason_note "
        "FROM account_status_event WHERE account_id = %s",
        operatore,
    )
    assert eventi == [("attivo", "sospeso", "controllo", "nota sintetica")]
    again = env.client.post(
        env.url(az, operatore, "suspend"),
        headers={**hd, **env.se(az, operatore)},
        json={"reason_code": "controllo"},
    )
    assert again.status_code == 409 and again.json()["code"] == "transizione_non_valida"
    r = env.client.post(env.url(az, operatore, "reactivate"), headers={**hd, **env.se(az, operatore)})
    assert r.status_code == 200 and r.json()["account"]["status"] == "attivo"
    assert env.stato(az, operatore)[:3] == ("attivo", 3, 3), "la riattivazione incrementa auth_revision"
    d = env.client.post(
        env.url(az, operatore, "deactivate"),
        headers={**hd, **env.se(az, operatore)},
        json={"reason_code": "cessato"},
    )
    assert d.status_code == 200 and d.json()["account"]["status"] == "disattivato"
    for azione in ("suspend", "deactivate", "reactivate"):  # terminale
        r = env.client.post(
            env.url(az, operatore, azione),
            headers={**hd, **env.se(az, operatore)},
            json={"reason_code": "prova"},
        )
        assert r.status_code == 409 and r.json()["code"] == "transizione_non_valida", azione
    storico = righe(
        env.owner,
        az,
        "SELECT to_status FROM account_status_event WHERE account_id = %s ORDER BY recorded_at, to_status",
        operatore,
    )
    assert {s for (s,) in storico} == {"sospeso", "attivo", "disattivato"}


def test_account_in_attesa_riattivato_torna_in_attesa(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    creato = env.crea(az, hd, O, [az.s1]).json()["account"]["id"]
    uid = uuid.UUID(creato)
    hh = {**hd, **env.se(az, uid)}
    assert (
        env.client.post(env.url(az, uid, "suspend"), headers=hh, json={"reason_code": "prova"}).status_code
        == 200
    )
    r = env.client.post(env.url(az, uid, "reactivate"), headers={**hd, **env.se(az, uid)})
    assert r.json()["account"]["status"] == "in_attesa", "password mai cambiata: non diventa attivo"


def test_versione_e_precondizioni(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    url = env.url(az, operatore)
    assert env.client.patch(url, headers=hd, json={"display_name": "x"}).status_code == 428
    for azione, corpo in (
        ("suspend", {"reason_code": "prova"}),
        ("reactivate", None),
        ("deactivate", {"reason_code": "prova"}),
    ):
        r = env.client.post(f"{url}/{azione}", headers=hd, json=corpo)
        assert r.status_code == 428 and r.json()["code"] == "precondizione_richiesta", azione
    for cattivo in ("*", "abc", ""):
        assert (
            env.client.patch(url, headers={**hd, "If-Match": cattivo}, json={"display_name": "x"}).status_code
            == 428
        )
    vecchia = env.versione(az, operatore)
    assert (
        env.client.patch(
            url, headers={**hd, "If-Match": f'"{vecchia}"'}, json={"display_name": "uno"}
        ).status_code
        == 200
    )
    r = env.client.patch(url, headers={**hd, "If-Match": f'"{vecchia}"'}, json={"display_name": "due"})
    assert r.status_code == 412 and r.json()["code"] == "versione_diversa"
    for azione, corpo in (("suspend", {"reason_code": "prova"}), ("deactivate", {"reason_code": "prova"})):
        r = env.client.post(f"{url}/{azione}", headers={**hd, "If-Match": f'"{vecchia}"'}, json=corpo)
        assert r.status_code == 412, azione
    assert env.stato(az, operatore)[0] == "attivo" and env.stato(az, operatore)[3] == "uno"
    # Il motivo e obbligatorio per sospendere e disattivare.
    for azione in ("suspend", "deactivate"):
        assert (
            env.client.post(f"{url}/{azione}", headers={**hd, **env.se(az, operatore)}, json={}).status_code
            == 422
        )


def test_modifica_concorrente_una_sola_vince(env: Env) -> None:
    az = env.azienda()
    direttore, _ = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    versione = env.versione(az, operatore)

    async def prova() -> list[str]:
        engine = db.make_engine(env.dsn)
        from hcm_backend.audit import RegistroAuditLog

        servizio = account.ServizioAccount(engine, RegistroAuditLog())
        sessione = realtime.Sessione(uuid.uuid4().hex, az.id, direttore)

        async def una(nome: str) -> str:
            try:
                await servizio.modifica(
                    sessione, operatore, account.ModificaAccount(display_name=nome), versione
                )
            except account.ErroreAccount as exc:
                return exc.__class__.__name__
            return "ok"

        try:
            return await asyncio.gather(*(una(f"n{i}") for i in range(4)))
        finally:
            await engine.dispose()

    esiti = asyncio.run(prova())
    assert sorted(esiti) == ["VersioneDiversa"] * 3 + ["ok"], esiti
    assert env.versione(az, operatore) == versione + 1


# =============================== identita: stato dal DB a ogni richiesta, WS, sospensione =============


@pytest.mark.parametrize("stato", ["in_attesa", "sospeso", "disattivato"])
def test_attore_non_attivo_401_uniforme(env: Env, stato: str) -> None:
    az = env.azienda()
    _, h = env.utente(az, D, stato=stato)
    senza_account = env.intestazioni(az, None)
    altra = env.azienda()
    estraneo = inserisci(env.owner, altra, D, [altra.s1])
    corpi = []
    for intestazioni in (
        h,
        senza_account,
        env.intestazioni(az, estraneo),
        env.intestazioni(az, uuid.uuid4()),
    ):
        r = env.client.get(env.url(az), headers=intestazioni)
        assert r.status_code == 401 and r.json()["code"] == "non_autenticato"
        corpi.append(senza_correlazione(r.json()))
    assert all(c == corpi[0] for c in corpi)
    _, attivo = env.utente(az, D)
    assert env.client.get(env.url(az), headers=attivo).status_code == 200, "positivo"


def test_operatore_non_gestisce_nessuno_e_non_legge(env: Env) -> None:
    az = env.azienda()
    _, ho = env.utente(az, O)
    altro, _ = env.utente(az, O)
    assert env.client.get(env.url(az), headers=ho).status_code == 403
    assert env.client.get(env.url(az, altro), headers=ho).status_code == 403
    assert (
        env.client.patch(
            env.url(az, altro), headers={**ho, **env.se(az, altro)}, json={"display_name": "x"}
        ).status_code
        == 403
    )
    assert env.stato(az, altro)[0] == "attivo"


def test_sospensione_ha_effetto_subito_sessione_e_websocket(env: Env) -> None:
    az = env.azienda()
    direttore, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    ticket = env.auth.emetti(az.id, operatore)
    ho = {"Authorization": f"Bearer {ticket}"}
    eventi = {"ambito": "tenant", "dopo": 0}
    assert env.client.get("/api/v1/eventi", params=eventi, headers=ho).status_code == 200, "positivo: prima"
    with env.client.websocket_connect(
        f"/api/v1/ws?ticket={ticket}", headers={"origin": "https://hub.prova"}
    ) as ws:
        ws.send_json({"tipo": "subscribe", "ambito": "tenant"})
        assert ws.receive_json()["kind"] == "subscribed"
        r = env.client.post(
            env.url(az, operatore, "suspend"),
            headers={**hd, **env.se(az, operatore)},
            json={"reason_code": "prova"},
        )
        assert r.status_code == 200
        assert ws.receive_json() == {"kind": "session_revoked"}
        with pytest.raises(WebSocketDisconnect) as chiuso:
            ws.receive_json()
        assert chiuso.value.code == 1008
    # Dalla richiesta successiva: stesso ticket, 401 su REST, WebSocket rifiutato; nessuna cache di stato.
    assert env.client.get("/api/v1/eventi", params=eventi, headers=ho).status_code == 401
    with (
        pytest.raises(WebSocketDisconnect),
        env.client.websocket_connect(f"/api/v1/ws?ticket={ticket}", headers={"origin": "https://hub.prova"}),
    ):
        pass
    # Anche un attore sospeso mentre ha il ticket non puo piu agire sugli account.
    assert env.client.get(env.url(az), headers={"Authorization": f"Bearer {ticket}"}).status_code == 401
    assert env.client.get(env.url(az), headers=hd).status_code == 200
    # La riattivazione non riabilita la sessione precedente? Il ticket e di prova: lo stato torna attivo,
    # ma la revisione di autenticazione e avanzata (le sessioni persistenti la useranno: W-SEC-004).
    r = env.client.post(env.url(az, operatore, "reactivate"), headers={**hd, **env.se(az, operatore)})
    assert r.status_code == 200
    assert riga(env.owner, az, "SELECT auth_revision FROM account WHERE id = %s", operatore) == (3,)
    assert direttore


# =============================== SV-12 / aggancio visite ===========================================


def test_sv12_analisi_impatti_chiamata_e_riportata(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    visita = uuid.uuid4()
    env.impatti.risultato = [account.Impatto(tipo="visita_confermata", riferimento_id=visita)]
    r = env.client.post(
        env.url(az, operatore, "suspend"),
        headers={**hd, **env.se(az, operatore)},
        json={"reason_code": "prova"},
    )
    assert r.status_code == 200
    assert r.json()["impatti"] == [{"tipo": "visita_confermata", "riferimento_id": str(visita)}]
    assert env.impatti.chiamate == [(az.id, operatore)]
    assert env.stato(az, operatore)[0] == "sospeso"


def test_sv12_se_l_analisi_fallisce_si_annulla_tutto(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D)
    operatore, _ = env.utente(az, O)
    prima = env.stato(az, operatore)
    n_eventi = righe(env.owner, az, "SELECT count(*) FROM account_status_event")
    n_ambiti = righe(env.owner, az, "SELECT count(*) FROM account_site_scope")
    env.impatti.errore = RuntimeError("guasto sintetico con dettaglio riservato")
    for azione in ("suspend", "deactivate"):
        r = env.client.post(
            env.url(az, operatore, azione),
            headers={**hd, **env.se(az, operatore)},
            json={"reason_code": "prova"},
        )
        assert r.status_code == 503 and r.json()["code"] == "servizio_non_disponibile"
        assert "riservato" not in r.text
    assert env.stato(az, operatore) == prima, "stato, versione e auth_revision invariati"
    assert righe(env.owner, az, "SELECT count(*) FROM account_status_event") == n_eventi
    assert righe(env.owner, az, "SELECT count(*) FROM account_site_scope") == n_ambiti, "nulla cancellato"
    assert conta_account(env, az) == 2
    # La disattivazione senza visite (predefinita) invece riesce.
    env.impatti.errore = None
    ok = env.client.post(
        env.url(az, operatore, "deactivate"),
        headers={**hd, **env.se(az, operatore)},
        json={"reason_code": "prova"},
    )
    assert ok.status_code == 200


async def _revoca() -> None:
    from starlette.websockets import WebSocket

    class WsFinto:
        def __init__(self) -> None:
            self.inviati: list[Any] = []
            self.chiuso: int | None = None

        async def send_json(self, dati: Any) -> None:
            self.inviati.append(dati)

        async def close(self, code: int) -> None:
            self.chiuso = code

    class Nessuna:
        def verifica_ticket(self, ticket: str) -> realtime.Sessione | None:
            return None

        def consentito(self, sessione: realtime.Sessione, ambito: str) -> bool:
            return True

    hub = realtime.Hub(Nessuna())
    tenant_a, tenant_b, stesso_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    mio, altro_tenant, altro_account = WsFinto(), WsFinto(), WsFinto()
    for ws, sessione in (
        (mio, realtime.Sessione("s1", tenant_a, stesso_id)),
        (altro_tenant, realtime.Sessione("s2", tenant_b, stesso_id)),  # stesso id account, altra azienda
        (altro_account, realtime.Sessione("s3", tenant_a, uuid.uuid4())),
    ):
        hub.aggiungi(ws, sessione)  # type: ignore[arg-type]
    assert await hub.revoca_account(tenant_a, stesso_id) == 1
    assert mio.chiuso == 1008 and mio.inviati == [{"kind": "session_revoked"}]
    assert altro_tenant.chiuso is None and altro_account.chiuso is None
    assert len(hub.connessioni) == 2
    del WebSocket


def test_hub_revoca_account_solo_tenant_e_account_giusti() -> None:
    asyncio.run(_revoca())


# =============================== elenco ============================================================


def test_elenco_paginazione_filtri_e_nessuna_credenziale(env: Env) -> None:
    az = env.azienda()
    _, hd = env.utente(az, D, [az.s1, az.s2])
    creati = [env.utente(az, O, [az.s1 if i % 2 == 0 else az.s2])[0] for i in range(5)]
    sospeso, _ = env.utente(az, O, [az.s1], stato="sospeso")
    visti: list[str] = []
    cursore = None
    for _ in range(10):
        r = env.client.get(
            env.url(az), headers=hd, params={"limit": 2, **({"cursor": cursore} if cursore else {})}
        )
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        corpo = r.json()
        assert corpo["as_of"].startswith("2030-01-07T08:00:00")
        visti += [i["id"] for i in corpo["items"]]
        cursore = corpo["next_cursor"]
        if cursore is None:
            break
    assert len(visti) == len(set(visti)) == 7 and set(map(str, creati)) <= set(visti)
    assert visti == sorted(visti), "ordine stabile"
    solo_sospesi = env.client.get(env.url(az), headers=hd, params={"status": "sospeso"}).json()["items"]
    assert [i["id"] for i in solo_sospesi] == [str(sospeso)]
    per_sede = env.client.get(env.url(az), headers=hd, params={"site_id": str(az.s2)}).json()["items"]
    assert {i["id"] for i in per_sede} >= {str(creati[1]), str(creati[3])} and str(creati[0]) not in {
        i["id"] for i in per_sede
    }
    for voce in env.client.get(env.url(az), headers=hd).json()["items"]:
        assert set(voce) == {
            "id",
            "username",
            "display_name",
            "role_code",
            "status",
            "site_ids",
            "version",
            "created_at",
            "updated_at",
        }
    assert env.client.get(env.url(az), headers=hd, params={"status": "inventato"}).status_code == 422
    assert env.client.get(env.url(az), headers=hd, params={"limit": 0}).status_code == 422


def test_audit_successi_e_negazioni_senza_dati_personali(env: Env) -> None:
    az = env.azienda()
    admin, ha = env.utente(az, A)
    operatore, _ = env.utente(az, O)
    env.client.get(env.url(az, operatore), headers=ha)
    env.client.patch(env.url(az, operatore), headers={**ha, **env.se(az, operatore)}, json={"role_code": D})
    esiti = [(e.action_code, e.outcome) for e in env.audit.eventi]
    assert ("account.read", "consentito") in esiti and ("account.update", "negato") in esiti
    for e in env.audit.eventi:
        assert e.actor_ref == admin
        assert set(vars(e)) == {
            "action_code",
            "actor_ref",
            "target_ref",
            "scope_site_id",
            "outcome",
            "correlation_id",
        }
        assert e.correlation_id
    assert env.audit.eventi[0].scope_site_id == az.s1
    assert HASH_SINTETICO not in repr(env.audit.eventi)
