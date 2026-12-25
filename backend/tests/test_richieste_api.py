"""Richieste e occorrenze, parte server dell'ondata 2 di M06 (W-REQ-006, W-REQ-003, W-REQ-008, W-REQ-004, W-REQ-002,
W-HUB-033, W-HUB-025, W-HUB-026; CA-REQ-002-01, CA-REQ-003-01, CA-REQ-004-01, CA-REQ-006-01, CA-REQ-008-01,
CA-HUB-025-01; TV-REQ-006 (prima meta), TV-REQ-003, TV/GX-REQ-008 (parte dati), TV/GX-REQ-004, TV-REQ-002
(parziale), TV/GX-HUB-033, TV/GX-HUB-025, TV/GX-HUB-026 (parte dati); INT-16; L12; DEC-91, DEC-92, DEC-93).

Sessioni reali (login, ticket HMAC), ruolo applicativo reale, RLS FORCE, orologio finto del server
(2030-01-07). Dati SINTETICI: pazienti, qualifiche e prestazioni inventati. Ogni prova negativa ha il suo
controllo positivo. Parti NON coperte (ondata 3): proposte con le sole risorse della sede (seconda meta di
CA-REQ-006-01), rivalutazione della fattibilita (CA-REQ-002-01), esiti distinti di GX-REQ-008, invarianza delle
visite di GX-REQ-004 e verifica col paziente di HUB-026: qui nessuna visita esiste."""
# ruff: noqa: E501 (righe lunghe di SQL e commenti nei test)

from __future__ import annotations

import json
import logging
import uuid
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from hcm_backend import migrate, richieste, sedi
from hcm_backend.config import Settings
from hcm_backend.main import create_app
from tests import conservazione_ambiente as cons
from tests.account_ambiente import Azienda, azienda_nuova
from tests.auth_ambiente import CHIAVE_TICKET, CHIAVE_TOTP, Banco
from tests.cataloghi_ambiente import inserisci_voce, svuota_cataloghi_di_prova
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.parametri_ambiente import A, Amb, D, O, svuota_parametri_di_prova
from tests.pazienti_ambiente import (
    COGNOME,
    NOME,
    PERMESSO_PAZIENTE,
    SENTINELLE,
    TELEFONO,
    VIA,
    corpo_paziente,
    domicilio,
    inserisci_paziente,
    svuota_pazienti_di_prova,
)
from tests.pianificazione_ambiente import origine_di_prova
from tests.richieste_ambiente import (
    PERMESSO_RICHIESTE,
    corpo,
    inserisci_prestazione,
    riga,
    svuota_richieste_di_prova,
)
from tests.veicoli_ambiente import svuota_veicoli_di_prova

pytestmark = pytest.mark.db


@pytest.fixture
def amb(owner_dsn: str, app_dsn: str) -> Iterator[Amb]:
    migrate.run(owner_dsn, "upgrade", "head")
    banco = Banco(owner_dsn, app_dsn)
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
    svuota_richieste_di_prova(owner_dsn)
    svuota_pazienti_di_prova(owner_dsn)
    cons.svuota_conservazione_di_prova(owner_dsn)
    svuota_operatori_di_prova(owner_dsn)
    svuota_veicoli_di_prova(owner_dsn)
    svuota_cataloghi_di_prova(owner_dsn)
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


def chiave() -> dict[str, str]:
    return {"Idempotency-Key": str(uuid.uuid4())}


def direzione(amb: Amb, az: Azienda, sede: uuid.UUID) -> tuple[uuid.UUID, dict[str, str]]:
    d, h = amb.utente(az, D, [az.s1, az.s2])
    amb.sede(h, sede)
    return d, h


def mondo(amb: Amb, az: Azienda, sede: uuid.UUID | None = None) -> SimpleNamespace:
    """Direzione sulla sede, catalogo (due qualifiche, due dotazioni, una prestazione con 3 posti) e un paziente."""
    sede = sede or az.s1
    d, h = direzione(amb, az, sede)
    inf = inserisci_voce(amb.owner, az.id, "qualification", "INF")
    oss = inserisci_voce(amb.owner, az.id, "qualification", "OSS")
    med = inserisci_voce(amb.owner, az.id, "qualification", "MED")
    kit = inserisci_voce(amb.owner, az.id, "equipment_type", "KIT")
    lett = inserisci_voce(amb.owner, az.id, "equipment_type", "LET")
    svc, rev = inserisci_prestazione(
        amb.owner,
        az.id,
        d,
        "P1",
        ruoli=((inf, 2), (oss, 1)),
        dotazioni=((kit, None), (lett, inf)),
        durata=1800,
    )
    svc2, _ = inserisci_prestazione(amb.owner, az.id, d, "P2", ruoli=((oss, 1),), durata=3600)
    paz = inserisci_paziente(amb.owner, az.id, sede, d, "Ada", "Fittizi")
    return SimpleNamespace(
        az=az,
        sede=sede,
        d=d,
        h=h,
        inf=inf,
        oss=oss,
        med=med,
        kit=kit,
        lett=lett,
        svc=svc,
        rev=rev,
        svc2=svc2,
        paz=paz,
    )


def invia(
    amb: Amb,
    m: SimpleNamespace,
    *righe: dict[str, Any],
    key: dict[str, str] | None = None,
    h: dict[str, str] | None = None,
    **extra: Any,
) -> Any:
    return amb.client.post(
        amb.s(m.az, m.sede, "requests"),
        headers={**(h or m.h), **(key or chiave())},
        json=corpo(m.paz, *righe, **extra),
    )


def richiesta(amb: Amb, m: SimpleNamespace, *righe: dict[str, Any], **extra: Any) -> dict[str, Any]:
    r = invia(amb, m, *righe, **extra)
    assert r.status_code == 201, r.text
    return dict(r.json())


def pianifica(amb: Amb, m: SimpleNamespace, rich: dict[str, Any], h: dict[str, str] | None = None) -> Any:
    return amb.client.patch(
        amb.s(m.az, m.sede, "requests", rich["id"]),
        headers={**(h or m.h), **se(rich["version"])},
        json={"state": "da_pianificare"},
    )


def occorrenze(amb: Amb, m: SimpleNamespace, rid: str, **query: Any) -> list[dict[str, Any]]:
    r = amb.client.get(amb.s(m.az, m.sede, "requests", rid, "occurrences"), headers=m.h, params=query)
    assert r.status_code == 200, r.text
    return list(r.json()["items"])


def hash_tabelle(amb: Amb, az: Azienda, *tabelle: str) -> list[Any]:
    return [
        amb.righe(az, f"SELECT coalesce(md5(string_agg(t::text, '|' ORDER BY t::text)), '') FROM {t} t")[0][0]  # noqa: S608
        for t in tabelle
    ]


CATALOGO = (
    "service_catalog",
    "service_revision",
    "service_role_requirement",
    "service_equipment_requirement",
    "qualification",
    "equipment_type",
)


def utc(testo: str) -> datetime:
    return datetime.fromisoformat(testo).astimezone(UTC)


# --- TV-REQ-006 (prima meta): la sede viene dal contesto ------------------------------------------------


def test_tv_req_006_la_sede_e_solo_quella_del_percorso(amb: Amb, az: Azienda, app_dsn: str) -> None:
    m = mondo(amb, az)
    rich = richiesta(amb, m, riga(m.svc))
    assert amb.righe(az, "SELECT site_id FROM service_request") == [(az.s1,)]
    # nessun site_id nel corpo (extra=forbid), ne dalla query: la sede e quella del percorso
    r = amb.client.post(
        amb.s(az, az.s1, "requests"),
        headers={**m.h, **chiave()},
        json={**corpo(m.paz, riga(m.svc)), "site_id": str(az.s2)},
    )
    assert r.status_code == 422
    r = amb.client.post(
        amb.s(az, az.s1, "requests") + f"?site_id={az.s2}",
        headers={**m.h, **chiave()},
        json=corpo(m.paz, riga(m.svc)),
    )
    assert r.status_code == 201
    assert {x[0] for x in amb.righe(az, "SELECT site_id FROM service_request")} == {az.s1}
    # il PATCH non sposta la richiesta
    r = amb.client.patch(
        amb.s(az, az.s1, "requests", rich["id"]), headers={**m.h, **se(1)}, json={"site_id": str(az.s2)}
    )
    assert r.status_code == 422
    # nessuna rotta senza sede, nessun inserimento senza sede nel database (NOT NULL e FK composta)
    assert amb.client.post(
        amb.t(az, "requests"), headers={**m.h, **chiave()}, json=corpo(m.paz, riga(m.svc))
    ).status_code in (404, 405)
    with psycopg.connect(app_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.NotNullViolation):
            c.execute(
                "INSERT INTO service_request (tenant_id, patient_id, priority, created_by) VALUES (%s, %s, 'ordinaria', %s)",
                (az.id, m.paz, m.d),
            )
    # una sede non nel contesto della sessione: 409; fuori ambito: 404 (guardia di sede)
    r = amb.client.post(
        amb.s(az, az.s2, "requests"), headers={**m.h, **chiave()}, json=corpo(m.paz, riga(m.svc))
    )
    assert r.status_code == 409
    assert {x[0] for x in amb.righe(az, "SELECT site_id FROM service_request")} == {az.s1}


# --- TV-REQ-003: singola e ricorrente, nessuna occorrenza confermata ------------------------------------


