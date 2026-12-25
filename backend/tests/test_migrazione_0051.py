"""Migrazione 0051: annullamenti, modifiche di ricorrenze, trasferimenti e origine `visita` (DEC-106…109; DoR M06 §10).
Regole fatte rispettare dal database, con il ruolo applicativo. Dati SINTETICI."""

# ruff: noqa: E501, S608 (SQL lungo nei test; nomi fissi)
from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.pazienti_ambiente import svuota_pazienti_di_prova
from tests.test_migrazione_0049 import _pulisci, uno, versione, visita_ok
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import Mondo, come

pytestmark = pytest.mark.db
CHECK = psycopg.errors.CheckViolation
TABELLE = ("occurrence_cancellation", "occurrence_change", "recurrence_termination", "request_transfer")


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    _pulisci(schema)


@pytest.fixture
def m(schema: str, app_dsn: str) -> Mondo:
    return Mondo(schema, app_dsn)


def annulla(
    c: psycopg.Connection[Any], m: Mondo, occ: Any, visita: Any = None, ampiezza: str = "singola", motivo: str = "altro", sede: Any = None
) -> None:  # fmt: skip
    c.execute(
        "INSERT INTO occurrence_cancellation (tenant_id, site_id, occurrence_id, visit_id, scope, reason_code, cancelled_by) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (m.az.id, sede or m.az.s1, occ, visita, ampiezza, motivo, m.ua),
    )


def libera(c: psycopg.Connection[Any], m: Mondo, v: Any) -> None:
    for t in ("operator_commitment", "vehicle_commitment"):
        c.execute(
            f"UPDATE {t} SET active = false, deactivated_by = %s WHERE route_block_id = %s", (m.ua, v.blocco)
        )


def cambia(c: psycopg.Connection[Any], m: Mondo, occ: Any, da: str, a: str) -> None:
    c.execute(
        "INSERT INTO occurrence_change (tenant_id, site_id, occurrence_id, previous_date, previous_window_start, previous_window_end, "
        "new_date, new_window_start, new_window_end, changed_by) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (m.az.id, m.az.s1, occ, da, f"{da}T06:00Z", f"{da}T10:00Z", a, f"{a}T06:00Z", f"{a}T10:00Z", m.ua),
    )


def trasferisci(c: psycopg.Connection[Any], m: Mondo, rid: Any, da: Any = None, a: Any = None) -> uuid.UUID:
    r = uno(
        c,
        "INSERT INTO request_transfer (tenant_id, request_id, from_site_id, to_site_id, reason_code, transferred_by) "
        "VALUES (%s, %s, %s, %s, 'altro', %s) RETURNING id",
        m.az.id, rid, da or m.az.s1, a or m.az.s2, m.ua,
    )  # fmt: skip
    return uuid.UUID(str(r[0]))


def stati(c: psycopg.Connection[Any], occ: Any, rid: Any) -> tuple[str, str]:
    o = uno(c, "SELECT planning_state FROM occurrence WHERE id = %s", occ)[0]
    return str(o), str(uno(c, "SELECT state FROM service_request WHERE id = %s", rid)[0])


