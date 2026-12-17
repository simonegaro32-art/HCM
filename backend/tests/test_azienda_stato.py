"""Disattivazione e riattivazione di un'azienda dal gestore piattaforma (W-CFG-009; REQ-CFG-009).

TV-CFG-009 e SV-31: un'azienda A si disattiva mentre l'azienda B lavora. Ruoli reali (applicativo,
piattaforma, manutenzione, conservazione), ticket HMAC veri, orologio finto, PostgreSQL 16. Copre: rotta
(`If-Match`, conferma, motivo, 409 uniforme, 404, 422, 428, 401), login uniforme, sessioni e rinnovo, titolo
offline (motivo `tenant`, anche dopo la riattivazione), WebSocket chiusi, job e riconciliazione, relay,
conservazione che prosegue, link firmato, recupero password e verifica email, cache, conteggi dei dati
identici prima e dopo, audit doppio senza l'identita del GP, nuovo accesso dopo la riattivazione.

NOT_RUN senza broker: la pubblicazione dei job di B (`jobs.invia` pubblica), il relay verso il broker e la
chiusura dei WebSocket fra repliche. Dati sintetici.
"""

from __future__ import annotations

import asyncio
import json
import threading
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from hcm_backend import allegati as al
from hcm_backend import conservazione, jobs, migrate
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from hcm_backend.posta import Posta
from tests.account_ambiente import Azienda, Orologio, azienda_nuova, senza_correlazione
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, PWD, utente
from tests.piattaforma_ambiente import Ambiente, Gp, nuovo_gp, svuota_piattaforma_di_prova
from tests.recupero_ambiente import COMPLETE, START, VERIFICA_COMPLETE, VERIFICA_START
from tests.test_allegati import PDF, SEGRETO, ArchivioMemoria, ScannerFinto

pytestmark = pytest.mark.db
UA_ANDROID = "HCM-Android/1.0 (Linux; Android 14; Pixel 8) okhttp/4.12"
ORIGINE_WEB = "https://hub.prova"
# Tabelle d'azienda i cui conteggi non devono cambiare con la disattivazione (nessun dato si perde).
CONSERVATE = (
    "account",
    "site",
    "account_site_scope",
    "credential",
    "session",
    "device",
    "offline_grant",
    "tec_job",
    "tec_outbox",
    "tec_allegato",
    "account_status_event",
)


@jobs.registra("prova.stato_azienda")
def _lavoro_di_prova(par: dict[str, Any]) -> dict[str, Any]:
    return {"fatto": par.get("x", 0)}


