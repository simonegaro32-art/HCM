"""Migrazione 0064: posizione simulata, rientro in ritardo e correzioni del domicilio (W-OPS-009, W-OPS-010, W-SEC-010, W-VEH-009,
W-OPS-012; DEC-165…167; DoR M08 §9). Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import importlib
import uuid
from datetime import timedelta
from typing import Any, get_args

import psycopg
import pytest

from hcm_backend import correzioni_domicilio, mezzi_in_giro, migrate, segnalazioni
from tests.account_ambiente import azienda_nuova
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import PARTENZA, Caso, schema  # noqa: F401
from tests.test_migrazione_0063 import RIFIUTO, avvisi, dispositivo, scrivi
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
M = importlib.import_module("hcm_backend.migrations.versions.0064_mappa_domicili")


def giro(dsn: str, k: Caso) -> tuple[uuid.UUID, uuid.UUID]:
    with come(dsn, k.m.az.id) as c:
        r = uno(c, "SELECT id, vehicle_id FROM route_block LIMIT 1")
        return r[0], r[1]


def posiziona(dsn: str, k: Caso, **x: Any) -> int:
    base = {
        "tenant_id": k.m.az.id, "site_id": k.m.az.s1, "vehicle_id": giro(dsn, k)[1], "observed_at": PARTENZA, "received_at": PARTENZA,
        "coordinates": "(12.5,41.9)", "source": "simulata", **x,
    }  # fmt: skip
    return scrivi(
        dsn, k, f"INSERT INTO vehicle_position_current ({', '.join(base)}) VALUES ({', '.join(['%s'] * len(base))})", *base.values()
    )  # fmt: skip


def proponi(dsn: str, k: Caso, d: uuid.UUID, **x: Any) -> uuid.UUID:
    i = uuid.uuid4()
    with come(dsn, k.m.az.id) as c:
        paziente = uno(c, "SELECT patient_id FROM service_request LIMIT 1")[0]
    base = {
        "id": i, "tenant_id": k.m.az.id, "site_id": k.m.az.s1, "visit_id": k.v.visita, "patient_id": paziente, "operator_id": k.m.ops[0],
        "device_id": d, "client_event_id": uuid.uuid4(), "coordinates": "(12.5,41.9)", "coordinates_origin": "segno",
        "proposed_at": PARTENZA, "received_at": PARTENZA + timedelta(minutes=5), **x,
    }  # fmt: skip
    scrivi(
        dsn, k, f"INSERT INTO address_correction_proposal ({', '.join(base)}) VALUES ({', '.join(['%s'] * len(base))})", *base.values()
    )  # fmt: skip
    return i


def test_elenchi_congelati() -> None:
    assert M.NOTA_MASSIMA == segnalazioni.NOTA_MASSIMA
    sql = "\n".join(M.CONTROLLI)
    assert set(get_args(correzioni_domicilio.StatoProposta)) == {
        "in_attesa",
        "approvata",
        "rifiutata",
        "sostituita",
    }
    assert "in_attesa" in sql and mezzi_in_giro.SORGENTE == "simulata"


def test_posizione_solo_simulata_una_riga_e_mai_indietro(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    # una sorgente vera non si accende senza una migrazione nuova
    for x in (
        {"source": "tracker"}, {"source": "gps"}, {"coordinates": "(181,0)"}, {"coordinates": "(0,91)"}, {"received_at": PARTENZA - timedelta(seconds=1)},
        {"vehicle_id": uuid.uuid4()}, {"site_id": k.m.az.s2},
    ):  # fmt: skip
        with pytest.raises(RIFIUTO):
            posiziona(app_dsn, k, **x)
    posiziona(app_dsn, k)
    with pytest.raises(psycopg.errors.UniqueViolation):
        posiziona(app_dsn, k)
    aggiorna = (
        "UPDATE vehicle_position_current SET observed_at = %s, received_at = %s, coordinates = '(12.6,41.9)'"
    )
    with pytest.raises(RIFIUTO):
        scrivi(app_dsn, k, aggiorna, PARTENZA - timedelta(minutes=1), PARTENZA)
    for sql in (
        "UPDATE vehicle_position_current SET source = 'simulata'",
        "TRUNCATE vehicle_position_current",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            scrivi(app_dsn, k, sql)
    dopo = PARTENZA + timedelta(minutes=1)
    assert scrivi(app_dsn, k, aggiorna, dopo, dopo) == 1
    # l'avviso segue `stale_since`, e se ne va anche con la riga
    scrivi(app_dsn, k, "UPDATE vehicle_position_current SET stale_since = now()")
    assert avvisi(app_dsn, k) == [("mezzo", "mezzo_senza_segnale", "aperto")]
    altra = azienda_nuova(schema)
    with come(app_dsn, altra.id) as c:
        assert uno(c, "SELECT count(*) FROM vehicle_position_current") == (0,)
        assert c.execute("DELETE FROM vehicle_position_current").rowcount == 0
    assert scrivi(app_dsn, k, "DELETE FROM vehicle_position_current") == 1
    assert avvisi(app_dsn, k) == [("mezzo", "mezzo_senza_segnale", "risolto")]


def test_rientro_in_ritardo_un_avviso_che_segue_la_gravita(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    b, mezzo = giro(app_dsn, k)
    crea = (
        "INSERT INTO vehicle_late_return (tenant_id, site_id, vehicle_id, route_block_id, planned_return, expected_return, reported_return, next_departure, state) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'aperto')"
    )
    rientro, tardi = PARTENZA + timedelta(hours=2), PARTENZA + timedelta(hours=3)
    base = (k.m.az.id, k.m.az.s1, mezzo, b, rientro)
    with pytest.raises(RIFIUTO):
        scrivi(app_dsn, k, crea, *base, rientro, rientro, None)
    scrivi(app_dsn, k, crea, *base, tardi, tardi, None)

    def stato() -> Any:
        with come(app_dsn, k.m.az.id) as c:
            return c.execute(
                "SELECT severity, state, occurrences FROM notification WHERE code = 'rientro_in_ritardo'"
            ).fetchall()

    assert stato() == [("importante", "aperto", 1)]
    cambia = "UPDATE vehicle_late_return SET next_departure = %s"
    scrivi(
        app_dsn, k, "UPDATE vehicle_late_return SET expected_return = expected_return + interval '5 minutes'"
    )
    assert stato() == [("importante", "aperto", 1)]  # qualche minuto in piu non e una novita
    scrivi(app_dsn, k, cambia, tardi)
    assert stato() == [("urgente", "aperto", 2)]
    scrivi(app_dsn, k, cambia, None)
    assert stato() == [("importante", "aperto", 2)]
    scrivi(app_dsn, k, "UPDATE vehicle_late_return SET state = 'chiuso'")
    assert stato() == [("importante", "risolto", 2)]
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        scrivi(app_dsn, k, "DELETE FROM vehicle_late_return")


def test_proposta_forma_una_viva_e_decisione_definitiva(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    d = dispositivo(schema, k)
    niente = {"coordinates": None, "coordinates_origin": None}
    via = {"street": "Via Nuova", "civic": "1", "city": "Citta"}
    for x in (
        niente, {"street": "Via"}, {**niente, "street": "Via"}, {"coordinates_origin": None}, {"coordinates_origin": "gps"},
        {"postal_code": "00100"}, {"note": " x"}, {"note": "x" * 301}, {"coordinates": "(200,0)"}, {"visit_id": uuid.uuid4()},
        {"received_at": PARTENZA - timedelta(seconds=1)}, {"site_id": k.m.az.s2},
    ):  # fmt: skip
        with pytest.raises(RIFIUTO):
            proponi(app_dsn, k, d, **x)
    a = proponi(app_dsn, k, d, **niente, **via)
    with pytest.raises(psycopg.errors.UniqueViolation):
        proponi(app_dsn, k, d)
    stato = "UPDATE address_correction_proposal SET state = %s, resolved_at = now(), resolved_by = %s WHERE id = %s"
    for esito, chi in (("approvata", None), ("sostituita", k.m.ua)):
        with pytest.raises(RIFIUTO):
            scrivi(app_dsn, k, stato, esito, chi, a)
    for sql in (
        "UPDATE address_correction_proposal SET street = 'Altra'",
        "DELETE FROM address_correction_proposal",
    ):
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            scrivi(app_dsn, k, sql)
    assert avvisi(app_dsn, k) == [("domicilio", "domicilio_da_controllare", "aperto")]
    scrivi(app_dsn, k, stato, "sostituita", None, a)
    b = proponi(app_dsn, k, d)
    scrivi(app_dsn, k, stato, "rifiutata", k.m.ua, b)
    assert [x[2] for x in avvisi(app_dsn, k)] == ["risolto", "risolto"]
    mio = avvisi(app_dsn, k, "operator_id IS NOT NULL AND category = 'domicilio'")
    assert mio == [("domicilio", "domicilio_non_corretto", "aperto")]
    with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        scrivi(app_dsn, k, stato, "approvata", k.m.ua, b)


def test_downgrade_rifiutato_con_proposte_e_andata_e_ritorno(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    k = Caso(schema, app_dsn)
    posiziona(app_dsn, k)
    scrivi(app_dsn, k, "UPDATE vehicle_position_current SET stale_since = now()")
    migrate.run(schema, "downgrade", "0063")
    assert versione(schema) == "0063" and avvisi(schema, k) == []
    migrate.run(schema, "upgrade", "head")
    proponi(app_dsn, k, dispositivo(schema, k))
    with pytest.raises(Exception, match="downgrade 0064 rifiutato"):
        migrate.run(schema, "downgrade", "0063")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
