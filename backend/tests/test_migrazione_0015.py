"""Migrazione 0015: immutabilita dello storico operativo e rettifica tracciata (W-HIS-001; DAT-019, DAT-003).

Ruoli reali: proprietario (migrator), applicativo (non proprietario, RLS) e manutenzione. Dati sintetici.
Il test di downgrade e risalita e l'ultimo del modulo: lascia il database alla testa.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any, get_args

import psycopg
import pytest

from hcm_backend import migrate, storico
from tests.account_ambiente import azienda_nuova, inserisci, svuota_rettifiche_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLA = "operational_history_event"
CID = "corr-0015-prova"
INS = (
    "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, event_type, "
    "before_after_minimal, reason_code, actor_account_id, correlation_id, corrects_event_id) "
    "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s, %s) RETURNING id"
)
MOTIVO = "errore_di_registrazione"
RETTIFICABILE = "visita.orari_effettivi"


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_rettifiche_di_prova(owner_dsn)  # il downgrade 0015 rifiuta le rettifiche (PER-064)
    migrate.run(owner_dsn, "downgrade", "base")


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None = None) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(dsn) as c:
        if tenant is not None:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield c


def evento(
    dsn: str,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    attore: uuid.UUID,
    *,
    tipo: str = "visita",
    aggregato: uuid.UUID | None = None,
    nome: str = RETTIFICABILE,
    contenuto: dict[str, Any] | None = None,
    motivo: str | None = None,
    corregge: uuid.UUID | None = None,
) -> uuid.UUID:
    with come(dsn, tenant) as c:
        r = c.execute(
            INS,
            (
                tenant,
                sede,
                tipo,
                aggregato or uuid.uuid4(),
                nome,
                json.dumps(contenuto or {}),
                motivo,
                attore,
                CID,
                corregge,
            ),
        ).fetchone()
    assert r is not None
    return r[0]  # type: ignore[no-any-return]


def rettifica(
    dsn: str, tenant: uuid.UUID, originale: uuid.UUID, attore: uuid.UUID, **campi: Any
) -> uuid.UUID:
    with come(dsn, tenant) as c:
        o = c.execute(
            f"SELECT site_id, aggregate_type, aggregate_id FROM {TABELLA} WHERE id = %s",  # noqa: S608
            (originale,),
        ).fetchone()
    assert o is not None
    parametri: dict[str, Any] = {
        "tipo": o[1],
        "aggregato": o[2],
        "nome": "rettifica",
        "motivo": MOTIVO,
        "corregge": originale,
    } | campi
    return evento(dsn, tenant, o[0], attore, **parametri)


def test_privilegi_effettivi_e_default_privileges_non_riaprono_nulla(schema: str) -> None:
    with come(schema) as c:

        def tab(ruolo: str, priv: str) -> bool:
            r = c.execute("SELECT has_table_privilege(%s, %s, %s)", (ruolo, TABELLA, priv)).fetchone()
            return bool(r and r[0])

        for priv in ("UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
            assert not tab("hcm_runtime", priv), priv
        assert tab("hcm_runtime", "SELECT")
        for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            assert not tab("hcm_maintenance", priv), priv
        for colonna in ("id", "occurred_at"):
            r = c.execute(
                "SELECT has_column_privilege('hcm_runtime', %s, %s, 'INSERT')", (TABELLA, colonna)
            ).fetchone()
            assert r == (False,), colonna
        r = c.execute(
            "SELECT has_column_privilege('hcm_runtime', %s, 'corrects_event_id', 'INSERT')", (TABELLA,)
        ).fetchone()
        assert r == (True,)
        # nessuna colonna e aggiornabile dal runtime
        aggiornabili = c.execute(
            "SELECT attname FROM pg_attribute WHERE attrelid = %s::regclass AND attnum > 0 "
            "AND has_column_privilege('hcm_runtime', %s::regclass, attnum, 'UPDATE')",
            (TABELLA, TABELLA),
        ).fetchall()
        assert aggiornabili == []
        triggers = {
            r[0]
            for r in c.execute(
                "SELECT tgname FROM pg_trigger WHERE tgrelid = %s::regclass AND NOT tgisinternal", (TABELLA,)
            )
        }
        assert {f"{TABELLA}_no_update", f"{TABELLA}_no_delete", f"{TABELLA}_no_truncate"} <= triggers


def test_immutabilita_per_il_runtime_e_per_il_proprietario(schema: str, app_dsn: str, maint_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    ev = evento(app_dsn, a.id, a.s1, ua)
    for sql in (
        f"UPDATE {TABELLA} SET event_type = 'visita.altro'",  # noqa: S608
        f"DELETE FROM {TABELLA}",  # noqa: S608
        f"TRUNCATE {TABELLA}",
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
        with come(maint_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
        with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql)  # proprietario: bloccato dai trigger
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute(f"TRUNCATE {TABELLA} CASCADE")
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute(f"UPDATE {TABELLA} SET occurred_at = now() WHERE id = %s", (ev,))  # noqa: S608
    with come(schema, a.id) as c:
        assert c.execute(f"SELECT count(*), min(event_type) FROM {TABELLA}").fetchone() == (  # noqa: S608
            1,
            RETTIFICABILE,
        )


@pytest.mark.parametrize(
    "contenuto",
    [
        {"before": {"k": 1}},  # numero
        {"after": {"k": True}},  # booleano
        {"before": {"k": None}},  # null annidato
        {"before": {"k": {"x": "y"}}},  # annidato
        {"before": {"k": ["x"]}},  # array
        {"before": "testo"},  # non un oggetto
        {"after": ["x"]},  # array al posto dell'oggetto
        {"after": None, "before": {"x": 1}},  # lato null: l'altro lato va comunque controllato
        {"after": {"x": 1}, "before": None},
        {"after": None, "before": {"x": ["1"]}},
        {"after": None, "before": {"x": None}},
        {"before": None, "after": {"x": {"y": "z"}}},
    ],
)
def test_forma_piatta_di_before_after(schema: str, app_dsn: str, contenuto: dict[str, Any]) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    validi: tuple[dict[str, Any], ...] = (
        {},
        {"before": {"k": "v"}, "after": None},
        {"after": {"k": "v", "j": "w"}},
        {"before": None, "after": None},
        {"before": None, "after": {"k": "v"}},
        {"before": {}, "after": {}},
    )
    for valido in validi:
        evento(app_dsn, a.id, a.s1, ua, contenuto=valido)  # positivi
    with pytest.raises(psycopg.errors.CheckViolation):
        evento(app_dsn, a.id, a.s1, ua, contenuto=contenuto)


def test_tipi_di_aggregato_del_codice_coincidono_con_il_check(schema: str) -> None:
    assert storico.TIPI_AGGREGATO == get_args(storico.TipoAggregato)
    with come(schema) as c:
        definizione = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conrelid = %s::regclass "
            "AND contype = 'c' AND pg_get_constraintdef(oid) LIKE '%%aggregate_type%%'",
            (TABELLA,),
        ).fetchone()
    assert definizione is not None
    assert all(f"'{tipo}'" in definizione[0] for tipo in storico.TIPI_AGGREGATO)
    assert definizione[0].count("::text") == len(storico.TIPI_AGGREGATO)


def test_rettifica_valida_e_vincoli_nel_database(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1, a.s2])
    originale = evento(app_dsn, a.id, a.s1, ua)
    nuova = rettifica(app_dsn, a.id, originale, ua, contenuto={"after": {"k": "v"}})  # positivo
    with come(app_dsn, a.id) as c:
        assert c.execute(
            f"SELECT corrects_event_id, event_type FROM {TABELLA} WHERE id = %s",  # noqa: S608
            (nuova,),
        ).fetchone() == (originale, "rettifica")

    altro = evento(app_dsn, a.id, a.s1, ua)
    # sede diversa dall'originale
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        evento(
            app_dsn,
            a.id,
            a.s2,
            ua,
            tipo="visita",
            aggregato=_aggregato(app_dsn, a.id, altro),
            nome="rettifica",
            motivo=MOTIVO,
            corregge=altro,
        )
    # aggregato diverso dall'originale
    with pytest.raises(psycopg.errors.ForeignKeyViolation):
        evento(app_dsn, a.id, a.s1, ua, nome="rettifica", motivo=MOTIVO, corregge=altro)
    # senza motivo; tipo di evento diverso da `rettifica`; `rettifica` senza originale
    with pytest.raises(psycopg.errors.CheckViolation):
        rettifica(app_dsn, a.id, altro, ua, motivo=None)
    with pytest.raises(psycopg.errors.CheckViolation):
        rettifica(app_dsn, a.id, altro, ua, nome="visita.spostata")
    with pytest.raises(psycopg.errors.CheckViolation):
        evento(app_dsn, a.id, a.s1, ua, nome="rettifica", motivo=MOTIVO)
    # una sola rettifica per evento; mai una rettifica di una rettifica
    with pytest.raises(psycopg.errors.UniqueViolation):
        rettifica(app_dsn, a.id, originale, ua)
    with pytest.raises(psycopg.errors.CheckViolation):
        rettifica(app_dsn, a.id, nuova, ua)
    # solo gli eventi di una visita si rettificano
    permessi = evento(app_dsn, a.id, a.s1, ua, tipo="account_permessi", nome="account.permessi_modificati")
    with pytest.raises(psycopg.errors.CheckViolation):
        rettifica(app_dsn, a.id, permessi, ua)


def _aggregato(dsn: str, tenant: uuid.UUID, evento_id: uuid.UUID) -> uuid.UUID:
    with come(dsn, tenant) as c:
        r = c.execute(f"SELECT aggregate_id FROM {TABELLA} WHERE id = %s", (evento_id,)).fetchone()  # noqa: S608
    assert r is not None
    return r[0]  # type: ignore[no-any-return]


def test_rettifica_non_attraversa_le_aziende(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua, ub = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    ev_b = evento(app_dsn, b.id, b.s1, ub)
    with pytest.raises((psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)):
        evento(app_dsn, a.id, a.s1, ua, nome="rettifica", motivo=MOTIVO, corregge=ev_b)  # evento di B
    with come(app_dsn, a.id) as c:  # la RLS non mostra a A l'evento di B
        assert c.execute(f"SELECT count(*) FROM {TABELLA} WHERE id = %s", (ev_b,)).fetchone() == (0,)  # noqa: S608
    rettifica(app_dsn, b.id, ev_b, ub)  # positivo: B rettifica il proprio


def test_costante_degli_eventi_rettificabili_coincide_con_il_trigger(schema: str) -> None:
    assert storico.EVENTI_RETTIFICABILI == versione_0015().EVENTI_RETTIFICABILI
    with come(schema) as c:
        r = c.execute(
            "SELECT prosrc FROM pg_proc WHERE proname = 'storico_operativo_rettifica_valida'"
        ).fetchone()
    assert r is not None
    assert all(f"'{tipo}'" in r[0] for tipo in storico.EVENTI_RETTIFICABILI)


def versione_0015() -> Any:
    import importlib

    return importlib.import_module("hcm_backend.migrations.versions.0015_storico_immutabile")


def test_solo_eventi_di_visita_dell_elenco_chiuso_si_rettificano(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    for tipo in storico.EVENTI_RETTIFICABILI:  # positivi
        rettifica(app_dsn, a.id, evento(app_dsn, a.id, a.s1, ua, nome=tipo), ua)
    altro = evento(app_dsn, a.id, a.s1, ua, nome="visita.spostata")
    with pytest.raises(psycopg.errors.CheckViolation):
        rettifica(app_dsn, a.id, altro, ua)


def test_downgrade_con_rettifiche_e_rifiutato_senza_modifiche(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    originale = evento(app_dsn, a.id, a.s1, ua)
    nuova = rettifica(app_dsn, a.id, originale, ua)
    with pytest.raises(Exception, match="rettifiche"):
        migrate.run(schema, "downgrade", "0014")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute(
            f"SELECT id, event_type, corrects_event_id FROM {TABELLA} "  # noqa: S608
            "WHERE id IN (%s, %s) ORDER BY occurred_at",
            (originale, nuova),
        ).fetchall() == [(originale, RETTIFICABILE, None), (nuova, "rettifica", originale)]
        assert forza_rls(c)
        assert c.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgrelid = %s::regclass AND tgname LIKE %s",
            (TABELLA, f"{TABELLA}_no_%"),
        ).fetchone() == (3,)


def forza_rls(c: psycopg.Connection[Any]) -> bool:
    r = c.execute("SELECT relforcerowsecurity FROM pg_class WHERE oid = %s::regclass", (TABELLA,)).fetchone()
    return bool(r and r[0])


def test_downgrade_senza_rettifiche_e_risalita(schema: str, app_dsn: str) -> None:
    svuota_rettifiche_di_prova(schema)  # rettifiche sintetiche dei test precedenti
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    originale = evento(app_dsn, a.id, a.s1, ua)
    migrate.run(schema, "downgrade", "0014")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0014",)
        assert c.execute(
            "SELECT count(*) FROM pg_attribute "
            "WHERE attrelid = %s::regclass AND attname = 'corrects_event_id'",
            (TABELLA,),
        ).fetchone() == (0,)
        assert c.execute(  # le righe restano identiche
            f"SELECT event_type FROM {TABELLA} WHERE id = %s",  # noqa: S608
            (originale,),
        ).fetchall() == [(RETTIFICABILE,)]
        assert forza_rls(c)  # FORCE RLS mai disattivato
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname LIKE 'storico_operativo_%'"
        ).fetchone() == (0,)
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
        assert c.execute(f"SELECT count(*) FROM {TABELLA}").fetchone() == (1,)  # noqa: S608
        assert forza_rls(c)
    with come(schema, a.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
        c.execute(f"DELETE FROM {TABELLA}")  # noqa: S608
    evento(app_dsn, a.id, a.s1, ua)  # dopo la risalita lo storico funziona di nuovo
