"""Parametri di azienda e sede, sedi (W-CFG-002; REQ-CFG-002, CA-CFG-002-01, TV-CFG-002, INT-15).

Sessioni persistenti vere (login, ticket HMAC), ruolo applicativo reale, PostgreSQL reale. Dati sintetici.
Ogni prova negativa ha il suo controllo positivo e verifica l'assenza di effetti nel database.
Valori iniziali e limiti: PROVVISORI (TBD-18), fissati in `test_parametri_definizioni.py`.
"""

from __future__ import annotations

import asyncio
import json
import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import account, db, migrate, parametri, realtime
from hcm_backend.audit import RegistroAuditDb
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.parametri_ambiente import (
    PERMESSO,
    PERMESSO_SEDI,
    A,
    Amb,
    D,
    O,
    svuota_parametri_di_prova,
)

pytestmark = pytest.mark.db
MIN, MAX = "travel_buffer_min_minutes", "travel_buffer_max_minutes"
PCT = "travel_buffer_percent"


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    app = create_app(
        Settings(
            database_url=app_dsn,
            environment="test",
            ticket_chiave=CHIAVE_TICKET,
            totp_chiave=CHIAVE_TOTP,
            origini_ws=("https://hub.prova",),
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client)
    svuota_parametri_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


@pytest.fixture
def altra(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


def se(v: int) -> dict[str, str]:
    return {"If-Match": f'"{v}"'}


def corpo(valore: Any, conferma: bool | None) -> dict[str, Any]:
    """Di norma le prove dei pacchetti precedenti confermano (valori fuori dal consigliato, W-CFG-004);
    `conferma=None` = campo assente (default del contratto: false)."""
    return (
        {"value": valore} if conferma is None else {"value": valore, "confirm_outside_recommended": conferma}
    )


def put_t(
    amb: Amb,
    az: Azienda,
    h: dict[str, str],
    chiave: str,
    valore: Any,
    v: int | None,
    conferma: bool | None = True,
) -> Any:
    return amb.client.put(
        amb.t(az, "parameters", chiave),
        headers={**h, **({} if v is None else se(v))},
        json=corpo(valore, conferma),
    )


def put_s(
    amb: Amb,
    az: Azienda,
    sede: uuid.UUID,
    h: dict[str, str],
    chiave: str,
    valore: Any,
    v: int | None,
    conferma: bool | None = True,
) -> Any:
    return amb.client.put(
        amb.s(az, sede, "parameters", chiave),
        headers={**h, **({} if v is None else se(v))},
        json=corpo(valore, conferma),
    )


def del_s(amb: Amb, az: Azienda, sede: uuid.UUID, h: dict[str, str], chiave: str, v: int | None) -> Any:
    return amb.client.delete(
        amb.s(az, sede, "parameters", chiave), headers={**h, **({} if v is None else se(v))}
    )


def voce(r: Any, chiave: str) -> dict[str, Any]:
    return next(x for x in r.json()["items"] if x["definition"]["key"] == chiave)


# --- TV-CFG-002 / CA-CFG-002-01 / INT-15: ereditarieta, override, reset, storico ------------------------


def test_tv_cfg_002_azienda_ereditarieta_override_reset_e_storico(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    # 1. valori iniziali: nessuna revisione, origine `initial`, definizioni complete e marcate provvisorie
    r = amb.client.get(amb.t(az, "parameters"), headers=h)
    assert r.status_code == 200 and len(r.json()["items"]) == len(parametri.DEFINIZIONI)
    p = voce(r, PCT)
    assert (p["value"], p["origin"], p["revision_no"], p["history"]) == (10, "initial", 0, [])
    assert p["definition"]["minimum"] == 0 and p["definition"]["maximum"] == 50
    assert p["definition"]["provisional"] is True and p["definition"]["unit"] == "percent"
    # 2. valore aziendale: salvato subito, senza simulazione ne proposte (CA: nessuna simulazione preventiva)
    r = put_t(amb, az, h, PCT, 15, 0)
    assert r.status_code == 200 and r.headers["etag"] == '"1"'
    assert (r.json()["value"], r.json()["origin"], r.json()["revision_no"]) == (15, "company", 1)
    assert set(r.json()) == {"definition", "value", "origin", "revision_no", "outside_recommended", "history"}
    # 3. ereditarieta: le sedi senza override vedono il valore aziendale
    amb.sede(h, az.s1)
    s = voce(amb.client.get(amb.s(az, az.s1, "parameters"), headers=h), PCT)
    assert (s["value"], s["origin"], s["site_revision_no"], s["inherited_revision_no"]) == (
        15,
        "company",
        0,
        1,
    )
    # 4. override di sede
    r = put_s(amb, az, az.s1, h, PCT, 25, 0)
    assert r.status_code == 200 and r.headers["etag"] == '"1"'
    assert (r.json()["value"], r.json()["origin"], r.json()["inherited_value"]) == (25, "site", 15)
    # la sede B non vede l'override della sede A
    amb.sede(h, az.s2)
    b = voce(amb.client.get(amb.s(az, az.s2, "parameters"), headers=h), PCT)
    assert (b["value"], b["origin"]) == (15, "company")
    # 5. nuovo valore aziendale: la sede A mantiene l'override, la B segue l'azienda
    assert put_t(amb, az, h, PCT, 20, 1).status_code == 200
    assert voce(amb.client.get(amb.s(az, az.s2, "parameters"), headers=h), PCT)["value"] == 20
    amb.sede(h, az.s1)
    a = voce(amb.client.get(amb.s(az, az.s1, "parameters"), headers=h), PCT)
    assert (a["value"], a["origin"], a["inherited_value"], a["inherited_origin"]) == (
        25,
        "site",
        20,
        "company",
    )
    # 6. reset: la sede A torna al valore aziendale; non si scrive il valore aziendale sulla sede
    r = del_s(amb, az, az.s1, h, PCT, 1)
    assert r.status_code == 200 and r.headers["etag"] == '"2"'
    assert (r.json()["value"], r.json()["origin"], r.json()["site_revision_no"]) == (20, "company", 2)
    # 7. storico: ogni passo e una revisione nuova; nulla e stato modificato o cancellato
    assert [(x[1], x[2], x[3], x[4]) for x in amb.revisioni(az, PCT)] == [
        (None, 1, 15, False),
        (az.s1, 1, 25, False),
        (None, 2, 20, False),
        (az.s1, 2, None, True),
    ]
    storico = r.json()["history"]
    assert [(x["revision_no"], x["value"], x["reset_to_inherited"]) for x in storico] == [
        (2, None, True),
        (1, 25, False),
    ]
    # azienda: revisioni recenti, piu nuova per prima, senza revisioni di sede
    t = voce(amb.client.get(amb.t(az, "parameters"), headers=h), PCT)
    assert [x["revision_no"] for x in t["history"]] == [2, 1] and t["value"] == 20
    # 8. un secondo reset non ha un override da togliere: 409, nessuna revisione nuova
    r = del_s(amb, az, az.s1, h, PCT, 2)
    assert r.status_code == 409 and len(amb.revisioni(az, PCT)) == 4


def test_int_15_audit_con_codici_fissi_senza_valori_e_senza_effetti_sulle_altre_aziende(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    d, h = amb.utente(az, D, [az.s1, az.s2])
    assert put_t(amb, az, h, PCT, 33, 0).status_code == 200
    amb.sede(h, az.s1)
    assert put_s(amb, az, az.s1, h, PCT, 44, 0).status_code == 200
    assert del_s(amb, az, az.s1, h, PCT, 1).status_code == 200
    eventi = amb.eventi(az, "parametri.")
    assert [(e[0], e[1], e[3]) for e in eventi] == [
        (parametri.A_IMPOSTA_AZIENDA, "consentito", None),
        (parametri.A_IMPOSTA_SEDE, "consentito", az.s1),
        (parametri.A_RESET_SEDE, "consentito", az.s1),
    ]
    revisioni = {r[0] for r in amb.righe(az, "SELECT id FROM parameter_revision")}
    assert all(e[4] in revisioni and e[5] == "parameter_revision" and e[6] == PERMESSO for e in eventi)
    attori = amb.righe(
        az, "SELECT DISTINCT actor_ref FROM security_audit_event WHERE action_code LIKE 'parametri.%%'"
    )
    assert attori == [(d,)]
    # nessun valore nel registro di sicurezza (solo codici e UUID opachi)
    righe = amb.righe(az, "SELECT * FROM security_audit_event WHERE action_code LIKE 'parametri.%%'")
    assert righe and all(str(c) not in ("33", "44") for riga in righe for c in riga)
    assert amb.eventi(altra, "parametri.") == [] and amb.revisioni(altra) == []


# --- validazione, versione, chiave ignota ------------------------------------------------------------


def test_chiave_ignota_tipo_errato_fuori_limiti_e_corpo_rigido_non_scrivono(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    assert put_t(amb, az, h, PCT, 12, 0).status_code == 200  # controllo positivo
    for chiave in ("massimo_urgente", "urgent_max_minutes", "x"):
        assert put_t(amb, az, h, chiave, 5, 0).status_code == 404
    casi = [(PCT, "12", "tipo_errato"), (PCT, True, "tipo_errato"), (PCT, 51, "fuori_limiti")]
    casi += [("plan_check_d1_time", "11:00", "fuori_limiti"), ("travel_buffer_enabled", 1, "tipo_errato")]
    casi += [("plan_check_d1_time", "25:00", "formato_orario_non_valido")]
    for chiave, valore, codice in casi:
        r = put_t(amb, az, h, chiave, valore, 1 if chiave == PCT else 0)
        assert r.status_code == 422, (chiave, valore, r.text)
        assert r.json()["field_errors"] == [{"field": "value", "code": codice}]
        corpo = r.json()
        corpo.pop("correlation_id")  # identificativo casuale: puo contenere «12» per caso
        assert str(valore) not in json.dumps(corpo) or isinstance(
            valore, bool | int
        )  # il testo ricevuto non si riflette
    for corpo in ({}, {"value": 5, "extra": 1}, {"value": [5]}, {"value": None}, {"value": 1.5}):
        r = amb.client.put(amb.t(az, "parameters", MIN), headers={**h, **se(0)}, json=corpo)
        assert r.status_code == 422, corpo
    assert [x[0:3] for x in amb.revisioni(az)] == [(PCT, None, 1)], "nessuna scrittura dopo i rifiuti"
    # stessi controlli sulla sede
    amb.sede(h, az.s1)
    assert put_s(amb, az, az.s1, h, "massimo_urgente", 5, 0).status_code == 404
    assert put_s(amb, az, az.s1, h, MIN, 31, 0).status_code == 422
    assert (
        put_s(amb, az, az.s1, h, "gps_stale_minutes", 60, 0).status_code == 200
    )  # limite incluso (positivo)
    assert len(amb.revisioni(az)) == 2


def test_if_match_assente_428_vecchio_412_e_nessuna_scrittura(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, az.s1)
    assert put_t(amb, az, h, PCT, 12, None).status_code == 428
    assert put_s(amb, az, az.s1, h, PCT, 12, None).status_code == 428
    assert del_s(amb, az, az.s1, h, PCT, None).status_code == 428
    assert (
        amb.client.put(
            amb.t(az, "parameters", PCT), headers={**h, "If-Match": "*"}, json={"value": 12}
        ).status_code
        == 428
    )
    assert put_t(amb, az, h, PCT, 12, 1).status_code == 412  # nessuna revisione ancora: serve 0
    assert put_s(amb, az, az.s1, h, PCT, 12, 3).status_code == 412
    assert amb.revisioni(az) == []
    assert put_t(amb, az, h, PCT, 12, 0).status_code == 200  # controllo positivo
    r = put_t(amb, az, h, PCT, 13, 0)  # il vecchio If-Match non vale piu
    assert r.status_code == 412 and r.json()["code"] == "versione_diversa"
    assert [x[2] for x in amb.revisioni(az)] == [1]
    negati = [e for e in amb.eventi(az, "parametri.") if e[1] == "negato"]
    assert {e[2] for e in negati} == {"versione_diversa"}


def test_concorrenza_stessa_versione_una_sola_vince(
    owner_dsn: str, app_dsn: str, amb: Amb, az: Azienda
) -> None:
    """Quattro scritture insieme con lo stesso If-Match (lock per azienda): una vince, le altre 412."""
    d, _ = amb.utente(az, D, [az.s1, az.s2])

    async def prova() -> list[str]:
        engine = db.make_engine(app_dsn)
        srv = parametri.ServizioParametri(engine, RegistroAuditDb(engine), lambda: amb.banco.orologio())
        sess = realtime.Sessione(uuid.uuid4().hex, az.id, d, 1, da_ticket=False)

        async def una(valore: int) -> str:
            try:
                await srv.imposta_azienda(sess, PCT, valore, 0)
            except account.ErroreAccount as exc:
                return exc.__class__.__name__
            return "ok"

        try:
            return list(await asyncio.wait_for(asyncio.gather(*(una(v) for v in (11, 12, 13, 14))), 30))
        finally:
            await engine.dispose()

    esiti = asyncio.run(prova())
    assert sorted(esiti) == ["VersioneDiversa"] * 3 + ["ok"], esiti
    assert [x[2] for x in amb.revisioni(az, PCT)] == [1]


# --- margine di viaggio ------------------------------------------------------------------------------


def test_margine_massimo_mai_sotto_il_minimo_efficace_anche_con_override_esistenti(
    amb: Amb, az: Azienda
) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, az.s1)
    # iniziali: min 5, max 20. Valore aziendale min 25 > max efficace 20: rifiuto con codice fisso.
    r = put_t(amb, az, h, MIN, 25, 0)
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "value", "code": "margine_viaggio_incoerente"}
    ]
    assert put_t(amb, az, h, MIN, 20, 0).status_code == 200  # uguale al massimo: ammesso (positivo)
    assert put_t(amb, az, h, MIN, 8, 1).status_code == 200
    # override di sede: max 9 (>= min 8): ok; max 7 < min efficace 8: rifiutato
    assert put_s(amb, az, az.s1, h, MAX, 7, 0).status_code == 422
    assert put_s(amb, az, az.s1, h, MAX, 9, 0).status_code == 200
    # un override aziendale che renderebbe incoerente l'override di sede GIA esistente e rifiutato, senza
    # toccare l'override (nessuna modifica silente): min aziendale 12 > max di sede 9
    prima = amb.revisioni(az)
    r = put_t(amb, az, h, MIN, 12, 2)
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "margine_viaggio_incoerente"
    assert amb.revisioni(az) == prima, "nessuna scrittura: ne il valore aziendale ne l'override cambiano"
    # il valore aziendale che non tocca l'override di sede passa (min 9 <= max di sede 9)
    assert put_t(amb, az, h, MIN, 9, 2).status_code == 200
    # il reset di un override puo esporre un valore aziendale incoerente: rifiutato anch'esso
    assert put_s(amb, az, az.s1, h, MIN, 1, 0).status_code == 200  # override min di sede: 1
    assert (
        put_t(amb, az, h, MIN, 15, 3).status_code == 200
    )  # ok per s1 (min 1 <= max 9) ma s2? max aziendale 20
    r = del_s(amb, az, az.s1, h, MIN, 1)  # tornerebbe min 15 > max di sede 9
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "margine_viaggio_incoerente"
    assert [x for x in amb.revisioni(az, MIN) if x[1] == az.s1 and x[4]] == []
    # la regola vale anche per l'azienda sulle sedi senza override: max aziendale sotto il min aziendale
    assert put_t(amb, az, h, MAX, 14, 0).status_code == 422
    assert put_t(amb, az, h, MAX, 15, 0).status_code == 200  # positivo


# --- permessi (D9 c) ---------------------------------------------------------------------------------


def test_operatore_sempre_403_su_tutte_le_rotte(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, O, [az.s1])
    assert amb.client.get(amb.t(az, "parameters"), headers=h).status_code == 403
    assert put_t(amb, az, h, PCT, 12, 0).status_code == 403
    nuova = {"code": "N1", "name": "Nuova", "timezone": "Europe/Rome"}
    assert amb.client.post(amb.t(az, "sites"), headers=h, json=nuova).status_code == 403
    for r in (
        amb.client.get(amb.s(az, az.s1, "parameters"), headers=h),
        put_s(amb, az, az.s1, h, PCT, 12, 0),
        del_s(amb, az, az.s1, h, PCT, 0),
        amb.client.patch(amb.s(az, az.s1), headers={**h, **se(1)}, json={"name": "Altro"}),
    ):
        assert r.status_code == 403 and r.json()["code"] == "non_consentito"
    assert amb.revisioni(az) == []
    assert amb.righe(az, "SELECT name, version FROM site WHERE id = %s", az.s1) == [("Sede omonima", 1)]
    assert len(amb.righe(az, "SELECT id FROM site")) == 2


def test_amministrativo_senza_delega_403_ovunque(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, A, [az.s1, az.s2])
    amb.sede(h, az.s1)
    assert amb.client.get(amb.t(az, "parameters"), headers=h).status_code == 403
    assert put_t(amb, az, h, PCT, 12, 0).status_code == 403
    assert amb.client.get(amb.s(az, az.s1, "parameters"), headers=h).status_code == 403
    assert put_s(amb, az, az.s1, h, PCT, 12, 0).status_code == 403
    assert del_s(amb, az, az.s1, h, PCT, 0).status_code == 403
    assert (
        amb.client.patch(amb.s(az, az.s1), headers={**h, **se(1)}, json={"name": "Altro"}).status_code == 403
    )
    assert amb.revisioni(az) == []
    negati = amb.eventi(az, "parametri.")
    assert {(e[1], e[2], e[6]) for e in negati} == {("negato", "permesso_negato", PERMESSO)} | {
        ("negato", "ruolo_non_consentito", PERMESSO)
    }
    assert amb.eventi(az, "sede.aggiorna")[0][:3] == ("sede.aggiorna", "negato", "permesso_negato")


def test_amministrativo_con_delega_di_configurazione_solo_override_e_reset_della_sede_delegata(
    amb: Amb, az: Azienda
) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    a, h = amb.utente(az, A, [az.s1, az.s2])
    amb.delega(az, a, d, az.s1)
    # sulla sede delegata: lettura, override, reset, PATCH S
    amb.sede(h, az.s1)
    assert amb.client.get(amb.s(az, az.s1, "parameters"), headers=h).status_code == 200
    assert put_s(amb, az, az.s1, h, PCT, 30, 0).status_code == 200
    assert del_s(amb, az, az.s1, h, PCT, 1).status_code == 200
    assert (
        amb.client.patch(amb.s(az, az.s1), headers={**h, **se(1)}, json={"name": "Sede delegata"}).status_code
        == 200
    )
    # mai sui valori aziendali ne sulla creazione di sedi, anche con la delega
    assert amb.client.get(amb.t(az, "parameters"), headers=h).status_code == 403
    assert put_t(amb, az, h, PCT, 30, 0).status_code == 403
    nuova = {"code": "N1", "name": "Nuova", "timezone": "Europe/Rome"}
    assert amb.client.post(amb.t(az, "sites"), headers=h, json=nuova).status_code == 403
    # sulla sede NON delegata (nell'ambito, ma senza delega): negato in ogni verbo
    amb.sede(h, az.s2)
    assert amb.client.get(amb.s(az, az.s2, "parameters"), headers=h).status_code == 403
    assert put_s(amb, az, az.s2, h, PCT, 30, 0).status_code == 403
    assert del_s(amb, az, az.s2, h, PCT, 0).status_code == 403
    assert amb.client.patch(amb.s(az, az.s2), headers={**h, **se(1)}, json={"name": "No"}).status_code == 403
    # una sede fuori dall'ambito e un 404 uniforme (guardia), come un'altra azienda
    assert [(x[0], x[1]) for x in amb.revisioni(az)] == [(PCT, az.s1), (PCT, az.s1)]
    assert amb.righe(az, "SELECT name FROM site WHERE id = %s", az.s2) == [("Sede omonima",)]
    # la delega di un altro tipo (gdpr) non basta
    a2, h2 = amb.utente(az, A, [az.s1])
    amb.delega(az, a2, d, az.s1, "gdpr")
    amb.sede(h2, az.s1)
    assert put_s(amb, az, az.s1, h2, PCT, 5, 2).status_code == 403
    # il D non e toccato dalla delega
    assert amb.client.get(amb.t(az, "parameters"), headers=hd).status_code == 200


def test_direzione_con_mandato_parziale_non_cambia_i_valori_aziendali_ne_crea_sedi(
    amb: Amb, az: Azienda
) -> None:
    _, hp = amb.utente(az, D, [az.s1, az.s2])
    nuova = {"code": "N1", "name": "Nuova", "timezone": "Europe/Rome"}
    # D con la sola sede 1: lettura e override sulla propria sede si, valore aziendale e nuove sedi no
    _, h1 = amb.utente(az, D, [az.s1])
    assert amb.client.get(amb.t(az, "parameters"), headers=h1).status_code == 200
    assert put_t(amb, az, h1, PCT, 12, 0).status_code == 403
    assert amb.client.post(amb.t(az, "sites"), headers=h1, json=nuova).status_code == 403
    amb.sede(h1, az.s1)
    assert put_s(amb, az, az.s1, h1, PCT, 12, 0).status_code == 200
    assert del_s(amb, az, az.s1, h1, PCT, 1).status_code == 200
    # un D con mandato parziale non vede ne scrive la sede fuori dal suo ambito: 404 uniforme
    assert put_s(amb, az, az.s2, h1, PCT, 12, 0).status_code == 404
    negati = [e for e in amb.eventi(az, "parametri.") if e[1] == "negato"]
    assert {e[2] for e in negati} == {"permesso_negato"}
    assert len(amb.righe(az, "SELECT id FROM site")) == 2
    assert [x[1] for x in amb.revisioni(az, PCT)] == [az.s1, az.s1]
    # controllo positivo: il D con mandato pieno scrive il valore aziendale e crea la sede
    assert put_t(amb, az, hp, PCT, 15, 0).status_code == 200
    assert amb.client.post(amb.t(az, "sites"), headers=hp, json=nuova).status_code == 201


def test_il_deny_prevale_sulla_delega_e_i_deny_di_sede_non_valgono_per_le_altre_sedi(
    amb: Amb, az: Azienda
) -> None:
    d, _ = amb.utente(az, D, [az.s1, az.s2])
    a, h = amb.utente(az, A, [az.s1, az.s2])
    amb.delega(az, a, d, az.s1)
    amb.delega(az, a, d, az.s2)
    amb.nega(az, a, d, PERMESSO, az.s2)  # deny sulla chiave dei parametri per la sede 2
    amb.sede(h, az.s2)
    assert put_s(amb, az, az.s2, h, PCT, 12, 0).status_code == 403  # il deny prevale sulla delega
    # la delega di configurazione copre anche azienda_sedi: il deny dei parametri non la tocca
    assert amb.client.patch(amb.s(az, az.s2), headers={**h, **se(1)}, json={"name": "Ok"}).status_code == 200
    amb.sede(h, az.s1)
    assert put_s(amb, az, az.s1, h, PCT, 12, 0).status_code == 200  # controllo positivo
    amb.nega(az, a, d, PERMESSO_SEDI, None)  # deny su tutte le sedi
    assert amb.client.patch(amb.s(az, az.s1), headers={**h, **se(1)}, json={"name": "No"}).status_code == 403


def test_altra_azienda_404_uniforme_e_nessun_effetto(amb: Amb, az: Azienda, altra: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, az.s1)
    for r in (
        amb.client.get(amb.t(altra, "parameters"), headers=h),
        put_t(amb, altra, h, PCT, 12, 0),
        amb.client.post(amb.t(altra, "sites"), headers=h, json={"code": "N", "name": "N", "timezone": "UTC"}),
        amb.client.get(amb.s(altra, altra.s1, "parameters"), headers=h),
        put_s(amb, altra, altra.s1, h, PCT, 12, 0),
        amb.client.get(amb.s(az, altra.s1, "parameters"), headers=h),  # sede di un'altra azienda nel percorso
        put_s(amb, az, altra.s1, h, PCT, 12, 0),
        amb.client.patch(amb.s(az, altra.s1), headers={**h, **se(1)}, json={"name": "X"}),
    ):
        assert r.status_code == 404 and r.json()["code"] == "risorsa_non_disponibile", r.request.url
    assert amb.revisioni(az) == [] and amb.revisioni(altra) == []
    assert amb.righe(altra, "SELECT name FROM site ORDER BY code") == [("Sede omonima",)] * 2
    assert put_t(amb, az, h, PCT, 12, 0).status_code == 200  # controllo positivo


def test_senza_contesto_di_sede_le_rotte_s_sono_409_e_senza_ticket_401(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    assert put_s(amb, az, az.s1, h, PCT, 12, 0).status_code == 409
    assert amb.client.get(amb.s(az, az.s1, "parameters"), headers=h).status_code == 409
    amb.sede(h, az.s2)  # contesto diverso dalla sede del percorso
    assert put_s(amb, az, az.s1, h, PCT, 12, 0).status_code == 409
    assert amb.revisioni(az) == []
    assert amb.client.get(amb.t(az, "parameters")).status_code == 401
    assert amb.client.put(amb.s(az, az.s1, "parameters", PCT), json={"value": 1}).status_code == 401
    assert put_s(amb, az, az.s2, h, PCT, 12, 0).status_code == 200  # positivo


# --- sedi: POST T/sites e PATCH S --------------------------------------------------------------------


def test_crea_sede_assegna_l_ambito_a_chi_crea_e_alle_direzioni_con_tutta_l_azienda(
    amb: Amb, az: Azienda
) -> None:
    d, h = amb.utente(az, D, [az.s1, az.s2])
    altro_d, h_altro = amb.utente(az, D, [az.s1, az.s2])  # mandato su tutta l'azienda: la riceve (DEC-66)
    parziale, h_parziale = amb.utente(az, D, [az.s1])
    revocato, _ = amb.utente(az, D, [az.s1, az.s2])
    sospeso, _ = amb.utente(az, D, [az.s1, az.s2])
    adm, _ = amb.utente(az, A, [az.s1, az.s2])
    oper, _ = amb.utente(az, O, [az.s1, az.s2])
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE account_site_scope SET revoked_at = now(), revoked_by = %s WHERE account_id = %s "
            "AND site_id = %s",
            (d, revocato, az.s2),
        )  # ambito revocato: non copre piu tutte le sedi
        c.execute("UPDATE account SET status = 'sospeso' WHERE id = %s", (sospeso,))
    revisioni = amb.righe(az, "SELECT id, auth_revision FROM account ORDER BY id")
    corpo = {"code": "NORD-1", "name": "  Sede Nord ", "timezone": "Europe/Rome", "address": "Via Finta 1"}
    r = amb.client.post(amb.t(az, "sites"), headers=h, json=corpo)
    assert r.status_code == 201 and r.headers["etag"] == '"1"'
    nuova = uuid.UUID(r.json()["id"])
    assert r.json() == {
        "id": str(nuova),
        "code": "NORD-1",
        "name": "Sede Nord",
        "timezone": "Europe/Rome",
        "address": "Via Finta 1",
        "version": 1,
    }
    ricevuta = amb.righe(
        az, "SELECT account_id, granted_by FROM account_site_scope WHERE site_id = %s", nuova
    )
    assert sorted(ricevuta) == sorted([(d, d), (altro_d, d)])
    assert not {parziale, revocato, sospeso, adm, oper} & {x[0] for x in ricevuta}
    assert amb.righe(az, "SELECT id, auth_revision FROM account ORDER BY id") == revisioni, (
        "auth_revision ferma"
    )
    elenco = {s["id"] for s in amb.client.get(amb.t(az, "sites"), headers=h).json()["items"]}
    assert elenco == {str(az.s1), str(az.s2), str(nuova)}
    elenco_altro = {s["id"] for s in amb.client.get(amb.t(az, "sites"), headers=h_altro).json()["items"]}
    assert str(nuova) in elenco_altro, "la Direzione con tutta l'azienda copre la nuova sede"
    elenco_parziale = {
        s["id"] for s in amb.client.get(amb.t(az, "sites"), headers=h_parziale).json()["items"]
    }
    assert elenco_parziale == {str(az.s1)}, "il mandato parziale resta tale"
    ((azione, esito, _, sede, bersaglio, tipo, oggetto),) = amb.eventi(az, "sede.crea")
    assert (azione, esito, sede, bersaglio, tipo, oggetto) == (
        "sede.crea",
        "consentito",
        nuova,
        nuova,
        "site",
        PERMESSO_SEDI,
    )
    ((azione, esito, _, sede, bersaglio, tipo, oggetto),) = amb.eventi(az, "sede.ambito_esteso")
    assert (azione, esito, sede, bersaglio, tipo, oggetto) == (
        "sede.ambito_esteso",
        "consentito",
        nuova,
        altro_d,
        "account",
        PERMESSO_SEDI,
    )
    # codice gia usato: 409 senza effetti; anche con maiuscole diverse (indice su lower(code))
    for codice in ("NORD-1", "nord-1", "Nord-1"):
        r = amb.client.post(amb.t(az, "sites"), headers=h, json={**corpo, "code": codice})
        assert r.status_code == 409, codice
    assert len(amb.righe(az, "SELECT id FROM site")) == 3
    assert len(amb.righe(az, "SELECT 1 FROM account_site_scope WHERE site_id = %s", nuova)) == 2
    # la sede nuova e subito utilizzabile: contesto e parametri
    amb.sede(h, nuova)
    assert put_s(amb, az, nuova, h, PCT, 11, 0).status_code == 200


def test_codice_sede_senza_distinzione_di_maiuscole_ma_per_azienda(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    _, h_altra = amb.utente(altra, D, [altra.s1, altra.s2])
    base = {"name": "N", "timezone": "UTC"}
    assert amb.client.post(amb.t(az, "sites"), headers=h, json={**base, "code": "nord-1"}).status_code == 201
    assert amb.client.post(amb.t(az, "sites"), headers=h, json={**base, "code": "NORD-1"}).status_code == 409
    assert (
        amb.client.post(amb.t(altra, "sites"), headers=h_altra, json={**base, "code": "NORD-1"}).status_code
        == 201
    ), "un'altra azienda puo usare lo stesso codice"


@pytest.mark.parametrize(
    "fuso", ["posix/Europe/Rome", "right/UTC", "localtime", "europe/rome", "Europe/Rome "]
)
def test_fuso_alias_di_percorso_rifiutato(amb: Amb, az: Azienda, fuso: str) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    r = amb.client.post(amb.t(az, "sites"), headers=h, json={"code": "F1", "name": "N", "timezone": fuso})
    assert r.status_code == 422 and len(amb.righe(az, "SELECT id FROM site")) == 2
    ok = amb.client.post(
        amb.t(az, "sites"), headers=h, json={"code": "F1", "name": "N", "timezone": "Europe/Rome"}
    )
    assert ok.status_code == 201
    assert (
        amb.client.patch(
            amb.s(az, az.s1), headers={**amb.sede(h, az.s1), **se(1)}, json={"timezone": fuso}
        ).status_code
        == 422
    )


def test_crea_sede_e_parametri_aziendali_si_serializzano_con_lo_stesso_lock(amb: Amb, az: Azienda) -> None:
    """TOCTOU (revisione DEC-26): `POST T/sites` aspetta il lock consultivo dell'azienda dei parametri."""
    import threading
    import time

    _, h = amb.utente(az, D, [az.s1, az.s2])
    esito: list[int] = []
    corpo = {"code": "LK1", "name": "N", "timezone": "UTC"}
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT pg_advisory_xact_lock(hashtextextended(%s, 0))", (f"parametri:{az.id}",))
        t = threading.Thread(
            target=lambda: esito.append(
                amb.client.post(amb.t(az, "sites"), headers=h, json=corpo).status_code
            )
        )
        t.start()
        time.sleep(1.0)
        assert esito == [] and t.is_alive(), "la creazione attende chi tiene il lock dell'azienda"
        c.commit()  # rilascia il lock
    t.join(10)
    assert esito == [201]


def test_websocket_dopo_crea_sede_rivaluta_tutte_le_connessioni_dell_azienda(amb: Amb, az: Azienda) -> None:
    """DEC-66. Una Direzione con tutta l'azienda conserva `tenant` e copre la nuova sede. Una connessione
    rimasta sottoscritta a `tenant` dopo che l'ambito dell'account e stato ridotto direttamente nel database
    (mandato ormai parziale) riceve `scope_changed` al `POST T/sites`: la rivalutazione tocca anche gli
    account diversi dal creatore."""
    _, h = amb.utente(az, D, [az.s1, az.s2])
    pieno, hp = amb.utente(az, D, [az.s1, az.s2])
    ridotto, hr = amb.utente(az, D, [az.s1, az.s2])
    intest = {"origin": "https://hub.prova"}
    with (
        amb.client.websocket_connect("/api/v1/ws", headers={**intest, **hp}) as ws_pieno,
        amb.client.websocket_connect("/api/v1/ws", headers={**intest, **hr}) as ws_ridotto,
    ):
        for ws in (ws_pieno, ws_ridotto):
            ws.send_json({"tipo": "subscribe", "ambito": "tenant"})
            assert ws.receive_json()["kind"] == "subscribed"
        with psycopg.connect(amb.owner) as c:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            c.execute(
                "UPDATE account_site_scope SET revoked_at = now(), revoked_by = %s "
                "WHERE account_id = %s AND site_id = %s",
                (ridotto, ridotto, az.s2),
            )
        r = amb.client.post(
            amb.t(az, "sites"), headers=h, json={"code": "WS1", "name": "N", "timezone": "UTC"}
        )
        assert r.status_code == 201
        nuova = r.json()["id"]
        assert ws_ridotto.receive_json() == {"kind": "scope_changed", "ambito": "tenant"}
        # il mandato pieno conserva `tenant` e copre la nuova sede
        ws_pieno.send_json({"tipo": "subscribe", "ambito": f"site:{nuova}"})
        assert ws_pieno.receive_json()["kind"] == "subscribed"
        ws_pieno.send_json({"tipo": "subscribe", "ambito": "tenant"})
        assert ws_pieno.receive_json()["kind"] == "subscribed", "tenant ancora ammesso, nessun scope_changed"
    assert pieno


@pytest.mark.parametrize(
    "corpo",
    [
        {"code": "", "name": "N", "timezone": "Europe/Rome"},
        {"code": "con spazio", "name": "N", "timezone": "Europe/Rome"},
        {"code": "X" * 33, "name": "N", "timezone": "Europe/Rome"},
        {"code": "OK1", "name": "   ", "timezone": "Europe/Rome"},
        {"code": "OK1", "name": "N\u0000", "timezone": "Europe/Rome"},
        {"code": "OK1", "name": "N", "timezone": "Marte/Olympus"},
        {"code": "OK1", "name": "N", "timezone": "../etc/passwd"},
        {"code": "OK1", "name": "N", "timezone": "Europe/Rome", "tenant_id": str(uuid.uuid4())},
        {"code": "OK1", "name": "N"},
        {"code": "OK1", "name": "N", "timezone": "Europe/Rome", "address": ""},
    ],
)
def test_crea_sede_con_corpo_non_valido_422_senza_scritture(
    amb: Amb, az: Azienda, corpo: dict[str, Any]
) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    r = amb.client.post(amb.t(az, "sites"), headers=h, json=corpo)
    assert r.status_code == 422
    assert len(amb.righe(az, "SELECT id FROM site")) == 2
    ok = amb.client.post(amb.t(az, "sites"), headers=h, json={"code": "OK1", "name": "N", "timezone": "UTC"})
    assert ok.status_code == 201  # controllo positivo


def test_patch_sede_versione_codice_immutabile_e_delega(amb: Amb, az: Azienda) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    a, ha = amb.utente(az, A, [az.s1, az.s2])
    amb.delega(az, a, d, az.s1)
    amb.sede(hd, az.s1)
    url = amb.s(az, az.s1)
    r = amb.client.patch(url, headers={**hd, **se(1)}, json={"name": "Nome nuovo", "address": "Via Nuova 2"})
    assert r.status_code == 200 and r.headers["etag"] == '"2"'
    assert (r.json()["name"], r.json()["address"], r.json()["version"], r.json()["code"]) == (
        "Nome nuovo",
        "Via Nuova 2",
        2,
        "S1",
    )
    assert (
        amb.client.patch(url, headers={**hd, **se(1)}, json={"name": "Vecchia"}).status_code == 412
    )  # stale
    assert amb.client.patch(url, headers=hd, json={"name": "Senza versione"}).status_code == 428
    for corpo in ({}, {"code": "ALTRO"}, {"name": None}, {"timezone": "Marte/X"}, {"tenant_id": str(az.id)}):
        assert amb.client.patch(url, headers={**hd, **se(2)}, json=corpo).status_code == 422, corpo
    assert amb.righe(az, "SELECT code, name, version FROM site WHERE id = %s", az.s1) == [
        ("S1", "Nome nuovo", 2)
    ]
    # solo i campi indicati cambiano; null toglie l'indirizzo
    r = amb.client.patch(url, headers={**hd, **se(2)}, json={"address": None, "timezone": "UTC"})
    assert r.status_code == 200 and r.json()["address"] is None and r.json()["name"] == "Nome nuovo"
    # l'Amministrativo con delega sulla sede la modifica; su un'altra no
    amb.sede(ha, az.s1)
    assert amb.client.patch(url, headers={**ha, **se(3)}, json={"name": "Dal delegato"}).status_code == 200
    amb.sede(ha, az.s2)
    assert amb.client.patch(amb.s(az, az.s2), headers={**ha, **se(1)}, json={"name": "No"}).status_code == 403
    assert amb.righe(az, "SELECT name, version FROM site ORDER BY code") == [
        ("Dal delegato", 4),
        ("Sede omonima", 1),
    ]
    audit = [e[:3] for e in amb.eventi(az, "sede.aggiorna")]
    assert audit.count(("sede.aggiorna", "consentito", None)) == 3
    assert ("sede.aggiorna", "negato", "versione_diversa") in audit
    assert ("sede.aggiorna", "negato", "permesso_negato") in audit


def test_il_database_rifiuta_il_cambio_di_codice_della_sede_anche_al_runtime(
    amb: Amb, az: Azienda, app_dsn: str
) -> None:
    with psycopg.connect(app_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE site SET code = 'ALTRO' WHERE id = %s", (az.s1,))
        # il runtime non sceglie la versione: il trigger la incrementa comunque
        c.execute("UPDATE site SET name = 'Nome', version = 99 WHERE id = %s", (az.s1,))
        assert c.execute("SELECT version FROM site WHERE id = %s", (az.s1,)).fetchone() == (2,)


# --- W-CFG-004: intervalli consigliati, conferma, dettaglio della sede (TV-CFG-004, CA-CFG-004-01) -------


def test_tv_cfg_004_fuori_dal_consigliato_senza_conferma_rifiuto_senza_effetti_con_conferma_salvato(
    amb: Amb, az: Azienda
) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, az.s1)
    atteso = [{"field": "confirm_outside_recommended", "code": "conferma_richiesta"}]
    # 1. i consigliati sono esposti nella definizione, marcati provvisori; nessun suggerimento di valori
    r = amb.client.get(amb.t(az, "parameters"), headers=h)
    d = voce(r, PCT)["definition"]
    assert (d["recommended_minimum"], d["recommended_maximum"], d["provisional"]) == (5, 20, True)
    assert set(d) == {
        "key",
        "datatype",
        "unit",
        "minimum",
        "maximum",
        "recommended_minimum",
        "recommended_maximum",
        "initial_value",
        "definition_version",
        "provisional",
    }
    assert voce(r, "travel_buffer_enabled")["definition"]["recommended_minimum"] is None
    assert all(x["outside_recommended"] is False for x in r.json()["items"])  # i valori iniziali: dentro
    # 2. fuori dai limiti ammessi: rifiuto (con o senza conferma), come prima
    for conferma in (None, False, True):
        r = put_t(amb, az, h, PCT, 51, 0, conferma)
        assert r.status_code == 422 and r.json()["field_errors"] == [
            {"field": "value", "code": "fuori_limiti"}
        ]
    # 3. ammesso ma fuori dal consigliato, senza conferma (campo assente o false): 422, nessun effetto
    for conferma in (None, False):
        r = put_t(amb, az, h, PCT, 21, 0, conferma)
        assert r.status_code == 422 and r.json()["field_errors"] == atteso, r.text
        corpo = r.json()
        corpo.pop("correlation_id")  # identificativo casuale: puo contenere «21» per caso
        assert "21" not in json.dumps(corpo), "il valore ricevuto non torna nella risposta"
        r = put_s(amb, az, az.s1, h, PCT, 4, 0, conferma)
        assert r.status_code == 422 and r.json()["field_errors"] == atteso, r.text
    assert put_t(amb, az, h, "plan_check_d1_time", "13:59", 0, None).status_code == 422
    assert put_t(amb, az, h, "plan_check_d1_time", "18:01", 0, None).status_code == 422
    assert amb.revisioni(az) == [], "nessuna revisione dopo i rifiuti"
    negati = [e for e in amb.eventi(az, "parametri.") if e[1] == "negato"]
    assert {e[2] for e in negati} == {"fuori_limiti", "conferma_richiesta"}
    assert {(e[0], e[2]) for e in negati if e[2] == "conferma_richiesta"} == {
        (parametri.A_IMPOSTA_AZIENDA, "conferma_richiesta"),
        (parametri.A_IMPOSTA_SEDE, "conferma_richiesta"),
    }
    # 4. valore dentro il consigliato con conferma true: accettato normalmente, non segnalato
    r = put_t(amb, az, h, PCT, 12, 0, True)
    assert r.status_code == 200 and r.json()["outside_recommended"] is False
    # 5. fuori dal consigliato con conferma: salvato, la risposta lo indica
    r = put_t(amb, az, h, PCT, 21, 1, True)
    assert r.status_code == 200 and r.headers["etag"] == '"2"'
    assert (r.json()["value"], r.json()["outside_recommended"]) == (21, True)
    r = put_t(amb, az, h, "plan_check_d1_time", "13:59", 0, True)
    assert r.status_code == 200 and r.json()["outside_recommended"] is True
    r = put_s(amb, az, az.s1, h, PCT, 4, 0, True)
    assert r.status_code == 200 and (r.json()["value"], r.json()["outside_recommended"]) == (4, True)
    assert r.json()["inherited_value"] == 21
    # il valore ereditato dalla sede B e fuori dal consigliato: lo dice anche la lettura
    amb.sede(h, az.s2)
    assert voce(amb.client.get(amb.s(az, az.s2, "parameters"), headers=h), PCT)["outside_recommended"] is True
    assert voce(amb.client.get(amb.t(az, "parameters"), headers=h), PCT)["outside_recommended"] is True
    # 6. reset: torna al valore ereditato (qui ancora fuori dal consigliato) e lo storico resta
    amb.sede(h, az.s1)
    r = del_s(amb, az, az.s1, h, PCT, 1)
    assert r.status_code == 200 and (r.json()["value"], r.json()["outside_recommended"]) == (21, True)
    assert [(x[1], x[2], x[3], x[4]) for x in amb.revisioni(az, PCT)] == [
        (None, 1, 12, False),
        (None, 2, 21, False),
        (az.s1, 1, 4, False),
        (az.s1, 2, None, True),
    ]
    # 7. la conferma non scavalca gli altri controlli: tipo e margine
    assert put_t(amb, az, h, PCT, "30", 2, True).status_code == 422
    r = put_t(amb, az, h, MIN, 30, 0, True)  # fuori dal consigliato (0-10) ma > max efficace 20
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "margine_viaggio_incoerente"
    r = amb.client.put(
        amb.t(az, "parameters", PCT),
        headers={**h, **se(2)},
        json={"value": 22, "confirm_outside_recommended": "si"},
    )
    assert r.status_code == 422
    assert len(amb.revisioni(az, PCT)) == 4 and amb.revisioni(az, MIN) == []


def test_tv_cfg_004_booleano_e_limiti_consigliati_ai_bordi(amb: Amb, az: Azienda) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    assert put_t(amb, az, h, "travel_buffer_enabled", False, 0, None).status_code == 200  # nessun consigliato
    for chiave, v, ok in (("gps_stale_minutes", 5, True), ("gps_stale_minutes", 15, True)):
        assert put_t(amb, az, h, chiave, v, 0 if v == 5 else 1, None).status_code == (200 if ok else 422)
    assert put_t(amb, az, h, "gps_stale_minutes", 16, 2, None).status_code == 422
    assert put_t(amb, az, h, "gps_stale_minutes", 4, 2, None).status_code == 422
    assert [x[2] for x in amb.revisioni(az, "gps_stale_minutes")] == [1, 2]


def test_tv_cfg_004_permessi_invariati_con_la_conferma_operatore_e_amministrativo(
    amb: Amb, az: Azienda
) -> None:
    d, _ = amb.utente(az, D, [az.s1, az.s2])
    a, ha = amb.utente(az, A, [az.s1, az.s2])
    _, ho = amb.utente(az, O, [az.s1])
    amb.delega(az, a, d, az.s1)
    amb.sede(ha, az.s1)
    # il delegato conferma un valore fuori dal consigliato sulla propria sede; mai quello aziendale
    assert put_s(amb, az, az.s1, ha, PCT, 30, 0, None).status_code == 422
    assert put_s(amb, az, az.s1, ha, PCT, 30, 0, True).status_code == 200
    assert put_t(amb, az, ha, PCT, 30, 0, True).status_code == 403
    assert put_t(amb, az, ho, PCT, 30, 0, True).status_code == 403
    amb.sede(ha, az.s2)
    assert put_s(amb, az, az.s2, ha, PCT, 30, 0, True).status_code == 403  # nessuna delega su S2
    assert [(x[0], x[1]) for x in amb.revisioni(az)] == [(PCT, az.s1)]


def test_tv_cfg_004_altra_azienda_senza_effetti_con_la_conferma(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    _, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, az.s1)
    assert put_t(amb, altra, h, PCT, 30, 0, True).status_code == 404
    assert put_s(amb, az, altra.s1, h, PCT, 30, 0, True).status_code == 404
    assert amb.revisioni(az) == [] and amb.revisioni(altra) == []


def test_get_sede_dettaglio_con_versione_e_etag_per_patch(amb: Amb, az: Azienda, altra: Azienda) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    a, ha = amb.utente(az, A, [az.s1, az.s2])
    _, ho = amb.utente(az, O, [az.s1])
    amb.delega(az, a, d, az.s1)
    url = amb.s(az, az.s1)
    # D: dettaglio completo, ETag = version; serve per PATCH S
    amb.sede(hd, az.s1)
    r = amb.client.get(url, headers=hd)
    assert r.status_code == 200 and r.headers["etag"] == '"1"'
    assert set(r.json()) == {"id", "code", "name", "timezone", "address", "version"}
    assert (r.json()["id"], r.json()["code"], r.json()["version"]) == (str(az.s1), "S1", 1)
    r = amb.client.patch(url, headers={**hd, **se(r.json()["version"])}, json={"name": "Rinominata"})
    assert r.status_code == 200
    r = amb.client.get(url, headers=hd)
    assert (r.json()["name"], r.json()["version"], r.headers["etag"]) == ("Rinominata", 2, '"2"')
    # A con la delega di configurazione su quella sede: ammesso
    amb.sede(ha, az.s1)
    assert amb.client.get(url, headers=ha).status_code == 200
    # A senza delega su un'altra sede dell'ambito: 403 con audit di negazione; nessun dato nel corpo
    amb.sede(ha, az.s2)
    r = amb.client.get(amb.s(az, az.s2), headers=ha)
    assert r.status_code == 403 and "Sede omonima" not in r.text
    assert amb.eventi(az, "sede.dettaglio")[-1][:3] == ("sede.dettaglio", "negato", "permesso_negato")
    # la delega di un altro tipo non basta
    a2, ha2 = amb.utente(az, A, [az.s1])
    amb.delega(az, a2, d, az.s1, "gdpr")
    amb.sede(ha2, az.s1)
    assert amb.client.get(url, headers=ha2).status_code == 403
    # Operatore: 403, mai il dettaglio
    r = amb.client.get(url, headers=ho)
    assert r.status_code in (403, 409) and "Rinominata" not in r.text
    # altra azienda, nel percorso o per sede: 404 uniforme; senza contesto 409; senza ticket 401
    for u in (amb.s(altra, altra.s1), amb.s(az, altra.s1)):
        r = amb.client.get(u, headers=hd)
        assert r.status_code == 404 and r.json()["code"] == "risorsa_non_disponibile", u
    assert amb.client.get(amb.s(az, az.s2), headers=hd).status_code == 409  # sede attiva: S1
    assert amb.client.get(url).status_code == 401
    assert amb.righe(altra, "SELECT name, version FROM site ORDER BY code") == [("Sede omonima", 1)] * 2
