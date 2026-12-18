"""Migrazione 0036: turni versionati, revisioni e segmenti (W-STA-005; REQ-STA-005, CA-STA-005-01, DAT-010).

Ruoli reali. Provati: RLS FORCE con policy unica USING e WITH CHECK (positivo e negativo cross-tenant col ruolo
applicativo, contesto assente = nessuna riga), FK composte (nessun legame fra aziende), una sola revisione
corrente per operatore, giorno e sede, chiusura una volta sola e senza riscrittura, revisione senza DELETE,
segmenti non sovrapposti, inseriti solo con la loro revisione e poi di sola lettura, privilegi minimi,
downgrade fail closed con righe e pulito senza, nuovo upgrade. Dati sintetici."""
# ruff: noqa: E501 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLE = ("shift_revision", "shift_segment")
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
REVISIONE = (
    "INSERT INTO shift_revision (tenant_id, site_id, operator_id, service_date, revision_no, source_kind, "
    "supersedes_id, created_by) VALUES (%s, %s, %s, %s, %s, 'manuale', %s, %s) RETURNING id"
)
SEGMENTO = (
    "INSERT INTO shift_segment (tenant_id, shift_revision_id, period, kind) "
    "VALUES (%s, %s, tstzrange(%s::timestamptz, %s::timestamptz, '[)'), %s)"
)
GIORNO = "2030-01-08"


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
        c.commit()  # il contesto di sessione sopravvive ai rollback del test
    return c


def base(schema: str, app_dsn: str) -> tuple[Azienda, uuid.UUID, uuid.UUID]:
    az = azienda_nuova(schema)
    attore = inserisci(schema, az, "direzione", [az.s1])
    operatore = inserisci_operatore(app_dsn, az.id, az.s1, f"M{uuid.uuid4().hex[:6]}")
    return az, attore, operatore


def turno(
    c: psycopg.Connection[Any],
    az: Azienda,
    operatore: uuid.UUID,
    attore: uuid.UUID,
    numero: int = 1,
    precedente: uuid.UUID | None = None,
    segmenti: tuple[tuple[str, str, str], ...] = (("08:00", "12:00", "lavoro"),),
) -> uuid.UUID:
    riga = c.execute(REVISIONE, (az.id, az.s1, operatore, GIORNO, numero, precedente, attore)).fetchone()
    assert riga is not None
    for da, a, tipo in segmenti:
        c.execute(SEGMENTO, (az.id, riga[0], f"{GIORNO} {da}+01", f"{GIORNO} {a}+01", tipo))
    return uuid.UUID(str(riga[0]))


def test_schema_rls_force_policy_unica_e_privilegi_minimi(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute(
                "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s::regclass",
                (f"public.{tabella}",),
            ).fetchone() == (True, True)
            policy = c.execute(
                "SELECT count(*), bool_and(qual IS NOT NULL AND with_check IS NOT NULL) FROM pg_policies "
                "WHERE tablename = %s",
                (tabella,),
            ).fetchone()
            assert policy == (1, True), tabella
            for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
                assert c.execute(
                    "SELECT has_table_privilege('hcm_runtime', %s, %s)", (tabella, priv)
                ).fetchone() == (False,), (tabella, priv)
            for ruolo in ALTRI_RUOLI:
                for priv in ("SELECT", "INSERT", "UPDATE", "DELETE"):
                    assert c.execute(
                        "SELECT has_table_privilege(%s, %s, %s)", (ruolo, tabella, priv)
                    ).fetchone() == (False,), (ruolo, tabella, priv)
        inseribili = {
            "shift_revision": {
                "tenant_id",
                "site_id",
                "operator_id",
                "service_date",
                "revision_no",
                "source_kind",
                "import_batch_id",
                "supersedes_id",
                "created_by",
            },
            "shift_segment": {"tenant_id", "shift_revision_id", "period", "kind"},
        }
        modificabili = {"shift_revision": {"superseded_at"}, "shift_segment": set()}
        for tabella in TABELLE:
            for (colonna,) in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (tabella,)
            ).fetchall():
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, 'INSERT')", (tabella, colonna)
                ).fetchone() == (colonna in inseribili[tabella],), colonna
                assert c.execute(
                    "SELECT has_column_privilege('hcm_runtime', %s, %s, 'UPDATE')", (tabella, colonna)
                ).fetchone() == (colonna in modificabili[tabella],), colonna


