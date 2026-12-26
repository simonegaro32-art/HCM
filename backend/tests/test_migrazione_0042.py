"""Migrazione 0042: checklist delle attrezzature (W-REQ-005; REQ-REQ-005, CA-REQ-005-01; DEC-85, BR-EQP-003).

Ruoli reali, dati sintetici. Provati: RLS ENABLE+FORCE con policy unica USING e WITH CHECK su tutte le tabelle
(altra azienda e contesto assente = nessuna riga, inserimento per un'altra azienda rifiutato), privilegi minimi
per colonna del ruolo applicativo e nessun privilegio agli altri ruoli, testata ed eventi immutabili, voce che
cambia solo con revisione successiva e istante del controllo fissato dal database, origine manuale coerente con
la voce, extra che si rimuove una volta sola, nessun DELETE o TRUNCATE, downgrade fail closed con righe e pulito
senza, nuovo upgrade."""
# ruff: noqa: E501, S608 (righe lunghe di SQL; SQL con soli letterali costanti del test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import date
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.cataloghi_ambiente import inserisci_voce, svuota_cataloghi_di_prova
from tests.operatori_ambiente import CHECKLIST, inserisci_operatore, svuota_operatori_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
GIORNO = date(2031, 3, 3)
INSERT = {
    "site_checklist_standard": {"tenant_id", "site_id", "equipment_type_id", "valid_from", "created_by"},
    "checklist_extra": {
        "tenant_id",
        "site_id",
        "operator_id",
        "service_date",
        "equipment_type_id",
        "created_by",
    },
    "daily_checklist": {"tenant_id", "site_id", "operator_id", "service_date"},
    "daily_checklist_item": {"tenant_id", "checklist_id", "equipment_type_id"},
    "checklist_item_origin": {
        "tenant_id",
        "checklist_item_id",
        "origin_kind",
        "manual_reference",
        "occurrence_id",  # 0051, origine `visita` (DEC-109)
    },
    "checklist_event": {
        "tenant_id",
        "checklist_item_id",
        "actor_account_id",
        "previous_status",
        "new_status",
        "client_event_id",
        "occurred_at",  # 0060, spunta senza rete (DEC-151): senza `received_at` l'istante resta del database
        "received_at",
    },
}
UPDATE = {
    "site_checklist_standard": {"valid_to", "closed_by"},
    "checklist_extra": {"removed_at", "removed_by"},
    "daily_checklist_item": {"current_status", "last_checked_at", "revision"},
    "checklist_item_origin": {"removed_at"},
}


def _svuota(dsn: str) -> None:
    svuota_operatori_di_prova(dsn)
    svuota_cataloghi_di_prova(dsn)


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    _svuota(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    _svuota(schema)


def versione(dsn: str) -> str:
    with psycopg.connect(dsn) as c:
        riga = c.execute("SELECT version_num FROM alembic_version").fetchone()
    assert riga is not None
    return str(riga[0])


def come(dsn: str, tenant: uuid.UUID | None) -> psycopg.Connection[Any]:
    c = psycopg.connect(dsn)
    if tenant is not None:
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(tenant),))
    return c


def uno(c: psycopg.Connection[Any], sql: str, args: tuple[Any, ...]) -> uuid.UUID:
    riga: Any = c.execute(sql, args).fetchone()
    return uuid.UUID(str(riga[0]))


def _voce(dsn: str, codice: str) -> tuple[Azienda, uuid.UUID, uuid.UUID, uuid.UUID]:
    """Azienda, account amministrativo, operatore e tipo di dotazione attivo (dal proprietario)."""
    az = azienda_nuova(dsn)
    attore = inserisci(dsn, az, "amministrativo", [az.s1, az.s2])
    op = inserisci_operatore(dsn, az.id, az.s1, codice)
    tipo = inserisci_voce(dsn, az.id, "equipment_type", f"T{codice}")
    return az, attore, op, tipo


def _checklist(dsn: str, az: Azienda, op: uuid.UUID, tipo: uuid.UUID) -> tuple[uuid.UUID, uuid.UUID]:
    with come(dsn, az.id) as c:
        cid = uno(
            c,
            "INSERT INTO daily_checklist (tenant_id, site_id, operator_id, service_date) VALUES (%s, %s, %s, %s) RETURNING id",
            (az.id, az.s1, op, GIORNO),
        )
        vid = uno(
            c,
            "INSERT INTO daily_checklist_item (tenant_id, checklist_id, equipment_type_id) VALUES (%s, %s, %s) RETURNING id",
            (az.id, cid, tipo),
        )
        c.commit()
    return cid, vid


def test_schema_rls_force_e_privilegi_minimi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for tabella in CHECKLIST:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (tabella,)
            ).fetchone() == (True, True)
            assert c.execute(
                "SELECT polcmd, pg_get_expr(polqual, polrelid) IS NOT NULL, pg_get_expr(polwithcheck, polrelid) IS NOT NULL "
                "FROM pg_policy WHERE polrelid = %s::regclass",
                (tabella,),
            ).fetchall() == [("*", True, True)]
            for ruolo in ALTRI_RUOLI:
                if c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ruolo,)).fetchone():
                    assert (
                        c.execute(
                            "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = %s AND table_name = %s",
                            (ruolo, tabella),
                        ).fetchall()
                        == []
                    )
            tabellari = {
                r[0]
                for r in c.execute(
                    "SELECT privilege_type FROM information_schema.role_table_grants WHERE grantee = 'hcm_runtime' AND table_name = %s",
                    (tabella,),
                )
            }
            assert tabellari == {"SELECT"}
            per_colonna: dict[str, set[str]] = {}
            for priv, col in c.execute(
                "SELECT privilege_type, column_name FROM information_schema.column_privileges "
                "WHERE grantee = 'hcm_runtime' AND table_name = %s AND privilege_type IN ('INSERT', 'UPDATE')",
                (tabella,),
            ):
                per_colonna.setdefault(priv, set()).add(col)
            atteso = {"INSERT": INSERT[tabella]} | ({"UPDATE": UPDATE[tabella]} if tabella in UPDATE else {})
            assert per_colonna == atteso, tabella