class Mondo(Ambiente):
    """Ambiente del gestore piattaforma, esteso con la posta finta e l'app d'azienda."""

    def __init__(
        self, owner: str, client: TestClient, orologio: Orologio, posta: Posta, dsn: dict[str, str]
    ) -> None:
        super().__init__(owner, client, orologio)
        self.posta, self.dsn = posta, dsn

    @property
    def finta(self) -> Any:
        assert self.posta.finta is not None
        return self.posta.finta

    @property
    def app(self) -> Any:
        return self.client.app

    # -- azienda sintetica con una Direzione e un operatore Android -------------------------------------

    def azienda(self) -> Sede:
        az = azienda_nuova(self.owner)
        d_id, d_nome = utente(self.owner, az, ruolo="direzione", sedi=[az.s1, az.s2])
        o_id, o_nome = utente(self.owner, az, ruolo="operatore", sedi=[az.s1, az.s2])
        return Sede(az, d_id, d_nome, o_id, o_nome)

    def entra(self, az: Azienda, nome: str, pw: str = PWD, **kw: Any) -> Any:
        return self.client.post(
            "/api/v1/auth/login", json={"company_code": az.id.hex, "username": nome, "password": pw}, **kw
        )

    def accedi(self, az: Azienda, nome: str, android: bool = False) -> dict[str, Any]:
        r = self.entra(az, nome, headers={"User-Agent": UA_ANDROID} if android else {})
        assert r.status_code == 200 and r.json()["status"] == "authenticated", r.text
        corpo: dict[str, Any] = r.json()
        return corpo

    def attivazione(
        self,
        ticket: str,
        tenant: uuid.UUID,
        *,
        attiva: bool,
        codice: str,
        versione: int | str | None,
        motivo: str | None = None,
    ) -> Any:
        intest = self.intest(ticket)
        if versione is not None:
            intest["If-Match"] = f'"{versione}"'
        return self.client.post(
            f"/api/v1/platform/tenants/{tenant}/activation",
            headers=intest,
            json={
                "active": attiva,
                "reason_code": motivo or ("rapporto_ripreso" if attiva else "richiesta_cliente"),
                "confirm_code": codice,
            },
        )

    def sql(self, az: Azienda | uuid.UUID, sql: str, *args: Any) -> list[tuple[Any, ...]]:
        tenant = az.id if isinstance(az, Azienda) else az
        with psycopg.connect(self.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
            cur = c.execute(sql, args)
            return cur.fetchall() if cur.description else []

    def conteggi(self, az: Azienda) -> dict[str, int]:
        return {t: self.sql(az, f"SELECT count(*) FROM {t}")[0][0] for t in CONSERVATE}  # noqa: S608

    def stato(self, az: Azienda) -> tuple[str, int]:
        with psycopg.connect(self.owner) as c:
            r = c.execute("SELECT status, access_revision FROM tenant WHERE id = %s", (az.id,)).fetchone()
        assert r is not None
        return str(r[0]), int(r[1])


@dataclass
class Sede:
    """Un'azienda sintetica con la Direzione e un operatore."""

    az: Azienda
    d_id: uuid.UUID
    d_nome: str
    o_id: uuid.UUID
    o_nome: str

    @property
    def codice(self) -> str:
        return self.az.id.hex


@pytest.fixture(scope="module")
def mondo(
    owner_dsn: str, app_dsn: str, platform_dsn: str, maint_dsn: str, retention_dsn: str
) -> Iterator[Mondo]:
    from tests.account_ambiente import svuota_rettifiche_di_prova

    migrate.run(owner_dsn, "upgrade", "head")
    orologio = Orologio()
    posta = Posta.con_provider_finto()
    app = create_app(
        Settings(
            database_url=app_dsn,
            database_url_piattaforma=platform_dsn,
            environment="test",
            ticket_chiave=CHIAVE_TICKET,
            totp_chiave=CHIAVE_TOTP,
            origini_ws=(ORIGINE_WEB,),
            url_pubblico=ORIGINE_WEB,
            email_adattatore="finto",
        ),
        orologio=orologio,
        posta=posta,
    )
    jobs.configura_worker(app_dsn)
    dsn = {"app": app_dsn, "maint": maint_dsn, "retention": retention_dsn, "platform": platform_dsn}
    with TestClient(app) as client:
        yield Mondo(owner_dsn, client, orologio, posta, dsn)
    svuota_piattaforma_di_prova(owner_dsn)
    svuota_rettifiche_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _finestra_nuova(mondo: Mondo) -> None:
    mondo.avanza(hours=3)  # oltre le finestre dei limiti di tentativi (stessa origine per tutti)


@pytest.fixture
def gp(mondo: Mondo) -> Gp:
    return nuovo_gp(mondo.owner)


def corpi_uguali(*risposte: Any) -> bool:
    return len({json.dumps(senza_correlazione(r.json()), sort_keys=True) for r in risposte}) == 1


def fuori_periodo() -> dict[str, str]:
    adesso = datetime.now(UTC)  # `occurred_at` lo assegna il database: orologio vero
    return {
        "from": (adesso - timedelta(hours=1)).isoformat(),
        "to": (adesso + timedelta(hours=1)).isoformat(),
    }


# =============================== la rotta ===============================


def test_la_rotta_disattiva_e_riattiva_con_versione_motivo_e_conferma(mondo: Mondo, gp: Gp) -> None:
    s = mondo.azienda()
    t = mondo.sessione(gp)["ticket"]
    elenco = {
        a["id"]: a
        for a in mondo.client.get("/api/v1/platform/tenants", headers=mondo.intest(t)).json()["items"]
    }
    assert elenco[str(s.az.id)]["version"] == 1 and elenco[str(s.az.id)]["status"] == "attivo"
    r = mondo.attivazione(t, s.az.id, attiva=False, codice=s.codice.upper(), versione=1)  # maiuscole ammesse
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "disattivato" and r.json()["version"] == 2 and r.json()["code"] == s.codice
    assert r.headers["etag"] == '"2"' and r.headers["cache-control"] == "no-store"
    assert mondo.stato(s.az) == ("disattivato", 2)
    r = mondo.attivazione(t, s.az.id, attiva=True, codice=s.codice, versione=2)
    assert r.status_code == 200 and r.json()["status"] == "attivo" and r.json()["version"] == 3
    assert mondo.stato(s.az) == ("attivo", 3)


def test_rifiuti_della_rotta_409_uniforme_404_422_428_401(mondo: Mondo, gp: Gp) -> None:
    s = mondo.azienda()
    t = mondo.sessione(gp)["ticket"]
    # nessun cambio (gia attiva) e versione vecchia: lo stesso 409
    nessun_cambio = mondo.attivazione(t, s.az.id, attiva=True, codice=s.codice, versione=1)
    assert mondo.attivazione(t, s.az.id, attiva=False, codice=s.codice, versione=1).status_code == 200
    vecchia = mondo.attivazione(t, s.az.id, attiva=True, codice=s.codice, versione=1)
    ancora = mondo.attivazione(t, s.az.id, attiva=False, codice=s.codice, versione=2)  # gia disattivata
    assert nessun_cambio.status_code == vecchia.status_code == ancora.status_code == 409
    assert corpi_uguali(nessun_cambio, vecchia, ancora)
    assert mondo.stato(s.az) == ("disattivato", 2), "nessun effetto dei rifiuti"
    # conferma sbagliata: 422 senza effetti, senza riflettere il valore
    errata = mondo.attivazione(t, s.az.id, attiva=True, codice="altro-codice", versione=2)
    assert errata.status_code == 422 and "altro-codice" not in errata.text
    assert errata.json()["field_errors"] == [{"field": "confirm_code", "code": "conferma_non_valida"}]
    # azienda inesistente, segnaposto: 404
    assert mondo.attivazione(t, uuid.uuid4(), attiva=True, codice="x", versione=1).status_code == 404
    segnaposto = uuid.UUID("00000000-0000-0000-0000-00000000fa11")
    assert mondo.attivazione(t, segnaposto, attiva=True, codice="_segnaposto", versione=1).status_code == 404
    # If-Match mancante o illeggibile: 428; corpo non valido o motivo dell'altro elenco: 422; senza ticket 401
    assert mondo.attivazione(t, s.az.id, attiva=True, codice=s.codice, versione=None).status_code == 428
    assert mondo.attivazione(t, s.az.id, attiva=True, codice=s.codice, versione="*").status_code == 428
    for corpo in (
        {"active": True, "reason_code": "richiesta_cliente", "confirm_code": s.codice, "extra": 1},
        {
            "active": True,
            "reason_code": "fine_rapporto",
            "confirm_code": s.codice,
        },  # motivo di disattivazione
        {
            "active": False,
            "reason_code": "rapporto_ripreso",
            "confirm_code": s.codice,
        },  # motivo di riattivazione
        {"active": "si", "reason_code": "richiesta_cliente", "confirm_code": s.codice},
        {"active": True, "reason_code": "richiesta_cliente"},
        {"active": True, "reason_code": "richiesta_cliente", "confirm_code": ""},
    ):
        r = mondo.client.post(
            f"/api/v1/platform/tenants/{s.az.id}/activation",
            headers={**mondo.intest(t), "If-Match": '"2"'},
            json=corpo,
        )
        assert r.status_code == 422, (corpo, r.text)
    r = mondo.client.post(
        f"/api/v1/platform/tenants/{s.az.id}/activation",
        headers={"If-Match": '"2"'},
        json={"active": True, "reason_code": "rapporto_ripreso", "confirm_code": s.codice},
    )
    assert r.status_code == 401
    assert mondo.stato(s.az) == ("disattivato", 2)


def test_ogni_esito_ha_il_suo_audit_di_piattaforma_solo_con_codici(mondo: Mondo, gp: Gp) -> None:
    s = mondo.azienda()
    t = mondo.sessione(gp)["ticket"]
    mondo.attivazione(t, s.az.id, attiva=False, codice=s.codice, versione=1, motivo="sospetta_compromissione")
    mondo.attivazione(t, s.az.id, attiva=False, codice=s.codice, versione=1)  # 409
    mondo.attivazione(t, s.az.id, attiva=True, codice="sbagliato", versione=2)  # 422
    mondo.attivazione(t, uuid.uuid4(), attiva=True, codice="x", versione=2)  # 404
    with psycopg.connect(mondo.owner) as c:
        righe = c.execute(
            "SELECT action_code, outcome, reason_code, target_type, target_ref, actor_ref "
            "FROM platform_audit_event "
            "WHERE action_code IN ('platform.tenant_deactivate', 'platform.tenant_reactivate') "
            "AND actor_ref = %s ORDER BY occurred_at, id",
            (gp.id,),
        ).fetchall()
        testo = c.execute(
            "SELECT t::text FROM platform_audit_event t WHERE actor_ref = %s", (gp.id,)
        ).fetchall()
    assert righe[0] == (
        "platform.tenant_deactivate", "consentito", "sospetta_compromissione", "tenant", s.az.id, gp.id,
    )  # fmt: skip
    assert [r[:3] for r in righe[1:]] == [
        ("platform.tenant_deactivate", "negato", "nessun_cambio"),
        ("platform.tenant_reactivate", "negato", "conferma_non_valida"),
        ("platform.tenant_reactivate", "negato", "azienda_non_trovata"),
    ]
    assert all(s.codice not in x[0] and s.d_nome not in x[0] for x in testo)  # solo codici e UUID opachi
    with psycopg.connect(mondo.owner) as c:
        ev = c.execute(
            "SELECT from_status, to_status, reason_code, actor_ref FROM tenant_status_event "
            "WHERE tenant_ref = %s",
            (s.az.id,),
        ).fetchall()
    assert ev == [
        ("attivo", "disattivato", "sospetta_compromissione", gp.id)
    ]  # i rifiuti non scrivono eventi


def test_428_e_422_di_validazione_hanno_il_loro_audit_e_nessun_effetto(mondo: Mondo, gp: Gp) -> None:
    s = mondo.azienda()
    t = mondo.sessione(gp)["ticket"]
    assert mondo.attivazione(t, s.az.id, attiva=False, codice=s.codice, versione=None).status_code == 428
    assert mondo.attivazione(t, s.az.id, attiva=True, codice=s.codice, versione="*").status_code == 428
    url = f"/api/v1/platform/tenants/{s.az.id}/activation"
    for corpo in (
        {"active": "si"},
        {"active": True, "reason_code": "fine_rapporto", "confirm_code": s.codice},
    ):
        r = mondo.client.post(url, headers={**mondo.intest(t), "If-Match": '"1"'}, json=corpo)
        assert r.status_code == 422
    # senza ticket (401) e senza identificazione non c'e nessun attore: nessun audit
    assert mondo.client.post(url, headers={"If-Match": '"1"'}, json={"active": "si"}).status_code == 401
    with psycopg.connect(mondo.owner) as c:
        righe = c.execute(
            "SELECT action_code, outcome, reason_code, target_ref FROM platform_audit_event "
            "WHERE actor_ref = %s AND action_code LIKE 'platform.tenant_%%' ORDER BY occurred_at, id",
            (gp.id,),
        ).fetchall()
    assert righe == [
        ("platform.tenant_deactivate", "negato", "if_match_mancante", None),
        ("platform.tenant_reactivate", "negato", "if_match_mancante", None),
        ("platform.tenant_status_change", "negato", "richiesta_non_valida", None),
        ("platform.tenant_status_change", "negato", "richiesta_non_valida", None),
    ]
    assert mondo.stato(s.az) == ("attivo", 1)


def test_il_correlation_id_dell_evento_d_azienda_non_viene_dalla_richiesta_del_gp(
    mondo: Mondo, gp: Gp
) -> None:
    s = mondo.azienda()
    t = mondo.sessione(gp)["ticket"]
    scelto = "cid-scelto-dal-client-1"
    r = mondo.client.post(
        f"/api/v1/platform/tenants/{s.az.id}/activation",
        headers={**mondo.intest(t), "If-Match": '"1"', "X-Correlation-ID": scelto},
        json={"active": False, "reason_code": "richiesta_cliente", "confirm_code": s.codice},
    )
    assert r.status_code == 200
    with psycopg.connect(mondo.owner) as c:
        evento = c.execute(
            "SELECT id::text FROM tenant_status_event WHERE tenant_ref = %s", (s.az.id,)
        ).fetchone()
        piattaforma = c.execute(
            "SELECT correlation_id FROM platform_audit_event "
            "WHERE action_code = 'platform.tenant_deactivate' AND target_ref = %s",
            (s.az.id,),
        ).fetchone()
    assert evento is not None and piattaforma == (scelto,)
    azienda = mondo.sql(
        s.az, "SELECT correlation_id FROM security_audit_event WHERE actor_kind = 'piattaforma'"
    )
    assert azienda == [(evento[0],)] and scelto not in azienda[0][0]


def test_il_ricevitore_della_revoca_d_azienda_svuota_anche_la_cache_locale(mondo: Mondo) -> None:
    """Un'altra replica ha cambiato lo stato: qui si chiudono i socket E si svuota la cache dell'azienda."""
    a, b = mondo.azienda(), mondo.azienda()
    cache = mondo.app.state.cache
    for s in (a, b):
        assert asyncio.run(cache.leggi(s.az.id, "disponibilita", "k", _valore)) == "valore"
    loop = asyncio.new_event_loop()
    filo = threading.Thread(target=loop.run_forever)
    filo.start()
    try:
        mondo.app.state.revoca_ricevuta({"t": str(a.az.id), "k": "azienda"}, loop)
        mondo.app.state.revoca_ricevuta({"t": "non-un-uuid", "k": "azienda"}, loop)  # ignorato
        asyncio.run_coroutine_threadsafe(asyncio.sleep(0.1), loop).result(timeout=5)  # la chiusura dei socket
    finally:
        loop.call_soon_threadsafe(loop.stop)
        filo.join()
        loop.close()
    assert asyncio.run(cache.leggi(a.az.id, "disponibilita", "k", _altro)) == "altro", "A svuotata"
    assert asyncio.run(cache.leggi(b.az.id, "disponibilita", "k", _altro)) == "valore", "B intatta"


def test_due_richieste_concorrenti_con_la_stessa_versione_ne_passa_una(mondo: Mondo, gp: Gp) -> None:
    s = mondo.azienda()
    sessione = mondo.sessione(gp)

    def chiama() -> int:
        return int(
            mondo.attivazione(
                sessione["ticket"], s.az.id, attiva=False, codice=s.codice, versione=1
            ).status_code
        )

    risultati: list[int] = []
    fili = [threading.Thread(target=lambda: risultati.append(chiama())) for _ in range(4)]
    for f in fili:
        f.start()
    for f in fili:
        f.join()
    esiti = sorted(risultati)
    assert esiti == [200, 409, 409, 409], esiti
    assert mondo.stato(s.az) == ("disattivato", 2)
    with psycopg.connect(mondo.owner) as c:
        assert c.execute(
            "SELECT count(*) FROM tenant_status_event WHERE tenant_ref = %s", (s.az.id,)
        ).fetchone() == (1,)


# =============================== TV-CFG-009 / SV-31 ===============================


def test_sv_31_azienda_a_disattivata_mentre_b_lavora(
    mondo: Mondo, gp: Gp, monkeypatch: pytest.MonkeyPatch
) -> None:
    a, b = mondo.azienda(), mondo.azienda()
    t = mondo.sessione(gp)["ticket"]
    # --- prima: A e B lavorano
    dir_a, dir_b = mondo.accedi(a.az, a.d_nome), mondo.accedi(b.az, b.d_nome)
    op_a = mondo.accedi(a.az, a.o_nome, android=True)
    app_a = uuid.uuid4()
    hs = mondo.client.post(
        "/api/v1/me/sync/handshake",
        headers=mondo.intest(op_a["ticket"]),
        json={"app_instance_id": str(app_a)},
    )
    assert hs.status_code == 200 and len(hs.json()["grants"]) == 2
    titolo_a = hs.json()["grants"][0]["id"]
    h_dir_a, h_dir_b = mondo.intest(dir_a["ticket"]), mondo.intest(dir_b["ticket"])
    assert mondo.client.get("/api/v1/me", headers=h_dir_a).status_code == 200
    assert mondo.client.get("/api/v1/me", headers=h_dir_b).status_code == 200
    # job, evento nell'outbox, allegato con link firmato, cache per ciascuna delle due aziende
    job_a, job_b = uuid.uuid4(), uuid.uuid4()
    for s, job in ((a, job_a), (b, job_b)):
        mondo.sql(
            s.az,
            "INSERT INTO tec_job (id, tenant_id, tipo, priorita, chiave_dedup, parametri, "
            "tenant_access_revision) "
            "VALUES (%s, %s, 'prova.stato_azienda', 3, %s, '{\"x\": 1}'::jsonb, "
            "(SELECT access_revision FROM tenant WHERE id = %s))",
            job, s.az.id, job.hex, s.az.id,
        )  # fmt: skip
    mondo.sql(
        a.az,
        "INSERT INTO tec_outbox (tenant_id, tipo, aggregato_id, payload) "
        "VALUES (%s, 'prova.evento', %s, '{}'::jsonb)",
        a.az.id, uuid.uuid4(),
    )  # fmt: skip
    archivio, scanner = ArchivioMemoria(), ScannerFinto()
    allegati = al.Allegati(mondo.dsn["app"], archivio, scanner, SEGRETO)
    file_a, file_b = (allegati.carica(s.az.id, "application/pdf", PDF) for s in (a, b))
    assert allegati.scansiona(a.az.id, file_a) == allegati.scansiona(b.az.id, file_b) == "pulito"
    link_a, link_b = allegati.link(a.az.id, file_a), allegati.link(b.az.id, file_b)
    assert allegati.scarica(a.az.id, file_a, link_a.scade, link_a.firma)[0] == "application/pdf"  # positivo
    cache = mondo.app.state.cache
    for s in (a, b):  # una voce in cache per ciascuna azienda
        assert asyncio.run(cache.leggi(s.az.id, "disponibilita", "k", _valore)) == "valore"
    # email verificata e link di recupero e di verifica gia emessi per A (e prova che B ne ha)
    from tests.recupero_ambiente import con_email, email_nuova

    email_a, email_ver_a = con_email(mondo.owner, a.az, a.d_id), email_nuova("ver")
    assert mondo.client.post(START, json={"company_code": a.codice, "email": email_a}).status_code == 202
    sfida_recupero = _token(mondo, email_a, "recupero")
    r = mondo.client.post(
        VERIFICA_START, headers=h_dir_a, json={"email": email_ver_a, "current_password": PWD}
    )
    assert r.status_code == 202, r.text
    sfida_verifica = _token(mondo, email_ver_a, "verifica")
    prima = mondo.conteggi(a.az), mondo.conteggi(b.az)

    # --- WebSocket aperti di A e di B, poi la disattivazione di A
    with (
        mondo.client.websocket_connect(
            "/api/v1/ws", headers={"origin": ORIGINE_WEB, "Authorization": f"Bearer {dir_a['ticket']}"}
        ) as ws_a,
        mondo.client.websocket_connect(
            "/api/v1/ws", headers={"origin": ORIGINE_WEB, "Authorization": f"Bearer {dir_b['ticket']}"}
        ) as ws_b,
    ):
        for ws, s in ((ws_a, a), (ws_b, b)):
            ws.send_json({"tipo": "subscribe", "ambito": f"account:{s.d_id}"})
            assert ws.receive_json()["kind"] == "subscribed", "positivo: le due connessioni erano aperte"
        r = mondo.attivazione(t, a.az.id, attiva=False, codice=a.codice, versione=1)
        assert r.status_code == 200, r.text
        assert ws_a.receive_json() == {"kind": "session_revoked"}
        with pytest.raises(WebSocketDisconnect):
            ws_a.receive_json()
        ws_b.send_json({"tipo": "subscribe", "ambito": f"account:{b.d_id}"})  # B non e toccata
        assert ws_b.receive_json()["kind"] == "subscribed"

    # --- accessi online di A: tutto 401 uniforme; B continua
    ignoto = mondo.entra(azienda_nuova(mondo.owner), "nessuno")  # azienda ignota (esiste ma senza account)
    login_a = mondo.entra(a.az, a.d_nome)
    sbagliata = mondo.entra(a.az, a.d_nome, PWD + "x")
    assert login_a.status_code == sbagliata.status_code == ignoto.status_code == 401
    assert corpi_uguali(login_a, sbagliata, ignoto), (
        "login in azienda disattivata: stesso 401 degli altri rifiuti"
    )
    assert mondo.client.get("/api/v1/me", headers=h_dir_a).status_code == 401
    assert mondo.client.get(f"/api/v1/tenants/{a.az.id}/sites", headers=h_dir_a).status_code == 401
    rinnovo = mondo.client.post("/api/v1/auth/refresh", json={"refresh_token": dir_a["refresh_token"]})
    assert rinnovo.status_code == 401, "rinnovo rifiutato"
    assert (
        mondo.client.post(
            "/api/v1/me/sync/handshake",
            headers=mondo.intest(op_a["ticket"]),
            json={"app_instance_id": str(app_a)},
        ).status_code
        == 401
    )  # il telefono offline non rientra
    assert mondo.client.get("/api/v1/me", headers=h_dir_b).status_code == 200, "B lavora"
    assert mondo.client.get(f"/api/v1/tenants/{b.az.id}/sites", headers=h_dir_b).status_code == 200
    assert mondo.entra(b.az, b.d_nome).status_code == 200

    # --- recupero password e verifica email di A: falliscono in modo uniforme
    nuova = "Pioggia-Lenta-Mirtillo-92"
    rec_a = mondo.client.post(COMPLETE, json={"token": sfida_recupero, "new_password": nuova})
    rec_x = mondo.client.post(COMPLETE, json={"token": "x" * 10, "new_password": nuova})
    assert rec_a.status_code == rec_x.status_code == 401 and corpi_uguali(rec_a, rec_x)
    ver_a = mondo.client.post(VERIFICA_COMPLETE, json={"token": sfida_verifica})
    ver_x = mondo.client.post(VERIFICA_COMPLETE, json={"token": "x" * 10})
    assert ver_a.status_code == ver_x.status_code == 401 and corpi_uguali(ver_a, ver_x)
    avvio = mondo.client.post(START, json={"company_code": a.codice, "email": email_a})
    avvio_ignoto = mondo.client.post(START, json={"company_code": "nessuna-azienda", "email": email_a})
    assert avvio.status_code == avvio_ignoto.status_code == 202 and avvio.json() == avvio_ignoto.json()
    assert len(mondo.finta.per_destinatario(email_a)) == 1, "nessun nuovo link di recupero"
    assert sfida_ancora_intatta(mondo, a.az, a.d_id), "il link non e stato consumato: e solo non utilizzabile"

    # --- job: quelli di A non girano (restano in coda), quelli di B si; nessun job nuovo per A
    assert jobs._esegui(str(a.az.id), str(job_a)) == "azienda_non_attiva"
    assert mondo.sql(a.az, "SELECT stato, tentativi FROM tec_job WHERE id = %s", job_a) == [("in_coda", 0)]
    with pytest.raises(jobs.AziendaNonAttiva):
        jobs.invia(mondo.dsn["app"], a.az.id, "prova.stato_azienda", jobs.Priorita.P3, "nuovo")
    assert mondo.sql(a.az, "SELECT count(*) FROM tec_job") == [(1,)], "il rifiuto non scrive nulla"
    assert jobs._esegui(str(b.az.id), str(job_b)) == "completato"
    assert mondo.sql(b.az, "SELECT stato, esito FROM tec_job WHERE id = %s", job_b) == [
        ("completato", {"fatto": 1})
    ]
    # riconciliazione e relay: solo aziende attive (nessun broker: B non ha nulla da ripubblicare)
    ric = jobs.riconcilia_tutti(mondo.dsn["maint"])
    assert b.az.id in ric.per_tenant and a.az.id not in ric.per_tenant and a.az.id not in ric.errori
    from hcm_backend import realtime

    rel = realtime.relay_tutti(mondo.dsn["maint"], "amqp://127.0.0.1:1//")
    assert a.az.id not in rel.per_tenant and a.az.id not in rel.errori
    assert rel.per_tenant.get(b.az.id) == 0
    assert mondo.sql(a.az, "SELECT count(*) FROM tec_outbox WHERE pubblicato_il IS NULL") == [(1,)]
    # la conservazione prosegue anche per A
    cons = conservazione.applica_tutte(mondo.dsn["retention"])
    assert a.az.id in cons.per_tenant and b.az.id in cons.per_tenant and a.az.id not in cons.errori
    # link firmato: rifiutato per A (ancora valido per firma e scadenza), buono per B
    with pytest.raises(al.LinkNonValido):
        allegati.scarica(a.az.id, file_a, link_a.scade, link_a.firma)
    assert allegati.scarica(b.az.id, file_b, link_b.scade, link_b.firma)[0] == "application/pdf"
    # cache: svuotata per A, intatta per B
    assert asyncio.run(cache.leggi(b.az.id, "disponibilita", "k", _altro)) == "valore", (
        "B ha ancora la sua voce"
    )
    assert asyncio.run(cache.leggi(a.az.id, "disponibilita", "k", _altro)) == "altro", "A e stata svuotata"

    # --- dati identici prima e dopo
    assert mondo.conteggi(a.az) == prima[0], "A: nessun dato perso o creato"
    assert mondo.conteggi(b.az) == {**prima[1], "session": prima[1]["session"] + 1}, "B: solo il suo accesso"

    # --- audit: piattaforma e azienda, senza l'identita del GP
    with psycopg.connect(mondo.owner) as c:
        pf = c.execute(
            "SELECT outcome, reason_code, target_ref, actor_ref FROM platform_audit_event "
            "WHERE action_code = 'platform.tenant_deactivate' AND target_ref = %s",
            (a.az.id,),
        ).fetchall()
    assert pf == [("consentito", "richiesta_cliente", a.az.id, gp.id)]
    ev = mondo.sql(
        a.az,
        "SELECT actor_kind, actor_ref, action_code, outcome, target_ref FROM security_audit_event "
        "WHERE action_code = 'platform.tenant_deactivated'",
    )
    assert ev == [("piattaforma", None, "platform.tenant_deactivated", "consentito", a.az.id)]
    assert mondo.sql(b.az, "SELECT count(*) FROM security_audit_event WHERE actor_kind = 'piattaforma'") == [
        (0,)
    ]
    tutto = mondo.sql(a.az, "SELECT t::text FROM security_audit_event t")
    assert tutto and all(str(gp.id) not in x[0] and gp.id.hex not in x[0] for x in tutto)

    # --- riattivazione: nuovo accesso necessario, vecchie sessioni e titoli restano invalidi
    r = mondo.attivazione(t, a.az.id, attiva=True, codice=a.codice, versione=2, motivo="richiesta_cliente")
    assert r.status_code == 200 and r.json()["version"] == 3
    assert mondo.client.get("/api/v1/me", headers=h_dir_a).status_code == 401, "il vecchio ticket non rivive"
    assert (
        mondo.client.post("/api/v1/auth/refresh", json={"refresh_token": dir_a["refresh_token"]}).status_code
        == 401
    ), "il vecchio refresh non rivive"
    assert (
        mondo.client.post(
            "/api/v1/me/sync/handshake",
            headers=mondo.intest(op_a["ticket"]),
            json={"app_instance_id": str(app_a)},
        ).status_code
        == 401
    )
    nuovo_dir = mondo.accedi(a.az, a.d_nome)  # positivo: un accesso nuovo funziona
    assert mondo.client.get("/api/v1/me", headers=mondo.intest(nuovo_dir["ticket"])).status_code == 200
    nuovo_op = mondo.accedi(a.az, a.o_nome, android=True)
    r = mondo.client.post(
        "/api/v1/me/sync/handshake",
        headers=mondo.intest(nuovo_op["ticket"]),
        json={"app_instance_id": str(app_a), "grant_id": titolo_a},
    )
    assert r.status_code == 200, r.text
    assert r.json()["presented_grant_status"] == "revocato", "titolo emesso prima della disattivazione"
    assert mondo.sql(a.az, "SELECT revoked_reason FROM offline_grant WHERE id = %s", uuid.UUID(titolo_a)) == [
        ("tenant",)
    ], "motivo di revoca `tenant`, anche dopo la riattivazione"
    assert len(r.json()["grants"]) == 2, "titoli nuovi per la nuova sessione"
    # il job nato prima della disattivazione non riparte: scartato senza esecuzione (#102, DEC-77); un job
    # nuovo gira; la riconciliazione riprende
    assert jobs._esegui(str(a.az.id), str(job_a)) == "scartato"
    assert mondo.sql(a.az, "SELECT stato, tentativi, esito FROM tec_job WHERE id = %s", job_a) == [
        ("scartato", 0, None)
    ]
    assert jobs._esegui(str(a.az.id), str(job_a)) == "duplicato", "uno stato finale non si riprende"
    # chi lo aveva chiesto lo rilancia con la stessa chiave: torna in coda con la revisione di adesso e gira
    pubblicati: list[uuid.UUID] = []
    monkeypatch.setattr(jobs, "pubblica", lambda _t, j, _p, ritardo=0: pubblicati.append(j))
    rilancio = jobs.invia(mondo.dsn["app"], a.az.id, "prova.stato_azienda", jobs.Priorita.P3, job_a.hex)
    assert (rilancio.job_id, rilancio.nuovo, pubblicati) == (job_a, True, [job_a])
    assert jobs._esegui(str(a.az.id), str(job_a)) == "completato"
    doppio = jobs.invia(mondo.dsn["app"], a.az.id, "prova.stato_azienda", jobs.Priorita.P3, job_a.hex)
    assert (doppio.nuovo, pubblicati) == (False, [job_a]), "un job completato non si rilancia"
    nuovo_job = uuid.uuid4()
    mondo.sql(
        a.az,
        "INSERT INTO tec_job (id, tenant_id, tipo, priorita, chiave_dedup, parametri, "
        "tenant_access_revision) "
        "VALUES (%s, %s, 'prova.stato_azienda', 3, 'dopo', '{\"x\": 1}'::jsonb, "
        "(SELECT access_revision FROM tenant WHERE id = %s))",
        nuovo_job, a.az.id, a.az.id,
    )  # fmt: skip
    assert jobs._esegui(str(a.az.id), str(nuovo_job)) == "completato"
    ric = jobs.riconcilia_tutti(mondo.dsn["maint"])
    assert a.az.id in ric.per_tenant
    # l'audit dell'azienda ha i due eventi e la Direzione li vede, senza identita del GP
    assert [
        e[0]
        for e in mondo.sql(
            a.az,
            "SELECT action_code FROM security_audit_event WHERE actor_kind = 'piattaforma' "
            "ORDER BY occurred_at, id",
        )
    ] == ["platform.tenant_deactivated", "platform.tenant_reactivated"]
    visti = mondo.client.get(
        f"/api/v1/tenants/{a.az.id}/security/audit",
        headers=mondo.intest(nuovo_dir["ticket"]),
        params={**fuori_periodo(), "action_code": "platform.tenant_deactivated"},
    )
    assert visti.status_code == 200, visti.text
    voci = visti.json()["items"]
    assert [(v["actor_kind"], v["actor_ref"], v["action_code"]) for v in voci] == [
        ("piattaforma", None, "platform.tenant_deactivated")
    ]
    assert str(gp.id) not in visti.text


async def _valore() -> str:
    return "valore"


async def _altro() -> str:
    return "altro"


def _token(mondo: Mondo, email: str, categoria: str) -> str:
    from tests.recupero_ambiente import _TOKEN

    messaggi = [m for m in mondo.finta.per_destinatario(email) if m.categoria == categoria]
    assert messaggi, categoria
    trovato = _TOKEN.search(messaggi[-1].corpo)
    assert trovato is not None
    return trovato.group(1)


def sfida_ancora_intatta(mondo: Mondo, az: Azienda, account_id: uuid.UUID) -> bool:
    righe = mondo.sql(
        az,
        "SELECT kind, consumed_at FROM auth_challenge WHERE account_id = %s ORDER BY created_at",
        account_id,
    )
    return bool(righe) and all(r[1] is None for r in righe)


# =============================== altri effetti, uno per uno ===============================


def test_con_l_azienda_disattivata_nessuna_sessione_nasce_nemmeno_nella_finestra_toctou(
    mondo: Mondo, owner_dsn: str, app_dsn: str
) -> None:
    """TOCTOU dichiarata: se l'azienda si disattiva fra la verifica del login e l'emissione, l'INSERT non
    produce righe e la sessione non nasce (mai una sessione con la revisione di un'azienda non attiva)."""
    from hcm_backend import contesto, sessioni
    from tests.auth_ambiente import Banco, esegui

    s = mondo.azienda()
    banco = Banco(owner_dsn, app_dsn)

    async def emetti(engine: Any) -> str:
        servizio = banco.servizio(engine).sessioni
        async with contesto.transazione_async(engine, s.az.id) as conn:
            try:
                await servizio.emetti(conn, s.az.id, s.d_id, 1, "android", banco.orologio())
            except sessioni.SessioneNonValida:
                return "rifiutata"
            return "emessa"

    assert esegui(app_dsn, emetti) == "emessa"  # positivo: azienda attiva
    with psycopg.connect(owner_dsn) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (s.az.id,))
    prima = mondo.sql(s.az, "SELECT count(*) FROM session")
    assert esegui(app_dsn, emetti) == "rifiutata"
    assert mondo.sql(s.az, "SELECT count(*) FROM session") == prima