def test_annullamento_di_una_visita_libera_o_non_si_salva(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c:
        annulla(c, m, v.occorrenza, v.visita)
        with pytest.raises(CHECK, match="restano occupate"):
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")
    with come(app_dsn, m.az.id) as c:
        annulla(c, m, v.occorrenza, v.visita)
        libera(c, m, v)
        c.commit()
    with come(app_dsn, m.az.id) as c:
        assert stati(c, v.occorrenza, v.richiesta) == ("annullata", "annullata")
        assert uno(c, "SELECT lifecycle_state FROM visit WHERE id = %s", v.visita) == ("annullata",)
        with pytest.raises(psycopg.Error):  # una sola volta
            annulla(c, m, v.occorrenza, v.visita)


def test_il_ruolo_applicativo_non_cambia_stato_da_solo(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    for sql, i in (
        ("UPDATE visit SET lifecycle_state = 'annullata' WHERE id = %s", v.visita),
        ("UPDATE occurrence SET planning_state = 'annullata' WHERE id = %s", v.occorrenza),
        ("UPDATE occurrence SET intended_date = '2031-07-01' WHERE id = %s", v.occorrenza),
        ("UPDATE service_request SET site_id = tenant_id WHERE id = %s", v.richiesta),
        ("UPDATE service_request SET state = 'annullata' WHERE id = %s", v.richiesta),
    ):
        with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.Error):
            c.execute(sql, (i,))
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")


def test_annullamenti_incoerenti_rifiutati(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    occ, _, _ = m.occorrenza("2031-06-04")
    for args in (
        {"occ": v.occorrenza},  # confermata senza citare la visita
        {"occ": occ, "visita": v.visita},  # la visita e di un'altra occorrenza
        {"occ": occ, "sede": m.az.s2},
        {"occ": occ, "motivo": "ricorrenza_modificata"},
        {"occ": occ, "ampiezza": "modifica"},
        {"occ": occ, "motivo": "boh"},
    ):
        with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.Error):
            annulla(c, m, **args)
            c.execute("SET CONSTRAINTS ALL IMMEDIATE")


def test_nuova_data_solo_in_attesa_e_dai_valori_correnti(app_dsn: str, m: Mondo) -> None:
    occ, _, _ = m.occorrenza("2031-06-04")
    with come(app_dsn, m.az.id) as c:
        cambia(c, m, occ, "2031-06-04", "2031-06-06")
        assert str(uno(c, "SELECT intended_date FROM occurrence WHERE id = %s", occ)[0]) == "2031-06-06"
        with pytest.raises(CHECK, match="valori di prima"):
            cambia(c, m, occ, "2031-06-04", "2031-06-07")
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c, pytest.raises(CHECK):
        cambia(c, m, v.occorrenza, "2031-06-03", "2031-06-06")


def test_trasferimento_una_volta_e_nessuna_visita_prima_della_presa(app_dsn: str, m: Mondo) -> None:
    occ, rid, slots = m.occorrenza("2031-06-04")
    with come(app_dsn, m.az.id) as c:
        t = trasferisci(c, m, rid)
        assert uno(c, "SELECT site_id FROM service_request WHERE id = %s", rid) == (m.az.s2,)
        assert uno(c, "SELECT site_id FROM occurrence WHERE id = %s", occ) == (m.az.s2,)
        c.commit()
    with come(app_dsn, m.az.id) as c, pytest.raises(psycopg.Error):
        trasferisci(c, m, rid, m.az.s2, m.az.s1)  # gia uno aperto
    with pytest.raises(psycopg.Error):
        m.conferma(occ, slots, rid)
    with come(app_dsn, m.az.id) as c:
        for sql in (
            "UPDATE request_transfer SET state = 'presa_in_carico' WHERE id = %s",  # senza autore
            "UPDATE request_transfer SET to_site_id = from_site_id WHERE id = %s",
            "DELETE FROM request_transfer WHERE id = %s",
        ):
            with pytest.raises(psycopg.Error), c.transaction():
                c.execute(sql, (t,))
    with come(app_dsn, m.az.id) as c:
        prendi = "UPDATE request_transfer SET state = 'presa_in_carico', claimed_by = %s WHERE id = %s"
        c.execute(prendi, (m.ua, t))
        with pytest.raises(CHECK, match="una volta"):
            c.execute(prendi, (m.ua, t))


def test_trasferimento_rifiutato_con_una_visita_confermata(app_dsn: str, m: Mondo) -> None:
    v = visita_ok(m)
    with come(app_dsn, m.az.id) as c, pytest.raises(CHECK, match="senza visite confermate"):
        trasferisci(c, m, v.richiesta)


def test_rls_e_sola_aggiunta(schema: str, app_dsn: str, m: Mondo) -> None:
    occ, rid, _ = m.occorrenza("2031-06-04")
    with come(app_dsn, m.az.id) as c:
        trasferisci(c, m, rid)
        c.commit()
    occ2, _, _ = m.occorrenza("2031-06-05")
    with come(app_dsn, m.az.id) as c:
        annulla(c, m, occ2)
        c.commit()
    altro = Mondo(schema, app_dsn)
    with come(app_dsn, altro.az.id) as c:
        assert [uno(c, f"SELECT count(*) FROM {t}")[0] for t in TABELLE] == [0] * 4
        with pytest.raises(psycopg.Error):
            annulla(c, m, occ)
    with psycopg.connect(schema) as c:  # nemmeno il proprietario riscrive la cronologia
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(m.az.id),))
        for sql in ("UPDATE occurrence_cancellation SET reason_code = 'altro'", "DELETE FROM occurrence_cancellation", "TRUNCATE occurrence_cancellation"):  # fmt: skip
            with pytest.raises(psycopg.Error), c.transaction():
                c.execute(sql)
        forzate = uno(c, "SELECT count(*) FROM pg_class WHERE relname = ANY(%s) AND relrowsecurity AND relforcerowsecurity", list(TABELLE))  # fmt: skip
        assert forzate == (4,)


def test_downgrade_rifiuta_con_dati_e_su_giu_su(schema: str, app_dsn: str, m: Mondo) -> None:
    def impronta() -> list[Any]:
        with psycopg.connect(schema) as c:
            f = c.execute(
                "SELECT proname, md5(prosrc) FROM pg_proc WHERE pronamespace = 'public'::regnamespace ORDER BY 1, 2"
            ).fetchall()
            v = c.execute(
                "SELECT conrelid::regclass::text, conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE connamespace = 'public'::regnamespace ORDER BY 1, 2"
            ).fetchall()
        return [f, v]

    occ, _, _ = m.occorrenza("2031-06-04")
    with come(app_dsn, m.az.id) as c:
        annulla(c, m, occ)
        c.commit()
    with pytest.raises(Exception, match="downgrade 0051 rifiutato"):
        migrate.run(schema, "downgrade", "0050")
    assert versione(schema) == VERSIONE_TESTA
    _pulisci(schema)
    svuota_pazienti_di_prova(schema)
    migrate.run(schema, "downgrade", "0051")  # le migrazioni successive hanno la propria prova
    testa = impronta()
    migrate.run(schema, "downgrade", "0050")
    prima = impronta()
    migrate.run(schema, "upgrade", "0051")
    assert impronta() == testa
    migrate.run(schema, "downgrade", "0050")
    assert impronta() == prima
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