def test_rls_cross_tenant_e_fk_composte(schema: str, app_dsn: str) -> None:
    az, attore, operatore = base(schema, app_dsn)
    altra, attore2, operatore2 = base(schema, app_dsn)
    with come(app_dsn, az.id) as c:
        rev = turno(c, az, operatore, attore)
        c.commit()
    with come(app_dsn, altra.id) as c:
        assert c.execute("SELECT count(*) FROM shift_revision").fetchone() == (0,)
        assert c.execute("SELECT count(*) FROM shift_segment").fetchone() == (0,)
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # WITH CHECK: riga di un'altra azienda
            c.execute(REVISIONE, (az.id, az.s1, operatore, GIORNO, 1, None, attore))
        c.rollback()
        with pytest.raises(psycopg.errors.ForeignKeyViolation):  # operatore di un'altra azienda
            c.execute(REVISIONE, (altra.id, altra.s1, operatore, GIORNO, 1, None, attore2))
        c.rollback()
        with pytest.raises((psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)):
            # segmento su revisione di un'altra azienda (il trigger non la vede: rifiuto prima della FK)
            c.execute(SEGMENTO, (altra.id, rev, f"{GIORNO} 08:00+01", f"{GIORNO} 09:00+01", "lavoro"))
        c.rollback()
        assert operatore2
    with come(app_dsn, None) as c:
        assert c.execute("SELECT count(*) FROM shift_revision").fetchone() == (0,)


def test_una_corrente_chiusura_una_volta_storico_e_segmenti_di_sola_lettura(
    schema: str, app_dsn: str
) -> None:
    az, attore, operatore = base(schema, app_dsn)
    with come(app_dsn, az.id) as c:
        r1 = turno(
            c, az, operatore, attore, segmenti=(("08:00", "10:00", "lavoro"), ("10:00", "10:30", "pausa"))
        )
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):  # sostituisce una revisione non chiusa
            turno(c, az, operatore, attore, numero=2, precedente=r1)
        c.rollback()
        with psycopg.connect(schema) as p:  # seconda corrente (anche senza trigger): indice unico parziale
            p.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            p.execute("ALTER TABLE shift_revision DISABLE TRIGGER shift_revision_invarianti")
            with pytest.raises(psycopg.errors.UniqueViolation):
                p.execute(REVISIONE, (az.id, az.s1, operatore, GIORNO, 2, r1, attore))
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # catena: revisione 1 senza precedente
            turno(c, az, operatore, attore, numero=2)
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # segmento aggiunto dopo, in un'altra transazione
            c.execute(SEGMENTO, (az.id, r1, f"{GIORNO} 11:00+01", f"{GIORNO} 12:00+01", "lavoro"))
        c.rollback()
        riscrivi = (
            "UPDATE shift_revision SET superseded_at = now(), service_date = '2030-01-09' WHERE id = %s"
        )
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # nessuna riscrittura della revisione
            c.execute(riscrivi, (r1,))
        c.rollback()
        with psycopg.connect(schema) as p:  # anche il proprietario: il trigger rifiuta la riscrittura
            p.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
            with pytest.raises(psycopg.errors.CheckViolation):
                p.execute(riscrivi, (r1,))
        c.rollback()
        c.execute("UPDATE shift_revision SET superseded_at = '2000-01-01' WHERE id = %s", (r1,))
        r2 = turno(c, az, operatore, attore, numero=2, precedente=r1)
        c.commit()
        chiusa = c.execute(
            "SELECT superseded_at > '2001-01-01' FROM shift_revision WHERE id = %s", (r1,)
        ).fetchone()
        assert chiusa == (True,)  # l'istante lo fissa il database
        with pytest.raises(psycopg.errors.CheckViolation):  # gia superata: di sola lettura
            c.execute("UPDATE shift_revision SET superseded_at = now() WHERE id = %s", (r1,))
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # segmento su revisione superata
            c.execute(SEGMENTO, (az.id, r1, f"{GIORNO} 13:00+01", f"{GIORNO} 14:00+01", "lavoro"))
        c.rollback()
        for sql in (
            "UPDATE shift_segment SET kind = 'pausa'",
            "DELETE FROM shift_segment",
            "DELETE FROM shift_revision",
        ):
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                c.execute(sql)
            c.rollback()
        assert c.execute("SELECT count(*) FROM shift_revision").fetchone() == (2,)
        assert r2
    with psycopg.connect(schema) as c:  # anche il proprietario: segmenti e revisioni non si cancellano
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute("DELETE FROM shift_segment")
        c.rollback()
        c.execute("SELECT set_config('hcm.tenant_id', %s, true)", (str(az.id),))
        with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState):
            c.execute("DELETE FROM shift_revision WHERE id = %s", (r2,))