def test_sfide_aperte_prima_della_disattivazione_non_valgono_dopo_401_uniforme_con_audit(
    mondo: Mondo, gp: Gp
) -> None:
    """TOTP e cambio password iniziale: l'azienda si disattiva DOPO l'apertura della sfida."""
    import base64

    from hcm_backend import totp as modulo_totp

    s = mondo.azienda()
    nuovo_id, nuovo_nome = utente(mondo.owner, s.az, ruolo="operatore", temporanea=True)
    # sfida di cambio password iniziale (credenziale temporanea) e sfida TOTP (secondo fattore attivo)
    cambio = mondo.entra(s.az, nuovo_nome)
    assert cambio.json()["status"] == "password_change_required", cambio.text
    sess = mondo.accedi(s.az, s.d_nome)
    h = mondo.intest(sess["ticket"])
    config = mondo.client.post("/api/v1/me/totp/setup", headers=h).json()
    segreto = base64.b32decode(config["secret"] + "=" * (-len(config["secret"]) % 8))
    mondo.avanza(seconds=61)
    attivato = mondo.client.post(
        "/api/v1/me/totp/activate",
        headers=h,
        json={"current_password": PWD, "code": modulo_totp.codice(segreto, mondo.orologio())},
    )
    assert attivato.status_code == 200, attivato.text
    mondo.avanza(seconds=61)
    totp_sfida = mondo.entra(s.az, s.d_nome)
    assert totp_sfida.json()["status"] == "totp_required", totp_sfida.text
    mondo.avanza(seconds=61)
    codice_giusto = modulo_totp.codice(segreto, mondo.orologio())
    # positivo di controllo: una seconda sfida, con l'azienda attiva, si completa
    mondo.avanza(seconds=61)
    nuova_sfida = mondo.entra(s.az, s.d_nome)
    mondo.avanza(seconds=61)
    ok = mondo.client.post(
        "/api/v1/auth/totp/verify",
        json={
            "challenge": nuova_sfida.json()["challenge"],
            "code": modulo_totp.codice(segreto, mondo.orologio()),
        },
    )
    assert ok.status_code == 200 and ok.json()["ticket"], ok.text
    # la disattivazione arriva dopo l'apertura delle sfide
    t = mondo.sessione(gp)["ticket"]
    assert mondo.attivazione(t, s.az.id, attiva=False, codice=s.codice, versione=1).status_code == 200
    mondo.avanza(seconds=61)
    totp_r = mondo.client.post(
        "/api/v1/auth/totp/verify", json={"challenge": totp_sfida.json()["challenge"], "code": codice_giusto}
    )
    cambio_r = mondo.client.post(
        "/api/v1/auth/password/initial-change",
        json={"challenge": cambio.json()["challenge"], "new_password": "Nuova-Password-Sintetica-77!x"},
    )
    assert totp_r.status_code == cambio_r.status_code == 401
    assert totp_r.json()["code"] == cambio_r.json()["code"]  # stesso corpo di ogni rifiuto di sfida
    # nessun effetto: la password temporanea non e cambiata; ogni rifiuto ha il suo audit
    assert mondo.sql(s.az, "SELECT must_change FROM credential WHERE account_id = %s", nuovo_id) == [(True,)]
    righe = mondo.sql(
        s.az,
        "SELECT action_code, outcome FROM security_audit_event WHERE outcome = 'negato' ORDER BY action_code",
    )
    assert righe == [("auth.password_initial_change", "negato"), ("auth.totp_verify", "negato")]


