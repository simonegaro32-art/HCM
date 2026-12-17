"""Sforamenti reali via API e regola pura del conflitto (W-STA-006; REQ-STA-006, CA-STA-006-01, BR-RES-004,
HCM-07 DAT-010, DEC-81, INT-16).

Sessioni reali, ruolo applicativo reale, RLS FORCE. L'orologio del server e quello vero (il database fissa
`reported_at` con `clock_timestamp()`). Il turno di IERI (giorno locale della sede) si inserisce direttamente
col proprietario: le rotte dei turni non scrivono il passato. Provati: CA-STA-006-01 parte reale (sforamento
registrato coi tempi effettivi, conflitto `oltre_turno` con fine prevista e minuti, turno non toccato),
`nessun_turno`, fine dentro il turno (422), giorno e istante fuori finestra (422), idempotenza (stesso invio =
stesso fatto, dati diversi 409), operatore di un'altra sede e di un'altra azienda (404 uniforme), deny e
Operatore 403, audit senza nomi, elenco. Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di dati e commenti nei test)

from __future__ import annotations

import threading
import uuid
import zoneinfo
from collections.abc import Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from hcm_backend.sforamenti import Esito, sforamento
from hcm_backend.turni import Segmento
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import svuota_cataloghi_di_prova
from tests.operatori_ambiente import COGNOME, NOME, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova

PERMESSO = "operativo.operatori.gestire"


# --- regola pura ---------------------------------------------------------------------------------------


def _t(ora: str) -> datetime:
    h, m = (int(x) for x in ora.split(":"))
    return datetime(2030, 1, 7, h, m, tzinfo=UTC)


def _lavoro(da: str, a: str) -> Segmento:
    return Segmento(_t(da), _t(a), "lavoro")


def test_regola_sforamento_conflitto_minuti_e_casi_non_sforamento() -> None:
    spezzato = [
        _lavoro("08:00", "11:00"),
        Segmento(_t("11:00"), _t("11:30"), "pausa"),
        _lavoro("11:30", "14:00"),
        _lavoro("16:00", "18:00"),
    ]
    assert sforamento(spezzato, _t("14:40")) == Esito("oltre_turno", _t("14:00"), 40)
    assert sforamento(spezzato, _t("18:00") + timedelta(seconds=30)) == Esito(
        "oltre_turno", _t("18:00"), 1
    )  # per eccesso
    assert sforamento(spezzato, _t("11:10")) == Esito("oltre_turno", _t("11:00"), 10)  # dentro la pausa
    assert sforamento(spezzato, _t("14:00")) == "entro_il_turno"  # fine esattamente a fine turno
    assert sforamento(spezzato, _t("17:00")) == "entro_il_turno"  # dentro la seconda parte del turno spezzato
    assert sforamento(spezzato, _t("07:30")) == "prima_del_turno"
    assert sforamento([], _t("10:00")) == Esito("nessun_turno")
    assert sforamento([Segmento(_t("09:00"), _t("10:00"), "pausa")], _t("10:30")) == Esito("nessun_turno")


# --- API ------------------------------------------------------------------------------------------------


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
    banco.orologio.ora = datetime.now(UTC).replace(microsecond=0)  # l'orologio vero, come il database
    app = create_app(
        Settings(
            database_url=app_dsn, environment="test", ticket_chiave=CHIAVE_TICKET, totp_chiave=CHIAVE_TOTP
        ),
        registro_audit=banco.audit,
        orologio=banco.orologio,
    )
    banco.audit.collega(app)
    with TestClient(app) as client:
        yield Amb(banco, client)
    svuota_operatori_di_prova(owner_dsn)
    svuota_cataloghi_di_prova(owner_dsn)
    svuota_parametri_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture
def az(amb: Amb) -> Azienda:
    return azienda_nuova(amb.owner)


def fuso(amb: Amb, az: Azienda) -> zoneinfo.ZoneInfo:
    return zoneinfo.ZoneInfo(str(amb.righe(az, "SELECT timezone FROM site WHERE id = %s", az.s1)[0][0]))


def ieri(amb: Amb, az: Azienda) -> date:
    return datetime.now(UTC).astimezone(fuso(amb, az)).date() - timedelta(1)


def locale(amb: Amb, az: Azienda, giorno: date, ora: str) -> datetime:
    h, m = (int(x) for x in ora.split(":"))
    return datetime.combine(giorno, time(h, m), tzinfo=fuso(amb, az)).astimezone(UTC)


def operatore(amb: Amb, az: Azienda, hd: dict[str, str], sede: uuid.UUID, codice: str) -> str:
    corpo = {"code": codice, "first_name": NOME, "last_name": COGNOME}
    r = amb.client.post(amb.s(az, sede, "operators"), headers=hd, json=corpo)
    assert r.status_code == 201, r.text
    return str(r.json()["operator"]["id"])


def turno_passato(
    amb: Amb, az: Azienda, op: str, autore: uuid.UUID, giorno: date, da: str, a: str
) -> uuid.UUID:
    """Turno di un giorno passato scritto dal proprietario (revisione e segmento nella stessa transazione)."""
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        riga: Any = c.execute(
            "INSERT INTO shift_revision (tenant_id, operator_id, site_id, service_date, revision_no, source_kind, created_by) "
            "VALUES (%s, %s, %s, %s, 1, 'manuale', %s) RETURNING id",
            (az.id, op, az.s1, giorno, autore),
        ).fetchone()
        c.execute(
            "INSERT INTO shift_segment (tenant_id, shift_revision_id, period, kind) VALUES (%s, %s, tstzrange(%s, %s, '[)'), 'lavoro')",
            (az.id, riga[0], locale(amb, az, giorno, da), locale(amb, az, giorno, a)),
        )
    return uuid.UUID(str(riga[0]))


def registra(
    amb: Amb, az: Azienda, h: dict[str, str], op: str, giorno: date, fine: datetime, **altro: Any
) -> Any:
    corpo = {
        "service_date": giorno.isoformat(),
        "ended_at": fine.isoformat(),
        "reason": "prestazione_prolungata",
        "client_event_id": str(uuid.uuid4()),
    } | altro
    return amb.client.post(amb.s(az, az.s1, "operators", op, "overruns"), headers=h, json=corpo)


@pytest.mark.db
def test_ca_sta_006_sforamento_reale_con_tempi_effettivi_e_conflitto(amb: Amb, az: Azienda) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, az.s1)
    op = operatore(amb, az, hd, az.s1, "S001")
    senza = operatore(amb, az, hd, az.s1, "S002")
    g = ieri(amb, az)
    rev = turno_passato(amb, az, op, d, g, "08:00", "14:00")
    fine = locale(amb, az, g, "14:40") + timedelta(seconds=20)
    cid = str(uuid.uuid4())
    r = registra(amb, az, hd, op, g, fine, client_event_id=cid)
    assert r.status_code == 201, r.text
    corpo = r.json()
    assert datetime.fromisoformat(corpo["ended_at"]) == fine  # tempo effettivo salvato cosi com'e
    assert (corpo["conflict"], corpo["overrun_minutes"], corpo["shift_id"], corpo["source"]) == (
        "oltre_turno",
        41,
        str(rev),
        "hub",
    )
    assert datetime.fromisoformat(corpo["planned_end"]) == locale(amb, az, g, "14:00")
    # il turno non e toccato: una sola revisione, sempre corrente
    assert amb.righe(
        az, "SELECT id, superseded_at FROM shift_revision WHERE operator_id = %s", uuid.UUID(op)
    ) == [(rev, None)]
    # stesso invio ripetuto: stesso fatto; stesso id con dati diversi: 409
    r2 = registra(amb, az, hd, op, g, fine, client_event_id=cid)
    assert r2.status_code == 201 and r2.json()["id"] == corpo["id"]
    r3 = registra(amb, az, hd, op, g, fine + timedelta(minutes=5), client_event_id=cid)
    assert r3.status_code == 409 and r3.json()["code"] == "evento_duplicato"
    # nessun turno quel giorno: registrato con conflitto `nessun_turno`
    r = registra(amb, az, hd, senza, g, locale(amb, az, g, "15:00"), reason="imprevisto")
    assert r.status_code == 201 and (
        r.json()["conflict"],
        r.json()["overrun_minutes"],
        r.json()["shift_id"],
    ) == ("nessun_turno", None, None)
    # turno della sera fino a mezzanotte: lo sforamento finisce dopo mezzanotte e vale per il giorno del turno
    sera = operatore(amb, az, hd, az.s1, "S003")
    g2 = g - timedelta(1)
    turno_passato(amb, az, sera, d, g2, "18:00", "23:59")
    r = registra(amb, az, hd, sera, g2, locale(amb, az, g, "00:39"))
    assert r.status_code == 201 and (r.json()["conflict"], r.json()["overrun_minutes"]) == (
        "oltre_turno",
        40,
    ), r.text
    # fine dentro il turno: non e uno sforamento
    r = registra(amb, az, hd, op, g, locale(amb, az, g, "13:00"))
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "ended_at", "code": "entro_il_turno"}
    ]
    # elenco dal piu recente
    r = amb.client.get(amb.s(az, az.s1, "operators", op, "overruns"), headers=hd)
    assert r.status_code == 200 and [x["id"] for x in r.json()["items"]] == [corpo["id"]]
    assert amb.righe(az, "SELECT count(*) FROM operator_operational_event") == [(3,)]


@pytest.mark.db
def test_finestre_di_giorno_e_istante(amb: Amb, az: Azienda) -> None:
    _, hd = amb.utente(az, D, [az.s1])
    amb.sede(hd, az.s1)
    op = operatore(amb, az, hd, az.s1, "S101")
    g = ieri(amb, az)
    adesso = datetime.now(UTC)
    casi = [
        (
            g - timedelta(4),
            locale(amb, az, g, "10:00"),
            "service_date",
            "giorno_non_ammesso",
        ),  # oltre 3 giorni fa
        (g + timedelta(2), adesso, "service_date", "giorno_non_ammesso"),  # domani
        (g, adesso + timedelta(minutes=10), "ended_at", "sforamento_non_valido"),  # nel futuro
        (
            g,
            locale(amb, az, g, "00:00") - timedelta(minutes=1),
            "ended_at",
            "sforamento_non_valido",
        ),  # prima del giorno
    ]
    for giorno, fine, campo, codice in casi:
        r = registra(amb, az, hd, op, giorno, fine)
        assert r.status_code == 422 and r.json()["field_errors"] == [{"field": campo, "code": codice}], (
            giorno,
            r.text,
        )
    assert amb.righe(az, "SELECT count(*) FROM operator_operational_event") == [(0,)]


@pytest.mark.db
def test_int_16_altra_sede_altra_azienda_ruoli_e_audit_senza_nomi(amb: Amb, az: Azienda) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, az.s2)
    op2 = operatore(amb, az, hd, az.s2, "S202")  # operatore della sede 2
    amb.sede(hd, az.s1)
    op = operatore(amb, az, hd, az.s1, "S201")
    g = ieri(amb, az)
    fine = locale(amb, az, g, "15:00")
    # operatore della sede 2 dalla sede 1, operatore inesistente, operatore di un'altra azienda: 404 uniforme
    altra = azienda_nuova(amb.owner)
    _, hx = amb.utente(altra, D, [altra.s1])
    amb.sede(hx, altra.s1)
    esterno = operatore(amb, altra, hx, altra.s1, "S299")
    for x in (op2, str(uuid.uuid4()), esterno):
        assert registra(amb, az, hd, x, g, fine).status_code == 404
        assert amb.client.get(amb.s(az, az.s1, "operators", x, "overruns"), headers=hd).status_code == 404
    # Amministrativo della sede: consentito; con deny 403; Operatore 403
    a, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    assert registra(amb, az, ha, op, g, fine).status_code == 201
    amb.nega(az, a, d, PERMESSO, az.s1)
    assert registra(amb, az, ha, op, g, fine).status_code == 403
    assert amb.client.get(amb.s(az, az.s1, "operators", op, "overruns"), headers=ha).status_code == 403
    _, ho = amb.utente(az, O, [az.s1])
    assert registra(amb, az, ho, op, g, fine).status_code == 403
    consentiti = [e for e in amb.eventi(az, "operatori.sforamento") if e[1] == "consentito"]
    assert [(e[0], e[5], e[6]) for e in consentiti] == [
        ("operatori.sforamento_registra", "operator_operational_event", PERMESSO)
    ]
    negati = {e[0] for e in amb.eventi(az, "operatori.sforamento") if e[1] == "negato"}
    assert negati >= {"operatori.sforamento_registra", "operatori.sforamento_elenco"}
    testo = repr(amb.righe(az, "SELECT * FROM security_audit_event")) + repr(
        amb.righe(az, "SELECT * FROM operator_operational_event")
    )
    assert NOME not in testo and COGNOME not in testo and "S201" not in testo


def assegna(
    amb: Amb,
    az: Azienda,
    op: str,
    da: uuid.UUID,
    a: uuid.UUID,
    inizio: datetime,
    fine: datetime,
    autore: uuid.UUID,
    annullata: bool = False,
) -> None:
    """Trasferimento gia iniziato scritto dal proprietario (il trigger vieta l'inizio nel passato: sospeso)."""
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("ALTER TABLE operator_site_assignment DISABLE TRIGGER operator_site_assignment_invarianti")
        c.execute(
            "INSERT INTO operator_site_assignment (tenant_id, operator_id, origin_site_id, destination_site_id, period, "
            "approved_by, cancelled_at, cancelled_by) VALUES (%s, %s, %s, %s, tstzrange(%s, %s, '[)'), %s, %s, %s)",
            (
                az.id,
                op,
                da,
                a,
                inizio,
                fine,
                autore,
                inizio if annullata else None,
                autore if annullata else None,
            ),
        )
        c.execute("ALTER TABLE operator_site_assignment ENABLE TRIGGER operator_site_assignment_invarianti")


@pytest.mark.db
def test_operatore_trasferito_sede_effettiva_e_fine_fuori_dalla_sede(amb: Amb, az: Azienda) -> None:
    d, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, az.s2)
    ospite = operatore(amb, az, hd, az.s2, "S301")  # sede 2, trasferito tutto il giorno nella sede 1
    annullato = operatore(amb, az, hd, az.s2, "S302")  # trasferimento annullato: resta della sede 2
    amb.sede(hd, az.s1)
    mezzo = operatore(amb, az, hd, az.s1, "S303")  # sede 1, trasferito nella sede 2 da mezzogiorno
    g = ieri(amb, az)
    domani = locale(amb, az, g + timedelta(2), "00:00")
    assegna(amb, az, ospite, az.s2, az.s1, locale(amb, az, g, "00:00"), domani, d)
    assegna(amb, az, annullato, az.s2, az.s1, locale(amb, az, g, "00:00"), domani, d, annullata=True)
    assegna(amb, az, mezzo, az.s1, az.s2, locale(amb, az, g, "12:00"), domani, d)
    fine = locale(amb, az, g, "15:00")
    # destinazione: registra e legge; origine (giorno tutto coperto dal trasferimento): 404
    r = registra(amb, az, hd, ospite, g, fine)
    assert r.status_code == 201 and r.json()["conflict"] == "nessun_turno", r.text
    assert amb.client.get(amb.s(az, az.s1, "operators", ospite, "overruns"), headers=hd).status_code == 200
    assert registra(amb, az, hd, annullato, g, fine).status_code == 404  # annullato: mai della sede 1
    assert amb.client.get(amb.s(az, az.s1, "operators", annullato, "overruns"), headers=hd).status_code == 404
    amb.sede(hd, az.s2)
    r = amb.client.post(
        amb.s(az, az.s2, "operators", ospite, "overruns"),
        headers=hd,
        json={
            "service_date": g.isoformat(),
            "ended_at": fine.isoformat(),
            "reason": "altro",
            "client_event_id": str(uuid.uuid4()),
        },
    )
    assert r.status_code == 404
    amb.sede(hd, az.s1)
    # turno nella sede 1 fino alle 11, poi la sede 2: un fine lavoro alle 17 non e della sede 1
    turno_passato(amb, az, mezzo, d, g, "08:00", "11:00")
    r = registra(amb, az, hd, mezzo, g, locale(amb, az, g, "17:00"))
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "ended_at", "code": "fuori_dalla_sede"}
    ]
    r = registra(amb, az, hd, mezzo, g, locale(amb, az, g, "11:30"))
    assert r.status_code == 201 and (r.json()["conflict"], r.json()["overrun_minutes"]) == ("oltre_turno", 30)
    r = registra(amb, az, hd, mezzo, g, locale(amb, az, g, "07:00"))
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "prima_del_turno"