def test_rls_tra_aziende_col_ruolo_applicativo(schema: str, app_dsn: str) -> None:
    az, _, op, tipo = _voce(schema, "CK01")
    altra = azienda_nuova(schema)
    _checklist(app_dsn, az, op, tipo)
    with come(app_dsn, altra.id) as c:
        for tabella in CHECKLIST:
            assert c.execute(f"SELECT count(*) FROM {tabella}").fetchone() == (0,)
    with come(app_dsn, None) as c:
        assert c.execute("SELECT count(*) FROM daily_checklist").fetchone() == (0,)
    with come(app_dsn, altra.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute(
            "INSERT INTO daily_checklist (tenant_id, site_id, operator_id, service_date) VALUES (%s, %s, %s, %s)",
            (az.id, az.s1, op, GIORNO),
        )


def test_spunta_solo_con_revisione_successiva_e_istante_del_database(schema: str, app_dsn: str) -> None:
    az, attore, op, tipo = _voce(schema, "CK02")
    cid, vid = _checklist(app_dsn, az, op, tipo)
    with come(app_dsn, az.id) as c:
        for sql in (
            "UPDATE daily_checklist_item SET current_status = 'disponibile', last_checked_at = now(), revision = 3 WHERE id = %s",
            "UPDATE daily_checklist_item SET current_status = 'non_controllato', revision = 2 WHERE id = %s",
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                c.execute(sql, (vid,))
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        riga: Any = c.execute(
            "UPDATE daily_checklist_item SET current_status = 'non_disponibile', last_checked_at = '2001-01-01', revision = 2 "
            "WHERE id = %s RETURNING last_checked_at > now() - interval '1 minute'",
            (vid,),
        ).fetchone()
        assert riga == (True,)  # il chiamante non sceglie l'istante del controllo
        c.execute(
            "INSERT INTO checklist_event (tenant_id, checklist_item_id, actor_account_id, previous_status, new_status, client_event_id) "
            "VALUES (%s, %s, %s, 'non_controllato', 'non_disponibile', %s)",
            (az.id, vid, attore, uuid.uuid4()),
        )
        c.commit()
        for sql, args in (
            ("UPDATE daily_checklist SET service_date = service_date + 1 WHERE id = %s", (cid,)),
            ("UPDATE checklist_event SET new_status = 'disponibile'", ()),
            ("DELETE FROM checklist_event", ()),
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql, args)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
    with come(
        schema, az.id
    ) as c:  # anche il proprietario: testata ed eventi immutabili, niente DELETE/TRUNCATE
        for sql in (
            "UPDATE daily_checklist SET service_date = service_date + 1",
            "UPDATE checklist_event SET new_status = 'disponibile'",
            "DELETE FROM daily_checklist_item",
            "TRUNCATE checklist_event",
        ):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
                c.execute(sql)
            c.rollback()
            c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))


def test_origine_manuale_coerente_ed_extra_rimosso_una_volta(schema: str, app_dsn: str) -> None:
    az, attore, op, tipo = _voce(schema, "CK03")
    altro_op = inserisci_operatore(schema, az.id, az.s1, "CK03B")
    _, vid = _checklist(app_dsn, az, op, tipo)
    with come(app_dsn, az.id) as c:
        sbagliato = uno(
            c,
            "INSERT INTO checklist_extra (tenant_id, site_id, operator_id, service_date, equipment_type_id, created_by) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (az.id, az.s1, altro_op, GIORNO, tipo, attore),
        )
        giusto = uno(
            c,
            "INSERT INTO checklist_extra (tenant_id, site_id, operator_id, service_date, equipment_type_id, created_by) VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
            (az.id, az.s1, op, GIORNO, tipo, attore),
        )
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):  # extra di un altro operatore
            c.execute(
                "INSERT INTO checklist_item_origin (tenant_id, checklist_item_id, origin_kind, manual_reference) VALUES (%s, %s, 'manuale', %s)",
                (az.id, vid, sbagliato),
            )
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, false)", (str(az.id),))
        c.execute(
            "INSERT INTO checklist_item_origin (tenant_id, checklist_item_id, origin_kind, manual_reference) VALUES (%s, %s, 'manuale', %s)",
            (az.id, vid, giusto),
        )
        riga: Any = c.execute(
            "UPDATE checklist_extra SET removed_at = '2001-01-01', removed_by = %s WHERE id = %s RETURNING removed_at > now() - interval '1 minute'",
            (attore, giusto),
        ).fetchone()
        assert riga == (True,)
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):  # gia rimosso
            c.execute("UPDATE checklist_extra SET removed_by = %s WHERE id = %s", (attore, giusto))


def test_downgrade_fail_closed_con_righe_pulito_senza_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    az, _, op, tipo = _voce(schema, "CK04")
    _checklist(app_dsn, az, op, tipo)
    with pytest.raises(Exception, match="downgrade 0042 rifiutato"):
        migrate.run(schema, "downgrade", "0041")
    assert versione(schema) == VERSIONE_TESTA
    _svuota(schema)
    migrate.run(schema, "downgrade", "0041")
    assert versione(schema) == "0041"
    with psycopg.connect(schema) as c:
        for tabella in CHECKLIST:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        assert c.execute("SELECT 1 FROM pg_proc WHERE proname = 'checklist_invarianti'").fetchone() is None
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
