"""Migrazione 0035: dotazioni standard degli operatori (W-VEH-006; REQ-VEH-006, CA-VEH-006-01, DEC-76).

Ruoli reali. Provati: forma dello schema, RLS FORCE con policy unica USING e WITH CHECK (positivo e negativo
cross-tenant col ruolo applicativo, contesto assente = nessuna riga), FK composte (nessun legame fra aziende),
origine solo `standard`, tipo disattivato rifiutato dal trigger, una sola associazione aperta per
(operatore, tipo) e nessuna sovrapposizione, chiusura soltanto (storico mai riscritto o cancellato),
privilegi minimi, nuova azione `dotazioni_aggiornate` del registro eventi, downgrade fail closed con righe
e pulito senza, nuovo upgrade. Dati sintetici."""
# ruff: noqa: E501, S608 (righe lunghe di SQL e commenti; SQL con soli letterali costanti del test)

from __future__ import annotations

import uuid
from collections.abc import Iterator
from typing import Any

import psycopg
import pytest

from hcm_backend import migrate
from tests.account_ambiente import Azienda, azienda_nuova, inserisci
from tests.cataloghi_ambiente import inserisci_voce, svuota_cataloghi_di_prova
from tests.operatori_ambiente import inserisci_operatore, svuota_operatori_di_prova
from tests.versione_testa import VERSIONE_TESTA

pytestmark = pytest.mark.db
TABELLA = "operator_equipment"
ALTRI_RUOLI = ("hcm_maintenance", "hcm_retention", "hcm_platform")
INSERT = (
    "INSERT INTO operator_equipment (tenant_id, operator_id, equipment_type_id, valid_from, created_by) "
    "VALUES (%s, %s, %s, %s, %s)"
)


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


def associa(dsn: str, az: Azienda, operatore: uuid.UUID, tipo: uuid.UUID, attore: uuid.UUID) -> None:
    with come(dsn, az.id) as c:
        c.execute(INSERT, (az.id, operatore, tipo, "2030-01-07", attore))
        c.commit()


def test_schema_rls_force_una_policy_con_using_e_with_check_e_forma(schema: str) -> None:
    assert versione(schema) == VERSIONE_TESTA
    with psycopg.connect(schema) as c:
        assert c.execute(
            "SELECT relrowsecurity, relforcerowsecurity FROM pg_class WHERE oid = %s::regclass",
            (f"public.{TABELLA}",),
        ).fetchone() == (True, True)
        policy = c.execute(
            "SELECT polname, polcmd, pg_get_expr(polqual, polrelid), pg_get_expr(polwithcheck, polrelid) "
            "FROM pg_policy WHERE polrelid = %s::regclass",
            (f"public.{TABELLA}",),
        ).fetchall()
        assert [(p[0], p[1]) for p in policy] == [(f"{TABELLA}_tenant", "*")]
        assert all("hcm.tenant_id" in p[2] and "hcm.tenant_id" in p[3] for p in policy)
        assert c.execute(
            "SELECT is_nullable FROM information_schema.columns "
            "WHERE table_name = %s AND column_name = 'tenant_id'",
            (TABELLA,),
        ).fetchone() == ("NO",)
        colonne = {
            r[0]
            for r in c.execute(
                "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (TABELLA,)
            )
        }
        assert colonne == {
            "id", "tenant_id", "operator_id", "equipment_type_id", "origin", "valid_from", "valid_to",
            "created_by", "closed_by", "created_at",
        }  # fmt: skip  # nessuna quantita, serie, magazzino o veicolo (BR-ORG-007)
        fk = {
            r[0]: r[1]
            for r in c.execute(
                "SELECT conname, pg_get_constraintdef(oid) FROM pg_constraint "
                "WHERE conrelid = %s::regclass AND contype = 'f'",
                (f"public.{TABELLA}",),
            )
        }
        assert fk["operator_equipment_operator_fk"] == (
            "FOREIGN KEY (tenant_id, operator_id) REFERENCES operator(tenant_id, id)"
        )
        assert fk["operator_equipment_type_fk"] == (
            "FOREIGN KEY (tenant_id, equipment_type_id) REFERENCES equipment_type(tenant_id, id)"
        )
        assert c.execute("SELECT count(*) FROM operator_equipment").fetchone() == (0,)


