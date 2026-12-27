"""Migrazione 0063: centro avvisi e segnalazioni dal telefono (W-LIF-006, W-APP-007, W-STA-012; DEC-161…163; DoR M08 §8). Il
database da solo crea e chiude gli avvisi; l'applicazione non puo ne crearli ne chiudere un problema aperto. Ruolo applicativo,
dati SINTETICI."""

# ruff: noqa: E501, F811, S608 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import importlib
import uuid
from datetime import timedelta
from typing import Any, get_args

import psycopg
import pytest

from hcm_backend import assenze, migrate, notifiche, segnalazioni
from tests.account_ambiente import azienda_nuova
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import PARTENZA, Caso, schema  # noqa: F401
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
RIFIUTO = (psycopg.errors.CheckViolation, psycopg.errors.RaiseException, psycopg.errors.ForeignKeyViolation)


def scrivi(dsn: str, k: Caso, sql: str, *p: Any) -> int:
    with come(dsn, k.m.az.id) as c:
        fatte = c.execute(sql, p).rowcount
        c.commit()
        return fatte


def dispositivo(owner: str, k: Caso) -> uuid.UUID:
    d = uuid.uuid4()
    scrivi(
        owner, k,
        "INSERT INTO device (id, tenant_id, account_id, app_instance_id, platform, created_at, last_seen_at) "
        "VALUES (%s, %s, %s, %s, 'android', now(), now())",
        d, k.m.az.id, k.m.ua, uuid.uuid4(),
    )  # fmt: skip
    return d


def evento(dsn: str, k: Caso, d: uuid.UUID | None, **x: Any) -> None:
    base = {
        "tenant_id": k.m.az.id, "site_id": k.m.az.s1, "operator_id": k.m.ops[0], "type": "imprevisto", "service_date": PARTENZA.date(),
        "occurred_at": PARTENZA, "received_at": PARTENZA + timedelta(minutes=5), "source": "app", "recorded_by": k.m.ua,
        "structured_reason": "traffico", "client_event_id": uuid.uuid4(), "device_id": d, **x,
    }  # fmt: skip
    scrivi(
        dsn, k, f"INSERT INTO operator_operational_event ({', '.join(base)}) VALUES ({', '.join(['%s'] * len(base))})", *base.values()
    )  # fmt: skip


def avvisi(dsn: str, k: Caso, dove: str = "operator_id IS NULL") -> list[Any]:
    with come(dsn, k.m.az.id) as c:
        return c.execute(
            f"SELECT category, code, state FROM notification WHERE {dove} ORDER BY first_at"
        ).fetchall()


def test_elenchi_congelati() -> None:
    m = importlib.import_module("hcm_backend.migrations.versions.0063_avvisi")
    # 0064 comincia da questi, 0066 da quelli di 0064: gli elenchi di adesso sono in 0066
    n = importlib.import_module("hcm_backend.migrations.versions.0064_mappa_domicili")
    assert (m.CATEGORIE, m.CODICI) == (n.CATEGORIE_0063, n.CODICI_0063)
    u = importlib.import_module("hcm_backend.migrations.versions.0066_messaggi_urgenti")
    assert (n.CATEGORIE, n.CODICI) == (u.CATEGORIE_0064, u.CODICI_0064)
    assert u.CATEGORIE == get_args(notifiche.Categoria) and u.CODICI == get_args(notifiche.CodiceAvviso)
    assert set(m.A_MANO) == notifiche.A_MANO
    assert m.MOTIVI_IMPREVISTO == get_args(segnalazioni.MotivoImprevisto)
    assert m.MOTIVI_FINE == get_args(segnalazioni.MotivoFine)
    assert m.NOTA_MASSIMA == segnalazioni.NOTA_MASSIMA
    assert (
        (*m.MOTIVI_ASSENZA, segnalazioni.MOTIVO_ASSENZA) == assenze.MOTIVI == get_args(assenze.MotivoAssenza)
    )


