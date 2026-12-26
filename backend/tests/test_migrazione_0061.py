"""Migrazione 0061: effetti sul giro in corso (W-OPS-001/002/005, W-HUB-019/020; DEC-153…156; DoR M08 §6). Il database da solo tiene
ferme note e recuperi, l'origine degli scenari e l'isolamento. Ruolo applicativo, dati SINTETICI."""

# ruff: noqa: E501, F811 (SQL lungo nei test; fixture importate)
from __future__ import annotations

import uuid
from collections.abc import Callable
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.test_migrazione_0049 import _pulisci, uno, versione
from tests.test_migrazione_0059 import PARTENZA, Caso, schema  # noqa: F401
from tests.versione_testa import VERSIONE_TESTA
from tests.visite_ambiente import come

pytestmark = pytest.mark.db
RIFIUTO = (psycopg.errors.CheckViolation, psycopg.errors.RaiseException)
NOTA = (
    "INSERT INTO visit_note_revision (tenant_id, site_id, visit_id, note_kind, revision_no, body, author_account_id) "
    "VALUES (%s, %s, %s, %s, %s, %s, %s)"
)


def nota(app: str, k: Caso, tipo: str = "interna", n: int = 1, testo: str | None = "ciao", **x: Any) -> None:
    with come(app, k.m.az.id) as c:
        c.execute(NOTA, (x.get("t", k.m.az.id), x.get("sede", k.m.az.s1), k.v.visita, tipo, n, testo, k.m.ua))
        c.commit()


def recupero(app: str, k: Caso, chiave: str | None = None, **x: Any) -> uuid.UUID:
    """Una copia dell'occorrenza della visita, come recupero."""
    with come(app, k.m.az.id) as c:
        r = uno(
            c,
            "INSERT INTO occurrence (tenant_id, site_id, request_id, request_line_id, occurrence_key, intended_date, window_start, "
            "window_end, recovers_visit_id) SELECT o.tenant_id, o.site_id, o.request_id, o.request_line_id, "
            "COALESCE(%s, 'v1:' || o.intended_date), o.intended_date + %s, o.window_start, o.window_end, %s FROM occurrence o "
            "JOIN visit v ON v.occurrence_id = o.id WHERE v.id = %s RETURNING id",
            chiave, x.get("giorni", 0), x.get("visita", k.v.visita), k.v.visita,
        )  # fmt: skip
        c.commit()
    return uuid.UUID(str(r[0]))


def previsione(app: str, k: Caso, **x: Any) -> None:
    with come(app, k.m.az.id) as c:
        c.execute(
            "INSERT INTO visit_eta (tenant_id, site_id, visit_id, schedule_revision_id, expected_start, expected_end, state, "
            "intermediate_return) SELECT tenant_id, site_id, id, current_schedule_revision_id, %s, %s, 'assorbito', %s FROM visit WHERE id = %s",
            (PARTENZA, x.get("fine", PARTENZA), x.get("rientro", False), k.v.visita),
        )
        c.commit()


