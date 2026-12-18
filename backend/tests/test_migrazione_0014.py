"""Migrazione 0014: storico operativo di sede (W-LIF-008; DAT-019, DAT-003, DAT-017; HCM-07).

Ruoli reali: proprietario (migrator), applicativo (non proprietario, RLS) e manutenzione. Dati sintetici.
Il test di downgrade e risalita e l'ultimo del modulo: lascia il database alla testa.
"""

from __future__ import annotations

import json
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import azienda_nuova, inserisci
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLA = "operational_history_event"
CID = "corr-0014-prova"
INS = (
    "INSERT INTO operational_history_event (tenant_id, site_id, aggregate_type, aggregate_id, event_type, "
    "before_after_minimal, reason_code, actor_account_id, correlation_id) "
    "VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s, %s, %s) RETURNING id"
)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    migrate.run(owner_dsn, "downgrade", "base")


@contextmanager
def come(dsn: str, tenant: uuid.UUID | None = None) -> Iterator[psycopg.Connection[Any]]:
    with psycopg.connect(dsn) as c:
        if tenant is not None:
            c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(tenant),))
        yield c


def inserisci_evento(
    dsn: str,
    tenant: uuid.UUID,
    sede: uuid.UUID,
    attore: uuid.UUID,
    *,
    tipo: str = "visita",
    evento: str = "visita.spostata",
    contenuto: dict[str, Any] | None = None,
    contesto: uuid.UUID | None = None,
) -> uuid.UUID:
    with come(dsn, contesto or tenant) as c:
        riga = c.execute(
            INS,
            (tenant, sede, tipo, uuid.uuid4(), evento, json.dumps(contenuto or {}), None, attore, CID),
        ).fetchone()
    assert riga is not None
    return riga[0]  # type: ignore[no-any-return]


def test_rls_abilitata_forzata_con_una_policy_using_e_with_check(schema: str) -> None:
    with come(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (TABELLA,)
        ).fetchone() == (True, True)
        policy = c.execute(
            "SELECT polcmd, pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) "
            "FROM pg_policy WHERE polrelid = %s::regclass",
            (TABELLA,),
        ).fetchall()
        assert len(policy) == 1 and policy[0][0] == "*"
        assert all("tenant_id" in e and "hcm.tenant_id" in e for e in policy[0][1:])
        assert (
            c.execute(
                "SELECT attnotnull FROM pg_attribute WHERE attrelid = %s::regclass AND attname IN "
                "('tenant_id', 'site_id', 'actor_account_id')",
                (TABELLA,),
            ).fetchall()
            == [(True,)] * 3
        )
        fk = {
            r[0]
            for r in c.execute(
                "SELECT conname FROM pg_constraint WHERE conrelid = %s::regclass AND contype = 'f'",
                (TABELLA,),
            )
        }
        assert {"operational_history_event_site_fk", "operational_history_event_actor_fk"} <= fk


def test_privilegi_effettivi_append_only(schema: str) -> None:
    with come(schema) as c:

        def tab(ruolo: str, priv: str) -> bool:
            riga = c.execute("SELECT has_table_privilege(%s, %s, %s)", (ruolo, TABELLA, priv)).fetchone()
            return bool(riga and riga[0])

        def col(colonna: str, priv: str) -> bool:
            riga = c.execute(
                "SELECT has_column_privilege('hcm_runtime', %s, %s, %s)", (TABELLA, colonna, priv)
            ).fetchone()
            return bool(riga and riga[0])

        assert tab("hcm_runtime", "SELECT")
        for priv in ("UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER", "INSERT"):
            assert not tab("hcm_runtime", priv), priv  # INSERT solo a colonne
        for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
            assert not tab("hcm_maintenance", priv), priv
        assert col("aggregate_id", "INSERT")
        for colonna in ("id", "occurred_at"):
            assert not col(colonna, "INSERT"), colonna
        for colonna in ("event_type", "before_after_minimal", "site_id", "tenant_id"):
            assert not col(colonna, "UPDATE"), colonna