def test_tv_req_003_singola_e_ricorrente_occorrenze_solo_dopo_il_passaggio_e_nessuna_confermata(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    singola = richiesta(amb, m, riga(m.svc))
    ricorrente = richiesta(
        amb,
        m,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [1, 3], "start_date": "2030-06-03", "end_date": "2030-06-16"},
        ),
    )
    assert singola["state"] == ricorrente["state"] == "bozza"
    assert (
        occorrenze(amb, m, singola["id"]) == [] and occorrenze(amb, m, ricorrente["id"]) == []
    )  # la bozza non genera
    assert amb.righe(az, "SELECT count(*) FROM occurrence") == [(0,)]
    p1 = pianifica(amb, m, singola)
    p2 = pianifica(amb, m, ricorrente)
    assert (
        p1.status_code == p2.status_code == 200
        and p1.json()["state"] == "da_pianificare"
        and p1.json()["version"] == 2
    )
    o1, o2 = occorrenze(amb, m, singola["id"]), occorrenze(amb, m, ricorrente["id"])
    assert [o["occurrence_key"] for o in o1] == ["s:2030-06-03"]
    assert [o["occurrence_key"] for o in o2] == [
        "r1:2030-06-03",
        "r1:2030-06-05",
        "r1:2030-06-10",
        "r1:2030-06-12",
    ]
    assert {o["planning_state"] for o in o1 + o2} == {"da_pianificare"}  # nessuna confermata
    assert utc(o1[0]["window_start"]) == datetime(2030, 6, 3, 6, tzinfo=UTC)  # 08:00 CEST
    assert utc(o1[0]["window_end"]) == datetime(2030, 6, 3, 10, tzinfo=UTC)
    # nessuna visita e nessuna occupazione: il database non ha altro modo di confermare
    assert amb.righe(az, "SELECT count(*) FROM operator_commitment") == [(0,)]
    assert amb.righe(az, "SELECT count(*) FROM vehicle_commitment") == [(0,)]
    # il dettaglio espone la regola e le righe
    d = amb.client.get(amb.s(az, az.s1, "requests", ricorrente["id"]), headers=m.h).json()
    assert d["lines"][0]["kind"] == "ricorrente" and d["lines"][0]["occurrences"] == 4
    assert d["lines"][0]["recurrence"]["weekdays"] == [1, 3]


def test_ricorrenza_per_conteggio_e_ora_legale_fine_marzo_e_ottobre(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    # domeniche 24 e 31 marzo e 7 aprile 2030: il 31 marzo si passa all'ora legale (UTC cambia, l'ora locale no)
    rich = richiesta(
        amb,
        m,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [7], "start_date": "2030-03-24", "occurrence_count": 3},
        ),
    )
    assert pianifica(amb, m, rich).status_code == 200
    inizi = [utc(o["window_start"]).hour for o in occorrenze(amb, m, rich["id"])]
    assert inizi == [7, 6, 6]  # 08:00 locale = 07:00 UTC (CET) poi 06:00 UTC (CEST)
    # fine ottobre: domeniche 20, 27 ottobre e 3 novembre
    rich = richiesta(
        amb,
        m,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [7], "start_date": "2030-10-20", "occurrence_count": 3},
        ),
    )
    assert pianifica(amb, m, rich).status_code == 200
    assert [utc(o["window_start"]).hour for o in occorrenze(amb, m, rich["id"])] == [6, 7, 7]
    # 02:30 del 27 ottobre e ambiguo (due volte): la prima (CEST), una sola occorrenza
    amb_ = richiesta(
        amb,
        m,
        riga(m.svc, requested_date="2030-10-27", window={"start": "02:30", "end": "03:30", "mode": "inizio"}),
    )
    assert pianifica(amb, m, amb_).status_code == 200
    assert utc(occorrenze(amb, m, amb_["id"])[0]["window_start"]) == datetime(2030, 10, 27, 0, 30, tzinfo=UTC)
    # mezzanotte: 18:00-24:00 finisce alla mezzanotte locale del giorno dopo
    sera = richiesta(
        amb,
        m,
        riga(
            m.svc, requested_date="2030-06-03", window={"start": "18:00", "end": "24:00", "mode": "servizio"}
        ),
    )
    assert pianifica(amb, m, sera).status_code == 200
    assert utc(occorrenze(amb, m, sera["id"])[0]["window_end"]) == datetime(2030, 6, 3, 22, tzinfo=UTC)


def test_finestra_inesistente_per_l_ora_legale_rifiutata_con_le_date_e_nulla_e_scritto(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    r = invia(
        amb,
        m,
        riga(m.svc, requested_date="2030-03-31", window={"start": "02:00", "end": "04:00", "mode": "inizio"}),
    )
    assert r.status_code == 422, r.text
    assert r.json()["field_errors"][0]["code"] == "finestra_inesistente" and r.json()["dates"] == [
        "2030-03-31"
    ]
    # giornata di 23 ore: la prestazione di 2 ore con finestra `servizio` 01:00-04:00 (nominali 3, reali 2) ci sta, di 3 no
    r = invia(
        amb,
        m,
        riga(
            m.svc,
            requested_date="2030-03-31",
            authorized_duration_s=3 * 3600,
            window={"start": "01:00", "end": "04:00", "mode": "servizio"},
        ),
    )
    assert (
        r.status_code == 422
        and r.json()["field_errors"][0]["code"] == "finestra_troppo_corta"
        and r.json()["dates"] == ["2030-03-31"]
    )
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(0,)]
    # controllo positivo: il giorno prima la stessa finestra e valida
    ok = invia(
        amb,
        m,
        riga(
            m.svc,
            requested_date="2030-03-30",
            authorized_duration_s=3 * 3600,
            window={"start": "01:00", "end": "04:00", "mode": "servizio"},
        ),
    )
    assert ok.status_code == 201
    # una ricorrenza con UNA data impossibile e rifiutata intera, con la data
    r = invia(
        amb,
        m,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [7], "start_date": "2030-03-24", "occurrence_count": 3},
            window={"start": "02:00", "end": "04:00", "mode": "inizio"},
        ),
    )
    assert r.status_code == 422 and r.json()["dates"] == ["2030-03-31"]


def test_tetti_366_giorni_e_200_occorrenze_con_rifiuto_mai_troncamento(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)

    def ric(**campi: Any) -> Any:
        return invia(amb, m, riga(m.svc, requested_date=None, recurrence=campi))

    tutti = [1, 2, 3, 4, 5, 6, 7]
    casi: list[tuple[dict[str, Any], str]] = [
        (
            {"weekdays": [1], "start_date": "2030-01-01", "end_date": "2031-01-02"},
            "arco_troppo_lungo",
        ),  # 367 giorni
        (
            {"weekdays": tutti, "start_date": "2030-01-01", "end_date": "2030-12-31"},
            "troppe_occorrenze",
        ),  # 365 date
        (
            {"weekdays": [1], "start_date": "2030-01-01", "occurrence_count": 100},
            "arco_troppo_lungo",
        ),  # 700 giorni
        ({"weekdays": [1], "start_date": "2030-06-03", "end_date": "2030-06-01"}, "fine_prima_dell_inizio"),
        ({"weekdays": [2], "start_date": "2030-06-03", "end_date": "2030-06-03"}, "nessuna_occorrenza"),
    ]
    for corpo_r, codice in casi:
        r = ric(**corpo_r)
        assert r.status_code == 422, (corpo_r, r.text)
        assert r.json()["field_errors"][0]["code"] == codice, (corpo_r, r.text)
    for cattivo in (
        {"weekdays": tutti, "start_date": "2030-01-01", "occurrence_count": 201},  # oltre 200 (contratto)
        {"weekdays": [1], "start_date": "2030-06-03"},  # ne fine ne conteggio
        {
            "weekdays": [1],
            "start_date": "2030-06-03",
            "end_date": "2030-07-01",
            "occurrence_count": 3,
        },  # entrambi
        {"weekdays": [0], "start_date": "2030-06-03", "occurrence_count": 3},
        {"weekdays": [1, 1], "start_date": "2030-06-03", "occurrence_count": 3},
        {"weekdays": [], "start_date": "2030-06-03", "occurrence_count": 3},
    ):
        assert ric(**cattivo).status_code == 422, cattivo
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(0,)]
    # controlli positivi sui limiti esatti: 200 occorrenze ammesse e 366 giorni ammessi (2032 e bisestile)
    r200 = ric(weekdays=tutti, start_date="2030-01-01", occurrence_count=200)
    assert r200.status_code == 201
    assert pianifica(amb, m, r200.json()).status_code == 200
    assert amb.righe(az, "SELECT count(*) FROM occurrence") == [(200,)]
    r366 = ric(weekdays=[1], start_date="2032-01-01", end_date="2032-12-31")
    assert r366.status_code == 201