def in_parallelo(*chiamate: Callable[[], Any]) -> list[Any]:
    barriera = threading.Barrier(len(chiamate))

    def avvia(f: Callable[[], Any]) -> Any:
        barriera.wait(10)
        return f()

    with ThreadPoolExecutor(len(chiamate)) as ex:
        return list(ex.map(avvia, chiamate))


@pytest.mark.db
def test_idempotenza_in_parallelo_altra_sede_e_limiti_72_e_36_ore(amb: Amb, az: Azienda) -> None:
    _, hd = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(hd, az.s2)
    op2 = operatore(amb, az, hd, az.s2, "S402")
    amb.sede(hd, az.s1)
    op = operatore(amb, az, hd, az.s1, "S401")
    g = ieri(amb, az)
    fine = locale(amb, az, g, "16:00")
    cid = str(uuid.uuid4())
    esiti = in_parallelo(*(lambda: registra(amb, az, hd, op, g, fine, client_event_id=cid) for _ in range(3)))
    assert [r.status_code for r in esiti] == [201] * 3, [r.text for r in esiti]
    assert len({r.json()["id"] for r in esiti}) == 1
    assert amb.righe(az, "SELECT count(*) FROM operator_operational_event") == [(1,)]
    # stesso id da un'altra sede per un altro operatore: 409, nessun dato dell'altro fatto
    amb.sede(hd, az.s2)
    r = amb.client.post(
        amb.s(az, az.s2, "operators", op2, "overruns"),
        headers=hd,
        json={
            "service_date": g.isoformat(),
            "ended_at": fine.isoformat(),
            "reason": "altro",
            "client_event_id": cid,
        },
    )
    assert r.status_code == 409 and r.json()["code"] == "evento_duplicato" and op not in r.text
    amb.sede(hd, az.s1)
    # oltre 36 ore dall'inizio del giorno di servizio (l'altro ieri): rifiutato
    g2 = g - timedelta(1)
    r = registra(amb, az, hd, op, g2, locale(amb, az, g2, "00:00") + timedelta(hours=36, minutes=1))
    assert r.status_code == 422 and r.json()["field_errors"] == [
        {"field": "ended_at", "code": "sforamento_non_valido"}
    ]
    # oltre 72 ore fa: rifiutato (giorno fuori finestra se l'istante cade quattro giorni fa)
    vecchio = datetime.now(UTC) - timedelta(hours=73)
    giorno = vecchio.astimezone(fuso(amb, az)).date()
    r = registra(amb, az, hd, op, giorno, vecchio)
    atteso = (
        ("ended_at", "sforamento_non_valido")
        if giorno >= g - timedelta(2)
        else ("service_date", "giorno_non_ammesso")
    )
    assert r.status_code == 422 and r.json()["field_errors"] == [{"field": atteso[0], "code": atteso[1]}]
    # lo stesso invio di prima resta lo stesso esito anche se ripetuto dopo altri tentativi
    assert registra(amb, az, hd, op, g, fine, client_event_id=cid).json()["id"] == esiti[0].json()["id"]
