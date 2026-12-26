"""Migrazione 0040: sforamenti reali dei turni (W-STA-006; REQ-STA-006, HCM-07 DAT-010
`operator_operational_event`, DEC-81).

Ruoli reali. Provati: forma dello schema, RLS FORCE con policy unica USING e WITH CHECK (positivo e negativo
cross-tenant col ruolo applicativo, contesto assente = nessuna riga), FK composte (operatore di un'altra azienda
impossibile), turno citato di un altro operatore rifiutato, istante di registrazione fissato dal database,
finestra degli istanti, conflitto coerente, motivi chiusi, idempotenza per `client_event_id`, sola aggiunta per
chiunque, privilegi minimi, downgrade fail closed con righe e pulito senza, nuovo upgrade. Dati sintetici."""
# ruff: noqa: E501, S608 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLA = "operator_operational_event"
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
INSERIBILI = {
    "note",  # 0063: dall'app
    "related_visit_id",
    "device_id",
    "received_at",
    "tenant_id",
    "site_id",
    "operator_id",
    "type",
    "service_date",
    "occurred_at",
    "source",
    "recorded_by",
    "structured_reason",
    "client_event_id",
    "shift_revision_id",
    "planned_end",
    "overrun_minutes",
    "conflict",
}


@pytest.fixture(scope="module")
def schema(owner_dsn: str) -> Iterator[str]:
    migrate.run(owner_dsn, "upgrade", "head")
    yield owner_dsn
    svuota_operatori_di_prova(owner_dsn)
    migrate.run(owner_dsn, "downgrade", "base")


@pytest.fixture(autouse=True)
def _pulito(schema: str) -> Iterator[None]:
    yield
    svuota_operatori_di_prova(schema)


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


def _base(dsn: str) -> tuple[Azienda, uuid.UUID, uuid.UUID]:
    az = azienda_nuova(dsn)
    attore = inserisci(dsn, az, "amministrativo", [az.s1])
    return az, attore, inserisci_operatore(dsn, az.id, az.s1, f"OP{uuid.uuid4().hex[:6]}")


BASE = datetime.now(UTC).replace(microsecond=0)
FINE_TURNO = BASE - timedelta(minutes=30)  # fine del segmento di lavoro: lo sforamento finisce a BASE


def lit(momento: datetime) -> str:
    return f"'{momento.isoformat()}'::timestamptz"


def turno(
    dsn: str,
    az: Azienda,
    operatore: uuid.UUID,
    attore: uuid.UUID,
    lavoro: bool = False,
    giorno: str = "current_date",
) -> uuid.UUID:
    """Revisione corrente del giorno (con un segmento di lavoro che finisce a FINE_TURNO, se `lavoro`)."""
    with come(dsn, az.id) as c:
        riga: Any = c.execute(
            "INSERT INTO shift_revision (tenant_id, operator_id, site_id, service_date, revision_no, source_kind, created_by) "
            f"VALUES (%s, %s, %s, {giorno}, 1, 'manuale', %s) RETURNING id",
            (az.id, operatore, az.s1, attore),
        ).fetchone()
        if lavoro:
            c.execute(
                "INSERT INTO shift_segment (tenant_id, shift_revision_id, period, kind) "
                "VALUES (%s, %s, tstzrange(%s, %s, '[)'), 'lavoro')",
                (az.id, riga[0], FINE_TURNO - timedelta(hours=2), FINE_TURNO),
            )
        c.commit()
    return uuid.UUID(str(riga[0]))