def test_privilegi_minimi_runtime_a_colonne_nessun_delete_nessuno_per_gli_altri_ruoli(schema: str) -> None:
    with psycopg.connect(schema) as c:
        for priv in ("DELETE", "TRUNCATE", "REFERENCES", "TRIGGER"):
            assert c.execute(
                "SELECT has_table_privilege('hcm_runtime', %s, %s)", (TABELLA, priv)
            ).fetchone() == (False,), priv
        assert c.execute(
            "SELECT has_table_privilege('hcm_runtime', %s, 'SELECT')", (TABELLA,)
        ).fetchone() == (True,)
        inseribili = {"tenant_id", "operator_id", "equipment_type_id", "valid_from", "created_by"}
        modificabili = {"valid_to", "closed_by"}
        for (colonna,) in c.execute(
            "SELECT column_name FROM information_schema.columns WHERE table_name = %s", (TABELLA,)
        ).fetchall():
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', %s, %s, 'INSERT')", (TABELLA, colonna)
            ).fetchone() == (colonna in inseribili,), colonna
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', %s, %s, 'UPDATE')", (TABELLA, colonna)
            ).fetchone() == (colonna in modificabili,), colonna
        for ruolo in ALTRI_RUOLI:
            for priv in ("SELECT", "INSERT", "UPDATE", "DELETE", "TRUNCATE"):
                assert c.execute(
                    "SELECT has_table_privilege(%s, %s, %s)", (ruolo, TABELLA, priv)
                ).fetchone() == (False,), (ruolo, priv)
        # nuove colonne del registro eventi: il runtime le inserisce, non le modifica
        for colonna in ("added_equipment_type_ids", "removed_equipment_type_ids"):
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'operator_event', %s, 'INSERT')", (colonna,)
            ).fetchone() == (True,)
            assert c.execute(
                "SELECT has_column_privilege('hcm_runtime', 'operator_event', %s, 'UPDATE')", (colonna,)
            ).fetchone() == (False,)