def test_le_note_si_aggiungono_una_alla_volta_e_non_si_riscrivono(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    nota(app_dsn, k)
    nota(app_dsn, k, "istruzioni", 1, None)
    nota(app_dsn, k, n=2, testo=None)
    for x in ({"n": 2}, {"n": 4}, {"n": 3, "testo": ""}, {"n": 3, "testo": " a"}, {"n": 3, "testo": "a" * 501}, {"n": 3, "tipo": "altro"}):  # fmt: skip
        with pytest.raises(RIFIUTO):
            nota(app_dsn, k, **x)
    with pytest.raises(RIFIUTO):  # altra sede: li la visita non c'e
        nota(app_dsn, k, n=3, sede=k.m.az.s2)
    for sql in ("UPDATE visit_note_revision SET body = 'x'", "DELETE FROM visit_note_revision", "TRUNCATE visit_note_revision"):  # fmt: skip
        with come(app_dsn, k.m.az.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
        with come(schema, k.m.az.id) as c, pytest.raises(psycopg.Error):
            c.execute(sql)
    # conclusa: le istruzioni si fermano, la nota interna no
    k.evento("non_eseguita", 5, motivo="altro")
    with pytest.raises(RIFIUTO):
        nota(app_dsn, k, "istruzioni", 2)
    nota(app_dsn, k, n=3)


def test_isolamento_delle_note(schema: str, app_dsn: str) -> None:
    k, altra = Caso(schema, app_dsn), Caso(schema, app_dsn)
    nota(app_dsn, k)
    for tenant in (altra.m.az.id, None):
        with come(app_dsn, tenant) as c:
            assert uno(c, "SELECT count(*) FROM visit_note_revision") == (0,)
    with come(app_dsn, altra.m.az.id) as c, pytest.raises((*RIFIUTO, psycopg.errors.InsufficientPrivilege)):
        c.execute(NOTA, (k.m.az.id, k.m.az.s1, k.v.visita, "interna", 2, "x", k.m.ua))


def test_si_recupera_solo_una_non_eseguita_una_volta_e_nello_stesso_giorno(schema: str, app_dsn: str) -> None:
    k = Caso(schema, app_dsn)
    with pytest.raises(RIFIUTO):  # non ancora
        recupero(app_dsn, k)
    k.evento("non_eseguita", 5, motivo="paziente_assente")
    for x in ({"chiave": "s:2030-06-03"}, {"chiave": "v:2030-06-03"}, {"giorni": 1}, {"visita": None}):
        with pytest.raises(RIFIUTO):
            recupero(app_dsn, k, **x)
    recupero(app_dsn, k)
    with pytest.raises(psycopg.errors.UniqueViolation):  # uno vivo per visita
        recupero(app_dsn, k, "v2:2030-06-03")
    with come(schema, k.m.az.id) as c, pytest.raises(psycopg.Error):
        c.execute("UPDATE occurrence SET recovers_visit_id = NULL WHERE recovers_visit_id IS NOT NULL")


def test_orari_previsti_calcolati(schema: str, app_dsn: str) -> None:
    from datetime import timedelta

    k = Caso(schema, app_dsn)
    with pytest.raises(RIFIUTO):
        previsione(app_dsn, k, fine=PARTENZA - timedelta(minutes=1))
    previsione(app_dsn, k)  # senza segnalazione dell'ufficio, anche lunga zero


def _nota(owner: str, app: str) -> None:
    nota(app, Caso(owner, app))


def _previsto(owner: str, app: str) -> None:
    previsione(app, Caso(owner, app))


def _recupero(owner: str, app: str) -> None:
    k = Caso(owner, app)
    k.evento("non_eseguita", 5, motivo="altro")
    recupero(app, k)


def _in_corsa(owner: str, app: str) -> None:
    k = Caso(owner, app)
    with come(owner, k.m.az.id) as c:
        c.execute("ALTER TABLE route_block DISABLE TRIGGER USER")
        c.execute("UPDATE route_block SET rewritten_en_route = true")
        c.execute("ALTER TABLE route_block ENABLE TRIGGER USER")
        c.commit()


@pytest.mark.parametrize("dato", [_nota, _previsto, _recupero, _in_corsa])
def test_downgrade_rifiutato_anche_con_un_solo_tipo_di_dato(
    owner_dsn: str, app_dsn: str, schema: str, dato: Callable[[str, str], None]
) -> None:
    dato(schema, app_dsn)
    with pytest.raises(Exception, match="downgrade 0061 rifiutato"):
        migrate.run(owner_dsn, "downgrade", "0060")
    assert versione(owner_dsn) == VERSIONE_TESTA


def test_downgrade_riesce_senza_dati_nuovi(owner_dsn: str, app_dsn: str, schema: str) -> None:
    _pulisci(owner_dsn)
    Caso(schema, app_dsn)
    migrate.run(owner_dsn, "downgrade", "0060")
    with psycopg.connect(owner_dsn) as c:
        assert uno(c, "SELECT to_regclass('visit_note_revision'), to_regclass('occurrence_recupero_vivo_key')") == (None, None)  # fmt: skip
        assert uno(c, "SELECT count(*) FROM pg_proc WHERE proname IN ('visit_note_revision_controllo', 'occurrence_recupero')") == (0,)  # fmt: skip
        assert uno(c, "SELECT count(*) FROM information_schema.columns WHERE column_name IN ('recovers_visit_id', 'intermediate_return', 'rewritten_en_route')") == (0,)  # fmt: skip
        assert uno(c, "SELECT pg_get_constraintdef(oid) LIKE '%%recupero_chiesto%%' FROM pg_constraint WHERE conname = 'request_event_action_check'") == (False,)  # fmt: skip
    _pulisci(owner_dsn)
    migrate.run(owner_dsn, "upgrade", "head")