def test_la_sessione_emessa_prima_non_rivive_nemmeno_se_il_cambio_di_stato_non_passa_dal_gp(
    mondo: Mondo, gp: Gp
) -> None:
    """La revisione di accesso vale per ogni cambio di `status`, anche fatto dal proprietario del database."""
    s = mondo.azienda()
    sess = mondo.accedi(s.az, s.d_nome)
    h = mondo.intest(sess["ticket"])
    assert mondo.client.get("/api/v1/me", headers=h).status_code == 200
    with psycopg.connect(mondo.owner) as c:
        c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (s.az.id,))
    assert mondo.client.get("/api/v1/me", headers=h).status_code == 401
    with psycopg.connect(mondo.owner) as c:
        c.execute("UPDATE tenant SET status = 'attivo' WHERE id = %s", (s.az.id,))
    assert mondo.client.get("/api/v1/me", headers=h).status_code == 401
    assert (
        mondo.client.post("/api/v1/auth/refresh", json={"refresh_token": sess["refresh_token"]}).status_code
        == 401
    )
    assert (
        mondo.client.get(
            "/api/v1/me", headers=mondo.intest(mondo.accedi(s.az, s.d_nome)["ticket"])
        ).status_code
        == 200
    )
    del gp


def test_il_gp_non_e_aggirabile_con_un_ticket_d_azienda_sulla_rotta(mondo: Mondo, gp: Gp) -> None:
    s = mondo.azienda()
    sess = mondo.accedi(s.az, s.d_nome)
    r = mondo.client.post(
        f"/api/v1/platform/tenants/{s.az.id}/activation",
        headers={**mondo.intest(sess["ticket"]), "If-Match": '"1"'},
        json={"active": False, "reason_code": "richiesta_cliente", "confirm_code": s.codice},
    )
    assert r.status_code == 401
    assert mondo.stato(s.az) == ("attivo", 1)
    del gp