def test_generazione_concorrente_un_solo_vincitore_e_nessuna_occorrenza_duplicata(
    amb: Amb, az: Azienda, app_dsn: str
) -> None:
    # NB: questa prova esercita la SERIALIZZAZIONE col `FOR UPDATE` della richiesta (un vincitore, gli altri 412), NON il
    # ramo `ON CONFLICT DO NOTHING` della generazione, che con il blocco non e raggiungibile da due richieste HTTP: la
    # seconda barriera (UNIQUE sulla chiave stabile) e provata sotto con un inserimento diretto.
    m = mondo(amb, az)
    rich = richiesta(
        amb,
        m,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [1, 2, 3, 4, 5], "start_date": "2030-06-03", "occurrence_count": 20},
        ),
    )
    url = amb.s(az, az.s1, "requests", rich["id"])
    with ThreadPoolExecutor(max_workers=4) as pool:
        esiti = list(
            pool.map(
                lambda _: amb.client.patch(url, headers={**m.h, **se(1)}, json={"state": "da_pianificare"}),
                range(4),
            )
        )
    assert sorted(r.status_code for r in esiti) == [200, 412, 412, 412], [r.text for r in esiti]
    assert amb.righe(az, "SELECT count(*), count(DISTINCT occurrence_key) FROM occurrence") == [(20, 20)]
    # seconda barriera: la chiave stabile e UNIQUE per riga, anche col ruolo applicativo
    with psycopg.connect(app_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        riga_id = c.execute("SELECT id FROM request_line").fetchone()[0]  # type: ignore[index]
        base = (
            az.id,
            az.s1,
            rich["id"],
            riga_id,
            "r1:2030-06-03",
            "2030-06-03",
            "2030-06-03T06:00Z",
            "2030-06-03T10:00Z",
        )
        with pytest.raises(psycopg.errors.UniqueViolation):
            c.execute(
                "INSERT INTO occurrence (tenant_id, site_id, request_id, request_line_id, occurrence_key, intended_date, window_start, window_end) VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
                base,
            )


def test_patch_if_match_428_412_nessun_effetto_se_uguale_e_scadenza(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rich = richiesta(amb, m, riga(m.svc))
    url = amb.s(az, az.s1, "requests", rich["id"])
    assert amb.client.patch(url, headers=m.h, json={"priority": "urgente"}).status_code == 428
    assert (
        amb.client.patch(url, headers={**m.h, "If-Match": "abc"}, json={"priority": "urgente"}).status_code
        == 428
    )
    assert amb.client.patch(url, headers={**m.h, **se(7)}, json={"priority": "urgente"}).status_code == 412
    assert amb.client.get(url, headers=m.h).json()["priority"] == "ordinaria"  # nulla e cambiato
    for vuoto in (
        {},
        {"priority": None},
        {"state": None},
        {"state": "bozza"},
        {"state": "annullata"},
        {"site_id": str(az.s2)},
    ):
        assert amb.client.patch(url, headers={**m.h, **se(1)}, json=vuoto).status_code == 422, vuoto
    # un PATCH senza modifiche effettive non scrive: nessuna versione nuova, nessun evento
    prima = amb.righe(az, "SELECT count(*) FROM request_event")
    r = amb.client.patch(url, headers={**m.h, **se(1)}, json={"priority": "ordinaria"})
    assert r.status_code == 200 and r.json()["version"] == 1 and r.headers["ETag"] == '"1"'
    assert amb.righe(az, "SELECT count(*) FROM request_event") == prima
    # scadenza: nel passato (rispetto all'orologio del server) o senza fuso 422; futura ok; null la toglie
    for cattiva in ("2029-01-01T00:00:00Z", "2031-01-01T00:00:00"):
        assert amb.client.patch(url, headers={**m.h, **se(1)}, json={"deadline": cattiva}).status_code == 422
    r = amb.client.patch(url, headers={**m.h, **se(1)}, json={"deadline": "2030-07-01T10:00:00+02:00"})
    assert (
        r.status_code == 200
        and r.json()["version"] == 2
        and utc(r.json()["deadline"]) == datetime(2030, 7, 1, 8, tzinfo=UTC)
    )
    r = amb.client.patch(url, headers={**m.h, **se(2)}, json={"deadline": None})
    assert r.status_code == 200 and r.json()["deadline"] is None and r.json()["version"] == 3
    # `da_pianificare` e a senso unico: ripetere il passaggio non rigenera nulla e non cambia la versione
    r = amb.client.patch(url, headers={**m.h, **se(3)}, json={"state": "da_pianificare"})
    assert r.status_code == 200 and r.json()["state"] == "da_pianificare" and r.json()["version"] == 4
    r = amb.client.patch(url, headers={**m.h, **se(4)}, json={"state": "da_pianificare"})
    assert r.status_code == 200 and r.json()["version"] == 4
    assert amb.righe(az, "SELECT count(*) FROM occurrence") == [(1,)]
    # la priorita resta modificabile prima della conferma
    r = amb.client.patch(url, headers={**m.h, **se(4)}, json={"priority": "urgente"})
    assert r.status_code == 200 and r.json()["priority"] == "urgente"


# --- TV/GX-REQ-008: richiesta multiprestazione (parte dati) ---------------------------------------------


def test_tv_gx_req_008_due_prestazioni_a_frequenza_diversa_in_una_sola_richiesta(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    rich = richiesta(
        amb,
        m,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [1], "start_date": "2030-06-03", "end_date": "2030-06-30"},
        ),  # 4 lunedi
        riga(
            m.svc2,
            requested_date=None,
            recurrence={"weekdays": [2, 4], "start_date": "2030-06-03", "end_date": "2030-06-16"},
            window={"start": "14:00", "end": "17:00", "mode": "servizio"},
        ),  # 4 date
        riga(m.svc2, requested_date="2030-06-20"),  # una singola
    )
    assert rich["lines_count"] == 3 and [x["line_no"] for x in rich["lines"]] == [1, 2, 3]
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(1,)]  # una sola richiesta
    assert pianifica(amb, m, rich).status_code == 200
    occ = occorrenze(amb, m, rich["id"])
    per_riga = {n: [o["occurrence_key"] for o in occ if o["line_no"] == n] for n in (1, 2, 3)}
    assert len(per_riga[1]) == 4 and len(per_riga[2]) == 4 and per_riga[3] == ["s:2030-06-20"]
    # indipendenza dei dati: durate, finestre, posti e regole sono per riga
    d = amb.client.get(amb.s(az, az.s1, "requests", rich["id"]), headers=m.h).json()
    assert [x["authorized_duration_s"] for x in d["lines"]] == [1800, 3600, 3600]
    assert d["lines"][1]["window"] == {"start": "14:00", "end": "17:00", "mode": "servizio"}
    assert next(len(o["role_slots"]) for o in occ if o["line_no"] == 1) == 3
    assert next(len(o["role_slots"]) for o in occ if o["line_no"] == 2) == 1
    # il contratto non ha stato di fattibilita aggregato: nessuna dimensione per la richiesta intera
    assert "feasibility_state" not in d and "confirmation_state" not in d
    # nessun legame fra le righe: le occorrenze di una riga non hanno la regola dell'altra
    assert amb.righe(az, "SELECT count(DISTINCT recurrence_revision_id) FROM occurrence") == [(2,)]
    # una richiesta senza righe o con piu di 20 righe e rifiutata
    assert invia(amb, m).status_code == 422
    assert invia(amb, m, *[riga(m.svc)] * 21).status_code == 422


# --- TV/GX-REQ-004: priorita ----------------------------------------------------------------------------


def test_tv_gx_req_004_due_priorita_la_terza_e_rifiutata_anche_dal_database(
    amb: Amb, az: Azienda, app_dsn: str
) -> None:
    m = mondo(amb, az)
    ordinaria = richiesta(amb, m, riga(m.svc))
    urgente = richiesta(amb, m, riga(m.svc), priority="urgente")
    assert (ordinaria["priority"], urgente["priority"]) == ("ordinaria", "urgente")
    assert invia(amb, m, riga(m.svc)).json()["priority"] == "ordinaria"  # default
    for terza in ("critica", "alta", "", "URGENTE"):
        assert invia(amb, m, riga(m.svc), priority=terza).status_code == 422, terza
    with psycopg.connect(app_dsn) as c:  # il CHECK del database
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.CheckViolation):
            c.execute(
                "INSERT INTO service_request (tenant_id, site_id, patient_id, priority, created_by) VALUES (%s, %s, %s, 'critica', %s)",
                (az.id, az.s1, m.paz, m.d),
            )
    url = amb.s(az, az.s1, "requests", ordinaria["id"])
    assert amb.client.patch(url, headers={**m.h, **se(1)}, json={"priority": "critica"}).status_code == 422
    r = amb.client.patch(url, headers={**m.h, **se(1)}, json={"priority": "urgente"})
    assert r.status_code == 200 and r.json()["priority"] == "urgente"