def test_catena_delle_revisioni_garantita_dal_database(schema: str, app_dsn: str) -> None:
    az, attore, operatore = base(schema, app_dsn)
    altro = inserisci_operatore(app_dsn, az.id, az.s1, "M9X")
    with come(app_dsn, az.id) as c:
        r1 = turno(c, az, operatore, attore)
        c.commit()
        with pytest.raises(psycopg.errors.CheckViolation):  # precedente non chiusa nella transazione
            turno(c, az, altro, attore, numero=2, precedente=r1)
        c.rollback()
        c.execute("UPDATE shift_revision SET superseded_at = now() WHERE id = %s", (r1,))
        with pytest.raises(psycopg.errors.CheckViolation):  # numero non consecutivo
            turno(c, az, operatore, attore, numero=3, precedente=r1)
        c.rollback()
        c.execute("UPDATE shift_revision SET superseded_at = now() WHERE id = %s", (r1,))
        with pytest.raises(psycopg.errors.CheckViolation):  # chiusa senza successore: rifiuto al commit
            c.commit()
        c.rollback()
        c.execute("UPDATE shift_revision SET superseded_at = now() WHERE id = %s", (r1,))
        turno(c, az, operatore, attore, numero=2, precedente=r1)
        c.commit()


def test_segmenti_non_sovrapposti_e_periodo_semiaperto(schema: str, app_dsn: str) -> None:
    az, attore, operatore = base(schema, app_dsn)
    with come(app_dsn, az.id) as c:
        with pytest.raises(psycopg.errors.ExclusionViolation):
            turno(
                c, az, operatore, attore, segmenti=(("08:00", "12:00", "lavoro"), ("11:00", "11:30", "pausa"))
            )
        c.rollback()
        with pytest.raises(psycopg.errors.CheckViolation):  # periodo vuoto
            turno(c, az, operatore, attore, segmenti=(("08:00", "08:00", "lavoro"),))
        c.rollback()
        turno(c, az, operatore, attore, segmenti=(("08:00", "10:00", "lavoro"), ("10:00", "10:30", "pausa")))
        c.commit()


def test_downgrade_rifiutato_con_righe_poi_pulito_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    az, attore, operatore = base(schema, app_dsn)
    with come(app_dsn, az.id) as c:
        turno(c, az, operatore, attore, segmenti=())  # anche una revisione senza segmenti basta a rifiutare
        c.commit()
    with pytest.raises(Exception, match="downgrade 0036 rifiutato"):
        migrate.run(schema, "downgrade", "0035")
    assert versione(schema) == VERSIONE_TESTA
    svuota_operatori_di_prova(schema)
    migrate.run(schema, "downgrade", "0035")
    assert versione(schema) == "0035"
    with psycopg.connect(schema) as c:
        for tabella in TABELLE:
            assert c.execute("SELECT to_regclass(%s)", (tabella,)).fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname IN "
            "('shift_revision_invarianti', 'shift_segment_invarianti', 'shift_sola_lettura')"
        ).fetchone() == (0,)
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