def evento(
    dsn: str,
    az: Azienda,
    operatore: uuid.UUID,
    attore: uuid.UUID,
    *,
    quando: str = lit(BASE),
    rev: uuid.UUID | None = None,
    conflitto: str = "nessun_turno",
    prevista: str = "NULL",
    minuti: str = "NULL",
    motivo: str = "'traffico'",
    cid: uuid.UUID | None = None,
    tenant: uuid.UUID | None = None,
) -> uuid.UUID:
    with come(dsn, az.id) as c:
        riga: Any = c.execute(
            f"INSERT INTO {TABELLA} (tenant_id, site_id, operator_id, type, service_date, occurred_at, source, "
            "recorded_by, structured_reason, client_event_id, shift_revision_id, planned_end, overrun_minutes, conflict) "
            f"VALUES (%s, %s, %s, 'sforamento', current_date, {quando}, 'hub', %s, {motivo}, %s, %s, {prevista}, "
            f"{minuti}, %s) RETURNING id",
            (tenant or az.id, az.s1, operatore, attore, cid or uuid.uuid4(), rev, conflitto),
        ).fetchone()
        c.commit()
    return uuid.UUID(str(riga[0]))


def test_schema_rls_force_e_privilegi_minimi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE relname = %s", (TABELLA,)
        ).fetchone() == (True, True)
        politiche = c.execute(
            "SELECT polname, polcmd, pg_get_expr(polqual, polrelid) IS NOT NULL, "
            "pg_get_expr(polwithcheck, polrelid) IS NOT NULL FROM pg_policy WHERE polrelid = %s::regclass",
            (TABELLA,),
        ).fetchall()
        assert politiche == [(f"{TABELLA}_tenant", "*", True, True)]
        for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
            assert c.execute(
                "SELECT has_table_privilege('hcm_runtime', %s, %s)", (TABELLA, priv)
            ).fetchone() == (priv == "SELECT",), priv
            for ruolo in ALTRI_RUOLI:
                if c.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (ruolo,)).fetchone():
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, TABELLA, priv)
                    ).fetchone() == (False,), (ruolo, priv)
        for (colonna,) in c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (TABELLA,)
        ).fetchall():
            for priv, ammesse in (("INSERT", INSERIBILI), ("UPDATE", set())):
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, %s)", (TABELLA, colonna, priv)
                ).fetchone() == (colonna in ammesse,), (colonna, priv)


def test_rls_cross_tenant_fk_composte_e_turno_dello_stesso_operatore(schema: str, app_dsn: str) -> None:
    az, attore, operatore = _base(schema)
    altra, attore_altra, operatore_altra = _base(schema)
    evento(app_dsn, az, operatore, attore)
    with come(app_dsn, az.id) as c:
        assert c.execute(f"SELECT count(*) FROM {TABELLA}").fetchone() == (1,)
    with come(app_dsn, altra.id) as c:
        assert c.execute(f"SELECT count(*) FROM {TABELLA}").fetchone() == (0,)
    with come(app_dsn, None) as c:
        assert c.execute(f"SELECT count(*) FROM {TABELLA}").fetchone() == (0,)
    with pytest.raises(psycopg.errors.InsufficientPrivilege):  # riga di un'altra azienda: policy
        evento(app_dsn, az, operatore_altra, attore_altra, tenant=altra.id)
    with pytest.raises(psycopg.errors.ForeignKeyViolation):  # operatore di un'altra azienda: FK composta
        evento(schema, az, operatore_altra, attore)
    # turno di un altro operatore della stessa azienda: rifiutato dal trigger
    secondo = inserisci_operatore(schema, az.id, az.s1, "OPALTRO")
    rev = turno(schema, az, secondo, attore)
    with pytest.raises(psycopg.errors.CheckViolation):
        evento(schema, az, operatore, attore, rev=rev)
    # turno dello stesso operatore ma di un altro giorno: rifiutato
    ieri = turno(schema, az, operatore, attore, lavoro=True, giorno="current_date - 1")
    with pytest.raises(psycopg.errors.CheckViolation):
        evento(
            schema,
            az,
            operatore,
            attore,
            rev=ieri,
            conflitto="oltre_turno",
            prevista=lit(FINE_TURNO),
            minuti="30",
        )
    # turno giusto, conflitto coerente: ammesso; fine prevista non di un segmento o minuti sbagliati: rifiutati
    rev = turno(schema, az, operatore, attore, lavoro=True)
    for prevista, minuti in ((lit(FINE_TURNO - timedelta(minutes=1)), "31"), (lit(FINE_TURNO), "29")):
        with pytest.raises(psycopg.errors.CheckViolation):
            evento(
                schema,
                az,
                operatore,
                attore,
                rev=rev,
                conflitto="oltre_turno",
                prevista=prevista,
                minuti=minuti,
            )
    evento(
        schema, az, operatore, attore, rev=rev, conflitto="oltre_turno", prevista=lit(FINE_TURNO), minuti="30"
    )
    # `nessun_turno` che cita un turno con lavoro: rifiutato; con un turno vuoto: ammesso
    with pytest.raises(psycopg.errors.CheckViolation):
        evento(schema, az, operatore, attore, rev=rev)
    vuoto = turno(schema, az, secondo, attore, giorno="current_date - 2")
    evento(schema, az, secondo, attore, rev=None)
    with pytest.raises(psycopg.errors.CheckViolation):  # turno vuoto di un altro giorno
        evento(schema, az, secondo, attore, rev=vuoto)