def test_rls_cross_tenant_con_il_ruolo_applicativo_positivo_e_negativo(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da, db_ = inserisci(schema, a, "direzione", [a.s1]), inserisci(schema, b, "direzione", [b.s1])
    oa = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    ob = inserisci_operatore(app_dsn, b.id, b.s1, "M001")
    ta = inserisci_voce(app_dsn, a.id, "equipment_type", "TAB")
    tb = inserisci_voce(app_dsn, b.id, "equipment_type", "TAB")
    associa(app_dsn, a, oa, ta, da)  # positivo: il runtime scrive nella propria azienda
    associa(app_dsn, b, ob, tb, db_)
    with come(app_dsn, a.id) as c:
        assert {r[0] for r in c.execute("SELECT tenant_id FROM operator_equipment")} == {a.id}
    with come(app_dsn, b.id) as c:
        assert {r[0] for r in c.execute("SELECT tenant_id FROM operator_equipment")} == {b.id}
    with come(app_dsn, None) as c:  # contesto assente: fail closed
        assert c.execute("SELECT count(*) FROM operator_equipment").fetchone() == (0,)
    rifiuti = (psycopg.errors.InsufficientPrivilege, psycopg.errors.CheckViolation)  # policy o trigger
    with come(app_dsn, None) as c, pytest.raises(rifiuti):
        c.execute(INSERT, (a.id, oa, ta, "2030-02-01", da))
    with come(app_dsn, a.id) as c, pytest.raises(rifiuti):
        c.execute(INSERT, (b.id, ob, tb, "2030-02-01", db_))
    # la sola policy WITH CHECK (senza il trigger, sospeso dal proprietario con un DDL) rifiuta l'azienda altrui
    with psycopg.connect(schema) as o:
        o.execute("ALTER TABLE operator_equipment DISABLE TRIGGER operator_equipment_invarianti")
        o.commit()
    try:
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(INSERT, (b.id, ob, tb, "2030-02-01", db_))
        with come(app_dsn, None) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
            c.execute(INSERT, (a.id, oa, ta, "2030-02-01", da))
    finally:
        with psycopg.connect(schema) as o:
            o.execute("ALTER TABLE operator_equipment ENABLE TRIGGER operator_equipment_invarianti")
            o.commit()
    with come(app_dsn, a.id) as c:  # UPDATE di una riga altrui: invisibile
        assert (
            c.execute("UPDATE operator_equipment SET valid_to = '2030-03-01', closed_by = %s", (da,)).rowcount
            == 1
        )
        c.rollback()
    with come(app_dsn, b.id) as c:
        assert c.execute("SELECT valid_to FROM operator_equipment").fetchall() == [(None,)]


def test_fk_composte_nessun_legame_fra_aziende_nemmeno_col_contesto_giusto(schema: str, app_dsn: str) -> None:
    a, b = azienda_nuova(schema), azienda_nuova(schema)
    da = inserisci(schema, a, "direzione", [a.s1])
    oa = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    ob = inserisci_operatore(app_dsn, b.id, b.s1, "M001")
    ta = inserisci_voce(app_dsn, a.id, "equipment_type", "TAB")
    tb = inserisci_voce(app_dsn, b.id, "equipment_type", "TAB")
    with come(app_dsn, a.id) as c:
        for operatore, tipo in ((ob, ta), (oa, tb)):  # operatore o tipo di un'altra azienda
            with (
                pytest.raises((psycopg.errors.ForeignKeyViolation, psycopg.errors.CheckViolation)),
                c.transaction(),
            ):
                c.execute(INSERT, (a.id, operatore, tipo, "2030-01-07", da))


def test_tipo_attivo_origine_standard_una_sola_aperta_chiusura_senza_riscrittura(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    tipo = inserisci_voce(app_dsn, a.id, "equipment_type", "TAB")
    spento = inserisci_voce(app_dsn, a.id, "equipment_type", "OSS", attiva=False)
    with come(app_dsn, a.id) as c:
        # seconda barriera: nessuna nuova assegnazione di un tipo disattivato
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute(INSERT, (a.id, operatore, spento, "2030-01-07", d))
        # una nuova associazione nasce aperta: valid_to e closed_by non sono inseribili dal runtime
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute(
                "INSERT INTO operator_equipment (tenant_id, operator_id, equipment_type_id, valid_from, "
                "valid_to, created_by, closed_by) VALUES (%s, %s, %s, '2030-01-07', '2030-02-01', %s, %s)",
                (a.id, operatore, tipo, d, d),
            )
        # l'origine non si sceglie (non e inseribile dal runtime) e il CHECK la limita a 'standard'
        with pytest.raises(psycopg.errors.InsufficientPrivilege), c.transaction():
            c.execute(
                "INSERT INTO operator_equipment (tenant_id, operator_id, equipment_type_id, valid_from, "
                "created_by, origin) VALUES (%s, %s, %s, '2030-01-07', %s, 'extra')",
                (a.id, operatore, tipo, d),
            )
        c.execute(INSERT, (a.id, operatore, tipo, "2030-01-07", d))
        assert c.execute("SELECT origin FROM operator_equipment").fetchone() == ("standard",)
        # una sola aperta (indice) e nessuna sovrapposizione (esclusione)
        with (
            pytest.raises((psycopg.errors.UniqueViolation, psycopg.errors.ExclusionViolation)),
            c.transaction(),
        ):
            c.execute(INSERT, (a.id, operatore, tipo, "2030-03-01", d))
        # chiusura: solo valid_to e closed_by, da NULL; mai prima dell'inizio
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE operator_equipment SET valid_to = '2030-01-01', closed_by = %s", (d,))
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE operator_equipment SET valid_to = '2030-02-01'")  # senza closed_by
        c.execute("UPDATE operator_equipment SET valid_to = '2030-02-01', closed_by = %s", (d,))
        for aggiorna in ("valid_to = '2030-03-01'", "valid_to = NULL, closed_by = NULL"):
            with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
                c.execute(f"UPDATE operator_equipment SET {aggiorna}")
        # sovrapposta alla chiusa: rifiutata; dal giorno di chiusura (escluso): ammessa
        with (
            pytest.raises((psycopg.errors.UniqueViolation, psycopg.errors.ExclusionViolation)),
            c.transaction(),
        ):
            c.execute(INSERT, (a.id, operatore, tipo, "2030-01-31", d))
        c.execute(INSERT, (a.id, operatore, tipo, "2030-02-01", d))
        assert c.execute("SELECT count(*) FROM operator_equipment").fetchone() == (2,)
        c.commit()
    # il proprietario non riscrive l'identita dell'associazione; il CHECK di origine rifiuta altri valori
    with come(schema, a.id) as c:
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE operator_equipment SET valid_from = '2029-01-01'")
        with pytest.raises(psycopg.errors.CheckViolation), c.transaction():
            c.execute("UPDATE operator_equipment SET origin = 'extra'")
    with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.InsufficientPrivilege):
        c.execute("DELETE FROM operator_equipment")


def test_registro_eventi_nuova_azione_dotazioni_aggiornate_coerente_e_sola_aggiunta(
    schema: str, app_dsn: str
) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    tipo = inserisci_voce(app_dsn, a.id, "equipment_type", "TAB")
    sql = (
        "INSERT INTO operator_event (tenant_id, operator_id, action, actor_account_id, "
        "added_equipment_type_ids, removed_equipment_type_ids) VALUES (%s, %s, %s, %s, %s, %s)"
    )
    with come(app_dsn, a.id) as c:
        c.execute(sql, (a.id, operatore, "dotazioni_aggiornate", d, [tipo], []))
        c.execute(sql, (a.id, operatore, "dotazioni_aggiornate", d, [], [tipo]))
        c.commit()
    for azione, aggiunte in (
        ("dotazioni_aggiornate", []),  # nessun tipo
        ("anagrafica_modificata", [tipo]),  # tipi con un'altra azione
    ):
        with come(app_dsn, a.id) as c, pytest.raises(psycopg.errors.CheckViolation):
            c.execute(sql, (a.id, operatore, azione, d, aggiunte, []))
    with come(schema, a.id) as c:
        for istruzione in ("UPDATE operator_event SET reason_code = 'x_altro'", "DELETE FROM operator_event"):
            with pytest.raises(psycopg.errors.ObjectNotInPrerequisiteState), c.transaction():
                c.execute(istruzione)
        assert c.execute("SELECT count(*) FROM operator_event").fetchone() == (2,)


def test_downgrade_rifiutato_con_righe_poi_pulito_e_nuovo_upgrade(schema: str, app_dsn: str) -> None:
    a = azienda_nuova(schema)
    d = inserisci(schema, a, "direzione", [a.s1])
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "M001")
    tipo = inserisci_voce(app_dsn, a.id, "equipment_type", "TAB")
    associa(app_dsn, a, operatore, tipo, d)
    with pytest.raises(Exception, match="downgrade 0035 rifiutato"):
        migrate.run(schema, "downgrade", "0034")
    assert versione(schema) == VERSIONE_TESTA  # nessuna modifica
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass('operator_equipment')").fetchone() != (None,)
    _svuota(schema)
    # solo un evento di dotazioni (nessuna associazione): il rollback e comunque rifiutato
    operatore = inserisci_operatore(app_dsn, a.id, a.s1, "M002")
    tipo = inserisci_voce(app_dsn, a.id, "equipment_type", "TAB")
    with come(app_dsn, a.id) as c:
        c.execute(
            "INSERT INTO operator_event (tenant_id, operator_id, action, actor_account_id, "
            "added_equipment_type_ids) VALUES (%s, %s, 'dotazioni_aggiornate', %s, %s)",
            (a.id, operatore, d, [tipo]),
        )
        c.commit()
    with pytest.raises(Exception, match="downgrade 0035 rifiutato"):
        migrate.run(schema, "downgrade", "0034")
    assert versione(schema) == VERSIONE_TESTA
    _svuota(schema)
    migrate.run(schema, "downgrade", "0034")
    assert versione(schema) == "0034"
    with psycopg.connect(schema) as c:
        assert c.execute("SELECT to_regclass('operator_equipment')").fetchone() == (None,)
        assert c.execute(
            "SELECT count(*) FROM pg_proc WHERE proname = 'operator_equipment_invarianti'"
        ).fetchone() == (0,)
        assert c.execute(
            "SELECT count(*) FROM information_schema.columns WHERE table_name = 'operator_event' "
            "AND column_name LIKE '%equipment%'"
        ).fetchone() == (0,)
        assert c.execute("SELECT to_regclass('operator_qualification')").fetchone() != (
            None,
        )  # la 0031 resta
        assert c.execute("SELECT to_regclass('vehicle_operational_event')").fetchone() != (
            None,
        )  # la 0034 resta
        definizione = c.execute(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'operator_event_action_check'"
        ).fetchone()
        assert definizione is not None and "dotazioni_aggiornate" not in definizione[0]
    migrate.run(schema, "upgrade", "head")
    assert versione(schema) == VERSIONE_TESTA
    with come(app_dsn, a.id) as c:
        assert c.execute("SELECT count(*) FROM operator_equipment").fetchone() == (0,)