def test_gx_req_004_un_urgenza_non_tocca_le_occupazioni_confermate(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    op = inserisci_operatore(amb.owner, az.id, az.s1, "URG01")
    with psycopg.connect(
        amb.owner
    ) as c:  # un'occupazione confermata (M05) nello stesso giorno della richiesta
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        rev, blocco = origine_di_prova(  # dopo 0048 l'occupazione cita revisione e blocco
            c,
            az.id,
            az.s1,
            m.d,
            datetime(2030, 6, 3, 6, tzinfo=UTC),
            datetime(2030, 6, 3, 7, tzinfo=UTC),
            operatori=[op],
        )
        c.execute(
            "INSERT INTO operator_commitment (tenant_id, site_id, operator_id, occupied_range, created_by, source_schedule_revision_id, route_block_id) "
            "VALUES (%s, %s, %s, tstzrange('2030-06-03T06:00Z', '2030-06-03T07:00Z', '[)'), %s, %s, %s)",
            (az.id, az.s1, op, m.d, rev, blocco),
        )
    prima = hash_tabelle(amb, az, "operator_commitment", "vehicle_commitment")
    assert prima[0] != ""  # controllo positivo: c'e un'occupazione da proteggere
    urgente = richiesta(amb, m, riga(m.svc), priority="urgente")
    assert pianifica(amb, m, urgente).status_code == 200
    r = amb.client.patch(
        amb.s(az, az.s1, "requests", urgente["id"]), headers={**m.h, **se(2)}, json={"priority": "ordinaria"}
    )
    assert r.status_code == 200
    assert hash_tabelle(amb, az, "operator_commitment", "vehicle_commitment") == prima
    # nessuna scrittura del modulo sulle occupazioni: il ruolo applicativo non puo nemmeno modificarle
    assert amb.righe(az, "SELECT active FROM operator_commitment") == [(True,)]


# --- TV-REQ-002 (parziale): extra per la singola visita, catalogo invariato -----------------------------


def test_tv_req_002_extra_della_singola_visita_catalogo_e_altre_richieste_invariati(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    altra_richiesta = richiesta(amb, m, riga(m.svc, requested_date="2030-06-04"))
    assert pianifica(amb, m, altra_richiesta).status_code == 200
    catalogo_prima = hash_tabelle(amb, az, *CATALOGO)
    occ_altra_prima = occorrenze(amb, m, altra_richiesta["id"])
    ex = richiesta(
        amb,
        m,
        riga(
            m.svc,
            extra_roles=[{"qualification_id": str(m.med), "count": 1}],
            extra_equipment=[{"equipment_type_id": str(m.kit)}],
        ),
    )
    assert pianifica(amb, m, ex).status_code == 200
    (o,) = occorrenze(amb, m, ex["id"])
    assert [(p["slot_no"], p["origin"]) for p in o["role_slots"]] == [
        (1, "catalogo"),
        (2, "catalogo"),
        (3, "catalogo"),
        (4, "aggiuntivo"),
    ]
    assert o["role_slots"][3]["qualification_id"] == str(m.med)
    equip = sorted((e["equipment_type_id"], e["slot_no"], e["origin"]) for e in o["equipment"])
    assert equip == sorted(
        [(str(m.kit), None, "catalogo"), (str(m.lett), None, "catalogo"), (str(m.kit), None, "aggiuntivo")]
    )
    # catalogo e altre richieste invariati (confronto con hash): l'extra e solo di questa visita
    assert hash_tabelle(amb, az, *CATALOGO) == catalogo_prima
    assert occorrenze(amb, m, altra_richiesta["id"]) == occ_altra_prima
    assert [len(x["role_slots"]) for x in occ_altra_prima] == [3]


def test_dec_93_dotazione_di_catalogo_condivisa_dalla_visita(amb: Amb, az: Azienda) -> None:
    """DEC-93 p.5 (titolare, 2026-12-18): una dotazione legata a una qualifica con piu posti e della visita,
    senza posto; lo stesso tipo legato a due qualifiche (o anche senza) diventa UNA sola riga."""
    m = mondo(amb, az)
    svc, _ = inserisci_prestazione(
        amb.owner,
        az.id,
        m.d,
        "P3",
        ruoli=((m.inf, 2), (m.oss, 1)),
        dotazioni=((m.lett, m.inf), (m.lett, m.oss), (m.lett, None)),
        durata=1800,
    )
    r = richiesta(amb, m, riga(svc, requested_date="2030-06-05"))
    assert pianifica(amb, m, r).status_code == 200
    (o,) = occorrenze(amb, m, r["id"])
    assert len(o["role_slots"]) == 3
    assert [(e["equipment_type_id"], e["slot_no"], e["origin"]) for e in o["equipment"]] == [
        (str(m.lett), None, "catalogo")
    ]
    # una nuova richiesta senza extra ha solo i posti del catalogo
    pulita = richiesta(amb, m, riga(m.svc, requested_date="2030-06-05"))
    assert pianifica(amb, m, pulita).status_code == 200
    assert {p["origin"] for p in occorrenze(amb, m, pulita["id"])[0]["role_slots"]} == {"catalogo"}
    # extra di qualifiche o dotazioni inesistenti, di un'altra azienda o disattivate: 422 senza valori
    for cattivo in (
        riga(m.svc, extra_roles=[{"qualification_id": str(uuid.uuid4())}]),
        riga(m.svc, extra_equipment=[{"equipment_type_id": str(uuid.uuid4())}]),
        riga(uuid.uuid4()),
        riga(m.svc, extra_roles=[{"qualification_id": str(m.med)}, {"qualification_id": str(m.med)}]),
        riga(m.svc, extra_roles=[{"qualification_id": str(m.med), "count": 11}]),
    ):
        assert invia(amb, m, cattivo).status_code == 422
    # durata autorizzata diversa dal catalogo: solo della riga, mai arrotondata
    r = richiesta(amb, m, riga(m.svc, authorized_duration_s=2701))
    assert r["lines"][0]["authorized_duration_s"] == 2701
    assert amb.righe(az, "SELECT duration_s FROM service_revision WHERE service_id = %s", m.svc) == [(1800,)]
    assert invia(amb, m, riga(m.svc, authorized_duration_s=0)).status_code == 422
    assert invia(amb, m, riga(m.svc, authorized_duration_s=86401)).status_code == 422


def test_extra_con_qualifica_disattivata_o_prestazione_disattivata_rifiutati(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE qualification SET active = false WHERE id = %s", (m.med,))
    assert invia(amb, m, riga(m.svc, extra_roles=[{"qualification_id": str(m.med)}])).status_code == 422
    assert (
        invia(amb, m, riga(m.svc, extra_roles=[{"qualification_id": str(m.inf)}])).status_code == 201
    )  # positivo
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE service_catalog SET active = false WHERE id = %s", (m.svc2,))
    assert invia(amb, m, riga(m.svc2)).status_code == 422


# --- TV/GX-HUB-033: origine amministrativa --------------------------------------------------------------


def test_tv_gx_hub_033_nessuna_rotta_dell_app_o_di_azienda_crea_richieste_e_l_operatore_e_403(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    app: Any = amb.client.app
    percorsi = {
        (r.path, metodo)
        for r in app.routes
        if "request" in getattr(r, "path", "") and "transfer" not in r.path
        for metodo in (r.methods or ())
    }
    base = "/api/v1/tenants/{tenant_id}/sites/{site_id}/requests"
    assert percorsi == {
        (base, "GET"),
        (base, "POST"),
        (base + "/{request_id}", "GET"),
        (base + "/{request_id}", "PATCH"),
        (base + "/{request_id}/occurrences", "GET"),
        (base + "/{request_id}/occurrences/{occurrence_id}/cancel", "POST"),  # annulla, non crea (DEC-106)
        (base + "/{request_id}/duplicate-check", "POST"),
        (base + "/{request_id}/retry-planning", "POST"),
    }
    # nessuna rotta `/me/` (app, sessione) o di azienda che parli di richieste
    assert not [r.path for r in app.routes if "/me" in getattr(r, "path", "") and "request" in r.path]
    for tentativo in (
        "/api/v1/me/requests",
        "/api/v1/me/visits/requests",
        f"/api/v1/tenants/{az.id}/requests",
    ):
        for metodo in ("post", "put", "patch"):
            r = getattr(amb.client, metodo)(
                tentativo, headers={**m.h, **chiave()}, json=corpo(m.paz, riga(m.svc))
            )
            assert r.status_code in (404, 405), (tentativo, r.status_code)
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(0,)]
    # l'Operatore e negato (403) su tutte le rotte, con corpo valido e non valido, prima di ogni lettura
    _, ho = amb.utente(az, O, [az.s1])
    rid = str(uuid.uuid4())
    url = amb.s(az, az.s1, "requests")
    prima = len(amb.eventi(az, sedi.A_PREFISSO_GUARDIA + "richieste_"))
    for r in (
        amb.client.post(url, headers={**ho, **chiave()}, json=corpo(m.paz, riga(m.svc))),
        amb.client.post(url, headers={**ho, **chiave()}, json={"x": 1}),
        amb.client.post(url, headers=ho, json=corpo(m.paz, riga(m.svc))),  # anche senza chiave
        amb.client.get(url, headers=ho),
        amb.client.get(f"{url}/{rid}", headers=ho),
        amb.client.patch(f"{url}/{rid}", headers={**ho, **se(1)}, json={"priority": "urgente"}),
        amb.client.patch(f"{url}/{rid}", headers=ho, json={}),
        amb.client.get(f"{url}/{rid}/occurrences", headers=ho),
        amb.client.post(f"{url}/{rid}/duplicate-check", headers=ho),
        amb.client.post(f"{url}/{rid}/retry-planning", headers=ho),
    ):
        assert r.status_code == 403, r.text
    guardia = [
        e
        for e in amb.eventi(az, sedi.A_PREFISSO_GUARDIA + "richieste_")[prima:]
        if e[2] == "ruolo_non_consentito"
    ]
    assert len(guardia) == 9 and {e[1] for e in guardia} == {"negato"}
    # controllo positivo: la Direzione dell'hub crea dopo la comunicazione (origine amministrativa)
    r = invia(amb, m, riga(m.svc))
    assert r.status_code == 201
    assert amb.righe(az, "SELECT created_by FROM service_request") == [(m.d,)]


# --- TV/GX-HUB-025: avviso duplicati e idempotenza tecnica -----------------------------------------------


def test_tv_hub_025_due_prestazioni_identiche_avviso_non_bloccante_solo_id_e_date(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    prima = richiesta(amb, m, riga(m.svc))
    seconda = richiesta(amb, m, riga(m.svc))  # NON bloccata: stessa prestazione, paziente e data
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(2,)]
    r = amb.client.post(amb.s(az, az.s1, "requests", seconda["id"], "duplicate-check"), headers=m.h)
    assert r.status_code == 200, r.text
    assert r.json() == {
        "duplicates": [{"request_id": prima["id"], "line_no": 1, "date": "2030-06-03"}],
        "truncated": False,
    }
    # altra data, altra prestazione, altro paziente: nessun avviso
    altra_data = richiesta(amb, m, riga(m.svc, requested_date="2030-06-04"))
    altra_prest = richiesta(amb, m, riga(m.svc2))
    p2 = inserisci_paziente(amb.owner, az.id, az.s1, m.d, "Bea", "Altrui")
    altro_paz = amb.client.post(
        amb.s(az, az.s1, "requests"), headers={**m.h, **chiave()}, json=corpo(p2, riga(m.svc))
    ).json()
    for x in (altra_data, altra_prest, altro_paz):
        r = amb.client.post(amb.s(az, az.s1, "requests", x["id"], "duplicate-check"), headers=m.h)
        assert r.status_code == 200 and r.json() == {"duplicates": [], "truncated": False}
    # la richiesta si puo comunque pianificare: l'avviso non vincola
    assert pianifica(amb, m, seconda).status_code == 200
    # un duplicato in un'altra SEDE non si rivela (stesso paziente reso visibile anche li)
    d2, h2 = direzione(amb, az, az.s2)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "INSERT INTO patient_site_access (tenant_id, patient_id, site_id, access_basis, granted_by) VALUES (%s, %s, %s, 'richiesta', %s)",
            (az.id, m.paz, az.s2, d2),
        )
    r = amb.client.post(
        amb.s(az, az.s2, "requests"), headers={**h2, **chiave()}, json=corpo(m.paz, riga(m.svc))
    )
    assert r.status_code == 201
    r = amb.client.post(amb.s(az, az.s2, "requests", r.json()["id"], "duplicate-check"), headers=h2)
    assert r.json()["duplicates"] == []  # le due richieste della sede 1 non compaiono


def test_duplicate_check_ricorrenze_tetto_di_50_risultati(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    giornaliera = {"weekdays": [1, 2, 3, 4, 5, 6, 7], "start_date": "2030-06-03", "occurrence_count": 60}
    a = richiesta(amb, m, riga(m.svc, requested_date=None, recurrence=giornaliera))
    b = richiesta(amb, m, riga(m.svc, requested_date=None, recurrence=giornaliera))
    r = amb.client.post(amb.s(az, az.s1, "requests", b["id"], "duplicate-check"), headers=m.h)
    assert r.status_code == 200 and r.json()["truncated"] is True and len(r.json()["duplicates"]) == 50
    assert {d["request_id"] for d in r.json()["duplicates"]} == {a["id"]}
    assert [d["date"] for d in r.json()["duplicates"]] == sorted(d["date"] for d in r.json()["duplicates"])
    # una singola contro una serie: una sola data in comune
    s = richiesta(amb, m, riga(m.svc, requested_date="2030-06-10"))
    r = amb.client.post(amb.s(az, az.s1, "requests", s["id"], "duplicate-check"), headers=m.h)
    assert {(d["date"], d["request_id"]) for d in r.json()["duplicates"]} == {
        ("2030-06-10", a["id"]),
        ("2030-06-10", b["id"]),
    }
    assert set(r.json()["duplicates"][0]) == {"request_id", "line_no", "date"}  # solo id e date


def test_tv_hub_025_retry_con_la_stessa_chiave_nessuna_seconda_richiesta_ne_occorrenza(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    k = chiave()
    corpo_r = corpo(
        m.paz,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [1], "start_date": "2030-06-03", "occurrence_count": 3},
        ),
    )
    url = amb.s(az, az.s1, "requests")
    r1 = amb.client.post(url, headers={**m.h, **k}, json=corpo_r)
    r2 = amb.client.post(url, headers={**m.h, **k}, json=corpo_r)
    assert (r1.status_code, r2.status_code) == (201, 201) and r1.json()["id"] == r2.json()["id"]
    assert "Idempotent-Replayed" not in r1.headers and r2.headers["Idempotent-Replayed"] == "true"
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(1,)]
    assert amb.righe(az, "SELECT count(*) FROM request_command_receipt") == [(1,)]
    assert amb.righe(az, "SELECT count(*) FROM request_event") == [(1,)]
    # il retry dopo il passaggio a da_pianificare restituisce comunque la stessa richiesta, mai un'altra occorrenza
    assert pianifica(amb, m, r1.json()).status_code == 200
    r3 = amb.client.post(url, headers={**m.h, **k}, json=corpo_r)
    assert (
        r3.status_code == 201
        and r3.json()["id"] == r1.json()["id"]
        and r3.json()["state"] == "da_pianificare"
    )
    assert amb.righe(az, "SELECT count(*) FROM occurrence") == [(3,)]
    # stessa chiave e corpo diverso: 409 `chiave_riutilizzata`, nulla di nuovo
    diverso = corpo(m.paz, riga(m.svc, requested_date="2030-06-09"))
    r4 = amb.client.post(url, headers={**m.h, **k}, json=diverso)
    assert r4.status_code == 409 and r4.json()["code"] == "chiave_riutilizzata"
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(1,)]
    # chiave mancante o non UUID: 428
    for h in (
        {},
        {"Idempotency-Key": "non-un-uuid"},
        {"Idempotency-Key": ""},
        {"Idempotency-Key": "{" + str(uuid.uuid4()) + "}"},
    ):
        r = amb.client.post(url, headers={**m.h, **h}, json=diverso)
        assert r.status_code == 428, h
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(1,)]
    # impronta canonica: ordine dei campi e degli extra non cambia l'esito (stesso corpo semantico)
    k2 = chiave()
    a = {
        "patient_id": str(m.paz),
        "lines": [
            {
                "window": {"mode": "inizio", "end": "12:00", "start": "08:00"},
                "requested_date": "2030-06-11",
                "service_id": str(m.svc),
                "extra_roles": [
                    {"qualification_id": str(m.med)},
                    {"qualification_id": str(m.oss), "count": 1},
                ],
            }
        ],
    }
    b = json.loads(json.dumps(a))
    b["lines"][0]["extra_roles"].reverse()
    b = {
        "lines": b["lines"],
        "priority": "ordinaria",
        "patient_id": b["patient_id"],
    }  # priorita esplicita = default
    ra = amb.client.post(url, headers={**m.h, **k2}, json=a)
    rb = amb.client.post(url, headers={**m.h, **k2}, json=b)
    assert ra.status_code == rb.status_code == 201 and ra.json()["id"] == rb.json()["id"]
    # un invio fallito non consuma la chiave (nessuna ricevuta persa): paziente inesistente poi valido
    k3 = chiave()
    r = amb.client.post(url, headers={**m.h, **k3}, json=corpo(uuid.uuid4(), riga(m.svc)))
    assert r.status_code == 404
    assert amb.righe(
        az, "SELECT count(*) FROM request_command_receipt WHERE idempotency_key = %s", k3["Idempotency-Key"]
    ) == [(0,)]
    assert amb.client.post(url, headers={**m.h, **k3}, json=corpo(m.paz, riga(m.svc))).status_code == 201