def test_istanti_conflitto_motivi_idempotenza_e_sola_aggiunta(schema: str) -> None:
    az, attore, operatore = _base(schema)
    with come(schema, az.id) as c:
        riga: Any = c.execute(
            f"INSERT INTO {TABELLA} (tenant_id, site_id, operator_id, type, service_date, occurred_at, reported_at, "
            "source, recorded_by, structured_reason, client_event_id, conflict) VALUES (%s, %s, %s, 'sforamento', "
            "current_date, now(), '2001-01-01', 'hub', %s, 'altro', %s, 'nessun_turno') "
            "RETURNING reported_at > now() - interval '1 minute'",
            (az.id, az.s1, operatore, attore, uuid.uuid4()),
        ).fetchone()
        assert riga == (True,)
        c.commit()
    for quando in ("now() - interval '73 hours'", "now() + interval '10 minutes'"):
        with pytest.raises(psycopg.errors.CheckViolation):
            evento(schema, az, operatore, attore, quando=quando)
    evento(schema, az, operatore, attore, quando="now() - interval '71 hours'")
    rev = turno(schema, az, operatore, attore, lavoro=True)
    incoerenti = [
        {"conflitto": "oltre_turno"},  # senza turno, fine prevista e minuti
        {
            "conflitto": "oltre_turno",
            "rev": rev,
            "prevista": "now() + interval '1 minute'",
            "minuti": "5",
        },  # fine prevista dopo il fatto
        {
            "conflitto": "oltre_turno",
            "rev": rev,
            "prevista": "now() - interval '1 hour'",
            "minuti": "0",
        },  # minuti non positivi
        {"conflitto": "nessun_turno", "minuti": "10"},
        {"conflitto": "altro"},
        {"motivo": "'malattia'"},  # motivo fuori elenco
    ]
    for valori in incoerenti:
        with pytest.raises(psycopg.errors.CheckViolation):
            evento(schema, az, operatore, attore, **valori)  # type: ignore[arg-type]
    cid = uuid.uuid4()
    evento(schema, az, operatore, attore, cid=cid)
    with pytest.raises(psycopg.errors.UniqueViolation):
        evento(schema, az, operatore, attore, cid=cid)
    for sql in (
        f"UPDATE {TABELLA} SET source = 'hub'",
        f"DELETE FROM {TABELLA}",
        f"TRUNCATE {TABELLA} CASCADE",
    ):
        with come(schema, az.id) as c, pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute(sql)


def test_downgrade_fail_closed_con_righe_pulito_senza_e_nuovo_upgrade(schema: str) -> None:
    az, attore, operatore = _base(schema)
    evento(schema, az, operatore, attore)
    with pytest.raises(Exception, match="downgrade 0040 rifiutato"):
        migrate.run(schema, "downgrade", "0039")
    assert versione(schema) == VERSIONE_TESTA
    svuota_operatori_di_prova(schema)
    migrate.run(schema, "downgrade", "0039")
    assert versione(schema) == "0039"
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass(%s)", (TABELLA,)).fetchone() == (None,)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