def test_segnalazioni_forma_e_avviso(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    d = dispositivo(schema, k)
    for x in (
        {"structured_reason": "prestazione_prolungata"}, {"type": "fine_turno"}, {"source": "hub"}, {"received_at": None},
        {"received_at": PARTENZA - timedelta(seconds=1)}, {"device_id": None}, {"note": " x"}, {"note": "x" * 301}, {"note": ""},
        {"conflict": "nessun_turno"}, {"planned_end": PARTENZA}, {"type": "sforamento", "structured_reason": "altro", "source": "hub"},
        {"type": "fine_turno", "structured_reason": "altro", "related_visit_id": k.v.visita},
        {"related_visit_id": uuid.uuid4()},
    ):  # fmt: skip
        with pytest.raises(RIFIUTO):
            evento(app_dsn, k, d, **x)
    assert avvisi(app_dsn, k) == []
    evento(app_dsn, k, d, note="Strada chiusa", related_visit_id=k.v.visita)
    evento(app_dsn, k, d, type="fine_turno", structured_reason="motivo_personale")
    assert avvisi(app_dsn, k) == [
        ("segnalazione", "imprevisto_segnalato", "aperto"), ("segnalazione", "turno_finito_prima", "aperto"),
    ]  # fmt: skip


def test_l_applicazione_legge_e_risolve_solo_le_segnalazioni(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    evento(app_dsn, k, dispositivo(schema, k))
    scrivi(
        app_dsn, k,
        "INSERT INTO operational_conflict (tenant_id, site_id, visit_id, occurrence_id, vehicle_id, cause_code, source_kind, dedup_key) "
        "SELECT tenant_id, site_id, id, occurrence_id, NULL, 'fuori_turno', 'turno_manuale', 'c:prova' FROM visit WHERE id = %s",
        k.v.visita,
    )  # fmt: skip
    for sql in (
        "INSERT INTO notification (tenant_id, site_id, category, code, severity, dedup_key) SELECT tenant_id, site_id, category, code, severity, 'x' FROM notification",
        "DELETE FROM notification", "TRUNCATE notification", "UPDATE notification SET code = 'visita_tolta'",
        "UPDATE notification SET last_at = now()", "DELETE FROM notification_recipient",
        "SELECT notification_apri(NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL, NULL)",
        "SELECT notification_chiudi(NULL, NULL, NULL)",
    ):  # fmt: skip
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            scrivi(app_dsn, k, sql)
    chiudi = "UPDATE notification SET state = 'risolto', resolved_at = now(), resolved_by = %s WHERE operator_id IS {} NULL AND category {} 'segnalazione'"
    for sql, chi in (
        (chiudi.format("", "<>"), k.m.ua),
        (chiudi.format("NOT", "<>"), k.m.ua),
        (chiudi.format("", "="), None),
    ):
        with pytest.raises(RIFIUTO):
            scrivi(app_dsn, k, sql, chi)
    assert scrivi(app_dsn, k, chiudi.format("", "="), k.m.ua) == 1
    with pytest.raises(psycopg.Error):  # risolto e immutabile, anche per il proprietario
        scrivi(
            schema,
            k,
            "UPDATE notification SET state = 'aperto', resolved_at = NULL, resolved_by = NULL WHERE state = 'risolto'",
        )
    # il problema finisce: l'avviso si chiude da solo
    assert ("conflitto", "conflitto_aperto", "aperto") in avvisi(app_dsn, k)
    scrivi(app_dsn, k, "UPDATE operational_conflict SET state = 'risolto', resolution_code = 'rivalutazione'")
    assert ("conflitto", "conflitto_aperto", "risolto") in avvisi(app_dsn, k)


def test_solo_una_fine_turno_si_annulla_dopo_l_inizio(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    for motivo in ("altro", "fine_turno_anticipata"):
        scrivi(
            app_dsn, k,
            "INSERT INTO operator_unavailability (tenant_id, site_id, operator_id, period, reason_code, created_by) "
            "VALUES (%s, %s, %s, tstzrange(now() - interval '1 minute', now() + interval '1 hour', '[)'), %s, %s)",
            k.m.az.id, k.m.az.s1, k.m.ops[0], motivo, k.m.ua,
        )  # fmt: skip
    annulla = (
        "UPDATE operator_unavailability SET cancelled_at = now(), cancelled_by = %s WHERE reason_code = %s"
    )
    with pytest.raises(RIFIUTO):
        scrivi(app_dsn, k, annulla, k.m.ua, "altro")
    assert scrivi(app_dsn, k, annulla, k.m.ua, "fine_turno_anticipata") == 1


def test_la_lettura_non_torna_indietro(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    evento(app_dsn, k, dispositivo(schema, k))
    segna = (
        "INSERT INTO notification_recipient (tenant_id, notification_id, account_id, seen_through) "
        "SELECT tenant_id, id, %s, last_at FROM notification WHERE operator_id IS NULL"
    )
    scrivi(app_dsn, k, segna, k.m.ua)
    with pytest.raises(RIFIUTO):
        scrivi(
            app_dsn, k, "UPDATE notification_recipient SET seen_through = seen_through - interval '1 second'"
        )
    # un'altra azienda non vede e non scrive
    altra = azienda_nuova(schema)
    with come(app_dsn, altra.id) as c:
        assert uno(c, "SELECT count(*) FROM notification") == (0,)
        assert uno(c, "SELECT count(*) FROM notification_recipient") == (0,)
        assert c.execute("UPDATE notification_recipient SET seen_through = now()").rowcount == 0
    with come(schema, k.m.az.id) as c:
        [avviso] = c.execute("SELECT id FROM notification WHERE operator_id IS NULL").fetchone() or [None]
    for chi, errore in ((k.m.az.id, psycopg.errors.InsufficientPrivilege), (altra.id, RIFIUTO)):
        with come(app_dsn, altra.id) as c, pytest.raises(errore):
            c.execute(
                "INSERT INTO notification_recipient (tenant_id, notification_id, account_id, seen_through) VALUES (%s, %s, %s, now())",
                (chi, avviso, k.m.ua),
            )


def test_downgrade_rifiutato_con_segnalazioni_e_andata_e_ritorno(schema: str, app_dsn: str) -> None:
    _pulisci(schema)
    k = Caso(schema, app_dsn)
    scrivi(
        app_dsn, k,
        "INSERT INTO operational_conflict (tenant_id, site_id, visit_id, occurrence_id, cause_code, source_kind, dedup_key) "
        "SELECT tenant_id, site_id, id, occurrence_id, 'fuori_turno', 'turno_manuale', 'c:prova' FROM visit WHERE id = %s",
        k.v.visita,
    )  # fmt: skip
    prima = avvisi(schema, k)
    # solo avvisi: si puo tornare indietro, e risalendo cio che e ancora aperto rientra nel centro avvisi
    migrate.run(schema, "downgrade", "0062")
    assert versione(schema) == "0062"
    migrate.run(schema, "upgrade", "head")
    assert avvisi(schema, k) == prima == [("conflitto", "conflitto_aperto", "aperto")]
    evento(app_dsn, k, dispositivo(schema, k))
    with pytest.raises(Exception, match="downgrade 0063 rifiutato"):
        migrate.run(schema, "downgrade", "0062")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