def test_la_chiave_e_per_account_e_per_sede(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    k = chiave()
    url = amb.s(az, az.s1, "requests")
    corpo_r = corpo(m.paz, riga(m.svc))
    r1 = amb.client.post(url, headers={**m.h, **k}, json=corpo_r)
    assert r1.status_code == 201
    # un altro account con la stessa chiave NON vede la ricevuta di altri: crea una propria richiesta
    _, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    r2 = amb.client.post(url, headers={**ha, **k}, json=corpo_r)
    assert r2.status_code == 201 and r2.json()["id"] != r1.json()["id"]
    assert amb.righe(az, "SELECT count(*) FROM request_command_receipt") == [(2,)]
    # la stessa chiave dello stesso account su un'altra sede (stesso corpo): l'impronta include la sede -> 409
    amb.sede(m.h, az.s2)
    r3 = amb.client.post(amb.s(az, az.s2, "requests"), headers={**m.h, **k}, json=corpo_r)
    assert r3.status_code == 409 and r3.json()["code"] == "chiave_riutilizzata"
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(2,)]


def test_tv_hub_025_stessa_chiave_in_parallelo_una_sola_richiesta_mai_500(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    k = chiave()
    url = amb.s(az, az.s1, "requests")
    corpo_r = corpo(
        m.paz,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [1], "start_date": "2030-06-03", "occurrence_count": 2},
        ),
    )
    with ThreadPoolExecutor(max_workers=5) as pool:
        esiti = list(pool.map(lambda _: amb.client.post(url, headers={**m.h, **k}, json=corpo_r), range(5)))
    assert {r.status_code for r in esiti} == {201}, [r.text for r in esiti]
    assert len({r.json()["id"] for r in esiti}) == 1
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(1,)]
    assert amb.righe(az, "SELECT count(*) FROM request_command_receipt") == [(1,)]
    # chiavi diverse in parallelo: richieste diverse, nessun errore
    with ThreadPoolExecutor(max_workers=3) as pool:
        esiti = list(
            pool.map(lambda _: amb.client.post(url, headers={**m.h, **chiave()}, json=corpo_r), range(3))
        )
    assert {r.status_code for r in esiti} == {201} and len({r.json()["id"] for r in esiti}) == 3
    # stessa chiave, corpi diversi in parallelo: un solo vincitore, gli altri 409
    k2 = chiave()
    corpi = [corpo(m.paz, riga(m.svc, requested_date=f"2030-07-0{i}")) for i in (1, 2, 3)]
    with ThreadPoolExecutor(max_workers=3) as pool:
        esiti = list(pool.map(lambda c: amb.client.post(url, headers={**m.h, **k2}, json=c), corpi))
    assert sorted(r.status_code for r in esiti) == [201, 409, 409], [r.text for r in esiti]