def test_senza_configurazione_la_rotta_risponde_503(mondo: Mondo, app_dsn: str) -> None:
    app = create_app(Settings(database_url=app_dsn, environment="test", ticket_chiave=CHIAVE_TICKET))
    with TestClient(app) as client:
        r = client.post(
            f"/api/v1/platform/tenants/{uuid.uuid4()}/activation",
            headers={"If-Match": '"1"'},
            json={"active": False, "reason_code": "richiesta_cliente", "confirm_code": "x"},
        )
    assert r.status_code == 503


def test_un_guasto_dopo_il_commit_non_cambia_l_esito(mondo: Mondo, gp: Gp) -> None:
    """Lo stato e gia committato: un errore dopo il commit (WebSocket, cache) non fa fallire la rotta."""
    s = mondo.azienda()
    t = mondo.sessione(gp)["ticket"]
    servizio = mondo.app.state.servizio_piattaforma
    originale = servizio.dopo_cambio_stato

    async def guasto(_t: uuid.UUID, _attiva: bool) -> None:
        raise RuntimeError("guasto simulato")

    servizio.dopo_cambio_stato = guasto
    try:
        r = mondo.attivazione(t, s.az.id, attiva=False, codice=s.codice, versione=1)
    finally:
        servizio.dopo_cambio_stato = originale
    assert r.status_code == 200 and mondo.stato(s.az) == ("disattivato", 2)


def test_un_websocket_di_un_altra_replica_si_chiude_al_ricontrollo_periodico(
    mondo: Mondo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Senza il broker la chiusura immediata non raggiunge le altre repliche: il ricontrollo periodico rilegge
    stato e revisione dell'azienda e chiude il socket (residuo dichiarato: fino a 60 secondi)."""
    from hcm_backend import realtime

    monkeypatch.setattr(realtime, "INTERVALLO_RICONTROLLO", 0.2)
    s = mondo.azienda()
    sess = mondo.accedi(s.az, s.d_nome)
    with mondo.client.websocket_connect(
        "/api/v1/ws", headers={"origin": ORIGINE_WEB, "Authorization": f"Bearer {sess['ticket']}"}
    ) as ws:
        ws.send_json({"tipo": "subscribe", "ambito": f"account:{s.d_id}"})
        assert ws.receive_json()["kind"] == "subscribed"
        with psycopg.connect(mondo.owner) as c:  # stato cambiato fuori da questa replica: nessuna notifica
            c.execute("UPDATE tenant SET status = 'disattivato' WHERE id = %s", (s.az.id,))
        assert ws.receive_json() == {"kind": "session_revoked"}
        with pytest.raises(WebSocketDisconnect):
            ws.receive_json()