def test_isolamento_positivo_e_negativo(schema: str, app_dsn: str, maint_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua, ub = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    ea, eb = inserisci_evento(app_dsn, a.id, a.s1, ua), inserisci_evento(app_dsn, b.id, b.s1, ub)
    for tenant, atteso in ((a.id, ea), (b.id, eb)):  # il contesto A non legge B e viceversa
        with come(app_dsn, tenant) as c:
            assert c.execute(f"SELECT id FROM {TABELLA}").fetchall() == [(atteso,)]  # noqa: S608
    with come(app_dsn) as c:  # senza contesto nessuna riga (fail closed)
        assert c.execute(f"SELECT count(*) FROM {TABELLA}").fetchone() == (0,)  # noqa: S608
    with pytest.raises(psycopg.errors.InsufficientPrivilege):  # tenant diverso dal contesto
        inserisci_evento(app_dsn, b.id, b.s1, ub, contesto=a.id)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):  # senza contesto nessuna scrittura
        with come(app_dsn) as c:
            c.execute(INS, (a.id, a.s1, "visita", uuid.uuid4(), "visita.spostata", "{}", None, ua, CID))
    with come(maint_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(f"SELECT count(*) FROM {TABELLA}")  # noqa: S608


def test_fk_composte_sede_e_attore_della_stessa_azienda(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    ua, ub = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    inserisci_evento(app_dsn, a.id, a.s1, ua)  # positivo
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # sede di un'altra azienda
        inserisci_evento(app_dsn, a.id, b.s1, ua)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # attore di un'altra azienda
        inserisci_evento(app_dsn, a.id, a.s1, ub)


@pytest.mark.parametrize(
    ("campi", "motivo"),
    [
        ({"tipo": "non_in_elenco"}, "aggregate_type fuori dall'elenco chiuso"),
        ({"evento": "Evento Libero"}, "event_type non e un codice"),
        ({"contenuto": {"nome": "x"}}, "chiavi diverse da before e after"),
        ({"contenuto": {"before": {"k": "x" * 600}}}, "oltre 512 byte"),
    ],
)
def test_check_forma_minima_e_senza_testo_libero(
    schema: str, app_dsn: str, campi: dict[str, Any], motivo: str
) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    inserisci_evento(app_dsn, a.id, a.s1, ua, contenuto={"before": {"k": "v"}, "after": None})  # positivo
    with pytest.raises(psycopg.errors.CheckViolation):
        inserisci_evento(app_dsn, a.id, a.s1, ua, **campi)
    del motivo  # descrizione del caso


def test_il_json_deve_essere_un_oggetto(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
        c.execute(INS, (a.id, a.s1, "visita", uuid.uuid4(), "visita.spostata", "[]", None, ua, CID))


def test_il_runtime_non_modifica_ne_cancella_ne_forza_id_o_ora(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    ev = inserisci_evento(app_dsn, a.id, a.s1, ua)
    for sql in (
        f"UPDATE {TABELLA} SET event_type = 'visita.altro'",  # noqa: S608
        f"UPDATE {TABELLA} SET before_after_minimal = '{{}}'",  # noqa: S608
        f"DELETE FROM {TABELLA}",  # noqa: S608
        f"TRUNCATE {TABELLA}",
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(sql)
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            f"INSERT INTO {TABELLA} (tenant_id, site_id, occurred_at, aggregate_type, aggregate_id, "  # noqa: S608
            "event_type, actor_account_id, correlation_id) "
            "VALUES (%s, %s, '2001-01-01', 'visita', %s, 'visita.spostata', %s, %s)",
            (a.id, a.s1, uuid.uuid4(), ua, CID),
        )
    with come(app_dsn, a.id) as c:  # l'ora e del server e la riga e intatta
        riga = c.execute(
            f"SELECT event_type, occurred_at > now() - interval '1 hour' FROM {TABELLA} WHERE id = %s",  # noqa: S608
            (ev,),
        ).fetchone()
    assert riga == ("visita.spostata", True)


def test_downgrade_e_risalita_con_righe(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    ua = inserisci(schema, a, "direzione", [a.s1])
    inserisci_evento(app_dsn, a.id, a.s1, ua)
    migrate.run(schema, "downgrade", "0013")
    with come(schema) as c:
        assert c.execute("SELECT to_regclass(%s)", (TABELLA,)).fetchone() == (None,)
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == ("0013",)
        assert c.execute("SELECT to_regclass('security_audit_event')").fetchone() != (None,), (
            "le tabelle precedenti restano"
        )
    migrate.run(schema, "upgrade", "head")
    with come(schema, a.id) as c:
        assert c.execute(f"SELECT count(*) FROM {TABELLA}").fetchone() == (0,), (  # noqa: S608
            "il rollback perde lo storico: solo su ambienti di prova o dopo un'esportazione"
        )
        assert c.execute("SELECT version_num FROM alembic_version").fetchone() == (VERSIONE_TESTA,)
    inserisci_evento(app_dsn, a.id, a.s1, ua)  # dopo la risalita lo storico funziona di nuovo