# --- TV/GX-HUB-026 (parte dati): finestra della disponibilita del paziente -----------------------------


def test_tv_gx_hub_026_finestra_modalita_obbligatoria_griglia_e_nessun_calendario_del_paziente(
    amb: Amb, az: Azienda, app_dsn: str
) -> None:
    m = mondo(amb, az)
    r = richiesta(amb, m, riga(m.svc, window={"start": "09:15", "end": "11:45", "mode": "servizio"}))
    assert r["lines"][0]["window"] == {"start": "09:15", "end": "11:45", "mode": "servizio"}
    assert amb.righe(az, "SELECT window_start_min, window_end_min, window_mode FROM request_line") == [
        (555, 705, "servizio")
    ]
    for cattiva in (
        {"start": "09:10", "end": "11:45", "mode": "inizio"},  # fuori dalla griglia di 15 minuti
        {"start": "09:15", "end": "11:50", "mode": "inizio"},
        {"start": "12:00", "end": "08:00", "mode": "inizio"},  # fine prima dell'inizio
        {"start": "08:00", "end": "08:00", "mode": "inizio"},
        {"start": "24:00", "end": "24:00", "mode": "inizio"},  # 24:00 solo come fine
        {"start": "08:00", "end": "24:15", "mode": "inizio"},  # oltre la giornata
        {"start": "08:00", "end": "12:00"},  # modalita obbligatoria
        {"start": "08:00", "end": "12:00", "mode": "qualsiasi"},
        {"start": "8:00", "end": "12:00", "mode": "inizio"},
    ):
        assert invia(amb, m, riga(m.svc, window=cattiva)).status_code == 422, cattiva
    assert invia(amb, m, riga(m.svc, window=None)).status_code == 422
    # `servizio`: la prestazione (30 minuti) deve stare nella finestra
    assert (
        invia(amb, m, riga(m.svc, window={"start": "08:00", "end": "08:15", "mode": "servizio"})).status_code
        == 422
    )
    assert (
        invia(amb, m, riga(m.svc, window={"start": "08:00", "end": "08:15", "mode": "inizio"})).status_code
        == 201
    )
    assert (
        invia(amb, m, riga(m.svc, window={"start": "08:00", "end": "08:30", "mode": "servizio"})).status_code
        == 201
    )
    # il database ripete le regole (anche col ruolo applicativo)
    with psycopg.connect(app_dsn) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        rid = c.execute(
            "SELECT request_id, service_id, service_revision_id FROM request_line LIMIT 1"
        ).fetchone()
        assert rid is not None
        with pytest.raises(
            psycopg.errors.IntegrityError
        ):  # riga aggiunta a una richiesta non in bozza o fuori griglia
            c.execute(
                "INSERT INTO request_line (tenant_id, request_id, line_no, kind, requested_date, service_id, service_revision_id, authorized_duration_s, window_start_min, window_end_min, window_mode) VALUES (%s, %s, 9, 'singola', '2030-06-03', %s, %s, 600, 7, 60, 'inizio')",
                (az.id, rid[0], rid[1], rid[2]),
            )
    # nessun calendario del paziente: nessuna tabella o rotta di disponibilita
    tabelle = {
        t[0]
        for t in amb.righe(
            az, "SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'"
        )
    }
    assert not {
        t
        for t in tabelle
        if t.startswith(("patient", "request")) and any(x in t for x in ("availab", "calendar", "disponib"))
    }
    assert {
        "vehicle_unavailability"
    } <= tabelle  # controllo positivo: il filtro vede le tabelle di disponibilita delle risorse
    colonne = {
        c[0]
        for c in amb.righe(
            az,
            "SELECT column_name FROM information_schema.columns WHERE table_name IN ('patient', 'patient_address', 'service_request', 'request_line')",
        )
    }
    assert not {c for c in colonne if "availab" in c or "calendar" in c}


# --- Lettura: elenco, cursore, dettaglio, privacy --------------------------------------------------------


def test_elenco_paginato_cursore_filtri_e_patient_display_solo_con_per_021(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    creati = [
        richiesta(
            amb, m, riga(m.svc, requested_date=f"2030-06-0{i}"), priority="urgente" if i == 4 else "ordinaria"
        )["id"]
        for i in range(3, 7)
    ]
    url = amb.s(az, az.s1, "requests")
    r = amb.client.get(url, headers=m.h)
    assert r.status_code == 200
    assert [x["id"] for x in r.json()["items"]] == creati[::-1]  # dalla piu recente
    assert r.json()["items"][0]["patient_display"] == "Fittizi Ada" and r.json()["next_cursor"] is None
    p1 = amb.client.get(url, headers=m.h, params={"limit": 3}).json()
    assert len(p1["items"]) == 3 and p1["next_cursor"] == p1["items"][-1]["id"]
    p2 = amb.client.get(url, headers=m.h, params={"limit": 3, "cursor": p1["next_cursor"]}).json()
    assert [x["id"] for x in p1["items"] + p2["items"]] == creati[::-1] and p2["next_cursor"] is None
    assert [
        x["priority"]
        for x in amb.client.get(url, headers=m.h, params={"priority": "urgente"}).json()["items"]
    ] == ["urgente"]
    assert len(amb.client.get(url, headers=m.h, params={"state": "bozza"}).json()["items"]) == 4
    assert amb.client.get(url, headers=m.h, params={"state": "da_pianificare"}).json()["items"] == []
    assert amb.client.get(url, headers=m.h, params={"limit": 101}).status_code == 422
    assert amb.client.get(url, headers=m.h, params={"priority": "critica"}).status_code == 422
    # un cursore che non e di questa sede (o inesistente) da una pagina vuota, senza rivelare nulla
    assert amb.client.get(url, headers=m.h, params={"cursor": str(uuid.uuid4())}).json()["items"] == []
    # il nome compare solo con PER-021: un Amministrativo con deny su PER-021 vede la richiesta senza nome
    a, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    assert (
        amb.client.get(url, headers=ha).json()["items"][0]["patient_display"] == "Fittizi Ada"
    )  # controllo positivo
    amb.nega(az, a, m.d, PERMESSO_PAZIENTE, az.s1)
    cieco = amb.client.get(url, headers=ha)
    assert cieco.status_code == 200 and all(x["patient_display"] is None for x in cieco.json()["items"])
    assert amb.client.get(f"{url}/{creati[0]}", headers=ha).json()["patient_display"] is None
    assert "Fittizi" not in cieco.text and "Ada" not in cieco.text
    assert amb.client.get(f"{url}/{creati[0]}", headers=ha).json()["patient_id"] == str(m.paz)


def test_un_accesso_revocato_toglie_il_nome_del_paziente_dalla_richiesta(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rich = richiesta(amb, m, riga(m.svc))
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute("UPDATE patient_site_access SET revoked_by = %s WHERE patient_id = %s", (m.d, m.paz))
    d = amb.client.get(amb.s(az, az.s1, "requests", rich["id"]), headers=m.h).json()
    assert d["patient_display"] is None and d["patient_id"] == str(m.paz)
    # e non si crea una nuova richiesta per un paziente non piu visibile
    assert invia(amb, m, riga(m.svc)).status_code == 404


def test_occorrenze_paginate_con_posti_e_dotazioni(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rich = richiesta(
        amb,
        m,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [1, 2, 3, 4, 5, 6, 7], "start_date": "2030-06-03", "occurrence_count": 7},
        ),
    )
    pianifica(amb, m, rich)
    url = amb.s(az, az.s1, "requests", rich["id"], "occurrences")
    p1 = amb.client.get(url, headers=m.h, params={"limit": 3}).json()
    p2 = amb.client.get(url, headers=m.h, params={"limit": 3, "cursor": p1["next_cursor"]}).json()
    p3 = amb.client.get(url, headers=m.h, params={"limit": 3, "cursor": p2["next_cursor"]}).json()
    date_viste = [o["intended_date"] for p in (p1, p2, p3) for o in p["items"]]
    assert date_viste == [f"2030-06-0{i}" for i in range(3, 10)] and p3["next_cursor"] is None
    assert all(len(o["role_slots"]) == 3 and len(o["equipment"]) == 2 for o in p1["items"])
    assert amb.client.get(url, headers=m.h, params={"cursor": str(uuid.uuid4())}).json()["items"] == []


# --- INT-16: due aziende, due sedi -----------------------------------------------------------------------


def test_int_16_due_aziende_due_sedi_amministrativo_deny_operatore_404_uniforme(
    amb: Amb, az: Azienda, altra: Azienda
) -> None:
    m = mondo(amb, az)
    m_altra = mondo(amb, altra)
    d2, hd2 = direzione(amb, az, az.s2)
    p2 = inserisci_paziente(amb.owner, az.id, az.s2, d2, "Dino", "Seconda")
    r_s1 = richiesta(amb, m, riga(m.svc))
    r_s2 = amb.client.post(
        amb.s(az, az.s2, "requests"), headers={**hd2, **chiave()}, json=corpo(p2, riga(m.svc))
    ).json()
    r_altra = richiesta(amb, m_altra, riga(m_altra.svc))
    _, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    a_deny, ha_deny = amb.utente(az, A, [az.s1])
    amb.nega(az, a_deny, m.d, PERMESSO_RICHIESTE, az.s1)
    amb.sede(ha_deny, az.s1)
    _, ho = amb.utente(az, O, [az.s1])
    url = amb.s(az, az.s1, "requests")
    assert [x["id"] for x in amb.client.get(url, headers=ha).json()["items"]] == [
        r_s1["id"]
    ]  # solo la propria sede
    # richiesta di un'altra sede o di un'altra azienda dal percorso della propria sede: 404 uniforme
    esiti = set()
    for estraneo in (r_s2["id"], r_altra["id"], str(uuid.uuid4())):
        u = f"{url}/{estraneo}"
        for r in (
            amb.client.get(u, headers=m.h),
            amb.client.patch(u, headers={**m.h, **se(1)}, json={"priority": "urgente"}),
            amb.client.get(u + "/occurrences", headers=m.h),
            amb.client.post(u + "/duplicate-check", headers=m.h),
        ):
            esiti.add((r.status_code, r.json()["code"]))
    assert esiti == {(404, "risorsa_non_disponibile")}
    # l'altra azienda non vede nulla della prima, nemmeno col percorso giusto della propria sede
    assert (
        amb.client.get(amb.s(altra, altra.s1, "requests", r_s1["id"]), headers=m_altra.h).status_code == 404
    )
    assert amb.client.get(amb.s(az, az.s1, "requests", r_s1["id"]), headers=m_altra.h).status_code in (
        401,
        403,
        404,
    )
    assert [
        x["id"] for x in amb.client.get(amb.s(altra, altra.s1, "requests"), headers=m_altra.h).json()["items"]
    ] == [r_altra["id"]]
    # controllo positivo: la Direzione della sede 2 legge la propria richiesta
    assert amb.client.get(amb.s(az, az.s2, "requests", r_s2["id"]), headers=hd2).status_code == 200
    # un paziente di un'altra sede o azienda: 404 uniforme alla creazione, nulla scritto
    for estraneo in (p2, m_altra.paz, uuid.uuid4()):
        r = amb.client.post(url, headers={**m.h, **chiave()}, json=corpo(estraneo, riga(m.svc)))
        assert (r.status_code, r.json()["code"]) == (404, "risorsa_non_disponibile")
    # prestazione di un'altra azienda: 422 (non esiste per questa azienda)
    assert invia(amb, m, riga(m_altra.svc)).status_code == 422
    # sede fuori ambito dell'Amministrativo: guardia (404/409); deny e Operatore: 403 su tutte le rotte
    assert amb.client.get(amb.s(az, az.s2, "requests"), headers=ha).status_code in (404, 409)
    prima = len(amb.eventi(az, "richieste."))
    for h in (ha_deny, ho):
        u = f"{url}/{r_s1['id']}"
        for r in (
            amb.client.get(url, headers=h),
            amb.client.post(url, headers={**h, **chiave()}, json=corpo(m.paz, riga(m.svc))),
            amb.client.get(u, headers=h),
            amb.client.patch(u, headers={**h, **se(1)}, json={"priority": "urgente"}),
            amb.client.get(u + "/occurrences", headers=h),
            amb.client.post(u + "/duplicate-check", headers=h),
        ):
            assert r.status_code == 403, r.text
    negati = [e for e in amb.eventi(az, "richieste.")[prima:] if e[1] == "negato"]
    assert len(negati) == 6 and {e[2] for e in negati} == {"permesso_negato"}, negati
    assert {e[0] for e in negati} == {
        "richieste.elenco", "richieste.crea", "richieste.dettaglio", "richieste.modifica",
        "richieste.occorrenze", "richieste.controllo_duplicati",
    }  # fmt: skip
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(2,)]  # nulla e cambiato
    assert amb.client.get(f"{url}/{r_s1['id']}", headers=m.h).json()["priority"] == "ordinaria"
    # controllo positivo dell'Amministrativo autorizzato
    assert (
        amb.client.patch(f"{url}/{r_s1['id']}", headers={**ha, **se(1)}, json={"priority": "urgente"}).json()[
            "priority"
        ]
        == "urgente"
    )


# --- Eventi, storico operativo e L12 -----------------------------------------------------------------


def test_eventi_e_storico_operativo_solo_con_codici_e_uuid(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rich = richiesta(amb, m, riga(m.svc))
    url = amb.s(az, az.s1, "requests", rich["id"])
    assert (
        amb.client.patch(
            url, headers={**m.h, **se(1)}, json={"priority": "urgente", "deadline": "2030-08-01T10:00:00Z"}
        ).status_code
        == 200
    )
    assert (
        amb.client.patch(url, headers={**m.h, **se(2)}, json={"state": "da_pianificare"}).status_code == 200
    )
    eventi = amb.righe(
        az, "SELECT action, site_id, actor_account_id FROM request_event ORDER BY created_at, id"
    )
    assert [e[0] for e in eventi] == [
        "creata",
        "priorita_modificata",
        "scadenza_modificata",
        "da_pianificare",
    ]
    assert all(e[1:] == (az.s1, m.d) for e in eventi)
    storico = amb.righe(
        az,
        "SELECT aggregate_type, aggregate_id, event_type, before_after_minimal, site_id FROM operational_history_event WHERE aggregate_type = 'richiesta' ORDER BY occurred_at, id",
    )
    assert [s[2] for s in storico] == [
        "richiesta.creata",
        "richiesta.priorita_modificata",
        "richiesta.scadenza_modificata",
        "richiesta.da_pianificare",
    ]
    assert all(str(s[1]) == rich["id"] and s[4] == az.s1 and s[0] == "richiesta" for s in storico)
    assert storico[1][3] == {"before": {"priority": "ordinaria"}, "after": {"priority": "urgente"}}
    assert storico[3][3] == {"before": {"state": "bozza"}, "after": {"state": "da_pianificare"}}
    audit = [e for e in amb.eventi(az, "richieste.") if e[1] == "consentito"]
    assert [e[0] for e in audit] == ["richieste.crea", "richieste.modifica", "richieste.modifica"]
    assert all(e[5] == "service_request" and e[6] == PERMESSO_RICHIESTE and e[3] == az.s1 for e in audit)


def test_l12_nome_telefono_e_indirizzo_assenti_da_log_audit_eventi_storico_ricevute_ed_errori(
    amb: Amb, az: Azienda, caplog: pytest.LogCaptureFixture, capfd: pytest.CaptureFixture[str]
) -> None:
    caplog.set_level(logging.DEBUG)
    m = mondo(amb, az)
    r = amb.client.post(amb.s(az, az.s1, "patients"), headers=m.h, json=corpo_paziente(address=domicilio()))
    assert r.status_code == 201
    paz = uuid.UUID(r.json()["id"])
    m.paz = paz
    rich = richiesta(
        amb,
        m,
        riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": [1], "start_date": "2030-06-03", "occurrence_count": 2},
        ),
    )
    assert (
        COGNOME in amb.client.get(amb.s(az, az.s1, "requests", rich["id"]), headers=m.h).text
    )  # solo nella risposta della rotta
    url = amb.s(az, az.s1, "requests")
    k = chiave()
    risposte = [
        invia(amb, m, riga(m.svc, window={"start": "08:07", "end": "12:00", "mode": "inizio"})),  # 422
        invia(
            amb, m, riga(m.svc), first_name=NOME, phone=TELEFONO
        ),  # 422 campi non previsti (dati del paziente)
        invia(amb, m, riga(m.svc), priority=COGNOME),  # 422
        amb.client.post(url, headers={**m.h, **k}, json=corpo(paz, riga(m.svc))),  # 201
        amb.client.post(
            url, headers={**m.h, **k}, json=corpo(paz, riga(m.svc, requested_date="2030-06-04"))
        ),  # 409
        amb.client.post(url, headers=m.h, json=corpo(paz, riga(m.svc))),  # 428
        amb.client.patch(
            f"{url}/{rich['id']}", headers={**m.h, **se(9)}, json={"priority": "urgente"}
        ),  # 412
        amb.client.get(f"{url}/{uuid.uuid4()}", headers=m.h),  # 404
        invia(
            amb,
            m,
            riga(
                m.svc,
                requested_date="2030-03-31",
                window={"start": "02:00", "end": "04:00", "mode": "inizio"},
            ),
        ),  # 422 con le date
        amb.client.get(url, headers=m.h, params={"patient_id": str(paz)}),  # 200
        amb.client.post(f"{url}/{rich['id']}/duplicate-check", headers=m.h),  # 200
    ]
    assert [x.status_code for x in risposte] == [422, 422, 422, 201, 409, 428, 412, 404, 422, 200, 200]
    for x in (
        *risposte[:3],
        *risposte[4:9],
    ):  # gli errori non riportano i valori ricevuti ne dati del paziente
        for s in SENTINELLE:
            assert s.lower() not in x.text.lower(), (s, x.text)
    assert pianifica(amb, m, rich).status_code == 200
    for tabella in (
        "security_audit_event",
        "request_event",
        "operational_history_event",
        "security_alert",
        "request_command_receipt",
    ):
        tutto = json.dumps(amb.righe(az, f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
        for s in (*SENTINELLE, "Fittizi"):
            assert s.lower() not in tutto.lower(), (tabella, s)
    with psycopg.connect(amb.owner) as c:
        for tabella in ("tec_outbox", "tec_job"):
            tutto = " ".join(str(x[0]) for x in c.execute(f"SELECT row_to_json(t)::text FROM {tabella} t"))  # noqa: S608
            for s in SENTINELLE:
                assert s.lower() not in tutto.lower(), (tabella, s)
    fuori = capfd.readouterr()
    server = "\n".join(x.getMessage() for x in caplog.records if not x.name.startswith(("httpx", "httpcore")))
    tracce = (server + fuori.out + fuori.err).lower()
    assert "api.richiesta" in tracce and "requests" in tracce  # controllo positivo: il log di accesso c'e
    for s in (*SENTINELLE, "fittizi", k["Idempotency-Key"]):
        assert s.lower() not in tracce, s
    # controllo positivo: i dati personali ci sono, nelle tabelle dei pazienti e nelle risposte autorizzate
    assert amb.righe(az, "SELECT first_name, last_name, phone FROM patient WHERE id = %s", paz) == [
        (NOME, COGNOME, TELEFONO)
    ]
    assert VIA in json.dumps(amb.righe(az, "SELECT street FROM patient_address"))
    assert {e[0] for e in amb.eventi(az, "richieste.") if e[1] == "consentito"} >= {
        "richieste.crea",
        "richieste.modifica",
    }


# --- Revisione indipendente (DEC-26): tetti, replica, storico, scadenza --------------------------------


def test_tetto_complessivo_di_occorrenze_e_posti_per_richiesta_422_a_secco_e_generazione_in_blocco(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    tutti = [1, 2, 3, 4, 5, 6, 7]

    def serie(n: int, **extra: Any) -> dict[str, Any]:
        return riga(
            m.svc,
            requested_date=None,
            recurrence={"weekdays": tutti, "start_date": "2030-06-03", "occurrence_count": n},
            **extra,
        )

    def codice(r: Any) -> str:
        return str(r.json()["field_errors"][0]["code"])

    # occorrenze: 200 + 201 sarebbero 401 > 400 (la singola serie ne ammette al piu 200: due righe da 200 + 1)
    r = invia(amb, m, serie(200), serie(200), riga(m.svc))
    assert r.status_code == 422 and codice(r) == "richiesta_oltre_limite", r.text
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(0,)]  # a secco: nulla e scritto
    assert amb.righe(az, "SELECT count(*) FROM request_command_receipt") == [(0,)]
    # controllo positivo: esattamente 400 occorrenze, col catalogo a 3 posti = 1200 posti, passa e si genera
    ok = invia(amb, m, serie(200), serie(200))
    assert ok.status_code == 201, ok.text
    assert pianifica(amb, m, ok.json()).status_code == 200
    assert amb.righe(az, "SELECT count(*) FROM occurrence") == [(400,)]
    assert amb.righe(az, "SELECT count(*) FROM occurrence_role_slot") == [(1200,)]
    # posti: 200 occorrenze x (3 del catalogo + 8 extra) = 2200 > 2000 -> 422; con 7 extra = 2000 esatto -> 201
    extra8 = [{"qualification_id": str(m.med), "count": 8}]
    r = invia(amb, m, serie(200, extra_roles=extra8))
    assert r.status_code == 422 and codice(r) == "richiesta_oltre_limite", r.text
    extra7 = [{"qualification_id": str(m.med), "count": 7}]
    r7 = invia(amb, m, serie(200, extra_roles=extra7))
    assert r7.status_code == 201, r7.text
    assert pianifica(amb, m, r7.json()).status_code == 200
    assert amb.righe(
        az,
        "SELECT count(*) FROM occurrence_role_slot s JOIN occurrence o ON o.id = s.occurrence_id WHERE o.request_id = %s",
        r7.json()["id"],
    ) == [(2000,)]
    assert amb.righe(az, "SELECT max(slot_no) FROM occurrence_role_slot") == [(10,)]


def test_duplicate_check_troncato_se_la_lettura_delle_righe_altrui_raggiunge_il_tetto(
    amb: Amb, az: Azienda, monkeypatch: pytest.MonkeyPatch
) -> None:
    m = mondo(amb, az)
    giorni = ["2030-06-03", "2030-06-04", "2030-06-05"]
    altre = [richiesta(amb, m, riga(m.svc, requested_date=g)) for g in giorni]
    mia = richiesta(amb, m, riga(m.svc, requested_date=giorni[0]))
    url = amb.s(az, az.s1, "requests", mia["id"], "duplicate-check")
    r = amb.client.post(url, headers=m.h)
    assert r.json() == {
        "duplicates": [{"request_id": altre[0]["id"], "line_no": 1, "date": giorni[0]}],
        "truncated": False,
    }  # sotto il tetto: esito completo
    monkeypatch.setattr(richieste, "LIMITE_ALTRE_RIGHE", 3)  # tre righe altrui lette = tetto raggiunto
    assert amb.client.post(url, headers=m.h).json()["truncated"] is True
    monkeypatch.setattr(richieste, "LIMITE_ALTRE_RIGHE", 4)  # una in piu del necessario: di nuovo completo
    assert amb.client.post(url, headers=m.h).json()["truncated"] is False


def test_replica_idempotente_dopo_revoca_di_per_022_e_con_paziente_non_piu_visibile(
    amb: Amb, az: Azienda
) -> None:
    m = mondo(amb, az)
    url = amb.s(az, az.s1, "requests")
    a, ha = amb.utente(az, A, [az.s1])
    amb.sede(ha, az.s1)
    k = chiave()
    corpo_r = corpo(m.paz, riga(m.svc))
    r1 = amb.client.post(url, headers={**ha, **k}, json=corpo_r)
    assert r1.status_code == 201
    r2 = amb.client.post(url, headers={**ha, **k}, json=corpo_r)  # controllo positivo: la replica e ammessa
    assert r2.status_code == 201 and r2.headers["Idempotent-Replayed"] == "true"
    # il paziente non e piu visibile nella sede: la replica risponde come una creazione nuova (404 uniforme)
    with psycopg.connect(amb.owner) as c:
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        c.execute(
            "UPDATE patient_site_access SET revoked_at = clock_timestamp(), revoked_by = %s WHERE patient_id = %s",
            (m.d, m.paz),
        )
    nuova = amb.client.post(url, headers={**ha, **chiave()}, json=corpo_r)
    replica = amb.client.post(url, headers={**ha, **k}, json=corpo_r)
    assert (nuova.status_code, nuova.json()["code"]) == (404, "risorsa_non_disponibile")

    def senza_id(r: Any) -> dict[str, Any]:
        return {k: v for k, v in r.json().items() if k != "correlation_id"}

    assert (replica.status_code, senza_id(replica)) == (nuova.status_code, senza_id(nuova))
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(1,)]
    # PER-022 revocata (deny) a chi aveva creato: la replica e 403, non la richiesta di prima
    amb.nega(az, a, m.d, PERMESSO_RICHIESTE, az.s1)
    r3 = amb.client.post(url, headers={**ha, **k}, json=corpo_r)
    assert r3.status_code == 403, r3.text
    assert amb.righe(az, "SELECT count(*) FROM service_request") == [(1,)]


def test_scadenza_non_successiva_alla_ricezione_e_422_non_409(amb: Amb, az: Azienda) -> None:
    """Se l'orologio dell'applicazione e indietro rispetto a quello del database, il CHECK `deadline > intake_at`
    scatta al posto del controllo applicativo: resta un rifiuto del corpo (422), mai `stato_cambiato`."""
    m = mondo(amb, az)
    url = amb.s(az, az.s1, "requests")
    prima = richiesta(amb, m, riga(m.svc))
    amb.banco.orologio.ora = datetime(2020, 1, 1, tzinfo=UTC)  # indietro rispetto al database (adesso reale)
    _, h2 = direzione(
        amb, az, az.s1
    )  # le sessioni del 2030 non valgono con l'orologio al 2020: nuovo accesso
    scadenza = "2021-01-01T00:00:00Z"  # nel futuro per il server, nel passato per il database
    r = amb.client.post(url, headers={**h2, **chiave()}, json=corpo(m.paz, riga(m.svc), deadline=scadenza))
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "scadenza_non_valida", r.text
    r = amb.client.patch(f"{url}/{prima['id']}", headers={**h2, **se(1)}, json={"deadline": scadenza})
    assert r.status_code == 422 and r.json()["field_errors"][0]["code"] == "scadenza_non_valida", r.text
    assert amb.righe(az, "SELECT count(*) FROM service_request WHERE deadline IS NOT NULL") == [(0,)]
    # controllo positivo: una scadenza dopo la ricezione del database passa
    ok = amb.client.patch(
        f"{url}/{prima['id']}", headers={**h2, **se(1)}, json={"deadline": "2040-01-01T00:00:00Z"}
    )
    assert ok.status_code == 200


def test_storico_degli_eventi_di_richiesta_solo_con_per_022_sulla_sede(amb: Amb, az: Azienda) -> None:
    m = mondo(amb, az)
    rich = richiesta(amb, m, riga(m.svc))
    adesso = datetime.now(UTC)
    periodo = {
        "from": (adesso - timedelta(hours=1)).isoformat(),
        "to": (adesso + timedelta(hours=1)).isoformat(),
    }
    url = f"/api/v1/tenants/{az.id}/operational-history"

    def tipi(h: dict[str, str]) -> list[str]:
        r = amb.client.get(url, headers=h, params=periodo)
        assert r.status_code == 200, r.text
        return [e["aggregate_type"] for e in r.json()["items"]]

    # chi ha PER-028 e PER-022 vede l'evento della richiesta
    assert tipi(m.h) == ["richiesta"]
    # PER-022 negata su quella sede: l'evento sparisce, la consultazione dello storico resta consentita (200)
    a, ha = amb.utente(az, A, [az.s1])
    assert tipi(ha) == ["richiesta"]  # controllo positivo dell'Amministrativo
    amb.nega(az, a, m.d, PERMESSO_RICHIESTE, az.s1)
    assert tipi(ha) == []
    r = amb.client.get(url, headers=ha, params={**periodo, "aggregate_type": "richiesta"})
    assert r.status_code == 200 and r.json()["items"] == []
    assert rich["id"] not in json.dumps(r.json())
